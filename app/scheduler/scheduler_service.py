from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, AsyncSession

from aiogram import Bot
from aiogram.exceptions import TelegramForbiddenError, TelegramNetworkError, TelegramRetryAfter

from app.db.models import UserSettings
from app.repositories.interfaces import IUserSettingsRepo
from app.services.prompt_service import PromptService

import logging
log = logging.getLogger("joybot.scheduler")

class SchedulerService:
    """
    Отдельный слой для планировщика (SRP).
    Легко заменить APScheduler, если захочешь.
    """

    def __init__(self, bot: Bot, settings_repo: IUserSettingsRepo, prompt_service: PromptService):
        self._bot = bot
        self._settings_repo = settings_repo
        self._prompt_service = prompt_service
        self._scheduler = AsyncIOScheduler()

    async def start(self) -> None:
        self._scheduler.start()

    def _job_id(self, user_id: int) -> str:
        return f"daily_joy:{user_id}"

    async def restore_all_jobs(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        async with session_factory() as s:
            user_ids = (await s.execute(select(UserSettings.user_id))).scalars().all()

        for uid in user_ids:
            await self.upsert_user_job(uid)

    async def upsert_user_job(self, user_id: int) -> None:
        settings = await self._settings_repo.get_or_create(user_id)
        job_id = self._job_id(user_id)

        # удалить старую, если была
        try:
            self._scheduler.remove_job(job_id)
        except Exception:
            pass

        if not settings.enabled:
            return

        hh, mm = map(int, settings.ask_time_hhmm.split(":"))
        trigger = CronTrigger(hour=hh, minute=mm)  # TZ можно добавить позже: CronTrigger(..., timezone=settings.tz)

        self._scheduler.add_job(
            self._send_question,
            trigger=trigger,
            id=job_id,
            args=[user_id],
            replace_existing=True,
            misfire_grace_time=3600,
        )

    async def _send_question(self, user_id: int) -> None:
        try:
            await self._bot.send_message(
                chat_id=user_id,
                text="Что сегодня порадовало? 🙂",
            )
            await self._prompt_service.mark_pending(user_id)

        except TelegramForbiddenError:
            log.info("User %s blocked bot. Reminders disabled.", user_id)
            # Пользователь заблокировал бота — отключаем напоминания
            await self._settings_repo.set_enabled(user_id, False)

            # Удаляем job этого пользователя из scheduler
            try:
                self._scheduler.remove_job(self._job_id(user_id))
            except Exception:
                pass

            return

        except TelegramRetryAfter:
            return

        except TelegramNetworkError:
            return

        except Exception:
            return
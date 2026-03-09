import asyncio
import logging
import sys

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramNetworkError, TelegramConflictError

from app.config.settings import Settings
from app.db.engine import create_engine_and_sessionmaker, init_db
from app.repositories.sqlalchemy_settings_repo import SqlAlchemyUserSettingsRepo
from app.repositories.sqlalchemy_joy_repo import SqlAlchemyJoyRepo
from app.repositories.sqlalchemy_pending_repo import SqlAlchemyPendingPromptRepo
from app.services.settings_service import SettingsService
from app.services.joy_service import JoyService
from app.services.prompt_service import PromptService
from app.scheduler.scheduler_service import SchedulerService
from app.bot.routers import build_root_router


log = logging.getLogger("joybot")


def setup_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )
    # можно включить подробные логи aiogram при необходимости:
    logging.getLogger("aiogram").setLevel(logging.INFO)
    logging.getLogger("apscheduler").setLevel(logging.INFO)


async def main() -> None:
    setup_logging()

    settings = Settings()
    log.info("Starting JoyBot...")

    engine, session_factory = create_engine_and_sessionmaker(settings.database_url)
    await init_db(engine)

    bot = Bot(
        token=settings.bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )

    # Быстрая проверка: вообще можем достучаться до Telegram
    try:
        me = await bot.get_me()
        log.info("Telegram OK. Bot username: @%s (id=%s)", me.username, me.id)
    except Exception:
        log.exception("Cannot reach Telegram (get_me failed).")
        # если здесь падает — дальше смысла нет, иначе будет вечная тишина
        raise

    dp = Dispatcher()

    # Repositories
    settings_repo = SqlAlchemyUserSettingsRepo(session_factory, settings)
    joy_repo = SqlAlchemyJoyRepo(session_factory)
    pending_repo = SqlAlchemyPendingPromptRepo(session_factory)

    # Services
    prompt_service = PromptService(pending_repo)
    scheduler_service = SchedulerService(bot, settings_repo, prompt_service)
    joy_service = JoyService(joy_repo)
    settings_service = SettingsService(settings_repo=settings_repo, scheduler_service=scheduler_service)

    # Scheduler
    await scheduler_service.start()
    await scheduler_service.restore_all_jobs(session_factory=session_factory)
    log.info("Scheduler started & jobs restored.")

    # Routers
    root_router = build_root_router(settings_service, joy_service, scheduler_service, prompt_service)
    dp.include_router(root_router)
    log.info("Routers registered. Starting polling...")

    # Живучий polling с логами
    while True:
        try:
            await dp.start_polling(bot)
        except TelegramConflictError:
            # Это означает 2 инстанса — ретраить бессмысленно
            log.exception("TelegramConflictError: another bot instance is running.")
            raise
        except TelegramNetworkError:
            log.exception("TelegramNetworkError. Retrying in 3s...")
            await asyncio.sleep(3)
        except Exception:
            log.exception("Unexpected error in polling. Retrying in 3s...")
            await asyncio.sleep(3)


if __name__ == "__main__":
    if sys.platform.startswith("win"):
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    asyncio.run(main())
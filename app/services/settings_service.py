import re
from typing import Any

from app.db.models import UserSettings
from app.repositories.interfaces import IUserSettingsRepo
from app.scheduler.scheduler_service import SchedulerService

MAX_QUESTION = 200


class SettingsService:
    def __init__(self, settings_repo: IUserSettingsRepo, scheduler_service: SchedulerService):
        self._repo = settings_repo
        self._scheduler = scheduler_service

    async def ensure(self, user_id: int) -> UserSettings:
        settings = await self._repo.get_or_create(user_id)
        # гарантируем актуальную джобу
        await self._scheduler.upsert_user_job(user_id)
        return settings

    async def change(self, user_id: int, **values: Any) -> UserSettings:
        """enabled: bool, ask_time_hhmm: "HH:MM", question: str (пусто = стандартный вопрос)."""
        time = values.get("ask_time_hhmm")
        if time is not None and not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", time):
            raise ValueError("Время нужно в виде 22:00")
        if "question" in values:
            values["question"] = (values["question"] or "").strip() or None
            if values["question"] and len(values["question"]) > MAX_QUESTION:
                raise ValueError(f"Вопрос длиннее {MAX_QUESTION} знаков")
        settings = await self._repo.change(user_id, **values)
        await self._scheduler.upsert_user_job(user_id)
        return settings

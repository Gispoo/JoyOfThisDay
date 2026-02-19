from app.db.models import UserSettings
from app.repositories.interfaces import IUserSettingsRepo
from app.scheduler.scheduler_service import SchedulerService


class SettingsService:
    def __init__(self, settings_repo: IUserSettingsRepo, scheduler_service: SchedulerService):
        self._repo = settings_repo
        self._scheduler = scheduler_service

    async def ensure(self, user_id: int) -> UserSettings:
        settings = await self._repo.get_or_create(user_id)
        # гарантируем актуальную джобу
        await self._scheduler.upsert_user_job(user_id)
        return settings

    async def toggle(self, user_id: int) -> UserSettings:
        settings = await self._repo.get_or_create(user_id)
        await self._repo.set_enabled(user_id, not settings.enabled)
        await self._scheduler.upsert_user_job(user_id)
        return await self._repo.get_or_create(user_id)

    async def set_time(self, user_id: int, hhmm: str) -> UserSettings:
        await self._repo.set_time(user_id, hhmm)
        await self._scheduler.upsert_user_job(user_id)
        return await self._repo.get_or_create(user_id)

from typing import Any

from sqlalchemy.ext.asyncio import async_sessionmaker, AsyncSession

from app.config.settings import Settings
from app.db.models import UserSettings
from app.repositories.interfaces import IUserSettingsRepo


class SqlAlchemyUserSettingsRepo(IUserSettingsRepo):
    def __init__(self, session_factory: async_sessionmaker[AsyncSession], settings: Settings):
        self._sf = session_factory
        self._app_settings = settings

    async def get_or_create(self, user_id: int) -> UserSettings:
        return await self.change(user_id)

    async def change(self, user_id: int, **values: Any) -> UserSettings:
        async with self._sf() as s:
            obj = await s.get(UserSettings, user_id)
            if obj is None:
                obj = UserSettings(
                    user_id=user_id,
                    enabled=True,
                    ask_time_hhmm=self._app_settings.default_ask_time,
                    tz=self._app_settings.default_tz,
                )
                s.add(obj)
            for name, value in values.items():
                setattr(obj, name, value)
            await s.commit()
            return obj

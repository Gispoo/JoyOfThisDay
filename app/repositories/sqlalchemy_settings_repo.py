from sqlalchemy.ext.asyncio import async_sessionmaker, AsyncSession

from app.config.settings import Settings
from app.db.models import UserSettings
from app.repositories.interfaces import IUserSettingsRepo


class SqlAlchemyUserSettingsRepo(IUserSettingsRepo):
    def __init__(self, session_factory: async_sessionmaker[AsyncSession], settings: Settings):
        self._sf = session_factory
        self._app_settings = settings

    async def get_or_create(self, user_id: int) -> UserSettings:
        async with self._sf() as s:
            obj = await s.get(UserSettings, user_id)
            if obj:
                return obj

            obj = UserSettings(
                user_id=user_id,
                enabled=True,
                ask_time_hhmm=self._app_settings.default_ask_time,
                tz=self._app_settings.default_tz,
            )
            s.add(obj)
            await s.commit()
            return obj

    async def set_enabled(self, user_id: int, enabled: bool) -> None:
        async with self._sf() as s:
            obj = await s.get(UserSettings, user_id)
            if not obj:
                obj = UserSettings(
                    user_id=user_id,
                    enabled=enabled,
                    ask_time_hhmm=self._app_settings.default_ask_time,
                    tz=self._app_settings.default_tz,
                )
                s.add(obj)
            else:
                obj.enabled = enabled
            await s.commit()

    async def set_time(self, user_id: int, hhmm: str) -> None:
        async with self._sf() as s:
            obj = await s.get(UserSettings, user_id)
            if not obj:
                obj = UserSettings(
                    user_id=user_id,
                    enabled=True,
                    ask_time_hhmm=hhmm,
                    tz=self._app_settings.default_tz,
                )
                s.add(obj)
            else:
                obj.ask_time_hhmm = hhmm
            await s.commit()

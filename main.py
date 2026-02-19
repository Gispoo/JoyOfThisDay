import asyncio

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode

from app.config.settings import Settings
from app.db.engine import create_engine_and_sessionmaker, init_db
from app.repositories.sqlalchemy_settings_repo import SqlAlchemyUserSettingsRepo
from app.repositories.sqlalchemy_joy_repo import SqlAlchemyJoyRepo
from app.services.settings_service import SettingsService
from app.services.joy_service import JoyService
from app.scheduler.scheduler_service import SchedulerService
from app.bot.routers import build_root_router


async def main() -> None:
    settings = Settings()

    engine, session_factory = create_engine_and_sessionmaker(settings.database_url)
    await init_db(engine)

    bot = Bot(
        token=settings.bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dp = Dispatcher()

    # Repositories
    settings_repo = SqlAlchemyUserSettingsRepo(session_factory, settings)
    joy_repo = SqlAlchemyJoyRepo(session_factory)

    # Scheduler + Services
    scheduler_service = SchedulerService(bot=bot, settings_repo=settings_repo)
    joy_service = JoyService(joy_repo)
    settings_service = SettingsService(settings_repo=settings_repo, scheduler_service=scheduler_service)

    # Restore jobs from DB at startup
    await scheduler_service.start()
    await scheduler_service.restore_all_jobs(session_factory=session_factory)

    # Routers
    root_router = build_root_router(
        settings_service=settings_service,
        joy_service=joy_service,
        scheduler_service=scheduler_service,
    )
    dp.include_router(root_router)

    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())

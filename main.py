import asyncio
import logging
import sys
import os

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.client.telegram import TelegramAPIServer
from aiogram.enums import ParseMode
from aiogram.webhook.aiohttp_server import SimpleRequestHandler, setup_application
from aiohttp import web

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
ENV_PATH = ".env"

def load_env() -> None:
    if not os.path.exists(ENV_PATH):
        return
    with open(ENV_PATH, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))

def setup_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )
    logging.getLogger("aiogram").setLevel(logging.INFO)
    logging.getLogger("apscheduler").setLevel(logging.INFO)

async def main() -> None:
    setup_logging()
    load_env()

    settings = Settings()
    log.info("Starting JoyBot in Webhook mode...")

    engine, session_factory = create_engine_and_sessionmaker(settings.database_url)
    await init_db(engine)

    # ЖЕСТКО ПРОПИСЫВАЕМ ТВОЙ ВОРКЕР (БЕЗ КОММЕНТАРИЕВ И ЛИШНИХ СИМВОЛОВ)
    worker_url = "https://broad-flower-22fb.ogilko-019283.workers.dev"
    
    log.info("Using Cloudflare Worker for outbound requests: %s", worker_url)
    custom_server = TelegramAPIServer(
        base=f"{worker_url}/bot{{token}}/{{method}}",
        file=f"{worker_url}/file/bot{{token}}/{{method}}"
    )
    session = AiohttpSession(api=custom_server)

    bot = Bot(
        token=settings.bot_token,
        session=session,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )

    dp = Dispatcher()

    settings_repo = SqlAlchemyUserSettingsRepo(session_factory, settings)
    joy_repo = SqlAlchemyJoyRepo(session_factory)
    pending_repo = SqlAlchemyPendingPromptRepo(session_factory)

    prompt_service = PromptService(pending_repo)
    scheduler_service = SchedulerService(bot, settings_repo, prompt_service)
    joy_service = JoyService(joy_repo)
    settings_service = SettingsService(settings_repo=settings_repo, scheduler_service=scheduler_service)

    await scheduler_service.start()
    await scheduler_service.restore_all_jobs(session_factory=session_factory)
    log.info("Scheduler started & jobs restored.")

    root_router = build_root_router(settings_service, joy_service, scheduler_service, prompt_service)
    dp.include_router(root_router)

    # Конфигурируем веб-сервер бота на локальном порту 8080
    app = web.Application()
    webhook_path = f"/webhook/bot{settings.bot_token}"
    full_webhook_url = f"{worker_url}{webhook_path}"

    from aiogram.webhook.aiohttp_server import SimpleRequestHandler

    # Возвращаем SimpleRequestHandler, но включаем фоновый режим обработки
    handler = SimpleRequestHandler(
        dispatcher=dp,
        bot=bot,
        handle_in_background=True  # Вот это спасет от таймаутов!
    )
    handler.register(app, path=webhook_path)
    setup_application(app, dp, bot=bot)

    # Устанавливаем вебхук через наш Cloudflare-прокси
    await bot.set_webhook(url=full_webhook_url, drop_pending_updates=True)
    log.info("Webhook set to: %s", full_webhook_url)

    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 8080)
    
    log.info("Webhook server running locally on http://127.0.0.1:8080")
    await site.start()

    try:
        await asyncio.Event().wait()
    finally:
        await runner.cleanup()
        await bot.session.close()

if __name__ == "__main__":
    if sys.platform.startswith("win"):
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    asyncio.run(main())
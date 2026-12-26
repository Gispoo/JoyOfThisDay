import asyncio
import logging
import sys
import os

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.client.telegram import TelegramAPIServer
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramConflictError, TelegramNetworkError
from aiogram.types import MenuButtonWebApp, WebAppInfo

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
from app.web.server import build_web_app, serve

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

async def set_menu_button(bot: Bot, url: str) -> None:
    """Кнопка «Дневник» у поля ввода. Связь через воркер рвётся, поэтому с повторами."""
    for pause in (5, 30, 120, 600, 3600):
        try:
            await bot.set_chat_menu_button(menu_button=MenuButtonWebApp(text="Дневник", web_app=WebAppInfo(url=url)))
            log.info("Menu button: %s", url)
            return
        except Exception as e:
            log.warning("Menu button not set, retry in %s s: %s", pause, e)
            await asyncio.sleep(pause)

async def main() -> None:
    setup_logging()
    load_env()

    settings = Settings()
    log.info("Starting JoyBot in polling mode...")

    engine, session_factory = create_engine_and_sessionmaker(settings.database_url)
    await init_db(engine)

    # Все запросы к Telegram Bot API идут через Cloudflare Worker — так бот
    # работает из России, где api.telegram.org заблокирован напрямую.
    # Никакого входящего трафика (webhook/tunnel) не требуется: polling
    # использует только исходящие запросы, поэтому "плавающий" адрес
    # Cloudflare Quick Tunnel больше не может сломать бота после ребута сервера.
    worker_url = settings.cf_worker_url.strip().rstrip("/")

    log.info("Using Cloudflare Worker for Telegram API requests: %s", worker_url)
    custom_server = TelegramAPIServer(
        base=f"{worker_url}/bot{{token}}/{{method}}",
        file=f"{worker_url}/file/bot{{token}}/{{method}}",
    )
    session = AiohttpSession(api=custom_server)
    # Провайдер рвёт повторный запрос в одном соединении с workers.dev: 17.12.2026 get_me прошёл,
    # а следующий запрос получил WinError 10054, и бот не стартовал. Новое соединение на каждый запрос.
    session._connector_init["force_close"] = True

    bot = Bot(
        token=settings.bot_token,
        session=session,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )

    try:
        me = await bot.get_me()
        log.info("Telegram OK via Cloudflare Worker. Bot username: @%s (id=%s)", me.username, me.id)
    except Exception:
        log.exception("Cannot reach Telegram via Cloudflare Worker (get_me failed).")
        await bot.session.close()
        raise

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

    root_router = build_root_router(settings_service, joy_service, prompt_service)
    dp.include_router(root_router)

    # Приложение не поднялось (порт занят и т.п.): бот всё равно должен спрашивать и записывать
    runner = None
    try:
        web_app = build_web_app(settings.bot_token, bot, joy_service, settings_service, prompt_service)
        runner = await serve(web_app, settings.web_host, settings.web_port)
    except OSError:
        log.exception("Mini app did not start")
    menu_task = asyncio.create_task(set_menu_button(bot, settings.webapp_url)) if settings.webapp_url else None

    # На случай, если ранее был установлен webhook — иначе getUpdates не заработает.
    # Очередь не сбрасываем: в ней записи, присланные, пока бот перезапускался.
    await bot.delete_webhook(drop_pending_updates=False)

    log.info("Routers registered. Starting polling...")
    try:
        await dp.start_polling(bot)
    except TelegramConflictError:
        log.exception("TelegramConflictError: another bot instance is running.")
        raise
    except TelegramNetworkError:
        log.exception("TelegramNetworkError. Exiting, watcher will not auto-restart.")
        raise
    except Exception:
        log.exception("Unexpected error in polling. Exiting, watcher will not auto-restart.")
        raise
    finally:
        if menu_task:
            menu_task.cancel()
        if runner:
            await runner.cleanup()
        await bot.session.close()

if __name__ == "__main__":
    if sys.platform.startswith("win"):
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    asyncio.run(main())

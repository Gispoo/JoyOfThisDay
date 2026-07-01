import asyncio, logging, sys, os, ssl, certifi

from urllib.parse import urlparse, unquote

from aiohttp import TCPConnector
from aiohttp_socks import ProxyConnector
from python_socks import ProxyType

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.aiohttp import AiohttpSession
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

ENV_PATH = ".env"

def build_ssl_context() -> ssl.SSLContext:
    # Нормальная проверка SSL через актуальный CA bundle certifi.
    # Это НЕ отключает проверку сертификатов.
    return ssl.create_default_context(cafile=certifi.where())


def build_aiogram_session(proxy_url: str | None) -> AiohttpSession:
    ssl_context = build_ssl_context()

    if not proxy_url:
        session = AiohttpSession()
        session._connector_type = TCPConnector
        session._connector_init = {"ssl": ssl_context}
        return session

    proxy_url = proxy_url.strip()

    if proxy_url.startswith("socks5h://") or proxy_url.startswith("socks5://"):
        rdns = proxy_url.startswith("socks5h://")
        parsed = urlparse(proxy_url.replace("socks5h://", "socks5://", 1))

        if not parsed.hostname or not parsed.port:
            raise ValueError(f"Bad TG_PROXY_URL: {proxy_url}")

        session = AiohttpSession()
        session._connector_type = ProxyConnector
        session._connector_init = {
            "proxy_type": ProxyType.SOCKS5,
            "host": parsed.hostname,
            "port": parsed.port,
            "username": unquote(parsed.username) if parsed.username else None,
            "password": unquote(parsed.password) if parsed.password else None,
            "rdns": rdns,
            "ssl": ssl_context,
        }
        return session

    return AiohttpSession(proxy=proxy_url)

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

def ensure_project_venv() -> None:
    expected = os.path.normcase(
        os.path.abspath(os.path.join(os.getcwd(), ".venv", "Scripts", "python.exe"))
    )
    actual = os.path.normcase(os.path.abspath(sys.executable))

    if actual != expected:
        print(f"Wrong python executable: {sys.executable}; expected {expected}", file=sys.stderr)
        raise SystemExit(2)

async def main() -> None:
    setup_logging()
    load_env()

    settings = Settings()
    log.info("Starting JoyBot...")

    engine, session_factory = create_engine_and_sessionmaker(settings.database_url)
    await init_db(engine)

    proxy_url = os.getenv("TG_PROXY_URL") or "socks5h://127.0.0.1:1080"
    log.info("Telegram proxy: %s", proxy_url)

    session = build_aiogram_session(proxy_url)

    bot = Bot(
        token=settings.bot_token,
        session=session,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )

    try:
        me = await bot.get_me()
        log.info("Telegram OK via proxy. Bot username: @%s (id=%s)", me.username, me.id)
    except Exception:
        log.exception("Cannot reach Telegram via proxy (get_me failed).")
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

    root_router = build_root_router(settings_service, joy_service, scheduler_service, prompt_service)
    dp.include_router(root_router)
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
        await bot.session.close()


if __name__ == "__main__":
    ensure_project_venv()

    if sys.platform.startswith("win"):
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

    asyncio.run(main())
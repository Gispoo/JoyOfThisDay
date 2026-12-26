from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",   # ✅ игнорируем ADMIN_CHAT_ID и любые будущие переменные
    )

    bot_token: str
    database_url: str = "sqlite+aiosqlite:///./data/joy.db"
    default_tz: str = "Asia/Novosibirsk"
    default_ask_time: str = "22:00"

    # Cloudflare Worker, проксирующий запросы к api.telegram.org.
    # Нужен, чтобы бот работал из России, где Telegram API заблокирован напрямую.
    cf_worker_url: str = "https://broad-flower-22fb.ogilko-019283.workers.dev"

    # Мини-приложение. Пустой webapp_url: кнопка в Telegram не ставится, веб-часть всё равно слушает web_port.
    webapp_url: str = ""
    web_host: str = "127.0.0.1"
    web_port: int = 8040

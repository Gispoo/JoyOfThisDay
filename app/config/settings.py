from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",   # ✅ игнорируем ADMIN_CHAT_ID и любые будущие переменные
    )

    bot_token: str
    database_url: str = "sqlite+aiosqlite:///./data/joy.db"
    default_tz: str = "Europe/Novosibirsk"
    default_ask_time: str = "22:00"


import os

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncEngine

from app.db.base import Base

# Колонки, которых нет в базах, созданных до мини-приложения (create_all их не добавляет)
_NEW_COLUMNS = {
    "user_settings": {"question": "TEXT"},
    "joy_entries": {"fav": "BOOLEAN NOT NULL DEFAULT 0", "msg_id": "INTEGER"},
}


def create_engine_and_sessionmaker(database_url: str):
    # гарантируем папку data/ для sqlite файла вида ./data/joy.db
    if database_url.startswith("sqlite") and "///./data/" in database_url:
        os.makedirs("./data", exist_ok=True)

    engine = create_async_engine(database_url, echo=False)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    return engine, session_factory


async def init_db(engine: AsyncEngine) -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        for table, columns in _NEW_COLUMNS.items():
            have = {row[1] for row in await conn.execute(text(f"PRAGMA table_info({table})"))}
            for name, ddl in columns.items():
                if name not in have:
                    await conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}"))
        # Такого пояса нет, но раньше он был значением по умолчанию и попал в базу
        await conn.execute(text("UPDATE user_settings SET tz = 'Asia/Novosibirsk' WHERE tz = 'Europe/Novosibirsk'"))

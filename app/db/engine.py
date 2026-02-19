import os
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncEngine

from app.db.base import Base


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

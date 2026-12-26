import asyncio
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))

from app.config.settings import Settings
from app.db.engine import create_engine_and_sessionmaker, init_db
from app.repositories.sqlalchemy_joy_repo import SqlAlchemyJoyRepo
from app.repositories.sqlalchemy_pending_repo import SqlAlchemyPendingPromptRepo
from app.repositories.sqlalchemy_settings_repo import SqlAlchemyUserSettingsRepo
from app.scheduler.scheduler_service import SchedulerService
from app.services.joy_service import JoyService
from app.services.prompt_service import PromptService
from app.services.settings_service import SettingsService

TOKEN = "1:test"


class FakeBot:
    def __init__(self):
        self.sent, self.fail = [], []

    async def send_message(self, **kw):
        if self.fail:
            raise self.fail.pop(0)
        self.sent.append(kw)

    async def send_document(self, uid, file, caption=""):
        self.sent.append({"chat_id": uid, "file": file, "text": caption})


async def make_env(db: Path) -> SimpleNamespace:
    config = Settings(_env_file=None, bot_token=TOKEN, database_url=f"sqlite+aiosqlite:///{db.as_posix()}")
    engine, sf = create_engine_and_sessionmaker(config.database_url)
    await init_db(engine)
    repo, bot = SqlAlchemyUserSettingsRepo(sf, config), FakeBot()
    prompts = PromptService(SqlAlchemyPendingPromptRepo(sf))
    scheduler = SchedulerService(bot, repo, prompts)
    return SimpleNamespace(engine=engine, sf=sf, bot=bot, prompts=prompts, scheduler=scheduler,
                           joys=JoyService(SqlAlchemyJoyRepo(sf)), settings=SettingsService(repo, scheduler))


@pytest.fixture
def run(tmp_path):
    """run(test) выполняет async-функцию с готовым окружением на пустой базе."""
    def go(fn, db=None):
        async def main():
            env = await make_env(db or tmp_path / "t.db")
            try:
                await fn(env)
            finally:
                await env.engine.dispose()
        asyncio.run(main())
    return go

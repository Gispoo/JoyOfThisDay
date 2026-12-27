import sqlite3
from datetime import date, datetime, timedelta
from unittest.mock import AsyncMock

from aiogram import Bot, Dispatcher
from aiogram.client.session.base import BaseSession
from aiogram.exceptions import TelegramNetworkError
from aiogram.types import Update

from app.bot.routers import build_root_router
from app.db.models import PendingJoyPrompt
from app.scheduler import scheduler_service
from app.services.days import diary_day, human
from conftest import TOKEN

TZ = "Asia/Novosibirsk"


class Calls(BaseSession):
    """Вместо сети: запоминает, что бот отправил."""
    def __init__(self):
        super().__init__()
        self.log = []

    async def make_request(self, bot, method, timeout=None):
        self.log.append(method)
        return True

    async def close(self): ...
    async def stream_content(self, *a, **kw): yield b""


def chat(env):
    session = Calls()
    bot, dp, n = Bot(TOKEN, session=session), Dispatcher(), iter(range(1, 999))
    dp.include_router(build_root_router(env.settings, env.joys, env.prompts))
    user = {"id": 7, "is_bot": False, "first_name": "Т"}
    msg = lambda text, mid: {"message_id": mid, "date": 1, "chat": {"id": 7, "type": "private"}, "from": user, **({"text": text} if text else {})}

    async def say(text, mid, kind="message"):
        body = msg(text, mid) | ({"edit_date": 2} if kind == "edited_message" else {})
        await dp.feed_update(bot, Update.model_validate({"update_id": next(n), kind: body}))
        return session.log[-1] if session.log else None

    async def press(data):
        await dp.feed_update(bot, Update.model_validate({"update_id": next(n), "callback_query": {
            "id": "1", "from": user, "chat_instance": "1", "data": data, "message": msg("x", 500)}}))
        return session.log
    return say, press, session


def test_any_text_is_saved_without_buttons(run):
    async def t(env):
        say, press, _ = chat(env)
        reply = await say("Гулял <b>долго</b> & рад", 10)
        today = diary_day(TZ)
        [e] = await env.joys.list_all(7)
        assert (e.text, e.created_at.date()) == ("Гулял <b>долго</b> & рад", today)
        assert reply.text.startswith("Записал: сегодня")
        assert reply.reply_markup is None
    run(t)


def test_answer_saved_for_yesterday_can_be_moved_once(run):
    async def t(env):
        say, press, _ = chat(env)
        today = diary_day(TZ)
        async with env.sf() as s:
            await s.merge(PendingJoyPrompt(user_id=7, asked_at=datetime.utcnow() - timedelta(days=1)))
            await s.commit()
        reply = await say("Гулял", 10)
        assert reply.text.startswith("Записал: вчера")
        [[button]] = reply.reply_markup.inline_keyboard
        edit = (await press(button.callback_data))[-2]
        assert edit.text.startswith("Записал: сегодня") and edit.reply_markup is None
        assert (await env.joys.list_all(7))[0].created_at.date() == today
    run(t)


def test_buttons_under_old_messages_work_and_disappear(run):
    async def t(env):
        say, press, _ = chat(env)
        await say("Гулял", 10)
        [e] = await env.joys.list_all(7)
        yesterday = diary_day(TZ) - timedelta(days=1)
        edit = (await press(f"day:{e.id}:{yesterday.isoformat()}"))[-2]
        assert edit.text.startswith("Записал: вчера") and edit.reply_markup is None
        assert (await env.joys.list_all(7))[0].created_at.date() == yesterday
        assert (await press(f"del:{e.id}"))[-2].reply_markup is None
        assert not await env.joys.list_all(7)
        assert "уже нет" in (await press(f"day:{e.id}:{yesterday.isoformat()}"))[-2].text
    run(t)


def test_same_update_twice_and_edit_in_chat(run):
    async def t(env):
        say, _, _ = chat(env)
        await say("раз", 10)
        await say("раз", 10)
        await say("раз, поправил", 10, "edited_message")
        assert [e.text for e in await env.joys.list_all(7)] == ["раз, поправил"]
    run(t)


def test_old_buttons_commands_and_stickers_are_not_saved(run):
    async def t(env):
        say, press, session = chat(env)
        for i, text in enumerate(["📋 Записи", "⏰ Время напоминания: 22:00", "/start", "/what", None]):
            assert await say(text, 20 + i)
        await press("joy:list:week")
        assert "приложении" in session.log[-1].text
        assert not await env.joys.list_all(7)
    run(t)


def test_foreign_entry_is_untouchable(run):
    async def t(env):
        e = await env.joys.add(8, "чужое", date(2026, 1, 1))
        _, press, _ = chat(env)
        await press(f"del:{e.id}")
        await press(f"day:{e.id}:2026-01-02")
        assert (await env.joys.list_all(8))[0].created_at.date() == date(2026, 1, 1)
    run(t)


def test_late_answer_goes_to_the_day_of_question(run):
    async def t(env):
        today = diary_day(TZ)
        for days, want in ((0, today), (1, today - timedelta(days=1)), (2, today)):
            async with env.sf() as s:
                await s.merge(PendingJoyPrompt(user_id=7, asked_at=datetime.utcnow() - timedelta(days=days)))
                await s.commit()
            assert await env.prompts.answer_day(7, TZ) == want
        await env.prompts.clear(7)
        assert await env.prompts.answer_day(7, TZ) == today
    run(t)


def test_question_survives_broken_connection(run, monkeypatch):
    async def t(env):
        monkeypatch.setattr(scheduler_service.asyncio, "sleep", AsyncMock())
        await env.settings.change(7, question="Как день <прошёл>?")
        env.bot.fail = [TelegramNetworkError(None, "10054")] * 3
        await env.scheduler._send_question(7)
        assert [m["text"] for m in env.bot.sent] == ["Как день &lt;прошёл&gt;?"]
    run(t)


def test_day_starts_at_five():
    assert diary_day(TZ, datetime(2026, 12, 25, 21, 59)) == date(2026, 12, 25)  # 04:59 26-го
    assert diary_day(TZ, datetime(2026, 12, 25, 22, 0)) == date(2026, 12, 26)
    assert human(date(2025, 3, 8), date(2026, 3, 8)) == "8 марта 2025"


def test_old_database_is_upgraded(run, tmp_path):
    db = tmp_path / "old.db"
    with sqlite3.connect(db) as c:
        c.executescript("""
            CREATE TABLE user_settings (user_id INTEGER NOT NULL PRIMARY KEY, enabled BOOLEAN NOT NULL, ask_time_hhmm VARCHAR(5) NOT NULL, tz VARCHAR(64) NOT NULL);
            CREATE TABLE joy_entries (id INTEGER NOT NULL PRIMARY KEY, user_id INTEGER NOT NULL, created_at DATETIME NOT NULL, text TEXT NOT NULL);
            INSERT INTO user_settings VALUES (7, 1, '21:00', 'Europe/Novosibirsk');
            INSERT INTO joy_entries VALUES (1, 7, '2026-02-19 15:06:52.618281', 'старая');
        """)

    async def t(env):
        [e] = await env.joys.list_all(7)
        assert (e.text, e.fav, e.created_at.date()) == ("старая", False, date(2026, 2, 19))
        s = await env.settings.ensure(7)
        assert (s.ask_time_hhmm, s.tz) == ("21:00", TZ)
    run(t, db)
    run(t, db)  # второй запуск ничего не ломает
    with sqlite3.connect(db) as c:  # прежний код бота на обновлённой базе (откат)
        c.execute("INSERT INTO joy_entries (user_id, created_at, text) VALUES (7, '2026-02-20 10:00:00', 'x')")

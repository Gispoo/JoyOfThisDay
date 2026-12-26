import time
from datetime import timedelta

from aiohttp.test_utils import TestClient, TestServer

from app.services.days import diary_day
from app.web import auth
from app.web.server import build_web_app
from conftest import TOKEN

TODAY = diary_day("Asia/Novosibirsk")


async def client(env):
    c = TestClient(TestServer(build_web_app(TOKEN, env.bot, env.joys, env.settings, env.prompts)))
    await c.start_server()

    async def call(method, path, uid=7, init=None, **body):
        r = await c.request(method, "/api" + path, json=body or None, headers={"X-Init-Data": init or auth.sign(uid, TOKEN)})
        return r.status, await r.json()
    return c, call


def test_signature():
    good = auth.sign(7, TOKEN)
    assert auth.user_id(good, TOKEN) == 7
    assert auth.user_id(good, "2:other") is None
    assert auth.user_id(good.replace("7", "8"), TOKEN) is None
    assert auth.user_id(auth.sign(7, TOKEN, int(time.time()) - 90_000), TOKEN) is None
    for junk in ("", "hash=", "hash=я", "user=1&hash=2"):
        assert auth.user_id(junk, TOKEN) is None


def test_entries(run):
    async def t(env):
        c, call = await client(env)
        assert (await call("GET", "/state", init="hash=1"))[0] == 401
        status, e = await call("POST", "/entries", text="  Снег  ", day=TODAY.isoformat())
        assert (status, e["text"], e["fav"]) == (201, "Снег", False)
        path, before = f"/entries/{e['id']}", (TODAY - timedelta(days=40)).isoformat()
        _, e = await call("PATCH", path, text="Первый снег", day=before, fav=True)
        assert e == {"id": e["id"], "text": "Первый снег", "day": before, "fav": True}

        for bad in ({"text": " "}, {"day": "вчера"}, {"day": (TODAY + timedelta(days=1)).isoformat()}, {"fav": "да"}, {"text": "я" * 10_001}):
            assert (await call("PATCH", path, **bad))[0] == 400, bad

        assert (await call("GET", "/state", uid=8))[1]["entries"] == []
        assert (await call("PATCH", path, uid=8, text="взлом"))[0] == 404
        await call("DELETE", path, uid=8)
        assert (await call("GET", "/state"))[1]["entries"] == [e]
        await call("DELETE", path)
        assert (await call("GET", "/state"))[1]["entries"] == []
        await c.close()
    run(t)


def test_settings_change_the_schedule(run):
    async def t(env):
        c, call = await client(env)
        assert (await call("GET", "/state"))[1]["settings"]["time"] == "22:00"
        await call("PATCH", "/settings", time="07:05", question=" Как день? ")
        job = env.scheduler._scheduler.get_job("daily_joy:7")
        assert "hour='7', minute='5'" in str(job.trigger)
        assert (await call("PATCH", "/settings", time="25:00"))[0] == 400
        _, s = await call("PATCH", "/settings", enabled=False, question="")
        assert (s["enabled"], s["question"]) == (False, "")
        assert env.scheduler._scheduler.get_job("daily_joy:7") is None
        await c.close()
    run(t)


def test_export_and_page(run):
    async def t(env):
        c, call = await client(env)
        assert (await call("POST", "/export"))[0] == 400
        await call("POST", "/entries", text="Кофе", day="2026-01-05", fav=True)
        assert (await call("POST", "/export"))[0] == 200
        assert env.bot.sent[0]["chat_id"] == 7
        assert env.bot.sent[0]["file"].data.decode("utf-8-sig") == "5 января 2026\n★ Кофе"
        page = await c.get("/")
        assert page.status == 200 and "default-src 'self'" in page.headers["Content-Security-Policy"]
        assert (await c.get("/static/app.js")).content_type == "text/javascript"
        assert (await c.get("/static/../server.py")).status == 404
        await c.close()
    run(t)

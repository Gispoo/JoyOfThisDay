"""Мини-приложение: статика и API в одном процессе с ботом."""
import logging
import mimetypes
from datetime import date
from pathlib import Path

from aiogram import Bot
from aiogram.types import BufferedInputFile
from aiohttp import web

from app.db.models import JoyEntry, UserSettings
from app.scheduler.scheduler_service import DEFAULT_QUESTION
from app.services.days import diary_day, human
from app.services.joy_service import JoyService
from app.services.prompt_service import PromptService
from app.services.settings_service import SettingsService
from app.web import auth

log = logging.getLogger("joybot.web")
STATIC = Path(__file__).parent / "static"

# Типы Windows берёт из реестра, и там .js бывает text/plain: с nosniff браузер такой скрипт не запустит
for _type, _ext in (("text/javascript", ".js"), ("text/css", ".css"), ("font/woff2", ".woff2")):
    mimetypes.add_type(_type, _ext)

CSP = ("default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; base-uri 'none'; form-action 'none'; "
       "frame-ancestors https://web.telegram.org https://*.telegram.org")


def _entry(e: JoyEntry) -> dict:
    return {"id": e.id, "day": e.created_at.date().isoformat(), "text": e.text, "fav": e.fav}


def _settings(s: UserSettings) -> dict:
    return {"enabled": s.enabled, "time": s.ask_time_hhmm, "question": s.question or "", "standard": DEFAULT_QUESTION}


@web.middleware
async def _guard(request: web.Request, handler):
    try:
        if request.path.startswith("/api/"):
            uid = auth.user_id(request.headers.get("X-Init-Data", ""), request.app["token"])
            if uid is None:
                return web.json_response({"error": "Открой приложение заново из чата с ботом"}, status=401)
            request["uid"] = uid
        response = await handler(request)
    except ValueError as e:  # проверки ввода: текст можно показать человеку
        response = web.json_response({"error": str(e)}, status=400)
    except web.HTTPException:
        raise
    except Exception:
        log.exception("%s %s", request.method, request.path)
        response = web.json_response({"error": "На сервере что-то сломалось, попробуй ещё раз"}, status=500)
    response.headers["Content-Security-Policy"] = CSP
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    # Шрифты не меняются, остальное сверяем по ETag, чтобы после выкладки не жил старый код
    response.headers["Cache-Control"] = (
        "public, max-age=31536000" if request.path.endswith(".woff2")
        else "no-store" if request.path.startswith("/api/") else "no-cache"
    )
    return response


async def _body(request: web.Request) -> dict:
    data = await request.json()
    if not isinstance(data, dict):
        raise ValueError("Неверный запрос")
    return data


def _fields(data: dict, kinds: dict[str, type]) -> dict:
    out = {}
    for name, kind in kinds.items():
        if name in data:
            if not isinstance(data[name], kind):
                raise ValueError(f"Неверное поле {name}")
            out[name] = data[name]
    return out


def build_web_app(token: str, bot: Bot, joys: JoyService, settings: SettingsService, prompts: PromptService) -> web.Application:
    app = web.Application(middlewares=[_guard], client_max_size=256 * 1024)
    app["token"] = token

    async def day_for(uid: int, value: str) -> date:
        try:
            day = date.fromisoformat(value)
        except ValueError:
            raise ValueError("Неверная дата") from None
        s = await settings.ensure(uid)
        if day > diary_day(s.tz):
            raise ValueError("Этот день ещё не наступил")
        return day

    async def state(request):
        uid = request["uid"]
        s = await settings.ensure(uid)
        return web.json_response({
            "today": diary_day(s.tz).isoformat(),
            "entries": [_entry(e) for e in await joys.list_all(uid)],
            "settings": _settings(s),
        })

    async def add(request):
        uid = request["uid"]
        data = _fields(await _body(request), {"text": str, "day": str, "fav": bool})
        entry = await joys.add(uid, data.get("text", ""), await day_for(uid, data.get("day", "")), fav=data.get("fav", False))
        await prompts.clear(uid)
        return web.json_response(_entry(entry), status=201)

    async def change(request):
        uid = request["uid"]
        data = _fields(await _body(request), {"text": str, "day": str, "fav": bool})
        if "day" in data:
            data["day"] = await day_for(uid, data["day"])
        entry = await joys.change(uid, int(request.match_info["id"]), **data)
        if entry is None:
            return web.json_response({"error": "Этой записи уже нет"}, status=404)
        return web.json_response(_entry(entry))

    async def remove(request):
        await joys.delete(request["uid"], int(request.match_info["id"]))
        return web.json_response({"ok": True})

    async def change_settings(request):
        data = _fields(await _body(request), {"enabled": bool, "time": str, "question": str})
        if "time" in data:
            data["ask_time_hhmm"] = data.pop("time")
        return web.json_response(_settings(await settings.change(request["uid"], **data)))

    async def export(request):
        """Файл приходит в чат: скачивать из мини-приложения Telegram умеет не везде."""
        uid = request["uid"]
        entries = list(await joys.list_all(uid))
        if not entries:
            raise ValueError("Записей пока нет")
        today = diary_day((await settings.ensure(uid)).tz)
        lines, last = [], None
        for e in sorted(entries, key=lambda e: (e.created_at.date(), e.id)):
            day = e.created_at.date()
            if day != last:
                lines.append(f"\n{human(day, date.min)}")
                last = day
            lines.append(("★ " if e.fav else "") + e.text)
        file = BufferedInputFile("\n".join(lines).strip().encode("utf-8-sig"), f"dnevnik-{today.isoformat()}.txt")
        await bot.send_document(uid, file, caption=f"Весь дневник, записей: {len(entries)}")
        return web.json_response({"ok": True})

    async def index(_):
        return web.FileResponse(STATIC / "index.html")

    app.add_routes([
        web.get("/", index),
        web.get("/api/state", state),
        web.post("/api/entries", add),
        web.patch(r"/api/entries/{id:\d+}", change),
        web.delete(r"/api/entries/{id:\d+}", remove),
        web.patch("/api/settings", change_settings),
        web.post("/api/export", export),
        web.static("/static", STATIC),
    ])
    return app


async def serve(app: web.Application, host: str, port: int) -> web.AppRunner:
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    await web.TCPSite(runner, host, port).start()
    log.info("Mini app: http://%s:%s", host, port)
    return runner

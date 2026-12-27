"""Чат: бот спрашивает, человек пишет, любой текст становится записью. Всё остальное в мини-приложении."""
from datetime import date, timedelta

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import (
    CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message, ReplyKeyboardRemove,
)

from app.db.models import JoyEntry
from app.services.days import diary_day, human
from app.services.joy_service import JoyService
from app.services.prompt_service import PromptService
from app.services.settings_service import SettingsService

# Кнопки прежнего меню: у кого-то клавиатура ещё висит, и её нажатия не должны попадать в дневник
_OLD_BUTTONS = {
    "Записать радость", "📋 Записи", "🎲 Случайная запись",
    "✅ Напоминания включены", "⛔ Напоминания выключены",
}
_OLD_TIME_BUTTON = "⏰ Время напоминания:"

HELLO = (
    "Каждый день я спрашиваю, что порадовало. Ответь сюда, и запись сохранится. "
    "Писать можно и без вопроса, в любой момент.\n\n"
    "Опечатался — поправь своё сообщение, запись поправится сама. Сменить день, удалить запись, найти старую "
    "и настроить время вопроса можно в приложении: кнопка «Дневник» слева от поля ввода."
)


def saved_kb(entry: JoyEntry, today: date) -> InlineKeyboardMarkup | None:
    """Кнопка нужна, только когда бот сам решил писать за вчера и мог ошибиться."""
    if entry.created_at.date() != today - timedelta(days=1):
        return None
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="Нет, это за сегодня", callback_data=f"day:{entry.id}:{today.isoformat()}"),
    ]])


def build_chat_router(settings_service: SettingsService, joy_service: JoyService, prompt_service: PromptService) -> Router:
    r = Router()
    r.message.filter(F.chat.type == "private")
    r.edited_message.filter(F.chat.type == "private")

    @r.message(Command("start", "menu", "help"))
    async def start(message: Message):
        await settings_service.ensure(message.from_user.id)
        await message.answer(HELLO, reply_markup=ReplyKeyboardRemove())

    @r.message(F.text.in_(_OLD_BUTTONS) | F.text.startswith(_OLD_TIME_BUTTON))
    async def old_button(message: Message):
        await message.answer(
            "Кнопки переехали в приложение: «Дневник» слева от поля ввода. А чтобы записать, просто напиши сюда.",
            reply_markup=ReplyKeyboardRemove(),
        )

    @r.message(F.text.startswith("/"))
    async def unknown_command(message: Message):
        await message.answer("Такой команды нет. Чтобы записать, просто напиши текстом.")

    @r.message(F.text | F.caption)
    async def save(message: Message):
        uid = message.from_user.id
        if await joy_service.get_by_msg(uid, message.message_id):
            return  # Telegram прислал то же сообщение второй раз
        s = await settings_service.ensure(uid)
        today = diary_day(s.tz)
        day = await prompt_service.answer_day(uid, s.tz)
        try:
            entry = await joy_service.add(uid, message.text or message.caption, day, msg_id=message.message_id)
        except ValueError as e:
            await message.answer(str(e))
            return
        await prompt_service.clear(uid)
        note = "" if message.text else "\nСохранил только подпись, картинки и файлы пока не умею."
        await message.answer(f"Записал: {human(day, today)}.{note}", reply_markup=saved_kb(entry, today))

    @r.message()
    async def not_text(message: Message):
        await message.answer("Пока понимаю только текст.")

    @r.edited_message(F.text | F.caption)
    async def edited(message: Message):
        """Поправил сообщение в чате: поправилась и запись."""
        uid = message.from_user.id
        entry = await joy_service.get_by_msg(uid, message.message_id)
        if entry:
            await joy_service.change(uid, entry.id, text=message.text or message.caption)

    @r.callback_query(F.data.startswith("day:"))
    async def move(call: CallbackQuery):
        _, entry_id, day = call.data.split(":")
        entry = await joy_service.change(call.from_user.id, int(entry_id), day=date.fromisoformat(day))
        if entry is None:
            await _edit(call, "Этой записи уже нет.")
            return
        s = await settings_service.ensure(call.from_user.id)
        today = diary_day(s.tz)
        await _edit(call, f"Записал: {human(entry.created_at.date(), today)}.")

    @r.callback_query(F.data.startswith("del:"))  # кнопка «Убрать» под старыми сообщениями
    async def remove(call: CallbackQuery):
        await joy_service.delete(call.from_user.id, int(call.data.split(":")[1]))
        await _edit(call, "Убрал из дневника.")

    @r.callback_query()
    async def old_inline(call: CallbackQuery):
        await call.answer("Это теперь в приложении: кнопка «Дневник» слева от поля ввода.", show_alert=True)

    return r


async def _edit(call: CallbackQuery, text: str) -> None:
    """Меняет ответ бота, кнопки под ним при этом исчезают."""
    try:
        await call.message.edit_text(text)
    except Exception:
        pass  # сообщение уже такое же или слишком старое, запись при этом изменена
    await call.answer()

from aiogram import Router, F
from aiogram.types import CallbackQuery, Message
from aiogram.fsm.context import FSMContext

from app.services.settings_service import SettingsService
from app.services.joy_service import JoyService
from app.bot.states import JoyStates
from collections import defaultdict
from datetime import datetime, timedelta, date

from app.bot.keyboards import (
    list_menu_kb,
    list_view_kb, 
    main_menu_reply_kb,
    time_picker_kb,
    entry_view_kb, delete_confirm_kb,
    BTN_WRITE, BTN_LIST, BTN_RANDOM,
    BTN_TOGGLE_ON, BTN_TOGGLE_OFF,
    BTN_TIME_PREFIX,
)


def _escape_html(s: str) -> str:
    return (s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


def _format_entry(created_at, text: str) -> str:
    dt = created_at.strftime("%Y-%m-%d %H:%M")
    return f"• <b>{dt}</b> — {_escape_html(text)}"


async def _render_list(call: CallbackQuery, title: str, entries) -> None:
    if not entries:
        await call.message.edit_text(f"<b>{title}</b>\n\nПока пусто.", reply_markup=list_menu_kb())
        return

    chunks = []
    cur = f"<b>{title}</b>\n\n"
    for e in entries:
        line = _format_entry(e.created_at, e.text) + "\n"
        if len(cur) + len(line) > 3500:
            chunks.append(cur)
            cur = f"<b>{title}</b>\n\n"
        cur += line
    chunks.append(cur)

    await call.message.edit_text(chunks[0])
    for part in chunks[1:]:
        await call.message.answer(part)


def build_joy_router(settings_service: SettingsService, joy_service: JoyService) -> Router:
    r = Router()

    # --- Reply menu: "Записать радость"
    @r.message(F.text == BTN_WRITE)
    async def joy_write_from_reply(message: Message, state: FSMContext):
        await state.set_state(JoyStates.waiting_joy_text)
        await message.answer("✍️ Напиши радость дня одним сообщением.")

    # --- Inline: "Ответить"
    @r.callback_query(F.data == "joy:write")
    async def joy_write_from_inline(call: CallbackQuery, state: FSMContext):
        await state.set_state(JoyStates.waiting_joy_text)
        await call.message.answer("✍️ Напиши радость дня одним сообщением.")
        await call.answer()

    @r.message(JoyStates.waiting_joy_text, F.text)
    async def joy_text(message: Message, state: FSMContext):
        text = message.text.strip()

        # Если в режиме ввода радости нажали кнопку меню — НЕ записываем, а выполняем действие
        if text in {BTN_LIST, BTN_RANDOM, BTN_WRITE, BTN_TOGGLE_ON, BTN_TOGGLE_OFF} or text.startswith(BTN_TIME_PREFIX):
            await state.clear()

            uid = message.from_user.id

            if text == BTN_LIST:
                await message.answer("📋 Какие записи показать?", reply_markup=list_menu_kb())
                return

            if text == BTN_RANDOM:
                e = await joy_service.random_one(uid)
                if not e:
                    await message.answer("Пока нет записей.")
                else:
                    await message.answer("🎲 Случайная радость:\n\n" + _format_entry(e.created_at, e.text))
                return

            if text.startswith(BTN_TIME_PREFIX):
                s = await settings_service.ensure(uid)
                await message.answer(
                    f"⏰ Выбери время ежедневного вопроса.\nТекущее: <b>{s.ask_time_hhmm}</b>",
                    reply_markup=time_picker_kb(s.ask_time_hhmm),
                )
                return

            if text in {BTN_TOGGLE_ON, BTN_TOGGLE_OFF}:
                s = await settings_service.toggle(uid)
                await message.answer("Готово ✅", reply_markup=main_menu_reply_kb(s.enabled, s.ask_time_hhmm))
                return

            if text == BTN_WRITE:
                await state.set_state(JoyStates.waiting_joy_text)
                await message.answer("✍️ Напиши радость дня одним сообщением.")
                return

        # Обычный текст — записываем как радость
        try:
            await joy_service.add(message.from_user.id, text)
        except ValueError:
            await message.answer("Пусто 😅 Напиши текстом.")
            return

        await state.clear()
        s = await settings_service.ensure(message.from_user.id)
        await message.answer("✅ Записал!", reply_markup=main_menu_reply_kb(s.enabled, s.ask_time_hhmm))

    # --- Reply menu: "Записи"
    @r.message(F.text == BTN_LIST)
    async def list_menu_from_reply(message: Message):
        await message.answer("📋 Какие записи показать?", reply_markup=list_menu_kb())

    # --- Inline: "Посмотреть записи"
    @r.callback_query(F.data == "joy:list_menu")
    async def list_menu(call: CallbackQuery):
        await call.message.edit_text("📋 Какие записи показать?", reply_markup=list_menu_kb())
        await call.answer()

    @r.callback_query(F.data.startswith("joy:list:"))
    async def list_filtered(call: CallbackQuery):
        period = call.data.split(":")[-1]  # all/year/month/week
        await _show_list(call, period=period, joy_service=joy_service)
        await call.answer()

    @r.callback_query(F.data.startswith("joy:list_show:"))
    async def list_show(call: CallbackQuery):
        # joy:list_show:<period>
        period = call.data.split(":", 2)[2]
        await _show_list(call, period=period, joy_service=joy_service)
        await call.answer()

    @r.callback_query(F.data.startswith("joy:edit_mode:"))
    async def edit_mode(call: CallbackQuery):
        # joy:edit_mode:<period>:<offset>
        _, _, period, off_str = call.data.split(":", 3)
        offset = int(off_str)

        # в edit-mode показываем одну запись с навигацией
        await _show_entry(call, period=period, offset=offset, joy_service=joy_service)
        await call.answer()


    @r.callback_query(F.data.startswith("joy:nav:"))
    async def nav(call: CallbackQuery):
        # формат: joy:nav:<period>:<offset>
        _, _, period, off_str = call.data.split(":", 3)
        offset = int(off_str)
        await _show_entry(call, period=period, offset=offset, joy_service=joy_service)
        await call.answer()

    @r.callback_query(F.data == "noop")
    async def noop(call: CallbackQuery):
        await call.answer()

    @r.callback_query(F.data.startswith("joy:del_confirm:"))
    async def del_confirm(call: CallbackQuery):
        # joy:del_confirm:<id>:<period>:<offset>
        _, _, entry_id, period, off = call.data.split(":", 4)
        await call.message.edit_text(
            "🗑 Точно удалить эту запись?",
            reply_markup=delete_confirm_kb(int(entry_id), period, int(off)),
        )
        await call.answer()


    @r.callback_query(F.data.startswith("joy:del:"))
    async def del_do(call: CallbackQuery):
        # joy:del:<id>:<period>:<offset>
        _, _, entry_id, period, off = call.data.split(":", 4)
        entry_id_i = int(entry_id)
        offset_i = int(off)

        await joy_service.delete(call.from_user.id, entry_id_i)

        # после удаления показываем запись на том же offset, но если стало меньше — сдвигаемся назад
        since = _since_for_period(period)
        total, _ = await joy_service.page(call.from_user.id, since=since, limit=1, offset=0)
        if total == 0:
            await call.message.edit_text(f"<b>{_title_for_period(period)}</b>\n\nПока пусто.", reply_markup=list_menu_kb())
            await call.answer("Удалено")
            return

        new_offset = min(offset_i, total - 1)
        await _show_entry(call, period=period, offset=new_offset, joy_service=joy_service)
        await call.answer("Удалено")

    @r.callback_query(F.data.startswith("joy:edit:"))
    async def edit_start(call: CallbackQuery, state: FSMContext):
        # joy:edit:<id>:<period>:<offset>
        _, _, entry_id, period, off = call.data.split(":", 4)

        await state.set_state(JoyStates.waiting_edit_text)
        await state.update_data(entry_id=int(entry_id), period=period, offset=int(off))

        await call.message.answer("✏️ Пришли новый текст для этой радости одним сообщением.")
        await call.answer()


    @r.message(JoyStates.waiting_edit_text, F.text)
    async def edit_finish(message: Message, state: FSMContext):
        data = await state.get_data()
        entry_id = int(data["entry_id"])
        period = data["period"]
        offset = int(data["offset"])

        try:
            await joy_service.update(message.from_user.id, entry_id, message.text)
        except ValueError:
            await message.answer("Пусто 😅 Напиши текстом.")
            return

        await state.clear()

        # После редактирования — показываем меню снизу (reply), а запись обновим отдельным сообщением
        s = await settings_service.ensure(message.from_user.id)
        await message.answer("✅ Обновил!", reply_markup=main_menu_reply_kb(s.enabled, s.ask_time_hhmm))

        # И сразу покажем обновлённую запись (новым сообщением — редактировать нечего, мы из другого контекста)
        # Если хочешь строго редактировать то же сообщение — можно хранить message_id, но это усложнение.
        # Здесь — простая и надёжная схема.
        # Покажем текущий экран по period/offset:
        # (Отправим как новое сообщение с inline-кнопками)
        since = _since_for_period(period)
        total, items = await joy_service.page(message.from_user.id, since=since, limit=1, offset=offset)
        if total == 0 or not items:
            await message.answer(f"<b>{_title_for_period(period)}</b>\n\nПока пусто.", reply_markup=list_menu_kb())
            return
        entry = items[0]
        await message.answer(
            f"<b>{_title_for_period(period)}</b>\n\n{_format_entry(entry.created_at, entry.text)}",
            reply_markup=entry_view_kb(period, offset, total, entry.id),
        )


    # --- Reply menu: "Случайная"
    @r.message(F.text == BTN_RANDOM)
    async def random_from_reply(message: Message):
        e = await joy_service.random_one(message.from_user.id)
        if not e:
            await message.answer("Пока нет записей.")
            return
        await message.answer("🎲 Случайная радость:\n\n" + _format_entry(e.created_at, e.text))

    # --- Inline: random
    @r.callback_query(F.data == "joy:random")
    async def random_one(call: CallbackQuery):
        e = await joy_service.random_one(call.from_user.id)
        if not e:
            await call.message.edit_text("Пока нет записей.")
            await call.answer()
            return

        await call.message.edit_text("🎲 Случайная радость:\n\n" + _format_entry(e.created_at, e.text))
        await call.answer()

    return r

def _since_for_period(period: str) -> datetime | None:
    now = datetime.utcnow()
    if period == "all":
        return None
    if period == "year":
        return now - timedelta(days=365)
    if period == "month":
        return now - timedelta(days=30)
    if period == "week":
        return now - timedelta(days=7)
    return None

def _fmt_date(d: date) -> str:
    return d.strftime("%d.%m.%Y")

def _month_title(dt: datetime) -> str:
    # Можно по-русски попроще без локали:
    months = [
        "Январь", "Февраль", "Март", "Апрель", "Май", "Июнь",
        "Июль", "Август", "Сентябрь", "Октябрь", "Ноябрь", "Декабрь"
    ]
    return f"{months[dt.month - 1]} {dt.year}"

def _period_header(period: str) -> str:
    today = datetime.utcnow().date()
    if period == "week":
        start = today - timedelta(days=7)
        return f"{_fmt_date(start)}–{_fmt_date(today)}"
    if period == "month":
        start = today - timedelta(days=30)
        return f"{_fmt_date(start)}–{_fmt_date(today)}"
    if period == "year":
        start = today - timedelta(days=365)
        return f"{_fmt_date(start)}–{_fmt_date(today)}"
    return ""


def _title_for_period(period: str) -> str:
    return {
        "all": "📋 Все записи",
        "year": "📋 За год",
        "month": "📋 За месяц",
        "week": "📋 За неделю",
    }.get(period, "📋 Записи")

async def _show_entry(call: CallbackQuery, period: str, offset: int, joy_service: JoyService):
    since = _since_for_period(period)
    total, items = await joy_service.page(call.from_user.id, since=since, limit=1, offset=offset)

    title = _title_for_period(period)

    if total == 0 or not items:
        await call.message.edit_text(f"<b>{title}</b>\n\nПока пусто.", reply_markup=list_menu_kb())
        return

    entry = items[0]
    text = f"<b>{title}</b>\n\n{_format_entry(entry.created_at, entry.text)}"
    await call.message.edit_text(text, reply_markup=entry_view_kb(period, offset, total, entry.id))

async def _show_list(call: CallbackQuery, period: str, joy_service: JoyService):
    since = _since_for_period(period)

    # Для all лучше подтянуть побольше, но не бесконечно (Telegram лимит текста).
    limit = 60 if period == "all" else 40
    total, items = await joy_service.page(call.from_user.id, since=since, limit=limit, offset=0)

    title = _title_for_period(period)

    if total == 0:
        await call.message.edit_text(f"<b>{title}</b>\n\nПока пусто.", reply_markup=list_menu_kb())
        return

    lines: list[str] = []

    if period in {"week", "month", "year"}:
        lines.append(f"<b>{title}</b>")
        lines.append(f"Период: <b>{_period_header(period)}</b>\n")
        for e in items:
            lines.append(f"• {_escape_html(e.text)}")
    else:
        # all: группируем по месяцам
        lines.append(f"<b>{title}</b>\n")

        by_month: dict[str, list[str]] = defaultdict(list)
        for e in items:
            by_month[_month_title(e.created_at)].append(f"• {_escape_html(e.text)}")

        # items уже в порядке created_at desc (если repo так делает),
        # но defaultdict не сортирует. Сохраним порядок через проход по items:
        seen = set()
        month_order = []
        for e in items:
            m = _month_title(e.created_at)
            if m not in seen:
                seen.add(m)
                month_order.append(m)

        for m in month_order:
            lines.append(f"<b>{m}</b>")
            lines.extend(by_month[m])
            lines.append("")  # пустая строка между блоками

    if total > len(items):
        lines.append(f"…и ещё <b>{total - len(items)}</b> записей")

    text = "\n".join(lines).strip()
    await call.message.edit_text(text, reply_markup=list_view_kb(period, total))

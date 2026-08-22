from aiogram import Router, F
from aiogram.types import CallbackQuery, Message
from aiogram.fsm.context import FSMContext
from aiogram.filters import StateFilter

from app.services.settings_service import SettingsService
from app.services.joy_service import JoyService
from app.services.prompt_service import PromptService
from app.bot.states import JoyStates
from app.bot.prompt_cleanup import remember_prompt, clear_prompt
from collections import defaultdict
from datetime import datetime, timedelta, date

from app.bot.keyboards import (
    list_menu_kb,
    list_view_kb,
    archive_years_kb,
    archive_months_kb,
    archive_list_view_kb,
    archive_entry_view_kb,
    archive_delete_confirm_kb,
    main_menu_reply_kb,
    time_picker_kb,
    write_date_kb,
    entry_view_kb, delete_confirm_kb,
    BTN_WRITE, BTN_LIST, BTN_RANDOM,
    BTN_TOGGLE_ON, BTN_TOGGLE_OFF,
    BTN_TIME_PREFIX,
)

def _escape_html(s: str) -> str:
    return (s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


def _format_entry(created_at, text: str) -> str:
    return f"<b>{_fmt_date_human(created_at)}</b>\n\n{_escape_html(text)}"


_MENU_BUTTON_TEXTS = {BTN_WRITE, BTN_LIST, BTN_RANDOM, BTN_TOGGLE_ON, BTN_TOGGLE_OFF}


def build_joy_router(settings_service: SettingsService, joy_service: JoyService, prompt_service: PromptService) -> Router:
    r = Router()

    # Если во время ожидания текста/даты нажали кнопку меню — НЕ считаем это
    # ответом на текущий шаг, а выполняем действие кнопки. Общая логика для
    # joy_text и write_custom_date, чтобы кнопки меню работали одинаково
    # на любом промежуточном шаге записи радости.
    async def handle_menu_button_text(message: Message, state: FSMContext, text: str) -> bool:
        if text not in _MENU_BUTTON_TEXTS and not text.startswith(BTN_TIME_PREFIX):
            return False

        uid = message.from_user.id
        await clear_prompt(message.bot, state)
        await state.clear()

        if text == BTN_LIST:
            await message.answer("📋 Какие записи показать?", reply_markup=list_menu_kb())
            return True

        if text == BTN_RANDOM:
            e = await joy_service.random_one(uid)
            if not e:
                await message.answer("Пока нет записей.")
            else:
                await message.answer("🎲 Случайная радость:\n\n" + _format_entry(e.created_at, e.text))
            return True

        if text.startswith(BTN_TIME_PREFIX):
            s = await settings_service.ensure(uid)
            await message.answer(
                f"⏰ Выбери время ежедневного вопроса.\nТекущее: <b>{s.ask_time_hhmm}</b>",
                reply_markup=time_picker_kb(s.ask_time_hhmm),
            )
            return True

        if text in {BTN_TOGGLE_ON, BTN_TOGGLE_OFF}:
            s = await settings_service.toggle(uid)
            await message.answer("Готово ✅", reply_markup=main_menu_reply_kb(s.enabled, s.ask_time_hhmm))
            return True

        if text == BTN_WRITE:
            await message.answer("За какой день запись? 📅", reply_markup=write_date_kb())
            return True

        return False

    @r.message(JoyStates.waiting_joy_text, F.text)
    async def joy_text(message: Message, state: FSMContext):
        text = message.text.strip()
        uid = message.from_user.id

        if await handle_menu_button_text(message, state, text):
            return

        # Обычный текст — записываем как радость (для выбранной даты, если она была выбрана)
        data = await state.get_data()
        for_date = date.fromisoformat(data["for_date"]) if data.get("for_date") else None

        try:
            await joy_service.add(uid, text, for_date=for_date)
            # Чистим также и в prompt_service на случай, если запись пришла по шедуллеру
            await prompt_service.clear(uid)
        except ValueError:
            await message.answer("Пусто 😅 Напиши текстом.")
            return

        await clear_prompt(message.bot, state)
        await state.clear()
        s = await settings_service.ensure(uid)
        await message.answer("✅ Записал!", reply_markup=main_menu_reply_kb(s.enabled, s.ask_time_hhmm))

    # --- Reply menu: "Записать радость" — сперва быстрый выбор даты
    @r.message(F.text == BTN_WRITE)
    async def write_from_menu(message: Message, state: FSMContext):
        await clear_prompt(message.bot, state)
        await state.clear()
        sent = await message.answer("За какой день запись? 📅", reply_markup=write_date_kb())
        await remember_prompt(state, sent)

    # --- Выбор даты: быстрые пресеты (сегодня/вчера/позавчера) или своя дата
    @r.callback_query(F.data.startswith("joy:wdate:"))
    async def write_pick_date(call: CallbackQuery, state: FSMContext):
        value = call.data.split(":", 2)[2]

        if value == "custom":
            await state.set_state(JoyStates.waiting_write_date_custom)
            await call.message.edit_text(
                "Введи дату, например: 15.08, 15.08.2025 или 15 августа"
            )
            await call.answer()
            return

        target_date = (datetime.utcnow() - timedelta(days=int(value))).date()
        prompt = await _enter_write_state(state, prompt_service, call.from_user.id, target_date)
        await call.message.edit_text(prompt)
        await call.answer()

    # --- Своя дата, введённая текстом
    @r.message(JoyStates.waiting_write_date_custom, F.text)
    async def write_custom_date(message: Message, state: FSMContext):
        text = message.text.strip()

        if await handle_menu_button_text(message, state, text):
            return

        target_date = _parse_date_input(text)
        today = datetime.utcnow().date()

        if target_date is None:
            await message.answer("Не понял дату 🤔 Например: 15.08, 15.08.2025 или 15 августа")
            return

        if target_date > today:
            await message.answer("Дата в будущем — так нельзя 🙂 Введи дату не позже сегодняшней.")
            return

        await clear_prompt(message.bot, state)
        prompt = await _enter_write_state(state, prompt_service, message.from_user.id, target_date)
        sent = await message.answer(prompt)
        await remember_prompt(state, sent)

    # --- Reply menu: "Записи"
    @r.message(F.text == BTN_LIST)
    async def list_menu_from_reply(message: Message):
        await message.answer("📋 Какие записи показать?", reply_markup=list_menu_kb())

    # --- Inline: "Посмотреть записи"
    @r.callback_query(F.data == "joy:list_menu")
    async def list_menu(call: CallbackQuery):
        await call.message.edit_text("📋 Какие записи показать?", reply_markup=list_menu_kb())
        await call.answer()

    @r.callback_query(F.data == "joy:archive:years")
    async def archive_years(call: CallbackQuery):
        years = await joy_service.archive_years(call.from_user.id)
        if not years:
            await call.message.edit_text("Записей пока нет.", reply_markup=list_menu_kb())
            await call.answer()
            return

        await call.message.edit_text(
            "📚 Выбери год:",
            reply_markup=archive_years_kb(years),
        )
        await call.answer()

    @r.callback_query(F.data.startswith("joy:archive:year:"))
    async def archive_year(call: CallbackQuery):
        year = int(call.data.split(":")[-1])
        months = await joy_service.archive_months(call.from_user.id, year)

        if not months:
            await call.message.edit_text("За этот год записей нет.", reply_markup=list_menu_kb())
            await call.answer()
            return

        await call.message.edit_text(
            f"📚 {year}\nВыбери месяц:",
            reply_markup=archive_months_kb(year, months),
        )
        await call.answer()

    @r.callback_query(F.data.startswith("joy:archive:month:"))
    async def archive_month(call: CallbackQuery):
        _, _, _, year_str, month_str = call.data.split(":")
        year = int(year_str)
        month = int(month_str)

        await _show_archive_month_list(call, year, month, joy_service)
        await call.answer()

    @r.callback_query(F.data.startswith("joy:arch_edit_mode:"))
    async def archive_edit_mode(call: CallbackQuery):
        _, _, year_str, month_str, off_str = call.data.split(":")
        year = int(year_str)
        month = int(month_str)
        offset = int(off_str)

        await _show_archive_entry(call, year, month, offset, joy_service)
        await call.answer()

    @r.callback_query(F.data.startswith("joy:arch_nav:"))
    async def archive_nav(call: CallbackQuery):
        _, _, year_str, month_str, off_str = call.data.split(":")
        year = int(year_str)
        month = int(month_str)
        offset = int(off_str)

        await _show_archive_entry(call, year, month, offset, joy_service)
        await call.answer()

    @r.callback_query(F.data.startswith("joy:arch_list_show:"))
    async def archive_list_show(call: CallbackQuery):
        _, _, year_str, month_str = call.data.split(":")
        year = int(year_str)
        month = int(month_str)

        await _show_archive_month_list(call, year, month, joy_service)
        await call.answer()

    @r.callback_query(F.data.startswith("joy:arch_del_confirm:"))
    async def archive_del_confirm(call: CallbackQuery):
        _, _, entry_id, year_str, month_str, off_str = call.data.split(":")
        await call.message.edit_text(
            "🗑 Точно удалить эту запись?",
            reply_markup=archive_delete_confirm_kb(
                int(entry_id),
                int(year_str),
                int(month_str),
                int(off_str),
            ),
        )
        await call.answer()

    @r.callback_query(F.data.startswith("joy:arch_del:"))
    async def archive_del(call: CallbackQuery):
        _, _, entry_id, year_str, month_str, off_str = call.data.split(":")
        entry_id_i = int(entry_id)
        year = int(year_str)
        month = int(month_str)
        offset = int(off_str)

        await joy_service.delete(call.from_user.id, entry_id_i)

        total, _ = await joy_service.page_month_exact(call.from_user.id, year, month, limit=1, offset=0)
        if total == 0:
            await call.message.edit_text("За этот месяц записей больше нет.", reply_markup=list_menu_kb())
            await call.answer("Удалено")
            return

        new_offset = min(offset, total - 1)
        await _show_archive_entry(call, year, month, new_offset, joy_service)
        await call.answer("Удалено")

    @r.callback_query(F.data.startswith("joy:arch_edit:"))
    async def archive_edit_start(call: CallbackQuery, state: FSMContext):
        _, _, entry_id, year_str, month_str, off_str = call.data.split(":")

        await state.set_state(JoyStates.waiting_edit_text)
        await state.update_data(
            entry_id=int(entry_id),
            archive_year=int(year_str),
            archive_month=int(month_str),
            archive_offset=int(off_str),
            is_archive_edit=True,
        )

        sent = await call.message.answer("✏️ Пришли новый текст для этой радости одним сообщением.")
        await remember_prompt(state, sent)
        await call.answer()

    @r.callback_query(F.data.startswith("joy:list:"))
    async def list_filtered(call: CallbackQuery):
        period = call.data.split(":")[-1]
        await _show_list(call, period=period, joy_service=joy_service)
        await call.answer()

    @r.callback_query(F.data.startswith("joy:list_show:"))
    async def list_show(call: CallbackQuery):
        period = call.data.split(":", 2)[2]
        await _show_list(call, period=period, joy_service=joy_service)
        await call.answer()

    @r.callback_query(F.data.startswith("joy:edit_mode:"))
    async def edit_mode(call: CallbackQuery):
        _, _, period, off_str = call.data.split(":", 3)
        offset = int(off_str)

        await _show_entry(call, period=period, offset=offset, joy_service=joy_service)
        await call.answer()

    @r.callback_query(F.data.startswith("joy:nav:"))
    async def nav(call: CallbackQuery):
        _, _, period, off_str = call.data.split(":", 3)
        offset = int(off_str)
        await _show_entry(call, period=period, offset=offset, joy_service=joy_service)
        await call.answer()

    @r.callback_query(F.data == "noop")
    async def noop(call: CallbackQuery):
        await call.answer()

    @r.callback_query(F.data.startswith("joy:del_confirm:"))
    async def del_confirm(call: CallbackQuery):
        _, _, entry_id, period, off = call.data.split(":", 4)
        await call.message.edit_text(
            "🗑 Точно удалить эту запись?",
            reply_markup=delete_confirm_kb(int(entry_id), period, int(off)),
        )
        await call.answer()

    @r.callback_query(F.data.startswith("joy:del:"))
    async def del_do(call: CallbackQuery):
        _, _, entry_id, period, off = call.data.split(":", 4)
        entry_id_i = int(entry_id)
        offset_i = int(off)

        await joy_service.delete(call.from_user.id, entry_id_i)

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
        _, _, entry_id, period, off = call.data.split(":", 4)

        await state.set_state(JoyStates.waiting_edit_text)
        await state.update_data(entry_id=int(entry_id), period=period, offset=int(off))

        sent = await call.message.answer("✏️ Пришли новый текст для этой радости одним сообщением.")
        await remember_prompt(state, sent)
        await call.answer()

    @r.message(JoyStates.waiting_edit_text, F.text)
    async def edit_finish(message: Message, state: FSMContext):
        data = await state.get_data()
        is_archive_edit = data.get("is_archive_edit", False)
        entry_id = int(data["entry_id"])
        period = data.get("period", "all")
        offset = int(data.get("offset", 0))

        try:
            await joy_service.update(message.from_user.id, entry_id, message.text)
        except ValueError:
            await message.answer("Пусто 😅 Напиши текстом.")
            return

        await clear_prompt(message.bot, state)
        await state.clear()

        s = await settings_service.ensure(message.from_user.id)
        await message.answer("✅ Обновил!", reply_markup=main_menu_reply_kb(s.enabled, s.ask_time_hhmm))

        if is_archive_edit:
            year = int(data["archive_year"])
            month = int(data["archive_month"])
            offset = int(data["archive_offset"])

            total, items = await joy_service.page_month_exact(message.from_user.id, year, month, limit=1, offset=offset)
            if total == 0 or not items:
                await message.answer("За этот месяц записей больше нет.", reply_markup=list_menu_kb())
                return

            entry = items[0]
            day = entry.created_at.strftime("%d")
            await message.answer(
                f"<b>Записи за {_month_name_full(month)} {year}</b>\n\n<b>{day}</b> — {_escape_html(entry.text)}",
                reply_markup=archive_entry_view_kb(year, month, offset, total, entry.id),
            )
            return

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
        await message.answer(
            f"🎲 Случайная запись\n\n"
            f"<b>{_fmt_date_human(e.created_at)}</b>\n\n"
            f"{_escape_html(e.text)}"
        )

    # --- Inline: random
    @r.callback_query(F.data == "joy:random")
    async def random_one(call: CallbackQuery):
        e = await joy_service.random_one(call.from_user.id)
        if not e:
            await call.message.edit_text("Пока нет записей.")
            await call.answer()
            return

        await call.message.edit_text(
            f"🎲 Случайная запись\n\n"
            f"<b>{_fmt_date_human(e.created_at)}</b>\n\n"
            f"{_escape_html(e.text)}"
        )
        await call.answer()

    # Резервный хэндлер: реагирует только на "свободный" текст — без активного
    # FSM-состояния и без текста кнопок меню (иначе он перехватывал бы сообщения,
    # предназначенные для других хэндлеров: ввод времени, редактирование записи,
    # переключатель напоминаний и т.д.)
    @r.message(
        StateFilter(None),
        F.text,
        ~F.text.in_(_MENU_BUTTON_TEXTS),
        ~F.text.startswith(BTN_TIME_PREFIX),
    )
    async def handle_rest_text(message: Message):
        uid = message.from_user.id
        text = message.text.strip()

        if await prompt_service.is_pending(uid):
            await joy_service.add(uid, text)
            await prompt_service.clear(uid)
            s = await settings_service.ensure(uid)
            await message.answer("✅ Записал!", reply_markup=main_menu_reply_kb(s.enabled, s.ask_time_hhmm))
        else:
            s = await settings_service.ensure(uid)
            await message.answer("Используй меню для управления записями 🙂", reply_markup=main_menu_reply_kb(s.enabled, s.ask_time_hhmm))

    return r

async def _enter_write_state(state: FSMContext, prompt_service: PromptService, uid: int, target_date: date) -> str:
    await state.set_state(JoyStates.waiting_joy_text)
    await state.update_data(for_date=target_date.isoformat())
    await prompt_service.mark_pending(uid)
    return f"✍️ Напиши, что порадовало ({_date_label(target_date)}), одним сообщением."


def _date_label(d: date) -> str:
    diff = (datetime.utcnow().date() - d).days
    if diff == 0:
        return "сегодня"
    if diff == 1:
        return "вчера"
    if diff == 2:
        return "позавчера"
    return _fmt_date_human(d)


# Стем — минимальная часть слова, по которой узнаём месяц: покрывает и родительный
# падеж ("1 августа"), и именительный ("август"), и сокращения ("авг"). "март" стоит
# раньше "ма", чтобы "марта"/"март" не попали в веточку мая.
_MONTH_STEMS = [
    ("янв", 1), ("февр", 2), ("март", 3), ("апрел", 4), ("июн", 6), ("июл", 7),
    ("авг", 8), ("сент", 9), ("окт", 10), ("нояб", 11), ("дек", 12), ("ма", 5),
]


def _match_month_word(word: str) -> int | None:
    word = word.lower()
    for stem, month in _MONTH_STEMS:
        if word.startswith(stem):
            return month
    return None


def _parse_date_input(text: str) -> date | None:
    text = text.strip()
    today = datetime.utcnow().date()

    # "1 августа" / "01 августа 2025" — день словом-месяцем, год не обязателен
    parts = text.split()
    if len(parts) in (2, 3) and parts[0].isdigit():
        month = _match_month_word(parts[1])
        if month is not None:
            try:
                day = int(parts[0])
                if len(parts) == 3 and parts[2].isdigit():
                    return date(int(parts[2]), month, day)
                candidate = date(today.year, month, day)
                if candidate > today:
                    candidate = date(today.year - 1, month, day)
                return candidate
            except ValueError:
                return None

    # "1.08" / "01.08" / "1.8" / "01.8" / с годом или без — strptime сам терпим
    # к отсутствию ведущего нуля в дне и месяце
    for fmt in ("%d.%m.%Y", "%d.%m.%y", "%d.%m"):
        try:
            parsed = datetime.strptime(text, fmt)
        except ValueError:
            continue

        if fmt != "%d.%m":
            return parsed.date()

        # Без года — берём текущий, а если получилось в будущем, откатываемся на год назад
        candidate = parsed.replace(year=today.year).date()
        if candidate > today:
            candidate = parsed.replace(year=today.year - 1).date()
        return candidate

    return None


def _since_for_period(period: str) -> datetime | None:
    now = datetime.utcnow()
    if period == "all":
        return None
    if period == "year":
        return now - timedelta(days=365)
    if period == "month":
        return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    if period == "week":
        return now - timedelta(days=7)
    return None

def _fmt_date(d: date) -> str:
    return d.strftime("%d.%m.%Y")

def _fmt_date_human(dt: datetime) -> str:
    months = {
        1: "января", 2: "февраля", 3: "марта", 4: "апреля",
        5: "мая", 6: "июня", 7: "июля", 8: "августа",
        9: "сентября", 10: "октября", 11: "ноября", 12: "декабря",
    }
    return f"{dt.strftime('%d')} {months[dt.month]} {dt.year}"

def _month_title(dt: datetime) -> str:
    months = [
        "Январь", "Февраль", "Март", "Апрель", "Май", "Июнь",
        "Июль", "Август", "Сентябрь", "Октябрь", "Ноябрь", "Декабрь"
    ]
    return f"{months[dt.month - 1]} {dt.year}"

def _month_title_genitive(dt: datetime) -> str:
    months = [
        "январь", "февраль", "март", "апрель", "май", "июнь",
        "июль", "август", "сентябрь", "октябрь", "ноябрь", "декабрь"
    ]
    return f"{months[dt.month - 1].capitalize()} {dt.year}"

def _month_name_full(month: int) -> str:
    names = {
        1: "Январь", 2: "Февраль", 3: "Март", 4: "Апрель",
        5: "Май", 6: "Июнь", 7: "Июль", 8: "Август",
        9: "Сентябрь", 10: "Октябрь", 11: "Ноябрь", 12: "Декабрь",
    }
    return names[month]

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

def _weekday_short(dt: datetime) -> str:
    names = {0: "пн", 1: "вт", 2: "ср", 3: "чт", 4: "пт", 5: "сб", 6: "вс"}
    return names[dt.weekday()]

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

    limit = 60 if period == "all" else 40
    total, items = await joy_service.page(call.from_user.id, since=since, limit=limit, offset=0)

    title = _title_for_period(period)

    if total == 0:
        await call.message.edit_text(f"<b>{title}</b>\n\nПока пусто.", reply_markup=list_menu_kb())
        return

    lines: list[str] = []

    if period == "month":
        month_items = sorted(items, key=lambda e: e.created_at)
        if month_items:
            lines.append(f"<b>Записи за {_month_title_genitive(month_items[0].created_at)}</b>\n")
        else:
            lines.append("<b>Записи за месяц</b>\n")

        for e in month_items:
            day = e.created_at.strftime("%d")
            lines.append(f"<b>{day}</b> — {_escape_html(e.text)}")

    elif period == "week":
        week_items = sorted(items, key=lambda e: e.created_at)
        lines.append("<b>Записи за текущую неделю</b>\n")
        for e in week_items:
            weekday = _weekday_short(e.created_at)
            lines.append(f"<b>{weekday}</b> — {_escape_html(e.text)}")

    elif period == "year":
        year_items = sorted(items, key=lambda e: e.created_at)
        lines.append(f"<b>{title}</b>")
        lines.append(f"Период: <b>{_period_header(period)}</b>\n")
        for e in year_items:
            lines.append(f"• {_escape_html(e.text)}")
    else:
        lines.append(f"<b>{title}</b>\n")
        by_month: dict[str, list[str]] = defaultdict(list)
        for e in items:
            by_month[_month_title(e.created_at)].append(f"• {_escape_html(e.text)}")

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
            lines.append("")

    if total > len(items):
        lines.append(f"…и ещё <b>{total - len(items)}</b> записей")

    text = "\n".join(lines).strip()
    await call.message.edit_text(text, reply_markup=list_view_kb(period, total))

async def _show_archive_month_list(call: CallbackQuery, year: int, month: int, joy_service: JoyService):
    items = await joy_service.list_month_exact(call.from_user.id, year, month)

    if not items:
        await call.message.edit_text("За этот месяц записей нет.", reply_markup=list_menu_kb())
        return

    lines = [f"<b>Записи за {_month_name_full(month)} {year}</b>\n"]
    for e in items:
        day = e.created_at.strftime("%d")
        lines.append(f"<b>{day}</b> — {_escape_html(e.text)}")

    text = "\n".join(lines)
    await call.message.edit_text(text, reply_markup=archive_list_view_kb(year, month, len(items)))

async def _show_archive_entry(call: CallbackQuery, year: int, month: int, offset: int, joy_service: JoyService):
    total, items = await joy_service.page_month_exact(call.from_user.id, year, month, limit=1, offset=offset)

    if total == 0 or not items:
        await call.message.edit_text("За этот месяц записей нет.", reply_markup=list_menu_kb())
        return

    entry = items[0]
    day = entry.created_at.strftime("%d")
    text = f"<b>Записи за {_month_name_full(month)} {year}</b>\n\n<b>{day}</b> — {_escape_html(entry.text)}"
    await call.message.edit_text(text, reply_markup=archive_entry_view_kb(year, month, offset, total, entry.id))
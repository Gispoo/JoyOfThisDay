from aiogram.types import (
    InlineKeyboardMarkup, InlineKeyboardButton,
    ReplyKeyboardMarkup, KeyboardButton
)

# Тексты кнопок Reply-меню (важно: по ним матчимся в handlers)
BTN_WRITE = "Записать радость"
BTN_LIST = "📋 Записи"
BTN_RANDOM = "🎲 Случайная запись"
BTN_TIME_PREFIX = "⏰ Время напоминания:"
BTN_TOGGLE_ON = "✅ Напоминания включены"
BTN_TOGGLE_OFF = "⛔ Напоминания выключены"


def main_menu_reply_kb(enabled: bool, ask_time_hhmm: str) -> ReplyKeyboardMarkup:
    toggle = BTN_TOGGLE_ON if enabled else BTN_TOGGLE_OFF
    time_btn = f"{BTN_TIME_PREFIX} {ask_time_hhmm}"

    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=BTN_WRITE), KeyboardButton(text=BTN_LIST)],
            [KeyboardButton(text=BTN_RANDOM), KeyboardButton(text=time_btn)],
            [KeyboardButton(text=toggle)],
        ],
        resize_keyboard=True,
        is_persistent=True,
        input_field_placeholder="Запиши радость дня или выбери действие 👇",
    )


def list_menu_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="Все", callback_data="joy:list:all"),
            InlineKeyboardButton(text="Год", callback_data="joy:list:year"),
            InlineKeyboardButton(text="Месяц", callback_data="joy:list:month"),
            InlineKeyboardButton(text="Неделя", callback_data="joy:list:week"),
        ],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data="menu:open")],
    ])


def ask_now_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✍️ Ответить", callback_data="joy:write")],
        [InlineKeyboardButton(text="🏠 Меню", callback_data="menu:open")],
    ])


def time_picker_kb(current_hhmm: str) -> InlineKeyboardMarkup:
    presets = ["20:00", "21:00", "22:00", "23:00", "09:00"]
    rows = [[InlineKeyboardButton(
        text=("• " if t == current_hhmm else "") + t,
        callback_data=f"settings:time_set:{t}"
    )] for t in presets]

    rows.append([InlineKeyboardButton(text="⌨️ Ввести другое время", callback_data="settings:time_custom")])
    rows.append([InlineKeyboardButton(text="⬅️ Назад", callback_data="menu:open")])
    return InlineKeyboardMarkup(inline_keyboard=rows)

def entry_view_kb(period: str, offset: int, total: int, entry_id: int) -> InlineKeyboardMarkup:
    prev_off = max(0, offset - 1)
    next_off = min(max(0, total - 1), offset + 1)

    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="◀︎", callback_data=f"joy:nav:{period}:{prev_off}"),
            InlineKeyboardButton(text=f"{offset+1}/{max(total,1)}", callback_data="noop"),
            InlineKeyboardButton(text="▶︎", callback_data=f"joy:nav:{period}:{next_off}"),
        ],
        [
            InlineKeyboardButton(text="✏️ Редактировать", callback_data=f"joy:edit:{entry_id}:{period}:{offset}"),
            InlineKeyboardButton(text="🗑 Удалить", callback_data=f"joy:del_confirm:{entry_id}:{period}:{offset}"),
        ],
        [
            InlineKeyboardButton(text="📋 К списку", callback_data=f"joy:list_show:{period}"),
            InlineKeyboardButton(text="⬅️ Назад", callback_data="menu:open"),
        ],
    ])

def delete_confirm_kb(entry_id: int, period: str, offset: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="✅ Да, удалить", callback_data=f"joy:del:{entry_id}:{period}:{offset}"),
            InlineKeyboardButton(text="❌ Отмена", callback_data=f"joy:nav:{period}:{offset}"),
        ],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data="menu:open")],
    ])

def list_view_kb(period: str, total: int) -> InlineKeyboardMarkup:
    # period: all/year/month/week
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"✏️ Редактировать ({total})", callback_data=f"joy:edit_mode:{period}:0")],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data="menu:open")],
    ])

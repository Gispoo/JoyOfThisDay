from aiogram import Router, F
from aiogram.types import CallbackQuery, Message
from aiogram.fsm.context import FSMContext

from app.services.settings_service import SettingsService
from app.bot.keyboards import main_menu_reply_kb, time_picker_kb, BTN_TIME_PREFIX, BTN_TOGGLE_ON, BTN_TOGGLE_OFF
from app.bot.states import JoyStates
from app.bot.prompt_cleanup import remember_prompt, clear_prompt


def _is_valid_hhmm(hhmm: str) -> bool:
    try:
        hh, mm = hhmm.split(":")
        if len(hh) != 2 or len(mm) != 2:
            return False
        hh_i, mm_i = int(hh), int(mm)
        return 0 <= hh_i <= 23 and 0 <= mm_i <= 59
    except Exception:
        return False


def build_settings_router(settings_service: SettingsService) -> Router:
    r = Router()

    # Reply menu: toggle
    @r.message(F.text.in_({BTN_TOGGLE_ON, BTN_TOGGLE_OFF}))
    async def toggle_from_reply(message: Message):
        s = await settings_service.toggle(message.from_user.id)
        await message.answer("Готово ✅", reply_markup=main_menu_reply_kb(s.enabled, s.ask_time_hhmm))

    # Inline toggle
    @r.callback_query(F.data == "settings:toggle")
    async def toggle_inline(call: CallbackQuery):
        s = await settings_service.toggle(call.from_user.id)
        # сворачиваем inline-меню
        try:
            await call.message.edit_reply_markup(reply_markup=None)
        except Exception:
            pass
        await call.message.answer("Готово ✅", reply_markup=main_menu_reply_kb(s.enabled, s.ask_time_hhmm))
        await call.answer()

    # Reply menu: time
    @r.message(F.text.startswith(BTN_TIME_PREFIX))
    async def time_menu_from_reply(message: Message, state: FSMContext):
        await state.clear()
        s = await settings_service.ensure(message.from_user.id)
        await message.answer(
            f"⏰ Выбери время ежедневного вопроса.\nТекущее: <b>{s.ask_time_hhmm}</b>",
            reply_markup=time_picker_kb(s.ask_time_hhmm),
        )


    # Inline time menu
    @r.callback_query(F.data == "settings:time")
    async def time_menu_inline(call: CallbackQuery, state: FSMContext):
        await state.clear()
        s = await settings_service.ensure(call.from_user.id)
        await call.message.edit_text(
            f"⏰ Выбери время ежедневного вопроса.\nТекущее: <b>{s.ask_time_hhmm}</b>",
            reply_markup=time_picker_kb(s.ask_time_hhmm),
        )
        await call.answer()

    @r.callback_query(F.data.startswith("settings:time_set:"))
    async def time_set(call: CallbackQuery):
        prefix = "settings:time_set:"
        hhmm = call.data.removeprefix(prefix)

        if not _is_valid_hhmm(hhmm):
            await call.answer("Неверный формат", show_alert=True)
            return

        s = await settings_service.set_time(call.from_user.id, hhmm)

        # Закрываем inline-меню и обновляем reply-меню снизу
        try:
            await call.message.edit_reply_markup(reply_markup=None)
        except Exception:
            pass

        await call.message.answer("✅ Время обновлено", reply_markup=main_menu_reply_kb(s.enabled, s.ask_time_hhmm))
        await call.answer()

    @r.callback_query(F.data == "settings:time_custom")
    async def time_custom(call: CallbackQuery, state: FSMContext):
        await state.set_state(JoyStates.waiting_custom_time)
        sent = await call.message.answer("⌨️ Введи время в формате HH:MM (например 22:00).")
        await remember_prompt(state, sent)
        await call.answer()

    @r.message(JoyStates.waiting_custom_time, F.text)
    async def time_custom_text(message: Message, state: FSMContext):
        hhmm = message.text.strip()
        if not _is_valid_hhmm(hhmm):
            await message.answer("❌ Неверный формат. Пример: 22:00")
            return

        s = await settings_service.set_time(message.from_user.id, hhmm)
        await clear_prompt(message.bot, state)
        await state.clear()
        await message.answer("✅ Время сохранено", reply_markup=main_menu_reply_kb(s.enabled, s.ask_time_hhmm))

    return r

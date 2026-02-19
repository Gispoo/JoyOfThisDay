from aiogram import Router, F
from aiogram.types import Message, CallbackQuery
from aiogram.fsm.context import FSMContext

from app.services.settings_service import SettingsService
from app.bot.keyboards import main_menu_reply_kb


def build_menu_router(settings_service: SettingsService) -> Router:
    r = Router()

    @r.message(F.text.in_({"/start", "start", "меню", "menu", "Menu"}))
    async def start(message: Message, state: FSMContext):
        await state.clear()
        s = await settings_service.ensure(message.from_user.id)
        await message.answer(
            "Рад видеть тебя ✨\n"
            "Каждый день я буду спрашивать о радости дня и бережно хранить твои записи.\n\n"
            "Чтобы начать — нажми «Записать радость».",
            reply_markup=main_menu_reply_kb(s.enabled, s.ask_time_hhmm),
        )

    # Кнопка “Назад/Меню” из inline-менюшек
    @r.callback_query(F.data == "menu:open")
    async def menu_open(call: CallbackQuery, state: FSMContext):
        await state.clear()

        # 1) Убираем inline-кнопки у текущего сообщения (не шлём новое)
        try:
            await call.message.edit_reply_markup(reply_markup=None)
        except Exception:
            pass

        # 2) (Опционально) Можно обновить текст этого же сообщения,
        # чтобы было понятно, что дальше делать, но без новых сообщений
        try:
            await call.message.edit_text("Ок. Главное меню — снизу 👇")
        except Exception:
            # Если edit_text нельзя (например, тот же текст) — молча игнорируем
            pass

        await call.answer()

    return r

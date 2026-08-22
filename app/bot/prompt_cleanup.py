from aiogram import Bot
from aiogram.fsm.context import FSMContext
from aiogram.types import Message

_PROMPT_KEY = "prompt_msg"


async def remember_prompt(state: FSMContext, message: Message) -> None:
    """Запомнить сообщение бота, которое ждёт ответа пользователя — чтобы потом
    удалить его и не захламлять чат старыми вопросами."""
    await state.update_data(**{_PROMPT_KEY: [message.chat.id, message.message_id]})


async def clear_prompt(bot: Bot, state: FSMContext) -> None:
    """Удалить ранее запомненное сообщение-вопрос, если оно есть."""
    data = await state.get_data()
    ref = data.get(_PROMPT_KEY)
    if not ref:
        return

    chat_id, message_id = ref
    await state.update_data(**{_PROMPT_KEY: None})
    try:
        await bot.delete_message(chat_id, message_id)
    except Exception:
        pass

from aiogram.fsm.state import StatesGroup, State


class JoyStates(StatesGroup):
    waiting_joy_text = State()
    waiting_write_date_custom = State()
    waiting_custom_time = State()
    waiting_edit_text = State()


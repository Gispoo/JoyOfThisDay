from aiogram import Router

from app.bot.handlers.chat import build_chat_router
from app.services.joy_service import JoyService
from app.services.prompt_service import PromptService
from app.services.settings_service import SettingsService


def build_root_router(settings_service: SettingsService, joy_service: JoyService, prompt_service: PromptService) -> Router:
    root = Router()
    root.include_router(build_chat_router(settings_service, joy_service, prompt_service))
    return root

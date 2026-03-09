from aiogram import Router

from app.services.settings_service import SettingsService
from app.services.joy_service import JoyService
from app.scheduler.scheduler_service import SchedulerService
from app.services.prompt_service import PromptService

from app.bot.handlers.menu import build_menu_router
from app.bot.handlers.joy import build_joy_router
from app.bot.handlers.settings import build_settings_router


def build_root_router(
    settings_service: SettingsService,
    joy_service: JoyService,
    scheduler_service: SchedulerService,
    prompt_service: PromptService,
) -> Router:
    root = Router()
    root.include_router(build_menu_router(settings_service))
    root.include_router(build_joy_router(settings_service, joy_service, prompt_service))
    root.include_router(build_settings_router(settings_service))
    return root
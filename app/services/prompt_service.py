from datetime import date, timedelta

from app.repositories.interfaces import IPendingPromptRepo
from app.services.days import diary_day


class PromptService:
    def __init__(self, repo: IPendingPromptRepo):
        self._repo = repo

    async def mark_pending(self, user_id: int) -> None:
        await self._repo.set_pending(user_id)

    async def clear(self, user_id: int) -> None:
        await self._repo.clear_pending(user_id)

    async def answer_day(self, user_id: int, tz: str) -> date:
        """За какой день писать ответ: на вчерашний вопрос, оставшийся без ответа, за вчера, иначе за сегодня."""
        today = diary_day(tz)
        asked = await self._repo.asked_at(user_id)
        if asked is not None and diary_day(tz, asked) == today - timedelta(days=1):
            return today - timedelta(days=1)
        return today

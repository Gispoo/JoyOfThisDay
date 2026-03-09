from app.repositories.interfaces import IPendingPromptRepo

class PromptService:
    def __init__(self, repo: IPendingPromptRepo):
        self._repo = repo

    async def mark_pending(self, user_id: int) -> None:
        await self._repo.set_pending(user_id)

    async def is_pending(self, user_id: int) -> bool:
        return await self._repo.has_pending(user_id)

    async def clear(self, user_id: int) -> None:
        await self._repo.clear_pending(user_id)
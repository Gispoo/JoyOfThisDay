from datetime import datetime
from typing import Optional

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import async_sessionmaker, AsyncSession

from app.db.models import PendingJoyPrompt
from app.repositories.interfaces import IPendingPromptRepo


class SqlAlchemyPendingPromptRepo(IPendingPromptRepo):
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]):
        self._sf = session_factory

    async def set_pending(self, user_id: int) -> None:
        async with self._sf() as s:
            obj = await s.get(PendingJoyPrompt, user_id)
            if obj:
                obj.asked_at = datetime.utcnow()
            else:
                s.add(PendingJoyPrompt(user_id=user_id))
            await s.commit()

    async def asked_at(self, user_id: int) -> Optional[datetime]:
        async with self._sf() as s:
            obj = await s.get(PendingJoyPrompt, user_id)
            return obj.asked_at if obj else None

    async def clear_pending(self, user_id: int) -> None:
        async with self._sf() as s:
            await s.execute(delete(PendingJoyPrompt).where(PendingJoyPrompt.user_id == user_id))
            await s.commit()

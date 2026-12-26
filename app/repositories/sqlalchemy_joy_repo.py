from datetime import date, datetime
from typing import Any, Optional, Sequence

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, AsyncSession

from app.db.models import JoyEntry
from app.repositories.interfaces import IJoyRepo


class SqlAlchemyJoyRepo(IJoyRepo):
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]):
        self._sf = session_factory

    async def add(self, user_id: int, text: str, day: date, fav: bool = False, msg_id: Optional[int] = None) -> JoyEntry:
        async with self._sf() as s:
            entry = JoyEntry(
                user_id=user_id, text=text, fav=fav, msg_id=msg_id,
                created_at=datetime.combine(day, datetime.utcnow().time()),
            )
            s.add(entry)
            await s.commit()
            return entry

    async def list_all(self, user_id: int) -> Sequence[JoyEntry]:
        """Новые дни сверху, внутри дня в порядке записи."""
        async with self._sf() as s:
            stmt = (
                select(JoyEntry)
                .where(JoyEntry.user_id == user_id)
                .order_by(func.date(JoyEntry.created_at).desc(), JoyEntry.id)
            )
            return (await s.execute(stmt)).scalars().all()

    async def _one(self, s: AsyncSession, user_id: int, *where) -> Optional[JoyEntry]:
        return (await s.execute(select(JoyEntry).where(JoyEntry.user_id == user_id, *where))).scalars().first()

    async def get(self, user_id: int, entry_id: int) -> Optional[JoyEntry]:
        async with self._sf() as s:
            return await self._one(s, user_id, JoyEntry.id == entry_id)

    async def get_by_msg(self, user_id: int, msg_id: int) -> Optional[JoyEntry]:
        async with self._sf() as s:
            return await self._one(s, user_id, JoyEntry.msg_id == msg_id)

    async def change(self, user_id: int, entry_id: int, **values: Any) -> Optional[JoyEntry]:
        async with self._sf() as s:
            entry = await self._one(s, user_id, JoyEntry.id == entry_id)
            if entry is None:
                return None
            day = values.pop("day", None)
            if day is not None:
                entry.created_at = datetime.combine(day, entry.created_at.time())
            for name, value in values.items():
                setattr(entry, name, value)
            await s.commit()
            return entry

    async def delete(self, user_id: int, entry_id: int) -> bool:
        async with self._sf() as s:
            res = await s.execute(delete(JoyEntry).where(JoyEntry.user_id == user_id, JoyEntry.id == entry_id))
            await s.commit()
            return res.rowcount > 0

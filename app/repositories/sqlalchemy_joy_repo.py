import random
from typing import Optional, Sequence
from datetime import datetime, date

from sqlalchemy import select, func, delete, update
from sqlalchemy.ext.asyncio import async_sessionmaker, AsyncSession

from app.db.models import JoyEntry
from app.repositories.interfaces import IJoyRepo


class SqlAlchemyJoyRepo(IJoyRepo):
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]):
        self._sf = session_factory

    async def add(self, user_id: int, text: str, for_date: Optional[date] = None) -> JoyEntry:
        async with self._sf() as s:
            if for_date is not None:
                created_at = datetime.combine(for_date, datetime.utcnow().time())
                entry = JoyEntry(user_id=user_id, text=text, created_at=created_at)
            else:
                entry = JoyEntry(user_id=user_id, text=text)
            s.add(entry)
            await s.commit()
            await s.refresh(entry)
            return entry

    async def list_by_period(self, user_id: int, since: Optional[datetime]) -> Sequence[JoyEntry]:
        async with self._sf() as s:
            stmt = select(JoyEntry).where(JoyEntry.user_id == user_id)
            if since is not None:
                stmt = stmt.where(JoyEntry.created_at >= since)
            stmt = stmt.order_by(JoyEntry.created_at.desc())
            return (await s.execute(stmt)).scalars().all()

    async def random_one(self, user_id: int) -> Optional[JoyEntry]:
        async with self._sf() as s:
            total = (await s.execute(
                select(func.count()).select_from(JoyEntry).where(JoyEntry.user_id == user_id)
            )).scalar_one()

            if total == 0:
                return None

            offset = random.randrange(total)
            stmt = (
                select(JoyEntry)
                .where(JoyEntry.user_id == user_id)
                .order_by(JoyEntry.id.asc())
                .offset(offset)
                .limit(1)
            )
            return (await s.execute(stmt)).scalars().first()
    
    async def get_by_id(self, user_id: int, entry_id: int) -> Optional[JoyEntry]:
        async with self._sf() as s:
            stmt = select(JoyEntry).where(JoyEntry.user_id == user_id, JoyEntry.id == entry_id)
            return (await s.execute(stmt)).scalars().first()

    async def update_text(self, user_id: int, entry_id: int, text: str) -> None:
        async with self._sf() as s:
            stmt = (
                update(JoyEntry)
                .where(JoyEntry.user_id == user_id, JoyEntry.id == entry_id)
                .values(text=text)
            )
            await s.execute(stmt)
            await s.commit()

    async def delete(self, user_id: int, entry_id: int) -> None:
        async with self._sf() as s:
            stmt = delete(JoyEntry).where(JoyEntry.user_id == user_id, JoyEntry.id == entry_id)
            await s.execute(stmt)
            await s.commit()

    async def count_by_period(self, user_id: int, since: Optional[datetime]) -> int:
        async with self._sf() as s:
            stmt = select(func.count()).select_from(JoyEntry).where(JoyEntry.user_id == user_id)
            if since is not None:
                stmt = stmt.where(JoyEntry.created_at >= since)
            return (await s.execute(stmt)).scalar_one()

    async def list_page_by_period(self, user_id: int, since: Optional[datetime], limit: int, offset: int) -> Sequence[JoyEntry]:
        async with self._sf() as s:
            stmt = select(JoyEntry).where(JoyEntry.user_id == user_id)
            if since is not None:
                stmt = stmt.where(JoyEntry.created_at >= since)

            stmt = stmt.order_by(JoyEntry.created_at.desc()).limit(limit).offset(offset)
            return (await s.execute(stmt)).scalars().all()

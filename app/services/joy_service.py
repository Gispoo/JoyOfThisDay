from datetime import datetime, date, timedelta
from typing import Optional, Sequence, Tuple

from app.db.models import JoyEntry
from app.repositories.interfaces import IJoyRepo


class JoyService:
    def __init__(self, joy_repo: IJoyRepo):
        self._joy_repo = joy_repo

    async def add(self, user_id: int, text: str, for_date: Optional[date] = None) -> JoyEntry:
        text = text.strip()
        if not text:
            raise ValueError("Empty joy text")
        return await self._joy_repo.add(user_id, text, for_date=for_date)

    async def list_all(self, user_id: int) -> Sequence[JoyEntry]:
        return await self._joy_repo.list_by_period(user_id, since=None)

    async def list_week(self, user_id: int) -> Sequence[JoyEntry]:
        return await self._joy_repo.list_by_period(user_id, since=datetime.utcnow() - timedelta(days=7))

    async def list_month(self, user_id: int) -> Sequence[JoyEntry]:
        return await self._joy_repo.list_by_period(user_id, since=datetime.utcnow() - timedelta(days=30))

    async def list_year(self, user_id: int) -> Sequence[JoyEntry]:
        return await self._joy_repo.list_by_period(user_id, since=datetime.utcnow() - timedelta(days=365))

    async def random_one(self, user_id: int) -> Optional[JoyEntry]:
        return await self._joy_repo.random_one(user_id)

    async def get(self, user_id: int, entry_id: int) -> Optional[JoyEntry]:
        return await self._joy_repo.get_by_id(user_id, entry_id)

    async def update(self, user_id: int, entry_id: int, text: str) -> None:
        text = text.strip()
        if not text:
            raise ValueError("Empty joy text")
        await self._joy_repo.update_text(user_id, entry_id, text)

    async def delete(self, user_id: int, entry_id: int) -> None:
        await self._joy_repo.delete(user_id, entry_id)

    async def page(self, user_id: int, since: Optional[datetime], limit: int, offset: int) -> tuple[int, Sequence[JoyEntry]]:
        total = await self._joy_repo.count_by_period(user_id, since)
        items = await self._joy_repo.list_page_by_period(user_id, since, limit, offset)
        return total, items

    async def archive_years(self, user_id: int) -> list[int]:
        entries = await self._joy_repo.list_by_period(user_id, since=None)
        years = sorted({e.created_at.year for e in entries}, reverse=True)
        return years

    async def archive_months(self, user_id: int, year: int) -> list[int]:
        entries = await self._joy_repo.list_by_period(user_id, since=None)
        months = sorted({e.created_at.month for e in entries if e.created_at.year == year})
        return months

    async def list_month_exact(self, user_id: int, year: int, month: int):
        entries = await self._joy_repo.list_by_period(user_id, since=None)
        items = [
            e for e in entries
            if e.created_at.year == year and e.created_at.month == month
        ]
        return sorted(items, key=lambda e: e.created_at)
    
    async def page_month_exact(self, user_id: int, year: int, month: int, limit: int, offset: int):
        items = await self.list_month_exact(user_id, year, month)
        total = len(items)
        page_items = items[offset:offset + limit]
        return total, page_items
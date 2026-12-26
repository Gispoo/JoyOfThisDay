from datetime import date
from typing import Any, Optional, Sequence

from app.db.models import JoyEntry
from app.repositories.interfaces import IJoyRepo

MAX_TEXT = 10_000


def _clean(text: str) -> str:
    text = text.strip()
    if not text:
        raise ValueError("Пустая запись")
    if len(text) > MAX_TEXT:
        raise ValueError(f"Слишком длинно: больше {MAX_TEXT} знаков")
    return text


class JoyService:
    def __init__(self, joy_repo: IJoyRepo):
        self._repo = joy_repo

    async def add(self, user_id: int, text: str, day: date, fav: bool = False, msg_id: Optional[int] = None) -> JoyEntry:
        return await self._repo.add(user_id, _clean(text), day, fav=fav, msg_id=msg_id)

    async def list_all(self, user_id: int) -> Sequence[JoyEntry]:
        return await self._repo.list_all(user_id)

    async def get(self, user_id: int, entry_id: int) -> Optional[JoyEntry]:
        return await self._repo.get(user_id, entry_id)

    async def get_by_msg(self, user_id: int, msg_id: int) -> Optional[JoyEntry]:
        return await self._repo.get_by_msg(user_id, msg_id)

    async def change(self, user_id: int, entry_id: int, **values: Any) -> Optional[JoyEntry]:
        if "text" in values:
            values["text"] = _clean(values["text"])
        return await self._repo.change(user_id, entry_id, **values)

    async def delete(self, user_id: int, entry_id: int) -> bool:
        return await self._repo.delete(user_id, entry_id)

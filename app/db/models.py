from datetime import datetime
from typing import Optional

from sqlalchemy import Integer, Boolean, String, DateTime, Text, text as sql
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class UserSettings(Base):
    __tablename__ = "user_settings"

    user_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    ask_time_hhmm: Mapped[str] = mapped_column(String(5), nullable=False)  # HH:MM
    tz: Mapped[str] = mapped_column(String(64), nullable=False)           # строка TZ
    question: Mapped[Optional[str]] = mapped_column(Text)                 # свой вопрос; пусто = стандартный


class JoyEntry(Base):
    __tablename__ = "joy_entries"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(Integer, index=True, nullable=False)
    # Дата здесь = день дневника, время = когда записано (UTC)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    fav: Mapped[bool] = mapped_column(Boolean, default=False, server_default=sql("0"), nullable=False)
    msg_id: Mapped[Optional[int]] = mapped_column(Integer)  # сообщение в чате, из которого запись


class PendingJoyPrompt(Base):
    __tablename__ = "pending_joy_prompts"

    user_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    asked_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)

"""День дневника: запись в час ночи относится к прошедшему дню, новый день начинается в 5 утра."""
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

DAY_STARTS = timedelta(hours=5)

_MONTHS = ("января", "февраля", "марта", "апреля", "мая", "июня",
           "июля", "августа", "сентября", "октября", "ноября", "декабря")


def diary_day(tz: str, at_utc: datetime | None = None) -> date:
    at = (at_utc or datetime.now(timezone.utc)).replace(tzinfo=timezone.utc)
    return (at.astimezone(ZoneInfo(tz)).replace(tzinfo=None) - DAY_STARTS).date()


def human(day: date, today: date) -> str:
    text = f"{day.day} {_MONTHS[day.month - 1]}"
    if day.year != today.year:
        text += f" {day.year}"
    near = {0: "сегодня", 1: "вчера"}.get((today - day).days)
    return f"{near}, {text}" if near else text

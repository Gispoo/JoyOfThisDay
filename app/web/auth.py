"""Проверка подписи Telegram: кто открыл мини-приложение."""
import hashlib
import hmac
import json
import time
from urllib.parse import parse_qsl, urlencode

MAX_AGE = 24 * 3600


def _digest(fields: dict[str, str], token: str) -> str:
    text = "\n".join(f"{k}={fields[k]}" for k in sorted(fields))
    key = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    return hmac.new(key, text.encode(), hashlib.sha256).hexdigest()


def user_id(init_data: str, token: str, max_age: int = MAX_AGE) -> int | None:
    fields = dict(parse_qsl(init_data, keep_blank_values=True))
    given = fields.pop("hash", "")
    if not hmac.compare_digest(_digest(fields, token).encode(), given.encode()):
        return None
    try:
        if time.time() - int(fields["auth_date"]) > max_age:
            return None
        return int(json.loads(fields["user"])["id"])
    except (KeyError, ValueError, TypeError):
        return None


def sign(uid: int, token: str, at: int | None = None) -> str:
    """Подписать как Telegram. Нужно тестам и локальному стенду."""
    fields = {"auth_date": str(at or int(time.time())), "user": json.dumps({"id": uid, "first_name": "Тест"})}
    return urlencode({**fields, "hash": _digest(fields, token)})

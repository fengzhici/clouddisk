import base64
import hashlib
import hmac
import time

from . import config

_ITER = 120_000


def hash_password(password: str) -> str:
    salt = hashlib.sha256(password.encode() + config.SECRET_KEY.encode()).digest()[:16]
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, _ITER)
    return f"pbkdf2${base64.b64encode(salt).decode()}${base64.b64encode(dk).decode()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, salt_b64, dk_b64 = stored.split("$")
    except ValueError:
        return False
    salt = base64.b64decode(salt_b64)
    expected = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, _ITER)
    return hmac.compare_digest(expected, base64.b64decode(dk_b64))


def _sign(payload: str) -> str:
    mac = hmac.new(config.SECRET_KEY.encode(), payload.encode(), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(mac).decode().rstrip("=")


def create_token(user_id: int, ttl: int | None = None) -> str:
    exp = int(time.time()) + (ttl or config.TOKEN_TTL)
    payload = f"{user_id}.{exp}"
    return f"{payload}.{_sign(payload)}"


def parse_token(token: str) -> int | None:
    try:
        uid, exp, sig = token.split(".")
        if not hmac.compare_digest(_sign(f"{uid}.{exp}"), sig):
            return None
        if int(exp) < int(time.time()):
            return None
        return int(uid)
    except (ValueError, TypeError):
        return None
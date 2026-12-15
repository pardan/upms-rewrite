from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass

import bcrypt

SESSION_TTL_S = 12 * 3600
MAX_FAILED_LOGINS = 5
LOCKOUT_S = 60
ROLES = ("viewer", "operator", "admin")


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def check_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode(), password_hash.encode())
    except ValueError:
        return False


def role_allows(role: str, required: str) -> bool:
    return role in ROLES and ROLES.index(role) >= ROLES.index(required)


@dataclass(frozen=True)
class Session:
    user_id: int
    nonce: str
    expires_at: int


class SessionSigner:
    def __init__(self, secret: bytes, clock: Callable[[], float] = time.time) -> None:
        self._secret = secret
        self._clock = clock

    def issue(self, user_id: int) -> str:
        session = {
            "uid": user_id,
            "nonce": secrets.token_urlsafe(12),
            "exp": int(self._clock()) + SESSION_TTL_S,
        }
        body = base64.urlsafe_b64encode(json.dumps(session).encode()).decode().rstrip("=")
        return f"{body}.{self._sign(body)}"

    def read(self, cookie: str | None) -> Session | None:
        if not cookie or "." not in cookie:
            return None
        body, signature = cookie.rsplit(".", 1)
        if not hmac.compare_digest(signature, self._sign(body)):
            return None
        try:
            data = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
            session = Session(int(data["uid"]), str(data["nonce"]), int(data["exp"]))
        except (ValueError, KeyError, TypeError):
            return None
        return session if session.expires_at > self._clock() else None

    def csrf_token(self, session: Session) -> str:
        return self._sign(f"csrf:{session.user_id}:{session.nonce}")

    def check_csrf(self, session: Session, token: str | None) -> bool:
        return bool(token) and hmac.compare_digest(str(token), self.csrf_token(session))

    def _sign(self, value: str) -> str:
        return hmac.new(self._secret, value.encode(), hashlib.sha256).hexdigest()


class LoginThrottle:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._failures: dict[str, list[float]] = {}

    def locked(self, key: str) -> bool:
        recent = [t for t in self._failures.get(key, []) if self._clock() - t < LOCKOUT_S]
        self._failures[key] = recent
        return len(recent) >= MAX_FAILED_LOGINS

    def failed(self, key: str) -> None:
        self._failures.setdefault(key, []).append(self._clock())

    def succeeded(self, key: str) -> None:
        self._failures.pop(key, None)

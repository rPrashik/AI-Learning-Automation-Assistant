"""Process-local authentication for one administrator."""

import hashlib
import hmac
import os
import secrets
from threading import Lock
from time import monotonic

ITERATIONS = 600_000
SALT_BYTES = 32
MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_LENGTH = 1024
PASSWORD_LENGTH_GUIDANCE = (
    f"Password must be between {MIN_PASSWORD_LENGTH} and "
    f"{MAX_PASSWORD_LENGTH:,} characters."
)
INVALID_LOGIN = "Invalid login or temporarily locked. Try again later."


class AuthError(Exception):
    """An authentication error safe to display."""


def password_digest(password: str, salt: bytes) -> bytes:
    """Derive a 32-byte PBKDF2-HMAC-SHA256 digest."""
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, ITERATIONS)


def create_password_hash(password: str) -> tuple[str, str]:
    """Return a new hex-encoded digest and independently generated salt."""
    if not MIN_PASSWORD_LENGTH <= len(password) <= MAX_PASSWORD_LENGTH:
        raise ValueError(PASSWORD_LENGTH_GUIDANCE)
    salt = secrets.token_bytes(SALT_BYTES)
    return password_digest(password, salt).hex(), salt.hex()


def credentials() -> tuple[str, bytes, bytes] | None:
    """Read validated administrator configuration without exposing it."""
    username = os.getenv("ADMIN_USERNAME", "")
    digest = os.getenv("ADMIN_PASSWORD_HASH", "")
    salt = os.getenv("ADMIN_PASSWORD_SALT", "")
    if not username.strip() or len(username) > 100 or len(digest) != 64 or len(salt) != 64:
        return None
    try:
        expected, salt_bytes = bytes.fromhex(digest), bytes.fromhex(salt)
    except ValueError:
        return None
    if len(expected) != 32 or len(salt_bytes) != SALT_BYTES:
        return None
    return username, expected, salt_bytes


class AdminAuth:
    """Serialize login attempts and keep one active, expiring session."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._failures = 0
        self._locked_until = 0.0
        self._session: tuple[str, float, tuple[str, bytes, bytes]] | None = None

    def login(self, username: str, password: str) -> str:
        """Verify credentials and issue an opaque session token."""
        with self._lock:
            now = monotonic()
            if now < self._locked_until:
                raise AuthError(INVALID_LOGIN)
            if self._locked_until:
                self._failures = 0
                self._locked_until = 0.0
            configured = credentials()
            try:
                lockout = int(os.getenv("ADMIN_LOCKOUT_SECONDS", "300"))
                lifetime = int(os.getenv("ADMIN_SESSION_SECONDS", "1800"))
                if not 1 <= lockout <= 86_400 or not 1 <= lifetime <= 86_400:
                    raise ValueError
            except ValueError:
                raise AuthError(INVALID_LOGIN) from None
            if configured is None:
                raise AuthError(INVALID_LOGIN)
            expected_user, expected_hash, salt = configured
            valid_inputs = (
                isinstance(username, str) and len(username) <= 100
                and isinstance(password, str) and len(password) <= MAX_PASSWORD_LENGTH
            )
            if valid_inputs:
                try:
                    valid_password = hmac.compare_digest(
                        password_digest(password, salt), expected_hash
                    )
                    valid_user = hmac.compare_digest(
                        username.encode("utf-8"), expected_user.encode("utf-8")
                    )
                except UnicodeError:
                    valid_inputs = False
            if not valid_inputs or not (valid_password and valid_user):
                self._failures += 1
                if self._failures >= 5:
                    self._locked_until = monotonic() + lockout
                raise AuthError(INVALID_LOGIN)
            self._failures = 0
            token = secrets.token_urlsafe(32)
            self._session = (token, monotonic() + lifetime, configured)
            return token

    def require_session(self, token: str) -> None:
        """Reject forged, expired, logged-out, or reconfigured sessions."""
        with self._lock:
            if self._session and monotonic() >= self._session[1]:
                self._session = None
            if (
                self._session is None or not isinstance(token, str)
                or len(token) != 43 or not token.isascii()
                or not hmac.compare_digest(token, self._session[0])
                or credentials() != self._session[2]
            ):
                raise AuthError("Administrator authentication required.")

    def logout(self, token: str) -> None:
        """Invalidate the supplied session if it is currently active."""
        with self._lock:
            if (
                self._session and isinstance(token, str) and len(token) == 43
                and token.isascii() and hmac.compare_digest(token, self._session[0])
            ):
                self._session = None


admin_auth = AdminAuth()

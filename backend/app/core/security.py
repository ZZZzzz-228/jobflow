"""Password hashing, JWT tokens and symmetric encryption for stored secrets."""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from cryptography.fernet import Fernet, InvalidToken

from app.core.config import get_settings

TokenType = Literal["access", "refresh"]

_password_hasher = PasswordHasher()


class TokenError(Exception):
    """Raised when a JWT is malformed, expired or of the wrong type."""


def hash_password(password: str) -> str:
    if len(password) < 8:
        raise ValueError("Password must contain at least 8 characters")
    return _password_hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _password_hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def create_token(
    subject: str | int,
    token_type: TokenType,
    *,
    expires_delta: timedelta | None = None,
    extra: dict[str, Any] | None = None,
) -> str:
    settings = get_settings()
    now = datetime.now(UTC)
    if expires_delta is None:
        expires_delta = (
            timedelta(minutes=settings.jwt_access_ttl_minutes)
            if token_type == "access"
            else timedelta(days=settings.jwt_refresh_ttl_days)
        )
    payload: dict[str, Any] = {
        "sub": str(subject),
        "type": token_type,
        "iat": int(now.timestamp()),
        "exp": int((now + expires_delta).timestamp()),
        "jti": os.urandom(16).hex(),
    }
    if extra:
        payload.update(extra)
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_token(token: str, *, expected_type: TokenType | None = None) -> dict[str, Any]:
    settings = get_settings()
    try:
        payload = jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
    except jwt.PyJWTError as exc:
        raise TokenError("Invalid or expired token") from exc
    token_type = payload.get("type")
    if expected_type and token_type != expected_type:
        raise TokenError("Unexpected token type")
    if "sub" not in payload:
        raise TokenError("Token has no subject")
    return payload


def _derive_fernet_key(secret: str) -> bytes:
    digest = hashlib.sha256(secret.encode("utf-8")).digest()
    return base64.urlsafe_b64encode(digest)


def _fernet() -> Fernet:
    settings = get_settings()
    if settings.app_encryption_key:
        raw = settings.app_encryption_key
        try:
            return Fernet(raw.encode("ascii"))
        except (ValueError, TypeError):
            return Fernet(_derive_fernet_key(raw))
    if settings.is_production:
        raise RuntimeError("APP_ENCRYPTION_KEY must be configured in production")
    return Fernet(_derive_fernet_key(settings.jwt_secret))


def encrypt_secret(plaintext: str) -> str:
    return _fernet().encrypt(plaintext.encode("utf-8")).decode("ascii")


def decrypt_secret(ciphertext: str) -> str:
    try:
        return _fernet().decrypt(ciphertext.encode("ascii")).decode("utf-8")
    except InvalidToken as exc:
        raise ValueError("Unable to decrypt stored secret") from exc


def constant_time_equals(left: str, right: str) -> bool:
    return hmac.compare_digest(left.encode("utf-8"), right.encode("utf-8"))


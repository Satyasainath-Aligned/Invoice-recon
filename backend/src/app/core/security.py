"""Password hashing, JWT creation/verification, and role-based access control."""
import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

import jwt
from fastapi import Depends, HTTPException, Request
from fastapi.security import OAuth2PasswordBearer

from app.core.config import get_settings

ROLES: dict[str, int] = {"viewer": 1, "clerk": 2, "admin": 3}
ALGORITHM = "HS256"
PBKDF2_ITERATIONS = 200_000

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/token", auto_error=False)


def hash_password(password: str, salt: str | None = None) -> str:
    """Hash a password with a per-user random salt using PBKDF2-HMAC-SHA256."""
    salt_hex = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        bytes.fromhex(salt_hex),
        PBKDF2_ITERATIONS,
    ).hex()
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt_hex}${digest}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a plaintext password against a stored PBKDF2-SHA256 hash."""
    try:
        scheme, iter_str, salt_hex, expected_digest = stored_hash.split("$")
        if scheme != "pbkdf2_sha256":
            return False
        computed = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            bytes.fromhex(salt_hex),
            int(iter_str),
        ).hex()
        return hmac.compare_digest(computed, expected_digest)
    except (ValueError, TypeError):
        return False


def unauthorized(message: str) -> HTTPException:
    """Build a standard 401 Unauthorized exception with Bearer challenge header."""
    return HTTPException(
        status_code=401,
        detail=message,
        headers={"WWW-Authenticate": "Bearer"},
    )


def create_access_token(user: dict[str, Any], expires_minutes: int | None = None) -> tuple[str, int]:
    """Create a signed JWT access token and return (token, expires_in_seconds)."""
    settings = get_settings()
    minutes = expires_minutes if expires_minutes is not None else settings.jwt_expire_minutes
    now = datetime.now(timezone.utc)
    exp = now + timedelta(minutes=minutes)
    claims = {
        "sub": str(user["user_id"]),
        "username": user["username"],
        "role": user["role"],
        "iat": now,
        "exp": exp,
    }
    token = jwt.encode(claims, settings.jwt_secret, algorithm=ALGORITHM)
    return token, minutes * 60


def decode_access_token(token: str) -> dict[str, Any]:
    """Decode and validate a JWT access token."""
    settings = get_settings()
    try:
        return jwt.decode(token, settings.jwt_secret, algorithms=[ALGORITHM])
    except jwt.ExpiredSignatureError:
        raise unauthorized("Token expired") from None
    except jwt.InvalidTokenError:
        raise unauthorized("Invalid token") from None


def get_current_user(
    request: Request,
    token: str | None = Depends(oauth2_scheme),
) -> dict[str, Any]:
    """Resolve and validate the authenticated user from the Bearer token."""
    if not token:
        raise unauthorized("Not logged in")

    claims = decode_access_token(token)
    try:
        user_id = int(claims["sub"])
    except (KeyError, TypeError, ValueError):
        raise unauthorized("Invalid token subject") from None

    user = request.app.state.user_repo.get_by_id(user_id)
    if user is None or not user["is_active"]:
        raise unauthorized("User account is inactive or missing")
    return user


def require_role(required_role: str):
    """FastAPI dependency enforcing minimum RBAC role rank."""
    if required_role not in ROLES:
        raise ValueError(f"Unknown role: {required_role}")

    def _check_role(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
        if ROLES.get(user.get("role", ""), 0) < ROLES[required_role]:
            raise HTTPException(
                status_code=403,
                detail=f"Requires {required_role} role or higher",
            )
        return user

    return _check_role

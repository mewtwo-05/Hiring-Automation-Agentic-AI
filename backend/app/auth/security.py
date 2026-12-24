"""JWT authentication, bcrypt password hashing, and FastAPI RBAC dependencies."""

from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from typing import Any

import bcrypt
from fastapi import Depends, HTTPException, Request, status
import jwt

from app.config import get_settings
from app.db.deps import get_repository
from app.db.repository import HiringRepository
from app.models.hiring import UserPublic, UserRole

AUTH_COOKIE_NAME = "hiring_access_token"

DEMO_USERS: list[tuple[str, str, str, UserRole]] = [
    ("hr@company.local", "DemoPass123!", "Priya HR Ops", UserRole.HR_ADMIN),
    ("manager@company.local", "DemoPass123!", "Aarav Tech Lead", UserRole.HIRING_MANAGER),
    ("candidate@example.com", "DemoPass123!", "Asha Candidate", UserRole.CANDIDATE),
]


def hash_password(password: str) -> str:
    """Hash a plaintext password using bcrypt."""
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    """Verify a plaintext password against a stored bcrypt hash."""
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
    except ValueError:
        return False


def create_access_token(user: dict[str, Any]) -> str:
    """Sign a short-lived HS256 JWT containing user identity and role."""
    settings = get_settings()
    now = datetime.now(timezone.utc)
    payload = {
        "sub": user["user_id"],
        "email": user["email"],
        "full_name": user["full_name"],
        "role": user["role"],
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=settings.jwt_expire_minutes)).timestamp()),
    }
    return jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> dict[str, Any]:
    """Verify and decode a JWT token, raising 401 on invalid or expired tokens."""
    settings = get_settings()
    try:
        return jwt.decode(token, settings.jwt_secret_key, algorithms=[settings.jwt_algorithm])
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token",
        ) from exc


def _extract_token(request: Request) -> str | None:
    auth_header = request.headers.get("Authorization", "")
    if auth_header.lower().startswith("bearer "):
        return auth_header.split(" ", 1)[1].strip()
    cookie_token = request.cookies.get(AUTH_COOKIE_NAME)
    if cookie_token:
        return cookie_token.strip()
    return None


def get_current_user(
    request: Request,
    repo: HiringRepository = Depends(get_repository),
) -> UserPublic:
    """FastAPI dependency returning the authenticated user from cookie or Bearer JWT."""
    token = _extract_token(request)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
        )
    claims = decode_access_token(token)
    user = repo.get_user_by_id(str(claims.get("sub", "")))
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authenticated user no longer exists",
        )
    return UserPublic(
        user_id=user["user_id"],
        email=user["email"],
        full_name=user["full_name"],
        role=UserRole(user["role"]),
    )


def require_roles(*allowed_roles: UserRole) -> Callable[[UserPublic], UserPublic]:
    """Build a FastAPI dependency enforcing role membership (403 Forbidden otherwise)."""
    allowed_set = set(allowed_roles)

    def _checker(current_user: UserPublic = Depends(get_current_user)) -> UserPublic:
        if current_user.role not in allowed_set:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{current_user.role.value}' is not authorized for this action",
            )
        return current_user

    return _checker


def seed_demo_users(repo: HiringRepository) -> int:
    """Idempotently seed standard development accounts for Candidate, Manager, and HR Admin."""
    created = 0
    for email, password, full_name, role in DEMO_USERS:
        if not repo.get_user_by_email(email):
            repo.create_user(
                email=email,
                password_hash=hash_password(password),
                full_name=full_name,
                role=role,
            )
            created += 1
    return created

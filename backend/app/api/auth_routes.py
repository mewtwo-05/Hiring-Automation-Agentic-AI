"""Authentication routes: register, login, logout, current user, and dev demo accounts."""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Response, status

from app.auth.security import (
    AUTH_COOKIE_NAME,
    DEMO_USERS,
    create_access_token,
    get_current_user,
    hash_password,
    seed_demo_users,
    verify_password,
)
from app.config import get_settings
from app.db.deps import get_repository
from app.db.repository import HiringRepository
from app.models.hiring import UserLoginInput, UserPublic, UserRegisterInput, UserRole

auth_router = APIRouter(prefix="/api/auth", tags=["auth"])


def _set_auth_cookie(response: Response, token: str) -> None:
    settings = get_settings()
    response.set_cookie(
        key=AUTH_COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        secure=settings.app_env == "production",
        max_age=settings.jwt_expire_minutes * 60,
        path="/",
    )


def _public_user_dict(user: dict[str, Any]) -> dict[str, Any]:
    return {
        "user_id": user["user_id"],
        "email": user["email"],
        "full_name": user["full_name"],
        "role": user["role"],
    }


@auth_router.post("/register")
def register_candidate(
    payload: UserRegisterInput,
    response: Response,
    repo: HiringRepository = Depends(get_repository),
) -> dict[str, Any]:
    """Register a new CANDIDATE user (public signup never grants Manager or HR roles)."""
    try:
        user = repo.create_user(
            email=payload.email,
            password_hash=hash_password(payload.password),
            full_name=payload.full_name,
            role=UserRole.CANDIDATE,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    token = create_access_token(user)
    _set_auth_cookie(response, token)
    return {"user": _public_user_dict(user), "access_token": token}


@auth_router.post("/login")
def login(
    payload: UserLoginInput,
    response: Response,
    repo: HiringRepository = Depends(get_repository),
) -> dict[str, Any]:
    """Authenticate an existing user and issue an HttpOnly JWT cookie."""
    user = repo.get_user_by_email(payload.email)
    if not user or not verify_password(payload.password, user["password_hash"]):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )

    token = create_access_token(user)
    _set_auth_cookie(response, token)
    return {"user": _public_user_dict(user), "access_token": token}


@auth_router.post("/logout")
def logout(response: Response) -> dict[str, bool]:
    """Clear the authentication cookie."""
    response.delete_cookie(key=AUTH_COOKIE_NAME, path="/")
    return {"ok": True}


@auth_router.get("/me", response_model=UserPublic)
def read_current_user(current_user: UserPublic = Depends(get_current_user)) -> UserPublic:
    """Return the authenticated user's profile and role."""
    return current_user


@auth_router.get("/demo-accounts")
def list_demo_accounts(repo: HiringRepository = Depends(get_repository)) -> dict[str, Any]:
    """In development mode, seed and list demo credentials for role-based academic demos."""
    settings = get_settings()
    if settings.app_env != "development":
        return {"enabled": False, "accounts": []}

    seed_demo_users(repo)
    return {
        "enabled": True,
        "accounts": [
            {
                "email": email,
                "password": password,
                "full_name": full_name,
                "role": role.value,
            }
            for email, password, full_name, role in DEMO_USERS
        ],
    }

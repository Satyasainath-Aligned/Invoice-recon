"""Authentication, registration, and admin user-management endpoints."""

from typing import Any

from fastapi import APIRouter, Depends, Request
from fastapi.security import OAuth2PasswordRequestForm

from app.core.security import get_current_user, require_role
from app.models.auth import (
    AdminCreateUserIn,
    LoginIn,
    RegisterIn,
    RoleUpdateIn,
    StatusUpdateIn,
    TokenOut,
    UserOut,
)

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=UserOut, status_code=201)
def register(body: RegisterIn, request: Request) -> dict[str, Any]:
    """Register a new user account (starts with 'viewer' role)."""
    return request.app.state.auth_service.register(body)


@router.post("/login", response_model=TokenOut)
def login(body: LoginIn, request: Request) -> dict[str, Any]:
    """Authenticate with username or email + password and receive a JWT bearer token."""
    return request.app.state.auth_service.login(body.username_or_email, body.password)


@router.post("/token", response_model=TokenOut)
def token_login(
    request: Request,
    form: OAuth2PasswordRequestForm = Depends(),
) -> dict[str, Any]:
    """OAuth2 password-form login endpoint used by OpenAPI Swagger UI Authorize."""
    return request.app.state.auth_service.login(form.username, form.password)


@router.get("/me", response_model=UserOut)
def me(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    """Return the authenticated user's profile."""
    return user


@router.get("/users", response_model=list[UserOut])
def list_users(
    request: Request,
    _admin: dict[str, Any] = Depends(require_role("admin")),
) -> list[dict[str, Any]]:
    """List all user accounts (admin only)."""
    return request.app.state.auth_service.list_users()

@router.post("/users", response_model=UserOut, status_code=201)
def create_user(
    body: AdminCreateUserIn,
    request: Request,
    admin: dict[str, Any] = Depends(require_role("admin")),
) -> dict[str, Any]:
    """Create a user with an explicit role (admin only)."""
    created = request.app.state.auth_service.admin_create_user(body, admin["user_id"])
    request.app.state.audit_repo.log(
        user_id=admin["user_id"],
        action="create_user",
        entity_type="user",
        entity_id=str(created["user_id"]),
        summary=f"Created user {created['username']} with role {created['role']}",
    )
    return created
    
@router.patch("/users/{user_id}/role", response_model=UserOut)
def update_user_role(
    user_id: int,
    body: RoleUpdateIn,
    request: Request,
    admin: dict[str, Any] = Depends(require_role("admin")),
) -> dict[str, Any]:
    """Change a user's RBAC role (admin only)."""
    return request.app.state.auth_service.update_role(
        user_id, body.role, admin["user_id"]
    )


@router.patch("/users/{user_id}/status", response_model=UserOut)
def update_user_status(
    user_id: int,
    body: StatusUpdateIn,
    request: Request,
    admin: dict[str, Any] = Depends(require_role("admin")),
) -> dict[str, Any]:
    """Enable or disable a user account (admin only)."""
    return request.app.state.auth_service.update_status(
        user_id, body.is_active, admin["user_id"]
    )

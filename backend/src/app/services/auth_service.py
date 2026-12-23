"""Authentication, registration, and user role management business logic."""

from typing import Any

from fastapi import HTTPException

from app.core.security import (
    create_access_token,
    hash_password,
    unauthorized,
    verify_password,
)
from app.models.auth import AdminCreateUserIn, RegisterIn
from app.repositories.user_repo import UserRepository


class AuthService:
    """Handles user registration, login verification, and admin user updates."""

    def __init__(self, user_repo: UserRepository):
        self.user_repo = user_repo

    def register(self, payload: RegisterIn) -> dict[str, Any]:
        """Register a new user with the least-privileged 'viewer' role."""
        if self.user_repo.get_by_username(payload.username) is not None:
            raise HTTPException(status_code=409, detail="Username is already taken")
        if self.user_repo.get_by_email(payload.email) is not None:
            raise HTTPException(status_code=409, detail="Email is already registered")

        return self.user_repo.create(
            username=payload.username,
            email=payload.email,
            full_name=payload.full_name,
            password_hash=hash_password(payload.password),
            role="viewer",
            is_active=True,
        )

    def login(self, username_or_email: str, password: str) -> dict[str, Any]:
        """Verify credentials and return a JWT token envelope."""
        record = self.user_repo.get_auth_record(username_or_email)
        if record is None or not verify_password(password, record["password_hash"]):
            raise unauthorized("Wrong username/email or password")
        if not record["is_active"]:
            raise unauthorized("User account is deactivated")

        public_user = {k: v for k, v in record.items() if k != "password_hash"}
        token, expires_in = create_access_token(public_user)
        return {
            "access_token": token,
            "token_type": "bearer",
            "expires_in": expires_in,
            "user": public_user,
        }

    def admin_create_user(
        self, payload: AdminCreateUserIn, acting_user_id: int
    ) -> dict[str, Any]:
        """Create a user with the role chosen by an admin."""
        if self.user_repo.get_by_username(payload.username) is not None:
            raise HTTPException(status_code=409, detail="Username is already taken")
        if self.user_repo.get_by_email(payload.email) is not None:
            raise HTTPException(status_code=409, detail="Email is already registered")

        return self.user_repo.create(
            username=payload.username,
            email=payload.email,
            full_name=payload.full_name,
            password_hash=hash_password(payload.password),
            role=payload.role,
            is_active=True,
        )

    def list_users(self) -> list[dict[str, Any]]:
        return self.user_repo.list_all()

    def update_role(
        self, user_id: int, role: str, acting_user_id: int
    ) -> dict[str, Any]:
        if user_id == acting_user_id and role != "admin":
            raise HTTPException(
                status_code=400, detail="Admin cannot demote themselves"
            )
        updated = self.user_repo.update_role(user_id, role)
        if updated is None:
            raise HTTPException(status_code=404, detail=f"User {user_id} not found")
        return updated

    def update_status(
        self, user_id: int, is_active: bool, acting_user_id: int
    ) -> dict[str, Any]:
        if user_id == acting_user_id and not is_active:
            raise HTTPException(
                status_code=400, detail="Admin cannot deactivate themselves"
            )
        updated = self.user_repo.update_status(user_id, is_active)
        if updated is None:
            raise HTTPException(status_code=404, detail=f"User {user_id} not found")
        return updated

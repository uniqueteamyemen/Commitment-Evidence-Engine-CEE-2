"""Session-based production identity: users, memberships, roles, and sessions."""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

from sqlalchemy import select

from ..persistence.models import AuthSessionRow, MembershipRow, TenantRow, UserRow
from ..schema import format_timestamp

VALID_ROLES = ("owner", "admin", "member", "viewer")
PASSWORD_ITERATIONS = 210_000
_SESSION_TOKEN_BYTES = 32
_USERNAME_PATTERN = re.compile(r"^[a-z0-9][a-z0-9._@-]{2,127}$")


class IdentityError(ValueError):
    """Base error for identity validation and provisioning failures."""


class IdentityConflictError(IdentityError):
    """A user or membership already exists."""


class IdentityNotFoundError(LookupError):
    """A referenced identity record does not exist."""


class AuthenticationError(IdentityError):
    """Credentials, session, or tenant membership are invalid."""


@dataclass(frozen=True)
class AuthenticatedPrincipal:
    user_id: str
    tenant_id: str
    role: str


def hash_password(password: str, *, iterations: int = PASSWORD_ITERATIONS) -> str:
    if not isinstance(password, str) or len(password) < 10:
        raise IdentityError("password must contain at least 10 characters")
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return f"pbkdf2_sha256${iterations}${salt.hex()}${digest.hex()}"


def verify_password(password: str, encoded: str) -> bool:
    try:
        algorithm, iterations_text, salt_hex, digest_hex = encoded.split("$", 3)
        if algorithm != "pbkdf2_sha256":
            return False
        iterations = int(iterations_text)
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(digest_hex)
    except (AttributeError, ValueError):
        return False
    if not isinstance(password, str):
        return False
    actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return hmac.compare_digest(actual, expected)


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _user_dict(row: UserRow) -> dict[str, Any]:
    return {
        "user_id": row.user_id,
        "username": row.username,
        "display_name": row.display_name,
        "is_active": row.is_active,
        "created_at": format_timestamp(row.created_at),
    }


class AuthService:
    """Provision users/memberships and authenticate opaque bearer sessions."""

    def __init__(self, session_factory: Any) -> None:
        self._session_factory = session_factory

    @staticmethod
    def validate_role(role: str) -> str:
        if not isinstance(role, str) or role not in VALID_ROLES:
            raise IdentityError(
                "role must be one of: " + ", ".join(VALID_ROLES)
            )
        return role

    def ensure_tenant(self, tenant_id: str, name: str | None = None) -> dict[str, Any]:
        if not isinstance(tenant_id, str) or not tenant_id.strip() or len(tenant_id) > 64:
            raise IdentityError("tenant_id must be a non-empty string up to 64 characters")
        tenant_id = tenant_id.strip()
        with self._session_factory() as session, session.begin():
            row = session.get(TenantRow, tenant_id)
            if row is None:
                row = TenantRow(
                    tenant_id=tenant_id,
                    name=(name or tenant_id).strip()[:200] or tenant_id,
                    created_at=_utc_now(),
                )
                session.add(row)
                session.flush()
            return {
                "tenant_id": row.tenant_id,
                "name": row.name,
                "created_at": format_timestamp(row.created_at),
            }

    def create_user(
        self,
        *,
        username: str,
        password: str,
        display_name: str | None = None,
    ) -> dict[str, Any]:
        if not isinstance(username, str):
            raise IdentityError("username must be a string")
        normalized = username.strip().lower()
        if _USERNAME_PATTERN.fullmatch(normalized) is None:
            raise IdentityError(
                "username must be 3-128 lowercase letters, digits, or . _ @ -"
            )
        password_hash = hash_password(password)
        with self._session_factory() as session, session.begin():
            existing = session.execute(
                select(UserRow).where(UserRow.username == normalized)
            ).scalar_one_or_none()
            if existing is not None:
                raise IdentityConflictError("username already exists")
            row = UserRow(
                user_id="usr-" + uuid4().hex,
                username=normalized,
                display_name=(display_name or normalized).strip()[:200] or normalized,
                password_hash=password_hash,
                is_active=True,
                created_at=_utc_now(),
            )
            session.add(row)
            session.flush()
            return _user_dict(row)

    def grant_membership(self, *, user_id: str, tenant_id: str, role: str) -> dict[str, Any]:
        role = self.validate_role(role)
        now = _utc_now()
        with self._session_factory() as session, session.begin():
            user = session.get(UserRow, user_id)
            if user is None:
                raise IdentityNotFoundError("user not found")
            tenant = session.get(TenantRow, tenant_id)
            if tenant is None:
                raise IdentityNotFoundError("tenant not found")
            row = session.get(MembershipRow, (user_id, tenant_id))
            if row is None:
                row = MembershipRow(
                    user_id=user_id,
                    tenant_id=tenant_id,
                    role=role,
                    created_at=now,
                )
                session.add(row)
            else:
                row.role = role
            session.flush()
            return {
                "user_id": row.user_id,
                "tenant_id": row.tenant_id,
                "role": row.role,
                "created_at": format_timestamp(row.created_at),
            }

    def create_session(
        self,
        *,
        username: str,
        password: str,
        tenant_id: str,
        ttl_seconds: int = 28_800,
    ) -> dict[str, Any]:
        if isinstance(ttl_seconds, bool) or not isinstance(ttl_seconds, int) or not 60 <= ttl_seconds <= 604_800:
            raise IdentityError("ttl_seconds must be between 60 and 604800")
        normalized = username.strip().lower() if isinstance(username, str) else ""
        with self._session_factory() as session, session.begin():
            user = session.execute(
                select(UserRow).where(UserRow.username == normalized)
            ).scalar_one_or_none()
            if user is None or not user.is_active or not verify_password(password, user.password_hash):
                raise AuthenticationError("invalid credentials")
            membership = session.get(MembershipRow, (user.user_id, tenant_id))
            if membership is None:
                raise AuthenticationError("invalid credentials")
            token = secrets.token_urlsafe(_SESSION_TOKEN_BYTES)
            now = _utc_now()
            expires_at = now + timedelta(seconds=ttl_seconds)
            session.add(AuthSessionRow(
                token_hash=_token_hash(token),
                user_id=user.user_id,
                tenant_id=tenant_id,
                created_at=now,
                expires_at=expires_at,
                revoked_at=None,
            ))
            return {
                "session_token": token,
                "token_type": "Bearer",
                "expires_at": format_timestamp(expires_at),
                "user_id": user.user_id,
                "username": user.username,
                "tenant_id": tenant_id,
                "role": membership.role,
            }

    def authenticate(self, token: str) -> AuthenticatedPrincipal:
        if not isinstance(token, str) or not token.strip():
            raise AuthenticationError("session token is missing")
        with self._session_factory() as session:
            row = session.get(AuthSessionRow, _token_hash(token))
            now = _utc_now()
            if (
                row is None
                or row.revoked_at is not None
                or row.expires_at <= now
            ):
                raise AuthenticationError("session is invalid or expired")
            user = session.get(UserRow, row.user_id)
            if user is None or not user.is_active:
                raise AuthenticationError("session user is unavailable")
            membership = session.get(MembershipRow, (row.user_id, row.tenant_id))
            if membership is None:
                raise AuthenticationError("session membership is unavailable")
            return AuthenticatedPrincipal(
                user_id=row.user_id,
                tenant_id=row.tenant_id,
                role=membership.role,
            )

    def revoke_session(self, token: str) -> bool:
        if not isinstance(token, str) or not token.strip():
            return False
        with self._session_factory() as session, session.begin():
            row = session.get(AuthSessionRow, _token_hash(token))
            if row is None:
                return False
            if row.revoked_at is None:
                row.revoked_at = _utc_now()
            return True

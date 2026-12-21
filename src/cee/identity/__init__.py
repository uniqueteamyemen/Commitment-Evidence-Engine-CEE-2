"""Production identity primitives for CEE."""

from .service import (
    AuthService,
    AuthenticatedPrincipal,
    AuthenticationError,
    IdentityConflictError,
    IdentityError,
    IdentityNotFoundError,
    VALID_ROLES,
    hash_password,
    verify_password,
)

__all__ = [
    "AuthService",
    "AuthenticatedPrincipal",
    "AuthenticationError",
    "IdentityConflictError",
    "IdentityError",
    "IdentityNotFoundError",
    "VALID_ROLES",
    "hash_password",
    "verify_password",
]

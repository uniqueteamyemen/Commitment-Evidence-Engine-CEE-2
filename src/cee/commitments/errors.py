"""Domain errors for commitment approval, kept free of SQLAlchemy imports."""


class CommitmentApprovalConflictError(ValueError):
    """A commitment version already has an approval record."""


class CommitmentApprovalNotFoundError(LookupError):
    """No approval record exists for the requested commitment version."""

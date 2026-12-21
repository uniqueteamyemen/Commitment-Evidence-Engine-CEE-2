"""Domain errors for coverage contracts, kept free of SQLAlchemy imports."""


class CoverageContractConflictError(ValueError):
    """A coverage contract ID already exists for this case."""


class CoverageContractNotFoundError(LookupError):
    """No coverage contract exists for the requested ID."""

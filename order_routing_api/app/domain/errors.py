"""Domain exceptions used across service and API boundaries."""


class OrderIdConflictError(Exception):
    """An order ID was reused with a different payload."""


class AssignmentNotFoundError(Exception):
    """No assignment exists for the requested order ID."""


class InvalidStateTransitionError(Exception):
    """The requested assignment state transition is not allowed."""


class DatabaseBusyError(Exception):
    """SQLite could not acquire a write lock within the configured timeout."""


class ConsistencyError(Exception):
    """Persisted fleet state violates an expected uniqueness invariant."""

"""Domain errors raised by services and translated to HTTP status codes by controllers."""


class TicketNotFoundError(Exception):
    """No ticket with this ID (→ 404)."""


class TicketConflictError(Exception):
    """The requested change conflicts with the ticket's state (→ 409)."""

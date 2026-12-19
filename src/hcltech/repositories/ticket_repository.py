"""In-memory ticket store (design A11): historical tickets plus tickets created in the app.

Data is lost on restart by design; the demo runs a single instance. Swapping this class
for a database-backed one is the first production step (SOLUTION_DESIGN.md §7).
"""

from __future__ import annotations

import threading
from collections.abc import Iterable

from hcltech.schemas import Ticket

CREATED_PREFIX = "N-"


class InMemoryTicketRepository:
    def __init__(self) -> None:
        self._tickets: dict[str, Ticket] = {}
        self._counter = 0
        self._lock = threading.Lock()

    def add_many(self, tickets: Iterable[Ticket]) -> None:
        with self._lock:
            for t in tickets:
                self._tickets[t.ticket_id] = t

    def next_id(self) -> str:
        """N-0001, N-0002, ... never reused, never colliding with a loaded ID."""
        with self._lock:
            while True:
                self._counter += 1
                candidate = f"{CREATED_PREFIX}{self._counter:04d}"
                if candidate not in self._tickets:
                    return candidate

    def save(self, ticket: Ticket) -> Ticket:
        with self._lock:
            self._tickets[ticket.ticket_id] = ticket
        return ticket

    def get(self, ticket_id: str) -> Ticket | None:
        return self._tickets.get(ticket_id)

    def list(self, *, source: str | None = None, status: str | None = None) -> list[Ticket]:
        items = list(self._tickets.values())
        if source:
            items = [t for t in items if t.source == source]
        if status:
            items = [t for t in items if t.status == status]
        return items

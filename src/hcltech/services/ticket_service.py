"""Business logic: create, search, resolve. No HTTP concerns here."""

from __future__ import annotations

import logging
import threading
from datetime import date

from hcltech.core.engine import SimilarityEngine
from hcltech.repositories import InMemoryTicketRepository
from hcltech.schemas import (
    CreateTicketRequest,
    ExampleTicket,
    Health,
    ResolveTicketRequest,
    SimilarRequest,
    SimilarResponse,
    Ticket,
)
from hcltech.services.errors import TicketConflictError, TicketNotFoundError

log = logging.getLogger(__name__)


class TicketService:
    def __init__(
        self,
        repository: InMemoryTicketRepository,
        engine: SimilarityEngine,
        examples: list[ExampleTicket],
        requested_mode: str,
    ) -> None:
        self._repo = repository
        self._engine = engine
        self._examples = examples
        self._requested_mode = requested_mode
        self._resolve_lock = threading.Lock()

    # ---- queries -----------------------------------------------------------------
    def search(self, req: SimilarRequest) -> SimilarResponse:
        return self._engine.search(req.subject, req.description, req.top_k)

    def get(self, ticket_id: str) -> Ticket:
        ticket = self._repo.get(ticket_id)
        if ticket is None:
            raise TicketNotFoundError(ticket_id)
        return ticket

    def list_created(self, status: str | None = None) -> list[Ticket]:
        tickets = self._repo.list(source="created", status=status)
        return sorted(tickets, key=lambda t: t.ticket_id, reverse=True)  # newest first

    def examples(self) -> list[ExampleTicket]:
        return self._examples

    def health(self) -> Health:
        created = self._repo.list(source="created")
        return Health(
            status="ok",
            mode=self._engine.mode,  # type: ignore[arg-type]
            requested_mode=self._requested_mode,  # type: ignore[arg-type]
            index_size=self._engine.size,
            open_tickets=sum(1 for t in created if t.status == "open"),
            created_tickets=len(created),
        )

    # ---- commands ----------------------------------------------------------------
    def create(self, req: CreateTicketRequest) -> tuple[Ticket, SimilarResponse]:
        """Save a new open ticket and return similar resolved tickets in one call.

        The search runs before the save, but open tickets are never indexed anyway (C-2/C-3).
        """
        similar = self._engine.search(req.subject, req.description, req.top_k)
        ticket = Ticket(
            ticket_id=self._repo.next_id(),
            subject=req.subject,
            description=req.description,
            created_at=date.today(),
            status="open",
            source="created",
        )
        self._repo.save(ticket)
        log.info("Created %s (%s)", ticket.ticket_id, similar.banner)
        return ticket, similar

    def resolve(self, ticket_id: str, req: ResolveTicketRequest) -> Ticket:
        with self._resolve_lock:  # one resolve at a time: no double-resolve race
            ticket = self.get(ticket_id)
            if ticket.source != "created":
                raise TicketConflictError(f"{ticket_id} is a historical ticket and is already resolved")
            if ticket.is_resolved:
                raise TicketConflictError(f"{ticket_id} is already resolved")
            resolved = ticket.model_copy(
                update={"status": "resolved", "resolution_notes": req.resolution_notes, "tags": req.tags}
            )
            self._engine.add(resolved)
            self._repo.save(resolved)
        log.info("Resolved %s; index size now %d", ticket_id, self._engine.size)
        return resolved

    @property
    def index_size(self) -> int:
        return self._engine.size

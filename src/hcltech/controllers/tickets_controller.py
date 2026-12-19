"""Ticket controller: calls the service and maps domain errors to HTTP errors."""

from __future__ import annotations

from typing import Literal

from fastapi import HTTPException, status

from hcltech.schemas import (
    CreateTicketRequest,
    CreateTicketResponse,
    ResolveTicketRequest,
    ResolveTicketResponse,
    Ticket,
)
from hcltech.services import TicketConflictError, TicketNotFoundError, TicketService


class TicketsController:
    def __init__(self, service: TicketService) -> None:
        self._service = service

    def create(self, body: CreateTicketRequest) -> CreateTicketResponse:
        ticket, similar = self._service.create(body)
        return CreateTicketResponse(ticket=ticket, similar=similar)

    def list(self, status_filter: Literal["open", "resolved"] | None) -> list[Ticket]:
        return self._service.list_created(status_filter)

    def get(self, ticket_id: str) -> Ticket:
        try:
            return self._service.get(ticket_id)
        except TicketNotFoundError:
            raise HTTPException(status.HTTP_404_NOT_FOUND, f"Ticket {ticket_id} not found") from None

    def resolve(self, ticket_id: str, body: ResolveTicketRequest) -> ResolveTicketResponse:
        try:
            ticket = self._service.resolve(ticket_id, body)
        except TicketNotFoundError:
            raise HTTPException(status.HTTP_404_NOT_FOUND, f"Ticket {ticket_id} not found") from None
        except TicketConflictError as exc:
            raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from None
        return ResolveTicketResponse(ticket=ticket, index_size=self._service.index_size)

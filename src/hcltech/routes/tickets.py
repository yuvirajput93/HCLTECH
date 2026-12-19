"""/api/tickets: create (with similar results), list, get, resolve."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, status

from hcltech.controllers import TicketsController
from hcltech.routes.dependencies import tickets_controller
from hcltech.schemas import (
    CreateTicketRequest,
    CreateTicketResponse,
    ResolveTicketRequest,
    ResolveTicketResponse,
    Ticket,
)

router = APIRouter(prefix="/api/tickets", tags=["tickets"])
Controller = Annotated[TicketsController, Depends(tickets_controller)]


@router.post("", status_code=status.HTTP_201_CREATED, response_model=CreateTicketResponse)
def create_ticket(body: CreateTicketRequest, controller: Controller) -> CreateTicketResponse:
    """Save a new open ticket and return the most similar resolved tickets."""
    return controller.create(body)


@router.get("", response_model=list[Ticket])
def list_tickets(
    controller: Controller,
    status_filter: Annotated[Literal["open", "resolved"] | None, Query(alias="status")] = None,
) -> list[Ticket]:
    """Tickets created in this session (newest first), optionally filtered by status."""
    return controller.list(status_filter)


@router.get("/{ticket_id}", response_model=Ticket)
def get_ticket(ticket_id: str, controller: Controller) -> Ticket:
    """One full ticket, historical or created."""
    return controller.get(ticket_id)


@router.post("/{ticket_id}/resolve", response_model=ResolveTicketResponse)
def resolve_ticket(
    ticket_id: str, body: ResolveTicketRequest, controller: Controller
) -> ResolveTicketResponse:
    """Mark a created ticket resolved and add it to the search index immediately."""
    return controller.resolve(ticket_id, body)

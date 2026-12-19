"""System controller: health check and demo sample tickets."""

from __future__ import annotations

from hcltech.schemas import ExampleTicket, Health
from hcltech.services import TicketService


class SystemController:
    def __init__(self, service: TicketService) -> None:
        self._service = service

    def health(self) -> Health:
        return self._service.health()

    def examples(self) -> list[ExampleTicket]:
        return self._service.examples()

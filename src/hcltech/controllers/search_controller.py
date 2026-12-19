"""Search controller: search-only lookups (nothing is saved)."""

from __future__ import annotations

from hcltech.schemas import SimilarRequest, SimilarResponse
from hcltech.services import TicketService


class SearchController:
    def __init__(self, service: TicketService) -> None:
        self._service = service

    def similar(self, body: SimilarRequest) -> SimilarResponse:
        return self._service.search(body)

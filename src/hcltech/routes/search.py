"""/api/similar: search-only lookup."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends

from hcltech.controllers import SearchController
from hcltech.routes.dependencies import search_controller
from hcltech.schemas import SimilarRequest, SimilarResponse

router = APIRouter(prefix="/api", tags=["search"])


@router.post("/similar", response_model=SimilarResponse)
def similar(
    body: SimilarRequest, controller: Annotated[SearchController, Depends(search_controller)]
) -> SimilarResponse:
    """Find resolved tickets similar to the given text. Nothing is saved."""
    return controller.similar(body)

"""/healthz and /api/examples."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends

from hcltech.controllers import SystemController
from hcltech.routes.dependencies import system_controller
from hcltech.schemas import ExampleTicket, Health

router = APIRouter(tags=["system"])
Controller = Annotated[SystemController, Depends(system_controller)]


@router.get("/healthz", response_model=Health)
def healthz(controller: Controller) -> Health:
    """Liveness, index size and the mode actually running."""
    return controller.health()


@router.get("/api/examples", response_model=list[ExampleTicket])
def examples(controller: Controller) -> list[ExampleTicket]:
    """The sample new tickets used by the UI's Generate sample button."""
    return controller.examples()

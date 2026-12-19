"""Application factory: wires repository → engine → service → controllers → routes,
and serves the built React frontend from the same origin.

Run with:  uv run uvicorn hcltech.app:create_app --factory
"""

from __future__ import annotations

import logging

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from hcltech.config import Settings
from hcltech.controllers import SearchController, SystemController, TicketsController
from hcltech.core.engine import SimilarityEngine
from hcltech.core.loader import load_raw_records, load_tickets
from hcltech.core.semantic import Embedder, load_embedder
from hcltech.repositories import InMemoryTicketRepository
from hcltech.routes import routers
from hcltech.schemas import ExampleTicket
from hcltech.services import TicketService

log = logging.getLogger("hcltech")


def build_service(settings: Settings, embedder: Embedder | None = None) -> TicketService:
    if settings.mode == "hybrid" and embedder is None:
        embedder = load_embedder(settings.model_name, settings.model_cache_dir)

    history = load_tickets(settings.tickets_path)
    for t in history:
        if not t.is_resolved:
            log.info("Not indexing %s: status is %r", t.ticket_id, t.status)

    repository = InMemoryTicketRepository()
    repository.add_many(history)
    engine = SimilarityEngine(settings, embedder)
    engine.index(history)

    examples = [
        ExampleTicket(
            ticket_id=str(r.get("ticket_id", "")),
            subject=str(r.get("subject", "")),
            description=str(r.get("description", "")),
        )
        for r in load_raw_records(settings.examples_path)
    ]
    return TicketService(repository, engine, examples, requested_mode=settings.mode)


def create_app(settings: Settings | None = None, embedder: Embedder | None = None) -> FastAPI:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    settings = settings or Settings.from_env()
    service = build_service(settings, embedder)

    app = FastAPI(
        title="Support Ticket Similarity Assistant",
        version="1.0.0",
        description="Shows agents similar past tickets and how they were resolved.",
    )
    app.state.service = service
    app.state.tickets_controller = TicketsController(service)
    app.state.search_controller = SearchController(service)
    app.state.system_controller = SystemController(service)
    for router in routers:
        app.include_router(router)

    # Same origin: the React build is served by this app (mounted last so /api wins).
    if (settings.static_dir / "index.html").exists():
        app.mount("/", StaticFiles(directory=settings.static_dir, html=True), name="frontend")
    else:
        log.warning("No frontend build at %s: run `npm run build` in frontend/", settings.static_dir)

        @app.get("/", include_in_schema=False)
        def _no_frontend() -> JSONResponse:
            return JSONResponse(
                {"detail": "Frontend not built. Run `npm run build` in frontend/, or open /docs."}
            )

    return app

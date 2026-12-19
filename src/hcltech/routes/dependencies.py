"""FastAPI dependencies: hand each route the controller built at startup."""

from __future__ import annotations

from fastapi import Request

from hcltech.controllers import SearchController, SystemController, TicketsController


def tickets_controller(request: Request) -> TicketsController:
    return request.app.state.tickets_controller


def search_controller(request: Request) -> SearchController:
    return request.app.state.search_controller


def system_controller(request: Request) -> SystemController:
    return request.app.state.system_controller

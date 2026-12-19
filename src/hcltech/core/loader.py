"""Load and validate tickets from a JSON export.

Unlike the starter `load_tickets`, this accepts a list root (test D-5), skips and logs
bad records instead of failing (D-1), and resolves duplicate IDs (D-4).
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from hcltech.schemas import Ticket

log = logging.getLogger(__name__)

_ROOT_KEYS = ("tickets", "new_tickets")


def _records(data: Any) -> list[Any]:
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for key in _ROOT_KEYS:
            if isinstance(data.get(key), list):
                return data[key]
    raise ValueError(f"expected a list or an object with one of {_ROOT_KEYS}")


def parse_tickets(data: Any) -> list[Ticket]:
    """Validate raw records. Invalid ones are skipped; for duplicate IDs the last one wins."""
    by_id: dict[str, Ticket] = {}
    for position, record in enumerate(_records(data)):
        try:
            ticket = Ticket.model_validate(record)
        except ValidationError as exc:
            ident = record.get("ticket_id", f"#{position}") if isinstance(record, dict) else f"#{position}"
            log.warning("Skipping invalid ticket %s: %s", ident, exc.errors()[0].get("msg"))
            continue
        if ticket.ticket_id in by_id:
            log.warning("Duplicate ticket_id %s: keeping the last occurrence", ticket.ticket_id)
            del by_id[ticket.ticket_id]  # re-insert so order follows the winning record
        by_id[ticket.ticket_id] = ticket
    return list(by_id.values())


def load_tickets(path: Path) -> list[Ticket]:
    if not path.exists():
        log.warning("Ticket file %s not found: starting with an empty history", path)
        return []
    with path.open(encoding="utf-8") as fh:
        tickets = parse_tickets(json.load(fh))
    log.info("Loaded %d valid tickets from %s", len(tickets), path)
    return tickets


def load_raw_records(path: Path) -> list[dict[str, Any]]:
    """Raw records (used for the sample new tickets, which have no dates or status)."""
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as fh:
        return [r for r in _records(json.load(fh)) if isinstance(r, dict)]

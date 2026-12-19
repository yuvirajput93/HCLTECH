"""How tickets and queries are turned into text for the two indexes (design A1, §3.1)."""

from __future__ import annotations

from hcltech.schemas import Ticket


def lexical_document(ticket: Ticket) -> str:
    """Subject twice (it is the densest summary), then description and curated tags.

    Resolution notes are deliberately excluded: they are shown, not matched on (A1).
    """
    return " ".join([ticket.subject, ticket.subject, ticket.description, " ".join(ticket.tags)])


def semantic_document(ticket: Ticket) -> str:
    return f"{ticket.subject}. {ticket.description} {' '.join(ticket.tags)}".strip()


def query_text(subject: str, description: str) -> str:
    return f"{subject} {description}".strip()

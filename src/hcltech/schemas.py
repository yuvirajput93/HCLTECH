"""Pydantic models: the ticket domain model and the API request/response bodies."""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

MAX_CHARS = 5000


def _clean(value: str | None) -> str:
    """Trim whitespace and cut to MAX_CHARS (test E-3)."""
    return (value or "").strip()[:MAX_CHARS]


class Ticket(BaseModel):
    """A support ticket, historical (T-xxxx) or created in this app (N-xxxx)."""

    model_config = ConfigDict(extra="ignore")

    ticket_id: str = Field(min_length=1)
    subject: str = ""
    description: str = ""
    resolution_notes: str | None = None
    category: str | None = None
    tags: list[str] = Field(default_factory=list)
    created_at: date
    status: str = "resolved"
    source: Literal["history", "created"] = "history"

    @field_validator("tags", mode="before")
    @classmethod
    def _tags_default(cls, value: object) -> object:
        return [] if value is None else value  # test D-3

    @model_validator(mode="after")
    def _has_text(self) -> Ticket:
        if not (self.subject.strip() or self.description.strip()):
            raise ValueError("ticket has neither subject nor description")
        return self

    @property
    def is_resolved(self) -> bool:
        return self.status == "resolved"


class QueryText(BaseModel):
    """Subject and/or description of a new ticket. At least one must be non-empty."""

    subject: str = Field(default="", description="Ticket subject")
    description: str = Field(default="", description="Ticket description")

    @field_validator("subject", "description", mode="before")
    @classmethod
    def _normalise(cls, value: str | None) -> str:
        return _clean(value)

    @model_validator(mode="after")
    def _not_empty(self) -> QueryText:
        if not (self.subject or self.description):
            raise ValueError("Provide a subject or a description (both are empty).")  # E-1
        return self


class SimilarRequest(QueryText):
    top_k: int = Field(default=3, ge=1, le=10, description="How many results to return (1-10)")


class CreateTicketRequest(QueryText):
    top_k: int = Field(default=3, ge=1, le=10)


class ResolveTicketRequest(BaseModel):
    resolution_notes: str = Field(min_length=1)
    tags: list[str] = Field(default_factory=list)

    @field_validator("resolution_notes", mode="before")
    @classmethod
    def _notes(cls, value: str | None) -> str:
        return _clean(value)  # whitespace-only → "" → fails min_length (test C-4)

    @field_validator("tags", mode="before")
    @classmethod
    def _tags(cls, value: list[str] | None) -> list[str]:
        cleaned = [str(t).strip().lower() for t in (value or []) if str(t).strip()]
        return list(dict.fromkeys(cleaned))[:10]


Band = Literal["strong", "possible"]
Banner = Literal["strong_match", "no_confident_match"]


class RelatedTicket(BaseModel):
    """Another matched ticket that was resolved with the same fix as the card it belongs to."""

    ticket_id: str
    subject: str
    score: float
    created_at: date


class SimilarResult(BaseModel):
    """One card = one distinct fix, shown through its best-matching ticket."""

    ticket_id: str
    subject: str
    description: str
    category: str | None
    resolution_notes: str | None
    tags: list[str]
    created_at: date
    score: float
    lexical: float
    semantic: float | None
    band: Band
    matched_terms: list[str]
    group_size: int = Field(1, description="How many matched tickets used this same fix (this one included)")
    same_fix_tickets: list[RelatedTicket] = Field(default_factory=list)


class SimilarResponse(BaseModel):
    banner: Banner
    mode: Literal["hybrid", "lexical"]
    thresholds: dict[str, float]
    results: list[SimilarResult]
    tie_extended: bool = Field(
        False, description="More than top_k cards were returned because they tied at the cut-off"
    )
    more_available: int = Field(0, description="Further distinct fixes above the Possible line not shown")


class CreateTicketResponse(BaseModel):
    ticket: Ticket
    similar: SimilarResponse


class ResolveTicketResponse(BaseModel):
    ticket: Ticket
    index_size: int


class ExampleTicket(BaseModel):
    ticket_id: str
    subject: str
    description: str


class Health(BaseModel):
    status: Literal["ok"]
    mode: Literal["hybrid", "lexical"]
    requested_mode: Literal["hybrid", "lexical"]
    index_size: int
    open_tickets: int
    created_tickets: int

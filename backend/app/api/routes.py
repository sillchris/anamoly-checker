"""API endpoints. Thin wrappers over the database and rule code."""

from datetime import date
from typing import Annotated, Self

from fastapi import APIRouter, Query
from pydantic import BaseModel

from app.db import fetch_transactions
from app.models import Transaction

router = APIRouter()


class TransactionOut(BaseModel):
    """A transaction as returned by the API.

    amount is a string, not a float: JSON numbers are floats in most clients,
    and money should not pick up binary rounding errors in transit.
    """

    id: int
    vendor: str
    amount: str
    posted: date

    @classmethod
    def from_model(cls, t: Transaction) -> Self:
        return cls(id=t.id, vendor=t.vendor, amount=str(t.amount), posted=t.posted)


@router.get("/transactions", response_model=list[TransactionOut])
def list_transactions(
    vendor: str | None = None,
    start: date | None = None,
    end: date | None = None,
    limit: Annotated[int, Query(ge=1, le=1000)] = 100,
) -> list[TransactionOut]:
    """List transactions, optionally filtered by exact vendor name and date range.

    start and end are inclusive (YYYY-MM-DD). Results are ordered by id and
    capped at limit (default 100, maximum 1000).
    """
    txns = fetch_transactions(vendor=vendor, start=start, end=end)
    return [TransactionOut.from_model(t) for t in txns[:limit]]

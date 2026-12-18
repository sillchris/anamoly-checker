"""API endpoints. Thin wrappers over the database and rule code."""

from dataclasses import asdict
from datetime import date
from typing import Annotated, Literal, Self

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from app.anomalies import RULES, Anomaly, detect_anomalies
from app.db import fetch_transactions
from app.models import Transaction
from app.rules.benford import benford_test

router = APIRouter()

RuleName = Literal["duplicate", "round_number", "outlier"]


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


class AnomalyOut(BaseModel):
    id: int
    rule: str
    reason: str
    vendor: str
    amount: str
    posted: date

    @classmethod
    def from_model(cls, a: Anomaly) -> Self:
        return cls(
            id=a.id,
            rule=a.rule,
            reason=a.reason,
            vendor=a.vendor,
            amount=str(a.amount),
            posted=a.posted,
        )


class BenfordOut(BaseModel):
    sample_size: int
    chi_square: float
    mad: float
    conformity: str
    flagged: bool
    observed: dict[int, float]
    expected: dict[int, float]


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


@router.get("/anomalies", response_model=list[AnomalyOut])
def list_anomalies(
    rule: Annotated[list[RuleName] | None, Query()] = None,
    vendor: str | None = None,
    start: date | None = None,
    end: date | None = None,
    limit: Annotated[int, Query(ge=1, le=1000)] = 100,
) -> list[AnomalyOut]:
    """List flagged transactions, one entry per rule that flagged them.

    The rules always run on the full ledger, so each vendor's normal range and
    the duplicate matches do not shift with your filters. vendor, start, and
    end then narrow the flagged results. Repeat rule to select several, for
    example ?rule=duplicate&rule=outlier. Default is all rules.
    """
    anomalies = detect_anomalies(fetch_transactions(), rule or RULES)
    return [
        AnomalyOut.from_model(a)
        for a in anomalies
        if (vendor is None or a.vendor == vendor)
        and (start is None or a.posted >= start)
        and (end is None or a.posted <= end)
    ][:limit]


@router.get("/anomalies/benford", response_model=BenfordOut)
def benford(vendor: str | None = None) -> BenfordOut:
    """Benford's Law first-digit test on all amounts, or on one vendor's amounts.

    A dataset-level signal, not a per-transaction flag. It needs at least 100
    non-zero amounts, and it is unreliable on narrow-range data such as a
    single vendor's prices.
    """
    amounts = [t.amount for t in fetch_transactions(vendor=vendor)]
    try:
        result = benford_test(amounts)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return BenfordOut(**asdict(result))

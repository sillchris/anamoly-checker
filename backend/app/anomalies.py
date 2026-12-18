"""Run the per-transaction rules and report their results in one common shape.

Each rule returns something different (id pairs, flags with a unit, flags with
bounds). This module adapts them to a single Anomaly record. One transaction
can appear more than once if it trips several rules.

Benford's Law is not included: it judges a whole set of amounts, not individual
transactions, so it has its own endpoint.
"""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from app.models import Transaction
from app.rules.duplicates import find_duplicates_hash
from app.rules.outliers import find_outliers
from app.rules.round_numbers import find_round_numbers

RULES: tuple[str, ...] = ("duplicate", "round_number", "outlier")


@dataclass(frozen=True)
class Anomaly:
    id: int
    rule: str
    reason: str
    vendor: str
    amount: Decimal
    posted: date


def detect_anomalies(
    txns: list[Transaction],
    rules: Collection[str] = RULES,
) -> list[Anomaly]:
    """Run the selected rules and return anomalies ordered by transaction id.

    Duplicates are reported on the later transaction of each pair, pointing at
    the earliest copy, so the original is not flagged as its own duplicate.
    """
    by_id = {t.id: t for t in txns}
    found: list[tuple[int, str, str]] = []  # (transaction id, rule, reason)

    if "duplicate" in rules:
        earliest: dict[int, int] = {}
        for first, later in find_duplicates_hash(txns):
            earliest[later] = min(earliest.get(later, first), first)
        found += [
            (later, "duplicate", f"duplicate of transaction {first}")
            for later, first in earliest.items()
        ]

    if "round_number" in rules:
        found += [
            (f.id, "round_number", f"exact multiple of {f.unit}") for f in find_round_numbers(txns)
        ]

    if "outlier" in rules:
        found += [
            (
                f.id,
                "outlier",
                f"amount outside {f.lower_bound:.2f} to {f.upper_bound:.2f} for this vendor",
            )
            for f in find_outliers(txns)
        ]

    return [
        Anomaly(
            id=txn_id,
            rule=rule,
            reason=reason,
            vendor=by_id[txn_id].vendor,
            amount=by_id[txn_id].amount,
            posted=by_id[txn_id].posted,
        )
        for txn_id, rule, reason in sorted(found, key=lambda item: (item[0], item[1]))
    ]

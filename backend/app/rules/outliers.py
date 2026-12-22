"""Per-vendor outlier detection using Tukey's IQR fences.

For each vendor, the normal range comes from that vendor's own transactions:
anything below Q1 - k*IQR or above Q3 + k*IQR is flagged (k defaults to 1.5).
Vendors with fewer than min_group_size transactions are skipped, since
quartiles on a handful of values are not meaningful.

Vendor names are normalized before grouping, so "Acme" and "  ACME " count as
one vendor. Flags report the normalized (lowercase) name.

Quartiles use the inclusive method so results match PostgreSQL's PERCENTILE_CONT
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal
from statistics import quantiles

from app.models import Transaction
from app.rules.common import normalize_vendor


@dataclass(frozen=True)
class OutlierFlag:
    id: int
    vendor: str
    amount: Decimal
    lower_bound: Decimal
    upper_bound: Decimal


def find_outliers(
    txns: list[Transaction],
    multiplier: float = 1.5,
    min_group_size: int = 5,
) -> list[OutlierFlag]:
    """Flag amounts outside each vendor's IQR fences.

    Time complexity: O(n log n), dominated by sorting inside quantiles.
    """
    by_vendor: dict[str, list[Transaction]] = defaultdict(list)
    for t in txns:
        by_vendor[normalize_vendor(t.vendor)].append(t)

    k = Decimal(str(multiplier))  # Decimal * float raises TypeError
    flags: list[OutlierFlag] = []

    for vendor, group in by_vendor.items():
        if len(group) < min_group_size:
            continue

        q1, _, q3 = quantiles([t.amount for t in group], n=4, method="inclusive")
        spread = (q3 - q1) * k
        lower, upper = q1 - spread, q3 + spread

        for t in group:
            if t.amount < lower or t.amount > upper:
                flags.append(OutlierFlag(t.id, vendor, t.amount, lower, upper))

    return flags

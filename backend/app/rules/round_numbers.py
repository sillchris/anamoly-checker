"""Round-number detection.

Real transactions (invoices with tax, usage-based charges, payroll) rarely
land on exact round amounts. Payments of exactly 5,000.00 or 10,000.00 can
indicate estimates, manual journal entries, or amounts set to sit just
under an approval limit.

A round amount is a weak signal on its own. Treat it as a prioritization
aid and combine it with other rules (duplicates, outliers) before escalating.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from app.rules.duplicates import Transaction

# Checked from largest to smallest so each flag reports its roundest unit.
DEFAULT_UNITS: tuple[Decimal, ...] = (
    Decimal("1000"),
    Decimal("500"),
    Decimal("100"),
)
DEFAULT_MIN_AMOUNT = Decimal("500")


@dataclass(frozen=True)
class RoundNumberFlag:
    id: int
    amount: Decimal
    unit: Decimal  # the largest unit the amount is  an exact multiple of


def find_round_numbers(
    txns: list[Transaction],
    min_amount: Decimal = DEFAULT_MIN_AMOUNT,
    units: tuple[Decimal, ...] = DEFAULT_UNITS,
) -> list[RoundNumberFlag]:
    """Flag transactions whose absolute amount is an exact multiple of a round unit.

    Amounts below min_amount are skipped, since small round payments (a 100
    parking fee) are normal. Negative amounts (refunds, reversals) are
    checked by absolute value. Units are tried largest first.

    Time complexity: O(n * u) where u is the number of units, effectively O(n).
    """
    ordered_units = sorted(units, reverse=True)
    flags: list[RoundNumberFlag] = []

    for t in txns:
        magnitude = abs(t.amount)
        if magnitude < min_amount:
            continue
        for unit in ordered_units:
            if magnitude % unit == 0:
                flags.append(RoundNumberFlag(id=t.id, amount=t.amount, unit=unit))
                break
    return flags

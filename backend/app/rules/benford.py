"""Benford's law firs-digit test.

The leading digit d appears with probability log10(1 + 1/d): about 30%
   of amounts start with 1, and under 5% start with 9. Fabricated or manipulated
   amounts often drift away from this pattern.

This rule is a dataset-level signal, not a per-transaction flag. Use it to
   decide where to look harder (for example, one vendor or one cost center),
   then drill into the individual transactions.

Two measures are reported:
- chi-square: sensitive to sample size (large samples flag trivial drift)
- MAD (mean absolute deviation): Nigrini's thresholds are the usual audit
  convention and are less sample-size dependent

"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from math import log10

MIN_SAMPLE = 100
CHI_SQUARE_CRITICAL_5PCT = 15.507  # 8 degress of freedom, p = 0.05

# Nigrini's MAD threshholds for first-digit tests.
MAD_CLOSE = 0.006
MAD_ACCEPTABLE = 0.012
MAD_MARGINAL = 0.015

EXPECTED: dict[int, float] = {d: log10(1 + 1 / d) for d in range(1, 10)}


@dataclass(frozen=True)
class BenfordResult:
    sample_size: int
    observed: dict[int, float]  # digit -> observed proportiion
    expected: dict[int, float]  # digit -> Benford proportion
    chi_square: float
    mad: float
    conformity: str  # "close", "acceptable", "marginal", or "nonconforming"
    flagged: bool


def first_digit(amount: Decimal) -> int | None:
    """Return the leading non-zero digit of an amount, or None for zero"""
    if amount == 0:
        return None
    digits = abs(amount).normalize().as_tuple().digits
    return digits[0]


def _classify(mad: float) -> str:
    if mad <= MAD_CLOSE:
        return "close"
    if mad <= MAD_ACCEPTABLE:
        return "acceptable"
    if mad <= MAD_MARGINAL:
        return "marginal"
    return "nonconforming"


def benford_test(amounts: list[Decimal]) -> BenfordResult:
    """Compare first-digit frequencies against Benford's law.

    Zero amounts are ignored.  Raises ValueError if fewer than MIN_SAMPLE
    non-zero amounts are supplied, since the test is unreliable on small
    samples.
    """
    digits = [d for a in amounts if (d := first_digit(a)) is not None]
    n = len(digits)
    if n < MIN_SAMPLE:
        raise ValueError(f"Need at least {MIN_SAMPLE} non-zero amounts, got {n}")

    counts = {d: 0 for d in range(1, 10)}
    for d in digits:
        counts[d] += 1

    observed = {d: counts[d] / n for d in counts}
    chi_square = sum((counts[d] - n * EXPECTED[d]) ** 2 / (n * EXPECTED[d]) for d in counts)

    mad = sum(abs(observed[d] - EXPECTED[d]) for d in counts) / 9
    conformity = _classify(mad)

    return BenfordResult(
        sample_size=n,
        observed=observed,
        expected=EXPECTED,
        chi_square=chi_square,
        mad=mad,
        conformity=conformity,
        flagged=conformity in ("marginal", "nonconforming")
        and chi_square > CHI_SQUARE_CRITICAL_5PCT,
    )

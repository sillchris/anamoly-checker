from decimal import Decimal

import pytest

from app.rules.benford import EXPECTED, MIN_SAMPLE, benford_test, first_digit


def benford_amounts(n: int) -> list[Decimal]:
    """Deterministic data whose leading digits match Benford's law."""
    amounts: list[Decimal] = []
    for d, p in EXPECTED.items():
        amounts += [Decimal(f"{d}23.45")] * round(n * p)
    return amounts


def uniform_amounts(n: int) -> list[Decimal]:
    """Deterministic data with every leading digit equally likely."""
    return [Decimal(f"{(i % 9) + 1}23.45 ") for i in range(n)]


@pytest.mark.parametrize(
    ("amount", "expected"),
    [
        ("123.45", 1),
        ("-987.00", 9),
        ("0.0045", 4),
        ("5000", 5),
        ("0", None),
        ("0.00", None),
    ],
)
def test_first_digit(amount, expected):
    assert first_digit(Decimal(amount)) == expected


def test_conforming_data_is_not_flagged():
    result = benford_test(benford_amounts(1000))
    assert result.conformity == "close"
    assert result.flagged is False


def test_uniform_digits_are_flagged():
    result = benford_test(uniform_amounts(1000))
    assert result.conformity == "nonconforming"
    assert result.flagged is True


def test_zero_amounts_are_ignored():
    amounts = benford_amounts(1000) + [Decimal("0")] * 50
    assert benford_test(amounts).sample_size == len(benford_amounts(1000))


def test_too_small_sample_raises():
    with pytest.raises(ValueError, match="at least"):
        benford_test(benford_amounts(MIN_SAMPLE // 2))


def test_observed_proportions_sum_to_one():
    result = benford_test(uniform_amounts(900))
    assert sum(result.observed.values()) == pytest.approx(1.0)

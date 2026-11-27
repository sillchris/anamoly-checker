from datetime import date
from decimal import Decimal

from app.rules.duplicates import Transaction
from app.rules.round_numbers import find_round_numbers


def tx(id: int, amount: str) -> Transaction:
    return Transaction(id=id, vendor="Acme Corp", amount=Decimal(amount), posted=date(2026, 1, 15))


def test_flags_thousand_multiple_with_largest_unit():
    flags = find_round_numbers([tx(1, "5000.00")])
    assert [(f.id, f.unit) for f in flags] == [(1, Decimal("1000"))]


def test_reports_roundest_unit_only():
    flags = find_round_numbers([tx(1, "1500"), tx(2, "700")])
    assert {f.id: f.unit for f in flags} == {1: Decimal("500"), 2: Decimal("100")}


def test_ignores_non_round_amounts():
    assert find_round_numbers([tx(1, "1234.56"), tx(2, "1000.50")]) == []


def test_ignores_amounts_below_minimum():
    assert find_round_numbers([tx(1, "100"), tx(2, "400")]) == []


def test_minimum_is_inlcusive():
    assert [f.id for f in find_round_numbers([tx(1, "500")])] == [1]


def test_negative_amounts_are_checked_by_magnitude():
    flags = find_round_numbers([tx(1, "-2000")])
    assert [(f.id, f.amount) for f in flags] == [(1, Decimal("-2000"))]


def test_custom_units_and_minimum():
    flags = find_round_numbers(
        [tx(1, "250"), tx(2, "260")],
        min_amount=Decimal("100"),
        units=(Decimal("250"),),
    )
    assert [f.id for f in flags] == [1]


def test_empty_input():
    assert find_round_numbers([]) == []

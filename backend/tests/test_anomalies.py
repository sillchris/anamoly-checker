from datetime import date
from decimal import Decimal

from app.anomalies import detect_anomalies
from app.models import Transaction


def tx(id: int, amount: str, vendor: str = "Acme Corp") -> Transaction:
    return Transaction(id=id, vendor=vendor, amount=Decimal(amount), posted=date(2026, 1, 15))


def test_duplicate_is_reported_on_the_later_transaction():
    result = detect_anomalies([tx(1, "123.45"), tx(2, "123.45")])

    assert [(a.id, a.rule, a.reason) for a in result] == [
        (2, "duplicate", "duplicate of transaction 1")
    ]


def test_three_way_duplicate_points_at_the_earliest_copy():
    txns = [tx(1, "123.45"), tx(2, "123.45"), tx(3, "123.45")]

    result = detect_anomalies(txns, rules=["duplicate"])

    assert [(a.id, a.reason) for a in result] == [
        (2, "duplicate of transaction 1"),
        (3, "duplicate of transaction 1"),
    ]


def test_round_number_reason_names_the_unit():
    result = detect_anomalies([tx(1, "5000.00")])

    assert [(a.id, a.rule, a.reason) for a in result] == [
        (1, "round_number", "exact multiple of 1000")
    ]


def test_one_transaction_can_trip_several_rules():
    txns = [tx(i, str(100 + i)) for i in range(10)] + [tx(99, "5000")]

    result = detect_anomalies(txns)

    assert sorted(a.rule for a in result if a.id == 99) == ["outlier", "round_number"]


def test_rules_argument_limits_which_rules_run():
    txns = [tx(i, str(100 + i)) for i in range(10)] + [tx(99, "5000")]

    result = detect_anomalies(txns, rules=["round_number"])

    assert [(a.id, a.rule) for a in result] == [(99, "round_number")]


def test_results_carry_vendor_amount_and_date():
    result = detect_anomalies([tx(1, "5000.00", vendor="Atlas Freight")])

    assert result[0].vendor == "Atlas Freight"
    assert result[0].amount == Decimal("5000.00")
    assert result[0].posted == date(2026, 1, 15)


def test_empty_input():
    assert detect_anomalies([]) == []

from datetime import date
from decimal import Decimal

from app.rules.duplicates import Transaction
from app.rules.outliers import find_outliers


def tx(id: int, amount: str, vendor: str = "Acme Corp") -> Transaction:
    return Transaction(id=id, vendor=vendor, amount=Decimal(amount), posted=date(2026, 1, 15))


def test_flags_only_the_huge_amount():
    txns = [tx(i, str(100 + i)) for i in range(10)]  # 100 to 109
    txns.append(tx(99, "5000"))
    flags = find_outliers(txns)
    assert [f.id for f in flags] == [99]


def test_each_vendor_has_its_own_normal_range():
    cheap = [tx(i, str(100 + i), vendor="Cheap Co") for i in range(10)]
    pricey = [tx(100 + i, str(5000 + i), vendor="Pricey Co") for i in range(10)]
    odd_one = tx(200, "5004", vendor="Cheap Co")

    flags = find_outliers(cheap + pricey + [odd_one])

    assert [f.id for f in flags] == [200]


def test_group_at_minimum_size_is_checked():
    txns = [tx(i, str(100 + i)) for i in range(5)]
    txns.append(tx(99, "5000"))

    flags = find_outliers(txns, min_group_size=6)

    assert [f.id for f in flags] == [99]


def test_group_below_minimum_size_is_skipped():
    txns = [tx(i, str(100 + i)) for i in range(5)]
    txns.append(tx(99, "5000"))

    flags = find_outliers(txns, min_group_size=7)

    assert flags == []


def test_vendor_names_are_normalized():
    txns = [
        tx(0, "100", vendor="Acme"),
        tx(1, "101", vendor="Acme"),
        tx(2, "102", vendor="Acme"),
        tx(3, "103", vendor="  ACME "),
        tx(4, "104", vendor="  ACME "),
        tx(5, "105", vendor="  ACME "),
        tx(99, "5000", vendor="acme"),
    ]

    flags = find_outliers(txns)

    assert [f.id for f in flags] == [99]


def test_empty_input():
    assert find_outliers([]) == []


def test_identical_amounts_are_not_flagged():
    txns = [tx(i, "100") for i in range(10)]

    assert find_outliers(txns) == []


def test_single_deviation_from_constant_amounts_is_flagged():
    txns = [tx(i, "100") for i in range(9)]
    txns.append(tx(99, "101"))

    flags = find_outliers(txns)

    assert [f.id for f in flags] == [99]

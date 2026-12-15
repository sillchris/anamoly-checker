from datetime import date
from decimal import Decimal

import pytest

from app.models import Transaction
from app.rules.duplicates import find_duplicates_hash, find_duplicates_naive

IMPLEMENTATIONS = [find_duplicates_naive, find_duplicates_hash]


def tx(
    id: int, vendor: str = "Acme Corp", amount: str = "100.00", posted: date = date(2026, 1, 15)
) -> Transaction:
    return Transaction(id=id, vendor=vendor, amount=Decimal(amount), posted=posted)


@pytest.mark.parametrize("find", IMPLEMENTATIONS)
def test_flags_exact_duplicate(find):
    assert find([tx(1), tx(2)]) == {(1, 2)}


@pytest.mark.parametrize("find", IMPLEMENTATIONS)
def test_ignores_case_and_whitespace_in_vendor(find):
    assert find([tx(1), tx(2, vendor="   acme   CORP ")]) == {(1, 2)}


@pytest.mark.parametrize("find", IMPLEMENTATIONS)
def test_different_amount_or_date_is_not_duplicate(find):
    txns = [tx(1), tx(2, amount="100.01"), tx(3, posted=date(2026, 1, 16))]
    assert find(txns) == set()


@pytest.mark.parametrize("find", IMPLEMENTATIONS)
def test_three_way_duplicate_yields_all_pairs(find):
    assert find([tx(1), tx(2), tx(3)]) == {(1, 2), (1, 3), (2, 3)}


@pytest.mark.parametrize("find", IMPLEMENTATIONS)
def test_empty_input(find):
    assert find([]) == set()


def test_implementations_agree_on_larger_input():
    txns = [
        tx(i, vendor=f"Vendor {i % 7}", amount=str(i % 5), posted=date(2026, 1, 1 + i % 3))
        for i in range(200)
    ]
    assert find_duplicates_naive(txns) == find_duplicates_hash(txns)

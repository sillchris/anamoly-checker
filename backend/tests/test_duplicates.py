from datetime import date
from decimal import Decimal

import pytest

from app.rules.duplicates import (
    Transaction,
    find_duplicates_hash,
    find_duplicate_naive
)

IMPLEMENTATIONS = [find_duplicate_naive, find_duplicates_hash]


def tx(id: int, vendor: str = "Acme Corp", amount: str = "100.00",
       posted: date = date(2026, 1, 15)) -> Transaction:
    return Transaction(id=id, vendor=vendor, amount = Decimal(amount),
                       posted = posted)


@pytest.mark.parametrize("find", IMPLEMENTATIONS)
def test_ignore_case_and_whitespaces_in_vendor(find):
    assert find([tx(1), tx(2, vendor=". acme CORP ")]) == {(1, 2)}
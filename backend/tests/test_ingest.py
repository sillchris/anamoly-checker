from datetime import date
from decimal import Decimal

import pytest

from app.ingest import MAX_REPORTED_ERRORS, LedgerFormatError, parse_ledger

HEADER = "id,vendor,amount,posted\n"


def errors_for(text: str) -> list[str]:
    with pytest.raises(LedgerFormatError) as exc_info:
        parse_ledger(text)
    return exc_info.value.errors


def test_parses_valid_rows():
    txns = parse_ledger(HEADER + "1,Acme Corp,100.50,2026-01-15\n2,Atlas,3200,2026-02-01\n")

    assert [(t.id, t.vendor, t.amount, t.posted) for t in txns] == [
        (1, "Acme Corp", Decimal("100.50"), date(2026, 1, 15)),
        (2, "Atlas", Decimal("3200"), date(2026, 2, 1)),
    ]


def test_trims_whitespace_around_values():
    txns = parse_ledger(HEADER + " 1 , Acme Corp , 100.50 , 2026-01-15 \n")

    assert txns[0].vendor == "Acme Corp"
    assert txns[0].amount == Decimal("100.50")


def test_missing_columns_are_named():
    errors = errors_for("id,vendor,amount\n1,Acme,100\n")

    assert errors == ["missing column(s): posted"]


def test_empty_file_reports_missing_columns():
    assert errors_for("")[0].startswith("missing column(s)")


def test_header_only_file_has_no_data_rows():
    assert errors_for(HEADER) == ["file has no data rows"]


def test_errors_include_line_numbers():
    errors = errors_for(HEADER + "1,Acme,100,2026-01-15\n2,Acme,abc,2026-01-15\n")

    assert errors == ["line 3: amount must be a number"]


@pytest.mark.parametrize(
    ("row", "message"),
    [
        ("x,Acme,100,2026-01-15", "id must be a whole number"),
        ("1,,100,2026-01-15", "vendor is empty"),
        ("1,Acme,abc,2026-01-15", "amount must be a number"),
        ("1,Acme,NaN,2026-01-15", "amount must be a finite number"),
        ("1,Acme,12345678901,2026-01-15", "amount is too large"),
        ("1,Acme,10.999,2026-01-15", "amount has more than 2 decimal places"),
        ("1,Acme,100,15/01/2026", "posted must be a date like 2026-01-15"),
        ("1,Acme,100", "posted must be a date like 2026-01-15"),
    ],
)
def test_rejects_bad_rows(row, message):
    assert errors_for(HEADER + row + "\n") == [f"line 2: {message}"]


def test_duplicate_ids_in_file_are_rejected():
    errors = errors_for(HEADER + "1,Acme,100,2026-01-15\n1,Atlas,200,2026-01-16\n")

    assert errors == ["line 3: duplicate id 1 in file"]


def test_reports_every_problem_up_to_the_limit():
    bad_rows = "".join(f"{i},Acme,abc,2026-01-15\n" for i in range(1, 30))

    errors = errors_for(HEADER + bad_rows)

    assert len(errors) == MAX_REPORTED_ERRORS + 1
    assert errors[-1] == f"stopped after {MAX_REPORTED_ERRORS} errors"


def test_one_bad_row_rejects_the_whole_file():
    text = HEADER + "1,Acme,100,2026-01-15\n2,Acme,oops,2026-01-15\n"

    with pytest.raises(LedgerFormatError):
        parse_ledger(text)

"""Parse and validate ledger CSV text. No database access happens here.

Expected columns: id, vendor, amount, posted (YYYY-MM-DD). The whole file is
validated before anything is stored, so a bad row never leaves a half-loaded
ledger behind.
"""

import csv
import io
from collections.abc import Mapping
from datetime import date
from decimal import Decimal, InvalidOperation

from app.models import Transaction

REQUIRED_COLUMNS = ("id", "vendor", "amount", "posted")
MAX_REPORTED_ERRORS = 10
MAX_AMOUNT = Decimal("10000000000")  # NUMERIC(12,2) holds up to 9,999,999,999.99


class LedgerFormatError(ValueError):
    """The file is not a valid ledger. errors lists each problem found."""

    def __init__(self, errors: list[str]) -> None:
        super().__init__("; ".join(errors))
        self.errors = errors


def _field(row: Mapping[str, str | None], name: str) -> str:
    return (row.get(name) or "").strip()


def _parse_row(row: Mapping[str, str | None]) -> Transaction:
    """Convert one CSV row to a Transaction, raising ValueError with a clear reason."""
    try:
        txn_id = int(_field(row, "id"))
    except ValueError:
        raise ValueError("id must be a whole number") from None

    vendor = _field(row, "vendor")
    if not vendor:
        raise ValueError("vendor is empty")

    try:
        amount = Decimal(_field(row, "amount"))
    except InvalidOperation:
        raise ValueError("amount must be a number") from None
    if not amount.is_finite():
        raise ValueError("amount must be a finite number")
    if abs(amount) >= MAX_AMOUNT:
        raise ValueError("amount is too large")
    if amount != amount.quantize(Decimal("0.01")):
        raise ValueError("amount has more than 2 decimal places")

    try:
        posted = date.fromisoformat(_field(row, "posted"))
    except ValueError:
        raise ValueError("posted must be a date like 2026-01-15") from None

    return Transaction(id=txn_id, vendor=vendor, amount=amount, posted=posted)


def parse_ledger(text: str) -> list[Transaction]:
    """Parse ledger CSV text into Transactions, or raise LedgerFormatError.

    Reports up to MAX_REPORTED_ERRORS problems with their line numbers, so a
    user can fix a file in one pass instead of one error at a time.
    """
    reader = csv.DictReader(io.StringIO(text))
    columns = reader.fieldnames or []
    missing = [c for c in REQUIRED_COLUMNS if c not in columns]
    if missing:
        raise LedgerFormatError([f"missing column(s): {', '.join(missing)}"])

    txns: list[Transaction] = []
    errors: list[str] = []
    seen: set[int] = set()

    for row in reader:
        try:
            txn = _parse_row(row)
            if txn.id in seen:
                raise ValueError(f"duplicate id {txn.id} in file")
            seen.add(txn.id)
        except ValueError as exc:
            errors.append(f"line {reader.line_num}: {exc}")
            if len(errors) >= MAX_REPORTED_ERRORS:
                errors.append(f"stopped after {MAX_REPORTED_ERRORS} errors")
                break
            continue
        txns.append(txn)

    if errors:
        raise LedgerFormatError(errors)
    if not txns:
        raise LedgerFormatError(["file has no data rows"])
    return txns

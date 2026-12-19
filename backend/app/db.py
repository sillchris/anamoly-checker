"""Postgres access: connect, load ledger data, and read transactions back.

The connection URL comes from the DATABASE_URL environment variable. If it is
not set, the local default below is used, which matches docker-compose.yaml
when you have not changed the credentials in .env.

Run this module to load the sample ledger:
    python -m app.db
"""

from __future__ import annotations

import os
from datetime import date
from pathlib import Path
from typing import Any

import psycopg

from app.ingest import parse_ledger
from app.models import Transaction

DEFAULT_URL = "postgresql://anomaly:anomaly@localhost:5432/anomaly"
DEFAULT_CSV = Path(__file__).resolve().parents[2] / "data" / "sample_ledger.csv"

INSERT_SQL = """
    INSERT INTO transactions (id, vendor, amount, posted)
    VALUES (%s, %s, %s, %s)
    ON CONFLICT (id) DO NOTHING
"""


def get_connection() -> psycopg.Connection[tuple[Any, ...]]:
    """Open a connection using DATABASE_URL, or the local default.

    Use it as a context manager: the transaction commits when the block ends
    normally, rolls back on an error, and the connection is closed either way.
    """
    return psycopg.connect(os.environ.get("DATABASE_URL", DEFAULT_URL))


def _count_rows(cur: psycopg.Cursor[tuple[Any, ...]]) -> int:
    cur.execute("SELECT COUNT(*) FROM transactions")
    row = cur.fetchone()
    if row is None:
        raise RuntimeError("COUNT(*) returned no row")
    return int(row[0])


def insert_transactions(txns: list[Transaction]) -> int:
    """Insert transactions and return how many were new.

    Safe to run more than once: rows whose id already exists are skipped, not
    overwritten. All rows go in as a single database transaction.
    """
    rows = [(t.id, t.vendor, t.amount, t.posted) for t in txns]
    with get_connection() as conn, conn.cursor() as cur:
        before = _count_rows(cur)
        cur.executemany(INSERT_SQL, rows)
        after = _count_rows(cur)
    return after - before


def load_csv(path: str | Path = DEFAULT_CSV) -> int:
    """Validate a ledger CSV file and insert it. Returns how many rows were new."""
    text = Path(path).read_text(encoding="utf-8-sig")
    return insert_transactions(parse_ledger(text))


def fetch_transactions(
    vendor: str | None = None,
    start: date | None = None,
    end: date | None = None,
) -> list[Transaction]:
    """Read transactions as Transaction objects, optionally filtered.

    vendor matches the stored name exactly. start and end are inclusive.
    All values are passed as query parameters, never built into the SQL text.
    """
    conditions: list[str] = []
    params: list[object] = []

    if vendor is not None:
        conditions.append("vendor = %s")
        params.append(vendor)
    if start is not None:
        conditions.append("posted >= %s")
        params.append(start)
    if end is not None:
        conditions.append("posted <= %s")
        params.append(end)

    sql = "SELECT id, vendor, amount, posted FROM transactions"
    if conditions:
        sql += " WHERE " + " AND ".join(conditions)
    sql += " ORDER BY id"

    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(sql, params)
        return [
            Transaction(id=row[0], vendor=row[1], amount=row[2], posted=row[3])
            for row in cur.fetchall()
        ]


if __name__ == "__main__":
    inserted = load_csv()
    print(f"Inserted {inserted} new transactions")
    print(f"Total in database: {len(fetch_transactions())}")

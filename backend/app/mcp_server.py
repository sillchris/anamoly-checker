"""MCP server that exposes the ledger checks as read-only tools for an AI agent.

Run it from backend/ (database up, mcp extra installed):
    python -m app.mcp_server         # runs over stdio, for an MCP client
    npx @modelcontextprotocol/inspector python -m app.mcp_server   # try the tools

stdio servers speak the protocol on stdout, so never use print() here.
"""

from __future__ import annotations

from collections import Counter
from datetime import date
from decimal import Decimal
from typing import Any

from mcp.server.fastmcp import FastMCP

from app.anomalies import detect_anomalies
from app.db import fetch_transactions, get_connection
from app.models import Transaction
from app.rules.benford import MIN_SAMPLE, benford_test
from app.rules.common import normalize_vendor

mcp = FastMCP("anomaly-checker")

MAX_RESULTS = 100


def _parse_date(value: str | None, name: str) -> date | None:
    if value is None:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise ValueError(f"{name} must be a date like 2025-03-31, got {value!r}") from None


def _check_vendor(txns: list[Transaction], vendor: str | None) -> str | None:
    """Return the normalized vendor, or raise a readable error if it is unknown."""
    if vendor is None:
        return None
    wanted = normalize_vendor(vendor)
    if wanted not in {normalize_vendor(t.vendor) for t in txns}:
        raise ValueError(f"Unknown vendor {vendor!r}. Call list_vendors to see valid names.")
    return wanted


def build_anomaly_report(
    txns: list[Transaction],
    rule: str,
    vendor: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    limit: int = 20,
) -> dict[str, Any]:
    """Run one rule on the whole ledger, then filter and summarize the flags.

    The rule always sees every transaction, so a vendor's normal range (or the
    other copy of a duplicate) does not change with the filters. The filters
    only narrow which flags are reported.
    """
    start = _parse_date(start_date, "start_date")
    end = _parse_date(end_date, "end_date")
    limit = max(1, min(limit, MAX_RESULTS))
    wanted = _check_vendor(txns, vendor)

    flags = [
        a
        for a in detect_anomalies(txns, rules=[rule])
        if (wanted is None or normalize_vendor(a.vendor) == wanted)
        and (start is None or a.posted >= start)
        and (end is None or a.posted <= end)
    ]
    flags.sort(key=lambda a: a.amount, reverse=True)

    by_vendor = Counter(normalize_vendor(a.vendor) for a in flags)
    return {
        "total_flagged": len(flags),
        "returned": min(limit, len(flags)),
        "flagged_by_vendor": dict(by_vendor.most_common()),
        "anomalies": [
            {
                "id": a.id,
                "vendor": a.vendor,
                "amount": str(a.amount),
                "posted": a.posted.isoformat(),
                "reason": a.reason,
            }
            for a in flags[:limit]
        ],
    }


def build_outlier_report(
    txns: list[Transaction],
    vendor: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    limit: int = 20,
) -> dict[str, Any]:
    return build_anomaly_report(txns, "outlier", vendor, start_date, end_date, limit)


def build_vendor_report(rows: list[tuple[str, int]]) -> dict[str, Any]:
    """List vendors with their transaction counts, plus the total (models miscount long lists)."""
    return {
        "total_vendors": len(rows),
        "vendors": [{"vendor": name, "transactions": count} for name, count in rows],
    }


def _vendors_most_off_benford(
    txns: list[Transaction], start: date | None, end: date | None
) -> list[dict[str, Any]]:
    """Per-vendor Benford results, worst first, for vendors with enough payments to test."""
    names: dict[str, str] = {}
    amounts: dict[str, list[Decimal]] = {}
    for t in txns:
        if (start is None or t.posted >= start) and (end is None or t.posted <= end):
            key = normalize_vendor(t.vendor)
            names.setdefault(key, t.vendor)
            amounts.setdefault(key, []).append(t.amount)

    results: list[dict[str, Any]] = []
    for key, values in amounts.items():
        try:
            result = benford_test(values)
        except ValueError:
            continue  # too few payments to test this vendor
        results.append(
            {
                "vendor": names[key],
                "sample_size": result.sample_size,
                "conformity": result.conformity,
                "flagged": result.flagged,
                "mad": round(result.mad, 4),
            }
        )
    results.sort(key=lambda r: r["mad"], reverse=True)
    return results[:3]


def build_benford_report(
    txns: list[Transaction],
    vendor: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
) -> dict[str, Any]:
    """Run Benford's first-digit test on the selected amounts."""
    start = _parse_date(start_date, "start_date")
    end = _parse_date(end_date, "end_date")
    wanted = _check_vendor(txns, vendor)

    amounts = [
        t.amount
        for t in txns
        if (wanted is None or normalize_vendor(t.vendor) == wanted)
        and (start is None or t.posted >= start)
        and (end is None or t.posted <= end)
    ]
    try:
        result = benford_test(amounts)
    except ValueError:
        raise ValueError(
            f"Benford's test needs at least {MIN_SAMPLE} non-zero amounts, but the "
            f"selection has {len(amounts)}. Widen the vendor or date filters."
        ) from None

    digits = [
        {
            "digit": d,
            "observed_pct": round(result.observed[d] * 100, 1),
            "expected_pct": round(result.expected[d] * 100, 1),
        }
        for d in range(1, 10)
    ]
    report: dict[str, Any] = {
        "sample_size": result.sample_size,
        "conformity": result.conformity,
        "flagged": result.flagged,
        "mad": round(result.mad, 4),
        "chi_square": round(result.chi_square, 2),
        "digits": digits,
        "most_over_represented_digit": max(
            digits, key=lambda row: row["observed_pct"] - row["expected_pct"]
        )["digit"],
    }
    if wanted is None:
        report["vendors_most_off_benford"] = _vendors_most_off_benford(txns, start, end)
    return report


@mcp.tool()
def list_vendors() -> dict[str, Any]:
    """List every vendor in the ledger with its number of transactions.

    Call this first to discover the exact vendor names other tools accept.
    Returns total_vendors (the number of vendors) and vendors (each with its name and
    transaction count). Names are returned as stored (original case and spacing).
    """
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT vendor, COUNT(*) FROM transactions GROUP BY vendor ORDER BY vendor")
        return build_vendor_report([(str(row[0]), int(row[1])) for row in cur.fetchall()])


@mcp.tool()
def find_outliers(
    vendor: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    limit: int = 20,
) -> dict[str, Any]:
    """Find payments that are unusually large or small for their vendor.

    Each vendor is judged against its own normal range (Tukey IQR fences, 1.5x),
    so a 5,000 payment can be normal for one vendor and an outlier for another.
    Vendors with fewer than 5 transactions are skipped. Both unusually high and
    unusually low amounts are flagged, and high ones are listed first.

    Arguments, all optional:
    - vendor: a vendor name such as "Atlas Freight" (case does not matter). Use
      list_vendors to see valid names. Omit it to search every vendor.
    - start_date: only payments posted on or after this YYYY-MM-DD date. Leave it out
      for no lower limit.
    - end_date: only payments posted on or before this YYYY-MM-DD date. Leave it out
      for no upper limit. For "after July 1", set start_date only.
    - limit: how many flagged payments to return, 1 to 100 (default 20).

    Returns total_flagged (the full count, even if the list is cut off by limit),
    flagged_by_vendor (count per vendor, highest first), and anomalies (id,
    vendor, amount as a string, posted date, and the reason for each flag).

    Limits: vendors whose amounts are right-skewed get some flags that are just
    large legitimate payments, so treat a flag as a lead to review, not proof.
    """
    return build_anomaly_report(
        fetch_transactions(), "outlier", vendor, start_date, end_date, limit
    )


@mcp.tool()
def find_duplicates(
    vendor: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    limit: int = 20,
) -> dict[str, Any]:
    """Find payments that repeat an earlier payment (possible double payments).

    Two payments are duplicates when they have the same vendor, amount and date.
    Vendor names are compared ignoring case and extra spaces. The flag is placed
    on the later payment, and its reason names the earlier transaction id, so the
    original is never flagged as its own duplicate.

    Arguments, all optional:
    - vendor: a vendor name such as "Atlas Freight" (case does not matter). Use
      list_vendors to see valid names. Omit it to search every vendor.
    - start_date: only payments posted on or after this YYYY-MM-DD date. Leave it out
      for no lower limit.
    - end_date: only payments posted on or before this YYYY-MM-DD date. Leave it out
      for no upper limit. For "after July 1", set start_date only.
    - limit: how many flagged payments to return, 1 to 100 (default 20).

    Returns total_flagged (the full count, even if the list is cut off by limit),
    flagged_by_vendor (count per vendor, highest first), and anomalies (id,
    vendor, amount as a string, posted date, and the reason for each flag).

    Limits: a legitimate repeated charge can look like a duplicate, so a flag is
    worth checking but is not proof of a double payment.
    """
    return build_anomaly_report(
        fetch_transactions(), "duplicate", vendor, start_date, end_date, limit
    )


@mcp.tool()
def find_round_numbers(
    vendor: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    limit: int = 20,
) -> dict[str, Any]:
    """Find payments that are exact round amounts, such as 5,000.00 or 10,000.00.

    Real invoices rarely land on exact multiples of 100, 500 or 1,000, so round
    payments can point to estimates, manual entries, or amounts set to sit under
    an approval limit. Only amounts of 500 or more are checked. The reason says
    which round unit the amount is a multiple of.

    Arguments, all optional:
    - vendor: a vendor name such as "Atlas Freight" (case does not matter). Use
      list_vendors to see valid names. Omit it to search every vendor.
    - start_date: only payments posted on or after this YYYY-MM-DD date. Leave it out
      for no lower limit.
    - end_date: only payments posted on or before this YYYY-MM-DD date. Leave it out
      for no upper limit. For "after July 1", set start_date only.
    - limit: how many flagged payments to return, 1 to 100 (default 20).

    Returns total_flagged (the full count, even if the list is cut off by limit),
    flagged_by_vendor (count per vendor, highest first), and anomalies (id,
    vendor, amount as a string, posted date, and the reason for each flag).

    Limits: this is a weak signal on its own. Combine it with find_outliers and
    find_duplicates before treating a payment as suspicious.
    """
    return build_anomaly_report(
        fetch_transactions(), "round_number", vendor, start_date, end_date, limit
    )


@mcp.tool()
def run_benford_test(
    vendor: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
) -> dict[str, Any]:
    """Test whether the leading digits of payment amounts follow Benford's Law.

    In natural financial data about 30% of amounts start with 1 and under 5% start
    with 9. Fabricated or manipulated amounts, such as many payments set just under
    an approval limit, often break that pattern. This judges a group of payments as
    a whole. It does not flag individual transactions.

    Arguments, all optional:
    - vendor: a vendor name such as "Atlas Freight" (case does not matter). Use
      list_vendors to see valid names. Omit it to test the whole ledger.
    - start_date: only payments posted on or after this YYYY-MM-DD date. Leave it out
      for no lower limit.
    - end_date: only payments posted on or before this YYYY-MM-DD date. Leave it out
      for no upper limit. For "after July 1", set start_date only.

    Returns sample_size, conformity ("close", "acceptable", "marginal" or
    "nonconforming", from Nigrini's MAD thresholds), flagged (true when conformity
    is marginal or nonconforming and chi-square is above its 5% critical value),
    mad, chi_square, a digits table (observed vs expected percent for digits 1 to
    9), and most_over_represented_digit. When no vendor is given it also returns
    vendors_most_off_benford: up to 3 vendors with at least 100 payments, worst first,
    each with its own conformity, flagged and mad. Use it to see which vendor is behind a
    ledger-wide result, without testing every vendor one by one.

    Needs at least 100 non-zero amounts, otherwise it returns an error.
    A flag means the pattern is unusual, not that anyone did something wrong.
    """
    return build_benford_report(fetch_transactions(), vendor, start_date, end_date)


if __name__ == "__main__":
    mcp.run()

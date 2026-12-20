"""Generate a synthetic ledger with known, planted anomalies.

Writes two files to the repo's data/ folder:
- sample_ledger.csv:      id, vendor, amount, posted
- planted_anomalies.csv:  the answer key (which ids are anomalies, and why)

The output is deterministic: the same SEED always produces the same files.

Run from the backend/ folder:
    python scripts/generate_ledger.py
"""

from __future__ import annotations

import csv
import math
import random
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

SEED = 42
DATA_DIR = Path(__file__).resolve().parents[2] / "data"
START = date(2025, 1, 1)
DAYS = 365

# (vendor, typical amount, spread, number of transactions)
# Spread is the sigma of a log-normal: small = very consistent pricing.
VENDORS: list[tuple[str, float, float, int]] = [
    ("Northwind Office Supply", 180, 0.25, 140),
    ("Summit Cleaning Services", 950, 0.15, 110),
    ("Bluebird Catering", 420, 0.30, 120),
    ("Atlas Freight", 3200, 0.20, 100),
    ("Pioneer IT Support", 1500, 0.12, 100),
    ("Greenfield Utilities", 780, 0.18, 120),
    ("Harbor Legal LLP", 6200, 0.35, 90),
    ("Keystone Insurance", 2400, 0.10, 90),
    ("Redwood Printing", 260, 0.40, 130),
    ("Orion Software Licenses", 1200, 0.15, 100),
    ("Lakeside Travel", 640, 0.55, 140),
    ("Cobalt Security", 1850, 0.14, 100),
    ("Maple Maintenance", 310, 0.35, 130),
    ("Vertex Consulting", 8800, 0.30, 80),
    ("Sterling Courier", 95, 0.30, 150),
    ("Evergreen Landscaping", 540, 0.22, 110),
]

# Vendors with tight pricing: planted outliers stand out clearly here.
OUTLIER_VENDORS = [
    "Pioneer IT Support",
    "Keystone Insurance",
    "Orion Software Licenses",
    "Cobalt Security",
    "Summit Cleaning Services",
]

# One vendor whose amounts cluster just under a 5,000 approval limit.
SUSPICIOUS_VENDOR = "Fabrico Supplies"
SUSPICIOUS_COUNT = 150

N_DUPLICATES = 8
N_ROUND = 12
N_OUTLIERS = 10


@dataclass
class Row:
    uid: int
    vendor: str
    amount: Decimal
    posted: date
    kind: str = ""  # "" for normal rows, else the planted anomaly type
    note: str = ""
    dup_of: int | None = None  # uid of the original, for duplicates
    id: int = 0  # assigned after sorting


def money(x: float) -> Decimal:
    return Decimal(str(round(x, 2))).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def random_date(rng: random.Random) -> date:
    return START + timedelta(days=rng.randrange(DAYS))


def build_rows(rng: random.Random) -> list[Row]:
    rows: list[Row] = []
    uid = 0

    def add(vendor: str, amount: Decimal, posted: date, **kw: object) -> Row:
        nonlocal uid
        row = Row(
            uid=uid,
            vendor=vendor,
            amount=amount,
            posted=posted,
            **kw,  # type: ignore[arg-type]
        )
        uid += 1
        rows.append(row)
        return row

    # Normal activity: log-normal amounts around each vendor's typical value.
    for vendor, typical, sigma, n in VENDORS:
        for _ in range(n):
            amount = max(1.0, rng.lognormvariate(math.log(typical), sigma))
            add(vendor, money(amount), random_date(rng))

    normal = [r for r in rows if not r.kind]

    # 1. Exact duplicates of existing rows.
    for original in rng.sample(normal, N_DUPLICATES):
        add(
            original.vendor,
            original.amount,
            original.posted,
            kind="duplicate",
            note=f"copy of an earlier {original.vendor} payment",
            dup_of=original.uid,
        )

    # 2. Round-number payments, set near the vendor's typical amount so they are
    #    round but NOT statistical outliers (isolates the round-number rule).
    round_candidates = [v for v in VENDORS if v[1] >= 750]
    for _ in range(N_ROUND):
        vendor, typical, _, _ = rng.choice(round_candidates)
        round_amount = max(500, round(typical / 500) * 500)
        add(
            vendor,
            money(round_amount),
            random_date(rng),
            kind="round_number",
            note=f"exactly {round_amount}",
        )

    # 3. Outliers: 6x to 12x the vendor's typical amount, at vendors with tight pricing.
    typical_by_vendor = {v: t for v, t, _, _ in VENDORS}
    for _ in range(N_OUTLIERS):
        vendor = rng.choice(OUTLIER_VENDORS)
        factor = rng.uniform(6, 12)
        add(
            vendor,
            money(typical_by_vendor[vendor] * factor),
            random_date(rng),
            kind="outlier",
            note=f"{factor:.1f}x the usual {vendor} amount",
        )

    # 4. Benford violation: a consistent vendor, every amount just under 5,000.
    #    Individually unremarkable (not outliers), but the digit pattern is wrong.
    for _ in range(SUSPICIOUS_COUNT):
        add(
            SUSPICIOUS_VENDOR,
            money(rng.uniform(4800, 4990)),
            random_date(rng),
            kind="benford_vendor",
            note="amount just under a 5,000 approval limit",
        )

    return rows


def main() -> None:
    rng = random.Random(SEED)
    rows = build_rows(rng)

    # Sort by date (then uid, to keep it deterministic) and assign final ids.
    rows.sort(key=lambda r: (r.posted, r.uid))
    for i, row in enumerate(rows, start=1):
        row.id = i
    id_by_uid = {r.uid: r.id for r in rows}

    DATA_DIR.mkdir(parents=True, exist_ok=True)

    with open(DATA_DIR / "sample_ledger.csv", "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["id", "vendor", "amount", "posted"])
        for r in rows:
            writer.writerow([r.id, r.vendor, r.amount, r.posted.isoformat()])

    with open(DATA_DIR / "planted_anomalies.csv", "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["id", "kind", "vendor", "amount", "note", "duplicate_of_id"])
        for r in rows:
            if r.kind:
                original = id_by_uid[r.dup_of] if r.dup_of is not None else ""
                writer.writerow([r.id, r.kind, r.vendor, r.amount, r.note, original])

    planted = [r for r in rows if r.kind]
    print(f"Wrote {len(rows)} transactions to {DATA_DIR / 'sample_ledger.csv'}")
    print(f"Planted {len(planted)} anomalous rows:")
    for kind in ("duplicate", "round_number", "outlier", "benford_vendor"):
        print(f"  {kind}: {sum(1 for r in planted if r.kind == kind)}")


if __name__ == "__main__":
    main()

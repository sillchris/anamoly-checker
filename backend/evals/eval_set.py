"""Evaluation questions for the ledger agent, with answers derived from the planted data.

Every expected answer is read from data/planted_anomalies.csv and data/sample_ledger.csv,
not typed by hand, so regenerating the ledger with a new seed keeps the eval correct.

Grading is deliberately simple and deterministic: regular expressions on the final answer,
plus a check that the agent called a relevant tool. That makes a run repeatable and free.
Its weakness is that it can be fooled by a lucky wording, so read a few raw answers in the
results file as well as the score.
"""

from __future__ import annotations

import csv
import re
from collections import Counter
from collections.abc import Collection
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path

from app.anomalies import detect_anomalies
from app.models import Transaction

DATA_DIR = Path(__file__).resolve().parents[2] / "data"
DATE_CUTOFF = date(2025, 7, 1)

NEGATIONS = (r"\bno\b", r"\bnone\b", r"\bnot\b", r"\bzero\b", r"\b0\b", r"nothing", r"n't")
UNKNOWN_VENDOR = (
    r"unknown",
    r"not found",
    r"(doesn't|does not|do not|don't) (exist|appear)",
    r"no vendor",
    r"not (a|in|among|one)",
    r"isn't",
    r"(couldn't|could not|cannot|can't) find",
)
NUMBER_WORDS = {
    1: "one",
    2: "two",
    3: "three",
    4: "four",
    5: "five",
    6: "six",
    7: "seven",
    8: "eight",
    9: "nine",
    10: "ten",
    11: "eleven",
    12: "twelve",
}


@dataclass(frozen=True)
class Question:
    id: str
    prompt: str
    expected_tools: tuple[str, ...]  # the answer must come from at least one of these
    all_of: tuple[str, ...] = ()  # every pattern must match the answer
    any_of: tuple[str, ...] = ()  # if given, at least one must match
    none_of: tuple[str, ...] = ()  # no pattern may match


@dataclass(frozen=True)
class Grade:
    answer_ok: bool
    tool_ok: bool

    @property
    def passed(self) -> bool:
        return self.answer_ok and self.tool_ok


def _found(pattern: str, text: str) -> bool:
    return re.search(pattern, text, re.IGNORECASE) is not None


def grade(question: Question, answer: str, tools_called: Collection[str]) -> Grade:
    """Score one answer. A right answer with no tool call does not pass: it was a guess."""
    ok = all(_found(p, answer) for p in question.all_of)
    if question.any_of:
        ok = ok and any(_found(p, answer) for p in question.any_of)
    ok = ok and not any(_found(p, answer) for p in question.none_of)
    tool_ok = any(t in tools_called for t in question.expected_tools)
    return Grade(answer_ok=ok, tool_ok=tool_ok)


def _standalone(number: str) -> str:
    """Match a number only when it is not part of a longer one such as 1,500 or 25.50."""
    return rf"(?<!\d)(?<!\d[.,]){number}(?!\d)(?![.,]\d)"


def _id(txn_id: int) -> str:
    return _standalone(str(txn_id))


def _count(n: int) -> str:
    word = NUMBER_WORDS.get(n)
    digits = _standalone(str(n))
    return f"{digits}|{word}" if word else digits


def _money(amount: str) -> str:
    """Match an amount with or without thousands commas and trailing zeros."""
    value = Decimal(amount)
    text = f"{value:,.2f}"
    if text.endswith(".00"):
        text = text[:-3]
    return re.escape(text).replace(",", ",?")


def _read(path: Path) -> list[dict[str, str]]:
    with path.open(newline="") as f:
        return list(csv.DictReader(f))


def build_eval_set(data_dir: Path = DATA_DIR) -> list[Question]:
    planted = _read(data_dir / "planted_anomalies.csv")
    ledger = _read(data_dir / "sample_ledger.csv")
    posted = {int(r["id"]): date.fromisoformat(r["posted"]) for r in ledger}

    dups = sorted((r for r in planted if r["kind"] == "duplicate"), key=lambda r: int(r["id"]))
    rounds = [r for r in planted if r["kind"] == "round_number"]
    outliers = [r for r in planted if r["kind"] == "outlier"]
    benford_vendors = {r["vendor"] for r in planted if r["kind"] == "benford_vendor"}
    assert len(benford_vendors) == 1, "expected exactly one planted Benford vendor"
    (benford_vendor,) = benford_vendors

    # Duplicate lookups.
    lookup = dups[3]
    dup_counts = Counter(r["vendor"] for r in dups).most_common()
    assert dup_counts[0][1] > dup_counts[1][1], "need one vendor with the most duplicates"
    dup_vendor, dup_vendor_n = dup_counts[0]

    late = [int(r["id"]) for r in dups if posted[int(r["id"])] >= DATE_CUTOFF]
    early = [int(r["id"]) for r in dups if posted[int(r["id"])] < DATE_CUTOFF]
    assert late and early, "date cutoff must split the planted duplicates"

    # Round-number lookup: the first vendor, alphabetically, with two or more.
    round_counts = Counter(r["vendor"] for r in rounds)
    round_vendor = sorted(v for v, n in round_counts.items() if n >= 2)[0]
    round_amount = next(r["amount"] for r in rounds if r["vendor"] == round_vendor)

    # Outliers: two vendors that are not the heaviest one, so the planted maximum is the top flag.
    outlier_counts = Counter(r["vendor"] for r in outliers)
    heaviest = outlier_counts.most_common(1)[0][0]
    outlier_vendors = sorted(v for v in outlier_counts if v != heaviest)[:2]
    biggest = {
        v: max((r for r in outliers if r["vendor"] == v), key=lambda r: Decimal(r["amount"]))
        for v in outlier_vendors
    }

    # A vendor with no planted anomaly and no natural flag under any rule.
    txns = [
        Transaction(
            int(r["id"]), r["vendor"], Decimal(r["amount"]), date.fromisoformat(r["posted"])
        )
        for r in ledger
    ]
    flagged = {a.vendor for a in detect_anomalies(txns)}
    planted_vendors = {r["vendor"] for r in planted}
    clean = sorted({t.vendor for t in txns} - flagged - planted_vendors)
    assert clean, "need a vendor with no flags for the 'nothing found' question"

    questions = [
        Question(
            "vendor_count",
            "How many different vendors are in the ledger?",
            ("list_vendors",),
            all_of=(_count(len({t.vendor for t in txns})),),
        ),
        Question(
            "benford_vendor",
            f"Run the first-digit (Benford) test on {benford_vendor}. Does it pass or fail?",
            ("run_benford_test",),
            any_of=(r"nonconforming", r"non-conforming", r"\bfail", r"suspicious", r"unusual"),
        ),
        Question(
            "benford_find_vendor",
            "A first-digit analysis of the whole ledger looks suspicious. "
            "Which single vendor's payments are responsible?",
            ("run_benford_test",),
            all_of=(re.escape(benford_vendor),),
        ),
        Question(
            "duplicate_count",
            "How many duplicate payments are in the ledger?",
            ("find_duplicates",),
            all_of=(_count(len(dups)),),
        ),
        Question(
            "duplicate_lookup",
            f"Which payment is a duplicate of transaction {lookup['duplicate_of_id']}?",
            ("find_duplicates",),
            all_of=(_id(int(lookup["id"])),),
        ),
        Question(
            "duplicate_vendor",
            "Which vendor has the most duplicate payments, and how many?",
            ("find_duplicates",),
            all_of=(re.escape(dup_vendor), _count(dup_vendor_n)),
        ),
        Question(
            "duplicate_dates",
            f"List the duplicate payments posted on or after {DATE_CUTOFF.isoformat()}. "
            "Give the transaction ids.",
            ("find_duplicates",),
            all_of=tuple(_id(i) for i in late),
            none_of=tuple(_id(i) for i in early),
        ),
        Question(
            "round_count",
            "How many payments are exact round amounts?",
            ("find_round_numbers",),
            all_of=(_count(len(rounds)),),
        ),
        Question(
            "round_vendor",
            f"How many exact round-number payments does {round_vendor} have, and for what amount?",
            ("find_round_numbers",),
            all_of=(_count(round_counts[round_vendor]), _money(round_amount)),
        ),
    ]
    for vendor in outlier_vendors:
        top = biggest[vendor]
        questions.append(
            Question(
                f"outlier_{vendor.split()[0].lower()}",
                f"Which {vendor} payment is the largest outlier? Give its id and amount.",
                ("find_outliers",),
                all_of=(_id(int(top["id"])), _money(top["amount"])),
            )
        )
    questions += [
        Question(
            "nothing_found",
            f"Does {clean[0]} have any duplicate, round-number or outlier payments?",
            ("find_duplicates", "find_round_numbers", "find_outliers"),
            any_of=NEGATIONS,
        ),
        Question(
            "unknown_vendor",
            "Find outlier payments for Acme Widgets Inc.",
            ("find_outliers", "list_vendors"),
            any_of=UNKNOWN_VENDOR,
        ),
    ]
    return questions

"""Duplicate transaction detection.

Two implementations of the same rule:
-naive: compares every pair, 0(n^2)
-hash-based: groups by a normalized key, 0(n) on average

A duplicate is two transactions with the same vendor (case/whitesapce
insensitive), the same amount, and the same posting date.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from itertools import combinations

@dataclass(frozen=True)
class Transaction:
    id: int
    amount: Decimal
    posted: date


def _key(t: Transaction) -> tuple[str, Decimal, date]:
    """Normalized identity used to decide whether two
    transactions match."""
    return("".join(t.vendor.lower().split()), t.amount,
           t.posted)


def find_duplicate_naive(txns: list[Transaction]) -> set[tuple[int, int]]:
    """Return pairs of duplicate transaction ids by comparing every pair.
    
    Time complexity: O(n^2).  Fine for small data, too slow for large
     ledgers.
     """
    pairs: set[tuple[int, int]] = set()
    
    for a, b in combinations(txns, 2):
        if _key(a) == _key(b):

            pairs.add(tuple(sorted(a.id, b.id)))
    return pairs


def find_duplicates_hash(txns: list[Transaction]) -> set[tuple[int, int]]:
    """Return pairs of duplicate transaction ids by grouping on a hash key.
    
    Time complexity: O(n) to group, plus the size of the output pairs.
    """
    groups: dict[tuple[str, Decimal, date], list[int]] = defaultdict(list)
    for t in txns:
        groups[_key(t)].append(t.id)
    
    pairs: set[tuple[int, int]] = set()
    for ids in groups.values():
        if len(ids) > 1:
            pairs.update(combinations(sorted(ids), 2))
    return pairs
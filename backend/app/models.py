"""Shared data definitions used across the rules, database, and API."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal


@dataclass(frozen=True)
class Transaction:
    id: int
    vendor: str
    amount: Decimal
    posted: date

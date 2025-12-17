"""
models.py
Plans and dataclasses.
"""

from __future__ import annotations
from dataclasses import dataclass

PLAN_MONTHS = {
    "1 month": 1,
    "3 months": 3,
    "6 months": 6,
    "12 months": 12,
}


@dataclass(frozen=True)
class Member:
    id: int | None
    full_name: str
    phone: str
    national_id: str | None
    join_date: str
    plan_type: str
    plan_price: float
    start_date: str
    end_date: str
    status: str


@dataclass(frozen=True)
class Payment:
    id: int | None
    member_id: int
    amount: float
    date: str
    method: str
    notes: str | None

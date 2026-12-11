"""Data models shared by the scanner, the storage layer and the reports."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal


@dataclass(frozen=True)
class FundingSnapshot:
    """One funding-rate reading for one perpetual contract on one exchange.

    ``funding_rate`` is the rate for a single funding period (0.0001 = 0.01%),
    paid every ``interval_hours`` hours. When it is positive, longs pay shorts.
    """

    exchange: str
    base: str
    symbol: str
    funding_rate: Decimal
    interval_hours: Decimal
    fetched_at: datetime
    next_funding_time: datetime | None = None
    mark_price: Decimal | None = None
    open_interest_usd: Decimal | None = None

"""Funding-rate math: annualization, cost estimates and opportunity ranking.

All figures are simple (non-compounded) annual percentages, computed with Decimal.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from decimal import Decimal

from .models import FundingSnapshot

HOURS_PER_YEAR = Decimal(24 * 365)
DAYS_PER_YEAR = Decimal(365)
HUNDRED = Decimal(100)


def annualized_pct(funding_rate: Decimal, interval_hours: Decimal) -> Decimal:
    """Annual funding in percent, assuming the current rate stays constant.

    Example: 0.0001 every 8 hours -> 0.01% x 3 x 365 = 10.95% a year.
    """
    if interval_hours <= 0:
        raise ValueError("interval_hours must be positive")
    return funding_rate * HOURS_PER_YEAR * HUNDRED / interval_hours


@dataclass(frozen=True)
class CostModel:
    """Taker fees per fill (fractions, 0.0005 = 0.05%) and the planned holding period."""

    spot_fee: Decimal = Decimal("0.001")
    perp_fee: Decimal = Decimal("0.0005")
    holding_days: Decimal = Decimal("30")

    def __post_init__(self) -> None:
        if self.spot_fee < 0 or self.perp_fee < 0:
            raise ValueError("fees cannot be negative")
        if self.holding_days <= 0:
            raise ValueError("holding_days must be positive")

    def _annualize(self, total_fraction: Decimal) -> Decimal:
        return total_fraction * DAYS_PER_YEAR * HUNDRED / self.holding_days

    def carry_cost_pct(self) -> Decimal:
        """Buy spot and short the perp, then close both: 2 spot fills and 2 perp fills."""
        return self._annualize(2 * self.spot_fee + 2 * self.perp_fee)

    def spread_cost_pct(self) -> Decimal:
        """Short one perp and buy another, then close both: 4 perp fills."""
        return self._annualize(4 * self.perp_fee)


@dataclass(frozen=True)
class Opportunity:
    """A delta-neutral position that collects funding, before and after estimated costs."""

    kind: str  # "carry" (spot vs perp) or "spread" (perp vs perp on two exchanges)
    base: str
    short_exchange: str  # where the perp is shorted to receive funding
    long_leg: str  # "spot" for carry, or the exchange where the hedge perp is bought
    gross_apr_pct: Decimal
    cost_apr_pct: Decimal

    @property
    def net_apr_pct(self) -> Decimal:
        return self.gross_apr_pct - self.cost_apr_pct


def carry_opportunities(
    snapshots: Iterable[FundingSnapshot], costs: CostModel
) -> list[Opportunity]:
    """Cash-and-carry: long spot, short the perp, collect funding while it stays positive."""
    cost = costs.carry_cost_pct()
    result = []
    for snap in snapshots:
        apr = annualized_pct(snap.funding_rate, snap.interval_hours)
        if apr > 0:
            result.append(Opportunity("carry", snap.base, snap.exchange, "spot", apr, cost))
    return result


def spread_opportunities(
    snapshots: Iterable[FundingSnapshot], costs: CostModel
) -> list[Opportunity]:
    """Cross-exchange spread: short the perp that pays the most, buy the one that pays the least."""
    by_base: dict[str, list[tuple[Decimal, str]]] = defaultdict(list)
    for snap in snapshots:
        apr = annualized_pct(snap.funding_rate, snap.interval_hours)
        by_base[snap.base].append((apr, snap.exchange))
    cost = costs.spread_cost_pct()
    result = []
    for base, readings in sorted(by_base.items()):
        if len(readings) < 2:
            continue
        readings.sort()
        (low_apr, low_exchange), (high_apr, high_exchange) = readings[0], readings[-1]
        gross = high_apr - low_apr
        if gross > 0:
            result.append(Opportunity("spread", base, high_exchange, low_exchange, gross, cost))
    return result


def rank(opportunities: Sequence[Opportunity]) -> list[Opportunity]:
    """Best net APR first."""
    return sorted(opportunities, key=lambda opp: opp.net_apr_pct, reverse=True)


def all_opportunities(snapshots: Sequence[FundingSnapshot], costs: CostModel) -> list[Opportunity]:
    """Carry and spread opportunities together, ranked by net APR."""
    return rank(carry_opportunities(snapshots, costs) + spread_opportunities(snapshots, costs))

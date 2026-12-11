from datetime import UTC, datetime
from decimal import Decimal

import pytest

from funding_scanner.analysis import (
    CostModel,
    Opportunity,
    all_opportunities,
    annualized_pct,
    carry_opportunities,
    rank,
    spread_opportunities,
)
from funding_scanner.models import FundingSnapshot
from funding_scanner.scanner import scan

D = Decimal
NOW = datetime(2026, 12, 10, 21, 0, tzinfo=UTC)
EXCHANGES = ["binanceusdm", "bybit", "okx", "hyperliquid"]


def snap(exchange: str, base: str, rate: str, hours: int = 8) -> FundingSnapshot:
    return FundingSnapshot(
        exchange=exchange,
        base=base,
        symbol=f"{base}/USDT:USDT",
        funding_rate=D(rate),
        interval_hours=D(hours),
        fetched_at=NOW,
    )


def sample_snapshots(factory) -> list[FundingSnapshot]:
    return scan(EXCHANGES, ["BTC", "ETH", "SOL"], factory, fetched_at=NOW).snapshots


@pytest.mark.parametrize(
    ("rate", "hours", "expected"),
    [
        ("0.0001", 8, "10.95"),
        ("0.0000125", 1, "10.95"),
        ("0.0001", 4, "21.9"),
        ("-0.00002", 8, "-2.19"),
    ],
)
def test_annualized_pct(rate, hours, expected):
    assert annualized_pct(D(rate), D(hours)) == D(expected)


def test_annualized_pct_rejects_bad_interval():
    with pytest.raises(ValueError):
        annualized_pct(D("0.0001"), D(0))


def test_default_costs():
    costs = CostModel()
    # (2 x 0.1% + 2 x 0.05%) every 30 days, annualized: 0.3% x 365 / 30
    assert costs.carry_cost_pct() == D("3.65")
    # 4 x 0.05% every 30 days, annualized
    assert costs.spread_cost_pct().quantize(D("0.0001")) == D("2.4333")


def test_cost_model_validates_inputs():
    with pytest.raises(ValueError):
        CostModel(holding_days=D(0))
    with pytest.raises(ValueError):
        CostModel(perp_fee=D("-0.001"))


def test_carry_skips_negative_funding(fake_factory):
    carries = carry_opportunities(sample_snapshots(fake_factory), CostModel())
    assert carries
    assert all(opp.gross_apr_pct > 0 for opp in carries)
    assert ("SOL", "binanceusdm") not in {(opp.base, opp.short_exchange) for opp in carries}


def test_spread_shorts_highest_and_buys_lowest(fake_factory):
    spreads = {
        opp.base: opp for opp in spread_opportunities(sample_snapshots(fake_factory), CostModel())
    }
    eth = spreads["ETH"]
    assert (eth.short_exchange, eth.long_leg) == ("bybit", "okx")
    assert eth.gross_apr_pct == D("13.14") - D("4.38")


def test_spread_needs_two_exchanges():
    assert spread_opportunities([snap("okx", "BTC", "0.0001")], CostModel()) == []


def test_equal_rates_give_no_spread():
    pair = [snap("okx", "BTC", "0.0001"), snap("bybit", "BTC", "0.0001")]
    assert spread_opportunities(pair, CostModel()) == []


def test_spread_compares_annualized_rates_across_intervals():
    # 0.0000125 every hour pays the same as 0.0001 every 8 hours: no spread.
    pair = [snap("binanceusdm", "BTC", "0.0001", 8), snap("hyperliquid", "BTC", "0.0000125", 1)]
    assert spread_opportunities(pair, CostModel()) == []


def test_rank_orders_by_net_apr():
    low = Opportunity("carry", "BTC", "okx", "spot", D(5), D(1))
    high = Opportunity("carry", "ETH", "okx", "spot", D(9), D(1))
    assert rank([low, high]) == [high, low]


def test_best_opportunity_in_sample_data(fake_factory):
    best = all_opportunities(sample_snapshots(fake_factory), CostModel())[0]
    assert (best.kind, best.base, best.short_exchange) == ("carry", "ETH", "bybit")
    assert best.net_apr_pct == D("9.49")  # 13.14% gross - 3.65% costs

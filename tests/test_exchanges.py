from datetime import UTC, datetime
from decimal import Decimal

import pytest

from funding_scanner.exchanges import (
    funding_interval_hours,
    open_interest_usd,
    parse_interval_hours,
    perp_symbol,
    snapshot_from_ccxt,
    to_decimal,
)

NOW = datetime(2026, 12, 10, 21, 0, tzinfo=UTC)


def test_perp_symbol_uses_settlement_currency():
    assert perp_symbol("binanceusdm", "BTC") == "BTC/USDT:USDT"
    assert perp_symbol("hyperliquid", "ETH") == "ETH/USDC:USDC"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("8h", Decimal(8)),
        ("1h", Decimal(1)),
        ("480m", Decimal(8)),
        ("4", Decimal(4)),
        (None, None),
        ("", None),
        ("abc", None),
        ("0h", None),
    ],
)
def test_parse_interval_hours(raw, expected):
    assert parse_interval_hours(raw) == expected


def test_to_decimal_avoids_float_noise():
    assert to_decimal(0.1) == Decimal("0.1")
    assert to_decimal("nan") is None
    assert to_decimal(None) is None


def test_snapshot_uses_reported_interval(sample_responses):
    data = sample_responses["binanceusdm"]
    symbol = "BTC/USDT:USDT"
    snap = snapshot_from_ccxt(
        "binanceusdm", "BTC", symbol, data["funding"][symbol], data["open_interest"][symbol], NOW
    )
    assert snap.funding_rate == Decimal("0.0001")
    assert snap.interval_hours == Decimal(8)
    assert snap.mark_price == Decimal(64000)
    assert snap.open_interest_usd == Decimal(80000) * Decimal(64000)
    assert snap.next_funding_time == datetime(2026, 12, 11, 0, 0, tzinfo=UTC)
    assert snap.fetched_at == NOW


def test_interval_derived_from_funding_times(sample_responses):
    funding = sample_responses["okx"]["funding"]["BTC/USDT:USDT"]
    assert "interval" not in funding
    assert funding_interval_hours("okx", funding) == Decimal(8)


def test_interval_falls_back_to_exchange_default():
    assert funding_interval_hours("hyperliquid", {"fundingRate": 0.00001}) == Decimal(1)
    assert funding_interval_hours("someexchange", {"fundingRate": 0.00001}) == Decimal(8)


def test_open_interest_prefers_reported_value():
    reported = {"openInterestValue": "5000000", "openInterestAmount": "1"}
    assert open_interest_usd(reported, Decimal(10)) == Decimal(5000000)
    assert open_interest_usd({"openInterestAmount": "2"}, Decimal(100)) == Decimal(200)
    assert open_interest_usd({"openInterestAmount": "2"}, None) is None
    assert open_interest_usd(None, Decimal(1)) is None


def test_missing_funding_rate_is_an_error():
    with pytest.raises(ValueError, match="no fundingRate"):
        snapshot_from_ccxt("okx", "BTC", "BTC/USDT:USDT", {"markPrice": 1}, None, NOW)

from decimal import Decimal

from funding_scanner.scanner import scan


class IntervalExchange:
    """Reports funding without an interval, like Binance, but can look the interval up."""

    id = "binanceusdm"
    has = {"fetchFundingInterval": True}

    def fetch_funding_rate(self, symbol):
        return {"symbol": symbol, "fundingRate": 0.0001}

    def fetch_funding_interval(self, symbol):
        return {"symbol": symbol, "interval": "4h"}


class BrokenIntervalExchange(IntervalExchange):
    def fetch_funding_interval(self, symbol):
        raise RuntimeError("not available")


def test_scan_looks_up_a_missing_interval():
    result = scan(["binanceusdm"], ["DOGE"], lambda _: IntervalExchange())
    assert result.errors == []
    assert result.snapshots[0].interval_hours == Decimal(4)


def test_scan_falls_back_when_the_interval_lookup_fails():
    result = scan(["binanceusdm"], ["BTC"], lambda _: BrokenIntervalExchange())
    assert result.snapshots[0].interval_hours == Decimal(8)
    assert "funding interval unavailable" in result.errors[0]


def test_scan_keeps_going_after_a_failure(fake_factory):
    result = scan(["okx"], ["BTC", "NOTLISTED"], fake_factory)
    assert [snap.base for snap in result.snapshots] == ["BTC"]
    assert "NOTLISTED/USDT:USDT" in result.errors[0]

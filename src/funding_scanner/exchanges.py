"""Exchange access through ccxt, using public endpoints only (no API keys)."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import Any, Protocol

from .models import FundingSnapshot

DEFAULT_EXCHANGES = ("binanceusdm", "bybit", "okx", "hyperliquid")

# Settlement currency of the linear perpetuals read on each exchange.
SETTLE_CURRENCY = {
    "binanceusdm": "USDT",
    "bybit": "USDT",
    "okx": "USDT",
    "hyperliquid": "USDC",
}

# Only used when an exchange does not report its funding interval.
DEFAULT_INTERVAL_HOURS = {
    "binanceusdm": Decimal(8),
    "bybit": Decimal(8),
    "okx": Decimal(8),
    "hyperliquid": Decimal(1),
}

MS_PER_HOUR = Decimal(3_600_000)


class ExchangeClient(Protocol):
    """The small part of the ccxt API that funding-scanner relies on."""

    id: str
    has: dict[str, Any]

    def fetch_funding_rate(self, symbol: str) -> dict[str, Any]: ...

    def fetch_funding_interval(self, symbol: str) -> dict[str, Any]: ...

    def fetch_open_interest(self, symbol: str) -> dict[str, Any]: ...


def make_ccxt_client(exchange_id: str) -> ExchangeClient:
    """Create an unauthenticated ccxt client. ccxt is imported here so tests never need it."""
    try:
        import ccxt
    except ImportError as exc:  # pragma: no cover - depends on the environment
        raise RuntimeError("ccxt is not installed; run: pip install ccxt") from exc
    exchange_class = getattr(ccxt, exchange_id, None)
    if exchange_class is None:
        raise ValueError(f"unknown ccxt exchange id: {exchange_id}")
    return exchange_class({"enableRateLimit": True})


def perp_symbol(exchange_id: str, base: str) -> str:
    """ccxt symbol of the linear perpetual for ``base``, for example BTC/USDT:USDT."""
    quote = SETTLE_CURRENCY.get(exchange_id, "USDT")
    return f"{base}/{quote}:{quote}"


def to_decimal(value: Any) -> Decimal | None:
    """Convert numbers or numeric strings to Decimal, going through str() to avoid float noise."""
    if value is None or value == "":
        return None
    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    return result if result.is_finite() else None


def parse_interval_hours(value: Any) -> Decimal | None:
    """Parse ccxt interval strings such as '8h', '1h' or '480m'."""
    if not value:
        return None
    text = str(value).strip().lower()
    if text.endswith("h"):
        hours = to_decimal(text[:-1])
    elif text.endswith("m"):
        minutes = to_decimal(text[:-1])
        hours = minutes / 60 if minutes is not None else None
    else:
        hours = to_decimal(text)
    return hours if hours is not None and hours > 0 else None


def ms_to_datetime(value: Any) -> datetime | None:
    """Milliseconds since the epoch to an aware UTC datetime."""
    millis = to_decimal(value)
    if millis is None:
        return None
    return datetime.fromtimestamp(float(millis / 1000), tz=UTC)


def open_interest_usd(
    open_interest: dict[str, Any] | None, mark_price: Decimal | None
) -> Decimal | None:
    """Open interest in USD: the exchange's own value if present, else amount x mark price."""
    if not open_interest:
        return None
    value = to_decimal(open_interest.get("openInterestValue"))
    if value is not None:
        return value
    amount = to_decimal(open_interest.get("openInterestAmount"))
    if amount is not None and mark_price is not None:
        return amount * mark_price
    return None


def funding_interval_hours(exchange_id: str, funding: dict[str, Any]) -> Decimal:
    """Reported interval, else the gap between the next two funding times, else the default."""
    reported = parse_interval_hours(funding.get("interval"))
    if reported is not None:
        return reported
    current = to_decimal(funding.get("fundingTimestamp"))
    following = to_decimal(funding.get("nextFundingTimestamp"))
    if current is not None and following is not None and following > current:
        return (following - current) / MS_PER_HOUR
    return DEFAULT_INTERVAL_HOURS.get(exchange_id, Decimal(8))


def snapshot_from_ccxt(
    exchange_id: str,
    base: str,
    symbol: str,
    funding: dict[str, Any],
    open_interest: dict[str, Any] | None,
    fetched_at: datetime,
) -> FundingSnapshot:
    """Build a FundingSnapshot from ccxt's unified funding-rate and open-interest structures."""
    rate = to_decimal(funding.get("fundingRate"))
    if rate is None:
        raise ValueError(f"{exchange_id} {symbol}: response has no fundingRate")
    mark_price = to_decimal(funding.get("markPrice"))
    return FundingSnapshot(
        exchange=exchange_id,
        base=base,
        symbol=symbol,
        funding_rate=rate,
        interval_hours=funding_interval_hours(exchange_id, funding),
        fetched_at=fetched_at,
        next_funding_time=ms_to_datetime(funding.get("fundingTimestamp")),
        mark_price=mark_price,
        open_interest_usd=open_interest_usd(open_interest, mark_price),
    )

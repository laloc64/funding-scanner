"""Read funding data from several exchanges in one pass."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime

from .exchanges import ExchangeClient, perp_symbol, snapshot_from_ccxt
from .models import FundingSnapshot

ClientFactory = Callable[[str], ExchangeClient]


@dataclass
class ScanResult:
    snapshots: list[FundingSnapshot] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


def scan(
    exchange_ids: Sequence[str],
    bases: Sequence[str],
    client_factory: ClientFactory,
    fetched_at: datetime | None = None,
) -> ScanResult:
    """Read every (exchange, asset) pair. One failure never stops the rest of the scan."""
    fetched_at = fetched_at or datetime.now(UTC)
    result = ScanResult()
    for exchange_id in exchange_ids:
        try:
            client = client_factory(exchange_id)
        except Exception as exc:
            result.errors.append(f"{exchange_id}: could not create client ({exc})")
            continue
        for base in bases:
            symbol = perp_symbol(exchange_id, base)
            try:
                funding = client.fetch_funding_rate(symbol)
            except Exception as exc:
                result.errors.append(f"{exchange_id} {symbol}: {exc}")
                continue
            if not funding.get("interval") and client.has.get("fetchFundingInterval"):
                # Some venues (Binance) pay funding every 4h or 1h on certain contracts.
                try:
                    interval = client.fetch_funding_interval(symbol).get("interval")
                    funding = {**funding, "interval": interval}
                except Exception as exc:
                    result.errors.append(
                        f"{exchange_id} {symbol}: funding interval unavailable ({exc})"
                    )
            open_interest = None
            if client.has.get("fetchOpenInterest"):
                try:
                    open_interest = client.fetch_open_interest(symbol)
                except Exception as exc:
                    result.errors.append(
                        f"{exchange_id} {symbol}: open interest unavailable ({exc})"
                    )
            try:
                result.snapshots.append(
                    snapshot_from_ccxt(
                        exchange_id, base, symbol, funding, open_interest, fetched_at
                    )
                )
            except ValueError as exc:
                result.errors.append(str(exc))
    return result

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from funding_scanner.models import FundingSnapshot
from funding_scanner.storage import GENESIS_HASH, SnapshotStore

T0 = datetime(2026, 12, 10, 21, 0, tzinfo=UTC)


def snap(exchange: str, base: str, rate: str, when: datetime = T0, **extra) -> FundingSnapshot:
    return FundingSnapshot(
        exchange=exchange,
        base=base,
        symbol=f"{base}/USDT:USDT",
        funding_rate=Decimal(rate),
        interval_hours=Decimal(8),
        fetched_at=when,
        **extra,
    )


def test_round_trip_keeps_exact_values(tmp_path):
    original = snap(
        "okx",
        "BTC",
        "0.000123",
        next_funding_time=T0 + timedelta(hours=3),
        mark_price=Decimal("64000.5"),
        open_interest_usd=Decimal("1234567.89"),
    )
    with SnapshotStore(tmp_path / "funding.db") as store:
        store.append([original])
        assert store.latest() == [original]


def test_latest_returns_newest_reading_per_pair(tmp_path):
    with SnapshotStore(tmp_path / "funding.db") as store:
        store.append([snap("okx", "BTC", "0.0001"), snap("bybit", "BTC", "0.0002")])
        store.append([snap("okx", "BTC", "0.0003", when=T0 + timedelta(hours=1))])
        latest = {(s.exchange, s.base): s.funding_rate for s in store.latest()}
    assert latest == {("okx", "BTC"): Decimal("0.0003"), ("bybit", "BTC"): Decimal("0.0002")}


def test_chain_is_intact_after_appends(tmp_path):
    with SnapshotStore(tmp_path / "funding.db") as store:
        assert store.head_hash() == GENESIS_HASH
        store.append([snap("okx", "BTC", "0.0001"), snap("okx", "ETH", "0.0002")])
        store.append([snap("okx", "SOL", "0.0003")])
        assert store.verify() is None
        assert store.count() == 3
        assert store.head_hash() != GENESIS_HASH


def test_edited_row_breaks_the_chain(tmp_path):
    with SnapshotStore(tmp_path / "funding.db") as store:
        store.append(
            [
                snap("okx", "BTC", "0.0001"),
                snap("okx", "ETH", "0.0002"),
                snap("okx", "SOL", "0.0003"),
            ]
        )
        with store.conn:
            store.conn.execute("UPDATE snapshots SET funding_rate = '0.01' WHERE id = 2")
        assert store.verify() == 2


def test_deleted_row_breaks_the_chain(tmp_path):
    with SnapshotStore(tmp_path / "funding.db") as store:
        store.append(
            [
                snap("okx", "BTC", "0.0001"),
                snap("okx", "ETH", "0.0002"),
                snap("okx", "SOL", "0.0003"),
            ]
        )
        with store.conn:
            store.conn.execute("DELETE FROM snapshots WHERE id = 2")
        assert store.verify() == 3

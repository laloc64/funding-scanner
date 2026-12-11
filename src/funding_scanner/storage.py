"""Append-only SQLite storage with a tamper-evident hash chain.

Every row stores the SHA-256 of its own values plus the previous row's hash, so
changing or deleting a stored row breaks the chain from that point on.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from collections.abc import Iterable
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from .models import FundingSnapshot

GENESIS_HASH = "0" * 64

FIELDS = (
    "fetched_at",
    "exchange",
    "base",
    "symbol",
    "funding_rate",
    "interval_hours",
    "next_funding_time",
    "mark_price",
    "open_interest_usd",
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    fetched_at TEXT NOT NULL,
    exchange TEXT NOT NULL,
    base TEXT NOT NULL,
    symbol TEXT NOT NULL,
    funding_rate TEXT NOT NULL,
    interval_hours TEXT NOT NULL,
    next_funding_time TEXT,
    mark_price TEXT,
    open_interest_usd TEXT,
    prev_hash TEXT NOT NULL,
    row_hash TEXT NOT NULL UNIQUE
);
CREATE INDEX IF NOT EXISTS idx_snapshots_pair ON snapshots (exchange, base, id);
"""

_COLUMNS = ", ".join(FIELDS)
_PLACEHOLDERS = ", ".join("?" for _ in range(len(FIELDS) + 2))
_INSERT = f"INSERT INTO snapshots ({_COLUMNS}, prev_hash, row_hash) VALUES ({_PLACEHOLDERS})"


def _to_text(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, Decimal):
        return format(value, "f")
    return str(value)


def _row_values(snapshot: FundingSnapshot) -> dict[str, str | None]:
    return {name: _to_text(getattr(snapshot, name)) for name in FIELDS}


def compute_hash(prev_hash: str, values: dict[str, str | None]) -> str:
    """SHA-256 of the previous hash followed by the row's values as canonical JSON."""
    payload = json.dumps(values, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256((prev_hash + payload).encode("utf-8")).hexdigest()


def _from_row(row: sqlite3.Row) -> FundingSnapshot:
    def number(name: str) -> Decimal | None:
        return Decimal(row[name]) if row[name] is not None else None

    def moment(name: str) -> datetime | None:
        return datetime.fromisoformat(row[name]) if row[name] is not None else None

    return FundingSnapshot(
        exchange=row["exchange"],
        base=row["base"],
        symbol=row["symbol"],
        funding_rate=Decimal(row["funding_rate"]),
        interval_hours=Decimal(row["interval_hours"]),
        fetched_at=datetime.fromisoformat(row["fetched_at"]),
        next_funding_time=moment("next_funding_time"),
        mark_price=number("mark_price"),
        open_interest_usd=number("open_interest_usd"),
    )


class SnapshotStore:
    """SQLite file holding every snapshot ever scanned. Rows are never updated or deleted."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.conn = sqlite3.connect(self.path)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)

    def __enter__(self) -> SnapshotStore:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    def close(self) -> None:
        self.conn.close()

    def count(self) -> int:
        return self.conn.execute("SELECT COUNT(*) FROM snapshots").fetchone()[0]

    def head_hash(self) -> str:
        """Hash of the newest row (the genesis hash if the store is empty)."""
        row = self.conn.execute(
            "SELECT row_hash FROM snapshots ORDER BY id DESC LIMIT 1"
        ).fetchone()
        return row["row_hash"] if row else GENESIS_HASH

    def append(self, snapshots: Iterable[FundingSnapshot]) -> int:
        """Store snapshots in one transaction, extending the hash chain. Returns rows written."""
        prev_hash = self.head_hash()
        written = 0
        with self.conn:
            for snapshot in snapshots:
                values = _row_values(snapshot)
                row_hash = compute_hash(prev_hash, values)
                self.conn.execute(
                    _INSERT, [*(values[name] for name in FIELDS), prev_hash, row_hash]
                )
                prev_hash = row_hash
                written += 1
        return written

    def latest(self) -> list[FundingSnapshot]:
        """The most recent snapshot of each (exchange, asset) pair."""
        rows = self.conn.execute(
            f"SELECT {_COLUMNS} FROM snapshots WHERE id IN "
            "(SELECT MAX(id) FROM snapshots GROUP BY exchange, base) "
            "ORDER BY base, exchange"
        ).fetchall()
        return [_from_row(row) for row in rows]

    def verify(self) -> int | None:
        """Id of the first row that fails the hash check, or None if the chain is intact."""
        prev_hash = GENESIS_HASH
        cursor = self.conn.execute(
            f"SELECT id, {_COLUMNS}, prev_hash, row_hash FROM snapshots ORDER BY id"
        )
        for row in cursor:
            values = {name: row[name] for name in FIELDS}
            if row["prev_hash"] != prev_hash or compute_hash(prev_hash, values) != row["row_hash"]:
                return row["id"]
            prev_hash = row["row_hash"]
        return None

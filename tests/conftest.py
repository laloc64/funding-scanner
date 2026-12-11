"""Shared fixtures. Nothing here touches the network."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

FIXTURES = Path(__file__).parent / "fixtures"


class FakeExchange:
    """Stands in for a ccxt client and answers from the sample responses."""

    def __init__(
        self,
        exchange_id: str,
        funding: dict[str, Any],
        open_interest: dict[str, Any],
    ) -> None:
        self.id = exchange_id
        self.has = {"fetchOpenInterest": bool(open_interest)}
        self._funding = funding
        self._open_interest = open_interest

    def fetch_funding_rate(self, symbol: str) -> dict[str, Any]:
        return self._funding[symbol]

    def fetch_open_interest(self, symbol: str) -> dict[str, Any]:
        return self._open_interest[symbol]


@pytest.fixture
def sample_responses() -> dict[str, Any]:
    return json.loads((FIXTURES / "ccxt_responses.json").read_text(encoding="utf-8"))


@pytest.fixture
def fake_factory(sample_responses):
    """Client factory with the same signature as make_ccxt_client."""

    def factory(exchange_id: str) -> FakeExchange:
        data = sample_responses[exchange_id]
        return FakeExchange(exchange_id, data["funding"], data.get("open_interest", {}))

    return factory

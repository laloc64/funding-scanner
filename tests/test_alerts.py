import io
import json
from decimal import Decimal

import pytest

from funding_scanner import alerts
from funding_scanner.analysis import Opportunity

D = Decimal
OPPORTUNITIES = [
    Opportunity("carry", "ETH", "bybit", "spot", D("13.14"), D("3.65")),
    Opportunity("spread", "BTC", "hyperliquid", "okx", D("4.38"), D("2.4333")),
]


def test_above_threshold_filters_by_net_apr():
    assert alerts.above_threshold(OPPORTUNITIES, D(5)) == [OPPORTUNITIES[0]]


def test_format_alert_lists_each_opportunity():
    text = alerts.format_alert(OPPORTUNITIES[:1], D(5))
    assert "1 opportunity above 5% net APR" in text
    assert "ETH carry on bybit" in text
    assert "net 9.49%" in text


def test_credentials_need_token_and_chat_id():
    assert alerts.telegram_credentials({}) is None
    assert alerts.telegram_credentials({"TELEGRAM_BOT_TOKEN": "t"}) is None
    env = {"TELEGRAM_BOT_TOKEN": "t", "TELEGRAM_CHAT_ID": "42"}
    assert alerts.telegram_credentials(env) == ("t", "42")


def test_send_telegram_posts_the_message(monkeypatch):
    seen = {}

    def fake_urlopen(request, timeout):
        seen["url"] = request.full_url
        seen["data"] = request.data.decode()
        return io.BytesIO(json.dumps({"ok": True}).encode())

    monkeypatch.setattr(alerts.urllib.request, "urlopen", fake_urlopen)
    alerts.send_telegram("123:ABC", "42", "hello")
    assert seen["url"] == "https://api.telegram.org/bot123:ABC/sendMessage"
    assert "chat_id=42" in seen["data"]
    assert "text=hello" in seen["data"]


def test_send_telegram_raises_when_rejected(monkeypatch):
    monkeypatch.setattr(
        alerts.urllib.request, "urlopen", lambda request, timeout: io.BytesIO(b'{"ok": false}')
    )
    with pytest.raises(RuntimeError):
        alerts.send_telegram("t", "42", "hi")

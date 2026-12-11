"""Telegram alerts for opportunities above a net-APR threshold."""

from __future__ import annotations

import json
import urllib.parse
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from decimal import Decimal

from .analysis import Opportunity
from .report import DISCLAIMER, describe

TELEGRAM_URL = "https://api.telegram.org/bot{token}/sendMessage"

Sender = Callable[[str, str, str], None]


def above_threshold(
    opportunities: Sequence[Opportunity], threshold_pct: Decimal
) -> list[Opportunity]:
    return [opp for opp in opportunities if opp.net_apr_pct >= threshold_pct]


def format_alert(opportunities: Sequence[Opportunity], threshold_pct: Decimal) -> str:
    count = len(opportunities)
    noun = "opportunity" if count == 1 else "opportunities"
    lines = [f"funding-scanner: {count} {noun} above {threshold_pct}% net APR"]
    for opp in opportunities:
        lines.append(
            f"- {describe(opp)}: net {opp.net_apr_pct:.2f}% (gross {opp.gross_apr_pct:.2f}%)"
        )
    lines.append(DISCLAIMER)
    return "\n".join(lines)


def telegram_credentials(env: Mapping[str, str]) -> tuple[str, str] | None:
    """Bot token and chat id from the environment, or None if either is missing."""
    token = env.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = env.get("TELEGRAM_CHAT_ID", "").strip()
    return (token, chat_id) if token and chat_id else None


def send_telegram(token: str, chat_id: str, text: str, timeout: float = 10.0) -> None:
    """Send one message with the Telegram Bot API. The token is never printed or logged."""
    data = urllib.parse.urlencode({"chat_id": chat_id, "text": text}).encode("utf-8")
    request = urllib.request.Request(TELEGRAM_URL.format(token=token), data=data, method="POST")
    with urllib.request.urlopen(request, timeout=timeout) as response:
        body = json.loads(response.read().decode("utf-8"))
    if not body.get("ok"):
        raise RuntimeError("Telegram did not accept the message")

import sqlite3
from contextlib import closing

import pytest

from funding_scanner.cli import main

EXCHANGES = "binanceusdm,bybit,okx,hyperliquid"
CREDENTIALS = {"TELEGRAM_BOT_TOKEN": "t", "TELEGRAM_CHAT_ID": "1"}


@pytest.fixture
def db(tmp_path, fake_factory):
    path = tmp_path / "funding.db"
    assert (
        main(["--db", str(path), "scan", "--exchanges", EXCHANGES], client_factory=fake_factory)
        == 0
    )
    return path


def test_scan_stores_snapshots_and_reports_warnings(tmp_path, fake_factory, capsys):
    path = tmp_path / "funding.db"
    code = main(
        ["--db", str(path), "scan", "--exchanges", EXCHANGES + ",nosuchexchange"],
        client_factory=fake_factory,
    )
    out, err = capsys.readouterr()
    assert code == 0
    assert "Stored 12 snapshots" in out
    assert "nosuchexchange: could not create client" in err
    assert "okx ETH/USDT:USDT: open interest unavailable" in err


def test_report_shows_ranked_opportunities(db, tmp_path, capsys):
    markdown = tmp_path / "report.md"
    assert main(["--db", str(db), "report", "--top", "3", "--markdown", str(markdown)]) == 0
    out = capsys.readouterr().out
    assert "ETH carry on bybit (short perp, long spot)" in out
    assert "9.49%" in out
    text = markdown.read_text(encoding="utf-8")
    assert text.startswith("# Funding report")
    assert "| 1 | ETH carry on bybit (short perp, long spot) |" in text


def test_report_without_data(tmp_path, capsys):
    assert main(["--db", str(tmp_path / "missing.db"), "report"]) == 1
    assert "Run: funding-scanner scan" in capsys.readouterr().err


def test_invalid_holding_days(db, capsys):
    assert main(["--db", str(db), "report", "--holding-days", "0"]) == 2
    assert "holding_days must be positive" in capsys.readouterr().err


def test_alert_dry_run_prints_without_sending(db, capsys):
    calls = []
    code = main(
        ["--db", str(db), "alert", "--threshold", "9", "--dry-run"],
        sender=lambda *args: calls.append(args),
        env=CREDENTIALS,
    )
    assert code == 0
    assert calls == []
    assert "ETH carry on bybit" in capsys.readouterr().out


def test_alert_sends_with_credentials(db):
    calls = []
    code = main(
        ["--db", str(db), "alert", "--threshold", "9"],
        sender=lambda token, chat_id, text: calls.append((token, chat_id, text)),
        env=CREDENTIALS,
    )
    assert code == 0
    assert calls[0][:2] == ("t", "1")
    assert "ETH carry on bybit" in calls[0][2]


def test_alert_failure_does_not_print_the_token(db, capsys):
    def failing_sender(token, chat_id, text):
        raise RuntimeError(f"rejected token {token}")

    env = {"TELEGRAM_BOT_TOKEN": "secret-token", "TELEGRAM_CHAT_ID": "1"}
    code = main(["--db", str(db), "alert", "--threshold", "9"], sender=failing_sender, env=env)
    captured = capsys.readouterr()
    assert code == 1
    assert "secret-token" not in captured.out + captured.err


def test_alert_without_hits(db, capsys):
    assert main(["--db", str(db), "alert", "--threshold", "50"], env=CREDENTIALS) == 0
    assert "No opportunities above 50% net APR." in capsys.readouterr().out


def test_alert_without_credentials_prints_instead(db, capsys):
    assert main(["--db", str(db), "alert", "--threshold", "9"], env={}) == 0
    captured = capsys.readouterr()
    assert "not set" in captured.err
    assert "ETH carry on bybit" in captured.out


def test_verify_detects_tampering(db, capsys):
    assert main(["--db", str(db), "verify"]) == 0
    assert "hash chain intact" in capsys.readouterr().out
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute("UPDATE snapshots SET funding_rate = '0.5' WHERE id = 1")
    assert main(["--db", str(db), "verify"]) == 1
    assert "row 1" in capsys.readouterr().err

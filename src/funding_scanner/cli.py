"""Command-line interface: scan, report, alert and verify."""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Mapping, Sequence
from decimal import Decimal, InvalidOperation
from pathlib import Path

from . import __version__
from .alerts import Sender, above_threshold, format_alert, send_telegram, telegram_credentials
from .analysis import CostModel, all_opportunities
from .exchanges import DEFAULT_EXCHANGES, make_ccxt_client
from .models import FundingSnapshot
from .report import build_report
from .scanner import ClientFactory, scan
from .storage import SnapshotStore

DEFAULT_DB = "funding.db"
DEFAULT_SYMBOLS = ("BTC", "ETH", "SOL")
NO_DATA = "No data in {db} yet. Run: funding-scanner scan"


def _decimal(text: str) -> Decimal:
    try:
        return Decimal(text)
    except InvalidOperation:
        raise argparse.ArgumentTypeError(f"not a number: {text!r}") from None


def _upper_list(text: str) -> list[str]:
    return [item.strip().upper() for item in text.split(",") if item.strip()]


def _lower_list(text: str) -> list[str]:
    return [item.strip().lower() for item in text.split(",") if item.strip()]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="funding-scanner",
        description="Read-only scanner of funding rates on crypto perpetual futures.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument(
        "--db",
        default=os.environ.get("FUNDING_SCANNER_DB", DEFAULT_DB),
        help="SQLite file (default: %(default)s, or $FUNDING_SCANNER_DB)",
    )
    commands = parser.add_subparsers(dest="command", required=True)

    scan_cmd = commands.add_parser("scan", help="read funding rates and store them")
    scan_cmd.add_argument(
        "--symbols",
        type=_upper_list,
        default=list(DEFAULT_SYMBOLS),
        help="comma-separated assets (default: BTC,ETH,SOL)",
    )
    scan_cmd.add_argument(
        "--exchanges",
        type=_lower_list,
        default=list(DEFAULT_EXCHANGES),
        help=f"comma-separated ccxt exchange ids (default: {','.join(DEFAULT_EXCHANGES)})",
    )

    costs = argparse.ArgumentParser(add_help=False)
    costs.add_argument(
        "--spot-fee",
        type=_decimal,
        default=Decimal("0.001"),
        help="spot taker fee per fill, as a fraction (default: 0.001 = 0.1%%)",
    )
    costs.add_argument(
        "--perp-fee",
        type=_decimal,
        default=Decimal("0.0005"),
        help="perp taker fee per fill, as a fraction (default: 0.0005 = 0.05%%)",
    )
    costs.add_argument(
        "--holding-days",
        type=_decimal,
        default=Decimal("30"),
        help="days you plan to hold the position (default: 30)",
    )

    report_cmd = commands.add_parser(
        "report", parents=[costs], help="show the latest snapshot and ranked opportunities"
    )
    report_cmd.add_argument("--top", type=int, default=10, help="rows to show (default: 10)")
    report_cmd.add_argument("--markdown", type=Path, help="also write the report to this file")

    alert_cmd = commands.add_parser(
        "alert", parents=[costs], help="send a Telegram alert for opportunities above a threshold"
    )
    alert_cmd.add_argument(
        "--threshold",
        type=_decimal,
        default=Decimal("10"),
        help="minimum net APR in percent (default: 10)",
    )
    alert_cmd.add_argument(
        "--dry-run", action="store_true", help="print the message instead of sending it"
    )

    commands.add_parser("verify", help="check that stored data has not been altered")
    return parser


def main(
    argv: Sequence[str] | None = None,
    client_factory: ClientFactory = make_ccxt_client,
    sender: Sender = send_telegram,
    env: Mapping[str, str] | None = None,
) -> int:
    args = build_parser().parse_args(argv)
    env = os.environ if env is None else env
    if args.command == "scan":
        return _scan(args, client_factory)
    if not Path(args.db).exists():
        print(NO_DATA.format(db=args.db), file=sys.stderr)
        return 1
    if args.command == "verify":
        return _verify(args)
    try:
        costs = CostModel(
            spot_fee=args.spot_fee, perp_fee=args.perp_fee, holding_days=args.holding_days
        )
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if args.command == "report":
        return _report(args, costs)
    return _alert(args, costs, sender, env)


def _scan(args: argparse.Namespace, client_factory: ClientFactory) -> int:
    result = scan(args.exchanges, args.symbols, client_factory)
    with SnapshotStore(args.db) as store:
        written = store.append(result.snapshots)
    for error in result.errors:
        print(f"warning: {error}", file=sys.stderr)
    warnings = len(result.errors)
    noun = "warning" if warnings == 1 else "warnings"
    print(f"Stored {written} snapshots in {args.db} ({warnings} {noun}).")
    return 0 if written else 1


def _latest(db: str) -> list[FundingSnapshot]:
    with SnapshotStore(db) as store:
        return store.latest()


def _report(args: argparse.Namespace, costs: CostModel) -> int:
    snapshots = _latest(args.db)
    if not snapshots:
        print(NO_DATA.format(db=args.db), file=sys.stderr)
        return 1
    opportunities = all_opportunities(snapshots, costs)[: args.top]
    print(build_report(snapshots, opportunities, costs))
    if args.markdown:
        markdown = build_report(snapshots, opportunities, costs, markdown=True)
        args.markdown.write_text(markdown, encoding="utf-8")
        print(f"\nMarkdown report written to {args.markdown}")
    return 0


def _alert(
    args: argparse.Namespace, costs: CostModel, sender: Sender, env: Mapping[str, str]
) -> int:
    snapshots = _latest(args.db)
    if not snapshots:
        print(NO_DATA.format(db=args.db), file=sys.stderr)
        return 1
    hits = above_threshold(all_opportunities(snapshots, costs), args.threshold)
    if not hits:
        print(f"No opportunities above {args.threshold}% net APR.")
        return 0
    message = format_alert(hits, args.threshold)
    credentials = telegram_credentials(env)
    if args.dry_run or credentials is None:
        if credentials is None and not args.dry_run:
            print(
                "TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID not set; printing the alert instead.",
                file=sys.stderr,
            )
        print(message)
        return 0
    try:
        sender(*credentials, message)
    except Exception:
        print(
            "error: Telegram message not sent (check the token, the chat id and your connection).",
            file=sys.stderr,
        )
        return 1
    print(f"Alert sent to Telegram ({len(hits)} opportunities).")
    return 0


def _verify(args: argparse.Namespace) -> int:
    with SnapshotStore(args.db) as store:
        broken, total, head = store.verify(), store.count(), store.head_hash()
    if broken is not None:
        print(
            f"FAILED: row {broken} does not match its hash; data was changed after it was stored.",
            file=sys.stderr,
        )
        return 1
    print(f"OK: {total} rows, hash chain intact. Head hash: {head}")
    print("Keep a copy of the head hash elsewhere to also detect rows deleted from the end.")
    return 0


def run() -> None:
    sys.exit(main())

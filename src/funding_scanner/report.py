"""Plain-text and Markdown reports."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC
from decimal import Decimal

from .analysis import CostModel, Opportunity, annualized_pct
from .models import FundingSnapshot

DISCLAIMER = (
    "Funding rates are a snapshot and change every period; estimates assume the current "
    "rate holds. Not financial advice."
)
NO_OPPORTUNITIES = "No positive-funding opportunities in this snapshot."


def describe(opportunity: Opportunity) -> str:
    """Human-readable description of a position."""
    if opportunity.kind == "carry":
        return f"{opportunity.base} carry on {opportunity.short_exchange} (short perp, long spot)"
    return (
        f"{opportunity.base} spread (short {opportunity.short_exchange} perp, "
        f"long {opportunity.long_leg} perp)"
    )


def _pct(value: Decimal, places: int = 2) -> str:
    return f"{value:.{places}f}%"


def _plain(value: Decimal) -> str:
    return format(value.normalize(), "f")


def _usd(value: Decimal | None) -> str:
    return "-" if value is None else f"${value:,.0f}"


def funding_rows(snapshots: Sequence[FundingSnapshot]) -> list[list[str]]:
    rows = [["Exchange", "Asset", "Funding", "Every", "APR", "Open interest"]]
    for snap in sorted(snapshots, key=lambda s: (s.base, s.exchange)):
        rows.append(
            [
                snap.exchange,
                snap.base,
                _pct(snap.funding_rate * 100, 5),
                f"{_plain(snap.interval_hours)}h",
                _pct(annualized_pct(snap.funding_rate, snap.interval_hours)),
                _usd(snap.open_interest_usd),
            ]
        )
    return rows


def opportunity_rows(opportunities: Sequence[Opportunity]) -> list[list[str]]:
    rows = [["#", "Opportunity", "Gross APR", "Costs", "Net APR"]]
    for number, opp in enumerate(opportunities, start=1):
        rows.append(
            [
                str(number),
                describe(opp),
                _pct(opp.gross_apr_pct),
                _pct(opp.cost_apr_pct),
                _pct(opp.net_apr_pct),
            ]
        )
    return rows


def render_text(rows: list[list[str]], left_columns: int = 2) -> str:
    """Fixed-width table: the first ``left_columns`` are left-aligned, the rest right-aligned."""
    widths = [max(len(row[i]) for row in rows) for i in range(len(rows[0]))]

    def line(cells: list[str]) -> str:
        padded = [
            cell.ljust(width) if index < left_columns else cell.rjust(width)
            for index, (cell, width) in enumerate(zip(cells, widths, strict=True))
        ]
        return "  ".join(padded).rstrip()

    separator = "  ".join("-" * width for width in widths)
    return "\n".join([line(rows[0]), separator, *map(line, rows[1:])])


def render_markdown(rows: list[list[str]]) -> str:
    header, *body = rows
    lines = ["| " + " | ".join(header) + " |", "|" + "|".join(" --- " for _ in header) + "|"]
    lines.extend("| " + " | ".join(row) + " |" for row in body)
    return "\n".join(lines)


def cost_summary(costs: CostModel) -> str:
    return (
        f"Costs assumed: {_plain(costs.spot_fee * 100)}% spot fee and "
        f"{_plain(costs.perp_fee * 100)}% perp fee per fill, "
        f"position held {_plain(costs.holding_days)} days."
    )


def build_report(
    snapshots: Sequence[FundingSnapshot],
    opportunities: Sequence[Opportunity],
    costs: CostModel,
    markdown: bool = False,
) -> str:
    """Report of the latest funding readings and the ranked opportunities."""
    taken_at = max(snap.fetched_at for snap in snapshots).astimezone(UTC)
    stamp = taken_at.strftime("%Y-%m-%d %H:%M UTC")
    if markdown:
        parts = [
            f"# Funding report ({stamp})",
            "## Latest funding",
            render_markdown(funding_rows(snapshots)),
            "## Ranked opportunities",
            cost_summary(costs),
            render_markdown(opportunity_rows(opportunities)) if opportunities else NO_OPPORTUNITIES,
            f"_{DISCLAIMER}_",
        ]
        return "\n\n".join(parts) + "\n"
    parts = [
        f"Funding snapshot ({stamp})",
        render_text(funding_rows(snapshots)),
        "",
        "Ranked opportunities",
        cost_summary(costs),
        render_text(opportunity_rows(opportunities)) if opportunities else NO_OPPORTUNITIES,
        "",
        DISCLAIMER,
    ]
    return "\n".join(parts)

# funding-scanner

Read-only scanner of funding rates on crypto perpetual futures. It reads Binance, Bybit, OKX and Hyperliquid through [ccxt](https://github.com/ccxt/ccxt), stores every reading in SQLite with a tamper-evident hash chain, and ranks carry and cross-exchange spread opportunities **after estimated trading costs**.

It never places orders and needs no API keys: it only reads public market data.

## Why

A funding rate looks attractive until you annualize it correctly and subtract fees. Exchanges also pay funding on different schedules (every 8 hours on most centralized exchanges, every hour on Hyperliquid), so raw rates are not comparable. funding-scanner puts every rate on the same annual basis, subtracts round-trip fees for your holding period and shows the net number.

## Features

- **Multi-exchange scan:** funding rate, funding interval, next funding time, mark price and open interest for any list of assets.
- **Comparable numbers:** every rate annualized with its own interval, using `Decimal` instead of floats.
- **Net of costs:** spot and perp taker fees, spread over the holding period you choose.
- **Two strategies ranked:** cash-and-carry (long spot, short perp) and cross-exchange spreads (short the perp that pays the most, buy the one that pays the least).
- **Tamper-evident storage:** each row hashes its values together with the previous row's hash, and `verify` finds any edited or deleted row.
- **Telegram alerts** when an opportunity clears your net APR threshold.
- **Offline tests:** the test suite uses sample responses and never calls an exchange.

## Quick start

Requires Python 3.11 or newer.

```bash
git clone https://github.com/<your-user>/funding-scanner.git
cd funding-scanner
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"

funding-scanner scan              # BTC, ETH and SOL on the four default exchanges
funding-scanner report --top 10   # latest readings and ranked opportunities
```

## Example output

Produced from the sample data in `tests/fixtures` (illustrative numbers, not live market data):

```text
Funding snapshot (2026-12-10 21:00 UTC)
Exchange     Asset    Funding  Every     APR   Open interest
-----------  -----  ---------  -----  ------  --------------
binanceusdm  BTC     0.01000%     8h  10.95%  $5,120,000,000
bybit        BTC     0.00800%     8h   8.76%  $3,500,000,000
hyperliquid  BTC     0.00125%     1h  10.95%               -
okx          BTC     0.00600%     8h   6.57%  $1,599,750,000
binanceusdm  ETH     0.00500%     8h   5.48%  $4,800,000,000
bybit        ETH     0.01200%     8h  13.14%  $1,900,000,000
hyperliquid  ETH     0.00100%     1h   8.76%               -
okx          ETH     0.00400%     8h   4.38%               -
binanceusdm  SOL    -0.00200%     8h  -2.19%    $855,000,000
bybit        SOL     0.00100%     8h   1.10%    $450,000,000
hyperliquid  SOL    -0.00050%     1h  -4.38%               -
okx          SOL     0.00300%     8h   3.28%               -

Ranked opportunities
Costs assumed: 0.1% spot fee and 0.05% perp fee per fill, position held 30 days.
#  Opportunity                                         Gross APR  Costs  Net APR
-  --------------------------------------------------  ---------  -----  -------
1  ETH carry on bybit (short perp, long spot)             13.14%  3.65%    9.49%
2  BTC carry on binanceusdm (short perp, long spot)       10.95%  3.65%    7.30%
3  BTC carry on hyperliquid (short perp, long spot)       10.95%  3.65%    7.30%
4  ETH spread (short bybit perp, long okx perp)            8.76%  2.43%    6.33%
5  SOL spread (short okx perp, long hyperliquid perp)      7.66%  2.43%    5.23%

Funding rates are a snapshot and change every period; estimates assume the current rate holds. Not financial advice.
```

## Commands

| Command | What it does |
| --- | --- |
| `funding-scanner scan [--symbols BTC,ETH,SOL] [--exchanges binanceusdm,bybit,okx,hyperliquid]` | Reads funding data and appends it to the database |
| `funding-scanner report [--top 10] [--markdown report.md]` | Prints the latest readings and the ranked opportunities |
| `funding-scanner alert --threshold 10 [--dry-run]` | Sends a Telegram message for opportunities at or above the net APR threshold |
| `funding-scanner verify` | Checks the hash chain and prints the head hash |

`report` and `alert` accept `--spot-fee` and `--perp-fee` (fractions, so `0.0005` is 0.05%) and `--holding-days`. Every command accepts `--db PATH` before the command name (default `funding.db`, or `$FUNDING_SCANNER_DB`). Exchange names are ccxt ids: `binanceusdm` is Binance USDⓈ-M futures.

## How the numbers are computed

- **Annualized funding** = rate per period × (8,760 ÷ interval in hours) × 100. For example, 0.01% every 8 hours is 10.95% a year, and 0.00125% every hour is the same 10.95%.
- **Carry cost** = (2 × spot fee + 2 × perp fee) × 365 ÷ holding days. With the defaults (0.1% spot, 0.05% perp, 30 days) that is 3.65% a year, so funding has to beat 3.65% annualized just to break even over a month.
- **Spread cost** = 4 × perp fee × 365 ÷ holding days, which is 2.43% a year with the defaults.
- **Net APR** = gross APR − cost. All rates are simple, not compounded.

## Data integrity

Rows are append-only. Each row stores `sha256(previous_hash + canonical_json(row))`, so changing or deleting a stored row breaks the chain from that point, and `verify` reports the first bad row. Rows deleted from the very end cannot be detected from the file alone, so `verify` also prints the head hash: keep a copy somewhere else (a commit, a note, a message) to anchor it.

## Telegram alerts

1. Create a bot with [@BotFather](https://t.me/BotFather) and copy its token.
2. Send any message to your bot, then open `https://api.telegram.org/bot<TOKEN>/getUpdates` to find your chat id.
3. Copy `.env.example` to `.env`, fill in both values and load them:

```bash
set -a; source .env; set +a
funding-scanner alert --threshold 10
```

Without both variables, or with `--dry-run`, the message is printed instead of sent. The token is never printed.

## Running on a schedule

Example crontab line that scans every 30 minutes and alerts above 10% net APR:

```cron
*/30 * * * * cd ~/funding-scanner && set -a && . ./.env && set +a && .venv/bin/funding-scanner scan && .venv/bin/funding-scanner alert --threshold 10
```

On Fedora, install cron with `sudo dnf install cronie` and `sudo systemctl enable --now crond`, or use a systemd timer instead.

## Development

```bash
pip install -e ".[dev]"
ruff check . && ruff format --check .
pytest
```

```text
src/funding_scanner/
  exchanges.py   ccxt access (public endpoints) and parsing into snapshots
  scanner.py     one pass over exchanges and assets; failures become warnings
  analysis.py    annualization, cost model, carry and spread ranking
  storage.py     SQLite storage with the hash chain
  report.py      text and Markdown reports
  alerts.py      Telegram alerts
  cli.py         command-line interface
tests/           offline tests with sample ccxt responses
```

## Limitations and risks

- **Funding is a snapshot.** The rate changes every period and can turn negative; the APR assumes the current rate holds.
- **Carry assumes you can buy the same asset spot** and move collateral between venues. Hyperliquid's spot listings differ from its perpetuals.
- **Open interest is approximate:** the exchange's USD value when it reports one, otherwise contracts × mark price.
- **Exchange and liquidation risk are not modeled.** In a crash, an exchange can auto-deleverage (close) the hedge leg of a "delta-neutral" position, and venues can pause withdrawals.
- **The sample data is illustrative.** Compare your first live scans with each exchange's website.

This tool is for research and education. It is not financial advice.

## License

[MIT](LICENSE)

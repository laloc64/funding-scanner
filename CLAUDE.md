# Notes for AI coding assistants

- Read-only by design: never add code that places orders, uses private API keys or moves funds.
- Money and rates use `decimal.Decimal`, never `float`. Timestamps are timezone-aware UTC.
- Tests never touch the network: use `tests/fixtures/ccxt_responses.json` and `FakeExchange` in `tests/conftest.py`.
- Storage is append-only: never UPDATE or DELETE rows in `snapshots`, or the hash chain breaks.
- Before finishing a change, run `ruff check . && ruff format --check . && pytest`.

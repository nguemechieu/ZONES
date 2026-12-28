# Trading and recovery

## What ZONES does

MT4 owns structure and zone detection, chart rendering and broker orders. Python receives account-scoped snapshots, displays charts, permits local commands and records results. Backtesting and scoring are research, not execution or evidence of future returns.

The maintained command queue uses persistent idempotency keys and exact broker symbol/account scope. A command has states pending, dispatched, or a correlated broker-side result. Dispatched does not mean filled. Commands left pending from a prior session require operator review. Discard only removes an unclaimed local command; it cannot cancel a broker order.

## Safe controls

- Automatic EA execution is off by default; queued commands are a separate path. Keep MT4 trading disabled for read-only exploration.
- Set up a demo account first and verify scope, broker permissions, spread, stops and exposure restrictions.
- The Python kill switch blocks command admission/dispatch and ticket edits. It cannot recall an already dispatched command or replace MT4's own permissions.
- If connectivity is lost after dispatch, inspect MT4's open orders and history before any replacement. Never replay a command simply because no acknowledgement appeared.
- An EA acknowledgement outbox retries the same result, not the financial operation. Do not delete incomplete or review files or issue a second trade until independently reconciled.

Full guides: [Architecture](https://github.com/nguemechieu/ZONES/blob/master/app/docs/mt4-python-architecture.md), [Backtesting](https://github.com/nguemechieu/ZONES/blob/master/app/docs/backtesting.md), [Chart terminal](https://github.com/nguemechieu/ZONES/blob/master/app/docs/chart_terminal.md).

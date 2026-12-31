# Trading terminal

The browser trading terminal is available at `http://127.0.0.1:8787/chart`.

## Workspace

- Navigation: Overview, Trading terminal, Research, Portfolio and System. Main workspace links retain the selected account and symbol where available; structured diagnostics are in a separate menu.
- Context bar: selected MT4 account, local symbol, timeframe, snapshot timestamp and outstanding commands. The timestamp is from the report; it does not establish real-time connectivity.
- MT4 market chart: displays candles only for observed timeframes identified in the snapshot provenance. The terminal suppresses generated, inferred and legacy unverified candle rows. Zones require observed-zone evidence.
- Order ticket: existing command submission and idempotency key behavior. The form is not broker order confirmation.
- External TradingView chart: existing third-party chart is separate from the MT4 feed; the broker symbol and external symbol are not interchangeable execution evidence.
- Activity: recent observed candles, outstanding commands and command history.

The new workstation is responsive; on narrower screens the order ticket follows the market chart. No new trading actions, order types, execution permissions or strategy logic are introduced.

## Verification

Use a demo account. Check the waiting state before MT4 connects, then ingest an observed snapshot. Verify the chosen account/symbol persists when navigating, the chart and zones match the report, and the ticket uses the exact intended account and symbol. Never infer live execution availability from the chart. Reconcile dispatched commands in MT4 before retrying.

See the existing [chart terminal guide](chart_terminal.md) for command semantics and [architecture](mt4-python-architecture.md) for the bridge.

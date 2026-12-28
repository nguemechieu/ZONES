# ZONES Backtesting

The browser backtester is available at:

```text
http://127.0.0.1:8787/backtest
```

It runs against the latest observed MT4 symbol snapshot used by the chart page. Waiting/demo candles, inferred timeframes and generated zone placeholders are excluded. Older snapshots lacking provenance must be refreshed. The final bar is excluded conservatively because MT4 may still be forming it. The selected timeframe reads candles from `chart_data[TF]` and filters zones from the engine's `zones` list.

## Strategy

The first version uses a deterministic zone-touch model:

1. Find an eligible demand, supply, support, or resistance zone on the selected timeframe.
2. Wait for a candle to touch that zone.
3. Enter at the next candle open.
4. Set stop-loss beyond the zone edge, plus the optional stop buffer.
5. Set take-profit from the configured risk-reward multiple.
6. Exit at stop-loss, take-profit, or max hold bars.

If stop-loss and take-profit are both touched in the same candle, the backtester applies stop-loss first. That keeps results conservative.

## Controls

- `symbol`: selected MT4-ingested symbol.
- `timeframe`: candle feed to test, such as `1M`, `5M`, or `1H`.
- `initial_balance`: starting account balance for normalized simulation.
- `risk_per_trade_pct`: account percent risked on a full stop-loss.
- `risk_reward`: target multiple relative to zone-based risk.
- `max_hold_bars`: bars to hold before a time exit.
- `max_trades`: maximum simulated trades.
- `min_strength`: minimum zone strength.
- `zone_family`: `all`, `main`, or `temp`.
- `zone_kind`: `all`, `demand`, `supply`, `support`, or `resistance`.
- `stop_buffer`: extra price buffer beyond the zone edge.
- `spread`: full bid/ask spread in price units (e.g. 0.0001 for EURUSD).
- `slippage`: fixed adverse fill adjustment per side in price units.
- `commission_bps`: commission per side in basis points of normalized quote notional. Cost defaults are zero; use measured broker estimates.

## Metrics

The backtest page reports:

- return percentage and net PnL
- trade count, wins, losses, and win rate
- profit factor (null when no loss exists)
- gross PnL before costs, execution costs, and gap-stop exits
- max drawdown percentage
- net R and expectancy R
- per-trade entry, stop, target, exit, reason, R multiple, PnL, and equity

Raw JSON is available at:

```text
http://127.0.0.1:8787/api/backtest?symbol=EURUSD&timeframe=5M&format=json
```

## Limitations

This is **snapshot research**, not a verified historical replay. Zone origin time is used instead of the MT4 reverse bar shift; however current zone strength/status can contain information unavailable at the historical signal. A timestamped zone revision history is needed for point-in-time validation. The model uses bid OHLC, ask for buys, adverse slippage, per-side commissions, and opening gap stops. Ordinary stops are sized to estimated risk inclusive of costs; price gaps can exceed it. Drawdown is realized trade equity only. Actual contract size, broker pip value, currency conversion, margin, swaps, variable spreads, partial fills and intrabar price paths are not modeled. No orders are sent.

## Historical zone evidence (receipt-time journal)

New ingested reports now have a durable zone observation index in the existing SQLite database. It references the original persisted report without duplicating the candle history. The index uses **local UTC persistence/receipt time**, not a broker-provided or backdated timestamp. No prior reports are backfilled.

Fetch recent observations for one account and symbol (latest first, maximum 500):

```text
http://127.0.0.1:8787/api/backtest/zone-history?account_id=123456&symbol=EURUSD&limit=100
```

Fetch the last observed record at or before a timezone-aware instant:

```text
http://127.0.0.1:8787/api/backtest/zone-history?account_id=123456&symbol=EURUSD&as_of=2026-12-27T12%3A00%3A00Z
```

Each record contains its local `observed_at`, feed `reported_at`, report ID, observed candle timeframes, and observed zone set. Status is `observed` (actual supplied zones), `empty` (explicit empty array), or `unavailable` (missing, invalid, or demo input). Empty and unavailable records return no generated display zones, and an as-of query never skips them to substitute an older observed set. A cutoff before the first recorded observation returns `no_observations`. Unzoned cutoffs are rejected.

This endpoint returns the last recorded observation, not proof that it stayed valid between observations. The broker's timezone, report delivery latency, bar-close alignment, and uninterrupted feed coverage still need verification before historical replay can make point-in-time claims. The existing backtest remains snapshot research; no live order behavior changes.

## Receipt-ordered multi-timeframe replay

The separate research endpoint uses the current provenance-checked, closed candle series for entries and the zone observation journal for historical signals. For example, evaluate observed H1 zones on M5 candles:

```text
http://127.0.0.1:8787/api/backtest/replay?account_id=123456&symbol=EURUSD&timeframe=5M&zone_timeframe=1H&broker_utc_offset_minutes=120&max_zone_age_seconds=600
```

Use the offset only when independently known for the **entire requested window**. Express it as broker local time minus UTC, in minutes; +120 means broker time is UTC+02:00. Explicitly zoned timestamps are converted using their own offset. Replay does not guess an offset, infer daylight-saving transitions, or silently fill missing bars.

Supported entry and zone timeframes: 1M, 5M, 15M, 30M, 1H, 4H; zone timeframe must be equal to or higher than entry timeframe. The series must be contiguous, at most 1001 closed candles, and the final forming candle is excluded. Freshness defaults to 600 seconds and can be set between 1 and 86400. Each signal candle uses the most recent account/symbol observation strictly **before its opening**, requiring observed input for the selected zone timeframe; missing, stale, unavailable and empty sets never fall back to current zones. The zone is fixed at signal-open for that candle; intra-candle zone changes are not modeled. Entries still occur at the next open and use the existing cost-aware fill engine. Each simulated trade identifies the historical observation used.

The response reports coverage across candidate signal bars, counts missing/stale/unavailable observations and marks the mode as `receipt_ordered_replay`. A `partial_coverage` result reports the covered percentage and is not a full-window performance estimate. No trades are sent. The engine does not establish clock accuracy, broker historical bar integrity, or uninterrupted feed delivery; it explicitly leaves point-in-time verification false. The original snapshot backtest and live execution are unchanged.

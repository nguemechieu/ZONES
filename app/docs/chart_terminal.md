# ZONES Chart Terminal

The browser chart terminal is available at:

```text
http://127.0.0.1:8787/chart
```

It renders observed local candlestick data and observed zones for the selected account, symbol and timeframe. See the [trading workstation guide](TRADING_WORKSTATION.md) for layout and provenance behavior.

## What The User Can Do

- Select an ingested MT4 symbol from the `Tracked Symbol` menu.
- Enter a custom symbol in the chart form, such as `EURUSD`, `GBPUSD`, or `XAUUSD`.
- Switch between available timeframe feeds, for example `1M`, `5M`, and `1H`.
- View supply, demand, support, and resistance zones as colored ranges on the local candle terminal.
- Compare the local ZONES terminal with the embedded TradingView Advanced Chart widget.
- Use the optional TradingView symbol override field for provider-specific symbols like `FX:EURUSD` or `OANDA:XAUUSD`.
- Queue MT4 commands from the same chart page after checking the selected symbol and zones.

## External TradingView chart

Use the TradingView chart shortcut to jump to the full-width external chart. The embed uses an explicit responsive container height and keeps the default indicator and side panels closed so the price chart has more space. Drawing tools and optional studies remain available in the provider widget.

For GBPUSD the provider symbol is `FX:GBPUSD` and the selected timeframe is passed to TradingView. The broker account and local order target remain separate from the external quote. An "embedded" status only means the widget iframe was inserted, not that the provider has supplied valid or current prices.

If the widget fails to load or is blocked by the network/browser, ZONES shows a status message and a direct **Open on TradingView** link for the selected provider symbol. The link is available even during loading. Check your internet connection and browser restrictions; never treat an unavailable external chart as evidence of broker availability.

## Data Flow

1. MT4 sends candle, account, symbol, and zone data through the primary WebSocket bridge (or legacy named-pipe transport).
2. `LiveFeedService` normalizes the payload and stores the latest report by account and symbol.
3. `/chart?symbol=SYMBOL&timeframe=TF` asks the dashboard for that symbol's latest payload.
4. The browser renders the candle terminal SVG from `chart_data[TF]`.
5. Zone overlays are filtered to the same timeframe and ignore zones marked `deleted`.

HTTP ingest clients can also post JSON snapshots to:

```text
POST http://127.0.0.1:8787/api/ingest
```

If no observed MT4 report has arrived, the chart displays an explicit unavailable state instead of generated prices or zones. The raw API remains unchanged for existing integrations.

## Useful URLs

```text
http://127.0.0.1:8787/chart?symbol=EURUSD&timeframe=5M
http://127.0.0.1:8787/chart?symbol=XAUUSD&timeframe=1M
http://127.0.0.1:8787/api/chart?symbol=EURUSD&timeframe=5M&format=json
```

`/api/chart` returns the raw candles, zones, AI signal, and execution decision for integrations or troubleshooting.

## Visual Meaning

- Green ranges: demand zones.
- Red ranges: supply zones.
- Blue ranges: support.
- Amber ranges: resistance.
- Amber dashed line: last close.

The overlay comes from the ZONES engine payload, so changing the selected symbol or timeframe changes both candles and zones together.

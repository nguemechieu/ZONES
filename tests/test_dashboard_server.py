import unittest

from src.server.dashboard_server import (
    _chart_page_html, _html_template, _resolve_chart_symbol, _route_navigation,
)


class DashboardServerSymbolTests(unittest.TestCase):
    def test_resolve_chart_symbol_prefers_tradingview_symbol(self) -> None:
        self.assertEqual(_resolve_chart_symbol("EURUSD", "OANDA:XAUUSD"), "XAUUSD")

    def test_resolve_chart_symbol_uses_explicit_symbol_when_no_tv_override(self) -> None:
        self.assertEqual(_resolve_chart_symbol("GBPUSD", ""), "GBPUSD")

    def test_resolve_chart_symbol_extracts_pair_from_tradingview_only_input(self) -> None:
        self.assertEqual(_resolve_chart_symbol("", "FX:EURUSD"), "EURUSD")


class TradingWorkstationTests(unittest.TestCase):
    def setUp(self):
        self.payload = {
            "symbol": "EURUSD",
            "account": {"account_id": "desk&1", "balance": 1000},
            "created_at": "2026-12-30T10:00:00Z",
            "chart_data": {"5M": [
                {"timestamp": "2026-12-30T10:00:00Z", "open": 1.1,
                 "high": 1.11, "low": 1.09, "close": 1.105}
            ]},
            "zones": [{"timeframe": "5M", "kind": "demand", "family": "main",
                       "lower": 1.09, "upper": 1.1, "status": "active"}],
            "execution_decision": {"allowed": True},
            "metadata": {"ingest": {"source": "live"},
                         "backtest": {"observed_timeframes": ["5M"], "observed_zones": True}},
        }

    def chart(self):
        return _chart_page_html(self.payload, timeframe="5M", command_snapshot={
            "pending": [{"id": "queued-1", "status": "pending", "symbol": "EURUSD",
                         "account_id": "desk&1", "type": "alert"}],
            "history": [],
        })

    def test_chart_first_and_existing_command_contract(self):
        html = self.chart()
        self.assertLess(html.index("MT4 market chart"), html.index("Order ticket"))
        self.assertIn("Observed MT4 snapshot", html)
        self.assertIn("role='img'", html)
        self.assertIn("Observed zones (1)", html)
        self.assertIn('action="/api/commands"', html)
        self.assertIn('name="idempotency_key"', html)
        self.assertIn('name="account_id" value="desk&amp;1"', html)
        self.assertIn('name="symbol" value="EURUSD"', html)
        self.assertIn('value="market_buy"', html)
        self.assertIn('value="close_ticket"', html)
        self.assertIn("action='/api/commands/cancel'", html)

    def test_waiting_chart_never_displays_generated_candles_or_zones(self):
        self.payload["metadata"]["ingest"]["source"] = "waiting"
        html = self.chart()
        self.assertIn("Waiting for observed MT4 data", html)
        self.assertIn("No observed candles", html)
        self.assertIn("Observed zones (0)", html)
        self.assertNotIn("role='img'", html)
        self.assertIn("No candle data", html)
        overview = _html_template("ZONES", self.payload)
        self.assertIn("Waiting for observed MT4 data", overview)
        self.assertIn("<th>Balance</th><td>Unavailable</td>", overview)
        self.assertIn("Allowed:</strong> Unavailable", overview)

    def test_unverified_zone_overlay_is_not_rendered(self):
        self.payload["metadata"]["backtest"]["observed_zones"] = False
        html = self.chart()
        self.assertIn("role='img'", html)
        self.assertIn("Observed zones (0)", html)

    def test_legacy_snapshot_without_provenance_displays_no_candles(self):
        self.payload["metadata"].pop("backtest")
        html = self.chart()
        self.assertIn("Snapshot provenance unavailable", html)
        self.assertNotIn("role='img'", html)

    def test_navigation_preserves_account_scope_and_active_page(self):
        html = _route_navigation("/chart", "desk&1", "EURUSD")
        self.assertIn("/portfolio?account_id=desk%261&amp;symbol=EURUSD", html)
        self.assertIn("aria-current=\"page\"", html)
        self.assertIn("href='/api/health'", html)
        self.assertIn("<summary>Diagnostics</summary>", html)


if __name__ == "__main__":
    unittest.main()

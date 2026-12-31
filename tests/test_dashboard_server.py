import json
import re
import unittest

from src.server.dashboard_server import (
    _base_css, _chart_page_html, _html_template, _resolve_chart_symbol, _route_navigation,
    _tradingview_widget_html,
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
        self.assertIn('id="external-market-chart"', html)
        self.assertIn('href="#external-market-chart"', html)
        self.assertNotIn('<summary>External TradingView chart', html)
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



class TradingViewWidgetTests(unittest.TestCase):
    def widget(self, override=""):
        return _tradingview_widget_html(
            symbol="GBPUSD", timeframe="5M", symbol_options=["GBPUSD"],
            tv_symbol_override=override,
        )

    def config(self, html):
        match = re.search(r'<script id="external-chart-embed"[^>]*>(.*?)</script>', html, re.S)
        self.assertIsNotNone(match)
        return json.loads(match.group(1))

    def test_gbpusd_uses_autosize_and_uncluttered_chart(self):
        html, symbol = self.widget()
        config = self.config(html)
        self.assertEqual(symbol, "FX:GBPUSD")
        self.assertEqual(config["symbol"], "FX:GBPUSD")
        self.assertEqual(config["interval"], "5")
        self.assertTrue(config["autosize"])
        self.assertFalse(config["details"])
        self.assertFalse(config["hotlist"])
        self.assertFalse(config["calendar"])
        self.assertEqual(config["studies"], [])
        self.assertIn("Open FX:GBPUSD on TradingView", html)
        self.assertIn("https://www.tradingview.com/chart/?symbol=FX%3AGBPUSD", html)
        self.assertIn('role="status"', html)
        self.assertIn("External chart did not load", html)
        self.assertIn('classList.add("chart-load-failed")', html)
        self.assertIn('classList.remove("chart-load-failed")', html)

    def test_explicit_container_height_and_attribution_space(self):
        css = _base_css()
        self.assertIn("height: clamp(540px, 76vh, 920px)", css)
        self.assertIn("height: calc(100% - 32px)", css)
        self.assertIn("height: clamp(420px, 70vh, 640px)", css)
        self.assertIn(".tradingview-stage.chart-load-failed { height: 70px; }", css)

    def test_symbol_cannot_break_out_of_embed_script(self):
        html, symbol = self.widget("FX:GBPUSD</script><script>alert(1)</script>")
        self.assertEqual(self.config(html)["symbol"], symbol)
        self.assertNotIn("</SCRIPT><SCRIPT>", html)
        self.assertIn(r"\u003c", html)


if __name__ == "__main__":
    unittest.main()

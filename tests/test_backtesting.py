import tempfile
import unittest
from pathlib import Path

from src.db.repository.learning_repository import LearningRepository
from src.server.bridge import LiveFeedService
from src.server.engine_config import EngineConfig
from src.server.dashboard_server import _backtest_page_html

from src.execution.backtesting import build_backtest_analysis


class BacktestingTests(unittest.TestCase):
    def test_zone_touch_backtest_records_winning_trade(self) -> None:
        payload = {
            "symbol": "EURUSD",
            "chart_data": {
                "5M": [
                    {"timestamp": "2026-04-23T10:00:00Z", "open": 1.1000, "high": 1.1010, "low": 1.0995, "close": 1.1005},
                    {"timestamp": "2026-04-23T10:05:00Z", "open": 1.1005, "high": 1.1018, "low": 1.1000, "close": 1.1010},
                    {"timestamp": "2026-04-23T10:10:00Z", "open": 1.1010, "high": 1.1040, "low": 1.1008, "close": 1.1038},
                ]
            },
            "zones": [
                {
                    "timeframe": "5M",
                    "kind": "demand",
                    "family": "main",
                    "strength": 2,
                    "strength_label": "S2",
                    "lower": 1.0990,
                    "upper": 1.1000,
                    "origin_index": 0,
                    "status": "fresh",
                }
            ],
        }

        result = build_backtest_analysis(
            payload,
            timeframe="5M",
            initial_balance=10000,
            risk_per_trade_pct=1,
            risk_reward=2,
            max_hold_bars=5,
        )

        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["summary"]["trades"], 1)
        self.assertEqual(result["summary"]["wins"], 1)
        self.assertEqual(result["summary"]["ending_balance"], 10200.0)
        self.assertEqual(result["trades"][0]["exit_reason"], "take_profit")
        self.assertEqual(result["trades"][0]["r_multiple"], 2.0)

    def test_backtest_reports_insufficient_data_without_zones(self) -> None:
        result = build_backtest_analysis(
            {
                "symbol": "EURUSD",
                "chart_data": {"5M": [{"open": 1.0, "high": 1.1, "low": 0.9, "close": 1.0}]},
                "zones": [],
            },
            timeframe="5M",
        )

        self.assertEqual(result["status"], "insufficient_data")
        self.assertEqual(result["summary"]["trades"], 0)

    def fixture(self, kind="demand", bars=None, **zone_overrides):
        bars = bars or [(100, 100.5, 99.5, 100), (100, 110, 99.5, 105)]
        zone = {
            "timeframe": "5M", "kind": kind, "lower": 99 if kind == "demand" else 100,
            "upper": 100 if kind == "demand" else 101, "origin_index": 0,
            "origin_time": "2026.04.23 10:00:00", **zone_overrides,
        }
        return {"symbol": "TEST", "chart_data": {"5M": [
            {"timestamp": f"2026.04.23 10:{i*5:02d}:00", "open": o, "high": h, "low": l, "close": c}
            for i, (o, h, l, c) in enumerate(bars)
        ]}, "zones": [zone]}

    def test_costs_reduce_net_profit_for_both_sides(self):
        for payload in (self.fixture(), self.fixture("supply", [(100, 100.5, 99.5, 100),
                                                                (100, 100.2, 95, 96)])):
            with self.subTest(kind=payload["zones"][0]["kind"]):
                free = build_backtest_analysis(payload)["trades"][0]
                cost = build_backtest_analysis(payload, spread=.1, slippage=.02, commission_bps=2)["trades"][0]
                self.assertEqual(cost["exit_reason"], "take_profit")
                self.assertGreater(cost["execution_cost"], 0)
                self.assertGreater(cost["commission"], 0)
                self.assertLess(cost["pnl_amount"], free["pnl_amount"])
                self.assertAlmostEqual(cost["gross_pnl"] - cost["execution_cost"], cost["pnl_amount"], delta=.02)

    def test_gap_stop_can_exceed_planned_risk(self):
        result = build_backtest_analysis(self.fixture(bars=[
            (100, 100.5, 99.5, 100), (100, 100.5, 99.5, 100), (97, 98, 96, 97)]))
        trade = result["trades"][0]
        self.assertEqual(trade["exit_reason"], "stop_gap")
        self.assertLess(trade["r_multiple"], -1)
        self.assertEqual(result["summary"]["gap_stop_exits"], 1)

    def test_stop_first_and_max_hold_one_bar(self):
        result = build_backtest_analysis(self.fixture(bars=[
            (100, 100.5, 99.5, 100), (100, 110, 98, 105)]))
        self.assertEqual(result["trades"][0]["exit_reason"], "stop_loss")
        result = build_backtest_analysis(self.fixture(bars=[
            (100, 100.5, 99.5, 100), (100, 100.5, 99.5, 100), (100, 110, 99.5, 105)]),
            max_hold_bars=1, max_trades=1)
        self.assertEqual(result["trades"][0]["exit_reason"], "time_exit")
        self.assertEqual(result["trades"][0]["entry_index"], result["trades"][0]["exit_index"])

    def test_timestamp_origin_overrides_reverse_shift(self):
        result = build_backtest_analysis(self.fixture(bars=[
            (100, 100.5, 99.5, 100), (100, 100.5, 99.5, 100), (100, 110, 99.5, 105)],
            origin_index=97, origin_time="2026.04.23 10:05:00"))
        self.assertEqual(result["trades"][0]["signal_index"], 1)
        self.assertEqual(result["trades"][0]["entry_index"], 2)
        self.assertIsNone(result["summary"]["profit_factor"])

    def test_invalid_candles_fail_closed(self):
        for mutation in ("duplicate", "nan", "inconsistent"):
            payload = self.fixture()
            first, second = payload["chart_data"]["5M"]
            if mutation == "duplicate":
                second["timestamp"] = first["timestamp"]
            elif mutation == "nan":
                second["high"] = float("nan")
            else:
                second["high"] = second["low"]
            with self.subTest(mutation=mutation):
                self.assertEqual(build_backtest_analysis(payload)["status"], "insufficient_data")

    def test_provenance_blocks_placeholders_and_excludes_forming_bar(self):
        payload = self.fixture()
        payload["metadata"] = {"ingest": {"source": "waiting"}}
        self.assertEqual(build_backtest_analysis(payload)["status"], "insufficient_data")
        payload["metadata"]["ingest"]["source"] = "live"
        self.assertEqual(build_backtest_analysis(payload)["status"], "insufficient_data")
        payload["metadata"]["backtest"] = {
            "observed_timeframes": ["5M"], "observed_zones": False, "exclude_last_candle": True}
        self.assertEqual(build_backtest_analysis(payload)["status"], "insufficient_data")
        payload["metadata"]["backtest"]["observed_zones"] = True
        self.assertEqual(build_backtest_analysis(payload)["status"], "insufficient_data")
        payload["chart_data"]["5M"].append(
            {"timestamp": "2026.04.23 10:10:00", "open": 105, "high": 106, "low": 104, "close": 105})
        result = build_backtest_analysis(payload)
        self.assertEqual(result["data"]["candles"], 2)
        self.assertEqual(result["summary"]["trades"], 1)
        self.assertFalse(result["data_quality"]["point_in_time_verified"])

    def test_bridge_preserves_explicit_timeframe_and_marks_inferred_data(self):
        with tempfile.TemporaryDirectory() as directory:
            repo = LearningRepository(str(Path(directory) / "backtest.sqlite"))
            service = LiveFeedService(EngineConfig(symbol="TEST", account_id="123456"), repo)
            raw = self.fixture(bars=[(100, 100.5, 99.5, 100), (100, 110, 99.5, 105),
                                     (105, 106, 104, 105)])
            raw["account"] = {"account_id": "123456"}
            raw["timeframe"] = "1H"
            raw["chart_data"] = raw["chart_data"]["5M"]
            raw["zones"][0]["timeframe"] = "1H"
            report = service.ingest_payload(raw)["report"]
            self.assertEqual(len(report["chart_data"]["1H"]), 3)
            self.assertEqual(report["metadata"]["backtest"]["observed_timeframes"], ["1H"])
            self.assertEqual(build_backtest_analysis(report, timeframe="5M")["status"], "insufficient_data")
            result = build_backtest_analysis(report, timeframe="1H")
            self.assertEqual(result["status"], "ok")
            self.assertEqual(result["data"]["candles"], 2)
            raw["zones"] = []
            report = service.ingest_payload(raw)["report"]
            self.assertTrue(report["zones"])  # Display fallback stays intact.
            self.assertEqual(build_backtest_analysis(report, timeframe="1H")["status"], "insufficient_data")

    def test_existing_backtest_page_renders_cost_controls_and_quality_warning(self):
        payload = self.fixture()
        result = build_backtest_analysis(payload, spread=0.1, commission_bps=2)
        html = _backtest_page_html(payload, result)
        self.assertIn('name="spread"', html)
        self.assertIn('name="commission_bps"', html)
        self.assertIn("point-in-time zone history is not verified", html)


if __name__ == "__main__":
    unittest.main()

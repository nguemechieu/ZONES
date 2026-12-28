import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from src.db.repository.learning_repository import LearningRepository
from src.execution.backtesting import build_backtest_analysis
from src.server.dashboard_server import DashboardServer
from src.server.engine_config import EngineConfig


class HistoricalReplayTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = LearningRepository(str(Path(self.tmp.name) / "replay.db"))
        self.zone = {"id": "h1", "timeframe": "1H", "origin_time": "2026.12.27 10:00:00",
                     "kind": "demand", "lower": 99, "upper": 100, "strength": 2}
        self.payload = {
            "symbol": "TEST", "account": {"account_id": "a"},
            "metadata": {"ingest": {"source": "mt4-websocket"}, "backtest": {
                "observed_timeframes": ["5M"], "observed_zones": False, "exclude_last_candle": True}},
            "zones": [],
            "chart_data": {"5M": [
                {"timestamp": f"2026.12.27 12:{idx*5:02d}:00", "open": o, "high": h, "low": l, "close": c}
                for idx, (o,h,l,c) in enumerate([(100,100.5,99.5,100),(100,110,99.5,105),
                                                (105,106,104,105),(105,106,104,105)])
            ]},
        }

    def observe(self, instant, *, status="observed", zones=None, account="a", timeframes=None):
        zone_set = [dict(self.zone)] if zones is None else zones
        with patch("src.db.repository.learning_repository._observation_clock", return_value=instant):
            self.repo.save_report({
                "symbol": "TEST", "account": {"account_id": account},
                "metadata": {"backtest": {"zone_snapshot_status": status,
                                         "observed_timeframes": ["1H"] if timeframes is None else timeframes}},
                "zones": zone_set})

    def run_replay(self, **overrides):
        options = dict(timeframe="5M", zone_timeframe="1H", broker_utc_offset_minutes=120,
                       max_zone_age_seconds=600,
                       replay_lookup=lambda times: self.repo.zone_observations_before("a", "TEST", times))
        options.update(overrides)
        return build_backtest_analysis(self.payload, **options)

    def test_prior_higher_timeframe_zone_and_costs_are_used(self):
        self.observe("2026-12-27T09:59:00.000000+00:00")
        self.observe("2026-12-27T10:00:00.000000+00:00",
                     zones=[{**self.zone, "strength": 9, "kind": "supply"}])
        result = self.run_replay(spread=.1, slippage=.02, commission_bps=2)
        self.assertEqual(result["status"], "ok")
        first = result["trades"][0]
        self.assertEqual(first["signal_index"], 0)
        self.assertEqual(first["direction"], "long")
        self.assertEqual(first["zone_strength"], "S2")
        self.assertEqual(first["zone_timeframe"], "1H")
        self.assertEqual(first["zone_observed_at"], "2026-12-27T09:59:00.000000+00:00")
        self.assertGreater(first["execution_cost"], 0)
        self.assertFalse(result["data_quality"]["point_in_time_verified"])

    def test_future_zone_is_not_used_and_scope_is_enforced(self):
        self.observe("2026-12-27T09:59:00.000000+00:00", account="other")
        self.observe("2026-12-27T10:00:01.000000+00:00")
        result = self.run_replay()
        self.assertEqual(result["data_quality"]["coverage"]["missing"], 1)
        self.assertEqual(result["status"], "partial_coverage")
        self.assertEqual(result["summary"]["trades"], 1)
        self.assertEqual(result["trades"][0]["signal_index"], 1)
        self.assertEqual(result["trades"][0]["signal_open_utc"], "2026-12-27T10:05:00+00:00")

    def test_empty_and_unavailable_revisions_do_not_fall_back(self):
        self.observe("2026-12-27T09:58:00.000000+00:00")
        self.observe("2026-12-27T09:59:00.000000+00:00", status="empty", zones=[])
        self.observe("2026-12-27T10:04:00.000000+00:00", status="unavailable")
        result = self.run_replay()
        self.assertEqual(result["summary"]["trades"], 0)
        self.assertEqual(result["data_quality"]["coverage"]["empty"], 1)
        self.assertEqual(result["data_quality"]["coverage"]["unavailable"], 1)

    def test_rejects_stale_missing_timeframe_and_future_origin(self):
        self.observe("2026-12-27T09:00:00.000000+00:00")
        self.assertEqual(self.run_replay()["data_quality"]["coverage"]["stale"], 2)
        self.observe("2026-12-27T09:59:00.000000+00:00", timeframes=["5M"])
        self.assertEqual(self.run_replay()["data_quality"]["coverage"]["missing_zone_timeframe"], 2)
        self.observe("2026-12-27T09:59:30.000000+00:00",
                     zones=[{**self.zone, "origin_time": "2026.12.27 12:06:00"}])
        self.assertEqual(self.run_replay()["summary"]["trades"], 0)

    def test_clock_and_data_validation(self):
        self.observe("2026-12-27T09:59:00.000000+00:00")
        self.assertEqual(self.run_replay(broker_utc_offset_minutes=None)["status"], "insufficient_data")
        self.assertEqual(self.run_replay(broker_utc_offset_minutes=999)["status"], "insufficient_data")
        self.assertEqual(self.run_replay(max_zone_age_seconds=0)["status"], "insufficient_data")
        self.assertEqual(self.run_replay(zone_timeframe="1M")["status"], "insufficient_data")
        bars = self.payload["chart_data"]["5M"]
        bars[1]["timestamp"] = "2026.12.27 12:06:00"
        self.assertIn("contiguous", self.run_replay()["data_quality"]["reason"])

    def test_explicit_utc_candles_do_not_require_offset(self):
        for idx, bar in enumerate(self.payload["chart_data"]["5M"]):
            bar["timestamp"] = f"2026-12-27T10:{idx*5:02d}:00Z"
        self.observe("2026-12-27T09:59:00.000000+00:00",
                     zones=[{**self.zone, "origin_time": "2026-12-27T08:00:00Z"}])
        self.assertEqual(self.run_replay(broker_utc_offset_minutes=None)["summary"]["trades"], 1)

    def test_replay_route_is_separate(self):
        self.observe("2026-12-27T09:59:00.000000+00:00")
        server = object.__new__(DashboardServer)
        server.repository, server.config = self.repo, EngineConfig(account_id="a", symbol="TEST")
        server._build_payload = Mock(return_value=self.payload)
        handler = object.__new__(server.create_handler())
        handler._send_json = Mock()
        handler.path = "/api/backtest/replay?timeframe=5M&zone_timeframe=1H&broker_utc_offset_minutes=120"
        handler.do_GET()
        self.assertEqual(handler._send_json.call_args.args[0]["summary"]["trades"], 1)
        handler.path = "/api/backtest/replay?broker_utc_offset_minutes=invalid"
        handler.do_GET()
        self.assertEqual(handler._send_json.call_args.kwargs["status"], 400)


if __name__ == "__main__":
    unittest.main()

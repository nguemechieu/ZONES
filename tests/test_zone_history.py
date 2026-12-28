import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from src.db.repository.learning_repository import LearningRepository
from src.server.bridge import LiveFeedService
from src.server.engine_config import EngineConfig
from src.server.dashboard_server import DashboardServer


class ZoneHistoryTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.db = str(Path(self.directory.name) / "history.sqlite")
        self.repo = LearningRepository(self.db)
        self.service = LiveFeedService(EngineConfig(symbol="EURUSD", account_id="acct-a"), self.repo)

    def report(self, *, account="acct-a", symbol="EURUSD", strength=1, **changes):
        return {
            "account": {"account_id": account},
            "symbol": symbol,
            "created_at": "2001-01-01T00:00:00Z",
            "source": "mt4-websocket",
            "timeframes": {"5M": [
                {"timestamp": "2026.12.27 12:00:00", "open": 1.1, "high": 1.2,
                 "low": 1.0, "close": 1.1},
            ]},
            "zones": [{"id": "a", "kind": "demand", "timeframe": "5M",
                       "lower": 1.01, "upper": 1.05, "strength": strength,
                       "origin_time": "2026.12.27 11:00:00"}],
            **changes,
        }

    def ingest_at(self, instant, payload):
        with patch("src.db.repository.learning_repository._observation_clock", return_value=instant):
            return self.service.ingest_payload(payload)["report"]

    def test_as_of_does_not_leak_later_strength_or_trust_reported_time(self):
        self.ingest_at("2026-12-27T12:00:00.000000+00:00", self.report(strength=1))
        self.ingest_at("2026-12-27T12:05:00.000000+00:00", self.report(strength=4))
        before = self.repo.zone_observation_history("acct-a", "EURUSD", as_of="2026-12-27T11:59:59Z")
        self.assertEqual(before["status"], "no_observations")
        at = self.repo.zone_observation_history("acct-a", "eurusd", as_of="2026-12-27T07:04:00-05:00")
        self.assertEqual(at["observations"][0]["zones"][0]["strength"], 1)
        self.assertEqual(at["observations"][0]["reported_at"], "2001-01-01T00:00:00Z")
        self.assertFalse(at["point_in_time_verified"])
        later = self.repo.zone_observation_history("acct-a", "EURUSD", as_of="2026-12-27T12:05:00Z")
        self.assertEqual(later["observations"][0]["zones"][0]["strength"], 4)

    def test_unavailable_and_explicit_empty_do_not_return_display_fallback(self):
        self.ingest_at("2026-12-27T12:00:00.000000+00:00", self.report())
        empty = self.ingest_at("2026-12-27T12:01:00.000000+00:00", self.report(zones=[]))
        self.assertTrue(empty["zones"])  # Existing display behavior is preserved.
        at = self.repo.zone_observation_history("acct-a", "EURUSD", as_of="2026-12-27T12:01:00Z")
        self.assertEqual(at["observations"][0]["status"], "empty")
        self.assertEqual(at["observations"][0]["zones"], [])
        missing = self.report()
        missing.pop("zones")
        self.ingest_at("2026-12-27T12:02:00.000000+00:00", missing)
        at = self.repo.zone_observation_history("acct-a", "EURUSD", as_of="2026-12-27T12:02:00Z")
        self.assertEqual(at["observations"][0]["status"], "unavailable")
        self.assertEqual(at["observations"][0]["zones"], [])
        self.ingest_at("2026-12-27T12:03:00.000000+00:00", self.report(source="demo"))
        self.assertEqual(self.repo.zone_observation_history("acct-a", "EURUSD")["observations"][0]["status"],
                         "unavailable")

    def test_scopes_survive_repository_restart_and_limits_are_bounded(self):
        self.ingest_at("2026-12-27T12:00:00.000000+00:00", self.report())
        self.ingest_at("2026-12-27T12:01:00.000000+00:00", self.report(account="acct-b"))
        self.ingest_at("2026-12-27T12:02:00.000000+00:00", self.report(symbol="GBPUSD"))
        self.ingest_at("2026-12-27T12:03:00.000000+00:00", self.report(strength=2))
        restarted = LearningRepository(self.db)
        result = restarted.zone_observation_history("acct-a", "EURUSD", limit=5000)
        self.assertEqual(len(result["observations"]), 2)
        self.assertEqual(result["observations"][0]["zones"][0]["strength"], 2)
        self.assertEqual(len(restarted.zone_observation_history("acct-b", "EURUSD")["observations"]), 1)
        self.assertEqual(len(restarted.zone_observation_history("acct-a", "GBPUSD")["observations"]), 1)
        self.assertEqual(len(restarted.zone_observation_history("acct-a", "EURUSD", limit=1)["observations"]), 1)
        with self.assertRaises(ValueError):
            restarted.zone_observation_history("", "EURUSD")

    def test_legacy_rows_not_backfilled_and_unzoned_cutoff_rejected(self):
        legacy = self.service._normalize_payload(self.report())
        legacy["metadata"]["backtest"].pop("zone_snapshot_status")
        self.repo.save_report(legacy)
        self.assertEqual(self.repo.zone_observation_history("acct-a", "EURUSD")["status"], "no_observations")
        with self.assertRaises(ValueError):
            self.repo.zone_observation_history("acct-a", "EURUSD", as_of="2026-12-27T12:00:00")
        with self.assertRaises(ValueError):
            self.repo.zone_observation_history("acct-a", "EURUSD", as_of="invalid")

    def test_journal_and_report_commit_atomically(self):
        with patch("src.db.repository.learning_repository._observation_clock", side_effect=RuntimeError("clock failure")):
            with self.assertRaises(RuntimeError):
                self.service.ingest_payload(self.report())
        self.assertIsNone(self.repo.latest_report(account_id="acct-a", symbol="EURUSD"))
        self.assertIsNone(self.service.latest_report(account_id="acct-a", symbol="EURUSD"))
        self.assertEqual(self.repo.zone_observation_history("acct-a", "EURUSD")["status"], "no_observations")

    def test_history_http_route_validates_cutoff_and_defaults_to_configured_scope(self):
        self.ingest_at("2026-12-27T12:00:00.000000+00:00", self.report())
        server = object.__new__(DashboardServer)
        server.repository = self.repo
        server.config = self.service.config
        handler_class = server.create_handler()
        handler = object.__new__(handler_class)
        handler._send_json = Mock()
        handler.path = "/api/backtest/zone-history?as_of=2026-12-27T12%3A00%3A00Z"
        handler.do_GET()
        result = handler._send_json.call_args.args[0]
        self.assertEqual(result["account_id"], "acct-a")
        self.assertEqual(result["observations"][0]["zones"][0]["strength"], 1)
        handler.path = "/api/backtest/zone-history?as_of=2026-12-27T12%3A00%3A00"
        handler.do_GET()
        self.assertEqual(handler._send_json.call_args.kwargs["status"], 400)


if __name__ == "__main__":
    unittest.main()

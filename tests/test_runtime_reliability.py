"""Regression coverage for the MT4 command lifecycle and model controls."""
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from src.db.repository.learning_repository import LearningRepository
from src.execution.system_state import SignalModelService
from src.server.bridge import LiveFeedService
from src.server.engine_config import EngineConfig


class RuntimeReliabilityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.repository = LearningRepository(str(root / "test.sqlite"))
        self.model = SignalModelService(root / "model.json")
        self.feed = LiveFeedService(
            EngineConfig(account_id="123", symbol="EURUSD"),
            self.repository,
            signal_service=self.model,
        )

    def enqueue(self, kind="market_buy", params=None, account="123", symbol="EURUSD"):
        return self.feed.enqueue_command(
            account_id=account,
            symbol=symbol,
            command_type=kind,
            params={"lot": "0.01"} if params is None else params,
        )

    def test_command_is_claimed_once_and_acknowledgement_updates_history(self):
        command = self.enqueue()
        self.assertIn(command["id"], self.feed.fetch_next_command("123", "EURUSD"))
        self.assertEqual(self.feed.fetch_next_command("123", "EURUSD"), "")
        self.assertEqual(self.feed.command_snapshot("123", "EURUSD")["pending"][0]["status"], "dispatched")
        result = self.feed.record_command_result(
            command_id=command["id"], status="ok", message="ticket=42",
            extras={"account_id": "123"},
        )
        repeat = self.feed.record_command_result(
            command_id=command["id"], status="ok", message="ticket=42",
            extras={"account_id": "123"},
        )
        self.assertEqual(result, repeat)
        snapshot = self.feed.command_snapshot("123", "EURUSD")
        self.assertEqual(snapshot["pending"], [])
        self.assertEqual(len(snapshot["history"]), 1)
        self.assertEqual(snapshot["history"][0]["type"], "market_buy")
        self.assertEqual(snapshot["history"][0]["message"], "ticket=42")

    def test_fifo_and_concurrent_claim(self):
        first = self.enqueue()
        second = self.enqueue()
        self.assertIn(first["id"], self.feed.fetch_next_command("123", "EURUSD"))
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda _: self.feed.fetch_next_command("123", "EURUSD"), range(8)))
        self.assertEqual(sum(bool(result) for result in results), 1)
        self.assertIn(second["id"], next(result for result in results if result))
        self.assertNotEqual(first["id"], second["id"])

    def test_ack_scope_and_conflicts(self):
        command = self.enqueue()
        with self.assertRaises(ValueError):
            self.feed.record_command_result(command_id=command["id"], status="ok", message="")
        self.assertEqual(self.feed.fetch_next_command("other", "EURUSD"), "")
        self.assertIn(command["id"], self.feed.fetch_next_command("123", "EURUSD"))
        with self.assertRaises(ValueError):
            self.feed.record_command_result(
                command_id=command["id"], status="ok", message="", extras={"account_id": "other"}
            )
        self.feed.record_command_result(command_id=command["id"], status="rejected", message="broker")
        with self.assertRaises(ValueError):
            self.feed.record_command_result(command_id=command["id"], status="ok", message="")

    def test_kill_switch_blocks_pending_entries_but_allows_exits(self):
        entry = self.enqueue()
        self.feed.kill_switch.activate("operator")
        with self.assertRaises(PermissionError):
            self.enqueue()
        exit_command = self.enqueue("close_ticket", {"ticket": "42"})
        self.assertIn(exit_command["id"], self.feed.fetch_next_command("123", "EURUSD"))
        self.assertEqual(self.feed.fetch_next_command("123", "EURUSD"), "")
        self.feed.kill_switch.clear()
        self.assertIn(entry["id"], self.feed.fetch_next_command("123", "EURUSD"))

    def test_invalid_parameters_never_reach_wire(self):
        for kind, params in [
            ("market_buy", {"lot": "nan"}),
            ("market_buy", {"lot": "inf"}),
            ("market_buy", {"lot": "0"}),
            ("market_buy", {"lot": "0.01", "comment": "x|lot=99"}),
            ("buy_limit", {"lot": "0.01"}),
            ("close_ticket", {"ticket": "4.5"}),
            ("unknown", {}),
        ]:
            with self.subTest(kind=kind, params=params), self.assertRaises(ValueError):
                self.enqueue(kind, params)
        self.assertEqual(self.feed.fetch_next_command("123", "EURUSD"), "")

    def test_signal_model_training_uses_actual_repository(self):
        self.assertEqual(self.model.status()["status"], "warming_up")
        self.repository.record_feedback(
            created_at="", symbol="EURUSD", timeframe="5M",
            setup_direction="long", outcome="win", pnl=1.0,
        )
        result = self.model.train_from_repository(self.repository, min_feedback_samples=1)
        self.assertEqual(result["status"], "trained")
        self.assertEqual(result["sample_count"], 1)
        self.assertEqual(self.model.status()["status"], "trained")


if __name__ == "__main__":
    unittest.main()

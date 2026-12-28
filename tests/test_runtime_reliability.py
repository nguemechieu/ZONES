"""Regression coverage for the MT4 command lifecycle and model controls."""
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from unittest.mock import patch, Mock
import io
import json
from urllib.parse import parse_qs, urlsplit
from src.server.dashboard_server import DashboardServer
from src.server.server import Server

from src.execution.security import local_command_http_request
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

    def enqueue(self, kind="market_buy", params=None, account="123", symbol="EURUSD", request_key=None):
        return self.feed.enqueue_command(
            account_id=account,
            symbol=symbol,
            command_type=kind,
            params={"lot": "0.01"} if params is None else params,
            request_key=request_key,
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
        with self.assertRaises(ValueError):
            self.feed.record_command_result(command_id=command["id"], status="rejected", message="broker")
        self.feed.record_command_result(command_id=command["id"], status="rejected", message="broker",
                                        extras={"account_id": "123", "symbol": "EURUSD"})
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

    def restart_feed(self):
        return LiveFeedService(
            EngineConfig(account_id="123", symbol="EURUSD"),
            LearningRepository(str(self.repository.db_path)),
            signal_service=self.model,
        )

    def test_restart_fences_old_runtime_and_never_replays_outstanding_commands(self):
        dispatched = self.enqueue()
        self.assertIn(dispatched["id"], self.feed.fetch_next_command("123", "EURUSD"))
        unclaimed = self.enqueue()
        new_feed = self.restart_feed()
        snapshot = new_feed.command_snapshot("123", "EURUSD")
        states = {command["id"]: command["status"] for command in snapshot["pending"]}
        self.assertEqual(states, {dispatched["id"]: "dispatched", unclaimed["id"]: "review_required"})
        self.assertEqual(new_feed.fetch_next_command("123", "EURUSD"), "")
        self.assertEqual(self.feed.fetch_next_command("123", "EURUSD"), "")
        with self.assertRaises(RuntimeError):
            self.enqueue()

        result = new_feed.record_command_result(
            command_id=dispatched["id"], status="ok", message="ticket=777",
            extras={"account_id": "123", "symbol": "EURUSD"},
        )
        # A later process can reconcile a previously dispatched command without a repeat trade.
        again = self.restart_feed()
        self.assertEqual(again.record_command_result(
            command_id=dispatched["id"], status="ok", message="ticket=777",
            extras={"account_id": "123", "symbol": "EURUSD"},
        ), result)
        self.assertEqual(len(again.command_snapshot("123", "EURUSD")["history"]), 1)
        self.assertEqual(again.fetch_next_command("123", "EURUSD"), "")

    def test_discard_is_scoped_idempotent_and_never_touches_dispatched_orders(self):
        dispatched = self.enqueue()
        self.feed.fetch_next_command("123", "EURUSD")
        pending = self.enqueue()
        other = self.restart_feed()
        with self.assertRaises(ValueError):
            other.cancel_unclaimed_command(pending["id"], "other", "EURUSD")
        with self.assertRaises(ValueError):
            other.cancel_unclaimed_command(dispatched["id"], "123", "EURUSD")
        result = other.cancel_unclaimed_command(pending["id"], "123", "EURUSD")
        self.assertEqual(result["status"], "cancelled")
        self.assertEqual(other.cancel_unclaimed_command(pending["id"], "123", "EURUSD"), result)
        outstanding = other.command_snapshot("123", "EURUSD")
        self.assertEqual([item["id"] for item in outstanding["pending"]], [dispatched["id"]])
        self.assertEqual(len(outstanding["history"]), 1)
        self.assertEqual(other.fetch_next_command("123", "EURUSD"), "")

    def test_independent_repository_instances_claim_only_once(self):
        command = self.enqueue()
        other = LearningRepository(str(self.repository.db_path))
        session = self.feed._command_session
        def claim(repository):
            return repository.claim_queued_command(
                session_id=session, account_id="123", symbol="EURUSD", allows=lambda _: True
            )
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(claim, [self.repository, other]))
        self.assertEqual(sum(result is not None for result in results), 1)
        self.assertEqual(next(result for result in results if result)["id"], command["id"])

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

    def test_concurrent_duplicate_key_and_restart_never_dispatch_twice(self):
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda _: self.enqueue(request_key="same-form"), range(8)))
        self.assertEqual(len({row["id"] for row in results}), 1)
        command_id = results[0]["id"]
        with self.assertRaises(ValueError):
            self.enqueue(params={"lot": ".03"}, request_key="same-form")
        self.assertIn(command_id, self.feed.fetch_next_command("123", "EURUSD"))
        self.assertEqual(self.feed.fetch_next_command("123", "EURUSD"), "")
        restarted = self.restart_feed()
        repeat = restarted.enqueue_command(account_id="123", symbol="EURUSD", command_type="market_buy",
                                          params={"lot": "0.01"}, request_key="same-form")
        self.assertEqual(repeat["id"], command_id)
        self.assertEqual(repeat["status"], "dispatched")
        self.assertEqual(restarted.fetch_next_command("123", "EURUSD"), "")

    def test_close_all_is_symbol_scoped_and_modifications_require_explicit_stops(self):
        with self.assertRaises(ValueError):
            self.enqueue("close_all", {"filter_symbol": "GBPUSD"})
        command = self.enqueue("close_all", {})
        self.assertEqual(command["params"]["filter_symbol"], "EURUSD")
        self.assertIn("filter_symbol=EURUSD", self.feed.fetch_next_command("123", "EURUSD"))
        for params in ({"ticket": "1"}, {"ticket": "1", "sl": "1.1"},
                       {"ticket": "1", "sl": "-1", "tp": "0"}):
            with self.assertRaises(ValueError):
                self.enqueue("modify_ticket", params)
        modify = self.enqueue("modify_ticket", {"ticket": "1", "sl": "0", "tp": "0"})
        self.feed.kill_switch.activate("operator")
        with self.assertRaises(PermissionError):
            self.enqueue("modify_ticket", {"ticket": "1", "sl": "0", "tp": "0"})
        self.assertEqual(self.feed.fetch_next_command("123", "EURUSD"), "")
        self.feed.kill_switch.clear()
        self.assertIn(modify["id"], self.feed.fetch_next_command("123", "EURUSD"))

    def test_activation_serializes_with_claim(self):
        self.enqueue()
        entered, release, activated = Event(), Event(), Event()
        original = self.repository.claim_queued_command
        def paused(**kwargs):
            entered.set()
            self.assertTrue(release.wait(5))
            return original(**kwargs)
        def activate():
            self.feed.kill_switch.activate("stop")
            activated.set()
        with patch.object(self.repository, "claim_queued_command", side_effect=paused):
            with ThreadPoolExecutor(max_workers=2) as pool:
                claim = pool.submit(self.feed.fetch_next_command, "123", "EURUSD")
                self.assertTrue(entered.wait(5))
                activation = pool.submit(activate)
                try:
                    self.assertFalse(activated.wait(.1))
                finally:
                    release.set()
                self.assertTrue(claim.result(timeout=5))
                activation.result(timeout=5)
        self.assertTrue(self.feed.kill_switch.is_active())

    def test_queue_display_fifo_and_local_http_origin_guard(self):
        first, second = self.enqueue(), self.enqueue()
        self.assertEqual([row["id"] for row in self.feed.command_snapshot("123", "EURUSD")["pending"]],
                         [first["id"], second["id"]])
        self.assertTrue(local_command_http_request({"Host": "127.0.0.1:8787", "Origin": "http://127.0.0.1:8787"}, ("127.0.0.1", 40000)))
        self.assertFalse(local_command_http_request({"Host": "127.0.0.1:8787", "Origin": "https://evil.test"}, ("127.0.0.1", 40000)))
        self.assertFalse(local_command_http_request({"Host": "evil.test"}, ("127.0.0.1", 40000)))
        self.assertFalse(local_command_http_request({"Host": "localhost:8787", "Sec-Fetch-Site": "cross-site"}, ("127.0.0.1", 40000)))

    def test_remote_peer_cannot_forge_local_host_header(self):
        self.assertFalse(local_command_http_request({"Host": "localhost:8787"}, ("192.0.2.12", 42000)))
        self.assertTrue(local_command_http_request({"Host": "[::1]:8787"}, ("::1", 42000, 0, 0)))
        self.assertFalse(local_command_http_request({"Host": "localhost:8787"}, None))

    def test_signed_receipt_is_single_use_across_repository_restart(self):
        self.assertTrue(self.repository.claim_signed_bridge_receipt("signature", 100, 90))
        restarted = LearningRepository(str(self.repository.db_path))
        self.assertFalse(restarted.claim_signed_bridge_receipt("signature", 100, 95))
        self.assertFalse(restarted.claim_signed_bridge_receipt("signature", 100, 101))
        self.assertTrue(restarted.claim_signed_bridge_receipt("fresh", 120, 101))

    def test_native_mixed_case_symbol_and_acknowledgement_scope(self):
        command = self.enqueue("close_all", {}, symbol="EURUSDm")
        wire = self.feed.fetch_next_command("123", "EURUSDm")
        self.assertIn("symbol=EURUSDm", wire)
        self.assertIn("filter_symbol=EURUSDm", wire)
        with self.assertRaises(ValueError):
            self.feed.record_command_result(command_id=command["id"], status="ok", message="closed=1",
                                            extras={"account_id": "123", "symbol": "GBPUSDm"})
        result = self.feed.record_command_result(command_id=command["id"], status="ok", message="closed=1",
                                            extras={"account_id": "123", "symbol": "EURUSDm"})
        self.assertEqual(result["extras"]["acknowledgement_scope"], "account_symbol")
        legacy = self.enqueue()
        self.feed.fetch_next_command("123", "EURUSD")
        result = self.feed.record_command_result(command_id=legacy["id"], status="ok", message="done",
                                                extras={"account_id": "123"})
        self.assertEqual(result["extras"]["acknowledgement_scope"], "legacy_account_only")

    def test_old_dispatches_do_not_hide_new_queued_work(self):
        for _ in range(51):
            self.enqueue()
            self.feed.fetch_next_command("123", "EURUSD")
        new = self.enqueue()
        snapshot = self.feed.command_snapshot("123", "EURUSD")
        self.assertIn(new["id"], [row["id"] for row in snapshot["pending"]])
        self.assertEqual(len(snapshot["pending"]), 51)

    def test_browser_cancelled_retry_reports_actual_state_and_remote_is_blocked(self):
        cmd = self.enqueue(request_key="retry-form")
        self.feed.cancel_unclaimed_command(cmd["id"], "123", "EURUSD")
        server = object.__new__(DashboardServer)
        server.feed_service = self.feed
        handler = object.__new__(server.create_handler())
        handler.path = "/api/commands"
        handler.headers = {"Host": "localhost:8787"}
        handler.client_address = ("127.0.0.1", 42000)
        handler._send_json = Mock()
        handler._redirect = Mock()
        handler._read_form = Mock(return_value={"account_id": ["123"], "symbol": ["EURUSD"],
                             "command_type": ["market_buy"], "lot": ["0.01"], "idempotency_key": ["retry-form"]})
        handler.do_POST()
        redirect = handler._redirect.call_args.args[0]
        self.assertEqual(parse_qs(urlsplit(redirect).query)["message"], ["Command state: cancelled"])
        handler.client_address = ("192.0.2.10", 42000)
        handler.do_POST()
        self.assertEqual(handler._send_json.call_args.kwargs["status"], 403)

    def test_legacy_halted_modification_returns_structured_error(self):
        self.feed.kill_switch.activate("halt")
        server = object.__new__(Server)
        server.feed_service = self.feed
        handler = object.__new__(server.create_handler())
        handler.path = "/api/commands"
        body = json.dumps({"account_id": "123", "symbol": "EURUSD", "command_type": "modify_ticket",
                           "params": {"ticket": "1", "sl": "0", "tp": "0"}}).encode()
        handler.headers = {"Host": "localhost:8787", "Content-Length": str(len(body))}
        handler.client_address = ("127.0.0.1", 42000)
        handler.rfile = io.BytesIO(body)
        handler._send_json = Mock()
        with patch.dict("os.environ", {"ZONES_API_KEY": ""}):
            handler.do_POST()
        self.assertEqual(handler._send_json.call_args.args[0]["status"], "blocked")
        self.assertEqual(handler._send_json.call_args.kwargs["status"], 403)

    def test_late_ack_after_process_restart_does_not_claim_new_trade(self):
        command = self.enqueue("close_all", {})
        self.assertIn(command["id"], self.feed.fetch_next_command("123", "EURUSD"))
        new = self.restart_feed()
        receipt = new.record_command_result(command_id=command["id"], status="ok", message="closed=1",
                                            extras={"account_id": "123", "symbol": "EURUSD"})
        again = self.restart_feed()
        self.assertEqual(again.record_command_result(command_id=command["id"], status="ok", message="closed=1",
                                                    extras={"account_id": "123", "symbol": "EURUSD"}), receipt)
        self.assertEqual(again.fetch_next_command("123", "EURUSD"), "")
        self.assertEqual(len(again.command_snapshot("123", "EURUSD")["history"]), 1)


if __name__ == "__main__":
    unittest.main()

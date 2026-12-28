import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch, AsyncMock

from src.db.repository.learning_repository import LearningRepository
from src.execution.audit import AuditLogger
from src.execution.security import SignatureError, sign_payload
from src.server.bridge import LiveFeedService
from src.server.engine_config import EngineConfig

try:
    from src.server.websocket_bridge import WebSocketBridgeServer
except ModuleNotFoundError as exc:
    if exc.name not in {"websockets", "prometheus_client"}:
        raise
    WebSocketBridgeServer = None


@unittest.skipIf(WebSocketBridgeServer is None, "WebSocket runtime dependencies not installed")
class WebSocketCommandTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        self.feed = LiveFeedService(EngineConfig(account_id="123"), LearningRepository(str(root / "db.sqlite")))
        self.bridge = WebSocketBridgeServer(
            self.feed, {}, self.feed.kill_switch, AuditLogger(str(root / "audit.jsonl"))
        )

    def test_ack_completes_the_shared_queue(self):
        command = self.feed.enqueue_command(
            account_id="123", symbol="EURUSD", command_type="alert", params={"message": "test"}
        )
        fetch = self.bridge.process_payload({"action": "fetch_command", "account_id": "123", "symbol": "EURUSD"})
        self.assertIn(command["id"], fetch["command"])
        ack = self.bridge.process_payload(
            {"action": "command_ack", "id": command["id"], "account_id": "123", "status": "ok", "message": "done"}
        )
        self.assertEqual(ack["status"], "ok")
        self.assertEqual(self.feed.command_snapshot("123", "EURUSD")["pending"], [])
        self.assertEqual(self.feed.command_snapshot("123", "EURUSD")["history"][0]["id"], command["id"])

    def test_invalid_signed_envelope_does_not_fall_back_to_plain_localhost(self):
        local = SimpleNamespace(remote_address=("127.0.0.1", 10000))
        remote = SimpleNamespace(remote_address=("192.0.2.5", 10000))
        with patch.dict(os.environ, {"ZONES_HMAC_SECRET": "test-only-secret"}):
            plain = {"action": "health"}
            self.assertEqual(self.bridge._extract_payload(plain, local), plain)
            signed = sign_payload(plain)
            self.assertEqual(self.bridge._extract_payload(signed, remote), plain)
            signed["signature"] = "invalid"
            signed["action"] = "health"
            with self.assertRaises(SignatureError):
                self.bridge._extract_payload(signed, local)
            with self.assertRaises(SignatureError):
                self.bridge._extract_payload(plain, remote)

    def test_unsigned_operator_actions_are_rejected_but_signed_actions_work(self):
        local = SimpleNamespace(remote_address=("127.0.0.1", 10000))
        with patch.dict(os.environ, {"ZONES_HMAC_SECRET": "test-only-secret"}):
            for action in ("queue_command", "kill_switch_on", "kill_switch_off"):
                plain = {"action": action}
                with self.assertRaises(SignatureError):
                    self.bridge._extract_payload(plain, local)
                self.assertEqual(self.bridge._extract_payload(sign_payload(plain), local), plain)
            self.assertEqual(self.bridge._extract_payload({"action": "fetch_command"}, local),
                             {"action": "fetch_command"})

    def test_websocket_listener_rejects_browser_origins(self):
        import asyncio
        with patch("src.server.websocket_bridge.websockets.serve", new_callable=AsyncMock) as serve:
            asyncio.run(self.bridge.start())
            self.assertEqual(serve.call_args.kwargs["origins"], [None])

    def test_signed_kill_switch_off_cannot_be_replayed(self):
        local = SimpleNamespace(remote_address=("127.0.0.1", 10000))
        with patch.dict(os.environ, {"ZONES_HMAC_SECRET": "test-only-secret"}):
            envelope = sign_payload({"action": "kill_switch_off"})
            self.bridge.process_payload(self.bridge._extract_payload(envelope, local))
            self.feed.kill_switch.activate("operator")
            with self.assertRaises(SignatureError):
                self.bridge._extract_payload(envelope, local)
            self.assertTrue(self.feed.kill_switch.is_active())


if __name__ == "__main__":
    unittest.main()

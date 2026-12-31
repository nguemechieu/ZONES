import unittest
from unittest.mock import patch

from src.execution.metrics import start_metrics_server


class MetricsServerTests(unittest.TestCase):
    def test_metrics_listener_is_loopback_only(self):
        with patch("src.execution.metrics.start_http_server") as start:
            start_metrics_server(9108)
        start.assert_called_once_with(9108, addr="127.0.0.1")

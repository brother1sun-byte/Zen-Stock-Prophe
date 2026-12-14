"""The ABC-only Web process should not import the outbound research transport."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from backend import research_http


class ResearchHttpTests(unittest.TestCase):
    def test_local_startup_leaves_requests_unloaded(self):
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as directory:
            env = {**os.environ, "ZEN_DB_PATH": str(Path(directory) / "probe.sqlite")}
            result = subprocess.run(
                [sys.executable, "-B", "-c",
                 "import sys; from backend import server; "
                 "assert 'requests' not in sys.modules; "
                 "assert any(route.path == '/api/daytrade/plan' for route in server.app.routes)"],
                cwd=root, env=env, capture_output=True, text=True, timeout=30,
            )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_transport_preserves_get_post_and_exception_types(self):
        import requests
        with patch.object(requests, "get", return_value="read") as get:
            self.assertEqual(research_http.get("https://example.invalid", timeout=3), "read")
            get.assert_called_once_with("https://example.invalid", timeout=3)
        with patch.object(requests, "post", side_effect=requests.ConnectionError("offline")):
            with self.assertRaises(research_http.RequestException):
                research_http.post("https://example.invalid")
        self.assertIs(research_http.HTTPError, requests.HTTPError)

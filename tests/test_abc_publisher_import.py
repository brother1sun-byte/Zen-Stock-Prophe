"""Keep HTTP-only dependencies out of the file publisher process."""
from pathlib import Path
import subprocess
import sys
import unittest


class PublisherIsolationTests(unittest.TestCase):
    def test_local_publisher_does_not_load_http_stack(self):
        script = """
import sys
from backend import abc_publish
from backend.abc_daily_plan import _load_runtime
assert callable(abc_publish.read_source)
assert callable(_load_runtime())
assert not any(name.split('.')[0] in {'fastapi', 'starlette', 'pydantic'}
               for name in sys.modules)
"""
        root = Path(__file__).resolve().parents[1]
        result = subprocess.run([sys.executable, "-B", "-c", script], cwd=root,
                                capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_both_web_route_names_are_preserved(self):
        from backend.server import app
        for path in ("/api/abc/daily-plan", "/api/daytrade/plan"):
            routes = [route for route in app.routes if getattr(route, "path", None) == path]
            self.assertEqual(len(routes), 1, path)
            self.assertIn("GET", routes[0].methods)

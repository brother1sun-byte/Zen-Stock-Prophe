"""Check the latency/memory trade-off does not relax the publication boundary."""
import concurrent.futures
import json
import subprocess
import sys
import threading
import unittest
from unittest.mock import patch

from backend import abc_daily_plan as abc


class ABCWebMemoryTest(unittest.TestCase):
    def test_health_and_unconfigured_plan_do_not_load_analysis_dependencies(self):
        probe = """
import json, sys
from backend import server
assert server.get_health()['liveOrdersEnabled'] is False
assert server.get_daytrade_plan()
print(json.dumps(sorted({n for n in ('numpy', 'pandas', 'yfinance', 'advanced_analysis', 'daytrade_analysis') if n in sys.modules})))
"""
        import os
        env = {k: v for k, v in os.environ.items() if k != "ZEN_ABC_HANDOFF_FILE"}
        result = subprocess.run(
            [sys.executable, "-B", "-c", probe], env=env, text=True,
            capture_output=True, check=True, timeout=20,
        )
        self.assertEqual(json.loads(result.stdout.splitlines()[-1]), [])

    def test_waiting_readers_use_same_thread_and_reenter_after_exception(self):
        first_entered = threading.Event()
        second_attempted = threading.Event()
        second_entered = threading.Event()
        release = threading.Event()
        entries = 0
        threads = []

        def read():
            nonlocal entries
            entries += 1
            threads.append(threading.get_ident())
            if entries == 1:
                first_entered.set()
                if not release.wait(5):
                    raise AssertionError("test reader not released")
                raise RuntimeError("simulated unexpected failure")
            second_entered.set()
            return "fresh independent read"

        def second_read():
            second_attempted.set()
            return abc.abc_daily_plan()

        with patch.object(abc, "_abc_daily_plan", side_effect=read):
            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as workers:
                first = workers.submit(abc.abc_daily_plan)
                try:
                    self.assertTrue(first_entered.wait(5))
                    second = workers.submit(second_read)
                    self.assertTrue(second_attempted.wait(5))
                    self.assertFalse(second_entered.wait(0.05))
                finally:
                    release.set()
                with self.assertRaisesRegex(RuntimeError, "unexpected failure"):
                    first.result(5)
                self.assertEqual(second.result(5), "fresh independent read")
        self.assertEqual(entries, 2)
        self.assertEqual(len(set(threads)), 1)

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from backend import abc_daily_plan as abc


class PublisherPreloadTests(unittest.TestCase):
    def test_linux_opt_in_preloads_after_recording_and_before_acquiring(self):
        events = []
        with TemporaryDirectory() as root:
            path = Path(root).resolve() / "handoff.json"
            with (
                patch.object(abc.sys, "platform", "linux"),
                patch.object(abc, "_record_state", side_effect=lambda *a: events.append("record")),
                patch.object(abc, "_load_runtime", side_effect=lambda: events.append("load")),
                patch.object(abc, "_reclaim_after_large_read", side_effect=lambda: events.append("trim")),
                patch.object(abc, "_publish", side_effect=lambda *a: events.append("publish")),
            ):
                def acquire():
                    events.append("acquire")
                    return b"{}", {}
                abc.acquire_and_publish(acquire, destination=path, _prepare_runtime=True)
        self.assertEqual(events, ["record", "load", "trim", "acquire", "publish"])

    def test_preload_failure_does_not_mask_acquisition_missing_state(self):
        with TemporaryDirectory() as root:
            path = Path(root).resolve() / "handoff.json"
            with (
                patch.object(abc.sys, "platform", "linux"),
                patch.object(abc, "_load_runtime", side_effect=ValueError("bad runtime")),
                patch.object(abc, "_reclaim_after_large_read") as reclaim,
                patch.object(abc, "_record_state") as record,
            ):
                def acquire():
                    raise FileNotFoundError("missing fixture")
                with self.assertRaises(FileNotFoundError):
                    abc.acquire_and_publish(acquire, destination=path, _prepare_runtime=True)
        reclaim.assert_not_called()
        self.assertEqual(record.call_args.args[1]["status"], "missing")
        self.assertEqual(record.call_args.args[1]["reason"], "retained_original_missing")

    def test_other_platform_or_no_opt_in_keeps_original_acquisition_path(self):
        cases = [("linux", False), ("win32", True)]
        with TemporaryDirectory() as root:
            for name, opt_in in cases:
                with self.subTest(name=name, opt_in=opt_in):
                    path = Path(root).resolve() / f"{name}.json"
                    with (
                        patch.object(abc.sys, "platform", name),
                        patch.object(abc, "_load_runtime") as preloader,
                        patch.object(abc, "_publish", return_value={"verified": True}),
                    ):
                        actual = abc.acquire_and_publish(lambda: (b"{}", {}), destination=path,
                                                         _prepare_runtime=opt_in)
                    self.assertEqual(actual, {"verified": True})
                    preloader.assert_not_called()

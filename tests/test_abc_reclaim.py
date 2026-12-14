"""Allocator reclamation is optional and cannot supersede publication checks."""
import json
import os
import unittest
from unittest.mock import patch

from backend import abc_daily_plan as abc


class ABCReclaimTest(unittest.TestCase):
    def _request(self, size, *, compose_error=None, changed=False):
        state = {"generation": "old", "publishedAt": "2026-01-12T00:00:00+00:00"}
        later = {**state, "generation": "changed"} if changed else state
        plan = {"plan": {"definition": {}}}
        phases = []
        def during_compose(*_):
            phases.append("compose")
            if compose_error:
                raise compose_error
            return "2026-01-12T00:00:00+00:00", plan
        with (patch.dict(os.environ, {"ZEN_ABC_HANDOFF_FILE": "/synthetic", "ZEN_ABC_DATA_SCOPE": "SYNTHETIC"}),
              patch.object(abc, "_local_target"),
              patch.object(abc, "_publication", side_effect=[state, later]) as check,
              patch.object(abc, "_read_handoff", side_effect=lambda *_: (b"{}", {}, {"artifact": bytes(size)})),
              patch.object(abc, "_load_runtime"),
              patch.object(abc, "_compose_native", side_effect=during_compose),
              patch.object(abc, "_freshness", return_value={}),
              patch.object(abc, "_reclaim_after_large_read", side_effect=lambda: phases.append("trim"))):
            reply = abc.abc_daily_plan()
            return reply.status_code, json.loads(reply.body), check.call_count, phases

    def test_small_input_does_not_trim(self):
        self.assertEqual(self._request(32)[::2], (200, 2))
        self.assertEqual(self._request(32)[3], ["compose"])

    def test_large_input_releases_around_compose_and_checks_publication(self):
        size = 8 * 1024 * 1024
        self.assertEqual(self._request(size)[::2], (200, 2))
        self.assertEqual(self._request(size)[3], ["trim", "compose", "trim"])
        status, body, checks, reclaims = self._request(size, changed=True)
        self.assertEqual((status, body["reason"], checks, reclaims),
                         (503, "publication_mismatch", 2, ["trim", "compose", "trim"]))

    def test_large_failed_compose_keeps_503_and_reclaims(self):
        status, body, checks, reclaims = self._request(8 * 1024 * 1024, compose_error=ValueError)
        self.assertEqual((status, body["reason"], checks, reclaims),
                         (503, "handoff_invalid", 1, ["trim", "compose", "trim"]))

    def test_absent_or_unavailable_allocator_is_a_noop(self):
        with patch.object(abc, "_allocator_trim", return_value=None):
            self.assertIsNone(abc._reclaim_after_large_read())
        with patch.object(abc, "_allocator_trim", return_value=lambda _: self._raise()):
            self.assertIsNone(abc._reclaim_after_large_read())

    @staticmethod
    def _raise():
        raise OSError("optional diagnostics")

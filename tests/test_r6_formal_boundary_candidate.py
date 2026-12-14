import hashlib
import json
import unittest
from datetime import date

from tools.r6_formal_boundary_candidate import CALENDAR_VALIDATION, READY_FUNCTION, build_candidate


class FormalCalendarGuard(unittest.TestCase):
    def setUp(self):
        self.ns = {"date": date, "json": json, "digest": lambda raw: hashlib.sha256(raw).hexdigest().upper()}
        exec(CALENDAR_VALIDATION + "\n" + READY_FUNCTION, self.ns)
        self.bind = self.ns["calendar_binding"]
        self.validate = self.ns["validate_calendar_bytes"]
        self.ready = self.ns["require_candidate_ready"]
        self.raw = b'{"2026":{"complete":true,"holidays":{"2026-01-01":"Fixture"}}}'

    def pin(self, data):
        return {"schema": "ZEN_JPX_TRADING_CALENDAR_BINDING_V1", "file": "FORMAL_CALENDAR_DATA.json",
                "years": [2026], "bytes": len(data), "sha256": self.ns["digest"](data),
                "publisher": "SYNTHETIC FIXTURE", "releaseId": "TEST ONLY"}

    def test_matching_pinned_bytes_return_same_immutable_value(self):
        self.assertIs(self.validate(self.raw, self.bind({"captureCalendarDataBinding": self.pin(self.raw)})),
                      self.raw)

    def test_unbound_candidate_fails_closed(self):
        with self.assertRaisesRegex(ValueError, "required"):
            self.bind({"captureCalendarDataBinding": None})

    def test_bound_pin_does_not_override_run_ready(self):
        for m in ({}, {"runReady": False}, {"runReady": 1}, {"runReady": "true"}):
            with self.subTest(m=m), self.assertRaisesRegex(ValueError, "not approved"):
                self.ready({**m, "captureCalendarDataBinding": self.pin(self.raw)})
        self.assertIsNone(self.ready({"runReady": True}))

    def test_alternate_path_unknown_year_and_bad_digest_rejected(self):
        for change in ({"file": "../FORMAL_CALENDAR_DATA.json"}, {"years": [2027]},
                       {"sha256": "g" * 64}, {"bytes": 65537}, {"publisher": ""}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.bind({"captureCalendarDataBinding": {**self.pin(self.raw), **change}})

    def test_incomplete_duplicate_nonfinite_and_wrong_year_rejected(self):
        for raw in (b'{"2026":{"complete":false,"holidays":{}}}',
                    b'{"2026":{"complete":true,"complete":true,"holidays":{}}}',
                    b'{"2026":{"complete":NaN,"holidays":{}}}',
                    self.raw.replace(b"2026-01", b"2027-01")):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                self.validate(raw, self.pin(raw))

    def test_modified_and_mutable_data_rejected(self):
        for bad in (self.raw.replace(b"Fixture", b"Changed"), bytearray(self.raw)):
            with self.subTest(data=bad), self.assertRaises(ValueError):
                self.validate(bad, self.pin(self.raw))

    def test_unknown_original_zip_rejected_before_parsing(self):
        with self.assertRaisesRegex(ValueError, "original R6 ZIP"):
            build_candidate(b"not the independently pinned ZIP", {})

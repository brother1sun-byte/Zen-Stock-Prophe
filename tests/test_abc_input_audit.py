import json
import unittest
from pathlib import Path

from tools.abc_input_audit import EXTERNAL, LOCAL, SCOPE, audit_package


class AbcInputAudit(unittest.TestCase):
    def setUp(self):
        self.source = Path("unused")
        self.roles = sorted(LOCAL | EXTERNAL)
        self.request = {"bindings": [{"role": r, "inputRefs": [r + "-in"], "outputRefs": [r + "-out"]}
                                     for r in self.roles]}
        self.bytes = {r + "-in": b"inputs" for r in self.roles}
        self.bytes.update({r + "-out": b"original" for r in EXTERNAL})

    def read(self, _):
        return json.dumps(self.request).encode("ascii"), self.bytes

    def compose(self, _, __, held):
        held.update({r + "-out": b"computed" for r in LOCAL})
        return "synthetic", {"plan": {"state": "PENDING"}, "ordersAuthorized": False,
                             "producerFacts": [{"role": r} for r in self.roles]}

    def test_exact_replay_never_attests_publishers(self):
        out = audit_package(self.source, read_source=self.read, compose=self.compose)
        self.assertEqual(out["scope"], SCOPE)
        self.assertFalse(out["productAccepted"])
        self.assertFalse(out["ordersAuthorized"])
        self.assertTrue(out["repeatedExact"])
        self.assertEqual(sum(x["mode"].startswith("DERIVED") for x in out["roles"]), 3)
        self.assertFalse(any(x["publisherAuthenticated"] for x in out["roles"]))
        self.assertTrue(all(r + "-out" not in self.bytes for r in LOCAL))

    def test_rejects_replacing_a_retained_output(self):
        def altered(raw, req, held):
            d = self.compose(raw, req, held)
            held["news-out"] = b"substituted"
            return d
        with self.assertRaisesRegex(ValueError, "only"):
            audit_package(self.source, read_source=self.read, compose=altered)

    def test_rejects_nondeterministic_producer(self):
        counter = 0
        def flaky(raw, req, held):
            nonlocal counter
            counter += 1
            d = self.compose(raw, req, held)
            held["portfolio-out"] = bytes([counter])
            return d
        with self.assertRaisesRegex(ValueError, "reproducible"):
            audit_package(self.source, read_source=self.read, compose=flaky)

import base64
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from backend.abc_daily_plan import (
    HANDOFF_CHUNK, HANDOFF_OBJECTS, HANDOFF_PREFIX, HANDOFF_REQUEST,
    MissingInput, PublicationUnavailable, _read_handoff,
)

GEN = "1" * 32


def wire(data, desc=None):
    if desc is None:
        desc = [{"id": key, "bytes": len(value), "sha256": hashlib.sha256(value).hexdigest()}
                for key, value in data]
    req = {"nested": {"quoted": '}"\\x', "list": [1, {"x": "]"}]}, "artifacts": desc}
    req_raw = json.dumps(req, ensure_ascii=False).encode("utf-8")
    items = b",".join(json.dumps(key).encode("ascii") + b':"' + base64.b64encode(value) + b'"'
                      for key, value in data)
    return (HANDOFF_PREFIX + GEN.encode() + HANDOFF_REQUEST + b"\n" + req_raw + b" "
            + HANDOFF_OBJECTS + items + b"}}"), req_raw


class StreamHandoffTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.target = Path(tmp.name) / "handoff.json"

    def read(self, raw, *, digest=None, generation=GEN):
        self.target.write_bytes(raw)
        return _read_handoff(self.target, {"generation": generation,
                                          "sha256": digest or hashlib.sha256(raw).hexdigest()})

    def test_chunk_roundtrip_whitespace_utf8_escaped_key_and_empty_value(self):
        data = [('quoted"カ\\', b"z" * (HANDOFF_CHUNK * 3 // 4 + 1)), ("empty", b"")]
        raw, req = wire(data)
        got, _, objects = self.read(raw)
        self.assertEqual(got, req)
        self.assertEqual(objects, dict(data))

    def test_rejects_mismatching_state_hash(self):
        raw, _ = wire([("a", b"x")])
        with self.assertRaisesRegex(PublicationUnavailable, "publication_mismatch"):
            self.read(raw, digest="0" * 64)

    def test_rejects_other_generation(self):
        raw, _ = wire([("a", b"x")])
        with self.assertRaisesRegex(ValueError, "framing"):
            self.read(raw, generation="2" * 32)

    def test_rejects_duplicate_key(self):
        raw, _ = wire([("a", b"x"), ("a", b"x")],
                      [{"id": "a", "bytes": 1, "sha256": "0" * 64}])
        with self.assertRaisesRegex(ValueError, "duplicate retained"):
            self.read(raw)

    def test_rejects_missing_object(self):
        raw, _ = wire([], [{"id": "a", "bytes": 1, "sha256": "0" * 64}])
        with self.assertRaisesRegex(MissingInput, "retained_original_missing"):
            self.read(raw)

    def test_rejects_data_trailing_object(self):
        raw, _ = wire([("a", b"x")])
        with self.assertRaisesRegex(PublicationUnavailable, "publication_mismatch"):
            self.read(raw + b"{}")

    def test_rejects_malformed_base64(self):
        raw, _ = wire([("a", b"x")])
        with self.assertRaises(ValueError):
            self.read(raw.replace(b"eA==", b"!=??"))

    def test_rejects_early_padding(self):
        raw, _ = wire([("a", b"x" * HANDOFF_CHUNK)])
        marker = b',"retainedBase64":{"a":"'
        i = raw.index(marker) + len(marker)
        with self.assertRaisesRegex(ValueError, "invalid retained base64"):
            self.read(raw[:i] + b"eA==" + raw[i+4:])

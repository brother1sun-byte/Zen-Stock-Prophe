"""Parity and focal regression for Web-only complete news list decoding."""
import ast
import hashlib
import json
from pathlib import Path
import random
import unittest
from unittest.mock import patch

from backend import abc_daily_plan as abc

ROOT = Path(__file__).resolve().parents[1] / "backend" / "abc_r6"
BASE = ROOT / "daily_plan_data.py.bytes"
WEB = ROOT / "web-daily_plan_data.py.bytes"
FUNCS = {"_pairs", "_reject_number", "_ProducerNumber", "_producer_json",
         "_pointer", "_web_news_rows", "_web_news_list"}


def load(path):
    # Parser parity tests don't share runtime module state with HTTP tests.
    tree = ast.parse(path.read_bytes())
    tree.body = [
        item for item in tree.body
        if isinstance(item, ast.Import) or getattr(item, "name", "") in FUNCS
        or (isinstance(item, ast.Assign) and isinstance(item.targets[0], ast.Name)
            and item.targets[0].id.startswith(("_NEWS_LIST_", "_NEWS_STRING_", "_NEWS_NATIVE_FIELDS")))
    ]
    ns = {}
    exec(compile(tree, str(path), "exec"), ns)
    return ns


BASE_PARSER, WEB_PARSER = load(BASE), load(WEB)


def common(value):
    if isinstance(value, dict):
        return {key: common(item) for key, item in value.items()}
    if isinstance(value, list):
        return [common(item) for item in value]
    if type(value).__name__ == "_ProducerNumber":
        return ("fractional", value.token)
    return value


def outcome(decode, raw):
    try:
        return ("value", common(decode(raw)))
    except ValueError as error:
        return (type(error).__name__, str(error))


def original(raw):
    return BASE_PARSER["_producer_json"](raw, fractional=True)


class WebNewsRows(unittest.TestCase):
    def test_large_arbitrary_provider_fields_and_fractional_tokens_retained(self):
        parsed = b' [{"x": {"alias~/": ["[},\\"\\\\", -34.350e+111]}, "raw":"' + b'x' * (1<<20) + b'"}, true, 18] \r\n'
        old, new = original(parsed), WEB_PARSER["_web_news_list"](parsed)
        self.assertEqual(common(old), common(new))
        original_value = BASE_PARSER["_pointer"](old, "/0/x/alias~0~1/1")
        candidate_value = WEB_PARSER["_pointer"](new, "/0/x/alias~0~1/1")
        self.assertEqual(original_value.token, candidate_value.token)
        self.assertEqual(len(WEB_PARSER["_pointer"](new, "/0/raw")), 1<<20)

    def test_valid_large_array_does_not_redo_full_unicode_decode(self):
        raw = b'["' + b"x" * (1<<20) + b'", [], {"q":"a"}, null]'
        with patch.dict(WEB_PARSER, {"_producer_json": lambda *a, **k: self.fail("unexpected fallback")}):
            exact = WEB_PARSER["_web_news_list"](raw)
        self.assertEqual(common(exact), original(raw))

    def test_projection_retains_all_required_fields_and_rejects_bad_shapes(self):
        keys = WEB_PARSER["_NEWS_NATIVE_FIELDS"]
        row = {key: str(index) for index, key in enumerate(keys)}
        row["probe"] = "x" * (1 << 20)
        raw = json.dumps([row, [False], None]).encode()
        projected = WEB_PARSER["_web_news_list"](raw, retain_extra=False)
        self.assertEqual(projected, [{key: row[key] for key in keys}, [False], None])
        exact = WEB_PARSER["_web_news_list"](raw, retain_extra=True)
        self.assertEqual(common(exact), common(original(raw)))
        self.assertEqual(WEB_PARSER["_pointer"](exact, "/0/probe"), row["probe"])
        raw_bad = b'[{"probe":1,"probe":2}]' + b' ' * (1 << 20)
        self.assertEqual(outcome(lambda b: WEB_PARSER["_web_news_list"](b, retain_extra=False), raw_bad),
                         outcome(original, raw_bad))

    def test_malformed_matches_original_failure_and_order(self):
        ws = b' ' * (1<<20)
        for data in (
            b'[{"x":1,"x":2}, 0]', b'[{"x":1,"x":2}, "\xff"]', b'[{}, ]',
            b'[,]', b'[["unclosed]]', b'[[}]', b'["a\x00"]', b'["bad\\q"]',
            b'["a" "b"]', b'[] false', b'[NaN]', b'[01]', b'[1, 2',
            b'\xef\xbb\xbf[]', b'[12]\x0b', b'[true,\xff]', b'[[[0]]',
        ):
            with self.subTest(data=data):
                self.assertEqual(outcome(WEB_PARSER["_web_news_list"], data + ws),
                                 outcome(original, data + ws))

    def test_seeded_parser_parity(self):
        rng = random.Random(4874)
        count = 0
        fragments = [None, False, True, -19, '日本語",}{[]', 3.4, {"~a/b": "🥷"}, "\\u1234", []]
        for _ in range(300):
            values = rng.choices(fragments, k=rng.randrange(10))
            raw = json.dumps(values, ensure_ascii=bool(rng.randrange(2))).encode("utf-8")
            # Force byte-framing exercise without allocating a MiB per case.
            fast = WEB_PARSER["_web_news_rows"](raw, 1)
            self.assertIsNotNone(fast)
            self.assertEqual(common(fast), common(original(raw)))
            count += 1
        self.assertEqual(count, 300)

    def test_hard_depth_falls_back_to_original_limit(self):
        raw = b'[' * 70 + b' ' * (1<<20) + b']' * 70
        self.assertIsNone(WEB_PARSER["_web_news_rows"](raw, 1))
        self.assertEqual(outcome(WEB_PARSER["_web_news_list"], raw), outcome(original, raw))

    def test_fixed_windows_asset_unchanged_and_web_overlay_pinned(self):
        manifest = json.loads((ROOT / "FIXED_MANIFEST.json").read_bytes())
        meta = json.loads((ROOT / "PORTABILITY_CANDIDATE.json").read_bytes())
        self.assertEqual(hashlib.sha256(BASE.read_bytes()).hexdigest().upper(),
                         manifest["files"][BASE.name]["sha256"])
        self.assertEqual(hashlib.sha256(WEB.read_bytes()).hexdigest().upper(),
                         meta["runtimeOverlay"][BASE.name]["sha256"])
        self.assertIn(BASE.name, abc.PORTABILITY_FILES)

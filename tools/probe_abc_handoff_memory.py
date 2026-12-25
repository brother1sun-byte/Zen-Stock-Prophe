"""Synthetic Linux diagnostic for one V1 handoff decode, not a 64MiB acceptance test."""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import resource
import subprocess
import sys
import tempfile
import time
import tracemalloc

from backend.abc_daily_plan import (
    HANDOFF_LIMIT, HANDOFF_OBJECTS, HANDOFF_PREFIX, HANDOFF_REQUEST,
    _read_file, _read_handoff, _unique,
)

GEN = "d" * 32
RAW_BYTES = 24 * 1024 * 1024 - 64 * 1024


def prepare(path):
    req = {"artifacts": [{"id": "synthetic", "bytes": RAW_BYTES}]}
    digest = hashlib.sha256()
    def put(stream, raw):
        stream.write(raw)
        digest.update(raw)
    with path.open("xb") as stream:
        put(stream, HANDOFF_PREFIX + GEN.encode() + HANDOFF_REQUEST + json.dumps(req).encode()
            + HANDOFF_OBJECTS + b'"synthetic":"')
        left = RAW_BYTES
        while left:
            n = min(left, 48 * 1024)
            put(stream, base64.b64encode(b"x" * n))
            left -= n
        put(stream, b'"}}')
    assert 0 < path.stat().st_size < HANDOFF_LIMIT
    return digest.hexdigest()


def measure(mode, path, digest):
    tracemalloc.start()
    start = time.perf_counter_ns()
    if mode == "prior_full_json":
        raw = _read_file(path, HANDOFF_LIMIT)
        if hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError("digest mismatch")
        packet = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
        data = {k: base64.b64decode(v, validate=True) for k, v in packet["retainedBase64"].items()}
    else:
        _, _, data = _read_handoff(path, {"generation": GEN, "sha256": digest})
    elapsed = time.perf_counter_ns() - start
    _, peak = tracemalloc.get_traced_memory()
    assert len(data["synthetic"]) == RAW_BYTES
    return {"mode": mode, "wireBytes": path.stat().st_size, "decodedBytes": RAW_BYTES,
            "decodedSHA256": hashlib.sha256(data["synthetic"]).hexdigest(),
            "pythonTrackedPeakBytes": peak, "processPeakRssBytes": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024,
            "elapsedNs": elapsed}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--worker", choices=("prior_full_json", "chunk_reader"))
    p.add_argument("--path", type=Path)
    p.add_argument("--digest")
    args = p.parse_args()
    if not sys.platform.startswith("linux"):
        p.error("Linux-only RSS units")
    if args.worker:
        print(json.dumps(measure(args.worker, args.path, args.digest), sort_keys=True))
        return
    with tempfile.TemporaryDirectory() as work:
        path = Path(work) / "synthetic.json"
        digest = prepare(path)
        rows = []
        for _ in range(3):
            for mode in ("prior_full_json", "chunk_reader"):
                raw = subprocess.check_output([sys.executable, "-B", "-m", "tools.probe_abc_handoff_memory",
                                               "--worker", mode, "--path", str(path), "--digest", digest], timeout=30)
                rows.append(json.loads(raw))
        assert len({x["decodedSHA256"] for x in rows}) == 1
        print(json.dumps({"scope": "SYNTHETIC_SINGLE_DECODE_NOT_FULL_ROUTE_OR_WINDOWS_ACCEPTANCE",
                          "wireSHA256": digest, "results": rows}, sort_keys=True))


if __name__ == "__main__":
    main()

"""One-shot synthetic-only HTTP integration against the actual server, no persistent daemon."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

ROOT = Path(__file__).resolve().parents[2]
JST = timezone(timedelta(hours=9))
ROLES = {"candidate", "portfolio", "journal", "research", "px06", "news"}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("r6", type=Path, help="extracted and pinned original R6")
    parser.add_argument("evidence", type=Path, help="new output directory outside source")
    args = parser.parse_args()
    out = args.evidence.resolve()
    out.mkdir(parents=True, exist_ok=False)
    fixtures = out / "fixtures"
    subprocess.run([sys.executable, "-B", str(Path(__file__).with_name("prepare_fixtures.py")),
                    str(args.r6.resolve()), str(fixtures)], check=True, timeout=20)
    results = []
    defaults = {k: os.environ[k] for k in ("PATH", "LANG", "LC_ALL", "PYTHONPATH") if k in os.environ}
    for configured in (False, True):
        with tempfile.TemporaryDirectory(dir=out) as scratch:
            tmp = Path(scratch)
            destination = tmp / "handoff.json"
            env = dict(defaults, HOME=scratch, ZEN_DB_PATH=str(tmp / "simulator.sqlite"),
                       ZEN_ABC_DATA_SCOPE="SYNTHETIC", PYTHONDONTWRITEBYTECODE="1", NO_PROXY="127.0.0.1")
            if configured:
                env["ZEN_ABC_HANDOFF_FILE"] = str(destination)
            with socket.socket() as reservation:
                reservation.bind(("127.0.0.1", 0))
                port = reservation.getsockname()[1]
            def get(route):
                try:
                    with urllib.request.urlopen(f"http://127.0.0.1:{port}{route}", timeout=3) as r:
                        return r.status, r.headers, json.load(r)
                except urllib.error.HTTPError as r:
                    return r.code, r.headers, json.load(r)
            with (out / f"uvicorn-{int(configured)}.log").open("wb") as log:
                server = subprocess.Popen([sys.executable, "-B", "-m", "uvicorn", "backend.server:app",
                                           "--host", "127.0.0.1", "--port", str(port)],
                                          cwd=ROOT, env=env, stdout=log, stderr=log)
                try:
                    for _ in range(100):
                        if server.poll() is not None:
                            raise RuntimeError("server exited before readiness")
                        try:
                            code, _, body = get("/api/health")
                            if code == 200:
                                assert body["liveOrdersEnabled"] is False
                                results.append({"route": "/api/health", "configured": configured, "code": code,
                                                "liveOrdersEnabled": False, "jst": datetime.now(JST).isoformat()})
                                break
                        except OSError:
                            pass
                        time.sleep(.1)
                    else:
                        raise RuntimeError("loopback server did not respond")
                    if not configured:
                        code, _, body = get("/api/daytrade/plan")
                        assert code == 200 and "plan" not in body and body["modes"][0]["id"] == "PAPER_REVIEW"
                        results.append({"route": "/api/daytrade/plan", "configured": False, "code": code,
                                        "legacy": True, "jst": datetime.now(JST).isoformat()})
                        continue
                    for name, state, publish_rc, status, reason in (
                        ("A", "PENDING", 0, 200, None), ("B", "WAITING_MANUAL", 0, 200, None),
                        ("missing-news", None, 1, 404, "missing_news_connection"),
                        ("no-original", None, 1, 404, "retained_original_missing"),
                        ("invalid-hash", None, 1, 503, "handoff_invalid"),
                        ("unavailable", None, 1, 503, "acquisition_failed"),
                    ):
                        proc = subprocess.run([sys.executable, "-B", "-m", "backend.abc_publish",
                                               "--source", str(fixtures / name), "--destination", str(destination)],
                                              cwd=ROOT, env=env, capture_output=True, timeout=20)
                        assert proc.returncode == publish_rc, (name, proc.returncode, proc.stderr)
                        for route in ("/api/abc/daily-plan", "/api/daytrade/plan"):
                            code, headers, body = get(route)
                            assert code == status and headers.get("Cache-Control") == "no-store", (name, route, body)
                            if state:
                                is_compat = route == "/api/daytrade/plan"
                                plan = body["plan"] if is_compat else body["plan"]["plan"]
                                projection = body["abc"] if is_compat else body["plan"]
                                meta = body["abc"] if is_compat else body
                                assert plan["state"] == state and projection["ordersAuthorized"] is False
                                assert meta["dataScope"] == "SYNTHETIC"
                                assert {row["role"] for row in projection["producerFacts"]} == ROLES
                                if is_compat:
                                    assert body["modes"][0]["id"] == "PAPER_REVIEW"
                                    assert body["brokerIntegration"]["enabled"] is False
                            else:
                                assert "plan" not in body and body["reason"] == reason, (name, route, body)
                            results.append({"route": route, "fixture": name, "code": code, "planState": state,
                                            "reason": reason, "jst": datetime.now(JST).isoformat()})
                finally:
                    if server.poll() is None:
                        server.terminate()
                    server.wait(timeout=10)
    raw = (json.dumps(results, indent=2, sort_keys=True) + "\n").encode()
    (out / "result.json").write_bytes(raw)
    print(json.dumps({"checks": len(results), "sha256": hashlib.sha256(raw).hexdigest(),
                      "status": "PASS_SYNTHETIC_ONLY"}))

if __name__ == "__main__":
    main()

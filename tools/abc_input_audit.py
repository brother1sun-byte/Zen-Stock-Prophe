"""Read-only ABC6 replay. It verifies the supplied bytes, not publisher identity."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys

LOCAL = frozenset(("portfolio", "journal", "research"))
EXTERNAL = frozenset(("candidate", "px06", "news"))
SCOPE = "LOCAL_REPLAY_ONLY_NOT_PRODUCT_ACCEPTANCE"


def _digest(raw):
    return {"bytes": len(raw), "sha256": sha256(raw).hexdigest()}


def audit_package(source, *, read_source, compose):
    request_raw, supplied = read_source(source)
    request = json.loads(request_raw)
    held = dict(supplied)
    _, first = compose(request_raw, request, held)
    replay = dict(supplied)
    _, second = compose(request_raw, request, replay)
    if held != replay or first != second:
        raise ValueError("R6 replay is not reproducible")
    if first["ordersAuthorized"] is not False or {x["role"] for x in first["producerFacts"]} != LOCAL | EXTERNAL:
        raise ValueError("incomplete or unsafe R6 replay")
    expected = {ref for b in request["bindings"] if b["role"] in LOCAL for ref in b["outputRefs"]}
    if set(held) - set(supplied) != expected or any(held[k] != v for k, v in supplied.items()):
        raise ValueError("only the three local producer roles may add outputs")
    rows = []
    for role in sorted(LOCAL | EXTERNAL):
        selected = [b for b in request["bindings"] if b["role"] == role]
        inrefs = {r for b in selected for r in b["inputRefs"]}
        outrefs = {r for b in selected for r in b["outputRefs"]}
        rows.append({"role": role,
                     "mode": "DERIVED_FROM_SUPPLIED_NATIVE_INPUT" if role in LOCAL else "RETAINED_BYTES_ONLY",
                     "inputFingerprints": [_digest(supplied[k]) for k in sorted(inrefs)],
                     "outputFingerprints": [_digest(held[k]) for k in sorted(outrefs)],
                     "publisherAuthenticated": False})
    return {"scope": SCOPE, "requestSHA256": sha256(request_raw).hexdigest(), "roles": rows,
            "repeatedExact": True, "planState": first["plan"]["state"],
            "productAccepted": False, "ordersAuthorized": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path, help="approved non-production local R6 packet")
    args = parser.parse_args()
    if not args.source.is_absolute():
        parser.error("absolute local directory required")
    from backend.abc_publish import read_source
    from backend.abc_daily_plan import _compose_native, _load_runtime
    try:
        receipt = audit_package(args.source, read_source=read_source,
                                compose=lambda raw, req, held: _compose_native(raw, req, held, _load_runtime()))
    except (ValueError, OSError, KeyError, TypeError, RuntimeError) as error:
        print("Audit rejected:", type(error).__name__, file=sys.stderr)
        return 1
    print(json.dumps(receipt, sort_keys=True, separators=(",", ":"), allow_nan=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())

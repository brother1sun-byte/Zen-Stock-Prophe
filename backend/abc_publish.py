"""Publish a local R6 request and its retained originals to the ABC Web reader."""
import argparse
import hashlib
import json
import re
import stat
import sys
from pathlib import Path

from .abc_daily_plan import HANDOFF_LIMIT, MissingInput, acquire_and_publish


def read_bounded(path, maximum):
    if path.is_symlink() or not stat.S_ISREG(path.stat().st_mode):
        raise ValueError("ordinary retained file required")
    with path.open("rb") as stream:
        raw = stream.read(maximum + 1)
    if len(raw) > maximum:
        raise ValueError("retained file exceeds its allocation")
    return raw


def read_source(source):
    """Local adapter format: native request.json and objects/<lowercase sha256>."""
    request = read_bounded(source / "request.json", 65536)
    descriptors = json.loads(request)["artifacts"]
    if not isinstance(descriptors, list):
        raise ValueError("R6 artifacts list required")
    retained = {}
    total = len(request)
    for descriptor in descriptors:
        key, size, sha = (descriptor[k] for k in ("id", "bytes", "sha256"))
        if not isinstance(key, str) or not isinstance(sha, str) or key in retained:
            raise ValueError("invalid retained descriptor")
        if not re.fullmatch(r"[0-9A-Fa-f]{64}", sha) or type(size) is not int or size < 0:
            raise ValueError("invalid retained digest or size")
        total += size
        if total > HANDOFF_LIMIT:
            raise ValueError("retained input exceeds its allocation")
        try:
            raw = read_bounded(source / "objects" / sha.lower(), size)
        except FileNotFoundError as error:
            raise MissingInput("retained_original_missing") from error
        if len(raw) != size or hashlib.sha256(raw).hexdigest() != sha.lower():
            raise ValueError("retained input identity mismatch")
        retained[key] = raw
    return request, retained


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--destination", required=True, type=Path)
    args = parser.parse_args()
    if not args.source.is_absolute() or not args.destination.is_absolute():
        parser.error("absolute local paths required")
    try:
        receipt = acquire_and_publish(lambda: read_source(args.source), destination=args.destination, _prepare_runtime=True)
    except (ValueError, OSError, KeyError, TypeError, RuntimeError) as error:
        print("Publication failed:", type(error).__name__, file=sys.stderr)
        return 1
    print(json.dumps({"asOf": receipt["asOf"], "publishedBytes": receipt["publishedBytes"],
                      "publishedAt": receipt["publishedAt"], "generation": receipt["generation"],
                      "generatedOutputs": {key: hashlib.sha256(raw).hexdigest()
                                           for key, raw in receipt["generatedOutputs"].items()}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())

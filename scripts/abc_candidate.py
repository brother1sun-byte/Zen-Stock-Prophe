"""Issue or verify the source identity of this local Web candidate."""
import argparse
from contextlib import contextmanager, nullcontext
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
BASE = "668f66b7c772b5efe4902af005c1785046e30a7f"
ID_FILE = ROOT / "backend" / "abc_candidate.json"
RECORD = ROOT / ".workflow" / "abc-r6" / "candidate.json"


def build_files(staged):
    if staged:
        # This directory contains only files Docker actually copied. Compare the
        # complete result, so a difference in host/Docker filtering fails closed.
        paths = set(ROOT.rglob("*"))
    else:
        rules = [line.strip() for line in (ROOT / ".dockerignore").read_text().splitlines()
                 if line.strip() and not line.lstrip().startswith("#")]
        if not rules or rules[0] != "**":
            raise ValueError("build context must use the explicit allowlist")
        paths = set()
        for rule in rules[1:]:
            allow = rule.startswith("!")
            pattern = rule[1:] if allow else rule
            # Only literal directories and simple filename globs are shared by
            # both matchers. Do not silently emulate arbitrary Docker patterns.
            folder = pattern.rpartition("/")[0]
            if (not pattern or any(c in pattern for c in "?[]\\") or "**" in pattern or
                    "*" in folder or pattern.startswith("/") or ".." in pattern.split("/")):
                raise ValueError("unsupported build-context rule: " + rule)
            matches = ROOT.glob(pattern)
            if allow:
                paths.update(matches)
            else:
                paths.difference_update(matches)
    paths.discard(ID_FILE)
    files = {}
    for path in sorted(paths):
        if path.is_symlink() or any((ROOT / parent).is_symlink() for parent in path.relative_to(ROOT).parents):
            raise ValueError("symbolic link in build inputs")
        if path.is_dir():
            continue
        if not path.is_file():
            raise ValueError("build input must be an ordinary file")
        with path.open("rb") as stream:
            files[path.relative_to(ROOT).as_posix()] = hashlib.file_digest(stream, "sha256").hexdigest()
    return files


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="ascii", newline="\n",
                                         dir=path.parent, delete=False) as out:
            tmp = Path(out.name)
            json.dump(value, out, indent=2)
            out.write("\n")
            out.flush()
            os.fsync(out.fileno())
        tmp.replace(path)
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)


@contextmanager
def publication_lock():
    RECORD.parent.mkdir(parents=True, exist_ok=True)
    path = RECORD.with_name("candidate-publish.lock")
    if path.is_symlink():
        raise ValueError("invalid publication lock")
    # Keep a stable inode. Closing this descriptor releases the kernel lock,
    # including after a process crash. A leftover file does not block recovery.
    with path.open("a+b") as lock:
        try:
            if os.name == "nt":
                import msvcrt
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise OSError("candidate publication lock unavailable") from exc
        yield


def verify_json(path, expected):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("duplicate issuance field: " + key)
            result[key] = value
        return result
    if path.is_symlink() or json.loads(path.read_bytes(), object_pairs_hook=unique) != expected:
        raise ValueError("issued evidence differs: " + path.relative_to(ROOT).as_posix())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    operation = parser.add_mutually_exclusive_group()
    operation.add_argument("--publish", action="store_true", help="write a new candidate identity and record (default)")
    operation.add_argument("--check", action="store_true", help="verify the issued identity without writing")
    parser.add_argument("--staged", action="store_true", help="verify Docker's complete copied input directory")
    args = parser.parse_args()
    if args.staged and not args.check:
        parser.error("--staged requires --check")
    try:
        with nullcontext() if args.check else publication_lock():
            if not args.check:
                # The complete host record is the commit point. An interrupted
                # publisher leaves checks closed until successful republication.
                write_json(RECORD, {"publicationState": "pending"})
            files = build_files(args.staged)
            identity = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode("ascii")).hexdigest()
            candidate = {"candidateId": "ZEN-BC2-668f66b7-R6-" + identity[:16], "sourceSHA256": identity}
            record = {**candidate, "baseCommit": BASE, "files": files}
            if args.check:
                verify_json(ID_FILE, candidate)
                if not args.staged:
                    verify_json(RECORD, record)
            else:
                write_json(ID_FILE, candidate)
                write_json(RECORD, record)
    except (ValueError, OSError) as exc:
        print("candidate identity mismatch: " + str(exc), file=sys.stderr)
        return 1
    print(candidate["candidateId"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

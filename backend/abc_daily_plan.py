"""Read one server-configured ABC6 handoff and return its public R6 projection."""
import base64
import hashlib
import io
import json
import os
import stat
import sys
import tempfile
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from functools import lru_cache
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

ROOT = Path(__file__).resolve().parent
ASSETS = ROOT / "abc_r6"
MANIFEST_SHA = "FE64CE9469E54F87F52F90A13982A7FBB5C213F429ED0B53401B8E6A9C0C6CB3"
PORTABILITY_SHA = "8E6E6D2B306685CA8361ADDD5ACB330F8C3DF8A00A145036DD28609B3E42FE43"
PORTABILITY_FILES = frozenset(("package-news_input_capture.py.bytes", "package-tdnet_index_data.py.bytes", "managed_data_entry.py", "daily_plan_data.py.bytes"))
HANDOFF_LIMIT = 32 * 1024 * 1024
HANDOFF_CHUNK = 64 * 1024  # A multiple of four (base64 quantum).
SECTION_LIMIT = 64 * 1024
HANDOFF_PREFIX = b'{"schema":"ZEN_ABC6_HANDOFF_V1","generation":"'
HANDOFF_REQUEST = b'","request":'
HANDOFF_OBJECTS = b',"retainedBase64":{'
PRODUCED = ("portfolio", "journal", "research")
ROLES = {*PRODUCED, "candidate", "px06", "news"}
_runtime = None
_lock = threading.Lock()
# Use one reader thread per process so decoded buffers cannot overlap or
# leave a separate large allocator arena attached to each HTTP pool thread.
# Publishers run independently; every request still validates the current
# publication, without retaining or caching raw input or a prior result.
_reader = ThreadPoolExecutor(max_workers=1, thread_name_prefix="abc-handoff")


class MissingInput(ValueError):
    pass


class PublicationUnavailable(ValueError):
    pass


def _read_file(path, limit):
    if not path.is_absolute() or str(path).startswith(("//", "\\\\")):
        raise ValueError("absolute local path required")
    if not stat.S_ISREG(path.stat().st_mode):
        raise ValueError("ordinary file required")
    flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)
    with os.fdopen(os.open(path, flags), "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size > limit:
            raise ValueError("bounded ordinary file required")
        raw = stream.read(info.st_size + 1)
        if len(raw) != info.st_size or len(raw) > limit:
            raise ValueError("file changed or exceeded limit")
        return raw


def _verified(path, size, digest):
    raw = _read_file(path, size)
    if hashlib.sha256(raw).hexdigest().upper() != digest:
        raise ValueError("R6 asset identity")
    return raw


def _load_runtime():
    global _runtime
    with _lock:
        if _runtime is None:
            manifest = json.loads(_verified(ASSETS / "FIXED_MANIFEST.json", 65536, MANIFEST_SHA))
            portability = json.loads(_verified(ASSETS / "PORTABILITY_CANDIDATE.json", 4096, PORTABILITY_SHA))
            if (portability["schema"] != "ZEN_ABC_R6_PORTABILITY_WEB_CANDIDATE_V1"
                    or portability["baseManifestSHA256"] != MANIFEST_SHA
                    or portability["calendarDataBinding"] is not None
                    or set(portability["runtimeOverlay"]) != PORTABILITY_FILES):
                raise ValueError("unapproved portability overlay")
            # Build a new effective runtime pin set without rewriting the R6
            # manifest or broadening its loader. Formal Windows pins are separate.
            effective_manifest = {**manifest, "files": {**manifest["files"], **portability["runtimeOverlay"]}}
            held = {}
            for name in [*manifest["packageModules"].values(), "managed_data_entry.py"]:
                pin = effective_manifest["files"][name]
                filename = {
                    "managed_data_entry.py": "managed_data_entry.py.bytes",
                    "daily_plan_data.py.bytes": "web-daily_plan_data.py.bytes",
                }.get(name, name)
                held[name] = _verified(ASSETS / filename, pin["bytes"], pin["sha256"])
            # Use only the original restricted package loader. The formal Windows
            # G0/G1 runner and its tests have a separate entry point.
            loader = {"__name__": "_abc_fixed_loader"}
            exec(compile(held["managed_data_entry.py"], "R6_FIXED_LOADER", "exec"), loader)
            loader["PREP"] = ASSETS
            sut, _, verify = loader["fixed_package"](held, effective_manifest, float("inf"))
            _runtime = sut["compose_from_explicit_consumer"], verify
        compose, verify = _runtime
        verify()
        return compose


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate handoff key")
        result[key] = value
    return result


def _handoff_digest(stream):
    digest, total = hashlib.sha256(), 0
    while block := stream.read(HANDOFF_CHUNK):
        total += len(block)
        if total > HANDOFF_LIMIT:
            raise ValueError("handoff exceeds bound")
        digest.update(block)
    return digest.hexdigest()


class _HandoffReader:
    """Read the V1 protocol emitted by _publish, without a full JSON copy."""
    def __init__(self, stream):
        self.stream = stream
        self.digest = hashlib.sha256()
        self.total = 0

    def read(self, n):
        raw = self.stream.read(n)
        self.total += len(raw)
        if self.total > HANDOFF_LIMIT:
            raise ValueError("handoff exceeds bound")
        self.digest.update(raw)
        return raw

    def expect(self, expected):
        if self.read(len(expected)) != expected:
            raise ValueError("handoff framing")

    def next_nonspace(self):
        while True:
            c = self.read(1)
            if c not in (b" ", b"\n", b"\r", b"\t"):
                return c

    def request(self):
        first = self.next_nonspace()
        if first != b"{":
            raise ValueError("R6 request object required")
        raw, depth, quoted, escaped = bytearray(first), 1, False, False
        while depth:
            c = self.read(1)
            if not c or len(raw) >= SECTION_LIMIT:
                raise ValueError("R6 request exceeds bound or was truncated")
            raw.extend(c)
            if quoted:
                if escaped:
                    escaped = False
                elif c == b"\\":
                    escaped = True
                elif c == b'"':
                    quoted = False
            elif c == b'"':
                quoted = True
            elif c in (b"{", b"["):
                depth += 1
            elif c in (b"}", b"]"):
                depth -= 1
        return bytes(raw)

    def key(self, first):
        if first != b'"':
            raise ValueError("retained key required")
        raw, escaped = bytearray(first), False
        while True:
            c = self.read(1)
            if not c or len(raw) >= SECTION_LIMIT:
                raise ValueError("retained key exceeds bound or was truncated")
            raw.extend(c)
            if escaped:
                escaped = False
            elif c == b"\\":
                escaped = True
            elif c == b'"':
                return json.loads(raw)

    def object_bytes(self, size):
        self.expect(b':"')
        remaining = 4 * ((size + 2) // 3)
        with io.BytesIO() as decoded:
            while remaining:
                n = min(remaining, HANDOFF_CHUNK)
                raw = self.read(n)
                if len(raw) != n or (remaining > n and b"=" in raw):
                    raise ValueError("invalid retained base64")
                decoded.write(base64.b64decode(raw, validate=True))
                remaining -= n
            self.expect(b'"')
            if decoded.tell() != size:
                raise ValueError("retained data size differs")
            return decoded.getvalue()


def _read_handoff(target, publication):
    if not stat.S_ISREG(target.stat().st_mode):
        raise ValueError("ordinary file required")
    flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)
    with os.fdopen(os.open(target, flags), "rb") as stream:
        opened = os.fstat(stream.fileno())
        if not stat.S_ISREG(opened.st_mode) or opened.st_size > HANDOFF_LIMIT:
            raise ValueError("bounded ordinary file required")
        expected = publication["sha256"]
        if _handoff_digest(stream) != expected:
            raise PublicationUnavailable("publication_mismatch")
        stream.seek(0)
        reader = _HandoffReader(stream)
        reader.expect(HANDOFF_PREFIX + publication["generation"].encode("ascii") + HANDOFF_REQUEST)
        request_raw = reader.request()
        request = json.loads(request_raw, object_pairs_hook=_unique)
        if reader.next_nonspace() != b",":
            raise ValueError("handoff framing")
        reader.expect(HANDOFF_OBJECTS[1:])
        desc = request["artifacts"]
        if not isinstance(desc, list):
            raise ValueError("retained descriptor list required")
        sizes = {}
        projected = 0
        for d in desc:
            k, n = d["id"], d["bytes"]
            if not isinstance(k, str) or k in sizes or type(n) is not int or n < 0:
                raise ValueError("invalid retained descriptor")
            projected += 4 * ((n + 2) // 3)
            if projected > HANDOFF_LIMIT:
                raise ValueError("retained data exceeds bound")
            sizes[k] = n
        retained = {}
        first = reader.read(1)
        if first != b"}":
            while True:
                key = reader.key(first)
                if key not in sizes or key in retained:
                    raise ValueError("invalid or duplicate retained key")
                retained[key] = reader.object_bytes(sizes[key])
                sep = reader.read(1)
                if sep == b"}":
                    break
                if sep != b",":
                    raise ValueError("retained framing")
                first = reader.read(1)
        reader.expect(b"}")
        if reader.read(1) or reader.total != opened.st_size or reader.digest.hexdigest() != expected:
            raise PublicationUnavailable("publication_mismatch")
        if retained.keys() != sizes.keys():
            raise MissingInput("retained_original_missing")
        return request_raw, request, retained


def _compose_native(request_raw, request, retained, compose):
    if request["version"] != "DAILY_PLAN_NEWS_REFERENCE_CANDIDATE_V4":
        raise ValueError("R6 news mapping required")
    bindings = request["bindings"]
    if not ROLES.issubset({item["role"] for item in bindings}):
        raise MissingInput("missing_input_role")
    if not request["newsConnections"]:
        raise MissingInput("missing_news_connection")
    connected_ids = {c["bindingId"] for c in request["connections"] + request["newsConnections"]}
    consumed_ids = {binding_id for c in request["checkBindings"] for binding_id in c["bindingIds"]}
    binding_ids = {b["id"] for b in bindings}
    if binding_ids != connected_ids or binding_ids != consumed_ids:
        raise MissingInput("missing_binding_connection")
    declared = {item["id"] for item in request["artifacts"]}
    required = {ref for binding in bindings for ref in binding["inputRefs"]}
    required.update(ref for binding in bindings if binding["role"] not in PRODUCED for ref in binding["outputRefs"])
    if not (declared | required).issubset(retained):
        raise MissingInput("retained_original_missing")
    if declared != set(retained):
        raise ValueError("retained descriptor mismatch")
    producer_ids = tuple(b["id"] for b in bindings if b["role"] in PRODUCED)
    instant = datetime.fromisoformat(request["now"].replace("Z", "+00:00"))
    result = json.loads(compose(request_raw, retained, producer_bindings=producer_ids, now=instant))
    facts = result["producerFacts"]
    if {fact["role"] for fact in facts} != ROLES or result["ordersAuthorized"] is not False:
        raise ValueError("incomplete R6 result")
    plan = result["plan"]
    public_keys = ("planId", "market", "tradingDate", "inputVersion", "expiresAt", "evidenceStatus")
    news = [fact for fact in facts if fact["role"] == "news"]
    projection = {
        "plan": {"state": plan["state"], "definition": {k: plan["definition"][k] for k in public_keys}},
        "producerFacts": [{"role": fact["role"]} for fact in facts],
        "checkAssessments": [{k: row[k] for k in ("disposition", "reasons", "effectiveAvailability")}
                             for row in result["checkAssessments"]],
        "news": {"status": result["news"]["status"],
                 "requiredGateMet": all(fact["requiredGateMet"] for fact in news),
                 "completeItemCount": sum(fact["completeItemCount"] for fact in news),
                 "producerAuthentication": result["news"]["producerAuthentication"]},
        "sourceAccepted": result["sourceAccepted"],
        "producerAuthentication": result["producerAuthentication"],
        "ordersAuthorized": False,
    }
    return request["now"], projection


def _local_target(destination):
    target = Path(destination)
    if not target.is_absolute() or str(target).startswith(("//", "\\\\")):
        raise ValueError("absolute local destination required")
    if target.is_symlink() or (target.exists() and not target.is_file()):
        raise ValueError("ordinary handoff destination required")
    return target


def _sidecar(target, suffix):
    return target.with_name(target.name + suffix)


@contextmanager
def _writer(target, generation):
    path = _local_target(_sidecar(target, ".lock"))
    fd = os.open(path, os.O_RDWR | os.O_CREAT | getattr(os, "O_BINARY", 0), 0o600)
    with os.fdopen(fd, "r+b", buffering=0) as lock:
        if os.name == "nt":
            import msvcrt
            # Lock outside the admission token; readers can inspect the token.
            lock.seek(128)
            msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX)
        lock.seek(0)
        if lock.write(generation.encode("ascii")) != 32:
            raise OSError("incomplete publication admission")
        lock.truncate(32)
        os.fsync(lock.fileno())
        yield  # Closing the descriptor releases the OS lock, including on exit.


def _record_state(target, state):
    path = _local_target(_sidecar(target, ".state.json"))
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".abc-state-", delete=False) as stream:
            tmp = Path(stream.name)
            stream.write(json.dumps(state, separators=(",", ":")).encode("ascii"))
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp, path)
        tmp = None
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)


def acquire_and_publish(acquire, *, destination: Path, _prepare_runtime=False):
    """Record the producer attempt before invoking acquire() for native R6 inputs."""
    target = _local_target(destination)
    generation = uuid.uuid4().hex
    state = dict(schema="ZEN_ABC_PUBLICATION_V1", generation=generation, status="publishing",
                 reason="publication_in_progress", attemptedAt=datetime.now(timezone.utc).isoformat())
    with _writer(target, generation):
        _record_state(target, state)
        phase = "acquisition"
        if _prepare_runtime and sys.platform == "linux":
            try:
                _load_runtime()
            except Exception:
                pass  # The original validation path still handles failures.
            else:
                _reclaim_after_large_read()
        try:
            request_raw, retained = acquire()
            phase = "validation"
            return _publish(request_raw, retained, target, state)
        except Exception as error:
            if isinstance(error, MissingInput):
                status, reason = "missing", str(error)
            elif phase == "acquisition" and isinstance(error, FileNotFoundError):
                status, reason = "missing", "retained_original_missing"
            else:
                status = "unavailable"
                reason = ("handoff_invalid" if isinstance(error, ValueError) else
                          "acquisition_failed" if phase == "acquisition" else
                          "publication_failed" if isinstance(error, OSError) else "handoff_invalid")
            _record_state(target, dict(state, status=status, reason=reason))
            raise


def publish_handoff(request_raw: bytes, retained_artifacts: dict, *, destination: Path):
    """Publish supplied native inputs. Use acquire_and_publish to record acquisition failures."""
    return acquire_and_publish(lambda: (request_raw, retained_artifacts), destination=destination)


def _publish(request_raw, retained_artifacts, target, state):
    if type(request_raw) is not bytes or not 0 < len(request_raw) <= 65536:
        raise ValueError("bounded R6 request required")
    if type(retained_artifacts) is not dict:
        raise ValueError("native retained mapping required")
    originals = dict(retained_artifacts)
    prefix = (HANDOFF_PREFIX + state["generation"].encode("ascii")
              + HANDOFF_REQUEST + request_raw + HANDOFF_OBJECTS)
    size = len(prefix) + 2
    for index, (key, raw) in enumerate(originals.items()):
        if type(key) is not str or type(raw) is not bytes:
            raise ValueError("exact retained bytes required")
        size += len(json.dumps(key)) + 3 + int(index > 0) + 4 * ((len(raw) + 2) // 3)
        if size > HANDOFF_LIMIT:
            raise ValueError("handoff exceeds bound")
    request = json.loads(request_raw.decode("utf-8"), object_pairs_hook=_unique)
    held = dict(originals)
    as_of, _ = _compose_native(request_raw, request, held, _load_runtime())
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(dir=target.parent, prefix=".abc-", delete=False) as stream:
            tmp = Path(stream.name)
            stream.write(prefix)
            for index, (key, raw) in enumerate(originals.items()):
                if index:
                    stream.write(b",")
                stream.write(json.dumps(key).encode("ascii") + b':"')
                # Each non-final slice has a length divisible by three, avoiding
                # intermediate padding or a second full-size encoded bundle.
                view = memoryview(raw)
                for offset in range(0, len(view), 48 * 1024):
                    stream.write(base64.b64encode(view[offset:offset + 48 * 1024]))
                stream.write(b'"')
            stream.write(b"}}")
            if stream.tell() != size:
                raise OSError("incomplete handoff")
            stream.flush()
            os.fsync(stream.fileno())
            stream.seek(0)
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        published_at = datetime.now(timezone.utc).isoformat()
        _record_state(target, dict(state, status="available", reason=None,
                                   publishedAt=published_at, sha256=digest))
        # This is the commit point. Until replacement the previous payload
        # cannot match this generation, even for identical producer originals.
        os.replace(tmp, target)
        tmp = None
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)
    return {"asOf": as_of, "publishedBytes": size, "generation": state["generation"],
            "publishedAt": published_at, "sha256": digest,
            "generatedOutputs": {k: held[k] for k in held.keys() - originals.keys()}}


def _freshness(as_of, definition, observed_at):
    # R6 evaluates against the retained decision instant. Re-reading the file
    # today must never change that state or confer freshness/authentication.
    if datetime.fromisoformat(as_of.replace("Z", "+00:00")) > observed_at:
        return "FUTURE"
    if observed_at >= datetime.fromisoformat(definition["expiresAt"].replace("Z", "+00:00")):
        return "ARCHIVED"
    if definition["market"] == "JP":
        market_zone = timezone(timedelta(hours=9))
    elif definition["market"] == "US":
        try:
            market_zone = ZoneInfo("America/New_York")
        except ZoneInfoNotFoundError:
            return "UNVERIFIED"
    else:
        # The CRYPTO contract does not identify a venue's trading-day timezone.
        return "UNVERIFIED"
    market_day = observed_at.astimezone(market_zone).date()
    trading_day = date.fromisoformat(definition["tradingDate"])
    if market_day > trading_day:
        return "ARCHIVED"
    if market_day < trading_day:
        return "FUTURE"
    return "WITHIN_DECLARED_WINDOW"


def _publication(target):
    # Only trusted producer-side files can supply these fixed public codes.
    missing = {"missing_input_role", "missing_news_connection", "missing_binding_connection",
               "retained_original_missing"}
    unavailable = {"publication_failed", "acquisition_failed", "handoff_invalid"}
    try:
        # A buffered read on Windows can touch the separately locked byte at
        # offset 128 and fail even though the token itself is unlocked.
        lock_path = _local_target(_sidecar(target, ".lock"))
        with lock_path.open("rb", buffering=0) as lock:
            if os.fstat(lock.fileno()).st_size != 32:
                raise ValueError("publication admission token")
            token = lock.read(32).decode("ascii")
        raw = _read_file(_sidecar(target, ".state.json"), 2048)
        state = json.loads(raw, object_pairs_hook=_unique)
        if (state["schema"] != "ZEN_ABC_PUBLICATION_V1" or len(token) != 32
                or any(c not in "0123456789abcdef" for c in token)):
            raise ValueError("publication identity")
        if state["generation"] != token:
            raise PublicationUnavailable("publication_mismatch")
        status, reason = state["status"], state["reason"]
        if status == "publishing" and reason == "publication_in_progress":
            raise PublicationUnavailable(reason)
        if status == "missing" and reason in missing:
            raise MissingInput(reason)
        if status == "unavailable" and reason in unavailable:
            raise PublicationUnavailable(reason)
        if (status != "available" or reason is not None or not isinstance(state["sha256"], str)
                or len(state["sha256"]) != 64 or datetime.fromisoformat(state["publishedAt"]).utcoffset() is None):
            raise ValueError("publication state")
        return state
    except (PublicationUnavailable, MissingInput):
        raise
    except (OSError, TypeError, KeyError, ValueError, OverflowError, RecursionError) as error:
        raise PublicationUnavailable("publication_unverified") from error


@lru_cache(maxsize=1)
def _allocator_trim():
    """Resolve optional glibc page reclamation without changing its policy."""
    if sys.platform != "linux":
        return None
    try:
        import ctypes
        trim = ctypes.CDLL(None).malloc_trim
        trim.argtypes = (ctypes.c_size_t,)
        trim.restype = ctypes.c_int
        return trim
    except (AttributeError, ImportError, OSError):
        return None


def _reclaim_after_large_read():
    trim = _allocator_trim()
    if trim is not None:
        try:
            trim(0)
        except OSError:
            pass  # Optional reclaim must not replace the verified API result.


def abc_daily_plan():
    # Only the small response crosses back to the HTTP thread.
    return _reader.submit(_abc_daily_plan).result()


def _abc_daily_plan():
    # The file publisher shares this module but never needs the HTTP stack.
    from fastapi.responses import JSONResponse

    candidate = None
    scope = os.getenv("ZEN_ABC_DATA_SCOPE", "PRODUCT")
    status, body = 503, {"status": "unavailable", "reason": "candidate_unavailable"}
    retained = None
    large_read = False
    try:
        configured_id = json.loads(_read_file(ROOT / "abc_candidate.json", 4096))["candidateId"]
        if not isinstance(configured_id, str) or not configured_id or scope not in ("PRODUCT", "SYNTHETIC"):
            raise ValueError("candidate configuration")
        candidate = configured_id
        location = os.getenv("ZEN_ABC_HANDOFF_FILE")
        if not location:
            raise MissingInput("handoff_not_configured")
        body["reason"] = "handoff_unavailable"
        target = _local_target(location)
        publication = _publication(target)
        body["reason"] = "handoff_invalid"
        request_raw, request, retained = _read_handoff(target, publication)
        large_read = sum(map(len, retained.values())) >= 8 * 1024 * 1024
        if large_read:
            # Decode may release temporary pages while the exact originals
            # remain live. Return only free pages before composition allocates.
            _reclaim_after_large_read()
        body["reason"] = "runtime_unavailable"
        compose = _load_runtime()
        body["reason"] = "handoff_invalid"
        as_of, projection = _compose_native(request_raw, request, retained, compose)
        del request_raw, request
        retained = None
        if _publication(target) != publication:
            raise PublicationUnavailable("publication_mismatch")
        status, body = 200, {"status": "available", "asOf": as_of, "plan": projection,
                             "generation": publication["generation"], "publishedAt": publication["publishedAt"]}
    except MissingInput as error:
        status, body = 404, {"status": "missing", "reason": str(error)}
    except PublicationUnavailable as error:
        status, body = 503, {"status": "unavailable", "reason": str(error)}
    except (ValueError, OSError, KeyError, TypeError, AttributeError, IndexError,
            RecursionError, OverflowError, ArithmeticError, ImportError):
        pass
    finally:
        # Do not retain decoded originals in the long-lived reader. Reclaim
        # free allocator pages before its next queued large validation, without
        # caching any response or changing the handoff / asset verification.
        retained = None
        if large_read:
            _reclaim_after_large_read()
    observed_at = datetime.now(timezone.utc)
    if status == 200:
        body["freshness"] = _freshness(as_of, projection["plan"]["definition"], observed_at)
    body.update(candidateId=candidate, dataScope=scope if scope in ("PRODUCT", "SYNTHETIC") else None,
                retrievedAt=observed_at.isoformat())
    return JSONResponse(body, status_code=status, headers={"Cache-Control": "no-store"})

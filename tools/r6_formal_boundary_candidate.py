"""Build an unbound R6 boundary candidate from an independently supplied private ZIP.

No private source or output is distributed here. The offline transform never
promotes a candidate, determines authority, accesses a host, or runs G0/G1.
Use the exact documented approved R6 ZIP. Generated artifacts are private.
"""
import argparse
import ast
import difflib
import hashlib
import io
import json
import pathlib
import stat
import zipfile

READY_FUNCTION = """def require_candidate_ready(manifest):
    if manifest.get('runReady') is not True:
        raise ValueError('formal candidate is not approved for execution')"""

CALENDAR_VALIDATION = """
CALENDAR_ASSET = 'FORMAL_CALENDAR_DATA.json'
CALENDAR_MAX_BYTES = 65536
CALENDAR_YEARS = (2026,)
CALENDAR_SCHEMA = 'ZEN_JPX_TRADING_CALENDAR_BINDING_V1'
CANDIDATE_SCHEMA = 'DAILYPLAN_RETAINED_PRODUCER_INPUT_R6_BOUNDARY_CANDIDATE_V1'


def _unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('duplicate formal calendar JSON key')
        result[key] = value
    return result


def _reject_json_constant(value):
    raise ValueError('nonfinite formal calendar JSON')


def calendar_binding(manifest):
    pin = manifest.get('captureCalendarDataBinding')
    required = {'schema', 'file', 'bytes', 'sha256', 'publisher', 'releaseId', 'years'}
    if type(pin) is not dict or set(pin) != required:
        raise ValueError('formal calendar DATA binding is required')
    if (pin['schema'] != CALENDAR_SCHEMA or pin['file'] != CALENDAR_ASSET or
            type(pin['bytes']) is not int or not 0 < pin['bytes'] <= CALENDAR_MAX_BYTES or
            type(pin['sha256']) is not str or len(pin['sha256']) != 64 or
            any(ch not in '0123456789ABCDEF' for ch in pin['sha256']) or
            type(pin['years']) is not list or tuple(pin['years']) != CALENDAR_YEARS or
            any(type(year) is not int for year in pin['years'])):
        raise ValueError('invalid formal calendar DATA pin')
    for key in ('publisher', 'releaseId'):
        value = pin[key]
        if (type(value) is not str or not 1 <= len(value) <= 160 or
                value != value.strip() or not value.isprintable()):
            raise ValueError('invalid formal calendar issuer or release reference')
    return pin


def validate_calendar_bytes(raw, pin):
    if type(raw) is not bytes or len(raw) != pin['bytes'] or digest(raw) != pin['sha256']:
        raise ValueError('formal calendar DATA bytes or digest mismatch')
    data = json.loads(raw.decode('utf-8'), object_pairs_hook=_unique_pairs,
                      parse_constant=_reject_json_constant)
    years = {str(year) for year in pin['years']}
    if type(data) is not dict or set(data) != years:
        raise ValueError('incomplete or unexpected formal calendar years')
    for year, record in data.items():
        if (type(record) is not dict or
                not {'complete', 'holidays'} <= set(record) <= {'complete', 'holidays', 'source', 'note'} or
                record['complete'] is not True or type(record['holidays']) is not dict or
                not 1 <= len(record['holidays']) <= 100):
            raise ValueError('formal calendar year is not complete')
        for field in ('source', 'note'):
            if field in record and type(record[field]) is not str:
                raise ValueError('invalid formal calendar metadata')
        for day, name in record['holidays'].items():
            parsed = date.fromisoformat(day)
            if (parsed.isoformat() != day or str(parsed.year) != year or
                    type(name) is not str or not 1 <= len(name) <= 160 or
                    name != name.strip() or not name.isprintable()):
                raise ValueError('invalid formal calendar holiday')
    return raw
"""


def require(ok, message):
    if not ok:
        raise ValueError(message)

def build_candidate(base_bytes, overlay_bytes):
    H=lambda b: hashlib.sha256(b).hexdigest()
    ZIP='2ddc9d7464f2baf5b6b2811d3dd70351abb349cf72eebb5c84560454cda6a320'
    M='fe64ce9469e54f87f52f90a13982a7fbb5c213f429ed0b53401b8e6a9c0c6cb3'
    require(H(base_bytes)==ZIP, 'Unexpected original R6 ZIP SHA-256')
    with zipfile.ZipFile(io.BytesIO(base_bytes)) as z:
        require(len(z.infolist())==27 and len(set(z.namelist()))==27, 'Unexpected original member inventory')
        original={n:z.read(n) for n in z.namelist()}
    m=json.loads(original['FIXED_MANIFEST.json']); require(H(original['FIXED_MANIFEST.json'])==M, 'Unexpected original manifest')
    require(set(original)==set(m['files'])|{'FIXED_MANIFEST.json'}, 'Unexpected original assets')
    require(all(H(original[n]).upper()==pin['sha256'] and len(original[n])==pin['bytes'] for n,pin in m['files'].items()), 'Original asset bytes mismatch')
    code=dict(original)
    def replace(n,old,new):
        raw=code[n].decode('utf-8')
        require(raw.count(old)==1, 'Unexpected transform anchor: '+n)
        code[n]=raw.replace(old,new).encode('utf-8')
    guard='fixed_guard.py'; entry='managed_data_entry.py'; cal='package-market_calendar.py.bytes'
    overlay_pins={'package-news_input_capture.py.bytes':'047e7cd7e39da7e133ea9e1acf6758691e44e3a3ad09b34d4099631f34bd8278','package-tdnet_index_data.py.bytes':'79617c65aeba9f308b1008ce3369ee0f73f329185def718b9b439d8a14d791e8'}
    for n,sha in overlay_pins.items():
        code[n]=overlay_bytes[n]; require(H(code[n])==sha, 'Unexpected offline overlay: '+n)
    # Keep the original R6 N12 oracle and payload; only normalize the
    # exact duplicate-key diagnostic at the complete-news-list boundary.
    replace("daily_plan_data.py.bytes",
            "            values = _producer_json(verified[ref], fractional=True)\n            originals[ref] = values",
            "            try:\n                values = _producer_json(verified[ref], fractional=True)\n"
            "            except ValueError as error:\n                if str(error) == 'duplicate key':\n"
            "                    raise ValueError('duplicate JSON key') from error\n"
            "                raise\n            originals[ref] = values")
    require(code["test_news_connections_fixed.py"] == original["test_news_connections_fixed.py"],
            "original N12 oracle must remain unchanged")
    replace(guard,"    'test_news_connections_fixed.py',\n    'FIXED_MANIFEST.json',",
                  "    'test_news_connections_fixed.py',\n    'package-jpx_instrument.py.bytes',\n    'package-tdnet_index_data.py.bytes',\n    'package-news_input_capture.py.bytes',\n    'test_retained_news_inputs_fixed.py',\n    'FORMAL_CALENDAR_DATA.json',\n    'FIXED_MANIFEST.json',")
    replace(entry,'from pathlib import Path','from pathlib import Path\nfrom datetime import date')
    replace(entry,r'\revision-6'+"')",r'\revision-r6-boundary-candidate-v1'+"')")
    replace(entry, "RESULT_LIMIT = 16384\n", "RESULT_LIMIT = 16384\n" + CALENDAR_VALIDATION)
    replace(entry,'def fixed_package(held, manifest, deadline_ns):','def fixed_package(held, manifest, deadline_ns, calendar_raw):')
    replace(entry,"        if name == 'zen_explicit':\n            module.__path__ = ()",
                  "        if name == 'zen_explicit.market_calendar':\n            module.__dict__['_managed_calendar_raw'] = calendar_raw\n        if name == 'zen_explicit':\n            module.__path__ = ()")
    replace(entry,"        if modules['zen_explicit'].__path__ != ():",
                  "        if modules['zen_explicit.market_calendar'].__dict__.get('_managed_calendar_raw') is not calendar_raw:\n            raise ValueError('fixed calendar binding changed')\n        if modules['zen_explicit'].__path__ != ():")
    replace(entry,"manifest['schema'] != 'DAILYPLAN_RETAINED_PRODUCER_INPUT_PREPARATION_R6'","manifest['schema'] != CANDIDATE_SCHEMA")
    replace(entry,"    held = {}\n    for name in FILES:",
                  "    require_candidate_ready(manifest)\n    calendar = calendar_binding(manifest)\n    calendar_path = PREP / CALENDAR_ASSET\n    ordinary(calendar_path)\n    if calendar_path.lstat().st_nlink != 1:\n        raise ValueError('formal calendar must be an independently held file')\n    calendar_raw = validate_calendar_bytes(read_exact(calendar_path, calendar['bytes'], calendar['sha256']), calendar)\n    held = {}\n    for name in FILES:")
    replace(entry,"previous.get('manifestSHA256') != manifest_sha or",
                  "previous.get('manifestSHA256') != manifest_sha or\n                previous.get('calendarDataSHA256') != calendar['sha256'] or\n                previous.get('calendarDataReadbackVerified') is not True or")
    replace(entry,"allocationReference=allocation_ref, originalDeadlineNs=deadline_ns,",
                  "allocationReference=allocation_ref, originalDeadlineNs=deadline_ns,\n        calendarDataSHA256=calendar['sha256'], calendarDataReadbackVerified=False,")
    replace(entry,'fixed_package(held, manifest, deadline_ns)','fixed_package(held, manifest, deadline_ns, calendar_raw)')
    replace(entry,"        result['sourcePinsUnchanged'] = True\n",
                  "        validate_calendar_bytes(read_exact(calendar_path, calendar['bytes'], calendar['sha256']), calendar)\n        result['calendarDataReadbackVerified'] = True\n        result['sourcePinsUnchanged'] = True\n")
    replace(entry, "def calendar_binding(manifest):", READY_FUNCTION + "\n\n" + "def calendar_binding(manifest):")
    replace(cal,'from pathlib import Path\n','')
    replace(cal,'ROOT_DIR = Path(__file__).resolve().parent.parent\nHOLIDAY_DATA_PATH = ROOT_DIR / "src" / "data" / "japanHolidays.json"\n','')
    replace(cal,'    try:\n        payload = json.loads(HOLIDAY_DATA_PATH.read_text(encoding="utf-8"))\n    except (OSError, UnicodeError, json.JSONDecodeError):\n        return {}',
                "    raw = globals().get('_managed_calendar_raw')\n    if type(raw) is not bytes:\n        raise ValueError('verified calendar DATA is not bound')\n    payload = json.loads(raw.decode('utf-8'))")
    m['schema']='DAILYPLAN_RETAINED_PRODUCER_INPUT_R6_BOUNDARY_CANDIDATE_V1'
    m['status']='PREPARED_UNBOUND_NOT_RUN'
    m['preparationRoot']=m['preparationRoot'].removesuffix('revision-6')+'revision-r6-boundary-candidate-v1'
    m['baseR6ManifestSHA256']=M.upper()
    m['runReady']=False
    require(m['captureCalendarDataBinding'] is None, 'Original candidate is not unbound')
    for n in m['files']:
        m['files'][n]={'bytes':len(code[n]),'sha256':H(code[n]).upper()}
    m['applicationBinding']['newsDependencyTopLevel']='Requires prior size/SHA/shape verification of immutable FORMAL_CALENDAR_DATA.json bound by the separately approved candidate manifest; no working-directory fallback.'
    m['accounting']['assetBytes']=sum(x['bytes'] for x in m['files'].values())
    m['accounting']['manifestRawBytes']=None
    m['accounting']['G1HeldAssetsPlusManifestRawBytes']=None
    m['accounting']['estimateRebaselineRequired']=True
    m['note']='Candidate only; formal calendar source/release and approved runtime pins required before managed execution. Estimates inherited from R6 require re-baselining; no capacity or product approval.'
    code['FIXED_MANIFEST.json']=(json.dumps(m,indent=2,ensure_ascii=True)+'\n').encode()
    require(H(base_bytes)==ZIP, 'Unexpected original R6 ZIP SHA-256')
    for n,raw in code.items():
        if n!='FIXED_MANIFEST.json': ast.parse(raw,filename=n)
    names=[n for n in original if original[n]!=code[n]]
    full=''.join(''.join(difflib.unified_diff(original[n].decode().splitlines(keepends=True),code[n].decode().splitlines(keepends=True),fromfile='a/'+n,tofile='b/'+n)) for n in names)
    delta={n:{'bytes':len(code[n]),'sha256':H(code[n])} for n in names}


    return code, full, delta


def read_regular(path, limit):
    st = path.lstat()
    require(stat.S_ISREG(st.st_mode) and st.st_size <= limit, "bounded ordinary input required")
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    require(len(data) == st.st_size, "input size changed")
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--original-zip", type=pathlib.Path, required=True)
    parser.add_argument("--private-output", type=pathlib.Path, required=True)
    args = parser.parse_args()
    root = pathlib.Path(__file__).resolve().parents[1]
    overlay_bytes = {
        n: read_regular(root / "backend" / "abc_r6" / n, 65536)
        for n in ("package-news_input_capture.py.bytes", "package-tdnet_index_data.py.bytes")
    }
    code, patch, delta = build_candidate(read_regular(args.original_zip, 1024 * 1024), overlay_bytes)
    output = args.private_output.resolve()
    require(root not in output.parents and output != root, "output must be outside the public checkout")
    output.mkdir(parents=False, exist_ok=False, mode=0o700)
    for name, raw in code.items():
        with (output / name).open("xb") as stream:
            stream.write(raw)
    with (output / "boundary-candidate.patch").open("xb") as stream:
        stream.write(patch.encode("utf-8"))
    print(json.dumps({"state": "UNBOUND_NOT_RUN", "assets": len(code), "changed": delta}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

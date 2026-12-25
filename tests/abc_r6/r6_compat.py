import builtins, collections, hashlib, importlib, json, pathlib, socket, subprocess, sys, types, zipfile, _strptime
from datetime import datetime, timezone, timedelta
bundle, cal_path, overlay = sys.argv[1:]
H=lambda b: hashlib.sha256(b).hexdigest()
B='2ddc9d7464f2baf5b6b2811d3dd70351abb349cf72eebb5c84560454cda6a320'; M='fe64ce9469e54f87f52f90a13982a7fbb5c213f429ed0b53401b8e6a9c0c6cb3'; C='b7779e162eef1af915d521fddad0638211da3eb198e9a238b1f59afffd4f230c'
assert H(pathlib.Path(bundle).read_bytes())==B
with zipfile.ZipFile(bundle) as z:
    raw=z.read('FIXED_MANIFEST.json'); assert H(raw)==M
    m=json.loads(raw)
    assert set(z.namelist())==set(m['files'])|{'FIXED_MANIFEST.json'}
    held={n:z.read(n) for n in m['files']}
    assert all(len(held[n])==p['bytes'] and H(held[n]).upper()==p['sha256'] for n,p in m['files'].items())
code=dict(held)
patch={'package-tdnet_index_data.py.bytes':'79617c65aeba9f308b1008ce3369ee0f73f329185def718b9b439d8a14d791e8','package-news_input_capture.py.bytes':'047e7cd7e39da7e133ea9e1acf6758691e44e3a3ad09b34d4099631f34bd8278','test_news_connections_fixed.py':'1bdc5ef3249be10061da0499f4f44188d256bdafe1c4e6aae8a7bc81876a9d22'}
if overlay!='-':
    for n,sha in patch.items():
        code[n]=(pathlib.Path(overlay)/n).read_bytes(); assert H(code[n])==sha
cal=None if cal_path=='-' else pathlib.Path(cal_path).read_bytes()
assert cal is None or H(cal)==C
runtime=H(pathlib.Path(sys.executable).resolve().read_bytes())
roots=m['applicationBinding']['allowedDirectStdlibRoots']; std={n:importlib.import_module(n) for n in roots}; top={n.split('.')[0]:importlib.import_module(n.split('.')[0]) for n in roots}
V='/__zen_r6_compat__/'; CAL=V+'src/data/japanHolidays.json'
class CalendarPath(type(pathlib.Path())):
    def read_text(self,encoding=None,errors=None):
        if str(self)==CAL:
            if cal is None: raise FileNotFoundError(CAL)
            return cal.decode(encoding or 'utf-8',errors or 'strict')
        return super().read_text(encoding=encoding,errors=errors)
mods={}; alias={('zen_explicit.material_event_service','market_calendar'):'zen_explicit.market_calendar',('zen_explicit.material_entry_policy','material_event_service'):'zen_explicit.material_event_service'}
def allowed_import(name,g=None,l=None,fromlist=(),level=0):
    ns=(g or {}).get('__name__')
    if level==0 and name=='pathlib' and ns=='zen_explicit.market_calendar': return types.SimpleNamespace(Path=CalendarPath)
    if level==0 and name in std: return std[name] if fromlist else top[name.split('.')[0]]
    if ns in mods and mods[ns].__dict__ is g:
        if level==1: return mods['zen_explicit'+('.'+name if name else '')]
        if (ns,name) in alias: return mods[alias[(ns,name)]]
    raise ImportError('scope denied '+str((ns,name,level)))
def deny(event,args):
    if event=='open' or event.startswith(('socket.','subprocess.','ctypes.','os.','shutil.','mmap.','sqlite3.')): raise PermissionError(event)
sys.addaudithook(deny)
for probe in (lambda:open(V+'dummy','w'),lambda:socket.socket(),lambda:socket.getaddrinfo('localhost',None),lambda:subprocess.Popen(['does-not-exist'])):
    try: probe()
    except PermissionError: continue
    raise RuntimeError('deny probe failed')
S=dict(vars(builtins),__import__=allowed_import)
def load(n,t): exec(compile(code[n],n,'exec',dont_inherit=True,optimize=0),t)
for n in m['packageLoadOrder']:
    f=m['packageModules'][n]; x=types.ModuleType(n); x.__dict__.update(__file__=V+'package/'+f,__package__='zen_explicit',__builtins__=S)
    assert n not in sys.modules; mods[n]=sys.modules[n]=x
    if n=='zen_explicit': x.__path__=()
    else: setattr(mods['zen_explicit'],n.rsplit('.',1)[1],x)
    load(f,vars(x))
ns={}
for k,f in zip('IJNP',('test_producer_connections_fixed.py','test_explicit_caller_fixed.py','test_news_connections_fixed.py','test_retained_news_inputs_fixed.py')):
    ns[k]={'__name__':'linux_compat_'+k,'__builtins__':S}; load(f,ns[k])
assert [c for k in 'IJNP' for c in ns[k]['CASE_IDS']]==m['caseIds']
ctx=dict(sut=vars(mods['zen_explicit.daily_plan_data']),fixtures=ns['I'],sources={r:held[n] for r,n in m['producerArtifacts'].items()},capture=mods['zen_explicit.news_input_capture'].capture_material_inputs)
results={}
for c in m['caseIds']:
    assert all(sys.modules[k] is v for k,v in mods.items())
    try: ns[c[0]]['case_'+c](ctx); results[c]=['PASS']
    except Exception as e: results[c]=['FAIL',type(e).__name__,str(e)]
stats={k:dict(collections.Counter(v[0] for c,v in results.items() if c[0]==k)) for k in 'IJNP'}
out=dict(run='LINUX_COMPAT_TEST_ONLY_NOT_FORMAL',jst=datetime.now(timezone(timedelta(hours=9))).isoformat(),zip_sha256=B,manifest_sha256=M,calendar_fixture_sha256=C if cal else None,python=sys.version.split()[0],python_sha256=runtime,overlay_sha256s=patch if overlay!='-' else None,deny_probes=4,stats=stats,cases=results)
raw=json.dumps(out,ensure_ascii=True,sort_keys=True,separators=(',',':')).encode('ascii'); print(raw.decode()); print('EVIDENCE_SHA256='+H(raw))

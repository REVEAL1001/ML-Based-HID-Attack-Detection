"""Phase 46 unattended, NON-INVASIVE Windows research-release audit.

Does not record keyboard input, start the monitoring agent, load joblib, modify
existing databases, make commits, or delete files. Own report directory only.
The SOC smoke test may start ONLY the known packaged SOC executable, then
terminates the process it created; pre-existing servers are not touched.
"""
from __future__ import annotations
import argparse, ast, csv, hashlib, importlib.util, json, os, py_compile, re
import shutil, socket, sqlite3, subprocess, sys, time, traceback, urllib.request
from datetime import datetime, timezone
from pathlib import Path
from collections import Counter

ROOT = Path(__file__).resolve().parent
RESULTS = []

def record(status, name, details):
    RESULTS.append({'status': status, 'name': name, 'details': str(details)[:1200]})
    print(f'[{status:<7}] {name}: {str(details)[:220]}', flush=True)

def locate_release(root):
    for x in ('dist_phase44/HIDSecurity', 'dist_phase43/HIDSecurity', 'dist_phase42/HIDSecurity'):
        p = root / x
        if p.is_dir(): return p
    return None

def get_executable(rel, label):
    matches = list(rel.glob('**/' + label)) if rel else []
    return min(matches, key=lambda p: len(p.parts)) if matches else None

def check_sources(root):
    scripts = sorted(root.glob('phase*.py'))
    if not scripts:
        record('WARN', 'Phase source files', 'No phase*.py scripts in project root')
        return
    failures=[]
    for p in scripts:
        try: ast.parse(p.read_text(encoding='utf-8-sig'), filename=str(p))
        except Exception as e: failures.append(f'{p.name}: {e}')
    record('PASS' if not failures else 'FAIL','Python syntax (source)',
           f'{len(scripts)-len(failures)}/{len(scripts)} files parse' + ('; '+str(failures[:4]) if failures else ''))
    for p in ('phase41_policy.py','phase41_unified_console.py','phase39_soc_dashboard.py'):
        record('PASS' if (root / p).is_file() else 'WARN', f'Source {p}', 'Present' if (root / p).is_file() else 'Not found in project root')

def check_policy(root, release):
    p = root/'phase41_policy.py'
    if not p.is_file():
        record('WARN','Policy unit tests','phase41_policy.py not found')
        return
    try:
        spec = importlib.util.spec_from_file_location('phase46_policy_under_test',p)
        mod = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = mod
        spec.loader.exec_module(mod)
        restrictive = mod.from_data({'mode':'allow_only','allowed_apps':['notepad.exe']})
        broad = mod.from_data({'mode':'exclude_listed','excluded_apps':['msedge.exe'], 'broad_scope_acknowledged':True})
        assert restrictive.includes(('notepad.exe',101))
        assert not restrictive.includes(('brave.exe',102))
        assert not restrictive.includes(None)
        assert broad.includes(('notepad.exe',103))
        assert not broad.includes(('msedge.exe',104))
        assert not broad.includes(None)
        for data in ({'mode':'exclude_listed','excluded_apps':['msedge.exe']}, {'mode':'allow_only','allowed_apps':['notepad.exe','NOTEPAD.exe']}, {'mode':'allow_only','allowed_apps':['../../x.exe']}):
            try: mod.from_data(data)
            except (ValueError,TypeError): pass
            else: raise AssertionError('Invalid policy accepted: '+str(data))
        record('PASS','Monitoring policy unit tests','Allow-only, exclusion, unknown context and invalid config checks passed (logic only)')
    except Exception as exc:
        record('FAIL','Monitoring policy unit tests',repr(exc))
    policies=list(root.glob('config/*policy*.json'))
    if release: policies+=list((release/'ProjectData'/'config').glob('*.json')) if (release/'ProjectData'/'config').is_dir() else []
    for f in policies:
        try:
            mod.load_policy(f)
            record('PASS','Active policy config '+f.name,'Policy parses and validates')
        except Exception as e:record('FAIL','Active policy config '+f.name,repr(e))
    record('WARN','Sensitive-field exclusion','Process-name policies cannot guarantee password-field privacy; manual restricted-scope review required')

def check_model(root, release):
    candidates=[root/'outputs/phase23/keyrecs_rf.joblib']
    if release:candidates.insert(0,release/'ProjectData/outputs/phase23/keyrecs_rf.joblib')
    for model in candidates:
        if model.is_file():
            digest=hashlib.sha256()
            with model.open('rb') as f:
                for chunk in iter(lambda:f.read(1024*1024), b''): digest.update(chunk)
            record('PASS','Trusted model file',f'{model.relative_to(root) if model.is_relative_to(root) else model}, bytes={model.stat().st_size}, sha256={digest.hexdigest()}')
            break
    else: record('FAIL','Trained model','No model found in expected source or packaged data path')
    for base in [root,release/'ProjectData' if release else None]:
        if base is None:continue
        metadata=base/'outputs/phase23/model_metadata.json'
        if metadata.exists():
            try:
                data=json.loads(metadata.read_text(encoding='utf-8'))
                record('PASS','Model metadata',f'{metadata}: calibrated={data.get("model_probabilities_calibrated")}, local training={data.get("local_windows_used_for_training")}')
            except Exception as e: record('FAIL','Model metadata',repr(e))
            break
    else: record('WARN','Model metadata','No model_metadata.json found')
    record('INFO','Model load safety','Joblib not loaded by audit (do not deserialize untrusted artifacts)')

def check_databases(root, release):
    bases=[root/'outputs']
    if release:bases.append(release/'ProjectData'/'outputs')
    dbs=[]
    for base in bases:
        if base.is_dir(): dbs+=list(base.glob('phase*/*.sqlite3'))+list(base.glob('phase*/*.db'))
    dbs=sorted(set(dbs))
    if not dbs:record('WARN','SQLite databases','No known SQLite databases found');return
    for path in dbs:
        try:
            # Open read-only and immutable to avoid WAL writes and modifying original files.
            con=sqlite3.connect(path.as_uri()+'?mode=ro', uri=True, timeout=3)
            try:
                integrity=con.execute('PRAGMA quick_check').fetchone()[0]
                tables=[r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
                counts={name:con.execute('SELECT count(*) FROM "'+name.replace('"','""')+'"').fetchone()[0] for name in tables}
                record('PASS' if integrity=='ok' else 'FAIL','SQLite '+path.name,f'quick_check={integrity}; tables={counts}')
                if 'sessions' in tables:
                    cols={r[1] for r in con.execute('PRAGMA table_info(sessions)')}
                    if 'status' in cols:
                        statuses=dict(con.execute('SELECT status, count(*) FROM sessions GROUP BY status'))
                        record('WARN' if any(str(s).upper()=='RECORDING' for s in statuses) else 'PASS', 'Session finalization '+path.name,str(statuses))
                if 'windows' in tables:
                    names={r[1] for r in con.execute('PRAGMA table_info(windows)')}
                    if 'rf_flag' in names:
                        bad=con.execute('SELECT count(*) FROM windows WHERE rf_flag NOT IN (0,1)').fetchone()[0]
                        record('FAIL' if bad else 'PASS','RF flags '+path.name,f'{bad} invalid flags')
            finally:con.close()
        except Exception as exc:record('FAIL','SQLite '+path.name,repr(exc))

def check_distribution(root, release):
    if not release:
        record('WARN','Packaged release','No dist_phase44/43/42/HIDSecurity folder found');return
    record('PASS','Release folder',str(release))
    for filename in ('HIDSecurity.exe','HIDSecurityAgent.exe','HIDSecuritySOC.exe'):
        p=get_executable(release,filename)
        record('PASS' if p else 'FAIL','Packaged '+filename,str(p) if p else 'Not found')
    p=release/'ProjectData'
    record('PASS' if p.exists() else 'WARN','Persistent ProjectData',str(p) if p.exists() else 'Missing')
    soc_log=p/'outputs/phase44/soc_startup.log'
    if soc_log.exists():
        text=soc_log.read_text(encoding='utf-8',errors='replace')
        if 'Traceback (most recent call last)' in text or '[PYI-' in text:
            record('WARN','Last SOC startup log','Contains traceback; may be stale. Live health smoke test is authoritative.')
        else:record('INFO','Last SOC startup log',f'Present, {len(text)} chars')

def health():
    try:
        with urllib.request.urlopen('http://127.0.0.1:8501/_stcore/health',timeout=1.2) as response:
            return response.status==200 and b'ok' in response.read(256).lower()
    except Exception:return False

def soc_smoke(root, release, timeout):
    if not release:
        record('WARN','SOC smoke test','Packaged release not found');return
    soc=get_executable(release,'HIDSecuritySOC.exe')
    if not soc:
        record('FAIL','SOC smoke test','HIDSecuritySOC.exe missing');return
    if health():
        record('WARN','SOC smoke test','Port 8501 already hosts a healthy Streamlit server; cannot prove it belongs to packaged SOC. Close existing SOC and rerun.')
        return
    sock=socket.socket();sock.settimeout(1)
    try:
        if sock.connect_ex(('127.0.0.1',8501))==0:
            record('WARN','SOC smoke test','Port 8501 in use; would not launch another server')
            return
    finally:sock.close()
    logdir=root/'outputs'/'phase46';logdir.mkdir(parents=True,exist_ok=True)
    logpath=logdir/'soc_smoke.log'
    flags=getattr(subprocess,'CREATE_NO_WINDOW',0)
    proc=None
    try:
        with logpath.open('w',encoding='utf-8') as fh:
            env=os.environ.copy()
            env.setdefault('HID_SOC_HOME',str(release/'ProjectData'))
            env['STREAMLIT_GLOBAL_DEVELOPMENT_MODE']='false'
            proc=subprocess.Popen([str(soc)],cwd=str(release/'ProjectData' if (release/'ProjectData').exists() else release),env=env,stdout=fh,stderr=subprocess.STDOUT,creationflags=flags)
            deadline=time.monotonic()+timeout
            while time.monotonic()<deadline:
                if health():record('PASS','Packaged SOC startup',f'Health endpoint ready; pid={proc.pid}; log={logpath.name}');break
                if proc.poll() is not None:
                    record('FAIL','Packaged SOC startup',f'Exited code={proc.returncode}; see {logpath}');break
                time.sleep(.45)
            else:record('FAIL','Packaged SOC startup',f'No health response after {timeout}s; see {logpath}')
    except Exception as e:record('FAIL','Packaged SOC startup',repr(e))
    finally:
        if proc is not None and proc.poll() is None:
            proc.terminate()
            try:proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                record('WARN','SOC process cleanup',f'PID {proc.pid} did not exit after terminate; no force kill attempted')
        record('INFO','SOC ownership','Test only terminated the specific SOC process it started; monitoring agent was not touched')

def check_privacy_source(root):
    candidates=[root/'phase41_employee_agent.py',root/'phase38_tray_agent.py']
    sources=[p.read_text(encoding='utf-8',errors='replace') for p in candidates if p.exists()]
    if not sources:record('WARN','Capture privacy source audit','Agent source not found');return
    joined='\n'.join(sources)
    record('INFO','Capture privacy static inspection',f'Agent source files={len(sources)}; this cannot prove absence of content logging')
    record('WARN','Privacy acceptance','No automated static test can demonstrate no plaintext capture across all Windows applications; requires authorized instrumentation and review')

def write_report(root):
    out=root/'outputs'/'phase46';out.mkdir(parents=True,exist_ok=True)
    summary=dict(Counter(item['status'] for item in RESULTS))
    payload={'timestamp_utc':datetime.now(timezone.utc).isoformat(),'summary':summary,'checks':RESULTS}
    (out/'audit_results.json').write_text(json.dumps(payload,indent=2),encoding='utf-8')
    lines=['# Phase 46 — Automated Research Release Audit','',f'Run at {payload["timestamp_utc"]}','',f'**Counts:** {summary}','',
           'The audit did not start keyboard monitoring, load joblib, modify the database, or test real keystrokes.','',
           '| Result | Test | Evidence |','|---|---|---|']
    for i in RESULTS:lines.append(f'| {i["status"]} | {i["name"].replace("|","/")} | {i["details"].replace("|","/").replace(chr(10)," ")[:240]} |')
    lines+=['','## Required human/independent acceptance (not automated)',
            '- Authorized background timing capture while an application has focus',
            '- Start/Pause/Resume/Stop and one-window tray restore workflow',
            '- Exclusion policy boundaries, browser password-field limitations, Win+R and console-host contexts',
            '- Physical HID-emulation detection and false-positive evaluation with recorded labels',
            '- SOC SHAP display, analyst review save/reload, export and browser rendering',
            '- Interrupted-session and sudden process-termination recovery',
            '- Clean Windows machine without Python installed; application code signing and antivirus scan',
            '- Organizational approval and privacy review before any employee deployment',
            '','**Passing this script is not production banking certification.**']
    (out/'audit_report.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    print('\nREPORT:',out/'audit_report.md')
    print('JSON:',out/'audit_results.json')
    print('SUMMARY:',summary)
    return summary

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--root',type=Path,default=ROOT)
    ap.add_argument('--release',type=Path,help='Explicit path to packaged HIDSecurity folder')
    ap.add_argument('--soc-timeout',type=int,default=30)
    ap.add_argument('--skip-soc',action='store_true',help='Skip executable SOC health smoke test')
    args=ap.parse_args();root=args.root.resolve();release=args.release.resolve() if args.release else locate_release(root)
    print('=== PHASE 46: SAFE AUTOMATED RELEASE AUDIT ===')
    print('Project:',root,'\nRelease:',release or 'NOT FOUND','\n')
    check_sources(root)
    check_policy(root,release)
    check_model(root,release)
    check_databases(root,release)
    check_distribution(root,release)
    check_privacy_source(root)
    if args.skip_soc:record('INFO','SOC smoke test','Skipped by user')
    else:soc_smoke(root,release,max(5,min(args.soc_timeout,120)))
    summary=write_report(root)
    return 2 if summary.get('FAIL',0) else 0

if __name__=='__main__':sys.exit(main())

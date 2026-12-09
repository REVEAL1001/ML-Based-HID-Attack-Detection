"""Phase 29: read-only integrity and research-validity audit for the CSP HID project.

Run from anywhere on Windows with Python 3.13. Reads saved artifacts but does not
load pickle/joblib, modify SQLite, access keys, monitor hardware, or retrain.
Only creates its OWN reports under outputs/phase29.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import math
import sqlite3
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FEATURES = [
    'mean_dwell_ms','median_dwell_ms','std_dwell_ms','mean_interval_ms',
    'median_interval_ms','std_interval_ms','iqr_interval_ms','mean_flight_ms',
    'median_flight_ms','negative_flight_fraction','long_interval_fraction'
]
REPORT = []
STATS = {}


def check(level, title, detail):
    REPORT.append({'status': level, 'check': title, 'detail': str(detail)})
    print(f'[{level}] {title}: {detail}')


def csv_data(path):
    import pandas as pd
    if not path.is_file():
        check('MISSING','File: ' + path.name, str(path.relative_to(ROOT)))
        return None
    try:
        df = pd.read_csv(path, low_memory=False)
        check('PASS','File: ' + path.name, f'{len(df)} rows')
        return df
    except Exception as exc:
        check('FAIL', 'Read CSV: ' + path.name, repr(exc))
        return None


def audit_feature_csv(name, filename, expected_label=None):
    import numpy as np
    import pandas as pd
    df = csv_data(ROOT / 'data' / 'processed' / filename)
    if df is None:
        return
    STATS[name + '_windows'] = len(df)
    missing = sorted(set(FEATURES) - set(df.columns))
    if missing:
        check('FAIL', name + ' features', 'missing: ' + ', '.join(missing))
        return
    vals = df[FEATURES].apply(pd.to_numeric, errors='coerce').to_numpy(dtype=float)
    invalid = int((~np.isfinite(vals)).any(axis=1).sum())
    check('PASS' if invalid == 0 else 'FAIL', name + ' finite features', f'{invalid} invalid rows')
    for frac in ('negative_flight_fraction', 'long_interval_fraction'):
        bad = int((~pd.to_numeric(df[frac], errors='coerce').between(0, 1)).sum())
        check('PASS' if not bad else 'FAIL', name + ' ' + frac, f'{bad} out-of-range rows')
    if 'key_pairs' in df:
        bad = int((pd.to_numeric(df['key_pairs'], errors='coerce') != 30).sum())
        check('PASS' if not bad else 'FAIL', name + ' 30-pair windows', f'{bad} invalid rows')
    cols = [c for c in ('session_id','device_id','window_id') if c in df]
    if len(cols) == 3:
        dup = int(df.duplicated(cols).sum())
        check('PASS' if dup == 0 else 'FAIL', name + ' unique window IDs', f'{dup} duplicates')
    if expected_label is not None:
        if 'label' not in df:
            check('WARN', name + ' labels', 'label column missing')
        else:
            incorrect = int((pd.to_numeric(df.label, errors='coerce') != expected_label).sum())
            check('PASS' if incorrect == 0 else 'FAIL', name + ' label consistency', f'{incorrect} unexpected labels')
    for col in ('participant_id','participant','run_id','session_id'):
        if col in df:
            STATS[name + '_' + col + 's'] = int(df[col].nunique(dropna=True))
    if name == 'attack':
        sc = next((x for x in ('scenario','condition','attack_scenario') if x in df), None)
        if sc:
            STATS['attack_scenarios'] = {str(k): int(v) for k,v in df[sc].value_counts().items()}
            check('PASS' if df[sc].nunique() >= 3 else 'WARN', 'Attack scenario coverage', STATS['attack_scenarios'])
        else:
            check('WARN', 'Attack scenario coverage', 'No scenario field found')


def audit_model():
    model = ROOT / 'outputs' / 'phase23' / 'keyrecs_rf.joblib'
    metadata = ROOT / 'outputs' / 'phase23' / 'model_metadata.json'
    if model.is_file():
        digest = hashlib.sha256()
        with model.open('rb') as f:
            for chunk in iter(lambda: f.read(1024*1024), b''):
                digest.update(chunk)
        STATS['model_sha256'] = digest.hexdigest()
        check('PASS', 'Saved RF artifact', f'{model.stat().st_size} bytes, SHA256 {digest.hexdigest()[:16]}...')
        check('INFO','Model safety','Not loading joblib during audit; joblib files must be trusted')
    else:
        check('FAIL','Saved RF artifact','Missing outputs/phase23/keyrecs_rf.joblib')
    if not metadata.is_file():
        check('WARN','Model metadata','Missing model_metadata.json')
        return
    try:
        data = json.loads(metadata.read_text(encoding='utf-8'))
    except Exception as exc:
        check('FAIL','Model metadata', repr(exc)); return
    check('PASS','Model metadata', 'Readable JSON')
    STATS['model_internal_group_holdout'] = data.get('internal_group_holdout')
    check('INFO','Training provenance', str(data.get('training_sources', 'Not stated')))
    check('PASS' if data.get('local_windows_used_for_training') is False else 'WARN',
          'Local test-data leakage declaration', str(data.get('local_windows_used_for_training','Not specified')))
    if data.get('model_probabilities_calibrated') is False:
        check('PASS','Calibration labeling','RF scores marked uncalibrated')
    else:
        check('WARN','Calibration labeling','No clear uncalibrated score declaration')
    if 'limitations' in data:
        check('PASS','Research limitations documented', f"{len(data['limitations'])} model limitations")


def audit_retrospective():
    import pandas as pd
    path = ROOT / 'outputs' / 'phase23' / 'scored_windows.csv'
    df = csv_data(path)
    if df is None:
        return
    STATS['historical_scored_windows'] = len(df)
    need = {'record_id','rf_flag','rf_hid_class_score_uncalibrated'}
    if not need.issubset(df.columns):
        check('FAIL','Historical score schema',f'Missing {sorted(need-set(df.columns))}')
        return
    duplicate = int(df.record_id.duplicated().sum())
    check('PASS' if not duplicate else 'FAIL','Historical record IDs',f'{duplicate} duplicates')
    scores = pd.to_numeric(df['rf_hid_class_score_uncalibrated'],errors='coerce')
    flags = pd.to_numeric(df['rf_flag'],errors='coerce')
    mismatch = int(((scores >= .5).astype(int) != flags).sum())
    invalid = int((~scores.between(0, 1)).sum())
    check('PASS' if not mismatch and not invalid else 'FAIL','Historical RF scores',f'{mismatch} flag inconsistencies, {invalid} invalid scores')
    STATS['historical_rf_alerts'] = int(flags.sum())
    shap_path = ROOT / 'outputs' / 'phase24' / 'explanations.json'
    if not shap_path.is_file():
        check('WARN','Historical SHAP','Missing Phase 24 explanations.json'); return
    try:
        raw = json.loads(shap_path.read_text(encoding='utf-8'))
        check('PASS','Historical SHAP JSON',f'Top-level type: {type(raw).__name__}')
    except Exception as exc:
        check('FAIL','Historical SHAP JSON',repr(exc))


def audit_sqlite():
    db_path = ROOT / 'outputs' / 'phase26' / 'live_monitor.sqlite3'
    if not db_path.is_file():
        check('WARN','Live SQLite database','No Phase 26 database yet'); return
    db = None
    try:
        db = sqlite3.connect(f'file:{db_path.as_posix()}?mode=ro',uri=True, timeout=8)
        integrity = db.execute('PRAGMA quick_check').fetchone()[0]
        check('PASS' if integrity == 'ok' else 'FAIL','SQLite quick_check',integrity)
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {'windows','sessions'}.issubset(tables):
            check('FAIL','Live schema',f'Missing {sorted({"windows","sessions"}-tables)}'); return
        cols = {r[1] for r in db.execute('PRAGMA table_info(windows)')}
        need = {'record_id','session_id','device_id','window_id','rf_score','rf_flag','explain_json','mapping_status','event_relation'}
        if not need.issubset(cols):
            check('FAIL','Live windows schema',f'Missing {sorted(need-cols)}'); return
        total,alerts,scored_sessions,tokens = db.execute('''SELECT COUNT(*),COALESCE(SUM(rf_flag),0), COUNT(DISTINCT session_id),COUNT(DISTINCT device_id) FROM windows''').fetchone()
        all_sessions = db.execute('SELECT COUNT(*) FROM sessions').fetchone()[0]
        status_counts = dict(db.execute('SELECT status,COUNT(*) FROM sessions GROUP BY status').fetchall())
        STATS.update(live_scored_windows=total,live_rf_alerts=alerts,live_scored_sessions=scored_sessions,live_device_tokens=tokens,live_registered_sessions=all_sessions,live_session_statuses=status_counts)
        check('PASS','Live session inventory',f'{all_sessions} registered, {scored_sessions} scored, statuses {status_counts}')
        orphan = db.execute('''SELECT COUNT(*) FROM windows w LEFT JOIN sessions s ON s.session_id=w.session_id WHERE s.session_id IS NULL''').fetchone()[0]
        check('PASS' if orphan == 0 else 'FAIL','Live orphan windows',f'{orphan} records lack a registered session')
        duplicates = db.execute('SELECT COUNT(*) FROM (SELECT session_id,device_id,window_id FROM windows GROUP BY 1,2,3 HAVING COUNT(*)>1)').fetchone()[0]
        check('PASS' if duplicates == 0 else 'FAIL','Live duplicate windows',f'{duplicates} duplicated identity groups')
        mismatch = db.execute('SELECT COUNT(*) FROM windows WHERE rf_score < 0 OR rf_score > 1 OR rf_score IS NULL OR rf_flag NOT IN (0,1) OR (rf_score >= 0.5) != rf_flag').fetchone()[0]
        check('PASS' if mismatch == 0 else 'FAIL','Live RF flag consistency',f'{mismatch} invalid scores or mismatched flags')
        pending = db.execute("SELECT COUNT(*) FROM windows w JOIN sessions s ON s.session_id=w.session_id WHERE s.status='STOPPED' AND (w.mapping_status='PENDING' OR w.event_relation='PENDING')").fetchone()[0]
        check('PASS' if pending == 0 else 'WARN','Stopped-session context finalized',f'{pending} pending rows')
        stop_invalid = db.execute("SELECT COUNT(*) FROM sessions WHERE (status='STOPPED' AND stopped_utc IS NULL) OR (status='RECORDING' AND stopped_utc IS NOT NULL)").fetchone()[0]
        check('PASS' if stop_invalid == 0 else 'WARN','Session timestamp consistency',f'{stop_invalid} unexpected status/timestamp combinations')
        missing_exp = db.execute('SELECT COUNT(*) FROM windows WHERE rf_flag=1 AND (explain_json IS NULL OR trim(explain_json) = ?)', ('',)).fetchone()[0]
        check('PASS' if missing_exp == 0 else 'WARN','Live SHAP coverage',f'{missing_exp} flagged windows without explanation')
        bad_exp = 0; bad_reconstruction = 0; checked = 0; max_delta = 0
        for score, exp in db.execute('SELECT rf_score,explain_json FROM windows WHERE explain_json IS NOT NULL'):
            try:
                obj = json.loads(exp)
                vals = obj['contributions']
                expected = float(obj['baseline'])
                result = expected + sum(float(x['shap_value']) for x in vals)
                delta = abs(result-float(score))
                max_delta=max(max_delta, delta)
                checked+=1
                if not math.isfinite(delta) or delta>1e-4 or len(vals)!=len(FEATURES):
                    bad_reconstruction+=1
            except (ValueError,TypeError,KeyError):
                bad_exp+=1
        check('PASS' if bad_exp==0 and bad_reconstruction==0 else 'FAIL','Live SHAP reconstruction', f'{checked} checked; {bad_exp} malformed; {bad_reconstruction} mismatches; max error {max_delta:.8g}')
        check('INFO','Live alert ground truth','Live RF alerts have no verified operator labels; alert proportion is NOT detection accuracy')
    except sqlite3.Error as exc:
        check('FAIL','Live SQLite read',repr(exc))
    finally:
        if db is not None:
            db.close()



def audit_reviews():
    path = ROOT / 'outputs' / 'phase25' / 'analyst_reviews.sqlite3'
    if not path.is_file():
        check('WARN','Analyst reviews SQLite','No saved review database found')
        return
    con = None
    try:
        con = sqlite3.connect(f'file:{path.as_posix()}?mode=ro', uri=True, timeout=8)
        table_names = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if 'reviews' not in table_names:
            check('FAIL','Analyst reviews schema','Missing reviews table'); return
        cols = {r[1] for r in con.execute('PRAGMA table_info(reviews)')}
        required = {'record_id','status','note','reviewed_utc'}
        if not required.issubset(cols):
            check('FAIL','Analyst reviews schema',f'Missing {sorted(required-cols)}'); return
        total=con.execute('SELECT COUNT(*) FROM reviews').fetchone()[0]
        bad=con.execute('SELECT COUNT(*) FROM reviews WHERE length(trim(record_id))=0 OR length(trim(status))=0').fetchone()[0]
        STATS['saved_analyst_reviews']=total
        check('PASS' if not bad else 'FAIL','Analyst review persistence',f'{total} saved; {bad} empty identifiers/statuses')
        check('INFO','Analyst review export','CSV download must still be manually tested in Streamlit; audit checks persisted rows only')
    except sqlite3.Error as exc:
        check('FAIL','Analyst SQLite read',repr(exc))
    finally:
        if con is not None:
            con.close()

def audit_code():
    for filename in ('phase17_auto_collector.py','phase23_detection_engine.py','phase24_shap_explain.py','phase26_live_monitor.py','phase28_soc_dashboard.py'):
        path=ROOT/filename
        if not path.is_file():
            check('MISSING','Source code: '+filename,'Missing'); continue
        try:
            compile(path.read_text(encoding='utf-8'), str(path),'exec')
            check('PASS','Python syntax: '+filename,'compiles')
        except (SyntaxError, UnicodeError) as exc:
            check('FAIL','Python syntax: '+filename,repr(exc))
    live = ROOT/'phase26_live_monitor.py'
    if live.is_file():
        src=live.read_text(encoding='utf-8')
        check('INFO','Live inference architecture','Worker queue present' if 'queue.Queue(' in src else 'No worker queue found')
        check('WARN','Interrupted-stop recovery','Unexpected process termination can leave sessions RECORDING; verify recovery policy')
        check('WARN','Scoring latency','No independently measured end-to-end latency or missed-window benchmark supplied')
    dashboard=ROOT/'phase28_soc_dashboard.py'
    if dashboard.is_file():
        src=dashboard.read_text(encoding='utf-8')
        if 'LIMIT ?' in src or 'limit=1000' in src:
            check('INFO','Dashboard investigation scope','Investigation view is bounded to recent rows; do not present as entire alert history')


def main():
    global ROOT
    parser=argparse.ArgumentParser(description='Phase 29 read-only CSP audit')
    parser.add_argument('--root',type=Path,default=ROOT,help='CSP project folder (default script folder)')
    args=parser.parse_args()
    ROOT=args.root.resolve()
    print('=== PHASE 29: INTEGRITY & RESEARCH AUDIT ===')
    print('Project:',ROOT)
    print('Read-only against all existing datasets, models and SQLite files.\n')
    audit_code()
    audit_model()
    for name,filename,label in [
        ('keyrecs','human_features.csv',None),
        ('synthetic','machine_features.csv',None),
        ('human','phase17_benign_auto.csv',0),
        ('attack','phase19_attack_lab.csv',1),
    ]:
        audit_feature_csv(name,filename,label)
    audit_retrospective()
    audit_sqlite()
    audit_reviews()
    failures=sum(x['status']=='FAIL' for x in REPORT)
    warnings=sum(x['status']=='WARN' for x in REPORT)
    missing=sum(x['status']=='MISSING' for x in REPORT)
    check('INFO','Generalization limitation','Existing physical tests involve one Flipper Zero; internal holdout includes familiar synthetic scenario families')
    check('INFO','Security assessment limit','Static checks and database integrity are not a penetration test, privacy proof, latency benchmark, or production certification')
    out=ROOT/'outputs'/'phase29'
    out.mkdir(parents=True,exist_ok=True)
    data={'generated_utc':datetime.now(timezone.utc).isoformat(), 'project':str(ROOT), 'checks': REPORT,'statistics':STATS,
          'summary':{'failures':failures,'warnings':warnings,'missing':missing},
          'note':'Audit observed existing artifacts only. No training, lab capture or hardware tests performed.'}
    (out/'audit_results.json').write_text(json.dumps(data,indent=2,ensure_ascii=False,default=str),encoding='utf-8')
    lines=['# Phase 29 — HID Detection Project Audit','',
           f"Generated UTC: {data['generated_utc']}", '',
           f'**Checks:** {len(REPORT)} | **Failures:** {failures} | **Warnings:** {warnings} | **Missing:** {missing}', '',
           'This audit does not certify production security or generalization. It did not load the model or collect any keyboard content.','',
           '## Findings','']
    for item in REPORT:
        lines.append(f"- **{item['status']} — {item['check']}:** {item['detail']}")
    lines.extend(['','## Recorded metrics','', '```json',json.dumps(STATS,indent=2,ensure_ascii=False,default=str),'```',
                  '','## Next engineering checks','',
                  '1. Verify abnormal shutdown and session recovery on Windows.','2. Benchmark event loss and scoring latency with benign authorized lab inputs.',
                  '3. Verify analyst notes persist and exports match SQLite records.','4. Assess unseen-scenario and unfamiliar-device generalization; pilot results are not production metrics.',
                  '5. Keep data provenance, synthetic and physical findings, and privacy limitations explicit in dissertation.'])
    (out/'audit_report.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    print('\n=== AUDIT SUMMARY ===')
    print(f'Failures: {failures} | Warnings: {warnings} | Missing: {missing}')
    print('Report:',out/'audit_report.md')
    print('Machine-readable:',out/'audit_results.json')
    if failures:
        print('RESULT: Issues identified; inspect report before claiming release readiness.')
    else:
        print('RESULT: No checked integrity failures. Warnings/limitations still require review.')


if __name__=='__main__':
    main()

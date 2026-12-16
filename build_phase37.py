"""Phase 37 Windows onedir EXE builder for the user's tested Phase 36 CSP tree.

Run from CSP with Python 3.13. Never changes originals or source datasets.
"""
from __future__ import annotations
import argparse
import hashlib
import os
from pathlib import Path
import py_compile
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
STAGE = ROOT / '_phase37_build' / 'staged_sources'
BUILD = ROOT / '_phase37_build'
RELEASE = ROOT / 'dist_phase37' / 'HIDSecurity'
SOURCES = ['phase17_auto_collector.py', 'phase23_detection_engine.py',
           'phase26_live_monitor.py', 'phase30_live_monitor.py',
           'phase33_background_agent.py', 'phase34_tray_agent.py',
           'phase36_hardened_agent.py', 'phase28_soc_dashboard.py']
ROOT_PATCH = 'ROOT = Path(__file__).resolve().parent'
ROOT_NEW = 'ROOT = Path(os.environ.get("HID_SOC_HOME", str(Path(__file__).resolve().parent))).resolve()'


def prepare():
    missing = [p for p in SOURCES if not (ROOT / p).is_file()]
    model = ROOT / 'outputs' / 'phase23' / 'keyrecs_rf.joblib'
    scored = ROOT / 'outputs' / 'phase23' / 'scored_windows.csv'
    if not model.is_file():
        missing.append('outputs/phase23/keyrecs_rf.joblib')
    if not scored.is_file():
        missing.append('outputs/phase23/scored_windows.csv')
    if missing:
        raise SystemExit('Missing CSP files:\n  ' + '\n  '.join(missing))
    STAGE.mkdir(parents=True, exist_ok=True)
    for name in SOURCES:
        content = (ROOT / name).read_text(encoding='utf-8')
        if name in ('phase23_detection_engine.py', 'phase26_live_monitor.py',
                    'phase30_live_monitor.py', 'phase36_hardened_agent.py',
                    'phase28_soc_dashboard.py'):
            if content.count(ROOT_PATCH) != 1:
                raise SystemExit(f'Cannot safely patch {name}: expected exactly one ROOT expression.')
            if name in ('phase28_soc_dashboard.py', 'phase23_detection_engine.py'):
                content = content.replace('from pathlib import Path', 'from pathlib import Path\nimport os', 1)
            content = content.replace(ROOT_PATCH, ROOT_NEW, 1)
        path = STAGE / name
        path.write_text(content, encoding='utf-8')
        py_compile.compile(str(path), doraise=True)
    for name in ('phase37_agent_entry.py', 'phase37_soc_entry.py', 'phase37_launcher.py'):
        shutil.copy2(ROOT / name, STAGE / name)
        py_compile.compile(str(STAGE / name), doraise=True)
    data = RELEASE / 'ProjectData'
    data.mkdir(parents=True, exist_ok=True)
    (data / 'outputs' / 'phase23').mkdir(parents=True, exist_ok=True)
    (data / 'outputs' / 'phase24').mkdir(parents=True, exist_ok=True)
    (data / 'outputs' / 'phase25').mkdir(parents=True, exist_ok=True)
    (data / 'outputs' / 'phase26').mkdir(parents=True, exist_ok=True)
    (data / 'outputs' / 'phase36').mkdir(parents=True, exist_ok=True)
    (data / 'data' / 'processed').mkdir(parents=True, exist_ok=True)
    # The model is needed at runtime; historical SQLite and raw typing datasets are deliberately excluded.
    for relative in ('outputs/phase23/keyrecs_rf.joblib',
                     'outputs/phase23/model_metadata.json',
                     'outputs/phase23/scored_windows.csv',
                     'outputs/phase24/explanations.json'):
        src = ROOT / relative
        if src.is_file():
            dest = data / relative
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dest)
    digest = hashlib.sha256((data / 'outputs/phase23/keyrecs_rf.joblib').read_bytes()).hexdigest()
    (data / 'MODEL_SHA256.txt').write_text(digest + '  keyrecs_rf.joblib\n', encoding='utf-8')
    (RELEASE / 'Start_HID_SOC.cmd').write_text('@echo off\r\ncd /d "%~dp0"\r\nstart "" "%~dp0Launcher\\HIDSecurity.exe"\r\n', encoding='utf-8')
    (RELEASE / 'README_FIRST.txt').write_text(
        'PHASE 37 RESEARCH BUILD (NOT BANKING PRODUCTION)\n'
        'Start_HID_SOC.cmd launches a LOCAL dashboard and visible consent-controlled monitor.\n'
        'Monitoring is STOPPED by default; allowlisted app is Notepad only.\n'
        'Each component is in its own PyInstaller onedir folder. Do not move only the EXEs.\n'
        'The writable ProjectData directory contains the locally trusted model and demo reports.\n'
        'Historical live databases and raw datasets are NOT included. Back up ProjectData before replacing a build.\n'
        'The SOC is bound to 127.0.0.1 only; it does NOT provide user authentication.\n'
        'Do not use this research prototype for real banking/employee monitoring.\n', encoding='utf-8')
    print('Prepared isolated sources and release layout:', RELEASE)
    print('Model SHA-256:', digest)
    print('Historical SQLite databases and raw datasets were NOT copied.')


def bundle():
    if os.name != 'nt':
        raise SystemExit('Build the Windows EXEs on Windows, with the supplied Python 3.13 interpreter.')
    try:
        import PyInstaller  # noqa: F401
    except ImportError as exc:
        raise SystemExit('PyInstaller missing. Install with: python -m pip install pyinstaller') from exc
    tasks = [
        ('Agent', 'HIDSecurityAgent', 'phase37_agent_entry.py',
         ['--paths', str(STAGE), '--collect-submodules', 'sklearn',
          '--collect-submodules', 'shap', '--hidden-import', 'phase36_hardened_agent']),
        ('SOC', 'HIDSecuritySOC', 'phase37_soc_entry.py',
         ['--collect-all', 'streamlit', '--copy-metadata', 'streamlit',
          '--collect-submodules', 'streamlit',
          '--add-data', f'{STAGE / "phase28_soc_dashboard.py"}:.']),
        ('Launcher', 'HIDSecurity', 'phase37_launcher.py', ['--windowed']),
    ]
    for folder, name, entry, extras in tasks:
        print('\nBUILDING', name, flush=True)
        temporary = BUILD / ('dist_' + folder)
        cmd = [sys.executable, '-m', 'PyInstaller', '--noconfirm', '--clean', '--onedir',
               '--name', name, '--distpath', str(temporary),
               '--workpath', str(BUILD / ('work_' + folder)),
               '--specpath', str(BUILD / 'spec'),
               *extras, str(STAGE / entry)]
        subprocess.run(cmd, cwd=str(ROOT), check=True)
        produced = temporary / name
        target = RELEASE / folder
        if target.exists():
            # Never delete ProjectData or prior runtime database; only replace binary directories.
            shutil.rmtree(target)
        shutil.copytree(produced, target)
    print('\nEXE BUILD COMPLETE:', RELEASE)
    print('TEST on Windows: Start_HID_SOC.cmd; follow PHASE37_README.txt.')


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('--prepare-only', action='store_true', help='Stage sources and check inputs; no EXE build')
    args = p.parse_args()
    prepare()
    if not args.prepare_only:
        bundle()

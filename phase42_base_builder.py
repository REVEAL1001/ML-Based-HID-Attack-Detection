"""Windows-only PyInstaller build for the Phase 41 unified research monitor.

Copies tested CSP sources into isolated staging; never edits the originals.
Produces three onedir executables, launched via one HIDSecurity.exe.
"""
from __future__ import annotations
import argparse, hashlib, json, os, py_compile, shutil, subprocess, sys, zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
STAGE = ROOT / '_phase42_build' / 'source'
BUILD = ROOT / '_phase42_build'
RELEASE = ROOT / 'dist_phase42' / 'HIDSecurity'
MODULES = ['runtime_checks.py', 'device_activity.py', 'phase17_auto_collector.py', 'phase23_detection_engine.py',
           'phase26_live_monitor.py', 'phase30_live_monitor.py',
           'phase33_background_agent.py', 'phase34_tray_agent.py',
           'phase38_tray_agent.py', 'phase41_policy.py',
           'phase41_employee_agent.py', 'phase41_unified_console.py',
           'phase39_soc_dashboard.py']
ROOT_EXPRESSION = 'ROOT = Path(__file__).resolve().parent'
ROOT_ENV = 'ROOT = Path(os.environ.get("HID_SOC_HOME", str(Path(__file__).resolve().parent))).resolve()'


def exact_replace(content: str, old: str, new: str, filename: str) -> str:
    if content.count(old) != 1:
        raise RuntimeError(f'{filename}: expected one instance of {old[:70]!r}, found {content.count(old)}; source changed, not patched.')
    return content.replace(old, new, 1)


def stage_sources(*, include_history=True):
    missing = [name for name in MODULES if not (ROOT / name).is_file()]
    model = ROOT / 'outputs' / 'phase23' / 'keyrecs_rf.joblib'
    if not model.is_file():
        missing.append('outputs/phase23/keyrecs_rf.joblib')
    if missing:
        raise SystemExit('MISSING REQUIRED FILES in CSP:\n  ' + '\n  '.join(missing) +
                         '\nCopy Phase 41 sources and trusted trained model to CSP, then retry.')
    STAGE.mkdir(parents=True, exist_ok=True)
    patched_root = {'phase23_detection_engine.py','phase26_live_monitor.py',
                    'phase30_live_monitor.py','phase41_employee_agent.py',
                    'phase41_unified_console.py','phase39_soc_dashboard.py'}
    for name in MODULES:
        content = (ROOT / name).read_text(encoding='utf-8')
        if name in patched_root:
            if name in ('phase39_soc_dashboard.py','phase23_detection_engine.py'):
                content = exact_replace(content, 'from pathlib import Path',
                        'from pathlib import Path\nimport os', name)
            content = exact_replace(content, ('ROOT=Path(__file__).resolve().parent' if name == 'phase41_unified_console.py' else ROOT_EXPRESSION), ROOT_ENV, name)
        if name == 'phase41_unified_console.py':
            content = patch_console(content)
        target = STAGE / name
        target.write_text(content, encoding='utf-8')
        py_compile.compile(str(target), doraise=True)
    for name in ['phase42_agent_entry.py','phase42_soc_entry.py','phase42_console_entry.py']:
        shutil.copy2(ROOT / name, STAGE / name)
        py_compile.compile(str(STAGE/name), doraise=True)
    init_data(model, include_history=include_history)
    print('PREPARED:', STAGE)
    print('MODEL SHA256:', hashlib.sha256(model.read_bytes()).hexdigest())


def patch_console(content: str) -> str:
    name = 'phase41_unified_console.py'
    content = exact_replace(content, "AGENT=ROOT/'phase41_employee_agent.py'",
        "AGENT=ROOT.parent/'Agent'/'HIDSecurityAgent.exe'",name)
    content = exact_replace(content, "SOC=ROOT/'phase39_soc_dashboard.py'",
        "SOC=ROOT.parent/'SOC'/'HIDSecuritySOC.exe'",name)
    content = exact_replace(content, "TRAY_SOURCE=ROOT/'phase38_tray_agent.py'",
        "TRAY_SOURCE=Path(getattr(sys,'_MEIPASS',str(ROOT)))/'phase38_tray_agent.py'",name)
    content = exact_replace(content, "COLLECTOR_SOURCE=ROOT/'phase17_auto_collector.py'",
        "COLLECTOR_SOURCE=Path(getattr(sys,'_MEIPASS',str(ROOT)))/'phase17_auto_collector.py'",name)
    content = exact_replace(content, "BASE_SOURCE=ROOT/'phase33_background_agent.py'",
        "BASE_SOURCE=Path(getattr(sys,'_MEIPASS',str(ROOT)))/'phase33_background_agent.py'",name)
    old = "required=[ROOT/'phase38_tray_agent.py',ROOT/'phase41_policy.py',ROOT/'phase33_background_agent.py',ROOT/'phase30_live_monitor.py']"
    content = exact_replace(content, old, 'required=[AGENT]', name)
    content = exact_replace(content, '[sys.executable,str(AGENT)]', '[str(AGENT)]',name)
    content = exact_replace(content, "[sys.executable,'-m','streamlit','run',str(SOC),\n                 '--server.address','127.0.0.1','--server.port','8501',\n                 '--server.headless','true']", "[str(SOC)]", name)
    # Align dashboard ownership with single-app experience; close dashboard
    # on normal unified-console exit only if this console started it.
    content = exact_replace(content, '        else:self.destroy()\n',
        '        else:self._close_console_and_owned_soc()\n', name)
    content = exact_replace(content, '        if not agent_hwnd():return self.destroy()\n',
        '        if not agent_hwnd():return self._close_console_and_owned_soc()\n', name)
    end_marker = "if __name__=='__main__':App().mainloop()"
    helper = '''    def _close_console_and_owned_soc(self):
        # Shut down only the SOC process created by THIS console, not an unrelated
        # manually-started Streamlit instance already listening on localhost.
        proc = self.soc_process
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=4)
            except (OSError, subprocess.TimeoutExpired):
                pass
        self.destroy()

'''
    content = exact_replace(content,end_marker,helper+end_marker,name)
    return content


def init_data(model:Path, *, include_history=True):
    data = RELEASE / 'ProjectData'
    for dirname in ('outputs/phase23','outputs/phase24','outputs/phase25',
                    'outputs/phase26','outputs/phase36','data/processed','config'):
        (data / dirname).mkdir(parents=True,exist_ok=True)
    for rel in ('outputs/phase23/keyrecs_rf.joblib',
                'outputs/phase23/model_metadata.json',
                'outputs/phase23/scored_windows.csv',
                'outputs/phase24/explanations.json'):
        if not include_history and rel.endswith(('scored_windows.csv', 'explanations.json')):
            continue
        src = ROOT / rel
        dst = data / rel
        if src.is_file() and not dst.exists():
            shutil.copy2(src,dst)
    # Preserve settings between rebuilds; start restrictive if no config exists.
    config = data / 'config' / 'monitoring_allowlist.json'
    if not config.exists():
        import importlib.util
        spec = importlib.util.spec_from_file_location('phase41_policy', ROOT/'phase41_policy.py')
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
        config.write_text(json.dumps(module.default_data(),indent=2),encoding='utf-8')
    digest = hashlib.sha256((data/'outputs/phase23/keyrecs_rf.joblib').read_bytes()).hexdigest()
    (data/'MODEL_SHA256.txt').write_text(digest+'  keyrecs_rf.joblib\n',encoding='utf-8')
    (RELEASE/'Start_HIDSecurity.cmd').write_text(
        '@echo off\r\ncd /d "%~dp0"\r\nstart "" "%~dp0Console\\HIDSecurity.exe"\r\n',encoding='utf-8')
    (RELEASE/'README_FIRST.txt').write_text(
        'HID Security Phase 42 - Experimental research build. NOT for production banking.\n'
        'Double-click Start_HIDSecurity.cmd or Console\\HIDSecurity.exe.\n'
        'The console starts the monitoring ENGINE in STOPPED mode. Click Start to opt in.\n'
        'One Start/Stop control covers all keyboard sources, respecting the selected app-scope policy.\n'
        'Default policy: allow_only with Notepad. Broad scope requires an explicit warning acknowledgment.\n'
        'ProjectData is writable and contains the trusted model, config and new local results.\n'
        'No historical SQLite databases are distributed by this builder.\n'
        'Do not move individual EXEs out of their folders. Do not replace ProjectData on upgrades.\n'
        'SOC dashboard is localhost-only and has no login/authentication.\n'
        'Process exclusions cannot identify password fields, browser tabs, Win+R, or prevent process impersonation.\n'
        'No real employee monitoring or sensitive input. Use harmless authorized lab test material only.\n',
        encoding='utf-8')


def run_pyinstaller(folder:str, name:str, entry:str, extra:list[str]):
    tmp = BUILD / ('build_' + folder)
    cmd=[sys.executable,'-m','PyInstaller','--noconfirm','--clean','--onedir',
         '--name',name,'--distpath',str(tmp),
         '--workpath',str(BUILD/('work_'+folder)),
         '--specpath',str(BUILD/'spec'), '--paths',str(STAGE),
         *extra,str(STAGE/entry)]
    print('\nBUILDING:', name,flush=True)
    subprocess.run(cmd,cwd=STAGE,check=True)
    target=RELEASE/folder
    if target.exists(): shutil.rmtree(target)
    shutil.copytree(tmp/name,target)


def build():
    if os.name != 'nt':
        raise SystemExit('Windows EXEs must be compiled on Windows. Use --prepare-only to stage/check on other systems.')
    try:import PyInstaller
    except ImportError:raise SystemExit('Install PyInstaller in your Python environment.')
    run_pyinstaller('Agent','HIDSecurityAgent','phase42_agent_entry.py',[
        '--collect-submodules','sklearn','--collect-submodules','shap',
        '--hidden-import','phase41_employee_agent'])
    run_pyinstaller('SOC','HIDSecuritySOC','phase42_soc_entry.py',[
        '--hidden-import','device_activity','--collect-all','streamlit','--copy-metadata','streamlit',
        '--collect-submodules','streamlit',
        '--add-data',f'{STAGE/"phase39_soc_dashboard.py"}:.'])
    run_pyinstaller('Console','HIDSecurity','phase42_console_entry.py',[
        '--windowed','--hidden-import','phase41_unified_console',
        '--add-data',f'{STAGE/"phase38_tray_agent.py"}:.',
        '--add-data',f'{STAGE/"phase17_auto_collector.py"}:.',
        '--add-data',f'{STAGE/"phase33_background_agent.py"}:.'])
    print('BUILD COMPLETE:',RELEASE)
    print('This build needs Windows acceptance testing before release.')


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--prepare-only',action='store_true')
    args=p.parse_args()
    stage_sources()
    if not args.prepare_only:build()
if __name__=='__main__':main()

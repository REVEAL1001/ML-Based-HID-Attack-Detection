"""Phase 46 one-command safe workflow: patch dashboard, rebuild (if safe), audit.

Never force-stops processes, captures input, deletes databases, or commits to Git.
If old EXEs are running, skips the destructive rebuild and continues static audits.
"""
from __future__ import annotations
import argparse, json, os, pathlib, subprocess, sys

ROOT=pathlib.Path(__file__).resolve().parent
PY=sys.executable

def run(args):
    print('\nRUN:', ' '.join(str(a) for a in args),flush=True)
    return subprocess.run([str(a) for a in args],cwd=str(ROOT),check=False).returncode

def active_release_processes():
    if os.name!='nt': return []
    # CIM is read-only; inspect the exact executable location rather than process names.
    cmd=['powershell','-NoProfile','-NonInteractive','-Command',
         '$ErrorActionPreference="SilentlyContinue"; '+
         'Get-CimInstance Win32_Process | Where-Object { '+
         '$_.ExecutablePath -like "*\\CSP\\dist_phase44\\HIDSecurity\\*" -or '+
         '$_.ExecutablePath -like "*\\CSP\\dist_phase43\\HIDSecurity\\*" } | '+
         'Select-Object ProcessId,ExecutablePath | ConvertTo-Json -Compress']
    try:
        proc=subprocess.run(cmd,capture_output=True,text=True,timeout=12)
        if proc.returncode!=0 or not proc.stdout.strip():return []
        data=json.loads(proc.stdout)
        return data if isinstance(data,list) else [data]
    except Exception:return []

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--skip-build', action='store_true')
    parser.add_argument('--skip-polish', action='store_true')
    parser.add_argument('--skip-soc', action='store_true')
    args=parser.parse_args()
    print('=== PHASE 46: ONE-COMMAND FINALIZATION ===',flush=True)
    print('Workspace:',ROOT,flush=True)
    if not args.skip_polish:
        if run([PY,ROOT/'phase46_polish_soc.py']):
            print('WARNING: SOC source polish failed. Continuing with checks.',flush=True)
    if not args.skip_build:
        builder=ROOT/'build_phase44.py'
        active=active_release_processes()
        if active:
            print('WARNING: Previous EXEs still running. Refusing to rebuild/delete locked DLLs:',active,flush=True)
        elif not builder.is_file():
            print('WARNING: build_phase44.py missing; skipping packaging build.',flush=True)
        else:
            rc=run([PY,builder])
            if rc:print('WARNING: Windows build failed, proceeding to audit. Exit code:',rc,flush=True)
    return run([PY,ROOT/'phase46_audit.py']+(['--skip-soc'] if args.skip_soc else []))

if __name__=='__main__':sys.exit(main())

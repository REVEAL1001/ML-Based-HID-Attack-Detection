"""Phase 41 policy-controlled visible research monitor built on Phase 38 tray agent.

Default: Notepad-only capture. Alternative exclude-list mode is explicitly opt-in. Foreground-app checks fail closed. No typed text or key
identity is written by this module. Never use on real banking systems.

Integration is additive: imports the already tested Phase 34 UI and Phase 33
background engine, without changing existing historical records or model.
"""
from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
from datetime import datetime, timedelta, timezone
from pathlib import Path
import os
import sqlite3
from contextlib import closing
import json
import re
import phase41_policy as scope_policy

if os.name != 'nt':
    raise SystemExit('Phase 36 requires Windows.')

import phase38_tray_agent as tray

ROOT = Path(__file__).resolve().parent
AUDIT_DB = ROOT / 'outputs' / 'phase36' / 'control_audit.sqlite3'
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000

CONFIG_PATH = ROOT / 'config' / 'monitoring_allowlist.json'
VALID_APP = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._+-]{0,95}\.exe$', re.I)

def read_allowlist():
    """Missing config gets Notepad-only. Malformed config prevents capture."""
    if not CONFIG_PATH.exists():
        return ['notepad.exe']
    try:
        raw = json.loads(CONFIG_PATH.read_text(encoding='utf-8'))
        names = raw['allowed_apps']
        if not isinstance(names, list) or not (1 <= len(names) <= 30):
            raise ValueError('expected between 1 and 30 allowed_apps')
        if any(not isinstance(n, str) or not VALID_APP.fullmatch(n) for n in names):
            raise ValueError('invalid executable basename')
        result = list(dict.fromkeys(name.lower() for name in names))
        if len(result) != len(names):
            raise ValueError('duplicate allowlist entries')
        return result
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise SystemExit(f'FAIL CLOSED: invalid allowlist config {CONFIG_PATH}: {exc}. '
                         'Correct it using the settings editor; monitoring was not started.')


kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
user32 = ctypes.WinDLL('user32', use_last_error=True)
user32.GetForegroundWindow.argtypes = []
user32.GetForegroundWindow.restype = wintypes.HWND
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetWindowThreadProcessId.restype = wintypes.DWORD
kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.CloseHandle.restype = wintypes.BOOL


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def audit_db():
    AUDIT_DB.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(AUDIT_DB, timeout=10)
    connection.execute('PRAGMA busy_timeout=10000')
    connection.execute('''CREATE TABLE IF NOT EXISTS control_events (
        event_id INTEGER PRIMARY KEY AUTOINCREMENT,
        happened_utc TEXT NOT NULL,
        session_id TEXT,
        event_type TEXT NOT NULL CHECK(event_type IN (
            'START', 'PAUSE', 'RESUME', 'STOP', 'EXIT'))
    )''')
    connection.commit()
    return connection


def log_control(event, session=None):
    # Only the session token and action are stored; no foreground app or text.
    with closing(audit_db()) as con, con:
        con.execute('INSERT INTO control_events (happened_utc, session_id, event_type) VALUES (?, ?, ?)',
                    (utc_now(), session, event))
        con.commit()
    print('CONTROL AUDIT:', event, flush=True)


def foreground_program():
    """Return process basename, or None when Windows cannot verify it.

    This is an app-scope usability safeguard, NOT password-field identification,
    strong executable identity verification, or a tamper-proof security boundary.
    """
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return None
    pid = wintypes.DWORD(0)
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if not pid.value:
        return None
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
    if not handle:
        return None
    try:
        size = wintypes.DWORD(32768)
        path = ctypes.create_unicode_buffer(size.value)
        if not kernel32.QueryFullProcessImageNameW(handle, 0, path, ctypes.byref(size)):
            return None
        return (os.path.basename(path.value).casefold(), int(hwnd)) if path.value else None
    finally:
        kernel32.CloseHandle(handle)


class ControlledLab(tray.base.BackgroundLab):
    def __init__(self, scorer, policy):
        super().__init__(scorer)
        self.policy = policy
        self.last_scope = None
        self.suppressed_events = 0

    def start(self, condition):
        if self.running:
            return
        super().start(condition)
        self.last_scope = None
        self.suppressed_events = 0
        log_control('START', self.session_id)
        self.say('MONITORING: ' + self.policy.mode + '. Harmless lab typing only; pause for confidential fields.')

    def pause_or_resume(self):
        if not self.running:
            return
        super().pause_or_resume()
        self.last_scope = None
        log_control('PAUSE' if self.paused_by_user else 'RESUME', self.session_id)

    def stop(self):
        was_running = self.running
        session = self.session_id if was_running else None
        # stop drains pending scores and finalizes PnP mapping.
        super().stop()
        if was_running:
            log_control('STOP', session)
            print(f'PRIVACY: Ignored {self.suppressed_events} out-of-scope input notifications.', flush=True)
        self.last_scope = None

    def on_input(self, lparam):
        if not self.running or not self.active or self.paused_by_user:
            return
        scope = foreground_program()
        allowed = self.policy.includes(scope)
        if self.last_scope != scope:
            # Prevent constructing a timing window across two app focus scopes.
            self.reset_pending()
            self.last_scope = scope
        if not allowed:
            self.suppressed_events += 1
            return
        # Original collector still holds transient make/break identities in RAM
        # for timing pairing, but persists timing summaries only.
        return super().on_input(lparam)


# Prevent the older global PnP polling code from writing events while STOPPED
# or PAUSED. Inventory querying still occurs; capture starts only with consent.
_original_append_csv = tray.collector.append_csv

def consent_gated_append_csv(path, columns, row):
    if Path(path) == Path(tray.collector.EVENTS_OUTPUT):
        lab = tray.collector.lab
        if not lab or not lab.running or getattr(lab, 'paused_by_user', False):
            return
        row = dict(row, friendly_name="", status="")
    return _original_append_csv(path, columns, row)


def audit_summary():
    if not AUDIT_DB.exists():
        print('No Phase 36 control audit yet.')
        return
    with closing(audit_db()) as con, con:
        for event, count in con.execute('SELECT event_type, COUNT(*) FROM control_events GROUP BY event_type ORDER BY event_type'):
            print(f'{event}: {count}')


def retention_report(days):
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    db_path = tray.reliable.DB
    print(f'RETENTION REPORT (READ ONLY): cutoff={cutoff} ({days} days)')
    if db_path.exists():
        with closing(sqlite3.connect(f'{db_path.as_uri()}?mode=ro', uri=True)) as con, con:
            old_w = con.execute('SELECT COUNT(*) FROM windows WHERE timestamp_utc < ?', (cutoff,)).fetchone()[0]
            old_s = con.execute('SELECT COUNT(*) FROM sessions WHERE started_utc < ?', (cutoff,)).fetchone()[0]
            print(f'Live DB: {old_w} windows and {old_s} sessions older than cutoff.')
    else:
        print('Live DB does not exist.')
    if AUDIT_DB.exists():
        with closing(audit_db()) as con, con:
            events = con.execute('SELECT COUNT(*) FROM control_events WHERE happened_utc < ?', (cutoff,)).fetchone()[0]
            print(f'Control audit: {events} entries older than cutoff.')
    print('NO records deleted. Choose a retention policy and back up data before any future deletion feature.')


def main():
    parser = argparse.ArgumentParser(description='Phase 41 consent-controlled scope-policy research monitor')
    parser.add_argument('--policy-file', type=Path, default=CONFIG_PATH, help='Monitoring scope JSON (default: config/monitoring_allowlist.json).')
    parser.add_argument('--summary', action='store_true', help='Show live database and control-audit summaries.')
    parser.add_argument('--retention-report', type=int, metavar='DAYS', help='Read-only age report; no deletion.')
    args = parser.parse_args()
    if args.summary:
        tray.reliable.summary()
        audit_summary()
        return
    if args.retention_report is not None:
        if not 1 <= args.retention_report <= 3650:
            parser.error('Retention days must be 1..3650')
        retention_report(args.retention_report)
        return
    try:
        policy = scope_policy.load_policy(args.policy_file)
    except (OSError, ValueError, TypeError, json.JSONDecodeError) as exc:
        raise SystemExit(f'FAIL CLOSED: policy invalid: {exc}')
    print('=== PHASE 41: POLICY-CONTROLLED RESEARCH MONITOR ===', flush=True)
    print('Capture mode:', policy.mode, '| App entries:', ', '.join(sorted(policy.apps)), flush=True)
    print('All available keyboard sources monitored; scope determined by active app.', flush=True)
    print('WARNING: Process names cannot identify password fields, tabs, Run dialog intent or true process identity.', flush=True)
    print('Do not use real passwords, confidential data, or production banking applications.', flush=True)
    try:
        with tray.reliable.SingleMonitorLock():
            tray.reliable.ensure_telemetry_schema()
            tray.reliable.recover_old_sessions()
            scorer = tray.reliable.TimedScorer()
            tray.collector.lab = ControlledLab(scorer, policy)
            tray.collector.append_csv = consent_gated_append_csv
            try:
                tray.open_ui()
            finally:
                tray.collector.MONITOR_STOP.set()
                if tray.collector.lab.running:
                    tray.collector.lab.stop()
                tray.tray_remove()
                scorer.drain()
                scorer.jobs.put(None)
                scorer.thread.join(timeout=5)
                log_control('EXIT')
                print(f'Worker submitted={scorer.submitted}, persisted={scorer.completed}, errors={scorer.errors}', flush=True)
    except RuntimeError as exc:
        raise SystemExit(str(exc)) from exc


if __name__ == '__main__':
    main()

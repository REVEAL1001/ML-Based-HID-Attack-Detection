"""Phase 33: visible, opt-in background Raw Input timing research agent (Windows).

Place beside phase17_auto_collector.py, phase26_live_monitor.py and
phase30_live_monitor.py in CSP. Uses the existing trusted RF model and SQLite.

While the visibly labeled agent is RUNNING, Windows RIDEV_INPUTSINK delivers
keyboard Raw Input to this window even when another application has focus.
Only timing features leave RAM; transient key identifiers are held in RAM to
pair press/release events. No key names, text, window titles, or app names saved.

IMPORTANT: NOT banking/enterprise ready. Does not reliably exclude password
fields or other sensitive applications. PAUSE before typing sensitive content.
No auto-start, stealth, device blocking, or remote transmission.
"""
from __future__ import annotations

import argparse
import ctypes
import os
import threading
from datetime import datetime, timezone
from pathlib import Path
from ctypes import wintypes

if os.name != 'nt':
    raise SystemExit('Phase 33 is Windows-only.')

import phase30_live_monitor as reliable

collector = reliable.old.collector
user32 = collector.user32
kernel32 = collector.kernel32

RIDEV_INPUTSINK = 0x00000100
PAUSE_RESUME_ID = 104
WM_CLOSE = 0x0010
WM_QUIT = 0x0012

# Keep evidence produced by Phase 30 rather than changing existing datasets.
# This prototype shares its live SQLite table and uses the same scoring worker.


class BackgroundLab(reliable.ReliableLab):
    def __init__(self, scorer):
        super().__init__(scorer)
        self.paused_by_user = False

    def start(self, condition):
        super().start(condition)
        self.paused_by_user = False
        self.active = True
        self.say('MONITORING (background enabled). Pause before sensitive typing.')
        print('MONITORING: Background timing is active for this Windows user session.', flush=True)

    def pause_or_resume(self):
        if not self.running:
            self.say('Not recording. Click Start first.')
            return
        self.paused_by_user = not self.paused_by_user
        self.active = not self.paused_by_user
        # Do not merge keystrokes across a pause or infer partial pair timings.
        self.reset_pending()
        if self.paused_by_user:
            self.say('PAUSED: Keyboard timing is not collected.')
            print('PAUSED: Timing capture disabled.', flush=True)
        else:
            self.say('MONITORING: Background timing enabled. Pause for sensitive input.')
            print('RESUMED: Background timing capture enabled.', flush=True)

    def stop(self):
        super().stop()
        self.paused_by_user = False
        self.active = False
        self.say('STOPPED: Not collecting keyboard timing.')


# WNDPROC must stay referenced for the entire lifetime of the Win32 window.
@collector.WNDPROC
def background_wndproc(hwnd, msg, wparam, lparam):
    lab = collector.lab
    try:
        if msg == collector.WM_COMMAND:
            cmd = int(wparam) & 0xFFFF
            if cmd == collector.START_BUILTIN_ID:
                lab.start('built_in')
                return 0
            if cmd == collector.START_EXTERNAL_ID:
                lab.start('external')
                return 0
            if cmd == PAUSE_RESUME_ID:
                lab.pause_or_resume()
                return 0
            if cmd == collector.STOP_ID:
                lab.stop()
                return 0
        if msg == collector.WM_ACTIVATEAPP:
            # Crucial difference from Phase 17: losing focus does NOT pause.
            # Monitoring remains visible and requires an explicit Start.
            return 0
        if msg == collector.WM_INPUT:
            lab.on_input(lparam)
            return user32.DefWindowProcW(hwnd, msg, wparam, lparam)
        if msg == collector.WM_CHAR:
            return 0  # No characters displayed or recorded in the lab window.
        if msg == WM_CLOSE:
            user32.DestroyWindow(hwnd)
            return 0
        if msg == collector.WM_DESTROY:
            lab.stop()
            collector.MONITOR_STOP.set()
            user32.PostQuitMessage(0)
            return 0
    except Exception as exc:
        print('Window message processing error:', type(exc).__name__, str(exc), flush=True)
    return user32.DefWindowProcW(hwnd, msg, wparam, lparam)


# WinAPI prototypes needed in addition to Phase 17's definitions.
user32.DestroyWindow.argtypes = [wintypes.HWND]
user32.DestroyWindow.restype = wintypes.BOOL
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
user32.UpdateWindow.argtypes = [wintypes.HWND]
user32.PostQuitMessage.argtypes = [ctypes.c_int]


def open_ui():
    """UI and Raw Input device registration on the same message-loop thread."""
    print('Preparing keyboard inventory...', flush=True)
    initial = collector.present_keyboard_inventory()
    collector.MONITOR_STOP.clear()
    collector.MONITOR_STARTED = datetime.now(timezone.utc)
    monitor = threading.Thread(target=collector.monitor_devices, args=(initial,), daemon=True)
    monitor.start()
    print(f'PnP monitor active; {len(initial)} keyboard-class entries initially present.', flush=True)

    hinst = kernel32.GetModuleHandleW(None)
    wc = collector.WNDCLASSW()
    wc.lpfnWndProc = background_wndproc
    wc.hInstance = hinst
    wc.lpszClassName = 'HIDPhase33VisibleBackgroundAgent'
    wc.hbrBackground = wintypes.HBRUSH(6)
    if not user32.RegisterClassW(ctypes.byref(wc)):
        raise ctypes.WinError(ctypes.get_last_error())

    hwnd = user32.CreateWindowExW(
        0, wc.lpszClassName, 'HID SECURITY RESEARCH - VISIBLE Background Timing Agent',
        0x10CF0000, 210, 150, 860, 340, None, None, hinst, None)
    if not hwnd:
        raise ctypes.WinError(ctypes.get_last_error())
    collector.lab.hwnd = hwnd

    def control(cls, title, x, y, width, height, control_id=None):
        handle = user32.CreateWindowExW(
            0, cls, title, 0x50010000 if cls == 'BUTTON' else 0x50000000,
            x, y, width, height, hwnd,
            wintypes.HMENU(control_id) if control_id is not None else None,
            hinst, None)
        if not handle:
            raise ctypes.WinError(ctypes.get_last_error())
        return handle

    control('STATIC', 'VISIBLE OPT-IN RESEARCH MONITOR - NOT CERTIFIED FOR BANKING DEPLOYMENT', 20, 15, 805, 34)
    control('STATIC', 'While started, timing is measured across apps. PAUSE for passwords, messages and sensitive work.', 20, 52, 820, 39)
    collector.lab.status = control('STATIC', 'STOPPED: Not collecting keyboard timing.', 20, 104, 805, 44)
    control('BUTTON', 'Start: Built-in', 20, 164, 173, 40, collector.START_BUILTIN_ID)
    control('BUTTON', 'Start: External USB', 206, 164, 196, 40, collector.START_EXTERNAL_ID)
    control('BUTTON', 'Pause / Resume', 415, 164, 180, 40, PAUSE_RESUME_ID)
    control('BUTTON', 'Stop + Save', 608, 164, 177, 40, collector.STOP_ID)
    control('STATIC', 'No typed text is saved. Close this window to exit. No startup persistence or device blocking.', 20, 225, 810, 50)

    rid = collector.RAWINPUTDEVICE(1, 6, RIDEV_INPUTSINK, hwnd)
    if not user32.RegisterRawInputDevices(ctypes.byref(rid), 1, ctypes.sizeof(rid)):
        raise ctypes.WinError(ctypes.get_last_error())

    user32.ShowWindow(hwnd, 5)
    user32.UpdateWindow(hwnd)
    print('READY: Visible background Raw Input registered. NOT RECORDING until Start is clicked.', flush=True)
    print('PAUSE before passwords or other sensitive activity. No reliable automatic password-field exclusion.', flush=True)
    msg = wintypes.MSG()
    while True:
        code = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
        if code == 0:
            break
        if code == -1:
            raise ctypes.WinError(ctypes.get_last_error())
        user32.TranslateMessage(ctypes.byref(msg))
        user32.DispatchMessageW(ctypes.byref(msg))


def main():
    ap = argparse.ArgumentParser(description='Phase 33 visible opt-in background timing research monitor')
    ap.add_argument('--summary', action='store_true')
    args = ap.parse_args()
    if args.summary:
        reliable.summary()
        return
    print('=== PHASE 33: VISIBLE BACKGROUND TIMING RESEARCH AGENT ===', flush=True)
    print('WARNING: No password-field detection. Pause before sensitive input.', flush=True)
    try:
        with reliable.SingleMonitorLock():
            reliable.ensure_telemetry_schema()
            reliable.recover_old_sessions()
            scorer = reliable.TimedScorer()
            collector.lab = BackgroundLab(scorer)
            try:
                open_ui()
            finally:
                collector.MONITOR_STOP.set()
                if collector.lab.running:
                    collector.lab.stop()
                scorer.drain()
                print(f'Worker submitted={scorer.submitted}, persisted={scorer.completed}, errors={scorer.errors}', flush=True)
    except RuntimeError as exc:
        raise SystemExit(str(exc)) from exc


if __name__ == '__main__':
    main()

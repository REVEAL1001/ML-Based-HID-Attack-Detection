"""Phase 34: explicit opt-in Windows HID research tray agent.

Requires phase33_background_agent.py plus its Phase 30/26/17 dependencies
and the previously trained, locally trusted KeyRecs model. No auto-start,
no stealth, no remote transfer, no device blocking, no typed text persisted.

Tray icon is shown *before* Raw Input registration; if icon creation fails,
the application refuses to start. Closing the main window hides it to the
visible tray icon; Exit from the tray stops monitoring and drains the worker.
This is research software, not suitable for banking production deployment.
"""
from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
from datetime import datetime, timezone
import os
import threading
import webbrowser

if os.name != "nt":
    raise SystemExit("Phase 34 requires Windows.")

import phase33_background_agent as base

collector = base.collector
reliable = base.reliable
user32 = base.user32
kernel32 = base.kernel32

WM_COMMAND = collector.WM_COMMAND
WM_INPUT = collector.WM_INPUT
WM_DESTROY = collector.WM_DESTROY
WM_CHAR = collector.WM_CHAR
WM_CLOSE = 0x0010
WM_APP = 0x8000
TRAY_MESSAGE = WM_APP + 34
WM_LBUTTONDBLCLK = 0x0203
WM_RBUTTONUP = 0x0205
WM_CONTEXTMENU = 0x007B

TRAY_ICON_ID = 34
NIM_ADD = 0
NIM_MODIFY = 1
NIM_DELETE = 2
NIF_MESSAGE = 1
NIF_ICON = 2
NIF_TIP = 4
MF_STRING = 0
MF_SEPARATOR = 0x800
TPM_RIGHTBUTTON = 0x0002
TPM_LEFTALIGN = 0
SW_HIDE = 0
SW_SHOW = 5
SW_RESTORE = 9

ID_SHOW = 201
ID_START_BUILTIN = collector.START_BUILTIN_ID
ID_START_EXTERNAL = collector.START_EXTERNAL_ID
ID_PAUSE = base.PAUSE_RESUME_ID
ID_STOP = collector.STOP_ID
ID_SOC = 205
ID_EXIT = 206


class NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("hWnd", wintypes.HWND),
        ("uID", wintypes.UINT),
        ("uFlags", wintypes.UINT),
        ("uCallbackMessage", wintypes.UINT),
        ("hIcon", wintypes.HICON),
        ("szTip", wintypes.WCHAR * 128),
        ("dwState", wintypes.DWORD),
        ("dwStateMask", wintypes.DWORD),
        ("szInfo", wintypes.WCHAR * 256),
        ("uTimeoutOrVersion", wintypes.UINT),
        ("szInfoTitle", wintypes.WCHAR * 64),
        ("dwInfoFlags", wintypes.DWORD),
        ("guidItem", ctypes.c_byte * 16),
        ("hBalloonIcon", wintypes.HICON),
    ]

shell32 = ctypes.WinDLL("shell32", use_last_error=True)
shell32.Shell_NotifyIconW.argtypes = [wintypes.DWORD, ctypes.POINTER(NOTIFYICONDATAW)]
shell32.Shell_NotifyIconW.restype = wintypes.BOOL
user32.LoadIconW.argtypes = [wintypes.HINSTANCE, wintypes.LPCWSTR]
user32.LoadIconW.restype = wintypes.HICON
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
user32.ShowWindow.restype = wintypes.BOOL
user32.SetForegroundWindow.argtypes = [wintypes.HWND]
user32.SetForegroundWindow.restype = wintypes.BOOL
user32.CreatePopupMenu.argtypes = []
user32.CreatePopupMenu.restype = wintypes.HMENU
user32.AppendMenuW.argtypes = [wintypes.HMENU, wintypes.UINT, ctypes.c_size_t, wintypes.LPCWSTR]
user32.AppendMenuW.restype = wintypes.BOOL
user32.TrackPopupMenu.argtypes = [wintypes.HMENU, wintypes.UINT, ctypes.c_int, ctypes.c_int,
                                 ctypes.c_int, wintypes.HWND, ctypes.c_void_p]
user32.TrackPopupMenu.restype = wintypes.BOOL
user32.DestroyMenu.argtypes = [wintypes.HMENU]
user32.DestroyMenu.restype = wintypes.BOOL
user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
user32.GetCursorPos.restype = wintypes.BOOL
user32.RegisterWindowMessageW.argtypes = [wintypes.LPCWSTR]
user32.RegisterWindowMessageW.restype = wintypes.UINT

# Reference to icon data and message callback is kept for app lifetime.
_tray = None
_tray_installed = False
_hwnd = None
_exiting = False
_taskbar_message = 0


def status_label():
    lab = collector.lab
    if not lab or not lab.running:
        return "STOPPED - not collecting"
    if getattr(lab, "paused_by_user", False):
        return "PAUSED - not collecting"
    return "MONITORING - timing only"


def tray_update(install=False):
    global _tray, _tray_installed
    if not _hwnd:
        return False
    if _tray is None:
        _tray = NOTIFYICONDATAW()
        _tray.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
        _tray.hWnd = _hwnd
        _tray.uID = TRAY_ICON_ID
        _tray.uCallbackMessage = TRAY_MESSAGE
        # IDI_APPLICATION is a system resource, no custom icon or font needed.
        _tray.hIcon = user32.LoadIconW(None, ctypes.cast(ctypes.c_void_p(32512), wintypes.LPCWSTR))
        if not _tray.hIcon:
            return False
    _tray.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP
    _tray.szTip = "HID Research Agent: " + status_label()
    operation = NIM_ADD if install or not _tray_installed else NIM_MODIFY
    success = bool(shell32.Shell_NotifyIconW(operation, ctypes.byref(_tray)))
    if success:
        _tray_installed = True
    return success


def tray_remove():
    global _tray_installed
    if _tray_installed and _tray is not None:
        shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(_tray))
        _tray_installed = False


def show_main_window():
    user32.ShowWindow(_hwnd, SW_RESTORE)
    user32.SetForegroundWindow(_hwnd)


def popup_menu():
    menu = user32.CreatePopupMenu()
    if not menu:
        return
    try:
        add = lambda menu_id, label: user32.AppendMenuW(menu, MF_STRING, menu_id, label)
        add(ID_SHOW, "Show HID Research Agent")
        user32.AppendMenuW(menu, MF_SEPARATOR, 0, None)
        if collector.lab.running:
            add(ID_PAUSE, "Resume monitoring" if collector.lab.paused_by_user else "Pause monitoring")
            add(ID_STOP, "Stop and save")
        else:
            add(ID_START_BUILTIN, "Start: Built-in keyboard")
            add(ID_START_EXTERNAL, "Start: External USB")
        user32.AppendMenuW(menu, MF_SEPARATOR, 0, None)
        add(ID_SOC, "Open SOC dashboard")
        add(ID_EXIT, "Exit agent")
        pt = wintypes.POINT()
        if user32.GetCursorPos(ctypes.byref(pt)):
            user32.SetForegroundWindow(_hwnd)
            user32.TrackPopupMenu(menu, TPM_RIGHTBUTTON | TPM_LEFTALIGN,
                                  pt.x, pt.y, 0, _hwnd, None)
            user32.PostMessageW(_hwnd, 0, 0, 0)
    finally:
        user32.DestroyMenu(menu)


def handle_action(cmd):
    global _exiting
    lab = collector.lab
    if cmd == ID_SHOW:
        show_main_window()
    elif cmd == ID_START_BUILTIN:
        lab.start("built_in")
    elif cmd == ID_START_EXTERNAL:
        lab.start("external")
    elif cmd == ID_PAUSE:
        lab.pause_or_resume()
    elif cmd == ID_STOP:
        lab.stop()
    elif cmd == ID_SOC:
        # User-initiated only; SOC is a separate local dashboard process.
        webbrowser.open("http://127.0.0.1:8501")
    elif cmd == ID_EXIT:
        if not _exiting:
            _exiting = True
            # Destroy triggers lab.stop(), worker drains in main() finally.
            user32.DestroyWindow(_hwnd)
    tray_update()


@collector.WNDPROC
def tray_wndproc(hwnd, msg, wparam, lparam):
    global _tray_installed
    try:
        if _taskbar_message and msg == _taskbar_message:
            _tray_installed = False
            tray_update(install=True)
            return 0
        if msg == TRAY_MESSAGE:
            if int(lparam) == WM_LBUTTONDBLCLK:
                show_main_window()
            elif int(lparam) in (WM_RBUTTONUP, WM_CONTEXTMENU):
                popup_menu()
            return 0
        if msg == WM_COMMAND:
            handle_action(int(wparam) & 0xFFFF)
            return 0
        if msg == collector.WM_ACTIVATEAPP:
            return 0  # Background timing allowed only after explicit Start.
        if msg == WM_INPUT:
            collector.lab.on_input(lparam)
            return user32.DefWindowProcW(hwnd, msg, wparam, lparam)
        if msg == WM_CHAR:
            return 0
        if msg == WM_CLOSE:
            # Closing the window keeps the tray icon visible; choose Exit to quit.
            user32.ShowWindow(hwnd, SW_HIDE)
            print("Window hidden to system tray. Monitoring state unchanged; use tray controls.", flush=True)
            return 0
        if msg == WM_DESTROY:
            collector.lab.stop()
            tray_remove()
            collector.MONITOR_STOP.set()
            user32.PostQuitMessage(0)
            return 0
    except Exception as exc:
        print("Phase 34 UI action error:", type(exc).__name__, str(exc), flush=True)
    return user32.DefWindowProcW(hwnd, msg, wparam, lparam)


def open_ui():
    global _hwnd, _taskbar_message
    print("Preparing keyboard inventory...", flush=True)
    initial = collector.present_keyboard_inventory()
    collector.MONITOR_STOP.clear()
    collector.MONITOR_STARTED = datetime.now(timezone.utc)
    monitor = threading.Thread(target=collector.monitor_devices, args=(initial,), daemon=True)
    monitor.start()
    print(f"PnP monitor active; {len(initial)} keyboard-class entries initially present.", flush=True)

    hinst = kernel32.GetModuleHandleW(None)
    _taskbar_message = user32.RegisterWindowMessageW("TaskbarCreated")
    wc = collector.WNDCLASSW()
    wc.lpfnWndProc = tray_wndproc
    wc.hInstance = hinst
    wc.lpszClassName = "HIDPhase34VisibleTrayResearchAgent"
    wc.hbrBackground = wintypes.HBRUSH(6)
    if not user32.RegisterClassW(ctypes.byref(wc)):
        raise ctypes.WinError(ctypes.get_last_error())

    _hwnd = user32.CreateWindowExW(
        0, wc.lpszClassName, "HID Security Research Agent - Visible Monitoring",
        0x10CF0000, 220, 155, 895, 365, None, None, hinst, None)
    if not _hwnd:
        raise ctypes.WinError(ctypes.get_last_error())
    collector.lab.hwnd = _hwnd

    def control(cls, text, x, y, width, height, ctl_id=None):
        handle = user32.CreateWindowExW(
            0, cls, text, 0x50010000 if cls == "BUTTON" else 0x50000000,
            x, y, width, height, _hwnd,
            wintypes.HMENU(ctl_id) if ctl_id is not None else None, hinst, None)
        if not handle:
            raise ctypes.WinError(ctypes.get_last_error())
        return handle

    control("STATIC", "VISIBLE, OPT-IN RESEARCH MONITOR - NOT CERTIFIED FOR BANKING", 20, 14, 835, 32)
    control("STATIC", "Monitoring continues in other apps when Started. PAUSE for passwords, chats, and sensitive activity.",
            20, 52, 850, 46)
    collector.lab.status = control("STATIC", "STOPPED: Not collecting keyboard timing.", 20, 108, 850, 44)
    control("BUTTON", "Start: Built-in", 20, 169, 182, 40, ID_START_BUILTIN)
    control("BUTTON", "Start: External USB", 215, 169, 206, 40, ID_START_EXTERNAL)
    control("BUTTON", "Pause / Resume", 434, 169, 183, 40, ID_PAUSE)
    control("BUTTON", "Stop + Save", 630, 169, 180, 40, ID_STOP)
    control("STATIC", "Close window = minimize to visible tray. Tray menu: Show, Start, Pause, Stop, Open SOC, Exit.",
            20, 230, 850, 38)
    control("STATIC", "No typed text saved, no autostart, no key blocking. Tray icon must be visible before recording.",
            20, 275, 850, 34)

    if not tray_update(install=True):
        user32.DestroyWindow(_hwnd)
        raise RuntimeError("Unable to install visible tray icon; monitoring will not start.")

    rid = collector.RAWINPUTDEVICE(1, 6, base.RIDEV_INPUTSINK, _hwnd)
    if not user32.RegisterRawInputDevices(ctypes.byref(rid), 1, ctypes.sizeof(rid)):
        user32.DestroyWindow(_hwnd)
        raise ctypes.WinError(ctypes.get_last_error())

    user32.ShowWindow(_hwnd, SW_SHOW)
    user32.UpdateWindow(_hwnd)
    print("TRAY AGENT READY: STOPPED. Choose Start to begin timing-only capture.", flush=True)
    print("Window X minimizes to visible tray. Right-click tray icon for Pause/Stop/Exit.", flush=True)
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
    parser = argparse.ArgumentParser(description="Visible opt-in Windows HID timing system tray app")
    parser.add_argument("--summary", action="store_true", help="show Phase 30 SQLite summary")
    args = parser.parse_args()
    if args.summary:
        reliable.summary()
        return
    print("=== PHASE 34: HID RESEARCH SYSTEM TRAY AGENT ===", flush=True)
    print("Background timing requires explicit Start. No password-field auto-exclusions.", flush=True)
    try:
        with reliable.SingleMonitorLock():
            reliable.ensure_telemetry_schema()
            reliable.recover_old_sessions()
            scorer = reliable.TimedScorer()
            collector.lab = base.BackgroundLab(scorer)
            try:
                open_ui()
            finally:
                collector.MONITOR_STOP.set()
                if collector.lab.running:
                    collector.lab.stop()
                tray_remove()
                scorer.drain()
                print(f"Worker submitted={scorer.submitted}, persisted={scorer.completed}, errors={scorer.errors}", flush=True)
    except RuntimeError as exc:
        raise SystemExit(str(exc)) from exc


if __name__ == "__main__":
    main()

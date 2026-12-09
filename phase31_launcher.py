"""Phase 31: One-click Windows launcher for the opt-in HID research application.

Run from CSP with Python 3.13, or double-click Start_HID_SOC.cmd.
Uses existing Phase 30 monitor and Phase 28 Streamlit dashboard without modifying them.
No automatic recording, hidden background keystroke collection, device blocking, or model training.
"""
from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
from datetime import datetime
import os
from pathlib import Path
import queue
import socket
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import messagebox, ttk
import urllib.error
import urllib.request
import webbrowser

ROOT = Path(__file__).resolve().parent
MONITOR = ROOT / "phase30_live_monitor.py"
DASHBOARD = ROOT / "phase28_soc_dashboard.py"
MODEL = ROOT / "outputs" / "phase23" / "keyrecs_rf.joblib"
SCORING_MODULE = ROOT / "phase26_live_monitor.py"
COLLECTOR = ROOT / "phase17_auto_collector.py"
HISTORICAL = ROOT / "outputs" / "phase23" / "scored_windows.csv"
DB = ROOT / "outputs" / "phase26" / "live_monitor.sqlite3"
PORT = 8501


def check_requirements():
    missing = []
    for item in (MONITOR, DASHBOARD, SCORING_MODULE, COLLECTOR, MODEL, HISTORICAL):
        if not item.is_file():
            missing.append(str(item.relative_to(ROOT)))
    for package in ("streamlit", "pandas", "numpy", "sklearn", "joblib", "shap"):
        try:
            __import__(package)
        except ImportError:
            missing.append("Python package: " + package)
    return missing


def port_free(port):
    # Listening is restricted to the loopback interface.
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        try:
            sock.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


def close_monitor_window(pid):
    """Ask only the Windows GUI belonging to this monitor PID to close gracefully."""
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    windows = []
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    get_pid = user32.GetWindowThreadProcessId
    get_pid.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    get_pid.restype = wintypes.DWORD
    get_class = user32.GetClassNameW
    get_class.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    get_class.restype = ctypes.c_int
    user32.EnumWindows.argtypes = [callback_type, wintypes.LPARAM]
    user32.EnumWindows.restype = wintypes.BOOL
    user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.PostMessageW.restype = wintypes.BOOL

    @callback_type
    def enum_window(hwnd, _):
        found = wintypes.DWORD(0)
        get_pid(hwnd, ctypes.byref(found))
        if found.value == pid:
            name = ctypes.create_unicode_buffer(256)
            get_class(hwnd, name, len(name))
            if name.value == "HIDTimingResearchLabV4":
                windows.append(hwnd)
        return True

    user32.EnumWindows(enum_window, 0)
    for hwnd in windows:
        user32.PostMessageW(hwnd, 0x0010, 0, 0)  # WM_CLOSE -> WM_DESTROY -> lab.stop()
    return bool(windows)


class Launcher(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("HID Security Operations Center — Launcher")
        self.geometry("650x420")
        self.minsize(570, 370)
        self.dashboard_proc = None
        self.monitor_proc = None
        self.bus = queue.Queue()
        self.stopping = False
        self.closed = False
        self.port = PORT
        self.status_text = tk.StringVar(value="Ready to launch (recording is OFF).")
        self.monitor_text = tk.StringVar(value="Monitor: not running")
        self.dashboard_text = tk.StringVar(value="Dashboard: not running")
        self.build_ui()
        self.protocol("WM_DELETE_WINDOW", self.on_exit)
        self.after(300, self.process_bus)
        self.after(1200, self.poll_processes)
        self.after(250, self.start_all)

    def build_ui(self):
        self.configure(padx=20, pady=15)
        ttk.Label(self, text="HID Security Operations Center", font=("Segoe UI", 18, "bold")).pack(anchor="w", pady=(0, 4))
        ttk.Label(self, text="Research prototype  •  Local browser dashboard  •  Foreground-only recording").pack(anchor="w", pady=(0, 14))
        ttk.Label(self, textvariable=self.monitor_text).pack(anchor="w", pady=3)
        ttk.Label(self, textvariable=self.dashboard_text).pack(anchor="w", pady=3)
        ttk.Separator(self).pack(fill="x", pady=14)
        ttk.Label(self, textvariable=self.status_text, wraplength=585).pack(anchor="w", pady=(0, 12))
        controls = ttk.Frame(self)
        controls.pack(fill="x")
        self.start_button = ttk.Button(controls, text="Start both", command=self.start_all)
        self.start_button.pack(side="left", padx=(0, 8))
        ttk.Button(controls, text="Open SOC", command=self.open_dashboard).pack(side="left", padx=(0, 8))
        ttk.Button(controls, text="Stop both safely", command=self.stop_all).pack(side="left")
        ttk.Separator(self).pack(fill="x", pady=14)
        explanation = (
            "To collect input, select Start: Built-in or Start: External USB in the separate "
            "Windows lab window. Keep that window focused. No typing is collected by this launcher.\n\n"
            "Stopping asks the monitor to close its lab window normally so it can flush scores, "
            "finalize USB context and release the lock. If it cannot close, the process is left running "
            "rather than being killed and risking partial data.\n\n"
            "All detection alerts are review-only. Do not treat model scores as confirmed attacks."
        )
        ttk.Label(self, text=explanation, wraplength=595, justify="left").pack(anchor="w")

    def start_all(self):
        if self.stopping:
            return
        running_monitor = self.monitor_proc is not None and self.monitor_proc.poll() is None
        running_dash = self.dashboard_proc is not None and self.dashboard_proc.poll() is None
        if running_monitor and running_dash:
            self.open_dashboard()
            return
        missing = check_requirements()
        if missing:
            self.status_text.set("Missing prerequisites; nothing new started.")
            messagebox.showerror("Missing project files or Python packages", "Please fix these first:\n\n" + "\n".join(missing))
            return
        if not running_dash and not port_free(self.port):
            self.status_text.set("Dashboard port 8501 already in use. Close the other server first.")
            messagebox.showwarning("Port already in use", "TCP port 8501 is occupied. Close your previous Streamlit dashboard before starting this launcher. Existing sessions are unchanged.")
            return
        if not running_dash:
            self.dashboard_proc = subprocess.Popen(
                [sys.executable, "-m", "streamlit", "run", str(DASHBOARD),
                 "--server.address", "127.0.0.1", "--server.port", str(self.port),
                 "--server.headless", "true", "--server.fileWatcherType", "none",
                 "--browser.gatherUsageStats", "false"],
                cwd=str(ROOT),
                creationflags=subprocess.CREATE_NEW_CONSOLE,
            )
            self.dashboard_text.set(f"Dashboard: launching (PID {self.dashboard_proc.pid})")
            threading.Thread(target=self.wait_dashboard_health, args=(self.dashboard_proc,), daemon=True).start()
        if not running_monitor:
            self.monitor_proc = subprocess.Popen(
                [sys.executable, str(MONITOR)], cwd=str(ROOT),
                creationflags=subprocess.CREATE_NEW_CONSOLE,
            )
            self.monitor_text.set(f"Monitor: started (PID {self.monitor_proc.pid}), recording OFF")
        self.status_text.set("Started. Recording stays OFF until you click Start in the foreground lab.")

    def wait_dashboard_health(self, proc):
        url = f"http://127.0.0.1:{self.port}/_stcore/health"
        for _ in range(80):
            if proc.poll() is not None:
                self.bus.put(("dashboard_error", "Streamlit exited before becoming ready. Check its console window."))
                return
            try:
                with urllib.request.urlopen(url, timeout=0.5) as response:
                    if response.status == 200:
                        self.bus.put(("dashboard_ready", None))
                        return
            except (urllib.error.URLError, TimeoutError, OSError):
                pass
            time.sleep(.25)
        self.bus.put(("dashboard_error", "Dashboard health check timed out; inspect the Streamlit console."))

    def process_bus(self):
        while not self.bus.empty():
            action, value = self.bus.get_nowait()
            if action == "dashboard_ready" and not self.stopping:
                self.dashboard_text.set("Dashboard: running at http://127.0.0.1:8501")
                self.open_dashboard()
            elif action == "dashboard_error":
                self.status_text.set(value)
            elif action == "monitor_closed":
                self.monitor_text.set("Monitor: stopped gracefully")
            elif action == "monitor_unclosed":
                self.monitor_text.set("Monitor: still running — close its lab window manually")
                self.status_text.set("Monitor was not forced to quit; click Stop + Save, then close the lab window.")
            elif action == "stop_done":
                self.stopping = False
                self.start_button.configure(state="normal")
                self.dashboard_text.set("Dashboard: stopped")
                if self.closed:
                    self.destroy()
        if self.winfo_exists():
            self.after(300, self.process_bus)

    def open_dashboard(self):
        if self.dashboard_proc is not None and self.dashboard_proc.poll() is None:
            webbrowser.open(f"http://127.0.0.1:{self.port}/")
        else:
            self.status_text.set("Dashboard is not running. Click Start both.")

    def poll_processes(self):
        if not self.stopping:
            if self.monitor_proc is not None and self.monitor_proc.poll() is not None:
                self.monitor_text.set(f"Monitor: exited (code {self.monitor_proc.returncode})")
            if self.dashboard_proc is not None and self.dashboard_proc.poll() is not None:
                self.dashboard_text.set(f"Dashboard: exited (code {self.dashboard_proc.returncode})")
        if self.winfo_exists():
            self.after(1200, self.poll_processes)

    def stop_all(self):
        if self.stopping:
            return
        self.stopping = True
        self.start_button.configure(state="disabled")
        self.status_text.set("Asking the monitor to finish and close safely...")
        threading.Thread(target=self.stop_worker, daemon=True).start()

    def stop_worker(self):
        mon = self.monitor_proc
        if mon is not None and mon.poll() is None:
            requested = close_monitor_window(mon.pid)
            if requested:
                try:
                    mon.wait(timeout=12)
                    self.bus.put(("monitor_closed", None))
                except subprocess.TimeoutExpired:
                    self.bus.put(("monitor_unclosed", None))
            else:
                self.bus.put(("monitor_unclosed", None))
        else:
            self.bus.put(("monitor_closed", None))
        dash = self.dashboard_proc
        if dash is not None and dash.poll() is None:
            dash.terminate()  # Dashboard holds no recording state.
            try:
                dash.wait(timeout=5)
            except subprocess.TimeoutExpired:
                dash.kill()
                dash.wait(timeout=3)
        self.bus.put(("stop_done", None))

    def on_exit(self):
        running = ((self.monitor_proc and self.monitor_proc.poll() is None) or
                   (self.dashboard_proc and self.dashboard_proc.poll() is None))
        if running:
            if messagebox.askyesno("Close launcher", "Request safe shutdown of both components before closing?"):
                self.closed = True
                self.stop_all()
        else:
            self.destroy()


def main():
    parser = argparse.ArgumentParser(description="Launch opt-in Windows HID monitoring and SOC dashboard")
    parser.add_argument("--check", action="store_true", help="Check installed dependencies; do not start anything")
    args = parser.parse_args()
    if args.check:
        missing = check_requirements()
        if missing:
            print("Missing requirements:")
            for item in missing:
                print(" -", item)
            return 1
        print("All required files and packages found. No processes launched.")
        return 0
    if os.name != "nt":
        print("The launcher requires Windows. Use --check for preflight only.")
        return 1
    app = Launcher()
    app.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

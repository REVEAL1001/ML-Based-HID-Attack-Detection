"""Phase 36: visible, opt-in Windows HID research agent + local SOC launcher.

Starts Phase 36 hardened tray agent (stopped by default) and Phase 28 Streamlit SOC.
No keyboard data is read by this launcher.  No autostart, stealth,
privilege escalation, or external network access. Phase 34 provides all
monitoring consent and Start/Pause/Stop controls.

IMPORTANT: Closing the tray agent's window only HIDES it. Graceful shutdown must
send its ID_EXIT WM_COMMAND, never WM_CLOSE. If that cannot be confirmed,
the launcher leaves the agent alive rather than force-killing the process.
"""
from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
import importlib.util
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
AGENT = ROOT / "phase36_hardened_agent.py"
DASHBOARD = ROOT / "phase28_soc_dashboard.py"
MODEL = ROOT / "outputs" / "phase23" / "keyrecs_rf.joblib"
DEPENDENCIES = (
    "phase34_tray_agent.py", "phase33_background_agent.py", "phase30_live_monitor.py",
    "phase26_live_monitor.py", "phase17_auto_collector.py",
    "phase23_detection_engine.py",
)
PORT = 8501
URL = f"http://127.0.0.1:{PORT}/"
TRAY_WINDOW_CLASS = "HIDPhase34VisibleTrayResearchAgent"
AGENT_EXIT_COMMAND = 206  # Phase 34: ID_EXIT => stop, drain worker, remove tray.
WM_COMMAND = 0x0111


def preflight():
    """Return actionable missing dependencies; never load model files."""
    issues = []
    for file in (AGENT, DASHBOARD, MODEL, *(ROOT / n for n in DEPENDENCIES)):
        if not file.is_file():
            issues.append("Missing file: " + str(file.relative_to(ROOT)))
    for package in ("streamlit", "numpy", "pandas", "sklearn", "joblib", "shap"):
        if importlib.util.find_spec(package) is None:
            issues.append("Missing Python package: " + package)
    if os.name != "nt":
        issues.append("This launcher must run on Windows.")
    return issues


def port_free():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        try:
            sock.bind(("127.0.0.1", PORT))
            return True
        except OSError:
            return False


def request_agent_exit(pid):
    """Post ID_EXIT to *this PID's* Phase 34 GUI window, even when hidden.

    This does NOT use WM_CLOSE because Phase 34 interprets that as minimize
    to tray and intentionally keeps collecting when monitoring is active.
    """
    if os.name != "nt":
        return False
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    CALLBACK = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.EnumWindows.argtypes = (CALLBACK, wintypes.LPARAM)
    user32.EnumWindows.restype = wintypes.BOOL
    user32.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    user32.GetClassNameW.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
    user32.GetClassNameW.restype = ctypes.c_int
    user32.PostMessageW.argtypes = (wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
    user32.PostMessageW.restype = wintypes.BOOL

    matching = []

    @CALLBACK
    def callback(hwnd, _):
        found = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(found))
        if found.value == pid:
            classname = ctypes.create_unicode_buffer(256)
            user32.GetClassNameW(hwnd, classname, len(classname))
            if classname.value == TRAY_WINDOW_CLASS:
                matching.append(hwnd)
        return True

    if not user32.EnumWindows(callback, 0):
        return False
    return any(bool(user32.PostMessageW(hwnd, WM_COMMAND, AGENT_EXIT_COMMAND, 0))
               for hwnd in matching)


class HIDLauncher(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("HID Security Operations Center — Phase 36")
        self.geometry("730x470")
        self.minsize(650, 440)
        self.configure(padx=22, pady=18)
        self.agent_proc = None
        self.soc_proc = None
        self.stopping = False
        self.exit_after_stop = False
        self.events = queue.Queue()
        self.agent_status = tk.StringVar(value="Tray agent: not running")
        self.soc_status = tk.StringVar(value="SOC dashboard: not running")
        self.message = tk.StringVar(value="Ready. Monitoring remains OFF until explicitly started in the tray agent.")
        self._make_ui()
        self.protocol("WM_DELETE_WINDOW", self.close_launcher)
        self.after(300, self._events_tick)
        self.after(1000, self._poll_tick)
        self.after(300, self.start_both)

    def _make_ui(self):
        ttk.Label(self, text="HID Security Operations Center", font=("Segoe UI", 18, "bold")).pack(anchor="w")
        ttk.Label(self, text="Research prototype • Notepad-only timing by default • Local SOC on 127.0.0.1", foreground="#555").pack(anchor="w", pady=(4, 20))
        ttk.Label(self, textvariable=self.agent_status, font=("Segoe UI", 10)).pack(anchor="w", pady=4)
        ttk.Label(self, textvariable=self.soc_status, font=("Segoe UI", 10)).pack(anchor="w", pady=4)
        ttk.Separator(self).pack(fill="x", pady=16)
        ttk.Label(self, textvariable=self.message, wraplength=670).pack(anchor="w", pady=(0, 13))
        bar = ttk.Frame(self)
        bar.pack(fill="x")
        self.start_button = ttk.Button(bar, text="Start agent + SOC", command=self.start_both)
        self.start_button.pack(side="left", padx=(0, 8))
        ttk.Button(bar, text="Open SOC", command=self.open_soc).pack(side="left", padx=(0, 8))
        self.stop_button = ttk.Button(bar, text="Stop both safely", command=self.stop_both)
        self.stop_button.pack(side="left")
        ttk.Separator(self).pack(fill="x", pady=18)
        note = (
            "Monitoring is initially STOPPED. In the tray agent, explicitly choose Start: Built-in "
            "or Start: External USB. You can pause, resume, or stop at any time. Closing the "
            "agent window minimizes it to the system tray; monitoring state does not change.\n\n"
            "Stop both safely sends the tray agent's actual Exit command, waits for session finalization "
            "and queued scoring to drain, and stops the local SOC. If the agent cannot be closed "
            "safely, it is LEFT RUNNING, with a warning (never force-killed).\n\n"
            "Research only: Notepad-only timing by default. Never record passwords or confidential information. Pause before "
            "sensitive activity. An anomaly is a review flag, not proof of malicious intent."
        )
        ttk.Label(self, text=note, wraplength=665, justify="left").pack(anchor="w")

    def start_both(self):
        if self.stopping:
            return
        a_running = self.agent_proc is not None and self.agent_proc.poll() is None
        s_running = self.soc_proc is not None and self.soc_proc.poll() is None
        if a_running and s_running:
            self.open_soc()
            return
        problems = preflight()
        if problems:
            self.message.set("Cannot start: prerequisite check failed.")
            messagebox.showerror("Missing prerequisites", "\n".join(problems))
            return
        if not s_running and not port_free():
            self.message.set("Port 8501 already occupied; existing SOC left unchanged.")
            messagebox.showwarning("Dashboard already running", "Local port 8501 is occupied.\nClose any earlier Streamlit dashboard before starting Phase 36.\nThis launcher will not stop an unrelated process.")
            return
        try:
            if not s_running:
                self.soc_proc = subprocess.Popen(
                    [sys.executable, "-m", "streamlit", "run", str(DASHBOARD),
                     "--server.address", "127.0.0.1", "--server.port", str(PORT),
                     "--server.headless", "true", "--server.fileWatcherType", "none",
                     "--browser.gatherUsageStats", "false"],
                    cwd=str(ROOT), creationflags=subprocess.CREATE_NEW_CONSOLE,
                )
                self.soc_status.set(f"SOC dashboard: starting (PID {self.soc_proc.pid})")
                threading.Thread(target=self._wait_for_soc, args=(self.soc_proc,), daemon=True).start()
            if not a_running:
                self.agent_proc = subprocess.Popen(
                    [sys.executable, str(AGENT)],
                    cwd=str(ROOT), creationflags=subprocess.CREATE_NEW_CONSOLE,
                )
                self.agent_status.set(f"Tray agent: starting (PID {self.agent_proc.pid}) — monitoring OFF")
            self.message.set("Started components. Recording requires explicit Start in the visible agent/tray.")
        except OSError as exc:
            self.message.set(f"Failed to launch a component: {exc}")
            messagebox.showerror("Launch failed", str(exc))

    def _wait_for_soc(self, proc):
        health = URL + "_stcore/health"
        for _ in range(80):
            if proc.poll() is not None:
                self.events.put(("soc_error", "SOC process exited before becoming ready. Check its console."))
                return
            try:
                with urllib.request.urlopen(health, timeout=0.6) as response:
                    if response.status == 200:
                        self.events.put(("soc_ready", proc.pid))
                        return
            except (urllib.error.URLError, OSError, TimeoutError):
                pass
            time.sleep(0.25)
        self.events.put(("soc_error", "Dashboard health check timed out. Inspect Streamlit console."))

    def _events_tick(self):
        try:
            while True:
                event, value = self.events.get_nowait()
                if event == "soc_ready":
                    if not self.stopping and self.soc_proc and self.soc_proc.pid == value:
                        self.soc_status.set(f"SOC dashboard: running on {URL}")
                        self.open_soc()
                elif event == "soc_error":
                    self.message.set(value)
                elif event == "stop_done":
                    agent_ok, dashboard_ok = value
                    self.stopping = False
                    self.start_button.configure(state="normal")
                    self.stop_button.configure(state="normal")
                    self.agent_status.set("Tray agent: stopped cleanly" if agent_ok else "Tray agent: STILL RUNNING — exit manually using its tray icon")
                    self.soc_status.set("SOC dashboard: stopped" if dashboard_ok else "SOC dashboard: still running")
                    self.message.set("Both components stopped." if agent_ok and dashboard_ok else
                                     "One component could not be stopped cleanly. See status above; no agent was force-killed.")
                    if self.exit_after_stop and agent_ok and dashboard_ok:
                        self.destroy()
        except queue.Empty:
            pass
        if self.winfo_exists():
            self.after(300, self._events_tick)

    def _poll_tick(self):
        if not self.stopping:
            if self.agent_proc is not None and self.agent_proc.poll() is not None:
                self.agent_status.set(f"Tray agent: exited (code {self.agent_proc.returncode})")
            if self.soc_proc is not None and self.soc_proc.poll() is not None:
                self.soc_status.set(f"SOC dashboard: exited (code {self.soc_proc.returncode})")
        if self.winfo_exists():
            self.after(1200, self._poll_tick)

    def open_soc(self):
        if self.soc_proc is not None and self.soc_proc.poll() is None:
            webbrowser.open(URL)
        else:
            self.message.set("SOC not running. Choose Start agent + SOC.")

    def stop_both(self):
        if self.stopping:
            return
        self.stopping = True
        self.start_button.configure(state="disabled")
        self.stop_button.configure(state="disabled")
        self.message.set("Requesting Phase 34 graceful Exit, then stopping local SOC...")
        threading.Thread(target=self._stop_worker, daemon=True).start()

    def _stop_worker(self):
        agent_ok = True
        proc = self.agent_proc
        if proc is not None and proc.poll() is None:
            sent = request_agent_exit(proc.pid)
            if sent:
                try:
                    proc.wait(timeout=20)
                except subprocess.TimeoutExpired:
                    agent_ok = False
            else:
                agent_ok = False
        soc_ok = True
        soc = self.soc_proc
        if soc is not None and soc.poll() is None:
            # Dashboard holds no keyboard capture state, so terminating its
            # Python process cannot interrupt the agent's scoring/drain logic.
            try:
                soc.terminate()
                soc.wait(timeout=6)
            except subprocess.TimeoutExpired:
                try:
                    soc.kill()
                    soc.wait(timeout=4)
                except (OSError, subprocess.TimeoutExpired):
                    soc_ok = False
            except OSError:
                soc_ok = False
        self.events.put(("stop_done", (agent_ok, soc_ok)))

    def close_launcher(self):
        running = ((self.agent_proc and self.agent_proc.poll() is None)
                   or (self.soc_proc and self.soc_proc.poll() is None))
        if not running:
            self.destroy()
            return
        if self.stopping:
            return
        if messagebox.askyesno("Exit Phase 36", "Safely stop the tray agent and SOC dashboard before exiting?"):
            self.exit_after_stop = True
            self.stop_both()


def main():
    parser = argparse.ArgumentParser(description="Launch Phase 34 opt-in tray monitor and Phase 28 local SOC")
    parser.add_argument("--check", action="store_true", help="Report missing prerequisites without starting anything")
    args = parser.parse_args()
    if args.check:
        problems = preflight()
        if problems:
            print("PHASE 36 PREFLIGHT FAILED:")
            for problem in problems:
                print(" -", problem)
            return 1
        print("PHASE 36 PREFLIGHT PASSED: Tray agent, SOC, model and packages found.")
        print("No monitoring started. Agent will remain STOPPED until user starts it.")
        return 0
    if os.name != "nt":
        raise SystemExit("Phase 36 launcher requires Windows.")
    HIDLauncher().mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

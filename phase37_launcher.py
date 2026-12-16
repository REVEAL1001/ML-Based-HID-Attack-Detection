"""Phase 37 Windows build launcher. Visible UI; safe request to exit tray agent."""
from __future__ import annotations
import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import socket
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import messagebox, ttk
import urllib.request
import webbrowser

PORT = 8501
BASE = Path(sys.executable).resolve().parent.parent if getattr(sys, 'frozen', False) else Path(__file__).resolve().parents[1]
AGENT = BASE / 'Agent' / 'HIDSecurityAgent.exe'
SOC = BASE / 'SOC' / 'HIDSecuritySOC.exe'
MODEL = BASE / 'ProjectData' / 'outputs' / 'phase23' / 'keyrecs_rf.joblib'
WINDOW_CLASS = 'HIDPhase34VisibleTrayResearchAgent'


def port_open():
    with socket.socket() as sock:
        return sock.connect_ex(('127.0.0.1', PORT)) == 0


def tray_exit(pid):
    if os.name != 'nt':
        return False
    user32 = ctypes.WinDLL('user32', use_last_error=True)
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.EnumWindows.argtypes = [callback_type, wintypes.LPARAM]
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    sent = []

    @callback_type
    def visitor(hwnd, _):
        actual = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(actual))
        if actual.value == pid:
            cls = ctypes.create_unicode_buffer(256)
            user32.GetClassNameW(hwnd, cls, len(cls))
            if cls.value == WINDOW_CLASS:
                sent.append(bool(user32.PostMessageW(hwnd, 0x0111, 206, 0)))
        return True

    user32.EnumWindows(visitor, 0)
    return any(sent)


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title('HID Security | Research Workstation')
        self.geometry('660x370')
        self.minsize(600, 350)
        self.agent = None
        self.soc = None
        self.busy = False
        self.status = tk.StringVar(value='Ready. Monitoring is OFF until explicitly started.')
        self.agent_state = tk.StringVar(value='Agent: not running')
        self.soc_state = tk.StringVar(value='SOC: not running')
        ttk.Label(self, text='HID Security Research Workstation', font=('Segoe UI', 17, 'bold')).pack(anchor='w', padx=20, pady=(20, 3))
        ttk.Label(self, text='Notepad-only timing by default · No automatic recording · Local SOC', foreground='#555').pack(anchor='w', padx=20)
        ttk.Separator(self).pack(fill='x', padx=20, pady=14)
        ttk.Label(self, textvariable=self.agent_state).pack(anchor='w', padx=20, pady=4)
        ttk.Label(self, textvariable=self.soc_state).pack(anchor='w', padx=20, pady=4)
        bar = ttk.Frame(self)
        bar.pack(fill='x', padx=20, pady=17)
        self.startbtn = ttk.Button(bar, text='Start agent + SOC', command=self.start)
        self.startbtn.pack(side='left', padx=(0, 8))
        ttk.Button(bar, text='Open SOC', command=self.open_soc).pack(side='left', padx=(0, 8))
        self.stopbtn = ttk.Button(bar, text='Stop both safely', command=self.stop)
        self.stopbtn.pack(side='left')
        ttk.Label(self, textvariable=self.status, wraplength=610).pack(anchor='w', padx=20, pady=7)
        ttk.Label(self, text='Research use only. Monitoring must be started in the visible tray agent. '
                         'Keep sensitive text out of the allowlisted app; a timing flag is not proof of an attack. '
                         'Exiting the agent drains pending work before SOC is closed.',
                  wraplength=600, justify='left').pack(anchor='w', padx=20, pady=12)
        self.protocol('WM_DELETE_WINDOW', self.on_close)
        self.after(450, self.start)
        self.after(1000, self.poll)

    def start(self):
        if self.busy:
            return
        if self.agent and self.agent.poll() is None and self.soc and self.soc.poll() is None:
            self.open_soc()
            return
        missing = [str(p) for p in (AGENT, SOC, MODEL) if not p.is_file()]
        if missing:
            messagebox.showerror('Incomplete build', 'Missing files:\n' + '\n'.join(missing))
            return
        if port_open() and not (self.soc and self.soc.poll() is None):
            messagebox.showwarning('Port busy', 'Port 8501 is already in use. Stop the existing dashboard first.')
            return
        try:
            if not self.soc or self.soc.poll() is not None:
                self.soc = subprocess.Popen([str(SOC)], cwd=str(BASE),
                                            creationflags=subprocess.CREATE_NEW_CONSOLE)
            if not self.agent or self.agent.poll() is not None:
                self.agent = subprocess.Popen([str(AGENT)], cwd=str(BASE),
                                              creationflags=subprocess.CREATE_NEW_CONSOLE)
            self.status.set('Processes started. Click Start in the tray agent to opt in to monitoring.')
            threading.Thread(target=self.wait_soc, daemon=True).start()
        except OSError as exc:
            self.status.set('Could not start all components: ' + str(exc))
            messagebox.showerror('Startup failure', str(exc))

    def wait_soc(self):
        url = 'http://127.0.0.1:8501/_stcore/health'
        for _ in range(70):
            if not self.soc or self.soc.poll() is not None:
                return
            try:
                with urllib.request.urlopen(url, timeout=.5) as r:
                    if r.status == 200:
                        self.after(0, self.open_soc)
                        return
            except (OSError, TimeoutError):
                pass
            time.sleep(.4)

    def open_soc(self):
        if self.soc and self.soc.poll() is None:
            webbrowser.open('http://127.0.0.1:8501/')

    def poll(self):
        if not self.busy:
            self.agent_state.set('Agent: running (recording controlled separately in tray)' if self.agent and self.agent.poll() is None else 'Agent: stopped')
            self.soc_state.set('SOC: running at http://127.0.0.1:8501' if self.soc and self.soc.poll() is None else 'SOC: stopped')
        if self.winfo_exists():
            self.after(1200, self.poll)

    def stop(self):
        if self.busy:
            return
        self.busy = True
        self.startbtn.configure(state='disabled')
        self.stopbtn.configure(state='disabled')
        self.status.set('Requesting normal tray Exit, then stopping SOC...')
        threading.Thread(target=self.stop_worker, daemon=True).start()

    def stop_worker(self):
        agent_ok = True
        if self.agent and self.agent.poll() is None:
            try:
                agent_ok = tray_exit(self.agent.pid)
                if agent_ok:
                    self.agent.wait(timeout=25)
            except (OSError, subprocess.TimeoutExpired):
                agent_ok = False
        # Do not stop SOC while capture may still be active without warning.
        soc_ok = True
        if agent_ok and self.soc and self.soc.poll() is None:
            try:
                self.soc.terminate()
                self.soc.wait(timeout=10)
            except (OSError, subprocess.TimeoutExpired):
                soc_ok = False
        self.after(0, lambda: self.stopped(agent_ok, soc_ok))

    def stopped(self, agent_ok, soc_ok):
        self.busy = False
        self.startbtn.configure(state='normal')
        self.stopbtn.configure(state='normal')
        if agent_ok and soc_ok:
            self.status.set('Both components stopped. Saved monitoring data stays in ProjectData.')
        else:
            self.status.set('Safe shutdown could not be verified. Use the tray Exit command and check process status.')
            messagebox.showwarning('Manual intervention required', self.status.get())

    def on_close(self):
        if (self.agent and self.agent.poll() is None) or (self.soc and self.soc.poll() is None):
            messagebox.showinfo('Stop first', 'Use Stop both safely. If the agent cannot stop, exit it manually from the tray.')
        else:
            self.destroy()


if __name__ == '__main__':
    if os.name != 'nt':
        raise SystemExit('Phase 37 launcher is Windows only.')
    App().mainloop()

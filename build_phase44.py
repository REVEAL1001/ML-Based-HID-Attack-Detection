"""Phase 44: Repair SOC startup diagnostics and minimize-to-tray behaviour.

Place next to Phase 43 build files and Phase 41 sources in CSP. Stage-only
patches; does not edit the tested originals or Phase 43 output.
"""
from __future__ import annotations
import argparse
import py_compile
from pathlib import Path
import phase42_base_builder as base
import build_phase43 as previous

SOC_OLD_START='    def open_soc(self):\n'
SOC_OLD_END='    def poll(self):\n'

SOC_NEW='''    def open_soc(self):
        # Never open a browser until Streamlit's own health endpoint is healthy.
        if getattr(self, '_soc_checking', False):
            return self.notice_and_show('SOC startup is already being checked.')
        if self._soc_health():
            webbrowser.open('http://127.0.0.1:8501')
            return
        if not SOC.is_file():
            return messagebox.showerror('SOC missing', 'Missing packaged executable: '+str(SOC))
        if self.soc_process is not None and self.soc_process.poll() is None:
            return self.notice_and_show('SOC process exists but server is not ready. Checking...') or self._begin_soc_health_check()
        log_path=ROOT/'outputs'/'phase44'/'soc_startup.log'
        log_path.parent.mkdir(parents=True,exist_ok=True)
        try:
            # 'w' intentionally starts a fresh diagnostic record on each attempt.
            with open(log_path,'w',encoding='utf-8') as log:
                self.soc_process=subprocess.Popen([str(SOC)], cwd=str(ROOT),
                    creationflags=subprocess.CREATE_NO_WINDOW,
                    stdout=log, stderr=subprocess.STDOUT)
        except OSError as exc:
            return messagebox.showerror('SOC launch failed',str(exc))
        self.notice_and_show('Starting SOC; waiting for server health check...')
        self._begin_soc_health_check()

    def _soc_health(self):
        from runtime_checks import soc_ready
        return soc_ready(self.soc_process)

    def _begin_soc_health_check(self):
        import time
        self._soc_checking=True
        self._soc_deadline=time.monotonic()+45
        self.after(250,self._poll_soc_health)

    def _poll_soc_health(self):
        import time
        if not self.winfo_exists():return
        if self._soc_health():
            self._soc_checking=False
            self.notice_and_show('SOC is online at http://127.0.0.1:8501')
            webbrowser.open('http://127.0.0.1:8501')
            return
        proc=self.soc_process
        if proc is not None and proc.poll() is not None:
            self._soc_checking=False
            path=ROOT/'outputs'/'phase44'/'soc_startup.log'
            return messagebox.showerror('SOC failed to start',
                f'SOC exited with code {proc.returncode}.\\n\\nSee diagnostic log:\\n{path}\\n\\n'
                'The browser was not opened because the server did not start.')
        if time.monotonic()>=self._soc_deadline:
            self._soc_checking=False
            path=ROOT/'outputs'/'phase44'/'soc_startup.log'
            return messagebox.showwarning('SOC not ready',
                f'The server did not become healthy within 45 seconds.\\nCheck:\\n{path}\\n'
                'Monitoring remains independent of the SOC.')
        self.after(500,self._poll_soc_health)

    def _check_restore_request(self):
        flag=ROOT/'outputs'/'phase44'/'restore.flag'
        if flag.exists():
            try:flag.unlink()
            except OSError:pass
            self.deiconify()
            self.lift()
            try:self.focus_force()
            except tk.TclError:pass

'''

TRAY_OLD='''def show_main_window():
    # Tray double-click restores the one real employee console.
    user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
    user32.FindWindowW.restype = wintypes.HWND
    console = user32.FindWindowW(None, "HID Security | Employee Console (Research Preview)")
    if console:
        user32.ShowWindow(console, SW_RESTORE)
        user32.SetForegroundWindow(console)
    else:
        print("Console not running. Tray Stop and Exit remain available.", flush=True)
'''
TRAY_NEW='''def show_main_window():
    # Request Tk restoration on Tk's own UI thread. Do not ShowWindow() the
    # withdrawn Tk root from a different process; Tk must call deiconify().
    from pathlib import Path
    root = Path(os.environ.get('HID_SOC_HOME', os.getcwd()))
    flag = root / 'outputs' / 'phase44' / 'restore.flag'
    try:
        flag.parent.mkdir(parents=True, exist_ok=True)
        flag.write_text('restore\\n', encoding='utf-8')
    except OSError as exc:
        print('Unable to request employee console restore:', exc, flush=True)
'''

CLOSE_OLD='''    def close_window(self):
        if self._closing:return
        if agent_hwnd():
            if not messagebox.askyesno('Close HID Security',
                'Stop any active recording and exit the monitoring engine?\\n'
                'This also closes the employee console.'):return
            self._closing=True
            if not user32.PostMessageW(agent_hwnd(),WM_COMMAND,ACTION['exit'],0):
                self._closing=False
                return messagebox.showerror('Exit failed','Windows rejected the exit command. Monitoring may remain active.')
            self._close_attempts=0
            self.after(250,self.wait_for_stop)
        else:self.destroy()
'''
CLOSE_NEW='''    def close_window(self):
        # X = minimize to visible tray. Recording state is NOT changed.
        # Use explicit Exit Application button or tray Exit to end monitoring.
        if self._closing:return
        if not agent_hwnd():
            return self.notice_and_show('Tray unavailable. Use Exit application safely to close.')
        self.withdraw()

    def exit_application(self):
        if self._closing:return
        if agent_hwnd():
            if not messagebox.askyesno('Exit HID Security',
                'Stop any active recording and exit the monitoring engine?\\n'
                'The application and its SOC will then close.'):return
            self._closing=True
            if not user32.PostMessageW(agent_hwnd(),WM_COMMAND,ACTION['exit'],0):
                self._closing=False
                return messagebox.showerror('Exit failed','Windows rejected the exit command. Monitoring may remain active.')
            self._close_attempts=0
            self.after(250,self.wait_for_stop)
        elif self.owned_agent is not None and self.owned_agent.poll() is None:
            self.notice_and_show('The agent is starting or saving. Wait for it to finish before exiting.')
        else:self._close_console_and_owned_soc()
'''


def exact_change(code, old,new,file):
    return base.exact_replace(code,old,new,file)


def patch_console(text):
    file='phase41_unified_console.py'
    start=text.index(SOC_OLD_START)
    end=text.index(SOC_OLD_END,start)
    text=text[:start]+SOC_NEW+text[end:]
    begin=text.index("    def close_window(self):\n")
    finish=text.index("    def wait_for_stop(self):\n",begin)
    text=text[:begin]+CLOSE_NEW+text[finish:]
    text=exact_change(text,"'Exit application safely',self.close_window", "'Exit application safely',self.exit_application",file)
    # Restore is polled even while console is hidden, because Tk after() continues.
    text=exact_change(text,"    def poll(self):\n        if not self.winfo_exists():return\n",
        "    def poll(self):\n        if not self.winfo_exists():return\n        self._check_restore_request()\n        if self.state()=='withdrawn' and not agent_hwnd():self.deiconify()\n",file)
    # Ensure a stale request cannot pop up a new console unexpectedly.
    text=exact_change(text, "        self._build()\n        self.protocol('WM_DELETE_WINDOW',self.close_window)",
        "        self._build()\n        self._restore_flag=ROOT/'outputs'/'phase44'/'restore.flag'\n        try:self._restore_flag.unlink(missing_ok=True)\n        except OSError:pass\n        self.protocol('WM_DELETE_WINDOW',self.close_window)",file)
    return text


def prepare():
    previous.prepare()  # copies/stages and applies its headless-agent fix
    base.RELEASE = base.ROOT/'dist_phase44'/'HIDSecurity'
    # Copy Phase 43 staged code into an isolated Phase 44 source directory.
    import shutil
    phase43_stage=base.STAGE
    new_stage=base.ROOT/'_phase44_build'/'source'
    new_stage.mkdir(parents=True,exist_ok=True)
    for path in phase43_stage.iterdir():
        if path.is_file():shutil.copy2(path,new_stage/path.name)
    for filename,patch in [('phase38_tray_agent.py',lambda t:exact_change(t,TRAY_OLD,TRAY_NEW,'phase38_tray_agent.py')),
                           ('phase41_unified_console.py',patch_console)]:
        p=new_stage/filename
        p.write_text(patch(p.read_text(encoding='utf-8')),encoding='utf-8')
        py_compile.compile(str(p),doraise=True)
    base.STAGE=new_stage
    base.BUILD=base.ROOT/'_phase44_build'
    # Phase 43 already initialized its own release; Phase 44 gets its own data copy.
    model=base.ROOT/'outputs'/'phase23'/'keyrecs_rf.joblib'
    base.init_data(model)
    readme=base.RELEASE/'README_FIRST.txt'
    readme.write_text(readme.read_text(encoding='utf-8').replace('Phase 42','Phase 44')+
       '\nPhase 44: X hides console to tray; tray double-click/Show restores it.\n'
       'SOC launch waits for health response, logs errors to ProjectData/outputs/phase44/soc_startup.log.\n'
       'Exit using the explicit Exit application button (or Stop + Exit via tray).\n',encoding='utf-8')
    print('PHASE 44 PREPARED:',new_stage)
    print('Independent release location:',base.RELEASE)


if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--prepare-only',action='store_true')
    args=ap.parse_args()
    prepare()
    if not args.prepare_only:
        base.build()
        print('Phase 44 Windows build finished. Test on Windows before release.')

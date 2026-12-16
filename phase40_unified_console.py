"""Phase 40 – unified employee console for the tested Phase 38 Windows HID agent.

No keyboard event capture here: this app only sends native WM_COMMAND controls to the
existing opt-in system-tray engine. It is automatically started in STOPPED state.
The old native window is hidden once the tray icon is ready, while the modern
control center remains visible. Existing collector/model are unchanged.
Windows only, local opt-in research demonstration, NOT banking deployment software.
"""
from __future__ import annotations
import ctypes, json, os, re, sqlite3, subprocess, sys, tempfile, tkinter as tk
from ctypes import wintypes
from pathlib import Path
from tkinter import messagebox
import webbrowser

if os.name != 'nt':
    raise SystemExit('This control center runs on Windows only.')
ROOT=Path(__file__).resolve().parent
CONFIG=ROOT/'config'/'monitoring_allowlist.json'
AUDIT=ROOT/'outputs'/'phase36'/'control_audit.sqlite3'
AGENT=ROOT/'phase38_employee_agent.py'
SOC=ROOT/'phase39_soc_dashboard.py'
EXE_RE=re.compile(r'^[A-Za-z0-9][A-Za-z0-9._+-]{0,95}\.exe$',re.I)
# IDs from phase38_tray_agent.py, which reuses Phase34 IDs.
WIN_CLASS='HIDPhase34VisibleTrayResearchAgent'
WIN_TITLE='HID Security | Employee Monitor'
ID_START=2010 # dynamically checked below before use
user32=ctypes.WinDLL('user32',use_last_error=True)
user32.FindWindowW.argtypes=[wintypes.LPCWSTR,wintypes.LPCWSTR]
user32.FindWindowW.restype=wintypes.HWND
user32.PostMessageW.argtypes=[wintypes.HWND,wintypes.UINT,wintypes.WPARAM,wintypes.LPARAM]
user32.PostMessageW.restype=wintypes.BOOL
user32.IsWindow.argtypes=[wintypes.HWND]
user32.IsWindow.restype=wintypes.BOOL
user32.ShowWindow.argtypes=[wintypes.HWND,ctypes.c_int]
user32.ShowWindow.restype=wintypes.BOOL
WM_COMMAND=0x0111
WM_CLOSE=0x0010

# Read the installed Phase38 module constants without importing it (importing
# initializes native hooks / Win32 APIs). The IDs are verified during installation.
import ast
TRAY_SOURCE=ROOT/'phase38_tray_agent.py'
COLLECTOR_SOURCE=ROOT/'phase17_auto_collector.py'
BASE_SOURCE=ROOT/'phase33_background_agent.py'
def constant_from_file(path,key):
    tree=ast.parse(path.read_text(encoding='utf-8'))
    for node in tree.body:
        if isinstance(node,ast.Assign) and any(isinstance(t,ast.Name) and t.id==key for t in node.targets):
            if isinstance(node.value,ast.Constant) and isinstance(node.value.value,int):
                return node.value.value
    raise ValueError('Missing numeric action constant '+key+' in '+str(path))
# The Phase38 tray binds the Start ID to collector.START_BUILTIN_ID and
# Pause ID to base.PAUSE_RESUME_ID; these are numeric constants in those modules.
ACTION={
    'start':constant_from_file(COLLECTOR_SOURCE,'START_BUILTIN_ID'),
    'pause':constant_from_file(BASE_SOURCE,'PAUSE_RESUME_ID'),
    'stop':constant_from_file(COLLECTOR_SOURCE,'STOP_ID'),
    'exit':constant_from_file(TRAY_SOURCE,'ID_EXIT'),
    'show':constant_from_file(TRAY_SOURCE,'ID_SHOW'),
}
COLORS={'bg':'#0c1422','panel':'#162237','card':'#1e2d43','border':'#2d4058',
        'text':'#eef3fa','muted':'#9bacbf','accent':'#41bb9b','accent_dark':'#13816c',
        'orange':'#e2ab62','red':'#e47b84','blue':'#82aafb'}

def agent_hwnd():
    h=user32.FindWindowW(WIN_CLASS,WIN_TITLE)
    return h if h and user32.IsWindow(h) else None

def audit_last():
    if not AUDIT.exists():return None
    try:
        with sqlite3.connect(f'{AUDIT.as_uri()}?mode=ro',uri=True,timeout=1) as c:
            return c.execute('SELECT event_type,happened_utc FROM control_events ORDER BY event_id DESC LIMIT 1').fetchone()
    except (OSError,sqlite3.Error):return None

def allowlist():
    if not CONFIG.exists():return ['notepad.exe']
    data=json.loads(CONFIG.read_text(encoding='utf-8'))
    names=data.get('allowed_apps')
    if not isinstance(names,list) or not 1<=len(names)<=30 or any(
        not isinstance(n,str) or not EXE_RE.fullmatch(n) for n in names):
        raise ValueError('Invalid application allowlist. Monitoring should remain stopped.')
    lower=[n.lower() for n in names]
    if len(lower)!=len(set(lower)):raise ValueError('Duplicate approved applications')
    return lower

def write_allowlist(names):
    if not 1<=len(names)<=30 or any(not EXE_RE.fullmatch(n) for n in names):
        raise ValueError('Allowlist must contain 1–30 valid .exe names')
    CONFIG.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(dir=CONFIG.parent,prefix='.allowlist_',suffix='.tmp')
    try:
        with os.fdopen(fd,'w',encoding='utf-8') as f:
            json.dump({'allowed_apps':names},f,indent=2)
            f.flush();os.fsync(f.fileno())
        os.replace(tmp,CONFIG)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)

class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title('HID Security | Employee Console (Research Preview)')
        self.geometry('990x650');self.minsize(830,570);self.configure(bg=COLORS['bg'])
        self.owned_agent=None;self.soc_process=None;self.tab='overview';self.notice='Opening monitoring engine in STOPPED mode. Harmless test text only.'
        self._start_requested=False;self._closing=False;self._hide_native=True;self._attempts=0
        self._last_running=False;self._last_event_id=self.audit_id()
        self._build()
        self.protocol('WM_DELETE_WINDOW',self.close_window)
        self.after(250,self.ensure_agent)
        self.after(350,self.poll)

    def label(self,parent,text,size=11,color='text',bold=False,**kw):
        return tk.Label(parent,text=text,bg=kw.pop('bg',parent.cget('bg')),
                 fg=COLORS.get(color,color),font=('Segoe UI',size,'bold' if bold else 'normal'),**kw)
    def button(self,parent,text,command,primary=False,width=None):
        return tk.Button(parent,text=text,command=command,cursor='hand2',
            bg=COLORS['accent_dark'] if primary else COLORS['card'],
            fg='white' if primary else COLORS['text'],activebackground=COLORS['accent_dark'],
            activeforeground='white',relief='flat',bd=0,padx=20,pady=13,
            font=('Segoe UI',10,'bold'),width=width)
    def _build(self):
        self.sidebar=tk.Frame(self,bg='#101d2f',width=230)
        self.sidebar.pack(side='left',fill='y');self.sidebar.pack_propagate(False)
        self.label(self.sidebar,'◈  HID SECURITY',16,'text',True,bg='#101d2f').pack(anchor='w',padx=22,pady=(28,2))
        self.label(self.sidebar,'RESEARCH PREVIEW • PHASE 40',9,'accent',True,bg='#101d2f').pack(anchor='w',padx=23,pady=(0,35))
        for name,view in [('◉   Overview','overview'),('▤   Approved apps','apps'),('ⓘ   About & privacy','about')]:
            b=tk.Button(self.sidebar,text=name,command=lambda v=view:self.switch(v),anchor='w',
                font=('Segoe UI',11),bg='#101d2f',fg=COLORS['text'],activebackground=COLORS['card'],
                activeforeground='white',relief='flat',bd=0,padx=22,pady=14,cursor='hand2')
            b.pack(fill='x',padx=9,pady=3)
        self.label(self.sidebar,'Local only  ·  No blocking',9,'muted',bg='#101d2f').pack(side='bottom',anchor='w',padx=22,pady=24)
        self.main=tk.Frame(self,bg=COLORS['bg']);self.main.pack(side='left',fill='both',expand=True)
        self.header=tk.Frame(self.main,bg=COLORS['bg']);self.header.pack(fill='x',padx=30,pady=(25,14))
        self.heading=self.label(self.header,'Monitoring overview',22,'text',True);self.heading.pack(side='left')
        self.badge=self.label(self.header,'● AGENT OFFLINE',10,'orange',True)
        self.badge.pack(side='right',pady=7)
        self.body=tk.Frame(self.main,bg=COLORS['bg']);self.body.pack(fill='both',expand=True,padx=30,pady=(5,20))
        self.switch('overview')
    def clear_body(self):
        for child in self.body.winfo_children():child.destroy()
    def panel(self,parent,pad=20):
        frame=tk.Frame(parent,bg=COLORS['panel'],highlightbackground=COLORS['border'],highlightthickness=1)
        return frame
    def switch(self,view):
        self.tab=view;self.clear_body()
        self.heading.config(text={'overview':'Monitoring overview','apps':'Approved applications','about':'About & privacy'}[view])
        {'overview':self.view_overview,'apps':self.view_apps,'about':self.view_about}[view]()

    def view_overview(self):
        top=self.panel(self.body);top.pack(fill='x',pady=(0,17))
        self.label(top,'MONITORING CONTROL',10,'accent',True).pack(anchor='w',padx=25,pady=(24,7))
        self.state_label=self.label(top,'Agent not running',20,'text',True);self.state_label.pack(anchor='w',padx=25)
        self.label(top,'Timing only · approved applications · all keyboard sources automatically',10,'muted').pack(anchor='w',padx=25,pady=(7,17))
        commands=tk.Frame(top,bg=COLORS['panel']);commands.pack(fill='x',padx=25,pady=(0,25))
        self.toggle_btn=self.button(commands,'Start Monitoring',self.toggle_monitor,primary=True)
        self.toggle_btn.pack(side='left',padx=(0,7))
        self.button(commands,'Pause / Resume',lambda:self.command('pause')).pack(side='left',padx=(0,7))
        self.button(commands,'Stop + Save',lambda:self.command('stop')).pack(side='left')
        row=tk.Frame(self.body,bg=COLORS['bg']);row.pack(fill='x',pady=(0,17))
        a=self.panel(row);a.pack(side='left',fill='both',expand=True,padx=(0,8))
        self.label(a,'APP SCOPE',10,'muted',True).pack(anchor='w',padx=18,pady=(18,7))
        self.apps_label=self.label(a,'Checking configuration',15,'text',True);self.apps_label.pack(anchor='w',padx=18,pady=(0,18))
        b=self.panel(row);b.pack(side='left',fill='both',expand=True,padx=(8,0))
        self.label(b,'DEVICE CAPTURE',10,'muted',True).pack(anchor='w',padx=18,pady=(18,7))
        self.label(b,'Automatic sources',15,'text',True).pack(anchor='w',padx=18,pady=(0,18))
        actions=self.panel(self.body);actions.pack(fill='x')
        self.label(actions,'QUICK ACTIONS',10,'accent',True).pack(anchor='w',padx=20,pady=(19,7))
        buttons=tk.Frame(actions,bg=COLORS['panel']);buttons.pack(anchor='w',padx=20,pady=(0,16))
        self.button(buttons,'Open SOC dashboard',self.open_soc).pack(side='left',padx=(0,9))
        self.button(buttons,'Engine details (advanced)',lambda:self.show_agent()).pack(side='left',padx=(0,9))
        self.button(buttons,'Exit application safely',self.close_window).pack(side='left')
        self.foot=self.label(self.body,self.notice,10,'muted',wraplength=610,justify='left');self.foot.pack(anchor='w',pady=(14,0))

    def view_apps(self):
        p=self.panel(self.body);p.pack(fill='both',expand=True)
        self.label(p,'Applications permitted for timing collection',15,'text',True).pack(anchor='w',padx=24,pady=(24,6))
        self.label(p,'Only executable names are checked; never test sensitive inputs. Saving safely restarts the engine in STOPPED mode.',10,'muted',wraplength=560,justify='left').pack(anchor='w',padx=24,pady=(0,17))
        try: names=allowlist()
        except (ValueError,OSError,json.JSONDecodeError) as e:
            messagebox.showerror('Config error',str(e));names=[]
        self.apps_list=tk.Listbox(p,bg='#111c2c',fg=COLORS['text'],selectbackground=COLORS['accent_dark'],
            font=('Consolas',12),height=9,bd=0,highlightthickness=0)
        self.apps_list.pack(fill='both',expand=True,padx=24,pady=(0,15))
        for name in names:self.apps_list.insert('end',name)
        row=tk.Frame(p,bg=COLORS['panel']);row.pack(fill='x',padx=24,pady=(0,12))
        self.entry=tk.Entry(row,bg='#111c2c',fg=COLORS['text'],insertbackground=COLORS['text'],
            font=('Segoe UI',11),bd=0,highlightthickness=1,highlightbackground=COLORS['border'])
        self.entry.pack(side='left',fill='x',expand=True,ipady=11,padx=(0,8))
        self.button(row,'Add',self.add_app).pack(side='left',padx=(0,8))
        self.button(row,'Remove',self.remove_app).pack(side='left')
        row2=tk.Frame(p,bg=COLORS['panel']);row2.pack(fill='x',padx=24,pady=(0,24))
        self.button(row2,'Save approved apps',self.save_apps,primary=True).pack(side='left')
        self.label(row2,'Stops & restarts engine safely',10,'orange').pack(side='left',padx=16)

    def view_about(self):
        p=self.panel(self.body);p.pack(fill='both',expand=True)
        self.label(p,'Research-grade HID timing monitor',17,'text',True).pack(anchor='w',padx=24,pady=(25,12))
        copy=(
          'This is an explicitly activated local research application. The monitoring agent ' 
          'collects timing summaries and USB context, not typed text, and does not block devices.\n\n'
          'The saved Random Forest is trained on timing features. Its score is not a calibrated ' 
          'probability of malicious activity. Device events are investigation context only.\n\n'
          'Process-name allowlisting is not executable authentication or password-field detection. ' 
          'Do not include browser logins, banking accounts, passwords, or private messages in testing.\n\n'
          'SOC dashboard is local and unauthenticated. This is not production banking security software. '
          'Use only with permission and harmless test material.'
        )
        self.label(p,copy,11,'text',wraplength=560,justify='left').pack(anchor='nw',padx=24,pady=(0,25))

    def add_app(self):
        name=self.entry.get().strip().lower()
        if not EXE_RE.fullmatch(name):return messagebox.showerror('Invalid app','Use a basename such as notepad.exe')
        names=list(self.apps_list.get(0,'end'))
        if name in names:return
        if len(names)>=30:return messagebox.showerror('Limit','Maximum 30 approved apps')
        self.apps_list.insert('end',name);self.entry.delete(0,'end')
    def remove_app(self):
        selected=self.apps_list.curselection()
        if selected:self.apps_list.delete(selected[0])
    def save_apps(self):
        names=list(self.apps_list.get(0,'end'))
        if not names:return messagebox.showerror('Empty allowlist','At least one application is required')
        if self._closing:return
        if not messagebox.askyesno('Apply application scope',
                'Save approved applications and safely restart the monitoring engine?\n'
                'Any active session will stop and save. Monitoring remains OFF after restart.'):
            return
        if not agent_hwnd():
            try:write_allowlist(names)
            except (OSError,ValueError) as e:return messagebox.showerror('Save failed',str(e))
            self.notice_and_show('Allowlist saved. Restart the console if the engine is offline.')
            messagebox.showinfo('Saved','Application allowlist saved.')
            return
        self.notice_and_show('Saving scope: requesting safe engine shutdown...')
        self._pending_apps=names;self._restart_attempts=0
        if not user32.PostMessageW(agent_hwnd(),WM_COMMAND,ACTION['exit'],0):
            self._pending_apps=None
            return messagebox.showerror('Restart failed','Unable to stop the monitoring engine; allowlist unchanged.')
        self.after(250,self._finish_scope_restart)

    def _finish_scope_restart(self):
        if agent_hwnd():
            self._restart_attempts+=1
            if self._restart_attempts>40:
                self._pending_apps=None
                return messagebox.showerror('Restart timed out',
                    'Monitoring engine did not exit. The old allowlist has not changed. Use the tray to exit safely.')
            self.after(250,self._finish_scope_restart)
            return
        names=self._pending_apps;self._pending_apps=None
        try:write_allowlist(names)
        except (OSError,ValueError) as e:return messagebox.showerror('Save failed',str(e))
        self._last_event_id=self.audit_id()
        self._start_requested=False;self._attempts=0;self.owned_agent=None;self._hide_native=True
        self.notice_and_show('Allowlist saved. Engine restarting in STOPPED mode.')
        self.after(250,self.ensure_agent)
        messagebox.showinfo('Approved apps updated',
            'Configuration saved. The engine will restart in STOPPED mode. Click Start Monitoring when ready.')

    def audit_id(self):
        if not AUDIT.exists():return 0
        try:
            with sqlite3.connect(f'{AUDIT.as_uri()}?mode=ro',uri=True,timeout=1) as c:
                row=c.execute('SELECT COALESCE(MAX(event_id),0) FROM control_events').fetchone()
                return int(row[0]) if row else 0
        except (OSError,sqlite3.Error):return 0

    def latest_new_event(self):
        if not AUDIT.exists():return None
        try:
            with sqlite3.connect(f'{AUDIT.as_uri()}?mode=ro',uri=True,timeout=1) as c:
                return c.execute('SELECT event_id,event_type FROM control_events WHERE event_id>? ORDER BY event_id DESC LIMIT 1',(self._last_event_id,)).fetchone()
        except (OSError,sqlite3.Error):return None

    def toggle_monitor(self):
        if not agent_hwnd():return self.notice_and_show('Engine is initializing; monitoring is OFF.')
        event=self.latest_new_event()
        # The single main control is Start or Stop. If paused, Stop also saves.
        self.command('stop' if event and event[1] in ('START','RESUME','PAUSE') else 'start')

    def show_agent(self):
        self._hide_native=False
        self.command('show')

    def ensure_agent(self):
        if agent_hwnd():
            if self._hide_native:
                user32.ShowWindow(agent_hwnd(),0)
            return
        if not self._start_requested:
            self._start_requested=True
            self.launch_agent()
        if self.owned_agent is not None and self.owned_agent.poll() is not None:
            self.notice_and_show('Engine exited during startup. Verify dependencies and try restarting this console.')
            return
        self._attempts += 1
        if self._attempts < 35:
            self.after(300,self.ensure_agent)
        else:
            self.notice_and_show('Monitoring engine did not become ready. Check requirements and restart.')

    def command(self,kind):
        hwnd=agent_hwnd()
        if not hwnd:
            return messagebox.showwarning('Agent offline','Launch the monitoring agent first.')
        ok=user32.PostMessageW(hwnd,WM_COMMAND,ACTION[kind],0)
        if not ok:return messagebox.showerror('Command failed','Windows rejected the agent command.')
        self.notice={'start':'Start requested. Confirm active status in the tray.',
                     'pause':'Pause/resume requested. Check monitoring state.',
                     'stop':'Stop/save requested. Pending scores may still be draining.',
                     'show':'Agent window requested.'}.get(kind,'Command sent.')
        if self.tab=='overview':self.foot.config(text=self.notice)
        self.after(250,self.ensure_agent)
        self.after(350,self.poll)

    def launch_agent(self):
        if agent_hwnd():return self.notice_and_show('Agent is already running.')
        if not AGENT.exists():return messagebox.showerror('Missing file',str(AGENT))
        required=[ROOT/'phase38_tray_agent.py',ROOT/'phase33_background_agent.py',ROOT/'phase30_live_monitor.py']
        missing=[str(x.name) for x in required if not x.exists()]
        if missing:return messagebox.showerror('Missing dependencies',', '.join(missing))
        try:
            self.owned_agent=subprocess.Popen([sys.executable,str(AGENT)],cwd=str(ROOT),
                creationflags=subprocess.CREATE_NO_WINDOW,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            self.notice='Monitoring engine initializing; capture stays OFF until you select Start Monitoring.'
            if self.tab=='overview':self.foot.config(text=self.notice)
        except OSError as exc:messagebox.showerror('Start failed',str(exc))

    def exit_agent(self):
        if not agent_hwnd():return self.notice_and_show('No agent running.')
        if not messagebox.askyesno('Exit agent','Exit the tray agent? Any active recording will stop and save.'):return
        self.command('exit')
    def notice_and_show(self,text):
        self.notice=text
        if self.tab=='overview':self.foot.config(text=text)

    def open_soc(self):
        import socket
        try:
            with socket.create_connection(('127.0.0.1',8501),timeout=.4):
                webbrowser.open('http://127.0.0.1:8501');return
        except OSError:pass
        if not SOC.exists():return messagebox.showerror('SOC missing',str(SOC))
        try:
            self.soc_process=subprocess.Popen([sys.executable,'-m','streamlit','run',str(SOC),
                 '--server.address','127.0.0.1','--server.port','8501',
                 '--server.headless','true'],cwd=str(ROOT),creationflags=subprocess.CREATE_NEW_CONSOLE)
            self.notice='SOC starting at http://127.0.0.1:8501; open it after Streamlit starts.'
            if self.tab=='overview':self.foot.config(text=self.notice)
            self.after(3500,lambda:webbrowser.open('http://127.0.0.1:8501'))
        except OSError as exc:messagebox.showerror('SOC failed',str(exc))

    def poll(self):
        if not self.winfo_exists():return
        running=bool(agent_hwnd())
        new=self.latest_new_event() if running else None
        evt=new[1] if new else None
        # UI state is advisory; not an independent capture-system verification.
        if not running: state='Engine offline';badge='● OFFLINE';color='orange'
        elif evt in ('START','RESUME'):state='Monitoring active';badge='● MONITORING';color='accent'
        elif evt=='PAUSE':state='Monitoring paused';badge='● PAUSED';color='orange'
        elif evt=='STOP':state='Monitoring stopped';badge='● STOPPED';color='blue'
        else:state='Ready · monitoring stopped';badge='● READY';color='blue'
        self.badge.config(text=badge,fg=COLORS[color])
        if self.tab=='overview':
            self.state_label.config(text=state)
            self.toggle_btn.config(text=('Stop Monitoring' if evt in ('START','RESUME','PAUSE') else 'Start Monitoring'),
                bg=(COLORS['red'] if evt in ('START','RESUME','PAUSE') else COLORS['accent_dark']))
            try:
                names=allowlist();self.apps_label.config(text=f'{len(names)} approved app(s)')
            except (OSError,ValueError,json.JSONDecodeError):self.apps_label.config(text='Invalid configuration')
        self.after(1800,self.poll)
    def close_window(self):
        if self._closing:return
        if agent_hwnd():
            if not messagebox.askyesno('Close HID Security',
                'Stop any active recording and exit the monitoring engine?\n'
                'This also closes the employee console.'):return
            self._closing=True
            if not user32.PostMessageW(agent_hwnd(),WM_COMMAND,ACTION['exit'],0):
                self._closing=False
                return messagebox.showerror('Exit failed','Windows rejected the exit command. Monitoring may remain active.')
            self._close_attempts=0
            self.after(250,self.wait_for_stop)
        else:self.destroy()

    def wait_for_stop(self):
        if not agent_hwnd():return self.destroy()
        self._close_attempts+=1
        if self._close_attempts>40:
            self._closing=False
            return messagebox.showwarning('Engine still running',
                'The monitoring process has not exited. The console remains open. '
                'Use the visible tray controls and verify shutdown before closing.')
        self.after(250,self.wait_for_stop)

if __name__=='__main__':App().mainloop()

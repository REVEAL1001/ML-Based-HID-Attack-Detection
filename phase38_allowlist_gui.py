"""Local-only allowlist editor for Phase 38. Settings take effect on next agent launch.

Uses executable basenames as a usability scope, not authentic executable identity.
Do not allow sensitive apps or real banking workflows. No typed data handled.
"""
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import tkinter as tk
from tkinter import messagebox, ttk

ROOT = Path(os.environ.get('HID_SOC_HOME', str(Path(__file__).resolve().parent))).resolve()
FILE = ROOT / 'config' / 'monitoring_allowlist.json'
PATTERN = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._+-]{0,95}\.exe$', re.I)


def load_names():
    if not FILE.exists():
        return ['notepad.exe']
    raw = json.loads(FILE.read_text(encoding='utf-8'))
    names = raw['allowed_apps']
    if not isinstance(names, list) or len(names) > 30 or any(
        not isinstance(s, str) or not PATTERN.fullmatch(s) for s in names
    ):
        raise ValueError('Invalid allowlist config. Inspect the file manually before saving.')
    return names


class Settings(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title('HID Security | Approved Applications')
        self.geometry('560x460')
        self.minsize(500,420)
        self.configure(background='#F6F8FB')
        style = ttk.Style(self)
        if 'clam' in style.theme_names(): style.theme_use('clam')
        style.configure('Main.TButton',padding=(12,8),font=('Segoe UI',10))
        style.configure('Main.TLabel',font=('Segoe UI',10),background='#F6F8FB',foreground='#293547')
        frame=ttk.Frame(self,padding=22)
        frame.pack(fill='both',expand=True)
        ttk.Label(frame,text='Approved applications',font=('Segoe UI',18,'bold')).pack(anchor='w')
        ttk.Label(frame,text='Timing capture is permitted only while one of these apps is focused.',wraplength=490).pack(anchor='w',pady=(5,12))
        self.lst=tk.Listbox(frame,height=8,font=('Segoe UI',11),selectmode='browse',exportselection=False)
        self.lst.pack(fill='both',expand=True,pady=(0,12))
        try:
            for item in load_names(): self.lst.insert(tk.END,item)
        except (OSError,ValueError,KeyError,TypeError) as exc:
            messagebox.showerror('Invalid configuration',str(exc))
            self.destroy()
            return
        row=ttk.Frame(frame)
        row.pack(fill='x')
        self.entry=ttk.Entry(row,font=('Segoe UI',11))
        self.entry.pack(side='left',fill='x',expand=True,padx=(0,8))
        ttk.Button(row,text='Add',command=self.add,style='Main.TButton').pack(side='left')
        ttk.Button(row,text='Remove selected',command=self.remove,style='Main.TButton').pack(side='left',padx=(8,0))
        ttk.Label(frame,text='Use executable names like notepad.exe. Process names can be spoofed; this does not detect password fields.',wraplength=490,foreground='#9A4F25').pack(anchor='w',pady=(12,12))
        bottom=ttk.Frame(frame)
        bottom.pack(fill='x')
        ttk.Button(bottom,text='Save allowlist',command=self.save,style='Main.TButton').pack(side='right')
        ttk.Label(bottom,text='Restart agent to apply changes.').pack(side='left')

    def add(self):
        val=self.entry.get().strip().lower()
        if not PATTERN.fullmatch(val):
            messagebox.showerror('Invalid application','Enter a Windows executable basename, e.g. notepad.exe')
            return
        existing=[self.lst.get(i) for i in range(self.lst.size())]
        if val in existing: return
        if len(existing)>=30:
            messagebox.showerror('Too many','Limit: 30 applications')
            return
        self.lst.insert(tk.END,val)
        self.entry.delete(0,tk.END)

    def remove(self):
        selected=self.lst.curselection()
        if selected:self.lst.delete(selected[0])

    def save(self):
        apps=[self.lst.get(i) for i in range(self.lst.size())]
        if not apps:
            messagebox.showerror('Empty allowlist','At least one approved app is required.')
            return
        if not messagebox.askyesno('Confirm changes','Only use apps with harmless test text. Apply this allowlist after restarting the agent?'):
            return
        FILE.parent.mkdir(parents=True,exist_ok=True)
        # Atomic update so the agent never reads a partially written JSON config.
        fd,tmp=tempfile.mkstemp(dir=str(FILE.parent),prefix='.allowlist_',suffix='.tmp')
        try:
            with os.fdopen(fd,'w',encoding='utf-8') as handle:
                json.dump({'allowed_apps':apps},handle,indent=2)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp,FILE)
        finally:
            if os.path.exists(tmp):os.unlink(tmp)
        messagebox.showinfo('Saved','Allowlist saved. Restart the monitoring agent before testing.')

if __name__=='__main__':
    Settings().mainloop()

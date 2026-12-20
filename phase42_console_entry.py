"""Unified employee GUI; controls separate visible research tray engine."""
from pathlib import Path
import os,sys

def main():
    if getattr(sys,'frozen',False):
        data=Path(sys.executable).resolve().parent.parent/'ProjectData'
    else:
        data=Path(__file__).resolve().parents[1]/'ProjectData'
    os.environ['HID_SOC_HOME']=str(data.resolve())
    os.chdir(data)
    from phase41_unified_console import App
    App().mainloop()
if __name__=='__main__':main()

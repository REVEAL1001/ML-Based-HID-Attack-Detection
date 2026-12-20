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
    import ctypes
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.CreateMutexW.restype = ctypes.c_void_p
    mutex = kernel.CreateMutexW(None, False, r'Local\HIDSecurityEmployeeConsole')
    if not mutex:
        raise ctypes.WinError(ctypes.get_last_error())
    if ctypes.get_last_error() == 183:
        flag = data / 'outputs/phase44/restore.flag'
        flag.parent.mkdir(parents=True, exist_ok=True)
        flag.touch()
        return
    from phase41_unified_console import App
    App().mainloop()
if __name__=='__main__':main()

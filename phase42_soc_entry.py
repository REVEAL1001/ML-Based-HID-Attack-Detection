"""Packaged local-only Streamlit SOC. No remote listening or authentication."""
from pathlib import Path
import os,sys

def main():
    port = '8501'
    if len(sys.argv) == 3 and sys.argv[1] == '--smoke-port':
        port = str(int(sys.argv[2]))
        if not 1024 <= int(port) <= 65535:
            raise SystemExit("Invalid smoke-test port")
    if getattr(sys,'frozen',False):
        package=Path(sys._MEIPASS).resolve()
        data=Path(sys.executable).resolve().parent.parent/'ProjectData'
    else:
        package=Path(__file__).resolve().parent
        data=package.parents[1]/'ProjectData'
    page=package/'phase39_soc_dashboard.py'
    if not page.is_file():
        raise SystemExit('Packaged SOC page missing: '+str(page))
    os.environ['HID_SOC_HOME']=str(data.resolve())
    os.chdir(data)
    from streamlit.web.cli import main as cli_main
    sys.argv=['streamlit','run',str(page),'--server.address','127.0.0.1',
              '--theme.base','dark','--theme.primaryColor','#41bb9b',
              '--server.port',port,'--server.headless','true',
              '--server.fileWatcherType','none','--browser.gatherUsageStats','false']
    # PHASE45_SOC_DEVELOPMENT_MODE_FIX: packaged Streamlit runs with a fixed localhost port.
    import os as _soc_os
    import sys as _soc_sys
    _soc_os.environ["STREAMLIT_GLOBAL_DEVELOPMENT_MODE"] = "false"
    _soc_sys.argv = [a for a in _soc_sys.argv if not a.startswith("--global.developmentMode")]
    _soc_sys.argv.append("--global.developmentMode=false")
    cli_main()
if __name__=='__main__':main()

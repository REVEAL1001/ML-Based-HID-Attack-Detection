"""Packaged local-only Streamlit SOC. No remote listening or authentication."""
from pathlib import Path
import os,sys

def main():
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
              '--server.port','8501','--server.headless','true',
              '--server.fileWatcherType','none','--browser.gatherUsageStats','false']
    cli_main()
if __name__=='__main__':main()

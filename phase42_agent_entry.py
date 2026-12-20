"""Frozen executable entry: local opt-in agent, initially STOPPED."""
from pathlib import Path
import os,sys

def main():
    data=(Path(sys.executable).resolve().parent.parent/'ProjectData') if getattr(sys,'frozen',False) else Path(__file__).resolve().parents[1]/'ProjectData'
    if not (data/'outputs/phase23/keyrecs_rf.joblib').is_file():
        raise SystemExit('Trusted model missing from '+str(data))
    os.environ['HID_SOC_HOME']=str(data.resolve())
    os.chdir(data)
    from phase41_employee_agent import main as app_main
    app_main()
if __name__=='__main__':main()

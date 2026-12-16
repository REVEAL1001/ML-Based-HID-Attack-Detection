"""Frozen agent entry point. Explicit, visible opt-in capture; never auto-starts recording."""
import os
from pathlib import Path
import sys


def data_dir():
    if getattr(sys, 'frozen', False):
        return Path(sys.executable).resolve().parent.parent / 'ProjectData'
    return Path(__file__).resolve().parents[1] / 'ProjectData'


def main():
    folder = data_dir().resolve()
    model = folder / 'outputs' / 'phase23' / 'keyrecs_rf.joblib'
    if not model.is_file():
        raise SystemExit('Missing trusted model in ' + str(model))
    os.environ['HID_SOC_HOME'] = str(folder)
    os.chdir(folder)
    from phase36_hardened_agent import main as agent_main
    return agent_main()


if __name__ == '__main__':
    main()

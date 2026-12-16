"""Frozen SOC: invoke bundled Streamlit CLI with bundled source dashboard."""
import os
from pathlib import Path
import sys


def main():
    if getattr(sys, 'frozen', False):
        package = Path(getattr(sys, '_MEIPASS')).resolve()
        folder = Path(sys.executable).resolve().parent.parent / 'ProjectData'
    else:
        package = Path(__file__).resolve().parent
        folder = package.parents[1] / 'ProjectData'
    dashboard = package / 'phase28_soc_dashboard.py'
    if not dashboard.is_file():
        raise SystemExit('Bundled Streamlit dashboard was not found: ' + str(dashboard))
    os.environ['HID_SOC_HOME'] = str(folder.resolve())
    os.chdir(folder)
    from streamlit.web.cli import main as streamlit_main
    sys.argv = ['streamlit', 'run', str(dashboard),
                '--server.address', '127.0.0.1', '--server.port', '8501',
                '--server.headless', 'true', '--server.fileWatcherType', 'none',
                '--browser.gatherUsageStats', 'false']
    return streamlit_main()


if __name__ == '__main__':
    main()

"""Patch Phase 44 SOC entry point's Streamlit frozen-app development-mode conflict.

Run this from any working directory. This tool only changes phase42_soc_entry.py
in the supplied --project folder, and creates a timestamped backup first.
"""
from __future__ import annotations

import argparse
import ast
import datetime
import pathlib
import re
import shutil
import sys


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project', type=pathlib.Path, default=pathlib.Path(__file__).resolve().parent)
    args = parser.parse_args()
    target = args.project / 'phase42_soc_entry.py'
    if not target.exists():
        print(f'ERROR: Missing {target}. Locate the Phase 42/44 SOC source and place this script in its project folder.')
        return 2
    source = target.read_text(encoding='utf-8-sig')
    if 'PHASE44_SOC_DEV_MODE_FIX' in source:
        print('Already patched:', target)
        return 0
    # Find the actual Streamlit CLI invocation and insert immediately before it,
    # so an existing sys.argv assignment in main() cannot overwrite our flag.
    invocation = re.search(r'(?m)^(?P<indent>[ \t]+)(?P<call>(?:cli|stcli)\.main\(\))\s*$', source)
    if invocation is None:
        print('ERROR: Cannot safely locate cli.main() in phase42_soc_entry.py. No changes made.')
        return 3
    indent = invocation.group('indent')
    replacement = (
        f'{indent}# PHASE44_SOC_DEV_MODE_FIX: frozen Streamlit must not use dev mode.\n'
        f'{indent}import os as _soc_os\n'
        f'{indent}import sys as _soc_sys\n'
        f'{indent}_soc_os.environ["STREAMLIT_GLOBAL_DEVELOPMENT_MODE"] = "false"\n'
        f'{indent}_soc_sys.argv = [a for a in _soc_sys.argv if not a.startswith("--global.developmentMode")]\n'
        f'{indent}_soc_sys.argv.append("--global.developmentMode=false")\n'
        f'{indent}{invocation.group("call")}'
    )
    patched = source[:invocation.start()] + replacement + source[invocation.end():]
    try:
        ast.parse(patched, filename=str(target))
    except SyntaxError as exc:
        print('ERROR: Patched code failed syntax verification:', exc)
        return 4
    stamp = datetime.datetime.now().strftime('%Y%m%d_%H%M%S')
    backup = target.with_name(f'{target.stem}.backup_{stamp}{target.suffix}')
    shutil.copy2(target, backup)
    target.write_text(patched, encoding='utf-8')
    print('SOC development-mode conflict patched successfully.')
    print('Patched:', target)
    print('Backup :', backup)
    print('Next: rebuild Phase 44 using build_phase44.py and test the SOC.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

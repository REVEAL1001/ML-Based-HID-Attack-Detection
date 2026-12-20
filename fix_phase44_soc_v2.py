"""Fix Streamlit's PyInstaller development-mode/port conflict in Phase 44.

Only patches the local phase42_soc_entry.py source. A backup is made first.
"""
from __future__ import annotations
import argparse
import ast
from datetime import datetime
from pathlib import Path
import re
import shutil

MARKER = 'PHASE45_SOC_DEVELOPMENT_MODE_FIX'

def patch(source: str) -> str:
    if MARKER in source:
        return source
    # Match the observed function in the bundled Phase 42/44 entry, and older aliases.
    match = re.search(r'(?m)^(?P<indent>[ \t]+)(?P<call>(?:cli_main|cli\.main|stcli\.main)\(\))\s*$',source)
    if not match:
        raise ValueError('Cannot find cli_main(), cli.main(), or stcli.main() as a standalone call; no changes made.')
    indent=match.group('indent')
    # At call site, after sys.argv assignment, ensure both environment and CLI agree.
    injection=(
        f'{indent}# {MARKER}: packaged Streamlit runs with a fixed localhost port.\n'
        f'{indent}import os as _soc_os\n'
        f'{indent}import sys as _soc_sys\n'
        f'{indent}_soc_os.environ["STREAMLIT_GLOBAL_DEVELOPMENT_MODE"] = "false"\n'
        f'{indent}_soc_sys.argv = [a for a in _soc_sys.argv if not a.startswith("--global.developmentMode")]\n'
        f'{indent}_soc_sys.argv.append("--global.developmentMode=false")\n'
        f'{indent}{match.group("call")}')
    modified=source[:match.start()] + injection + source[match.end():]
    ast.parse(modified)
    return modified

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project',type=Path,default=Path(__file__).resolve().parent)
    args=parser.parse_args()
    target=args.project/'phase42_soc_entry.py'
    if not target.is_file():
        parser.error(f'Missing {target} (run from the folder containing Phase 44 build sources).')
    original=target.read_text(encoding='utf-8-sig')
    if MARKER in original:
        print('ALREADY PATCHED:',target)
        return 0
    try:
        modified=patch(original)
    except (ValueError,SyntaxError) as exc:
        print('ERROR:',exc)
        return 2
    stamp=datetime.now().strftime('%Y%m%d_%H%M%S')
    backup=target.with_name(f'{target.stem}.backup_{stamp}{target.suffix}')
    shutil.copy2(target,backup)
    target.write_text(modified,encoding='utf-8')
    print('SUCCESS: Streamlit development-mode conflict patch applied.')
    print('Source:',target)
    print('Backup:',backup)
    print('Now rebuild with build_phase44.py. Existing EXEs are unchanged until rebuilt.')
    return 0

if __name__=='__main__':
    raise SystemExit(main())

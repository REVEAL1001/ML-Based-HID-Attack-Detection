"""Phase 43: single-window Windows build, based on Phase 42's known code.
Edits staged copies only; does not change original Phase 41/42 scripts.
"""
import argparse
import py_compile
import phase42_base_builder as base


def patch_agent(text):
    filename = 'phase38_tray_agent.py'
    old = '''def show_main_window():
    user32.ShowWindow(_hwnd, SW_RESTORE)
    user32.SetForegroundWindow(_hwnd)
'''
    new = '''def show_main_window():
    # Tray double-click restores the one real employee console.
    user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
    user32.FindWindowW.restype = wintypes.HWND
    console = user32.FindWindowW(None, "HID Security | Employee Console (Research Preview)")
    if console:
        user32.ShowWindow(console, SW_RESTORE)
        user32.SetForegroundWindow(console)
    else:
        print("Console not running. Tray Stop and Exit remain available.", flush=True)
'''
    text = base.exact_replace(text, old, new, filename)
    start = text.find('    def control(cls, text, x, y, width, height, ctl_id=None):\n', text.find('def open_ui():'))
    end = text.find('    if not tray_update(install=True):\n', start)
    if start < 0 or end <= start:
        raise RuntimeError('Unexpected tray source: refusing patch')
    text = text[:start] + '''    # Hidden Raw Input message target; no secondary monitor controls.
    # BackgroundLab.say() already works with a None status handle.
    collector.lab.status = None

''' + text[end:]
    # Strip WS_VISIBLE (0x10000000) from original CreateWindowExW window style.
    text = base.exact_replace(text, '0x10CF0000, 220, 155, 895, 365, None, None, hinst, None)',
                              '0x00CF0000, 220, 155, 895, 365, None, None, hinst, None)', filename)
    text = base.exact_replace(text, '''    user32.ShowWindow(_hwnd, SW_SHOW)
    user32.UpdateWindow(_hwnd)
    print("EMPLOYEE AGENT READY: STOPPED. Choose Start Monitoring to begin.", flush=True)
    print("Window X minimizes to visible tray. Right-click tray icon for Pause/Stop/Exit.", flush=True)
''', '''    # HWND stays hidden but registered for WM_INPUT and WM_COMMAND.
    print("HEADLESS AGENT READY: STOPPED. Employee console is the only visible window.", flush=True)
    print("Tray icon available for Stop/Pause/Exit; monitoring requires explicit Start.", flush=True)
''', filename)
    return text


def patch_console(text):
    old = "        self.button(buttons,'Engine details (advanced)',lambda:self.show_agent()).pack(side='left',padx=(0,9))\n"
    if text.count(old) != 1:
        raise RuntimeError('Unexpected console layout: refusing patch')
    return text.replace(old, '', 1)


def prepare():
    # Do not overwrite the previous tested Phase 42 output.
    base.RELEASE = base.ROOT / 'dist_phase43' / 'HIDSecurity'
    base.stage_sources()
    staged = base.STAGE
    for name, patch in [('phase38_tray_agent.py', patch_agent),
                        ('phase41_unified_console.py', patch_console)]:
        path = staged / name
        path.write_text(patch(path.read_text(encoding='utf-8')), encoding='utf-8')
        py_compile.compile(str(path), doraise=True)
    a = (staged / 'phase38_tray_agent.py').read_text(encoding='utf-8')
    assert 'control("BUTTON"' not in a
    assert 'user32.ShowWindow(_hwnd, SW_SHOW)' not in a
    assert '0x00CF0000, 220' in a
    assert 'RIDEV_INPUTSINK' in a and 'tray_update(install=True)' in a
    assert 'collector.lab.status = None' in a
    print('PHASE 43 READY: hidden Raw Input HWND, visible tray, no legacy controls.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--prepare-only', action='store_true')
    args = parser.parse_args()
    prepare()
    if not args.prepare_only:
        base.build()
        print('PHASE 43 BUILT; Windows runtime acceptance test still required.')

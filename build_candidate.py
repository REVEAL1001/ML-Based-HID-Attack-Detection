"""Build an isolated, data-free research candidate using the tested staging patches."""
import py_compile
import tempfile
from pathlib import Path

import build_phase43 as previous
import build_phase44 as current
import phase42_base_builder as base
from runtime_checks import load_trusted_model


def prepare(parent=None):
    load_trusted_model(base.ROOT / "outputs/phase23/keyrecs_rf.joblib")
    target = Path(tempfile.mkdtemp(prefix="candidate-", dir=parent or base.ROOT))
    print("Candidate directory", target, flush=True)
    base.BUILD = target / "build"
    base.STAGE = base.BUILD / "source"
    base.RELEASE = target / "HIDSecurity"
    base.stage_sources(include_history=False)
    for filename, patch in [
        ("phase38_tray_agent.py", previous.patch_agent),
        ("phase41_unified_console.py", previous.patch_console),
        ("phase38_tray_agent.py", lambda s: base.exact_replace(s, current.TRAY_OLD, current.TRAY_NEW, "tray")),
        ("phase41_unified_console.py", current.patch_console),
    ]:
        path = base.STAGE / filename
        path.write_text(patch(path.read_text(encoding="utf-8")), encoding="utf-8")
        py_compile.compile(str(path), doraise=True)
    (base.RELEASE / "README_FIRST.txt").write_text(
        "HID Security research candidate\nStart_HIDSecurity.cmd opens the employee console.\n"
        "Monitoring starts OFF. Use authorized harmless test input only.\n"
        "X minimizes to the tray. Use Exit application safely to finish.\n"
        "SOC is local and has no login. Keep ProjectData private.\n", encoding="utf-8")
    return target


if __name__ == "__main__":
    prepare()
    base.build()

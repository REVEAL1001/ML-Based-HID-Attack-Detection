"""Windows smoke checks against a fresh, private-data-free candidate."""
import argparse
import asyncio
import hashlib
import shutil
import socket
import subprocess
import tempfile
import time
import zipfile
from pathlib import Path

from phase41_policy import default_data, from_data, load_policy
from runtime_checks import load_trusted_model, soc_ready


async def dashboard(port):
    from streamlit.proto.BackMsg_pb2 import BackMsg
    from streamlit.proto.ForwardMsg_pb2 import ForwardMsg
    from websockets.asyncio.client import connect

    ws = await connect(f"ws://127.0.0.1:{port}/_stcore/stream",
                       subprotocols=["streamlit"], open_timeout=5, proxy=None)
    try:
        request = BackMsg()
        request.rerun_script.query_string = ""
        await ws.send(request.SerializeToString())
        rendered = False
        while True:
            raw = await ws.recv()
            if not raw:
                raise RuntimeError("Dashboard closed before rendering")
            message = ForwardMsg.FromString(raw)
            if message.HasField("delta"):
                element = message.delta.new_element
                if element.HasField("exception"):
                    raise RuntimeError(element.exception.message)
                rendered |= b"Keyboard activity" in raw
            if message.HasField("script_finished"):
                if not rendered:
                    raise RuntimeError("Device view did not render")
                return
    finally:
        await ws.close()


async def render(port):
    await asyncio.wait_for(dashboard(port), timeout=60)


def check_soc(release):
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    with tempfile.TemporaryDirectory() as directory:
        temp = Path(directory)
        (temp / "ProjectData").mkdir()
        shutil.copytree(release / "SOC", temp / "SOC")
        with (temp / "server.log").open("wb") as log:
            process = subprocess.Popen([str(temp / "SOC/HIDSecuritySOC.exe"), "--smoke-port", str(port)],
                                       cwd=temp, creationflags=subprocess.CREATE_NO_WINDOW,
                                       stdout=log, stderr=subprocess.STDOUT)
        try:
            deadline = time.monotonic() + 90
            while not soc_ready(process, port):
                if process.poll() is not None or time.monotonic() > deadline:
                    detail = (temp / "server.log").read_text(errors="replace")[-1200:]
                    raise RuntimeError(f"Owned SOC failed to become ready. {detail}")
                time.sleep(0.5)
            print("PASS owned loopback health", flush=True)
            asyncio.run(render(port))
            print("PASS packaged dashboard render", flush=True)
        finally:
            if process.poll() is None:
                process.terminate()
            process.wait(timeout=10)


def check(release):
    files = ["Console/HIDSecurity.exe", "Agent/HIDSecurityAgent.exe", "SOC/HIDSecuritySOC.exe",
             "Start_HIDSecurity.cmd", "SOC/_internal/phase39_soc_dashboard.py"]
    for name in files:
        if not (release / name).stat().st_size:
            raise ValueError(name)
    data = release / "ProjectData"
    allowed = {"MODEL_SHA256.txt", "outputs/phase23/keyrecs_rf.joblib",
               "outputs/phase23/model_metadata.json", "config/monitoring_allowlist.json"}
    if {p.relative_to(data).as_posix() for p in data.rglob("*") if p.is_file()} != allowed:
        raise ValueError("Unexpected or missing ProjectData files")
    if load_policy(data / "config/monitoring_allowlist.json") != from_data(default_data()):
        raise ValueError("Candidate needs the restrictive default policy")
    model = load_trusted_model(data / "outputs/phase23/keyrecs_rf.joblib")
    if model["version"] != 1 or len(model["features"]) != 11:
        raise ValueError("Unexpected model")
    print("PASS executables, data inventory, model and policy", flush=True)
    agent = subprocess.run([str(release / files[1]), "--help"], cwd=release,
                           capture_output=True, timeout=120, creationflags=subprocess.CREATE_NO_WINDOW)
    if agent.returncode or b"--policy-file" not in agent.stdout:
        raise RuntimeError(agent.stderr.decode(errors="replace"))
    print("PASS agent imports without starting input collection", flush=True)
    check_soc(release)


def archive(release):
    path = release.parent / "HIDSecurity-RC1.zip"
    with zipfile.ZipFile(path, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=2) as output:
        for item in sorted(release.rglob("*")):
            output.write(item, item.relative_to(release.parent))
    with zipfile.ZipFile(path) as saved:
        if saved.testzip() is not None:
            raise RuntimeError("ZIP verification failed")
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    path.with_suffix(".sha256").write_text(f"{digest}  {path.name}\n", encoding="ascii")
    print("PASS archive", path, digest)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("release", type=Path)
    parser.add_argument("--archive", action="store_true")
    args = parser.parse_args()
    root = args.release.resolve()
    check(root)
    if args.archive:
        archive(root)

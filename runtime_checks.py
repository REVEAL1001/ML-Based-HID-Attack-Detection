"""Checks shared by source and packaged launchers."""
import hashlib
import io
import os
import subprocess
from http.client import HTTPConnection, HTTPException
from pathlib import Path

MODEL_SHA256 = "1704a07e828dc3da752bc8bf246e615bd2c2f589e9314522f3eac7dea2c8084e"


def load_trusted_model(path):
    import joblib
    content = path.read_bytes()
    if hashlib.sha256(content).hexdigest() != MODEL_SHA256:
        raise ValueError("Model integrity failure. Restore the trusted application model.")
    return joblib.load(io.BytesIO(content))


def owns_listener(lines, pid, port=8501):
    for line in lines.splitlines():
        fields = line.split()
        if (len(fields) == 5 and fields[:3] == ["TCP", f"127.0.0.1:{port}", "0.0.0.0:0"]
                and fields[-1] == str(pid)):
            return True
    return False


def soc_ready(process, port=8501):
    if process is None or process.poll() is not None:
        return False
    connection = HTTPConnection("127.0.0.1", port, timeout=0.65)
    try:
        tool = Path(os.environ["SystemRoot"]) / "System32/netstat.exe"
        output = subprocess.check_output([str(tool), "-ano", "-p", "tcp"], timeout=2,
                                          creationflags=subprocess.CREATE_NO_WINDOW)
        if not owns_listener(output.decode("ascii", "ignore"), process.pid, port):
            return False
        connection.request("GET", "/_stcore/health")
        response = connection.getresponse()
        return response.status == 200 and response.read(128).strip() == b"ok" and process.poll() is None
    except (OSError, subprocess.SubprocessError, ValueError, HTTPException):
        return False
    finally:
        connection.close()

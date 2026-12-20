# HID Security

Windows research application for reviewing HID-like keyboard timing. Monitoring starts **off**. Use only on an authorized test machine with harmless input. Process names cannot distinguish password fields or confidential browser tabs.

## Run the candidate

1. Close any earlier HID Security release using **Exit application safely**. Extract the complete candidate ZIP into a private, writable, unsynced folder.
2. Run **Start_HIDSecurity.cmd**. Confirm the console reports stopped and the tray is visible.
3. Check the scope before starting. Only Notepad is allowed by default. Saving a policy stops the session and requires a new explicit Start.
4. Use **Stop + Save** to finalize device mapping. Open the SOC from the console. USB Devices shows polling observations and associated timing windows. Monitoring contains live alert investigations. Historical alerts require optional local analysis exports.
5. Closing the console with X minimizes to the tray while the agent is available. Use **Exit application safely** to finish.

The local Streamlit server uses 127.0.0.1 port 8501 without authentication. The console checks process ownership and health before opening a browser. Do not expose the server through a tunnel. If startup fails, check ProjectData/outputs/phase44/soc_startup.log.

## Build and verify

Use Windows and Python 3.13 in a dedicated build environment. The tested direct dependency versions are in requirements-windows.txt. Run the following in PowerShell from this repository.

```powershell
python3.13 -m pip install -r requirements-windows.txt
python3.13 -m pip check
python3.13 -m unittest discover -v
python3.13 build_candidate.py
```

Use the printed candidate directory in place of the example below. Run verification before launching the GUI.

```powershell
python3.13 verify_candidate.py .\candidate-EXAMPLE\HIDSecurity --archive
```

The verifier checks packaged files, default settings and the saved model, then runs agent help and a disposable loopback SOC session. It checks rendering and ZIP integrity. It does not start monitoring. A different temporary port avoids interfering with a running SOC. Build inputs are pinned at the direct dependency level. Byte-identical executable builds have not been established.

The candidate is for evaluation. See [acceptance and privacy](ACCEPTANCE.md), [architecture](ARCHITECTURE.md) and [changes](CHANGELOG.md).

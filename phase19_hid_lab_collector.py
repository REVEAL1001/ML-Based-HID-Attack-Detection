"""Phase 19: Opt-in foreground physical HID-emulation timing collector.

Only use with authorized, harmless test payloads. Never use scripts that execute
commands or interact with accounts; the collector does not prevent their execution.
Only timing features are persisted, no key identities or text.
"""
import argparse
import threading
import csv
import ctypes
import hashlib
import os
import json
import subprocess
import statistics
import time
import uuid
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

if os.name != "nt":
    raise SystemExit("This lab is Windows-only.")

from ctypes import wintypes

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)

WM_INPUT = 0x00FF
WM_COMMAND = 0x0111
WM_ACTIVATEAPP = 0x001C
WM_DESTROY = 0x0002
WM_CHAR = 0x0102
RI_KEY_BREAK = 0x0001
RI_KEY_E0 = 0x0002
RI_KEY_E1 = 0x0004
RIM_TYPEKEYBOARD = 1
RID_INPUT = 0x10000003
ERROR_UINT = 0xFFFFFFFF
START_TEST_ID = 101
STOP_ID = 102
START_UNUSED_ID = 103
WINDOW_SIZE = 30  # 30 adjacent key pairs need 31 completed keystrokes.
OUTPUT = Path("data/processed/phase19_raw_windows.csv")
MAPPING_OUTPUT = Path("data/processed/phase19_device_mapping.csv")
EVENTS_OUTPUT = Path("data/phase19_device_events.csv")
DATASET_OUTPUT = Path("data/processed/phase19_attack_lab.csv")
TARGET_WINDOWS = 10
POLL_SECONDS = 2.0
PARTICIPANT = "LAB"
SCENARIO = "no_delay"

RIDI_DEVICENAME = 0x20000007

class RAWINPUTDEVICE(ctypes.Structure):
    _fields_ = [("usUsagePage", wintypes.USHORT), ("usUsage", wintypes.USHORT),
                ("dwFlags", wintypes.DWORD), ("hwndTarget", wintypes.HWND)]

class RAWINPUTHEADER(ctypes.Structure):
    _fields_ = [("dwType", wintypes.DWORD), ("dwSize", wintypes.DWORD),
                ("hDevice", wintypes.HANDLE), ("wParam", wintypes.WPARAM)]

class RAWKEYBOARD(ctypes.Structure):
    _fields_ = [("MakeCode", wintypes.USHORT), ("Flags", wintypes.USHORT),
                ("Reserved", wintypes.USHORT), ("VKey", wintypes.USHORT),
                ("Message", wintypes.UINT), ("ExtraInformation", wintypes.ULONG)]

class WNDCLASSW(ctypes.Structure):
    _fields_ = [("style", wintypes.UINT), ("lpfnWndProc", WNDPROC),
                ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int),
                ("hInstance", wintypes.HINSTANCE), ("hIcon", wintypes.HICON),
                ("hCursor", wintypes.HANDLE), ("hbrBackground", wintypes.HBRUSH),
                ("lpszMenuName", wintypes.LPCWSTR), ("lpszClassName", wintypes.LPCWSTR)]

# Explicit WinAPI pointer types (important on 64-bit Windows).
user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.DefWindowProcW.restype = LRESULT
user32.RegisterClassW.argtypes = [ctypes.POINTER(WNDCLASSW)]
user32.RegisterClassW.restype = wintypes.ATOM
user32.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR,
    wintypes.DWORD, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
    wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, ctypes.c_void_p]
user32.CreateWindowExW.restype = wintypes.HWND
user32.RegisterRawInputDevices.argtypes = [ctypes.POINTER(RAWINPUTDEVICE), wintypes.UINT, wintypes.UINT]
user32.RegisterRawInputDevices.restype = wintypes.BOOL
user32.GetRawInputData.argtypes = [wintypes.HANDLE, wintypes.UINT, ctypes.c_void_p,
                                    ctypes.POINTER(wintypes.UINT), wintypes.UINT]
user32.GetRawInputData.restype = wintypes.UINT
user32.GetRawInputDeviceInfoW.argtypes = [wintypes.HANDLE, wintypes.UINT, ctypes.c_void_p, ctypes.POINTER(wintypes.UINT)]
user32.GetRawInputDeviceInfoW.restype = wintypes.UINT
user32.SetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPCWSTR]
user32.SetWindowTextW.restype = wintypes.BOOL
user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
user32.GetMessageW.restype = ctypes.c_int
user32.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
user32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
user32.SetFocus.argtypes = [wintypes.HWND]
user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.PostMessageW.restype = wintypes.BOOL
kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
kernel32.GetModuleHandleW.restype = wintypes.HMODULE

# Use the same unsalted InstanceId digest as Phase 7's event monitor.
# We do not persist the Windows device path, instance ID or key values.
def canonical(value):
    value = (value or "").strip().upper()
    if value.startswith("\\\\?\\"):
        value = value[4:]
    if "#{" in value:
        value = value.split("#{", 1)[0]
    return value.replace("#", "\\")


def raw_device_path(handle):
    count = wintypes.UINT(0)
    rc = user32.GetRawInputDeviceInfoW(wintypes.HANDLE(handle), RIDI_DEVICENAME, None, ctypes.byref(count))
    if rc == ERROR_UINT or count.value == 0:
        return None
    buf = ctypes.create_unicode_buffer(count.value)
    rc = user32.GetRawInputDeviceInfoW(wintypes.HANDLE(handle), RIDI_DEVICENAME, buf, ctypes.byref(count))
    return buf.value if rc != ERROR_UINT else None


def current_pnp():
    ps = r'''$items = @(Get-PnpDevice -PresentOnly -Class Keyboard | ForEach-Object {
        $d = $_
        $parent = $null
        try { $parent = (Get-PnpDeviceProperty -InstanceId $d.InstanceId -KeyName 'DEVPKEY_Device_Parent' -ErrorAction Stop).Data } catch {}
        [PSCustomObject]@{ InstanceId = $d.InstanceId; Parent = $parent; Status = [string]$d.Status }
    })
    ConvertTo-Json -InputObject $items -Compress -Depth 3
    '''
    p = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", ps],
                       capture_output=True, text=True, errors="replace", timeout=35, check=True)
    data = json.loads(p.stdout.strip())
    if isinstance(data, dict):
        data = [data]
    return {canonical(d['InstanceId']): d for d in (data or []) if d.get('InstanceId')}

# Polling runs in a separate thread so PnP queries do not slow typing events.
# The inventory is initialized BEFORE the typing window is shown.
EVENT_COLUMNS = ["timestamp_utc", "event_type", "device_hash", "friendly_name", "status"]
EVENT_LOCK = threading.Lock()
MONITOR_STARTED = None
MONITOR_STOP = threading.Event()


def fingerprint(instance_id):
    # Compatible with Phase 7 / Phase 14 event hashes. Pseudonym, not secret.
    return hashlib.sha256(instance_id.encode("utf-8")).hexdigest()[:16]


def present_keyboard_inventory():
    ps = r"""$devices = @(Get-PnpDevice -PresentOnly -Class Keyboard |
        Select-Object Status, FriendlyName, InstanceId)
        ConvertTo-Json -InputObject $devices -Compress -Depth 3"""
    p = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", ps],
                       capture_output=True, text=True, errors="replace", timeout=25, check=True)
    result = json.loads(p.stdout.strip())
    if isinstance(result, dict):
        result = [result]
    return {str(item["InstanceId"]): item for item in (result or []) if item.get("InstanceId")}


def append_csv(path, columns, row):
    path.parent.mkdir(parents=True, exist_ok=True)
    new = not path.exists() or path.stat().st_size == 0
    with path.open("a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=columns, extrasaction="ignore")
        if new:
            w.writeheader()
        w.writerow(row)


def monitor_devices(initial):
    old = initial
    while not MONITOR_STOP.wait(POLL_SECONDS):
        try:
            current = present_keyboard_inventory()
        except (OSError, ValueError, subprocess.SubprocessError) as e:
            print("[PnP] Query skipped:", e, flush=True)
            continue
        for event, keys, source in (
            ("ADDED", current.keys() - old.keys(), current),
            ("REMOVED", old.keys() - current.keys(), old),
        ):
            for instance in sorted(keys):
                row = {
                    "timestamp_utc": datetime.now(timezone.utc).isoformat(),
                    "event_type": event,
                    "device_hash": fingerprint(instance),
                    "friendly_name": source[instance].get("FriendlyName", ""),
                    "status": source[instance].get("Status", ""),
                }
                with EVENT_LOCK:
                    append_csv(EVENTS_OUTPUT, EVENT_COLUMNS, row)
                print(f"[PnP] {event}: {row['friendly_name']}", flush=True)
        old = current


def matching_recent_arrival(device_hash, start_utc, end_utc):
    if not device_hash or not EVENTS_OUTPUT.exists():
        return "NO_MATCHED_ADDITION", ""
    begin = datetime.fromisoformat(start_utc)
    end = datetime.fromisoformat(end_utc)
    candidates = []
    with EVENT_LOCK:
        with EVENTS_OUTPUT.open("r", newline="", encoding="utf-8") as f:
            for event in csv.DictReader(f):
                if event["device_hash"] != device_hash:
                    continue
                timestamp = datetime.fromisoformat(event["timestamp_utc"])
                # Only consider events the CURRENT monitor observed.
                if MONITOR_STARTED <= timestamp <= end:
                    candidates.append((timestamp, event["event_type"]))
    # A recent removal cancels an earlier addition for the same PnP instance.
    candidates.sort()
    active_addition = None
    for timestamp, kind in candidates:
        if kind == "ADDED":
            active_addition = timestamp
        elif kind == "REMOVED":
            active_addition = None
    if active_addition is None:
        return "NO_MATCHED_ADDITION", ""
    if active_addition > begin:
        return "ADDITION_DURING_WINDOW", round((active_addition - begin).total_seconds(), 6)
    return "ADDITION_BEFORE_WINDOW", round((begin - active_addition).total_seconds(), 6)


DATASET_COLUMNS = ["experiment_id", "participant_id", "run_id", "condition", "label", "label_source",
    "mapping_status", "event_relation", "seconds_from_observed_arrival", "pnp_event_hash", "parent_fingerprint"]

FIELDS = ["timestamp_utc", "window_start_utc", "first_keydown_utc", "window_end_utc", "session_id", "device_id", "window_id", "key_pairs",
    "mean_dwell_ms", "median_dwell_ms", "std_dwell_ms",
    "mean_interval_ms", "median_interval_ms", "std_interval_ms", "iqr_interval_ms",
    "mean_flight_ms", "median_flight_ms", "negative_flight_fraction", "long_interval_fraction"]

class Lab:
    def __init__(self):
        self.running = False
        self.active = True
        self.session_id = None
        self.salt = os.urandom(16)
        self.pressed = defaultdict(dict)
        self.completed = defaultdict(list)
        self.window_count = defaultdict(int)
        self.used_devices = set()
        self.device_paths = {}  # RAM-only: first-seen Raw Input paths
        self.first_seen_utc = {}
        self.condition = None
        self.saved_rows = []
        self.stop_posted = False
        self.run_id = None
        self.status = None
        self.hwnd = None
        self.clock_wall = None
        self.clock_mono_ns = None

    def say(self, message):
        print(message, flush=True)
        if self.status:
            user32.SetWindowTextW(self.status, message)

    def reset_pending(self):
        self.pressed.clear()
        self.completed.clear()

    def start(self, condition):
        if self.running:
            return
        self.condition = condition
        self.saved_rows = []
        self.stop_posted = False
        self.run_id = str(uuid.uuid4())
        self.reset_pending()
        self.salt = os.urandom(16)
        self.session_id = str(uuid.uuid4())
        self.clock_mono_ns = time.perf_counter_ns()
        self.clock_wall = datetime.now(timezone.utc)
        self.window_count.clear()
        self.used_devices.clear()
        self.device_paths.clear()
        self.first_seen_utc.clear()
        self.running = True
        self.say(f"{condition}: Type only with the selected keyboard ({TARGET_WINDOWS} windows target).")
        user32.SetFocus(self.hwnd)

    def stop(self):
        was_running = self.running
        self.running = False
        if was_running:
            mappings = self.save_device_mapping() if self.used_devices else {}
            self.register_attack(mappings)
        self.reset_pending()
        self.say("Stopped. No key identities or characters were saved; partial windows discarded.")
        user32.SetFocus(self.hwnd)

    def save_device_mapping(self):
        records = {}
        # Perform the slower PnP query ONLY after recording stops, so it
        # cannot distort live inter-key timing measurements.
        try:
            pnps = current_pnp()
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            print("PnP mapping query failed:", exc, flush=True)
            pnps = {}
        MAPPING_OUTPUT.parent.mkdir(parents=True, exist_ok=True)
        columns = ["session_id", "device_id", "mapping_status", "pnp_event_hash", "parent_fingerprint", "path_cached", "first_seen_utc"]
        with MAPPING_OUTPUT.open("a", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=columns)
            if f.tell() == 0:
                writer.writeheader()
            for device in sorted(self.used_devices):
                device_token = hashlib.sha256(self.salt + str(device).encode()).hexdigest()[:16]
                path = self.device_paths.get(device)  # Do not query stale device handles on Stop.
                match = pnps.get(canonical(path)) if path else None
                # Exact same hashing as phase7_device_monitor.py
                instance_hash = hashlib.sha256(match['InstanceId'].encode('utf-8')).hexdigest()[:16] if match else ""
                parent = match.get('Parent') if match else None
                parent_fingerprint = hashlib.sha256(str(parent).upper().encode('utf-8')).hexdigest()[:12] if parent else ""
                status = "MATCHED" if match else "UNMATCHED"
                record = {"session_id": self.session_id, "device_id": device_token,
                                 "mapping_status": status, "pnp_event_hash": instance_hash,
                                 "parent_fingerprint": parent_fingerprint,
                                 "path_cached": bool(path), "first_seen_utc": self.first_seen_utc.get(device, "")}
                writer.writerow(record)
                records[device_token] = record
                print(f"Device mapping {device_token[:8]}: {status}; path cached: {bool(path)}", flush=True)
        print("Device mapping saved:", MAPPING_OUTPUT, flush=True)
        return records

    def register_attack(self, mappings):
        # Prevent accidental mislabeling when both keyboard sources were used.
        device_tokens = {r["device_id"] for r in self.saved_rows}
        if not self.saved_rows:
            print("No complete timing windows; nothing to register. Use >=31 complete keystrokes per window.", flush=True)
            return
        if len(device_tokens) != 1:
            print("REGISTRATION SKIPPED: multiple input sources; repeat with only the lab HID device generating input.", flush=True)
            print("Raw windows are preserved. Repeat using ONE test input device per session.", flush=True)
            return
        token = next(iter(device_tokens))
        mapping = mappings.get(token, {})
        joined = 0
        columns = FIELDS + DATASET_COLUMNS
        for row in self.saved_rows:
            relation, delay = matching_recent_arrival(
                mapping.get("pnp_event_hash", ""), row["window_start_utc"], row["window_end_utc"])
            combined = dict(row)
            combined.update({
                "experiment_id": "PHASE19_CONTROLLED_HID", "participant_id": PARTICIPANT,
                "run_id": self.run_id, "condition": self.condition,
                "label": 1, "label_source": "operator_declared_controlled_HID_lab",
                "mapping_status": mapping.get("mapping_status", "UNMATCHED"),
                "event_relation": relation,
                "seconds_from_observed_arrival": delay,
                "pnp_event_hash": mapping.get("pnp_event_hash", ""),
                "parent_fingerprint": mapping.get("parent_fingerprint", ""),
            })
            append_csv(DATASET_OUTPUT, columns, combined)
            if relation != "NO_MATCHED_ADDITION":
                joined += 1
        print(f"REGISTERED: {len(self.saved_rows)} lab attack windows; scenario={self.condition}; ",
              f"PnP mapping={mapping.get('mapping_status', 'UNMATCHED')}; arrival-linked={joined}.", flush=True)
        print("Dataset:", DATASET_OUTPUT, flush=True)
        print("Attack labels are operator-declared, not inferred from timing or USB arrival.", flush=True)

    def on_input(self, lparam):
        size = wintypes.UINT(0)
        cb = ctypes.sizeof(RAWINPUTHEADER)
        rc = user32.GetRawInputData(lparam, RID_INPUT, None, ctypes.byref(size), cb)
        if rc == ERROR_UINT or size.value < cb + ctypes.sizeof(RAWKEYBOARD):
            return
        buf = ctypes.create_string_buffer(size.value)
        rc = user32.GetRawInputData(lparam, RID_INPUT, buf, ctypes.byref(size), cb)
        if rc == ERROR_UINT:
            return
        header = RAWINPUTHEADER.from_buffer_copy(buf.raw)
        if header.dwType != RIM_TYPEKEYBOARD or not self.running or not self.active:
            return
        key = RAWKEYBOARD.from_buffer_copy(buf.raw, cb)
        device = int(header.hDevice or 0)
        if device not in self.used_devices:
            # Resolve the device path at first sight, while the Raw Input handle
            # is known to be active. The first event is excluded because this
            # API call can add latency and skew its keystroke timing.
            self.used_devices.add(device)
            self.device_paths[device] = raw_device_path(device)
            first_ns = time.perf_counter_ns()
            self.first_seen_utc[device] = self.utc_at(first_ns)
            self.say("New input source observed. Timing starts with its next key event.")
            return
        # Keys only live in RAM to match their presses/releases; never written to disk.
        ephemeral_key = (key.MakeCode, key.VKey, key.Flags & (RI_KEY_E0 | RI_KEY_E1))
        now = time.perf_counter_ns()
        presses = self.pressed[device]
        if key.Flags & RI_KEY_BREAK:
            started = presses.pop(ephemeral_key, None)
            if started is not None and now > started:
                self.completed[device].append((started, now))
                # Flush only if all keys are released; avoids reordering overlapping keys.
                if not presses:
                    self.flush_windows(device)
        elif ephemeral_key not in presses:
            # Ignore OS-generated autorepeats.
            presses[ephemeral_key] = now

    def utc_at(self, mono_ns):
        from datetime import timedelta
        return (self.clock_wall + timedelta(microseconds=(int(mono_ns) - self.clock_mono_ns) / 1000)).isoformat()

    def flush_windows(self, device):
        completed = self.completed[device]
        completed.sort(key=lambda t: t[0])
        while len(completed) >= WINDOW_SIZE + 1:
            items = completed[:WINDOW_SIZE + 1]
            down = np.array([x[0] for x in items], dtype=np.float64) / 1e6
            up = np.array([x[1] for x in items], dtype=np.float64) / 1e6
            dwell = up[:-1] - down[:-1]
            intervals = down[1:] - down[:-1]
            flight = down[1:] - up[:-1]
            if (dwell <= 0).any() or (intervals <= 0).any():
                del completed[:WINDOW_SIZE]
                continue
            self.window_count[device] += 1
            device_token = hashlib.sha256(self.salt + str(device).encode()).hexdigest()[:16]
            row = {
                "timestamp_utc": self.utc_at(items[-1][1]),
                "window_start_utc": self.utc_at(items[0][0]),
                "first_keydown_utc": self.utc_at(items[0][0]),
                "window_end_utc": self.utc_at(items[-1][1]),
                "session_id": self.session_id, "device_id": device_token,
                "window_id": self.window_count[device], "key_pairs": WINDOW_SIZE,
                "mean_dwell_ms": float(dwell.mean()),
                "median_dwell_ms": float(np.median(dwell)),
                "std_dwell_ms": float(dwell.std(ddof=1)),
                "mean_interval_ms": float(intervals.mean()),
                "median_interval_ms": float(np.median(intervals)),
                "std_interval_ms": float(intervals.std(ddof=1)),
                "iqr_interval_ms": float(np.percentile(intervals, 75) - np.percentile(intervals, 25)),
                "mean_flight_ms": float(flight.mean()),
                "median_flight_ms": float(np.median(flight)),
                "negative_flight_fraction": float((flight < 0).mean()),
                "long_interval_fraction": float((np.abs(intervals) > 5000).mean()),
            }
            OUTPUT.parent.mkdir(parents=True, exist_ok=True)
            new_file = not OUTPUT.exists() or OUTPUT.stat().st_size == 0
            with OUTPUT.open("a", newline="", encoding="utf-8") as f:
                writer = csv.DictWriter(f, fieldnames=FIELDS)
                if new_file:
                    writer.writeheader()
                writer.writerow(row)
            self.saved_rows.append(row)
            self.say(f"{self.condition}: {len(self.saved_rows)}/{TARGET_WINDOWS} windows collected. Device {device_token[:8]}")
            if len(self.saved_rows) >= TARGET_WINDOWS and not self.stop_posted:
                self.stop_posted = True
                user32.PostMessageW(self.hwnd, WM_COMMAND, STOP_ID, 0)
            del completed[:WINDOW_SIZE]  # Keep one key as the next window's first key.

lab = Lab()

@WNDPROC
def window_proc(hwnd, msg, wparam, lparam):
    try:
        if msg == WM_COMMAND:
            cmd = int(wparam) & 0xFFFF
            if cmd == START_TEST_ID:
                lab.start(SCENARIO)
                return 0
            if cmd == STOP_ID:
                lab.stop()
                return 0
        if msg == WM_ACTIVATEAPP:
            lab.active = bool(wparam)
            if not lab.active and lab.running:
                lab.reset_pending()
                lab.say("Paused: window lost focus. Partial windows discarded.")
            elif lab.active and lab.running:
                lab.say("Recording resumed. Type into this window.")
            return 0
        if msg == WM_INPUT:
            lab.on_input(lparam)
            # For foreground RIM_INPUT, DefWindowProc must run for OS cleanup.
            return user32.DefWindowProcW(hwnd, msg, wparam, lparam)
        if msg == WM_CHAR:
            return 0  # Do not display or store typed characters.
        if msg == WM_DESTROY:
            lab.stop()
            MONITOR_STOP.set()
            user32.PostQuitMessage(0)
            return 0
    except Exception as exc:
        print("Input handling error:", exc, flush=True)
    return user32.DefWindowProcW(hwnd, msg, wparam, lparam)


def main():
    global MONITOR_STARTED
    print("Preparing keyboard inventory...", flush=True)
    initial = present_keyboard_inventory()
    MONITOR_STARTED = datetime.now(timezone.utc)
    threading.Thread(target=monitor_devices, args=(initial,), daemon=True).start()
    print(f"PnP monitor active; {len(initial)} keyboard-class entries initially present.", flush=True)
    hinst = kernel32.GetModuleHandleW(None)
    wc = WNDCLASSW()
    wc.lpfnWndProc = window_proc
    wc.hInstance = hinst
    wc.lpszClassName = "HIDTimingResearchAttackLab19"
    wc.hbrBackground = wintypes.HBRUSH(6)  # COLOR_WINDOW + 1
    if not user32.RegisterClassW(ctypes.byref(wc)):
        raise ctypes.WinError(ctypes.get_last_error())
    hwnd = user32.CreateWindowExW(0, wc.lpszClassName, "HID Phase 19 - Controlled lab HID emulation",
        0x10CF0000, 250, 200, 770, 310, None, None, hinst, None)
    if not hwnd:
        raise ctypes.WinError(ctypes.get_last_error())
    lab.hwnd = hwnd
    user32.CreateWindowExW(0, "STATIC",
        "Authorized lab only. Use a harmless payload (no commands). Keep this window focused.",
        0x50000000, 20, 20, 710, 45, hwnd, None, hinst, None)
    lab.status = user32.CreateWindowExW(0, "STATIC", "Not recording.",
        0x50000000, 20, 80, 710, 40, hwnd, None, hinst, None)
    user32.CreateWindowExW(0, "BUTTON", "Start lab recording", 0x50010000,
        20, 140, 195, 38, hwnd, wintypes.HMENU(START_TEST_ID), hinst, None)
    user32.CreateWindowExW(0, "BUTTON", "Stop + Save", 0x50010000,
        225, 140, 160, 38, hwnd, wintypes.HMENU(STOP_ID), hinst, None)
    rid = RAWINPUTDEVICE(1, 6, 0, hwnd)  # No INPUTSINK: foreground only.
    if not user32.RegisterRawInputDevices(ctypes.byref(rid), 1, ctypes.sizeof(rid)):
        raise ctypes.WinError(ctypes.get_last_error())
    user32.ShowWindow(hwnd, 5)
    user32.UpdateWindow(hwnd)
    print("Foreground typing lab ready. Close the window to exit.", flush=True)
    msg = wintypes.MSG()
    while True:
        n = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
        if n == 0:
            break
        if n == -1:
            raise ctypes.WinError(ctypes.get_last_error())
        user32.TranslateMessage(ctypes.byref(msg))
        user32.DispatchMessageW(ctypes.byref(msg))

def print_summary():
    if not DATASET_OUTPUT.exists():
        print("No attack-lab samples have been registered yet.")
        return
    with DATASET_OUTPUT.open("r", newline="", encoding="utf-8") as file:
        rows = list(csv.DictReader(file))
    identifiers = [(r["session_id"], r["device_id"], r["window_id"]) for r in rows]
    print("\n=== CONTROLLED HID LAB DATASET ===")
    print("Feature windows:", len(rows))
    print("Sessions:", len({r["session_id"] for r in rows}))
    print("Distinct experiment runs:", len({r["run_id"] for r in rows}))
    print("Duplicate window IDs:", len(identifiers) - len(set(identifiers)))
    for condition in ("no_delay", "command_delay", "command_and_string_delay"):
        subset = [r for r in rows if r["condition"] == condition]
        print(f"{condition}: {len(subset)} windows, {len({r['run_id'] for r in subset})} runs")
    print("Output:", DATASET_OUTPUT)
    print("These are operator-declared controlled lab tests; not verified harmful attacks.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Opt-in foreground lab HID-emulation timing collector")
    parser.add_argument("--scenario", choices=["no_delay", "command_delay", "command_and_string_delay"],
                        help="Operator-declared physical test scenario")
    parser.add_argument("--target", type=int, default=3, help="Auto-stop after this many feature windows")
    parser.add_argument("--poll-seconds", type=float, default=2.0)
    parser.add_argument("--summary", action="store_true")
    args = parser.parse_args()
    if args.summary:
        print_summary()
        raise SystemExit(0)
    if not args.scenario:
        parser.error("--scenario is required for lab recording")
    if args.target < 1 or args.poll_seconds < 0.5:
        parser.error("target >= 1 and poll-seconds >= 0.5 required")
    SCENARIO = args.scenario
    TARGET_WINDOWS = args.target
    POLL_SECONDS = args.poll_seconds
    print("LAB SAFETY: Only use a benign text-only HID script on your own authorized test machine.", flush=True)
    print("The monitor cannot stop a Flipper payload from executing commands; inspect it first.", flush=True)
    try:
        main()
    finally:
        MONITOR_STOP.set()

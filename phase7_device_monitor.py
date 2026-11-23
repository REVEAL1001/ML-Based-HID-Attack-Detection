import csv
import hashlib
import json
import subprocess
import time

from datetime import datetime, timezone
from pathlib import Path

LOG_FILE = Path("data/device_events.csv")
POLL_SECONDS = 2

POWERSHELL = """
$devices = @(
    Get-PnpDevice -PresentOnly -Class Keyboard |
    Select-Object Status, FriendlyName, InstanceId
)
ConvertTo-Json -InputObject $devices -Compress -Depth 3
"""


def device_hash(instance_id):
    # Avoid storing full device identifiers in the log.
    return hashlib.sha256(
        instance_id.encode("utf-8")
    ).hexdigest()[:16]


def get_devices():
    result = subprocess.run(
        [
            "powershell.exe",
            "-NoProfile",
            "-NonInteractive",
            "-Command",
            POWERSHELL,
        ],
        capture_output=True,
        text=True,
        errors="replace",
        timeout=20,
        check=True,
    )

    devices = json.loads(result.stdout.strip())

    if isinstance(devices, dict):
        devices = [devices]

    return {
        device["InstanceId"]: {
            "name": device.get("FriendlyName"),
            "status": device.get("Status"),
        }
        for device in devices
        if device.get("InstanceId")
    }


def write_event(event_type, instance_id, device):
    LOG_FILE.parent.mkdir(
        parents=True, exist_ok=True
    )

    new_file = not LOG_FILE.exists()

    with LOG_FILE.open(
        "a", newline="", encoding="utf-8"
    ) as file:

        writer = csv.writer(file)

        if new_file:
            writer.writerow([
                "timestamp_utc",
                "event_type",
                "device_hash",
                "friendly_name",
                "status",
            ])

        writer.writerow([
            datetime.now(timezone.utc).isoformat(),
            event_type,
            device_hash(instance_id),
            device.get("name", ""),
            device.get("status", ""),
        ])


def main():
    print("=== WINDOWS HID DEVICE MONITOR ===")
    print("Reading initial device inventory...")

    previous = get_devices()

    print("Currently present entries:", len(previous))
    print("Monitoring for changes...")
    print("Press Ctrl+C to stop.")

    try:
        while True:
            time.sleep(POLL_SECONDS)

            try:
                current = get_devices()
            except (
                subprocess.SubprocessError,
                json.JSONDecodeError,
                OSError,
            ) as error:
                print("Device query failed:", error)
                print("Skipping this poll.")
                continue

            added = current.keys() - previous.keys()
            removed = previous.keys() - current.keys()

            for instance_id in sorted(added):
                device = current[instance_id]

                print("[ADDED]", device["name"])
                write_event(
                    "ADDED", instance_id, device
                )

            for instance_id in sorted(removed):
                device = previous[instance_id]

                print("[REMOVED]", device["name"])
                write_event(
                    "REMOVED", instance_id, device
                )

            previous = current

    except KeyboardInterrupt:
        print("\nMonitoring stopped.")


if __name__ == "__main__":
    main()

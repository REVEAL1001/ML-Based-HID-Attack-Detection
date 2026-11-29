"""Phase 10: read-only Windows keyboard source/PnP mapping diagnostic.

Run from the CSP folder using Python 3.13 on Windows.
Does not monitor keystrokes, save typed text, or modify device state.
Raw paths and full instance identifiers are not written to disk.
"""
import ctypes
import hashlib
import json
import os
import subprocess
from ctypes import wintypes

if os.name != 'nt':
    raise SystemExit('Run this file on Windows.')

user32 = ctypes.WinDLL('user32', use_last_error=True)
RIDI_DEVICENAME = 0x20000007
RIM_TYPEKEYBOARD = 1
UINT_ERROR = 0xFFFFFFFF

class RAWINPUTDEVICELIST(ctypes.Structure):
    _fields_ = [('hDevice', wintypes.HANDLE), ('dwType', wintypes.DWORD)]

user32.GetRawInputDeviceList.argtypes = [
    ctypes.POINTER(RAWINPUTDEVICELIST),
    ctypes.POINTER(wintypes.UINT), wintypes.UINT
]
user32.GetRawInputDeviceList.restype = wintypes.UINT
user32.GetRawInputDeviceInfoW.argtypes = [
    wintypes.HANDLE, wintypes.UINT, ctypes.c_void_p,
    ctypes.POINTER(wintypes.UINT)
]
user32.GetRawInputDeviceInfoW.restype = wintypes.UINT

PS = r'''$items = @(Get-PnpDevice -PresentOnly -Class Keyboard | ForEach-Object {
    $dev = $_
    $parent = $null
    try {
        $parent = (Get-PnpDeviceProperty -InstanceId $dev.InstanceId -KeyName 'DEVPKEY_Device_Parent' -ErrorAction Stop).Data
    } catch {}
    [PSCustomObject]@{
        InstanceId = $dev.InstanceId
        FriendlyName = $dev.FriendlyName
        Status = [string]$dev.Status
        Parent = $parent
    }
})
ConvertTo-Json -InputObject $items -Compress -Depth 4
'''

def token(value):
    # For display only, not a cryptographic authentication mechanism.
    return hashlib.sha256(value.upper().encode('utf-8')).hexdigest()[:12]

def canonical(value):
    """Normalize common Raw Input HID path into PnP instance-ID shape.

    Typical Raw Input path: \\\\?\\HID#VID_...#INSTANCE#{GUID}
    Typical PnP InstanceId: HID\\VID_...\\INSTANCE
    Not all device classes follow this transform.
    """
    value = (value or '').strip().upper()
    if value.startswith('\\\\?\\'):
        value = value[4:]
    if '#{' in value:
        value = value.split('#{', 1)[0]
    return value.replace('#', '\\')

def raw_keyboards():
    count = wintypes.UINT(0)
    stride = ctypes.sizeof(RAWINPUTDEVICELIST)
    n = user32.GetRawInputDeviceList(None, ctypes.byref(count), stride)
    if n == UINT_ERROR:
        raise ctypes.WinError(ctypes.get_last_error())
    if not count.value:
        return []
    arr = (RAWINPUTDEVICELIST * count.value)()
    n = user32.GetRawInputDeviceList(arr, ctypes.byref(count), stride)
    if n == UINT_ERROR:
        raise ctypes.WinError(ctypes.get_last_error())
    entries = []
    for item in arr[:n]:
        if item.dwType != RIM_TYPEKEYBOARD:
            continue
        size = wintypes.UINT(0)
        rc = user32.GetRawInputDeviceInfoW(item.hDevice, RIDI_DEVICENAME, None, ctypes.byref(size))
        if rc == UINT_ERROR or size.value == 0:
            continue
        buf = ctypes.create_unicode_buffer(size.value)
        rc = user32.GetRawInputDeviceInfoW(item.hDevice, RIDI_DEVICENAME, buf, ctypes.byref(size))
        if rc == UINT_ERROR:
            continue
        entries.append({'handle': int(item.hDevice or 0), 'path': buf.value})
    return entries

def pnp_keyboards():
    result = subprocess.run(
        ['powershell.exe', '-NoProfile', '-NonInteractive', '-Command', PS],
        capture_output=True, text=True, errors='replace', timeout=35, check=True
    )
    result_text = result.stdout.strip()
    if not result_text:
        raise RuntimeError('PowerShell returned no JSON.')
    data = json.loads(result_text)
    if isinstance(data, dict):
        return [data]
    return data or []

def main():
    raws = raw_keyboards()
    pnps = pnp_keyboards()
    by_id = {canonical(p.get('InstanceId')): p for p in pnps if p.get('InstanceId')}
    print('=== PHASE 10: DEVICE PATH MAPPING ===')
    print('Raw Input keyboard entries:', len(raws))
    print('Present PnP Keyboard entries:', len(pnps))
    matched = 0
    for i, raw in enumerate(raws, 1):
        normalized = canonical(raw['path'])
        pnp = by_id.get(normalized)
        if pnp:
            matched += 1
            parent = pnp.get('Parent')
            print(f'[{i}] EXACT-INSTANCE-MATCH')
            print('    raw path fingerprint:', token(raw['path']))
            print('    PnP name:', pnp.get('FriendlyName'))
            print('    PnP status:', pnp.get('Status'))
            print('    parent fingerprint:', token(parent) if parent else 'unavailable')
        else:
            print(f'[{i}] NO EXACT MATCH')
            print('    raw path fingerprint:', token(raw['path']))
            print('    note: could be a virtual interface or different path format')
    print('\nExact instance matches:', matched, '/', len(raws))
    print('No identifiers or keyboard content have been saved.')
    print('An exact instance match is path association, NOT proof of physical identity.')

if __name__ == '__main__':
    main()

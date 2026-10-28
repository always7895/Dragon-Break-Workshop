"""Read-only, fail-closed Windows path and peak-capacity admission.

Reservations are a conservative simultaneous peak, not an OS disk-space lease.
Call immediately before dispatch; the operation must still enforce its byte bounds.
No probe file, ACL change, cloud hydration or filesystem repair is performed.
"""
from __future__ import annotations

import ctypes
import hashlib
import os
from pathlib import Path
import re
import stat

KINDS = ("partial_downloads", "quarantine", "extraction", "tool_install", "mo2_mods",
         "generated_outputs", "snapshots", "rollback")
MAX_BYTES = 1 << 60


class PreflightError(Exception):
    def __init__(self, code, detail):
        self.code, self.detail = code, detail
        super().__init__(code + ": " + detail)


def _fail(code, detail):
    raise PreflightError(code, detail)


def _within(path, root):
    return path == root or root in path.parents


def _protected_roots():
    roots = []
    for key in ("SystemRoot", "WINDIR", "ProgramFiles", "ProgramFiles(x86)", "ProgramW6432", "ProgramData",
                "OneDrive", "OneDriveConsumer", "OneDriveCommercial"):
        if os.environ.get(key):
            roots.append(Path(os.path.abspath(os.environ[key])))
    # Registered cloud providers need not use a familiar folder name.
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Explorer\SyncRootManager") as key:
            for i in range(winreg.QueryInfoKey(key)[0]):
                provider = winreg.EnumKey(key, i)
                try:
                    with winreg.OpenKey(key, provider + r"\UserSyncRoots") as users:
                        for j in range(winreg.QueryInfoKey(users)[1]):
                            _, value, typ = winreg.EnumValue(users, j)
                            if typ not in (winreg.REG_SZ, winreg.REG_EXPAND_SZ) or not value:
                                _fail("PATH_POLICY_UNKNOWN", "cloud registration cannot be resolved")
                            roots.append(Path(os.path.abspath(os.path.expandvars(value))))
                except FileNotFoundError:
                    pass
    except FileNotFoundError:
        pass
    except OSError:
        _fail("PATH_POLICY_UNKNOWN", "cloud registrations cannot be read")
    return roots


def _windows_facts(existing):
    """Open the existing ancestor for required directory rights, without writing."""
    from ctypes import wintypes as w
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetVolumePathNameW.argtypes = (w.LPCWSTR, w.LPWSTR, w.DWORD)
    kernel.GetVolumePathNameW.restype = w.BOOL
    kernel.GetVolumeNameForVolumeMountPointW.argtypes = (w.LPCWSTR, w.LPWSTR, w.DWORD)
    kernel.GetVolumeNameForVolumeMountPointW.restype = w.BOOL
    kernel.GetVolumeInformationW.argtypes = (w.LPCWSTR, w.LPWSTR, w.DWORD, ctypes.POINTER(w.DWORD),
                                            ctypes.POINTER(w.DWORD), ctypes.POINTER(w.DWORD), w.LPWSTR, w.DWORD)
    kernel.GetVolumeInformationW.restype = w.BOOL
    kernel.GetDriveTypeW.argtypes = (w.LPCWSTR,)
    kernel.GetDriveTypeW.restype = w.UINT
    kernel.GetDiskFreeSpaceExW.argtypes = (w.LPCWSTR, ctypes.POINTER(ctypes.c_ulonglong),
                                         ctypes.POINTER(ctypes.c_ulonglong), ctypes.POINTER(ctypes.c_ulonglong))
    kernel.GetDiskFreeSpaceExW.restype = w.BOOL
    kernel.GetDiskFreeSpaceW.argtypes = (w.LPCWSTR, ctypes.POINTER(w.DWORD), ctypes.POINTER(w.DWORD),
                                       ctypes.POINTER(w.DWORD), ctypes.POINTER(w.DWORD))
    kernel.GetDiskFreeSpaceW.restype = w.BOOL
    kernel.CreateFileW.argtypes = (w.LPCWSTR, w.DWORD, w.DWORD, ctypes.c_void_p, w.DWORD, w.DWORD, w.HANDLE)
    kernel.CreateFileW.restype = w.HANDLE
    kernel.CloseHandle.argtypes = (w.HANDLE,)
    kernel.CloseHandle.restype = w.BOOL
    mount, volume, fs = ctypes.create_unicode_buffer(32768), ctypes.create_unicode_buffer(128), ctypes.create_unicode_buffer(64)
    serial, component, flags = w.DWORD(), w.DWORD(), w.DWORD()
    free, total, unused = ctypes.c_ulonglong(), ctypes.c_ulonglong(), ctypes.c_ulonglong()
    sectors, sector_bytes, clusters, all_clusters = w.DWORD(), w.DWORD(), w.DWORD(), w.DWORD()
    if not kernel.GetVolumePathNameW(str(existing), mount, len(mount)):
        _fail("PATH_VOLUME_UNKNOWN", "volume mount cannot be read")
    if not kernel.GetVolumeNameForVolumeMountPointW(mount.value, volume, len(volume)):
        _fail("PATH_VOLUME_UNKNOWN", "volume identity cannot be read")
    if not kernel.GetVolumeInformationW(mount.value, None, 0, ctypes.byref(serial), ctypes.byref(component),
                                        ctypes.byref(flags), fs, len(fs)):
        _fail("PATH_VOLUME_UNKNOWN", "filesystem cannot be read")
    if not kernel.GetDiskFreeSpaceExW(str(existing), ctypes.byref(free), ctypes.byref(total), ctypes.byref(unused)):
        _fail("PATH_VOLUME_UNKNOWN", "caller-available capacity cannot be read")
    if not kernel.GetDiskFreeSpaceW(mount.value, ctypes.byref(sectors), ctypes.byref(sector_bytes),
                                    ctypes.byref(clusters), ctypes.byref(all_clusters)):
        _fail("PATH_VOLUME_UNKNOWN", "allocation unit cannot be read")
    # FILE_LIST_DIRECTORY | FILE_ADD_FILE | FILE_ADD_SUBDIRECTORY. Do not demand
    # FILE_DELETE_CHILD (authority over *foreign* children): normal inherited
    # Modify grants DELETE on owned children, not that broader parent right.
    # OPEN_EXISTING and BACKUP_SEMANTICS never create a file or directory.
    handle = kernel.CreateFileW(str(existing), 0x7, 7, None, 3, 0x02000000 | 0x00200000, None)
    writable = handle not in (None, ctypes.c_void_p(-1).value)
    if writable and not kernel.CloseHandle(handle):
        _fail("PATH_ACL_UNKNOWN", "access-check handle did not close")
    return {"volume": volume.value.lower(), "filesystem": fs.value, "local_fixed": kernel.GetDriveTypeW(mount.value) == 3,
            "free_bytes": free.value, "allocation_unit": sectors.value * sector_bytes.value,
            "writable": writable, "read_only": bool(flags.value & 0x80000)}


def inspect_path(path, *, suffix_units=96):
    """Observe the actual volume and access rights; absent suffixes use their ancestor."""
    if os.name != "nt":
        _fail("PATH_PLATFORM_UNSUPPORTED", "Windows local NTFS is required")
    if type(suffix_units) is not int or not 0 <= suffix_units <= 259:
        _fail("PATH_REQUEST_INVALID", "invalid relative-path allowance")
    raw = os.fspath(path)
    if (not isinstance(raw, str) or not re.match(r"^[A-Za-z]:[\\/]", raw) or raw.startswith(("\\\\", "//"))
            or any(ord(c) < 32 for c in raw) or any(c in raw[2:] for c in ':*?"<>|')):
        _fail("PATH_UNSAFE", "absolute local drive path required")
    parts = re.split(r"[\\/]", raw[3:])
    devices = {"CON", "PRN", "AUX", "NUL", *("COM" + str(i) for i in range(1, 10)), *("LPT" + str(i) for i in range(1, 10))}
    if any(not p or p in (".", "..") or p != p.rstrip(" .") or "~" in p or p.upper().split(".")[0] in devices for p in parts):
        _fail("PATH_UNSAFE", "ambiguous or reserved path component")
    if len(raw.encode("utf-16-le")) // 2 + suffix_units > 259:
        _fail("PATH_TOO_LONG", "target and bounded child paths exceed legacy path limit")
    target = Path(raw)
    if target == Path(target.anchor):
        _fail("PATH_UNSAFE", "volume root is not an owned destination")
    if any(_within(target, root) for root in _protected_roots()) or any(
            p.casefold() in ("onedrive", "dropbox", "iclouddrive", "google drive", "windows", "$recycle.bin", "system volume information")
            or p.casefold().startswith("onedrive - ") for p in target.parts):
        _fail("PATH_MANAGED_REFUSED", "OS-managed or cloud-synchronized destination")
    existing = None
    identities = []
    for node in reversed((target, *target.parents)):
        try:
            info = os.lstat(node)
        except FileNotFoundError:
            break
        except OSError:
            _fail("PATH_UNREADABLE", "an ancestor cannot be inspected")
        attributes = getattr(info, "st_file_attributes", 0)
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_reparse_tag", 0) or attributes & 0x400:
            _fail("PATH_REPARSE_REFUSED", "junction, symbolic link or reparse ancestor")
        if attributes & (0x1000 | 0x40000 | 0x400000):
            _fail("PATH_MANAGED_REFUSED", "offline or recall-on-access ancestor")
        if not stat.S_ISDIR(info.st_mode) or not info.st_ino:
            _fail("PATH_UNSAFE", "ancestor is not an identifiable directory")
        identities.append((str(node), info.st_dev, info.st_ino))
        existing = node
    if existing is None:
        _fail("PATH_UNREADABLE", "no existing ancestor")
    facts = _windows_facts(existing)
    for name, dev, ino in identities:
        current = os.lstat(name)
        if (current.st_dev, current.st_ino) != (dev, ino) or getattr(current, "st_file_attributes", 0) & 0x400:
            _fail("PATH_CHANGED", "ancestor identity changed during preflight")
    return facts


def preflight(reservations, *, probe=None):
    """Sum every simultaneous allocation per actual volume, never pooled drives.

    Each kind is explicit even when its qualified cost is zero. Unknown values do
    not become zero. Probe injection is for deterministic platform fixtures only.
    """
    if not isinstance(reservations, list) or not 1 <= len(reservations) <= 128:
        _fail("PATH_REQUEST_INVALID", "bounded reservations required")
    seen, volumes, paths = set(), {}, {}
    for row in reservations:
        if (not isinstance(row, dict) or set(row) != {"kind", "path", "bytes"} or row["kind"] not in KINDS
                or type(row["bytes"]) is not int or not 0 <= row["bytes"] <= MAX_BYTES
                or not isinstance(row["path"], (str, Path))):
            _fail("PATH_REQUEST_INVALID", "closed reservation with known byte cost required")
        seen.add(row["kind"])
        path = os.fspath(row["path"])
        if path not in paths:
            paths[path] = (probe or inspect_path)(path)
        facts = paths[path]
        if (not isinstance(facts, dict) or set(facts) != {"volume", "filesystem", "local_fixed", "free_bytes",
                                                        "allocation_unit", "writable", "read_only"}
                or not isinstance(facts["volume"], str) or not facts["volume"]
                or type(facts["free_bytes"]) is not int or not 0 <= facts["free_bytes"] <= MAX_BYTES
                or type(facts["allocation_unit"]) is not int or not 1 <= facts["allocation_unit"] <= 1 << 20
                or any(type(facts[k]) is not bool for k in ("local_fixed", "writable", "read_only"))):
            _fail("PATH_VOLUME_UNKNOWN", "complete volume facts required")
        if facts["filesystem"] != "NTFS" or facts["local_fixed"] is not True or facts["read_only"] is not False:
            _fail("PATH_FILESYSTEM_REFUSED", "local writable NTFS is required")
        if facts["writable"] is not True:
            _fail("PATH_ACL_REFUSED", "required directory rights are absent")
        volume = facts["volume"]
        if volume not in volumes:
            volumes[volume] = {"free_bytes": facts["free_bytes"], "peak_bytes": 0, "components": {k: 0 for k in KINDS}}
        item = volumes[volume]
        item["free_bytes"] = min(item["free_bytes"], facts["free_bytes"])
        unit = facts["allocation_unit"]
        size = (row["bytes"] + unit - 1) // unit * unit
        item["components"][row["kind"]] += size
        item["peak_bytes"] += size
        if item["peak_bytes"] > MAX_BYTES:
            _fail("PATH_REQUEST_INVALID", "peak capacity exceeds bounded arithmetic")
    if seen != set(KINDS):
        _fail("PATH_REQUEST_INVALID", "all peak storage components must be explicit")
    for item in volumes.values():
        if item["peak_bytes"] > item["free_bytes"]:
            _fail("PATH_CAPACITY_INSUFFICIENT", "one target volume cannot cover its simultaneous peak")
    return {"schema": "modops.path-preflight.v1", "status": "PASS", "volumes": [
        dict(item, volume_sha256=hashlib.sha256(volume.encode("utf-8")).hexdigest())
        for volume, item in sorted(volumes.items())]}

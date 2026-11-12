"""Fail-closed offline TES4/VMAD checks for the active MO2 winning plugins.

No game, MO2, debugger or Nexus actions. Parse VMAD scripts only: quest
fragments and alias blocks have several independent layouts and are left alone.
"""
from __future__ import annotations

import mmap
import struct
import time
import zlib
from collections import Counter
from pathlib import Path

from modops_conflicts import (COMPRESSED, PluginError, iter_records, iter_subrecords,
                             ordered_mods, plugin_paths, read_tes4)

PLUGIN_EXTS = {".esp", ".esm", ".esl"}
MAX_SCRIPT_COUNT = 10000
MAX_PROPERTIES = 50000
MAX_ARRAY = 100000
MAX_UNPACKED = 128 << 20


class VmadError(PluginError):
    """A script-section boundary, property or status could not be decoded."""


class VMADReader:
    def __init__(self, data):
        self.data, self.at = data, 0

    def read(self, n):
        if n < 0 or self.at + n > len(self.data):
            raise VmadError("truncated VMAD scripts section")
        b = self.data[self.at:self.at + n]
        self.at += n
        return b

    def u8(self):
        return self.read(1)[0]

    def u16(self):
        return struct.unpack("<H", self.read(2))[0]

    def u32(self):
        return struct.unpack("<I", self.read(4))[0]

    def name(self):
        size = self.u16()
        name = self.read(size)
        if not 0 < size < 200 or not all(32 <= x < 127 for x in name):
            raise VmadError("nonprintable or oversized script/property name")
        return name.decode("ascii")


def parse_vmad(data):
    """Validate just the leading scripts block, returning its ending offset.

    A QUST VMAD may append quest fragments and aliases after the scripts block;
    these are deliberately not interpreted (and cannot create false positives).
    """
    reader = VMADReader(data)
    version, fmt, count = reader.u16(), reader.u16(), reader.u16()
    if not 1 <= version <= 6 or fmt not in (1, 2):
        raise VmadError(f"invalid VMAD version={version} object_format={fmt}")
    if count > MAX_SCRIPT_COUNT:
        raise VmadError(f"unreasonable script count {count}")

    def value(kind):
        if kind == 0:
            return
        if kind == 1:
            reader.read(8)   # FormID and alias id
        elif kind == 2:
            reader.read(reader.u16())
        elif kind in (3, 4):
            reader.read(4)
        elif kind == 5:
            reader.read(1)
        else:
            raise VmadError(f"unsupported VMAD value type {kind}")

    for _ in range(count):
        reader.name()
        if version >= 4:
            reader.u8()  # Per-script status: mandatory even with zero properties.
        properties = reader.u16()
        if properties > MAX_PROPERTIES:
            raise VmadError(f"unreasonable property count {properties}")
        for _ in range(properties):
            reader.name()
            kind = reader.u8()
            if kind not in (0, 1, 2, 3, 4, 5, 11, 12, 13, 14, 15):
                raise VmadError(f"invalid VMAD property type {kind}")
            if version >= 4:
                reader.u8()  # Mandatory per-property status.
            if 11 <= kind <= 15:
                count_values = reader.u32()
                if count_values > MAX_ARRAY:
                    raise VmadError(f"VMAD array too large: {count_values}")
                for _ in range(count_values):
                    value(kind - 10)
            else:
                value(kind)
    if reader.at > len(data):
        raise VmadError("VMAD scripts overrun their subrecord")
    return reader.at


def _decompress(body):
    if len(body) < 4:
        raise PluginError("compressed record lacks declared unpacked size")
    declared = struct.unpack_from("<I", body)[0]
    if declared > MAX_UNPACKED:
        raise PluginError(f"unreasonable decompressed record size {declared}")
    z = zlib.decompressobj()
    inflated = z.decompress(body[4:], declared + 1)
    inflated += z.flush()
    if not z.eof or z.unused_data or len(inflated) != declared:
        raise PluginError(f"compressed record length mismatch declared={declared} actual={len(inflated)}")
    return inflated


def scan_plugin(path):
    """Scan the entire TES4 structure and compressed payloads; no profile writes."""
    path = Path(path)
    report = {"plugin": path.name, "path": str(path), "errors": [], "review": [],
              "watch": [], "records": 0, "form43_records": 0,
              "tes4_form_version": None, "hedr_version": None,
              "vmad": 0, "compressed": 0, "masters": [], "vmad_errors": []}
    try:
        size = path.stat().st_size
        with path.open("rb") as f:
            header = read_tes4(f, size)
            report["masters"] = header["masters"]
            f.seek(0)
            header_bytes = f.read(24)
            tes4_form = struct.unpack_from("<H", header_bytes, 20)[0]
            hedr = header["version"]
            report["tes4_form_version"] = tes4_form
            report["hedr_version"] = hedr
            # HEDR 0.94 is the classic Skyrim LE header; >=1.7 is SE.
            # A TES4 record with form <44 but HEDR >=1.7 is an SE port
            # needing an informational WATCH, not an Oldrim REVIEW.
            if hedr is not None and hedr < 1.7:
                report["review"].append("FORM_VERSION_43_OLDRIM")
            elif tes4_form < 44:
                if hedr is not None and hedr >= 1.7:
                    report["watch"].append("TES4_FORM_BELOW_44_WITH_SSE_HEDR")
                else:
                    report["review"].append("FORM_VERSION_43_OLDRIM")
            with mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as mm:
                for pos, kind, flags, formid, end, _ in iter_records(mm, size, header["start"]):
                    report["records"] += 1
                    # Existing Skyrim SE records may retain vanilla form <44,
                    # including NAVM, NPC_ and overrides: informational only.
                    if struct.unpack_from("<H", mm, pos + 20)[0] < 44:
                        report["form43_records"] += 1
                    raw = mm[pos + 24:end]
                    try:
                        if flags & COMPRESSED:
                            report["compressed"] += 1
                            body = _decompress(raw)
                        else:
                            body = raw
                        # NAVM/NAVI are raw binary payload records, not subrecord sequences.
                        # Their compressed size was still checked above.
                        if kind in (b"NAVM", b"NAVI"):
                            continue
                        for tag, payload in iter_subrecords(body):
                            if tag == b"VMAD":
                                report["vmad"] += 1
                                parse_vmad(payload)
                    except (PluginError, struct.error, ValueError, zlib.error) as exc:
                        detail = (f"{kind.decode('ascii','replace')} 0x{formid:08X} "
                                  f"at {pos}: {type(exc).__name__}: {exc}")
                        report["errors"].append(detail)
                        if isinstance(exc, VmadError):
                            report["vmad_errors"].append(detail)
                        if len(report["errors"]) >= 20:
                            break
    except (OSError, ValueError, PluginError, struct.error) as exc:
        report["errors"].append(f"SCAN_UNREADABLE: {type(exc).__name__}: {exc}")
    report["status"] = ("MALFORMED" if report["errors"] else
                        "REVIEW" if report["review"] else
                        "WATCH" if report["watch"] else "PASS")
    return report


def profile_winners(ctx):
    """Winning on-disk plugins in MO2 priority order; only active entries counted."""
    visible = plugin_paths(Path(ctx.mo2), Path(ctx.game) if ctx.game else None,
                           ordered_mods(Path(ctx.profile_dir)))
    file = Path(ctx.profile_dir) / "plugins.txt"
    active = []
    if file.is_file():
        for line in file.read_text(encoding="utf-8-sig").splitlines():
            if line.startswith("*") and line[1:].strip():
                active.append(line[1:].strip())
    return active, visible



def _proven_vmad(result):
    return result.get("status") == "MALFORMED" and bool(
        result.get("vmad_errors") or
        any("VmadError:" in str(message) for message in result.get("errors", ())))


def _deactivatable(result):
    return result.get("status") == "MISSING" or _proven_vmad(result)


def gate(ctx, *, fix=False, scan_one=scan_plugin, output=True, sleeper=time.sleep):
    """Disable only proven VMAD-broken or missing individual plugins.

    Unreadable/structural failures are reviewed, not converted into whole-mod
    quarantine. All dependent-master checks occur before changing plugins.txt.
    """
    import modops
    active, visible = profile_winners(ctx)
    # go runs several safety gates on the same Context; their identical
    # advisory lines should appear once, while every pass still scans/writes.
    reported = getattr(ctx, "_plugincheck_logged", None)
    if reported is None:
        reported = set()
        ctx._plugincheck_logged = reported
    scanned = []
    for name in active:
        winner = visible.get(name.casefold())
        if winner is None:
            row = {"plugin": name, "status": "MISSING", "provider": None,
                   "errors": ["active plugin has no winning file"],
                   "review": [], "masters": [], "vmad_errors": []}
        else:
            row = dict(scan_one(winner["path"]))
            row["plugin"] = name
            row["provider"] = winner["provider"]
            # A transient sharing violation, unreadable header, zlib framing or
            # subrecord-size error never proves a VMAD defect.
            if fix and row.get("status") == "MALFORMED" and not _proven_vmad(row):
                print(f"[plugincheck] {name}: non-VMAD/unreadable; retrying read once in 2 s")
                sleeper(2)
                again = dict(scan_one(winner["path"]))
                again["plugin"] = name
                again["provider"] = winner["provider"]
                row = again
                if row.get("status") == "MALFORMED" and not _proven_vmad(row):
                    row["status"] = "REVIEW"
                    row.setdefault("review", []).append(
                        "SCAN_UNREADABLE_OR_NON_VMAD_STRUCTURE_NOT_DEACTIVATED")
        scanned.append(row)
        # Log identical findings once per go, but surface status OR reason
        # changes on subsequent gates (for example WATCH -> MALFORMED).
        reasons = tuple(str(reason) for field in ("errors", "review", "watch")
                        for reason in (row.get(field) or ()))
        finding = (name.casefold(), row.get("status"), reasons)
        if row.get("status") != "PASS" and finding not in reported:
            print(f"[plugincheck] {name}: {row['status']} "
                  + "; ".join(row.get("errors") or row.get("review") or
                              row.get("watch") or []))
            reported.add(finding)
    to_disable = [row for row in scanned if _deactivatable(row)]
    blocked = []
    for row in to_disable:
        dependents = [other["plugin"] for other in scanned
                      if other["plugin"].casefold() != row["plugin"].casefold()
                      and any(master.casefold() == row["plugin"].casefold()
                              for master in other.get("masters", ()))]
        if dependents:
            blocked.append({"plugin": row["plugin"], "required_by": dependents})
    report = {
        "schema": "modops.plugincheck.v1",
        "active": len(active), "scanned": scanned,
        "malformed": [row["plugin"] for row in to_disable
                      if row.get("status") == "MALFORMED"],
        "blocked": blocked, "disabled": [],
        "disabled_plugins": [],
        "disabled_providers": [],
        "review": [row["plugin"] for row in scanned if row.get("status") == "REVIEW"],
        "watch": [row["plugin"] for row in scanned if row.get("status") == "WATCH"],
        "form43_records": sum(row.get("form43_records", 0) for row in scanned),
        "status": "BLOCKED_DEPENDENCY" if blocked and fix else "PASS"
    }
    if blocked and fix:
        if output:
            modops.write_json(Path(ctx.profile_dir) / "modops-plugincheck.json", report)
        raise modops.ModopsError(
            "unsafe VMAD plugin is a master of active plugins: " +
            "; ".join(f"{row['plugin']} -> {', '.join(row['required_by'])}"
                      for row in blocked))
    if fix and to_disable:
        plugins_file = Path(ctx.profile_dir) / "plugins.txt"
        original = plugins_file.read_text(encoding="utf-8-sig")
        names = {row["plugin"].casefold() for row in to_disable}
        lines = original.splitlines(keepends=True)
        for index, line in enumerate(lines):
            if line.startswith("*") and line[1:].strip().casefold() in names:
                lines[index] = line[1:]
                report["disabled"].append(line[1:].strip())
        # Isolate only the plugin, NEVER _quarantine() its whole provider.
        if report["disabled"]:
            modops.write_text(plugins_file, "".join(lines))
            report["disabled_plugins"] = list(report["disabled"])
            report["disabled_providers"] = [
                {"plugin": row["plugin"], "provider": row.get("provider")}
                for row in to_disable
                if row["plugin"].casefold() in {p.casefold() for p in report["disabled"]}
            ]
            report["status"] = "DEACTIVATED"
    if report["status"] == "PASS":
        if report["review"] or to_disable:
            report["status"] = "REVIEW"
        elif report["watch"]:
            report["status"] = "WATCH"
    if output:
        modops.write_json(Path(ctx.profile_dir) / "modops-plugincheck.json", report)
    return report

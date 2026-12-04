"""Fail-closed offline TES4/VMAD checks for the active MO2 winning plugins."""
from __future__ import annotations
import mmap, struct, time, zlib
from pathlib import Path
from modops_conflicts import COMPRESSED, PLUGIN_EXTS, PluginError, decompress_record, iter_records, iter_subrecords, ordered_mods, plugin_paths, read_plugin_list, read_tes4
MAX_SCRIPT_COUNT, MAX_PROPERTIES, MAX_ARRAY, MAX_UNPACKED = 10000, 50000, 100000, 128 << 20
class VmadError(PluginError): pass
class VMADReader:
    def __init__(self, data): self.data, self.at = data, 0
    def read(self, n):
        if n < 0 or self.at + n > len(self.data): raise VmadError("truncated VMAD scripts section")
        self.at += n
        return self.data[self.at - n:self.at]
    def u8(self): return self.read(1)[0]
    def u16(self): return struct.unpack("<H", self.read(2))[0]
    def u32(self): return struct.unpack("<I", self.read(4))[0]
    def name(self):
        raw = self.read(sz := self.u16())
        if not 0 < sz < 200 or not all(32 <= x < 127 for x in raw): raise VmadError("nonprintable or oversized script/property name")
        return raw.decode("ascii")
def parse_vmad(data):
    reader = VMADReader(data)
    version, fmt, count = reader.u16(), reader.u16(), reader.u16()
    if not 1 <= version <= 6 or fmt not in (1, 2): raise VmadError(f"invalid VMAD version={version} object_format={fmt}")
    if count > MAX_SCRIPT_COUNT: raise VmadError(f"unreasonable script count {count}")
    def val(kind):
        if kind == 1: reader.read(8)
        elif kind == 2: reader.read(reader.u16())
        elif kind in (3, 4): reader.read(4)
        elif kind == 5: reader.read(1)
        elif kind != 0: raise VmadError(f"unsupported VMAD value type {kind}")
    for _ in range(count):
        reader.name()
        if version >= 4: reader.u8()
        if (props := reader.u16()) > MAX_PROPERTIES: raise VmadError(f"unreasonable property count {props}")
        for _ in range(props):
            reader.name()
            if (kind := reader.u8()) not in (0, 1, 2, 3, 4, 5, 11, 12, 13, 14, 15): raise VmadError(f"invalid VMAD property type {kind}")
            if version >= 4: reader.u8()
            if 11 <= kind <= 15:
                if (cnt := reader.u32()) > MAX_ARRAY: raise VmadError(f"VMAD array too large: {cnt}")
                for _ in range(cnt): val(kind - 10)
            else: val(kind)
    if reader.at > len(data): raise VmadError("VMAD scripts overrun their subrecord")
    return reader.at
def _decompress(body): return decompress_record(body, MAX_UNPACKED)
def scan_plugin(path):
    path = Path(path)
    report = {"plugin": path.name, "path": str(path), "errors": [], "review": [], "watch": [], "records": 0, "form43_records": 0, "tes4_form_version": None, "hedr_version": None, "vmad": 0, "compressed": 0, "masters": [], "vmad_errors": []}
    try:
        size = path.stat().st_size
        with path.open("rb") as f:
            header = read_tes4(f, size)
            report["masters"], hedr = header["masters"], header["version"]
            f.seek(0)
            tes4_form = struct.unpack_from("<H", f.read(24), 20)[0]
            report["tes4_form_version"], report["hedr_version"] = tes4_form, hedr
            if hedr is not None and hedr < 1.7: report["review"].append("FORM_VERSION_43_OLDRIM")
            elif tes4_form < 44:
                (report["watch"] if hedr is not None and hedr >= 1.7 else report["review"]).append("TES4_FORM_BELOW_44_WITH_SSE_HEDR" if hedr is not None and hedr >= 1.7 else "FORM_VERSION_43_OLDRIM")
            with mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as mm:
                for pos, kind, flags, formid, end, _ in iter_records(mm, size, header["start"]):
                    report["records"] += 1
                    if struct.unpack_from("<H", mm, pos + 20)[0] < 44: report["form43_records"] += 1
                    raw = mm[pos + 24:end]
                    try:
                        if flags & COMPRESSED:
                            report["compressed"] += 1
                            body = _decompress(raw)
                        else: body = raw
                        if kind in (b"NAVM", b"NAVI"): continue
                        for _tag, payload in iter_subrecords(body, wanted={b"VMAD"}):
                            report["vmad"] += 1
                            parse_vmad(payload)
                    except (PluginError, struct.error, ValueError, zlib.error) as exc:
                        detail = f"{kind.decode('ascii', 'replace')} 0x{formid:08X} at {pos}: {type(exc).__name__}: {exc}"
                        report["errors"].append(detail)
                        if isinstance(exc, VmadError): report["vmad_errors"].append(detail)
                        if len(report["errors"]) >= 20: break
    except (OSError, ValueError, PluginError, struct.error) as exc: report["errors"].append(f"SCAN_UNREADABLE: {type(exc).__name__}: {exc}")
    report["status"] = "MALFORMED" if report["errors"] else "REVIEW" if report["review"] else "WATCH" if report["watch"] else "PASS"
    return report
def profile_winners(ctx): return read_plugin_list(Path(ctx.profile_dir) / "plugins.txt", active_only=True), plugin_paths(Path(ctx.mo2), Path(ctx.game) if ctx.game else None, ordered_mods(Path(ctx.profile_dir)))
def _proven_vmad(result): return result.get("status") == "MALFORMED" and bool(result.get("vmad_errors") or any("VmadError:" in str(m) for m in result.get("errors", ())))
def _deactivatable(result): return result.get("status") == "MISSING" or _proven_vmad(result)
def gate(ctx, *, fix=False, scan_one=scan_plugin, output=True, sleeper=None):
    import modops
    sleeper = time.sleep if sleeper is None else sleeper
    active, visible = profile_winners(ctx)
    if (reported := getattr(ctx, "_plugincheck_logged", None)) is None: reported = ctx._plugincheck_logged = set()
    scanned = []
    for name in active:
        if (winner := visible.get(name.casefold())) is None:
            row = {"plugin": name, "status": "MISSING", "provider": None, "errors": ["active plugin has no winning file"], "review": [], "masters": [], "vmad_errors": []}
        else:
            row = {**scan_one(winner["path"]), "plugin": name, "provider": winner["provider"]}
            if fix and row.get("status") == "MALFORMED" and not _proven_vmad(row):
                print(f"[plugincheck] {name}: non-VMAD/unreadable; retrying read once in 2 s")
                sleeper(2)
                row = {**scan_one(winner["path"]), "plugin": name, "provider": winner["provider"]}
                if row.get("status") == "MALFORMED" and not _proven_vmad(row):
                    row["status"] = "REVIEW"
                    row.setdefault("review", []).append("SCAN_UNREADABLE_OR_NON_VMAD_STRUCTURE_NOT_DEACTIVATED")
        scanned.append(row)
        finding = (name.casefold(), row.get("status"), tuple(str(r) for f in ("errors", "review", "watch") for r in (row.get(f) or ())))
        if row.get("status") != "PASS" and finding not in reported:
            print(f"[plugincheck] {name}: {row['status']} " + "; ".join(row.get("errors") or row.get("review") or row.get("watch") or []))
            reported.add(finding)
    to_disable = [r for r in scanned if _deactivatable(r)]
    blocked = [{"plugin": r["plugin"], "required_by": deps} for r in to_disable if (deps := [o["plugin"] for o in scanned if o["plugin"].casefold() != r["plugin"].casefold() and any(m.casefold() == r["plugin"].casefold() for m in o.get("masters", ()))])]
    report = {"schema": "modops.plugincheck.v1", "active": len(active), "scanned": scanned, "malformed": [r["plugin"] for r in to_disable if r.get("status") == "MALFORMED"], "blocked": blocked, "disabled": [], "disabled_plugins": [], "disabled_providers": [], "review": [r["plugin"] for r in scanned if r.get("status") == "REVIEW"], "watch": [r["plugin"] for r in scanned if r.get("status") == "WATCH"], "form43_records": sum(r.get("form43_records", 0) for r in scanned), "status": "BLOCKED_DEPENDENCY" if blocked and fix else "PASS"}
    if blocked and fix:
        if output: modops.write_json(Path(ctx.profile_dir) / "modops-plugincheck.json", report)
        raise modops.ModopsError("unsafe VMAD plugin is a master of active plugins: " + "; ".join(f"{r['plugin']} -> {', '.join(r['required_by'])}" for r in blocked))
    if fix and to_disable:
        pfile, names = Path(ctx.profile_dir) / "plugins.txt", {r["plugin"].casefold() for r in to_disable}
        lines = pfile.read_text(encoding="utf-8-sig").splitlines(keepends=True)
        for i, line in enumerate(lines):
            if line.startswith("*") and line[1:].strip().casefold() in names:
                lines[i] = line[1:]
                report["disabled"].append(line[1:].strip())
        if report["disabled"]:
            modops.write_text(pfile, "".join(lines))
            report["disabled_plugins"], dis_keys = list(report["disabled"]), {p.casefold() for p in report["disabled"]}
            report["disabled_providers"] = [{"plugin": r["plugin"], "provider": r.get("provider")} for r in to_disable if r["plugin"].casefold() in dis_keys]
            report["status"] = "DEACTIVATED"
    if report["status"] == "PASS": report["status"] = "REVIEW" if report["review"] or to_disable else "WATCH" if report["watch"] else "PASS"
    if output: modops.write_json(Path(ctx.profile_dir) / "modops-plugincheck.json", report)
    return report

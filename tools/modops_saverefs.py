"""Read-only Skyrim Special Edition .ess plugin lists."""
from __future__ import annotations
import os, struct, zlib
from functools import lru_cache
from pathlib import Path
from modops_lz4 import _lz4_decode
from modops_shared import read_json_or, sha256_json, write_json
SAVE_MAGIC = b"TESV_SAVEGAME"
MAX_HEADER, MAX_PIXELS, MAX_COMPRESSED, MAX_UNCOMPRESSED, MAX_NAME, MAX_LIGHT, CACHE_SCHEMA = 1 << 20, 8_388_608, 256 << 20, 512 << 20, 4096, 4096, "modops.save-cache.v1"
class SaveFormatError(ValueError): pass
def _linked(path):
    try: return (p := Path(path)).is_symlink() or getattr(p, "is_junction", lambda: False)()
    except OSError: return True
class Cursor:
    def __init__(self, buffer): self.data, self.pos = buffer, 0
    def take(self, size):
        if size < 0 or self.pos + size > len(self.data): raise SaveFormatError("truncated save field")
        self.pos += size
        return self.data[self.pos - size:self.pos]
    def number(self, fmt): return struct.unpack(fmt, self.take(struct.calcsize(fmt)))[0]
    def wstring(self, *, header=False):
        if (length := self.number("<H")) > MAX_NAME: raise SaveFormatError("oversized save wstring")
        raw = self.take(length)
        if not header and (not raw or b"\0" in raw): raise SaveFormatError("invalid save plugin/name wstring")
        return raw.decode("cp1252", "replace" if header else "strict")
def _inspect_save(path):
    with Path(path).open("rb") as handle:
        if handle.read(len(SAVE_MAGIC)) != SAVE_MAGIC: raise SaveFormatError("invalid TESV_SAVEGAME magic")
        if len(raw_sz := handle.read(4)) != 4: raise SaveFormatError("truncated save header size")
        hsz = struct.unpack("<I", raw_sz)[0]
        if not 36 <= hsz <= MAX_HEADER or len(hdr := handle.read(hsz)) != hsz: raise SaveFormatError("invalid or truncated save header")
        h = Cursor(hdr)
        if (ver := h.number("<I")) != 12: raise SaveFormatError("unsupported SSE save version")
        for fmt in ("<I", None, "<I", None, None, None, "<H", "<f", "<f", "<Q"): h.wstring(header=True) if fmt is None else h.number(fmt)
        w, ht, comp = h.number("<I"), h.number("<I"), h.number("<H")
        if h.pos != hsz or comp not in (1, 2) or not 0 < w * ht <= MAX_PIXELS: raise SaveFormatError("unrecognized save header, compression or dimensions")
        handle.seek(w * ht * 4, 1)
        if len(sz8 := handle.read(8)) != 8: raise SaveFormatError("truncated compressed-body sizes")
        unpacked_len, packed_len = struct.unpack("<II", sz8)
        if not 5 < unpacked_len <= MAX_UNCOMPRESSED or not 1 <= packed_len <= MAX_COMPRESSED: raise SaveFormatError("unreasonable save body lengths")
        if len(packed := handle.read(packed_len)) != packed_len: raise SaveFormatError("truncated compressed save body")
        if comp == 2: body = _lz4_decode(packed, unpacked_len)
        else:
            z = zlib.decompressobj()
            body = z.decompress(packed, unpacked_len + 1) + z.flush()
            if not z.eof or z.unused_data or z.unconsumed_tail: raise SaveFormatError("zlib save body is not complete")
        if len(body) != unpacked_len: raise SaveFormatError("uncompressed save length mismatch")
        c = Cursor(body)
        form_ver, psiz = c.number("<B"), c.number("<I")
        if not 70 <= form_ver <= 100 or psiz > len(body) - c.pos or psiz < 1: raise SaveFormatError("unknown SSE save form version or plugin info size")
        start, cnt_full = c.pos, c.number("<B")
        full, light = [c.wstring() for _ in range(cnt_full)], []
        if form_ver >= 78:
            if (cnt_light := c.number("<H")) > MAX_LIGHT: raise SaveFormatError("too many light plugins")
            light = [c.wstring() for _ in range(cnt_light)]
        if c.pos - start != psiz or len({p.casefold() for p in full + light}) != len(full) + len(light): raise SaveFormatError("pluginInfoSize mismatch or duplicate plugin names")
        return {"verified": True, "full": full, "light": light, "version": ver, "form_version": form_ver, "compression": comp}
@lru_cache(maxsize=4096)
def _cached_inspect(path, mtime_ns, size, ctime_ns):
    try: return _inspect_save(path)
    except (OSError, ValueError, struct.error, zlib.error): return {"verified": False, "full": [], "light": []}
def save_details(path):
    try:
        st = (p := Path(path)).stat()
        return _cached_inspect(str(p.resolve()), st.st_mtime_ns, st.st_size, st.st_ctime_ns)
    except (OSError, ValueError): return {"verified": False, "full": [], "light": []}
def parse_ess_plugins(path): return (d := save_details(path))["full"] + d["light"], d["verified"]
def save_roots(ctx, *, all_profiles=False):
    roots = [Path(ctx.ini) / "Saves", Path(ctx.profile_dir) / "saves"]
    if _linked(Path(ctx.profile_dir)): raise OSError("MO2 profile directory linked; save inventory unverified")
    if all_profiles:
        profiles = Path(ctx.mo2) / "profiles"
        if not profiles.is_dir() or _linked(profiles): raise OSError("MO2 profiles inventory missing or unsafe")
        for p in sorted(profiles.iterdir()):
            if _linked(p): raise OSError("MO2 profile symlink inventory is unverified")
            if p.is_dir(): roots.append(p / "saves")
    return list({str(r.absolute()).casefold(): r for r in roots}.values())
def _cache_digest(full, light): return sha256_json([full, light])
def _load_profile_cache(path): return data["entries"] if isinstance(data := read_json_or(Path(path), {}), dict) and data.get("schema") == CACHE_SCHEMA and isinstance(data.get("entries"), dict) else {}
def _from_profile_cache(entry, stat):
    if not isinstance(entry, dict) or entry.get("verified") is not True or any(type(entry.get(ek)) is not int or entry[ek] != getattr(stat, sk) for ek, sk in (("mtime_ns", "st_mtime_ns"), ("ctime_ns", "st_ctime_ns"), ("size", "st_size"))): return None
    full, light = entry.get("full"), entry.get("light")
    if (not isinstance(full, list) or not isinstance(light, list) or len(full) > 255 or len(light) > MAX_LIGHT or any(not isinstance(n, str) or not n or "\0" in n or not n.casefold().endswith((".esm", ".esp", ".esl")) for n in full + light) or len({n.casefold() for n in full + light}) != len(full) + len(light) or entry.get("names_sha256") != _cache_digest(full, light)): return None
    return {"verified": True, "full": list(full), "light": list(light)}
def _recursive_ini_saves(root):
    files, unknown = [], []
    for cur, dirs, filenames in os.walk(root, topdown=True, followlinks=False, onerror=lambda e: unknown.append(f"SAVE_DIRECTORY_UNVERIFIED: {e.filename or root} ({type(e).__name__})")):
        for name in list(dirs):
            if _linked(child := Path(cur) / name):
                unknown.append(f"SAVE_DIRECTORY_UNVERIFIED: {child}")
                dirs.remove(name)
        files.extend(Path(cur) / n for n in filenames if n.casefold().endswith(".ess"))
    return sorted(files), unknown
def collect_save_plugins(ctx, *, all_profiles=False):
    cache_path = Path(ctx.profile_dir) / "modops-save-cache.json"
    previous, plugins, unknown, reports, parsed_saves = _load_profile_cache(cache_path), set(), [], [], 0
    try: roots = save_roots(ctx, all_profiles=all_profiles)
    except (OSError, ValueError) as exc: return set(), [f"MO2_PROFILE_INVENTORY_UNVERIFIED: {type(exc).__name__}"], []
    active_roots = [r.resolve() for r in roots]
    latest = {k: v for k, v in previous.items() if (f := Path(k)).is_file() and not any(f.is_relative_to(r) for r in active_roots)}
    for idx, root in enumerate(roots):
        if _linked(root):
            unknown.append(f"SAVE_DIRECTORY_UNVERIFIED: {root}")
            continue
        if not root.is_dir(): continue
        try:
            files, unsafe = _recursive_ini_saves(root) if idx == 0 else (sorted(root.glob("*.ess")), [])
            unknown.extend(unsafe)
        except OSError:
            unknown.append(f"SAVE_DIRECTORY_UNVERIFIED: {root}")
            continue
        for file in files:
            if _linked(file):
                unknown.append(f"SAVE_PATH_UNVERIFIED: {file}")
                reports.append({"path": file, "verified": False, "full": 0, "light": 0})
                continue
            try: stat, identity = file.stat(), str(file.resolve())
            except (OSError, ValueError):
                unknown.append(str(file))
                reports.append({"path": file, "verified": False, "full": 0, "light": 0})
                continue
            if (detail := _from_profile_cache(previous.get(identity), stat)) is None:
                detail = save_details(file)
                if (parsed_saves := parsed_saves + 1) % 25 == 0:
                    try: print(f"[saves] scanned {parsed_saves} save headers (cold parse; cache hits omitted)", flush=True)
                    except OSError: pass
                try:
                    if any(getattr(file.stat(), k) != getattr(stat, k) for k in ("st_mtime_ns", "st_ctime_ns", "st_size")): detail = {"verified": False, "full": [], "light": []}
                except OSError: detail = {"verified": False, "full": [], "light": []}
            reports.append({"path": file, "verified": detail["verified"], "full": len(detail["full"]), "light": len(detail["light"])})
            if not detail["verified"]: unknown.append(str(file))
            else:
                latest[identity] = {"verified": True, "mtime_ns": stat.st_mtime_ns, "ctime_ns": stat.st_ctime_ns, "size": stat.st_size, "full": detail["full"], "light": detail["light"], "names_sha256": _cache_digest(detail["full"], detail["light"])}
                plugins.update(n.casefold() for n in detail["full"] + detail["light"])
    if latest != previous:
        try: write_json(cache_path, {"schema": CACHE_SCHEMA, "entries": latest}, indent=2, sort_keys=False)
        except OSError: pass
    return plugins, unknown, reports
def save_blocker(ctx, plugin, *, owner_override=False, inventory=None, all_profiles=False):
    plugins, unknown, _ = collect_save_plugins(ctx, all_profiles=all_profiles) if inventory is None else inventory
    return "SAVE_PLUGIN_LIST_UNVERIFIED" if unknown else ("SAVE_REFERENCES_PLUGIN" if plugin.casefold() in plugins and not owner_override else None)
def newest_save_plugin_sets(ctx): return collect_save_plugins(ctx)[:2]

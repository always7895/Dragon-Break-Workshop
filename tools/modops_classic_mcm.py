"""Q2 ESPFE GLOB overrides for classic Papyrus MCMs (W-M2-3)."""
import hashlib, os, shutil, struct, zlib
from pathlib import Path
CLASSIC_MOD_NAME, INIT_SCRIPT, RECEIPT = "ModOps - Classic MCM Globals", "ModOpsClassicMcmInit", ".modops-classic-mcm.json"
CLASSIC_ESP_NAME, ESL_FLAG = CLASSIC_MOD_NAME + ".esp", 0x00000200  # ESL only: 0x201 (ESM|ESL) would sort it above its .esp masters (X-05)
def _sub(tag, data): return struct.pack("<4sH", tag, len(data)) + data
def _rec(tag, formid, data, flags=0): return struct.pack("<4sIIIIHH", tag, len(data), flags, formid, 0, 44, 0) + data
def _subs(buf):  # shortcut: no XXXX (>64 KiB) subrecords; GLOB rows and TES4 MAST rows never need one
    pos = 0
    while pos + 6 <= len(buf):
        tag, size = struct.unpack_from("<4sH", buf, pos)
        yield tag, buf[pos + 6:pos + 6 + size]
        pos += 6 + size
def read_plugin(data):  # -> (tes4_flags, masters, {formid: (edid, fnam, value)}); a GLOB without FLTV reads 0.0
    tag, size, flags = struct.unpack_from("<4sII", data, 0)
    if tag != b"TES4": raise ValueError("not a TES4 plugin")
    masters = [v.rstrip(b"\0").decode("cp1252") for t, v in _subs(data[24:24 + size]) if t == b"MAST"]
    globs, pos = {}, 24 + size
    while pos + 24 <= len(data):
        tag, size, rflags, fid = struct.unpack_from("<4sIII", data, pos)
        if tag == b"GLOB":
            body = data[pos + 24:pos + 24 + size]
            s = dict(_subs(zlib.decompress(body[4:]) if rflags & 0x40000 else body))  # compressed: u32 size + zlib
            fltv = s.get(b"FLTV", b"")
            globs[fid] = (s.get(b"EDID", b"").rstrip(b"\0").decode("cp1252"), s.get(b"FNAM", b"?").decode("latin-1"),
                          struct.unpack("<f", fltv)[0] if len(fltv) == 4 else 0.0)
        pos += 24 + (0 if tag == b"GRUP" else size)
    return flags, masters, globs
def _plugin(masters, tag, records, flags, next_id=0x800):  # HEDR counts every record plus its one GRUP
    hedr = _sub(b"HEDR", struct.pack("<fII", 1.71, len(records) + bool(records), next_id))
    hedr += b"".join(_sub(b"MAST", m.encode("cp1252") + b"\0") + _sub(b"DATA", bytes(8)) for m in masters)
    body = b"".join(records)
    grup = struct.pack("<4sI4siHHHH", b"GRUP", 24 + len(body), tag, 0, 0, 0, 0, 0) + body
    return _rec(b"TES4", 0, hedr, flags) + (grup if records else b"")
def build_espfe(masters, globs):  # no timestamps, so compile(parse(compile(x))) == compile(x); GLOB rows only
    return _plugin(masters, b"GLOB", [_rec(b"GLOB", fid, _sub(b"EDID", e.encode("cp1252") + b"\0") + _sub(b"FNAM", f.encode())
                                           + _sub(b"FLTV", struct.pack("<f", v))) for fid, e, f, v in globs], ESL_FLAG)
def compile_classic_glob_espfe(ctx, specs, *, read_master=None, dry_run=False):  # FNAM s/l/f comes from the master
    read_master = read_master or (lambda name: (Path(ctx.data_dir) / name).read_bytes())
    want = {g["master"].casefold() for g in specs["globals"]}
    masters = [p for p in ctx.load_order if p.casefold() in want]
    if len(masters) != len(want): raise ValueError("Q2_MASTER_MISSING")
    index, out = {m.casefold(): i for i, m in enumerate(masters)}, []
    cache = {m.casefold(): read_plugin(read_master(m)) for m in masters}
    for g in specs["globals"]:
        key, local, value = g["master"].casefold(), g["formid"] & 0xFFFFFF, float(g["value"])
        own = cache[key][2].get(len(cache[key][1]) << 24 | local)  # the master's own record, so a true override
        if own is None or own[1] not in ("s", "l", "f") or g.get("edid", own[0]) != own[0]: raise ValueError("Q2_FORMID_NOT_OVERRIDE")  # edid pins the form across master updates
        if own[1] != "f" and not value.is_integer(): raise ValueError("Q2_VALUE_TYPE")
        out.append(((index[key] << 24) | local, own[0], own[1], value))
    if len({o[0] for o in out}) != len(out): raise ValueError("Q2_DUPLICATE_GLOBAL")
    data = build_espfe(masters, sorted(out))
    if not dry_run: _commit(Path(ctx.mods_dir) / CLASSIC_MOD_NAME, {CLASSIC_ESP_NAME: data})
    return {"plugin": CLASSIC_ESP_NAME, "bytes": data, "sha256": hashlib.sha256(data).hexdigest(), "masters": masters}
def _commit(mod_dir, files):  # swap the whole owned mod in as one unit so the .esp and .pex never diverge (WN-07)
    stage, old = mod_dir.with_name(mod_dir.name + ".staging"), mod_dir.with_name(mod_dir.name + ".rollback")
    if old.exists() and not mod_dir.exists(): os.replace(old, mod_dir)  # finish a swap that crashed half way
    for p in (stage, old): shutil.rmtree(p, ignore_errors=True)
    try:
        (stage / "Scripts").mkdir(parents=True)
        for rel, data in files.items(): (stage / rel).write_bytes(data)
        if mod_dir.exists(): os.replace(mod_dir, old)
        os.replace(stage, mod_dir)
    except BaseException:
        if old.exists() and not mod_dir.exists(): os.replace(old, mod_dir)
        shutil.rmtree(stage, ignore_errors=True)
        raise
    shutil.rmtree(old, ignore_errors=True)

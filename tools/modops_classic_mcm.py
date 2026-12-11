"""Q2 ESPFE GLOB overrides and Q3 Caprica startup patch for classic Papyrus MCMs (W-M2-3)."""
import functools, hashlib, json, mmap, os, re, shutil, struct, subprocess, tempfile, zlib
from pathlib import Path
CLASSIC_MOD_NAME, INIT_SCRIPT, RECEIPT = "ModOps - Classic MCM Globals", "ModOpsClassicMcmInit", ".modops-classic-mcm.json"
CLASSIC_ESP_NAME, ESL_FLAG = CLASSIC_MOD_NAME + ".esp", 0x00000200  # ESL only: 0x201 (ESM|ESL) would sort it above its .esp masters (X-05)
Q3_HOST_ESL, Q3_HOST_MASTERS, PLAYER_REF, Q3_QUEST_FLAGS = "ModOps_Q3_Host.esl", ("Skyrim.esm",), 0x14, 0x0001 | 0x0100
PEX_MAGIC, LZ4_MAGIC, NO_WINDOW = b"\xfa\x57\xc0\xde", b"\x04\x22\x4d\x18", getattr(subprocess, "CREATE_NO_WINDOW", 0)
TOOLS_DIR = Path(__file__).resolve().parent.parent / "config" / "tools"
_IDENT, _HEX64 = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,63}\Z"), re.compile(r"[0-9a-f]{64}\Z")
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
def _wstr(text): return struct.pack("<H", len(text.encode("cp1252"))) + text.encode("cp1252")
def build_q3_host_esl(script=INIT_SCRIPT):  # Q3 .pex binding lives here, never in the pure Q2 GLOB .esp
    """One QUST (runtime FE<slot>800): Start Game Enabled | Run Once, alias 0 forced to PlayerRef carries the script, so OnPlayerLoadGame reaches it (a Quest script never gets that event)."""
    # shortcut: VMAD v5 layout (no quest script, empty fragment block, alias 0 object = this quest) follows xEdit; re-check by round-trip at fold-in
    alias = struct.pack("<Hhi", 0, 0, 1 << 24 | 0x800) + struct.pack("<hhH", 5, 2, 1) + _wstr(script) + b"\0" + struct.pack("<H", 0)
    vmad = struct.pack("<hhH", 5, 2, 0) + struct.pack("<bH", 2, 0) + _wstr("") + struct.pack("<H", 1) + alias
    quest = (_sub(b"EDID", b"ModOpsQ3Host\0") + _sub(b"VMAD", vmad) + _sub(b"DNAM", struct.pack("<HBBII", Q3_QUEST_FLAGS, 0, 0, 0, 0))
             + _sub(b"ANAM", struct.pack("<I", 1)) + _sub(b"ALST", struct.pack("<I", 0)) + _sub(b"ALID", b"Player\0")
             + _sub(b"FNAM", bytes(4)) + _sub(b"ALFR", struct.pack("<I", PLAYER_REF)) + _sub(b"ALED", b""))
    return _plugin(Q3_HOST_MASTERS, b"QUST", [_rec(b"QUST", 1 << 24 | 0x800, quest)], ESL_FLAG | 1, 0x801)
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
def extract_bsa_pex(bsa_path, rel_pex_path):  # BSA v105 with folder and file name tables
    want = rel_pex_path.replace("/", "\\").casefold()
    with open(bsa_path, "rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as data:
        magic, ver, off, aflags, nfold, nfile, _, name_len = struct.unpack_from("<4sIIIIIII", data, 0)
        if magic != b"BSA\0" or ver != 0x69 or aflags & 3 != 3: raise ValueError("Q3_BSA_UNSUPPORTED")
        pos, rows = off + 24 * nfold, []
        for count in [struct.unpack_from("<QII", data, off + 24 * i)[1] for i in range(nfold)]:
            folder, pos = data[pos + 1:pos + data[pos]].decode("cp1252").casefold(), pos + 1 + data[pos]
            rows += [(folder,) + struct.unpack_from("<QII", data, pos + 16 * i)[1:] for i in range(count)]
            pos += 16 * count
        for (folder, size, foff), name in zip(rows, data[pos:pos + name_len].split(b"\0")[:nfile]):
            if folder + "\\" + name.decode("cp1252").casefold() == want:
                packed, blob = bool(aflags & 4) != bool(size & 0x40000000), data[foff:foff + (size & 0x3FFFFFFF)]
                blob = blob[1 + blob[0]:] if aflags & 0x100 else blob
                if not packed: return blob
                raw, size = blob[4:], struct.unpack_from("<I", blob)[0]
                if raw.startswith(LZ4_MAGIC): import modops_lz4
                out = modops_lz4._lz4_decode(raw, size) if raw.startswith(LZ4_MAGIC) else zlib.decompress(raw)
                if len(out) != size: raise ValueError("Q3_BSA_SIZE_MISMATCH")
                return bytes(out)
    raise FileNotFoundError(rel_pex_path)
def stage_vfs_psc(dest, providers):  # ascending MO2 priority, so the VFS winner is the copy left standing
    dest.mkdir(parents=True, exist_ok=True)
    for mod in map(Path, providers):
        for f in sorted([*(mod / "Scripts" / "Source").glob("*.psc"), *(mod / "Source" / "Scripts").glob("*.psc")]): shutil.copyfile(f, dest / f.name)
def _tool(ctx, name, tools_dir, **kw):  # Rule 02: tool binaries run only with an owner SHA-256 pin, never TOFU
    spec = json.loads((Path(tools_dir) / f"{name}.json").read_text(encoding="utf-8"))
    exe = Path(ctx.tool_root) / spec["exe"]
    if not _HEX64.match(spec.get("sha256", "")) or hashlib.sha256(exe.read_bytes()).hexdigest() != spec["sha256"]: raise ValueError(f"Q3_TOOL_UNPINNED: {name}")
    return [a.format(exe=exe, **kw) for a in spec["argv"]]
def _normalize_pex(b):  # zero compile time and fix source/user/machine names: equal input, equal bytes (WN-07)
    if b[:4] != PEX_MAGIC or b[4] != 3 or b[6:8] != b"\0\1": raise ValueError("Q3_PEX_HASH_MISMATCH")
    pos = 16
    for _ in range(3): pos += 2 + struct.unpack_from(">H", b, pos)[0]
    keep = (INIT_SCRIPT + ".psc").encode(), b"ModOps", b"ModOps"
    return b[:8] + bytes(8) + b"".join(struct.pack(">H", len(s)) + s for s in keep) + b[pos:]
def _init_source(specs, rev):  # guard: applies once per (mod_sha256, spec_rev) per save, retried each load until every form resolves
    lines = [f"Scriptname {INIT_SCRIPT} extends ReferenceAlias", "Int Property iModOpsAppliedRev = 0 Auto",
             "Event OnInit()", "    RegisterForSingleUpdate(5.0)", "EndEvent", "Event OnPlayerLoadGame()", "    RegisterForSingleUpdate(5.0)", "EndEvent",
             "Event OnUpdate()", f"    If iModOpsAppliedRev != {rev}", "        Bool ok = True"]
    for i, t in enumerate(specs["targets"]):
        if not (_IDENT.match(t["script"]) and all(map(_IDENT.match, t["properties"])) and '"' not in t["plugin"]): raise ValueError("Q3_SPEC_UNSAFE_NAME")
        light = t["plugin"].casefold().endswith(".esl") or t.get("esl") is True
        local = t["formid"] & (0xFFF if light else 0xFFFFFF)  # GetFormFromFile takes the plugin-local id
        lines += [f'        {t["script"]} t{i} = (Game.GetFormFromFile({local:#x}, "{t["plugin"]}") as Quest) as {t["script"]}', f"        If t{i}"]
        for prop, v in sorted(t["properties"].items()):
            if not isinstance(v, (bool, int, float)): raise ValueError("Q3_SPEC_UNSAFE_VALUE")
            lines.append(f"            t{i}.{prop} = " + (("True" if v else "False") if isinstance(v, bool) else repr(v)))
        lines += ["        Else", "            ok = False", "        EndIf"]
    return "\n".join(lines + ["        If ok", f"            iModOpsAppliedRev = {rev}", "        EndIf", "    EndIf", "EndEvent", ""])
def _target_pex(ctx, t):  # a loose Scripts/<name>.pex wins over any BSA, highest MO2 priority last
    loose = [f for f in (Path(m) / "Scripts" / (t["script"] + ".pex") for m in ctx.vfs_providers) if f.is_file()]
    return loose[-1].read_bytes() if loose else extract_bsa_pex(t["bsa"], f'scripts/{t["script"]}.pex')
_run = functools.partial(subprocess.run, capture_output=True, text=True, timeout=300, creationflags=NO_WINDOW)
def build_classic_papyrus_patch(ctx, specs, *, runner=None, tools_dir=TOOLS_DIR, read_master=None):  # all-or-nothing
    runner, esp = runner or _run, compile_classic_glob_espfe(ctx, specs, read_master=read_master, dry_run=True)
    rev = int(hashlib.sha256(esp["sha256"].encode() + json.dumps(specs, sort_keys=True).encode()).hexdigest()[:7], 16) or 1
    stage = Path(tempfile.mkdtemp(prefix="modops-q3-"))
    try:
        src, dec, out = stage / "src", stage / "dec", stage / "out"
        stage_vfs_psc(src, ctx.vfs_providers)
        for t in specs["targets"]:
            (pex := stage / (t["script"] + ".pex")).write_bytes(_target_pex(ctx, t))
            ok = runner(_tool(ctx, "champollion", tools_dir, pex=pex, out=dec)).returncode == 0
            text = (dec / (t["script"] + ".psc")).read_text(encoding="utf-8", errors="replace") if ok else ""
            if any(not re.search(rf"\bproperty\s+{p}\b", text, re.I) for p in t["properties"]): raise ValueError("Q3_CHAMPOLLION_DRIFT")
        (src / (INIT_SCRIPT + ".psc")).write_text(_init_source(specs, rev), encoding="utf-8", newline="\n")
        p = runner(_tool(ctx, "caprica", tools_dir, imports=src, out=out, src=src / (INIT_SCRIPT + ".psc")))
        if p.returncode or "warning" in (p.stdout + p.stderr).casefold(): raise ValueError("Q3_CAPRICA_COMPILE_FAILED")
        pex = _normalize_pex((out / (INIT_SCRIPT + ".pex")).read_bytes())
    finally: shutil.rmtree(stage, ignore_errors=True)
    host = build_q3_host_esl()
    receipt = {"schema": "modops.classic-mcm.v1", "rev": rev, "esp_sha256": esp["sha256"], "pex_sha256": hashlib.sha256(pex).hexdigest(),
               "host_esl_sha256": hashlib.sha256(host).hexdigest(), "psc_providers_low_to_high": [Path(m).name for m in ctx.vfs_providers]}
    files = {CLASSIC_ESP_NAME: esp["bytes"], Q3_HOST_ESL: host, f"Scripts/{INIT_SCRIPT}.pex": pex,
             RECEIPT: json.dumps(receipt, sort_keys=True).encode()}
    _commit(Path(ctx.mods_dir) / CLASSIC_MOD_NAME, files)
    return receipt

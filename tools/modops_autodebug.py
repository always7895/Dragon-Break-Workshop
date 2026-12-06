"""Offline Windows crash triage from minidumps, event logs, SKSE/Papyrus evidence; crash bisect (M3) and isolated L3 receipt."""
from __future__ import annotations
import bisect, collections
import datetime as dt
import fnmatch, hashlib, json, math, os, re, struct, subprocess, time
from pathlib import Path
import modops_contracts_leaf as contracts
from modops_shared import active_plugins_list, atomic_replace_bytes, owner_gone, owner_record
from modops_tool_engine import NO_WINDOW
SYSTEM_DLLS = {"skyrimse.exe", "enginefixes.dll", "gameoverlayrenderer64.dll", "gameoverlayrenderer.dll", "steamclient64.dll", "steamclient.dll", "ucrtbase.dll", "kernel32.dll", "kernelbase.dll", "ntdll.dll", "user32.dll", "win32u.dll", "msvcp140.dll", "vcruntime140.dll"}
MAX_DUMP_BYTES = 1 << 33
PROTECTED_PREFIXES = ("SKSE64", "Address Library for SKSE Plugins", "SSE Engine Fixes")
class DumpError(ValueError): pass
def read_minidump(path, *, max_hits=40):
    blob = Path(path).read_bytes()
    if not 32 <= len(blob) <= MAX_DUMP_BYTES or blob[:4] != b"MDMP": raise DumpError("invalid minidump header")
    _, _, count, directory = struct.unpack_from("<4I", blob)
    if count > 1000 or directory + 12 * count > len(blob): raise DumpError("invalid minidump directory")
    streams = {}
    for i in range(count):
        tag, length, offset = struct.unpack_from("<III", blob, directory + 12 * i)
        if offset + length > len(blob): raise DumpError("minidump stream out of bounds")
        streams[tag] = (offset, length)
    if 4 not in streams or 6 not in streams: raise DumpError("minidump lacks module or exception stream")
    def load_string(offset):
        if offset + 4 > len(blob): raise DumpError("invalid module name offset")
        cnt = struct.unpack_from("<I", blob, offset)[0]
        if cnt > 1 << 16 or offset + 4 + cnt > len(blob) or cnt % 2: raise DumpError("invalid UTF-16 module name")
        return blob[offset + 4:offset + 4 + cnt].decode("utf-16le", "replace")
    mod_pos, mod_len = streams[4]
    if mod_len < 4: raise DumpError("truncated module list")
    n = struct.unpack_from("<I", blob, mod_pos)[0]
    if n > 10000 or 4 + n * 108 > mod_len: raise DumpError("invalid module count")
    modules = sorted((b, sz, load_string(sp).replace("/", "\\").split("\\")[-1], ts) for b, sz, _, ts, sp in (struct.unpack_from("<QIIII", blob, mod_pos + 4 + i * 108) for i in range(n)))
    bases = [m[0] for m in modules]
    def where(addr):
        i = bisect.bisect_right(bases, addr) - 1
        return f"{modules[i][2]}+0x{addr - modules[i][0]:X}" if i >= 0 and addr < modules[i][0] + modules[i][1] else None
    ex_pos, ex_size = streams[6]
    if ex_size < 168: raise DumpError("truncated exception stream")
    tid, _, code, _, _, address, count_params = struct.unpack_from("<IIIIQQI", blob, ex_pos)
    if count_params > 15: raise DumpError("too many exception parameters")
    params = list(struct.unpack_from("<15Q", blob, ex_pos + 40))[:count_params]
    ctx_size, ctx_pos = struct.unpack_from("<II", blob, ex_pos + 160)
    if ctx_pos + ctx_size > len(blob) or ctx_size < 0x100: raise DumpError("faulting thread context missing")
    rsp, rip = struct.unpack_from("<Q", blob, ctx_pos + 0x98)[0], struct.unpack_from("<Q", blob, ctx_pos + 0xF8)[0]
    memory = []
    if 9 in streams:
        pos, length = streams[9]
        if length < 16: raise DumpError("truncated Memory64List")
        ranges, ptr = struct.unpack_from("<QQ", blob, pos)
        if ranges > 100000 or 16 + 16 * ranges > length: raise DumpError("bad memory64 range count")
        for i in range(ranges):
            start, amt = struct.unpack_from("<QQ", blob, pos + 16 + 16 * i)
            if ptr + amt > len(blob): raise DumpError("memory64 bytes out of file")
            memory.append((start, amt, ptr))
            ptr += amt
    elif 5 in streams:
        pos, length = streams[5]
        if length < 4: raise DumpError("truncated memory list")
        ranges = struct.unpack_from("<I", blob, pos)[0]
        if ranges > 100000 or 4 + 16 * ranges > length: raise DumpError("invalid memory count")
        for i in range(ranges):
            start, amt, ptr = struct.unpack_from("<QII", blob, pos + 4 + i * 16)
            if ptr + amt > len(blob): raise DumpError("memory range outside dump")
            memory.append((start, amt, ptr))
    memory.sort()
    starts, hits, counts, seen = [m[0] for m in memory], [], collections.Counter(), set()
    for step in range(6000):
        slot = rsp + step * 8
        idx = bisect.bisect_right(starts, slot) - 1
        if idx < 0 or slot + 8 > memory[idx][0] + memory[idx][1]: break
        val = struct.unpack_from("<Q", blob, memory[idx][2] + slot - memory[idx][0])[0]
        if (mapped := where(val)) is None: continue
        counts[mapped.split("+", 1)[0]] += 1
        if mapped not in seen and len(hits) < max_hits:
            hits.append(mapped)
            seen.add(mapped)
    return {"schema": "modops.minidump.v1", "exception_code": f"0x{code:08X}", "fail_fast_parameter": params[0] if code == 0xC0000409 and params else None, "faulting_module": where(address), "rip": where(rip), "thread_id": tid, "stack_hits": hits, "module_counts": dict(counts)}
def newest_dump(after, *, root=None):
    root = Path(root) if root is not None else Path(os.environ.get("LOCALAPPDATA", "")) / "CrashDumps"
    try: files = [p for p in root.glob("SkyrimSE.exe.*.dmp") if p.is_file() and p.stat().st_mtime >= after]
    except OSError: return None
    return max(files, key=lambda p: p.stat().st_mtime) if files else None
def event_evidence(after, *, runner=subprocess.run):
    if os.name != "nt": return None
    stamp = dt.datetime.fromtimestamp(after).strftime("%Y-%m-%dT%H:%M:%S")
    ps = (f"$t=[datetime]::Parse('{stamp}'); Get-WinEvent -FilterHashtable @{{LogName='Application';StartTime=$t;" "ProviderName=@('Application Error','Windows Error Reporting')} -ErrorAction SilentlyContinue | " "Where-Object {$_.Message -match 'SkyrimSE[.]exe'} | Select-Object -First 1 TimeCreated,Id,ProviderName,Message | ConvertTo-Json -Compress -Depth 3")
    try:
        out = runner(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", ps], capture_output=True, text=True, timeout=20, creationflags=NO_WINDOW)
        if out.returncode == 0 and out.stdout.strip(): return json.loads(out.stdout)
    except (OSError, TypeError, ValueError, subprocess.SubprocessError): pass
    return None
def _safe_lines(path, n):
    try: return [repr(line) for line in Path(path).read_bytes().splitlines()[-n:]]
    except OSError: return []
def _skse_logs(ctx, since):
    try: files = [p for p in (Path(ctx.ini) / "SKSE").glob("*.log") if p.is_file() and p.stat().st_mtime >= since]
    except OSError: return []
    return [{"file": p.name, "last_line": (t[-1] if (t := _safe_lines(p, 1)) else None)} for p in sorted(files, key=lambda x: x.stat().st_mtime, reverse=True)[:5]]
def _providers(ctx):
    from modops_conflicts import ordered_mods
    lookup = {}
    for mod in ordered_mods(Path(ctx.profile_dir)):
        folder = Path(ctx.mo2) / "mods" / mod / "SKSE" / "Plugins"
        if folder.is_dir():
            for path in folder.glob("*.dll"): lookup[path.name.casefold()] = mod
    return lookup
def select_evidence_culprit(ctx, triage, *, gate_report=None, crash_mapping=None):
    reasons, providers = [], _providers(ctx)
    triage["ignored_modules"] = [m for m in triage.get("stack_hits", []) if (d := m.split("+", 1)[0].casefold()) in SYSTEM_DLLS or d.startswith(("api-ms-", "ext-ms-"))]
    fault = (triage.get("faulting_module") or "").split("+", 1)[0].casefold()
    if fault in providers and fault not in SYSTEM_DLLS: reasons.append(("SKSE_DLL_FAULT", providers[fault]))
    gate = gate_report or {}
    deact, active = {str(n).casefold() for n in gate.get("disabled", [])}, {n.casefold() for n in _active_plugin_names(ctx)}
    for row in gate.get("scanned", []):
        plug = str(row.get("plugin", "")).casefold()
        if row.get("status") == "MALFORMED" and row.get("provider") and plug in active and plug not in deact: reasons.append(("MALFORMED_PLUGIN", row["provider"]))
    mapping = (crash_mapping or {}).get("mapping") or crash_mapping or {}
    if mapping.get("probable_mod") and mapping.get("stack_source") == "P": reasons.append(("CRASHLOGGER_PROBABLE", mapping["probable_mod"]))
    names = {n for _, n in reasons}
    triage["probable_mod"] = next(iter(names)) if len(names) == 1 else "unknown"
    triage["probable_reasons"] = [{"type": t, "mod": m} for t, m in reasons]
    return triage["probable_mod"]
def collect(ctx, launched_at, *, dump_root=None, runner=subprocess.run, gate_report=None, crash_mapping=None, event_reader=None, dump_finder=None, dump_reader=None, papyrus_reader=None, skse_reader=None):
    out = {"schema": "modops.triage.v1", "after": launched_at, "dump": None, "event": None, "papyrus_tail": [], "skse_logs": [], "probable_mod": "unknown", "stack_hits": [], "ignored_modules": []}
    if (dump := (dump_finder or newest_dump)(launched_at, root=dump_root)):
        try:
            out.update((dump_reader or read_minidump)(dump))
            out["dump"] = str(dump)
        except (DumpError, OSError, struct.error) as exc: out["dump_error"] = f"{type(exc).__name__}: {exc}"
    out["event"] = (event_reader or event_evidence)(launched_at, runner=runner)
    out["papyrus_tail"] = (papyrus_reader or _safe_lines)(Path(ctx.ini) / "Logs" / "Script" / "Papyrus.0.log", 5)
    out["skse_logs"] = (skse_reader or _skse_logs)(ctx, launched_at)
    select_evidence_culprit(ctx, out, gate_report=gate_report, crash_mapping=crash_mapping)
    print(f"[triage] dump: {out.get('exception_code', 'unavailable')} fault {out.get('faulting_module') or 'unknown'}")
    print(f"[triage] stack modules: {len(out['stack_hits'])}; Application event: {'found' if out['event'] else 'unavailable'}")
    print(f"[triage] probable mod: {out['probable_mod']}; SKSE logs: {len(out['skse_logs'])}; Papyrus lines: {len(out['papyrus_tail'])}")
    return out
def protected_framework(name):
    low = name.casefold()
    return any(low.startswith(p.casefold()) for p in PROTECTED_PREFIXES) or low == "skyui" or (low.startswith("skyui ") and not low.startswith("skyui -"))
def _active_plugin_names(ctx): return active_plugins_list(ctx.profile_dir)
def _active_plugin_masters(ctx, culprit, match):
    from modops_conflicts import read_tes4
    from modops_plugincheck import profile_winners
    own, folder = {str(n).casefold() for n in match.get("plugins", [])}, Path(ctx.mo2) / "mods" / culprit
    if folder.is_dir(): own.update(f.name.casefold() for f in folder.glob("*") if f.suffix.casefold() in (".esp", ".esm", ".esl"))
    if not own: return False, "NO_PLUGIN_MASTERS"
    active, visible = profile_winners(ctx)
    for plugin in active:
        if plugin.casefold() in own: continue
        item = visible.get(plugin.casefold())
        if item is None: return True, "DEPENDENCY_UNVERIFIED"
        try:
            path = Path(item["path"])
            with path.open("rb") as s: hdr = read_tes4(s, path.stat().st_size)
        except (OSError, ValueError): return True, "DEPENDENCY_UNVERIFIED"
        if any(m.casefold() in own for m in hdr.get("masters", ())): return True, "MASTER_OF_ACTIVE_PLUGIN"
    return False, "NO_ACTIVE_PLUGIN_DEPENDENT"
def catalogue_for_quarantine(ctx):
    import modops
    try: return modops.read_catalogue(ctx)
    except FileNotFoundError: return None
def can_quarantine(ctx, culprit, entries):
    if not culprit or culprit == "unknown": return False, "NO_EVIDENCE"
    if (Path(ctx.mo2) / "mods" / culprit / ".modops-autogen.json").is_file(): return True, "AUTOGEN_OUTPUT"
    if protected_framework(culprit): return False, "PROTECTED_FRAMEWORK"
    if entries is None: return False, "CATALOGUE_REQUIRES_UNVERIFIED"
    entries = list(entries)
    match = next((r for r in entries if r.get("name", "").casefold() == culprit.casefold()), None)
    if match is None: return False, "NOT_A_CATALOGUE_MOD"
    if match.get("framework") is True: return False, "PROTECTED_FRAMEWORK"
    if any(culprit.casefold() in {str(x).casefold() for x in e.get("requires", [])} for e in entries if e is not match and e.get("enabled", True)):
        return False, "REQUIRED_BY_ENABLED_MOD"
    depends, detail = _active_plugin_masters(ctx, culprit, match)
    return (False, detail) if depends else (True, "EVIDENCE_SINGLE_MOD")
def played_save_evidence(ctx):
    profile, marker = Path(ctx.profile_dir), Path(ctx.profile_dir) / ".modops-minimal-profile.json"
    try: installed = marker.stat().st_mtime
    except OSError: installed = None
    try:
        newer = sorted((p for p in (profile / "saves").rglob("*") if p.is_file() and p.suffix.casefold() == ".ess" and (installed is None or p.stat().st_mtime > installed)), key=lambda p: p.stat().st_mtime, reverse=True)
    except OSError: newer = []
    return {"played_save": bool(newer), "latest_save": str(newer[0]) if newer else None, "install_marker": str(marker) if installed is not None else None, "install_epoch": installed}
def restore_command(snapshot): return f'python -B "{Path(__file__).with_name("modops.py")}" restore --snapshot "{snapshot}"' if snapshot else None
def play_crash_advice(ctx, culprit, *, snapshot=None, triage=None):
    import modops
    report = {"schema": "modops.play-crash-repair.v1", "status": "REPORT_ONLY", "probable_mod": culprit if culprit and culprit != "unknown" else "unknown", "auto_disabled": [], "save_protection": played_save_evidence(ctx), "snapshot": str(snapshot) if snapshot else None, "restore_command": restore_command(snapshot), "triage": triage, "advice": "Review crash evidence and restore the snapshot before manually changing plugins; do not remove a master from a played save."}
    modops.write_json(Path(ctx.profile_dir) / "modops-play-crash-repair.json", report)
    print(f"[play] crash probable mod: {report['probable_mod']}; NO plugin auto-disabled; restore: {report['restore_command'] or 'no snapshot available'}")
    return report
def quarantine(ctx, culprit, entries):
    import modops
    import modops_stability as st
    if (getattr(ctx, "_go_report", None) or {}).get("mode", getattr(ctx, "_launch_mode", "VERIFY")) != "VERIFY":
        return play_crash_advice(ctx, culprit, snapshot=getattr(ctx, "_go_rollback_snapshot", None))
    okay, reason = can_quarantine(ctx, culprit, entries)
    if not okay: return {"status": "REFUSED", "reason": reason, "mod": culprit}
    enabled = st._enabled_mod_names(ctx.profile_dir)
    if culprit not in enabled: return {"status": "ALREADY_DISABLED", "mod": culprit}
    snap = getattr(ctx, "_autodebug_snapshot", None) or modops.snapshot(ctx)
    st._quarantine(ctx, [culprit])
    st._set_mods(ctx, [x for x in enabled if x != culprit])
    st._sync_active_plugins_after_isolation(ctx)
    before = _active_plugin_names(ctx)
    modops.repair_active_masters(ctx)
    after = {p.casefold() for p in _active_plugin_names(ctx)}
    dropped = [p for p in before if p.casefold() not in after]
    if dropped: print("[triage] active plugins removed by master safety net: " + ", ".join(dropped))
    cmd = restore_command(snap)
    print(f"[triage] auto-disabled {culprit}; snapshot: {snap}; restore: {cmd}")
    return {"status": "QUARANTINED", "mod": culprit, "reason": reason, "dropped_plugins": dropped, "snapshot": str(snap), "restore_command": cmd}
def retry_world_after_crash(ctx, world, entries, rerun):
    import modops
    import modops_worldqa
    while world.get("status") == "CRASH" and getattr(ctx, "_autodebug_retries", 0) < 3:
        culprit = (world.get("triage") or {}).get("probable_mod", "unknown")
        action = quarantine(ctx, culprit, entries)
        if action["status"] != "QUARANTINED":
            print(f"[triage] retry refused: {culprit} ({action['status']}: {action.get('reason')})")
            break
        ctx._autodebug_retries = getattr(ctx, "_autodebug_retries", 0) + 1
        print(f"[triage] retry {ctx._autodebug_retries}/3: quarantine {culprit}")
        world = rerun()
    if world.get("status") == "CRASH": raise modops.ModopsError(modops_worldqa.crash_message(world))
    return world
# Crash bisect (M3): disabling a node also disables every node that transitively needs it (reverse TES4 MAST
# edges joined with SKSE requirements), so each probe is master-closed; a culprit needs a crash-free single-seed proof.
SCHEMA, L3_SCHEMA, L3_SOURCE = "dbw.crash-bisect.v1", "dbw.l3-receipt.v2", "modops.l3.v1"
L3_CELLS, L3_MIN_GRID = 8, 6  # = modops_l3.CYCLES, MIN_GRID_CHANGES
L3_KEYS = ("status", "reason", "cell_asserts", "grid_changes", "reloads", "crash")
L3_STATUSES = ("PASS", "FAIL", "UNVERIFIED", "CRASH")
# C-3: never the done receipt, which itself binds modops-l3.json (circular)
BINDINGS = ("world_receipt_sha256", "vfs_merkle_root", "load_order_sha256", "ini_bundle_sha256", "catalogue_sha256")
L2_BOUND = BINDINGS[1:4]  # the world receipt must have been taken on exactly this VFS/order/INIs
# MO2 overwrite/ files the running game writes; hashing them would let L3 invalidate itself
TELEMETRY_GLOBS = ("overwrite/*.log", "overwrite/*.dmp", "overwrite/*crash*.txt", "overwrite/shadercache/*", "overwrite/netscriptframework/*",
                   "overwrite/skse/plugins/*.log", "overwrite/skse/plugins/*_questcache.json", "overwrite/modops/telemetry/*")
MAX_ANCHORED, LOCK_NAME = 3, "receipts.lock"
HEX64 = re.compile(r"[0-9a-f]{64}\Z")
SECTION_RE = re.compile(r"^([A-Z][A-Z ]+):\s*$")
REGISTER_LABEL = re.compile(r"R[A-Z]{2}|R\d{1,2}[DWB]?|[ER]?FLAGS|XMM\d{1,2}|[CDEFGS]S")
FRAME_0_7 = r"^\s*\[\s*[0-7]\]\s+0x[0-9A-Fa-f]+\s+(?P<mod>[^\s+]+\.dll)\+"
# C-1 bridge: probe stack frames [0]..[7] whether or not the contract leaf widened its frame-0 pattern yet
ANCHORS = tuple((k, h, FRAME_0_7 if k == "faulting_dll" else p) for k, h, p in contracts.CRASH_PARSE_ANCHORS)
class BisectError(ValueError): pass
def section_header(line):
    """CrashLogger section name at column 0, or None; register labels such as RAX: never open a section."""
    m = SECTION_RE.match(line)
    return m.group(1) if m and not REGISTER_LABEL.fullmatch(m.group(1)) else None
def _graph(masters_of, skse_requires=None):
    out = {p.casefold(): {m.casefold() for m in ms} for p, ms in masters_of.items()}
    for node, needs in (skse_requires or {}).items(): out.setdefault(node.casefold(), set()).update(n.casefold() for n in needs)
    return {p: sorted(ms) for p, ms in out.items()}
def dependents_closure(seeds, masters):
    """seeds plus every node that transitively lists one of them as a master/requirement."""
    users, out, todo = {}, set(), list(seeds)
    for plugin, needs in masters.items():
        for master in needs: users.setdefault(master, set()).add(plugin)
    while todo:
        cur = todo.pop()
        if cur not in out:
            out.add(cur)
            todo.extend(users.get(cur, ()))
    return out
def missing_masters(disable, masters):
    """Enabled nodes that would launch without one of their masters: must be []."""
    off = set(disable)
    return sorted(f"{p}->{m}" for p, ms in masters.items() if p not in off for m in ms if m in off)
def anchored_suspects(log_text, owner_of):
    """Up to 3 bisect nodes in ANCHORS rank order (mod DLL in frames 0..7, FormID owner, asset); OS/engine frames skipped."""
    lines, out = str(log_text).splitlines(), []
    for kind, header, pattern in ANCHORS:
        start = next((i for i, line in enumerate(lines) if line.strip() == header), None)
        rows = lines[start + 1:] if start is not None else []
        for line in rows[:next((i for i, r in enumerate(rows) if section_header(r)), len(rows))]:
            hit = re.search(pattern, line)
            if not hit or (kind == "faulting_dll" and hit.group("mod").casefold() in SYSTEM_DLLS): continue
            node = owner_of(kind, hit.group("mod"))
            if node and node.casefold() not in out: out.append(node.casefold())
    return out[:MAX_ANCHORED]
def init_bisect(suspects, masters_of, *, snapshot, snapshot_sha256, protected=(), skse_requires=None, anchored=(), max_rounds=None):
    if not snapshot or not HEX64.match(str(snapshot_sha256)): raise BisectError("SNAPSHOT_REQUIRED")  # hashed rollback point first
    masters, guard = _graph(masters_of, skse_requires), {p.casefold() for p in protected}
    cands = sorted({s.casefold() for s in suspects} - guard)
    if not cands or any(c not in masters for c in cands): raise BisectError("SUSPECTS_EMPTY_OR_INACTIVE")
    if any(dependents_closure([c], masters) & guard for c in cands): raise BisectError("PROTECTED_DEPENDENT")
    first = [a.casefold() for a in anchored if a.casefold() in cands][:MAX_ANCHORED]
    # +1 per candidate-confirm probe; failed probes re-add dependents, so the universe is the closure
    rounds = max_rounds if max_rounds is not None else 2 * math.ceil(math.log2(len(dependents_closure(cands, masters)))) + 1 + len(first)
    return _settle({"schema": SCHEMA, "status": "RUNNING", "candidates": cands, "masters": masters, "protected": sorted(guard), "round": 0,
                    "max_rounds": rounds, "snapshot": str(snapshot), "snapshot_sha256": snapshot_sha256, "anchored": first, "probe": None,
                    "history": [], "culprit": None, "quarantine": []})
def _settle(state):
    cands = state["candidates"]
    # C-2: one candidate left proves nothing until disabling it (plus dependents) alone cleared the crash
    if len(cands) == 1 and any(not row["crashed"] and row.get("seeds") == cands for row in state["history"]):
        return dict(state, status="CONVERGED", culprit=cands[0], quarantine=sorted(dependents_closure(cands, state["masters"])))
    if not cands: return dict(state, status="INCONCLUSIVE")
    return dict(state, status="HALTED_MAX_ROUNDS") if state["round"] >= state["max_rounds"] else state
def _plan(state):
    """(seeds, disable): an anchored suspect alone first, then leaf-first halves."""
    cands, masters = state["candidates"], state["masters"]
    for seed in (a for a in state["anchored"] if a in cands):
        disable = dependents_closure([seed], masters)
        if set(cands) - disable or len(cands) == 1: return [seed], disable
    ranked = sorted(cands, key=lambda c: (len(dependents_closure([c], masters)), c))
    for k in range(len(cands) // 2, 0, -1) or [1]:  # [1] = confirm probe
        disable = dependents_closure(ranked[:k], masters)
        if set(cands) - disable or len(cands) == 1: return ranked[:k], disable
    return None, None
def next_probe_set(state):
    """(state, nodes to disable for the next launch); [] once the search has ended."""
    if state["status"] != "RUNNING": return state, []
    if state["probe"] is not None: return state, state["probe"]["disable"]  # resumed after a crash mid-probe
    seeds, disable = _plan(state)
    if seeds is None: return dict(state, status="INCONCLUSIVE"), []
    if missing_masters(disable, state["masters"]): raise BisectError("PROBE_MISSING_MASTER")  # never launch an unclosed load order
    probe = {"round": state["round"] + 1, "seeds": seeds, "disable": sorted(disable)}
    return dict(state, probe=probe, anchored=[a for a in state["anchored"] if a not in seeds]), probe["disable"]
def record_probe_outcome(state, crashed):
    if state["status"] != "RUNNING" or state["probe"] is None or type(crashed) is not bool: raise BisectError("NO_PENDING_PROBE")
    probe, guard = state["probe"], set(state["protected"])
    keep = set(state["candidates"]) - set(probe["disable"]) if crashed else set(probe["disable"]) - guard
    row = {"round": probe["round"], "seeds": probe["seeds"], "disable": probe["disable"], "crashed": crashed}
    return _settle(dict(state, candidates=sorted(keep), round=state["round"] + 1, probe=None, history=state["history"] + [row]))
def rollback(state, restore, digest_of):
    """Restore the pre-bisect snapshot through the injected modops.restore, hash first."""
    if not state.get("snapshot"): raise BisectError("SNAPSHOT_REQUIRED")
    if digest_of(state["snapshot"]) != state.get("snapshot_sha256"): raise BisectError("SNAPSHOT_HASH_MISMATCH")  # never restore a tampered one
    restore(state["snapshot"])
    return dict(state, status="ROLLED_BACK", probe=None)
def save_json(path, obj): atomic_replace_bytes(Path(path), json.dumps(obj, sort_keys=True, indent=1).encode("utf-8"), make_parents=True, durable=True)
def load_bisect(path):
    state = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(state, dict) or state.get("schema") != SCHEMA: raise BisectError("BAD_STATE_SCHEMA")
    return state
def _digest(body): return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
def vfs_merkle_root(files):
    """{vfs path: sha256} -> root over sorted leaves, skipping overwrite/ runtime telemetry."""
    keys = ((str(p).replace("\\", "/").strip("/").casefold(), d) for p, d in files.items())
    leaves = [hashlib.sha256(f"{k}\0{d}".encode("utf-8")).hexdigest() for k, d in keys if not any(fnmatch.fnmatchcase(k, g) for g in TELEMETRY_GLOBS)]
    return hashlib.sha256("".join(sorted(leaves)).encode("ascii")).hexdigest()
def l2_precondition(world, current):
    """Abort before L3 starts unless the L2 world receipt passed on the current VFS state."""
    bad = [k for k in L2_BOUND if not HEX64.match(str(current.get(k))) or not isinstance(world, dict) or world.get(k) != current[k]]
    if not isinstance(world, dict) or world.get("status") != "PASS" or bad:
        raise BisectError("PRECONDITION_L2_NOT_FRESH" + (f": {','.join(bad)}" if bad else ""))
def build_l3_receipt(l3, *, commit, profile, run_id, bindings):
    if not isinstance(l3, dict) or l3.get("schema") != L3_SOURCE: raise ValueError("not a modops_l3.run_l3 result")
    if any(not HEX64.match(str(bindings.get(k))) for k in BINDINGS): raise ValueError("L3_BINDINGS_INCOMPLETE")
    body = {"schema": L3_SCHEMA, "commit": commit, "profile": profile, "run_id": run_id, "hops": sorted(l3.get("hops") or {}),
            **{k: l3.get(k) for k in L3_KEYS}, **{k: bindings[k] for k in BINDINGS}}
    return dict(body, sha256=_digest(body))
def validate_l3_receipt(rec, current=None):
    """Problems; with `current` digests, any drift in a binding makes the receipt stale."""
    body = {k: v for k, v in rec.items() if k != "sha256"}
    extra = set(body) - {"schema", "commit", "profile", "run_id", "hops", *L3_KEYS, *BINDINGS}
    problems = [f"FOREIGN_KEYS:{','.join(sorted(extra))}"] if extra else []
    problems += [] if rec.get("schema") == L3_SCHEMA else ["BAD_SCHEMA"]
    problems += [] if rec.get("sha256") == _digest(body) else ["DIGEST_MISMATCH"]
    problems += [] if rec.get("status") in L3_STATUSES else ["BAD_STATUS"]
    problems += [f"UNBOUND:{k}" for k in BINDINGS if not HEX64.match(str(rec.get(k)))]
    problems += [f"STALE:{k}" for k in BINDINGS if current and rec.get(k) != current.get(k)]
    if (rec.get("crash") is True) != (rec.get("status") == "CRASH"): problems.append("CRASH_STATUS_MISMATCH")
    ints = all(type(rec.get(k)) is int for k in ("cell_asserts", "grid_changes", "reloads"))
    if rec.get("status") == "PASS" and not (ints and rec["cell_asserts"] == rec["reloads"] == L3_CELLS == len(rec.get("hops") or ())
                                            and rec["grid_changes"] >= L3_MIN_GRID):
        problems.append("PASS_WITHOUT_EVIDENCE")
    return problems
def _take_lock(lock):
    """Open fd on a new lock file holding this process's owner record, or None while a live writer holds it."""
    try: fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        try: held = json.loads(Path(lock).read_text(encoding="utf-8"))
        except (OSError, ValueError): return None  # unreadable record: never guess the owner is gone
        if owner_gone(held):  # C-4: a killed writer's pid is gone or reused; Windows refuses to unlink a lock a live writer holds open
            try: Path(lock).unlink()
            except OSError: return None
            return _take_lock(lock)
        return None
    os.write(fd, json.dumps(owner_record()).encode("utf-8"))
    return fd
def write_l3_receipt(path, rec, *, timeout_s=5.0, sleep=time.sleep):
    """Atomic os.replace() of modops-l3.json while holding the receipts lock beside it."""
    if validate_l3_receipt(rec): raise ValueError("L3_RECEIPT_INVALID")
    lock = Path(path).with_name(LOCK_NAME)
    lock.parent.mkdir(parents=True, exist_ok=True)
    for _ in range(max(1, int(timeout_s / 0.05))):
        if (fd := _take_lock(lock)) is not None: break
        sleep(0.05)
    else: raise BisectError("RECEIPT_LOCK_BUSY")
    try: save_json(path, rec)
    finally:
        os.close(fd)
        lock.unlink(missing_ok=True)

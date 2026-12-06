"""Shared Pillar-3 settings tables: config/settings-surface manifests read by the INI, MCM and Community Shaders writers."""
from __future__ import annotations
import json, math, re
from pathlib import Path
from modops_tool_engine import manifest, rows
def surface(name): return manifest(name, "settings-surface")
def surface_rows(name, key): return rows(surface(name)[key])
HOTKEY_SCHEMA_V2 = "modops.hotkey-defaults.v2"
EXT = 0x80  # a scan code sent with the 0xE0 prefix becomes DIK (scan | 0x80)
UNBOUND = (0, -1, 255)
KEYBOARD, MOUSE, GAMEPAD = range(1, 0xDE), range(256, 266), range(266, 282)
_RANGES = {"dik": KEYBOARD, "mouse": MOUSE, "gamepad": GAMEPAD}
_FIELDS = (("assignments", "dik", KEYBOARD), ("assignments_mouse", "code", MOUSE), ("assignments_gamepad", "code", GAMEPAD))
def _vk_table():
    t = {0x30: 0x0B, **{0x31 + i: 0x02 + i for i in range(9)}}
    for row, first in (("QWERTYUIOP", 0x10), ("ASDFGHJKL", 0x1E), ("ZXCVBNM", 0x2C)):
        t.update({ord(c): first + i for i, c in enumerate(row)})  # VK_A..VK_Z equal their ASCII codes
    t.update({0x70 + i: 0x3B + i for i in range(10)})
    t.update({0x7A: 0x57, 0x7B: 0x58})
    t.update(zip(range(0x60, 0x6A), (0x52, 0x4F, 0x50, 0x51, 0x4B, 0x4C, 0x4D, 0x47, 0x48, 0x49)))
    t.update({0x6A: 0x37, 0x6B: 0x4E, 0x6D: 0x4A, 0x6E: 0x53, 0x6F: 0x35 | EXT})
    t.update({0x08: 0x0E, 0x09: 0x0F, 0x0D: 0x1C, 0x1B: 0x01, 0x20: 0x39, 0x14: 0x3A, 0x91: 0x46})
    t.update({0xA0: 0x2A, 0xA1: 0x36, 0xA2: 0x1D, 0xA3: 0x1D | EXT, 0xA4: 0x38, 0xA5: 0x38 | EXT})
    t.update({0x5B: 0x5B | EXT, 0x5C: 0x5C | EXT, 0x5D: 0x5D | EXT})
    nav = {0x2D: 0x52, 0x2E: 0x53, 0x24: 0x47, 0x23: 0x4F, 0x21: 0x49, 0x22: 0x51, 0x25: 0x4B, 0x26: 0x48, 0x27: 0x4D, 0x28: 0x50}
    t.update({vk: scan | EXT for vk, scan in nav.items()})
    t.update({0xBA: 0x27, 0xBB: 0x0D, 0xBC: 0x33, 0xBD: 0x0C, 0xBE: 0x34, 0xBF: 0x35, 0xC0: 0x29})
    t.update({0xDB: 0x1A, 0xDC: 0x2B, 0xDD: 0x1B, 0xDE: 0x28})
    # WN-06: Pause sends E1 1D 45 (DIK 0xC5), NumLock is unprefixed 0x45, PrintScreen sends E0 37 (DIK 0xB7)
    t.update({0x13: 0x45 | EXT, 0x90: 0x45, 0x2C: 0x37 | EXT})
    return t
# Generic VK_SHIFT/VK_CONTROL/VK_MENU (0x10-0x12) are left out on purpose: each would alias a left/right key.
VK_TO_DIK = _vk_table()
def _int(raw):
    if isinstance(raw, str):
        s = raw.strip().lower()
        raw = int(s, 16) if s.lstrip("-").startswith("0x") else int(s, 10)
    if isinstance(raw, bool) or not isinstance(raw, int):
        raise ValueError(f"HOTKEY_BAD_CODE {raw!r}")
    return raw
def normalize_code(encoding, raw):
    """Map one binding into K = DIK 0x01..0xDD | mouse 256..265 | pad 266..281; 0 means unbound."""
    raw = _int(raw)
    if raw in UNBOUND:
        return 0
    code = VK_TO_DIK.get(raw) if encoding == "vk" else raw if raw in _RANGES.get(encoding, ()) else None
    if code is None:
        raise ValueError(f"HOTKEY_BAD_CODE {encoding}:{raw:#x}")
    return code
def encoding_of(code):
    """Canonical encoding of a normalized code, so normalize_code(encoding_of(c), c) == c."""
    return next(name for name, r in _RANGES.items() if code in r)
def binding_codes(encoding, raw):
    """All codes a binding holds; a combo such as "0x2A+0x18" registers every scan code (conservative rule)."""
    if isinstance(raw, str) and "+" in raw:
        raw = raw.split("+")
    parts = raw if isinstance(raw, (list, tuple)) else [raw]
    return sorted({c for c in (normalize_code(encoding, p) for p in parts) if c})
def find_hotkey_collisions(rows, *, shared_ok=None):
    """rows: (surface, key_id, encoding, raw). Returns sorted ((surface, key), (surface, key), code) triples."""
    owners, shared = {}, shared_ok or set()
    for surface, key, encoding, raw in rows:
        for code in binding_codes(encoding, raw):
            owners.setdefault(code, set()).add((surface, key))
    out = [(a, b, code) for code, who in owners.items() for a in who for b in who
           if a < b and frozenset((a, b)) not in shared]
    return sorted(out, key=lambda t: (t[2], t[0], t[1]))
def validate_registry_v2(reg, presets=None):
    """Problems in a hotkey-defaults.v2 registry; [] means valid. C-4: assignments stay keyboard DIK only."""
    errs = [] if reg.get("schema") == HOTKEY_SCHEMA_V2 else ["schema"]
    mod_keys = [r["dik"] for r in reg.get("mod_keys", [])]
    errs += [f"mod_keys: {d} listed twice" for d in sorted({d for d in mod_keys if mod_keys.count(d) > 1})]
    taken, seen = {int(k) for k in reg.get("vanilla_controls", {})} | set(mod_keys), {}
    for field, value_key, allowed in _FIELDS:
        rows = reg.get(field, [])
        if not isinstance(rows, list):
            errs.append(f"{field}: not a list")
            continue
        for row in rows:
            name = row.get("feature", "?")
            if presets is not None and field == "assignments":
                val = presets.get(row.get("preset"), {}).get(row.get("section"), {}).get(row.get("key"))
            else:
                val = row.get(value_key)
            if isinstance(val, bool) or not isinstance(val, int) or val not in allowed:
                errs.append(f"{field}: {name}: {val!r} outside {allowed.start}..{allowed.stop - 1}")
            elif val in seen:
                errs.append(f"{field}: {name}: {val} already used by {seen[val]}")
            elif val in taken:
                errs.append(f"{field}: {name}: {val} collides with a vanilla control or mod key")
            else:
                seen[val] = name
    return errs
def load_hotkey_registry(path):
    reg = json.loads(Path(path).read_text(encoding="utf-8"))
    errs = validate_registry_v2(reg)
    if errs:
        raise ValueError("HOTKEY_CONFLICT_UNRESOLVED: " + "; ".join(errs))
    return reg
SURFACES = ("ini", "mo2", "skse_config", "modern_mcm", "classic_mcm_q2_q3",
            "classic_mcm_recorder", "hotkey_bijection")
NO_DISK = {"classic_mcm_recorder"}  # values exist only in the running game
NO_READBACK = {"mo2"}  # MO2 profile state has no in-game mirror
# U-1: McmRecorder_Player.psc 1.0.7 plays a keymap step only when it carries "shortcut"
STEP_KIND = {"checkbox": "toggle", "slider": "slider", "menu": "choose", "keymap": "shortcut"}
UNSAFE_NAME = re.compile(r'[<>:"/\\|?*\x00-\x1f]|^\.+$')
RECORDER_ROOT, INFO_KEYS = "McmRecorder", ("author", "autorun", "name", "version")  # Data/ = mod root
INFO_FLAGS, PLAY_EVENT = {"verbose": False, "promptOnFailures": False}, "McmRecorder_PlayRecording"  # silent unattended play
LOG_FATAL = ("vm is frozen",)  # anywhere in Papyrus.0.log
LOG_BAD = ("warning", "error", "not found", "failed")  # on lines naming the recorder or the mod
LOG_BENIGN = ("no longer contains that property", "assigning none to a non-object property", "unable to bind script")  # stock Papyrus noise
def _norm(path):
    return str(path).replace("\\", "/").strip("/").casefold()
def _surface(name):
    if name not in SURFACES:
        raise ValueError(f"unknown config surface: {name}")
    return name
def _file(meta):
    """(hash, partial): a dict marks a partial layered patch the SKSE plugin merges."""
    return (meta.get("hash"), meta.get("partial") is True) if isinstance(meta, dict) else (meta, False)
def plan_shadow_cleanup(surfaces, mod_files, overwrite_files):
    """surfaces {surface: {path: {owner, hash}}}; mod_files [(mod, {path: hash or
    {hash, partial}})] in ascending MO2 priority; overwrite_files {path: hash}. Returns
    sorted actions plus a rollback journal row for every file a removal touches."""
    order = [m for m, _ in mod_files]
    files = {m: {_norm(p): _file(h) for p, h in f.items()} for m, f in mod_files}
    over = {_norm(p): h for p, h in overwrite_files.items()}
    actions = []
    for surface in sorted(surfaces):
        for path, want in sorted(surfaces[_surface(surface)].items()):
            key, owner, digest = _norm(path), want["owner"], want["hash"]
            row = {"surface": surface, "path": key, "owner": owner}
            if owner not in files or files[owner].get(key, (None,))[0] != digest:
                actions.append(dict(row, action="restore_winner", source=owner))
            above = order[order.index(owner) + 1:] if owner in files else order
            for mod in above:
                got, partial = files[mod].get(key, (digest, False))
                if got != digest:
                    actions.append(dict(row, source=mod, hash=got, action="keep_partial_layer"
                                        if partial else "hide_in_mod"))
            if key in over:
                same = over[key] == digest
                actions.append(dict(row, action="merge_into_owner" if same else
                                    "quarantine_overwrite", source="overwrite", hash=over[key]))
    actions.sort(key=lambda a: (a["surface"], a["path"], a["action"], a["source"]))
    journal = [{"op": a["action"], "mod": a["source"], "path": a["path"], "hash": a["hash"]}
               for a in actions if a["action"] in REMOVES]
    return {"status": "ACTIONS" if actions else "CLEAN", "actions": actions, "journal": journal}
REMOVES = ("hide_in_mod", "quarantine_overwrite", "merge_into_owner")
def _safe_name(value, what):
    text = str(value).strip()
    if not text or UNSAFE_NAME.search(text) or ".." in text:
        raise ValueError(f"unsafe {what}: {value!r}")
    return text
def _action(mod_name, step):
    kind, value = step.get("type"), step.get("value")
    if kind not in STEP_KIND:
        raise ValueError(f"unknown MCM step type: {kind!r}")
    if not str(step.get("option", "")).strip() or not str(step.get("page", "")).strip():
        raise ValueError("MCM step needs page and option text")
    if kind == "checkbox" and not isinstance(value, bool):
        raise ValueError("checkbox value must be a bool")
    if kind == "slider" and (isinstance(value, bool) or not isinstance(value, (int, float))
                             or not math.isfinite(value)):
        raise ValueError("slider value must be a finite number")
    if kind == "menu" and not (isinstance(value, str) and value.strip()):
        raise ValueError("menu value must be a non-empty string")
    if kind == "keymap" and (isinstance(value, bool) or not isinstance(value, int)
                             or not any(value in r for r in _RANGES.values())):
        raise ValueError("keymap value must be DIK 1..221, mouse 256..265 or gamepad 266..281")
    out = {"mod": mod_name, "page": step["page"], "option": step["option"]}
    if step.get("index"):
        out["index"] = int(step["index"])
    out[STEP_KIND[kind]] = ("on" if value else "off") if kind == "checkbox" else \
        float(value) if kind == "slider" else value
    return out
def synthesize_mcm_recorder(mod_name, steps):
    """{Data-relative path: bytes}: <recording>.json metadata plus <recording>/<mod>.json."""
    mod = _safe_name(mod_name, "mod name")
    if not steps:
        raise ValueError("MCM recording needs at least one step")
    rec = recording_name(mod)
    info = {"name": rec, "author": "Dragon Break Workshop", "version": "1", "autorun": "true", **INFO_FLAGS}
    actions = [_action(mod, step) for step in steps]
    out = {f"{RECORDER_ROOT}/{rec}.json": _dump(info),
           f"{RECORDER_ROOT}/{rec}/{mod}.json": _dump(actions)}
    problems = validate_recorder_layout(out)
    if problems:
        raise ValueError(f"MCM recording layout: {problems}")
    return out
def recording_name(mod_name): return f"ModOps - {_safe_name(mod_name, 'mod name')}"
def recorder_dispatch(mod_name):
    """SKSE ModEvent that plays the recording on demand when autorun has already fired on this save."""
    return {"mod_event": PLAY_EVENT, "recording": recording_name(mod_name)}
def validate_recorder_layout(files):
    """Every recording needs its metadata JSON and a non-empty step folder (1.0.7 layout)."""
    meta, steps = {}, {}
    for path, data in files.items():
        parts = _norm(path).split("/")
        if parts[0] != RECORDER_ROOT.casefold() or not parts[-1].endswith(".json"):
            return [f"MCM_RECORDER_FOREIGN_PATH:{path}"]
        if len(parts) == 2:
            meta[parts[1][:-5]] = data
        elif len(parts) == 3:
            steps.setdefault(parts[1], []).append(data)
        else:
            return [f"MCM_RECORDER_DEPTH:{path}"]
    problems = [f"MCM_RECORDER_FLAT_LAYOUT:{r}" for r in sorted(set(meta) - set(steps))]
    problems += [f"MCM_RECORDER_NO_METADATA:{r}" for r in sorted(set(steps) - set(meta))]
    for rec, data in sorted(meta.items()):
        try:
            info = json.loads(data)
        except ValueError:
            info = None
        if not isinstance(info, dict) or not set(INFO_KEYS) <= set(info) <= {*INFO_KEYS, *INFO_FLAGS}:
            problems.append(f"MCM_RECORDER_BAD_METADATA:{rec}")
    return problems or ([] if meta else ["MCM_RECORDER_EMPTY"])
def autorun_gates(mod_name, steps, evidence, *, benign=LOG_BENIGN):
    """The four fail-closed autorun gates: registration, CHT pinning (menu values too), clean logs, readback."""
    fails = []
    if mod_name not in (evidence.get("registered_mods") or ()):  # SKI_ConfigManager barrier
        fails.append("MCM_NOT_REGISTERED")
    pinned = set((evidence.get("localized_strings") or {}).get(mod_name) or ())
    fails += [f"MCM_STRING_UNPINNED:{t}" for st in steps for t in (st["page"], st["option"],
              *([st["value"]] if st.get("type") == "menu" else [])) if t not in pinned]
    scope = (RECORDER_ROOT.casefold(), mod_name.casefold(), "ski_configmanager")
    for name in ("papyrus_log", "recorder_log"):
        text = evidence.get(name)
        if not isinstance(text, str):
            fails.append(f"AUTORUN_LOG_MISSING:{name}")
            continue
        for line in text.casefold().splitlines():
            mine = (name == "recorder_log" or any(s in line for s in scope)) and not any(b in line for b in benign)
            if any(b in line for b in LOG_FATAL) or (mine and any(b in line for b in LOG_BAD)):
                fails.append(f"AUTORUN_LOG_WARNING:{name}:{line.strip()[:80]}")
    readback = evidence.get("readback") or {}
    for st in steps:
        key = f"{st['page']}/{st['option']}"
        if _canon(readback.get(key)) != _canon(st["value"]):
            fails.append(f"MCM_READBACK_MISMATCH:{key}")
    return {"verdict": "FAIL" if fails else "PASS", "failures": fails}
def _dump(value):
    return (json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode()
def _canon(value):
    if isinstance(value, str) and value.strip().casefold() in ("true", "on", "false", "off"):
        value = value.strip().casefold() in ("true", "on")
    try:
        return repr(round(float(value), 4))
    except (TypeError, ValueError):
        return str(value).strip().casefold()
def verify_config_closure(desired_surface, live_files, ingame_readback):
    """desired {surface: {file: {key: value}}}; live_files and ingame_readback
    {file: {key: value}}. PASS only when disk and game both match every key."""
    drifts, checked = [], 0
    for surface in sorted(desired_surface):
        for file, keys in sorted(desired_surface[_surface(surface)].items()):
            disk = live_files.get(file, {})
            game = ingame_readback.get(file, {})
            for key, want in sorted(keys.items()):
                checked += 1
                bad = []
                if surface not in NO_DISK and _canon(disk.get(key)) != _canon(want):
                    bad.append("disk")
                if surface not in NO_READBACK and _canon(game.get(key)) != _canon(want):
                    bad.append("ingame")
                if bad:
                    drifts.append({"surface": surface, "file": file, "key": key,
                                   "expected": want, "disk": disk.get(key),
                                   "ingame": game.get(key), "where": "+".join(bad)})
    return {"verdict": "DRIFT_DETECTED" if drifts else "PASS", "checked": checked,
            "drifts": drifts}

"""Automatic MCM Helper presets: one generated MCM/Settings overlay mod, no menu."""
from __future__ import annotations
from modops_stability import _try
import configparser, hashlib, json, os, re, stat
from pathlib import Path
from types import SimpleNamespace
import modops_stability as _stab
from modops_shared import atomic_replace_bytes, enabled_mods as _shared_enabled_mods, read_json_or, sha256_bytes, write_json
from modops_tool_engine import manifest, need
MOD_NAME, RECEIPT, SCHEMA, OVERWRITE_ADOPTION_CAP, OVERWRITE_SNAPSHOT_SCHEMA, AUDIT_FILE, AUDIT_SCHEMA = (manifest("mcm_helper_settings", "settings-surface")[k] for k in ("mod_name", "receipt", "receipt_schema", "overwrite_adoption_cap", "overwrite_snapshot_schema", "audit_file", "audit_schema"))
BUNDLED_SCHEMAS = Path(__file__).resolve().parent.parent / "config" / "mcm-bundled-schemas.json"
PRESET_ID = re.compile(r"[A-Za-z0-9_ .-]+")
class MCMPresetError(Exception): pass
_sha256 = sha256_bytes
def _need(cond, msg): need(cond, msg, MCMPresetError)
def _no_links(nodes, fmt):
    for node in nodes: _need(not (node.is_symlink() or getattr(node, "is_junction", lambda: False)()), fmt.format(node))
def _child(folder: Path, name: str):
    if not folder.is_dir(): return None
    w = name.casefold()
    return next((c for c in folder.iterdir() if c.name.casefold() == w), None)
def _find(root: Path, parts):
    node = root
    for part in parts:
        if (node := _child(node, part)) is None: return None
    return node
def enabled_mods(profile_dir: Path):
    """Enabled mod names, highest priority first (MO2 modlist.txt order)."""
    _need((profile_dir / "modlist.txt").is_file(), f"missing {profile_dir / 'modlist.txt'}")
    return _shared_enabled_mods(profile_dir)
def _render(value) -> str:
    _need(not isinstance(value, bool) and isinstance(value, (int, float, str)), f"unsupported preset value {value!r}")
    text = str(value)
    _need("\n" not in text and "\r" not in text, f"preset value contains a line break: {value!r}")
    _need(text == text.strip(), f"preset value has leading or trailing spaces: {value!r}")
    return text
def _policy(presets):
    _need(isinstance(policy := presets.get("__policy__", {}), dict), "__policy__ must be an object")
    req, owners, ok, known = policy.get("required", []), policy.get("intentional_owners", {}), policy.get("defaults_ok", {}), set(presets) - {"__policy__"}
    _need(isinstance(req, list) and not any(not isinstance(p, str) or p not in known for p in req) and len(set(req)) == len(req) and isinstance(owners, dict), "invalid __policy__")
    for pid, names in owners.items(): _need(pid in known and isinstance(names, list) and names and not any(not isinstance(n, str) or not n.strip() for n in names), f"invalid intentional owner for {pid}")
    _need(isinstance(ok, dict) and not any(not isinstance(p, str) or p in known or not isinstance(w, str) or not w.strip() for p, w in ok.items()), "invalid __policy__.defaults_ok")
    return set(req), owners
def _validate(presets):
    _need(isinstance(presets, dict), "presets must be an object keyed by MCM id")
    _policy(presets)
    for pid, sections in presets.items():
        if pid == "__policy__": continue
        _need(bool(PRESET_ID.fullmatch(pid)) and isinstance(sections, dict), f"invalid MCM id or sections for {pid!r}")
        for section, pairs in sections.items():
            _need(isinstance(pairs, dict), f"{pid}.{section}: keys must be an object")
            for value in pairs.values(): _render(value)
def _defaults(mods_dir: Path, enabled, pid):
    for name in enabled:
        if (hit := _find(mods_dir / name, ("MCM", "Config", pid, "settings.ini"))) is not None and hit.is_file(): return name, hit
    return None, None
def _bundled_defaults(pid, sections):
    if pid != "BetterThirdPersonSelection": return None
    try: data = json.loads(BUNDLED_SCHEMAS.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc: raise MCMPresetError("missing or invalid bundled BTPS MCM schema") from exc
    _need(data.get("schema") == "modops.mcm-bundled-schema.v1", "unrecognized bundled BTPS MCM schema")
    _need(isinstance(layout := data.get("presets", {}).get(pid), dict), "bundled BTPS MCM defaults missing")
    lines = []
    for section, pairs in sections.items():
        allowed = layout.get(section)
        _need(isinstance(allowed, list) and not (set(pairs) - set(allowed)), f"bundled BTPS MCM schema drift: {section}")
        _need(len(set(allowed)) == len(allowed), f"bundled BTPS MCM duplicated keys: {section}")
        lines.extend(["", f"[{section}]", *(f"{k}={_render(v)}" for k, v in pairs.items())])
    return ("\n".join(lines) + "\n").encode("utf-8")
def _provider(mo2: Path, mods_dir: Path, enabled, pid):
    parts = ("MCM", "Settings", f"{pid}.ini")
    if (hit := _find(mo2 / "overwrite", parts)) is not None and hit.is_file(): return "overwrite", hit
    for name in enabled:
        if (hit := _find(mods_dir / name, parts)) is not None and hit.is_file(): return name, hit
    return None, None
def _index(parser: configparser.ConfigParser): return {s.casefold(): (s, {k.casefold(): k for k in parser.options(s)}) for s in parser.sections()}
def _ini_text(pairs) -> bytes:
    lines, cur = ["; Generated by Dragon Break Workshop from config/mcm-presets.json. Do not edit."], None
    for sec, key, val in pairs:
        if sec != cur:
            cur = sec
            lines.extend(["", f"[{cur}]"])
        lines.append(f"{key}={val}")
    return ("\n".join(lines) + "\n").encode("utf-8")
def _load_receipt(path: Path): return d if isinstance(d := read_json_or(path, {}, encoding="utf-8"), dict) else {}
def _write_atomic(path: Path, data: bytes): atomic_replace_bytes(path, data, make_parents=True, durable=True)
def _safe_overwrite_file(mo2: Path, pid: str, path: Path):
    root = mo2 / "overwrite"
    try: parts = path.relative_to(root).parts
    except ValueError as exc: raise MCMPresetError("overwrite source is outside MO2 overwrite") from exc
    _need(len(parts) == 3 and tuple(p.casefold() for p in parts) == ("mcm", "settings", f"{pid}.ini".casefold()), "overwrite source is not the exact required MCM INI")
    _no_links((root, path.parent.parent, path.parent, path), "overwrite source or ancestor is a link: {}")
    try:
        st = path.stat(follow_symlinks=False)
        _need(stat.S_ISREG(st.st_mode) and st.st_size <= OVERWRITE_ADOPTION_CAP and len(raw := path.read_bytes()) <= OVERWRITE_ADOPTION_CAP, f"overwrite source invalid or exceeds 64 KiB: {path}")
        raw.decode("utf-8-sig")
        return raw, _written_pairs(raw)
    except (OSError, UnicodeError) as exc: raise MCMPresetError(f"overwrite source unreadable: {exc}") from exc
def _overrides_match(actual, applied): return all(actual.get(s, {}).get(k) == v for s, k, v in applied)
def _adopt_pairs(applied, owner, current):
    sections = {}
    def put(sec, key, val): sections.setdefault(sec.casefold(), [sec, {}])[1][key.casefold()] = (key, val)
    for data in (current, owner):
        for sec, keys in data.items():
            for key, val in keys.items(): put(sec, key, val)
    desired = {(s.casefold(), k.casefold()) for s, k, _ in applied}
    kept, baseline = [f"{lbl}.{k}" for lbl, vals in sections.values() for lo, (k, _) in vals.items() if (lbl.casefold(), lo) not in desired], {}
    for s, k, v in applied:
        put(s, k, v)
        baseline.setdefault(s, {})[k] = v
    return [(lbl, k, v) for lbl, vals in sections.values() for k, v in vals.values()], baseline, kept
def _snapshot_overwrite(snapshot_dir: Path, mo2: Path, pid: str, raw: bytes):
    _need(snapshot_dir is not None and (snapshot_dir / "manifest.json").is_file(), "no current go snapshot available for overwrite adoption")
    folder, manifest = snapshot_dir / "mcm-overwrite", snapshot_dir / "mcm-overwrite" / "manifest.json"
    if manifest.is_file():
        data = json.loads(manifest.read_text(encoding="utf-8"))
        _need(data.get("schema") == OVERWRITE_SNAPSHOT_SCHEMA and data.get("mo2") == str(mo2.resolve()) and isinstance(data.get("entries"), dict), "MCM overwrite snapshot manifest mismatch")
    else: data = {"schema": OVERWRITE_SNAPSHOT_SCHEMA, "mo2": str(mo2.resolve()), "entries": {}}
    _need(pid not in data["entries"], f"duplicate overwrite adoption snapshot: {pid}")
    token = hashlib.sha256(pid.encode("utf-8")).hexdigest() + ".ini"
    payload = folder / token
    _write_atomic(payload, raw)
    _need(payload.read_bytes() == raw, f"snapshot payload verification failed: {pid}")
    record = data["entries"][pid] = {"pid": pid, "path": f"MCM/Settings/{pid}.ini", "sha256": _sha256(raw), "payload": token, "snapshot": str(payload)}
    _write_atomic(manifest, (json.dumps(data, indent=2, sort_keys=True) + "\n").encode("utf-8"))
    return record
def _resolve_required_overwrite(mo2, folder, enabled, pid, entry, applied, snapshot_dir, dry_run):
    path = Path(entry["provider_path"])
    try:
        original, effective = _safe_overwrite_file(mo2, pid, path)
        if _overrides_match(effective, applied): return "effective", {"effective_path": str(path)}
        if dry_run or snapshot_dir is None: return "blocked", {"reason": "snapshot required to adopt drifting overwrite"}
        if MOD_NAME.casefold() not in {n.casefold() for n in enabled}: return "blocked", {"reason": "MCM preset overlay is not enabled in profile"}
        target = folder / "MCM" / "Settings" / f"{pid}.ini"
        for node in (folder, target.parent.parent, target.parent, target):
            if node.is_symlink() or getattr(node, "is_junction", lambda: False)(): return "blocked", {"reason": f"MCM overlay path is a link: {node}"}
        existing = target.read_bytes() if target.is_file() else None
        pairs, baseline, kept = _adopt_pairs(applied, effective, _written_pairs(existing) if existing is not None else {})
        data, adoption = _ini_text(pairs), _snapshot_overwrite(Path(snapshot_dir), mo2, pid, original)
        try:
            _write_atomic(target, data)
            _need(path.read_bytes() == original, f"overwrite source changed during adoption: {path}")
            path.unlink()
            provider, readback = _provider(mo2, mo2 / "mods", enabled, pid)
            _need(provider is not None and provider.casefold() == MOD_NAME.casefold(), f"MCM overlay did not become effective for {pid}")
            _need(_overrides_match(_written_pairs(readback.read_bytes()), applied), f"MCM preset readback differs after adopting {pid}")
        except (OSError, MCMPresetError) as exc:
            try:
                if not path.is_file(): _write_atomic(path, original)
                target.unlink(missing_ok=True) if existing is None else _write_atomic(target, existing)
            except OSError as rerr: raise MCMPresetError(f"overwrite adoption failed, local restore also failed: {rerr}") from exc
            return "blocked", {"reason": f"overwrite adoption failed: {exc}"}
        return "adopted", {"adoption": adoption, "written": baseline, "owner_kept": kept, "effective_path": str(target)}
    except (OSError, UnicodeError, ValueError, MCMPresetError) as exc: return "blocked", {"reason": f"overwrite source cannot be adopted: {exc}"}
def restore_overwrite_adoptions(snapshot_dir: Path, mo2: Path):
    if not (manifest := Path(snapshot_dir) / "mcm-overwrite" / "manifest.json").is_file(): return []
    data = json.loads(manifest.read_text(encoding="utf-8"))
    _need(data.get("schema") == OVERWRITE_SNAPSHOT_SCHEMA and data.get("mo2") == str(Path(mo2).resolve()) and isinstance(data.get("entries"), dict), "invalid MCM overwrite restore manifest")
    restored = []
    for pid, rec in data["entries"].items():
        _need(isinstance(pid, str) and PRESET_ID.fullmatch(pid) and pid not in (".", "..") and isinstance(rec, dict) and rec.get("pid") == pid and rec.get("path") == f"MCM/Settings/{pid}.ini" and rec.get("payload") == hashlib.sha256(pid.encode("utf-8")).hexdigest() + ".ini", "invalid MCM overwrite restore record")
        _need(_sha256(original := (manifest.parent / rec["payload"]).read_bytes()) == rec.get("sha256"), f"MCM overwrite restore SHA256 mismatch: {pid}")
        dest = Path(mo2) / "overwrite" / "MCM" / "Settings" / f"{pid}.ini"
        _no_links((dest.parent.parent.parent, dest.parent.parent, dest.parent, dest), "unsafe MCM overwrite restore link: {}")
        if not dest.is_file() or dest.read_bytes() != original: _write_atomic(dest, original)
        restored.append(str(dest))
    return restored
def _prior(previous, pid):
    presets = previous.get("presets")
    entry = presets.get(pid) if isinstance(presets, dict) else None
    return entry if isinstance(entry, dict) else {}
def _written_pairs(text: bytes):
    parser = configparser.ConfigParser(interpolation=None, strict=False, delimiters=("=",))
    parser.optionxform = str
    try: parser.read_string(text.decode("utf-8-sig", errors="replace"))
    except configparser.Error as exc: raise MCMPresetError(f"unreadable MCM settings file: {exc}") from exc
    return {s: dict(parser.items(s, raw=True)) for s in parser.sections()}
def _merge_owner_edits(applied, current, before):
    before, now, pairs, baseline, kept = before if isinstance(before, dict) else None, _written_pairs(current) if current is not None else {}, [], {}, []
    for sec, key, val in applied:
        seen, was = now.get(sec, {}).get(key), None if before is None else before.get(sec, {}).get(key)
        if use_seen := was is not None and seen is not None and seen != was: kept.append(f"{sec}.{key}")
        pairs.append((sec, key, seen if use_seen else val))
        baseline.setdefault(sec, {})[key] = was if use_seen else val
    return pairs, baseline, kept
def _resolve_defaults(mods_dir: Path, enabled, pid, sections, *, raise_on_bad_ini=False):
    source_mod, defaults = _defaults(mods_dir, enabled, pid)
    if defaults is None:
        btps = pid == "BetterThirdPersonSelection" and any(_find(mods_dir / n, ("BetterThirdPersonSelection.esp",)) for n in enabled)
        raw = _bundled_defaults(pid, sections) if btps else None
        if raw is None: return None, None, None, ("no installed MCM provider or BTPS plugin" if not btps else "no bundled MCM schema")
        source = f"bundled:config/mcm-bundled-schemas.json#{pid}"
    else: raw, source = defaults.read_bytes(), f"mods/{source_mod}/MCM/Config/{pid}/settings.ini"
    try:
        parser = configparser.ConfigParser(interpolation=None, strict=False, delimiters=("=",))
        parser.optionxform = str
        parser.read_string(raw.decode("utf-8-sig", errors="replace"))
    except configparser.Error as exc:
        if raise_on_bad_ini: raise MCMPresetError(f"{pid}: unreadable defaults: {exc}") from exc
        return source, raw, None, f"unreadable defaults: {exc}"
    index, applied, skipped, seen = _index(parser), [], [], set()
    for sec, pairs in sections.items():
        found = index.get(sec.casefold())
        for key, val in pairs.items():
            if found is None: skipped.append((f"{sec}.{key}", "unknown section"))
            elif (ckey := found[1].get(key.casefold())) is None: skipped.append((f"{sec}.{key}", "unknown key"))
            else:
                _need((found[0], ckey) not in seen, f"{pid}: duplicate key {sec}.{key}")
                seen.add((found[0], ckey))
                applied.append((found[0], ckey, _render(val)))
    return source, raw, applied, skipped
def _plan_preset(mo2: Path, mods_dir: Path, enabled, pid, sections, previous, intentional_owners=()):
    source, raw, applied, skipped = _resolve_defaults(mods_dir, enabled, pid, sections)
    if source is None: return {"status": "skipped", "outcome": "NOT_APPLICABLE", "reason": skipped}, None
    prior = _prior(previous, pid)
    entry = {"status": "skipped", "outcome": "FAILED", "source": source, "defaults_sha256": _sha256(raw), "defaults_changed": (prior.get("defaults_sha256") != _sha256(raw) if prior else None)}
    if applied is None:
        entry["reason"] = skipped
        return entry, None
    skipped_rows = [{"key": k, "reason": r} for k, r in skipped]
    entry.update(keys=[f"{s}.{k}={v}" for s, k, v in applied], skipped_keys=skipped_rows, owner_kept=[])
    if not applied:
        entry["reason"] = "no valid preset keys"
        return entry, None
    entry["preset_sha256"] = _sha256(json.dumps(applied, sort_keys=True).encode("utf-8"))
    if skipped_rows: entry["reason"] = "preset keys missing in defaults: " + ", ".join(item["key"] for item in skipped_rows)
    provider, path = _provider(mo2, mods_dir, enabled, pid)
    if provider is not None:
        if skipped_rows: return entry, None
        entry.update(reason=f"existing provider {provider} owns MCM/Settings/{pid}.ini; not overridden", provider=provider, provider_path=str(path))
        if provider.casefold() == "overwrite":
            entry["outcome"] = "OVERWRITE_DRIFT"
            return entry, applied
        if provider.casefold() in {str(n).casefold() for n in intentional_owners}: entry["outcome"] = "INTENTIONAL_OWNER"
        return entry, None
    entry["status"] = "ok"
    entry["outcome"] = "FAILED" if skipped_rows else "APPLIED"
    return entry, applied
def apply(mo2_dir, profile_dir, presets, dry_run=False, *, snapshot_dir=None):
    """Plan, then (unless dry_run) write MCM preset overlays. Returns a report dict."""
    _validate(presets)
    required, intentional_owners = _policy(presets)
    mo2, everything = Path(mo2_dir), enabled_mods(Path(profile_dir))
    mods_dir, in_profile = mo2 / "mods", MOD_NAME.casefold() in {n.casefold() for n in everything}
    enabled, folder, previous = [n for n in everything if n.casefold() != MOD_NAME.casefold()], mods_dir / MOD_NAME, _load_receipt(mods_dir / MOD_NAME / RECEIPT)
    report = {"dry_run": dry_run, "mod_folder": str(folder), "in_profile": in_profile, "presets": {}, "files": [], "removed": [], "receipt": "unchanged", "blockers": [], "overwrite_shadows": []}
    writes, receipt_presets, expected_pairs = {}, {}, {}
    for pid, sections in presets.items():
        if pid == "__policy__": continue
        entry, applied = _plan_preset(mo2, mods_dir, enabled, pid, sections, previous, intentional_owners.get(pid, ()))
        report["presets"][pid] = entry
        if entry.get("provider", "").casefold() == "overwrite": report["overwrite_shadows"].append({"preset": pid, "path": entry["provider_path"], "required": pid in required})
        if applied is None: continue
        rel = f"MCM/Settings/{pid}.ini"
        if entry["outcome"] == "OVERWRITE_DRIFT":
            if pid in required:
                res, detail = _resolve_required_overwrite(mo2, folder, everything, pid, entry, applied, snapshot_dir, dry_run)
                if res == "effective":
                    entry.update(status="ok", outcome="APPLIED", file="kept", effective_via="overwrite", effective_verified=True, effective_path=detail["effective_path"])
                    entry.pop("reason", None)
                elif res == "adopted":
                    entry.update(status="ok", outcome="APPLIED", file="written", owner_kept=detail["owner_kept"], overwrite_adoption=detail["adoption"])
                    entry.pop("reason", None)
                    expected_pairs[pid] = applied
                    report["files"].append(rel)
                    receipt_presets[pid] = {**{k: entry[k] for k in ("source", "defaults_sha256", "preset_sha256", "keys")}, "written": detail["written"], "overwrite_adoption": detail["adoption"]}
                    print(f"[mcm] adopted overwrite {entry['provider_path']} into {MOD_NAME}")
                else: entry["reason"] = detail["reason"]
            continue
        expected_pairs[pid], target = applied, folder / rel
        current, prior = target.read_bytes() if target.is_file() else None, _prior(previous, pid)
        if current is not None and prior.get("preset_sha256") == entry["preset_sha256"]:
            if (existing_values := _try(lambda: _written_pairs(current), None, MCMPresetError)) is not None and any(k not in existing_values.get(s, {}) for s, k, _ in applied):
                merged, baseline, kept = _merge_owner_edits(applied, current, prior.get("written"))
                pairs, _, extras = _adopt_pairs(merged, existing_values, {})
                entry["owner_kept"], entry["file"], writes[rel] = list(dict.fromkeys(kept + extras)), "would-write" if dry_run else "written", _ini_text(pairs)
            else: entry["file"], baseline = "kept", prior.get("written")
        else:
            pairs, baseline, entry["owner_kept"] = _merge_owner_edits(applied, current, prior.get("written"))
            if current == (data := _ini_text(pairs)): entry["file"] = "unchanged"
            else: entry["file"], writes[rel] = "would-write" if dry_run else "written", data
        report["files"].append(rel)
        receipt_presets[pid] = {**{k: entry[k] for k in ("source", "defaults_sha256", "preset_sha256", "keys")}, "written": baseline}
    stale = [r for r in (previous.get("files") if isinstance(previous.get("files"), list) else []) if isinstance(r, str) and r.startswith("MCM/Settings/") and r not in report["files"] and (folder / r).is_file()]
    report["removed"] = stale
    receipt_path = folder / RECEIPT
    receipt_bytes = (json.dumps({"schema": SCHEMA, "mod": MOD_NAME, "presets": receipt_presets, "files": sorted(report["files"])}, indent=2, sort_keys=True) + "\n").encode("utf-8")
    if (receipt_path.read_bytes() if receipt_path.is_file() else None) != receipt_bytes: report["receipt"] = "would-write" if dry_run else "written"
    if not dry_run:
        for rel, data in writes.items(): _write_atomic(folder / rel, data)
        for rel in stale: (folder / rel).unlink()
        if report["receipt"] == "written": _write_atomic(receipt_path, receipt_bytes)
    for pid, entry in report["presets"].items():
        if entry["outcome"] == "APPLIED" and not dry_run and entry.get("effective_via") != "overwrite":
            provider, effective_path = _provider(mo2, mods_dir, everything, pid)
            entry["effective_path"] = str(effective_path) if effective_path else None
            if provider is None or provider.casefold() != MOD_NAME.casefold(): entry["outcome"], entry["reason"] = "FAILED", f"effective MCM/Settings/{pid}.ini provider is {provider or 'missing'}, not {MOD_NAME}"
            else:
                try: diffs = [f"{s}.{k}: expected {v!r}, got {eff.get(s, {}).get(k)!r}" for s, k, v in expected_pairs[pid] if (eff := _written_pairs(effective_path.read_bytes())).get(s, {}).get(k) != v]
                except (OSError, MCMPresetError) as exc: diffs = [f"effective file unreadable: {exc}"]
                if diffs: entry["outcome"], entry["reason"] = "FAILED", "; ".join(diffs) + (f"; value may have been changed in game in {effective_path}; remove the edited preset line to re-apply it" if entry.get("file") == "kept" else "")
                else: entry["effective_verified"] = True
        elif entry["outcome"] == "APPLIED" and "effective_verified" not in entry: entry["effective_verified"] = False
        rel = f"MCM/Settings/{pid}.ini"
        if entry["outcome"] == "FAILED" or (entry["outcome"] == "OVERWRITE_DRIFT" and pid in required):
            path = entry.get("provider_path") or entry.get("effective_path") or (str(mo2 / "overwrite" / rel) if entry["outcome"] == "OVERWRITE_DRIFT" else str(folder / rel))
            remedy = f"remove or relocate overwrite file {path}; " + entry.get("reason", "overwrite preset differs") if entry["outcome"] == "OVERWRITE_DRIFT" else str(entry.get("reason", "preset not effective"))
            report["blockers"].append({"preset": pid, "file": path, "outcome": entry["outcome"], "reason": remedy})
        kept_s = f" owner_kept={len(entry['owner_kept'])}" if entry.get("owner_kept") else ""
        print(f"[mcm] {pid}: INTENTIONAL_OWNER {entry['provider']} ({entry['provider_path']})" if entry["outcome"] == "INTENTIONAL_OWNER" else f"[mcm] {pid}: {entry['outcome']} {entry['file']} keys={len(entry['keys'])} skipped={len(entry['skipped_keys'])}{kept_s}" if entry["status"] == "ok" else f"[mcm] {pid}: {entry['outcome']} ({entry.get('reason', '')})")
    for rel in stale: print(f"[mcm] removed stale {rel}")
    print(f"[mcm] {'would write' if dry_run else 'wrote'} into {folder} (receipt {report['receipt']}, in profile: {in_profile})")
    return report
PRESETS_FILE = Path(__file__).resolve().parent.parent / "config" / "mcm-presets.json"
def _load_presets(presets=None):
    presets = json.loads(PRESETS_FILE.read_text(encoding="utf-8")) if presets is None else presets
    _validate(presets)
    return presets
def _expected_pairs(mods_dir: Path, enabled, pid, sections):
    source, _raw, applied, skipped = _resolve_defaults(mods_dir, enabled, pid, sections, raise_on_bad_ini=True)
    return (None, None, None) if source is None else (source, applied, [f"{k} ({r})" for k, r in skipped])
def _same_value(expected: str, actual: str) -> bool: return True if actual == expected else _try(lambda: float(expected) == float(actual), False, (TypeError, ValueError))
def verify_applied(ctx, presets=None):
    presets, mo2, everything = _load_presets(presets), Path(ctx.mo2), enabled_mods(Path(ctx.profile_dir))
    mods_dir, enabled = mo2 / "mods", [n for n in everything if n.casefold() != MOD_NAME.casefold()]
    _, intentional_owners = _policy(presets)
    result = {"status": "FAIL", "checked": [], "not_applicable": [], "differences": [], "skipped_keys": {}, "intentional_owner": []}
    for pid, sections in presets.items():
        if pid == "__policy__": continue
        try: source, applied, skipped = _expected_pairs(mods_dir, enabled, pid, sections)
        except (OSError, MCMPresetError) as exc:
            result["differences"].append(f"{pid}: defaults unreadable: {exc}")
            continue
        if source is None:
            result["not_applicable"].append(pid)
            continue
        if skipped:
            result["skipped_keys"][pid] = skipped
            result["differences"].extend(f"{pid} {item}: not defined by {source}" for item in skipped)
        if not applied:
            result["differences"].append(f"{pid}: no valid preset keys")
            continue
        provider, path = _provider(mo2, mods_dir, everything, pid)
        if path is None:
            result["differences"].append(f"{pid}: no MCM/Settings/{pid}.ini provider")
            continue
        if provider.casefold() != MOD_NAME.casefold() and provider.casefold() in {str(n).casefold() for n in intentional_owners.get(pid, ())}:
            result["intentional_owner"].append({"preset": pid, "provider": provider, "path": str(path)})
            continue
        try: actual = _written_pairs(path.read_bytes())
        except (OSError, MCMPresetError) as exc:
            result["differences"].append(f"{pid}: {path} unreadable: {exc}")
            continue
        index = {s.casefold(): {k.casefold(): v for k, v in keys.items()} for s, keys in actual.items()}
        for s, k, v in applied:
            if (seen := index.get(s.casefold(), {}).get(k.casefold())) is None: result["differences"].append(f"{pid} {s}.{k}: missing key in {provider} {path}")
            elif not _same_value(v, seen): result["differences"].append(f"{pid} {s}.{k}: expected {v!r}, got {seen!r} in {provider} {path}")
        result["checked"].append({"preset": pid, "provider": provider, "path": str(path), "source": source, "keys": len(applied)})
    if (verified := result["checked"] or result["intentional_owner"]) and not result["differences"]: result["status"] = "PASS"
    elif not verified and not result["differences"]: result["differences"].append("no applicable preset to verify")
    return result
RUNTIME_PRESETS_FILE = Path(__file__).resolve().parent.parent / "config" / "runtime-settings-presets.json"
HOTKEYS_FILE = RUNTIME_PRESETS_FILE.with_name("hotkey-defaults-v2.json")
def _probe_hw(ctx, cpu_cores, ram_gb, cs_cfg):
    hw_ctx = SimpleNamespace(mo2=ctx.mo2, game=getattr(ctx, "game", None))
    cores = int(cpu_cores) if cpu_cores is not None else int((_try(lambda: _stab.planning_hardware(hw_ctx), {}) or {}).get("cpu_cores") or os.cpu_count() or 4)
    ram = float(ram_gb) if ram_gb is not None else float((_try(lambda: _stab.hardware_report(hw_ctx), {}) or {}).get("free_ram_gb") or 8)
    threads = max(int(cs_cfg.get("min_threads", 2)), min(cores - 2, int(ram // 2), int(cs_cfg.get("max_threads", 12))))
    return {"cpu_cores": cores, "free_ram_gb": ram, "compiler_threads": threads}
def _find_all_rel(roots, rel: str):
    parts = Path(rel).parts
    return [(owner, hit) for owner, root in roots if (hit := _find(root, parts)) is not None and hit.is_file()]
def _repair_controlmap(text, reserved):
    """Main Gameplay Hotkey1-8: drop numpad/reserved secondary keys and make them keyboard-remappable; other columns stay verbatim."""
    lines, repaired, begun = text.splitlines(keepends=True), set(), False
    start = next((i for i, l in enumerate(lines) if re.match(r"//\s*Main Gameplay\b", l, re.I)), 0)
    for i in range(start, len(lines)):
        if begun and not lines[i].strip(): break  # a blank line ends the Main Gameplay context
        begun, cols = begun or bool(lines[i].strip() and not lines[i].startswith("//")), re.split(r"(\t+)", lines[i])
        if not re.fullmatch(r"Hotkey[1-8]\s*", cols[0]) or len(cols) < 9: continue
        keys = [(k, _try(lambda k=k: int(k, 16), -1, ValueError)) for k in cols[2].split(",")]
        clash = lambda code: code in reserved or 0x47 <= code <= 0x53
        if cols[8].strip() != "0" and not (len(keys) > 1 and any(clash(c) for _, c in keys)): continue
        cols[2] = next((k for k, c in keys if 2 <= c <= 9), None) or next((k for k, c in keys if not clash(c)), f"0x{int(cols[0][6:]) + 1:02x}")
        cols[8] = cols[8].replace("0", "1", 1) if cols[8].strip() == "0" else cols[8]
        lines[i] = "".join(cols)
        repaired.add(cols[0])
    return "".join(lines), len(repaired)
def _ehs_pairs(vals):
    cur = (vals.get(("whitelist", "swhitelist")) or [""])[0]  # an empty or absent list is left alone
    missing = [k for k in ("59", "60", "61", "62") if k not in re.findall(r"\d+", cur)]
    return {("WHITELIST", "sWhitelist"): re.sub(r'("?)$', "," + ",".join(missing) + r"\1", cur, count=1)} if cur.strip('"') and missing else {}
def _wheel_pairs(vals): return {("MainWheel.Debug", k): "false" for k in ("Verbose", "LogInput") if any(v.casefold() == "true" for v in vals.get(("mainwheel.debug", k.casefold()), ()))}
def _plan_runtime_settings(ctx, *, cpu_cores=None, ram_gb=None):
    cfg, mo2, prof = json.loads(RUNTIME_PRESETS_FILE.read_text(encoding="utf-8")), Path(ctx.mo2), Path(ctx.profile_dir)
    roots = [("overwrite", mo2 / "overwrite")] + [(n, mo2 / "mods" / n) for n in enabled_mods(prof)]
    cs_cfg, oar_cfg, ini_cfg = cfg["community_shaders"], cfg["oar"], cfg["ini"]
    hw, writes, diffs, warnings, blocked = _probe_hw(ctx, cpu_cores, ram_gb, cs_cfg), {}, [], [], []
    if (cs_hits := _find_all_rel(roots, cs_cfg["path"])):
        cs_owner, cs_path = cs_hits[0]
        cs_text, cs_enc, cs_bom = _stab._tune_text(cs_path)
        cs_data, adv_sec, adv_key = json.loads(cs_text), cs_cfg["compiler_threads_section"], cs_cfg["compiler_threads_key"]
        adv, cs_changes = cs_data.setdefault(adv_sec, {}), []
        if adv.get(adv_key) != hw["compiler_threads"] or type(adv.get(adv_key)) is not int:
            cs_changes.append(f"{adv_sec}.{adv_key}: {adv.get(adv_key)!r} -> {hw['compiler_threads']!r}")
            adv[adv_key] = hw["compiler_threads"]
        for sec, pairs in cs_cfg.get("ensure", {}).items():
            pairs = {**pairs, "Language": "en"} if sec == "General" and "Language" in pairs and getattr(ctx, "lang", "zh") == "en" else pairs  # CS ships Translations/en.json
            blk = cs_data.setdefault(sec, {})
            for k, v in pairs.items():
                if blk.get(k) != v or type(blk.get(k)) is not type(v):
                    cs_changes.append(f"{sec}.{k}: {blk.get(k)!r} -> {v!r}")
                    blk[k] = v
        if cs_changes:
            diffs.extend(f"{cs_path} {c}" for c in cs_changes)
            nl = "\r\n" if "\r\n" in cs_text else "\n"
            writes[cs_path] = cs_bom + (json.dumps(cs_data, indent=1, ensure_ascii=False).replace("\n", nl) + (nl if cs_text.endswith(("\n", "\r")) else "")).encode(cs_enc)
        cs_audit = {"status": "DRIFT" if cs_changes else "OK", "path": str(cs_path), "owner": cs_owner, "compiler_threads": hw["compiler_threads"], "first_time_setup_completed": True, "changes": cs_changes}
    else: cs_audit = {"status": "NOT_APPLICABLE", "reason": "SettingsUser.json not found"}
    ef_vals, gate = _stab._tune_values(_stab._tune_text(ef_hits[0][1])[0]) if (ef_hits := _find_all_rel(roots, oar_cfg["engine_fixes_path"])) else {}, oar_cfg["gate"]
    signed_ok = any(v.casefold() == gate["value"].casefold() for v in ef_vals.get((gate["section"].casefold(), gate["key"].casefold()), ()))
    if len(oar_hits := _find_all_rel(roots, oar_cfg["path"])) > 1:
        warnings.append(f"duplicate OpenAnimationReplacer.ini: winner={oar_hits[0][0]}, shadowed={[o for o, _ in oar_hits[1:]]}")
        print(f"[mcm] WARNING: {warnings[-1]}")
    if oar_hits:
        oar_owner, oar_path = oar_hits[0]
        oar_text, oar_enc, oar_bom = _stab._tune_text(oar_path)
        sec, key, want = oar_cfg["section"], oar_cfg["key"], str(oar_cfg["value"])
        _need(int(want) <= 65534, "OAR uAnimationLimit must be <= 65534")
        oar_vals = _stab._tune_values(oar_text)
        cur_lim = oar_vals.get((sec.casefold(), key.casefold()), [])
        oar_pairs = {(sec, key): want, **{(es, ek): str(ev) for es, kvs in oar_cfg.get("extra", {}).items() for ek, ev in kvs.items()}}
        if signed_ok:
            if (oar_diffs := [f"{oar_path} [{s}] {k}: expected {v!r}, got {oar_vals.get((s.casefold(), k.casefold()), [])!r}" for (s, k), v in oar_pairs.items() if oar_vals.get((s.casefold(), k.casefold())) != [v]]):
                diffs.extend(oar_diffs)
                writes[oar_path] = oar_bom + _stab._section_values(oar_text, oar_pairs).encode(oar_enc)
            oar_audit = {"status": "DRIFT" if oar_diffs else "OK", "path": str(oar_path), "owner": oar_owner, "duplicates": [o for o, _ in oar_hits], "animation_limit": int(want), "increase_animation_limit": True, "signed_crash_fix": True}
        else:
            reason = f"{oar_cfg['engine_fixes_path']} [{gate['section']}] {gate['key']} is not {gate['value']}"
            blocked.append({"component": "oar", "reason": reason})
            if any(_try(lambda x=v: int(x) > 32767, False, ValueError) for v in cur_lim): diffs.append(f"{oar_path} [{sec}] {key}: >32767 while {gate['key']}!=true")
            oar_audit = {"status": "BLOCKED", "path": str(oar_path), "owner": oar_owner, "duplicates": [o for o, _ in oar_hits], "blocked_reason": reason, "signed_crash_fix": False}
    else: oar_audit = {"status": "NOT_APPLICABLE", "duplicates": [], "signed_crash_fix": signed_ok}
    hg, dt_vals = ini_cfg["havok_guard"], {}
    for rel in hg["display_tweaks_files"]:
        if (hits := _find_all_rel(roots, rel)): dt_vals.update(_stab._tune_values(_stab._tune_text(hits[0][1])[0]))
    dyn_havok = dt_vals.get((hg["section"].casefold(), hg["key"].casefold()), [""])[-1].casefold() == "true"
    ini_audit, ctx_ini = {"havok_dynamic_scaling": dyn_havok, "static_fmaxtime_written": False, "files": {}}, getattr(ctx, "ini", None)
    for fn in ("SkyrimPrefs.ini", "Skyrim.ini"):
        target = prof / fn
        text, enc, bom = _stab._tune_text(target if target.is_file() else (Path(ctx_ini) / fn if ctx_ini and (Path(ctx_ini) / fn).is_file() else target))
        old, pairs = _stab._tune_values(text), {(s, k): str(v) for s, kvs in ini_cfg.get(fn, {}).items() for k, v in kvs.items()}
        if fn == "Skyrim.ini" and dyn_havok:
            for fs, fk in hg["forbidden_skyrim_ini_keys"]: pairs.pop((fs, fk), None)
        if (f_diffs := [f"{target} [{s}] {k}: expected {v!r}, got {old.get((s.casefold(), k.casefold()), [])!r}" for (s, k), v in pairs.items() if old.get((s.casefold(), k.casefold())) != [v]]):
            diffs.extend(f_diffs)
            writes[target] = bom + _stab._section_values(text, pairs).encode(enc)
        ini_audit["files"][fn] = {"path": str(target), "status": "DRIFT" if f_diffs else "OK", "keys": {f"{s}.{k}": v for (s, k), v in pairs.items()}}
    for rel, plan in (("SKSE/Plugins/ExtendedHotkeySystem.ini", _ehs_pairs), ("SKSE/Plugins/wheeler/wheelBehavior.ini", _wheel_pairs)):
        for _, path in _find_all_rel(roots, rel)[:1]:
            text, enc, bom = _stab._tune_text(path)
            if not (pairs := plan(old := _stab._tune_values(text))): continue
            diffs.extend(f"{path} [{s}] {k}: expected {v!r}, got {old.get((s.casefold(), k.casefold()), [])!r}" for (s, k), v in pairs.items())
            writes[path] = bom + _stab._section_values(text, pairs).encode(enc)
    cm_rel, cm_audit = "Interface/Controls/PC/controlmap.txt", {"status": "NOT_APPLICABLE", "reason": "no controlmap.txt provider"}
    if (cm_hits := _find_all_rel([r for r in roots if r[0].casefold() not in (MOD_NAME.casefold(), "overwrite")], cm_rel)):
        cm_owner, cm_src = cm_hits[0]
        reserved = {a["dik"] for a in json.loads(HOTKEYS_FILE.read_text(encoding="utf-8")).get("assignments", ()) if isinstance(a.get("dik"), int)}
        text, enc, bom = _stab._tune_text(cm_src)
        fixed, repaired = _repair_controlmap(text, reserved)
        target, want = mo2 / "mods" / MOD_NAME / cm_rel, bom + fixed.encode(enc)
        current = target.read_bytes() if target.is_file() else None
        if (cm_drift := current != want and (repaired > 0 or current is not None)):  # an older overlay copy follows its provider
            diffs.append(f"{target}: expected {cm_owner} controlmap.txt with {repaired} repaired hotkey(s)")
            writes[target] = want
        names = [o.casefold() for o, _ in roots]
        if (repaired > 0 or current is not None) and not (MOD_NAME.casefold() in names and names.index(MOD_NAME.casefold()) < names.index(cm_owner.casefold()) and not _find_all_rel(roots[:1], cm_rel)):
            diffs.append(f"{target}: overlay does not win the VFS (needs {MOD_NAME} enabled above {cm_owner} and no overwrite controlmap.txt)")
        cm_audit = {"status": "DRIFT" if cm_drift else "OK", "source_owner": cm_owner, "path": str(target), "repaired_hotkeys": repaired}
    elif (orphan := mo2 / "mods" / MOD_NAME / cm_rel).is_file():  # the provider is gone: drop the stale overlay
        diffs.append(f"{orphan}: stale controlmap.txt overlay without a provider")
        writes[orphan], cm_audit = None, {"status": "DRIFT", "path": str(orphan), "reason": "no controlmap.txt provider"}
    for rel, seed in cfg.get("seed_files", {}).items():  # a first-run profile the mod's Papyrus loads (a missing one raises a HUD "profile not found")
        if _find_all_rel(roots, seed["when"]) and not _find_all_rel(roots, rel): diffs.append(f"{(t := mo2 / 'mods' / MOD_NAME / rel)}: missing {seed['when']} profile"), writes.__setitem__(t, seed["content"].encode())
    fs_cfg, fs_audit, mine = cfg.get("fsmp") or {}, {"status": "NOT_APPLICABLE", "reason": "hdtsmp64.dll not installed"}, MOD_NAME.casefold()
    if fs_cfg and _find_all_rel(roots, fs_cfg["dll_gate"]):  # FSMP wind is unscaled: 0.01-mass hair bones float and splay
        fs_hits, fs_drift, overlay = _find_all_rel(roots, fs_cfg["path"]), [], mo2 / "mods" / MOD_NAME / fs_cfg["path"]
        base = [h for h in fs_hits if h[0].casefold() not in (mine, "overwrite")]
        base = next((h for h in base if h[0].casefold().startswith("faster hdt-smp")), base[0] if base else None)
        for tgt, src in ((overlay, base and base[1]), *((p, p) for o, p in fs_hits[:1] if o == "overwrite")):
            data = json.loads(src.read_text(encoding="utf-8-sig")) if src else {}
            _need(isinstance(data, dict) and all(isinstance(data.get(s, {}), dict) for s in fs_cfg["ensure"]), f"FSMP config is not an object: {src}")
            for sec, pairs in fs_cfg["ensure"].items(): data.setdefault(sec, {}).update(pairs)
            smp = data["smp"]
            smp["maximumActiveSkeletons"] = max(int(smp.get("maximumActiveSkeletons") or 0), int(fs_cfg.get("min_skeletons", 20)))
            if _try(lambda t=tgt: json.loads(t.read_text(encoding="utf-8-sig")), None, (OSError, ValueError)) != data:
                fs_drift.append(str(tgt)), diffs.append(f"{tgt}: FSMP wind off and maximumActiveSkeletons >= {fs_cfg.get('min_skeletons', 20)}")
                writes[tgt] = (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
        names = [o.casefold() for o, _ in roots]
        if (miss := mine not in names or any(names.index(o.casefold()) < names.index(mine) for o, _ in fs_hits if o.casefold() not in (mine, "overwrite"))):
            diffs.append(f"{overlay}: overlay does not win the VFS (needs {MOD_NAME} enabled above every configs.json provider)")
        fs_audit = {"status": "DRIFT" if (fs_drift or miss) else "OK", "path": str(overlay), "base_owner": base and base[0], "targets": fs_drift}
    linked, bos_migrated = lambda p: p.is_symlink() or getattr(p, "is_junction", lambda: False)(), []
    bos_dll = bool(_find_all_rel(roots, "SKSE/Plugins/po3_BaseObjectSwapper.dll"))  # BOS 4+ reads only Data/BaseObjectSwapper and modals on root _SWAP.ini
    for owner, root in roots if bos_dll else ():  # overwrite/ is mounted on Data/ and snapshot-backed too
        if not root.is_dir() or linked(root): continue
        if not (srcs := sorted((c for c in root.iterdir() if c.name.casefold().endswith("_swap.ini") and (linked(c) or c.is_file())), key=lambda p: p.name.casefold())): continue
        _no_links(srcs, "refusing linked BOS config: {}")
        bdir, planned = _child(root, "BaseObjectSwapper") or root / "BaseObjectSwapper", {}  # planned: in-batch destinations, casefold name -> bytes
        _no_links([bdir], "refusing linked BOS directory: {}"), _need(not bdir.exists() or bdir.is_dir(), f"BOS path is not a directory: {bdir}")
        for src in srcs:
            raw, key, hit = src.read_bytes(), src.name.casefold(), _child(bdir, src.name)
            if key not in planned and hit is not None: _no_links([hit], "refusing linked BOS config: {}"), _need(hit.is_file(), f"BOS target is not a file: {hit}")
            if (cur := planned[key] if key in planned else (hit.read_bytes() if hit is not None else None)) != raw:
                n = src.name if cur is None else next(n for k in range(10**4) if (n := f"{src.name[:-9]}__root{k or ''}{src.name[-9:]}").casefold() not in planned and _child(bdir, n) is None)
                writes[bdir / n] = planned[n.casefold()] = raw
            writes[src] = None  # after the destination, so dict order writes before it unlinks
            diffs.append(f"{src}: legacy root _SWAP.ini requires BaseObjectSwapper/"), bos_migrated.append(str(src))
    for owner, root in roots if bos_dll else ():  # RuntimeFileResolver regenerates its "target" each boot, so a root target respawns the _SWAP.ini
        if linked(root) or (rdir := _child(root, "RuntimeFileResolver")) is None: continue
        _no_links([rdir], "refusing linked RuntimeFileResolver directory: {}")
        for jf in sorted((c for c in rdir.iterdir() if c.suffix.casefold() == ".json") if rdir.is_dir() else (), key=lambda p: p.name.casefold()):
            _no_links([jf], "refusing linked RuntimeFileResolver config: {}")
            data, hit = _try(lambda f=jf: json.loads(f.read_text(encoding="utf-8-sig")), None, (OSError, ValueError)), False
            for d in data if isinstance(data, list) else [data]:
                if isinstance(d, dict) and isinstance(d.get("target"), str) and (m := re.match(r"(?i)^(data[\\/])?([^\\/]+_swap\.ini)$", d["target"])):
                    d["target"], hit = ("Data\\" if m[1] else "") + "BaseObjectSwapper\\" + m[2], True
            if hit:
                writes[jf] = (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
                diffs.append(f"{jf}: RuntimeFileResolver legacy root _SWAP.ini target requires BaseObjectSwapper/"), bos_migrated.append(str(jf))
    bos_audit = {"status": ("DRIFT" if bos_migrated else "OK") if bos_dll else "NOT_APPLICABLE", "migrated_count": len(bos_migrated)}
    buckets = {"GLOB": [], "JSON": [], "MCM Recorder": []}
    for row in cfg["classic_papyrus_mcms"]: buckets[row["bucket"]].append(row["mod"])
    tier_a = [{"path": r["path"], "owner": hits[0][0] if hits else None, "shadows": [o for o, _ in hits[1:]]} for r in cfg["tier_a_skse_configs"] for hits in (_find_all_rel(roots, r["path"]),)]
    ow_shadows = sorted(p.stem for p in ow_mcm.iterdir() if p.is_file() and p.suffix.casefold() == ".ini") if (ow_mcm := _find(mo2 / "overwrite", ("MCM", "Settings"))) and ow_mcm.is_dir() else []
    return {"schema": AUDIT_SCHEMA, "hardware": hw, "community_shaders": cs_audit, "oar": oar_audit, "ini": ini_audit, "controlmap": cm_audit, "bos_swap_configs": bos_audit, "fsmp": fs_audit, "classic_papyrus_mcms": {"total": len(cfg["classic_papyrus_mcms"]), "buckets": buckets}, "tier_a_skse_configs": tier_a, "overwrite_mcm_shadows": ow_shadows, "warnings": warnings, "blocked": blocked}, writes, diffs
def apply_runtime_settings(ctx, *, dry_run=False, cpu_cores=None, ram_gb=None):
    audit, writes, _ = _plan_runtime_settings(ctx, cpu_cores=cpu_cores, ram_gb=ram_gb)
    snap = None
    if writes and not dry_run:
        if all(getattr(ctx, a, None) for a in ("backup", "ini", "profile")): snap = str(_stab._tune_snapshot(ctx, list(writes), None))
        try:
            for path, content in writes.items(): path.unlink() if content is None else _write_atomic(path, content)
        except Exception:
            if snap is not None: __import__("modops").restore(Path(snap))
            raise
    for sec in (audit["community_shaders"], audit["oar"], audit["controlmap"], audit["bos_swap_configs"], audit["fsmp"], *audit["ini"]["files"].values()):
        if sec.get("status") == "DRIFT": sec["status"] = "WOULD_WRITE" if dry_run else "APPLIED"
    audit.update(dry_run=dry_run, snapshot=snap, written_files=[] if dry_run else [str(p) for p in writes], status="DRY_RUN" if dry_run else ("APPLIED_WITH_BLOCKS" if audit["blocked"] else "APPLIED"))
    if not dry_run: write_json(Path(ctx.profile_dir) / AUDIT_FILE, audit)
    return audit
def verify_runtime_settings(ctx, *, cpu_cores=None, ram_gb=None):
    audit, _, diffs = _plan_runtime_settings(ctx, cpu_cores=cpu_cores, ram_gb=ram_gb)
    return {**audit, "status": "FAIL" if diffs else "PASS", "differences": diffs}

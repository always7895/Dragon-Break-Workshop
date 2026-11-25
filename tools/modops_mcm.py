"""Automatic MCM Helper presets: one generated MCM/Settings overlay mod, no menu.

For each preset id the winning MCM/Config/<id>/settings.ini (defaults) validates the
preset keys. Valid keys go into MCM/Settings/<id>.ini inside the single generated mod
"ModOps - MCM Presets". Any other provider of MCM/Settings/<id>.ini (Overwrite or
another mod) is reported and left alone. Python standard library only.
"""

from __future__ import annotations

import configparser
import hashlib
import json
import os
import re
import stat
import tempfile
from pathlib import Path

from modops_shared import atomic_replace_bytes

MOD_NAME = "ModOps - MCM Presets"
BUNDLED_SCHEMAS = Path(__file__).resolve().parent.parent / "config" / "mcm-bundled-schemas.json"
RECEIPT = ".modops-mcm-presets.json"
SCHEMA = "modops.mcm-presets.v1"
PRESET_ID = re.compile(r"[A-Za-z0-9_ .-]+")


class MCMPresetError(Exception):
    pass


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _child(folder: Path, name: str):
    """Case-insensitive child lookup: mod authors vary casing (MCM/config vs MCM/Config)."""
    if not folder.is_dir():
        return None
    wanted = name.casefold()
    for child in folder.iterdir():
        if child.name.casefold() == wanted:
            return child
    return None


def _find(root: Path, parts):
    node = root
    for part in parts:
        node = _child(node, part)
        if node is None:
            return None
    return node


def enabled_mods(profile_dir: Path):
    """Enabled mod names, highest priority first (MO2 modlist.txt order)."""
    modlist = profile_dir / "modlist.txt"
    if not modlist.is_file():
        raise MCMPresetError(f"missing {modlist}")
    return [line[1:] for line in modlist.read_text(encoding="utf-8-sig").splitlines()
            if line.startswith("+")]


def _render(value) -> str:
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        raise MCMPresetError(f"unsupported preset value {value!r}")
    text = str(value)
    if "\n" in text or "\r" in text:
        raise MCMPresetError(f"preset value contains a line break: {value!r}")
    if text != text.strip():
        raise MCMPresetError(f"preset value has leading or trailing spaces: {value!r}")
    return text


def _policy(presets):
    policy = presets.get("__policy__", {})
    if not isinstance(policy, dict):
        raise MCMPresetError("__policy__ must be an object")
    required = policy.get("required", [])
    owners = policy.get("intentional_owners", {})
    known = set(presets) - {"__policy__"}
    if (not isinstance(required, list) or
            any(not isinstance(pid, str) or pid not in known for pid in required) or
            len(set(required)) != len(required)):
        raise MCMPresetError("invalid __policy__.required preset IDs")
    if not isinstance(owners, dict):
        raise MCMPresetError("invalid __policy__.intentional_owners")
    for pid, names in owners.items():
        if (pid not in known or not isinstance(names, list) or not names or
                any(not isinstance(n, str) or not n.strip() for n in names)):
            raise MCMPresetError(f"invalid intentional owner for {pid}")
    ok = policy.get("defaults_ok", {})
    if (not isinstance(ok, dict) or any(
            not isinstance(pid, str) or pid in known or not isinstance(why, str)
            or not why.strip() for pid, why in ok.items())):
        raise MCMPresetError("invalid __policy__.defaults_ok")
    return set(required), owners


def _validate(presets):
    if not isinstance(presets, dict):
        raise MCMPresetError("presets must be an object keyed by MCM id")
    _policy(presets)
    for pid, sections in presets.items():
        if pid == "__policy__":
            continue
        if not PRESET_ID.fullmatch(pid):
            raise MCMPresetError(f"invalid MCM id {pid!r}")
        if not isinstance(sections, dict):
            raise MCMPresetError(f"{pid}: sections must be an object")
        for section, pairs in sections.items():
            if not isinstance(pairs, dict):
                raise MCMPresetError(f"{pid}.{section}: keys must be an object")
            for key, value in pairs.items():
                _render(value)


def _defaults(mods_dir: Path, enabled, pid):
    for name in enabled:
        hit = _find(mods_dir / name, ("MCM", "Config", pid, "settings.ini"))
        if hit is not None and hit.is_file():
            return name, hit
    return None, None


def _bundled_defaults(pid, sections):
    """Generate known default-key schema without distributing third-party assets.

    This is a first-run schema for the sole owner-local BTPS preset. Real
    installed MCM/Config defaults always take priority when available. An
    unexpected key fails closed instead of silently omitting a required value.
    """
    if pid != "BetterThirdPersonSelection":
        return None
    try:
        data = json.loads(BUNDLED_SCHEMAS.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise MCMPresetError("missing or invalid bundled BTPS MCM schema") from exc
    if data.get("schema") != "modops.mcm-bundled-schema.v1":
        raise MCMPresetError("unrecognized bundled BTPS MCM schema")
    layout = data.get("presets", {}).get(pid)
    if not isinstance(layout, dict):
        raise MCMPresetError("bundled BTPS MCM defaults missing")
    lines = []
    for section, pairs in sections.items():
        allowed = layout.get(section)
        if not isinstance(allowed, list) or set(pairs) - set(allowed):
            raise MCMPresetError(f"bundled BTPS MCM schema drift: {section}")
        if len(set(allowed)) != len(allowed):
            raise MCMPresetError(f"bundled BTPS MCM duplicated keys: {section}")
        lines.extend(["", f"[{section}]"])
        lines.extend(f"{key}={_render(value)}" for key, value in pairs.items())
    return ("\n".join(lines) + "\n").encode("utf-8")


def _provider(mo2: Path, mods_dir: Path, enabled, pid):
    """Any existing MCM/Settings/<id>.ini: Overwrite first, then enabled mods."""
    parts = ("MCM", "Settings", f"{pid}.ini")
    hit = _find(mo2 / "overwrite", parts)
    if hit is not None and hit.is_file():
        return "overwrite", hit
    for name in enabled:
        hit = _find(mods_dir / name, parts)
        if hit is not None and hit.is_file():
            return name, hit
    return None, None


def _index(parser: configparser.ConfigParser):
    return {s.casefold(): (s, {k.casefold(): k for k in parser.options(s)})
            for s in parser.sections()}


def _ini_text(pairs) -> bytes:
    lines = ["; Generated by Dragon Break Workshop from config/mcm-presets.json. Do not edit."]
    current = None
    for section, key, value in pairs:
        if section != current:
            lines += ["", f"[{section}]"]
            current = section
        lines.append(f"{key}={value}")
    return ("\n".join(lines) + "\n").encode("utf-8")


def _load_receipt(path: Path):
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _write_atomic(path: Path, data: bytes):
    atomic_replace_bytes(path, data, make_parents=True, durable=True)


OVERWRITE_ADOPTION_CAP = 64 * 1024
OVERWRITE_SNAPSHOT_SCHEMA = "modops.mcm-overwrite.v1"


def _safe_overwrite_file(mo2: Path, pid: str, path: Path):
    """Inspect only overwrite/MCM/Settings/<required-id>.ini; never follow links."""
    root = mo2 / "overwrite"
    try:
        parts = path.relative_to(root).parts
    except ValueError as exc:
        raise MCMPresetError("overwrite source is outside MO2 overwrite") from exc
    if (len(parts) != 3 or
            tuple(part.casefold() for part in parts) !=
            ("mcm", "settings", f"{pid}.ini".casefold())):
        raise MCMPresetError("overwrite source is not the exact required MCM INI")
    for node in (root, path.parent.parent, path.parent, path):
        if node.is_symlink() or getattr(node, "is_junction", lambda: False)():
            raise MCMPresetError(f"overwrite source or ancestor is a link: {node}")
    try:
        details = path.stat(follow_symlinks=False)
        if not stat.S_ISREG(details.st_mode):
            raise MCMPresetError(f"overwrite source is not a regular file: {path}")
        if details.st_size > OVERWRITE_ADOPTION_CAP:
            raise MCMPresetError(f"overwrite source exceeds 64 KiB: {path}")
        raw = path.read_bytes()
        if len(raw) > OVERWRITE_ADOPTION_CAP:
            raise MCMPresetError(f"overwrite source exceeds 64 KiB: {path}")
        raw.decode("utf-8-sig")
        return raw, _written_pairs(raw)
    except (OSError, UnicodeError) as exc:
        raise MCMPresetError(f"overwrite source unreadable: {exc}") from exc


def _overrides_match(actual, applied):
    return all(actual.get(section, {}).get(key) == value
               for section, key, value in applied)


def _adopt_pairs(applied, owner, current):
    """Preserve non-preset keys from both old overlay and effective overwrite."""
    sections = {}
    def put(section, key, value):
        normalized = section.casefold()
        label, values = sections.setdefault(normalized, [section, {}])
        values[key.casefold()] = (key, value)
    for data in (current, owner):
        for section, keys in data.items():
            for key, value in keys.items():
                put(section, key, value)
    desired = {(section.casefold(), key.casefold()) for section, key, _ in applied}
    kept = [f"{label}.{key}" for label, values in sections.values()
            for lower, (key, _value) in values.items()
            if (label.casefold(), lower) not in desired]
    for section, key, value in applied:
        put(section, key, value)
    pairs = [(label, key, value) for label, values in sections.values()
             for key, value in values.values()]
    baseline = {}
    for section, key, value in applied:
        baseline.setdefault(section, {})[key] = value
    return pairs, baseline, kept


def _snapshot_overwrite(snapshot_dir: Path, mo2: Path, pid: str, raw: bytes):
    """Copy an exact, verified source into the owning go snapshot before removal."""
    if snapshot_dir is None or not (snapshot_dir / "manifest.json").is_file():
        raise MCMPresetError("no current go snapshot available for overwrite adoption")
    folder = snapshot_dir / "mcm-overwrite"
    manifest = folder / "manifest.json"
    if manifest.is_file():
        data = json.loads(manifest.read_text(encoding="utf-8"))
        if (data.get("schema") != OVERWRITE_SNAPSHOT_SCHEMA or
                data.get("mo2") != str(mo2.resolve()) or
                not isinstance(data.get("entries"), dict)):
            raise MCMPresetError("MCM overwrite snapshot manifest mismatch")
    else:
        data = {"schema": OVERWRITE_SNAPSHOT_SCHEMA, "mo2": str(mo2.resolve()),
                "entries": {}}
    if pid in data["entries"]:
        raise MCMPresetError(f"duplicate overwrite adoption snapshot: {pid}")
    token = hashlib.sha256(pid.encode("utf-8")).hexdigest() + ".ini"
    payload = folder / token
    _write_atomic(payload, raw)
    if payload.read_bytes() != raw:
        raise MCMPresetError(f"snapshot payload verification failed: {pid}")
    record = {"pid": pid, "path": f"MCM/Settings/{pid}.ini",
              "sha256": _sha256(raw), "payload": token, "snapshot": str(payload)}
    data["entries"][pid] = record
    _write_atomic(manifest, (json.dumps(data, indent=2, sort_keys=True) + "\n").encode("utf-8"))
    return record


def _resolve_required_overwrite(mo2, folder, enabled, pid, entry, applied,
                                snapshot_dir, dry_run):
    """Resolve just one required overwrite INI; never edit unrelated files."""
    path = Path(entry["provider_path"])
    try:
        original, effective = _safe_overwrite_file(mo2, pid, path)
        if _overrides_match(effective, applied):
            return "effective", {"effective_path": str(path)}
        if dry_run or snapshot_dir is None:
            return "blocked", {"reason": "snapshot required to adopt drifting overwrite"}
        if MOD_NAME.casefold() not in {name.casefold() for name in enabled}:
            return "blocked", {"reason": "MCM preset overlay is not enabled in profile"}
        target = folder / "MCM" / "Settings" / f"{pid}.ini"
        for node in (folder, target.parent.parent, target.parent, target):
            if node.is_symlink() or getattr(node, "is_junction", lambda: False)():
                return "blocked", {"reason": f"MCM overlay path is a link: {node}"}
        existing = target.read_bytes() if target.is_file() else None
        overlay_keys = _written_pairs(existing) if existing is not None else {}
        pairs, baseline, kept = _adopt_pairs(applied, effective, overlay_keys)
        data = _ini_text(pairs)
        adoption = _snapshot_overwrite(Path(snapshot_dir), mo2, pid, original)
        try:
            _write_atomic(target, data)
            if path.read_bytes() != original:
                raise MCMPresetError(f"overwrite source changed during adoption: {path}")
            path.unlink()
            provider, readback = _provider(mo2, mo2 / "mods", enabled, pid)
            if provider is None or provider.casefold() != MOD_NAME.casefold():
                raise MCMPresetError(f"MCM overlay did not become effective for {pid}")
            if not _overrides_match(_written_pairs(readback.read_bytes()), applied):
                raise MCMPresetError(f"MCM preset readback differs after adopting {pid}")
        except (OSError, MCMPresetError) as exc:
            # On failed adoption, retain the blocking outcome and original file.
            # The go snapshot is an additional rollback guarantee.
            try:
                if not path.is_file():
                    _write_atomic(path, original)
                if existing is None:
                    if target.is_file():
                        target.unlink()
                else:
                    _write_atomic(target, existing)
            except OSError as restore_error:
                raise MCMPresetError(
                    f"overwrite adoption failed, local restore also failed: {restore_error}") from exc
            return "blocked", {"reason": f"overwrite adoption failed: {exc}"}
        return "adopted", {"adoption": adoption, "written": baseline,
                           "owner_kept": kept, "effective_path": str(target)}
    except (OSError, UnicodeError, ValueError, MCMPresetError) as exc:
        return "blocked", {"reason": f"overwrite source cannot be adopted: {exc}"}


def restore_overwrite_adoptions(snapshot_dir: Path, mo2: Path):
    """Restore only verified MCM adopted files during restore_go_failure."""
    manifest = Path(snapshot_dir) / "mcm-overwrite" / "manifest.json"
    if not manifest.is_file():
        return []
    data = json.loads(manifest.read_text(encoding="utf-8"))
    if (data.get("schema") != OVERWRITE_SNAPSHOT_SCHEMA or
            data.get("mo2") != str(Path(mo2).resolve()) or
            not isinstance(data.get("entries"), dict)):
        raise MCMPresetError("invalid MCM overwrite restore manifest")
    restored = []
    for pid, record in data["entries"].items():
        if (not isinstance(pid, str) or not PRESET_ID.fullmatch(pid) or
                pid in (".", "..") or not isinstance(record, dict) or
                record.get("pid") != pid or
                record.get("path") != f"MCM/Settings/{pid}.ini" or
                record.get("payload") != hashlib.sha256(pid.encode("utf-8")).hexdigest() + ".ini"):
            raise MCMPresetError("invalid MCM overwrite restore record")
        payload = manifest.parent / record["payload"]
        original = payload.read_bytes()
        if _sha256(original) != record.get("sha256"):
            raise MCMPresetError(f"MCM overwrite restore SHA256 mismatch: {pid}")
        dest = Path(mo2) / "overwrite" / "MCM" / "Settings" / f"{pid}.ini"
        for node in (dest.parent.parent.parent, dest.parent.parent, dest.parent, dest):
            if node.is_symlink() or getattr(node, "is_junction", lambda: False)():
                raise MCMPresetError(f"unsafe MCM overwrite restore link: {node}")
        if not dest.is_file() or dest.read_bytes() != original:
            _write_atomic(dest, original)
        restored.append(str(dest))
    return restored


def _prior(previous, pid):
    presets = previous.get("presets")
    entry = presets.get(pid) if isinstance(presets, dict) else None
    return entry if isinstance(entry, dict) else {}


def _written_pairs(text: bytes):
    """{section: {key: value}} as configparser reads a settings file back."""
    parser = configparser.ConfigParser(interpolation=None, strict=False, delimiters=("=",))
    parser.optionxform = str
    try:
        parser.read_string(text.decode("utf-8-sig", errors="replace"))
    except configparser.Error as exc:
        raise MCMPresetError(f"unreadable MCM settings file: {exc}") from exc
    return {s: dict(parser.items(s, raw=True)) for s in parser.sections()}


def _merge_owner_edits(applied, current, before):
    """Seed the preset's values into the file, except keys the owner changed in place since they were
    last written. `before` is the receipt's baseline; without one (a receipt from before baselines were
    recorded) every key is seeded from the preset, so a preset change still lands.
    Returns (pairs, baseline, kept): the lines to write, the baseline to store, and the kept keys."""
    before = before if isinstance(before, dict) else None
    now = _written_pairs(current) if current is not None else {}
    pairs, baseline, kept = [], {}, []
    for section, key, value in applied:
        seen = now.get(section, {}).get(key)
        was = None if before is None else before.get(section, {}).get(key)
        if was is not None and seen is not None and seen != was:
            kept.append(f"{section}.{key}")
            pairs.append((section, key, seen))
            baseline.setdefault(section, {})[key] = was
        else:
            pairs.append((section, key, value))
            baseline.setdefault(section, {})[key] = value
    return pairs, baseline, kept



def _plan_preset(mo2: Path, mods_dir: Path, enabled, pid, sections, previous,
                 intentional_owners=()):
    source_mod, defaults = _defaults(mods_dir, enabled, pid)
    if defaults is None:
        # A bundled schema is only a provider for the MCM settings: it never
        # pretends that an absent/owner-local game mod has been installed.
        btps_installed = pid == "BetterThirdPersonSelection" and any(
            _find(mods_dir / name, ("BetterThirdPersonSelection.esp",))
            for name in enabled)
        if not btps_installed:
            return {"status": "skipped", "outcome": "NOT_APPLICABLE",
                    "reason": "no installed MCM provider or BTPS plugin"}, None
        raw = _bundled_defaults(pid, sections)
        if raw is None:
            return {"status": "skipped", "outcome": "NOT_APPLICABLE",
                    "reason": "no bundled MCM schema"}, None
        source = f"bundled:config/mcm-bundled-schemas.json#{pid}"
    else:
        raw = defaults.read_bytes()
        source = f"mods/{source_mod}/MCM/Config/{pid}/settings.ini"
    entry = {"status": "skipped", "outcome": "FAILED",
             "source": source, "defaults_sha256": _sha256(raw)}
    prior = _prior(previous, pid)
    entry["defaults_changed"] = (prior.get("defaults_sha256") != entry["defaults_sha256"]
                                 if prior else None)
    try:
        parser = configparser.ConfigParser(interpolation=None, strict=False, delimiters=("=",))
        parser.optionxform = str
        parser.read_string(raw.decode("utf-8-sig", errors="replace"))
    except configparser.Error as exc:
        entry["reason"] = f"unreadable defaults: {exc}"
        return entry, None
    index = _index(parser)
    applied, skipped, seen = [], [], set()
    for section, pairs in sections.items():
        found = index.get(section.casefold())
        for key, value in pairs.items():
            if found is None:
                skipped.append({"key": f"{section}.{key}", "reason": "unknown section"})
                continue
            canon_section, keys = found
            canon_key = keys.get(key.casefold())
            if canon_key is None:
                skipped.append({"key": f"{section}.{key}", "reason": "unknown key"})
                continue
            if (canon_section, canon_key) in seen:
                raise MCMPresetError(f"{pid}: duplicate key {section}.{key}")
            seen.add((canon_section, canon_key))
            applied.append((canon_section, canon_key, _render(value)))
    entry["keys"] = [f"{s}.{k}={v}" for s, k, v in applied]
    entry["skipped_keys"] = skipped
    entry["owner_kept"] = []
    if not applied:
        entry["reason"] = "no valid preset keys"
        return entry, None
    entry["preset_sha256"] = _sha256(json.dumps(applied, sort_keys=True).encode("utf-8"))
    if skipped:
        entry["reason"] = "preset keys missing in defaults: " + ", ".join(
            item["key"] for item in skipped)
    provider, path = _provider(mo2, mods_dir, enabled, pid)
    if provider is not None:
        if skipped:
            return entry, None
        entry["reason"] = f"existing provider {provider} owns MCM/Settings/{pid}.ini; not overridden"
        entry["provider"] = provider
        entry["provider_path"] = str(path)
        if provider.casefold() == "overwrite":
            entry["outcome"] = "OVERWRITE_DRIFT"
            return entry, applied
        if provider.casefold() in {str(n).casefold() for n in intentional_owners}:
            entry["outcome"] = "INTENTIONAL_OWNER"
        return entry, None
    entry["status"] = "ok"
    entry["outcome"] = "FAILED" if skipped else "APPLIED"
    return entry, applied


def apply(mo2_dir, profile_dir, presets, dry_run=False, *, snapshot_dir=None):
    """Plan, then (unless dry_run) write MCM preset overlays. Returns a report dict."""
    _validate(presets)
    required, intentional_owners = _policy(presets)
    mo2, profile = Path(mo2_dir), Path(profile_dir)
    mods_dir = mo2 / "mods"
    everything = enabled_mods(profile)
    in_profile = MOD_NAME.casefold() in {n.casefold() for n in everything}
    enabled = [n for n in everything if n.casefold() != MOD_NAME.casefold()]
    folder = mods_dir / MOD_NAME
    receipt_path = folder / RECEIPT
    previous = _load_receipt(receipt_path)

    report = {"dry_run": dry_run, "mod_folder": str(folder), "in_profile": in_profile,
              "presets": {}, "files": [], "removed": [], "receipt": "unchanged",
              "blockers": []}
    writes, receipt_presets, expected_pairs = {}, {}, {}
    for pid, sections in presets.items():
        if pid == "__policy__":
            continue
        entry, applied = _plan_preset(
            mo2, mods_dir, enabled, pid, sections, previous,
            intentional_owners.get(pid, ()))
        report["presets"][pid] = entry
        if applied is None:
            continue
        if entry["outcome"] == "OVERWRITE_DRIFT":
            if pid in required:
                resolution, detail = _resolve_required_overwrite(
                    mo2, folder, everything, pid, entry, applied, snapshot_dir, dry_run)
                if resolution == "effective":
                    entry.update(status="ok", outcome="APPLIED", file="kept",
                                 effective_via="overwrite", effective_verified=True,
                                 effective_path=detail["effective_path"])
                    entry.pop("reason", None)
                elif resolution == "adopted":
                    entry.update(status="ok", outcome="APPLIED", file="written",
                                 owner_kept=detail["owner_kept"],
                                 overwrite_adoption=detail["adoption"])
                    entry.pop("reason", None)
                    expected_pairs[pid] = applied
                    rel = f"MCM/Settings/{pid}.ini"
                    report["files"].append(rel)
                    receipt_presets[pid] = {
                        **{k: entry[k] for k in ("source", "defaults_sha256",
                                                "preset_sha256", "keys")},
                        "written": detail["written"],
                        "overwrite_adoption": detail["adoption"]}
                    print(f"[mcm] adopted overwrite {entry['provider_path']} into {MOD_NAME}")
                else:
                    entry["reason"] = detail["reason"]
            continue
        expected_pairs[pid] = applied
        rel = f"MCM/Settings/{pid}.ini"
        target = folder / rel
        current = target.read_bytes() if target.is_file() else None
        prior = _prior(previous, pid)
        if current is not None and prior.get("preset_sha256") == entry["preset_sha256"]:
            # Preserve in-game edits to existing keys; if the owner removes a
            # preset line, seed ONLY that missing key and retain other state.
            try:
                existing_values = _written_pairs(current)
            except MCMPresetError:
                existing_values = None
            missing = existing_values is not None and any(
                key not in existing_values.get(section, {})
                for section, key, _value in applied)
            if missing:
                merged, baseline, kept = _merge_owner_edits(
                    applied, current, prior.get("written"))
                pairs, _ignored, extras = _adopt_pairs(merged, existing_values, {})
                entry["owner_kept"] = list(dict.fromkeys(kept + extras))
                data = _ini_text(pairs)
                entry["file"] = "would-write" if dry_run else "written"
                writes[rel] = data
            else:
                entry["file"] = "kept"
                baseline = prior.get("written")
        else:
            pairs, baseline, entry["owner_kept"] = _merge_owner_edits(applied, current, prior.get("written"))
            data = _ini_text(pairs)
            if current == data:
                entry["file"] = "unchanged"
            else:
                entry["file"] = "would-write" if dry_run else "written"
                writes[rel] = data
        report["files"].append(rel)
        receipt_presets[pid] = {**{k: entry[k] for k in ("source", "defaults_sha256", "preset_sha256", "keys")},
                                "written": baseline}

    stale = []
    prior_files = previous.get("files", []) if isinstance(previous.get("files"), list) else []
    for rel in prior_files:
        if (isinstance(rel, str) and rel.startswith("MCM/Settings/") and rel not in report["files"]
                and (folder / rel).is_file()):
            stale.append(rel)
    report["removed"] = stale

    receipt = {"schema": SCHEMA, "mod": MOD_NAME, "presets": receipt_presets,
               "files": sorted(report["files"])}
    receipt_bytes = (json.dumps(receipt, indent=2, sort_keys=True) + "\n").encode("utf-8")
    current_receipt = receipt_path.read_bytes() if receipt_path.is_file() else None
    if current_receipt != receipt_bytes:
        report["receipt"] = "would-write" if dry_run else "written"

    if not dry_run:
        for rel, data in writes.items():
            _write_atomic(folder / rel, data)
        # stale files go before the receipt stops listing them; a crash between the two leaves the
        # receipt listing files already gone, which the next run drops without harm
        for rel in stale:
            (folder / rel).unlink()
        if report["receipt"] == "written":
            _write_atomic(receipt_path, receipt_bytes)

    for pid, entry in report["presets"].items():
        if (entry["outcome"] == "APPLIED" and not dry_run and
                entry.get("effective_via") != "overwrite"):
            provider, effective_path = _provider(mo2, mods_dir, everything, pid)
            entry["effective_path"] = str(effective_path) if effective_path else None
            if provider is None or provider.casefold() != MOD_NAME.casefold():
                entry["outcome"] = "FAILED"
                entry["reason"] = (f"effective MCM/Settings/{pid}.ini provider " +
                                   f"is {provider or 'missing'}, not {MOD_NAME}")
            else:
                try:
                    effective = _written_pairs(effective_path.read_bytes())
                    differences = [
                        f"{section}.{key}: expected {value!r}, got " +
                        repr(effective.get(section, {}).get(key))
                        for section, key, value in expected_pairs[pid]
                        if effective.get(section, {}).get(key) != value]
                except (OSError, MCMPresetError) as exc:
                    differences = [f"effective file unreadable: {exc}"]
                if differences:
                    entry["outcome"] = "FAILED"
                    entry["reason"] = "; ".join(differences)
                    if entry.get("file") == "kept":
                        entry["reason"] += (
                            f"; value may have been changed in game in {effective_path}; "
                            "remove the edited preset line to re-apply it")
                else:
                    entry["effective_verified"] = True
        elif entry["outcome"] == "APPLIED" and "effective_verified" not in entry:
            entry["effective_verified"] = False  # dry-run never proves priority
        rel = f"MCM/Settings/{pid}.ini"
        if (entry["outcome"] == "FAILED" or
                (entry["outcome"] == "OVERWRITE_DRIFT" and pid in required)):
            path = entry.get("provider_path") or entry.get("effective_path") or (
                str(mo2 / "overwrite" / rel) if entry["outcome"] == "OVERWRITE_DRIFT"
                else str(folder / rel))
            remedy = ((f"remove or relocate overwrite file {path}; " +
                       entry.get("reason", "overwrite preset differs")) if
                      entry["outcome"] == "OVERWRITE_DRIFT" else
                      str(entry.get("reason", "preset not effective")))
            report["blockers"].append({"preset": pid, "file": path,
                                       "outcome": entry["outcome"], "reason": remedy})
        if entry["outcome"] == "INTENTIONAL_OWNER":
            print(f"[mcm] {pid}: INTENTIONAL_OWNER {entry['provider']} " +
                  f"({entry['provider_path']})")
        elif entry["status"] == "ok":
            kept = f" owner_kept={len(entry['owner_kept'])}" if entry["owner_kept"] else ""
            print(f"[mcm] {pid}: {entry['outcome']} {entry['file']} " +
                  f"keys={len(entry['keys'])} skipped={len(entry['skipped_keys'])}{kept}")
        else:
            print(f"[mcm] {pid}: {entry['outcome']} ({entry.get('reason', '')})")
    for rel in stale:
        print(f"[mcm] removed stale {rel}")
    print(f"[mcm] {'would write' if dry_run else 'wrote'} into {folder} "
          f"(receipt {report['receipt']}, in profile: {in_profile})")
    return report


PRESETS_FILE = Path(__file__).resolve().parent.parent / "config" / "mcm-presets.json"


def _load_presets(presets=None):
    if presets is None:
        presets = json.loads(PRESETS_FILE.read_text(encoding="utf-8"))
    _validate(presets)
    return presets


def _expected_pairs(mods_dir: Path, enabled, pid, sections):
    """Canonical (section, key, value) triples that apply() would write for one preset.

    Read-only: mirrors the defaults lookup of _plan_preset without choosing a provider.
    Returns (source, applied, skipped) or (None, None, None) when the preset is not applicable.
    Raises MCMPresetError on unreadable defaults, duplicate keys or unrenderable values.
    """
    source_mod, defaults = _defaults(mods_dir, enabled, pid)
    if defaults is None:
        btps_installed = pid == "BetterThirdPersonSelection" and any(
            _find(mods_dir / name, ("BetterThirdPersonSelection.esp",)) for name in enabled)
        raw = _bundled_defaults(pid, sections) if btps_installed else None
        if raw is None:
            return None, None, None
        source = f"bundled:config/mcm-bundled-schemas.json#{pid}"
    else:
        raw = defaults.read_bytes()
        source = f"mods/{source_mod}/MCM/Config/{pid}/settings.ini"
    try:
        parser = configparser.ConfigParser(interpolation=None, strict=False, delimiters=("=",))
        parser.optionxform = str
        parser.read_string(raw.decode("utf-8-sig", errors="replace"))
    except configparser.Error as exc:
        raise MCMPresetError(f"{pid}: unreadable defaults: {exc}") from exc
    index = _index(parser)
    applied, skipped, seen = [], [], set()
    for section, pairs in sections.items():
        found = index.get(section.casefold())
        for key, value in pairs.items():
            if found is None:
                skipped.append(f"{section}.{key} (unknown section)")
                continue
            canon_section, keys = found
            canon_key = keys.get(key.casefold())
            if canon_key is None:
                skipped.append(f"{section}.{key} (unknown key)")
                continue
            if (canon_section, canon_key) in seen:
                raise MCMPresetError(f"{pid}: duplicate key {section}.{key}")
            seen.add((canon_section, canon_key))
            applied.append((canon_section, canon_key, _render(value)))
    return source, applied, skipped


def _same_value(expected: str, actual: str) -> bool:
    """Exact text match, or numeric equality when both sides parse as numbers (1.5 == 1.500000)."""
    if actual == expected:
        return True
    try:
        return float(expected) == float(actual)
    except (TypeError, ValueError):
        return False


def verify_applied(ctx, presets=None):
    """Read-only check that the VFS-winning MCM/Settings/<id>.ini carries every preset value.

    Run after the game has closed. The winner is the same provider apply() uses: Overwrite
    first, then the enabled mods in modlist order. A preset key the defaults do not define
    is a FAIL, as apply() reports it (the key is also listed under "skipped_keys"). A provider
    declared in __policy__.intentional_owners is listed under "intentional_owner" and not
    compared, as apply() does, unless the overlay itself is the winner. Returns a dict with
    "status" set to PASS or FAIL and "differences" listing each mismatch, missing key or error.
    """
    presets = _load_presets(presets)
    mo2, profile = Path(ctx.mo2), Path(ctx.profile_dir)
    mods_dir = mo2 / "mods"
    everything = enabled_mods(profile)
    enabled = [n for n in everything if n.casefold() != MOD_NAME.casefold()]
    _required, intentional_owners = _policy(presets)
    result = {"status": "FAIL", "checked": [], "not_applicable": [], "differences": [],
              "skipped_keys": {}, "intentional_owner": []}
    for pid, sections in presets.items():
        if pid == "__policy__":
            continue
        try:
            source, applied, skipped = _expected_pairs(mods_dir, enabled, pid, sections)
        except (OSError, MCMPresetError) as exc:
            result["differences"].append(f"{pid}: defaults unreadable: {exc}")
            continue
        if source is None:
            result["not_applicable"].append(pid)
            continue
        if skipped:
            result["skipped_keys"][pid] = skipped
            result["differences"].extend(
                f"{pid} {item}: not defined by {source}" for item in skipped)
        if not applied:
            result["differences"].append(f"{pid}: no valid preset keys")
            continue
        provider, path = _provider(mo2, mods_dir, everything, pid)
        if path is None:
            result["differences"].append(f"{pid}: no MCM/Settings/{pid}.ini provider")
            continue
        owners = {str(n).casefold() for n in intentional_owners.get(pid, ())}
        if provider.casefold() != MOD_NAME.casefold() and provider.casefold() in owners:
            # apply() records a declared UI owner as intentional; its values are not enforced.
            result["intentional_owner"].append({"preset": pid, "provider": provider,
                                                "path": str(path)})
            continue
        try:
            actual = _written_pairs(path.read_bytes())
        except (OSError, MCMPresetError) as exc:
            result["differences"].append(f"{pid}: {path} unreadable: {exc}")
            continue
        index = {s.casefold(): {k.casefold(): v for k, v in keys.items()}
                 for s, keys in actual.items()}
        for section, key, value in applied:
            seen = index.get(section.casefold(), {}).get(key.casefold())
            if seen is None:
                result["differences"].append(
                    f"{pid} {section}.{key}: missing key in {provider} {path}")
            elif not _same_value(value, seen):
                result["differences"].append(
                    f"{pid} {section}.{key}: expected {value!r}, got {seen!r} in {provider} {path}")
        result["checked"].append({"preset": pid, "provider": provider,
                                  "path": str(path), "source": source,
                                  "keys": len(applied)})
    verified = result["checked"] or result["intentional_owner"]
    if verified and not result["differences"]:
        result["status"] = "PASS"
    elif not verified and not result["differences"]:
        result["differences"].append("no applicable preset to verify")
    return result


def mcm_coverage(ctx, presets=None):
    """Report only: enabled mods with MCM/Config/<id>/settings.ini and no preset for that id.

    Ids listed in __policy__.defaults_ok are reported under without_preset_ok with their reason;
    any other id is reported under without_preset_unreviewed for the owner to decide.
    """
    presets = _load_presets(presets)
    ok = {str(pid).casefold(): why
          for pid, why in presets.get("__policy__", {}).get("defaults_ok", {}).items()}
    known = {pid.casefold() for pid in presets if pid != "__policy__"}
    mo2, profile = Path(ctx.mo2), Path(ctx.profile_dir)
    mods_dir = mo2 / "mods"
    rows, ok_rows, unreviewed = [], [], []
    for name in enabled_mods(profile):
        if name.casefold() == MOD_NAME.casefold():
            continue
        mcm = _child(mods_dir / name, "MCM")
        config = _child(mcm, "Config") if mcm is not None else None
        if config is None or not config.is_dir():
            continue
        ids = sorted(child.name for child in config.iterdir()
                     if child.is_dir() and (child / "settings.ini").is_file())
        if not ids:
            continue
        rows.append({"mod": name, "mcm_ids": ids})
        for pid in ids:
            if pid.casefold() in known:
                continue
            if pid.casefold() in ok:
                ok_rows.append({"mod": name, "mcm_id": pid, "reason": ok[pid.casefold()]})
            else:
                unreviewed.append({"mod": name, "mcm_id": pid})
    return {"mods_with_mcm": len(rows), "without_preset_ok": ok_rows,
            "without_preset_unreviewed": unreviewed}

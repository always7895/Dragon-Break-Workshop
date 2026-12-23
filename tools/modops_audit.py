"""Offline static audit: can a modlist size install unattended?"""
import argparse, ast, base64, contextlib, datetime as dt, fnmatch, json, os, re, shutil, struct, subprocess, tempfile, time, zipfile, zlib
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit
import modops, modops_toolpins as toolpins
from modops_shared import _err, enabled_mods, hash_file, read_json, read_json_or, run_hidden, sha256_bytes
from modops_size import SMOKE, VERIFIED_MAX, cumulative_rows, effective_verified_max, selected_size, size_label, size_policy, tier_budget_table
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
SCHEMA = "modops.static-audit.v3"
ARCHIVE_KINDS = ("nexus", "github", "https", "direct")
FOMOD_CONFIG = "fomod/moduleconfig.xml"
FIRST_RUN_KEY = re.compile(r"(?:asked|first.?run|first.?time|welcome|intro.?banner|show.?warning)", re.I)
FIRST_RUN_IGNORED = re.compile(r"offset", re.I)
_SHA256_RE = re.compile(r"[0-9a-fA-F]{64}")
_PLUG_EXTS = (".esp", ".esm", ".esl")
_DEP_TAGS = {"flagDependency", "fileDependency", "gameDependency", "foseDependency", "skseDependency", "scriptExtenderDependency", "fommDependency", "dependencies"}
_GROUP_TYPES = {"SelectAll", "SelectExactlyOne", "SelectAtMostOne", "SelectAtLeastOne", "SelectAny"}
KNOWN_FIRST_RUN_PROMPTS = ({"id": "ngio-raycast-warning", "kind": "mod_ini_asked_flag", "trigger_file": "SKSE/Plugins/NGIO-NG.dll", "ini": "SKSE/Plugins/GrassControl.ini", "section": "Debug", "key": "Asked-Enable-Raycast-Warning", "wanted": "true", "handler": "go tune seeds a missing key, keeps an owner false"}, {"id": "vanilla-survival-prompt", "kind": "game_message_box", "trigger_plugin": "ccQDRSSE001-SurvivalMode.esl", "handler": "UNHANDLED in GO/PLAY; VERIFY-only QA marker"}, {"id": "skse-plugin-message-box", "kind": "skse_message_box", "handler": "UNHANDLED: SKSE detector aborts on plugin dialog"}, {"id": "mcm-first-run", "kind": "mcm_first_run", "handler": "mcm_preset: config/mcm-presets.json via ModOps - MCM Presets"},
    {"id": "oar-welcome-banner", "kind": "mod_ini_banner", "ini": "SKSE/Plugins/OpenAnimationReplacer.ini", "section": "UI", "key": "bShowWelcomeBanner", "wanted": "false", "handler": "ini_winner: non-blocking banner; mod default is off"}, {"id": "ied-intro-banner", "kind": "mod_ini_banner", "ini": "SKSE/Plugins/ImmersiveEquipmentDisplays.ini", "section": "GUI", "key": "DisableIntroBanner", "wanted": "true", "handler": "ini_winner: non-blocking banner; CHT recovery disables it"},)
KNOWN_KEYS = {(p["ini"].casefold(), p["key"].casefold()) for p in KNOWN_FIRST_RUN_PROMPTS if "ini" in p}
BASELINED = ("fomod", "masters", "first_run")
_read_json = read_json_or
def _ini_value_text(text, section, key):
    cur, found, sec_cf, key_cf = None, None, section.casefold(), key.casefold()
    for line in map(str.strip, text.splitlines()):
        if line.startswith("[") and line.endswith("]"): cur = line[1:-1].strip().casefold()
        elif "=" in line and not line.startswith((";", "#")) and cur == sec_cf:
            name, val = line.split("=", 1)
            if name.strip().casefold() == key_cf: found = val.split(";", 1)[0].strip().strip('"')
    return found
def _ini_value(path, section, key):
    try: return _ini_value_text(Path(path).read_text(encoding="utf-8-sig", errors="replace"), section, key)
    except OSError: return None
def _ini_value_bytes(raw, section, key): return _ini_value_text(raw.decode("utf-8-sig", errors="replace"), section, key)
def _child(folder, relative):
    cur = Path(folder)
    for part in relative.replace("\\", "/").split("/"):
        if not cur.is_dir() or cur.is_symlink(): return None
        try: cur = next((p for p in cur.iterdir() if p.name.casefold() == part.casefold()), None)
        except OSError: return None
        if cur is None: return None
    return cur if cur.is_file() and not cur.is_symlink() else None
def mod_order(ctx, rows):
    names = {r["name"].casefold(): r["name"] for r in rows}
    if (Path(ctx.profile_dir) / "modlist.txt").is_file():
        ordered = [n for n in modops.ordered_mods(ctx.profile_dir) if n.casefold() in names]
        if ordered: return ordered
    return [r["name"] for r in sorted(rows, key=lambda r: r.get("priority", 0))]
def winning_file(ctx, order, relative, *, include_overwrite=True):
    found = None
    for name in order:
        p = _child(Path(ctx.mo2) / "mods" / name, relative)
        if p is not None: found = (name, p)
    ow = _child(Path(ctx.mo2) / "overwrite", relative) if include_overwrite else None
    return ("<overwrite>", ow) if ow is not None else found
def find_7zip(ctx):
    if spec := toolpins.env_override("7zip"): return spec
    cands = [Path(ctx.tools) / "7zip" / s for s in ("7za.exe", "x64/7za.exe", "7z.exe")]
    cands.append(Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "7-Zip" / "7z.exe")
    if cmd := shutil.which("7z") or shutil.which("7za"): cands.append(Path(cmd))
    return next((c for c in cands if toolpins.matches("7zip", c)), None)
def archive_members(path, seven_zip):
    path = Path(path)
    if path.suffix.casefold() == ".zip":
        try:
            with zipfile.ZipFile(path) as zf: return [n.replace("\\", "/").casefold() for n in zf.namelist()]
        except (OSError, zipfile.BadZipFile): return None
    if seven_zip is None: return None
    try: res = run_hidden([str(seven_zip), "l", "-ba", "-slt", "-p", "--", str(path)], timeout=180)
    except Exception: return None
    return None if res.returncode else [ln[7:].strip().replace("\\", "/").casefold() for ln in res.stdout.splitlines() if ln.startswith("Path = ")]
def _archive_for(ctx, row, receipt=None):
    names = [row.get("archive"), row.get("file_name")] + ([receipt.get("archive")] if isinstance(receipt, dict) else [])
    meta = Path(ctx.mo2) / "mods" / row["name"] / "meta.ini"
    if meta.is_file(): names.append(_ini_value(meta, "General", "installationFile"))
    folders = [Path(ctx.downloads)] + ([Path(ctx.download_cache)] if getattr(ctx, "download_cache", None) else [])
    for folder in folders:
        for name in names:
            if isinstance(name, str) and name and "/" not in name and "\\" not in name:
                p = folder / name
                if p.is_file(): return p
    return None
def _pin_matches(pin, answers):
    parts = [p.strip().casefold() for p in pin.split(" / ")]
    if not all(parts): return False
    expected = " / ".join(parts[-2:]) if len(parts) >= 2 else parts[0]
    return any(str(a).strip().casefold() == expected for a in answers)
def _receipt_identity(receipt, row, inputs):
    return (isinstance(receipt, dict) and all(receipt.get(k) == row.get(k) for k in ("name", "kind", "modid", "fileid", "version")) and isinstance(receipt.get("sha256"), str) and _SHA256_RE.fullmatch(receipt["sha256"]) is not None and modops.install_rule_inputs_current(receipt, inputs))
def _preference_matches(pref, answers):
    grp, needle = str(pref.get("group") or "").casefold().strip(), str(pref.get("option_substring") or "").casefold().strip()
    return bool(needle and any(needle in a.casefold() and (not grp or a.casefold().startswith(grp + " / ")) for a in answers))
def _archive_sha_proof(archive, row, receipt, receipt_current, prov=None):
    if archive is None: return (True, "pruned; receipt SHA-256 proven by ledger", sha) if receipt_current and isinstance(receipt, dict) and modops.provenance_proves(row, (sha := receipt.get("sha256")), prov) else (False, "exact pinned archive missing", None)
    expected, cat_pin = [], row.get("sha256")
    if cat_pin is not None:
        if not isinstance(cat_pin, str) or not _SHA256_RE.fullmatch(cat_pin): return False, "invalid catalogue SHA-256 pin", None
        expected.append(("catalogue", cat_pin))
    if receipt_current:
        expected.append(("current receipt", receipt["sha256"]))
        fn = receipt.get("archive")
        if fn is not None and (not isinstance(fn, str) or not fn or "/" in fn or "\\" in fn or fn.casefold() != archive.name.casefold()):
            return False, "receipt archive filename differs from candidate", None
    if not expected: return False, "archive has no current receipt or catalogue SHA-256 pin", None
    try: digest = hash_file(archive)
    except (OSError, ValueError) as exc: return False, f"cannot hash pinned archive: {exc}", None
    bad = [o for o, pin in expected if digest.casefold() != pin.casefold()]
    return (False, "archive SHA-256 mismatch with " + ", ".join(bad), digest) if bad else (True, "exact pinned archive SHA-256 verified", digest)
def _replay_archive(ctx, row, rules, archive, seven_zip, *, expected_fomod, expected_answers=None, archive_sha256=None):
    if archive.stat().st_size > 512 * 1024 * 1024: raise ValueError("archive exceeds bounded offline replay limit (512 MiB)")
    if archive.suffix.casefold() == ".zip":
        with zipfile.ZipFile(archive) as z:
            infos = z.infolist()
            if len(infos) > 20000 or sum(i.file_size for i in infos) > 2 * 1024 * 1024 * 1024: raise ValueError("archive exceeds offline expanded-file safety limit")
    with tempfile.TemporaryDirectory(prefix="modops-audit-replay-") as tmp:
        extracted, output = Path(tmp) / "extracted", Path(tmp) / "output"
        modops.extract(archive, extracted, seven_zip)
        configs = [p for p in modops.normalize_root(extracted).rglob("ModuleConfig.xml") if p.parent.name.casefold() == "fomod"]
        if expected_fomod:
            if len(configs) != 1: raise ValueError("expected exactly one FOMOD ModuleConfig.xml")
            doc = modops.read_fomod_xml(configs[0])
            if doc.tag != "config": raise ValueError("unsupported FOMOD ModuleConfig root")
            if any(g.get("type", "SelectExactlyOne") not in _GROUP_TYPES for g in doc.findall(".//optionalFileGroups/group")):
                raise ValueError("unsupported FOMOD group selection type")
            declared = {v for step in doc.findall("installSteps/installStep") for g in step.findall("optionalFileGroups/group") for opt in g.findall("plugins/plugin") for v in (f"{g.get('name', '')} / {opt.get('name', '')}".casefold(), f"{step.get('name', '')} / {g.get('name', '')} / {opt.get('name', '')}".casefold())}
            for pin in modops.install_rule_inputs(rules, row).get("fomod_choices", []):
                if not isinstance(pin, str) or pin.casefold() not in declared: raise ValueError(f"FOMOD pin absent from exact ModuleConfig: {pin}")
            for parent in doc.iter():
                if parent.tag in ("dependencies", "moduleDependencies"):
                    for ch in parent:
                        if ch.tag not in _DEP_TAGS: raise ValueError(f"unhandled FOMOD dependency type: {ch.tag}")
            core = {n.casefold() for n in modops.BASE_MASTERS}
            dynamic = sorted({n.get("file") or "" for n in doc.iter() if n.tag == "fileDependency" and modops._fomod_path(n.get("file") or "").casefold() not in core})
        else:
            if configs: raise ValueError("non-FOMOD archive contains ModuleConfig.xml")
            dynamic, core = [], set()
        output.mkdir()
        answers = modops.assemble_fomod(extracted, output, rules, row, active_file=lambda rel: modops._fomod_path(rel).casefold() in core, archive_sha256=archive_sha256 or hash_file(archive))
        if expected_fomod and (not answers or answers != expected_answers): raise ValueError(f"replayed FOMOD options differ from identified receipt: {answers!r}")
        if not expected_fomod and answers: raise ValueError("non-FOMOD archive produced FOMOD options")
        if dynamic: raise ValueError("fileDependency state not proven on fresh machine: " + ", ".join(dynamic[:8]))
        modops._remove_excluded_files(output, row)
        modops.apply_declared_esl_flag_clears(output, rules, row)
        missing = modops.missing_payload(output, row)
        if missing: raise ValueError("declared output absent after offline assembly: " + ", ".join(missing[:8]))
        files = sorted((p for p in output.rglob("*") if p.is_file()), key=lambda p: p.relative_to(output).as_posix().casefold())
        if not files: raise ValueError("offline assembler generated no installable files")
        from modops_requirements import _verified_masters
        masters, seen_plugins = {}, set()
        for plugin in [p for p in files if p.parent == output and p.suffix.casefold() in _PLUG_EXTS]:
            key = plugin.name.casefold()
            if key in seen_plugins: raise ValueError(f"duplicate case-insensitive replayed TES4 plugin: {key}")
            seen_plugins.add(key)
            parsed = _verified_masters(plugin)
            if not isinstance(parsed, list) or any(not isinstance(m, str) or not m for m in parsed): raise ValueError(f"unattested replay TES4 masters: {plugin.name}")
            masters[plugin.name] = parsed
        skse_dlls, skse_inis, mcm_files, ini_bytes = {}, {}, [], 0
        for f in files:
            rel = f.relative_to(output).as_posix()
            parts = rel.casefold().split("/")
            if len(parts) == 4 and parts[:2] == ["mcm", "config"] and parts[3] == "settings.ini": mcm_files.append(rel)
            if len(parts) == 3 and parts[:2] == ["skse", "plugins"]:
                key = rel.casefold()
                if parts[2].endswith(".dll"): skse_dlls[key] = sha256_bytes(f.read_bytes())
                elif parts[2].endswith(".ini"):
                    raw = f.read_bytes()
                    ini_bytes += len(raw)
                    if len(raw) > 512 * 1024 or ini_bytes > 4 * 1024 * 1024: raise ValueError("fresh first-run INI exceeds replay byte limit")
                    skse_inis[key] = {"sha256": sha256_bytes(raw), "bytes_b64": base64.b64encode(raw).decode("ascii")}
        witness = "\n".join(f"{p.relative_to(output).as_posix()}:{p.stat().st_size}" for p in files).encode("utf-8")
        return {"answers": answers, "output_files": len(files), "output_plugins": masters, "output_skse_dlls": skse_dlls, "output_skse_inis": skse_inis, "output_mcm_presets": sorted(mcm_files, key=str.casefold), "output_path_size_sha256": sha256_bytes(witness)}
def fomod_audit(ctx, rows, rules, *, seven_zip=None, inspect_archives=True):
    items, unknown, classifications, known_non_fomod, prov = [], [], [], 0, modops.provenance_index(ctx) if inspect_archives else None
    for row in rows:
        if row.get("kind") not in ARCHIVE_KINDS: continue
        inputs = modops.install_rule_inputs(rules, row)
        rule = "pin" if "fomod_choices" in inputs or "fomod_locks" in inputs else "preference" if "fomod_preferences" in inputs else "resolver"
        receipt = _read_json(Path(ctx.mo2) / "mods" / row["name"] / ".modops-install.json")
        receipt_cur = _receipt_identity(receipt, row, inputs)
        answers = ([str(a) for a in receipt["fomod"]] if isinstance(receipt, dict) and isinstance(receipt.get("fomod"), list) and all(isinstance(a, str) and a.strip() for a in receipt["fomod"]) else [])
        receipt_fomod = bool(answers) and receipt_cur
        archive = _archive_for(ctx, row, receipt if receipt_cur else None) if inspect_archives else None
        members = archive and archive_members(archive, seven_zip)
        arch_fomod = None if members is None else any(m == FOMOD_CONFIG or m.endswith("/" + FOMOD_CONFIG) for m in members)
        src_ok, src_reason, digest = _archive_sha_proof(archive, row, receipt, receipt_cur, prov)
        detail = {"name": row["name"], "key": f"{row.get('modid')}:{row.get('fileid')}", "kind": row.get("kind"), "rule": rule, "archive": archive and str(archive), "receipt_present": isinstance(receipt, dict),
            "receipt_identity_current": receipt_cur, "archive_fomod": arch_fomod, "archive_sha256_verified": src_ok, "actual_archive_sha256": digest}
        def mark_unk(why, cls="UNKNOWN"):
            detail.update(classification=cls, reason=why)
            unknown.append(detail)
        if archive is None and src_ok: detail.update(classification="PRUNED_LEDGER_PROVEN", reason=src_reason)
        elif arch_fomod is False and receipt_fomod: mark_unk("archive contradicts identified FOMOD receipt")
        elif arch_fomod is False and rule != "resolver": mark_unk("FOMOD option rule targets non-FOMOD archive", "INVALID_NON_FOMOD_RULE")
        elif arch_fomod is False:
            if not src_ok or (isinstance(receipt, dict) and (not receipt_cur or receipt.get("fomod") != [])):
                mark_unk(src_reason if not src_ok else "non-FOMOD receipt stale or conflicts with archive")
            else:
                try:
                    replay = _replay_archive(ctx, row, rules, archive, seven_zip, expected_fomod=False, archive_sha256=digest)
                    known_non_fomod += 1
                    detail.update(classification="NON_FOMOD_VERIFIED", evidence="SHA256-and-offline-assembler", replay_verified=True, replay=replay)
                except Exception as exc: mark_unk(f"non-FOMOD offline assembly failed: {type(exc).__name__}: {exc}")
        elif arch_fomod is True or receipt_fomod:
            evidence = "receipt-and-archive" if arch_fomod and receipt_fomod else "archive-listing" if arch_fomod else "receipt-unproven"
            bad_pins, bad_prefs = [p for p in inputs.get("fomod_choices", []) if not _pin_matches(p, answers)], [p for p in inputs.get("fomod_preferences", []) if not _preference_matches(p, answers)]
            covered, replay = False, None
            if not src_ok: reason = src_reason
            elif arch_fomod is not True: reason = "pinned archive has no readable FOMOD ModuleConfig"
            elif not receipt_fomod: reason = "missing/stale identified FOMOD option receipt"
            elif bad_pins or bad_prefs: reason = "requested FOMOD options do not match receipt"
            else:
                try:
                    replay = _replay_archive(ctx, row, rules, archive, seven_zip, expected_fomod=True, expected_answers=answers, archive_sha256=digest)
                    covered, reason = True, "SHA256-pinned FOMOD XML/options/output replay verified"
                except Exception as exc: reason = f"FOMOD offline assembly failed: {type(exc).__name__}: {exc}"
            items.append({**detail, "evidence": evidence, "covered": covered, "receipt_rules_current": receipt_cur, "answers": answers, "unmatched_pins": bad_pins, "unmatched_preferences": bad_prefs, "replay_verified": covered, "replay": replay, "reason": reason})
            detail.update(classification="FOMOD_COVERED" if covered else "FOMOD_UNCOVERED", reason=reason, evidence=evidence, replay_verified=covered, replay=replay)
        else: mark_unk("no readable exact pinned archive or identified FOMOD receipt" if members is None else "unclassified archive")
        classifications.append(detail)
    keys = {f"{r.get('modid')}:{r.get('fileid')}" for r in rows} | {f"{r.get('modid')}:{r['fomod_choice_fileid']}" for r in rows if type(r.get("fomod_choice_fileid")) is int}
    orphan_pins = sorted(k for k in rules.get("fomod_choices", {}) if k not in keys)
    orphan_prefs = sorted({p.get("mod_glob", "") for p in rules.get("fomod_preferences", []) if not any(fnmatch.fnmatch(r["name"].casefold(), str(p.get("mod_glob", "")).casefold()) for r in rows)})
    covered, potential = sum(i["covered"] for i in items), len(items) + len(unknown)
    uncovered = sorted([i["name"] for i in items if not i["covered"]] + [i["name"] for i in unknown], key=str.casefold)
    return {"archive_entries": len(classifications), "non_fomod_verified": known_non_fomod, "known_fomod_archives": len(items), "fomod_archives": potential, "covered": covered,
        "coverage_percent": round(100.0 * covered / potential, 2) if potential else 100.0, "by_rule": {r: sum(i["rule"] == r for i in items) for r in ("pin", "preference", "resolver")},
        "uncovered": uncovered, "unmatched_pins": {i["name"]: i["unmatched_pins"] for i in items if i["unmatched_pins"]},
        "unmatched_preferences": {i["name"]: i["unmatched_preferences"] for i in items if i["unmatched_preferences"]},
        "orphan_pins": orphan_pins, "orphan_preferences": orphan_prefs,
        "no_evidence": sorted((i["name"] for i in unknown), key=str.casefold), "unknown": unknown, "classifications": classifications,
        "items": items, "ok": covered == len(items) and not unknown and not orphan_pins and not orphan_prefs}
def slot_audit(catalogue, ctx, size):
    with tempfile.TemporaryDirectory(prefix="modops-audit-fresh-") as empty:
        fresh = tier_budget_table(catalogue, ctx=modops.Context(_args_like(ctx, mo2=empty)), max_size=size)
    live = tier_budget_table(catalogue, ctx=ctx, max_size=size, prepare=lambda rows: go_texture_variants(ctx, [dict(r) for r in rows])) if (Path(ctx.mo2) / "mods").is_dir() else []
    return {"fresh": fresh, "installed": live, "ok": all(not r["over"] for r in fresh + live)}
@contextlib.contextmanager
def _readonly_nexus_inventory():
    original = modops.resolve_nexus
    def inventory(ctx, entries, **_kw):
        folders = [Path(ctx.downloads)] + ([Path(ctx.download_cache)] if getattr(ctx, "download_cache", None) else [])
        present = {}
        for e in entries:
            arch = next((v.get("archive") for v in (e.get("variants") or {}).values() if isinstance(v, dict) and modops._variant_fileid(v) == e["fileid"]), None)
            if isinstance(arch, str) and arch and "/" not in arch and "\\" not in arch:
                hit = next((f / arch for f in folders if (f / arch).is_file()), None)
                if hit is not None: present[e["name"]] = hit
        return present
    modops.resolve_nexus = inventory
    try: yield
    finally: modops.resolve_nexus = original
def go_selected_rows(ctx):
    with _readonly_nexus_inventory():
        modops.go_texture_tier(ctx, modops.read_catalogue(ctx))
        return modops.read_catalogue(ctx)
def go_texture_variants(ctx, rows):
    if getattr(ctx, "_texture_tier", None):
        with _readonly_nexus_inventory(): modops.apply_texture_variants(ctx, rows)
    return rows
def _args_like(ctx, **overrides):
    vals = {"profile": ctx.profile, "catalog": str(ctx.catalogue), "mo2": str(ctx.mo2), "game_root": str(ctx.game) if ctx.game else None, "ini_dir": str(ctx.ini), "downloads": str(ctx.downloads), "download_cache": None, "backup_dir": str(ctx.backup), "tools_dir": str(ctx.tools), "size": ctx.size, "command": "plan", "acquire_only": True}
    return argparse.Namespace(**(vals | overrides))
def _verified_replays(rows, fomod):
    classified = {x["name"].casefold(): x for x in (fomod or {}).get("classifications", [])}
    good, missing = {}, {}
    for row in rows:
        if row.get("kind") not in ARCHIVE_KINDS: continue
        r = (item := classified.get(name := row["name"].casefold(), {})).get("replay")
        ok = (item.get("classification") in ("FOMOD_COVERED", "NON_FOMOD_VERIFIED") and item.get("archive_sha256_verified") is True and item.get("replay_verified") is True and isinstance(r, dict) and all(isinstance(r.get(k), dict) for k in ("output_plugins", "output_skse_dlls", "output_skse_inis")) and isinstance(r.get("output_mcm_presets"), list) and isinstance(r.get("output_files"), int) and r["output_files"] > 0 and isinstance(r.get("output_path_size_sha256"), str))
        if ok:
            plugins = r["output_plugins"]
            ok = (len({str(k).casefold() for k in plugins}) == len(plugins) and all(isinstance(k, str) and k.lower().endswith(_PLUG_EXTS) and isinstance(ms, list) and all(isinstance(m, str) and m for m in ms) for k, ms in plugins.items()))
        if ok: good[name] = r
        else: missing[name] = "archive replay/byte attestations missing" if not item.get("replay_verified") or not r else "archive replay output attestations incomplete"
    return good, missing
def master_audit(ctx, rows, size, *, fomod=None):
    import modops_requirements as req
    base_game, live, observed_by_mod = {n.casefold() for n in modops.BASE_MASTERS}, req._installed_master_index(ctx, rows, size), {}
    for provs in live.values():
        for entry, path in provs: observed_by_mod.setdefault(entry["name"].casefold(), []).append(path.name)
    verified, unattested = _verified_replays(rows, fomod)
    fresh_manifest, unresolved, unverified_consumers, missing_headers, unverified_generated, providers = [], [], [], [], [], {}
    for row in rows:
        replay = verified.get(row["name"].casefold())
        if replay is not None:
            disabled = req._disabled_plugin_names(row)
            for plugin in replay["output_plugins"]:
                if plugin.casefold() not in disabled: providers.setdefault(plugin.casefold(), []).append(row["name"])
    fclass = {x["name"].casefold(): x.get("classification") for x in (fomod or {}).get("classifications", [])}
    for row in rows:
        name, kind, key = row["name"], row.get("kind"), row["name"].casefold()
        replay, disabled = verified.get(key), req._disabled_plugin_names(row)
        obs = sorted(set(observed_by_mod.get(key, [])), key=str.casefold)
        declared = sorted({str(p) for p in row.get("plugins") or [] if str(p).casefold() not in disabled}, key=str.casefold)
        actual = sorted((p for p in (replay or {}).get("output_plugins", {}) if p.casefold() not in disabled), key=str.casefold)
        source = "downloaded" if kind in ARCHIVE_KINDS else "owner-local-absent" if kind in ("local", "translation") else "generated-unverified" if kind == "generated" else "unsupported-source"
        fresh_manifest.append({"name": name, "kind": kind, "fresh_source": source, "fomod_selection_proven": replay is not None, "fomod_classification": fclass.get(key), "declared_plugins": declared,
            "live_observed_plugins": obs, "fresh_replayed_plugins": actual, "replay_attestation": unattested.get(key), "fresh_eligible": source == "downloaded"})
        if source == "downloaded":
            proved = {x.casefold() for x in actual}
            for p in declared:
                if p.casefold() not in proved:
                    missing_headers.append({"mod": name, "plugin": p, "reason": "declared plugin absent from verified replay TES4 output" if replay else "declared plugin lacks fresh replay TES4 attestation"})
            if replay is None:
                unverified_consumers.extend({"mod": name, "plugin": p, "reason": "fresh archive consumer output unverified: " + unattested[key]} for p in (declared or obs or ["<unattested output>"]))
        elif source == "generated-unverified" and (declared or obs):
            unverified_generated.append({"mod": name, "plugins": sorted(set(declared + obs), key=str.casefold), "reason": "no static proof generator produces these plugins on fresh machine"})
    checked, plugins, extra_game = 0, 0, set()
    for row in rows:
        replay = verified.get(row["name"].casefold()) if row.get("kind") in ARCHIVE_KINDS else None
        if replay is None: continue
        disabled = req._disabled_plugin_names(row)
        for plugin, masters in replay["output_plugins"].items():
            if plugin.casefold() in disabled: continue
            plugins += 1
            for master in masters:
                checked += 1
                mkey = master.casefold()
                if mkey in base_game or providers.get(mkey): continue
                other_providers = []
                for cand, _ in live.get(mkey, ()):
                    ckind = cand.get("kind")
                    why = ("owner-local/non-downloadable source" if ckind not in ARCHIVE_KINDS else "archive output not verified" if cand["name"].casefold() not in verified else "live plugin absent from verified replay output")
                    hint = {"name": cand["name"], "kind": ckind, "reason": why}
                    if hint not in other_providers: other_providers.append(hint)
                decl_provs = [p for p in rows if p.get("kind") in ARCHIVE_KINDS and mkey not in req._disabled_plugin_names(p) and mkey in {str(v).casefold() for v in p.get("plugins") or []}]
                if req._game_master_present(ctx, master): extra_game.add(master)
                only_owner = other_providers and all(p["kind"] in ("local", "translation") for p in other_providers)
                reason = ("master supplied only by owner-local/translation entries" if only_owner else "candidate provider not reproducible from verified fresh archives" if other_providers else "master declared only, with no verified fresh provider" if decl_provs else "master absent from the fresh install")
                unresolved.append({"mod": row["name"], "plugin": plugin, "master": master, "reason": reason, "observed_nonfresh_providers": other_providers, "declared_download_providers": [p["name"] for p in decl_provs]})
    return {"fresh_manifest": fresh_manifest, "fresh_downloadable_entries": sum(x["fresh_eligible"] for x in fresh_manifest), "absent_owner_local_entries": [x["name"] for x in fresh_manifest if x["fresh_source"] == "owner-local-absent"], "deployed_plugins": plugins, "fresh_replayed_plugins": plugins, "masters_checked": checked, "unresolved": unresolved, "unverified_consumers": unverified_consumers, "generated_unverified": unverified_generated, "generated_regenerate": unverified_generated, "loose_game_data_masters": sorted(extra_game, key=str.casefold), "declared_not_deployed": missing_headers, "ok": not (unresolved or missing_headers or unverified_consumers or unverified_generated or extra_game)}
def _fresh_replay_order(rows):
    from modops_conflicts import priority_order
    choices = sorted((r for r in rows if r.get("kind") in ARCHIVE_KINDS), key=lambda r: (r.get("priority", 0), r["name"].casefold()))
    try: return priority_order([r["name"] for r in choices], choices)[0], None
    except ValueError as exc: return [], f"fresh catalogue priority constraints invalid: {exc}"
def prompt_audit(ctx, rows, presets, *, fomod=None):
    live_order, (fresh_order, order_error) = mod_order(ctx, rows), _fresh_replay_order(rows)
    replays, unverified = _verified_replays(rows, fomod)
    if order_error: unverified["<fresh-order>"] = order_error
    ini_winners, dlls, dll_hashes, mcm_files = {}, [], [], set()
    for name in fresh_order:
        key = name.casefold()
        replay = replays.get(key)
        if replay is None: continue
        try:
            decoded, binary = {}, []
            for rel, w in replay["output_skse_inis"].items():
                if not (isinstance(rel, str) and rel.startswith("skse/plugins/") and rel.endswith(".ini") and isinstance(w, dict)):
                    raise ValueError("invalid replay INI path/attestation")
                raw = base64.b64decode(w["bytes_b64"], validate=True)
                if sha256_bytes(raw) != w["sha256"]: raise ValueError("replay INI byte digest mismatch")
                decoded[rel] = raw
            for rel, digest in replay["output_skse_dlls"].items():
                if not (isinstance(rel, str) and rel.startswith("skse/plugins/") and rel.endswith(".dll") and isinstance(digest, str) and _SHA256_RE.fullmatch(digest)):
                    raise ValueError("invalid replay SKSE DLL attestation")
                binary.append((rel, digest))
            presets_seen = replay["output_mcm_presets"]
            if not all(isinstance(p, str) and p.casefold().startswith("mcm/config/") and p.casefold().endswith("/settings.ini") for p in presets_seen):
                raise ValueError("invalid replay MCM file attestation")
        except (ValueError, TypeError, KeyError, AttributeError) as exc:
            unverified[key] = f"unusable fresh DLL/INI/MCM replay bytes: {exc}"
            continue
        ini_winners.update({rel: (name, raw) for rel, raw in decoded.items()})
        dlls.extend(f"{name}: {rel.rsplit('/', 1)[-1]}" for rel, _ in binary)
        dll_hashes.extend({"mod": name, "path": rel, "sha256": sha} for rel, sha in binary)
        mcm_files.update(p.casefold() for p in presets_seen)
    uncertain, results = bool(unverified), []
    for prompt in KNOWN_FIRST_RUN_PROMPTS:
        kind = prompt["kind"]
        item = {"id": prompt["id"], "kind": kind, "handler": prompt["handler"]}
        if kind in ("mod_ini_asked_flag", "mod_ini_banner"):
            trigger = (prompt.get("trigger_file") or prompt["ini"]).casefold()
            fresh_trig = any(d["path"] == trigger for d in dll_hashes) if trigger.endswith(".dll") else trigger in ini_winners
            lw, w = winning_file(ctx, live_order, prompt["ini"]), ini_winners.get(prompt["ini"].casefold())
            fv = w and _ini_value_bytes(w[1], prompt["section"], prompt["key"])
            item.update(applies=fresh_trig or uncertain, fresh_trigger_verified=not uncertain, winner=lw and lw[0], value=lw and _ini_value(lw[1], prompt["section"], prompt["key"]), fresh_winner=w and w[0], fresh_value=fv)
            if kind == "mod_ini_asked_flag":
                eff = fv if fv is not None else "true"
                item.update(effective_value=eff, fresh_effective_value=eff, resolution="go-tune-seeds-missing-key" if fv is None else "persisted-fresh-INI-value", handled=not uncertain and (not fresh_trig or eff.casefold() == prompt["wanted"]))
                if not item["handled"]: item["reason"] = "fresh replay coverage incomplete" if uncertain else "NGIO false asked flag survives normal go tune"
            else:
                item.update(resolution="fresh-downloadable-INI-value", handled=not uncertain and (not fresh_trig or (fv is not None and fv.casefold() == prompt["wanted"])))
                if not item["handled"]: item["reason"] = "fresh replay coverage incomplete" if uncertain else "no verified safe value in fresh downloadable INI"
        elif kind == "game_message_box":
            data = Path(ctx.game) / "Data" if ctx.game else None
            item.update(applies=True, live_present=bool(data and _child(data, prompt["trigger_plugin"])), resolution="VERIFY-only QA marker", handled=False, reason="base-game Survival prompt has no GO/PLAY suppression")
        elif kind == "skse_message_box":
            item.update(applies=bool(dlls) or uncertain, dll_evidence=sorted(dlls, key=str.casefold), dll_hash_evidence=dll_hashes, resolution="detector-aborts-only", handled=not dlls and not uncertain)
            if not item["handled"]: item["reason"] = "SKSE DLL startup modal has no unattended resolution" if dlls else "unattested archives may deploy SKSE DLLs"
        elif kind == "mcm_first_run":
            req_p = list((presets.get("__policy__", {}) if isinstance(presets, dict) else {}).get("required", []))
            missing = [p for p in req_p if f"mcm/config/{p}/settings.ini".casefold() not in mcm_files]
            gen = any(r["name"].casefold() == "modops - mcm presets" for r in rows)
            item.update(applies=bool(req_p), required_presets=req_p, providers_missing=missing, generator_selected=gen, resolution="normal GO calls modops_mcm.apply before launch", handled=not req_p or (gen and not missing and not uncertain))
            if req_p and not item["handled"]:
                item["reason"] = "missing verified replay preset providers: " + ", ".join(missing) if missing else "fresh archive replay incomplete or MCM generator absent"
        results.append(item)
    unregistered = []
    for rel, (name, raw) in sorted(ini_winners.items()):
        for line in raw.decode("utf-8-sig", errors="replace").splitlines():
            if "=" in line and not line.lstrip().startswith((";", "#")):
                key = line.split("=", 1)[0].strip()
                if FIRST_RUN_KEY.search(key) and not FIRST_RUN_IGNORED.search(key) and (rel, key.casefold()) not in KNOWN_KEYS:
                    unregistered.append(f"{name}: {rel.rsplit('/', 1)[-1]} {key}")
    return {"prompts": results, "unregistered_keys": sorted(set(unregistered)), "unverified_sources": [{"mod": n, "reason": r} for n, r in sorted(unverified.items())], "fresh_order": fresh_order, "fresh_order_error": order_error, "evidence_source": "exact-sha-pinned-offline-replay", "ok": not uncertain and all(p["handled"] for p in results) and not unregistered}
def requirement_audit(ctx, catalogue, rows, size, *, nexus_audit=None):
    selected, filtered, missing = {r["name"].casefold() for r in rows}, [], []
    for row in cumulative_rows(catalogue, size):
        if row["name"].casefold() in selected: continue
        absent = [(f, str(t)) for f in ("requires", "patch_for") for t in row.get(f, ()) if str(t).casefold() not in selected]
        if absent: missing.extend({"mod": row["name"], "field": f, "target": t} for f, t in absent)
        else: filtered.append({"mod": row["name"], "reason": "runtime or keep_disabled filter (intentional)"})
    if nexus_audit is None: from modops_requirements import audit as nexus_audit
    nexus = {"offline": True}
    try: _, report = nexus_audit(ctx, offline=True, persist=False)
    except Exception as exc: nexus["error"] = _err(exc)
    else:
        parents = report.get("parents", [])
        nexus.update(summary=report.get("summary", {}), audited_utc=report.get("audited_utc"), cached=report.get("cached"), blocked=sorted(p["name"] for p in parents if p.get("state") == "BLOCKED"), unverified=sorted(p["name"] for p in parents if p.get("state") == "REQUIREMENTS_UNVERIFIED_THIS_RUN"), auto_added=sorted(str(i.get("name")) for i in report.get("auto_added", [])), keep_last_good=sorted(p["name"] for p in parents if p.get("action") == "KEEP_LAST_GOOD"), review=[{"mod": p["name"], "reasons": sorted({str(r.get("reason")) for r in p.get("requirements", []) if r.get("state") == "REVIEW"})} for p in parents if p.get("state") == "REVIEW"])
    ok = not missing and "error" not in nexus and not any(nexus[k] for k in ("blocked", "unverified", "auto_added", "keep_last_good"))
    return {"ok": ok, "catalogue_missing": missing, "filtered": filtered, "nexus": nexus}
def _reviewed_overlaps(rules):
    items = rules.get("exclusive_reviewed", []) if isinstance(rules, dict) else []
    return {(str(i["name"]).casefold(), str(i["group"])): str(i["reason"]).strip() for i in items if isinstance(i, dict) and i.get("name") and i.get("group") and str(i.get("reason") or "").strip()}
def duplicate_audit(rules, catalogue, rows, size):
    import modops_add
    from modops_size import tier_of
    chosen = list(rows)
    hard = [{"group": g, "reason": r, "mods": n} for g, r, n in modops_add.exclusive_conflicts(rules, chosen)]
    policy, view, reviewed, baseline, new, acknowledged = size_policy(catalogue), {"entries": chosen}, _reviewed_overlaps(rules), [], [], []
    for row in chosen:
        group, others = modops_add._exclusive(view, rules, row.get("modid"), name=str(row.get("name", "")), category=str(row.get("category", "")))
        if group is None: continue
        tier = tier_of(row, policy)
        item = {"mod": row["name"], "tier": tier, "group": group, "with": others}
        if size == SMOKE or tier <= VERIFIED_MAX: baseline.append(item)
        elif (row["name"].casefold(), group) in reviewed: acknowledged.append(dict(item, reviewed=reviewed[(row["name"].casefold(), group)]))
        else: new.append(item)
    return {"ok": not hard and not new, "hard_conflicts": hard, "overlaps_above_verified": new, "overlaps_reviewed": acknowledged, "baseline_overlaps": baseline}
def _skse_dlls(folder):
    plugins, other = [], 0
    for p in folder.rglob("*"):
        if p.suffix.casefold() == ".dll" and p.is_file():
            parts = p.relative_to(folder).parts
            if len(parts) == 3 and parts[0].casefold() == "skse" and parts[1].casefold() == "plugins": plugins.append(p)
            else: other += 1
    return plugins, other
def _is_skse_member(member):
    parts = member.split("/")
    return len(parts) >= 3 and parts[-1].endswith(".dll") and parts[-2] == "plugins" and parts[-3] == "skse"
def _extract_dlls(archive, seven_zip, dest):
    if archive.suffix.casefold() == ".zip":
        try:
            with zipfile.ZipFile(archive) as src:
                for idx, info in enumerate(src.infolist()):
                    name = info.filename.replace("\\", "/")
                    if info.is_dir() or not name.casefold().endswith(".dll"): continue
                    parts = [p for p in name.split("/") if p not in ("", ".")]
                    if not parts or ".." in parts or ":" in name: return False
                    target = dest.joinpath(str(idx), *parts)
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with src.open(info) as data, target.open("wb") as out: shutil.copyfileobj(data, out)
            return True
        except (OSError, zipfile.BadZipFile, NotImplementedError): return False
    if seven_zip is None: return False
    try: return run_hidden([str(seven_zip), "x", "-y", "-p", "-bd", f"-o{dest}", "-ir!*.dll", "--", str(archive)], timeout=600).returncode == 0
    except (OSError, Exception): return False
def _archive_providers(ctx, row, seven_zip, scratch, parser):
    archive = _archive_for(ctx, row)
    if archive is None: return [], 0, "no local archive"
    members = archive_members(archive, seven_zip)
    if members is None: return [], 0, f"archive listing unreadable: {archive.name}"
    dlls = [m for m in members if m.endswith(".dll")]
    plugin_names = {m.rsplit("/", 1)[-1] for m in dlls if _is_skse_member(m)}
    other = len(dlls) - sum(_is_skse_member(m) for m in dlls)
    if not plugin_names: return [], other, None
    dest = Path(tempfile.mkdtemp(prefix="dll-", dir=scratch))
    if not _extract_dlls(archive, seven_zip, dest): return [], other, f"archive DLLs not extractable: {archive.name}"
    found = {}
    for p in dest.rglob("*"):
        if p.is_file() and _is_skse_member(p.relative_to(dest).as_posix().casefold()): found.setdefault(p.name.casefold(), []).append(p)
    if set(found) != plugin_names: return [], other, f"archive DLLs not extractable: {archive.name}"
    providers = []
    for key in sorted(found):
        infos = [(p, _dll_status(parser, p)) for p in sorted(found[key])]
        if len({info["status"] in ("HEADER_OK", "NON_PLUGIN") for _, info in infos}) > 1:
            return [], other, f"{found[key][0].name}: {len(infos)} variants disagree; the installer choice decides"
        providers.append((found[key][0].name, *infos[0]))
    return providers, other, None
def _dll_status(parser, path):
    info = parser(path)
    st = info.get("status", "UNKNOWN")
    if st == "UNKNOWN" and info.get("skse_exports_absent"): st = "NON_PLUGIN"
    return {"status": st, "reason": info.get("reason", st)}
def go_mod_order(ctx, rows):
    from modops_conflicts import priority_order
    from modops_first_run import MOD_NAME as first_run
    highest = [n for n in modops.sort_mods(rows) if n.casefold() != first_run.casefold()]
    folder = Path(ctx.mo2) / "mods" / first_run
    if folder.is_dir() and not folder.is_symlink(): highest.insert(0, first_run)
    return priority_order(reversed(highest), rows)[0]
def dll_audit(ctx, catalogue, rows, *, parser=None, seven_zip=None):
    from modops_stability import RUNTIME, parse_skse_version
    parser = parser or (lambda p: parse_skse_version(p, runtime=RUNTIME))
    try: order, order_error = go_mod_order(ctx, rows), None
    except (modops.ModopsError, ValueError) as exc: order, order_error = [], f"go mod order unavailable: {exc}"
    rank, providers, uninspected, no_receipt, from_archive, other, installed = {n.casefold(): i for i, n in enumerate(order)}, {}, [], [], [], 0, []
    with tempfile.TemporaryDirectory(prefix="modops-audit-dll-") as scratch:
        for row in rows:
            name, kind, folder = row["name"], row.get("kind"), Path(ctx.mo2) / "mods" / row["name"]
            if kind == "generated": continue
            if kind in ARCHIVE_KINDS and (not folder.is_dir() or modops.requires_install(ctx, row)):
                why = "not installed" if not folder.is_dir() else "go would reinstall this row"
                found, extra, reason = _archive_providers(ctx, row, seven_zip, scratch, parser)
                other += extra
                if reason is not None: uninspected.append({"mod": name, "reason": f"{why}; {reason}"})
                else:
                    from_archive.append({"mod": name, "reason": why, "skse_dlls": len(found)})
                    for dll, path, info in found: providers.setdefault(dll.casefold(), []).append((name, path, info))
                continue
            if not folder.is_dir(): continue
            if kind in ARCHIVE_KINDS and not (folder / ".modops-install.json").is_file(): no_receipt.append(name)
            installed.append(name)
        from modops_first_run import MOD_NAME as first_run
        if (Path(ctx.mo2) / "mods" / first_run).is_dir(): installed.append(first_run)
        for name in installed + ["<overwrite>"]:
            folder = Path(ctx.mo2) / ("overwrite" if name == "<overwrite>" else f"mods/{name}")
            if folder.is_dir():
                dlls, extra = _skse_dlls(folder)
                other += extra
                for p in dlls: providers.setdefault(p.name.casefold(), []).append((name, p, None))
        installed_order, winners, shadowed, failures = [n for n in order if n in set(installed)], [], [], []
        for key in sorted(providers):
            found = providers[key]
            if order_error is not None: checked = found
            else:
                pick = winning_file(ctx, installed_order, "SKSE/Plugins/" + found[0][1].name)
                pool = [i for i in found if i[2] is not None] + ([next(i for i in found if i[0] == pick[0])] if pick else [])
                checked = found if not pool else [pool[-1]] if pick and pick[0] == "<overwrite>" else [max(pool, key=lambda i: rank.get(i[0].casefold(), -1))]
            shadowed.extend({"dll": path.name, "mod": n} for n, path, _ in found if all(n != pk for pk, _, _ in checked))
            for n, path, info in checked:
                info = info or _dll_status(parser, path)
                rec = {"dll": path.name, "mod": n, "status": info["status"], "reason": info["reason"]}
                winners.append(rec)
                if info["status"] not in ("HEADER_OK", "NON_PLUGIN"): failures.append(rec)
    sel, sel_ids = {r["name"].casefold() for r in rows}, {r.get("modid") for r in rows if type(r.get("modid")) is int}
    unsupported = [{"name": i.get("name"), "modid": i.get("modid"), "reason": i.get("reason", "")} for i in catalogue.get("runtime_unsupported", []) if isinstance(i, dict) and (str(i.get("name", "")).casefold() in sel or (type(i.get("modid")) is int and i["modid"] in sel_ids))]
    return {"ok": not failures and not uninspected and not unsupported and order_error is None, "runtime": ".".join(map(str, RUNTIME)), "order_error": order_error, "winners_checked": len(winners), "failures": failures, "uninspected": uninspected, "inspected_from_archive": from_archive, "runtime_unsupported_selected": unsupported, "shadowed": shadowed, "other_dlls": other, "inspected_without_receipt": no_receipt, "status_counts": {s: sum(r["status"] == s for r in winners) for s in sorted({r["status"] for r in winners})}}
def _prompt_keys(p):
    keys = {f"mcm_missing:{m}" for m in p.get("providers_missing", ())} | {f"skse_dll:{d}" for d in p.get("dll_evidence", ())}
    if p.get("generator_selected") is False: keys.add("prompt:mcm-first-run|no-generator")
    return keys or {f"prompt:{p['id']}|{p.get('reason', '')}|{p.get('fresh_winner')}|{p.get('fresh_value')}"}
def finding_keys(name, section):
    if name == "fomod":
        why = {c["name"]: f"{c.get('classification')}|{c.get('reason')}" for c in section["classifications"]}
        return ({f"uncovered:{n}|{why.get(n)}" for n in section["uncovered"]} | {f"unmatched_pin:{n}|{x}" for n, xs in section["unmatched_pins"].items() for x in xs} | {f"unmatched_preference:{n}|{x}" for n, xs in section["unmatched_preferences"].items() for x in xs} | {f"orphan_pin:{k}" for k in section["orphan_pins"]} | {f"orphan_preference:{g}" for g in section["orphan_preferences"]})
    if name == "masters":
        return ({f"unresolved:{x['mod']}|{x['plugin']}|{x['master']}|{x['reason']}" for x in section["unresolved"]} | {f"declared:{x['mod']}|{x['plugin']}" for x in section["declared_not_deployed"]} | {f"consumer:{x['mod']}|{x['plugin']}|{x['reason']}" for x in section["unverified_consumers"]} | {f"generated:{x['mod']}" for x in section["generated_unverified"]} | {f"game_master:{m}" for m in section["loose_game_data_masters"]})
    return ({f"unverified:{x['mod']}|{x['reason']}" for x in section["unverified_sources"]} | {k for p in section["prompts"] if not p["handled"] for k in _prompt_keys(p)} | {f"unregistered:{k}" for k in section["unregistered_keys"]})
def apply_baseline(sections, baseline):
    for name in BASELINED:
        sec = sections[name]
        keys = finding_keys(name, sec)
        new = sorted(keys - set(baseline.get(name, ())))
        sec["new_findings"], sec["ok"] = new, sec["ok"] or (bool(keys) and not new)
def static_audit(ctx, *, seven_zip=None, inspect_archives=True, presets=None, nexus_audit=None, dll_parser=None, baseline=None):
    ctx.acquire_only = True
    catalogue = modops.load_json(ctx.catalogue)
    policy, size, rows = size_policy(catalogue), selected_size(ctx, catalogue), go_selected_rows(ctx)
    presets = (_read_json(modops.ROOT / "config" / "mcm-presets.json") or {}) if presets is None else presets
    seven_zip = find_7zip(ctx) if seven_zip is None and inspect_archives else seven_zip
    fomod = fomod_audit(ctx, rows, ctx.rules, seven_zip=seven_zip, inspect_archives=inspect_archives)
    sections = {"fomod": fomod, "slots": slot_audit(catalogue, ctx, size), "masters": master_audit(ctx, rows, size, fomod=fomod), "first_run": prompt_audit(ctx, rows, presets, fomod=fomod), "requirements": requirement_audit(ctx, catalogue, rows, size, nexus_audit=nexus_audit), "duplicates": duplicate_audit(ctx.rules, catalogue, rows, size), "dlls": dll_audit(ctx, catalogue, rows, parser=dll_parser, seven_zip=seven_zip)}
    if baseline is None:
        baseline = _read_json(modops.ROOT / "config" / "static-audit-baseline.json") or {} if os.path.realpath(ctx.catalogue) == os.path.realpath(modops.ROOT / "config" / "modlist-catalog.json") else {}
    apply_baseline(sections, baseline)
    top = effective_verified_max()
    higher = [{"size": n, "label": "UNVERIFIED"} for n in range(top + policy["size_unit"], policy["size_max"] + 1, policy["size_unit"])]
    ok, label = all(s["ok"] for s in sections.values()), size_label(size)
    return {"schema": SCHEMA, "size": "smoke" if size == SMOKE else size, "size_label": label, "verified_max": top, "entries": len(rows), "evidence_mo2": str(ctx.mo2), "owner_local_entries": sum(r.get("kind") in ("local", "translation") for r in rows), "result": ("PASS" if ok else "FAIL") if label != "UNVERIFIED" else ("UNVERIFIED" if ok else "FAIL"), "sections": sections, "higher_tiers": higher}
def print_summary(report):
    s = report["sections"]
    f, slots, m, p, r, d, dll = s["fomod"], s["slots"], s["masters"], s["first_run"], s["requirements"], s["duplicates"], s["dlls"]
    print(f"[audit] size {report['size']} {report['size_label']}: {report['entries']} entries")
    print(f"[audit] FOMOD coverage {f['covered']}/{f['fomod_archives']} ({f['coverage_percent']}%): pin {f['by_rule']['pin']}, preference {f['by_rule']['preference']}, resolver {f['by_rule']['resolver']}; orphan pins {len(f['orphan_pins'])}; unclassified {len(f['unknown'])}; verified non-FOMOD {f['non_fomod_verified']}/{f['archive_entries']}")
    for line in [f"[audit] UNKNOWN archive: {i['name']} [{i['key']}]: {i['reason']}" for i in f["unknown"]] + [f"[audit] FOMOD uncovered: {i['name']}: {i['reason']}" for i in f["items"] if not i["covered"]]: print(line)
    for label, srows in (("fresh", slots["fresh"]), ("installed", slots["installed"])):
        for row in srows: print(f"[audit] slots {label} {row['size']}: full {row['full']}/{row['full_limit']}, light {row['light']}/{row['light_limit']}" + (" OVER_CAPACITY" if row["over"] else ""))
    print(f"[audit] masters: {m['masters_checked']} checked in {m['deployed_plugins']} plugins; fresh unresolved {len(m['unresolved'])}; unverified source choices {len(m['unverified_consumers'])}; no header evidence {len(m['declared_not_deployed'])}; generated {len(m['generated_unverified'])}")
    print(f"[audit] fresh sources: downloaded {m['fresh_downloadable_entries']}; owner-local absent {len(m['absent_owner_local_entries'])}")
    for line in ([f"[audit] unresolved master: {x['mod']} {x['plugin']} -> {x['master']}: {x['reason']}" for x in m["unresolved"]] + [f"[audit] missing header proof: {x['mod']} {x['plugin']}" for x in m["declared_not_deployed"]] + [f"[audit] generated output not proven: {x['mod']}" for x in m["generated_unverified"]]): print(line)
    for pr in p["prompts"]: print(f"[audit] first-run {pr['id']}: {'handled' if pr['handled'] else 'UNHANDLED'}{'' if pr.get('applies', True) else ' (not present)'}" + (f": {pr.get('reason', '')}" if not pr["handled"] else ""))
    for key in p["unregistered_keys"]: print("[audit] unregistered first-run key: " + key)
    nx = r["nexus"]
    print(f"[audit] requirements: catalogue links missing {len(r['catalogue_missing'])}; " + (f"nexus audit ERROR {nx['error']}" if "error" in nx else f"nexus blocked {len(nx['blocked'])}, unverified {len(nx['unverified'])}, auto-added {len(nx['auto_added'])}, review {len(nx['review'])}"))
    for line in [f"[audit] requirement missing: {x['mod']} {x['field']} -> {x['target']}" for x in r["catalogue_missing"]] + ["[audit] requirement not closed: " + n for n in nx.get("blocked", []) + nx.get("unverified", []) + nx.get("auto_added", []) + nx.get("keep_last_good", [])]: print(line)
    print(f"[audit] duplicates: hard {len(d['hard_conflicts'])}; above {report['verified_max']} {len(d['overlaps_above_verified'])}; reviewed {len(d['overlaps_reviewed'])}; baseline {len(d['baseline_overlaps'])}")
    for line in [f"[audit] exclusive {x['group']}: " + ", ".join(x["mods"]) for x in d["hard_conflicts"]] + [f"[audit] duplicate function {x['group']}: {x['mod']} with " + ", ".join(x["with"]) for x in d["overlaps_above_verified"]]: print(line)
    print(f"[audit] SKSE DLLs {dll['runtime']}: {dll['winners_checked']} winners, failed {len(dll['failures'])}, from archives {len(dll['inspected_from_archive'])}, uninspected {len(dll['uninspected'])}, unsupported selected {len(dll['runtime_unsupported_selected'])}")
    for line in ([f"[audit] DLL {x['status']}: {x['mod']} {x['dll']}: {x['reason']}" for x in dll["failures"]] + [f"[audit] DLL uninspected: {x['mod']}: {x['reason']}" for x in dll["uninspected"]] + [f"[audit] runtime unsupported selected: {x['name']}" for x in dll["runtime_unsupported_selected"]]): print(line)
    print(f"[audit] tiers above {report['verified_max']}: UNVERIFIED")
    print(f"[audit] result {report['result']}")
CLOSURE_SCHEMA = "modops.network-closure-report.v1"
NET_CALLS = {"urlopen", "Request", "HTTPConnection", "HTTPSConnection"}
URL_RE = re.compile(r"https?://[^\s\"'<>{}]+")
HEX64 = re.compile(r"[0-9a-fA-F]{64}")
OPEN = {"STATIC_UNLISTED", "STATIC_OWNER_PAGE", "DYNAMIC_UNGUARDED", "MISSING_PIN",
    "INVALID_PIN", "PENDING_OWNER_PIN", "NET_IMPORT_OUTSIDE_GATEWAY", "NET_SHELL_OUTSIDE_GATEWAY"}
NET_MODULES = ("urllib.request", "http.client", "socket")
GATEWAY = "modops_net"
SHELL_RE = re.compile("(?i)" + "|".join((r"\bcu" + r"rl(\.exe)?\b", "invoke-" + "webrequest", "invoke-" + "restmethod", r"\bi" + r"wr\b")))
def load_closure(path):
    data = read_json(path)
    if data.get("schema") != "modops.network-closure.v1": raise ValueError("network-closure.json: wrong schema")
    return data
def host_status(host, closure):
    host = (host or "").casefold().strip("[]")
    if host in closure["hosts"] or any(map(host.endswith, closure["nexus_cdn_suffixes"])): return "STATIC_ALLOWED"
    return "STATIC_OWNER_PAGE" if host in closure["owner_page_hosts"] else "STATIC_UNLISTED"
def url_host(text):
    try: return urlsplit(text).hostname if URL_RE.match(text) else None
    except ValueError: return None
def literal(node, consts):
    if isinstance(node, ast.Constant) and isinstance(node.value, str): return node.value
    if isinstance(node, ast.Name): return consts.get(node.id)
    if isinstance(node, ast.JoinedStr) and node.values: return literal(node.values[0], consts)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add): return literal(node.left, consts)
    return None
def module_consts(tree):
    out = {}
    for node in (n for n in tree.body if isinstance(n, ast.Assign)):
        t, v = node.targets[0], node.value
        tup = isinstance(t, ast.Tuple) and isinstance(v, ast.Tuple)
        out.update({a.id: b.value for a, b in (zip(t.elts, v.elts) if tup else [(t, v)])
            if isinstance(a, ast.Name) and isinstance(b, ast.Constant)
            and isinstance(b.value, str)})
    return out
def call_name(node):
    f = node.func
    return f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", None)
def _reads(node, mods): return {n.id for n in ast.walk(node) if isinstance(n, ast.Name)} - mods
def guarded(scope, consts, closure, arg, mods=frozenset()):
    names = _reads(arg, mods)
    for node in ast.walk(scope):
        if (isinstance(node, ast.Call) and call_name(node) == "startswith" and node.args
            and isinstance(node.func, ast.Attribute) and _reads(node.func.value, mods) & names):
            if host_status(url_host(literal(node.args[0], consts) or ""),
                closure) == "STATIC_ALLOWED":
                return True
        if isinstance(node, ast.Compare):
            sides = [node.left, *node.comparators]
            vals = [v for s in sides for v in getattr(s, "elts", [s])]
            if any(_reads(s, mods) & names for s in sides) and any(
                isinstance(v, ast.Constant) and v.value in closure["hosts"] for v in vals):
                return True
    return False
def net_imports(rel, tree):
    rows = []
    for node in ast.walk(tree):
        names = [a.name for a in node.names] if isinstance(node, ast.Import) else []
        if isinstance(node, ast.ImportFrom) and not node.level: names = [f"{node.module}.{a.name}" for a in node.names] + [node.module or ""]
        hit = sorted(set(names) & set(NET_MODULES))
        status = "NET_IMPORT_OUTSIDE_GATEWAY"
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            hit = ["shell"] if SHELL_RE.search(node.value) else []
            status = "NET_SHELL_OUTSIDE_GATEWAY"
        rows += [{"file": rel, "line": node.lineno, "module": m, "status": status} for m in hit]
    return rows
def scan_source(rel, text, closure):
    tree = ast.parse(text, filename=rel)
    gateway = Path(rel).stem in (GATEWAY, GATEWAY + "_slice")
    consts, parents = module_consts(tree), {}
    mods = {(a.asname or a.name).split(".")[0] for n in ast.walk(tree)
        if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names}
    for node in ast.walk(tree):
        for child in ast.iter_child_nodes(node): parents[child] = node
    req_names = {t.id for n in ast.walk(tree) if isinstance(n, ast.Assign) and isinstance(
        n.value, ast.Call) and call_name(n.value) == "Request" for t in n.targets
        if isinstance(t, ast.Name)}
    sites, literals = [], []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            for url in URL_RE.findall(node.value):
                if host := url_host(url):
                    status = host_status(host, closure)
                    status = "OWNER_PAGE_LINK" if status == "STATIC_OWNER_PAGE" else status
                    literals.append({"file": rel, "line": node.lineno, "host": host,
                        "status": status})
        if gateway or not (isinstance(node, ast.Call) and call_name(node) in NET_CALLS
            and node.args):
            continue
        arg, name = node.args[0], call_name(node)
        if name == "urlopen" and (isinstance(arg, ast.Call) and call_name(arg) == "Request"
            or isinstance(arg, ast.Name) and arg.id in req_names):
            continue
        text_arg = literal(arg, consts)
        host = text_arg if name.endswith("Connection") else url_host(text_arg or "")
        scope = node
        while scope in parents and not isinstance(scope, (ast.FunctionDef, ast.AsyncFunctionDef)): scope = parents[scope]
        status = host_status(host, closure) if host else (
            "GUARDED" if guarded(scope, consts, closure, arg, mods) else "DYNAMIC_UNGUARDED")
        sites.append({"file": rel, "line": node.lineno, "call": name, "host": host,
            "status": status})
    return sites, literals, [] if gateway else net_imports(rel, tree)
def audit_pins(rel, data):
    rows = []
    def walk(obj, path, key, pending=False):
        if isinstance(obj, dict):
            for k, v in obj.items(): walk(v, f"{path}/{k}", k, obj.get("pin_status") == "OWNER_PIN_REQUIRED")
        elif isinstance(obj, list):
            for i, v in enumerate(obj): walk(v, f"{path}/{i}", key, pending)
        elif str(key).casefold().replace("-", "_").endswith("sha256"):
            value = str(obj or "")
            status = ("VALID" if HEX64.fullmatch(value) else "PENDING_OWNER_PIN"
                if "OWNER_PIN_REQUIRED" in value or (pending and not value) else
                "MISSING_PIN" if obj is None else "INVALID_PIN")
            rows.append({"file": rel, "pointer": path, "status": status})
    walk(data, "", "")
    return rows
def verify(tools_dir, config_dir, closure=None):
    tools_dir, config_dir = Path(tools_dir), Path(config_dir)
    closure = closure or load_closure(config_dir / "network-closure.json")
    sites, literals, pins, imports = [], [], [], []
    if not any(tools_dir.rglob("*.py")) or not any(config_dir.rglob("*.json")):
        raise FileNotFoundError(f"nothing to scan in {tools_dir} / {config_dir}")
    for py in sorted(tools_dir.rglob("*.py")):
        found = scan_source(py.relative_to(tools_dir.parent).as_posix(),
            py.read_text(encoding="utf-8-sig"), closure)
        sites, literals, imports = sites + found[0], literals + found[1], imports + found[2]
    for js in sorted(config_dir.rglob("*.json")):
        if js == config_dir / "network-closure.json": continue
        data = read_json(js)
        pins += audit_pins(js.relative_to(config_dir.parent).as_posix(), data)
    counts = Counter(row["status"] for row in sites + literals + pins + imports)
    hosts = sorted({r["host"] for r in sites + literals if r["host"]})
    open_rows = [r for r in sites + literals + imports if r["status"] in OPEN]
    open_rows += [r for r in pins if r["status"] != "VALID"]
    undocumented = sum(not remediate(r, closure) for r in open_rows)
    return {"schema": CLOSURE_SCHEMA, "verdict": "OPEN" if OPEN & set(counts) else "CLOSED",
        "counts": dict(sorted(counts.items())), "hosts_seen": hosts,
        "call_sites": sites, "open_literals": [r for r in literals if r["status"] in OPEN],
        "open_pins": [r for r in pins if r["status"] != "VALID"],
        "net_imports": imports, "undocumented_open": undocumented,
        "unresolved_hosts": closure["unresolved_hosts"]}
def remediate(row, closure):
    plan = closure.get("remediation") or {}
    what = row.get("pointer") or row.get("call") or row.get("module") or row.get("host")
    note = plan.get(f"{row['file']}#{what}")
    if not note and row["status"] != "DYNAMIC_UNGUARDED":
        note = plan.get(row["status"])
    if note: row["remediation"] = note
    return bool(note)
def _safe(fn, err=None):
    try: return fn()
    except Exception as exc: return {"status": "ERROR", "error": _err(exc)} if err is None else err
def _bsarch(ctx):
    from modops_build_pipeline import find_bsarch
    try: return {"status": "PINNED", "path": str(find_bsarch(ctx))}
    except (toolpins.ToolPinError, OSError) as exc: return {"status": "UNPINNED", "error": str(exc)[:300]}
def _mirrors(ctx):
    import modops_sources as src
    cat = _read_json(Path(ctx.catalogue)) or {}
    github = sum(1 for e in cat.get("entries") or () if e.get("kind") == "github")
    return {"direct_mirrors": len(src.load_direct_mirrors()), "native_github": github,
        "global_curated": len(src.load_global_sources().get("curated_entries", ()))}
def _past(v):  # epoch or ISO; a future time proves nothing
    with contextlib.suppress(ValueError, TypeError, OSError):
        t = v if isinstance(v, (int, float)) else dt.datetime.fromisoformat(v or "").timestamp()
        return t if 0 < t <= time.time() else None
CLEAN_RESULTS = ("VERIFY_PASS", "BOOT_ONLY_PASS", "PLAY_COMPLETE")
def _last_clean_run(ctx):
    prof, out = Path(ctx.profile_dir), []
    for name, key, ok in (("verify", "result", CLEAN_RESULTS), ("done", "status", ("DONE",))):
        doc = _read_json(f := prof / f"modops-{name}.json") or {}
        if t := _past(doc.get("last_clean_verify")): out.append(t)
        if doc.get(key) in ok:
            with contextlib.suppress(OSError): out.append(f.stat().st_mtime)
    return max(out, default=None)
def _dll_removed(ctx, dx, log):
    from modops_autodebug import SYSTEM_DLLS
    name = str(dx.get("module") or "").replace("/", "\\").rsplit("\\", 1)[-1].casefold()
    if dx.get("faulting") != "skse_plugin" or name in SYSTEM_DLLS or not enabled_mods(ctx.profile_dir): return False
    text = Path(log).read_text("utf-8", "replace").casefold()
    if name not in (text.partition("skse plugins")[2] or name): return False  # injected
    here = [p for _, r in _vfs_roots(ctx) for p in (r / "SKSE/Plugins").rglob("*.dll")]
    return name not in {p.name.casefold() for p in here + [*Path(ctx.game).glob("*.dll")]}
def _latest_crash(ctx):
    import modops_loggates as lg
    from modops_stability import latest_crash
    log = (latest_crash(ctx) or {}).get("log")
    dx = lg.diagnose_crash_log(log, since=_last_clean_run(ctx))
    if dx.get("status") == "DIAGNOSED" and not dx.get("stale") and _dll_removed(ctx, dx, log):
        dx["status"] = "RESOLVED_BY_CHANGE"
    return dx
REF_HANDLE_MAX = 800_000
HOLISTIC_BLOCKERS = ("KNOWN_CTD_DLL_WHEREABOUTS", "SMP_PHYSICS_DLL_MISSING", "SKIN_HEAD_BODY_MISMATCH", "PLAYER_NPC_OVERRIDE")
def _ready_to_play(rep):
    cap, ref, cht, crash, saves = rep["capacity"], rep["ref_handles"], rep["cht"], rep["crash"], rep["save_health"]
    spec = ref.get("spec_count")
    seen = {w for d in ((rep.get("holistic_qa") or {}).get("dimensions") or {}).values() for w in d.get("warnings") or ()}
    blockers = [code for code, bad in (
        ("OVER_CAPACITY", cap.get("over_capacity") is True),
        ("REF_HANDLES_OVER_800K", isinstance(spec, int) and spec >= REF_HANDLE_MAX),
        ("CHT_FINALSCAN_FAIL", cht.get("finalscan_ok") is False),
        ("CHT_ENGLISH_LEFT", (cht.get("english_left") or 0) > 0),
        ("SAVES_FAIL", saves.get("status") == "FAIL"),
        ("CHECK_ERROR", "ERROR" in (crash.get("status"), saves.get("status"))),
        ("FRESH_CRASH", crash.get("status") == "DIAGNOSED" and not crash.get("stale")),
        ("CHT_NOT_DONE", cht.get("done") not in (None, "DONE")), ("STALE_EVIDENCE", bool(rep.get("stale_evidence"))),
        *((c, c in seen) for c in HOLISTIC_BLOCKERS)) if bad]
    return {"ready": not blockers, "blockers": blockers}
EVIDENCE = {"capacity": ("over_capacity", bool), "refcount": ("spec_count", int),
    "done": ("status", str), "finalscan": ("ok", bool)}
def receipt_state_hash(mo2_root: Path, profile: str) -> str:
    prof, ini = Path(mo2_root) / "profiles" / profile, Path(mo2_root) / "ModOrganizer.ini"
    try:
        (prof / "plugins.txt").stat(), (prof / "modlist.txt").stat()  # both must exist
        text = ini.read_text("utf-8-sig") if ini.is_file() else ""
        game = re.search(r"(?m)^gamePath=(?:@ByteArray\()?(.+?)\)?\s*$", text)
        ctx = argparse.Namespace(game=game and Path(game[1]))
        base = {n.casefold() for n in modops.implicit_game_plugins(ctx)}
        plugs = [p for p in modops.active_plugins_list(prof) if p.casefold() not in base]
        return sha256_bytes(json.dumps([plugs, enabled_mods(prof)]).encode())
    except (OSError, ValueError): return ""
def _stale_evidence(prof):
    try:
        plug, act = (pt := prof / "plugins.txt").stat().st_mtime_ns, "\n*" in "\n" + pt.read_text(encoding="utf-8-sig", errors="replace")
        with contextlib.suppress(FileNotFoundError): plug = max(plug, (prof / "modlist.txt").stat().st_mtime_ns)
    except FileNotFoundError: plug, act = 0, True
    except OSError: return list(EVIDENCE)
    def stale(n, kt):
        try: st, d = (p := prof / f"modops-{n}.json").stat(), _read_json(p)
        except OSError: return act
        val = d.get(kt[0]) if isinstance(d, dict) else None
        ok = st.st_mode & 0o170000 == 0o100000 and isinstance(val, kt[1])
        ok = ok and not (kt[1] is int and isinstance(val, bool))
        if not ok or st.st_mtime_ns > time.time_ns() + 60_000_000_000: return True
        if st.st_mtime_ns >= plug: return False
        return not (h := d.get("state_hash")) or h != receipt_state_hash(prof.parents[1], prof.name)
    return [n for n, k in EVIDENCE.items() if stale(n, k)]
def _scale_ceiling(ctx, cap, ref, verified):
    import modops_size
    if callable(fn := getattr(modops_size, "scale_ceiling_report", None)): return _safe(lambda: fn(ctx))
    free = lambda lim, used: lim - used if isinstance(lim, int) and isinstance(used, int) else None
    return {"source": "headroom", "verified_max": verified,
        "full_free": free(cap["limit_full"], cap["full"]),
        "light_free": free(cap["limit_light"], cap["light"]),
        "ref_handles_free": free(ref.get("spec_threshold") or REF_HANDLE_MAX, ref.get("spec_count"))}
def run_doctor(ctx, *, os_audit=None):
    import modops_hardware as hw, modops_loggates as lg, modops_translate as tr, modops_vfs_engine as vfs
    rd = lambda name: _read_json(Path(ctx.profile_dir) / name) or {}
    cap, ref, done, fs = (rd(f"modops-{n}.json") for n in EVIDENCE)
    counts, fsc = cap.get("counts") or {}, fs.get("counts") or {}
    top = lambda r: {"top_error": r["samples"][0]} if r.get("errors") else {}
    rows = lambda res: {n: {**{k: r.get(k) for k in ("status", "errors", "warnings", "benign_warnings")}, **top(r)} for n, r in res.items()}
    rep = {"schema": "modops.doctor.v1", "profile": ctx.profile, "catalog": str(c) if (c := getattr(ctx, "catalogue", None)) else None,
        "os": _safe(lambda: hw.audit_os_optimization(ctx)) if os_audit is None else os_audit,
        "capacity": {"full": counts.get("full"), "light": counts.get("light"), "limit_full": cap.get("limit_full"),
        "limit_light": cap.get("limit_light"), "over_capacity": cap.get("over_capacity")},
        "ref_handles": {k: ref.get(k) for k in ("spec_count", "spec_threshold", "status")},
        "tiers": {"effective_verified_max": _safe(effective_verified_max)},
        "bsarch": _safe(lambda: _bsarch(ctx)), "mirrors": _safe(lambda: _mirrors(ctx)),
        "cht": {"done": done.get("status"), "done_at": done.get("generated_at"), "finalscan_ok": fs.get("ok"),
        "english_left": 0 if fs.get("lang") == "en" else fsc.get("english_left"), "desc_ini": _safe(lambda: tr.desc_ini_status(ctx))},
        "e4_extended": _safe(lambda: rows(lg.evaluate_e4_extended(ctx, _safe(
            lambda: dt.datetime.fromisoformat(rd("modops-world.json")["evidence"]["launched_at"]).timestamp(), 0)))),
        "save_health": _safe(lambda: lg.inspect_save_health(ctx)), "crash": _safe(lambda: _latest_crash(ctx)),
        "live_counterexamples": _safe(lambda: vfs.live_counterexamples(ctx)),
        "stale_evidence": _safe(lambda: _stale_evidence(Path(ctx.profile_dir)), list(EVIDENCE))}
    tier = rep["tiers"]["effective_verified_max"]
    rep["scale_ceiling"] = _scale_ceiling(ctx, rep["capacity"], rep["ref_handles"], tier)
    rep["holistic_qa"] = _safe(lambda: holistic_qa(ctx, rep))
    rep["ready_to_play"] = _ready_to_play(rep)
    rep["tool_updates"] = rd("tool-updates.json") or _read_json(Path(ctx.mo2) / "modops/tool-updates.json")
    rep["renewal"] = rd("modops-renew-receipt.json")
    import modops_tool_engine as te
    rep["tool_registry"] = _safe(lambda: te.tool_registry_status(ctx))
    return rep
def _vfs_roots(ctx):
    roots = ([("<game Data>", Path(ctx.game) / "Data")] if getattr(ctx, "game", None) else []) + [(m, Path(ctx.mo2) / "mods" / m) for m in modops.ordered_mods(ctx.profile_dir)]
    return [(m, r) for m, r in roots + [("<overwrite>", Path(ctx.mo2) / "overwrite")] if r.is_dir() and not r.is_symlink()]
# missing from the authors' own releases
KNOWN_MISSING_PEX = {("journeyman.esp", "mag_journeymandistribution_script"), ("seeking out sneaks.esp", "qf_rel_searchquest_01000d62"),
    ("ssgwaltmerfollower.esp", "qf_ssgwamoreisland02_05cf6c6e"), ("ssgwaltmerfollower.esp", "qf_ssgwanebdrunk01_05cb3028")}
def quest_script_audit(ctx):
    from modops_autodebug import vmad_script_names
    import modops_vfs_engine as v
    loose, bsa, where, win, bad = {}, set(), {}, {}, (OSError, ValueError, KeyError, struct.error, zlib.error)
    for q in (q for _, r in _vfs_roots(ctx) for q in r.iterdir()):  # shortcut: every BSA counts as active
        if (low := q.name.casefold()) == "scripts" and q.is_dir(): loose.update({p.stem.casefold(): p for p in q.iterdir() if p.suffix.casefold() == ".pex"})
        elif low.endswith(_PLUG_EXTS) and q.is_file(): where[low] = q
        elif low.endswith(".bsa"):
            with contextlib.suppress(*bad): bsa.update(n[8:-4] for e in v.bsa_inventory(q) if (n := e["name"].casefold()).startswith("scripts/") and n.endswith(".pex"))
    for name in modops.active_plugins_list(ctx.profile_dir):
        with contextlib.suppress(*bad):
            size = (p := where[name.casefold()]).stat().st_size
            with p.open("rb") as f:
                h = v.read_tes4(f, size)
                for pos, _k, flags, fid, end, _d in v.iter_records(f, size, h["start"], top={b"QUST"}):
                    f.seek(pos + 24)
                    win[v.resolve_formid(fid, h["masters"], name)] = (name, fid, flags, f.read(end - pos - 24))
    deleted, scripts, known, missing, corrupt = [f"{n}:{i:08X}" for n, i, fl, _ in win.values() if fl & 0x20], {}, [], [], []
    for (origin, _o), (_n, _i, flags, body) in win.items():
        with contextlib.suppress(*bad):
            subs = v.iter_subrecords(v.decompress_record(body) if flags & v.COMPRESSED else body, wanted={b"VMAD"})
            for n in (n.casefold() for _, vm in subs for n in vmad_script_names(vm)):
                scripts.setdefault(n, set()).add(origin)
    for n in sorted(scripts):
        if n not in loose and n not in bsa: (known if {(p, n) for p in scripts[n]} <= KNOWN_MISSING_PEX else missing).append(n)
        with contextlib.suppress(OSError, KeyError), loose[n].open("rb") as f:
            if f.read(4) not in (b"\xfa\x57\xc0\xde", b"\xde\xc0\x57\xfa"): corrupt.append(n)
    return {"status": "FAIL" if deleted or corrupt else "WARN" if missing else "INFO" if known else "PASS",
        "quests_checked": len(win), "scripts_checked": len(scripts),
        "deleted_quests": deleted, "missing_pex": missing, "known_missing": known, "corrupt_pex": corrupt}
def vfs_pbr_clobbers(ctx, order=None):
    seen = {}
    for m in (m for m in order or modops.ordered_mods(ctx.profile_dir) if not re.search(r"output|^modops - ", m, re.I)):
        pbr = (root := Path(ctx.mo2) / "mods" / m).is_dir() and (re.search(r"\b(?:true\s*pbr|pbr(?:ed)?)\b", m, re.I) or any(q.name.casefold() == "pbrnifpatcher" and q.is_dir() for q in root.iterdir()))
        for rel in (f.relative_to(root).as_posix().casefold() for f in (root / "textures").rglob("*.dds")):
            if (pbr or rel in seen) and not rel.startswith(("textures/actors/character/facegendata/", "textures/terrain/")): seen[rel] = None if pbr else m
    by = Counter(filter(None, seen.values()))
    return {"clobbered_files": by.total(), "top_clobberers": [m for m, _ in by.most_common(5)]}
def holistic_qa(ctx, base_rep=None):
    import modops_models as mm, modops_sort as so, modops_vfs_engine as v
    rep, prof, gated, order = base_rep or {}, Path(ctx.profile_dir), os.environ.get("MODOPS_NO_MODEL_CONFIG") == "1", v.ordered_mods(ctx.profile_dir)
    st = lambda bad, warn=False, known=True, info=False, **kw: {"status": "FAIL" if bad else "WARN" if warn else "INFO" if info else "PASS" if known else "UNKNOWN", **kw}
    off = _safe(lambda: so.vfs_ui_map_guard(ctx.mo2, order[::-1])[1], {})
    hit = lambda *codes: sorted(m for m, c in off.items() if c in codes)
    mod = lambda pat: next((Path(ctx.mo2) / "mods" / m for m in order if re.search(pat, m, re.I)), None)
    cap, cht, saves, crash = (rep.get(k) or {} for k in ("capacity", "cht", "save_health", "crash"))
    dr, c1, tex, vg = (_read_json(prof / f"modops-{n}.json") or {} for n in ("deleted-records", "c1", "textures", "vfs-guard"))
    ds, udr = dr.get("status"), (dr.get("udr") or {}).get("by_plugin")
    vanilla = ds == "WARN" and udr is not None and v._folded(udr) <= v._folded([*v._implicit(ctx), "ccBGSSSE001-Fish.esm"])
    gfx, trp, pandora, ui = [], mod(r"\btheo.?s render pipeline\b"), mod(r"^pandora output$"), hit("CORRUPT_SWF", "VANILLA_SWF_REGRESSION", "ORPHAN_PAPER_MAP")
    if trp:
        ini, usr = (w[1] if (w := winning_file(ctx, order, f"skse/plugins/theosrenderpipeline{x}ini")) else None for x in (".", ".user."))
        low, usr = (so._read_low(f) if f else "" for f in (ini or next(trp.rglob("TheosRenderPipeline.ini"), None), usr))
        sharp = re.search(r"(?m)^\s*sharpening\s*=\s*(?:true|1)\b", usr if re.search(r"(?m)^\s*sharpening\s*=", usr) else low)
        checks = (("TRP_DLL", any(trp.rglob("*.dll"))), ("TRP_INI_NEURAL", "neuralrenderingenabled" in low), ("TRP_DOUBLE_SHARPENING", not sharp))
        gfx = [k for k, ok in (*checks, ("TRP_LANG_ZH_TW", any(trp.rglob("zh-TW.ini")))) if not ok]
    cs = _read_json(w[1]) if (w := winning_file(ctx, order, "skse/plugins/communityshaders/settingsuser.json")) else None
    if isinstance(cs, dict) and re.match(r"[2-9]|\d\d", str(cs.get("Version"))):
        hdr, en = ((_read_json(prof / "modops-hardware-report.json") or {}).get("display") or {}).get("hdr_active"), (cs.get("HDR Display") or {}).get("enableHDR") is True
        act = "\n" + "\n".join(pl := _safe(lambda: modops.active_plugins_list(prof), ())).casefold() + "\n"
        wx = any(re.search(r"^(?:(?:azurite|cathedral|obsidian|raid|vivid) weathers|mythical ages|(?:nat(?:-enb)?|wander)\.esp)", p, re.I) for p in pl)
        gfx += [k for k, on in (("CS_HDR_DISABLED_ON_HDR_DISPLAY", hdr is True and not en), ("CS_HDR_ENABLED_ON_SDR_DISPLAY", hdr is False and en),
            ("LUX_HDR_ON_SDR_DISPLAY", hdr is False and "\nlux - hdr.esp\n" in act),
            ("CS_PHYSICAL_SKY_WEATHER_CONFLICT", wx and (cs.get("Disable at Boot") or {}).get("PhysicalSky") is not True)) if on]
    wq = _read_json(prof / "modops-world.json") or _read_json(prof / "modops-worldqa.json") or {}
    vf = _safe(lambda: next((x for d in (wq.get("evidence") or {}, wq) for x in ((d.get("frame_metrics") or {}).get("visual_fidelity"), *((s.get("image") or {}).get("visual_fidelity") for s in reversed(d.get("screenshots") or ()) if isinstance(s, dict))) if isinstance(x, dict)), {}), {})
    chv = ("CHARACTER_NECK_SEAM_OR_GREY_FACE", "HAIR_FLOATING_EXPLODED")
    adv = _safe(lambda: [f for f in wq["advisor"]["summary"]["warnings"] if f in chv], [])
    gfx = list(dict.fromkeys([*gfx, *(f for k in ("warnings", "flags") for f in (vf.get(k) or ()) if isinstance(f, str)), *adv]))
    pbr, hair = _safe(lambda: vfs_pbr_clobbers(ctx, order), {"clobbered_files": 0, "top_clobberers": []}), hit("ORPHAN_HAIR_PATCH")
    ca = "meshes/actors/character/character assets/"
    bsa_sk = lambda rel: any(rel in {e["name"].casefold() for e in _safe(lambda q=q: v.bsa_inventory(q), ())}
        for _, r in _vfs_roots(ctx) for q in r.glob("*.bsa"))
    skel = {n: any(winning_file(ctx, order, r) is not None or bsa_sk(r) for r in (f"{ca}{n}.nif", *((ca[:-1] + " female/skeleton_female.nif",) if n == "skeleton_female" else ())))
        for n in ("skeleton", "skeleton_female")}
    aw = list(filter(None, ("OAR_PRELOADING_ENABLED" if (w := winning_file(ctx, order, "skse/plugins/openanimationreplacer.ini")) and (
        _ini_value(w[1], "Experimental", "bDisablePreloading") or "").casefold() in ("false", "0", "no", "off") else "",
        "SMP_PHYSICS_DLL_MISSING" if mod(r"\b(?:vanilla hair remake smp|hdt[\s-]?smp|fsmp)\b")
        and not winning_file(ctx, order, "skse/plugins/hdtsmp64.dll") else "")))
    def wind_bad():
        fc = _read_json(winning_file(ctx, order, "skse/plugins/hdtskinnedmeshconfigs/configs.json")[1])
        wd = fc.get("wind") or {}
        return wd.get("enabled") is True and float(wd.get("windStrength") or 0) > 0.1
    def low_mass():  # no <mass>: assume low
        roots = _vfs_roots(ctx)
        dirs = {x.parent.relative_to(r).as_posix() for m, r in roots if "vanilla hair remake" in m.casefold() for x in r.rglob("*.xml")}
        won = {(d, x.name.casefold()): x for d in dirs for _, r in roots for x in (r / d).glob("*.xml")}
        xml = "".join(x.read_text("utf-8", "replace") for x in won.values())
        mass = [float(n) for n in re.findall(r"(?i)<mass>([\s\d.e+-]+)</mass>", re.sub("(?s)<!--.*?-->", "", xml))]
        return not mass or any(0 < n <= 0.2 for n in mass)
    if mod(r"\bvanilla hair remake\b") and winning_file(ctx, order, "skse/plugins/hdtsmp64.dll"):
        aw += ["FSMP_WIND_EXPLOSION"] if _safe(wind_bad, False) and _safe(low_mass, True) else []
    fam = lambda m: re.sub(r"(?:[\s_-]+(?:v?\d[\w.]*|update|fix|hotfix|patch|cbbe|3ba|3bbb|bhunp|unp|himbo|sos|tng|rsv|vanilla))+$", "", m.casefold())
    def skin_bad(g):
        h, b, *sk = (winning_file(ctx, order, f"textures/actors/character/{g}/{g}{p}.dds")
          for p in ("head", "body_1", "head_sk", "body_1_sk"))
        dummy = any(s and s[1].stat().st_size <= 256 for s in sk)
        return h and b and fam(h[0]) != fam(b[0]) or dummy and any(x and not re.search("bnp", x[0], re.I) for x in (h, b))
    act = {p.casefold() for p in _safe(lambda: modops.active_plugins_list(prof), ())}
    big = lambda w: w and w[1].stat().st_size > 200_000
    tri_hi = lambda w: w and (struct.unpack_from("<I", b, 8)[0] > 2000 if len(b := w[1].read_bytes()[:12]) == 12 and b.startswith(b"FRTRI003") else big(w))
    ft, fh = (winning_file(ctx, order, ca + "femalehead." + x) for x in ("tri", "nif"))
    hph = lambda: ft and (tri_hi(ft) or re.search(r"\b(?:for\s+hph|with\s+high\s+poly\s+head)\b", ft[0], re.I)) and ("high poly head.esm" not in act and not big(fh))
    want = act - {"skyrim.esm", "update.esm", "dawnguard.esm", "hearthfires.esm", "dragonborn.esm"}
    pmap = {k: Path(e.path) for _, r in (_vfs_roots(ctx) if want else ()) for e in _safe(lambda r=r: list(os.scandir(r)), ())
      if (k := e.name.casefold()) in want and e.is_file(follow_symlinks=False)}
    def npc7(p):
        if (fp := pmap.get(p)) is None: return False
        with fp.open("rb") as f:
            m = (h := v.read_tes4(f, n := fp.stat().st_size))["masters"]
            return any(k == b"NPC_" and (i & 0xFFFFFF) == 7 and (i >> 24) < len(m) and m[i >> 24].casefold() == "skyrim.esm"
              for _p, k, _f, i, _e, _d in v.iter_records(f, n, h["start"], top={b"NPC_"}))
    cw = [c for c, on in (("SKIN_HEAD_BODY_MISMATCH", any(_safe(lambda g=g: skin_bad(g), False) for g in ("male", "female"))),
      ("ORPHAN_HPH_ASSET", _safe(hph, False)), ("PLAYER_NPC_OVERRIDE", any(_safe(lambda p=p: npc7(p), False) for p in sorted(want)))) if on]
    cw += [f for f in gfx if f in chv]
    rx = r"(?i)^(?:data[\\/])?[^\\/]+_swap\.ini$"
    rules = lambda j: d if isinstance(d := _safe(lambda: _read_json(j)), list) else ([d] if d else ())
    pw = ["RFR_LEGACY_BOS_TARGET"] if winning_file(ctx, order, "skse/plugins/po3_baseobjectswapper.dll") and _safe(
      lambda: any(isinstance(t, dict) and re.match(rx, str(t.get("target"))) for _, r in _vfs_roots(ctx)
      for d in r.iterdir() if d.is_dir() and d.name.casefold() == "runtimefileresolver"
      for j in d.glob("*.json") for t in rules(j)), False) else []
    if winning_file(ctx, order, "skse/plugins/whereabouts.dll"):
        pw += ["KNOWN_CTD_DLL_WHEREABOUTS"]
    dims = {"mods": st(cap.get("over_capacity") is True, known=cap.get("over_capacity") is not None, retired_duplicates=hit("LOWER_RES_DUPLICATE", "OBSOLETE_DOWNSCALE_PACK", "SUPERSEDED_BY_UPGRADE_CHAIN")),
        "conflicts": st(ds == "FAIL", ds not in (None, "PASS") and not vanilla, bool(dr), vanilla),
        "graphics": st(c1.get("status") == "FAIL", bool(gfx), bool(c1 or trp or gfx), missing=gfx, **({"visual_fidelity": vf} if vf else {})),
        "patches": st(vg.get("status") == "FAIL" or vg.get("ok") is False,
            vg.get("status") == "WARN" or bool(vg.get("offenders") or pw), bool(vg or pw),
            **({"warnings": pw} if pw else {})),
        "translation": st(cht.get("finalscan_ok") is False, (cht.get("english_left") or 0) > 0, cht.get("finalscan_ok") is not None),
        "animations": st(False, bool(hit("FEMALE_ANIM_SHARED_LEAK") or aw or pandora and not any(pandora.rglob("*.hkx"))), leaks=hit("FEMALE_ANIM_SHARED_LEAK"),
            **({"warnings": aw} if aw else {})),
        "textures": st(tex.get("purple_gate") == "FAIL", (n := pbr["clobbered_files"]), n or tex.get("purple_gate") in ("PASS", "FAIL"),
            pbr_clobbered=n, pbr_clobberers=pbr["top_clobberers"]),
        "characters": st((kn := bool(order or getattr(ctx, "game", None))) and not skel["skeleton"], kn and not skel["skeleton_female"] or hair or bool(cw), kn or any(skel.values()),
            orphan_hair_patches=hair, high_poly_hair=bool(mod(r"\b(?:vanilla hair remake|high poly vanilla hair)\b")
            or winning_file(ctx, order, ca + "hair/male/hairmaleimperial1.nif")), **skel, **({"warnings": cw} if cw else {})),
        "quests": _safe(lambda: quest_script_audit(ctx)), "audio_ui": st(bool(hit("CORRUPT_SWF")), bool(ui), mods=ui),
        "saves_stability": st(saves.get("status") == "FAIL" or (crash.get("status") == "DIAGNOSED" and not crash.get("stale")) or ((rep.get("ref_handles") or {}).get("spec_count") or 0) >= REF_HANDLE_MAX,
        "ERROR" in (saves.get("status"), crash.get("status")), bool(saves or crash)),
        "ai_models": {"status": "OFFLINE_GATED"} if gated else _safe(lambda: st(False, summary=mm.discover_all(extra_ports=True).get("summary")))}
    bad = {k: d.get("status") for k, d in dims.items() if d.get("status") in ("WARN", "FAIL", "ERROR")}
    d_state = {**bad, "pbr_clobbered": pbr["clobbered_files"], "gfx_issues": ",".join(gfx[:6]), "english_left": cht.get("english_left") or 0, "retired_dups": len(dims["mods"]["retired_duplicates"])}
    q = {"safe_to_launch": {"type": "noul", "instructions": "Safe to launch Skyrim now?"}}
    res = _safe(lambda: mm.decide(d_state, q, auto_start=False, timeout=3.0)) if bad and not gated else {}
    return {"dimensions": dims, "decision_arbitration": {"status": "DECIDED", "answers": res["answers"]} if res.get("ok") else {"status": "SKIPPED", "reason": res.get("reason")}}
def doctor_lines(rep):
    os_rep, cht, cap, ref = rep["os"], rep["cht"], rep["capacity"], rep["ref_handles"]
    desc, saves, crash, e4 = cht["desc_ini"], rep["save_health"], rep["crash"], rep["e4_extended"]
    e4_text = ", ".join(f"{n} {r.get('status')}" for n, r in e4.items() if isinstance(r, dict)) if "error" not in e4 else e4["error"]
    first = next((f"; {n} error: {r['top_error']}" for n, r in e4.items() if isinstance(r, dict) and r.get("top_error")), "")
    verdict = "YES" if (play := rep.get("ready_to_play") or {}).get("ready") else f"NO {play.get('blockers')}" + (f" stale {s}" if (s := rep.get("stale_evidence")) else "")
    stale = " [stale]" if crash.get("stale") else ""
    qa, tu, reg = (rep.get(k) or {} for k in ("holistic_qa", "tool_updates", "tool_registry"))
    bad = [f"{k} {s}" for k, d in (qa.get("dimensions") or {}).items() if (s := d.get("status")) in ("WARN", "FAIL")]
    ups = ", ".join(f"{u.get('name')} {u.get('installed')} -> {u.get('available')}" for u in tu.get("updates") or ())
    rn, res = (r := rep.get("renewal") or {}), r.get("results") or ()
    renewed = rn and f"{sum(x.get('status') == 'PROMOTED' for x in res)}/{len(res)} promoted, {len((rn.get('reclaim') or {}).get('reclaimed_mods') or ())} reclaimed, {len(rn.get('owner_click_needed') or ())} owner clicks"
    more = {"holistic QA": ", ".join(bad), "tool updates": tu and (ups or "none"), "renewal": renewed,
        "tool registry": reg.get("error") if isinstance(reg, dict) else dict(Counter(r["status"] for r in reg))}
    extra = "".join(f"\n[doctor] {k}: {v}" for k, v in more.items() if v)
    return [f"[doctor] ready to play: {verdict}; OS/GPU: {os_rep.get('summary') or os_rep.get('error')}",
        f"[doctor] plugins: {cap['full']} full / {cap['light']} light (limits {cap['limit_full']}/{cap['limit_light']}), over {cap['over_capacity']}",
        f"[doctor] RefHandles: {ref['spec_count']} < {ref['spec_threshold']}; verified tier {rep['tiers']['effective_verified_max']}",
        f"[doctor] BSArch: {rep['bsarch']['status']}; mirrors: {rep['mirrors']}",
        f"[doctor] CHT: done {cht['done']}, finalscan ok {cht['finalscan_ok']}, english_left {cht['english_left']}",
        f"[doctor] DESC.ini: {desc.get('files')} files, {desc.get('english_left')} English rows ({desc.get('unique_english')} unique)",
        f"[doctor] rule logs: {e4_text}{first}",
        f"[doctor] saves: {saves.get('status')} ({len(saves.get('saves') or ())} checked)",
        f"[doctor] crash: {crash.get('status')}{stale} {crash.get('module') or ''} {[h['code'] for h in crash.get('hints') or ()]}{extra}"]
ESL_LIMITS = {True: (range(1, 0x1000), 4095), False: (range(0x800, 0x1000), 2048)}  # HEDR>=1.71 opens 0x001-0x7FF
_FACEGEN = ("meshes/actors/character/facegendata/facegeom", "textures/actors/character/facegendata/facetint")
def _coupled_path(rel):
    p = rel.split("/")
    if len(p) > 3 and p[:2] == ["sound", "voice"]: return p[2], "HAS_VOICE_OR_SEQ"
    if len(p) == 2 and p[0] == "seq" and p[1].endswith(".seq"): return p[1][:-4] + ".esp", "HAS_VOICE_OR_SEQ"
    if len(p) > 6 and "/".join(p[:5]) in _FACEGEN: return p[5], "HAS_FACEGEN"
    return None
def _formid_coupled(roots):
    from modops_size import soft_dependencies
    from modops_vfs_engine import bsa_inventory, is_link
    hit, cfg = {}, re.compile(r"_(?:distr|kid|swap|desc)\.ini$")
    add = lambda name, why: hit.setdefault(name.casefold(), why)
    for root in roots:
        for sub in ("sound/voice", *_FACEGEN):
            if (d := root / sub).is_dir() and not is_link(d):
                for q in d.iterdir(): add(q.name, "HAS_FACEGEN" if sub in _FACEGEN else "HAS_VOICE_OR_SEQ")
        files = {}
        for sub in ("seq", "scripts", "skse/plugins"):
            if (d := root / sub).is_dir() and not is_link(d):
                for q in (d.rglob("*") if sub == "skse/plugins" else d.iterdir()):
                    if q.is_file() and not q.is_symlink() and q.stat().st_size <= 16 << 20: files[q.relative_to(root).as_posix().casefold()] = q
        subs = [c for c in root.iterdir() if c.name.casefold() == "baseobjectswapper"] if root.is_dir() and not is_link(root) else ()
        for q in (q for d in (root, *subs) if d.is_dir() and not is_link(d)
                for q in d.iterdir() if q.is_file() and not is_link(q)):
            low = q.name.casefold()
            if cfg.search(low):
                for m in re.finditer(r"~\s*([^|~\r\n,]+?\.es[pml])\b", q.read_text(encoding="utf-8-sig", errors="replace"), re.I): add(m[1].strip(), "FORMID_CONFIG_REFERENCE")
            elif low.endswith(".bsa"):
                try: names = [e["name"].casefold() for e in bsa_inventory(q)]
                except (OSError, ValueError, struct.error): add(q.stem.split(" - ")[0] + ".esp", "BSA_UNREADABLE")
                else:
                    for k in filter(None, map(_coupled_path, names)): add(*k)
        for rel, q in files.items():
            if (k := _coupled_path(rel)): add(*k)
            elif rel.endswith(".pex") or rel.startswith("skse/plugins/"):
                with contextlib.suppress(OSError, ValueError, struct.error):
                    for name in soft_dependencies({rel: q.read_bytes()}): add(name, "SCRIPT_OR_SKSE_REFERENCE")
    return hit
def audit_esl_compact_candidates(ctx, *, limit=50):
    from modops_shared import active_plugins_list
    from modops_vfs_engine import BASE_PLUGINS, ESL_FLAG, iter_records, read_tes4
    skip, heads, rows, errors, where, bad_read = {p.casefold() for p in BASE_PLUGINS}, {}, [], [], {}, (OSError, ValueError, struct.error, zlib.error)
    for mod, root in (roots := _vfs_roots(ctx)):
        where.update({p.name.casefold(): (mod, p) for p in root.iterdir() if p.suffix.casefold() in (".esp", ".esm", ".esl") and p.is_file() and not p.is_symlink()})
    active = {n.casefold(): n for n in active_plugins_list(ctx.profile_dir)}
    for low, (mod, path) in where.items():
        try:
            with path.open("rb") as f: heads[low] = ((mod, path), read_tes4(f, os.fstat(f.fileno()).st_size))
        except bad_read as exc:
            if low in active: errors.append({"plugin": active[low], "error": str(exc)[:160]})
    deps, coupled, blind = {m.casefold() for _, h in heads.values() for m in h["masters"]}, _formid_coupled([r for _, r in roots]), bool(errors)
    for low, name in ((k, n) for k, n in active.items() if k in heads):
        (mod, path), h = heads[low]
        if not low.endswith(".esp") or low in skip or h["flags"] & ESL_FLAG: continue
        new, cellw, own, cc = [], False, len(h["masters"]), re.match(r"cc[a-z]{3}sse\d{3}-", low)
        ids, max_new = ESL_LIMITS[(h.get("version") or 0) >= 1.705]
        try:
            with path.open("rb") as f:
                for _pos, kind, _fl, fid, _end, _dial in () if cc else iter_records(f, os.fstat(f.fileno()).st_size, h["start"]):
                    if (fid >> 24) >= own:
                        new.append(fid & 0xFFFFFF)
                        cellw |= kind in (b"CELL", b"WRLD")
                        if len(new) > max_new: break
        except bad_read as exc:
            errors.append({"plugin": name, "error": str(exc)[:160]})
            continue
        direct = all(i in ids for i in new) and len(set(new)) == len(new)  # two masters' 0x800 collide
        why = ("CREATION_CLUB" if cc else f"RECORD_COUNT_OVER_{max_new}" if len(new) > max_new else "NEW_CELL_OR_WRLD" if cellw else None if direct
            else coupled.get(low) or ("IS_MASTER_FOR_OTHERS" if low in deps else "DEPENDENCY_SCAN_INCOMPLETE" if blind else None))
        rows.append({"plugin": name, "mod": mod, "new_records": len(new), "verdict": "ineligible" if why else "direct_esl_safe" if direct else "compactable_esl",
            **({"ineligible_reason": why} if why else {}), **({"new_records_capped": True} if len(new) > max_new else {})})
    pick = lambda v: [r["plugin"] for r in rows if r["verdict"] == v]
    direct, comp, bad = pick("direct_esl_safe"), pick("compactable_esl"), [r for r in rows if "ineligible_reason" in r]
    light = sum(k.endswith(".esl") or k in heads and bool(heads[k][1]["flags"] & ESL_FLAG) for k in active)
    return {"schema": "modops.esl-audit.v1", "read_only": True, "full_active": len(rows), "light_active": light, "direct_esl_safe": len(direct), "compactable_esl": len(comp),
        "potential_slots_freed": len(direct) + len(comp), "ineligible": len(bad), "reasons": dict(Counter(r["ineligible_reason"] for r in bad)),
        "direct": direct[:limit], "compactable": comp[:limit], "ineligible_rows": bad[:limit], "errors": errors[:limit]}

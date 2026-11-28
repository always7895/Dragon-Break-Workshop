"""Offline static audit: can a modlist size install unattended on a fresh machine?

Read-only. The catalogue, FOMOD rules and MCM presets are the inputs. A live
MO2 instance, when configured, is used only as evidence: install receipts,
archive listings, deployed TES4 headers and INI files. Nothing is written
there. Sizes above VERIFIED_MAX are reported as UNVERIFIED.
"""
from __future__ import annotations

import base64
import contextlib
import hashlib
import os
import re
import shutil
import subprocess
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)  # console children never open a window
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import modops
from modops_size import (VERIFIED_MAX, SMOKE, size_label, size_policy,
                         tier_budget_table, cumulative_rows)
import modops_toolpins as toolpins

SCHEMA = "modops.static-audit.v3"
ARCHIVE_KINDS = ("nexus", "github", "https", "direct")
FOMOD_CONFIG = "fomod/moduleconfig.xml"
# INI keys that ask the player something on first launch or show a banner.
FIRST_RUN_KEY = re.compile(r"(?:asked|first.?run|first.?time|welcome|intro.?banner|"
                           r"show.?warning)", re.I)
FIRST_RUN_IGNORED = re.compile(r"offset", re.I)

# Every first-run prompt known to block or interrupt an unattended launch.
# "handler" names the existing mechanism; the audit checks that it is present.
KNOWN_FIRST_RUN_PROMPTS = (
    {"id": "ngio-raycast-warning", "kind": "mod_ini_asked_flag",
     "trigger_file": "SKSE/Plugins/NGIO-NG.dll",
     "ini": "SKSE/Plugins/GrassControl.ini", "section": "Debug",
     "key": "Asked-Enable-Raycast-Warning", "wanted": "true",
     "handler": "normal-go tune seeds missing key, but preserves explicit owner false"},
    {"id": "vanilla-survival-prompt", "kind": "game_message_box",
     "trigger_plugin": "ccQDRSSE001-SurvivalMode.esl",
     "handler": "UNHANDLED in normal GO/PLAY; QA-native VERIFY-only marker"},
    {"id": "skse-plugin-message-box", "kind": "skse_message_box",
     "handler": "UNHANDLED: SKSE detector aborts on plugin dialog; not a resolver"},
    {"id": "mcm-first-run", "kind": "mcm_first_run",
     "handler": "mcm_preset: config/mcm-presets.json through ModOps - MCM Presets"},
    {"id": "oar-welcome-banner", "kind": "mod_ini_banner",
     "ini": "SKSE/Plugins/OpenAnimationReplacer.ini", "section": "UI",
     "key": "bShowWelcomeBanner", "wanted": "false",
     "handler": "ini_winner: non-blocking banner; mod default is off"},
    {"id": "ied-intro-banner", "kind": "mod_ini_banner",
     "ini": "SKSE/Plugins/ImmersiveEquipmentDisplays.ini", "section": "GUI",
     "key": "DisableIntroBanner", "wanted": "true",
     "handler": "ini_winner: non-blocking banner; CHT startup recovery disables it"},
)
KNOWN_KEYS = {(p["ini"].casefold(), p["key"].casefold())
              for p in KNOWN_FIRST_RUN_PROMPTS if "ini" in p}


def _read_json(path):
    try:
        return modops.load_json(path)
    except (OSError, ValueError, UnicodeError):
        return None


def _ini_value(path, section, key):
    try:
        text = Path(path).read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        return None
    current, found = None, None
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("[") and line.endswith("]"):
            current = line[1:-1].strip().casefold()
        elif "=" in line and not line.startswith((";", "#")) and current == section.casefold():
            name, value = line.split("=", 1)
            if name.strip().casefold() == key.casefold():
                found = value.split(";", 1)[0].strip().strip('"')
    return found


def _child(folder, relative):
    """Case-insensitive relative file lookup without following links."""
    current = Path(folder)
    for part in relative.replace("\\", "/").split("/"):
        if not current.is_dir() or current.is_symlink():
            return None
        try:
            current = next((p for p in current.iterdir()
                            if p.name.casefold() == part.casefold()), None)
        except OSError:
            return None
        if current is None:
            return None
    return current if current.is_file() and not current.is_symlink() else None


def mod_order(ctx, rows):
    """Lowest-first winners: the live profile order, else catalogue priority."""
    names = {row["name"].casefold(): row["name"] for row in rows}
    profile = Path(ctx.profile_dir) / "modlist.txt"
    if profile.is_file():
        from modops_conflicts import ordered_mods
        ordered = [name for name in ordered_mods(ctx.profile_dir) if name.casefold() in names]
        if ordered:
            return ordered
    return [row["name"] for row in sorted(rows, key=lambda r: r.get("priority", 0))]


def winning_file(ctx, order, relative, *, include_overwrite=True):
    found = None
    for name in order:
        path = _child(Path(ctx.mo2) / "mods" / name, relative)
        if path is not None:
            found = (name, path)
    overwrite = (_child(Path(ctx.mo2) / "overwrite", relative)
                 if include_overwrite else None)
    return ("<overwrite>", overwrite) if overwrite is not None else found


def find_7zip(ctx):
    """Use an existing pinned 7-Zip only; the audit never downloads one."""
    specified = toolpins.env_override("7zip")
    if specified:
        return specified
    candidates = [
        Path(ctx.tools) / "7zip" / "7za.exe", Path(ctx.tools) / "7zip" / "x64" / "7za.exe",
        Path(ctx.tools) / "7zip" / "7z.exe",
        Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "7-Zip" / "7z.exe"]
    command = shutil.which("7z") or shutil.which("7za")
    if command:
        candidates.append(Path(command))
    return next((c for c in candidates if toolpins.matches("7zip", c)), None)


def archive_members(path, seven_zip):
    """Lower-case member paths with forward slashes, or None if unreadable."""
    path = Path(path)
    if path.suffix.casefold() == ".zip":
        try:
            with zipfile.ZipFile(path) as archive:
                return [n.replace("\\", "/").casefold() for n in archive.namelist()]
        except (OSError, zipfile.BadZipFile):
            return None
    if seven_zip is None:
        return None
    try:
        result = subprocess.run([str(seven_zip), "l", "-ba", "-slt", "-p", "--", str(path)],
                                stdin=subprocess.DEVNULL, capture_output=True,
                                text=True, errors="replace", timeout=180, check=False, creationflags=NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode:
        return None
    return [line[7:].strip().replace("\\", "/").casefold()
            for line in result.stdout.splitlines() if line.startswith("Path = ")]


def _archive_for(ctx, row, receipt=None):
    # The exact filename in an identified receipt is a candidate, not proof:
    # its bytes MUST independently match the current receipt SHA-256.
    names = [row.get("archive"), row.get("file_name")]
    if isinstance(receipt, dict):
        names.append(receipt.get("archive"))
    meta = Path(ctx.mo2) / "mods" / row["name"] / "meta.ini"
    if meta.is_file():
        names.append(_ini_value(meta, "General", "installationFile"))
    folders = [Path(ctx.downloads)]
    if getattr(ctx, "download_cache", None):
        folders.append(Path(ctx.download_cache))
    for folder in folders:
        for name in names:
            if isinstance(name, str) and name and "/" not in name and "\\" not in name:
                path = folder / name
                if path.is_file():
                    return path
    return None


def _pin_matches(pin, answers):
    """A pin matches "step / group / option"; receipts keep "group / option"."""
    parts = [part.strip().casefold() for part in pin.split(" / ")]
    if not all(parts):
        return False
    expected = " / ".join(parts[-2:]) if len(parts) >= 2 else parts[0]
    return any(str(answer).strip().casefold() == expected
               for answer in answers)



def _receipt_identity(receipt, row, inputs):
    """Only an identified, pinned installer receipt proves a past FOMOD choice."""
    return (isinstance(receipt, dict)
            and all(receipt.get(k) == row.get(k)
                    for k in ("name", "kind", "modid", "fileid", "version"))
            and isinstance(receipt.get("sha256"), str)
            and re.fullmatch(r"[0-9a-fA-F]{64}", receipt["sha256"]) is not None
            and receipt.get("install_rule_inputs") == inputs)


def _preference_matches(preference, answers):
    group = str(preference.get("group") or "").casefold().strip()
    needle = str(preference.get("option_substring") or "").casefold().strip()
    return bool(needle and any(
        needle in answer.casefold()
        and (not group or answer.casefold().startswith(group + " / "))
        for answer in answers))


def _archive_sha_proof(archive, row, receipt, receipt_current):
    """An archive listing alone is NOT an identity pin.

    Accept only an actual SHA-256 match against an explicit catalogue digest or
    a current, fully identified installer receipt. If both are present, both
    must match. Never trust an unpinned archive as NON_FOMOD_VERIFIED.
    """
    if archive is None:
        return False, "exact pinned archive missing", None
    expected = []
    catalogue_pin = row.get("sha256")
    if catalogue_pin is not None:
        if not isinstance(catalogue_pin, str) or not re.fullmatch(
                r"[0-9a-fA-F]{64}", catalogue_pin):
            return False, "invalid catalogue SHA-256 pin", None
        expected.append(("catalogue", catalogue_pin))
    if receipt_current:
        expected.append(("current receipt", receipt["sha256"]))
        filename = receipt.get("archive")
        if filename is not None and (not isinstance(filename, str)
                                      or not filename or "/" in filename
                                      or "\\" in filename
                                      or filename.casefold() != archive.name.casefold()):
            return False, "receipt archive filename differs from candidate", None
    if not expected:
        return False, "archive has no current receipt or catalogue SHA-256 pin", None
    try:
        digest = modops.sha256(archive)
    except (OSError, ValueError) as exc:
        return False, "cannot hash pinned archive: " + str(exc), None
    bad = [origin for origin, pin in expected if digest.casefold() != pin.casefold()]
    if bad:
        return False, "archive SHA-256 mismatch with " + ", ".join(bad), digest
    return True, "exact pinned archive SHA-256 verified", digest


def _replay_archive(ctx, row, rules, archive, seven_zip, *, expected_fomod,
                    expected_answers=None):
    """Dry-run the real installer extractor/assembler into a TEMPORARY tree.

    Never reuse live MO2 state as fileDependency evidence. Archive bytes are
    separately SHA-pinned before this function can be called. Fail closed on
    unknown dynamic dependencies, missing selected sources, invalid variants,
    missing declared output, ambiguous XML and unsupported payloads.
    """
    # An unattended proof must also be bounded against huge/hostile inputs.
    # Larger archives stay UNVERIFIED pending a separate bounded replay.
    if archive.stat().st_size > 512 * 1024 * 1024:
        raise ValueError("archive exceeds bounded offline replay limit (512 MiB)")
    if archive.suffix.casefold() == ".zip":
        with zipfile.ZipFile(archive) as z:
            if (len(z.infolist()) > 20000 or
                    sum(info.file_size for info in z.infolist())
                    > 2 * 1024 * 1024 * 1024):
                raise ValueError("archive exceeds offline expanded-file safety limit")
    with tempfile.TemporaryDirectory(prefix="modops-audit-replay-") as tmp:
        root = Path(tmp)
        extracted, output = root / "extracted", root / "output"
        modops.extract(archive, extracted, seven_zip)
        normalized = modops.normalize_root(extracted)
        configs = [p for p in normalized.rglob("ModuleConfig.xml")
                   if p.parent.name.casefold() == "fomod"]
        if expected_fomod:
            if len(configs) != 1:
                raise ValueError("expected exactly one FOMOD ModuleConfig.xml")
            doc = modops.read_fomod_xml(configs[0])
            if doc.tag != "config":
                raise ValueError("unsupported FOMOD ModuleConfig root")
            for group in doc.findall(".//optionalFileGroups/group"):
                if group.get("type", "SelectExactlyOne") not in (
                        "SelectAll", "SelectExactlyOne", "SelectAtMostOne",
                        "SelectAtLeastOne", "SelectAny"):
                    raise ValueError("unsupported FOMOD group selection type")
            # A pin must name an actual XML option, including its step when
            # given; matching only the receipt suffix can be misleading.
            declared = set()
            for step in doc.findall("installSteps/installStep"):
                for group in step.findall("optionalFileGroups/group"):
                    for option in group.findall("plugins/plugin"):
                        short = group.get("name", "") + " / " + option.get("name", "")
                        full = step.get("name", "") + " / " + short
                        declared.update((short.casefold(), full.casefold()))
            inputs = modops.install_rule_inputs(rules, row)
            for pin in inputs.get("fomod_choices", []):
                if not isinstance(pin, str) or pin.casefold() not in declared:
                    raise ValueError("FOMOD pin absent from exact ModuleConfig: " + str(pin))
            # The FOMOD assembler currently treats unknown dependency tags as
            # empty/successful. Auditing must never promote that to VERIFIED.
            dependency_tags = {"flagDependency", "fileDependency",
                               "gameDependency", "foseDependency",
                               "skseDependency", "scriptExtenderDependency",
                               "fommDependency", "dependencies"}
            for parent in doc.iter():
                if parent.tag in ("dependencies", "moduleDependencies"):
                    for child in parent:
                        if child.tag not in dependency_tags:
                            raise ValueError("unhandled FOMOD dependency type: " + child.tag)
            # Base-game masters are the only assured cold-machine file facts.
            # User-enabled mods, profile overwrite and owner-local assets
            # cannot establish fresh-install presence/absence.
            core = {name.casefold() for name in modops.BASE_MASTERS}
            dynamic = sorted({n.get("file") or "" for n in doc.iter()
                              if n.tag == "fileDependency"
                              and modops._fomod_path(n.get("file") or "").casefold()
                              not in core})
        else:
            if configs:
                raise ValueError("non-FOMOD archive contains ModuleConfig.xml")
            doc, dynamic = None, []
            core = set()
        output.mkdir()
        answers = modops.assemble_fomod(
            extracted, output, rules, row,
            active_file=lambda rel: modops._fomod_path(rel).casefold() in core)
        if expected_fomod and (not answers or answers != expected_answers):
            raise ValueError("replayed FOMOD options differ from identified receipt: "
                             + repr(answers))
        if not expected_fomod and answers:
            raise ValueError("non-FOMOD archive produced FOMOD options")
        if dynamic:
            raise ValueError("fileDependency state not proven on fresh machine: "
                             + ", ".join(dynamic[:8]))
        # Match the remaining staging transforms used in install_one; never
        # mutate real mods or game Data.
        modops._remove_excluded_files(output, row)
        modops.apply_declared_esl_flag_clears(output, rules, row)
        missing = modops.missing_payload(output, row)
        if missing:
            raise ValueError("declared output absent after offline assembly: "
                             + ", ".join(missing[:8]))
        files = sorted((p for p in output.rglob("*") if p.is_file()),
                       key=lambda p: p.relative_to(output).as_posix().casefold())
        if not files:
            raise ValueError("offline assembler generated no installable files")
        # This manifest witnesses installed output, not only option strings.
        # The input archive SHA already pins the copied bytes.
        out_paths = [p.relative_to(output).as_posix() for p in files]
        # Only Data-root TES4 files are usable plugins, never archive options
        # or nested docs. A replayed plugin absent from live MO2 still counts.
        plugin_paths = [p for p in files if p.parent == output and
                        p.suffix.casefold() in (".esp", ".esm", ".esl")]
        from modops_requirements import _verified_masters
        masters, seen_plugins = {}, set()
        for plugin in plugin_paths:
            key = plugin.name.casefold()
            if key in seen_plugins:
                raise ValueError("duplicate case-insensitive replayed TES4 plugin: " + key)
            seen_plugins.add(key)
            parsed = _verified_masters(plugin)
            if not isinstance(parsed, list) or any(
                    not isinstance(m, str) or not m for m in parsed):
                raise ValueError("unattested replay TES4 masters: " + plugin.name)
            masters[plugin.name] = parsed

        # Carry exact fresh SKSE INI bytes into the report (bounded, base64)
        # rather than reading a possibly different live installation. A DLL
        # digest is an attestation of the *replayed* binary's existence/bytes.
        skse_dlls, skse_inis, mcm_files = {}, {}, []
        ini_bytes = 0
        for file in files:
            relative = file.relative_to(output).as_posix()
            parts = relative.casefold().split("/")
            if (len(parts) == 4 and parts[0:2] == ["mcm", "config"]
                    and parts[3] == "settings.ini"):
                mcm_files.append(relative)
            if len(parts) != 3 or parts[0:2] != ["skse", "plugins"]:
                continue
            key = relative.casefold()
            if parts[2].endswith(".dll"):
                skse_dlls[key] = hashlib.sha256(file.read_bytes()).hexdigest()
            elif parts[2].endswith(".ini"):
                raw = file.read_bytes()
                ini_bytes += len(raw)
                if len(raw) > 512 * 1024 or ini_bytes > 4 * 1024 * 1024:
                    raise ValueError("fresh first-run INI exceeds replay byte limit")
                skse_inis[key] = {
                    "sha256": hashlib.sha256(raw).hexdigest(),
                    "bytes_b64": base64.b64encode(raw).decode("ascii"),
                }
        witness = "\n".join(f"{p}:{(output / p).stat().st_size}"
                             for p in out_paths).encode("utf-8")
        return {"answers": answers, "output_files": len(files),
                "output_plugins": masters, "output_skse_dlls": skse_dlls,
                "output_skse_inis": skse_inis,
                "output_mcm_presets": sorted(mcm_files, key=str.casefold),
                "output_path_size_sha256": hashlib.sha256(witness).hexdigest()}


def fomod_audit(ctx, rows, rules, *, seven_zip=None, inspect_archives=True):
    """Fail-closed exact-archive audit; all VERIFIED states require offline replay.

    A receipt or a listing by itself cannot prove a fresh unattended install.
    UNKNOWN includes identified non-FOMOD listings without SHA-256 evidence.
    """
    items, unknown, classifications = [], [], []
    known_non_fomod = 0
    for row in rows:
        if row.get("kind") not in ARCHIVE_KINDS:
            continue
        inputs = modops.install_rule_inputs(rules, row)
        rule = ("pin" if "fomod_choices" in inputs else
                "preference" if "fomod_preferences" in inputs else "resolver")
        key = f"{row.get('modid')}:{row.get('fileid')}"
        receipt_path = Path(ctx.mo2) / "mods" / row["name"] / ".modops-install.json"
        receipt = _read_json(receipt_path)
        receipt_current = _receipt_identity(receipt, row, inputs)
        answers = ([str(a) for a in receipt.get("fomod", [])]
                   if isinstance(receipt, dict)
                   and isinstance(receipt.get("fomod"), list)
                   and all(isinstance(a, str) and a.strip()
                           for a in receipt["fomod"]) else [])
        receipt_fomod = bool(answers) and receipt_current
        archive = (_archive_for(ctx, row, receipt if receipt_current else None)
                   if inspect_archives else None)
        members = archive_members(archive, seven_zip) if archive else None
        archive_fomod = (None if members is None else any(
            m == FOMOD_CONFIG or m.endswith("/" + FOMOD_CONFIG)
            for m in members))
        # We do not hash unpinned archives. When pinned, hash the actual bytes.
        source_ok, source_reason, digest = _archive_sha_proof(
            archive, row, receipt, receipt_current)
        detail = {"name": row["name"], "key": key, "kind": row.get("kind"),
                  "rule": rule, "archive": str(archive) if archive else None,
                  "receipt_present": isinstance(receipt, dict),
                  "receipt_identity_current": receipt_current,
                  "archive_fomod": archive_fomod, "archive_sha256_verified": source_ok,
                  "actual_archive_sha256": digest}
        if archive_fomod is False and receipt_fomod:
            detail.update(classification="UNKNOWN",
                          reason="archive contradicts identified FOMOD receipt")
            unknown.append(detail)
        elif archive_fomod is False and rule != "resolver":
            detail.update(classification="INVALID_NON_FOMOD_RULE",
                          reason="FOMOD option rule targets non-FOMOD archive")
            unknown.append(detail)
        elif archive_fomod is False:
            if not source_ok:
                detail.update(classification="UNKNOWN", reason=source_reason)
                unknown.append(detail)
            elif isinstance(receipt, dict) and (not receipt_current or
                                                  receipt.get("fomod") != []):
                detail.update(classification="UNKNOWN",
                              reason="non-FOMOD receipt stale or conflicts with archive")
                unknown.append(detail)
            else:
                try:
                    replay = _replay_archive(ctx, row, rules, archive, seven_zip,
                                             expected_fomod=False)
                except Exception as exc:
                    detail.update(classification="UNKNOWN",
                                  reason="non-FOMOD offline assembly failed: "
                                         + f"{type(exc).__name__}: {exc}")
                    unknown.append(detail)
                else:
                    known_non_fomod += 1
                    detail.update(classification="NON_FOMOD_VERIFIED",
                                  evidence="SHA256-and-offline-assembler",
                                  replay_verified=True, replay=replay)
        elif archive_fomod is True or receipt_fomod:
            evidence = "receipt-and-archive" if archive_fomod and receipt_fomod else (
                "archive-listing" if archive_fomod else "receipt-unproven")
            mismatched_pins = ([p for p in inputs.get("fomod_choices", [])
                                if not _pin_matches(p, answers)]
                               if inputs.get("fomod_choices") else [])
            mismatched_preferences = (
                [p for p in inputs.get("fomod_preferences", [])
                 if not _preference_matches(p, answers)]
                if inputs.get("fomod_preferences") else [])
            covered = False
            replay = None
            if not source_ok:
                reason = source_reason
            elif archive_fomod is not True:
                reason = "pinned archive has no readable FOMOD ModuleConfig"
            elif not receipt_fomod:
                reason = "missing/stale identified FOMOD option receipt"
            elif mismatched_pins or mismatched_preferences:
                reason = "requested FOMOD options do not match receipt"
            else:
                try:
                    replay = _replay_archive(ctx, row, rules, archive, seven_zip,
                                             expected_fomod=True,
                                             expected_answers=answers)
                except Exception as exc:
                    reason = ("FOMOD offline assembly failed: "
                              + f"{type(exc).__name__}: {exc}")
                else:
                    covered = True
                    reason = "SHA256-pinned FOMOD XML/options/output replay verified"
            item = {**detail, "evidence": evidence, "covered": covered,
                    "receipt_rules_current": receipt_current,
                    "answers": answers, "unmatched_pins": mismatched_pins,
                    "unmatched_preferences": mismatched_preferences,
                    "replay_verified": covered, "replay": replay, "reason": reason}
            items.append(item)
            detail.update(classification=("FOMOD_COVERED" if covered else
                                          "FOMOD_UNCOVERED"),
                          reason=reason, evidence=evidence,
                          replay_verified=covered, replay=replay)
        else:
            detail.update(classification="UNKNOWN",
                          reason=("no readable exact pinned archive or identified FOMOD receipt"
                                  if members is None else "unclassified archive"))
            unknown.append(detail)
        classifications.append(detail)
    import fnmatch
    keys = set()
    for row in rows:
        keys.add(f"{row.get('modid')}:{row.get('fileid')}")
        if type(row.get("fomod_choice_fileid")) is int:
            keys.add(f"{row.get('modid')}:{row['fomod_choice_fileid']}")
    orphan_pins = sorted(k for k in rules.get("fomod_choices", {}) if k not in keys)
    orphan_preferences = sorted({p.get("mod_glob", "")
                                 for p in rules.get("fomod_preferences", [])
                                 if not any(fnmatch.fnmatch(r["name"].casefold(),
                                            str(p.get("mod_glob", "")).casefold())
                                            for r in rows)})
    covered = sum(1 for item in items if item["covered"])
    potential = len(items) + len(unknown)
    unresolved_names = sorted((i["name"] for i in items if not i["covered"]),
                              key=str.casefold)
    unresolved_names.extend(sorted((i["name"] for i in unknown), key=str.casefold))
    return {"archive_entries": len(classifications),
            "non_fomod_verified": known_non_fomod,
            "known_fomod_archives": len(items), "fomod_archives": potential,
            "covered": covered,
            "coverage_percent": round(100.0 * covered / potential, 2)
                                if potential else 100.0,
            "by_rule": {r: sum(1 for i in items if i["rule"] == r)
                        for r in ("pin", "preference", "resolver")},
            "uncovered": sorted(unresolved_names, key=str.casefold),
            "unmatched_pins": {i["name"]: i["unmatched_pins"] for i in items
                               if i["unmatched_pins"]},
            "unmatched_preferences": {i["name"]: i["unmatched_preferences"]
                                       for i in items if i["unmatched_preferences"]},
            "orphan_pins": orphan_pins, "orphan_preferences": orphan_preferences,
            "no_evidence": sorted((i["name"] for i in unknown), key=str.casefold),
            "unknown": unknown, "classifications": classifications, "items": items,
            "ok": (covered == len(items) and not unknown and
                   not orphan_pins and not orphan_preferences)}

def slot_audit(catalogue, ctx, size):
    """Engine limits never grow: check catalogue+recorded classes and the live install."""
    with tempfile.TemporaryDirectory(prefix="modops-audit-fresh-") as empty:
        fresh_args = _args_like(ctx, mo2=empty)
        fresh = tier_budget_table(catalogue, ctx=modops.Context(fresh_args), max_size=size)
    # The live table decides pending replacements with requires_install: give it the rows
    # after go's texture step, on copies, so the catalogue in memory stays unchanged.
    live = tier_budget_table(catalogue, ctx=ctx, max_size=size,
                             prepare=lambda rows: go_texture_variants(ctx, [dict(r) for r in rows])) \
        if (Path(ctx.mo2) / "mods").is_dir() else []
    ok = all(not r["over"] for r in fresh + live)
    return {"fresh": fresh, "installed": live, "ok": ok}


@contextlib.contextmanager
def _readonly_nexus_inventory():
    """Stand-in for go's resolve_nexus(inventory_only=True) inside the texture step.

    go's inventory hashes unknown archives, may ask Nexus for MD5 matches and rewrites
    downloads/.modops-nexus-cache.json. The audit makes no calls and no writes: a higher
    variant counts as present when its archive name exists in downloads or the download
    cache (bytes not hashed). go would then reinstall from that archive, and dll_audit
    judges the row from that same local archive, never from the older installed copy.
    """
    original = modops.resolve_nexus

    def inventory(ctx, entries, **_kw):
        folders = [Path(ctx.downloads)]
        if getattr(ctx, "download_cache", None):
            folders.append(Path(ctx.download_cache))
        present = {}
        for entry in entries:
            archive = next((v.get("archive") for v in (entry.get("variants") or {}).values()
                            if isinstance(v, dict) and modops._variant_fileid(v) == entry["fileid"]),
                           None)
            if not isinstance(archive, str) or not archive or "/" in archive or "\\" in archive:
                continue
            hit = next((folder / archive for folder in folders if (folder / archive).is_file()), None)
            if hit is not None:
                present[entry["name"]] = hit
        return present

    modops.resolve_nexus = inventory
    try:
        yield
    finally:
        modops.resolve_nexus = original


def go_selected_rows(ctx):
    """The selected rows as go sees them before install decisions.

    go runs go_texture_tier (hardware tier, modops.py run_go) and read_catalogue then applies
    the variants: an installed lower or evidence-free texture row keeps its copy and loses its
    catalogue reinstall token (apply_texture_variants). In memory only; read-only here.
    """
    with _readonly_nexus_inventory():
        modops.go_texture_tier(ctx, modops.read_catalogue(ctx))
        return modops.read_catalogue(ctx)


def go_texture_variants(ctx, rows):
    """apply_texture_variants with go's tier decisions (go_selected_rows must run first)."""
    if getattr(ctx, "_texture_tier", None):
        with _readonly_nexus_inventory():
            modops.apply_texture_variants(ctx, rows)
    return rows


def _args_like(ctx, **overrides):
    import argparse
    values = {"profile": ctx.profile, "catalog": str(ctx.catalogue), "mo2": str(ctx.mo2),
              "game_root": str(ctx.game) if ctx.game else None, "ini_dir": str(ctx.ini),
              "downloads": str(ctx.downloads), "download_cache": None,
              "backup_dir": str(ctx.backup), "tools_dir": str(ctx.tools),
              "size": ctx.size, "command": "plan", "acquire_only": True}
    values.update(overrides)
    return argparse.Namespace(**values)



def _verified_replays(rows, fomod):
    """Return only exact-SHA, successfully assembled and fully attested outputs.

    A live receipt, catalogue name, deployed TES4 header or live profile is
    never proof that a clean installation selects or provides an output.
    """
    classified = {x["name"].casefold(): x
                  for x in (fomod or {}).get("classifications", [])}
    good, missing = {}, {}
    for row in rows:
        if row.get("kind") not in ARCHIVE_KINDS:
            continue
        name = row["name"].casefold()
        item = classified.get(name, {})
        replay = item.get("replay")
        ok = (item.get("classification") in
              ("FOMOD_COVERED", "NON_FOMOD_VERIFIED")
              and item.get("archive_sha256_verified") is True
              and item.get("replay_verified") is True
              and isinstance(replay, dict)
              and isinstance(replay.get("output_plugins"), dict)
              and isinstance(replay.get("output_skse_dlls"), dict)
              and isinstance(replay.get("output_skse_inis"), dict)
              and isinstance(replay.get("output_mcm_presets"), list)
              and isinstance(replay.get("output_files"), int)
              and replay["output_files"] > 0
              and isinstance(replay.get("output_path_size_sha256"), str))
        if ok:
            plugins = replay["output_plugins"]
            ok = (len({str(k).casefold() for k in plugins}) == len(plugins)
                  and all(isinstance(k, str) and k and
                          k.lower().endswith((".esp", ".esm", ".esl"))
                          and isinstance(masters, list)
                          and all(isinstance(m, str) and m for m in masters)
                          for k, masters in plugins.items()))
        if ok:
            good[name] = replay
        else:
            missing[name] = ("archive replay/byte attestations missing"
                             if not item.get("replay_verified") or not replay
                             else "archive replay output attestations incomplete")
    return good, missing


def master_audit(ctx, rows, size, *, fomod=None):
    """Prove cold-install TES4 closure using ONLY verified replayed headers.

    Owner-live headers are retained as corroborating diagnostic hints, never
    as consumer/provider inputs to the fresh master graph.
    """
    import modops_requirements as req
    base_game = {name.casefold() for name in modops.BASE_MASTERS}
    live = req._installed_master_index(ctx, rows, size)
    observed_by_mod = {}
    for providers in live.values():
        for entry, path in providers:
            observed_by_mod.setdefault(entry["name"].casefold(), []).append(path.name)
    verified, unattested = _verified_replays(rows, fomod)
    fresh_manifest, unresolved, unverified_consumers = [], [], []
    missing_headers, unverified_generated = [], []
    providers = {}
    for row in rows:
        name = row["name"].casefold()
        replay = verified.get(name)
        if replay is None:
            continue
        disabled = req._disabled_plugin_names(row)
        for plugin in replay["output_plugins"]:
            if plugin.casefold() not in disabled:
                providers.setdefault(plugin.casefold(), []).append(row["name"])

    for row in rows:
        name, kind = row["name"], row.get("kind")
        key = name.casefold()
        replay = verified.get(key)
        observed_names = sorted(set(observed_by_mod.get(key, [])), key=str.casefold)
        declared = sorted({str(p) for p in row.get("plugins") or []
                           if str(p).casefold() not in req._disabled_plugin_names(row)},
                          key=str.casefold)
        actual = sorted((p for p in (replay or {}).get("output_plugins", {})
                         if p.casefold() not in req._disabled_plugin_names(row)),
                        key=str.casefold)
        source = ("downloaded" if kind in ARCHIVE_KINDS else
                  "owner-local-absent" if kind in ("local", "translation") else
                  "generated-unverified" if kind == "generated" else
                  "unsupported-source")
        fresh_manifest.append({
            "name": name, "kind": kind, "fresh_source": source,
            "fomod_selection_proven": replay is not None,
            "fomod_classification": next((
                x.get("classification") for x in
                (fomod or {}).get("classifications", [])
                if x["name"].casefold() == key), None),
            "declared_plugins": declared, "live_observed_plugins": observed_names,
            "fresh_replayed_plugins": actual,
            "replay_attestation": unattested.get(key),
            "fresh_eligible": source == "downloaded",
        })
        if source == "downloaded":
            proved = {x.casefold() for x in actual}
            for plugin in declared:
                if plugin.casefold() not in proved:
                    missing_headers.append({
                        "mod": name, "plugin": plugin,
                        "reason": "declared plugin absent from verified replay TES4 output"
                        if replay else "declared plugin lacks fresh replay TES4 attestation",
                    })
            if replay is None:
                # Even without a live plugin or catalogue plugins hint, the
                # unknown archive could deliver a consumer with new masters.
                hints = declared or observed_names or ["<unattested output>"]
                unverified_consumers.extend({
                    "mod": name, "plugin": plugin,
                    "reason": "fresh archive consumer output unverified: "
                              + unattested[key],
                } for plugin in hints)
        elif source == "generated-unverified" and (declared or observed_names):
            unverified_generated.append({
                "mod": name, "plugins": sorted(set(declared + observed_names),
                                               key=str.casefold),
                "reason": "no static proof generator produces these plugins on fresh machine",
            })

    checked, plugins, extra_game = 0, 0, set()
    for row in rows:
        if row.get("kind") not in ARCHIVE_KINDS:
            continue
        replay = verified.get(row["name"].casefold())
        if replay is None:
            continue
        disabled = req._disabled_plugin_names(row)
        for plugin, masters in replay["output_plugins"].items():
            if plugin.casefold() in disabled:
                continue
            plugins += 1
            for master in masters:
                checked += 1
                master_key = master.casefold()
                if master_key in base_game or providers.get(master_key):
                    continue
                live_candidates = live.get(master_key, ())
                other_providers = []
                for candidate, _ in live_candidates:
                    label = candidate["name"]
                    ckind = candidate.get("kind")
                    if ckind in ARCHIVE_KINDS:
                        why = ("archive output not verified"
                               if candidate["name"].casefold() not in verified
                               else "live plugin absent from verified replay output")
                    else:
                        why = "owner-local/non-downloadable source"
                    hint = {"name": label, "kind": ckind, "reason": why}
                    if hint not in other_providers:
                        other_providers.append(hint)
                declared_providers = [
                    p for p in rows if p.get("kind") in ARCHIVE_KINDS
                    and master_key not in req._disabled_plugin_names(p)
                    and master_key in {str(v).casefold()
                                       for v in p.get("plugins") or []}]
                if req._game_master_present(ctx, master):
                    extra_game.add(master)  # observed loose file, never cold proof
                only_owner = other_providers and all(
                    p["kind"] in ("local", "translation") for p in other_providers)
                reason = (
                    "master supplied only by owner-local/translation entries"
                    if only_owner else
                    "candidate provider not reproducible from verified fresh archives"
                    if other_providers else
                    "master declared only, with no verified fresh provider"
                    if declared_providers else
                    "master absent from the fresh install")
                unresolved.append({
                    "mod": row["name"], "plugin": plugin,
                    "master": master, "reason": reason,
                    "observed_nonfresh_providers": other_providers,
                    "declared_download_providers": [p["name"] for p in declared_providers],
                })
    return {
        "fresh_manifest": fresh_manifest,
        "fresh_downloadable_entries": sum(x["fresh_eligible"] for x in fresh_manifest),
        "absent_owner_local_entries": [x["name"] for x in fresh_manifest
                                      if x["fresh_source"] == "owner-local-absent"],
        "deployed_plugins": plugins, "fresh_replayed_plugins": plugins,
        "masters_checked": checked, "unresolved": unresolved,
        "unverified_consumers": unverified_consumers,
        "generated_unverified": unverified_generated,
        "generated_regenerate": unverified_generated,
        "loose_game_data_masters": sorted(extra_game, key=str.casefold),
        "declared_not_deployed": missing_headers,
        "ok": not (unresolved or missing_headers or unverified_consumers
                   or unverified_generated or extra_game),
    }


def _ini_value_bytes(raw, section, key):
    """Parse the exact replayed INI bytes, never a same-name live overlay."""
    current, found = None, None
    for line in raw.decode("utf-8-sig", errors="replace").splitlines():
        line = line.strip()
        if line.startswith("[") and line.endswith("]"):
            current = line[1:-1].strip().casefold()
        elif "=" in line and not line.startswith((";", "#")) and current == section.casefold():
            name, value = line.split("=", 1)
            if name.strip().casefold() == key.casefold():
                found = value.split(";", 1)[0].strip().strip('"')
    return found


def _fresh_replay_order(rows):
    """Predict a clean install from catalogue priorities, not live modlist.txt."""
    from modops_conflicts import priority_order
    choices = sorted((row for row in rows if row.get("kind") in ARCHIVE_KINDS),
                     key=lambda row: (row.get("priority", 0), row["name"].casefold()))
    names = [r["name"] for r in choices]
    try:
        ordered, _ = priority_order(names, choices)
    except ValueError as exc:
        return [], "fresh catalogue priority constraints invalid: " + str(exc)
    return ordered, None


def prompt_audit(ctx, rows, presets, *, fomod=None):
    """Fail closed on missing replay bytes/order; live INIs only corroborate."""
    live_order = mod_order(ctx, rows)
    fresh_order, order_error = _fresh_replay_order(rows)
    replays, unverified = _verified_replays(rows, fomod)
    if order_error:
        unverified["<fresh-order>"] = order_error
    ini_winners, dlls, dll_hashes, mcm_files = {}, [], [], set()

    # Rebuild last-wins INI precedence from the *staged output* of every
    # attested source in clean-install order. Any missing or malformed replay
    # invalidates absence/safety claims for all relevant first-run prompts.
    for name in fresh_order:
        key = name.casefold()
        replay = replays.get(key)
        if replay is None:
            continue
        try:
            decoded = {}
            for rel, witness in replay["output_skse_inis"].items():
                if not (isinstance(rel, str) and rel.startswith("skse/plugins/")
                        and rel.endswith(".ini") and isinstance(witness, dict)):
                    raise ValueError("invalid replay INI path/attestation")
                raw = base64.b64decode(witness["bytes_b64"], validate=True)
                if hashlib.sha256(raw).hexdigest() != witness["sha256"]:
                    raise ValueError("replay INI byte digest mismatch")
                decoded[rel] = raw
            binary = []
            for rel, digest in replay["output_skse_dlls"].items():
                if not (isinstance(rel, str) and rel.startswith("skse/plugins/")
                        and rel.endswith(".dll") and isinstance(digest, str)
                        and re.fullmatch(r"[a-fA-F0-9]{64}", digest)):
                    raise ValueError("invalid replay SKSE DLL attestation")
                binary.append((rel, digest))
            presets_seen = replay["output_mcm_presets"]
            if not all(isinstance(path, str)
                       and path.casefold().startswith("mcm/config/")
                       and path.casefold().endswith("/settings.ini")
                       for path in presets_seen):
                raise ValueError("invalid replay MCM file attestation")
        except (ValueError, TypeError, KeyError, AttributeError) as exc:
            unverified[key] = "unusable fresh DLL/INI/MCM replay bytes: " + str(exc)
            continue
        ini_winners.update({rel: (name, raw) for rel, raw in decoded.items()})
        dlls.extend(f"{name}: {rel.rsplit('/', 1)[-1]}" for rel, _ in binary)
        dll_hashes.extend({"mod": name, "path": rel, "sha256": sha}
                          for rel, sha in binary)
        mcm_files.update(path.casefold() for path in presets_seen)

    uncertain = bool(unverified)
    results = []
    for prompt in KNOWN_FIRST_RUN_PROMPTS:
        item = {"id": prompt["id"], "kind": prompt["kind"],
                "handler": prompt["handler"]}
        kind = prompt["kind"]
        if kind in ("mod_ini_asked_flag", "mod_ini_banner"):
            trigger = (prompt.get("trigger_file") or prompt["ini"]).casefold()
            fresh_trigger = (any(d["path"] == trigger for d in dll_hashes)
                             if trigger.endswith(".dll") else trigger in ini_winners)
            live_winner = winning_file(ctx, live_order, prompt["ini"])
            live_value = (_ini_value(live_winner[1], prompt["section"], prompt["key"])
                          if live_winner else None)
            winner = ini_winners.get(prompt["ini"].casefold())
            fresh_value = (_ini_value_bytes(winner[1], prompt["section"], prompt["key"])
                           if winner else None)
            item.update(applies=fresh_trigger or uncertain,
                        fresh_trigger_verified=not uncertain,
                        winner=live_winner[0] if live_winner else None,
                        value=live_value, fresh_winner=winner[0] if winner else None,
                        fresh_value=fresh_value)
            if kind == "mod_ini_asked_flag":
                # Normal GO tune seeds a missing NGIO flag, but cannot erase
                # an explicit false selected by the *fresh* replay.
                effective = fresh_value if fresh_value is not None else "true"
                item.update(effective_value=effective,
                            fresh_effective_value=effective,
                            resolution=("go-tune-seeds-missing-key"
                                        if fresh_value is None else
                                        "persisted-fresh-INI-value"))
                item["handled"] = (not uncertain and
                                   (not fresh_trigger or
                                    effective.casefold() == prompt["wanted"]))
                if not item["handled"]:
                    item["reason"] = ("fresh replay coverage incomplete"
                                      if uncertain else
                                      "NGIO false asked flag survives normal go tune")
            else:
                item["resolution"] = "fresh-downloadable-INI-value"
                item["handled"] = (not uncertain and
                                   (not fresh_trigger or
                                    (fresh_value is not None and
                                     fresh_value.casefold() == prompt["wanted"])))
                if not item["handled"]:
                    item["reason"] = ("fresh replay coverage incomplete"
                                      if uncertain else
                                      "no verified safe value in fresh downloadable INI")
        elif kind == "game_message_box":
            # The base game is not part of a mod archive replay, and the
            # VERIFY-only marker is not a normal GO/PLAY prompt handler.
            data = Path(ctx.game) / "Data" if ctx.game else None
            live_present = bool(data and _child(data, prompt["trigger_plugin"]))
            item.update(applies=True, live_present=live_present,
                        resolution="VERIFY-only QA marker", handled=False,
                        reason="base-game Survival prompt has no GO/PLAY suppression")
        elif kind == "skse_message_box":
            item.update(applies=bool(dlls) or uncertain,
                        dll_evidence=sorted(dlls, key=str.casefold),
                        dll_hash_evidence=dll_hashes,
                        resolution="detector-aborts-only",
                        handled=not dlls and not uncertain)
            if not item["handled"]:
                item["reason"] = ("SKSE DLL startup modal has no unattended resolution"
                                  if dlls else "unattested archives may deploy SKSE DLLs")
        elif kind == "mcm_first_run":
            policy = presets.get("__policy__", {}) if isinstance(presets, dict) else {}
            required = list(policy.get("required", []))
            missing = [preset for preset in required
                       if f"mcm/config/{preset}/settings.ini".casefold()
                       not in mcm_files]
            generator = any(r["name"].casefold() == "modops - mcm presets"
                            for r in rows)
            item.update(applies=bool(required), required_presets=required,
                        providers_missing=missing, generator_selected=generator,
                        resolution="normal GO calls modops_mcm.apply before launch",
                        handled=not required or (generator and not missing
                                                 and not uncertain))
            if required and not item["handled"]:
                item["reason"] = ("missing verified replay preset providers: "
                                  + ", ".join(missing) if missing else
                                  "fresh archive replay incomplete or MCM generator absent")
        results.append(item)

    # Unknown prompt flags are scanned from *winning replayed bytes*, not
    # arbitrary live/overwrite files that are absent from a fresh install.
    unregistered = []
    for rel, (name, raw) in sorted(ini_winners.items()):
        for line in raw.decode("utf-8-sig", errors="replace").splitlines():
            if "=" not in line or line.lstrip().startswith((";", "#")):
                continue
            key = line.split("=", 1)[0].strip()
            if (FIRST_RUN_KEY.search(key) and not FIRST_RUN_IGNORED.search(key)
                    and (rel, key.casefold()) not in KNOWN_KEYS):
                unregistered.append(f"{name}: {rel.rsplit('/', 1)[-1]} {key}")
    return {
        "prompts": results, "unregistered_keys": sorted(set(unregistered)),
        "unverified_sources": [{"mod": name, "reason": reason}
                               for name, reason in sorted(unverified.items())],
        "fresh_order": fresh_order, "fresh_order_error": order_error,
        "evidence_source": "exact-sha-pinned-offline-replay",
        "ok": (not uncertain and all(p["handled"] for p in results)
               and not unregistered),
    }


def requirement_audit(ctx, catalogue, rows, size, *, nexus_audit=None):
    """Requirement closure of the selected size, without network or writes.

    Catalogue links: every requires/patch_for target of a selected row must itself be
    selected (read_catalogue silently skips a row whose target is missing; here that is a
    failure). Nexus links: the offline requirement audit over the cached metadata
    (persist=False writes nothing) must report no blocked, unverified or auto-added row.
    REVIEW rows are listed; go treats them as warnings too.
    """
    selected = {row["name"].casefold() for row in rows}
    filtered, missing = [], []
    for row in cumulative_rows(catalogue, size):
        if row["name"].casefold() in selected:
            continue
        absent = [(field, str(target)) for field in ("requires", "patch_for")
                  for target in row.get(field, ()) if str(target).casefold() not in selected]
        if absent:
            missing.extend({"mod": row["name"], "field": field, "target": target}
                           for field, target in absent)
        else:
            filtered.append({"mod": row["name"],
                             "reason": "runtime or keep_disabled filter (intentional)"})
    if nexus_audit is None:
        from modops_requirements import audit as nexus_audit
    nexus = {"offline": True}
    try:
        _, report = nexus_audit(ctx, offline=True, persist=False)
    except Exception as exc:  # noqa: BLE001 - an unavailable audit is a failure, not a crash
        nexus["error"] = f"{type(exc).__name__}: {exc}"
    else:
        parents = report.get("parents", [])
        nexus.update(
            summary=report.get("summary", {}), audited_utc=report.get("audited_utc"),
            cached=report.get("cached"),
            blocked=sorted(p["name"] for p in parents if p.get("state") == "BLOCKED"),
            unverified=sorted(p["name"] for p in parents
                              if p.get("state") == "REQUIREMENTS_UNVERIFIED_THIS_RUN"),
            auto_added=sorted(str(item.get("name")) for item in report.get("auto_added", [])),
            # Installed rows whose Nexus metadata is missing keep their last state in go;
            # that is no proof of closure, so the audit fails on them.
            keep_last_good=sorted(p["name"] for p in parents if p.get("action") == "KEEP_LAST_GOOD"),
            review=[{"mod": p["name"],
                     "reasons": sorted({str(r.get("reason")) for r in p.get("requirements", [])
                                        if r.get("state") == "REVIEW"})}
                    for p in parents if p.get("state") == "REVIEW"])
    ok = (not missing and "error" not in nexus and not nexus["blocked"]
          and not nexus["unverified"] and not nexus["auto_added"] and not nexus["keep_last_good"])
    return {"ok": ok, "catalogue_missing": missing, "filtered": filtered,
            "nexus": nexus}


def _reviewed_overlaps(rules):
    """{(name, group): reason} from modops-rules.json exclusive_reviewed.

    Format: "exclusive_reviewed": [{"name": "<catalogue row>", "group": "<exclusive group>",
    "reason": "<owner decision>"}]. An item without a reason acknowledges nothing.
    """
    items = rules.get("exclusive_reviewed", []) if isinstance(rules, dict) else []
    return {(str(item["name"]).casefold(), str(item["group"])): str(item["reason"]).strip()
            for item in items if isinstance(item, dict) and item.get("name") and item.get("group")
            and str(item.get("reason") or "").strip()}


def duplicate_audit(rules, catalogue, rows, size):
    """Two mods doing the same job, judged by the exclusive_groups rules of the add gate.

    Only the selected rows count (filtered rows are never installed). Hard groups (both
    declared sides enabled) always fail. Soft overlaps use the add gate's functional match
    (modops_add._exclusive, REVIEW there): rows up to VERIFIED_MAX are the live-verified
    baseline and are listed only; a row above it fails unless modops-rules.json
    exclusive_reviewed records the owner's decision for that row and group (listed, passes).
    """
    import modops_add
    chosen = list(rows)
    hard = [{"group": group, "reason": reason, "mods": names}
            for group, reason, names in modops_add.exclusive_conflicts(rules, chosen)]
    policy = size_policy(catalogue)
    from modops_size import tier_of
    view = {"entries": chosen}
    reviewed = _reviewed_overlaps(rules)
    baseline, new, acknowledged = [], [], []
    for row in chosen:
        group, others = modops_add._exclusive(
            view, rules, row.get("modid"), name=str(row.get("name", "")),
            category=str(row.get("category", "")))
        if group is None:
            continue
        tier = tier_of(row, policy)
        item = {"mod": row["name"], "tier": tier, "group": group, "with": others}
        if size == SMOKE or tier <= VERIFIED_MAX:
            baseline.append(item)
        elif (row["name"].casefold(), group) in reviewed:
            acknowledged.append(dict(item, reviewed=reviewed[(row["name"].casefold(), group)]))
        else:
            new.append(item)
    return {"ok": not hard and not new, "hard_conflicts": hard,
            "overlaps_above_verified": new, "overlaps_reviewed": acknowledged,
            "baseline_overlaps": baseline}


def _skse_dlls(folder):
    """(relative, path) of DLLs directly in SKSE/Plugins, and the count of other DLLs."""
    plugins, other = [], 0
    for path in folder.rglob("*"):
        if path.suffix.casefold() != ".dll" or not path.is_file():
            continue
        parts = path.relative_to(folder).parts
        if len(parts) == 3 and parts[0].casefold() == "skse" and parts[1].casefold() == "plugins":
            plugins.append(path)
        else:
            other += 1
    return plugins, other


def _is_skse_member(member):
    """An archive member that installs as SKSE/Plugins/<name>.dll (any root or variant folder)."""
    parts = member.split("/")
    return (len(parts) >= 3 and parts[-1].endswith(".dll")
            and parts[-2] == "plugins" and parts[-3] == "skse")


def _extract_dlls(archive, seven_zip, dest):
    """Extract only *.dll members of archive below dest; False when that is impossible."""
    if archive.suffix.casefold() == ".zip":
        try:
            with zipfile.ZipFile(archive) as source:
                for index, info in enumerate(source.infolist()):
                    name = info.filename.replace("\\", "/")
                    if info.is_dir() or not name.casefold().endswith(".dll"):
                        continue
                    parts = [p for p in name.split("/") if p not in ("", ".")]
                    if not parts or ".." in parts or ":" in name:
                        return False
                    target = dest.joinpath(str(index), *parts)
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with source.open(info) as data, target.open("wb") as out:
                        shutil.copyfileobj(data, out)
            return True
        except (OSError, zipfile.BadZipFile, NotImplementedError):
            return False
    if seven_zip is None:
        return False
    try:
        result = subprocess.run([str(seven_zip), "x", "-y", "-p", "-bd", f"-o{dest}", "-ir!*.dll",
                                 "--", str(archive)], stdin=subprocess.DEVNULL, capture_output=True,
                                text=True, errors="replace", timeout=600, check=False,
                                creationflags=NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return result.returncode == 0


def _archive_providers(ctx, row, seven_zip, scratch, parser):
    """SKSE plugin DLLs a row's local archive would install, judged without installing.

    Returns (providers, other_dll_count, reason): providers is [(dll_name, path, info)];
    reason is None when decided, else why the row stays uninspected. Variant folders
    (an installer choice) decide only when every variant of a DLL agrees on pass/fail.
    """
    archive = _archive_for(ctx, row)
    if archive is None:
        return [], 0, "no local archive"
    members = archive_members(archive, seven_zip)
    if members is None:
        return [], 0, f"archive listing unreadable: {archive.name}"
    dll_members = [m for m in members if m.endswith(".dll")]
    plugin_names = {m.rsplit("/", 1)[-1] for m in dll_members if _is_skse_member(m)}
    other = len(dll_members) - sum(_is_skse_member(m) for m in dll_members)
    if not plugin_names:
        return [], other, None
    dest = Path(tempfile.mkdtemp(prefix="dll-", dir=scratch))
    if not _extract_dlls(archive, seven_zip, dest):
        return [], other, f"archive DLLs not extractable: {archive.name}"
    found = {}
    for path in dest.rglob("*"):
        relative = path.relative_to(dest).as_posix().casefold()
        if path.is_file() and _is_skse_member(relative):
            found.setdefault(path.name.casefold(), []).append(path)
    if set(found) != plugin_names:
        return [], other, f"archive DLLs not extractable: {archive.name}"
    providers = []
    for key in sorted(found):
        infos = [(path, _dll_status(parser, path)) for path in sorted(found[key])]
        passed = {info["status"] in ("HEADER_OK", "NON_PLUGIN") for _, info in infos}
        if len(passed) > 1:
            return [], other, (f"{found[key][0].name}: {len(infos)} variants disagree; "
                               "the installer choice decides")
        providers.append((found[key][0].name, *infos[0]))
    return providers, other, None


def _dll_status(parser, path):
    info = parser(path)
    status = info.get("status", "UNKNOWN")
    if status == "UNKNOWN" and info.get("skse_exports_absent"):
        status = "NON_PLUGIN"  # helper library without SKSE exports
    return {"status": status, "reason": info.get("reason", status)}


def go_mod_order(ctx, rows):
    """Lowest-first MO2 order as go writes it.

    write_profile: sort_mods (a dependent overrides its dependency) with the persistent
    ModOps - First Run SKSE component pinned on top; run_conflicts then reapplies the
    catalogue after/before rules (reapply_priority -> priority_order).
    """
    from modops_conflicts import priority_order
    from modops_first_run import MOD_NAME as first_run
    highest = [name for name in modops.sort_mods(rows) if name.casefold() != first_run.casefold()]
    folder = Path(ctx.mo2) / "mods" / first_run
    if folder.is_dir() and not folder.is_symlink():
        highest.insert(0, first_run)
    low_first, _ = priority_order(reversed(highest), rows)
    return low_first


def dll_audit(ctx, catalogue, rows, *, parser=None, seven_zip=None):
    """1.7.104 header check of every winning SKSE plugin DLL in the selected rows.

    Evidence is the installed folder of each row that go keeps as installed
    (requires_install False; read-only because static_audit sets acquire_only), else the
    row's local archive: an archive without SKSE/Plugins DLLs is clean, one with them has
    only its DLLs extracted to a temporary folder and parsed. A row stays uninspected only
    when no archive is available or it cannot be read. Rows without an install receipt are
    inspected and listed. The winner is MO2's: overwrite, else the last provider in go's
    order (go_mod_order); installed folders are resolved by winning_file. If go's order is
    unavailable every provider must pass. A selected runtime_unsupported row fails.
    """
    from modops_stability import RUNTIME, parse_skse_version
    parser = parser or (lambda path: parse_skse_version(path, runtime=RUNTIME))
    try:
        order, order_error = go_mod_order(ctx, rows), None
    except (modops.ModopsError, ValueError) as exc:
        order, order_error = [], f"go mod order unavailable: {exc}"
    rank = {name.casefold(): index for index, name in enumerate(order)}
    providers, uninspected, no_receipt, from_archive, other = {}, [], [], [], 0
    installed = []
    with tempfile.TemporaryDirectory(prefix="modops-audit-dll-") as scratch:
        for row in rows:
            name, kind = row["name"], row.get("kind")
            folder = Path(ctx.mo2) / "mods" / name
            if kind == "generated":
                continue  # toolkit outputs: plugins and meshes, never SKSE DLLs
            if kind in ARCHIVE_KINDS and (not folder.is_dir() or modops.requires_install(ctx, row)):
                why = "not installed" if not folder.is_dir() else "go would reinstall this row"
                found, extra, reason = _archive_providers(ctx, row, seven_zip, scratch, parser)
                other += extra
                if reason is not None:
                    uninspected.append({"mod": name, "reason": f"{why}; {reason}"})
                    continue
                from_archive.append({"mod": name, "reason": why, "skse_dlls": len(found)})
                for dll, path, info in found:
                    providers.setdefault(dll.casefold(), []).append((name, path, info))
                continue
            if not folder.is_dir():
                continue
            if kind in ARCHIVE_KINDS and not (folder / ".modops-install.json").is_file():
                no_receipt.append(name)
            installed.append(name)
        from modops_first_run import MOD_NAME as first_run
        if (Path(ctx.mo2) / "mods" / first_run).is_dir():
            installed.append(first_run)
        for name in installed + ["<overwrite>"]:
            folder = Path(ctx.mo2) / ("overwrite" if name == "<overwrite>" else "mods/" + name)
            if not folder.is_dir():
                continue
            dlls, extra = _skse_dlls(folder)
            other += extra
            for path in dlls:
                providers.setdefault(path.name.casefold(), []).append((name, path, None))
        installed_order = [n for n in order if n in set(installed)]
        winners, shadowed, failures = [], [], []
        for key in sorted(providers):
            found = providers[key]
            if order_error is not None:
                checked = found
            else:
                # winning_file resolves installed folders and overwrite exactly as MO2 does;
                # archive rows then compete by the same go order.
                pick = winning_file(ctx, installed_order, "SKSE/Plugins/" + found[0][1].name)
                pool = [item for item in found if item[2] is not None]
                if pick is not None:
                    pool.append(next(item for item in found if item[0] == pick[0]))
                if not pool:
                    checked = found  # no MO2 resolution: every provider must pass
                elif pick is not None and pick[0] == "<overwrite>":
                    checked = [pool[-1]]
                else:
                    checked = [max(pool, key=lambda item: rank.get(item[0].casefold(), -1))]
            for name, path, _ in found:
                if all(name != pick for pick, _, _ in checked):
                    shadowed.append({"dll": path.name, "mod": name})
            for name, path, info in checked:
                info = info or _dll_status(parser, path)
                row = {"dll": path.name, "mod": name, "status": info["status"],
                       "reason": info["reason"]}
                winners.append(row)
                if info["status"] not in ("HEADER_OK", "NON_PLUGIN"):
                    failures.append(row)
    unsupported = []
    selected = {row["name"].casefold(): row for row in rows}
    selected_ids = {row.get("modid") for row in rows if type(row.get("modid")) is int}
    for item in catalogue.get("runtime_unsupported", []):
        if not isinstance(item, dict):
            continue
        if (str(item.get("name", "")).casefold() in selected
                or (type(item.get("modid")) is int and item["modid"] in selected_ids)):
            unsupported.append({"name": item.get("name"), "modid": item.get("modid"),
                                "reason": item.get("reason", "")})
    return {"ok": not failures and not uninspected and not unsupported and order_error is None,
            "runtime": ".".join(map(str, RUNTIME)), "order_error": order_error,
            "winners_checked": len(winners), "failures": failures,
            "uninspected": uninspected, "inspected_from_archive": from_archive,
            "runtime_unsupported_selected": unsupported,
            "shadowed": shadowed, "other_dlls": other, "inspected_without_receipt": no_receipt,
            "status_counts": {s: sum(r["status"] == s for r in winners)
                              for s in sorted({r["status"] for r in winners})}}


BASELINED = ("fomod", "masters", "first_run")  # pre-existing failures, see config/static-audit-baseline.json


def _prompt_keys(p):
    # Each missing provider, DLL and missing generator is its own finding; other failures keep their reason.
    keys = ({f"mcm_missing:{m}" for m in p.get("providers_missing", ())}
            | {f"skse_dll:{d}" for d in p.get("dll_evidence", ())})
    if p.get("generator_selected") is False:
        keys.add("prompt:mcm-first-run|no-generator")
    return keys or {f"prompt:{p['id']}|{p.get('reason', '')}|{p.get('fresh_winner')}|{p.get('fresh_value')}"}


def finding_keys(name, section):
    # One key per finding that makes a baselined section fail; these lists are complete.
    if name == "fomod":
        why = {c["name"]: f"{c.get('classification')}|{c.get('reason')}" for c in section["classifications"]}
        return ({f"uncovered:{n}|{why.get(n)}" for n in section["uncovered"]}
                | {f"unmatched_pin:{n}|{x}" for n, xs in section["unmatched_pins"].items() for x in xs}
                | {f"unmatched_preference:{n}|{x}" for n, xs in section["unmatched_preferences"].items() for x in xs}
                | {f"orphan_pin:{k}" for k in section["orphan_pins"]}
                | {f"orphan_preference:{g}" for g in section["orphan_preferences"]})
    if name == "masters":
        return ({f"unresolved:{x['mod']}|{x['plugin']}|{x['master']}|{x['reason']}" for x in section["unresolved"]}
                | {f"declared:{x['mod']}|{x['plugin']}" for x in section["declared_not_deployed"]}
                | {f"consumer:{x['mod']}|{x['plugin']}|{x['reason']}" for x in section["unverified_consumers"]}
                | {f"generated:{x['mod']}" for x in section["generated_unverified"]}
                | {f"game_master:{m}" for m in section["loose_game_data_masters"]})
    return ({f"unverified:{x['mod']}|{x['reason']}" for x in section["unverified_sources"]}
            | {k for p in section["prompts"] if not p["handled"] for k in _prompt_keys(p)}
            | {f"unregistered:{k}" for k in section["unregistered_keys"]})


def apply_baseline(sections, baseline):
    # A baselined section passes only when every finding is in the stored baseline.
    for name in BASELINED:
        section = sections[name]
        keys = finding_keys(name, section)
        new = sorted(keys - set(baseline.get(name, ())))
        section["new_findings"] = new
        section["ok"] = section["ok"] or (bool(keys) and not new)


def static_audit(ctx, *, seven_zip=None, inspect_archives=True, presets=None,
                 nexus_audit=None, dll_parser=None, baseline=None):
    # acquire_only stops requires_install from repairing flattened SKSE folders,
    # so the budget measurement never moves files in the evidence instance.
    ctx.acquire_only = True
    catalogue = modops.load_json(ctx.catalogue)
    policy = size_policy(catalogue)
    from modops_size import selected_size
    size = selected_size(ctx, catalogue)
    rows = go_selected_rows(ctx)
    if presets is None:
        presets = _read_json(modops.ROOT / "config" / "mcm-presets.json") or {}
    if seven_zip is None and inspect_archives:
        seven_zip = find_7zip(ctx)
    fomod = fomod_audit(ctx, rows, ctx.rules, seven_zip=seven_zip,
                        inspect_archives=inspect_archives)
    sections = {
        "fomod": fomod,
        "slots": slot_audit(catalogue, ctx, size),
        "masters": master_audit(ctx, rows, size, fomod=fomod),
        "first_run": prompt_audit(ctx, rows, presets, fomod=fomod),
        "requirements": requirement_audit(ctx, catalogue, rows, size, nexus_audit=nexus_audit),
        "duplicates": duplicate_audit(ctx.rules, catalogue, rows, size),
        "dlls": dll_audit(ctx, catalogue, rows, parser=dll_parser, seven_zip=seven_zip),
    }
    if baseline is None:  # the stored baseline describes the repo catalogue only
        repo = modops.ROOT / "config" / "modlist-catalog.json"
        baseline = (_read_json(modops.ROOT / "config" / "static-audit-baseline.json") or {}
                    if os.path.realpath(ctx.catalogue) == os.path.realpath(repo) else {})
    apply_baseline(sections, baseline)
    higher = [{"size": n, "label": "UNVERIFIED"} for n in range(
        VERIFIED_MAX + policy["size_unit"], policy["size_max"] + 1, policy["size_unit"])]
    ok = all(section["ok"] for section in sections.values())
    label = size_label(size)
    return {"schema": SCHEMA, "size": "smoke" if size == SMOKE else size,
            "size_label": label, "verified_max": VERIFIED_MAX,
            "entries": len(rows), "evidence_mo2": str(ctx.mo2),
            # Not downloadable: the owner supplies these folders (missing ones are skipped).
            "owner_local_entries": sum(1 for r in rows if r.get("kind") in ("local", "translation")),
            "result": ("PASS" if ok else "FAIL") if label != "UNVERIFIED" else
                      ("UNVERIFIED" if ok else "FAIL"),
            "sections": sections, "higher_tiers": higher}


def print_summary(report):
    s = report["sections"]
    f, slots, m, p = s["fomod"], s["slots"], s["masters"], s["first_run"]
    print(f"[audit] size {report['size']} {report['size_label']}: {report['entries']} entries")
    print(f"[audit] FOMOD coverage {f['covered']}/{f['fomod_archives']} "
          f"({f['coverage_percent']}%): pin {f['by_rule']['pin']}, "
          f"preference {f['by_rule']['preference']}, resolver {f['by_rule']['resolver']}; "
          f"orphan pins {len(f['orphan_pins'])}; unclassified {len(f['unknown'])}; "
          f"verified non-FOMOD {f['non_fomod_verified']}/{f['archive_entries']}")
    for item in f["unknown"]:
        print("[audit] UNKNOWN archive: " + item["name"] + " [" +
              item["key"] + "]: " + item["reason"])
    for item in f["items"]:
        if not item["covered"]:
            print("[audit] FOMOD uncovered: " + item["name"] + ": " + item["reason"])
    for label, rows in (("fresh", slots["fresh"]), ("installed", slots["installed"])):
        for row in rows:
            print(f"[audit] slots {label} {row['size']}: full {row['full']}/{row['full_limit']}, "
                  f"light {row['light']}/{row['light_limit']}"
                  + (" OVER_CAPACITY" if row["over"] else ""))
    print(f"[audit] masters: {m['masters_checked']} checked in {m['deployed_plugins']} plugins; "
          f"fresh unresolved {len(m['unresolved'])}; unverified source choices "
          f"{len(m['unverified_consumers'])}; no header evidence "
          f"{len(m['declared_not_deployed'])}; generated "
          f"{len(m['generated_unverified'])}")
    print(f"[audit] fresh sources: downloaded {m['fresh_downloadable_entries']}; "
          f"owner-local absent {len(m['absent_owner_local_entries'])}")
    for row in m["unresolved"]:
        print(f"[audit] unresolved master: {row['mod']} {row['plugin']} -> {row['master']}: {row['reason']}")
    for row in m["declared_not_deployed"]:
        print(f"[audit] missing header proof: {row['mod']} {row['plugin']}")
    for row in m["generated_unverified"]:
        print(f"[audit] generated output not proven: {row['mod']}")
    for prompt in p["prompts"]:
        print(f"[audit] first-run {prompt['id']}: "
              + ("handled" if prompt["handled"] else "UNHANDLED")
              + ("" if prompt.get("applies", True) else " (not present)")
              + (": " + prompt.get("reason", "") if not prompt["handled"] else ""))
    for key in p["unregistered_keys"]:
        print("[audit] unregistered first-run key: " + key)
    r, d, dll = s["requirements"], s["duplicates"], s["dlls"]
    nexus = r["nexus"]
    print(f"[audit] requirements: catalogue links missing {len(r['catalogue_missing'])}; "
          + (f"nexus audit ERROR {nexus['error']}" if "error" in nexus else
             f"nexus blocked {len(nexus['blocked'])}, unverified {len(nexus['unverified'])}, "
             f"auto-added {len(nexus['auto_added'])}, review {len(nexus['review'])}"))
    for row in r["catalogue_missing"]:
        print(f"[audit] requirement missing: {row['mod']} {row['field']} -> {row['target']}")
    for name in (nexus.get("blocked", []) + nexus.get("unverified", []) + nexus.get("auto_added", [])
                 + nexus.get("keep_last_good", [])):
        print("[audit] requirement not closed: " + name)
    print(f"[audit] duplicates: hard {len(d['hard_conflicts'])}; above {report['verified_max']} "
          f"{len(d['overlaps_above_verified'])}; reviewed {len(d['overlaps_reviewed'])}; "
          f"baseline {len(d['baseline_overlaps'])}")
    for row in d["hard_conflicts"]:
        print(f"[audit] exclusive {row['group']}: " + ", ".join(row["mods"]))
    for row in d["overlaps_above_verified"]:
        print(f"[audit] duplicate function {row['group']}: {row['mod']} with " + ", ".join(row["with"]))
    print(f"[audit] SKSE DLLs {dll['runtime']}: {dll['winners_checked']} winners, "
          f"failed {len(dll['failures'])}, from archives {len(dll['inspected_from_archive'])}, "
          f"uninspected {len(dll['uninspected'])}, "
          f"unsupported selected {len(dll['runtime_unsupported_selected'])}")
    for row in dll["failures"]:
        print(f"[audit] DLL {row['status']}: {row['mod']} {row['dll']}: {row['reason']}")
    for row in dll["uninspected"]:
        print(f"[audit] DLL uninspected: {row['mod']}: {row['reason']}")
    for row in dll["runtime_unsupported_selected"]:
        print(f"[audit] runtime unsupported selected: {row['name']}")
    print(f"[audit] tiers above {report['verified_max']}: UNVERIFIED")
    print(f"[audit] result {report['result']}")

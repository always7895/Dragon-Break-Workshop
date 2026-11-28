"""Start-of-run redundancy check: bounded retention of toolkit-owned leftovers.

Runs first in every go, verify and update. Metadata only, so it takes seconds.
Deletes only inside folders the toolkit owns (QA evidence, backups, runner logs,
its own TEMP folders, empty mod folders, the stale-overwrite quarantine) and
records everything in <profile>/modops-lean.json. Orphaned generator outputs,
superseded mods and unreferenced archives are reported with sizes, never deleted.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
import time
from pathlib import Path

SCHEMA = "modops.lean.v1"
KEEP_QA_RUNS = 3
KEEP_SNAPSHOTS = 3
KEEP_SAVES = 5
KEEP_RUNNER = 20
TEMP_MAX_AGE = 86400
RUN_NAME = re.compile(r"\d{8}-\d{6}")
RUNNER_FILE = re.compile(r"(run-[0-9A-Za-z-]+)\.(log|exit)\Z")
BACKUP_REF = re.compile(r"(?:snapshot|saves)-\d{8}T\d{6}Z-[0-9a-f]{6}", re.IGNORECASE)
TEMP_PREFIXES = ("fresh-bootstrap-", "modops-")


def _link(path):
    return path.is_symlink() or getattr(path, "is_junction", lambda: False)()


def _inside(path, root):
    try:
        return Path(os.path.realpath(path)).is_relative_to(Path(os.path.realpath(root)))
    except (OSError, ValueError):
        return False


def _measure(path):
    """(files, bytes) of a file or tree, from metadata only."""
    try:
        if path.is_file() or _link(path):
            return 1, path.lstat().st_size
        files = size = 0
        for base, _dirs, names in os.walk(path):
            for name in names:
                try:
                    size += os.lstat(os.path.join(base, name)).st_size
                    files += 1
                except OSError:
                    pass
        return files, size
    except OSError:
        return 0, 0


class _Run:
    def __init__(self, dry):
        self.dry = dry
        self.removed = []
        self.failed = []
        self.kept = {}
        self.files = 0
        self.bytes = 0

    def remove(self, path, root, rule):
        """Delete `path` only when it lies strictly inside `root`; never follow links."""
        path = Path(path)
        if _link(path) or not _inside(path.parent, root) or                 Path(os.path.realpath(path)) == Path(os.path.realpath(root)):
            self.failed.append({"path": str(path), "rule": rule, "error": "OUTSIDE_OWNED_ROOT"})
            return False
        files, size = _measure(path)
        if not self.dry:
            try:
                if _link(path) or path.is_file():
                    path.unlink()
                else:
                    shutil.rmtree(path, onerror=_unlock)
                if path.exists():
                    raise OSError("still present")
            except OSError as exc:
                self.failed.append({"path": str(path), "rule": rule, "error": type(exc).__name__})
                return False
        self.removed.append({"path": str(path), "rule": rule, "files": files, "bytes": size})
        self.files += files
        self.bytes += size
        return True


def _unlock(func, target, _exc):
    os.chmod(target, 0o700)
    func(target)


def _newest(paths, key):
    return sorted(paths, key=key, reverse=True)


def qa_pass(run_dir):
    try:
        data = json.loads((run_dir / "modops-world.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return isinstance(data, dict) and data.get("status") == "PASS"


def qa_run_victims(root, keep=KEEP_QA_RUNS):
    """Old <root>/<YYYYMMDD-HHMMSS> run folders: keep the newest `keep` and the newest PASS."""
    try:
        runs = _newest((p for p in root.iterdir()
                        if p.is_dir() and not _link(p) and RUN_NAME.fullmatch(p.name)),
                       lambda p: p.name)
    except OSError:
        return [], []
    protected = set(runs[:keep])
    for run in runs:
        if qa_pass(run):
            protected.add(run)
            break
    return [p for p in runs if p not in protected], sorted(protected, key=lambda p: p.name)


def referenced_backup_names(ctx):
    """Backup folder names mentioned by any small receipt or report JSON, or in flight."""
    names = set()
    folders = [ctx.profile_dir, ctx.backup, ctx.mo2 / "modops"]
    for folder in folders:
        try:
            files = [p for p in folder.glob("*.json") if p.is_file() and not _link(p)]
        except OSError:
            continue
        for path in files:
            try:
                if path.stat().st_size > 4_000_000:
                    continue
                text = path.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            names.update(m.group(0).casefold() for m in BACKUP_REF.finditer(text))
    for extra in getattr(ctx, "_extra_snapshots", ()) or ():
        names.add(Path(extra).name.casefold())
    budget = getattr(ctx, "_go_launch_budget", None)
    if budget is not None and getattr(budget, "backup", None):
        names.add(Path(budget.backup).name.casefold())
    names.update(str(k).casefold() for k in getattr(ctx, "_backup_completions", {}) or {})
    return names


def backup_victims(ctx):
    """Old snapshot-*/saves-* folders: newest 3 snapshots, newest 5 saves, plus referenced."""
    victims, kept = [], {}
    if not ctx.backup.is_dir():
        return victims, kept
    referenced = referenced_backup_names(ctx)
    for prefix, keep in (("snapshot-", KEEP_SNAPSHOTS), ("saves-", KEEP_SAVES)):
        folders = _newest((p for p in ctx.backup.iterdir()
                           if p.is_dir() and not _link(p) and p.name.startswith(prefix)),
                          lambda p: p.name)
        kept[prefix.rstrip("-")] = 0
        for index, folder in enumerate(folders):
            if index < keep or folder.name.casefold() in referenced:
                kept[prefix.rstrip("-")] += 1
            else:
                victims.append(folder)
    return victims, kept


def runner_victims(runner, keep=KEEP_RUNNER):
    groups = {}
    try:
        for path in runner.iterdir():
            match = RUNNER_FILE.fullmatch(path.name)
            if match and path.is_file() and not _link(path):
                groups.setdefault(match.group(1), []).append(path)
    except OSError:
        return [], 0
    ordered = _newest(groups, lambda stem: (max(_mtime(p) for p in groups[stem]), stem))
    return [p for stem in ordered[keep:] for p in groups[stem]], min(len(ordered), keep)


def _mtime(path):
    try:
        return path.stat().st_mtime
    except OSError:
        return 0


def temp_victims(temp, now, max_age=TEMP_MAX_AGE):
    victims = []
    try:
        for path in temp.iterdir():
            if (path.name.startswith(TEMP_PREFIXES) and path.is_dir() and not _link(path)
                    and now - _mtime(path) > max_age):
                victims.append(path)
    except OSError:
        pass
    return victims


def _listed_mods(ctx):
    names = set()
    try:
        lists = list((ctx.mo2 / "profiles").glob("*/modlist.txt"))
    except OSError:
        return names
    for path in lists:
        try:
            for line in path.read_text(encoding="utf-8-sig", errors="ignore").splitlines():
                if line[:1] in "+-":
                    names.add(line[1:].strip().casefold())
        except OSError:
            pass
    return names


def empty_mod_victims(ctx, keep_names):
    mods = ctx.mo2 / "mods"
    keep_names = set(keep_names) | _listed_mods(ctx)
    victims = []
    try:
        for folder in sorted(mods.iterdir()):
            if (folder.is_dir() and not _link(folder)
                    and folder.name.casefold() not in keep_names
                    and not any(True for _ in folder.iterdir())):
                victims.append(folder)
    except OSError:
        pass
    return victims


def _catalogue_keep(ctx, entries=None):
    import modops
    try:
        entries = list(entries) if entries is not None else modops.read_catalogue(ctx)
    except Exception:
        return None, None
    keep = {e["name"].casefold() for e in entries}
    return entries, keep


def orphan_report(ctx, entries):
    """Report-only: unreferenced mod folders and archives, with sizes where cheap."""
    report = {"mods": [], "archives": []}
    if entries is None:
        return report
    try:
        import modops
        _keep, _ka, victims = modops._prune_plan(ctx, entries, True)
    except Exception:
        return report
    report["mods"] = [Path(p).name for p in victims.get("mods", [])]
    for path in victims.get("archives", []):
        try:
            report["archives"].append({"name": Path(path).name, "bytes": Path(path).stat().st_size})
        except OSError:
            pass
    return report


def default_service_queue():
    """The launcher's default service queue (ServiceOptions in tools/launcher/Service.cs)."""
    local = os.environ.get("LOCALAPPDATA")
    return Path(local) / "DragonBreak" / "runner" if local else None


def default_runner(ctx):
    """The verification service queue whose run logs lean trims: runner_dir, else the configured
    service.queue, else the launcher's default queue for the default (bootstrap) MO2 install."""
    import modops
    settings = ctx.local_settings if isinstance(ctx.local_settings, dict) else {}
    configured = os.environ.get("MODOPS_RUNNER_DIR") or settings.get("runner_dir")
    if configured:
        return Path(configured) if str(configured).casefold() not in ("off", "none") else None
    service = settings.get("service")
    queue = service.get("queue") if isinstance(service, dict) else None
    if isinstance(queue, str) and queue.strip():
        return Path(queue)
    if os.path.normcase(os.path.abspath(ctx.mo2)) == os.path.normcase(
            os.path.abspath(modops.default_mo2_root())):
        return default_service_queue()
    return None


def run(ctx, *, dry=None, now=None, runner_dir="auto", temp_dir=None, protect=(),
        entries=None):
    """One fast pass. Never raises for a failed delete; returns the report dict."""
    dry = bool(ctx.dry) if dry is None else dry
    stamp = time.time() if now is None else now
    state = _Run(dry)
    protected = {Path(p).name.casefold() for p in protect}

    def drop(paths, root, rule):
        for path in paths:
            if path.name.casefold() in protected:
                state.kept[rule + "_protected"] = state.kept.get(rule + "_protected", 0) + 1
                continue
            state.remove(path, root, rule)

    # 1. QA evidence folders.
    profiles = ctx.mo2 / "profiles"
    kept_qa = 0
    try:
        profile_dirs = [p for p in profiles.iterdir() if p.is_dir() and not _link(p)]
    except OSError:
        profile_dirs = []
    for profile in profile_dirs:
        root = profile / "modops-worldqa"
        victims, kept = qa_run_victims(root)
        kept_qa += len(kept)
        drop(victims, root, "qa_evidence")
    state.kept["qa_runs"] = kept_qa
    # 2. Runner logs.
    runner = default_runner(ctx) if runner_dir == "auto" else (
        Path(runner_dir) if runner_dir else None)
    if runner is not None and runner.is_dir():
        victims, kept = runner_victims(runner)
        state.kept["runner_runs"] = kept
        drop(victims, runner, "runner_log")
    # 3 and 4. Snapshots and save backups.
    victims, kept = backup_victims(ctx)
    state.kept.update({"snapshots": kept.get("snapshot", 0), "save_backups": kept.get("saves", 0)})
    drop(victims, ctx.backup, "backup")
    # 5. Stale toolkit TEMP folders.
    temp = Path(temp_dir) if temp_dir else Path(tempfile.gettempdir())
    drop(temp_victims(temp, stamp), temp, "temp")
    # 6. Stale-overwrite quarantine: expire entries, remove the mod once empty.
    try:
        import modops_overwrite
        cleaned = modops_overwrite.cleanup(ctx, dry_run=dry, now=stamp)
    except OSError:
        cleaned = {"files": 0, "bytes": 0, "mod_removed": False}
    if cleaned["files"]:
        state.removed.append({"path": str(ctx.mo2 / "mods" / modops_overwrite.QUARANTINE_MOD),
                              "rule": "overwrite_quarantine", "files": cleaned["files"],
                              "bytes": cleaned["bytes"]})
        state.files += cleaned["files"]
        state.bytes += cleaned["bytes"]
    # 7. Empty mod folders nothing references; orphans are only reported.
    entries, keep_names = _catalogue_keep(ctx, entries)
    if keep_names is not None:
        import modops
        from modops_translate import FILL_MOD
        from modops_fonts import FONT_MOD
        keep_all = set(keep_names) | {"skse scripts", FILL_MOD.casefold(), FONT_MOD.casefold(),
                                      "modops - cht lstring repair", "modops - face forward",
                                      "modops - conflict patch"}
        for configured in (modops._configured_grass_output(ctx),
                           modops._configured_synthesis_output(ctx)):
            if configured:
                keep_all.add(configured.casefold())
        mods = ctx.mo2 / "mods"
        victims = [p for p in empty_mod_victims(ctx, keep_all)
                   if not p.name.endswith("_separator")]
        drop(victims, mods, "empty_mod")
    orphans = orphan_report(ctx, entries)
    report = {
        "schema": SCHEMA, "dry_run": dry, "removed_files": state.files,
        "removed_bytes": state.bytes, "removed": state.removed, "failed": state.failed,
        "kept": state.kept, "orphans_reported": orphans,
        "overwrite_quarantine": cleaned}
    if ctx.profile_dir.is_dir() and not dry:
        import modops
        try:
            modops.write_json(ctx.profile_dir / "modops-lean.json", report)
        except OSError:
            pass
    verb = "would remove" if dry else "removed"
    kept_text = ", ".join(f"{k} {v}" for k, v in sorted(state.kept.items())) or "nothing"
    print(f"[lean] {verb} {state.files} files ({state.bytes / 1048576:.1f} MB); kept {kept_text}")
    if orphans["mods"] or orphans["archives"]:
        total = sum(a["bytes"] for a in orphans["archives"])
        print(f"[lean] report only: {len(orphans['mods'])} orphan mod folders, "
              f"{len(orphans['archives'])} unreferenced archives ({total / 1048576:.1f} MB)")
    return report

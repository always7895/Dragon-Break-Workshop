"""Start-of-run redundancy check: bounded retention of toolkit-owned leftovers."""
from __future__ import annotations
import os, re, shutil, tempfile, time
from pathlib import Path
from modops_shared import read_json_or
SCHEMA = "modops.lean.v1"
KEEP_QA_RUNS, KEEP_SNAPSHOTS, KEEP_SAVES, KEEP_RUNNER, TEMP_MAX_AGE = 3, 3, 5, 20, 86400
RUN_NAME = re.compile(r"\d{8}-\d{6}")
RUNNER_FILE = re.compile(r"(run-[0-9A-Za-z-]+)\.(log|exit)\Z")
BACKUP_REF = re.compile(r"(?:snapshot|saves)-\d{8}T\d{6}Z-[0-9a-f]{6}", re.IGNORECASE)
TEMP_PREFIXES = ("fresh-bootstrap-", "modops-")
def _link(path): return path.is_symlink() or getattr(path, "is_junction", lambda: False)()
def _inside(path, root):
    try: return Path(os.path.realpath(path)).is_relative_to(Path(os.path.realpath(root)))
    except (OSError, ValueError): return False
def _measure(path):
    try:
        if path.is_file() or _link(path): return 1, path.lstat().st_size
        files = size = 0
        for base, _, names in os.walk(path):
            for name in names:
                try:
                    size += os.lstat(os.path.join(base, name)).st_size
                    files += 1
                except OSError: pass
        return files, size
    except OSError: return 0, 0
class _Run:
    def __init__(self, dry): self.dry, self.removed, self.failed, self.kept, self.files, self.bytes = dry, [], [], {}, 0, 0
    def remove(self, path, root, rule):
        path = Path(path)
        if _link(path) or not _inside(path.parent, root) or Path(os.path.realpath(path)) == Path(os.path.realpath(root)):
            self.failed.append({"path": str(path), "rule": rule, "error": "OUTSIDE_OWNED_ROOT"})
            return False
        files, size = _measure(path)
        if not self.dry:
            try:
                if _link(path) or path.is_file(): path.unlink()
                else: shutil.rmtree(path, onerror=_unlock)
                if path.exists(): raise OSError("still present")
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
def _newest(paths, key): return sorted(paths, key=key, reverse=True)
def qa_pass(run_dir):
    data = read_json_or(run_dir / "modops-world.json", None)
    return isinstance(data, dict) and data.get("status") == "PASS"
def qa_run_victims(root, keep=KEEP_QA_RUNS):
    try: runs = _newest((p for p in root.iterdir() if p.is_dir() and not _link(p) and RUN_NAME.fullmatch(p.name)), lambda p: p.name)
    except OSError: return [], []
    protected = set(runs[:keep])
    for run in runs:
        if qa_pass(run):
            protected.add(run)
            break
    return [p for p in runs if p not in protected], sorted(protected, key=lambda p: p.name)
def referenced_backup_names(ctx):
    names = set()
    for folder in (ctx.profile_dir, ctx.backup, ctx.mo2 / "modops"):
        try: files = [p for p in folder.glob("*.json") if p.is_file() and not _link(p)]
        except OSError: continue
        for path in files:
            try:
                if path.stat().st_size <= 4_000_000: names.update(m.group(0).casefold() for m in BACKUP_REF.finditer(path.read_text(encoding="utf-8", errors="ignore")))
            except OSError: continue
    names.update(Path(e).name.casefold() for e in getattr(ctx, "_extra_snapshots", ()) or ())
    if (b := getattr(ctx, "_go_launch_budget", None)) is not None and getattr(b, "backup", None): names.add(Path(b.backup).name.casefold())
    names.update(str(k).casefold() for k in getattr(ctx, "_backup_completions", {}) or {})
    return names
def _mtime_ns(path):
    try: return path.stat().st_mtime_ns
    except OSError: return 0
def _backup_key(path):
    stem = path.name.rsplit("-", 1)[0] if "-" in path.name else path.name
    return (stem, max(_mtime_ns(path), _mtime_ns(path / "manifest.json")), path.name)
def backup_victims(ctx):
    victims, kept = [], {}
    if not ctx.backup.is_dir(): return victims, kept
    referenced = referenced_backup_names(ctx)
    for prefix, keep in (("snapshot-", KEEP_SNAPSHOTS), ("saves-", KEEP_SAVES)):
        folders, kname = _newest((p for p in ctx.backup.iterdir() if p.is_dir() and not _link(p) and p.name.startswith(prefix)), _backup_key), prefix.rstrip("-")
        kept[kname] = 0
        for idx, folder in enumerate(folders):
            if idx < keep or folder.name.casefold() in referenced: kept[kname] += 1
            else: victims.append(folder)
    return victims, kept
def runner_victims(runner, keep=KEEP_RUNNER):
    groups = {}
    try:
        for path in runner.iterdir():
            if (m := RUNNER_FILE.fullmatch(path.name)) and path.is_file() and not _link(path): groups.setdefault(m.group(1), []).append(path)
    except OSError: return [], 0
    ordered = _newest(groups, lambda s: (max(_mtime(p) for p in groups[s]), s))
    return [p for s in ordered[keep:] for p in groups[s]], min(len(ordered), keep)
def _mtime(path):
    try: return path.stat().st_mtime
    except OSError: return 0
def temp_victims(temp, now, max_age=TEMP_MAX_AGE):
    try: return [p for p in temp.iterdir() if p.name.startswith(TEMP_PREFIXES) and p.is_dir() and not _link(p) and now - _mtime(p) > max_age]
    except OSError: return []
def _listed_mods(ctx):
    names = set()
    try: lists = list((ctx.mo2 / "profiles").glob("*/modlist.txt"))
    except OSError: return names
    for path in lists:
        try:
            for line in path.read_text(encoding="utf-8-sig", errors="ignore").splitlines():
                if line[:1] in "+-": names.add(line[1:].strip().casefold())
        except OSError: pass
    return names
def empty_mod_victims(ctx, keep_names):
    keep = set(keep_names) | _listed_mods(ctx)
    try: return [f for f in sorted((ctx.mo2 / "mods").iterdir()) if f.is_dir() and not _link(f) and f.name.casefold() not in keep and not any(True for _ in f.iterdir())]
    except OSError: return []
def _catalogue_keep(ctx, entries=None):
    import modops
    try:
        entries = list(entries) if entries is not None else modops.read_catalogue(ctx)
        return entries, {e["name"].casefold() for e in entries}
    except Exception: return None, None
def orphan_report(ctx, entries):
    report = {"mods": [], "archives": []}
    if entries is None: return report
    try:
        import modops
        _, _, victims = modops._prune_plan(ctx, entries, True)
    except Exception: return report
    report["mods"] = [Path(p).name for p in victims.get("mods", [])]
    for path in victims.get("archives", []):
        try: report["archives"].append({"name": Path(path).name, "bytes": Path(path).stat().st_size})
        except OSError: pass
    return report
def default_service_queue():
    local = os.environ.get("LOCALAPPDATA")
    return Path(local) / "DragonBreak" / "runner" if local else None
def default_runner(ctx):
    import modops
    settings = ctx.local_settings if isinstance(ctx.local_settings, dict) else {}
    configured = os.environ.get("MODOPS_RUNNER_DIR") or settings.get("runner_dir")
    if configured: return Path(configured) if str(configured).casefold() not in ("off", "none") else None
    queue = (settings.get("service") or {}).get("queue") if isinstance(settings.get("service"), dict) else None
    if isinstance(queue, str) and queue.strip(): return Path(queue)
    return default_service_queue() if os.path.normcase(os.path.abspath(ctx.mo2)) == os.path.normcase(os.path.abspath(modops.default_mo2_root())) else None
def run(ctx, *, dry=None, now=None, runner_dir="auto", temp_dir=None, protect=(), entries=None):
    dry = bool(ctx.dry) if dry is None else dry
    stamp, state, protected = time.time() if now is None else now, _Run(dry), {Path(p).name.casefold() for p in protect}
    def drop(paths, root, rule):
        for p in paths:
            if p.name.casefold() in protected: state.kept[rule + "_protected"] = state.kept.get(rule + "_protected", 0) + 1
            else: state.remove(p, root, rule)
    kept_qa = 0
    try: profile_dirs = [p for p in (ctx.mo2 / "profiles").iterdir() if p.is_dir() and not _link(p)]
    except OSError: profile_dirs = []
    for profile in profile_dirs:
        root = profile / "modops-worldqa"
        victims, kept = qa_run_victims(root)
        kept_qa += len(kept)
        drop(victims, root, "qa_evidence")
    state.kept["qa_runs"] = kept_qa
    runner = default_runner(ctx) if runner_dir == "auto" else (Path(runner_dir) if runner_dir else None)
    if runner is not None and runner.is_dir():
        victims, kept = runner_victims(runner)
        state.kept["runner_runs"] = kept
        drop(victims, runner, "runner_log")
    victims, kept = backup_victims(ctx)
    state.kept.update({"snapshots": kept.get("snapshot", 0), "save_backups": kept.get("saves", 0)})
    drop(victims, ctx.backup, "backup")
    temp = Path(temp_dir) if temp_dir else Path(tempfile.gettempdir())
    drop(temp_victims(temp, stamp), temp, "temp")
    try:
        import modops_overwrite
        cleaned = modops_overwrite.cleanup(ctx, dry_run=dry, now=stamp)
    except OSError: cleaned = {"files": 0, "bytes": 0, "mod_removed": False}
    if cleaned["files"]:
        state.removed.append({"path": str(ctx.mo2 / "mods" / modops_overwrite.QUARANTINE_MOD), "rule": "overwrite_quarantine", "files": cleaned["files"], "bytes": cleaned["bytes"]})
        state.files += cleaned["files"]
        state.bytes += cleaned["bytes"]
    entries, keep_names = _catalogue_keep(ctx, entries)
    if keep_names is not None:
        import modops
        from modops_fonts import FONT_MOD
        from modops_translate import FILL_MOD
        keep_all = set(keep_names) | {"skse scripts", FILL_MOD.casefold(), FONT_MOD.casefold(), "modops - cht lstring repair", "modops - face forward", "modops - conflict patch"}
        for cfg in (modops._configured_grass_output(ctx), modops._configured_synthesis_output(ctx)):
            if cfg: keep_all.add(cfg.casefold())
        drop([p for p in empty_mod_victims(ctx, keep_all) if not p.name.endswith("_separator")], ctx.mo2 / "mods", "empty_mod")
    orphans = orphan_report(ctx, entries)
    report = {"schema": SCHEMA, "dry_run": dry, "removed_files": state.files, "removed_bytes": state.bytes, "removed": state.removed, "failed": state.failed, "kept": state.kept, "orphans_reported": orphans, "overwrite_quarantine": cleaned}
    if ctx.profile_dir.is_dir() and not dry:
        import modops
        try: modops.write_json(ctx.profile_dir / "modops-lean.json", report)
        except OSError: pass
    kept_text = ", ".join(f"{k} {v}" for k, v in sorted(state.kept.items())) or "nothing"
    print(f"[lean] {'would remove' if dry else 'removed'} {state.files} files ({state.bytes / 1048576:.1f} MB); kept {kept_text}")
    if orphans["mods"] or orphans["archives"]:
        print(f"[lean] report only: {len(orphans['mods'])} orphan mod folders, {len(orphans['archives'])} unreferenced archives ({sum(a['bytes'] for a in orphans['archives']) / 1048576:.1f} MB)")
    return report

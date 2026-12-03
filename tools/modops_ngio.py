from modops_stability import _try
"""Deterministic NGIO runtime grass-cache state machine."""
import datetime as dt, hashlib, re, shutil, subprocess, time
from pathlib import Path
from modops_shared import atomic_replace_bytes, hash_file, read_json_or, sha256_json, terminate_tree, write_json
TRIGGER, SCHEMA, STORE_NAME = "PrecacheGrass.txt", "modops.ngio-cache.v1", "ngio-grass"
CONSUMER = ("GrassConfig", "Use-grass-cache")
CONSUME = ((*CONSUMER, "true"), ("GrassConfig", "Extend-grass-distance", "true"))
ONLY_WORLDS = ("GrassConfig", "Only-pregenerate-world-spaces")
FALLBACK_KEYS = (("GrassConfig", "Use-grass-cache", "false"), ("GrassConfig", "Only-load-from-cache", "false"), ("GrassConfig", "Load-from-BSA", "true"))
DEFAULTS = {"budget_seconds": 7200, "max_restarts": 12, "stall_seconds": 600, "poll_seconds": 15, "no_progress_exits": 2}
CACHE_ENABLED_LINE, CACHE_INDEX_RE = "Grass Cache is Enabled", r"Indexed (\d+) grass cache files for (\d+) worldspaces"
_sha = hash_file
def _st(): return __import__("modops_stability")
def grass_dir(ctx): return ctx.mo2 / "overwrite" / "Grass"
def trigger_path(ctx): return ctx.game / TRIGGER
def store_root(ctx): return Path(base) / STORE_NAME if (base := getattr(ctx, "download_cache", None)) else None
def cgid_files(folder):
    folder, result = Path(folder), {}
    if not folder.is_dir(): return result
    for path in sorted(folder.iterdir()):
        if path.is_symlink() or not path.is_file() or path.suffix.casefold() != ".cgid": continue
        size = path.stat().st_size
        with path.open("rb") as s: hdr = s.read(4)
        if len(hdr) != 4 or ((hdr == b"\0" * 4) != (size == 4)): raise ValueError(f"truncated or invalid grass cache file: {path.name}")
        result[path.name] = {"sha256": _sha(path), "size": size}
    return result
def fingerprint(ctx):
    st = _st()
    try: return st._grass_inputs(ctx, st._grass_config(ctx))[0]
    except (OSError, ValueError, KeyError):
        data = {n: _sha(p) if (p := ctx.profile_dir / n).is_file() else None for n in ("modlist.txt", "plugins.txt")}
        data["game"] = str(ctx.game)
        return sha256_json(data)
def _ini_target(ctx): return Path(_st()._grass_consumer(ctx)["target"])
def _write_ini(ctx, changes, snapshot):
    st, path = _st(), _ini_target(ctx)
    if ctx.game is not None and path.resolve().is_relative_to((ctx.game / "Data").resolve()): raise ValueError(f"GrassControl.ini lives in game Data; edit by hand: {path}")
    text, encoding, bom = st._tune_text(path)
    for sec, key, val in changes: text = st._grass_set_flag(text, sec, key, val)
    if snapshot[0] is None: snapshot[0] = st._tune_snapshot(ctx, [path], None)
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_replace_bytes(path, bom + text.encode(encoding))
    return path
def _ini_value(ctx, section, key):
    st = _st()
    return st._grass_ini_values(st._tune_text(_ini_target(ctx))[0]).get((section.casefold(), key.casefold()))
def _store_entry(ctx, fp):
    if (root := store_root(ctx)) is None: return None
    entry = root / fp
    manifest = read_json_or(entry / "manifest.json", encoding="utf-8")
    if not isinstance(manifest, dict) or manifest.get("schema") != SCHEMA or manifest.get("status") != "COMPLETE" or manifest.get("fingerprint") != fp or not manifest.get("files"): return None
    try:
        if cgid_files(entry / "Grass") != manifest["files"]: return None
    except (OSError, ValueError): return None
    return entry, manifest
def claim_cache(ctx, fp, snapshot, *, apply=True):
    if (found := _store_entry(ctx, fp)) is None: return None
    entry, manifest = found
    report = {"state": "CACHE_CLAIMED" if apply else "CACHE_AVAILABLE", "status": "VERIFIED", "fingerprint": fp, "cgid_count": len(manifest["files"]), "source": str(entry), "runtime_evidence": "UNVERIFIED"}
    if not apply: return report
    target = grass_dir(ctx)
    local = _try(lambda: cgid_files(target), None, (OSError, ValueError))
    if local != manifest["files"]:
        if target.exists():
            prev = ctx.mo2 / "modops" / ("ngio-grass-prev-" + dt.datetime.now().strftime("%Y%m%d%H%M%S"))
            prev.parent.mkdir(parents=True, exist_ok=True)
            target.rename(prev)
            report["previous"] = str(prev)
        target.mkdir(parents=True)
        for name in manifest["files"]: shutil.copy2(entry / "Grass" / name, target / name)
        if cgid_files(target) != manifest["files"]: raise ValueError("claimed grass cache failed hash verification after copy")
    _write_ini(ctx, list(CONSUME), snapshot)
    trigger_path(ctx).unlink(missing_ok=True)
    report["consumer_enabled"] = _ini_value(ctx, *CONSUMER)
    return report
def _store_cache(ctx, fp, files):
    if (root := store_root(ctx)) is None: return None
    entry, staging = root / fp, root / (fp + ".partial")
    shutil.rmtree(staging, ignore_errors=True)
    (staging / "Grass").mkdir(parents=True)
    for name in files: shutil.copy2(grass_dir(ctx) / name, staging / "Grass" / name)
    if cgid_files(staging / "Grass") != files:
        shutil.rmtree(staging, ignore_errors=True)
        raise ValueError("stored grass cache failed hash verification")
    write_json(staging / "manifest.json", {"schema": SCHEMA, "status": "COMPLETE", "fingerprint": fp, "files": files, "at": dt.datetime.now(dt.timezone.utc).isoformat()}, indent=1)
    shutil.rmtree(entry, ignore_errors=True)
    staging.rename(entry)
    return str(entry)
def _default_launcher(ctx): return __import__("modops").launch(ctx, timeout=180, keep_open=True)
def _log_frozen(ctx, since):
    log = ctx.ini / "SKSE" / "NGIO-NG.log"
    return _try(lambda: log.stat().st_mtime >= since and 'appears to have frozen' in log.read_text(encoding='utf-8', errors='replace')[-20000:], False, OSError)
def cache_consumption_evidence(ctx, since=0.0):
    log = ctx.ini / "SKSE" / "NGIO-NG.log"
    try:
        if log.stat().st_mtime < since: return {"status": "UNVERIFIED", "reason": "NGIO log older than this launch"}
        text = log.read_text(encoding="utf-8", errors="replace")
    except OSError: return {"status": "UNVERIFIED", "reason": "NGIO log missing"}
    indexed, enabled = re.findall(CACHE_INDEX_RE, text), CACHE_ENABLED_LINE in text
    files, worlds = (int(indexed[-1][0]), int(indexed[-1][1])) if indexed else (0, 0)
    return {"status": "PASS" if enabled and files > 0 else "UNVERIFIED", "consumer_enabled_line": enabled, "indexed_files": files, "worldspaces": worlds}
def _fallback(ctx, snapshot, reason, trail, only_worlds_prev=None):
    changes = list(FALLBACK_KEYS) + ([(*ONLY_WORLDS, only_worlds_prev)] if only_worlds_prev is not None else [])
    write_error = _try(lambda: _write_ini(ctx, changes, snapshot) and None, exc=Exception, on_err=lambda e: f"{type(e).__name__}: {e}"[:300])
    trigger_error = _try(lambda: trigger_path(ctx).unlink(missing_ok=True) and None, exc=OSError, on_err=lambda e: f"{type(e).__name__}: {e}"[:300])
    mismatched = [key for sec, key, want in changes if (_try(lambda: _ini_value(ctx, sec, key), None, Exception) or "").strip().casefold() != str(want).strip().casefold()]
    partial = _try(lambda: len(cgid_files(grass_dir(ctx))), None, (OSError, ValueError))
    consumer = _try(lambda: _ini_value(ctx, *CONSUMER), None, Exception)
    report = {"state": "FALLBACK_LIVE_GRASS", "status": "FALLBACK", "reason": reason, "partial_cgid_count": partial, "restarts": trail.get("restarts", 0), "launches": trail.get("launches", 0), "last_error": trail.get("last_error"), "trigger_present": trigger_path(ctx).exists(), "consumer": consumer, "runtime_evidence": "UNVERIFIED"}
    if write_error or mismatched or trigger_error or report["trigger_present"]: report.update(state="FALLBACK_UNSAFE", status="BLOCKED", blocker="FALLBACK_NOT_APPLIED", retry_ready=False, unsafe="grass cache consumer may still be enabled or trigger left behind", write_error=write_error, trigger_error=trigger_error, unverified_flags=mismatched)
    return report
def _default_stop(pids): [terminate_tree(pid, runner=subprocess.run, text=True, timeout=20) for pid in sorted(pids) if pid > 0]
def _default_owned_game(ctx): return {int(p) for p in (getattr(ctx, "_last_game_launch", None) or {}).get("owned_game_pids", []) if int(p) > 0}
def _default_owned_mo2(ctx): return int(pid) if (pid := (getattr(ctx, "_last_game_launch", None) or {}).get("mo2_pid")) else None
def ngio_runtime(ctx, *, execute=False, only_worlds=None, launcher=None, idle=None, skyrim_pids=None, stop=None, mo2_running=None, frozen=None, owned_game=None, owned_mo2=None, stop_mo2=None, clock=time.monotonic, sleep=time.sleep, **limits):
    cfg, st, fp, snapshot = {**DEFAULTS, **{k: v for k, v in limits.items() if v is not None}}, _st(), fingerprint(ctx), [None]
    if not execute: return claim_cache(ctx, fp, snapshot, apply=False) or {"state": "NEEDS_GENERATION", "status": "NEEDS_PRECACHE", "fingerprint": fp, "runtime_evidence": "UNVERIFIED", "note": "no verified cache in the E: store; run grass --runtime --execute"}
    (idle or st._grass_idle)(ctx)
    if (claimed := claim_cache(ctx, fp, snapshot)) is not None: return claimed
    launcher, pids, stop = launcher or _default_launcher, skyrim_pids or st.skyrim_pids, stop or _default_stop
    owned_game, owned_mo2, stop_mo2, frozen = owned_game or _default_owned_game, owned_mo2 or _default_owned_mo2, stop_mo2 or _default_stop, frozen or _log_frozen
    if mo2_running is None: from modops_worldqa import mo2_running
    trail, previous_worlds = {"restarts": 0, "launches": 0}, (_ini_value(ctx, *ONLY_WORLDS) if only_worlds else None)
    _write_ini(ctx, [(*CONSUMER, "true"), ("GrassConfig", "Only-load-from-cache", "false")] + ([(*ONLY_WORLDS, ";".join(only_worlds))] if only_worlds else []), snapshot)
    def fail(why, **extra):
        trigger_path(ctx).unlink(missing_ok=True)
        report = _fallback(ctx, snapshot, why, trail, previous_worlds if only_worlds else None)
        report.update(extra)
        return report
    safe_files = lambda: _try(lambda: cgid_files(grass_dir(ctx)), None, (ValueError, OSError))
    def stop_owned(before):
        current = set(pids()) - before
        if (mine := current & set(owned_game(ctx))): stop(mine)
        return current - mine
    def settle_mo2():
        for _ in range(24):
            if not mo2_running(): return True
            sleep(5)
        if (pid := owned_mo2(ctx)):
            stop_mo2({pid})
            for _ in range(6):
                if not mo2_running(): return True
                sleep(5)
        return False
    try:
        trigger_path(ctx).write_text("", encoding="utf-8")
        deadline, idle_exits = clock() + cfg["budget_seconds"], 0
        while True:
            if clock() >= deadline: return fail("generation budget exhausted")
            if trail["launches"] > cfg["max_restarts"]: return fail("restart limit reached")
            before_files, before, started_wall, leftover, timed_out = set(safe_files() or {}), set(pids()), time.time(), set(), False
            trail["launches"] += 1
            try: launcher(ctx)
            except Exception as exc: leftover, trail["last_error"] = stop_owned(before), f"{type(exc).__name__}: {exc}"[:300]
            else:
                last_change, seen = clock(), len(before_files)
                while set(pids()) - before:
                    if clock() >= deadline:
                        timed_out, leftover = True, stop_owned(before)
                        break
                    count = len(cur) if (cur := safe_files()) is not None else seen
                    if count != seen: seen, last_change = count, clock()
                    if clock() - last_change >= cfg["stall_seconds"]:
                        trail["last_error"], leftover = "no new cgid file within the stall window", stop_owned(before)
                        break
                    sleep(cfg["poll_seconds"])
            if leftover: return fail("unowned SkyrimSE.exe process present; not terminated", blocker="UNOWNED_SKYRIM_PROCESS", unowned_pids=sorted(leftover))
            if not settle_mo2(): return fail("MO2 did not exit after the game", blocker="MO2_STILL_RUNNING", retry_ready=False)
            if timed_out: return fail("generation budget exhausted")
            if (files := safe_files()) is None: return fail("partial or unreadable .cgid after the game exited")
            progressed = set(files) - before_files
            if not trigger_path(ctx).exists():
                if not files: return fail("NGIO finished without producing any .cgid")
                stored = _store_cache(ctx, fp if not only_worlds else fp + "-" + hashlib.sha256(";".join(only_worlds).encode()).hexdigest()[:8], files)
                _write_ini(ctx, [(*ONLY_WORLDS, previous_worlds or "")] if only_worlds else list(CONSUME), snapshot)
                return {"state": "GENERATED", "status": "VERIFIED", "fingerprint": fp, "cgid_count": len(files), "stored": stored, "restarts": trail["restarts"], "launches": trail["launches"], "trigger_cleared": not trigger_path(ctx).exists(), "consumer": _ini_value(ctx, *CONSUMER), "runtime_evidence": "UNVERIFIED"}
            idle_exits = 0 if progressed else idle_exits + 1
            trail["frozen_seen"] = bool(frozen(ctx, started_wall)) or trail.get("frozen_seen", False)
            if idle_exits >= cfg["no_progress_exits"]: return fail("inconclusive: NGIO exited repeatedly without progress and without removing the trigger")
            trail["restarts"] += 1
    except BaseException as exc:
        reason = f"terminal error: {type(exc).__name__}: {exc}"[:300]
        report = _try(lambda: fail(reason), {'state': 'FALLBACK_UNSAFE', 'status': 'BLOCKED', 'reason': reason, 'blocker': 'FALLBACK_NOT_APPLIED', 'retry_ready': False, 'runtime_evidence': 'UNVERIFIED'}, Exception)
        if _try(lambda: mo2_running() and not settle_mo2(), False, Exception): report.update(blocker="MO2_STILL_RUNNING", retry_ready=False)
        if isinstance(exc, Exception): return report
        raise

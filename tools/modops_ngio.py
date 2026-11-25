"""Deterministic NGIO runtime grass-cache state machine.

States: CLAIM (verified cached .cgid from the E: cache) -> GENERATE (bounded real
NGIO generation through PrecacheGrass.txt with automatic restarts) -> FALLBACK
(live grass INI written back). Every run ends in exactly one terminal state:
CACHE_CLAIMED, GENERATED (both status VERIFIED) or FALLBACK_LIVE_GRASS.

Interface facts, read from NGIO-NG 2.0.3 and Grass Cache Helper NG 1.0.3 binaries:
the trigger is `PrecacheGrass.txt` next to SkyrimSE.exe; caches are written to
Data/Grass (Overwrite under MO2) as `<world>x<NNNN>y<NNNN>[.SEASON].cgid`; NGIO
resumes after a restart and logs "Grass generation appears to have frozen".
"""
import datetime as dt
import hashlib
import json
import os
import shutil
import time
from pathlib import Path

TRIGGER = "PrecacheGrass.txt"
SCHEMA = "modops.ngio-cache.v1"
STORE_NAME = "ngio-grass"
CONSUMER = ("GrassConfig", "Use-grass-cache")
# D3: a verified cache is consumed with extended distance. Only-load-from-cache stays with go's
# grass_apply_policy, which alone proves per-cell coverage for the current plugin set and also owns
# the grass fade distance (12000 only with a ready cache).
CONSUME = ((*CONSUMER, "true"), ("GrassConfig", "Extend-grass-distance", "true"))
ONLY_WORLDS = ("GrassConfig", "Only-pregenerate-world-spaces")
FALLBACK_KEYS = (("GrassConfig", "Use-grass-cache", "false"),
                 ("GrassConfig", "Only-load-from-cache", "false"),
                 ("GrassConfig", "Load-from-BSA", "true"))  # silences the empty-cache prompt
DEFAULTS = {"budget_seconds": 7200, "max_restarts": 12, "stall_seconds": 600,
            "poll_seconds": 15, "no_progress_exits": 2}


def _st():
    import modops_stability
    return modops_stability


def _sha(path):
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def grass_dir(ctx):
    return ctx.mo2 / "overwrite" / "Grass"


def trigger_path(ctx):
    return ctx.game / TRIGGER


def store_root(ctx):
    base = getattr(ctx, "download_cache", None)
    return Path(base) / STORE_NAME if base else None


def cgid_files(folder):
    """name -> {sha256,size} for valid flat .cgid files; a truncated file raises ValueError."""
    folder = Path(folder)
    result = {}
    if not folder.is_dir():
        return result
    for path in sorted(folder.iterdir()):
        if path.is_symlink() or not path.is_file() or path.suffix.casefold() != ".cgid":
            continue
        size = path.stat().st_size
        with path.open("rb") as stream:
            header = stream.read(4)
        if len(header) != 4 or ((header == b"\0" * 4) != (size == 4)):
            raise ValueError(f"truncated or invalid grass cache file: {path.name}")
        result[path.name] = {"sha256": _sha(path), "size": size}
    return result


def fingerprint(ctx):
    """Input identity: the offline grass input fingerprint, else load-order hashes only."""
    st = _st()
    try:
        return st._grass_inputs(ctx, st._grass_config(ctx))[0]
    except (OSError, ValueError, KeyError):
        data = {}
        for name in ("modlist.txt", "plugins.txt"):
            path = ctx.profile_dir / name
            data[name] = _sha(path) if path.is_file() else None
        data["game"] = str(ctx.game)
        return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def _ini_target(ctx):
    st = _st()
    return Path(st._grass_consumer(ctx)["target"])


def _write_ini(ctx, changes, snapshot):
    """Upsert keys in the winning GrassControl.ini through the snapshot-backed atomic writer."""
    st = _st()
    from modops_shared import atomic_replace_bytes
    path = _ini_target(ctx)
    if ctx.game is not None and path.resolve().is_relative_to((ctx.game / "Data").resolve()):
        raise ValueError(f"GrassControl.ini lives in game Data; edit by hand: {path}")
    text, encoding, bom = st._tune_text(path)
    for section, key, value in changes:
        text = st._grass_set_flag(text, section, key, value)
    if snapshot[0] is None:
        snapshot[0] = st._tune_snapshot(ctx, [path], None)
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_replace_bytes(path, bom + text.encode(encoding))
    return path


def _ini_value(ctx, section, key):
    st = _st()
    path = _ini_target(ctx)
    return st._grass_ini_values(st._tune_text(path)[0]).get((section.casefold(), key.casefold()))


def _store_entry(ctx, fp):
    root = store_root(ctx)
    if root is None:
        return None
    entry = root / fp
    try:
        manifest = json.loads((entry / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if (manifest.get("schema") != SCHEMA or manifest.get("status") != "COMPLETE"
            or manifest.get("fingerprint") != fp or not manifest.get("files")):
        return None
    try:
        if cgid_files(entry / "Grass") != manifest["files"]:
            return None
    except (OSError, ValueError):
        return None
    return entry, manifest


def claim_cache(ctx, fp, snapshot, *, apply=True):
    """Install a hash-verified cache from the E: store. None when nothing valid matches."""
    found = _store_entry(ctx, fp)
    if found is None:
        return None
    entry, manifest = found
    report = {"state": "CACHE_CLAIMED", "status": "VERIFIED", "fingerprint": fp,
              "cgid_count": len(manifest["files"]), "source": str(entry),
              "runtime_evidence": "UNVERIFIED"}
    if not apply:
        report["state"] = "CACHE_AVAILABLE"
        return report
    target = grass_dir(ctx)
    try:
        local = cgid_files(target)
    except (OSError, ValueError):
        local = None  # malformed local inventory is a mismatch: preserved below, never raised
    if local != manifest["files"]:
        if target.exists():
            previous = ctx.mo2 / "modops" / ("ngio-grass-prev-" + dt.datetime.now().strftime("%Y%m%d%H%M%S"))
            previous.parent.mkdir(parents=True, exist_ok=True)
            target.rename(previous)
            report["previous"] = str(previous)
        target.mkdir(parents=True)
        for name in manifest["files"]:
            shutil.copy2(entry / "Grass" / name, target / name)
        if cgid_files(target) != manifest["files"]:
            raise ValueError("claimed grass cache failed hash verification after copy")
    _write_ini(ctx, list(CONSUME), snapshot)
    trigger_path(ctx).unlink(missing_ok=True)
    report["consumer_enabled"] = _ini_value(ctx, *CONSUMER)
    return report


def _store_cache(ctx, fp, files):
    root = store_root(ctx)
    if root is None:
        return None
    entry = root / fp
    staging = root / (fp + ".partial")
    shutil.rmtree(staging, ignore_errors=True)
    (staging / "Grass").mkdir(parents=True)
    for name in files:
        shutil.copy2(grass_dir(ctx) / name, staging / "Grass" / name)
    if cgid_files(staging / "Grass") != files:
        shutil.rmtree(staging, ignore_errors=True)
        raise ValueError("stored grass cache failed hash verification")
    (staging / "manifest.json").write_text(json.dumps({
        "schema": SCHEMA, "status": "COMPLETE", "fingerprint": fp, "files": files,
        "at": dt.datetime.now(dt.timezone.utc).isoformat()}, indent=1, sort_keys=True),
        encoding="utf-8")
    shutil.rmtree(entry, ignore_errors=True)
    staging.rename(entry)
    return str(entry)


def _default_launcher(ctx):
    import modops
    return modops.launch(ctx, timeout=180, keep_open=True)


def _log_frozen(ctx, since):
    log = ctx.ini / "SKSE" / "NGIO-NG.log"
    try:
        if log.stat().st_mtime < since:
            return False
        return "appears to have frozen" in log.read_text(encoding="utf-8", errors="replace")[-20000:]
    except OSError:
        return False


CACHE_ENABLED_LINE = "Grass Cache is Enabled"
CACHE_INDEX_RE = r"Indexed (\d+) grass cache files for (\d+) worldspaces"


def cache_consumption_evidence(ctx, since=0.0):
    """In-game proof that NGIO read the cache, from SKSE/NGIO-NG.log (strings read from NGIO-NG 2.0.3).

    `Grass Cache is Enabled. PrecacheGrass.txt is not detected, assuming normal usage.` means the
    consumer is on; `Indexed N grass cache files for M worldspaces in X ms` means N .cgid files were
    found and indexed (N > 0 is the cache-hit proof). The log must be newer than `since`."""
    import re
    log = ctx.ini / "SKSE" / "NGIO-NG.log"
    try:
        if log.stat().st_mtime < since:
            return {"status": "UNVERIFIED", "reason": "NGIO log older than this launch"}
        text = log.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return {"status": "UNVERIFIED", "reason": "NGIO log missing"}
    indexed = re.findall(CACHE_INDEX_RE, text)
    enabled = CACHE_ENABLED_LINE in text
    files, worlds = (int(indexed[-1][0]), int(indexed[-1][1])) if indexed else (0, 0)
    return {"status": "PASS" if enabled and files > 0 else "UNVERIFIED",
            "consumer_enabled_line": enabled, "indexed_files": files, "worldspaces": worlds}


def _fallback(ctx, snapshot, reason, trail, only_worlds_prev=None):
    """Write the live-grass INI and report FALLBACK_LIVE_GRASS only after reading every flag back."""
    changes = list(FALLBACK_KEYS) + (
        [(*ONLY_WORLDS, only_worlds_prev)] if only_worlds_prev is not None else [])
    write_error = None
    try:
        _write_ini(ctx, changes, snapshot)
    except Exception as exc:
        write_error = f"{type(exc).__name__}: {exc}"[:300]
    trigger_error = None
    try:
        trigger_path(ctx).unlink(missing_ok=True)
    except OSError as exc:
        trigger_error = f"{type(exc).__name__}: {exc}"[:300]
    mismatched = []
    for section, key, want in changes:
        try:
            got = _ini_value(ctx, section, key)
        except Exception:
            got = None
        if (got or "").strip().casefold() != str(want).strip().casefold():
            mismatched.append(key)
    try:
        partial = len(cgid_files(grass_dir(ctx)))
    except (OSError, ValueError):
        partial = None
    try:
        consumer = _ini_value(ctx, *CONSUMER)
    except Exception:
        consumer = None
    report = {"state": "FALLBACK_LIVE_GRASS", "status": "FALLBACK", "reason": reason,
              "partial_cgid_count": partial, "restarts": trail.get("restarts", 0),
              "launches": trail.get("launches", 0), "last_error": trail.get("last_error"),
              "trigger_present": trigger_path(ctx).exists(),
              "consumer": consumer, "runtime_evidence": "UNVERIFIED"}
    if write_error or mismatched or trigger_error or report["trigger_present"]:
        report.update({"state": "FALLBACK_UNSAFE", "status": "BLOCKED",
                       "blocker": "FALLBACK_NOT_APPLIED", "retry_ready": False,
                       "unsafe": "grass cache consumer may still be enabled or trigger left behind",
                       "write_error": write_error, "trigger_error": trigger_error,
                       "unverified_flags": mismatched})
    return report


def _default_stop(pids):
    import subprocess
    from modops_shared import terminate_tree
    for pid in sorted(pids):
        if pid > 0:
            terminate_tree(pid, runner=subprocess.run, text=True, timeout=20)


def _default_owned_game(ctx):
    """SkyrimSE PIDs whose process-tree/object ownership modops.launch() verified.

    Only `owned_game_pids` counts (set from ManagedSkyrimProcess lineage); a merely
    observed `game_pids` entry from an unmanaged launch is never terminable."""
    info = getattr(ctx, "_last_game_launch", None) or {}
    return {int(p) for p in info.get("owned_game_pids", []) if int(p) > 0}


def _default_owned_mo2(ctx):
    info = getattr(ctx, "_last_game_launch", None) or {}
    pid = info.get("mo2_pid")
    return int(pid) if pid else None


def ngio_runtime(ctx, *, execute=False, only_worlds=None, launcher=None, idle=None,
                 skyrim_pids=None, stop=None, mo2_running=None, frozen=None,
                 owned_game=None, owned_mo2=None, stop_mo2=None,
                 clock=time.monotonic, sleep=time.sleep, **limits):
    """Run the state machine. Without execute: report the claim/generate decision, write nothing.

    Completion is affirmative only: NGIO itself removed PrecacheGrass.txt and every
    .cgid is intact. Every other exit (partial file, inconclusive exit, budget, restart
    limit, terminal error, stranded MO2) ends in the live-grass fallback INI.
    """
    cfg = {**DEFAULTS, **{k: v for k, v in limits.items() if v is not None}}
    st = _st()
    fp = fingerprint(ctx)
    snapshot = [None]
    if not execute:
        report = claim_cache(ctx, fp, snapshot, apply=False)
        return report or {"state": "NEEDS_GENERATION", "status": "NEEDS_PRECACHE",
                          "fingerprint": fp, "runtime_evidence": "UNVERIFIED",
                          "note": "no verified cache in the E: store; run grass --runtime --execute"}
    (idle or st._grass_idle)(ctx)
    claimed = claim_cache(ctx, fp, snapshot)
    if claimed is not None:
        return claimed
    launcher = launcher or _default_launcher
    pids = skyrim_pids or st.skyrim_pids
    stop = stop or _default_stop
    owned_game = owned_game or _default_owned_game
    owned_mo2 = owned_mo2 or _default_owned_mo2
    stop_mo2 = stop_mo2 or _default_stop
    if mo2_running is None:
        from modops_worldqa import mo2_running as _mo2_running
        mo2_running = _mo2_running
    frozen = frozen or _log_frozen
    trail = {"restarts": 0, "launches": 0}
    previous_worlds = _ini_value(ctx, *ONLY_WORLDS) if only_worlds else None
    changes = [(*CONSUMER, "true"), ("GrassConfig", "Only-load-from-cache", "false")]
    if only_worlds:
        changes.append((*ONLY_WORLDS, ";".join(only_worlds)))
    _write_ini(ctx, changes, snapshot)

    def fail(why, **extra):
        trigger_path(ctx).unlink(missing_ok=True)  # cleanup first, even if the INI write fails
        report = _fallback(ctx, snapshot, why, trail,
                           previous_worlds if only_worlds else None)
        report.update(extra)
        return report

    def safe_files():
        try:
            return cgid_files(grass_dir(ctx))
        except (ValueError, OSError):
            return None  # partial / unreadable file: NGIO may still be writing it

    def stop_owned(before):
        """Terminate only SkyrimSE PIDs proven to be started by this attempt."""
        current = set(pids()) - before
        mine = current & set(owned_game(ctx))
        if mine:
            stop(mine)
        return current - mine  # new but unproven PIDs are left alone

    def settle_mo2():
        """Wait for the MO2 that launch() started; stop only that proven instance."""
        for _ in range(24):
            if not mo2_running():
                return True
            sleep(5)
        pid = owned_mo2(ctx)
        if pid:
            stop_mo2({pid})
            for _ in range(6):
                if not mo2_running():
                    return True
                sleep(5)
        return False

    try:
        trigger_path(ctx).write_text("", encoding="utf-8")
        deadline = clock() + cfg["budget_seconds"]
        idle_exits = 0
        while True:
            if clock() >= deadline:
                return fail("generation budget exhausted")
            if trail["launches"] > cfg["max_restarts"]:
                return fail("restart limit reached")
            before_files = set(safe_files() or {})
            before = set(pids())
            started_wall = time.time()
            trail["launches"] += 1
            leftover = set()
            timed_out = False
            try:
                launcher(ctx)
            except Exception as exc:  # boot failure counts as an exit without progress
                leftover = stop_owned(before)
                trail["last_error"] = f"{type(exc).__name__}: {exc}"[:300]
            else:
                last_change, seen = clock(), len(before_files)
                while set(pids()) - before:
                    if clock() >= deadline:
                        timed_out = True
                        leftover = stop_owned(before)
                        break
                    current = safe_files()
                    count = len(current) if current is not None else seen
                    if count != seen:
                        seen, last_change = count, clock()
                    if clock() - last_change >= cfg["stall_seconds"]:
                        trail["last_error"] = "no new cgid file within the stall window"
                        leftover = stop_owned(before)
                        break
                    sleep(cfg["poll_seconds"])
            if leftover:
                return fail("unowned SkyrimSE.exe process present; not terminated",
                            blocker="UNOWNED_SKYRIM_PROCESS", unowned_pids=sorted(leftover))
            if not settle_mo2():
                return fail("MO2 did not exit after the game",
                            blocker="MO2_STILL_RUNNING", retry_ready=False)
            if timed_out:
                return fail("generation budget exhausted")
            files = safe_files()
            if files is None:
                return fail("partial or unreadable .cgid after the game exited")
            progressed = set(files) - before_files
            if not trigger_path(ctx).exists():
                if not files:
                    return fail("NGIO finished without producing any .cgid")
                key = fp if not only_worlds else fp + "-" + hashlib.sha256(
                    ";".join(only_worlds).encode()).hexdigest()[:8]
                stored = _store_cache(ctx, key, files)
                if only_worlds:
                    _write_ini(ctx, [(*ONLY_WORLDS, previous_worlds or "")], snapshot)
                else:
                    _write_ini(ctx, list(CONSUME), snapshot)  # complete world set
                return {"state": "GENERATED", "status": "VERIFIED", "fingerprint": fp,
                        "cgid_count": len(files), "stored": stored, "restarts": trail["restarts"],
                        "launches": trail["launches"], "trigger_cleared": not trigger_path(ctx).exists(),
                        "consumer": _ini_value(ctx, *CONSUMER), "runtime_evidence": "UNVERIFIED"}
            idle_exits = 0 if progressed else idle_exits + 1
            trail["frozen_seen"] = bool(frozen(ctx, started_wall)) or trail.get("frozen_seen", False)
            if idle_exits >= cfg["no_progress_exits"]:
                return fail("inconclusive: NGIO exited repeatedly without progress and "
                            "without removing the trigger")
            trail["restarts"] += 1
    except BaseException as exc:
        reason = f"terminal error: {type(exc).__name__}: {exc}"[:300]
        try:
            report = fail(reason)
        except Exception:
            report = {"state": "FALLBACK_UNSAFE", "status": "BLOCKED", "reason": reason,
                      "blocker": "FALLBACK_NOT_APPLIED", "retry_ready": False,
                      "runtime_evidence": "UNVERIFIED"}
        try:
            if mo2_running() and not settle_mo2():
                report.update({"blocker": "MO2_STILL_RUNNING", "retry_ready": False})
        except Exception:
            pass
        if isinstance(exc, Exception):
            return report
        raise

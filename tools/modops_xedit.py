"""Pinned, opt-in xEdit checks for one winning generated plugin at a time."""
from __future__ import annotations
from modops_stability import _try
import codecs, contextlib, locale, os, re, shutil, subprocess, time, uuid
from pathlib import Path
import modops
from modops_conflicts import ordered_mods, plugin_paths
from modops_shared import hash_file, inherited_temp_dir, sha256_bytes, xedit_skip_developer_message
PIN = {"repository": "TES5Edit/TES5Edit", "version": "4.1.5f", "tag": "xedit-4.1.5f", "commit": "f5c00f3fa3ee39511185515802647246c807f759", "asset": "xEdit.4.1.5f.7z", "asset_id": 164685964, "url": "https://github.com/TES5Edit/TES5Edit/releases/download/xedit-4.1.5f/xEdit.4.1.5f.7z", "sha256": "54c014da621f83f06a64fd92ddb8e32ed3082d1c65f543dc1c4e432130dced08", "exe_sha256": "659faddd8dc061a9d2eddd20de925821b87e377284ce179f4538ff78bb2420cd", "path": "xEdit-4.1.5f/SSEEdit64.exe", "archive_executable": "xTESEdit64.exe"}
_ELAPSED = r"(?:[1-9][0-9]*:)?[0-5][0-9]:[0-5][0-9]"
_TIMESTAMP, _FILE_HEADER = re.compile(r"^\[" + _ELAPSED + r"\]\s?"), re.compile(r"(?:\[[0-9A-Fa-f]{2}(?:[ :][0-9A-Fa-f]{3})?\] )?(.+)")
_START, _TARGET, _DONE = "Start: Checking for Errors", "Checking for Errors in ", "--= All Done =--"
_COUNTERS, _CHECK_TIMEOUT_SECONDS = re.compile(r"Done: Checking for Errors, Processed Records: ([0-9]+), Errors found: ([0-9]+), Elapsed Time: " + _ELAPSED), 120
def _catalogue(ctx):
    if not isinstance(value := modops.load_json(ctx.catalogue), dict): raise modops.ModopsError("invalid xEdit catalogue")
    if "xedit" in value:
        if not isinstance(cfg := value["xedit"], dict): raise modops.ModopsError("catalogue xedit must be an object")
        for k, exp in PIN.items():
            if cfg.get(k) != exp: raise modops.ModopsError(f"catalogue xedit pin disagrees with approved {k}")
    return value
def ensure_xedit(ctx) -> Path:
    _catalogue(ctx)
    tools = Path(ctx.tools).resolve()
    exe = modops.safe_target(tools, PIN["path"])
    if not exe.resolve().is_relative_to(tools): raise modops.ModopsError("xEdit installation escapes tools directory")
    archive = tools / "downloads" / modops.archive_name(PIN["asset"])
    if archive.exists(): modops.check_hash(archive, PIN["sha256"])
    if exe.exists(): modops.check_hash(exe, PIN["exe_sha256"])
    else:
        tools.mkdir(parents=True, exist_ok=True)
        modops.download_verified(PIN["url"], archive, PIN["sha256"])
        modops.check_hash(archive, PIN["sha256"])
        with contextlib.ExitStack() as stages:
            staging = stages.enter_context(inherited_temp_dir(tools, ".xedit-stage-"))
            modops.extract(archive, staging, None if archive.suffix.lower() == ".zip" else modops.ensure_7zip(ctx))
            cands = [p for p in staging.rglob("*") if p.is_file() and p.name.casefold() == PIN["archive_executable"].casefold()]
            if len(cands) != 1: raise modops.ModopsError("xEdit archive must contain exactly one pinned executable")
            modops.check_hash(cands[0], PIN["exe_sha256"])
            published = staging / exe.name
            if cands[0] != published: os.replace(cands[0], published)
            exe.parent.mkdir(parents=True, exist_ok=True)
            for item in staging.iterdir():
                if item != published:
                    dest = exe.parent / item.name
                    shutil.copytree(item, dest, dirs_exist_ok=True) if item.is_dir() else shutil.copy2(item, dest)
            os.replace(published, exe)
    modops.check_hash(exe, PIN["exe_sha256"])
    return exe
def _plugin_name(value):
    if Path(name := modops.simple_name(value)).suffix.casefold() not in (".esp", ".esm", ".esl"): raise modops.ModopsError("xEdit target must be a plugin basename")
    return name
def generated_targets(ctx) -> list[dict]:
    catalogue, providers = _catalogue(ctx), {"modops - cht fill": "cht_fill", "pandora output": "pandora"}
    if isinstance(synthesis := catalogue.get("synthesis", {}), dict):
        if (name := modops.simple_name(synthesis.get("output_mod", "Synthesis Output"))).casefold() in providers: raise modops.ModopsError("Synthesis output overlaps another generated provider")
        providers[name.casefold()] = "synthesis"
    for entry in catalogue.get("entries", []):
        if isinstance(entry, dict) and entry.get("enabled", True) and entry.get("kind") == "github" and entry.get("repo", "").casefold() == modops.PANDORA_REPO.casefold() and any(isinstance(n, str) and n.casefold() == "fnis.esp" for n in entry.get("plugins", [])):
            name = modops.simple_name(entry.get("name"))
            if providers.get(name.casefold(), "pandora") != "pandora": raise modops.ModopsError("Pandora plugin overlaps another generated provider")
            providers[name.casefold()] = "pandora"
    enabled = ordered_mods(ctx.profile_dir)
    for n in enabled: modops.simple_name(n)
    targets, mods = [], (ctx.mo2 / "mods").resolve()
    for row in plugin_paths(ctx.mo2, ctx.game, enabled).values():
        prov = row["provider"]
        if (kind := providers.get(prov.casefold()) if isinstance(prov, str) else None) is None: continue
        name = _plugin_name(row["name"])
        if kind == "pandora" and name.casefold() != "fnis.esp": continue
        path = Path(row["path"])
        if not path.is_file() or path.resolve() != mods / prov / name or not path.resolve().is_relative_to(mods) or path.resolve().parent != mods / prov: raise modops.ModopsError(f"unsafe generated plugin path: {name}")
        targets.append({"plugin": name, "path": path, "provider": prov, "kind": kind})
    return sorted(targets, key=lambda r: r["plugin"].casefold())
def _decode_log(data):
    if data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)): return data.decode("utf-16", errors="replace")
    if len(data) >= 4 and (data[1::2].count(0) > len(data) // 4 or data[0::2].count(0) > len(data) // 4): return data.decode("utf-16-le" if data[1::2].count(0) > data[0::2].count(0) else "utf-16-be", errors="replace")
    try: return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        try: return data.decode("mbcs" if os.name == "nt" else locale.getpreferredencoding(False))
        except (UnicodeDecodeError, LookupError): return data.decode("cp1252", errors="replace")
def parse_check_log(path, *, started_ns, returncode=0, plugin=None) -> dict:
    path = Path(path)
    result = {"status": "INCOMPLETE", "scope": "target", "plugin": None, "errors": None, "records": None, "marker_found": False, "details": []}
    try:
        if path.is_symlink(): return dict(result, reason="run log is linked")
        before, data, after = path.stat(), path.read_bytes(), path.stat()
    except OSError as exc: return dict(result, reason=f"run log unavailable: {exc}")
    result["evidence"] = {"path": str(path), "mtime_ns": after.st_mtime_ns, "size": len(data), "sha256": sha256_bytes(data)}
    if (before.st_mtime_ns, before.st_size, before.st_ino, before.st_dev, before.st_nlink, after.st_nlink, after.st_size) != (after.st_mtime_ns, after.st_size, after.st_ino, after.st_dev, 1, 1, len(data)): return dict(result, reason="run log changed while being read")
    if after.st_mtime_ns < started_ns: return dict(result, reason="run log is stale")
    text = _decode_log(data)
    if not text.endswith(("\r", "\n")) or "\ufffd" in text or "\0" in text: return dict(result, reason="run log is truncated or undecodable")
    expected = _plugin_name(plugin) if plugin is not None else None
    state, verified, snapshots, details, counters, invalid = "outside", None, [], [], None, False
    for raw in text.splitlines():
        line = _TIMESTAMP.sub("", raw)
        token = line.strip()
        lower = token.casefold()
        if token == "--= Error =--" or lower.startswith(("aborted:", "error during ", "error:", "fatal:", "an error occured", "errors have occured")) or (lower.startswith("background loader:") and re.search(r"\b(?:error|fatal|exception|aborted)\b", lower)): invalid = True
        if token == _START: invalid, state, verified, details, counters = invalid | (state not in ("outside", "complete")), "started", None, [], None
        elif token.startswith(_TARGET):
            m = _FILE_HEADER.fullmatch(token[len(_TARGET):])
            verified = _try(lambda: _plugin_name(m[1]) if m else None, None, modops.ModopsError)
            invalid = invalid or (state != "started") or (verified is None) or (expected is not None and verified.casefold() != expected.casefold())
            state = "checking"
        elif token.startswith("Done: Checking for Errors"):
            if state != "checking" or verified is None or (m := _COUNTERS.fullmatch(token)) is None: invalid = True
            else:
                counters = _try(lambda: (int(m[2]), int(m[1])), None, ValueError)
                if counters is None or (counters[0] == 0 and details): invalid = True
            state = "summarized"
        elif token == _DONE:
            if state != "summarized" or counters is None or verified is None: invalid = True
            else: snapshots.append((verified.casefold(), counters, tuple(details)))
            state = "complete"
        elif " -> " in line:
            if state != "checking" or verified is None: invalid = True
            else: details.append(line)
        elif token.startswith(("Start: Checking for Errors", "Checking for Errors", "--= All Done", "Done: Checking")) or "Processed Records:" in token or "Errors found:" in token: invalid = True
    if invalid or state != "complete" or not snapshots or len(set(snapshots)) != 1: return dict(result, reason="native target check is incomplete, invalid or conflicting")
    result.update(plugin=verified, errors=counters[0], records=counters[1], marker_found=True, details=details)
    if returncode is None: result["reason"] = "process completion is unknown"
    elif returncode != 0 and returncode != min(result["errors"], 127): result.update(status="FAIL", reason=f"process exited with status {returncode}")
    else: result["status"] = "FAIL" if result["errors"] else "PASS"
    return result
def check_generated_plugin(ctx, plugin, *, runner=None) -> dict:
    requested = _plugin_name(plugin)
    if len(matches := [r for r in generated_targets(ctx) if r["plugin"].casefold() == requested.casefold()]) != 1: raise modops.ModopsError(f"not one winning generated target: {requested}")
    target = matches[0]
    if ctx.game is None or not (ctx.game / "Data").is_dir() or not (ctx.ini / "Skyrim.ini").is_file(): raise modops.ModopsError("xEdit requires configured game Data and Skyrim.ini")
    exe = ensure_xedit(ctx).resolve()
    input_path, input_sha256, exe_sha256 = Path(target["path"]).resolve(), hash_file(target["path"]), modops.check_hash(exe, PIN["exe_sha256"])
    (runs := Path(ctx.tools).resolve() / "xedit-checks").mkdir(parents=True, exist_ok=True)
    (run_dir := runs / uuid.uuid4().hex).mkdir(exist_ok=False)
    selection, log, temporary = run_dir / "plugins.txt", run_dir / "xedit.log", run_dir / "temp"
    modops.write_text(selection, "*" + target["plugin"] + "\n")
    if (ctx.profile_dir / "loadorder.txt").is_file(): shutil.copy2(ctx.profile_dir / "loadorder.txt", run_dir / "loadorder.txt")
    temporary.mkdir()
    arguments = ["-sse", "-CheckForErrors", "-nobuildrefs", "-DontCache", "-D:" + str(ctx.game / "Data"), "-I:" + str(ctx.ini / "Skyrim.ini"), "-T:" + str(temporary) + os.sep, "-P:" + str(selection), "-R:" + str(log), target["plugin"]]
    xedit_skip_developer_message()
    command, started_ns = [str(ctx.mo2 / "ModOrganizer.exe"), "-p", ctx.profile, "run", "--arguments", subprocess.list2cmdline(arguments), str(exe)], time.time_ns()
    result = {"command": command, "arguments": arguments, "run_dir": str(run_dir), "log_path": str(log), "plugin": target["plugin"], "input_sha256": input_sha256, "exe_sha256": exe_sha256, "returncode": None, "process_status": "INCOMPLETE", "started_ns": started_ns}
    process_error, returncode, timed_out = None, None, False
    try:
        launched = modops.run_mo2_generator(ctx, exe, arguments, "xEdit generated plugin check", timeout=_CHECK_TIMEOUT_SECONDS, check=False) if runner is None else runner(ctx, exe, arguments, "xEdit generated plugin check")
        if launched is None: returncode = 0
        elif isinstance(launched, int) and not isinstance(launched, bool): returncode = launched
        elif isinstance(launched, subprocess.CompletedProcess): returncode = launched.returncode
        else: process_error = "runner did not report process completion"
    except subprocess.CalledProcessError as exc: returncode = exc.returncode
    except subprocess.TimeoutExpired as exc: timed_out, process_error = True, f"no auto-close within {exc.timeout} seconds (likely loader error or check exception)"
    except (modops.ModopsError, OSError) as exc: process_error = f"{type(exc).__name__}: {exc}"
    result["returncode"] = returncode
    if process_error: result["process_error"] = process_error
    check = parse_check_log(log, started_ns=started_ns, returncode=returncode, plugin=target["plugin"])
    if timed_out: check.update(status="INCOMPLETE", reason=process_error)
    if returncode == 0: result["process_status"] = "SUCCESS"
    elif returncode is not None: result["process_status"] = "COMPLETED" if check["marker_found"] and returncode == min(check["errors"], 127) else "FAILED"
    invalidations = []
    for path, expected, label in ((target["path"], input_sha256, "target plugin"), (exe, exe_sha256, "xEdit executable")):
        if path.is_symlink() or path.resolve() != (input_path if label == "target plugin" else exe): invalidations.append(label + " is linked or escaped after check")
        if (actual := _try(lambda p=path: hash_file(p), exc=OSError, on_err=lambda e, l=label: invalidations.append(f"{l} unavailable after check: {e}") and None)) is not None:
            if label == "target plugin": result["output_sha256"] = actual
            if actual != expected: invalidations.append(label + " changed during check")
    if log.is_symlink() or not log.resolve().is_relative_to(run_dir): invalidations.append("run log is not run-owned")
    if invalidations: check.update(status="INCOMPLETE", reason="; ".join(invalidations))
    result["check"], result["status"] = check, check["status"]
    return result

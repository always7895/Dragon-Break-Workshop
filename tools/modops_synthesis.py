"""Pinned Synthesis 0.36.6 orchestration; standard library, no runtime builds."""
from __future__ import annotations
import contextlib, copy, hashlib, json, os, re, shutil, signal, subprocess, sys, tempfile, time, uuid
from pathlib import Path, PurePosixPath
from modops_conflicts import iter_records, ordered_mods, read_tes4
from modops_shared import active_plugins_list, generator_modlist_sha256, inherited_temp_dir, process_start, require_desktop_lease, terminate_tree, wapi
SOURCE_COMMIT, CLI_TYPE, PROFILE_TYPE = "d8150fb29d544216081e37e2704e56e3b48460f7", "Synthesis.Bethesda.Execution.Settings.CliPatcherSettings, Synthesis.Bethesda.Execution", "Synthesis.Bethesda.Execution.Settings.V2.SynthesisProfile, Synthesis.Bethesda.Execution"
RECEIPT, PERSISTENCE, LOCK_NAME = ".modops-synthesis.json", ".modops-synthesis-persistence", ".synthesis-generation.lock"
_ARCHIVE_CACHE, PLUGIN_SUFFIXES = {}, {".esp", ".esm", ".esl"}
def _modops(): return __import__("modops")
def _digest(value): return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")).hexdigest()
def _pairs(items):
    result = {}
    for k, v in items:
        if k in result: raise ValueError(f"duplicate Synthesis JSON key: {k}")
        result[k] = v
    return result
def _json(path): return json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=_pairs)
def _path(ctx, value):
    if not isinstance(value, str) or not value: raise ValueError("Synthesis requires an explicit file/directory path")
    p = Path(value)
    return p if p.is_absolute() else ctx.catalogue.parent / p
def _hash(path, expected):
    if not isinstance(expected, str) or not re.fullmatch(r"[0-9a-f]{64}", expected): raise ValueError(f"missing SHA256 pin: {path}")
    actual = _modops().sha256(path)
    if actual != expected: raise ValueError(f"Synthesis SHA256 mismatch: {path}")
    return actual
def _relative(name):
    if not isinstance(name, str) or not name or "\\" in name or ":" in name or PurePosixPath(name).is_absolute() or any(p in ("", ".", "..") for p in name.split("/")): raise ValueError(f"unsafe Synthesis manifest path: {name}")
    return name
def _name(value):
    _relative(value)
    if "/" in value or value.rstrip(" .") != value: raise ValueError("Synthesis names must be plain filenames")
    return _modops().simple_name(value)
def _paths(root, *, exclude=()):
    if not root.is_dir() or root.is_symlink() or root.is_junction(): raise ValueError(f"Synthesis requires an ordinary directory: {root}")
    files, seen = {}, set()
    for folder, dirs, names in os.walk(root, onerror=lambda e: (_ for _ in ()).throw(e), followlinks=False):
        for n in dirs + names:
            if (p := Path(folder) / n).is_symlink() or p.is_junction(): raise ValueError(f"linked Synthesis input/output: {p}")
        for n in names:
            if (rel := (p := Path(folder) / n).relative_to(root).as_posix()) in exclude: continue
            if rel.casefold() in seen: raise ValueError("case-colliding Synthesis files")
            seen.add(rel.casefold())
            files[rel] = p
    return dict(sorted(files.items()))
def _tree(root, *, exclude=()): return {name: _modops().sha256(path) for name, path in _paths(root, exclude=exclude).items()}
def _bundle(ctx, spec, *, cli=False):
    manifest_path = _path(ctx, spec["manifest"])
    _hash(manifest_path, spec["sha256"])
    manifest = _json(manifest_path)
    if manifest.get("schema") != "modops.synthesis-bundle.v1" or manifest.get("self_contained") is not True or not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", manifest.get("repo", "")) or not re.fullmatch(r"[0-9a-f]{40}", manifest.get("commit", "")): raise ValueError("Synthesis requires a commit-pinned self-contained bundle manifest")
    if cli and (manifest["repo"] != "Mutagen-Modding/Synthesis" or manifest["commit"] != SOURCE_COMMIT or manifest.get("sdk") != "10.0.403"): raise ValueError("unqualified Synthesis CLI source/SDK pin")
    if not isinstance(locks := manifest.get("dependency_locks"), dict) or not locks or any(not re.fullmatch(r"[0-9a-f]{64}", str(v)) for v in locks.values()): raise ValueError("Synthesis bundle requires frozen build dependency lock hashes")
    if not isinstance(expected := manifest.get("files"), dict) or not expected: raise ValueError("Synthesis bundle has no complete file manifest")
    for name in expected: _relative(name)
    if _tree(root := _path(ctx, spec["root"])) != expected: raise ValueError("Synthesis bundle files differ from their pinned manifest")
    if (entry := _relative(manifest["entrypoint"])) not in expected or Path(entry).suffix.casefold() != ".exe": raise ValueError("Synthesis bundle entrypoint must be a pinned executable")
    return root / entry, manifest
def _pipeline(ctx, config):
    pipeline_hash, pipeline = _hash(path := _path(ctx, config["pipeline"]), config["pipeline_sha256"]), _json(path)
    if pipeline.get("Version") != 2 or not isinstance(profiles := pipeline.get("Profiles", []), list) or len(profiles) != 1: raise ValueError("locked Synthesis requires exactly one V2 profile")
    profile, ident = profiles[0], config["profile_identifier"]
    if not ident or ident not in (profile.get("ID"), profile.get("Nickname")): raise ValueError("Synthesis profile identifier does not match pinned pipeline")
    _name(profile["Nickname"])
    if profile.get("$type", PROFILE_TYPE) != PROFILE_TYPE or "$type" in pipeline: raise ValueError("unqualified Synthesis pipeline/profile type")
    if profile.get("TargetRelease") != "SkyrimSE" or profile.get("UpdateLoadOrderAfterRun") is not False or profile.get("SplitIfMaxMastersExceeded") is not False or profile.get("IgnoreMissingMods") is not False or profile.get("FormIdPersistence") != "Text": raise ValueError("Synthesis requires SkyrimSE, text persistence, no missing mods, splitting or load-order mutation")
    for lib in ("Mutagen", "Synthesis"):
        if profile.get(lib + "Versioning") != "Manual" or not re.fullmatch(r"\d+\.\d+\.\d+(?:-[A-Za-z0-9.-]+)?", profile.get(lib + "ManualVersion", "")): raise ValueError("Synthesis pipeline version selection must be exact/manual")
    if profile.get("ConsiderPrereleaseNugets", False) or profile.get("LockToCurrentVersioning") is not True or pipeline.get("DotNetPathOverride") or profile.get("TargetLanguage") != "English" or profile.get("UseUtf8ForEmbeddedStrings") is not True or profile.get("MasterStyle") != "Full" or profile.get("MasterStyleFallbackEnabled", False) is not False: raise ValueError("Synthesis requires English, UTF-8, Full master style without overrides/fallback")
    pins, declared, active, groups = config.get("patchers", {}), {}, [], profile.get("Groups", [])
    if not isinstance(groups, list) or not groups: raise ValueError("Synthesis pipeline has no groups")
    for group in groups:
        _name(group["Name"])
        if "$type" in group or type(group.get("On")) is not bool: raise ValueError("invalid Synthesis group policy")
        for patcher in group.get("Patchers", []):
            if patcher.get("$type") != CLI_TYPE or set(patcher) - {"$type", "On", "Nickname", "PathToExecutable"} or type(patcher.get("On")) is not bool: raise ValueError("only pinned prebuilt CliPatcherSettings are allowed, even when disabled")
            nick = _name(patcher["Nickname"])
            if nick.casefold() in {n.casefold() for n in declared} or nick not in pins: raise ValueError("duplicate or unpinned Synthesis patcher")
            pin = pins[nick]
            exe, manifest = _bundle(ctx, pin["bundle"])
            if not Path(patcher["PathToExecutable"]).is_absolute() or Path(patcher["PathToExecutable"]).resolve() != exe.resolve(): raise ValueError("Synthesis patcher executable differs from pinned bundle")
            sroot, sfiles = _path(ctx, pin["settings_root"]), pin["settings_files"]
            for n in sfiles: _relative(n)
            if not sfiles or _tree(sroot) != sfiles: raise ValueError("Synthesis patcher settings/recipe files differ from pins")
            declared[nick] = {"manifest": manifest, "settings": sfiles, "settings_root": str(sroot)}
            if group["On"] and patcher["On"]: active.append(nick)
    if set(declared) != set(pins) or not active: raise ValueError("Synthesis needs an explicit nonempty set of pinned active patchers")
    return pipeline, profile, {"pipeline_sha256": pipeline_hash, "patchers": declared}
def _archive_identity(path):
    if os.name != "nt":
        st = path.stat()
        return (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns)
    import ctypes, msvcrt
    from ctypes import wintypes
    FileBasicInfo = type("FileBasicInfo", (ctypes.Structure,), {"_fields_": [("CreationTime", ctypes.c_longlong), ("LastAccessTime", ctypes.c_longlong), ("LastWriteTime", ctypes.c_longlong), ("ChangeTime", ctypes.c_longlong), ("FileAttributes", wintypes.DWORD)]})
    get_info = wapi(ctypes.WinDLL("kernel32", use_last_error=True), "GetFileInformationByHandleEx", wintypes.BOOL, wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD)
    with path.open("rb") as stream:
        st, info = os.fstat(stream.fileno()), FileBasicInfo()
        if not get_info(msvcrt.get_osfhandle(stream.fileno()), 0, ctypes.byref(info), ctypes.sizeof(info)): raise ctypes.WinError(ctypes.get_last_error())
        if not info.ChangeTime: raise OSError("Synthesis archive change time is unavailable")
        return (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns, info.ChangeTime)
def _inputs(ctx, output_name, outputs, archive_cache=None):
    if ctx.game is None: raise ValueError("Synthesis requires game Data")
    mods = [n for n in ordered_mods(ctx.profile_dir) if n.casefold() != output_name.casefold()]
    winners = {}
    for owner, root in [("<game>", ctx.game / "Data")] + [(n, ctx.mo2 / "mods" / n) for n in mods] + [("<overwrite>", ctx.mo2 / "overwrite")]:
        if not root.is_dir():
            if owner == "<overwrite>": continue
            raise ValueError(f"missing Synthesis input provider: {root}")
        for p in root.iterdir():
            if p.is_file() and p.suffix.casefold() in PLUGIN_SUFFIXES | {".bsa"}: winners[p.name.casefold()] = (owner, p)
        if (root / "Strings").is_dir(): winners.update({"strings/" + rel.casefold(): (owner, p) for rel, p in _paths(root / "Strings").items()})
    if any(n.casefold() in winners for n in outputs): raise ValueError("Synthesis output plugin is supplied by another mod/Data/overwrite")
    listed = active_plugins_list(ctx.profile_dir)
    if len({n.casefold() for n in listed}) != len(listed): raise ValueError("duplicate active Synthesis input plugin")
    implicit = list(_modops().BASE_MASTERS)
    if (ccc := ctx.game / "Skyrim.ccc").is_file(): implicit += [l.strip() for l in ccc.read_text(encoding="utf-8-sig").splitlines() if l.strip() and not l.lstrip().startswith("#")]
    excluded, order, seen = {n.casefold() for n in outputs}, [], set()
    for name in [n for n in implicit if n.casefold() in winners] + listed:
        _name(name)
        if (key := name.casefold()) in seen or key in excluded: continue
        if key not in winners: raise ValueError(f"missing active Synthesis input: {name}")
        _, path = winners[key]
        with path.open("rb") as stream: header = read_tes4(stream, path.stat().st_size)
        if any(m.casefold() not in seen for m in header["masters"]): raise ValueError(f"missing or misordered Synthesis master: {name}")
        seen.add(key)
        order.append(path.name)
    if not order: raise ValueError("Synthesis input load order is empty")
    def file_hash(path):
        if path.suffix.casefold() != ".bsa": return _modops().sha256(path)
        cache, key, resolved = (_ARCHIVE_CACHE if archive_cache is None else archive_cache), _archive_identity(path), str(path.resolve())
        if (cached := cache.get(resolved)) is not None and cached[0] == key: return cached[1]
        digest = _modops().sha256(path)
        if _archive_identity(path) != key: raise ValueError("Synthesis archive changed while hashing")
        cache[resolved] = (key, digest)
        return digest
    files = {name: {"provider": owner, "sha256": file_hash(path)} for name, (owner, path) in sorted(winners.items()) if path.suffix.casefold() not in PLUGIN_SUFFIXES or name in seen}
    return {"profile": ctx.profile, "game": str(ctx.game.resolve()), "modlist_sha256": generator_modlist_sha256(ctx.profile_dir / "modlist.txt", output_name), "load_order": order, "files": files}
def _outputs(root, expected, inputs, max_masters):
    files = _tree(root, exclude=(RECEIPT,))
    if {n for n in files if Path(n).suffix.casefold() in PLUGIN_SUFFIXES} != set(expected): raise ValueError("Synthesis output plugin set differs from the pinned contract")
    available = {n.casefold() for n in inputs["load_order"]}
    for name in expected:
        with (p := root / name).open("rb") as stream:
            header = read_tes4(stream, size := p.stat().st_size)
            if header["flags"] & 0x200 or Path(name).suffix.casefold() == ".esl": raise ValueError("Synthesis Full master style produced a light plugin")
            if header["version"] is None or header["records"] is None: raise ValueError(f"Synthesis output lacks a valid TES4 HEDR: {name}")
            if len(header["masters"]) > max_masters or any(m.casefold() not in available for m in header["masters"]): raise ValueError(f"Synthesis output has unexpected/excess masters: {name}")
            for _ in iter_records(stream, size, header["start"]): pass
        available.add(name.casefold())
    return files
def _idle(ctx):
    from modops_worldqa import mo2_running
    if mo2_running() or _modops().skyrim_running(): raise ValueError("close MO2 and Skyrim before locked Synthesis execution/publication")
from modops_stability import _GRASS_SHIM as _SHIM, _swap_dir
def _windows_descendant_handles(root_pid): return __import__("modops_stability")._grass_windows_descendant_handles(root_pid)
def _stop_windows_tree(proc): return __import__("modops_stability").stop_windows_tree(proc, drain=False, descendants_fn=_windows_descendant_handles, terminate_fn=terminate_tree)
def _execute(ctx, exe, args, env, timeout, log):
    with tempfile.TemporaryDirectory(prefix="synthesis-shim-", dir=ctx.mo2 / "modops") as temp:
        shim, status = Path(temp) / "shim.py", Path(temp) / "exit"
        shim.write_text(_SHIM, encoding="utf-8", newline="\n")
        command = [str(ctx.mo2 / "ModOrganizer.exe"), "-p", ctx.profile, "run", "--arguments", subprocess.list2cmdline([str(shim), str(log), str(status), str(exe), *args]), sys.executable]
        require_desktop_lease("synthesis_mo2_launch")
        proc = subprocess.Popen(command, cwd=ctx.mo2, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **({} if os.name == "nt" else {"start_new_session": True}))
        try: code = proc.wait(timeout=timeout)
        except BaseException:
            if os.name == "nt": _stop_windows_tree(proc)
            elif proc.poll() is None:
                os.killpg(proc.pid, signal.SIGKILL)
                proc.wait(timeout=30)
            raise
        require_desktop_lease("synthesis_mo2_complete")
        if code: raise ValueError(f"MO2 exited {code}; previous output retained")
        try: child_code = int(status.read_text(encoding="ascii").strip())
        except (OSError, ValueError) as exc: raise ValueError("Synthesis exit marker missing or invalid; previous output retained") from exc
        if child_code: raise ValueError(f"Synthesis exited {child_code}; previous output retained")
def _process_start(pid):
    if (val := process_start(pid)) == "unknown": raise OSError(f"cannot inspect lock owner PID {pid}")
    return str(val) if isinstance(val, int) else val
@contextlib.contextmanager
def _lock_guard(work):
    with (work / (LOCK_NAME + ".guard")).open("a+b") as guard:
        if os.name == "nt":
            import msvcrt
            guard.seek(0, 2)
            if guard.tell() == 0: guard.write(b"\0"), guard.flush()
            guard.seek(0)
            msvcrt.locking(guard.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(guard.fileno(), fcntl.LOCK_EX)
        try: yield
        finally:
            if os.name == "nt": guard.seek(0), msvcrt.locking(guard.fileno(), msvcrt.LK_UNLCK, 1)
            else: fcntl.flock(guard.fileno(), fcntl.LOCK_UN)
def _acquire_lock(work):
    lock, owner = work / LOCK_NAME, {"pid": os.getpid(), "start": _process_start(os.getpid()), "timestamp": time.time(), "token": uuid.uuid4().hex}
    if owner["start"] is None: raise ValueError("cannot determine Synthesis lock owner")
    with _lock_guard(work):
        if lock.exists():
            try:
                prev = _json(lock)
                pid, start = prev["pid"], prev["start"]
                if type(pid) is not int or pid <= 0 or not isinstance(start, str) or not start: raise ValueError("invalid owner")
                actual = _process_start(pid)
            except (OSError, ValueError, KeyError, TypeError) as exc: raise ValueError("cannot safely inspect Synthesis generation lock") from exc
            if actual == start: raise ValueError(f"Synthesis generation already owned by PID {pid}")
            lock.unlink()
        with lock.open("x", encoding="utf-8", newline="\n") as stream:
            try: json.dump(owner, stream)
            except BaseException:
                stream.close()
                lock.unlink(missing_ok=True)
                raise
    return owner
def _release_lock(work, owner):
    with _lock_guard(work):
        try:
            if _json(lock := work / LOCK_NAME) == owner: lock.unlink()
        except (OSError, ValueError): pass
def run_synthesis(ctx, config):
    if not isinstance(config, dict) or not config.get("enabled", False): return {"status": "NOT_CONFIGURED"}
    output_name, expected = _name(config.get("output_mod", "Synthesis Output")), config["outputs"]
    if not isinstance(expected, list) or not expected or len({n.casefold() for n in expected}) != len(expected) or any(_name(n) != n or Path(n).suffix.casefold() not in PLUGIN_SUFFIXES for n in expected): raise ValueError("Synthesis requires explicit unique output plugin names")
    max_masters, timeout = config["max_masters"], config.get("timeout_seconds", 1200)
    if type(max_masters) is not int or not 0 <= max_masters <= 253 or timeout <= 0: raise ValueError("invalid Synthesis master limit or timeout")
    exe, tool = _bundle(ctx, config["cli"], cli=True)
    pipeline, profile, pins = _pipeline(ctx, config)
    inputs = _inputs(ctx, output_name, expected)
    identity = {"schema": "modops.synthesis-inputs.v1", "config": config, "tool": tool, "pipeline": pins, "inputs": inputs}
    fingerprint, target, old = _digest(identity), ctx.mo2 / "mods" / output_name, None
    if target.exists() and any(target.iterdir()):
        old = _json(target / RECEIPT)
        if old.get("schema") != "modops.synthesis-receipt.v1" or _tree(target, exclude=(RECEIPT,)) != old.get("files"): raise ValueError("existing Synthesis output/state is not receipt-verified; preserve it for recovery")
        if old.get("input_fingerprint") == fingerprint:
            _outputs(target, expected, inputs, max_masters)
            return {"status": "CURRENT", "output_mod": output_name, "plugins": expected, "receipt": str(target / RECEIPT), "release": "0.36.6"}
    _idle(ctx)
    (work := ctx.mo2 / "modops").mkdir(parents=True, exist_ok=True)
    owner = _acquire_lock(work)
    try:
        with inherited_temp_dir(work, "synthesis-") as run:
            (staged := run / "output").mkdir()
            snapshot = _modops().snapshot(ctx, mods=[output_name])
            persistence = staged / PERSISTENCE
            if old and (target / PERSISTENCE).is_dir(): shutil.copytree(target / PERSISTENCE, persistence)
            persistence.mkdir(exist_ok=True)
            extra = run / "ExtraData"
            for nick, pin in pins["patchers"].items(): shutil.copytree(Path(pin["settings_root"]), extra / profile["Nickname"] / nick)
            mat, mat_path, order = copy.deepcopy(pipeline), run / "PipelineSettings.json", run / "plugins.txt"
            mat["WorkingDirectory"], mat["BlockBuildingWithinMo2"] = str(run / "work"), True
            mat["Profiles"][0]["DataPathOverride"] = str(ctx.game / "Data")
            _modops().write_json(mat_path, mat)
            _modops().write_text(order, "".join("*" + n + "\n" for n in inputs["load_order"]))
            _modops().write_text(run / "NuGet.Config", '<configuration><packageSources><clear /></packageSources></configuration>\n')
            env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("DOTNET_", "NUGET_"))}
            for k, rel in {"DOTNET_CLI_HOME": "home", "NUGET_PACKAGES": "packages", "NUGET_HTTP_CACHE_PATH": "http-cache", "TEMP": "temp", "TMP": "temp"}.items():
                (run / rel).mkdir(exist_ok=True)
                env[k] = str(run / rel)
            env.update(DOTNET_CLI_TELEMETRY_OPTOUT="1", DOTNET_SKIP_FIRST_TIME_EXPERIENCE="1", DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE="true", DOTNET_MULTILEVEL_LOOKUP="0")
            args = ["run-pipeline", "--OutputDirectory", str(staged), "--PipelineSettingsPath", str(mat_path), "--ProfileIdentifier", config["profile_identifier"], "--DataFolderPath", str(ctx.game / "Data"), "--LoadOrderFilePath", str(order), "--ExtraDataFolder", str(extra), "--PersistencePath", str(persistence), "--PersistenceMode", "Text", "--BlockBuildingWithinMo2"]
            _execute(ctx, exe, args, env, timeout, Path(snapshot) / "synthesis.log")
            files = _outputs(staged, expected, inputs, max_masters)
            if any(_tree(extra / profile["Nickname"] / nick) != pin["settings"] for nick, pin in pins["patchers"].items()): raise ValueError("Synthesis consumed settings were modified or generated implicitly")
            if _inputs(ctx, output_name, expected) != inputs or _pipeline(ctx, config)[2] != pins or _bundle(ctx, config["cli"], cli=True)[1] != tool: raise ValueError("Synthesis input/tool/pipeline changed during execution; old output retained")
            _idle(ctx)
            if old is not None:
                if _json(target / RECEIPT) != old or _tree(target, exclude=(RECEIPT,)) != old["files"]: raise ValueError("accepted Synthesis output changed concurrently")
            elif target.exists() and any(target.iterdir()): raise ValueError("Synthesis output was created concurrently")
            _modops().write_json(staged / RECEIPT, {"schema": "modops.synthesis-receipt.v1", "input_fingerprint": fingerprint, "config_sha256": _digest(config), "identity": identity, "files": files, "plugins": expected, "snapshot": str(snapshot)})
            _swap_dir(staged, target, run / "previous")
            return {"status": "GENERATED", "output_mod": output_name, "plugins": expected, "receipt": str(target / RECEIPT), "snapshot": str(snapshot), "release": "0.36.6"}
    finally: _release_lock(work, owner)

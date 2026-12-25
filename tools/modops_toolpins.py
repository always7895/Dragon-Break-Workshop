"""One SHA-256 pin table for every executable tool go runs, plus the .NET each one needs."""
import base64, contextlib, copy, datetime, hashlib, os, re, shutil, subprocess, tempfile
from pathlib import Path
from modops_shared import hash_file, read_json, read_json_or, run_hidden, write_json
from modops_tool_engine import load_tool_registry, manifest
class ToolPinError(ValueError): """A tool executable or its runtime does not match the pin table."""
TOOL_PINS = {k: manifest(k)["pin"] for k in ("7zip", "pandora", "loot", "xlodgen", "texgen", "dyndolod", "pgpatcher", "easynpc", "bodyslide", "fasterngio")} | {"xedit": manifest("xedit_check")["pin"]}
_INLINE = {tid: {"dotnet": None, **e["pin"]} for tid, e in load_tool_registry().items() if e["enabled"] and "pin" in e}
if (clash := set(_INLINE) & set(TOOL_PINS)): raise ToolPinError(f"tool registry redefines pinned tools: {sorted(clash)}")
TOOL_PINS.update(_INLINE)
_DOTNET_WINGET = {"Microsoft.NETCore.App": "Microsoft.DotNet.Runtime", "Microsoft.WindowsDesktop.App": "Microsoft.DotNet.DesktopRuntime", "Microsoft.AspNetCore.App": "Microsoft.DotNet.AspNetCore"}
_DOTNET_PRODUCT = {"Microsoft.NETCore.App": ".NET Runtime", "Microsoft.WindowsDesktop.App": ".NET Desktop Runtime", "Microsoft.AspNetCore.App": "ASP.NET Core Runtime"}
ROLL_FORWARD = ("Disable", "LatestPatch", "Minor", "LatestMinor", "Major", "LatestMajor")
def _pin(name):
    if name not in TOOL_PINS: raise ToolPinError(f"no tool pin named {name!r}")
    return TOOL_PINS[name]
def is_pinned(name, sha256): return sha256 in _pin(name)["sha256"]
def matches(name, path): return Path(path).is_file() and is_pinned(name, hash_file(path))
def require(name, path, *, origin=None):
    pin, path, where = _pin(name), Path(path), f" ({origin})" if origin else ""
    if not path.is_file(): raise ToolPinError(f"{pin['label']}{where}: {path} is not a file; install {pin['label']} {pin['version']} from {pin['source']}")
    actual = hash_file(path)
    if not is_pinned(name, actual): raise ToolPinError(f"{pin['label']}{where}: {path} has SHA-256 {actual}, which is not a pinned build; expected {pin['label']} {pin['version']} from {pin['source']} (SHA-256 {' or '.join(pin['sha256'])})")
    return path
def env_override(name, environ=None):
    var = _pin(name).get("env") or ""
    return require(name, Path(val), origin=f"{var} override") if (val := (os.environ if environ is None else environ).get(var)) else None
def _version_key(text):
    core, _, pre = str(text).partition("-")
    parts = ([int(p) for p in re.findall(r"\d+", core)[:3]] + [0, 0, 0])[:3]
    labels = tuple((0, int(i), "") if i.isdigit() else (1, 0, i) for i in pre.split(".")) if pre else ()
    return (*parts, 0 if pre else 1, labels)
def _prerelease(text): return "-" in str(text)
def roll_forward_accepts(policy, requested, candidate):
    want, have = _version_key(requested), _version_key(candidate)
    if (_prerelease(candidate) and not _prerelease(requested)) or have < want: return False
    width = {"disable": 5, "latestpatch": 2, "minor": 1, "latestminor": 1, "major": 0, "latestmajor": 0}.get(policy.casefold())
    if width is None: raise ToolPinError(f"unknown rollForward {policy!r}; expected one of {', '.join(ROLL_FORWARD)}")
    return have[:width] == want[:width]
def registered_install_location():
    try: import winreg
    except ImportError: return None
    for view in (winreg.KEY_WOW64_32KEY, winreg.KEY_WOW64_64KEY):
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\dotnet\Setup\InstalledVersions\x64", 0, winreg.KEY_READ | view) as key: val, kind = winreg.QueryValueEx(key, "InstallLocation")
            if kind in (winreg.REG_SZ, winreg.REG_EXPAND_SZ) and isinstance(val, str) and val.strip(): return os.path.expandvars(val.strip())
        except OSError: continue
    return None
def dotnet_roots(environ=None):
    environ, found = os.environ if environ is None else environ, {}
    for val in (environ.get("DOTNET_ROOT"), registered_install_location(), str(Path(environ.get("ProgramFiles", r"C:\Program Files")) / "dotnet")):
        if val: found.setdefault(os.path.normcase(os.path.realpath(val)), Path(val))
    return list(found.values())
def _subdirs(path):
    try: return [p for p in path.iterdir() if p.is_dir()]
    except OSError: return []
def installed_frameworks(roots):
    found = {}
    for folder in (p for root in roots for p in _subdirs(Path(root) / "shared")): found.setdefault(folder.name, []).extend(p.name for p in _subdirs(folder))
    return found
def _download_step(framework, version):
    major = _version_key(version)[0]
    step = f"download the {_DOTNET_PRODUCT.get(framework, framework)} {major}.0 Windows x64 installer from https://dotnet.microsoft.com/download/dotnet/{major}.0 and run it"
    return f"{step} (or: winget install {w}.{major})" if (w := _DOTNET_WINGET.get(framework)) else step
def required_frameworks(runtimeconfig):
    try: opts = read_json(runtimeconfig)["runtimeOptions"]
    except (OSError, ValueError, KeyError, TypeError) as exc: raise ToolPinError(f"{runtimeconfig}: unreadable runtimeconfig.json ({type(exc).__name__})") from None
    rows = list(opts.get("frameworks") or []) + ([opts["framework"]] if isinstance(opts.get("framework"), dict) else [])
    default, valid_rf, out = opts.get("rollForward", "Minor"), {p.casefold() for p in ROLL_FORWARD}, []
    for row in rows:
        if not (isinstance(row, dict) and isinstance(row.get("name"), str) and isinstance(row.get("version"), str)): raise ToolPinError(f"{runtimeconfig}: malformed framework entry")
        policy = row.get("rollForward", default)
        if not isinstance(policy, str) or policy.casefold() not in valid_rf: raise ToolPinError(f"{runtimeconfig}: unknown rollForward {policy!r}")
        out.append((row["name"], row["version"], policy))
    return out
def _later(policy, version):
    major, minor = _version_key(version)[:2]
    return {"disable": "exactly this version", "latestpatch": f"or a later {major}.{minor}.x", "minor": f"or a later {major}.x", "latestminor": f"or a later {major}.x"}.get(policy.casefold(), "or any later version")
def check_dotnet(name, exe, *, environ=None):
    pin, exe = _pin(name), Path(exe)
    if not (need := pin.get("dotnet")): return {"tool": name, "dotnet": "NOT_REQUIRED"}
    base = exe.parent
    if need["kind"] == "bundled":
        missing = [rel for rel in need.get("files", []) if not (base / rel).is_file()]
        if (cfg := need.get("runtimeconfig")):
            try:
                if not read_json(base / cfg)["runtimeOptions"].get("includedFrameworks"): missing.append(cfg + " (not self-contained)")
            except (OSError, ValueError, KeyError, TypeError): missing.append(cfg)
        if missing: raise ToolPinError(f"{pin['label']} {pin['version']} ships its own .NET runtime, but {', '.join(missing)} is missing beside {exe}; reinstall {pin['label']} {pin['version']} from {pin['source']}")
        return {"tool": name, "dotnet": "BUNDLED"}
    if need["kind"] != "framework": raise ToolPinError(f"{name}: unknown dotnet kind {need['kind']!r}")
    installed, rows = installed_frameworks(dotnet_roots(environ)), []
    for fw, ver, policy in required_frameworks(base / need["runtimeconfig"]):
        fits = sorted((v for v in installed.get(fw, []) if roll_forward_accepts(policy, ver, v)), key=_version_key)
        if not fits: raise ToolPinError(f"{pin['label']} {pin['version']} needs {fw} {ver} ({_later(policy, ver)}, rollForward {policy}), which is not installed; {_download_step(fw, ver)}, then run go again")
        rows.append({"framework": fw, "requested": ver, "roll_forward": policy, "found": fits[-1]})
    return {"tool": name, "dotnet": "FRAMEWORK", "frameworks": rows}
# config/ holds the shipped pins; <tools>/tool-pins.json holds the versions this PC took or refused by itself.
REGISTRY, LISTS, STATE = load_tool_registry(), manifest("loot")["lists"], "tool-pins.json"
SOURCES = {t: e["source"] for t, e in REGISTRY.items() if e["enabled"] and "asset" in e["source"]} | LISTS  # renewed without a person
_SHIPPED, _raised = copy.deepcopy((SOURCES, TOOL_PINS)), False
def _state(tools): return {"raised": {}, "refused": {}, **(d if isinstance(d := read_json_or(Path(tools) / STATE, {}), dict) else {})}
def _save(ctx, state): write_json(Path(ctx.tools) / STATE, state), apply(ctx.tools)
def pin_id(tid): return tid if tid in TOOL_PINS else REGISTRY[tid]["manifest"] if tid in REGISTRY else "loot"
def _name(tid): return REGISTRY[tid]["label"] if tid in REGISTRY else f"LOOT {tid}"
def _tag(src): return src.get("tag") or src["commit"][:12]
def apply(tools):
    """Put this PC's versions over the shipped pins; a program version that ships the same or a newer one wins."""
    global _raised
    if not ((rows := _state(tools)["raised"]) or _raised): return
    newer, _raised = __import__("modops").version_newer, bool(rows)
    for live, shipped in zip((SOURCES, TOOL_PINS), _SHIPPED):
        for key, value in shipped.items(): live[key].clear(), live[key].update(copy.deepcopy(value))
    for tid, row in rows.items():
        if tid in LISTS and newer(row["source"]["pinned"], LISTS[tid]["pinned"]): LISTS[tid].update(row["source"])
        elif tid in REGISTRY and newer(row["pin"]["version"], TOOL_PINS[pin_id(tid)]["version"]): TOOL_PINS[pin_id(tid)].update(row["pin"]), SOURCES.get(tid, {}).update(row.get("source", {}))
def _newest(src):
    """The publisher's newest release with the SHA-256 GitHub states for it, or None."""
    import modops
    if not modops.version_newer(tag := modops.github_latest(src["repo"]), src["tag"]): return None
    old, new = src["tag"].lstrip("v"), tag.lstrip("v")
    asset = modops.github_asset(src["repo"], tag, src["asset"].replace(old, new).replace(old.replace(".", ""), new.replace(".", "")))
    return {**src, "tag": tag, "asset": asset["name"], "sha256": asset["sha256"]}
def _newest_list(src):
    """LOOT's newest list for the LOOT in use, checked against the hash git states and read once, or None."""
    import modops, modops_bashtags
    api, name = f"{modops.GITHUB_API}/repos/{src['repo']}/", src["path"].rpartition("/")[2]
    heads = {b["name"]: b["commit"]["sha"] for b in modops.request_json(api + "branches?per_page=100") if re.fullmatch(r"v[\d.]+", b["name"]) and not modops.version_newer(b["name"], SOURCES["loot"]["tag"])}
    if (commit := heads[branch := max(heads, key=modops.version_key)]) == src["commit"]: return None
    stated = next(f["sha"] for f in modops.request_json(f"{api}contents?ref={commit}") if f["name"] == name)
    data = base64.b64decode(modops.request_json(f"{api}git/blobs/{stated}")["content"])
    if hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest() != stated: raise ValueError(f"{name}: hash mismatch")
    modops_bashtags.parse_yaml(data.decode("utf-8-sig"))
    return {**src, "branch": branch, "commit": commit, "pinned": str(datetime.date.today()), "sha256": hashlib.sha256(data).hexdigest(), "url": f"https://raw.githubusercontent.com/{src['repo']}/{commit}/{name}"}
def _try_out(ctx, tid, folder, version, page):
    """The pin of a new program, after a virus scan and after its start, version, small job and output format were seen in a scratch folder."""
    import modops, modops_selfupdate
    pid, exes = pin_id(tid), list(folder.rglob(REGISTRY[tid]["exe"]))
    if bad := f"{len(exes)} files named {REGISTRY[tid]['exe']}" if len(exes) != 1 else modops_selfupdate.defender_hit(folder, _name(tid)): raise ToolPinError(bad)
    modops.with_dotnet(ctx, modops.require_tool_dotnet, pid, exes[0])
    with tempfile.TemporaryDirectory(prefix="modops-trial-") as tmp:
        for step in manifest(pid).get("trial", ()):
            said = run_hidden([str(exes[0]), *(a.replace("{exe}", str(exes[0])) for a in step["argv"])], cwd=tmp, timeout=120, text=False).stdout.decode("utf-8", "replace").replace("\r", "")
            if not re.search(step["says"].replace("{tag}", re.escape(version)), said): raise ToolPinError(f"unexpected answer to {' '.join(step['argv'])}: {said[-200:]}")
    return {**TOOL_PINS[pid], "version": version, "source": page, "sha256": {hash_file(exes[0]): f"{exes[0].name} {version}"}}
def _rule(tid): return next((n for n, rule in __import__("modops_rules").RULES.items() if pin_id(tid) in rule.get("pins", ())), None)
def renew(ctx):
    """Weekly: take every newer official release that passes its hash, the virus scan and the trial. Its next real run decides whether it stays."""
    import modops
    for tid, src in [(t, dict(s)) for t, s in SOURCES.items()]:
        state = _state(ctx.tools)
        try:
            if not (new := (_newest_list if tid in LISTS else _newest)(src)) or _tag(new) in state["refused"].get(tid, ()): continue
            row = {"source": new, "before": state["raised"].get(tid), "on_trial": bool(_rule(tid))}
            if tid not in LISTS: row["pin"] = _try_out(ctx, tid, modops.fetch_tool(ctx, pin_id(tid), new), new["tag"], f"https://github.com/{new['repo']}/releases/tag/{new['tag']}")
            else: (path := Path(ctx.tools) / "loot-data" / new["path"]).unlink(missing_ok=True), modops.download_verified(new["url"], path, new["sha256"])
        except (ToolPinError, subprocess.SubprocessError) as exc:
            state["refused"].setdefault(tid, []).append(_tag(new)), shutil.rmtree(Path(ctx.tools) / pin_id(tid) / new["sha256"][:12], ignore_errors=True)
            print(f"[tools] {_name(tid)} {_tag(new)} 試跑沒有通過，繼續用 {_tag(src)}：{exc}")
        except (modops.ModopsError, OSError, ValueError, KeyError, StopIteration) as exc: print(f"[tools] {_name(tid)}：這次查不到或拿不到新版，下週再試（{type(exc).__name__}: {exc}）")
        else: state["raised"][tid] = print(f"[tools] {_name(tid)}：{_tag(src)} -> {_tag(new)}") or row
        _save(ctx, state)
def adopt(ctx, entry):
    """A tool only the Nexus website offers: its verified file was just installed as a mod, so its program counts beside the one before."""
    folder = Path(ctx.mo2) / "mods" / entry["name"]
    for tid in (t for t, e in REGISTRY.items() if entry.get("modid") and e["source"].get("modid") == entry["modid"] and "manifest" in e and t not in SOURCES):
        if any(matches(pin_id(tid), p) for p in folder.rglob(REGISTRY[tid]["exe"])): continue
        pin, state = _try_out(ctx, tid, folder, entry["version"], f"https://www.nexusmods.com/skyrimspecialedition/mods/{entry['modid']}"), _state(ctx.tools)
        state["raised"][tid] = {"pin": {**pin, "sha256": {**TOOL_PINS[pin_id(tid)]["sha256"], **pin["sha256"]}}}
        _save(ctx, state)
def settle(ctx):
    """After the offline steps: a version on trial whose tool ran stays when its result is good; else the one before returns and this one is not taken again."""
    from modops_rules import RULES, pending
    ran = {k: v[-1]["reason"] for k, v in ((getattr(ctx, "_go_report", None) or {}).get("tools") or {}).items() if v[-1]["decision"] == "RAN"}
    state = _state(ctx.tools)
    trial = {t: r for t, row in state["raised"].items() if row.get("on_trial") and RULES[r := _rule(t)]["label"] in ran}
    with contextlib.suppress(OSError, ValueError, KeyError, RuntimeError):  # unknown: it stays on trial
        due = pending(ctx) if trial else {}
        for tid, rule in trial.items():
            row, folder = state["raised"].pop(tid), Path(ctx.tools) / pin_id(tid)
            if good := "no PASS" not in ran["LOOT"] if rule == "loot" else rule not in due: state["raised"][tid] = {k: row[k] for k in ("source", "pin") if k in row}
            else:
                state["refused"].setdefault(tid, []).append(_tag(row["source"])), shutil.rmtree(folder / row["source"]["sha256"][:12], ignore_errors=True)
                if row["before"]: state["raised"][tid] = row["before"]
            print(f"[tools] {_name(tid)} {_tag(row['source'])} 實際執行" + ("成功，之後都用這一版" if good else "沒有成功，已換回前一版，不再使用這一版"))
            _save(ctx, state)
            used = {d for d in folder.glob("*/") if tid in REGISTRY and any(matches(pin_id(tid), p) for p in d.rglob(REGISTRY[tid]["exe"]))}
            for old in set(folder.glob("*/")) - used if used else (): shutil.rmtree(old, ignore_errors=True)  # only the version in use stays

import base64, contextlib, copy, datetime, hashlib, os, re, shutil, subprocess, tempfile
from pathlib import Path
from modops_shared import (
    _E_OVKT, ap, cfnin, dec_r, ga, gd, geq, gl, glist, gmap, gstr, gt, hash_file, is_dict, is_text, isd, isf, j1, jc,
    lne, load_consts, mk, mku, mp, ng, nisf, ntext, nx, push, read_json, read_json_or, rm_tree, run_hidden, sk, sub2,
    unlink_ok, veq, vget, vin, vit, vne, vupd, write_json,
)
load_consts(globals(), "toolpins_c")
from modops_tool_engine import load_tool_registry, manifest
class ToolPinError(ValueError): """A tool executable or its runtime does not match the pin table."""
TOOL_PINS = {k: manifest(k)["pin"] for k in _QT100} | {"xedit": manifest("xedit_check")["pin"]}
_INLINE = {tid: {"dotnet": None, **e["pin"]} for tid, e in load_tool_registry().items() if e["enabled"] and "pin" in e}
if (clash := set(_INLINE) & set(TOOL_PINS)): raise ToolPinError(f"tool registry redefines pinned tools: {sorted(clash)}")
TOOL_PINS.update(_INLINE)
_DOTNET_WINGET = {"Microsoft.NETCore.App": "Microsoft.DotNet.Runtime", "Microsoft.WindowsDesktop.App": "Microsoft.DotNet.DesktopRuntime", "Microsoft.AspNetCore.App": "Microsoft.DotNet.AspNetCore"}
_DOTNET_PRODUCT = {"Microsoft.NETCore.App": ".NET Runtime", "Microsoft.WindowsDesktop.App": ".NET Desktop Runtime", "Microsoft.AspNetCore.App": "ASP.NET Core Runtime"}
ROLL_FORWARD = _QT101
def _pin(name):
    if name not in TOOL_PINS: raise ToolPinError(f"no tool pin named {name!r}")
    return TOOL_PINS[name]
def is_pinned(name, sha256): return sha256 in _pin(name)["sha256"]
def matches(name, path): return isf(path) and is_pinned(name, hash_file(path))
def require(name, path, *, origin=None):
    pin, path, where = _pin(name), Path(path), f" ({origin})" if origin else ""
    if nisf(path): raise ToolPinError(f"{pin['label']}{where}: {path} is not a file; install {pin['label']} {pin['version']} from {pin['source']}")
    actual = hash_file(path)
    if not is_pinned(name,
            actual): raise ToolPinError('{}{}: {} has SHA-256 {}, which is not a pinned build; expected {} {} from {} (SHA-256 {})'.format(pin['label'],
                    where, path, actual, pin['label'], pin['version'], pin['source'], ' or '.join(pin['sha256'])))
    return path
def env_override(name, environ=None):
    var = gstr(_pin(name), "env")
    return require(name, Path(val), origin=f"{var} override") if (val := (os.environ if environ is None else environ).get(var)) else None
def _version_key(text):
    core, _, pre = str(text).partition("-")
    parts = ([int(p) for p in _QR102.findall(core)[:3]] + [0, 0, 0])[:3]
    labels = tuple((0, int(i), "") if i.isdigit() else (1, 0, i) for i in pre.split(".")) if pre else ()
    return (*parts, 0 if pre else 1, labels)
def _prerelease(text): return "-" in str(text)
def roll_forward_accepts(policy, requested, candidate):
    want = _version_key(requested)
    have = _version_key(candidate)
    if (_prerelease(candidate) and not _prerelease(requested)) or have < want: return False
    width = mk('disable latestpatch minor latestminor major latestmajor', 5, 2, 1, 1, 0, 0).get(policy.casefold())
    if width is None: raise ToolPinError('unknown rollForward {!r}; expected one of {}'.format(policy, jc(ROLL_FORWARD)))
    return have[:width] == want[:width]
def registered_install_location():
    try: import winreg
    except ImportError: return
    for view in (winreg.KEY_WOW64_32KEY, winreg.KEY_WOW64_64KEY):
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\dotnet\Setup\InstalledVersions\x64", 0, winreg.KEY_READ | view) as key: val, kind = winreg.QueryValueEx(key, "InstallLocation")
            if kind in (winreg.REG_SZ, winreg.REG_EXPAND_SZ) and is_text(val) and val.strip(): return os.path.expandvars(val.strip())
        except OSError: continue
    return
def dotnet_roots(environ=None):
    environ, found = os.environ if environ is None else environ, {}
    for val in (environ.get("DOTNET_ROOT"), registered_install_location(), str(Path(environ.get("ProgramFiles", r"C:\Program Files"), "dotnet"))):
        if val: found.setdefault(os.path.normcase(os.path.realpath(val)), Path(val))
    return list(found.values())
def _subdirs(path):
    try: return [p for p in path.iterdir() if isd(p)]
    except OSError: return []
def installed_frameworks(roots):
    found = {}
    for folder in (p for root in roots for p in _subdirs(Path(root, "shared"))): found.setdefault(folder.name, []).extend(p.name for p in _subdirs(folder))
    return found
def _download_step(framework, version):
    major = _version_key(version)[0]
    step = 'download the {} {}.0 Windows x64 installer from https://dotnet.microsoft.com/download/dotnet/{}.0 and run it'.format(
            _DOTNET_PRODUCT.get(framework, framework), major, major)
    return '{} (or: winget install {}.{})'.format(step, w, major) if (w := _DOTNET_WINGET.get(framework)) else step
def required_frameworks(runtimeconfig):
    try: opts = read_json(runtimeconfig)["runtimeOptions"]
    except _E_OVKT as exc: raise ToolPinError('{}: unreadable runtimeconfig.json ({})'.format(runtimeconfig, type(exc).__name__)) from None
    default = opts.get("rollForward", "Minor")
    valid_rf = {p.casefold() for p in ROLL_FORWARD}
    out = []
    for row in (list(glist(opts, "frameworks")) + ([opts["framework"]] if is_dict(opts.get("framework")) else [])):
        if not (is_dict(row) and is_text(row.get("name")) and is_text(row.get("version"))): raise ToolPinError(f"{runtimeconfig}: malformed framework entry")
        policy = row.get("rollForward", default)
        if ntext(policy) or cfnin(policy, valid_rf): raise ToolPinError(f"{runtimeconfig}: unknown rollForward {policy!r}")
        ap(out, row["name"], row["version"], policy)
    return out
def _later(policy, version):
    major, minor = _version_key(version)[:2]
    return mk('disable latestpatch minor latestminor', "exactly this version", 'or a later {}.{}.x'.format(major, minor), f"or a later {major}.x",
            f"or a later {major}.x").get(policy.casefold(), "or any later version")
def check_dotnet(name, exe, *, environ=None):
    pin, exe = _pin(name), Path(exe)
    if not (need := pin.get("dotnet")): return {"tool": name, "dotnet": "NOT_REQUIRED"}
    base = exe.parent
    if veq(need, "kind", "bundled"):
        missing = [rel for rel in gl(need, "files") if nisf(base / rel)]
        if (cfg := need.get("runtimeconfig")):
            try:
                if ng(read_json(base / cfg)["runtimeOptions"], "includedFrameworks"): missing.append(cfg + " (not self-contained)")
            except _E_OVKT: missing.append(cfg)
        if missing: raise ToolPinError('{} {} ships its own .NET runtime, but {} is missing beside {}; reinstall {} {} from {}'.format(pin['label'],
                pin['version'], jc(missing), exe, pin['label'], pin['version'], pin['source']))
        return {"tool": name, "dotnet": "BUNDLED"}
    if vne(need, "kind", "framework"): raise ToolPinError(f"{name}: unknown dotnet kind {need['kind']!r}")
    installed = installed_frameworks(dotnet_roots(environ))
    rows = []
    for fw, ver, policy in required_frameworks(base / need["runtimeconfig"]):
        if not (fits := sk((v for v in gl(installed, fw) if roll_forward_accepts(policy, ver, v)),
                _version_key)): raise ToolPinError(
                        '{} {} needs {} {} ({}, rollForward {}), which is not installed; {}, then run go again'.format(pin['label'], pin['version'], fw,
                                ver, _later(policy, ver), policy, _download_step(fw, ver)))
        rows.append(mk('framework requested roll_forward found', fw, ver, policy, fits[-1]))
    return {"tool": name, "dotnet": "FRAMEWORK", "frameworks": rows}
# config/ holds the shipped pins; <tools>/tool-pins.json holds the versions this PC took or refused by itself.
REGISTRY = load_tool_registry()
LISTS = manifest("loot")["lists"]
STATE = "tool-pins.json"
SOURCES = {t: e["source"] for t, e in REGISTRY.items() if e["enabled"] and "asset" in e["source"]} | LISTS  # renewed without a person
_SHIPPED = copy.deepcopy((SOURCES, TOOL_PINS))
_raised = False
def _state(tools): return {"raised": {}, "refused": {}, **(d if is_dict(d := read_json_or(Path(tools, STATE), {})) else {})}
def _save(ctx, state): write_json(Path(ctx.tools, STATE), state), apply(ctx.tools)
def pin_id(tid): return tid if tid in TOOL_PINS else sub2(REGISTRY, tid, "manifest") if tid in REGISTRY else "loot"
def _name(tid): return sub2(REGISTRY, tid, "label") if tid in REGISTRY else f"LOOT {tid}"
def _tag(src): return src.get("tag") or src["commit"][:12]
def apply(tools):
    global _raised
    if not ((rows := _state(tools)["raised"]) or _raised): return
    newer = __import__("modops").version_newer
    _raised = bool(rows)
    for live, shipped in zip((SOURCES, TOOL_PINS), _SHIPPED):
        for key, value in shipped.items(): live[key].clear(), live[key].update(copy.deepcopy(value))
    for tid, row in rows.items():
        if tid in LISTS and newer(sub2(row, "source", "pinned"), sub2(LISTS, tid, "pinned")): vupd(LISTS, tid, row["source"])
        elif tid in REGISTRY and newer(sub2(row, "pin", "version"),
                sub2(TOOL_PINS, pin_id(tid), "version")): TOOL_PINS[pin_id(tid)].update(row["pin"]), gd(SOURCES, tid).update(gd(row, "source"))
def _newest(src):
    import modops
    if not modops.version_newer(tag := modops.github_latest(src["repo"]), src["tag"]): return
    old = src["tag"].lstrip("v")
    new = tag.lstrip("v")
    asset = modops.github_asset(src["repo"], tag, src["asset"].replace(old, new).replace(old.replace(".", ""), new.replace(".", "")))
    return {**src, "tag": tag, "asset": asset["name"], "sha256": asset["sha256"]}
def _newest_list(src):
    import modops, modops_bashtags
    api = '{}/repos/{}/'.format(modops.GITHUB_API, src['repo'])
    name = src["path"].rpartition("/")[2]
    heads = {b["name"]: sub2(b, "commit", "sha") for b in modops.request_json(api + "branches?per_page=100") if re.fullmatch(r"v[\d.]+",
            b["name"]) and not modops.version_newer(b["name"], sub2(SOURCES, "loot", "tag"))}
    if (commit := heads[branch := max(heads, key=modops.version_key)]) == src["commit"]: return
    stated = next(f["sha"] for f in modops.request_json(f"{api}contents?ref={commit}") if veq(f, "name", name))
    data = base64.b64decode(modops.request_json(f"{api}git/blobs/{stated}")["content"])
    if hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest() != stated: raise ValueError(f"{name}: hash mismatch")
    modops_bashtags.parse_yaml(data.decode("utf-8-sig"))
    return mku(src, 'branch commit pinned sha256 url', branch, commit, str(datetime.date.today()), hashlib.sha256(data).hexdigest(),
            'https://raw.githubusercontent.com/{}/{}/{}'.format(src['repo'], commit, name))
def _try_out(ctx, tid, folder, version, page):
    import modops, modops_selfupdate
    pid = pin_id(tid)
    exes = list(folder.rglob(sub2(REGISTRY, tid, "exe")))
    if bad := f"{len(exes)} files named {sub2(REGISTRY, tid, 'exe')}" if lne(exes, 1) else modops_selfupdate.defender_hit(folder,
            _name(tid)): raise ToolPinError(bad)
    _c0 = exes[0]
    modops.with_dotnet(ctx, modops.require_tool_dotnet, pid, _c0)
    with tempfile.TemporaryDirectory(prefix="modops-trial-") as tmp:
        for step in gt(manifest(pid), "trial"):
            said = dec_r(run_hidden([str(_c0), *(a.replace("{exe}", str(_c0)) for a in step["argv"])], cwd=tmp, timeout=120,
                    text=False).stdout).replace("\r", "")
            if not re.search(step["says"].replace("{tag}", re.escape(version)),
                    said): raise ToolPinError('unexpected answer to {}: {}'.format(j1(step['argv']), said[-200:]))
    return {**TOOL_PINS[pid], "version": version, "source": page, "sha256": {hash_file(_c0): f"{_c0.name} {version}"}}
def _rule(tid): return nx((n for n, rule in __import__("modops_rules").RULES.items() if pin_id(tid) in gt(rule, "pins")))
def renew(ctx):
    import modops
    for tid, src in [(t, dict(s)) for t, s in SOURCES.items()]:
        state = _state(ctx.tools)
        try:
            if not (new := (_newest_list if tid in LISTS else _newest)(src)) or _tag(new) in gt(state["refused"], tid): continue
            row = {"source": new, "before": vget(state, "raised", tid), "on_trial": bool(_rule(tid))}
            if tid not in LISTS: row["pin"] = _try_out(ctx, tid, modops.fetch_tool(ctx, pin_id(tid), new), new["tag"],
                    'https://github.com/{}/releases/tag/{}'.format(new['repo'], new['tag']))
            else: unlink_ok(path := Path(ctx.tools, "loot-data", new["path"])), modops.download_verified(new["url"], path, new["sha256"])
        except (ToolPinError, subprocess.SubprocessError) as exc:
            push(state["refused"], tid, _tag(new)), rm_tree(Path(ctx.tools, pin_id(tid), new["sha256"][:12]))
            print('[tools] {} {} 試跑沒有通過，繼續用 {}：{}'.format(_name(tid), _tag(new), _tag(src), exc))
        except (modops.ModopsError, OSError, ValueError, KeyError,
                StopIteration) as exc: print('[tools] {}：這次查不到或拿不到新版，下週再試（{}: {}）'.format(_name(tid), type(exc).__name__, exc))
        else: state["raised"][tid] = print('[tools] {}：{} -> {}'.format(_name(tid), _tag(src), _tag(new))) or row
        _save(ctx, state)
def adopt(ctx, entry):
    folder = mp(ctx, entry["name"])
    for tid in (t for t, e in REGISTRY.items() if entry.get("modid") and geq(e["source"], "modid", entry["modid"]) and "manifest" in e and t not in SOURCES):
        if any(matches(pin_id(tid), p) for p in folder.rglob(sub2(REGISTRY, tid, "exe"))): continue
        pin = _try_out(ctx, tid, folder, entry["version"], f"https://www.nexusmods.com/skyrimspecialedition/mods/{entry['modid']}")
        state = _state(ctx.tools)
        state["raised"][tid] = {"pin": {**pin, "sha256": {**sub2(TOOL_PINS, pin_id(tid), "sha256"), **pin["sha256"]}}}
        _save(ctx, state)
def settle(ctx):
    from modops_rules import RULES, pending
    ran = {k: sub2(v, -1, "reason") for k, v in (gmap(ga(ctx, "_go_report") or {}, "tools")).items() if veq(v[-1], "decision", "RAN")}
    state = _state(ctx.tools)
    trial = {t: r for t, row in vit(state, "raised") if row.get("on_trial") and vin(RULES[r := _rule(t)], "label", ran)}
    with contextlib.suppress(OSError, ValueError, KeyError, RuntimeError):  # unknown: it stays on trial
        due = pending(ctx) if trial else {}
        for tid, rule in trial.items():
            row = state["raised"].pop(tid)
            folder = Path(ctx.tools, pin_id(tid))
            if good := "no PASS" not in ran["LOOT"] if rule == "loot" else rule not in due: state["raised"][tid] = {k: row[k] for k in _QT104 if k in row}
            else:
                push(state["refused"], tid, _tag(row["source"])), rm_tree(folder / sub2(row, "source", "sha256")[:12])
                if row["before"]: state["raised"][tid] = row["before"]
            print('[tools] {} {} 實際執行'.format(_name(tid), _tag(row['source'])) + ("成功，之後都用這一版" if good else "沒有成功，已換回前一版，不再使用這一版"))
            _save(ctx, state)
            used = {d for d in folder.glob("*/") if tid in REGISTRY and any(matches(pin_id(tid), p) for p in d.rglob(sub2(REGISTRY, tid, "exe")))}
            for old in set(folder.glob("*/")) - used if used else (): rm_tree(old)  # only the version in use stays

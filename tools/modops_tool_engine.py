"""Shared tool helpers: manifests, declarative tool registry, lazy modops import, guards and the idle check."""
import functools, json, re, subprocess
from pathlib import Path
from modops_shared import read_json, read_json_or
ROOT = Path(__file__).resolve().parent.parent
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
PLUGIN_SUFFIXES = (".esp", ".esm", ".esl")
# Registry rules: str = full regex, list = every item, tuple = any variant, dict = closed key set ("!" = required), else exact type.
_ID, _HEX, _TEXT, _BARE = r"[a-z0-9_]{1,32}", r"[0-9a-f]{64}", r".*\S.*", r"(?!.*\.\.)(?!(?i:con|prn|aux|nul|(com|lpt)[1-9]) *(?:[./]|$))\w([\w .+()-]*[\w+()-])?"
_EXE = r"(?i)(?!(cmd|powershell|pwsh|pythonw?[\d.]*|wscript|cscript|mshta|rundll32|bash|sh)[ .]*\.exe$)" + _BARE + r"(?<=\.exe)"
_ARGV = [r"\{(output|data|profile)\}|[\w.:=+-]+"]
_GITHUB = {"kind!": "github", "repo!": r"[\w-]+/(?!\.+$)[\w.-]+", "modid": int}
_SOURCE = (_GITHUB, _GITHUB | {"tag!": r"[\w.+-]+", "asset!": _BARE, "sha256!": _HEX}, {"kind!": "nexus", "modid!": int}, {"kind!": "direct"},
    {"kind!": "direct", "url!": r"https:/{2}(?![a-z0-9.-]*nexusmods\.com)[a-z0-9.-]+/\S+", "sha256!": _HEX})  # Nexus: owner clicks
_ENTRY = {"label!": _TEXT, "enabled!": bool, "source!": _SOURCE, "exe": _EXE, "manifest": _ID, "lock": _ID, "supersedes": [int], "note": _TEXT,
    "pin": {"label!": _TEXT, "version!": _TEXT, "source!": _TEXT, "sha256!": dict, "env": r"MODOPS_[A-Z0-9_]+", "dotnet": (dict, type(None))},
    "run": {"argv!": _ARGV, "output_mod!": _BARE, "timeout": int, "require": [_BARE]},
    "dag": {"tags!": [_ID], "after": [_ID], "before": [_ID], "input_dirs": [f"{_BARE}(/{_BARE})*"]}}
@functools.lru_cache(maxsize=None)
def manifest(name, kind="tools"): return read_json(ROOT / "config" / kind / f"{name}.json")
def rows(items): return tuple(tuple(r) for r in items)
def modops(): return __import__("modops")
def need(cond, msg, exc=ValueError):
    if not cond: raise exc(msg)
def require_idle(task):
    from modops_worldqa import mo2_running
    need(not (mo2_running() or modops().skyrim_running()), f"close MO2 and Skyrim before {task}")
def _ok(v, rule):
    if isinstance(rule, str): return isinstance(v, str) and re.fullmatch(rule, v, re.A) is not None
    if isinstance(rule, list): return isinstance(v, list) and all(_ok(x, rule[0]) for x in v)
    if isinstance(rule, tuple): return any(_ok(v, r) for r in rule)
    if isinstance(rule, dict): return isinstance(v, dict) and set(v) <= {k.rstrip("!") for k in rule} and all(_ok(v[n], r) if (n := k.rstrip("!")) in v else n == k for k, r in rule.items())
    return type(v) is rule and (rule is not int or v > 0)
def _pin(entry):  # the entry's pin record and its SHA-256 values
    if "lock" in entry: row = manifest("bootstrap-lock", "")["artifacts"].get(entry["lock"]) or {}
    else: row = (manifest(entry["manifest"]) if "manifest" in entry else entry).get("pin") or {}
    return row, [sha] if isinstance(sha := row.get("sha256"), str) else list(sha or ())
def validate_tool_entry(tid, entry):
    where = f"tool registry {tid!r}"
    need(_ok(tid, _ID) and isinstance(entry, dict), f"{where}: invalid id or entry")
    need(_ok(entry, _ENTRY), f"{where}: invalid, missing or unknown key; see {[k for k in entry if not _ok(entry[k], _ENTRY.get(k, _ENTRY.get(k + '!', ())))]}")
    host = "." + entry["source"].get("url", "//").split("/")[2].rstrip(".")
    need(not host.endswith(tuple(manifest("network-closure", "")["nexus_cdn_suffixes"])), f"{where}: Nexus CDN URL")
    need(len({"manifest", "lock", "pin"} & set(entry)) <= 1, f"{where}: more than one pin source")
    need("run" not in entry or "exe" in entry and "lock" not in entry, f"{where}: run needs exe and an executable pin, not an archive lock")
    need(not entry["enabled"] or _ok(shas := _pin(entry)[1], [_HEX]) and shas, f"{where}: enabled without a valid SHA-256 pin")
    return entry
def load_tool_registry(path=None):
    doc = read_json(path) if path else manifest("tool-registry", "")
    need(_ok(doc, {"schema!": r"modops\.tool-registry\.v1", "tools!": dict}), "tool registry: invalid schema or top-level keys")
    return {tid: validate_tool_entry(tid, entry) for tid, entry in doc["tools"].items()}
def render_tool_argv(entry, *, output, data, profile):
    values = {"{output}": str(output), "{data}": str(data), "{profile}": str(profile)}
    need(_ok(argv := entry["run"]["argv"], _ARGV) and all(v and v[0] != "-" for v in values.values()), "unsafe tool arguments")
    return [values.get(arg, arg) for arg in argv]
def registry_supersedes(reg=None):
    return {t: list(e["supersedes"]) for t, e in (load_tool_registry() if reg is None else reg).items() if e["enabled"] and e.get("supersedes")}
def tool_registry_status(ctx, reg=None):
    cached = read_json_or(Path(ctx.mo2) / "modops" / "tool-updates.json", {})
    out = []
    ups = cached.get("updates") if isinstance(cached, dict) else None  # a malformed cache means "no update known"
    newer = {k: r.get("available") for r in (ups if isinstance(ups, list) else ()) if isinstance(r, dict)
             for k in (r.get("name"), r.get("repo")) if isinstance(k, (str, int))}
    for tid, e in (load_tool_registry() if reg is None else reg).items():
        (row, shas), src = _pin(e), e["source"]
        ref = src.get("repo") or src.get("modid")  # scans cache "nexus/<modid>"
        out.append({"id": tid, "label": e["label"], "status": "PINNED" if e["enabled"] else "METADATA_ONLY", "version": row.get("version"), "sha256": shas,
            "source": src["kind"], "ref": ref, "available": newer.get(ref) or newer.get(f"{src['kind']}/{ref}") or newer.get(e["label"]), "runnable": e["enabled"] and "run" in e,
            "auto_download": src["kind"] != "nexus" and bool("sha256" in src or "lock" in e and shas)})
    return out

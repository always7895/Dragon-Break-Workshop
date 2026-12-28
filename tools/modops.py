#!/usr/bin/env python3
"""Skyrim SE 1.7.104 / MO2 installer (Python standard library only)."""
from __future__ import annotations
import argparse, contextlib, ctypes, datetime as dt, fnmatch, functools, hashlib, itertools, json, ntpath, os, re, shutil, stat, struct, subprocess, sys, tempfile, time, unicodedata, zipfile, zlib, urllib.error, urllib.parse, urllib.request, xml.etree.ElementTree as ET
if __name__ == "__main__": sys.modules["modops"] = sys.modules[__name__]  # helpers that import modops share this ModopsError
from collections import Counter
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from modops_shared import (_err, _unverified, active_plugins_list, as_dict, aside_owner, atomic_replace_bytes,
    backup_completion_identity, backup_directory_identity, checked_win32, DesktopLeaseError, direct_backup_manifests,
    enabled_mods, flush_tree, folder_digest, game_launch_env, hash_cache, hash_file, hash_files_many,
    inherited_temp_dir, is_link as _is_link, md5_and_sha256, owner_gone, owner_record, OWNER_SUFFIX, pmap, pre_prune_barrier_script,
    process_start, profile_text, qa_table, read_json, read_json_dict as _json_dict, read_json_or, read_modlist_lines, require_desktop_lease,
    run_pre_prune_barrier, scan_tree, sha256_bytes, sha256_json, terminate_tree, try_or, wapi, write_json,
    write_profile_text as write_text)
import modops_tool_engine as tool_engine, modops_toolpins as toolpins
import modops_conflicts, modops_conflicts as conflicts, modops_lean
from modops_conflicts import hoisted_plugins, is_master_plugin, ordered_mods, plugin_paths, priority_order, profile_mods, read_plugin_list, read_tes4
from modops_sort import entry_category, quality_vfs_rank, sort_mod_priority, sort_plugin_order
from modops_build_pipeline import STAGES as BUILD_STAGES
from modops_compact import prefer_pluginless_variant, restore_compact_cli
from modops_compat import _plugin_header
from modops_deleted_records import OFFICIAL_CLEAN_MASTERS, qac_allowlist
from modops_first_run import MOD_NAME as _FIRST_RUN_MOD
from modops_fonts import ensure_fonts, FONT_MOD
from modops_gui_run import AutogenError, keep_file_times
from modops_lstring import OVERLAY_MOD as _REPAIR_MOD
from modops_mcm import restore_overwrite_adoptions
from modops_overwrite import QUARANTINE_MOD as stale_overwrite_mod
from modops_refcount import _index_locations
from modops_size import describe_go_resize, future_size_entries, meta_ids, parse_size, reconcile_renewal, smoke_names
from modops_stability import _installed_version, grass_apply_policy, GrassSafetyError, plugin_light_inventory, plugin_light_path
from modops_textures import pgpatcher_purple_signature
from modops_translate import FILL_MOD
from modops_vfs_engine import _tes4 as _vfs_tes4
import modops_autogen as autogen, modops_build_pipeline, modops_compact, modops_compat, modops_conflict_patch as cp, modops_deleted_records, modops_done, modops_faceforward as faceforward, modops_fastpath as fastpath, modops_first_run, modops_fonts, modops_hostlock, modops_lod, modops_lstring, modops_mcm, modops_newgame, modops_ngio, modops_overwrite, modops_refcount, modops_rules, modops_size, modops_sort, modops_stability, modops_textures, modops_translate as tr, modops_vfs_engine, modops_worldqa
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
ROOT = Path(__file__).resolve().parents[1]
RUNTIME = "1.7.104"
NEXUS_GAME = 1704
NEXUS_API = "https://api.nexusmods.com/v2/graphql"
GITHUB_API = "https://api.github.com"
_CORE = qa_table("core")
DOWNLOAD_HOSTS = tuple(_CORE["download_hosts"])
DOWNLOAD_SUFFIXES = {".zip", ".7z", ".rar"}
DOWNLOAD_CACHE_NAME = "DBW-Cache"
CACHE_DISABLED = frozenset(("off", "none", "false", "0", "disabled"))
CACHE_INDEX = "dbw-cache-index.json"
QUARANTINE_DIR, PARTIAL_STALE_SECONDS, MAX_JSON = ".dbw-quarantine", 1800, 8 * 1024 * 1024
REMOTE_KINDS, PARTIAL_SUFFIXES, BASE_MASTERS = tuple(_CORE["remote_kinds"]), tuple(_CORE["partial_suffixes"]), tuple(_CORE["base_masters"])
DATA_FOLDERS, LOOSE_DATA_SUFFIXES = set(_CORE["data_folders"]), set(_CORE["loose_data_suffixes"])
GAME_VERSION, SKSE_VERSION = (1, 7, 104, 0), (2, 3, 1)
_ARCHIVE_RESERVED_NAMES = frozenset(_CORE["reserved_names"])
_XML_DECL = re.compile(r"^\s*<\?xml[^>]*?\?>", re.I)
_FOMOD_RANK = {"Required": 0, "Recommended": 1, "Optional": 2, "CouldBeUsable": 3}  # lower dominates
_XML_DECL_ENC = re.compile(r"""\s+encoding\s*=\s*(?:"([^"]*)"|'([^']*)')""", re.I)
_PLUGIN_EXTS = (".esp", ".esm", ".esl")
class ModopsError(Exception): pass
def _req(cond, msg: str) -> None:
    if not cond: raise ModopsError(msg)
def _log_ret(msg, val=None):
    print(msg)
    return val
def _mod(ctx, *p): return ctx.mo2.joinpath("mods", *p)
def _jdump(obj, indent=2): return json.dumps(obj, ensure_ascii=False, indent=indent, default=str)
def _dry(ctx): return bool(getattr(ctx, "dry", False))
def _en(ctx): return getattr(ctx, "lang", "zh") == "en"
def _rep(ctx): return r if isinstance(r := getattr(ctx, "_go_report", None), dict) else None
def _fail_tool(ctx, name): ctx._tools_failed = {*getattr(ctx, "_tools_failed", ()), name}
def _cat_dict(ctx): return load_json(ctx.catalogue) if getattr(ctx, "catalogue", None) and Path(ctx.catalogue).is_file() else {}
def _scale(ctx): return as_dict(_cat_dict(ctx).get("scale"))
def now(): return dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
sha256 = hash_file
def _sha256_many(paths): return hash_files_many(paths, exists_only=True)
load_json = read_json
def md5(path: Path): return hash_file(path, "md5")
_PROV_BATCH = []
PROVENANCE_FIELDS, PROV_KEYS = tuple(_CORE["provenance_fields"]), tuple(map(tuple, _CORE["prov_keys"]))
REPO_PROVENANCE = ROOT / "config" / "modlist-provenance.json"
def prov_uid(r): return f"nexus:skyrimspecialedition:{r.get('modid')}:{r.get('fileid') or 'sha256:' + str(r.get('sha256'))[:16]}" if (k := r.get("kind") or ("github" if r.get("repo") else "nexus" if r.get("modid") and not r.get("url") else "")) == "nexus" else f"github:{r.get('repo')}:{r.get('tag') or ''}/{r.get('archive')}" if k == "github" else f"direct:{r['sha256'][:16]}" if r.get("url") and r.get("sha256") else "local:" + re.sub(r"[^a-z0-9]+", "-", str(r.get("name")).casefold()).strip("-")
def prov_path(ctx): return getattr(ctx, "provenance", None) or (p if not (m := Path(ctx.mo2) / "modops").is_dir() and (p := Path(getattr(ctx, "profile_dir", m))).is_dir() else m) / "modops-provenance.json"  # runtime ledger: go never dirties the tracked seed
def _ledger_for_write(path, key, kind):  # a locked ledger raises, a corrupt one moves aside: never rewritten as empty
    try: _req(isinstance(data := read_json(path := Path(path)), dict if key else kind) and (not key or isinstance(data.get(key, kind()), kind)), "wrong ledger shape")
    except FileNotFoundError: return {}
    except (ValueError, ModopsError) as exc:
        os.replace(path, aside := path.with_name(path.name + ".corrupt" + ("-" + now() if path.with_name(path.name + ".corrupt").exists() else "")))
        return _log_ret(f"[ledger] WARNING: {path.name} is corrupt ({type(exc).__name__}); kept as {aside.name}", {})
    return data
def provenance_rows(path, data=None): return [dict(zip(d.get("fields", []), r)) for r in d.get("rows", []) if isinstance(r, list)] if isinstance(d := read_json_or(path, {}) if data is None else data, dict) else []
def provenance_index(src):  # repo seed + runtime overlay, indexed per exact key
    idx, by = {}, {}
    for r in (() if isinstance(src, list) else (r for p in (REPO_PROVENANCE, prov_path(src)) for r in provenance_rows(p))): by[k] = {**by.get(k := (r.get("uid"), r.get("name")), {}), **{f: v for f, v in r.items() if v not in (None, "")}}
    for r, keys in ((r, keys) for r in (src if isinstance(src, list) else by.values()) for keys in PROV_KEYS if all(r.get(k) not in (None, "") for k in keys)): idx.setdefault((keys, *(str(r[k]).casefold() for k in keys)), []).append(r)
    return idx
@contextmanager
def batch_provenance():
    try: yield _PROV_BATCH.append({})
    finally: [record_provenance(p, None, *rows) for p, rows in _PROV_BATCH.pop().items()]
def record_provenance(path, status, *new): return _PROV_BATCH[-1].setdefault(str(path), []).extend({**r, "status": status or r.get("status")} for r in new) if _PROV_BATCH and new else _write_provenance(path, new, status)
def flush_provenance(): [(_write_provenance(p, rows), _PROV_BATCH[-1].pop(p)) for p, rows in list(_PROV_BATCH[-1].items() if _PROV_BATCH else ())]  # batch stays open; rows leave only once written
def _write_provenance(path, new, status=None):  # merge by (uid, name); rows stay, so a deleted archive stays identifiable
    by = {(r["uid"], r.get("name")): r for r in provenance_rows(path, _ledger_for_write(path, "rows", list) if new else None)}
    for r in new: by[k] = {**by.get(k := (r.get("uid") or prov_uid(r), r.get("name")), {}), **{f: r[f] for f in PROVENANCE_FIELDS if r.get(f) not in (None, "")}, "uid": k[0], "status": status or r.get("status")}
    if new: atomic_replace_bytes(Path(path), ('{"schema":"dbw.provenance.v1","fields":' + json.dumps(PROVENANCE_FIELDS) + ',"rows":[\n' + ",\n".join(json.dumps([r.get(f) for f in PROVENANCE_FIELDS], ensure_ascii=False, separators=(",", ":")) for r in sorted(by.values(), key=lambda r: (r["uid"], str(r["name"])))) + "\n]}\n").encode("utf-8"), make_parents=True, durable=True)
def resolve_provenance(q, rows):  # exact codes only; ambiguous or contradicting hits fail closed (None)
    if not q: return None
    idx, q = rows if isinstance(rows, dict) else provenance_index(list(rows)), {next((k for k, rx in (("sha256", "[0-9a-f]{64}"), ("md5", "[0-9a-f]{32}"), ("uid", ".+:.+"), ("archive", ".+")) if re.fullmatch(rx, q, re.I)), "archive"): q} if isinstance(q, str) else q
    same = lambda r, k: q.get(k) in (None, "") or r.get(k) in (None, "") or str(r[k]).casefold() == str(q[k]).casefold()
    for hits in (idx.get((keys, *(str(q[k]).casefold() for k in keys)), ()) for keys in PROV_KEYS if all(q.get(k) not in (None, "") for k in keys)):
        if hits: return hits[0] if len({(h["uid"], h.get("sha256")) for h in hits}) == 1 and all(same(h, k) for h in hits for k in ("uid", "sha256", "md5", "modid", "fileid")) else None  # first keyed hit decides
def _state_path(ctx, name: str) -> Path: return ctx.mo2 / "modops" / "states" / (sha256_bytes(name.casefold().encode("utf-8"))[:20] + ".json")
def _owned_receipt(folder: Path, receipt_name: str, schema: str, mod_name: str, *, strict=False) -> dict:
    folder = Path(folder)
    if strict and (folder.exists() or _is_link(folder)):
        _req(_plain_dir(folder) and not _is_link(folder / receipt_name), f"{mod_name}: output is not an owned directory")
        try: receipt = load_json(folder / receipt_name)
        except (OSError, ValueError): raise ModopsError(f"{mod_name}: refusing to overwrite a non-owned folder")
        _req(isinstance(receipt, dict) and receipt.get("schema") == schema and receipt.get("mod") == mod_name, f"{mod_name}: refusing to overwrite a non-owned folder")
        return receipt
    return {} if not _plain_dir(folder) or _is_link(folder / receipt_name) else receipt if (receipt := _json_dict(folder / receipt_name)).get("schema") == schema and receipt.get("mod") == mod_name else {}
def _backup_write_catalogue(path: Path, data: dict) -> Path:
    shutil.copy2(path, (backup := path.with_name(f"{path.name}.backup-{now()}-{os.urandom(3).hex()}")))
    write_catalogue(path, data)
    return backup
def _deactivate_plugins(profile_dir: Path, keys: set[str]) -> list[str]:
    if not (path := profile_dir / "plugins.txt").is_file(): return []
    lines, disabled = _lines(path), []
    for i, line in enumerate(lines):
        if line.startswith("*") and (name := line[1:].strip()).casefold() in keys:
            lines[i] = line[1:]
            disabled.append(name)
    if disabled: write_text(path, "\n".join(lines) + "\n")
    return disabled
def check_hash(path: Path, expected: str, algorithm="sha256"):
    pat = r"[0-9a-f]{64}" if algorithm == "sha256" else r"[0-9a-f]{32}"
    _req(isinstance(expected, str) and re.fullmatch(pat, expected.lower()), f"missing/invalid expected {algorithm.upper()} for {path.name}")
    _req((actual := sha256(path) if algorithm == "sha256" else md5(path)).lower() == expected.lower(), f"{path.name}: {algorithm.upper()} mismatch")
    return actual
def _lines(path: Path): return profile_text(path).splitlines()
def _is_row(line): return line.strip()[:1] not in ("", "#")
def _row_key(line): return line.strip().lstrip("*").strip().casefold() if _is_row(line) else ""  # plugins.txt or loadorder.txt
def _mod_key(line): return line.strip()[1:].strip().casefold() if line.strip()[:1] in ("+", "-") else ""  # modlist.txt
def record_tool(ctx, tool, status, reason="", ret=None):
    print(f"[tool] {tool} {status}" + (f" ({reason})" if reason else ""))
    if (report := _rep(ctx)) is not None: report.setdefault("tools", {}).setdefault(tool, []).append({"decision": status, "reason": reason})
    return ret
def catalogue_bytes(catalogue): return (json.dumps(catalogue, indent=1, ensure_ascii=False) + "\n").encode("utf-8")
def write_catalogue(path: Path, catalogue):
    atomic_replace_bytes(path, catalogue_bytes(catalogue), make_parents=True, durable=True)
    if path.with_name("modlist-changes.json").is_file(): __import__("modops_catalog").remember(path, catalogue)
def simple_name(value: str):
    _req(isinstance(value, str) and value and len(value) <= 180 and value.strip(" .") == value, "invalid mod/profile name")
    _req(value not in {".", ".."} and not re.search(r'[\\/:*?"<>|\x00-\x1f]', value), f"invalid name: {value!r}")
    _req(value.split(".")[0].rstrip(" ").upper() not in _ARCHIVE_RESERVED_NAMES, f"reserved name: {value!r}")
    return value
def archive_name(value: str):
    _req(isinstance(value, str) and Path(value).name == value and "\\" not in value, "unsafe archive name")
    _req(Path(value).suffix.lower() in DOWNLOAD_SUFFIXES, "archive must be .zip, .7z or .rar")
    return simple_name(value)
def archive_member(value):
    _req(isinstance(value, str) and value and "\x00" not in value, "unsafe archive entry")
    parts = value.replace("\\", "/").split("/")
    _req(not (ntpath.isabs(value) or any(p in ("", ".", "..") or p != p.rstrip(" .") or any(c in p for c in ':<>"|?*') or any(ord(c) < 32 or 127 <= ord(c) <= 159 for c in p) or p.split(".")[0].rstrip(" ").upper() in _ARCHIVE_RESERVED_NAMES for p in parts)), f"unsafe archive entry: {value!r}")
    return "/".join(parts)
def _strip_dot(name):
    if not isinstance(name, str): return name
    name = name.replace("\\", "/")
    while name.startswith("./"): name = name[2:]
    return None if name in ("", ".") else name
def _plain_dir(path: Path) -> bool: return path.is_dir() and not _is_link(path)
def safe_target(base: Path, relative: str, *, source=False, case_cache=None):
    parts, base = archive_member(relative).split("/"), Path(base)
    _req(not _is_link(base), "archive target is a link")
    current = base
    for part in parts:
        if (children := case_cache.get(current) if case_cache is not None else None) is None:
            children = {}
            if current.is_dir():
                for child in current.iterdir(): children.setdefault(child.name.casefold(), []).append(child)
            if case_cache is not None: case_cache[current] = children
        _req(len((matches := children.get((key := part.casefold()), ()))) <= 1 and not (matches and matches[0].name != part and not source), "archive path conflicts with existing case")
        current = matches[0] if source and matches else current / part
        if case_cache is not None and not matches: children[key] = [current]
        _req(not _is_link(current), "archive path contains a link")
    _req(current.resolve().is_relative_to(base.resolve()), "archive path escapes its root")
    return current
def runtime_tuple(s: str): return tuple(int(x) for x in re.findall(r"\d+", str(s))[:4])
def version_key(s):  # total order: 2.0 == 2.0.0, 4.1.5 < 4.1.5g, alpha < beta < rc < release
    head, tag, tail = m.groups() if (m := re.match(r"(?i)(.*?\d)[-._+( ]*(alpha|beta|pre|rc)(?![a-z])(.*)", str(s).strip())) else (str(s).strip(), "~", "")
    return (runtime_tuple(head) + (0,) * 4)[:4], (m[1].lower() if (m := re.search(r"\d([a-zA-Z])$", head)) else ""), tag.lower(), runtime_tuple(tail)
_CALENDAR = re.compile(r"\D*(199\d|20\d\d)(?:([-._])|(?=\d{4}(?!\d)))(0?[1-9]|1[0-2])(?(2)\2)(0?[1-9]|[12]\d|3[01])(?!\d)")
def version_newer(candidate, previous):  # a date never compares with a version
    new, old = (f"{m[1]}.{m[3]}.{m[4]}{s[m.end():]}" if (m := _CALENDAR.match(s)) else None for s in (str(candidate), str(previous)))
    return (not new) == (not old) and bool(runtime_tuple(candidate) and runtime_tuple(previous)) and version_key(new or candidate) > version_key(old or previous)
def config_value(key, envname, settings, default=None): return os.environ.get(envname) or settings.get(key) or default
def check_download_cache_paths(ctx):
    if (cache := getattr(ctx, "download_cache", None)) is None: return
    cache_root = cache.resolve()
    for label, writable in ((label, writable) for label, writable in (("downloads_dir", ctx.downloads), ("mo2_root", ctx.mo2), ("backup_dir", ctx.backup), ("tools_dir", ctx.tools), ("game_root", ctx.game), ("ini_dir", ctx.ini)) if writable is not None):
        _req(not (cache_root == (w := writable.resolve()) or cache_root.is_relative_to(w) or w.is_relative_to(cache_root)), "download_cache_dir overlaps writable " + label)
def default_mo2_root(): return ROOT / "MO2"
def read_local_settings():
    if not (path := Path(os.environ.get("MODOPS_LOCAL_SETTINGS", ROOT / "config" / "local-settings.json"))).is_file(): return {}
    try: data = load_json(path)
    except (OSError, ValueError) as exc: raise ModopsError(f"{path}: unreadable local settings JSON ({exc})") from None
    _req(isinstance(data, dict), f"{path}: local settings must be a JSON object")
    return data
def settings_catalog(s):
    if isinstance(s, dict) and isinstance(c := s.get("catalog"), str) and (c := c.strip()): return str(p if (p := Path(c)).is_absolute() else ROOT / p)
    own = Path(str(isinstance(s, dict) and s.get("mo2_root") or "")) / "modops" / "modlist-catalog.json"  # this PC's list: modops_catalog.own_list
    return str(own if own.is_absolute() and own.is_file() else ROOT / "config" / "modlist-catalog.json")
def default_download_cache(mo2):
    if os.name != "nt": return None
    drive, system = Path(os.path.abspath(mo2)).drive, (os.environ.get("SystemDrive") or "C:").rstrip("\\/")
    return None if not drive or drive.startswith("\\\\") or drive.casefold() == system.casefold() or not Path(drive + "\\").is_dir() else Path(drive + "\\") / DOWNLOAD_CACHE_NAME
class Context:
    def __init__(self, args):
        self.local_settings = s = read_local_settings()
        self.browser = config_value("browser", "MODOPS_BROWSER", s)
        self.mo2 = Path(args.mo2 or config_value("mo2_root", "MODOPS_MO2_ROOT", s, str(default_mo2_root())))
        game_data, game_root = config_value("game_data", "MODOPS_GAME_DATA", s), args.game_root or config_value("game_root", "MODOPS_GAME_ROOT", s)
        self.game = Path(game_root) if game_root else (Path(game_data).parent if game_data else None)
        self.ini = Path(args.ini_dir or config_value("ini_dir", "MODOPS_INI_DIR", s, str(Path.home() / "Documents" / "My Games" / "Skyrim Special Edition")))
        self.backup = Path(args.backup_dir or config_value("backup_dir", "MODOPS_BACKUP_DIR", s, str(self.mo2.parent / "ModOps-Backups")))
        self.tools = Path(args.tools_dir or config_value("tools_dir", "MODOPS_TOOLS_DIR", s, str(self.mo2.parent / "ModOps-Tools")))
        self.downloads = Path(args.downloads or config_value("downloads_dir", "MODOPS_DOWNLOADS", s, str(self.mo2 / "downloads")))
        if (cache_dir := getattr(args, "download_cache", None) or config_value("download_cache_dir", "MODOPS_DOWNLOAD_CACHE", s)) and str(cache_dir).strip().casefold() in CACHE_DISABLED: self.download_cache = None
        elif cache_dir: self.download_cache = Path(cache_dir)
        else:
            self.download_cache = default_download_cache(self.mo2)
            try: check_download_cache_paths(self)
            except ModopsError: self.download_cache = None
        check_download_cache_paths(self)
        self.profile = simple_name(getattr(args, "profile", "") or "")
        self.profile_dir = self.mo2 / "profiles" / self.profile
        self.catalogue = Path(getattr(args, "catalog", "") or settings_catalog(s))
        self.rules_file = Path(os.environ.get("MODOPS_RULES", ROOT / "config" / "modops-rules.json"))
        self.rules = load_json(self.rules_file) if self.rules_file.is_file() else {}
        self.dry = bool(getattr(args, "dry_run", False))
        toolpins.apply(self.tools)
        if not self.dry: self.catalogue = __import__("modops_catalog").own_list(self.catalogue, self.mo2, s)
        self.acquire_only = bool(getattr(args, "acquire_only", False))
        self.size = getattr(args, "size", None)
        self.command = getattr(args, "command", None)
        self.compact, self.allow_save_loss = bool(getattr(args, "compact", False)), bool(getattr(args, "allow_save_loss", False))
        self.lang = getattr(args, "game_lang", None) or ("en" if str(config_value("language", "MODOPS_LANG", s, "zh")).strip().casefold() == "en" else "zh")  # en: native English, no CHT
        self.compact_plugins, self.seven_zip, self.pandora = tuple(getattr(args, "compact_plugin", ()) or ()), None, None
    def validate_live(self):
        _req((self.mo2 / "ModOrganizer.exe").is_file(), f"MO2 not found: {self.mo2 / 'ModOrganizer.exe'}")
        _req(self.game and (self.game / "SkyrimSE.exe").is_file(), "SkyrimSE.exe missing: configure MODOPS_GAME_ROOT or game_root")
def file_version(exe: Path):
    if os.name == "nt":
        with contextlib.suppress(OSError, AttributeError, ValueError):
            ver = ctypes.windll.version
            if size := ver.GetFileVersionInfoSizeW(str(exe), None):
                buf, val, length = ctypes.create_string_buffer(size), ctypes.c_void_p(), ctypes.wintypes.UINT()
                if ver.GetFileVersionInfoW(str(exe), 0, size, buf) and ver.VerQueryValueW(buf, "\\", ctypes.byref(val), ctypes.byref(length)):
                    hi, lo = struct.unpack_from("<II", ctypes.string_at(val, length.value), 8)
                    return f"{hi >> 16}.{hi & 65535}.{lo >> 16}.{lo & 65535}"
    return marker.read_text(encoding="utf-8").strip() if (marker := exe.parent / "runtime.version").is_file() else "unknown"
def read_catalogue(ctx: Context):
    value = json.loads((raw_catalogue := ctx.catalogue.read_bytes()).decode("utf-8-sig"))
    ctx._selected_catalogue_hash = sha256_bytes(raw_catalogue)
    _req(isinstance(value, dict) and isinstance(value.get("entries"), list), f"invalid catalogue {ctx.catalogue}")
    policy, chosen, en_drop = modops_size.size_policy(value), modops_size.selected_size(ctx, value), {e.get("name", "").casefold() for e in value["entries"] if _en(ctx) and isinstance(e, dict) and entry_category(e) == "Translation"}
    smoke, ctx._size_selected = smoke_names(value) - en_drop if chosen == modops_size.SMOKE else None, chosen
    ctx._size_higher_count = sum(isinstance(e, dict) and e.get("enabled", True) and (e.get("name", "").casefold() not in smoke if smoke is not None else modops_size.tier_of(e, policy) > chosen) for e in value["entries"])
    rows, seen, incompatible = [], set(), ctx.rules.get("keep_disabled", [])
    data = {n.casefold() for n in implicit_game_plugins(ctx)} if getattr(ctx, "game", None) and (ctx.game / "Skyrim.ccc").is_file() else None  # None: not a real game folder
    for original in value["entries"]:
        if (original.get("name", "").casefold() not in smoke if smoke is not None else modops_size.tier_of(original, policy) > chosen) or not original.get("enabled", True) or original.get("name", "").casefold() in en_drop: continue
        _req((name := simple_name(original.get("name"))).casefold() not in seen, "duplicate mod: " + name)
        seen.add(name.casefold())
        rt = original.get("supported_runtimes")
        if ((rt is not None and RUNTIME not in rt)
                or (original.get("min_runtime") and runtime_tuple(RUNTIME) < runtime_tuple(original["min_runtime"]))
                or (original.get("max_runtime") and runtime_tuple(RUNTIME) > runtime_tuple(original["max_runtime"]))
                or any("mod_glob" in x and fnmatch.fnmatch(name.casefold(), x["mod_glob"].casefold()) for x in incompatible)):
            continue
        if data is not None and (lack := [f for f in original.get("game_files") or () if f not in data]):
            print(f"[plan] {name}: this game has no {', '.join(lack)}; not part of the list")
            continue
        if (e := dict(original)).get("archive") and e.get("kind") in ("github", "https", "direct"): archive_name(e["archive"])
        rows.append(e)
    if smoke is not None: _req(not (missing := smoke - {e["name"].casefold() for e in rows}), "smoke tier contains incompatible or disabled entries: " + ", ".join(sorted(missing)))
    import modops_saves
    if smoke is None: rows = modops_saves.hold(ctx, rows, value["entries"])
    def _prune_deps(cur):
        while True:
            enabled = {e["name"].casefold() for e in cur}
            if not (skipped := [e for e in cur if any(n.casefold() not in enabled for k in ("requires", "patch_for") for n in e.get(k, []))]): return cur
            _req(smoke is None, "smoke tier has missing dependencies: " + ", ".join(e["name"] for e in skipped))
            for entry in skipped: print(f"[plan] skipping {'patch' if (is_patch := any(n.casefold() not in enabled for n in entry.get('patch_for', []))) else 'mod'} {entry['name']}: {'target' if is_patch else 'requirement'} not enabled")
            skipped_names = {e["name"].casefold() for e in skipped}
            cur = [e for e in cur if e["name"].casefold() not in skipped_names]
    rows = _prune_deps(rows)
    import modops_add as _add
    if conflicts := _add.exclusive_conflicts(ctx.rules, rows):
        chains = (read_json_or(ROOT / "config" / "renewal-slots.json", {}) or {}).get("upgrade_chains") or ()
        drop_leg = set()
        for _g, _w, names in conflicts:
            c_rows = [e for e in rows if e["name"] in names]
            for ch in chains:
                lp, sp = ch.get("legacy") or "", ch.get("successor") or ""
                if lp and sp and any(re.search(sp, e["name"], re.I) for e in c_rows):
                    for e in c_rows:
                        if not e.get("save_held") and re.search(lp, e["name"], re.I) and not re.search(sp, e["name"], re.I):
                            drop_leg.add(e["name"].casefold())
        if drop_leg:
            for e in rows:
                if e["name"].casefold() in drop_leg: print(f"[plan] skipping superseded mod {e['name']}: superseded by upgrade_chains")
            rows = _prune_deps([e for e in rows if e["name"].casefold() not in drop_leg])
            conflicts = _add.exclusive_conflicts(ctx.rules, rows)
        for group, why, names in conflicts: raise ModopsError(f"exclusive group {group}: {', '.join(names)} are enabled together; {why}")
    rows.sort(key=lambda e: (int(e.get("priority", 0)), e["name"].casefold()))
    if getattr(ctx, "_texture_tier", None): apply_texture_variants(ctx, rows)
    for e in rows: e.update({"plugins": _installed_plugins(_mod(ctx, e["name"]), e)} if e.get("plugins") else {})
    ctx._selected_rows, ctx._fomod_tops, ctx._fomod_all = rows, None, None
    return rows
def request_json(url, *, payload=None, headers=None, hosts=("api.github.com",)):
    _req(url.startswith("https://"), "only HTTPS metadata requests allowed")
    h = {"User-Agent": "dragon-break-workshop/1", "Accept": "application/vnd.github+json", **({"Content-Type": "application/json"} if (raw := json.dumps(payload).encode() if payload is not None else None) is not None else {}), **(headers or {})}
    import modops_net, modops_nexus_api  # S-1: exact host, no proxy, redirects refused
    try: return modops_nexus_api.github_fetch(url, h, lambda hdrs, **kw: modops_net.fetch_json(url, hosts=hosts, headers=hdrs, data=raw, timeout=30, max_bytes=MAX_JSON, **kw))
    except (OSError, ValueError, modops_net.NetRefused) as exc: raise ModopsError(f"metadata unavailable for {urllib.parse.urlsplit(url).hostname}: {type(exc).__name__}") from exc
def github_asset(repo, tag, asset_name=None, previous=None):
    _req(re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", str(repo)), "invalid GitHub repository")
    _req(re.fullmatch(r"[A-Za-z0-9._+-]+", str(tag)), "invalid pinned release tag")
    assets = (data := request_json(f"{GITHUB_API}/repos/{repo}/releases/tags/{urllib.parse.quote(tag, safe='')}")).get("assets") or []
    if asset_name: matched = [a for a in assets if a.get("name") == asset_name]
    else:
        matched = [a for a in assets if Path(a.get("name", "")).suffix.lower() in DOWNLOAD_SUFFIXES]
        if previous:
            vless = lambda s: re.sub(r"(?i)v?\d+(?:[._-]\d+){1,5}(?:[-_](?:alpha|beta|rc)\d*)?", "", s).lower().replace("-", "").replace("_", "")
            matched = [a for a in matched if vless(a.get("name", "")) == vless(previous)]
    _req(len(matched) == 1, f"{repo}@{tag}: expected one release asset; got {len(matched)}")
    url, digest = (asset := matched[0]).get("browser_download_url", ""), asset.get("digest", "")
    _req(url.startswith(f"https://github.com/{repo}/releases/download/{tag}/") and re.fullmatch(r"sha256:[0-9a-fA-F]{64}", digest), f"{repo}@{tag}: missing publisher SHA256; cannot download")
    return {"url": url, "sha256": digest.split(":", 1)[1].lower(), "name": asset["name"], "version": data.get("tag_name", tag)}
def download_verified(url: str, path: Path, expected: str):
    _req(url.startswith("https://"), "downloads must be HTTPS")
    if path.is_file():
        check_hash(path, expected)
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    import modops_net  # S-1: streamed to a .part file, pinned, redirect hops revalidated against DOWNLOAD_HOSTS
    try: modops_net.fetch_to_file(url, str(path), sha256=expected.lower(), hosts=DOWNLOAD_HOSTS, headers={"User-Agent": "dragon-break-workshop/1"}, timeout=90)
    except modops_net.NetRefused as exc: raise ModopsError(f"downloaded {path.name}: {'SHA256 mismatch' if exc.code == 'HASH_MISMATCH' else exc}") from None
    return path
_nexus_next_call = 0.0
def nexus_query(query, variables):
    global _nexus_next_call
    req = urllib.request.Request(NEXUS_API, data=json.dumps({"query": query, "variables": variables}).encode("utf-8"), headers={"User-Agent": "dragon-break-workshop/1", "Content-Type": "application/json", "Accept": "application/json"})
    for attempt in range(5):
        if (wait := max(0.0, _nexus_next_call - time.monotonic())): time.sleep(min(wait, 120))
        try:
            with urllib.request.urlopen(req, timeout=40) as response:
                raw, hdrs = response.read(MAX_JSON + 1), response.headers
                _req(len(raw) <= MAX_JSON, "Nexus metadata response exceeds size limit")
                _req((rem := lambda *ns: next((int(hdrs[n].strip()) for n in ns if hdrs.get(n, "").strip().isdigit()), None))("X-RL-Daily-Remaining", "X-RateLimit-Daily-Remaining") != 0, "Nexus daily API quota exhausted; retry after quota reset")
                if (hourly := rem("X-RL-Hourly-Remaining", "X-RateLimit-Remaining")) is not None and hourly <= 1:
                    reset = hdrs.get("Retry-After") or hdrs.get("X-RateLimit-Reset") or "60"
                    try: delay = float(reset)
                    except (ValueError, TypeError): delay = 60.0
                    _nexus_next_call = time.monotonic() + min(120, max(5, delay))
                else: _nexus_next_call = time.monotonic() + 0.3
                _req(not (obj := json.loads(raw)).get("errors") and isinstance(obj.get("data"), dict), "Nexus GraphQL metadata error; never downloading from website")
                return obj["data"]
        except urllib.error.HTTPError as exc:
            if exc.code != 429: raise ModopsError(f"Nexus metadata HTTP {exc.code}") from None
            if attempt == 4: raise ModopsError("Nexus metadata API rate limited after bounded retries") from None
            retry = exc.headers.get("Retry-After", "") if exc.headers else ""
            try: delay = float(retry)
            except (TypeError, ValueError): delay = 2**attempt
            if not (delay == delay and 0 < delay < 1e9): delay = 2**attempt
            if delay > 120: raise ModopsError(f"Nexus metadata API rate limited (Retry-After {int(delay)}s); resume later with --cache") from None
            _nexus_next_call = time.monotonic() + min(120, max(2, delay))
        except (urllib.error.URLError, OSError, ValueError) as exc:
            if attempt == 4: raise ModopsError("Nexus metadata unavailable: " + type(exc).__name__) from None
            _nexus_next_call = time.monotonic() + min(16, 2**attempt)
    raise ModopsError("Nexus metadata retries exhausted")
def nexus_hash_batch(digests):
    if not digests: return {}
    _req(len(digests) <= 12 and all(re.fullmatch(r"[0-9a-f]{32}", d) for d in digests), "invalid Nexus metadata batch")
    data = nexus_query("query { " + " ".join([f'h{i}:fileHash(md5:"{d}"){{gameId modFile{{modId fileId name version}}}}' for i, d in enumerate(digests)]) + " }", {})
    return {d: [x["modFile"] for x in data.get(f"h{i}") or [] if str(x.get("gameId")) == str(NEXUS_GAME) and isinstance(x.get("modFile"), dict)] for i, d in enumerate(digests)}
def nexus_files(modid): return [__import__("modops_sources")._sized(f) for f in nexus_query("query($id:ID!){modFiles(modId:$id,gameId:1704){fileId name version category date sizeInBytes}}", {"id": str(modid)}).get("modFiles") or []]
def github_latest(repo):
    _req(re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo), "invalid GitHub repository")
    return request_json(f"{GITHUB_API}/repos/{repo}/releases/latest").get("tag_name", "")
def _toolpin_call(fn, *args, **kwargs):
    try: return fn(*args, **kwargs)
    except toolpins.ToolPinError as exc: raise ModopsError(str(exc)) from None
def pinned_tool(name, path, origin=None): return _toolpin_call(toolpins.require, name, path, origin=origin)
def pinned_override(name): return _toolpin_call(toolpins.env_override, name)
def require_tool_dotnet(name, exe): return _toolpin_call(toolpins.check_dotnet, name, exe)
def with_dotnet(ctx, fn, *args):  # .NET missing: add the pinned portable runtime; MO2 children inherit DOTNET_ROOT
    try: return fn(*args)
    except ModopsError as exc: _req("which is not installed" in str(exc), str(exc))
    with contextlib.suppress(RuntimeError, OSError): __import__("modops_bootstrap").ensure_dotnet(ctx)
    return fn(*args)
def require_pinned_rules(ctx: Context):
    pinned = ROOT / "config" / "modops-rules.json"
    if ctx.rules_file.resolve() == pinned.resolve(): return
    expected, actual = sha256(pinned) if pinned.is_file() else None, sha256(ctx.rules_file) if ctx.rules_file.is_file() else None
    _req(actual is not None and actual == expected, f"MODOPS_RULES override {ctx.rules_file} {'has SHA-256 ' + actual if actual else 'does not exist'}, " f"not the pinned config/modops-rules.json ({expected}); unset MODOPS_RULES or commit the rules change to config/modops-rules.json")
def ensure_7zip(ctx: Context):
    found = [*(ctx.tools / "7zip").rglob("7z.exe"), Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "7-Zip" / "7z.exe", *map(Path, filter(None, [shutil.which("7z")]))]
    ctx.seven_zip = pinned_override("7zip") or next((p for p in found if toolpins.matches("7zip", p)), None) or ensure_registry_tool(ctx, "sevenzip")
    return ctx.seven_zip
def ensure_pandora(ctx: Context): return ensure_registry_tool(ctx, "pandora")
def _preflight_paths(base, entries, *, overwrite=False):
    seen, explicit, case_cache = {}, set(), {}
    for name, directory in entries:
        for index in range(len((parts := archive_member(name).split("/")))):
            key, is_dir = (path := "/".join(parts[:index + 1])).casefold(), index < len(parts) - 1 or directory
            _req(not (previous := seen.get(key)) or previous == (path, is_dir), "archive path case alias or file/directory collision")
            if index == len(parts) - 1:
                _req(key not in explicit or (overwrite and not (is_dir is False and previous[1])), "duplicate archive path")
                explicit.add(key)
            seen[key], target = (path, is_dir), safe_target(base, path, case_cache=case_cache)
            _req(not target.exists() or target.is_dir() == is_dir, "archive path conflicts with existing file or directory")
def _canonical_entries(entries):
    spelling, aligned, unique, dirs = {}, [], [], set()
    for name, directory in entries:
        parts, out = archive_member(name).split("/"), []
        for index, part in enumerate(parts): out.append(spelling.setdefault("/".join(out + [part]).casefold(), part) if index < len(parts) - 1 or directory else part)
        aligned.append(((name := "/".join(out)), directory))
        if directory:
            if name.casefold() in dirs: continue
            dirs.add(name.casefold())
        unique.append((name, directory))
    return aligned, unique
def _seven_zip_members(listing):
    preamble, marker, members = listing.replace("\r\n", "\n").partition("\n----------\n")
    _, sep, properties = preamble.partition("\n--\n")
    _req(marker and "\n----------\n" not in members and sep, "invalid 7-Zip technical listing")
    props = {}
    for line in properties.splitlines():
        if not line or re.fullmatch(r"Open WARNING: Cannot open the file as \[[A-Za-z0-9]+\] archive", line): continue
        key, sep, value = line.partition(" = ")
        _req(sep and key, "invalid 7-Zip archive properties")
        if key in ("Type", "Multivolume", "Volumes", "Encrypted", "Tail Size"):
            _req(key not in props, "ambiguous archive properties")
            props[key] = value
    _req(not (((rar := props.get("Type") in ("Rar", "Rar5")) and props.get("Multivolume") != "-") or props.get("Multivolume") == "+" or props.get("Volumes", "1") != "1" or props.get("Encrypted") == "+" or props.get("Tail Size", "0") != "0"), "unsupported archive")
    result, fields, trailer = [], {}, False
    for line in members.splitlines() + [""]:
        if re.fullmatch(r"Warnings: [0-9]+", line):
            _req(not trailer, "ambiguous 7-Zip warning trailer")
            trailer, line = True, ""
        elif line and trailer: raise ModopsError("data after 7-Zip warning trailer")
        if line:
            key, sep, value = line.partition(" = ")
            _req(sep and key and key not in fields and (fields or key == "Path"), "invalid 7-Zip member listing")
            fields[key] = value
            continue
        if not fields: continue
        unix = tokens[-1] if (tokens := fields.get("Attributes", "").split()) and re.fullmatch(r"[-dlbcps][-rwxsStT]{9}", tokens[-1]) else None
        directory = "D" in (tokens[0] if tokens and tokens[0] != unix and not tokens[0].startswith("0x") else "") or (unix or "")[:1] == "d"
        if (folder := fields.get("Folder")) in ("+", "-"):
            _req(not tokens or (folder == "+") == directory, "ambiguous 7-Zip directory flag")
            directory = folder == "+"
        name = fields.get("Path")
        if directory and isinstance(name, str) and name.endswith(("/", "\\")): name = name[:-1]
        if (name := _strip_dot(name)) is None:
            fields = {}
            continue
        name = archive_member(name)
        _req(not (any(fields.get(k) == "+" for k in ("Encrypted", "Split Before", "Split After", "Alternate Stream"))
                  or (rar and fields.get("Volume Index", "") != "")
                  or any(fields.get(k, "") for k in ("Symbolic Link", "Hard Link", "Copy Link"))
                  or fields.get("Attributes", "").split(" ")[-1][:1].lower() == "l"), "unsupported archive member")
        result.append((name, directory))
        fields = {}
    return result
def _run_7z(seven_zip, args, archive_label, op_label):
    _req((proc := subprocess.run([str(seven_zip), *args], capture_output=True, encoding="utf-8", errors="strict", timeout=600, creationflags=NO_WINDOW)).stdout is not None and proc.stderr is not None, f"7-Zip {op_label} output is not valid UTF-8")
    _req(not proc.returncode, f"{'7-Zip listing failed' if op_label == 'listing' else '7-Zip failed'} for {archive_label}: {proc.stderr[-400:]}")
    return proc.stdout
def extract(archive: Path, out: Path, seven_zip=None):
    import modops_selfupdate
    _extract(archive, out, seven_zip)
    if hit := modops_selfupdate.defender_hit(out, archive.name): raise ModopsError(hit)
def _extract(archive: Path, out: Path, seven_zip=None):
    if archive.suffix.lower() == ".zip":
        with zipfile.ZipFile(archive) as z:
            supported = True
            for info in (info for info in z.infolist() if not info.is_dir()):
                try: z.open(info).close()
                except NotImplementedError:
                    supported = False
                    break
            if supported:
                entries, infos = [], []
                for info in z.infolist():
                    original, directory = info.orig_filename, info.orig_filename.endswith(("/", "\\"))
                    _req(((info.external_attr >> 16) & 0o170000) in (0, 0o100000, 0o040000), "archive link or special file not supported")
                    if (name := _strip_dot(original[:-1] if directory else original)) is None:
                        _req(directory, "unsafe archive entry: '.'")
                        continue
                    entries.append((archive_member(name), directory))
                    infos.append(info)
                aligned, unique = _canonical_entries(entries)
                _preflight_paths(out, unique)
                out.mkdir(parents=True, exist_ok=True)
                case_cache = {}
                for info, (name, directory) in zip(infos, aligned):
                    p = safe_target(out, name, case_cache=case_cache)
                    if directory: p.mkdir(parents=True, exist_ok=True)
                    else:
                        p.parent.mkdir(parents=True, exist_ok=True)
                        with z.open(info) as src, p.open("wb") as dst: shutil.copyfileobj(src, dst)
                return
    _req(seven_zip and Path(seven_zip).is_file(), "7-Zip is required to extract 7z/rar archives and zips with unsupported compression")
    _preflight_paths(out, (entries := _canonical_entries(_seven_zip_members(_run_7z(seven_zip, ["l", "-slt", "-sccUTF-8", "--", str(archive)], archive.name, "listing")))[1]))
    stage_parent = out.parent if out.parent.is_dir() else None
    with tempfile.TemporaryDirectory(prefix=".modops-archive-", dir=stage_parent) as temp:
        _run_7z(seven_zip, ["x", "-y", "-sccUTF-8", f"-o{(stage := Path(temp))}", "--", str(archive)], archive.name, "extraction")
        actual = []
        for p in stage.rglob("*"):
            _req(not _is_link(p) and p.resolve().is_relative_to(stage.resolve()), "archive extracted outside its staging directory")
            actual.append((p.relative_to(stage).as_posix(), p.is_dir()))
        _preflight_paths(stage, (actual := _canonical_entries(actual)[1]))
        _req({n.casefold() for n, d in actual if not d} == {n.casefold() for n, d in entries if not d}, "7-Zip output does not match its listing")
        _copy_payloads([(p, out / p.name) for p in stage.iterdir()], out)
def _copy_payloads(mappings, base):
    entries, files, spelling = [], [], {}
    for src, dst in mappings:
        _req(not _is_link(src) and src.exists(), f"FOMOD references missing or linked payload {src.name}")
        _req(dst.is_relative_to(base), "FOMOD destination escapes its root")
        src_root = src.resolve() if src.is_dir() else src.parent.resolve()
        for item in [src] + (list(src.rglob("*")) if src.is_dir() else []):
            _req(not _is_link(item) and item.resolve().is_relative_to(src_root), "FOMOD payload contains a link")
            if (destination := dst / item.relative_to(src) if item != src else dst) == base:
                _req(item.is_dir(), "FOMOD file destination is a directory")
                continue
            parts = []
            for part in destination.relative_to(base).parts: parts.append(spelling.setdefault("/".join(parts + [part]).casefold(), part))
            entries.append(((name := "/".join(parts)), item.is_dir()))
            files.append((item, name, item.is_dir()))
    _preflight_paths(base, entries, overwrite=True)
    case_cache = {}
    for item, name, directory in files:
        dest = safe_target(base, name, case_cache=case_cache)
        if directory: dest.mkdir(parents=True, exist_ok=True)
        else:
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(item, dest)
def normalize_root(extracted: Path):
    cur = extracted
    for _ in range(3):
        if len((top := list(cur.iterdir()))) == 1 and top[0].is_dir() and (name := top[0].name.lower()) not in DATA_FOLDERS and (name not in ("actors", "character") or any(p.name.lower() in DATA_FOLDERS for p in top[0].iterdir())): cur = top[0]
        else: break
    return cur
def _fomod_path(value): return "/".join(p for p in (part if part == ".." else part.rstrip(" .") for part in (value or "").replace("\\", "/").split("/")) if p)
def _source_mappings(element, root, target):
    mappings = []
    for node in list(element):
        if (kind := node.tag.lower()) not in ("folder", "file"): continue
        raw_dest = node.get("destination", raw := node.get("source", ""))  # no destination: MO2 keeps the source path
        source, destination = _fomod_path(raw), _fomod_path(raw_dest)
        if not source and not (kind == "folder" and raw.strip()): continue
        src = safe_target(root, source, source=True) if source else root
        if kind == "file" and not src.is_dir() and (not destination or raw_dest.rstrip().endswith(("/", "\\"))): destination = f"{destination}/{src.name}" if destination else src.name
        mappings.append((src, safe_target(target, destination) if destination else target))
    return mappings
def install_sources(element, root, target): _copy_payloads(_source_mappings(element, root, target), target)
def _fomod_deps(node, flags, active_file, installed_file=None):
    installed_file = installed_file or active_file
    if node is None: return True
    results = []
    for child in node:
        if (tag := child.tag) == "flagDependency": results.append(flags.get(child.get("flag", ""), "") == (child.get("value") or ""))
        elif tag == "fileDependency":
            rel, state = child.get("file", ""), child.get("state", "Active")
            results.append(bool(active_file(rel)) if state == "Active" else bool(installed_file(rel)) and not active_file(rel) if state == "Inactive" else not installed_file(rel) if state == "Missing" else False)
        elif tag == "gameDependency": results.append(GAME_VERSION >= runtime_tuple(child.get("version") or ""))
        elif tag in ("foseDependency", "skseDependency", "scriptExtenderDependency"): results.append(SKSE_VERSION >= runtime_tuple(child.get("version") or ""))
        elif tag == "fommDependency": results.append(True)
        elif tag in ("dependencies", "compositeDependency"): results.append(_fomod_deps(child, flags, active_file, installed_file))
    return True if not results else (any(results) if node.get("operator", "And") == "Or" else all(results))
def _top_names(mods, names, tops):  # {top-level name: the mods that hold it}: a question about one file then asks only those
    for mod in names:
        with contextlib.suppress(OSError): [tops.setdefault(n.casefold(), []).append(mod) for n in os.listdir(mods / mod)]
    return tops
def fomod_file_active(ctx: Context, rel: str):  # as after this run: write_profile enables the selected mods last
    if not (rel := _fomod_path(rel)): return False
    if ctx.game and (ctx.game / "Data" / archive_member(rel)).exists(): return True
    mods = _mod(ctx)
    if (tops := getattr(ctx, "_fomod_tops", None)) is None:  # top-level name -> active mods; None: a listed plugin not on disk yet
        rows = [e for e in getattr(ctx, "_selected_rows", ()) if e.get("profile_disabled") is not True]
        tops = ctx._fomod_tops = {p.casefold(): [None] for e in rows for p in e.get("plugins", ())}
        _top_names(mods, {*enabled_mods(ctx.profile_dir), *(e["name"] for e in rows)} - {e["name"] for e in (_kept_disabled_entries(ctx) if rows else ())}, tops)
    return any(mod is None or (mods / mod / rel).exists() for mod in tops.get(rel.split("/")[0].casefold(), ()))
def fomod_file_installed(ctx: Context, rel: str):
    if fomod_file_active(ctx, rel) or not (rel := _fomod_path(rel)): return bool(rel)
    if (tops := getattr(ctx, "_fomod_all", None)) is None: tops = ctx._fomod_all = _top_names(mods := _mod(ctx), os.listdir(mods), {})
    return any((_mod(ctx, mod, rel)).exists() for mod in tops.get(rel.split("/")[0].casefold(), ()))
def install_rule_inputs(rules: dict, entry: dict):
    key, pins = f"{entry.get('modid')}:{entry.get('fileid')}", rules.get("fomod_choices", {})
    if (selected := pins.get(key)) is None and type(fb := entry.get("fomod_choice_fileid")) is int: selected = pins.get(f"{entry.get('modid')}:{fb}")
    if selected is not None and (not isinstance(selected, list) or not all(isinstance(x, str) for x in selected)):
        raise ModopsError("FOMOD_PIN_INVALID", f"{entry.get('name', key)}: fomod_choices must be list[str]")
    result = {"fomod_choices": list(selected)} if selected is not None else {}
    if (prefs := [{"group": p.get("group"), "option_substring": p["option_substring"]} for p in rules.get("fomod_preferences", []) if fnmatch.fnmatch(entry["name"].lower(), p.get("mod_glob", "").lower()) and p.get("option_substring")]): result["fomod_preferences"] = prefs
    for rule in (rule for rule in ("variant_subdir", "clear_esl_flags") if key in rules.get(rule, {})): result[rule] = rules[rule][key]
    if wanted_plugins := rules.get("fomod_plugins", {}).get(entry["name"]): result["fomod_plugins"] = list(wanted_plugins)
    locks_map = rules.get("fomod_locks", {})
    if (locks := locks_map.get(key)) is None and type(fb := entry.get("fomod_choice_fileid")) is int: locks = locks_map.get(f"{entry.get('modid')}:{fb}")
    if locks is None: locks = locks_map.get(entry["name"])
    if isinstance(locks, dict): result["fomod_locks"] = locks  # Phase R decision locks
    return result
def install_rule_inputs_current(meta: dict, expected: dict) -> bool:
    if (actual := meta.get("install_rule_inputs", {})) == expected: return True
    if "install_rule_inputs" not in meta and set(expected) == {"fomod_choices"} and meta.get("fomod") == expected["fomod_choices"]: return True  # receipt older than the key, same FOMOD answers
    if not isinstance(actual, dict) or "fomod_locks" in actual or "fomod_locks" not in expected: return False
    if {k: v for k, v in expected.items() if k != "fomod_locks"} != actual: return False
    if not isinstance(locks := expected["fomod_locks"], dict) or not isinstance(answers := meta.get("fomod"), list): return False
    if not all(isinstance(a, str) for a in answers): return False
    groups = {}
    for lk, lock in locks.items():
        if not isinstance(lk, str) or not isinstance(lock, dict): return False
        if not isinstance(sha := lock.get("candidates_sha256"), str) or not re.fullmatch(r"[0-9a-f]{64}", sha): return False
        if not isinstance(raw := lock.get("choice"), list) or not all(isinstance(c, str) for c in raw) or len(set(raw)) != len(raw): return False
        step_pfx, bare = (int(m.group(1)), lk[m.end():]) if (m := re.match(r"^(\d+):(?=.*/)", lk)) else (None, lk)
        cands = list(dict.fromkeys([bare, *(bare[i + 1:] for i, ch in enumerate(bare) if ch == "/")]))  # step_name may itself hold "/"
        hits = [g for g in cands if all(f"{g} / {c}" in answers for c in raw)] if raw else ([cands[-1]] if bare.count("/") <= 1 else [])
        if len(hits) != 1: return False  # empty choice with a slash in step_name, or ambiguous group, cannot prove the group name
        grp = hits[0]
        groups.setdefault(grp, []).append((step_pfx, tuple(sorted(raw)), Counter(f"{grp} / {c}" for c in raw), len(raw)))
    for grp, steps in groups.items():
        actual_a, idxs = [a for a in answers if a.startswith(grp + " / ")], [i for i, *_ in steps if i is not None]
        if len(set(idxs)) != len(idxs): return False
        if len({sig for _, sig, *_ in steps}) == 1:
            if sum((w for _, _, w, _ in steps), Counter()) != Counter(actual_a): return False
        else:  # distinct choices across steps sharing a group name: each step's slice must match in step order
            if any(i is None or n == 0 for i, _, _, n in steps) or sum(n for _, _, _, n in steps) != len(actual_a): return False
            pos = 0
            for _, _, want, n in sorted(steps, key=lambda r: r[0]):
                if Counter(actual_a[pos:pos + n]) != want: return False
                pos += n
    return True
def fomod_candidates_sha256(names): return hashlib.sha256("\n".join(sorted(names)).encode("utf-8")).hexdigest()
class FomodEscalation(ModopsError):
    def __init__(self, payload):
        super().__init__(f"FOMOD_CHOICE_ESCALATE {payload['step']}/{payload['group_name']}: {[c['name'] for c in payload['candidates']]}")
        self.payload = payload
def plugin_gate(ctx, **kw): return __import__("modops_plugincheck").gate(ctx, **kw)  # late-bound for patching
def _assemble_decided(unpacked, staged, rules, entry, decide=None, absent=(), **kw):  # what no rule answers is decided, via transient locks
    def matters(rel):  # would this missing file, once active, install something else? A question nobody answered does not count
        on = lambda fn: lambda r: _fomod_path(r).casefold() == _fomod_path(rel).casefold() or fn(r)
        with contextlib.suppress(ModopsError): return assemble_fomod(unpacked, staged, rules, entry, dry=True, **{**kw, "active_file": on(kw["active_file"]), "installed_file": on(kw["installed_file"])}) != plan
        return False
    for attempt in range(41):
        try:
            choices = assemble_fomod(unpacked, staged, rules, entry, **kw)
            if missing := set(absent):
                plan = assemble_fomod(unpacked, staged, rules, entry, dry=True, **kw)
                absent.intersection_update([rel for rel in missing if matters(rel)])
            return choices
        except FomodEscalation as exc:
            p, names = exc.payload, {c["name"] for c in exc.payload["candidates"]}
            if attempt == 40: raise
            try: picked = decide(entry, p) if decide else None
            except Exception: picked = None
            if not (isinstance(picked, list) and picked and len(set(picked)) == len(picked) and (len(picked) == 1 or p.get("group_type") not in ("SelectExactlyOne", "SelectAtMostOne")) and all(isinstance(x, str) and x in names for x in picked)): raise
            locks = {**install_rule_inputs(rules, entry).get("fomod_locks", {}), f"{p['step_idx']}:{p['step']}/{p['group_name']}": {"candidates_sha256": p["candidates_sha256"], "choice": picked}}
            rules = {**rules, "fomod_locks": {**rules.get("fomod_locks", {}), f"{entry.get('modid')}:{entry.get('fileid')}": locks}}
            shutil.rmtree(staged)
            staged.mkdir()
def read_fomod_xml(path: Path):
    _req(len(raw := Path(path).read_bytes()) <= 4 << 20, f"{Path(path).name}: FOMOD XML_TOO_LARGE")
    if raw.startswith(b"\xef\xbb\xbf"): text = raw[3:].decode("utf-8", "replace")
    elif raw.startswith((b"\xff\xfe", b"\xfe\xff")): text = raw.decode("utf-16", "replace")
    elif b"\x00" in raw[:256]: text = raw.decode("utf-16-le" if raw[1:2] == b"\x00" else "utf-16-be", "replace")
    else:
        try: text = raw.decode("utf-8")
        except UnicodeDecodeError:
            head = _XML_DECL.match(raw[:512].decode("ascii", "ignore"))
            decl = _XML_DECL_ENC.search(head.group(0)) if head else None
            enc = (decl.group(1) or decl.group(2)) if decl else ""
            try: text = raw.decode(enc or "cp1252")
            except (LookupError, UnicodeDecodeError): text = raw.decode("cp1252", "replace")
    text = text.lstrip("\ufeff")
    _req(not any(t in text.upper() for t in ("<!DOCTYPE", "<!ENTITY", "<!ELEMENT", "<!ATTLIST")), f"{Path(path).name}: FOMOD DTD_FORBIDDEN")
    if head := _XML_DECL.match(text): text = _XML_DECL_ENC.sub("", head.group(0)) + text[head.end():]
    try: return ET.fromstring(text)
    except ET.ParseError as exc: raise ModopsError(f"{Path(path).name}: invalid FOMOD XML: {exc}") from exc
def assemble_fomod(extracted: Path, target: Path, rules: dict, entry: dict, active_file=None, installed_file=None, archive_sha256=None, dry=False):
    root = normalize_root(extracted)
    configs, mappings, inputs = [p for p in root.rglob("ModuleConfig.xml") if p.parent.name.lower() == "fomod"], [], install_rule_inputs(rules, entry)
    variant, plugin_wanted = inputs.get("variant_subdir"), {str(n).casefold() for n in inputs.get("fomod_plugins", [])}
    skip_plugin = lambda s: plugin_wanted and s.is_file() and s.suffix.casefold() in _PLUGIN_EXTS and s.name.casefold() not in plugin_wanted
    _req(variant is None or not configs, f"{entry['name']}: variant_subdir is only for non-FOMOD archives")
    if not configs:
        data = next((p for p in root.iterdir() if p.is_dir() and p.name.lower() == "data"), root)
        if variant is not None:
            _req(isinstance(variant, str) and variant.strip() and not any(s in variant for s in ("/", "\\")) and variant not in (".", ".."), f"{entry['name']}: invalid variant_subdir rule")
            wanted = unicodedata.normalize("NFC", variant).casefold()
            _req(len((matches := [p for p in root.iterdir() if p.is_dir() and unicodedata.normalize("NFC", p.name).casefold() == wanted])) == 1, f"{entry['name']}: variant_subdir {variant!r} must match exactly one archive root folder (found {len(matches)})")
            data = matches[0]
        mappings.extend((s, target / (LONE_FOLDERS.get(s.name.lower(), s.name) if s.is_dir() else s.name)) for s in data.iterdir() if s.name.lower() != "fomod" and not skip_plugin(s))
        if data != root:
            wanted = {n.casefold() for n in entry.get("plugins", [])} - {s.name.casefold() for s, _ in mappings if s.is_file()}
            mappings.extend((s, target / s.name) for s in root.iterdir() if s.is_file() and s.name.casefold() in wanted)
        return [] if dry else _copy_payloads(mappings, target) or []
    _req(len(configs) == 1, "multiple FOMOD manifests; cannot choose automatically")
    doc, root = read_fomod_xml(configs[0]), configs[0].parent.parent
    prefs, flags, answers, active_file = [(None, p) for p in inputs.get("fomod_choices", []) if p] + [(p.get("group"), p["option_substring"]) for p in inputs.get("fomod_preferences", [])], {}, [], active_file or (lambda _rel: False)
    installed_file = installed_file or active_file
    _req(_fomod_deps(doc.find("moduleDependencies"), flags, active_file, installed_file), f"{entry['name']}: FOMOD moduleDependencies not met")
    sequence, pending = {id(node): index for index, node in enumerate(doc.iter())}, {}
    def file_priority(node):
        try: return int(node.get("priority", "0"))
        except ValueError as exc: raise ModopsError(f"{entry['name']}: FOMOD file priority {node.get('priority')!r} is not a number") from exc
    def queue_files(element):
        for node in (node for node in (element if element is not None else ()) if node.tag.lower() in ("file", "folder")): pending.setdefault(id(node), (file_priority(node), sequence[id(node)], node))
    def ordered(parent, tag):
        if parent is None: return []
        items, order = parent.findall(tag), parent.get("order", "Ascending")
        return items if order == "Explicit" else sorted(items, key=lambda n: n.get("name", "").casefold(), reverse=(order == "Descending"))
    def option_type(plugin):
        if (desc := plugin.find("typeDescriptor")) is None: return "Optional"
        if (fixed := desc.find("type")) is not None: return fixed.get("name", "Optional")
        if (dep := desc.find("dependencyType")) is not None:
            for pat in (pat for pat in dep.findall("patterns/pattern") if _fomod_deps(pat.find("dependencies"), flags, active_file, installed_file)): return t.get("name", "Optional") if (t := pat.find("type")) is not None else "Optional"
            if (d := dep.find("defaultType")) is not None: return d.get("name", "Optional")
        return "Optional"
    def runtime_compatible(choices):
        from modops_stability import parse_skse_version
        verdicts = []
        for choice in choices:
            dlls = []
            for node in choice.findall("files/*"):
                if src_rel := _fomod_path(node.get("source", "")):
                    p = safe_target(root, src_rel, source=True)
                    dlls += [p] if p.is_file() and p.suffix.lower() == ".dll" else sorted(p.rglob("*.dll")) if p.is_dir() else []
            ok = []
            for dll in dlls:
                with contextlib.suppress(OSError, ValueError, struct.error):
                    if (compat := parse_skse_version(dll)["compatible"]) is not None: ok.append(compat)
            verdicts.append((choice, ok))
        return [c for c, ok in verdicts if ok and all(ok)] if any(ok for _, ok in verdicts) else []
    def provides_wanted(choice):
        for node in choice.findall("files/*"):
            if (kind := node.tag.lower()) in ("file", "folder"):
                if any(_fomod_path(r).rsplit("/", 1)[-1].casefold() in plugin_wanted for r in (node.get("source", ""), node.get("destination") or "")): return True
                if kind == "folder":
                    with contextlib.suppress(ModopsError):
                        base = safe_target(root, _fomod_path(node.get("source", "")), source=True)
                        if base.is_dir() and any(p.name.casefold() in plugin_wanted for p in base.rglob("*") if p.is_file()): return True
        return False
    all_sources = {archive_member(r).split("/", 1)[0].lower() for n in doc.findall(".//folder") + doc.findall(".//file") if (r := _fomod_path(n.get("source", "")))}
    for src in (src for src in root.iterdir() if src.name.lower() not in all_sources and src.name.lower() != "fomod"):
        if src.name.lower() == "data": mappings.extend((c, target / c.name) for c in src.iterdir())
        elif not skip_plugin(src): mappings.append((src, target / src.name))
    def forced(step_idx, step_name, group_name, kind, choices, usable, types):
        rank = {id(c): _FOMOD_RANK.get(types[id(c)], 2) for c in usable}
        top = [c for c in usable if rank[id(c)] == min(rank.values())]
        if kind == "SelectAtLeastOne" and top and rank[id(top[0])] <= 1: return [c for c in usable if rank[id(c)] <= 1]
        if len(top) == 1 and (kind != "SelectAtMostOne" or rank[id(top[0])] <= 1): return top
        if kind == "SelectAtMostOne" and (not top or rank[id(top[0])] > 1): return []  # no author default: install nothing
        _req(len(top) >= 2, f"{entry['name']}: FOMOD_CHOICE_UNMAPPED NO_USABLE_OPTION {step_name}/{group_name}")
        if entry.get("added_by_owner") or entry.get("curated"): return top[:1]
        raise FomodEscalation({"phase": "S", "kind": "fomod_choice", "archive_sha256": archive_sha256 or entry.get("sha256") or hash_file(configs[0], "sha256"), "step_idx": step_idx, "step": step_name,
                               "group_name": group_name, "group_type": kind, "candidates_sha256": fomod_candidates_sha256(c.get("name", "") for c in choices), "candidates": [{"name": c.get("name", ""), "type": types[id(c)]} for c in top]})
    queue_files(doc.find("requiredInstallFiles"))
    option_types, locks, visible_choices, empty, flat = {}, inputs.get("fomod_locks", {}), [], set(), lambda s: " ".join(s.split()).lower()  # "The Reach / Colour" also names the step "The Reach "
    for step_idx, step in enumerate(ordered(doc.find("installSteps"), "installStep")):
        if (vis := step.find("visible")) is not None and not _fomod_deps(vis, flags, active_file, installed_file): continue
        step_name = step.get("name", "")
        for group in ordered(step.find("optionalFileGroups"), "group"):
            choices, kind, group_name = ordered(group.find("plugins"), "plugin"), group.get("type", "SelectExactlyOne"), group.get("name", "")
            option_types.update((types := {id(c): option_type(c) for c in choices}))
            usable = [c for c in choices if types[id(c)] != "NotUsable"]
            required, recommended = [c for c in usable if types[id(c)] == "Required"], [c for c in usable if types[id(c)] == "Recommended"]
            def _pref_hit(c):
                cn = flat(c.get("name", ""))
                return any((flat(g) == flat(group_name) and flat(p) in cn) if g is not None else (flat(p) in flat(f"{step_name} / {group_name} / {c.get('name', '')}")) for g, p in prefs)
            exact_p = [c for c in usable if any(g is not None and flat(g) == flat(group_name) and flat(p) == flat(c.get("name", "")) for g, p in prefs)]
            preferred = exact_p or [c for c in usable if _pref_hit(c)]
            if plugin_wanted: preferred += [c for c in usable if c not in preferred and provides_wanted(c)]
            locked_pick = None  # an empty lock is a real answer for SelectAtMostOne/SelectAny, never a falsy fall-through
            if (lock := locks.get(f"{step_idx}:{step_name}/{group_name}", locks.get(f"{step_name}/{group_name}", locks.get(group_name)))) is not None:  # bound to the full candidate set it saw
                _req(isinstance(lock, dict) and lock.get("candidates_sha256") == fomod_candidates_sha256(c.get("name", "") for c in choices), f"{entry['name']}: FOMOD_CHOICE_UNMAPPED PRESET_STALE {step_name}/{group_name}")
                raw = lock.get("choice")
                _req(isinstance(raw, list) and all(isinstance(x, str) for x in raw) and len(set(raw)) == len(raw), f"{entry['name']}: FOMOD_CHOICE_UNMAPPED PRESET_INVALID {step_name}/{group_name}")
                matched = [c for c in usable if c.get("name") in (pick := set(raw))]
                size_ok = {"SelectExactlyOne": len(pick) == 1, "SelectAtMostOne": len(pick) <= 1, "SelectAtLeastOne": len(pick) >= 1, "SelectAll": len(pick) == len(usable)}.get(kind, True)
                _req(len(matched) == len(pick) and all(c in matched for c in required) and size_ok, f"{entry['name']}: FOMOD_CHOICE_UNMAPPED PRESET_INVALID {step_name}/{group_name}")
                locked_pick = matched
            _req(len(required) <= 1 or kind not in ("SelectExactlyOne", "SelectAtMostOne"), f"{entry['name']}: FOMOD_CHOICE_UNMAPPED CONTRADICTORY_REQUIRED {step_name}/{group_name}")
            one_of = kind in ("SelectExactlyOne", "SelectAtMostOne")
            if locked_pick is not None: selected = locked_pick
            elif kind == "SelectAll": selected = usable
            elif preferred: selected = preferred
            elif not one_of and kind != "SelectAtLeastOne": selected = recommended
            elif required and one_of: selected = required
            elif one_of and (isa := __import__("modops_systemone")._by_isa([c.get("name", "") for c in usable])): selected = [c for c in usable if c.get("name") == isa]
            else: selected = forced(step_idx, step_name, group_name, kind, choices, rc if one_of and (rc := runtime_compatible(usable)) else usable, types)
            visible_choices += choices
            for choice in (selected := (required or selected)[:1] if one_of else list(dict.fromkeys(required + selected))):
                answers.append(group_name + " / " + choice.get("name", ""))
                for flag in choice.findall("conditionFlags/flag"): flags[flag.get("name", "")] = flag.text or ""
                queue_files(choice.find("files"))
                if choice.get("name", "").strip().casefold() == "none":  # authors point "None" at a folder they never packed
                    empty.update(id(n) for n in choice.findall("files/*") if (src := _fomod_path(n.get("source", ""))) and not safe_target(root, src, source=True).exists())
    if (conditional := doc.find("conditionalFileInstalls")) is not None:
        for pat in (pat for pat in conditional.findall("patterns/pattern") if _fomod_deps(pat.find("dependencies"), flags, active_file, installed_file)): queue_files(pat.find("files"))
    for choice in visible_choices:  # an invisible step's alwaysInstall/installIfUsable files never install
        ctype = option_types[id(choice)]
        for node in (node for node in choice.findall("files/*") if node.get("alwaysInstall", "false").casefold() == "true" or (ctype != "NotUsable" and node.get("installIfUsable", "false").casefold() == "true")): queue_files([node])
    for _, _, node in sorted((r for k, r in pending.items() if k not in empty), key=lambda item: (item[0], item[1])): mappings.extend(_source_mappings([node], root, target))
    if dry: return mappings
    _copy_payloads(mappings, target)
    _req(any(p.is_file() for p in target.rglob("*")), f"{entry['name']}: FOMOD yielded no files")
    if plugin_wanted and (absent := sorted(plugin_wanted - {p.name.casefold() for p in target.rglob("*") if p.is_file()})): print(f"[install] {entry['name']}: FOMOD options did not provide {', '.join(absent)}")
    return answers
def normalized_exclusions(entry):
    _req(isinstance((raw := entry.get("exclude_files", [])), list), "INVALID_EXCLUDE_FILES: expected a list")
    declared, incompatible = {archive_member(n).casefold() for k in ("plugins", "required_files") for n in entry.get(k, ())}, {archive_member(n).casefold() for n in entry.get("runtime_incompatible_dlls", ()) if isinstance(n, str)}
    forbidden, paths, seen = {".esm", ".esl", ".bsa", ".ba2", ".dll", ".pex"}, [], set()
    for item in raw:
        _req(isinstance(item, str) and "\\" not in item, "INVALID_EXCLUDE_FILES: forward-slash relative paths only")
        try: normalized = archive_member(item)
        except ModopsError as exc: raise ModopsError("INVALID_EXCLUDE_FILES: " + str(exc)) from exc
        _req(((key := normalized.casefold()) in incompatible and key not in declared) or not (key in declared or Path(normalized).suffix.casefold() in forbidden), "INVALID_EXCLUDE_FILES: required or executable path " + normalized)
        _req(key not in seen, "INVALID_EXCLUDE_FILES: duplicate path " + normalized)
        seen.add(key)
        paths.append(normalized)
    return paths
def _staged_file_map(staged: Path, err_prefix: str) -> dict[str, Path]:
    files = {}
    for file in staged.rglob("*"):
        _req(not _is_link(file), f"{err_prefix}: staged payload contains a link")
        if file.is_file(): files[file.relative_to(staged).as_posix().casefold()] = file
    return files
def _remove_excluded_files(staged: Path, entry: dict):
    if not (exclusions := normalized_exclusions(entry)): return []
    files, selected = _staged_file_map(staged, "EXCLUDE_UNVERIFIED"), []
    for name in exclusions: print(f"[install] EXCLUDE_FILE_NOT_IN_ARCHIVE: {name} (already absent; skip)") if (path := files.get(name.casefold())) is None else selected.append(path)
    for path in selected: path.unlink()
    return exclusions
def _ci_child(folder: Path, part: str): return next((c for c in folder.iterdir() if c.name.casefold() == part.casefold()), None)
def _excluded_payload_reappeared(folder: Path, entry: dict):
    for relative in normalized_exclusions(entry):
        path = folder
        try:
            for part in relative.split("/"):
                if _is_link(path): return True
                if not path.is_dir() or (path := _ci_child(path, part)) is None:
                    path = None
                    break
            if path is not None and (path.exists() or _is_link(path)): return True
        except (OSError, ValueError) as exc: return _log_ret(f"[install] {entry['name']}: excluded path unverifiable ({type(exc).__name__}: {exc}); reinstalling", True)
    return False
def install_transform_plan(entry):
    if not isinstance((spec := entry.get("install_transform")), dict) or not spec.get("required"): return []
    _req(isinstance((rows := spec.get("file_mappings")), list) and rows, "INVALID_INSTALL_TRANSFORM: required transform needs file_mappings")
    pairs, seen = [], set()
    for row in rows:
        _req(isinstance(row, dict), "INVALID_INSTALL_TRANSFORM: mapping must be an object")
        try: source, dest = archive_member(row.get("source_path")), archive_member(row.get("destination_path"))
        except ModopsError as exc: raise ModopsError("INVALID_INSTALL_TRANSFORM: " + str(exc)) from exc
        _req(Path(dest).suffix.casefold() not in {".esp", ".esm", ".esl", ".dll", ".exe"}, "INVALID_INSTALL_TRANSFORM: executable or plugin destination " + dest)
        _req(dest.casefold() not in seen, "INVALID_INSTALL_TRANSFORM: duplicate destination " + dest)
        seen.add(dest.casefold())
        pairs.append((source, dest))
    return pairs
def install_transform_digest(entry):
    pairs = install_transform_plan(entry)
    return sha256_bytes("\n".join(sorted(f"{s.casefold()}>{d.casefold()}" for s, d in pairs)).encode("utf-8")) if pairs else None
def _find_ci_file(folder: Path, relative: str):
    path = folder
    try:
        for part in relative.split("/"):
            if _is_link(path) or not path.is_dir() or (path := _ci_child(path, part)) is None: return None
        return path if path.is_file() else None
    except OSError: return None
def _install_transform_wrong(folder: Path, entry: dict):
    for source, destination in install_transform_plan(entry):
        if _find_ci_file(folder, destination) is None: return True
        parts = source.split("/")
        if (staged := next(("/".join(parts[i:]) for i, p in enumerate(parts[:-1]) if p.casefold() in DATA_FOLDERS and p.casefold() not in ("data", "fomod")), source)).casefold() != destination.casefold() and _find_ci_file(folder, staged) is not None: return True
    return False
def installed_meta(ctx: Context, entry: dict): return _json_dict(_mod(ctx, entry["name"], ".modops-install.json"))
def _installed_plugins(folder: Path, entry: dict):  # what the install of this file really put there; the row may list every option of an installer
    meta = _json_dict(folder / ".modops-install.json")
    if isinstance(meta.get("plugins"), list) and str(meta.get("fileid")) == str(entry.get("fileid")):
        if meta["plugins"] or not entry.get("plugins") or not _no_game_payload(folder, {**entry, "plugins": []}): return meta["plugins"]
    return list(entry.get("plugins", []))
def missing_payload(folder: Path, entry: dict):
    missing, seen, put = [], set(), _installed_plugins(folder, entry)
    normalized_exclusions(entry)
    away = lambda name: (folder / "optional" / name).is_file() or any(q.name.casefold().startswith(name.casefold() + ".") and q.suffix == ".mohidden" for q in folder.iterdir())  # switched off in Mod Organizer
    for relative in [p for p in put if not away(p)] + list(entry.get("required_files", [])):
        parts = archive_member(relative).split("/")
        _req(relative not in put or len(parts) == 1, f"{entry['name']}: plugin must be at the mod root: {relative}")
        if (key := "/".join(parts).casefold()) in seen: continue
        seen.add(key)
        _req(not _is_link((current := folder)), "payload root is a link")
        for part in parts:
            if not current.is_dir() or (current := _ci_child(current, part)) is None:
                current = None
                break
            _req(not _is_link(current) and current.resolve().is_relative_to(folder.resolve()), "payload path contains a link or escapes its root")
        if current is None or not current.is_file(): missing.append(relative)
    return missing
DOC_SUFFIXES = frozenset(_CORE["doc_suffixes"])
def _no_game_payload(folder: Path, entry: dict):  # images/docs/scripts/meta.ini only: report only, a reinstall cannot fix it
    if entry.get("required_files") or _installed_plugins(folder, entry): return []
    game = lambda q: not q.name.startswith(".") and q.name.casefold() != "meta.ini" and (top := q.relative_to(folder).parts[0].casefold()) not in ("fomod", "images", "docs") and (top in DATA_FOLDERS or q.suffix.casefold() not in DOC_SUFFIXES)
    return [] if any(q.is_file() and game(q) for q in folder.rglob("*")) else ["<no game payload>"]
def _install_memo(ctx, kind, entry, probe):  # run_go only: a sound install is not walked again until install_one or a stamp change
    if (memo := getattr(ctx, "_install_memo", None)) is None: return probe()
    folder = _mod(ctx, entry["name"])
    stamp = [dict(entry), *(p.stat().st_mtime_ns if p.exists() else 0 for p in (folder, folder / ".modops-install.json", _state_path(ctx, entry["name"])))]
    if memo.get((kind, entry["name"])) != stamp and ((found := probe()) or found is None): return found
    memo[kind, entry["name"]] = stamp
    return False
def payload_report(ctx: Context, entries, reinstalled=()):
    reinstalled, rows = set(reinstalled), []
    for entry in entries:
        folder = _mod(ctx, entry["name"])
        if entry.get("enabled", True) and folder.is_dir():
            row = {"name": entry["name"], "status": "INCOMPLETE" if (missing := _install_memo(ctx, "payload", entry, lambda: missing_payload(folder, entry) or _no_game_payload(folder, entry) or sorted(p.relative_to(folder).as_posix() for p in (folder / "SKSE" / "Plugins").glob("*.dll.disabled*") if not p.with_name(re.split(r"(?i)\.disabled", p.name)[0]).is_file())) or []) else "COMPLETE", "missing_paths": missing}
            if missing and entry["name"] in reinstalled: row.update(status="UNVERIFIED", reason="PAYLOAD_INCOMPLETE_AFTER_REINSTALL")
            rows.append(row)
    return rows
def print_incomplete_payload(rows):
    for row in (row for row in rows if row["missing_paths"]): print(f"[install] INCOMPLETE {row['name']}" + (f" ({row['reason']})" if row.get("reason") else "") + f": {', '.join(row['missing_paths'])}")
def _notify_once(ctx, attr: str, name: str, msg: str) -> bool:
    if (notified := getattr(ctx, attr, None)) is None: setattr(ctx, attr, notified := set())
    if name.casefold() not in notified:
        print(msg)
        notified.add(name.casefold())
    return True
def requires_install(ctx: Context, entry: dict, *, update=False): return update or bool(_install_memo(ctx, "install", entry, lambda: _requires_install(ctx, entry)))
def _late_file(ctx, entry):  # a file whose absence decided this install is active now
    return bool(getattr(ctx, "_selected_rows", None)) and any(fomod_file_active(ctx, r) and not (_mod(ctx, entry["name"], r)).exists() for r in installed_meta(ctx, entry).get("fomod_absent") or ())
def _requires_install(ctx: Context, entry: dict):
    if not (folder := _mod(ctx, entry["name"])).is_dir(): return True
    meta, sound = installed_meta(ctx, entry), False
    if (folder / ".modops-install.json").is_file() and (_late_file(ctx, entry) or not install_rule_inputs_current(meta, install_rule_inputs(ctx.rules, entry))):
        if entry.get("kind") == "nexus" and not {n.casefold() for n in (meta.get("archive"), entry.get("archive")) if isinstance(n, str) and n} & _watch_archive_names(ctx):
            _notify_once(ctx, "_rules_pending_notified", entry["name"], f"[install] {entry['name']}: rule change pending archive")
            sound = None  # never memoized: the archive may still arrive
        else: return _notify_once(ctx, "_rules_reinstall_notified", entry["name"], f"[install] {entry['name']}: install selection rules changed; reinstalling")
    if (kind := entry.get("kind")) in REMOTE_KINDS:
        if missing_payload(folder, entry) or sorted(p.casefold() for p in meta.get("excluded", [])) != sorted(p.casefold() for p in normalized_exclusions(entry)): return True
        if install_transform_digest(entry) != meta.get("install_transform") or _install_transform_wrong(folder, entry): return _log_ret(f"[install] {entry['name']}: install_transform not applied; reinstalling through the CATA routing", True)
        if _excluded_payload_reappeared(folder, entry): return _notify_once(ctx, "_exclusion_reinstall_notified", entry["name"], f"[install] {entry['name']}: excluded loose asset returned; reinstalling")
        if ("reinstall" in entry and meta.get("reinstall") != entry["reinstall"]) or (kind == "nexus" and meta.get("fileid") is not None and entry.get("fileid") is not None and str(meta["fileid"]) != str(entry["fileid"])): return True
        if kind in ("https", "direct") and all(pins := [str(d.get("sha256") or "").casefold() for d in (meta, entry)]) and pins[0] != pins[1]: return True
    if kind == "github" and not github_folder_intact(folder, entry): return True
    if kind in REMOTE_KINDS:
        if not getattr(ctx, "acquire_only", False) and repair_flattened_skse(folder): print(f"[install] {entry['name']}: moved root SKSE plugin files back into SKSE/Plugins")
        if flattened_install(folder): return _log_ret(f"[install] {entry['name']}: files sit outside their Data folders; reinstalling", True)
    if (rec := _json_dict(_state_path(ctx, entry["name"]))).get("status") == "COMPLETE" and rec.get("name") == entry["name"] and rec.get("version", "") == entry.get("version", ""): return sound
    return True if kind == "github" and (obs := _installed_version(folder)) and obs != str(entry.get("version", "")) else sound
def flattened_install(folder: Path) -> bool:
    try: files = [p for p in folder.iterdir() if p.is_file()]
    except OSError: return False
    return not any(p.suffix.lower() == ".exe" for p in files) and any(p.suffix.lower() in LOOSE_DATA_SUFFIXES for p in files)
def repair_flattened_skse(folder: Path) -> bool:
    try: payload = [p for p in folder.iterdir() if p.name.casefold() not in {"meta.ini", ".modops-install.json"}]
    except OSError: return False
    other_exts = (LOOSE_DATA_SUFFIXES - {".dll"}) | {".esp", ".esm", ".esl", ".bsa"}
    if (not any(p.is_file() and p.suffix.lower() == ".dll" for p in payload) or any(p.is_file() and (p.suffix.lower() == ".exe" or p.suffix.lower() in other_exts) for p in payload) or any(p.is_dir() and p.name.casefold() in DATA_FOLDERS for p in payload)): return False
    (plugins := folder / "SKSE" / "Plugins").mkdir(parents=True, exist_ok=True)
    for p in payload: os.replace(p, plugins / p.name)
    return True
def github_folder_intact(folder: Path, entry: dict) -> bool:
    if (receipt := folder / ".modops-install.json").is_file():
        if not isinstance((record := read_json_or(receipt)), dict): return False
        if (expected := str(entry.get("sha256") or "").casefold()) and str(record.get("sha256", "")).casefold() != expected: return False
    return bool(ns := {p.name.casefold() for p in folder.rglob("*") if p.is_file() and p.name not in (".modops-install.json", "meta.ini")}) and not any(n.split(".dll.disabled", 1)[0] + ".dll" not in ns for n in ns if ".dll.disabled" in n)
@contextlib.contextmanager
def staging_dir(parent: Path, prefix: str, *, owner=False):
    for _ in range(100):
        path = parent / (prefix + os.urandom(16).hex())
        try:
            os.mkdir(path)
            break
        except FileExistsError: continue
    else: raise ModopsError(f"cannot create staging directory under {parent}")
    try:
        if owner: write_json(path / OWNER_SUFFIX, owner_record())
        yield path
    finally: _rmtree(path)
def _acl_reparse_point(path: Path): return bool(getattr(path.lstat(), "st_file_attributes", 0) & 0x400) or path.is_symlink()
def _acl_check_tree(ctx: Context, folder: Path):
    mo2, folder = ctx.mo2.resolve(), Path(folder)
    _req(folder in (_mod(ctx), ctx.mo2 / "overwrite") and folder.resolve() == mo2 / folder.name and not _acl_reparse_point(folder), f"refusing ACL repair outside MO2 roots: {folder}")
    pending = [folder]
    while pending:
        with os.scandir(pending.pop()) as children:
            for child in children:
                _req(not _acl_reparse_point((path := Path(child.path))), f"refusing recursive ACL repair across reparse point: {path}")
                if child.is_dir(follow_symlinks=False): pending.append(path)
def repair_mod_acls(ctx: Context):
    if sys.platform != "win32": return
    mods, overwrite = _mod(ctx), ctx.mo2 / "overwrite"
    if not ctypes.windll.shell32.IsUserAnAdmin():
        unreadable = 0
        for folder in ([p for p in mods.iterdir() if p.is_dir()] if mods.is_dir() else []) + ([overwrite] if overwrite.is_dir() else []):
            try:
                with os.scandir(folder) as children: next(children, None)
            except PermissionError: unreadable += 1
        if unreadable: print(f"[acl] {unreadable} folders unreadable; rerun go elevated to repair")
        return
    if (receipt := ctx.mo2 / "modops" / "acl-reset.json").exists(): return
    roots = [mods] + ([overwrite] if overwrite.is_dir() else [])
    try:
        for root in roots: _acl_check_tree(ctx, root)
    except (OSError, ModopsError) as exc: return _log_ret(f"[acl] warning: repair not attempted: {exc}")
    codes = {}
    for root in roots:
        try: codes[root.name] = subprocess.run(["icacls", str(root), "/reset", "/T", "/C", "/Q"], capture_output=True, text=True, errors="replace", check=False, creationflags=NO_WINDOW).returncode
        except OSError as exc: return _log_ret(f"[acl] warning: reset failed for {root}: {exc}")
    if any(codes.values()): return _log_ret(f"[acl] warning: reset failed with exit codes {codes}; retry on next elevated go")
    write_json(receipt, {"schema": "modops.acl-reset.v1", "date": now(), "exit_codes": codes})
    print("[acl] reset inheritance under mods (one time)")
def apply_declared_esl_flag_clears(staged: Path, rules: dict, entry: dict):
    names = rules.get("clear_esl_flags", {}).get(f"{entry.get('modid')}:{entry.get('fileid')}", [])
    _req(isinstance(names, list) and all(isinstance(n, str) and n == Path(n).name and n.casefold().endswith(".esp") and "/" not in n and "\\" not in n for n in names), f"{entry['name']}: invalid clear_esl_flags rule")
    changed = []
    for name in names:
        _req((path := safe_target(staged, name, source=True)).is_file(), f"{entry['name']}: declared ESL flag target missing: {name}")
        before = path.read_bytes()
        try: original = _plugin_header(path)["flags"]
        except (OSError, ValueError, struct.error) as exc: raise ModopsError(f"{entry['name']}: invalid TES4 for {name}: {exc}") from exc
        if (after_flags := original & ~0x200) != original:
            struct.pack_into("<I", (after := bytearray(before)), 8, after_flags)
            atomic_replace_bytes(path, bytes(after), make_parents=False, durable=True)
        verified = path.read_bytes()
        _req(_plugin_header(path)["flags"] == after_flags and verified[:8] == before[:8] and verified[12:] == before[12:], f"{entry['name']}: TES4 ESL flag verification failed for {name}")
        changed.append({"plugin": path.name, "before_sha256": sha256_bytes(before), "after_sha256": sha256_bytes(verified), "before_flags": original, "after_flags": after_flags, "changed": bool(original & 0x200)})
    return changed
def _hidden_name(path): return next(p for n in itertools.count(1) if not (p := path.with_name(path.name + f".{n}" * (n > 1) + ".mohidden")).exists())
def keep_owner_choices(old, new):
    if not old.is_dir(): return
    ini = old / "meta.ini"
    if (notes := re.findall(r"(?m)^(?:comments|notes)=.+$", ini.read_text(encoding="utf-8-sig", errors="replace")) if ini.is_file() else []) and not (new / "meta.ini").exists(): (new / "meta.ini").write_text("[General]\n" + "\n".join(notes) + "\n", encoding="utf-8", newline="\n")
    for hidden in old.rglob("*.mohidden"):
        if (shown := new / hidden.relative_to(old).with_suffix("")).is_file(): os.replace(shown, _hidden_name(shown))
def install_one(ctx: Context, entry: dict, archive: Path, *, expected_sha256=None, replace=False):
    name, target = entry["name"], _mod(ctx, entry["name"])
    if target.exists() and not replace: return _log_ret(f"[install] existing {name}", False)
    for kind in ("install", "payload"): (getattr(ctx, "_install_memo", None) or {}).pop((kind, name), None)
    _req(archive.is_file(), f"archive missing: {archive}")
    if entry.get("kind") == "nexus":
        _req((expected_md5 := getattr(ctx, "verified_nexus_md5", {}).get(name)), f"{name}: Nexus archive not independently identified through public MD5 metadata")
        _req(isinstance(expected_md5, str) and re.fullmatch(r"[0-9a-f]{32}", expected_md5.lower()), f"missing/invalid expected MD5 for {archive.name}")
        got_md5, digest = md5_and_sha256(archive)
        _req(got_md5.lower() == expected_md5.lower(), f"{archive.name}: MD5 mismatch")
    else: digest = sha256(archive)
    if expected_sha256:
        _req(isinstance(expected_sha256, str) and re.fullmatch(r"[0-9a-f]{64}", expected_sha256.lower()), f"missing/invalid expected SHA256 for {archive.name}")
        _req(digest.lower() == expected_sha256.lower(), f"{archive.name}: SHA256 mismatch")
    with staging_dir(_mod(ctx), ".modops-stage-", owner=True) as temp:
        unpacked, staged = temp / "unpacked", temp / "staged"
        extract(archive, unpacked, ctx.seven_zip)
        staged.mkdir()
        absent, old, known = set(), installed_meta(ctx, entry), {}
        def ask(fn, rel):  # a big patch installer is worked through once for every missing file: each question goes to the disk once
            if (key := (fn, _fomod_path(rel).casefold())) not in known: known[key] = fn(ctx, rel)
            return known[key]
        active = lambda rel: ask(fomod_file_active, rel) or bool(absent.add(rel))
        try: choices = _assemble_decided(unpacked, staged, ctx.rules, entry, getattr(ctx, "_fomod_decider", None), active_file=active, installed_file=lambda rel: active(rel) or ask(fomod_file_installed, rel), archive_sha256=digest, absent=absent)
        except FomodEscalation as exc:  # a later mod opened a question nobody answered: the working install stays
            if not (old.get("fomod_absent") and old.get("sha256") == digest and install_rule_inputs_current(old, install_rule_inputs(ctx.rules, entry))): raise
            write_json(target / ".modops-install.json", {**old, "fomod_absent": []}, durable=True)
            return _log_ret(f"[install] {name}: kept as installed; {exc}", True)
        excluded, transformed = _remove_excluded_files(staged, entry), []
        if pairs := install_transform_plan(entry):
            files, vacated = _staged_file_map(staged, "INSTALL_TRANSFORM_UNVERIFIED"), set()
            for src_rel, dest_rel in pairs:
                parts = src_rel.split("/")
                if (found := next((files[k] for i in range(len(parts)) if (k := "/".join(parts[i:]).casefold()) in files), None)) is None:
                    _req(dest_rel.casefold() in files, f"INSTALL_TRANSFORM_SOURCE_MISSING: {name}: {src_rel}")
                    transformed.append({"destination": dest_rel, "source": None})
                else:
                    (dest_p := staged.joinpath(*dest_rel.split("/"))).parent.mkdir(parents=True, exist_ok=True)
                    vacated.add(found.parent)
                    rel_src = found.relative_to(staged).as_posix()
                    os.replace(found, dest_p)
                    files.pop(rel_src.casefold(), None)
                    files[dest_rel.casefold()] = dest_p
                    transformed.append({"destination": dest_rel, "source": rel_src})
            moved = {d.casefold() for _, d in pairs}
            for folder in filter(Path.is_dir, sorted(vacated, key=lambda p: len(p.parts), reverse=True)):
                for lo in list(folder.iterdir()):
                    rel = lo.relative_to(staged).as_posix()
                    if lo.is_file() and lo.suffix.casefold() == ".hkx" and rel.casefold() not in moved:
                        lo.unlink()
                        print(f"[install] {name}: dropped unrouted global copy {rel}")
                if not any(folder.iterdir()): folder.rmdir()
        esl_clears = apply_declared_esl_flag_clears(staged, ctx.rules, entry)
        if __import__("modops_saves").guard(ctx, entry, staged): return False
        if choices: print(f"  {name}: FOMOD " + "; ".join(choices))
        _req(any(p.is_file() for p in staged.rglob("*")), f"{name}: empty install")
        staged_plugins = sorted(p.name for p in staged.iterdir() if p.is_file() and p.suffix.casefold() in _PLUGIN_EXTS)
        staged_empty = _no_game_payload(staged, {**entry, "plugins": staged_plugins})
        _req(not staged_empty or not any(p.parent.name.casefold() == "fomod" for p in unpacked.rglob("ModuleConfig.xml")) or (choices and install_rule_inputs(ctx.rules, entry)), f"{name}: FOMOD_CHOICE_UNMAPPED NO_GAME_PAYLOAD")  # a rule that picked it is an answer
        _req(not (entry.get("plugins") and not staged_plugins and staged_empty), f"{name}: NO_GAME_PAYLOAD")
        write_json(staged / ".modops-install.json", {
            "name": name, "kind": entry.get("kind"), "modid": entry.get("modid"), "fileid": entry.get("fileid"),
            "version": entry.get("version"), "archive": archive.name, "sha256": digest, "fomod": choices,
            "reinstall": entry.get("reinstall"), "excluded": excluded, "install_transform": install_transform_digest(entry),
            "transformed": transformed, "esl_flag_clears": esl_clears, "install_rule_inputs": install_rule_inputs(ctx.rules, entry), "fomod_absent": sorted(absent),
            "plugins": staged_plugins,
        })
        keep_owner_choices(target, staged)
        flush_tree(staged)
        if not _dry(ctx): record_provenance(prov_path(ctx), "installed", {**entry, "archive": archive.name, "sha256": digest, "md5": getattr(ctx, "verified_nexus_md5", {}).get(name), "size_bytes": archive.stat().st_size})
        previous = temp / "previous"
        if target.exists(): os.replace(target, previous)
        try: os.replace(staged, target)
        except BaseException:
            if previous.exists() and not target.exists(): os.replace(previous, target)
            raise
    if entry.get("plugins"): entry["plugins"] = _installed_plugins(target, entry)  # the later steps of this run see it too
    for tops in (getattr(ctx, k, None) for k in ("_fomod_tops", "_fomod_all")): tops is None or _top_names(target.parent, [name], tops)
    write_json(_state_path(ctx, name), {"schema": "modops.install-state.v1", "status": "COMPLETE", "name": name, "version": entry.get("version", ""), "archive_sha256": digest})
    print(f"[install] {name}: SHA256 {digest[:12]}...")
    if not _dry(ctx): vars(ctx).setdefault("_spent", []).append((archive, entry))
    return True
def exact_nexus_file(entry, lookup=None):
    if entry.get("fileid"): return entry
    rows, expected, title = [r for r in (lookup or nexus_files)(int(entry["modid"])) if isinstance(r.get("fileId"), int)], entry.get("file_version") or entry.get("version"), (entry.get("file_name") or "").casefold()
    if "source" not in (labels := " ".join(str(entry.get(k) or "") for k in ("archive", "name")).casefold()): rows = [r for r in rows if "source" not in str(r.get("name", "")).casefold()]
    rname = lambda r: str(r.get("name", "")).casefold()
    pool, want = (named := ([r for r in rows if rname(r) == title] or [r for r in rows if title in rname(r)] if title else [r for r in rows if rname(r) and rname(r) in labels])) or rows, str(expected or "").casefold()
    if not (choices := [r for r in pool if not want or str(r.get("version", "")).casefold() == want]) and want: choices = [r for r in pool if (v := str(r.get("version", "")).casefold()) and want.startswith(v)]
    if len(choices) != 1 and named:
        newest = max(([r for r in named if str(r.get("category", "")).upper() not in ("ARCHIVED", "OLD_VERSION")] or named), key=lambda r: int(r.get("date") or 0))
        if len(choices) > 1 and sum(1 for r in choices if int(r.get("date") or 0) == int(newest.get("date") or 0)) > 1: choices = []
        else:
            choices = [newest]
            print(f"[acquire] {entry['name']}: using newest '{newest.get('name')}' {newest.get('version')} (catalogue version {expected})")
    _req(len(choices) == 1, f"{entry['name']}: exact Nexus file ID unresolved ({len(choices)} metadata candidates). " f"Check https://www.nexusmods.com/skyrimspecialedition/mods/{entry['modid']} and set fileid in config/modlist-catalog.json")
    resolved = dict(entry, fileid=int(choices[0]["fileId"]))
    print(f"[acquire] {entry['name']}: resolved exact Nexus file #{resolved['fileid']}")
    return resolved
def nexus_link(e): return f"https://www.nexusmods.com/skyrimspecialedition/mods/{int(e['modid'])}?tab=files&file_id={int(e['fileid'])}"  # never nmm=1: an MO2 inside the browser's job cannot start SKSE
def write_owner_click_page(ctx, entries, arrived=()):
    import modops_owner_click as owner_click
    page = owner_click.write_page_with_state(ctx, (entries := list(entries)), arrived=arrived, optional=getattr(ctx, "_texture_optional", None))
    if getattr(ctx, "mo2", None) and not _dry(ctx): record_provenance(prov_path(ctx), "queued", *(e for e in entries if isinstance(e, dict) and e.get("name")))
    return page
def go_loot(ctx: Context, loot_sort):
    from modops_stability import LOOT_MASTERLIST_PIN, LOOT_PRELUDE_PIN, loot_remember, loot_reuse
    try: reused, state = loot_reuse(ctx)
    except (ValueError, KeyError, TypeError, OSError) as exc: reused, state = None, {"reason": "receipt unusable: " + type(exc).__name__}
    if reused is not None: return record_tool(ctx, "LOOT", "CURRENT", "plugins, order, game files and pins unchanged", ret=reused)
    try: result = loot_sort(ctx)
    except (ValueError, ModopsError, OSError) as exc: result = {"status": "FALLBACK", "reason": str(exc)}
    if result.get("status") == "PASS":
        record_tool(ctx, "LOOT", "RAN", state["reason"])
        if "fingerprint" in state: loot_remember(ctx, state, result)
        return result
    record_tool(ctx, "LOOT", "RAN", state["reason"] + "; no PASS, no receipt")
    result = dict(result, status="FALLBACK")
    result.setdefault("reason", "LOOT sort completion not verified")
    for k in ("windows", "log_errors", "log_tail"): result.setdefault(k, [])
    result.setdefault("masterlist", {"commit": LOOT_MASTERLIST_PIN["commit"], "sha256": LOOT_MASTERLIST_PIN["sha256"]})
    result.setdefault("prelude", {"commit": LOOT_PRELUDE_PIN["commit"], "sha256": LOOT_PRELUDE_PIN["sha256"]})
    note = ("load order unchanged; LOOT completion unverified" if result.get("reason_code") == "UNCHANGED_UNVERIFIED" else "deterministic load order kept (not LOOT-sorted)")
    _fail_tool(ctx, "loot")
    return _log_ret(f"[loot] FALLBACK: {result['reason']}; {note}", result)
def require_job_breakaway():
    if os.name != "nt" or os.environ.get("MODOPS_SKIP_JOB_CHECK"): return
    k32, in_job, info = ctypes.windll.kernel32, ctypes.c_int(0), ctypes.create_string_buffer(144)
    k32.GetCurrentProcess.restype = ctypes.c_void_p
    if (k32.IsProcessInJob(ctypes.c_void_p(k32.GetCurrentProcess()), None, ctypes.byref(in_job)) and in_job.value and k32.QueryInformationJobObject(None, 9, info, 144, None)):
        _req(int.from_bytes(info.raw[16:20], "little") & 0x0800, "這個視窗會擋住 MO2 啟動遊戲（Windows job，error 5）；請改用 DragonBreak.exe 或一般的終端機執行 / This terminal blocks MO2 from launching the game (Windows job, error 5); use DragonBreak.exe or a normal terminal.")
def _browser_download_dirs(ctx):
    if env := os.environ.get("MODOPS_BROWSER_DOWNLOADS"): return [Path(env)]
    if Path(ctx.downloads).resolve().is_relative_to(Path(tempfile.gettempdir()).resolve()): return []  # a test in TEMP must never see, let alone clean, the host's folders
    out, lad = [Path.home() / "Downloads"], Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    with contextlib.suppress(OSError, ImportError), (wr := __import__("winreg")).OpenKey(wr.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as k: out.append(Path(os.path.expandvars(wr.QueryValueEx(k, "{374DE290-123F-4565-9164-39C4925E467B}")[0])))  # KnownFolder Downloads
    out += [Path.home() / ".ego-browser" / "state" / "downloads"] + [Path(str((_json_dict(lad / b / "User Data" / "Default" / "Preferences").get("download") or {}).get("default_directory") or "")) for b in ("Google/Chrome", "Microsoft/Edge", "ego-browser")]
    drives = {Path(ctx.downloads).drive, *([Path(ctx.mo2).drive] if getattr(ctx, "mo2", None) else []), "C:", "D:", "E:"}
    return [p for p in out + [Path(d + "\\") / n for d in sorted(drives - {""}) for n in ("Downloads", "DBW-Cache")] if p.is_absolute()]
def _archive_ext(path: Path) -> str:  # ego-browser saves an extensionless <UUID>: its magic bytes give the type
    if (s := path.suffix.lower()) or path.name.lower().endswith(PARTIAL_SUFFIXES) or path.name.startswith("."): return s if s in DOWNLOAD_SUFFIXES else ""
    head = b""
    with contextlib.suppress(OSError), path.open("rb") as fh: head = fh.read(8)
    return ".7z" if head.startswith(b"7z\xbc\xaf\x27\x1c") else ".zip" if head.startswith(b"PK\x03\x04") else ".rar" if head.startswith(b"Rar!\x1a\x07") else ""
def _watch_folders(ctx: Context, include_browser=True):
    folders = [ctx.downloads] + ([ctx.download_cache] if getattr(ctx, "download_cache", None) is not None else []) + (_browser_download_dirs(ctx) if include_browser else [])
    seen, out = set(), []
    for folder in folders:
        with contextlib.suppress(OSError):
            if folder.is_dir() and (r := folder.resolve()) not in seen and (folder.stat(), seen.add(r)): out.append(folder)
    return out
def _nexus_watch_files(ctx: Context, *, include_browser=True):
    for folder in _watch_folders(ctx, include_browser):
        with contextlib.suppress(OSError):
            files = {p.name.casefold(): p for p in folder.iterdir()}
            yield from [p for n, p in files.items() if not any(n + s in files for s in (".aria2", ".part", ".crdownload", ".tmp"))]  # still being written
def _watch_archive_names(ctx: Context) -> set:
    key = tuple((f, f.stat().st_mtime_ns) for f in _watch_folders(ctx))
    if (memo := getattr(ctx, "_watch_names", None)) and memo[0] == key: return memo[1]
    ctx._watch_names = (key, names := {p.name.casefold() for p in _nexus_watch_files(ctx) if _archive_ext(p) and p.is_file()})
    return names
def _in_cache(ctx: Context, path: Path) -> bool:
    if (cache := getattr(ctx, "download_cache", None)) is None: return False
    root = cache.resolve()
    return path.parent.resolve().is_relative_to(root) or path.resolve().is_relative_to(root)
def _verified_cache_archive(ctx: Context, filename: str, expected: str):
    if (cache := getattr(ctx, "download_cache", None)) is None or not expected or not (path := cache / archive_name(filename)).is_file(): return None
    try:
        check_hash(path, expected)
        return path
    except OSError: return None  # locked, not a mismatch
    except ModopsError:
        row = cache_index(cache).get(path.name)
        if isinstance(row, dict) and row.get("sha256") and not getattr(ctx, "acquire_only", False): _drop_cache_row(cache, path, "SHA256 differs from cache index")
        return None
def _nexus_cache_intact(path: Path, row: dict) -> bool: return path.is_file() and path.stat().st_size == row.get("size") and sha256(path) == row.get("sha256") and md5(path) == row.get("md5")
def scheduled_provider_names(ctx: Context, entries):
    if (cache := getattr(ctx, "download_cache", None)) is None: return set()
    names, rows = set(), cache_index(cache)
    for e in entries:
        with contextlib.suppress(ModopsError, OSError, KeyError, TypeError, ValueError):
            if not requires_install(ctx, e): continue
            if (kind := e.get("kind")) == "nexus":
                key = (int(e["modid"]), int(e["fileid"]))
                if any(isinstance(r, dict) and r.get("kind") == "nexus" and (int(r.get("modid", -1)), int(r.get("fileid", -1))) == key and _nexus_cache_intact(cache / Path(fn).name, r) for fn, r in rows.items()): names.add(e["name"].casefold())
            elif kind in ("github", "https", "direct") and e.get("sha256") and _verified_cache_archive(ctx, e["archive"], e["sha256"]): names.add(e["name"].casefold())
    return names
def cache_index(cache: Path, write=False): return dict(as_dict((_ledger_for_write(cache / CACHE_INDEX, "archives", dict) if write else _json_dict(cache / CACHE_INDEX)).get("archives")))
def _write_cache_index(cache: Path, rows): write_json(cache / CACHE_INDEX, {"schema": "dbw.archive-cache.v1", "archives": rows})
def _free_path(path: Path, tag="-"): return next(p for i in itertools.count() if not (p := path.with_name(f"{path.stem}{tag}{i}{path.suffix}") if i else path).exists())
def quarantine_file(path: Path, root: Path, reason: str):
    (folder := root / QUARANTINE_DIR).mkdir(parents=True, exist_ok=True)
    target = _free_path(folder / path.name)
    rows = [*_ledger_for_write(log := folder / "quarantine.json", None, list)]
    os.replace(path, target)  # after the read: a locked log moves nothing
    rows.append({"file": target.name, "from": str(path), "reason": reason, "time": dt.datetime.now().astimezone().isoformat(timespec="seconds")})
    write_json(log, rows)
    return _log_ret(f"[cache] quarantined {path.name}: {reason}", target)
def _drop_cache_row(cache: Path, path: Path, reason: str):
    try: rows, _ = cache_index(cache, write=True), quarantine_file(path, cache, reason)
    except OSError as exc: return _log_ret(f"[cache] WARNING: could not quarantine {path.name}: {type(exc).__name__}")
    if rows.pop(path.name, None) is not None: _write_cache_index(cache, rows)
def stale_partials(ctx: Context):
    pidx, own, limit, out = provenance_index(ctx), {ctx.downloads, getattr(ctx, "download_cache", None)}, time.time() - 86400, []
    mids = {k[1] for k in pidx if k[0] == ("modid", "fileid")}
    for folder in _cleaned_folders(ctx):
        files = {p.name.casefold(): p for p in folder.iterdir() if p.is_file() and not p.is_symlink()}
        for name, p in files.items():
            if not name.endswith((*PARTIAL_SUFFIXES, ".aria2")) or folder not in own and not ((("archive",), (base := Path(name).stem)) in pidx or _arc_modid(Path(base)) in mids): continue
            pair = [p] + ([arc] if name.endswith(".aria2") and (arc := files.get(name[:-6])) else [])
            if all(q.stat().st_mtime < limit for q in pair): out += pair
    return out
def stalled_downloads(ctx: Context, names, mids):  # aria2 pairs idle for 30 minutes that this run still waits for
    wanted = lambda arc: arc.suffix.lower() in DOWNLOAD_SUFFIXES and (arc.name.casefold() in names or int(_arc_modid(arc) or 0) in mids)
    idle = lambda *pair: all(p.is_file() and time.time() - p.stat().st_mtime > PARTIAL_STALE_SECONDS for p in pair)
    with contextlib.suppress(OSError): return [arc for folder in _watch_folders(ctx) for side in sorted(folder.glob("*.aria2")) if wanted(arc := side.with_suffix("")) and idle(arc, side)]
    return []
def open_click_page(page, browser=None, waits=True):
    if (opener := getattr(os, "startfile", None)) is None or os.environ.get("DBW_NO_OPEN_PAGES") == "1": return False
    print(f"[acquire] opening {page}; click each file, " + ("go continues automatically" if waits else "then run go again to install them"))
    if browser:
        if (exe := Path(str(browser))).is_absolute() and exe.suffix.lower() == ".exe" and exe.is_file():
            with contextlib.suppress(OSError):
                subprocess.Popen([str(browser), Path(page).resolve().as_uri()], shell=False, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True, creationflags=NO_WINDOW)
                return True
        else: print(f"[acquire] WARNING: configured browser is not an existing absolute .exe path: {browser}; using the default browser")
    with contextlib.suppress(OSError): opener(str(page))
    return True
def resolve_nexus(ctx: Context, entries, wait_seconds=None, excluded=(), *, on_ready=None, inventory_only=False, write_page=True, browser=False):
    _req(not (inventory_only and on_ready is not None), "acquire-only cannot accept an install callback")
    check_download_cache_paths(ctx)
    pending = {}
    for entry in entries: pending.setdefault((int(entry["modid"]), int(entry["fileid"])), []).append(entry)
    if not pending: return {}
    resolved, verified, ctx.verified_nexus_md5 = {}, {}, {}
    excluded = {str(Path(x).resolve()).casefold() for x in excluded}
    cache = _json_dict((cache_path := ctx.downloads / ".modops-nexus-cache.json"))
    print(f"[acquire] {len(entries)} Nexus files; manual download only")
    store = getattr(ctx, "download_cache", None)
    def record_ready(key, archive, digest):
        resolved[key], verified[key] = archive, digest
        for entry in pending[key]:
            ctx.verified_nexus_md5[entry["name"]] = digest
            if on_ready is not None: on_ready(entry, archive)
    def finish_all():
        for key, path in resolved.items(): _req(not path.is_file() or md5(path) == verified[key], f"{path.name}: MD5 changed during download monitoring")
        return {entry["name"]: resolved[key] for key, rows in pending.items() for entry in rows}
    for filename, row in (cache_index(store) if store is not None else {}).items():
        if (not isinstance(filename, str) or Path(filename).name != filename or "/" in filename or "\\" in filename or not isinstance(row, dict) or row.get("kind") != "nexus"): continue
        try: key = (int(row["modid"]), int(row["fileid"]))
        except (KeyError, TypeError, ValueError): continue
        sha_exp, md5_exp = row.get("sha256"), row.get("md5")
        if (key not in pending or key in resolved or not (isinstance(sha_exp, str) and re.fullmatch(r"[0-9a-f]{64}", sha_exp)) or not (isinstance(md5_exp, str) and re.fullmatch(r"[0-9a-f]{32}", md5_exp))): continue
        if not (path := store / filename).is_file() or str(path.resolve()).casefold() in excluded: continue
        with contextlib.suppress(OSError):
            if not _nexus_cache_intact(path, row):
                if not inventory_only: _drop_cache_row(store, path, "hash or size differs from cache index")
                continue
            record_ready(key, path, md5_exp)
    if len(resolved) == len(pending):
        if write_page: write_owner_click_page(ctx, entries, resolved)
        return finish_all()
    store_rows, known_md5 = cache_index(store) if store is not None else {}, {}
    pidx, last_error, retry_at, last_stalled = provenance_index(ctx), None, 0.0, []
    for row in [*(r for r in store_rows.values() if isinstance(r, dict) and r.get("kind") == "nexus"), *(r for (keys, *_), hits in pidx.items() if keys == ("md5",) for r in hits if str(r.get("uid")).startswith("nexus:")), *entries]:
        if isinstance(d := row.get("md5"), str) and re.fullmatch(r"[0-9a-f]{32}", d):
            with contextlib.suppress(KeyError, TypeError, ValueError): known_md5.setdefault(d, []).append({"modId": int(row["modid"]), "fileId": int(row["fileid"])})
    ledger_says = lambda sha, key: {(int(h.get("modid") or 0), int(h.get("fileid") or 0)) for h in pidx.get((("sha256",), sha), ())} <= {key}
    pins = {s: [{"modId": k[0], "fileId": k[1]}] for k, rows in pending.items() for e in rows if len(s := str(e.get("sha256")).lower()) == 64 and ledger_says(s, k)}  # 7% of the live pins name a sibling file
    pending_names, deadline, last_missing, opened = {str(e.get("archive") or "").casefold() for rows in pending.values() for e in rows} - {""}, (time.monotonic() + wait_seconds) if wait_seconds is not None else None, None, False
    pending_mids, dl_root, host_browser = {m for m, _ in pending}, ctx.downloads.resolve(), not os.environ.get("MODOPS_BROWSER_DOWNLOADS")
    def live(k):  # a cached row whose file is unchanged on disk
        with contextlib.suppress(OSError, ValueError, IndexError): return (st := Path((p := k.rsplit("|", 2))[0]).stat()).st_size == int(p[1]) and st.st_mtime_ns == int(p[2])
    def save_cache():
        active = {ident for paths in archive_by_digest.values() for _, ident in paths if live(ident)}  # a moved archive leaves its old path
        keep = [k for k in cache if k not in active and live(k)]
        keep = active | set(keep[max(0, len(keep) + len(active) - 4096):])
        write_json(cache_path, {k: v for k, v in cache.items() if k in keep})
    def settle():
        nonlocal changed
        for digest, paths in archive_by_digest.items():
            for archive, identity in paths:
                if (not inventory_only and cache[identity].get("matches") == [] and archive.name.casefold() in pending_names and archive.parent.resolve() == ctx.downloads.resolve()):
                    with contextlib.suppress(OSError): time.time() - archive.stat().st_mtime > 60 and quarantine_file(archive, ctx.downloads, "MD5 unknown to Nexus")
                    continue
                keys = []
                for match in cache[identity].get("matches") or []:
                    if (key := ((int(match.get("modId", -1)), int(match.get("fileId", -1))))) in pending and key not in resolved and key not in keys: keys.append(key)
                if not keys: continue
                _req(md5(archive) == digest, f"{archive.name}: MD5 changed during download monitoring")
                if not inventory_only and archive.parent.resolve() != ctx.downloads.resolve() and not _in_cache(ctx, archive):
                    target = _free_path(ctx.downloads / (archive.stem + (archive.suffix or _archive_ext(archive))), f"-{digest[:12]}-")  # an extensionless browser-state archive gains its type
                    shutil.move(str(archive), str(target))
                    archive = target
                    _req(md5(archive) == digest, f"{archive.name}: MD5 changed during download monitoring")
                    cache[f"{archive}|{(ts := archive.stat()).st_size}|{ts.st_mtime_ns}"] = {"md5": digest, "matches": cache[identity]["matches"]}
                for key in keys: record_ready(key, archive, digest)
                discard_spent(ctx, 25)
    asked = False  # Nexus Premium: once per run
    while len(resolved) < len(pending):
        archive_by_digest, changed = {}, False
        for path in (_nexus_watch_files(ctx, include_browser=browser) if inventory_only else _nexus_watch_files(ctx)):
            if not _archive_ext(path) or str(path.resolve()).casefold() in excluded or not path.is_file(): continue
            if host_browser and path.parent.resolve() != dl_root and not _in_cache(ctx, path) and path.suffix and path.name.casefold() not in pending_names and not ({int(x) for x in re.findall(r"\d+", path.stem)} & pending_mids): continue  # personal archives in ~/Downloads
            if isinstance((cache_row := store_rows.get(path.name) if _in_cache(ctx, path) else None), dict) and cache_row.get("kind") not in (None, "nexus"): continue
            if not (info := path.stat()).st_size: continue
            if (record := cache.get((identity := f"{path}|{info.st_size}|{info.st_mtime_ns}"))) is None:
                before, digest = (info.st_size, info.st_mtime_ns), md5(path)
                if before != ((after := path.stat()).st_size, after.st_mtime_ns): continue
                record = cache[identity] = {"md5": digest, "matches": None}
                changed = True
            if record.pop("by_pin", None) or record.get("matches") == [] and time.time() - record.get("checked", 0) > 3600: record["matches"] = None
            if isinstance(cache_row, dict) and cache_row.get("md5") and cache_row["md5"] != record["md5"] and not inventory_only:
                _drop_cache_row(store, path, "MD5 differs from cache index")
                continue
            if record.get("matches") is None and record["md5"] in known_md5: record["matches"], changed = known_md5[record["md5"]], True
            archive_by_digest.setdefault(record["md5"], []).append((path, identity))
        if changed: save_cache()
        settle()  # never waits for Nexus
        if not (inventory_only or asked):
            asked = True
            for key, archive, digest in __import__("modops_nexus_api").premium_files(ctx, {k: rows[0] for k, rows in pending.items() if k not in resolved}):
                known_md5[digest] = [{"modId": key[0], "fileId": key[1]}]
                record_ready(key, archive, digest)
                discard_spent(ctx, 25)
        try:
            for i in range(0, len((unknown := [d for d, paths in archive_by_digest.items() if cache[paths[0][1]].get("matches") is None])) * (len(resolved) < len(pending) and time.monotonic() >= retry_at), 12):
                try: found = nexus_hash_batch(unknown[i:i + 12])
                except ModopsError as exc:
                    import modops_nexus_api as nx  # GraphQL is rate limited: fail over to REST v1 with the MO2 key
                    if "rate limited" in str(exc).casefold() and (sec := nx.read_credential()) is not None:
                        with sec:
                            br = nx.Breaker(cap=max(nx.MAX_KEYED_CALLS, len(unknown) + 10))
                            mc = nx.MetaCache(Path(ctx.mo2) / "modops" / "nexus-meta.json" if getattr(ctx, "mo2", None) else None)
                            for d in unknown[i:]:
                                if not br.allow(): break
                                try: rows = nx.md5_search(d, secret=sec, breaker=br, cache=mc)
                                except nx.NexusApiError: break
                                for _, ident in archive_by_digest.get(d, ()): cache[ident], changed = {**cache[ident], "matches": rows, "checked": time.time()}, True
                    if all(cache[archive_by_digest[d][0][1]].get("matches") is not None for d in unknown[i:]): break
                    for path, ident in (row for d in unknown[i:] * bool(pins) for row in archive_by_digest[d] if cache[row[1]].get("matches") is None):
                        if hit := pins.get(sha256(path)): cache[ident] = {**cache[ident], "matches": hit, "by_pin": True}  # asked again once Nexus answers
                    if last_error != str(exc): print(f"[acquire] WARNING: {exc}; continuing with locally verified archives")
                    ctx._acquire_retry, last_error, retry_at = True, str(exc), time.monotonic() + 60
                    break
                for digest, rows in found.items():
                    for _, ident in archive_by_digest.get(digest, []): cache[ident], changed = {**cache[ident], "matches": rows, "checked": time.time()}, True
        finally:
            if changed: save_cache()
        settle()
        if changed: save_cache()
        missing = set(pending) - set(resolved)  # no Premium: Nexus ToS section 11, the owner clicks
        if missing != last_missing:
            print(f"[acquire] identified {len(resolved)}/{len(pending)} Nexus archives by MD5")
            if write_page: write_owner_click_page(ctx, entries, resolved)
            last_missing = missing
        page = ctx.downloads / "modops-nexus-click.html"
        names = {str(e.get("archive") or "").casefold() for k in missing for e in pending[k]}
        if (stalled := stalled_downloads(ctx, names, {m for m, _ in missing})) != last_stalled:
            last_stalled = _log_ret(f"[acquire] WARNING: {len(stalled)} stalled download(s): {', '.join(p.name for p in stalled)}", stalled)
        if not missing: return finish_all()
        if not opened: opened = write_page and open_click_page(page, getattr(ctx, "browser", None), wait_seconds != 0)
        if deadline is not None and time.monotonic() >= deadline:
            if inventory_only: return {entry["name"]: resolved[key] for key, rows in pending.items() for entry in rows if key in resolved}
            raise ModopsError(f"waiting for {len(missing)} manually clicked Nexus downloads; open {page} and rerun")
        flush_provenance()
        time.sleep(min(5, max(0, deadline - time.monotonic())) if inventory_only and deadline is not None else 5)  # installed rows survive a kill
    return {}
@batch_provenance()
def acquire(ctx: Context, entries, *, wait_seconds=None, force=False, on_ready=None, inventory_only=False, deferred=None):  # deferred: {name: reason}
    _req(not (inventory_only and on_ready is not None), "acquire-only cannot accept an install callback")
    check_download_cache_paths(ctx)
    ctx.downloads.mkdir(parents=True, exist_ok=True)
    ctx._selected_rows, ctx._fomod_tops, ctx._fomod_all = [*getattr(ctx, "_selected_rows", ()), *entries], None, None
    acquired, nexus, mirrors, store, mid_counts = {}, [], None, getattr(ctx, "download_cache", None), {}
    for row in entries:
        if row.get("kind") == "nexus" and type(m := row.get("modid")) is int and m > 0: mid_counts[m] = mid_counts.get(m, 0) + 1
    cached_nx = {(int(r["modid"]), int(r["fileid"])) for fn, r in (cache_index(store) if store is not None else {}).items() if isinstance(r, dict) and r.get("kind") == "nexus" and isinstance(r.get("modid"), int) and isinstance(r.get("fileid"), int) and _nexus_cache_intact(store / Path(fn).name, r)}
    for e in entries:
        if not force and not requires_install(ctx, e): continue
        kind = e.get("kind")
        if kind == "nexus" and not inventory_only and mid_counts.get(e.get("modid"), 0) == 1 and not e.get("patch_for") and not e.get("optional") and (e.get("modid"), e.get("fileid")) not in cached_nx:
            try:
                import modops_sources as src
                mirrors = src.all_direct_mirrors() if mirrors is None else mirrors
                pref = src.resolve_preferred_source(e, mirrors=mirrors) if src._mirror_for(e, mirrors) else {}
                tag, e_ver = str(pref.get("tag") or ""), str(e.get("version") or (vm.group(1) if (vm := re.search(r"[-_ ]v?(\d+(?:\.\d+)+)", str(e.get("archive") or ""))) else ""))
                if pref.get("source_policy") == src.PREFERRED and pref.get("sha256") and pref.get("url") and (not e_ver or (bool(re.search(r"\d", tag)) and not version_newer(e_ver, tag))):
                    if (path := _verified_cache_archive(ctx, pref["archive"], pref["sha256"])) is None:
                        _req(not (path := ctx.downloads / archive_name(pref["archive"])).is_symlink(), f"{path.name}: refusing symlink at download path")
                        try: held = path.is_file() and check_hash(path, pref["sha256"])
                        except ModopsError: held = quarantine_file(path, path.parent, "SHA256 mismatch") and None
                        if not held: path = download_verified(pref["url"], path, pref["sha256"])
                    for k in ("fileid", "md5", "file_version"): e.pop(k, None)
                    e.update(kind=pref["kind"], version=tag or e.get("version") or "", preferred_source=src.PREFERRED, **{k: pref[k] for k in ("repo", "tag", "archive", "url", "sha256") if pref.get(k)})
                    acquired[e["name"]] = path
                    print(f"[acquire] {e['name']}: promoted to verified global mirror ({pref['platform']}: {pref.get('repo') or pref['url']})")
                    continue
            except (ModopsError, OSError, KeyError, ValueError) as exc: print(f"[acquire] {e['name']}: global mirror unavailable ({type(exc).__name__}); using Nexus")
        if kind in REMOTE_KINDS:
            try:
                if kind == "nexus" and not nexus.append(exact_nexus_file(e)): continue
                expected, path = e.get("sha256"), ctx.downloads / archive_name(e["archive"])
                pin_sha = isinstance(expected, str) and bool(re.fullmatch(r"[0-9a-f]{64}", expected.lower()))
                if (cached := _verified_cache_archive(ctx, e["archive"], expected)) is not None:
                    acquired[e["name"]] = cached
                    continue
                if pin_sha and path.is_file() and not path.is_symlink():
                    try:
                        check_hash(path, expected)
                        acquired[e["name"]] = path
                        continue
                    except OSError as exc: raise ModopsError(f"{path.name}: archive is locked or unreadable ({type(exc).__name__}); kept, retry later") from exc
                    except ModopsError:
                        if not inventory_only: quarantine_file(path, path.parent, "SHA256 mismatch")
                if kind == "github":
                    _req(re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", str(repo := e.get("repo") or "")) and str(repo).split("/")[1] not in (".", "..") and re.fullmatch(r"[A-Za-z0-9._+-]+", str(tag := e.get("tag") or "")), f"{e['name']}: invalid GitHub repo/tag")
                    pfx = f"https://github.com/{repo}/releases/download/"
                    if pin_sha: dl_url = u if isinstance(u := e.get("url"), str) and u.casefold().startswith(pfx.casefold()) else f"{pfx}{urllib.parse.quote(str(tag), safe='')}/{urllib.parse.quote(path.name, safe='')}"
                    else:
                        dl_url, expected = (asset := github_asset(repo, tag, e["archive"]))["url"], asset["sha256"]
                        if (cached := _verified_cache_archive(ctx, e["archive"], expected)) is not None:
                            acquired[e["name"]] = cached
                            continue
                else:
                    _req(expected, f"{e['name']}: direct source requires pinned SHA256")
                    dl_url = e["url"]
                acquired[e["name"]] = download_verified(dl_url, path, expected)
            except (ModopsError, OSError, KeyError) as exc:
                if (not inventory_only or kind == "nexus") if deferred is None else (isinstance(exc, PermissionError) or getattr(exc, "errno", None) == 28): raise  # 28: disk full
                if deferred is not None: deferred[e["name"]], ctx._acquire_retry = _err(exc), True
                print(f"[{'acquire-only' if inventory_only else 'acquire'}] FETCH-FAILED entry={e['name']} kind={kind} reason={type(exc).__name__}: {exc}")
        elif kind in ("local", "translation", "generated"): print(f"[acquire] {kind} entry supplied locally or generated: {e['name']}")
        else: raise ModopsError(f"{e['name']}: unsupported source kind {kind}")
    try:
        if on_ready is not None and not inventory_only:
            for entry in (entry for entry in entries if entry["name"] in acquired): on_ready(entry, acquired[entry["name"]])
        if not (force or inventory_only): offer_late_files(ctx, entries, show=not nexus)
        acquired.update(resolve_nexus(ctx, nexus, wait_seconds=wait_seconds, excluded=set(acquired.values()), on_ready=None if inventory_only else on_ready, inventory_only=inventory_only))
        return acquired
    finally: discard_spent(ctx)
def offer_late_files(ctx, entries, show):
    import modops_owner_click as owner_click
    rows = [{"kind": "reinstall", **{k: e.get(k) for k in ("name", "modid", "fileid", "archive", "version")}} for e in entries if e.get("kind") == "nexus" and e.get("fileid") and _late_file(ctx, e) and not requires_install(ctx, e)]
    if rows == (owner_click.load_state(ctx.downloads).get("reinstalls") or []): return
    owner_click.save_optional(ctx.downloads, "reinstalls", rows)
    if show: write_owner_click_page(ctx, [])
def record_spent(ctx, spent):
    ready, rows = [], []
    for arc, known in spent:
        with contextlib.suppress(OSError):
            facts = {"archive": arc.name, "size_bytes": arc.stat().st_size, "sha256": sha256(arc), "md5": md5(arc)}
            if all(r.get("modid") and r.get("fileid") or r.get("url") or r.get("repo") for r in known):
                rows += [{**r, **facts} for r in known]
                ready.append(arc)
    try: record_provenance(prov_path(ctx), "archive_pruned", *rows), flush_provenance()
    except (OSError, ValueError): return []
    return ready
def discard_spent(ctx, batch=1):
    if len(spent := getattr(ctx, "_spent", ())) < batch: return
    ctx._spent, folders, rows = [], {f.resolve() for f in _cleaned_folders(ctx)}, {e["name"]: e for e in getattr(ctx, "_selected_rows", ())}
    source = lambda e: (e.get("modid"), e.get("fileid")) if e.get("kind") == "nexus" else e.get("archive")
    require_desktop_lease("prune_delete")
    checked, done = __import__("modops_nexus_api").update_cache(ctx).rows, [(a, [{**e, **installed_meta(ctx, e)}]) for a, e in spent if a.is_file() and a.parent.resolve() in folders and not any(requires_install(ctx, x) for x in (e, *(x for x in rows.values() if source(x) == source(e))))]
    for arc, known in done:
        if _last_copy(known, checked): print(f"[install] {known[0]['name']}：這個壓縮檔沒有地方可以再下載，已保留在 {arc}")
    for arc in record_spent(ctx, [row for row in done if not _last_copy(row[1], checked)]): _drop_archive(arc)
def _cleaned_folders(ctx):  # deleting reaches a browser folder only from the MO2 named in the local settings: a copy, a test or another MO2 never cleans the host
    own = [f for f in (ctx.downloads, getattr(ctx, "download_cache", None)) if f and Path(f).is_dir()]
    home = Path(config_value("mo2_root", "MODOPS_MO2_ROOT", read_local_settings(), str(default_mo2_root())))
    return _watch_folders(ctx) if os.environ.get("MODOPS_BROWSER_DOWNLOADS") or Path(ctx.mo2).resolve() == home.resolve() else own
def _drop_archive(arc: Path):
    with contextlib.suppress(OSError):
        arc.unlink()
        arc.with_name(arc.name + ".meta").unlink(missing_ok=True)
def _file_ids(node):  # every (modid, fileid) a download list names
    if isinstance(node, dict):
        if type(m := node.get("modid", node.get("nexus_modid"))) is int and type(f := node.get("fileid", node.get("file_id"))) is int: yield m, f
        node = list(node.values())
    for child in node if isinstance(node, list) else (): yield from _file_ids(child)
def _last_copy(rows, checked):  # no source: the owner's own archive, or gone when the last update check looked at its Nexus page or repository
    page = lambda r: any(str(f.get("fileId")) == str(r.get("fileid")) and str(f.get("category")).upper() not in ("REMOVED", "DELETED") for f in p[2] or ()) if (p := checked.get(f"update:{r.get('modid')}")) else True
    return bool(rows) and not any(page(r) if r.get("kind") in (None, "nexus") else (r.get("url") or r.get("repo")) and not (checked.get(f"gone:{r.get('repo')}") or [0, 0, 0])[2] for r in rows)
def archive_victims(ctx, entries):
    import modops_owner_click as owner_click
    pidx, seen = provenance_index(ctx), _json_dict(ctx.downloads / ".modops-nexus-cache.json")
    raw = [e for e in load_json(ctx.catalogue)["entries"] if isinstance(e, dict)] if ctx.catalogue.is_file() else []
    on = {**{e["name"]: e for e in raw if e.get("enabled", True)}, **{e["name"]: e for e in entries}}
    have, sizes = owner_click._installed_files(ctx), {r.get("size_bytes") for k, rows in pidx.items() if k[0] == ("sha256",) for r in rows}
    asked, known = {*_file_ids(owner_click.load_state(ctx.downloads))} - have, {(int(k[1]), int(k[2])) for k in pidx if k[0] == ("modid", "fileid")} | {*_file_ids(raw)}
    keep = {Path(p).resolve() for k in ("MODOPS_SKSE_ARCHIVE", "MODOPS_ENGINE_PART2_ARCHIVE") if (p := os.environ.get(k))}
    victims, unknown, held, ctx._last_copies, checked = [], [], set(), 0, __import__("modops_nexus_api").update_cache(ctx).rows
    whole = lambda e: installed_meta(ctx, e).get("sha256") and any(p.is_file() and p.name not in ("meta.ini", ".modops-install.json") for p in (_mod(ctx, e["name"])).rglob("*")) and not requires_install(ctx, e)
    for arc in (p for folder in _cleaned_folders(ctx) for p in sorted(folder.iterdir()) if _archive_ext(p) and p.is_file() and not p.is_symlink()):
        st = arc.stat()
        rows = [r for r in (pidx.get((("sha256",), sha256(arc)), ()) if st.st_size in sizes or (("archive",), arc.name.casefold()) in pidx else ()) if not str(r.get("uid")).startswith("local:")]
        rows = rows or [{"kind": "nexus", "name": m.get("name") or arc.name, "modid": k[0], "fileid": k[1], "version": m.get("version")} for m in (seen.get(f"{arc}|{st.st_size}|{st.st_mtime_ns}") or {}).get("matches") or () if (k := (int(m["modId"]), int(m["fileId"]))) in known]
        if not rows or arc.resolve() in keep or time.time() - st.st_mtime < 30:
            unknown += [arc] if not rows and arc.parent == ctx.downloads else []
            continue
        ids, digest = {(r["modid"], r["fileid"]) for r in rows if r.get("modid") and r.get("fileid")}, rows[0].get("sha256") or sha256(arc)
        users = [e for e in on.values() if (e.get("modid"), e.get("fileid")) in ids or e.get("sha256") == digest or e.get("modid") in {m for m, _ in ids} and not e.get("fileid") and e.get("kind") == "nexus"]
        waits = (last := _last_copy(rows, checked)) or any(not whole(e) for e in users) or ids & asked or any(r.get("status") == "queued" for r in rows) and any(e.get("modid") in {m for m, _ in ids - have} for e in on.values())
        if not waits or digest in held: victims.append((arc, rows))
        else:
            held.add(digest)
            ctx._last_copies += last * st.st_size
    return victims, unknown
def _finish_backup(ctx: Context, backup: Path, lease, created_identity):
    if lease is None: return
    current = require_desktop_lease("backup_completion")
    if current is None or any(current[k] != lease[k] for k in ("run_id", "attempt_id", "session_id", "pid", "start_filetime")): raise RuntimeError("Desktop lease changed while creating a backup")
    completed = backup_completion_identity(backup)
    if any(completed[k] != v for k, v in created_identity.items()): raise RuntimeError(f"Backup identity changed after creation: {backup}")
    if not hasattr(ctx, "_backup_completions"): ctx._backup_completions = {}
    ctx._backup_completions[backup.name] = {**completed, "run_id": lease["run_id"], "attempt_id": lease["attempt_id"], "product_sha256": sha256(Path(__file__)),}
def _tree_hashes(root: Path):
    items = sorted((r, e.path) for r, e in scan_tree(root, lower=False))
    return dict(zip((r for r, _ in items), _sha256_many(p for _, p in items)))
def snapshot(ctx: Context, mods=(), game_files=(), mod_files=(), include_profile=True):
    lease, stamp = require_desktop_lease("snapshot_start"), now()
    target = ctx.backup / f"snapshot-{stamp}-{os.urandom(3).hex()}"
    target.mkdir(parents=True, exist_ok=False)
    created_identity, roots, records = backup_directory_identity(target) if lease is not None else None, {"profile": str(ctx.mo2 / "profiles"), "ini": str(ctx.ini), "game": str(ctx.game or ""), "mods": str(_mod(ctx)), "states": str(ctx.mo2 / "modops" / "states")}, []
    if include_profile and (mod_list := getattr(ctx, "catalogue", None)) and mod_list.resolve() != (ROOT / "config" / "modlist-catalog.json").resolve(): roots["catalogue"] = str(mod_list.parent)  # repo catalogue is owned by program updates
    def take(kind, rel):
        path = Path(roots[kind]) / rel
        rec, payload = {"root": kind, "rel": rel.replace("\\", "/"), "exists": path.exists(), "directory": path.is_dir()}, target / "payload" / str(len(records))
        if path.is_file():
            payload.parent.mkdir(exist_ok=True)
            shutil.copy2(path, payload)
            rec["sha256"] = sha256(payload)
        elif path.is_dir(): rec["files"] = _tree_hashes(Path(shutil.copytree(path, payload)))
        records.append(rec)
    if include_profile: take("profile", ctx.profile)
    if "catalogue" in roots: take("catalogue", mod_list.name)
    for name in sorted({"Skyrim.ini", "SkyrimPrefs.ini"} | {p.name for p in ctx.ini.glob("*.ini")}): take("ini", name)
    for name in sorted(set(game_files)): take("game", name)
    for name in sorted(set(mods)):
        take("mods", simple_name(name))
        take("states", _state_path(ctx, name).name)
    root = _mod(ctx).resolve()
    for item in sorted({Path(p) for p in mod_files}):
        _req((file := item.resolve()).is_relative_to(root), "snapshot mod_files must be under MO2 mods")
        rel = file.relative_to(root).as_posix()
        if not any(rel == n or rel.startswith(simple_name(n) + "/") for n in mods): take("mods", rel)
    write_json(target / "manifest.json", {"schema": "modops.minimal-snapshot.v1", "created": stamp, "roots": roots, "records": records})
    _finish_backup(ctx, target, lease, created_identity)
    return _log_ret(f"[snapshot] {target} ({len(records)} paths)", target)
def _carry_saves(source, target, newer=False):
    groups = {}
    for rel, e in scan_tree(source / "saves", lower=False):
        stem = str(Path(rel).with_suffix("")).casefold() if Path(rel).suffix.casefold() in (".ess", ".skse") else rel.casefold()
        groups.setdefault(stem, []).append((rel, e))
    for items in groups.values():
        primary = next(((r, e) for r, e in items if r.casefold().endswith(".ess")), items[0])
        p_dst = target / "saves" / primary[0]
        if newer and p_dst.exists() and p_dst.stat().st_mtime_ns >= primary[1].stat(follow_symlinks=False).st_mtime_ns: continue
        for rel, e in items:
            q = target / "saves" / rel
            st = e.stat(follow_symlinks=False)
            atomic_replace_bytes(q, Path(e.path).read_bytes(), make_parents=True)
            with contextlib.suppress(OSError): os.utime(q, ns=(st.st_atime_ns, st.st_mtime_ns))
def recover_interrupted_profile(profile):
    if not _plain_dir(old := profile.with_name(profile.name + ".modops-old")): return False
    if profile.exists():
        _carry_saves(old, profile, newer=True)
        with contextlib.suppress(PermissionError): (profile / "modlist.txt").is_file() and _rmtree(old)
    else: _retry_locked(lambda: os.replace(old, profile))
    return True
def _restore_in_place(source, target):
    failed, wanted = [], {r.casefold(): (r, Path(e.path)) for r, e in scan_tree(source, lower=False)}
    for rel, p in wanted.values():
        dest = target / rel
        try:
            dest.parent.mkdir(parents=True, exist_ok=True)
            if not (dest.is_file() and sha256(dest) == sha256(p)): _put_file(p, dest)
        except OSError: failed.append(str(dest))
    for rel, e in scan_tree(target, lower=False):
        if rel.casefold() not in wanted:
            try: _retry_locked(lambda p=e.path: os.unlink(p))
            except OSError: failed.append(e.path)
    return failed
def restore(snapshot_dir: Path, keep=None, *, catalogue=False):
    if catalogue: _req(not (skyrim_running() or modops_worldqa.mo2_running()), "restore: Skyrim or Mod Organizer 2 is running")
    _req((manifest := load_json(snapshot_dir / "manifest.json")).get("schema") == "modops.minimal-snapshot.v1", "not a minimal snapshot")
    items, roots = [], manifest["roots"]
    for i, rec in enumerate(manifest["records"]):
        _req(rec["root"] in ("profile", "ini", "game", "mods", "states", "catalogue"), "unknown snapshot root")
        dest, payload = safe_target(Path(roots[rec["root"]]), rec["rel"]), snapshot_dir / "payload" / str(i)
        if rec["exists"]:
            _req(payload.exists(), f"snapshot payload {i} missing")
            if not rec["directory"]: check_hash(payload, rec["sha256"])
            else: _req(payload.is_dir() and rec.get("files") == _tree_hashes(payload), f"snapshot payload {i} ({rec['rel']}): SHA256 mismatch or no recorded file hashes; nothing restored")
        items.append((rec, dest, payload))
    items = [i for i in items if (catalogue or i[0]["root"] != "catalogue") and (keep is None or not keep(*i))]
    for _, dest, payload in (i for i in items if i[0]["root"] == "catalogue" and i[0]["exists"] and i[1].is_file()): hold_versions(Path(roots["states"]).parent, load_json(dest), load_json(payload))
    def discard(path):
        if path.is_dir(): _rmtree(path)
        elif path.exists():
            os.chmod(path, 0o700)
            path.unlink()
    failed = []
    for rec, dest, payload in items:  # staged beside the target: a failed copy leaves the old one in place
        copy, (new, old) = shutil.copytree if rec["directory"] else shutil.copy2, (dest.with_name(dest.name + s) for s in (".modops-new", ".modops-old"))
        saves = rec["root"] == "profile" and rec["directory"] and rec["exists"]
        try:
            if saves: recover_interrupted_profile(dest)
            discard(new)
            discard(old)
            if rec["exists"]:
                dest.parent.mkdir(parents=True, exist_ok=True)
                copy(payload, new)
            if saves: _carry_saves(dest, new)
            if rec["directory"] or not rec["exists"] or dest.is_dir():
                try: dest.exists() and _retry_locked(lambda: os.replace(dest, old))
                except OSError as exc:  # one open file inside: restore file by file
                    if not saves or not _is_lock_error(exc): raise
                    failed += _restore_in_place(new, dest)
                    continue
            elif dest.exists(): os.chmod(dest, 0o700)  # os.replace refuses a read-only target
            try: rec["exists"] and _retry_locked(lambda: os.replace(new, dest))
            except OSError:
                if old.exists(): raise
                copy(payload, dest)
        except OSError as exc:
            if not _is_lock_error(exc): raise
            failed.append(f"{dest}: {type(exc).__name__}")
            continue
        finally:
            if rec["exists"] and old.exists() and not dest.exists(): os.replace(old, dest)
            discard(new)
        with contextlib.suppress(PermissionError): discard(old)  # restored already: the next go clears what a program still holds
        if rec["root"] in ("profile", "ini") and not rec["directory"]:
            for suffix in (modops_worldqa.BACKUP_SUFFIX, modops_worldqa.ABSENT_SUFFIX, modops_worldqa.BACKUP_SUFFIX + ".tmp"): Path(f"{dest}{suffix}").unlink(missing_ok=True)
    _req(not failed, f"restore left {len(failed)} locked path(s) unchanged; close the program that holds them and restore again: " + ", ".join(failed[:5]))
    return safe_go_failure_notice(f"[restore] {len(items)} paths from {snapshot_dir}", len(items))
def _row_version(row): return [row.get(k) for k in ("fileid", "tag", "version", "sha256")]
def hold_versions(folder, undone, kept):
    old = {e["name"]: _row_version(e) for e in kept["entries"]}
    write_json(path := folder / "held-versions.json", {**_json_dict(path), **{e["name"]: v for e in undone["entries"] if old.get(e["name"]) != (v := _row_version(e))}})
def is_held(ctx, row): return _json_dict(ctx.mo2 / "modops" / "held-versions.json").get(row["name"]) == _row_version(row)
def restore_last_good(ctx):
    _req(not (skyrim_running() or modops_worldqa.mo2_running()), "restore: Skyrim or Mod Organizer 2 is running")
    since = modops_lean.snapshots_since_good(ctx)
    def keep(rec, *_): return rec["root"] == "ini" or rec["root"] in ("mods", "states") and not rec["exists"] and "/" not in rec["rel"] and not rec["rel"].startswith("ModOps - ")  # a new mod stays, switched off: its archive is gone
    for snap in reversed(since): restore(snap, keep, catalogue=snap == since[0])
    return since
def backup_saves(ctx: Context):
    lease = require_desktop_lease("save_backup_start")
    (backup := ctx.backup / f"saves-{now()}-{os.urandom(3).hex()}").mkdir(parents=True, exist_ok=False)
    created_identity, sources = backup_directory_identity(backup) if lease is not None else None, (ctx.ini / "Saves", ctx.profile_dir / "saves")
    try:
        for label, folder in zip(("formal", "profile"), sources):
            if folder.is_dir(): shutil.copytree(folder, backup / label)
        count = len(files := _tree_hashes(backup))
    except BaseException:
        _rmtree(backup)  # half a copy never counts as one
        raise
    write_json(backup / "manifest.json", {"schema": "modops.minimal-save-backup.v1", "count": count, "files": files, "sources": [str(p) for p in sources if p.is_dir()]})
    _finish_backup(ctx, backup, lease, created_identity)
    return _log_ret(f"[saves] backed up {count} files to {backup}", backup)
class WerCloneObserved(ModopsError):
    def __init__(self, records):
        self.records = list(records)
        super().__init__("WER dump clone of the game observed (game crashed): " + json.dumps(self.records, ensure_ascii=True, default=str))
def _cim_timestamp(value):
    if isinstance(value, (int, float)) and not isinstance(value, bool): return float(value)
    if not isinstance(value, str): return None
    if m := re.fullmatch(r"/Date\((-?\d+)(?:[+-]\d+)?\)/", value.strip()): return int(m.group(1)) / 1000.0
    with contextlib.suppress(ValueError, OSError, OverflowError): return dt.datetime.fromisoformat(value.strip().replace("Z", "+00:00")).timestamp()
    return None
class GameLaunchBudget:
    def __init__(self):
        self.launch_attempts, self.game_pids, self._live_clones = 0, set(), set()
        self.backup, self.details_fn, self.wer_clones, self.retry = None, None, [], None
    def _wer_clone_records(self, fresh):
        try:
            if (fn := self.details_fn) is None: from modops_stability import skyrim_process_details as fn
            rows = fn(set(fresh) | set(self.game_pids))
        except Exception: return None
        found, records = {r["ProcessId"]: r for r in (rows if isinstance(rows, (list, tuple)) else []) if isinstance(r, dict) and type(r.get("ProcessId")) is int}, []
        for pid in sorted(fresh):
            if ((row := found.get(pid)) is None or "detail" in row or type(row.get("ParentProcessId")) is not int or row["ParentProcessId"] not in self.game_pids or row.get("ExecutablePath") not in (None, "") or row.get("CommandLine") not in (None, "")): return None
            born, parent_born = _cim_timestamp(row.get("CreationDate")), _cim_timestamp((found.get(row["ParentProcessId"]) or {}).get("CreationDate"))
            if born is not None and parent_born is not None and born <= parent_born: return None
            records.append({"pid": pid, "parent": row["ParentProcessId"], "creation": row.get("CreationDate")})
        return records
    def allow_retry(self, reason, stall=None):
        _req(self.launch_attempts == 1 and self.retry is None and not self.wer_clones and not self._live_clones, "launch retry refused")
        self.retry, self.game_pids = {"reason": reason, "stall": stall, "first_pids": sorted(self.game_pids)}, set()
    def claim(self):
        _req(not self.launch_attempts or (self.retry is not None and self.launch_attempts == 1), "single-launch budget exhausted: second SKSE launch refused")
        _req(self.backup is not None and (Path(self.backup) / "manifest.json").is_file(), "single-launch backup receipt missing before SKSE launch")
        self.launch_attempts += 1
    def observe(self, pids):
        _req(all(type(pid) is int and pid > 0 for pid in pids), "invalid Skyrim PID in single-launch receipt")
        self._live_clones &= (seen := set(pids))
        if (fresh := seen - self.game_pids - self._live_clones) and self.game_pids and (clones := self._wer_clone_records(fresh)) is not None:
            self.wer_clones.extend(clones)
            self._live_clones |= {c["pid"] for c in clones}
            fresh = set()
        self.game_pids.update(fresh)
        if len(self.game_pids) > 1:
            try:
                from modops_stability import skyrim_process_details
                detail = " details=" + json.dumps(skyrim_process_details(self.game_pids), ensure_ascii=True, default=str)
            except Exception as exc: detail = f" details=UNAVAILABLE({type(exc).__name__})"
            raise ModopsError(f"single-launch budget violated: multiple Skyrim PIDs {sorted(self.game_pids)}{detail}")
        _req(not self.game_pids or self.launch_attempts, "Skyrim observed without SKSE launch authorization")
        if self._live_clones: raise WerCloneObserved([c for c in self.wer_clones if c["pid"] in self._live_clones])
    def record(self): return {"launch_attempts": self.launch_attempts, "game_pids": sorted(self.game_pids), "wer_clones": list(self.wer_clones), **({"retry": self.retry} if self.retry else {})}
def game_save_backup(ctx):
    if (budget := getattr(ctx, "_go_launch_budget", None)) is None: return backup_saves(ctx)
    if budget.backup is None:
        _req(((path := Path(backup_saves(ctx))) / "manifest.json").is_file(), "game backup manifest missing; refusing SKSE launch")
        budget.backup = path
    return budget.backup
def game_launch_claim(ctx):
    try: modops_hostlock.handoff_gpu_to_skyrim(11434)
    except (modops_hostlock.ModelGuardError, OSError, ValueError) as exc: print(f"[hostlock] Ollama handoff: {exc}", flush=True)
    try: modops_hostlock.guard_game_launch()
    except modops_hostlock.HostLockError as exc: raise ModopsError(str(exc)) from None
    if (budget := getattr(ctx, "_go_launch_budget", None)) is not None: budget.claim()
    if hasattr(ctx, "mo2"): modops_mcm.note_menus(ctx)
def game_pid_observed(ctx, pids):
    if (budget := getattr(ctx, "_go_launch_budget", None)) is not None: budget.observe(pids)
def check_skse_sources(ctx: Context):
    if not (archive := os.environ.get("MODOPS_SKSE_ARCHIVE")): return []
    _req((p := Path(archive)).is_file(), "MODOPS_SKSE_ARCHIVE not found")
    check_hash(p, os.environ.get("MODOPS_SKSE_SHA256", ""))
    return ["skse64_loader.exe", "skse64_1_7_104.dll"]
def _root_copy(src: Path, dst: Path) -> bool:
    if dst.is_file() and dst.stat().st_size == src.stat().st_size and sha256(dst) == sha256(src): return False
    atomic_replace_bytes(dst, src.read_bytes(), durable=True)  # INV2: a killed copy never leaves a truncated DLL behind
    return True
def ensure_skse(ctx: Context):
    archive = os.environ.get("MODOPS_SKSE_ARCHIVE")  # re-verify root copies so truncated files get repaired
    if not archive and all((p := ctx.game / n).is_file() and p.stat().st_size for n in ("skse64_loader.exe", "skse64_1_7_104.dll")): return False
    _req(archive, "SKSE is missing. Download the official SKSE archive, set MODOPS_SKSE_ARCHIVE and MODOPS_SKSE_SHA256")
    check_hash((source := Path(archive)), os.environ.get("MODOPS_SKSE_SHA256", ""))
    with staging_dir(ctx.game, ".modops-skse-") as base:
        extract(source, base, ctx.seven_zip)
        _req((loader := next(base.rglob("skse64_loader.exe"), None)), "SKSE archive has no skse64_loader.exe")
        _req((dlls := list(loader.parent.glob("skse64_*.dll"))), "SKSE archive missing its loader DLL")
        changed = sum(_root_copy(sf, ctx.game / sf.name) for sf in [loader, *dlls])
        if (scripts := loader.parent / "Data" / "Scripts").is_dir():
            mod = _mod(ctx, "SKSE Scripts")
            for script in scripts.rglob("*.pex"):
                (dest := mod / "Scripts" / script.relative_to(scripts)).parent.mkdir(parents=True, exist_ok=True)
                changed += _root_copy(script, dest)
    return _log_ret("[skse] official loader and scripts copied (snapshot covers root replacements)", True) if changed else False
def sort_mods(entries, mo2_dir=None):
    mods = [x["name"] for x in entries]
    selected, rank = {n.casefold(): n for n in mods}, {e["name"]: quality_vfs_rank(e["name"], e, Path(mo2_dir) / "mods" / e["name"] if mo2_dir else None) for e in entries}
    def _vals(e, k): return [e.get(k)] if isinstance(e.get(k), str) else (e.get(k) or ())
    def deps(keys, before):
        out = {e["name"]: [selected[d.casefold()] for k in keys for d in _vals(e, k) if d.casefold() in selected and selected[d.casefold()] != e["name"]] for e in entries}
        for e in entries if before else ():
            for b in _vals(e, "before"):
                if b.casefold() in selected and selected[b.casefold()] != e["name"]: out[selected[b.casefold()]].append(e["name"])
        return {n: list(dict.fromkeys(v)) for n, v in out.items()}
    order = lambda d: sort_mod_priority(mods, d, [], sealed_rules=[], name_key=str.casefold, rank=rank)
    try: return order(deps(("dependencies", "requires", "patch_for", "after"), True))
    except ValueError: hard, soft = deps(("dependencies", "requires", "patch_for"), False), deps(("after",), True)
    def needs(a, b):  # a transitively depends on b through the kept edges
        seen, todo = {a}, [a]
        while todo:
            if (x := todo.pop()) == b: return True
            todo.extend(y for y in hard[x] if y not in seen and not seen.add(y))
        return False
    for n, ps in soft.items():  # a soft after/before cycle drops only the edges that would close it
        hard[n].extend(p for p in ps if p not in hard[n] and not needs(p, n))
    try: return order(hard)
    except ValueError: return sorted(mods, key=rank.get)  # hard dependency cycle
def plugin_masters(path: Path):
    try: return list(_vfs_tes4(path)["masters"])
    except (OSError, ValueError, struct.error): return []
def observed_plugins(ctx: Context, entries):
    results = {}
    for rank, e in enumerate(entries):
        if (d := _mod(ctx, e["name"])).is_dir():
            for p in (p for p in d.iterdir() if p.is_file() and p.suffix.lower() in _PLUGIN_EXTS): results[p.name.casefold()] = (p.name, p, rank)
    if ctx.game and (data := ctx.game / "Data").is_dir():
        for p in (p for p in data.glob("*.es?") if p.suffix.lower() in _PLUGIN_EXTS): results.setdefault(p.name.casefold(), (p.name, p, -1))
    return results
def sort_plugins(ctx: Context, entries, mod_order=None, previous=None):
    by_name = {e["name"].casefold(): e for e in entries}
    selected = [by_name[n.casefold()]["name"] for n in (mod_order or ()) if n.casefold() in by_name]
    present = {n.casefold() for n in selected}
    sorted_mod_names = selected + [n for n in sort_mods(entries, ctx.mo2) if n.casefold() not in present]
    low_first = [by_name[n.casefold()] for n in reversed(sorted_mod_names)]
    priority = {e["name"]: i for i, e in enumerate(low_first)}
    rows = observed_plugins(ctx, low_first)
    masters, previous_pos = {k: [m.casefold() for m in plugin_masters(f) if m.casefold() in rows] for k, (_, f, _) in rows.items()}, {}
    for name in previous or (): previous_pos.setdefault(name.casefold(), len(previous_pos))
    master_flags, imp = {}, {n.casefold(): i for i, n in enumerate(implicit_game_plugins(ctx))}
    dis = {str(p).casefold() for e in entries for p in (e.get("disabled_plugins") or ())}
    hoisted = hoisted_plugins([n for k, (n, _, _) in rows.items() if k not in dis], {k: {"path": f} for k, (_, f, _) in rows.items() if k not in dis}, master_flags)
    rank = {k: (0 if k in imp else 1 if k in hoisted or is_master_plugin(name, file, master_flags) else 2, imp[k] if k in imp else previous_pos.get(k, len(previous_pos)), priority.get(low_first[idx]["name"], idx) if idx >= 0 else -1, name.casefold()) for k, (name, file, idx) in rows.items()}
    try: return [rows[k][0] for k in sort_plugin_order(list(rows), masters, rank=rank)]
    except ValueError as exc: raise ModopsError(f"plugin master sort failed: {exc}") from exc
def implicit_game_plugins(ctx):
    names = list(BASE_MASTERS)
    if not ctx.game or not (data := ctx.game / "Data").is_dir() or not (ccc := ctx.game / "Skyrim.ccc").is_file(): return names
    installed, seen = {p.name.casefold(): p.name for p in data.iterdir() if p.is_file() and p.suffix.casefold() in _PLUGIN_EXTS}, {p.casefold() for p in names}
    for line in ccc.read_text(encoding="utf-8-sig", errors="replace").splitlines():
        name, key = line.strip(), line.strip().casefold()
        if name and not name.startswith(("#", ";")) and key in installed and key not in seen:
            names.append(installed[key])
            seen.add(key)
    return names
def _generated_mods(ctx: Context):
    with contextlib.suppress(OSError, ValueError, AttributeError, TypeError): return [e["name"] for e in load_json(ctx.catalogue).get("entries", []) if e.get("kind") == "generated"]
    return []
def hide_stale_generator_copies(ctx: Context):
    if _dry(ctx): return []
    mods_dir, enabled = _mod(ctx), conflicts.ordered_mods(ctx.profile_dir)
    keys = {m.casefold() for m in enabled}
    owners = {k: v for k, v in conflicts.generator_owners(mods_dir, generated=_generated_mods(ctx)).items() if any(m.casefold() in keys for m in v)}
    if not (targets := [(mod, child) for mod in enabled if (f := mods_dir / mod).is_dir() for child in sorted(f.iterdir()) if child.is_file() and child.suffix.casefold() in _PLUGIN_EXTS and child.name.casefold() in owners and conflicts.is_foreign_generator_output(child.name, mod, owners)]): return []
    snapshot(ctx, mod_files=[c for _, c in targets])
    rows = []
    for mod, child in targets:
        os.replace(child, child.with_name(child.name + ".mohidden"))
        rows.append({"mod": mod, "plugin": child.name, "owner": (ow := sorted(owners[child.name.casefold()]))})
        print(f"[generators] hid stale {child.name} in {mod} (owner: {', '.join(ow)})")
    write_json(ctx.profile_dir / "modops-generator-hidden.json", {"schema": "modops.generator-hidden.v1", "hidden": rows})
    return rows
def hide_dead_rule_files(ctx: Context):
    if _dry(ctx): return []
    known = read_json_or(receipt := ctx.profile_dir / "modops-dead-rules.json", {}).get("hidden", [])
    hide, back = __import__("modops_loggates").dead_rule_files(ctx.mo2, ctx.profile_dir, known)
    if not hide and not back: return []
    away = lambda p: p.with_name(p.name + ".mohidden")
    snapshot(ctx, mod_files=[*hide, *(h for h in map(away, [*hide, *back]) if h.is_file())])
    write_json(receipt, {"schema": "modops.dead-rules.v1", "hidden": sorted({*known, *map(str, hide)} - set(map(str, back)))})
    for path in hide:
        os.replace(path, away(path))
        print(f"[rules] hid {path.name} in {path.parent.name}: no rule names an existing form")
    for path in back:
        os.replace(away(path), path)
        print(f"[rules] {path.name} in {path.parent.name} is back")
    return hide
def hide_excluded_local_files(ctx: Context, entries):
    if _dry(ctx): return []
    targets = []
    for entry in (e for e in entries if isinstance(e, dict) and e.get("kind") == "local" and e.get("exclude_files") and e.get("enabled", True) is not False):
        folder = _mod(ctx, entry["name"])
        for rel in normalized_exclusions(entry):
            if (path := folder.joinpath(*rel.split("/"))).is_file() and not path.is_symlink():
                if (old := path.with_name(path.name + ".mohidden")).is_file():
                    print(f"[exclude] {path.name} in {entry['name']}: .mohidden already exists; snapshotted, then replaced")
                    targets.append(old)
                targets.append(path)
    if not targets: return []
    snapshot(ctx, mod_files=targets)
    for path in (hidden := [p for p in targets if p.suffix.casefold() != ".mohidden"]):
        os.replace(path, path.with_name(path.name + ".mohidden"))
        print(f"[exclude] hid {path.name} in {path.relative_to(ctx.mo2 / 'mods').parts[0]}")
    return [str(p) for p in hidden]
def require_generator_ownership(ctx: Context):
    write_json(ctx.profile_dir / "modops-generator-ownership.json", {"schema": "modops.generator-ownership.v1", "problems": (problems := conflicts.generator_ownership_problems(ctx.mo2, conflicts.ordered_mods(ctx.profile_dir), generated=_generated_mods(ctx)))})
    _req(not problems, "generator output ownership violated: " + "; ".join(problems[:8]) + (f" (+{len(problems) - 8} more)" if len(problems) > 8 else ""))
def require_valid_load_order(ctx: Context):
    problems = conflicts.load_order_problems(ctx.profile_dir, conflicts.plugin_paths(ctx.mo2, ctx.game, conflicts.ordered_mods(ctx.profile_dir)), implicit_game_plugins(ctx))
    write_json(ctx.profile_dir / "modops-load-order.json", {"schema": "modops.load-order.v1", "valid": not problems, "problems": problems})
    _req(not problems, f"invalid load order ({len(problems)} problem(s)): " + "; ".join(problems[:6]) + (" ..." if len(problems) > 6 else ""))
def repair_active_masters(ctx: Context):
    if not (path := ctx.profile_dir / "plugins.txt").is_file(): return []
    lines, visible, loadorder = _lines(path), plugin_paths(ctx.mo2, ctx.game, ordered_mods(ctx.profile_dir)), ctx.profile_dir / "loadorder.txt"
    names = [x.lstrip("*").strip() for x in lines if x.strip() and not x.startswith("#")]
    seen_names = {n.casefold() for n in names}
    if loadorder.is_file():
        names += [x.strip().lstrip("*") for x in _lines(loadorder) if x.strip() and not x.startswith("#") and x.strip().lstrip("*").casefold() not in seen_names]
    eff = conflicts.effective_load_order(names, visible, implicit=implicit_game_plugins(ctx))
    positions, protected = {n.casefold(): i for i, n in enumerate(eff)}, {n.casefold() for n in BASE_MASTERS}
    listed = {l.lstrip("*").strip().casefold() for l in lines if _is_row(l)}
    implicit, deactivated = ({n.casefold() for n in implicit_game_plugins(ctx)} & visible.keys()), []
    while True:
        active, found = {l[1:].strip().casefold() for l in lines if l.startswith("*")} | implicit, []
        for idx, line in enumerate(lines):
            if not line.startswith("*") or (key := (name := line[1:].strip()).casefold()) in protected: continue
            bad = [] if (item := visible.get(key)) else ["plugin not visible"]
            for master in plugin_masters(item["path"]) if item else ():
                if (ref := master.casefold()) not in visible: bad.append(master + " (missing)")
                elif ref not in active: bad.append(master + " (inactive)")
                elif ref not in implicit and positions.get(ref, len(names)) >= positions.get(key, len(names)): bad.append(master + " (loads after)")
            if bad: found.append((idx, name, bad))
        if not found: break
        for idx, name, bad in found:
            lines[idx] = lines[idx][1:]
            deactivated.append({"plugin": name, "masters": bad})
    if deactivated:
        write_text(path, "\n".join(lines) + "\n")
        print(f"[masters] deactivated {len(deactivated)} plugins with missing masters: " + ", ".join(x["plugin"] for x in deactivated))
    if (lost := getattr(ctx, "_missing_master_plugins", None)) is None: lost = ctx._missing_master_plugins = {}
    for item in (item for item in deactivated if any(str(m).endswith(" (missing)") for m in item["masters"])): lost[item["plugin"].casefold()] = item["plugin"]
    final_active = {l[1:].strip().casefold() for l in lines if l.startswith("*")}
    missing_masters = [{"plugin": name, "missing": absent} for key, name in sorted(lost.items()) if key not in final_active and key in listed and (item := visible.get(key)) is not None and (absent := [m for m in plugin_masters(item["path"]) if m.casefold() not in visible])]
    write_json(ctx.profile_dir / "modops-masters.json", {"schema": "modops.masters.v1", "deactivated": deactivated, "missing_masters": missing_masters})
    return deactivated
def _separator_managed(folder): return False if not folder.name.casefold().endswith("_separator") or not _plain_dir(folder) else not (marker := folder / ".modops-separator").is_symlink() and marker.is_file() and all(c.name in {".modops-separator", "meta.ini"} and not _is_link(c) and c.is_file() for c in folder.iterdir())
def _configured_grass_output(ctx): return gen["output_mod"] if isinstance((gen := load_json(cat).get("grass_generator", {}) if (cat := getattr(ctx, "catalogue", None)) and cat.is_file() else {}), dict) and gen.get("output_mod") == "Grass Cache" else None
def _separator_inputs(ctx, entries):
    (prospective := {e["name"].casefold(): e for e in entries}).setdefault("skse scripts", {"name": "SKSE Scripts"})
    if grass := _configured_grass_output(ctx): prospective.setdefault(grass.casefold(), {"name": grass, "kind": "generated"})
    if (cat := getattr(ctx, "catalogue", None)) and cat.is_file():
        for rule in load_json(cat).get("patches", []):
            if isinstance(rule, dict) and isinstance(patch := rule.get("patch", rule.get("source")), dict) and isinstance(patch.get("name"), str):
                (row := dict(patch)).setdefault("kind", row.get("source"))
                prospective.setdefault(row["name"].casefold(), row)
    return prospective
def _separator_folder(ctx, place, taken, turn=1):
    while (folder := ctx.mo2 / "mods" / (modops_sort.label(place, lang := getattr(ctx, "lang", "zh")) + (modops_sort.LABELS["again"][lang].format("" if turn == 2 else f" {turn - 1}") if turn > 1 else "") + "_separator")).name.casefold() in taken or os.path.lexists(folder) and not _separator_managed(folder): turn += 1
    if not folder.exists():
        folder.mkdir()
        if (created := getattr(ctx, "_modops_created_separators", None)) is not None: created.add(folder)
        try: write_text(folder / ".modops-separator", "Skyrim-ModOps separator\n")
        except BaseException:
            shutil.rmtree(folder)
            raise
    if not (folder / "meta.ini").exists():  # a QColor as Qt writes it: RGB, alpha, red, green, blue in 16 bits each
        colour = "".join(f"\\x{c}\\x{c}" for c in re.findall("..", "ff" + modops_sort.LABELS["themes"][place[0]]["colour"]))
        write_text(folder / "meta.ini", f"[General]\ncategory=0\ncolor=@Variant(\\0\\0\\0\\x43\\x1{colour}\\0\\0)\n")
    return folder, turn
@functools.lru_cache(1)
def _write_profile_src():
    return re.search(r"(?ms)^def write_profile\(.*?^(?=def )", Path(__file__).read_text(encoding="utf-8"))[0]
def _scan_cht_folder(item):
    n, folder, want_tops = item
    stale, tops = [], []
    with contextlib.suppress(OSError), os.scandir(folder) as it:
        for e in sorted(it, key=lambda x: x.name):
            st = e.stat(follow_symlinks=False)
            if want_tops: tops.append((n, e.name, st.st_size, st.st_mtime_ns))
            if e.is_file(follow_symlinks=False) and e.name.casefold().endswith(_PLUGIN_EXTS): stale.append((n, e.name, st.st_size, st.st_mtime_ns))
            elif e.is_dir(follow_symlinks=False) and e.name.casefold() in ("strings", "interface"):
                stale.extend(sorted(((n, f"{e.name}/{r}", (s := se.stat(follow_symlinks=False)).st_size, s.st_mtime_ns) for r, se in scan_tree(e.path, lower=False)), key=lambda x: x[1]))
    return stale, tops
def _cht_stale_key(ctx, available, disabled, entries, owned=()):
    items = [(n, _mod(ctx, n), True) for n in available] + [("", ctx.mo2 / "overwrite", False)] + ([("(game)", ctx.game / "Data", False)] if ctx.game else [])
    rows, tops = [list(available), sorted(disabled), sorted(str(e.get("name")) for e in entries if entry_category(e) == "Translation"), list(owned)], []
    for sr, tr_ in pmap(_scan_cht_folder, items):
        rows.extend(sr)
        tops.extend(tr_)
    ctx._cht_last_tops = tops
    return sha256_json(rows)
def _cht_disk_key(ctx, key, available, entries):  # across runs also: the code that ranks, entry rules, the old winners, each mod's top level
    if (tops := getattr(ctx, "_cht_last_tops", None)) is None:
        tops = [(n, p.name, (st := p.stat()).st_size, st.st_mtime_ns) for n in available for p in sorted((_mod(ctx, n)).glob("*"))]
    ctx._cht_last_tops = None
    return sha256_json([key, tops, entries, ordered_mods(ctx.profile_dir), modops_rules.code_files(modops_rules.RULES["cht_priority"]["code"]), _write_profile_src()])
def write_profile(ctx: Context, entries, *, keep_plugin_order=None):
    if keep_plugin_order is None: keep_plugin_order = (ctx.profile_dir / "modops-loot-receipt.json").is_file()
    import modops_catalog, modops_repair
    _autogen, _ff, _lstring, owned_fonts = autogen, faceforward, modops_lstring, modops_fonts.owned_fonts
    from modops_sort import category_counts, cht_new_unsafe_winners, cht_safe_priority, group_mods, label_mods, pgpatcher_priority, repair_lowest_priority, theme, vfs_ui_map_guard
    old_rows = read_modlist_lines(ctx.profile_dir)
    old_row_for = lambda k: next((l for l in old_rows if l[1:].strip().casefold() == k.casefold()), None)
    orig_keys = {e["name"].casefold() for e in entries}
    lod_extra = [n for n in _autogen.lod_chain_state(ctx)["present"]
                 if n.casefold() not in orig_keys
                 and (_autogen.read_state(_mod(ctx, n) / ".modops-autogen.json").get("schema") == "modops.lod-auto.v1"
                      or (old_row_for(n) or "").startswith("+"))]
    extra_gen = [n for n in (*_registry_outputs(ctx), *lod_extra) if n.casefold() not in orig_keys]
    entries = [*entries, *({"name": n, "kind": "generated"} for n in dict.fromkeys(extra_gen))]
    ctx.profile_dir.mkdir(parents=True, exist_ok=True)
    if not (settings_ini := ctx.profile_dir / "settings.ini").exists(): write_text(settings_ini, "[General]\nLocalSettings=true\nLocalSaves=true\n")
    available = [n for n in sort_mods(modops_sort.with_patches_above(ctx, entries), ctx.mo2) if (_mod(ctx, n)).is_dir()]
    has_key = lambda k: k.casefold() in {n.casefold() for n in available}
    def ensure_mod(mod_name, *, front=False, pos=None):
        if not has_key(mod_name): available.insert(0 if front else len(available) if pos is None else pos, mod_name)
    if (cht := not _en(ctx)) and owned_fonts(_mod(ctx, FONT_MOD)):
        if FONT_MOD in available: available.remove(FONT_MOD)
        available.append(FONT_MOD)
    if _plain_dir(_mod(ctx, "ModOps - MCM Presets")): ensure_mod("ModOps - MCM Presets", front=True)
    if _plain_dir(_mod(ctx, "ModOps - First Run")): ensure_mod("ModOps - First Run", pos=1 if available and available[0] == "ModOps - MCM Presets" else 0)
    if clean_masters_owned(_mod(ctx, CLEAN_MASTERS_MOD)): ensure_mod(CLEAN_MASTERS_MOD, front=True)
    if cht and any((_mod(ctx, SP_NAMES_MOD)).rglob("*.ini")): ensure_mod(SP_NAMES_MOD, front=True)
    for opt_mod in (opt_mod for opt_mod in ("SKSE Scripts", stale_overwrite_mod, _configured_grass_output(ctx), *sorted(map(str, getattr(ctx, "_go_disable", ())))) if opt_mod and (_mod(ctx, opt_mod)).is_dir()): ensure_mod(opt_mod)
    grass_output = _configured_grass_output(ctx)
    if (fill_owned := cht and bool((fill_receipt := _owned_receipt(_mod(ctx, FILL_MOD), ".modops-cht-fill.json", "modops.cht-fill-receipt.v1", FILL_MOD)) and isinstance(fill_receipt.get("plugins"), list))): ensure_mod(FILL_MOD)
    if (ff_owned := _ff.owned(_mod(ctx, _ff.MOD))): ensure_mod(_ff.MOD)
    repair_name, repair_enabled = _lstring.OVERLAY_MOD, True
    if cht and _lstring_overlay_owned(_mod(ctx, repair_name)):
        repair_enabled = (r := old_row_for(repair_name)) is None or r.startswith("+")
        available = [repair_name, *(n for n in available if n.casefold() != repair_name.casefold())]
    old_plugin_rows = _lines(old_plugins) if (old_plugins := ctx.profile_dir / "plugins.txt").is_file() else []
    grass_index = next((i for i, l in enumerate(old_rows) if grass_output and l[1:].strip().casefold() == grass_output.casefold()), None)
    grass_enabled = grass_index is not None and old_rows[grass_index].startswith("+")
    _req(isinstance((quarantine := load_json(quarantine_path) if (quarantine_path := ctx.profile_dir / "modops-quarantine.json").is_file() else {}), dict), "invalid startup-dialog quarantine")
    blocked = __import__("modops_sources").blocked_fn()
    forced_off = {e["name"].casefold() for e in entries if e.get("profile_disabled") is True or blocked(e) and not e.get("save_held")} | {str(m).casefold() for m in getattr(ctx, "_go_disable", ())}
    disabled = {n for n in available if n.casefold() in forced_off or n.casefold() == stale_overwrite_mod.casefold()}
    disabled.update(n for n in lod_extra if (lr := old_row_for(n)) is not None and lr.startswith("-"))
    if len((extra_resources := _autogen._dyndolod_resources_folders(_mod(ctx), entries))) > 1:
        keep_res, active_res = _autogen._canonical_resources_folder(ctx, entries, extra_resources), _autogen._active_entry_names(entries)
        extra_keys = {f.name.casefold() for f in extra_resources if f != keep_res and f.name.casefold() not in active_res}
        disabled.update(n for n in available if n.casefold() in extra_keys)
    if (fr := old_row_for(FONT_MOD)) is not None and fr.startswith("-"): disabled.add(FONT_MOD)
    if grass_output and not grass_enabled: disabled.update(n for n in available if n.casefold() == grass_output.casefold())
    if not repair_enabled: disabled.add(repair_name)
    fill_name = next((n for n in available if n.casefold() == FILL_MOD.casefold()), None)
    if fill_owned and fill_name:
        if (flr := old_row_for(FILL_MOD)) is not None and flr.startswith("+"):
            available.remove(fill_name)
            available.insert(0, fill_name)
        else: disabled.add(fill_name)
    ff_name = next((n for n in available if n.casefold() == _ff.MOD.casefold()), None)
    if ff_owned and ff_name:
        if (ffr := old_row_for(_ff.MOD)) is not None and ffr.startswith("-"): disabled.add(ff_name)
        else:
            available.remove(ff_name)
            available.insert(0, ff_name)
    changed = False
    for name in (name for name in available if name in quarantine):
        cur = _autogen.quarantine_digest(mod_dir := _mod(ctx, name))
        if quarantine[name] == cur or (not quarantine[name] and not any((mod_dir / r).is_file() for r in (".modops-install.json", ".modops-autogen.json"))):
            disabled.add(name)
            if not quarantine[name] and cur: quarantine[name], changed = cur, True
            print(f"[quarantine] keeping {name} disabled (an earlier start named it; a new version is tried again)")
        else:
            del quarantine[name]
            changed = True
    own_rows = [r for r in modops_catalog.owner_rows(ctx, old_rows) if not has_key(r[1:].strip())]
    available = pgpatcher_priority(available)
    available, vfs_off, vfs_moves = vfs_ui_map_guard(ctx.mo2, available, disabled)
    disabled.update(vfs_off)
    if vfs_off or vfs_moves: print(f"[vfs-guard] auto-disabled {len(vfs_off)} incompatible UI/map mod(s), reordered {len(vfs_moves)} reskin(s)")
    if not _dry(ctx): write_json(ctx.profile_dir / "modops-vfs-guard.json", {"schema": "modops.vfs-guard.v1", "disabled": vfs_off, "reordered": vfs_moves})
    if cht and not _dry(ctx): available = modops_sort.guard(ctx, available, disabled, snapshot=snapshot)
    kept = [*future_size_entries(ctx, load_json(ctx.catalogue)), *_kept_disabled_entries(ctx)] if ctx.catalogue.is_file() else []
    by_name = {e["name"].casefold(): e for e in [*kept, *entries]}
    row_of = lambda n: {**by_name.get(n.casefold(), {}), "name": n}
    more = [n for n in dict.fromkeys(e["name"] for e in kept) if not has_key(n) and (_mod(ctx, n)).is_dir()]
    if not _dry(ctx): label_mods(ctx.mo2, getattr(ctx, "lang", "zh"), [row_of(n) for n in [*available, *more]])  # before the key: it knows each meta.ini
    try:
        key = _cht_stale_key(ctx, available, disabled, entries, (fill_owned, fill_name, ff_owned, ff_name))
        disk, saved = _cht_disk_key(ctx, key, available, entries), _json_dict(cache := ctx.mo2 / "modops" / "cht-stale-cache.json")
        if saved.get("key") == disk and (getattr(ctx, "_cht_stale_memo", None) or ("",))[0] != key: ctx._cht_stale_memo = (key, *saved["memo"])
        if (memo := getattr(ctx, "_cht_stale_memo", None)) and memo[0] == key:
            available, fit_rows, stale, unsafe = list(memo[1]), memo[2], memo[3], memo[4]
            disabled.update(memo[5])
        else:
            available, fit_rows = cht_safe_priority(ctx, available, entries, disabled)
            for owned_flag, top_mod in ((owned_flag, top_mod) for owned_flag, top_mod in ((fill_owned, fill_name), (ff_owned, ff_name)) if owned_flag and top_mod and top_mod not in disabled):
                available.remove(top_mod)
                available.insert(0, top_mod)
            stale = {}
            for _ in range(len(available) + 1):
                unsafe, moved = cht_new_unsafe_winners(ctx, available, disabled, fit_rows), False
                for row in unsafe:
                    wanted = str(row.get("translation_mod") or "").casefold()
                    if (name := next((n for n in available if n.casefold() == wanted and n not in disabled), None)) is None: continue
                    base_key = str(row.get("base_mod") or "").casefold()
                    if (base := next((n for n in available if n.casefold() == base_key and n not in disabled), None)) and base != name and available.index(base) > available.index(name):
                        available.remove(name)
                        available.insert(available.index(base) + 1, name)
                        action = "below " + base
                    else:
                        disabled.add(name)
                        action = "disabled"
                    slot, slot["action"] = stale.setdefault(name, {"action": action, "plugins": []}), action
                    slot["plugins"].append({"plugin": row["plugin"], "fit": row["fit"], "reasons": row["reasons"]})
                    moved = True
                if not moved: break
            for name, row in sorted(stale.items()): print(f"[cht] stale translation {name}: {row['action']} ({', '.join(sorted({p['plugin'] for p in row['plugins']}))})")
            ctx._cht_stale_memo = (key, list(available), fit_rows, stale, unsafe, sorted(disabled))
        if saved.get("key") != disk and not unsafe and not _dry(ctx): write_json(cache, {"key": disk, "memo": ctx._cht_stale_memo[1:]})
        write_json(ctx.profile_dir / "modops-cht-stale.json", {"schema": "modops.cht-stale.v1", "mods": stale})
    except Exception as exc: raise ModopsError(f"translation priority analysis failed: {exc}") from exc
    _req(not unsafe, "refusing newly winning stale or unreadable translations: " + "; ".join(f"{r['plugin']}: {r['old_provider'] or 'absent'} -> {r['new_provider']} ({r['fit']}: {', '.join(r['reasons'])})" for r in unsafe))
    available = repair_lowest_priority(available)
    if grass_index is not None and (grass_name := next((n for n in available if n.casefold() == grass_output.casefold()), None)):
        above = {r[1:].strip().casefold() for r in old_rows[:grass_index]}  # after every reorder, or lifted mods push it down each run
        available.remove(grass_name)
        available.insert(sum(n.casefold() in above for n in available), grass_name)
        available = repair_lowest_priority(available)
    hw_gpu_obj = (read_json_or(ctx.profile_dir / "modops-hardware-report.json", {}) or {}).get("gpu") or {}
    hw_gpu = str(hw_gpu_obj.get("description") or "")
    if hw_gpu and hw_gpu_obj.get("fg_family") != "dlss_g" and not re.search(r"\bRTX [4-9]0[5-9]0D?\b|\b(?:Ada|Blackwell)\b", hw_gpu, re.I):
        disabled.update(
            n for n in available
            if n.casefold().startswith("theo's render pipeline") or (_mod(ctx, n, "SKSE", "Plugins", "TheosRenderPipeline.dll")).is_file()
        )
    if not _dry(ctx): modops_repair.prune(ctx.mo2, [n for n in reversed(available) if n not in disabled], profile_dir=ctx.profile_dir)
    enabled_names = {n.casefold() for n in available if n not in disabled}
    actual_entries = [e for e in entries if e["name"].casefold() in enabled_names]
    def append_actual(entry_obj):
        if not any(e["name"].casefold() == entry_obj["name"].casefold() for e in actual_entries): actual_entries.append(entry_obj)
    off = {p.casefold() for e in actual_entries for p in e.get("disabled_plugins", [])}
    if ((read_json_or(ctx.profile_dir / "modops-hardware-report.json", {}) or {}).get("display") or {}).get("hdr_active") is False: off.add("lux - hdr.esp")  # proven SDR display
    ff_keys = set()
    if ff_owned and ff_name and ff_name.casefold() in enabled_names:
        append_actual({"name": ff_name, "kind": "generated"})
        ff_keys = {p.casefold() for p in _face_forward_plugins(ctx, _ff)}
    fill_keys = set()
    if fill_owned and fill_name and fill_name.casefold() in enabled_names:
        append_actual({"name": fill_name, "kind": "generated"})
        fill_plugins = fill_receipt["plugins"]
        _req(all(isinstance(p, str) and Path(p).name == p and Path(p).suffix.casefold() in _PLUGIN_EXTS for p in fill_plugins), "invalid owned CHT fill plugin receipt")
        fill_keys, by_mod = {p.casefold() for p in fill_plugins}, {e["name"].casefold(): e for e in actual_entries}
        for key, (plugin, path, _) in observed_plugins(ctx, [by_mod[n.casefold()] for n in reversed(available) if n.casefold() in by_mod]).items(): _req(key in fill_keys | ff_keys | off or not any(m.casefold() in fill_keys for m in plugin_masters(path)), f"plugin depends on the last-loading CHT fill: {plugin}")
    own_on = [{"name": r[1:].strip(), "kind": "local"} for r in own_rows if r[0] == "+"]
    own_plugins = {k for k, (_, _, rank) in observed_plugins(ctx, own_on).items() if rank >= 0}
    off |= own_plugins & {l.strip().casefold() for l in old_plugin_rows if _is_row(l) and not l.startswith("*")}
    previous = [l.strip().lstrip("*").strip() for l in old_plugin_rows if _is_row(l) and (keep_plugin_order or _row_key(l) in own_plugins)]
    plugins = sort_plugins(ctx, [*actual_entries, *own_on], [*(e["name"] for e in own_on), *available], previous=previous)
    tail_all = fill_keys | ff_keys
    plugins = ([p for p in plugins if p.casefold() not in tail_all] + [p for p in plugins if p.casefold() in fill_keys] + [p for p in plugins if p.casefold() in ff_keys])
    if any(p.casefold() in modops_lod.LOD_PLUGIN_KEYS for p in plugins):
        is_master, _, masters_of = _lod_order_inputs(ctx, [*(n for n in reversed(available) if n not in disabled), *(e["name"] for e in own_on)])
        plugins = modops_lod.place_lod_plugins(plugins, is_master, masters_of=masters_of)
    if changed: write_json(quarantine_path, quarantine, durable=True)
    write_json(ctx.profile_dir / "modops-cht-priority.json", {"schema": "modops.cht-priority.v1", "pairs": fit_rows})
    print(f"[cht] {sum(r['status'] == 'promoted' for r in fit_rows)} matching translation(s) promoted; " f"{sum(r['status'] == 'blocked' for r in fit_rows)} blocked; see modops-cht-priority.json")
    if missing_local := [e["name"] for e in entries if e.get("kind") in ("local", "translation") and e["name"] not in available]: print(f"[sort] {len(missing_local)} owner-local mods absent")
    mods_dir = _mod(ctx)
    existing = {p.name.casefold(): p for p in mods_dir.iterdir()} if mods_dir.is_dir() else {}
    reserved, shown = set(_separator_inputs(ctx, entries)) | {n.casefold() for n in available}, [*available, *more]
    themes, turns, used, lines, off_mods = {n: theme(row_of(n)) for n in shown}, Counter(), set(), [], disabled | set(more)
    rules = [(e["name"], n) for e in modops_sort.with_patches_above(ctx, entries) for k in ("after", "before", "requires", "patch_for", "dependencies") for n in ([e.get(k)] if isinstance(e.get(k), str) else (e.get(k) or ()))]
    for place, names in group_mods(mods_dir, shown, off_mods, themes, rules):  # MO2 shows the lowest priority first
        folder, turns[place] = _separator_folder(ctx, place, reserved | used, turns[place] + 1)
        used.add(folder.name.casefold())
        lines[:0] = [("-" if n in off_mods else "+") + n + "\n" for n in reversed(names)] + ["-" + folder.name + "\n"]
    modops_catalog.carry(lines, old_rows, own_rows)
    write_text(ctx.profile_dir / "modlist.txt", "# Generated by Dragon Break Workshop\n" + "".join(lines))
    for key, folder in ((key, folder) for key, folder in existing.items() if key not in used and key not in reserved and _separator_managed(folder)): _rmtree(folder)
    write_text(ctx.profile_dir / "plugins.txt", "# Generated by Dragon Break Workshop\n" + "".join(("" if p.casefold() in off else "*") + p + "\n" for p in plugins))
    write_text(ctx.profile_dir / "loadorder.txt", "".join(p + "\n" for p in plugins))
    write_json(ctx.profile_dir / ".modops-minimal-profile.json", {"schema": "modops.minimal-profile.v1", "profile": ctx.profile}, durable=True)
    modops_catalog.seal(ctx, False, own_rows)
    repair_active_masters(ctx)
    print(f"[sort] {len(available)} mods ({len(enabled_names)} active), {len(plugins)} plugins")
    return _log_ret(f"[sort] {len(used)} separators; catalogue categories: " + "; ".join(f"{c}: {cnt}" for c, cnt in category_counts(entries).items()), (available, plugins))
def needs_pandora(entries): return any("pandora" in e["name"].lower() for e in entries)
def _wait_tool_exit(exe_name, *, timeout=600.0, pids_fn=None, sleep=time.sleep, monotonic=time.monotonic):
    probe = pids_fn or (lambda: modops_stability._tasklist_pids((exe_name,)))
    end, absent = monotonic() + timeout, 0
    while True:
        try: absent = 0 if probe() else absent + 1
        except (ValueError, subprocess.TimeoutExpired): absent = 0  # unreadable list: unknown, not an exit
        if absent >= 2 or monotonic() >= end: return absent >= 2  # one empty poll can be a restart gap
        sleep(1.0)
def run_mo2_generator(ctx: Context, exe: Path, arguments: list[str], label: str, done_file: Path | None = None, *, timeout=1200):
    if "edit" in Path(exe).stem.casefold(): modops_stability.prepare_xedit()
    cmd = [str(ctx.mo2 / "ModOrganizer.exe"), "-p", ctx.profile, "run", "--arguments", subprocess.list2cmdline(arguments), str(exe)]
    print(f"[generate] {label} via MO2 run")
    require_desktop_lease("mo2_generator_launch")
    real_mo2 = os.name == "nt" and isinstance(subprocess.Popen, type)  # mocked Popen: no host process waits
    if real_mo2: _wait_mo2_teardown(timeout=15.0)
    proc = subprocess.Popen(cmd, cwd=ctx.mo2)
    pstart = process_start(proc.pid) if real_mo2 and type(getattr(proc, "pid", None)) is int else None
    try:
        with modops_stability.mo2_dialog_guard(proc):
            if done_file is None:
                try: rc = proc.wait(timeout=timeout)
                except subprocess.TimeoutExpired:
                    terminate_tree(proc.pid)
                    proc.wait(timeout=60)
                    raise ModopsError(f"{label} timed out") from None
                _req(not rc, f"{label} via MO2 failed: {rc}")
                _req(not real_mo2 or _wait_tool_exit(Path(exe).name, timeout=timeout), f"{label} timed out")
                return
            deadline, last, stable = time.monotonic() + timeout, None, 0
            while proc.poll() is None:
                if time.monotonic() > deadline:
                    terminate_tree(proc.pid, runner=subprocess.run)
                    proc.wait(timeout=60)
                    raise ModopsError(f"{label} timed out")
                stable = stable + 1 if (size := sum(f.stat().st_size for f in done_file.parent.rglob("*") if f.is_file()) if done_file.is_file() else None) is not None and size == last else 0
                last = size
                if stable >= 5:
                    terminate_tree(proc.pid, runner=subprocess.run)
                    proc.wait(timeout=60)
                    return _log_ret(f"[generate] {label} finished; closed its completion dialog", None)
                time.sleep(2)
            _req(not proc.returncode, f"{label} via MO2 failed: {proc.returncode}")
    finally:
        if real_mo2 and type(pstart) is int: _wait_mo2_teardown(proc.pid, pstart, timeout=15.0)  # Pandora -> PGPatcher: let MO2/usvfs pipes close
def find_pgpatcher(ctx: Context):
    found = [exe for f in sorted(_mod(ctx).glob("PGPatcher*"), reverse=True) for exe in f.rglob("PGPatcher.exe")]
    if (own := next((p for p in found if toolpins.matches("pgpatcher", p)), None)) and not pinned_override("pgpatcher"): return require_tool_dotnet("pgpatcher", own) and own
    return ensure_registry_tool(ctx, "pgpatcher") if found or os.environ.get("MODOPS_PGPATCHER_EXE") else None
def carry_pgpatcher_settings(ctx: Context, exe: Path):
    target, saved = exe.parent / "cfg" / "settings.json", ctx.mo2 / "modops" / "pgpatcher-settings.json"
    if (not target.is_file()) and ((source := max(sources, key=lambda p: p.stat().st_mtime) if (sources := [p for p in _mod(ctx).glob("PGPatcher*/**/cfg/settings.json") if p != target]) else saved).is_file()):
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
        print(f"[generate] PGPatcher settings carried over from {source}")
    if target.is_file():
        saved.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(target, saved)
# What EasyNPC and PGPatcher must not see: what is made after them still belongs to the list of the last run and wins over new mods.
LOD_OUTPUT = re.compile(r"(?i)^(dyndolod output|texgen output|xlodgen .*output|pgpatcher output|modops - (conflict patch|classic mcm globals|cht fill|face forward))")
@contextlib.contextmanager
def lod_outputs_disabled(ctx: Context):
    modlist, plugins = ctx.profile_dir / "modlist.txt", ctx.profile_dir / "plugins.txt"
    saved, hidden = {p: p.read_bytes() for p in (modlist, plugins) if p.is_file()}, []
    if modlist in saved:
        out = []
        for line in saved[modlist].decode("utf-8-sig").splitlines():
            if line[:1] == "+" and LOD_OUTPUT.match(line[1:]):
                hidden.append(line[1:])
                line = "-" + line[1:]
            out.append(line)
        write_text(modlist, "\n".join(out) + "\n")
    if hidden and plugins in saved:
        names = {f.name.casefold() for m in hidden for f in (_mod(ctx, m)).glob("*.es[pml]")}
        write_text(plugins, "\n".join(l[1:] if l[:1] == "*" and l[1:].casefold() in names else l for l in saved[plugins].decode("utf-8-sig").splitlines()) + "\n")
    if hidden: print("[generate] hidden meanwhile: " + ", ".join(hidden))
    try: yield
    finally:
        for path, data in saved.items(): path.write_bytes(data)
def advise_owner_run(ctx: Context, entries):
    for entry in entries:
        if isinstance((policy := entry.get("generation_policy")), dict) and policy.get("mode") == "owner-run" and (_mod(ctx, entry["name"])).is_dir(): print(f"[generate] {entry['name']}: owner-run only ({policy.get('decision', 'kept')}); {policy.get('regenerate', '')}")
def run_himbo_early(ctx: Context):
    if ctx.dry or not ctx.catalogue.is_file() or not ctx.profile_dir.is_dir(): return None
    if not (isinstance((himbo := (build := load_json(ctx.catalogue).get("build_pipeline") or {}).get("himbo")), dict) and himbo.get("enabled") and isinstance(build.get("bodyslide"), dict)): return None
    try: return autogen.run_himbo(ctx, build["bodyslide"], himbo, run_bodyslide=modops_build_pipeline.run_bodyslide)
    except (ValueError, OSError, subprocess.SubprocessError) as exc: return _unverified(_err(exc))
def body_receipt_fingerprints(ctx: Context, catalogue):
    build = as_dict(as_dict(catalogue).get("build_pipeline"))
    if not (body := as_dict(build.get("bodyslide"))) or not body.get("enabled") or not body.get("output_mod"): return {}
    names = {".modops-bodyslide.json", body.get("receipt", ".modops-bodyslide-additions.json")}
    if isinstance(himbo := build.get("himbo"), dict) and himbo.get("enabled"): names.add(himbo.get("receipt", ".modops-bodyslide-additions-himbo.json"))
    return {n: fp for n in sorted(names) if (fp := _json_dict(_mod(ctx, body["output_mod"], n)).get("input_fingerprint"))}
def run_autogen(ctx: Context, entries, himbo_report=None):
    if ctx.dry or not ctx.catalogue.is_file() or not ctx.profile_dir.is_dir(): return False
    catalogue = load_json(ctx.catalogue)
    report = {}
    try: modops_worldqa.restore_stale_overrides(ctx.profile_dir)
    except OSError as exc:
        report["stale_restore_error"] = str(exc)
        print(f"[autogen] WARNING: stale profile override not restored: {exc}")
    touched = False
    hooks = autogen.default_hooks(ctx)
    if (h_rep := himbo_report if himbo_report is not None else run_himbo_early(ctx)) is not None:
        report["himbo"] = h_rep
        touched = h_rep.get("status") == "GENERATED"
    easynpc_spec = catalogue.get("easynpc_generation")
    try:
        if isinstance(easynpc_spec, dict) and easynpc_spec.get("enabled"):
            report["easynpc"] = {"status": "DISABLED", "reason": "smoke"} if getattr(ctx, "_size_selected", None) == 0 else autogen.autogen_easynpc(ctx, easynpc_spec, hooks, snapshot=snapshot, restore=restore)
            touched = touched or (report["easynpc"].get("status") == "CURRENT" and "evidence" in report["easynpc"]) or bool(report["easynpc"].get("disabled"))
    except AutogenError as exc: report["error"] = str(exc)
    except (OSError, ValueError, subprocess.SubprocessError, ModopsError) as exc: report["error"] = _err(exc)
    for name, row in report.items():
        if isinstance(row, dict):
            note = row.get("reason") or row.get("note") or row.get("error")
            print(f"[autogen] {name}: {row.get('status')}" + (f" ({note})" if note else ""))
        else: print(f"[autogen] {name}: {row}")
    if isinstance(new_game := catalogue.get("new_game"), dict) and new_game.get("enabled"):
        try:
            report["new_game_defaults"] = modops_newgame.apply_defaults(ctx, new_game, snapshot=snapshot, restore=restore, installed_names=autogen.enabled_mods(ctx.profile_dir))
            report["classic_mcm"] = {"status": "OK", "steps": report["new_game_defaults"]["classic"]}
        except (OSError, ValueError, modops_newgame.NewGameError) as exc: report["new_game_defaults"] = _unverified(_err(exc))
    write_json(ctx.profile_dir / "modops-autogen.json", report)
    return touched
def run_lod_chain(ctx, entries):
    if ctx.dry or not ctx.catalogue.is_file() or not ctx.profile_dir.is_dir(): return {"status": "SKIPPED", "reason": "dry run or no profile"}
    if not (isinstance((spec := load_json(ctx.catalogue).get("lod_generation")), dict) and (spec.get("automation") or {}).get("enabled")): return {"status": "DISABLED"}
    try: modops_worldqa.restore_stale_overrides(ctx.profile_dir)
    except OSError as exc: print(f"[lod] WARNING: stale profile override not restored: {exc}")
    hide_stale_generator_copies(ctx)
    try: ram = modops_stability.hardware_report(ctx).get("free_ram_gb")
    except Exception: ram = None
    try:
        result = autogen.autogen_lod(ctx, spec, autogen.default_hooks(ctx), snapshot=snapshot, restore=restore, free_ram_gb=ram)
    except (AutogenError, OSError, ValueError, subprocess.SubprocessError, ModopsError) as exc: result = {"status": "FAILED", "error": _err(exc)}
    chain = autogen.lod_chain_state(ctx)
    if result.get("status") == "CURRENT" and chain["complete"]:
        if result.get("tools"): autogen.unquarantine_outputs(ctx, chain["present"])
        installed = {str(r.get("mod", "")).casefold() for r in (result.get("tools") or {}).values() if isinstance(r, dict) and r.get("mod") and (not r.get("reused") or r.get("was_disabled")) and r.get("status") != "KEPT"}
        if fresh := [r for r in (getattr(ctx, "_autogen_fresh", None) or []) if r.get("kind") == "lod" and str(r.get("mod", "")).casefold() in installed]:
            autogen.write_pending_lod(ctx, fresh)
            result["pending"] = [r["mod"] for r in fresh]
    elif disabled := autogen.disable_partial_lod_chain(ctx):
        result["partial_chain_disabled"] = disabled
        if result.get("status") == "CURRENT": result.update(status="PARTIAL_DISABLED", reason="LOD_CHAIN_INCOMPLETE")
        try:
            plugin_gate(ctx, fix=True)
            repair_active_masters(ctx)
        except Exception as exc: print("[lod] WARNING: plugin gate after LOD rewrite failed: " + type(exc).__name__)
    write_json(ctx.profile_dir / "modops-lod-run.json", result)
    note = result.get("reason") or result.get("error")
    return _log_ret(f"[lod] {result.get('status')}" + (f" ({note})" if note else ""), result)
def lod_guard(ctx):
    _req(not (skyrim_running() or modops_worldqa.mo2_running()), "[lod] close Skyrim and MO2 first: the LOD run rewrites the profile")
def lod_exit_code(result): return 0 if result.get("status") in ("CURRENT", "DISABLED") else 1
def run_lod_command(ctx):
    lod_guard(ctx)
    with _translate_profile_lock(ctx) as free:
        _req(free, "[lod] another go is running for profile " + ctx.profile)
        return run_lod_chain(ctx, read_catalogue(ctx))
def go_e5_report(ctx):
    if ctx.dry or not ctx.catalogue.is_file() or not ctx.profile_dir.is_dir() or getattr(ctx, "_size_selected", getattr(ctx, "size", None)) == 0: return None
    if not isinstance((body := build.get("bodyslide") if isinstance((build := load_json(ctx.catalogue).get("build_pipeline") or {}), dict) else None), dict): return None
    try:
        report = modops_build_pipeline.e5_report(ctx, body, himbo=build.get("himbo"), merge_status=getattr(ctx, "_bodyslide_status", None))
    except Exception as exc: report = {"schema": "modops.e5-build-winners.v1", "status": "UNVERIFIED", "error": _err(exc)}
    write_json(ctx.profile_dir / "modops-e5.json", report)
    print(f"[e5] {report['status']}: see modops-e5.json")
    _req(report["status"] != "FAIL", "E5 build winners FAIL; see modops-e5.json")
    return report
def go_mcm_verify(ctx, presets, applied=None):
    try: report = modops_mcm.verify_applied(ctx, presets)
    except Exception as exc: return _log_ret(f"[mcm] verify UNVERIFIED: {type(exc).__name__}: {exc}", {"status": "UNVERIFIED", "error": _err(exc)})
    if report.get("differences") == ["no applicable preset to verify"]: report = dict(report, reader_mismatch=wrote) if (wrote := [pid for pid, row in ((applied or {}).get("presets") or {}).items() if isinstance(row, dict) and row.get("outcome") == "APPLIED"]) else dict(report, status="UNVERIFIED")
    if _rep(ctx) is not None: ctx._go_report["mcm_verify"] = report.get("status")
    write_json(ctx.profile_dir / "modops-mcm-verify.json", report)
    print(f"[mcm] verify {report.get('status')}: {len(report.get('differences', []))} difference(s)")
    _req(report.get("status") != "FAIL", "[mcm] applied settings differ from the presets; see modops-mcm-verify.json: " + json.dumps(report.get("differences", [])[:3], default=str))
    return report
def go_readback(ctx):
    report = modops_stability.readback(ctx, load_json(ROOT / "config" / "mcm-presets.json"))
    try: rt = modops_mcm.verify_runtime_settings(ctx)
    except Exception as exc: rt = {"status": "UNVERIFIED", "differences": [], "error": _err(exc)}
    if rt["status"] == "FAIL":
        report["status"] = "FAIL"
        report["differences"].extend(rt["differences"])
    report["runtime_settings"] = rt
    write_json(ctx.profile_dir / "modops-readback.json", report)
    write_json(ctx.profile_dir / modops_mcm.AUDIT_FILE, rt)
    return _log_ret(f"[readback] {report['status']}: {len(report['differences'])} difference(s)", report)
def _tune_with_runtime(ctx, **kw):
    res = modops_stability.tune(ctx, **kw)
    res["runtime_settings"] = modops_mcm.apply_runtime_settings(ctx, dry_run=bool(kw.get("dry_run")))
    return res
def _optimize_lines(res):
    if "steps" in res and "os" not in res and "audit" not in res: return [f"[optimize] restore {r['name']}: {r['status']}" for r in res["steps"]]
    osr, game = (res["os"], res["game"]) if "os" in res else (res, None)
    checks = (osr.get("audit") or osr)["checks"]
    lines = [f"[optimize] OS/GPU {(osr.get('audit') or osr)['summary']}"] + ([f"[optimize] elevation {osr['elevation']}"] if osr.get("elevation") else []) + [f"[optimize] change {n}: {c.get('current')} -> {c.get('recommended')}" for n, c in checks.items() if c.get("status") == "CHANGE"]
    lines += ([f"[optimize] backup {osr['backup']}"] if osr.get("backup") else []) + [f"[optimize] {st['name']}: {st['result']['status']}" for st in osr.get("steps") or () if "result" in st]
    return lines + ([f"[optimize] in-game: {game.get('status') or 'APPLIED'}, {len(game.get('pending') or game.get('changes') or ())} setting(s) {'pending' if 'pending' in game else 'changed'}"] if game is not None else [])
def _run_optimize(args, ctx):
    import modops_elevate as el, modops_hardware as hw, modops_stability as st
    def _elev_err(code, data, audit=None):
        st_name, det = ("NEEDS_ELEVATION" if code == 22 else "FAILED"), data.get("status", "ELEVATION_FAILED")
        if args.restore_os: return {"schema": "modops.os-optimize-restore.v1", "backup": str(args.restore_os), "steps": [{"name": "elevation", "status": st_name, "detail": det}]}
        if args.apply: return {"schema": "modops.os-optimize-apply.v1", "dry_run": False, "steps": [{"name": "elevation", "result": {"status": st_name, "detail": det}}], "audit": audit or {"checks": {}, "summary": {}}}
        return {**(audit or {"schema": "modops.os-optimize.v1", "checks": {}, "summary": {}}), "elevation": det}
    def _save_res(obj):
        if args.result_file:
            rf = Path(args.result_file).absolute()
            _req(not any(_is_link(x) for x in (rf, *rf.parents)), "refusing symlink result file")
            _req(el.verify_safe_result_path(rf) if callable(getattr(el, "verify_safe_result_path", None)) else True, "refusing unsafe result file")
            rf.write_text(json.dumps(obj, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
        return obj
    want_el = not args.no_elevate and not el.is_admin()
    if args.restore_os:
        if want_el and el.can_elevate():
            need_el = hw.restore_needs_elevation(args.restore_os)
            if args.elevate or need_el:
                code, res = el.elevate_os_optimize("restore", profile=ctx.profile, mo2=ctx.mo2, game_root=ctx.game, catalog=ctx.catalogue, restore_path=args.restore_os)
                os_res = res if res.get("schema") == "modops.os-optimize-restore.v1" else _elev_err(code, res)
            else: os_res = hw.restore_os_optimization(args.restore_os)
        else: os_res = hw.restore_os_optimization(args.restore_os)
        return _save_res(os_res)
    if args.apply:
        _req(ctx.profile_dir.is_dir(), "MO2 profile does not exist")
        require_owned_profile(ctx)
        if want_el and el.can_elevate():
            pre = hw.audit_os_optimization(ctx, include_mpo=args.include_mpo)
            if args.elevate or hw.os_needs_elevation(pre, include_mpo=args.include_mpo):
                code, res = el.elevate_os_optimize("apply", profile=ctx.profile, mo2=ctx.mo2, game_root=ctx.game, catalog=ctx.catalogue, include_mpo=args.include_mpo)
                os_res = res if res.get("schema") == "modops.os-optimize-apply.v1" else _elev_err(code, res, pre)
                if args.fix_autohdr and pre.get("checks", {}).get("auto_hdr", {}).get("status") != "OPTIMAL": os_res.setdefault("steps", []).append({"name": "auto_hdr", "result": {"status": "SKIPPED_ELEVATED", "detail": "HKCU; rerun with --no-elevate --fix-autohdr"}})
            else: os_res = hw.apply_os_optimization(ctx, dry_run=False, include_mpo=args.include_mpo, backup_dir=ctx.profile_dir, fix_autohdr=args.fix_autohdr)
        else: os_res = hw.apply_os_optimization(ctx, dry_run=False, include_mpo=args.include_mpo, backup_dir=ctx.profile_dir, fix_autohdr=args.fix_autohdr)
        _save_res(os_res)
        return os_res if args.os_only else {"os": os_res, "game": _tune_with_runtime(ctx)}
    if want_el and args.elevate and el.can_elevate():
        code, res = el.elevate_os_optimize("audit", profile=ctx.profile, mo2=ctx.mo2, game_root=ctx.game, catalog=ctx.catalogue, include_mpo=args.include_mpo)
        os_res = res if res.get("schema") == "modops.os-optimize.v1" else _elev_err(code, res, hw.audit_os_optimization(ctx, include_mpo=args.include_mpo))
    else: os_res = hw.audit_os_optimization(ctx, include_mpo=args.include_mpo)
    _save_res(os_res)
    return os_res if args.os_only else {"os": os_res, "game": st.optimize_game_audit(ctx)}
def run_health_command(args):
    import modops_audit
    with contextlib.redirect_stdout(sys.stderr) if args.json else contextlib.nullcontext():  # keep --json stdout parseable
        res = modops_audit.run_doctor(Context(args)) if args.command == "doctor" else _run_optimize(args, Context(args))
    osr = res.get("os") or res
    rc = int(args.command == "optimize" and (bool(osr.get("elevation")) or any((s.get("result") or s).get("status") in ("FAILED", "NEEDS_ELEVATION") for s in osr.get("steps") or ())))
    if args.json: return _log_ret(json.dumps(res, ensure_ascii=False, indent=1, default=str), rc)
    return _log_ret("\n".join(modops_audit.doctor_lines(res) if args.command == "doctor" else _optimize_lines(res)), rc)
def go_c1(ctx):
    import modops_c1
    cfg = modops_c1.load_config()
    probe_fg = modops_stability._try(lambda: modops_stability.tune(ctx, dry_run=True, preset=modops_c1._with_fg(cfg["presets"][0], 1)), {})
    fg_cap = bool(probe_fg.get("frame_generation")) and not probe_fg.get("trp")  # TRP owns DLSS-G; pre-present C1 FPS cannot prove TRP swapchain gain
    idle = lambda: modops_stability._try(lambda: modops_stability.await_helpers_exit(("SkyrimSE.exe",), timeout_s=120.0), None, ValueError)  # noqa: E731 (still alive: the launch reports SKYRIM_ALREADY_RUNNING)
    save_c1 = lambda data: write_json(ctx.profile_dir / "modops-c1.json", {
        **data, "card": modops_stability.graphics_card(ctx), "render_dlls": modops_stability._render_dll_hashes(ctx),
    })
    run_c1 = lambda: modops_worldqa.world_qa(ctx, review=False, save_check=False, visual_checks=False, c1=True)
    report = modops_c1.run_ladder(cfg, run=run_c1, apply=lambda preset: _tune_with_runtime(ctx, preset=preset),
                                  save=save_c1, readback=lambda: go_readback(ctx), idle=idle, fg_capable=fg_cap)
    return _log_ret(f"[c1] {report['status']} ({report['reason']}): winner {(report['winner'] or {}).get('name')}, fg_ab {(report['fg_ab'] or {}).get('status')}", report)
def write_state_receipt(ctx, name, report):  # MO2 rewrites unchanged lists: doctor compares this hash before it calls a receipt stale
    import modops_audit
    if callable(fn := getattr(modops_audit, "receipt_state_hash", None)) and (state := fn(ctx.profile_dir.parents[1], ctx.profile_dir.name)): report["state_hash"] = state
    write_json(ctx.profile_dir / name, report)
def go_refcount_report(ctx):
    try: report = modops_refcount.count_refs(ctx.mo2, ctx.profile_dir, (Path(game) / "Data") if (game := getattr(ctx, "game", None)) else None)
    except Exception as exc:
        print(f"[refcount] report unavailable: {type(exc).__name__}: {exc}")
        report = {"schema": "modops.refcount.v1", "status": "FAIL", "spec_count": None, "error": _err(exc)}
    write_state_receipt(ctx, "modops-refcount.json", report)
    return _log_ret(f"[refcount] {report.get('status')}: spec_count {report.get('spec_count')}, total {report.get('total')}", report)
def go_deleted_records_gate(ctx):
    if ctx.dry or not ctx.profile_dir.is_dir(): return None
    try:
        report = modops_deleted_records.run(ctx)
        print(modops_deleted_records.summary(report))
    except Exception as exc:
        report = {"schema": modops_deleted_records.SCHEMA, "status": "UNVERIFIED", "error": _err(exc)}
        write_json(ctx.profile_dir / modops_deleted_records.REPORT, report)
        print(f"[deleted] UNVERIFIED: {report['error']}")
    if _rep(ctx) is not None: ctx._go_report["deleted_records"] = report["status"]
    if report["status"] == "FAIL": raise ModopsError("winning deleted record: " + "; ".join(f"{r['plugin']} {r['form_id']}" for r in report["blocking"][:5]) + " (see modops-deleted-records.json)")
    return report
def pagefile_report():
    if os.name != "nt": return _unverified("NOT_WINDOWS")
    class _Memory(ctypes.Structure):
        _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong), *((k, ctypes.c_ulonglong) for k in ("total_physical", "avail_physical", "total_pagefile", "avail_pagefile", "total_virtual", "avail_virtual", "avail_extended_virtual"))]
    status = _Memory(length=ctypes.sizeof(_Memory))
    try:
        if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)): return _unverified("QUERY_FAILED")
    except (AttributeError, OSError): return _unverified("QUERY_FAILED")
    return {"status": "REPORTED", "commit_limit_gb": round(status.total_pagefile / 2**30, 1), "commit_free_gb": round(status.avail_pagefile / 2**30, 1), "physical_gb": round(status.total_physical / 2**30, 1)}
def post_verify_failed(ctx, why): ctx._go_report.update(post_verify_failure=why, result="POST_VERIFY_FAILED")
LOD_FAILED_STATUSES = ("FAILED", "REJECTED", "PARTIAL_DISABLED")
def lod_grass_failure(lod, grass):
    if isinstance(lod, dict) and (lod.get("status") in LOD_FAILED_STATUSES or (lod.get("status") == "SKIPPED" and lod.get("error"))): return "LOD_" + str(lod.get("status"))
    if isinstance(grass, dict):
        if grass.get("status") == "FAILED" or (grass.get("status") == "ALREADY_TRIED" and grass.get("previous") == "FAILED"): return "GRASS_FAILED"
        if grass.get("status") == "ALREADY_TRIED": return "GRASS_NOT_READY"
        if grass.get("status") == "SKIPPED" and grass.get("error"): return "GRASS_SKIPPED"
    return None
def _lod_order_inputs(ctx, mods=None):
    visible, cache, masters_cache = conflicts.plugin_paths(ctx.mo2, ctx.game, conflicts.ordered_mods(ctx.profile_dir) if mods is None else mods), {}, {}
    def is_master(name):
        item = visible.get(str(name).casefold())
        return conflicts.is_master_plugin(name, item["path"] if item else None, cache)
    def masters_of(name):
        if (key := str(name).casefold()) not in masters_cache:
            item = visible.get(key)
            masters_cache[key] = [str(m) for m in plugin_masters(item["path"])] if item else []
        return masters_cache[key]
    return is_master, [], masters_of
def enable_lod_outputs(ctx, mods, entries):
    key = lambda n: next((b.casefold() for b in autogen.hidden_outputs(autogen.LOD_TOOL_ORDER) if autogen.output_row_matches(n.strip(), b)), n.strip().casefold())  # suffix-less first builds rank as their catalogue rows
    rank, keys, changed = {}, {p.name.casefold(): p.name for m in mods for p in autogen._plugins(_mod(ctx, m))}, False
    for i, n in enumerate(sort_mods(entries)): rank.setdefault(key(n), i)
    pinned = ("modops - conflict patch", "modops - classic mcm globals", *_PATCH_TAIL_PREFIXES)  # override layers kept above every LOD output
    for f, star in ((ctx.profile_dir / "modlist.txt", None), (ctx.profile_dir / "plugins.txt", "*"), (ctx.profile_dir / "loadorder.txt", "")):
        if star is not None and not f.is_file(): continue
        new = list(old := _lines(f) if f.is_file() else [])
        for mod in (mods if star is None else ()):
            if (at := next((i for i, r in enumerate(new) if r[:1] in "+-" and r[1:].strip().casefold() == mod.casefold()), None)) is None: new.insert(next((i for i, r in enumerate(new) if r[:1] in "+-" and not r[1:].strip().casefold().startswith(pinned) and rank.get(key(r[1:]), -1) > rank.get(key(mod), -1)), len(new)), "+" + mod)
            else: new[at] = "+" + new[at][1:]
        if star is not None: new = [star + keys[k] if (k := l.strip().lstrip("*").strip().casefold()) in keys else l for l in new] + [star + n for k, n in keys.items() if k not in {l.strip().lstrip("*").strip().casefold() for l in new}]
        if new != old: write_text(f, "\n".join(new) + "\n")
        changed = changed or new != old
    return changed
def lock_lod_order(ctx):
    text = profile_text(path).casefold() if (path := ctx.profile_dir / "plugins.txt").is_file() else ""
    if not any(name in text for name in modops_lod.LOD_PLUGIN_KEYS): return []
    is_master, tail, masters_of = _lod_order_inputs(ctx)
    if changed := modops_lod.lock_lod_order(ctx.profile_dir, is_master, write_text, tail, masters_of, implicit=implicit_game_plugins(ctx)):
        print("[lod] DynDOLOD.esm/DynDOLOD.esp/Occlusion.esp placed per the DynDOLOD load order rules")
    return changed
def _esl_lookup(ctx):
    where, cache = _index_locations(ctx.mo2, ctx.profile_dir, (Path(game) / "Data") if (game := getattr(ctx, "game", None)) else None), {}
    def is_light(name):
        if (key := str(name).casefold()) not in cache:
            light = False
            if (hit := where.get(key)) is not None:
                if (path := hit[0]).suffix.lower() == ".esl": light = True
                else:
                    with contextlib.suppress(OSError, ValueError):
                        with path.open("rb") as handle: light = bool(read_tes4(handle, path.stat().st_size)["flags"] & 0x200)
            cache[key] = light
        return cache[key]
    return is_light, where
def _wait_mo2_teardown(mo2_pid=None, mo2_start=None, *, timeout=30.0, processes=None, start_fn=None, sleep=time.sleep, monotonic=time.monotonic):
    if os.name != "nt" and processes is None: return []
    from modops_stability import _tasklist_pids, c1_blockers, close_mo2_error_dialogs, running_process_names
    proc_fn, probe_start, deadline = processes or running_process_names, start_fn or process_start, monotonic() + timeout
    def probe():
        try: return c1_blockers(proc_fn)
        except OSError: return ["process_probe_error"]
    while (blockers := probe()) and monotonic() < deadline:
        if processes is None and "modorganizer.exe" in blockers:  # MO2 2.5 secondary-instance error box blocks exit; a sibling MO2 holding the lock shows one too
            for p, st in ([(mo2_pid, mo2_start)] if type(mo2_pid) is int and mo2_pid > 0 and type(mo2_start) is int else []) + [(p, None) for p in _tasklist_pids(("ModOrganizer.exe",))]: close_mo2_error_dialogs(p, mo2_start=st)  # only 錯誤/Error boxes, never the main window
        sleep(0.5)
    if "modorganizer.exe" in blockers and type(mo2_pid) is int and mo2_pid > 0 and type(mo2_start) is int and probe_start(mo2_pid) == mo2_start:
        with contextlib.suppress(OSError, subprocess.SubprocessError): terminate_tree(mo2_pid, timeout=15)
        force_end = monotonic() + 10.0
        while (blockers := probe()) and monotonic() < force_end: sleep(0.5)
    return blockers
def go_ap_cycle(ctx, *, cycle=None, spec=None):
    if (getattr(ctx, "_go_report", None) or {}).get("mode") != "VERIFY" or ctx.dry: return None
    if spec is None: spec = load_json(ctx.catalogue).get("new_game") if ctx.catalogue.is_file() else None
    if not (isinstance(spec, dict) and spec.get("enabled") and spec.get("ap_cycle", True) is not False): return None
    from modops_stability import MENU_SETTLE, MENU_TIMEOUT, _data_loaded, _skyrim_hwnd, display_awake, latest_crash, skyrim_pids, stop_owned_skyrim
    old = _json_dict(evidence_path := ctx.profile_dir / "modops-newgame-e3.json")
    fp, why = modops_rules.decide(ctx, "new_game", old.get("input_fingerprint") if old.get("status") == "PASS" else None, "forced" if getattr(ctx, "force_e3", False) or os.environ.get("MODOPS_FORCE_E3") == "1" else "")
    if not why:
        write_json(evidence_path, {**old, "cached": True})
        return _log_ret("[newgame] E3 CURRENT (input fingerprint unchanged)", old)
    try:
        is_light, where = _esl_lookup(ctx)
        implicit = implicit_game_plugins(ctx)
        active = list(implicit) + [n for n in read_plugin_list(ctx.profile_dir / "plugins.txt", active_only=True) if n.casefold() not in {m.casefold() for m in implicit}]
        if (hit := where.get(modops_newgame.AP_PLUGIN.casefold())) is None: raise modops_newgame.NewGameError(modops_newgame.AP_PLUGIN + " is not installed")
        refs = modops_newgame.resolve_ap_refs(hit[0], active, is_light=is_light)
    except (OSError, ValueError, modops_newgame.NewGameError) as exc:
        return (write_json(evidence_path, (evidence := _unverified(_err(exc)))), _log_ret("[newgame] E3 UNVERIFIED: " + evidence["reason"], evidence))[1]
    active_mo2, live_pid, launched, launch_rec = [None, None], [None], [False], {"launch_attempts": 0, "game_pids": [], "retries": 0}
    def finish_attempt():
        if (info := getattr(ctx, "_last_game_launch", None) or {}).get("mo2_pid") is not None: launched[0] = True
        active_mo2[:], rec = [info.get("mo2_pid"), info.get("mo2_start")], ctx._go_launch_budget.record()
        launch_rec["launch_attempts"] += rec["launch_attempts"]
        launch_rec["game_pids"].extend(p for p in rec["game_pids"] if p not in launch_rec["game_pids"])
        if rec["wer_clones"]: launch_rec.setdefault("wer_clones", []).extend(rec["wer_clones"])
        return info
    def drain_mo2():
        pid, mo2_st = active_mo2
        if blockers := _wait_mo2_teardown(pid, mo2_st, timeout=30.0): print(f"[newgame] warning: MO2/USVFS still running after teardown wait: {', '.join(blockers)}")
        active_mo2[:], launched[0] = [None, None], False
        return blockers
    def do_close(_pid):
        stop_owned_skyrim(set())
        live_pid[0] = None
        if "skyrimse.exe" in drain_mo2():
            stop_owned_skyrim(set())
            drain_mo2()
    def cleanup_stack():
        need = live_pid[0] is not None or launched[0] or active_mo2[0] is not None
        if live_pid[0] is not None:
            live_pid[0] = None
            with contextlib.suppress(Exception): stop_owned_skyrim(set())
        if need: drain_mo2()
    def do_launch():
        do_close(live_pid[0]) if live_pid[0] is not None else drain_mo2()
        for attempt in range(2):
            ctx._go_launch_budget, ctx._last_game_launch, t0 = GameLaunchBudget(), None, time.time()
            try:
                launch(ctx, timeout=int(spec.get("launch_timeout", 180)), keep_open=True, keep_profile_overrides=True)
                info = finish_attempt()
                break
            except BaseException as exc:
                finish_attempt()
                if not (attempt == 0 and isinstance(exc, ModopsError) and str(exc).startswith("[launch] SkyrimSE.exe not observed") and latest_crash(ctx, after=t0) is None): raise
                print("[newgame] MO2 did not spawn SkyrimSE.exe; draining MO2/USVFS and retrying once")
                if drain_mo2(): raise
                launch_rec["retries"] += 1
                time.sleep(3.0)
        _req(info.get("booted") and info.get("game_pids"), "[newgame] game did not boot")
        live_pid[0], dl = (pid := info["game_pids"][0]), time.monotonic() + max(MENU_TIMEOUT, int(spec.get("launch_timeout", 180)))
        while time.monotonic() < dl and pid in skyrim_pids() and not _data_loaded(ctx, t0): time.sleep(2)
        time.sleep(MENU_SETTLE + 18)
        close_ime(pid)
        return pid
    try_or = modops_worldqa._try_or
    def close_ime(pid, wait=1.5, **kw):
        ask = lambda: try_or(lambda: __import__("modops_ime").GameImeGuard(pid).ensure(**kw), None, Exception)
        if not isinstance(r := ask(), dict) or r.get("status") != "IME_CLOSED": (time.sleep(wait), ask())
    def _e3_hook(tag, pid):
        if tag in ("main_menu", "before_chargen", "before_ap_menu", "reload_menu") and os.name == "nt":
            try_or(lambda: ctypes.WinDLL("user32", use_last_error=True).SetCursorPos(0, 0), None, Exception)
        if tag in ("before_chargen", "reload_menu", "after_load"): close_ime(pid, 1.0, retry=True, phase="chargen")
        shot_dir = ctx.profile_dir / "modops-worldqa" / "e3-latest"
        try_or(lambda: (shot_dir.mkdir(parents=True, exist_ok=True), modops_worldqa.capture_window(pid, shot_dir / f"e3-{tag}.png", timeout=3, max_width=modops_worldqa.VISION_MAX_W, max_bytes=modops_worldqa.VISION_MAX_B)), None, Exception)
    verify_budget, saves_dir, ini = ctx._go_launch_budget, modops_newgame.resolve_saves_dir(ctx), Path(ctx.ini)
    try:
        with contextlib.ExitStack() as stack:
            for item in (display_awake(), *(modops_worldqa.ProfileIni(ctx.profile_dir / n, s) for n, s in modops_newgame.ini_overrides().items()), modops_worldqa.ConsoleHistory(ini / "SkyrimConsoleHistory.txt"), modops_worldqa.SessionSaves(ctx, launch_rec)): stack.enter_context(item)
            stack.callback(cleanup_stack)
            extra = {"on_hook": _e3_hook} if cycle is None else {}
            evidence = (cycle or modops_newgame.run_ap_cycle)(
                spec, saves_dir=saves_dir, active=active, refs=refs, launch=do_launch,
                close=do_close, sender=modops_newgame.KeySender(_skyrim_hwnd, closes=lambda: try_or(lambda: (ini / "SKSE/po3_ConsolePlusPlus.log").read_text(encoding="utf-8", errors="replace").count("Saving console history"), 0, OSError)),
                read_skse_log=lambda: (ini / "SKSE/skse64.log").read_text(encoding="utf-8", errors="replace"), **extra)
    finally:
        ctx._go_report["new_game_e3_launch"] = launch_rec
        modops_mcm.note_menus(ctx, ended=True)
        ctx._go_launch_budget = verify_budget
    if (isinstance(evidence, dict) and evidence.get("reason") == "OWNER_SAVES_TOUCHED" and (ss := launch_rec.get("session_saves") or {}).get("restored")
            and not ss.get("lost") and all(n.lower().startswith("autosave") for n in ss["restored"])):
        evidence.update(status="PASS", owner_saves_untouched=True, reason="RESTORED_AUTOSAVES")
    write_json(evidence_path, evidence | ({"input_fingerprint": fp} if fp else {}))
    return _log_ret(f"[newgame] E3 {evidence.get('status')}: see modops-newgame-e3.json", evidence)
def e3_last_step(ctx, outcome, *, cycle=None):
    if outcome != 0 or (getattr(ctx, "_go_report", None) or {}).get("mode") != "VERIFY": return outcome
    if isinstance((evidence := go_ap_cycle(ctx, cycle=cycle)), dict):
        ctx._go_report["new_game_e3"] = evidence.get("status")
        if evidence.get("status") == "FAIL":
            post_verify_failed(ctx, "E3_FAIL")
            return 1
    return outcome
def _registry_runs(): return sorted(((t, e, f"modops.registry-tool.{t}.v1") for t, e in tool_engine.load_tool_registry().items() if e["enabled"] and "run" in e), key=lambda row: [*BUILD_STAGES, row[0]].index(row[0]))
def _registry_outputs(ctx): return [n for _, e, schema in _registry_runs() if _owned_receipt(ctx.mo2 / "mods" / (n := e["run"]["output_mod"]), ".modops-generate.json", schema, n)]
def fetch_tool(ctx, pid, src):
    url, dest = src.get("url") or f"https://github.com/{src['repo']}/releases/download/{src['tag']}/{src['asset']}", ctx.tools / pid / src["sha256"][:12]
    archive = download_verified(url, ctx.tools / "downloads" / f"{dest.name}-{Path(urllib.parse.urlsplit(url).path).name}", src["sha256"])
    if pid != "7zip": extract(archive, dest, ctx.seven_zip or (None if archive.suffix.lower() == ".zip" else ensure_7zip(ctx)))
    else:  # Windows' own tar opens the installer: no 7-Zip is needed to get 7-Zip
        dest.mkdir(parents=True, exist_ok=True)
        _req(not subprocess.run([str(Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "tar.exe"), "-xf", str(archive), "-C", str(dest)], timeout=120, creationflags=NO_WINDOW).returncode, "7-Zip could not be unpacked; install it from www.7-zip.org and set MODOPS_7Z")
    return dest
def ensure_registry_tool(ctx, tid, entry=None):
    src, pid = (entry := entry or toolpins.REGISTRY[tid])["source"], tid if tid in toolpins.TOOL_PINS else entry.get("manifest", tid)
    find = lambda: next((p for p in sorted((ctx.tools / pid).rglob(entry["exe"])) if toolpins.matches(pid, p)), None)
    if (exe := pinned_override(pid) or find()) is None:
        _req("sha256" in src, f"{entry['label']}: no pinned automatic download (Nexus stays an owner click); put the pinned {entry['exe']} under {ctx.tools / pid}")
        exe = pinned_tool(pid, (dest := fetch_tool(ctx, pid, src)) and find() or dest / entry["exe"])
    return with_dotnet(ctx, require_tool_dotnet, pid, exe) and exe
def run_registry_tools(ctx, entries, touched=False):
    for tid, entry, schema in (_registry_runs() if not ctx.dry and ctx.profile_dir.is_dir() else ()):
        label, output, cache = entry["label"], ctx.mo2 / "mods" / (name := simple_name((run := entry["run"])["output_mod"])), {}
        _, receipt, exe = recover_interrupted_output(output), _owned_receipt(output, ".modops-generate.json", schema, name, strict=True), ensure_registry_tool(ctx, tid, entry)
        argv = tool_engine.render_tool_argv(entry, output=(fresh := output.with_name(name + ".modops-new")), data=ctx.game / "Data", profile=ctx.profile_dir)
        dirs = "|".join(sorted({re.escape(d.split("/")[0].casefold()) for d in entry.get("dag", {}).get("input_dirs", ())}))
        rule = {"types": ["*"], "files": f"({dirs})/" if dirs else ".", "bsa": True, "ignore": [name, *modops_rules.RULES["pgpatcher"]["ignore"][1:]]}
        fingerprint, why = modops_rules.decide(ctx, label, receipt.get("fingerprint"), "" if receipt.get("output_sha256") == folder_digest(output) else "output files changed", rule=rule, exe=sha256(exe), argv=argv, run=[run, schema])
        if not why: continue
        state = {"schema": schema, "mod": name, "fingerprint": fingerprint}
        try:
            with aside_owner(output):
                if had := output.is_dir(): output.rename(output.with_name(name + ".modops-prev"))
                for folder in (fresh, *[output] * had): folder.mkdir()  # the enabled mod stays listed, but empty
                run_mo2_generator(ctx, exe, argv, label, timeout=run.get("timeout", 1200))
                _req(any([safe_target(fresh, p.relative_to(fresh).as_posix(), case_cache=cache).is_file() for p in fresh.rglob("*")]) and all((fresh / r).is_file() for r in run.get("require", ())), f"{label} finished without its output files")
                write_json(fresh / ".modops-generate.json", {**state, "output_sha256": folder_digest(fresh)})
                if had: _rmtree(output)
                fresh.rename(output)
        finally: recover_interrupted_output(output)  # after a failure: restores the previous output
        touched = (write_profile(ctx, entries, keep_plugin_order=True), True)[1]  # a later tool needs this output
    return touched
def generate(ctx: Context, entries):
    ordered_mods = read_modlist_lines(ctx.profile_dir)
    touched = bool((stale_overwrite := modops_overwrite.quarantine(ctx, entries, dry_run=ctx.dry))["moved"] or stale_overwrite["deleted"] or stale_overwrite["adopted"])
    if needs_pandora(entries):
        output = _mod(ctx, "Pandora Output")
        output.mkdir(parents=True, exist_ok=True)
        state = output / ".modops-generate.json"
        if stale_overwrite["regenerate"]: print("[generate] stale overwrite behavior files moved; regenerating Pandora")
        import modops_pandora
        patch_spec, enabled_names = load_json(ctx.catalogue).get("pandora_patches", {}) if ctx.catalogue.is_file() else {}, [l[1:] for l in ordered_mods if l.startswith("+")]
        plan = modops_pandora.prepare_active_mods(output, _mod(ctx), enabled_names, {p.casefold() for p in active_plugins_list(ctx.profile_dir)}, patch_spec, dry=ctx.dry)
        previous, mods_dir = load_json(state) if state.is_file() else {}, _mod(ctx)
        store = ctx.mo2 / "modops" / "pandora-originals"
        def in_place_guard(fn, *a, **k):
            try: return fn(*a, **k)
            except (modops_pandora.PandoraInPlaceError, OSError) as exc: raise ModopsError("PANDORA_IN_PLACE " + str(exc)) from exc
        moved_pre = [] if ctx.dry else in_place_guard(modops_pandora.put_originals_back, mods_dir, output, store)  # left by a killed run
        pandora_inputs, why = modops_rules.decide(ctx, "pandora", previous.get("input_fingerprint"), "stale overwrite behavior files moved" if stale_overwrite["regenerate"] else "" if previous.get("output_sha256") == folder_digest(output) else "output files changed", active=plan["active"])
        if not why: print("[generate] Pandora output already current")
        else:
            print("[generate] Pandora active patches: " + ", ".join(plan["active"]))
            spec_errors, unchecked = modops_pandora.check_spec(plan, patch_spec)
            _req(not spec_errors, "PANDORA_SPEC_INVALID " + "; ".join(spec_errors))
            if unchecked: print("[generate] Pandora patches without a verify rule: " + ", ".join(unchecked))
            exe, _ = ctx.pandora or with_dotnet(ctx, ensure_pandora, ctx), in_place_guard(modops_pandora.keep_originals, mods_dir, enabled_names, store)
            state.unlink(missing_ok=True)
            gen_error = None
            try: run_mo2_generator(ctx, exe, ["--auto_run", "--auto_close", "-o", str(output)], "Pandora")
            except BaseException as exc:
                gen_error = exc
                raise
            finally:
                try: in_place = in_place_guard(modops_pandora.put_originals_back, mods_dir, output, store)
                except ModopsError:
                    if gen_error is not None: print(f"[generate] Pandora run failed first: {gen_error}")
                    raise
            if adopted := modops_pandora.adopt_overwrite_outputs(ctx.mo2 / "overwrite", output): print(f"[generate] Pandora VFS outputs moved from overwrite: {len(adopted)} file(s)")
            try: modops_pandora.verify_output(output, plan, patch_spec)
            except modops_pandora.PandoraPatchMissing as exc: raise ModopsError(str(exc)) from exc
            write_json(state, {"input_fingerprint": pandora_inputs, "active_patches": plan["active"], "output_sha256": folder_digest(output), "in_place_moved": list(moved_pre) + list(in_place)})
            touched = True
    else: print("[generate] no Pandora target; skip")
    build_spec = load_json(ctx.catalogue).get("build_pipeline", {}) if ctx.catalogue.is_file() else {}
    if isinstance(build_spec, dict) and isinstance(build_spec.get("bodyslide"), dict) and build_spec["bodyslide"].get("enabled"):
        try: body = modops_build_pipeline.run_bodyslide(ctx, build_spec["bodyslide"], execute=True, publish=True)
        except ValueError as exc:
            if not build_spec["bodyslide"].get("merge_missing"): raise
            body = _unverified(str(exc))
        ctx._bodyslide_status = body.get("status")
        if ctx._bodyslide_status in ("FAILED", "UNVERIFIED", "UNOWNED_OR_TAMPERED_OUTPUT"): _fail_tool(ctx, "bodyslide")
        record_tool(ctx, "BodySlide", "CURRENT" if body.get("status") == "CURRENT" else "RAN", body.get("reason", ""))
        print(f"[generate] BodySlide {body['status']}: {body.get('mesh_count', 0)} meshes" + (f"; {body['added_count']} added" if "added_count" in body else "") + (f" ({body['reason']})" if body.get("reason") else ""))
        touched = touched or body["status"] == "GENERATED"
    if (himbo_report := run_himbo_early(ctx)) is not None:
        h_st = himbo_report.get("status")
        if h_st in ("FAILED", "UNVERIFIED", "UNOWNED_OR_TAMPERED_OUTPUT"):
            ctx._bodyslide_status = h_st
            _fail_tool(ctx, "bodyslide")
        elif h_st == "GENERATED" and getattr(ctx, "_bodyslide_status", None) == "CURRENT": ctx._bodyslide_status = "GENERATED"
        record_tool(ctx, "HIMBO", "CURRENT" if h_st == "CURRENT" else "RAN", himbo_report.get("reason", ""))
        print(f"[generate] HIMBO {h_st}" + (f" ({himbo_report['reason']})" if himbo_report.get("reason") else ""))
        touched = touched or h_st == "GENERATED"
    if early := run_autogen(ctx, entries, himbo_report=himbo_report) or getattr(ctx, "_bodyslide_status", None) == "GENERATED":
        write_profile(ctx, entries, keep_plugin_order=True)  # PGPatcher reads the new face and body meshes
        touched = False
    body_inputs = body_receipt_fingerprints(ctx, load_json(ctx.catalogue)) if ctx.catalogue.is_file() else {}
    if any("pgpatcher output" in e["name"].casefold() for e in entries if e.get("enabled", True)):
        output = _mod(ctx, "PGPatcher Output")
        for action in ([] if _dry(ctx) else recover_interrupted_output(output)): print("[recover] " + action)
        state, exe, pg_tools = output / ".modops-generate.json", find_pgpatcher(ctx), [(e["name"], e.get("version"), e.get("tag")) for e in entries if "pgpatcher" in e["name"].casefold() and e.get("kind") != "generated"]
        receipt = load_json(state) if state.is_file() else {}
        if (texture_rerun := (purple_signature := pgpatcher_purple_signature(ctx.profile_dir)) is not None and receipt.get("texture_purple_sha256") != purple_signature): print("[generate] PGPatcher output rows still point to missing textures; re-running PGPatcher once")
        if exe is not None and not _dry(ctx): carry_pgpatcher_settings(ctx, exe)
        pg_cfg = (exe.parent / "cfg" / "settings.json") if exe else None
        settings_hash = sha256(pg_cfg) if pg_cfg and pg_cfg.is_file() else (receipt.get("settings_sha256") if exe is None else None)
        pg_payload = {"versions": pg_tools, "exe_sha256": (exe_hash := sha256(exe) if exe else receipt.get("exe_sha256")), **({"settings_sha256": settings_hash} if settings_hash else {})}
        active = {p.casefold() for p in active_plugins_list(ctx.profile_dir)} | {m.casefold() for m in BASE_MASTERS}
        pg_plugins = sorted(p for p in output.glob("*") if p.is_file() and p.suffix.casefold() in _PLUGIN_EXTS) if output.is_dir() else []
        bad = ("no receipt" if not (exe_hash and state.is_file() and receipt.get("lod_hidden")) else "PGPatcher.esp missing" if not (output / "PGPatcher.esp").is_file()
               else "a master of its plugin is inactive" if not all(m.casefold() in active or m.casefold().startswith("cc") for plug in pg_plugins for m in plugin_masters(plug))
               else "" if exe is None else "purple texture rows re-run" if texture_rerun else "" if receipt.get("output_sha256") == folder_digest(output, _PLUGIN_EXTS) else "output files changed")
        pg_inputs, why = modops_rules.decide(ctx, "pgpatcher", receipt.get("input_fingerprint"), bad, **pg_payload)
        if not why:
            print("[generate] retaining current PGPatcher output; executable not configured" if exe is None else "[generate] PGPatcher output already current")
            if receipt.get("body_inputs") != body_inputs: write_json(state, {**receipt, "body_inputs": body_inputs})  # rebuilt body meshes came out identical
        else:
            _req(exe is not None, "PGPatcher output is not current: install PGPatcher or set MODOPS_PGPATCHER_EXE")
            previous = output.with_name(output.name + ".modops-prev")
            with aside_owner(output):
                if had_output := output.is_dir(): output.rename(previous)
                output.mkdir(parents=True, exist_ok=True)
                try:
                    with lod_outputs_disabled(ctx): run_mo2_generator(ctx, exe, ["--autostart"], "PGPatcher", done_file=output / "PGPatcher.esp")
                    _req((output / "PGPatcher.esp").is_file(), "PGPatcher finished without PGPatcher.esp; it likely stopped on an error dialog")
                    if pruned := _prune_pgpatcher_purple(ctx, output, entries): print(f"[generate] pruned {pruned} PGPatcher Output mesh(es) with missing diffuse textures")
                    if pg_cfg and pg_cfg.is_file() and (post_hash := sha256(pg_cfg)) != settings_hash:
                        settings_hash = post_hash
                        pg_inputs, _ = modops_rules.decide(ctx, "pgpatcher", None, "", start="", **{**pg_payload, "settings_sha256": settings_hash})
                    write_json(state, {"generator": "PGPatcher", "input_fingerprint": pg_inputs, "exe_sha256": exe_hash, **({"settings_sha256": settings_hash} if settings_hash else {}), "body_inputs": body_inputs, "output_sha256": folder_digest(output, _PLUGIN_EXTS), "lod_hidden": True, "texture_purple_sha256": purple_signature})
                except Exception:
                    shutil.rmtree(output)
                    if had_output: previous.rename(output)
                    raise
                if had_output:
                    keep_file_times(output, previous)
                    shutil.rmtree(previous)
            touched = True
    if missing_prebuilt := [e["name"] for e in entries if e.get("kind") == "generated" and not any(x in e["name"].casefold() for x in ("pandora", "pgpatcher", "leveled list merge", "conflict patch", "classic mcm")) and not (_mod(ctx, e["name"])).is_dir()]:
        print("[generate] prebuilt external outputs not present: " + ", ".join(missing_prebuilt))
    if run_registry_tools(ctx, entries): touched = True
    advise_owner_run(ctx, entries)
    if touched: write_profile(ctx, entries, keep_plugin_order=True)
    return bool(touched or early)
def _prune_pgpatcher_purple(ctx, output, entries):
    if _dry(ctx) or not (output / "meshes").is_dir(): return 0
    mt, vfs = __import__("modops_textures"), __import__("modops_vfs_engine")
    rep = mt.texture_qa(ctx, entries, changed_mods=(output.name,))
    if mt.purple_gate(rep)["status"] != "FAIL": return 0
    pg_esps = [p for p in output.glob("*") if p.is_file() and p.suffix.casefold() in _PLUGIN_EXTS]
    esp_refs = vfs.named_models(pg_esps) if pg_esps else set()
    if esp_refs is None: return 0
    root, tags, cands = output.resolve(), {output.name.casefold(), output.resolve().name.casefold()}, []
    for row in rep.get("rows") or ():
        if isinstance(row, dict) and row.get("severity") == "PURPLE" and str(row.get("mod", "")).casefold() in tags and (rel := str(row.get("mesh", ""))) and not Path(rel).is_absolute():
            raw_p = output / rel
            if not raw_p.is_symlink() and (tgt := raw_p.resolve()) != root and tgt.is_relative_to(root) and tgt.suffix.casefold() == ".nif" and tgt.is_file() and vfs._model_key(rel) not in esp_refs:
                cands.append(tgt)
    if len(cands) > 100: return 0
    for tgt in cands: tgt.unlink()
    return len(cands)
def localize(ctx: Context, entries):
    if _en(ctx): return _log_ret("[localize] en: CHT overlays and fonts skipped", None)
    try:
        if ensure_fonts(ctx, snapshot, write_json): write_profile(ctx, entries, keep_plugin_order=True)
    except (OSError, ValueError) as exc: raise ModopsError(f"CHT font provisioning failed: {exc}") from exc
    for source in (p for p in _mod(ctx).glob("*/SKSE/Plugins/TheosRenderPipeline/Lang/zh-CN.ini") if not p.with_name("zh-TW.ini").exists()):
        with contextlib.suppress(OSError, ValueError): write_text(source.with_name("zh-TW.ini"), "\ufeff" + __import__("modops_s2twp").convert(source.read_text(encoding="utf-8-sig")))
    chosen = [e for e in entries if e.get("kind") == "translation"]
    print(f"[localize] {len(missing)} owner-supplied zh-TW overlays absent (not fabricated)" if (missing := [e["name"] for e in chosen if not (_mod(ctx, e["name"])).is_dir()]) else f"[localize] {len(chosen)} zh-TW overlays included in MO2 profile")
    for e in chosen:
        for row in e.get("localization_files", []):
            source, destination = Path(row["source"]), safe_target(_mod(ctx, e["name"]), row["destination"])
            _req(source.is_file(), "missing localization file: " + str(source))
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, destination)
    return len(chosen) - len(missing)
def newest_crash(ctx: Context):
    roots = ([Path(os.environ["MODOPS_CRASH_DIR"])] if os.environ.get("MODOPS_CRASH_DIR") else []) + [ctx.ini / "SKSE", ctx.mo2 / "overwrite" / "SKSE"]
    if not (matches := [p for root in roots if root.is_dir() for p in root.rglob("crash-*.log")]): return "no crash log found"
    lines = (latest := max(matches, key=lambda p: p.stat().st_mtime)).read_text(encoding="utf-8", errors="replace").splitlines()
    suspect = next((l.strip()[:220] for l in lines[:220] if re.search(r"(?i)\.dll|\.exe", l) and not re.search(r"(?i)ntdll\.dll|kernel32\.dll|skyrimse\.exe", l)), None)
    return f"{latest}: {suspect or (lines[0][:150] if lines else 'empty')}"
def skyrim_running():
    if os.name != "nt": return False
    return any(exe.casefold() == "skyrimse.exe" for _, exe in modops_stability._toolhelp_processes(strict=True).values())
def launch(ctx: Context, timeout=180, keep_open=False, *, keep_profile_overrides=False):
    from modops_stability import ManagedSkyrimProcess, mo2_dialog_guard, skyrim_dll_dialog, skyrim_pids, stop_owned_skyrim
    info = ctx._last_game_launch = {"booted": False, "game_closed": False, "ime": {"status": "IME_UNVERIFIED", "error": "NOT_RUN"}, "focus_incidents": [], "game_pids": []}
    if not keep_profile_overrides: modops_worldqa.restore_stale_overrides(ctx.profile_dir)
    info["qa_safety"] = modops_worldqa.prepare_plain_launch_qa(ctx)
    for _ in range(15):
        if not (skyrim_running() or skyrim_pids()): break
        time.sleep(2)
    else: raise ModopsError("[launch] SkyrimSE.exe already running; refusing second launch")
    game_save_backup(ctx)
    print("[launch] " + subprocess.list2cmdline((cmd := [str(ctx.mo2 / "ModOrganizer.exe"), "-p", ctx.profile, "moshortcut://:SKSE"])))
    managed = require_desktop_lease("modops_launch") is not None
    game_launch_claim(ctx)
    mo2 = subprocess.Popen(cmd, cwd=ctx.mo2, env=game_launch_env())
    (dialog_guard := contextlib.ExitStack()).enter_context(mo2_dialog_guard(mo2))  # closes a secondary-IPC 錯誤 box within 250 ms
    info["mo2_pid"], info["mo2_start"], owned_game = mo2.pid, process_start(mo2.pid), None
    try:
        if managed: owned_game = ManagedSkyrimProcess(mo2, ctx.game)
        deadline, started = time.monotonic() + timeout, set()
        while time.monotonic() < deadline:
            require_desktop_lease("modops_wait_for_game")
            current = skyrim_pids()
            if owned_game is not None and current:
                owned_game.observe(current)
                if current != {owned_game.pid}:
                    info["recovery_required_pids"] = sorted(current - {owned_game.pid})
                    raise ModopsError("[launch] Skyrim process ownership is unverified")
            game_pid_observed(ctx, current)
            if started := current: break
            time.sleep(0.25 if managed else 2)
        _req(started, "[launch] SkyrimSE.exe not observed; crash: " + newest_crash(ctx))
        _req(len(started) == 1, "[launch] expected exactly one new Skyrim PID")
        info["game_pids"] = [(pid := next(iter(started)))]
        if owned_game is not None: info["owned_game_pids"] = [pid]
        boot_deadline = time.monotonic() + 60
        while time.monotonic() < boot_deadline:
            _req(not (dialog := skyrim_dll_dialog()), f"[launch] DLL dialog: {dialog}")
            game_pid_observed(ctx, (current := skyrim_pids()))
            _req(current & started, "[launch] SkyrimSE.exe exited during 60 s boot check: " + newest_crash(ctx))
            require_desktop_lease("modops_boot_observe")
            time.sleep(2)
        require_desktop_lease("modops_boot_complete")
        info["booted"] = True
        print("[launch] BOOTED")
        if not keep_open:
            stop_owned_skyrim(set()) if owned_game is None else owned_game.stop()
            if getattr(ctx, "_go_launch_budget", None) is not None:
                info["game_closed"] = not skyrim_pids()
                _req(info["game_closed"], "[launch] Skyrim did not close after boot check")
            try: mo2.wait(timeout=30)
            except subprocess.TimeoutExpired: mo2.terminate()
            print("[launch] game closed after the boot check")
        return True
    except BaseException:
        if getattr(ctx, "_go_launch_budget", None) is not None:
            with contextlib.suppress(Exception): owned_game.stop() if owned_game is not None else ((not managed) and stop_owned_skyrim(set()))
            if mo2.poll() is None:
                for fn in ((lambda: terminate_tree(mo2.pid, timeout=15)) if type(mo2.pid) is int and mo2.pid > 0 else (lambda: None), lambda: mo2.poll() is None and mo2.kill(), lambda: mo2.wait(timeout=10)):
                    with contextlib.suppress(OSError, subprocess.SubprocessError): fn()
            if mo2.poll() is not None: info["mo2_start"] = None
        raise
    finally:
        dialog_guard.close()
        if owned_game is not None: owned_game.close()
def installed_versions(ctx: Context, entries): return {e["name"]: (installed_meta(ctx, e).get("version") or e.get("version", "")) for e in entries}
def _upload_epoch(f): return int(v) if str(v := f.get("uploaded_timestamp") or f.get("date") or "").isdigit() else 0
def detect_updates(ctx: Context, entries, *, nexus_lookup=None, github_lookup=None):
    import modops_nexus_api
    entries = [{**e, **meta_ids(_mod(ctx, e["name"]))} if e.get("kind") == "local" and not e.get("modid") else e for e in entries]
    rows, trows, versions, tools = [], [], installed_versions(ctx, entries), tool_engine.tool_registry_status(ctx)
    sides = lambda e: ("github",) * (e.get("kind") == "github" and bool(e.get("repo"))) + ("nexus",) * bool(e.get("modid") and (e.get("kind") in ("nexus", "local") or e.get("kind") == "github" and e.get("preferred_source") == "non_nexus_preferred"))
    refs = lambda side, key: [t["ref"] for t in tools if t["source"] == side] + [e[key] for e in entries if side in sides(e)]  # tools first: they survive a mid-scan 429
    nexus_lookup, github_lookup = modops_nexus_api.update_lookups(ctx, refs("nexus", "modid"), refs("github", "repo"), files=nexus_lookup or nexus_files, latest=github_lookup or github_latest, query=None if nexus_lookup else nexus_query)
    for t in tools:
        kind, ref, installed = t["source"], t["ref"], t["version"] or next((versions[e["name"]] for e in entries if e.get("repo") == t["ref"]), "unknown")
        trows.append(row := {"name": t["label"], "source": "tool", "repo": ref if kind == "github" else f"{kind}/{ref or t['id']}", "installed": installed, "available": "unknown"})
        try:
            latest = github_lookup(ref) if kind == "github" else max((str(f.get("version")) for f in nexus_lookup(ref) if str(f.get("category")).casefold() in ("main", "1")), key=version_key) if kind == "nexus" else "unknown"
            row.update(available=latest, update=" " not in installed and version_newer(latest, installed))
        except (ModopsError, KeyError, TypeError, ValueError): pass
    dark, mid_counts = {}, {}
    all_cat = (load_json(ctx.catalogue).get("entries") or ()) if getattr(ctx, "catalogue", None) and ctx.catalogue.is_file() else entries
    for e in all_cat:
        if e.get("modid"): mid_counts[int(e["modid"])] = mid_counts.get(int(e["modid"]), 0) + 1
    for e in entries:
        found = []
        for side in sides(e):
            try:
                if side == "nexus":
                    own_fid = installed_meta(ctx, e).get("fileid") or e.get("fileid")
                    candidates = nexus_lookup(int(e["modid"]))
                    current = versions[e["name"]] or next((str(f.get("version") or "") for f in candidates if str(f.get("fileId")) == str(own_fid) and f.get("version")), "")
                    if (ts := next((_upload_epoch(f) for f in candidates if str(f.get("fileId")) == str(e.get("fileid"))), 0)): e["file_date_epoch"] = ts
                    vt = next((k for k, v in (e.get("variants") or {}).items() if _variant_fileid(v) == own_fid), None) if isinstance(e.get("variants"), dict) else None
                    probe = dict(e, _shared_modid=mid_counts.get(int(e["modid"]), 0) > 1, **({"file_name": re.sub(r"(?i)\b[1248]k\b", str(vt), str(e.get("file_name") or ""))} if vt and e.get("file_name") else {}))
                    if options := modops_nexus_api.newer_files(probe, candidates, current, own_fid):
                        best = max(options, key=lambda x: version_key(x.get("version")))
                        found.append({"name": e["name"], "source": "nexus", "installed": current, "available": best["version"], "modid": e["modid"], "fileid": int(best["fileId"]), "old_fileid": own_fid, "entry": e, "file_name": str(best.get("name") or ""), "file_version": str(best.get("version") or ""), "file_date_epoch": _upload_epoch(best) or None, "size_bytes": best.get("sizeInBytes")})
                elif version_newer((latest := github_lookup(e["repo"])), versions[e["name"]]): found.append({"name": e["name"], "source": "github", "installed": versions[e["name"]], "available": latest, "tag": latest, "entry": e})
            except (ModopsError, KeyError, TypeError, ValueError) as exc: dark[e["name"]] = type(exc).__name__
        if found: rows.append(found[-1] if len(found) == 2 and version_newer(found[1]["available"], found[0]["available"]) else found[0])
    if dark: print(f"[update] {len(dark)} entries: metadata unavailable ({', '.join(sorted(set(dark.values())))}): {', '.join([*dark][:5])}")
    return rows + trows
def initialize_go_profile_marker(ctx: Context):
    if ctx.dry: return
    marker, ownership = ctx.profile_dir / ".modops-minimal-profile.json", {"schema": "modops.minimal-profile.v1", "profile": ctx.profile}
    if recover_interrupted_profile(ctx.profile_dir): print(f"[recover] {ctx.profile}: interrupted restore repaired")
    try: ctx.profile_dir.mkdir(parents=True, exist_ok=False)
    except FileExistsError:
        if not _plain_dir(ctx.profile_dir) or marker.exists() or marker.is_symlink(): return
        leftovers = list(ctx.profile_dir.iterdir())
        if leftovers and all(
            re.fullmatch(r"modops-(?:requirements(?:-cache)?|hardware-report)\.json|os-optimize-backup-[^/\\]+\.json", p.name)
            and p.is_file() and not p.is_symlink() for p in leftovers):
            write_json(marker, ownership, durable=True)
            print(f"[profile] adopted aborted go leftovers in {ctx.profile}")
        return
    write_json(marker, ownership, durable=True)
def require_owned_profile(ctx: Context):
    marker, owned = ctx.profile_dir / ".modops-minimal-profile.json", {"schema": "modops.minimal-profile.v1", "profile": ctx.profile}
    try: held = load_json(marker) if marker.is_file() else None
    except ValueError:  # zeroed by a power cut: our own files beside it still prove the owner
        held = owned if any(ctx.profile_dir.glob("modops-*.json")) or any("# Generated by Dragon Break Workshop" in _lines(p) for p in ctx.profile_dir.glob("modlist.txt")) else None
        if held and not ctx.dry: write_json(marker, owned, durable=True)
    if ctx.profile_dir.exists(): _req(held == owned, "existing MO2 profile is not a minimal-owned profile; choose a new --profile")
    if not ctx.dry: modops_worldqa.restore_stale_overrides(ctx.profile_dir)
def patch_entries(ctx: Context, installed):
    _req(isinstance((rules := load_json(ctx.catalogue).get("patches", [])), list), "catalogue patches must be a list")
    installed_set, chosen, skipped = {str(n).casefold() for n in installed}, [], []
    for i, rule in enumerate(rules):
        _req(isinstance(rule, dict), "patch entry must be an object")
        requires = rule.get("requires-all", rule.get("requires_all"))
        _req(isinstance(requires, list) and len(requires) >= 2 and all(isinstance(x, str) and x for x in requires), f"patch rule {i}: requires-all must name two or more mods")
        _req(isinstance((patch := rule.get("patch", rule.get("source"))), dict), f"patch rule {i}: missing patch archive source")
        (row := dict(patch, name=simple_name(patch.get("name")), kind=patch.get("kind", patch.get("source")))).setdefault("enabled", True)
        row.setdefault("priority", 99999 + i)
        follows = row.get("after", [])
        _req(isinstance(follows, list) and all(isinstance(x, str) for x in follows), f"{row['name']}: patch after must be an array of mod names")
        row["after"] = list(dict.fromkeys([*requires, *follows]))
        row.setdefault("plugins", [])
        _req(row["kind"] in REMOTE_KINDS, f"{row['name']}: patch needs Nexus, GitHub or verified HTTPS archive")
        _req(row["kind"] not in ("https", "direct") or row.get("sha256"), f"{row['name']}: missing pinned patch SHA256")
        chosen.append(row) if {x.casefold() for x in requires} <= installed_set else skipped.append({"name": row["name"], "requires_all": requires, "reason": "PREREQUISITE_MISSING"})
    _req(len({p["name"].casefold() for p in chosen}) == len(chosen), "duplicate selected patch names")
    return chosen, skipped
def build_identity():
    def ask(*cmd):
        with contextlib.suppress(OSError, subprocess.SubprocessError):
            done = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=20, check=False, creationflags=NO_WINDOW)
            return done.stdout.strip() if done.returncode == 0 else None
    git = functools.partial(ask, "git", "-C", str(ROOT))
    if (head := git("rev-parse", "HEAD")) is None: return f"commit {ask(str(ROOT / 'DragonBreak.exe'), '--version') or 'unknown'} (installed program)"
    return f"commit {head}{' dirty' if git('status', '--porcelain', '--untracked-files=no') else ' clean'}"
def xedit_executable(ctx: Context):
    if explicit := pinned_override("xedit"): return explicit
    candidates = [ctx.tools / "xEdit" / "SSEEdit.exe", ctx.mo2 / "tools" / "SSEEdit.exe"]
    for base in (ctx.tools, ctx.mo2 / "tools"):
        for folder in sorted(base.glob("xEdit*"), reverse=True): candidates += [folder / "SSEEdit64.exe", folder / "SSEEdit.exe"]
    present = [p for p in candidates if p.is_file()]
    return next((p for p in present if toolpins.matches("xedit", p)), None) or (pinned_tool("xedit", present[0]) if present else None)
def run_quick_auto_clean(ctx: Context, dirty, active, *, allowlist=None):
    allowed, paths, exe, outcome = qac_allowlist() if allowlist is None else {str(p).casefold() for p in allowlist}, plugin_paths(ctx.mo2, ctx.game, active), xedit_executable(ctx), []
    skipped = lambda reason, **kw: outcome.append({"plugin": plugin, "status": "SKIP", "reason": reason, **kw})
    for plugin in dirty:
        _req(isinstance(plugin, str) and plugin.lower().endswith(_PLUGIN_EXTS), "dirty_plugins must name ESP/ESM/ESL files")
        key, target = plugin.casefold(), paths.get(plugin.casefold())
        if key not in allowed: skipped("NOT_ALLOWLISTED")
        elif not target or not target["provider"]: skipped("NOT_AN_INSTALLED_MO2_PLUGIN")
        elif not isinstance(receipt := read_json_or(receipt_path := _mod(ctx, target["provider"], ".modops-install.json")), dict): skipped("NO_INSTALL_RECEIPT")
        else:
            before = sha256(target["path"])
            if (record := as_dict((cleaned := as_dict(receipt.get("quick_auto_clean"))).get(key))) and record.get("after_sha256") == before: outcome.append({"plugin": plugin, "status": "CURRENT", "sha256": before})
            elif isinstance(record, dict) and record.get("output") == "OUTPUT_IN_OVERWRITE" and record.get("before_sha256") == before: skipped("OUTPUT_IN_OVERWRITE", sha256=before)
            elif exe is None: skipped("XEDIT_NOT_INSTALLED")
            elif ctx.game is None or not (ctx.ini / "Skyrim.ini").is_file(): skipped("GAME_DATA_OR_INI_NOT_CONFIGURED")
            else:
                run_mo2_generator(ctx, exe, ["-qac", "-autoexit", "-autoload", "-D:" + str(ctx.game / "Data"), "-I:" + str(ctx.ini / "Skyrim.ini"), plugin], "xEdit Quick Auto Clean")
                if (overwrite := ctx.mo2 / "overwrite" / target["name"]).is_file():
                    write_json(receipt_path, dict(receipt, quick_auto_clean={**cleaned, key: (record := {"before_sha256": before, "after_sha256": None, "output": "OUTPUT_IN_OVERWRITE", "overwrite_sha256": sha256(overwrite), "cleaned_at": now()})}))
                    outcome.append({"plugin": plugin, "status": "UNVERIFIED", "reason": "OUTPUT_IN_OVERWRITE", **record})
                else:
                    write_json(receipt_path, dict(receipt, quick_auto_clean={**cleaned, key: (record := {"before_sha256": before, "after_sha256": (after := sha256(target["path"])), "changed": before != after, "cleaned_at": now()})}))
                    outcome.append({"plugin": plugin, "status": "RAN", **record})
    return outcome
CLEAN_MASTERS_MOD = "ModOps - Cleaned Vanilla Masters"
CLEAN_MASTERS_RECEIPT = ".modops-clean-masters.json"
def clean_masters_owned(folder: Path) -> bool: return folder.is_dir() and not folder.is_symlink() and (folder / CLEAN_MASTERS_RECEIPT).is_file()
def clean_official_masters(ctx: Context):
    mod, receipt_path = _mod(ctx, CLEAN_MASTERS_MOD), _mod(ctx, CLEAN_MASTERS_MOD, CLEAN_MASTERS_RECEIPT)
    _req(not mod.exists() or clean_masters_owned(mod), f"{CLEAN_MASTERS_MOD}: refusing to use a non-owned folder")
    masters = as_dict((receipt := _json_dict(receipt_path)).get("masters"))
    exe, outcome, enabled = xedit_executable(ctx), [], False
    skipped = lambda reason, **kw: outcome.append({"plugin": plugin, "status": "SKIP", "reason": reason, **kw})
    for plugin in OFFICIAL_CLEAN_MASTERS:
        if (source := ctx.game / "Data" / plugin if ctx.game else None) is None or not source.is_file():
            skipped("NOT_IN_GAME_DATA")
            continue
        before, copy, record = sha256(source), mod / plugin, masters.get(plugin.casefold())
        if isinstance(record, dict) and record.get("source_sha256") == before and copy.is_file() and sha256(copy) == record.get("cleaned_sha256"): outcome.append({"plugin": plugin, "status": "CURRENT", "sha256": before})
        elif exe is None: skipped("XEDIT_NOT_INSTALLED")
        elif not (ctx.ini / "Skyrim.ini").is_file(): skipped("GAME_DATA_OR_INI_NOT_CONFIGURED")
        else:
            mod.mkdir(parents=True, exist_ok=True)
            if not (mod / "meta.ini").exists(): write_text(mod / "meta.ini", "[General]\ncategory=0\n")
            masters.pop(plugin.casefold(), None)
            write_json(receipt_path, {"schema": "modops.clean-masters.v1", "mod": CLEAN_MASTERS_MOD, "masters": masters})
            shutil.copy2(source, copy)
            if not enabled:
                rows = _lines(modlist := ctx.profile_dir / "modlist.txt")
                if (idx := next((i for i, r in enumerate(rows) if r[:1] in ("+", "-") and r[1:].strip().casefold() == CLEAN_MASTERS_MOD.casefold()), None)) is not None: rows[idx] = "+" + rows[idx][1:]
                else: rows.insert(next((i for i, r in enumerate(rows) if not r.startswith("#")), len(rows)), "+" + CLEAN_MASTERS_MOD)
                write_text(modlist, "\n".join(rows) + "\n")
                enabled = True
            run_mo2_generator(ctx, exe, ["-qac", "-autoexit", "-autoload", "-D:" + str(ctx.game / "Data"), "-I:" + str(ctx.ini / "Skyrim.ini"), plugin], "xEdit Quick Auto Clean (vanilla master)")
            if (overwrite := ctx.mo2 / "overwrite" / plugin).is_file(): os.replace(overwrite, copy)
            after = sha256(copy)
            record = masters[plugin.casefold()] = {"source_sha256": before, "cleaned_sha256": after, "changed": before != after, "cleaned_at": now()}
            write_json(receipt_path, {"schema": "modops.clean-masters.v1", "mod": CLEAN_MASTERS_MOD, "masters": masters})
            outcome.append({"plugin": plugin, "status": "RAN", **record})
    return outcome
def reapply_priority(ctx: Context, all_entries, fix):
    present = profile_mods(ctx.profile_dir)
    low_first, skipped = priority_order(reversed((original := [n for n, _ in present])), all_entries)
    changed = original != (ordered := list(reversed(low_first)))
    if fix and changed:
        states = {n.casefold(): en for n, en in present}
        write_text(ctx.profile_dir / "modlist.txt", "# Generated by Dragon Break Workshop\n" + "".join(("+" if states[n.casefold()] else "-") + n + "\n" for n in ordered))
    return changed, skipped
def conflicts_report(ctx: Context, entries, *, fixed, patches=None, skipped_patches=None, generators=None):
    catalog, active = load_json(ctx.catalogue), ordered_mods(ctx.profile_dir)
    file_overrides, plugin_result = conflicts.scan_files(_mod(ctx), active, catalog.get("file_winners", {})), conflicts.scan_plugins(ctx.mo2, ctx.game, ctx.profile_dir, active)
    proposed, skipped_priority = priority_order(active, entries)
    return {
        "schema": "modops.minimal-conflicts.v1", "profile": ctx.profile, "generated_at": now(), "fixed": bool(fixed),
        "mod_order": active, "proposed_mod_order": proposed, "skipped_priority": skipped_priority,
        "file_overrides": file_overrides, "unexpected_file_wins": sum(bool(x["unexpected"]) for x in file_overrides),
        "plugin_issues": plugin_result["issues"], "record_conflicts": plugin_result["record_conflicts"],
        "record_counts": plugin_result["record_counts"], "selected_patches": [p["name"] for p in patches or []],
        "skipped_patches": skipped_patches or [], "generators": generators or {},
    }
def run_conflicts(ctx: Context, entries, *, fix=False, wait_seconds=None):
    _req((profile := ctx.profile_dir).is_dir() and (profile / "modlist.txt").is_file(), "MO2 profile/modlist not found")
    patches, skipped = patch_entries(ctx, [e["name"] for e in entries if (_mod(ctx, e["name"])).is_dir()])
    existing = {e["name"].casefold() for e in entries}
    all_entries = [*entries, *(p for p in patches if p["name"].casefold() not in existing)]
    if not fix:
        write_json(profile / "modops-conflicts.json", (report := conflicts_report(ctx, all_entries, fixed=False, patches=patches, skipped_patches=skipped)))
        return _log_ret(f"[conflicts] {len(report['file_overrides'])} file overrides, {len(report['record_conflicts'])} record conflicts (report only)", (all_entries, report))
    require_owned_profile(ctx)
    _req(isinstance((dirty := load_json(ctx.catalogue).get("dirty_plugins", [])), list), "catalogue dirty_plugins must be a list")
    if isinstance(loot_dirties := _json_dict(ctx.profile_dir / "modops-loot.json").get("dirty_plugins"), list): dirty = list(dict.fromkeys([*dirty, *loot_dirties]))
    locations = plugin_paths(ctx.mo2, ctx.game, ordered_mods(profile))
    (touched := [p["name"] for p in patches if not (_mod(ctx, p["name"])).is_dir()]).extend(prov for n in dirty if (prov := locations.get(str(n).casefold(), {}).get("provider")))
    touched.append(CLEAN_MASTERS_MOD)
    snap = snapshot(ctx, mods=sorted(set(touched)))
    try:
        if missing := [p for p in patches if not (_mod(ctx, p["name"])).is_dir()]:
            verified = acquire(ctx, missing, wait_seconds=wait_seconds)
            for row in missing: install_one(ctx, row, verified[row["name"]])
            write_profile(ctx, all_entries)
        changed, _ = reapply_priority(ctx, all_entries, fix=True)
        official = {n.casefold() for n in OFFICIAL_CLEAN_MASTERS}
        output = {"priority_reordered": changed, "clean_masters": clean_official_masters(ctx), "xedit": run_quick_auto_clean(ctx, [p for p in dirty if str(p).casefold() not in official], ordered_mods(profile)),}
        write_json(profile / "modops-conflicts.json", (report := conflicts_report(ctx, all_entries, fixed=True, patches=patches, skipped_patches=skipped, generators=output)))
        discard_spent(ctx)  # not before: the rollback below removes the patches again
        return _log_ret(f"[conflicts] {len(report['file_overrides'])} file overrides, {len(report['record_conflicts'])} record conflicts; {len(patches)} selected catalogue patches", (all_entries, report))
    except Exception:
        restore(snap)
        raise
def run_conflicts_command(args):
    run_conflicts((ctx := Context(args)), read_catalogue(ctx), fix=args.fix, wait_seconds=args.wait_seconds)
    return 0
def ensure_engine_part2(ctx):
    if not (archive := os.environ.get("MODOPS_ENGINE_PART2_ARCHIVE")):
        if ctx.game and (ctx.game / "d3dx9_42.dll").is_file(): return False
        return _log_ret("[baseline] Engine Fixes Part 2 preloader absent; supply MODOPS_ENGINE_PART2_ARCHIVE and SHA256", False)
    check_hash((source := Path(archive)), os.environ.get("MODOPS_ENGINE_PART2_SHA256", ""))
    with staging_dir(ctx.game, ".modops-engine-part2-") as out:
        extract(source, out, ctx.seven_zip)
        _req(len((matches := list(out.rglob("d3dx9_42.dll")))) == 1, "Engine Fixes Part 2 archive must contain exactly one d3dx9_42.dll")
        if not _root_copy(matches[0], ctx.game / "d3dx9_42.dll"): return False
    return _log_ret("[baseline] installed verified Engine Fixes preloader in game root", True)
def _grass_safety_failure(error):
    pending, seen = [error], set()
    while pending:
        if id((cur := pending.pop())) not in seen:
            seen.add(id(cur))
            if isinstance(cur, GrassSafetyError): return True
            pending.extend(c for c in (cur.__cause__, cur.__context__) if c)
    return False
def run_scale_command(args):
    from modops_stability import baseline_status, capacity, crash_capture_preflight, disk_preflight, grass_precache, hardware_report, loot_sort, skse_scan, tune
    ctx, command = Context(args), args.command
    _req(command not in ("capacity", "tune", "skse-scan", "compat", "loot", "grass", "baseline") or ctx.profile_dir.is_dir(), "MO2 profile does not exist")
    if command == "tune" or (command in ("capacity", "skse-scan", "compat") and args.fix): require_owned_profile(ctx)
    if command == "loot":
        modops_worldqa.restore_stale_overrides(ctx.profile_dir)
    if command == "compat":
        plugin_gate(ctx, fix=False)
        result = modops_compat.compat(ctx, fix=args.fix)
        print(modops_compat.summary(result))
        for row in (row for row in result["mods"] if row["verdict"] == "DOES_NOT_FIT"): print(f"  DOES_NOT_FIT: {row['name']}: {row['reason']}")
        if args.fix: print("[compat] quarantined: " + (", ".join(result["disabled"]) or "none"))
        return 1 if result.get("report_write_errors") else _log_ret(f"[compat] reports: {ctx.profile_dir / 'modops-compat.json'}; {ctx.profile_dir / 'modops-compat.md'}", 0)
    if command == "capacity": result = capacity(ctx, fix=args.fix)
    elif command == "tune": result = go_c1(ctx) if getattr(args, "c1", False) else go_readback(ctx) if getattr(args, "readback", False) else _tune_with_runtime(ctx, fps=args.fps, vrr=args.vrr, dry_run=args.dry_run)
    elif command == "skse-scan": result = skse_scan(ctx, fix=args.fix)
    elif command == "loot":
        result=loot_sort(ctx,provision=not args.no_provision)
        lock_lod_order(ctx)
        write_json(ctx.profile_dir / "modops-loot.json", result)
    elif command == "grass":
        write_json(ctx.profile_dir / "modops-grass-status.json", {"status": "SKIPPED", "reason": "grass evidence refresh in progress", "runtime_evidence": "UNVERIFIED"})
        try: result = grass_precache(ctx, execute=args.execute, timeout_seconds=int(_scale(ctx).get("grass_timeout_seconds", 10800)))
        except (ValueError, OSError, subprocess.TimeoutExpired) as exc:
            if _grass_safety_failure(exc): raise
            result = {"status": "SKIPPED", "reason": str(exc)}
        result["runtime_evidence"] = "UNVERIFIED"
        write_json(ctx.profile_dir / "modops-grass-status.json", result)
        print("[grass] offline FasterNGIO cache evidence only; runtime UNVERIFIED")
        if args.execute and result.get("status") in ("SKIPPED", "FAILED"): return _log_ret(_jdump(result), 1)
    elif command == "baseline": result = baseline_status(ctx, read_catalogue(ctx))
    elif command == "preflight": result = {"hardware": hardware_report(ctx), "disk": disk_preflight(ctx, read_catalogue(ctx)), "crash_capture": crash_capture_preflight(ctx)}
    else: raise ModopsError("unknown stability command")
    print(_jdump(result))
    fail = ((command == "capacity" and result.get("over_capacity"))
            or (command == "baseline" and not result["ready"])
            or (command == "tune" and getattr(args, "readback", False) and result["status"] == "FAIL")
            or (command == "tune" and getattr(args, "c1", False) and result["status"] != "PASS"))
    return 1 if fail else 0
_PATCH_TAIL_PREFIXES = ("modops - cht fill", "modops - face forward")
def _conflict_patch_rows(ctx, plugins, mod=None, own=None, *, append_mod=False):
    mod = mod or cp.MOD_NAME
    name, profile = mod.casefold(), ctx.profile_dir
    rows = _lines(modlist) if (modlist := profile / "modlist.txt").is_file() else []
    is_mine = lambda l: l[:1] in "+-" and l[1:].strip().casefold() == name
    mine = [(i, l) for i, l in enumerate(rows) if is_mine(l)]
    enabled, mod_rows = bool(plugins) and (not mine or mine[0][1].startswith("+")), [l for i, l in enumerate(rows) if not is_mine(l) or (plugins and i == mine[0][0])]
    if plugins and not mine: mod_rows.append("+" + mod) if append_mod else mod_rows.insert(next((i for i, l in enumerate(mod_rows) if not l.startswith("#")), len(mod_rows)), "+" + mod)
    updates, ours = {"modlist.txt": mod_rows}, {p.casefold() for p in plugins} | (own or {cp.part_name(n).casefold() for n in range(1, 33)})
    for filename, star in (("plugins.txt", "*"), ("loadorder.txt", "")):
        path = profile / filename
        kept = [l for l in (_lines(path) if path.is_file() else []) if _row_key(l) not in ours]
        if enabled:
            tail_row = lambda l: l.strip().lstrip("*").strip().casefold().startswith(_PATCH_TAIL_PREFIXES)
            idxs = [i for i, l in enumerate(kept) if _is_row(l)]
            tail = normal[-1] + 1 if (normal := [i for i in idxs if not tail_row(kept[i])]) else next((i for i in idxs if tail_row(kept[i])), len(kept))
            kept[tail:tail] = [star + p for p in plugins]
        updates[filename] = kept
    for filename, lines in updates.items():
        text, path = "\n".join(lines) + "\n", profile / filename
        if not path.is_file() or path.read_text(encoding="utf-8-sig") != text: write_text(path, text)
    return enabled
def retire_leveled_merge(ctx):
    import modops_leveled as lv
    folder, plugin, profile, profile_files = _mod(ctx, lv.MOD_NAME), lv.OUTPUT_NAME.casefold(), ctx.profile_dir, ("modlist.txt", "plugins.txt", "loadorder.txt")
    rows_present = any((p := profile / fn).is_file() and any(l.strip().lstrip("+-*").strip().casefold() in (lv.MOD_NAME.casefold(), plugin) for l in _lines(p)) for fn in profile_files)
    owned = bool(_owned_receipt(folder, lv.RECEIPT_NAME, lv.RECEIPT_SCHEMA, lv.MOD_NAME))
    if folder.is_dir() and not folder.is_symlink() and not owned: print(f"[conflict-patch] {lv.MOD_NAME} is not an owned folder; left in place")
    if not owned and not rows_present: return False
    if owned:
        snapshot(ctx, mods=[lv.MOD_NAME])
        _rmtree(folder)
    for fn in profile_files:
        if (path := profile / fn).is_file():
            lines, target = _lines(path), lv.MOD_NAME.casefold() if fn == "modlist.txt" else plugin
            kept = [l for l in lines if not (_is_row(l) and l.strip().lstrip("+-*").strip().casefold() == target)]
            if kept != lines: write_text(path, "\n".join(kept) + "\n")
    for stale in ("modops-leveled-hashes.json", "modops-leveled-merge.json"): (profile / stale).unlink(missing_ok=True)
    return _log_ret(f"[conflict-patch] retired the old {lv.MOD_NAME} mod and plugin", True)
def generate_conflict_patch(ctx, entries=None):
    import modops_bashtags as bt
    switch = as_dict(as_dict(_cat_dict(ctx)).get("scale")).get("conflict_patch", True)
    receipt = _owned_receipt((output := _mod(ctx, cp.MOD_NAME)), cp.RECEIPT_NAME, cp.RECEIPT_SCHEMA, cp.MOD_NAME, strict=True)
    if _dry(ctx): return _log_ret("[conflict-patch] dry run; skipped", {"status": "DRY_RUN"})
    retire_leveled_merge(ctx)
    if switch is False:
        if output.is_dir(): _rmtree(output)
        _conflict_patch_rows(ctx, [])
        return _log_ret("[conflict-patch] disabled by scale.conflict_patch", {"status": "DISABLED"})
    visible = conflicts.plugin_paths(ctx.mo2, ctx.game, (enabled := [m for m in conflicts.ordered_mods(ctx.profile_dir) if m.casefold() != cp.MOD_NAME.casefold()]))
    ours = {cp.part_name(n).casefold() for n in range(1, 33)}
    active, names, seen = [p for p in tr.active_plugins(ctx.profile_dir) if p.casefold() not in ours], [], set()
    for plugin in (plugin for plugin in [*BASE_MASTERS, *active] if plugin.casefold() not in seen):
        seen.add(plugin.casefold())
        names.append(plugin)
    order, masterlist, masterlist_sha = [p for p in conflicts.effective_load_order(names, visible, implicit=tr._implicit_plugins(ctx)) if p.casefold() in visible and p.casefold() not in ours], None, None
    pin_info, pin = {}, modops_stability.LOOT_MASTERLIST_PIN
    mpath = ctx.tools / "loot-data" / "games" / "Skyrim Special Edition" / "masterlist.yaml"
    import modops_compat_patches as _cmp
    ml_real = bt.load_masterlist is _cmp._ORIG_LOAD_ML
    cpath = (ctx.mo2 / "modops" / "tool-inputs" / "masterlist-parsed.marshal") if getattr(ctx, "mo2", None) else None
    if mpath.is_file():
        if ml_real:
            if (d := hash_file(mpath)).casefold() == str(pin["sha256"]).casefold(): masterlist_sha = d
            else: print(f"[conflict-patch] masterlist not used: MasterlistError: masterlist sha256 {d} does not match the pin {pin['sha256']}")
        else:
            try: masterlist_sha = (masterlist := bt.load_masterlist(mpath, pin["sha256"])).sha256
            except (bt.MasterlistError, OSError, ValueError, KeyError) as exc: print(f"[conflict-patch] masterlist not used: {type(exc).__name__}: {exc}")
    if masterlist_sha and (pin_info := cp.masterlist_pin_info(pin)).get("stale"):
        print(f"[conflict-patch] warning: masterlist pin is {pin_info['age_days']} day(s) old")
    hashes = _json_dict((cache_file := ctx.profile_dir / "modops-conflict-patch-hashes.json"))
    before, generated = dict(hashes), set(conflicts.generator_owners(_mod(ctx), mods=enabled)) | set(conflicts.GENERATOR_PLUGIN_NAMES) | {p.casefold() for p in order if p.casefold().startswith("modops - ")}
    data_roots = ([Path(ctx.game) / "Data"] if getattr(ctx, "game", None) else []) + [_mod(ctx, m) for m in enabled]
    vfs_roots = list(reversed(data_roots))
    excluded = {g for g in generated if not g.startswith("modops - ")}
    listed, marks_cp = [p for p in receipt.get("plugins", []) if isinstance(p, str)], _json_dict(ctx.profile_dir / "modops-tool-marks.json")
    stale_mark = (ctx.profile_dir / "modops-tool-marks.json").is_file() and not marks_cp.get("conflict_patch")
    fast_fp = cp.fingerprint(order, visible, masterlist_sha, switch is not False, cache=hashes, exclusions=excluded, roots=vfs_roots)
    def _current_if_intact(probes=None):
        if not output.is_dir(): return None
        stray = [p.name for p in output.iterdir() if p.is_file() and p.suffix.casefold() in _PLUGIN_EXTS and p.name not in listed]
        files = receipt.get("files", {})
        intact = not stray and files.keys() >= {*listed} and all((output / p).is_file() and sha256(output / p) == h for p, h in files.items())
        if not (intact and (listed or receipt.get("plugins") == [])): return None
        upd = {}
        if receipt.get("masterlist") != pin_info: upd["masterlist"] = pin_info
        if ml_real and receipt.get("fast_fp") != fast_fp: upd["fast_fp"] = fast_fp
        if ml_real and probes is not None and receipt.get("tag_probes") != probes: upd["tag_probes"] = probes
        if upd:
            receipt.update(upd)
            write_json(output / cp.RECEIPT_NAME, receipt)
        if listed:
            _conflict_patch_rows(ctx, listed)
            print(f"[conflict-patch] current: {receipt.get('records', 0)} record(s) in {len(listed)} plugin(s)")
            return record_tool(ctx, "conflict-patch", "CURRENT", "inputs and plugin hashes unchanged",
                               ret={"status": "CURRENT", "records": receipt.get("records", 0), "masterlist": pin_info})
        _conflict_patch_rows(ctx, [])
        print("[conflict-patch] current: nothing to patch")
        return record_tool(ctx, "conflict-patch", "CURRENT", "inputs unchanged; nothing to patch",
                           ret={"status": "CURRENT", "records": 0, "masterlist": pin_info})
    if (ml_real and not stale_mark and receipt.get("fast_fp") == fast_fp
            and cp.probes_match(receipt.get("tag_probes"), data_roots, getattr(ctx, "game", None))):
        if sorted(Path(k).name for k in {**before, **hashes} if before.get(k) != hashes.get(k)): write_json(cache_file, hashes)
        if (cur := _current_if_intact()) is not None: return cur
    if masterlist is None and masterlist_sha and mpath.is_file():
        try: masterlist = _cmp._load_masterlist(mpath, pin["sha256"], cpath)
        except (bt.MasterlistError, OSError, ValueError, KeyError) as exc: print(f"[conflict-patch] masterlist not used: {type(exc).__name__}: {exc}")
    facts = cp.RecordingFacts(data_roots, getattr(ctx, "game", None))
    tagger = cp.Tagger(order, visible, masterlist, facts)
    fingerprint = cp.fingerprint(order, visible, masterlist_sha, switch is not False,
                                 cache=hashes, exclusions=excluded, tags=tagger.tags, roots=vfs_roots)
    if moved := sorted(Path(k).name for k in {**before, **hashes} if before.get(k) != hashes.get(k)): write_json(cache_file, hashes)
    if not stale_mark and receipt.get("fingerprint") == fingerprint:
        if (cur := _current_if_intact(facts.probes)) is not None: return cur
    record_tool(ctx, "conflict-patch", "RAN", "no receipt" if not receipt else (f"{len(moved)} input(s) changed, first: {moved[0]}" if moved else "load order, rules or Bash Tags changed") if receipt.get("fingerprint") != fingerprint else "output missing or changed")
    summary = cp.summarize((result := cp.run(order, visible, generated, tagger.tags)))
    fix_rows = result.get("vmad_fixes", [])
    fix_skipped = [r for r in fix_rows if r.get("status") == cp.FIX_SKIPPED]
    summary.update(vmad_fix={"configured": len(fix_rows), "skipped": len(fix_skipped), "invariant": not fix_skipped}, masterlist=pin_info)
    owner_type = result.get("owner_type") or cp.type_lookup(result["analysis"]["meta"])
    data_parts = [(info["name"], data, info) for num, items in enumerate(result["parts"], 1) for data, info in (cp.build_plugin(items, order, visible, num),)]
    summary["masters"] = {n: len(info["masters"]) for n, _d, info in data_parts}
    def hide():
        if text := cp.hidden_ini(result.get("hidden")): write_text(output / "BaseObjectSwapper" / "ModOps - Conflict Patch_SWAP.ini", text)
        return _tree_hashes(output)
    if not data_parts:
        if output.is_dir(): _rmtree(output)
        output.mkdir(parents=True)
        files = hide()
        write_json(output / cp.RECEIPT_NAME, {"schema": cp.RECEIPT_SCHEMA, "mod": cp.MOD_NAME, "fingerprint": fingerprint,
                   "fast_fp": fast_fp, "tag_probes": facts.probes, "masterlist": pin_info, "plugins": [], "files": files, "records": 0, "summary": summary})
        write_json(ctx.profile_dir / "modops-conflict-patch.json", summary)
        _conflict_patch_rows(ctx, [])
        return _log_ret("[conflict-patch] nothing to patch; no plugin", {"status": "EMPTY", "records": 0, "masterlist": pin_info})
    with inherited_temp_dir(ctx.mo2, ".modops-cpatch-") as temp:
        for name, data, info in data_parts:
            (staged := Path(temp) / name).write_bytes(data)
            cp.validate_plugin(staged, info, order, visible, owner_type, meta=result["analysis"]["meta"], roots=cp._vfs_roots(tagger), tables=result.get("string_tables"))
        if output.is_dir(): _rmtree(output)
        output.mkdir(parents=True)
        for name, _d, _i in data_parts: shutil.copy2(Path(temp) / name, output / name)
        files = hide()
    names_out, records = [n for n, _d, _i in data_parts], sum(info["records"] for _n, _d, info in data_parts)
    write_json(output / cp.RECEIPT_NAME, {"schema": cp.RECEIPT_SCHEMA, "mod": cp.MOD_NAME, "fingerprint": fingerprint,
               "fast_fp": fast_fp, "tag_probes": facts.probes, "masterlist": pin_info, "plugins": names_out, "files": files, "records": records, "summary": summary})
    _conflict_patch_rows(ctx, names_out)
    write_json(ctx.profile_dir / "modops-conflict-patch.json", summary)
    age_note = f"; masterlist pin {pin_info['age_days']} day(s) old" if pin_info.get("age_days") is not None else ""
    return _log_ret(f"[conflict-patch] generated: {records} record(s), {len(names_out)} plugin(s); {summary['skipped']} skipped{age_note}", {"status": "GENERATED", "records": records, "masterlist": pin_info})
def go_conflict_patch(ctx, entries=None):
    try: result = generate_conflict_patch(ctx, entries)
    except Exception as exc:
        print(f"[conflict-patch] warning: patch failed: {type(exc).__name__}: {exc}")
        try:
            if _deactivate_plugins(ctx.profile_dir, {cp.part_name(n).casefold() for n in range(1, 33)}): print("[conflict-patch] deactivated the conflict patch plugin(s) after the failure")
        except Exception as err: print(f"[conflict-patch] warning: could not deactivate the plugin(s): {err}")
        _fail_tool(ctx, "conflict_patch")
        result = {"status": "FAILED", "reason": str(exc)}
    if (report := _rep(ctx)) is not None and isinstance(result, dict):
        fp = read_json_or(_mod(ctx, cp.MOD_NAME, cp.RECEIPT_NAME), {})
        report["conflict_patch"] = {"status": result.get("status"), "fingerprint": fp.get("fingerprint") if isinstance(fp, dict) else None}
    return result
def go_classic_mcm(ctx):  # Q2: MCM GLOB overrides in one ESL-flagged .esp, rewritten only when its bytes change
    import modops_classic_mcm as cm
    if _dry(ctx): return _log_ret("[classic-mcm] dry run; skipped", {"status": "DRY_RUN"})
    folder, own, data = _mod(ctx, cm.CLASSIC_MOD_NAME), {cm.CLASSIC_ESP_NAME.casefold()}, None
    active = [p for p in tr.active_plugins(ctx.profile_dir) if p.casefold() not in own]
    wanted = [{**g, "formid": int(g["formid"], 16)} for row in load_json(ROOT / "config" / "runtime-settings-presets.json")["classic_papyrus_mcms"] for g in row.get("globals", []) if g["master"].casefold() in {p.casefold() for p in active}]
    try:
        if wanted:
            visible = conflicts.plugin_paths(ctx.mo2, ctx.game, conflicts.ordered_mods(ctx.profile_dir))
            data = cm.compile_classic_glob_espfe(SimpleNamespace(load_order=active), {"globals": wanted}, read_master=lambda n: Path(visible[n.casefold()]["path"]).read_bytes(), dry_run=True)["bytes"]
    except Exception as exc: print(f"[classic-mcm] warning: {type(exc).__name__}: {exc}; plugin removed")
    status = "OFF" if not data else "CURRENT" if (esp := folder / cm.CLASSIC_ESP_NAME).is_file() and esp.read_bytes() == data else "GENERATED"
    if status == "GENERATED": cm._commit(folder, {cm.CLASSIC_ESP_NAME: data})
    elif status == "OFF":
        if folder.is_dir(): (folder / cm.CLASSIC_ESP_NAME).unlink(missing_ok=True)
        elif getattr(ctx, "catalogue", None) and Path(ctx.catalogue).is_file() and (cat := load_json(ctx.catalogue)) and any(isinstance(e, dict) and str(e.get("name", "")).casefold() == cm.CLASSIC_MOD_NAME.casefold() for e in (cat.get("entries") or cat.get("mods") or ())): folder.mkdir(parents=True, exist_ok=True)
    _conflict_patch_rows(ctx, [cm.CLASSIC_ESP_NAME] if data else [], cm.CLASSIC_MOD_NAME, own, append_mod=True)
    count = len(wanted) if data else 0
    return _log_ret(f"[classic-mcm] {status}: {count} global override(s)", {"status": status, "globals": count})
CHT_FILL_RECEIPT = ".modops-cht-fill.json"
CHT_FILL_REPORTS = ("cht-fit.json", "cht-dictionary-harvested.json", "cht-fill-summary.json", "cht-todo.json")
CHT_FILL_PARK = "parked-cht-fill"
def park_rebuilt_cht_fill(ctx, snap):
    park = Path(backup) / CHT_FILL_PARK if (backup := getattr(ctx, "backup", None)) else None
    rec, folder = next((r for r in load_json(Path(snap) / "manifest.json").get("records", []) if r.get("root") == "mods" and str(r.get("rel", "")).casefold() == tr.FILL_MOD.casefold()), None), _mod(ctx, tr.FILL_MOD)
    if park is None or rec is None or not rec["exists"] or not _generator_output_current(folder): return None
    reports, reports_dir = (receipt := load_json(folder / CHT_FILL_RECEIPT)).get("report_outputs"), ctx.profile_dir / "modops-translate"
    if (not receipt.get("fingerprint") or not isinstance(reports, dict) or set(reports) != set(CHT_FILL_REPORTS) or any(not (reports_dir / n).is_file() or sha256(reports_dir / n) != d for n, d in reports.items())): return None
    for path in ((stage := park.with_name(park.name + ".tmp")), park):
        if path.exists(): _rmtree(path)
    (stage / "reports").mkdir(parents=True)
    for report in CHT_FILL_REPORTS: shutil.copy2(reports_dir / report, stage / "reports" / report)
    shutil.copytree(folder, stage / "output")
    os.replace(stage, park)
    return park
def _face_forward_plugins(ctx, faceforward):
    rec = read_json_or(_mod(ctx, faceforward.MOD, faceforward.RECEIPT))
    raw = rec.get("plugins") if isinstance(rec, dict) else None
    cleaned = [p.strip() for p in raw if isinstance(p, str) and p.strip()] if isinstance(raw, list) else []
    return cleaned or [faceforward.PLUGIN]
def generate_cht_fill(ctx):
    import copy, modops_closure, modops_faceforward as _ff, modops_model_translate as model_translate, modops_owner_terms
    from modops_stability import FULL_LIMIT, LIGHT_LIMIT
    name, output, schema, reports_dir = tr.FILL_MOD, _mod(ctx, tr.FILL_MOD), "modops.cht-fill-receipt.v1", ctx.profile_dir / "modops-translate"
    _req(not _is_link(reports_dir), "CHT report directory must not be a link")
    _req(not reports_dir.exists() or reports_dir.is_dir(), "CHT report path is not a directory")
    for rep in CHT_FILL_REPORTS:
        p = reports_dir / rep
        _req(not p.is_symlink() and (not p.exists() or p.is_file()), f"unsafe CHT report path: {p}")
    receipt = _owned_receipt(output, CHT_FILL_RECEIPT, schema, name, strict=True)
    originals = {n: (ctx.profile_dir / n).read_bytes() if (ctx.profile_dir / n).is_file() else None for n in ("modlist.txt", "plugins.txt", "loadorder.txt")}
    old_names = ({p.name.casefold() for p in output.iterdir() if p.is_file() and p.suffix.casefold() in _PLUGIN_EXTS} if output.is_dir() else set()) | {str(p).casefold() for p in receipt.get("plugins", []) if isinstance(p, str)}
    raw_lines = lambda n: originals[n].decode("utf-8-sig").splitlines() if originals[n] is not None else []
    mod_lines = [l for l in raw_lines("modlist.txt") if _mod_key(l) != name.casefold()]
    strip_old = lambda rows: [l for l in rows if _row_key(l) not in old_names]
    plugin_lines, load_lines = strip_old(raw_lines("plugins.txt")), strip_old(raw_lines("loadorder.txt"))
    with inherited_temp_dir(ctx.mo2, ".modops-cht-") as temp:
        temp, view = Path(temp), copy.copy(ctx)
        view.profile_dir = temp / "profile"
        view.profile_dir.mkdir()
        ff_owned = _ff.owned(_mod(ctx, _ff.MOD))
        ff_plugins, view_drop = _face_forward_plugins(ctx, _ff) if ff_owned else [], ([_ff.MOD] if ff_owned else [])
        view_drop_plugins = ff_plugins
        drop_keys = {n.casefold() for n in view_drop}
        write_text(view.profile_dir / "modlist.txt", "\n".join(l for l in mod_lines if _mod_key(l) not in drop_keys) + "\n")
        synth_only = ({p.casefold() for p in view_drop_plugins} - set(conflicts.plugin_paths(ctx.mo2, ctx.game, conflicts.ordered_mods(view.profile_dir))) if view_drop else set())
        ff_tail_keys = {p.casefold() for p in ff_plugins} & synth_only
        view_plugins, view_load = [l for l in plugin_lines if _row_key(l) not in synth_only], [l for l in load_lines if _row_key(l) not in synth_only]
        for fn, rows in (("plugins.txt", view_plugins), ("loadorder.txt", view_load)): write_text(view.profile_dir / fn, "\n".join(rows) + "\n")
        for fn in ("Skyrim.ini", "SkyrimCustom.ini", "initweaks.ini", tr.STALE_RECEIPT):
            if (src := ctx.profile_dir / fn).is_file(): shutil.copy2(src, view.profile_dir / fn)
        enabled, active = conflicts.ordered_mods(view.profile_dir), tr.active_plugins(view.profile_dir)
        visible, official = conflicts.plugin_paths(ctx.mo2, ctx.game, enabled), implicit_game_plugins(ctx)
        listed = {_row_key(l) for l in view_plugins}
        implicit = {p.casefold() for p in official if p.casefold() not in listed and p.casefold() in visible}
        if extras := [p for p in official if p.casefold() in implicit and p.casefold() not in {m.casefold() for m in BASE_MASTERS}]: write_text(view.profile_dir / "plugins.txt", "\n".join([*("*" + p for p in extras), *view_plugins]) + "\n")
        paths, pending = {}, {}
        add, flush = (lambda label, p: pending.__setitem__(label, p)), (lambda: (paths.update(zip(pending, _sha256_many(pending.values()))), pending.clear()))
        for label, folder in ((label, folder) for label, folder in ([("Data", ctx.game / "Data")] if ctx.game else []) + [("mods/" + m, _mod(ctx, m)) for m in enabled] if folder.is_dir()):
            for p in (p for p in sorted(folder.iterdir()) if p.is_file() and p.suffix.casefold() in _PLUGIN_EXTS): add(label + "/" + p.name, p)
        for chain in tr.resource_providers(ctx.mo2, enabled).values():
            for mod, p in chain: add((f"overwrite/{p.relative_to(ctx.mo2 / 'overwrite').as_posix()}" if mod == "(overwrite)" else f"mods/{mod}/{p.relative_to(ctx.mo2 / 'mods' / mod).as_posix()}"), p)
        flush()
        try: model_translate.sync_hand_dictionary(ctx, ctx.profile_dir, ROOT / "config" / "cht-dictionary.json")
        except Exception as exc: print("[cht] hand dictionary sync skipped: " + type(exc).__name__)
        add("dictionary", (dictionary := learned if (learned := ctx.profile_dir / model_translate.LEARNED_FILE).is_file() else ROOT / "config" / "cht-dictionary.json"))
        view.official_cache = ctx.profile_dir / model_translate.OFFICIAL_FILE
        if ctx.game: add("game/Skyrim.ccc", ctx.game / "Skyrim.ccc")
        for module in (tr, conflicts, modops_closure, modops_owner_terms, modops_lstring, modops_vfs_engine):
            add("implementation/" + Path(module.__file__).name, Path(module.__file__))
        add("config/cht-japanese-source.json", tr.JAPANESE_SOURCE_PATH)
        add("profile/" + model_translate.OFFICIAL_FILE, ctx.profile_dir / model_translate.OFFICIAL_FILE)
        flush()
        ini_inputs = (pipeline_inputs := tr.cht_pipeline_inputs(view, dictionary_path=dictionary))["runtime"]["ini_inputs"]
        for fn in ("Skyrim.ini", "SkyrimCustom.ini", "initweaks.ini"):
            if (tmp_ini := str(view.profile_dir / fn)) in ini_inputs: ini_inputs[str(ctx.profile_dir / fn)] = ini_inputs.pop(tmp_ini)
        inputs = {"profile": ctx.profile, "output_path": str(output.resolve()), "enabled_low_first": pipeline_inputs["enabled_low_first"], "active_plugins": sorted(set(active)), "implicit_game_plugins": [p for p in official if p.casefold() in implicit], "files": paths, "pipeline": pipeline_inputs, "conflict_patch": tr.conflict_patch_inputs(visible, active)}
        fingerprint, norm = sha256_json(inputs), ((lambda s: s.casefold()) if os.name == "nt" else (lambda s: s))
        valid_names = {tr.FILL_NAME.casefold()} | {f"{Path(tr.FILL_NAME).stem} - {lbl}.esp".casefold() for a in (*active, *official) for lbl in (Path(a).stem, a)}
        def cache_ok(rec, root, rep_root):
            expected, plgs, rep_exp = rec.get("outputs"), rec.get("plugins"), rec.get("report_outputs")
            if not (isinstance(expected, dict) and expected and isinstance(plgs, list) and isinstance(rep_exp, dict) and set(rep_exp) == set(CHT_FILL_REPORTS) and all(isinstance(k, str) for k in expected) and all(isinstance(p, str) for p in plgs) and _plain_dir(root) and _plain_dir(rep_root)): return False
            if any(map(_is_link, (*(ents := list(root.rglob("*"))), *rep_root.rglob("*")))): return False
            keep = [(k, p) for p in ents if p.is_file() and (k := norm(p.relative_to(root).as_posix())) not in (CHT_FILL_RECEIPT, "meta.ini")]
            actual, exp_n, ps = dict(zip((k for k, _ in keep), _sha256_many(p for _, p in keep))), {norm(k): v for k, v in expected.items()}, {norm(p) for p in plgs}
            res_ok = lambda k: next((k.casefold().endswith(e) for p, e in (("strings/", (".strings", ".dlstrings", ".ilstrings")), ("interface/imguiicons/fonts/", (".ttf", ".md", ".txt")), ("interface/tweenoptions/", (".json",)), ("interface/", (".txt", ".ini")), ("mcm/config/", (".json",)), ("skse/plugins/", (".json", ".ini")), ("scripts/", (".pex",))) if k.casefold().startswith(p)), "/" not in k and k.casefold().endswith("_desc.ini"))
            if not (len(exp_n) == len(expected) and actual == exp_n and len(ps) == len(plgs) and all(Path(p).name == p and p.casefold() in valid_names and ((p.casefold() == tr.FILL_NAME.casefold()) if len(plgs) == 1 else (p.casefold() != tr.FILL_NAME.casefold())) for p in plgs) and ps == {k for k in actual if "/" not in k and k.casefold().endswith((".esp", ".esm", ".esl"))} and all(k in ps or (ps and k == norm(tr.SOURCE_RECEIPT_NAME)) or res_ok(k) for k in actual) and all((rep_root / p).is_file() and sha256(rep_root / p) == d for p, d in rep_exp.items())): return False
            try:
                sf = load_json(rep_root / "cht-fill-summary.json")["fill"]
                s_plg, s_res = [Path(r["path"]).name for r in sf["files"]], sf["resource_files"]
                sr_ok = (not s_plg) or (isinstance(sr := load_json(root / tr.SOURCE_RECEIPT_NAME), dict) and sr.get("schema") == tr.SOURCE_RECEIPT_SCHEMA and isinstance(fills := sr.get("fills"), dict) and len(fills) == len(ps) and {norm(p) for p in fills} == ps and all(isinstance(v, dict) and isinstance(v.get("entries"), list) and v.get("sha256") == actual.get(norm(p)) for p, v in fills.items()))
                return s_plg == plgs and sr_ok and ({norm(p) for p in s_plg} | {norm(r["relative"]) for r in s_res} | ({norm(tr.SOURCE_RECEIPT_NAME)} if s_plg else set())) == set(actual) and all(actual.get(norm(r["relative"])) == r.get("sha256") for r in s_res)
            except (OSError, ValueError, KeyError, TypeError, AttributeError): return False
        mark_cht = read_json_or(ctx.profile_dir / "modops-tool-marks.json", {})
        stale_mark = isinstance(mark_cht, dict) and bool(mark_cht) and not mark_cht.get("cht_fill")
        cached = not stale_mark and receipt.get("fingerprint") == fingerprint and cache_ok(receipt, output, reports_dir)
        was, diff = receipt.get("inputs") or {}, lambda old, new: [k for k in sorted({*old, *new}) if sha256_json(old.get(k)) != sha256_json(new.get(k))]
        why = "; ".join(f"changed {label}: " + ", ".join(ks[:8]) + (f" (+{len(ks) - 8} more)" if len(ks) > 8 else "") for label, ks in (("keys", diff(was, inputs)), ("files", diff(was.get("files") or {}, paths))) if ks)
        record_tool(ctx, "CHT fill", "CURRENT" if cached else "RAN", "inputs and output files unchanged" if cached else "tour repair requested" if stale_mark else "no receipt" if not receipt.get("fingerprint") else "input fingerprint changed; " + why if receipt.get("fingerprint") != fingerprint else "output missing or changed")
        parked = None
        if not cached and not stale_mark and (bkp := getattr(ctx, "backup", None)) and _plain_dir(Path(bkp)) and _plain_dir(pdir := Path(bkp) / CHT_FILL_PARK) and _plain_dir(pout := pdir / "output") and _plain_dir(prep_dir := pdir / "reports") and not _is_link(pout / CHT_FILL_RECEIPT):
            with contextlib.suppress(OSError, ValueError, AttributeError):
                if (prec := load_json(pout / CHT_FILL_RECEIPT)).get("schema") == schema and prec.get("mod") == name and prec.get("fingerprint") == fingerprint and cache_ok(prec, pout, prep_dir): parked = prec
        package = temp / "package"
        if cached: plugins, candidate = receipt["plugins"], output
        elif parked is not None:
            park = Path(ctx.backup) / CHT_FILL_PARK
            shutil.copytree(park / "output", package, ignore=lambda f, ns: [n for n in ns if norm(n) in (CHT_FILL_RECEIPT, "meta.ini")] if Path(f) == park / "output" else [])
            shutil.copytree(park / "reports", (reports := temp / "reports"))
            plugins, candidate = list(parked["plugins"]), package
        else:
            work = temp / "pipeline"
            result = tr.cht_pipeline(view, out_dir=work, dictionary_path=dictionary)
            package.mkdir()
            plugins, destinations, fill_root = [], set(), work / "fill"
            def copy_fill(source_path, relative):
                _req(isinstance(relative, str) and relative and "\\" not in relative and not any(not part or part in (".", "..") or part[-1] in " ." or any(c in '<>:"|?*' or ord(c) < 32 for c in part) for part in relative.split("/")), "CHT pipeline returned an unsafe fill path")
                parts, key = relative.split("/"), relative.casefold()
                _req(key != CHT_FILL_RECEIPT.casefold() and not key.startswith(CHT_FILL_RECEIPT.casefold() + "/") and not any(key == o or key.startswith(o + "/") or o.startswith(key + "/") for o in destinations), "CHT pipeline returned duplicate fill paths")
                source = fill_root.joinpath(*parts)
                _req(Path(source_path) == source, "CHT pipeline returned an unsafe fill path")
                _req(not _is_link(work), "CHT pipeline returned a linked fill path")
                cur = fill_root
                for part in ("", *parts):
                    cur = cur / part if part else cur
                    _req(not _is_link(cur), "CHT pipeline returned a linked fill path")
                _req(source.is_file(), "CHT pipeline returned a missing fill file")
                target = package.joinpath(*parts)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, target)
                destinations.add(key)
                return target
            for row in result["fill"]["files"]:
                _req((src := Path(row["path"])).parent == fill_root and src.suffix.casefold() == ".esp", "CHT pipeline returned an unsafe fill path")
                copy_fill(row["path"], src.name)
                plugins.append(src.name)
            for row in result["fill"]["resource_files"]: _req(sha256(copy_fill(row["path"], row["relative"])) == row["sha256"], "CHT pipeline returned a damaged resource")
            if (fill_root / tr.SOURCE_RECEIPT_NAME).is_file(): copy_fill(fill_root / tr.SOURCE_RECEIPT_NAME, tr.SOURCE_RECEIPT_NAME)
            (reports := temp / "reports").mkdir()
            for rep in CHT_FILL_REPORTS: shutil.copy2(work / rep, reports / rep)
            summary = load_json((summary_path := reports / "cht-fill-summary.json"))
            for kind in ("files", "resource_files"):
                rows, expected_rows = summary["fill"][kind], result["fill"][kind]
                _req(len(rows) == len(expected_rows), "CHT pipeline report does not match its output")
                for row, exp in zip(rows, expected_rows):
                    _req(row["path"] == exp["path"] and (kind != "resource_files" or row["relative"] == exp["relative"]), "CHT pipeline report does not match its output")
                    row["path"] = str(output / (Path(row["path"]).name if kind == "files" else row["relative"]))
            write_json(summary_path, summary)
            candidate = package
        positions = {l.strip().lstrip("*").casefold(): i for i, l in enumerate(load_lines) if _is_row(l)}
        active_keys = [p.casefold() for p in active]
        _req(len(set(active_keys)) == len(active_keys) and all(k in positions for k in active_keys) and [positions[k] for k in active_keys] == sorted(positions[k] for k in active_keys), "active plugins and loadorder disagree")
        seen, full, light, base_keys, active_positions = set(), 0, 0, {p.casefold() for p in official}, {p: i for i, p in enumerate(active_keys)}
        for plugin in [*(p for p in official if p.casefold() in implicit or p.casefold() in active_keys), *(p for p in active if p.casefold() not in base_keys)]:
            key, item = plugin.casefold(), visible.get(plugin.casefold())
            _req(item is not None, f"active plugin not found: {plugin}")
            header = tr.plugin_header(item["path"])
            _req(not any(m.casefold() not in seen or (key in active_positions and m.casefold() in active_positions and active_positions[m.casefold()] >= active_positions[key]) for m in header["masters"]), f"active master order invalid: {plugin}")
            seen.add(key)
            if item["path"].suffix.casefold() == ".esl" or header["esl"]: light += 1
            else: full += 1
        for plugin in plugins:
            _req(Path(plugin).name == plugin and plugin.casefold() not in visible, f"fill plugin collides with an existing plugin: {plugin}")
            header = tr.plugin_header(candidate / plugin)
            _req(header["esl"] and not header["localized"] and all(m.casefold() in seen for m in header["masters"]), f"fill plugin has invalid flags or inactive masters: {plugin}")
            seen.add(plugin.casefold())
            light += 1
        _req(full <= FULL_LIMIT and light <= LIGHT_LIMIT, f"CHT fill exceeds plugin capacity: full={full}, light={light}")
        if not cached:
            write_json(package / CHT_FILL_RECEIPT, {"schema": schema, "mod": name, "fingerprint": fingerprint, "inputs": inputs, "plugins": plugins, "outputs": _tree_hashes(package), "report_outputs": {p: sha256(reports / p) for p in CHT_FILL_REPORTS}})
        first_sep = next((l.strip()[1:] for l in mod_lines if _mod_key(l).endswith("_separator")), None)
        LABELS = modops_sort.LABELS
        generated, new_separator, updated_mods = len(LABELS["themes"]) - 1, None, list(mod_lines)
        join_first = first_sep is not None and first_sep.startswith(tuple(LABELS["themes"][generated][k] for k in ("zh", "en"))) and _separator_managed(_mod(ctx, first_sep))
        ff_first = next((l for l in updated_mods if _mod_key(l) == _ff.MOD.casefold()), None) if ff_owned else None
        ff_mod_rows = [ff_first.strip()] if ff_first and ff_first.strip()[:1] == "+" else []
        if ff_mod_rows: updated_mods = [l for l in updated_mods if _mod_key(l) != _ff.MOD.casefold()]
        head_idx = next((i for i, l in enumerate(updated_mods) if _is_row(l)), len(updated_mods))
        if join_first: updated_mods[head_idx:head_idx] = [*ff_mod_rows, "+" + name]
        else:
            taken = {p.name.casefold() for p in _mod(ctx).iterdir()} | {*map(_mod_key, mod_lines)}
            new_separator, _ = _separator_folder(ctx, (generated, ""), taken)
            updated_mods[head_idx:head_idx] = [*ff_mod_rows, "+" + name, "-" + new_separator.name]
        tail_rows = lambda rows: [l for l in rows if _row_key(l) in ff_tail_keys]
        profile_updates = {"modlist.txt": "\n".join(updated_mods) + "\n", "plugins.txt": "\n".join([*view_plugins, *("*" + p for p in plugins), *tail_rows(plugin_lines)]) + "\n", "loadorder.txt": "\n".join([*view_load, *plugins, *tail_rows(load_lines)]) + "\n"}
        report_originals = {p: (reports_dir / p).read_bytes() if (reports_dir / p).is_file() else None for p in CHT_FILL_REPORTS} if not cached else {}
        reports_existed, previous, moved, published, swap_mode = reports_dir.is_dir(), temp / "previous", False, False, None
        try:
            if not cached:
                existed = output.exists()
                swap_mode = _swap_fill_dir(output, package, previous) if existed else "swap"
                moved = existed and swap_mode == "swap"
                if swap_mode == "swap": package.rename(output)
                published = True
                reports_dir.mkdir(parents=True, exist_ok=True)
                for rep in CHT_FILL_REPORTS: write_text(reports_dir / rep, (reports / rep).read_text(encoding="utf-8"))
                check_cht_fill_receipt(output, "after-update")
            for fn, text in profile_updates.items(): write_text(ctx.profile_dir / fn, text)
        except BaseException:
            if new_separator is not None: _rmtree(new_separator)
            for rep, data in report_originals.items():
                p = reports_dir / rep
                if data is None: p.unlink(missing_ok=True)
                else:
                    p.parent.mkdir(parents=True, exist_ok=True)
                    p.write_bytes(data)
            if not reports_existed and reports_dir.is_dir() and not any(reports_dir.iterdir()): reports_dir.rmdir()
            if published: _sync_fill_dir(previous, output) if swap_mode == "inplace" else _rmtree(output)
            if moved: previous.rename(output)
            for fn, data in originals.items():
                p = ctx.profile_dir / fn
                p.unlink(missing_ok=True) if data is None else p.write_bytes(data)
            raise
        if (backup := getattr(ctx, "backup", None)) and (park_dir := Path(backup) / CHT_FILL_PARK).exists(): _rmtree(park_dir)
        return _log_ret(f"[cht] {'current' if cached else 'reused parked' if parked is not None else 'generated'}: {len(plugins)} fill plugin(s)", {"cached": cached, "plugins": plugins})
_WINDOWS_DEVICE_NAMES = frozenset(n.casefold() for n in _ARCHIVE_RESERVED_NAMES if n.isascii())
def _fill_output_unsafe(output, rel):
    current = output
    for part in rel.split("/"):
        current = current / part
        try: info = os.lstat(current)
        except OSError: return None
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400: return "link or reparse point in path"
    if not stat.S_ISREG(info.st_mode): return "not a regular file"
    try: Path(os.path.realpath(current)).relative_to(os.path.realpath(output))
    except ValueError: return "resolves outside the fill folder"
    return None
def cht_fill_receipt_mismatches(output, outputs=None, phase=None):
    output = Path(output)
    if outputs is None:
        if not isinstance((outputs := _json_dict(output / ".modops-cht-fill.json").get("outputs")), dict): return []
    bad = []
    for rel, expected in sorted(outputs.items()):
        path = output / rel
        if phase is not None:
            try: reason = _fill_output_unsafe(output, rel)
            except (OSError, ValueError) as exc: reason = f"path check failed ({type(exc).__name__})"
            _req(not reason, f"CHT_FILL_RECEIPT_INVALID[{phase}]: {rel}: {reason}")
        try:
            actual, info = sha256(path), path.stat()
            detail = f"size={info.st_size} mtime={dt.datetime.fromtimestamp(info.st_mtime).isoformat(timespec='seconds')} nlink={info.st_nlink}"
        except OSError as exc: actual, detail = "MISSING", type(exc).__name__
        if actual != expected: bad.append({"path": rel, "expected": expected, "actual": actual, "detail": detail})
    return bad
def cht_fill_enabled(profile_dir):
    try: rows = _lines(Path(profile_dir) / "modlist.txt")
    except FileNotFoundError: return False
    except (OSError, ValueError) as exc: raise ModopsError(f"CHT_FILL_RECEIPT_INVALID: modlist.txt unreadable, fill enabled state unknown ({type(exc).__name__})")
    return any(r.strip()[:1] == "+" and r.strip()[1:].strip().casefold() == "modops - cht fill" for r in rows)
def check_cht_fill_receipt(output, phase, enabled=False):
    output, outputs = Path(output), None
    if enabled or output.exists():
        try: receipt = load_json(output / ".modops-cht-fill.json")
        except (OSError, ValueError) as exc: raise ModopsError(f"CHT_FILL_RECEIPT_INVALID[{phase}]: receipt missing or unreadable ({type(exc).__name__})")
        outputs = receipt.get("outputs") if isinstance(receipt, dict) else None
        _req(isinstance(receipt, dict) and receipt.get("schema") == "modops.cht-fill-receipt.v1" and receipt.get("mod") == "ModOps - CHT Fill" and isinstance(outputs, dict) and outputs, f"CHT_FILL_RECEIPT_INVALID[{phase}]: receipt is malformed, not owned or lists no files")
        for rel, digest in outputs.items():
            parts = rel.replace("\\", "/").split("/") if isinstance(rel, str) else []
            _req(isinstance(rel, str) and rel and "\\" not in rel and ":" not in rel and not any(ord(ch) < 32 for ch in rel)
                 and not rel.startswith("/") and not any(p in ("", ".", "..") or p.split(".", 1)[0].rstrip(" .").casefold() in _WINDOWS_DEVICE_NAMES for p in parts)
                 and isinstance(digest, str) and re.fullmatch(r"[0-9a-f]{64}", digest),
                 f"CHT_FILL_RECEIPT_INVALID[{phase}]: unsafe or malformed receipt entry")
    if bad := cht_fill_receipt_mismatches(output, outputs, phase if outputs is not None else None):
        shown = "; ".join(f"{r['path']} expected={r['expected'][:12]} actual={r['actual'][:12]} ({r['detail']})" for r in bad[:5])
        raise ModopsError(f"CHT_FILL_RECEIPT_MISMATCH[{phase}]: {len(bad)} file(s) differ from the receipt: {shown}")
FILL_LOCK_RETRIES = 4
FILL_LOCK_DELAY = 0.5
class FillLockedError(ModopsError): pass
def _is_lock_error(exc): return isinstance(exc, PermissionError) or getattr(exc, "winerror", None) in (5, 32)
def _retry_locked(action):
    for attempt in range(FILL_LOCK_RETRIES * 2):
        try: return action()
        except OSError as exc:
            if not _is_lock_error(exc) or attempt == FILL_LOCK_RETRIES * 2 - 1: raise
            time.sleep(FILL_LOCK_DELAY)
def _put_file(source, dest):
    temp = dest.with_name(dest.name + ".modops-new")
    try:
        shutil.copyfile(source, temp)
        try: _retry_locked(lambda: os.replace(temp, dest))
        except OSError as exc:
            if not _is_lock_error(exc): raise
            _retry_locked(lambda: shutil.copyfile(source, dest))
    finally:
        with contextlib.suppress(OSError): temp.unlink()
def _sync_fill_dir(source, target):
    norm = (lambda s: s.casefold()) if os.name == "nt" else (lambda s: s)
    wanted, target = {norm(r): (r, Path(e.path)) for r, e in scan_tree(source, lower=False)}, Path(target)
    for rel, path in wanted.values():
        (dest := target / rel).parent.mkdir(parents=True, exist_ok=True)
        _put_file(path, dest)
    for rel, e in sorted(scan_tree(target, lower=False), reverse=True):
        if norm(rel) not in wanted: _retry_locked(lambda p=e.path: os.unlink(p))
    for path in (p for p in sorted((p for p in target.rglob("*") if p.is_dir()), reverse=True) if not any(p.iterdir())):
        with contextlib.suppress(OSError): path.rmdir()
    found = {norm(r): Path(e.path) for r, e in scan_tree(target, lower=False)}
    _req(set(found) == set(wanted) and all(sha256(found[k]) == sha256(wanted[k][1]) for k in wanted), "in-place fill update failed hash verification")
def _swap_fill_dir(output, package, previous):
    last = None
    for _ in range(FILL_LOCK_RETRIES):
        try:
            output.rename(previous)
            return "swap"
        except OSError as exc:
            if not _is_lock_error(exc): raise
            last = exc
            time.sleep(FILL_LOCK_DELAY)
    found_holders = []
    if os.name == "nt":
        with contextlib.suppress(Exception):
            w = ctypes.wintypes
            class _U(ctypes.Structure): _fields_ = [("pid", w.DWORD), ("lo", w.DWORD), ("hi", w.DWORD)]
            class _I(ctypes.Structure): _fields_ = [("proc", _U), ("app", w.WCHAR * 256), ("svc", w.WCHAR * 64), ("kind", w.DWORD), ("status", w.ULONG), ("session", w.DWORD), ("restartable", w.BOOL)]
            rm, handle, key = ctypes.WinDLL("rstrtmgr"), w.DWORD(), ctypes.create_unicode_buffer(33)
            if not rm.RmStartSession(ctypes.byref(handle), 0, key):
                try:
                    ps, needed, count, reasons, infos = [str(output)] + [str(p) for p in sorted(p for p in Path(output).rglob("*") if p.is_file())[:2000]], w.UINT(), w.UINT(8), w.DWORD(), (_I * 8)()
                    if not rm.RmRegisterResources(handle, len(ps), (w.LPCWSTR * len(ps))(*ps), 0, None, 0, None) and rm.RmGetList(handle, ctypes.byref(needed), ctypes.byref(count), infos, ctypes.byref(reasons)) in (0, 234):
                        found_holders = [f"{infos[i].app} pid={infos[i].proc.pid}" for i in range(min(count.value, needed.value, 8)) if infos[i].proc.pid]
                finally: rm.RmEndSession(handle)
    holders = ", ".join(found_holders) or "unknown"
    print(f"[cht] warning: fill folder locked ({holders if holders != 'unknown' else 'holder unknown'}); updating in place")
    try:
        shutil.copytree(output, previous)
        _sync_fill_dir(package, output)
    except Exception as exc:
        with contextlib.suppress(Exception):
            if previous.is_dir(): _sync_fill_dir(previous, output)
        raise FillLockedError(f"CHT_FILL_STALE_LOCKED: previous fill kept; lock holder {holders}; {last}; in-place: {exc}") from exc
    return _log_ret(f"[cht] CHT_FILL_INPLACE_LOCKED: fill updated in place, holder {holders}", "inplace")
def deactivate_stale_cht_fill(ctx):
    if not (receipt := _owned_receipt(_mod(ctx, tr.FILL_MOD), ".modops-cht-fill.json", "modops.cht-fill-receipt.v1", tr.FILL_MOD)) or not isinstance(receipt.get("plugins"), list): return None
    names = set()
    for name in receipt["plugins"]:
        if not isinstance(name, str) or Path(name).name != name or "\\" in name or Path(name).suffix.casefold() not in _PLUGIN_EXTS: return None
        names.add(name.casefold())
    other = {p.name.casefold() for f in ([p for p in _mod(ctx).iterdir() if p.is_dir() and p.name.casefold() != tr.FILL_MOD.casefold()] + ([ctx.game / "Data"] if ctx.game else [])) if f.is_dir() for p in f.iterdir() if p.is_file() and p.suffix.casefold() in _PLUGIN_EXTS}
    exclusive, originals, updates = names - other, {}, {}
    for fn in ("modlist.txt", "plugins.txt"):
        if not (path := ctx.profile_dir / fn).is_file(): continue
        originals[fn] = text = path.read_bytes().decode("utf-8")
        for i, line in enumerate((rows := text.splitlines(keepends=True))):
            prefix = "\ufeff" if line.startswith("\ufeff") else ""
            item = line[len(prefix):]
            if fn == "modlist.txt" and item.startswith("+") and item[1:].strip().casefold() == tr.FILL_MOD.casefold(): rows[i] = prefix + "-" + item[1:]
            elif fn == "plugins.txt" and item.startswith("*") and item[1:].strip().casefold() in exclusive: rows[i] = prefix + item[1:]
        updates[fn] = "".join(rows)
    changed, applied = [n for n in updates if updates[n] != originals[n]], []
    try:
        for fn in changed:
            write_text(ctx.profile_dir / fn, updates[fn])
            applied.append(fn)
    except Exception as exc:
        failures = []
        for fn in reversed(applied):
            try: write_text(ctx.profile_dir / fn, originals[fn])
            except Exception as rb_err: failures.append(f"{fn}: {rb_err}")
        if failures: raise ModopsError(f"deactivation failed: {exc}; rollback failed: {'; '.join(failures)}") from exc
        raise ModopsError(f"deactivation failed; profile restored: {exc}") from exc
    return {"changed": changed, "collisions": sorted(names & other)}
def repair_cht_fill_private_acl(ctx, *, runner=None, detector=None, windows=None, icacls=None):
    folder = _mod(ctx, "ModOps - CHT Fill")
    if not (os.name == "nt" if windows is None else windows) or not folder.is_dir(): return False
    if not (executable := Path(icacls) if icacls is not None else Path(os.environ.get("SystemRoot", "C:/Windows")) / "System32" / "icacls.exe").is_file(): return False
    def default_det(fld):
        w, advapi, kernel, sec = ctypes.wintypes, ctypes.WinDLL("advapi32", use_last_error=True), ctypes.WinDLL("kernel32", use_last_error=True), ctypes.c_void_p()
        get_info = wapi(advapi, "GetNamedSecurityInfoW", w.DWORD, w.LPWSTR, w.DWORD, w.DWORD, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p))
        get_ctrl = wapi(advapi, "GetSecurityDescriptorControl", w.BOOL, ctypes.c_void_p, ctypes.POINTER(w.WORD), ctypes.POINTER(w.DWORD))
        if st := get_info(str(fld), 1, 4, None, None, None, None, ctypes.byref(sec)): raise OSError(st, "GetNamedSecurityInfoW failed")
        try:
            ctrl, rev = w.WORD(), w.DWORD()
            checked_win32(get_ctrl(sec, ctypes.byref(ctrl), ctypes.byref(rev)))
            return bool(ctrl.value & 0x1000)
        finally: wapi(kernel, "LocalFree", ctypes.c_void_p, ctypes.c_void_p)(sec)
    try:
        if not (detector or default_det)(folder): return False
        if (result := (runner or subprocess.run)([str(executable), str(folder), "/reset", "/T", "/Q"], capture_output=True, text=True, timeout=60, check=False, creationflags=NO_WINDOW)).returncode: raise OSError(f"icacls exit {result.returncode}: {result.stderr[-300:]}")
    except Exception as exc: return _log_ret(f"[cht] warning: private ACL reset failed: {type(exc).__name__}: {exc}", False)
    return _log_ret("[cht] reset private ACL on ModOps - CHT Fill", True)
def localize_compare_equipment(ctx):
    import modops_model_translate as mt
    try:
        dict_path = p if getattr(ctx, "profile_dir", None) and (p := Path(ctx.profile_dir) / mt.LEARNED_FILE).is_file() else None
        count = tr.localize_overwrite_ui_files(ctx.mo2, ctx.profile_dir / "modops-translate", dictionary_path=dict_path)
    except Exception as exc: return _log_ret("[cht] warning: overwrite UI text not localised: " + type(exc).__name__, 0)
    if count: print(f"[cht] overwrite UI text localised: {count} value(s)")
    return count
def _lstring_overlay_owned(folder):
    return rec if isinstance((rec := _owned_receipt(folder, modops_lstring.RECEIPT_NAME, modops_lstring.SCHEMA, _REPAIR_MOD)).get("outputs"), dict) else {}
_LSTRING_SCAN, _QUST_GUARD_SCAN = {}, {}
def repair_lstring_defects(ctx):
    ls = modops_lstring
    name, output = ls.OVERLAY_MOD, _mod(ctx, ls.OVERLAY_MOD)
    old = _lstring_overlay_owned(output)
    _req(not output.exists() or old, f"{name}: refusing to overwrite a non-owned folder")
    defects = ls.find_defects(ctx.mo2, (enabled := conflicts.ordered_mods(ctx.profile_dir)), cache=_LSTRING_SCAN)
    report, files, repaired = {"schema": "modops.lstring-scan.v1", "defects": [], "repaired": [], "failed": []}, {}, []
    for row in defects:
        item = {k: row[k] for k in ("plugin", "mod", "class", "inline", "ids", "bad_ids")}
        report["defects"].append(item)
        try:
            files.update(ls.repair_row(ctx.mo2, enabled, row))
            repaired.append(row["plugin"])
        except (ls.Unrepairable, OSError, ValueError, conflicts.PluginError) as exc:
            report["failed"].append({**item, "reason": str(exc)[:300]})
            print(f"[lstring] cannot repair {row['plugin']} ({row['mod']}): {exc}")
    scan = [m for m in enabled if m.casefold() != name.casefold() and not m.casefold().startswith(("modops - ", "dyndolod output", "texgen output", "xlodgen ", "pgpatcher output", "easynpc"))]
    owners = ls.generator_owners(_mod(ctx), mods=scan)
    for item in conflicts.plugin_paths(ctx.mo2, None, scan).values():
        if not item.get("provider") or ls.is_foreign_generator_output(pname := item["path"].name, item["provider"], owners): continue
        try:
            if pname in files: fixed_q, n_g = ls.guard_qust_alias_ctdas(files[pname])
            elif (hit := _QUST_GUARD_SCAN.get(key := (str(p := item["path"]), (st := p.stat()).st_size, st.st_mtime_ns))): fixed_q, n_g = hit
            else:
                if len(_QUST_GUARD_SCAN) >= 4096: _QUST_GUARD_SCAN.clear()
                fixed_q, n_g = ls.guard_qust_alias_ctdas(p.read_bytes())
                _QUST_GUARD_SCAN[key] = (fixed_q if n_g else None, n_g)
        except (OSError, ValueError, struct.error, ls.zlib.error, ls.PluginError): continue
        if n_g:
            files[pname] = fixed_q
            if pname not in repaired: repaired.append(pname)
            report.setdefault("qust_actor_guards", []).append({"plugin": pname, "mod": item["provider"], "aliases_guarded": n_g})
    if g := report.get("qust_actor_guards"): print(f"[lstring] guarded {sum(x['aliases_guarded'] for x in g)} QUST alias condition(s) across {len(g)} plugin(s)")
    report["repaired"] = repaired
    write_json(ctx.profile_dir / "modops-lstring.json", report)
    if defects: print(f"[lstring] {len(defects)} malformed plugin(s) detected, {len(repaired)} repairable")
    digests = {rel: sha256_bytes(data) for rel, data in files.items()}
    rows = _lines(modlist) if (modlist := ctx.profile_dir / "modlist.txt").is_file() else []
    listed = [i for i, l in enumerate(rows) if l[:1] in "+-" and l[1:].strip().casefold() == name.casefold()]
    if not files:
        if old:
            snapshot(ctx, mods=[name])
            _rmtree(output)
            if listed: write_text(modlist, "\n".join(r for i, r in enumerate(rows) if i not in listed) + "\n")
            print(f"[lstring] no defects remain; removed {name}")
            record_tool(ctx, "lstring", "RAN", "defects gone; overlay removed")
        else: record_tool(ctx, "lstring", "CURRENT", "no malformed CHT plugin")
        return report
    intact = (old.get("outputs") == digests and all((output / rel).is_file() and sha256(output / rel) == d for rel, d in digests.items())
              and {r for r, _ in scan_tree(output, lower=False)} == set(digests) | {ls.RECEIPT_NAME, "meta.ini"})
    record_tool(ctx, "lstring", "CURRENT" if intact else "RAN", "overlay output hashes unchanged" if intact else "overlay missing or its repaired plugins changed")
    if not intact:
        snapshot(ctx, mods=[name])
        if output.exists(): _rmtree(output)
        output.mkdir(parents=True)
        for rel, data in files.items():
            (target := output / rel).parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        write_json(output / ls.RECEIPT_NAME, {"schema": ls.SCHEMA, "mod": name, "plugins": repaired, "outputs": digests})
        write_text(output / "meta.ini", "[General]\ncategory=0\n")
        print(f"[lstring] wrote {name}: {', '.join(repaired)}")
        if g and (lod_st := _json_dict(lod_p := ctx.profile_dir / "modops-lod-auto.json")).get("status") == "ROLLED_BACK" and "NEW_CRASH_LOG" in str(lod_st.get("reason", "")):
            autogen.unquarantine_outputs(ctx, [r["mod"] for r in (lod_st.get("tools") or {}).values() if isinstance(r, dict) and r.get("mod")]), write_json(lod_p, {**lod_st, "status": "RECHECK"})
    if not listed or listed[0] != 0 or rows[0][:1] != "+":
        kept = [r for i, r in enumerate(rows) if i not in listed]
        write_text(modlist, "\n".join([("-" if listed and rows[listed[0]][:1] == "-" else "+") + name, *kept]) + "\n")
    return report
def go_lstring_repair(ctx):
    if _en(ctx): return None
    try: return repair_lstring_defects(ctx)
    except Exception as exc: return _log_ret(f"[lstring] warning: repair failed: {type(exc).__name__}: {exc}", None)
def _face_forward_needs_profile(ctx, faceforward):
    rows, ff_mod, fill_mod = read_modlist_lines(ctx.profile_dir), faceforward.MOD.casefold(), FILL_MOD.casefold()
    if (ff_row := next((r for r in rows if r[1:].strip().casefold() == ff_mod), None)) is not None and ff_row.startswith("-"): return False
    enabled = [r[1:].strip().casefold() for r in rows if r.startswith("+")]
    if ff_mod not in enabled or (fill_mod in enabled and enabled.index(ff_mod) > enabled.index(fill_mod)): return True
    if not (lo_path := ctx.profile_dir / "loadorder.txt").is_file(): return True
    ff_keys = {p.casefold() for p in _face_forward_plugins(ctx, faceforward)}
    for seq in (read_plugin_list(ctx.profile_dir / "plugins.txt", active_only=True), read_plugin_list(lo_path)):
        keys = [p.casefold() for p in seq]
        if not ff_keys <= set(keys): return True
        ff_pos = [i for i, k in enumerate(keys) if k in ff_keys]
        first_ff = ff_pos[0]
        if any(k not in ff_keys for k in keys[first_ff + 1:]): return True
    return False
def go_face_forward(ctx, entries):
    try:
        enabled = bool(scale.get("face_forward", True)) if isinstance((scale := _scale(ctx) if ctx.catalogue and ctx.catalogue.is_file() else {}), dict) else True
        game = getattr(ctx, "game", None)
        load_order = {"mods_dir": _mod(ctx), "mods_lowest_first": ordered_mods(ctx.profile_dir), "game_data": (Path(game) / "Data") if game else None, "plugin_names": read_plugin_list(ctx.profile_dir / "plugins.txt", active_only=True) or None, "implicit_plugins": implicit_game_plugins(ctx) if game else None}
        if _dry(ctx): return _log_ret("[face-forward] dry run: not generated", {"status": "DRY_RUN", "changed": False})
        result = faceforward.run(load_order, ctx.mo2, ctx.profile_dir / faceforward.STATE, enabled=enabled)
    except Exception as exc:
        _fail_tool(ctx, "face_forward")
        print(f"[face-forward] warning: {type(exc).__name__}: {exc}")
        try:
            if _deactivate_plugins(ctx.profile_dir, {faceforward.PLUGIN.casefold()}): print(f"[face-forward] deactivated {faceforward.PLUGIN} after the failure")
        except OSError as err: print(f"[face-forward] warning: could not deactivate the plugin: {err}")
        _report_face_forward_leftovers(ctx, None)
        return None
    print(f"[face-forward] {result['status']}: {len(result.get('npcs', []))} NPC(s)" + (f"; unfixed {len(result['unfixed'])}" if result.get("unfixed") else ""))
    if result.get("status") in ("VALIDATION_FAILED", "FOREIGN_FOLDER"): _fail_tool(ctx, "face_forward")
    if result.get("changed") or (result.get("status") == "CURRENT" and result.get("npcs") and faceforward.owned(_mod(ctx, faceforward.MOD)) and _face_forward_needs_profile(ctx, faceforward)): write_profile(ctx, entries, keep_plugin_order=True)
    _report_face_forward_leftovers(ctx, result)
    return result
def _report_face_forward_leftovers(ctx, result):
    try:
        cover = state["assessment"]["face_coverage"] if (state := load_json(ctx.profile_dir / "modops-easynpc-auto.json")).get("status") == "CURRENT" else {}
        left = [r["form"] for r in cover.get("left_to_face_forward") or ()]
    except (OSError, ValueError, KeyError, TypeError, AttributeError): left = []
    missing = [f for f in left if f not in set((result or {}).get("npcs") or ())]
    ff_state = _json_dict((state_path := ctx.profile_dir / faceforward.STATE))
    if missing or ff_state.get("easynpc_face_regression"):
        ff_state["easynpc_face_regression"] = missing
        try: write_text(state_path, json.dumps(ff_state, indent=1, sort_keys=True) + "\n")
        except OSError as err: print(f"[face-forward] warning: face regression not recorded: {err}")
    if missing: print(f"[face-forward] FACE_REGRESSION: {len(missing)} NPC(s) the EasyNPC gate left to Face Forward are not repaired: " + ", ".join(missing[:10]) + (", ..." if len(missing) > 10 else ""))
    return missing
def go_cht_fill(ctx, lstring=True):
    if _en(ctx):
        with contextlib.suppress(OSError):
            (ctx.mo2 / "overwrite" / "SKSE" / "Plugins" / "CompareEquipmentNG_translation.ini").unlink(missing_ok=True)
        return _log_ret("[cht] en: CHT fill, Lstring repair and SKSE UI localisation skipped", None)
    if lstring: go_lstring_repair(ctx)
    else: record_tool(ctx, "lstring", "CURRENT", "no tool ran and no plugin or profile list changed since this go's first pass; not rescanned")
    try: return generate_cht_fill(ctx)
    except Exception as exc:
        _fail_tool(ctx, "cht_fill")
        print(f"[cht] warning: fill generation failed: {exc}")
        if isinstance(exc, FillLockedError) or _is_lock_error(exc): return _log_ret("[cht] warning: CHT_FILL_STALE_LOCKED: previous fill kept enabled", None)
        try:
            if (disabled := deactivate_stale_cht_fill(ctx)) is None: print("[cht] warning: no receipt-verified owned fill to deactivate")
            else:
                print("[cht] warning: owned fill deactivated" if disabled["changed"] else "[cht] warning: owned fill already inactive")
                if disabled["collisions"]: print("[cht] warning: shared plugin names left unchanged: " + ", ".join(disabled["collisions"]))
        except Exception as fallback_error: print(f"[cht] warning: {fallback_error}")
        return None
    finally: localize_compare_equipment(ctx), go_skypatcher_names(ctx)
SP_NAMES_MOD = "ModOps - CHT SkyPatcher Name Preserve"
def go_skypatcher_names(ctx):
    if ctx.dry: return None
    tr = __import__("modops_translate")
    base = tr.load_dictionary(tr.ROOT / "config/cht-dictionary.json")
    learned = p if (p := ctx.profile_dir / "modops-translate-dictionary.json").is_file() else None
    merged = {**base, **(tr.load_dictionary(learned) if learned else {})}
    usable = tr._ci_wrap(tr.usable_dictionary(merged)[0]) if merged else None
    rows = tr.strip_skypatcher_english_names(_mod(ctx), enabled_mods(ctx.profile_dir)[::-1], _mod(ctx, SP_NAMES_MOD), dictionary=usable)
    old = _lines(ml) if (ml := ctx.profile_dir / "modlist.txt").is_file() else []
    new = [l for l in old if l[1:].strip().casefold() != SP_NAMES_MOD.casefold()]
    new[(h := next((idx for idx, l in enumerate(new) if not l.startswith("#")), len(new))):h] = ["+" + SP_NAMES_MOD] if rows else []
    if new != old: write_text(ml, "\n".join(new) + "\n")
    return _log_ret(f"[cht] SkyPatcher English fullName overlay: {len(rows)} ini file(s)", rows)
def safe_go_failure_notice(message, ret=None):
    with contextlib.suppress(OSError, ValueError): print(message, flush=True)
    return ret
def _receipt_ok(folder: Path): return None if folder.is_symlink() or not folder.is_dir() else meta if (meta := _json_dict(folder / ".modops-install.json")).get("name") and meta.get("sha256") else None
def _generator_receipt_hashes(folder: Path):
    for name, key in [(n, "files") for n in modops_conflicts.GENERATOR_RECEIPTS] + [(".modops-cht-fill.json", "outputs")]:
        if (receipt_path := folder / name).is_file():
            try: return name, {str(k).casefold(): v for k, v in load_json(receipt_path).get(key).items()}
            except (OSError, ValueError, AttributeError): return name, None
    return None, None
def _generator_output_current(folder: Path):
    if folder.is_symlink() or not folder.is_dir(): return False
    name, hashes = _generator_receipt_hashes(folder)
    if not hashes: return False
    skip = {name.casefold(), "meta.ini"}
    try:
        on_disk = {k: p for p in folder.rglob("*") if p.is_file() and (k := p.relative_to(folder).as_posix().casefold()) not in skip}
        wanted = {k: v for k, v in hashes.items() if k not in skip}
        return set(on_disk) == set(wanted) and all(isinstance(v, str) and sha256(on_disk[k]).casefold() == v.casefold() for k, v in wanted.items())
    except OSError: return False
def _root_plugins(folder: Path):
    if not folder.is_dir(): return frozenset()
    return frozenset(p.name.casefold() for p in folder.iterdir() if p.is_file() and p.suffix.casefold() in _PLUGIN_EXTS)
def go_failure_keep_predicate(snap: Path):
    manifest, kept, outputs = load_json(Path(snap) / "manifest.json"), {}, {}
    written = lambda folder: p.stat().st_mtime_ns if (p := folder / ".modops-install.json").is_file() else 0  # a repair from the same archive has the same content
    for i, rec in ((i, rec) for i, rec in enumerate(manifest.get("records", [])) if rec.get("root") == "mods" and "/" not in rec["rel"]):
        folder, payload = Path(manifest["roots"]["mods"]) / rec["rel"], Path(snap) / "payload" / str(i)
        if not rec["exists"] and _generator_output_current(folder): outputs[rec["rel"].casefold()] = rec["rel"]
        elif _receipt_ok(folder) is not None and written(folder) != written(payload):
            if not rec["exists"] or _root_plugins(payload) <= _root_plugins(folder): kept[rec["rel"].casefold()] = rec["rel"]
    identities = {sha256_bytes(k.encode("utf-8"))[:20] + ".json" for k in kept}
    def keep(rec, _dest, _payload): return rec["rel"] in identities if rec["root"] == "states" else rec["root"] == "mods" and rec["rel"].split("/", 1)[0].casefold() in (kept.keys() | outputs.keys())
    return keep, sorted(kept.values()), sorted(outputs.values())
STALE_STAGING_SECONDS = 3600
def _owner_abandoned(marker: Path, fallback: Path):
    if not isinstance((record := read_json_or(marker)), dict):
        try: return time.time() - fallback.stat().st_mtime > STALE_STAGING_SECONDS
        except OSError: return False
    return owner_gone(record)
def recover_interrupted_output(target: Path):
    if (marker := target.with_name(target.name + OWNER_SUFFIX)).is_file():
        if not _owner_abandoned(marker, marker): return []
        marker.unlink(missing_ok=True)
    actions = []
    if (fresh := target.with_name(target.name + ".modops-new")).is_dir() and not fresh.is_symlink():
        _rmtree(fresh)
        actions.append(f"{target.name}: removed unpublished output copy")
    for suffix in (".modops-old", ".modops-prev"):
        if not (aside := target.with_name(target.name + suffix)).is_dir() or aside.is_symlink(): continue
        if target.is_dir() and (suffix == ".modops-old" or any((target / n).is_file() for n in modops_conflicts.GENERATOR_RECEIPTS)):  # .modops-old is made only once the new copy is whole
            _rmtree(aside)
            actions.append(f"{target.name}: removed leftover previous output")
        elif not target.is_symlink():
            if target.exists(): _rmtree(target)
            os.replace(aside, target)
            actions.append(f"{target.name}: interrupted output dropped; previous output restored")
    return actions
def recover_interrupted_go(ctx):
    reconcile_renewal(ctx)  # first: a killed renewal must never roll back newer work
    if not (mods := _mod(ctx)).is_dir(): return []
    actions, bases = [], set()
    for folder in sorted(mods.iterdir()):
        name = folder.name
        if folder.is_symlink(): continue
        if folder.is_file() and name.endswith(OWNER_SUFFIX) and len(name) > len(OWNER_SUFFIX): bases.add(name[:-len(OWNER_SUFFIX)])
        elif folder.is_dir():
            if name.startswith(".modops-stage-"):
                if _owner_abandoned(folder / OWNER_SUFFIX, folder):
                    if (meta := _receipt_ok(folder / "previous")) is not None:
                        with contextlib.suppress(ModopsError):
                            if not (target := mods / (tname := simple_name(meta["name"]))).exists() and not target.is_symlink():
                                os.replace(folder / "previous", target)
                                actions.append(f"{tname}: interrupted reinstall; previous install put back")
                    _rmtree(folder)
                    actions.append(f"removed abandoned install staging {name}")
            else:
                for suffix in (suffix for suffix in (".modops-new", ".modops-old", ".modops-prev") if name.endswith(suffix) and len(name) > len(suffix)): bases.add(name[:-len(suffix)])
    for base in sorted(bases): actions += recover_interrupted_output(mods / base)
    for action in actions: print("[recover] " + action)
    return actions
def keep_generator_rewrites(rec, dest, payload):
    parts = rec["rel"].split("/")
    if rec["root"] != "mods" or rec.get("directory") or len(parts) < 2: return False
    _, hashes = _generator_receipt_hashes(dest.parents[len(parts) - 2])
    if not isinstance((expected := (hashes or {}).get("/".join(parts[1:]).casefold())), str) or expected.casefold() == str(rec.get("sha256")).casefold(): return False
    with contextlib.suppress(OSError): return dest.is_file() and sha256(dest).casefold() == expected.casefold()
    return False
# what outputs that stay installed were built from, and which mods crashed: the next go reads it instead of building or crashing again
KEPT_STATES = tuple(f"modops-{n}.json" for n in ("easynpc-auto", "lod-auto", "lod-run", "autogen-fresh", "grass-auto", "textures-cache", "conflict-patch-hashes", "quarantine", "crash-strikes"))
def restore_go_failure(ctx, tuning, snap):
    safe_go_failure_notice("[go] failure; restoring tune and pre-install snapshots")
    states = {p: p.read_bytes() for n in KEPT_STATES if (p := ctx.profile_dir / n).is_file()}
    try:
        for extra in reversed(getattr(ctx, "_extra_snapshots", ())): restore(Path(extra), keep=keep_generator_rewrites)
        if tuning and tuning.get("snapshot"): restore(Path(tuning["snapshot"]))
    finally:
        try:
            for folder in filter(_separator_managed, getattr(ctx, "_modops_created_separators", ())): _rmtree(folder)
        finally:
            try:
                try: keep, kept_names, kept_outputs = go_failure_keep_predicate(snap)
                except Exception: keep, kept_names, kept_outputs = None, [], []
                try:
                    if park_rebuilt_cht_fill(ctx, snap): safe_go_failure_notice("[restore] parked the rebuilt CHT fill; the next go reuses it if its inputs are unchanged")
                except Exception as exc: safe_go_failure_notice(f"[restore] CHT fill not parked: {type(exc).__name__}")
                restore(snap, keep=keep)
                if kept_names: safe_go_failure_notice(f"[restore] kept {len(kept_names)} completed mod installs; next go continues from them")
                if kept_outputs: safe_go_failure_notice(f"[restore] kept {len(kept_outputs)} generator outputs that match their receipts: {', '.join(kept_outputs)}")
            finally:
                for path, data in states.items():
                    with contextlib.suppress(OSError): atomic_replace_bytes(path, data)
                if restored := restore_overwrite_adoptions(snap, ctx.mo2): print("[mcm] restored adopted overwrite: " + ", ".join(restored))
def annotate_plugin_light_mismatches(ctx, report, entries=None):
    from modops_stability import load_plugin_light_table, plugin_light_mismatches
    try:
        if "budget_measurement_error" in report: return _log_ret("[capacity] plugin-light mismatch check skipped: " + (err if (err := str(report["budget_measurement_error"]).partition(":")[0]) in ("OSError", "ValueError") else "ValueError"), report)
        if "budget_measurement" not in report:
            if not load_plugin_light_table(): return report
            raise ValueError("plugin budget measurement unavailable")
        if rows := plugin_light_mismatches(report["budget_measurement"]):
            report["plugin_light_mismatches"] = rows
            for row in rows: print(f"[capacity] plugin-light mismatch: {row['plugin']} recorded {row['recorded']} measured {row['measured']}")
    except Exception as exc: print(f"[capacity] plugin-light mismatch check skipped: {type(exc).__name__}")
    return report
def post_cht_capacity_gate(ctx, capacity_fn, entries=None):
    write_json(ctx.profile_dir / "modops-capacity-post-cht.json", (result := annotate_plugin_light_mismatches(ctx, capacity_fn(ctx, fix=False), entries)))
    write_state_receipt(ctx, "modops-capacity.json", result)
    _req(not result.get("over_capacity"), "post-CHT plugin capacity exceeded; see modops-capacity-post-cht.json")
    return result
def run_texture_qa(ctx, entries, *, changed_mods=()):
    try:
        from modops_textures import gate_line, purple_gate, summary as textures_summary, texture_qa
        gate = purple_gate((rep := texture_qa(ctx, entries, changed_mods=changed_mods, cache_path=None if _dry(ctx) else ctx.profile_dir / "modops-textures-cache.json")))
        rep.update(
            purple_gate=gate["status"], purple_outside_allowlist=gate["purple_outside_allowlist"],
            purple_pgpatcher=gate["pgpatcher_purple"], purple_dyndolod=gate.get("dyndolod_purple"),
        )
        write_json(ctx.profile_dir / "modops-textures.json", rep)
        print(textures_summary(rep))
        print(gate_line(gate))
        return record_tool(ctx, "textures", "CURRENT" if (misses := rep.get("cache_misses")) == 0 else "RAN", f"{misses} of {rep.get('scanned_meshes')} winning meshes re-read; the purple gate covers every winner", ret=rep)
    except Exception as exc:
        print(f"[textures] QA skipped: {type(exc).__name__}: {exc}")
        report = {"schema": "modops.textures.v2", "status": "ERROR", "error_type": type(exc).__name__, "reason": str(exc), "rows": [], "purple_count": 0, "purple_gate": "UNVERIFIED", "purple_outside_allowlist": None, "degraded_count": 0, "unreachable_count": 0}
        with contextlib.suppress(Exception): write_json(ctx.profile_dir / "modops-textures.json", report)
        return report
def _plain_dds(name):  # 4x4 BC1 in one colour: grey, a flat normal map, or black for every other map
    r, g, b = (128, 128, 255) if re.search(r"_(n|msn)$", name) else (0, 0, 0) if re.search(r"_(s|m|g|e|p|sk|em|rmaos|d2)$", name) else (110, 110, 110)
    colour = struct.pack("<H", r >> 3 << 11 | g >> 2 << 5 | b >> 3)
    return b"DDS " + struct.pack("<7I44x2I4s5I5I", 124, 0x81007, 4, 4, 8, 0, 1, 32, 4, b"DXT1", 0, 0, 0, 0, 0, 0x1000, 0, 0, 0, 0) + colour * 2 + bytes(4)
def repair_textures(ctx, rep):
    rows, known, made = [r for r in rep.get("rows") or () if isinstance(r, dict) and r.get("severity") == "PURPLE"], {}, set()
    for row in rows:
        if not ((folder := ctx.mo2 / "mods" / (mod := str(row.get("mod")))) / ".modops-install.json").is_file(): continue  # only what this program installed
        if mod not in known:
            known[mod] = {}
            for p in (folder / "textures").rglob("*.dds"): known[mod].setdefault(p.name.casefold(), []).append(p)
        few = sum(r.get("mod") == mod for r in rows) <= 2 and sum(1 for _ in (folder / "meshes").rglob("*.nif")) >= 10
        for need in row["textures"]:
            near = lambda p, need=need: (p.parent.name.casefold() == Path(need).parent.name.casefold()) * 2 + (p.parent.name.casefold() == Path(row["mesh"]).parent.name.casefold())
            found = sorted(known[mod].get(Path(need).name.casefold(), ()), key=near, reverse=True)
            data = found[0].read_bytes() if found and (len(found) == 1 or near(found[0])) else _plain_dds(Path(need).stem.casefold()) if few else None
            if data and not (target := safe_target(folder, need, source=True)).exists():  # the author's own spelling of the folders
                atomic_replace_bytes(target, data, make_parents=True)
                made.add(mod)
                print(f"[textures] {mod}: {need} " + (f"copied from {found[0].relative_to(folder).as_posix()}" if found else "is in no archive of this mod: plain colour"))
    return sorted(made)
def _auto_quarantine_purple(ctx, entries, tex_rep, touched):
    if _dry(ctx) or tex_rep.get("purple_gate") != "FAIL" or (bool(pg := tex_rep.get("purple_pgpatcher")) and tex_rep.get("purple_outside_allowlist") == pg): return tex_rep
    if not (culprits := sorted({m for r in tex_rep.get("rows") or () if isinstance(r, dict) and r.get("severity") == "PURPLE" and (m := str(r.get("mod") or "")) and not m.startswith(("PGPatcher", "DynDOLOD"))})): return tex_rep  # PGPatcher/DynDOLOD output is made again in this run
    import modops_autodebug
    core, rows = {str(x.get("name") if isinstance(x, dict) else x).casefold() for x in load_json(ctx.catalogue).get("stability_baseline", [])}, {str(e.get("name", "")).casefold(): e for e in entries if isinstance(e, dict)}
    needed = {str(t).casefold() for e in rows.values() if e.get("enabled", True) for k in ("requires", "patch_for") for t in (e.get(k) or ())}
    if any((low := m.casefold()) in core or low in needed or rows.get(low, {}).get("kind") in ("generated", "translation") or m.startswith(("ModOps - ", "EasyNPC", "PGPatcher", "BodySlide", "Pandora", "DynDOLOD")) or not (_mod(ctx, m)).is_dir() or (_mod(ctx, m, ".modops-autogen.json")).is_file() or not modops_autodebug.can_quarantine(ctx, m, entries)[0] for m in culprits): return tex_rep
    vars(ctx).setdefault("_go_disable", set()).update(culprits)
    digests = {m: autogen.quarantine_digest(_mod(ctx, m)) for m in culprits}
    q_path = ctx.profile_dir / "modops-quarantine.json"
    autogen.update_quarantine_file(q_path, lambda held: held.update(digests))
    print("[textures] auto-quarantined broken purple-mesh mod(s): " + ", ".join(culprits))
    write_profile(ctx, entries, keep_plugin_order=True)
    off = {m.casefold() for m in getattr(ctx, "_go_disable", ())}
    return run_texture_qa(ctx, [e for e in entries if not isinstance(e, dict) or str(e.get("name", "")).casefold() not in off], changed_mods=[*touched, *culprits])
def _go_lock_paths(ctx):
    stem = hashlib.sha256(ctx.profile.casefold().encode("utf-8")).hexdigest()[:20]
    return (folder := ctx.mo2 / "modops" / "locks") / (stem + ".lock"), folder / (stem + ".json")
@contextmanager
def _hold_profile_lock(ctx):
    lock, info = _go_lock_paths(ctx)
    lock.parent.mkdir(parents=True, exist_ok=True)
    fd, held = os.open(str(lock), os.O_RDWR | os.O_CREAT | getattr(os, "O_BINARY", 0), 0o600), False
    try:
        os.lseek(fd, 0, os.SEEK_SET)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            held = True
        except OSError as exc: yield False, exc, info
        else: yield True, None, info
    finally:
        try:
            if held:
                os.lseek(fd, 0, os.SEEK_SET)
                if os.name == "nt":
                    import msvcrt
                    msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(fd, fcntl.LOCK_UN)
        finally: os.close(fd)
def _exclusive_go_profile(run):
    @functools.wraps(run)
    def locked(args):
        if (context := Context(args)).dry: return run(args)
        with _hold_profile_lock(context) as (held, exc, info):
            if not held:
                pid = rec.get("pid") if isinstance(rec := read_json_or(info, {}), dict) else None
                safe_go_failure_notice(msg := f"[go] another go is running for profile {context.profile} (pid {str(pid) if type(pid) is int and pid > 0 else 'unknown'})")
                raise ModopsError(msg) from exc
            try: write_json(info, {"pid": os.getpid(), "process_start": process_start(os.getpid()), "started_utc": now()})
            except (OSError, ValueError, TypeError): safe_go_failure_notice("[go] warning: optional lock metadata unavailable")
            return run(args)
    return locked
def _go_verify_record(args):
    mode = "BOOT_ONLY" if getattr(args, "no_world_qa", False) else "VERIFY"
    return {"schema": "modops.verify.v1", "mode": mode, "launch_attempts": 0, "game_pids": [], "backup": None, "startup": {"status": "STARTUP_UNVERIFIED", "reason": "NOT_RUN"}, "world_status": "NOT_RUN", "plain_profile_boot": "NOT_RUN_IN_VERIFY" if mode == "VERIFY" else "NOT_RUN", "focus_incidents": [], "ime": {"status": "IME_UNVERIFIED", "error": "NOT_RUN"}, "advisor_enabled": False, "profile_restored": None, "game_closed": None, "crash": None, "extra_game_pids": [], "result": "PRELAUNCH", "prune": {"ran": False, "reason": "NOT_VERIFY_PASS"}}
def _record_go_verification(run):
    @functools.wraps(run)
    def tracked(args):
        args._go_receipt_context, error, code = None, None, 1
        try:
            code = run(args)
            return code
        except BaseException as exc:
            error, ctx = exc, getattr(args, "_go_receipt_context", None)
            if ctx is not None: ctx._go_report.update(result="FAILED", error=_err(exc))
            raise
        finally:
            if (ctx := getattr(args, "_go_receipt_context", None)) is not None and getattr(ctx, "_go_report_writable", False):
                try: _persist_go_report(ctx, error)
                except (OSError, ValueError, TypeError) as write_error:
                    if error is None: raise
                    safe_go_failure_notice("[verify] report write failed: " + type(write_error).__name__)
            if (ctx is not None and not getattr(ctx, "_done_written", False) and getattr(ctx, "_go_report_writable", False) and not getattr(ctx, "acquire_only", False) and _rep(ctx) is not None and ctx._go_report.get("mode") == "VERIFY"):
                try: go_done_report(ctx)
                except Exception as done_error: safe_go_failure_notice("[done] failure-path report failed: " + type(done_error).__name__)
            if ctx is not None and not _dry(ctx) and not getattr(ctx, "acquire_only", False) and _rep(ctx) is not None:  # a mod the owner just added goes out again when it is the cause
                try: [print("[add] " + row["zh"]) for row in __import__("modops_add").settle(ctx, code, str(error or ctx._go_report.get("stopped_at") or ""))]
                except Exception as add_error: safe_go_failure_notice("[add] the new mods could not be judged: " + type(add_error).__name__)
    return tracked
def _persist_go_report(ctx, error=None):
    report, budget = ctx._go_report, ctx._go_launch_budget
    report.update(budget.record())
    if (budget.backup is not None) and ((manifest := Path(budget.backup) / "manifest.json").is_file()): report["backup"] = {"path": str(budget.backup), "manifest": str(manifest), "count": load_json(manifest).get("count")}
    if report["result"] == "PRELAUNCH": report["result"] = "FAILED" if error else "INCOMPLETE"
    path, clean = ctx.profile_dir / "modops-verify.json", report["result"] in __import__("modops_audit").CLEAN_RESULTS
    if stamp := dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds") if clean and "reused_from" not in report else _json_dict(path).get("last_clean_verify"): report["last_clean_verify"] = stamp
    write_json(path, report)
def crash_names(dx):
    from modops_autodebug import SYSTEM_DLLS
    mod, plugs, base = str(dx.get("module") or "").casefold(), [str(p).casefold() for p in dx.get("plugins") or () if p], {*(m.casefold() for m in BASE_MASTERS), "_resourcepack.esl"}
    assets = ["/" + str(a).replace("\\", "/").lstrip("/").casefold() for a in dx.get("assets") or () if a]
    return (any(p not in base and not re.match(r"^cc[a-z]{6}\d{3}[-_]", p) for p in plugs) or mod not in ("", "skyrimse.exe", *SYSTEM_DLLS),
        any(t in s for s in [mod, *plugs, *assets] for t in ("dyndolod", "texgen", "xlodgen", "occlusion", "/terrain/", "/lod/", "_lod.", "lodsettings", ".btr", ".bto", ".btt", ".lod")))
def first_unnamed_crash(ctx, report, world):
    dx = d if isinstance(d := report.get("crash_diagnosis"), dict) and not d.get("stale") else {}
    fresh = sorted([str(r["mod"]), str(r.get("fingerprint"))] for r in getattr(ctx, "_autogen_fresh", None) or ())
    if world.get("dlls") or any(crash_names(dx)) or not fresh or read_json_or(seen := ctx.profile_dir / "modops-unnamed-crash.json") == fresh: return False
    write_json(seen, fresh)
    return True
def rollback_fresh_autogen(ctx, report, world):
    import modops_autodebug
    if not (fresh := list(getattr(ctx, "_autogen_fresh", None) or [])): return []
    save, keep = report.get("save_check") or {}, set()
    keys = {(k if k.endswith(".dll") else k + ".dll") for d in (world.get("dlls") or ()) if (k := str(d).strip().casefold())}
    dialog = world.get("status") == "CRASH" and world.get("reason") == "DLL_DIALOG" and save.get("status") != "FAIL" and keys
    providers = modops_autodebug._providers(ctx) if dialog else {}
    by_stem = {modops_autodebug._NORM_STEM.sub("", k[:-4]): m for k, m in providers.items() if k not in modops_autodebug.SYSTEM_DLLS}
    by_mod = {modops_autodebug._NORM_STEM.sub("", m.casefold()): m for m in providers.values()}
    dtext = str(world.get("dialog_text") or (world.get("evidence") or {}).get("dialog_text") or "")
    matched_mods = [m for k in (*keys, *re.findall(r"[A-Za-z0-9_.-]+\.dll", dtext, re.I))
                    if (m := modops_autodebug._match_provider(k, providers, by_stem, by_mod))]
    if dialog and matched_mods:  # attributed DLL maps to an active mod: keep unrelated fresh autogen outputs
        culprits, stems = {m.casefold() for m in matched_mods}, {modops_autodebug._NORM_STEM.sub("", k[:-4]) for k in keys if len(k) > 4}
        def implicated(r):
            rm, sp = str(r.get("mod", "")).casefold(), _mod(ctx, str(r.get("mod", "")), "SKSE", "Plugins")
            return rm in culprits or any(p.name.casefold() in keys for p in sp.glob("*.dll")) or any(s and (s in rm or s in str(r.get("kind", "")).casefold()) for s in stems)
        hits = [r for r in fresh if implicated(r)]
        lod = any(r.get("kind") == "lod" for r in hits)  # never leave a partial LOD chain behind
        keep = {str(r["mod"]) for r in fresh if r not in hits and not (lod and r.get("kind") == "lod")}
        for r in (r for r in fresh if str(r["mod"]) in keep):
            print(f"[autogen] kept {r['mod']} ({r.get('kind')}): DLL_DIALOG attributed to {', '.join(sorted(set(matched_mods)))}")
    elif world.get("reason") in ("SKSE_MESSAGE_STALL", "DATA_LOADED_STALL", "KDATALOADED_STALL") and fresh:
        keep = {str(r["mod"]) for r in fresh if r.get("kind") in ("easynpc", "pgpatcher", "lod", "grass")}
    elif ((culp := world.get("probable_mod") or (world.get("triage") or {}).get("probable_mod")
            or ((world.get("crash") or {}).get("mapping") or {}).get("probable_mod"))
            and culp != "unknown" and save.get("status") != "FAIL"
            and culp.casefold() not in {str(r.get("mod", "")).casefold() for r in fresh}):
        keep = {str(r["mod"]) for r in fresh}
    elif (world.get("status") == "CRASH" and world.get("reason") == "NEW_CRASH_LOG" and save.get("status") != "FAIL" and isinstance(dx := report.get("crash_diagnosis"), dict) and not dx.get("stale") and dx.get("status") == "DIAGNOSED"):
        if (names := crash_names(dx))[0] and not names[1]:
            keep = {str(r["mod"]) for r in fresh if r.get("kind") == "lod"}
            for m in sorted(keep): print(f"[autogen] kept {m} (lod): NEW_CRASH_LOG attributed to non-LOD plugins")
    report["autogen_rollback"] = (rows := autogen.rollback_fresh_outputs(ctx, (f"VERIFY_{world.get('status')}:{world.get('reason') or ''}" + (f"; save-check {save.get('reason')}" if save.get("status") == "FAIL" else "")), keep=keep))
    for row in rows: print(f"[autogen] rolled back {row['mod']} ({row['kind']}): {row['reason']}; quarantined until its inputs change")
    return rows
def go_bsod_preflight(ctx):  # advisory: never blocks go
    if Path(ctx.mo2).resolve().is_relative_to(Path(tempfile.gettempdir()).resolve()):
        return  # offline tests in TEMP never read the host's event log
    try: res = autogen.bsod_preflight_warning()
    except Exception as exc: res = _unverified(_err(exc))
    if res.get("status") == "WARN": print(f"[preflight] 警告：{res.get('message')}")
    elif res.get("status") != "OK": print(f"[preflight] {res.get('message') or '藍屏檢查沒有完成；不影響安裝。'}")
def verify_crash_diagnosis(ctx, report, since=None):
    import modops_audit, modops_autodebug, modops_loggates as lg, modops_stability as st
    try: dx = lg.diagnose_crash_log((st.latest_crash(ctx) or {}).get("log"), since=since if since is not None else modops_audit._last_clean_run(ctx))
    except Exception as exc: dx = {"status": "ERROR", "reason": type(exc).__name__}  # never masks the crash failure itself
    report["crash_diagnosis"] = dx
    print(f"[crash-diagnosis]{' [stale]' if dx.get('stale') else ''} {dx.get('status')}: {dx.get('faulting') or dx.get('reason')} {dx.get('module') or ''}{'; ' + cause if (cause := '; '.join(f'{k} {', '.join(dx[k][:3])}' for k in ('plugins', 'assets', 'formids') if dx.get(k))) else ''}; hints {[h['code'] for h in dx.get('hints') or ()]}")
    try: dx["quarantined"] = modops_autodebug.auto_quarantine_crash_dll(ctx, dx, read_catalogue(ctx))  # a second fresh crash in one add-on DLL
    except Exception as exc:
        print(f"[crash-diagnosis] WARNING: auto-quarantine failed: {_err(exc)}", file=sys.stderr)
    return dx
def crash_culprit(ctx, report, world):
    if held := (report.get("crash_diagnosis") or {}).get("quarantined"): return [held]
    if world.get("status") != "CRASH" or (name := world.get("probable_mod") or "unknown") == "unknown": return []
    import modops_autodebug
    if name.casefold() in {str(x.get("name") if isinstance(x, dict) else x).casefold() for x in load_json(ctx.catalogue).get("stability_baseline", [])}: return []
    row = modops_autodebug.quarantine(ctx, name, modops_autodebug.catalogue_for_quarantine(ctx))
    return row["mods"] if row.get("status") == "QUARANTINED" else print(f"[crash-diagnosis] {name} stays on: {row.get('reason')}") or []
def name_crash(ctx, report, world, since):
    if world.get("status") == "CRASH": verify_crash_diagnosis(ctx, report, since=since)
    if first_unnamed_crash(ctx, report, world): report["unnamed_crash"] = True
    elif off := [r["mod"] for r in rollback_fresh_autogen(ctx, report, world)] or crash_culprit(ctx, report, world): report["switched_off"] = off
def _prepare_in_session_new_game(ctx, spec):
    try:
        is_light, where = _esl_lookup(ctx)
        implicit = implicit_game_plugins(ctx)
        active = list(implicit) + [n for n in read_plugin_list(ctx.profile_dir / "plugins.txt", active_only=True)
                                   if n.casefold() not in {m.casefold() for m in implicit}]
        if (hit := where.get(modops_newgame.AP_PLUGIN.casefold())) is None: return None
        refs = modops_newgame.resolve_ap_refs(hit[0], active, is_light=is_light)
    except (OSError, ValueError, modops_newgame.NewGameError): return None
    try_or = modops_worldqa._try_or
    def _e3_hook(tag, pid):
        if tag in ("main_menu", "before_chargen", "before_ap_menu", "reload_menu") and os.name == "nt":
            try_or(lambda: ctypes.WinDLL("user32", use_last_error=True).SetCursorPos(0, 0), None, Exception)
        if tag in ("before_chargen", "reload_menu", "after_load"):
            try_or(lambda: __import__("modops_ime").GameImeGuard(pid).ensure(retry=True, phase="chargen"), None, Exception)
        shot_dir = ctx.profile_dir / "modops-worldqa" / "e3-latest"
        try_or(lambda: (shot_dir.mkdir(parents=True, exist_ok=True), modops_worldqa.capture_window(
            pid, shot_dir / f"e3-{tag}.png", timeout=3, max_width=modops_worldqa.VISION_MAX_W, max_bytes=modops_worldqa.VISION_MAX_B)), None, Exception)
    return {"spec": spec, "active": active, "refs": refs, "saves_dir": modops_newgame.resolve_saves_dir(ctx), "on_hook": _e3_hook}
def _record_in_session_c1(ctx, world):
    if world.get("status") != "PASS" or not isinstance(c1_data := world.get("c1"), dict) or not c1_data.get("vistas"): return None
    import modops_c1
    cfg = modops_c1.load_config()
    if (gated := modops_c1.gate(c1_data))[0] != "PASS": return None
    probe_fg = modops_stability._try(lambda: modops_stability.tune(ctx, dry_run=True, preset=modops_c1._with_fg(cfg["presets"][0], 1)), {})
    fg_cap = bool(probe_fg.get("frame_generation")) and not probe_fg.get("trp")
    fg_on = bool(c1_data.get("fg"))
    if fg_cap and not fg_on: return None  # non-TRP FG-capable GPU still needs FG-on A/B comparison
    preset = modops_stability.c1_winner_preset(ctx) or modops_stability._hw_preset(ctx)
    if not isinstance(preset, dict) or not preset.get("name"): return None
    winner, rb = modops_c1._with_fg(preset, int(fg_on)), go_readback(ctx)
    rb_status, fg_rollback = (rb or {}).get("status", "UNVERIFIED"), not fg_on
    rep_status = "PASS" if rb_status == "PASS" else ("FAIL" if rb_status == "FAIL" else "UNVERIFIED")
    rep_reason = ("C1_PASS_FG_OFF" if fg_rollback else "C1_PASS") if rep_status == "PASS" else ("READBACK_" + rb_status)
    trial = {"name": winner["name"], "variant": "fg-on" if fg_on else "fg-off", "status": "PASS",
             "reason": gated[1], "fg": fg_on, "vistas": c1_data["vistas"]}
    report = {
        "schema": modops_c1.SCHEMA, "status": rep_status, "reason": rep_reason, "presets": [trial],
        "winner": {"name": winner["name"], "preset": winner}, "fg_ab": None, "readback": rb,
        "fg_rollback": fg_rollback, "selected_fg": fg_on,
        "vistas": {r["key"]: r.get("frame_time") or {} for r in c1_data["vistas"]},
        "card": modops_stability.graphics_card(ctx), "render_dlls": modops_stability._render_dll_hashes(ctx),
        "in_session": True,
    }
    write_json(ctx.profile_dir / "modops-c1.json", report)
    ctx._go_report["quality_ladder"] = rep_status
    return _log_ret(f"[c1] {rep_status} ({rep_reason}): winner {winner['name']}, in-session single-launch", report)
def run_one_game_stage(ctx, args, entries):
    report, budget = ctx._go_report, ctx._go_launch_budget
    if report["mode"] == "BOOT_ONLY":
        print("[launch] single plain-profile BOOT_ONLY")
        success = launch(ctx, timeout=args.launch_timeout)
        booted = bool((info := getattr(ctx, "_last_game_launch", {})).get("booted"))
        report.update(plain_profile_boot="PASS" if booted else "UNVERIFIED", startup={"status": "PASS" if booted else "STARTUP_UNVERIFIED", "reason": "PLAIN_PROFILE_BOOT" if booted else "BOOT_FAILED"},
            game_closed=info.get("game_closed"), profile_restored=True, qa_safety=info.get("qa_safety"), ime=info.get("ime") or report["ime"], focus_incidents=info.get("focus_incidents") or [])
        if not (success and booted and info.get("game_closed") and budget.launch_attempts == 1 and len(budget.game_pids) == 1 and not budget.wer_clones):
            report["result"] = "BOOT_UNVERIFIED"
            return 1
        report["result"], report["prune"]["reason"] = "BOOT_ONLY_PASS", "BOOT_ONLY_MODE"
        return 0
    report["advisor_enabled"] = (review := modops_worldqa.advisor_wanted(ctx, args))
    print(f"[verify] one game: kDataLoaded -> COC Riverwood -> walk {modops_worldqa.WALK_SECONDS} s -> stability {modops_worldqa.IDLE_SECONDS} s, full UI+camera QA, then Whiterun and dungeon visits")
    launch_ts = time.time()
    check_requested = bool(getattr(args, "save_check", False) or getattr(args, "_smoke", False))
    pdir = getattr(ctx, "profile_dir", None)
    ng_spec = (load_json(ctx.catalogue).get("new_game") if getattr(ctx, "catalogue", None) and ctx.catalogue.is_file() else None)
    ng_old = _json_dict(pdir / "modops-newgame-e3.json") if pdir else {}
    ng_forced = "forced" if getattr(ctx, "force_e3", False) or os.environ.get("MODOPS_FORCE_E3") == "1" else ""
    ng_due = (isinstance(ng_spec, dict) and ng_spec.get("enabled") and ng_spec.get("ap_cycle", True) is not False
              and bool(modops_rules.decide(ctx, "new_game", ng_old.get("input_fingerprint") if ng_old.get("status") == "PASS" else None, ng_forced)[1]))
    ng_cfg, c1_due = (_prepare_in_session_new_game(ctx, ng_spec) if ng_due else None), (bool(_c1_due(ctx)) if pdir else False)
    try:
        world = modops_worldqa.world_qa(ctx, review=review, save_check=check_requested, visual_checks=True, unified=True,
                                        auto_repair=True, new_game=ng_cfg, **({"c1": True} if c1_due else {}))
    except TypeError:
        world = modops_worldqa.world_qa(ctx, review=review, save_check=check_requested, visual_checks=True)
    if c1_due: _record_in_session_c1(ctx, world)
    if isinstance(wng := world.get("new_game_e3") or world.get("new_game"), dict) and wng.get("status") == "PASS":
        fp_ng = modops_rules.decide(ctx, "new_game", None)[0]
        write_json(ctx.profile_dir / "modops-newgame-e3.json", {**wng, **({"input_fingerprint": fp_ng} if fp_ng else {})})
        ctx._go_report["new_game_e3"] = "PASS"
    note_first_start(ctx, world)
    if check_requested:
        report["save_check"] = (save := world.get("save_check") or _unverified("NO_SAVE_CHECK_EVIDENCE"))
        print(f"[save-check] PASS (save {save.get('size', 0) / (1024 * 1024):.1f} MB, reload {save.get('timings', {}).get('reload_s', 0):g} s)") if save.get("status") == "PASS" else print(f"[save-check] {save.get('status', 'UNVERIFIED')} ({save.get('reason', 'NO_SAVE_CHECK_EVIDENCE')})")
    report["startup"], report["world_status"] = world.get("startup") or report["startup"], world.get("status", "UNVERIFIED")
    report["focus_incidents"], ime = (world.get("evidence") or {}).get("focus_incidents") or [], world.get("ime") or report["ime"]
    report["ime"] = ime
    print(f"[ime] {ime.get('status', 'IME_UNVERIFIED')} (method={ime.get('method') or 'none'}, attempts={ime.get('attempt_count', len(ime.get('attempts') or []))}, readback={ime.get('after')}, error={ime.get('error') or 'none'})")
    # IME_UNVERIFIED is visual QA evidence, not a VERIFY_PASS veto:
    report["profile_restored"], report["game_closed"], report["plain_profile_boot"] = world.get("profile_restored") is True, world.get("game_closed") is True, "NOT_RUN_IN_VERIFY"
    print(f"[world] {report['world_status']} ({world.get('reason')}; attempts {modops_worldqa.attempt_chain(world)}): in-world stability {'verified' if world.get('status') == 'PASS' else 'not proven'}; see modops-world.json")
    if (resend := (world.get("evidence") or {}).get("coc_resend")) is not None: report["coc_resend"] = resend
    if world.get("status") == "PASS" and isinstance(resend, dict) and (resend.get("result") or {}).get("status") == "SENT": print("[world] PASS WORLD_PASS (coc resend: menu stall classified as QA trigger artifact)")
    if world.get("status") == "UNVERIFIED" and world.get("reason") in ("MENU_HUNG", "LOADING_STALL"): print(f"[world] UNVERIFIED {world['reason']}: menu responsiveness or loading stall; no coc resend")
    if (advisor_line := modops_worldqa.advisor_line(world)): print(advisor_line)
    gate = (world.get("status") == "PASS" and (not check_requested or report["save_check"].get("status") == "PASS")
            and report["startup"].get("status") == "PASS"
            and world.get("profile_restored") is True and world.get("game_closed") is True and not world.get("aborted")
            and not (world.get("evidence") or {}).get("cleanup_error")
            and budget.launch_attempts == 1 + (getattr(budget, "retry", None) is not None) and len(budget.game_pids) == 1 and not budget.wer_clones)
    if not gate:
        report["result"], report["prune"]["reason"] = "VERIFY_UNVERIFIED", "STARTUP_WORLD_OR_CLEANUP_NOT_PASS"
        stalled = world.get("reason") in ("MAIN_MENU_TIMEOUT", "SKSE_MESSAGE_STALL", "SKSE_INIT_STALL", "DATA_LOADED_STALL", "KDATALOADED_STALL")
        if (was_crash := world.get("status") == "CRASH") or stalled or (check_requested and report["save_check"].get("status") == "FAIL"):
            if stalled: world = {**world, "status": "CRASH"}
            name_crash(ctx, report, world, launch_ts)
        ar_off = [a["culprit"] for a in (world.get("auto_repair") or {}).get("actions") or ()
                  if isinstance(a, dict) and a.get("outcome") == "QUARANTINED" and a.get("culprit")]
        if ar_off: report["switched_off"] = list(dict.fromkeys([*(report.get("switched_off") or ()), *ar_off]))
        try: fb = __import__("modops_c1").demote(ctx.profile_dir, world, lambda p: _tune_with_runtime(ctx, preset=p))
        except Exception as exc: fb = print(f"[c1] perf demote failed: {type(exc).__name__}: {exc}")
        if fb: print(f"[c1] perf floor failed on {fb['from']}: next VERIFY uses {fb['to']} (FG {fb['fg']})"), report.update(c1_perf_fallback=fb)
        if was_crash: raise ModopsError(modops_worldqa.crash_message(world))
        return 1
    report["result"] = "VERIFY_UNVERIFIED"
    print("[prune] VERIFY_PASS: remove obsolete mods, archives and old backups")
    report["prune"] = {"ran": True, "reason": "PRUNE_UNVERIFIED"}
    try: prune(ctx, entries, archives=True)
    except (RuntimeError, OSError, subprocess.SubprocessError) as exc:
        report["prune"]["error"] = str(exc)
        if isinstance(exc, RuntimeError) and not isinstance(exc, DesktopLeaseError): raise ModopsError(f"prune refused: {exc}") from exc
        raise
    report["result"] = report["prune"]["reason"] = "VERIFY_PASS"
    return _log_ret("[launch] BOOTED: single verify launch (startup PASS, world PASS, game closed)", 0)
def run_acquire_only_inventory(ctx, entries, *, wait_seconds=None):
    _req((wait := 0 if wait_seconds is None else wait_seconds) >= 0, "--acquire-only --wait-seconds must be nonnegative")
    print(f"[acquire-only] inspecting {len((requested := [exact_nexus_file(e) if e["kind"] == "nexus" else e for e in entries if e.get("kind") in REMOTE_KINDS and requires_install(ctx, e)]))} required archive(s); wait up to {wait}s; no installation")
    found = acquire(ctx, requested, wait_seconds=wait, force=True, on_ready=None, inventory_only=True)
    for entry in requested:
        name, archive = entry["name"], entry.get("archive") or ""
        if name in found:
            path = found[name]
            print(f"[acquire-only] FOUND entry={name} archive={archive} source={'cache' if _in_cache(ctx, path) else 'downloads'} path={path}")
        else: print(f"[acquire-only] MISSING {(f"{entry['modid']}:{entry['fileid']}" if entry["kind"] == "nexus" else "-:-")} file={entry.get('file_name') or archive} archive={archive} entry={name}")
    missing = len(requested) - len(found)
    return _log_ret(f"[acquire-only] found {len(found)}, missing {missing}; exit {3 if missing else 0} (3=missing archives)", 3 if missing else 0)
def _go_save_check_enabled(args, settings):
    configured, smoke = settings.get("save_check", False), bool(getattr(args, "_smoke", False))
    _req(type(configured) is bool, "local-settings save_check must be boolean (true or false)")
    explicit = bool(getattr(args, "save_check", False))
    _req(not (smoke and getattr(args, "no_save_check", False)), "smoke requires save-check; --no-save-check is unavailable")
    if getattr(args, "no_save_check", False) or not (explicit or configured or smoke): return False
    return _log_ret("[save-check] ignored outside VERIFY (--no-world-qa)", False) if getattr(args, "no_world_qa", False) else _log_ret("[save-check] enabled by " + ("--save-check" if explicit else "smoke" if smoke else "local-settings"), True)
def _require_smoke_plan(ctx, entries):
    if getattr(ctx, "_size_selected", None) != 0: return
    expected = smoke_names(load_json(ctx.catalogue))
    _req((actual := {e["name"].casefold() for e in entries}) == expected, f"smoke plan changed or incomplete: missing={', '.join(sorted(expected - actual))}; unexpected={', '.join(sorted(actual - expected))}")
def go_compat_patches(ctx, entries):
    if ctx.dry or ctx.acquire_only: return {"status": "SKIPPED"}
    import modops_compat_patches as compat_patches
    try: summary = compat_patches.go_stage(ctx, entries)
    except Exception as exc: summary = _unverified(_err(exc))
    for r in (rep.get("rows") or ()) if (rp := ctx.profile_dir / compat_patches.REPORT_NAME).is_file() and rp.stat().st_mtime >= getattr(ctx, "_go_started", 0) and isinstance(rep := read_json_or(rp, {}), dict) else ():
        if r.get("kind") == "error" and r.get("state") == "TRUE" and (r.get("class") == "INCOMPATIBLE" or r.get("class") == "OBSOLETE" and r.get("mod")):
            _req(r["class"] == "OBSOLETE", f"[compat-patches] incompatible error on {r.get('plugin')}: {r.get('text') or 'see modops-compat-patches.json'}")
            vars(ctx).setdefault("_go_disable", set()).add(_log_ret(f"[compat-patches] auto-disabled obsolete error mod: {r['mod']} ({r.get('plugin')})", r["mod"]))
    return _log_ret("[compat-patches] " + compat_patches.summary_line(summary), summary)
def _timing(ctx, stage):
    now_t, (prev, start, rows) = time.perf_counter(), getattr(ctx, "_timings", (None, 0.0, {}))
    if prev:
        rows[prev] = round(rows.get(prev, 0) + now_t - start, 3)
        print(f"[timing] {prev} {now_t - start:.1f}s")
        if getattr(ctx, "_go_report_writable", True):
            with contextlib.suppress(OSError): write_json(ctx.profile_dir / "modops-timings.json", rows)
    ctx._timings = (stage, now_t, rows)
EVIDENCE_ASIDE, FIRST_START, GO_WAIT, CRASH_RELAUNCHES = "modops-world-aside.bin", "modops-first-start.json", 3, 5  # exit 3, as for a busy host lock: nothing was started, try again later
def go_start(args):
    require_pinned_rules(ctx := Context(args))
    ctx._go_started = time.time()
    args._smoke = ctx.size == modops_size.SMOKE if ctx.size is not None else modops_size.profile_size(ctx) == modops_size.SMOKE
    _req(not (args._smoke and getattr(args, "no_world_qa", False)), "smoke requires world QA; --no-world-qa is unavailable")
    args.save_check, entries = _go_save_check_enabled(args, ctx.local_settings), read_catalogue(ctx)
    print("[build] " + build_identity())
    if not ctx.dry:
        ctx._go_launch_budget, ctx._install_memo, ctx._go_report, ctx._go_report_writable = GameLaunchBudget(), {}, _go_verify_record(args), False
        args._go_receipt_context = ctx
    return SimpleNamespace(ctx=ctx, args=args, entries=entries, requirements={"fallback": True}, progressive=False, rebuild=True, snap=None, tuning=None, touched=[], payload=None, deferred={}, waiting_parents=[],
                           sorted=None, retexture=False, lod=False, open=[], relaunches=0, reused=False, pipeline_started=None, error=None)
def go_dry_run(go):
    if (go.ctx.profile_dir / "modops-requirements-cache.json").is_file():
        try:
            from modops_requirements import audit as requirements_audit, print_summary
            print(print_summary(requirements_audit(go.ctx, offline=True, persist=False)[1]))
        except Exception as exc: print("[requirements] audit unavailable: " + type(exc).__name__)
    print(f"DRY-RUN: {len(go.entries)} enabled entries for Skyrim {RUNTIME}; nothing written")
    said = __import__("modops_ready").words(go.ctx)["go"]
    for idx, (name, _) in enumerate((*GO_PLAN, *GO_INSTALL, *GO_BUILD, *GO_GAME), 1): print(f"{idx}. {name}: {said[name]}")
    print("Sources:", json.dumps(Counter(e.get("kind", "?") for e in go.entries), sort_keys=True))
    return _log_ret("Nexus is manual-click only; no website download automation", 0)
def go_preconditions(go):
    if go.ctx.acquire_only: return None
    import modops_ready as ready
    free = shutil.disk_usage(go.ctx.mo2).free
    for held, mark, key in ((skyrim_running(), "SKYRIM_ALREADY_RUNNING", "GAME_RUNNING"), (modops_worldqa.mo2_running(), "MO2_ALREADY_RUNNING", "MO2_OPEN"), (free < ready.MIN_FREE, "DISK_SHORT", "DISK_SHORT")):
        if held: return safe_go_failure_notice(f"[go] {mark}: " + ready.words(go.ctx)["due"][key].format(free >> 30), GO_WAIT)
    require_job_breakaway()
    go_bsod_preflight(go.ctx)
def go_recover(go):
    ctx = go.ctx
    initialize_go_profile_marker(ctx)  # first of all: it puts a profile back whose restore was cut
    require_owned_profile(ctx)
    recover_interrupted_go(ctx)
    evidence_back(ctx)
    ctx._go_report_writable = not ctx.acquire_only
    if ctx.acquire_only: return
    import modops_saves
    if modops_saves.fall_back(ctx):
        del ctx._playthrough
        go.entries = read_catalogue(ctx)
    modops_saves.repair(ctx, go.entries)
    autogen.recover_killed_lod(ctx)
    autogen.load_pending_lod(ctx)
    autogen.forgive_failures(ctx)
def go_plan(go):
    ctx, args = go.ctx, go.args
    due = _json_dict(ctx.profile_dir / "modops-due.json")
    weekly_due = due.get("run") == "WEEKLY_CHECK" and due.get("checked", 0) > (_json_dict(ctx.profile_dir / "modops-done.json").get("go_started") or 0)
    renew_ready = bool((_json_dict(ctx.profile_dir / "modops-plan-review.json").get("ready")))
    early_checked = False
    if not ctx.acquire_only and not weekly_due and not renew_ready and fastpath.proof(ctx):
        if (ctx.mo2 / "ModOrganizer.exe").is_file() and ctx.game and (ctx.game / "SkyrimSE.exe").is_file():
            observed = file_version(ctx.game / "SkyrimSE.exe")
            if observed == RUNTIME or observed.startswith(RUNTIME + "."):
                early_checked = True
                if (fast_code := go_decide(go)) is not None: return fast_code
                if not go.rebuild:
                    go._decided = True
                    return None
    before_plan_sig = [(e.get("name"), e.get("fileid")) for e in go.entries]
    lean_rep = modops_lean.run(ctx, entries=go.entries)
    if isinstance(lean_rep, dict) and any(r.get("rule") == "shadowed_mod" for r in lean_rep.get("removed") or ()): go.entries = read_catalogue(ctx)
    go_texture_tier(ctx, go.entries)
    describe_go_resize(ctx, load_json(ctx.catalogue), go.entries, allow_save_loss=bool(getattr(args, "allow_save_loss", False)))
    enforce_install_budget(ctx, go.entries)
    print("[tools] verify game 1.7.104, prepare pinned 7-Zip/Pandora")
    ctx.validate_live()
    if not ctx.acquire_only and (why := __import__("modops_bootstrap").repair_game_version(ctx)): raise ModopsError(why)
    _req((observed := file_version(ctx.game / "SkyrimSE.exe")) == RUNTIME or observed.startswith(RUNTIME + "."), f"game runtime {observed} is not {RUNTIME}")
    import modops_models
    print(modops_models.go_status_line(ctx.profile_dir))
    if not early_checked and not ctx.acquire_only and not weekly_due and not renew_ready:
        if (fast_code := go_decide(go)) is not None: return fast_code
        if not go.rebuild:
            go._decided = True
            return None
    if weekly_due:  # updates whose files are here or need no click; the rest goes to the download page
        try: run_update(argparse.Namespace(**{**vars(args), "apply": True, "wait_seconds": 0, "weekly": True}))
        except (ModopsError, RuntimeError, OSError, ValueError) as exc: print(f"[update] 每週更新檢查沒有完成（{_err(exc)}），沿用目前的版本")
        go.entries = read_catalogue(ctx)
    ctx._fomod_decider = functools.partial(__import__("modops_systemone").decide_fomod_choice, texture_tier=getattr(ctx, "_texture_tier", None))
    go_compat_patches(ctx, go.entries)
    go_renewal(ctx)
    from modops_requirements import curated_only
    try:
        from modops_requirements import audit as requirements_audit, print_summary
        go.entries, go.requirements = requirements_audit(ctx)
        if ctx._texture_tier: apply_texture_variants(ctx, go.entries)
        print(print_summary(go.requirements))
    except Exception as exc:
        print("[requirements] audit unavailable: " + type(exc).__name__)
        go.entries = curated_only(ctx, read_catalogue(ctx))
    _require_smoke_plan(ctx, go.entries)
    enforce_install_budget(ctx, go.entries)
    if early_checked and [(e.get("name"), e.get("fileid")) for e in go.entries] == before_plan_sig: go._decided = True
    if ctx.acquire_only: return run_acquire_only_inventory(ctx, go.entries, wait_seconds=args.wait_seconds)
def go_renewal(ctx):
    path = ctx.profile_dir / "modops-plan-review.json"
    if ctx.acquire_only or not path.is_file() or not (ready := (rev := _json_dict(path)).get("ready")): return None
    import modops_saves, modops_size, modops_sources
    slot = ""
    try:
        sm, cached = modops_saves.mode(ctx), getattr(ctx, "_plan_review_renewal_spec", None)
        ctx._plan_review_renewal_spec = None
        spec = cached[1] if cached and cached[0] == sm and isinstance(cached[1], dict) else modops_sources.discover_renewal_spec(ctx, discover=True, write=False, save_mode=sm)
        name = lambda s: next(modops_size._mod_name(c) for c in spec["slots"][s]["candidates"] if c["id"] == spec["plan"][s]["id"])
        live_ready = [s for s in ready if (spec["plan"].get(s) or {}).get("decision") == "UPGRADE_REPLACE"]
        held = [s for s in live_ready if modops_saves.waits(ctx, name(s))]
        unheld = [s for s in live_ready if s not in held]
        if live_ready != list(ready) or (not unheld and held): write_json(path, {**rev, "ready": unheld, **({"held": sorted({*(rev.get("held") or ()), *held})} if held else {})})
        if not (slot := unheld[0] if unheld else None): return None
        why = _promote_renewals(ctx, {**spec, "slots": {slot: spec["slots"][slot]}})
        write_json(path, {**rev, "ready": [s for s in unheld if s != slot], **({"held": sorted({*(rev.get("held") or ()), *held})} if held else {}), **({"failed": {**(rev.get("failed") or {}), slot: why}} if why else {})})
    except (ModopsError, RuntimeError, OSError, ValueError, KeyError) as exc: why = _err(exc)
    return _log_ret(f"[renew] {slot or 'renewal'}: " + (f"沒有替換（{why}），維持原本的模組" if why else "已換成較新的模組"), not why)
def go_decide(go):
    if getattr(go, "_decided", False):
        go._decided = False
        return None
    ctx, entries = go.ctx, go.entries
    go.progressive = ctx._size_selected > modops_size.VERIFIED_MAX or (ctx.mo2 / "modops" / modops_lean.LAST_GOOD).is_file()  # once a list passed, growing never waits for every click
    if ctx._go_report["mode"] != "VERIFY": return None
    since, size = fastpath.stored_pipeline_started(ctx), _json_dict(ctx.profile_dir / "modops-size.json")
    if go.progressive and since and size.get("deferred_names") and not size.get("deferred_retry") and getattr(ctx, "downloads", None) and ctx.downloads.is_dir() and not any(a.stat().st_mtime >= since and _archive_ext(a) for a in _nexus_watch_files(ctx)): entries = [e for e in entries if e["name"].casefold() not in {str(x).casefold() for x in size["deferred_names"]}]  # no new archive since the seal
    if not fastpath.current(ctx, entries, requires_install=requires_install):
        go.rebuild, go.pipeline_started = True, None
        return None
    if gates := critical_gate_failures(ctx, pipeline_started=since):
        go.rebuild, go.pipeline_started = True, None
        return print(f"[fastpath] critical gate open ({', '.join(r['id'] for r in gates)}): full prelaunch pipeline required")
    print("[fastpath] SHA-256 receipt current: unchanged install, every offline step skipped")
    go.entries, go.rebuild, go.pipeline_started = entries, False, since
    if not go_tested(go): return None
    ctx._go_report_writable = False  # nothing new was proved: the record of the last QA stays
    return go_final_gate(ctx)
def go_tested(go):
    import modops_ready
    inst = getattr(go.ctx, "_fastpath_install", None)
    go.ctx._fastpath_install = None
    if go.ctx._go_report["mode"] != "VERIFY" or go.relaunches or getattr(go.args, "retest", False): return False
    why = fastpath.untested(go.ctx, install_files=inst) or _c1_due(go.ctx) or ("" if (gate := modops_ready.gate(go.ctx))["ready"] else "final gate: " + ", ".join(gate["blockers"]))
    return _log_ret("[go] " + (f"game QA due: {why}" if why else "這組模組上次已通過測試，內容沒有變動，不必再啟動遊戲"), not why)
def go_final_gate(ctx, result=None):
    import modops_ready
    result = result or modops_ready.reconfirm(ctx)
    return _log_ret("\n".join("[go] " + line for line in modops_ready.gate_lines(result)), 0 if result["ready"] else 1)
LONE_FOLDERS = {"actors": "meshes/actors", "character": "meshes/actors/character"}  # animation folders packed without their parents
def _move_into(source, target):
    if not target.exists(): return target.parent.mkdir(parents=True, exist_ok=True), os.replace(source, target)
    for p in list(source.iterdir()):
        if (dest := _ci_child(target, p.name) or target / p.name).is_dir() and p.is_dir(): _move_into(p, dest)
        else: os.replace(p, _hidden_name(dest) if dest.exists() else dest)
    source.rmdir()
def _read_profile_strict(pf: Path):
    eol = "\r\n" if b"\r\n" in (raw := pf.read_bytes()) else "\n"
    encs = ("utf-8-sig",) if raw.startswith(b"\xef\xbb\xbf") else ("utf-8", "cp1252", *(() if os.name != "nt" else ("mbcs",)))
    for enc in encs:
        try: return raw.decode(enc), enc, eol
        except UnicodeDecodeError: continue
    raise UnicodeDecodeError("utf-8", raw, 0, min(1, len(raw)), f"undecodable profile file: {pf}")
def _other_enabled_plugins(ctx, skip_cf: str):
    dirs = ([_mod(ctx, m) for m in enabled_mods(ctx.profile_dir) if m.casefold() != skip_cf]
            if getattr(ctx, "profile_dir", None) and (Path(ctx.profile_dir) / "modlist.txt").is_file() else [])
    if getattr(ctx, "game", None): dirs.append(Path(ctx.game) / "Data")
    paths = [p for d in dirs if d.is_dir() for p in try_or(lambda d=d: list(d.iterdir()), (), OSError)
             if p.is_file() and p.suffix.casefold() in _PLUGIN_EXTS]
    return {p.name.casefold() for p in paths}, paths
def adjust_installed(ctx, entries):
    for entry in entries:
        if not _plain_dir(folder := _mod(ctx, entry["name"])): continue
        for sub in [p for p in folder.iterdir() if p.name.casefold() in LONE_FOLDERS and _plain_dir(p)]: _log_ret(f"[install] {entry['name']}: moved {sub.name}/ under meshes/", _move_into(sub, folder / LONE_FOLDERS[sub.name.casefold()]))
        meta, wanted = installed_meta(ctx, entry), normalized_exclusions(entry)
        if entry.get("kind") not in REMOTE_KINDS or not meta or {p.casefold() for p in meta.get("excluded", [])} == {p.casefold() for p in wanted}: continue
        back = [(p, _find_ci_file(folder, p + ".mohidden")) for p in meta.get("excluded", []) if p.casefold() not in {w.casefold() for w in wanted}]
        if any(not hidden and _find_ci_file(folder, p) is None for p, hidden in back): continue  # deleted by an older install: only the archive brings it back
        is_rp = lambda w: "/" not in w and Path(w).suffix.casefold() in _PLUGIN_EXTS
        to_hide = [p for p in (_find_ci_file(folder, w) for w in wanted) if p is not None]
        root_hide = {p.name.casefold() for p in to_hide if p.parent == folder and p.suffix.casefold() in _PLUGIN_EXTS}
        other_plugs, other_paths = _other_enabled_plugins(ctx, folder.name.casefold()) if root_hide or any(map(is_rp, wanted)) else (set(), [])
        if need_chk := root_hide - other_plugs:
            same = [p for p in folder.iterdir() if p.is_file() and p.suffix.casefold() in _PLUGIN_EXTS and p.name.casefold() not in root_hide]
            for pp in [*other_paths, *same]:
                ms = try_or(lambda p=pp: {m.casefold() for m in _vfs_tes4(p)["masters"]}, set(), (OSError, ValueError, struct.error))
                if hit := need_chk & ms: raise ModopsError(f"EXCLUDE_MASTER_REFERENCED: {sorted(hit)[0]} is required by {pp.name}")
        for hidden in (h for _, h in back if h): os.replace(hidden, hidden.with_name(hidden.name[:-len(".mohidden")]))
        for path in to_hide: os.replace(path, path.with_name(path.name + ".mohidden"))
        hid_plugs = {Path(w).name.casefold() for w in wanted if is_rp(w)
                     and _find_ci_file(folder, w) is None and _find_ci_file(folder, w + ".mohidden") is not None}
        upd_meta = {**meta, "excluded": wanted}
        if hid_plugs and isinstance(meta.get("plugins"), list): upd_meta["plugins"] = [p for p in meta["plugins"] if p.casefold() not in hid_plugs]
        if (strip_plugs := hid_plugs - other_plugs) and getattr(ctx, "profile_dir", None):
            for fn in ("plugins.txt", "loadorder.txt"):
                if (pf := Path(ctx.profile_dir) / fn).is_file():
                    text, enc, eol = _read_profile_strict(pf)
                    lines = text.splitlines()
                    kept = [ln for ln in lines if ln.lstrip("*").strip().casefold() not in strip_plugs]
                    if len(kept) != len(lines): atomic_replace_bytes(pf, (eol.join(kept) + (eol if kept else "")).encode(enc), durable=True)
        write_json(folder / ".modops-install.json", _log_ret(f"[install] {entry['name']}: excluded files applied in place", upd_meta))
        vars(ctx).setdefault("_install_memo", {}).clear()
def go_snapshot(go):
    ctx, entries = go.ctx, go.entries
    adjust_installed(ctx, entries)
    ctx.seven_zip = ensure_7zip(ctx)
    if needs_pandora(entries): ctx.pandora = with_dotnet(ctx, ensure_pandora, ctx)
    print(f"[plan] {len(entries)} selected catalogue entries")
    print(f"[plan] size {ctx._size_selected}: {len(entries)} selected catalogue entries ({ctx._size_higher_count} entries belong to larger sizes)")
    if modops_size.size_label(ctx._size_selected) == "UNVERIFIED":
        print(f"[size] {ctx._size_selected} UNVERIFIED: sizes above {modops_size.VERIFIED_MAX} have no static unattended-install audit")
    modops_stability.hardware_report(ctx, dxgi=True)
    if (disk := modops_stability.disk_preflight(ctx, entries))["warnings"]: print("[disk-preflight] " + "; ".join(disk["warnings"]))
    print_incomplete_payload(payload_report(ctx, entries))
    root_files = sorted(set(check_skse_sources(ctx) + [p.name for p in ctx.game.glob("skse64_*.dll")] + ["skse64_loader.exe", "d3dx9_42.dll"]))
    go.touched = [e["name"] for e in entries if e.get("kind") in REMOTE_KINDS and (flattened_install(_mod(ctx, e["name"])) or requires_install(ctx, e))] + ["ModOps - MCM Presets", "ModOps - CHT Fill", "ModOps - CHT Lstring Repair", "ModOps - First Run"]
    if os.environ.get("MODOPS_SKSE_ARCHIVE"): go.touched.append("SKSE Scripts")
    reserved_sep = set(_separator_inputs(ctx, entries))
    if _mod(ctx).is_dir(): go.touched += [f.name for f in _mod(ctx).iterdir() if f.name.casefold() not in reserved_sep and _separator_managed(f)]
    stale = list({p.name.casefold(): p for p in (*autogen.stale_dyndolod_resources(ctx, entries), *stale_owned_mods(ctx, entries))}.values())
    go.touched += [p.name for p in stale]
    ctx._modops_created_separators = set()
    go.snap = ctx._go_rollback_snapshot = snapshot(ctx, mods=go.touched, game_files=root_files)
    retire_stale_owned_mods(ctx, stale)
    autogen.disable_extra_dyndolod_resources(ctx, entries)
def go_install(go):
    ctx, entries = go.ctx, go.entries
    print("[install] import verified arrivals into original MO2/new owned profile")
    from modops_requirements import audit_installed_masters, curated_only, deactivate_waiting_parents, print_summary
    refusal, refused_names, audited = None, set(), not go.requirements.get("fallback")
    if audited:
        try: go.waiting_parents = deactivate_waiting_parents(ctx, entries, pending_providers=scheduled_provider_names(ctx, entries))
        except ModopsError as exc:
            refusal, refused_names = str(exc), set(getattr(exc, "affected", ()))
            print(f"[requirements] REFUSED unsafe deactivation: {refusal}; offering required Nexus downloads")
            print(f"[requirements] WARNING: unsafe deactivation skipped; parents kept as they were: {refusal}")
    _mod(ctx).mkdir(parents=True, exist_ok=True)
    ensure_skse(ctx)
    ensure_engine_part2(ctx)
    try: first_run = modops_first_run.install(ctx)
    except modops_first_run.FirstRunError as exc: raise ModopsError(f"[first-run] prelaunch component FAILED: {exc}") from exc
    print("[first-run] " + first_run["status"] + " " + first_run["sha256"])
    waiting, installed, ready_mods = {}, set(), {row["name"].casefold() for row in entries if not requires_install(ctx, row)}
    def install_arrival(entry, archive):
        waiting[entry["name"]], changed = (entry, archive), True
        while changed:
            changed = False
            for name, (cand, payload_archive) in [(n, row) for n, row in waiting.items() if all(str(req).casefold() in ready_mods for req in row[0].get("requires", ()))]:
                try: install_one(ctx, cand, payload_archive, replace=(_mod(ctx, cand["name"])).is_dir())
                except (ModopsError, zipfile.BadZipFile, zlib.error, subprocess.TimeoutExpired, UnicodeError, RuntimeError) as exc:  # OSError still aborts
                    if not (go.progressive and deferrable_install_error(exc)): raise
                    go.deferred[name] = _log_ret(f"[install] {'DEFERRED FOMOD' if isinstance(exc, FomodEscalation) or 'FOMOD' in str(exc) else 'DEFERRED'} {name}: {exc}", _err(exc))
                else: ready_mods.add(name.casefold()) or installed.add(name)
                del waiting[name]
                changed = True
    try: incoming = acquire(ctx, entries, wait_seconds=0 if go.progressive else go.args.wait_seconds, on_ready=install_arrival, deferred=go.deferred if go.progressive else None)
    except ModopsError as exc:
        if (refusal is None and not go.progressive) or not str(exc).startswith("waiting for ") or "manually clicked Nexus downloads" not in str(exc): raise
        outstanding = [e for e in entries if e.get("kind") == "nexus" and e["name"] not in getattr(ctx, "verified_nexus_md5", {}) and requires_install(ctx, e)]
        if not go.progressive and not (outstanding and refused_names and all(e.get("auto_requirement_of") and all(str(p).casefold() in refused_names for p in e["auto_requirement_of"]) for e in outstanding)): raise
        incoming = {}
        print("[requirements] WARNING: " + str(exc))
    if go.progressive and (unready := {e["name"].casefold() for e in entries if e["name"] in go.deferred or e["name"] in waiting or (e.get("kind") in REMOTE_KINDS and e["name"] not in installed and e["name"] not in getattr(ctx, "verified_nexus_md5", {}) and requires_install(ctx, e))}):
        while (more := {e["name"].casefold() for e in entries if e["name"].casefold() not in unready and unready & {str(r).casefold() for r in e.get("requires", ())}}): unready |= more
        ctx._go_deferred, entries = sorted(e["name"] for e in entries if e["name"].casefold() in unready), [e for e in entries if e["name"].casefold() not in unready]
        waiting = _log_ret(f"[acquire] DEFERRED {len(unready)} entry(s) pending download/FOMOD; size {ctx._size_selected} continues with {len(entries)} ready mods", {})
    if waiting:
        _req(refusal is not None, "downloaded parent(s) waiting for required installed mods: " + ", ".join(sorted(waiting)))
        print("[requirements] WARNING: downloaded mods held for dependencies: " + ", ".join(sorted(waiting)))
    if refusal is not None:
        print(f"[requirements] waiting for {len((missing_req := [e["name"] for e in entries if e.get("auto_requirement_of") and not (_mod(ctx, e["name"])).is_dir()]))} new requirement(s): {', '.join(sorted(missing_req)) or 'none'} (parents kept as they were)")
        if missing_req: print("[requirements] WARNING: manual Nexus files outstanding; review modops-nexus-click.html")
    if audited:
        try:
            entries = audit_installed_masters(ctx, entries, go.requirements)
            print(print_summary(go.requirements))
        except Exception as exc:
            print("[requirements] audit unavailable: " + type(exc).__name__)
            entries = curated_only(ctx, entries)
    entries = retire_superseded(ctx, entries)
    _require_smoke_plan(ctx, entries)
    go.entries, go.payload = entries, payload_report(ctx, entries, [e["name"] for e in entries if e["name"] in incoming or e["name"] in installed])
    print_incomplete_payload([row for row in go.payload if row.get("reason")])
    repair_mod_acls(ctx)
def retire_superseded(ctx, entries):
    import modops_saves as _saves
    save = None if getattr(ctx, "allow_save_loss", False) else _saves.playthrough(ctx)
    active = _saves._active(ctx) if save else None
    live = {e["name"].casefold() for e in entries
            if (_mod(ctx, e["name"])).is_dir() and not _no_game_payload(_mod(ctx, e["name"]), e)}
    cands = [e for e in entries if not e.get("save_held")
             and isinstance(sb := e.get("superseded_by"), list) and sb
             and all(str(s).casefold() in live for s in sb)]
    drop = {e["name"].casefold() for e in cands}
    if save and drop:
        while True:
            kept = {e["name"].casefold() for e in cands if e["name"].casefold() in drop
                    and (_mod(ctx, e["name"])).is_dir()
                    and _saves.unsafe(save, [_mod(ctx, e["name"])],
                                      [_mod(ctx, str(s)) for s in e["superseded_by"]], active, drop)}
            if not kept: break
            drop -= kept
    if not drop: return entries
    repo_cat = (ROOT / "config" / "modlist-catalog.json").resolve()
    if (not _dry(ctx) and getattr(ctx, "catalogue", None)
            and (cp_cat := Path(ctx.catalogue)).is_file() and cp_cat.resolve() != repo_cat):
        raw = load_json(cp_cat)
        rows = [{**r, "enabled": False} if isinstance(r, dict)
                and str(r.get("name", "")).casefold() in drop else r for r in raw.get("entries", ())]
        write_catalogue(cp_cat, {**raw, "entries": rows})
        ctx._selected_catalogue_hash = hash_file(cp_cat)
    gone = set(drop)
    while more := {e["name"].casefold() for e in entries if e["name"].casefold() not in gone
                   and any(str(n).casefold() in gone for k in ("requires", "patch_for") for n in (e.get(k) or ()))}:
        gone |= more
    return [e for e in entries if e["name"].casefold() not in gone]
def deferrable_install_error(exc):
    if isinstance(exc, RuntimeError) and not isinstance(exc, NotImplementedError) and not (type(exc) is RuntimeError and re.search(r"(?i)encrypted|password", str(exc))): return False
    return not re.search(r"(?i)\bMD5\b|SHA256 mismatch|not enough space|no space left|access is denied", str(exc))
def go_profile(go):
    ctx = go.ctx
    try: (_mod(ctx, "ModOps - MCM Presets")).mkdir(parents=True, exist_ok=True)
    except OSError as exc: print(f"[mcm] warning: cannot create preset overlay: {exc}")
    hide_stale_generator_copies(ctx)
    hide_excluded_local_files(ctx, go.entries)
    hide_dead_rule_files(ctx)
    try:
        if modops_sort.write_purposes(ctx):  # mods that joined without a Chinese note
            made = {e["name"]: e for e in load_json(ctx.catalogue)["entries"]}
            for e in go.entries: e.update({k: v for k in ("purpose_zh", "subtype") if (v := made.get(e["name"], {}).get(k))})
    except Exception as exc: print(f"[mo2] new mods get their note later: {_err(exc)}")
    print("[sort] deterministic fallback order")
    write_profile(ctx, go.entries)
    if (s_ini := ctx.profile_dir / "settings.ini").is_file():
        raw_s = profile_text(s_ini)
        upd_s = re.sub(r"(?im)^(Local(?:Settings|Saves))\s*=\s*false\b", r"\1=true", raw_s)
        for k in ("LocalSettings", "LocalSaves"):
            if not re.search(rf"(?im)^{k}\s*=", upd_s): upd_s = upd_s.rstrip() + f"\n{k}=true\n"
        if upd_s != raw_s: write_text(s_ini, upd_s)
    path = modops_size.commit_go_size(ctx, load_json(ctx.catalogue))
    if names := getattr(ctx, "_go_deferred", None): write_json(path, {**load_json(path), "deferred": len(names), "deferred_names": names, "deferred_reasons": go.deferred, "deferred_retry": getattr(ctx, "_acquire_retry", False)})
def go_settings(go):
    print("[tune] EngineFixes, Display Tweaks, local profile INIs")
    ctx, go.tuning = go.ctx, modops_stability.tune(go.ctx)
    try:
        report = modops_mcm.apply(ctx.mo2, ctx.profile_dir, (presets := load_json(ROOT / "config" / "mcm-presets.json")), dry_run=False, snapshot_dir=go.snap)
        require_mcm_presets(report)
        go_mcm_verify(ctx, presets, report)  # E6a: the apply just ran, so a FAIL is real
        modops_mcm.apply_runtime_settings(ctx)
    except ModopsError: raise
    except Exception as exc: raise ModopsError(f"[mcm] preset application FAILED: {exc}") from exc
    try: print(f"[oar] {__import__('modops_oar').apply(ctx)}")  # animations that never play because another mod always wins
    except Exception as exc: print(f"[oar] the animation order stays as it is: {_err(exc)}")
def go_clean_plugins(ctx):
    print(f"[clean-masters] {json.dumps(clean_official_masters(ctx))}")
    try:
        if not (dirty := modops_vfs_engine.dirty_plugins(ctx)["clean"]): return False
        if xedit_executable(ctx) is None: __import__("modops_xedit").ensure_xedit(ctx)
        paths = plugin_paths(ctx.mo2, ctx.game, enabled := ordered_mods(ctx.profile_dir))
        snapshot(ctx, mod_files=[paths[n.casefold()]["path"] for n in dirty], include_profile=False)
        rows = run_quick_auto_clean(ctx, dirty, enabled)
    except (ModopsError, OSError, ValueError, KeyError, subprocess.SubprocessError) as exc: return _log_ret(f"[clean-plugins] skipped: {_err(exc)}", False)
    print("[clean-plugins] " + "; ".join(f"{r['plugin']} {r['status']}" + (f" ({r['reason']})" if r.get("reason") else "") for r in rows))
    return any(r.get("changed") for r in rows)
def _active_set(ctx): return frozenset(p.casefold() for p in active_plugins_list(ctx.profile_dir))
def go_sort(go):
    from modops_stability import _sync_active_plugins_after_isolation, capacity, LOOT_PIN, loot_sort, skse_scan
    ctx, masterlist = go.ctx, go.ctx.tools / "loot-data/games/Skyrim Special Edition/masterlist.yaml"
    first_install = not masterlist.is_file()
    if go.sorted is None: go_clean_plugins(ctx)
    print("[capacity] 254 full / 4096 light; flag only safe ESPs")
    cap = annotate_plugin_light_mismatches(ctx, capacity(ctx, fix=True), go.entries)
    write_state_receipt(ctx, "modops-capacity.json", cap)
    _req(not cap["over_capacity"], "plugin capacity exceeded; see modops-capacity.json")
    plugin_gate(ctx, fix=True)
    print("[skse-scan] report SKSE DLL header and latest-launch evidence")
    scan = skse_scan(ctx, fix=False, exempt_mods=[x["name"] for x in load_json(ctx.catalogue).get("stability_baseline", [])])
    if scan.get("would_disable"): print(f"[skse-scan] {len(scan['would_disable'])} mods rejected in the latest matching-runtime log")
    write_json(ctx.profile_dir / "modops-skse-scan.json", scan)
    _sync_active_plugins_after_isolation(ctx)
    print(f"[loot] LOOT {LOOT_PIN['tag']} on a plugin-only view outside MO2 (pinned hash)")
    loot = go_loot(ctx, loot_sort)
    if first_install and masterlist.is_file() and go_clean_plugins(ctx): loot = go_loot(ctx, loot_sort)  # the first LOOT run brought the list of dirty plugins
    lock_lod_order(ctx)
    write_json(ctx.profile_dir / "modops-loot.json", loot)
    go.sorted = _active_set(ctx)
def go_textures(go):
    ctx = go.ctx
    go_deleted_records_gate(ctx)
    rep = run_texture_qa(ctx, go.entries, changed_mods=go.touched)
    if rep.get("purple_gate") == "FAIL" and (made := repair_textures(ctx, rep)): rep = run_texture_qa(ctx, go.entries, changed_mods=[*go.touched, *made])
    rep = _auto_quarantine_purple(ctx, go.entries, rep, go.touched)
    pg = int(rep.get("purple_pgpatcher") or 0)
    dyn = int(rep.get("purple_dyndolod") or 0) or sum(
        1 for r in rep.get("rows") or ()
        if isinstance(r, dict) and r.get("severity") == "PURPLE" and "dyndolod output" in str(r.get("mod") or "").casefold()
    )
    pg_ok = not pg or (any("pgpatcher output" in e["name"].casefold() for e in go.entries if e.get("enabled", True)) and find_pgpatcher(ctx) is not None)
    own = bool(pg + dyn) and rep.get("purple_outside_allowlist") == pg + dyn and pg_ok
    _req(rep.get("purple_gate") != "FAIL" or own, f"purple texture gate FAIL ({rep.get('purple_outside_allowlist', 0)} winning meshes outside allowlist); see modops-textures.json")
    go.retexture = rep.get("status") != "COMPLETE" or rep.get("purple_gate") != "PASS"  # a partial or failed first pass is always redone
def go_generate(go):
    ctx = go.ctx
    print("[lstring] repair malformed CHT plugins before the generators (EasyNPC input)")
    go_lstring_repair(ctx)
    print("[generate] Pandora, BodySlide, EasyNPC, PGPatcher")
    go.retexture |= bool(generate(ctx, go.entries))
    if hide_stale_generator_copies(ctx): write_profile(ctx, go.entries, keep_plugin_order=True)
    go_e5_report(ctx)  # E5: a FAIL stops go after generate
    plugin_gate(ctx, fix=True)
    repair_active_masters(ctx)
    if _active_set(ctx) != go.sorted:
        print("[loot] a step added or removed a plugin: limits and LOOT again")
        go_sort(go)
def go_lod(go):
    ctx, result = go.ctx, run_lod_chain(go.ctx, go.entries)
    go.lod = result.get("status") == "CURRENT"
    if failed := lod_grass_failure(result, None): go.open.append(_log_ret(f"[lod] {failed}：遠景 LOD 沒有建好，其他項目繼續，下次會再試", failed))
    if not go.lod: return
    if any(r.get("kind") == "lod" for r in getattr(ctx, "_autogen_fresh", None) or ()):
        go.retexture = True
        modops_mcm.apply_runtime_settings(ctx)  # moves DynDOLOD's swap INI to where the game reads it
    if enable_lod_outputs(ctx, autogen.lod_chain_state(ctx)["present"], go.entries):
        plugin_gate(ctx, fix=True)
        repair_active_masters(ctx)
    lock_lod_order(ctx)
def go_patch(go):
    print("[conflict-patch] forward tagged and carried conflict winners after LOOT")
    go_classic_mcm(go.ctx)
    go_conflict_patch(go.ctx, go.entries)
def go_lod_patch(go):
    if not any(r.get("kind") == "lod" for r in getattr(go.ctx, "_autogen_fresh", None) or ()): return
    before = go.ctx._go_report.get("conflict_patch")
    if (go_conflict_patch(go.ctx, go.entries) or {}).get("status") == "CURRENT" and before: go.ctx._go_report["conflict_patch"] = before
def go_chinese(go):
    ctx = go.ctx
    print("[localize] existing zh-TW and font overlays")
    localize(ctx, go.entries)
    print("[cht] generate Traditional Chinese fill")
    repair_cht_fill_private_acl(ctx)
    go_cht_fill(ctx, lstring=(ctx._go_report.get("conflict_patch") or {}).get("status") == "GENERATED")  # the generators' own repair pass covered everything else
    if ctx.lang != "en": __import__("modops_model_translate").go_model_translation(ctx, refill=lambda: go_cht_fill(ctx, lstring=False))
def go_faces(go):
    print("[face-forward] repair winning NPCs whose head parts no longer exist")
    go.retexture |= bool((go_face_forward(go.ctx, go.entries) or {}).get("changed"))
def go_grass(go):
    ctx, unsafe = go.ctx, []
    if modops_done.grass_off(ctx): return print("[grass] this list uses no grass cache")
    def build(c, **kw):
        try: return modops_stability.grass_precache(c, **kw)
        except Exception as exc:
            if _grass_safety_failure(exc): unsafe.append(exc)
            raise
    try: inputs = modops_ngio.fingerprint(ctx)
    except Exception: inputs = ""
    result = autogen.grass_after_verify(ctx, _scale(ctx), autogen.default_hooks(ctx), grass_precache=build, fingerprint=inputs)
    try: grass = {} if unsafe else ({"status": result["cache"]} if result.get("status") == "CURRENT" and result.get("cache") else build(ctx, execute=False))
    except (ValueError, OSError, subprocess.TimeoutExpired) as exc: grass = {"status": "SKIPPED", "reason": str(exc)}
    if unsafe: raise unsafe[0]
    grass.update(runtime_evidence="UNVERIFIED", policy=grass_apply_policy(ctx, grass), **({"build": result} if result.get("status") not in ("CURRENT", "DISABLED") else {}))
    write_json(ctx.profile_dir / "modops-grass-status.json", grass)
    print(f"[grass] {result.get('status')}: cache {grass['status']}; offline evidence only, runtime UNVERIFIED")
    if failed := lod_grass_failure(None, result): go.open.append(_log_ret(f"[grass] {failed}：草地快取沒有建好，其他項目繼續，下次會再試", failed))
def go_gates(go):
    ctx, entries = go.ctx, go.entries
    write_json(ctx.profile_dir / "modops-baseline.json", (baseline := modops_stability.baseline_status(ctx, entries)))
    _req(baseline["ready"], "stability baseline missing/outdated: " + ", ".join(x["name"] for x in baseline["blockers"][:12]) + " (see modops-baseline.json). Installation retained for resumability.")
    if baseline["unverified"]: print("[baseline] UNVERIFIED publisher/runtime or installed versions: " + ", ".join(baseline["unverified"][:14]))
    plugin_gate(ctx, fix=True)
    repair_active_masters(ctx)
    import modops_saves
    _req(not (gone := modops_saves.lost(ctx)), modops_saves._say(ctx, "lost", (", " if _en(ctx) else "、").join(gone[:3])))
    require_generator_ownership(ctx)
    require_valid_load_order(ctx)
    write_json(ctx.profile_dir / "modops-order.json", {"schema": "modops.order.v1", "problems": (wrong := modops_sort.problems(ctx))})
    print(f"[order] {len(wrong)} problem(s): translated copies carry the game data of their mod, patches win over the mod they are made for")
    go.open += [_log_ret("[order] " + line, line) for line in wrong[:20]]
    go_refcount_report(ctx)
    cap = post_cht_capacity_gate(ctx, modops_stability.capacity, entries)
    try:
        print(modops_compat.summary((report := modops_compat.compat(ctx, entries=entries, payload=go.payload))))
    except Exception as exc: raise ModopsError(f"[compat] compat check unavailable: {type(exc).__name__}: {exc}") from exc
    require_compatible_plugins(report)
    if go.lod: go_lod_gate(ctx, cap)
    ctx._go_report["static_checks"] = __import__("modops_audit").static_findings(ctx)
    for line in ctx._go_report["static_checks"]: print("[static] " + line)
    if go.retexture:
        lod_mods = [m for m in (autogen.lod_chain_state(ctx).get("present") or ()) if isinstance(m, str)] if getattr(ctx, "mo2", None) else []
        changed = [*(e["name"] for e in entries if e.get("kind") == "generated"), *lod_mods, "ModOps - Conflict Patch", "ModOps - CHT Fill"]
        run_texture_qa(ctx, entries, changed_mods=changed)
def go_lod_gate(ctx, cap):
    is_master, tail, masters_of = _lod_order_inputs(ctx)
    is_light, where = _esl_lookup(ctx)
    report = modops_lod.post_lod_report(ctx, cap, implicit=[n for n in implicit_game_plugins(ctx) if n.casefold() in where], is_master=is_master, is_light=is_light, tail=tail, masters_of=masters_of, fingerprint_now=autogen.lod_fingerprint(ctx), count_refs=modops_refcount.count_refs)
    write_json(ctx.profile_dir / modops_lod.GATES_FILE, report)
    _req(report["status"] == "PASS", f"LOD gate FAIL ({modops_lod.GATES_FILE}): " + "; ".join(report["problems"][:4]))
def go_final_scan(go):
    final_english_report(go.ctx)
    require_critical_gates(go.ctx)
def go_gpu_wait(go):
    import modops_ready
    if dry := modops_ready.dry_judges(go.ctx):
        raise ModopsError(f"AI quota exhausted ({', '.join(dry)}); no model can review the game screen. Testing resumes automatically when quota returns." if getattr(go.ctx, "lang", "zh") == "en" else f"AI 額度用完（{'、'.join(dry)}），測試畫面沒有人能判讀；額度恢復後會自動接續")
    if not _en(go.ctx) or cht_fill_enabled(go.ctx.profile_dir):
        check_cht_fill_receipt(_mod(go.ctx, "ModOps - CHT Fill"), "before-launch", cht_fill_enabled(go.ctx.profile_dir))
    game_launch_claim(None)
def go_again(go):
    ctx, report = go.ctx, go.ctx._go_report
    if go.relaunches >= CRASH_RELAUNCHES or not (report.get("switched_off") or report.get("unnamed_crash")): return False
    off, _ = report.pop("switched_off", []), report.pop("unnamed_crash", None)
    go.relaunches, go.rebuild, ctx._go_launch_budget = go.relaunches + 1, True, GameLaunchBudget()
    report.setdefault("crash_relaunches", []).append({"switched_off": off, "world_status": report.get("world_status"), "crash_diagnosis": report.pop("crash_diagnosis", None)})
    print("[go] " + (f"遊戲測試時當機，已關閉「{'、'.join(off)}」" if off else "遊戲測試沒有通過，看不出是哪個模組，先不關任何東西") + f"，重新整理後再測一次（第 {go.relaunches} 次，最多 {CRASH_RELAUNCHES} 次）")
    return True
@contextlib.contextmanager
def beside_the_test(ctx):
    world = ctx.profile_dir / "modops-world.json"
    atomic_replace_bytes(ctx.profile_dir / EVIDENCE_ASIDE, b"+" + world.read_bytes() if world.is_file() else b"")
    budget, ctx._go_launch_budget = ctx._go_launch_budget, None
    try: yield
    finally:
        ctx._go_launch_budget = budget
        evidence_back(ctx)
def evidence_back(ctx):
    world, aside = ctx.profile_dir / "modops-world.json", ctx.profile_dir / EVIDENCE_ASIDE
    if not aside.is_file(): return
    if data := aside.read_bytes(): atomic_replace_bytes(world, data[1:])
    else: world.unlink(missing_ok=True)
    aside.unlink()
def list_key(ctx):
    mine, mods = lambda n: n.startswith("ModOps - ") or LOD_OUTPUT.match(n), autogen.enabled_mods(ctx.profile_dir)
    made = {p.name.casefold() for n in mods if mine(n) for p in (_mod(ctx, n)).glob("*.es[pml]")}
    return sha256_json([[n for n in mods if not mine(n)], [p for p in active_plugins_list(ctx.profile_dir) if p.casefold() not in made and not p.startswith("ModOps - ")]])
def note_first_start(ctx, world):
    if (world.get("evidence") or {}).get("data_loaded"): write_json(ctx.profile_dir / FIRST_START, {"list": list_key(ctx), "at": time.time()})
def go_first_start(go):
    ctx = go.ctx
    if ctx._go_report["mode"] != "VERIFY" or _json_dict(ctx.profile_dir / FIRST_START).get("list") == list_key(ctx) or not {"grass", "texgen", "dyndolod"} & modops_rules.pending(ctx).keys(): return
    print("[first-start] 模組清單有變：先開一次遊戲到主選單，再做草地和遠景")
    since = time.time()
    with beside_the_test(ctx): res = modops_worldqa.world_qa(ctx, menu_only=True)
    print(f"[first-start] {res.get('reason')}")
    note_first_start(ctx, res)
    stalled = res.get("reason") in ("MAIN_MENU_TIMEOUT", "SKSE_MESSAGE_STALL", "SKSE_INIT_STALL", "DATA_LOADED_STALL", "KDATALOADED_STALL")
    if res.get("status") != "CRASH" and not stalled: return
    name_crash(ctx, ctx._go_report, {**res, "status": "CRASH"} if stalled else res, since)
    if go_again(go): return 1
    if ctx._go_report.get("switched_off") or stalled or res.get("reason") == "DLL_DIALOG": raise ModopsError(modops_worldqa.crash_message(res))
def go_game(go):
    ctx, report = go.ctx, go.ctx._go_report
    try: outcome = run_one_game_stage(ctx, go.args, go.entries)
    except ModopsError:
        if not (report.get("switched_off") or report.get("unnamed_crash")) or go.relaunches >= CRASH_RELAUNCHES: raise
        outcome = 1
    if outcome and go_again(go): return 1
    if not _en(ctx) or cht_fill_enabled(ctx.profile_dir):
        try: check_cht_fill_receipt(_mod(ctx, "ModOps - CHT Fill"), "after-game", cht_fill_enabled(ctx.profile_dir))
        except ModopsError as exc:
            print("[cht] " + str(exc))
            if report.get("result") == "VERIFY_PASS": post_verify_failed(ctx, "CHT_FILL_RECEIPT")
            return 1
    if outcome or go_readback_failed(ctx, outcome): return outcome or 1
    if report["mode"] == "VERIFY": autogen.clear_pending_lod(ctx)
def _c1_due(ctx): return why if (why := str(_json_dict(ctx.profile_dir / "modops-c1.json").get("reason"))).startswith("C1_STALE") else ""
def go_quality(go):
    ctx = go.ctx
    if ctx._go_report["mode"] != "VERIFY" or not _c1_due(ctx): return
    with beside_the_test(ctx):
        try: ctx._go_report["quality_ladder"] = go_c1(ctx).get("status")
        except (ModopsError, OSError, ValueError, KeyError, subprocess.SubprocessError) as exc: print(f"[c1] 畫質測試沒有完成（{_err(exc)}），沿用目前的設定")
def go_new_game(go):
    if (go.ctx._go_report or {}).get("new_game_e3") == "PASS":
        if pdir := getattr(go.ctx, "profile_dir", None):
            if isinstance(old := _json_dict(ep := pdir / "modops-newgame-e3.json"), dict) and old.get("status") == "PASS":
                if fp := modops_rules.decide(go.ctx, "new_game", None)[0]: write_json(ep, {**old, "input_fingerprint": fp})
        return None
    return e3_last_step(go.ctx, 0) or None
GO_PLAN = (("preconditions", go_preconditions), ("recover", go_recover), ("plan", go_plan), ("decide", go_decide))
GO_INSTALL = (("snapshot", go_snapshot), ("install", go_install))
GO_BUILD = (("profile", go_profile), ("settings", go_settings), ("sort", go_sort), ("texture_qa", go_textures),
            ("generate", go_generate), ("conflict_patch", go_patch), ("first_start", go_first_start), ("grass", go_grass), ("lod", go_lod), ("lod_patch", go_lod_patch), ("cht_fill", go_chinese),
            ("face_forward", go_faces), ("gates", go_gates), ("final_scan", go_final_scan))
GO_GAME = (("gpu_wait", go_gpu_wait), ("game", go_game), ("quality", go_quality), ("new_game", go_new_game))
def go_run_steps(go, steps):
    for name, step in steps:
        _timing(go.ctx, name)
        try: code = step(go)
        except BaseException as exc:
            said = __import__("modops_ready").words(go.ctx)["go"]
            go.ctx._go_report["stopped_at"] = safe_go_failure_notice(said["stopped"].format(said[name], str(exc)[:200] or type(exc).__name__), said[name])
            raise
        if code is not None: return code
def go_build(go):
    go.rebuild = False
    go.open.clear()  # a rebuild after a crash may have repaired it
    try:
        try: go_run_steps(go, GO_BUILD if go.snap else (*GO_INSTALL, *GO_BUILD))
        finally: toolpins.settle(go.ctx)  # before the profile goes back: it reads what the tools read
    except BaseException:
        if go.snap: restore_go_failure(go.ctx, go.tuning, go.snap)
        if go.waiting_parents:
            try: __import__("modops_requirements").deactivate_waiting_parents(go.ctx, go.entries)
            except Exception as exc: print("[requirements] waiting parent re-deactivation failed: " + type(exc).__name__)
        raise
def go_reuse(go):
    ctx, old = go.ctx, _json_dict(go.ctx.profile_dir / "modops-verify.json")
    new, go.reused = {k: v for k, v in ctx._go_report.items() if k in ("tools", "conflict_patch", "final_english", "mcm_verify", "deleted_records", "texture_tier")}, True
    ctx._go_report = {**old, **new, "reused_from": old.get("last_clean_verify")}
    ctx._go_launch_budget.launch_attempts, ctx._go_launch_budget.game_pids = old.get("launch_attempts", 0), set(old.get("game_pids") or ())
    ctx._go_started = go.pipeline_started = fastpath.stored_pipeline_started(ctx)
    return _log_ret(f"[go] 沿用 {str(old.get('last_clean_verify'))[:10]} 的測試結果", 0)
def go_finish(go, outcome):
    ctx = go.ctx
    if ctx._go_report["mode"] != "VERIFY": return outcome
    _timing(ctx, "report")
    if go.open: ctx._go_report["open_steps"] = go.open
    done = go_done_report(ctx, pipeline_started=go.pipeline_started)
    outcome = critical_outcome(done, outcome) or int(bool(go.open))
    try: fastpath.final_seal(ctx, go.entries, outcome, done, pipeline_started=go.pipeline_started or ctx._go_started)
    except (OSError, ValueError, TypeError) as exc: print("[fastpath] final seal refused: " + type(exc).__name__)
    if outcome == 0 and (done or {}).get("status") == "DONE": write_json(ctx.mo2 / "modops" / modops_lean.LAST_GOOD, {"at": time.time()})
    if go.reused: return go_final_gate(ctx)
    if done and done.get("ready"): go_final_gate(ctx, done["ready"])
    return outcome
@_exclusive_go_profile
@_record_go_verification
def run_go(args):
    go = go_start(args)
    if go.ctx.dry: return go_dry_run(go)
    hcache = go.ctx.mo2 / "modops" / "tool-inputs" / "stat-hashes.marshal"
    hash_cache(hcache)
    try:
        with modops_rules.shared_scan(go.ctx):
            if (code := go_run_steps(go, GO_PLAN)) is not None: return code
        while True:
            if built := go.rebuild: go_build(go)
            if go.rebuild: continue  # a mod crashed the first start and is off now
            if built and go_tested(go):
                code = go_reuse(go)
                break
            try: code = go_run_steps(go, GO_GAME) or 0
            except ModopsError as exc: code, go.error = 1, exc
            if not go.rebuild: break
        code = go_finish(go, code)
        _timing(go.ctx, None)
        if go.error: raise go.error
        return code
    finally: hash_cache(hcache, save=True)
def critical_gate_failures(ctx, *, pipeline_started=None, warn=False):
    if ctx.dry: return []
    rows = modops_done.critical_rows(ctx, go_started=getattr(ctx, "_go_started", None), pipeline_started=pipeline_started)
    if warn:
        for row in (row for row in rows if row.get("warning")): print(f"[critical] WARN {row['id']}: {row['warning']}")
    return [r for r in rows if r["status"] != modops_done.DONE]
def _critical_text(rows): return "; ".join(f"{r['id']} {r['status']}: {r['reason']}" for r in rows)
def require_critical_gates(ctx, *, pipeline_started=None):
    _req(not (failures := critical_gate_failures(ctx, pipeline_started=pipeline_started, warn=True)), "critical gate FAIL, game not launched: " + _critical_text(failures))
def critical_outcome(report, outcome):
    failures = modops_done.critical_open(report)
    return safe_go_failure_notice("[done] critical row NOT_DONE, exit 1: " + _critical_text(failures), 1) if outcome == 0 and failures else outcome
def go_readback_failed(ctx, outcome):
    if outcome != 0 or ctx._go_report["mode"] != "VERIFY": return False
    if (readback := go_readback(ctx))["status"] != "FAIL": return False
    post_verify_failed(ctx, "READBACK: " + "; ".join(readback["differences"][:5]))
    return True
def go_done_report(ctx, *, pipeline_started=None):
    if ctx.dry: return None
    ctx._done_written = True
    try:
        report, budget = getattr(ctx, "_go_report", None), getattr(ctx, "_go_launch_budget", None)
        if isinstance(report, dict) and budget is not None: report.update(budget.record())
        report = modops_done.done_report(ctx, getattr(ctx, "_go_report", None), go_started=getattr(ctx, "_go_started", None), pipeline_started=pipeline_started, from_go=True)
    except Exception as exc: return safe_go_failure_notice(f"[done] report unavailable: {type(exc).__name__}: {str(exc)[:200]}", None)
    return safe_go_failure_notice("[done] " + report["status"] + (": " + ", ".join(open_rows) if (open_rows := [r["id"] for r in report["rows"] if r["status"] != "DONE"]) else ""), report)
FINALSCAN_ZERO = ("english_left", "japanese_left", "raw_keys", "translation_file_problems", "mojibake_left", "taiwan_unify_left", "missing_glyphs", "desc_ini_english_left")
FINALSCAN_EN_ZERO = ("raw_keys", "translation_file_problems", "mojibake_left")
def final_english_report(ctx):
    if ctx.dry: return None
    path, zero = ctx.profile_dir / "modops-finalscan.json", FINALSCAN_EN_ZERO if (lang := getattr(ctx, "lang", "zh")) == "en" else FINALSCAN_ZERO
    clean = (old := _json_dict(path)).get("ok") is True and not any((old.get("counts") or {}).get(k, 1) for k in zero)
    fp, why = modops_rules.decide(ctx, "final_scan", old.get("input_fingerprint") if clean else None, lang=lang)
    if not why:
        print("[english] final winners CURRENT (input fingerprint unchanged)")
        report = {**old, "cached": True}
    else:
        try: report = __import__("modops_finalscan").verify_final_winners(ctx)
        except (OSError, ValueError, KeyError, TypeError, ModopsError) as exc: report = {"schema": "modops.finalscan.v1", "ok": False, "error": f"{type(exc).__name__}: {str(exc)[:300]}"}
        report.update({"input_fingerprint": fp} if fp else {})
    if zero is FINALSCAN_EN_ZERO and not report.get("error"): report.update(lang="en", ok=not any((report.get("counts") or {}).get(k) for k in zero))
    write_state_receipt(ctx, path.name, report)
    c = report.get("counts") or {}
    print(f"[english] final winners: {'PASS' if report.get('ok') else 'FAIL'}; english_left={c.get('english_left')} japanese_left={c.get('japanese_left')} raw_keys={c.get('raw_keys')} translation_file_problems={c.get('translation_file_problems')} mojibake_left={c.get('mojibake_left')} taiwan_unify_left={c.get('taiwan_unify_left')} missing_glyphs={c.get('missing_glyphs')}")
    if _rep(ctx) is not None: ctx._go_report["final_english"] = "PASS" if report.get("ok") else "FAIL"
    try: modops_rules.mark(ctx)
    except (OSError, ValueError) as exc: print(f"[tool] marks not written, the next go decides again: {_err(exc)}")
    return report
def require_mcm_presets(report):
    blockers = report.get("blockers", [])
    _req(not blockers, "[mcm] required preset FAILED: " + "; ".join(f"{i['preset']} ({i['file']}): {i['reason']}" for i in blockers[:12]))
    return True
def require_compatible_plugins(report):
    blockers = report.get("launch_blockers", [])
    _req(not blockers, f"PLUGIN_BAD launch blocked: {', '.join(row['mod'] + ': ' + row['plugin'] for row in blockers[:12])}; see modops-compat.json")
    return True
KEEP_BACKUPS = 3
def _rmtree(path: Path): shutil.rmtree(path, onerror=lambda fn, target, _e: (os.chmod(target, 0o700), fn(target)))
def stale_owned_mods(ctx, entries):
    _, victims = _prune_plan(ctx, entries, False)
    return [Path(p) for p in victims["mods"] if (Path(p) / ".modops-install.json").is_file() and not Path(p).is_symlink()]
def drop_modlist_entries(ctx, names):
    modlist, drop = ctx.profile_dir / "modlist.txt", {str(n).casefold() for n in names}
    if not drop or not modlist.is_file(): return 0
    lines = _lines(modlist)
    if len((kept := [ln for ln in lines if not (ln[:1] in "+-" and ln[1:].strip().casefold() in drop)])) == len(lines): return 0
    write_text(modlist, "\n".join(kept) + "\n")
    return len(lines) - len(kept)
def evict_rows(ctx, entries):
    import modops_sources
    bad = modops_sources.blocked_fn()
    gone = {e["name"].casefold(): "blocked" if bad(e) else "INCOMPLETE" for e in entries if e.get("kind") not in ("generated", "tool") and (bad(e) or ((f := _mod(ctx, e["name"])).is_dir() and _no_game_payload(f, e)))}
    if gone and not _dry(ctx) and ctx.catalogue.is_file() and ctx.catalogue.resolve() != (ROOT / "config" / "modlist-catalog.json").resolve():
        pidx = provenance_index(ctx)
        record_provenance(prov_path(ctx), "evicted", *({**(resolve_provenance((d := _json_dict(_mod(ctx, e["name"], ".modops-install.json"))).get("sha256") or "", pidx) or {}), **d, **e} for e in entries if e["name"].casefold() in gone))
        write_catalogue(ctx.catalogue, {**(raw := load_json(ctx.catalogue)), "entries": [{k: e.get(k) for k in ("name", "modid", "repo")} | {"enabled": False, "evicted": gone[e["name"].casefold()]} if isinstance(e, dict) and str(e.get("name", "")).casefold() in gone else e for e in raw["entries"]]})
    return sorted(gone)
def retire_stale_owned_mods(ctx, victims):
    names = []
    for folder in victims:
        if ctx.dry:
            print(f"[retire] would remove stale owned mod {folder.name}")
            continue
        require_desktop_lease("prune_delete")
        _rmtree(folder)
        names.append(folder.name)
    dropped = drop_modlist_entries(ctx, names)
    if names: print(f"[retire] removed {len(names)} stale owned mod folder(s), {dropped} modlist row(s): {', '.join(names)}")
    return names
def _kept_disabled_entries(ctx):
    catalog = read_json_or(ctx.catalogue, {}) if ctx.catalogue.is_file() else {}
    return [e for e in (catalog.get("entries", []) if isinstance(catalog, dict) else []) if isinstance(e, dict) and isinstance(e.get("name"), str) and (e.get("keep_installed") is True if e.get("enabled", True) is False else _en(ctx) and entry_category(e) == "Translation")]  # en: switched off, never deleted
_ARC_TS_RE = re.compile(
    r"(?i)^.+? ([1-9]\d{0,6}) (?:v?\d+(?:[._-]\w+)+|v?[0-9]{1,3}[a-z]?|(?:alpha|beta|rc)\b\S*)"
    r"(?: (?:(?:alpha|beta|rc)(?: [1-9]\d?)?\b\S*|(?:hotfix|fix|patch|se|ae)\S*|v?\d+(?:[._-]\w+)+|[1-9]\d?[a-z]?)){0,2}"
    r" 20\d\d-\d\d-\d\dT\d\d-\d\dZ [^\s.]+\.(?:7z|zip|rar)$"
)
def _arc_modid(arc):
    meta, nm = arc.with_name(arc.name + ".meta"), arc.name
    if m := re.search(r"^modID=([1-9]\d*)", meta.read_text("utf-8-sig", "replace") if meta.is_file() else "", re.M): return m[1]
    if arc.suffix.lower() not in DOWNLOAD_SUFFIXES: return None
    if m := _ARC_TS_RE.match(nm): return m[1]
    if re.search(r"20\d\d-\d\d-\d\dT", nm): return None
    return m[1] if (m := re.match(r".+?-([1-9]\d{1,6})-v?\d", nm)) else None
def _prune_plan(ctx, entries, archives):
    keep = {e["name"].casefold() for e in entries} | {"skse scripts", FILL_MOD.casefold(), FONT_MOD.casefold(), modops_sort.SOURCES.casefold(), _REPAIR_MOD.casefold(), CLEAN_MASTERS_MOD.casefold(), _FIRST_RUN_MOD.casefold(), modops_newgame.DEFAULTS_MOD.casefold(), "modops - face forward", "modops - conflict patch", "modops - classic mcm globals"}
    all_cat = [*entries, *(future_size_entries(ctx, load_json(ctx.catalogue)) if ctx.catalogue.is_file() else ()), *_kept_disabled_entries(ctx)]
    keep.update({e["name"].casefold() for e in all_cat} | __import__("modops_saves").switched_off(ctx))
    for extra in filter(None, (*_registry_outputs(ctx), _configured_grass_output(ctx), SP_NAMES_MOD if not _en(ctx) and any((_mod(ctx, SP_NAMES_MOD)).rglob("*.ini")) else None)): keep.add(extra.casefold())
    mods = _mod(ctx)
    mod_victims = [f for f in (sorted(mods.iterdir()) if mods.is_dir() else ()) if f.is_dir() and f.name.casefold() not in keep and not f.name.startswith(modops_worldqa.QA_MOD_PREFIX) and not (f.name.endswith("_separator") and (f / ".modops-separator").is_file())]
    states = ctx.mo2 / "modops" / "states"
    state_victims = [st for st in (sorted(states.glob("*.json")) if states.is_dir() else ()) if str((read_json_or(st, {}) or {}).get("name", "")).casefold() not in keep]
    spent = [q for arc, _ in (archive_victims(ctx, entries)[0] if archives else ()) for q in (arc, arc.with_name(arc.name + ".meta")) if q.is_file()]
    return keep, {"mods": mod_victims, "states": state_victims, "archives": spent, "backups": modops_lean.backup_victims(ctx)[0]}
def _owned_prune_plan(ctx, entries, archives):  # what prune may delete; a mod folder we did not create is only reported
    keep, victims = _prune_plan(ctx, entries, archives)
    return keep, {**victims, "mods": [f for f in victims["mods"] if f.name.startswith("ModOps - ") or any(f.glob(".modops-*"))]}
def _prune_victim_identity(path, *, preserve_links=False):
    entries = []
    def add(node):
        info = node.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400: raise RuntimeError(f"Reparse point in prune target: {node}")
        if not (is_dir := stat.S_ISDIR(info.st_mode)) and not stat.S_ISREG(info.st_mode): raise RuntimeError(f"Unsupported file type in prune target: {node}")
        digest, after = (None if is_dir else hash_file(node)), node.lstat()
        if (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns) != (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns): raise RuntimeError(f"Prune target changed during enumeration: {node}")
        entries.append((node.relative_to(path), info.st_dev, info.st_ino, info.st_mode, info.st_size, info.st_mtime_ns, None if preserve_links and not is_dir else info.st_ctime_ns, digest))
        if is_dir:
            for child in sorted(node.iterdir()): add(child)
    add(path)
    return entries
def _prune_kernel():
    w, dw, hd, bl, vp = ctypes.wintypes, ctypes.wintypes.DWORD, ctypes.wintypes.HANDLE, ctypes.wintypes.BOOL, ctypes.c_void_p
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    wapi(k, "CreateFileW", hd, w.LPCWSTR, dw, dw, vp, dw, dw, hd)
    wapi(k, "CloseHandle", bl, hd)
    wapi(k, "GetCurrentProcess", hd)
    wapi(k, "DuplicateHandle", bl, hd, hd, hd, ctypes.POINTER(hd), dw, bl, dw)
    wapi(k, "SetFileInformationByHandle", bl, hd, ctypes.c_int, vp, dw)
    return k
class _PruneHandle:
    def __init__(self, kernel, path, *, directory=False, protect=False):
        self.kernel, name = kernel, str(path)
        self.handle = kernel.CreateFileW(("\\\\?\\" + ("UNC\\" + name[2:] if name.startswith("\\\\") else name)), 0x80000000 if protect else 0x80010000, 1 if directory or protect else 0, None, 3, 0x02200000, None)
        if self.handle == ctypes.c_void_p(-1).value: raise ctypes.WinError(ctypes.get_last_error())
    @contextmanager
    def reader(self):
        import msvcrt
        cur, dup = self.kernel.GetCurrentProcess(), ctypes.wintypes.HANDLE()
        if not self.kernel.DuplicateHandle(cur, self.handle, cur, ctypes.byref(dup), 0, False, 2): raise ctypes.WinError(ctypes.get_last_error())
        try: fd = msvcrt.open_osfhandle(dup.value, os.O_RDONLY | os.O_BINARY)
        except BaseException:
            self.kernel.CloseHandle(dup)
            raise
        try: yield fd
        finally: os.close(fd)
    def close(self):
        if self.handle is not None:
            h, self.handle = self.handle, None
            self.kernel.CloseHandle(h)
    def remove(self):
        if not self.kernel.SetFileInformationByHandle(self.handle, 21, ctypes.byref((flags := ctypes.c_ulong(0x11))), ctypes.sizeof(flags)): raise ctypes.WinError(ctypes.get_last_error())
        self.close()
def _open_approved_prune_target(kernel, root, row):
    relative, dev, ino, mode, size, mtime, _, digest = row
    node, directory = root / relative, stat.S_ISDIR(mode)
    target = _PruneHandle(kernel, node, directory=directory)
    try:
        with target.reader() as fd:
            if (((info := os.fstat(fd)).st_dev, info.st_ino, info.st_size, info.st_mtime_ns) != (dev, ino, size, mtime) or stat.S_IFMT(info.st_mode) != stat.S_IFMT(mode) or (info.st_mode & stat.S_IWRITE) != (mode & stat.S_IWRITE) or getattr(info, "st_file_attributes", 0) & 0x400):
                raise RuntimeError(f"Pinned prune path changed: {node}")
            if not directory:
                with os.fdopen(fd, "rb", closefd=False) as stream:
                    if hashlib.file_digest(stream, "sha256").hexdigest() != digest: raise RuntimeError(f"Pinned prune file changed: {node}")
        return target
    except BaseException:
        target.close()
        raise
@contextmanager
def _pinned_prune_targets(root, expected):
    kernel, aliases, handles = _prune_kernel(), Counter((dev, ino) for _, dev, ino, mode, *_ in expected if stat.S_ISREG(mode)), []
    try:
        for row in expected:
            _, dev, ino, mode, *_ = row
            target = _open_approved_prune_target(kernel, root, row)
            if stat.S_ISREG(mode) and aliases[dev, ino] > 1:
                target.close()
                target = None
            handles.append((row, target))
        yield kernel, handles
    finally:
        for _, target in ((_, target) for _, target in reversed(handles) if target is not None): target.close()
@contextmanager
def _pin_prune_controls(inputs):
    kernel, paths = _prune_kernel(), {Path(os.path.abspath(p)) for p in inputs}
    dirs, handles = sorted({parent for p in paths for parent in p.parents}, key=lambda p: len(p.parts)), []
    try:
        for item, is_dir, check, label in (*((d, True, stat.S_ISDIR, "directory") for d in dirs), *((p, False, stat.S_ISREG, "file") for p in sorted(paths))):
            target = _PruneHandle(kernel, item, directory=is_dir, protect=True)
            handles.append(target)
            with target.reader() as fd:
                if not check((info := os.fstat(fd)).st_mode) or getattr(info, "st_file_attributes", 0) & 0x400: raise RuntimeError(f"Invalid prune control {label}: {item}")
        yield
    finally:
        for target in reversed(handles): target.close()
def _prune_optional_identity(path):
    stat_key = lambda p: ((i := p.lstat()).st_dev, i.st_ino, i.st_mode, i.st_size, i.st_mtime_ns, getattr(i, "st_birthtime_ns", i.st_ctime_ns), i.st_ctime_ns)
    try: before = stat_key(path)
    except FileNotFoundError: return None
    digest = hash_file(path)
    if stat_key(path) != before: raise RuntimeError(f"Prune control file changed while being read: {path}")
    return before, digest
def prune(ctx: Context, entries, archives=True):
    check_download_cache_paths(ctx)
    entries, script = list(entries), pre_prune_barrier_script()
    require_desktop_lease("prune_start")
    inputs = {}
    if script is not None:
        inputs = {p: _prune_optional_identity(p) for p in (ctx.catalogue, getattr(ctx, "rules_file", None), ctx.profile_dir / "modops-size.json") if p is not None}
        for p, ident in ((p, ident) for p, ident in inputs.items() if ident is None): raise RuntimeError(f"Cannot pin missing preserved-prune control: {p}")
        if (sel_hash := getattr(ctx, "_selected_catalogue_hash", None)) is not None and (inputs[ctx.catalogue] is None or inputs[ctx.catalogue][1] != sel_hash): raise RuntimeError("Selected catalogue changed before prune")
        if (rf := getattr(ctx, "rules_file", None)) is not None and (load_json(rf) if inputs[rf] is not None else {}) != ctx.rules: raise RuntimeError("Catalogue rules changed before prune")
    keep, victims = _owned_prune_plan(ctx, entries, archives)
    identities = {}
    if script is not None:
        identities = {p: _prune_victim_identity(p, preserve_links=kind == "backups") for kind, paths in victims.items() for p in paths}
        run_pre_prune_barrier(ctx, script_bytes=script, keep_mod_names=sorted(keep), keep_archive_names=[], archives=bool(archives), direct_backups=direct_backup_manifests(ctx.backup), victims={k: [p.name for p in paths] for k, paths in victims.items()})
        check_download_cache_paths(ctx)
        if (any(_prune_optional_identity(p) != ident for p, ident in inputs.items()) or _owned_prune_plan(ctx, entries, archives) != (keep, victims) or any(_prune_victim_identity(p, preserve_links=kind == "backups") != identities[p] for kind, paths in victims.items() for p in paths)):
            raise RuntimeError("Prune plan changed during pre-prune preservation")
    def check_inputs():
        if any(_prune_optional_identity(p) != ident for p, ident in inputs.items()): raise RuntimeError("Prune control inputs changed before deletion")
    recorded = record_spent(ctx, archive_victims(ctx, entries)[0]) if victims["archives"] else []
    victims["archives"] = [p for p in victims["archives"] if p.with_name(p.name.removesuffix(".meta")) in recorded]
    pidx = provenance_index(ctx)
    record_provenance(prov_path(ctx), "evicted", *({**(resolve_provenance((d := _json_dict(p / ".modops-install.json")).get("sha256") or "", pidx) or {}), **d, "name": p.name} for p in victims["mods"]))  # INV13: identity before bytes go; a failed write aborts prune
    report = {"schema": "modops.prune.v1", "mods": [], "states": [], "archives": [], "backups": []}
    for kind, paths in victims.items():
        for path in paths:
            if script is not None:
                check_inputs()
                require_desktop_lease("prune_delete")
                if os.name != "nt": raise RuntimeError("Preserved prune requires Windows file disposition support")
                if (apath := path.absolute()).resolve(strict=True).parent != apath.parent.resolve(strict=True): raise RuntimeError(f"Prune target escaped its parent: {apath}")
                expected = identities[path]
                with _pin_prune_controls(inputs), _pinned_prune_targets(apath, expected) as (kernel, handles):
                    check_inputs()
                    require_desktop_lease("prune_pinned_delete")
                    members = {rel for rel, *_ in expected}
                    for rel, _, _, mode, *_ in ((rel, _, _, mode, *_) for rel, _, _, mode, *_ in expected if stat.S_ISDIR(mode) and any(child.relative_to(apath) not in members for child in (apath / rel).iterdir())): raise RuntimeError(f"Unpreserved file found in pinned prune directory: {apath / rel}")
                    for row, target in reversed(handles):
                        cur = target if target is not None else _open_approved_prune_target(kernel, apath, row)
                        try:
                            require_desktop_lease("prune_disposition")
                            cur.remove()
                        finally: cur.close()
            else:
                require_desktop_lease("prune_delete")
                if kind in ("mods", "backups"): _rmtree(path)
                elif kind != "archives" or not path.name.endswith(".meta") or path.is_file(): path.unlink()
            if kind != "archives" or not path.name.endswith(".meta"): report[kind].append(path.name)
    drop_modlist_entries(ctx, report["mods"])
    report["evicted"] = evict_rows(ctx, entries)
    write_json(ctx.profile_dir / "modops-prune.json", report)
    return _log_ret(f"[prune] removed {len(report['mods'])} mod folders, {len(report['archives'])} archives, {len(report['backups'])} old backups", report)
def _update_renewal(ctx, args, rc):  # swap in verified successors, reclaim what they retired
    if not getattr(args, "renew", False): return rc
    import modops_sources
    try: spec = modops_sources.discover_renewal_spec(ctx, discover=not getattr(args, "mirrors_only", False), write=bool(args.apply))
    except ModopsError as exc:
        print(f"[renew] live discovery skipped ({exc}); using local slots")
        spec = modops_sources.discover_renewal_spec(ctx, discover=False, write=bool(args.apply))
    ups, clicks = {s: r for s, r in spec["plan"].items() if r["decision"] == "UPGRADE_REPLACE"}, spec["owner_click_needed"]
    for sid, r in ups.items():
        names = {c["id"]: c.get("name") for c in spec["slots"][sid]["candidates"]}
        print(f"[renew] {sid}: {names.get(r['current']) or r['current']} -> {names.get(r['id']) or r['id']}")
    print(f"[renew] {len(ups)} verified replacements, {len(clicks)} owner downloads" + (f"; click page: {spec.get('click_page') or 'modops-nexus-click.html (needs --apply)'}" if clicks else ""))
    if not (args.apply and ups): return rc
    require_owned_profile(ctx)
    if bad := _promote_renewals(ctx, spec): return _log_ret(f"[renew] {bad}", 1)
    return _log_ret("[renew] run go to refresh outputs", rc)
def _promote_renewals(ctx, spec):
    import modops_size as size
    before = set(ordered_mods(ctx.profile_dir))
    rep = size.execute_renewal(ctx, spec, execute=True)
    if bad := rep.get("blocked") or ", ".join(str(r.get("reason") or r.get("status")) for r in rep["results"] if r.get("status") != "PROMOTED"): return f"incomplete ({bad}); nothing reclaimed"
    rep["reclaim"] = rec = size.reclaim_retired_mods(ctx, sorted(before - set(ordered_mods(ctx.profile_dir))), dry_run=False)
    write_json(ctx.profile_dir / "modops-renew-receipt.json", rep)  # the receipt keeps the reclaim snapshot
    return _log_ret(f"[renew] promoted {len(rep['results'])} waves; reclaimed {len(rec['reclaimed_mods'])} mods, refused {len(rec['refused'])}", "")
def _update_groups(rows):  # one modid, or a patch and its target, commit together
    names, groups = {e["name"].casefold() for e in rows}, []
    for e in rows:
        keys = {str(t).casefold() for t in e.get("patch_for") or ()} & names
        keys |= {e["name"].casefold(), e.get("modid") or e["name"].casefold()}
        hit = [g for g in groups if g[0] & keys]
        groups = [g for g in groups if not g[0] & keys]
        members = [r for g in hit for r in g[1]] + [e]
        groups.append((keys.union(*(g[0] for g in hit)), members))
    return [members for _, members in groups]
def _update_records(ctx, names):  # matches the snapshot records of these mods
    rels = {("mods", n) for n in names}
    rels |= {("states", _state_path(ctx, n).name) for n in names}
    return lambda rec, *_: (rec["root"], rec["rel"]) in rels
def _update_committer(ctx, updated, snap, ready, done):
    groups = {e["name"]: [m["name"] for m in g] for g in _update_groups(updated) for e in g}
    def commit(entry, archive):
        ready[entry["name"]], names = (entry, archive), groups[entry["name"]]
        if not all(n in ready for n in names): return
        rows, before = {n: ready[n][0] for n in names}, ctx.catalogue.read_bytes()
        try:
            raw, repl = load_json(ctx.catalogue), {n.casefold(): e for n, e in rows.items()}
            raw["entries"] = [repl.get(e["name"].casefold(), e) for e in raw["entries"]]
            (write_catalogue if done else _backup_write_catalogue)(ctx.catalogue, raw)  # before the mods: a killed update rolls forward
            for n in names: install_one(ctx, *ready[n], replace=True), toolpins.adopt(ctx, rows[n])
            done.update(rows)
        except BaseException as exc:
            mine = _update_records(ctx, names)
            try:
                atomic_replace_bytes(ctx.catalogue, before, durable=True)
                restore(snap, keep=lambda *r: not mine(*r))
            except Exception as bad:
                raise ModopsError(f"rollback of {', '.join(names)} failed: {_err(bad)}") from exc
            if not isinstance(exc, Exception): raise
            if isinstance(exc, PermissionError) or getattr(exc, "errno", None) == 28:
                # disk full or no access; acquire suppresses a bare OSError
                raise ModopsError(f"update aborted: {_err(exc)}") from exc
            print(f"[update] FAILED {', '.join(names)}: {_err(exc)}; previous version restored")
    return commit
def run_update(args):
    require_pinned_rules((ctx := Context(args)))
    entries = read_catalogue(ctx)
    lean_rep = modops_lean.run(ctx, dry=not args.apply, entries=entries)
    if isinstance(lean_rep, dict) and any(r.get("rule") == "shadowed_mod" for r in lean_rep.get("removed") or ()): entries = read_catalogue(ctx)
    go_texture_tier(ctx, entries)
    import modops_size as size, modops_sources
    if args.apply and (getattr(args, "include_tools", False) or getattr(args, "weekly", False)): toolpins.renew(ctx)
    if getattr(args, "expand", False) and (tier := size.profile_size(ctx) or 0) > size.VERIFIED_MAX and (vac := tier - len(entries)) > 0: modops_sources.curate_tier_batch(ctx, tier, target_count=min(vac, 500), apply=bool(args.apply), discover=not getattr(args, "mirrors_only", False))
    observations = [] if getattr(args, "mirrors_only", False) else detect_updates(ctx, entries)
    if args.apply:  # keep upload dates even without updates; dry runs stay read-only
        raw, stamps = load_json(ctx.catalogue), {e["name"].casefold(): {"file_date_epoch": ts} for e in entries if (ts := e.get("file_date_epoch"))}
        if (rows := [{**e, **stamps.get(e["name"].casefold(), {})} for e in raw["entries"]]) != raw["entries"]: _backup_write_catalogue(ctx.catalogue, {**raw, "entries": rows})
    for item in observations: print(f"{item['name']}: {item['installed']} -> {item['available']}{' (new)' if item.get('update', item['source'] != 'tool') else ''}")
    if getattr(args, "include_tools", False):  # what toolpins.renew left: refused here, a website click, or part of the program
        ts = [x for x in observations or detect_updates(ctx, []) if x["source"] == "tool"]
        tu, dark, path = [x for x in ts if x.get("update")], [x["name"] for x in ts if x["available"] == "unknown" and not str(x.get("repo", "")).startswith(("direct/", "none/"))], ctx.mo2 / "modops" / "tool-updates.json"
        if len(dark) < len(ts): write_json(path, {"checked": now(), "updates": tu + [u for u in _json_dict(path).get("updates") or () if u.get("name") in dark]})  # a failed check keeps its earlier finding
        if tu: print("[update] tool updates available: " + ", ".join(f"{x['name']} {x['installed']} -> {x['available']}" for x in tu))
        if dark or not tu: print("[update] tool check UNVERIFIED (unknown): " + ", ".join(dark) if dark else "[update] all pinned tools up to date")
    changes = [x for x in observations if x["source"] in ("github", "nexus")]
    for m in [m for m in modops_sources.check_mirror_updates(entries, ctx=ctx) if m["name"] not in {c["name"] for c in changes}]:  # zero Nexus calls; Nexus ids stay the fallback
        print(f"[update] {m['name']}: {m['installed']} -> {m['available']} via verified non-Nexus mirror {m['mirror'].get('platform') or m['mirror']['url']}")
        changes.append(m)
    for ch in (c for c in changes if c["source"] == "nexus" and not c.get("mirror")):  # a pinned newer non-Nexus mirror wins; Nexus stays the click-card fallback
        if (pref := modops_sources.resolve_preferred_source(ch["entry"], prefer_fresh=True)).get("sha256") and version_newer(pref.get("tag"), ch["installed"]) and not version_newer(ch["available"], pref.get("tag")):
            print(f"[update] {ch['name']}: verified non-Nexus mirror {pref.get('repo') or pref.get('platform') or pref['url']} {pref['tag']} preferred over Nexus {ch['available']}")
            ch.update(source=pref["kind"], available=pref["tag"], tag=pref["tag"], mirror=pref)
    governed = {v for s in toolpins.SOURCES.values() for v in (s["repo"], s.get("modid")) if v}  # toolpins.renew keeps these up to date
    changes = [c for c in changes if not {c["entry"].get("repo"), c["entry"].get("modid")} & governed]
    if not args.apply: return _update_renewal(ctx, args, _log_ret(f"{len(changes)} mod updates; use --apply to install verified updates", 0))
    updated = []
    for ch in changes:
        e = dict(ch["entry"], version=ch["available"])
        if "fileid" in ch:
            old_fid = ch.get("old_fileid") or ch["entry"].get("fileid")
            e.update(fileid=ch["fileid"], file_name=ch.get("file_name", ""), file_version=ch.get("file_version") or ch["available"], file_date_epoch=ch.get("file_date_epoch") or e.get("file_date_epoch"), size_bytes=ch.get("size_bytes"))
            if isinstance(vs := e.get("variants"), dict) and old_fid is not None:
                e["variants"] = {k: ({**v, "fileid": ch["fileid"]} if isinstance(v, dict) else ch["fileid"]) if _variant_fileid(v) == old_fid else v for k, v in vs.items()}
        if mir := ch.get("mirror"): e.update({k: mir[k] for k in ("repo", "tag", "archive", "url", "sha256", "platform") if mir.get(k) is not None}, kind=mir["kind"], preferred_source=mir["source_policy"])
        elif ch["source"] == "nexus": e = {k: v for k, v in e.items() if k not in ("sha256", "md5") and not (e.get("preferred_source") and k in ("repo", "tag", "url", "preferred_source", "platform"))} | {"kind": "nexus", "archive": ""}  # a newer Nexus file turns a mirror install back into a click card
        else:
            try: e.update(tag=ch["tag"], archive=(a := github_asset(e["repo"], ch["tag"], previous=ch["entry"]["archive"]))["name"], sha256=a["sha256"], url=a["url"])  # never a stale pin for the new release
            except ModopsError as exc:
                print(f"[update] SKIPPED {ch['name']}: {exc}")
                continue
        updated.append(e) if not is_held(ctx, e) else print(f"[update] {e['name']}: this version was taken back; waiting for a newer one")
    if not updated: return _update_renewal(ctx, args, _log_ret("Nothing to apply", 0))
    require_owned_profile(ctx)
    recover_interrupted_go(ctx)
    ctx.validate_live()
    _req((observed := file_version(ctx.game / "SkyrimSE.exe")) == RUNTIME or observed.startswith(RUNTIME + "."), f"game runtime {observed} is not {RUNTIME}")
    ctx.seven_zip = ensure_7zip(ctx)
    if needs_pandora(entries): ctx.pandora = with_dotnet(ctx, ensure_pandora, ctx)
    snap = snapshot(ctx, mods=[e["name"] for e in updated])
    ready, done = {}, {}
    commit = _update_committer(ctx, updated, snap, ready, done)
    try:
        incoming = acquire(ctx, updated, wait_seconds=args.wait_seconds, force=True, deferred={}, on_ready=commit)
        for e in updated:
            if e["name"] in incoming and e["name"] not in ready: commit(e, incoming[e["name"]])
        discard_spent(ctx)
        left = [e["name"] for e in updated if e["name"] not in done]
        if left: print(f"[update] not applied: {', '.join(left)}")
        _req(done, "no update could be applied")
        write_json(ctx.mo2 / "modops" / "update-state.json", {"applied": now(), "mods": [{k: e.get(k) for k in ("name", "version", "fileid", "tag")} for e in done.values()]})
        entries = [done.get(e["name"], e) for e in entries]
        write_profile(ctx, entries)
        entries, _ = run_conflicts(ctx, entries, fix=True, wait_seconds=args.wait_seconds)
        generate(ctx, entries)
        localize(ctx, entries)
        evict_rows(ctx, read_catalogue(ctx))
    except Exception:
        print(f"[update] failure; rolling back profile and INI, keeping {len(done)} committed mod(s)")
        restore(snap, keep=_update_records(ctx, done))
        if done: print("[update] committed mods stay installed; run go to finish")
        raise
    return _update_renewal(ctx, args, _log_ret(f"[update] applied {len(done)} changes; snapshot: {snap}", int(bool(left))))
def plugin_budget(entries, ctx=None):
    return modops_stability.measure_plugin_budget(ctx, entries)
def plugin_budget_policy(catalogue):
    _req(isinstance((scale := catalogue.get("scale", {}) if isinstance(catalogue, dict) else {}), dict) and isinstance(scale.get("plugin_budget", {}), dict), "scale.plugin_budget must be an object")
    cfg = scale.get("plugin_budget", {})
    for key, default in (policy := {"soft_full": 200, "hard_full": 254, "reserve_full": 10, "light": 3800}).items():
        val, mx = cfg.get(key, default), (254 if key != "light" else 4096)
        _req(type(val) is int and 0 <= val <= mx, f"scale.plugin_budget.{key} must be an integer from 0 to {mx}")
        policy[key] = val
    _req(policy["reserve_full"] <= policy["hard_full"], "scale.plugin_budget.reserve_full cannot exceed hard_full")
    _req(policy["soft_full"] <= policy["hard_full"] - policy["reserve_full"], "scale.plugin_budget.soft_full cannot exceed the effective full limit")
    return policy
def print_plugin_budget(prefix, budget, policy=None):
    policy = policy if policy is not None else plugin_budget_policy({})
    full_limit, light_limit = policy["hard_full"] - policy["reserve_full"], policy["light"]
    print(f"[{prefix}] Plugin budget: full {budget['full']}/{full_limit}, light {budget['light']}/{light_limit}; soft full {policy['soft_full']}, hard full {policy['hard_full']}, reserve {policy['reserve_full']}; measured {budget['measured']}, assumed {budget['assumed']}, unreadable {budget['unreadable']}; recorded {budget.get('recorded', 0)} (full {budget.get('recorded_full', 0)}, light {budget.get('recorded_light', 0)})")
    if budget["full"] >= policy["soft_full"]: print(f"[{prefix}] WARNING: full plugin budget reached soft threshold {policy['soft_full']}")
    for name in budget.get("provisional_plugins", []): print(f"[{prefix}] PROVISIONAL: {name}")
    print(f"[{prefix}] Safe ESL candidates: {budget['safe_esl_candidates']}; after flagging: full {budget['projected_full']}/{full_limit}, light {budget['projected_light']}/{light_limit} (not applied)")
    print(f"[{prefix}] Plugin slots remaining: full {full_limit - budget['full']}, light {light_limit - budget['light']}; after flagging: full {full_limit - budget['projected_full']}, light {light_limit - budget['projected_light']}")
    if budget.get("scan_failures"): print(f"[{prefix}] ESL eligibility unreadable: {len(budget['scan_failures'])}")
def enforce_install_budget(ctx, entries):
    can_memo = not hasattr(plugin_budget, "assert_called")
    if can_memo:
        try:
            st = Path(ctx.catalogue).stat()
            cat_st = (st.st_size, st.st_mtime_ns)
        except OSError:
            cat_st = None
        bkey = (cat_st, getattr(ctx, "size", None), bool(getattr(ctx, "compact", False)), tuple((e.get("name"), e.get("fileid"), tuple(e.get("plugins") or ())) for e in entries))
        if (memo := getattr(ctx, "_budget_memo", None)) and memo[0] == bkey: return memo[1]
    policy = plugin_budget_policy((catalogue := load_json(ctx.catalogue)))
    from modops_size import _tier_memo, collect_tier_live_evidence, effective_verified_max, selected_size, tier_budget_table, tier_expansion_readiness
    saved = _tier_memo()
    try: budget, table = plugin_budget(entries, ctx), tier_budget_table(catalogue, ctx=ctx, reporter=print, max_size=(chosen_size := selected_size(ctx, catalogue)))
    finally: _tier_memo(saved)
    full_limit, light_limit = policy["hard_full"] - policy["reserve_full"], policy["light"]
    if chosen_size > effective_verified_max():
        te = tier_expansion_readiness(catalogue, chosen_size, ctx=ctx, evidence=collect_tier_live_evidence(ctx, chosen_size), budget_row=table[-1] if table else None)
        print(f"[size] {chosen_size}: not tested on a PC yet, this run does it; open: {', '.join(te['blockers']) or 'nothing'}")
        _req(not te["missing_dependencies"], f"size {chosen_size}: the list lacks what these mods need: " + "; ".join(te["missing_dependencies"][:5]))  # any size on any PC (owner, 2026-12-24): untested is no reason to refuse, the run tests it
        full_limit, light_limit = min(full_limit, te["caps"]["full"]), min(light_limit, te["caps"]["light"])
    if (row := table[-1] if table else None) is not None and (row["over"] or row["full"] > full_limit or row["light"] > light_limit):
        cert = modops_compact.budget_compaction_projection(ctx, entries)
        print(f"[size] {chosen_size}: full {row['full']}/{full_limit}, light {row['light']}/{light_limit}; verified compactable={len(cert)}, projection full={row['full']-len(cert)}")
        _req(getattr(ctx, "compact", False) and row["full"] - len(cert) <= full_limit and row["light"] + len(cert) <= light_limit, f"size {chosen_size} plugin budget exceeded: full {row['full']}/{full_limit}, light {row['light']}/{light_limit}; compaction projection {len(cert)}")
    print(f"[capacity-preflight] full {budget['full']}/{full_limit}, light {budget['light']}/{light_limit} (measured {budget.get('measured', 0)}: full {budget.get('measured_full', 0)}, light {budget.get('measured_light', 0)}; assumed {budget.get('assumed', 0)}: full {budget.get('assumed_full', 0)}, light {budget.get('assumed_light', 0)}; unreadable {budget.get('unreadable', 0)}) (recorded {budget.get('recorded', 0)}: full {budget.get('recorded_full', 0)}, light {budget.get('recorded_light', 0)})")
    if budget["full"] > full_limit or budget["light"] > light_limit:
        budget["proven_compaction"], budget["projected_compacted_full"] = (cert := modops_compact.budget_compaction_projection(ctx, entries)), budget["full"] - len(cert)
        print(f"[capacity-preflight] read-only verified compactable plugins: {len(cert)}; projected full {budget['projected_compacted_full']}/{full_limit}")
        _req(budget["projected_compacted_full"] <= full_limit and budget["light"] + len(cert) <= light_limit, f"unsafe go: plugin budget exceeded before installation; full {budget['full']}/{full_limit}, light {budget['light']}/{light_limit}; verified compaction={len(cert)}")
    if (rem := full_limit - budget.get("projected_compacted_full", budget["full"])) <= 4: print(f"[capacity-preflight] WARNING: only {rem} reserved full-plugin slot(s) remain; check future additions and generated outputs")
    if can_memo: ctx._budget_memo = (bkey, budget)
    return budget
def grow_plan(catalogue, batch, *, ctx=None, measured=None):  # measured: the plugin budget with the batch, when a receipt has it
    from modops_size import size_policy, tier_of, assign_tier, tier_budget_table, assign_batch_tiers
    errors, size_settings = [], size_policy(catalogue)
    try: policy = plugin_budget_policy(load_json(ctx.catalogue) if ctx is not None else catalogue)
    except ModopsError as exc:
        errors.append(str(exc))
        policy = plugin_budget_policy({})
    if not isinstance(catalogue, dict) or not isinstance(catalogue.get("entries"), list):
        errors.append("invalid catalogue: entries must be a list")
        existing = []
    else: existing = catalogue["entries"]
    if not isinstance(batch, dict) or not isinstance(batch.get("entries"), list) or not batch["entries"]:
        errors.append("candidate batch must contain entries")
        batch = {"entries": []}
    names, pairs, additions, untranslated, owners = {}, {}, [], [], {}
    def validate_row(row, label, candidate):
        name = row.get("name")
        try: simple_name(name)
        except ModopsError as exc:
            errors.append(f"{label}: {exc}")
            name = None
        if name:
            if (key := name.casefold()) in names: errors.append(f"{label}: duplicate mod name: {name}")
            else: names[key] = row
        if candidate and row.get("kind") not in ("nexus", "github", "direct"): errors.append(f"{label}: candidate kind must be nexus, github or direct")
        if row.get("kind") == "nexus":
            modid, fileid = row.get("modid"), row.get("fileid")
            valid = type(modid) is int and modid > 0 and type(fileid) is int and fileid > 0
            if candidate and not valid: errors.append(f"{label}: exact Nexus modid and fileid required")
            if valid:
                if (pair := ((modid, fileid))) in pairs:
                    if candidate: errors.append(f"{label}: duplicate Nexus modid/fileid {modid}/{fileid}")
                else: pairs[pair] = label
        elif candidate and row.get("kind") in ("github", "direct"):
            import modops_sources as _src
            req_k = ("repo", "tag", "archive") if row["kind"] == "github" else ("sha256", "archive")
            for k in (k for k in req_k if not isinstance(row.get(k), str) or not row[k]): errors.append(f"{label}: {'GitHub' if row['kind'] == 'github' else 'direct'} {k} required")
            if row["kind"] == "direct":
                if not re.fullmatch(r"[0-9a-f]{64}", str(row.get("sha256") or "").lower()): errors.append(f"{label}: direct sha256 invalid")
                if row.get("url") != "" and _src.classify_community_url(str(row.get("url") or ""))[0] != "auto_direct": errors.append(f"{label}: direct url not auto_direct")
            if isinstance(row.get("archive"), str) and row["archive"]:
                try: archive_name(row["archive"])
                except ModopsError as exc: errors.append(f"{label}: {exc}")
        for k in ("plugins", "requires", "patch_for", "dependencies"):
            if not isinstance((val := row.get(k, [])), list) or any(not isinstance(v, str) or not v for v in val):
                errors.append(f"{label}: {k} must be a list of names")
                row[k] = [v for v in val if isinstance(v, str) and v] if isinstance(val, list) else []
        if candidate and row.get("light") is not None and type(row["light"]) is not bool: errors.append(f"{label}: light must be true, false or null")
        seen_plugins = set()
        for plugin in row.get("plugins", []):
            try:
                simple_name(plugin)
                _req(Path(plugin).suffix.casefold() in (".esp", ".esm", ".esl"), f"invalid plugin name {plugin}")
            except ModopsError as exc:
                errors.append(f"{label}: {exc}")
                continue
            if (key := plugin.casefold()) in seen_plugins: errors.append(f"{label}: duplicate plugin {plugin}")
            else:
                owners.setdefault(key, []).append((row, label, candidate, plugin))
                seen_plugins.add(key)
        try:
            cat = entry_category(row)
            if candidate: row["category"] = cat
        except ValueError as exc: errors.append(f"{label}: {exc}")
        if not candidate:
            try: int(row.get("priority", 0))
            except (TypeError, ValueError, OverflowError): errors.append(f"{label}: invalid priority")
    clean_existing = []
    for idx, raw in enumerate(existing, 1):
        if not isinstance(raw, dict):
            errors.append(f"catalogue entry {idx}: entry must be an object")
            continue
        row = dict(raw)
        clean_existing.append(row)
        validate_row(row, f"catalogue entry {idx} ({row.get('name', '?')})", False)
    for orig in (existing := clean_existing):
        try: tier_of(orig, size_settings)
        except ModopsError as exc: errors.append(str(exc))
    planned_tiers = {}
    if not errors:
        try: planned_tiers = assign_batch_tiers(existing, batch, size_settings, baseline=catalogue.get("stability_baseline", []), reporter=print)
        except ModopsError as exc: errors.append(str(exc))
    def add(row, label):
        validate_row(row, label, True)
        row["enabled"] = True
        for k, dv in (("archive", ""), ("plugins", []), ("requires", [])): row.setdefault(k, dv)
        additions.append(row)
    for idx, raw in enumerate(batch["entries"], 1):
        if not isinstance(raw, dict):
            errors.append(f"candidate entry {idx}: entry must be an object")
            continue
        row, pluginless = prefer_pluginless_variant(dict(raw))
        if pluginless: print(f"[grow] pluginless variant chosen: {row.get('name')} (file ID {row['fileid']})")
        label = f"candidate entry {idx} ({row.get('name', '?')})"
        row.setdefault("category", batch.get("category"))
        try: row["tier"] = planned_tiers[idx - 1] if idx - 1 in planned_tiers else assign_tier(existing, additions, row, batch, size_settings)
        except ModopsError as exc: errors.append(str(exc))
        if row["category"] is None: errors.append(f"{label}: category required")
        for field in (field for field in ("version", "file_name", "file_version", "runtime_evidence", "why") if not isinstance(row.get(field), str)): errors.append(f"{label}: {field} must be a string")
        if any(field not in row for field in ("light", "plugins", "requires", "cht")): errors.append(f"{label}: missing PLAN fields")
        cht, fileid = row.get("cht"), row.get("cht_fileid")
        valid_cht, valid_fid = cht is None or (type(cht) is int and cht > 0), fileid is None or (cht is not None and type(fileid) is int and fileid > 0)
        if not valid_cht: errors.append(f"{label}: cht must be a modid or null")
        if not valid_fid: errors.append(f"{label}: invalid cht_fileid")
        add(row, label)
        if valid_cht and valid_fid and cht is not None and isinstance(row.get("name"), str):
            if fileid is None: untranslated.append((row["name"], cht))
            else: add({"name": row["name"] + " - Traditional Chinese", "kind": "nexus", "modid": cht, "fileid": fileid, "version": "", "file_version": "", "file_name": "", "category": "Translation", "plugins": [], "light": None, "requires": [row["name"]], "dependencies": [row["name"]], "archive": ""}, label + " translation")
    for group in owners.values():
        for i, (left, ll, lnew, plugin) in enumerate(group):
            for right, rl, rnew, _ in group[i + 1:]:
                if not (lnew or rnew): continue
                lrefs, rrefs, ln, rn = {v.casefold() for v in left.get("patch_for", [])}, {v.casefold() for v in right.get("patch_for", [])}, left.get("name"), right.get("name")
                if not ((lnew and isinstance(rn, str) and rn.casefold() in lrefs) or (rnew and isinstance(ln, str) and ln.casefold() in rrefs)): errors.append(f"duplicate plugin {plugin}: {ll} and {rl} need a patch_for relationship")
    for row in additions:
        label = str(row.get("name", "candidate"))
        for key in ("requires", "patch_for", "dependencies"):
            for ref in (refs := row.get(key, [])):
                if ref.casefold() not in names: errors.append(f"{label}: missing {key} target {ref}")
            row[key] = [names[ref.casefold()]["name"] if ref.casefold() in names else ref for ref in refs]
        if (refs := row.get("requires", []) + row.get("patch_for", [])): row["dependencies"] = list(dict.fromkeys(row.get("dependencies", []) + refs))
    graph = {}
    for row in additions:
        if isinstance((nm := row.get("name")), str) and nm: graph.setdefault(nm.casefold(), set()).update(ref.casefold() for k in ("requires", "patch_for", "dependencies") for ref in row.get(k, []))
    pending = {nm: refs & graph.keys() for nm, refs in graph.items()}
    while pending:
        if not (ready := {nm for nm, refs in pending.items() if not refs}):
            errors.append("cyclic dependencies or dependents: " + ", ".join(sorted(pending)))
            break
        pending = {nm: refs - ready for nm, refs in pending.items() if nm not in ready}
    budget = None
    try:
        base_rows = existing if ctx is None or measured else read_catalogue(ctx)
        if measured: budget = measured
        elif errors:
            clean_rows = [
                dict(r, plugins=[p for p in (r.get("plugins") if isinstance(r.get("plugins"), list) else []) if isinstance(p, str) and p])
                for r in base_rows + additions if isinstance(r, dict)
            ]
            budget = plugin_budget(clean_rows, ctx)
        else: budget = plugin_budget(base_rows + additions, ctx)
    except (ModopsError, OSError, ValueError, TypeError, KeyError, AttributeError):
        if not errors: raise
    if budget is not None:
        full, light, full_limit, light_limit = budget["full"], budget["light"], policy["hard_full"] - policy["reserve_full"], policy["light"]
        if full > full_limit or light > light_limit:
            errors.append(f"plugin budget exceeded{' (partial invalid input)' if errors else ''}: full {full}/{full_limit}, light {light}/{light_limit} "
                          f"(soft full {policy['soft_full']}, hard full {policy['hard_full']}, reserve {policy['reserve_full']}; measured {budget['measured']}, assumed {budget['assumed']}, unreadable {budget['unreadable']}); "
                          f"safe ESL candidates {budget['safe_esl_candidates']}, projected full {budget['projected_full']}/{full_limit}, light {budget['projected_light']}/{light_limit} (not applied)")
    _req(not errors, "grow validation failed:\n- " + "\n- ".join(errors))
    ordered, targets = sorted(existing, key=lambda e: (int(e.get("priority", 0)), e["name"].casefold())), lambda r: list(dict.fromkeys(ref for k in ("requires", "patch_for", "dependencies") for ref in r.get(k, [])))
    anchored, regular = [e for e in additions if targets(e)], [e for e in additions if not targets(e)]
    regular.sort(key=lambda e: (-modops_sort.CATEGORIES.index(e["category"]), e["name"].casefold()))
    existing_names = {e["name"].casefold() for e in existing}
    for row in regular:
        cat = row["category"]
        matching, rank = [i for i, e in enumerate(ordered) if e["name"].casefold() in existing_names and entry_category(e) == cat], modops_sort.CATEGORIES.index(cat)
        ordered.insert((matching[0] if matching else next((i for i, e in enumerate(ordered) if modops_sort.CATEGORIES.index(entry_category(e)) < rank), len(ordered))), row)
    while anchored:
        progressed = False
        for row in anchored[:]:
            refs, positions = targets(row), {e["name"].casefold(): i for i, e in enumerate(ordered)}
            if all(nm.casefold() in positions for nm in refs):
                ordered.insert(min(positions[nm.casefold()] for nm in refs), row)
                anchored.remove(row)
                progressed = True
        _req(progressed, "cyclic or missing patch/translation dependencies")
    result = dict(catalogue, entries=[dict(row, priority=i) for i, row in enumerate(ordered)])
    _req(not (overflow := None if measured else next((r for r in tier_budget_table(result, ctx=ctx, reporter=print) if r["over"]), None)), f"grow size {overflow['size']} plugin budget exceeded: full {overflow['full']}/{overflow['full_limit']}, light {overflow['light']}/{overflow['light_limit']}" if overflow else "")
    return result, additions, untranslated, budget
def run_grow(args):
    catalogue, batch = load_json(path := (ctx := Context(args)).catalogue), load_json(Path(args.add))
    try: policy = plugin_budget_policy(catalogue)
    except ModopsError: policy = plugin_budget_policy({})
    try: result, additions, untranslated, budget = grow_plan(catalogue, batch, ctx=ctx)
    except ModopsError:
        rows, counts = [r for s in (catalogue, batch) if isinstance(s, dict) and isinstance(s.get("entries"), list) for r in s["entries"] if isinstance(r, dict)], {}
        for r in rows:
            with contextlib.suppress(ValueError): counts[entry_category(r)] = counts.get(entry_category(r), 0) + 1
        print("[grow] Partial category counts (valid object entries): " + (", ".join(f"{n}: {c}" for n, c in sorted(counts.items())) or "none"))
        usable = [r for r in rows if isinstance(r.get("plugins", []), list) and all(isinstance(p, str) and p for p in r.get("plugins", []))]
        try: partial = plugin_budget(usable, ctx)
        except (ModopsError, OSError, ValueError, TypeError, KeyError, AttributeError): print("[grow] Plugin budget unavailable for invalid input")
        else:
            print("[grow] Partial plugin budget (unvalidated catalogue and candidates; not a proposal):")
            print_plugin_budget("grow", partial, policy)
        if args.dry_run: print("[grow] dry-run: nothing written")
        raise
    print(f"[grow] +{len(additions)} entries")
    counts = Counter(e["category"] for e in additions)
    print("[grow] Added categories: " + ", ".join(f"{n}: {c}" for n, c in sorted(counts.items())))
    print_plugin_budget("grow", budget, policy)
    for e in additions: print(f"+ {e['name']} [{e['category']}]")
    for name, modid in untranslated: print(f"[grow] translation file ID needed: {name} (Nexus mod {modid})")
    print("[grow] priorities normalized; existing mod order preserved")
    return _log_ret("[grow] dry-run: nothing written", 0) if args.dry_run else _log_ret(f"[grow] catalogue updated; backup: {_backup_write_catalogue(path, result)}", 0)
TEXTURE_TIERS = ("1K", "2K", "4K")
def texture_tier(hardware, scale, override=None):
    if override: return override
    if (vram := hardware.get("vram_bytes")) is None: return None
    _req(isinstance((policy := scale.get("texture_tiers", {})), dict), "scale.texture_tiers must be an object")
    four, two = policy.get("4K", {}), policy.get("2K", {})
    _req(isinstance(four, dict) and isinstance(two, dict), "texture tier thresholds must be objects")
    four_vram, four_h, two_vram = four.get("min_vram_gib", 20), four.get("min_display_height", 2160), two.get("min_vram_gib", 10)
    _req(not any(isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0 for v in (four_vram, four_h, two_vram)), "texture tier thresholds must be nonnegative numbers")
    h = hardware.get("display_height")
    return "4K" if vram >= four_vram * 2**30 and h is not None and h >= four_h else "2K" if vram >= two_vram * 2**30 else "1K"
def _variant_rank(key):
    s = str(key).strip()
    if m := re.match(r"([1248])k(?![a-z0-9])", s, re.I): return int(m[1])
    if re.match(r"(?i)high(?:$|[_ -](?:res(?:olution)?|sized)(?:\b|_|-))", s): return 4
    if re.match(r"(?i)half(?:\b|_|-)", s): return 2
    return 1 if re.match(r"(?i)(?:512|low|potato)(?:\b|_|-)", s) else None
def texture_variants(entries, tier):
    changes, unavailable = [], []
    if tier is None: return changes, unavailable
    allowed = {"4K": (4, 8, 2, 1), "2K": (2, 1), "1K": (1, 2)}[tier]  # 8K: 4K hosts only; 1K falls back to 2K before staying on 4K/8K
    for entry in entries:
        if not (variants := entry.get("variants") or {}): continue
        _req(isinstance(variants, dict), f"{entry['name']}: variants must be an object")
        ranked, norm = {}, {}
        for k, v in variants.items(): ranked.setdefault(_variant_rank(k), {})[str(k).upper()] = v
        if "DEFAULT" in ranked.get(None, {}):
            if 4 not in ranked and 2 in ranked: ranked[4] = {"4K": ranked[None]["DEFAULT"]}
            elif 2 not in ranked and 1 in ranked and 4 not in ranked: ranked[2] = {"2K": ranked[None]["DEFAULT"]}
        if 1 in ranked and "LOW_RESOLUTION" in ranked[1]: ranked[1] = {"1K": ranked[1]["LOW_RESOLUTION"]}
        for rank, vs in ranked.items():  # 4k_gray vs 4k_black is a content choice, not a tier
            if (nm := f"{rank}K") in vs or len({_variant_fileid(v) for v in vs.values()}) == 1: norm[nm] = vs.get(nm, next(iter(vs.values())))
        if (choice := next((nm for r in allowed if (nm := f"{r}K") in norm), None)) is None:
            unavailable.append(entry["name"])
            continue
        variant = val if isinstance((val := norm[choice]), dict) else {"fileid": val}
        _req(type((fileid := variant.get("fileid"))) is int and fileid > 0, f"{entry['name']}: invalid {choice} variant fileid")
        if fileid != entry.get("fileid"):
            meta = {k: variant[k] for k in ("file_name", "file_version", "version", "archive") if isinstance(variant.get(k), str) and variant[k]}
            changes.append({"name": entry["name"], "current_fileid": entry.get("fileid"), "planned_fileid": fileid, "variant_tier": choice, "metadata": meta})
    return changes, unavailable
KEEP_INSTALLED = "KEEP_INSTALLED"
def _variant_fileid(value): return value.get("fileid") if isinstance(value, dict) else value
def _apply_variant_row(row, target, metadata, old_fileid, choices):
    row["fileid"] = target
    if metadata.get("file_name"): row["file_name"] = metadata["file_name"]
    for field in ("file_version", "version", "archive"): row[field] = metadata.get(field, "")
    row.pop("archive_size_bytes", None)
    old_pin = row.get("fomod_choice_fileid", old_fileid)
    if isinstance(choices, dict) and type(old_pin) is int and f"{row.get('modid')}:{old_pin}" in choices: row["fomod_choice_fileid"] = old_pin
def apply_texture_variants(ctx, entries):
    tier, with_variants = getattr(ctx, "_texture_tier", None), [e for e in entries if e.get("variants")]
    forced, _ = texture_variants([dict(e, fileid=-1) for e in with_variants], tier)
    planned, originals = {r["name"].casefold(): r for r in forced}, {e.get("name", "").casefold(): e for e in entries}
    if (decided := getattr(ctx, "_texture_decided", None)) is None: decided = ctx._texture_decided = {}
    stale, optional = set(getattr(ctx, "_texture_stale", ())), {o["name"]: o for o in getattr(ctx, "_texture_optional", ())}
    v_rank = lambda vs, fid: next((_variant_rank(k) for k, v in (vs or {}).items() if _variant_fileid(v) == fid), None)
    candidates = []
    for key, change in planned.items():
        if key in decided: continue
        variants, wanted = (entry := originals[key]).get("variants") or {}, change["planned_fileid"]
        v_ids = {_variant_fileid(v) for v in variants.values()}
        if entry.get("fileid") not in v_ids:
            stale.add(entry["name"])
            decided[key] = None
            continue
        installed, receipt = bool((folder := mo2 / "mods" / entry["name"] if (mo2 := getattr(ctx, "mo2", None)) is not None else None) and folder.is_dir()), None
        if installed:
            if (val := installed_meta(ctx, entry).get("fileid")) is None and (folder / "meta.ini").is_file(): val = m.group(1) if (m := re.search(r"(?mi)^fileid\s*=\s*(\d+)\s*$", (folder / "meta.ini").read_text(encoding="utf-8", errors="replace"))) else None
            with contextlib.suppress(TypeError, ValueError): receipt = int(val) if val is not None else None
        rank_r, rank_w = (v_rank(variants, receipt) if receipt is not None else None), v_rank(variants, wanted)
        if installed and entry.get("kind") == "nexus" and rank_w is not None and receipt != wanted:
            if rank_r is not None and rank_r < rank_w:
                candidates.append((entry, change, receipt))
                continue
            if receipt is None or receipt not in v_ids:
                candidates.append((entry, change, KEEP_INSTALLED))
                continue
        decided[key] = wanted
    if candidates:
        present, saved_md5 = set(), getattr(ctx, "verified_nexus_md5", None)
        try: present = set(resolve_nexus(ctx, [dict(e, fileid=c["planned_fileid"]) for e, c, _ in candidates], wait_seconds=0, inventory_only=True, write_page=False, browser=True))
        except Exception as exc: print("[plan] optional texture upgrade check unavailable: " + type(exc).__name__)
        finally:
            if saved_md5 is not None: ctx.verified_nexus_md5 = saved_md5
        for entry, change, receipt in candidates:
            key = entry["name"].casefold()
            if entry["name"] in present: decided[key] = change["planned_fileid"]
            else: decided[key], optional[entry["name"]] = receipt, {"name": entry["name"], "modid": entry.get("modid"), "fileid": change["planned_fileid"], "archive": change["metadata"].get("archive", "")}
    ctx._texture_stale = sorted(stale)
    ctx._texture_optional = sorted(optional.values(), key=lambda o: o["name"].casefold())
    choices, changes = as_dict(ctx.rules).get("fomod_choices", {}), []
    for key, change in planned.items():
        target, row = decided.get(key), originals[key]
        if target == KEEP_INSTALLED:
            row.pop("reinstall", None)
            continue
        if target is None: continue
        if target != change["planned_fileid"]: row.pop("reinstall", None)
        if target == row.get("fileid"): continue
        if target == change["planned_fileid"]: meta = change["metadata"]
        else:
            var = next(({"fileid": target, **v} if isinstance(v, dict) else {"fileid": v} for v in row["variants"].values() if _variant_fileid(v) == target), {})
            meta = {k: var[k] for k in ("file_name", "file_version", "version", "archive") if isinstance(var.get(k), str) and var[k]}
        changes.append({"name": row["name"], "current_fileid": (old := row.get("fileid")), "planned_fileid": target})
        _apply_variant_row(row, target, meta, old, choices)
    return changes, [e["name"] for e in with_variants if e["name"].casefold() not in planned]
def go_texture_tier(ctx, entries):
    try:
        from modops_stability import planning_hardware
        hardware = planning_hardware(ctx)
        tier = ctx._texture_tier = texture_tier(hardware, _scale(ctx))
        if tier is None: line, changes, unavailable, stale = "[plan] texture tier unknown (no automatic changes)", [], [], []
        else:
            changes, unavailable = apply_texture_variants(ctx, entries)
            stale, h, with_v = list(getattr(ctx, "_texture_stale", ())), hardware.get("display_height"), sum(1 for e in entries if e.get("variants"))
            line = (f"[plan] texture tier {tier} (VRAM {round(hardware['vram_bytes'] / 2**30)} GiB, {'unknown' if h is None else str(h) + 'p'}): "
                    f"{with_v - len(unavailable)} entries use {tier} or lower variants ({len(changes)} changed), "
                    f"{len(unavailable)} unavailable, {len(stale)} stale_variant_map, {len(getattr(ctx, '_texture_optional', ()))} optional upgrades")
        print(line)
        if _rep(ctx) is not None:
            from modops_size import classify_unavailable
            by_name = {e.get("name", ""): e for e in entries}
            ukinds = {}
            for name in unavailable:
                k = classify_unavailable(by_name.get(name, {}))
                ukinds[k] = ukinds.get(k, 0) + 1
            ctx._go_report["texture_tier"] = {"tier": tier, "changed": [c["name"] for c in changes], "unavailable": list(unavailable), "unavailable_kinds": ukinds, "stale_variant_map": stale, "optional_upgrades": list(getattr(ctx, "_texture_optional", ()))}
        return tier
    except Exception as exc:
        ctx._texture_tier = None
        return _log_ret(f"[plan] texture tier unavailable ({type(exc).__name__}); no automatic changes", None)
def run_plan(args):
    from modops_stability import disk_preflight, planning_hardware
    from modops_size import collect_tier_live_evidence, effective_verified_max, selected_size, sizes_json, tier_budget_table, tier_expansion_readiness
    if getattr(args, "sizes_json", False): return _log_ret(json.dumps(sizes_json(load_json(Path(args.catalog)), getattr(args, "size", None)), ensure_ascii=False, separators=(",", ":")), 0)
    catalogue, entries, hardware = load_json((ctx := Context(args)).catalogue), read_catalogue(ctx), planning_hardware(ctx)
    policy = plugin_budget_policy(catalogue)
    changes, unavailable = texture_variants(entries, (tier := texture_tier(hardware, catalogue.get("scale", {}), args.tier)))
    changes_by_name, disk_entries, installed_replacements = {r["name"].casefold(): r for r in changes}, [], 0
    for entry in entries:
        if (row := dict(entry))["name"].casefold() in changes_by_name:
            row.pop("archive_size_bytes", None)
            if (_mod(ctx, row["name"])).is_dir(): installed_replacements += 1
        disk_entries.append(row)
    disk, disk["unknown_variant_replacements"], budget = disk_preflight(ctx, disk_entries), installed_replacements, plugin_budget(entries, ctx)
    report = {"schema": "modops.plan.v1", "hardware": hardware, "tier": tier, "tier_override": args.tier, "changes": changes, "unavailable": unavailable, "plugin_budget": {**budget, **policy, "full_limit": policy["hard_full"] - policy["reserve_full"], "light_limit": policy["light"]}, "disk_preflight": disk}
    shown = lambda v: "unknown" if v is None else str(v)
    print(f"[plan] CPU: {shown(hardware['cpu_name'])}; physical cores: {shown(hardware['cpu_cores'])}\n"
          f"[plan] RAM total: {shown(hardware['ram_bytes'])} bytes\n"
          f"[plan] GPU: {shown(hardware['gpu_name'])}; VRAM total: {shown(hardware['vram_bytes'])} bytes\n"
          f"[plan] Display: {shown(hardware['display_width'])} x {shown(hardware['display_height'])}, {shown(hardware['refresh_hz'])} Hz\n"
          f"[plan] Texture tier: {tier or 'unknown (no automatic changes)'}{' (override)' if args.tier else ''}")
    for r in changes: print(f"[plan] {r['name']}: fileid {r['current_fileid']} -> {r['planned_fileid']} ({r['variant_tier']})")
    for name in unavailable: print(f"[plan] {name}: no variant at or below {tier}; unchanged")
    print_plugin_budget("plan", budget, policy)
    table = tier_budget_table(catalogue, ctx=ctx, reporter=print)
    if (plan_sz := selected_size(ctx, catalogue)) > effective_verified_max():
        report["tier_expansion"] = te = tier_expansion_readiness(catalogue, plan_sz, ctx=ctx, evidence=collect_tier_live_evidence(ctx, plan_sz), budget_row=next((r for r in table if r["size"] == plan_sz), None))
        print(f"[plan] Tier expansion {plan_sz}: {te['status']} (blockers={te['blockers'] or 'none'}, open_gates={len(te['open_gates'])})")
    print(f"[plan] Disk known minimum: {disk['required_free_bytes_at_2_5x']} bytes; free: {shown(disk['free_bytes'])} bytes; unknown archives: {disk['unknown_archives']}; unknown installed variant replacements: {installed_replacements}")
    if disk["warnings"]: print("[plan] Disk warnings: " + "; ".join(disk["warnings"]))
    _req((output := Path(args.output) if args.output else ctx.profile_dir / "modops-plan.json").resolve() != ctx.catalogue.resolve(), "plan output must not overwrite the catalogue")
    if args.apply and changes:
        updated, choices = dict(catalogue, entries=[]), ctx.rules.get("fomod_choices", {})
        for entry in catalogue["entries"]:
            if (ch := changes_by_name.get((row := dict(entry)).get("name", "").casefold())): _apply_variant_row(row, ch["planned_fileid"], ch["metadata"], ch["current_fileid"], choices)
            updated["entries"].append(row)
        print(f"[plan] Catalogue updated atomically; backup: {_backup_write_catalogue(ctx.catalogue, updated)}")
    elif args.apply: print("[plan] Catalogue unchanged")
    write_json(output, report)
    return _log_ret(f"[plan] Report: {output}", 0)
def run_requirements_dry_run(args, *, adapter=None):
    _req(getattr(args, "dry_run", False), "requirements command requires --dry-run")
    from modops_requirements import audit as requirements_audit, deactivate_waiting_parents
    ctx = Context(args)
    entries, report = requirements_audit(ctx, adapter=adapter, persist=False, cache_only=True, full=bool(getattr(args, "full", False)))
    print("[requirements] DRY-RUN: catalogue/profile unchanged; cache only" + (" (full coverage until quota)" if getattr(args, "full", False) else ""))
    for item in report["auto_added"]: print(f"[requirements] would add {item['name']} for {item['required_by']}")
    classes = {"keep": 0, "hold": 0, "skip": 0, "warn": 0, "add": len(report["auto_added"])}
    for item in report["parents"]:
        state, action, name = item["state"], item.get("action"), item["name"]
        if state == "BLOCKED":
            classes["skip"] += 1
            print(f"[requirements] would skip (blocked: {reasons[0] if (reasons := item.get("blocking") or [r.get("reason") for r in item.get("requirements", ()) if r.get("state") == "UNRESOLVABLE"]) else 'unverified dependency'}) {name}")
        elif action == "KEEP_LAST_GOOD":
            classes["keep"] += 1
            print(f"[requirements] would keep (metadata unavailable) {name}")
        elif state == "REVIEW":
            classes["warn"] += 1
            first = next((r.get("reason") for r in item.get("requirements", ()) if r.get("state") == "REVIEW"), "unverified metadata")
            print(f"[requirements] would warn {name} ({first})")
        elif action == "SKIP_THIS_RUN":
            classes["hold"] += 1
            print(f"[requirements] would hold {name} ({state})")
    for kind, field in (("keep", "keep_last_good"), ("hold", "unverified_this_run"), ("skip", "blocked"), ("warn", "warned"), ("add", "auto_added")): _req(classes[kind] == report["summary"].get(field, classes[kind]), f"requirements dry-run class/summary mismatch: {field}")
    print(f"[requirements] dry-run classes: would keep {classes['keep']}, would hold {classes['hold']}, would skip {classes['skip']}, would warn {classes['warn']}, would add {classes['add']}")
    try:
        for name in deactivate_waiting_parents(ctx, entries, dry_run=True): print("[requirements] would deactivate " + name)
    except ModopsError as exc: print("[requirements] would refuse deactivation: " + str(exc))
    return _log_ret("[requirements] DRY-RUN summary: " + ", ".join(f"{k}={v}" for k, v in sorted(report["summary"].items())), 0)
def run_models_command(args): return __import__("modops_models").command(getattr(args, "models_argv", None) or [])
@contextlib.contextmanager
def _translate_profile_lock(ctx):
    with _hold_profile_lock(ctx) as (held, _, _): yield held
def run_translate_model_command(args):
    from modops_model_translate import go_model_translation, export_translation_queue, import_translation_answers
    _req(not args.model_run or 1 <= args.minutes <= 1440, "translate --minutes must be 1..1440")
    _req((ctx := Context(args)).profile_dir.is_dir(), "model translation requires an existing MO2 profile")
    with _translate_profile_lock(ctx) as acquired:
        if not acquired: return _log_ret("[models-translate] OFF: PROFILE_BUSY (go or another translation job holds the profile lock)", 1)
        if args.export_queue is not None:
            export_translation_queue(ctx, args.export_queue)
            return 0
        if args.import_answers is not None: return 0 if import_translation_answers(ctx, args.import_answers)["status"] == "COMPLETE" else 1
        refill_fn = (lambda: {"status": "SKIPPED_NO_REFILL"}) if getattr(args, "no_refill", False) else (lambda: go_cht_fill(ctx))
        res = go_model_translation(ctx, refill=refill_fn, max_batches=100000, wall_budget=args.minutes * 60, progress_every=10)
        msg = f"[models-translate] standalone: {res['status']}, remaining={res.get('remaining_strings', '?')}, calls={res.get('calls', 0)}"
        return _log_ret(msg, 1 if res["status"] == "OFF" else 0)
def run_plugin_light_command(args):
    _req(isinstance((catalogue := load_json((ctx := Context(args)).catalogue)), dict) and isinstance(catalogue.get("entries"), list), "plugin-light requires a catalogue entries list")
    _req(not any(not isinstance(r, dict) for r in catalogue["entries"]), "plugin-light catalogue contains a non-object entry")
    table, counts = plugin_light_inventory(ctx, [r for r in catalogue["entries"] if r.get("enabled", True)])
    print(f"[plugin-light] light {counts['light']}, full {counts['full']}, not found {counts['not_found']}, unreadable {counts['unreadable']}, left out {counts['left_out']}")
    if args.write:
        write_json((target := plugin_light_path()), table)
        print(f"[plugin-light] wrote {target}")
    return 0
def run_renew_command(args):
    import modops_size as size, modops_sources as src
    _req(not (args.spec and args.discover), "--spec and --discover are exclusive")
    ctx = Context(args)
    spec = load_json(Path(args.spec)) if args.spec else src.discover_renewal_spec(ctx, discover=bool(args.discover), save_mode=args.save_mode, slots_path=args.slots, max_calls=args.max_calls, click_output=args.click_output, write=bool(args.execute))
    rep = size.execute_renewal(ctx, spec, save_mode=args.save_mode, execute=bool(args.execute))
    bad = args.execute and bool(rep.get("blocked") or any(r.get("status") != "PROMOTED" for r in rep.get("results", ())))  # nothing to promote is clean
    if args.prune_retired:
        on = {m.casefold() for m in ordered_mods(ctx.profile_dir)}
        old = [e["name"] for e in load_json(ctx.catalogue).get("entries", ()) if isinstance(e, dict) and e.get("name") and isinstance(e.get("superseded_by"), list) and any(str(s).casefold() in on for s in e["superseded_by"])]
        rep["reclaim"] = size.reclaim_retired_mods(ctx, old, dry_run=not args.execute or bad)
        if rep["executed"] or not rep["reclaim"].get("dry_run", True): write_json(ctx.profile_dir / "modops-renew-receipt.json", rep)  # the receipt keeps the reclaim snapshot
    if args.output: write_json(Path(args.output), rep)
    return _log_ret(_jdump(rep), 1 if bad else 0)
def run_tier_expand_command(args):
    import modops_size as size, modops_sources as src
    ctx, target = Context(args), (args.size if args.size is not None else 2000)
    up, tex, zero = (getattr(args, k, None) for k in ("include_tier_upgrades", "texture_tier", "zero_full_slots"))
    if args.plan_ceiling:
        _req(not (args.curate_to is not None or args.curate or args.promote or args.execute or args.apply or args.include_4k or args.no_discover or up or tex or zero), "--plan-ceiling cannot combine with curation/promotion flags")
        rep = size.scale_ceiling_report(ctx)
        return _log_ret(_jdump(rep) if args.json else f"[tier-expand] scale ceiling: tier {rep['current_tier']} -> safe auto max {rep['safe_auto_max_tier']} (binding {rep['binding_limit']}); full {rep['full']}/{rep['full_cap']}, light {rep['light']}/{rep['light_cap']}, RefHandles {rep['ref_handles'] or '?'}/{rep['ref_handles_cap']}, hardware max {rep['hardware_recommended_max_tier'] or '?'}", 0)
    if args.curate_to is not None:
        _req(not (args.curate or args.promote or args.execute or args.size or args.output or args.evidence), "--curate-to cannot combine with --curate/--promote/--execute/--size/--output/--evidence")
        _req(not (args.include_4k and tex and tex != "4K"), "--include-4k conflicts with --texture-tier")
        rep = src.curate_to_tier(ctx, args.curate_to, max_calls_per_wave=args.max_calls_per_wave, discover=not args.no_discover, click_output=args.click_output, apply=bool(args.apply), include_4k_upgrades=args.include_4k, cache_dir=args.cache, global_first=not args.no_global, global_sources_path=args.global_sources,
                                include_tier_upgrades=bool(up), texture_tier=tex, zero_full_slots=bool(zero))
        click, rc = rep.get("click_page") or {}, (0 if rep.get("all_grow_ok") else 1)
        return _log_ret(_jdump(rep) if args.json else f"[tier-expand] curate-to {args.curate_to}: {len(rep.get('waves') or ())} wave(s), curated {rep.get('total_curated', 0)}, global auto-direct {rep.get('global_auto_direct', 0)}, click page {click.get('path') or '-'} ({click.get('count', 0)})" + (f"; {rep['hardware_advisory']}" if rep.get("hardware_advisory") else ""), rc)
    _req(not (args.include_4k or args.no_discover or up or tex or zero), "--include-4k/--include-tier-upgrades/--no-discover/--texture-tier/--zero-full-slots require --curate-to")
    _req(not (args.curate and args.promote), "choose either --curate or --promote")
    _req(not (args.curate and args.execute or args.promote and args.apply), "--curate writes with --apply, --promote with --execute")
    _req(args.curate or args.promote or not (args.apply or args.execute), "--apply/--execute need --curate or --promote")
    _req(not (args.promote and args.execute and args.evidence), "--promote --execute collects live evidence; --evidence is for dry runs")
    if args.curate:
        rep = src.curate_tier_batch(ctx, target, target_count=args.target_count, max_calls=args.max_calls,
                                    output_path=args.output, click_output=args.click_output, apply=bool(args.apply),
                                    cache_path=args.cache, global_first=not args.no_global, global_sources_path=args.global_sources)
    elif args.promote:
        ev = load_json(Path(args.evidence)) if args.evidence else None
        rep = size.promote_tier(ctx, target, execute=bool(args.execute), evidence=ev)
    else:
        ev = load_json(Path(args.evidence)) if args.evidence else size.collect_tier_live_evidence(ctx, target)
        rep = size.tier_expansion_readiness(load_json(ctx.catalogue), target, evidence=ev, ctx=ctx)
    if args.output and not args.curate: write_json(Path(args.output), rep)
    failed = args.promote and args.execute and not rep.get("promoted") or args.curate and args.apply and not rep.get("applied")
    return _log_ret(_jdump(rep), 1 if failed else 0)
def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    (size_parent := argparse.ArgumentParser(add_help=False)).add_argument("--size", type=parse_size, default=None)
    subs, default_cat = parser.add_subparsers(dest="command", required=True), settings_catalog(None)
    with contextlib.suppress(Exception): default_cat = settings_catalog(read_local_settings())
    def opts(sub, *names, **kw):
        for n in names: sub.add_argument(n, **kw)
    flags = lambda sub, *names: opts(sub, *names, action="store_true")
    def add_ctx(sub, req=False):
        sub.add_argument("--profile", **({"required": True} if req else {"default": "ModOps-Main"}))
        sub.add_argument("--catalog", default=default_cat)
        sub.add_argument("--lang", dest="game_lang", choices=("zh", "en"))
        opts(sub, *(f"--{o}" for o in ("mo2", "game-root", "ini-dir", "downloads", "download-cache", "backup-dir", "tools-dir")))
    subs.add_parser("models", add_help=False)
    (tmode := (tc := subs.add_parser("translate")).add_mutually_exclusive_group(required=True)).add_argument("--model-run", action="store_true")
    opts(tmode, "--export-queue", "--import-answers", type=Path, metavar="DIR")
    tc.add_argument("--minutes", type=int, default=60)
    flags(tc, "--no-refill")
    add_ctx(tc)
    flags((pl := subs.add_parser("plugin-light")), "--write")
    add_ctx(pl)
    stability = {"capacity", "tune", "skse-scan", "loot", "grass", "baseline", "preflight", "compat"}
    cmd_flags = {
        "go": ("--dry-run", "--acquire-only", "--allow-save-loss", "--no-world-qa", "--retest", "--world-review", "--no-world-review"),
        "update": ("--apply", "--mirrors-only", "--include-tools", "--renew", "--expand"),
        "tune": ("--dry-run", "--c1", "--readback"), "loot": ("--no-provision",), "grass": ("--execute",),
        **{k: ("--fix",) for k in ("conflicts", "capacity", "skse-scan", "compat")},
    }
    for command in ("go", "update", "conflicts", "lod", *sorted(stability)):
        sub = subs.add_parser(command, parents=[size_parent])
        add_ctx(sub, req=True)
        sub.add_argument("--wait-seconds", type=int, default=None)
        if command in ("go", "capacity"):
            flags(sub, "--compact")
            sub.add_argument("--compact-plugin", action="append", default=[])
        if fl := cmd_flags.get(command): flags(sub, *fl)
        if command == "go":
            sub.add_argument("--launch-timeout", type=int, default=180)
            flags(sub.add_mutually_exclusive_group(), "--save-check", "--no-save-check")
        elif command == "tune":
            sub.add_argument("--fps", type=lambda s: "auto" if str(s).lower() == "auto" else int(s), default=None)
            sub.add_argument("--vrr", choices=("on", "off", "unknown", "auto"))
    extra_cmds = (
        ("grow", True, lambda s: (s.add_argument("--add", required=True), flags(s, "--dry-run"))),
        ("plan", True, lambda s: (flags(s, "--sizes-json", "--apply"), s.add_argument("--tier", choices=TEXTURE_TIERS), s.add_argument("--output"))),
        ("sort", True, None), ("requirements", True, lambda s: flags(s, "--dry-run", "--full")),
        ("add", True, lambda s: (s.add_argument("text", nargs="*"), s.add_argument("--accept"), flags(s, "--json", "--replace"))),
        ("restore-compact", False, lambda s: (s.add_argument("plugin"), s.add_argument("--mod", dest="provider", default=None))),
        ("renew", True, lambda s: (opts(s, "--spec", "--slots", "--click-output", "--output"),
                                   s.add_argument("--save-mode", choices=("active_save", "clean_save", "new_game"), default="active_save"),
                                   s.add_argument("--max-calls", type=int, default=40), flags(s, "--discover", "--execute", "--prune-retired"))),
        ("optimize", False, lambda s: (flags(g := s.add_mutually_exclusive_group(), "--audit", "--apply"), g.add_argument("--restore-os", type=Path),
                                       flags(s.add_mutually_exclusive_group(), "--elevate", "--no-elevate"),
                                       flags(s, "--include-mpo", "--json", "--os-only", "--fix-autohdr"), s.add_argument("--result-file", type=Path))),
        ("doctor", False, lambda s: flags(s, "--json")), ("due", True, None), ("after-play", False, None),
        ("tour", False, None), ("lean", False, lambda s: flags(s, "--dry-run")),
        ("tier-expand", True, lambda s: (flags(s, "--curate", "--apply", "--promote", "--execute", "--no-global", "--plan-ceiling", "--json",
                                               "--include-4k", "--no-discover", "--include-tier-upgrades", "--zero-full-slots"),
                                         opts(s, "--evidence", "--click-output", "--output", "--cache", "--global-sources"),
                                         s.add_argument("--target-count", type=int, default=500), s.add_argument("--max-calls", type=int, default=50),
                                         s.add_argument("--curate-to", type=int), s.add_argument("--texture-tier", choices=TEXTURE_TIERS),
                                         s.add_argument("--max-calls-per-wave", type=int, default=120))),
    )
    for cname, has_parent, setup in extra_cmds:
        sp = subs.add_parser(cname, parents=[size_parent] if has_parent else [])
        if setup: setup(sp)
        add_ctx(sp)
    subs.add_parser("restore").add_argument("--snapshot", required=True, type=Path)
    args, extra = parser.parse_known_args(argv)
    if extra and args.command != "models": parser.error("unrecognized arguments: " + " ".join(extra))
    args.models_argv = extra
    for bad, msg in (
        (args.command == "go" and args.acquire_only and (args.dry_run or args.compact), "go --acquire-only cannot be combined with --dry-run or --compact"),
        (args.command == "optimize" and args.restore_os and args.include_mpo, "optimize --restore-os cannot be combined with --include-mpo"),
        (args.command == "optimize" and args.result_file and not (args.os_only and args.no_elevate), "optimize --result-file requires --os-only and --no-elevate"),
        (args.command == "tune" and args.c1 + args.readback + bool(args.dry_run or args.fps is not None or args.vrr) > 1, "tune --c1, --readback and --dry-run/--fps/--vrr are exclusive"),
    ):
        if bad: parser.error(msg)
    watch = None
    try:
        cmd = args.command
        if hasattr(args, "profile") and not getattr(args, "dry_run", False) and not _skip_hostlock(["", *(sys.argv[1:] if argv is None else argv)]):
            __import__("modops_catalog").owner_switches(watch := Context(args))
        dispatch = {"models": run_models_command, "translate": run_translate_model_command, "plan": run_plan, "grow": run_grow,
                    "requirements": run_requirements_dry_run, "plugin-light": run_plugin_light_command, "update": run_update,
                    "conflicts": run_conflicts_command, "renew": run_renew_command, "tier-expand": run_tier_expand_command,
                    "optimize": run_health_command, "doctor": run_health_command}
        if cmd in dispatch: return dispatch[cmd](args)
        jout = lambda obj: _log_ret(json.dumps(obj, ensure_ascii=False, default=str), 0)
        if cmd == "after-play": return jout(__import__("modops_saves").after_play(Context(args)))
        if cmd == "lean": return jout(modops_lean.run(Context(args), dry=args.dry_run))
        if cmd == "tour": return jout(__import__("modops_tour").run(Context(args)))
        if cmd == "due": return __import__("modops_ready").run_due(lambda: Context(args))
        if cmd == "sort": return sum(print(n) is None for n in sort_mods(read_catalogue(Context(args)))) * 0
        if cmd == "add": return __import__("modops_add").run_add(args)
        if cmd == "restore-compact": return jout(restore_compact_cli(Context(args), args.plugin, provider=args.provider))
        if cmd == "go":
            with (contextlib.nullcontext() if args.dry_run else modops_stability.display_awake()): return run_go(args)
        if cmd == "lod":
            _req((ctx := Context(args)).profile_dir.is_dir(), "MO2 profile does not exist")
            require_owned_profile(ctx)
            return _log_ret(json.dumps((res := run_lod_command(ctx)), ensure_ascii=False, indent=2, default=str), lod_exit_code(res))
        if cmd in stability: return run_scale_command(args)
        restore(args.snapshot, catalogue=True)
        return 0
    except (ModopsError, DesktopLeaseError, modops_hostlock.ModelGuardError, RuntimeError, OSError, ValueError, subprocess.SubprocessError, ET.ParseError, zipfile.BadZipFile) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    finally: watch and __import__("modops_catalog").seal(watch, True)
def _skip_hostlock(argv):  # read-only calls never wait
    cmd, flags = "".join(argv[1:2]), {a.partition("=")[0] for a in argv[1:] if a.startswith("-")}
    ro = (cmd in ("due", "doctor", "models", "sort", "preflight", "baseline") or (cmd == "add" and "--accept" not in flags)
          or (cmd == "plan" and "--sizes-json" in flags) or (cmd == "plugin-light" and "--write" not in flags)
          or (cmd in ("capacity", "skse-scan") and "--fix" not in flags)
          or (cmd == "translate" and "--export-queue" in flags) or (cmd == "tune" and "--dry-run" in flags and not (flags & {"--c1", "--readback"}))
          or (cmd in ("go", "grow", "requirements", "lean") and "--dry-run" in flags) or (cmd == "optimize" and ({"--os-only", "--no-elevate", "--result-file"} <= flags or "--audit" in flags)))
    return bool(flags & {"-h", "--help"} or ro)
if __name__ == "__main__":
    try:
        if _skip_hostlock(sys.argv): code = main()
        else:
            with modops_hostlock.held("modops " + " ".join(sys.argv[1:2])): code = main()
    except modops_hostlock.HostLockError as exc:
        print(f"[hostlock] {exc}", file=sys.stderr)
        code = 3
    raise SystemExit(code)

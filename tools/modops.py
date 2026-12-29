#!/usr/bin/env python3
"""Skyrim SE 1.7.104 / MO2 installer (Python standard library only)."""
import argparse, contextlib, ctypes, datetime as dt, errno, fnmatch, functools, hashlib, importlib, itertools, json, ntpath, os, re
import shutil, stat, struct, subprocess, sys, tempfile, time, unicodedata, uuid, zlib
from modops_shared import (
    DesktopLeaseError, OWNER_SUFFIX, REPO_ROOT, StatMemo, _E_AOV, _E_KTV, _E_OV, _E_OVKT, _E_OVKTA, _E_OVS, _E_OVT,
    _E_TV, _err, _unverified, active_plugins_list, add_s, ag, ap, ap_d, arb_p, as_dict, aside_owner,
    atomic_replace_bytes, backup_completion_identity, backup_directory_identity, cf, cf_end, cf_start, cfeq, cfin,
    cfk, cfne, cfnin, cfo, checked_win32, dec_r, direct_backup_manifests, enabled_mods, enc_u, exi, extcf, extl,
    flush_tree, fmns, fmtime, folder_digest, fsz, g0, g2, ga, gaf, game_launch_env, gb, gcf, gd, geq, gf, gfl, gin,
    gis, gl, glist, gmap, gne, gnin, gno, gnum, gok, gs, gs_s, gseq, gstr, gt, gt1, hash_cache, hash_file,
    hash_files_many, ig, inherited_temp_dir, is_dict, is_int, is_link as _is_link, is_list, is_num, is_seq, is_text,
    isd, isd_ns, isf, j0, j1, jc, jn, kcf, leq, lge, lgt, lle, llt, lne, load_consts, m2, md5_and_sha256, mkd,
    mkdirs, mku, mp, nall, nany, ncf, ndict, nexi, ng, nint, nis, nisd, nisf, nlist, nn, nrm, nrx, nsw, nsym, ntext,
    nv, og, owner_gone, owner_record, pmap, pre_prune_barrier_script, process_start, profile_text, push, qa_table,
    rbytes, read_json, read_json_dict, read_json_dict as _json_dict, read_json_or, read_modlist_lines,
    register_cache, relp, require_desktop_lease, rtext, run_pre_prune_barrier, scan_tree, scf, sha256_bytes,
    sha256_json, sk, sl, stemcf, strip_s, sub2, suniq, terminate_tree, text_of, try_or, uniq, unlink_ok, upd_k, vapp,
    veq, vge, vget, vgt, vi, vin, vit, vl, vle, vlt, vne, vnin, vno, vstrip, wapi, win_err, write_json,
    write_profile_text as write_text, wtext,
)
from ctypes import byref as _byref
from functools import partial as _part
from hashlib import sha256 as _sha256
from itertools import count as _icnt
from json import dumps as _jdumps
from os.path import abspath as _pabs, normcase as _pnc
from re import I as _RI, search as _rsearch
from struct import error as _serr, pack as _spk
from urllib.parse import quote as _uquote
from contextlib import suppress as _sup
from ctypes import POINTER as _cptr, byref as _byr, c_void_p as _cvp
from re import fullmatch as _rfm
def wdll(name): return importlib.import_module("modops_win32").dll(name)
if __name__ == "__main__": sys.modules["modops"] = sys.modules[__name__]  # helpers that import modops share this ModopsError
from collections import Counter
from contextlib import contextmanager, suppress
from json import dumps as _jd, loads as _jl
from re import escape as _resc, match as _rm, search as _rs, sub as _rsub
from pathlib import Path
from types import SimpleNamespace
class _LazyMod:
    __slots__ = ("_s",)
    def __init__(self, mod, alias, subs=()): object.__setattr__(self, "_s", (mod, alias, subs))
    def _l(self):
        mod, alias, subs = object.__getattribute__(self, "_s")
        for sub in subs: importlib.import_module(f"{mod}.{sub}")
        globals()[alias] = m = importlib.import_module(mod)
        return m
    def __getattr__(self, n): return getattr(self._l(), n)
    def __setattr__(self, n, v): return setattr(self._l(), n, v)
    def __delattr__(self, n): return delattr(self._l(), n)
    def __dir__(self): return dir(self._l())
def _lazy_fn(m, n):
    def fn(*a, **kw): return getattr(globals()[m], n)(*a, **kw)
    fn.__name__ = n
    return fn
load_consts(globals(), "modops_c")
for _spec in _LAZY_MOD_SPEC.split():
    _h, _, _subs = _spec.partition(":")
    _lk, _, _lm = _h.partition("=")
    globals()[_lk] = _LazyMod(_lm or _lk, _lk, tuple(_subs.split(",")) if _subs else ())
for _spec in _LAZY_FN_SPEC.split():
    _fm, _attrs = _spec.split(":")
    for _item in _attrs.split(","):
        _k, _, _a = _item.partition("=")
        globals()[_k] = _lazy_fn(_fm, _a or _k)
_LAZY_VALS = {k: tuple(rhs.split(":")) for s in _LAZY_VAL_SPEC.split() for k, rhs in (s.split("="),)}
def __getattr__(name):
    if (hit := _LAZY_VALS.get(name)) is not None: return getattr(globals()[hit[0]], hit[1])
    raise AttributeError('module {!r} has no attribute {!r}'.format(__name__, name))
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
ROOT = REPO_ROOT
_CORE = qa_table("core")
DOWNLOAD_HOSTS, REMOTE_KINDS, PARTIAL_SUFFIXES, BASE_MASTERS = (
    tuple(_CORE[k]) for k in _QT95
)
DATA_FOLDERS, LOOSE_DATA_SUFFIXES = (set(_CORE[k]) for k in _QT94)
_ARCHIVE_RESERVED_NAMES = frozenset(_CORE["reserved_names"])
class ModopsError(Exception): pass
def _req(cond, msg):
    if not cond: raise ModopsError(msg)
def _log_ret(msg, val=None):
    print(msg)
    return val
def _entry_mod_dir(mo2_dir, e): return Path(mo2_dir, "mods", e.get("folder") or e["name"])
def _mod(ctx, *p): return ctx.mo2.joinpath("mods", *p)
def _emod(ctx, e): return _entry_mod_dir(ctx.mo2, e)
def _pf(ctx, *p): return ctx.profile_dir.joinpath(*p)
_low = ncf
_suf = extcf
_scf = scf
_ul = uniq
def _wpf(ctx, n, o, **k): write_json(_pf(ctx, n), o, **k)
def _rpf(ctx, n, d=None): return read_json_or(_pf(ctx, n), d)
def _jdump(obj, indent=2): return _jd(obj, ensure_ascii=False, indent=indent, default=str)
def _dry(ctx): return bool(gaf(ctx, "dry"))
def _en(ctx): return getattr(ctx, "lang", "zh") == "en"
def _rep(ctx): return r if is_dict(r := ga(ctx, "_go_report")) else None
def _fail_tool(ctx, name): ctx._tools_failed = {*getattr(ctx, "_tools_failed", ()), name}
def _cat_dict(ctx): return load_json(ctx.catalogue) if ga(ctx, "catalogue") and isf(ctx.catalogue) else {}
def _scale(ctx): return as_dict(_cat_dict(ctx).get("scale"))
def now(): return dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
sha256 = hash_file
def _sha256_many(paths): return hash_files_many(paths, exists_only=True)
load_json = read_json
def md5(path): return hash_file(path, "md5")
_PROV_BATCH = []
PROVENANCE_FIELDS = tuple(_CORE["provenance_fields"])
PROV_KEYS = tuple(map(tuple, _CORE["prov_keys"]))
REPO_PROVENANCE = ROOT / 'config/modlist-provenance.json'
def prov_uid(r): return 'nexus:skyrimspecialedition:{}:{}'.format(r.get('modid'),
        r.get('fileid') or 'sha256:' + gs_s(r,
                'sha256')[:16]) if (k := r.get("kind") or ("github" if r.get("repo") else "nexus" if r.get("modid") and ng(r,
                        "url") else "")) == "nexus" else 'github:{}:{}/{}'.format(r.get('repo'), gstr(r, 'tag'),
                                r.get('archive')) if k == "github" else f"direct:{r['sha256'][:16]}" if r.get("url") and r.get(
                                        "sha256") else "local:" + re.sub(r"[^a-z0-9]+", "-", cf(r.get("name"))).strip("-")
def prov_path(ctx): return ga(ctx, "provenance") or (p if nisd(m := m2(ctx, "modops")) and isd(p := Path(getattr(ctx, "profile_dir",
    m))) else m) / "modops-provenance.json"  # runtime ledger: go never dirties the tracked seed
def _ledger_for_write(path, key, kind):  # a locked ledger raises, a corrupt one moves aside: never rewritten as empty
    try: _req(isinstance(data := read_json(path := Path(path)), dict if key else kind) and (not key or isinstance(data.get(key, kind()), kind)), "wrong ledger shape")
    except FileNotFoundError: return {}
    except (ValueError, ModopsError) as exc:
        os.replace(path, aside := path.with_name(path.name + ".corrupt" + ("-" + now() if exi(path.with_name(path.name + ".corrupt")) else "")))
        return _log_ret('[ledger] WARNING: {} is corrupt ({}); kept as {}'.format(path.name, type(exc).__name__, aside.name), {})
    return data
_REAL_READ_JSON_OR = read_json_or
_PROV_MEMO = StatMemo(8, copy_on_return=False, small_sha_bytes=0)
def _prov_parse(p, data=None):
    d = (read_json_or(p, {}) if p is not None else {}) if data is None else data
    return tuple(dict(zip(gl(d, "fields"), r)) for r in gl(d, "rows") if is_list(r)) if is_dict(d) else ()
def provenance_rows(path, data=None):
    if (data is None and read_json_or is _REAL_READ_JSON_OR
            and isinstance(path, (str, os.PathLike)) and Path(path) == REPO_PROVENANCE):
        return [r.copy() for r in _PROV_MEMO.get_or_compute(REPO_PROVENANCE, _prov_parse)]
    return [r.copy() for r in _prov_parse(path, data)]
def provenance_index(src):  # repo seed + runtime overlay, indexed per exact key
    idx = {}
    by = {}
    for r in (() if is_list(src) else (r for p in (REPO_PROVENANCE, prov_path(src)) for r in provenance_rows(p))): by[k] = {**gd(by, k := (r.get("uid"),
            r.get("name"))), **{f: v for f, v in r.items() if v not in _QT900}}
    for r, keys in ((r, keys) for r in (src if is_list(src) else by.values()) for keys in PROV_KEYS if all(gnin(r, k, _QT900) for k in keys)): push(idx,
            (keys, *(cf(r[k]) for k in keys)), r)
    return idx
@contextmanager
def batch_provenance():
    try: yield _PROV_BATCH.append({})
    finally: [record_provenance(p, None, *rows) for p, rows in _PROV_BATCH.pop().items()]
def record_provenance(path, status, *new): return _PROV_BATCH[-1].setdefault(str(path), []).extend({**r, "status": status or r.get("status")} for r in new) if _PROV_BATCH and new else _write_provenance(path, new, status)
def flush_provenance(): [(_write_provenance(p, rows), _PROV_BATCH[-1].pop(p)) for p,
        rows in list(vit(_PROV_BATCH, -1) if _PROV_BATCH else ())]  # batch stays open; rows leave only once written
def _write_provenance(path, new, status=None):  # merge by (uid, name); rows stay, so a deleted archive stays identifiable
    by = {(r["uid"], r.get("name")): r for r in provenance_rows(path, _ledger_for_write(path, "rows", list) if new else None)}
    for r in new: by[k] = {**gd(by, k := (r.get("uid") or prov_uid(r), r.get("name"))), **{f: r[f] for f in PROVENANCE_FIELDS if gnin(r, f, _QT900)},
            "uid": k[0], "status": status or r.get("status")}
    if new: atomic_replace_bytes(Path(path),
            enc_u('{"schema":"dbw.provenance.v1","fields":' + _jdumps(PROVENANCE_FIELDS) + ',"rows":[\n' + ",\n".join(_jdumps([r.get(f)
                    for f in PROVENANCE_FIELDS], ensure_ascii=False, separators=_QT901) for r in sk(by.values(),
                            lambda r: (r["uid"], str(r["name"])))) + "\n]}\n"), make_parents=True, durable=True)
def resolve_provenance(q, rows):  # exact codes only; ambiguous or contradicting hits fail closed (None)
    if not q: return
    idx, q = rows if is_dict(rows) else provenance_index(list(rows)), {next((k for k, rx in _QT300 if _rfm(rx, q, _RI)),
        "archive"): q} if is_text(q) else q
    def same(r, k): return gin(q, k, _QT101) or gin(r, k, _QT101) or cf(r[k]) == cf(q[k])
    for hits in (gseq(idx, (keys, *(cf(q[k]) for k in keys))) for keys in PROV_KEYS if all(gnin(q, k, _QT101) for k in keys)):
        if hits: return hits[0] if leq({(h["uid"], h.get("sha256")) for h in hits}, 1) and all(same(h,
            k) for h in hits for k in _QT301) else None  # first keyed hit decides
def _state_path(ctx, name): return m2(ctx, 'modops/states') / (sha256_bytes(name.casefold().encode())[:20] + ".json")
def _owned_receipt(folder, receipt_name, schema, mod_name, *, strict=False):
    folder = Path(folder)
    if strict and (exi(folder) or _is_link(folder)):
        _req(_plain_dir(folder) and not _is_link(folder / receipt_name), f"{mod_name}: output is not an owned directory")
        try: receipt = load_json(folder / receipt_name)
        except _E_OV: raise ModopsError(f"{mod_name}: refusing to overwrite a non-owned folder")
        _req(is_dict(receipt) and geq(receipt, "schema", schema) and geq(receipt, "mod", mod_name), f"{mod_name}: refusing to overwrite a non-owned folder")
        return receipt
    return {} if not _plain_dir(folder) or _is_link(folder / receipt_name) else receipt if geq(receipt := _json_dict(folder / receipt_name), "schema",
            schema) and geq(receipt, "mod", mod_name) else {}
def _backup_write_catalogue(path, data):
    shutil.copy2(path, (backup := path.with_name('{}.backup-{}-{}'.format(path.name, now(), os.urandom(3).hex()))))
    write_catalogue(path, data)
    return backup
def _deactivate_plugins(profile_dir, keys):
    if nisf(path := profile_dir / "plugins.txt"): return []
    lines = _lines(path)
    disabled = []
    for i, line in enumerate(lines):
        if line.startswith("*") and cfin(name := line[1:].strip(), keys):
            lines[i] = line[1:]
            disabled.append(name)
    if disabled: write_text(path, jn(lines) + "\n")
    return disabled
def _is_hex(val, rx=_H64, low=False):
    return is_text(val) and bool(rx.fullmatch(val.lower() if low else val))
def check_hash(path, expected, algorithm="sha256"):
    _req(_is_hex(expected, (_H64 if algorithm == "sha256" else _H32), True), 'missing/invalid expected {} for {}'.format(algorithm.upper(), path.name))
    _req((actual := sha256(path) if algorithm == "sha256" else md5(path)).lower() == expected.lower(), '{}: {} mismatch'.format(path.name, algorithm.upper()))
    return actual
def _lines(path): return profile_text(path).splitlines()
def _is_row(line): return line.strip()[:1] not in _QT105
def _row_key(line): return _scf(line.strip().lstrip("*")) if _is_row(line) else ""  # plugins.txt or loadorder.txt
def _mod_key(line): return _scf(line.strip()[1:]) if line.strip()[:1] in _QT90 else ""  # modlist.txt
def record_tool(ctx, tool, status, reason="", ret=None):
    print('[tool] {} {}'.format(tool, status) + (f" ({reason})" if reason else ""))
    if (report := _rep(ctx)) is not None: push(report.setdefault("tools", {}), tool, {"decision": status, "reason": reason})
    return ret
def catalogue_bytes(catalogue): return (_jd(catalogue, indent=1, ensure_ascii=False) + "\n").encode()
def write_catalogue(path, catalogue):
    atomic_replace_bytes(path, catalogue_bytes(catalogue), make_parents=True, durable=True)
    if isf(path.with_name("modlist-changes.json")): __import__("modops_catalog").remember(path, catalogue)
def simple_name(value):
    _req(is_text(value) and value and lle(value, 180) and value.strip(" .") == value, "invalid mod/profile name")
    _req(value not in _QF106 and nrx(_QR107, value), f"invalid name: {value!r}")
    _req(value.split(".")[0].rstrip(" ").upper() not in _ARCHIVE_RESERVED_NAMES, f"reserved name: {value!r}")
    return value
def archive_name(value):
    _req(is_text(value) and Path(value).name == value and "\\" not in value, "unsafe archive name")
    _req(extl(Path(value)) in DOWNLOAD_SUFFIXES, "archive must be .zip, .7z or .rar")
    return simple_name(value)
def archive_member(value):
    _req(is_text(value) and value and "\x00" not in value, "unsafe archive entry")
    parts = sl(value).split("/")
    _req(not (ntpath.isabs(value) or any(p in _QT902 or p != p.rstrip(" .") or any(c in p for c in ':<>"|?*') or any(ord(c) < 32
            or 127 <= ord(c) <= 159 for c in p) or p.split(".")[0].rstrip(" ").upper(
                    ) in _ARCHIVE_RESERVED_NAMES for p in parts)), f"unsafe archive entry: {value!r}")
    return "/".join(parts)
def _strip_dot(name):
    if ntext(name): return name
    name = sl(name)
    while name.startswith("./"): name = name[2:]
    return None if name in _QT93 else name
def _plain_dir(path): return isd(path) and not _is_link(path)
def safe_target(base, relative, *, source=False, case_cache=None):
    parts, base = archive_member(relative).split("/"), Path(base)
    _req(not _is_link(base), "archive target is a link")
    current = base
    for part in parts:
        if (children := case_cache.get(current) if case_cache is not None else None) is None:
            children = {}
            if isd(current):
                for child in current.iterdir(): push(children, _low(child), child)
            if case_cache is not None: case_cache[current] = children
        _req(lle(matches := gt(children, key := part.casefold()), 1) and not (matches and matches[0].name != part and not source),
                "archive path conflicts with existing case")
        current = matches[0] if source and matches else current / part
        if case_cache is not None and not matches: children[key] = [current]
        _req(not _is_link(current), "archive path contains a link")
    _req(current.resolve().is_relative_to(base.resolve()), "archive path escapes its root")
    return current
def runtime_tuple(s): return tuple(int(x) for x in _QR108.findall(str(s))[:4])
def version_key(s):  # total order: 2.0 == 2.0.0, 4.1.5 < 4.1.5g, alpha < beta < rc < release
    head, tag, tail = m.groups() if (m := _QR109.match(strip_s(s))) else (strip_s(s), "~", "")
    return (runtime_tuple(head) + (0,) * 4)[:4], (m[1].lower() if (m := _QR110.search(head)) else ""), tag.lower(), runtime_tuple(tail)
def version_newer(candidate, previous):  # a date never compares with a version
    new, old = ('{}.{}.{}{}'.format(m[1], m[3], m[4], s[m.end():]) if (m := _CALENDAR.match(s)) else None for s in (str(candidate), str(previous)))
    return (not new) == (not old) and bool(runtime_tuple(candidate) and runtime_tuple(previous)) and version_key(new or candidate) > version_key(old or previous)
def config_value(key, envname, settings, default=None): return os.environ.get(envname) or settings.get(key) or default
def check_download_cache_paths(ctx):
    if (cache := ga(ctx, "download_cache")) is None: return
    cache_root = cache.resolve()
    for label, writable in ((label, writable) for label, writable in (("downloads_dir", ctx.downloads), ("mo2_root", ctx.mo2), ("backup_dir", ctx.backup), ("tools_dir", ctx.tools), ("game_root", ctx.game), ("ini_dir", ctx.ini)) if writable is not None):
        _req(not (cache_root == (w := writable.resolve()) or cache_root.is_relative_to(w) or w.is_relative_to(cache_root)), "download_cache_dir overlaps writable " + label)
def default_mo2_root(): return ROOT / "MO2"
def read_local_settings():
    if nisf(path := Path(os.environ.get("MODOPS_LOCAL_SETTINGS", ROOT / 'config/local-settings.json'))): return {}
    try: data = load_json(path)
    except _E_OV as exc: raise ModopsError('{}: unreadable local settings JSON ({})'.format(path, exc)) from None
    _req(is_dict(data), f"{path}: local settings must be a JSON object")
    return data
def settings_catalog(s):
    if is_dict(s) and is_text(c := s.get("catalog")) and (c := c.strip()): return str(p if (p := Path(c)).is_absolute() else ROOT / p)
    own = Path(text_of(is_dict(s) and s.get("mo2_root")), 'modops/modlist-catalog.json')  # this PC's list: modops_catalog.own_list
    return str(own if own.is_absolute() and isf(own) else ROOT / 'config/modlist-catalog.json')
def default_download_cache(mo2):
    if os.name != "nt": return
    drive = Path(_pabs(mo2)).drive
    system = (os.environ.get("SystemDrive") or "C:").rstrip("\\/")
    return None if not drive or drive.startswith("\\\\") or cfeq(drive, system.casefold()) or nisd(drive + "\\") else Path(drive + "\\",
        DOWNLOAD_CACHE_NAME)
class Context:
    def __init__(self, args):
        self.local_settings = s = read_local_settings()
        self.browser = config_value("browser", "MODOPS_BROWSER", s)
        self.mo2 = Path(args.mo2 or config_value("mo2_root", "MODOPS_MO2_ROOT", s, str(default_mo2_root())))
        game_data = config_value("game_data", "MODOPS_GAME_DATA", s)
        game_root = args.game_root or config_value("game_root", "MODOPS_GAME_ROOT", s)
        self.game = Path(game_root) if game_root else (Path(game_data).parent if game_data else None)
        w32 = __import__("modops_win32")
        prof_dir = w32.known_folder("5E6C858F-0E22-4760-9AFE-EA3317B67173")
        home_override = prof_dir is not None and cf(os.path.abspath(str(Path.home()))) != cf(os.path.abspath(str(prof_dir)))
        docs_dir = (Path.home() / "Documents") if home_override else w32.known_folder_documents()
        self.ini = Path(args.ini_dir or config_value("ini_dir", "MODOPS_INI_DIR", s, str(docs_dir / 'My Games/Skyrim Special Edition')))
        self.backup = Path(args.backup_dir or config_value("backup_dir", "MODOPS_BACKUP_DIR", s, str(self.mo2.parent / "ModOps-Backups")))
        self.tools = Path(args.tools_dir or config_value("tools_dir", "MODOPS_TOOLS_DIR", s, str(self.mo2.parent / "ModOps-Tools")))
        self.downloads = Path(args.downloads or config_value("downloads_dir", "MODOPS_DOWNLOADS", s, str(m2(self, "downloads"))))
        if (cache_dir := ga(args, "download_cache") or config_value("download_cache_dir", "MODOPS_DOWNLOAD_CACHE",
            s)) and scf(str(cache_dir)) in CACHE_DISABLED: self.download_cache = None
        elif cache_dir: self.download_cache = Path(cache_dir)
        else:
            self.download_cache = default_download_cache(self.mo2)
            try: check_download_cache_paths(self)
            except ModopsError: self.download_cache = None
        check_download_cache_paths(self)
        self.profile = simple_name(getattr(args, "profile", "") or "")
        self.profile_dir = m2(self, "profiles") / self.profile
        self.catalogue = Path(getattr(args, "catalog", "") or settings_catalog(s))
        self.rules_file = Path(os.environ.get("MODOPS_RULES", ROOT / 'config/modops-rules.json'))
        self.rules = load_json(self.rules_file) if isf(self.rules_file) else {}
        self.dry = bool(gaf(args, "dry_run"))
        toolpins.apply(self.tools)
        if not self.dry: self.catalogue = __import__("modops_catalog").own_list(self.catalogue, self.mo2, s)
        self.acquire_only = bool(gaf(args, "acquire_only"))
        self.size = ga(args, "size")
        self.command = ga(args, "command")
        self.compact, self.allow_save_loss = bool(gaf(args, "compact")), bool(gaf(args, "allow_save_loss"))
        self.lang = ga(args, "game_lang") or ("en" if scf(str(config_value("language", "MODOPS_LANG", s,
            "zh"))) == "en" else "zh")  # en: native English, no CHT
        self.compact_plugins, self.seven_zip, self.pandora = tuple(getattr(args, "compact_plugin", ()) or ()), None, None
    def validate_live(self):
        _req(isf(m2(self, "ModOrganizer.exe")), f"MO2 not found: {m2(self, 'ModOrganizer.exe')}")
        _req(self.game and isf(self.game / "SkyrimSE.exe"), "SkyrimSE.exe missing: configure MODOPS_GAME_ROOT or game_root")
def file_version(exe):
    if os.name == "nt":
        with suppress(OSError, AttributeError, ValueError):
            ver = __import__("modops_win32").dll("version")
            if size := ver.GetFileVersionInfoSizeW(str(exe), None):
                buf = ctypes.create_string_buffer(size)
                val = _cvp()
                length = ctypes.wintypes.UINT()
                if ver.GetFileVersionInfoW(str(exe), 0, size, buf) and ver.VerQueryValueW(buf, "\\", _byr(val), _byr(length)):
                    hi, lo = struct.unpack_from("<II", ctypes.string_at(val, length.value), 8)
                    return '{}.{}.{}.{}'.format(hi >> 16, hi & 65535, lo >> 16, lo & 65535)
    return marker.read_text("utf-8").strip() if isf(marker := exe.parent / "runtime.version") else "unknown"
def read_catalogue(ctx):
    value = _jl((raw_catalogue := ctx.catalogue.read_bytes()).decode("utf-8-sig"))
    ctx._selected_catalogue_hash = sha256_bytes(raw_catalogue)
    _req(is_dict(value) and is_list(value.get("entries")), f"invalid catalogue {ctx.catalogue}")
    policy = modops_size.size_policy(value)
    chosen = modops_size.selected_size(ctx, value)
    en_drop = {gstr(e, "name").casefold() for e in value["entries"] if _en(ctx) and is_dict(e) and entry_category(e) == "Translation"}
    smoke, ctx._size_selected = smoke_names(value) - en_drop if chosen == modops_size.SMOKE else None, chosen
    ctx._size_higher_count = sum(is_dict(e) and gt1(e, "enabled") and (cfnin(gs(e, "name"), smoke) if smoke is not None else modops_size.tier_of(e,
            policy) > chosen) for e in value["entries"])
    rows = []
    seen = set()
    incompatible = gl(ctx.rules, "keep_disabled")
    data = {n.casefold() for n in implicit_game_plugins(ctx)} if ga(ctx,
        "game") and isf(ctx.game / "Skyrim.ccc") else None  # None: not a real game folder
    for original in value["entries"]:
        if (cfnin(gs(original, "name"), smoke) if smoke is not None else modops_size.tier_of(original, policy) > chosen) or not gt1(original,
                "enabled") or cfin(gs(original, "name"), en_drop): continue
        _m0 = original.get
        _req(cfnin(name := simple_name(_m0("name")), seen), "duplicate mod: " + name)
        seen.add(name.casefold())
        rt = _m0("supported_runtimes")
        if ((rt is not None and RUNTIME not in rt)
                or (_m0("min_runtime") and runtime_tuple(RUNTIME) < runtime_tuple(original["min_runtime"]))
                or (_m0("max_runtime") and runtime_tuple(RUNTIME) > runtime_tuple(original["max_runtime"]))
                or any("mod_glob" in x and fnmatch.fnmatch(name.casefold(), cfk(x, "mod_glob")) for x in incompatible)):
            continue
        if data is not None and (lack := [f for f in gseq(original, "game_files") if f not in data]):
            print('[plan] {}: this game has no {}; not part of the list'.format(name, jc(lack)))
            continue
        if (e := dict(original)).get("archive") and gin(e, "kind", _QT71): archive_name(e["archive"])
        rows.append(e)
    if smoke is not None: _req(not (missing := smoke - {cfk(e, "name") for e in rows}),
            "smoke tier contains incompatible or disabled entries: " + jc(sorted(missing)))
    import modops_saves
    if smoke is None: rows = modops_saves.hold(ctx, rows, value["entries"])
    def _prune_deps(cur):
        while True:
            enabled = {cfk(e, "name") for e in cur}
            if not (skipped := [e for e in cur if any(cfnin(n, enabled) for k in _QT24 for n in gl(e, k))]): return cur
            _req(smoke is None, "smoke tier has missing dependencies: " + jc((e["name"] for e in skipped)))
            for entry in skipped: print('[plan] skipping {} {}: {} not enabled'.format('patch' if (is_patch := any(cfnin(n, enabled) for n in gl(entry,
                    'patch_for'))) else 'mod', entry['name'], 'target' if is_patch else 'requirement'))
            skipped_names = {cfk(e, "name") for e in skipped}
            cur = [e for e in cur if cfnin(e["name"], skipped_names)]
    rows = _prune_deps(rows)
    import modops_add as _add
    if conflicts := _add.exclusive_conflicts(ctx.rules, rows):
        chains = gseq(read_json_dict(ROOT / 'config/renewal-slots.json'), "upgrade_chains")
        drop_leg = set()
        for _g, _w, names in conflicts:
            c_rows = [e for e in rows if vin(e, "name", names)]
            for ch in chains:
                lp = gstr(ch, "legacy")
                sp = gstr(ch, "successor")
                if lp and sp and any(_rs(sp, e["name"], _RI) for e in c_rows):
                    for e in c_rows:
                        if ng(e, "save_held") and _rs(lp, e["name"], _RI) and not _rs(sp, e["name"], _RI):
                            drop_leg.add(cfk(e, "name"))
        if drop_leg:
            for e in rows:
                if cfin(e["name"], drop_leg): print(f"[plan] skipping superseded mod {e['name']}: superseded by upgrade_chains")
            rows = _prune_deps([e for e in rows if cfnin(e["name"], drop_leg)])
            conflicts = _add.exclusive_conflicts(ctx.rules, rows)
        for group, why, names in conflicts: raise ModopsError('exclusive group {}: {} are enabled together; {}'.format(group, jc(names), why))
    rows.sort(key=lambda e: (int(g0(e, "priority")), cfk(e, "name")))
    if ga(ctx, "_texture_tier"): apply_texture_variants(ctx, rows)
    for e in rows: e.update({"plugins": _installed_plugins(_emod(ctx, e), e)} if e.get("plugins") else {})
    ctx._selected_rows, ctx._fomod_tops, ctx._fomod_all = rows, None, None
    return rows
def request_json(url, *, payload=None, headers=None, hosts=("api.github.com",)):
    _req(url.startswith("https://"), "only HTTPS metadata requests allowed")
    h = {"User-Agent": "dragon-break-workshop/1", "Accept": "application/vnd.github+json",
            **({"Content-Type": "application/json"} if (raw := _jdumps(payload).encode() if payload is not None else None) is not None
                    else {}), **(headers or {})}
    import modops_net, modops_nexus_api  # S-1: exact host, no proxy, redirects refused
    try: return modops_nexus_api.github_fetch(url, h, lambda hdrs, **kw: modops_net.fetch_json(url, hosts=hosts, headers=hdrs, data=raw, timeout=30, max_bytes=MAX_JSON, **kw))
    except (OSError, ValueError,
            modops_net.NetRefused) as exc: raise ModopsError('metadata unavailable for {}: {}'.format(urllib.parse.urlsplit(url).hostname,
                    type(exc).__name__)) from exc
def github_asset(repo, tag, asset_name=None, previous=None):
    _req(_QR111.fullmatch(str(repo)), "invalid GitHub repository")
    _req(_QR112.fullmatch(str(tag)), "invalid pinned release tag")
    assets = glist(data := request_json('{}/repos/{}/releases/tags/{}'.format(GITHUB_API, repo, _uquote(tag, safe=''))), "assets")
    if asset_name: matched = [a for a in assets if geq(a, "name", asset_name)]
    else:
        matched = [a for a in assets if extl(Path(gstr(a, "name"))) in DOWNLOAD_SUFFIXES]
        if previous:
            def vless(s): return _QR113.sub("", s).lower().replace("-", "").replace("_", "")
            matched = [a for a in matched if vless(gstr(a, "name")) == vless(previous)]
    _req(leq(matched, 1), '{}@{}: expected one release asset; got {}'.format(repo, tag, len(matched)))
    url = gstr(asset := matched[0], "browser_download_url")
    digest = gstr(asset, "digest")
    _req(url.startswith('https://github.com/{}/releases/download/{}/'.format(repo, tag)) and re.fullmatch(r"sha256:[0-9a-fA-F]{64}", digest),
            '{}@{}: missing publisher SHA256; cannot download'.format(repo, tag))
    return mkd('url sha256 name version', url, digest.split(":", 1)[1].lower(), asset["name"], data.get("tag_name", tag))
def download_verified(url, path, expected):
    _req(url.startswith("https://"), "downloads must be HTTPS")
    if isf(path):
        check_hash(path, expected)
        return path
    mkdirs(path.parent)
    import modops_net  # S-1: streamed to a .part file, pinned, redirect hops revalidated against DOWNLOAD_HOSTS
    try: modops_net.fetch_to_file(url, str(path), sha256=expected.lower(), hosts=DOWNLOAD_HOSTS, headers={"User-Agent": "dragon-break-workshop/1"}, timeout=90)
    except modops_net.NetRefused as exc: raise ModopsError(f"downloaded {path.name}: {'SHA256 mismatch' if exc.code == 'HASH_MISMATCH' else exc}") from None
    return path
_nexus_next_call = 0.0
def nexus_query(query, variables):
    global _nexus_next_call
    req = urllib.request.Request(NEXUS_API, data=enc_u(_jdumps({"query": query, "variables": variables})),
            headers={"User-Agent": "dragon-break-workshop/1", "Content-Type": "application/json", "Accept": "application/json"})
    for attempt in range(5):
        if (wait := max(0.0, _nexus_next_call - time.monotonic())): time.sleep(min(wait, 120))
        try:
            with urllib.request.urlopen(req, timeout=40) as response:
                raw = response.read(MAX_JSON + 1)
                hdrs = response.headers
                _req(lle(raw, MAX_JSON), "Nexus metadata response exceeds size limit")
                _req((rem := lambda *ns: next((int(vstrip(hdrs, n)) for n in ns if gs(hdrs, n).strip().isdigit()), None))("X-RL-Daily-Remaining",
                        "X-RateLimit-Daily-Remaining") != 0, "Nexus daily API quota exhausted; retry after quota reset")
                if (hourly := rem("X-RL-Hourly-Remaining", "X-RateLimit-Remaining")) is not None and hourly <= 1:
                    reset = hdrs.get("Retry-After") or hdrs.get("X-RateLimit-Reset") or "60"
                    try: delay = float(reset)
                    except _E_TV: delay = 60.0
                    _nexus_next_call = time.monotonic() + min(120, max(5, delay))
                else: _nexus_next_call = time.monotonic() + 1.2
                obj = _jl(raw)
                errs = obj.get("errors")
                data = obj.get("data")
                if errs or ndict(data):
                    elist = [e for e in (errs if is_list(errs) else ()) if is_dict(e)]
                    err_s = j1((f"{gstr(e, 'message')} {gstr(gmap(e, 'extensions'), 'code')}".strip() for e in elist)).strip()
                    sfx = f": {err_s[:160]}" if err_s else ""
                    if any(t in err_s.casefold() for t in _QT115) or (ndict(data) and not elist):
                        raise ModopsError("Nexus GraphQL schema error" + sfx)
                    if is_dict(data) and any(e.get("path") for e in elist):
                        exc = ModopsError("Nexus GraphQL batch item error" + sfx)
                        exc.partial_data, exc.error_paths = data, {p[0] for e in elist if is_list(p := e.get("path")) and p}
                        raise exc
                    raise ModopsError("Nexus GraphQL server error" + sfx)
                return data
        except urllib.error.HTTPError as exc:
            if exc.code != 429: raise ModopsError(f"Nexus metadata HTTP {exc.code}") from None
            try: retry = float(gstr(exc.headers or {}, "Retry-After"))
            except _E_TV: retry = 0.0
            ok = 0 < retry < 1e9
            _nexus_next_call = time.monotonic() + min(120, max(2, retry if ok else _QT92[attempt]))
            if attempt == 4 or ok and retry > 120:
                raise ModopsError("Nexus metadata API rate limited" + (f" (Retry-After {max(1, int(retry))}s); resume later with --cache" if ok else " after bounded retries")) from None
        except (urllib.error.URLError, OSError, ValueError) as exc:
            if attempt == 4: raise ModopsError("Nexus metadata unavailable: " + type(exc).__name__) from None
            _nexus_next_call = time.monotonic() + min(16, 2**attempt)
    raise ModopsError("Nexus metadata retries exhausted")
def nexus_hash_batch(digests):
    if not digests: return {}
    _req(lle(digests, 12) and all(_is_hex(d, _H32) for d in digests), "invalid Nexus metadata batch")
    data = nexus_query("query { " + j1([f'h{i}:fileHash(md5:"{d}"){{gameId modFile{{modId fileId name version}}}}' for i, d in enumerate(digests)]) + " }", {})
    return {d: [x["modFile"] for x in glist(data, f"h{i}") if gs_s(x, "gameId") == str(NEXUS_GAME) and is_dict(x.get("modFile"))] for i,
        d in enumerate(digests)}
def nexus_files(modid): return [__import__("modops_sources")._sized(f)
        for f in glist(nexus_query("query($id:ID!){modFiles(modId:$id,gameId:1704){fileId name version category date sizeInBytes}}",
                {"id": str(modid)}), "modFiles")]
def github_latest(repo):
    _req(_QR111.fullmatch(repo), "invalid GitHub repository")
    return gstr(request_json('{}/repos/{}/releases/latest'.format(GITHUB_API, repo)), "tag_name")
def _toolpin_call(fn, *args, **kwargs):
    try: return fn(*args, **kwargs)
    except toolpins.ToolPinError as exc: raise ModopsError(str(exc)) from None
def pinned_tool(name, path, origin=None): return _toolpin_call(toolpins.require, name, path, origin=origin)
def pinned_override(name): return _toolpin_call(toolpins.env_override, name)
def require_tool_dotnet(name, exe): return _toolpin_call(toolpins.check_dotnet, name, exe)
def with_dotnet(ctx, fn, *args):  # .NET missing: add the pinned portable runtime; MO2 children inherit DOTNET_ROOT
    try: return fn(*args)
    except ModopsError as exc: _req("which is not installed" in str(exc), str(exc))
    with suppress(RuntimeError, OSError): __import__("modops_bootstrap").ensure_dotnet(ctx)
    return fn(*args)
def require_pinned_rules(ctx):
    pinned = ROOT / 'config/modops-rules.json'
    if ctx.rules_file.resolve() == pinned.resolve(): return
    expected = sha256(pinned) if isf(pinned) else None
    actual = sha256(ctx.rules_file) if isf(ctx.rules_file) else None
    _req(actual is not None and actual == expected,
            'MODOPS_RULES override {} {}, not the pinned config/modops-rules.json ({}); unset MODOPS_RULES or commit the rules change to '
                'config/modops-rules.json'.format(ctx.rules_file, 'has SHA-256 ' + actual if actual else 'does not exist', expected))
def ensure_7zip(ctx):
    found = [*(ctx.tools / "7zip").rglob("7z.exe"), Path(os.environ.get("ProgramFiles", r"C:\Program Files"), '7-Zip/7z.exe'), *map(Path, filter(None,
        [shutil.which("7z")]))]
    ctx.seven_zip = pinned_override("7zip") or next((p for p in found if toolpins.matches("7zip", p)), None) or ensure_registry_tool(ctx, "sevenzip")
    return ctx.seven_zip
def ensure_pandora(ctx): return ensure_registry_tool(ctx, "pandora")
def _preflight_paths(base, entries, *, overwrite=False):
    seen = {}
    explicit = set()
    case_cache = {}
    for name, directory in entries:
        for index in range(len((parts := archive_member(name).split("/")))):
            key = (path := "/".join(parts[:index + 1])).casefold()
            is_dir = index < len(parts) - 1 or directory
            _req(not (previous := seen.get(key)) or previous == (path, is_dir), "archive path case alias or file/directory collision")
            if index == len(parts) - 1:
                _req(key not in explicit or (overwrite and not (is_dir is False and previous[1])), "duplicate archive path")
                explicit.add(key)
            seen[key], target = (path, is_dir), safe_target(base, path, case_cache=case_cache)
            _req(nexi(target) or isd(target) == is_dir, "archive path conflicts with existing file or directory")
def _canonical_entries(entries):
    spelling = {}
    aligned = []
    unique = []
    dirs = set()
    for name, directory in entries:
        parts = archive_member(name).split("/")
        out = []
        for index, part in enumerate(parts): out.append(spelling.setdefault("/".join(out + [part]).casefold(), part) if index < len(parts) - 1 or directory else part)
        ap(aligned, name := "/".join(out), directory)
        if directory:
            if cfin(name, dirs): continue
            dirs.add(name.casefold())
        ap(unique, name, directory)
    return aligned, unique
def _seven_zip_members(listing):
    preamble, marker, members = listing.replace("\r\n", "\n").partition("\n----------\n")
    _, sep, properties = preamble.partition("\n--\n")
    _req(marker and "\n----------\n" not in members and sep, "invalid 7-Zip technical listing")
    props = {}
    for line in properties.splitlines():
        if not line or _QR116.fullmatch(line): continue
        key, sep, value = line.partition(" = ")
        _req(sep and key, "invalid 7-Zip archive properties")
        if key in _QT91:
            _req(key not in props, "ambiguous archive properties")
            props[key] = value
    _req(not (((rar := gin(props, "Type", _QT903)) and gne(props, "Multivolume", "-")) or geq(props, "Multivolume", "+") or props.get("Volumes",
            "1") != "1" or geq(props, "Encrypted", "+") or props.get("Tail Size", "0") != "0"), "unsupported archive")
    result = []
    fields = {}
    trailer = False
    for line in members.splitlines() + [""]:
        if _QR118.fullmatch(line):
            _req(not trailer, "ambiguous 7-Zip warning trailer")
            trailer = True
            line = ""
        elif line and trailer: raise ModopsError("data after 7-Zip warning trailer")
        if line:
            key, sep, value = line.partition(" = ")
            _req(sep and key and key not in fields and (fields or key == "Path"), "invalid 7-Zip member listing")
            fields[key] = value
            continue
        if not fields: continue
        unix = tokens[-1] if (tokens := gstr(fields, "Attributes").split()) and _QR119.fullmatch(tokens[-1]) else None
        directory = "D" in (tokens[0] if tokens and vne(tokens, 0, unix) and nsw(tokens[0], "0x") else "") or (unix or "")[:1] == "d"
        if (folder := fields.get("Folder")) in _QT90:
            _req(not tokens or (folder == "+") == directory, "ambiguous 7-Zip directory flag")
            directory = folder == "+"
        name = fields.get("Path")
        if directory and is_text(name) and name.endswith(_QT87): name = name[:-1]
        if (name := _strip_dot(name)) is None:
            fields = {}
            continue
        name = archive_member(name)
        _req(not (any(geq(fields, k, "+") for k in _QT89)
                  or (rar and gstr(fields, "Volume Index") != "")
                  or any(gs(fields, k) for k in _QT88)
                  or gstr(fields, "Attributes").split(" ")[-1][:1].lower() == "l"), "unsupported archive member")
        ap(result, name, directory)
        fields = {}
    return result
def _run_7z(seven_zip, args, archive_label, op_label):
    _req((proc := subprocess.run([str(seven_zip), *args], capture_output=True, encoding="utf-8", errors="strict", timeout=600, creationflags=NO_WINDOW)).stdout is not None and proc.stderr is not None, f"7-Zip {op_label} output is not valid UTF-8")
    _req(not proc.returncode, '{} for {}: {}'.format('7-Zip listing failed' if op_label == 'listing' else '7-Zip failed', archive_label, proc.stderr[-400:]))
    return proc.stdout
def extract(archive, out, seven_zip=None):
    import modops_selfupdate
    _extract(archive, out, seven_zip)
    if hit := modops_selfupdate.defender_hit(out, archive.name): raise ModopsError(hit)
def _extract(archive, out, seven_zip=None):
    if extl(archive) == ".zip":
        with zipfile.ZipFile(archive) as z:
            supported = True
            for info in (info for info in z.infolist() if nisd(info)):
                try: z.open(info).close()
                except NotImplementedError:
                    supported = False
                    break
            if supported:
                entries = []
                infos = []
                for info in z.infolist():
                    original = info.orig_filename
                    directory = info.orig_filename.endswith(_QT87)
                    _req(((info.external_attr >> 16) & 0o170000) in _QT86, "archive link or special file not supported")
                    if (name := _strip_dot(original[:-1] if directory else original)) is None:
                        _req(directory, "unsafe archive entry: '.'")
                        continue
                    ap(entries, archive_member(name), directory)
                    infos.append(info)
                aligned, unique = _canonical_entries(entries)
                _preflight_paths(out, unique)
                mkdirs(out)
                case_cache = {}
                for info, (name, directory) in zip(infos, aligned):
                    p = safe_target(out, name, case_cache=case_cache)
                    if directory: mkdirs(p)
                    else:
                        mkdirs(p.parent)
                        with z.open(info) as src, p.open("wb") as dst: shutil.copyfileobj(src, dst)
                return
    _req(seven_zip and isf(seven_zip), "7-Zip is required to extract 7z/rar archives and zips with unsupported compression")
    _preflight_paths(out, (entries := _canonical_entries(_seven_zip_members(_run_7z(seven_zip, ["l", "-slt", "-sccUTF-8", "--", str(archive)], archive.name, "listing")))[1]))
    with tempfile.TemporaryDirectory(prefix=".modops-archive-", dir=(out.parent if isd(out.parent) else None)) as temp:
        _run_7z(seven_zip, ["x", "-y", "-sccUTF-8", f"-o{(stage := Path(temp))}", "--", str(archive)], archive.name, "extraction")
        actual = []
        for p in stage.rglob("*"):
            _req(not _is_link(p) and p.resolve().is_relative_to(stage.resolve()), "archive extracted outside its staging directory")
            ap(actual, relp(p, stage), isd(p))
        _preflight_paths(stage, (actual := _canonical_entries(actual)[1]))
        _req({n.casefold() for n, d in actual if not d} == {n.casefold() for n, d in entries if not d}, "7-Zip output does not match its listing")
        _copy_payloads([(p, out / p.name) for p in stage.iterdir()], out)
def _copy_payloads(mappings, base):
    entries = []
    files = []
    spelling = {}
    for src, dst in mappings:
        _req(not _is_link(src) and exi(src), f"FOMOD references missing or linked payload {src.name}")
        _req(dst.is_relative_to(base), "FOMOD destination escapes its root")
        src_root = src.resolve() if isd(src) else src.parent.resolve()
        for item in [src] + (list(src.rglob("*")) if isd(src) else []):
            _req(not _is_link(item) and item.resolve().is_relative_to(src_root), "FOMOD payload contains a link")
            if (destination := dst / item.relative_to(src) if item != src else dst) == base:
                _req(isd(item), "FOMOD file destination is a directory")
                continue
            parts = []
            for part in destination.relative_to(base).parts: parts.append(spelling.setdefault("/".join(parts + [part]).casefold(), part))
            ap(entries, name := "/".join(parts), isd(item))
            ap(files, item, name, isd(item))
    _preflight_paths(base, entries, overwrite=True)
    case_cache = {}
    for item, name, directory in files:
        dest = safe_target(base, name, case_cache=case_cache)
        if directory: mkdirs(dest)
        else:
            mkdirs(dest.parent)
            shutil.copy2(item, dest)
def normalize_root(extracted):
    cur = extracted
    for _ in range(3):
        if leq(top := list(cur.iterdir()),
                1) and top[0].is_dir() and (name := top[0].name.lower()) not in DATA_FOLDERS and (name not in _QT904
                        or any(p.name.lower() in DATA_FOLDERS for p in top[0].iterdir())): cur = top[0]
        else: break
    return cur
def _fomod_path(value): return "/".join(p for p in (part if part == ".." else part.rstrip(" .") for part in sl(value or "").split("/")) if p)
def _ftag(node): return node.tag.split("}", 1)[-1].lower() if is_text(node.tag) else ""
def _source_mappings(element, root, target):
    mappings = []
    for node in list(element):
        if (kind := _ftag(node)) not in _QT85: continue
        raw_dest = node.get("destination", raw := gstr(node, "source"))  # no destination: MO2 keeps the source path
        source = _fomod_path(raw)
        destination = _fomod_path(raw_dest)
        if not source and not (kind == "folder" and raw.strip()): continue
        src = safe_target(root, source, source=True) if source else root
        if kind == "file" and nisd(src) and (not destination
                or raw_dest.rstrip().endswith(_QT905)): destination = f"{destination}/{src.name}" if destination else src.name
        ap(mappings, src, safe_target(target, destination) if destination else target)
    return mappings
def install_sources(element, root, target): _copy_payloads(_source_mappings(element, root, target), target)
def _fomod_deps(node, flags, active_file, installed_file=None):
    installed_file = installed_file or active_file
    if node is None: return True
    results = []
    _b0 = results.append
    for child in node:
        if (tag := child.tag) == "flagDependency": _b0(gs(flags, gstr(child, "flag")) == (gstr(child, "value")))
        elif tag == "fileDependency":
            rel = gstr(child, "file")
            state = child.get("state", "Active")
            _b0(bool(active_file(rel)) if state == "Active" else bool(installed_file(rel)) and not active_file(rel) if state == "Inactive"
                    else not installed_file(rel) if state == "Missing" else False)
        elif tag == "gameDependency": _b0(GAME_VERSION >= runtime_tuple(gstr(child, "version")))
        elif tag in _QT84: _b0(SKSE_VERSION >= runtime_tuple(gstr(child, "version")))
        elif tag == "fommDependency": _b0(True)
        elif tag in _QT83: _b0(_fomod_deps(child, flags, active_file, installed_file))
    return True if not results else (any(results) if node.get("operator", "And") == "Or" else all(results))
def _top_names(mods, names, tops):  # {top-level name: the mods that hold it}: a question about one file then asks only those
    for mod in names:
        with suppress(OSError): [push(tops, n.casefold(), mod) for n in os.listdir(mods / mod)]
    return tops
def _fomod_rel(value):
    rel = _fomod_path(value)
    return rel[5:] if cf_start(rel, "data/") else rel
def fomod_file_active(ctx, rel):  # as after this run: write_profile enables the selected mods last
    if not (rel := _fomod_rel(rel)): return False
    if ctx.game and exi(ctx.game / "Data" / archive_member(rel)): return True
    mods = _mod(ctx)
    if (tops := ga(ctx, "_fomod_tops")) is None:  # top-level name -> active mods; None: a listed plugin not on disk yet
        rows = [e for e in getattr(ctx, "_selected_rows", ()) if e.get("profile_disabled") is not True]
        tops = ctx._fomod_tops = {p.casefold(): [None] for e in rows for p in gseq(e, "plugins")}
        _top_names(mods, {*enabled_mods(ctx.profile_dir), *(e["name"] for e in rows)} - {e["name"] for e in (_kept_disabled_entries(ctx) if rows else ())}, tops)
    return any(mod is None or exi(mods / mod / rel) for mod in gseq(tops, rel.split("/")[0].casefold()))
def fomod_file_installed(ctx, rel):
    if fomod_file_active(ctx, rel) or not (rel := _fomod_rel(rel)): return bool(rel)
    if (tops := ga(ctx, "_fomod_all")) is None: tops = ctx._fomod_all = _top_names(mods := _mod(ctx), os.listdir(mods), {})
    return any(exi(_mod(ctx, mod, rel)) for mod in gseq(tops, rel.split("/")[0].casefold()))
def install_rule_inputs(rules, entry):
    _m0 = entry.get
    key = f"{_m0('modid')}:{_m0('fileid')}"
    pins = gd(rules, "fomod_choices")
    if (selected := pins.get(key)) is None and is_int(fb := _m0("fomod_choice_fileid")): selected = pins.get(f"{_m0('modid')}:{fb}")
    if selected is not None and (nlist(selected) or nall((is_text(x) for x in selected))):
        raise ModopsError("FOMOD_PIN_INVALID", f"{_m0('name', key)}: fomod_choices must be list[str]")
    result = {"fomod_choices": list(selected)} if selected is not None else {}
    if (prefs := [{"group": p.get("group"), "option_substring": p["option_substring"]} for p in gl(rules,
            "fomod_preferences") if fnmatch.fnmatch(entry["name"].lower(),
                    gs(p, "mod_glob").lower()) and p.get("option_substring")]): result["fomod_preferences"] = prefs
    for rule in (rule for rule in _QT82 if key in gd(rules, rule)): result[rule] = sub2(rules, rule, key)
    if wanted_plugins := g2(rules, "fomod_plugins", entry["name"]): result["fomod_plugins"] = list(wanted_plugins)
    locks_map = gd(rules, "fomod_locks")
    if (locks := locks_map.get(key)) is None and is_int(fb := _m0("fomod_choice_fileid")): locks = locks_map.get(f"{_m0('modid')}:{fb}")
    if locks is None: locks = locks_map.get(entry["name"])
    if is_dict(locks): result["fomod_locks"] = locks  # Phase R decision locks
    return result
def install_rule_inputs_current(meta, expected):
    if (actual := gd(meta, "install_rule_inputs")) == expected: return True
    if "install_rule_inputs" not in meta and set(expected) == {"fomod_choices"} and geq(meta, "fomod",
            expected["fomod_choices"]): return True  # receipt older than the key, same FOMOD answers
    if ndict(actual) or "fomod_locks" in actual or "fomod_locks" not in expected: return False
    if {k: v for k, v in expected.items() if k != "fomod_locks"} != actual: return False
    if ndict(locks := expected["fomod_locks"]) or nlist(answers := meta.get("fomod")): return False
    if nall((is_text(a) for a in answers)): return False
    groups = {}
    for lk, lock in locks.items():
        if ntext(lk) or ndict(lock): return False
        if not _is_hex(lock.get("candidates_sha256")): return False
        if nlist(raw := lock.get("choice")) or nall((is_text(c) for c in raw)) or lne(set(raw), len(raw)): return False
        step_pfx, bare = (vi(m, 1), lk[m.end():]) if (m := _QR121.match(lk)) else (None, lk)
        cands = _ul([bare, *(bare[i + 1:] for i, ch in enumerate(bare) if ch == "/")])  # step_name may itself hold "/"
        if raw: hits = [g for g in cands if all(f"{g} / {c}" in answers for c in raw)]
        else: hits = [] if any(a.startswith(g + " / ") for g in cands for a in answers) else [cands[-1]]
        if lne(hits, 1): return False
        grp = hits[0]
        push(groups, grp, (step_pfx, tuple(sorted(raw)), Counter(f"{grp} / {c}" for c in raw), len(raw)))
    for grp, steps in groups.items():
        actual_a = [a for a in answers if a.startswith(grp + " / ")]
        idxs = [i for i, *_ in steps if i is not None]
        if lne(set(idxs), len(idxs)): return False
        if leq({sig for _, sig, *_ in steps}, 1):
            if sum((w for _, _, w, _ in steps), Counter()) != Counter(actual_a): return False
        else:  # distinct choices across steps sharing a group name: each step's slice must match in step order
            if any(i is None or n == 0 for i, _, _, n in steps) or sum(n for _, _, _, n in steps) != len(actual_a): return False
            pos = 0
            for _, _, want, n in sk(steps, ig(0)):
                if Counter(actual_a[pos:pos + n]) != want: return False
                pos += n
    return True
def fomod_candidates_sha256(names): return _sha256(jn(sorted(names)).encode()).hexdigest()
class FomodEscalation(ModopsError):
    def __init__(self, payload):
        super().__init__('FOMOD_CHOICE_ESCALATE {}/{}: {}'.format(payload['step'], payload['group_name'], [c['name'] for c in payload['candidates']]))
        self.payload = payload
def plugin_gate(ctx, **kw): return modops_vfs_engine.gate(ctx, **kw)  # late-bound for patching
def _assemble_decided(unpacked, staged, rules, entry, decide=None, absent=(), **kw):
    memo = {}
    _k = lambda p: (
        p["step_idx"], p["step"], p["group_name"], p["candidates_sha256"],
        tuple((c["name"], c["type"]) for c in p["candidates"]), gb(p, "optional_group"),
    )
    def _dec(e, p):
        if (k := _k(p)) not in memo:
            try: r = decide(e, p)
            except Exception: r = None
            memo[k] = r if is_list(r) else None
        return memo[k]
    replay = (lambda _e, p: gf(memo, _k(p))) if decide else None
    def matters(rel):
        def on(fn): return lambda r: cfeq(_fomod_rel(r), _fomod_rel(rel).casefold()) or fn(r)
        try:
            return assemble_fomod(
                unpacked, staged, rules, entry, dry=True, decide=replay,
                **{**kw, "active_file": on(kw["active_file"]), "installed_file": on(kw["installed_file"])},
            ) != plan
        except FomodEscalation: return True
        except ModopsError: return False
    choices = assemble_fomod(unpacked, staged, rules, entry, decide=_dec if decide else None, **kw)
    if missing := set(absent):
        plan = assemble_fomod(unpacked, staged, rules, entry, dry=True, decide=replay, **kw)
        absent.intersection_update([rel for rel in missing if matters(rel)])
    return choices
def read_fomod_xml(path):
    _req(lle(raw := rbytes(path), 4 << 20), f"{Path(path).name}: FOMOD XML_TOO_LARGE")
    if raw.startswith(b"\xef\xbb\xbf"): text = dec_r(raw[3:])
    elif raw.startswith((b"\xff\xfe", b"\xfe\xff")): text = raw.decode("utf-16", "replace")
    elif b"\x00" in raw[:256]: text = raw.decode("utf-16-le" if raw[1:2] == b"\x00" else "utf-16-be", "replace")
    else:
        try: text = raw.decode()
        except UnicodeDecodeError:
            head = _XML_DECL.match(raw[:512].decode("ascii", "ignore"))
            decl = _XML_DECL_ENC.search(head.group(0)) if head else None
            enc = (decl.group(1) or decl.group(2)) if decl else ""
            try: text = raw.decode(enc or "cp1252")
            except (LookupError, UnicodeDecodeError): text = raw.decode("cp1252", "replace")
    text = text.lstrip("\ufeff")
    _req(nany((t in text.upper() for t in _QT81)), f"{Path(path).name}: FOMOD DTD_FORBIDDEN")
    if head := _XML_DECL.match(text): text = _XML_DECL_ENC.sub("", head.group(0)) + text[head.end():]
    try: root_el = ET.fromstring(text)
    except ET.ParseError as exc: raise ModopsError(f"{Path(path).name}: invalid FOMOD XML: {exc}") from exc
    for el in root_el.iter():
        if is_text(el.tag) and "}" in el.tag: el.tag = el.tag.split("}", 1)[1]
    return root_el
def _adapt_res_choice(selected, usable, texture_tier):
    if texture_tier not in _QT48 or lne(selected, 1) or llt(usable, 2): return selected
    s1 = __import__("modops_systemone")
    def strip(s): return j1(_QR122.sub(" ", _rsub(_RES_TOK, " ", s)).casefold().split())
    if (cur_r := s1._res_val(cur_nm := gstr(selected[0], "name"))) is None or cur_r == (want := _QT906[texture_tier]):
        return selected
    base = strip(cur_nm)
    cands = [(r, c) for c in usable if strip(gstr(c, "name")) == base and (r := s1._res_val(gstr(c, "name"))) is not None]
    return [min(cands, key=lambda rc: (vgt(rc, 0, want), abs(rc[0] - want)))[1]] if lge(cands, 2) else selected
def assemble_fomod(extracted, target, rules, entry, active_file=None, installed_file=None, archive_sha256=None, dry=False,
                   decide=None, texture_tier=None, active_mods=()):
    root = normalize_root(extracted)
    configs = [p for p in root.rglob("ModuleConfig.xml") if p.parent.name.lower() == "fomod"]
    mappings = []
    inputs = install_rule_inputs(rules, entry)
    variant = inputs.get("variant_subdir")
    plugin_wanted = {cf(n) for n in gl(inputs, "fomod_plugins")}
    def skip_plugin(s): return plugin_wanted and isf(s) and _suf(s) in _PLUGIN_EXTS and _low(s) not in plugin_wanted
    _req(variant is None or not configs, f"{entry['name']}: variant_subdir is only for non-FOMOD archives")
    if not configs:
        data = next((p for p in root.iterdir() if isd(p) and p.name.lower() == "data"), root)
        if variant is not None:
            _req(is_text(variant) and variant.strip() and nany((s in variant for s in _QT905)) and variant not in _QT907,
                f"{entry['name']}: invalid variant_subdir rule")
            wanted = unicodedata.normalize("NFC", variant).casefold()
            _req(leq(matches := [p for p in root.iterdir() if p.is_dir() and cfeq(unicodedata.normalize("NFC", p.name), wanted)], 1),
                    '{}: variant_subdir {!r} must match exactly one archive root folder (found {})'.format(entry['name'], variant, len(matches)))
            data = matches[0]
        mappings.extend((s, target / (LONE_FOLDERS.get(s.name.lower(), s.name) if s.is_dir() else s.name)) for s in data.iterdir() if s.name.lower() != "fomod" and not skip_plugin(s))
        if data != root:
            wanted = {n.casefold() for n in gl(entry, "plugins")} - {_low(s) for s, _ in mappings if isf(s)}
            mappings.extend((s, target / s.name) for s in root.iterdir() if isf(s) and _low(s) in wanted)
        return [] if dry else _copy_payloads(mappings, target) or []
    _req(leq(configs, 1), "multiple FOMOD manifests; cannot choose automatically")
    doc = read_fomod_xml(configs[0])
    root = configs[0].parent.parent
    tier = texture_tier or "2K"
    def sub_tier(s): return s.replace("$TEXTURE_TIER", tier) if is_text(s) and "$TEXTURE_TIER" in s else s
    prefs = (
        [(None, sub_tier(p)) for p in gl(inputs, "fomod_choices") if p]
        + [(p.get("group"), sub_tier(p["option_substring"])) for p in gl(inputs, "fomod_preferences")]
    )
    flags, answers, active_file = {}, [], active_file or (lambda _rel: False)
    installed_file = installed_file or active_file
    _req(_fomod_deps(doc.find("moduleDependencies"), flags, active_file, installed_file), f"{entry['name']}: FOMOD moduleDependencies not met")
    sequence = {id(node): index for index, node in enumerate(doc.iter())}
    pending = {}
    def file_priority(node):
        try: return int(node.get("priority", "0"))
        except ValueError as exc: raise ModopsError('{}: FOMOD file priority {!r} is not a number'.format(entry['name'], node.get('priority'))) from exc
    def queue_files(element):
        for node in (element if element is not None else ()):
            if _ftag(node) in _QT908: pending.setdefault(id(node), (file_priority(node), sequence[id(node)], node))
    def ordered(parent, tag):
        if parent is None: return []
        items = parent.findall(tag)
        order = parent.get("order", "Ascending")
        return items if order == "Explicit" else sorted(items, key=lambda n: gstr(n, "name").casefold(), reverse=(order == "Descending"))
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
                if src_rel := _fomod_path(gstr(node, "source")):
                    p = safe_target(root, src_rel, source=True)
                    dlls += [p] if isf(p) and extl(p) == ".dll" else sorted(p.rglob("*.dll")) if isd(p) else []
            ok = []
            for dll in dlls:
                with suppress(OSError, ValueError, _serr):
                    if (compat := parse_skse_version(dll)["compatible"]) is not None: ok.append(compat)
            ap(verdicts, choice, ok)
        return [c for c, ok in verdicts if ok and all(ok)] if any(ok for _, ok in verdicts) else []
    def provides_wanted(choice):
        for node in choice.findall("files/*"):
            if (kind := node.tag.lower()) in _QT80:
                if any(cfin(_fomod_path(r).rsplit("/", 1)[-1], plugin_wanted) for r in (gstr(node, "source"), gstr(node, "destination"))): return True
                if kind == "folder":
                    with suppress(ModopsError):
                        base = safe_target(root, _fomod_path(gstr(node, "source")), source=True)
                        if isd(base) and any(_low(p) in plugin_wanted for p in base.rglob("*") if isf(p)): return True
        return False
    all_sources = {archive_member(r).split("/", 1)[0].lower() for n in doc.iter() if _ftag(n) in _QT909 and (r := _fomod_path(gs(n, "source")))}
    for src in (src for src in root.iterdir() if src.name.lower() not in all_sources and src.name.lower() != "fomod"):
        if src.name.lower() == "data": mappings.extend((c, target / c.name) for c in src.iterdir())
        elif not skip_plugin(src): ap(mappings, src, target / src.name)
    def forced(step_idx, step_name, group_name, kind, choices, usable, types):
        rank = {id(c): _FOMOD_RANK.get(types[id(c)], 2) for c in usable}
        top = [c for c in usable if veq(rank, id(c), min(rank.values()))] if usable else []
        if kind == "SelectAtLeastOne" and top and vle(rank, id(top[0]), 1): return [c for c in usable if vle(rank, id(c), 1)]
        if leq(top, 1) and (kind != "SelectAtMostOne" or vle(rank, id(top[0]), 1)): return top
        opt_group = kind == "SelectAtMostOne" and (not top or vgt(rank, id(top[0]), 1))
        if opt_group and (decide is None or not top): return []  # no author default: install nothing
        if not opt_group: _req(lge(top, 2), '{}: FOMOD_CHOICE_UNMAPPED NO_USABLE_OPTION {}/{}'.format(entry['name'], step_name, group_name))
        payload = {"phase": "S", "kind": "fomod_choice", "archive_sha256": archive_sha256 or entry.get("sha256") or hash_file(configs[0], "sha256"),
                   "step_idx": step_idx, "step": step_name, "group_name": group_name, "group_type": kind,
                   "candidates_sha256": fomod_candidates_sha256(gstr(c, "name") for c in choices),
                   "candidates": [{"name": gstr(c, "name"), "type": types[id(c)]} for c in top],
                   **({"active_mods": list(active_mods)} if active_mods else {}), **({"optional_group": True} if opt_group else {})}
        picked = None
        if decide is not None:
            names = {c["name"] for c in payload["candidates"]}
            try: picked = decide(entry, payload)
            except Exception: picked = None
            if opt_group and is_list(picked) and not picked: return []
            if (is_list(picked) and picked and leq(set(picked), len(picked))
                    and (leq(picked, 1) or kind not in _QT79)
                    and all(is_text(x) and x in names for x in picked)):
                by_name = {gstr(c, "name"): c for c in top}
                return [by_name[x] for x in picked if x in by_name]
        if picked is not False:
            if opt_group: return []
            if entry.get("added_by_owner") or entry.get("curated"): return top[:1]
        raise FomodEscalation(payload)
    queue_files(doc.find("requiredInstallFiles"))
    option_types, locks, visible_choices, empty, flat = {}, gd(inputs,
            "fomod_locks"), [], set(), lambda s: j1(s.split()).lower()  # "The Reach / Colour" also names the step "The Reach "
    for step_idx, step in enumerate(ordered(doc.find("installSteps"), "installStep")):
        if (vis := step.find("visible")) is not None and not _fomod_deps(vis, flags, active_file, installed_file): continue
        step_name = gstr(step, "name")
        for group in ordered(step.find("optionalFileGroups"), "group"):
            choices = ordered(group.find("plugins"), "plugin")
            kind = group.get("type", "SelectExactlyOne")
            group_name = gstr(group, "name")
            option_types.update((types := {id(c): option_type(c) for c in choices}))
            usable = [c for c in choices if vne(types, id(c), "NotUsable")]
            required = [c for c in usable if veq(types, id(c), "Required")]
            recommended = [c for c in usable if veq(types, id(c), "Recommended")]
            def _pref_hit(c):
                cn = flat(gstr(c, "name"))
                return any((flat(g) == flat(group_name) and flat(p) in cn) if g is not None else (flat(p) in flat('{} / {} / {}'.format(step_name,
                        group_name, gs(c, 'name')))) for g, p in prefs)
            exact_p = [c for c in usable if any(g is not None and flat(g) == flat(group_name) and flat(p) == flat(gstr(c, "name")) for g, p in prefs)]
            preferred = exact_p or [c for c in usable if _pref_hit(c)]
            if plugin_wanted: preferred += [c for c in usable if c not in preferred and provides_wanted(c)]
            locked_pick = None  # an empty lock is a real answer for SelectAtMostOne/SelectAny, never a falsy fall-through
            if (lock := locks.get('{}:{}/{}'.format(step_idx, step_name, group_name), locks.get(f"{step_name}/{group_name}",
                    locks.get(group_name)))) is not None:  # bound to the full candidate set it saw
                _req(is_dict(lock) and geq(lock, "candidates_sha256", fomod_candidates_sha256(gs(c, "name") for c in choices)),
                    '{}: FOMOD_CHOICE_UNMAPPED PRESET_STALE {}/{}'.format(entry['name'], step_name, group_name))
                raw = lock.get("choice")
                _req(is_list(raw) and all(is_text(x) for x in raw) and leq(set(raw), len(raw)),
                    '{}: FOMOD_CHOICE_UNMAPPED PRESET_INVALID {}/{}'.format(entry['name'], step_name, group_name))
                pick = set(raw)
                matched = [c for c in usable if gin(c, "name", pick)]
                if kind != "SelectAll" and lgt(matched, len(pick)) and {c.get("name") for c in matched} == pick:
                    seen_nm = set()
                    dedup = []
                    for c in matched:
                        if (nm := c.get("name")) in seen_nm: continue
                        seen_nm.add(nm)
                        cm = [x for x in matched if geq(x, "name", nm)]
                        dedup.extend([x for x in cm if x in required] or [next((x for x in cm if x in recommended), cm[0])])
                    matched = dedup
                size_ok = gt1(mkd('SelectExactlyOne SelectAtMostOne SelectAtLeastOne SelectAll',
                    leq(pick, 1), lle(pick, 1), lge(pick, 1), leq(pick, len({c.get("name") for c in usable})),
                ), kind)
                count_ok = leq(matched, len(usable)) if kind == "SelectAll" else (
                    leq(matched, len(pick)) if kind in _QT79 else lge(matched, len(pick))
                )
                _req(
                    count_ok and {c.get("name") for c in matched} == pick and all(c in matched for c in required) and size_ok,
                    '{}: FOMOD_CHOICE_UNMAPPED PRESET_INVALID {}/{}'.format(entry['name'], step_name, group_name),
                )
                locked_pick = matched
            _req(lle(required, 1) or kind not in _QT79, '{}: FOMOD_CHOICE_UNMAPPED CONTRADICTORY_REQUIRED {}/{}'.format(entry['name'], step_name, group_name))
            one_of = kind in _QT79
            if locked_pick is not None: selected = _adapt_res_choice(locked_pick, usable, texture_tier) if one_of and not required else locked_pick
            elif kind == "SelectAll": selected = usable
            elif preferred: selected = _adapt_res_choice(preferred[:1], usable, texture_tier) if one_of and not required else preferred
            elif not one_of and kind != "SelectAtLeastOne": selected = recommended
            elif required and one_of: selected = required
            elif one_of and (isa := __import__("modops_systemone")._by_isa([gs(c, "name") for c in usable])): selected = [c for c in usable if geq(c,
                    "name", isa)]
            else: selected = forced(step_idx, step_name, group_name, kind, choices, rc if one_of and (rc := runtime_compatible(usable)) else usable, types)
            visible_choices += choices
            for choice in (selected := (required or selected)[:1] if one_of else _ul(required + selected)):
                answers.append(group_name + " / " + gstr(choice, "name"))
                for flag in choice.findall("conditionFlags/flag"): flags[gstr(flag, "name")] = flag.text or ""
                queue_files(choice.find("files"))
                if _scf(gstr(choice, "name")) == "none":  # authors point "None" at a folder they never packed
                    empty.update(id(n) for n in choice.findall("files/*") if (src := _fomod_path(gs(n, "source"))) and nexi(safe_target(root, src,
                            source=True)))
    if (conditional := doc.find("conditionalFileInstalls")) is not None:
        for pat in (pat for pat in conditional.findall("patterns/pattern") if _fomod_deps(pat.find("dependencies"), flags, active_file, installed_file)): queue_files(pat.find("files"))
    for choice in visible_choices:  # an invisible step's alwaysInstall/installIfUsable files never install
        ctype = option_types[id(choice)]
        for node in (node for node in choice.findall("files/*") if cfeq(node.get("alwaysInstall", "false"),
                "true") or (ctype != "NotUsable" and cfeq(node.get("installIfUsable", "false"), "true"))): queue_files([node])
    for _, _, node in sk((r for k, r in pending.items() if k not in empty), ig(0, 1)): mappings.extend(_source_mappings([node], root, target))
    if dry: return mappings
    _copy_payloads(mappings, target)
    _req(any(isf(p) for p in target.rglob("*")), f"{entry['name']}: FOMOD yielded no files")
    if plugin_wanted and (absent := sorted(plugin_wanted - {ncf(p) for p in target.rglob("*")
            if p.is_file()})): print('[install] {}: FOMOD options did not provide {}'.format(entry['name'], jc(absent)))
    return answers
def normalized_exclusions(entry):
    _req(is_list(raw := gl(entry, "exclude_files")), "INVALID_EXCLUDE_FILES: expected a list")
    declared = {archive_member(n).casefold() for k in _QT124 for n in gseq(entry, k)}
    incompatible = {archive_member(n).casefold() for n in gseq(entry, "runtime_incompatible_dlls") if is_text(n)}
    forbidden = {".esm", ".esl", ".bsa", ".ba2", ".dll", ".pex"}
    paths = []
    seen = set()
    for item in raw:
        _req(is_text(item) and "\\" not in item, "INVALID_EXCLUDE_FILES: forward-slash relative paths only")
        try: normalized = archive_member(item)
        except ModopsError as exc: raise ModopsError("INVALID_EXCLUDE_FILES: " + str(exc)) from exc
        _req(((key := normalized.casefold()) in incompatible and key not in declared) or not (key in declared or cfin(Path(normalized).suffix,
                forbidden)), "INVALID_EXCLUDE_FILES: required or executable path " + normalized)
        _req(key not in seen, "INVALID_EXCLUDE_FILES: duplicate path " + normalized)
        seen.add(key)
        paths.append(normalized)
    return paths
def _staged_file_map(staged, err_prefix):
    files = {}
    for file in staged.rglob("*"):
        _req(not _is_link(file), f"{err_prefix}: staged payload contains a link")
        if isf(file): files[relp(file, staged).casefold()] = file
    return files
def _remove_excluded_files(staged, entry):
    if not (exclusions := normalized_exclusions(entry)): return []
    files = _staged_file_map(staged, "EXCLUDE_UNVERIFIED")
    selected = []
    for name in exclusions: print(f"[install] EXCLUDE_FILE_NOT_IN_ARCHIVE: {name} (already absent; skip)") if (path := files.get(name.casefold())) is None else selected.append(path)
    for path in selected: path.unlink()
    return exclusions
def _ci_child(folder, part): return next((c for c in folder.iterdir() if _low(c) == part.casefold()), None)
def _excluded_payload_reappeared(folder, entry):
    for relative in normalized_exclusions(entry):
        path = folder
        try:
            for part in relative.split("/"):
                if _is_link(path): return True
                if nisd(path) or (path := _ci_child(path, part)) is None:
                    path = None
                    break
            if path is not None and (exi(path) or _is_link(path)): return True
        except _E_OV as exc: return _log_ret('[install] {}: excluded path unverifiable ({}: {}); reinstalling'.format(entry['name'], type(exc).__name__,
                exc), True)
    return False
def install_transform_plan(entry):
    if ndict(spec := entry.get("install_transform")) or ng(spec, "required"): return []
    _req(is_list(rows := spec.get("file_mappings")) and rows, "INVALID_INSTALL_TRANSFORM: required transform needs file_mappings")
    pairs = []
    seen = set()
    for row in rows:
        _req(is_dict(row), "INVALID_INSTALL_TRANSFORM: mapping must be an object")
        try: source, dest = archive_member(row.get("source_path")), archive_member(row.get("destination_path"))
        except ModopsError as exc: raise ModopsError("INVALID_INSTALL_TRANSFORM: " + str(exc)) from exc
        _req(_suf(Path(dest)) not in _QT78, "INVALID_INSTALL_TRANSFORM: executable or plugin destination " + dest)
        _req(cfnin(dest, seen), "INVALID_INSTALL_TRANSFORM: duplicate destination " + dest)
        seen.add(dest.casefold())
        ap(pairs, source, dest)
    return pairs
def install_transform_digest(entry):
    pairs = install_transform_plan(entry)
    return sha256_bytes(jn(sorted(f"{s.casefold()}>{d.casefold()}" for s, d in pairs)).encode()) if pairs else None
def _find_ci_file(folder, relative):
    path = folder
    try:
        for part in relative.split("/"):
            if _is_link(path) or nisd(path) or (path := _ci_child(path, part)) is None: return
        return path if isf(path) else None
    except OSError: return
def _install_transform_wrong(folder, entry):
    for source, destination in install_transform_plan(entry):
        if _find_ci_file(folder, destination) is None: return True
        parts = source.split("/")
        if cfne(staged := next(("/".join(parts[i:]) for i, p in enumerate(parts[:-1]) if cfin(p, DATA_FOLDERS) and cfnin(p, _QT910)), source),
                destination.casefold()) and _find_ci_file(folder, staged) is not None: return True
    return False
def installed_meta(ctx, entry): return _json_dict(_mod(ctx, entry["name"], ".modops-install.json"))
def _installed_plugins(folder, entry):  # what the install of this file really put there; the row may list every option of an installer
    meta = _json_dict(folder / ".modops-install.json")
    if is_list(meta.get("plugins")) and gs_s(meta, "fileid") == gs_s(entry, "fileid"):
        if meta["plugins"] or ng(entry, "plugins") or not _no_game_payload(folder, {**entry, "plugins": []}): return meta["plugins"]
    return list(gl(entry, "plugins"))
def missing_payload(folder, entry):
    missing = []
    seen = set()
    put = _installed_plugins(folder, entry)
    normalized_exclusions(entry)
    away = lambda name: (folder / "optional" / name).is_file() or any(cf_start(q.name,
            name.casefold() + ".") and q.suffix == ".mohidden" for q in folder.iterdir())  # switched off in Mod Organizer
    for relative in [p for p in put if not away(p)] + list(gl(entry, "required_files")):
        parts = archive_member(relative).split("/")
        _req(relative not in put or leq(parts, 1), f"{entry['name']}: plugin must be at the mod root: {relative}")
        if (key := "/".join(parts).casefold()) in seen: continue
        seen.add(key)
        _req(not _is_link((current := folder)), "payload root is a link")
        for part in parts:
            if nisd(current) or (current := _ci_child(current, part)) is None:
                current = None
                break
            _req(not _is_link(current) and current.resolve().is_relative_to(folder.resolve()), "payload path contains a link or escapes its root")
        if current is None or nisf(current): missing.append(relative)
    return missing
DOC_SUFFIXES = frozenset(_CORE["doc_suffixes"])
def _no_game_payload(folder, entry):  # images/docs/scripts/meta.ini only: report only, a reinstall cannot fix it
    if entry.get("required_files") or _installed_plugins(folder, entry): return []
    game = lambda q: nsw(q.name, ".") and cfne(q.name,
            "meta.ini") and (top := q.relative_to(folder).parts[0].casefold()) not in _QT911 and (top in DATA_FOLDERS or cfnin(q.suffix, DOC_SUFFIXES))
    return [] if any(isf(q) and game(q) for q in folder.rglob("*")) else ["<no game payload>"]
def _install_memo(ctx, kind, entry, probe):  # run_go only: a sound install is not walked again until install_one or a stamp change
    if (memo := ga(ctx, "_install_memo")) is None: return probe()
    folder = _emod(ctx, entry)
    stamp = [dict(entry), *(fmns(p) if exi(p) else 0 for p in (folder, folder / ".modops-install.json", _state_path(ctx, entry["name"])))]
    if gne(memo, (kind, entry["name"]), stamp) and ((found := probe()) or found is None): return found
    memo[kind, entry["name"]] = stamp
    return False
def payload_report(ctx, entries, reinstalled=()):
    reinstalled, rows = set(reinstalled), []
    for entry in entries:
        folder = _emod(ctx, entry)
        if gt1(entry, "enabled") and isd(folder):
            row = {"name": entry["name"],
                    "status": "INCOMPLETE" if (missing := _install_memo(ctx, "payload", entry, lambda: missing_payload(folder,
                            entry) or _no_game_payload(folder,
                                    entry) or sorted(relp(p,
                                            folder) for p in (folder / 'SKSE/Plugins').glob("*.dll.disabled*") if nisf(
                                                    p.with_name(re.split(r"(?i)\.disabled", p.name)[0])))) or []) else "COMPLETE", "missing_paths": missing}
            if missing and vin(entry, "name", reinstalled): row.update(status="UNVERIFIED", reason="PAYLOAD_INCOMPLETE_AFTER_REINSTALL")
            rows.append(row)
    return rows
def print_incomplete_payload(rows):
    for row in (row for row in rows
            if row["missing_paths"]): print(f"[install] INCOMPLETE {row['name']}" + (f" ({row['reason']})" if row.get("reason")
                    else "") + f": {jc(row['missing_paths'])}")
def _notify_once(ctx, attr, name, msg):
    if (notified := ga(ctx, attr)) is None: setattr(ctx, attr, notified := set())
    if cfnin(name, notified):
        print(msg)
        notified.add(name.casefold())
    return True
def requires_install(ctx, entry, *, update=False): return update or bool(_install_memo(ctx, "install", entry, lambda: _requires_install(ctx, entry)))
def _late_file(ctx, entry):  # a file whose absence decided this install is active now
    return bool(ga(ctx, "_selected_rows")) and any(fomod_file_active(ctx, r) and nexi(_mod(ctx, entry["name"], r)) for r in gseq(installed_meta(ctx,
        entry), "fomod_absent"))
def _requires_install(ctx, entry):
    if __import__("modops_adopt").is_adopted_immutable(entry, ctx): return False
    if nisd(folder := _emod(ctx, entry)): return True
    meta = installed_meta(ctx, entry)
    sound = False
    if isf(folder / ".modops-install.json") and (_late_file(ctx, entry) or not install_rule_inputs_current(meta, install_rule_inputs(ctx.rules, entry))):
        if geq(entry, "kind", "nexus") and not {n.casefold() for n in (meta.get("archive"),
            entry.get("archive")) if is_text(n) and n} & _watch_archive_names(ctx):
            _notify_once(ctx, "_rules_pending_notified", entry["name"], f"[install] {entry['name']}: rule change pending archive")
            sound = None  # never memoized: the archive may still arrive
        else: return _notify_once(ctx, "_rules_reinstall_notified", entry["name"], f"[install] {entry['name']}: install selection rules changed; reinstalling")
    if (kind := entry.get("kind")) in REMOTE_KINDS:
        if missing_payload(folder,
                entry) or sorted(p.casefold() for p in gl(meta, "excluded")) != sorted(p.casefold() for p in normalized_exclusions(entry)): return True
        if install_transform_digest(entry) != meta.get("install_transform") or _install_transform_wrong(folder, entry): return _log_ret(f"[install] {entry['name']}: install_transform not applied; reinstalling through the CATA routing", True)
        if _excluded_payload_reappeared(folder, entry): return _notify_once(ctx, "_exclusion_reinstall_notified", entry["name"], f"[install] {entry['name']}: excluded loose asset returned; reinstalling")
        if ("reinstall" in entry and gne(meta, "reinstall", entry["reinstall"])) or (kind == "nexus" and gok(meta, "fileid") and gok(entry,
                "fileid") and str(meta["fileid"]) != str(entry["fileid"])): return True
        if kind in _QT47 and all(pins := [gcf(d, "sha256") for d in (meta, entry)]) and vne(pins, 0, pins[1]): return True
    if kind == "github" and not github_folder_intact(folder, entry): return True
    if kind in REMOTE_KINDS:
        if not gaf(ctx,
                "acquire_only") and repair_flattened_skse(folder): print(f"[install] {entry['name']}: moved root SKSE plugin files back into SKSE/Plugins")
        if flattened_install(folder): return _log_ret(f"[install] {entry['name']}: files sit outside their Data folders; reinstalling", True)
    if geq(rec := _json_dict(_state_path(ctx, entry["name"])), "status", "COMPLETE") and geq(rec, "name", entry["name"]) and gs(rec,
            "version") == gs(entry, "version"): return sound
    return True if kind == "github" and (obs := _installed_version(folder)) and obs != str(gstr(entry, "version")) else sound
def flattened_install(folder):
    try: files = [p for p in folder.iterdir() if isf(p)]
    except OSError: return False
    return nany((extl(p) == ".exe" for p in files)) and any(extl(p) in LOOSE_DATA_SUFFIXES for p in files)
def repair_flattened_skse(folder):
    try: payload = [p for p in folder.iterdir() if _low(p) not in _QF128]
    except OSError: return False
    other_exts = (LOOSE_DATA_SUFFIXES - {".dll"}) | _QT77
    if (nany((p.is_file() and extl(p) == ".dll" for p in payload))
            or any(p.is_file() and (extl(p) == ".exe" or extl(p) in other_exts) for p in payload) or any(p.is_dir() and cfin(p.name,
                    DATA_FOLDERS) for p in payload)): return False
    mkdirs(plugins := folder / 'SKSE/Plugins')
    for p in payload: os.replace(p, plugins / p.name)
    return True
def github_folder_intact(folder, entry):
    if isf(receipt := folder / ".modops-install.json"):
        if ndict(record := read_json_or(receipt)): return False
        if (expected := gcf(entry, "sha256")) and gcf(record, "sha256") != expected: return False
    return bool(ns := {ncf(p) for p in folder.rglob("*") if p.is_file() and p.name not in _QT912}) and nany((n.split(".dll.disabled",
            1)[0] + ".dll" not in ns for n in ns if ".dll.disabled" in n))
@contextlib.contextmanager
def staging_dir(parent, prefix, *, owner=False):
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
def _acl_reparse_point(path): return bool(getattr(path.lstat(), "st_file_attributes", 0) & 0x400) or path.is_symlink()
def _acl_check_tree(ctx, folder):
    mo2, folder = ctx.mo2.resolve(), Path(folder)
    _req(folder in (_mod(ctx), m2(ctx, 'overwrite')) and folder.resolve() == mo2 / folder.name and not _acl_reparse_point(folder),
            f"refusing ACL repair outside MO2 roots: {folder}")
    pending = [folder]
    while pending:
        with os.scandir(pending.pop()) as children:
            for child in children:
                _req(not _acl_reparse_point((path := Path(child.path))), f"refusing recursive ACL repair across reparse point: {path}")
                if isd_ns(child): pending.append(path)
def repair_mod_acls(ctx):
    if sys.platform != "win32": return
    mods = _mod(ctx)
    overwrite = m2(ctx, "overwrite")
    if not __import__("modops_win32").dll("shell32").IsUserAnAdmin():
        unreadable = 0
        for folder in ([p for p in mods.iterdir() if isd(p)] if isd(mods) else []) + ([overwrite] if isd(overwrite) else []):
            try:
                with os.scandir(folder) as children: next(children, None)
            except PermissionError: unreadable += 1
        if unreadable: print(f"[acl] {unreadable} folders unreadable; rerun go elevated to repair")
        return
    if exi(receipt := m2(ctx, 'modops/acl-reset.json')): return
    roots = [mods] + ([overwrite] if isd(overwrite) else [])
    try:
        for root in roots: _acl_check_tree(ctx, root)
    except (OSError, ModopsError) as exc: return _log_ret(f"[acl] warning: repair not attempted: {exc}")
    codes = {}
    for root in roots:
        try: codes[root.name] = subprocess.run(["icacls", str(root), "/reset", "/T", "/C", "/Q"], capture_output=True, text=True, errors="replace", check=False, creationflags=NO_WINDOW).returncode
        except OSError as exc: return _log_ret('[acl] warning: reset failed for {}: {}'.format(root, exc))
    if any(codes.values()): return _log_ret(f"[acl] warning: reset failed with exit codes {codes}; retry on next elevated go")
    write_json(receipt, {"schema": "modops.acl-reset.v1", "date": now(), "exit_codes": codes})
    print("[acl] reset inheritance under mods (one time)")
def apply_declared_esl_flag_clears(staged, rules, entry):
    names = gl(gmap(rules, "clear_esl_flags"), f"{entry.get('modid')}:{entry.get('fileid')}")
    _k0 = entry['name']
    _req(is_list(names) and all(is_text(n) and n == Path(n).name and cf_end(n, ".esp") and "/" not in n and "\\" not in n for n in names),
        f"{_k0}: invalid clear_esl_flags rule")
    changed = []
    for name in names:
        _req(isf(path := safe_target(staged, name, source=True)), f"{_k0}: declared ESL flag target missing: {name}")
        before = path.read_bytes()
        try: original = _plugin_header(path)["flags"]
        except _E_OVS as exc: raise ModopsError('{}: invalid TES4 for {}: {}'.format(_k0, name, exc)) from exc
        if (after_flags := original & ~0x200) != original:
            struct.pack_into("<I", (after := bytearray(before)), 8, after_flags)
            atomic_replace_bytes(path, bytes(after), make_parents=False, durable=True)
        verified = path.read_bytes()
        _req(veq(_plugin_header(path), "flags", after_flags) and verified[:8] == before[:8] and verified[12:] == before[12:],
                f"{_k0}: TES4 ESL flag verification failed for {name}")
        changed.append(mkd('plugin before_sha256 after_sha256 before_flags after_flags changed', path.name, sha256_bytes(before),
                sha256_bytes(verified), original, after_flags, bool(original & 0x200)))
    return changed
def _hidden_name(path): return next(p for n in _icnt(1) if nexi(p := path.with_name(path.name + f".{n}" * (n > 1) + ".mohidden")))
def keep_owner_choices(old, new):
    if nisd(old): return
    ini = old / "meta.ini"
    if (notes := re.findall(r"(?m)^(?:comments|notes)=.+$", ini.read_text(encoding="utf-8-sig",
            errors="replace")) if ini.is_file() else []) and nexi(new / "meta.ini"): wtext(new / "meta.ini", "[General]\n" + jn(notes) + "\n")
    for hidden in old.rglob("*.mohidden"):
        if isf(shown := new / hidden.relative_to(old).with_suffix("")): os.replace(shown, _hidden_name(shown))
def install_one(ctx, entry, archive, *, expected_sha256=None, replace=False):
    name = entry["name"]
    target = _mod(ctx, entry["name"])
    if exi(target) and not replace: return _log_ret(f"[install] existing {name}", False)
    for kind in _QT76: (ga(ctx, "_install_memo") or {}).pop((kind, name), None)
    _req(isf(archive), f"archive missing: {archive}")
    if geq(entry, "kind", "nexus"):
        _req((expected_md5 := getattr(ctx, "verified_nexus_md5", {}).get(name)), f"{name}: Nexus archive not independently identified through public MD5 metadata")
        _req(_is_hex(expected_md5, _H32, True), f"missing/invalid expected MD5 for {archive.name}")
        got_md5, digest = md5_and_sha256(archive)
        _req(got_md5.lower() == expected_md5.lower(), f"{archive.name}: MD5 mismatch")
    else: digest = sha256(archive)
    if expected_sha256:
        _req(_is_hex(expected_sha256, _H64, True), f"missing/invalid expected SHA256 for {archive.name}")
        _req(digest.lower() == expected_sha256.lower(), f"{archive.name}: SHA256 mismatch")
    with staging_dir(_mod(ctx), ".modops-stage-", owner=True) as temp:
        unpacked = temp / "unpacked"
        staged = temp / "staged"
        extract(archive, unpacked, ctx.seven_zip)
        staged.mkdir()
        absent = set()
        old = installed_meta(ctx, entry)
        known = {}
        def ask(fn, rel):  # a big patch installer is worked through once for every missing file: each question goes to the disk once
            if (key := (fn, _fomod_rel(rel).casefold())) not in known: known[key] = fn(ctx, rel)
            return known[key]
        def active(rel): return ask(fomod_file_active, rel) or bool(absent.add(rel))
        act_mods = tuple(
            e["name"] for e in getattr(ctx, "_selected_rows", ())
            if is_dict(e) and e.get("name") and e.get("profile_disabled") is not True
        )
        try:
            choices = _assemble_decided(
                unpacked, staged, ctx.rules, entry, ga(ctx, "_fomod_decider"),
                active_file=active, installed_file=lambda rel: active(rel) or ask(fomod_file_installed, rel),
                archive_sha256=digest, absent=absent,
                texture_tier=ga(ctx, "_texture_tier"), active_mods=act_mods,
            )
        except FomodEscalation as exc:  # a later mod opened a question nobody answered: the working install stays
            if not (old.get("fomod_absent") and geq(old, "sha256", digest) and install_rule_inputs_current(old, install_rule_inputs(ctx.rules, entry))): raise
            write_json(target / ".modops-install.json", {**old, "fomod_absent": []}, durable=True)
            return _log_ret('[install] {}: kept as installed; {}'.format(name, exc), True)
        excluded = _remove_excluded_files(staged, entry)
        transformed = []
        if pairs := install_transform_plan(entry):
            files = _staged_file_map(staged, "INSTALL_TRANSFORM_UNVERIFIED")
            vacated = set()
            for src_rel, dest_rel in pairs:
                parts = src_rel.split("/")
                if (found := next((files[k] for i in range(len(parts)) if (k := "/".join(parts[i:]).casefold()) in files), None)) is None:
                    _req(cfin(dest_rel, files), 'INSTALL_TRANSFORM_SOURCE_MISSING: {}: {}'.format(name, src_rel))
                    transformed.append({"destination": dest_rel, "source": None})
                else:
                    mkdirs((dest_p := staged.joinpath(*dest_rel.split("/"))).parent)
                    vacated.add(found.parent)
                    rel_src = relp(found, staged)
                    os.replace(found, dest_p)
                    files.pop(rel_src.casefold(), None)
                    files[dest_rel.casefold()] = dest_p
                    transformed.append({"destination": dest_rel, "source": rel_src})
            moved = {d.casefold() for _, d in pairs}
            for folder in filter(Path.is_dir, sorted(vacated, key=lambda p: len(p.parts), reverse=True)):
                for lo in list(folder.iterdir()):
                    rel = relp(lo, staged)
                    if isf(lo) and _suf(lo) == ".hkx" and cfnin(rel, moved):
                        lo.unlink()
                        print('[install] {}: dropped unrouted global copy {}'.format(name, rel))
                if nany(folder.iterdir()): folder.rmdir()
        esl_clears = apply_declared_esl_flag_clears(staged, ctx.rules, entry)
        if __import__("modops_saves").guard(ctx, entry, staged): return False
        if choices: print(f"  {name}: FOMOD " + "; ".join(choices))
        _req(any(isf(p) for p in staged.rglob("*")), f"{name}: empty install")
        staged_plugins = sorted(p.name for p in staged.iterdir() if isf(p) and _suf(p) in _PLUGIN_EXTS)
        staged_empty = _no_game_payload(staged, {**entry, "plugins": staged_plugins})
        _req(not staged_empty or nany((cfeq(p.parent.name,
                "fomod") for p in unpacked.rglob("ModuleConfig.xml"))) or (choices and install_rule_inputs(ctx.rules,
                        entry)), f"{name}: FOMOD_CHOICE_UNMAPPED NO_GAME_PAYLOAD")  # a rule that picked it is an answer
        _m0 = entry.get
        _req(not (_m0("plugins") and not staged_plugins and staged_empty), f"{name}: NO_GAME_PAYLOAD")
        write_json(staged / ".modops-install.json", mkd(
            'name kind modid fileid version archive sha256 fomod reinstall excluded install_transform transformed esl_flag_clears install_rule_inputs '
                'fomod_absent plugins',
            name, _m0("kind"), _m0("modid"), _m0("fileid"), _m0("version"), archive.name, digest, choices,
            _m0("reinstall"), excluded, install_transform_digest(entry), transformed, esl_clears, install_rule_inputs(ctx.rules, entry),
            sorted(absent), staged_plugins,
        ))
        keep_owner_choices(target, staged)
        flush_tree(staged)
        if not _dry(ctx): record_provenance(prov_path(ctx), "installed",
                mku(entry, 'archive sha256 md5 size_bytes', archive.name, digest, getattr(ctx, "verified_nexus_md5", {}).get(name), archive.stat().st_size))
        previous = temp / "previous"
        if exi(target): os.replace(target, previous)
        try: os.replace(staged, target)
        except BaseException:
            if exi(previous) and nexi(target): os.replace(previous, target)
            raise
    if entry.get("plugins"): entry["plugins"] = _installed_plugins(target, entry)  # the later steps of this run see it too
    for tops in (ga(ctx, k) for k in _QT75): tops is None or _top_names(target.parent, [name], tops)
    write_json(_state_path(ctx, name),
            mkd('schema status name version archive_sha256', "modops.install-state.v1", "COMPLETE", name, gs(entry, "version"), digest))
    print('[install] {}: SHA256 {}...'.format(name, digest[:12]))
    if not _dry(ctx): push(vars(ctx), "_spent", (archive, entry))
    return True
def exact_nexus_file(entry, lookup=None):
    _m0 = entry.get
    if _m0("fileid"): return entry
    rows = [r for r in (lookup or nexus_files)(vi(entry, "modid")) if isinstance(r.get("fileId"), int)]
    expected = _m0("file_version") or _m0("version")
    title = (gstr(entry, "file_name")).casefold()
    if "source" not in (labels := j1((text_of(_m0(k)) for k in _QT913)).casefold()): rows = [r for r in rows if "source" not in gcf(r, "name")]
    def rname(r): return gcf(r, "name")
    pool, want = (named := ([r for r in rows if rname(r) == title] or [r for r in rows if title in rname(r)] if title else [r for r in rows if rname(r) and rname(r) in labels])) or rows, cf(expected or "")
    if not (choices := [r for r in pool if not want or gcf(r, "version") == want]) and want: choices = [r for r in pool if (v := cf(gs(r,
            "version"))) and want.startswith(v)]
    if lne(choices, 1) and named:
        newest = max(([r for r in named if str(gstr(r, "category")).upper() not in _QT74] or named), key=lambda r: int(gnum(r, "date")))
        if lgt(choices, 1) and sum(1 for r in choices if int(gnum(r, "date")) == int(gnum(newest, "date"))) > 1: choices = []
        else:
            choices = [newest]
            print("[acquire] {}: using newest '{}' {} (catalogue version {})".format(entry['name'], newest.get('name'), newest.get('version'), expected))
    _req(leq(choices, 1),
            '{}: exact Nexus file ID unresolved ({} metadata candidates). Check https://www.nexusmods.com/skyrimspecialedition/mods/{} and '
                'set fileid in config/modlist-catalog.json'.format(entry['name'], len(choices), entry['modid']))
    resolved = {**entry, 'fileid': int(sub2(choices, 0, "fileId"))}
    print('[acquire] {}: resolved exact Nexus file #{}'.format(entry['name'], resolved['fileid']))
    return resolved
def nexus_link(e): return 'https://www.nexusmods.com/skyrimspecialedition/mods/{}?tab=files&file_id={}'.format(vi(e, 'modid'),
        vi(e, 'fileid'))  # never nmm=1: an MO2 inside the browser's job cannot start SKSE
def write_owner_click_page(ctx, entries, arrived=()):
    import modops_owner_click as owner_click
    page = owner_click.write_page_with_state(ctx, (entries := list(entries)), arrived=arrived, optional=ga(ctx, "_texture_optional"))
    if ga(ctx, "mo2") and not _dry(ctx): record_provenance(prov_path(ctx), "queued", *(e for e in entries if is_dict(e) and e.get("name")))
    return page
def go_loot(ctx, loot_sort):
    from modops_stability import LOOT_MASTERLIST_PIN, LOOT_PRELUDE_PIN, loot_remember, loot_reuse
    try: reused, state = loot_reuse(ctx)
    except _E_OVKT as exc: reused, state = None, {"reason": "receipt unusable: " + type(exc).__name__}
    if reused is not None: return record_tool(ctx, "LOOT", "CURRENT", "plugins, order, game files and pins unchanged", ret=reused)
    try: result = loot_sort(ctx)
    except (ValueError, ModopsError, OSError) as exc: result = {"status": "FALLBACK", "reason": str(exc)}
    if geq(result, "status", "PASS"):
        record_tool(ctx, "LOOT", "RAN", state["reason"])
        if "fingerprint" in state: loot_remember(ctx, state, result)
        return result
    record_tool(ctx, "LOOT", "RAN", state["reason"] + "; no PASS, no receipt")
    result = {**result, 'status': "FALLBACK"}
    result.setdefault("reason", "LOOT sort completion not verified")
    for k in _QT73: result.setdefault(k, [])
    result.setdefault("masterlist", {"commit": LOOT_MASTERLIST_PIN["commit"], "sha256": LOOT_MASTERLIST_PIN["sha256"]})
    result.setdefault("prelude", {"commit": LOOT_PRELUDE_PIN["commit"], "sha256": LOOT_PRELUDE_PIN["sha256"]})
    note = ("load order unchanged; LOOT completion unverified" if geq(result, "reason_code",
            "UNCHANGED_UNVERIFIED") else "deterministic load order kept (not LOOT-sorted)")
    _fail_tool(ctx, "loot")
    return _log_ret('[loot] FALLBACK: {}; {}'.format(result['reason'], note), result)
def require_job_breakaway():
    if os.name != "nt" or os.environ.get("MODOPS_SKIP_JOB_CHECK"): return
    k32 = __import__("modops_win32").dll("kernel32")
    in_job = ctypes.c_int(0)
    info = ctypes.create_string_buffer(144)
    k32.GetCurrentProcess.restype = ctypes.c_void_p
    if (k32.IsProcessInJob(ctypes.c_void_p(k32.GetCurrentProcess()), None, _byref(in_job)) and in_job.value and k32.QueryInformationJobObject(None, 9,
            info, 144, None)):
        _req(int.from_bytes(info.raw[16:20], "little") & 0x0800, "這個視窗會擋住 MO2 啟動遊戲（Windows job，error 5）；請改用 DragonBreak.exe 或一般的終端機執行 / This terminal blocks MO2 from launching the game (Windows job, error 5); use DragonBreak.exe or a normal terminal.")
def _browser_download_dirs(ctx):
    if env := os.environ.get("MODOPS_BROWSER_DOWNLOADS"): return [Path(env)]
    if Path(ctx.downloads).resolve().is_relative_to(Path(tempfile.gettempdir()).resolve()): return []  # a test in TEMP must never see, let alone clean, the host's folders
    out = [Path.home() / "Downloads"]
    _b0 = out.append
    lad = Path(os.environ.get("LOCALAPPDATA") or Path.home() / 'AppData/Local')
    app = Path(os.environ.get("APPDATA") or Path.home() / 'AppData/Roaming')
    with contextlib.suppress(OSError, ImportError), (wr := __import__("winreg")).OpenKey(wr.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as k: _b0(Path(os.path.expandvars(wr.QueryValueEx(k,
                    "{374DE290-123F-4565-9164-39C4925E467B}")[0])))  # KnownFolder Downloads
    _b0(Path.home() / '.ego-browser/state/downloads')
    for b in _BROWSER_DIRS:
        with suppress(OSError):
            for prof in (lad / b / "User Data").iterdir():
                with suppress(OSError):
                    if isd(prof) and (prof.name == "Default" or prof.name.startswith("Profile ")):
                        if d := text_of(g2(_json_dict(prof / "Preferences"), "download", "default_directory")):
                            _b0(Path(d))
    with suppress(OSError):
        for prefs in (app / 'Mozilla/Firefox/Profiles').glob("*/prefs.js"):
            with suppress(OSError, ValueError):
                txt = prefs.read_text(encoding="utf-8", errors="ignore")
                fl = _QR132.findall(txt)
                if fl and veq(fl, -1, "2") and (ms := _QR133.findall(txt)):
                    if d := _jl(f'"{ms[-1]}"'): _b0(Path(d))
    drives = {Path(ctx.downloads).drive, *([Path(ctx.mo2).drive] if ga(ctx, "mo2") else []), "C:", "D:", "E:"}
    return [p for p in out + [Path(d + "\\", n) for d in sorted(drives - {""}) for n in _QT72] if p.is_absolute()]
def _archive_ext(path):  # ego-browser saves an extensionless <UUID>: its magic bytes give the type
    if (s := extl(path)) or path.name.lower().endswith(PARTIAL_SUFFIXES) or path.name.startswith("."): return s if s in DOWNLOAD_SUFFIXES else ""
    head = b""
    with suppress(OSError), path.open("rb") as fh: head = fh.read(8)
    return ".7z" if head.startswith(b"7z\xbc\xaf\x27\x1c") else ".zip" if head.startswith(b"PK\x03\x04") else ".rar" if head.startswith(b"Rar!\x1a\x07") else ""
def _watch_folders(ctx, include_browser=True):
    folders = [ctx.downloads] + ([ctx.download_cache] if ga(ctx,
        "download_cache") is not None else []) + (_browser_download_dirs(ctx) if include_browser else [])
    seen = set()
    out = []
    for folder in folders:
        with suppress(OSError):
            if isd(folder) and (r := folder.resolve()) not in seen and (folder.stat(), seen.add(r)): out.append(folder)
    return out
def _nexus_watch_files(ctx, *, include_browser=True):
    for folder in _watch_folders(ctx, include_browser):
        with suppress(OSError):
            files = {_low(p): p for p in folder.iterdir()}
            yield from [
                p for n, p in files.items()
                if not n.endswith((*PARTIAL_SUFFIXES, ".aria2"))
                and nany((n + s in files for s in (*PARTIAL_SUFFIXES, ".aria2")))
            ]
def _watch_archive_names(ctx):
    key = tuple((f, fmns(f)) for f in _watch_folders(ctx))
    if (memo := ga(ctx, "_watch_names")) and veq(memo, 0, key): return memo[1]
    ctx._watch_names = (key, names := {_low(p) for p in _nexus_watch_files(ctx) if _archive_ext(p) and isf(p)})
    return names
def _in_cache(ctx, path):
    if (cache := ga(ctx, "download_cache")) is None: return False
    root = cache.resolve()
    return path.parent.resolve().is_relative_to(root) or path.resolve().is_relative_to(root)
def _verified_cache_archive(ctx, filename, expected):
    if (cache := ga(ctx, "download_cache")) is None or not expected or nisf(path := cache / archive_name(filename)): return
    try:
        check_hash(path, expected)
        return path
    except OSError: return  # locked, not a mismatch
    except ModopsError:
        row = cache_index(cache).get(path.name)
        if is_dict(row) and row.get("sha256") and not gaf(ctx, "acquire_only"): _drop_cache_row(cache, path, "SHA256 differs from cache index")
        return
def _nexus_cache_intact(path, row):
    return (isf(path) and fsz(path) == row.get("size")
            and sha256(path) == text_of(row.get("sha256")).lower()
            and md5(path) == text_of(row.get("md5")).lower())
def scheduled_provider_names(ctx, entries):
    if (cache := ga(ctx, "download_cache")) is None: return set()
    names = set()
    rows = cache_index(cache)
    for e in entries:
        with suppress(ModopsError, OSError, KeyError, TypeError, ValueError):
            if not requires_install(ctx, e): continue
            if (kind := e.get("kind")) == "nexus":
                key = (vi(e, "modid"), vi(e, "fileid"))
                if any(is_dict(r) and geq(r, "kind", "nexus") and (int(r.get("modid", -1)), int(r.get("fileid",
                    -1))) == key and _nexus_cache_intact(cache / Path(fn).name, r) for fn, r in rows.items()): names.add(cfk(e, "name"))
            elif kind in _QT71 and e.get("sha256") and _verified_cache_archive(ctx, e["archive"], e["sha256"]): names.add(cfk(e, "name"))
    return names
def cache_index(cache, write=False): return dict(as_dict((_ledger_for_write(cache / CACHE_INDEX, "archives", dict) if write else _json_dict(cache / CACHE_INDEX)).get("archives")))
def _write_cache_index(cache, rows): write_json(cache / CACHE_INDEX, {"schema": "dbw.archive-cache.v1", "archives": rows})
def _free_path(path, tag="-"): return next(p for i in _icnt() if nexi(p := path.with_name('{}{}{}{}'.format(path.stem, tag, i, path.suffix)) if i else path))
def quarantine_file(path, root, reason):
    mkdirs(folder := root / QUARANTINE_DIR)
    target = _free_path(folder / path.name)
    rows = [*_ledger_for_write(log := folder / "quarantine.json", None, list)]
    os.replace(path, target)  # after the read: a locked log moves nothing
    rows.append(mkd('file from reason time', target.name, str(path), reason, dt.datetime.now().astimezone().isoformat(timespec="seconds")))
    write_json(log, rows)
    return _log_ret('[cache] quarantined {}: {}'.format(path.name, reason), target)
def _drop_cache_row(cache, path, reason):
    try: rows, _ = cache_index(cache, write=True), quarantine_file(path, cache, reason)
    except OSError as exc: return _log_ret('[cache] WARNING: could not quarantine {}: {}'.format(path.name, type(exc).__name__))
    if rows.pop(path.name, None) is not None: _write_cache_index(cache, rows)
def stale_partials(ctx):
    pidx = provenance_index(ctx)
    own = {ctx.downloads, ga(ctx, "download_cache")}
    limit = time.time() - 86400
    out = []
    mids = {k[1] for k in pidx if veq(k, 0, _QT66)}
    for folder in _cleaned_folders(ctx):
        files = {_low(p): p for p in folder.iterdir() if isf(p) and nsym(p)}
        for name, p in files.items():
            if not name.endswith((*PARTIAL_SUFFIXES, ".aria2")) or folder not in own and not ((("archive",), (base := Path(name).stem)) in pidx or _arc_modid(Path(base)) in mids): continue
            pair = [p] + ([arc] if name.endswith(".aria2") and (arc := files.get(name[:-6])) else [])
            if all(fmtime(q) < limit for q in pair): out += pair
    return out
def stalled_downloads(ctx, names, mids):  # aria2 pairs idle for 30 minutes that this run still waits for
    def wanted(arc): return extl(arc) in DOWNLOAD_SUFFIXES and (_low(arc) in names or int(_arc_modid(arc) or 0) in mids)
    def idle(*pair): return all(isf(p) and time.time() - fmtime(p) > PARTIAL_STALE_SECONDS for p in pair)
    with contextlib.suppress(OSError): return [arc for folder in _watch_folders(ctx) for side in sorted(folder.glob("*.aria2")) if wanted(arc := side.with_suffix("")) and idle(arc, side)]
    return []
def open_click_page(page, browser=None, waits=True):
    if (opener := ga(os, "startfile")) is None or geq(os.environ, "DBW_NO_OPEN_PAGES", "1"): return False
    print(f"[acquire] opening {page}; click each file, " + ("go continues automatically" if waits else "then run go again to install them"))
    if browser:
        if (exe := Path(str(browser))).is_absolute() and extl(exe) == ".exe" and isf(exe):
            with suppress(OSError):
                subprocess.Popen([str(browser), Path(page).resolve().as_uri()], shell=False, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True, creationflags=NO_WINDOW)
                return True
        else: print(f"[acquire] WARNING: configured browser is not an existing absolute .exe path: {browser}; using the default browser")
    with suppress(OSError): opener(str(page))
    return True
def _atomic_move_archive(src, target, expected_md5):
    for delay in _QT70:
        try:
            os.replace(src, target)
            return target, True
        except OSError as exc:
            w = ga(exc, "winerror")
            if exc.errno == errno.EXDEV or w == 17 or (w in _QT134 and not delay): break
            if w not in _QT134: raise
            time.sleep(delay)
    tmp = target.with_name('.{}.{}.{}.dbw-tmp'.format(target.name, os.getpid(), uuid.uuid4().hex[:8]))
    try:
        for delay in _QT70:
            try:
                shutil.copy2(src, tmp)
                break
            except OSError as exc:
                if ga(exc, "winerror") not in _QT134 or not delay: raise
                time.sleep(delay)
        _req(md5(tmp) == expected_md5, f"{target.name}: MD5 changed during cross-drive move")
        for delay in _QT70:
            try:
                os.replace(tmp, target)
                break
            except OSError as exc:
                if ga(exc, "winerror") not in _QT134 or not delay: raise
                time.sleep(delay)
    finally:
        with suppress(OSError): unlink_ok(tmp)
    for delay in _QT69:
        try:
            src.unlink()
            break
        except FileNotFoundError: break
        except PermissionError:
            with suppress(OSError): os.chmod(src, stat.S_IWRITE)
            time.sleep(delay)
        except OSError: time.sleep(delay)
    return target, False
def resolve_nexus(ctx, entries, wait_seconds=None, excluded=(), *, on_ready=None, inventory_only=False, write_page=True, browser=False):
    _req(not (inventory_only and on_ready is not None), "acquire-only cannot accept an install callback")
    check_download_cache_paths(ctx)
    pending = {}
    for entry in entries: push(pending, (vi(entry, "modid"), vi(entry, "fileid")), entry)
    if not pending: return {}
    resolved, verified, ctx.verified_nexus_md5 = {}, {}, {}
    excluded = {cf(Path(x).resolve()) for x in excluded}
    cache = _json_dict((cache_path := ctx.downloads / ".modops-nexus-cache.json"))
    print(f"[acquire] {len(entries)} Nexus files; manual download only")
    store = ga(ctx, "download_cache")
    def record_ready(key, archive, digest):
        resolved[key], verified[key] = archive, digest
        for entry in pending[key]:
            ctx.verified_nexus_md5[entry["name"]] = digest
            if on_ready is not None: on_ready(entry, archive)
    def finish_all():
        for key, path in resolved.items(): _req(nisf(path) or md5(path) == verified[key], f"{path.name}: MD5 changed during download monitoring")
        return {entry["name"]: resolved[key] for key, rows in pending.items() for entry in rows}
    for filename, row in (cache_index(store) if store is not None else {}).items():
        if (ntext(filename) or Path(filename).name != filename or "/" in filename or "\\" in filename or ndict(row) or gne(row, "kind", "nexus")): continue
        try: key = (vi(row, "modid"), vi(row, "fileid"))
        except _E_KTV: continue
        sha_exp = raw_s.lower() if is_text(raw_s := row.get("sha256")) else ""
        md5_exp = raw_m.lower() if is_text(raw_m := row.get("md5")) else ""
        if key not in pending or key in resolved or not _is_hex(sha_exp) or not _is_hex(md5_exp, _H32):
            continue
        if nisf(path := store / filename) or cf(path.resolve()) in excluded: continue
        with suppress(OSError):
            if not _nexus_cache_intact(path, row):
                if not inventory_only: _drop_cache_row(store, path, "hash or size differs from cache index")
                continue
            record_ready(key, path, md5_exp)
    _k0 = len(pending)
    if leq(resolved, _k0):
        if write_page: write_owner_click_page(ctx, entries, resolved)
        return finish_all()
    store_rows = cache_index(store) if store is not None else {}
    known_md5 = {}
    pidx = provenance_index(ctx)
    last_error = None
    retry_at = 0.0
    last_stalled = []
    for row in [
        *(r for r in store_rows.values() if is_dict(r) and geq(r, "kind", "nexus")),
        *(r for (keys, *_), hits in pidx.items() if keys == ("md5",) for r in hits if gs_s(r, "uid").startswith("nexus:")),
        *entries,
    ]:
        if is_text(raw_d := row.get("md5")) and _is_hex(d := raw_d.lower(), _H32):
            with suppress(KeyError, TypeError, ValueError):
                push(known_md5, d, {"modId": vi(row, "modid"), "fileId": vi(row, "fileid")})
    def ledger_says(sha, key): return {(int(gnum(h, "modid")), int(gnum(h, "fileid"))) for h in gseq(pidx, (("sha256",), sha))} <= {key}
    pins = {s: [{"modId": k[0], "fileId": k[1]}] for k,
            rows in pending.items() for e in rows if leq(s := gs_s(e, "sha256").lower(), 64) and ledger_says(s, k)}  # 7% of the live pins name a sibling file
    pending_names, deadline, last_missing, opened = {gcf(e,
            "archive") for rows in pending.values() for e in rows} - {""}, (time.monotonic() + wait_seconds) if wait_seconds is not None else None, None, False
    pending_mids = {m for m, _ in pending}
    dl_root = ctx.downloads.resolve()
    host_browser = ng(os.environ, "MODOPS_BROWSER_DOWNLOADS")
    def live(k):  # a cached row whose file is unchanged on disk
        with _sup(OSError, ValueError, IndexError): return (st := Path((p := k.rsplit("|", 2))[0]).stat()).st_size == vi(p, 1) and st.st_mtime_ns == vi(p, 2)
    def save_cache():
        active = {ident for paths in archive_by_digest.values() for _, ident in paths if live(ident)}  # a moved archive leaves its old path
        keep = [k for k in cache if k not in active and live(k)]
        keep = active | set(keep[max(0, len(keep) + len(active) - 4096):])
        write_json(cache_path, {k: v for k, v in cache.items() if k in keep})
    def settle():
        nonlocal changed
        for digest, paths in archive_by_digest.items():
            for archive, identity in paths:
                if (not inventory_only and geq(cache[identity], "matches", []) and cfin(archive.name,
                        pending_names) and archive.parent.resolve() == ctx.downloads.resolve()):
                    with suppress(OSError): time.time() - fmtime(archive) > 60 and quarantine_file(archive, ctx.downloads, "MD5 unknown to Nexus")
                    continue
                keys = []
                for match in glist(cache[identity], "matches"):
                    if (key := ((int(match.get("modId", -1)), int(match.get("fileId", -1))))) in pending and key not in resolved and key not in keys: keys.append(key)
                if not keys: continue
                _req(md5(archive) == digest, f"{archive.name}: MD5 changed during download monitoring")
                if not inventory_only and archive.parent.resolve() != ctx.downloads.resolve() and not _in_cache(ctx, archive):
                    target = _free_path(ctx.downloads / (archive.stem + (archive.suffix or _archive_ext(archive))), f"-{digest[:12]}-")
                    src_key = cf(archive.resolve())
                    archive, need_verify = _atomic_move_archive(archive, target, digest)
                    excluded.add(src_key)
                    if need_verify: _req(md5(archive) == digest, f"{archive.name}: MD5 changed during download monitoring")
                    cache['{}|{}|{}'.format(archive, (ts := archive.stat()).st_size, ts.st_mtime_ns)] = {"md5": digest,
                            "matches": sub2(cache, identity, "matches")}
                for key in keys: record_ready(key, archive, digest)
                discard_spent(ctx, 25)
    asked = False  # Nexus Premium: once per run
    while llt(resolved, _k0):
        archive_by_digest = {}
        changed = False
        for path in (_nexus_watch_files(ctx, include_browser=browser) if inventory_only else _nexus_watch_files(ctx)):
            try:
                if not _archive_ext(path) or cf(path.resolve()) in excluded or nisf(path): continue
                if (host_browser and path.parent.resolve() != dl_root and not _in_cache(ctx, path)
                        and path.suffix and _low(path) not in pending_names
                        and not ({int(x) for x in _QR108.findall(path.stem)} & pending_mids)):
                    continue
                cache_row = store_rows.get(path.name) if _in_cache(ctx, path) else None
                if is_dict(cache_row) and gnin(cache_row, "kind", _QT135): continue
                if not (info := path.stat()).st_size: continue
                if (record := cache.get((identity := '{}|{}|{}'.format(path, info.st_size, info.st_mtime_ns)))) is None:
                    digest = md5(path)
                    if ((info.st_size, info.st_mtime_ns)) != ((after := path.stat()).st_size, after.st_mtime_ns): continue
                    record = cache[identity] = {"md5": digest, "matches": None}
                    changed = True
            except OSError: continue
            if record.pop("by_pin", None) or geq(record, "matches", []) and time.time() - g0(record, "checked") > 3600: record["matches"] = None
            if is_dict(cache_row) and cache_row.get("md5") and vne(cache_row, "md5", record["md5"]) and not inventory_only:
                _drop_cache_row(store, path, "MD5 differs from cache index")
                continue
            if gno(record, "matches") and vin(record, "md5", known_md5): record["matches"], changed = known_md5[record["md5"]], True
            push(archive_by_digest, record["md5"], (path, identity))
        if changed: save_cache()
        settle()  # never waits for Nexus
        if not (inventory_only or asked):
            asked = True
            for key, archive, digest in __import__("modops_nexus_api").premium_files(ctx, {k: rows[0] for k, rows in pending.items() if k not in resolved}):
                known_md5[digest] = [{"modId": key[0], "fileId": key[1]}]
                record_ready(key, archive, digest)
                discard_spent(ctx, 25)
        try:
            for i in range(0,
                    len((unknown := [d for d, paths in archive_by_digest.items() if gno(cache[sub2(paths, 0, 1)], "matches")])) * (llt(resolved,
                            _k0) and time.monotonic() >= retry_at), 12):
                try: found = nexus_hash_batch(unknown[i:i + 12])
                except ModopsError as exc:
                    import modops_nexus_api as nx  # GraphQL is rate limited: fail over to REST v1 with the MO2 key
                    if "rate limited" in cf(exc) and (sec := nx.read_credential()) is not None:
                        with sec:
                            br = nx.Breaker(cap=max(nx.MAX_KEYED_CALLS, len(unknown) + 10))
                            mc = nx.MetaCache(m2(ctx, 'modops/nexus-meta.json') if ga(ctx, "mo2") else None)
                            for d in unknown[i:]:
                                if not br.allow(): break
                                try: rows = nx.md5_search(d, secret=sec, breaker=br, cache=mc)
                                except nx.NexusApiError: break
                                for _, ident in gt(archive_by_digest, d): cache[ident], changed = {**cache[ident], "matches": rows,
                                        "checked": time.time()}, True
                    if all(gok(cache[sub2(archive_by_digest[d], 0, 1)], "matches") for d in unknown[i:]): break
                    for path, ident in (row for d in unknown[i:] * bool(pins) for row in archive_by_digest[d] if gno(cache[row[1]], "matches")):
                        if hit := pins.get(sha256(path)): cache[ident] = {**cache[ident], "matches": hit, "by_pin": True}  # asked again once Nexus answers
                    if last_error != str(exc): print(f"[acquire] WARNING: {exc}; continuing with locally verified archives")
                    ctx._acquire_retry, last_error, retry_at = True, str(exc), time.monotonic() + 60
                    break
                for digest, rows in found.items():
                    for _, ident in gseq(archive_by_digest, digest): cache[ident], changed = {**cache[ident], "matches": rows, "checked": time.time()}, True
        finally:
            if changed: save_cache()
        settle()
        if changed: save_cache()
        missing = set(pending) - set(resolved)  # no Premium: Nexus ToS section 11, the owner clicks
        if missing != last_missing:
            print('[acquire] identified {}/{} Nexus archives by MD5'.format(len(resolved), _k0))
            if write_page: write_owner_click_page(ctx, entries, resolved)
            last_missing = missing
        page = ctx.downloads / "modops-nexus-click.html"
        names = {gcf(e, "archive") for k in missing for e in pending[k]}
        if (stalled := stalled_downloads(ctx, names, {m for m, _ in missing})) != last_stalled:
            last_stalled = _log_ret('[acquire] WARNING: {} stalled download(s): {}'.format(len(stalled), jc((p.name for p in stalled))), stalled)
        if not missing: return finish_all()
        if not opened: opened = write_page and open_click_page(page, ga(ctx, "browser"), wait_seconds != 0)
        if deadline is not None and time.monotonic() >= deadline:
            if inventory_only: return {entry["name"]: resolved[key] for key, rows in pending.items() for entry in rows if key in resolved}
            raise ModopsError('waiting for {} manually clicked Nexus downloads; open {} and rerun'.format(len(missing), page))
        flush_provenance()
        time.sleep(min(5, max(0, deadline - time.monotonic())) if inventory_only and deadline is not None else 5)  # installed rows survive a kill
    return {}
@batch_provenance()
def acquire(ctx, entries, *, wait_seconds=None, force=False, on_ready=None, inventory_only=False, deferred=None):  # deferred: {name: reason}
    _req(not (inventory_only and on_ready is not None), "acquire-only cannot accept an install callback")
    check_download_cache_paths(ctx)
    mkdirs(ctx.downloads)
    ctx._selected_rows, ctx._fomod_tops, ctx._fomod_all = [*getattr(ctx, "_selected_rows", ()), *entries], None, None
    acquired, nexus, mirrors, store, mid_counts = {}, [], None, ga(ctx, "download_cache"), {}
    for row in entries:
        if geq(row, "kind", "nexus") and is_int(m := row.get("modid")) and m > 0: mid_counts[m] = g0(mid_counts, m) + 1
    cached_nx = {(vi(r, "modid"), vi(r, "fileid")) for fn,
        r in (cache_index(store) if store is not None else {}).items() if is_dict(r) and geq(r, "kind", "nexus") and isinstance(r.get("modid"),
        int) and isinstance(r.get("fileid"), int) and _nexus_cache_intact(store / Path(fn).name, r)}
    for e in entries:
        if not force and not requires_install(ctx, e): continue
        _m0 = e.get
        kind = _m0("kind")
        if kind == "nexus" and not inventory_only and g0(mid_counts, _m0("modid")) == 1 and ng(e, "patch_for") and ng(e, "optional") and (_m0("modid"),
                _m0("fileid")) not in cached_nx:
            try:
                import modops_sources as src
                mirrors = src.all_direct_mirrors() if mirrors is None else mirrors
                pref = src.resolve_preferred_source(e, mirrors=mirrors) if src._mirror_for(e, mirrors) else {}
                _k0 = pref.get
                tag = text_of(_k0("tag"))
                e_ver = str(_m0("version") or (vm.group(1) if (vm := _QR136.search(text_of(_m0("archive")))) else ""))
                if geq(pref, "source_policy",
                        src.PREFERRED) and _k0("sha256") and _k0("url") and (not e_ver or (bool(_rsearch(r"\d", tag)) and not version_newer(e_ver, tag))):
                    if (path := _verified_cache_archive(ctx, pref["archive"], pref["sha256"])) is None:
                        _req(nsym(path := ctx.downloads / archive_name(pref["archive"])), f"{path.name}: refusing symlink at download path")
                        try: held = isf(path) and check_hash(path, pref["sha256"])
                        except ModopsError: held = quarantine_file(path, path.parent, "SHA256 mismatch") and None
                        if not held: path = download_verified(pref["url"], path, pref["sha256"])
                    for k in _QT68: e.pop(k, None)
                    e.update(kind=pref["kind"], version=tag or _m0("version") or "", preferred_source=src.PREFERRED,
                        **{k: pref[k] for k in _QT302 if _k0(k)})
                    acquired[e["name"]] = path
                    print('[acquire] {}: promoted to verified global mirror ({}: {})'.format(e['name'], pref['platform'], _k0('repo') or pref['url']))
                    continue
            except (ModopsError, OSError, KeyError,
                    ValueError) as exc: print('[acquire] {}: global mirror unavailable ({}); using Nexus'.format(e['name'], type(exc).__name__))
        if kind in REMOTE_KINDS:
            try:
                if kind == "nexus" and not nexus.append(exact_nexus_file(e)): continue
                expected = _m0("sha256")
                _k1 = e["archive"]
                path = ctx.downloads / archive_name(_k1)
                pin_sha = _is_hex(expected, _H64, True)
                if (cached := _verified_cache_archive(ctx, _k1, expected)) is not None:
                    acquired[e["name"]] = cached
                    continue
                if pin_sha and isf(path) and nsym(path):
                    try:
                        check_hash(path, expected)
                        acquired[e["name"]] = path
                        continue
                    except OSError as exc: raise ModopsError(f"{path.name}: archive is locked or unreadable ({type(exc).__name__}); kept, retry later") from exc
                    except ModopsError:
                        if not inventory_only: quarantine_file(path, path.parent, "SHA256 mismatch")
                if kind == "github":
                    _req(_rfm(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", str(repo := gstr(e, "repo"))) and vnin(str(repo).split("/"), 1,
                            _QT907) and _rfm(r"[A-Za-z0-9._+-]+", str(tag := gstr(e, "tag"))), f"{e['name']}: invalid GitHub repo/tag")
                    pfx = f"https://github.com/{repo}/releases/download/"
                    if pin_sha: dl_url = u if is_text(u := _m0("url")) and cf_start(u, pfx.casefold()) else '{}{}/{}'.format(pfx,
                            _uquote(str(tag), safe=''), _uquote(path.name, safe=''))
                    else:
                        dl_url = (asset := github_asset(repo, tag, _k1))["url"]
                        expected = asset["sha256"]
                        if (cached := _verified_cache_archive(ctx, _k1, expected)) is not None:
                            acquired[e["name"]] = cached
                            continue
                else:
                    _req(expected, f"{e['name']}: direct source requires pinned SHA256")
                    dl_url = e["url"]
                acquired[e["name"]] = download_verified(dl_url, path, expected)
            except (ModopsError, OSError, KeyError) as exc:
                if (not inventory_only or kind == "nexus") if deferred is None else (isinstance(exc, PermissionError) or ga(exc,
                    "errno") == 28): raise  # 28: disk full
                if deferred is not None: deferred[e["name"]], ctx._acquire_retry = _err(exc), True
                print(f"[{'acquire-only' if inventory_only else 'acquire'}] FETCH-FAILED entry={e['name']} kind={kind} reason={type(exc).__name__}: {exc}")
        elif kind in _QT67: print('[acquire] {} entry supplied locally or generated: {}'.format(kind, e['name']))
        else: raise ModopsError(f"{e['name']}: unsupported source kind {kind}")
    try:
        if on_ready is not None and not inventory_only:
            for entry in (entry for entry in entries if vin(entry, "name", acquired)): on_ready(entry, acquired[entry["name"]])
        if not (force or inventory_only): offer_late_files(ctx, entries, show=not nexus)
        acquired.update(resolve_nexus(ctx, nexus, wait_seconds=wait_seconds, excluded=set(acquired.values()), on_ready=None if inventory_only else on_ready, inventory_only=inventory_only))
        return acquired
    finally: discard_spent(ctx)
def offer_late_files(ctx, entries, show):
    import modops_owner_click as owner_click
    rows = [{"kind": "reinstall", **{k: e.get(k) for k in _QT303}} for e in entries if geq(e, "kind", "nexus") and e.get("fileid") and _late_file(ctx,
        e) and not requires_install(ctx, e)]
    if rows == (glist(owner_click.load_state(ctx.downloads), "reinstalls")): return
    owner_click.save_optional(ctx.downloads, "reinstalls", rows)
    if show: write_owner_click_page(ctx, [])
def _is_local_rec(r): return geq(r, "kind", "local") or str(gs(r, "uid")).startswith("local:")
def record_spent(ctx, spent):
    ready = []
    rows = []
    pruning = {a.resolve() for a, _ in spent}
    for arc, known in spent:
        with suppress(OSError):
            facts = mkd('archive size_bytes sha256 md5', arc.name, fsz(arc), sha256(arc), md5(arc))
            if known and all(not _is_local_rec(r) and (r.get("modid") and r.get("fileid") or r.get("url") or r.get("repo")
                   or (geq(r, "kind", "duplicate_archive") and r.get("duplicate_of")
                       and isf(orig := arc.parent / r["duplicate_of"]) and orig.resolve() not in pruning))
                   for r in known):
                rows += [{**r, **facts} for r in known]
                ready.append(arc)
    try: record_provenance(prov_path(ctx), "archive_pruned", *rows), flush_provenance()
    except _E_OV: return []
    return ready
def discard_spent(ctx, batch=1):
    if llt(spent := getattr(ctx, "_spent", ()), batch): return
    ctx._spent, folders, rows = [], {f.resolve() for f in _cleaned_folders(ctx)}, {e["name"]: e for e in getattr(ctx, "_selected_rows", ())}
    def source(e): return (e.get("modid"), e.get("fileid")) if geq(e, "kind", "nexus") else e.get("archive")
    require_desktop_lease("prune_delete")
    checked, done = __import__("modops_nexus_api").update_cache(ctx).rows, [(a, [{**e, **installed_meta(ctx, e)}]) for a,
            e in spent if a.is_file() and a.parent.resolve() in folders and nany((requires_install(ctx, x) for x in (e,
                    *(x for x in rows.values() if source(x) == source(e)))))]
    for arc, known in done:
        if _last_copy(known, checked): print('[install] {}：這個壓縮檔沒有地方可以再下載，已保留在 {}'.format(sub2(known, 0, 'name'), arc))
    for arc in record_spent(ctx, [row for row in done if not _last_copy(row[1], checked)]): _drop_archive(arc)
def _cleaned_folders(ctx):  # deleting reaches a browser folder only from the MO2 named in the local settings: a copy, a test or another MO2 never cleans the host
    own = [f for f in (ctx.downloads, ga(ctx, "download_cache")) if f and isd(f)]
    same = _pnc(_pabs(ctx.mo2)) == _pnc(_pabs(Path(config_value("mo2_root", "MODOPS_MO2_ROOT", read_local_settings(), str(default_mo2_root())))))
    return _watch_folders(ctx) if os.environ.get("MODOPS_BROWSER_DOWNLOADS") or same else own
def _drop_archive(arc):
    with suppress(OSError):
        arc.unlink()
        unlink_ok(arc.with_name(arc.name + ".meta"))
def _file_ids(node):  # every (modid, fileid) a download list names
    if is_dict(node):
        if is_int(m := node.get("modid", node.get("nexus_modid"))) and is_int(f := node.get("fileid", node.get("file_id"))): yield m, f
        node = list(node.values())
    for child in node if is_list(node) else (): yield from _file_ids(child)
def _last_copy(rows, checked):  # no source: the owner's own archive, or gone when the last update check looked at its Nexus page or repository
    page = lambda r: any(gs_s(f, "fileId") == gs_s(r, "fileid") and gs_s(f,
            "category").upper() not in _QT914 for f in p[2] or ()) if (p := checked.get(f"update:{r.get('modid')}")) else True
    return bool(rows) and nany((page(r) if gin(r, "kind",
            _QT915) else (r.get("url") or r.get("repo")) and nv(checked.get(f"gone:{r.get('repo')}") or [0, 0, 0], 2) for r in rows))
def archive_victims(ctx, entries):
    import modops_owner_click as owner_click
    pidx = provenance_index(ctx)
    seen = _json_dict(ctx.downloads / ".modops-nexus-cache.json")
    raw = [e for e in load_json(ctx.catalogue)["entries"] if is_dict(e)] if isf(ctx.catalogue) else []
    on = {**{e["name"]: e for e in raw if gt1(e, "enabled")}, **{e["name"]: e for e in entries}}
    have = owner_click._installed_files(ctx)
    sizes = {r.get("size_bytes") for k, rows in pidx.items() if veq(k, 0, ("sha256",)) for r in rows}
    asked = {*_file_ids(owner_click.load_state(ctx.downloads))} - have
    known = {(vi(k, 1), vi(k, 2)) for k in pidx if veq(k, 0, _QT66)} | {*_file_ids(raw)}
    keep = {Path(p).resolve() for k in _QT65 if (p := os.environ.get(k))}
    victims, unknown, held, ctx._last_copies, checked = [], [], set(), 0, __import__("modops_nexus_api").update_cache(ctx).rows
    whole = lambda e: installed_meta(ctx,
            e).get("sha256") and any(p.is_file() and p.name not in _QT916 for p in (_mod(ctx, e["name"])).rglob("*")) and not requires_install(ctx, e)
    all_arcs = [p for f in _cleaned_folders(ctx) for p in sorted(f.iterdir()) if _archive_ext(p) and isf(p) and nsym(p)]
    now_t, stats, by_sz, deduped, dgm, dup_idx = time.time(), {p: p.stat() for p in all_arcs}, {}, set(), {}, {}
    def dig(p):
        if sha256 is hash_file: return _ARCHIVE_SHA_MEMO.get_or_compute(p, hash_file)
        if (h := dgm.get(p)) is None: h = dgm[p] = sha256(p)
        return h
    for p in all_arcs: push(by_sz, (p.parent, stats[p].st_size), p)
    for grp in by_sz.values():
        if llt(grp, 2): continue
        by_sha = {}
        for p in grp: push(by_sha, dig(p), p)
        for dg, dups in by_sha.items():
            if llt(dups, 2): continue
            dups.sort(key=lambda p: (
                p.resolve() not in keep, now_t - stats[p].st_mtime >= 30,
                bool(_QR142.search(p.name)), stats[p].st_mtime, len(p.name), _low(p),
            ))
            drop_d = [x for x in dups[1:] if x.resolve() not in keep and now_t - stats[x].st_mtime >= 30]
            deduped.update(drop_d)
            for x in drop_d:
                push(dup_idx, dups[0], len(victims))
                ap(victims, x, [mkd('kind name sha256 duplicate_of', "duplicate_archive", x.name, dg, dups[0].name)])
    inst_sha = {}
    inst_nm = set()
    inst_sz = set()
    for e in on.values():
        if _is_local_rec(e): continue
        _m0 = e.get
        if not ((_m0("url") or _m0("repo") or _m0("modid") and _m0("fileid")) and (ms := (mt := installed_meta(ctx, e)).get("sha256"))):
            continue
        if (_is_local_rec(mt)
                or any(gnin(e, k, _QT101) and (((mv := mt.get(k)) in _QT101 and k in _QT917) or (mv not in _QT101 and cf(mv) != cf(e[k])))
                       for k in _QT304)
                or _m0("modid") and _m0("fileid") and (gne(mt, "modid", e["modid"]) or gne(mt, "fileid", e["fileid"]))):
            continue
        push(inst_sha, ms, e)
        inst_nm.update(n.casefold() for n in (mt.get("archive"), _m0("archive")) if is_text(n) and n)
        if is_int(sz := mt.get("size_bytes")): inst_sz.add(sz)
    for arc in all_arcs:
        if arc in deduped: continue
        st = stats[arc]
        ar = [r for r in gseq(pidx, (("archive",), _low(arc))) if not _is_local_rec(r)]
        dg = dig(arc) if st.st_size in sizes or st.st_size in inst_sz or ar or _low(arc) in inst_nm else None
        rows = [r for r in (gseq(pidx, (("sha256",), dg)) if dg else ()) if not _is_local_rec(r)]
        rows = rows or [
            mkd('kind name modid fileid version', "nexus", m.get("name") or arc.name, k[0], k[1], m.get("version"))
            for m in gseq(gmap(seen, '{}|{}|{}'.format(arc, st.st_size, st.st_mtime_ns)), "matches")
            if (k := (vi(m, "modId"), vi(m, "fileId"))) in known
        ]
        if not rows and dg and dg in inst_sha and nany((r.get("sha256") and vne(r, "sha256", dg) for r in ar)):
            rows = [{k: e[k] for k in _QT_ARC_KEYS if k in e} | {"sha256": dg} for e in inst_sha[dg]]
        if not rows or arc.resolve() in keep or now_t - st.st_mtime < 30:
            unknown += [arc] if not rows and arc.parent == ctx.downloads else []
            continue
        ids = {(r["modid"], r["fileid"]) for r in rows if r.get("modid") and r.get("fileid")}
        urls = {cf(u) for r in rows if (u := r.get("url")) not in _QT101}
        repos = {cf(p) for r in rows if (p := r.get("repo")) not in _QT101}
        digest = vget(rows, 0, "sha256") or dg or dig(arc)
        users = [e for e in on.values()
                 if (e.get("modid"), e.get("fileid")) in ids or geq(e, "sha256", digest) or e in gseq(inst_sha, digest)
                 or (u := e.get("url")) not in _QT101 and cf(u) in urls
                 or (p := e.get("repo")) not in _QT101 and cf(p) in repos
                 or gin(e, "modid", {m for m, _ in ids}) and ng(e, "fileid") and geq(e, "kind", "nexus")]
        waits = (last := _last_copy(rows, checked)) or any(not whole(e) for e in users) or ids & asked or any(geq(r, "status", "queued") for r in rows) and (
            any(gin(e, "modid", {m for m, _ in ids - have}) for e in on.values()) or any(not whole(e) for e in users))
        if not waits or digest in held:
            ap(victims, arc, rows)
            for i in gseq(dup_idx, arc): victims[i] = (sub2(victims, i, 0), rows)
        else:
            held.add(digest)
            ctx._last_copies += last * st.st_size
    return victims, unknown
def _finish_backup(ctx, backup, lease, created_identity):
    if lease is None: return
    current = require_desktop_lease("backup_completion")
    if current is None or any(vne(current, k, lease[k]) for k in _QT64): raise RuntimeError("Desktop lease changed while creating a backup")
    completed = backup_completion_identity(backup)
    if any(vne(completed, k, v) for k, v in created_identity.items()): raise RuntimeError(f"Backup identity changed after creation: {backup}")
    if not hasattr(ctx, "_backup_completions"): ctx._backup_completions = {}
    ctx._backup_completions[backup.name] = {**completed, "run_id": lease["run_id"], "attempt_id": lease["attempt_id"], "product_sha256": sha256(Path(__file__)),}
def _tree_hashes(root):
    items = sorted((r, e.path) for r, e in scan_tree(root, lower=False))
    return dict(zip((r for r, _ in items), _sha256_many(p for _, p in items)))
def snapshot(ctx, mods=(), game_files=(), mod_files=(), include_profile=True):
    lease = require_desktop_lease("snapshot_start")
    stamp = now()
    target = ctx.backup / 'snapshot-{}-{}'.format(stamp, os.urandom(3).hex())
    target.mkdir(parents=True, exist_ok=False)
    created_identity, roots, records = backup_directory_identity(target) if lease is not None else None, mkd('profile ini game mods states',
        str(m2(ctx, "profiles")), str(ctx.ini), text_of(ctx.game), str(_mod(ctx)), str(m2(ctx, 'modops/states')),
    ), []
    if include_profile and (mod_list := ga(ctx,
            "catalogue")) and mod_list.resolve() != (ROOT / 'config/modlist-catalog.json').resolve(): roots["catalogue"] = str(
                    mod_list.parent)  # repo catalogue is owned by program updates
    def take(kind, rel):
        path = Path(roots[kind], rel)
        rec = mkd('root rel exists directory', kind, sl(rel), exi(path), isd(path))
        payload = target / "payload" / str(len(records))
        if isf(path):
            payload.parent.mkdir(exist_ok=True)
            shutil.copy2(path, payload)
            rec["sha256"] = sha256(payload)
        elif isd(path): rec["files"] = _tree_hashes(Path(shutil.copytree(path, payload)))
        records.append(rec)
    if include_profile: take("profile", ctx.profile)
    if "catalogue" in roots: take("catalogue", mod_list.name)
    for name in sorted({"Skyrim.ini", "SkyrimPrefs.ini"} | {p.name for p in ctx.ini.glob("*.ini")}): take("ini", name)
    for name in suniq(game_files): take("game", name)
    for name in suniq(mods):
        take("mods", simple_name(name))
        take("states", _state_path(ctx, name).name)
    root = _mod(ctx).resolve()
    for item in sorted({Path(p) for p in mod_files}):
        _req((file := item.resolve()).is_relative_to(root), "snapshot mod_files must be under MO2 mods")
        rel = relp(file, root)
        if nany((rel == n or rel.startswith(simple_name(n) + "/") for n in mods)): take("mods", rel)
    write_json(target / "manifest.json", mkd('schema created roots records', "modops.minimal-snapshot.v1", stamp, roots, records))
    _finish_backup(ctx, target, lease, created_identity)
    return _log_ret('[snapshot] {} ({} paths)'.format(target, len(records)), target)
def _carry_saves(source, target, newer=False):
    groups = {}
    for rel, e in scan_tree(source / "saves", lower=False):
        push(groups, (cf(Path(rel).with_suffix("")) if _suf(Path(rel)) in _QT63 else rel.casefold()), (rel, e))
    for items in groups.values():
        primary = next(((r, e) for r, e in items if cf_end(r, ".ess")), items[0])
        p_dst = target / "saves" / primary[0]
        if newer and exi(p_dst) and fmns(p_dst) >= primary[1].stat(follow_symlinks=False).st_mtime_ns: continue
        for rel, e in items:
            q = target / "saves" / rel
            st = e.stat(follow_symlinks=False)
            arb_p(q, rbytes(e.path))
            with suppress(OSError): os.utime(q, ns=(st.st_atime_ns, st.st_mtime_ns))
_ARCHIVE_SHA_MEMO = StatMemo(4096, copy_on_return=False)
SWAP_JOURNAL_NAME = ".modops-swap-journal.json"
def _discard_path(path):
    if isd(path): _rmtree(path)
    elif exi(path):
        os.chmod(path, 0o700)
        path.unlink()
def _undo_swap(dest, old, saves):
    if exi(old):
        if saves and exi(dest): _carry_saves(dest, old, newer=True)
        if exi(dest): _discard_path(dest)
        _retry_locked(lambda: os.replace(old, dest))
    elif exi(dest): _discard_path(dest)
def recover_swap_journal(journal_path):
    if nisf(journal_path := Path(journal_path)): return False
    data = _json_dict(journal_path)
    if gne(data, "schema", "modops.swap-journal.v1") or nlist(entries := data.get("entries")):
        unlink_ok(journal_path)
        return False
    committed = geq(data, "phase", "committed")
    leftover = False
    for row in reversed(entries):
        dest = Path(row["dest"])
        new = Path(row["new"])
        old = Path(row["old"])
        old_tmp = old.with_name(old.name + ".tmp")
        saves = gb(row, "saves")
        if committed:
            if saves and exi(old) and exi(dest): _carry_saves(old, dest, newer=True)
            for q in (old, old_tmp, new):
                with suppress(PermissionError): _discard_path(q)
                leftover |= exi(q)
            continue
        if exi(old) or (ng(row, "had_dest") and exi(dest)):
            _undo_swap(dest, old, saves)
        _discard_path(old_tmp)
        _discard_path(new)
    if not leftover: unlink_ok(journal_path)
    return True
def recover_interrupted_profile(profile):
    recover_swap_journal(profile.parent.parent / "modops" / SWAP_JOURNAL_NAME)
    if not _plain_dir(old := profile.with_name(profile.name + ".modops-old")): return False
    if exi(profile):
        _carry_saves(old, profile, newer=True)
        with suppress(PermissionError): isf(profile / "modlist.txt") and _rmtree(old)
    else: _retry_locked(lambda: os.replace(old, profile))
    return True
def _restore_in_place(source, target):
    failed = []
    wanted = {cf(r): (r, Path(e.path)) for r, e in scan_tree(source, lower=False)}
    for rel, p in wanted.values():
        dest = target / rel
        try:
            mkdirs(dest.parent)
            if not (isf(dest) and sha256(dest) == sha256(p)): _put_file(p, dest)
        except OSError: failed.append(str(dest))
    for rel, e in scan_tree(target, lower=False):
        if cf(rel) not in wanted:
            try: _retry_locked(lambda p=e.path: os.unlink(p))
            except OSError: failed.append(e.path)
    return failed
def restore(snapshot_dir, keep=None, *, catalogue=False):
    if catalogue: _req(not (skyrim_running() or modops_worldqa.mo2_running()), "restore: Skyrim or Mod Organizer 2 is running")
    _req(geq(manifest := load_json(snapshot_dir / "manifest.json"), "schema", "modops.minimal-snapshot.v1"), "not a minimal snapshot")
    items = []
    roots = manifest["roots"]
    journal_path = (Path(roots["states"]).parent if "states" in roots else Path(snapshot_dir)) / SWAP_JOURNAL_NAME
    recover_swap_journal(journal_path)
    for i, rec in enumerate(manifest["records"]):
        _req(vin(rec, "root", _QT62), "unknown snapshot root")
        dest = safe_target(Path(roots[rec["root"]]), rec["rel"])
        payload = snapshot_dir / "payload" / str(i)
        if rec["exists"]:
            _req(exi(payload), f"snapshot payload {i} missing")
            if nv(rec, "directory"): check_hash(payload, rec["sha256"])
            else:
                _req(isd(payload) and geq(rec, "files", _tree_hashes(payload)),
                     'snapshot payload {} ({}): SHA256 mismatch or no recorded file hashes; nothing restored'.format(i, rec['rel']))
        ap(items, rec, dest, payload)
    items = [i for i in items if (catalogue or vne(i[0], "root", "catalogue")) and (keep is None or not keep(*i))]
    held_ops = [
        (Path(roots["states"]).parent, load_json(dest), load_json(payload))
        for rec, dest, payload in items if veq(rec, "root", "catalogue") and rec["exists"] and isf(dest)
    ]
    def _drop_ok(p, err=OSError):
        with suppress(err): _discard_path(p)
    staged = []
    cur_new = None
    try:
        for rec, dest, payload in items:
            copy, (new, old) = shutil.copytree if rec["directory"] else shutil.copy2, (dest.with_name(dest.name + s) for s in _QT61)
            if saves := veq(rec, "root", "profile") and rec["directory"] and rec["exists"]: recover_interrupted_profile(dest)
            _discard_path(new), _discard_path(old)
            cur_new = new
            if rec["exists"]: mkdirs(dest.parent), copy(payload, new)
            if saves: _carry_saves(dest, new)
            ap(staged, rec, dest, payload, new, old, saves, exi(dest), copy)
            cur_new = None
    except BaseException:
        if cur_new is not None: _drop_ok(cur_new)
        for s in staged: _drop_ok(s[3])
        raise
    staged.sort(key=lambda s: bool(s[5]))
    j_entries = [
        mkd('root dest new old exists directory saves had_dest',
            r["root"], str(d), str(nw), str(ol), bool(r["exists"]), bool(r["directory"]), sv, hd,
        )
        for r, d, _, nw, ol, sv, hd, _ in staged
    ]
    write_j = lambda ph: staged and write_json(
        journal_path, mkd('schema snapshot phase entries', "modops.swap-journal.v1", str(snapshot_dir), ph, j_entries), durable=True,
    )
    write_j("swapping")
    swapped = []
    in_place_failed = []
    aborted = None
    for rec, dest, payload, new, old, saves, _hd, copy in staged:
        moved_old = copied_old = wrote_dest = False
        try:
            if exi(dest):
                if nv(rec, "directory") and nisd(dest): os.chmod(dest, 0o700)
                if nv(rec, "directory") and rec["exists"] and isf(dest):
                    old_tmp = old.with_name(old.name + ".tmp")
                    try:
                        shutil.copy2(dest, old_tmp)
                        os.replace(old_tmp, old)
                    except BaseException:
                        unlink_ok(old_tmp)
                        raise
                    copied_old = True
                else:
                    try:
                        _retry_locked(lambda: os.replace(dest, old))
                        moved_old = True
                    except OSError as exc:
                        if not saves or not _is_lock_error(exc): raise
                        in_place_failed += _restore_in_place(new, dest)
                        _discard_path(new)
                        continue
            if rec["exists"]:
                try: _retry_locked(lambda: os.replace(new, dest))
                except OSError as exc:
                    if moved_old or _is_lock_error(exc): raise
                    wrote_dest = True
                    copy(payload, dest)
            ap(swapped, dest, old, saves)
        except OSError as exc:
            rb_ok = True
            if moved_old or wrote_dest or (not _hd and exi(dest)):
                try: _undo_swap(dest, old, saves)
                except OSError: rb_ok = False
            elif copied_old and exi(old): _drop_ok(old)
            for d2, o2, s2 in reversed(swapped):
                try: _undo_swap(d2, o2, s2)
                except OSError: rb_ok = False
            for s in staged: _drop_ok(s[3])
            if rb_ok: unlink_ok(journal_path)
            if not _is_lock_error(exc): raise
            aborted = f"{dest}: {type(exc).__name__}"
            break
    def _lock_err(n, d): return _req(False, 'restore left {} locked path(s) unchanged; close the program that holds them and restore again: {}'.format(n, d))
    if aborted is not None: _lock_err(1, aborted)
    write_j("committed")
    for op in held_ops: hold_versions(*op)
    leftover = False
    for rec, dest, _, new, old, _, _, _ in staged:
        for q in (new, old):
            _drop_ok(q, PermissionError)
            leftover |= exi(q)
        if vin(rec, "root", _QT60) and nv(rec, "directory"):
            for sfx in (modops_worldqa.BACKUP_SUFFIX, modops_worldqa.ABSENT_SUFFIX, modops_worldqa.BACKUP_SUFFIX + ".tmp"):
                unlink_ok(Path(f"{dest}{sfx}"))
    if not leftover: unlink_ok(journal_path)
    if in_place_failed: _lock_err(len(in_place_failed), jc(in_place_failed[:5]))
    return safe_go_failure_notice('[restore] {} paths from {}'.format(len(items), snapshot_dir), len(items))
def _row_version(row): return [row.get(k) for k in _QT59]
def hold_versions(folder, undone, kept):
    old = {e["name"]: _row_version(e) for e in kept["entries"]}
    write_json(path := folder / "held-versions.json",
            {**_json_dict(path), **{e["name"]: v for e in undone["entries"] if gne(old, e["name"], v := _row_version(e))}})
def is_held(ctx, row): return geq(_json_dict(m2(ctx, 'modops/held-versions.json')), row["name"], _row_version(row))
def restore_last_good(ctx):
    _req(not (skyrim_running() or modops_worldqa.mo2_running()), "restore: Skyrim or Mod Organizer 2 is running")
    since = modops_vfs_engine.snapshots_since_good(ctx)
    def keep(rec, *_): return veq(rec, "root", "ini") or vin(rec, "root", _QT918) and nv(rec, "exists") and "/" not in rec["rel"] and nsw(rec["rel"],
            "ModOps - ")  # a new mod stays, switched off: its archive is gone
    for snap in reversed(since): restore(snap, keep, catalogue=snap == since[0])
    return since
def backup_saves(ctx):
    lease = require_desktop_lease("save_backup_start")
    (backup := ctx.backup / f"saves-{now()}-{os.urandom(3).hex()}").mkdir(parents=True, exist_ok=False)
    created_identity = backup_directory_identity(backup) if lease is not None else None
    sources = (ctx.ini / "Saves", _pf(ctx, "saves"))
    try:
        for label, folder in zip(_QT144, sources):
            if isd(folder): shutil.copytree(folder, backup / label)
        count = len(files := _tree_hashes(backup))
    except BaseException:
        _rmtree(backup)  # half a copy never counts as one
        raise
    write_json(backup / "manifest.json",
            mkd('schema count files sources', "modops.minimal-save-backup.v1", count, files, [str(p) for p in sources if p.is_dir()]))
    _finish_backup(ctx, backup, lease, created_identity)
    return _log_ret('[saves] backed up {} files to {}'.format(count, backup), backup)
class WerCloneObserved(ModopsError):
    def __init__(self, records):
        self.records = list(records)
        super().__init__("WER dump clone of the game observed (game crashed): " + _jd(self.records, ensure_ascii=True, default=str))
def _cim_timestamp(value):
    if is_num(value) and nis(value, bool): return float(value)
    if ntext(value): return
    if m := _QR145.fullmatch(value.strip()): return vi(m, 1) / 1000.0
    with suppress(ValueError, OSError, OverflowError): return dt.datetime.fromisoformat(value.strip().replace("Z", "+00:00")).timestamp()
    return
class GameLaunchBudget:
    def __init__(self):
        self.launch_attempts, self.game_pids, self._live_clones = 0, set(), set()
        self.backup, self.details_fn, self.wer_clones, self.retry = None, None, [], None
    def _wer_clone_records(self, fresh):
        try:
            if (fn := self.details_fn) is None: from modops_stability import skyrim_process_details as fn
            rows = fn(set(fresh) | set(self.game_pids))
        except Exception: return
        found = {r["ProcessId"]: r for r in (rows if is_seq(rows) else []) if is_dict(r) and is_int(r.get("ProcessId"))}
        records = []
        for pid in sorted(fresh):
            if ((row := found.get(pid)) is None or "detail" in row or nint(row.get("ParentProcessId")) or vnin(row, "ParentProcessId",
                    self.game_pids) or gnin(row, "ExecutablePath", _QT900) or gnin(row, "CommandLine", _QT900)): return
            born = _cim_timestamp(row.get("CreationDate"))
            parent_born = _cim_timestamp(g2(found, row["ParentProcessId"], "CreationDate"))
            if born is not None and parent_born is not None and born <= parent_born: return
            ap_d(records, 'pid parent creation', pid, row["ParentProcessId"], row.get("CreationDate"))
        return records
    def allow_retry(self, reason, stall=None):
        _req(self.launch_attempts == 1 and self.retry is None and not self.wer_clones and not self._live_clones, "launch retry refused")
        self.retry, self.game_pids = {"reason": reason, "stall": stall, "first_pids": sorted(self.game_pids)}, set()
    def claim(self):
        _req(not self.launch_attempts or (self.retry is not None and self.launch_attempts == 1), "single-launch budget exhausted: second SKSE launch refused")
        _req(self.backup is not None and isf(Path(self.backup, "manifest.json")), "single-launch backup receipt missing before SKSE launch")
        self.launch_attempts += 1
    def observe(self, pids):
        _req(all(is_int(pid) and pid > 0 for pid in pids), "invalid Skyrim PID in single-launch receipt")
        self._live_clones &= (seen := set(pids))
        if (fresh := seen - self.game_pids - self._live_clones) and self.game_pids and (clones := self._wer_clone_records(fresh)) is not None:
            self.wer_clones.extend(clones)
            self._live_clones |= {c["pid"] for c in clones}
            fresh = set()
        self.game_pids.update(fresh)
        if lgt(self.game_pids, 1):
            try:
                from modops_stability import skyrim_process_details
                detail = " details=" + _jd(skyrim_process_details(self.game_pids), ensure_ascii=True, default=str)
            except Exception as exc: detail = f" details=UNAVAILABLE({type(exc).__name__})"
            raise ModopsError(f"single-launch budget violated: multiple Skyrim PIDs {sorted(self.game_pids)}{detail}")
        _req(not self.game_pids or self.launch_attempts, "Skyrim observed without SKSE launch authorization")
        if self._live_clones: raise WerCloneObserved([c for c in self.wer_clones if vin(c, "pid", self._live_clones)])
    def record(self): return {"launch_attempts": self.launch_attempts, "game_pids": sorted(self.game_pids), "wer_clones": list(self.wer_clones), **({"retry": self.retry} if self.retry else {})}
def game_save_backup(ctx):
    if (budget := ga(ctx, "_go_launch_budget")) is None: return backup_saves(ctx)
    if budget.backup is None:
        _req(isf((path := Path(backup_saves(ctx))) / "manifest.json"), "game backup manifest missing; refusing SKSE launch")
        budget.backup = path
    return budget.backup
def game_launch_claim(ctx):
    try: modops_hostlock.handoff_gpu_to_skyrim(11434)
    except (modops_hostlock.ModelGuardError, OSError, ValueError) as exc: print(f"[hostlock] Ollama handoff: {exc}", flush=True)
    try: modops_hostlock.guard_game_launch()
    except modops_hostlock.HostLockError as exc: raise ModopsError(str(exc)) from None
    if (budget := ga(ctx, "_go_launch_budget")) is not None: budget.claim()
    if hasattr(ctx, "mo2"): modops_mcm.note_menus(ctx)
def game_pid_observed(ctx, pids):
    if (budget := ga(ctx, "_go_launch_budget")) is not None: budget.observe(pids)
def check_skse_sources(ctx):
    if not (archive := os.environ.get("MODOPS_SKSE_ARCHIVE")): return []
    _req(isf(p := Path(archive)), "MODOPS_SKSE_ARCHIVE not found")
    check_hash(p, gstr(os.environ, "MODOPS_SKSE_SHA256"))
    return ["skse64_loader.exe", "skse64_1_7_104.dll"]
def _root_copy(src, dst):
    if isf(dst) and fsz(dst) == fsz(src) and sha256(dst) == sha256(src): return False
    atomic_replace_bytes(dst, src.read_bytes(), durable=True)  # INV2: a killed copy never leaves a truncated DLL behind
    return True
def ensure_skse(ctx):
    archive = os.environ.get("MODOPS_SKSE_ARCHIVE")  # re-verify root copies so truncated files get repaired
    if not archive and all(isf(p := ctx.game / n) and fsz(p) for n in _QT58): return False
    _req(archive, "SKSE is missing. Download the official SKSE archive, set MODOPS_SKSE_ARCHIVE and MODOPS_SKSE_SHA256")
    check_hash((source := Path(archive)), gstr(os.environ, "MODOPS_SKSE_SHA256"))
    with staging_dir(ctx.game, ".modops-skse-") as base:
        extract(source, base, ctx.seven_zip)
        _req((loader := next(base.rglob("skse64_loader.exe"), None)), "SKSE archive has no skse64_loader.exe")
        _req((dlls := list(loader.parent.glob("skse64_*.dll"))), "SKSE archive missing its loader DLL")
        changed = sum(_root_copy(sf, ctx.game / sf.name) for sf in [loader, *dlls])
        if isd(scripts := loader.parent / 'Data/Scripts'):
            mod = _mod(ctx, "SKSE Scripts")
            for script in scripts.rglob("*.pex"):
                mkdirs((dest := mod / "Scripts" / script.relative_to(scripts)).parent)
                changed += _root_copy(script, dest)
    return _log_ret("[skse] official loader and scripts copied (snapshot covers root replacements)", True) if changed else False
def sort_mods(entries, mo2_dir=None):
    ents = list({cf(e["name"]): e for e in reversed(entries)}.values())
    by_name = {e["name"]: e for e in ents}
    # sort_mods() returns MO2 modlist.txt order: index 0 = highest VFS priority (winning late override), index -1 = base layer.
    rank = {
        e["name"]: (
            0 if (e.get("pinned") or cf_start(e["name"], "zz - ")) else 1,
            quality_vfs_rank(e["name"], e, _entry_mod_dir(mo2_dir, e) if mo2_dir else None),
            e["priority"] if is_int(e.get("priority")) else float("inf"), cf(e["name"]), e["name"],
        ) for e in ents
    }
    mods = sk(rank, rank.get)
    selected = {cf(n): n for n in mods}
    def vals(e, k): return [e.get(k)] if is_text(e.get(k)) else gseq(e, k)
    def deps(keys, before):
        out = {n: [] for n in mods}
        for e in ents:
            n = e["name"]
            out[n].extend(selected[k] for key in keys for d in vals(e, key) if (k := cf(d)) in selected and vne(selected, k, n))
            for b in (vals(e, "before") if before else ()):
                if (k := cf(b)) in selected and vne(selected, k, n): vapp(out, selected[k], n)
        return {n: sk(set(v), rank.get) for n, v in out.items()}
    mast = deps(("mast",), False)
    disk_mast = {n: [] for n in mods}
    if mo2_dir and isd(Path(mo2_dir, "mods")):
        p_win = {}
        for n in reversed(mods):  # lowest->highest VFS priority so index-0 winning override owns p_win
            if nisd(d := _entry_mod_dir(mo2_dir, by_name[n])): continue
            with suppress(OSError), os.scandir(d) as it:
                for fe in it:
                    if isf(fe) and os.path.splitext(fe.name)[1].lower() in _PLUGIN_EXTS: p_win[ncf(fe)] = (n, Path(fe.path))
        p_deps = {pk: [mk for m in plugin_masters(fp) if (mk := cf(m)) in p_win and mk != pk] for pk, (_, fp) in p_win.items()}
        p_st = {}
        for pk in p_deps:
            if pk in p_st: continue
            stk = [(pk, 0)]
            while stk:
                u, st = stk.pop()
                if st: p_st[u] = 2
                elif geq(p_st, u, 1): raise ModopsError(f"MAST dependency cycle: {u}")
                elif u not in p_st:
                    p_st[u] = 1
                    ap(stk, u, 1)
                    stk.extend((v, 0) for v in gt(p_deps, u))
        for pk, (n, _) in p_win.items():
            for mk in p_deps[pk]:
                if (ow := sub2(p_win, mk, 0)) != n and ow not in mast[n] and ow not in disk_mast[n]: vapp(disk_mast, n, ow)
        disk_mast = {n: sk(set(v), rank.get) for n, v in disk_mast.items()}
    def order(d): return sort_mod_priority(mods, d, [], sealed_rules=[], name_key=str.casefold, rank=rank)
    try: order(mast)
    except ValueError as exc: raise ModopsError(f"MAST dependency cycle: {exc}") from exc
    hard_extra = deps(_QT56, False)
    soft = deps(("after",), True)
    try: return order({n: _ul([*mast[n], *disk_mast[n], *hard_extra[n], *soft[n]]) for n in mods})
    except ValueError: pass
    kept = {n: list(mast[n]) for n in mods}
    def needs(a, b):
        seen = {a}
        todo = [a]
        while todo:
            if (x := todo.pop()) == b: return True
            todo.extend(y for y in kept[x] if y not in seen and not seen.add(y))
        return False
    for pool in (disk_mast, hard_extra, soft):
        for n in mods:
            for p in pool[n]:
                if p not in kept[n] and not needs(p, n): vapp(kept, n, p)
    return order(kept)
def plugin_masters(path):
    try: return list(_vfs_tes4(path)["masters"])
    except _E_OVS: return []
def observed_plugins(ctx, entries):
    results = {}
    for rank, e in enumerate(entries):
        if isd(d := _mod(ctx, e["name"])):
            for p in (p for p in d.iterdir() if isf(p) and extl(p) in _PLUGIN_EXTS): results[_low(p)] = (p.name, p, rank)
    if ctx.game and isd(data := ctx.game / "Data"):
        for p in (p for p in data.glob("*.es?") if extl(p) in _PLUGIN_EXTS): results.setdefault(_low(p), (p.name, p, -1))
    return results
def sort_plugins(ctx, entries, mod_order=None, previous=None):
    by_name = {cf(e["name"]): e for e in entries}
    selected = [sub2(by_name, cf(n), "name") for n in (mod_order or ()) if cf(n) in by_name]
    present = {cf(n) for n in selected}
    sorted_mod_names = selected + [n for n in sort_mods(entries, ctx.mo2) if cf(n) not in present]
    low_first = [by_name[cf(n)] for n in reversed(sorted_mod_names)]
    priority = {e["name"]: i for i, e in enumerate(low_first)}
    rows = observed_plugins(ctx, low_first)
    masters = {k: [cf(m) for m in plugin_masters(f) if cf(m) in rows] for k, (_, f, _) in rows.items()}
    previous_pos = {}
    for name in previous or (): previous_pos.setdefault(cf(name), len(previous_pos))
    master_flags = {}
    imp = {cf(n): i for i, n in enumerate(implicit_game_plugins(ctx))}
    dis = {cf(p) for e in entries for p in (gseq(e, "disabled_plugins"))}
    hoisted = hoisted_plugins([n for k, (n, _, _) in rows.items() if k not in dis], {k: {"path": f} for k, (_, f, _) in rows.items() if k not in dis}, master_flags)
    rank = {k: (0 if k in imp else 1 if k in hoisted or is_master_plugin(name, file, master_flags) else 2, imp[k] if k in imp else previous_pos.get(k,
            len(previous_pos)), priority.get(sub2(low_first, idx, "name"), idx) if idx >= 0 else -1, name.casefold()) for k, (name, file, idx) in rows.items()}
    try: return [sub2(rows, k, 0) for k in sort_plugin_order(list(rows), masters, rank=rank)]
    except ValueError as exc: raise ModopsError(f"plugin master sort failed: {exc}") from exc
def implicit_game_plugins(ctx):
    names = list(BASE_MASTERS)
    if not ctx.game or nisd(data := ctx.game / "Data") or nisf(ccc := ctx.game / "Skyrim.ccc"): return names
    installed = {_low(p): p.name for p in data.iterdir() if isf(p) and _suf(p) in _PLUGIN_EXTS}
    seen = {cf(p) for p in names}
    for line in rtext(ccc, "utf-8-sig").splitlines():
        name = line.strip()
        key = _scf(line)
        if name and nsw(name, _QT146) and key in installed and key not in seen:
            names.append(installed[key])
            seen.add(key)
    return names
def _generated_mods(ctx):
    with contextlib.suppress(OSError, ValueError, AttributeError,
            TypeError): return [e["name"] for e in gl(load_json(ctx.catalogue), "entries") if geq(e, "kind", "generated")]
    return []
def hide_stale_generator_copies(ctx):
    if _dry(ctx): return []
    mods_dir = _mod(ctx)
    enabled = conflicts.ordered_mods(ctx.profile_dir)
    keys = {cf(m) for m in enabled}
    owners = {k: v for k, v in conflicts.generator_owners(mods_dir, generated=_generated_mods(ctx)).items() if any(cf(m) in keys for m in v)}
    if not (targets := [(mod,
            child) for mod in enabled if (f := mods_dir / mod).is_dir() for child in sorted(f.iterdir()) if child.is_file() and cfin(child.suffix,
                    _PLUGIN_EXTS) and cfin(child.name, owners) and conflicts.is_foreign_generator_output(child.name, mod, owners)]): return []
    snapshot(ctx, mod_files=[c for _, c in targets])
    rows = []
    for mod, child in targets:
        os.replace(child, child.with_name(child.name + ".mohidden"))
        ap_d(rows, 'mod plugin owner', mod, child.name, ow := sorted(owners[_low(child)]))
        print('[generators] hid stale {} in {} (owner: {})'.format(child.name, mod, jc(ow)))
    _wpf(ctx, "modops-generator-hidden.json", {"schema": "modops.generator-hidden.v1", "hidden": rows})
    return rows
def hide_dead_rule_files(ctx):
    if _dry(ctx): return []
    known = gl(read_json_or(receipt := _pf(ctx, "modops-dead-rules.json"), {}), "hidden")
    hide, back = __import__("modops_loggates").dead_rule_files(ctx.mo2, ctx.profile_dir, known)
    if not hide and not back: return []
    def away(p): return p.with_name(p.name + ".mohidden")
    snapshot(ctx, mod_files=[*hide, *(h for h in map(away, [*hide, *back]) if isf(h))])
    write_json(receipt, {"schema": "modops.dead-rules.v1", "hidden": sorted({*known, *map(str, hide)} - set(map(str, back)))})
    for path in hide:
        os.replace(path, away(path))
        print('[rules] hid {} in {}: no rule names an existing form'.format(path.name, path.parent.name))
    for path in back:
        os.replace(away(path), path)
        print('[rules] {} in {} is back'.format(path.name, path.parent.name))
    return hide
def hide_excluded_local_files(ctx, entries):
    if _dry(ctx): return []
    targets = []
    for entry in (e for e in entries if is_dict(e) and geq(e, "kind", "local") and e.get("exclude_files") and gt1(e, "enabled") is not False):
        folder = _mod(ctx, entry["name"])
        for rel in normalized_exclusions(entry):
            if isf(path := folder.joinpath(*rel.split("/"))) and nsym(path):
                if isf(old := path.with_name(path.name + ".mohidden")):
                    print('[exclude] {} in {}: .mohidden already exists; snapshotted, then replaced'.format(path.name, entry['name']))
                    targets.append(old)
                targets.append(path)
    if not targets: return []
    snapshot(ctx, mod_files=targets)
    for path in (hidden := [p for p in targets if _suf(p) != ".mohidden"]):
        os.replace(path, path.with_name(path.name + ".mohidden"))
        print('[exclude] hid {} in {}'.format(path.name, path.relative_to(_mod(ctx)).parts[0]))
    return [str(p) for p in hidden]
def require_generator_ownership(ctx):
    write_json(ctx.profile_dir / "modops-generator-ownership.json", {"schema": "modops.generator-ownership.v1", "problems": (problems := conflicts.generator_ownership_problems(ctx.mo2, conflicts.ordered_mods(ctx.profile_dir), generated=_generated_mods(ctx)))})
    _req(not problems, "generator output ownership violated: " + "; ".join(problems[:8]) + (f" (+{len(problems) - 8} more)" if lgt(problems, 8) else ""))
def require_valid_load_order(ctx):
    problems = conflicts.load_order_problems(ctx.profile_dir, conflicts.plugin_paths(ctx.mo2, ctx.game, conflicts.ordered_mods(ctx.profile_dir)), implicit_game_plugins(ctx))
    _wpf(ctx, "modops-load-order.json", {"schema": "modops.load-order.v1", "valid": not problems, "problems": problems})
    _req(not problems, f"invalid load order ({len(problems)} problem(s)): " + "; ".join(problems[:6]) + (" ..." if lgt(problems, 6) else ""))
def repair_active_masters(ctx):
    if nisf(path := _pf(ctx, "plugins.txt")): return []
    lines = _lines(path)
    visible = plugin_paths(ctx.mo2, ctx.game, ordered_mods(ctx.profile_dir))
    imp_list = implicit_game_plugins(ctx)
    protected = {n.casefold() for n in BASE_MASTERS}
    listed = {_scf(l.lstrip("*")) for l in lines if _is_row(l)}
    implicit = {n.casefold() for n in imp_list} & visible.keys()
    deactivated = []
    while True:
        active_lines = [l[1:].strip() for l in lines if l.startswith("*") and l[1:].strip()]
        eff = conflicts.effective_load_order(active_lines, visible, implicit=imp_list)
        positions = {n.casefold(): i for i, n in enumerate(eff)}
        active = {n.casefold() for n in active_lines} | implicit
        found = []
        for idx, line in enumerate(lines):
            if nsw(line, "*") or (key := (name := line[1:].strip()).casefold()) in protected: continue
            bad = [] if (item := visible.get(key)) else ["plugin not visible"]
            for master in plugin_masters(item["path"]) if item else ():
                if (ref := master.casefold()) not in visible: bad.append(master + " (missing)")
                elif ref not in active: bad.append(master + " (inactive)")
                elif ref not in implicit and positions.get(ref, len(eff)) >= positions.get(key, len(eff)):
                    bad.append(master + " (loads after)")
            if bad: ap(found, idx, name, bad)
        if not found: break
        for idx, name, bad in found:
            lines[idx] = lines[idx][1:]
            deactivated.append({"plugin": name, "masters": bad})
    if deactivated:
        write_text(path, jn(lines) + "\n")
        print(f"[masters] deactivated {len(deactivated)} plugins with missing masters: " + jc((x["plugin"] for x in deactivated)))
    if (lost := ga(ctx, "_missing_master_plugins")) is None: lost = ctx._missing_master_plugins = {}
    for item in (item for item in deactivated if any(str(m).endswith(" (missing)") for m in item["masters"])): lost[cfk(item, "plugin")] = item["plugin"]
    final_active = {_scf(l[1:]) for l in lines if l.startswith("*")}
    missing_masters = [{"plugin": name, "missing": absent} for key,
            name in sorted(lost.items()) if key not in final_active and key in listed and (item := visible.get(key)) is not None and (absent := [m
                    for m in plugin_masters(item["path"]) if cfnin(m, visible)])]
    _wpf(ctx, "modops-masters.json", {"schema": "modops.masters.v1", "deactivated": deactivated, "missing_masters": missing_masters})
    return deactivated
def _separator_managed(folder): return False if not cf_end(folder.name,
        "_separator") or not _plain_dir(folder) else nsym(marker := folder / ".modops-separator") and marker.is_file() and all(
                c.name in {".modops-separator", "meta.ini"} and not _is_link(c) and c.is_file() for c in folder.iterdir())
def _configured_grass_output(ctx): return gen["output_mod"] if is_dict(gen := gd(load_json(cat), "grass_generator") if (cat := ga(ctx,
    "catalogue")) and isf(cat) else {}) and geq(gen, "output_mod", "Grass Cache") else None
def _separator_inputs(ctx, entries):
    (prospective := {cfk(e, "name"): e for e in entries}).setdefault("skse scripts", {"name": "SKSE Scripts"})
    if grass := _configured_grass_output(ctx): prospective.setdefault(grass.casefold(), {"name": grass, "kind": "generated"})
    if (cat := ga(ctx, "catalogue")) and isf(cat):
        for rule in gl(load_json(cat), "patches"):
            if is_dict(rule) and is_dict(patch := rule.get("patch", rule.get("source"))) and is_text(patch.get("name")):
                (row := dict(patch)).setdefault("kind", row.get("source"))
                prospective.setdefault(cfk(row, "name"), row)
    return prospective
def _separator_folder(ctx, place, taken, turn=1):
    while cfin((folder := mp(ctx, modops_sort.label(place, lang := getattr(ctx, "lang", "zh")) + (sub2(modops_sort.LABELS, "again",
            lang).format("" if turn == 2
                    else f" {turn - 1}") if turn > 1 else "") + "_separator")).name, taken) or os.path.lexists(
                            folder) and not _separator_managed(folder): turn += 1
    if nexi(folder):
        folder.mkdir()
        if (created := ga(ctx, "_modops_created_separators")) is not None: created.add(folder)
        try: write_text(folder / ".modops-separator", "Skyrim-ModOps separator\n")
        except BaseException:
            shutil.rmtree(folder)
            raise
    if nexi(folder / "meta.ini"):  # a QColor as Qt writes it: RGB, alpha, red, green, blue in 16 bits each
        colour = j0(('\\x{}\\x{}'.format(c, c) for c in _QR148.findall("ff" + sub2(modops_sort.LABELS["themes"], place[0], "colour"))))
        write_text(folder / "meta.ini", f"[General]\ncategory=0\ncolor=@Variant(\\0\\0\\0\\x43\\x1{colour}\\0\\0)\n")
    return folder, turn
@functools.lru_cache(1)
def _write_profile_src():
    return _QR149.search(Path(__file__).read_text("utf-8"))[0]
def _scan_cht_folder(item):
    n, folder, want_tops = item
    stale = []
    tops = []
    with suppress(OSError), os.scandir(folder) as it:
        for e in sk(it, ag('name')):
            st = e.stat(follow_symlinks=False)
            if want_tops: ap(tops, n, e.name, st.st_size, st.st_mtime_ns)
            if e.is_file(follow_symlinks=False) and _low(e).endswith(_PLUGIN_EXTS): ap(stale, n, e.name, st.st_size, st.st_mtime_ns)
            elif isd_ns(e) and _low(e) in _QT55:
                stale.extend(sk(((n, f"{e.name}/{r}", (s := se.stat(follow_symlinks=False)).st_size, s.st_mtime_ns) for r, se in scan_tree(e.path,
                        lower=False)), ig(1)))
    return stale, tops
def _cht_stale_key(ctx, available, disabled, entries, owned=()):
    items = [(n, _mod(ctx, n), True) for n in available] + [("", m2(ctx, "overwrite"), False)] + ([("(game)", ctx.game / "Data", False)] if ctx.game else [])
    rows = [list(available), sorted(disabled), sorted(gs_s(e, "name") for e in entries if entry_category(e) == "Translation"), list(owned)]
    tops = []
    for sr, tr_ in pmap(_scan_cht_folder, items):
        rows.extend(sr)
        tops.extend(tr_)
    ctx._cht_last_tops = tops
    return sha256_json(rows)
def _cht_disk_key(ctx, key, available, entries):  # across runs also: the code that ranks, entry rules, the old winners, each mod's top level
    if (tops := ga(ctx, "_cht_last_tops")) is None:
        tops = [(n, p.name, (st := p.stat()).st_size, st.st_mtime_ns) for n in available for p in sorted((_mod(ctx, n)).glob("*"))]
    ctx._cht_last_tops = None
    return sha256_json([key, tops, entries, ordered_mods(ctx.profile_dir), modops_rules.code_files(sub2(modops_rules.RULES, "cht_priority", "code")),
            _write_profile_src()])
def write_profile(ctx, entries, *, keep_plugin_order=None):
    if keep_plugin_order is None: keep_plugin_order = isf(_pf(ctx, "modops-loot-receipt.json"))
    import modops_catalog, modops_repair
    _autogen = autogen
    _ff = faceforward
    owned_fonts = modops_vfs_engine.owned_fonts
    from modops_sort import category_counts, cht_new_unsafe_winners, cht_safe_priority, group_mods, label_mods, pgpatcher_priority, repair_lowest_priority, theme, vfs_ui_map_guard
    old_rows = read_modlist_lines(ctx.profile_dir)
    def old_row_for(k): return next((l for l in old_rows if _scf(l[1:]) == k.casefold()), None)
    orig_keys = {cfk(e, "name") for e in entries}
    lod_extra = [n for n in _autogen.lod_chain_state(ctx)["present"]
                 if cfnin(n, orig_keys)
                 and (geq(_autogen.read_state(_mod(ctx, n) / ".modops-autogen.json"), "schema", "modops.lod-auto.v1")
                      or (old_row_for(n) or "").startswith("+"))]
    extra_gen = [n for n in (*_registry_outputs(ctx), *lod_extra) if cfnin(n, orig_keys)]
    entries = [*entries, *({"name": n, "kind": "generated"} for n in dict.fromkeys(extra_gen))]
    mkdirs(ctx.profile_dir)
    if nexi(settings_ini := _pf(ctx, "settings.ini")): write_text(settings_ini, "[General]\nLocalSettings=true\nLocalSaves=true\n")
    available = [n for n in sort_mods(modops_sort.with_patches_above(ctx, entries), ctx.mo2) if isd(_mod(ctx, n))]
    def has_key(k): return cfin(k, {n.casefold() for n in available})
    def ensure_mod(mod_name, *, front=False, pos=None):
        if not has_key(mod_name): available.insert(0 if front else len(available) if pos is None else pos, mod_name)
    font_mod = modops_vfs_engine.FONT_MOD
    fill_mod = tr.FILL_MOD
    ow_mod = modops_vfs_engine.OW_QUARANTINE_MOD
    if (cht := not _en(ctx)) and owned_fonts(_mod(ctx, font_mod)):
        if font_mod in available: available.remove(font_mod)
        available.append(font_mod)
    if _plain_dir(_mod(ctx, "ModOps - MCM Presets")): ensure_mod("ModOps - MCM Presets", front=True)
    if _plain_dir(_mod(ctx, "ModOps - First Run")): ensure_mod("ModOps - First Run", pos=1 if available and veq(available, 0, "ModOps - MCM Presets") else 0)
    if clean_masters_owned(_mod(ctx, CLEAN_MASTERS_MOD)): ensure_mod(CLEAN_MASTERS_MOD, front=True)
    if cht and any((_mod(ctx, SP_NAMES_MOD)).rglob("*.ini")): ensure_mod(SP_NAMES_MOD, front=True)
    for opt_mod in ("SKSE Scripts", ow_mod, _configured_grass_output(ctx), *sorted(map(str, getattr(ctx, "_go_disable", ())))):
        if opt_mod and isd(_mod(ctx, opt_mod)): ensure_mod(opt_mod)
    grass_output = _configured_grass_output(ctx)
    if (fill_owned := cht and bool((fill_receipt := _owned_receipt(_mod(ctx, fill_mod), ".modops-cht-fill.json", "modops.cht-fill-receipt.v1",
        fill_mod)) and is_list(fill_receipt.get("plugins")))): ensure_mod(fill_mod)
    if (ff_owned := _ff.owned(_mod(ctx, _ff.MOD))): ensure_mod(_ff.MOD)
    repair_name = modops_lstring.OVERLAY_MOD
    repair_enabled = True
    if cht and _lstring_overlay_owned(_mod(ctx, repair_name)):
        repair_enabled = (r := old_row_for(repair_name)) is None or r.startswith("+")
        available = [repair_name, *(n for n in available if cfne(n, repair_name.casefold()))]
    old_plugin_rows = _lines(old_plugins) if isf(old_plugins := _pf(ctx, "plugins.txt")) else []
    grass_index = next((i for i, l in enumerate(old_rows) if grass_output and _scf(l[1:]) == grass_output.casefold()), None)
    grass_enabled = grass_index is not None and old_rows[grass_index].startswith("+")
    _req(is_dict(quarantine := load_json(quarantine_path) if isf(quarantine_path := ctx.profile_dir / "modops-quarantine.json") else {}),
        "invalid startup-dialog quarantine")
    blocked = __import__("modops_sources").blocked_fn()
    forced_off = {cfk(e, "name") for e in entries if gis(e, "profile_disabled") or blocked(e) and ng(e, "save_held")} | {cf(m) for m in getattr(ctx,
            "_go_disable", ())}
    disabled = {n for n in available if cfin(n, forced_off) or cfeq(n, ow_mod.casefold())}
    _k0 = disabled.update
    _k0(n for n in lod_extra if (lr := old_row_for(n)) is not None and lr.startswith("-"))
    if lgt(extra_resources := _autogen._dyndolod_resources_folders(_mod(ctx), entries), 1):
        keep_res = _autogen._canonical_resources_folder(ctx, entries, extra_resources)
        active_res = _autogen._active_entry_names(entries)
        extra_keys = {_low(f) for f in extra_resources if f != keep_res and _low(f) not in active_res}
        _k0(n for n in available if cfin(n, extra_keys))
    if (fr := old_row_for(font_mod)) is not None and fr.startswith("-"): disabled.add(font_mod)
    if grass_output and not grass_enabled: _k0(n for n in available if cfeq(n, grass_output.casefold()))
    if not repair_enabled: disabled.add(repair_name)
    fill_name = next((n for n in available if cfeq(n, fill_mod.casefold())), None)
    if fill_owned and fill_name:
        if (flr := old_row_for(fill_mod)) is not None and flr.startswith("+"):
            available.remove(fill_name)
            available.insert(0, fill_name)
        else: disabled.add(fill_name)
    ff_name = next((n for n in available if cfeq(n, _ff.MOD.casefold())), None)
    if ff_owned and ff_name:
        if (ffr := old_row_for(_ff.MOD)) is not None and ffr.startswith("-"): disabled.add(ff_name)
        else:
            available.remove(ff_name)
            available.insert(0, ff_name)
    changed = False
    for name in (name for name in available if name in quarantine):
        cur = _autogen.quarantine_digest(mod_dir := _mod(ctx, name))
        if veq(quarantine, name, cur) or (nv(quarantine, name) and nany((isf(mod_dir / r) for r in _QT54))):
            disabled.add(name)
            if nv(quarantine, name) and cur: quarantine[name], changed = cur, True
            print(f"[quarantine] keeping {name} disabled (an earlier start named it; a new version is tried again)")
        else:
            del quarantine[name]
            changed = True
    own_rows = [r for r in modops_catalog.owner_rows(ctx, old_rows) if not has_key(r[1:].strip())]
    available = pgpatcher_priority(available)
    available, vfs_off, vfs_moves = vfs_ui_map_guard(ctx.mo2, available, disabled)
    _k0(vfs_off)
    if vfs_off or vfs_moves: print('[vfs-guard] auto-disabled {} incompatible UI/map mod(s), reordered {} reskin(s)'.format(len(vfs_off), len(vfs_moves)))
    if not _dry(ctx): _wpf(ctx, "modops-vfs-guard.json", {"schema": "modops.vfs-guard.v1", "disabled": vfs_off, "reordered": vfs_moves})
    if cht and not _dry(ctx): available = modops_sort.guard(ctx, available, disabled, snapshot=snapshot)
    kept = [*future_size_entries(ctx, load_json(ctx.catalogue)), *_kept_disabled_entries(ctx)] if isf(ctx.catalogue) else []
    by_name = {cfk(e, "name"): e for e in [*kept, *entries]}
    def row_of(n): return {**gd(by_name, n.casefold()), "name": n}
    more = [n for n in dict.fromkeys(e["name"] for e in kept) if not has_key(n) and isd(_mod(ctx, n))]
    if not _dry(ctx): label_mods(ctx.mo2, getattr(ctx, "lang", "zh"), [row_of(n) for n in [*available, *more]])  # before the key: it knows each meta.ini
    try:
        key = _cht_stale_key(ctx, available, disabled, entries, (fill_owned, fill_name, ff_owned, ff_name))
        disk = _cht_disk_key(ctx, key, available, entries)
        saved = _json_dict(cache := m2(ctx, 'modops/cht-stale-cache.json'))
        if geq(saved, "key", disk) and vne(ga(ctx, "_cht_stale_memo") or ("",), 0, key): ctx._cht_stale_memo = (key, *saved["memo"])
        if (memo := ga(ctx, "_cht_stale_memo")) and veq(memo, 0, key):
            available = list(memo[1])
            fit_rows = memo[2]
            stale = memo[3]
            unsafe = memo[4]
            _k0(memo[5])
        else:
            available, fit_rows = cht_safe_priority(ctx, available, entries, disabled)
            for owned_flag, top_mod in ((owned_flag, top_mod) for owned_flag, top_mod in ((fill_owned, fill_name), (ff_owned, ff_name)) if owned_flag and top_mod and top_mod not in disabled):
                available.remove(top_mod)
                available.insert(0, top_mod)
            stale = {}
            for _ in range(len(available) + 1):
                unsafe = cht_new_unsafe_winners(ctx, available, disabled, fit_rows)
                moved = False
                for row in unsafe:
                    wanted = gcf(row, "translation_mod")
                    if (name := next((n for n in available if cfeq(n, wanted) and n not in disabled), None)) is None: continue
                    base_key = gcf(row, "base_mod")
                    if (base := next((n for n in available if cfeq(n, base_key) and n not in disabled),
                            None)) and base != name and available.index(base) > available.index(name):
                        available.remove(name)
                        available.insert(available.index(base) + 1, name)
                        action = "below " + base
                    else:
                        disabled.add(name)
                        action = "disabled"
                    slot, slot["action"] = stale.setdefault(name, {"action": action, "plugins": []}), action
                    vapp(slot, "plugins", {"plugin": row["plugin"], "fit": row["fit"], "reasons": row["reasons"]})
                    moved = True
                if not moved: break
            for name, row in sorted(stale.items()): print('[cht] stale translation {}: {} ({})'.format(name, row['action'],
                    jc(sorted({p['plugin'] for p in row['plugins']}))))
            ctx._cht_stale_memo = (key, list(available), fit_rows, stale, unsafe, sorted(disabled))
        if gne(saved, "key", disk) and not unsafe and not _dry(ctx): write_json(cache, {"key": disk, "memo": ctx._cht_stale_memo[1:]})
        _wpf(ctx, "modops-cht-stale.json", {"schema": "modops.cht-stale.v1", "mods": stale})
    except Exception as exc: raise ModopsError(f"translation priority analysis failed: {exc}") from exc
    _req(not unsafe,
            "refusing newly winning stale or unreadable translations: " + "; ".join('{}: {} -> {} ({}: {})'.format(r['plugin'],
                    r['old_provider'] or 'absent', r['new_provider'], r['fit'], jc(r['reasons'])) for r in unsafe))
    available = repair_lowest_priority(available)
    if grass_index is not None and (grass_name := next((n for n in available if cfeq(n, grass_output.casefold())), None)):
        above = {_scf(r[1:]) for r in old_rows[:grass_index]}  # after every reorder, or lifted mods push it down each run
        available.remove(grass_name)
        available.insert(sum(cfin(n, above) for n in available), grass_name)
        available = repair_lowest_priority(available)
    hw_rep = _rpf(ctx, "modops-hardware-report.json", {}) or {}
    hw_gpu_obj = gmap(hw_rep, "gpu")
    hw_gpu = text_of(hw_gpu_obj.get("description"))
    if hw_gpu and ng(__import__("modops_hardware").hardware_policy(hw_rep), "trp_eligible"):
        _k0(
            n for n in available
            if cf_start(n, "theo's render pipeline") or isf(_mod(ctx, n, "SKSE", "Plugins", "TheosRenderPipeline.dll"))
        )
    if not _dry(ctx): modops_repair.prune(ctx.mo2, [n for n in reversed(available) if n not in disabled], profile_dir=ctx.profile_dir)
    enabled_names = {n.casefold() for n in available if n not in disabled}
    actual_entries = [e for e in entries if cfin(e["name"], enabled_names)]
    def append_actual(entry_obj):
        if nany((cfeq(e["name"], cfk(entry_obj, "name")) for e in actual_entries)): actual_entries.append(entry_obj)
    off = {p.casefold() for e in actual_entries for p in gl(e, "disabled_plugins")}
    if g2(read_json_dict(ctx.profile_dir / "modops-hardware-report.json"), "display", "hdr_active") is False: off.add("lux - hdr.esp")  # proven SDR display
    ff_keys = set()
    if ff_owned and ff_name and cfin(ff_name, enabled_names):
        append_actual({"name": ff_name, "kind": "generated"})
        ff_keys = {p.casefold() for p in _face_forward_plugins(ctx, _ff)}
    fill_keys = set()
    if fill_owned and fill_name and cfin(fill_name, enabled_names):
        append_actual({"name": fill_name, "kind": "generated"})
        fill_plugins = fill_receipt["plugins"]
        _req(all(is_text(p) and Path(p).name == p and _suf(Path(p)) in _PLUGIN_EXTS for p in fill_plugins), "invalid owned CHT fill plugin receipt")
        fill_keys = {p.casefold() for p in fill_plugins}
        by_mod = {cfk(e, "name"): e for e in actual_entries}
        for key, (plugin, path, _) in observed_plugins(ctx,
                [by_mod[n.casefold()] for n in reversed(available) if cfin(n, by_mod)]).items(): _req(key in fill_keys | ff_keys | off or nany((cfin(m,
                        fill_keys) for m in plugin_masters(path))), f"plugin depends on the last-loading CHT fill: {plugin}")
    own_on = [{"name": r[1:].strip(), "kind": "local"} for r in own_rows if veq(r, 0, "+")]
    own_plugins = {k for k, (_, _, rank) in observed_plugins(ctx, own_on).items() if rank >= 0}
    off |= own_plugins & {_scf(l) for l in old_plugin_rows if _is_row(l) and nsw(l, "*")}
    previous = [l.strip().lstrip("*").strip() for l in old_plugin_rows if _is_row(l) and (keep_plugin_order or _row_key(l) in own_plugins)]
    plugins = sort_plugins(ctx, [*actual_entries, *own_on], [*(e["name"] for e in own_on), *available], previous=previous)
    if isf(_pf(ctx, "modops-adopted.json")):
        act_p = [p for p in plugins if cf(p) not in off]
        pmap = {k: v[1] for k, v in observed_plugins(ctx, [*actual_entries, *own_on]).items()}
        sg = __import__("modops_adopt").check_plugin_slot_gate(act_p, pmap, reserve_full=0)
        _req(sg["ok"], f"adopted profile exceeds plugin slot limit: {sg['code']} (full {sg['full']}/254, light {sg['light']}/4096)")
    tail_all = fill_keys | ff_keys
    plugins = ([p for p in plugins if cfnin(p, tail_all)] + [p for p in plugins if cfin(p, fill_keys)] + [p for p in plugins if cfin(p, ff_keys)])
    if any(cfin(p, modops_lod.LOD_PLUGIN_KEYS) for p in plugins):
        is_master, _, masters_of = _lod_order_inputs(ctx, [*(n for n in reversed(available) if n not in disabled), *(e["name"] for e in own_on)])
        plugins = modops_lod.place_lod_plugins(plugins, is_master, masters_of=masters_of)
    if changed: write_json(quarantine_path, quarantine, durable=True)
    _wpf(ctx, "modops-cht-priority.json", {"schema": "modops.cht-priority.v1", "pairs": fit_rows})
    print('[cht] {} matching translation(s) promoted; {} blocked; see modops-cht-priority.json'.format(sum(veq(r, 'status',
            'promoted') for r in fit_rows), sum(veq(r, 'status', 'blocked') for r in fit_rows)))
    if missing_local := [e["name"] for e in entries if gin(e, "kind", _QT919) and vnin(e, "name",
            available)]: print(f"[sort] {len(missing_local)} owner-local mods absent")
    mods_dir = _mod(ctx)
    existing = {_low(p): p for p in mods_dir.iterdir()} if isd(mods_dir) else {}
    reserved = set(_separator_inputs(ctx, entries)) | {n.casefold() for n in available}
    shown = [*available, *more]
    themes, turns, used, lines, off_mods = {n: theme(row_of(n)) for n in shown}, Counter(), set(), [], disabled | set(more)
    rules = [(e["name"], n) for e in modops_sort.with_patches_above(ctx, entries) for k in _QT305 for n in ([e.get(k)] if is_text(e.get(k)) else (gseq(e, k)))]
    for place, names in group_mods(mods_dir, shown, off_mods, themes, rules):  # MO2 shows the lowest priority first
        folder, turns[place] = _separator_folder(ctx, place, reserved | used, turns[place] + 1)
        used.add(_low(folder))
        lines[:0] = [("-" if n in off_mods else "+") + n + "\n" for n in reversed(names)] + ["-" + folder.name + "\n"]
    modops_catalog.carry(lines, old_rows, own_rows)
    write_text(_pf(ctx, "modlist.txt"), "# Generated by Dragon Break Workshop\n" + j0(lines))
    for key, folder in ((key, folder) for key, folder in existing.items() if key not in used and key not in reserved and _separator_managed(folder)): _rmtree(folder)
    write_text(ctx.profile_dir / "plugins.txt", "# Generated by Dragon Break Workshop\n" + j0((("" if cfin(p, off) else "*") + p + "\n" for p in plugins)))
    write_text(_pf(ctx, "loadorder.txt"), j0((p + "\n" for p in plugins)))
    _wpf(ctx, ".modops-minimal-profile.json", {"schema": "modops.minimal-profile.v1", "profile": ctx.profile}, durable=True)
    modops_catalog.seal(ctx, False, own_rows)
    repair_active_masters(ctx)
    print('[sort] {} mods ({} active), {} plugins'.format(len(available), len(enabled_names), len(plugins)))
    return _log_ret(f"[sort] {len(used)} separators; catalogue categories: " + "; ".join(f"{c}: {cnt}" for c, cnt in category_counts(entries).items()), (available, plugins))
def needs_pandora(entries): return any("pandora" in e["name"].lower() for e in entries)
def _wait_tool_exit(exe_name, *, timeout=600.0, pids_fn=None, sleep=time.sleep, monotonic=time.monotonic):
    probe = pids_fn or (lambda: modops_stability._tasklist_pids((exe_name,)))
    end = monotonic() + timeout
    absent = 0
    while True:
        try: absent = 0 if probe() else absent + 1
        except (ValueError, subprocess.TimeoutExpired): absent = 0  # unreadable list: unknown, not an exit
        if absent >= 2 or monotonic() >= end: return absent >= 2  # one empty poll can be a restart gap
        sleep(1.0)
def _stat_sig(p):
    try: return ((st := p.stat()).st_size, st.st_mtime_ns, st.st_mtime) if isf(p) else None
    except OSError: return
def _log_snap(p):
    if not (s := _stat_sig(p)): return
    head = tail = b""
    with suppress(OSError):
        with p.open("rb") as fh:
            head = fh.read(min(s[0], 64))
            n = min(s[0], 192)
            fh.seek(s[0] - n)
            tail = fh.read(n)
    return s[0], s[1], head, tail
def _done_file_sig(done_file, log_paths, started_wall, pre_logs=None, pre_done=None):
    if not (df := _stat_sig(done_file)) or vle(df, 0, 0) or vlt(df, 2, started_wall - 1) or df[:2] == pre_done:
        return _QT920
    sub_sig = []
    for nm in _QT921:
        p = done_file.parent / nm if nm else done_file.parent
        with suppress(OSError):
            if isd(p):
                ap(sub_sig, nm, fmns(p))
                if nm:
                    with os.scandir(p) as it:
                        sub_sig.extend(sorted((f"{nm}/{_low(e)}", e.stat(follow_symlinks=False).st_mtime_ns)
                                              for e in it if isd_ns(e))[:32])
    log_sig = []
    log_done = False
    has_log = False
    for lp in log_paths:
        if not (ls := _stat_sig(lp)): continue
        log_sig.append(ls[:2])
        pre = og(pre_logs, lp)
        if (pre and ls[:2] == pre[:2]) or vlt(ls, 2, started_wall - 1): continue
        with suppress(OSError):
            with lp.open("rb") as fh:
                if not pre or vle(ls, 0, pre[0]): appended = False
                elif llt(pre, 4): appended = True
                else:
                    appended = fh.read(vl(pre, 2)) == pre[2]
                    if appended and pre[3]:
                        fh.seek(pre[0] - vl(pre, 3))
                        appended = fh.read(vl(pre, 3)) == pre[3]
                pos = max(pre[0] if appended else 0, ls[0] - 8192)
                fh.seek(pos)
                chunk = fh.read(ls[0] - pos)
                has_log = True
                log_done = log_done or bool(_PG_DONE_RX.search(dec_r(chunk)))
    return (df[:2], tuple(sub_sig), tuple(log_sig)), log_done, has_log
def run_mo2_generator(ctx, exe, arguments, label, done_file=None, *, timeout=None):
    timeout = (5400 if "pgpatcher" in cf(label) else 1200) if timeout is None else timeout
    if "edit" in stemcf(Path(exe)): modops_stability.prepare_xedit()
    cmd = [str(m2(ctx, "ModOrganizer.exe")), "-p", ctx.profile, "run", "--arguments", subprocess.list2cmdline(arguments), str(exe)]
    print(f"[generate] {label} via MO2 run")
    require_desktop_lease("mo2_generator_launch")
    if (real_mo2 := os.name == "nt" and isinstance(subprocess.Popen, type)): _wait_mo2_teardown(timeout=15.0)
    exe_dir = Path(exe).parent
    log_paths = ((exe_dir / 'log/PGPatcher.log', exe_dir / "PGPatcher.log", done_file.parent / "PGPatcher.log")
                 if done_file is not None else ())
    pre_logs = {lp: s for lp in log_paths if (s := _log_snap(lp))}
    pre_done = s[:2] if done_file and (s := _stat_sig(done_file)) else None
    started_wall = time.time()
    proc = subprocess.Popen(cmd, cwd=ctx.mo2)
    pstart = process_start(proc.pid) if real_mo2 and is_int(ga(proc, "pid")) else None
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
            deadline = time.monotonic() + timeout
            last = None
            stable = 0
            poll_s = 3
            while proc.poll() is None:
                if time.monotonic() > deadline:
                    terminate_tree(proc.pid, runner=subprocess.run)
                    proc.wait(timeout=60)
                    raise ModopsError(f"{label} timed out")
                sig, log_done, has_log = _done_file_sig(done_file, log_paths, started_wall, pre_logs, pre_done)
                stable = stable + 1 if sig is not None and sig == last else 0
                last = sig
                if sig is not None and ((log_done and stable >= 2) or (not has_log and stable >= 15)):
                    terminate_tree(proc.pid, runner=subprocess.run)
                    proc.wait(timeout=60)
                    return _log_ret(f"[generate] {label} finished, closed its completion dialog", None)
                time.sleep(poll_s)
            _req(not proc.returncode, f"{label} via MO2 failed: {proc.returncode}")
    finally:
        if real_mo2 and is_int(pstart): _wait_mo2_teardown(proc.pid, pstart, timeout=15.0)
def find_pgpatcher(ctx):
    found = [exe for f in sorted(_mod(ctx).glob("PGPatcher*"), reverse=True) for exe in f.rglob("PGPatcher.exe")]
    if (own := next((p for p in found if toolpins.matches("pgpatcher", p)), None)) and not pinned_override("pgpatcher"):
        return own if require_tool_dotnet("pgpatcher", own) else None
    return ensure_registry_tool(ctx, "pgpatcher") if found or os.environ.get("MODOPS_PGPATCHER_EXE") else None
def carry_pgpatcher_settings(ctx, exe):
    target = exe.parent / 'cfg/settings.json'
    saved = m2(ctx, 'modops/pgpatcher-settings.json')
    want_dir = str(_mod(ctx, "PGPatcher Output"))
    cur = read_json_or(target, None) if isf(target) else None
    if is_dict(cur): cfg = cur
    else:
        cands = sorted([p for p in _mod(ctx).glob("PGPatcher*/**/cfg/settings.json") if p != target and isf(p)] + ([saved] if isf(saved) else []),
                       key=lambda p: s[2] if (s := _stat_sig(p)) else -1.0, reverse=True)
        if (hit := next(((p, d) for p in cands if is_dict(d := read_json_or(p, None))), None)):
            cfg = hit[1]
            print(f"[generate] PGPatcher settings carried over from {hit[0]}")
        else:
            cfg = qa_table("pgpatcher_default_settings")
            print(f"[generate] PGPatcher settings seeded from clean 4K TruePBR template to {target}")
    if ndict(out_blk := cfg.get("output")): cfg["output"] = out_blk = {}
    if ndict(cur) or gne(out_blk, "dir", want_dir):
        out_blk["dir"] = want_dir
        write_json(target, cfg)
    if isf(target):
        mkdirs(saved.parent)
        shutil.copy2(target, saved)
# What EasyNPC and PGPatcher must not see: what is made after them still belongs to the list of the last run and wins over new mods.
@contextlib.contextmanager
def lod_outputs_disabled(ctx):
    modlist = _pf(ctx, "modlist.txt")
    plugins = _pf(ctx, "plugins.txt")
    saved = {p: p.read_bytes() for p in (modlist, plugins) if isf(p)}
    hidden = []
    if modlist in saved:
        out = []
        for line in saved[modlist].decode("utf-8-sig").splitlines():
            if line[:1] == "+" and LOD_OUTPUT.match(line[1:]):
                hidden.append(line[1:])
                line = "-" + line[1:]
            out.append(line)
        write_text(modlist, jn(out) + "\n")
    if hidden and plugins in saved:
        names = {_low(f) for m in hidden for f in (_mod(ctx, m)).glob("*.es[pml]")}
        write_text(plugins, jn((l[1:] if l[:1] == "*" and cfin(l[1:], names) else l for l in saved[plugins].decode("utf-8-sig").splitlines())) + "\n")
    if hidden: print("[generate] hidden meanwhile: " + jc(hidden))
    try: yield
    finally:
        for path, data in saved.items(): path.write_bytes(data)
def advise_owner_run(ctx, entries):
    for entry in entries:
        if is_dict(policy := entry.get("generation_policy")) and geq(policy, "mode", "owner-run") and isd(_mod(ctx,
            entry["name"])): print('[generate] {}: owner-run only ({}); {}'.format(entry['name'], policy.get('decision', 'kept'), gs(policy, 'regenerate')))
def run_himbo_early(ctx):
    if ctx.dry or nisf(ctx.catalogue) or nisd(ctx.profile_dir): return
    if not (is_dict(himbo := (build := gmap(load_json(ctx.catalogue),
            "build_pipeline")).get("himbo")) and himbo.get("enabled") and is_dict(build.get("bodyslide"))): return
    try: return autogen.run_himbo(ctx, build["bodyslide"], himbo, run_bodyslide=modops_build_pipeline.run_bodyslide)
    except (ValueError, OSError, subprocess.SubprocessError) as exc: return _unverified(_err(exc))
def body_receipt_fingerprints(ctx, catalogue):
    build = as_dict(as_dict(catalogue).get("build_pipeline"))
    if not (body := as_dict(build.get("bodyslide"))) or ng(body, "enabled") or ng(body, "output_mod"): return {}
    names = {".modops-bodyslide.json", body.get("receipt", ".modops-bodyslide-additions.json")}
    if is_dict(himbo := build.get("himbo")) and himbo.get("enabled"): names.add(himbo.get("receipt", ".modops-bodyslide-additions-himbo.json"))
    return {n: fp for n in sorted(names) if (fp := _json_dict(_mod(ctx, body["output_mod"], n)).get("input_fingerprint"))}
def run_autogen(ctx, entries, himbo_report=None):
    if ctx.dry or nisf(ctx.catalogue) or nisd(ctx.profile_dir): return False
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
        touched = geq(h_rep, "status", "GENERATED")
    easynpc_spec = catalogue.get("easynpc_generation")
    try:
        if is_dict(easynpc_spec) and easynpc_spec.get("enabled"):
            report["easynpc"] = {"status": "DISABLED", "reason": "smoke"} if ga(ctx, "_size_selected") == 0 else autogen.autogen_easynpc(ctx, easynpc_spec,
                hooks, snapshot=snapshot, restore=restore)
            touched = touched or (geq(report["easynpc"], "status", "CURRENT") and "evidence" in report["easynpc"]) or gb(report["easynpc"], "disabled")
    except modops_gui_run.AutogenError as exc: report["error"] = str(exc)
    except (OSError, ValueError, subprocess.SubprocessError, ModopsError) as exc: report["error"] = _err(exc)
    for name, row in report.items():
        if is_dict(row):
            _m0 = row.get
            note = _m0("reason") or _m0("note") or _m0("error")
            print('[autogen] {}: {}'.format(name, _m0('status')) + (f" ({note})" if note else ""))
        else: print('[autogen] {}: {}'.format(name, row))
    if is_dict(new_game := catalogue.get("new_game")) and new_game.get("enabled"):
        try:
            report["new_game_defaults"] = modops_newgame.apply_defaults(ctx, new_game, snapshot=snapshot, restore=restore, installed_names=autogen.enabled_mods(ctx.profile_dir))
            report["classic_mcm"] = {"status": "OK", "steps": sub2(report, "new_game_defaults", "classic")}
        except (OSError, ValueError, modops_newgame.NewGameError) as exc: report["new_game_defaults"] = _unverified(_err(exc))
    _wpf(ctx, "modops-autogen.json", report)
    return touched
def run_lod_chain(ctx, entries):
    if ctx.dry or nisf(ctx.catalogue) or nisd(ctx.profile_dir): return {"status": "SKIPPED", "reason": "dry run or no profile"}
    if not (is_dict(spec := load_json(ctx.catalogue).get("lod_generation")) and g2(spec, "automation", "enabled")): return {"status": "DISABLED"}
    try: modops_worldqa.restore_stale_overrides(ctx.profile_dir)
    except OSError as exc: print(f"[lod] WARNING: stale profile override not restored: {exc}")
    hide_stale_generator_copies(ctx)
    try: ram = modops_stability.hardware_report(ctx).get("free_ram_gb")
    except Exception: ram = None
    try:
        result = autogen.autogen_lod(ctx, spec, autogen.default_hooks(ctx), snapshot=snapshot, restore=restore, free_ram_gb=ram)
    except (modops_gui_run.AutogenError, OSError, ValueError, subprocess.SubprocessError, ModopsError) as exc:
        result = {"status": "FAILED", "error": _err(exc)}
    chain = autogen.lod_chain_state(ctx)
    if geq(result, "status", "CURRENT") and chain["complete"]:
        if result.get("tools"): autogen.unquarantine_outputs(ctx, chain["present"])
        installed = {gcf(r, "mod") for r in (gmap(result,
            "tools")).values() if is_dict(r) and r.get("mod") and (ng(r, "reused") or r.get("was_disabled")) and gne(r, "status", "KEPT")}
        if fresh := [r for r in (ga(ctx, "_autogen_fresh") or []) if geq(r, "kind", "lod") and gcf(r, "mod") in installed]:
            autogen.write_pending_lod(ctx, fresh)
            result["pending"] = [r["mod"] for r in fresh]
    elif disabled := autogen.disable_partial_lod_chain(ctx):
        result["partial_chain_disabled"] = disabled
        if geq(result, "status", "CURRENT"): result.update(status="PARTIAL_DISABLED", reason="LOD_CHAIN_INCOMPLETE")
        try:
            plugin_gate(ctx, fix=True)
            repair_active_masters(ctx)
        except Exception as exc: print("[lod] WARNING: plugin gate after LOD rewrite failed: " + type(exc).__name__)
    _wpf(ctx, "modops-lod-run.json", result)
    note = result.get("reason") or result.get("error")
    return _log_ret(f"[lod] {result.get('status')}" + (f" ({note})" if note else ""), result)
def lod_guard(ctx):
    _req(not (skyrim_running() or modops_worldqa.mo2_running()), "[lod] close Skyrim and MO2 first: the LOD run rewrites the profile")
def lod_exit_code(result): return 0 if gin(result, "status", _QT21) else 1
def run_lod_command(ctx):
    lod_guard(ctx)
    with _translate_profile_lock(ctx) as free:
        _req(free, "[lod] another go is running for profile " + ctx.profile)
        return run_lod_chain(ctx, read_catalogue(ctx))
def go_e5_report(ctx):
    if ctx.dry or nisf(ctx.catalogue) or nisd(ctx.profile_dir) or getattr(ctx, "_size_selected", ga(ctx, "size")) == 0: return
    if ndict(body := build.get("bodyslide") if is_dict(build := gmap(load_json(ctx.catalogue), "build_pipeline")) else None): return
    try:
        report = modops_build_pipeline.e5_report(ctx, body, himbo=build.get("himbo"), merge_status=ga(ctx, "_bodyslide_status"))
    except Exception as exc: report = {"schema": "modops.e5-build-winners.v1", "status": "UNVERIFIED", "error": _err(exc)}
    _wpf(ctx, "modops-e5.json", report)
    print(f"[e5] {report['status']}: see modops-e5.json")
    _req(vne(report, "status", "FAIL"), "E5 build winners FAIL; see modops-e5.json")
    return report
def go_mcm_verify(ctx, presets, applied=None):
    try: report = modops_mcm.verify_applied(ctx, presets)
    except Exception as exc: return _log_ret('[mcm] verify UNVERIFIED: {}: {}'.format(type(exc).__name__, exc), {"status": "UNVERIFIED", "error": _err(exc)})
    if geq(report, "differences", ["no applicable preset to verify"]): report = {**report, 'reader_mismatch': wrote} if (wrote := [pid for pid,
        row in (gmap(applied or {}, "presets")).items() if is_dict(row) and geq(row, "outcome", "APPLIED")]) else {**report, 'status': "UNVERIFIED"}
    if _rep(ctx) is not None: ctx._go_report["mcm_verify"] = report.get("status")
    _wpf(ctx, "modops-mcm-verify.json", report)
    print('[mcm] verify {}: {} difference(s)'.format(report.get('status'), len(gl(report, 'differences'))))
    _req(gne(report, "status", "FAIL"),
            "[mcm] applied settings differ from the presets; see modops-mcm-verify.json: " + _jdumps(gl(report, "differences")[:3], default=str))
    return report
def go_readback(ctx):
    report = modops_stability.readback(ctx, load_json(ROOT / 'config/mcm-presets.json'))
    audit_path = _pf(ctx, modops_mcm.AUDIT_FILE)
    try: rt = modops_mcm.verify_runtime_settings(ctx)
    except Exception as exc:
        rt = {"status": "UNVERIFIED", "differences": [], "error": _err(exc)}
        for k, fn in (("undecided_menus", modops_mcm.undecided_menus), ("key_problems", modops_mcm.key_problems)):
            if (val := modops_stability._try(lambda f=fn: f(ctx), None)) is not None: rt[k] = val
    if veq(rt, "status", "FAIL"):
        report["status"] = "FAIL"
        report["differences"].extend(rt["differences"])
    report["runtime_settings"] = rt
    _wpf(ctx, "modops-readback.json", report)
    write_json(audit_path, rt)
    return _log_ret('[readback] {}: {} difference(s)'.format(report['status'], vl(report, 'differences')), report)
def _tune_with_runtime(ctx, **kw):
    res = modops_stability.tune(ctx, **kw)
    res["runtime_settings"] = modops_mcm.apply_runtime_settings(ctx, dry_run=gb(kw, "dry_run"))
    return res
def _optimize_lines(res):
    if "steps" in res and "os" not in res and "audit" not in res: return ['[optimize] restore {}: {}'.format(r['name'], r['status']) for r in res["steps"]]
    osr, game = (res["os"], res["game"]) if "os" in res else (res, None)
    checks = (osr.get("audit") or osr)["checks"]
    lines = [f"[optimize] OS/GPU {(osr.get('audit') or osr)['summary']}"] + ([f"[optimize] elevation {osr['elevation']}"] if osr.get("elevation")
            else []) + ['[optimize] change {}: {} -> {}'.format(n, c.get('current'), c.get('recommended')) for n,
                    c in checks.items() if geq(c, "status", "CHANGE")]
    lines += ([f"[optimize] backup {osr['backup']}"] if osr.get("backup") else []) + [f"[optimize] {st['name']}: {sub2(st, 'result', 'status')}"
        for st in gseq(osr,
        "steps") if "result" in st]
    return lines + (['[optimize] in-game: {}, {} setting(s) {}'.format(game.get('status') or 'APPLIED',
            len(game.get('pending') or game.get('changes') or ()), 'pending' if 'pending' in game else 'changed')] if game is not None else [])
def _run_optimize(args, ctx):
    import modops_elevate as el, modops_hardware as hw, modops_stability as st
    def _elev_err(code, data, audit=None):
        st_name = "NEEDS_ELEVATION" if code == 22 else "FAILED"
        det = data.get("status", "ELEVATION_FAILED")
        if args.restore_os: return {"schema": "modops.os-optimize-restore.v1", "backup": str(args.restore_os), "steps": [{"name": "elevation", "status": st_name, "detail": det}]}
        return mkd('schema dry_run steps audit',
            "modops.os-optimize-apply.v1", False, [{"name": "elevation", "result": {"status": st_name, "detail": det}}],
            audit or {"checks": {}, "summary": {}},
        ) if args.apply else {**(audit or {"schema": "modops.os-optimize.v1", "checks": {},
            "summary": {}}), "elevation": det}
    def _save_res(obj):
        if args.result_file:
            rf = Path(args.result_file).absolute()
            _req(nany((_is_link(x) for x in (rf, *rf.parents))), "refusing symlink result file")
            _req(el.verify_safe_result_path(rf) if callable(ga(el, "verify_safe_result_path")) else True, "refusing unsafe result file")
            wtext(rf, _jd(obj, ensure_ascii=False, indent=1) + "\n")
        return obj
    want_el = not args.no_elevate and not el.is_admin()
    if args.restore_os:
        if want_el and el.can_elevate():
            need_el = hw.restore_needs_elevation(args.restore_os)
            if args.elevate or need_el:
                code, res = el.elevate_os_optimize("restore", profile=ctx.profile, mo2=ctx.mo2, game_root=ctx.game, catalog=ctx.catalogue, restore_path=args.restore_os)
                os_res = res if geq(res, "schema", "modops.os-optimize-restore.v1") else _elev_err(code, res)
            else: os_res = hw.restore_os_optimization(args.restore_os)
        else: os_res = hw.restore_os_optimization(args.restore_os)
        return _save_res(os_res)
    if args.apply:
        _req(isd(ctx.profile_dir), "MO2 profile does not exist")
        require_owned_profile(ctx)
        if want_el and el.can_elevate():
            pre = hw.audit_os_optimization(ctx, include_mpo=args.include_mpo)
            if args.elevate or hw.os_needs_elevation(pre, include_mpo=args.include_mpo):
                code, res = el.elevate_os_optimize("apply", profile=ctx.profile, mo2=ctx.mo2, game_root=ctx.game, catalog=ctx.catalogue, include_mpo=args.include_mpo)
                os_res = res if geq(res, "schema", "modops.os-optimize-apply.v1") else _elev_err(code, res, pre)
                if args.fix_autohdr and gne(g2(pre, "checks", "auto_hdr", {}), "status", "OPTIMAL"): push(os_res, "steps",
                        {"name": "auto_hdr", "result": {"status": "SKIPPED_ELEVATED", "detail": "HKCU; rerun with --no-elevate --fix-autohdr"}})
            else: os_res = hw.apply_os_optimization(ctx, dry_run=False, include_mpo=args.include_mpo, backup_dir=ctx.profile_dir, fix_autohdr=args.fix_autohdr)
        else: os_res = hw.apply_os_optimization(ctx, dry_run=False, include_mpo=args.include_mpo, backup_dir=ctx.profile_dir, fix_autohdr=args.fix_autohdr)
        _save_res(os_res)
        return os_res if args.os_only else {"os": os_res, "game": _tune_with_runtime(ctx)}
    if want_el and args.elevate and el.can_elevate():
        code, res = el.elevate_os_optimize("audit", profile=ctx.profile, mo2=ctx.mo2, game_root=ctx.game, catalog=ctx.catalogue, include_mpo=args.include_mpo)
        os_res = res if geq(res, "schema", "modops.os-optimize.v1") else _elev_err(code, res, hw.audit_os_optimization(ctx, include_mpo=args.include_mpo))
    else: os_res = hw.audit_os_optimization(ctx, include_mpo=args.include_mpo)
    _save_res(os_res)
    return os_res if args.os_only else {"os": os_res, "game": st.optimize_game_audit(ctx)}
def run_health_command(args):
    import modops_audit
    with contextlib.redirect_stdout(sys.stderr) if args.json else contextlib.nullcontext():  # keep --json stdout parseable
        res = modops_audit.run_doctor(Context(args)) if args.command == "doctor" else _run_optimize(args, Context(args))
    osr = res.get("os") or res
    rc = int(args.command == "optimize" and (gb(osr, "elevation") or any(gin(s.get("result") or s, "status", _QT53) for s in gseq(osr, "steps"))))
    return _log_ret(_jd(res, ensure_ascii=False, indent=1, default=str),
        rc) if args.json else _log_ret(jn(modops_audit.doctor_lines(res) if args.command == "doctor" else _optimize_lines(res)), rc)
def go_c1(ctx):
    import modops_c1
    cfg = modops_c1.load_config()
    probe_fg = modops_stability._try(lambda: modops_stability.tune(ctx, dry_run=True, preset=modops_c1._with_fg(sub2(cfg, "presets", 0), 1)), {})
    fg_cap = gb(probe_fg, "frame_generation") and ng(probe_fg, "trp")  # TRP owns DLSS-G; pre-present C1 FPS cannot prove TRP swapchain gain
    idle = lambda: modops_stability._try(lambda: modops_stability.await_helpers_exit(("SkyrimSE.exe",), timeout_s=120.0), None, ValueError)  # noqa: E731 (still alive: the launch reports SKYRIM_ALREADY_RUNNING)
    save_c1 = lambda data: write_json(_pf(ctx, "modops-c1.json"), {
        **data, "card": modops_stability.graphics_card(ctx), "render_dlls": modops_stability._render_dll_hashes(ctx),
    })
    def run_c1(): return modops_worldqa.world_qa(ctx, review=False, save_check=False, visual_checks=False, c1=True)
    report = modops_c1.run_ladder(cfg, run=run_c1, apply=lambda preset: _tune_with_runtime(ctx, preset=preset),
                                  save=save_c1, readback=lambda: go_readback(ctx), idle=idle, fg_capable=fg_cap)
    return _log_ret('[c1] {} ({}): winner {}, fg_ab {}'.format(report['status'], report['reason'], og(report['winner'], 'name'), og(report['fg_ab'],
            'status')), report)
def write_state_receipt(ctx, name, report):  # MO2 rewrites unchanged lists: doctor compares this hash before it calls a receipt stale
    import modops_audit
    if callable(fn := ga(modops_audit, "receipt_state_hash")) and (state := fn(ctx.profile_dir.parents[1], ctx.profile_dir.name)): report["state_hash"] = state
    _wpf(ctx, name, report)
def go_refcount_report(ctx):
    try: report = modops_vfs_engine.count_refs(ctx.mo2, ctx.profile_dir, (Path(game, "Data")) if (game := ga(ctx, "game")) else None)
    except Exception as exc:
        print('[refcount] report unavailable: {}: {}'.format(type(exc).__name__, exc))
        report = mkd('schema status spec_count error', "modops.refcount.v1", "FAIL", None, _err(exc))
    write_state_receipt(ctx, "modops-refcount.json", report)
    return _log_ret('[refcount] {}: spec_count {}, total {}'.format(report.get('status'), report.get('spec_count'), report.get('total')), report)
def go_deleted_records_gate(ctx):
    if ctx.dry or nisd(ctx.profile_dir): return
    try:
        report = modops_vfs_engine.dr_run(ctx)
        print(modops_vfs_engine.dr_summary(report))
    except Exception as exc:
        report = {"schema": modops_vfs_engine.DR_SCHEMA, "status": "UNVERIFIED", "error": _err(exc)}
        _wpf(ctx, modops_vfs_engine.DR_REPORT, report)
        print(f"[deleted] UNVERIFIED: {report['error']}")
    if _rep(ctx) is not None: ctx._go_report["deleted_records"] = report["status"]
    if veq(report, "status",
            "FAIL"): raise ModopsError("winning deleted record: " + "; ".join(f"{r['plugin']} {r['form_id']}"
                    for r in report["blocking"][:5]) + " (see modops-deleted-records.json)")
    return report
def pagefile_report():
    if os.name != "nt": return _unverified("NOT_WINDOWS")
    if (status := __import__("modops_win32").memory_status_ex()) is None: return _unverified("QUERY_FAILED")
    return mkd('status commit_limit_gb commit_free_gb physical_gb',
        "REPORTED", round(status.ullTotalPageFile / 2**30, 1), round(status.ullAvailPageFile / 2**30, 1), round(status.ullTotalPhys / 2**30, 1),
    )
def post_verify_failed(ctx, why): ctx._go_report.update(post_verify_failure=why, result="POST_VERIFY_FAILED")
def lod_grass_failure(lod, grass):
    if is_dict(lod) and (gin(lod, "status", LOD_FAILED_STATUSES) or (geq(lod, "status", "SKIPPED") and lod.get("error"))): return "LOD_" + gs_s(lod, "status")
    if is_dict(grass):
        if geq(grass, "status", "FAILED") or (geq(grass, "status", "ALREADY_TRIED") and geq(grass, "previous", "FAILED")): return "GRASS_FAILED"
        if geq(grass, "status", "ALREADY_TRIED"): return "GRASS_NOT_READY"
        if geq(grass, "status", "SKIPPED") and grass.get("error"): return "GRASS_SKIPPED"
    return
def _lod_order_inputs(ctx, mods=None):
    visible = conflicts.plugin_paths(ctx.mo2, ctx.game, conflicts.ordered_mods(ctx.profile_dir) if mods is None else mods)
    cache = {}
    masters_cache = {}
    def is_master(name):
        item = visible.get(cf(name))
        return conflicts.is_master_plugin(name, item["path"] if item else None, cache)
    def masters_of(name):
        if (key := cf(name)) not in masters_cache:
            item = visible.get(key)
            masters_cache[key] = [str(m) for m in plugin_masters(item["path"])] if item else []
        return masters_cache[key]
    return is_master, [], masters_of
def enable_lod_outputs(ctx, mods, entries):
    key = lambda n: next((b.casefold() for b in autogen.hidden_outputs(autogen.LOD_TOOL_ORDER) if autogen.output_row_matches(n.strip(), b)),
            scf(n))  # suffix-less first builds rank as their catalogue rows
    rank = {}
    keys = {_low(p): p.name for m in mods for p in autogen._plugins(_mod(ctx, m))}
    changed = False
    for i, n in enumerate(sort_mods(entries)): rank.setdefault(key(n), i)
    pinned = ("modops - conflict patch", "modops - classic mcm globals", *_PATCH_TAIL_PREFIXES)  # override layers kept above every LOD output
    for f, star in ((_pf(ctx, "modlist.txt"), None), (_pf(ctx, "plugins.txt"), "*"), (_pf(ctx, "loadorder.txt"), "")):
        if star is not None and nisf(f): continue
        new = list(old := _lines(f) if isf(f) else [])
        for mod in (mods if star is None else ()):
            if (at := next((i for i, r in enumerate(new) if r[:1] in "+-" and cfeq(r[1:].strip(), mod.casefold())),
                    None)) is None: new.insert(next((i for i, r in enumerate(new) if r[:1] in "+-" and not cf_start(r[1:].strip(),
                            pinned) and rank.get(key(r[1:]), -1) > rank.get(key(mod), -1)), len(new)), "+" + mod)
            else: new[at] = "+" + new[at][1:]
        if star is not None: new = [star + keys[k] if (k := scf(l.strip().lstrip("*"))) in keys else l for l in new] + [star + n for k,
                n in keys.items() if k not in {scf(l.strip().lstrip("*")) for l in new}]
        if new != old: write_text(f, jn(new) + "\n")
        changed = changed or new != old
    return changed
def lock_lod_order(ctx):
    text = profile_text(path).casefold() if isf(path := _pf(ctx, "plugins.txt")) else ""
    if nany((name in text for name in modops_lod.LOD_PLUGIN_KEYS)): return []
    is_master, tail, masters_of = _lod_order_inputs(ctx)
    if changed := modops_lod.lock_lod_order(ctx.profile_dir, is_master, write_text, tail, masters_of, implicit=implicit_game_plugins(ctx)):
        print("[lod] DynDOLOD.esm/DynDOLOD.esp/Occlusion.esp placed per the DynDOLOD load order rules")
    return changed
def _esl_lookup(ctx):
    where = _index_locations(ctx.mo2, ctx.profile_dir, (Path(game, "Data")) if (game := ga(ctx, "game")) else None)
    cache = {}
    def is_light(name):
        if (key := cf(name)) not in cache:
            light = False
            if (hit := where.get(key)) is not None:
                if extl(path := hit[0]) == ".esl": light = True
                else:
                    with suppress(OSError, ValueError):
                        with path.open("rb") as handle: light = bool(read_tes4(handle, fsz(path))["flags"] & 0x200)
            cache[key] = light
        return cache[key]
    return is_light, where
def _wait_mo2_teardown(mo2_pid=None, mo2_start=None, *, timeout=30.0, processes=None, start_fn=None, sleep=time.sleep, monotonic=time.monotonic):
    if os.name != "nt" and processes is None: return []
    from modops_stability import _tasklist_pids, c1_blockers, close_mo2_error_dialogs, running_process_names
    proc_fn = processes or running_process_names
    probe_start = start_fn or process_start
    deadline = monotonic() + timeout
    def probe():
        try: return c1_blockers(proc_fn)
        except OSError: return ["process_probe_error"]
    while (blockers := probe()) and monotonic() < deadline:
        if processes is None and "modorganizer.exe" in blockers:  # MO2 2.5 secondary-instance error box blocks exit; a sibling MO2 holding the lock shows one too
            for p, st in ([(mo2_pid, mo2_start)] if is_int(mo2_pid) and mo2_pid > 0 and is_int(mo2_start) else []) + [(p,
                None) for p in _tasklist_pids(("ModOrganizer.exe",))]: close_mo2_error_dialogs(p, mo2_start=st)  # only 錯誤/Error boxes, never the main window
        sleep(0.5)
    if "modorganizer.exe" in blockers and is_int(mo2_pid) and mo2_pid > 0 and is_int(mo2_start) and probe_start(mo2_pid) == mo2_start:
        with suppress(OSError, subprocess.SubprocessError): terminate_tree(mo2_pid, timeout=15)
        force_end = monotonic() + 10.0
        while (blockers := probe()) and monotonic() < force_end: sleep(0.5)
    return blockers
def _ap_cycle_inputs(ctx):
    is_light, where = _esl_lookup(ctx)
    implicit = implicit_game_plugins(ctx)
    active = list(implicit) + [n for n in read_plugin_list(ctx.profile_dir / "plugins.txt", active_only=True) if cfnin(n, {m.casefold() for m in implicit})]
    if (hit := where.get(modops_newgame.AP_PLUGIN.casefold())) is None: raise modops_newgame.NewGameError(modops_newgame.AP_PLUGIN + " is not installed")
    return active, modops_newgame.resolve_ap_refs(hit[0], active, is_light=is_light)
def _make_e3_hook(ctx, on_ime=None):
    try_or = modops_worldqa._try_or
    def _e3_hook(tag, pid):
        if tag in _QT51 and os.name == "nt":
            try_or(lambda: wdll("user32").SetCursorPos(0, 0), None, Exception)
        if tag in _QT50:
            if on_ime: on_ime(pid)
            else: try_or(lambda: __import__("modops_ime").GameImeGuard(pid).ensure(retry=True, phase="chargen"), None, Exception)
        shot_dir = _pf(ctx, "modops-worldqa") / "e3-latest"
        try_or(lambda: (mkdirs(shot_dir), modops_worldqa.capture_window(
            pid, shot_dir / f"e3-{tag}.png", timeout=3, max_width=modops_worldqa.VISION_MAX_W, max_bytes=modops_worldqa.VISION_MAX_B)), None, Exception)
    return _e3_hook
def go_ap_cycle(ctx, *, cycle=None, spec=None):
    if gne(ga(ctx, "_go_report") or {}, "mode", "VERIFY") or ctx.dry: return
    if spec is None: spec = load_json(ctx.catalogue).get("new_game") if isf(ctx.catalogue) else None
    if not (is_dict(spec) and spec.get("enabled") and gt1(spec, "ap_cycle") is not False): return
    from modops_stability import MENU_SETTLE, MENU_TIMEOUT, _data_loaded, _skyrim_hwnd, display_awake, latest_crash, skyrim_pids, stop_owned_skyrim
    old = _json_dict(evidence_path := _pf(ctx, "modops-newgame-e3.json"))
    fp, why = modops_rules.decide(ctx, "new_game", old.get("input_fingerprint") if geq(old, "status", "PASS") else None,
            "forced" if gaf(ctx, "force_e3") or geq(os.environ, "MODOPS_FORCE_E3", "1") else "")
    if not why:
        write_json(evidence_path, {**old, "cached": True})
        return _log_ret("[newgame] E3 CURRENT (input fingerprint unchanged)", old)
    try: active, refs = _ap_cycle_inputs(ctx)
    except (OSError, ValueError, modops_newgame.NewGameError) as exc:
        return (write_json(evidence_path, (evidence := _unverified(_err(exc)))), _log_ret("[newgame] E3 UNVERIFIED: " + evidence["reason"], evidence))[1]
    active_mo2 = [None, None]
    live_pid = [None]
    launched = [False]
    launch_rec = {"launch_attempts": 0, "game_pids": [], "retries": 0}
    def finish_attempt():
        if gok(info := ga(ctx, "_last_game_launch") or {}, "mo2_pid"): launched[0] = True
        active_mo2[:], rec = [info.get("mo2_pid"), info.get("mo2_start")], ctx._go_launch_budget.record()
        launch_rec["launch_attempts"] += rec["launch_attempts"]
        launch_rec["game_pids"].extend(p for p in rec["game_pids"] if p not in launch_rec["game_pids"])
        if rec["wer_clones"]: launch_rec.setdefault("wer_clones", []).extend(rec["wer_clones"])
        return info
    def drain_mo2():
        pid, mo2_st = active_mo2
        if blockers := _wait_mo2_teardown(pid, mo2_st, timeout=30.0): print(f"[newgame] warning: MO2/USVFS still running after teardown wait: {jc(blockers)}")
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
            with suppress(Exception): stop_owned_skyrim(set())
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
        live_pid[0], dl = (pid := sub2(info, "game_pids", 0)), time.monotonic() + max(MENU_TIMEOUT, int(spec.get("launch_timeout", 180)))
        while time.monotonic() < dl and pid in skyrim_pids() and not _data_loaded(ctx, t0): time.sleep(2)
        time.sleep(MENU_SETTLE + 18)
        close_ime(pid)
        return pid
    try_or = modops_worldqa._try_or
    def close_ime(pid, wait=1.5, **kw):
        def ask(): return try_or(lambda: __import__("modops_ime").GameImeGuard(pid).ensure(**kw), None, Exception)
        if ndict(r := ask()) or gne(r, "status", "IME_CLOSED"): (time.sleep(wait), ask())
    _e3_hook = _make_e3_hook(ctx, lambda pid: close_ime(pid, 1.0, retry=True, phase="chargen"))
    verify_budget = ctx._go_launch_budget
    saves_dir = modops_newgame.resolve_saves_dir(ctx)
    ini = Path(ctx.ini)
    try:
        with contextlib.ExitStack() as stack:
            for item in (display_awake(), *(modops_worldqa.ProfileIni(ctx.profile_dir / n, s) for n, s in modops_newgame.ini_overrides().items()), modops_worldqa.ConsoleHistory(ini / "SkyrimConsoleHistory.txt"), modops_worldqa.SessionSaves(ctx, launch_rec)): stack.enter_context(item)
            stack.callback(cleanup_stack)
            evidence = (cycle or modops_newgame.run_ap_cycle)(
                spec, saves_dir=saves_dir, active=active, refs=refs, launch=do_launch,
                close=do_close, sender=modops_newgame.KeySender(_skyrim_hwnd,
                        closes=lambda: try_or(lambda: rtext(ini / "SKSE/po3_ConsolePlusPlus.log").count("Saving console history"), 0, OSError)),
                read_skse_log=lambda: rtext(ini / "SKSE/skse64.log"), **({"on_hook": _e3_hook} if cycle is None else {}))
    finally:
        ctx._go_report["new_game_e3_launch"] = launch_rec
        modops_mcm.note_menus(ctx, ended=True)
        ctx._go_launch_budget = verify_budget
    if (is_dict(evidence) and geq(evidence, "reason", "OWNER_SAVES_TOUCHED") and (ss := gmap(launch_rec, "session_saves")).get("restored")
            and ng(ss, "lost") and all(n.lower().startswith("autosave") for n in ss["restored"])):
        upd_k(evidence, 'status owner_saves_untouched reason', "PASS", True, "RESTORED_AUTOSAVES")
    write_json(evidence_path, evidence | ({"input_fingerprint": fp} if fp else {}))
    return _log_ret(f"[newgame] E3 {evidence.get('status')}: see modops-newgame-e3.json", evidence)
def e3_last_step(ctx, outcome, *, cycle=None):
    if outcome != 0 or gne(ga(ctx, "_go_report") or {}, "mode", "VERIFY"): return outcome
    if is_dict(evidence := go_ap_cycle(ctx, cycle=cycle)):
        ctx._go_report["new_game_e3"] = evidence.get("status")
        if geq(evidence, "status", "FAIL"):
            post_verify_failed(ctx, "E3_FAIL")
            return 1
    return outcome
def _registry_runs():
    stages = modops_build_pipeline.STAGES
    return sk(((t, e, f"modops.registry-tool.{t}.v1") for t, e in tool_engine.load_tool_registry().items()
                   if e["enabled"] and "run" in e), lambda row: [*stages, row[0]].index(row[0]))
def _registry_outputs(ctx): return [n for _, e,
        schema in _registry_runs() if _owned_receipt(mp(ctx, n := sub2(e, "run", "output_mod")), ".modops-generate.json", schema, n)]
def fetch_tool(ctx, pid, src):
    url = src.get("url") or 'https://github.com/{}/releases/download/{}/{}'.format(src['repo'], src['tag'], src['asset'])
    dest = ctx.tools / pid / src["sha256"][:12]
    archive = download_verified(url, ctx.tools / "downloads" / f"{dest.name}-{Path(urllib.parse.urlsplit(url).path).name}", src["sha256"])
    if pid != "7zip": extract(archive, dest, ctx.seven_zip or (None if extl(archive) == ".zip" else ensure_7zip(ctx)))
    else:  # Windows' own tar opens the installer: no 7-Zip is needed to get 7-Zip
        mkdirs(dest)
        _req(not subprocess.run([str(Path(os.environ.get("SystemRoot", r"C:\Windows"), 'System32/tar.exe')), "-xf", str(archive), "-C", str(dest)],
            timeout=120, creationflags=NO_WINDOW).returncode, "7-Zip could not be unpacked; install it from www.7-zip.org and set MODOPS_7Z")
    return dest
def ensure_registry_tool(ctx, tid, entry=None):
    src = (entry := entry or toolpins.REGISTRY[tid])["source"]
    pid = tid if tid in toolpins.TOOL_PINS else entry.get("manifest", tid)
    def find(): return next((p for p in sorted((ctx.tools / pid).rglob(entry["exe"])) if toolpins.matches(pid, p)), None)
    if (exe := pinned_override(pid) or find()) is None:
        _req("sha256" in src,
                '{}: no pinned automatic download (Nexus stays an owner click); put the pinned {} under {}'.format(entry['label'], entry['exe'],
                        ctx.tools / pid))
        exe = pinned_tool(pid, (dest := fetch_tool(ctx, pid, src)) and find() or dest / entry["exe"])
    return with_dotnet(ctx, require_tool_dotnet, pid, exe) and exe
def run_registry_tools(ctx, entries, touched=False):
    for tid, entry, schema in (_registry_runs() if not ctx.dry and isd(ctx.profile_dir) else ()):
        label = entry["label"]
        output = _mod(ctx, name := simple_name((run := entry["run"])["output_mod"]))
        cache = {}
        _ = recover_interrupted_output(output)
        receipt = _owned_receipt(output, ".modops-generate.json", schema, name, strict=True)
        exe = ensure_registry_tool(ctx, tid, entry)
        argv = tool_engine.render_tool_argv(entry, output=(fresh := output.with_name(name + ".modops-new")), data=ctx.game / "Data", profile=ctx.profile_dir)
        dirs = "|".join(sorted({_resc(d.split("/")[0].casefold()) for d in gseq(gd(entry, "dag"), "input_dirs")}))
        rule = mkd('types files bsa ignore', ["*"], f"({dirs})/" if dirs else ".", True, [name, *sub2(modops_rules.RULES, "pgpatcher", "ignore")[1:]])
        fingerprint, why = modops_rules.decide(ctx, label, receipt.get("fingerprint"),
                "" if geq(receipt, "output_sha256", folder_digest(output)) else "output files changed", rule=rule, exe=sha256(exe), argv=argv, run=[run,
                        schema])
        if not why: continue
        state = {"schema": schema, "mod": name, "fingerprint": fingerprint}
        try:
            with aside_owner(output):
                if had := isd(output): output.rename(output.with_name(name + ".modops-prev"))
                for folder in (fresh, *[output] * had): folder.mkdir()  # the enabled mod stays listed, but empty
                run_mo2_generator(ctx, exe, argv, label, timeout=run.get("timeout", 1200))
                _req(any([safe_target(fresh, relp(p, fresh),
                        case_cache=cache).is_file() for p in fresh.rglob("*")]) and all((fresh / r).is_file() for r in gt(run,
                                "require")), f"{label} finished without its output files")
                write_json(fresh / ".modops-generate.json", {**state, "output_sha256": folder_digest(fresh)})
                if had: _rmtree(output)
                fresh.rename(output)
        finally: recover_interrupted_output(output)  # after a failure: restores the previous output
        touched = (write_profile(ctx, entries, keep_plugin_order=True), True)[1]  # a later tool needs this output
    return touched
def generate(ctx, entries):
    ordered_mods = read_modlist_lines(ctx.profile_dir)
    stale_overwrite = modops_vfs_engine.quarantine(ctx, entries, dry_run=ctx.dry)
    touched = bool(stale_overwrite["moved"] or stale_overwrite["deleted"] or stale_overwrite["adopted"])
    if needs_pandora(entries):
        output = _mod(ctx, "Pandora Output")
        mkdirs(output)
        state = output / ".modops-generate.json"
        if stale_overwrite["regenerate"]: print("[generate] stale overwrite behavior files moved; regenerating Pandora")
        import modops_pandora
        patch_spec = gd(load_json(ctx.catalogue), "pandora_patches") if isf(ctx.catalogue) else {}
        enabled_names = [l[1:] for l in ordered_mods if l.startswith("+")]
        plan = modops_pandora.prepare_active_mods(output, _mod(ctx), enabled_names, {p.casefold() for p in active_plugins_list(ctx.profile_dir)}, patch_spec, dry=ctx.dry)
        previous = load_json(state) if isf(state) else {}
        mods_dir = _mod(ctx)
        store = m2(ctx, 'modops/pandora-originals')
        def in_place_guard(fn, *a, **k):
            try: return fn(*a, **k)
            except (modops_pandora.PandoraInPlaceError, OSError) as exc: raise ModopsError("PANDORA_IN_PLACE " + str(exc)) from exc
        moved_pre = [] if ctx.dry else in_place_guard(modops_pandora.put_originals_back, mods_dir, output, store)  # left by a killed run
        pandora_inputs, why = modops_rules.decide(ctx, "pandora", previous.get("input_fingerprint"),
                "stale overwrite behavior files moved" if stale_overwrite["regenerate"] else "" if geq(previous, "output_sha256",
                        folder_digest(output)) else "output files changed", active=plan["active"])
        if not why: print("[generate] Pandora output already current")
        else:
            print("[generate] Pandora active patches: " + jc(plan["active"]))
            spec_errors, unchecked = modops_pandora.check_spec(plan, patch_spec)
            _req(not spec_errors, "PANDORA_SPEC_INVALID " + "; ".join(spec_errors))
            if unchecked: print("[generate] Pandora patches without a verify rule: " + jc(unchecked))
            exe = ctx.pandora or with_dotnet(ctx, ensure_pandora, ctx)
            _ = in_place_guard(modops_pandora.keep_originals, mods_dir, enabled_names, store)
            unlink_ok(state)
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
            if adopted := modops_pandora.adopt_overwrite_outputs(m2(ctx, 'overwrite'),
                    output): print(f"[generate] Pandora VFS outputs moved from overwrite: {len(adopted)} file(s)")
            try: modops_pandora.verify_output(output, plan, patch_spec)
            except modops_pandora.PandoraPatchMissing as exc: raise ModopsError(str(exc)) from exc
            write_json(state,
                    mkd('input_fingerprint active_patches output_sha256 in_place_moved', pandora_inputs, plan["active"], folder_digest(output),
                            list(moved_pre) + list(in_place)))
            touched = True
    else: print("[generate] no Pandora target; skip")
    build_spec = gd(load_json(ctx.catalogue), "build_pipeline") if isf(ctx.catalogue) else {}
    if is_dict(build_spec) and is_dict(build_spec.get("bodyslide")) and vget(build_spec, "bodyslide", "enabled"):
        try: body = modops_build_pipeline.run_bodyslide(ctx, build_spec["bodyslide"], execute=True, publish=True)
        except ValueError as exc:
            if ng(build_spec["bodyslide"], "merge_missing"): raise
            body = _unverified(str(exc))
        ctx._bodyslide_status = body.get("status")
        if ctx._bodyslide_status in _QT49: _fail_tool(ctx, "bodyslide")
        record_tool(ctx, "BodySlide", "CURRENT" if geq(body, "status", "CURRENT") else "RAN", gstr(body, "reason"))
        print('[generate] BodySlide {}: {} meshes'.format(body['status'], g0(body,
                'mesh_count')) + (f"; {body['added_count']} added" if "added_count" in body else "") + (f" ({body['reason']})" if body.get("reason") else ""))
        touched = touched or veq(body, "status", "GENERATED")
    if (himbo_report := run_himbo_early(ctx)) is not None:
        h_st = himbo_report.get("status")
        if h_st in _QT49:
            ctx._bodyslide_status = h_st
            _fail_tool(ctx, "bodyslide")
        elif h_st == "GENERATED" and ga(ctx, "_bodyslide_status") == "CURRENT": ctx._bodyslide_status = "GENERATED"
        record_tool(ctx, "HIMBO", "CURRENT" if h_st == "CURRENT" else "RAN", gstr(himbo_report, "reason"))
        print(f"[generate] HIMBO {h_st}" + (f" ({himbo_report['reason']})" if himbo_report.get("reason") else ""))
        touched = touched or h_st == "GENERATED"
    if early := run_autogen(ctx, entries, himbo_report=himbo_report) or ga(ctx, "_bodyslide_status") == "GENERATED":
        write_profile(ctx, entries, keep_plugin_order=True)  # PGPatcher reads the new face and body meshes
        touched = False
    body_inputs = body_receipt_fingerprints(ctx, load_json(ctx.catalogue)) if isf(ctx.catalogue) else {}
    if any("pgpatcher output" in cfk(e, "name") for e in entries if gt1(e, "enabled")):
        output = _mod(ctx, "PGPatcher Output")
        for action in ([] if _dry(ctx) else recover_interrupted_output(output)): print("[recover] " + action)
        state = output / ".modops-generate.json"
        exe = find_pgpatcher(ctx)
        pg_tools = [(e["name"], e.get("version"), e.get("tag")) for e in entries if "pgpatcher" in cfk(e, "name") and gne(e, "kind", "generated")]
        receipt = load_json(state) if isf(state) else {}
        if (texture_rerun := (purple_signature := pgpatcher_purple_signature(ctx.profile_dir)) is not None and gne(receipt, "texture_purple_sha256",
                purple_signature)): print("[generate] PGPatcher output rows still point to missing textures; re-running PGPatcher once")
        if exe is not None and not _dry(ctx): carry_pgpatcher_settings(ctx, exe)
        pg_cfg = (exe.parent / 'cfg/settings.json') if exe else None
        settings_hash = sha256(pg_cfg) if pg_cfg and isf(pg_cfg) else (receipt.get("settings_sha256") if exe is None else None)
        pg_payload = {"versions": pg_tools, "exe_sha256": (exe_hash := sha256(exe) if exe else receipt.get("exe_sha256")), **({"settings_sha256": settings_hash} if settings_hash else {})}
        active = {p.casefold() for p in active_plugins_list(ctx.profile_dir)} | {m.casefold() for m in BASE_MASTERS}
        pg_plugins = sorted(p for p in output.glob("*") if isf(p) and _suf(p) in _PLUGIN_EXTS) if isd(output) else []
        bad = ("no receipt" if not (exe_hash and state.is_file() and receipt.get("lod_hidden")) else "PGPatcher.esp missing" if nisf(output / "PGPatcher.esp")
               else "a master of its plugin is inactive" if nall((cfin(m, active) or cf_start(m, "cc") for plug in pg_plugins for m in plugin_masters(plug)))
               else "" if exe is None else "purple texture rows re-run" if texture_rerun else "" if geq(receipt, "output_sha256",
                       folder_digest(output, _PLUGIN_EXTS)) else "output files changed")
        pg_inputs, why = modops_rules.decide(ctx, "pgpatcher", receipt.get("input_fingerprint"), bad, **pg_payload)
        if not why:
            print("[generate] retaining current PGPatcher output; executable not configured" if exe is None else "[generate] PGPatcher output already current")
            if gne(receipt, "body_inputs", body_inputs): write_json(state, {**receipt, "body_inputs": body_inputs})  # rebuilt body meshes came out identical
        else:
            _req(exe is not None, "PGPatcher output is not current: install PGPatcher or set MODOPS_PGPATCHER_EXE")
            previous = output.with_name(output.name + ".modops-prev")
            with aside_owner(output):
                if had_output := isd(output): output.rename(previous)
                mkdirs(output)
                try:
                    with lod_outputs_disabled(ctx): run_mo2_generator(ctx, exe, ["--autostart"], "PGPatcher", done_file=output / "PGPatcher.esp")
                    _req(isf(output / "PGPatcher.esp"), "PGPatcher finished without PGPatcher.esp; it likely stopped on an error dialog")
                    if pruned := _prune_pgpatcher_purple(ctx, output, entries): print(f"[generate] pruned {pruned} PGPatcher Output mesh(es) with missing diffuse textures")
                    if pg_cfg and isf(pg_cfg) and (post_hash := sha256(pg_cfg)) != settings_hash:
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
    if missing_prebuilt := [e["name"] for e in entries if geq(e, "kind", "generated") and nany((x in cfk(e, "name") for x in _QT922)) and nisd(_mod(ctx,
            e["name"]))]:
        print("[generate] prebuilt external outputs not present: " + jc(missing_prebuilt))
    if run_registry_tools(ctx, entries): touched = True
    advise_owner_run(ctx, entries)
    if touched: write_profile(ctx, entries, keep_plugin_order=True)
    return bool(touched or early)
def _prune_pgpatcher_purple(ctx, output, entries):
    if _dry(ctx) or nisd(output / "meshes"): return 0
    vfs = modops_vfs_engine
    rep = vfs.texture_qa(ctx, entries, changed_mods=(output.name,))
    if vne(vfs.purple_gate(rep), "status", "FAIL"): return 0
    pg_esps = [p for p in output.glob("*") if isf(p) and _suf(p) in _PLUGIN_EXTS]
    esp_refs = vfs.named_models(pg_esps) if pg_esps else set()
    if esp_refs is None: return 0
    root = output.resolve()
    tags = {_low(output), _low(output.resolve())}
    cands = []
    for row in gseq(rep, "rows"):
        if is_dict(row) and geq(row, "severity", "PURPLE") and gcf(row, "mod") in tags and (rel := str(gstr(row, "mesh"))) and not Path(rel).is_absolute():
            raw_p = output / rel
            if nsym(raw_p) and (tgt := raw_p.resolve()) != root and tgt.is_relative_to(root) and cfeq(tgt.suffix,
                    ".nif") and tgt.is_file() and vfs._model_key(rel) not in esp_refs:
                cands.append(tgt)
    if lgt(cands, min(500, max(100, int(gnum(rep, "scanned_meshes")) // 50))): return 0
    for tgt in cands: tgt.unlink()
    return len(cands)
def localize(ctx, entries):
    if _en(ctx): return _log_ret("[localize] en: CHT overlays and fonts skipped", None)
    try:
        if ensure_fonts(ctx, snapshot, write_json): write_profile(ctx, entries, keep_plugin_order=True)
    except _E_OV as exc: raise ModopsError(f"CHT font provisioning failed: {exc}") from exc
    for source in (p for p in _mod(ctx).glob("*/SKSE/Plugins/TheosRenderPipeline/Lang/zh-CN.ini") if nexi(p.with_name("zh-TW.ini"))):
        with contextlib.suppress(OSError, ValueError): write_text(source.with_name("zh-TW.ini"), "\ufeff" + __import__("modops_s2twp").convert(source.read_text(encoding="utf-8-sig")))
    chosen = [e for e in entries if geq(e, "kind", "translation")]
    print(f"[localize] {len(missing)} owner-supplied zh-TW overlays absent (not fabricated)" if (missing := [e["name"] for e in chosen if nisd(_mod(ctx,
            e["name"]))]) else f"[localize] {len(chosen)} zh-TW overlays included in MO2 profile")
    for e in chosen:
        for row in gl(e, "localization_files"):
            source = Path(row["source"])
            destination = safe_target(_mod(ctx, e["name"]), row["destination"])
            _req(isf(source), "missing localization file: " + str(source))
            mkdirs(destination.parent)
            shutil.copy2(source, destination)
    return len(chosen) - len(missing)
def newest_crash(ctx):
    if not (matches := [p for root in modops_stability._crash_roots(ctx) if isd(root) for p in root.rglob("crash-*.log")]): return "no crash log found"
    lines = rtext(latest := max(matches, key=lambda p: fmtime(p))).splitlines()
    suspect = next((l.strip()[:220] for l in lines[:220] if _QR156.search(l) and nrx(_QR157, l)), None)
    return f"{latest}: {suspect or (lines[0][:150] if lines else 'empty')}"
def skyrim_running():
    return False if os.name != "nt" else any(cfeq(exe, "skyrimse.exe") for _, exe in modops_stability._toolhelp_processes(strict=True).values())
def launch(ctx, timeout=180, keep_open=False, *, keep_profile_overrides=False):
    from modops_stability import ManagedSkyrimProcess, mo2_dialog_guard, skyrim_dll_dialog, skyrim_pids, stop_owned_skyrim
    info = ctx._last_game_launch = mkd('booted game_closed ime focus_incidents game_pids', False, False,
            {"status": "IME_UNVERIFIED", "error": "NOT_RUN"}, [], [])
    if not keep_profile_overrides: modops_worldqa.restore_stale_overrides(ctx.profile_dir)
    info["qa_safety"] = modops_worldqa.prepare_plain_launch_qa(ctx)
    for _ in range(15):
        if not (skyrim_running() or skyrim_pids()): break
        time.sleep(2)
    else: raise ModopsError("[launch] SkyrimSE.exe already running; refusing second launch")
    game_save_backup(ctx)
    print("[launch] " + subprocess.list2cmdline((cmd := [str(m2(ctx, "ModOrganizer.exe")), "-p", ctx.profile, "moshortcut://:SKSE"])))
    managed = require_desktop_lease("modops_launch") is not None
    game_launch_claim(ctx)
    mo2 = subprocess.Popen(cmd, cwd=ctx.mo2, env=game_launch_env())
    (dialog_guard := contextlib.ExitStack()).enter_context(mo2_dialog_guard(mo2))  # closes a secondary-IPC 錯誤 box within 250 ms
    info["mo2_pid"], info["mo2_start"], owned_game = mo2.pid, process_start(mo2.pid), None
    try:
        if managed: owned_game = ManagedSkyrimProcess(mo2, ctx.game)
        deadline = time.monotonic() + timeout
        started = set()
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
        _req(leq(started, 1), "[launch] expected exactly one new Skyrim PID")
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
            if ga(ctx, "_go_launch_budget") is not None:
                info["game_closed"] = not skyrim_pids()
                _req(info["game_closed"], "[launch] Skyrim did not close after boot check")
            try: mo2.wait(timeout=30)
            except subprocess.TimeoutExpired: mo2.terminate()
            print("[launch] game closed after the boot check")
        return True
    except BaseException:
        if ga(ctx, "_go_launch_budget") is not None:
            with suppress(Exception): owned_game.stop() if owned_game is not None else ((not managed) and stop_owned_skyrim(set()))
            if mo2.poll() is None:
                for fn in ((lambda: terminate_tree(mo2.pid, timeout=15)) if is_int(mo2.pid) and mo2.pid > 0 else (lambda: None),
                    lambda: mo2.poll() is None and mo2.kill(), lambda: mo2.wait(timeout=10)):
                    with suppress(OSError, subprocess.SubprocessError): fn()
            if mo2.poll() is not None: info["mo2_start"] = None
        raise
    finally:
        dialog_guard.close()
        if owned_game is not None: owned_game.close()
def installed_versions(ctx, entries): return {e["name"]: (installed_meta(ctx, e).get("version") or gstr(e, "version")) for e in entries}
def _upload_epoch(f): return int(v) if str(v := f.get("uploaded_timestamp") or f.get("date") or "").isdigit() else 0
def detect_updates(ctx, entries, *, nexus_lookup=None, github_lookup=None):
    import modops_nexus_api
    entries = [{**e, **meta_ids(_mod(ctx, e["name"]))} if geq(e, "kind", "local") and ng(e, "modid") else e for e in entries]
    rows = []
    trows = []
    versions = installed_versions(ctx, entries)
    tools = tool_engine.tool_registry_status(ctx)
    sides = lambda e: ("github",) * (geq(e, "kind", "github") and gb(e, "repo")) + ("nexus",
            ) * bool(e.get("modid") and (gin(e, "kind", _QT923) or geq(e, "kind", "github") and geq(e, "preferred_source", "non_nexus_preferred")))
    refs = lambda side, key: [t["ref"] for t in tools if veq(t, "source",
            side)] + [e[key] for e in entries if side in sides(e)]  # tools first: they survive a mid-scan 429
    nexus_lookup, github_lookup = modops_nexus_api.update_lookups(ctx, refs("nexus", "modid"), refs("github", "repo"), files=nexus_lookup or nexus_files, latest=github_lookup or github_latest, query=None if nexus_lookup else nexus_query)
    for t in tools:
        kind = t["source"]
        ref = t["ref"]
        installed = t["version"] or next((versions[e["name"]] for e in entries if geq(e, "repo", t["ref"])), "unknown")
        trows.append(row := mkd('name source repo installed available', t["label"], "tool", ref if kind == "github" else f"{kind}/{ref or t['id']}",
                installed, "unknown"))
        try:
            latest = github_lookup(ref) if kind == "github" else max((gs_s(f, "version") for f in nexus_lookup(ref) if cf(f.get("category")) in _QT924),
                    key=version_key) if kind == "nexus" else "unknown"
            row.update(available=latest, update=" " not in installed and version_newer(latest, installed))
        except (ModopsError, KeyError, TypeError, ValueError): pass
    dark = {}
    mid_counts = {}
    for e in ((gseq(load_json(ctx.catalogue), "entries")) if ga(ctx, "catalogue") and isf(ctx.catalogue) else entries):
        if e.get("modid"): mid_counts[vi(e, "modid")] = g0(mid_counts, vi(e, "modid")) + 1
    for e in entries:
        found = []
        for side in sides(e):
            try:
                if side == "nexus":
                    own_fid = installed_meta(ctx, e).get("fileid") or e.get("fileid")
                    candidates = nexus_lookup(vi(e, "modid"))
                    current = versions[e["name"]] or next((str(gstr(f, "version")) for f in candidates if gs_s(f,
                            "fileId") == str(own_fid) and f.get("version")), "")
                    if (ts := next((_upload_epoch(f) for f in candidates if gs_s(f, "fileId") == gs_s(e, "fileid")), 0)): e["file_date_epoch"] = ts
                    vt = next((k for k, v in (gmap(e, "variants")).items() if _variant_fileid(v) == own_fid), None) if is_dict(e.get("variants")) else None
                    probe = dict(e, _shared_modid=g0(mid_counts, vi(e, "modid")) > 1, **({"file_name": re.sub(r"(?i)\b[1248]k\b", str(vt),
                        text_of(e.get("file_name")))} if vt and e.get("file_name") else {}))
                    tex = (str(vt).upper() if vt and str(vt).upper() in _QT48 else None) or ga(ctx, "_texture_tier")
                    if options := modops_nexus_api.newer_files(probe, candidates, current, own_fid, texture_tier=tex):
                        import modops_sources as src
                        best = max(
                            options,
                            key=lambda x: (
                                version_key(x.get("version")), *src._tex_key(x, tex),
                                int(gnum(x, "sizeInBytes")), int(gnum(x, "fileId")),
                            ),
                        )
                        found.append(
                                mkd('name source installed available modid fileid old_fileid entry file_name file_version file_date_epoch size_bytes',
                                        e["name"], "nexus", current, best["version"], e["modid"], vi(best,
                                                "fileId"), own_fid, e, str(gstr(best, "name")), str(gstr(best,
                                                        "version")), _upload_epoch(best) or None, best.get("sizeInBytes")))
                elif version_newer((latest := github_lookup(e["repo"])),
                        versions[e["name"]]): found.append(mkd('name source installed available tag entry', e["name"], "github", versions[e["name"]],
                                latest, latest, e))
            except (ModopsError, KeyError, TypeError, ValueError) as exc: dark[e["name"]] = type(exc).__name__
        if found: rows.append(found[-1] if leq(found, 2) and version_newer(sub2(found, 1, "available"), sub2(found, 0, "available")) else found[0])
    if dark: print('[update] {} entries: metadata unavailable ({}): {}'.format(len(dark), jc(suniq(dark.values())), jc([*dark][:5])))
    return rows + trows
def initialize_go_profile_marker(ctx):
    if ctx.dry: return
    marker = _pf(ctx, ".modops-minimal-profile.json")
    ownership = {"schema": "modops.minimal-profile.v1", "profile": ctx.profile}
    if recover_interrupted_profile(ctx.profile_dir): print(f"[recover] {ctx.profile}: interrupted restore repaired")
    try: ctx.profile_dir.mkdir(parents=True, exist_ok=False)
    except FileExistsError:
        if not _plain_dir(ctx.profile_dir) or exi(marker) or marker.is_symlink(): return
        leftovers = list(ctx.profile_dir.iterdir())
        if leftovers and all(
            _QR161.fullmatch(p.name)
            and isf(p) and nsym(p) for p in leftovers):
            write_json(marker, ownership, durable=True)
            print(f"[profile] adopted aborted go leftovers in {ctx.profile}")
        return
    write_json(marker, ownership, durable=True)
def require_owned_profile(ctx):
    marker = _pf(ctx, ".modops-minimal-profile.json")
    owned = {"schema": "modops.minimal-profile.v1", "profile": ctx.profile}
    try: held = load_json(marker) if isf(marker) else None
    except ValueError:  # zeroed by a power cut: our own files beside it still prove the owner
        held = owned if any(ctx.profile_dir.glob("modops-*.json")) or any("# Generated by Dragon Break Workshop" in _lines(p) for p in ctx.profile_dir.glob("modlist.txt")) else None
        if held and not ctx.dry: write_json(marker, owned, durable=True)
    if exi(ctx.profile_dir):
        ok_owned = (is_dict(held) and geq(held, "schema", owned["schema"]) and geq(held, "profile", owned["profile"])
                    and held.get("mode", "minimal") in ("minimal", "adopted"))
        _req(ok_owned, "existing MO2 profile is not a minimal-owned profile; choose a new --profile")
    if not ctx.dry: modops_worldqa.restore_stale_overrides(ctx.profile_dir)
def patch_entries(ctx, installed):
    _req(is_list(rules := gl(load_json(ctx.catalogue), "patches")), "catalogue patches must be a list")
    installed_set = {cf(n) for n in installed}
    chosen = []
    skipped = []
    for i, rule in enumerate(rules):
        _req(is_dict(rule), "patch entry must be an object")
        _m0 = rule.get
        requires = _m0("requires-all", _m0("requires_all"))
        _req(is_list(requires) and lge(requires, 2) and all(is_text(x) and x for x in requires), f"patch rule {i}: requires-all must name two or more mods")
        _req(is_dict(patch := _m0("patch", _m0("source"))), f"patch rule {i}: missing patch archive source")
        (row := {**patch, 'name': simple_name(patch.get("name")), 'kind': patch.get("kind", patch.get("source"))}).setdefault("enabled", True)
        row.setdefault("priority", 99999 + i)
        follows = gl(row, "after")
        _req(is_list(follows) and all(is_text(x) for x in follows), f"{row['name']}: patch after must be an array of mod names")
        row["after"] = _ul([*requires, *follows])
        row.setdefault("plugins", [])
        _req(vin(row, "kind", REMOTE_KINDS), f"{row['name']}: patch needs Nexus, GitHub or verified HTTPS archive")
        _req(vnin(row, "kind", _QT47) or row.get("sha256"), f"{row['name']}: missing pinned patch SHA256")
        chosen.append(row) if {x.casefold() for x in requires} <= installed_set else ap_d(skipped, 'name requires_all reason', row["name"], requires,
                "PREREQUISITE_MISSING")
    _req(leq({cfk(p, "name") for p in chosen}, len(chosen)), "duplicate selected patch names")
    return chosen, skipped
def build_identity():
    def ask(*cmd):
        with suppress(OSError, subprocess.SubprocessError):
            done = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=20, check=False, creationflags=NO_WINDOW)
            return done.stdout.strip() if done.returncode == 0 else None
    git = _part(ask, "git", "-C", str(ROOT))
    if (head := git("rev-parse", "HEAD")) is None: return f"commit {ask(str(ROOT / 'DragonBreak.exe'), '--version') or 'unknown'} (installed program)"
    return f"commit {head}{' dirty' if git('status', '--porcelain', '--untracked-files=no') else ' clean'}"
def xedit_executable(ctx):
    if explicit := pinned_override("xedit"): return explicit
    candidates = [ctx.tools / 'xEdit/SSEEdit.exe', m2(ctx, 'tools/SSEEdit.exe')]
    for base in (ctx.tools, m2(ctx, "tools")):
        for folder in sorted(base.glob("xEdit*"), reverse=True): candidates += [folder / "SSEEdit64.exe", folder / "SSEEdit.exe"]
    present = [p for p in candidates if isf(p)]
    return next((p for p in present if toolpins.matches("xedit", p)), None) or (pinned_tool("xedit", present[0]) if present else None)
def run_quick_auto_clean(ctx, dirty, active, *, allowlist=None):
    allowed = qac_allowlist() if allowlist is None else {cf(p) for p in allowlist}
    paths = plugin_paths(ctx.mo2, ctx.game, active)
    exe = xedit_executable(ctx)
    outcome = []
    def skipped(reason, **kw): return outcome.append({"plugin": plugin, "status": "SKIP", "reason": reason, **kw})
    for plugin in dirty:
        _req(is_text(plugin) and plugin.lower().endswith(_PLUGIN_EXTS), "dirty_plugins must name ESP/ESM/ESL files")
        key = plugin.casefold()
        target = paths.get(plugin.casefold())
        if key not in allowed: skipped("NOT_ALLOWLISTED")
        elif not target or nv(target, "provider"): skipped("NOT_AN_INSTALLED_MO2_PLUGIN")
        elif ndict(receipt := read_json_or(receipt_path := _mod(ctx, target["provider"], ".modops-install.json"))): skipped("NO_INSTALL_RECEIPT")
        else:
            before = sha256(target["path"])
            if (record := as_dict((cleaned := as_dict(receipt.get("quick_auto_clean"))).get(key))) and geq(record, "after_sha256",
                    before): ap_d(outcome, 'plugin status sha256', plugin, "CURRENT", before)
            elif is_dict(record) and geq(record, "output", "OUTPUT_IN_OVERWRITE") and geq(record, "before_sha256", before): skipped("OUTPUT_IN_OVERWRITE",
                sha256=before)
            elif exe is None: skipped("XEDIT_NOT_INSTALLED")
            elif ctx.game is None or nisf(ctx.ini / "Skyrim.ini"): skipped("GAME_DATA_OR_INI_NOT_CONFIGURED")
            else:
                run_mo2_generator(ctx, exe, ["-qac", "-autoexit", "-autoload", "-D:" + str(ctx.game / "Data"), "-I:" + str(ctx.ini / "Skyrim.ini"), plugin], "xEdit Quick Auto Clean")
                if isf(overwrite := m2(ctx, "overwrite") / target["name"]):
                    write_json(receipt_path,
                            {**receipt, 'quick_auto_clean': {**cleaned,
                                    key: (record := mkd('before_sha256 after_sha256 output overwrite_sha256 cleaned_at', before, None,
                                            "OUTPUT_IN_OVERWRITE", sha256(overwrite), now()))}})
                    outcome.append({"plugin": plugin, "status": "UNVERIFIED", "reason": "OUTPUT_IN_OVERWRITE", **record})
                else:
                    write_json(receipt_path,
                            {**receipt, 'quick_auto_clean': {**cleaned, key: (record := mkd('before_sha256 after_sha256 changed cleaned_at', before,
                                    after := sha256(target["path"]), before != after, now()))}})
                    outcome.append({"plugin": plugin, "status": "RAN", **record})
    return outcome
CLEAN_MASTERS_MOD = "ModOps - Cleaned Vanilla Masters"
CLEAN_MASTERS_RECEIPT = ".modops-clean-masters.json"
def clean_masters_owned(folder): return isd(folder) and nsym(folder) and isf(folder / CLEAN_MASTERS_RECEIPT)
def clean_official_masters(ctx):
    mod = _mod(ctx, CLEAN_MASTERS_MOD)
    receipt_path = _mod(ctx, CLEAN_MASTERS_MOD, CLEAN_MASTERS_RECEIPT)
    _req(nexi(mod) or clean_masters_owned(mod), f"{CLEAN_MASTERS_MOD}: refusing to use a non-owned folder")
    masters = as_dict((receipt := _json_dict(receipt_path)).get("masters"))
    exe = xedit_executable(ctx)
    outcome = []
    enabled = False
    def skipped(reason, **kw): return outcome.append({"plugin": plugin, "status": "SKIP", "reason": reason, **kw})
    for plugin in modops_vfs_engine.OFFICIAL_CLEAN_MASTERS:
        if (source := ctx.game / "Data" / plugin if ctx.game else None) is None or nisf(source):
            skipped("NOT_IN_GAME_DATA")
            continue
        before = sha256(source)
        copy = mod / plugin
        record = masters.get(plugin.casefold())
        if is_dict(record) and geq(record, "source_sha256", before) and copy.is_file() and sha256(copy) == record.get("cleaned_sha256"): ap_d(outcome,
                'plugin status sha256', plugin, "CURRENT", before)
        elif exe is None: skipped("XEDIT_NOT_INSTALLED")
        elif nisf(ctx.ini / "Skyrim.ini"): skipped("GAME_DATA_OR_INI_NOT_CONFIGURED")
        else:
            mkdirs(mod)
            if nexi(mod / "meta.ini"): write_text(mod / "meta.ini", "[General]\ncategory=0\n")
            masters.pop(plugin.casefold(), None)
            write_json(receipt_path, {"schema": "modops.clean-masters.v1", "mod": CLEAN_MASTERS_MOD, "masters": masters})
            shutil.copy2(source, copy)
            if not enabled:
                rows = _lines(modlist := _pf(ctx, "modlist.txt"))
                if (idx := next((i for i, r in enumerate(rows) if r[:1] in _QT925 and cfeq(r[1:].strip(), CLEAN_MASTERS_MOD.casefold())),
                        None)) is not None: rows[idx] = "+" + rows[idx][1:]
                else: rows.insert(next((i for i, r in enumerate(rows) if nsw(r, "#")), len(rows)), "+" + CLEAN_MASTERS_MOD)
                write_text(modlist, jn(rows) + "\n")
                enabled = True
            run_mo2_generator(ctx, exe, ["-qac", "-autoexit", "-autoload", "-D:" + str(ctx.game / "Data"), "-I:" + str(ctx.ini / "Skyrim.ini"), plugin], "xEdit Quick Auto Clean (vanilla master)")
            if isf(overwrite := m2(ctx, "overwrite") / plugin): os.replace(overwrite, copy)
            after = sha256(copy)
            record = masters[plugin.casefold()] = mkd('source_sha256 cleaned_sha256 changed cleaned_at', before, after, before != after, now())
            write_json(receipt_path, {"schema": "modops.clean-masters.v1", "mod": CLEAN_MASTERS_MOD, "masters": masters})
            outcome.append({"plugin": plugin, "status": "RAN", **record})
    return outcome
def reapply_priority(ctx, all_entries, fix):
    present = profile_mods(ctx.profile_dir)
    low_first, skipped = priority_order(reversed((original := [n for n, _ in present])), all_entries)
    changed = original != (ordered := list(reversed(low_first)))
    if fix and changed:
        states = {n.casefold(): en for n, en in present}
        write_text(ctx.profile_dir / "modlist.txt",
                "# Generated by Dragon Break Workshop\n" + j0((("+" if states[n.casefold()] else "-") + n + "\n" for n in ordered)))
    return changed, skipped
def conflicts_report(ctx, entries, *, fixed, patches=None, skipped_patches=None, generators=None):
    catalog = load_json(ctx.catalogue)
    active = ordered_mods(ctx.profile_dir)
    file_overrides = conflicts.scan_files(_mod(ctx), active, gd(catalog, "file_winners"))
    plugin_result = conflicts.scan_plugins(ctx.mo2, ctx.game, ctx.profile_dir, active)
    proposed, skipped_priority = priority_order(active, entries)
    return {
        "schema": "modops.minimal-conflicts.v1", "profile": ctx.profile, "generated_at": now(), "fixed": bool(fixed),
        "mod_order": active, "proposed_mod_order": proposed, "skipped_priority": skipped_priority,
        "file_overrides": file_overrides, "unexpected_file_wins": sum(bool(x["unexpected"]) for x in file_overrides),
        "plugin_issues": plugin_result["issues"], "record_conflicts": plugin_result["record_conflicts"],
        "record_counts": plugin_result["record_counts"], "selected_patches": [p["name"] for p in patches or []],
        "skipped_patches": skipped_patches or [], "generators": generators or {},
    }
def run_conflicts(ctx, entries, *, fix=False, wait_seconds=None):
    _req(isd(profile := ctx.profile_dir) and isf(profile / "modlist.txt"), "MO2 profile/modlist not found")
    patches, skipped = patch_entries(ctx, [e["name"] for e in entries if isd(_mod(ctx, e["name"]))])
    existing = {cfk(e, "name") for e in entries}
    all_entries = [*entries, *(p for p in patches if cfnin(p["name"], existing))]
    if not fix:
        write_json(profile / "modops-conflicts.json", (report := conflicts_report(ctx, all_entries, fixed=False, patches=patches, skipped_patches=skipped)))
        return _log_ret('[conflicts] {} file overrides, {} record conflicts (report only)'.format(vl(report, 'file_overrides'), vl(report,
                'record_conflicts')), (all_entries, report))
    require_owned_profile(ctx)
    _req(is_list(dirty := gl(load_json(ctx.catalogue), "dirty_plugins")), "catalogue dirty_plugins must be a list")
    if is_list(loot_dirties := _json_dict(_pf(ctx, "modops-loot.json")).get("dirty_plugins")): dirty = _ul([*dirty, *loot_dirties])
    locations = plugin_paths(ctx.mo2, ctx.game, ordered_mods(profile))
    (touched := [p["name"] for p in patches if nisd(_mod(ctx, p["name"]))]).extend(prov for n in dirty if (prov := g2(locations, cf(n), "provider")))
    touched.append(CLEAN_MASTERS_MOD)
    snap = snapshot(ctx, mods=suniq(touched))
    try:
        if missing := [p for p in patches if nisd(_mod(ctx, p["name"]))]:
            verified = acquire(ctx, missing, wait_seconds=wait_seconds)
            for row in missing: install_one(ctx, row, verified[row["name"]])
            write_profile(ctx, all_entries)
        changed, _ = reapply_priority(ctx, all_entries, fix=True)
        official = {n.casefold() for n in modops_vfs_engine.OFFICIAL_CLEAN_MASTERS}
        output = {"priority_reordered": changed, "clean_masters": clean_official_masters(ctx), "xedit": run_quick_auto_clean(ctx, [p for p in dirty if cf(p) not in official], ordered_mods(profile)),}
        write_json(profile / "modops-conflicts.json", (report := conflicts_report(ctx, all_entries, fixed=True, patches=patches, skipped_patches=skipped, generators=output)))
        discard_spent(ctx)  # not before: the rollback below removes the patches again
        return _log_ret('[conflicts] {} file overrides, {} record conflicts; {} selected catalogue patches'.format(vl(report, 'file_overrides'),
                vl(report, 'record_conflicts'), len(patches)), (all_entries, report))
    except Exception:
        restore(snap)
        raise
def run_conflicts_command(args):
    run_conflicts((ctx := Context(args)), read_catalogue(ctx), fix=args.fix, wait_seconds=args.wait_seconds)
    return 0
def ensure_engine_part2(ctx):
    if not (archive := os.environ.get("MODOPS_ENGINE_PART2_ARCHIVE")):
        if ctx.game and isf(ctx.game / "d3dx9_42.dll"): return False
        return _log_ret("[baseline] Engine Fixes Part 2 preloader absent; supply MODOPS_ENGINE_PART2_ARCHIVE and SHA256", False)
    check_hash((source := Path(archive)), gstr(os.environ, "MODOPS_ENGINE_PART2_SHA256"))
    with staging_dir(ctx.game, ".modops-engine-part2-") as out:
        extract(source, out, ctx.seven_zip)
        _req(leq(matches := list(out.rglob("d3dx9_42.dll")), 1), "Engine Fixes Part 2 archive must contain exactly one d3dx9_42.dll")
        if not _root_copy(matches[0], ctx.game / "d3dx9_42.dll"): return False
    return _log_ret("[baseline] installed verified Engine Fixes preloader in game root", True)
def _grass_safety_failure(error):
    pending = [error]
    seen = set()
    while pending:
        if id((cur := pending.pop())) not in seen:
            seen.add(id(cur))
            if isinstance(cur, modops_stability.GrassSafetyError): return True
            pending.extend(c for c in (cur.__cause__, cur.__context__) if c)
    return False
def run_scale_command(args):
    from modops_stability import baseline_status, capacity, crash_capture_preflight, disk_preflight, grass_precache, hardware_report, loot_sort, skse_scan, tune
    ctx = Context(args)
    command = args.command
    _req(command not in _QT46 or isd(ctx.profile_dir), "MO2 profile does not exist")
    if command == "tune" or (command in _QT45 and args.fix): require_owned_profile(ctx)
    if command == "loot":
        modops_worldqa.restore_stale_overrides(ctx.profile_dir)
    if command == "compat":
        plugin_gate(ctx, fix=False)
        result = modops_vfs_engine.compat(ctx, fix=args.fix)
        print(modops_vfs_engine.compat_summary(result))
        for row in (row for row in result["mods"] if veq(row, "verdict", "DOES_NOT_FIT")): print('  DOES_NOT_FIT: {}: {}'.format(row['name'], row['reason']))
        if args.fix: print("[compat] quarantined: " + (jc(result["disabled"]) or "none"))
        return 1 if result.get("report_write_errors") else _log_ret('[compat] reports: {}; {}'.format(ctx.profile_dir / 'modops-compat.json',
                ctx.profile_dir / 'modops-compat.md'), 0)
    if command == "capacity": result = capacity(ctx, fix=args.fix)
    elif command == "tune": result = go_c1(ctx) if gaf(args, "c1") else go_readback(ctx) if gaf(args, "readback") else _tune_with_runtime(ctx,
            fps=args.fps, vrr=args.vrr, dry_run=args.dry_run)
    elif command == "skse-scan": result = skse_scan(ctx, fix=args.fix)
    elif command == "loot":
        result=loot_sort(ctx,provision=not args.no_provision)
        lock_lod_order(ctx)
        _wpf(ctx, "modops-loot.json", result)
    elif command == "grass":
        write_json(ctx.profile_dir / "modops-grass-status.json", {"status": "SKIPPED", "reason": "grass evidence refresh in progress", "runtime_evidence": "UNVERIFIED"})
        try: result = grass_precache(ctx, execute=args.execute, timeout_seconds=int(_scale(ctx).get("grass_timeout_seconds", 10800)))
        except (ValueError, OSError, subprocess.TimeoutExpired) as exc:
            if _grass_safety_failure(exc): raise
            result = {"status": "SKIPPED", "reason": str(exc)}
        result["runtime_evidence"] = "UNVERIFIED"
        _wpf(ctx, "modops-grass-status.json", result)
        print("[grass] offline FasterNGIO cache evidence only; runtime UNVERIFIED")
        if args.execute and gin(result, "status", _QT44): return _log_ret(_jdump(result), 1)
    elif command == "baseline": result = baseline_status(ctx, read_catalogue(ctx))
    elif command == "preflight": result = {"hardware": hardware_report(ctx), "disk": disk_preflight(ctx, read_catalogue(ctx)), "crash_capture": crash_capture_preflight(ctx)}
    else: raise ModopsError("unknown stability command")
    print(_jdump(result))
    fail = ((command == "capacity" and result.get("over_capacity"))
            or (command == "baseline" and nv(result, "ready"))
            or (command == "tune" and gaf(args, "readback") and veq(result, "status", "FAIL"))
            or (command == "tune" and gaf(args, "c1") and vne(result, "status", "PASS")))
    return 1 if fail else 0
def _conflict_patch_rows(ctx, plugins, mod=None, own=None, *, append_mod=False):
    mod = mod or cp.MOD_NAME
    name = mod.casefold()
    profile = ctx.profile_dir
    rows = _lines(modlist) if isf(modlist := profile / "modlist.txt") else []
    def is_mine(l): return l[:1] in "+-" and _scf(l[1:]) == name
    mine = [(i, l) for i, l in enumerate(rows) if is_mine(l)]
    enabled = bool(plugins) and (not mine or sub2(mine, 0, 1).startswith("+"))
    mod_rows = [l for i, l in enumerate(rows) if not is_mine(l) or (plugins and i == sub2(mine, 0, 0))]
    if plugins and not mine: mod_rows.append("+" + mod) if append_mod else mod_rows.insert(next((i for i, l in enumerate(mod_rows) if nsw(l, "#")),
            len(mod_rows)), "+" + mod)
    updates = {"modlist.txt": mod_rows}
    ours = {p.casefold() for p in plugins} | (own or {cp.part_name(n).casefold() for n in range(1, 33)})
    for filename, star in _QT43:
        path = profile / filename
        kept = [l for l in (_lines(path) if isf(path) else []) if _row_key(l) not in ours]
        if enabled:
            def tail_row(l): return _scf(l.strip().lstrip("*")).startswith(_PATCH_TAIL_PREFIXES)
            idxs = [i for i, l in enumerate(kept) if _is_row(l)]
            tail = normal[-1] + 1 if (normal := [i for i in idxs if not tail_row(kept[i])]) else next((i for i in idxs if tail_row(kept[i])), len(kept))
            kept[tail:tail] = [star + p for p in plugins]
        updates[filename] = kept
    for filename, lines in updates.items():
        text = jn(lines) + "\n"
        path = profile / filename
        if nisf(path) or path.read_text("utf-8-sig") != text: write_text(path, text)
    return enabled
def retire_leveled_merge(ctx):
    import modops_leveled as lv
    folder = _mod(ctx, lv.MOD_NAME)
    plugin = lv.OUTPUT_NAME.casefold()
    profile = ctx.profile_dir
    profile_files = _QT41
    rows_present = any((p := profile / fn).is_file() and any(cfin(l.strip().lstrip("+-*").strip(), (lv.MOD_NAME.casefold(),
            plugin)) for l in _lines(p)) for fn in profile_files)
    owned = bool(_owned_receipt(folder, lv.RECEIPT_NAME, lv.RECEIPT_SCHEMA, lv.MOD_NAME))
    if isd(folder) and nsym(folder) and not owned: print(f"[conflict-patch] {lv.MOD_NAME} is not an owned folder; left in place")
    if not owned and not rows_present: return False
    if owned:
        snapshot(ctx, mods=[lv.MOD_NAME])
        _rmtree(folder)
    for fn in profile_files:
        if isf(path := profile / fn):
            lines = _lines(path)
            target = lv.MOD_NAME.casefold() if fn == "modlist.txt" else plugin
            kept = [l for l in lines if not (_is_row(l) and _scf(l.strip().lstrip("+-*")) == target)]
            if kept != lines: write_text(path, jn(kept) + "\n")
    for stale in _QT42: unlink_ok(profile / stale)
    return _log_ret(f"[conflict-patch] retired the old {lv.MOD_NAME} mod and plugin", True)
def generate_conflict_patch(ctx, entries=None):
    import modops_bashtags as bt
    switch = gt1(as_dict(as_dict(_cat_dict(ctx)).get("scale")), "conflict_patch")
    receipt = _owned_receipt((output := _mod(ctx, cp.MOD_NAME)), cp.RECEIPT_NAME, cp.RECEIPT_SCHEMA, cp.MOD_NAME, strict=True)
    if _dry(ctx): return _log_ret("[conflict-patch] dry run; skipped", {"status": "DRY_RUN"})
    retire_leveled_merge(ctx)
    if switch is False:
        if isd(output): _rmtree(output)
        _conflict_patch_rows(ctx, [])
        return _log_ret("[conflict-patch] disabled by scale.conflict_patch", {"status": "DISABLED"})
    visible = conflicts.plugin_paths(ctx.mo2, ctx.game, (enabled := [m for m in conflicts.ordered_mods(ctx.profile_dir) if cfne(m, cp.MOD_NAME.casefold())]))
    ours = {cp.part_name(n).casefold() for n in range(1, 33)}
    active = [p for p in tr.active_plugins(ctx.profile_dir) if cfnin(p, ours)]
    names = []
    seen = set()
    for plugin in (plugin for plugin in [*BASE_MASTERS, *active] if cfnin(plugin, seen)):
        seen.add(plugin.casefold())
        names.append(plugin)
    order = [p for p in conflicts.effective_load_order(names, visible, implicit=tr._implicit_plugins(ctx)) if cfin(p, visible) and cfnin(p, ours)]
    masterlist = None
    masterlist_sha = None
    pin_info = {}
    pin = modops_stability.LOOT_MASTERLIST_PIN
    mpath = ctx.tools / 'loot-data/games/Skyrim Special Edition/masterlist.yaml'
    import modops_compat_patches as _cmp
    ml_real = bt.load_masterlist is _cmp._ORIG_LOAD_ML
    cpath = (m2(ctx, 'modops/tool-inputs/masterlist-parsed.marshal')) if ga(ctx, "mo2") else None
    if isf(mpath):
        if ml_real:
            if cfeq(d := hash_file(mpath), cf(pin["sha256"])): masterlist_sha = d
            else: print('[conflict-patch] masterlist not used: MasterlistError: masterlist sha256 {} does not match the pin {}'.format(d, pin['sha256']))
        else:
            try: masterlist_sha = (masterlist := bt.load_masterlist(mpath, pin["sha256"])).sha256
            except (bt.MasterlistError, OSError, ValueError, KeyError) as exc: print(f"[conflict-patch] masterlist not used: {type(exc).__name__}: {exc}")
    if masterlist_sha and (pin_info := cp.masterlist_pin_info(pin)).get("stale"):
        print(f"[conflict-patch] warning: masterlist pin is {pin_info['age_days']} day(s) old")
    hashes = _json_dict((cache_file := _pf(ctx, "modops-conflict-patch-hashes.json")))
    before, generated = dict(hashes), set(conflicts.generator_owners(_mod(ctx),
            mods=enabled)) | set(conflicts.GENERATOR_PLUGIN_NAMES) | {p.casefold() for p in order if cf_start(p, "modops - ")}
    data_roots = ([Path(ctx.game, "Data")] if ga(ctx, "game") else []) + [_mod(ctx, m) for m in enabled]
    vfs_roots = list(reversed(data_roots))
    excluded = {g for g in generated if nsw(g, "modops - ")}
    listed = [p for p in gl(receipt, "plugins") if is_text(p)]
    marks_cp = _json_dict(_pf(ctx, "modops-tool-marks.json"))
    stale_mark = isf(_pf(ctx, "modops-tool-marks.json")) and ng(marks_cp, "conflict_patch")
    fast_fp = cp.fingerprint(order, visible, masterlist_sha, switch is not False, cache=hashes, exclusions=excluded, roots=vfs_roots)
    def _current_if_intact(probes=None):
        if nisd(output): return
        stray = [p.name for p in output.iterdir() if isf(p) and _suf(p) in _PLUGIN_EXTS and p.name not in listed]
        files = gd(receipt, "files")
        intact = not stray and files.keys() >= {*listed} and all(isf(output / p) and sha256(output / p) == h for p, h in files.items())
        if not (intact and (listed or geq(receipt, "plugins", []))): return
        upd = {}
        if gne(receipt, "masterlist", pin_info): upd["masterlist"] = pin_info
        if ml_real and gne(receipt, "fast_fp", fast_fp): upd["fast_fp"] = fast_fp
        if ml_real and probes is not None and gne(receipt, "tag_probes", probes): upd["tag_probes"] = probes
        if upd:
            receipt.update(upd)
            write_json(output / cp.RECEIPT_NAME, receipt)
        if listed:
            _conflict_patch_rows(ctx, listed)
            print('[conflict-patch] current: {} record(s) in {} plugin(s)'.format(g0(receipt, 'records'), len(listed)))
            return record_tool(ctx, "conflict-patch", "CURRENT", "inputs and plugin hashes unchanged",
                               ret={"status": "CURRENT", "records": g0(receipt, "records"), "masterlist": pin_info})
        _conflict_patch_rows(ctx, [])
        print("[conflict-patch] current: nothing to patch")
        return record_tool(ctx, "conflict-patch", "CURRENT", "inputs unchanged; nothing to patch",
                           ret={"status": "CURRENT", "records": 0, "masterlist": pin_info})
    if (ml_real and not stale_mark and geq(receipt, "fast_fp", fast_fp)
            and cp.probes_match(receipt.get("tag_probes"), data_roots, ga(ctx, "game"))):
        if sorted(Path(k).name for k in {**before, **hashes} if gne(before, k, hashes.get(k))): write_json(cache_file, hashes)
        if (cur := _current_if_intact()) is not None: return cur
    if masterlist is None and masterlist_sha and isf(mpath):
        try: masterlist = _cmp._load_masterlist(mpath, pin["sha256"], cpath)
        except (bt.MasterlistError, OSError, ValueError, KeyError) as exc: print('[conflict-patch] masterlist not used: {}: {}'.format(type(exc).__name__, exc))
    facts = cp.RecordingFacts(data_roots, ga(ctx, "game"))
    tagger = cp.Tagger(order, visible, masterlist, facts)
    fingerprint = cp.fingerprint(order, visible, masterlist_sha, switch is not False,
                                 cache=hashes, exclusions=excluded, tags=tagger.tags, roots=vfs_roots)
    if moved := sorted(Path(k).name for k in {**before, **hashes} if gne(before, k, hashes.get(k))): write_json(cache_file, hashes)
    if not stale_mark and geq(receipt, "fingerprint", fingerprint):
        if (cur := _current_if_intact(facts.probes)) is not None: return cur
    record_tool(ctx, "conflict-patch", "RAN",
            "no receipt" if not receipt else (f"{len(moved)} input(s) changed, first: {moved[0]}" if moved
                    else "load order, rules or Bash Tags changed") if gne(receipt, "fingerprint", fingerprint) else "output missing or changed")
    summary = cp.summarize((result := cp.run(order, visible, generated, tagger.tags)))
    fix_rows = gl(result, "vmad_fixes")
    fix_skipped = [r for r in fix_rows if geq(r, "status", cp.FIX_SKIPPED)]
    summary.update(vmad_fix={"configured": len(fix_rows), "skipped": len(fix_skipped), "invariant": not fix_skipped}, masterlist=pin_info)
    owner_type = result.get("owner_type") or cp.type_lookup(sub2(result, "analysis", "meta"))
    data_parts = [(info["name"], data, info) for num, items in enumerate(result["parts"], 1) for data, info in (cp.build_plugin(items, order, visible, num),)]
    summary["masters"] = {n: vl(info, "masters") for n, _d, info in data_parts}
    def hide():
        if text := cp.hidden_ini(result.get("hidden")): write_text(output / 'BaseObjectSwapper/ModOps - Conflict Patch_SWAP.ini', text)
        return _tree_hashes(output)
    if not data_parts:
        if isd(output): _rmtree(output)
        output.mkdir(parents=True)
        files = hide()
        write_json(output / cp.RECEIPT_NAME, mkd('schema mod fingerprint fast_fp tag_probes masterlist plugins files records summary',
            cp.RECEIPT_SCHEMA, cp.MOD_NAME, fingerprint, fast_fp, facts.probes, pin_info, [], files, 0, summary,
        ))
        _wpf(ctx, "modops-conflict-patch.json", summary)
        _conflict_patch_rows(ctx, [])
        return _log_ret("[conflict-patch] nothing to patch; no plugin", {"status": "EMPTY", "records": 0, "masterlist": pin_info})
    with inherited_temp_dir(ctx.mo2, ".modops-cpatch-") as temp:
        for name, data, info in data_parts:
            (staged := Path(temp, name)).write_bytes(data)
            cp.validate_plugin(staged, info, order, visible, owner_type, meta=sub2(result, "analysis", "meta"), roots=cp._vfs_roots(tagger),
                    tables=result.get("string_tables"))
        if isd(output): _rmtree(output)
        output.mkdir(parents=True)
        for name, _d, _i in data_parts: shutil.copy2(Path(temp, name), output / name)
        files = hide()
    names_out = [n for n, _d, _i in data_parts]
    records = sum(info["records"] for _n, _d, info in data_parts)
    write_json(output / cp.RECEIPT_NAME, mkd('schema mod fingerprint fast_fp tag_probes masterlist plugins files records summary',
        cp.RECEIPT_SCHEMA, cp.MOD_NAME, fingerprint, fast_fp, facts.probes, pin_info, names_out, files, records, summary,
    ))
    _conflict_patch_rows(ctx, names_out)
    _wpf(ctx, "modops-conflict-patch.json", summary)
    age_note = f"; masterlist pin {pin_info['age_days']} day(s) old" if gok(pin_info, "age_days") else ""
    return _log_ret('[conflict-patch] generated: {} record(s), {} plugin(s); {} skipped{}'.format(records, len(names_out), summary['skipped'],
            age_note), {"status": "GENERATED", "records": records, "masterlist": pin_info})
def go_conflict_patch(ctx, entries=None):
    try: result = generate_conflict_patch(ctx, entries)
    except Exception as exc:
        print('[conflict-patch] warning: patch failed: {}: {}'.format(type(exc).__name__, exc))
        try:
            if _deactivate_plugins(ctx.profile_dir, {cp.part_name(n).casefold() for n in range(1, 33)}): print("[conflict-patch] deactivated the conflict patch plugin(s) after the failure")
        except Exception as err: print(f"[conflict-patch] warning: could not deactivate the plugin(s): {err}")
        _fail_tool(ctx, "conflict_patch")
        result = {"status": "FAILED", "reason": str(exc)}
    if (report := _rep(ctx)) is not None and is_dict(result):
        fp = read_json_or(_mod(ctx, cp.MOD_NAME, cp.RECEIPT_NAME), {})
        report["conflict_patch"] = {"status": result.get("status"), "fingerprint": fp.get("fingerprint") if is_dict(fp) else None}
    return result
def go_classic_mcm(ctx):  # Q2: MCM GLOB overrides in one ESL-flagged .esp, rewritten only when its bytes change
    import modops_classic_mcm as cm
    if _dry(ctx): return _log_ret("[classic-mcm] dry run; skipped", {"status": "DRY_RUN"})
    folder = _mod(ctx, cm.CLASSIC_MOD_NAME)
    own = {cm.CLASSIC_ESP_NAME.casefold()}
    data = None
    active = [p for p in tr.active_plugins(ctx.profile_dir) if cfnin(p, own)]
    wanted = [{**g, "formid": int(g["formid"],
            16)} for row in load_json(ROOT / 'config/runtime-settings-presets.json')["classic_papyrus_mcms"] for g in gl(row,
                    "globals") if cfin(g["master"], {p.casefold() for p in active})]
    try:
        if wanted:
            visible = conflicts.plugin_paths(ctx.mo2, ctx.game, conflicts.ordered_mods(ctx.profile_dir))
            data = cm.compile_classic_glob_espfe(SimpleNamespace(load_order=active), {"globals": wanted},
                    read_master=lambda n: Path(sub2(visible, n.casefold(), "path")).read_bytes(), dry_run=True)["bytes"]
    except Exception as exc: print('[classic-mcm] warning: {}: {}; plugin removed'.format(type(exc).__name__, exc))
    status = "OFF" if not data else "CURRENT" if isf(esp := folder / cm.CLASSIC_ESP_NAME) and esp.read_bytes() == data else "GENERATED"
    if status == "GENERATED": cm._commit(folder, {cm.CLASSIC_ESP_NAME: data})
    elif status == "OFF":
        if isd(folder): unlink_ok(folder / cm.CLASSIC_ESP_NAME)
        elif ga(ctx, "catalogue") and isf(ctx.catalogue) and (cat := load_json(ctx.catalogue)) and any(is_dict(e) and cf(gs(e,
                "name")) == cm.CLASSIC_MOD_NAME.casefold() for e in (cat.get("entries") or cat.get("mods") or ())): mkdirs(folder)
    _conflict_patch_rows(ctx, [cm.CLASSIC_ESP_NAME] if data else [], cm.CLASSIC_MOD_NAME, own, append_mod=True)
    count = len(wanted) if data else 0
    return _log_ret('[classic-mcm] {}: {} global override(s)'.format(status, count), {"status": status, "globals": count})
CHT_FILL_RECEIPT = ".modops-cht-fill.json"
CHT_FILL_PARK = "parked-cht-fill"
def park_rebuilt_cht_fill(ctx, snap):
    park = Path(backup, CHT_FILL_PARK) if (backup := ga(ctx, "backup")) else None
    rec, folder = next((r for r in gl(load_json(Path(snap, "manifest.json")), "records") if geq(r, "root", "mods") and cf(gs(r,
            "rel")) == tr.FILL_MOD.casefold()), None), _mod(ctx, tr.FILL_MOD)
    if park is None or rec is None or nv(rec, "exists") or not _generator_output_current(folder): return
    reports = (receipt := load_json(folder / CHT_FILL_RECEIPT)).get("report_outputs")
    reports_dir = _pf(ctx, "modops-translate")
    if (ng(receipt,
            "fingerprint") or ndict(reports) or set(reports) != set(CHT_FILL_REPORTS) or any(nisf(reports_dir / n) or sha256(reports_dir / n) != d
                    for n, d in reports.items())): return
    for path in ((stage := park.with_name(park.name + ".tmp")), park):
        if exi(path): _rmtree(path)
    (stage / "reports").mkdir(parents=True)
    for report in CHT_FILL_REPORTS: shutil.copy2(reports_dir / report, stage / "reports" / report)
    shutil.copytree(folder, stage / "output")
    os.replace(stage, park)
    return park
def _face_forward_plugins(ctx, faceforward):
    rec = read_json_or(_mod(ctx, faceforward.MOD, faceforward.RECEIPT))
    raw = rec.get("plugins") if is_dict(rec) else None
    return ([p.strip() for p in raw if is_text(p) and p.strip()] if is_list(raw) else []) or [faceforward.PLUGIN]
def generate_cht_fill(ctx):
    import copy, modops_closure, modops_faceforward as _ff, modops_model_translate as model_translate, modops_owner_terms
    from modops_stability import FULL_LIMIT, LIGHT_LIMIT
    name = tr.FILL_MOD
    output = _mod(ctx, tr.FILL_MOD)
    schema = "modops.cht-fill-receipt.v1"
    reports_dir = _pf(ctx, "modops-translate")
    _req(not _is_link(reports_dir), "CHT report directory must not be a link")
    _req(nexi(reports_dir) or isd(reports_dir), "CHT report path is not a directory")
    for rep in CHT_FILL_REPORTS:
        p = reports_dir / rep
        _req(nsym(p) and (nexi(p) or isf(p)), f"unsafe CHT report path: {p}")
    receipt = _owned_receipt(output, CHT_FILL_RECEIPT, schema, name, strict=True)
    originals = {n: (_pf(ctx, n)).read_bytes() if isf(_pf(ctx, n)) else None for n in _QT41}
    old_names = ({ncf(p) for p in output.iterdir() if p.is_file() and cfin(p.suffix,
            _PLUGIN_EXTS)} if output.is_dir() else set()) | {cf(p) for p in gl(receipt, "plugins") if is_text(p)}
    def raw_lines(n): return originals[n].decode("utf-8-sig").splitlines() if originals[n] is not None else []
    mod_lines = [l for l in raw_lines("modlist.txt") if _mod_key(l) != name.casefold()]
    def strip_old(rows): return [l for l in rows if _row_key(l) not in old_names]
    plugin_lines = strip_old(raw_lines("plugins.txt"))
    load_lines = strip_old(raw_lines("loadorder.txt"))
    with inherited_temp_dir(ctx.mo2, ".modops-cht-") as temp:
        temp, view = Path(temp), copy.copy(ctx)
        view.profile_dir = temp / "profile"
        view.profile_dir.mkdir()
        ff_owned = _ff.owned(_mod(ctx, _ff.MOD))
        ff_plugins = _face_forward_plugins(ctx, _ff) if ff_owned else []
        view_drop = [_ff.MOD] if ff_owned else []
        view_drop_plugins = ff_plugins
        drop_keys = {n.casefold() for n in view_drop}
        write_text(view.profile_dir / "modlist.txt", jn((l for l in mod_lines if _mod_key(l) not in drop_keys)) + "\n")
        synth_only = ({p.casefold() for p in view_drop_plugins} - set(conflicts.plugin_paths(ctx.mo2, ctx.game, conflicts.ordered_mods(view.profile_dir))) if view_drop else set())
        ff_tail_keys = {p.casefold() for p in ff_plugins} & synth_only
        view_plugins = [l for l in plugin_lines if _row_key(l) not in synth_only]
        view_load = [l for l in load_lines if _row_key(l) not in synth_only]
        for fn, rows in (("plugins.txt", view_plugins), ("loadorder.txt", view_load)): write_text(view.profile_dir / fn, jn(rows) + "\n")
        for fn in ("Skyrim.ini", "SkyrimCustom.ini", "initweaks.ini", tr.STALE_RECEIPT):
            if isf(src := _pf(ctx, fn)): shutil.copy2(src, view.profile_dir / fn)
        enabled = conflicts.ordered_mods(view.profile_dir)
        active = tr.active_plugins(view.profile_dir)
        visible = conflicts.plugin_paths(ctx.mo2, ctx.game, enabled)
        official = implicit_game_plugins(ctx)
        listed = {_row_key(l) for l in view_plugins}
        implicit = {p.casefold() for p in official if cfnin(p, listed) and cfin(p, visible)}
        if extras := [p for p in official if cfin(p, implicit) and cfnin(p,
                {m.casefold() for m in BASE_MASTERS})]: write_text(view.profile_dir / "plugins.txt", jn([*("*" + p for p in extras), *view_plugins]) + "\n")
        paths = {}
        pending = {}
        def add(label, p): return pending.__setitem__(label, p)
        def flush(): return (paths.update(zip(pending, _sha256_many(pending.values()))), pending.clear())
        for label, folder in ((label, folder) for label, folder in ([("Data", ctx.game / "Data")] if ctx.game else []) + [("mods/" + m, _mod(ctx, m)) for m in enabled] if folder.is_dir()):
            for p in (p for p in sorted(folder.iterdir()) if isf(p) and _suf(p) in _PLUGIN_EXTS): add(label + "/" + p.name, p)
        for chain in tr.resource_providers(ctx.mo2, enabled).values():
            for mod, p in chain: add((f"overwrite/{relp(p, m2(ctx, 'overwrite'))}" if mod == "(overwrite)" else 'mods/{}/{}'.format(mod, relp(p, mp(ctx,
                    mod)))), p)
        flush()
        try: model_translate.sync_hand_dictionary(ctx, ctx.profile_dir, ROOT / 'config/cht-dictionary.json')
        except Exception as exc: print("[cht] hand dictionary sync skipped: " + type(exc).__name__)
        add("dictionary",
            (dictionary := learned if isf(learned := ctx.profile_dir / model_translate.LEARNED_FILE) else ROOT / 'config/cht-dictionary.json'))
        view.official_cache = ctx.profile_dir / model_translate.OFFICIAL_FILE
        if ctx.game: add("game/Skyrim.ccc", ctx.game / "Skyrim.ccc")
        for module in (tr, conflicts, modops_closure, modops_owner_terms, modops_lstring, modops_vfs_engine):
            add("implementation/" + Path(module.__file__).name, Path(module.__file__))
        add("config/cht-japanese-source.json", tr.JAPANESE_SOURCE_PATH)
        add("profile/" + model_translate.OFFICIAL_FILE, _pf(ctx, model_translate.OFFICIAL_FILE))
        flush()
        ini_inputs = sub2(pipeline_inputs := tr.cht_pipeline_inputs(view, dictionary_path=dictionary), "runtime", "ini_inputs")
        for fn in _QT40:
            if (tmp_ini := str(view.profile_dir / fn)) in ini_inputs: ini_inputs[str(_pf(ctx, fn))] = ini_inputs.pop(tmp_ini)
        inputs = mkd('profile output_path enabled_low_first active_plugins implicit_game_plugins files pipeline conflict_patch', ctx.profile,
                str(output.resolve()), pipeline_inputs["enabled_low_first"], suniq(active), [p for p in official if cfin(p,
                        implicit)], paths, pipeline_inputs, tr.conflict_patch_inputs(visible, active))
        fingerprint = sha256_json(inputs)
        norm = (lambda s: s.casefold()) if os.name == "nt" else (lambda s: s)
        valid_names = {tr.FILL_NAME.casefold()} | {'{} - {}.esp'.format(Path(tr.FILL_NAME).stem, lbl).casefold() for a in (*active,
                *official) for lbl in (Path(a).stem, a)}
        def cache_ok(rec, root, rep_root):
            expected = rec.get("outputs")
            plgs = rec.get("plugins")
            rep_exp = rec.get("report_outputs")
            if not (is_dict(expected) and expected and is_list(plgs) and is_dict(rep_exp) and set(rep_exp) == set(CHT_FILL_REPORTS)
                    and all(is_text(k) for k in expected) and all(is_text(p) for p in plgs) and _plain_dir(root) and _plain_dir(rep_root)): return False
            if any(map(_is_link, (*(ents := list(root.rglob("*"))), *rep_root.rglob("*")))): return False
            keep = [(k, p) for p in ents if isf(p) and (k := norm(relp(p, root))) not in (CHT_FILL_RECEIPT, "meta.ini")]
            actual = dict(zip((k for k, _ in keep), _sha256_many(p for _, p in keep)))
            exp_n = {norm(k): v for k, v in expected.items()}
            ps = {norm(p) for p in plgs}
            res_ok = lambda k: next(
                (cf_end(k, tuple(e)) for p, e in _CHT_RES_EXTS if cf_start(k, p)),
                "/" not in k and cf_end(k, "_desc.ini"),
            )
            if not (leq(exp_n, len(expected)) and actual == exp_n and leq(ps, len(plgs)) and all(Path(p).name == p and cfin(p,
                    valid_names) and ((cfeq(p, tr.FILL_NAME.casefold())) if leq(plgs, 1) else (cfne(p,
                            tr.FILL_NAME.casefold()))) for p in plgs) and ps == {k for k in actual if "/" not in k and cf_end(k,
                                    _QT926)} and all(k in ps or (ps and k == norm(tr.SOURCE_RECEIPT_NAME)) or res_ok(k)
                                            for k in actual) and all((rep_root / p).is_file() and sha256(rep_root / p) == d for p,
                                                    d in rep_exp.items())): return False
            try:
                sf = load_json(rep_root / "cht-fill-summary.json")["fill"]
                s_plg = [Path(r["path"]).name for r in sf["files"]]
                s_res = sf["resource_files"]
                sr_ok = (not s_plg) or (is_dict(sr := load_json(root / tr.SOURCE_RECEIPT_NAME)) and geq(sr, "schema",
                        tr.SOURCE_RECEIPT_SCHEMA) and is_dict(fills := sr.get("fills")) and leq(fills,
                                len(ps)) and {norm(p) for p in fills} == ps and all(is_dict(v) and is_list(v.get("entries")) and geq(v, "sha256",
                                        actual.get(norm(p))) for p, v in fills.items()))
                return s_plg == plgs and sr_ok and ({norm(p) for p in s_plg} | {norm(r["relative"]) for r in s_res} | ({norm(tr.SOURCE_RECEIPT_NAME)}
                        if s_plg else set())) == set(actual) and all(geq(actual, norm(r["relative"]), r.get("sha256")) for r in s_res)
            except _E_OVKTA: return False
        mark_cht = _rpf(ctx, "modops-tool-marks.json", {})
        stale_mark = is_dict(mark_cht) and bool(mark_cht) and ng(mark_cht, "cht_fill")
        cached = not stale_mark and geq(receipt, "fingerprint", fingerprint) and cache_ok(receipt, output, reports_dir)
        was = gmap(receipt, "inputs")
        def diff(old, new): return [k for k in sorted({*old, *new}) if sha256_json(old.get(k)) != sha256_json(new.get(k))]
        why = "; ".join(f"changed {label}: " + jc(ks[:8]) + (f" (+{len(ks) - 8} more)" if lgt(ks, 8) else "") for label, ks in (("keys", diff(was,
            inputs)), ("files", diff(gmap(was, "files"), paths))) if ks)
        record_tool(ctx, "CHT fill", "CURRENT" if cached else "RAN",
                "inputs and output files unchanged" if cached else "tour repair requested" if stale_mark else "no receipt" if ng(receipt,
                        "fingerprint") else "input fingerprint changed; " + why if gne(receipt, "fingerprint", fingerprint) else "output missing or changed")
        parked = None
        if not cached and not stale_mark and (bkp := ga(ctx, "backup")) and _plain_dir(Path(bkp)) and _plain_dir(pdir := Path(bkp,
            CHT_FILL_PARK)) and _plain_dir(pout := pdir / "output") and _plain_dir(prep_dir := pdir / "reports") and not _is_link(pout / CHT_FILL_RECEIPT):
            with suppress(OSError, ValueError, AttributeError):
                if geq(prec := load_json(pout / CHT_FILL_RECEIPT), "schema", schema) and geq(prec, "mod", name) and geq(prec, "fingerprint",
                        fingerprint) and cache_ok(prec, pout, prep_dir): parked = prec
        package = temp / "package"
        if cached: plugins, candidate = receipt["plugins"], output
        elif parked is not None:
            park = Path(ctx.backup, CHT_FILL_PARK)
            shutil.copytree(park / "output", package, ignore=lambda f, ns: [n for n in ns if norm(n) in (CHT_FILL_RECEIPT, "meta.ini")] if Path(f) == park / "output" else [])
            shutil.copytree(park / "reports", (reports := temp / "reports"))
            plugins = list(parked["plugins"])
            candidate = package
        else:
            work = temp / "pipeline"
            result = tr.cht_pipeline(view, out_dir=work, dictionary_path=dictionary)
            package.mkdir()
            plugins = []
            destinations = set()
            fill_root = work / "fill"
            def copy_fill(source_path, relative):
                _req(is_text(relative) and relative and "\\" not in relative and nany((not part or part in _QT907 or vin(part, -1,
                        " .") or any(c in '<>:"|?*' or ord(c) < 32
                                for c in part) for part in relative.split("/"))), "CHT pipeline returned an unsafe fill path")
                parts = relative.split("/")
                key = relative.casefold()
                _req(key != CHT_FILL_RECEIPT.casefold() and nsw(key,
                        CHT_FILL_RECEIPT.casefold() + "/") and nany((key == o or key.startswith(o + "/") or o.startswith(key + "/")
                                for o in destinations)), "CHT pipeline returned duplicate fill paths")
                source = fill_root.joinpath(*parts)
                _req(Path(source_path) == source, "CHT pipeline returned an unsafe fill path")
                _req(not _is_link(work), "CHT pipeline returned a linked fill path")
                cur = fill_root
                for part in ("", *parts):
                    cur = cur / part if part else cur
                    _req(not _is_link(cur), "CHT pipeline returned a linked fill path")
                _req(isf(source), "CHT pipeline returned a missing fill file")
                target = package.joinpath(*parts)
                mkdirs(target.parent)
                shutil.copy2(source, target)
                destinations.add(key)
                return target
            for row in sub2(result, "fill", "files"):
                _req((src := Path(row["path"])).parent == fill_root and _suf(src) == ".esp", "CHT pipeline returned an unsafe fill path")
                copy_fill(row["path"], src.name)
                plugins.append(src.name)
            for row in sub2(result, "fill", "resource_files"): _req(sha256(copy_fill(row["path"], row["relative"])) == row["sha256"],
                    "CHT pipeline returned a damaged resource")
            if isf(fill_root / tr.SOURCE_RECEIPT_NAME): copy_fill(fill_root / tr.SOURCE_RECEIPT_NAME, tr.SOURCE_RECEIPT_NAME)
            (reports := temp / "reports").mkdir()
            for rep in CHT_FILL_REPORTS: shutil.copy2(work / rep, reports / rep)
            summary = load_json((summary_path := reports / "cht-fill-summary.json"))
            for kind in _QT39:
                rows = sub2(summary, "fill", kind)
                expected_rows = sub2(result, "fill", kind)
                _req(leq(rows, len(expected_rows)), "CHT pipeline report does not match its output")
                for row, exp in zip(rows, expected_rows):
                    _req(veq(row, "path", exp["path"]) and (kind != "resource_files" or veq(row, "relative", exp["relative"])),
                            "CHT pipeline report does not match its output")
                    row["path"] = str(output / (Path(row["path"]).name if kind == "files" else row["relative"]))
            write_json(summary_path, summary)
            candidate = package
        positions = {l.strip().lstrip("*").casefold(): i for i, l in enumerate(load_lines) if _is_row(l)}
        active_keys = [p.casefold() for p in active]
        _req(leq(set(active_keys),
                len(active_keys)) and all(k in positions for k in active_keys) and [positions[k] for k in active_keys] == sorted(positions[k]
                        for k in active_keys), "active plugins and loadorder disagree")
        seen, full, light, base_keys, active_positions = set(), 0, 0, {p.casefold() for p in official}, {p: i for i, p in enumerate(active_keys)}
        for plugin in [*(p for p in official if cfin(p, implicit) or cfin(p, active_keys)), *(p for p in active if cfnin(p, base_keys))]:
            key = plugin.casefold()
            item = visible.get(plugin.casefold())
            _req(item is not None, f"active plugin not found: {plugin}")
            header = tr.plugin_header(item["path"])
            _req(nany((cfnin(m, seen) or (key in active_positions and cfin(m, active_positions) and vge(active_positions, m.casefold(),
                    active_positions[key])) for m in header["masters"])), f"active master order invalid: {plugin}")
            seen.add(key)
            if _suf(item["path"]) == ".esl" or header["esl"]: light += 1
            else: full += 1
        for plugin in plugins:
            _req(Path(plugin).name == plugin and cfnin(plugin, visible), f"fill plugin collides with an existing plugin: {plugin}")
            header = tr.plugin_header(candidate / plugin)
            _req(header["esl"] and nv(header, "localized") and all(cfin(m, seen) for m in header["masters"]),
                    f"fill plugin has invalid flags or inactive masters: {plugin}")
            seen.add(plugin.casefold())
            light += 1
        _req(full <= FULL_LIMIT and light <= LIGHT_LIMIT, 'CHT fill exceeds plugin capacity: full={}, light={}'.format(full, light))
        if not cached:
            write_json(package / CHT_FILL_RECEIPT,
                    mkd('schema mod fingerprint inputs plugins outputs report_outputs', schema, name, fingerprint, inputs, plugins,
                            _tree_hashes(package), {p: sha256(reports / p) for p in CHT_FILL_REPORTS}))
        first_sep = next((l.strip()[1:] for l in mod_lines if _mod_key(l).endswith("_separator")), None)
        LABELS = modops_sort.LABELS
        generated = vl(LABELS, "themes") - 1
        new_separator = None
        updated_mods = list(mod_lines)
        join_first = first_sep is not None and first_sep.startswith(tuple(sub2(LABELS["themes"], generated,
                k) for k in _QT927)) and _separator_managed(_mod(ctx, first_sep))
        ff_first = next((l for l in updated_mods if _mod_key(l) == _ff.MOD.casefold()), None) if ff_owned else None
        ff_mod_rows = [ff_first.strip()] if ff_first and ff_first.strip()[:1] == "+" else []
        if ff_mod_rows: updated_mods = [l for l in updated_mods if _mod_key(l) != _ff.MOD.casefold()]
        head_idx = next((i for i, l in enumerate(updated_mods) if _is_row(l)), len(updated_mods))
        if join_first: updated_mods[head_idx:head_idx] = [*ff_mod_rows, "+" + name]
        else:
            new_separator, _ = _separator_folder(ctx, (generated, ""), ({_low(p) for p in _mod(ctx).iterdir()} | {*map(_mod_key, mod_lines)}))
            updated_mods[head_idx:head_idx] = [*ff_mod_rows, "+" + name, "-" + new_separator.name]
        def tail_rows(rows): return [l for l in rows if _row_key(l) in ff_tail_keys]
        profile_updates = {"modlist.txt": jn(updated_mods) + "\n",
                "plugins.txt": jn([*view_plugins, *("*" + p for p in plugins), *tail_rows(plugin_lines)]) + "\n", "loadorder.txt": jn([*view_load,
                        *plugins, *tail_rows(load_lines)]) + "\n"}
        report_originals = {p: (reports_dir / p).read_bytes() if isf(reports_dir / p) else None for p in CHT_FILL_REPORTS} if not cached else {}
        reports_existed, previous, moved, published, swap_mode = isd(reports_dir), temp / "previous", False, False, None
        try:
            if not cached:
                existed = exi(output)
                swap_mode = _swap_fill_dir(output, package, previous) if existed else "swap"
                moved = existed and swap_mode == "swap"
                if swap_mode == "swap": package.rename(output)
                published = True
                mkdirs(reports_dir)
                for rep in CHT_FILL_REPORTS: write_text(reports_dir / rep, (reports / rep).read_text("utf-8"))
                check_cht_fill_receipt(output, "after-update")
            for fn, text in profile_updates.items(): write_text(_pf(ctx, fn), text)
        except BaseException:
            if new_separator is not None: _rmtree(new_separator)
            for rep, data in report_originals.items():
                p = reports_dir / rep
                if data is None: unlink_ok(p)
                else:
                    mkdirs(p.parent)
                    p.write_bytes(data)
            if not reports_existed and isd(reports_dir) and nany(reports_dir.iterdir()): reports_dir.rmdir()
            if published: _sync_fill_dir(previous, output) if swap_mode == "inplace" else _rmtree(output)
            if moved: previous.rename(output)
            for fn, data in originals.items():
                p = _pf(ctx, fn)
                unlink_ok(p) if data is None else p.write_bytes(data)
            raise
        if (backup := ga(ctx, "backup")) and exi(park_dir := Path(backup, CHT_FILL_PARK)): _rmtree(park_dir)
        return _log_ret('[cht] {}: {} fill plugin(s)'.format('current' if cached else 'reused parked' if parked is not None else 'generated',
                len(plugins)), {"cached": cached, "plugins": plugins})
_WINDOWS_DEVICE_NAMES = frozenset(n.casefold() for n in _ARCHIVE_RESERVED_NAMES if n.isascii())
def _fill_output_unsafe(output, rel):
    current = output
    for part in rel.split("/"):
        current = current / part
        try: info = os.lstat(current)
        except OSError: return
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400: return "link or reparse point in path"
    if not stat.S_ISREG(info.st_mode): return "not a regular file"
    try: Path(os.path.realpath(current)).relative_to(os.path.realpath(output))
    except ValueError: return "resolves outside the fill folder"
    return
def cht_fill_receipt_mismatches(output, outputs=None, phase=None):
    output = Path(output)
    if outputs is None:
        if ndict(outputs := _json_dict(output / ".modops-cht-fill.json").get("outputs")): return []
    bad = []
    for rel, expected in sorted(outputs.items()):
        path = output / rel
        if phase is not None:
            try: reason = _fill_output_unsafe(output, rel)
            except _E_OV as exc: reason = f"path check failed ({type(exc).__name__})"
            _req(not reason, 'CHT_FILL_RECEIPT_INVALID[{}]: {}: {}'.format(phase, rel, reason))
        try:
            actual = sha256(path)
            info = path.stat()
            detail = 'size={} mtime={} nlink={}'.format(info.st_size, dt.datetime.fromtimestamp(info.st_mtime).isoformat(timespec='seconds'), info.st_nlink)
        except OSError as exc: actual, detail = "MISSING", type(exc).__name__
        if actual != expected: bad.append(mkd('path expected actual detail', rel, expected, actual, detail))
    return bad
def cht_fill_enabled(profile_dir):
    try: rows = _lines(Path(profile_dir, "modlist.txt"))
    except FileNotFoundError: return False
    except _E_OV as exc: raise ModopsError(f"CHT_FILL_RECEIPT_INVALID: modlist.txt unreadable, fill enabled state unknown ({type(exc).__name__})")
    return any(r.strip()[:1] == "+" and _scf(r.strip()[1:]) == "modops - cht fill" for r in rows)
def check_cht_fill_receipt(output, phase, enabled=False):
    output, outputs = Path(output), None
    if enabled or exi(output):
        try: receipt = load_json(output / ".modops-cht-fill.json")
        except _E_OV as exc: raise ModopsError('CHT_FILL_RECEIPT_INVALID[{}]: receipt missing or unreadable ({})'.format(phase, type(exc).__name__))
        outputs = receipt.get("outputs") if is_dict(receipt) else None
        _req(is_dict(receipt) and geq(receipt, "schema", "modops.cht-fill-receipt.v1") and geq(receipt, "mod",
                "ModOps - CHT Fill") and is_dict(outputs) and outputs, f"CHT_FILL_RECEIPT_INVALID[{phase}]: receipt is malformed, not owned or lists no files")
        for rel, digest in outputs.items():
            parts = sl(rel).split("/") if is_text(rel) else []
            _req(is_text(rel) and rel and "\\" not in rel and ":" not in rel and nany((ord(ch) < 32 for ch in rel))
                 and nsw(rel, "/") and nany((p in _QT38 or cfin(p.split(".", 1)[0].rstrip(" ."), _WINDOWS_DEVICE_NAMES) for p in parts))
                 and _is_hex(digest),
                 f"CHT_FILL_RECEIPT_INVALID[{phase}]: unsafe or malformed receipt entry")
    if bad := cht_fill_receipt_mismatches(output, outputs, phase if outputs is not None else None):
        shown = "; ".join('{} expected={} actual={} ({})'.format(r['path'], r['expected'][:12], r['actual'][:12], r['detail']) for r in bad[:5])
        raise ModopsError('CHT_FILL_RECEIPT_MISMATCH[{}]: {} file(s) differ from the receipt: {}'.format(phase, len(bad), shown))
FILL_LOCK_RETRIES = 4
FILL_LOCK_DELAY = 0.5
class FillLockedError(ModopsError): pass
def _is_lock_error(exc): return isinstance(exc, PermissionError) or ga(exc, "winerror") in _QT134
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
        with suppress(OSError): temp.unlink()
def _sync_fill_dir(source, target):
    norm = (lambda s: s.casefold()) if os.name == "nt" else (lambda s: s)
    wanted, target = {norm(r): (r, Path(e.path)) for r, e in scan_tree(source, lower=False)}, Path(target)
    for rel, path in wanted.values():
        mkdirs((dest := target / rel).parent)
        _put_file(path, dest)
    for rel, e in sorted(scan_tree(target, lower=False), reverse=True):
        if norm(rel) not in wanted: _retry_locked(lambda p=e.path: os.unlink(p))
    for path in (p for p in sorted((p for p in target.rglob("*") if isd(p)), reverse=True) if nany(p.iterdir())):
        with suppress(OSError): path.rmdir()
    found = {norm(r): Path(e.path) for r, e in scan_tree(target, lower=False)}
    _req(set(found) == set(wanted) and all(sha256(found[k]) == sha256(sub2(wanted, k, 1)) for k in wanted), "in-place fill update failed hash verification")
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
        with suppress(Exception):
            w = ctypes.wintypes
            st = importlib.import_module("modops_win32").struct_t
            _I = st("_I", "pid:D,lo:D,hi:D,app:WC*256,svc:WC*64,kind:D,status:UL,session:D,restartable:B")
            rm = wdll("rstrtmgr")
            handle = w.DWORD()
            key = ctypes.create_unicode_buffer(33)
            if not rm.RmStartSession(_byr(handle), 0, key):
                try:
                    ps = [str(output)] + [str(p) for p in sorted(p for p in Path(output).rglob("*") if isf(p))[:2000]]
                    needed = w.UINT()
                    count = w.UINT(8)
                    reasons = w.DWORD()
                    infos = (_I * 8)()
                    if not rm.RmRegisterResources(handle, len(ps), (w.LPCWSTR * len(ps))(*ps), 0, None, 0, None) and rm.RmGetList(
                        handle, _byr(needed), _byr(count), infos, _byr(reasons),
                    ) in _QT928:
                        found_holders = [f"{infos[i].app} pid={infos[i].pid}" for i in range(min(count.value, needed.value, 8)) if infos[i].pid]
                finally: rm.RmEndSession(handle)
    holders = jc(found_holders) or "unknown"
    print(f"[cht] warning: fill folder locked ({holders if holders != 'unknown' else 'holder unknown'}); updating in place")
    try:
        shutil.copytree(output, previous)
        _sync_fill_dir(package, output)
    except Exception as exc:
        with suppress(Exception):
            if isd(previous): _sync_fill_dir(previous, output)
        raise FillLockedError('CHT_FILL_STALE_LOCKED: previous fill kept; lock holder {}; {}; in-place: {}'.format(holders, last, exc)) from exc
    return _log_ret(f"[cht] CHT_FILL_INPLACE_LOCKED: fill updated in place, holder {holders}", "inplace")
def deactivate_stale_cht_fill(ctx):
    if not (receipt := _owned_receipt(_mod(ctx, tr.FILL_MOD), ".modops-cht-fill.json", "modops.cht-fill-receipt.v1",
        tr.FILL_MOD)) or nlist(receipt.get("plugins")): return
    names = set()
    for name in receipt["plugins"]:
        if ntext(name) or Path(name).name != name or "\\" in name or _suf(Path(name)) not in _PLUGIN_EXTS: return
        names.add(name.casefold())
    other = {ncf(p) for f in ([p for p in _mod(ctx).iterdir() if p.is_dir() and cfne(p.name,
            tr.FILL_MOD.casefold())] + ([ctx.game / "Data"] if ctx.game else [])) if f.is_dir() for p in f.iterdir() if p.is_file() and cfin(p.suffix,
                    _PLUGIN_EXTS)}
    exclusive = names - other
    originals = {}
    updates = {}
    for fn in _QT37:
        if nisf(path := _pf(ctx, fn)): continue
        originals[fn] = text = path.read_bytes().decode()
        for i, line in enumerate((rows := text.splitlines(keepends=True))):
            prefix = "\ufeff" if line.startswith("\ufeff") else ""
            item = line[len(prefix):]
            if fn == "modlist.txt" and item.startswith("+") and _scf(item[1:]) == tr.FILL_MOD.casefold(): rows[i] = prefix + "-" + item[1:]
            elif fn == "plugins.txt" and item.startswith("*") and _scf(item[1:]) in exclusive: rows[i] = prefix + item[1:]
        updates[fn] = j0(rows)
    changed = [n for n in updates if vne(updates, n, originals[n])]
    applied = []
    try:
        for fn in changed:
            write_text(_pf(ctx, fn), updates[fn])
            applied.append(fn)
    except Exception as exc:
        failures = []
        for fn in reversed(applied):
            try: write_text(_pf(ctx, fn), originals[fn])
            except Exception as rb_err: failures.append(f"{fn}: {rb_err}")
        if failures: raise ModopsError('deactivation failed: {}; rollback failed: {}'.format(exc, '; '.join(failures))) from exc
        raise ModopsError(f"deactivation failed; profile restored: {exc}") from exc
    return {"changed": changed, "collisions": sorted(names & other)}
def repair_cht_fill_private_acl(ctx, *, runner=None, detector=None, windows=None, icacls=None):
    folder = _mod(ctx, "ModOps - CHT Fill")
    if not (os.name == "nt" if windows is None else windows) or nisd(folder): return False
    if nisf(executable := Path(icacls) if icacls is not None else Path(os.environ.get("SystemRoot",
        "C:/Windows"), 'System32/icacls.exe')): return False
    def default_det(fld):
        w = ctypes.wintypes
        sec = _cvp()
        get_info, get_ctrl = _apis(wdll("advapi32"), "GetNamedSecurityInfoW:D W D D V V V V PV,GetSecurityDescriptorControl:B V V P")
        if st := get_info(str(fld), 1, 4, None, None, None, None, _byr(sec)): raise OSError(st, "GetNamedSecurityInfoW failed")
        try:
            ctrl = w.WORD()
            rev = w.DWORD()
            checked_win32(get_ctrl(sec, _byr(ctrl), _byr(rev)))
            return bool(ctrl.value & 0x1000)
        finally: _apis(wdll("kernel32"), "LocalFree:V V")[0](sec)
    try:
        if not (detector or default_det)(folder): return False
        if (result := (runner or subprocess.run)([str(executable), str(folder), "/reset", "/T", "/Q"], capture_output=True, text=True, timeout=60,
                check=False, creationflags=NO_WINDOW)).returncode: raise OSError('icacls exit {}: {}'.format(result.returncode, result.stderr[-300:]))
    except Exception as exc: return _log_ret('[cht] warning: private ACL reset failed: {}: {}'.format(type(exc).__name__, exc), False)
    return _log_ret("[cht] reset private ACL on ModOps - CHT Fill", True)
def localize_compare_equipment(ctx):
    import modops_model_translate as mt
    try:
        dict_path = p if ga(ctx, "profile_dir") and isf(p := _pf(ctx, mt.LEARNED_FILE)) else None
        count = tr.localize_overwrite_ui_files(ctx.mo2, _pf(ctx, "modops-translate"), dictionary_path=dict_path)
    except Exception as exc: return _log_ret("[cht] warning: overwrite UI text not localised: " + type(exc).__name__, 0)
    if count: print(f"[cht] overwrite UI text localised: {count} value(s)")
    return count
def _lstring_overlay_owned(folder):
    return rec if is_dict((rec := _owned_receipt(folder, modops_lstring.RECEIPT_NAME, modops_lstring.SCHEMA,
        modops_lstring.OVERLAY_MOD)).get("outputs")) else {}
_LSTRING_SCAN = {}
_QUST_GUARD_SCAN = {}
register_cache(_LSTRING_SCAN.clear)
register_cache(_QUST_GUARD_SCAN.clear)
def repair_lstring_defects(ctx):
    ls = modops_lstring
    name = ls.OVERLAY_MOD
    output = _mod(ctx, ls.OVERLAY_MOD)
    old = _lstring_overlay_owned(output)
    _req(nexi(output) or old, f"{name}: refusing to overwrite a non-owned folder")
    defects = ls.find_defects(ctx.mo2, (enabled := conflicts.ordered_mods(ctx.profile_dir)), cache=_LSTRING_SCAN)
    report = mkd('schema defects repaired failed', "modops.lstring-scan.v1", [], [], [])
    files = {}
    repaired = []
    for row in defects:
        item = {k: row[k] for k in _QT36}
        vapp(report, "defects", item)
        try:
            files.update(ls.repair_row(ctx.mo2, enabled, row))
            repaired.append(row["plugin"])
        except (ls.Unrepairable, OSError, ValueError, conflicts.PluginError) as exc:
            vapp(report, "failed", {**item, "reason": str(exc)[:300]})
            print('[lstring] cannot repair {} ({}): {}'.format(row['plugin'], row['mod'], exc))
    scan = [m for m in enabled if cfne(m, name.casefold()) and not cf_start(m, _QT35)]
    owners = ls.generator_owners(_mod(ctx), mods=scan)
    for item in conflicts.plugin_paths(ctx.mo2, None, scan).values():
        if ng(item, "provider") or ls.is_foreign_generator_output(pname := item["path"].name, item["provider"], owners): continue
        try:
            if pname in files: fixed_q, n_g = ls.guard_qust_alias_ctdas(files[pname])
            elif (hit := _QUST_GUARD_SCAN.get(key := (str(p := item["path"]), (st := p.stat()).st_size, st.st_mtime_ns))): fixed_q, n_g = hit
            else:
                if lge(_QUST_GUARD_SCAN, 4096): _QUST_GUARD_SCAN.clear()
                fixed_q, n_g = ls.guard_qust_alias_ctdas(p.read_bytes())
                _QUST_GUARD_SCAN[key] = (fixed_q if n_g else None, n_g)
        except (OSError, ValueError, _serr, ls.zlib.error, ls.PluginError): continue
        if n_g:
            files[pname] = fixed_q
            if pname not in repaired: repaired.append(pname)
            push(report, "qust_actor_guards", {"plugin": pname, "mod": item["provider"], "aliases_guarded": n_g})
    if g := report.get("qust_actor_guards"): print('[lstring] guarded {} QUST alias condition(s) across {} plugin(s)'.format(sum(x['aliases_guarded']
            for x in g), len(g)))
    report["repaired"] = repaired
    _wpf(ctx, "modops-lstring.json", report)
    if defects: print('[lstring] {} malformed plugin(s) detected, {} repairable'.format(len(defects), len(repaired)))
    digests = {rel: sha256_bytes(data) for rel, data in files.items()}
    rows = _lines(modlist) if isf(modlist := _pf(ctx, "modlist.txt")) else []
    listed = [i for i, l in enumerate(rows) if l[:1] in "+-" and _scf(l[1:]) == name.casefold()]
    if not files:
        if old:
            snapshot(ctx, mods=[name])
            _rmtree(output)
            if listed: write_text(modlist, jn((r for i, r in enumerate(rows) if i not in listed)) + "\n")
            print(f"[lstring] no defects remain; removed {name}")
            record_tool(ctx, "lstring", "RAN", "defects gone; overlay removed")
        else: record_tool(ctx, "lstring", "CURRENT", "no malformed CHT plugin")
        return report
    intact = (geq(old, "outputs", digests) and all(isf(output / rel) and sha256(output / rel) == d for rel, d in digests.items())
              and {r for r, _ in scan_tree(output, lower=False)} == set(digests) | {ls.RECEIPT_NAME, "meta.ini"})
    record_tool(ctx, "lstring", "CURRENT" if intact else "RAN", "overlay output hashes unchanged" if intact else "overlay missing or its repaired plugins changed")
    if not intact:
        snapshot(ctx, mods=[name])
        if exi(output): _rmtree(output)
        output.mkdir(parents=True)
        for rel, data in files.items():
            mkdirs((target := output / rel).parent)
            target.write_bytes(data)
        write_json(output / ls.RECEIPT_NAME, mkd('schema mod plugins outputs', ls.SCHEMA, name, repaired, digests))
        write_text(output / "meta.ini", "[General]\ncategory=0\n")
        print('[lstring] wrote {}: {}'.format(name, jc(repaired)))
        if g and geq(lod_st := _json_dict(lod_p := ctx.profile_dir / "modops-lod-auto.json"), "status",
                "ROLLED_BACK") and "NEW_CRASH_LOG" in str(gs(lod_st, "reason")):
            autogen.unquarantine_outputs(ctx, [r["mod"] for r in (gmap(lod_st, "tools")).values() if is_dict(r) and r.get("mod")]), write_json(lod_p,
                {**lod_st, "status": "RECHECK"})
    if not listed or vne(listed, 0, 0) or rows[0][:1] != "+":
        kept = [r for i, r in enumerate(rows) if i not in listed]
        write_text(modlist, jn([("-" if listed and rows[listed[0]][:1] == "-" else "+") + name, *kept]) + "\n")
    return report
def go_lstring_repair(ctx):
    if _en(ctx): return
    try: return repair_lstring_defects(ctx)
    except Exception as exc: return _log_ret('[lstring] warning: repair failed: {}: {}'.format(type(exc).__name__, exc), None)
def _face_forward_needs_profile(ctx, faceforward):
    rows = read_modlist_lines(ctx.profile_dir)
    ff_mod = faceforward.MOD.casefold()
    fill_mod = tr.FILL_MOD.casefold()
    if (ff_row := next((r for r in rows if _scf(r[1:]) == ff_mod), None)) is not None and ff_row.startswith("-"): return False
    enabled = [_scf(r[1:]) for r in rows if r.startswith("+")]
    if ff_mod not in enabled or (fill_mod in enabled and enabled.index(ff_mod) > enabled.index(fill_mod)): return True
    if nisf(lo_path := _pf(ctx, "loadorder.txt")): return True
    ff_keys = {p.casefold() for p in _face_forward_plugins(ctx, faceforward)}
    for seq in (read_plugin_list(_pf(ctx, "plugins.txt"), active_only=True), read_plugin_list(lo_path)):
        keys = [p.casefold() for p in seq]
        if not ff_keys <= set(keys): return True
        first_ff = [i for i, k in enumerate(keys) if k in ff_keys][0]
        if any(k not in ff_keys for k in keys[first_ff + 1:]): return True
    return False
def go_face_forward(ctx, entries):
    try:
        enabled = bool(gt1(scale, "face_forward")) if is_dict(scale := _scale(ctx) if ctx.catalogue and isf(ctx.catalogue) else {}) else True
        game = ga(ctx, "game")
        load_order = {"mods_dir": _mod(ctx), "mods_lowest_first": ordered_mods(ctx.profile_dir), "game_data": (Path(game, "Data")) if game else None,
            "plugin_names": read_plugin_list(ctx.profile_dir / "plugins.txt",
            active_only=True) or None, "implicit_plugins": implicit_game_plugins(ctx) if game else None}
        if _dry(ctx): return _log_ret("[face-forward] dry run: not generated", {"status": "DRY_RUN", "changed": False})
        result = faceforward.run(load_order, ctx.mo2, _pf(ctx, faceforward.STATE), enabled=enabled)
    except Exception as exc:
        _fail_tool(ctx, "face_forward")
        print('[face-forward] warning: {}: {}'.format(type(exc).__name__, exc))
        try:
            if _deactivate_plugins(ctx.profile_dir, {faceforward.PLUGIN.casefold()}): print(f"[face-forward] deactivated {faceforward.PLUGIN} after the failure")
        except OSError as err: print(f"[face-forward] warning: could not deactivate the plugin: {err}")
        _report_face_forward_leftovers(ctx, None)
        return
    print(f"[face-forward] {result['status']}: {len(gl(result, 'npcs'))} NPC(s)" + (f"; unfixed {vl(result, 'unfixed')}" if result.get("unfixed") else ""))
    if gin(result, "status", _QT34): _fail_tool(ctx, "face_forward")
    if result.get("changed") or (geq(result, "status", "CURRENT") and result.get("npcs") and faceforward.owned(_mod(ctx,
            faceforward.MOD)) and _face_forward_needs_profile(ctx, faceforward)): write_profile(ctx, entries, keep_plugin_order=True)
    _report_face_forward_leftovers(ctx, result)
    return result
def _report_face_forward_leftovers(ctx, result):
    try:
        cover = sub2(state, "assessment", "face_coverage") if geq(state := load_json(_pf(ctx, "modops-easynpc-auto.json")), "status", "CURRENT") else {}
        left = [r["form"] for r in gseq(cover, "left_to_face_forward")]
    except _E_OVKTA: left = []
    missing = [f for f in left if f not in set(gseq(result or {}, "npcs"))]
    ff_state = _json_dict((state_path := _pf(ctx, faceforward.STATE)))
    if missing or ff_state.get("easynpc_face_regression"):
        ff_state["easynpc_face_regression"] = missing
        try: write_text(state_path, _jd(ff_state, indent=1, sort_keys=True) + "\n")
        except OSError as err: print(f"[face-forward] warning: face regression not recorded: {err}")
    if missing: print(
            f"[face-forward] FACE_REGRESSION: {len(missing)} NPC(s) the EasyNPC gate left to Face Forward are not repaired: " + jc(
                    missing[:10]) + (", ..." if lgt(missing, 10) else ""))
    return missing
def go_cht_fill(ctx, lstring=True):
    if _en(ctx):
        with suppress(OSError):
            unlink_ok(m2(ctx, 'overwrite/SKSE/Plugins/CompareEquipmentNG_translation.ini'))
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
                if disabled["collisions"]: print("[cht] warning: shared plugin names left unchanged: " + jc(disabled["collisions"]))
        except Exception as fallback_error: print(f"[cht] warning: {fallback_error}")
        return
    finally: localize_compare_equipment(ctx), go_skypatcher_names(ctx)
SP_NAMES_MOD = "ModOps - CHT SkyPatcher Name Preserve"
def go_skypatcher_names(ctx):
    if ctx.dry: return
    tr = __import__("modops_translate")
    mods = enabled_mods(ctx.profile_dir)[::-1]
    usable = None
    if any(isd(_mod(ctx, m, "SKSE/Plugins/SkyPatcher")) for m in mods if cfne(m, SP_NAMES_MOD.casefold())):
        base = tr.load_dictionary(tr.ROOT / "config/cht-dictionary.json")
        ld = tr.load_dictionary(p) if isf(p := _pf(ctx, "modops-translate-dictionary.json")) else None
        tb = tr._file_tok(base)
        tl = tr._file_tok(ld) if ld else None
        merged = base if not ld or (tl is not None and tl == tb) else (
            tr._CachedDict({**base, **ld}, ("sha", sha256_json([tb, tl]))) if tb and tl else {**base, **ld}
        )
        usable = tr._ci_wrap(tr.usable_dictionary(merged)[0]) if merged else None
    rows = tr.strip_skypatcher_english_names(_mod(ctx), mods, _mod(ctx, SP_NAMES_MOD), dictionary=usable)
    old = _lines(ml) if isf(ml := _pf(ctx, "modlist.txt")) else []
    new = [l for l in old if _scf(l[1:]) != SP_NAMES_MOD.casefold()]
    new[(h := next((idx for idx, l in enumerate(new) if nsw(l, "#")), len(new))):h] = ["+" + SP_NAMES_MOD] if rows else []
    if new != old: write_text(ml, jn(new) + "\n")
    return _log_ret(f"[cht] SkyPatcher English fullName overlay: {len(rows)} ini file(s)", rows)
def safe_go_failure_notice(message, ret=None):
    with suppress(OSError, ValueError): print(message, flush=True)
    return ret
def _receipt_ok(folder): return None if folder.is_symlink() or nisd(folder) else meta if (
        meta := _json_dict(folder / ".modops-install.json")).get("name") and meta.get("sha256") else None
def _generator_receipt_hashes(folder):
    for name, key in [(n, "files") for n in modops_conflicts.GENERATOR_RECEIPTS] + [_QT164]:
        if isf(receipt_path := folder / name):
            try: return name, {cf(k): v for k, v in load_json(receipt_path).get(key).items()}
            except _E_AOV: return name, None
    return _QT165
def _generator_output_current(folder):
    if folder.is_symlink() or nisd(folder): return False
    name, hashes = _generator_receipt_hashes(folder)
    if not hashes: return False
    skip = {name.casefold(), "meta.ini"}
    try:
        on_disk = {k: p for p in folder.rglob("*") if isf(p) and (k := relp(p, folder).casefold()) not in skip}
        wanted = {k: v for k, v in hashes.items() if k not in skip}
        return set(on_disk) == set(wanted) and all(is_text(v) and cfeq(sha256(on_disk[k]), v.casefold()) for k, v in wanted.items())
    except OSError: return False
def _root_plugins(folder):
    return frozenset() if nisd(folder) else frozenset(_low(p) for p in folder.iterdir() if isf(p) and _suf(p) in _PLUGIN_EXTS)
def go_failure_keep_predicate(snap):
    manifest = load_json(Path(snap, "manifest.json"))
    kept = {}
    outputs = {}
    written = lambda folder: fmns(p) if isf(p := folder / ".modops-install.json") else 0  # a repair from the same archive has the same content
    for i, rec in ((i, rec) for i, rec in enumerate(gl(manifest, "records")) if geq(rec, "root", "mods") and "/" not in rec["rel"]):
        folder = Path(sub2(manifest, "roots", "mods"), rec["rel"])
        payload = Path(snap, "payload", str(i))
        if nv(rec, "exists") and _generator_output_current(folder): outputs[cfk(rec, "rel")] = rec["rel"]
        elif _receipt_ok(folder) is not None and written(folder) != written(payload):
            if nv(rec, "exists") or _root_plugins(payload) <= _root_plugins(folder): kept[cfk(rec, "rel")] = rec["rel"]
    identities = {sha256_bytes(k.encode())[:20] + ".json" for k in kept}
    def keep(rec, _dest, _payload): return vin(rec, "rel", identities) if veq(rec, "root", "states") else veq(rec, "root",
            "mods") and cfin(rec["rel"].split("/", 1)[0], kept.keys() | outputs.keys())
    return keep, sorted(kept.values()), sorted(outputs.values())
STALE_STAGING_SECONDS = 3600
def _owner_abandoned(marker, fallback):
    if ndict(record := read_json_or(marker)):
        try: return time.time() - fmtime(fallback) > STALE_STAGING_SECONDS
        except OSError: return False
    return owner_gone(record)
def recover_interrupted_output(target):
    _k0 = target.name
    if isf(marker := target.with_name(_k0 + OWNER_SUFFIX)):
        if not _owner_abandoned(marker, marker): return []
        unlink_ok(marker)
    actions = []
    if isd(fresh := target.with_name(_k0 + ".modops-new")) and nsym(fresh):
        _rmtree(fresh)
        actions.append(f"{_k0}: removed unpublished output copy")
    for suffix in _QT33:
        if nisd(aside := target.with_name(_k0 + suffix)) or aside.is_symlink(): continue
        if target.is_dir() and (suffix == ".modops-old" or any((target / n).is_file() for n in modops_conflicts.GENERATOR_RECEIPTS)):  # .modops-old is made only once the new copy is whole
            _rmtree(aside)
            actions.append(f"{_k0}: removed leftover previous output")
        elif nsym(target):
            if exi(target): _rmtree(target)
            os.replace(aside, target)
            actions.append(f"{_k0}: interrupted output dropped; previous output restored")
    return actions
def recover_interrupted_go(ctx):
    reconcile_renewal(ctx)  # first: a killed renewal must never roll back newer work
    actions = ["recovered interrupted restore swap journal"] if recover_swap_journal(m2(ctx, "modops") / SWAP_JOURNAL_NAME) else []
    if nisd(mods := _mod(ctx)):
        for action in actions: print("[recover] " + action)
        return actions
    bases = set()
    for folder in sorted(mods.iterdir()):
        name = folder.name
        if folder.is_symlink(): continue
        if isf(folder) and name.endswith(OWNER_SUFFIX) and lgt(name, len(OWNER_SUFFIX)): bases.add(name[:-len(OWNER_SUFFIX)])
        elif isd(folder):
            if name.startswith(".modops-stage-"):
                if _owner_abandoned(folder / OWNER_SUFFIX, folder):
                    if (meta := _receipt_ok(folder / "previous")) is not None:
                        with suppress(ModopsError):
                            if nexi(target := mods / (tname := simple_name(meta["name"]))) and nsym(target):
                                os.replace(folder / "previous", target)
                                actions.append(f"{tname}: interrupted reinstall; previous install put back")
                    _rmtree(folder)
                    actions.append(f"removed abandoned install staging {name}")
            else:
                for suffix in (suffix for suffix in _QT32 if name.endswith(suffix) and lgt(name, len(suffix))): bases.add(name[:-len(suffix)])
    for base in sorted(bases): actions += recover_interrupted_output(mods / base)
    for action in actions: print("[recover] " + action)
    return actions
def keep_generator_rewrites(rec, dest, payload):
    parts = rec["rel"].split("/")
    if vne(rec, "root", "mods") or rec.get("directory") or llt(parts, 2): return False
    _, hashes = _generator_receipt_hashes(dest.parents[len(parts) - 2])
    if ntext(expected := og(hashes, "/".join(parts[1:]).casefold())) or cfeq(expected, cf(rec.get("sha256"))): return False
    with suppress(OSError): return isf(dest) and cfeq(sha256(dest), expected.casefold())
    return False
# outputs that stay installed & crashed mods: next go reads this instead of rebuilding/crashing (KEPT_STATES in qa-tables.json)
def restore_go_failure(ctx, tuning, snap):
    safe_go_failure_notice("[go] failure; restoring tune and pre-install snapshots")
    states = {p: p.read_bytes() for n in KEPT_STATES if isf(p := _pf(ctx, n))}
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
                if kept_outputs: safe_go_failure_notice('[restore] kept {} generator outputs that match their receipts: {}'.format(len(kept_outputs),
                        jc(kept_outputs)))
            finally:
                for path, data in states.items():
                    with suppress(OSError): atomic_replace_bytes(path, data)
                if restored := restore_overwrite_adoptions(snap, ctx.mo2): print("[mcm] restored adopted overwrite: " + jc(restored))
def annotate_plugin_light_mismatches(ctx, report, entries=None):
    from modops_stability import load_plugin_light_table, plugin_light_mismatches
    try:
        if "budget_measurement_error" in report: return _log_ret("[capacity] plugin-light mismatch check skipped: " + (err
                if (err := str(report["budget_measurement_error"]).partition(":")[0]) in _QT929 else "ValueError"), report)
        if "budget_measurement" not in report:
            if not load_plugin_light_table(): return report
            raise ValueError("plugin budget measurement unavailable")
        if rows := plugin_light_mismatches(report["budget_measurement"]):
            report["plugin_light_mismatches"] = rows
            for row in rows: print('[capacity] plugin-light mismatch: {} recorded {} measured {}'.format(row['plugin'], row['recorded'], row['measured']))
    except Exception as exc: print(f"[capacity] plugin-light mismatch check skipped: {type(exc).__name__}")
    return report
def post_cht_capacity_gate(ctx, capacity_fn, entries=None):
    _wpf(ctx, "modops-capacity-post-cht.json", result := annotate_plugin_light_mismatches(ctx, capacity_fn(ctx, fix=False), entries))
    write_state_receipt(ctx, "modops-capacity.json", result)
    _req(ng(result, "over_capacity"), "post-CHT plugin capacity exceeded; see modops-capacity-post-cht.json")
    return result
def run_texture_qa(ctx, entries, *, changed_mods=()):
    try:
        gate = modops_vfs_engine.purple_gate(
            (rep := modops_vfs_engine.texture_qa(
                ctx, entries, changed_mods=changed_mods, cache_path=None if _dry(ctx) else ctx.profile_dir / "modops-textures-cache.json",
            ))
        )
        upd_k(rep, 'purple_gate purple_outside_allowlist purple_pgpatcher purple_dyndolod', gate["status"], gate["purple_outside_allowlist"],
                gate["pgpatcher_purple"], gate.get("dyndolod_purple"))
        _wpf(ctx, "modops-textures.json", rep)
        print(modops_vfs_engine.texture_summary(rep))
        print(modops_vfs_engine.gate_line(gate))
        return record_tool(ctx, "textures", "CURRENT" if (misses := rep.get("cache_misses")) == 0 else "RAN",
                '{} of {} winning meshes re-read; the purple gate covers every winner'.format(misses, rep.get('scanned_meshes')), ret=rep)
    except Exception as exc:
        print('[textures] QA skipped: {}: {}'.format(type(exc).__name__, exc))
        report = mkd('schema status error_type reason rows purple_count purple_gate purple_outside_allowlist degraded_count unreachable_count',
                "modops.textures.v2", "ERROR", type(exc).__name__, str(exc), [], 0, "UNVERIFIED", None, 0, 0)
        with suppress(Exception): _wpf(ctx, "modops-textures.json", report)
        return report
def _plain_dds(name):  # 4x4 BC1 in one colour: grey, a flat normal map, or black for every other map
    r, g, b = _QT31 if _QR167.search(name) else _QT30 if _QR168.search(name) else _QT29
    colour = _spk("<H", r >> 3 << 11 | g >> 2 << 5 | b >> 3)
    return b"DDS " + _spk("<7I44x2I4s5I5I", 124, 0x81007, 4, 4, 8, 0, 1, 32, 4, b"DXT1", 0, 0, 0, 0, 0, 0x1000, 0, 0, 0, 0) + colour * 2 + bytes(4)
def repair_textures(ctx, rep):
    rows = [r for r in gseq(rep, "rows") if is_dict(r) and geq(r, "severity", "PURPLE")]
    known = {}
    made = set()
    for row in rows:
        if nisf((folder := _mod(ctx, mod := gs_s(row, "mod"))) / ".modops-install.json"): continue  # only what this program installed
        if mod not in known:
            known[mod] = {}
            for p in (folder / "textures").rglob("*.dds"): push(known[mod], _low(p), p)
        few = sum(geq(r, "mod", mod) for r in rows) <= 2 and sum(1 for _ in (folder / "meshes").rglob("*.nif")) >= 10
        for need in row["textures"]:
            def near(p, need=need): return (cfeq(p.parent.name, ncf(Path(need).parent))) * 2 + (cfeq(p.parent.name, ncf(Path(row["mesh"]).parent)))
            found = sorted(gseq(known[mod], _low(Path(need))), key=near, reverse=True)
            data = found[0].read_bytes() if found and (leq(found, 1) or near(found[0])) else _plain_dds(stemcf(Path(need))) if few else None
            if data and nexi(target := safe_target(folder, need, source=True)):  # the author's own spelling of the folders
                arb_p(target, data)
                made.add(mod)
                print(f"[textures] {mod}: {need} " + (f"copied from {relp(found[0], folder)}" if found else "is in no archive of this mod: plain colour"))
    return sorted(made)
def _auto_quarantine_purple(ctx, entries, tex_rep, touched):
    if _dry(ctx) or gne(tex_rep, "purple_gate", "FAIL"): return tex_rep
    culprits = sorted({
        m for r in gseq(tex_rep, "rows")
        if is_dict(r) and gin(r, "severity", _QT_PURP_SEV)
        and (m := text_of(r.get("mod"))) and nsw(m, _QT169)
    })
    if not culprits: return tex_rep
    import modops_autodebug
    core = {cf(x.get("name") if is_dict(x) else x) for x in gl(load_json(ctx.catalogue), "stability_baseline")}
    rows = {gcf(e, "name"): e for e in entries if is_dict(e)}
    needed = {cf(t) for e in rows.values() if gt1(e, "enabled") for k in _QT24 for t in (gseq(e, k))}
    safe = [
        m for m in culprits
        if not ((low := m.casefold()) in core or low in needed or g2(rows, low, "kind") in _QT170
                or m.startswith(_QT_GEN_PFX) or nisd(_mod(ctx, m))
                or isf(_mod(ctx, m, ".modops-autogen.json")) or nv(modops_autodebug.can_quarantine(ctx, m, entries), 0))
    ]
    if not safe: return tex_rep
    vars(ctx).setdefault("_go_disable", set()).update(safe)
    digests = {m: autogen.quarantine_digest(_mod(ctx, m)) for m in safe}
    autogen.update_quarantine_file(_pf(ctx, "modops-quarantine.json"), lambda held: held.update(digests))
    print("[textures] auto-quarantined broken purple-mesh mod(s): " + jc(safe))
    write_profile(ctx, entries, keep_plugin_order=True)
    off = {m.casefold() for m in getattr(ctx, "_go_disable", ())}
    return run_texture_qa(ctx, [e for e in entries if ndict(e) or gcf(e, "name") not in off], changed_mods=[*touched, *safe])
def _go_lock_paths(ctx):
    stem = _sha256(ctx.profile.casefold().encode()).hexdigest()[:20]
    return (folder := m2(ctx, 'modops/locks')) / (stem + ".lock"), folder / (stem + ".json")
@contextmanager
def _hold_profile_lock(ctx):
    lock, info = _go_lock_paths(ctx)
    mkdirs(lock.parent)
    fd = os.open(str(lock), os.O_RDWR | os.O_CREAT | getattr(os, "O_BINARY", 0), 0o600)
    held = False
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
                pid = rec.get("pid") if is_dict(rec := read_json_or(info, {})) else None
                safe_go_failure_notice(msg := '[go] another go is running for profile {} (pid {})'.format(context.profile,
                        str(pid) if is_int(pid) and pid > 0 else 'unknown'))
                raise ModopsError(msg) from exc
            try: write_json(info, {"pid": os.getpid(), "process_start": process_start(os.getpid()), "started_utc": now()})
            except _E_OVT: safe_go_failure_notice("[go] warning: optional lock metadata unavailable")
            return run(args)
    return locked
def _go_verify_record(args):
    mode = "BOOT_ONLY" if gaf(args, "no_world_qa") else "VERIFY"
    return {"schema": "modops.verify.v1", "mode": mode, "launch_attempts": 0, "game_pids": [], "backup": None, "startup": {"status": "STARTUP_UNVERIFIED", "reason": "NOT_RUN"}, "world_status": "NOT_RUN", "plain_profile_boot": "NOT_RUN_IN_VERIFY" if mode == "VERIFY" else "NOT_RUN", "focus_incidents": [], "ime": {"status": "IME_UNVERIFIED", "error": "NOT_RUN"}, "advisor_enabled": False, "profile_restored": None, "game_closed": None, "crash": None, "extra_game_pids": [], "result": "PRELAUNCH", "prune": {"ran": False, "reason": "NOT_VERIFY_PASS"}}
def _record_go_verification(run):
    @functools.wraps(run)
    def tracked(args):
        args._go_receipt_context, error, code = _QT171
        try:
            code = run(args)
            return code
        except BaseException as exc:
            error = exc
            ctx = ga(args, "_go_receipt_context")
            if ctx is not None: ctx._go_report.update(result="FAILED", error=_err(exc))
            raise
        finally:
            if (ctx := ga(args, "_go_receipt_context")) is not None and gaf(ctx, "_go_report_writable"):
                try: _persist_go_report(ctx, error)
                except _E_OVT as write_error:
                    if error is None: raise
                    safe_go_failure_notice("[verify] report write failed: " + type(write_error).__name__)
            if (ctx is not None and not gaf(ctx, "_done_written") and gaf(ctx, "_go_report_writable") and not gaf(ctx,
                    "acquire_only") and _rep(ctx) is not None and geq(ctx._go_report, "mode", "VERIFY")):
                try: go_done_report(ctx)
                except Exception as done_error: safe_go_failure_notice("[done] failure-path report failed: " + type(done_error).__name__)
            if ctx is not None and not _dry(ctx) and not gaf(ctx,
                    "acquire_only") and _rep(ctx) is not None:  # a mod the owner just added goes out again when it is the cause
                try: [print("[add] " + row["zh"]) for row in __import__("modops_add").settle(ctx, code, str(error or ctx._go_report.get("stopped_at") or ""))]
                except Exception as add_error: safe_go_failure_notice("[add] the new mods could not be judged: " + type(add_error).__name__)
    return tracked
def _persist_go_report(ctx, error=None):
    report = ctx._go_report
    budget = ctx._go_launch_budget
    report.update(budget.record())
    if (budget.backup is not None) and (isf(manifest := Path(budget.backup, "manifest.json"))): report["backup"] = {"path": str(budget.backup),
        "manifest": str(manifest), "count": load_json(manifest).get("count")}
    if veq(report, "result", "PRELAUNCH"): report["result"] = "FAILED" if error else "INCOMPLETE"
    path = _pf(ctx, "modops-verify.json")
    clean = vin(report, "result", __import__("modops_audit").CLEAN_RESULTS)
    if stamp := dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds") if clean and "reused_from" not in report else _json_dict(path).get("last_clean_verify"): report["last_clean_verify"] = stamp
    write_json(path, report)
def crash_names(dx):
    from modops_autodebug import SYSTEM_DLLS
    mod = gcf(dx, "module")
    plugs = [cf(p) for p in gseq(dx, "plugins") if p]
    base = {*(m.casefold() for m in BASE_MASTERS), "_resourcepack.esl"}
    assets = ["/" + sl(str(a)).lstrip("/").casefold() for a in gseq(dx, "assets") if a]
    return (any(p not in base and nrm(_QR172, p) for p in plugs) or mod not in ("", "skyrimse.exe", *SYSTEM_DLLS),
        any(t in s for s in [mod, *plugs, *assets] for t in _QT28))
def first_unnamed_crash(ctx, report, world):
    dx = d if is_dict(d := report.get("crash_diagnosis")) and ng(d, "stale") else {}
    fresh = sorted([str(r["mod"]), gs_s(r, "fingerprint")] for r in ga(ctx, "_autogen_fresh") or ())
    if world.get("dlls") or any(crash_names(dx)) or not fresh or read_json_or(seen := _pf(ctx, "modops-unnamed-crash.json")) == fresh: return False
    write_json(seen, fresh)
    return True
def rollback_fresh_autogen(ctx, report, world):
    import modops_autodebug
    if not (fresh := list(ga(ctx, "_autogen_fresh") or [])): return []
    save = gmap(report, "save_check")
    keep = set()
    keys = {(k if k.endswith(".dll") else k + ".dll") for d in (gseq(world, "dlls")) if (k := _scf(str(d)))}
    dialog = geq(world, "status", "CRASH") and geq(world, "reason", "DLL_DIALOG") and gne(save, "status", "FAIL") and keys
    dtext = str(world.get("dialog_text") or g2(world, "evidence", "dialog_text") or "")
    matched_mods = modops_autodebug.match_dll_mods(ctx, (*keys, *_QR173.findall(dtext))) if dialog else []
    if dialog and matched_mods:  # attributed DLL maps to an active mod: keep unrelated fresh autogen outputs
        culprits = {m.casefold() for m in matched_mods}
        stems = {modops_autodebug._NORM_STEM.sub("", k[:-4]) for k in keys if lgt(k, 4)}
        def implicated(r):
            rm = gcf(r, "mod")
            sp = _mod(ctx, str(gstr(r, "mod")), "SKSE", "Plugins")
            return rm in culprits or any(_low(p) in keys for p in sp.glob("*.dll")) or any(s and (s in rm or s in gcf(r, "kind")) for s in stems)
        hits = [r for r in fresh if implicated(r)]
        lod = any(geq(r, "kind", "lod") for r in hits)  # never leave a partial LOD chain behind
        keep = {str(r["mod"]) for r in fresh if r not in hits and not (lod and geq(r, "kind", "lod"))}
        for r in (r for r in fresh if str(r["mod"]) in keep):
            print('[autogen] kept {} ({}): DLL_DIALOG attributed to {}'.format(r['mod'], r.get('kind'), jc(suniq(matched_mods))))
    elif gin(world, "reason", _QT27) and fresh:
        keep = {str(r["mod"]) for r in fresh if gin(r, "kind", _QT26)}
    elif ((culp := world.get("probable_mod") or g2(world, "triage", "probable_mod")
            or g2(gmap(world, "crash"), "mapping", "probable_mod"))
            and culp != "unknown" and gne(save, "status", "FAIL")
            and cfnin(culp, {gcf(r, "mod") for r in fresh})):
        keep = {str(r["mod"]) for r in fresh}
    elif (geq(world, "status", "CRASH") and geq(world, "reason", "NEW_CRASH_LOG") and gne(save, "status",
            "FAIL") and is_dict(dx := report.get("crash_diagnosis")) and ng(dx, "stale") and geq(dx, "status", "DIAGNOSED")):
        if (names := crash_names(dx))[0] and nv(names, 1):
            keep = {str(r["mod"]) for r in fresh if geq(r, "kind", "lod")}
            for m in sorted(keep): print(f"[autogen] kept {m} (lod): NEW_CRASH_LOG attributed to non-LOD plugins")
    report["autogen_rollback"] = (rows := autogen.rollback_fresh_outputs(ctx, ('VERIFY_{}:{}'.format(world.get('status'), gstr(world,
            'reason')) + (f"; save-check {save.get('reason')}" if geq(save, "status", "FAIL") else "")), keep=keep))
    for row in rows: print('[autogen] rolled back {} ({}): {}; quarantined until its inputs change'.format(row['mod'], row['kind'], row['reason']))
    return rows
def go_bsod_preflight(ctx):  # advisory: never blocks go
    if Path(ctx.mo2).resolve().is_relative_to(Path(tempfile.gettempdir()).resolve()):
        return  # offline tests in TEMP never read the host's event log
    try: res = autogen.bsod_preflight_warning()
    except Exception as exc: res = _unverified(_err(exc))
    if geq(res, "status", "WARN"): print(f"[preflight] 警告：{res.get('message')}")
    elif gne(res, "status", "OK"): print(f"[preflight] {res.get('message') or '藍屏檢查沒有完成；不影響安裝。'}")
def verify_crash_diagnosis(ctx, report, since=None):
    import modops_audit, modops_autodebug, modops_loggates as lg, modops_stability as st
    try: dx = lg.diagnose_crash_log(og(st.latest_crash(ctx), "log"), since=since if since is not None else modops_audit._last_clean_run(ctx))
    except Exception as exc: dx = {"status": "ERROR", "reason": type(exc).__name__}  # never masks the crash failure itself
    report["crash_diagnosis"] = dx
    _k0 = dx.get
    print('[crash-diagnosis]{} {}: {} {}{}; hints {}'.format(' [stale]' if _k0('stale') else '', _k0('status'), _k0('faulting') or _k0('reason'),
            gstr(dx, 'module'), '; ' + cause if (cause := '; '.join(f'{k} {jc(dx[k][:3])}' for k in _QT930 if _k0(k))) else '', [h['code']
                    for h in gseq(dx, 'hints')]))
    try: dx["quarantined"] = modops_autodebug.auto_quarantine_crash_dll(ctx, dx, read_catalogue(ctx))  # a second fresh crash in one add-on DLL
    except Exception as exc:
        print(f"[crash-diagnosis] WARNING: auto-quarantine failed: {_err(exc)}", file=sys.stderr)
    return dx
def crash_culprit(ctx, report, world):
    if held := g2(report, "crash_diagnosis", "quarantined"): return [held]
    if gne(world, "status", "CRASH") or (name := world.get("probable_mod") or "unknown") == "unknown": return []
    import modops_autodebug
    if cfin(name, {cf(x.get("name") if is_dict(x) else x) for x in gl(load_json(ctx.catalogue), "stability_baseline")}): return []
    row = modops_autodebug.quarantine(ctx, name, modops_autodebug.catalogue_for_quarantine(ctx))
    return row["mods"] if geq(row, "status", "QUARANTINED") else print('[crash-diagnosis] {} stays on: {}'.format(name, row.get('reason'))) or []
def name_crash(ctx, report, world, since):
    if geq(world, "status", "CRASH"): verify_crash_diagnosis(ctx, report, since=since)
    if first_unnamed_crash(ctx, report, world): report["unnamed_crash"] = True
    elif off := [r["mod"] for r in rollback_fresh_autogen(ctx, report, world)] or crash_culprit(ctx, report, world): report["switched_off"] = off
def _prepare_in_session_new_game(ctx, spec):
    try: active, refs = _ap_cycle_inputs(ctx)
    except (OSError, ValueError, modops_newgame.NewGameError): return
    return mkd('spec active refs saves_dir on_hook', spec, active, refs, modops_newgame.resolve_saves_dir(ctx), _make_e3_hook(ctx))
def _record_in_session_c1(ctx, world):
    if gne(world, "status", "PASS") or ndict(c1_data := world.get("c1")) or ng(c1_data, "vistas"): return
    import modops_c1
    cfg = modops_c1.load_config()
    if vne(gated := modops_c1.gate(c1_data), 0, "PASS"): return
    probe_fg = modops_stability._try(lambda: modops_stability.tune(ctx, dry_run=True, preset=modops_c1._with_fg(sub2(cfg, "presets", 0), 1)), {})
    fg_on = gb(c1_data, "fg")
    if (gb(probe_fg, "frame_generation") and ng(probe_fg, "trp")) and not fg_on: return  # non-TRP FG-capable GPU still needs FG-on A/B comparison
    preset = modops_stability.c1_winner_preset(ctx) or modops_stability._hw_preset(ctx)
    if ndict(preset) or ng(preset, "name"): return
    winner = modops_c1._with_fg(preset, int(fg_on))
    fg_rollback = not fg_on
    if fg_rollback and not gaf(ctx, "dry"):
        modops_stability._try(lambda: _tune_with_runtime(ctx, preset=winner), None)
    rb = go_readback(ctx)
    rb_status = (rb or {}).get("status", "UNVERIFIED")
    rep_status = "PASS" if rb_status == "PASS" else ("FAIL" if rb_status == "FAIL" else "UNVERIFIED")
    rep_reason = ("C1_PASS_FG_OFF" if fg_rollback else "C1_PASS") if rep_status == "PASS" else ("READBACK_" + rb_status)
    trial = mkd('name variant status reason fg vistas',
        winner["name"], "fg-on" if fg_on else "fg-off", "PASS", gated[1], fg_on, c1_data["vistas"],
    )
    report = mkd('schema status reason presets winner fg_ab readback fg_rollback selected_fg vistas card render_dlls in_session',
        modops_c1.SCHEMA, rep_status, rep_reason, [trial], {"name": winner["name"], "preset": winner}, None, rb, fg_rollback, fg_on,
        {r["key"]: gmap(r, "frame_time") for r in c1_data["vistas"]}, modops_stability.graphics_card(ctx), modops_stability._render_dll_hashes(ctx),
        True,
    )
    _wpf(ctx, "modops-c1.json", report)
    ctx._go_report["quality_ladder"] = rep_status
    return _log_ret('[c1] {} ({}): winner {}, in-session single-launch'.format(rep_status, rep_reason, winner['name']), report)
def run_one_game_stage(ctx, args, entries):
    report = ctx._go_report
    budget = ctx._go_launch_budget
    if veq(report, "mode", "BOOT_ONLY"):
        print("[launch] single plain-profile BOOT_ONLY")
        success = launch(ctx, timeout=args.launch_timeout)
        booted = gb(info := getattr(ctx, "_last_game_launch", {}), "booted")
        report.update(plain_profile_boot="PASS" if booted else "UNVERIFIED", startup={"status": "PASS" if booted else "STARTUP_UNVERIFIED", "reason": "PLAIN_PROFILE_BOOT" if booted else "BOOT_FAILED"},
            game_closed=info.get("game_closed"), profile_restored=True, qa_safety=info.get("qa_safety"), ime=info.get("ime") or report[
                    "ime"], focus_incidents=glist(info, "focus_incidents"))
        if not (success and booted and info.get("game_closed") and budget.launch_attempts == 1 and len(budget.game_pids) == 1 and not budget.wer_clones):
            report["result"] = "BOOT_UNVERIFIED"
            return 1
        report["result"], report["prune"]["reason"] = _QT175
        return 0
    report["advisor_enabled"] = (review := modops_worldqa.advisor_wanted(ctx, args))
    print('[verify] one game: kDataLoaded -> COC Riverwood -> walk {} s -> stability {} s, full UI+camera QA, then Whiterun and dungeon '
        'visits'.format(modops_worldqa.WALK_SECONDS, modops_worldqa.IDLE_SECONDS))
    launch_ts = time.time()
    check_requested = bool(gaf(args, "save_check") or gaf(args, "_smoke"))
    pdir = ga(ctx, "profile_dir")
    ng_spec = (load_json(ctx.catalogue).get("new_game") if ga(ctx, "catalogue") and isf(ctx.catalogue) else None)
    ng_old = _json_dict(pdir / "modops-newgame-e3.json") if pdir else {}
    ng_forced = "forced" if gaf(ctx, "force_e3") or geq(os.environ, "MODOPS_FORCE_E3", "1") else ""
    ng_due = (is_dict(ng_spec) and ng_spec.get("enabled") and gt1(ng_spec, "ap_cycle") is not False
              and bool(modops_rules.decide(ctx, "new_game", ng_old.get("input_fingerprint") if geq(ng_old, "status", "PASS") else None, ng_forced)[1]))
    ng_cfg = _prepare_in_session_new_game(ctx, ng_spec) if ng_due else None
    c1_due = bool(_c1_due(ctx)) if pdir else False
    try:
        world = modops_worldqa.world_qa(ctx, review=review, save_check=check_requested, visual_checks=True, unified=True,
                                        auto_repair=True, new_game=ng_cfg, **({"c1": True} if c1_due else {}))
    except TypeError:
        world = modops_worldqa.world_qa(ctx, review=review, save_check=check_requested, visual_checks=True)
    if c1_due: _record_in_session_c1(ctx, world)
    if is_dict(wng := world.get("new_game_e3") or world.get("new_game")) and geq(wng, "status", "PASS"):
        fp_ng = modops_rules.decide(ctx, "new_game", None)[0]
        _wpf(ctx, "modops-newgame-e3.json", {**wng, **({"input_fingerprint": fp_ng} if fp_ng else {})})
        ctx._go_report["new_game_e3"] = "PASS"
    note_first_start(ctx, world)
    if check_requested:
        report["save_check"] = (save := world.get("save_check") or _unverified("NO_SAVE_CHECK_EVIDENCE"))
        print('[save-check] PASS (save {:.1f} MB, reload {:g} s)'.format(g0(save, 'size') / (1024 * 1024), g2(save, 'timings', 'reload_s',
                0))) if geq(save, "status",
                        "PASS") else print('[save-check] {} ({})'.format(save.get('status', 'UNVERIFIED'), save.get('reason', 'NO_SAVE_CHECK_EVIDENCE')))
    report["startup"], report["world_status"] = world.get("startup") or report["startup"], world.get("status", "UNVERIFIED")
    report["focus_incidents"], ime = glist(gmap(world, "evidence"), "focus_incidents"), world.get("ime") or report["ime"]
    report["ime"] = ime
    _k0 = ime.get
    print('[ime] {} (method={}, attempts={}, readback={}, error={})'.format(_k0('status', 'IME_UNVERIFIED'), _k0('method') or 'none',
            _k0('attempt_count', len(glist(ime, 'attempts'))), _k0('after'), _k0('error') or 'none'))
    # IME_UNVERIFIED is visual QA evidence, not a VERIFY_PASS veto:
    report["profile_restored"], report["game_closed"], report["plain_profile_boot"] = gis(world, "profile_restored"), gis(world,
            "game_closed"), "NOT_RUN_IN_VERIFY"
    print('[world] {} ({}; attempts {}): in-world stability {}; see modops-world.json'.format(report['world_status'], world.get('reason'),
            modops_worldqa.attempt_chain(world), 'verified' if geq(world, 'status', 'PASS') else 'not proven'))
    if (resend := g2(world, "evidence", "coc_resend")) is not None: report["coc_resend"] = resend
    if geq(world, "status", "PASS") and is_dict(resend) and geq(gmap(resend,
        "result"), "status", "SENT"): print("[world] PASS WORLD_PASS (coc resend: menu stall classified as QA trigger artifact)")
    if geq(world, "status", "UNVERIFIED") and gin(world, "reason",
            ("MENU_HUNG", "LOADING_STALL")): print(f"[world] UNVERIFIED {world['reason']}: menu responsiveness or loading stall; no coc resend")
    if (advisor_line := modops_worldqa.advisor_line(world)): print(advisor_line)
    gate = (world.get("status") == "PASS" and (not check_requested or report["save_check"].get("status") == "PASS")
            and vget(report, "startup", "status") == "PASS"
            and gis(world, "profile_restored") and gis(world, "game_closed") and ng(world, "aborted")
            and not g2(world, "evidence", "cleanup_error")
            and budget.launch_attempts == 1 + (getattr(budget, "retry", None) is not None)
            and leq(budget.game_pids, 1) and not budget.wer_clones)
    if not gate:
        report["result"], report["prune"]["reason"] = _QT177
        stalled = gin(world, "reason", _QT20)
        if (was_crash := world.get("status") == "CRASH") or stalled or (check_requested and report["save_check"].get("status") == "FAIL"):
            if stalled: world = {**world, "status": "CRASH"}
            name_crash(ctx, report, world, launch_ts)
        ar_acts = gseq(gmap(world, "auto_repair"), "actions")
        ar_off = [a["culprit"] for a in ar_acts if is_dict(a) and geq(a, "outcome", "QUARANTINED") and a.get("culprit")]
        if ar_off: report["switched_off"] = _ul([*(gseq(report, "switched_off")), *ar_off])
        ar_tools = [a["tool"] for a in ar_acts if is_dict(a) and geq(a, "outcome", "STALE_MARKED") and a.get("tool")]
        if ar_tools: report["auto_repaired_tools"] = _ul([*(gseq(report, "auto_repaired_tools")), *ar_tools])
        try: fb = __import__("modops_c1").demote(ctx.profile_dir, world, lambda p: _tune_with_runtime(ctx, preset=p))
        except Exception as exc: fb = print('[c1] perf demote failed: {}: {}'.format(type(exc).__name__, exc))
        if fb: print('[c1] perf floor failed on {}: next VERIFY uses {} (FG {})'.format(fb['from'], fb['to'], fb['fg'])), report.update(c1_perf_fallback=fb)
        if was_crash: raise ModopsError(modops_worldqa.crash_message(world))
        return 1
    report["result"] = "VERIFY_UNVERIFIED"
    print("[prune] VERIFY_PASS: remove obsolete mods, archives and old backups")
    report["prune"] = {"ran": True, "reason": "PRUNE_UNVERIFIED"}
    try: prune(ctx, entries, archives=True)
    except (RuntimeError, OSError, subprocess.SubprocessError) as exc:
        report["prune"]["error"] = str(exc)
        if isinstance(exc, RuntimeError) and nis(exc, DesktopLeaseError): raise ModopsError(f"prune refused: {exc}") from exc
        raise
    report["result"] = report["prune"]["reason"] = "VERIFY_PASS"
    return _log_ret("[launch] BOOTED: single verify launch (startup PASS, world PASS, game closed)", 0)
def run_acquire_only_inventory(ctx, entries, *, wait_seconds=None):
    _req((wait := 0 if wait_seconds is None else wait_seconds) >= 0, "--acquire-only --wait-seconds must be nonnegative")
    print('[acquire-only] inspecting {} required archive(s); wait up to {}s; no installation'.format(len((requested := [exact_nexus_file(e) if veq(e,
            "kind", "nexus") else e for e in entries if gin(e, "kind", REMOTE_KINDS) and requires_install(ctx, e)])), wait))
    found = acquire(ctx, requested, wait_seconds=wait, force=True, on_ready=None, inventory_only=True)
    for entry in requested:
        name = entry["name"]
        archive = gstr(entry, "archive")
        if name in found:
            path = found[name]
            print('[acquire-only] FOUND entry={} archive={} source={} path={}'.format(name, archive, 'cache' if _in_cache(ctx, path) else 'downloads', path))
        else: print('[acquire-only] MISSING {} file={} archive={} entry={}'.format(f"{entry['modid']}:{entry['fileid']}" if veq(entry, "kind",
                "nexus") else "-:-", entry.get('file_name') or archive, archive, name))
    missing = len(requested) - len(found)
    return _log_ret('[acquire-only] found {}, missing {}; exit {} (3=missing archives)'.format(len(found), missing, 3 if missing else 0), 3 if missing else 0)
def _go_save_check_enabled(args, settings):
    configured = gf(settings, "save_check")
    smoke = bool(gaf(args, "_smoke"))
    _req(type(configured) is bool, "local-settings save_check must be boolean (true or false)")
    explicit = bool(gaf(args, "save_check"))
    _req(not (smoke and gaf(args, "no_save_check")), "smoke requires save-check; --no-save-check is unavailable")
    return False if getattr(args, "no_save_check",
        False) or not (explicit or configured or smoke) else (_log_ret("[save-check] ignored outside VERIFY (--no-world-qa)", False) if getattr(args,
        "no_world_qa", False) else _log_ret("[save-check] enabled by " + ("--save-check" if explicit else "smoke" if smoke else "local-settings"), True))
def _require_smoke_plan(ctx, entries):
    if ga(ctx, "_size_selected") != 0: return
    expected = smoke_names(load_json(ctx.catalogue))
    _req((actual := {cfk(e, "name") for e in entries}) == expected,
            f"smoke plan changed or incomplete: missing={jc(sorted(expected - actual))}; unexpected={jc(sorted(actual - expected))}")
def go_compat_patches(ctx, entries):
    if ctx.dry or ctx.acquire_only: return {"status": "SKIPPED"}
    import modops_compat_patches as compat_patches
    try: summary = compat_patches.go_stage(ctx, entries)
    except Exception as exc: summary = _unverified(_err(exc))
    for r in (gseq(rep, "rows")) if isf(rp := ctx.profile_dir / compat_patches.REPORT_NAME) and fmtime(rp) >= getattr(ctx, "_go_started",
        0) and is_dict(rep := read_json_or(rp, {})) else ():
        if geq(r, "kind", "error") and geq(r, "state", "TRUE") and (geq(r, "class", "INCOMPATIBLE") or geq(r, "class", "OBSOLETE") and r.get("mod")):
            _req(veq(r, "class", "OBSOLETE"), f"[compat-patches] incompatible error on {r.get('plugin')}: {r.get('text') or 'see modops-compat-patches.json'}")
            add_s(vars(ctx), "_go_disable", _log_ret('[compat-patches] auto-disabled obsolete error mod: {} ({})'.format(r['mod'], r.get('plugin')), r["mod"]))
    return _log_ret("[compat-patches] " + compat_patches.summary_line(summary), summary)
def _timing(ctx, stage):
    now_t, (prev, start, rows) = time.perf_counter(), getattr(ctx, "_timings", (None, 0.0, {}))
    if prev:
        rows[prev] = round(g0(rows, prev) + now_t - start, 3)
        print('[timing] {} {:.1f}s'.format(prev, now_t - start))
        if getattr(ctx, "_go_report_writable", True):
            with suppress(OSError): _wpf(ctx, "modops-timings.json", rows)
    ctx._timings = (stage, now_t, rows)
def go_start(args):
    require_pinned_rules(ctx := Context(args))
    ctx._go_started = time.time()
    args._smoke = ctx.size == modops_size.SMOKE if ctx.size is not None else modops_size.profile_size(ctx) == modops_size.SMOKE
    _req(not (args._smoke and gaf(args, "no_world_qa")), "smoke requires world QA; --no-world-qa is unavailable")
    args.save_check, entries = _go_save_check_enabled(args, ctx.local_settings), read_catalogue(ctx)
    print("[build] " + build_identity())
    if not ctx.dry:
        ctx._go_launch_budget, ctx._install_memo, ctx._go_report, ctx._go_report_writable = GameLaunchBudget(), {}, _go_verify_record(args), False
        args._go_receipt_context = ctx
    return SimpleNamespace(ctx=ctx, args=args, entries=entries, requirements={"fallback": True}, progressive=False, rebuild=True, snap=None, tuning=None, touched=[], payload=None, deferred={}, waiting_parents=[],
                           sorted=None, retexture=False, lod=False, open=[], relaunches=0, reused=False, pipeline_started=None, error=None)
def go_dry_run(go):
    if isf(go.ctx.profile_dir / "modops-requirements-cache.json"):
        try:
            from modops_requirements import audit as requirements_audit, print_summary
            print(print_summary(requirements_audit(go.ctx, offline=True, persist=False)[1]))
        except Exception as exc: print("[requirements] audit unavailable: " + type(exc).__name__)
    print(f"DRY-RUN: {len(go.entries)} enabled entries for Skyrim {RUNTIME}; nothing written")
    said = __import__("modops_ready").words(go.ctx)["go"]
    for idx, (name, _) in enumerate((*GO_PLAN, *GO_INSTALL, *GO_BUILD, *GO_GAME), 1): print(f"{idx}. {name}: {said[name]}")
    print("Sources:", _jd(Counter(e.get("kind", "?") for e in go.entries), sort_keys=True))
    return _log_ret("Nexus is manual-click only; no website download automation", 0)
def go_preconditions(go):
    if go.ctx.acquire_only: return
    import modops_ready as ready
    free = shutil.disk_usage(go.ctx.mo2).free
    for held, mark, key in ((skyrim_running(), "SKYRIM_ALREADY_RUNNING", "GAME_RUNNING"), (modops_worldqa.mo2_running(), "MO2_ALREADY_RUNNING", "MO2_OPEN"), (free < ready.MIN_FREE, "DISK_SHORT", "DISK_SHORT")):
        if held: return safe_go_failure_notice(f"[go] {mark}: " + sub2(ready.words(go.ctx), "due", key).format(free >> 30), GO_WAIT)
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
    ctx = go.ctx
    args = go.args
    due = _json_dict(_pf(ctx, "modops-due.json"))
    weekly_due = geq(due, "run", "WEEKLY_CHECK") and g0(due, "checked") > (gnum(_json_dict(_pf(ctx, "modops-done.json")), "go_started"))
    renew_ready = gb(_json_dict(_pf(ctx, "modops-plan-review.json")), "ready")
    early_checked = False
    if not ctx.acquire_only and not weekly_due and not renew_ready and fastpath.proof(ctx):
        if isf(m2(ctx, "ModOrganizer.exe")) and ctx.game and isf(ctx.game / "SkyrimSE.exe"):
            observed = file_version(ctx.game / "SkyrimSE.exe")
            if observed == RUNTIME or observed.startswith(RUNTIME + "."):
                early_checked = True
                if (fast_code := go_decide(go)) is not None: return fast_code
                if not go.rebuild:
                    go._decided = True
                    return
    before_plan_sig = [(e.get("name"), e.get("fileid")) for e in go.entries]
    lean_rep = modops_vfs_engine.lean_run(ctx, entries=go.entries)
    if is_dict(lean_rep) and any(geq(r, "rule", "shadowed_mod") for r in gseq(lean_rep, "removed")): go.entries = read_catalogue(ctx)
    go_texture_tier(ctx, go.entries)
    describe_go_resize(ctx, load_json(ctx.catalogue), go.entries, allow_save_loss=bool(gaf(args, "allow_save_loss")))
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
            return
    if weekly_due:  # updates whose files are here or need no click; the rest goes to the download page
        try: run_update(argparse.Namespace(**{**vars(args), "apply": True, "wait_seconds": 0, "weekly": True}))
        except (ModopsError, RuntimeError, OSError, ValueError) as exc: print(f"[update] 每週更新檢查沒有完成（{_err(exc)}），沿用目前的版本")
        go.entries = read_catalogue(ctx)
    ctx._fomod_decider = _part(__import__("modops_systemone").decide_fomod_choice, texture_tier=ga(ctx, "_texture_tier"))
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
    path = _pf(ctx, "modops-plan-review.json")
    if ctx.acquire_only or nisf(path) or not (ready := (rev := _json_dict(path)).get("ready")): return
    import modops_saves, modops_size, modops_sources
    slot = ""
    try:
        sm = modops_saves.mode(ctx)
        cached = ga(ctx, "_plan_review_renewal_spec")
        ctx._plan_review_renewal_spec = None
        spec = cached[1] if cached and veq(cached, 0, sm) and is_dict(cached[1]) else modops_sources.discover_renewal_spec(ctx, discover=True, write=False,
            save_mode=sm)
        def name(s): return next(modops_size._mod_name(c) for c in sub2(spec["slots"], s, "candidates") if veq(c, "id", sub2(spec["plan"], s, "id")))
        live_ready = [s for s in ready if g2(spec["plan"], s, "decision") == "UPGRADE_REPLACE"]
        held = [s for s in live_ready if modops_saves.waits(ctx, name(s))]
        unheld = [s for s in live_ready if s not in held]
        if live_ready != list(ready) or (not unheld and held): write_json(path, {**rev, "ready": unheld, **({"held": sorted({*(gseq(rev, "held")),
            *held})} if held else {})})
        if not (slot := unheld[0] if unheld else None): return
        why = _promote_renewals(ctx, {**spec, "slots": {slot: sub2(spec, "slots", slot)}})
        write_json(path, {**rev, "ready": [s for s in unheld if s != slot], **({"held": sorted({*(gseq(rev, "held")), *held})} if held else {}),
            **({"failed": {**(gmap(rev, "failed")), slot: why}} if why else {})})
    except (ModopsError, RuntimeError, OSError, ValueError, KeyError) as exc: why = _err(exc)
    return _log_ret(f"[renew] {slot or 'renewal'}: " + (f"沒有替換（{why}），維持原本的模組" if why else "已換成較新的模組"), not why)
def go_decide(go):
    if gaf(go, "_decided"):
        go._decided = False
        return
    ctx = go.ctx
    entries = go.entries
    go.progressive = ctx._size_selected > modops_size.VERIFIED_MAX or isf(m2(ctx, "modops") / modops_vfs_engine.LAST_GOOD)
    if vne(ctx._go_report, "mode", "VERIFY"): return
    since = fastpath.stored_pipeline_started(ctx)
    size = _json_dict(_pf(ctx, "modops-size.json"))
    if go.progressive and since and size.get("deferred_names") and ng(size, "deferred_retry") and ga(ctx,
            "downloads") and ctx.downloads.is_dir() and nany((a.stat().st_mtime >= since and _archive_ext(a)
                    for a in _nexus_watch_files(ctx))): entries = [e for e in entries if cfnin(e["name"],
                            {cf(x) for x in size["deferred_names"]})]  # no new archive since the seal
    if not fastpath.current(ctx, entries, requires_install=requires_install):
        go.rebuild, go.pipeline_started = _QT178
        return
    if gates := critical_gate_failures(ctx, pipeline_started=since):
        go.rebuild, go.pipeline_started = _QT178
        return print(f"[fastpath] critical gate open ({jc((r['id'] for r in gates))}): full prelaunch pipeline required")
    print("[fastpath] SHA-256 receipt current: unchanged install, every offline step skipped")
    go.entries, go.rebuild, go.pipeline_started = entries, False, since
    if not go_tested(go): return
    ctx._go_report_writable = False  # nothing new was proved: the record of the last QA stays
    return go_final_gate(ctx)
def go_tested(go):
    import modops_ready
    inst = ga(go.ctx, "_fastpath_install")
    go.ctx._fastpath_install = None
    if vne(go.ctx._go_report, "mode", "VERIFY") or go.relaunches or gaf(go.args, "retest"): return False
    why = fastpath.untested(go.ctx,
            install_files=inst) or _c1_due(go.ctx) or ("" if (gate := modops_ready.gate(go.ctx))["ready"] else "final gate: " + jc(gate["blockers"]))
    return _log_ret("[go] " + (f"game QA due: {why}" if why else "這組模組上次已通過測試，內容沒有變動，不必再啟動遊戲"), not why)
def go_final_gate(ctx, result=None):
    import modops_ready
    result = result or modops_ready.reconfirm(ctx)
    return _log_ret(jn(("[go] " + line for line in modops_ready.gate_lines(result))), 0 if result["ready"] else 1)
def _move_into(source, target):
    if nexi(target): return mkdirs(target.parent), os.replace(source, target)
    for p in list(source.iterdir()):
        if isd(dest := _ci_child(target, p.name) or target / p.name) and isd(p): _move_into(p, dest)
        else: os.replace(p, _hidden_name(dest) if exi(dest) else dest)
    source.rmdir()
def _read_profile_strict(pf):
    eol = "\r\n" if b"\r\n" in (raw := pf.read_bytes()) else "\n"
    for enc in (("utf-8-sig",) if raw.startswith(b"\xef\xbb\xbf") else ("utf-8", "cp1252", *(() if os.name != "nt" else ("mbcs",)))):
        try: return raw.decode(enc), enc, eol
        except UnicodeDecodeError: continue
    raise UnicodeDecodeError("utf-8", raw, 0, min(1, len(raw)), f"undecodable profile file: {pf}")
def _other_enabled_plugins(ctx, skip_cf):
    dirs = ([_mod(ctx, m) for m in enabled_mods(ctx.profile_dir) if cfne(m, skip_cf)]
            if ga(ctx, "profile_dir") and isf(_pf(ctx, "modlist.txt")) else [])
    if ga(ctx, "game"): dirs.append(Path(ctx.game, "Data"))
    paths = [p for d in dirs if isd(d) for p in try_or(lambda d=d: list(d.iterdir()), (), OSError)
             if isf(p) and _suf(p) in _PLUGIN_EXTS]
    return {_low(p) for p in paths}, paths
def adjust_installed(ctx, entries):
    for entry in entries:
        if not _plain_dir(folder := _mod(ctx, entry["name"])): continue
        for sub in [p for p in folder.iterdir() if cfin(p.name,
                LONE_FOLDERS) and _plain_dir(p)]: _log_ret('[install] {}: moved {}/ under meshes/'.format(entry['name'], sub.name),
                        _move_into(sub, folder / LONE_FOLDERS[ncf(sub)]))
        meta = installed_meta(ctx, entry)
        wanted = normalized_exclusions(entry)
        if gnin(entry, "kind", REMOTE_KINDS) or not meta or {p.casefold() for p in gl(meta, "excluded")} == {p.casefold() for p in wanted}: continue
        back = [(p, _find_ci_file(folder, p + ".mohidden")) for p in gl(meta, "excluded") if cfnin(p, {w.casefold() for w in wanted})]
        if any(not hidden and _find_ci_file(folder, p) is None for p, hidden in back): continue  # deleted by an older install: only the archive brings it back
        def is_rp(w): return "/" not in w and _suf(Path(w)) in _PLUGIN_EXTS
        to_hide = [p for p in (_find_ci_file(folder, w) for w in wanted) if p is not None]
        root_hide = {_low(p) for p in to_hide if p.parent == folder and _suf(p) in _PLUGIN_EXTS}
        other_plugs, other_paths = _other_enabled_plugins(ctx, _low(folder)) if root_hide or any(map(is_rp, wanted)) else (set(), [])
        if need_chk := root_hide - other_plugs:
            same = [p for p in folder.iterdir() if isf(p) and _suf(p) in _PLUGIN_EXTS and _low(p) not in root_hide]
            for pp in [*other_paths, *same]:
                ms = try_or(lambda p=pp: {m.casefold() for m in _vfs_tes4(p)["masters"]}, set(), (OSError, ValueError, _serr))
                if hit := need_chk & ms: raise ModopsError('EXCLUDE_MASTER_REFERENCED: {} is required by {}'.format(sorted(hit)[0], pp.name))
        for hidden in (h for _, h in back if h): os.replace(hidden, hidden.with_name(hidden.name[:-len(".mohidden")]))
        for path in to_hide: os.replace(path, path.with_name(path.name + ".mohidden"))
        hid_plugs = {_low(Path(w)) for w in wanted if is_rp(w)
                     and _find_ci_file(folder, w) is None and _find_ci_file(folder, w + ".mohidden") is not None}
        upd_meta = {**meta, "excluded": wanted}
        if hid_plugs and is_list(meta.get("plugins")): upd_meta["plugins"] = [p for p in meta["plugins"] if cfnin(p, hid_plugs)]
        if (strip_plugs := hid_plugs - other_plugs) and ga(ctx, "profile_dir"):
            for fn in _QT25:
                if isf(pf := _pf(ctx, fn)):
                    text, enc, eol = _read_profile_strict(pf)
                    lines = text.splitlines()
                    kept = [ln for ln in lines if _scf(ln.lstrip("*")) not in strip_plugs]
                    if lne(kept, len(lines)): atomic_replace_bytes(pf, (eol.join(kept) + (eol if kept else "")).encode(enc), durable=True)
        write_json(folder / ".modops-install.json", _log_ret(f"[install] {entry['name']}: excluded files applied in place", upd_meta))
        vars(ctx).setdefault("_install_memo", {}).clear()
def go_snapshot(go):
    ctx = go.ctx
    entries = go.entries
    adjust_installed(ctx, entries)
    ctx.seven_zip = ensure_7zip(ctx)
    if needs_pandora(entries): ctx.pandora = with_dotnet(ctx, ensure_pandora, ctx)
    print(f"[plan] {len(entries)} selected catalogue entries")
    print('[plan] size {}: {} selected catalogue entries ({} entries belong to larger sizes)'.format(ctx._size_selected, len(entries), ctx._size_higher_count))
    if modops_size.size_label(ctx._size_selected) == "UNVERIFIED":
        print('[size] {} UNVERIFIED: sizes above {} have no static unattended-install audit'.format(ctx._size_selected, modops_size.VERIFIED_MAX))
    modops_stability.hardware_report(ctx, dxgi=True)
    if (disk := modops_stability.disk_preflight(ctx, entries))["warnings"]: print("[disk-preflight] " + "; ".join(disk["warnings"]))
    print_incomplete_payload(payload_report(ctx, entries))
    root_files = suniq(check_skse_sources(ctx) + [p.name for p in ctx.game.glob("skse64_*.dll")] + ["skse64_loader.exe", "d3dx9_42.dll"])
    go.touched = [e["name"] for e in entries if gin(e, "kind", REMOTE_KINDS) and (flattened_install(_mod(ctx, e["name"])) or requires_install(ctx,
            e))] + ["ModOps - MCM Presets", "ModOps - CHT Fill", "ModOps - CHT Lstring Repair", "ModOps - First Run"]
    if os.environ.get("MODOPS_SKSE_ARCHIVE"): go.touched.append("SKSE Scripts")
    reserved_sep = set(_separator_inputs(ctx, entries))
    if isd(_mod(ctx)): go.touched += [f.name for f in _mod(ctx).iterdir() if _low(f) not in reserved_sep and _separator_managed(f)]
    stale = list({_low(p): p for p in (*autogen.stale_dyndolod_resources(ctx, entries), *stale_owned_mods(ctx, entries))}.values())
    go.touched += [p.name for p in stale]
    ctx._modops_created_separators = set()
    go.snap = ctx._go_rollback_snapshot = snapshot(ctx, mods=go.touched, game_files=root_files)
    retire_stale_owned_mods(ctx, stale)
    autogen.disable_extra_dyndolod_resources(ctx, entries)
def go_install(go):
    ctx = go.ctx
    entries = go.entries
    print("[install] import verified arrivals into original MO2/new owned profile")
    from modops_requirements import audit_installed_masters, curated_only, deactivate_waiting_parents, print_summary
    refusal = None
    refused_names = set()
    if (audited := ng(go.requirements, "fallback")):
        try: go.waiting_parents = deactivate_waiting_parents(ctx, entries, pending_providers=scheduled_provider_names(ctx, entries))
        except ModopsError as exc:
            refusal = str(exc)
            refused_names = set(getattr(exc, "affected", ()))
            print(f"[requirements] REFUSED unsafe deactivation: {refusal}; offering required Nexus downloads")
            print(f"[requirements] WARNING: unsafe deactivation skipped; parents kept as they were: {refusal}")
    mkdirs(_mod(ctx))
    ensure_skse(ctx)
    ensure_engine_part2(ctx)
    try: first_run = modops_first_run.install(ctx)
    except modops_first_run.FirstRunError as exc: raise ModopsError(f"[first-run] prelaunch component FAILED: {exc}") from exc
    print("[first-run] " + first_run["status"] + " " + first_run["sha256"])
    waiting = {}
    installed = set()
    ready_mods = {cfk(row, "name") for row in entries if not requires_install(ctx, row)}
    def install_arrival(entry, archive):
        waiting[entry["name"]], changed = (entry, archive), True
        while changed:
            changed = False
            for name, (cand, payload_archive) in [(n, row) for n, row in waiting.items() if all(cf(req) in ready_mods for req in gseq(row[0], "requires"))]:
                try: install_one(ctx, cand, payload_archive, replace=isd(_mod(ctx, cand["name"])))
                except (ModopsError, zipfile.BadZipFile, zlib.error, subprocess.TimeoutExpired, UnicodeError, RuntimeError) as exc:  # OSError still aborts
                    if not (go.progressive and deferrable_install_error(exc)): raise
                    go.deferred[name] = _log_ret('[install] {} {}: {}'.format('DEFERRED FOMOD' if isinstance(exc,
                            FomodEscalation) or 'FOMOD' in str(exc) else 'DEFERRED', name, exc), _err(exc))
                else: ready_mods.add(name.casefold()) or installed.add(name)
                del waiting[name]
                changed = True
    try: incoming = acquire(ctx, entries, wait_seconds=0 if go.progressive else go.args.wait_seconds, on_ready=install_arrival, deferred=go.deferred if go.progressive else None)
    except ModopsError as exc:
        if (refusal is None and not go.progressive) or nsw(str(exc), "waiting for ") or "manually clicked Nexus downloads" not in str(exc): raise
        outstanding = [e for e in entries if geq(e, "kind", "nexus") and vnin(e, "name", getattr(ctx, "verified_nexus_md5", {})) and requires_install(ctx, e)]
        if not go.progressive and not (outstanding and refused_names and all(e.get("auto_requirement_of") and all(cf(p) in refused_names for p in e["auto_requirement_of"]) for e in outstanding)): raise
        incoming = {}
        print("[requirements] WARNING: " + str(exc))
    if go.progressive and (unready := {cfk(e, "name") for e in entries if vin(e, "name", go.deferred) or vin(e, "name", waiting) or (gin(e, "kind",
            REMOTE_KINDS) and vnin(e, "name", installed) and vnin(e, "name", getattr(ctx, "verified_nexus_md5", {})) and requires_install(ctx, e))}):
        while (more := {cfk(e, "name") for e in entries if cfnin(e["name"], unready) and unready & {cf(r) for r in gt(e, "requires")}}): unready |= more
        ctx._go_deferred, entries = sorted(e["name"] for e in entries if cfin(e["name"], unready)), [e for e in entries if cfnin(e["name"], unready)]
        waiting = _log_ret('[acquire] DEFERRED {} entry(s) pending download/FOMOD; size {} continues with {} ready mods'.format(len(unready),
                ctx._size_selected, len(entries)), {})
    if waiting:
        _req(refusal is not None, "downloaded parent(s) waiting for required installed mods: " + jc(sorted(waiting)))
        print("[requirements] WARNING: downloaded mods held for dependencies: " + jc(sorted(waiting)))
    if refusal is not None:
        print('[requirements] waiting for {} new requirement(s): {} (parents kept as they were)'.format(len((missing_req := [e["name"]
                for e in entries if e.get("auto_requirement_of") and nisd(_mod(ctx, e["name"]))])), jc(sorted(missing_req)) or 'none'))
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
    go.entries, go.payload = entries, payload_report(ctx, entries, [e["name"] for e in entries if vin(e, "name", incoming) or vin(e, "name", installed)])
    print_incomplete_payload([row for row in go.payload if row.get("reason")])
    repair_mod_acls(ctx)
def retire_superseded(ctx, entries):
    import modops_saves as _saves
    save = None if gaf(ctx, "allow_save_loss") else _saves.playthrough(ctx)
    active = _saves._active(ctx) if save else None
    live = {cfk(e, "name") for e in entries
            if isd(_mod(ctx, e["name"])) and not _no_game_payload(_mod(ctx, e["name"]), e)}
    cands = [e for e in entries if ng(e, "save_held")
             and is_list(sb := e.get("superseded_by")) and sb
             and all(cf(s) in live for s in sb)]
    drop = {cfk(e, "name") for e in cands}
    if save and drop:
        while True:
            kept = {cfk(e, "name") for e in cands if cfin(e["name"], drop)
                    and isd(_mod(ctx, e["name"]))
                    and _saves.unsafe(save, [_mod(ctx, e["name"])],
                                      [_mod(ctx, str(s)) for s in e["superseded_by"]], active, drop)}
            if not kept: break
            drop -= kept
    if not drop: return entries
    repo_cat = (ROOT / 'config/modlist-catalog.json').resolve()
    if (not _dry(ctx) and ga(ctx, "catalogue")
            and isf(cp_cat := Path(ctx.catalogue)) and cp_cat.resolve() != repo_cat):
        raw = load_json(cp_cat)
        rows = [{**r, "enabled": False} if is_dict(r)
                and gcf(r, "name") in drop else r for r in gseq(raw, "entries")]
        write_catalogue(cp_cat, {**raw, "entries": rows})
        ctx._selected_catalogue_hash = hash_file(cp_cat)
    gone = set(drop)
    while more := {cfk(e, "name") for e in entries if cfnin(e["name"], gone)
                   and any(cf(n) in gone for k in _QT24 for n in (gseq(e, k)))}:
        gone |= more
    return [e for e in entries if cfnin(e["name"], gone)]
def deferrable_install_error(exc):
    return False if isinstance(exc, RuntimeError) and not isinstance(exc,
        NotImplementedError) and not (type(exc) is RuntimeError and _QR179.search(str(exc))) else nrx(_QR180, str(exc))
def go_profile(go):
    ctx = go.ctx
    try: mkdirs(_mod(ctx, "ModOps - MCM Presets"))
    except OSError as exc: print(f"[mcm] warning: cannot create preset overlay: {exc}")
    hide_stale_generator_copies(ctx)
    hide_excluded_local_files(ctx, go.entries)
    hide_dead_rule_files(ctx)
    try:
        if modops_sort.write_purposes(ctx):  # mods that joined without a Chinese note
            made = {e["name"]: e for e in load_json(ctx.catalogue)["entries"]}
            for e in go.entries: e.update({k: v for k in _QT23 if (v := g2(made, e["name"], k))})
    except Exception as exc: print(f"[mo2] new mods get their note later: {_err(exc)}")
    print("[sort] deterministic fallback order")
    write_profile(ctx, go.entries)
    if isf(s_ini := _pf(ctx, "settings.ini")):
        raw_s = profile_text(s_ini)
        upd_s = _QR181.sub(r"\1=true", raw_s)
        for k in _QT22:
            if not _rs(rf"(?im)^{k}\s*=", upd_s): upd_s = upd_s.rstrip() + f"\n{k}=true\n"
        if upd_s != raw_s: write_text(s_ini, upd_s)
    path = modops_size.commit_go_size(ctx, load_json(ctx.catalogue))
    if names := ga(ctx, "_go_deferred"): write_json(path, mku(load_json(path), 'deferred deferred_names deferred_reasons deferred_retry',
        len(names), names, go.deferred, gaf(ctx, "_acquire_retry"),
    ))
def go_settings(go):
    print("[tune] EngineFixes, Display Tweaks, local profile INIs")
    ctx, go.tuning = go.ctx, modops_stability.tune(go.ctx)
    try:
        report = modops_mcm.apply(ctx.mo2, ctx.profile_dir, (presets := load_json(ROOT / 'config/mcm-presets.json')), dry_run=False, snapshot_dir=go.snap)
        require_mcm_presets(report)
        go_mcm_verify(ctx, presets, report)  # E6a: the apply just ran, so a FAIL is real
        modops_mcm.apply_runtime_settings(ctx)
    except ModopsError: raise
    except Exception as exc: raise ModopsError(f"[mcm] preset application FAILED: {exc}") from exc
    try: print(f"[oar] {__import__('modops_oar').apply(ctx)}")  # animations that never play because another mod always wins
    except Exception as exc: print(f"[oar] the animation order stays as it is: {_err(exc)}")
def go_clean_plugins(ctx):
    print(f"[clean-masters] {_jd(clean_official_masters(ctx))}")
    try:
        if not (dirty := modops_vfs_engine.dirty_plugins(ctx)["clean"]): return False
        if xedit_executable(ctx) is None: __import__("modops_xedit").ensure_xedit(ctx)
        paths = plugin_paths(ctx.mo2, ctx.game, enabled := ordered_mods(ctx.profile_dir))
        snapshot(ctx, mod_files=[sub2(paths, n.casefold(), "path") for n in dirty], include_profile=False)
        rows = run_quick_auto_clean(ctx, dirty, enabled)
    except (ModopsError, OSError, ValueError, KeyError, subprocess.SubprocessError) as exc: return _log_ret(f"[clean-plugins] skipped: {_err(exc)}", False)
    print("[clean-plugins] " + "; ".join(f"{r['plugin']} {r['status']}" + (f" ({r['reason']})" if r.get("reason") else "") for r in rows))
    return any(r.get("changed") for r in rows)
def _active_set(ctx): return frozenset(p.casefold() for p in active_plugins_list(ctx.profile_dir))
def go_sort(go):
    from modops_stability import _sync_active_plugins_after_isolation, capacity, LOOT_PIN, loot_sort, skse_scan
    ctx = go.ctx
    masterlist = go.ctx.tools / "loot-data/games/Skyrim Special Edition/masterlist.yaml"
    first_install = nisf(masterlist)
    if go.sorted is None: go_clean_plugins(ctx)
    print("[capacity] 254 full / 4096 light; flag only safe ESPs")
    cap = annotate_plugin_light_mismatches(ctx, capacity(ctx, fix=True), go.entries)
    write_state_receipt(ctx, "modops-capacity.json", cap)
    _req(nv(cap, "over_capacity"), "plugin capacity exceeded; see modops-capacity.json")
    plugin_gate(ctx, fix=True)
    print("[skse-scan] report SKSE DLL header and latest-launch evidence")
    scan = skse_scan(ctx, fix=False, exempt_mods=[x["name"] for x in gl(load_json(ctx.catalogue), "stability_baseline")])
    if scan.get("would_disable"): print(f"[skse-scan] {vl(scan, 'would_disable')} mods rejected in the latest matching-runtime log")
    _wpf(ctx, "modops-skse-scan.json", scan)
    _sync_active_plugins_after_isolation(ctx)
    print(f"[loot] LOOT {LOOT_PIN['tag']} on a plugin-only view outside MO2 (pinned hash)")
    loot = go_loot(ctx, loot_sort)
    if first_install and isf(masterlist) and go_clean_plugins(ctx): loot = go_loot(ctx, loot_sort)  # the first LOOT run brought the list of dirty plugins
    lock_lod_order(ctx)
    _wpf(ctx, "modops-loot.json", loot)
    go.sorted = _active_set(ctx)
def go_textures(go):
    ctx = go.ctx
    go_deleted_records_gate(ctx)
    rep = run_texture_qa(ctx, go.entries, changed_mods=go.touched)
    if geq(rep, "purple_gate", "FAIL") and (made := repair_textures(ctx, rep)): rep = run_texture_qa(ctx, go.entries, changed_mods=[*go.touched, *made])
    rep = _auto_quarantine_purple(ctx, go.entries, rep, go.touched)
    pg = int(gnum(rep, "purple_pgpatcher"))
    dyn = int(gnum(rep, "purple_dyndolod")) or sum(
        1 for r in gseq(rep, "rows")
        if is_dict(r) and geq(r, "severity", "PURPLE") and "dyndolod output" in gcf(r, "mod")
    )
    pg_ok = not pg or (any("pgpatcher output" in cfk(e, "name") for e in go.entries if gt1(e, "enabled")) and find_pgpatcher(ctx) is not None)
    own = bool(pg + dyn) and geq(rep, "purple_outside_allowlist", pg + dyn) and pg_ok
    _req(gne(rep, "purple_gate", "FAIL") or own,
            f"purple texture gate FAIL ({g0(rep, 'purple_outside_allowlist')} winning meshes outside allowlist); see modops-textures.json")
    go.retexture = gne(rep, "status", "COMPLETE") or gne(rep, "purple_gate", "PASS")  # a partial or failed first pass is always redone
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
    ctx = go.ctx
    result = run_lod_chain(go.ctx, go.entries)
    go.lod = geq(result, "status", "CURRENT")
    if failed := lod_grass_failure(result, None): go.open.append(_log_ret(f"[lod] {failed}：遠景 LOD 沒有建好，其他項目繼續，下次會再試", failed))
    if not go.lod: return
    if any(geq(r, "kind", "lod") for r in ga(ctx, "_autogen_fresh") or ()):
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
    if nany((geq(r, "kind", "lod") for r in ga(go.ctx, "_autogen_fresh") or ())): return
    before = go.ctx._go_report.get("conflict_patch")
    if geq(go_conflict_patch(go.ctx, go.entries) or {}, "status", "CURRENT") and before: go.ctx._go_report["conflict_patch"] = before
def go_chinese(go):
    ctx = go.ctx
    print("[localize] existing zh-TW and font overlays")
    localize(ctx, go.entries)
    print("[cht] generate Traditional Chinese fill")
    repair_cht_fill_private_acl(ctx)
    go_cht_fill(ctx, lstring=g2(ctx._go_report, "conflict_patch", "status") == "GENERATED")  # the generators' own repair pass covered everything else
    if ctx.lang != "en": __import__("modops_model_translate").go_model_translation(ctx, refill=lambda: go_cht_fill(ctx, lstring=False))
def go_faces(go):
    print("[face-forward] repair winning NPCs whose head parts no longer exist")
    go.retexture |= gb(go_face_forward(go.ctx, go.entries) or {}, "changed")
def go_grass(go):
    ctx = go.ctx
    unsafe = []
    if modops_done.grass_off(ctx): return print("[grass] this list uses no grass cache")
    def build(c, **kw):
        try: return modops_stability.grass_precache(c, **kw)
        except Exception as exc:
            if _grass_safety_failure(exc): unsafe.append(exc)
            raise
    try: inputs = modops_ngio.fingerprint(ctx)
    except Exception: inputs = ""
    result = autogen.grass_after_verify(ctx, _scale(ctx), autogen.default_hooks(ctx), grass_precache=build, fingerprint=inputs)
    try: grass = {} if unsafe else ({"status": result["cache"]} if geq(result, "status", "CURRENT") and result.get("cache") else build(ctx, execute=False))
    except (ValueError, OSError, subprocess.TimeoutExpired) as exc: grass = {"status": "SKIPPED", "reason": str(exc)}
    if unsafe: raise unsafe[0]
    grass.update(runtime_evidence="UNVERIFIED", policy=grass_apply_policy(ctx, grass), **({"build": result} if gnin(result, "status", _QT21) else {}))
    _wpf(ctx, "modops-grass-status.json", grass)
    print('[grass] {}: cache {}; offline evidence only, runtime UNVERIFIED'.format(result.get('status'), grass['status']))
    if failed := lod_grass_failure(None, result): go.open.append(_log_ret(f"[grass] {failed}：草地快取沒有建好，其他項目繼續，下次會再試", failed))
def go_gates(go):
    ctx = go.ctx
    entries = go.entries
    _wpf(ctx, "modops-baseline.json", baseline := modops_stability.baseline_status(ctx, entries))
    _req(baseline["ready"],
            "stability baseline missing/outdated: " + jc((x["name"]
                    for x in baseline["blockers"][:12])) + " (see modops-baseline.json). Installation retained for resumability.")
    if baseline["unverified"]: print("[baseline] UNVERIFIED publisher/runtime or installed versions: " + jc(baseline["unverified"][:14]))
    plugin_gate(ctx, fix=True)
    repair_active_masters(ctx)
    import modops_saves
    _req(not (gone := modops_saves.lost(ctx)), modops_saves._say(ctx, "lost", (", " if _en(ctx) else "、").join(gone[:3])))
    require_generator_ownership(ctx)
    require_valid_load_order(ctx)
    _wpf(ctx, "modops-order.json", {"schema": "modops.order.v1", "problems": (wrong := modops_sort.problems(ctx))})
    print(f"[order] {len(wrong)} problem(s): translated copies carry the game data of their mod, patches win over the mod they are made for")
    go.open += [_log_ret("[order] " + line, line) for line in wrong[:20]]
    go_refcount_report(ctx)
    cap = post_cht_capacity_gate(ctx, modops_stability.capacity, entries)
    try:
        report = modops_vfs_engine.compat(ctx, entries=entries, payload=go.payload)
        if not _dry(ctx):
            import modops_autodebug as ad
            for _ in range(len(entries) + 1):
                bad = sorted({
                    r["name"] for r in gseq(report, "mods") if r.get("enabled")
                    and any(geq(a, "kind", "skse_dll") and a.get("effective") and gin(a, "status", _QT_BAD_DLL) for a in gseq(r, "artifacts"))
                })
                got = [q for m in bad if ad.can_quarantine(ctx, m, entries)[0] and geq(q := ad.quarantine(ctx, m, entries), "status", "QUARANTINED")]
                if not got: break
                qmods = [x for q in got for x in (q.get("mods") or (q["mod"],))]
                vars(ctx).setdefault("_go_disable", set()).update(qmods)
                if is_list(go.payload):
                    qset = {x.casefold() for x in qmods}
                    go.payload = [r for r in go.payload if not (is_dict(r) and gcf(r, "name") in qset)]
                report = modops_vfs_engine.compat(ctx, entries=entries, payload=go.payload)
        print(modops_vfs_engine.compat_summary(report))
    except Exception as exc: raise ModopsError('[compat] compat check unavailable: {}: {}'.format(type(exc).__name__, exc)) from exc
    require_compatible_plugins(report)
    if go.lod: go_lod_gate(ctx, cap)
    ctx._go_report["static_checks"] = __import__("modops_audit").static_findings(ctx)
    for line in ctx._go_report["static_checks"]: print("[static] " + line)
    if go.retexture:
        lod_mods = [m for m in (gseq(autogen.lod_chain_state(ctx), "present")) if is_text(m)] if ga(ctx, "mo2") else []
        changed = [*(e["name"] for e in entries if geq(e, "kind", "generated")), *lod_mods, "ModOps - Conflict Patch", "ModOps - CHT Fill"]
        run_texture_qa(ctx, entries, changed_mods=changed)
def go_lod_gate(ctx, cap):
    is_master, tail, masters_of = _lod_order_inputs(ctx)
    is_light, where = _esl_lookup(ctx)
    report = modops_lod.post_lod_report(
        ctx, cap, implicit=[n for n in implicit_game_plugins(ctx) if cfin(n, where)],
        is_master=is_master, is_light=is_light, tail=tail, masters_of=masters_of,
        fingerprint_now=autogen.lod_fingerprint(ctx), count_refs=modops_vfs_engine.count_refs,
    )
    _wpf(ctx, modops_lod.GATES_FILE, report)
    _req(veq(report, "status", "PASS"), f"LOD gate FAIL ({modops_lod.GATES_FILE}): " + "; ".join(report["problems"][:4]))
def go_final_scan(go):
    final_english_report(go.ctx)
    require_critical_gates(go.ctx)
def go_gpu_wait(go):
    import modops_ready
    if dry := modops_ready.dry_judges(go.ctx):
        raise ModopsError(f"AI quota exhausted ({jc(dry)}); no model can review the game screen. Testing resumes automatically when quota returns."
                if getattr(go.ctx, "lang", "zh") == "en" else f"AI 額度用完（{'、'.join(dry)}），測試畫面沒有人能判讀；額度恢復後會自動接續")
    if not _en(go.ctx) or cht_fill_enabled(go.ctx.profile_dir):
        check_cht_fill_receipt(_mod(go.ctx, "ModOps - CHT Fill"), "before-launch", cht_fill_enabled(go.ctx.profile_dir))
    game_launch_claim(None)
def go_again(go):
    report = go.ctx._go_report
    retried = gseq(report, "_retried_tools")
    fresh_tools = [t for t in gseq(report, "auto_repaired_tools") if t not in retried]
    if go.relaunches >= CRASH_RELAUNCHES or not (report.get("switched_off") or report.get("unnamed_crash") or fresh_tools): return False
    off = report.pop("switched_off", [])
    _ = report.pop("unnamed_crash", None)
    report.pop("auto_repaired_tools", None)
    if fresh_tools: report.setdefault("_retried_tools", []).extend(fresh_tools)
    go.relaunches, go.rebuild, go.ctx._go_launch_budget = go.relaunches + 1, True, GameLaunchBudget()
    push(report, "crash_relaunches", mkd('switched_off auto_repaired_tools world_status crash_diagnosis',
        off, fresh_tools, report.get("world_status"), report.pop("crash_diagnosis", None),
    ))
    msg = (f"遊戲測試時當機，已關閉「{'、'.join(off)}」" if off else
           f"遊戲測試發現可自動重做工具（{'、'.join(fresh_tools)}）" if fresh_tools else
           "遊戲測試沒有通過，看不出是哪個模組，先不關任何東西")
    print('[go] {}，重新整理後再測一次（第 {} 次，最多 {} 次）'.format(msg, go.relaunches, CRASH_RELAUNCHES))
    return True
@contextlib.contextmanager
def beside_the_test(ctx):
    world = _pf(ctx, "modops-world.json")
    atomic_replace_bytes(_pf(ctx, EVIDENCE_ASIDE), b"+" + world.read_bytes() if isf(world) else b"")
    budget, ctx._go_launch_budget = ctx._go_launch_budget, None
    try: yield
    finally:
        ctx._go_launch_budget = budget
        evidence_back(ctx)
def evidence_back(ctx):
    world = _pf(ctx, "modops-world.json")
    aside = _pf(ctx, EVIDENCE_ASIDE)
    if nisf(aside): return
    if data := aside.read_bytes(): atomic_replace_bytes(world, data[1:])
    else: unlink_ok(world)
    aside.unlink()
def list_key(ctx):
    def mine(n): return n.startswith("ModOps - ") or LOD_OUTPUT.match(n)
    mods = autogen.enabled_mods(ctx.profile_dir)
    made = {_low(p) for n in mods if mine(n) for p in (_mod(ctx, n)).glob("*.es[pml]")}
    return sha256_json([[n for n in mods if not mine(n)], [p for p in active_plugins_list(ctx.profile_dir) if cfnin(p, made) and nsw(p, "ModOps - ")]])
def note_first_start(ctx, world):
    if g2(world, "evidence", "data_loaded"): _wpf(ctx, FIRST_START, {"list": list_key(ctx), "at": time.time()})
def go_first_start(go):
    ctx = go.ctx
    if vne(ctx._go_report, "mode", "VERIFY") or geq(_json_dict(ctx.profile_dir / FIRST_START), "list", list_key(ctx)) or not {"grass", "texgen",
            "dyndolod"} & modops_rules.pending(ctx).keys(): return
    print("[first-start] 模組清單有變：先開一次遊戲到主選單，再做草地和遠景")
    since = time.time()
    with beside_the_test(ctx): res = modops_worldqa.world_qa(ctx, menu_only=True)
    print(f"[first-start] {res.get('reason')}")
    note_first_start(ctx, res)
    stalled = gin(res, "reason", _QT20)
    if gne(res, "status", "CRASH") and not stalled: return
    name_crash(ctx, ctx._go_report, {**res, "status": "CRASH"} if stalled else res, since)
    if go_again(go): return 1
    if ctx._go_report.get("switched_off") or stalled or geq(res, "reason", "DLL_DIALOG"): raise ModopsError(modops_worldqa.crash_message(res))
def go_game(go):
    ctx = go.ctx
    report = go.ctx._go_report
    try: outcome = run_one_game_stage(ctx, go.args, go.entries)
    except ModopsError:
        if not (report.get("switched_off") or report.get("unnamed_crash")) or go.relaunches >= CRASH_RELAUNCHES: raise
        outcome = 1
    if outcome and go_again(go): return 1
    if not _en(ctx) or cht_fill_enabled(ctx.profile_dir):
        try: check_cht_fill_receipt(_mod(ctx, "ModOps - CHT Fill"), "after-game", cht_fill_enabled(ctx.profile_dir))
        except ModopsError as exc:
            print("[cht] " + str(exc))
            if geq(report, "result", "VERIFY_PASS"): post_verify_failed(ctx, "CHT_FILL_RECEIPT")
            return 1
    if outcome or go_readback_failed(ctx, outcome): return outcome or 1
    if veq(report, "mode", "VERIFY"): autogen.clear_pending_lod(ctx)
def _c1_due(ctx): return why if (why := gs_s(_json_dict(_pf(ctx, "modops-c1.json")), "reason")).startswith("C1_STALE") else ""
def go_quality(go):
    ctx = go.ctx
    if vne(ctx._go_report, "mode", "VERIFY") or not _c1_due(ctx): return
    with beside_the_test(ctx):
        try: ctx._go_report["quality_ladder"] = go_c1(ctx).get("status")
        except (ModopsError, OSError, ValueError, KeyError, subprocess.SubprocessError) as exc: print(f"[c1] 畫質測試沒有完成（{_err(exc)}），沿用目前的設定")
def go_new_game(go):
    if geq(go.ctx._go_report or {}, "new_game_e3", "PASS"):
        if pdir := ga(go.ctx, "profile_dir"):
            if is_dict(old := _json_dict(ep := pdir / "modops-newgame-e3.json")) and geq(old, "status", "PASS"):
                if fp := modops_rules.decide(go.ctx, "new_game", None)[0]: write_json(ep, {**old, "input_fingerprint": fp})
        return
    return e3_last_step(go.ctx, 0) or None
GO_PLAN, GO_INSTALL, GO_BUILD, GO_GAME = (
    tuple((k, globals()[fn]) for k, fn in _GO_STEPS[s]) for s in _QT19
)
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
    ctx = go.ctx
    old = _json_dict(go.ctx.profile_dir / "modops-verify.json")
    new, go.reused = {k: v for k, v in ctx._go_report.items() if k in _QT18}, True
    ctx._go_report = {**old, **new, "reused_from": old.get("last_clean_verify")}
    ctx._go_launch_budget.launch_attempts, ctx._go_launch_budget.game_pids = g0(old, "launch_attempts"), set(gseq(old, "game_pids"))
    ctx._go_started = go.pipeline_started = fastpath.stored_pipeline_started(ctx)
    return _log_ret(f"[go] 沿用 {gs_s(old, 'last_clean_verify')[:10]} 的測試結果", 0)
def go_finish(go, outcome):
    ctx = go.ctx
    if vne(ctx._go_report, "mode", "VERIFY"): return outcome
    _timing(ctx, "report")
    if go.open: ctx._go_report["open_steps"] = go.open
    done = go_done_report(ctx, pipeline_started=go.pipeline_started)
    outcome = critical_outcome(done, outcome) or int(bool(go.open))
    try: fastpath.final_seal(ctx, go.entries, outcome, done, pipeline_started=go.pipeline_started or ctx._go_started)
    except _E_OVT as exc: print("[fastpath] final seal refused: " + type(exc).__name__)
    if outcome == 0 and geq(done or {}, "status", "DONE"): write_json(m2(ctx, "modops") / modops_vfs_engine.LAST_GOOD, {"at": time.time()})
    if go.reused: return go_final_gate(ctx)
    if done and done.get("ready"): go_final_gate(ctx, done["ready"])
    return outcome
@_exclusive_go_profile
@_record_go_verification
def run_go(args):
    go = go_start(args)
    if go.ctx.dry: return go_dry_run(go)
    hcache = m2(go.ctx, 'modops/tool-inputs/stat-hashes.marshal')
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
    rows = modops_done.critical_rows(ctx, go_started=ga(ctx, "_go_started"), pipeline_started=pipeline_started)
    if warn:
        for row in (row for row in rows if row.get("warning")): print('[critical] WARN {}: {}'.format(row['id'], row['warning']))
    return [r for r in rows if vne(r, "status", modops_done.DONE)]
def _critical_text(rows): return "; ".join('{} {}: {}'.format(r['id'], r['status'], r['reason']) for r in rows)
def require_critical_gates(ctx, *, pipeline_started=None):
    _req(not (failures := critical_gate_failures(ctx, pipeline_started=pipeline_started, warn=True)), "critical gate FAIL, game not launched: " + _critical_text(failures))
def critical_outcome(report, outcome):
    failures = modops_done.critical_open(report)
    return safe_go_failure_notice("[done] critical row NOT_DONE, exit 1: " + _critical_text(failures), 1) if outcome == 0 and failures else outcome
def go_readback_failed(ctx, outcome):
    if outcome != 0 or vne(ctx._go_report, "mode", "VERIFY"): return False
    if vne(readback := go_readback(ctx), "status", "FAIL"): return False
    post_verify_failed(ctx, "READBACK: " + "; ".join(readback["differences"][:5]))
    return True
def go_done_report(ctx, *, pipeline_started=None):
    if ctx.dry: return
    ctx._done_written = True
    try:
        report = ga(ctx, "_go_report")
        budget = ga(ctx, "_go_launch_budget")
        if is_dict(report) and budget is not None: report.update(budget.record())
        report = modops_done.done_report(ctx, ga(ctx, "_go_report"), go_started=ga(ctx, "_go_started"), pipeline_started=pipeline_started, from_go=True)
    except Exception as exc: return safe_go_failure_notice('[done] report unavailable: {}: {}'.format(type(exc).__name__, str(exc)[:200]), None)
    return safe_go_failure_notice("[done] " + report["status"] + (": " + jc(open_rows) if (open_rows := [r["id"] for r in report["rows"] if vne(r,
            "status", "DONE")]) else ""), report)
def final_english_report(ctx):
    if ctx.dry: return
    path = _pf(ctx, "modops-finalscan.json")
    zero = FINALSCAN_EN_ZERO if (lang := getattr(ctx, "lang", "zh")) == "en" else FINALSCAN_ZERO
    clean = gis(old := _json_dict(path), "ok") and nany((g2(old, "counts", k, 1) for k in zero))
    fp, why = modops_rules.decide(ctx, "final_scan", old.get("input_fingerprint") if clean else None, lang=lang)
    if not why:
        print("[english] final winners CURRENT (input fingerprint unchanged)")
        report = {**old, "cached": True}
    else:
        try: report = __import__("modops_finalscan").verify_final_winners(ctx)
        except (OSError, ValueError, KeyError, TypeError, ModopsError) as exc: report = {"schema": "modops.finalscan.v1", "ok": False, "error": f"{type(exc).__name__}: {str(exc)[:300]}"}
        report.update({"input_fingerprint": fp} if fp else {})
    if zero is FINALSCAN_EN_ZERO and ng(report, "error"): report.update(lang="en", ok=nany((g2(report, "counts", k) for k in zero)))
    write_state_receipt(ctx, path.name, report)
    c = gmap(report, "counts")
    _b0 = c.get
    print('[english] final winners: {}; english_left={} japanese_left={} raw_keys={} translation_file_problems={} mojibake_left={} '
        'taiwan_unify_left={} missing_glyphs={}'.format('PASS' if report.get('ok') else 'FAIL', _b0('english_left'), _b0('japanese_left'),
            _b0('raw_keys'), _b0('translation_file_problems'), _b0('mojibake_left'), _b0('taiwan_unify_left'), _b0('missing_glyphs')))
    if _rep(ctx) is not None: ctx._go_report["final_english"] = "PASS" if report.get("ok") else "FAIL"
    try: modops_rules.mark(ctx)
    except _E_OV as exc: print(f"[tool] marks not written, the next go decides again: {_err(exc)}")
    return report
def require_mcm_presets(report):
    blockers = gl(report, "blockers")
    _req(not blockers, "[mcm] required preset FAILED: " + "; ".join('{} ({}): {}'.format(i['preset'], i['file'], i['reason']) for i in blockers[:12]))
    return True
def require_compatible_plugins(report):
    blockers = gl(report, "launch_blockers")
    _req(not blockers, f"PLUGIN_BAD launch blocked: {jc((row['mod'] + ': ' + row['plugin'] for row in blockers[:12]))}; see modops-compat.json")
    return True
KEEP_BACKUPS = 3
def _rmtree(path): shutil.rmtree(path, onerror=lambda fn, target, _e: (os.chmod(target, 0o700), fn(target)))
def stale_owned_mods(ctx, entries):
    _, victims = _prune_plan(ctx, entries, False)
    return [Path(p) for p in victims["mods"] if isf(Path(p, ".modops-install.json")) and nsym(Path(p))]
def drop_modlist_entries(ctx, names):
    modlist = _pf(ctx, "modlist.txt")
    drop = {cf(n) for n in names}
    if not drop or nisf(modlist): return 0
    lines = _lines(modlist)
    if leq(kept := [ln for ln in lines if not (ln[:1] in "+-" and _scf(ln[1:]) in drop)], len(lines)): return 0
    write_text(modlist, jn(kept) + "\n")
    return len(lines) - len(kept)
def evict_rows(ctx, entries):
    import modops_sources
    bad = modops_sources.blocked_fn()
    gone = {cfk(e, "name"): "blocked" if bad(e) else "INCOMPLETE" for e in entries if gnin(e, "kind", _QT931) and (bad(e) or ((f := _mod(ctx,
            e["name"])).is_dir() and _no_game_payload(f, e)))}
    if gone and not _dry(ctx) and isf(ctx.catalogue) and ctx.catalogue.resolve() != (ROOT / 'config/modlist-catalog.json').resolve():
        pidx = provenance_index(ctx)
        record_provenance(prov_path(ctx), "evicted", *({**(resolve_provenance(gstr(d := _json_dict(_mod(ctx, e["name"], ".modops-install.json")), "sha256"),
            pidx) or {}), **d, **e} for e in entries if cfin(e["name"], gone)))
        write_catalogue(ctx.catalogue, {**(raw := load_json(ctx.catalogue)), "entries": [{k: e.get(k) for k in _QT932} | {"enabled": False,
            "evicted": gone[cfk(e, "name")]} if is_dict(e) and gcf(e, "name") in gone else e for e in raw["entries"]]})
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
    if names: print('[retire] removed {} stale owned mod folder(s), {} modlist row(s): {}'.format(len(names), dropped, jc(names)))
    return names
def _kept_disabled_entries(ctx):
    catalog = read_json_or(ctx.catalogue, {}) if isf(ctx.catalogue) else {}
    return [e for e in (gl(catalog, "entries") if is_dict(catalog) else []) if is_dict(e) and is_text(e.get("name")) and (gis(e,
            "keep_installed") if gt1(e, "enabled") is False else _en(ctx) and entry_category(e) == "Translation")]  # en: switched off, never deleted
def _arc_modid(arc, *, strict=False):
    meta = arc.with_name(arc.name + ".meta")
    nm = arc.name
    if not strict and (m := _QR184.search(meta.read_text("utf-8-sig", "replace") if isf(meta) else "")):
        return m[1]
    if extl(arc) not in DOWNLOAD_SUFFIXES: return
    if m := _ARC_TS_RE.match(nm): return m[1]
    if _QR185.search(nm): return
    stem = _rsub(r"(?:-[0-9a-f]{12}-\d+|\s*\(\d+\))+$", "", arc.stem, flags=_RI)
    for pat in (rf"^.+?-([1-9]\d{{1,6}})-{_ARC_VER_N}-\d{{9,10}}$", rf"^.+?-([1-9]\d{{1,6}})-{_ARC_VER}-\d{{9,10}}$",
                rf"^.+?-([1-9])-{_ARC_VER}-\d{{9,10}}$", *(() if strict else (r".+?-([1-9]\d{1,6})-v?\d",))):
        if m := _rm(pat, stem, _RI): return m[1]
    return
def _prune_plan(ctx, entries, archives):
    keep = {cfk(e, "name") for e in entries} | {
        "skse scripts", tr.FILL_MOD.casefold(), modops_vfs_engine.FONT_MOD.casefold(), modops_sort.SOURCES.casefold(),
        modops_lstring.OVERLAY_MOD.casefold(), CLEAN_MASTERS_MOD.casefold(), modops_first_run.MOD_NAME.casefold(),
        modops_newgame.DEFAULTS_MOD.casefold(), "modops - face forward", "modops - conflict patch", "modops - classic mcm globals",
    }
    all_cat = [*entries, *(future_size_entries(ctx, load_json(ctx.catalogue)) if isf(ctx.catalogue) else ()), *_kept_disabled_entries(ctx)]
    keep.update({cfk(e, "name") for e in all_cat} | __import__("modops_saves").switched_off(ctx))
    for extra in filter(None, (*_registry_outputs(ctx), _configured_grass_output(ctx), SP_NAMES_MOD if not _en(ctx) and any((_mod(ctx, SP_NAMES_MOD)).rglob("*.ini")) else None)): keep.add(extra.casefold())
    mods = _mod(ctx)
    mod_victims = [f for f in (sorted(mods.iterdir()) if mods.is_dir() else ()) if f.is_dir() and cfnin(f.name, keep) and nsw(f.name,
            modops_worldqa.QA_MOD_PREFIX) and not (f.name.endswith("_separator") and (f / ".modops-separator").is_file())]
    states = m2(ctx, 'modops/states')
    state_victims = [st for st in (sorted(states.glob("*.json")) if isd(states) else ()) if gcf(read_json_dict(st), "name") not in keep]
    spent = [q for arc, _ in (archive_victims(ctx, entries)[0] if archives else ()) for q in (arc, arc.with_name(arc.name + ".meta")) if isf(q)]
    return keep, mkd('mods states archives backups', mod_victims, state_victims, spent, modops_vfs_engine.backup_victims(ctx)[0])
def _owned_prune_plan(ctx, entries, archives):  # what prune may delete; a mod folder we did not create is only reported
    keep, victims = _prune_plan(ctx, entries, archives)
    return keep, {**victims, "mods": [f for f in victims["mods"] if f.name.startswith("ModOps - ") or any(f.glob(".modops-*"))]}
def _prune_victim_identity(path, *, preserve_links=False):
    entries = []
    def add(node):
        info = node.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400: raise RuntimeError(f"Reparse point in prune target: {node}")
        if not (is_dir := stat.S_ISDIR(info.st_mode)) and not stat.S_ISREG(info.st_mode): raise RuntimeError(f"Unsupported file type in prune target: {node}")
        after = node.lstat()
        if (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns) != (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns): raise RuntimeError(f"Prune target changed during enumeration: {node}")
        ap(entries, node.relative_to(path), info.st_dev, info.st_ino, info.st_mode, info.st_size, info.st_mtime_ns,
                None if preserve_links and not is_dir else info.st_ctime_ns, None if is_dir else hash_file(node))
        if is_dir:
            for child in sorted(node.iterdir()): add(child)
    add(path)
    return entries
def _prune_kernel():
    cf_fn, cl_fn, gp_fn, dup_fn, set_fn = __import__("modops_win32").apis(
        wdll("kernel32"),
        "CreateFileW:H S D D V D D H,CloseHandle:B H,GetCurrentProcess:H,"
        "DuplicateHandle:B H H H PH D B D,SetFileInformationByHandle:B H I V D",
    )
    return SimpleNamespace(CreateFileW=cf_fn, CloseHandle=cl_fn, GetCurrentProcess=gp_fn, DuplicateHandle=dup_fn, SetFileInformationByHandle=set_fn)
class _PruneHandle:
    def __init__(self, kernel, path, *, directory=False, protect=False):
        self.kernel, name = kernel, str(path)
        p_str = "\\\\?\\" + ("UNC\\" + name[2:] if name.startswith("\\\\") else name)
        self.handle = kernel.CreateFileW(p_str, 0x80000000 if protect else 0x80010000, 1 if directory or protect else 0, None, 3, 0x02200000, None)
        if self.handle == _cvp(-1).value: raise win_err()
    @contextmanager
    def reader(self):
        import msvcrt
        cur = self.kernel.GetCurrentProcess()
        dup = ctypes.wintypes.HANDLE()
        if not self.kernel.DuplicateHandle(cur, self.handle, cur, _byr(dup), 0, False, 2): raise win_err()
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
        if not self.kernel.SetFileInformationByHandle(self.handle, 21, _byref((flags := ctypes.c_ulong(0x11))),
                ctypes.sizeof(flags)): raise ctypes.WinError(ctypes.get_last_error())
        self.close()
def _open_approved_prune_target(kernel, root, row):
    relative, dev, ino, mode, size, mtime, _, digest = row
    node = root / relative
    directory = stat.S_ISDIR(mode)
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
    kernel = _prune_kernel()
    aliases = Counter((dev, ino) for _, dev, ino, mode, *_ in expected if stat.S_ISREG(mode))
    handles = []
    try:
        for row in expected:
            _, dev, ino, mode, *_ = row
            target = _open_approved_prune_target(kernel, root, row)
            if stat.S_ISREG(mode) and vgt(aliases, (dev, ino), 1):
                target.close()
                target = None
            ap(handles, row, target)
        yield kernel, handles
    finally:
        for _, target in ((_, target) for _, target in reversed(handles) if target is not None): target.close()
@contextmanager
def _pin_prune_controls(inputs):
    kernel = _prune_kernel()
    paths = {Path(_pabs(p)) for p in inputs}
    dirs = sk({parent for p in paths for parent in p.parents}, lambda p: len(p.parts))
    handles = []
    try:
        for item, is_dir, check, label in (*((d, True, stat.S_ISDIR, "directory") for d in dirs), *((p, False, stat.S_ISREG, "file") for p in sorted(paths))):
            target = _PruneHandle(kernel, item, directory=is_dir, protect=True)
            handles.append(target)
            with target.reader() as fd:
                if not check((info := os.fstat(fd)).st_mode) or getattr(info, "st_file_attributes",
                        0) & 0x400: raise RuntimeError('Invalid prune control {}: {}'.format(label, item))
        yield
    finally:
        for target in reversed(handles): target.close()
def _prune_optional_identity(path):
    stat_key = lambda p: ((i := p.lstat()).st_dev, i.st_ino, i.st_mode, i.st_size, i.st_mtime_ns, getattr(i, "st_birthtime_ns", i.st_ctime_ns), i.st_ctime_ns)
    try: before = stat_key(path)
    except FileNotFoundError: return
    digest = hash_file(path)
    if stat_key(path) != before: raise RuntimeError(f"Prune control file changed while being read: {path}")
    return before, digest
def prune(ctx, entries, archives=True):
    check_download_cache_paths(ctx)
    entries, script = list(entries), pre_prune_barrier_script()
    require_desktop_lease("prune_start")
    inputs = {}
    if script is not None:
        inputs = {p: _prune_optional_identity(p) for p in (ctx.catalogue, ga(ctx, "rules_file"), _pf(ctx, "modops-size.json")) if p is not None}
        for p, ident in ((p, ident) for p, ident in inputs.items() if ident is None): raise RuntimeError(f"Cannot pin missing preserved-prune control: {p}")
        if (sel_hash := ga(ctx, "_selected_catalogue_hash")) is not None and (inputs[ctx.catalogue] is None or sub2(inputs, ctx.catalogue,
                1) != sel_hash): raise RuntimeError("Selected catalogue changed before prune")
        if (rf := ga(ctx,
                "rules_file")) is not None and (load_json(rf) if inputs[rf] is not None
                        else {}) != ctx.rules: raise RuntimeError("Catalogue rules changed before prune")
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
    record_provenance(prov_path(ctx), "evicted", *({**(resolve_provenance(gstr(d := _json_dict(p / ".modops-install.json"), "sha256"), pidx) or {}), **d,
        "name": p.name} for p in victims["mods"]))  # INV13: identity before bytes go; a failed write aborts prune
    report = mkd('schema mods states archives backups', "modops.prune.v1", [], [], [], [])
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
                if kind in _QT17: _rmtree(path)
                elif kind != "archives" or not path.name.endswith(".meta") or isf(path): path.unlink()
            if kind != "archives" or not path.name.endswith(".meta"): vapp(report, kind, path.name)
    drop_modlist_entries(ctx, report["mods"])
    report["evicted"] = evict_rows(ctx, entries)
    _wpf(ctx, "modops-prune.json", report)
    return _log_ret(f"[prune] removed {vl(report, 'mods')} mod folders, {vl(report, 'archives')} archives, {vl(report, 'backups')} old backups", report)
def _update_renewal(ctx, args, rc):  # swap in verified successors, reclaim what they retired
    if not gaf(args, "renew"): return rc
    import modops_sources
    try: spec = modops_sources.discover_renewal_spec(ctx, discover=not gaf(args, "mirrors_only"), write=bool(args.apply))
    except ModopsError as exc:
        print(f"[renew] live discovery skipped ({exc}); using local slots")
        spec = modops_sources.discover_renewal_spec(ctx, discover=False, write=bool(args.apply))
    ups = {s: r for s, r in vit(spec, "plan") if veq(r, "decision", "UPGRADE_REPLACE")}
    clicks = spec["owner_click_needed"]
    for sid, r in ups.items():
        names = {c["id"]: c.get("name") for c in sub2(spec["slots"], sid, "candidates")}
        print('[renew] {}: {} -> {}'.format(sid, names.get(r['current']) or r['current'], names.get(r['id']) or r['id']))
    print('[renew] {} verified replacements, {} owner downloads'.format(len(ups),
            len(clicks)) + (f"; click page: {spec.get('click_page') or 'modops-nexus-click.html (needs --apply)'}" if clicks else ""))
    if not (args.apply and ups): return rc
    require_owned_profile(ctx)
    if bad := _promote_renewals(ctx, spec): return _log_ret(f"[renew] {bad}", 1)
    return _log_ret("[renew] run go to refresh outputs", rc)
def _promote_renewals(ctx, spec):
    import modops_size as size
    before = set(ordered_mods(ctx.profile_dir))
    rep = size.execute_renewal(ctx, spec, execute=True)
    if bad := rep.get("blocked") or jc((str(r.get("reason") or r.get("status")) for r in rep["results"] if gne(r, "status",
            "PROMOTED"))): return f"incomplete ({bad}); nothing reclaimed"
    rep["reclaim"] = rec = size.reclaim_retired_mods(ctx, sorted(before - set(ordered_mods(ctx.profile_dir))), dry_run=False)
    _wpf(ctx, "modops-renew-receipt.json", rep)  # the receipt keeps the reclaim snapshot
    return _log_ret('[renew] promoted {} waves; reclaimed {} mods, refused {}'.format(vl(rep, 'results'), vl(rec, 'reclaimed_mods'), vl(rec, 'refused')), "")
def _update_groups(rows):  # one modid, or a patch and its target, commit together
    names = {cfk(e, "name") for e in rows}
    groups = []
    for e in rows:
        keys = {cf(t) for t in gseq(e, "patch_for")} & names
        keys |= {cfk(e, "name"), e.get("modid") or cfk(e, "name")}
        hit = [g for g in groups if g[0] & keys]
        groups = [g for g in groups if not g[0] & keys]
        members = [r for g in hit for r in g[1]] + [e]
        ap(groups, keys.union(*(g[0] for g in hit)), members)
    return [members for _, members in groups]
def _update_records(ctx, names):  # matches the snapshot records of these mods
    rels = {("mods", n) for n in names}
    rels |= {("states", _state_path(ctx, n).name) for n in names}
    return lambda rec, *_: (rec["root"], rec["rel"]) in rels
def _update_committer(ctx, updated, snap, ready, done):
    groups = {e["name"]: [m["name"] for m in g] for g in _update_groups(updated) for e in g}
    def commit(entry, archive):
        ready[entry["name"]], names = (entry, archive), groups[entry["name"]]
        if nall((n in ready for n in names)): return
        rows = {n: sub2(ready, n, 0) for n in names}
        before = ctx.catalogue.read_bytes()
        try:
            raw = load_json(ctx.catalogue)
            repl = {n.casefold(): e for n, e in rows.items()}
            raw["entries"] = [repl.get(cfk(e, "name"), e) for e in raw["entries"]]
            (write_catalogue if done else _backup_write_catalogue)(ctx.catalogue, raw)  # before the mods: a killed update rolls forward
            for n in names: install_one(ctx, *ready[n], replace=True), toolpins.adopt(ctx, rows[n])
            done.update(rows)
        except BaseException as exc:
            mine = _update_records(ctx, names)
            try:
                atomic_replace_bytes(ctx.catalogue, before, durable=True)
                restore(snap, keep=lambda *r: not mine(*r))
            except Exception as bad:
                raise ModopsError('rollback of {} failed: {}'.format(jc(names), _err(bad))) from exc
            if nis(exc, Exception): raise
            if isinstance(exc, PermissionError) or ga(exc, "errno") == 28:
                # disk full or no access; acquire suppresses a bare OSError
                raise ModopsError(f"update aborted: {_err(exc)}") from exc
            print('[update] FAILED {}: {}; previous version restored'.format(jc(names), _err(exc)))
    return commit
def run_update(args):
    require_pinned_rules((ctx := Context(args)))
    entries = read_catalogue(ctx)
    lean_rep = modops_vfs_engine.lean_run(ctx, dry=not args.apply, entries=entries)
    if is_dict(lean_rep) and any(geq(r, "rule", "shadowed_mod") for r in gseq(lean_rep, "removed")): entries = read_catalogue(ctx)
    go_texture_tier(ctx, entries)
    ctx._fomod_decider = _part(__import__("modops_systemone").decide_fomod_choice, texture_tier=ga(ctx, "_texture_tier"))
    import modops_size as size, modops_sources
    if args.apply and (gaf(args, "include_tools") or gaf(args, "weekly")): toolpins.renew(ctx)
    if gaf(args, "expand") and (tier := size.profile_size(ctx)
            or 0) > size.VERIFIED_MAX and (vac := tier - len(entries)) > 0: modops_sources.curate_tier_batch(ctx, tier, target_count=min(vac, 500),
                    apply=bool(args.apply), discover=not gaf(args, "mirrors_only"))
    observations = [] if gaf(args, "mirrors_only") else detect_updates(ctx, entries)
    if args.apply:  # keep upload dates even without updates; dry runs stay read-only
        raw = load_json(ctx.catalogue)
        stamps = {cfk(e, "name"): {"file_date_epoch": ts} for e in entries if (ts := e.get("file_date_epoch"))}
        if (rows := [{**e, **gd(stamps, cfk(e, "name"))} for e in raw["entries"]]) != raw["entries"]: _backup_write_catalogue(ctx.catalogue,
                {**raw, "entries": rows})
    for item in observations: print('{}: {} -> {}{}'.format(item['name'], item['installed'], item['available'], ' (new)' if item.get('update', vne(item,
            'source', 'tool')) else ''))
    if gaf(args, "include_tools"):  # what toolpins.renew left: refused here, a website click, or part of the program
        ts = [x for x in observations or detect_updates(ctx, []) if veq(x, "source", "tool")]
        tu = [x for x in ts if x.get("update")]
        dark = [x["name"] for x in ts if veq(x, "available", "unknown") and nsw(str(gstr(x, "repo")), _QT186)]
        path = m2(ctx, 'modops/tool-updates.json')
        if llt(dark, len(ts)): write_json(path, {"checked": now(), "updates": tu + [u for u in gseq(_json_dict(path),
            "updates") if gin(u, "name", dark)]})  # a failed check keeps its earlier finding
        if tu: print("[update] tool updates available: " + jc(('{} {} -> {}'.format(x['name'], x['installed'], x['available']) for x in tu)))
        if dark or not tu: print("[update] tool check UNVERIFIED (unknown): " + jc(dark) if dark else "[update] all pinned tools up to date")
    changes = [x for x in observations if vin(x, "source", _QT16)]
    for m in [m for m in modops_sources.check_mirror_updates(entries, ctx=ctx) if vnin(m, "name",
            {c["name"] for c in changes})]:  # zero Nexus calls; Nexus ids stay the fallback
        print(f"[update] {m['name']}: {m['installed']} -> {m['available']} via verified non-Nexus mirror {vget(m, 'mirror', 'platform') or sub2(m,
                'mirror', 'url')}")
        changes.append(m)
    for ch in (c for c in changes if veq(c, "source", "nexus") and ng(c,
            "mirror")):  # a pinned newer non-Nexus mirror wins; Nexus stays the click-card fallback
        if (pref := modops_sources.resolve_preferred_source(ch["entry"], prefer_fresh=True)).get("sha256") and version_newer(pref.get("tag"), ch["installed"]) and not version_newer(ch["available"], pref.get("tag")):
            print('[update] {}: verified non-Nexus mirror {} {} preferred over Nexus {}'.format(ch['name'],
                    pref.get('repo') or pref.get('platform') or pref['url'], pref['tag'], ch['available']))
            upd_k(ch, 'source available tag mirror', pref["kind"], pref["tag"], pref["tag"], pref)
    governed = {v for s in toolpins.SOURCES.values() for v in (s["repo"], s.get("modid")) if v}  # toolpins.renew keeps these up to date
    changes = [c for c in changes if not {vget(c, "entry", "repo"), vget(c, "entry", "modid")} & governed]
    if not args.apply: return _update_renewal(ctx, args, _log_ret(f"{len(changes)} mod updates; use --apply to install verified updates", 0))
    updated = []
    for ch in changes:
        e = {**ch["entry"], 'version': ch["available"]}
        if "fileid" in ch:
            _m0 = ch.get
            old_fid = _m0("old_fileid") or vget(ch, "entry", "fileid")
            upd_k(e, 'fileid file_name file_version file_date_epoch size_bytes', ch["fileid"], gs(ch, "file_name"),
                    _m0("file_version") or ch["available"], _m0("file_date_epoch") or e.get("file_date_epoch"), _m0("size_bytes"))
            if is_dict(vs := e.get("variants")) and old_fid is not None:
                e["variants"] = {k: ({**v, "fileid": ch["fileid"]} if is_dict(v) else ch["fileid"]) if _variant_fileid(v) == old_fid else v for k,
                    v in vs.items()}
        if mir := ch.get("mirror"): e.update({k: mir[k] for k in _QT15 if gok(mir, k)}, kind=mir["kind"], preferred_source=mir["source_policy"])
        elif veq(ch, "source", "nexus"): e = {k: v for k,
                v in e.items() if k not in _QT933 and not (e.get("preferred_source") and k in _QT934)} | {"kind": "nexus",
                        "archive": ""}  # a newer Nexus file turns a mirror install back into a click card
        else:
            try: upd_k(e, 'tag archive sha256 url', ch["tag"], (a := github_asset(e["repo"], ch["tag"], previous=sub2(ch, "entry", "archive")))["name"],
                    a["sha256"], a["url"])  # never a stale pin for the new release
            except ModopsError as exc:
                print('[update] SKIPPED {}: {}'.format(ch['name'], exc))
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
    ready = {}
    done = {}
    commit = _update_committer(ctx, updated, snap, ready, done)
    try:
        incoming = acquire(ctx, updated, wait_seconds=args.wait_seconds, force=True, deferred={}, on_ready=commit)
        for e in updated:
            if vin(e, "name", incoming) and vnin(e, "name", ready): commit(e, incoming[e["name"]])
        discard_spent(ctx)
        if (left := [e["name"] for e in updated if vnin(e, "name", done)]): print(f"[update] not applied: {jc(left)}")
        _req(done, "no update could be applied")
        write_json(m2(ctx, 'modops/update-state.json'), {"applied": now(), "mods": [{k: e.get(k) for k in _QT14} for e in done.values()]})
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
    return _update_renewal(ctx, args, _log_ret('[update] applied {} changes; snapshot: {}'.format(len(done), snap), int(bool(left))))
def plugin_budget(entries, ctx=None):
    return modops_stability.measure_plugin_budget(ctx, entries)
def plugin_budget_policy(catalogue):
    _req(is_dict(scale := gd(catalogue, "scale") if is_dict(catalogue) else {}) and is_dict(gd(scale, "plugin_budget")),
        "scale.plugin_budget must be an object")
    cfg = gd(scale, "plugin_budget")
    for key, default in (policy := mkd('soft_full hard_full reserve_full light', 200, 254, 10, 3800)).items():
        val = cfg.get(key, default)
        mx = 254 if key != "light" else 4096
        _req(is_int(val) and 0 <= val <= mx, 'scale.plugin_budget.{} must be an integer from 0 to {}'.format(key, mx))
        policy[key] = val
    _req(vle(policy, "reserve_full", policy["hard_full"]), "scale.plugin_budget.reserve_full cannot exceed hard_full")
    _req(vle(policy, "soft_full", policy["hard_full"] - policy["reserve_full"]), "scale.plugin_budget.soft_full cannot exceed the effective full limit")
    return policy
def print_plugin_budget(prefix, budget, policy=None):
    policy = policy if policy is not None else plugin_budget_policy({})
    full_limit = policy["hard_full"] - policy["reserve_full"]
    light_limit = policy["light"]
    print('[{}] Plugin budget: full {}/{}, light {}/{}; soft full {}, hard full {}, reserve {}; measured {}, assumed {}, unreadable {}; '
        'recorded {} (full {}, light {})'.format(prefix, budget['full'], full_limit, budget['light'], light_limit, policy['soft_full'],
            policy['hard_full'], policy['reserve_full'], budget['measured'], budget['assumed'], budget['unreadable'], g0(budget, 'recorded'),
                g0(budget, 'recorded_full'), g0(budget, 'recorded_light')))
    if vge(budget, "full", policy["soft_full"]): print('[{}] WARNING: full plugin budget reached soft threshold {}'.format(prefix, policy['soft_full']))
    for name in gseq(budget, "provisional_plugins"): print('[{}] PROVISIONAL: {}'.format(prefix, name))
    print('[{}] Safe ESL candidates: {}; after flagging: full {}/{}, light {}/{} (not applied)'.format(prefix, budget['safe_esl_candidates'],
            budget['projected_full'], full_limit, budget['projected_light'], light_limit))
    print('[{}] Plugin slots remaining: full {}, light {}; after flagging: full {}, light {}'.format(prefix, full_limit - budget['full'],
            light_limit - budget['light'], full_limit - budget['projected_full'], light_limit - budget['projected_light']))
    if budget.get("scan_failures"): print('[{}] ESL eligibility unreadable: {}'.format(prefix, vl(budget, 'scan_failures')))
def enforce_install_budget(ctx, entries):
    if (can_memo := not hasattr(plugin_budget, "assert_called")):
        try:
            st = Path(ctx.catalogue).stat()
            cat_st = (st.st_size, st.st_mtime_ns)
        except OSError:
            cat_st = None
        bkey = (cat_st, ga(ctx, "size"), bool(gaf(ctx, "compact")), tuple((e.get("name"), e.get("fileid"), tuple(gseq(e,
            "plugins"))) for e in entries))
        if (memo := ga(ctx, "_budget_memo")) and veq(memo, 0, bkey): return memo[1]
    policy = plugin_budget_policy((catalogue := load_json(ctx.catalogue)))
    from modops_size import _tier_memo, collect_tier_live_evidence, effective_verified_max, selected_size, tier_budget_table, tier_expansion_readiness
    saved = _tier_memo()
    try: budget, table = plugin_budget(entries, ctx), tier_budget_table(catalogue, ctx=ctx, reporter=print, max_size=(chosen_size := selected_size(ctx, catalogue)))
    finally: _tier_memo(saved)
    full_limit = policy["hard_full"] - policy["reserve_full"]
    light_limit = policy["light"]
    if chosen_size > effective_verified_max():
        te = tier_expansion_readiness(catalogue, chosen_size, ctx=ctx, evidence=collect_tier_live_evidence(ctx, chosen_size), budget_row=table[-1] if table else None)
        print('[size] {}: not tested on a PC yet, this run does it; open: {}'.format(chosen_size, jc(te['blockers']) or 'nothing'))
        _req(nv(te, "missing_dependencies"),
                f"size {chosen_size}: the list lacks what these mods need: " + "; ".join(
                        te["missing_dependencies"][:5]))  # any size on any PC (owner, 2026-12-24): untested is no reason to refuse, the run tests it
        full_limit, light_limit = min(full_limit, sub2(te, "caps", "full")), min(light_limit, sub2(te, "caps", "light"))
    if (row := table[-1] if table else None) is not None and (row["over"] or vgt(row, "full", full_limit) or vgt(row, "light", light_limit)):
        cert = modops_compact.budget_compaction_projection(ctx, entries)
        _k0 = len(cert)
        _k1 = row['full']
        print('[size] {}: full {}/{}, light {}/{}; verified compactable={}, projection full={}'.format(chosen_size, _k1, full_limit, row['light'],
                light_limit, _k0, _k1-_k0))
        _req(gaf(ctx, "compact") and _k1 - _k0 <= full_limit and row["light"] + _k0 <= light_limit,
                'size {} plugin budget exceeded: full {}/{}, light {}/{}; compaction projection {}'.format(chosen_size, _k1, full_limit, row['light'],
                        light_limit, _k0))
    print('[capacity-preflight] full {}/{}, light {}/{} (measured {}: full {}, light {}; assumed {}: full {}, light {}; unreadable {}) '
        '(recorded {}: full {}, light {})'.format(budget['full'], full_limit, budget['light'], light_limit, g0(budget, 'measured'), g0(budget,
            'measured_full'), g0(budget, 'measured_light'), g0(budget, 'assumed'), g0(budget, 'assumed_full'), g0(budget, 'assumed_light'), g0(budget,
                'unreadable'), g0(budget, 'recorded'), g0(budget, 'recorded_full'), g0(budget, 'recorded_light')))
    if vgt(budget, "full", full_limit) or vgt(budget, "light", light_limit):
        budget["proven_compaction"], budget["projected_compacted_full"] = (cert := modops_compact.budget_compaction_projection(ctx, entries)), budget["full"] - len(cert)
        print(f"[capacity-preflight] read-only verified compactable plugins: {len(cert)}; projected full {budget['projected_compacted_full']}/{full_limit}")
        _req(vle(budget, "projected_compacted_full", full_limit) and budget["light"] + len(cert) <= light_limit,
                'unsafe go: plugin budget exceeded before installation; full {}/{}, light {}/{}; verified compaction={}'.format(budget['full'],
                        full_limit, budget['light'], light_limit, len(cert)))
    if (rem := full_limit - budget.get("projected_compacted_full", budget["full"])) <= 4: print(f"[capacity-preflight] WARNING: only {rem} reserved full-plugin slot(s) remain; check future additions and generated outputs")
    if can_memo: ctx._budget_memo = (bkey, budget)
    return budget
def grow_plan(catalogue, batch, *, ctx=None, measured=None):  # measured: the plugin budget with the batch, when a receipt has it
    from modops_size import size_policy, tier_of, assign_tier, tier_budget_table, assign_batch_tiers
    errors = []
    _b0 = errors.append
    size_settings = size_policy(catalogue)
    try: policy = plugin_budget_policy(load_json(ctx.catalogue) if ctx is not None else catalogue)
    except ModopsError as exc:
        _b0(str(exc))
        policy = plugin_budget_policy({})
    if ndict(catalogue) or nlist(catalogue.get("entries")):
        _b0("invalid catalogue: entries must be a list")
        existing = []
    else: existing = catalogue["entries"]
    if ndict(batch) or nlist(batch.get("entries")) or nv(batch, "entries"):
        _b0("candidate batch must contain entries")
        batch = {"entries": []}
    names, pairs, additions, untranslated, owners = {}, {}, [], [], {}
    def validate_row(row, label, candidate):
        _m0 = row.get
        name = _m0("name")
        try: simple_name(name)
        except ModopsError as exc:
            _b0(f"{label}: {exc}")
            name = None
        if name:
            if (key := name.casefold()) in names: _b0(f"{label}: duplicate mod name: {name}")
            else: names[key] = row
        if candidate and gnin(row, "kind", _QT13): _b0(f"{label}: candidate kind must be nexus, github or direct")
        if geq(row, "kind", "nexus"):
            modid = _m0("modid")
            fileid = _m0("fileid")
            valid = is_int(modid) and modid > 0 and is_int(fileid) and fileid > 0
            if candidate and not valid: _b0(f"{label}: exact Nexus modid and fileid required")
            if valid:
                if (pair := ((modid, fileid))) in pairs:
                    if candidate: _b0('{}: duplicate Nexus modid/fileid {}/{}'.format(label, modid, fileid))
                else: pairs[pair] = label
        elif candidate and gin(row, "kind", _QT12):
            import modops_sources as _src
            req_k = _QT11 if veq(row, "kind", "github") else _QT189
            for k in (k for k in req_k if ntext(_m0(k)) or nv(row, k)): _b0('{}: {} {} required'.format(label, 'GitHub' if veq(row, 'kind',
                    'github') else 'direct', k))
            if veq(row, "kind", "direct"):
                if not _is_hex(_m0("sha256"), _H64, True): _b0(f"{label}: direct sha256 invalid")
                if gne(row, "url", "") and vne(_src.classify_community_url(str(gstr(row, "url"))), 0,
                        "auto_direct"): _b0(f"{label}: direct url not auto_direct")
            if is_text(_m0("archive")) and row["archive"]:
                try: archive_name(row["archive"])
                except ModopsError as exc: _b0(f"{label}: {exc}")
        for k in _QT10:
            if nlist(val := gl(row, k)) or any(ntext(v) or not v for v in val):
                _b0('{}: {} must be a list of names'.format(label, k))
                row[k] = [v for v in val if is_text(v) and v] if is_list(val) else []
        if candidate and gok(row, "light") and type(row["light"]) is not bool: _b0(f"{label}: light must be true, false or null")
        seen_plugins = set()
        for plugin in gl(row, "plugins"):
            try:
                simple_name(plugin)
                _req(_suf(Path(plugin)) in _QT9, f"invalid plugin name {plugin}")
            except ModopsError as exc:
                _b0(f"{label}: {exc}")
                continue
            if (key := plugin.casefold()) in seen_plugins: _b0(f"{label}: duplicate plugin {plugin}")
            else:
                push(owners, key, (row, label, candidate, plugin))
                seen_plugins.add(key)
        try:
            cat = entry_category(row)
            if candidate: row["category"] = cat
        except ValueError as exc: _b0(f"{label}: {exc}")
        if not candidate:
            try: int(g0(row, "priority"))
            except (TypeError, ValueError, OverflowError): _b0(f"{label}: invalid priority")
    clean_existing = []
    for idx, raw in enumerate(existing, 1):
        if ndict(raw):
            _b0(f"catalogue entry {idx}: entry must be an object")
            continue
        row = dict(raw)
        clean_existing.append(row)
        validate_row(row, 'catalogue entry {} ({})'.format(idx, row.get('name', '?')), False)
    for orig in (existing := clean_existing):
        try: tier_of(orig, size_settings)
        except ModopsError as exc: _b0(str(exc))
    planned_tiers = {}
    if not errors:
        try: planned_tiers = assign_batch_tiers(existing, batch, size_settings, baseline=gl(catalogue, "stability_baseline"), reporter=print)
        except ModopsError as exc: _b0(str(exc))
    def add(row, label):
        validate_row(row, label, True)
        row["enabled"] = True
        for k, dv in (_QT190, ("plugins", []), ("requires", [])): row.setdefault(k, dv)
        additions.append(row)
    for idx, raw in enumerate(batch["entries"], 1):
        if ndict(raw):
            _b0(f"candidate entry {idx}: entry must be an object")
            continue
        row, pluginless = prefer_pluginless_variant(dict(raw))
        if pluginless: print('[grow] pluginless variant chosen: {} (file ID {})'.format(row.get('name'), row['fileid']))
        label = 'candidate entry {} ({})'.format(idx, row.get('name', '?'))
        row.setdefault("category", batch.get("category"))
        try: row["tier"] = planned_tiers[idx - 1] if idx - 1 in planned_tiers else assign_tier(existing, additions, row, batch, size_settings)
        except ModopsError as exc: _b0(str(exc))
        if vno(row, "category"): _b0(f"{label}: category required")
        for field in (field for field in _QT8 if ntext(row.get(field))): _b0('{}: {} must be a string'.format(label, field))
        if any(field not in row for field in _QT7): _b0(f"{label}: missing PLAN fields")
        cht = row.get("cht")
        fileid = row.get("cht_fileid")
        valid_cht = cht is None or (is_int(cht) and cht > 0)
        valid_fid = fileid is None or (cht is not None and is_int(fileid) and fileid > 0)
        if not valid_cht: _b0(f"{label}: cht must be a modid or null")
        if not valid_fid: _b0(f"{label}: invalid cht_fileid")
        add(row, label)
        if valid_cht and valid_fid and cht is not None and is_text(row.get("name")):
            if fileid is None: ap(untranslated, row["name"], cht)
            else: add(mkd('name kind modid fileid version file_version file_name category plugins light requires dependencies archive',
                    row["name"] + " - Traditional Chinese", "nexus", cht, fileid, "", "", "", "Translation", [], None, [row["name"]], [
                            row["name"]], ""), label + " translation")
    for group in owners.values():
        for i, (left, ll, lnew, plugin) in enumerate(group):
            for right, rl, rnew, _ in group[i + 1:]:
                if not (lnew or rnew): continue
                lrefs, rrefs, ln, rn = {v.casefold() for v in gl(left, "patch_for")}, {v.casefold() for v in gl(right,
                        "patch_for")}, left.get("name"), right.get("name")
                if not ((lnew and is_text(rn) and cfin(rn, lrefs)) or (rnew and is_text(ln) and cfin(ln,
                        rrefs))): _b0('duplicate plugin {}: {} and {} need a patch_for relationship'.format(plugin, ll, rl))
    for row in additions:
        label = str(row.get("name", "candidate"))
        for key in _QT6:
            for ref in (refs := gl(row, key)):
                if cfnin(ref, names): _b0('{}: missing {} target {}'.format(label, key, ref))
            row[key] = [sub2(names, ref.casefold(), "name") if cfin(ref, names) else ref for ref in refs]
        if (refs := gl(row, "requires") + gl(row, "patch_for")): row["dependencies"] = _ul(gl(row, "dependencies") + refs)
    graph = {}
    for row in additions:
        if is_text(nm := row.get("name")) and nm: graph.setdefault(nm.casefold(), set()).update(ref.casefold() for k in _QT6 for ref in gl(row, k))
    pending = {nm: refs & graph.keys() for nm, refs in graph.items()}
    while pending:
        if not (ready := {nm for nm, refs in pending.items() if not refs}):
            _b0("cyclic dependencies or dependents: " + jc(sorted(pending)))
            break
        pending = {nm: refs - ready for nm, refs in pending.items() if nm not in ready}
    budget = None
    try:
        base_rows = existing if ctx is None or measured else read_catalogue(ctx)
        if measured: budget = measured
        elif errors:
            clean_rows = [
                {**r, 'plugins': [p for p in (r.get("plugins") if is_list(r.get("plugins")) else []) if is_text(p) and p]}
                for r in base_rows + additions if is_dict(r)
            ]
            budget = plugin_budget(clean_rows, ctx)
        else: budget = plugin_budget(base_rows + additions, ctx)
    except (ModopsError, OSError, ValueError, TypeError, KeyError, AttributeError):
        if not errors: raise
    if budget is not None:
        full = budget["full"]
        light = budget["light"]
        full_limit = policy["hard_full"] - policy["reserve_full"]
        light_limit = policy["light"]
        if full > full_limit or light > light_limit:
            _b0('plugin budget exceeded{}: full {}/{}, light {}/{} (soft full {}, hard full {}, reserve {}; measured {}, assumed {}, '
                'unreadable {}); safe ESL candidates {}, projected full {}/{}, light {}/{} (not applied)'.format(' (partial invalid input)'
                    if errors else '', full, full_limit, light, light_limit, policy['soft_full'], policy['hard_full'], policy['reserve_full'],
                        budget['measured'], budget['assumed'], budget['unreadable'], budget['safe_esl_candidates'], budget['projected_full'],
                        full_limit, budget['projected_light'], light_limit))
    _req(not errors, "grow validation failed:\n- " + "\n- ".join(errors))
    ordered = sk(existing, lambda e: (int(g0(e, "priority")), cfk(e, "name")))
    def targets(r): return _ul((ref for k in _QT6 for ref in gl(r, k)))
    anchored = [e for e in additions if targets(e)]
    regular = [e for e in additions if not targets(e)]
    regular.sort(key=lambda e: (-modops_sort.CATEGORIES.index(e["category"]), cfk(e, "name")))
    existing_names = {cfk(e, "name") for e in existing}
    for row in regular:
        cat = row["category"]
        matching = [i for i, e in enumerate(ordered) if cfin(e["name"], existing_names) and entry_category(e) == cat]
        rank = modops_sort.CATEGORIES.index(cat)
        ordered.insert((matching[0] if matching else next((i for i, e in enumerate(ordered) if modops_sort.CATEGORIES.index(entry_category(e)) < rank), len(ordered))), row)
    while anchored:
        progressed = False
        for row in anchored[:]:
            refs = targets(row)
            positions = {cfk(e, "name"): i for i, e in enumerate(ordered)}
            if all(cfin(nm, positions) for nm in refs):
                ordered.insert(min(positions[nm.casefold()] for nm in refs), row)
                anchored.remove(row)
                progressed = True
        _req(progressed, "cyclic or missing patch/translation dependencies")
    result = {**catalogue, 'entries': [{**row, 'priority': i} for i, row in enumerate(ordered)]}
    _req(not (overflow := None if measured else next((r for r in tier_budget_table(result, ctx=ctx, reporter=print) if r["over"]), None)),
            'grow size {} plugin budget exceeded: full {}/{}, light {}/{}'.format(overflow['size'], overflow['full'], overflow['full_limit'],
                    overflow['light'], overflow['light_limit']) if overflow else "")
    return result, additions, untranslated, budget
def run_grow(args):
    catalogue = load_json(path := (ctx := Context(args)).catalogue)
    batch = load_json(Path(args.add))
    try: policy = plugin_budget_policy(catalogue)
    except ModopsError: policy = plugin_budget_policy({})
    try: result, additions, untranslated, budget = grow_plan(catalogue, batch, ctx=ctx)
    except ModopsError:
        rows = [r for s in (catalogue, batch) if is_dict(s) and is_list(s.get("entries")) for r in s["entries"] if is_dict(r)]
        counts = {}
        for r in rows:
            with suppress(ValueError): counts[entry_category(r)] = g0(counts, entry_category(r)) + 1
        print("[grow] Partial category counts (valid object entries): " + (jc((f"{n}: {c}" for n, c in sorted(counts.items()))) or "none"))
        usable = [r for r in rows if is_list(gl(r, "plugins")) and all(is_text(p) and p for p in gl(r, "plugins"))]
        try: partial = plugin_budget(usable, ctx)
        except (ModopsError, OSError, ValueError, TypeError, KeyError, AttributeError): print("[grow] Plugin budget unavailable for invalid input")
        else:
            print("[grow] Partial plugin budget (unvalidated catalogue and candidates; not a proposal):")
            print_plugin_budget("grow", partial, policy)
        if args.dry_run: print("[grow] dry-run: nothing written")
        raise
    print(f"[grow] +{len(additions)} entries")
    counts = Counter(e["category"] for e in additions)
    print("[grow] Added categories: " + jc((f"{n}: {c}" for n, c in sorted(counts.items()))))
    print_plugin_budget("grow", budget, policy)
    for e in additions: print('+ {} [{}]'.format(e['name'], e['category']))
    for name, modid in untranslated: print('[grow] translation file ID needed: {} (Nexus mod {})'.format(name, modid))
    print("[grow] priorities normalized; existing mod order preserved")
    return _log_ret("[grow] dry-run: nothing written", 0) if args.dry_run else _log_ret(f"[grow] catalogue updated; backup: {_backup_write_catalogue(path, result)}", 0)
def texture_tier(hardware, scale, override=None):
    if override: return override
    if (vram := hardware.get("vram_bytes")) is None: return
    import modops_hardware as hw
    _req(is_dict(policy := gd(scale, "texture_tiers")), "scale.texture_tiers must be an object")
    four = gd(policy, "4K")
    two = gd(policy, "2K")
    _req(is_dict(four) and is_dict(two), "texture tier thresholds must be objects")
    four_vram = four.get("min_vram_gib", 20)
    four_h = four.get("min_display_height", 2160)
    two_vram = two.get("min_vram_gib", 10)
    _req(nany((isinstance(v, bool) or not is_num(v) or v < 0 for v in (four_vram, four_h, two_vram))), "texture tier thresholds must be nonnegative numbers")
    def _dim(x): return x if is_num(x) and nis(x, bool) and x > 0 else None
    gib = hw.vram_gib(vram)
    h = _dim(hardware.get("display_height"))
    w = _dim(hardware.get("display_width"))
    uw_4k = w is not None and h is not None and w * h >= hw.UW_4K_PIXELS and gib >= max(four_vram, hw.UW_4K_VRAM_GIB)
    return "4K" if (gib >= four_vram and h is not None and h >= four_h) or uw_4k else "2K" if gib >= two_vram else "1K"
def _variant_rank(key):
    s = strip_s(key)
    if m := _QR191.match(s): return vi(m, 1)
    return 4 if _QR192.match(s) else (2 if _QR193.match(s) else (1 if _QR194.match(s) else None))
def texture_variants(entries, tier):
    changes = []
    unavailable = []
    if tier is None: return changes, unavailable
    allowed = {"4K": _QT308, "2K": _QT935, "1K": _QT936}[tier]  # 8K: 4K hosts only; 1K falls back to 2K before staying on 4K/8K
    for entry in entries:
        if not (variants := gmap(entry, "variants")): continue
        _k0 = entry['name']
        _req(is_dict(variants), f"{_k0}: variants must be an object")
        ranked = {}
        norm = {}
        for k, v in variants.items(): ranked.setdefault(_variant_rank(k), {})[str(k).upper()] = v
        if "DEFAULT" in gd(ranked, None):
            if 4 not in ranked and 2 in ranked: ranked[4] = {"4K": sub2(ranked, None, "DEFAULT")}
            elif 2 not in ranked and 1 in ranked and 4 not in ranked: ranked[2] = {"2K": sub2(ranked, None, "DEFAULT")}
        if 1 in ranked and "LOW_RESOLUTION" in ranked[1]: ranked[1] = {"1K": sub2(ranked, 1, "LOW_RESOLUTION")}
        for rank, vs in ranked.items():  # 4k_gray vs 4k_black is a content choice, not a tier
            if (nm := f"{rank}K") in vs or leq({_variant_fileid(v) for v in vs.values()}, 1): norm[nm] = vs.get(nm, next(iter(vs.values())))
        if (choice := next((nm for r in allowed if (nm := f"{r}K") in norm), None)) is None:
            unavailable.append(_k0)
            continue
        variant = val if is_dict(val := norm[choice]) else {"fileid": val}
        _req(is_int(fileid := variant.get("fileid")) and fileid > 0, '{}: invalid {} variant fileid'.format(_k0, choice))
        if fileid != entry.get("fileid"):
            meta = {k: variant[k] for k in _QT4 if is_text(variant.get(k)) and variant[k]}
            changes.append(mkd('name current_fileid planned_fileid variant_tier metadata', _k0, entry.get("fileid"), fileid, choice, meta))
    return changes, unavailable
KEEP_INSTALLED = "KEEP_INSTALLED"
def _variant_fileid(value): return value.get("fileid") if is_dict(value) else value
def _apply_variant_row(row, target, metadata, old_fileid, choices):
    row["fileid"] = target
    if metadata.get("file_name"): row["file_name"] = metadata["file_name"]
    for field in _QT5: row[field] = gs(metadata, field)
    row.pop("archive_size_bytes", None)
    old_pin = row.get("fomod_choice_fileid", old_fileid)
    if is_dict(choices) and is_int(old_pin) and f"{row.get('modid')}:{old_pin}" in choices: row["fomod_choice_fileid"] = old_pin
def apply_texture_variants(ctx, entries):
    with_variants = [e for e in entries if e.get("variants")]
    forced, _ = texture_variants([{**e, 'fileid': -1} for e in with_variants], ga(ctx, "_texture_tier"))
    planned = {cfk(r, "name"): r for r in forced}
    originals = {gstr(e, "name").casefold(): e for e in entries}
    if (decided := ga(ctx, "_texture_decided")) is None: decided = ctx._texture_decided = {}
    stale = set(getattr(ctx, "_texture_stale", ()))
    optional = {o["name"]: o for o in getattr(ctx, "_texture_optional", ())}
    def v_rank(vs, fid): return next((_variant_rank(k) for k, v in (vs or {}).items() if _variant_fileid(v) == fid), None)
    candidates = []
    for key, change in planned.items():
        if key in decided: continue
        variants = gmap(entry := originals[key], "variants")
        wanted = change["planned_fileid"]
        v_ids = {_variant_fileid(v) for v in variants.values()}
        if gnin(entry, "fileid", v_ids):
            stale.add(entry["name"])
            decided[key] = None
            continue
        installed = bool((folder := mo2 / "mods" / entry["name"] if (mo2 := ga(ctx, "mo2")) is not None else None) and isd(folder))
        receipt = None
        if installed:
            if (val := installed_meta(ctx,
                    entry).get("fileid")) is None and (folder / "meta.ini").is_file(): val = m[1] if (m := _rsearch(r"(?mi)^fileid\s*=\s*(\d+)\s*$",
                            rtext(folder / "meta.ini"))) else None
            with suppress(TypeError, ValueError): receipt = int(val) if val is not None else None
        rank_r = v_rank(variants, receipt) if receipt is not None else None
        rank_w = v_rank(variants, wanted)
        if installed and geq(entry, "kind", "nexus") and rank_w is not None and receipt != wanted:
            if rank_r is not None and rank_r < rank_w:
                ap(candidates, entry, change, receipt)
                continue
            if receipt is None or receipt not in v_ids:
                ap(candidates, entry, change, KEEP_INSTALLED)
                continue
        decided[key] = wanted
    if candidates:
        present = set()
        saved_md5 = ga(ctx, "verified_nexus_md5")
        try: present = set(resolve_nexus(ctx, [{**e, 'fileid': c["planned_fileid"]} for e, c, _ in candidates], wait_seconds=0, inventory_only=True,
                write_page=False, browser=True))
        except Exception as exc: print("[plan] optional texture upgrade check unavailable: " + type(exc).__name__)
        finally:
            if saved_md5 is not None: ctx.verified_nexus_md5 = saved_md5
        for entry, change, receipt in candidates:
            key = cfk(entry, "name")
            if vin(entry, "name", present): decided[key] = change["planned_fileid"]
            else: decided[key], optional[entry["name"]] = receipt, mkd('name modid fileid archive', entry["name"], entry.get("modid"),
                    change["planned_fileid"], gs(change["metadata"], "archive"))
    ctx._texture_stale = sorted(stale)
    ctx._texture_optional = sk(optional.values(), kcf("name"))
    choices = gd(as_dict(ctx.rules), "fomod_choices")
    changes = []
    for key, change in planned.items():
        target = decided.get(key)
        row = originals[key]
        if target == KEEP_INSTALLED:
            row.pop("reinstall", None)
            continue
        if target is None: continue
        if target != change["planned_fileid"]: row.pop("reinstall", None)
        if target == row.get("fileid"): continue
        if target == change["planned_fileid"]: meta = change["metadata"]
        else:
            var = next(({"fileid": target, **v} if is_dict(v) else {"fileid": v} for v in row["variants"].values() if _variant_fileid(v) == target), {})
            meta = {k: var[k] for k in _QT4 if is_text(var.get(k)) and var[k]}
        ap_d(changes, 'name current_fileid planned_fileid', row["name"], old := row.get("fileid"), target)
        _apply_variant_row(row, target, meta, old, choices)
    return changes, [e["name"] for e in with_variants if cfnin(e["name"], planned)]
def go_texture_tier(ctx, entries):
    try:
        from modops_stability import planning_hardware
        hardware = planning_hardware(ctx)
        tier = ctx._texture_tier = texture_tier(hardware, _scale(ctx))
        if tier is None: line, changes, unavailable, stale = "[plan] texture tier unknown (no automatic changes)", [], [], []
        else:
            changes, unavailable = apply_texture_variants(ctx, entries)
            stale = list(getattr(ctx, "_texture_stale", ()))
            h = hardware.get("display_height")
            with_v = sum(1 for e in entries if e.get("variants"))
            line = (f"[plan] texture tier {tier} (VRAM {round(hardware['vram_bytes'] / 2**30)} GiB, {'unknown' if h is None else str(h) + 'p'}): "
                    f"{with_v - len(unavailable)} entries use {tier} or lower variants ({len(changes)} changed), "
                    f"{len(unavailable)} unavailable, {len(stale)} stale_variant_map, {len(getattr(ctx, '_texture_optional', ()))} optional upgrades")
        print(line)
        if _rep(ctx) is not None:
            from modops_size import classify_unavailable
            by_name = {gstr(e, "name"): e for e in entries}
            ukinds = {}
            for name in unavailable:
                k = classify_unavailable(gd(by_name, name))
                ukinds[k] = g0(ukinds, k) + 1
            ctx._go_report["texture_tier"] = mkd('tier changed unavailable unavailable_kinds stale_variant_map optional_upgrades', tier,
                    [c["name"] for c in changes], list(unavailable), ukinds, stale, list(getattr(ctx, "_texture_optional", ())))
        return tier
    except Exception as exc:
        ctx._texture_tier = None
        return _log_ret(f"[plan] texture tier unavailable ({type(exc).__name__}); no automatic changes", None)
def run_plan(args):
    from modops_stability import disk_preflight, planning_hardware
    from modops_size import collect_tier_live_evidence, effective_verified_max, selected_size, sizes_json, tier_budget_table, tier_expansion_readiness
    if gaf(args, "sizes_json"): return _log_ret(_jdumps(sizes_json(load_json(Path(args.catalog)), ga(args, "size")), ensure_ascii=False,
        separators=_QT901), 0)
    catalogue = load_json((ctx := Context(args)).catalogue)
    entries = read_catalogue(ctx)
    hardware = planning_hardware(ctx)
    policy = plugin_budget_policy(catalogue)
    changes, unavailable = texture_variants(entries, (tier := texture_tier(hardware, gd(catalogue, "scale"), args.tier)))
    changes_by_name = {cfk(r, "name"): r for r in changes}
    disk_entries = []
    installed_replacements = 0
    for entry in entries:
        if cfin((row := dict(entry))["name"], changes_by_name):
            row.pop("archive_size_bytes", None)
            if isd(_mod(ctx, row["name"])): installed_replacements += 1
        disk_entries.append(row)
    disk, disk["unknown_variant_replacements"], budget = disk_preflight(ctx, disk_entries), installed_replacements, plugin_budget(entries, ctx)
    report = mkd('schema hardware tier tier_override changes unavailable plugin_budget disk_preflight', "modops.plan.v1", hardware, tier, args.tier,
            changes, unavailable, {**budget, **policy, "full_limit": policy["hard_full"] - policy["reserve_full"], "light_limit": policy["light"]}, disk)
    def shown(v): return "unknown" if v is None else str(v)
    print(f"[plan] CPU: {shown(hardware['cpu_name'])}; physical cores: {shown(hardware['cpu_cores'])}\n"
          f"[plan] RAM total: {shown(hardware['ram_bytes'])} bytes\n"
          f"[plan] GPU: {shown(hardware['gpu_name'])}; VRAM total: {shown(hardware['vram_bytes'])} bytes\n"
          f"[plan] Display: {shown(hardware['display_width'])} x {shown(hardware['display_height'])}, {shown(hardware['refresh_hz'])} Hz\n"
          f"[plan] Texture tier: {tier or 'unknown (no automatic changes)'}{' (override)' if args.tier else ''}")
    for r in changes: print('[plan] {}: fileid {} -> {} ({})'.format(r['name'], r['current_fileid'], r['planned_fileid'], r['variant_tier']))
    for name in unavailable: print('[plan] {}: no variant at or below {}; unchanged'.format(name, tier))
    print_plugin_budget("plan", budget, policy)
    table = tier_budget_table(catalogue, ctx=ctx, reporter=print)
    if (plan_sz := selected_size(ctx, catalogue)) > effective_verified_max():
        report["tier_expansion"] = te = tier_expansion_readiness(catalogue, plan_sz, ctx=ctx, evidence=collect_tier_live_evidence(ctx, plan_sz),
                budget_row=next((r for r in table if veq(r, "size", plan_sz)), None))
        print('[plan] Tier expansion {}: {} (blockers={}, open_gates={})'.format(plan_sz, te['status'], te['blockers'] or 'none', vl(te, 'open_gates')))
    print('[plan] Disk known minimum: {} bytes; free: {} bytes; unknown archives: {}; unknown installed variant replacements: {}'.format(disk[
            'required_free_bytes_at_2_5x'], shown(disk['free_bytes']), disk['unknown_archives'], installed_replacements))
    if disk["warnings"]: print("[plan] Disk warnings: " + "; ".join(disk["warnings"]))
    output = Path(args.output) if args.output else ctx.profile_dir / "modops-plan.json"
    _req(_pnc(_pabs(output)) != _pnc(_pabs(ctx.catalogue)),
         "plan output must not overwrite the catalogue")
    if args.apply and changes:
        updated = {**catalogue, 'entries': []}
        choices = gd(ctx.rules, "fomod_choices")
        for entry in catalogue["entries"]:
            if (ch := changes_by_name.get(gs(row := dict(entry), "name").casefold())): _apply_variant_row(row, ch["planned_fileid"], ch["metadata"],
                    ch["current_fileid"], choices)
            vapp(updated, "entries", row)
        print(f"[plan] Catalogue updated atomically; backup: {_backup_write_catalogue(ctx.catalogue, updated)}")
    elif args.apply: print("[plan] Catalogue unchanged")
    write_json(output, report)
    return _log_ret(f"[plan] Report: {output}", 0)
def run_requirements_dry_run(args, *, adapter=None):
    _req(gaf(args, "dry_run"), "requirements command requires --dry-run")
    from modops_requirements import audit as requirements_audit, deactivate_waiting_parents
    ctx = Context(args)
    entries, report = requirements_audit(ctx, adapter=adapter, persist=False, cache_only=True, full=bool(gaf(args, "full")))
    print("[requirements] DRY-RUN: catalogue/profile unchanged; cache only" + (" (full coverage until quota)" if gaf(args, "full") else ""))
    for item in report["auto_added"]: print('[requirements] would add {} for {}'.format(item['name'], item['required_by']))
    classes = mkd('keep hold skip warn add', 0, 0, 0, 0, vl(report, "auto_added"))
    for item in report["parents"]:
        state = item["state"]
        action = item.get("action")
        name = item["name"]
        if state == "BLOCKED":
            classes["skip"] += 1
            print('[requirements] would skip (blocked: {}) {}'.format(reasons[0] if (reasons := item.get("blocking") or [r.get("reason")
                    for r in gt(item, "requirements") if geq(r, "state", "UNRESOLVABLE")]) else 'unverified dependency', name))
        elif action == "KEEP_LAST_GOOD":
            classes["keep"] += 1
            print(f"[requirements] would keep (metadata unavailable) {name}")
        elif state == "REVIEW":
            classes["warn"] += 1
            first = next((r.get("reason") for r in gseq(item, "requirements") if geq(r, "state", "REVIEW")), "unverified metadata")
            print('[requirements] would warn {} ({})'.format(name, first))
        elif action == "SKIP_THIS_RUN":
            classes["hold"] += 1
            print('[requirements] would hold {} ({})'.format(name, state))
    for kind, field in _QT3: _req(veq(classes, kind, vget(report, "summary", field, classes[kind])), f"requirements dry-run class/summary mismatch: {field}")
    print('[requirements] dry-run classes: would keep {}, would hold {}, would skip {}, would warn {}, would add {}'.format(classes['keep'],
            classes['hold'], classes['skip'], classes['warn'], classes['add']))
    try:
        for name in deactivate_waiting_parents(ctx, entries, dry_run=True): print("[requirements] would deactivate " + name)
    except ModopsError as exc: print("[requirements] would refuse deactivation: " + str(exc))
    return _log_ret("[requirements] DRY-RUN summary: " + jc((f"{k}={v}" for k, v in sorted(vit(report, "summary")))), 0)
def run_models_command(args): return __import__("modops_models").command(ga(args, "models_argv") or [])
@contextlib.contextmanager
def _translate_profile_lock(ctx):
    with _hold_profile_lock(ctx) as (held, _, _): yield held
def run_translate_model_command(args):
    from modops_model_translate import go_model_translation, export_translation_queue, import_translation_answers
    _req(not args.model_run or 1 <= args.minutes <= 1440, "translate --minutes must be 1..1440")
    _req(isd((ctx := Context(args)).profile_dir), "model translation requires an existing MO2 profile")
    with _translate_profile_lock(ctx) as acquired:
        if not acquired: return _log_ret("[models-translate] OFF: PROFILE_BUSY (go or another translation job holds the profile lock)", 1)
        if args.export_queue is not None:
            export_translation_queue(ctx, args.export_queue)
            return 0
        if args.import_answers is not None: return 0 if veq(import_translation_answers(ctx, args.import_answers), "status", "COMPLETE") else 1
        refill_fn = (lambda: {"status": "SKIPPED_NO_REFILL"}) if gaf(args, "no_refill") else (lambda: go_cht_fill(ctx))
        res = go_model_translation(ctx, refill=refill_fn, max_batches=100000, wall_budget=args.minutes * 60, progress_every=10)
        msg = f"[models-translate] standalone: {res['status']}, remaining={res.get('remaining_strings', '?')}, calls={g0(res, 'calls')}"
        return _log_ret(msg, 1 if veq(res, "status", "OFF") else 0)
def run_plugin_light_command(args):
    _req(is_dict(catalogue := load_json((ctx := Context(args)).catalogue)) and is_list(catalogue.get("entries")),
        "plugin-light requires a catalogue entries list")
    _req(nany((ndict(r) for r in catalogue["entries"])), "plugin-light catalogue contains a non-object entry")
    table, counts = plugin_light_inventory(ctx, [r for r in catalogue["entries"] if gt1(r, "enabled")])
    print('[plugin-light] light {}, full {}, not found {}, unreadable {}, left out {}'.format(counts['light'], counts['full'], counts['not_found'],
            counts['unreadable'], counts['left_out']))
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
    bad = args.execute and bool(rep.get("blocked") or any(gne(r, "status", "PROMOTED") for r in gseq(rep, "results")))  # nothing to promote is clean
    if args.prune_retired:
        on = {m.casefold() for m in ordered_mods(ctx.profile_dir)}
        old = [e["name"] for e in gt(load_json(ctx.catalogue),
                "entries") if is_dict(e) and e.get("name") and is_list(e.get("superseded_by")) and any(cf(s) in on for s in e["superseded_by"])]
        rep["reclaim"] = size.reclaim_retired_mods(ctx, old, dry_run=not args.execute or bad)
        if rep["executed"] or not gt1(rep["reclaim"], "dry_run"): write_json(ctx.profile_dir / "modops-renew-receipt.json",
                rep)  # the receipt keeps the reclaim snapshot
    if args.output: write_json(Path(args.output), rep)
    return _log_ret(_jdump(rep), 1 if bad else 0)
def run_tier_expand_command(args):
    import modops_size as size, modops_sources as src
    ctx = Context(args)
    target = nn(args.size, 2000)
    up, tex, zero = (ga(args, k) for k in _QT2)
    if args.plan_ceiling:
        _req(not (args.curate_to is not None or args.curate or args.promote or args.execute or args.apply or args.include_4k or args.no_discover or up or tex or zero), "--plan-ceiling cannot combine with curation/promotion flags")
        rep = size.scale_ceiling_report(ctx)
        return _log_ret(_jdump(rep) if args.json
                else '[tier-expand] scale ceiling: tier {} -> safe auto max {} (binding {}); full {}/{}, light {}/{}, RefHandles {}/{}, '
                    'hardware max {}'.format(rep['current_tier'], rep['safe_auto_max_tier'], rep['binding_limit'], rep['full'], rep['full_cap'],
                        rep['light'], rep['light_cap'], rep['ref_handles'] or '?', rep['ref_handles_cap'], rep['hardware_recommended_max_tier'] or '?'), 0)
    if args.curate_to is not None:
        _req(not (args.curate or args.promote or args.execute or args.size or args.output or args.evidence), "--curate-to cannot combine with --curate/--promote/--execute/--size/--output/--evidence")
        _req(not (args.include_4k and tex and tex != "4K"), "--include-4k conflicts with --texture-tier")
        rep = src.curate_to_tier(ctx, args.curate_to, max_calls_per_wave=args.max_calls_per_wave, discover=not args.no_discover, click_output=args.click_output, apply=bool(args.apply), include_4k_upgrades=args.include_4k, cache_dir=args.cache, global_first=not args.no_global, global_sources_path=args.global_sources,
                                include_tier_upgrades=bool(up), texture_tier=tex, zero_full_slots=bool(zero))
        click = gmap(rep, "click_page")
        return _log_ret(_jdump(rep) if args.json
                else '[tier-expand] curate-to {}: {} wave(s), curated {}, global auto-direct {}, click page {} ({})'.format(args.curate_to,
                        len(gseq(rep, 'waves')), g0(rep, 'total_curated'), g0(rep, 'global_auto_direct'), click.get('path') or '-', g0(click,
                                'count')) + (f"; {rep['hardware_advisory']}" if rep.get("hardware_advisory") else ""), (0 if rep.get("all_grow_ok") else 1))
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
    return _log_ret(_jdump(rep), 1 if (args.promote and args.execute and ng(rep, "promoted") or args.curate and args.apply and ng(rep, "applied")) else 0)
def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    (size_parent := argparse.ArgumentParser(add_help=False)).add_argument("--size", type=parse_size, default=None)
    subs = parser.add_subparsers(dest="command", required=True)
    default_cat = settings_catalog(None)
    with suppress(Exception): default_cat = settings_catalog(read_local_settings())
    cli = qa_table("cli")
    types = {"int": int, "path": Path, "fps": lambda s: "auto" if str(s).lower() == "auto" else int(s)}
    def add_args(target, spec):
        for n in gseq(spec, "flags"): target.add_argument(n, action="store_true")
        for n in gseq(spec, "opts"): target.add_argument(n)
        for n, kw in gseq(spec, "args"):
            kw = dict(kw)
            if "type" in kw: kw["type"] = types[kw["type"]]
            if geq(kw, "choices", "tiers"): kw["choices"] = TEXTURE_TIERS
            target.add_argument(n, **kw)
    for spec in cli["commands"]:
        sp = subs.add_parser(spec["name"], parents=[size_parent] if spec.get("size") else [], **({"add_help": False} if gfl(spec, "add_help") else {}))
        add_args(sp, spec)
        for grp in gseq(spec, "mutex"): add_args(sp.add_mutually_exclusive_group(required=gb(grp, "required")), grp)
        if ctx_mode := spec.get("ctx"):
            sp.add_argument("--profile", **({"required": True} if ctx_mode == "req" else {"default": "ModOps-Main"}))
            sp.add_argument("--catalog", default=default_cat)
            sp.add_argument("--lang", dest="game_lang", choices=_QT162)
            for o in cli["ctx_opts"]: sp.add_argument(o)
    args, extra = parser.parse_known_args(argv)
    if extra and args.command != "models": parser.error("unrecognized arguments: " + j1(extra))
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
        if hasattr(args, "profile") and not gaf(args, "dry_run") and not _skip_hostlock(["", *(sys.argv[1:] if argv is None else argv)]):
            __import__("modops_catalog").owner_switches(watch := Context(args))
        dispatch = {"models": run_models_command, "translate": run_translate_model_command, "plan": run_plan, "grow": run_grow,
                    "requirements": run_requirements_dry_run, "plugin-light": run_plugin_light_command, "update": run_update,
                    "conflicts": run_conflicts_command, "renew": run_renew_command, "tier-expand": run_tier_expand_command,
                    "optimize": run_health_command, "doctor": run_health_command}
        if cmd in dispatch: return dispatch[cmd](args)
        def jout(obj): return _log_ret(_jd(obj, ensure_ascii=False, default=str), 0)
        if cmd == "after-play": return jout(__import__("modops_saves").after_play(Context(args)))
        if cmd == "adopt": return __import__("modops_adopt").run_adopt_command(args)
        if cmd == "lean": return jout(modops_vfs_engine.lean_run(Context(args), dry=args.dry_run))
        if cmd == "tour": return jout(__import__("modops_tour").run(Context(args)))
        if cmd == "due": return __import__("modops_ready").run_due(lambda: Context(args))
        if cmd == "sort": return sum(print(n) is None for n in sort_mods(read_catalogue(Context(args)))) * 0
        if cmd == "add": return __import__("modops_add").run_add(args)
        if cmd == "restore-compact": return jout(restore_compact_cli(Context(args), args.plugin, provider=args.provider))
        if cmd == "go":
            with (contextlib.nullcontext() if args.dry_run else modops_stability.display_awake()): return run_go(args)
        if cmd == "lod":
            _req(isd((ctx := Context(args)).profile_dir), "MO2 profile does not exist")
            require_owned_profile(ctx)
            return _log_ret(_jd((res := run_lod_command(ctx)), ensure_ascii=False, indent=2, default=str), lod_exit_code(res))
        if cmd in cli["stability"]: return run_scale_command(args)
        restore(args.snapshot, catalogue=True)
        return 0
    except (ModopsError, DesktopLeaseError, modops_hostlock.ModelGuardError, RuntimeError, OSError, ValueError, subprocess.SubprocessError, ET.ParseError, zipfile.BadZipFile) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    finally: watch and __import__("modops_catalog").seal(watch, True)
def _skip_hostlock(argv):  # read-only calls never wait
    cmd = j0(argv[1:2])
    flags = {a.partition("=")[0] for a in argv[1:] if a.startswith("-")}
    ro = (cmd in _QT1 or (cmd == "add" and "--accept" not in flags)
          or (cmd == "plan" and "--sizes-json" in flags) or (cmd == "plugin-light" and "--write" not in flags)
          or (cmd in _QT0 and "--fix" not in flags)
          or (cmd == "translate" and "--export-queue" in flags) or (cmd == "tune" and "--dry-run" in flags and not (flags & {"--c1", "--readback"}))
          or (cmd in _QT309 and "--dry-run" in flags) or (cmd == "optimize" and ({"--os-only", "--no-elevate",
              "--result-file"} <= flags or "--audit" in flags)))
    return bool(flags & {"-h", "--help"} or ro)
if __name__ == "__main__":
    try:
        if _skip_hostlock(sys.argv): code = main()
        else:
            with modops_hostlock.held("modops " + j1(sys.argv[1:2])): code = main()
    except modops_hostlock.HostLockError as exc:
        print(f"[hostlock] {exc}", file=sys.stderr)
        code = 3
    raise SystemExit(code)

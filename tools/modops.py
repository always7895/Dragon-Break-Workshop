#!/usr/bin/env python3
"""Skyrim SE 1.7.104 / MO2 installer (Python standard library only)."""
import ctypes, importlib
from modops_shared import use_shared, OWNER_SUFFIX, is_link as _is_link, read_json_dict as _json_dict, wapi, write_profile_text as write_text
use_shared(globals())
import modops_autodebug
import modops_c1
import modops_ready
import modops_saves
import modops_sources
def wdll(name): return importlib.import_module("modops_win32").dll(name)
if __name__ == "__main__": _smods["modops"] = _smods[__name__]  # helpers that import modops share this ModopsError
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
_X900(globals())
for _spec in _LAZY_MOD_SPEC.split():
    _h, _, _subs = _X1(_spec)
    _lk, _, _lm = _X2(_h)
    globals()[_lk] = _LazyMod(_lm or _lk, _lk, _X901(_subs) if _subs else ())
for _spec in _LAZY_FN_SPEC.split():
    _fm, _attrs = _X4(_spec)
    for _item in _X3(_attrs):
        _k, _, _a = _X2(_item)
        globals()[_k] = _lazy_fn(_fm, _a or _k)
_LAZY_VALS = {k: _X902(rhs) for s in _LAZY_VAL_SPEC.split() for k, rhs in (_X903(s),)}
def __getattr__(name):
    if (hit := _LAZY_VALS.get(name)) is not None: return getattr(globals()[hit[0]], hit[1])
    raise AttributeError('module {!r} has no attribute {!r}'.format(__name__, name))
NO_WINDOW = _X5(subprocess)
ROOT = REPO_ROOT
_CORE = _X4599()
DOWNLOAD_HOSTS, REMOTE_KINDS, PARTIAL_SUFFIXES, BASE_MASTERS = (
    vt(_CORE, k) for k in _QT95
)
DATA_FOLDERS, LOOSE_DATA_SUFFIXES = (set(_CORE[k]) for k in _QT94)
_ARCHIVE_RESERVED_NAMES = _X904(_CORE)
class ModopsError(Exception): pass
_EX0 = (KeyError, ModopsError, TypeError, ValueError)
_EL1 = (KeyError, ModopsError, OSError, ValueError, subprocess.SubprocessError)
_EL2 = (AttributeError, KeyError, ModopsError, OSError, TypeError, ValueError)
def _req(cond, msg): chk(cond, msg, ModopsError)
def _ban(cond, msg): ban(cond, msg, ModopsError)
def _log_ret(msg, val=None):
    print(msg)
    return val
def _entry_mod_dir(mo2_dir, e):
    return _X6(mo2_dir, _X905(e, e['name']))
def _mod(ctx, *p): return ctx.mo2.joinpath("mods", *p)
def _emod(ctx, e): return _entry_mod_dir(ctx.mo2, e)
def _pf(ctx, *p): return ctx.profile_dir.joinpath(*p)
_low = ncf
_suf = extcf
_scf = scf
_ul = uniq
def _wpf(ctx, n, o, **k): write_json(_pf(ctx, n), o, **k)
def _rpf(ctx, n, d=None): return read_json_or(_pf(ctx, n), d)
def _jdump(obj, indent=2): return jdump(obj, indent=indent, default=str)
def _dry(ctx):
    return _X906(ctx)
def _en(ctx): return _X7(ctx) == "en"
def _rep(ctx): return r if is_dict(r := _X8(ctx)) else None
def _fail_tool(ctx, name): ctx._tools_failed = {*_X907(ctx, ()), name}
def _cat_dict(ctx): return load_json(ctx.catalogue) if _X9(ctx) and isf(ctx.catalogue) else {}
def _scale(ctx): return _X10(_cat_dict(ctx))
def now(): return _X908(_dt_cls.now(_tz_cls.utc))
sha256 = hash_file
def _sha256_many(paths): return hash_files_many(paths, exists_only=True)
load_json = read_json
def md5(path): return _X11(path)
_PROV_BATCH = []
PROVENANCE_FIELDS = _X909(_CORE)
PROV_KEYS = m_tup(tuple, _CORE["prov_keys"])
REPO_PROVENANCE = ROOT / 'config/modlist-provenance.json'
def prov_uid(r):
    _h0 = r.get
    return 'nexus:skyrimspecialedition:{}:{}'.format(_h0('modid'), _X13(r, 'sha256:' + _X14(r)[:16])) if (k := _X910(r,
        'github' if _h0('repo') else 'nexus' if _h0('modid') and _X12(r) else '')) == 'nexus' else 'github:{}:{}/{}'.format(_h0('repo'), _X15(r),
            _h0('archive')) if k == 'github' else f"direct:{r['sha256'][:16]}" if _h0('url') and _h0('sha256') else 'local:' + _X911(_QR2003.sub('-',
                cf(_h0('name'))))
def prov_path(ctx): return _X912(ctx) or (p if nisd(m := _X16(ctx)) and isd(p := Path(_X913(ctx,
    m))) else m) / "modops-provenance.json"  # runtime ledger: go never dirties the tracked seed
def _ledger_for_write(path, key, kind):  # a locked ledger raises, a corrupt one moves aside: never rewritten as empty
    try: _req(isinstance(data := read_json(path := Path(path)), dict if key else kind) and (not key or isinstance(data.get(key, kind()), kind)), "wrong ledger shape")
    except FileNotFoundError: return {}
    except (ValueError, ModopsError) as exc:
        _X914(path, (aside := path.with_name('{}.corrupt{}'.format(path.name, "-" + now() if exi(_X4442(path)) else ""))))
        return _log_ret('[ledger] WARNING: {} is corrupt ({}); kept as {}'.format(path.name, ename(exc), aside.name), {})
    return data
_REAL_READ_JSON_OR = read_json_or
_PROV_MEMO = StatMemo(8, copy_on_return=False, small_sha_bytes=0)
def _prov_parse(p, data=None):
    return tuple((dict(zip(_X915(d), r)) for r in _X916(d) if is_list(r))) if is_dict((d := ((read_json_or(p,
        {}) if p is not None else {}) if data is None else data))) else ()
def provenance_rows(path, data=None):
    return [r.copy() for r in _PROV_MEMO.get_or_compute(REPO_PROVENANCE,
        _prov_parse)] if data is None and read_json_or is _REAL_READ_JSON_OR and isinstance(path,
        (str, os.PathLike)) and (Path(path) == REPO_PROVENANCE) else [r.copy() for r in _prov_parse(path, data)]
def provenance_index(src):
    idx = {}
    by = {}
    for r in () if is_list(src) else (r for p in (REPO_PROVENANCE, prov_path(src)) for r in provenance_rows(p)):
        by[k] = {**gd(by, (k := _X917(r))), **{f: v for f, v in r.items() if v not in _QT900}}
    for r, keys in ((r, keys) for r in (src if is_list(src) else by.values()) for keys in PROV_KEYS if all((_X918(r, k) for k in keys))):
        push(idx, (keys, *(cfk(r, k) for k in keys)), r)
    return idx
@_ctxmgr
def batch_provenance():
    try: yield ap(_PROV_BATCH, {})
    finally: [record_provenance(p, None, *rows) for p, rows in _X4602(_PROV_BATCH)]
def record_provenance(path, status, *new):
    return sdl(last(_PROV_BATCH), str(path)).extend(({**r, 'status': status or _X17(r)} for r
    in new)) if _PROV_BATCH and new else _write_provenance(path, new, status)
def flush_provenance():
    [(_write_provenance(p, rows), last(_PROV_BATCH).pop(p)) for p, rows in list(vit(_PROV_BATCH, -1) if _PROV_BATCH else ())]
def _write_provenance(path, new, status=None):
    by = {(r["uid"], gnm(r)): r for r in provenance_rows(path, _ledger_for_write(path, "rows", list) if new else None)}
    for r in new:
        by[k] = {**gd(by, (k := (_X919(r, prov_uid(r)), gnm(r)))), **{f: r[f] for f in PROVENANCE_FIELDS if _X918(r, f)}, "uid": k[0],
            "status": status or _X17(r)}
    if new:
        atomic_replace_bytes(Path(path),
            enc_u('{{"schema":"dbw.provenance.v1","fields":{},"rows":[\n'.format(_jdumps(PROVENANCE_FIELDS)) + _X920((jdump(lmap(r.get, PROVENANCE_FIELDS),
            separators=_QT901) for r in sk(by.values(), lambda r: (r["uid"], _X18(r))))) + "\n]}\n"), make_parents=True, durable=True)
def resolve_provenance(q, rows):
    if not q:
        return
    idx = rows if is_dict(rows) else provenance_index(list(rows))
    q = {_X4046((k for k, rx in _QT300 if _rfm(rx, q, _RI))): q} if is_text(q) else q
    for hits in (gseq(idx, (keys, *(cfk(q, k) for k in keys))) for keys in PROV_KEYS if all((_X918(q, k) for k in keys))):
        if hits:
            return hits[0] if _X19({(h['uid'], _X20(h)) for h in hits}) and all((_X921(q, k) or _X921(h, k) or cfk(h, k) == cfk(q,
                k) for h in hits for k in _QT301)) else None
def _state_path(ctx, name): return _X922(ctx, _X4710(name)[:20] + ".json")
def _owned_receipt(folder, receipt_name, schema, mod_name, *, strict=False):
    folder = Path(folder)
    if strict and (exi(folder) or _is_link(folder)):
        _req(_plain_dir(folder) and not _is_link(folder / receipt_name), f"{mod_name}: output is not an owned directory")
        try: receipt = load_json(folder / receipt_name)
        except _E_OV: raise ModopsError(f"{mod_name}: refusing to overwrite a non-owned folder")
        _req(is_dict(receipt) and _X21(receipt, schema) and _X22(receipt, mod_name), f"{mod_name}: refusing to overwrite a non-owned folder")
        return receipt
    return {} if not _plain_dir(folder) or _is_link(folder / receipt_name) else receipt if _X21(receipt := _json_dict(folder / receipt_name), schema) and _X22(receipt, mod_name) else {}
def _backup_write_catalogue(path, data):
    _X923(path, (backup := path.with_name('{}.backup-{}-{}'.format(path.name, now(), _X1211().hex()))))
    write_catalogue(path, data)
    return backup
def _deactivate_plugins(profile_dir, keys):
    if nisf((path := (profile_dir / 'plugins.txt'))):
        return []
    lines = _lines(path)
    disabled = []
    for i, line in enumerate(lines):
        if _X23(line) and cfin((name := line[1:].strip()), keys):
            lines[i] = line[1:]
            ap(disabled, name)
    if disabled:
        write_text(path, jnl(lines))
    return disabled
def _is_hex(val, rx=_H64, low=False):
    return is_text(val) and _X924(rx, val.lower() if low else val)
def check_hash(path, expected, algorithm="sha256"):
    _req(_is_hex(expected, (_H64 if algorithm == "sha256" else _H32), True), 'missing/invalid expected {} for {}'.format(algorithm.upper(), path.name))
    _req((actual := sha256(path) if algorithm == "sha256" else md5(path)).lower() == expected.lower(), '{}: {} mismatch'.format(path.name, algorithm.upper()))
    return actual
def _lines(path): return profile_text(path).splitlines()
def _is_row(line): return line.strip()[:1] not in _QT105
def _row_key(line): return _scf(_X4606(line)) if _is_row(line) else ""  # plugins.txt or loadorder.txt
def _mod_key(line): return _scf(line.strip()[1:]) if line.strip()[:1] in _QT90 else ""  # modlist.txt
def record_tool(ctx, tool, status, reason="", ret=None):
    print('[tool] {} {}'.format(tool, status) + (' (%s)' % reason if reason else ""))
    if (report := _rep(ctx)) is not None: push(_X925(report), tool, {"decision": status, "reason": reason})
    return ret
def catalogue_bytes(catalogue): return (jdump(catalogue, indent=1) + "\n").encode()
def write_catalogue(path, catalogue):
    arb_d(path, catalogue_bytes(catalogue))
    if _X4047(path): _X927().remember(path, catalogue)
def simple_name(value):
    _req(is_text(value) and value and _X928(value) and _X25(value) == value, "invalid mod/profile name")
    _req(value not in _QF106 and nrx(_QR107, value), f"invalid name: {value!r}")
    _req(_X4696(_X27(value)) not in _ARCHIVE_RESERVED_NAMES, f"reserved name: {value!r}")
    return value
def archive_name(value):
    _req(is_text(value) and pn_of(value) == value and ('\\' not in value), 'unsafe archive name')
    _req(extl_in(Path(value), DOWNLOAD_SUFFIXES), 'archive must be .zip, .7z or .rar')
    return simple_name(value)
def archive_member(value):
    _req(is_text(value) and value and "\x00" not in value, "unsafe archive entry")
    parts = _X931(value)
    _ban(ntpath.isabs(value) or any(p in _QT902 or p != _X28(p) or any_in(':<>"|?*', p) or any(ord(c) < 32
            or 127 <= ord(c) <= 159 for c in p) or _X4696(_X27(p)) in _ARCHIVE_RESERVED_NAMES for p in parts), f"unsafe archive entry: {value!r}")
    return _X932(parts)
def _strip_dot(name):
    if ntext(name): return name
    name = sl(name)
    while _X933(name): name = name[2:]
    return None if name in _QT93 else name
def _plain_dir(path): return isd(path) and not _is_link(path)
def safe_target(base, relative, *, source=False, case_cache=None):
    parts = sp_s(archive_member(relative))
    base = Path(base)
    _ban(_is_link(base), "archive target is a link")
    current = base
    for part in parts:
        if (children := case_cache.get(current) if case_cache is not None else None) is None:
            children = {}
            if isd(current):
                for child in current.iterdir(): push(children, _low(child), child)
            if case_cache is not None: case_cache[current] = children
        _req(_X29(matches := gt(children, key := part.casefold())) and not (matches and matches[0].name != part and not source),
                "archive path conflicts with existing case")
        current = matches[0] if source and matches else current / part
        if case_cache is not None and not matches: children[key] = [current]
        _ban(_is_link(current), "archive path contains a link")
    _req(current.resolve().is_relative_to(base.resolve()), "archive path escapes its root")
    return current
def runtime_tuple(s): return m_tup(int, _QR108.findall(str(s))[:4])
def version_key(s):  # total order: 2.0 == 2.0.0, 4.1.5 < 4.1.5g, alpha < beta < rc < release
    head, tag, tail = m.groups() if (m := _QR109.match(strip_s(s))) else (strip_s(s), "~", "")
    return (runtime_tuple(head) + (0,) * 4)[:4], (_X30(m) if (m := _QR110.search(head)) else ""), tag.lower(), runtime_tuple(tail)
def version_newer(candidate, previous):  # a date never compares with a version
    new, old = ('{}.{}.{}{}'.format(m[1], m[3], m[4], s[m.end():]) if (m := _CALENDAR.match(s)) else None for s in (str(candidate), str(previous)))
    return (not new) == (not old) and bool(runtime_tuple(candidate) and runtime_tuple(previous)) and version_key(new or candidate) > version_key(old or previous)
def config_value(key, envname, settings, default=None): return env(envname) or settings.get(key) or default
def check_download_cache_paths(ctx):
    if (cache := _X31(ctx)) is None: return
    cache_root = cache.resolve()
    for label, writable in ((label, writable) for label, writable in (("downloads_dir", ctx.downloads), ("mo2_root", ctx.mo2), ("backup_dir", ctx.backup), ("tools_dir", ctx.tools), ("game_root", ctx.game), ("ini_dir", ctx.ini)) if writable is not None):
        _ban(cache_root == (w := writable.resolve()) or cache_root.is_relative_to(w) or w.is_relative_to(cache_root), "download_cache_dir overlaps writable " + label)
def default_mo2_root(): return ROOT / "MO2"
def read_local_settings():
    if nisf(path := Path(env("MODOPS_LOCAL_SETTINGS", ROOT / 'config/local-settings.json'))): return {}
    try: data = load_json(path)
    except _E_OV as exc: raise ModopsError('{}: unreadable local settings JSON ({})'.format(path, exc)) from None
    _req(is_dict(data), f"{path}: local settings must be a JSON object")
    return data
def settings_catalog(s):
    return str(p if (p := Path(c)).is_absolute() else ROOT / p) if is_dict(s) and is_text((c := _X934(s))) and (c := c.strip()) else str(own if (own := _X935(text_of(is_dict(s) and _X32(s)))).is_absolute() and isf(own) else ROOT / "config/modlist-catalog.json")
def default_download_cache(mo2):
    if not_nt():
        return
    return None if not (drive := Path(_pabs(mo2)).drive) or _X33(drive) or cfeq(drive, _X34(_X35(_env))) or nisd(drive + '\\') else Path(drive + '\\', DOWNLOAD_CACHE_NAME)
class Context:

    def __init__(self, args):
        self.local_settings = s = read_local_settings()
        self.browser = config_value('browser', 'MODOPS_BROWSER', s)
        self.mo2 = Path(args.mo2 or config_value('mo2_root', 'MODOPS_MO2_ROOT', s, str(default_mo2_root())))
        game_data = config_value('game_data', 'MODOPS_GAME_DATA', s)
        game_root = args.game_root or config_value('game_root', 'MODOPS_GAME_ROOT', s)
        self.game = Path(game_root) if game_root else _X936(game_data) if game_data else None
        docs_dir = Path.home() / 'Documents' if (prof_dir := (w32 := _X937()).known_folder('5E6C858F-0E22-4760-9AFE-EA3317B67173')) is not None and cfne(_pabs(str(Path.home())),
            _pabs(str(prof_dir))) else w32.known_folder_documents()
        self.ini = Path(args.ini_dir or config_value('ini_dir', 'MODOPS_INI_DIR', s, str(docs_dir / 'My Games/Skyrim Special Edition')))
        self.backup = Path(args.backup_dir or config_value('backup_dir', 'MODOPS_BACKUP_DIR', s, _X938(self.mo2)))
        self.tools = Path(args.tools_dir or config_value('tools_dir', 'MODOPS_TOOLS_DIR', s, _X4048(self.mo2)))
        self.downloads = Path(args.downloads or config_value('downloads_dir', 'MODOPS_DOWNLOADS', s, _X4049(self)))
        if (cache_dir := (_X31(args) or config_value('download_cache_dir', 'MODOPS_DOWNLOAD_CACHE',
            s))) and _X942(str(cache_dir)):
            self.download_cache = None
        elif cache_dir:
            self.download_cache = Path(cache_dir)
        else:
            self.download_cache = default_download_cache(self.mo2)
            try:
                check_download_cache_paths(self)
            except ModopsError:
                self.download_cache = None
        check_download_cache_paths(self)
        self.profile = simple_name(_X943(args) or '')
        self.profile_dir = _X944(self, self.profile)
        self.catalogue = Path(_X945(args) or settings_catalog(s))
        self.rules_file = Path(env('MODOPS_RULES', ROOT / 'config/modops-rules.json'))
        self.rules = load_json(self.rules_file) if isf(self.rules_file) else {}
        self.dry = _X946(args)
        toolpins.apply(self.tools)
        if _X358(self):
            self.catalogue = _X927().own_list(self.catalogue, self.mo2, s)
        self.acquire_only = _X947(args)
        self.size = _X37(args)
        self.command = _X38(args)
        self.compact = _X39(args)
        self.merge_patches = _X948(args)
        self.esmify = _X40(args)
        self.pack_assets = _X41(args)
        self.allow_save_loss = _X949(args)
        self.lang = _X950(args) or ('en' if _X952(str(config_value('language', 'MODOPS_LANG', s, 'zh'))) else 'zh')
        self.compact_plugins = tuple(_X953(args, ()) or ())
        self.seven_zip = None
        self.pandora = None

    def validate_live(self):
        _req(isf(_X42(self)), f"MO2 not found: {_X42(self)}")
        _req(self.game and isf(_X43(self)), 'SkyrimSE.exe missing: configure MODOPS_GAME_ROOT or game_root')
def file_version(exe):
    if is_nt():
        with _sup(OSError, AttributeError, ValueError):
            if (size := (ver := _X937().dll("version")).GetFileVersionInfoSizeW(str(exe), None)):
                buf = _csb(size)
                val = _cvp()
                length = ctypes.wintypes.UINT()
                if ver.GetFileVersionInfoW(str(exe), 0, size, buf) and ver.VerQueryValueW(buf, '\\', _byref(val), _byref(length)):
                    hi, lo = _upf("<II", ctypes.string_at(val, length.value), 8)
                    return "{}.{}.{}.{}".format(hi >> 16, hi & 65535, lo >> 16, lo & 65535)
    return _X4608(marker) if isf((marker := _X954(exe))) else "unknown"
def read_catalogue(ctx):
    value = _jl(dec_s((raw_catalogue := _X4737(ctx))))
    ctx._selected_catalogue_hash = sha256_bytes(raw_catalogue)
    _req(is_dict(value) and _X44(value), f'invalid catalogue {ctx.catalogue}')
    policy = modops_size.size_policy(value)
    chosen = modops_size.selected_size(ctx, value)
    ve = value['entries']
    en_drop = {_X45(e) for e in ve if _en(ctx) and is_dict(e) and (entry_category(e) == "Translation")}
    smoke = smoke_names(value) - en_drop if chosen == modops_size.SMOKE else None
    ctx._size_selected = chosen
    ctx._size_higher_count = sum((is_dict(e) and _X46(e) and (cfnin(_X47(e), smoke) if smoke is not None else modops_size.tier_of(e,
        policy) > chosen) for e in ve))
    rows = []
    seen = set()
    incompatible = _X955(ctx.rules)
    data = cfs(implicit_game_plugins(ctx)) if _X48(ctx) and isf(_X49(ctx)) else None
    for original in ve:
        if (cfnin(_X47(original), smoke) if smoke is not None else modops_size.tier_of(original, policy) > chosen) or not _X46(original) or cfin(_X47(original), en_drop):
            continue
        _req(cfnin((name := simple_name((_m0 := original.get)("name"))), seen), "duplicate mod: " + name)
        seen.add(name.casefold())
        if (rt := _m0("supported_runtimes")) is not None and RUNTIME not in rt or (_m0("min_runtime")
            and runtime_tuple(RUNTIME) < runtime_tuple(original["min_runtime"])) or (_m0("max_runtime")
            and runtime_tuple(RUNTIME) > runtime_tuple(original["max_runtime"])) or any(("mod_glob" in x
            and _fnmatch(name.casefold(), _X956(x)) for x in incompatible)):
            continue
        if data is not None and (lack := excl(_X957(original), data)):
            pfm("[plan] {}: this game has no {}; not part of the list", name, jc(lack))
            continue
        if _X50(e := dict(original)) and _X51(e, _QT71):
            archive_name(e["archive"])
        ap(rows, e)
    if smoke is not None:
        _ban(missing := (smoke - smap(cfn, rows)), "smoke tier contains incompatible or disabled entries: " + jcs(missing))
    if smoke is None:
        rows = modops_saves.hold(ctx, rows, ve)
        if _X52(ctx) and isf((ap_f := _X958(ctx))):
            ctx._selected_catalogue_hash = sha256_bytes(raw_catalogue + b"\0" + ap_f.read_bytes())
            rows = _X959().effective_entries(ctx, rows)

    def _prune_deps(cur):
        while True:
            enabled = smap(cfn, cur)
            if not (skipped := [e for e in cur if any((cfnin(n, enabled) for k in _QT24 for n in gl(e, k)))]):
                return cur
            _req(smoke is None, "smoke tier has missing dependencies: " + jc(_X53(skipped)))
            for entry in skipped:
                pfm("[plan] skipping {} {}: {} not enabled", "patch" if (is_patch := any((cfnin(n, enabled) for n in _X54(entry)))) else "mod",
                    entry['name'], "target" if is_patch else "requirement")
            skipped_names = smap(cfn, skipped)
            cur = [e for e in cur if ncfnin(e, skipped_names)]
    rows = _prune_deps(rows)
    import modops_add as _add
    if (conflicts := _add.exclusive_conflicts(ctx.rules, rows)):
        chains = _X960(read_json_dict(ROOT / "config/renewal-slots.json"))
        drop_leg = set()
        for _g, _w, names in conflicts:
            c_rows = _X55(rows, names)
            for ch in chains:
                sp = _X961(ch)
                if (lp := _X962(ch)) and sp and any((_rsearch(sp, e['name'], _RI) for e in c_rows)):
                    for e in c_rows:
                        if _X56(e) and _X57(e) and _rsearch(lp, (nm := e['name']), _RI) and (not _rsearch(sp, nm, _RI)):
                            drop_leg.add(nm.casefold())
        if drop_leg:
            for e in rows:
                if ncfin(e, drop_leg):
                    pfm("[plan] skipping superseded mod {}: superseded by upgrade_chains", e['name'])
            rows = _prune_deps([e for e in rows if ncfnin(e, drop_leg)])
            conflicts = _add.exclusive_conflicts(ctx.rules, rows)
        for group, why, names in conflicts:
            raise ModopsError("exclusive group {}: {} are enabled together; {}".format(group, jc(names), why))
    rows.sort(key=lambda e: (_X58(e), cfn(e)))
    if _X59(ctx):
        apply_texture_variants(ctx, rows)
    for e in rows:
        e.update({"plugins": _installed_plugins(_emod(ctx, e), e)} if _X60(e) and _X57(e) else {})
    ctx._selected_rows = rows
    ctx._fomod_tops = None
    ctx._fomod_all = None
    return rows
def request_json(url, *, payload=None, headers=None, hosts=("api.github.com",)):
    _req(_X61(url), "only HTTPS metadata requests allowed")
    h = {"User-Agent": "dragon-break-workshop/1", "Accept": "application/vnd.github+json",
            **({"Content-Type": "application/json"} if (raw := _jdumps(payload).encode() if payload is not None else None) is not None
                    else {}), **(headers or {})}
    import modops_net, modops_nexus_api  # S-1: exact host, no proxy, redirects refused
    try: return modops_nexus_api.github_fetch(url, h, lambda hdrs, **kw: modops_net.fetch_json(url, hosts=hosts, headers=hdrs, data=raw, timeout=30, max_bytes=MAX_JSON, **kw))
    except (OSError, ValueError,
            modops_net.NetRefused) as exc: raise ModopsError('metadata unavailable for {}: {}'.format(urllib.parse.urlsplit(url).hostname,
                    ename(exc))) from exc
def github_asset(repo, tag, asset_name=None, previous=None):
    _req(_QR111.fullmatch(str(repo)), 'invalid GitHub repository')
    _req(_QR112.fullmatch(str(tag)), 'invalid pinned release tag')
    assets = _X62(data := request_json('{}/repos/{}/releases/tags/{}'.format(GITHUB_API, repo, _uquote(tag, safe=''))))
    if asset_name:
        matched = _X63(assets, asset_name)
    else:
        matched = [a for a in assets if extl_in(Path(_X64(a)), DOWNLOAD_SUFFIXES)]
        if previous:

            def vless(s):
                return _X4697(_QR113.sub('', s))
            matched = [a for a in matched if vless(_X64(a)) == vless(previous)]
    _req(_X19(matched), '{}@{}: expected one release asset; got {}'.format(repo, tag, len(matched)))
    url = _X964((asset := matched[0]))
    digest = _X965(asset)
    _req(url.startswith('https://github.com/{}/releases/download/{}/'.format(repo, tag)) and _QR2000.fullmatch(digest),
        '{}@{}: missing publisher SHA256; cannot download'.format(repo, tag))
    return mkd('url sha256 name version', url, _X30(_X65(digest)), asset['name'], data.get('tag_name', tag))
def download_verified(url, path, expected):
    _req(_X61(url), "downloads must be HTTPS")
    if isf(path):
        check_hash(path, expected)
        return path
    mkdirp(path)
    import modops_net  # S-1: streamed to a .part file, pinned, redirect hops revalidated against DOWNLOAD_HOSTS
    try: modops_net.fetch_to_file(url, str(path), sha256=expected.lower(), hosts=DOWNLOAD_HOSTS, headers={"User-Agent": "dragon-break-workshop/1"}, timeout=90)
    except modops_net.NetRefused as exc: raise ModopsError('downloaded {}: {}'.format(path.name, 'SHA256 mismatch' if exc.code == 'HASH_MISMATCH' else exc)) from None
    return path
_nexus_next_call = 0.0
def nexus_query(query, variables):
    global _nexus_next_call
    req = urllib.request.Request(NEXUS_API, data=enc_u(_jdumps({'query': query, 'variables': variables})),
        headers=_X966())
    for attempt in _X967():
        if (wait := _X968(_nexus_next_call - time.monotonic())):
            time.sleep(_X969(wait))
        try:
            with urllib.request.urlopen(req, timeout=40) as response:
                raw = response.read(MAX_JSON + 1)
                hdrs = response.headers
                _req(lle(raw, MAX_JSON), 'Nexus metadata response exceeds size limit')
                _req((rem := (lambda *ns: nx((int(vstrip(hdrs, n)) for n in ns if gstrip(hdrs, n).isdigit()))))('X-RL-Daily-Remaining',
                    'X-RateLimit-Daily-Remaining') != 0, 'Nexus daily API quota exhausted; retry after quota reset')
                if (hourly := rem('X-RL-Hourly-Remaining', 'X-RateLimit-Remaining')) is not None and hourly <= 1:
                    try:
                        delay = float(_X970(hdrs) or '60')
                    except _E_TV:
                        delay = 60.0
                    _nexus_next_call = time.monotonic() + _X969(_X4051(delay))
                else:
                    _nexus_next_call = time.monotonic() + 1.2
                errs, data = _X971(_jl(raw))
                if errs or ndict(data):
                    elist = lflt(is_dict, errs if is_list(errs) else ())
                    sfx = f': {err_s[:160]}' if (err_s := _X4609(('{} {}'.format(_X972(e),
                        _X973(_X4052(e))).strip() for e in elist))) else ''
                    _ban(any_in(_QT115, err_s.casefold()) or (ndict(data) and (not elist)), 'Nexus GraphQL schema error' + sfx)
                    if is_dict(data) and amap(_X66, elist):
                        exc = ModopsError('Nexus GraphQL batch item error' + sfx)
                        exc.partial_data = data
                        exc.error_paths = {p[0] for e in elist if is_list((p := _X66(e))) and p}
                        raise exc
                    raise ModopsError('Nexus GraphQL server error' + sfx)
                return data
        except urllib.error.HTTPError as exc:
            if exc.code != 429:
                raise ModopsError(f'Nexus metadata HTTP {exc.code}') from None
            try:
                retry = float(_X974(exc.headers or {}))
            except _E_TV:
                retry = 0.0
            _nexus_next_call = time.monotonic() + _X969(_X2743(retry if (ok := (0 < retry < 1000000000.0)) else _QT92[attempt]))
            if attempt == 4 or (ok and retry > 120):
                raise ModopsError('Nexus metadata API rate limited' + (f' (Retry-After {_X975(int(retry))}s); resume later with --cache' if ok else ' after bounded retries')) from None
        except (urllib.error.URLError, OSError, ValueError) as exc:
            if attempt == 4:
                raise ModopsError('Nexus metadata unavailable: ' + ename(exc)) from None
            _nexus_next_call = time.monotonic() + _X976(2 ** attempt)
    raise ModopsError('Nexus metadata retries exhausted')
def nexus_hash_batch(digests):
    if not digests:
        return {}
    _req(_X977(digests) and all((_is_hex(d, _H32) for d in digests)), "invalid Nexus metadata batch")
    data = nexus_query("query { " + j1(['h{}:fileHash(md5:"{}"){{gameId modFile{{modId fileId name version}}}}'.format(i, d) for i,
        d in enumerate(digests)]) + " }", {})
    return {d: [x["modFile"] for x in glist(data, f'h{i}') if _X978(x) == str(NEXUS_GAME) and _X979(x)] for i, d in enumerate(digests)}
def nexus_files(modid):
    return lmap(_X980()._sized,
        _X981(nexus_query("query($id:ID!){modFiles(modId:$id,gameId:1704){fileId name version category date sizeInBytes}}", {"id": str(modid)})))
def github_latest(repo):
    _req(_QR111.fullmatch(repo), "invalid GitHub repository")
    return _X982(request_json('{}/repos/{}/releases/latest'.format(GITHUB_API, repo)))
def _toolpin_call(fn, *args, **kwargs):
    try: return fn(*args, **kwargs)
    except toolpins.ToolPinError as exc: raise ModopsError(str(exc)) from None
def pinned_tool(name, path, origin=None): return _toolpin_call(toolpins.require, name, path, origin=origin)
def pinned_override(name): return _toolpin_call(toolpins.env_override, name)
def require_tool_dotnet(name, exe): return _toolpin_call(toolpins.check_dotnet, name, exe)
def with_dotnet(ctx, fn, *args):  # .NET missing: add the pinned portable runtime; MO2 children inherit DOTNET_ROOT
    try: return fn(*args)
    except ModopsError as exc: _req("which is not installed" in str(exc), str(exc))
    with _sup(RuntimeError, OSError): _X983().ensure_dotnet(ctx)
    return fn(*args)
def require_pinned_rules(ctx):
    if _X4738(ctx) == (pinned := (ROOT / 'config/modops-rules.json')).resolve():
        return
    expected = sha256(pinned) if isf(pinned) else None
    _req((actual := (sha256(ctx.rules_file) if isf(ctx.rules_file) else None)) is not None and actual == expected,
        'MODOPS_RULES override {} {}, not the pinned config/modops-rules.json ({}); unset MODOPS_RULES or commit the rules change to config/modops-rules.json'.format(ctx.rules_file,
        'has SHA-256 ' + actual if actual else 'does not exist', expected))
def ensure_7zip(ctx):
    found = [*_X984(_X4053(ctx)), _X985(env('ProgramFiles', 'C:\\Program Files')),
        *map(Path, filter(None, [_X986()]))]
    ctx.seven_zip = pinned_override('7zip') or nx((p for p in found if toolpins.matches('7zip', p))) or ensure_registry_tool(ctx, 'sevenzip')
    return ctx.seven_zip
def ensure_pandora(ctx): return ensure_registry_tool(ctx, "pandora")
def _preflight_paths(base, entries, *, overwrite=False):
    seen = {}
    explicit = set()
    case_cache = {}
    for name, directory in entries:
        for index in _X987((parts := sp_s(archive_member(name)))):
            key = (path := _X932(parts[:index + 1])).casefold()
            is_dir = index < len(parts) - 1 or directory
            _req(not (previous := seen.get(key)) or previous == (path, is_dir), "archive path case alias or file/directory collision")
            if index == len(parts) - 1:
                _req(key not in explicit or (overwrite and (not (is_dir is False and previous[1]))), "duplicate archive path")
                explicit.add(key)
            seen[key] = (path, is_dir)
            _req(nexi((target := safe_target(base, path, case_cache=case_cache))) or isd(target) == is_dir,
                "archive path conflicts with existing file or directory")
def _canonical_entries(entries):
    spelling = {}
    aligned = []
    unique = []
    dirs = set()
    for name, directory in entries:
        parts = sp_s(archive_member(name))
        out = []
        for index, part in enumerate(parts): ap(out, spelling.setdefault(_X4698(out + [part]), part) if index < len(parts) - 1 or directory else part)
        ap(aligned, name := _X932(out), directory)
        if directory:
            if cfin(name, dirs): continue
            dirs.add(name.casefold())
        ap(unique, name, directory)
    return aligned, unique
def _seven_zip_members(listing):
    preamble, marker, members = _X4054(listing)
    _, sep, properties = _X989(preamble)
    _req(marker and '\n----------\n' not in members and sep, 'invalid 7-Zip technical listing')
    props = {}
    for line in properties.splitlines():
        if not line or _QR116.fullmatch(line):
            continue
        key, sep, value = _X68(line)
        _req(sep and key, 'invalid 7-Zip archive properties')
        if key in _QT91:
            _req(key not in props, 'ambiguous archive properties')
            props[key] = value
    _req(_X69(props, ('7z', 'zip', *_QT903)) and _X4056(props), 'unsupported archive')
    _ban((rar := _X69(props, _QT903)) and _X991(props) or _X992(props) or _X4058(props)
    or _X994(props) or (_X4060(props)), 'unsupported archive')
    result = []
    fields = {}
    trailer = False
    tot_bytes = 0
    for line in members.splitlines() + ['']:
        if _QR118.fullmatch(line):
            _ban(trailer, 'ambiguous 7-Zip warning trailer')
            trailer = True
            line = ''
        else:
            _ban(line and trailer, 'data after 7-Zip warning trailer')
        if line:
            key, sep, value = _X68(line)
            _req(sep and key and (key not in fields) and (fields or key == 'Path'), 'invalid 7-Zip member listing')
            fields[key] = value
            continue
        if not fields:
            continue
        unix = last(tokens) if (tokens := _X996(fields).split()) and _QR119.fullmatch(last(tokens)) else None
        win_tok = tokens[0] if tokens and _X70(tokens, unix) and _X997(tokens[0]) else ''
        hex_tok = i16(tokens[0]) if tokens and _X1000(tokens[0][:2]) and _is_hex(tokens[0][2:], _X71(tokens) - 2, True) else 0
        directory = 'D' in win_tok or _X1001(unix or '') or bool(hex_tok & 16)
        if (folder := _X1002(fields)) in _QT90:
            _req(not tokens or (folder == '+') == directory, 'ambiguous 7-Zip directory flag')
            directory = folder == '+'
        bad_attr = 'L' in win_tok or (unix is not None and unix[:1] not in _QT4004) or any((_X1003(t[:1]) for t in tokens
    if t != win_tok)) or bool(hex_tok & 1024) or (hex_tok >> 16 & 61440 not in _QT86)
        _ban(any((_X1004(fields, k) for k in _QT89)) or (rar and _X1005(fields) != '') or any((gs(fields, k) for k in _QT88))
    or bad_attr, 'unsupported archive member')
        if (sz_s := _X1006(fields)).isdecimal():
            tot_bytes += int(sz_s)
        _req(_X72(result) and tot_bytes <= 8 << 30, 'ARCHIVE_CAP_EXCEEDED')
        name = _X73(fields)
        if directory and is_text(name) and name.endswith(_QT87):
            name = name[:-1]
        if (name := _strip_dot(name)) is None:
            _req(directory, "unsafe archive entry: '.'")
            fields = {}
            continue
        ap(result, archive_member(name), directory)
        fields = {}
    return result
def _run_7z(seven_zip, args, archive_label, op_label):
    _req((proc := subprocess.run([str(seven_zip), *args], capture_output=True, encoding="utf-8", errors="strict", timeout=600, creationflags=NO_WINDOW)).stdout is not None and proc.stderr is not None, f"7-Zip {op_label} output is not valid UTF-8")
    _ban(proc.returncode, '{} for {}: {}'.format('7-Zip listing failed' if op_label == 'listing' else '7-Zip failed', archive_label, proc.stderr[-400:]))
    return proc.stdout
def extract(archive, out, seven_zip=None):
    import modops_selfupdate
    _extract(archive, out, seven_zip)
    _ban((hit := modops_selfupdate.defender_hit(out, archive.name)), hit)
def verify_archive_magic(archive):
    if nisf((p := Path(archive))):
        return True
    with _X74(p) as fh:
        head = _X1008(fh)
    _req(_X4061(p) and (head[:4] in _QT4003 or head.startswith(b"7z\xbc\xaf'\x1c")
        or head.startswith(b'Rar!\x1a\x07\x00') or head.startswith(b'Rar!\x1a\x07\x01\x00')), f'ARCHIVE_MAGIC_MISMATCH: {p.name}')
    return True
def _extract(archive, out, seven_zip=None):
    is_z = _X75(archive)
    if isf((p_arc := Path(archive))):
        with _X74(p_arc) as fh:
            if (h4 := _X1009(fh)) in _QT4003 and _X4061(p_arc):
                is_z = True
            elif is_z:
                fh.seek(_X1010(fsz(p_arc) - 65558))
                _ban(b'PK\x05\x06' in fh.read(), f'ARCHIVE_MAGIC_MISMATCH: {p_arc.name}')
                is_z = not (h4.startswith(b"7z\xbc\xaf") or h4.startswith(b'Rar!'))
    if is_z:
        with zipfile.ZipFile(archive) as z:
            verify_archive_magic(archive)
            _req(_X1011((all_infos := z.infolist())) and sum((i.file_size for i in all_infos)) <= 8 << 30, 'ARCHIVE_CAP_EXCEEDED')
            supported = True
            for info in filter(nisd, all_infos):
                try:
                    z.open(info).close()
                except NotImplementedError:
                    supported = False
                    break
            if supported:
                entries = []
                infos = []
                for info in all_infos:
                    original = info.orig_filename
                    directory = info.orig_filename.endswith(_QT87)
                    _req(info.external_attr >> 16 & 61440 in _QT86, 'archive link or special file not supported')
                    if (name := _strip_dot(original[:-1] if directory else original)) is None:
                        _req(directory, "unsafe archive entry: '.'")
                        continue
                    ap(entries, archive_member(name), directory)
                    ap(infos, info)
                aligned, unique = _canonical_entries(entries)
                _preflight_paths(out, unique)
                mkdirs(out)
                case_cache = {}
                tot_w = 0
                for info, (name, directory) in zip(infos, aligned):
                    p = safe_target(out, name, case_cache=case_cache)
                    if directory:
                        mkdirs(p)
                    else:
                        mkdirp(p)
                        ent_w = 0
                        with z.open(info) as src, _X1012(p) as dst:
                            while (chunk := _X1013(src)):
                                ent_w += len(chunk)
                                tot_w += len(chunk)
                                _req(tot_w <= 8 << 30 and ent_w <= info.file_size, 'ARCHIVE_CAP_EXCEEDED')
                                dst.write(chunk)
                return
    verify_archive_magic(archive)
    _req(seven_zip and isf(seven_zip), '7-Zip is required to extract 7z/rar archives and zips with unsupported compression')
    _preflight_paths(out, (entries := _canonical_entries(_seven_zip_members(_run_7z(seven_zip, ['l', '-slt', '-sccUTF-8', '--', str(archive)], archive.name,
        'listing')))[1]))
    with _X1014(dir=out.parent if isd(out.parent) else None) as temp:
        _run_7z(seven_zip, ['x', '-y', '-sccUTF-8', f'-o{(stage := Path(temp))}', '--', str(archive)], archive.name, 'extraction')
        actual = []
        for p in grglob(stage):
            _req(not _is_link(p) and p.resolve().is_relative_to(stage.resolve()), 'archive extracted outside its staging directory')
            ap(actual, relp(p, stage), isd(p))
        _preflight_paths(stage, (actual := _canonical_entries(actual)[1]))
        _req({n.casefold() for n, d in actual if not d} == {n.casefold() for n, d in entries if not d}, '7-Zip output does not match its listing')
        _copy_payloads([(p, out / p.name) for p in stage.iterdir()], out)
def _copy_payloads(mappings, base):
    entries = []
    files = []
    spelling = {}
    for src, dst in mappings:
        _req(not _is_link(src) and exi(src), f"FOMOD references missing or linked payload {src.name}")
        _req(dst.is_relative_to(base), "FOMOD destination escapes its root")
        src_root = src.resolve() if isd(src) else _X4739(src)
        for item in [src] + (_X1015(src) if isd(src) else []):
            _req(not _is_link(item) and item.resolve().is_relative_to(src_root), "FOMOD payload contains a link")
            if (destination := dst / item.relative_to(src) if item != src else dst) == base:
                _req(isd(item), "FOMOD file destination is a directory")
                continue
            parts = []
            for part in destination.relative_to(base).parts: ap(parts, spelling.setdefault(_X4698(parts + [part]), part))
            ap(entries, name := _X932(parts), isd(item))
            ap(files, item, name, isd(item))
    _preflight_paths(base, entries, overwrite=True)
    case_cache = {}
    for item, name, directory in files:
        dest = safe_target(base, name, case_cache=case_cache)
        if directory: mkdirs(dest)
        else:
            mkdirp(dest)
            _X923(item, dest)
def normalize_root(extracted):
    cur = extracted
    for _ in _X1016():
        if _X19(top := _X1017(cur)) and _X4741(top) and (name := _X4063(top)) not in DATA_FOLDERS and (name not in _QT904
                        or any(_X1018(p) in DATA_FOLDERS for p in _X1020(top))): cur = top[0]
        else: break
    return cur
def _fomod_path(value): return _X932(filter(None, (part if part == ".." else _X28(part) for part in _X931(value or ""))))
def _ftag(node): return vlow(_X76(node.tag), -1) if is_text(node.tag) else ""
def _source_mappings(element, root, target):
    mappings = []
    for node in list(element):
        if (kind := _ftag(node)) not in _QT85:
            continue
        raw_dest = node.get('destination', (raw := _X77(node)))
        source = _fomod_path(raw)
        destination = _fomod_path(raw_dest)
        if not (source or (kind == 'folder' and raw.strip())):
            continue
        src = safe_target(root, source, source=True) if source else root
        if kind == 'file' and nisd(src) and (not destination or raw_dest.rstrip().endswith(_QT905)):
            destination = f'{destination}/{src.name}' if destination else src.name
        ap(mappings, src, safe_target(target, destination) if destination else target)
    return mappings
def install_sources(element, root, target): _copy_payloads(_source_mappings(element, root, target), target)
def _fomod_deps(node, flags, active_file, installed_file=None):
    installed_file = installed_file or active_file
    if node is None:
        return True
    _b0 = (results := []).append
    for child in node:
        if (tag := child.tag) == "flagDependency":
            _b0(gs(flags, _X1021(child)) == _X1022(child))
        elif tag == "fileDependency":
            rel = _X1023(child)
            _b0(bool(active_file(rel)) if (state := _X1024(child)) == "Active" else bool(installed_file(rel))
                and (not active_file(rel)) if state == "Inactive" else not installed_file(rel) if state == "Missing" else False)
        elif tag == "gameDependency":
            _b0(GAME_VERSION >= runtime_tuple(_X78(child)))
        elif tag in _QT84:
            _b0(SKSE_VERSION >= runtime_tuple(_X78(child)))
        elif tag == "fommDependency":
            _b0(True)
        elif tag in _QT83:
            _b0(_fomod_deps(child, flags, active_file, installed_file))
    return (any(results) if _X4445(node) else all(results)) if results else True
def _top_names(mods, names, tops):
    for mod in names:
        try:
            [push(tops, n.casefold(), mod) for n in _X1025(mods / mod)]
        except OSError:
            pass
    return tops
def _fomod_rel(value):
    return rel[5:] if _X1026((rel := _fomod_path(value))) else rel
def fomod_file_active(ctx, rel):  # as after this run: write_profile enables the selected mods last
    if not (rel := _fomod_rel(rel)): return False
    if ctx.game and exi(_X79(ctx, archive_member(rel))): return True
    mods = _mod(ctx)
    if (tops := _X1027(ctx)) is None:  # top-level name -> active mods; None: a listed plugin not on disk yet
        rows = lflt(_X81, _X80(ctx, ()))
        tops = ctx._fomod_tops = {p.casefold(): [None] for e in rows for p in _X82(e)}
        _top_names(mods, {*enabled_mods(ctx.profile_dir), *(_X53(rows))} - _X83(_kept_disabled_entries(ctx) if rows else ()), tops)
    return any(mod is None or exi(mods / mod / rel) for mod in gseq(tops, _X84(sp_s(rel))))
def fomod_file_installed(ctx, rel):
    if fomod_file_active(ctx, rel) or not (rel := _fomod_rel(rel)): return bool(rel)
    if (tops := _X1028(ctx)) is None: tops = ctx._fomod_all = _top_names(mods := _mod(ctx), _X1025(mods), {})
    return any(exi(_mod(ctx, mod, rel)) for mod in gseq(tops, _X84(sp_s(rel))))
def install_rule_inputs(rules, entry):
    if (selected := (pins := _X85(rules)).get(key := '{}:{}'.format((_m0 := entry.get)('modid'),
        _m0('fileid')))) is None and is_int((fb := _m0('fomod_choice_fileid'))):
        selected = pins.get('{}:{}'.format(_m0('modid'), fb))
    if selected is not None and (nlist(selected) or nall(map(is_text, selected))):
        raise ModopsError('FOMOD_PIN_INVALID', f"{_m0('name', key)}: fomod_choices must be list[str]")
    result = {'fomod_choices': list(selected)} if selected is not None else {}
    if (prefs := [{'group': _X86(p), 'option_substring': p['option_substring']} for p in _X87(rules) if _fnmatch(_X88(entry), _X1029(p).lower()) and _X1030(p)]):
        result['fomod_preferences'] = prefs
    for rule in (rule for rule in _QT82 if key in gd(rules, rule)):
        result[rule] = sub2(rules, rule, key)
    if (wanted_plugins := _X1031(rules, entry['name'])):
        result['fomod_plugins'] = list(wanted_plugins)
    if (locks := (locks_map := _X89(rules)).get(key)) is None and is_int((fb := _m0('fomod_choice_fileid'))):
        locks = locks_map.get('{}:{}'.format(_m0('modid'), fb))
    if locks is None:
        locks = locks_map.get(entry['name'])
    if is_dict(locks):
        result['fomod_locks'] = locks
    return result
def install_rule_inputs_current(meta, expected):
    if (actual := _X1032(meta)) == expected or ('install_rule_inputs' not in meta and set(expected) == {'fomod_choices'} and _X1033(meta, expected['fomod_choices'])):
        return True
    if ndict(actual) or 'fomod_locks' in actual or 'fomod_locks' not in expected or ({k: v for k, v in expected.items()
    if k != 'fomod_locks'} != actual) or ndict((locks := expected['fomod_locks'])) or nlist((answers := _X1034(meta))) or nall(map(is_text, answers)):
        return False
    groups = {}
    for lk, lock in locks.items():
        if ntext(lk) or ndict(lock) or (not _is_hex(_X1035(lock))) or nlist((raw := _X90(lock))) or nall(map(is_text,
    raw)) or lne(set(raw), len(raw)):
            return False
        step_pfx, bare = (_X91(m), lk[m.end():]) if (m := _QR121.match(lk)) else (None, lk)
        cands = _ul([bare, *(bare[i + 1:] for i, ch in enumerate(bare) if ch == '/')])
        if _X92(hits := ([g for g in cands if all(('{} / {}'.format(g, c) in answers for c in raw))] if raw else [] if any((a.startswith(g + ' / ') for g
    in cands for a in answers)) else [last(cands)])):
            return False
        grp = hits[0]
        push(groups, grp, (step_pfx, _X1036(raw), Counter(('{} / {}'.format(grp, c) for c in raw)), len(raw)))
    for grp, steps in groups.items():
        actual_a = sw_in(answers, grp + ' / ')
        if lne(set((idxs := [i for i, *_ in steps if i is not None])), len(idxs)):
            return False
        if _X19({sig for _, sig, *_ in steps}):
            if sum((w for _, _, w, _ in steps), Counter()) != Counter(actual_a):
                return False
        else:
            if any((i is None or n == 0 for i, _, _, n in steps)) or lne(actual_a, sum((n for _, _, _, n in steps))):
                return False
            pos = 0
            for _, _, want, n in sk(steps, _X1037()):
                if Counter(actual_a[pos:pos + n]) != want:
                    return False
                pos += n
    return True
def fomod_candidates_sha256(names): return _X4725(names)
class FomodEscalation(ModopsError):
    def __init__(self, payload):
        super().__init__('FOMOD_CHOICE_ESCALATE {}/{}: {}'.format(*_X4810(payload), _X93(payload['candidates'])))
        self.payload = payload
def plugin_gate(ctx, **kw): return modops_vfs_engine.gate(ctx, **kw)  # late-bound for patching
def _assemble_decided(unpacked, staged, rules, entry, decide=None, absent=(), **kw):
    memo = {}

    def _k(p):
        return (*_X4811(p), m_tup(_X1039, p['candidates']), _X1040(p))

    def _dec(e, p):
        if (k := _k(p)) not in memo:
            try:
                r = decide(e, p)
            except Exception:
                r = None
            memo[k] = r if is_list(r) else None
        return memo[k]
    replay = (lambda _e, p: gf(memo, _k(p))) if decide else None

    dry_target, kw_dry = staged / '.modops-dry', {k: v for k, v in kw.items() if k != 'auto_defaulted'}

    def matters(rel):

        def on(fn):
            return lambda r: cfeq(_fomod_rel(r), _fomod_rel(rel)) or fn(r)
        try:
            return assemble_fomod(unpacked, dry_target, rules, entry, dry=True, decide=replay, **{**kw_dry,
    'active_file': on(kw['active_file']), 'installed_file': on(kw['installed_file'])}) != plan
        except FomodEscalation:
            return True
        except ModopsError:
            return False
    choices = assemble_fomod(unpacked, staged, rules, entry, decide=_dec if decide else None, **kw)
    if (missing := set(absent)):
        plan = assemble_fomod(unpacked, dry_target, rules, entry, dry=True, decide=replay, **kw_dry)
        absent.intersection_update(lflt(matters, missing))
    return choices
def read_fomod_xml(path):
    _req(lle((raw := rbytes(path)), 4 << 20), f'{pn_of(path)}: FOMOD XML_TOO_LARGE')
    if raw.startswith(b'\xef\xbb\xbf'):
        text = dec_r(raw[3:])
    elif raw.startswith(_QT4002):
        text = _X1041(raw)
    elif b'\x00' in raw[:256]:
        text = raw.decode('utf-16-le' if raw[1:2] == b'\x00' else 'utf-16-be', 'replace')
    else:
        try:
            text = raw.decode()
        except UnicodeDecodeError:
            head = _XML_DECL.match(_X94(raw[:512]))
            enc = _X95(decl, decl[2]) if (decl := (_XML_DECL_ENC.search(head[0]) if head else None)) else ''
            try:
                text = raw.decode(enc or 'cp1252')
            except (LookupError, UnicodeDecodeError):
                text = _X96(raw)
    text = _X97(text)
    _req(nany_in(_QT81, text.upper()), f'{pn_of(path)}: FOMOD DTD_FORBIDDEN')
    if (head := _XML_DECL.match(text)):
        text = _XML_DECL_ENC.sub('', head[0]) + text[head.end():]
    try:
        root_el = ET.fromstring(text)
    except ET.ParseError as exc:
        raise ModopsError('{}: invalid FOMOD XML: {}'.format(pn_of(path), exc)) from exc
    for el in root_el.iter():
        if is_text(el.tag) and '}' in el.tag:
            el.tag = _X76(el.tag)[1]
    return root_el
def _adapt_res_choice(selected, usable, texture_tier):
    if texture_tier not in _QT48 or _X92(selected) or _X98(usable):
        return selected
    s1 = _X1042()

    def strip(s):
        return _X4700(_QR122.sub(' ', _rsub(_RES_TOK, ' ', s)))
    if (cur_r := s1._res_val((cur_nm := _X64(selected[0])))) is None or cur_r == (want := _QT906[texture_tier]):
        return selected
    base = strip(cur_nm)
    return [min(cands, key=lambda rc: (_X1043(rc, want), abs(rc[0] - want)))[1]] if _X99(cands := [(r, c) for c in usable if strip(_X64(c)) == base
        and (r := s1._res_val(_X64(c))) is not None]) else selected
def assemble_fomod(extracted, target, rules, entry, active_file=None, installed_file=None, archive_sha256=None, dry=False, decide=None, texture_tier=None,
    active_mods=(), auto_defaulted=None):
    root = normalize_root(extracted)
    configs = [p for p in _X100(root) if _X1044(p.parent.name)]
    mappings = []
    variant = _X1045((inputs := install_rule_inputs(rules, entry)))
    plugin_wanted = smap(cf, _X1046(inputs))

    def skip_plugin(s):
        return plugin_wanted and isf(s) and (_suf(s) in _PLUGIN_EXTS) and (_low(s) not in plugin_wanted)
    _req(variant is None or not configs, f"{(_k2 := entry['name'])}: variant_subdir is only for non-FOMOD archives")
    if not configs:
        data = nx(((p for p in root.iterdir() if isd(p) and _X1061(p.name))), root)
        if variant is not None:
            _req(is_text(variant) and variant.strip() and nany_in(_QT905, variant) and (variant not in _QT907), f'{_k2}: invalid variant_subdir rule')
            wanted = unicodedata.normalize('NFC', variant).casefold()
            _req(_X19(matches := [p for p in root.iterdir() if p.is_dir() and cfeq(unicodedata.normalize('NFC', p.name), wanted)]),
    '{}: variant_subdir {!r} must match exactly one archive root folder (found {})'.format(_k2, variant, len(matches)))
            data = matches[0]
        mappings.extend(((s, target / (LONE_FOLDERS.get(_X1018(s), s.name) if s.is_dir() else s.name)) for s in data.iterdir()
    if _X1048(s.name) and (not skip_plugin(s))))
        if data != root:
            wanted = cfs(_X101(entry)) - {_low(s) for s, _ in mappings if isf(s)}
            mappings.extend(((s, target / s.name) for s in root.iterdir() if isf(s) and _low(s) in wanted))
        return [] if dry else _copy_payloads(mappings, target) or []
    _req(_X19(configs), 'multiple FOMOD manifests; cannot choose automatically')
    doc = read_fomod_xml(configs[0])
    root = configs[0].parent.parent
    tier = texture_tier or '2K'

    def sub_tier(s):
        return s.replace('$TEXTURE_TIER', tier) if is_text(s) and '$TEXTURE_TIER' in s else s
    prefs = [(None, sub_tier(p)) for p in _X1049(inputs) if p] + [(_X86(p), sub_tier(p['option_substring'])) for p in _X87(inputs)]
    answers = []
    active_file = active_file or (lambda _rel: False)
    installed_file = installed_file or active_file
    _req(_fomod_deps(_X1050(doc), (flags := {}), active_file, installed_file), f'{_k2}: FOMOD moduleDependencies not met')
    sequence = {id(node): index for index, node in enumerate(doc.iter())}
    pending = {}

    def file_priority(node):
        try:
            return _X4065(node)
        except ValueError as exc:
            raise ModopsError('{}: FOMOD file priority {!r} is not a number'.format(entry['name'], _X1052(node))) from exc

    def queue_files(element):
        for node in nn(element, ()):
            if _ftag(node) in _QT908:
                pending.setdefault(id(node), (file_priority(node), sequence[id(node)], node))

    def ordered(parent, tag):
        if parent is None:
            return []
        items = parent.findall(tag)
        return items if (order := _X1053(parent)) == 'Explicit' else sk(items, _X45, rev=order == 'Descending')

    def option_type(plugin):
        if (desc := _X1054(plugin)) is None:
            return 'Optional'
        if (fixed := _X1055(desc)) is not None:
            return _X102(fixed)
        if (dep := _X1056(desc)) is not None:
            for pat in (pat for pat in dep.findall('patterns/pattern') if _fomod_deps(_X1057(pat), flags, active_file, installed_file)):
                return _X102(t) if (t := _X1055(pat)) is not None else 'Optional'
            if (d := _X1058(dep)) is not None:
                return _X102(d)
        return 'Optional'

    def runtime_compatible(choices):
        from modops_stability import parse_skse_version
        verdicts = []
        for choice in choices:
            dlls = []
            for node in choice.findall('files/*'):
                if (src_rel := _fomod_path(_X77(node))):
                    p = safe_target(root, src_rel, source=True)
                    dlls += [p] if isf(p) and _X103(p) else _X1059(p) if isd(p) else []
            ok = []
            for dll in dlls:
                with _sup(OSError, ValueError, _serr):
                    if (compat := parse_skse_version(dll)['compatible']) is not None:
                        ap(ok, compat)
            ap(verdicts, choice, ok)
        return [c for c, ok in verdicts if ok and all(ok)] if any((ok for _, ok in verdicts)) else []

    def provides_wanted(choice):
        for node in choice.findall('files/*'):
            if (kind := _X4742(node)) in _QT80:
                if any((cfin(last(_X105(_fomod_path(r))), plugin_wanted) for r in (_X77(node), _X1060(node)))):
                    return True
                if kind == 'folder':
                    try:
                        if isd((base := safe_target(root, _fomod_path(_X77(node)), source=True))) and any((_low(p) in plugin_wanted for p
    in grglob(base) if isf(p))):
                            return True
                    except ModopsError:
                        pass
        return False
    all_sources = {_X106(_X107(archive_member(r))) for n in doc.iter() if _ftag(n) in _QT909 and (r := _fomod_path(_X108(n)))}
    for src in (src for src in root.iterdir() if _X1018(src) not in all_sources and _X1048(src.name)):
        (mappings.extend(((c, target / c.name) for c in src.iterdir())) if _X1061(src.name) else
            None if skip_plugin(src) else ap(mappings, src, target / src.name))

    def forced(step_idx, step_name, group_name, kind, choices, usable, types):
        rank = {id(c): _FOMOD_RANK.get(types[id(c)], 2) for c in usable}
        top = [c for c in usable if veq(rank, id(c), _X4614(rank))] if usable else []
        if kind == 'SelectAtLeastOne' and top and _X1062(rank, id(top[0])):
            return [c for c in usable if _X1062(rank, id(c))]
        if _X19(top) and (kind != 'SelectAtMostOne' or _X1062(rank, id(top[0]))):
            return top
        if (opt_group := (kind == 'SelectAtMostOne' and (not top or _X1063(rank, id(top[0]))))) and (decide is None or not top):
            return []
        opt_group or _req(_X99(top), '{}: FOMOD_CHOICE_UNMAPPED NO_USABLE_OPTION {}/{}'.format(entry['name'], step_name, group_name))
        payload = {'phase': 'S', 'kind': 'fomod_choice', 'archive_sha256': archive_sha256 or _X20(entry) or hash_file(configs[0], 'sha256'),
    'step_idx': step_idx, 'step': step_name, 'group_name': group_name, 'group_type': kind, 'candidates_sha256': fomod_candidates_sha256((_X64(c)
    for c in choices)), 'candidates': [{'name': _X64(c), 'type': types[id(c)]} for c in top], **({'active_mods': list(active_mods)} if active_mods else {}), **({'optional_group': True} if opt_group else {})}
        picked = None
        if decide is not None:
            names = _X83(payload['candidates'])
            try:
                picked = decide(entry, payload)
            except Exception:
                picked = None
            if opt_group and is_list(picked) and (not picked):
                return []
            if is_list(picked) and picked and leq(set(picked), len(picked)) and (_X19(picked) or kind not in _QT79) and all((is_text(x) and x in names
    for x in picked)):
                by_name = {_X64(c): c for c in top}
                return [by_name[x] for x in picked if x in by_name]
        if picked is not False:
            if opt_group:
                return []
            if _X1064(entry):
                if auto_defaulted is not None:
                    _X1065(auto_defaulted, step_name, group_name, _X64(top[0]))
                return top[:1]
        raise FomodEscalation(payload)
    queue_files(_X1066(doc))
    option_types = {}
    locks = _X89(inputs)
    visible_choices = []
    empty = set()
    flat = _X4701
    for step_idx, step in enumerate(ordered(_X1067(doc), 'installStep')):
        if (vis := _X1068(step)) is not None and (not _fomod_deps(vis, flags, active_file, installed_file)):
            continue
        step_name = _X64(step)
        for group in ordered(_X1069(step), 'group'):
            choices = ordered(_X1070(group), 'plugin')
            kind = _X1071(group)
            group_name = _X64(group)
            option_types.update((types := {id(c): option_type(c) for c in choices}))
            usable = [c for c in choices if _X1072(types, id(c))]
            required = [c for c in usable if _X1073(types, id(c))]
            recommended = [c for c in usable if _X1074(types, id(c))]

            def _pref_hit(c):
                cn = flat(_X64(c))
                return any((flat(g) == flat(group_name) and flat(p) in cn if g is not None else flat(p) in flat('{} / {} / {}'.format(step_name,
    group_name, _X47(c))) for g, p in prefs))
            preferred = [c for c in usable if any((g is not None and flat(g) == flat(group_name) and (flat(p) == flat(_X64(c))) for g, p
    in prefs))] or lflt(_pref_hit, usable)
            if plugin_wanted:
                preferred += [c for c in usable if c not in preferred and provides_wanted(c)]
            locked_pick = None
            if (lock := locks.get('{}:{}/{}'.format(step_idx, step_name, group_name), locks.get('{}/{}'.format(step_name, group_name),
    locks.get(group_name)))) is not None:
                _req(is_dict(lock) and _X1075(lock, fomod_candidates_sha256((_X47(c) for c in choices))),
    '{}: FOMOD_CHOICE_UNMAPPED PRESET_STALE {}/{}'.format(_k2, step_name, group_name))
                _h0 = '{}: FOMOD_CHOICE_UNMAPPED PRESET_INVALID {}/{}'.format(_k2, step_name, group_name)
                _req(is_list((raw := _X90(lock))) and allm(is_text, raw) and leq(set(raw), len(raw)), _h0)
                pick = set(raw)
                matched = [c for c in usable if _X109(c, pick)]
                if kind != 'SelectAll' and lgt(matched, len(pick)) and (smap(gnm, matched) == pick):
                    seen_nm = set()
                    dedup = []
                    for c in matched:
                        if (nm := gnm(c)) in seen_nm:
                            continue
                        seen_nm.add(nm)
                        dedup.extend(keep((cm := _X63(matched, nm)), required) or [nx(((x for x in cm if x in recommended)), cm[0])])
                    matched = dedup
                size_ok = gt1(mkd('SelectExactlyOne SelectAtMostOne SelectAtLeastOne SelectAll', _X19(pick), _X29(pick), _X110(pick), leq(pick,
    len(smap(gnm, usable)))), kind)
                _req((leq(matched, len(usable)) if kind == 'SelectAll' else leq(matched, len(pick)) if kind in _QT79 else lge(matched, len(pick)))
    and smap(gnm, matched) == pick and all_in(required, matched) and size_ok, _h0)
                locked_pick = matched
            _req(_X29(required) or kind not in _QT79, '{}: FOMOD_CHOICE_UNMAPPED CONTRADICTORY_REQUIRED {}/{}'.format(_k2, step_name, group_name))
            one_of = kind in _QT79
            selected = (_adapt_res_choice(locked_pick, usable, texture_tier) if one_of and (not required)
    else locked_pick) if locked_pick is not None else usable if kind == 'SelectAll' else (_adapt_res_choice(preferred[:1], usable,
    texture_tier) if one_of and (not required) else preferred) if preferred else recommended if not one_of and kind != 'SelectAtLeastOne' else required if required and one_of else _X63(usable, isa) if one_of and (isa := _X1042()._by_isa(lmap(_X47, usable))) else forced(step_idx, step_name, group_name, kind, choices, rc if one_of and (rc := runtime_compatible(usable)) else usable, types)
            visible_choices += choices
            sel_ids = set()
            for choice in (selected := ((required or selected)[:1] if one_of else _ul(required + selected))):
                sel_ids.add(id(choice))
                ap(answers, '{} / {}'.format(group_name, _X64(choice)))
                for flag in choice.findall('conditionFlags/flag'):
                    flags[_X64(flag)] = flag.text or ''
                queue_files(_X1076(choice))
                fnodes = choice.findall('files/*')
                is_none = _scf(_X64(choice)) == 'none'
                is_dummy = _X19(choices) and (kind in _QT5201 or _X1073(types, id(choice))) and bool(fnodes) and all((
                    _ftag(n) == 'folder' and not _fomod_path(_X1060(n))
                    and _scf(_fomod_path(_X108(n))) in _QT5202 for n in fnodes))
                if is_none or is_dummy:
                    empty.update((id(n) for n in fnodes if (src := _fomod_path(_X108(n))) and nexi(safe_target(root, src, source=True))))
            for choice in choices:
                if id(choice) in sel_ids:
                    continue
                ctype = option_types[id(choice)]
                for node in (n for n in choice.findall('files/*') if _X111(_X1077(n)) or (ctype != 'NotUsable'
    and _X111(_X1078(n)))):
                    queue_files([node])
    if (conditional := _X1079(doc)) is not None:
        for pat in (pat for pat in conditional.findall('patterns/pattern') if _fomod_deps(_X1057(pat), flags, active_file, installed_file)):
            queue_files(_X1076(pat))
    for _, _, node in sk((r for k, r in pending.items() if k not in empty), _X4545()):
        mappings.extend(_source_mappings([node], root, target))
    if dry:
        return mappings
    _copy_payloads(mappings, target)
    _req(amap(isf, grglob(target)), f'{_k2}: FOMOD yielded no files')
    if plugin_wanted and (absent := sorted(plugin_wanted - {ncf(p) for p in target.iterdir() if isf(p)})):
        _req(_X1080(entry), f'{_k2}: FOMOD_MISSING_WANTED_PLUGINS: {absent}')
        pfm('[install] {}: FOMOD options did not provide {}', _k2, jc(absent))
    return answers
def normalized_exclusions(entry):
    raw = [] if (raw := _X113(entry)) is None else raw
    _req(is_list(raw), "INVALID_EXCLUDE_FILES: expected a list")
    declared = {archive_member(n).casefold() for k in _QT124 for n in gseq(entry, k)}
    incompatible = {archive_member(n).casefold() for n in _X1081(entry) if is_text(n) and _X1082(_X1083(n))}
    forbidden = {".esm", ".esl", ".bsa", ".ba2", ".dll", ".pex"}
    paths = []
    seen = set()
    for item in raw:
        _req(is_text(item) and "\\" not in item, "INVALID_EXCLUDE_FILES: forward-slash relative paths only")
        try: normalized = archive_member(item)
        except ModopsError as exc: raise ModopsError("INVALID_EXCLUDE_FILES: " + str(exc)) from exc
        _req(((key := normalized.casefold()) in incompatible and key not in declared) or not (key in declared or cfin(_X1083(normalized),
                forbidden)), "INVALID_EXCLUDE_FILES: required or executable path " + normalized)
        _req(key not in seen, "INVALID_EXCLUDE_FILES: duplicate path " + normalized)
        seen.add(key)
        ap(paths, normalized)
    return paths
def _staged_file_map(staged, err_prefix):
    files = {}
    for file in grglob(staged):
        _ban(_is_link(file), f"{err_prefix}: staged payload contains a link")
        if isf(file): files[relp(file, staged).casefold()] = file
    return files
def _remove_excluded_files(staged, entry):
    if not (exclusions := normalized_exclusions(entry)):
        return []
    files = _staged_file_map(staged, 'EXCLUDE_UNVERIFIED')
    selected = []
    for name in exclusions:
        pfm('[install] EXCLUDE_FILE_NOT_IN_ARCHIVE: {} (already absent; skip)', name) if (path := cg(files, name)) is None else ap(selected, path)
    for path in selected:
        path.unlink()
    return exclusions
def _ci_child(folder, part): return nx((c for c in folder.iterdir() if _low(c) == part.casefold()))
def _excluded_payload_reappeared(folder, entry):
    for relative in normalized_exclusions(entry):
        path = folder
        try:
            for part in sp_s(relative):
                if _is_link(path): return True
                if nisd(path) or (path := _ci_child(path, part)) is None:
                    path = None
                    break
            if path is not None and (exi(path) or _is_link(path)): return True
        except _E_OV as exc: return _log_ret('[install] {}: excluded path unverifiable ({}: {}); reinstalling'.format(entry['name'], ename(exc),
                exc), True)
    return False
def install_transform_plan(entry):
    if ndict((spec := _X114(entry))) or _X1084(spec):
        return []
    _req(is_list((rows := _X1085(spec))) and rows, "INVALID_INSTALL_TRANSFORM: required transform needs file_mappings")
    pairs = []
    seen = set()
    for row in rows:
        _req(is_dict(row), "INVALID_INSTALL_TRANSFORM: mapping must be an object")
        try:
            source = archive_member(_X1086(row))
            dest = archive_member(_X1087(row))
        except ModopsError as exc:
            raise ModopsError("INVALID_INSTALL_TRANSFORM: " + str(exc)) from exc
        _req(_suf(Path(dest)) not in _QT78, "INVALID_INSTALL_TRANSFORM: executable or plugin destination " + dest)
        _req(cfnin(dest, seen), "INVALID_INSTALL_TRANSFORM: duplicate destination " + dest)
        seen.add(dest.casefold())
        ap(pairs, source, dest)
    return pairs
def install_transform_digest(entry):
    return _X4725(("{}>{}".format(s.casefold(), d.casefold()) for s,
        d in pairs)) if (pairs := install_transform_plan(entry)) else None
def _find_ci_file(folder, relative):
    path = folder
    try:
        for part in sp_s(relative):
            if _is_link(path) or nisd(path) or (path := _ci_child(path, part)) is None: return
        return path if isf(path) else None
    except OSError: return
def _install_transform_wrong(folder, entry):
    for source, destination in install_transform_plan(entry):
        if _find_ci_file(folder, destination) is None:
            return True
        parts = sp_s(source)
        if cfne((staged := nx(((_X932(parts[i:]) for i, p in enumerate(parts[:-1]) if cfin(p, DATA_FOLDERS) and _X4066(p))), source)),
    destination) and _find_ci_file(folder, staged) is not None:
            return True
    return False
def installed_meta(ctx, entry): return _json_dict(_mod(ctx, entry['name'], ".modops-install.json"))
def _installed_plugins(folder, entry):
    return meta['plugins'] if _X115(meta := _json_dict(folder / '.modops-install.json')) and _X116(meta) == _X116(entry) and (meta['plugins'] or _X117(entry) or (not _no_game_payload(folder, {**entry, 'plugins': []}))) else list(_X101(entry))
def missing_payload(folder, entry):
    missing = []
    seen = set()
    put = _installed_plugins(folder, entry)
    normalized_exclusions(entry)
    for relative in [p for p in put if not (_X1088(folder, p).is_file()
        or any((cf_start(q.name, p.casefold() + ".") and q.suffix == ".mohidden" for q in folder.iterdir())))] + list(_X1089(entry)):
        parts = sp_s(archive_member(relative))
        _req(relative not in put or _X19(parts), "{}: plugin must be at the mod root: {}".format(entry['name'], relative))
        if (key := _X4698(parts)) in seen:
            continue
        seen.add(key)
        _ban(_is_link((current := folder)), "payload root is a link")
        for part in parts:
            if nisd(current) or (current := _ci_child(current, part)) is None:
                current = None
                break
            _req(not _is_link(current) and current.resolve().is_relative_to(folder.resolve()), "payload path contains a link or escapes its root")
        if current is None or nisf(current):
            ap(missing, relative)
    return missing
DOC_SUFFIXES = _X1090(_CORE)
def _no_game_payload(folder, entry):
    if _X1091(entry, _installed_plugins(folder, entry)):
        return []

    def game(q):
        return _X1092(q.name) and _X1093(q.name) and ((top := _X84(q.relative_to(folder).parts)) not in _QT911) and (top in DATA_FOLDERS
            or cfnin(q.suffix, DOC_SUFFIXES))
    return [] if any((isf(q) and game(q) for q in grglob(folder))) else ["<no game payload>"]
def _install_memo(ctx, kind, entry, probe):
    if (memo := _X118(ctx)) is None:
        return probe()
    folder = _emod(ctx, entry)
    if gne(memo, (kind, entry['name']), (stamp := [dict(entry), *(fmns(p) if exi(p) else 0 for p in (folder, folder / ".modops-install.json",
        _state_path(ctx, entry['name'])))])) and ((found := probe()) or found is None):
        return found
    memo[kind, entry['name']] = stamp
    return False
def payload_report(ctx, entries, reinstalled=()):
    reinstalled = set(reinstalled)
    rows = []
    for entry in entries:
        folder = _emod(ctx, entry)
        if _X46(entry) and isd(folder):
            row = {"name": entry['name'], "status": "INCOMPLETE" if (missing := (_install_memo(ctx, "payload", entry, lambda: missing_payload(folder, entry) or _no_game_payload(folder, entry) or sorted((relp(p, folder) for p in _X1094(folder / "SKSE/Plugins") if nisf(p.with_name(_QR2006.split(p.name)[0]))))) or [])) else "COMPLETE", "missing_paths": missing}
            if missing and _X119(entry, reinstalled):
                _X1095(row)
            ap(rows, row)
    return rows
def print_incomplete_payload(rows):
    for row in (row for row in rows if row['missing_paths']):
        print(f"[install] INCOMPLETE {row['name']}" + (' (%s)' % row['reason'] if _X120(row) else '') + f": {_X1096(row)}")
def _notify_once(ctx, attr, name, msg):
    if (notified := ga(ctx, attr)) is None: setattr(ctx, attr, notified := set())
    if cfnin(name, notified):
        print(msg)
        notified.add(name.casefold())
    return True
def requires_install(ctx, entry, *, update=False): return update or bool(_install_memo(ctx, "install", entry, lambda: _requires_install(ctx, entry)))
def _late_file(ctx, entry):  # a file whose absence decided this install is active now
    return bool(_X1097(ctx)) and any(fomod_file_active(ctx, r) and nexi(_mod(ctx, entry['name'], r)) for r in _X1098(installed_meta(ctx,
        entry)))
def _requires_install(ctx, entry):
    if _X959().is_adopted_immutable(entry, ctx):
        return False
    if nisd((folder := _emod(ctx, entry))):
        return True
    _h0 = entry['name']
    meta = installed_meta(ctx, entry)
    sound = False
    if isf(folder / '.modops-install.json') and (_late_file(ctx, entry) or not install_rule_inputs_current(meta, install_rule_inputs(ctx.rules, entry))):
        if _X121(entry) and (not {n.casefold() for n in (_X50(meta), _X50(entry)) if is_text(n)
            and n} & _watch_archive_names(ctx)):
            _notify_once(ctx, '_rules_pending_notified', _h0, '[install] %s: rule change pending archive' % _h0)
            sound = None
        else:
            return _notify_once(ctx, '_rules_reinstall_notified', _h0, f"[install] {_h0}: install selection rules changed; reinstalling")
    if (kind := _X122(entry)) in REMOTE_KINDS:
        if missing_payload(folder, entry) or sorted(map(cf, _X123(meta))) != sorted(map(cf, normalized_exclusions(entry))):
            return True
        if install_transform_digest(entry) != _X114(meta) or _install_transform_wrong(folder, entry):
            return _log_ret(f"[install] {_h0}: install_transform not applied; reinstalling through the CATA routing", True)
        if _excluded_payload_reappeared(folder, entry):
            return _notify_once(ctx, '_exclusion_reinstall_notified', _h0,
                f"[install] {_h0}: excluded loose asset returned; reinstalling")
        if 'reinstall' in entry and _X1099(meta, entry['reinstall']) or (kind == 'nexus' and _X124(meta) and _X124(entry)
            and (_X125(meta) != _X125(entry))) or (kind in _QT47 and all((pins := lmap(_X126, (meta, entry)))) and _X70(pins, pins[1])):
            return True
    if kind == 'github' and (not github_folder_intact(folder, entry)):
        return True
    if kind in REMOTE_KINDS:
        if _X127(ctx) and repair_flattened_skse(folder):
            pfm('[install] {}: moved root SKSE plugin files back into SKSE/Plugins', _h0)
        if flattened_install(folder):
            return _log_ret('[install] %s: files sit outside their Data folders; reinstalling' % _h0, True)
    return sound if _X1100((rec := _json_dict(_state_path(ctx, _h0)))) and _X128(rec, _h0) and (_X129(rec) == _X129(entry)) else True if kind == 'github' and (obs := _installed_version(folder)) and (obs != str(_X78(entry))) else sound
def flattened_install(folder):
    try:
        files = lflt(isf, folder.iterdir())
    except OSError:
        return False
    return nany((_X130(p) for p in files)) and any((extl_in(p, LOOSE_DATA_SUFFIXES) for p in files))
def repair_flattened_skse(folder):
    try:
        payload = [p for p in folder.iterdir() if _low(p) not in _QF128]
    except OSError:
        return False
    other_exts = LOOSE_DATA_SUFFIXES - {'.dll'} | _QT77
    if nany((p.is_file() and _X103(p) for p in payload)) or any((p.is_file() and (_X130(p) or extl_in(p,
        other_exts)) for p in payload)) or any((p.is_dir() and cfin(p.name, DATA_FOLDERS) for p in payload)):
        return False
    mkdirs((plugins := (folder / 'SKSE/Plugins')))
    for p in payload:
        _X914(p, plugins / p.name)
    return True
def github_folder_intact(folder, entry):
    if isf((receipt := (folder / ".modops-install.json"))):
        if ndict((record := read_json_or(receipt))) or ((expected := _X126(entry)) and _X126(record) != expected):
            return False
    return bool((ns := {ncf(p) for p in grglob(folder) if p.is_file() and p.name not in _QT912})) and nany((_X1101(n)[0] + ".dll" not in ns for n in ns if ".dll.disabled" in n))
@_ctxmgr
def staging_dir(parent, prefix, *, owner=False):
    for _ in _X1102():
        path = parent / (prefix + _X1103().hex())
        try:
            _X1104(path)
            break
        except FileExistsError: continue
    else: raise ModopsError(f"cannot create staging directory under {parent}")
    try:
        if owner: write_json(path / OWNER_SUFFIX, owner_record())
        yield path
    finally: _rmtree(path)
def _acl_reparse_point(path): return bool(_X131(path.lstat()) & 0x400) or path.is_symlink()
def _acl_check_tree(ctx, folder):
    mo2 = _X4743(ctx)
    folder = Path(folder)
    _req(folder in (_mod(ctx), _X132(ctx)) and folder.resolve() == mo2 / folder.name and not _acl_reparse_point(folder),
            f"refusing ACL repair outside MO2 roots: {folder}")
    pending = [folder]
    while pending:
        with _X1105(pending.pop()) as children:
            for child in children:
                _ban(_acl_reparse_point((path := p_ent(child))), f"refusing recursive ACL repair across reparse point: {path}")
                if isd_ns(child): ap(pending, path)
def repair_mod_acls(ctx):
    if sys.platform != "win32": return
    mods = _mod(ctx)
    overwrite = _X132(ctx)
    if not _X937().dll("shell32").IsUserAnAdmin():
        unreadable = 0
        for folder in (lflt(isd, mods.iterdir()) if isd(mods) else []) + ([overwrite] if isd(overwrite) else []):
            try:
                with _X1105(folder) as children: nx(children)
            except PermissionError: unreadable += 1
        if unreadable: pfm('[acl] {} folders unreadable; rerun go elevated to repair', unreadable)
        return
    if exi(receipt := _X1106(ctx)): return
    roots = [mods] + ([overwrite] if isd(overwrite) else [])
    try:
        for root in roots: _acl_check_tree(ctx, root)
    except (OSError, ModopsError) as exc: return _log_ret(f"[acl] warning: repair not attempted: {exc}")
    codes = {}
    for root in roots:
        try: codes[root.name] = _X1107(["icacls", str(root), "/reset", "/T", "/C", "/Q"], creationflags=NO_WINDOW).returncode
        except OSError as exc: return _log_ret('[acl] warning: reset failed for {}: {}'.format(root, exc))
    if _X4616(codes): return _log_ret(f"[acl] warning: reset failed with exit codes {codes}; retry on next elevated go")
    write_json(receipt, {"schema": "modops.acl-reset.v1", "date": now(), "exit_codes": codes})
    _X1108()
def apply_declared_esl_flag_clears(staged, rules, entry):
    _req(is_list((names := gl(_X1109(rules), "{}:{}".format(*_X178(entry)))))
        and all((is_text(n) and n == pn_of(n) and _X1110(n) and ("/" not in n) and ('\\' not in n) for n in names)),
        f"{(_k0 := entry["name"])}: invalid clear_esl_flags rule")
    changed = []
    for name in names:
        _req(isf((path := safe_target(staged, name, source=True))), "{}: declared ESL flag target missing: {}".format(_k0, name))
        before = path.read_bytes()
        try:
            original = _plugin_header(path)["flags"]
        except _E_OVS as exc:
            raise ModopsError("{}: invalid TES4 for {}: {}".format(_k0, name, exc)) from exc
        if (after_flags := (original & ~512)) != original:
            _X1111("<I", (after := bytearray(before)), 8, after_flags)
            atomic_replace_bytes(path, bytes(after), make_parents=False, durable=True)
        verified = path.read_bytes()
        _req(_X1112(_plugin_header(path), after_flags) and verified[:8] == before[:8] and (verified[12:] == before[12:]),
            "{}: TES4 ESL flag verification failed for {}".format(_k0, name))
        ap(changed, mkd("plugin before_sha256 after_sha256 before_flags after_flags changed", path.name, sha256_bytes(before), sha256_bytes(verified),
            original, after_flags, bool(original & 512)))
    return changed
def _hidden_name(path): return next(p for n in _icnt(1) if nexi(p := path.with_name(path.name + f".{n}" * (n > 1) + ".mohidden")))
def keep_owner_choices(old, new):
    if nisd(old):
        return
    if (notes := (_QR2001.findall(ini.read_text(encoding="utf-8-sig",
        errors="replace")) if (ini := (old / "meta.ini")).is_file() else [])) and nexi(new / "meta.ini"):
        wtext(new / "meta.ini", '[General]\n{}\n'.format(jn(notes)))
    for hidden in _X1113(old):
        if isf((shown := (new / _X133(hidden.relative_to(old))))):
            _X914(shown, _hidden_name(shown))
def _mirror_quarantine_path(ctx): return _X1114(ctx)
def _mirror_quarantined(ctx, modid, sha):
    return f'{modid}:{cf(sha)}' in read_json_dict(_mirror_quarantine_path(ctx)) if modid and sha and _X134(ctx) else False
def quarantine_mirror_entry(ctx, modid, sha, reason):
    if _X4512(ctx):
        return
    doc = read_json_dict(qp) if isf((qp := _mirror_quarantine_path(ctx))) else {}
    doc["{}:{}".format(modid or 0, cf(sha))] = {"modid": modid, "sha256": cf(sha), "reason": str(reason)}
    mkdirp(qp)
    write_json(qp, doc, durable=True)
def validate_mirror_payload(ctx, entry, staged, sha=""):
    bad_ext = frozenset(_X1115(_X4702()))
    allow_exe = bool(_X1116(entry, _X4067(entry)))
    allow_root_dll = _X1117(entry)
    staged_pl = set()
    mid = gmid(entry)

    def fail(qr, msg):
        quarantine_mirror_entry(ctx, mid, sha, qr)
        raise ModopsError(msg)
    for p in _X1118(staged):
        if nisf(p):
            continue
        rel = relp(p, staged).casefold()
        ext = extl(p)
        if not allow_exe and ext in bad_ext:
            fail(f'UNEXPECTED_EXECUTABLE:{rel}', f'MIRROR_EXEC_REJECTED: {rel}')
        if ext == ".dll":
            if not allow_root_dll and _X1119(rel):
                fail(f'UNEXPECTED_DLL_PATH:{rel}', f'MIRROR_DLL_PATH_REJECTED: {rel}')
            if _X135(pe := modops_stability.parse_skse_version(p), _QT4001):
                fail("PE_MISMATCH:{}:{}".format(p.name, _X120(pe)), "MIRROR_PE_QUARANTINED: {}: {}".format(p.name, _X120(pe)))
        if "/" not in rel and ext in _PLUGIN_EXTS:
            staged_pl.add(rel)
    if (decl := [cf(x) for x in _X101(entry) if is_text(x)]) and (miss := excl(decl, staged_pl)):
        fail(f"MISSING_DECLARED_PLUGINS:{_X1120(miss)}", f'MIRROR_PLUGIN_PARITY_FAILED: missing {miss}')
def install_one(ctx, entry, archive, *, expected_sha256=None, replace=False):
    _h0 = archive.name
    _c3 = ctx.rules
    name = entry['name']
    if exi((target := _mod(ctx, entry['name']))) and (not replace):
        return _log_ret(f'[install] existing {name}', False)
    for kind in _QT76:
        (_X118(ctx) or {}).pop((kind, name), None)
    _req(isf(archive), f'archive missing: {archive}')
    if _X121(entry):
        _req((expected_md5 := _X136(ctx, {}).get(name)),
            f'{name}: Nexus archive not independently identified through public MD5 metadata')
        _req(_is_hex(expected_md5, _H32, True), f'missing/invalid expected MD5 for {_h0}')
        got_md5, digest = md5_and_sha256(archive)
        _req(got_md5.lower() == expected_md5.lower(), f'{_h0}: MD5 mismatch')
    else:
        digest = sha256(archive)
    if expected_sha256:
        _req(_is_hex(expected_sha256, _H64, True), f'missing/invalid expected SHA256 for {_h0}')
        _req(digest.lower() == expected_sha256.lower(), f'{_h0}: SHA256 mismatch')
    with staging_dir(_mod(ctx), '.modops-stage-', owner=True) as temp:
        extract(archive, (unpacked := (temp / 'unpacked')), ctx.seven_zip)
        (staged := (temp / 'staged')).mkdir()
        absent = set()
        old = installed_meta(ctx, entry)
        known = {}

        def ask(fn, rel):
            if (key := (fn, _fomod_rel(rel).casefold())) not in known:
                known[key] = fn(ctx, rel)
            return known[key]

        def active(rel):
            return ask(fomod_file_active, rel) or bool(absent.add(rel))
        act_mods = tuple((e['name'] for e in _X80(ctx, ()) if _X137(e) and _X81(e)))
        auto_def = []
        try:
            choices = _assemble_decided(unpacked, staged, _c3, entry, _X138(ctx), active_file=active, installed_file=lambda rel: active(rel)
                or ask(fomod_file_installed, rel), archive_sha256=digest, absent=absent, texture_tier=_X59(ctx), active_mods=act_mods,
                auto_defaulted=auto_def)
        except FomodEscalation as exc:
            if not (_X1121(old) and _X139(old, digest) and install_rule_inputs_current(old, install_rule_inputs(_c3, entry))):
                raise
            write_json(target / '.modops-install.json', {**old, 'fomod_absent': []}, durable=True)
            return _log_ret('[install] {}: kept as installed; {}'.format(name, exc), True)
        excluded = _remove_excluded_files(staged, entry)
        transformed = []
        if (pairs := install_transform_plan(entry)):
            files = _staged_file_map(staged, 'INSTALL_TRANSFORM_UNVERIFIED')
            vacated = set()
            for src_rel, dest_rel in pairs:
                parts = sp_s(src_rel)
                if (found := nx((files[k] for i in _X987(parts) if (k := _X4698(parts[i:])) in files))) is None:
                    _req(cfin(dest_rel, files), 'INSTALL_TRANSFORM_SOURCE_MISSING: {}: {}'.format(name, src_rel))
                    _X4068(transformed, dest_rel)
                else:
                    mkdirp((dest_p := staged.joinpath(*sp_s(dest_rel))))
                    vacated.add(found.parent)
                    _X914(found, dest_p)
                    files.pop((rel_src := relp(found, staged)).casefold(), None)
                    files[dest_rel.casefold()] = dest_p
                    _X1123(transformed, dest_rel, rel_src)
            moved = {d.casefold() for _, d in pairs}
            for folder in filter(Path.is_dir, _X1124(vacated, lambda p: len(p.parts))):
                for lo in _X1017(folder):
                    rel = relp(lo, staged)
                    if isf(lo) and _suf(lo) == '.hkx' and cfnin(rel, moved):
                        lo.unlink()
                        pfm('[install] {}: dropped unrouted global copy {}', name, rel)
                if _X4618(folder):
                    folder.rmdir()
        esl_clears = apply_declared_esl_flag_clears(staged, _c3, entry)
        if _X1125().guard(ctx, entry, staged):
            return False
        if choices:
            print('  %s: FOMOD ' % name + _X1126(choices))
        _req(amap(isf, grglob(staged)), f'{name}: empty install')
        _req(not (staged_empty := _no_game_payload(staged, {**entry, 'plugins': (staged_plugins := sorted((p.name for p in staged.iterdir() if isf(p)
            and _suf(p) in _PLUGIN_EXTS)))})) or nany((_X1127(p.parent.name) for p in _X100(unpacked)))
            or (choices and install_rule_inputs(_c3, entry)), f'{name}: FOMOD_CHOICE_UNMAPPED NO_GAME_PAYLOAD')
        _ban((_m0 := entry.get)('plugins') and (not staged_plugins) and staged_empty, f'{name}: NO_GAME_PAYLOAD')
        if _X140(entry):
            validate_mirror_payload(ctx, entry, staged, digest)
        write_json(staged / '.modops-install.json',
            mkd('name kind modid fileid version archive sha256 fomod reinstall excluded install_transform transformed esl_flag_clears install_rule_inputs'
            ' fomod_absent plugins auto_defaulted_groups', name, _m0('kind'), _m0('modid'), _m0('fileid'), _m0('version'), _h0, digest, choices,
            _m0('reinstall'), excluded, install_transform_digest(entry), transformed, esl_clears, install_rule_inputs(_c3, entry), sorted(absent),
            staged_plugins, auto_def))
        keep_owner_choices(target, staged)
        flush_tree(staged)
        if not _dry(ctx):
            record_provenance(prov_path(ctx), 'installed', _X1128(entry, _h0, digest,
                _X136(ctx, {}).get(name), fsz(archive)))
        previous = temp / 'previous'
        if exi(target):
            _X914(target, previous)
        try:
            _X914(staged, target)
        except BaseException:
            if exi(previous) and nexi(target):
                _X914(previous, target)
            raise
    if _X60(entry):
        entry['plugins'] = _installed_plugins(target, entry)
    for tops in (ga(ctx, k) for k in _QT75):
        tops is None or _top_names(target.parent, [name], tops)
    write_json(_state_path(ctx, name), _X1129('schema status name version archive_sha256', 'COMPLETE', name, _X129(entry),
        digest))
    pfm('[install] {}: SHA256 {}...', name, digest[:12])
    _dry(ctx) or _X1130(vars(ctx), (archive, entry))
    return True
def exact_nexus_file(entry, lookup=None):
    if (_m0 := entry.get)("fileid"):
        return entry
    rows = lflt(_X142, (lookup or nexus_files)(_X141(entry)))
    expected = _m0("file_version") or _m0("version")
    if "source" not in (labels := _X4620((text_of(_m0(k)) for k in _QT913))):
        rows = [r for r in rows if "source" not in _X45(r)]

    def rname(r):
        return _X45(r)
    pool = (named := ([r for r in rows if rname(r) == title] or [r for r in rows if title in rname(r)] if (title := _X1131(entry)) else [r for r in rows if rname(r) and rname(r) in labels])) or rows
    want = cf(expected or "")
    if not (choices := [r for r in pool if not want or _X1132(r) == want]) and want:
        choices = [r for r in pool if (v := cf(_X129(r))) and want.startswith(v)]
    if _X92(choices) and named:
        newest = max([r for r in named if _X1135(_X143(r))] or named, key=_X144)
        if _X145(choices) and sum((_X144(r) == _X144(newest) for r in choices)) > 1:
            choices = []
        else:
            choices = [newest]
            pfm("[acquire] {}: using newest '{}' {} (catalogue version {})", entry['name'], *_X4812(newest), expected)
    _req(_X19(choices),
        "{}: exact Nexus file ID unresolved ({} metadata candidates). Check https://www.nexusmods.com/skyrimspecialedition/mods/{} and set fileid in config/modlist-catalog.json".format(entry['name'],
        len(choices), entry['modid']))
    pfm("[acquire] {}: resolved exact Nexus file #{}", entry['name'], (resolved := {**entry, "fileid": int(_X1136(choices))})["fileid"])
    return resolved
def nexus_link(e): return 'https://www.nexusmods.com/skyrimspecialedition/mods/{}?tab=files&file_id={}'.format(_X141(e),
        _X147(e))  # never nmm=1: an MO2 inside the browser's job cannot start SKSE
def write_owner_click_page(ctx, entries, arrived=()):
    import modops_owner_click as owner_click
    page = owner_click.write_page_with_state(ctx, (entries := list(entries)), arrived=arrived, optional=_X1137(ctx))
    if _X134(ctx) and not _dry(ctx): record_provenance(prov_path(ctx), "queued", *(e for e in entries if _X137(e)))
    return page
def go_loot(ctx, loot_sort):
    from modops_stability import LOOT_MASTERLIST_PIN, LOOT_PRELUDE_PIN, loot_remember, loot_reuse
    try:
        reused, state = loot_reuse(ctx)
    except _E_OVKT as exc:
        reused = None
        state = {"reason": "receipt unusable: " + ename(exc)}
    if reused is not None:
        return record_tool(ctx, "LOOT", "CURRENT", "plugins, order, game files and pins unchanged", ret=reused)
    try:
        result = loot_sort(ctx)
    except (ValueError, ModopsError, OSError) as exc:
        result = st_r("FALLBACK", str(exc))
    if _X1138(result):
        record_tool(ctx, "LOOT", "RAN", state["reason"])
        if "fingerprint" in state:
            loot_remember(ctx, state, result)
        return result
    record_tool(ctx, "LOOT", "RAN", state["reason"] + "; no PASS, no receipt")
    result = {**result, "status": "FALLBACK"}
    _X1139(result)
    for k in _QT73:
        sdl(result, k)
    result.setdefault("masterlist", _X4813(LOOT_MASTERLIST_PIN))
    result.setdefault("prelude", _X4813(LOOT_PRELUDE_PIN))
    _fail_tool(ctx, "loot")
    return _log_ret("[loot] FALLBACK: {}; {}".format(result["reason"], "load order unchanged; LOOT completion unverified" if _X1140(result) else "deterministic load order kept (not LOOT-sorted)"), result)
def require_job_breakaway():
    if not_nt() or env("MODOPS_SKIP_JOB_CHECK"): return
    k32 = _X937().dll("kernel32")
    in_job = ctypes.c_int(0)
    info = _csb(144)
    k32.GetCurrentProcess.restype = ctypes.c_void_p
    if (k32.IsProcessInJob(ctypes.c_void_p(k32.GetCurrentProcess()), None, _byref(in_job)) and in_job.value and k32.QueryInformationJobObject(None, 9,
            info, 144, None)):
        _req(int.from_bytes(info.raw[16:20], "little") & 0x0800, "這個視窗會擋住 MO2 啟動遊戲（Windows job，error 5）；請改用 DragonBreak.exe 或一般的終端機執行 / This terminal blocks MO2 from launching the game (Windows job, error 5); use DragonBreak.exe or a normal terminal.")
def _browser_download_dirs(ctx):
    if (env := _X1141(_env)):
        return [Path(env)]
    if pres(ctx.downloads).is_relative_to(pres(_X1142())):
        return []
    _b0 = (out := [Path.home() / 'Downloads']).append
    lad = Path(_X1143(_env, Path.home() / 'AppData/Local'))
    app = Path(_X1144(_env, Path.home() / 'AppData/Roaming'))
    with _sup(OSError, ImportError), (wr := _X1145()).OpenKey(wr.HKEY_CURRENT_USER,
    'Software\\Microsoft\\Windows\\CurrentVersion\\Explorer\\User Shell Folders') as k:
        _b0(Path(_X1146(wr.QueryValueEx(k, '{374DE290-123F-4565-9164-39C4925E467B}')[0])))
    _b0(Path.home() / '.ego-browser/state/downloads')
    for b in _BROWSER_DIRS:
        try:
            for prof in _X1147(lad, b).iterdir():
                try:
                    if isd(prof) and (prof.name == 'Default' or _X1148(prof.name)) and (d := text_of(_X1149(_json_dict(prof / 'Preferences')))):
                        _b0(Path(d))
                except OSError:
                    pass
        except OSError:
            pass
    try:
        for prefs in _X1150(app / 'Mozilla/Firefox/Profiles'):
            with _sup(OSError, ValueError):
                if (fl := _QR132.findall((txt := prefs.read_text(encoding='utf-8', errors='ignore')))) and _X1151(fl, -1) and (ms := _QR133.findall(txt)) and (d := _jl(f'"{last(ms)}"')):
                    _b0(Path(d))
    except OSError:
        pass
    return lflt(_X4513, out + [Path(d + '\\', n) for d in sorted({dl_p(ctx).drive, *([m2(ctx).drive] if _X134(ctx) else []), 'C:', 'D:', 'E:'} - {''})
    for n in _QT72])
def _archive_ext(path):  # ego-browser saves an extensionless <UUID>: its magic bytes give the type
    if (s := extl(path)) or cf_end(path.name, PARTIAL_SUFFIXES) or _X148(path.name): return s if s in DOWNLOAD_SUFFIXES else ""
    head = b""
    with _sup(OSError), _X74(path) as fh: head = _X1008(fh)
    return ".7z" if head.startswith(b"7z\xbc\xaf\x27\x1c") else ".zip" if head.startswith(b"PK\x03\x04") else ".rar" if head.startswith(b"Rar!\x1a\x07") else ""
def _watch_folders(ctx, include_browser=True):
    folders = [ctx.downloads] + ([ctx.download_cache] if _X31(ctx) is not None else []) + (_browser_download_dirs(ctx) if include_browser else [])
    seen = set()
    out = []
    for folder in folders:
        try:
            if isd(folder) and (r := folder.resolve()) not in seen and (folder.stat(), seen.add(r)):
                ap(out, folder)
        except OSError:
            pass
    return out
def _nexus_watch_files(ctx, *, include_browser=True):
    for folder in _watch_folders(ctx, include_browser):
        try:
            files = {_low(p): p for p in folder.iterdir()}
            yield from [p for n, p in files.items() if new(n, (*PARTIAL_SUFFIXES, ".aria2")) and nany((n + s in files for s in (*PARTIAL_SUFFIXES, ".aria2")))]
        except OSError:
            pass
def _watch_archive_names(ctx):
    key = tuple((f, fmns(f)) for f in _watch_folders(ctx))
    if (memo := _X1152(ctx)) and _X149(memo, key): return memo[1]
    ctx._watch_names = (key, names := {_low(p) for p in _nexus_watch_files(ctx) if _archive_ext(p) and isf(p)})
    return names
def _in_cache(ctx, path):
    if (cache := _X31(ctx)) is None: return False
    root = cache.resolve()
    return _X4739(path).is_relative_to(root) or path.resolve().is_relative_to(root)
def _verified_cache_archive(ctx, filename, expected):
    if (cache := _X31(ctx)) is None or not expected or nisf((path := (cache / archive_name(filename)))):
        return
    try:
        check_hash(path, expected)
        return path
    except OSError:
        return
    except ModopsError:
        if _X1153(cache_index(cache).get(path.name)) and _X127(ctx):
            _drop_cache_row(cache, path, 'SHA256 differs from cache index')
        return
def _nexus_cache_intact(path, row):
    return (isf(path) and fsz(path) == _X150(row)
            and sha256(path) == _X151(row).lower()
            and md5(path) == _X1154(row).lower())
def scheduled_provider_names(ctx, entries):
    if (cache := _X31(ctx)) is None: return set()
    names = set()
    rows = cache_index(cache)
    for e in entries:
        with _sup(ModopsError, OSError, KeyError, TypeError, ValueError):
            if not requires_install(ctx, e): continue
            if (kind := _X122(e)) == "nexus":
                key = (_X141(e), _X147(e))
                if any(is_dict(r) and _X121(r) and (int(r.get("modid", -1)), int(r.get("fileid",
                    -1))) == key and _nexus_cache_intact(cache / pn_of(fn), r) for fn, r in rows.items()): names.add(cfn(e))
            elif kind in _QT71 and _X20(e) and _verified_cache_archive(ctx, *_X4814(e)): names.add(cfn(e))
    return names
def cache_index(cache, write=False): return dict(_X1155(_ledger_for_write(cache / CACHE_INDEX, "archives", dict) if write else _json_dict(cache / CACHE_INDEX)))
def _write_cache_index(cache, rows): write_json(cache / CACHE_INDEX, {"schema": "dbw.archive-cache.v1", "archives": rows})
def _free_path(path, tag="-"): return next(p for i in _icnt() if nexi(p := path.with_name('{}{}{}{}'.format(path.stem, tag, i, path.suffix)) if i else path))
def quarantine_file(path, root, reason):
    mkdirs(folder := root / QUARANTINE_DIR)
    target = _free_path(folder / path.name)
    rows = [*_ledger_for_write(log := folder / "quarantine.json", None, list)]
    _X914(path, target)  # after the read: a locked log moves nothing
    _X1156(rows, target.name, str(path), reason, _dt_cls.now().astimezone().isoformat(timespec="seconds"))
    write_json(log, rows)
    return _log_ret('[cache] quarantined {}: {}'.format(path.name, reason), target)
def _drop_cache_row(cache, path, reason):
    try:
        rows = cache_index(cache, write=True)
        _ = quarantine_file(path, cache, reason)
    except OSError as exc:
        return _log_ret("[cache] WARNING: could not quarantine {}: {}".format(path.name, ename(exc)))
    if rows.pop(path.name, None) is not None:
        _write_cache_index(cache, rows)
def stale_partials(ctx):
    pidx = provenance_index(ctx)
    own = {ctx.downloads, _X31(ctx)}
    limit = time.time() - 86400
    out = []
    mids = {k[1] for k in pidx if _X149(k, _QT66)}
    for folder in _cleaned_folders(ctx):
        for name, p in (files := {_low(p): p for p in folder.iterdir() if isf(p) and nsym(p)}).items():
            if new(name, (*PARTIAL_SUFFIXES, '.aria2')) or (folder not in own and (not ((('archive',), (base := pstem(name))) in pidx or _arc_modid(Path(base)) in mids))):
                continue
            pair = [p] + ([arc] if _X1157(name) and (arc := files.get(name[:-6])) else [])
            if all(fmtime(q) < limit for q in pair):
                out += pair
    return out
def stalled_downloads(ctx, names, mids):

    def wanted(arc):
        return extl_in(arc, DOWNLOAD_SUFFIXES) and (_low(arc) in names or int(_arc_modid(arc) or 0) in mids)

    def idle(*pair):
        return all((isf(p) and time.time() - fmtime(p) > PARTIAL_STALE_SECONDS for p in pair))
    with contextlib.suppress(OSError):
        return [arc for folder in _watch_folders(ctx) for side in _X1158(folder) if wanted((arc := _X133(side))) and idle(arc, side)]
    return []
def open_click_page(page, browser=None, waits=True):
    if (opener := _X1159(os)) is None or _X1160(_env):
        return False
    print(f'[acquire] opening {page}; click each file, ' + ('go continues automatically' if waits else 'then run go again to install them'))
    if browser:
        if (exe := _X1161(browser)).is_absolute() and _X130(exe) and isf(exe):
            try:
                _X1162([str(browser), pres(page).as_uri()], stdin=_DEVNULL, stdout=_DEVNULL, stderr=_DEVNULL, creationflags=NO_WINDOW)
                return True
            except OSError:
                pass
        else:
            pfm('[acquire] WARNING: configured browser is not an existing absolute .exe path: {}; using the default browser', browser)
    try:
        opener(str(page))
    except OSError:
        pass
    return True
def _atomic_move_archive(src, target, expected_md5):
    _h0 = time.sleep
    for delay in _QT70:
        try:
            _X914(src, target)
            return (target, True)
        except OSError as exc:
            w = _X152(exc)
            if exc.errno == errno.EXDEV or w == 17 or (w in _QT134 and (not delay)):
                break
            if w not in _QT134:
                raise
            _h0(delay)
    tmp = target.with_name(".{}.{}.{}.dbw-tmp".format(target.name, _getpid(), uuid.uuid4().hex[:8]))
    try:
        for delay in _QT70:
            try:
                _X923(src, tmp)
                break
            except OSError as exc:
                if _X152(exc) not in _QT134 or not delay:
                    raise
                _h0(delay)
        _req(md5(tmp) == expected_md5, f'{target.name}: MD5 changed during cross-drive move')
        for delay in _QT70:
            try:
                _X914(tmp, target)
                break
            except OSError as exc:
                if _X152(exc) not in _QT134 or not delay:
                    raise
                _h0(delay)
    finally:
        try:
            unlink_ok(tmp)
        except OSError:
            pass
    for delay in _QT69:
        try:
            src.unlink()
            break
        except FileNotFoundError:
            break
        except PermissionError:
            try:
                _chmod(src, _S_IWRITE)
            except OSError:
                pass
            _h0(delay)
        except OSError:
            _h0(delay)
    return (target, False)
def resolve_nexus(ctx, entries, wait_seconds=None, excluded=(), *, on_ready=None, inventory_only=False, write_page=True, browser=False):
    _ban(inventory_only and on_ready is not None, 'acquire-only cannot accept an install callback')
    check_download_cache_paths(ctx)
    pending = {}
    for entry in entries:
        push(pending, (_X141(entry), _X147(entry)), entry)
    if not pending:
        return {}
    resolved = {}
    verified = {}
    ctx.verified_nexus_md5 = {}
    excluded = smap(_X1163, excluded)
    cache = _json_dict((cache_path := _X153(ctx)))
    print('[acquire] %s Nexus files; manual download only' % len(entries))

    def record_ready(key, archive, digest):
        resolved[key] = archive
        verified[key] = digest
        for entry in pending[key]:
            ctx.verified_nexus_md5[entry['name']] = digest
            if on_ready is not None:
                on_ready(entry, archive)

    def finish_all():
        for key, path in resolved.items():
            _req(nisf(path) or md5(path) == verified[key], f'{path.name}: MD5 changed during download monitoring')
        return {entry['name']: resolved[key] for key, rows in pending.items() for entry in rows}
    for filename, row in (cache_index(store) if (store := _X31(ctx)) is not None else {}).items():
        if ntext(filename) or pn_of(filename) != filename or '/' in filename or ('\\' in filename) or ndict(row) or _X154(row):
            continue
        try:
            key = (_X141(row), _X147(row))
        except _E_KTV:
            continue
        sha_exp = raw_s.lower() if is_text((raw_s := _X20(row))) else ''
        md5_exp = raw_m.lower() if is_text((raw_m := _X155(row))) else ''
        if key not in pending or key in resolved or (not _is_hex(sha_exp)) or (not _is_hex(md5_exp, _H32)):
            continue
        if nisf((path := (store / filename))) or cfin(path.resolve(), excluded):
            continue
        try:
            if not _nexus_cache_intact(path, row):
                inventory_only or _drop_cache_row(store, path, 'hash or size differs from cache index')
                continue
            record_ready(key, path, md5_exp)
        except OSError:
            pass
    if leq(resolved, (_k0 := len(pending))):
        if write_page:
            write_owner_click_page(ctx, entries, resolved)
        return finish_all()
    store_rows = cache_index(store) if store is not None else {}
    known_md5 = {}
    pidx = provenance_index(ctx)
    last_error = None
    retry_at = 0.0
    last_stalled = []
    for row in [*(r for r in store_rows.values() if is_dict(r) and _X121(r)), *(r for (keys, *_), hits in pidx.items() if keys == ('md5',
        ) for r in hits if _X1164(_X4069(r))), *entries]:
        if is_text((raw_d := _X155(row))) and _is_hex((d := raw_d.lower()), _H32):
            with _sup(KeyError, TypeError, ValueError):
                push(known_md5, d, {'modId': _X141(row), 'fileId': _X147(row)})
    pins = {s: [{'modId': k[0], 'fileId': k[1]}] for k, rows in pending.items() for e in rows if _X1165((s := _X14(e).lower())) and {(_X1166(h), _X1167(h)) for h in gseq(pidx, (('sha256',), s))} <= {k}}
    pending_names = {_X156(e) for rows in pending.values() for e in rows} - {''}
    dl_root, tm = _X4744(ctx), time.monotonic
    deadline = tm() + wait_seconds if wait_seconds is not None else None
    last_missing = None
    opened = False
    pending_mids = _X4514(pending)
    host_browser = _X1168(_env)

    def live(k):
        with _sup(OSError, ValueError, IndexError):
            return (st := _X1169((p := _X157(k))).stat()).st_size == _X91(p) and st.st_mtime_ns == _X158(p)

    def save_cache():
        active = {ident for paths in archive_by_digest.values() for _, ident in paths if live(ident)}
        keep = [k for k in cache if k not in active and live(k)]
        keep = active | set(keep[_X1010(len(keep) + len(active) - 4096):])
        write_json(cache_path, {k: v for k, v in cache.items() if k in keep})

    def settle():
        nonlocal changed
        for digest, paths in archive_by_digest.items():
            for archive, identity in paths:
                c_id = cache[identity]
                if not inventory_only and _X159(c_id, []) and cfin(archive.name, pending_names) and (_X4739(archive) == dl_root):
                    try:
                        time.time() - fmtime(archive) > 60 and quarantine_file(archive, ctx.downloads, 'MD5 unknown to Nexus')
                    except OSError:
                        pass
                    continue
                keys = []
                for match in _X1170(c_id):
                    if (key := (int(match.get('modId', -1)), int(match.get('fileId', -1)))) in pending and key not in resolved and (key not in keys):
                        ap(keys, key)
                if not keys:
                    continue
                _req(md5(archive) == digest, '%s: MD5 changed during download monitoring' % archive.name)
                if not inventory_only and _X4739(archive) != dl_root and (not _in_cache(ctx, archive)):
                    target = _free_path(dl_p(ctx, archive.stem + (archive.suffix or _archive_ext(archive))), '-%s-' % digest[:12])
                    src_key = cf(archive.resolve())
                    archive, need_verify = _atomic_move_archive(archive, target, digest)
                    excluded.add(src_key)
                    if need_verify:
                        _req(md5(archive) == digest, '%s: MD5 changed during download monitoring' % archive.name)
                    cache['%s|%s|%s' % (archive, (ts := archive.stat()).st_size, ts.st_mtime_ns)] = {'md5': digest, 'matches': _X1171(cache, identity)}
                for key in keys:
                    record_ready(key, archive, digest)
                discard_spent(ctx, 25)
    asked = False
    while llt(resolved, _k0):
        archive_by_digest = {}
        changed = False
        for path in _nexus_watch_files(ctx, include_browser=browser) if inventory_only else _nexus_watch_files(ctx):
            try:
                if not _archive_ext(path) or cfin(path.resolve(), excluded) or nisf(path):
                    continue
                if host_browser and _X4739(path) != dl_root and (not _in_cache(ctx,
                    path)) and path.suffix and (_low(path) not in pending_names) and (not smap(int, _QR108.findall(path.stem)) & pending_mids):
                    continue
                if is_dict((cache_row := (store_rows.get(path.name) if _in_cache(ctx, path) else None))) and _X160(cache_row, _QT135):
                    continue
                if _X4745((info := path.stat())):
                    continue
                if (record := cache.get(identity := '{}|{}|{}'.format(path, info.st_size, info.st_mtime_ns))) is None:
                    digest = md5(path)
                    if _X4908()(info) != ((after := path.stat()).st_size, after.st_mtime_ns):
                        continue
                    record = cache[identity] = {'md5': digest, 'matches': None}
                    changed = True
            except OSError:
                continue
            if _X1172(record) or (_X159(record, []) and time.time() - _X161(record) > 3600):
                record['matches'] = None
            rm = record['md5']
            if _X1173(cache_row) and _X1174(cache_row, rm) and (not inventory_only):
                _drop_cache_row(store, path, 'MD5 differs from cache index')
                continue
            if _X162(record) and _X163(record, known_md5):
                record['matches'], changed = (known_md5[rm], True)
            push(archive_by_digest, rm, (path, identity))
        if changed:
            save_cache()
        settle()
        if not (inventory_only or asked):
            asked = True
            for key, archive, digest in _X1175().premium_files(ctx, {k: rows[0] for k, rows in pending.items() if k not in resolved}):
                known_md5[digest] = [{'modId': key[0], 'fileId': key[1]}]
                record_ready(key, archive, digest)
                discard_spent(ctx, 25)
        try:
            for i in _X1176(0, len((unknown := [d for d, paths in archive_by_digest.items() if _X162(cache[_X164(paths)])])) * (llt(resolved,
                _k0) and tm() >= retry_at)):
                try:
                    found = nexus_hash_batch(unknown[i:i + 12])
                except ModopsError as exc:
                    import modops_nexus_api as nx
                    if 'rate limited' in cf(exc) and (sec := nx.read_credential()) is not None:
                        with sec:
                            br = nx.Breaker(cap=max(nx.MAX_KEYED_CALLS, len(unknown) + 10))
                            mc = nx.MetaCache(_X165(ctx) if _X134(ctx) else None)
                            for d in unknown[i:]:
                                if not br.allow():
                                    break
                                try:
                                    rows = nx.md5_search(d, secret=sec, breaker=br, cache=mc)
                                except nx.NexusApiError:
                                    break
                                for _, ident in gt(archive_by_digest, d):
                                    cache[ident], changed = ({**cache[ident], 'matches': rows, 'checked': time.time()}, True)
                    if all((_X1177(cache[_X164(archive_by_digest[d])]) for d in unknown[i:])):
                        break
                    for path, ident in (row for d in unknown[i:] * bool(pins) for row in archive_by_digest[d] if _X162(cache[row[1]])):
                        if (hit := pins.get(sha256(path))):
                            cache[ident] = _X4070(cache[ident], hit)
                    if last_error != (es := str(exc)):
                        pfm('[acquire] WARNING: {}; continuing with locally verified archives', exc)
                    ctx._acquire_retry, last_error, retry_at = True, es, tm() + 60
                    break
                for digest, rows in found.items():
                    for _, ident in gseq(archive_by_digest, digest):
                        cache[ident], changed = (_X1179(cache[ident], rows, time.time()), True)
        finally:
            if changed:
                save_cache()
        settle()
        if changed:
            save_cache()
        if (missing := (set(pending) - set(resolved))) != last_missing:
            pfm('[acquire] identified {}/{} Nexus archives by MD5', len(resolved), _k0)
            if write_page:
                write_owner_click_page(ctx, entries, resolved)
            last_missing = missing
        page = _X166(ctx)
        if (stalled := stalled_downloads(ctx, {_X156(e) for k in missing for e in pending[k]}, _X4514(missing))) != last_stalled:
            last_stalled = _log_ret('[acquire] WARNING: {} stalled download(s): {}'.format(len(stalled), jc(map(_X1180(), stalled))), stalled)
        if not missing:
            return finish_all()
        if not opened:
            opened = write_page and open_click_page(page, _X1181(ctx), wait_seconds != 0)
        if deadline is not None and time.monotonic() >= deadline:
            if inventory_only:
                return {entry['name']: resolved[key] for key, rows in pending.items() for entry in rows if key in resolved}
            raise ModopsError('waiting for {} manually clicked Nexus downloads; open {} and rerun'.format(len(missing), page))
        flush_provenance()
        time.sleep(_X1182(_X1010(deadline - time.monotonic())) if inventory_only and deadline is not None else 5)
    return {}
@batch_provenance()
def acquire(ctx, entries, *, wait_seconds=None, force=False, on_ready=None, inventory_only=False, deferred=None):
    _ban(inventory_only and on_ready is not None, 'acquire-only cannot accept an install callback')
    check_download_cache_paths(ctx)
    mkdirs(ctx.downloads)
    ctx._selected_rows = [*_X80(ctx, ()), *entries]
    ctx._fomod_tops = None
    ctx._fomod_all = None
    acquired = {}
    nexus = []
    mirrors = None
    store = _X31(ctx)
    mid_seen = {}
    for row in (*(_X167(read_json_dict(ctx.catalogue)) if _X9(ctx) and isf(ctx.catalogue) else ()), *entries):
        if is_dict(row) and _X121(row) and is_int((m := gmid(row))) and (m > 0):
            add_s(mid_seen, m, (gfid(row), cfn(row)))
    mid_counts = {m: len(vs) for m, vs in mid_seen.items()}
    used_dl = set()
    cached_nx = {(_X141(r), _X147(r)) for fn, r in (cache_index(store) if store is not None else {}).items() if is_dict(r) and _X121(r) and _X4071(r) and _X168(r) and _nexus_cache_intact(store / pn_of(fn), r)}
    for e in entries:
        if not (force or requires_install(ctx, e)):
            continue
        kind, en = (_m0 := e.get)('kind'), e['name']
        orig_mid, orig_fid = _m0('modid'), _m0('fileid')
        shared_mid = g0(mid_counts, orig_mid) > 1
        if kind == 'nexus' and (not inventory_only) and _X1184(e) and _X1185(e) and ((orig_mid, orig_fid) not in cached_nx):
            try:
                import modops_sources as src
                mirrors = src.all_direct_mirrors() if mirrors is None else mirrors
                if callable((m_fn := _X1186(src))):
                    hit_m = m_fn(e, mirrors, shared_modid=shared_mid)
                elif shared_mid:
                    fn_s = text_of(_m0('file_name') or _m0('archive'))
                    hit_m = nx((m for m in mirrors or () if is_dict(m) and _X169(m, orig_mid) and (_X170(m, orig_fid) if _X124(m) else bool(fn_s) and _X1187(m) and bool(_rsearch(m['archive_pattern'], fn_s, _RI)))))
                else:
                    hit_m = src._mirror_for(e, mirrors)
                tag = text_of((_k0 := (pref := (src.resolve_preferred_source(e, mirrors=[hit_m]) if hit_m else {})).get)('tag'))
                orig_ver = _m0('version')
                e_ver = str(orig_ver or (vm[1] if (vm := _QR136.search(text_of(_m0('file_name') or _m0('archive')))) else ''))
                if _X171(pref, src.PREFERRED) and _k0('sha256') and _k0('url') and (not _mirror_quarantined(ctx, orig_mid,
                    _k0('sha256'))) and (not e_ver or (rx_b(_QR9002, tag) and (not version_newer(e_ver, tag)))):
                    if (path := _verified_cache_archive(ctx, *_X4814(pref))) is None:
                        path = dl_p(ctx, (anm := archive_name(pref['archive'])))
                        if cfin(str(path), used_dl):
                            path = dl_p(ctx, '{}-{}-{}'.format(orig_mid, pref['sha256'][:12], anm))
                        _req(nsym(path), f'{path.name}: refusing symlink at download path')
                        held = False
                        if isf(path):
                            try:
                                check_hash(path, pref['sha256'])
                                held = True
                            except ModopsError:
                                quarantine_file(path, path.parent, 'SHA256 mismatch')
                        if not held:
                            path = download_verified(pref['url'], path, pref['sha256'])
                    used_dl.add(_X1188(path))
                    for k in _QT68:
                        e.pop(k, None)
                    e.update(kind=pref['kind'], version=tag or orig_ver or '', preferred_source=src.PREFERRED, nexus_modid=orig_mid, nexus_fileid=orig_fid,
                        **{k: pref[k] for k in _QT302 if _k0(k)})
                    acquired[en] = path
                    pfm('[acquire] {}: promoted to verified global mirror ({}: {})', en, pref['platform'], _k0('repo') or pref['url'])
                    continue
            except (ModopsError, OSError, KeyError, ValueError, re.error) as exc:
                pfm('[acquire] {}: global mirror unavailable ({}); using Nexus', en, ename(exc))
        if kind in REMOTE_KINDS:
            try:
                if kind == 'nexus' and (not ap(nexus, exact_nexus_file(e))):
                    continue
                expected = _m0('sha256')
                path = dl_p(ctx, archive_name((_k1 := e['archive'])))
                pin_sha = _is_hex(expected, _H64, True)
                if (cached := _verified_cache_archive(ctx, _k1, expected)) is not None:
                    acquired[en] = cached
                    continue
                if pin_sha and isf(path) and nsym(path):
                    try:
                        check_hash(path, expected)
                        acquired[en] = path
                        continue
                    except OSError as exc:
                        raise ModopsError('{}: archive is locked or unreadable ({}); kept, retry later'.format(path.name, ename(exc))) from exc
                    except ModopsError:
                        inventory_only or quarantine_file(path, path.parent, 'SHA256 mismatch')
                if kind == 'github':
                    _req(_rfm('[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+', str((repo := _X1189(e)))) and _X172(_X1190(repo), _QT907)
                        and _rfm('[A-Za-z0-9._+-]+', str((tag := _X15(e)))), '%s: invalid GitHub repo/tag' % en)
                    pfx = 'https://github.com/%s/releases/download/' % repo
                    if pin_sha:
                        dl_url = u if is_text((u := _m0('url'))) and cf_start(u, pfx.casefold()) else '{}{}/{}'.format(pfx, _uquote(str(tag), safe=''),
                            _uquote(path.name, safe=''))
                    else:
                        dl_url = (asset := github_asset(repo, tag, _k1))['url']
                        expected = asset['sha256']
                        if (cached := _verified_cache_archive(ctx, _k1, expected)) is not None:
                            acquired[en] = cached
                            continue
                else:
                    _req(expected, '%s: direct source requires pinned SHA256' % en)
                    dl_url = e['url']
                acquired[en] = download_verified(dl_url, path, expected)
            except (ModopsError, OSError, KeyError) as exc:
                if not inventory_only or kind == 'nexus' if deferred is None else isinstance(exc, PermissionError) or _X173(exc) == 28:
                    raise
                if deferred is not None:
                    deferred[en], ctx._acquire_retry = (_err(exc), True)
                pfm('[{}] FETCH-FAILED entry={} kind={} reason={}: {}', 'acquire-only' if inventory_only else 'acquire', en, kind, ename(exc), exc)
        elif kind in _QT67:
            pfm('[acquire] {} entry supplied locally or generated: {}', kind, en)
        else:
            raise ModopsError('%s: unsupported source kind %s' % (en, kind))
    try:
        if on_ready is not None and (not inventory_only):
            for entry in (entry for entry in entries if _X119(entry, acquired)):
                on_ready(entry, acquired[entry['name']])
        (force or inventory_only) or offer_late_files(ctx, entries, show=not nexus)
        acquired.update(resolve_nexus(ctx, nexus, wait_seconds=wait_seconds, excluded=_X4621(acquired), on_ready=None if inventory_only else on_ready,
            inventory_only=inventory_only))
        return acquired
    finally:
        discard_spent(ctx)
def offer_late_files(ctx, entries, show):
    import modops_owner_click as owner_click
    if (rows := [{"kind": "reinstall", **pick_g(e, _QT303)} for e in entries if _X121(e) and gfid(e) and _late_file(ctx, e)
        and (not requires_install(ctx, e))]) == _X1191(owner_click.load_state(ctx.downloads)):
        return
    owner_click.save_optional(ctx.downloads, "reinstalls", rows)
    if show:
        write_owner_click_page(ctx, [])
def _is_local_rec(r): return _X174(r) or _X1192(_X4072(r))
def record_spent(ctx, spent):
    ready = []
    rows = []
    pruning = {a.resolve() for a, _ in spent}
    for arc, known in spent:
        try:
            facts = mkd("archive size_bytes sha256 md5", arc.name, fsz(arc), sha256(arc), md5(arc))
            if known and all((not _is_local_rec(r) and (gmid(r) and gfid(r) or _X175(r) or _X176(r) or (_X1193(r) and _X1194(r) and isf((orig := (arc.parent / r["duplicate_of"]))) and (orig.resolve() not in pruning))) for r in known)):
                rows += [{**r, **facts} for r in known]
                ap(ready, arc)
        except OSError:
            pass
    try:
        (record_provenance(prov_path(ctx), "archive_pruned", *rows), flush_provenance())
    except _E_OV:
        return []
    return ready
def discard_spent(ctx, batch=1):
    if llt((spent := _X1195(ctx, ())), batch):
        return
    ctx._spent, folders, rows = ([], {f.resolve() for f in _cleaned_folders(ctx)}, _X177(_X80(ctx, ())))

    def source(e):
        return _X178(e) if _X121(e) else _X50(e)
    require_desktop_lease("prune_delete")
    checked = _X1175().update_cache(ctx).rows
    for arc, known in (done := [(a, [{**e, **installed_meta(ctx, e)}]) for a, e in spent if a.is_file() and _X4739(a) in folders
        and nany((requires_install(ctx, x) for x in (e, *(x for x in rows.values() if source(x) == source(e)))))]):
        if _last_copy(known, checked):
            pfm("[install] {}：這個壓縮檔沒有地方可以再下載，已保留在 {}", _X179(known), arc)
    for arc in record_spent(ctx, [row for row in done if not _last_copy(row[1], checked)]):
        _drop_archive(arc)
def _cleaned_folders(ctx):
    own = [f for f in (ctx.downloads, _X31(ctx)) if f and isd(f)]
    return _watch_folders(ctx) if _X1196(_env, _pnc(_pabs(ctx.mo2)) == _pnc(_pabs(Path(config_value("mo2_root", "MODOPS_MO2_ROOT",
        read_local_settings(), str(default_mo2_root())))))) else own
def _drop_archive(arc):
    try:
        arc.unlink()
        unlink_ok(_X180(arc))
    except OSError:
        pass
def _file_ids(node):  # every (modid, fileid) a download list names
    if is_dict(node):
        if is_int(m := node.get("modid", _X181(node))) and is_int(f := node.get("fileid", _X182(node))): yield m, f
        node = lvals(node)
    for child in node if is_list(node) else (): yield from _file_ids(child)
def _last_copy(rows, checked):

    def page(r):
        return any((_X183(f) == _X116(r) and _X1197(_X184(f)) for f in _X1198(p,
            ()))) if (p := checked.get(f"update:{gmid(r)}")) else True
    return bool(rows) and nany((page(r) if _X51(r, _QT915) else _X1199(r) and _X1200(gor(checked, f"gone:{_X176(r)}", _X3701())) for r in rows))
def archive_victims(ctx, entries):
    import modops_owner_click as owner_click
    pidx = provenance_index(ctx)
    seen = _json_dict(_X153(ctx))
    raw = lflt(is_dict, load_json(ctx.catalogue)['entries']) if isf(ctx.catalogue) else []
    on = {**{e['name']: e for e in raw if _X46(e)}, **_X177(entries)}
    have = owner_click._installed_files(ctx)
    sizes = {_X185(r) for k, rows in pidx.items() if _X149(k, ('sha256',)) for r in rows}
    asked = {*_file_ids(owner_click.load_state(ctx.downloads))} - have
    known = {(_X91(k), _X158(k)) for k in pidx if _X149(k, _QT66)} | {*_file_ids(raw)}
    keep = {pres(p) for k in _QT65 if (p := env(k))}
    victims, unknown, held, ctx._last_copies, checked = ([], [], set(), 0, _X1175().update_cache(ctx).rows)

    def whole(e):
        return _X20(installed_meta(ctx, e)) and any((p.is_file() and p.name not in _QT916 for p in grglob(_mod(ctx,
            e['name'])))) and (not requires_install(ctx, e))
    all_arcs = [p for f in _cleaned_folders(ctx) for p in sdir(f) if _archive_ext(p) and isf(p) and nsym(p)]
    now_t = time.time()
    stats = {p: p.stat() for p in all_arcs}
    by_sz = {}
    deduped = set()
    dgm = {}
    dup_idx = {}

    def dig(p):
        if sha256 is hash_file:
            return _ARCHIVE_SHA_MEMO.get_or_compute(p, hash_file)
        if (h := dgm.get(p)) is None:
            h = dgm[p] = sha256(p)
        return h
    for p in all_arcs:
        push(by_sz, (p.parent, stats[p].st_size), p)
    for grp in filter(_X99, by_sz.values()):
        by_sha = {}
        for p in grp:
            push(by_sha, dig(p), p)
        for dg, dups in by_sha.items():
            if _X98(dups):
                continue
            dups.sort(key=lambda p: (p.resolve() not in keep, now_t - stats[p].st_mtime >= 30, rx_b(_QR142, p.name), stats[p].st_mtime, len(p.name), _low(p)))
            deduped.update((drop_d := [x for x in dups[1:] if x.resolve() not in keep and now_t - stats[x].st_mtime >= 30]))
            for x in drop_d:
                push(dup_idx, dups[0], len(victims))
                ap(victims, x, [_X1201('kind name sha256 duplicate_of', x.name, dg, dups[0].name)])
    inst_sha = {}
    inst_nm = set()
    inst_sz = set()
    for e in on.values():
        if _is_local_rec(e):
            continue
        if not (((_m0 := e.get)('url') or _m0('repo') or (_m0('modid') and _m0('fileid'))) and (ms := _X20(mt := installed_meta(ctx, e)))):
            continue
        if _is_local_rec(mt) or any((_X918(e, k) and ((mv := mt.get(k)) in _QT101 and k in _QT917 or (mv not in _QT101 and cf(mv) != cfk(e,
            k))) for k in _QT304)) or (_m0('modid') and _m0('fileid') and (_X186(mt, e['modid']) or _X1202(mt, e['fileid']))):
            continue
        push(inst_sha, ms, e)
        inst_nm.update((n.casefold() for n in (_X50(mt), _m0('archive')) if is_text(n) and n))
        if is_int((sz := _X185(mt))):
            inst_sz.add(sz)
    for arc in all_arcs:
        if arc in deduped:
            continue
        st = stats[arc]
        ar = [r for r in gseq(pidx, (('archive',), _low(arc))) if not _is_local_rec(r)]
        dg = dig(arc) if st.st_size in sizes or st.st_size in inst_sz or ar or (_low(arc) in inst_nm) else None
        rows = [r for r in (gseq(pidx, (('sha256',), dg)) if dg else ()) if not _is_local_rec(r)]
        rows = rows or [_X1203('kind name modid fileid version', _X187(m, arc.name), k[0], k[1], _X146(m)) for m in _X188(gmap(seen,
            '{}|{}|{}'.format(arc, st.st_size, st.st_mtime_ns))) if (k := (_X189(m), _X190(m))) in known]
        if not rows and dg and (dg in inst_sha) and nany((_X20(r) and _X1204(r, dg) for r in ar)):
            rows = [pick_in(e, _QT_ARC_KEYS) | {'sha256': dg} for e in inst_sha[dg]]
        if not rows or arc.resolve() in keep or now_t - st.st_mtime < 30:
            unknown += [arc] if not rows and arc.parent == ctx.downloads else []
            continue
        ids = {_X191(r) for r in rows if gmid(r) and gfid(r)}
        urls = {cf(u) for r in rows if (u := _X175(r)) not in _QT101}
        repos = {cf(p) for r in rows if (p := _X176(r)) not in _QT101}
        digest = _X1205(rows) or dg or dig(arc)
        users = [e for e in on.values() if _X178(e) in ids or _X139(e, digest) or e in gseq(inst_sha, digest)
            or ((u := _X175(e)) not in _QT101 and cfin(u, urls)) or ((p := _X176(e)) not in _QT101 and cfin(p, repos)) or (_X192(e, _X4514(ids)) and _X1206(e) and _X121(e))]
        if not ((last := _last_copy(rows, checked)) or any((not whole(e) for e in users)) or ids & asked or (amap(_X1207, rows)
            and (any((_X192(e, _X4514(ids - have)) for e in on.values())) or any((not whole(e) for e in users))))) or digest in held:
            ap(victims, arc, rows)
            for i in gseq(dup_idx, arc):
                victims[i] = (_X1208(victims, i), rows)
        else:
            held.add(digest)
            ctx._last_copies += last * st.st_size
    return (victims, unknown)
def _finish_backup(ctx, backup, lease, created_identity):
    if lease is None:
        return
    if (current := require_desktop_lease("backup_completion")) is None or any((vne(current, k, lease[k]) for k in _QT64)):
        raise RuntimeError("Desktop lease changed while creating a backup")
    completed = backup_completion_identity(backup)
    if any((vne(completed, k, v) for k, v in created_identity.items())):
        raise RuntimeError(f'Backup identity changed after creation: {backup}')
    if not _X4746(ctx):
        ctx._backup_completions = {}
    ctx._backup_completions[backup.name] = _X1209(completed, *_X4889(lease), sha256(Path(__file__)))
def _tree_hashes(root):
    items = sorted((r, e.path) for r, e in _X1210(root))
    return dict(zip((r for r, _ in items), _sha256_many(p for _, p in items)))
def snapshot(ctx, mods=(), game_files=(), mod_files=(), include_profile=True):
    lease = require_desktop_lease('snapshot_start')
    (target := bk_p(ctx, 'snapshot-{}-{}'.format((stamp := now()), _X1211().hex()))).mkdir(parents=True, exist_ok=False)
    created_identity = backup_directory_identity(target) if lease is not None else None
    roots = mkd('profile ini game mods states', _X4073(ctx), str(ctx.ini), text_of(ctx.game), str(_mod(ctx)), str(_X193(ctx)))
    records = []
    if include_profile and (mod_list := _X9(ctx)) and (mod_list.resolve() != (ROOT / 'config/modlist-catalog.json').resolve()):
        roots['catalogue'] = str(mod_list.parent)

    def take(kind, rel):
        rec = mkd('root rel exists directory', kind, sl(rel), exi((path := Path(roots[kind], rel))), isd(path))
        payload = _X194(target, _X1213(records))
        if isf(path):
            payload.parent.mkdir(exist_ok=True)
            _X923(path, payload)
            rec['sha256'] = sha256(payload)
        elif isd(path):
            rec['files'] = _tree_hashes(Path(_X1214(path, payload)))
        ap(records, rec)
    if include_profile:
        take('profile', ctx.profile)
    if 'catalogue' in roots:
        take('catalogue', mod_list.name)
    for name in sorted({'Skyrim.ini', 'SkyrimPrefs.ini'} | smap(_X1180(), _X195(ctx.ini))):
        take('ini', name)
    for name in suniq(game_files):
        take('game', name)
    for name in suniq(mods):
        take('mods', simple_name(name))
        take('states', _state_path(ctx, name).name)
    root = _mod(ctx).resolve()
    for item in suniq(map(Path, mod_files)):
        _req((file := item.resolve()).is_relative_to(root), 'snapshot mod_files must be under MO2 mods')
        rel = relp(file, root)
        if nany((rel == n or rel.startswith(simple_name(n) + '/') for n in mods)):
            take('mods', rel)
    write_json(target / 'manifest.json', _X1215('schema created roots records', stamp, roots, records))
    _finish_backup(ctx, target, lease, created_identity)
    return _log_ret('[snapshot] {} ({} paths)'.format(target, len(records)), target)
def _carry_saves(source, target, newer=False):
    groups = {}
    for rel, e in _X1210(source / "saves"):
        push(groups, _X4074(rel) if _suf(Path(rel)) in _QT63 else rel.casefold(), (rel, e))
    for items in groups.values():
        p_dst = _X196(target, (primary := nx((((r, e) for r, e in items if _X2126(r))), items[0]))[0])
        if newer and exi(p_dst) and (fmns(p_dst) >= _X1218(primary).st_mtime_ns):
            continue
        for rel, e in items:
            st = stat_ns(e)
            arb_p((q := _X196(target, rel)), rbytes(e.path))
            try:
                _X1219(q, ns=_X4916()(st))
            except OSError:
                pass
_ARCHIVE_SHA_MEMO = StatMemo(4096, copy_on_return=False)
SWAP_JOURNAL_NAME = ".modops-swap-journal.json"
def _discard_path(path):
    if isd(path): _rmtree(path)
    elif exi(path):
        _chmod(path, 0o700)
        path.unlink()
def _undo_swap(dest, old, saves):
    if exi(old):
        if saves and exi(dest): _carry_saves(dest, old, newer=True)
        if exi(dest): _discard_path(dest)
        _retry_locked(lambda: _X914(old, dest))
    elif exi(dest): _discard_path(dest)
def recover_swap_journal(journal_path):
    if nisf((journal_path := Path(journal_path))):
        return False
    if _X1220((data := _json_dict(journal_path))) or nlist((entries := _X197(data))):
        unlink_ok(journal_path)
        return False
    committed = _X1221(data)
    leftover = False
    for row in reversed(entries):
        dest = _X1222(row)
        new = _X1223(row)
        old_tmp = _X198(old := _X1224(row))
        saves = _X1225(row)
        if committed:
            if saves and exi(old) and exi(dest):
                _carry_saves(old, dest, newer=True)
            for q in (old, old_tmp, new):
                try:
                    _discard_path(q)
                except PermissionError:
                    pass
                leftover |= exi(q)
            continue
        if exi(old) or (_X1226(row) and exi(dest)):
            _undo_swap(dest, old, saves)
        _discard_path(old_tmp)
        _discard_path(new)
    leftover or unlink_ok(journal_path)
    return True
def recover_interrupted_profile(profile):
    recover_swap_journal(_X1227(profile.parent) / SWAP_JOURNAL_NAME)
    if not _plain_dir((old := _X1228(profile))):
        return False
    if exi(profile):
        _carry_saves(old, profile, newer=True)
        try:
            isf(profile / "modlist.txt") and _rmtree(old)
        except PermissionError:
            pass
    else:
        _retry_locked(lambda: _X914(old, profile))
    return True
def _restore_in_place(source, target):
    failed = []
    for rel, p in (wanted := {cf(r): (r, p_ent(e)) for r, e in _X1210(source)}).values():
        dest = target / rel
        try:
            mkdirp(dest)
            (isf(dest) and sha256(dest) == sha256(p)) or _put_file(p, dest)
        except OSError:
            ap(failed, str(dest))
    for rel, e in _X1210(target):
        if cfnin(rel, wanted):
            try:
                _retry_locked(lambda p=e.path: _X1229(p))
            except OSError:
                ap(failed, e.path)
    return failed
def restore(snapshot_dir, keep=None, *, catalogue=False):
    if catalogue:
        _ban(skyrim_running() or modops_worldqa.mo2_running(), 'restore: Skyrim or Mod Organizer 2 is running')
    _req(_X1230((manifest := load_json(snapshot_dir / 'manifest.json'))), 'not a minimal snapshot')
    items = []
    recover_swap_journal((journal_path := ((_X199(roots).parent if 'states' in (roots := manifest['roots']) else Path(snapshot_dir)) / SWAP_JOURNAL_NAME)))
    for i, rec in enumerate(manifest['records']):
        _req(_X200(rec, _QT62), 'unknown snapshot root')
        dest = safe_target(vp(roots, rec['root']), rec['rel'])
        payload = _X194(snapshot_dir, str(i))
        if rec['exists']:
            _req(exi(payload), 'snapshot payload %s missing' % i)
            if _X201(rec):
                check_hash(payload, rec['sha256'])
            else:
                _req(isd(payload) and _X202(rec, _tree_hashes(payload)),
                    'snapshot payload {} ({}): SHA256 mismatch or no recorded file hashes; nothing restored'.format(i, rec['rel']))
        ap(items, rec, dest, payload)
    items = [i for i in items if (catalogue or _X1231(i[0])) and (keep is None or not keep(*i))]
    held_ops = [(_X199(roots).parent, load_json(dest), load_json(payload)) for rec, dest, payload in items if _X1232(rec)
        and rec['exists'] and isf(dest)]

    def _drop_ok(p, err=OSError):
        try:
            _discard_path(p)
        except err:
            pass
    staged = []
    cur_new = None
    try:
        for rec, dest, payload in items:
            copy, (new, old) = (shutil.copytree if rec['directory'] else shutil.copy2, (sfx_p(dest, s) for s in _QT61))
            if (saves := (_X1233(rec) and rec['directory'] and rec['exists'])):
                recover_interrupted_profile(dest)
            (_discard_path(new), _discard_path(old))
            cur_new = new
            if rec['exists']:
                (mkdirp(dest), copy(payload, new))
            if saves:
                _carry_saves(dest, new)
            ap(staged, rec, dest, payload, new, old, saves, exi(dest), copy)
            cur_new = None
    except BaseException:
        if cur_new is not None:
            _drop_ok(cur_new)
        for s in staged:
            _drop_ok(s[3])
        raise
    staged.sort(key=_X1235)
    j_entries = [mkd('root dest new old exists directory saves had_dest', r['root'], str(d), str(nw), str(ol), _X1236(r), _X1237(r), sv,
        hd) for r, d, _, nw, ol, sv, hd, _ in staged]

    def write_j(ph):
        return staged and write_json(journal_path, _X1238('schema snapshot phase entries', str(snapshot_dir), ph, j_entries),
            durable=True)
    write_j('swapping')
    swapped = []
    in_place_failed = []
    aborted = None
    for rec, dest, payload, new, old, saves, _hd, copy in staged:
        moved_old = copied_old = wrote_dest = False
        try:
            if exi(dest):
                if _X201(rec) and nisd(dest):
                    _chmod(dest, 448)
                if _X201(rec) and rec['exists'] and isf(dest):
                    old_tmp = _X198(old)
                    try:
                        _X923(dest, old_tmp)
                        _X914(old_tmp, old)
                    except BaseException:
                        unlink_ok(old_tmp)
                        raise
                    copied_old = True
                else:
                    try:
                        _retry_locked(lambda: _X914(dest, old))
                        moved_old = True
                    except OSError as exc:
                        if not (saves and _is_lock_error(exc)):
                            raise
                        in_place_failed += _restore_in_place(new, dest)
                        _discard_path(new)
                        continue
            if rec['exists']:
                try:
                    _retry_locked(lambda: _X914(new, dest))
                except OSError as exc:
                    if moved_old or _is_lock_error(exc):
                        raise
                    wrote_dest = True
                    copy(payload, dest)
            ap(swapped, dest, old, saves)
        except OSError as exc:
            rb_ok = True
            if moved_old or wrote_dest or (not _hd and exi(dest)):
                try:
                    _undo_swap(dest, old, saves)
                except OSError:
                    rb_ok = False
            elif copied_old and exi(old):
                _drop_ok(old)
            for d2, o2, s2 in reversed(swapped):
                try:
                    _undo_swap(d2, o2, s2)
                except OSError:
                    rb_ok = False
            for s in staged:
                _drop_ok(s[3])
            if rb_ok:
                unlink_ok(journal_path)
            if not _is_lock_error(exc):
                raise
            aborted = '{}: {}'.format(dest, ename(exc))
            break

    def _lock_err(n, d):
        return _req(False, 'restore left {} locked path(s) unchanged; close the program that holds them and restore again: {}'.format(n, d))
    if aborted is not None:
        _lock_err(1, aborted)
    write_j('committed')
    for op in held_ops:
        hold_versions(*op)
    leftover = False
    for rec, dest, _, new, old, _, _, _ in staged:
        for q in (new, old):
            _drop_ok(q, PermissionError)
            leftover |= exi(q)
        if _X200(rec, _QT60) and _X201(rec):
            for sfx in (modops_worldqa.BACKUP_SUFFIX, modops_worldqa.ABSENT_SUFFIX, modops_worldqa.BACKUP_SUFFIX + '.tmp'):
                _X1239(f'{dest}{sfx}')
    leftover or unlink_ok(journal_path)
    if in_place_failed:
        _lock_err(len(in_place_failed), jc(in_place_failed[:5]))
    return safe_go_failure_notice('[restore] {} paths from {}'.format(len(items), snapshot_dir), len(items))
def _row_version(row): return lmap(row.get, _QT59)
def hold_versions(folder, undone, kept):
    old = {e['name']: _row_version(e) for e in kept['entries']}
    write_json(path := folder / "held-versions.json",
            {**_json_dict(path), **{e['name']: v for e in undone['entries'] if gne(old, e['name'], v := _row_version(e))}})
def is_held(ctx, row): return geq(_json_dict(_X1240(ctx)), row['name'], _row_version(row))
def restore_last_good(ctx):
    _ban(skyrim_running() or modops_worldqa.mo2_running(), "restore: Skyrim or Mod Organizer 2 is running")
    since = modops_vfs_engine.snapshots_since_good(ctx)
    def keep(rec, *_): return _X1241(rec) or _X200(rec, _QT918) and _X203(rec) and "/" not in rec["rel"] and _X204(rec["rel"])  # a new mod stays, switched off: its archive is gone
    for snap in reversed(since): restore(snap, keep, catalogue=_X149(since, snap))
    return since
def backup_saves(ctx):
    lease = require_desktop_lease('save_backup_start')
    (backup := bk_p(ctx, 'saves-{}-{}'.format(now(), os.urandom(3).hex()))).mkdir(parents=True, exist_ok=False)
    created_identity = backup_directory_identity(backup) if lease is not None else None
    sources = (_X1242(ctx), _X1243(ctx))
    try:
        for label, folder in zip(_QT144, sources):
            if isd(folder):
                _X1214(folder, backup / label)
        count = len((files := _tree_hashes(backup)))
    except BaseException:
        _rmtree(backup)
        raise
    write_json(backup / 'manifest.json', _X1244('schema count files sources', count, files,
        [str(p) for p in sources if p.is_dir()]))
    _finish_backup(ctx, backup, lease, created_identity)
    return _log_ret('[saves] backed up {} files to {}'.format(count, backup), backup)
class WerCloneObserved(ModopsError):
    def __init__(self, records):
        self.records = list(records)
        super().__init__("WER dump clone of the game observed (game crashed): " + _jdumps(self.records, ensure_ascii=True, default=str))
def _cim_timestamp(value):
    if is_num(value) and nis(value, bool): return float(value)
    if ntext(value): return
    if m := _QR145.fullmatch(value.strip()): return _X91(m) / 1000.0
    with _sup(ValueError, OSError, OverflowError): return _dt_cls.fromisoformat(_X4626(value)).timestamp()
    return
class GameLaunchBudget:
    def __init__(self):
        self.launch_attempts = 0
        self.game_pids = set()
        self._live_clones = set()
        self.backup, self.details_fn, self.wer_clones, self.retry = (None, None, [], None)
    def _wer_clone_records(self, fresh):
        try:
            if (fn := self.details_fn) is None: from modops_stability import skyrim_process_details as fn
            rows = fn(set(fresh) | set(self.game_pids))
        except Exception: return
        found = {r["ProcessId"]: r for r in (rows if is_seq(rows) else []) if is_dict(r) and _X1245(r)}
        records = []
        for pid in sorted(fresh):
            if ((row := found.get(pid)) is None or "detail" in row or _X1247(row) or _X1248(row,
                    self.game_pids) or _X1249(row) or _X1250(row)): return
            born = _cim_timestamp(_X206(row))
            parent_born = _cim_timestamp(_X1251(found, row["ParentProcessId"]))
            if born is not None and parent_born is not None and born <= parent_born: return
            _X1252(records, pid, row["ParentProcessId"], _X206(row))
        return records
    def allow_retry(self, reason, stall=None):
        _req(self.launch_attempts == 1 and self.retry is None and _X4747(self) and _X4748(self), "launch retry refused")
        self.retry = {"reason": reason, "stall": stall, "first_pids": sorted(self.game_pids)}
        self.game_pids = set()
    def claim(self):
        _req(_X4749(self) or (self.retry is not None and self.launch_attempts == 1), "single-launch budget exhausted: second SKSE launch refused")
        _req(self.backup is not None and isf(_X207(self)), "single-launch backup receipt missing before SKSE launch")
        self.launch_attempts += 1
    def observe(self, pids):
        _req(all(is_int(pid) and pid > 0 for pid in pids), "invalid Skyrim PID in single-launch receipt")
        self._live_clones &= (seen := set(pids))
        _h0 = self.game_pids
        if (fresh := seen - _h0 - self._live_clones) and _h0 and (clones := self._wer_clone_records(fresh)) is not None:
            self.wer_clones.extend(clones)
            self._live_clones |= _X1253(clones)
            fresh = set()
        _h0.update(fresh)
        if _X145(_h0):
            try:
                from modops_stability import skyrim_process_details
                detail = " details=" + _jdumps(skyrim_process_details(_h0), ensure_ascii=True, default=str)
            except Exception as exc: detail = ' details=UNAVAILABLE(%s)' % ename(exc)
            raise ModopsError(f"single-launch budget violated: multiple Skyrim PIDs {sorted(_h0)}{detail}")
        _req(_X4750(self) or self.launch_attempts, "Skyrim observed without SKSE launch authorization")
        if self._live_clones: raise WerCloneObserved(_X1254(self.wer_clones, self._live_clones))
    def record(self): return {"launch_attempts": self.launch_attempts, "game_pids": sorted(self.game_pids), "wer_clones": list(self.wer_clones), **({"retry": self.retry} if self.retry else {})}
def game_save_backup(ctx):
    if (budget := _X208(ctx)) is None: return backup_saves(ctx)
    if budget.backup is None:
        _req(isf((path := Path(backup_saves(ctx))) / "manifest.json"), "game backup manifest missing; refusing SKSE launch")
        budget.backup = path
    return budget.backup
def game_launch_claim(ctx):
    try: modops_hostlock.handoff_gpu_to_skyrim(11434)
    except (modops_hostlock.ModelGuardError, OSError, ValueError) as exc: pfm('[hostlock] Ollama handoff: {}', exc, flush=True)
    try: modops_hostlock.guard_game_launch()
    except modops_hostlock.HostLockError as exc: raise ModopsError(str(exc)) from None
    if (budget := _X208(ctx)) is not None: budget.claim()
    if _X4751(ctx): modops_mcm.note_menus(ctx)
def game_pid_observed(ctx, pids):
    if (budget := _X208(ctx)) is not None: budget.observe(pids)
def check_skse_sources(ctx):
    if not (archive := env("MODOPS_SKSE_ARCHIVE")): return []
    _req(isf(p := Path(archive)), "MODOPS_SKSE_ARCHIVE not found")
    check_hash(p, _X209(_env))
    return _X4546()
def _root_copy(src, dst):
    if isf(dst) and fsz(dst) == fsz(src) and sha256(dst) == sha256(src): return False
    atomic_replace_bytes(dst, src.read_bytes(), durable=True)  # INV2: a killed copy never leaves a truncated DLL behind
    return True
def ensure_skse(ctx):
    if not (archive := env("MODOPS_SKSE_ARCHIVE")) and all((isf((p := gm(ctx, n))) and fsz(p) for n in _QT58)):
        return False
    _req(archive, "SKSE is missing. Download the official SKSE archive, set MODOPS_SKSE_ARCHIVE and MODOPS_SKSE_SHA256")
    check_hash((source := Path(archive)), _X209(_env))
    with staging_dir(ctx.game, ".modops-skse-") as base:
        extract(source, base, ctx.seven_zip)
        _req((loader := nx(_X1255(base))), "SKSE archive has no skse64_loader.exe")
        _req((dlls := _X1256(loader.parent)), "SKSE archive missing its loader DLL")
        changed = sum((_root_copy(sf, gm(ctx, sf.name)) for sf in [loader, *dlls]))
        if isd((scripts := (loader.parent / "Data/Scripts"))):
            mod = _X1257(ctx)
            for script in _X210(scripts):
                mkdirp((dest := _X211(mod, script.relative_to(scripts))))
                changed += _root_copy(script, dest)
    return _log_ret("[skse] official loader and scripts copied (snapshot covers root replacements)", True) if changed else False
def sort_mods(entries, mo2_dir=None):
    by_name = _X177(ents := _X4539(entries))
    mods = sk((rank := {e['name']: (0 if _X1258(e, _X212(e['name'])) else 1, quality_vfs_rank(e['name'], e, _entry_mod_dir(mo2_dir,
        e) if mo2_dir else None), e['priority'] if _X1259(e) else _X4547(), cfn(e), e['name']) for e in ents}), rank.get)
    selected = cfm(mods)

    def vals(e, k):
        return [e.get(k)] if gt_s(e, k) else gseq(e, k)

    def deps(keys, before):
        out = {n: [] for n in mods}
        for e in ents:
            n = e['name']
            vext(out, n, (selected[k] for key in keys for d in vals(e, key) if (k := cf(d)) in selected and vne(selected, k, n)))
            for b in vals(e, 'before') if before else ():
                if (k := cf(b)) in selected and vne(selected, k, n):
                    vapp(out, selected[k], n)
        return {n: sk(set(v), rank.get) for n, v in out.items()}
    mast = deps(('mast',), False)
    disk_mast = {n: [] for n in mods}
    if mo2_dir and isd(_X213(mo2_dir)):
        p_win = {}
        for n in reversed(mods):
            if nisd((d := _entry_mod_dir(mo2_dir, by_name[n]))):
                continue
            with _sup(OSError), _X1105(d) as it:
                for fe in it:
                    if isf(fe) and _X30(_op_ext(fe.name)) in _PLUGIN_EXTS:
                        p_win[ncf(fe)] = (n, p_ent(fe))
        p_deps = {pk: [mk for m in plugin_masters(fp) if (mk := cf(m)) in p_win and mk != pk] for pk, (_, fp) in p_win.items()}
        p_st = {}
        for pk in p_deps:
            if pk in p_st:
                continue
            stk = [(pk, 0)]
            while stk:
                u, st = stk.pop()
                if st:
                    p_st[u] = 2
                elif _X1260(p_st, u):
                    raise ModopsError(f'MAST dependency cycle: {u}')
                elif u not in p_st:
                    p_st[u] = 1
                    _X1261(stk, u)
                    stk.extend(((v, 0) for v in gt(p_deps, u)))
        for pk, (n, _) in p_win.items():
            for mk in p_deps[pk]:
                if (ow := _X1208(p_win, mk)) != n and ow not in mast[n] and (ow not in disk_mast[n]):
                    vapp(disk_mast, n, ow)
        disk_mast = {n: sk(set(v), rank.get) for n, v in disk_mast.items()}

    def order(d):
        return sort_mod_priority(mods, d, [], sealed_rules=[], name_key=str.casefold, rank=rank)
    try:
        order(mast)
    except ValueError as exc:
        raise ModopsError(f'MAST dependency cycle: {exc}') from exc
    hard_extra = deps(_QT56, False)
    soft = deps(('after',), True)
    try:
        return order({n: _ul([*mast[n], *disk_mast[n], *hard_extra[n], *soft[n]]) for n in mods})
    except ValueError:
        pass
    kept = {n: vlist(mast, n) for n in mods}

    def needs(a, b):
        seen = {a}
        todo = [a]
        while todo:
            if (x := todo.pop()) == b:
                return True
            todo.extend((y for y in kept[x] if y not in seen and (not seen.add(y))))
        return False
    for pool in (disk_mast, hard_extra, soft):
        for n in mods:
            for p in pool[n]:
                if p not in kept[n] and (not needs(p, n)):
                    vapp(kept, n, p)
    return order(kept)
def plugin_masters(path):
    try:
        return _X214(_vfs_tes4(path))
    except _E_OVS:
        return []
def observed_plugins(ctx, entries):
    results = {}
    for rank, e in enumerate(entries):
        if isd((d := _mod(ctx, e['name']))):
            for p in (p for p in d.iterdir() if isf(p) and extl_in(p, _PLUGIN_EXTS)):
                results[_low(p)] = (p.name, p, rank)
    if ctx.game and isd((data := _X215(ctx))):
        for p in (p for p in _X1262(data) if extl_in(p, _PLUGIN_EXTS)):
            results.setdefault(_low(p), (p.name, p, -1))
    return results
def sort_plugins(ctx, entries, mod_order=None, previous=None):
    by_name = by_cfn(entries)
    present = smap(cf, (selected := [_X1263(by_name, cf(n)) for n in mod_order or () if cfin(n, by_name)]))
    low_first = [cv(by_name, n) for n in reversed(selected + cf_excl(sort_mods(entries, ctx.mo2), present))]
    priority = {e['name']: i for i, e in enumerate(low_first)}
    rows = observed_plugins(ctx, low_first)
    masters = {k: [cf(m) for m in plugin_masters(f) if cfin(m, rows)] for k, (_, f, _) in rows.items()}
    previous_pos = {}
    for name in previous or ():
        previous_pos.setdefault(cf(name), len(previous_pos))
    imp = {cf(n): i for i, n in enumerate(implicit_game_plugins(ctx))}
    dis = {cf(p) for e in entries for p in _X216(e)}
    hoisted = hoisted_plugins([n for k, (n, _, _) in rows.items() if k not in dis], {k: {'path': f} for k, (_, f, _) in rows.items() if k not in dis},
    (master_flags := {}))
    rank = {k: (0 if k in imp else 1 if k in hoisted or is_master_plugin(name, file, master_flags) else 2, imp[k] if k in imp else previous_pos.get(k,
    len(previous_pos)), priority.get(_X1263(low_first, idx), idx) if idx >= 0 else -1, name.casefold()) for k, (name, file, idx) in rows.items()}
    try:
        return [_X1208(rows, k) for k in sort_plugin_order(list(rows), masters, rank=rank)]
    except ValueError as exc:
        raise ModopsError(f'plugin master sort failed: {exc}') from exc
def implicit_game_plugins(ctx):
    names = list(BASE_MASTERS)
    if _X4752(ctx) or nisd(data := _X215(ctx)) or nisf(ccc := _X49(ctx)): return names
    installed = {_low(p): p.name for p in data.iterdir() if isf(p) and _suf(p) in _PLUGIN_EXTS}
    seen = smap(cf, names)
    for line in _X217(ccc).splitlines():
        name = line.strip()
        key = _scf(line)
        if name and nsw(name, _QT146) and key in installed and key not in seen:
            ap(names, installed[key])
            seen.add(key)
    return names
def _generated_mods(ctx):
    with _sup(OSError, ValueError, AttributeError,
            TypeError): return _X1264(_X218(load_json(ctx.catalogue)))
    return []
def hide_stale_generator_copies(ctx):
    if _dry(ctx):
        return []
    mods_dir = _mod(ctx)
    keys = smap(cf, (enabled := conflicts.ordered_mods(ctx.profile_dir)))
    owners = {k: v for k, v in conflicts.generator_owners(mods_dir, generated=_generated_mods(ctx)).items() if any_cfin(v, keys)}
    if not (targets := [(mod, child) for mod in enabled if (f := (mods_dir / mod)).is_dir() for child in sdir(f) if child.is_file() and _X1265(child.suffix) and cfin(child.name, owners) and conflicts.is_foreign_generator_output(child.name, mod, owners)]):
        return []
    snapshot(ctx, mod_files=_X3132(targets))
    rows = []
    for mod, child in targets:
        _X914(child, _X219(child))
        _X1266(rows, mod, child.name, (ow := sorted(owners[_low(child)])))
        pfm('[generators] hid stale {} in {} (owner: {})', child.name, mod, jc(ow))
    _wpf(ctx, 'modops-generator-hidden.json', {'schema': 'modops.generator-hidden.v1', 'hidden': rows})
    return rows
def hide_dead_rule_files(ctx):
    if _dry(ctx):
        return []
    known = _X1267(read_json_or((receipt := _X4075(ctx)), {}))
    hide, back = _X1268().dead_rule_files(ctx.mo2, ctx.profile_dir, known)
    if not (hide or back):
        return []

    def away(p):
        return _X219(p)
    snapshot(ctx, mod_files=[*hide, *filter(isf, map(away, [*hide, *back]))])
    write_json(receipt, {'schema': 'modops.dead-rules.v1', 'hidden': sorted({*known, *map(str, hide)} - smap(str, back))})
    for path in hide:
        _X914(path, away(path))
        pfm('[rules] hid {} in {}: no rule names an existing form', path.name, path.parent.name)
    for path in back:
        _X914(away(path), path)
        pfm('[rules] {} in {} is back', path.name, path.parent.name)
    return hide
def hide_excluded_local_files(ctx, entries):
    if _dry(ctx): return []
    targets = []
    for entry in (e for e in entries if is_dict(e) and _X174(e) and _X113(e) and _X46(e) is not False):
        folder = _mod(ctx, entry['name'])
        for rel in normalized_exclusions(entry):
            if isf(path := folder.joinpath(*sp_s(rel))) and nsym(path):
                if isf(old := _X219(path)):
                    pfm('[exclude] {} in {}: .mohidden already exists; snapshotted, then replaced', path.name, entry['name'])
                    ap(targets, old)
                ap(targets, path)
    if not targets: return []
    snapshot(ctx, mod_files=targets)
    for path in (hidden := [p for p in targets if _suf(p) != ".mohidden"]):
        _X914(path, _X219(path))
        pfm('[exclude] hid {} in {}', path.name, path.relative_to(_mod(ctx)).parts[0])
    return lmap(str, hidden)
def require_generator_ownership(ctx):
    write_json(_X1269(ctx), {"schema": "modops.generator-ownership.v1", "problems": (problems := conflicts.generator_ownership_problems(ctx.mo2, conflicts.ordered_mods(ctx.profile_dir), generated=_generated_mods(ctx)))})
    _ban(problems, 'generator output ownership violated: {}{}'.format(_X1126(problems[:8]), (' (+%s more)' % (len(problems) - 8)) if _X220(problems) else ""))
def require_valid_load_order(ctx):
    _wpf(ctx, "modops-load-order.json", {"schema": "modops.load-order.v1", "valid": not (problems := conflicts.load_order_problems(ctx.profile_dir,
        conflicts.plugin_paths(ctx.mo2, ctx.game, conflicts.ordered_mods(ctx.profile_dir)), implicit_game_plugins(ctx))), "problems": problems})
    _ban(problems, "invalid load order (%s problem(s)): " % len(problems) + _X1126(problems[:6]) + (" ..." if _X1270(problems) else ""))
def _is_fill_esp(p):
    return isf(p) and _suf(p) in _PLUGIN_EXTS and ((lp := _low(p)) == cf(tr.FILL_NAME) or lp.startswith(tr._FILL_PREFIX))
def _prune_orphan_cht_fills(ctx):
    if nisf((pfile := _X1271(ctx))) or nisd((fdir := _mod(ctx, tr.FILL_MOD))): return []
    active = cfs(active_plugins_list(ctx.profile_dir)) | cfs(implicit_game_plugins(ctx))
    visible = conflicts.plugin_paths(ctx.mo2, ctx.game, conflicts.ordered_mods(ctx.profile_dir))
    if not (orphans := [p for p in _X229(fdir) if _is_fill_esp(p) and any((cfnin(m, active) or cfnin(m, visible) for m in plugin_masters(p)))]): return []
    okeys = smap(_low, orphans)
    if not _dry(ctx):
        for q in (pfile, *([lo_p] if isf((lo_p := _X1272(ctx))) else [])):
            lines = _lines(q)
            if (nl := [l for l in lines if _scf(_X24(l)) not in okeys]) != lines: write_text(q, jnl(nl))
        for p in orphans: unlink_ok(p)
        if (rec := _owned_receipt(fdir, CHT_FILL_RECEIPT, 'modops.cht-fill-receipt.v1', tr.FILL_MOD)) and (rem := {k: v for k, v in _X1273(rec).items() if cfnin(k, okeys)}) != _X1273(rec):
            _X1274(rec, rem, cf_excl(_X101(rec), okeys))
            write_json(fdir / CHT_FILL_RECEIPT, rec)
    return names(orphans)
def repair_active_masters(ctx):
    if nisf((path := _X1271(ctx))):
        return []
    lines = _lines(path)
    visible = plugin_paths(ctx.mo2, ctx.game, ordered_mods(ctx.profile_dir))
    imp_list = implicit_game_plugins(ctx)
    protected = cfs(BASE_MASTERS)
    listed = {_scf(_X24(l)) for l in lines if _is_row(l)}
    implicit = cfs(imp_list) & visible.keys()
    deactivated = []
    while True:
        eff = conflicts.effective_load_order((active_lines := [l[1:].strip() for l in lines if _X23(l) and l[1:].strip()]), visible,
    implicit=imp_list)
        positions = {n.casefold(): i for i, n in enumerate(eff)}
        active = cfs(active_lines) | implicit
        found = []
        for idx, line in enumerate(lines):
            if _X221(line) or (key := (name := line[1:].strip()).casefold()) in protected:
                continue
            bad = [] if (item := visible.get(key)) else ['plugin not visible']
            for master in plugin_masters(item['path']) if item else ():
                (ap(bad, master + ' (missing)') if (ref := master.casefold()) not in visible else
                    ap(bad, master + ' (inactive)') if ref not in active else
                    ap(bad, master + ' (loads after)') if ref not in implicit and positions.get(ref, len(eff)) >= positions.get(key, len(eff)) else
                    None)
            if bad:
                ap(found, idx, name, bad)
        if not found:
            break
        for idx, name, bad in found:
            lines[idx] = lines[idx][1:]
            _X1275(deactivated, name, bad)
    if deactivated:
        write_text(path, jnl(lines))
        print('[masters] deactivated %s plugins with missing masters: ' % len(deactivated) + jc(_X222(deactivated)))
        _prune_orphan_cht_fills(ctx)
    if (lost := _X1276(ctx)) is None:
        lost = ctx._missing_master_plugins = {}
    for item in (item for item in deactivated if amap(_X1277, item['masters'])):
        lost[_X223(item)] = item['plugin']
    final_active = {_scf(l[1:]) for l in lines if _X23(l)}
    _wpf(ctx, 'modops-masters.json', {'schema': 'modops.masters.v1', 'deactivated': deactivated, 'missing_masters': [{'plugin': name, 'missing': absent}
    for key, name in sitems(lost) if key not in final_active and key in listed and ((item := visible.get(key)) is
    not None) and (absent := cf_excl(plugin_masters(item['path']), visible))]})
    return deactivated
def _separator_managed(folder):
    return False if not (_X1278(folder.name)
        and _plain_dir(folder)) else nsym((marker := (folder / '.modops-separator'))) and marker.is_file() and all((c.name in {'.modops-separator',
        'meta.ini'} and (not _is_link(c)) and c.is_file() for c in folder.iterdir()))
def _configured_grass_output(ctx): return gen["output_mod"] if is_dict(gen := _X224(load_json(cat)) if (cat := _X9(ctx)) and isf(cat) else {}) and _X1279(gen) else None
def _separator_inputs(ctx, entries):
    (prospective := by_cfn(entries)).setdefault("skse scripts", {"name": "SKSE Scripts"})
    if grass := _configured_grass_output(ctx): prospective.setdefault(grass.casefold(), {"name": grass, "kind": "generated"})
    if (cat := _X9(ctx)) and isf(cat):
        for rule in _X225(load_json(cat)):
            if is_dict(rule) and is_dict(patch := rule.get("patch", _X226(rule))) and _X227(patch):
                (row := dict(patch)).setdefault("kind", _X226(row))
                prospective.setdefault(cfn(row), row)
    return prospective
def _separator_folder(ctx, place, taken, turn=1):
    while cfin((folder := mp(ctx, modops_sort.label(place, (lang := _X7(ctx))) + (_X1280(modops_sort.LABELS,
        lang).format("" if turn == 2 else f' {turn - 1}') if turn > 1 else "") + "_separator")).name, taken) or (_X1281(folder)
        and (not _separator_managed(folder))):
        turn += 1
    if nexi(folder):
        folder.mkdir()
        if (created := _X1282(ctx)) is not None:
            created.add(folder)
        try:
            write_text(folder / ".modops-separator", "Skyrim-ModOps separator\n")
        except BaseException:
            _X1283(folder)
            raise
    if nexi(folder / "meta.ini"):
        write_text(folder / "meta.ini", f"[General]\ncategory=0\ncolor=@Variant(\\0\\0\\0\\x43\\x1{j0(("\\x{}\\x{}".format(c,
            c) for c in _QR148.findall("ff" + _X1284(modops_sort.LABELS["themes"], place[0]))))}\\0\\0)\n")
    return (folder, turn)
@functools.lru_cache(1)
def _write_profile_src():
    return _QR149.search(_X1285(__file__))[0]
_CHT_FOLDER_CACHE = {}
_CHT_FOLDER_LOCK = _Lock()
register_cache(_CHT_FOLDER_CACHE.clear)
def _scan_cht_folder(item):
    n, folder, want_tops = item
    stale, tops = [], []
    try:
        fm = _X1286(folder).st_mtime_ns
        with _X1105(folder) as it: ents = [(e, stat_ns(e)) for e in sk(it, _X1180())]
        sub_rows = tuple((f"{e.name}/{rel}", s.st_size, s.st_mtime_ns) for e, _ in ents if isd_ns(e) and _low(e) in _QT55
                         for rel, s in sk(((r, stat_ns(se)) for r, se in _X1210(e.path)), _X1037()))
    except OSError: return stale, tops
    sig = (str(folder), want_tops, fm, tuple((e.name, s.st_size, s.st_mtime_ns) for e, s in ents), sub_rows)
    with _CHT_FOLDER_LOCK:
        if (hit := _CHT_FOLDER_CACHE.get(sig)) is not None:
            return [(n, *r) for r in hit[0]], [(n, *r) for r in hit[1]]
    for e, st in ents:
        row = (e.name, st.st_size, st.st_mtime_ns)
        if want_tops: tops.append(row)
        if isf_ns(e) and _low(e).endswith(_PLUGIN_EXTS): stale.append(row)
    stale.extend(sub_rows)
    with _CHT_FOLDER_LOCK:
        if _X1288(_CHT_FOLDER_CACHE): _CHT_FOLDER_CACHE.clear()
        _CHT_FOLDER_CACHE[sig] = (tuple(stale), tuple(tops))
    return [(n, *r) for r in stale], [(n, *r) for r in tops]
def _cht_stale_key(ctx, available, disabled, entries, owned=()):
    items = [(n, _mod(ctx, n), True) for n in available] + [("", _X132(ctx), False)] + ([("(game)", _X215(ctx), False)] if ctx.game else [])
    rows = [list(available), sorted(disabled), sorted(_X228(e) for e in entries if entry_category(e) == "Translation"), list(owned)]
    tops = []
    for sr, tr_ in pmap(_scan_cht_folder, items):
        rows.extend(sr)
        tops.extend(tr_)
    ctx._cht_last_tops = tops
    return sha256_json(rows)
def _cht_disk_key(ctx, key, available, entries):  # across runs also: the code that ranks, entry rules, the old winners, each mod's top level
    if (tops := _X1289(ctx)) is None:
        tops = [(n, p.name, (st := p.stat()).st_size, st.st_mtime_ns) for n in available for p in _X1290(_mod(ctx, n))]
    ctx._cht_last_tops = None
    return sha256_json([key, tops, entries, ordered_mods(ctx.profile_dir), modops_rules.code_files(_X1291(modops_rules.RULES)),
            _write_profile_src()])
def write_profile(ctx, entries, *, keep_plugin_order=None):
    if keep_plugin_order is None: keep_plugin_order = _X4076(ctx)
    import modops_catalog, modops_repair
    _autogen = autogen
    _ff = faceforward
    from modops_sort import category_counts, cht_new_unsafe_winners, cht_safe_priority, group_mods, label_mods, pgpatcher_priority, repair_lowest_priority, theme, vfs_ui_map_guard
    old_rows = read_modlist_lines(ctx.profile_dir)
    def old_row_for(k): return nx((l for l in old_rows if _scf(l[1:]) == k.casefold()))
    orig_keys = smap(cfn, entries)
    lod_extra = [n for n in _autogen.lod_chain_state(ctx)["present"]
                 if cfnin(n, orig_keys)
                 and (_X1293(_autogen.read_state(_mod(ctx, n) / ".modops-autogen.json"))
                      or _X268(old_row_for(n) or ""))]
    entries = [*entries, *({"name": n, "kind": "generated"} for n in dict.fromkeys(cf_excl((*_registry_outputs(ctx), *lod_extra), orig_keys)))]
    mkdirs(ctx.profile_dir)
    if nexi(settings_ini := _X1294(ctx)): write_text(settings_ini, "[General]\nLocalSettings=true\nLocalSaves=true\n")
    available = [n for n in sort_mods(modops_sort.with_patches_above(ctx, entries), ctx.mo2) if isd(_mod(ctx, n))]
    def has_key(k): return cfin(k, cfs(available))
    def ensure_mod(mod_name, *, front=False, pos=None):
        has_key(mod_name) or available.insert(0 if front else len(available) if pos is None else pos, mod_name)
    font_mod = modops_vfs_engine.FONT_MOD
    fill_mod = tr.FILL_MOD
    ow_mod = modops_vfs_engine.OW_QUARANTINE_MOD
    if (cht := not _en(ctx)) and modops_vfs_engine.owned_fonts(_mod(ctx, font_mod)):
        if font_mod in available: available.remove(font_mod)
        available.append(font_mod)
    if _plain_dir(_X1295(ctx)): ensure_mod("ModOps - MCM Presets", front=True)
    if _plain_dir(_X1296(ctx)): ensure_mod("ModOps - First Run", pos=1 if available and _X1297(available) else 0)
    if clean_masters_owned(_mod(ctx, CLEAN_MASTERS_MOD)): ensure_mod(CLEAN_MASTERS_MOD, front=True)
    if cht and _X4077(_mod(ctx, SP_NAMES_MOD)): ensure_mod(SP_NAMES_MOD, front=True)
    for opt_mod in ("SKSE Scripts", ow_mod, _configured_grass_output(ctx), *sorted(map(str, _X1299(ctx, ())))):
        if opt_mod and isd(_mod(ctx, opt_mod)): ensure_mod(opt_mod)
    grass_output = _configured_grass_output(ctx)
    if (fill_owned := cht and bool((fill_receipt := _owned_receipt(_mod(ctx, fill_mod), ".modops-cht-fill.json", "modops.cht-fill-receipt.v1",
        fill_mod)) and (_X115(fill_receipt) or _X1300(fill_receipt)))): ensure_mod(fill_mod)
    if (ff_owned := _ff.owned(_mod(ctx, _ff.MOD))): ensure_mod(_ff.MOD)
    repair_name = modops_lstring.OVERLAY_MOD
    repair_enabled = True
    if cht and _lstring_overlay_owned(_mod(ctx, repair_name)):
        repair_enabled = (r := old_row_for(repair_name)) is None or _X268(r)
        available = [repair_name, *(n for n in available if cfne(n, repair_name.casefold()))]
    old_plugin_rows = _lines(old_plugins) if isf(old_plugins := _X1271(ctx)) else []
    grass_index = nx((i for i, l in enumerate(old_rows) if grass_output and _scf(l[1:]) == grass_output.casefold()))
    _req(is_dict(quarantine := load_json(quarantine_path) if isf(quarantine_path := _X1301(ctx)) else {}),
        "invalid startup-dialog quarantine")
    blocked = _X980().blocked_fn()
    forced_off = {cfn(e) for e in entries if _X1302(e) or blocked(e) and _X56(e)} | smap(cf, _X1299(ctx, ()))
    _k0 = (disabled := {n for n in available if cfin(n, forced_off) or cfeq(n, ow_mod.casefold())}).update
    _k0(n for n in lod_extra if (lr := old_row_for(n)) is not None and _X328(lr))
    if _X145((extra_resources := _autogen._dyndolod_resources_folders(_mod(ctx), entries))):
        keep_res = _autogen._canonical_resources_folder(ctx, entries, extra_resources)
        active_res = _autogen._active_entry_names(entries)
        extra_keys = {_low(f) for f in extra_resources if f != keep_res and _low(f) not in active_res}
        _k0(n for n in available if cfin(n, extra_keys))
    if (fr := old_row_for(font_mod)) is not None and _X328(fr): disabled.add(font_mod)
    if grass_output and not (grass_index is not None and _X268(old_rows[grass_index])): _k0(n for n in available if cfeq(n, grass_output.casefold()))
    repair_enabled or disabled.add(repair_name)
    fill_name = nx((n for n in available if cfeq(n, fill_mod.casefold())))
    if fill_owned and fill_name:
        if (flr := old_row_for(fill_mod)) is not None and _X268(flr):
            available.remove(fill_name)
            available.insert(0, fill_name)
        else: disabled.add(fill_name)
    ff_name = nx((n for n in available if cfeq(n, _X1303(_ff))))
    if ff_owned and ff_name:
        if (ffr := old_row_for(_ff.MOD)) is not None and _X328(ffr): disabled.add(ff_name)
        else:
            available.remove(ff_name)
            available.insert(0, ff_name)
    changed = False
    for name in (name for name in available if name in quarantine):
        cur = _autogen.quarantine_digest(mod_dir := _mod(ctx, name))
        if veq(quarantine, name, cur) or (nv(quarantine, name) and nany((isf(mod_dir / r) for r in _QT54))):
            disabled.add(name)
            if nv(quarantine, name) and cur: quarantine[name], changed = cur, True
            pfm('[quarantine] keeping {} disabled (an earlier start named it; a new version is tried again)', name)
        else:
            del quarantine[name]
            changed = True
    own_rows = [r for r in modops_catalog.owner_rows(ctx, old_rows) if not has_key(r[1:].strip())]
    available = pgpatcher_priority(available)
    available, vfs_off, vfs_moves = vfs_ui_map_guard(ctx.mo2, available, disabled)
    _k0(vfs_off)
    if vfs_off or vfs_moves: pfm('[vfs-guard] auto-disabled {} incompatible UI/map mod(s), reordered {} reskin(s)', len(vfs_off), len(vfs_moves))
    _dry(ctx) or _wpf(ctx, "modops-vfs-guard.json", {"schema": "modops.vfs-guard.v1", "disabled": vfs_off, "reordered": vfs_moves})
    if cht and not _dry(ctx): available = modops_sort.guard(ctx, available, disabled, snapshot=snapshot)
    by_name = by_cfn([*(kept := [*future_size_entries(ctx, load_json(ctx.catalogue)), *_kept_disabled_entries(ctx)] if isf(ctx.catalogue) else []), *entries])
    def row_of(n): return {**gd(by_name, n.casefold()), "name": n}
    more = [n for n in dict.fromkeys(_X53(kept)) if not has_key(n) and isd(_mod(ctx, n))]
    _dry(ctx) or label_mods(ctx.mo2, _X7(ctx), lmap(row_of, [*available, *more]))  # before the key: it knows each meta.ini
    try:
        key = _cht_stale_key(ctx, available, disabled, entries, (fill_owned, fill_name, ff_owned, ff_name))
        disk = _cht_disk_key(ctx, key, available, entries)
        saved = _json_dict(cache := _X1304(ctx))
        if _X1305(saved, disk) and _X70(_X1306(ctx) or ("",), key): ctx._cht_stale_memo = (key, *saved["memo"])
        if (memo := _X1306(ctx)) and _X149(memo, key):
            available = _X1307(memo)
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
                    wanted = _X1308(row)
                    if (name := nx((n for n in available if cfeq(n, wanted) and n not in disabled))) is None: continue
                    base_key = _X1309(row)
                    if (base := nx((n for n in available if cfeq(n, base_key) and n not in disabled))) and base != name and available.index(base) > available.index(name):
                        available.remove(name)
                        available.insert(available.index(base) + 1, name)
                        action = "below " + base
                    else:
                        disabled.add(name)
                        action = "disabled"
                    slot = stale.setdefault(name, {"action": action, "plugins": []})
                    slot["action"] = action
                    _X1310(slot, _X4890(row))
                    moved = True
                if not moved: break
            for name, row in sitems(stale): pfm('[cht] stale translation {}: {} ({})', name, row['action'], jcs(_X1311(row['plugins'])))
            ctx._cht_stale_memo = (key, list(available), fit_rows, stale, unsafe, sorted(disabled))
        if _X1312(saved, disk) and not unsafe and not _dry(ctx): write_json(cache, {"key": disk, "memo": ctx._cht_stale_memo[1:]})
        _wpf(ctx, "modops-cht-stale.json", {"schema": "modops.cht-stale.v1", "mods": stale})
    except Exception as exc: raise ModopsError(f"translation priority analysis failed: {exc}") from exc
    _req(not unsafe,
            "refusing newly winning stale or unreadable translations: " + _X1126(('{}: {} -> {} ({}: {})'.format(r['plugin'],
                    _X4078(r, 'absent'), *_X4891(r), _X4079(r)) for r in unsafe)))
    available = repair_lowest_priority(available)
    if grass_index is not None and (grass_name := nx((n for n in available if cfeq(n, grass_output.casefold())))):
        available.remove(grass_name)
        available.insert(_X1313((i + 1 for i, n in enumerate(available) if _GRASS_TAIL_RX.match(n))), grass_name)
        available = repair_lowest_priority(available)
    hw_rep = _rpf(ctx, "modops-hardware-report.json", {}) or {}
    if (hw_gpu := _X790(_X4080(hw_rep))) and _X1314(_X4081().hardware_policy(hw_rep)):
        _k0(
            n for n in available
            if _X1315(n) or isf(_mod(ctx, n, "SKSE", "Plugins", "TheosRenderPipeline.dll"))
        )
    _dry(ctx) or modops_repair.prune(ctx.mo2, excl(reversed(available), disabled), profile_dir=ctx.profile_dir)
    enabled_names = {n.casefold() for n in available if n not in disabled}
    actual_entries = [e for e in entries if cfin(e["name"], enabled_names)]
    def append_actual(entry_obj):
        if nany((cfeq(e["name"], cfn(entry_obj)) for e in actual_entries)): actual_entries.append(entry_obj)
    off = {p.casefold() for e in actual_entries for p in _X1316(e)}
    if _X1317(read_json_dict(_X4082(ctx))) is False: off.add("lux - hdr.esp")  # proven SDR display
    ff_keys = set()
    if ff_owned and ff_name and cfin(ff_name, enabled_names):
        append_actual({"name": ff_name, "kind": "generated"})
        ff_keys = cfs(_face_forward_plugins(ctx, _ff))
    fill_keys = set()
    if fill_owned and fill_name and cfin(fill_name, enabled_names):
        append_actual({"name": fill_name, "kind": "generated"})
        fill_plugins = fill_receipt["plugins"]
        _req(all(is_text(p) and pn_of(p) == p and _suf(Path(p)) in _PLUGIN_EXTS for p in fill_plugins), "invalid owned CHT fill plugin receipt")
        fill_keys = cfs(fill_plugins)
        by_mod = by_cfn(actual_entries)
        for key, (plugin, path, _) in observed_plugins(ctx,
                [by_mod[n.casefold()] for n in reversed(available) if cfin(n, by_mod)]).items(): _req(key in fill_keys | ff_keys | off or nany_cfin(plugin_masters(path), fill_keys), f"plugin depends on the last-loading CHT fill: {plugin}")
    own_on = [{"name": r[1:].strip(), "kind": "local"} for r in own_rows if _X1318(r)]
    own_plugins = {k for k, (_, _, rank) in observed_plugins(ctx, own_on).items() if rank >= 0}
    off |= own_plugins & {_scf(l) for l in old_plugin_rows if _is_row(l) and _X221(l)}
    previous = [_X4703(l) for l in old_plugin_rows if _is_row(l) and (keep_plugin_order or _row_key(l) in own_plugins)]
    plugins = sort_plugins(ctx, [*actual_entries, *own_on], [*(_X53(own_on)), *available], previous=previous)
    if _X4083(ctx):
        pmap = {k: v[1] for k, v in observed_plugins(ctx, [*actual_entries, *own_on]).items()}
        sg = _X959().check_plugin_slot_gate(cf_excl(plugins, off), pmap, reserve_full=0)
        _req(sg["ok"], 'adopted profile exceeds plugin slot limit: {} (full {}/254, light {}/4096)'.format(*_X4815(sg)))
    fill_after_ff = bool(fill_keys and ff_keys and any(
        cfin(m, ff_keys) for p in fill_plugins if isf((fp := _mod(ctx, fill_mod, p))) for m in plugin_masters(fp)))
    if fill_after_ff and fill_name in available and ff_name in available:
        available.remove(fill_name)
        available.insert(0, fill_name)
    plugins = (cf_excl(plugins, (fill_keys | ff_keys))
        + (cf_keep(plugins, ff_keys) + cf_keep(plugins, fill_keys) if fill_after_ff else cf_keep(plugins, fill_keys) + cf_keep(plugins, ff_keys)))
    if any_cfin(plugins, modops_lod.LOD_PLUGIN_KEYS):
        is_master, _, masters_of = _lod_order_inputs(ctx, [*(n for n in reversed(available) if n not in disabled), *(e["name"] for e in own_on)])
        plugins = modops_lod.place_lod_plugins(plugins, is_master, masters_of=masters_of)
    if changed: write_json(quarantine_path, quarantine, durable=True)
    _wpf(ctx, "modops-cht-priority.json", {"schema": "modops.cht-priority.v1", "pairs": fit_rows})
    pfm('[cht] {} matching translation(s) promoted; {} blocked; see modops-cht-priority.json', sum_m(_X1319, fit_rows), sum_m(_X1320, fit_rows))
    if missing_local := [e["name"] for e in entries if _X1321(e) and _X373(e,
            available)]: print(('[sort] %s owner-local mods absent' % len(missing_local)))
    mods_dir = _mod(ctx)
    existing = {_low(p): p for p in mods_dir.iterdir()} if isd(mods_dir) else {}
    reserved = set(_separator_inputs(ctx, entries)) | cfs(available)
    shown = [*available, *more]
    themes, turns, used, lines, off_mods = {n: theme(row_of(n)) for n in shown}, Counter(), set(), [], disabled | set(more)
    rules = [(e["name"], n) for e in modops_sort.with_patches_above(ctx, entries) for k in _QT305 for n in ([e.get(k)] if gt_s(e, k) else (gseq(e, k)))]
    for place, names in group_mods(mods_dir, shown, off_mods, themes, rules):  # MO2 shows the lowest priority first
        folder, turns[place] = _separator_folder(ctx, place, reserved | used, turns[place] + 1)
        used.add(_low(folder))
        lines[:0] = [("-" if n in off_mods else "+") + n + "\n" for n in reversed(names)] + ['-{}\n'.format(folder.name)]
    modops_catalog.carry(lines, old_rows, own_rows)
    write_text(_X1322(ctx), "# Generated by Dragon Break Workshop\n" + j0(lines))
    for key, folder in ((key, folder) for key, folder in existing.items() if key not in used and key not in reserved and _separator_managed(folder)): _rmtree(folder)
    write_text(_X1271(ctx), "# Generated by Dragon Break Workshop\n" + j0((("" if cfin(p, off) else "*") + p + "\n" for p in plugins)))
    write_text(_X1272(ctx), j0((p + "\n" for p in plugins)))
    _wpf(ctx, ".modops-minimal-profile.json", {"schema": "modops.minimal-profile.v1", "profile": ctx.profile}, durable=True)
    modops_catalog.seal(ctx, False, own_rows)
    repair_active_masters(ctx)
    pfm('[sort] {} mods ({} active), {} plugins', len(available), len(enabled_names), len(plugins))
    return _log_ret(('[sort] %s separators; catalogue categories: ' % len(used)) + _X1126((f"{c}: {cnt}" for c, cnt in category_counts(entries).items())), (available, plugins))
def needs_pandora(entries): return any("pandora" in _X88(e) for e in entries)
def _wait_tool_exit(exe_name, *, timeout=600.0, pids_fn=None, sleep=time.sleep, monotonic=time.monotonic):
    probe = pids_fn or (lambda: modops_stability._tasklist_pids((exe_name,)))
    end = monotonic() + timeout
    absent = 0
    while True:
        try:
            absent = 0 if probe() else absent + 1
        except _E_VX:
            absent = 0
        if absent >= 2 or monotonic() >= end:
            return absent >= 2
        sleep(1.0)
def _stat_sig(p):
    try: return ((st := p.stat()).st_size, st.st_mtime_ns, st.st_mtime) if isf(p) else None
    except OSError: return
def _log_snap(p):
    if not (s := _stat_sig(p)):
        return
    head = tail = b""
    try:
        with _X74(p) as fh:
            head = fh.read(_X1323(s[0]))
            fh.seek(s[0] - (n := _X1324(s[0])))
            tail = fh.read(n)
    except OSError:
        pass
    return (s[0], s[1], head, tail)
def _done_file_sig(done_file, log_paths, started_wall, pre_logs=None, pre_done=None):
    if not (df := _stat_sig(done_file)) or _X1325(df) or _X230(df, started_wall - 1) or (df[:2] == pre_done):
        return _QT920
    sub_sig = []
    for nm in _QT921:
        p = done_file.parent / nm if nm else done_file.parent
        try:
            if isd(p):
                ap(sub_sig, nm, fmns(p))
                if nm:
                    with _X1105(p) as it:
                        sub_sig.extend(sorted((("{}/{}".format(nm, _low(e)), stat_ns(e).st_mtime_ns) for e in it if isd_ns(e)))[:32])
        except OSError:
            pass
    log_sig = []
    log_done = has_log = False
    for lp in log_paths:
        if not (ls := _stat_sig(lp)):
            continue
        ap(log_sig, ls[:2])
        if (pre := og(pre_logs, lp)) and ls[:2] == pre[:2] or _X230(ls, started_wall - 1):
            continue
        try:
            with _X74(lp) as fh:
                if not pre or _X1326(ls, pre[0]):
                    appended = False
                elif _X231(pre):
                    appended = True
                elif (appended := (_X3115(pre, fh.read(_X1327(pre))))) and pre[3]:
                    fh.seek(pre[0] - _X232(pre))
                    appended = _X4816(pre, fh.read(_X232(pre)))
                fh.seek((pos := max(pre[0] if appended else 0, ls[0] - 8192)))
                chunk = fh.read(ls[0] - pos)
                has_log = True
                log_done = log_done or rx_b(_PG_DONE_RX, dec_r(chunk))
        except OSError:
            pass
    return ((df[:2], tuple(sub_sig), tuple(log_sig)), log_done, has_log)
def run_mo2_generator(ctx, exe, arguments, label, done_file=None, *, timeout=None):
    timeout = (5400 if "pgpatcher" in cf(label) else 1200) if timeout is None else timeout
    if "edit" in stcf(exe): modops_stability.prepare_xedit()
    cmd = [str(_X42(ctx)), "-p", ctx.profile, "run", "--arguments", _l2c(arguments), str(exe)]
    pfm('[generate] {} via MO2 run', label)
    require_desktop_lease("mo2_generator_launch")
    if (real_mo2 := is_nt() and isinstance(subprocess.Popen, type)): _wait_mo2_teardown(timeout=15.0)
    exe_dir = _X936(exe)
    log_paths = ((exe_dir / 'log/PGPatcher.log', exe_dir / "PGPatcher.log", _X1328(done_file))
                 if done_file is not None else ())
    pre_logs = {lp: s for lp in log_paths if (s := _log_snap(lp))}
    pre_done = s[:2] if done_file and (s := _stat_sig(done_file)) else None
    started_wall = time.time()
    proc = _X1329(cmd, cwd=ctx.mo2)
    pstart = process_start(proc.pid) if real_mo2 and is_int(_X1330(proc)) else None
    try:
        with modops_stability.mo2_dialog_guard(proc):
            if done_file is None:
                try: rc = proc.wait(timeout=timeout)
                except _SubTimeout:
                    terminate_tree(proc.pid)
                    proc.wait(timeout=60)
                    raise ModopsError(f"{label} timed out") from None
                _ban(rc, f"{label} via MO2 failed: {rc}")
                _req(not real_mo2 or _wait_tool_exit(pn_of(exe), timeout=timeout), f"{label} timed out")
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
                    return _log_ret('[generate] %s finished, closed its completion dialog' % label, None)
                time.sleep(poll_s)
            _ban(proc.returncode, f"{label} via MO2 failed: {proc.returncode}")
    finally:
        if real_mo2 and is_int(pstart): _wait_mo2_teardown(proc.pid, pstart, timeout=15.0)
def find_pgpatcher(ctx):
    found = [exe for f in srev(_X1331(_mod(ctx))) for exe in _X1332(f)]
    return (own if require_tool_dotnet("pgpatcher", own) else None) if (own := nx((p for p in found if toolpins.matches("pgpatcher",
        p)))) and (not pinned_override("pgpatcher")) else ensure_registry_tool(ctx, "pgpatcher") if found or env("MODOPS_PGPATCHER_EXE") else None
def carry_pgpatcher_settings(ctx, exe):
    target = exe.parent / 'cfg/settings.json'
    saved = _X1333(ctx)
    want_dir = _X4084(ctx)
    if is_dict((cur := read_json_or(target, None) if isf(target) else None)): cfg = cur
    else:
        cands = sorted([p for p in _X1335(_mod(ctx)) if p != target and isf(p)] + ([saved] if isf(saved) else []),
                       key=lambda p: s[2] if (s := _stat_sig(p)) else -1.0, reverse=True)
        if (hit := nx(((p, d) for p in cands if is_dict(d := read_json_or(p, None))))):
            cfg = hit[1]
            pfm('[generate] PGPatcher settings carried over from {}', hit[0])
        else:
            cfg = _X4629()
            pfm('[generate] PGPatcher settings seeded from clean 4K TruePBR template to {}', target)
    if ndict(out_blk := _X1336(cfg)): cfg["output"] = out_blk = {}
    if ndict(cur) or _X1337(out_blk, want_dir):
        out_blk["dir"] = want_dir
        write_json(target, cfg)
    if isf(target):
        mkdirp(saved)
        _X923(target, saved)
# What EasyNPC and PGPatcher must not see: what is made after them still belongs to the list of the last run and wins over new mods.
@_ctxmgr
def lod_outputs_disabled(ctx):
    modlist = _X1322(ctx)
    plugins = _X1271(ctx)
    saved = {p: p.read_bytes() for p in (modlist, plugins) if isf(p)}
    hidden = []
    if modlist in saved:
        out = []
        for line in _X4630(saved[modlist]):
            if line[:1] == "+" and LOD_OUTPUT.match(line[1:]):
                ap(hidden, line[1:])
                line = "-" + line[1:]
            ap(out, line)
        write_text(modlist, jnl(out))
    if hidden and plugins in saved:
        names_s = {_low(f) for m in hidden for f in _X233(_mod(ctx, m))}
        if isd((fdir := _mod(ctx, tr.FILL_MOD))):
            hs = smap(stcf, names_s)
            names_s |= {_low(fp) for fp in _X229(fdir) if _is_fill_esp(fp)
                and ((_low(fp).startswith(tr._FILL_PREFIX) and stcf(fp.name[len(tr._FILL_PREFIX):]) in hs) or any_cfin(plugin_masters(fp), names_s))}
        write_text(plugins, jnl((l[1:] if l[:1] == "*" and cfin(l[1:], names_s) else l for l in _X4630(saved[plugins]))))
    if hidden: print("[generate] hidden meanwhile: " + jc(hidden))
    try: yield
    finally:
        for path, data in saved.items(): path.write_bytes(data)
def advise_owner_run(ctx, entries):
    for entry in entries:
        if is_dict(policy := _X1338(entry)) and _X1339(policy) and isd(_mod(ctx,
            entry['name'])): pfm('[generate] {}: owner-run only ({}); {}', entry['name'], _X1340(policy), _X1341(policy))
def run_himbo_early(ctx):
    if ctx.dry or nisf(ctx.catalogue) or nisd(ctx.profile_dir): return
    if not (is_dict(himbo := _X234(build := _X235(load_json(ctx.catalogue)))) and _X236(himbo) and _X237(build)): return
    try: return autogen.run_himbo(ctx, build["bodyslide"], himbo, run_bodyslide=modops_build_pipeline.run_bodyslide)
    except _E_OSUBV as exc: return _X1342(exc)
def body_receipt_fingerprints(ctx, catalogue):
    if not (body := _X1343((build := _X4085(as_dict(catalogue))))) or _X1344(body) or _X1345(body):
        return {}
    names = {".modops-bodyslide.json", _X1346(body)}
    if is_dict((himbo := _X234(build))) and _X236(himbo):
        names.add(_X1347(himbo))
    return {n: fp for n in sorted(names) if (fp := _X238(_json_dict(_mod(ctx, body["output_mod"], n))))}
def run_autogen(ctx, entries, himbo_report=None):
    if ctx.dry or nisf(ctx.catalogue) or nisd(ctx.profile_dir):
        return False
    catalogue = load_json(ctx.catalogue)
    report = {}
    try:
        modops_worldqa.restore_stale_overrides(ctx.profile_dir)
    except OSError as exc:
        report["stale_restore_error"] = str(exc)
        pfm("[autogen] WARNING: stale profile override not restored: {}", exc)
    touched = False
    hooks = autogen.default_hooks(ctx)
    if (h_rep := (himbo_report if himbo_report is not None else run_himbo_early(ctx))) is not None:
        report["himbo"] = h_rep
        touched = _X1348(h_rep)
    ctx._easynpc_touched = False
    easynpc_spec = _X1349(catalogue)
    try:
        if _X239(easynpc_spec):
            report["easynpc"] = _X4549() if _X240(ctx) == 0 else autogen.autogen_easynpc(ctx, easynpc_spec, hooks,
                snapshot=snapshot, restore=restore)
            ctx._easynpc_touched = bool((_X241(report["easynpc"]) and "evidence" in report["easynpc"]) or _X1351(report["easynpc"]))
            touched = touched or ctx._easynpc_touched
    except modops_gui_run.AutogenError as exc:
        report["error"] = str(exc)
    except (OSError, ValueError, _SubErr, ModopsError) as exc:
        report["error"] = _err(exc)
    for name, row in report.items():
        if is_dict(row):
            note = (_m0 := row.get)("reason") or _m0("note") or _m0("error")
            print("[autogen] {}: {}".format(name, _m0("status")) + (f' ({note})' if note else ""))
        else:
            pfm("[autogen] {}: {}", name, row)
    if is_dict((new_game := _X242(catalogue))) and _X236(new_game):
        try:
            report["new_game_defaults"] = modops_newgame.apply_defaults(ctx, new_game, snapshot=snapshot, restore=restore,
                installed_names=autogen.enabled_mods(ctx.profile_dir))
            report["classic_mcm"] = {"status": "OK", "steps": _X1352(report)}
        except (OSError, ValueError, modops_newgame.NewGameError) as exc:
            report["new_game_defaults"] = _X1342(exc)
    _wpf(ctx, "modops-autogen.json", report)
    return touched
def run_lod_chain(ctx, entries):
    if ctx.dry or nisf(ctx.catalogue) or nisd(ctx.profile_dir):
        return _X4550()
    if not (is_dict((spec := _X1354(load_json(ctx.catalogue)))) and _X1355(spec)):
        return {'status': 'DISABLED'}
    try:
        modops_worldqa.restore_stale_overrides(ctx.profile_dir)
    except OSError as exc:
        pfm('[lod] WARNING: stale profile override not restored: {}', exc)
    hide_stale_generator_copies(ctx)
    try:
        ram = _X1356(modops_stability.hardware_report(ctx))
    except Exception:
        ram = None
    try:
        result = autogen.autogen_lod(ctx, spec, autogen.default_hooks(ctx), snapshot=snapshot, restore=restore, free_ram_gb=ram)
    except (modops_gui_run.AutogenError, OSError, ValueError, _SubErr, ModopsError) as exc:
        result = {'status': 'FAILED', 'error': _err(exc)}
    chain = autogen.lod_chain_state(ctx)
    if _X241(result) and chain['complete']:
        if _X1357(result):
            autogen.unquarantine_outputs(ctx, chain['present'])
        installed = {_X243(r) for r in _X244(result).values() if _X245(r) and _X1358(r) or (_X1359(r) and _X1360(r))}
        if (fresh := [r for r in _X246(ctx) or [] if _X247(r) and _X243(r) in installed]):
            autogen.write_pending_lod(ctx, fresh)
            result['pending'] = _X1361(fresh)
    elif (disabled := autogen.disable_partial_lod_chain(ctx)):
        result['partial_chain_disabled'] = disabled
        if _X241(result):
            _X1362(result)
        try:
            plugin_gate(ctx, fix=True)
            repair_active_masters(ctx)
        except Exception as exc:
            pfm('[lod] WARNING: plugin gate after LOD rewrite failed: {}', ename(exc))
    _wpf(ctx, 'modops-lod-run.json', result)
    return _log_ret(f"[lod] {_X17(result)}" + (f' ({note})' if (note := _X1363(result)) else ''), result)
def lod_guard(ctx):
    _ban(skyrim_running() or modops_worldqa.mo2_running(), "[lod] close Skyrim and MO2 first: the LOD run rewrites the profile")
def lod_exit_code(result): return 0 if _X135(result, _QT21) else 1
def run_lod_command(ctx):
    lod_guard(ctx)
    with _translate_profile_lock(ctx) as free:
        _req(free, "[lod] another go is running for profile " + ctx.profile)
        return run_lod_chain(ctx, read_catalogue(ctx))
def go_e5_report(ctx):
    if ctx.dry or nisf(ctx.catalogue) or nisd(ctx.profile_dir) or _X1364(ctx, _X37(ctx)) == 0: return
    if ndict(body := _X1365(build) if is_dict(build := _X235(load_json(ctx.catalogue))) else None): return
    try:
        report = modops_build_pipeline.e5_report(ctx, body, himbo=_X234(build), merge_status=_X248(ctx))
    except Exception as exc: report = {"schema": "modops.e5-build-winners.v1", "status": "UNVERIFIED", "error": _err(exc)}
    _wpf(ctx, "modops-e5.json", report)
    pfm('[e5] {}: see modops-e5.json', report['status'])
    _req(_X249(report), "E5 build winners FAIL; see modops-e5.json")
    return report
def go_mcm_verify(ctx, presets, applied=None):
    try: report = modops_mcm.verify_applied(ctx, presets)
    except Exception as exc: return _log_ret('[mcm] verify UNVERIFIED: {}: {}'.format(ename(exc), exc), {"status": "UNVERIFIED", "error": _err(exc)})
    if _X1366(report, ["no applicable preset to verify"]): report = {**report, 'reader_mismatch': wrote} if (wrote := [pid for pid,
        row in _X1367(applied or {}) if is_dict(row) and _X1368(row)]) else {**report, 'status': "UNVERIFIED"}
    if _rep(ctx) is not None: ctx._go_report["mcm_verify"] = _X17(report)
    _wpf(ctx, "modops-mcm-verify.json", report)
    pfm('[mcm] verify {}: {} difference(s)', _X17(report), len(_X250(report)))
    _req(_X251(report),
            "[mcm] applied settings differ from the presets; see modops-mcm-verify.json: " + _jdumps(_X250(report)[:3], default=str))
    return report
def go_readback(ctx):
    report = modops_stability.readback(ctx, load_json(ROOT / 'config/mcm-presets.json'))
    try:
        rt = modops_mcm.verify_runtime_settings(ctx)
    except Exception as exc:
        rt = {'status': 'UNVERIFIED', 'differences': [], 'error': _err(exc)}
        for k, fn in (('undecided_menus', modops_mcm.undecided_menus), ('key_problems', modops_mcm.key_problems)):
            if (val := modops_stability._try(lambda f=fn: f(ctx), None)) is not None:
                rt[k] = val
    if _X252(rt):
        report['status'] = 'FAIL'
        _X1369(report, rt['differences'])
    report['runtime_settings'] = rt
    _wpf(ctx, 'modops-readback.json', report)
    write_json(_pf(ctx, modops_mcm.AUDIT_FILE), rt)
    return _log_ret('[readback] {}: {} difference(s)'.format(report['status'], _X1370(report)), report)
def _tune_with_runtime(ctx, **kw):
    res = modops_stability.tune(ctx, **kw)
    res["runtime_settings"] = modops_mcm.apply_runtime_settings(ctx, dry_run=_X1371(kw))
    return res
def _optimize_lines(res):
    if 'steps' in res and 'os' not in res and ('audit' not in res):
        return ['[optimize] restore {}: {}'.format(*_X4817(r)) for r in res['steps']]
    osr, game = _X1372(res) if 'os' in res else (res, None)
    lines = [f"[optimize] OS/GPU {_X253(osr, osr)['summary']}"] + ([f"[optimize] elevation {osr['elevation']}"] if _X1373(osr) else []) + ['[optimize] change {}: {} -> {}'.format(n, _X1374(c), _X1375(c)) for n, c in _X1376(_X253(osr, osr)) if _X1377(c)]
    lines += ([f"[optimize] backup {osr['backup']}"] if _X1378(osr) else []) + ['[optimize] {}: {}'.format(st['name'], _X1379(st)) for st in _X254(osr) if 'result' in st]
    return lines + (['[optimize] in-game: {}, {} setting(s) {}'.format(_X1380(game), len(_X1381(game) or ()),
        'pending' if 'pending' in game else 'changed')] if game is not None else [])
def _run_optimize(args, ctx):
    import modops_elevate as el, modops_hardware as hw, modops_stability as st

    def _elev_err(code, data, audit=None):
        st_name = 'NEEDS_ELEVATION' if code == 22 else 'FAILED'
        det = _X1382(data)
        return {'schema': 'modops.os-optimize-restore.v1', 'backup': str(args.restore_os), 'steps': [{'name': 'elevation', 'status': st_name,
            'detail': det}]} if args.restore_os else _X1383('schema dry_run steps audit', False, [{'name': 'elevation',
                'result': {'status': st_name, 'detail': det}}], audit or _X4086()) if args.apply else {**(audit
                    or _X1384()), 'elevation': det}

    def _save_res(obj):
        if args.result_file:
            _req(nany(map(_is_link, ((rf := Path(args.result_file).absolute()), *rf.parents))), 'refusing symlink result file')
            _req(el.verify_safe_result_path(rf) if callable(_X1385(el)) else True, 'refusing unsafe result file')
            wtext(rf, jdump(obj, indent=1) + '\n')
        return obj
    want_el, mpo = not (args.no_elevate or el.is_admin()), args.include_mpo
    def _el(op, **kw): return el.elevate_os_optimize(op, profile=ctx.profile, mo2=ctx.mo2, game_root=ctx.game, catalog=ctx.catalogue, **kw)
    def _aud(): return hw.audit_os_optimization(ctx, include_mpo=mpo)
    if (_v1 := args.restore_os):
        if want_el and el.can_elevate() and (hw.restore_needs_elevation(_v1) or args.elevate):
            code, res = _el('restore', restore_path=_v1)
            os_res = res if _X1386(res) else _elev_err(code, res)
        else:
            os_res = hw.restore_os_optimization(_v1)
        return _save_res(os_res)
    if args.apply:
        _req(isd(ctx.profile_dir), 'MO2 profile does not exist')
        require_owned_profile(ctx)
        if want_el and el.can_elevate() and ((pre := _aud()) or True) and (hw.os_needs_elevation(pre, include_mpo=mpo) or args.elevate):
            code, res = _el('apply', include_mpo=mpo)
            os_res = res if _X1387(res) else _elev_err(code, res, pre)
            if args.fix_autohdr and _X1388(_X4087(pre, 'auto_hdr', {})):
                _X1389(os_res, _X4088())
        else:
            os_res = hw.apply_os_optimization(ctx, dry_run=False, include_mpo=mpo, backup_dir=ctx.profile_dir, fix_autohdr=args.fix_autohdr)
        _save_res(os_res)
        return os_res if args.os_only else {'os': os_res, 'game': _tune_with_runtime(ctx)}
    if want_el and args.elevate and el.can_elevate():
        code, res = _el('audit', include_mpo=mpo)
        os_res = res if _X1390(res) else _elev_err(code, res, _aud())
    else:
        os_res = _aud()
    _save_res(os_res)
    return os_res if args.os_only else {'os': os_res, 'game': st.optimize_game_audit(ctx)}
def run_health_command(args):
    import modops_audit
    with contextlib.redirect_stdout(sys.stderr) if args.json else contextlib.nullcontext():  # keep --json stdout parseable
        res = modops_audit.run_doctor(Context(args)) if args.command == "doctor" else _run_optimize(args, Context(args))
    osr = _X1391(res, res)
    rc = int(args.command == "optimize" and (_X1392(osr) or any(_X135(_X1393(s, s), _QT53) for s in _X254(osr))))
    return _log_ret(jdump(res, indent=1, default=str),
        rc) if args.json else _log_ret(jn(modops_audit.doctor_lines(res) if args.command == "doctor" else _optimize_lines(res)), rc)
def go_c1(ctx):
    cfg = modops_c1.load_config()
    fg_cap = _X255(probe_fg := modops_stability._try(lambda: modops_stability.tune(ctx, dry_run=True, preset=modops_c1._with_fg(_X256(cfg), 1)),
        {})) and _X257(probe_fg)

    def idle():
        return modops_stability._try(lambda: modops_stability.await_helpers_exit(("SkyrimSE.exe",), timeout_s=120.0), None, ValueError)

    def save_c1(data):
        return write_json(_X1394(ctx), {**data, "card": modops_stability.graphics_card(ctx),
            "render_dlls": modops_stability._render_dll_hashes(ctx)})

    def run_c1():
        return modops_worldqa.world_qa(ctx, review=False, save_check=False, visual_checks=False, c1=True)
    return _log_ret("[c1] {} ({}): winner {}, fg_ab {}".format((report := modops_c1.run_ladder(cfg, run=run_c1,
        apply=lambda preset: _tune_with_runtime(ctx, preset=preset), save=save_c1, readback=lambda: go_readback(ctx), idle=idle,
        fg_capable=fg_cap))["status"], report["reason"], _X137(report["winner"]), _X1395(report["fg_ab"])), report)
def write_state_receipt(ctx, name, report):  # MO2 rewrites unchanged lists: doctor compares this hash before it calls a receipt stale
    import modops_audit
    if callable(fn := _X1396(modops_audit)) and (state := fn(ctx.profile_dir.parents[1], ctx.profile_dir.name)): report["state_hash"] = state
    _wpf(ctx, name, report)
def go_refcount_report(ctx):
    try: report = modops_vfs_engine.count_refs(ctx.mo2, ctx.profile_dir, (_X258(game)) if (game := _X48(ctx)) else None)
    except Exception as exc:
        pfm('[refcount] report unavailable: {}: {}', ename(exc), exc)
        report = _X1397('schema status spec_count error', "FAIL", None, _err(exc))
    write_state_receipt(ctx, "modops-refcount.json", report)
    return _log_ret('[refcount] {}: spec_count {}, total {}'.format(*_X4819(report)), report)
def go_deleted_records_gate(ctx):
    if ctx.dry or nisd(ctx.profile_dir):
        return
    try:
        report = modops_vfs_engine.dr_run(ctx)
        print(modops_vfs_engine.dr_summary(report))
    except Exception as exc:
        report = {'schema': modops_vfs_engine.DR_SCHEMA, 'status': 'UNVERIFIED', 'error': _err(exc)}
        _wpf(ctx, modops_vfs_engine.DR_REPORT, report)
        pfm('[deleted] UNVERIFIED: {}', report['error'])
    if _rep(ctx) is not None:
        ctx._go_report['deleted_records'] = report['status']
    _ban(_X252(report), 'winning deleted record: ' + _X1126((f"{r['plugin']} {r['form_id']}" for r in _X1859(report)[:5])) + ' (see modops-deleted-records.json)')
    return report
def pagefile_report():
    return _X4551() if not_nt() else _X4552() if (status := _X937().memory_status_ex()) is None else _X1400("status commit_limit_gb commit_free_gb physical_gb", r1(status.ullTotalPageFile / 2 ** 30), r1(status.ullAvailPageFile / 2 ** 30), r1(status.ullTotalPhys / 2 ** 30))
def post_verify_failed(ctx, why): ctx._go_report.update(post_verify_failure=why, result="POST_VERIFY_FAILED")
def lod_grass_failure(lod, grass):
    if is_dict(lod) and (_X135(lod, LOD_FAILED_STATUSES) or (_X259(lod) and _X260(lod))): return "LOD_" + _X261(lod)
    if is_dict(grass):
        if _X1401(grass) or (_X262(grass) and _X1402(grass)): return "GRASS_FAILED"
        if _X262(grass): return "GRASS_NOT_READY"
        if _X259(grass) and _X260(grass): return "GRASS_SKIPPED"
    return
def _lod_order_inputs(ctx, mods=None):
    visible = conflicts.plugin_paths(ctx.mo2, ctx.game, conflicts.ordered_mods(ctx.profile_dir) if mods is None else mods)
    cache = {}
    masters_cache = {}

    def is_master(name):
        return conflicts.is_master_plugin(name, item['path'] if (item := cg(visible, name)) else None, cache)

    def masters_of(name):
        if (key := cf(name)) not in masters_cache:
            item = visible.get(key)
            masters_cache[key] = lmap(str, plugin_masters(item['path'])) if item else []
        return masters_cache[key]
    return (is_master, [], masters_of)
def enable_lod_outputs(ctx, mods, entries):

    def key(n):
        return nx(((b.casefold() for b in autogen.hidden_outputs(autogen.LOD_TOOL_ORDER) if autogen.output_row_matches(n.strip(), b))), scf(n))
    rank = {}
    keys = {_low(p): p.name for m in mods for p in autogen._plugins(_mod(ctx, m))}
    changed = False
    for i, n in enumerate(sort_mods(entries)):
        rank.setdefault(key(n), i)
    pinned = ('modops - conflict patch', 'modops - classic mcm globals', *_PATCH_TAIL_PREFIXES)
    for f, star in ((_X1322(ctx), None), (_X1271(ctx), '*'), (_X1272(ctx), '')):
        if star is not None and nisf(f):
            continue
        new = list((old := (_lines(f) if isf(f) else [])))
        for mod in mods if star is None else ():
            if (at := nx((i for i, r in enumerate(new) if r[:1] in '+-' and cfeq(r[1:].strip(), mod)))) is None:
                new.insert(nx(((i for i, r in enumerate(new) if r[:1] in '+-' and (not cf_start(r[1:].strip(), pinned)) and (rank.get(key(r[1:]),
    -1) > rank.get(key(mod), -1)))), len(new)), '+' + mod)
            else:
                new[at] = '+' + new[at][1:]
        if star is not None:
            new = [star + keys[k] if (k := _X4704(l)) in keys else l for l in new] + [star + n for k, n in keys.items() if k not
    in smap(_X4704, new)]
        if new != old:
            write_text(f, jnl(new))
        changed = changed or new != old
    return changed
def lock_lod_order(ctx):
    text = profile_text(path).casefold() if isf(path := _X1271(ctx)) else ""
    if nany_in(modops_lod.LOD_PLUGIN_KEYS, text): return []
    is_master, tail, masters_of = _lod_order_inputs(ctx)
    if changed := modops_lod.lock_lod_order(ctx.profile_dir, is_master, write_text, tail, masters_of, implicit=implicit_game_plugins(ctx)):
        _X1404()
    return changed
def _esl_lookup(ctx):
    where = _index_locations(ctx.mo2, ctx.profile_dir, _X258(game) if (game := _X48(ctx)) else None)
    cache = {}

    def is_light(name):
        if (key := cf(name)) not in cache:
            light = False
            if (hit := where.get(key)) is not None:
                if _X263(path := hit[0]):
                    light = True
                else:
                    with _sup(OSError, ValueError):
                        with _X74(path) as handle:
                            light = bool(read_tes4(handle, fsz(path))['flags'] & 512)
            cache[key] = light
        return cache[key]
    return (is_light, where)
def _wait_mo2_teardown(mo2_pid=None, mo2_start=None, *, timeout=30.0, processes=None, start_fn=None, sleep=time.sleep, monotonic=time.monotonic):
    if not_nt() and processes is None: return []
    from modops_stability import _tasklist_pids, c1_blockers, close_mo2_error_dialogs, running_process_names
    proc_fn = processes or running_process_names
    deadline = monotonic() + timeout
    def probe():
        try: return c1_blockers(proc_fn)
        except OSError: return ["process_probe_error"]
    while (blockers := probe()) and monotonic() < deadline:
        if processes is None and "modorganizer.exe" in blockers:  # MO2 2.5 secondary-instance error box blocks exit; a sibling MO2 holding the lock shows one too
            for p, st in ([(mo2_pid, mo2_start)] if is_int(mo2_pid) and mo2_pid > 0 and is_int(mo2_start) else []) + [(p,
                None) for p in _tasklist_pids(("ModOrganizer.exe",))]: close_mo2_error_dialogs(p, mo2_start=st)  # only 錯誤/Error boxes, never the main window
        sleep(0.5)
    if "modorganizer.exe" in blockers and is_int(mo2_pid) and mo2_pid > 0 and is_int(mo2_start) and (start_fn or process_start)(mo2_pid) == mo2_start:
        with _sup(OSError, _SubErr): terminate_tree(mo2_pid, timeout=15)
        force_end = monotonic() + 10.0
        while (blockers := probe()) and monotonic() < force_end: sleep(0.5)
    return blockers
def _ap_cycle_inputs(ctx):
    is_light, where = _esl_lookup(ctx)
    active = list((implicit := implicit_game_plugins(ctx))) + cf_excl(read_plugin_list(_X264(ctx), active_only=True), cfs(implicit))
    if (hit := cg(where, modops_newgame.AP_PLUGIN)) is None:
        raise modops_newgame.NewGameError(modops_newgame.AP_PLUGIN + ' is not installed')
    return (active, modops_newgame.resolve_ap_refs(hit[0], active, is_light=is_light))
def _make_e3_hook(ctx, on_ime=None):
    try_or = modops_worldqa._try_or
    def _e3_hook(tag, pid):
        if tag in _QT51 and is_nt():
            try_or(lambda: wdll("user32").SetCursorPos(0, 0), None, Exception)
        if tag in _QT50:
            on_ime(pid) if on_ime else try_or(lambda: _X1422().GameImeGuard(pid).ensure(retry=True, phase="chargen"), None, Exception)
        shot_dir = _X4705(ctx)
        try_or(lambda: (mkdirs(shot_dir), modops_worldqa.capture_window(
            pid, shot_dir / ('e3-%s.png' % tag), timeout=3, max_width=modops_worldqa.VISION_MAX_W, max_bytes=modops_worldqa.VISION_MAX_B)), None, Exception)
    return _e3_hook
def go_ap_cycle(ctx, *, cycle=None, spec=None):
    if _X1406(_X8(ctx) or {}) or ctx.dry: return
    if spec is None: spec = _X242(load_json(ctx.catalogue)) if isf(ctx.catalogue) else None
    if not (is_dict(spec) and _X236(spec) and _X1407(spec) is not False): return
    from modops_stability import MENU_SETTLE, MENU_TIMEOUT, _data_loaded, _skyrim_hwnd, display_awake, latest_crash, skyrim_pids, stop_owned_skyrim
    old = _json_dict(evidence_path := _X1408(ctx))
    fp, why = modops_rules.decide(ctx, "new_game", _X238(old) if _X1138(old) else None,
            "forced" if _X1409(ctx) or _X1410(_env) else "")
    if not why:
        write_json(evidence_path, {**old, "cached": True})
        return _log_ret("[newgame] E3 CURRENT (input fingerprint unchanged)", old)
    try: active, refs = _ap_cycle_inputs(ctx)
    except (OSError, ValueError, modops_newgame.NewGameError) as exc:
        return (write_json(evidence_path, (evidence := _X1342(exc))), _log_ret("[newgame] E3 UNVERIFIED: " + evidence["reason"], evidence))[1]
    active_mo2 = _X4553()
    live_pid = [None]
    launched = [False]
    launch_rec = {"launch_attempts": 0, "game_pids": [], "retries": 0}
    def finish_attempt():
        if _X1412((info := _X4089(ctx) or {})): launched[0] = True
        active_mo2[:] = [*_X4820(info)]
        launch_rec["launch_attempts"] += (rec := _X4753(ctx))["launch_attempts"]
        _X1415(launch_rec, (p for p in rec["game_pids"] if p not in launch_rec["game_pids"]))
        if rec["wer_clones"]: _X4090(launch_rec).extend(rec["wer_clones"])
        return info
    def drain_mo2():
        pid, mo2_st = active_mo2
        if blockers := _wait_mo2_teardown(pid, mo2_st, timeout=30.0): pfm('[newgame] warning: MO2/USVFS still running after teardown wait: {}', jc(blockers))
        active_mo2[:] = _X4553()
        launched[0] = False
        return blockers
    def do_close(_pid):
        stop_owned_skyrim(set())
        live_pid[0] = None
        if "skyrimse.exe" in drain_mo2():
            stop_owned_skyrim(set())
            drain_mo2()
    def cleanup_stack():
        need = _X487(live_pid) or launched[0] or _X487(active_mo2)
        if _X487(live_pid):
            live_pid[0] = None
            with _sup(Exception): stop_owned_skyrim(set())
        if need: drain_mo2()
    def do_launch():
        do_close(live_pid[0]) if _X487(live_pid) else drain_mo2()
        for attempt in _X1416():
            ctx._go_launch_budget = GameLaunchBudget()
            ctx._last_game_launch = None
            t0 = time.time()
            try:
                launch(ctx, timeout=int(spec.get("launch_timeout", 180)), keep_open=True, keep_profile_overrides=True)
                info = finish_attempt()
                break
            except BaseException as exc:
                finish_attempt()
                if not (attempt == 0 and isinstance(exc, ModopsError) and _X1418(exc) and latest_crash(ctx, after=t0) is None): raise
                _X1419()
                if drain_mo2(): raise
                launch_rec["retries"] += 1
                time.sleep(3.0)
        _req(_X1420(info) and _X1421(info), "[newgame] game did not boot")
        live_pid[0], dl = (pid := sub2(info, "game_pids", 0)), time.monotonic() + max(MENU_TIMEOUT, int(spec.get("launch_timeout", 180)))
        while time.monotonic() < dl and pid in skyrim_pids() and not _data_loaded(ctx, t0): time.sleep(2)
        time.sleep(MENU_SETTLE + 18)
        close_ime(pid)
        return pid
    try_or = modops_worldqa._try_or
    def close_ime(pid, wait=1.5, **kw):
        def ask(): return try_or(lambda: _X1422().GameImeGuard(pid).ensure(**kw), None, Exception)
        if ndict(r := ask()) or _X1423(r): (time.sleep(wait), ask())
    _e3_hook = _make_e3_hook(ctx, lambda pid: close_ime(pid, 1.0, retry=True, phase="chargen"))
    verify_budget = ctx._go_launch_budget
    saves_dir = modops_newgame.resolve_saves_dir(ctx)
    ini = Path(ctx.ini)
    try:
        with contextlib.ExitStack() as stack:
            for item in (display_awake(), *(modops_worldqa.ProfileIni(pf(ctx, n), s) for n, s in modops_newgame.ini_overrides().items()), modops_worldqa.ConsoleHistory(ini / "SkyrimConsoleHistory.txt"), modops_worldqa.SessionSaves(ctx, launch_rec)): stack.enter_context(item)
            stack.callback(cleanup_stack)
            evidence = (cycle or modops_newgame.run_ap_cycle)(
                spec, saves_dir=saves_dir, active=active, refs=refs, launch=do_launch,
                close=do_close, sender=modops_newgame.KeySender(_skyrim_hwnd,
                        closes=lambda: try_or(lambda: _X4091(ini / "SKSE/po3_ConsolePlusPlus.log"), 0, OSError)),
                read_skse_log=lambda: rtext(ini / "SKSE/skse64.log"), **({"on_hook": _e3_hook} if cycle is None else {}))
    finally:
        ctx._go_report["new_game_e3_launch"] = launch_rec
        modops_mcm.note_menus(ctx, ended=True)
        ctx._go_launch_budget = verify_budget
    if (is_dict(evidence) and _X1425(evidence) and _X1426((ss := _X4092(launch_rec)))
            and _X1427(ss) and allm(_X4632, ss["restored"])):
        _X1429(evidence)
    write_json(evidence_path, evidence | ({"input_fingerprint": fp} if fp else {}))
    return _log_ret(f"[newgame] E3 {_X17(evidence)}: see modops-newgame-e3.json", evidence)
def e3_last_step(ctx, outcome, *, cycle=None):
    if outcome != 0 or _X1406(_X8(ctx) or {}): return outcome
    if is_dict(evidence := go_ap_cycle(ctx, cycle=cycle)):
        ctx._go_report["new_game_e3"] = _X17(evidence)
        if _X265(evidence):
            post_verify_failed(ctx, "E3_FAIL")
            return 1
    return outcome
def _registry_runs():
    stages = modops_build_pipeline.STAGES
    return sk(((t, e, f"modops.registry-tool.{t}.v1") for t, e in tool_engine.load_tool_registry().items()
                   if e["enabled"] and "run" in e), lambda row: [*stages, row[0]].index(row[0]))
def _registry_outputs(ctx): return [n for _, e,
        schema in _registry_runs() if _owned_receipt(mp(ctx, n := _X1430(e)), ".modops-generate.json", schema, n)]
def fetch_tool(ctx, pid, src):
    archive = download_verified((url := _X266(src, 'https://github.com/{}/releases/download/{}/{}'.format(*_X4821(src)))),
        _X1431(ctx, '{}-{}'.format((dest := (tl_p(ctx, pid) / src['sha256'][:12])).name, p_ent(urllib.parse.urlsplit(url)).name)), src['sha256'])
    if pid != '7zip':
        extract(archive, dest, ctx.seven_zip or (None if _X75(archive) else ensure_7zip(ctx)))
    else:
        mkdirs(dest)
        _ban(subprocess.run([str(_X1433(env('SystemRoot', 'C:\\Windows'))), '-xf', str(archive), '-C', str(dest)], timeout=120,
            creationflags=NO_WINDOW).returncode, '7-Zip could not be unpacked; install it from www.7-zip.org and set MODOPS_7Z')
    return dest
def ensure_registry_tool(ctx, tid, entry=None):
    src = (entry := (entry or toolpins.REGISTRY[tid]))['source']
    pid = tid if tid in toolpins.TOOL_PINS else entry.get('manifest', tid)

    def find():
        return nx((p for p in sorted(tl_p(ctx, pid).rglob(entry['exe'])) if toolpins.matches(pid, p)))
    if (exe := (pinned_override(pid) or find())) is None:
        _req('sha256' in src, '{}: no pinned automatic download (Nexus stays an owner click); put the pinned {} under {}'.format(entry['label'],
            entry['exe'], tl_p(ctx, pid)))
        exe = pinned_tool(pid, (dest := fetch_tool(ctx, pid, src)) and find() or dest / entry['exe'])
    return with_dotnet(ctx, require_tool_dotnet, pid, exe) and exe
def run_registry_tools(ctx, entries, touched=False):
    for tid, entry, schema in _registry_runs() if _X358(ctx) and isd(ctx.profile_dir) else ():
        label = entry["label"]
        output = _mod(ctx, (name := simple_name((run := entry["run"])["output_mod"])))
        cache = {}
        _ = recover_interrupted_output(output)
        receipt = _owned_receipt(output, ".modops-generate.json", schema, name, strict=True)
        exe = ensure_registry_tool(ctx, tid, entry)
        argv = tool_engine.render_tool_argv(entry, output=(fresh := output.with_name(name + ".modops-new")), data=_X215(ctx), profile=ctx.profile_dir)
        rule = mkd("types files bsa ignore", ["*"], f'({dirs})/' if (dirs := _X4093({_resc(_X84(sp_s(d))) for d in _X4446(_X4493(entry))})) else ".", True, [name, *_X1435(modops_rules.RULES)[1:]])
        fingerprint, why = modops_rules.decide(ctx, label, _X1436(receipt),
            "" if _X267(receipt, folder_digest(output)) else "output files changed", rule=rule, exe=sha256(exe), argv=argv,
            run=[run, schema])
        if not why:
            continue
        try:
            with aside_owner(output):
                if (had := isd(output)):
                    output.rename(output.with_name(name + ".modops-prev"))
                for folder in (fresh, *[output] * had):
                    folder.mkdir()
                run_mo2_generator(ctx, exe, argv, label, timeout=_X1437(run))
                _req(any([safe_target(fresh, relp(p, fresh), case_cache=cache).is_file() for p in grglob(fresh)])
                    and all(((fresh / r).is_file() for r in _X1438(run))), f'{label} finished without its output files')
                write_json(fresh / ".modops-generate.json", {**{"schema": schema, "mod": name, "fingerprint": fingerprint},
                    "output_sha256": folder_digest(fresh)})
                if had:
                    _rmtree(output)
                fresh.rename(output)
        finally:
            recover_interrupted_output(output)
        touched = (write_profile(ctx, entries, keep_plugin_order=True), True)[1]
    return touched
def generate(ctx, entries):
    _h1 = ctx.catalogue
    ordered_mods = read_modlist_lines((_h0 := ctx.profile_dir))
    touched = bool((stale_overwrite := modops_vfs_engine.quarantine(ctx, entries, dry_run=ctx.dry))['moved'] or stale_overwrite['deleted']
        or stale_overwrite['adopted'])
    if needs_pandora(entries):
        output = _X1439(ctx)
        mkdirs(output)
        state = output / '.modops-generate.json'
        if stale_overwrite['regenerate']:
            _X1440()
        import modops_pandora
        patch_spec = _X1441(load_json(_h1)) if isf(_h1) else {}
        plan = modops_pandora.prepare_active_mods(output, _mod(ctx), (enabled_names := [l[1:] for l in ordered_mods if _X268(l)]),
            cfs(active_plugins_list(_h0)), patch_spec, dry=ctx.dry)
        previous = load_json(state) if isf(state) else {}
        mods_dir = _mod(ctx)
        store = _X1442(ctx)

        def in_place_guard(fn, *a, **k):
            try:
                return fn(*a, **k)
            except (modops_pandora.PandoraInPlaceError, OSError) as exc:
                raise ModopsError('PANDORA_IN_PLACE ' + str(exc)) from exc
        moved_pre = [] if ctx.dry else in_place_guard(modops_pandora.put_originals_back, mods_dir, output, store)
        pandora_inputs, why = modops_rules.decide(ctx, 'pandora', _X238(previous),
            'stale overwrite behavior files moved' if stale_overwrite['regenerate'] else '' if _X267(previous, folder_digest(output)) else 'output files changed', active=plan['active'])
        if not why:
            _X1443()
        else:
            print('[generate] Pandora active patches: ' + _X1444(plan))
            spec_errors, unchecked = modops_pandora.check_spec(plan, patch_spec)
            _ban(spec_errors, 'PANDORA_SPEC_INVALID ' + _X1126(spec_errors))
            if unchecked:
                print('[generate] Pandora patches without a verify rule: ' + jc(unchecked))
            exe = ctx.pandora or with_dotnet(ctx, ensure_pandora, ctx)
            _ = in_place_guard(modops_pandora.keep_originals, mods_dir, enabled_names, store)
            unlink_ok(state)
            gen_error = None
            try:
                run_mo2_generator(ctx, exe, ['--auto_run', '--auto_close', '-o', str(output)], 'Pandora')
            except BaseException as exc:
                gen_error = exc
                raise
            finally:
                try:
                    in_place = in_place_guard(modops_pandora.put_originals_back, mods_dir, output, store)
                except ModopsError:
                    if gen_error is not None:
                        pfm('[generate] Pandora run failed first: {}', gen_error)
                    raise
            if (adopted := modops_pandora.adopt_overwrite_outputs(_X132(ctx), output)):
                print('[generate] Pandora VFS outputs moved from overwrite: %s file(s)' % len(adopted))
            try:
                modops_pandora.verify_output(output, plan, patch_spec)
            except modops_pandora.PandoraPatchMissing as exc:
                raise ModopsError(str(exc)) from exc
            write_json(state, mkd('input_fingerprint active_patches output_sha256 in_place_moved', pandora_inputs, plan['active'], folder_digest(output),
                list(moved_pre) + list(in_place)))
            touched = True
    else:
        _X1445()
    if is_dict((build_spec := (_X1446(load_json(_h1)) if isf(_h1) else {}))) and _X237(build_spec) and _X1447(build_spec):
        try:
            body = modops_build_pipeline.run_bodyslide(ctx, build_spec['bodyslide'], execute=True, publish=True)
        except ValueError as exc:
            if _X1448(build_spec['bodyslide']):
                raise
            body = _X1449(exc)
        ctx._bodyslide_status = _X17(body)
        if ctx._bodyslide_status in _QT49:
            _fail_tool(ctx, 'bodyslide')
        record_tool(ctx, 'BodySlide', 'CURRENT' if _X241(body) else 'RAN', _X269(body))
        print('[generate] BodySlide {}: {} meshes'.format(body['status'], _X1450(body))
            + (f"; {body['added_count']} added" if 'added_count' in body else '') + (' (%s)' % body['reason'] if _X120(body) else ''))
        touched = touched or _X1451(body)
    if (himbo_report := run_himbo_early(ctx)) is not None:
        if (h_st := _X17(himbo_report)) in _QT49:
            ctx._bodyslide_status = h_st
            _fail_tool(ctx, 'bodyslide')
        elif h_st == 'GENERATED' and _X248(ctx) == 'CURRENT':
            ctx._bodyslide_status = 'GENERATED'
        record_tool(ctx, 'HIMBO', 'CURRENT' if h_st == 'CURRENT' else 'RAN', _X269(himbo_report))
        print(f'[generate] HIMBO {h_st}' + (' (%s)' % himbo_report['reason'] if _X120(himbo_report) else ''))
        touched = touched or h_st == 'GENERATED'
    if (early := (run_autogen(ctx, entries, himbo_report=himbo_report) or _X248(ctx) == 'GENERATED')):
        pre_en = {_scf(l[1:]) for l in ordered_mods if _X268(l)}
        bs_mods = [m for m in (_X1452(build_spec), _X1453(build_spec)) if is_text(m) and m]
        if _X1454(ctx) or not bs_mods or any((cfnin(m, pre_en) or (isd(_mod(ctx, m))
            and any((isf(p) and _suf(p) in _PLUGIN_EXTS for p in _X229(_mod(ctx, m))))) for m in bs_mods)):
            write_profile(ctx, entries, keep_plugin_order=True)
            touched = False
    body_inputs = body_receipt_fingerprints(ctx, load_json(_h1)) if isf(_h1) else {}
    if any(('pgpatcher output' in cfn(e) for e in entries if _X46(e))):
        output = _X1334(ctx)
        for action in [] if _dry(ctx) else recover_interrupted_output(output):
            print('[recover] ' + action)
        state = output / '.modops-generate.json'
        exe = find_pgpatcher(ctx)
        receipt = load_json(state) if isf(state) else {}
        if (texture_rerun := ((purple_signature := pgpatcher_purple_signature(_h0)) is not None and _X1455(receipt, purple_signature))):
            _X1456()
        if exe is not None and (not _dry(ctx)):
            carry_pgpatcher_settings(ctx, exe)
        settings_hash = sha256(pg_cfg) if (pg_cfg := (exe.parent / 'cfg/settings.json' if exe else None)) and isf(pg_cfg) else _X1457(receipt) if exe is None else None
        pg_payload = {'versions': [(e['name'], *_X4823(e)) for e in entries if 'pgpatcher' in cfn(e) and _X271(e)],
            'exe_sha256': (exe_hash := (sha256(exe) if exe else _X1458(receipt))), **({'settings_sha256': settings_hash} if settings_hash else {})}
        active = cfs(active_plugins_list(_h0)) | cfs(BASE_MASTERS)
        pg_plugins = sorted((p for p in _X229(output) if isf(p) and _suf(p) in _PLUGIN_EXTS)) if isd(output) else []
        pg_inputs, why = modops_rules.decide(ctx, 'pgpatcher', _X238(receipt), 'no receipt' if not (exe_hash and state.is_file()
            and _X1459(receipt)) else 'PGPatcher.esp missing' if nisf(output / 'PGPatcher.esp') else 'a master of its plugin is inactive' if nall((cfin(m,
                active) or _X1460(m) for plug in pg_plugins for m in plugin_masters(plug))) else '' if exe is None else 'purple texture rows re-run' if texture_rerun else '' if _X267(receipt, folder_digest(output, _PLUGIN_EXTS)) else 'output files changed', **pg_payload)
        if not why:
            print('[generate] retaining current PGPatcher output; executable not configured' if exe is None else '[generate] PGPatcher output already current')
            if _X1461(receipt, body_inputs):
                write_json(state, {**receipt, 'body_inputs': body_inputs})
        else:
            _req(exe is not None, 'PGPatcher output is not current: install PGPatcher or set MODOPS_PGPATCHER_EXE')
            previous = _X1462(output)
            with aside_owner(output):
                if (had_output := isd(output)):
                    output.rename(previous)
                mkdirs(output)
                try:
                    with lod_outputs_disabled(ctx):
                        run_mo2_generator(ctx, exe, ['--autostart'], 'PGPatcher', done_file=output / 'PGPatcher.esp')
                    _req(isf(output / 'PGPatcher.esp'), 'PGPatcher finished without PGPatcher.esp; it likely stopped on an error dialog')
                    if (pruned := _prune_pgpatcher_purple(ctx, output, entries)):
                        pfm('[generate] pruned {} PGPatcher Output mesh(es) with missing diffuse textures', pruned)
                    if pg_cfg and isf(pg_cfg) and ((post_hash := sha256(pg_cfg)) != settings_hash):
                        settings_hash = post_hash
                        pg_inputs, _ = modops_rules.decide(ctx, 'pgpatcher', None, '', start='', **{**pg_payload, 'settings_sha256': settings_hash})
                    write_json(state, {'generator': 'PGPatcher', 'input_fingerprint': pg_inputs, 'exe_sha256': exe_hash,
                        **({'settings_sha256': settings_hash} if settings_hash else {}), 'body_inputs': body_inputs, 'output_sha256': folder_digest(output,
                            _PLUGIN_EXTS), 'lod_hidden': True, 'texture_purple_sha256': purple_signature})
                except Exception:
                    _X1283(output)
                    if had_output:
                        previous.rename(output)
                    raise
                if had_output:
                    keep_file_times(output, previous)
                    _X1283(previous)
            touched = True
    if (missing_prebuilt := [e['name'] for e in entries if _X272(e) and nany_in(_QT922, cfn(e)) and nisd(_mod(ctx,
        e['name']))]):
        print('[generate] prebuilt external outputs not present: ' + jc(missing_prebuilt))
    if run_registry_tools(ctx, entries):
        touched = True
    advise_owner_run(ctx, entries)
    if touched:
        write_profile(ctx, entries, keep_plugin_order=True)
    return bool(touched or early)
def _prune_pgpatcher_purple(ctx, output, entries, rep=None):
    if _dry(ctx) or nisd(output / 'meshes'):
        return 0
    if rep is None:
        rep = (vfs := modops_vfs_engine).texture_qa(ctx, entries, changed_mods=(output.name,))
    else:
        vfs = modops_vfs_engine
    if (_X249(vfs.purple_gate(rep)) and not _X1463(rep)) or (esp_refs := (vfs.named_models(pg_esps) if (pg_esps := [p for p in _X229(output) if isf(p)
        and _suf(p) in _PLUGIN_EXTS]) else set())) is None:
        return 0
    root = output.resolve()
    tags = {_low(output), _low(output.resolve())}
    bsa_meshes = None
    def _in_bsa(rel):
        nonlocal bsa_meshes
        if bsa_meshes is None:
            stems = smap(stcf, (*active_plugins_list(ctx.profile_dir), *implicit_game_plugins(ctx))) if _X52(ctx) and _X4094(ctx) else set()
            roots = (([(gd, 1)] if (gd := _X1464(ctx) if _X48(ctx) else None) and isd(gd) else []) + [(md, 0) for m in (ordered_mods(ctx.profile_dir) if _X4095(ctx) else ()) if cfne(m, output.name) and isd(md := _mod(ctx, m))]) if stems else ()
            bsa_meshes = {_X4097(p) for r, g in roots for b in _X1465(r) if isf(b) and _X1466((sb := stemcf(b))) and ((g and _X1467(sb)) or sb in stems) for p in vfs.bsa_paths(b)}
        return _X4097(rel) in bsa_meshes
    cands = []
    for row in _X273(rep):
        if is_dict(row) and (_X274(row) or _X1468(row)) and (_X243(row) in tags) and (rel := _X1469(row)) and (_X4530(rel)):
            if nsym((raw_p := (output / rel))) and (tgt := raw_p.resolve()) != root and tgt.is_relative_to(root) and _X1470(tgt.suffix) and tgt.is_file() and (vfs._model_key(rel) not in esp_refs or _in_bsa(rel)):
                ap(cands, tgt)
    cands = list(dict.fromkeys(cands))
    if lgt(cands, _X1471(_X4098(_X275(rep) // 50))):
        return 0
    for tgt in cands:
        unlink_ok(tgt)
    return len(cands)
def localize(ctx, entries):
    if _en(ctx): return _log_ret("[localize] en: CHT overlays and fonts skipped", None)
    try:
        if ensure_fonts(ctx, snapshot, write_json): write_profile(ctx, entries, keep_plugin_order=True)
    except _E_OV as exc: raise ModopsError(f"CHT font provisioning failed: {exc}") from exc
    for source in (p for p in _X1472(_mod(ctx)) if _X1473(p)):
        with contextlib.suppress(OSError, ValueError): write_text(_X276(source), "\ufeff" + _X1474().convert(rtext_s(source)))
    chosen = _X1475(entries)
    print('[localize] %s owner-supplied zh-TW overlays absent (not fabricated)' % len(missing) if (missing := [e['name'] for e in chosen if nisd(_mod(ctx,
            e['name']))]) else '[localize] %s zh-TW overlays included in MO2 profile' % len(chosen))
    for e in chosen:
        for row in _X1476(e):
            source = _X277(row)
            destination = safe_target(_mod(ctx, e['name']), row["destination"])
            _req(isf(source), "missing localization file: " + str(source))
            mkdirp(destination)
            _X923(source, destination)
    return len(chosen) - len(missing)
def newest_crash(ctx):
    if not (matches := [p for root in modops_stability._crash_roots(ctx) if isd(root) for p in _X1477(root)]): return "no crash log found"
    lines = rlines(latest := max(matches, key=fmtime))
    return f"{latest}: {nx((l.strip()[:220] for l in lines[:220] if _QR156.search(l) and nrx(_QR157, l))) or (lines[0][:150] if lines else 'empty')}"
def skyrim_running():
    return False if not_nt() else any(_X1478(exe) for _, exe in modops_stability._toolhelp_processes(strict=True).values())
def launch(ctx, timeout=180, keep_open=False, *, keep_profile_overrides=False):
    from modops_stability import ManagedSkyrimProcess, mo2_dialog_guard, skyrim_dll_dialog, skyrim_pids, stop_owned_skyrim
    info = ctx._last_game_launch = _X1479('booted game_closed ime focus_incidents game_pids', False, _X1669(),
    [], [])
    keep_profile_overrides or modops_worldqa.restore_stale_overrides(ctx.profile_dir)
    info['qa_safety'] = modops_worldqa.prepare_plain_launch_qa(ctx)
    for _ in _X1480():
        if not (skyrim_running() or skyrim_pids()):
            break
        time.sleep(2)
    else:
        raise ModopsError('[launch] SkyrimSE.exe already running; refusing second launch')
    game_save_backup(ctx)
    try_or(lambda: modops_vfs_engine.isolate_corrupt_latest_save(ctx), (), OSError)
    pfm('[launch] {}', _l2c((cmd := [_X4099(ctx), '-p', ctx.profile, 'moshortcut://:SKSE'])))
    managed = require_desktop_lease('modops_launch') is not None
    game_launch_claim(ctx)
    mo2 = _X1329(cmd, cwd=ctx.mo2, env=game_launch_env())
    (dialog_guard := contextlib.ExitStack()).enter_context(mo2_dialog_guard(mo2))
    _X1482(info, (_v2 := mo2.pid), process_start(_v2))
    owned_game = None
    try:
        if managed:
            owned_game = ManagedSkyrimProcess(mo2, ctx.game)
        deadline = time.monotonic() + timeout
        started = set()
        while time.monotonic() < deadline:
            require_desktop_lease('modops_wait_for_game')
            current = skyrim_pids()
            if owned_game is not None and current:
                owned_game.observe(current)
                if current != {owned_game.pid}:
                    info['recovery_required_pids'] = sorted(current - {owned_game.pid})
                    raise ModopsError('[launch] Skyrim process ownership is unverified')
            game_pid_observed(ctx, current)
            if (started := current):
                break
            time.sleep(0.25 if managed else 2)
        _req(started, '[launch] SkyrimSE.exe not observed; crash: ' + newest_crash(ctx))
        _req(_X19(started), '[launch] expected exactly one new Skyrim PID')
        info['game_pids'] = [(pid := _X1483(started))]
        if owned_game is not None:
            info['owned_game_pids'] = [pid]
        boot_deadline = time.monotonic() + 60
        while time.monotonic() < boot_deadline:
            _ban(dialog := skyrim_dll_dialog(), f'[launch] DLL dialog: {dialog}')
            game_pid_observed(ctx, (current := skyrim_pids()))
            _req(current & started, '[launch] SkyrimSE.exe exited during 60 s boot check: ' + newest_crash(ctx))
            require_desktop_lease('modops_boot_observe')
            time.sleep(2)
        require_desktop_lease('modops_boot_complete')
        info['booted'] = True
        _X1484()
        if not keep_open:
            stop_owned_skyrim(set()) if owned_game is None else owned_game.stop()
            if _X208(ctx) is not None:
                info['game_closed'] = not skyrim_pids()
                _req(info['game_closed'], '[launch] Skyrim did not close after boot check')
            try:
                mo2.wait(timeout=30)
            except _SubTimeout:
                mo2.terminate()
            _X1485()
        return True
    except BaseException:
        if _X208(ctx) is not None:
            try:
                owned_game.stop() if owned_game is not None else not managed and stop_owned_skyrim(set())
            except Exception:
                pass
            if mo2.poll() is None:
                for fn in ((lambda: terminate_tree(_v2, timeout=15)) if is_int(_v2) and _v2 > 0 else lambda: None, lambda: mo2.poll() is None
    and mo2.kill(), lambda: mo2.wait(timeout=10)):
                    with _sup(OSError, _SubErr):
                        fn()
            if mo2.poll() is not None:
                info['mo2_start'] = None
        raise
    finally:
        dialog_guard.close()
        if owned_game is not None:
            owned_game.close()
def installed_versions(ctx, entries):
    return {e['name']: _X1486(installed_meta(ctx, e), _X78(e)) for e in entries}
def _upload_epoch(f): return int(v) if _X4638((v := _X1487(f) or "")) else 0
def detect_updates(ctx, entries, *, nexus_lookup=None, github_lookup=None):
    import modops_nexus_api
    entries = [{**e, **meta_ids(_mod(ctx, e['name']))} if _X174(e) and _X278(e) else e for e in entries]
    rows = []
    trows = []
    versions = installed_versions(ctx, entries)
    tools = tool_engine.tool_registry_status(ctx)

    def sides(e):
        return ('github',) * (_X279(e) and _X1488(e)) + ('nexus',) * bool(gmid(e) and (_X51(e, _QT923) or (_X279(e) and _X140(e))))

    def refs(side, key):
        return _X1489(tools, 'source', side) + [e[key] for e in entries if side in sides(e)]
    nexus_lookup, github_lookup = modops_nexus_api.update_lookups(ctx, refs('nexus', 'modid'), refs('github', 'repo'), files=nexus_lookup or nexus_files,
        latest=github_lookup or github_latest, query=None if nexus_lookup else nexus_query)
    for t in tools:
        kind, ref = _X1490(t)
        ap(trows, row := _X1491('name source repo installed available', t['label'], 'tool', ref if kind == 'github' else '{}/{}'.format(kind, ref
            or t['id']), (installed := t['version'] or _X4447((versions[e['name']] for e in entries if _X4494(e, t['ref']))))))
        try:
            latest = github_lookup(ref) if kind == 'github' else max((_X1492(f) for f in nexus_lookup(ref) if _X1493(_X280(f))),
                key=version_key) if kind == 'nexus' else 'unknown'
            _X1494(row, latest, ' ' not in installed and version_newer(latest, installed))
        except _EX0:
            pass
    dark = {}
    mid_counts = {}
    for e in _X167(load_json(ctx.catalogue)) if _X9(ctx) and isf(ctx.catalogue) else entries:
        if gmid(e):
            inc(mid_counts, _X141(e))
    for e in entries:
        found, en = [], e['name']
        ver = versions[en]
        for side in sides(e):
            try:
                if side == 'nexus':
                    own_fid = _X13(installed_meta(ctx, e), gfid(e))
                    candidates = nexus_lookup(_X141(e))
                    current = ver or _X4100((_X281(f) for f in candidates if _X183(f) == str(own_fid) and _X146(f)))
                    if (ts := _X4101((_upload_epoch(f) for f in candidates if _X183(f) == _X116(e)))):
                        e['file_date_epoch'] = ts
                    if (options := modops_nexus_api.newer_files(dict(e, _shared_modid=g0(mid_counts, _X141(e)) > 1,
                        **{'file_name': _rsub('(?i)\\b[1248]k\\b', str(vt), _X283(e))} if (vt := (nx((k for k, v in _X1496(e) if _variant_fileid(v) == own_fid)) if _X1495(e) else None)) and _X282(e) else {}), candidates, current, own_fid, texture_tier=(tex := ((_X1499(vt) if vt
                                    and _X1498(str(vt)) else None) or _X59(ctx))))):
                        import modops_sources as src
                        ap(found, mkd('name source installed available modid fileid old_fileid entry file_name file_version file_date_epoch size_bytes',
                            en, 'nexus', current, (best := max(options, key=lambda x: (version_key(_X146(x)), *src._tex_key(x, tex), _X1500(x), _X1501(x))))['version'], e['modid'], _X190(best), own_fid, e, _X284(best), str(_X78(best)), _upload_epoch(best) or None, _X285(best)))
                elif version_newer((latest := github_lookup(e['repo'])), ver):
                    ap(found, mkd('name source installed available tag entry', en, 'github', ver, latest, latest, e))
            except _EX0 as exc:
                dark[en] = ename(exc)
        if found:
            ap(rows, last(found) if _X286(found) and version_newer(_X1502(found), _X1503(found)) else found[0])
    if dark:
        pfm('[update] {} entries: metadata unavailable ({}): {}', len(dark), _X4707(dark), jc([*dark][:5]))
    return rows + trows
def initialize_go_profile_marker(ctx):
    _c4 = ctx.profile_dir
    if ctx.dry:
        return
    marker = _X1505(ctx)
    ownership = {"schema": "modops.minimal-profile.v1", "profile": ctx.profile}
    if recover_interrupted_profile(_c4):
        pfm("[recover] {}: interrupted restore repaired", ctx.profile)
    try:
        _c4.mkdir(parents=True, exist_ok=False)
    except FileExistsError:
        if not _plain_dir(_c4) or exi(marker) or marker.is_symlink():
            return
        if (leftovers := _X1017(_c4)) and all((_QR161.fullmatch(p.name) and isf(p) and nsym(p) for p in leftovers)):
            write_json(marker, ownership, durable=True)
            pfm("[profile] adopted aborted go leftovers in {}", ctx.profile)
        return
    write_json(marker, ownership, durable=True)
def require_owned_profile(ctx):
    _c5 = ctx.profile_dir
    marker = _X1505(ctx)
    owned = {"schema": "modops.minimal-profile.v1", "profile": ctx.profile}
    try:
        held = load_json(marker) if isf(marker) else None
    except ValueError:
        held = owned if _X4102(_c5) or any(("# Generated by Dragon Break Workshop" in _lines(p) for p in _X1507(_c5))) else None
        if held and (_X358(ctx)):
            write_json(marker, owned, durable=True)
    if exi(_c5):
        _req(is_dict(held) and _X21(held, owned["schema"]) and _X1508(held, owned["profile"]) and (_X4104(held)),
            "existing MO2 profile is not a minimal-owned profile; choose a new --profile")
    ctx.dry or modops_worldqa.restore_stale_overrides(_c5)
def patch_entries(ctx, installed):
    _req(is_list((rules := _X225(load_json(ctx.catalogue)))), 'catalogue patches must be a list')
    installed_set = smap(cf, installed)
    chosen = []
    skipped = []
    for i, rule in enumerate(rules):
        _req(is_dict(rule), 'patch entry must be an object')
        _req(is_list((requires := (_m0 := rule.get)('requires-all', _m0('requires_all')))) and _X99(requires) and all((is_text(x) and x for x in requires)),
            'patch rule %s: requires-all must name two or more mods' % i)
        _req(is_dict((patch := _m0('patch', _m0('source')))), 'patch rule %s: missing patch archive source' % i)
        _X1510((row := {**patch, 'name': simple_name(gnm(patch)), 'kind': patch.get('kind', _X226(patch))}))
        row.setdefault('priority', 99999 + i)
        _req(is_list((follows := _X1511(row))) and allm(is_text, follows), f"{row['name']}: patch after must be an array of mod names")
        row['after'] = _ul([*requires, *follows])
        _X1512(row)
        _req(_X287(row, REMOTE_KINDS), f"{row['name']}: patch needs Nexus, GitHub or verified HTTPS archive")
        _req(_X1513(row) or _X20(row), f"{row['name']}: missing pinned patch SHA256")
        ap(chosen, row) if cfs(requires) <= installed_set else _X4105(skipped, row['name'], requires)
    _req(leq(smap(cfn, chosen), len(chosen)), 'duplicate selected patch names')
    return (chosen, skipped)
def build_identity():

    def ask(*cmd):
        with _sup(OSError, _SubErr):
            return _X4754(done) if (done := _X1515(cmd, creationflags=NO_WINDOW)).returncode == 0 else None
    return f"commit {ask(str(ROOT / 'DragonBreak.exe'), '--version') or 'unknown'} (installed program)" if (head := (git := _part(ask, 'git', '-C',
        str(ROOT)))('rev-parse', 'HEAD')) is None else 'commit {}{}'.format(head, ' dirty' if git('status', '--porcelain',
            '--untracked-files=no') else ' clean')
def xedit_executable(ctx):
    if (explicit := pinned_override('xedit')):
        return explicit
    candidates = [_X1516(ctx), _X1517(ctx)]
    for base in (ctx.tools, _X288(ctx)):
        for folder in srev(_X1518(base)):
            candidates += [folder / 'SSEEdit64.exe', folder / 'SSEEdit.exe']
    present = lflt(isf, candidates)
    return nx((p for p in present if toolpins.matches('xedit', p))) or (pinned_tool('xedit', present[0]) if present else None)
def run_quick_auto_clean(ctx, dirty, active, *, allowlist=None):
    allowed = qac_allowlist() if allowlist is None else smap(cf, allowlist)
    paths = plugin_paths(ctx.mo2, ctx.game, active)
    exe = xedit_executable(ctx)
    outcome = []

    def skipped(reason, **kw):
        return ap(outcome, {'plugin': plugin, 'status': 'SKIP', 'reason': reason, **kw})
    for plugin in dirty:
        _req(is_text(plugin) and cf_end(plugin, _PLUGIN_EXTS), 'dirty_plugins must name ESP/ESM/ESL files')
        target = cg(paths, plugin)
        if (key := plugin.casefold()) not in allowed:
            skipped('NOT_ALLOWLISTED')
        elif not target or _X1519(target):
            skipped('NOT_AN_INSTALLED_MO2_PLUGIN')
        elif ndict((receipt := read_json_or((receipt_path := _mod(ctx, target['provider'], '.modops-install.json'))))):
            skipped('NO_INSTALL_RECEIPT')
        else:
            before = sha256(target['path'])
            if (record := gad((cleaned := _X1520(receipt)), key)) and _X1521(record, before):
                _X1522(outcome, plugin, 'CURRENT', before)
            elif is_dict(record) and _X1523(record) and _X1524(record, before):
                skipped('OUTPUT_IN_OVERWRITE', sha256=before)
            elif exe is None:
                skipped('XEDIT_NOT_INSTALLED')
            elif ctx.game is None or nisf(_X289(ctx)):
                skipped('GAME_DATA_OR_INI_NOT_CONFIGURED')
            else:
                run_mo2_generator(ctx, exe, ['-qac', '-autoexit', '-autoload', '-D:' + str(_X215(ctx)), '-I:' + str(_X289(ctx)),
    plugin], 'xEdit Quick Auto Clean')
                if isf((overwrite := _X290(ctx, target['name']))):
                    write_json(receipt_path, {**receipt, 'quick_auto_clean': {**cleaned,
    key: (record := mkd('before_sha256 after_sha256 output overwrite_sha256 cleaned_at', before, None, 'OUTPUT_IN_OVERWRITE', sha256(overwrite), now()))}})
                    ap(outcome, {'plugin': plugin, 'status': 'UNVERIFIED', 'reason': 'OUTPUT_IN_OVERWRITE', **record})
                else:
                    write_json(receipt_path, {**receipt, 'quick_auto_clean': {**cleaned,
    key: (record := mkd('before_sha256 after_sha256 changed cleaned_at', before, (after := sha256(target['path'])), before != after, now()))}})
                    ap(outcome, {'plugin': plugin, 'status': 'RAN', **record})
    return outcome
CLEAN_MASTERS_MOD = "ModOps - Cleaned Vanilla Masters"
CLEAN_MASTERS_RECEIPT = ".modops-clean-masters.json"
def clean_masters_owned(folder): return isd(folder) and nsym(folder) and isf(folder / CLEAN_MASTERS_RECEIPT)
def clean_official_masters(ctx):
    mod = _mod(ctx, CLEAN_MASTERS_MOD)
    receipt_path = _mod(ctx, CLEAN_MASTERS_MOD, CLEAN_MASTERS_RECEIPT)
    _req(nexi(mod) or clean_masters_owned(mod), f'{CLEAN_MASTERS_MOD}: refusing to use a non-owned folder')
    masters = _X1525((receipt := _json_dict(receipt_path)))
    exe = xedit_executable(ctx)
    outcome = []
    enabled = False

    def skipped(reason, **kw):
        return ap(outcome, {'plugin': plugin, 'status': 'SKIP', 'reason': reason, **kw})
    for plugin in modops_vfs_engine.OFFICIAL_CLEAN_MASTERS:
        if (source := (_X79(ctx, plugin) if ctx.game else None)) is None or nisf(source):
            skipped('NOT_IN_GAME_DATA')
            continue
        before = sha256(source)
        copy = mod / plugin
        record = cg(masters, plugin)
        if is_dict(record) and _X291(record, before) and copy.is_file() and (sha256(copy) == _X1526(record)):
            _X1522(outcome, plugin, 'CURRENT', before)
        elif exe is None:
            skipped('XEDIT_NOT_INSTALLED')
        elif nisf(_X289(ctx)):
            skipped('GAME_DATA_OR_INI_NOT_CONFIGURED')
        else:
            mkdirs(mod)
            if nexi(mod / 'meta.ini'):
                write_text(mod / 'meta.ini', '[General]\ncategory=0\n')
            masters.pop(plugin.casefold(), None)
            write_json(receipt_path, {'schema': 'modops.clean-masters.v1', 'mod': CLEAN_MASTERS_MOD, 'masters': masters})
            _X923(source, copy)
            if not enabled:
                rows = _lines((modlist := _X1322(ctx)))
                if (idx := nx((i for i, r in enumerate(rows) if r[:1] in _QT925 and cfeq(r[1:].strip(), CLEAN_MASTERS_MOD)))) is not None:
                    rows[idx] = '+' + rows[idx][1:]
                else:
                    rows.insert(nx(((i for i, r in enumerate(rows) if _X292(r))), len(rows)), '+' + CLEAN_MASTERS_MOD)
                write_text(modlist, jnl(rows))
                enabled = True
            run_mo2_generator(ctx, exe, ['-qac', '-autoexit', '-autoload', '-D:' + str(_X215(ctx)), '-I:' + str(_X289(ctx)), plugin],
    'xEdit Quick Auto Clean (vanilla master)')
            if isf((overwrite := _X290(ctx, plugin))):
                _X914(overwrite, copy)
            record = masters[plugin.casefold()] = mkd('source_sha256 cleaned_sha256 changed cleaned_at', before, (after := sha256(copy)), before != after,
    now())
            write_json(receipt_path, {'schema': 'modops.clean-masters.v1', 'mod': CLEAN_MASTERS_MOD, 'masters': masters})
            ap(outcome, {'plugin': plugin, 'status': 'RAN', **record})
    return outcome
def reapply_priority(ctx, all_entries, fix):
    low_first, skipped = priority_order(reversed((original := _X522((present := profile_mods(ctx.profile_dir))))), all_entries)
    changed = original != (ordered := _X1527(low_first))
    if fix and changed:
        states = {n.casefold(): en for n, en in present}
        write_text(_X293(ctx), '# Generated by Dragon Break Workshop\n' + j0((('+' if cv(states, n) else '-') + n + '\n' for n in ordered)))
    return (changed, skipped)
def conflicts_report(ctx, entries, *, fixed, patches=None, skipped_patches=None, generators=None):
    catalog = load_json(ctx.catalogue)
    file_overrides = conflicts.scan_files(_mod(ctx), (active := ordered_mods(ctx.profile_dir)), _X1528(catalog))
    plugin_result = conflicts.scan_plugins(*_X4918()(ctx), active)
    proposed, skipped_priority = priority_order(active, entries)
    return _X1529('schema profile generated_at fixed mod_order proposed_mod_order skipped_priority file_overrides unexpected_file_wins plugin_issues record_conflicts record_counts selected_patches skipped_patches generators', ctx.profile, now(), bool(fixed), active, proposed, skipped_priority, file_overrides, sum_m(_X4106, file_overrides), plugin_result['issues'], plugin_result['record_conflicts'], plugin_result['record_counts'], _X93(patches
            or []), skipped_patches or [], generators or {})
def run_conflicts(ctx, entries, *, fix=False, wait_seconds=None):
    _req(isd((profile := ctx.profile_dir)) and isf(profile / 'modlist.txt'), 'MO2 profile/modlist not found')
    patches, skipped = patch_entries(ctx, [e['name'] for e in entries if isd(_mod(ctx, e['name']))])
    existing = smap(cfn, entries)
    all_entries = [*entries, *(p for p in patches if ncfnin(p, existing))]
    if not fix:
        write_json(profile / 'modops-conflicts.json', (report := conflicts_report(ctx, all_entries, fixed=False, patches=patches, skipped_patches=skipped)))
        return _log_ret('[conflicts] {} file overrides, {} record conflicts (report only)'.format(_X294(report), _X295(report)), (all_entries, report))
    require_owned_profile(ctx)
    _req(is_list((dirty := _X1530(load_json(ctx.catalogue)))), 'catalogue dirty_plugins must be a list')
    if is_list((loot_dirties := _X1531(_json_dict(_X4107(ctx))))):
        dirty = _ul([*dirty, *loot_dirties])
    locations = plugin_paths(ctx.mo2, ctx.game, ordered_mods(profile))
    (touched := [p['name'] for p in patches if nisd(_mod(ctx, p['name']))]).extend((prov for n in dirty if (prov := _X1532(locations, cf(n)))))
    ap(touched, CLEAN_MASTERS_MOD)
    snap = snapshot(ctx, mods=suniq(touched))
    try:
        if (missing := [p for p in patches if nisd(_mod(ctx, p['name']))]):
            verified = acquire(ctx, missing, wait_seconds=wait_seconds)
            for row in missing:
                install_one(ctx, row, verified[row['name']])
            write_profile(ctx, all_entries)
        changed, _ = reapply_priority(ctx, all_entries, fix=True)
        write_json(profile / 'modops-conflicts.json', (report := conflicts_report(ctx, all_entries, fixed=True, patches=patches, skipped_patches=skipped,
    generators={'priority_reordered': changed, 'clean_masters': clean_official_masters(ctx), 'xedit': run_quick_auto_clean(ctx, cf_excl(dirty,
    cfs(modops_vfs_engine.OFFICIAL_CLEAN_MASTERS)), ordered_mods(profile))})))
        discard_spent(ctx)
        return _log_ret('[conflicts] {} file overrides, {} record conflicts; {} selected catalogue patches'.format(_X294(report), _X295(report), len(patches)), (all_entries, report))
    except Exception:
        restore(snap)
        raise
def run_conflicts_command(args):
    run_conflicts((ctx := Context(args)), read_catalogue(ctx), fix=args.fix, wait_seconds=args.wait_seconds)
    return 0
def ensure_engine_part2(ctx):
    if not (archive := env("MODOPS_ENGINE_PART2_ARCHIVE")):
        return False if ctx.game and isf(_X296(ctx)) else _log_ret("[baseline] Engine Fixes Part 2 preloader absent; supply MODOPS_ENGINE_PART2_ARCHIVE and SHA256", False)
    check_hash((source := Path(archive)), _X1533(_env))
    with staging_dir(ctx.game, ".modops-engine-part2-") as out:
        extract(source, out, ctx.seven_zip)
        _req(_X19(matches := _X1534(out)), "Engine Fixes Part 2 archive must contain exactly one d3dx9_42.dll")
        if not _root_copy(matches[0], _X296(ctx)): return False
    return _log_ret("[baseline] installed verified Engine Fixes preloader in game root", True)
def _grass_safety_failure(error):
    pending = [error]
    seen = set()
    while pending:
        if id((cur := pending.pop())) not in seen:
            seen.add(id(cur))
            if isinstance(cur, modops_stability.GrassSafetyError): return True
            pending.extend(filter(None, _X4909()(cur)))
    return False
def run_scale_command(args):
    from modops_stability import baseline_status, capacity, crash_capture_preflight, disk_preflight, grass_precache, hardware_report, loot_sort, skse_scan, tune
    ctx = Context(args)
    _req((command := args.command) not in _QT46 or isd(ctx.profile_dir), 'MO2 profile does not exist')
    if command == 'tune' or (command in _QT45 and args.fix):
        require_owned_profile(ctx)
    if command == 'loot':
        modops_worldqa.restore_stale_overrides(ctx.profile_dir)
    if command == 'compat':
        plugin_gate(ctx, fix=False)
        result = modops_vfs_engine.compat(ctx, fix=args.fix)
        print(modops_vfs_engine.compat_summary(result))
        for row in (row for row in result['mods'] if _X1535(row)):
            pfm('  DOES_NOT_FIT: {}: {}', *_X4824(row))
        if args.fix:
            pfm('[compat] quarantined: {}', _X1536(result) or 'none')
        return 1 if _X1537(result) else _log_ret('[compat] reports: {}; {}'.format(_X1538(ctx), _X1539(ctx)), 0)
    if command == 'capacity':
        result = capacity(ctx, fix=args.fix)
    elif command == 'tune':
        result = go_c1(ctx) if _X297(args) else go_readback(ctx) if _X298(args) else _tune_with_runtime(ctx, fps=args.fps, vrr=args.vrr,
    dry_run=args.dry_run)
    elif command == 'skse-scan':
        result = skse_scan(ctx, fix=args.fix)
    elif command == 'loot':
        result = loot_sort(ctx, provision=_X4755(args))
        lock_lod_order(ctx)
        _wpf(ctx, 'modops-loot.json', result)
    elif command == 'grass':
        write_json(_X1540(ctx), _X4554())
        try:
            result = grass_precache(ctx, execute=args.execute, timeout_seconds=_X1542(_scale(ctx)))
        except _E_OSUBT as exc:
            if _grass_safety_failure(exc):
                raise
            result = st_r('SKIPPED', str(exc))
        result['runtime_evidence'] = 'UNVERIFIED'
        _wpf(ctx, 'modops-grass-status.json', result)
        _X1543()
        if args.execute and _X135(result, _QT44):
            return _log_ret(_jdump(result), 1)
    elif command == 'baseline':
        result = baseline_status(ctx, read_catalogue(ctx))
    elif command == 'preflight':
        result = {'hardware': hardware_report(ctx), 'disk': disk_preflight(ctx, read_catalogue(ctx)), 'crash_capture': crash_capture_preflight(ctx)}
    else:
        raise ModopsError('unknown stability command')
    print(_jdump(result))
    return 1 if command == 'capacity' and _X1544(result) or (command == 'baseline' and _X1545(result)) or (command == 'tune'
    and _X298(args) and _X252(result)) or (command == 'tune' and _X297(args) and _X299(result)) else 0
def _conflict_patch_rows(ctx, plugins, mod=None, own=None, *, append_mod=False):
    mod = mod or cp.MOD_NAME
    name = mod.casefold()
    rows = _lines(modlist) if isf((modlist := ((profile := ctx.profile_dir) / 'modlist.txt'))) else []

    def is_mine(l):
        return l[:1] in '+-' and _scf(l[1:]) == name
    mine = [(i, l) for i, l in enumerate(rows) if is_mine(l)]
    enabled = bool(plugins) and (not mine or _X268(_X164(mine)))
    mod_rows = [l for i, l in enumerate(rows) if not is_mine(l) or (plugins and i == _X300(mine))]
    if plugins and (not mine):
        ap(mod_rows, '+' + mod) if append_mod else mod_rows.insert(nx(((i for i, l in enumerate(mod_rows) if _X292(l))), len(mod_rows)), '+' + mod)
    updates = {'modlist.txt': mod_rows}
    ours = cfs(plugins) | (own or {cp.part_name(n).casefold() for n in _X1546()})
    for filename, star in _QT43:
        path = profile / filename
        kept = [l for l in (_lines(path) if isf(path) else []) if _row_key(l) not in ours]
        if enabled:

            def tail_row(l):
                return _scf(_X4606(l)).startswith(_PATCH_TAIL_PREFIXES)
            idxs = [i for i, l in enumerate(kept) if _is_row(l)]
            tail = last(normal) + 1 if (normal := [i for i in idxs if not tail_row(kept[i])]) else nx(((i for i in idxs if tail_row(kept[i]))), len(kept))
            kept[tail:tail] = [star + p for p in plugins]
        updates[filename] = kept
    for filename, lines in updates.items():
        text = jnl(lines)
        path = profile / filename
        if nisf(path) or rtext_s(path) != text:
            write_text(path, text)
    return enabled
def retire_leveled_merge(ctx):
    import modops_leveled as lv
    folder = _mod(ctx, lv.MOD_NAME)
    plugin = _X4756(lv)
    profile = ctx.profile_dir
    profile_files = _QT41
    rows_present = any(((p := (profile / fn)).is_file() and any((cfin(_X4708(l), (_X1547(lv), plugin)) for l
    in _lines(p))) for fn in profile_files))
    owned = bool(_owned_receipt(folder, *_X4919()(lv)))
    if isd(folder) and nsym(folder) and (not owned):
        pfm('[conflict-patch] {} is not an owned folder; left in place', lv.MOD_NAME)
    if not (owned or rows_present):
        return False
    if owned:
        snapshot(ctx, mods=[lv.MOD_NAME])
        _rmtree(folder)
    for fn in profile_files:
        if isf((path := (profile / fn))):
            lines = _lines(path)
            target = _X1547(lv) if fn == 'modlist.txt' else plugin
            if (kept := [l for l in lines if not (_is_row(l) and _scf(_X4640(l)) == target)]) != lines:
                write_text(path, jnl(kept))
    for stale in _QT42:
        unlink_ok(profile / stale)
    return _log_ret(f'[conflict-patch] retired the old {lv.MOD_NAME} mod and plugin', True)
def generate_conflict_patch(ctx, entries=None):
    import modops_bashtags as bt
    switch = _X1548(_X10(as_dict(_cat_dict(ctx))))
    receipt = _owned_receipt((output := _mod(ctx, cp.MOD_NAME)), *_X4919()(cp), strict=True)
    if _dry(ctx):
        return _log_ret('[conflict-patch] dry run; skipped', {'status': 'DRY_RUN'})
    retire_leveled_merge(ctx)
    if switch is False:
        if isd(output):
            _rmtree(output)
        _conflict_patch_rows(ctx, [])
        return _log_ret('[conflict-patch] disabled by scale.conflict_patch', {'status': 'DISABLED'})
    visible = conflicts.plugin_paths(ctx.mo2, ctx.game, (enabled := cf_excl(conflicts.ordered_mods(ctx.profile_dir), {cp.MOD_NAME.casefold(),
        modops_lod.LOD_PATCH_MOD.casefold(), tr.CHT_OVERRIDES_MOD.casefold()})))
    skip_own = {cp.part_name(n).casefold() for n in _X1546()} | {modops_lod.LOD_PATCH_ESP.casefold(), tr.CHT_OVERRIDES_ESP.casefold()}
    active = cf_excl(tr.active_plugins(ctx.profile_dir), skip_own)
    names = []
    seen = set()
    for plugin in (plugin for plugin in [*BASE_MASTERS, *active] if cfnin(plugin, seen)):
        seen.add(plugin.casefold())
        ap(names, plugin)
    order = [p for p in conflicts.effective_load_order(names, visible, implicit=tr._implicit_plugins(ctx)) if cfin(p, visible) and cfnin(p, skip_own)]
    masterlist = masterlist_sha = None
    pin_info = {}
    pin = modops_stability.LOOT_MASTERLIST_PIN
    ml_real = ga(bt.load_masterlist, '__module__') == 'modops_bashtags'
    def _ml_fail(exc): pfm('[conflict-patch] masterlist not used: {}: {}', ename(exc), exc)
    if isf((mpath := _X302(ctx))):
        if ml_real:
            if cfeq((d := hash_file(mpath)), _X1549(pin)):
                masterlist_sha = d
            else:
                pfm('[conflict-patch] masterlist not used: MasterlistError: masterlist sha256 {} does not match the pin {}', d, pin['sha256'])
        else:
            try:
                masterlist_sha = (masterlist := bt.load_masterlist(mpath, pin['sha256'])).sha256
            except (bt.MasterlistError, OSError, ValueError, KeyError) as exc:
                _ml_fail(exc)
    if masterlist_sha and _X1550((pin_info := cp.masterlist_pin_info(pin))):
        pfm('[conflict-patch] warning: masterlist pin is {} day(s) old', pin_info['age_days'])
    before = dict((hashes := _json_dict((cache_file := _X1551(ctx)))))
    generated = set(conflicts.generator_owners(_mod(ctx), mods=enabled)) | set(conflicts.GENERATOR_PLUGIN_NAMES) | {p.casefold() for p in order if _X303(p)} | (lod_excl := {'dyndolod.esm', 'dyndolod.esp', 'occlusion.esp', 'modops_lod_patch.esp', tr.CHT_OVERRIDES_ESP.casefold()})
    vfs_roots = _X1527((data_roots := (([_X215(ctx)] if (_z0 := _X48(ctx)) else []) + [_mod(ctx, m) for m in enabled])))
    excluded = {g for g in generated if _X304(g)} | lod_excl
    listed = lflt(is_text, _X101(receipt))
    marks_cp = _json_dict(_X1552(ctx))
    stale_mark = _X4108(ctx) and _X1553(marks_cp)
    fast_fp = cp.fingerprint(order, visible, masterlist_sha, switch is not False, cache=hashes, exclusions=excluded, roots=vfs_roots)

    def _current_if_intact(probes=None):
        if nisd(output):
            return
        stray = [p.name for p in output.iterdir() if isf(p) and _suf(p) in _PLUGIN_EXTS and (p.name not in listed)]
        files = _X1554(receipt)
        if not ((not stray and files.keys() >= {*listed} and all((isf(output / p) and sha256(output / p) == h for p, h in files.items()))) and (listed
            or _X305(receipt, []))):
            return
        upd = {}
        if _X1555(receipt, pin_info):
            upd['masterlist'] = pin_info
        if ml_real and _X1556(receipt, fast_fp):
            upd['fast_fp'] = fast_fp
        if ml_real and probes is not None and _X1557(receipt, probes):
            upd['tag_probes'] = probes
        if upd:
            receipt.update(upd)
            write_json(output / cp.RECEIPT_NAME, receipt)
        if listed:
            _conflict_patch_rows(ctx, listed)
            pfm('[conflict-patch] current: {} record(s) in {} plugin(s)', _X306(receipt), len(listed))
            return record_tool(ctx, 'conflict-patch', 'CURRENT', 'inputs and plugin hashes unchanged', ret={'status': 'CURRENT', 'records': _X306(receipt), 'masterlist': pin_info})
        _conflict_patch_rows(ctx, [])
        _X1558()
        return record_tool(ctx, 'conflict-patch', 'CURRENT', 'inputs unchanged; nothing to patch', ret={'status': 'CURRENT', 'records': 0,
            'masterlist': pin_info})
    def _mv(): return sorted(pn_of(k) for k in {**before, **hashes} if gne(before, k, hashes.get(k)))
    if ml_real and (not stale_mark) and _X1559(receipt, fast_fp) and cp.probes_match(_X1560(receipt), data_roots, _z0):
        if _mv():
            write_json(cache_file, hashes)
        if (cur := _current_if_intact()) is not None:
            return cur
    if masterlist is None and masterlist_sha and isf(mpath):
        try:
            import modops_compat_patches as _cmp
            masterlist = _cmp._load_masterlist(mpath, pin['sha256'], _X307(ctx) if _X134(ctx) else None)
        except (bt.MasterlistError, OSError, ValueError, KeyError) as exc:
            _ml_fail(exc)
    fingerprint = cp.fingerprint(order, visible, masterlist_sha, switch is not False, cache=hashes, exclusions=excluded, tags=(tagger := cp.Tagger(order,
        visible, masterlist, (facts := cp.RecordingFacts(data_roots, _z0)))).tags, roots=vfs_roots)
    if (moved := _mv()):
        write_json(cache_file, hashes)
    if not stale_mark and _X308(receipt, fingerprint) and ((cur := _current_if_intact(facts.probes)) is not None):
        return cur
    record_tool(ctx, 'conflict-patch', 'RAN', 'no receipt' if not receipt else ('{} input(s) changed, first: {}'.format(len(moved),
        moved[0]) if moved else 'load order, rules or Bash Tags changed') if _X309(receipt, fingerprint) else 'output missing or changed')
    _X1561((summary := cp.summarize((result := cp.run(cf_excl(order, lod_excl), visible, generated, tagger.tags)))),
        {'configured': len((fix_rows := _X4109(result))), 'skipped': len((fix_skipped := _X4110(fix_rows, cp.FIX_SKIPPED))),
        'invariant': not fix_skipped}, pin_info)
    owner_type = _X1562(result, cp.type_lookup(_X310(result)))
    data_parts = [(info['name'], data, info) for num, items in enumerate(result['parts'], 1) for data, info in (cp.build_plugin(items, order, visible, num),)]
    summary['masters'] = {n: _X311(info) for n, _d, info in data_parts}

    def hide():
        if (text := cp.hidden_ini(_X1563(result))):
            write_text(output / 'BaseObjectSwapper/ModOps - Conflict Patch_SWAP.ini', text)
        return _tree_hashes(output)
    if not data_parts:
        if isd(output):
            _rmtree(output)
        output.mkdir(parents=True)
        files = hide()
        write_json(output / cp.RECEIPT_NAME, mkd('schema mod fingerprint fast_fp tag_probes masterlist plugins files records summary', cp.RECEIPT_SCHEMA,
            cp.MOD_NAME, fingerprint, fast_fp, facts.probes, pin_info, [], files, 0, summary))
        _wpf(ctx, 'modops-conflict-patch.json', summary)
        _conflict_patch_rows(ctx, [])
        return _log_ret('[conflict-patch] nothing to patch; no plugin', {'status': 'EMPTY', 'records': 0, 'masterlist': pin_info})
    with inherited_temp_dir(ctx.mo2, '.modops-cpatch-') as temp:
        for name, data, info in data_parts:
            (staged := Path(temp, name)).write_bytes(data)
            cp.validate_plugin(staged, info, order, visible, owner_type, meta=_X310(result), roots=cp._vfs_roots(tagger),
                tables=_X1564(result))
        if isd(output):
            _rmtree(output)
        output.mkdir(parents=True)
        for name, _d, _i in data_parts:
            _X923(Path(temp, name), output / name)
        files = hide()
    write_json(output / cp.RECEIPT_NAME, mkd('schema mod fingerprint fast_fp tag_probes masterlist plugins files records summary', cp.RECEIPT_SCHEMA,
        cp.MOD_NAME, fingerprint, fast_fp, facts.probes, pin_info, (names_out := [n for n, _d,
        _i in data_parts]), files, (records := sum((info['records'] for _n, _d, info in data_parts))), summary))
    _conflict_patch_rows(ctx, names_out)
    _wpf(ctx, 'modops-conflict-patch.json', summary)
    return _log_ret('[conflict-patch] generated: {} record(s), {} plugin(s); {} skipped{}'.format(records, len(names_out), summary['skipped'],
        f"; masterlist pin {pin_info['age_days']} day(s) old" if _X1565(pin_info) else ''), {'status': 'GENERATED', 'records': records, 'masterlist': pin_info})
def go_conflict_patch(ctx, entries=None):
    try:
        result = generate_conflict_patch(ctx, entries)
    except Exception as exc:
        pfm('[conflict-patch] warning: patch failed: {}: {}', ename(exc), exc)
        try:
            if _deactivate_plugins(ctx.profile_dir, {cp.part_name(n).casefold() for n in _X1546()}):
                _X1566()
        except Exception as err:
            pfm('[conflict-patch] warning: could not deactivate the plugin(s): {}', err)
        _fail_tool(ctx, 'conflict_patch')
        result = st_r('FAILED', str(exc))
    if (report := _rep(ctx)) is not None and is_dict(result):
        report['conflict_patch'] = {'status': _X17(result), 'fingerprint': _X1567(read_json_or(_mod(ctx, cp.MOD_NAME, cp.RECEIPT_NAME), {}))}
    return result
def go_classic_mcm(ctx):
    import modops_classic_mcm as cm
    if _dry(ctx):
        return _log_ret('[classic-mcm] dry run; skipped', {'status': 'DRY_RUN'})
    folder = _mod(ctx, cm.CLASSIC_MOD_NAME)
    data = None
    active = cf_excl(tr.active_plugins(ctx.profile_dir), (own := {_X4757(cm)}))
    wanted = [{**g, 'formid': i16(g['formid'])} for row in load_json(ROOT / 'config/runtime-settings-presets.json')['classic_papyrus_mcms'] for g in _X1568(row) if cfin(g['master'], cfs(active))]
    try:
        if wanted:
            visible = conflicts.plugin_paths(ctx.mo2, ctx.game, conflicts.ordered_mods(ctx.profile_dir))
            data = cm.compile_classic_glob_espfe(SimpleNamespace(load_order=active), {'globals': wanted}, read_master=lambda n: rbytes(_X1569(visible,
                n.casefold())), dry_run=True)['bytes']
    except Exception as exc:
        pfm('[classic-mcm] warning: {}: {}; plugin removed', ename(exc), exc)
    if (status := ('OFF' if not data else 'CURRENT' if isf((esp := (folder / cm.CLASSIC_ESP_NAME))) and esp.read_bytes()
        == data else 'GENERATED')) == 'GENERATED':
        cm._commit(folder, {cm.CLASSIC_ESP_NAME: data})
    elif status == 'OFF':
        if isd(folder):
            unlink_ok(folder / cm.CLASSIC_ESP_NAME)
        elif _X9(ctx) and isf(ctx.catalogue) and (cat := load_json(ctx.catalogue)) and any((is_dict(e) and cfeq(_X47(e),
            cm.CLASSIC_MOD_NAME) for e in _X1570(cat) or ())):
            mkdirs(folder)
    _conflict_patch_rows(ctx, [cm.CLASSIC_ESP_NAME] if data else [], cm.CLASSIC_MOD_NAME, own, append_mod=True)
    return _log_ret('[classic-mcm] {}: {} global override(s)'.format(status, (count := (len(wanted) if data else 0))), {'status': status, 'globals': count})
CHT_FILL_RECEIPT = ".modops-cht-fill.json"
CHT_FILL_PARK = "parked-cht-fill"
def park_rebuilt_cht_fill(ctx, snap):
    park = Path(backup, CHT_FILL_PARK) if (backup := _X312(ctx)) else None
    rec = nx((r for r in _X313(load_json(_X314(snap))) if _X315(r) and cfeq(_X1571(r), tr.FILL_MOD)))
    folder = _mod(ctx, tr.FILL_MOD)
    if park is None or rec is None or _X203(rec) or (not _generator_output_current(folder)):
        return
    reports = _X1572((receipt := load_json(folder / CHT_FILL_RECEIPT)))
    reports_dir = _X1573(ctx)
    if _X316(receipt) or ndict(reports) or set(reports) != set(CHT_FILL_REPORTS) or any((nisf(reports_dir / n) or sha256(reports_dir / n)
        != d for n, d in reports.items())):
        return
    for path in filter(exi, ((stage := _X198(park)), park)):
        _rmtree(path)
    (stage / 'reports').mkdir(parents=True)
    for report in CHT_FILL_REPORTS:
        _X923(reports_dir / report, _X4111(stage, report))
    _X1214(folder, stage / 'output')
    _X914(stage, park)
    return park
def _face_forward_plugins(ctx, faceforward):
    return ([p.strip() for p in raw if is_text(p) and p.strip()] if is_list((raw := _X317(read_json_or(_mod(ctx, faceforward.MOD, faceforward.RECEIPT))))) else []) or [faceforward.PLUGIN]
def generate_cht_fill(ctx):
    _c6 = ctx.game
    _c7 = ctx.mo2
    import copy, modops_closure, modops_faceforward as _ff, modops_model_translate as model_translate, modops_owner_terms
    from modops_stability import FULL_LIMIT, LIGHT_LIMIT
    output = _mod(ctx, tr.FILL_MOD)
    schema = 'modops.cht-fill-receipt.v1'
    _ban(_is_link((reports_dir := _X1573(ctx))), 'CHT report directory must not be a link')
    _req(nexi(reports_dir) or isd(reports_dir), 'CHT report path is not a directory')
    for rep in CHT_FILL_REPORTS:
        p = reports_dir / rep
        _req(nsym(p) and (nexi(p) or isf(p)), f'unsafe CHT report path: {p}')
    receipt = _owned_receipt(output, CHT_FILL_RECEIPT, schema, (name := tr.FILL_MOD), strict=True)
    originals = {n: p.read_bytes() if isf((p := _pf(ctx, n))) else None for n in _QT41}
    old_names = ({ncf(p) for p in output.iterdir() if p.is_file() and _X1265(p.suffix)} if output.is_dir() else set()) | {cf(p) for p in _X101(receipt) if is_text(p)}

    def raw_lines(n):
        return _X4630(originals[n]) if vok(originals, n) else []
    mod_lines = [l for l in raw_lines('modlist.txt') if _mod_key(l) != name.casefold()]

    def strip_old(rows):
        return [l for l in rows if _row_key(l) not in old_names]
    plugin_lines = strip_old(raw_lines('plugins.txt'))
    load_lines = strip_old(raw_lines('loadorder.txt'))
    with inherited_temp_dir(_c7, '.modops-cht-') as temp:
        temp = Path(temp)
        view = copy.copy(ctx)
        view.profile_dir = temp / 'profile'
        _X4758(view)
        ff_plugins = _face_forward_plugins(ctx, _ff) if (ff_owned := _ff.owned(_mod(ctx, _ff.MOD))) else []
        drop_keys = cfs((view_drop := ([_ff.MOD] if (ff_deps_cht := (ff_owned and any((_X318(m) for fn in ff_plugins if isf((fp := _mod(ctx, _ff.MOD, fn))) for m in plugin_masters(fp))))) else [])))
        write_text(_X293(view), jnl((l for l in mod_lines if _mod_key(l) not in drop_keys)))
        ff_tail_keys = cfs(ff_plugins) & (synth_only := (cfs(ff_plugins) - set(conflicts.plugin_paths(_c7, _c6,
            conflicts.ordered_mods(view.profile_dir))) if view_drop else set()))
        for fn, rows in (('plugins.txt', (view_plugins := [l for l in plugin_lines if _row_key(l) not in synth_only])), ('loadorder.txt',
            (view_load := [l for l in load_lines if _row_key(l) not in synth_only]))):
            write_text(pf(view, fn), jnl(rows))
        for fn in ('Skyrim.ini', 'SkyrimCustom.ini', 'initweaks.ini', tr.STALE_RECEIPT):
            if isf((src := _pf(ctx, fn))):
                _X923(src, pf(view, fn))
        enabled = conflicts.ordered_mods(view.profile_dir)
        active = tr.active_plugins(view.profile_dir)
        visible = conflicts.plugin_paths(_c7, _c6, enabled)
        official = implicit_game_plugins(ctx)
        listed = smap(_row_key, view_plugins)
        implicit = {p.casefold() for p in official if cfnin(p, listed) and cfin(p, visible)}
        if (extras := [p for p in official if cfin(p, implicit) and cfnin(p, cfs(BASE_MASTERS))]):
            write_text(_X264(view), jnl([*('*' + p for p in extras), *view_plugins]))
        try:
            model_translate.sync_hand_dictionary(ctx, ctx.profile_dir, ROOT / 'config/cht-dictionary.json')
        except Exception as exc:
            print('[cht] hand dictionary sync skipped: ' + ename(exc))
        dictionary = learned if isf((learned := pf(ctx, model_translate.LEARNED_FILE))) else ROOT / 'config/cht-dictionary.json'
        view.official_cache = ctx.profile_dir / model_translate.OFFICIAL_FILE
        ini_inputs = _X1574((pipeline_inputs := tr.cht_pipeline_inputs(view, dictionary_path=dictionary)))
        for fn in _QT40:
            if (tmp_ini := str(pf(view, fn))) in ini_inputs:
                ini_inputs[str(_pf(ctx, fn))] = ini_inputs.pop(tmp_ini)
        known_h = {**_X320(pipeline_inputs), **{it['source']: it['sha256'] for ch in _X1575(pipeline_inputs).values() for it in ch if _X20(it)}}
        paths = {}
        pending = {}

        def add(label, p):
            if (h := known_h.get(str(p))) is not None:
                paths[label] = h
            else:
                pending[label] = p
        for label, folder in ((label, folder) for label, folder in ([('Data', _X215(ctx))] if _c6 else []) + [('mods/' + m, _mod(ctx,
            m)) for m in enabled] if folder.is_dir()):
            for p in (p for p in sdir(folder) if isf(p) and _suf(p) in _PLUGIN_EXTS):
                add('{}/{}'.format(label, p.name), p)
        for chain in tr.resource_providers(_c7, enabled).values():
            for mod, p in chain:
                add('overwrite/%s' % relp(p, _X132(ctx)) if mod == '(overwrite)' else 'mods/%s/%s' % (mod, relp(p, mp(ctx, mod))), p)
        add('dictionary', dictionary)
        if _c6:
            add('game/Skyrim.ccc', _X49(ctx))
        for module in (tr, conflicts, modops_closure, modops_owner_terms, modops_lstring, modops_vfs_engine):
            add('implementation/' + pn_of(module.__file__), Path(module.__file__))
        add('config/cht-japanese-source.json', tr.JAPANESE_SOURCE_PATH)
        add('profile/' + model_translate.OFFICIAL_FILE, _pf(ctx, model_translate.OFFICIAL_FILE))
        if pending:
            paths.update(zip(pending, _sha256_many(pending.values())))
        fingerprint = sha256_json((inputs := mkd('profile output_path enabled_low_first active_plugins implicit_game_plugins files pipeline conflict_patch',
            ctx.profile, str(output.resolve()), pipeline_inputs['enabled_low_first'], suniq(active), cf_keep(official,
                implicit), paths, pipeline_inputs, tr.conflict_patch_inputs(visible, active))))
        norm = (cf) if is_nt() else lambda s: s
        valid_names = {tr.FILL_NAME.casefold()} | {'{} - {}.esp'.format(pstem(tr.FILL_NAME), lbl).casefold() for a in (*active,
            *official) for lbl in (pstem(a), a)}

        def cache_ok(rec, root, rep_root):
            expected, plgs, rep_exp = _X1576(rec)
            if not (is_dict(expected) and expected and is_list(plgs) and is_dict(rep_exp) and (set(rep_exp) == set(CHT_FILL_REPORTS)) and allm(is_text,
                expected) and allm(is_text, plgs) and _plain_dir(root) and _plain_dir(rep_root)) or amap(_is_link, (*(ents := _X1015(root)),
                    *grglob(rep_root))):
                return False
            keep = [(k, p) for p in ents if isf(p) and (k := norm(relp(p, root))) not in (CHT_FILL_RECEIPT, 'meta.ini')]
            actual = dict(zip((k for k, _ in keep), _sha256_many((p for _, p in keep))))
            exp_n = {norm(k): v for k, v in expected.items()}
            ps = smap(norm, plgs)
            if not (leq(exp_n, len(expected)) and actual == exp_n and leq(ps, len(plgs)) and all((pn_of(p) == p and cfin(p, valid_names) and (cfeq(p,
                tr.FILL_NAME.casefold()) if _X19(plgs) else cfne(p, tr.FILL_NAME.casefold())) for p in plgs)) and (ps == {k for k in actual if '/' not in k
                    and cf_end(k, _QT926)}) and all((k in ps or (ps and k == norm(tr.SOURCE_RECEIPT_NAME)) or nx(((cf_end(k, tuple(e)) for p,
                        e in _CHT_RES_EXTS if cf_start(k, p))), '/' not in k and _X4112(k)) for k in actual)) and all(((rep_root / p).is_file()
                            and sha256(rep_root / p) == d for p, d in rep_exp.items()))):
                return False
            try:
                sf = load_json(rep_root / 'cht-fill-summary.json')['fill']
                s_plg = [_X319(r).name for r in sf['files']]
                s_res = sf['resource_files']
                sr_ok = not s_plg or (is_dict((sr := load_json(root / tr.SOURCE_RECEIPT_NAME))) and _X21(sr, tr.SOURCE_RECEIPT_SCHEMA)
                    and is_dict((fills := _X1577(sr))) and leq(fills, len(ps)) and (smap(norm, fills) == ps) and all((is_dict(v) and _X44(v)
                        and _X139(v, actual.get(norm(p))) for p, v in fills.items())))
                return s_plg == plgs and sr_ok and (smap(norm, s_plg) | {norm(r['relative']) for r in s_res}
                    | ({norm(tr.SOURCE_RECEIPT_NAME)} if s_plg else set()) == set(actual)) and all((geq(actual, norm(r['relative']),
                        _X20(r)) for r in s_res))
            except _E_OVKTA:
                return False
        cached = not (stale_mark := (is_dict((mark_cht := _rpf(ctx, 'modops-tool-marks.json', {}))) and bool(mark_cht) and _X1578(mark_cht))) and _X308(receipt, fingerprint) and cache_ok(receipt, output, reports_dir)
        was = _X1579(receipt)

        def diff(old, new):
            return [k for k in sorted({*old, *new}) if sha256_json(old.get(k)) != sha256_json(new.get(k))]
        why = _X1126(('changed %s: ' % label + jc(ks[:8]) + (' (+%s more)' % (len(ks) - 8) if _X220(ks) else '') for label, ks in (('keys', diff(was,
            inputs)), ('files', diff(_X320(was), paths))) if ks))
        record_tool(ctx, 'CHT fill', 'CURRENT' if cached else 'RAN',
            'inputs and output files unchanged' if cached else 'tour repair requested' if stale_mark else 'no receipt' if _X316(receipt) else 'input fingerprint changed; ' + why if _X309(receipt, fingerprint) else 'output missing or changed')
        parked = None
        if not cached and (not stale_mark) and (bkp := _X312(ctx)) and _plain_dir(Path(bkp)) and _plain_dir((pdir := Path(bkp,
            CHT_FILL_PARK))) and _plain_dir((pout := (pdir / 'output'))) and _plain_dir((prep_dir := (pdir / 'reports'))) and (not _is_link(pout / CHT_FILL_RECEIPT)):
            with _sup(OSError, ValueError, AttributeError):
                if _X21(prec := load_json(pout / CHT_FILL_RECEIPT), schema) and _X22(prec, name) and _X308(prec, fingerprint) and cache_ok(prec, pout, prep_dir):
                    parked = prec
        package = temp / 'package'
        if cached:
            plugins = receipt['plugins']
            candidate = output
        elif parked is not None:
            _X1214((park := bk_p(ctx, CHT_FILL_PARK)) / 'output', package, ignore=lambda f, ns: [n for n in ns if norm(n) in (CHT_FILL_RECEIPT,
                'meta.ini')] if Path(f) == park / 'output' else [])
            _X1214(park / 'reports', (reports := (temp / 'reports')))
            plugins = _X1580(parked)
            candidate = package
        else:
            result = tr.cht_pipeline(view, out_dir=(work := (temp / 'pipeline')), dictionary_path=dictionary)
            package.mkdir()
            plugins = []
            destinations = set()
            fill_root = work / 'fill'

            def copy_fill(source_path, relative):
                _req(is_text(relative) and relative and ('\\' not in relative) and nany((not part or part in _QT907 or _X1581(part, -1)
                    or any((c in '<>:"|?*' or ord(c) < 32 for c in part)) for part in sp_s(relative))), 'CHT pipeline returned an unsafe fill path')
                parts = sp_s(relative)
                _req((key := relative.casefold()) != CHT_FILL_RECEIPT.casefold() and nsw(key, CHT_FILL_RECEIPT.casefold() + '/') and nany((key == o
                    or key.startswith(o + '/') or o.startswith(key + '/') for o in destinations)), 'CHT pipeline returned duplicate fill paths')
                _req(Path(source_path) == (source := fill_root.joinpath(*parts)), 'CHT pipeline returned an unsafe fill path')
                _ban(_is_link(work), 'CHT pipeline returned a linked fill path')
                cur = fill_root
                for part in ('', *parts):
                    cur = cur / part if part else cur
                    _ban(_is_link(cur), 'CHT pipeline returned a linked fill path')
                _req(isf(source), 'CHT pipeline returned a missing fill file')
                mkdirp((target := package.joinpath(*parts)))
                _X923(source, target)
                destinations.add(key)
                return target
            for row in _X321(result):
                _req((src := _X319(row)).parent == fill_root and _suf(src) == '.esp', 'CHT pipeline returned an unsafe fill path')
                copy_fill(row['path'], src.name)
                ap(plugins, src.name)
            for row in _X1582(result):
                _req(_X4825(row, sha256(copy_fill(*_X4893(row)))), 'CHT pipeline returned a damaged resource')
            if isf(fill_root / tr.SOURCE_RECEIPT_NAME):
                copy_fill(fill_root / tr.SOURCE_RECEIPT_NAME, tr.SOURCE_RECEIPT_NAME)
            (reports := (temp / 'reports')).mkdir()
            for rep in CHT_FILL_REPORTS:
                _X923(work / rep, reports / rep)
            summary = load_json((summary_path := (reports / 'cht-fill-summary.json')))
            for kind in _QT39:
                rows = _X322(summary, kind)
                _req(leq(rows, len((expected_rows := _X322(result, kind)))), 'CHT pipeline report does not match its output')
                for row, exp in zip(rows, expected_rows):
                    _req(_X1583(row, exp['path']) and (kind != 'resource_files' or _X1584(row, exp['relative'])),
                        'CHT pipeline report does not match its output')
                    row['path'] = str(output / (_X319(row).name if kind == 'files' else row['relative']))
            write_json(summary_path, summary)
            candidate = package
        positions = {_X4709(l): i for i, l in enumerate(load_lines) if _is_row(l)}
        _req(leq(set((active_keys := cfl(active))), len(active_keys)) and all_in(active_keys, positions) and ([positions[k] for k in active_keys]
            == sorted((positions[k] for k in active_keys))), 'active plugins and loadorder disagree')
        seen, loc_masters = set(), set()
        full = light = 0
        base_keys = cfs(official)
        active_positions = {p: i for i, p in enumerate(active_keys)}
        for plugin in [*(p for p in official if cfin(p, implicit) or cfin(p, active_keys)), *(p for p in active if cfnin(p, base_keys))]:
            key = plugin.casefold()
            _req((item := visible.get(plugin.casefold())) is not None, f'active plugin not found: {plugin}')
            header = tr.plugin_header(item['path'])
            _req(nany((cfnin(m, seen) or (key in active_positions and cfin(m, active_positions) and vge(active_positions, m.casefold(),
                active_positions[key])) for m in header['masters'])), f'active master order invalid: {plugin}')
            seen.add(key)
            if header['localized']: loc_masters.add(key)
            if _suf(item['path']) == '.esl' or header['esl']:
                light += 1
            else:
                full += 1
        for plugin in plugins:
            _req(pn_of(plugin) == plugin and cfnin(plugin, visible), f'fill plugin collides with an existing plugin: {plugin}')
            header = tr.plugin_header(candidate / plugin)
            _req(header['esl'] and (_X323(header) or any_cfin(header['masters'], loc_masters)) and all_cfin(header['masters'], seen),
                f'fill plugin has invalid flags or inactive masters: {plugin}')
            if header['localized']:
                fstem = pstem(plugin)
                _req(all(isf(candidate / 'Strings/{}_{}.{}'.format(fstem, lg, k)) for lg in _QT5203 for k in tr._LOC_STR_KINDS),
                    f'localized fill plugin missing companion string tables: {plugin}')
            seen.add(plugin.casefold())
            light += 1
        _req(full <= FULL_LIMIT and light <= LIGHT_LIMIT, 'CHT fill exceeds plugin capacity: full={}, light={}'.format(full, light))
        if not cached:
            write_json(package / CHT_FILL_RECEIPT, mkd('schema mod fingerprint inputs plugins outputs report_outputs', schema, name, fingerprint, inputs,
                plugins, _tree_hashes(package), {p: sha256(reports / p) for p in CHT_FILL_REPORTS}))
        first_sep = nx((l.strip()[1:] for l in mod_lines if _X324(_mod_key(l))))
        generated = _X325(LABELS := modops_sort.LABELS) - 1
        new_separator = None
        updated_mods = list(mod_lines)
        join_first = first_sep is not None and first_sep.startswith(tuple((sub2(LABELS['themes'], generated,
            k) for k in _QT927))) and _separator_managed(_mod(ctx, first_sep))
        if (ff_mod_rows := ([ff_first.strip()] if (ff_first := (nx((l for l in updated_mods if _mod_key(l) == _X1303(_ff))) if ff_deps_cht else None))
            and _X4644(ff_first) else [])):
            updated_mods = [l for l in updated_mods if _mod_key(l) != _X1303(_ff)]
        head_idx = nx(((i for i, l in enumerate(updated_mods) if _is_row(l))), len(updated_mods))
        if join_first:
            updated_mods[head_idx:head_idx] = [*ff_mod_rows, '+' + name]
        else:
            new_separator, _ = _separator_folder(ctx, (generated, ''), smap(_low, _mod(ctx).iterdir()) | {*map(_mod_key, mod_lines)})
            updated_mods[head_idx:head_idx] = [*ff_mod_rows, '+' + name, '-' + new_separator.name]

        def tail_rows(rows):
            return [l for l in rows if _row_key(l) in ff_tail_keys]
        profile_updates = {'modlist.txt': jnl(updated_mods), 'plugins.txt': jnl([*view_plugins, *('*' + p for p in plugins), *tail_rows(plugin_lines)]), 'loadorder.txt': jnl([*view_load, *plugins, *tail_rows(load_lines)])}
        report_originals = {} if cached else {p: (reports_dir / p).read_bytes() if isf(reports_dir / p) else None for p in CHT_FILL_REPORTS}
        reports_existed = isd(reports_dir)
        previous = temp / 'previous'
        moved = published = False
        swap_mode = None
        try:
            if not cached:
                swap_mode = _swap_fill_dir(output, package, previous) if (existed := exi(output)) else 'swap'
                moved = existed and swap_mode == 'swap'
                if swap_mode == 'swap':
                    package.rename(output)
                published = True
                mkdirs(reports_dir)
                for rep in CHT_FILL_REPORTS:
                    write_text(reports_dir / rep, rtext(reports / rep))
                check_cht_fill_receipt(output, 'after-update')
            for fn, text in profile_updates.items():
                write_text(_pf(ctx, fn), text)
        except BaseException:
            if new_separator is not None:
                _rmtree(new_separator)
            for rep, data in report_originals.items():
                p = reports_dir / rep
                if data is None:
                    unlink_ok(p)
                else:
                    mkdirp(p)
                    p.write_bytes(data)
            if not reports_existed and isd(reports_dir) and _X4618(reports_dir):
                reports_dir.rmdir()
            if published:
                _sync_fill_dir(previous, output) if swap_mode == 'inplace' else _rmtree(output)
            if moved:
                previous.rename(output)
            for fn, data in originals.items():
                p = _pf(ctx, fn)
                unlink_ok(p) if data is None else p.write_bytes(data)
            raise
        if (backup := _X312(ctx)) and exi((park_dir := Path(backup, CHT_FILL_PARK))):
            _rmtree(park_dir)
        if not cached and parked is None and (after := _X1585(result)) is not None:
            def _rp(p): return output / p.relative_to(fill_root) if isinstance(p, Path) and p.is_relative_to(fill_root) else p
            _X1586(after.__dict__,
                ctx, {k: (m, _rp(p)) for k, (m, p) in _X4790(after)},
                {k: [(m, _rp(p)) for m, p in ch] for k, ch in _X2848(after)},
                {k: _rp(p) for k, p in _X4805(after)}, {k: _rp(p) for k, p in _X4795(after)})
            for row in after.parsed: row['path'] = _rp(row['path'])
            ctx._cht_verified_scan = (_X1587(lambda: modops_rules.decide(ctx, 'final_scan', None, lang=_X7(ctx))[0], Exception), after, after.validated_targets)
        _CHT_FOLDER_CACHE.clear()
        return _log_ret('[cht] {}: {} fill plugin(s)'.format('current' if cached else 'reused parked' if parked is not None else 'generated', len(plugins)),
            {'cached': cached, 'plugins': plugins})
_WINDOWS_DEVICE_NAMES = frozenset(n.casefold() for n in _ARCHIVE_RESERVED_NAMES if n.isascii())
def _fill_output_unsafe(output, rel):
    current = output
    for part in sp_s(rel):
        current = current / part
        try: info = _X1588(current)
        except OSError: return
        if _S_ISLNK(info.st_mode) or _X131(info) & 0x400: return "link or reparse point in path"
    if not _S_ISREG(info.st_mode): return "not a regular file"
    try: Path(os.path.realpath(current)).relative_to(os.path.realpath(output))
    except ValueError: return "resolves outside the fill folder"
    return
def cht_fill_receipt_mismatches(output, outputs=None, phase=None):
    output = Path(output)
    if outputs is None and ndict((outputs := _X1589(_json_dict(output / ".modops-cht-fill.json")))):
        return []
    bad = []
    for rel, expected in sitems(outputs):
        path = output / rel
        if phase is not None:
            try:
                reason = _fill_output_unsafe(output, rel)
            except _E_OV as exc:
                reason = "path check failed (%s)" % ename(exc)
            _ban(reason, "CHT_FILL_RECEIPT_INVALID[{}]: {}: {}".format(phase, rel, reason))
        try:
            actual = sha256(path)
            detail = "size={} mtime={} nlink={}".format((info := path.stat()).st_size, _dt_cls.fromtimestamp(info.st_mtime).isoformat(timespec="seconds"),
                info.st_nlink)
        except OSError as exc:
            actual = "MISSING"
            detail = ename(exc)
        if actual != expected:
            _X1590(bad, rel, expected, actual, detail)
    return bad
def cht_fill_enabled(profile_dir):
    try:
        rows = _lines(_X326(profile_dir))
    except FileNotFoundError:
        return False
    except _E_OV as exc:
        raise ModopsError('CHT_FILL_RECEIPT_INVALID: modlist.txt unreadable, fill enabled state unknown (%s)' % ename(exc))
    return any((_X4644(r) and _scf(r.strip()[1:]) == 'modops - cht fill' for r in rows))
def check_cht_fill_receipt(output, phase, enabled=False):
    output = Path(output)
    outputs = None
    if enabled or exi(output):
        try:
            receipt = load_json(output / '.modops-cht-fill.json')
        except _E_OV as exc:
            raise ModopsError('CHT_FILL_RECEIPT_INVALID[{}]: receipt missing or unreadable ({})'.format(phase, ename(exc)))
        outputs = _X1591(receipt)
        _req(is_dict(receipt) and _X1592(receipt) and _X1593(receipt) and is_dict(outputs) and outputs, f'CHT_FILL_RECEIPT_INVALID[{phase}]: receipt is malformed, not owned or lists no files')
        for rel, digest in outputs.items():
            _req(is_text(rel) and rel and ('\\' not in rel) and (':' not in rel) and nany((ord(ch) < 32 for ch in rel)) and _X1594(rel) and nany((p in _QT38 or cfin(_X1596(_X4113(p)), _WINDOWS_DEVICE_NAMES) for p in (_X931(rel) if is_text(rel) else []))) and _is_hex(digest), f'CHT_FILL_RECEIPT_INVALID[{phase}]: unsafe or malformed receipt entry')
    if (bad := cht_fill_receipt_mismatches(output, outputs, phase if outputs is not None else None)):
        raise ModopsError('CHT_FILL_RECEIPT_MISMATCH[{}]: {} file(s) differ from the receipt: {}'.format(phase, len(bad), _X1126(('{} expected={} actual={} ({})'.format(r['path'], r['expected'][:12], r['actual'][:12], r['detail']) for r in bad[:5]))))
FILL_LOCK_RETRIES = 4
FILL_LOCK_DELAY = 0.5
class FillLockedError(ModopsError): pass
def _is_lock_error(exc): return isinstance(exc, PermissionError) or _X152(exc) in _QT134
def _retry_locked(action):
    for attempt in range(FILL_LOCK_RETRIES * 2):
        try: return action()
        except OSError as exc:
            if not _is_lock_error(exc) or attempt == FILL_LOCK_RETRIES * 2 - 1: raise
            time.sleep(FILL_LOCK_DELAY)
def _put_file(source, dest):
    temp = _X1597(dest)
    try:
        _copyfile(source, temp)
        try:
            _retry_locked(lambda: _X914(temp, dest))
        except OSError as exc:
            if not _is_lock_error(exc):
                raise
            _retry_locked(lambda: _copyfile(source, dest))
    finally:
        try:
            temp.unlink()
        except OSError:
            pass
def _sync_fill_dir(source, target):
    norm = (cf) if is_nt() else lambda s: s
    wanted = {norm(r): (r, p_ent(e)) for r, e in _X1210(source)}
    target = Path(target)
    for rel, path in wanted.values():
        mkdirp((dest := (target / rel)))
        _put_file(path, dest)
    for rel, e in srev(_X1210(target)):
        if norm(rel) not in wanted:
            _retry_locked(lambda p=e.path: _X1229(p))
    for path in (p for p in srev(filter(isd, grglob(target))) if _X4618(p)):
        try:
            path.rmdir()
        except OSError:
            pass
    _req(set((found := {norm(r): p_ent(e) for r, e in _X1210(target)})) == set(wanted) and all((sha256(found[k]) == sha256(_X1598(wanted, k)) for k in wanted)), "in-place fill update failed hash verification")
def _swap_fill_dir(output, package, previous):
    last = None
    for _ in range(FILL_LOCK_RETRIES):
        try:
            output.rename(previous)
            return "swap"
        except OSError as exc:
            if not _is_lock_error(exc):
                raise
            last = exc
            time.sleep(FILL_LOCK_DELAY)
    found_holders = []
    if is_nt():
        try:
            _I = importlib.import_module("modops_win32").struct_t("_I", "pid:D,lo:D,hi:D,app:WC*256,svc:WC*64,kind:D,status:UL,session:D,restartable:B")
            rm = wdll("rstrtmgr")
            handle = (w := ctypes.wintypes).DWORD()
            key = ctypes.create_unicode_buffer(33)
            if not rm.RmStartSession(_byref(handle), 0, key):
                try:
                    ps = [str(output)] + lmap(str, sorted(filter(isf, _X1118(output)))[:2000])
                    needed = w.UINT()
                    count = w.UINT(8)
                    reasons = w.DWORD()
                    infos = (_I * 8)()
                    if not rm.RmRegisterResources(handle, len(ps), (w.LPCWSTR * len(ps))(*ps), 0, None, 0, None) and rm.RmGetList(handle, _byref(needed), _byref(count), infos, _byref(reasons)) in _QT928:
                        found_holders = ["{} pid={}".format(infos[i].app, infos[i].pid) for i in range(_X1599(count.value, needed.value)) if infos[i].pid]
                finally:
                    rm.RmEndSession(handle)
        except Exception:
            pass
    pfm("[cht] warning: fill folder locked ({}); updating in place", holders if (holders := (jc(found_holders) or "unknown")) != "unknown" else "holder unknown")
    try:
        _X1214(output, previous)
        _sync_fill_dir(package, output)
    except Exception as exc:
        try:
            if isd(previous):
                _sync_fill_dir(previous, output)
        except Exception:
            pass
        raise FillLockedError("CHT_FILL_STALE_LOCKED: previous fill kept; lock holder {}; {}; in-place: {}".format(holders, last, exc)) from exc
    return _log_ret(f'[cht] CHT_FILL_INPLACE_LOCKED: fill updated in place, holder {holders}', "inplace")
def deactivate_stale_cht_fill(ctx):
    if not (receipt := _owned_receipt(_mod(ctx, tr.FILL_MOD), '.modops-cht-fill.json', 'modops.cht-fill-receipt.v1',
    tr.FILL_MOD)) or _X1600(receipt):
        return
    names = set()
    for name in receipt['plugins']:
        if ntext(name) or pn_of(name) != name or '\\' in name or (_suf(Path(name)) not in _PLUGIN_EXTS):
            return
        names.add(name.casefold())
    exclusive = names - (other := {ncf(p) for f in [p for p in _mod(ctx).iterdir() if p.is_dir() and cfne(p.name, tr.FILL_MOD)] + ([_X215(ctx)]
    if ctx.game else []) if f.is_dir() for p in f.iterdir() if p.is_file() and _X1265(p.suffix)})
    originals = {}
    updates = {}
    for fn in _QT37:
        if nisf((path := _pf(ctx, fn))):
            continue
        originals[fn] = text = _X4647(path)
        for i, line in enumerate((rows := slines(text))):
            item = line[len((prefix := ('\ufeff' if _X1601(line) else ''))):]
            if fn == 'modlist.txt' and _X268(item) and (_scf(item[1:]) == tr.FILL_MOD.casefold()):
                rows[i] = '{}-{}'.format(prefix, item[1:])
            elif fn == 'plugins.txt' and _X23(item) and (_scf(item[1:]) in exclusive):
                rows[i] = prefix + item[1:]
        updates[fn] = j0(rows)
    changed = [n for n in updates if vne(updates, n, originals[n])]
    applied = []
    try:
        for fn in changed:
            write_text(_pf(ctx, fn), updates[fn])
            ap(applied, fn)
    except Exception as exc:
        failures = []
        for fn in reversed(applied):
            try:
                write_text(_pf(ctx, fn), originals[fn])
            except Exception as rb_err:
                ap(failures, '{}: {}'.format(fn, rb_err))
        if failures:
            raise ModopsError('deactivation failed: {}; rollback failed: {}'.format(exc, _X1126(failures))) from exc
        raise ModopsError(f'deactivation failed; profile restored: {exc}') from exc
    return {'changed': changed, 'collisions': sorted(names & other)}
def repair_cht_fill_private_acl(ctx, *, runner=None, detector=None, windows=None, icacls=None):
    folder = _X1602(ctx)
    if not (is_nt() if windows is None else windows) or nisd(folder) or nisf((executable := (Path(icacls) if icacls is not None else _X1603(env("SystemRoot",
        "C:/Windows"))))):
        return False

    def default_det(fld):
        from modops_win32 import apis as _apis, dll as wdll
        w = ctypes.wintypes
        sec = _cvp()
        get_info, get_ctrl = _apis(wdll("advapi32"), "GetNamedSecurityInfoW:D W D D V V V V PV,GetSecurityDescriptorControl:B V V P")
        if (st := get_info(str(fld), 1, 4, None, None, None, None, _byref(sec))):
            raise OSError(st, "GetNamedSecurityInfoW failed")
        try:
            ctrl = w.WORD()
            rev = w.DWORD()
            checked_win32(get_ctrl(sec, _byref(ctrl), _byref(rev)))
            return bool(ctrl.value & 4096)
        finally:
            _apis(wdll("kernel32"), "LocalFree:V V")[0](sec)
    try:
        if not (detector or default_det)(folder):
            return False
        if (result := (runner or subprocess.run)([str(executable), str(folder), "/reset", "/T", "/Q"], capture_output=True, text=True, timeout=60,
            check=False, creationflags=NO_WINDOW)).returncode:
            raise OSError("icacls exit {}: {}".format(result.returncode, result.stderr[-300:]))
    except Exception as exc:
        return _log_ret("[cht] warning: private ACL reset failed: {}: {}".format(ename(exc), exc), False)
    return _log_ret("[cht] reset private ACL on ModOps - CHT Fill", True)
def localize_compare_equipment(ctx):
    import modops_model_translate as mt
    try:
        count = tr.localize_overwrite_ui_files(ctx.mo2, _X1573(ctx), dictionary_path=p if _X52(ctx) and isf((p := _pf(ctx, mt.LEARNED_FILE))) else None)
    except Exception as exc:
        return _log_ret('[cht] warning: overwrite UI text not localised: ' + ename(exc), 0)
    if count:
        pfm('[cht] overwrite UI text localised: {} value(s)', count)
    return count
def _lstring_overlay_owned(folder):
    return rec if _X1300((rec := _owned_receipt(folder, *_X4931()(modops_lstring)))) else {}
_LSTRING_SCAN = {}
_QUST_GUARD_SCAN = {}
register_cache(_LSTRING_SCAN.clear)
register_cache(_QUST_GUARD_SCAN.clear)
def repair_lstring_defects(ctx):
    _CHT_FOLDER_CACHE.clear()
    _prune_orphan_cht_fills(ctx)
    old = _lstring_overlay_owned((output := _mod(ctx, (ls := modops_lstring).OVERLAY_MOD)))
    _req(nexi(output) or old, f'{(name := ls.OVERLAY_MOD)}: refusing to overwrite a non-owned folder')
    defects = ls.find_defects(ctx.mo2, (enabled := conflicts.ordered_mods(ctx.profile_dir)), cache=_LSTRING_SCAN)
    report = _X1604('schema defects repaired failed', [], [], [])
    files = {}
    repaired = []
    for row in defects:
        item = pick_k(row, _QT36)
        _X1605(report, item)
        try:
            files.update(ls.repair_row(ctx.mo2, enabled, row))
            ap(repaired, row['plugin'])
        except (ls.Unrepairable, OSError, ValueError, conflicts.PluginError) as exc:
            _X1606(report, {**item, 'reason': str(exc)[:300]})
            pfm('[lstring] cannot repair {} ({}): {}', *_X4826(row), exc)
    owners = ls.generator_owners(_mod(ctx), mods=(scan := [m for m in enabled if cfne(m, name.casefold()) and (not cf_start(m, _QT35))]))
    for item in conflicts.plugin_paths(ctx.mo2, None, scan).values():
        if _X1607(item) or ls.is_foreign_generator_output((pname := item['path'].name), item['provider'], owners):
            continue
        try:
            if pname in files:
                fixed_q, n_g = ls.guard_qust_alias_ctdas(files[pname])
            elif (hit := _QUST_GUARD_SCAN.get(key := (str((p := item['path'])), (st := p.stat()).st_size, st.st_mtime_ns))):
                fixed_q, n_g = hit
            else:
                if _X327(_QUST_GUARD_SCAN):
                    _QUST_GUARD_SCAN.clear()
                fixed_q, n_g = ls.guard_qust_alias_ctdas(p.read_bytes())
                _QUST_GUARD_SCAN[key] = (fixed_q if n_g else None, n_g)
        except (OSError, ValueError, _serr, ls.zlib.error, ls.PluginError):
            continue
        if n_g:
            files[pname] = fixed_q
            if pname not in repaired:
                ap(repaired, pname)
            _X1608(report, {'plugin': pname, 'mod': item['provider'], 'aliases_guarded': n_g})
    if (g := _X1609(report)):
        pfm('[lstring] guarded {} QUST alias condition(s) across {} plugin(s)', _X1610(g), len(g))
    report['repaired'] = repaired
    _wpf(ctx, 'modops-lstring.json', report)
    if defects:
        pfm('[lstring] {} malformed plugin(s) detected, {} repairable', len(defects), len(repaired))
    digests = {rel: sha256_bytes(data) for rel, data in files.items()}
    rows = _lines(modlist) if isf((modlist := _X1322(ctx))) else []
    listed = [i for i, l in enumerate(rows) if l[:1] in '+-' and _scf(l[1:]) == name.casefold()]
    if not files:
        if old:
            snapshot(ctx, mods=[name])
            _rmtree(output)
            if listed:
                write_text(modlist, jnl((r for i, r in enumerate(rows) if i not in listed)))
            pfm('[lstring] no defects remain; removed {}', name)
            record_tool(ctx, 'lstring', 'RAN', 'defects gone; overlay removed')
        else:
            record_tool(ctx, 'lstring', 'CURRENT', 'no malformed CHT plugin')
        return report
    record_tool(ctx, 'lstring', 'CURRENT' if (intact := (_X1611(old, digests) and all((isf(output / rel) and sha256(output / rel) == d for rel,
        d in digests.items())) and (_X4514(_X1210(output)) == set(digests) | {ls.RECEIPT_NAME,
            'meta.ini'}))) else 'RAN', 'overlay output hashes unchanged' if intact else 'overlay missing or its repaired plugins changed')
    if not intact:
        snapshot(ctx, mods=[name])
        if exi(output):
            _rmtree(output)
        output.mkdir(parents=True)
        for rel, data in files.items():
            mkdirp((target := (output / rel)))
            target.write_bytes(data)
        write_json(output / ls.RECEIPT_NAME, mkd('schema mod plugins outputs', ls.SCHEMA, name, repaired, digests))
        write_text(output / 'meta.ini', '[General]\ncategory=0\n')
        pfm('[lstring] wrote {}: {}', name, jc(repaired))
        if g and _X1612((lod_st := _json_dict((lod_p := _X4114(ctx))))) and ('NEW_CRASH_LOG' in _X1613(lod_st)):
            (autogen.unquarantine_outputs(ctx, [r['mod'] for r in _X244(lod_st).values() if _X245(r)]), write_json(lod_p, {**lod_st,
                'status': 'RECHECK'}))
    if not listed or _X1614(listed) or _X1615(rows[0]):
        write_text(modlist, jnl([('-' if listed and _X328(rows[listed[0]]) else '+') + name, *[r for i, r in enumerate(rows) if i not in listed]]))
    return report
def go_lstring_repair(ctx):
    if _en(ctx): return
    try: return repair_lstring_defects(ctx)
    except Exception as exc: return _log_ret('[lstring] warning: repair failed: {}: {}'.format(ename(exc), exc), None)
def _face_forward_needs_profile(ctx, faceforward):
    rows = read_modlist_lines(ctx.profile_dir)
    ff_mod = _X1303(faceforward)
    fill_mod = tr.FILL_MOD.casefold()
    if (ff_row := nx((r for r in rows if _scf(r[1:]) == ff_mod))) is not None and _X328(ff_row):
        return False
    ff_keys = cfs(_face_forward_plugins(ctx, faceforward))
    fill_after_ff = bool((fill_pl := (lflt(is_text, _X101(fill_rec)) if (fill_rec := _owned_receipt(_mod(ctx, tr.FILL_MOD), CHT_FILL_RECEIPT,
        'modops.cht-fill-receipt.v1', tr.FILL_MOD)) else [])) and any((cfin(m, ff_keys) for p in fill_pl if isf((fp := _mod(ctx, tr.FILL_MOD,
            p))) for m in plugin_masters(fp))))
    if ff_mod not in (enabled := [_scf(r[1:]) for r in rows if _X268(r)]) or (fill_mod in enabled
        and (enabled.index(fill_mod) > enabled.index(ff_mod) if fill_after_ff else enabled.index(ff_mod) > enabled.index(fill_mod))) or nisf((lo_path := _X1272(ctx))):
        return True
    allowed_after = ff_keys | (cfs(fill_pl) if fill_after_ff else set())
    for seq in (read_plugin_list(_X1271(ctx), active_only=True), read_plugin_list(lo_path)):
        if not ff_keys <= set((keys := cfl(seq))) or any_nin(keys[[i for i, k in enumerate(keys) if k in ff_keys][0] + 1:], allowed_after):
            return True
    return False
def go_face_forward(ctx, entries):
    if _dry(ctx):
        return _log_ret('[face-forward] dry run: not generated', _X1616())

    def _deact(why):
        try:
            if _deactivate_plugins(ctx.profile_dir, (ff_ps := (cfs(_face_forward_plugins(ctx, faceforward)) | {_X1617(faceforward)}))):
                pfm('[face-forward] deactivated {} {}', jcs(ff_ps), why)
        except OSError as err:
            pfm('[face-forward] warning: could not deactivate the plugin: {}', err)
    try:
        enabled = bool(_X1618(scale)) if is_dict((scale := (_scale(ctx) if ctx.catalogue and isf(ctx.catalogue) else {}))) else True
        p_names = [p for p in read_plugin_list(pl_p, active_only=True) if not _X318(p)] if isf((pl_p := _X264(ctx))) else None
        result = faceforward.run(_X1619('mods_dir mods_lowest_first game_data plugin_names implicit_plugins forbid_cht_master partition', _mod(ctx),
            [m for m in ordered_mods(ctx.profile_dir) if cfne(m, tr.FILL_MOD)], _X258(game) if (game := _X48(ctx)) else None, p_names, implicit_game_plugins(ctx) if game else None), ctx.mo2, _pf(ctx, faceforward.STATE), enabled=enabled)
    except Exception as exc:
        _fail_tool(ctx, 'face_forward')
        pfm('[face-forward] warning: {}: {}', ename(exc), exc)
        _deact('after the failure')
        _report_face_forward_leftovers(ctx, None)
        return
    print('[face-forward] {}: {} NPC(s)'.format(result['status'], len(_X329(result))) + (f"; unfixed {_X1621(result)}" if _X1620(result) else ''))
    if _X135(result, _QT34):
        _fail_tool(ctx, 'face_forward')
        _deact('after ' + result['status'])
    elif _X1622(result):
        _deact('with no repaired NPCs')
    if _X1623(result, _X241(result) and _X4115(result) and faceforward.owned(_mod(ctx, faceforward.MOD))
        and _face_forward_needs_profile(ctx, faceforward)):
        write_profile(ctx, entries, keep_plugin_order=True)
    _report_face_forward_leftovers(ctx, result)
    return result
def _report_face_forward_leftovers(ctx, result):
    try:
        left = _X1624(_X4116(_X4449(state) if _X241(state := load_json(_X4448(ctx))) else {}))
    except _E_OVKTA:
        left = []
    missing = excl(left, set(_X1625(result or {})))
    ff_state = _json_dict((state_path := _pf(ctx, faceforward.STATE)))
    if missing or _X1626(ff_state):
        ff_state['easynpc_face_regression'] = missing
        try:
            write_text(state_path, _jdumps(ff_state, indent=1, sort_keys=True) + '\n')
        except OSError as err:
            pfm('[face-forward] warning: face regression not recorded: {}', err)
    if missing:
        print('[face-forward] FACE_REGRESSION: %s NPC(s) the EasyNPC gate left to Face Forward are not repaired: ' % len(missing) + jc(missing[:10]) + (', ...' if _X1627(missing) else ''))
    return missing
def go_cht_fill(ctx, lstring=True):
    if _en(ctx):
        with _sup(OSError):
            _X4117(ctx)
        return _log_ret("[cht] en: CHT fill, Lstring repair and SKSE UI localisation skipped", None)
    (go_lstring_repair(ctx) if lstring else
        record_tool(ctx, "lstring", "CURRENT", "no tool ran and no plugin or profile list changed since this go's first pass; not rescanned"))
    try: return generate_cht_fill(ctx)
    except Exception as exc:
        _fail_tool(ctx, "cht_fill")
        pfm('[cht] warning: fill generation failed: {}', exc)
        if isinstance(exc, FillLockedError) or _is_lock_error(exc): return _log_ret("[cht] warning: CHT_FILL_STALE_LOCKED: previous fill kept enabled", None)
        try:
            if (disabled := deactivate_stale_cht_fill(ctx)) is None: _X1629()
            else:
                print("[cht] warning: owned fill deactivated" if disabled["changed"] else "[cht] warning: owned fill already inactive")
                if disabled["collisions"]: print("[cht] warning: shared plugin names left unchanged: " + _X1630(disabled))
        except Exception as fallback_error: pfm('[cht] warning: {}', fallback_error)
        return
    finally: localize_compare_equipment(ctx), go_skypatcher_names(ctx)
SP_NAMES_MOD = "ModOps - CHT SkyPatcher Name Preserve"
def go_skypatcher_names(ctx):
    if ctx.dry:
        return
    tr = _X1631()
    mods = enabled_mods(ctx.profile_dir)[::-1]
    usable = None
    if any((isd(_mod(ctx, m, 'SKSE/Plugins/SkyPatcher')) for m in mods if cfne(m, SP_NAMES_MOD))):
        base = tr.load_dictionary(tr.ROOT / 'config/cht-dictionary.json')
        ld = tr.load_dictionary(p) if isf((p := _X1632(ctx))) else None
        tb = tr._file_tok(base)
        tl = tr._file_tok(ld) if ld else None
        usable = tr._ci_wrap(tr.usable_dictionary(merged)[0]) if (merged := (base if not ld or (tl is not None and tl == tb) else tr._CachedDict({**base,
    **ld}, ('sha', sha256_json([tb, tl]))) if tb and tl else {**base, **ld})) else None
    rows = tr.strip_skypatcher_english_names(_mod(ctx), mods, _mod(ctx, SP_NAMES_MOD), dictionary=usable)
    old = _lines(ml) if isf((ml := _X1322(ctx))) else []
    new = [l for l in old if _scf(l[1:]) != SP_NAMES_MOD.casefold()]
    new[(h := next((idx for idx, l in enumerate(new) if _X292(l)), len(new))):h] = ['+' + SP_NAMES_MOD] if rows else []
    if new != old:
        write_text(ml, jnl(new))
    return _log_ret('[cht] SkyPatcher English fullName overlay: %s ini file(s)' % len(rows), rows)
def safe_go_failure_notice(message, ret=None):
    with _sup(OSError, ValueError): print(message, flush=True)
    return ret
def _receipt_ok(folder): return None if folder.is_symlink() or nisd(folder) else meta if gnm(meta := _json_dict(folder / ".modops-install.json")) and _X20(meta) else None
def _generator_receipt_hashes(folder):
    for name, key in [(n, "files") for n in modops_conflicts.GENERATOR_RECEIPTS] + [_QT164]:
        if isf(receipt_path := folder / name):
            try: return name, {cf(k): v for k, v in load_json(receipt_path).get(key).items()}
            except _E_AOV: return name, None
    return _QT165
def _generator_output_current(folder):
    if folder.is_symlink() or nisd(folder):
        return False
    name, hashes = _generator_receipt_hashes(folder)
    if not hashes:
        return False
    skip = {name.casefold(), 'meta.ini'}
    try:
        return set((on_disk := {k: p for p in grglob(folder) if isf(p) and (k := relp(p, folder).casefold()) not in skip})) == set((wanted := {k: v
    for k, v in hashes.items() if k not in skip})) and all((is_text(v) and cfeq(sha256(on_disk[k]), v) for k, v in wanted.items()))
    except OSError:
        return False
def _root_plugins(folder):
    return frozenset() if nisd(folder) else frozenset(_low(p) for p in folder.iterdir() if isf(p) and _suf(p) in _PLUGIN_EXTS)
def go_failure_keep_predicate(snap):
    manifest = load_json(_X314(snap))
    kept = {}
    outputs = {}

    def written(folder):
        return fmns(p) if isf((p := (folder / '.modops-install.json'))) else 0
    for i, rec in ((i, rec) for i, rec in enumerate(_X313(manifest)) if _X315(rec) and '/' not in rec['rel']):
        folder = Path(_X1633(manifest), rec['rel'])
        payload = _X194(snap, str(i))
        if _X203(rec) and _generator_output_current(folder):
            outputs[_X330(rec)] = rec['rel']
        elif _receipt_ok(folder) is not None and written(folder) != written(payload) and (_X203(rec)
            or _root_plugins(payload) <= _root_plugins(folder)):
            kept[_X330(rec)] = rec['rel']
    identities = {_X4610(k)[:20] + '.json' for k in kept}

    def keep(rec, _dest, _payload):
        return _X1635(rec, identities) if _X1634(rec) else _X331(rec) and cfin(_X1637(rec)[0],
            kept.keys() | outputs.keys())
    return (keep, _X1638(kept), _X1638(outputs))
STALE_STAGING_SECONDS = 3600
def _owner_abandoned(marker, fallback):
    if ndict(record := read_json_or(marker)):
        try: return time.time() - fmtime(fallback) > STALE_STAGING_SECONDS
        except OSError: return False
    return owner_gone(record)
def recover_interrupted_output(target):
    if isf((marker := target.with_name((_k0 := target.name) + OWNER_SUFFIX))):
        if not _owner_abandoned(marker, marker):
            return []
        unlink_ok(marker)
    actions = []
    if isd((fresh := target.with_name(_k0 + ".modops-new"))) and nsym(fresh):
        _rmtree(fresh)
        ap(actions, f'{_k0}: removed unpublished output copy')
    for suffix in _QT33:
        if nisd((aside := target.with_name(_k0 + suffix))) or aside.is_symlink():
            continue
        if target.is_dir() and (suffix == ".modops-old" or any(((target / n).is_file() for n in modops_conflicts.GENERATOR_RECEIPTS))):
            _rmtree(aside)
            ap(actions, f'{_k0}: removed leftover previous output')
        elif nsym(target):
            if exi(target):
                _rmtree(target)
            _X914(aside, target)
            ap(actions, f'{_k0}: interrupted output dropped; previous output restored')
    return actions
def recover_interrupted_go(ctx):
    reconcile_renewal(ctx)
    actions = ['recovered interrupted restore swap journal'] if recover_swap_journal(_X332(ctx, SWAP_JOURNAL_NAME)) else []
    if nisd((mods := _mod(ctx))):
        for action in actions:
            pfm('[recover] {}', action)
        return actions
    bases = set()
    for folder in sdir(mods):
        name = folder.name
        if folder.is_symlink():
            continue
        if isf(folder) and name.endswith(OWNER_SUFFIX) and lgt(name, len(OWNER_SUFFIX)):
            bases.add(name[:-len(OWNER_SUFFIX)])
        elif isd(folder):
            if _X1639(name):
                if _owner_abandoned(folder / OWNER_SUFFIX, folder):
                    if (meta := _receipt_ok(folder / 'previous')) is not None:
                        try:
                            if nexi((target := (mods / (tname := simple_name(meta['name']))))) and nsym(target):
                                _X914(folder / 'previous', target)
                                ap(actions, f'{tname}: interrupted reinstall; previous install put back')
                        except ModopsError:
                            pass
                    _rmtree(folder)
                    ap(actions, f'removed abandoned install staging {name}')
            else:
                for suffix in (suffix for suffix in _QT32 if name.endswith(suffix) and lgt(name, len(suffix))):
                    bases.add(name[:-len(suffix)])
    for base in sorted(bases):
        actions += recover_interrupted_output(mods / base)
    for action in actions:
        pfm('[recover] {}', action)
    return actions
def keep_generator_rewrites(rec, dest, payload):
    parts = _X1641(rec)
    if _X1642(rec) or _X1643(rec) or _X98(parts):
        return False
    _, hashes = _generator_receipt_hashes(dest.parents[len(parts) - 2])
    if ntext((expected := og(hashes, _X4698(parts[1:])))) or cfeq(expected, _X20(rec)):
        return False
    try:
        return isf(dest) and cfeq(sha256(dest), expected)
    except OSError:
        pass
    return False
# outputs that stay installed & crashed mods: next go reads this instead of rebuilding/crashing (KEPT_STATES in qa-tables.json)
def restore_go_failure(ctx, tuning, snap):
    safe_go_failure_notice('[go] failure; restoring tune and pre-install snapshots')
    states = {p: p.read_bytes() for n in KEPT_STATES if isf((p := _pf(ctx, n)))}
    try:
        for extra in reversed(_X333(ctx, ())):
            restore(Path(extra), keep=keep_generator_rewrites)
        if tuning and _X334(tuning):
            restore(_X1644(tuning))
    finally:
        try:
            for folder in filter(_separator_managed, _X1645(ctx, ())):
                _rmtree(folder)
        finally:
            try:
                try:
                    keep, kept_names, kept_outputs = go_failure_keep_predicate(snap)
                except Exception:
                    keep = None
                    kept_names = []
                    kept_outputs = []
                try:
                    if park_rebuilt_cht_fill(ctx, snap):
                        safe_go_failure_notice('[restore] parked the rebuilt CHT fill; the next go reuses it if its inputs are unchanged')
                except Exception as exc:
                    safe_go_failure_notice(f'[restore] CHT fill not parked: {ename(exc)}')
                restore(snap, keep=keep)
                if kept_names:
                    safe_go_failure_notice('[restore] kept %s completed mod installs; next go continues from them' % len(kept_names))
                if kept_outputs:
                    safe_go_failure_notice('[restore] kept {} generator outputs that match their receipts: {}'.format(len(kept_outputs), jc(kept_outputs)))
            finally:
                for path, data in states.items():
                    try:
                        atomic_replace_bytes(path, data)
                    except OSError:
                        pass
                if (restored := restore_overwrite_adoptions(snap, ctx.mo2)):
                    pfm('[mcm] restored adopted overwrite: {}', jc(restored))
def annotate_plugin_light_mismatches(ctx, report, entries=None):
    from modops_stability import load_plugin_light_table, plugin_light_mismatches
    try:
        if "budget_measurement_error" in report: return _log_ret("[capacity] plugin-light mismatch check skipped: " + (err
                if (err := _X1(_X1646(report))[0]) in _QT929 else "ValueError"), report)
        if "budget_measurement" not in report:
            if not load_plugin_light_table(): return report
            raise ValueError("plugin budget measurement unavailable")
        if rows := plugin_light_mismatches(report["budget_measurement"]):
            report["plugin_light_mismatches"] = rows
            for row in rows: pfm('[capacity] plugin-light mismatch: {} recorded {} measured {}', *_X4827(row))
    except Exception as exc: pfm('[capacity] plugin-light mismatch check skipped: {}', ename(exc))
    return report
def post_cht_capacity_gate(ctx, capacity_fn, entries=None):
    _wpf(ctx, "modops-capacity-post-cht.json", result := annotate_plugin_light_mismatches(ctx, capacity_fn(ctx, fix=False), entries))
    write_state_receipt(ctx, "modops-capacity.json", result)
    _req(_X1647(result), "post-CHT plugin capacity exceeded; see modops-capacity-post-cht.json")
    return result
def run_texture_qa(ctx, entries, *, changed_mods=(), skip_if_unchanged=True):
    try:
        import inspect as _ins
        kw = {'changed_mods': changed_mods, 'cache_path': None if _dry(ctx) else _X1648(ctx)}
        if 'skip_if_unchanged' in (ps := try_or(lambda: _ins.signature(modops_vfs_engine.texture_qa).parameters, {}, (TypeError, ValueError))) or any((p.kind
            == _ins.Parameter.VAR_KEYWORD for p in ps.values())):
            kw['skip_if_unchanged'] = skip_if_unchanged
        gate = modops_vfs_engine.purple_gate((rep := modops_vfs_engine.texture_qa(ctx, entries, **kw)))
        has_nc = bool(_X1463(rep)) or any(_X2603(r) for r in _X273(rep) if is_dict(r))
        gate = {**gate, 'status': (eff_st := ('PASS' if _X265(gate) and _X1649(gate) and _X1650(gate) and _X1651(gate) and not has_nc and (_X1652(rep) > 0) else gate['status']))}
        _X1653(rep, eff_st, *_X2605(gate), _X4118(gate))
        _dry(ctx) or _wpf(ctx, 'modops-textures.json', rep)
        print(modops_vfs_engine.texture_summary(rep))
        print(modops_vfs_engine.gate_line(gate))
        return record_tool(ctx, 'textures', 'CURRENT' if (misses := _X1654(rep)) == 0 and _X1655(rep) else 'RAN',
            '{} of {} winning meshes re-read; the purple gate covers every winner'.format(misses, _X275(rep)), ret=rep)
    except Exception as exc:
        _fail_tool(ctx, 'textures')
        pfm('[textures] QA skipped: {}: {}', ename(exc), exc)
        report = _X4119('schema status error_type reason rows purple_count purple_gate purple_outside_allowlist purple_pgpatcher purple_dyndolod degraded_count unreachable_count', 'ERROR', ename(exc), str(exc), [])
        if not _dry(ctx):
            try:
                _wpf(ctx, 'modops-textures.json', report)
            except Exception:
                pass
        return report
def _plain_dds(name):  # 4x4 BC1 in one colour: grey, a flat normal map, or black for every other map
    r, g, b = _QT31 if _QR167.search(name) else _QT30 if _QR168.search(name) else _QT29
    colour = _spk("<H", r >> 3 << 11 | g >> 2 << 5 | b >> 3)
    return b"DDS " + _spk("<7I44x2I4s5I5I", 124, 0x81007, 4, 4, 8, 0, 1, 32, 4, b"DXT1", 0, 0, 0, 0, 0, 0x1000, 0, 0, 0, 0) + colour * 2 + _X4555()
def repair_textures(ctx, rep):
    rows = [r for r in _X273(rep) if is_dict(r) and _X274(r)]
    known = {}
    made = set()
    for row in rows:
        if nisf((folder := _mod(ctx, (mod := _X1657(row)))) / '.modops-install.json'):
            continue
        if mod not in known:
            known[mod] = {}
            for p in _X335(folder / 'textures'):
                push(known[mod], _low(p), p)
        few = sum((_X22(r, mod) for r in rows)) <= 2 and sum((1 for _ in _X336(folder / 'meshes'))) >= 10
        for need in row['textures']:

            def near(p, need=need):
                return cfeq(p.parent.name, _X4120(need)) * 2 + cfeq(p.parent.name, ncf(_X1658(row).parent))
            if (data := (_X1659(found) if (found := _X1124(gseq(known[mod], _low(Path(need))), near)) and (_X19(found)
                or near(found[0])) else _plain_dds(stcf(need)) if few else None)) and nexi((target := safe_target(folder, need, source=True))):
                arb_p(target, data)
                made.add(mod)
                print('[textures] {}: {} '.format(mod, need) + (f'copied from {relp(found[0],
                    folder)}' if found else 'is in no archive of this mod: plain colour'))
    return sorted(made)
def _auto_quarantine_purple(ctx, entries, tex_rep, touched):
    if _dry(ctx) or _X337(tex_rep):
        return tex_rep
    if not (culprits := sorted({m for r in _X273(tex_rep) if is_dict(r) and _X1660(r) and (m := _X338(r)) and nsw(m,
    _QT169)})):
        return tex_rep
    core = {cf(_X339(x, x)) for x in _X340(load_json(ctx.catalogue))}
    rows = {_X45(e): e for e in entries if is_dict(e)}
    needed = {cf(t) for e in rows.values() if _X46(e) for k in _QT24 for t in gseq(e, k)}
    if not (safe := [m for m in culprits if not ((low := m.casefold()) in core or low in needed or _X1661(rows, low) in _QT170
    or m.startswith(_QT_GEN_PFX) or nisd(_mod(ctx, m)) or isf(_mod(ctx, m, '.modops-autogen.json')) or _X341(modops_autodebug.can_quarantine(ctx, m, entries)))]):
        return tex_rep
    _X1662(vars(ctx)).update(safe)
    digests = {m: autogen.quarantine_digest(_mod(ctx, m)) for m in safe}
    autogen.update_quarantine_file(_X1301(ctx), lambda held: held.update(digests))
    pfm('[textures] auto-quarantined broken purple-mesh mod(s): {}', jc(safe))
    write_profile(ctx, entries, keep_plugin_order=True)
    off = cfs(_X1299(ctx, ()))
    return run_texture_qa(ctx, [e for e in entries if ndict(e) or _X45(e) not in off], changed_mods=[*touched, *safe])
def _go_lock_paths(ctx):
    return ((folder := _X1663(ctx)) / ((stem := _X4710(ctx.profile)[:20]) + ".lock"), folder / (stem + ".json"))
@_ctxmgr
def _hold_profile_lock(ctx):
    lock, info = _go_lock_paths(ctx)
    mkdirp(lock)
    fd = _X1664(str(lock), os.O_RDWR | os.O_CREAT | _X4121(os))
    held = False
    try:
        _X4122(fd, os.SEEK_SET)
        try:
            if is_nt():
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
                _X4122(fd, os.SEEK_SET)
                if is_nt():
                    import msvcrt
                    msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(fd, fcntl.LOCK_UN)
        finally: _X1666(fd)
def _exclusive_go_profile(run):

    @functools.wraps(run)
    def locked(args):
        if (context := Context(args)).dry:
            return run(args)
        with _hold_profile_lock(context) as (held, exc, info):
            if not held:
                pid = _X1667(rec) if is_dict((rec := read_json_or(info, {}))) else None
                safe_go_failure_notice((msg := '[go] another go is running for profile {} (pid {})'.format(context.profile, str(pid) if is_int(pid) and pid > 0 else 'unknown')))
                raise ModopsError(msg) from exc
            try:
                write_json(info, {'pid': _getpid(), 'process_start': process_start(_getpid()), 'started_utc': now()})
            except _E_OVT:
                safe_go_failure_notice('[go] warning: optional lock metadata unavailable')
            return run(args)
    return locked
def _go_verify_record(args):
    return mk("schema mode launch_attempts game_pids backup startup world_status plain_profile_boot focus_incidents ime advisor_enabled profile_restored ga"
        "me_closed crash extra_game_pids result prune", "modops.verify.v1", (mode := ("BOOT_ONLY" if _X342(args) else "VERIFY")), 0, [], None, {"status": "STARTUP_UNVERIFIED", "reason": "NOT_RUN"}, "NOT_RUN", "NOT_RUN_IN_VERIFY" if mode == "VERIFY" else "NOT_RUN", [], {"status": "IME_UNVERIFIED", "error": "NOT_RUN"}, False, None, None, None, [], "PRELAUNCH", {"ran": False, "reason": "NOT_VERIFY_PASS"})
def _record_go_verification(run):

    @functools.wraps(run)
    def tracked(args):
        args._go_receipt_context, error, code = _QT171
        try:
            code = run(args)
            return code
        except BaseException as exc:
            error = exc
            if (ctx := _X343(args)) is not None:
                _X1671(ctx._go_report, 'FAILED', _err(exc))
            raise
        finally:
            if (ctx := _X343(args)) is not None and _X344(ctx):
                try:
                    _persist_go_report(ctx, error)
                except _E_OVT as write_error:
                    if error is None:
                        raise
                    safe_go_failure_notice('[verify] report write failed: ' + ename(write_error))
            if ctx is not None and _X1672(ctx) and _X344(ctx) and _X127(ctx) and (_rep(ctx) is
    not None) and _X1673(ctx._go_report):
                try:
                    go_done_report(ctx)
                except Exception as done_error:
                    safe_go_failure_notice('[done] failure-path report failed: ' + ename(done_error))
            if ctx is not None and (not _dry(ctx)) and _X127(ctx) and (_rep(ctx) is not None):
                try:
                    [pfm('[add] {}', row['zh']) for row in _X1674().settle(ctx, code, str(error or _X1675(ctx._go_report) or ''))]
                except Exception as add_error:
                    safe_go_failure_notice('[add] the new mods could not be judged: ' + ename(add_error))
    return tracked
def _persist_go_report(ctx, error=None):
    (report := ctx._go_report).update((budget := ctx._go_launch_budget).record())
    if budget.backup is not None and isf((manifest := _X207(budget))):
        report["backup"] = {"path": str(budget.backup), "manifest": str(manifest), "count": _X1676(load_json(manifest))}
    if _X1677(report):
        report["result"] = "FAILED" if error else "INCOMPLETE"
    path = _X1678(ctx)
    if (stamp := (_dt_cls.now(_tz_cls.utc).isoformat(timespec="seconds") if _X1679(report, _X1857().CLEAN_RESULTS)
        and "reused_from" not in report else _X345(_json_dict(path)))):
        report["last_clean_verify"] = stamp
    write_json(path, report)
def crash_names(dx):
    from modops_autodebug import SYSTEM_DLLS
    mod = _X1680(dx)
    plugs = [cf(p) for p in _X82(dx) if p]
    base = {*(map(cf, BASE_MASTERS)), "_resourcepack.esl"}
    return (any(p not in base and nrm(_QR172, p) for p in plugs) or mod not in ("", "skyrimse.exe", *SYSTEM_DLLS),
        any(t in s for s in [mod, *plugs, *["/" + _X4726(a) for a in _X1682(dx) if a]] for t in _QT28))
def first_unnamed_crash(ctx, report, world):
    dx = d if is_dict(d := _X347(report)) and _X348(d) else {}
    fresh = sorted([_X349(r), _X1683(r)] for r in _X246(ctx) or ())
    if _X1684(world) or any(crash_names(dx)) or not fresh or read_json_or(seen := _X1685(ctx)) == fresh: return False
    write_json(seen, fresh)
    return True
def rollback_fresh_autogen(ctx, report, world):
    if not (fresh := list(_X246(ctx) or [])): return []
    save = _X1686(report)
    keep = set()
    keys = {(k if _X350(k) else k + ".dll") for d in (_X1687(world)) if (k := _scf(str(d)))}
    dialog = _X351(world) and _X1688(world) and _X251(save) and keys
    matched_mods = modops_autodebug.match_dll_mods(ctx, (*keys, *_QR173.findall(str(_X1689(world) or _X1690(world) or "")))) if dialog else []
    if dialog and matched_mods:  # attributed DLL maps to an active mod: keep unrelated fresh autogen outputs
        culprits = cfs(matched_mods)
        stems = {modops_autodebug._NORM_STEM.sub("", k[:-4]) for k in keys if _X352(k)}
        def implicated(r):
            rm = _X243(r)
            sp = _mod(ctx, _X338(r), "SKSE", "Plugins")
            return rm in culprits or any(_low(p) in keys for p in _X353(sp)) or any(s and (s in rm or s in _X354(r)) for s in stems)
        lod = amap(_X247, (hits := lflt(implicated, fresh)))  # never leave a partial LOD chain behind
        keep = {_X349(r) for r in fresh if r not in hits and not (lod and _X247(r))}
        for r in (r for r in fresh if _X349(r) in keep):
            pfm('[autogen] kept {} ({}): DLL_DIALOG attributed to {}', r['mod'], _X122(r), _X1504(matched_mods))
    elif _X1691(world) and fresh:
        keep = {_X349(r) for r in fresh if _X51(r, _QT26)}
    elif ((culp := _X1692(world) or _X1693(world)
            or _X1694(_X4124(world)))
            and culp != "unknown" and _X251(save)
            and cfnin(culp, smap(_X243, fresh))):
        keep = smap(_X349, fresh)
    elif (_X351(world) and _X1695(world) and _X251(save) and is_dict(dx := _X347(report)) and _X348(dx) and _X1696(dx)):
        if (names := crash_names(dx))[0] and _X355(names):
            keep = {_X349(r) for r in fresh if _X247(r)}
            for m in sorted(keep): pfm('[autogen] kept {} (lod): NEW_CRASH_LOG attributed to non-LOD plugins', m)
    report["autogen_rollback"] = (rows := autogen.rollback_fresh_outputs(ctx, ('VERIFY_{}:{}'.format(_X17(world), _X269(world)) + (f"; save-check {_X120(save)}" if _X265(save) else "")), keep=keep))
    for row in rows: pfm('[autogen] rolled back {} ({}): {}; quarantined until its inputs change', *_X4828(row))
    return rows
def go_bsod_preflight(ctx):
    if pres(ctx.mo2).is_relative_to(pres(_X1142())):
        return
    try:
        res = autogen.bsod_preflight_warning()
    except Exception as exc:
        res = _X1342(exc)
    (pfm("[preflight] 警告：{}", _X1698(res)) if _X1697(res) else
        pfm("[preflight] {}", _X1699(res)) if _X356(res) else
        None)
def verify_crash_diagnosis(ctx, report, since=None):
    import modops_audit, modops_autodebug, modops_loggates as lg, modops_stability as st
    try:
        dx = lg.diagnose_crash_log(_X1700(st.latest_crash(ctx)), since=since if since is not None else modops_audit._last_clean_run(ctx))
    except Exception as exc:
        dx = st_r('ERROR', ename(exc))
    report['crash_diagnosis'] = dx
    _k0 = dx.get
    pfm('[crash-diagnosis]{} {}: {} {}{}; hints {}', ' [stale]' if _k0('stale') else '', _k0('status'), _k0('faulting') or _k0('reason'), _X1701(dx), '; ' + cause if (cause := _X1126((f'{k} {jc(dx[k][:3])}' for k in _QT930 if _k0(k)))) else '', _X1702(_X4125(dx)))
    try:
        dx['quarantined'] = modops_autodebug.auto_quarantine_crash_dll(ctx, dx, read_catalogue(ctx))
        if (st_tl := _X1703(dx)):
            if st_tl not in (rep_tools := _X1704(report)):
                rep_tools.append(st_tl)
            _X1587(lambda: _X2062().stale(ctx, st_tl), Exception)
    except Exception as exc:
        pfm('[crash-diagnosis] WARNING: auto-quarantine failed: {}', _err(exc), file=sys.stderr)
    return dx
def crash_culprit(ctx, report, world):
    return [held] if (held := _X1705(report)) else [] if _X1706(world) or (name := _X1707(world)) == "unknown" or cfin(name,
        {cf(_X339(x, x)) for x in _X340(load_json(ctx.catalogue))}) else row["mods"] if _X357(row := modops_autodebug.quarantine(ctx,
        name, modops_autodebug.catalogue_for_quarantine(ctx))) else pfm("[crash-diagnosis] {} stays on: {}", name,
        _X120(row)) or []
def name_crash(ctx, report, world, since):
    if _X351(world): verify_crash_diagnosis(ctx, report, since=since)
    if first_unnamed_crash(ctx, report, world): report["unnamed_crash"] = True
    elif off := plk(rollback_fresh_autogen(ctx, report, world), "mod") or crash_culprit(ctx, report, world): report["switched_off"] = off
def _prepare_in_session_new_game(ctx, spec):
    try: active, refs = _ap_cycle_inputs(ctx)
    except (OSError, ValueError, modops_newgame.NewGameError): return
    return mkd('spec active refs saves_dir on_hook', spec, active, refs, modops_newgame.resolve_saves_dir(ctx), _make_e3_hook(ctx))
def _record_in_session_c1(ctx, world):
    if _X1708(world) or ndict((c1_data := _X1709(world))) or _X1710(c1_data):
        return
    cfg = modops_c1.load_config()
    if _X1711((gated := modops_c1.gate(c1_data))):
        return
    probe_fg = modops_stability._try(lambda: modops_stability.tune(ctx, dry_run=True, preset=modops_c1._with_fg(_X256(cfg), 1)), {})
    fg_on = _X1712(c1_data)
    if (_X255(probe_fg) and _X257(probe_fg)) and (not fg_on):
        return
    if ndict((preset := (modops_stability.c1_winner_preset(ctx) or modops_stability._hw_preset(ctx)))) or _X1713(preset):
        return
    winner = modops_c1._with_fg(preset, int(fg_on))
    if (fg_rollback := (not fg_on)) and _X358(ctx):
        modops_stability._try(lambda: _tune_with_runtime(ctx, preset=winner), None)
    rep_reason = ('C1_PASS_FG_OFF' if fg_rollback else 'C1_PASS') if (rep_status := ('PASS' if (rb_status := _X1714((rb := go_readback(ctx)) or {})) == 'PASS' else 'FAIL' if rb_status == 'FAIL' else 'UNVERIFIED')) == 'PASS' else 'READBACK_' + rb_status
    _wpf(ctx, 'modops-c1.json',
        (report := _X1715('schema status reason presets winner fg_ab readback fg_rollback selected_fg vistas card render_dlls in_session', modops_c1.SCHEMA,
            rep_status, rep_reason, [mkd('name variant status reason fg vistas', winner['name'], 'fg-on' if fg_on else 'fg-off', 'PASS', gated[1], fg_on,
                c1_data['vistas'])], {'name': winner['name'], 'preset': winner}, None, rb, fg_rollback, fg_on, {r['key']: _X4126(r) for r in c1_data['vistas']}, modops_stability.graphics_card(ctx), modops_stability._render_dll_hashes(ctx))))
    ctx._go_report['quality_ladder'] = rep_status
    return _log_ret('[c1] {} ({}): winner {}, in-session single-launch'.format(rep_status, rep_reason, winner['name']), report)
def run_one_game_stage(ctx, args, entries):
    report = ctx._go_report
    budget = ctx._go_launch_budget
    if _X1716(report):
        _X1717()
        success = launch(ctx, timeout=args.launch_timeout)
        booted = _X1718((info := _X4127(ctx, {})))
        _X1719(report, "PASS" if booted else "UNVERIFIED", {"status": "PASS" if booted else "STARTUP_UNVERIFIED", "reason": "PLAIN_PROFILE_BOOT" if booted else "BOOT_FAILED"}, _X1720(info), True, _X4128(info), _X1734(info) or report[
                    "ime"], _X1733(info))
        if not (success and booted and _X1720(info) and budget.launch_attempts == 1 and _X19(budget.game_pids) and _X4747(budget)):
            report["result"] = "BOOT_UNVERIFIED"
            return 1
        report["result"], report["prune"]["reason"] = _QT175
        return 0
    report["advisor_enabled"] = (review := modops_worldqa.advisor_wanted(ctx, args))
    pfm('[verify] one game: kDataLoaded -> COC Riverwood -> walk {} s -> stability {} s, full UI+camera QA, then Whiterun and dungeon '
        'visits', modops_worldqa.WALK_SECONDS, modops_worldqa.IDLE_SECONDS)
    launch_ts = time.time()
    check_requested = bool(_X1721(args) or _X1722(args))
    pdir = _X52(ctx)
    ng_spec = (_X242(load_json(ctx.catalogue)) if _X9(ctx) and isf(ctx.catalogue) else None)
    ng_old = _json_dict(pdir / "modops-newgame-e3.json") if pdir else {}
    ng_due = (is_dict(ng_spec) and _X236(ng_spec) and _X1407(ng_spec) is not False
              and _X1723(modops_rules.decide(ctx, "new_game", _X238(ng_old) if _X1138(ng_old) else None, ("forced" if _X1409(ctx) or _X1410(_env) else ""))))
    ng_cfg = _prepare_in_session_new_game(ctx, ng_spec) if ng_due else None
    c1_due = bool(_c1_due(ctx)) if pdir else False
    report["unified_session_done"] = report["unified_c1_done"] = report["unified_e3_done"] = False
    if callable((ufn := _X1724(modops_worldqa))):
        world = ufn(ctx, args, entries, callbacks=_X4129("world review save_check visual_checks auto_repair c1 new_game tour", review, check_requested, True, True, c1_due, ng_cfg))
        if is_dict(world) and _X1138(world):
            report["unified_session_done"] = True
    else:
        import inspect as _ins
        wq_all = mk('review save_check visual_checks unified tour auto_repair new_game', review, check_requested, True, True, True, True, ng_cfg)
        if c1_due:
            wq_all['c1'] = True
        ps = try_or(lambda: _ins.signature(modops_worldqa.world_qa).parameters, {}, (TypeError, ValueError))
        wq_kw = wq_all if any(p.kind == _ins.Parameter.VAR_KEYWORD for p in ps.values()) else {k: v for k, v in wq_all.items() if k in ps}
        world = modops_worldqa.world_qa(ctx, **wq_kw)
        if is_dict(world) and _X1138(world) and (_X4130(world)):
            report["unified_session_done"] = True
    c1_res = _record_in_session_c1(ctx, world) if c1_due else None
    report["unified_c1_done"] = (not c1_due) or (is_dict(c1_res) and _X1138(c1_res))
    wng = _X1726(world) if is_dict(world) else None
    if is_dict(wng) and _X1138(wng):
        fp_ng = modops_rules.decide(ctx, "new_game", None)[0]
        _wpf(ctx, "modops-newgame-e3.json", {**wng, **({"input_fingerprint": fp_ng} if fp_ng else {})})
        report["new_game_e3"] = "PASS"
        if is_dict(_X8(ctx)):
            ctx._go_report["new_game_e3"] = "PASS"
        report["unified_e3_done"] = True
    elif ng_due:
        if is_dict(wng):
            _wpf(ctx, "modops-newgame-e3.json", wng)
        report["new_game_e3"] = wng.get("status", "FAIL") if is_dict(wng) else "NOT_RUN"
    else:
        report["unified_e3_done"] = True
    note_first_start(ctx, world)
    if check_requested:
        report["save_check"] = (save := _X1728(world) or _X4556())
        pfm('[save-check] PASS (save {:.1f} MB, reload {:g} s)', _X1729(save) / (1024 * 1024), _X1730(save)) if _X1138(save) else pfm('[save-check] {} ({})', _X1714(save), _X1731(save))
    _X1732(report, _X4131(world) or report["startup"], _X1714(world))
    report["focus_incidents"], ime = _X1733(_X2689(world)), _X1734(world) or report["ime"]
    report["ime"] = ime
    print('[ime] {} (method={}, attempts={}, readback={}, error={})'.format((_k0 := ime.get)('status', 'IME_UNVERIFIED'), _k0('method') or 'none',
            _k0('attempt_count', len(_X1735(ime))), _k0('after'), _k0('error') or 'none'))
    # IME_UNVERIFIED is visual QA evidence, not a VERIFY_PASS veto:
    w_pass, w_ok1, w_ok2 = _X1138(world), _X1743(world), _X1744(world)
    _X4132(report, w_ok1, w_ok2)
    print('[world] %s (%s; attempts %s): in-world stability %s; see modops-world.json' % (report['world_status'], _X120(world),
            modops_worldqa.attempt_chain(world), 'verified' if w_pass else 'not proven'))
    if (resend := _X1737(world)) is not None: report["coc_resend"] = resend
    if w_pass and is_dict(resend) and _X1738(_X3715(resend)): _X1739()
    if _X1740(world) and _X1741(world,
            _QT5243): pfm('[world] UNVERIFIED {}: menu responsiveness or loading stall; no coc resend', world['reason'])
    if (advisor_line := modops_worldqa.advisor_line(world)): print(advisor_line)
    gate = (w_pass and (not check_requested or _X1138(report["save_check"]))
            and _X1742(report) == "PASS"
            and w_ok1 and w_ok2 and _X1745(world)
            and not _X1746(world)
            and budget.launch_attempts == 1 + (getattr(budget, "retry", None) is not None)
            and _X19(budget.game_pids) and _X4747(budget))
    if not gate:
        report["result"], report["prune"]["reason"] = _QT177
        stalled = _X1748(world)
        if (was_crash := geq(world, "status", "CRASH")) or stalled or (check_requested and report["save_check"].get("status") == "FAIL"):
            if stalled: world = {**world, "status": "CRASH"}
            name_crash(ctx, report, world, launch_ts)
        ar_acts = _X1749(_X4133(world))
        if (ar_off := [a["culprit"] for a in ar_acts if is_dict(a) and _X1750(a) and _X1751(a)]): report["switched_off"] = _ul([*(_X1752(report)), *ar_off])
        ar_tools = [a["tool"] for a in ar_acts if is_dict(a) and _X1753(a) and _X1754(a)]
        if ar_tools: report["auto_repaired_tools"] = _ul([*(_X1755(report)), *ar_tools])
        try: fb = _X1756().demote(ctx.profile_dir, world, lambda p: _tune_with_runtime(ctx, preset=p))
        except Exception as exc: fb = pfm('[c1] perf demote failed: {}: {}', ename(exc), exc)
        if fb: pfm('[c1] perf floor failed on {}: next VERIFY uses {} (FG {})', *_X4829(fb)), report.update(c1_perf_fallback=fb)
        if was_crash: raise ModopsError(modops_worldqa.crash_message(world))
        return 1
    report["result"] = "VERIFY_UNVERIFIED"
    _X1757()
    report["prune"] = _X1758()
    try: prune(ctx, entries, archives=True)
    except _E_OSUBR as exc:
        report["prune"]["error"] = str(exc)
        if _X1759(exc) and nis(exc, DesktopLeaseError): raise ModopsError(f"prune refused: {exc}") from exc
        raise
    report["result"] = report["prune"]["reason"] = "VERIFY_PASS"
    return _log_ret("[launch] BOOTED: single verify launch (startup PASS, world PASS, game closed)", 0)
def run_acquire_only_inventory(ctx, entries, *, wait_seconds=None):
    _req((wait := _X1760(wait_seconds)) >= 0, "--acquire-only --wait-seconds must be nonnegative")
    pfm("[acquire-only] inspecting {} required archive(s); wait up to {}s; no installation",
        len((requested := [exact_nexus_file(e) if _X359(e) else e for e in entries if _X51(e, REMOTE_KINDS)
        and requires_install(ctx, e)])), wait)
    found = acquire(ctx, requested, wait_seconds=wait, force=True, on_ready=None, inventory_only=True)
    for entry in requested:
        archive = _X360(entry)
        if (name := entry['name']) in found:
            pfm("[acquire-only] FOUND entry={} archive={} source={} path={}", name, archive,
                "cache" if _in_cache(ctx, (path := found[name])) else "downloads", path)
        else:
            pfm("[acquire-only] MISSING {} file={} archive={} entry={}", "{}:{}".format(entry['modid'], entry["fileid"]) if _X359(entry) else "-:-", _X1761(entry, archive), archive, name)
    return _log_ret("[acquire-only] found {}, missing {}; exit {} (3=missing archives)".format(len(found), (missing := (len(requested) - len(found))),
        3 if missing else 0), 3 if missing else 0)
def _go_save_check_enabled(args, settings):
    _req(is_bool((configured := _X1762(settings))), 'local-settings save_check must be boolean (true or false)')
    explicit = _X1763(args)
    _ban((smoke := _X1764(args)) and _X1765(args), 'smoke requires save-check; --no-save-check is unavailable')
    return False if _X1765(args) or not (explicit or configured
        or smoke) else _log_ret('[save-check] ignored outside VERIFY (--no-world-qa)', False) if _X342(args) else _log_ret('[save-check] enabled by ' + ('--save-check' if explicit else 'smoke' if smoke else 'local-settings'), True)
def _require_smoke_plan(ctx, entries):
    if _X240(ctx) != 0:
        return
    _req((actual := smap(cfn, entries)) == (expected := smoke_names(load_json(ctx.catalogue))),
        'smoke plan changed or incomplete: missing={}; unexpected={}'.format(jcs(expected - actual), jcs(actual - expected)))
def go_compat_patches(ctx, entries):
    if ctx.dry or ctx.acquire_only: return {"status": "SKIPPED"}
    import modops_compat_patches as compat_patches
    try: summary = compat_patches.go_stage(ctx, entries)
    except Exception as exc: summary = _X1342(exc)
    for r in (_X273(rep)) if isf(rp := pf(ctx, compat_patches.REPORT_NAME)) and fmtime(rp) >= _X1766(ctx) and is_dict(rep := read_json_or(rp, {})) else ():
        if _X1767(r) and _X1768(r) and (_X1769(r) or _X1770(r) and _X361(r)):
            _req(_X1771(r), '[compat-patches] incompatible error on {}: {}'.format(_X362(r), _X1772(r)))
            _X1773(vars(ctx), _log_ret('[compat-patches] auto-disabled obsolete error mod: {} ({})'.format(r['mod'], _X362(r)), r['mod']))
    return _log_ret("[compat-patches] " + compat_patches.summary_line(summary), summary)
def _timing(ctx, stage):
    now_t, (prev, start, rows) = (time.perf_counter(), _X1774(ctx, (None, 0.0, {})))
    if prev:
        rows[prev] = r3(g0(rows, prev) + now_t - start)
        pfm("[timing] {} {:.1f}s", prev, now_t - start)
        if _X1775(ctx):
            try:
                _wpf(ctx, "modops-timings.json", rows)
            except OSError:
                pass
    ctx._timings = (stage, now_t, rows)
def go_start(args):
    require_pinned_rules((ctx := Context(args)))
    ctx._go_started = time.time()
    args._smoke = ctx.size == modops_size.SMOKE if ctx.size is not None else modops_size.profile_size(ctx) == modops_size.SMOKE
    _ban(args._smoke and _X342(args), 'smoke requires world QA; --no-world-qa is unavailable')
    args.save_check = _go_save_check_enabled(args, ctx.local_settings)
    entries = read_catalogue(ctx)
    pfm('[build] {}', build_identity())
    if _X358(ctx):
        ctx._go_launch_budget = GameLaunchBudget()
        ctx._install_memo = {}
        ctx._go_report = _go_verify_record(args)
        ctx._go_report_writable = False
        args._go_receipt_context = ctx
    return SimpleNamespace(ctx=ctx, args=args, entries=entries, requirements={'fallback': True}, progressive=False, rebuild=True, snap=None, tuning=None,
    touched=[], payload=None, deferred={}, waiting_parents=[], sorted=None, retexture=False, lod=False, open=[], relaunches=0, reused=False, pipeline_started=None, error=None)
def go_dry_run(go):
    if _X4134(go.ctx):
        try:
            from modops_requirements import audit as requirements_audit, print_summary
            print(print_summary(requirements_audit(go.ctx, offline=True, persist=False)[1]))
        except Exception as exc:
            pfm('[requirements] audit unavailable: {}', ename(exc))
    pfm('DRY-RUN: {} enabled entries for Skyrim {}; nothing written', len(go.entries), RUNTIME)
    said = _X1777().words(go.ctx)['go']
    for idx, (name, _) in enumerate((*GO_PLAN, *GO_INSTALL, *GO_BUILD, *GO_GAME), 1):
        pfm('{}. {}: {}', idx, name, said[name])
    print('Sources:', _jdumps(Counter((_X1778(e) for e in go.entries)), sort_keys=True))
    return _log_ret('Nexus is manual-click only; no website download automation', 0)
def go_preconditions(go):
    if go.ctx.acquire_only: return
    import modops_ready as ready
    free = _X1779(go.ctx.mo2).free
    for held, mark, key in ((skyrim_running(), "SKYRIM_ALREADY_RUNNING", "GAME_RUNNING"), (modops_worldqa.mo2_running(), "MO2_ALREADY_RUNNING", "MO2_OPEN"), (free < ready.MIN_FREE, "DISK_SHORT", "DISK_SHORT")):
        if held: return safe_go_failure_notice(f"[go] {mark}: " + _X1780(ready.words(go.ctx), key).format(free >> 30), GO_WAIT)
    require_job_breakaway()
    go_bsod_preflight(go.ctx)
def go_recover(go):
    initialize_go_profile_marker((ctx := go.ctx))
    require_owned_profile(ctx)
    recover_interrupted_go(ctx)
    evidence_back(ctx)
    ctx._go_report_writable = _X127(ctx)
    if ctx.acquire_only:
        return
    if modops_saves.fall_back(ctx):
        del ctx._playthrough
        go.entries = read_catalogue(ctx)
    modops_saves.repair(ctx, go.entries)
    autogen.recover_killed_lod(ctx)
    autogen.load_pending_lod(ctx)
    autogen.forgive_failures(ctx)
def go_plan(go):
    args = go.args
    due = _json_dict(_X1781((ctx := go.ctx)))
    weekly_due = _X1782(due) and _X161(due) > _X1783(_json_dict(_X4135(ctx)))
    renew_ready = _X1784(_json_dict(_X1791(ctx)))
    early_checked = False
    if _X127(ctx) and (not weekly_due) and (not renew_ready) and fastpath.proof(ctx) and _X4136(ctx) and ctx.game and _X4137(ctx):
        observed = file_version(_X1785(ctx))
        if observed == RUNTIME or observed.startswith(RUNTIME + "."):
            early_checked = True
            if (fast_code := go_decide(go)) is not None:
                return fast_code
            if _X4759(go):
                go._decided = True
                return
    before_plan_sig = lmap(_X1786, go.entries)
    if is_dict((lean_rep := modops_vfs_engine.lean_run(ctx, entries=go.entries))) and amap(_X1787, _X1788(lean_rep)):
        go.entries = read_catalogue(ctx)
    ge = go.entries
    go_texture_tier(ctx, ge)
    describe_go_resize(ctx, load_json(ctx.catalogue), ge, allow_save_loss=bool(_X1789(args)))
    enforce_install_budget(ctx, ge)
    _X1790()
    ctx.validate_live()
    if _X127(ctx) and (why := _X983().repair_game_version(ctx)):
        raise ModopsError(why)
    _req((observed := file_version(_X1785(ctx))) == RUNTIME or observed.startswith(RUNTIME + "."),
        "game runtime %s is not %s" % (observed, RUNTIME))
    import modops_models
    print(modops_models.go_status_line(ctx.profile_dir))
    if not (early_checked or ctx.acquire_only or weekly_due or renew_ready):
        if (fast_code := go_decide(go)) is not None:
            return fast_code
        if _X4759(go):
            go._decided = True
            return
    if weekly_due:
        try:
            run_update(argparse.Namespace(**_X4138(vars(args))))
        except (ModopsError, RuntimeError, OSError, ValueError) as exc:
            pfm("[update] 每週更新檢查沒有完成（{}），沿用目前的版本", _err(exc))
        go.entries = read_catalogue(ctx)
    ctx._fomod_decider = _part(_X1042().decide_fomod_choice, texture_tier=_X59(ctx))
    go_compat_patches(ctx, go.entries)
    go_renewal(ctx)
    from modops_requirements import curated_only
    try:
        from modops_requirements import audit as requirements_audit, print_summary
        go.entries, go.requirements = requirements_audit(ctx)
        if ctx._texture_tier:
            apply_texture_variants(ctx, go.entries)
        print(print_summary(go.requirements))
    except Exception as exc:
        print("[requirements] audit unavailable: " + ename(exc))
        go.entries = curated_only(ctx, read_catalogue(ctx))
    ge = go.entries
    _require_smoke_plan(ctx, ge)
    enforce_install_budget(ctx, ge)
    if early_checked and lmap(_X1786, ge) == before_plan_sig:
        go._decided = True
    if ctx.acquire_only:
        return run_acquire_only_inventory(ctx, ge, wait_seconds=args.wait_seconds)
def go_renewal(ctx):
    path = _X1791(ctx)
    if ctx.acquire_only or nisf(path) or (not (ready := _X363(rev := _json_dict(path)))):
        return
    import modops_saves, modops_size, modops_sources
    slot = ""
    try:
        sm = modops_saves.mode(ctx)
        cached = _X1792(ctx)
        ctx._plan_review_renewal_spec = None
        spec = cached[1] if cached and _X149(cached, sm) and _X1794(cached) else modops_sources.discover_renewal_spec(ctx, discover=True, write=False,
            save_mode=sm)
        unheld = excl((live_ready := [s for s in ready if _X1795(spec["plan"], s) == "UPGRADE_REPLACE"]),
            (held := [s for s in live_ready if modops_saves.waits(ctx, next((modops_size._mod_name(c) for c in _X1796(spec["slots"], s) if _X1797(c, _X4139(spec["plan"], s)))))]))
        hd = {'held': sorted({*_X364(rev), *held})} if held else {}
        if live_ready != list(ready) or (not unheld and held):
            write_json(path, {**rev, "ready": unheld, **hd})
        if not (slot := (unheld[0] if unheld else None)):
            return
        why = _promote_renewals(ctx, {**spec, "slots": {slot: _X1798(spec, slot)}})
        write_json(path, {**rev, "ready": [s for s in unheld if s != slot], **hd, **({"failed": {**_X1799(rev), slot: why}} if why else {})})
    except (ModopsError, RuntimeError, OSError, ValueError, KeyError) as exc:
        why = _err(exc)
    return _log_ret(f"[renew] {slot or "renewal"}: " + (f'沒有替換（{why}），維持原本的模組' if why else "已換成較新的模組"), not why)
def go_decide(go):
    if _X1800(go):
        go._decided = False
        return
    entries = go.entries
    go.progressive = (ctx := go.ctx)._size_selected > modops_size.VERIFIED_MAX or isf(_X332(ctx, modops_vfs_engine.LAST_GOOD))
    if _X365(ctx._go_report):
        return
    since = fastpath.stored_pipeline_started(ctx)
    size = _json_dict(_X1801(ctx))
    if go.progressive and since and _X1802(size) and _X1803(size) and _X366(ctx) and _X4760(ctx) and nany((fmtime(a) >= since and _archive_ext(a) for a in _nexus_watch_files(ctx))):
        entries = [e for e in entries if ncfnin(e, smap(cf, size['deferred_names']))]
    if not fastpath.current(ctx, entries, requires_install=requires_install):
        go.rebuild, go.pipeline_started = _QT178
        return
    if (gates := critical_gate_failures(ctx, pipeline_started=since)):
        go.rebuild, go.pipeline_started = _QT178
        return _log_ret('[fastpath] critical gate open (%s): full prelaunch pipeline required' % jc(_X1804(gates)))
    _X1805()
    go.entries = entries
    go.rebuild = False
    go.pipeline_started = since
    if not go_tested(go):
        return
    ctx._go_report_writable = False
    return go_final_gate(ctx)
def go_tested(go):
    inst = _X1806((_v3 := go.ctx))
    _v3._fastpath_install = None
    return False if _X365(_v3._go_report) or go.relaunches or _X1807(go.args) else _log_ret('[go] '
        + (f'game QA due: {why}' if (why := (fastpath.untested(_v3, install_files=inst) or _c1_due(_v3)
            or ('' if (gate := modops_ready.gate(_v3))['ready'] else 'final gate: ' + _X367(gate)))) else '這組模組上次已通過測試，內容沒有變動，不必再啟動遊戲'), not why)
def go_final_gate(ctx, result=None):
    result = result or modops_ready.reconfirm(ctx)
    return _log_ret(jn(("[go] " + line for line in modops_ready.gate_lines(result))), 0 if result["ready"] else 1)
def _move_into(source, target):
    if nexi(target): return mkdirp(target), _X914(source, target)
    for p in _X1017(source):
        (_move_into(p, dest) if isd(dest := _ci_child(target, p.name) or target / p.name) and isd(p) else
            _X914(p, _hidden_name(dest) if exi(dest) else dest))
    source.rmdir()
def _read_profile_strict(pf):
    eol = "\r\n" if b"\r\n" in (raw := pf.read_bytes()) else "\n"
    for enc in (("utf-8-sig",) if raw.startswith(b"\xef\xbb\xbf") else ("utf-8", "cp1252", *(() if not_nt() else ("mbcs",)))):
        try: return raw.decode(enc), enc, eol
        except UnicodeDecodeError: continue
    raise UnicodeDecodeError("utf-8", raw, 0, _X1808(len(raw)), f"undecodable profile file: {pf}")
def _other_enabled_plugins(ctx, skip_cf):
    dirs = [_mod(ctx, m) for m in enabled_mods(ctx.profile_dir) if cfne(m, skip_cf)] if _X52(ctx) and _X4095(ctx) else []
    if _X48(ctx):
        ap(dirs, _X215(ctx))
    return (smap(_low, (paths := [p for d in dirs if isd(d) for p in try_or(lambda d=d: _X1017(d), (), OSError) if isf(p)
        and _suf(p) in _PLUGIN_EXTS])), paths)
def adjust_installed(ctx, entries):
    for entry in entries:
        if not _plain_dir((folder := _mod(ctx, entry['name']))):
            continue
        for sub in [p for p in folder.iterdir() if cfin(p.name, LONE_FOLDERS) and _plain_dir(p)]:
            _log_ret('[install] {}: moved {}/ under meshes/'.format(entry['name'], sub.name), _move_into(sub, folder / LONE_FOLDERS[ncf(sub)]))
        meta = installed_meta(ctx, entry)
        wanted = normalized_exclusions(entry)
        if _X160(entry, REMOTE_KINDS) or not meta or cfs(_X123(meta)) == cfs(wanted):
            continue
        back = [(p, _find_ci_file(folder, p + '.mohidden')) for p in _X123(meta) if cfnin(p, cfs(wanted))]
        if any((not hidden and _find_ci_file(folder, p) is None for p, hidden in back)):
            continue

        def is_rp(w):
            return '/' not in w and _suf(Path(w)) in _PLUGIN_EXTS
        to_hide = [p for p in (_find_ci_file(folder, w) for w in wanted) if p is not None]
        other_plugs, other_paths = _other_enabled_plugins(ctx, _low(folder)) if (root_hide := {_low(p) for p in to_hide if p.parent == folder
            and _suf(p) in _PLUGIN_EXTS}) or amap(is_rp, wanted) else (set(), [])
        if (need_chk := (root_hide - other_plugs)):
            for pp in [*other_paths, *[p for p in folder.iterdir() if isf(p) and _suf(p) in _PLUGIN_EXTS and (_low(p) not in root_hide)]]:
                if (hit := (need_chk & try_or(lambda p=pp: cfs(_vfs_tes4(p)['masters']), set(), (OSError, ValueError, _serr)))):
                    raise ModopsError('EXCLUDE_MASTER_REFERENCED: {} is required by {}'.format(sorted(hit)[0], pp.name))
        for hidden in (h for _, h in back if h):
            _X914(hidden, hidden.with_name(hidden.name[:-len('.mohidden')]))
        for path in to_hide:
            _X914(path, _X219(path))
        hid_plugs = {_low(Path(w)) for w in wanted if is_rp(w) and _find_ci_file(folder, w) is None
            and (_find_ci_file(folder, w + '.mohidden') is not None)}
        upd_meta = {**meta, 'excluded': wanted}
        if hid_plugs and _X115(meta):
            upd_meta['plugins'] = cf_excl(meta['plugins'], hid_plugs)
        if (strip_plugs := (hid_plugs - other_plugs)) and _X52(ctx):
            for fn in _QT25:
                if isf((pf := _pf(ctx, fn))):
                    text, enc, eol = _read_profile_strict(pf)
                    lines = text.splitlines()
                    if lne((kept := [ln for ln in lines if _scf(_X24(ln)) not in strip_plugs]), len(lines)):
                        atomic_replace_bytes(pf, (eol.join(kept) + (eol if kept else '')).encode(enc), durable=True)
        write_json(folder / '.modops-install.json', _log_ret('[install] %s: excluded files applied in place' % entry['name'], upd_meta))
        _X1809(vars(ctx)).clear()
def go_snapshot(go):
    adjust_installed((ctx := go.ctx), (entries := go.entries))
    ctx.seven_zip = ensure_7zip(ctx)
    if needs_pandora(entries): ctx.pandora = with_dotnet(ctx, ensure_pandora, ctx)
    print(('[plan] %s selected catalogue entries' % len(entries)))
    pfm('[plan] size {}: {} selected catalogue entries ({} entries belong to larger sizes)', ctx._size_selected, len(entries), ctx._size_higher_count)
    if modops_size.size_label(ctx._size_selected) == "UNVERIFIED":
        pfm('[size] {} UNVERIFIED: sizes above {} have no static unattended-install audit', ctx._size_selected, modops_size.VERIFIED_MAX)
    modops_stability.hardware_report(ctx, dxgi=True)
    if (disk := modops_stability.disk_preflight(ctx, entries))["warnings"]: print("[disk-preflight] " + _X4141(disk))
    print_incomplete_payload(payload_report(ctx, entries))
    root_files = suniq(check_skse_sources(ctx) + _X4540(ctx.game) + _X4558())
    go.touched = [e["name"] for e in entries if _X51(e, REMOTE_KINDS) and (flattened_install(_mod(ctx, e["name"])) or requires_install(ctx,
            e))] + ["ModOps - MCM Presets", "ModOps - CHT Fill", "ModOps - CHT Lstring Repair", "ModOps - First Run"]
    if env("MODOPS_SKSE_ARCHIVE"): go.touched.append("SKSE Scripts")
    reserved_sep = set(_separator_inputs(ctx, entries))
    if isd(_mod(ctx)): go.touched += [f.name for f in _mod(ctx).iterdir() if _low(f) not in reserved_sep and _separator_managed(f)]
    stale = lvals({_low(p): p for p in (*autogen.stale_dyndolod_resources(ctx, entries), *stale_owned_mods(ctx, entries))})
    go.touched += [p.name for p in stale]
    ctx._modops_created_separators = set()
    go.snap = ctx._go_rollback_snapshot = snapshot(ctx, mods=go.touched, game_files=root_files)
    retire_stale_owned_mods(ctx, stale)
    autogen.disable_extra_dyndolod_resources(ctx, entries)
def go_install(go):
    ctx = go.ctx
    entries = go.entries
    _X1811()
    from modops_requirements import audit_installed_masters, curated_only, deactivate_waiting_parents, print_summary
    refusal = None
    refused_names = set()
    if (audited := _X368(go.requirements)):
        try:
            go.waiting_parents = deactivate_waiting_parents(ctx, entries, pending_providers=scheduled_provider_names(ctx, entries))
        except ModopsError as exc:
            refusal = str(exc)
            refused_names = set(_X1812(exc, ()))
            pfm('[requirements] REFUSED unsafe deactivation: {}; offering required Nexus downloads', refusal)
            pfm('[requirements] WARNING: unsafe deactivation skipped; parents kept as they were: {}', refusal)
    mkdirs(_mod(ctx))
    ensure_skse(ctx)
    ensure_engine_part2(ctx)
    try:
        first_run = modops_first_run.install(ctx)
    except modops_first_run.FirstRunError as exc:
        raise ModopsError(f'[first-run] prelaunch component FAILED: {exc}') from exc
    pfm('[first-run] {} {}', *_X4905(first_run))
    waiting = {}
    installed = set()
    ready_mods = {cfn(row) for row in entries if not requires_install(ctx, row)}

    def _is_t12(e):
        return entry_category(e) == 'Patches' or _X1813(e)
    orig_entries = go._orig_entries = list(entries)
    ordered_entries = _X3132(sk(enumerate(entries), lambda ie: (1 if _is_t12(ie[1]) else 0, ie[0])))
    sched_cf = smap(cfn, entries)
    non_t12 = {cfn(e) for e in entries if not _is_t12(e)}

    def _edep(e):
        return smap(cf, _X370(e)) | smap(cf, _X371(e)) & sched_cf

    def _drain(allow_t12=False):
        changed = True
        while changed:
            changed = False
            for name, (cand, payload_archive) in sorted(((n, row) for n, row in waiting.items() if _edep(row[0]) <= ready_mods and (allow_t12
                or not _is_t12(row[0]) or non_t12 <= ready_mods)), key=lambda x: 1 if _is_t12(_X372(x)) else 0):
                try:
                    install_one(ctx, cand, payload_archive, replace=isd(_mod(ctx, cand['name'])))
                except (ModopsError, zipfile.BadZipFile, _zerr, _SubTimeout, UnicodeError, RuntimeError) as exc:
                    if not (go.progressive and deferrable_install_error(exc)):
                        raise
                    go.deferred[name] = _log_ret('[install] {} {}: {}'.format('DEFERRED FOMOD' if isinstance(exc, FomodEscalation)
                        or 'FOMOD' in str(exc) else 'DEFERRED', name, exc), _err(exc))
                else:
                    ready_mods.add(name.casefold()) or installed.add(name)
                del waiting[name]
                changed = True
                if not _is_t12(cand):
                    break

    def install_arrival(entry, archive):
        waiting[entry['name']] = (entry, archive)
        _drain(False)
    try:
        incoming = acquire(ctx, ordered_entries, wait_seconds=0 if go.progressive else go.args.wait_seconds, on_ready=install_arrival,
            deferred=go.deferred if go.progressive else None)
    except ModopsError as exc:
        if refusal is None and (_X4761(go)) or _X1814(str(exc)) or 'manually clicked Nexus downloads' not in str(exc):
            raise
        outstanding = [e for e in entries if _X121(e) and _X373(e, _X136(ctx, {})) and requires_install(ctx, e)]
        if _X4761(go) and (not (outstanding and refused_names and all((_X374(e) and all_cfin(e['auto_requirement_of'],
            refused_names) for e in outstanding)))):
            raise
        incoming = {}
        pfm('[requirements] WARNING: {}', str(exc))
    _drain(True)
    if go.progressive and (unready := {cfn(e) for e in entries if _X119(e, go.deferred) or _X119(e, waiting) or (_X51(e, REMOTE_KINDS)
        and _X373(e, installed) and _X373(e, _X136(ctx, {})) and requires_install(ctx, e))}):
        while (more := {cfn(e) for e in entries if ncfnin(e, unready) and unready & _edep(e)}):
            unready |= more
        ctx._go_deferred = sorted((e['name'] for e in entries if ncfin(e, unready)))
        entries = [e for e in entries if ncfnin(e, unready)]
        waiting = _log_ret('[acquire] DEFERRED {} entry(s) pending download/FOMOD; size {} continues with {} ready mods'.format(len(unready),
            ctx._size_selected, len(entries)), {})
    if waiting:
        _req(refusal is not None, 'downloaded parent(s) waiting for required installed mods: ' + jcs(waiting))
        pfm('[requirements] WARNING: downloaded mods held for dependencies: {}', jcs(waiting))
    if refusal is not None:
        pfm('[requirements] waiting for {} new requirement(s): {} (parents kept as they were)',
            len((missing_req := [e['name'] for e in orig_entries if _X374(e) and nisd(_mod(ctx,
                e['name']))])), jcs(missing_req) or 'none')
        if missing_req:
            print('[requirements] WARNING: manual Nexus files outstanding; review modops-nexus-click.html')
    if audited:
        try:
            entries = audit_installed_masters(ctx, entries, go.requirements)
            print(print_summary(go.requirements))
        except Exception as exc:
            pfm('[requirements] audit unavailable: {}', ename(exc))
            entries = curated_only(ctx, entries)
    entries = retire_superseded(ctx, entries)
    _require_smoke_plan(ctx, entries)
    go.entries = entries
    go.payload = payload_report(ctx, entries, [e['name'] for e in entries if _X119(e, incoming) or _X119(e, installed)])
    print_incomplete_payload(_X1815(go.payload))
    repair_mod_acls(ctx)
def retire_superseded(ctx, entries):
    import modops_saves as _saves
    active = _saves._active(ctx) if (save := (None if _X1789(ctx) else _saves.playthrough(ctx))) else None
    live = {cfn(e) for e in entries if isd((md := _mod(ctx, e['name']))) and (not _no_game_payload(md, e))}
    drop = smap(cfn, (cands := [e for e in entries if _X56(e) and is_list((sb := _X1816(e))) and sb and all_cfin(sb, live)]))
    if save and drop:
        while True:
            if not (kept := {cfn(e) for e in cands if ncfin(e, drop) and isd((md := _mod(ctx, e['name']))) and _saves.unsafe(save, [md],
    [_mod(ctx, str(s)) for s in e['superseded_by']], active, drop)}):
                break
            drop -= kept
    if not drop:
        return entries
    repo_cat = (ROOT / 'config/modlist-catalog.json').resolve()
    if not _dry(ctx) and _X9(ctx) and isf((cp_cat := Path(ctx.catalogue))) and (cp_cat.resolve() != repo_cat):
        write_catalogue(cp_cat, {**(raw := load_json(cp_cat)), 'entries': [{**r, 'enabled': False} if is_dict(r) and _X45(r) in drop else r for r
    in _X167(raw)]})
        ctx._selected_catalogue_hash = hash_file(cp_cat)
    gone = set(drop)
    while (more := {cfn(e) for e in entries if ncfnin(e, gone) and any((cfin(n, gone) for k in _QT24 for n in gseq(e, k)))}):
        gone |= more
    return [e for e in entries if ncfnin(e, gone)]
def deferrable_install_error(exc):
    return False if _X1759(exc) and nis(exc, NotImplementedError) and (not (type(exc) is RuntimeError
    and _QR179.search(str(exc)))) else nrx(_QR180, str(exc))
def go_profile(go):
    ctx = go.ctx
    try: _X4142(ctx)
    except OSError as exc: pfm('[mcm] warning: cannot create preset overlay: {}', exc)
    hide_stale_generator_copies(ctx)
    hide_excluded_local_files(ctx, go.entries)
    hide_dead_rule_files(ctx)
    try:
        if modops_sort.write_purposes(ctx):  # mods that joined without a Chinese note
            made = _X177(load_json(ctx.catalogue)["entries"])
            for e in go.entries: e.update({k: v for k in _QT23 if (v := g2(made, e["name"], k))})
    except Exception as exc: pfm('[mo2] new mods get their note later: {}', _err(exc))
    _X1817()
    write_profile(ctx, go.entries)
    if isf(s_ini := _X1294(ctx)):
        upd_s = _QR181.sub(r"\1=true", (raw_s := profile_text(s_ini)))
        for k in _QT22:
            if not _rsearch(rf"(?im)^{k}\s*=", upd_s): upd_s = upd_s.rstrip() + f"\n{k}=true\n"
        if upd_s != raw_s: write_text(s_ini, upd_s)
    path = modops_size.commit_go_size(ctx, load_json(ctx.catalogue))
    if names := _X1818(ctx): write_json(path, _X1819(load_json(path),
        len(names), names, go.deferred, _X4143(ctx),
    ))
def go_settings(go):
    _X1820()
    ctx = go.ctx
    go.tuning = modops_stability.tune(go.ctx)
    try:
        report = modops_mcm.apply(ctx.mo2, ctx.profile_dir, (presets := load_json(ROOT / 'config/mcm-presets.json')), dry_run=False, snapshot_dir=go.snap)
        require_mcm_presets(report)
        go_mcm_verify(ctx, presets, report)  # E6a
        modops_mcm.apply_runtime_settings(ctx)
    except ModopsError:
        raise
    except Exception as exc:
        raise ModopsError(f'[mcm] preset application FAILED: {exc}') from exc
    try:
        pfm('[oar] {}', _X1821().apply(ctx))
    except Exception as exc:
        pfm('[oar] the animation order stays as it is: {}', _err(exc))
    _CHT_FOLDER_CACHE.clear()
def go_clean_plugins(ctx):
    pfm('[clean-masters] {}', _jdumps(clean_official_masters(ctx)))
    try:
        if not (dirty := modops_vfs_engine.dirty_plugins(ctx)['clean']):
            return False
        paths = plugin_paths(ctx.mo2, ctx.game, (enabled := ordered_mods(ctx.profile_dir)))
        if _X52(ctx) and _X4083(ctx):
            _ad = _X959()
            if (skp := [n for n in dirty if (pr := _X1532(paths, cf(n))) and _ad.is_adopted_immutable(pr, ctx)]):
                pfm('[clean-plugins] skipped adopted immutable: {}', jc(skp))
                dirty = excl(dirty, skp)
            if not dirty:
                return False
        if xedit_executable(ctx) is None:
            _X1822().ensure_xedit(ctx)
        snapshot(ctx, mod_files=[_X1569(paths, n.casefold()) for n in dirty], include_profile=False)
        rows = run_quick_auto_clean(ctx, dirty, enabled)
    except _EL1 as exc:
        return _log_ret(f'[clean-plugins] skipped: {_err(exc)}', False)
    pfm('[clean-plugins] {}', _X1126((f"{r['plugin']} {r['status']}" + (' (%s)' % r['reason'] if _X120(r) else '') for r in rows)))
    return amap(_X1823, rows)
def _active_set(ctx): return frozenset(map(cf, active_plugins_list(ctx.profile_dir)))
def go_sort(go):
    from modops_stability import _sync_active_plugins_after_isolation, capacity, LOOT_PIN, loot_sort, skse_scan
    ctx = go.ctx
    first_install = nisf((masterlist := (go.ctx.tools / 'loot-data/games/Skyrim Special Edition/masterlist.yaml')))
    if go.sorted is None:
        go_clean_plugins(ctx)
    _X1824()
    prev_tx = _X375((rel_m := _X1825())._act_txs(ctx))
    ctx._in_go_sort = True
    try: cap = annotate_plugin_light_mismatches(ctx, capacity(ctx, fix=True), go.entries)
    finally: ctx._in_go_sort = False
    if (new_inv := [g for t in rel_m._act_txs(ctx) if _X376(t, prev_tx) for g in _X377(t)]):
        rel_m.invalidate_step6_receipts(ctx, new_inv)
    write_state_receipt(ctx, 'modops-capacity.json', cap)
    _req(_X1826(cap), 'plugin capacity exceeded; see modops-capacity.json')
    plugin_gate(ctx, fix=True)
    _X1827()
    if _X1828((scan := skse_scan(ctx, fix=False, exempt_mods=_X93(_X340(load_json(ctx.catalogue)))))):
        print('[skse-scan] %s mods rejected in the latest matching-runtime log' % _X1829(scan))
    _wpf(ctx, 'modops-skse-scan.json', scan)
    _sync_active_plugins_after_isolation(ctx)
    pfm('[loot] LOOT {} on a plugin-only view outside MO2 (pinned hash)', LOOT_PIN['tag'])
    loot = go_loot(ctx, loot_sort)
    if first_install and isf(masterlist) and go_clean_plugins(ctx):
        loot = go_loot(ctx, loot_sort)
    lock_lod_order(ctx)
    _wpf(ctx, 'modops-loot.json', loot)
    go.sorted = _active_set(ctx)
def _tex_fail_msg(rep):
    return 'purple texture gate FAIL (%s winning meshes outside allowlist%s); see modops-textures.json' % (
        _X1834(rep), (', %s corrupt NIF(s)' % nc) if (nc := _X1463(rep)) else '')
def _finish_tex_qa(ctx, entries, rep, touched):
    if _X1830(rep, 'purple_gate') and (made := repair_textures(ctx, rep)):
        rep = run_texture_qa(ctx, entries, changed_mods=[*touched, *made])
    return _auto_quarantine_purple(ctx, entries, rep, touched)
def go_textures(go):
    go_deleted_records_gate((ctx := go.ctx))
    if {'pgpatcher', 'bodyslide'} & (try_or(lambda: modops_rules.pending(ctx), {}, Exception) or {}).keys():
        go.retexture = True
        return _log_ret('[textures] deferring pre-generate texture QA (pgpatcher/bodyslide DUE)')
    pg = _X1831((rep := _finish_tex_qa(ctx, go.entries, run_texture_qa(ctx, go.entries, changed_mods=go.touched), go.touched)))
    dyn = _X1832(rep) or sum((1 for r in _X273(rep) if is_dict(r) and _X274(r) and ('dyndolod output' in _X243(r))))
    pg_ok = not pg or (any(('pgpatcher output' in cfn(e) for e in go.entries if _X46(e))) and find_pgpatcher(ctx) is not None)
    _req(_X337(rep) or (not _X1463(rep) and bool(pg + dyn) and _X1833(rep, pg + dyn) and pg_ok),
        _tex_fail_msg(rep))
    go.retexture = _X378(rep) or _X1835(rep, 'purple_gate')
def go_generate(go):
    ctx = go.ctx
    _X1836()
    go_lstring_repair(ctx)
    _X1837()
    go.retexture |= bool(generate(ctx, go.entries))
    if hide_stale_generator_copies(ctx): write_profile(ctx, go.entries, keep_plugin_order=True)
    go_e5_report(ctx)  # E5: a FAIL stops go after generate
    plugin_gate(ctx, fix=True)
    repair_active_masters(ctx)
    if _active_set(ctx) != go.sorted:
        _X1838()
        go_sort(go)
def go_lod(go):
    ctx = go.ctx
    go.lod = _X241(result := run_lod_chain(go.ctx, go.entries))
    if (failed := lod_grass_failure(result, None)):
        ap(go.open, _log_ret(f'[lod] {failed}：遠景 LOD 沒有建好，其他項目繼續，下次會再試', failed))
    if _X4762(go):
        return
    if amap(_X247, _X246(ctx) or ()):
        go.retexture = True
        modops_mcm.apply_runtime_settings(ctx)
    if enable_lod_outputs(ctx, autogen.lod_chain_state(ctx)['present'], go.entries):
        plugin_gate(ctx, fix=True)
        repair_active_masters(ctx)
    lock_lod_order(ctx)
def go_patch(go):
    _X1839()
    go_classic_mcm(go.ctx)
    go_conflict_patch(go.ctx, go.entries)
def go_lod_patch(go):
    if _dry((ctx := go.ctx)):
        return
    if amap(_X247, _X246(ctx) or ()):
        before = _X1840(ctx._go_report)
        if _X241(go_conflict_patch(ctx, go.entries) or {}) and before:
            ctx._go_report['conflict_patch'] = before
    vis = conflicts.plugin_paths(ctx.mo2, ctx.game, conflicts.ordered_mods(ctx.profile_dir))
    eff = conflicts.effective_load_order([*BASE_MASTERS, *tr.active_plugins(ctx.profile_dir)], vis, implicit=tr._implicit_plugins(ctx))
    ctx._go_report['lod_patch'] = (res := modops_lod.build_lod_patch(ctx, cf_keep(eff, vis), vis))
    lp = modops_lod.LOD_PATCH_ESP
    if _X1841(res):
        _conflict_patch_rows(ctx, [], mod=modops_lod.LOD_PATCH_MOD, own={cf(lp)})
    elif _X135(res, _QT5204) and _X306(res) > 0:
        _conflict_patch_rows(ctx, [lp], mod=modops_lod.LOD_PATCH_MOD, own={cf(lp)})
        lock_lod_order(ctx)
def go_chinese(go):
    ctx = go.ctx
    _X1842()
    localize(ctx, go.entries)
    _X1843()
    repair_cht_fill_private_acl(ctx)
    go_cht_fill(ctx, lstring=any(g2(ctx._go_report, k, "status") == "GENERATED" for k in ("conflict_patch", "lod_patch")))
    if ctx.lang != "en": __import__("modops_model_translate").go_model_translation(ctx, refill=lambda: go_cht_fill(ctx, lstring=False))
def go_faces(go):
    _X1845()
    go.retexture |= _X1846(go_face_forward(go.ctx, go.entries) or {})
def go_grass(go):
    ctx = go.ctx
    unsafe = []
    if modops_done.grass_off(ctx): return _log_ret("[grass] this list uses no grass cache")
    def build(c, **kw):
        try: return modops_stability.grass_precache(c, **kw)
        except Exception as exc:
            if _grass_safety_failure(exc): ap(unsafe, exc)
            raise
    try: inputs = modops_ngio.fingerprint(ctx)
    except Exception: inputs = ""
    result = autogen.grass_after_verify(ctx, _scale(ctx), autogen.default_hooks(ctx), grass_precache=build, fingerprint=inputs)
    try: grass = {} if unsafe else ({"status": result["cache"]} if _X241(result) and _X1847(result) else build(ctx, execute=False))
    except _E_OSUBT as exc: grass = st_r("SKIPPED", str(exc))
    if unsafe: raise unsafe[0]
    grass.update(runtime_evidence="UNVERIFIED", policy=grass_apply_policy(ctx, grass), **({"build": result} if _X1848(result) else {}))
    _wpf(ctx, "modops-grass-status.json", grass)
    pfm('[grass] {}: cache {}; offline evidence only, runtime UNVERIFIED', _X17(result), grass['status'])
    if failed := lod_grass_failure(None, result): ap(go.open, _log_ret(f"[grass] {failed}：草地快取沒有建好，其他項目繼續，下次會再試", failed))
def go_asset_pack(go):
    if _dry((ctx := go.ctx)) or _X1849(ctx):
        return
    if _X379(res := _X1825().pack_loose_asset_packs(ctx, force=_X41(ctx))):
        ctx._go_report['asset_packs'] = res
        go.retexture = True
    return res
def go_gates(go):
    go_asset_pack(go)
    _wpf((ctx := go.ctx), 'modops-baseline.json', (baseline := modops_stability.baseline_status(ctx, (entries := go.entries))))
    _req(baseline['ready'], 'stability baseline missing/outdated: ' + jc((x['name'] for x in baseline['blockers'][:12]))
    + ' (see modops-baseline.json). Installation retained for resumability.')
    if baseline['unverified']:
        pfm('[baseline] UNVERIFIED publisher/runtime or installed versions: {}', jc(baseline['unverified'][:14]))

    def _gate_lo():
        plugin_gate(ctx, fix=True)
        repair_active_masters(ctx)
        _ban((gone := modops_saves.lost(ctx)), modops_saves._say(ctx, 'lost', (', ' if _en(ctx) else '、').join(gone[:3])))
    _gate_lo()
    require_generator_ownership(ctx)
    require_valid_load_order(ctx)
    _wpf(ctx, 'modops-order.json', {'schema': 'modops.order.v1', 'problems': (wrong := modops_sort.problems(ctx))})
    print('[order] %s problem(s): translated copies carry the game data of their mod, patches win over the mod they are made for' % len(wrong))
    go.open += [_log_ret('[order] ' + line, line) for line in wrong[:20]]
    go_refcount_report(ctx)
    cap = post_cht_capacity_gate(ctx, modops_stability.capacity, entries)
    q_any = False
    try:
        report = modops_vfs_engine.compat(ctx, entries=entries, payload=go.payload)
        if not _dry(ctx):
            import modops_autodebug as ad
            for _ in range(len(entries) + 1):
                if not (got := [q for m in sorted({r['name'] for r in _X1850(report) if _X236(r) and any((_X1851(a) and _X1852(a)
    and _X135(a, _QT_BAD_DLL) for a in _X1853(r)))}) if ad.can_quarantine(ctx, m, entries)[0] and _X357(q := ad.quarantine(ctx, m, entries))]):
                    break
                q_any = True
                _X1662(vars(ctx)).update((qmods := [x for q in got for x in _X1854(q, (q['mod'],))]))
                if is_list(go.payload):
                    qset = cfs(qmods)
                    go.payload = [r for r in go.payload if not (is_dict(r) and _X45(r) in qset)]
                report = modops_vfs_engine.compat(ctx, entries=entries, payload=go.payload)
        print(modops_vfs_engine.compat_summary(report))
    except Exception as exc:
        raise ModopsError('[compat] compat check unavailable: {}: {}'.format(ename(exc), exc)) from exc
    require_compatible_plugins(report)
    if q_any:
        _gate_lo()
        require_valid_load_order(ctx)
    if go.lod:
        go_lod_gate(ctx, cap)
    if go.retexture:
        lod_mods = lflt(is_text, _X1855(autogen.lod_chain_state(ctx))) if _X134(ctx) else []
        pack_mods = ['ModOps - Asset Packs'] if _X1856(ctx._go_report) else []
        tex_rep = run_texture_qa(ctx, entries, changed_mods=[*(touched := _X4516(go) or []), *(e['name'] for e in entries if _X272(e)), *lod_mods, *pack_mods,
            'ModOps - Conflict Patch', 'ModOps - CHT Fill'])
        if (not _dry(ctx)) and (_X1831(tex_rep) or _X1463(tex_rep)) and isd((pg_out := _X1334(ctx))) and (pruned := _prune_pgpatcher_purple(ctx, pg_out, entries, rep=tex_rep)):
            pfm('[textures] pruned {} PGPatcher Output mesh(es) with missing diffuse textures', pruned)
            if isf((pg_st := pg_out / '.modops-generate.json')) and (pg_rec := _json_dict(pg_st)):
                write_json(pg_st, {**pg_rec, 'output_sha256': folder_digest(pg_out, _PLUGIN_EXTS)})
            tex_rep = run_texture_qa(ctx, entries, changed_mods=(pg_out.name,))
        tex_rep = _finish_tex_qa(ctx, entries, tex_rep, touched)
        _req(_X337(tex_rep), _tex_fail_msg(tex_rep))
    ctx._go_report['static_checks'] = _X1857().static_findings(ctx)
    for line in ctx._go_report['static_checks']:
        pfm('[static] {}', line)
    if _X134(ctx) and callable((sg_fn := _X1858(modops_vfs_engine))):
        try:
            vis_g = conflicts.plugin_paths(ctx.mo2, ctx.game, conflicts.ordered_mods(ctx.profile_dir))
            eff_g = conflicts.effective_load_order([*BASE_MASTERS, *active_plugins_list(ctx.profile_dir)], vis_g, implicit=implicit_game_plugins(ctx))
            ctx._go_report['v1113_static_gates'] = (sg_res := sg_fn(ctx, eff_g, vis_g, emit_seq=False))
            if is_dict(sg_res):
                for fd in _X380(sg_res)[:20]:
                    pfm('[static-v1113] {}', fd)
                if (blk_g := _X1859(sg_res)):
                    go.open += lmap(str, blk_g[:20])
                _ban(_X265(sg_res) or bool(blk_g), 'v1113 static gates FAIL: ' + jc(map(str, (blk_g or _X380(sg_res))[:4])))
        except ModopsError:
            raise
        except Exception as exc:
            pfm('[static-v1113] skipped: {}', ename(exc))
def go_lod_gate(ctx, cap):
    is_master, tail, masters_of = _lod_order_inputs(ctx)
    is_light, where = _esl_lookup(ctx)
    _wpf(ctx, modops_lod.GATES_FILE, (report := modops_lod.post_lod_report(
        ctx, cap, implicit=cf_keep(implicit_game_plugins(ctx), where),
        is_master=is_master, is_light=is_light, tail=tail, masters_of=masters_of,
        fingerprint_now=autogen.lod_fingerprint(ctx), count_refs=modops_vfs_engine.count_refs,
    )))
    _req(_X1860(report), f"LOD gate FAIL ({modops_lod.GATES_FILE}): " + _X1126(report["problems"][:4]))
def go_final_scan(go):
    final_english_report(go.ctx)
    require_critical_gates(go.ctx)
def go_gpu_wait(go):
    _ban((dry := modops_ready.dry_judges((_v4 := go.ctx))),
        'AI quota exhausted (%s); no model can review the game screen. Testing resumes automatically when quota returns.' % jc(dry) if _X7(_v4) == 'en' else 'AI 額度用完（%s），測試畫面沒有人能判讀；額度恢復後會自動接續' % _X1861(dry))
    if not _en(_v4) or cht_fill_enabled(_v4.profile_dir):
        check_cht_fill_receipt(_X1602(_v4), 'before-launch', cht_fill_enabled(_v4.profile_dir))
    game_launch_claim(None)
def go_again(go):
    fresh_tools = excl(_X1755((report := go.ctx._go_report)), _X1862(report))
    if go.relaunches >= CRASH_RELAUNCHES or not (_X1863(report) or fresh_tools):
        return False
    off = report.pop("switched_off", [])
    _ = _X1864(report)
    _X1865(report)
    if fresh_tools:
        _X1866(report).extend(fresh_tools)
    go.relaunches, go.rebuild, go.ctx._go_launch_budget = (go.relaunches + 1, True, GameLaunchBudget())
    _X1867(report, mkd("switched_off auto_repaired_tools world_status crash_diagnosis", off, fresh_tools, _X4144(report),
        _X4145(report)))
    pfm("[go] {}，重新整理後再測一次（第 {} 次，最多 {} 次）",
        "遊戲測試時當機，已關閉「%s」" % _X1861(off) if off else "遊戲測試發現可自動重做工具（%s）" % _X1861(fresh_tools) if fresh_tools else "遊戲測試沒有通過，看不出是哪個模組，先不關任何東西",
        go.relaunches, CRASH_RELAUNCHES)
    return True
@_ctxmgr
def beside_the_test(ctx):
    world = _X1868(ctx)
    atomic_replace_bytes(_pf(ctx, EVIDENCE_ASIDE), b"+" + world.read_bytes() if isf(world) else b"")
    budget = ctx._go_launch_budget
    ctx._go_launch_budget = None
    try: yield
    finally:
        ctx._go_launch_budget = budget
        evidence_back(ctx)
def evidence_back(ctx):
    world = _X1868(ctx)
    if nisf((aside := _pf(ctx, EVIDENCE_ASIDE))): return
    atomic_replace_bytes(world, data[1:]) if ((data := aside.read_bytes())) else unlink_ok(world)
    aside.unlink()
def list_key(ctx):
    def mine(n): return _X381(n) or LOD_OUTPUT.match(n)
    mods = autogen.enabled_mods(ctx.profile_dir)
    made = {_low(p) for n in mods if mine(n) for p in _X233(_mod(ctx, n))}
    return sha256_json([[n for n in mods if not mine(n)], [p for p in active_plugins_list(ctx.profile_dir) if cfnin(p, made) and _X204(p)]])
def first_start_key(ctx):
    dlls = {ncf(p): p for root in (*((_X215(ctx),) if _X48(ctx) else ()), *(_mod(ctx, m) for m in ordered_mods(ctx.profile_dir)), _X132(ctx))
        if isd((sd := root / 'SKSE/Plugins')) for p in _X353(sd) if isf(p)} if _X134(ctx) and _X4095(ctx) else {}
    return _X1869(zip((ks := sorted(dlls)), hash_files_many((dlls[k] for k in ks)))) if dlls else list_key(ctx)
def note_first_start(ctx, world):
    if _X1870(world): _wpf(ctx, FIRST_START, {"list": first_start_key(ctx), "at": time.time()})
def go_first_start(go):
    if _X365((ctx := go.ctx)._go_report) or _X1871(_json_dict(pf(ctx, FIRST_START)),
        first_start_key(ctx)) or (not {'grass', 'texgen', 'dyndolod'} & modops_rules.pending(ctx).keys()):
        if is_dict(ctx._go_report): ctx._go_report['first_start_skipped'] = True
        return
    _X1872()
    since = time.time()
    with beside_the_test(ctx):
        res = modops_worldqa.world_qa(ctx, menu_only=True)
    pfm('[first-start] {}', _X120(res))
    note_first_start(ctx, res)
    stalled = _X1748(res)
    if _X1706(res) and (not stalled):
        return
    name_crash(ctx, ctx._go_report, {**res, 'status': 'CRASH'} if stalled else res, since)
    if go_again(go):
        return 1
    _ban(_X1873(ctx._go_report) or stalled or _X1688(res), modops_worldqa.crash_message(res))
def go_game(go):
    ctx = go.ctx
    report = go.ctx._go_report
    try: outcome = run_one_game_stage(ctx, go.args, go.entries)
    except ModopsError:
        if not (_X1863(report)) or go.relaunches >= CRASH_RELAUNCHES: raise
        outcome = 1
    if outcome and go_again(go): return 1
    if not _en(ctx) or cht_fill_enabled(ctx.profile_dir):
        try: check_cht_fill_receipt(_X1602(ctx), "after-game", cht_fill_enabled(ctx.profile_dir))
        except ModopsError as exc:
            print("[cht] " + str(exc))
            if geq(report, "result", "VERIFY_PASS"): post_verify_failed(ctx, "CHT_FILL_RECEIPT")
            return 1
    if outcome or go_readback_failed(ctx, outcome): return outcome or 1
    if _X1874(report): autogen.clear_pending_lod(ctx)
def _c1_due(ctx): return why if _X1875((why := _X4021(_json_dict(_X1394(ctx))))) else ""
def go_quality(go):
    ctx = go.ctx
    if _X365(ctx._go_report) or (_X1876(ctx._go_report) and _X1877(ctx._go_report)) or (not _c1_due(ctx)):
        return
    try:
        ctx._go_report['quality_ladder'] = _X17(go_c1(ctx))
    except _EL1 as exc:
        pfm('[c1] 畫質測試沒有完成（{}），沿用目前的設定', _err(exc))
def go_new_game(go):
    _h0 = go.ctx
    if _X1878((rep := (_h0._go_report or {}))) or (_X1876(rep) and _X1879(rep)):
        if _X1878(rep) and (pdir := _X52(_h0)) and (is_dict((old := _json_dict(pdir / 'modops-newgame-e3.json')))
            and _X1138(old) and (fp := modops_rules.decide(_h0, 'new_game', None)[0])):
            _wpf(_h0, 'modops-newgame-e3.json', {**old, 'input_fingerprint': fp})
        return
    return e3_last_step(_h0, 0) or None
GO_PLAN, GO_INSTALL, GO_BUILD, GO_GAME = (
    tuple((k, globals()[fn]) for k, fn in _GO_STEPS[s]) for s in _QT19
)
def go_run_steps(go, steps):
    for name, step in steps:
        _timing(go.ctx, name)
        try:
            code = step(go)
        except BaseException as exc:
            go.ctx._go_report["stopped_at"] = safe_go_failure_notice(_X1880((said := _X1777().words(go.ctx)["go"]), said[name],
                str(exc)[:200] or ename(exc)), said[name])
            raise
        if code is not None:
            return code
def go_build(go):
    go.rebuild = False
    _X4763(go)
    try:
        try:
            return go_run_steps(go, GO_BUILD if go.snap else (*GO_INSTALL, *GO_BUILD))
        finally:
            toolpins.settle(go.ctx)
    except BaseException:
        if go.snap:
            restore_go_failure(*_X4920()(go))
        if go.waiting_parents:
            try:
                (mr := _X1881()).deactivate_waiting_parents(go.ctx, (orig_e := (_X1882(go) or go.entries)),
                    pending_providers=pp_fn(go.ctx, orig_e) if callable((pp_fn := _X1883(mr))) else frozenset())
            except Exception as exc:
                pfm('[requirements] waiting parent re-deactivation failed: {}', ename(exc))
        raise
def go_reuse(go):
    ctx = go.ctx
    old = _json_dict(_X1678(go.ctx))
    go.reused = True
    ctx._go_report = {**old, **{k: v for k, v in _X4764(ctx) if k in _QT18}, "reused_from": _X345(old)}
    ctx._go_launch_budget.launch_attempts = _X1884(old)
    ctx._go_launch_budget.game_pids = set(_X1885(old))
    ctx._go_started = go.pipeline_started = fastpath.stored_pipeline_started(ctx)
    return _log_ret(f"[go] 沿用 {_X1886(old)[:10]} 的測試結果", 0)
def go_finish(go, outcome):
    if _X365((ctx := go.ctx)._go_report):
        return outcome
    _timing(ctx, 'report')
    if go.open:
        ctx._go_report['open_steps'] = go.open
    outcome = critical_outcome((done := go_done_report(ctx, pipeline_started=go.pipeline_started)), outcome) or _X1887(go.open)
    try:
        fastpath.final_seal(ctx, go.entries, outcome, done, pipeline_started=go.pipeline_started or ctx._go_started)
    except _E_OVT as exc:
        pfm('[fastpath] final seal refused: {}', ename(exc))
    if outcome == 0 and _X1888(done or {}):
        write_json(_X332(ctx, modops_vfs_engine.LAST_GOOD), {'at': time.time()})
    if go.reused:
        return go_final_gate(ctx)
    if done and _X363(done):
        go_final_gate(ctx, done['ready'])
    return outcome
@_exclusive_go_profile
@_record_go_verification
def run_go(args):
    if (go := go_start(args)).ctx.dry:
        return go_dry_run(go)
    hash_cache((hcache := _X1889(go.ctx)))
    try:
        with modops_rules.shared_scan(go.ctx):
            if (code := go_run_steps(go, GO_PLAN)) is not None:
                return code
        while True:
            b_code = go_build(go) if (built := go.rebuild) else None
            if go.rebuild:
                continue
            if b_code is not None:
                code = b_code
                break
            if built and go_tested(go):
                code = go_reuse(go)
                break
            try:
                code = go_run_steps(go, GO_GAME) or 0
            except ModopsError as exc:
                code, go.error = (1, exc)
            if _X4759(go):
                break
        code = go_finish(go, code)
        _timing(go.ctx, None)
        if go.error:
            raise go.error
        return code
    finally:
        _X1890(hcache)
def critical_gate_failures(ctx, *, pipeline_started=None, warn=False):
    if ctx.dry: return []
    rows = modops_done.critical_rows(ctx, go_started=_X382(ctx), pipeline_started=pipeline_started)
    if warn:
        for row in (row for row in rows if _X1891(row)): pfm('[critical] WARN {}: {}', *_X4830(row))
    return _X1892(rows, modops_done.DONE)
def _critical_text(rows): return _X1126(('{} {}: {}'.format(*_X4894(r)) for r in rows))
def require_critical_gates(ctx, *, pipeline_started=None):
    _ban(failures := critical_gate_failures(ctx, pipeline_started=pipeline_started, warn=True), "critical gate FAIL, game not launched: " + _critical_text(failures))
def critical_outcome(report, outcome):
    failures = modops_done.critical_open(report)
    return safe_go_failure_notice("[done] critical row NOT_DONE, exit 1: " + _critical_text(failures), 1) if outcome == 0 and failures else outcome
def go_readback_failed(ctx, outcome):
    if outcome != 0 or _X365(ctx._go_report) or _X249(readback := go_readback(ctx)):
        return False
    post_verify_failed(ctx, "READBACK: " + _X1126(readback["differences"][:5]))
    return True
def go_done_report(ctx, *, pipeline_started=None):
    if ctx.dry: return
    ctx._done_written = True
    try:
        report = _X8(ctx)
        budget = _X208(ctx)
        if is_dict(report) and budget is not None: report.update(budget.record())
        report = modops_done.done_report(ctx, _X8(ctx), go_started=_X382(ctx), pipeline_started=pipeline_started, from_go=True)
    except Exception as exc: return safe_go_failure_notice('[done] report unavailable: {}: {}'.format(ename(exc), str(exc)[:200]), None)
    return safe_go_failure_notice("[done] " + report["status"] + (": " + jc(open_rows) if (open_rows := [r["id"] for r in report["rows"] if _X1893(r)]) else ""), report)
def final_english_report(ctx):
    if ctx.dry:
        return
    path = _X1894(ctx)
    zero = FINALSCAN_EN_ZERO if (lang := _X7(ctx)) == "en" else FINALSCAN_ZERO
    fp, why = modops_rules.decide(ctx, "final_scan", _X238(old) if _X1895((old := _json_dict(path))) and nany((_X4146(old, k) for k in zero)) else None, lang=lang)
    if not why:
        _X1897()
        report = {**old, "cached": True}
    else:
        try:
            vs = _X1898(ctx)
            mfs = _X1899()
            report = mfs.verify_final_winners(ctx, scan=vs[1]) if vs is not None and fp and _X149(vs, fp) else mfs.verify_final_winners(ctx)
        except (OSError, ValueError, KeyError, TypeError, ModopsError) as exc:
            report = {"schema": "modops.finalscan.v1", "ok": False, "error": "{}: {}".format(ename(exc), str(exc)[:300])}
        report.update({"input_fingerprint": fp} if fp else {})
    if zero is FINALSCAN_EN_ZERO and _X1900(report):
        _X1901(report, "en", nany((_X4147(report, k) for k in zero)))
    write_state_receipt(ctx, path.name, report)
    pfm("[english] final winners: {}; english_left={} japanese_left={} raw_keys={} translation_file_problems={} mojibake_left={} taiwan_unify_left={} missing_glyphs={}", "PASS" if _X383(report) else "FAIL", (_b0 := _X384(report).get)("english_left"), _b0("japanese_left"), _b0("raw_keys"), _b0("translation_file_problems"), _b0("mojibake_left"), _b0("taiwan_unify_left"), _b0("missing_glyphs"))
    if _rep(ctx) is not None:
        ctx._go_report["final_english"] = "PASS" if _X383(report) else "FAIL"
    try:
        modops_rules.mark(ctx)
    except _E_OV as exc:
        pfm("[tool] marks not written, the next go decides again: {}", _err(exc))
    return report
def require_mcm_presets(report):
    _ban(blockers := _X1902(report), "[mcm] required preset FAILED: " + _X1126(("{} ({}): {}".format(*_X4895(i)) for i in blockers[:12])))
    return True
def require_compatible_plugins(report):
    _ban(blockers := _X1903(report), "PLUGIN_BAD launch blocked: %s; see modops-compat.json" % jc((row['mod'] + ": " + row['plugin'] for row in blockers[:12])))
    return True
KEEP_BACKUPS = 3
def _rmtree(path): _X1283(path, onerror=lambda fn, target, _e: (_chmod(target, 0o700), fn(target)))
def stale_owned_mods(ctx, entries):
    _, victims = _prune_plan(ctx, entries, False)
    return [Path(p) for p in victims["mods"] if isf(_X1904(p)) and _X1905(p)]
def drop_modlist_entries(ctx, names):
    modlist = _X1322(ctx)
    if not (drop := smap(cf, names)) or nisf(modlist):
        return 0
    lines = _lines(modlist)
    if leq((kept := [ln for ln in lines if not (ln[:1] in '+-' and _scf(ln[1:]) in drop)]), len(lines)):
        return 0
    write_text(modlist, jnl(kept))
    return len(lines) - len(kept)
def evict_rows(ctx, entries):
    _c8 = ctx.catalogue
    bad = modops_sources.blocked_fn()
    if (gone := {cfn(e): 'blocked' if bad(e) else 'INCOMPLETE' for e in entries if _X160(e, _QT931)
        and (bad(e) or ((f := _mod(ctx, e['name'])).is_dir() and _no_game_payload(f,
        e)))}) and (not _dry(ctx)) and isf(_c8) and (_c8.resolve() != (ROOT / 'config/modlist-catalog.json').resolve()):
        pidx = provenance_index(ctx)
        record_provenance(prov_path(ctx), 'evicted', *({**(resolve_provenance(_X385(d := _json_dict(_mod(ctx, e['name'], '.modops-install.json'))), pidx) or {}), **d, **e} for e in entries if cfin(e['name'], gone)))
        write_catalogue(_c8, {**(raw := load_json(_c8)), 'entries': [pick_g(e, _QT932) | {'enabled': False, 'evicted': gone[cfn(e)]} if is_dict(e)
            and _X45(e) in gone else e for e in raw['entries']]})
    return sorted(gone)
def retire_stale_owned_mods(ctx, victims):
    names = []
    for folder in victims:
        if ctx.dry:
            pfm('[retire] would remove stale owned mod {}', folder.name)
            continue
        require_desktop_lease("prune_delete")
        _rmtree(folder)
        ap(names, folder.name)
    dropped = drop_modlist_entries(ctx, names)
    if names: pfm('[retire] removed {} stale owned mod folder(s), {} modlist row(s): {}', len(names), dropped, jc(names))
    return names
def _kept_disabled_entries(ctx):
    catalog = read_json_or(ctx.catalogue, {}) if isf(ctx.catalogue) else {}
    return [e for e in (_X218(catalog) if is_dict(catalog) else []) if is_dict(e) and _X227(e) and (_X386(e) if _X46(e) is False else _en(ctx) and entry_category(e) == "Translation")]  # en: switched off, never deleted
def _arc_modid(arc, *, strict=False):
    meta = _X180(arc)
    if not strict and (m := _QR184.search(meta.read_text("utf-8-sig", "replace") if isf(meta) else "")):
        return m[1]
    if _X1907(arc):
        return
    if (m := _ARC_TS_RE.match((nm := arc.name))):
        return m[1]
    if _QR185.search(nm):
        return
    stem = _rsub("(?:-[0-9a-f]{12}-\\d+|\\s*\\(\\d+\\))+$", "", arc.stem, flags=_RI)
    for pat in (f'^.+?-([1-9]\\d{{1,6}})-{_ARC_VER_N}-\\d{{9,10}}$', f'^.+?-([1-9]\\d{{1,6}})-{_ARC_VER}-\\d{{9,10}}$',
        f'^.+?-([1-9])-{_ARC_VER}-\\d{{9,10}}$', *(() if strict else (".+?-([1-9]\\d{1,6})-v?\\d",))):
        if (m := _rm(pat, stem, _RI)):
            return m[1]
    return
def _prune_plan(ctx, entries, archives):
    all_cat = [*entries, *(future_size_entries(ctx, load_json(ctx.catalogue)) if isf(ctx.catalogue) else ()), *_kept_disabled_entries(ctx)]
    (keep := (smap(cfn, entries) | {"skse scripts", tr.FILL_MOD.casefold(), modops_vfs_engine.FONT_MOD.casefold(), modops_sort.SOURCES.casefold(),
        _X4765(modops_lstring), CLEAN_MASTERS_MOD.casefold(), _X1547(modops_first_run), modops_newgame.DEFAULTS_MOD.casefold(),
        "modops - face forward", "modops - conflict patch", "modops - classic mcm globals"})).update(smap(cfn,
        all_cat) | _X1125().switched_off(ctx))
    for extra in filter(None, (*_registry_outputs(ctx), _configured_grass_output(ctx), SP_NAMES_MOD if not _en(ctx)
        and _X4077(_mod(ctx, SP_NAMES_MOD)) else None)):
        keep.add(extra.casefold())
    mods = _mod(ctx)
    mod_victims = [f for f in (sdir(mods) if mods.is_dir() else ()) if f.is_dir() and cfnin(f.name, keep) and nsw(f.name, modops_worldqa.QA_MOD_PREFIX)
        and (not (_X324(f.name) and (f / ".modops-separator").is_file()))]
    states = _X193(ctx)
    return (keep,
        mkd("mods states archives backups", mod_victims, [st for st in (_X1908(states) if isd(states) else ()) if _X45(read_json_dict(st)) not in keep], [q for arc, _ in (archive_victims(ctx, entries)[0] if archives else ()) for q in (arc, _X180(arc)) if isf(q)],
        modops_vfs_engine.backup_victims(ctx)[0]))
def _owned_prune_plan(ctx, entries, archives):  # what prune may delete; a mod folder we did not create is only reported
    keep, victims = _prune_plan(ctx, entries, archives)
    return keep, {**victims, "mods": [f for f in victims["mods"] if _X381(f.name) or _X4148(f)]}
def _prune_victim_identity(path, *, preserve_links=False):
    entries = []

    def add(node):
        if _S_ISLNK((info := node.lstat()).st_mode) or _X131(info) & 1024:
            raise RuntimeError(f'Reparse point in prune target: {node}')
        if not ((is_dir := _S_ISDIR(info.st_mode)) or _S_ISREG(info.st_mode)):
            raise RuntimeError(f'Unsupported file type in prune target: {node}')
        if _X4910()(info) != ((after := node.lstat()).st_dev, *_X4921()(after)):
            raise RuntimeError(f'Prune target changed during enumeration: {node}')
        ap(entries, node.relative_to(path), *_X4922()(info), None if preserve_links
            and (not is_dir) else info.st_ctime_ns, None if is_dir else hash_file(node))
        if is_dir:
            for child in sdir(node):
                add(child)
    add(path)
    return entries
def _prune_kernel():
    cf_fn, cl_fn, gp_fn, dup_fn, set_fn = _X937().apis(
        wdll("kernel32"),
        "CreateFileW:H S D D V D D H,CloseHandle:B H,GetCurrentProcess:H,"
        "DuplicateHandle:B H H H PH D B D,SetFileInformationByHandle:B H I V D",
    )
    return SimpleNamespace(CreateFileW=cf_fn, CloseHandle=cl_fn, GetCurrentProcess=gp_fn, DuplicateHandle=dup_fn, SetFileInformationByHandle=set_fn)
class _PruneHandle:

    def __init__(self, kernel, path, *, directory=False, protect=False):
        self.kernel = kernel
        self.handle = kernel.CreateFileW('\\\\?\\' + ('UNC\\' + name[2:] if _X33(name := str(path)) else name),
            2147483648 if protect else 2147549184, 1 if directory or protect else 0, None, 3, 35651584, None)
        if self.handle == _cvp(-1).value:
            raise win_err()

    @_ctxmgr
    def reader(self):
        import msvcrt
        if not self.kernel.DuplicateHandle((cur := _X4766(self)), self.handle, cur, _byref((dup := ctypes.wintypes.HANDLE())), 0, False,
            2):
            raise win_err()
        try:
            fd = msvcrt.open_osfhandle(dup.value, os.O_RDONLY | os.O_BINARY)
        except BaseException:
            self.kernel.CloseHandle(dup)
            raise
        try:
            yield fd
        finally:
            _X1666(fd)

    def close(self):
        if self.handle is not None:
            h = self.handle
            self.handle = None
            self.kernel.CloseHandle(h)

    def remove(self):
        if not self.kernel.SetFileInformationByHandle(self.handle, 21, _byref((flags := ctypes.c_ulong(17))), ctypes.sizeof(flags)):
            raise ctypes.WinError(ctypes.get_last_error())
        self.close()
def _open_approved_prune_target(kernel, root, row):
    relative, dev, ino, mode, size, mtime, _, digest = row
    target = _PruneHandle(kernel, (node := (root / relative)), directory=(directory := _S_ISDIR(mode)))
    try:
        with target.reader() as fd:
            if ((info := _X1910(fd)).st_dev, *_X4923()(info)) != (dev, ino, size,
                mtime) or stat.S_IFMT(info.st_mode) != stat.S_IFMT(mode) or info.st_mode & _S_IWRITE != mode & _S_IWRITE or _X387(info) & 1024:
                raise RuntimeError(f'Pinned prune path changed: {node}')
            if not directory:
                with _X1911(fd) as stream:
                    if _X1912(stream).hexdigest() != digest:
                        raise RuntimeError(f'Pinned prune file changed: {node}')
        return target
    except BaseException:
        target.close()
        raise
@_ctxmgr
def _pinned_prune_targets(root, expected):
    kernel = _prune_kernel()
    aliases = Counter((dev, ino) for _, dev, ino, mode, *_ in expected if _S_ISREG(mode))
    handles = []
    try:
        for row in expected:
            _, dev, ino, mode, *_ = row
            target = _open_approved_prune_target(kernel, root, row)
            if _S_ISREG(mode) and _X1063(aliases, (dev, ino)):
                target.close()
                target = None
            ap(handles, row, target)
        yield kernel, handles
    finally:
        for _, target in ((_, target) for _, target in reversed(handles) if target is not None): target.close()
@_ctxmgr
def _pin_prune_controls(inputs):
    kernel = _prune_kernel()
    paths = {Path(_pabs(p)) for p in inputs}
    dirs = sk({parent for p in paths for parent in p.parents}, lambda p: len(p.parts))
    handles = []
    try:
        for item, is_dir, check, label in (*((d, True, _S_ISDIR, "directory") for d in dirs), *((p, False, _S_ISREG, "file") for p in sorted(paths))):
            target = _PruneHandle(kernel, item, directory=is_dir, protect=True)
            ap(handles, target)
            with target.reader() as fd:
                if not check((info := _X1910(fd)).st_mode) or _X387(info) & 0x400: raise RuntimeError('Invalid prune control {}: {}'.format(label, item))
        yield
    finally:
        for target in reversed(handles): target.close()
def _prune_optional_identity(path):

    def stat_key(p):
        return ((i := p.lstat()).st_dev, *_X4924()(i), _X1913(i, i.st_ctime_ns), i.st_ctime_ns)
    try:
        before = stat_key(path)
    except FileNotFoundError:
        return
    digest = hash_file(path)
    if stat_key(path) != before:
        raise RuntimeError(f'Prune control file changed while being read: {path}')
    return (before, digest)
def prune(ctx, entries, archives=True):
    check_download_cache_paths(ctx)
    entries = list(entries)
    script = pre_prune_barrier_script()
    require_desktop_lease("prune_start")
    inputs = {}
    if script is not None:
        inputs = {p: _prune_optional_identity(p) for p in (ctx.catalogue, _X388(ctx), _X1801(ctx)) if p is not None}
        for p, ident in ((p, ident) for p, ident in inputs.items() if ident is None):
            raise RuntimeError(f'Cannot pin missing preserved-prune control: {p}')
        if (sel_hash := _X1914(ctx)) is not None and (vno(inputs, ctx.catalogue) or _X1598(inputs, ctx.catalogue) != sel_hash):
            raise RuntimeError("Selected catalogue changed before prune")
        if (rf := _X388(ctx)) is not None and (load_json(rf) if vok(inputs, rf) else {}) != ctx.rules:
            raise RuntimeError("Catalogue rules changed before prune")
    keep, victims = _owned_prune_plan(ctx, entries, archives)
    identities = {}
    def _inp_chg(): return any(_prune_optional_identity(p) != ident for p, ident in inputs.items())
    if script is not None:
        identities = {p: _prune_victim_identity(p, preserve_links=kind == "backups") for kind, paths in victims.items() for p in paths}
        run_pre_prune_barrier(ctx, script_bytes=script, keep_mod_names=sorted(keep), keep_archive_names=[], archives=bool(archives),
            direct_backups=direct_backup_manifests(ctx.backup), victims={k: names(paths) for k, paths in victims.items()})
        check_download_cache_paths(ctx)
        _X4149(_inp_chg() or _owned_prune_plan(ctx, entries, archives) != (keep,
            victims) or any((_prune_victim_identity(p, preserve_links=kind == "backups") != identities[p] for kind,
            paths in victims.items() for p in paths)), RuntimeError)

    def check_inputs():
        _X4150(_inp_chg(), RuntimeError)
    recorded = record_spent(ctx, archive_victims(ctx, entries)[0]) if victims["archives"] else []
    victims["archives"] = [p for p in victims["archives"] if p.with_name(_X1915(p.name)) in recorded]
    pidx = provenance_index(ctx)
    record_provenance(prov_path(ctx), "evicted", *({**(resolve_provenance(_X385(d := _json_dict(p / ".modops-install.json")), pidx) or {}), **d,
        "name": p.name} for p in victims["mods"]))
    report = _X1916("schema mods states archives backups", [], [], [], [])
    for kind, paths in victims.items():
        for path in paths:
            if script is not None:
                check_inputs()
                require_desktop_lease("prune_delete")
                _X4151(not_nt(), RuntimeError)
                if (apath := path.absolute()).resolve(strict=True).parent != apath.parent.resolve(strict=True):
                    raise RuntimeError(f'Prune target escaped its parent: {apath}')
                with _pin_prune_controls(inputs), _pinned_prune_targets(apath, (expected := identities[path])) as (kernel, handles):
                    check_inputs()
                    require_desktop_lease("prune_pinned_delete")
                    members = {rel for rel, *_ in expected}
                    for rel, _, _, mode, *_ in ((rel, _, _, mode, *_) for rel, _, _, mode, *_ in expected if _S_ISDIR(mode)
                        and any((child.relative_to(apath) not in members for child in (apath / rel).iterdir()))):
                        raise RuntimeError(f'Unpreserved file found in pinned prune directory: {apath / rel}')
                    for row, target in reversed(handles):
                        cur = target if target is not None else _open_approved_prune_target(kernel, apath, row)
                        try:
                            require_desktop_lease("prune_disposition")
                            cur.remove()
                        finally:
                            cur.close()
            else:
                require_desktop_lease("prune_delete")
                _rmtree(path) if kind in _QT17 else path.unlink() if kind != "archives" or _X389(path.name) or isf(path) else None
            if kind != "archives" or _X389(path.name):
                vapp(report, kind, path.name)
    drop_modlist_entries(ctx, report["mods"])
    report["evicted"] = evict_rows(ctx, entries)
    _wpf(ctx, "modops-prune.json", report)
    return _log_ret("[prune] removed {} mod folders, {} archives, {} old backups".format(_X390(report), _X1917(report), _X1918(report)),
        report)
def _update_renewal(ctx, args, rc):
    if _X1919(args):
        return rc
    try:
        spec = modops_sources.discover_renewal_spec(ctx, discover=_X1920(args), write=bool(args.apply))
    except ModopsError as exc:
        pfm('[renew] live discovery skipped ({}); using local slots', exc)
        spec = modops_sources.discover_renewal_spec(ctx, discover=False, write=bool(args.apply))
    for sid, r in (ups := {s: r for s, r in _X391(spec) if _X392(r)}).items():
        pfm('[renew] {}: {} -> {}', sid, gor((names := {c['id']: gnm(c) for c in _X1796(spec['slots'], sid)}), *_X4831(r)),
            gor(names, *_X4832(r)))
    print('[renew] {} verified replacements, {} owner downloads'.format(len(ups), len((clicks := spec['owner_click_needed']))) + (f"; click page: {gor(spec,
        'click_page', 'modops-nexus-click.html (needs --apply)')}" if clicks else ''))
    if not (args.apply and ups):
        return rc
    require_owned_profile(ctx)
    return _log_ret(f'[renew] {bad}', 1) if (bad := _promote_renewals(ctx, spec)) else _log_ret('[renew] run go to refresh outputs', rc)
def _promote_renewals(ctx, spec):
    import modops_size as size
    before = set(ordered_mods(ctx.profile_dir))
    if (bad := _X393(rep := size.execute_renewal(ctx, spec, execute=True), jc((str(_X1921(r)) for r in rep["results"] if _X394(r))))):
        return f'incomplete ({bad}); nothing reclaimed'
    rep["reclaim"] = rec = size.reclaim_retired_mods(ctx, sorted(before - set(ordered_mods(ctx.profile_dir))), dry_run=False)
    _wpf(ctx, "modops-renew-receipt.json", rep)
    return _log_ret("[renew] promoted {} waves; reclaimed {} mods, refused {}".format(_X1922(rep), _X1923(rec), _X1924(rec)),
        "")
def _update_groups(rows):
    names = smap(cfn, rows)
    groups = []
    for e in rows:
        keys = smap(cf, _X371(e)) & names
        keys |= {cfn(e), _X1925(e, cfn(e))}
        hit = [g for g in groups if g[0] & keys]
        groups = [g for g in groups if not g[0] & keys]
        ap(groups, keys.union(*_X395(hit)), ([r for g in hit for r in g[1]] + [e]))
    return _X3132(groups)
def _update_records(ctx, names):  # matches the snapshot records of these mods
    rels = {("mods", n) for n in names}
    rels |= {("states", _state_path(ctx, n).name) for n in names}
    return lambda rec, *_: _X1926(rec) in rels
def _update_committer(ctx, updated, snap, ready, done):
    groups = {e['name']: _X93(g) for g in _update_groups(updated) for e in g}
    def commit(entry, archive):
        ready[entry['name']] = (entry, archive)
        names = groups[entry['name']]
        if nall((n in ready for n in names)): return
        rows = {n: _X1208(ready, n) for n in names}
        before = _X4737(ctx)
        try:
            raw = load_json(ctx.catalogue)
            repl = {n.casefold(): e for n, e in rows.items()}
            raw["entries"] = [repl.get(cfn(e), e) for e in raw['entries']]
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
            if isinstance(exc, PermissionError) or _X173(exc) == 28:
                # disk full or no access; acquire suppresses a bare OSError
                raise ModopsError(f"update aborted: {_err(exc)}") from exc
            pfm('[update] FAILED {}: {}; previous version restored', jc(names), _err(exc))
    return commit
def run_update(args):
    require_pinned_rules((ctx := Context(args)))
    entries = read_catalogue(ctx)
    if is_dict((lean_rep := modops_vfs_engine.lean_run(ctx, dry=_X4767(args), entries=entries))) and amap(_X1787, _X1788(lean_rep)):
        entries = read_catalogue(ctx)
    go_texture_tier(ctx, entries)
    ctx._fomod_decider = _part(_X1042().decide_fomod_choice, texture_tier=_X59(ctx))
    import modops_size as size, modops_sources
    if args.apply and (_X1927(args) or _X1928(args)):
        toolpins.renew(ctx)
    if _X1929(args) and (tier := (size.profile_size(ctx) or 0)) > size.VERIFIED_MAX and ((vac := (tier - len(entries))) > 0):
        modops_sources.curate_tier_batch(ctx, tier, target_count=_X1471(vac), apply=bool(args.apply), discover=_X1920(args))
    observations = [] if _X1930(args) else detect_updates(ctx, entries)
    if args.apply:
        raw = load_json(ctx.catalogue)
        stamps = {cfn(e): {'file_date_epoch': ts} for e in entries if (ts := _X1931(e))}
        if _X4833(raw, (rows := [{**e, **gd(stamps, cfn(e))} for e in raw['entries']])):
            _backup_write_catalogue(ctx.catalogue, {**raw, 'entries': rows})
    for item in observations:
        pfm('{}: {} -> {}{}', *_X4834(item), ' (new)' if item.get('update', _X1932(item)) else '')
    if _X1927(args):
        ts = _X1933(observations or detect_updates(ctx, []))
        tu = _X1934(ts)
        dark = [x['name'] for x in ts if _X1935(x) and nsw(_X1936(x), _QT186)]
        path = _X1937(ctx)
        if llt(dark, len(ts)):
            write_json(path, {'checked': now(), 'updates': tu + [u for u in _X1938(_json_dict(path)) if _X109(u, dark)]})
        if tu:
            pfm('[update] tool updates available: {}', jc(('{} {} -> {}'.format(*_X4834(x)) for x in tu)))
        if dark or not tu:
            print('[update] tool check UNVERIFIED (unknown): ' + jc(dark) if dark else '[update] all pinned tools up to date')
    changes = _X1939(observations)
    for m in [m for m in modops_sources.check_mirror_updates(entries, ctx=ctx) if _X373(m, _X83(changes))]:
        pfm('[update] {}: {} -> {} via verified non-Nexus mirror {}', *_X4834(m), _X1940(m) or _X1941(m))
        ap(changes, m)
    for ch in (c for c in changes if _X1942(c) and _X1943(c)):
        if _X20((pref := modops_sources.resolve_preferred_source(ch['entry'], prefer_fresh=True))) and version_newer(_X270(pref),
    ch['installed']) and (not version_newer(ch['available'], _X270(pref))):
            pfm('[update] {}: verified non-Nexus mirror {} {} preferred over Nexus {}', ch['name'], _X1944(pref) or pref['url'],
    pref['tag'], ch['available'])
            _X1945(ch, *_X4896(pref), pref)
    governed = {v for s in _X4768(toolpins) for v in (s['repo'], _X1946(s)) if v}
    changes = [c for c in changes if not {_X1947(c), _X785(c)} & governed]
    if _X4767(args):
        return _update_renewal(ctx, args, _log_ret(f'{len(changes)} mod updates; use --apply to install verified updates', 0))
    updated = []
    for ch in changes:
        e = {**ch['entry'], 'version': ch['available']}
        if 'fileid' in ch:
            old_fid = (_m0 := ch.get)('old_fileid') or _X747(ch)
            _X1948(e, ch['fileid'], _X4152(ch), _m0('file_version') or ch['available'],
    _m0('file_date_epoch') or _X1931(e), _m0('size_bytes'))
            if is_dict((vs := _X1949(e))) and old_fid is not None:
                e['variants'] = {k: ({**v, 'fileid': ch['fileid']} if is_dict(v) else ch['fileid']) if _variant_fileid(v) == old_fid else v for k, v
    in vs.items()}
        if (mir := _X1950(ch)):
            e.update({k: mir[k] for k in _QT15 if gok(mir, k)}, kind=mir['kind'], preferred_source=mir['source_policy'])
        elif _X1942(ch):
            e = {k: v for k, v in e.items() if k not in _QT933 and (not (_X1951(e) and k in _QT934))} | _X1952()
        else:
            try:
                _X1953(e, ch['tag'], (a := github_asset(e['repo'], ch['tag'], previous=_X4153(ch)))['name'],
    *_X4897(a))
            except ModopsError as exc:
                pfm('[update] SKIPPED {}: {}', ch['name'], exc)
                continue
        pfm('[update] {}: this version was taken back; waiting for a newer one', e['name']) if is_held(ctx, e) else ap(updated, e)
    if not updated:
        return _update_renewal(ctx, args, _log_ret('Nothing to apply', 0))
    require_owned_profile(ctx)
    recover_interrupted_go(ctx)
    ctx.validate_live()
    _req((observed := file_version(_X1785(ctx))) == RUNTIME or observed.startswith(RUNTIME + '.'), 'game runtime {} is not {}'.format(observed,
    RUNTIME))
    ctx.seven_zip = ensure_7zip(ctx)
    if needs_pandora(entries):
        ctx.pandora = with_dotnet(ctx, ensure_pandora, ctx)
    commit = _update_committer(ctx, updated, (snap := snapshot(ctx, mods=_X93(updated))), (ready := {}), (done := {}))
    try:
        incoming = acquire(ctx, updated, wait_seconds=args.wait_seconds, force=True, deferred={}, on_ready=commit)
        for e in updated:
            if _X119(e, incoming) and _X373(e, ready):
                commit(e, incoming[e['name']])
        discard_spent(ctx)
        if (left := [e['name'] for e in updated if _X373(e, done)]):
            pfm('[update] not applied: {}', jc(left))
        _req(done, 'no update could be applied')
        write_json(_X1954(ctx), {'applied': now(), 'mods': [pick_g(e, _QT14) for e in done.values()]})
        entries = [done.get(e['name'], e) for e in entries]
        write_profile(ctx, entries)
        entries, _ = run_conflicts(ctx, entries, fix=True, wait_seconds=args.wait_seconds)
        generate(ctx, entries)
        localize(ctx, entries)
        evict_rows(ctx, read_catalogue(ctx))
    except Exception:
        print('[update] failure; rolling back profile and INI, keeping %s committed mod(s)' % len(done))
        restore(snap, keep=_update_records(ctx, done))
        if done:
            _X1955()
        raise
    return _update_renewal(ctx, args, _log_ret('[update] applied {} changes; snapshot: {}'.format(len(done), snap), _X1887(left)))
def plugin_budget(entries, ctx=None):
    return modops_stability.measure_plugin_budget(ctx, entries)
def plugin_budget_policy(catalogue):
    _req(is_dict((scale := (_X396(catalogue) if is_dict(catalogue) else {}))) and is_dict(_X397(scale)),
        "scale.plugin_budget must be an object")
    cfg = _X397(scale)
    for key, default in (policy := _X4559()).items():
        mx = 254 if key != "light" else 4096
        _req(is_int((val := cfg.get(key, default))) and 0 <= val <= mx, "scale.plugin_budget.{} must be an integer from 0 to {}".format(key, mx))
        policy[key] = val
    _req(_X1957(policy, policy["hard_full"]), "scale.plugin_budget.reserve_full cannot exceed hard_full")
    _req(_X1958(policy, policy["hard_full"] - policy["reserve_full"]), "scale.plugin_budget.soft_full cannot exceed the effective full limit")
    return policy
def print_plugin_budget(prefix, budget, policy=None):
    policy = policy if policy is not None else plugin_budget_policy({})
    pfm('[{}] Plugin budget: full {}/{}, light {}/{}; soft full {}, hard full {}, reserve {}; measured {}, assumed {}, unreadable {}; recorded {} (full {}, light {})', prefix, budget['full'], (full_limit := (policy['hard_full'] - policy['reserve_full'])), budget['light'], (light_limit := policy['light']), policy['soft_full'], policy['hard_full'], policy['reserve_full'], budget['measured'], budget['assumed'], budget['unreadable'], _X398(budget), _X399(budget), _X400(budget))
    if _X1959(budget, policy['soft_full']):
        pfm('[{}] WARNING: full plugin budget reached soft threshold {}', prefix, policy['soft_full'])
    for name in _X1960(budget):
        pfm('[{}] PROVISIONAL: {}', prefix, name)
    pfm('[{}] Safe ESL candidates: {}; after flagging: full {}/{}, light {}/{} (not applied)', prefix, *_X4837(budget),
        full_limit, budget['projected_light'], light_limit)
    pfm('[{}] Plugin slots remaining: full {}, light {}; after flagging: full {}, light {}', prefix, full_limit - budget['full'],
        light_limit - budget['light'], full_limit - budget['projected_full'], light_limit - budget['projected_light'])
    if _X1961(budget):
        pfm('[{}] ESL eligibility unreadable: {}', prefix, _X1962(budget))
def enforce_install_budget(ctx, entries):
    if (can_memo := (not _X4769(plugin_budget))):
        try:
            cat_st = ((st := Path(ctx.catalogue).stat()).st_size, st.st_mtime_ns)
        except OSError:
            cat_st = None
        bkey = (cat_st, _X37(ctx), _X39(ctx), tuple(((*_X1786(e), tuple(_X82(e))) for e in entries)))
        if (memo := _X1963(ctx)) and _X149(memo, bkey):
            return memo[1]
    policy = plugin_budget_policy((catalogue := load_json(ctx.catalogue)))
    from modops_size import _tier_memo, collect_tier_live_evidence, effective_verified_max, selected_size, tier_budget_table, tier_expansion_readiness
    saved = _tier_memo()
    try:
        budget = plugin_budget(entries, ctx)
        table = tier_budget_table(catalogue, ctx=ctx, reporter=print, max_size=(chosen_size := selected_size(ctx, catalogue)))
    finally:
        _tier_memo(saved)
    full_limit = policy['hard_full'] - policy['reserve_full']
    light_limit = policy['light']
    if chosen_size > effective_verified_max():
        pfm('[size] {}: not tested on a PC yet, this run does it; open: {}', chosen_size, _X367(te := tier_expansion_readiness(catalogue, chosen_size,
    ctx=ctx, evidence=collect_tier_live_evidence(ctx, chosen_size), budget_row=last(table) if table else None)) or 'nothing')
        _req(_X1964(te), f'size {chosen_size}: the list lacks what these mods need: ' + _X1126(te['missing_dependencies'][:5]))
        full_limit = min(full_limit, _X1965(te))
        light_limit = min(light_limit, _X1966(te))
    if (row := (last(table) if table else None)) is not None and (row['over'] or _X401(row, full_limit) or _X402(row, light_limit)):
        cert = modops_compact.budget_compaction_projection(ctx, entries)
        pfm('[size] {}: full {}/{}, light {}/{}; verified compactable={}, projection full={}', chosen_size, (_k1 := row['full']), full_limit, row['light'],
    light_limit, (_k0 := len(cert)), _k1 - _k0)
        _req(_X1967(ctx) and _k1 - _k0 <= full_limit and (row['light'] + _k0 <= light_limit),
    'size {} plugin budget exceeded: full {}/{}, light {}/{}; compaction projection {}'.format(chosen_size, _k1, full_limit, row['light'], light_limit, _k0))
    pfm('[capacity-preflight] full {}/{}, light {}/{} (measured {}: full {}, light {}; assumed {}: full {}, light {}; unreadable {}) (recorded {}: full {}, light {})', budget['full'], full_limit, budget['light'], light_limit, _X1968(budget), _X1969(budget), _X1970(budget), _X1971(budget), _X1972(budget), _X1973(budget), _X1974(budget), _X398(budget), _X399(budget), _X400(budget))
    if _X401(budget, full_limit) or _X402(budget, light_limit):
        _X1975(budget, (cert := modops_compact.budget_compaction_projection(ctx, entries)),
    budget['full'] - len(cert))
        pfm('[capacity-preflight] read-only verified compactable plugins: {}; projected full {}/{}', len(cert), budget['projected_compacted_full'], full_limit)
        _req(_X1976(budget, full_limit) and budget['light'] + len(cert) <= light_limit,
    'unsafe go: plugin budget exceeded before installation; full {}/{}, light {}/{}; verified compaction={}'.format(budget['full'], full_limit,
    budget['light'], light_limit, len(cert)))
    if (rem := (full_limit - budget.get('projected_compacted_full', budget['full']))) <= 4:
        pfm('[capacity-preflight] WARNING: only {} reserved full-plugin slot(s) remain; check future additions and generated outputs', rem)
    if can_memo:
        ctx._budget_memo = (bkey, budget)
    return budget
def grow_plan(catalogue, batch, *, ctx=None, measured=None):
    from modops_size import size_policy, tier_of, assign_tier, tier_budget_table, assign_batch_tiers
    _b0 = (errors := []).append
    size_settings = size_policy(catalogue)
    try:
        policy = plugin_budget_policy(load_json(ctx.catalogue) if ctx is not None else catalogue)
    except ModopsError as exc:
        _b0(str(exc))
        policy = plugin_budget_policy({})
    if ndict(catalogue) or _X1977(catalogue):
        _b0('invalid catalogue: entries must be a list')
        existing = []
    else:
        existing = catalogue['entries']
    if ndict(batch) or _X1977(batch) or _X1978(batch):
        _b0('candidate batch must contain entries')
        batch = {'entries': []}
    names = {}
    pairs = {}
    additions = []
    untranslated = []
    owners = {}

    def validate_row(row, label, candidate):
        def err(msg): _b0('%s: %s' % (label, msg))
        name = (_m0 := row.get)('name')
        try:
            simple_name(name)
        except ModopsError as exc:
            err(exc)
            name = None
        if name:
            if (key := name.casefold()) in names:
                err('duplicate mod name: %s' % name)
            else:
                names[key] = row
        if candidate and _X160(row, _QT13):
            err('candidate kind must be nexus, github or direct')
        if _X121(row):
            modid, fileid = _m0('modid'), _m0('fileid')
            valid = is_int(modid) and modid > 0 and is_int(fileid) and (fileid > 0)
            if candidate and (not valid):
                err('exact Nexus modid and fileid required')
            if valid:
                if (pair := (modid, fileid)) in pairs:
                    if candidate:
                        err('duplicate Nexus modid/fileid %s/%s' % pair)
                else:
                    pairs[pair] = label
        elif candidate and _X51(row, _QT12):
            import modops_sources as _src
            for k in (k for k in (_QT11 if _X403(row) else _QT189) if ntext(_m0(k)) or nv(row, k)):
                err('%s %s required' % ('GitHub' if _X403(row) else 'direct', k))
            if _X404(row):
                _is_hex(_m0('sha256'), _H64, True) or err('direct sha256 invalid')
                if _X1979(row) and _X1980(_src.classify_community_url(_X405(row))):
                    err('direct url not auto_direct')
            if is_text(_m0('archive')) and row['archive']:
                try:
                    archive_name(row['archive'])
                except ModopsError as exc:
                    err(exc)
        for k in _QT10:
            if nlist((val := gl(row, k))) or any((ntext(v) or not v for v in val)):
                err('%s must be a list of names' % k)
                row[k] = [v for v in val if is_text(v) and v] if is_list(val) else []
        if candidate and _X1981(row) and (_X4598(row)):
            err('light must be true, false or null')
        seen_plugins = set()
        for plugin in _X101(row):
            try:
                simple_name(plugin)
                _req(_suf(Path(plugin)) in _QT9, 'invalid plugin name %s' % plugin)
            except ModopsError as exc:
                err(exc)
                continue
            if (key := plugin.casefold()) in seen_plugins:
                err('duplicate plugin %s' % plugin)
            else:
                push(owners, key, (row, label, candidate, plugin))
                seen_plugins.add(key)
        try:
            cat = entry_category(row)
            if candidate:
                row['category'] = cat
        except ValueError as exc:
            err(exc)
        if not candidate:
            try:
                _X58(row)
            except (TypeError, ValueError, OverflowError):
                err('invalid priority')
    clean_existing = []
    for idx, raw in enumerate(existing, 1):
        if ndict(raw):
            _b0('catalogue entry %s: entry must be an object' % idx)
            continue
        row = dict(raw)
        ap(clean_existing, row)
        validate_row(row, 'catalogue entry {} ({})'.format(idx, _X406(row)), False)
    for orig in (existing := clean_existing):
        try:
            tier_of(orig, size_settings)
        except ModopsError as exc:
            _b0(str(exc))
    planned_tiers = {}
    if not errors:
        try:
            planned_tiers = assign_batch_tiers(existing, batch, size_settings, baseline=_X340(catalogue), reporter=print)
        except ModopsError as exc:
            _b0(str(exc))

    def add(row, label):
        validate_row(row, label, True)
        row['enabled'] = True
        for k, dv in (_QT190, ('plugins', []), ('requires', [])):
            row.setdefault(k, dv)
        ap(additions, row)
    for idx, raw in enumerate(batch['entries'], 1):
        if ndict(raw):
            _b0('candidate entry %s: entry must be an object' % idx)
            continue
        row, pluginless = prefer_pluginless_variant(dict(raw))
        if pluginless:
            pfm('[grow] pluginless variant chosen: {} (file ID {})', gnm(row), row['fileid'])
        label = 'candidate entry %s (%s)' % (idx, _X406(row))
        def gerr(msg): _b0('%s: %s' % (label, msg))
        row.setdefault('category', _X280(batch))
        try:
            row['tier'] = planned_tiers[idx - 1] if idx - 1 in planned_tiers else assign_tier(existing, additions, row, batch, size_settings)
        except ModopsError as exc:
            _b0(str(exc))
        if _X1982(row):
            gerr('category required')
        for field in (field for field in _QT8 if ntext(row.get(field))):
            gerr('%s must be a string' % field)
        if any_nin(_QT7, row):
            gerr('missing PLAN fields')
        cht, fileid = _X1983(row)
        if not (valid_cht := (cht is None or (is_int(cht) and cht > 0))):
            gerr('cht must be a modid or null')
        if not (valid_fid := (fileid is None or (cht is not None and is_int(fileid) and (fileid > 0)))):
            gerr('invalid cht_fileid')
        add(row, label)
        if valid_cht and valid_fid and (cht is not None) and _X227(row):
            rn = row['name']
            if fileid is None:
                ap(untranslated, rn, cht)
            else:
                add(_X1984('name kind modid fileid version file_version file_name category plugins light requires dependencies archive', rn
    + ' - Traditional Chinese', 'nexus', cht, fileid, '', '', '', 'Translation', [], None, [rn], [rn]), label + ' translation')
    for group in owners.values():
        for i, (left, ll, lnew, plugin) in enumerate(group):
            for right, rl, rnew, _ in group[i + 1:]:
                if not (lnew or rnew):
                    continue
                ln = gnm(left)
                rn = gnm(right)
                if not (lnew and is_text(rn) and cfin(rn, cfs(_X54(left))) or (rnew and is_text(ln) and cfin(ln, cfs(_X54(right))))):
                    _b0('duplicate plugin {}: {} and {} need a patch_for relationship'.format(plugin, ll, rl))
    for row in additions:
        label = _X4154(row)
        for key in _QT6:
            for ref in (refs := gl(row, key)):
                if cfnin(ref, names):
                    _b0('{}: missing {} target {}'.format(label, key, ref))
            row[key] = [_X1263(names, ref.casefold()) if cfin(ref, names) else ref for ref in refs]
        if (refs := (_X407(row) + _X54(row))):
            row['dependencies'] = _ul(_X1986(row) + refs)
    graph = {}
    for row in additions:
        if is_text((nm := gnm(row))) and nm:
            sds(graph, nm.casefold()).update((ref.casefold() for k in _QT6 for ref in gl(row, k)))
    pending = {nm: refs & graph.keys() for nm, refs in graph.items()}
    while pending:
        if not (ready := {nm for nm, refs in pending.items() if not refs}):
            _b0('cyclic dependencies or dependents: ' + jcs(pending))
            break
        pending = {nm: refs - ready for nm, refs in pending.items() if nm not in ready}
    budget = None
    try:
        base_rows = existing if ctx is None or measured else read_catalogue(ctx)
        budget = (measured or (plugin_budget([{**r, 'plugins': [p for p in _X4155(r) if is_text(p) and p]} for r in base_rows
    + additions if is_dict(r)], ctx) if errors else plugin_budget(base_rows + additions, ctx)))
    except _EL2:
        if not errors:
            raise
    if budget is not None:
        full, light = _X408(budget)
        light_limit = policy['light']
        if full > (full_limit := (policy['hard_full'] - policy['reserve_full'])) or light > light_limit:
            _b0('plugin budget exceeded{}: full {}/{}, light {}/{} (soft full {}, hard full {}, reserve {}; measured {}, assumed {}, unreadable {}); safe ESL candidates {}, projected full {}/{}, light {}/{} (not applied)'.format(' (partial invalid input)' if errors else '', full, full_limit, light, light_limit, policy['soft_full'], policy['hard_full'], policy['reserve_full'], budget['measured'], budget['assumed'], budget['unreadable'], budget['safe_esl_candidates'], budget['projected_full'], full_limit, budget['projected_light'], light_limit))
    _ban(errors, 'grow validation failed:\n- ' + _X1987(errors))
    ordered = sk(existing, lambda e: (_X58(e), cfn(e)))

    def targets(r):
        return _ul((ref for k in _QT6 for ref in gl(r, k)))
    anchored = lflt(targets, additions)
    (regular := [e for e in additions if not targets(e)]).sort(key=lambda e: (-modops_sort.CATEGORIES.index(e['category']), cfn(e)))
    existing_names = smap(cfn, existing)
    for row in regular:
        cat = row['category']
        matching = [i for i, e in enumerate(ordered) if ncfin(e, existing_names) and entry_category(e) == cat]
        rank = modops_sort.CATEGORIES.index(cat)
        ordered.insert(matching[0] if matching else nx(((i for i, e in enumerate(ordered) if modops_sort.CATEGORIES.index(entry_category(e)) < rank)), len(ordered)), row)
    while anchored:
        progressed = False
        for row in anchored[:]:
            refs = targets(row)
            if all_cfin(refs, (positions := {cfn(e): i for i, e in enumerate(ordered)})):
                ordered.insert(min((cv(positions, nm) for nm in refs)), row)
                anchored.remove(row)
                progressed = True
        _req(progressed, 'cyclic or missing patch/translation dependencies')
    result = {**catalogue, 'entries': [{**row, 'priority': i} for i, row in enumerate(ordered)]}
    _ban(overflow := (None if measured else nx((r for r in tier_budget_table(result, ctx=ctx, reporter=print) if r['over']))), 'grow size {} plugin budget exceeded: full {}/{}, light {}/{}'.format(overflow['size'], overflow['full'], overflow['full_limit'], overflow['light'],
    overflow['light_limit']) if overflow else '')
    return (result, additions, untranslated, budget)
def run_grow(args):
    catalogue = load_json((path := (ctx := Context(args)).catalogue))
    batch = load_json(Path(args.add))
    def _fc(c): return jc('%s: %s' % kv for kv in sitems(c))
    try:
        policy = plugin_budget_policy(catalogue)
    except ModopsError:
        policy = plugin_budget_policy({})
    try:
        result, additions, untranslated, budget = grow_plan(catalogue, batch, ctx=ctx)
    except ModopsError:
        rows = [r for s in (catalogue, batch) if is_dict(s) and _X44(s) for r in s['entries'] if is_dict(r)]
        counts = {}
        for r in rows:
            try:
                inc(counts, entry_category(r))
            except ValueError:
                pass
        pfm('[grow] Partial category counts (valid object entries): {}', _fc(counts) or 'none')
        usable = [r for r in rows if is_list(_X101(r)) and all((is_text(p) and p for p in _X101(r)))]
        try:
            partial = plugin_budget(usable, ctx)
        except _EL2:
            _X1988()
        else:
            _X1989()
            print_plugin_budget('grow', partial, policy)
        if args.dry_run:
            _X1990()
        raise
    print('[grow] +%s entries' % len(additions))
    counts = Counter(_X1991(additions))
    pfm('[grow] Added categories: {}', _fc(counts))
    print_plugin_budget('grow', budget, policy)
    for e in additions:
        pfm('+ {} [{}]', *_X4840(e))
    for name, modid in untranslated:
        pfm('[grow] translation file ID needed: {} (Nexus mod {})', name, modid)
    _X1992()
    return _log_ret('[grow] dry-run: nothing written',
    0) if args.dry_run else _log_ret(f'[grow] catalogue updated; backup: {_backup_write_catalogue(path, result)}', 0)
def texture_tier(hardware, scale, override=None):
    if override:
        return override
    if (vram := _X409(hardware)) is None:
        return
    import modops_hardware as hw
    _req(is_dict((policy := _X1993(scale))), "scale.texture_tiers must be an object")
    two = _X1994(policy)
    _req(is_dict((four := _X1995(policy))) and is_dict(two), "texture tier thresholds must be objects")
    four_vram = _X1996(four)
    four_h = _X1997(four)
    two_vram = _X1998(two)
    _req(nany((is_bool(v) or _X1999(v) or v < 0 for v in (four_vram, four_h, two_vram))), "texture tier thresholds must be nonnegative numbers")

    def _dim(x):
        return x if is_num(x) and nis(x, bool) and (x > 0) else None
    gib = hw.vram_gib(vram)
    h = _dim(_X2000(hardware))
    uw_4k = (w := _dim(_X2001(hardware))) is not None and h is not None and (w * h >= hw.UW_4K_PIXELS) and (gib >= max(four_vram,
        hw.UW_4K_VRAM_GIB))
    return "4K" if gib >= four_vram and h is not None and (h >= four_h) or uw_4k else "2K" if gib >= two_vram else "1K"
def _variant_rank(key):
    return _X91(m) if (m := _QR191.match((s := strip_s(key)))) else 4 if _QR192.match(s) else 2 if _QR193.match(s) else 1 if _QR194.match(s) else None
def texture_variants(entries, tier):
    changes = []
    unavailable = []
    if tier is None:
        return (changes, unavailable)
    allowed = {'4K': _QT308, '2K': _QT935, '1K': _QT936}[tier]
    for entry in entries:
        if not (variants := _X410(entry)):
            continue
        _req(is_dict(variants), f"{(_k0 := entry['name'])}: variants must be an object")
        ranked = {}
        norm = {}
        for k, v in variants.items():
            sdd(ranked, _variant_rank(k))[str(k).upper()] = v
        if 'DEFAULT' in _X2002(ranked):
            if 4 not in ranked and 2 in ranked:
                ranked[4] = {'4K': _X411(ranked)}
            elif 2 not in ranked and 1 in ranked and (4 not in ranked):
                ranked[2] = {'2K': _X411(ranked)}
        if 1 in ranked and 'LOW_RESOLUTION' in ranked[1]:
            ranked[1] = {'1K': _X2003(ranked)}
        for rank, vs in ranked.items():
            if (nm := f'{rank}K') in vs or _X19(smap(_variant_fileid, vs.values())):
                norm[nm] = vs.get(nm, _X4712(vs))
        if (choice := nx((nm for r in allowed if (nm := f'{r}K') in norm))) is None:
            ap(unavailable, _k0)
            continue
        _req(is_int((fileid := gfid(variant := (val if is_dict((val := norm[choice])) else {'fileid': val})))) and fileid > 0,
            '{}: invalid {} variant fileid'.format(_k0, choice))
        if fileid != gfid(entry):
            _X2004(changes, _k0, gfid(entry), fileid, choice,
                {k: variant[k] for k in _QT4 if gt_s(variant, k) and variant[k]})
    return (changes, unavailable)
KEEP_INSTALLED = "KEEP_INSTALLED"
def _variant_fileid(value): return _X412(value, value)
def _apply_variant_row(row, target, metadata, old_fileid, choices):
    row["fileid"] = target
    if _X282(metadata): row["file_name"] = metadata["file_name"]
    for field in _QT5: row[field] = gs(metadata, field)
    _X2005(row)
    old_pin = row.get("fomod_choice_fileid", old_fileid)
    if is_dict(choices) and is_int(old_pin) and f"{gmid(row)}:{old_pin}" in choices: row["fomod_choice_fileid"] = old_pin
def apply_texture_variants(ctx, entries):
    with_variants = lflt(_X57, _X4156(entries))
    forced, _ = texture_variants([{**e, 'fileid': -1} for e in with_variants], _X59(ctx))
    planned = by_cfn(forced)
    originals = {_X45(e): e for e in entries}
    if (decided := _X2006(ctx)) is None:
        decided = ctx._texture_decided = {}
    stale = set(_X413(ctx, ()))
    optional = _X177(_X414(ctx, ()))

    def v_rank(vs, fid):
        return nx((_variant_rank(k) for k, v in (vs or {}).items() if _variant_fileid(v) == fid))
    candidates = []
    for key, change in planned.items():
        if key in decided:
            continue
        variants = _X410(entry := originals[key])
        if _X2007(entry, (v_ids := smap(_variant_fileid, variants.values()))):
            stale.add(entry['name'])
            decided[key] = None
            continue
        installed = bool((folder := (_X6(mo2, entry['name']) if (mo2 := _X134(ctx)) is not None else None)) and isd(folder))
        receipt = None
        if installed:
            if (val := gfid(installed_meta(ctx, entry))) is None and (folder / 'meta.ini').is_file():
                val = m[1] if (m := _QR9001.search(rtext(folder / 'meta.ini'))) else None
            with _sup(TypeError, ValueError):
                receipt = int(val) if val is not None else None
        rank_r = v_rank(variants, receipt) if receipt is not None else None
        rank_w = v_rank(variants, (wanted := change['planned_fileid']))
        if installed and _X121(entry) and (rank_w is not None) and (receipt != wanted):
            if rank_r is not None and rank_r < rank_w:
                ap(candidates, entry, change, receipt)
                continue
            if receipt is None or receipt not in v_ids:
                ap(candidates, entry, change, KEEP_INSTALLED)
                continue
        decided[key] = wanted
    if candidates:
        present = set()
        saved_md5 = _X2008(ctx)
        try:
            present = set(resolve_nexus(ctx, [{**e, 'fileid': c['planned_fileid']} for e, c, _ in candidates], wait_seconds=0, inventory_only=True,
    write_page=False, browser=True))
        except Exception as exc:
            pfm('[plan] optional texture upgrade check unavailable: {}', ename(exc))
        finally:
            if saved_md5 is not None:
                ctx.verified_nexus_md5 = saved_md5
        for entry, change, receipt in candidates:
            key = cfn(entry)
            if _X119(entry, present):
                decided[key] = change['planned_fileid']
            else:
                decided[key], optional[entry['name']] = (receipt, mkd('name modid fileid archive', entry['name'], gmid(entry),
    change['planned_fileid'], _X2009(change['metadata'])))
    ctx._texture_stale = sorted(stale)
    ctx._texture_optional = sk(optional.values(), _X4561())
    choices = _X85(as_dict(ctx.rules))
    changes = []
    for key, change in planned.items():
        row = originals[key]
        if (target := decided.get(key)) == KEEP_INSTALLED:
            _X2010(row)
            continue
        if target is None:
            continue
        if _X4841(change, target):
            _X2010(row)
        if target == gfid(row):
            continue
        if _X4842(change, target):
            meta = change['metadata']
        else:
            var = nx((({'fileid': target, **v} if is_dict(v) else {'fileid': v} for v in _X4157(row) if _variant_fileid(v) == target)), {})
            meta = {k: var[k] for k in _QT4 if gt_s(var, k) and var[k]}
        _X2011(changes, row['name'], (old := gfid(row)), target)
        _apply_variant_row(row, target, meta, old, choices)
    return (changes, [e['name'] for e in with_variants if ncfnin(e, planned)])
def go_texture_tier(ctx, entries):
    try:
        from modops_stability import planning_hardware
        tier = ctx._texture_tier = texture_tier((hardware := planning_hardware(ctx)), _scale(ctx))
        if tier is None:
            line, changes, unavailable, stale, optional = ('[plan] texture tier unknown (no automatic changes)', [], [], [], [])
        else:
            changes, unavailable = apply_texture_variants(ctx, entries)
            stale = list(_X413(ctx, ()))
            optional = list(_X414(ctx, ()))
            h, vb = _X2012(hardware)
            with_v = sum((1 for e in entries if _X1949(e) and _X57(e)))
            line = '[plan] texture tier {} (VRAM {}, {}): {} entries use {} or lower variants ({} changed), {} unavailable, {} stale_variant_map, {} optional upgrades'.format(tier,
                f'{round(vb / 2 ** 30)} GiB' if is_int(vb) and vb > 0 else 'unknown', 'unknown' if h is None else str(h) + 'p', with_v - len(unavailable), tier, len(changes), len(unavailable), len(stale), len(optional))
        print(line)
    except Exception as exc:
        ctx._texture_tier = None
        return _log_ret('[plan] texture tier unavailable (%s); no automatic changes' % ename(exc), None)
    try:
        if _rep(ctx) is not None:
            from modops_size import classify_unavailable
            by_name = by_cfn(entries)
            ukinds = {}
            for name in unavailable:
                inc(ukinds, classify_unavailable(gd(by_name, cf(name))))
            ctx._go_report['texture_tier'] = mkd('tier changed unavailable unavailable_kinds stale_variant_map optional_upgrades', tier, _X93(changes),
                list(unavailable), ukinds, stale, optional)
        if not _dry(ctx) and is_int((vb := _X409(hardware))) and (vb > 0):
            import modops_hardware as _hw
            hw_d = {'gpu': {'description': _X2013(hardware), 'vram_bytes': vb}, 'display': {'width': _X2014(hardware),
                'height': _X2015(hardware), 'refresh_hz': _X2016(hardware)}}
            if 0 < _X2017((pol := (pfn(ctx, hardware=hw_d) if callable((pfn := _X415(_hw))) else _hw.hardware_policy(hw_d)))) <= 12:
                if callable((ov_fn := _X2018(modops_size))):
                    ov_r = ov_fn(ctx, pol)
                    if _rep(ctx) is not None:
                        ctx._go_report['vram_overlay'] = ov_r
                elif callable((bf_fn := _X2019(modops_size))):
                    t_base = _X416(ctx) or (_X288(ctx) if _X134(ctx) else None)
                    if (tc := (_X2020() or (str(p_tc) if t_base and isf((p_tc := _X2021(t_base))) else None))):
                        ov_r = bf_fn(ctx, tier=_X2022(pol) or tier or '2K', texconv_exe=tc)
                        if _rep(ctx) is not None:
                            ctx._go_report['vram_overlay'] = ov_r
    except Exception as exc:
        pfm('[plan] texture tier post-step warning (%s)', ename(exc))
    return tier
def run_plan(args):
    from modops_stability import disk_preflight, planning_hardware
    from modops_size import collect_tier_live_evidence, effective_verified_max, selected_size, sizes_json, tier_budget_table, tier_expansion_readiness
    if _X2023(args):
        return _log_ret(jdump(sizes_json(load_json(Path(args.catalog)), _X37(args)), separators=_QT901), 0)
    catalogue = load_json((ctx := Context(args)).catalogue)
    entries = read_catalogue(ctx)
    hardware = planning_hardware(ctx)
    policy = plugin_budget_policy(catalogue)
    changes, unavailable = texture_variants(entries, (tier := texture_tier(hardware, _X396(catalogue), args.tier)))
    changes_by_name = by_cfn(changes)
    disk_entries = []
    installed_replacements = 0
    for entry in entries:
        if ncfin((row := dict(entry)), changes_by_name):
            _X2005(row)
            if isd(_mod(ctx, row['name'])):
                installed_replacements += 1
        ap(disk_entries, row)
    disk = disk_preflight(ctx, disk_entries)
    disk['unknown_variant_replacements'] = installed_replacements
    report = _X2024('schema hardware tier tier_override changes unavailable plugin_budget disk_preflight', hardware, tier, args.tier,
    changes, unavailable, {**(budget := plugin_budget(entries, ctx)), **policy, 'full_limit': policy['hard_full'] - policy['reserve_full'],
    'light_limit': policy['light']}, disk)

    def shown(v):
        return 'unknown' if v is None else str(v)
    pfm('[plan] CPU: {}; physical cores: {}\n[plan] RAM total: {} bytes\n[plan] GPU: {}; VRAM total: {} bytes\n[plan] Display: {} x {}, {} Hz\n[plan] Texture tier: {}{}', shown(hardware['cpu_name']), shown(hardware['cpu_cores']), shown(hardware['ram_bytes']), shown(hardware['gpu_name']), shown(hardware['vram_bytes']), shown(hardware['display_width']), shown(hardware['display_height']), shown(hardware['refresh_hz']), tier or 'unknown (no automatic changes)', ' (override)' if args.tier else '')
    for r in changes:
        pfm('[plan] {}: fileid {} -> {} ({})', *_X4843(r))
    for name in unavailable:
        pfm('[plan] {}: no variant at or below {}; unchanged', name, tier)
    print_plugin_budget('plan', budget, policy)
    table = tier_budget_table(catalogue, ctx=ctx, reporter=print)
    if (plan_sz := selected_size(ctx, catalogue)) > effective_verified_max():
        report['tier_expansion'] = te = tier_expansion_readiness(catalogue, plan_sz, ctx=ctx, evidence=collect_tier_live_evidence(ctx, plan_sz),
    budget_row=nx((r for r in table if _X2025(r, plan_sz))))
        pfm('[plan] Tier expansion {}: {} (blockers={}, open_gates={})', plan_sz, te['status'], _X2026(te), _X2027(te))
    pfm('[plan] Disk known minimum: {} bytes; free: {} bytes; unknown archives: {}; unknown installed variant replacements: {}',
    disk['required_free_bytes_at_2_5x'], shown(disk['free_bytes']), disk['unknown_archives'], installed_replacements)
    if disk['warnings']:
        pfm('[plan] Disk warnings: {}', _X4141(disk))
    _req(_pnc(_pabs((output := (Path(args.output) if args.output else _X2028(ctx))))) != _pnc(_pabs(ctx.catalogue)),
    'plan output must not overwrite the catalogue')
    if args.apply and changes:
        updated = {**catalogue, 'entries': []}
        choices = _X85(ctx.rules)
        for entry in catalogue['entries']:
            if (ch := changes_by_name.get(_X45(row := dict(entry)))):
                _apply_variant_row(row, *_X4844(ch), choices)
            _X2029(updated, row)
        pfm('[plan] Catalogue updated atomically; backup: {}', _backup_write_catalogue(ctx.catalogue, updated))
    elif args.apply:
        _X2030()
    write_json(output, report)
    return _log_ret(f'[plan] Report: {output}', 0)
def run_requirements_dry_run(args, *, adapter=None):
    _req(_X2031(args), 'requirements command requires --dry-run')
    from modops_requirements import audit as requirements_audit, deactivate_waiting_parents
    entries, report = requirements_audit((ctx := Context(args)), adapter=adapter, persist=False, cache_only=True, full=_X2032(args))
    pfm('[requirements] DRY-RUN: catalogue/profile unchanged; cache only{}', ' (full coverage until quota)' if _X2033(args) else '')
    for item in report['auto_added']:
        pfm('[requirements] would add {} for {}', *_X4845(item))
    classes = _X2034('keep hold skip warn add', 0, 0, 0, _X4158(report))
    for item in report['parents']:
        action = _X2035(item)
        name = item['name']
        if (state := item['state']) == 'BLOCKED':
            classes['skip'] += 1
            pfm('[requirements] would skip (blocked: {}) {}', reasons[0] if (reasons := _X2036(item, [_X120(r) for r in _X417(item) if _X4159(r)])) else 'unverified dependency', name)
        elif action == 'KEEP_LAST_GOOD':
            classes['keep'] += 1
            pfm('[requirements] would keep (metadata unavailable) {}', name)
        elif state == 'REVIEW':
            classes['warn'] += 1
            pfm('[requirements] would warn {} ({})', name, _X4160((_X120(r) for r in _X418(item) if _X419(r))))
        elif action == 'SKIP_THIS_RUN':
            classes['hold'] += 1
            pfm('[requirements] would hold {} ({})', name, state)
    for kind, field in _QT3:
        _req(veq(classes, kind, _X2037(report, field, classes[kind])), f'requirements dry-run class/summary mismatch: {field}')
    pfm('[requirements] dry-run classes: would keep {}, would hold {}, would skip {}, would warn {}, would add {}', *_X4846(classes))
    try:
        for name in deactivate_waiting_parents(ctx, entries, dry_run=True):
            pfm('[requirements] would deactivate {}', name)
    except ModopsError as exc:
        pfm('[requirements] would refuse deactivation: {}', str(exc))
    return _log_ret('[requirements] DRY-RUN summary: ' + jc(('{}={}'.format(k, v) for k, v in sorted(_X2038(report)))), 0)
def run_models_command(args): return __import__("modops_models").command(ga(args, "models_argv") or [])
@_ctxmgr
def _translate_profile_lock(ctx):
    with _hold_profile_lock(ctx) as (held, _, _): yield held
def run_translate_model_command(args):
    from modops_model_translate import go_model_translation, export_translation_queue, import_translation_answers
    _req(_X4770(args) or 1 <= args.minutes <= 1440, "translate --minutes must be 1..1440")
    _req(isd((ctx := Context(args)).profile_dir), "model translation requires an existing MO2 profile")
    with _translate_profile_lock(ctx) as acquired:
        if not acquired:
            return _log_ret("[models-translate] OFF: PROFILE_BUSY (go or another translation job holds the profile lock)", 1)
        if args.export_queue is not None:
            export_translation_queue(ctx, args.export_queue)
            return 0
        return (0 if veq(import_translation_answers(ctx, args.import_answers), "status", "COMPLETE") else 1) if args.import_answers is not None else _log_ret("[models-translate] standalone: {}, remaining={}, calls={}".format((res := go_model_translation(ctx, refill=(lambda: {"status": "SKIPPED_NO_REFILL"}) if gaf(args, "no_refill") else lambda: go_cht_fill(ctx), max_batches=100000, wall_budget=args.minutes * 60, progress_every=10))["status"], res.get("remaining_strings", "?"), g0(res, "calls")), 1 if veq(res, "status", "OFF") else 0)
def run_plugin_light_command(args):
    _req(is_dict((catalogue := load_json((ctx := Context(args)).catalogue))) and _X44(catalogue),
        "plugin-light requires a catalogue entries list")
    _req(nany(map(ndict, catalogue['entries'])), "plugin-light catalogue contains a non-object entry")
    table, counts = plugin_light_inventory(ctx, lflt(_X46, catalogue['entries']))
    pfm("[plugin-light] light {}, full {}, not found {}, unreadable {}, left out {}", *_X4847(counts))
    if args.write:
        write_json((target := plugin_light_path()), table)
        pfm("[plugin-light] wrote {}", target)
    return 0
def run_renew_command(args):
    import modops_size as size, modops_sources as src
    _ban(args.spec and args.discover, '--spec and --discover are exclusive')
    rep = size.execute_renewal((ctx := Context(args)), load_json(Path(args.spec)) if args.spec else src.discover_renewal_spec(ctx,
        discover=bool(args.discover), save_mode=args.save_mode, slots_path=args.slots, max_calls=args.max_calls, click_output=args.click_output, write=bool(args.execute)), save_mode=args.save_mode, execute=bool(args.execute))
    bad = args.execute and bool(_X393(rep, amap(_X394, _X4161(rep))))
    if args.prune_retired:
        on = cfs(ordered_mods(ctx.profile_dir))
        rep['reclaim'] = size.reclaim_retired_mods(ctx, [e['name'] for e in _X420(load_json(ctx.catalogue)) if _X137(e) and _X2041(e) and any_cfin(e['superseded_by'], on)], dry_run=_X4771(args) or bad)
        if _X2042(rep, not _X4162(rep['reclaim'])):
            write_json(_X2043(ctx), rep)
    if args.output:
        write_json(Path(args.output), rep)
    return _log_ret(_jdump(rep), 1 if bad else 0)
def run_tier_expand_command(args):
    import modops_size as size, modops_sources as src
    ctx = Context(args)
    if _X2044(args):
        return _log_ret(_jdump(src.curate_mirrors(ctx, apply=bool(args.apply))), 0)
    target = _X2045(args.size)
    up, tex, zero = (ga(args, k) for k in _QT2)
    cu, pr, ex, ap_, i4, nd, ev_p, out_p = args.curate, args.promote, args.execute, args.apply, args.include_4k, args.no_discover, args.evidence, args.output
    if args.plan_ceiling:
        _ban(args.curate_to is not None or cu or pr or ex or ap_ or i4 or nd or up or tex
            or zero, '--plan-ceiling cannot combine with curation/promotion flags')
        rep = size.scale_ceiling_report(ctx)
        return _log_ret(_jdump(rep) if args.json else '[tier-expand] scale ceiling: tier {} -> safe auto max {} (binding {}); full {}/{}, light {}/{}, RefHandles {}/{}, hardware max {}'.format(*gg(rep,
            'current_tier safe_auto_max_tier binding_limit full full_cap light light_cap'), _X2046(rep), rep['ref_handles_cap'], _X2047(rep)), 0)
    if args.curate_to is not None:
        _ban(cu or pr or ex or args.size or out_p or ev_p, '--curate-to cannot combine with --curate/--promote/--execute/--size/--output/--evidence')
        _ban(i4 and tex and (tex != '4K'), '--include-4k conflicts with --texture-tier')
        rep = src.curate_to_tier(ctx, args.curate_to, max_calls_per_wave=args.max_calls_per_wave, discover=_X4772(args),
            click_output=args.click_output, apply=bool(ap_), include_4k_upgrades=i4, cache_dir=args.cache, global_first=_X4773(args), global_sources_path=args.global_sources, include_tier_upgrades=bool(up), texture_tier=tex, zero_full_slots=bool(zero))
        click = _X2048(rep)
        return _log_ret(_jdump(rep) if args.json else '[tier-expand] curate-to {}: {} wave(s), curated {}, global auto-direct {}, click page {} ({})'.format(args.curate_to,
            len(_X2049(rep)), _X2050(rep), _X2051(rep), _X2052(click), _X2053(click)) + ('; %s' % rep['hardware_advisory'] if _X2054(rep) else ''), 0 if _X2055(rep) else 1)
    _ban(i4 or nd or up or tex or zero, '--include-4k/--include-tier-upgrades/--no-discover/--texture-tier/--zero-full-slots require --curate-to')
    _ban(cu and pr, 'choose either --curate or --promote')
    _ban(cu and ex or (pr and ap_), '--curate writes with --apply, --promote with --execute')
    _req(cu or pr or (not (ap_ or ex)), '--apply/--execute need --curate or --promote')
    _ban(pr and ex and ev_p, '--promote --execute collects live evidence; --evidence is for dry runs')
    if cu:
        rep = src.curate_tier_batch(ctx, target, target_count=args.target_count, max_calls=args.max_calls, output_path=out_p,
            click_output=args.click_output, apply=bool(ap_), cache_path=args.cache, global_first=_X4773(args), global_sources_path=args.global_sources)
    elif pr:
        rep = size.promote_tier(ctx, target, execute=bool(ex), evidence=load_json(Path(ev_p)) if ev_p else None)
    else:
        rep = size.tier_expansion_readiness(load_json(ctx.catalogue), target, evidence=load_json(Path(ev_p)) if ev_p else size.collect_tier_live_evidence(ctx, target), ctx=ctx)
    if out_p and (_X4774(args)):
        write_json(Path(out_p), rep)
    return _log_ret(_jdump(rep), 1 if pr and ex and _X2056(rep) or (cu and ap_ and _X2057(rep)) else 0)
def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    (size_parent := argparse.ArgumentParser(add_help=False)).add_argument('--size', type=parse_size, default=None)
    subs = parser.add_subparsers(dest='command', required=True)
    default_cat = settings_catalog(None)
    try:
        default_cat = settings_catalog(read_local_settings())
    except Exception:
        pass
    cli = _X4652()
    types = {'fps': lambda s: 'auto' if _X2058(str(s)) else int(s)}
    choices = {'tiers': TEXTURE_TIERS}
    for spec in cli['commands']:
        add_cli_args((sp := subs.add_parser(spec['name'], parents=[size_parent] if _X150(spec) else [], **{'add_help': False} if _X2059(spec) else {})), spec, types=types, choices=choices)
        if (ctx_mode := _X2060(spec)):
            sp.add_argument('--profile', **{'required': True} if ctx_mode == 'req' else {'default': 'ModOps-Main'})
            sp.add_argument('--catalog', default=default_cat)
            sp.add_argument('--lang', dest='game_lang', choices=_QT162)
            for o in cli['ctx_opts']:
                sp.add_argument(o)
    args, extra = parser.parse_known_args(argv)
    if extra and args.command != 'models':
        parser.error('unrecognized arguments: ' + j1(extra))
    args.models_argv = extra
    for bad, msg in ((args.command == 'go' and args.acquire_only and (args.dry_run or args.compact),
        'go --acquire-only cannot be combined with --dry-run or --compact'), (args.command == 'optimize' and args.restore_os and args.include_mpo,
            'optimize --restore-os cannot be combined with --include-mpo'), (args.command == 'optimize' and args.result_file and (not (args.os_only
                and args.no_elevate)), 'optimize --result-file requires --os-only and --no-elevate'), (args.command == 'tune' and args.c1 + args.readback
                    + bool(args.dry_run or args.fps is not None or args.vrr) > 1, 'tune --c1, --readback and --dry-run/--fps/--vrr are exclusive')):
        if bad:
            parser.error(msg)
    watch = None
    try:
        cmd = args.command
        if _X4775(args) and _X2061(args) and (not _skip_hostlock(['', *(sys.argv[1:] if argv is None else argv)])):
            _X927().owner_switches((watch := Context(args)))
        def jout(obj):
            return _log_ret(jdump(obj, default=str), 0)
        cx = lambda: Context(args)
        if cmd in (dispatch := mk('models translate plan grow requirements plugin-light update conflicts renew tier-expand optimize doctor after-play adopt lean tour due sort add restore-compact',
            run_models_command, run_translate_model_command, run_plan, run_grow, run_requirements_dry_run, run_plugin_light_command, run_update, run_conflicts_command, run_renew_command, run_tier_expand_command, run_health_command, run_health_command,
            lambda _a: jout(_X1125().after_play(cx())),
            lambda a: _X959().run_adopt_command(a),
            lambda a: jout(modops_vfs_engine.lean_run(cx(), dry=a.dry_run)),
            lambda _a: jout(_X2062().run(cx())),
            lambda _a: _X1777().run_due(cx),
            lambda _a: sum((print(n) is None for n in sort_mods(read_catalogue(cx())))) * 0,
            lambda a: _X1674().run_add(a),
            lambda a: jout(restore_compact_cli(cx(), a.plugin, provider=a.provider)))):
            return dispatch[cmd](args)
        if cmd == 'restore-relief':
            rctx = cx()
            if _X2061(args):
                _ban(skyrim_running(), 'SKYRIM_ALREADY_RUNNING: close SkyrimSE.exe before restore-relief')
                _ban(_X2063().mo2_running(), 'MO2_ALREADY_RUNNING: close ModOrganizer.exe before restore-relief')
            return jout(_X1825().restore_relief(rctx, layer=args.layer, plugin=args.plugin, dry_run=bool(args.dry_run)))
        if cmd == 'go':
            with contextlib.nullcontext() if args.dry_run else modops_stability.display_awake():
                return run_go(args)
        if cmd == 'lod':
            _req(isd((ctx := Context(args)).profile_dir), 'MO2 profile does not exist')
            require_owned_profile(ctx)
            return _log_ret(jdump((res := run_lod_command(ctx)), indent=2, default=str), lod_exit_code(res))
        if cmd in cli['stability']:
            return run_scale_command(args)
        restore(args.snapshot, catalogue=True)
        return 0
    except (ModopsError, DesktopLeaseError, modops_hostlock.ModelGuardError, RuntimeError, OSError, ValueError, _SubErr, ET.ParseError,
        zipfile.BadZipFile) as exc:
        pfm('ERROR: {}', exc, file=sys.stderr)
        return 1
    finally:
        watch and _X927().seal(watch, True)
def _skip_hostlock(argv):
    flags = {_X2(a)[0] for a in argv[1:] if _X328(a)}
    ro = (cmd := j0(argv[1:2])) in _QT1 or (cmd == "add" and "--accept" not in flags) or (cmd == "plan"
        and "--sizes-json" in flags) or (cmd == "plugin-light" and "--write" not in flags) or (cmd in _QT0 and "--fix" not in flags) or (cmd == "translate"
        and "--export-queue" in flags) or (cmd == "tune" and "--dry-run" in flags and (not flags & {"--c1", "--readback"})) or (cmd in _QT309
        and "--dry-run" in flags) or (cmd == "restore-relief" and "--dry-run" in flags) or (cmd == "optimize"
        and ({"--os-only", "--no-elevate", "--result-file"} <= flags or "--audit" in flags))
    return bool(flags & {"-h", "--help"} or ro)
if __name__ == "__main__":
    try:
        if _skip_hostlock(sys.argv): code = main()
        else:
            with modops_hostlock.held("modops " + j1(sys.argv[1:2])): code = main()
    except modops_hostlock.HostLockError as exc:
        pfm('[hostlock] {}', exc, file=sys.stderr)
        code = 3
    raise SystemExit(code)

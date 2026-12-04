"""Traditional Chinese coverage, dictionary harvest and text fill for the whole modlist (stdlib only)."""
import configparser, hashlib, json, mmap, re, struct, time, unicodedata, zlib
from collections import defaultdict
from functools import lru_cache
from pathlib import Path
import modops_archive_refs as _archives
from modops_conflicts import PluginError, effective_load_order, iter_records, iter_subrecords, read_tes4
from modops_lstring import (_body as _record_body, _child, _sub_bytes as _encode_sub, build_table as _build_strings_table,
                            encode_entry as _encode_strings_entry, string_spans as _lstring_spans, table_kind as strings_kind)
from modops_lz4 import _lz4_block, _lz4_decode
import modops_owner_terms as owner_terms
import modops_s2twp as s2twp
from modops_shared import active_plugins_list, atomic_replace_bytes, hash_file, read_json_or, sha256_bytes, sha256_json
CLASSES, SAMPLE_LIMIT, GAME_LABEL, SCHEMA = ("CHT", "CHS", "EN", "OTHER", "ID", "JA"), 20, "(game Data)", "modops.translate.v1"
ROOT = Path(__file__).resolve().parents[1]
RECORD_SUBRECORDS = {**dict.fromkeys(("CELL", "WRLD", "LCTN", "DIAL", "REFR", "CONT", "DOOR", "FURN", "SLGM", "LIGH", "TREE", "EXPL", "HAZD"), ("FULL",)),
    **dict.fromkeys(("WEAP", "ARMO", "MISC", "ALCH", "INGR", "SPEL", "PERK", "KEYM", "AMMO", "SCRL", "SHOU", "AVIF"), ("FULL", "DESC")),
    "BOOK": ("FULL", "DESC", "CNAM"), "MGEF": ("FULL", "DESC", "DNAM"), "QUST": ("FULL", "DESC", "NNAM", "CNAM"),
    "NPC_": ("FULL", "SHRT"), "INFO": ("NAM1", "RNAM"), "MESG": ("FULL", "DESC", "ITXT"), "ACTI": ("FULL", "RNAM"), "FLOR": ("FULL", "RNAM"), "WOOP": ("FULL", "TNAM"),
}
_SUBS = {k.encode(): frozenset(s.encode() for s in v) for k, v in RECORD_SUBRECORDS.items()}
_LOCALIZED_TEXT_LAYOUTS = {b"MGEF": frozenset((b"FULL", b"DESC", b"DNAM")), b"ACTI": frozenset((b"FULL", b"RNAM")),
                           b"FLOR": frozenset((b"FULL", b"RNAM")), b"NPC_": frozenset((b"FULL", b"SHRT"))}
_TOP_GROUPS = frozenset(_SUBS) - {b"INFO", b"REFR"}
def _known_traditional_characters():
    ent = d.get("entries") if isinstance(d := read_json_or(ROOT / "config/cht-dictionary.json", {}), dict) else None
    return frozenset(c for v in ent.values() if isinstance(v, str) for c in v) if isinstance(ent, dict) else frozenset()
SIMPLIFIED_ONLY = frozenset(s2twp.simplified_only_characters() - _known_traditional_characters())
_SOURCE_SIMPLIFIED_HINTS = frozenset("万筑")
_TAG = re.compile(r"<[^>]*>|%[-+#0-9.]*[a-zA-Z%]|\$[A-Za-z_][A-Za-z0-9_]*|\{[0-9]+\}")
_KANA = re.compile(r"[ぁ-ゖゝ-ゟァ-ヺー-ヿ]")
JA_PLUGIN_MIN_KANA, JA_PLUGIN_SHARE = 5, 0.2
_IDENT_CHARS = re.compile(r"[A-Za-z0-9_.:\-]+")
_CAMEL_OR_DIGIT = re.compile(r"[a-z][A-Z]|[A-Za-z][0-9]|[0-9][A-Za-z]")
_TRANSLATION_FILE = re.compile(r"^interface/(?:translations/)?([^/]+)_(english|chinese)\.txt$")
def _is_cjk(ch):
    code = ord(ch)
    return 0x4E00 <= code <= 0x9FFF or 0x3400 <= code <= 0x4DBF or 0xF900 <= code <= 0xFAFF or 0x20000 <= code <= 0x2A6DF
def _s2twp_output(text):
    if not any(_is_cjk(ch) for ch in text):
        return text
    out, pos = [], 0
    for m in _TAG.finditer(text):
        out.extend((s2twp.convert(text[pos:m.start()]), m.group(0)))
        pos = m.end()
    return "".join([*out, s2twp.convert(text[pos:])])
def _translation_for(text, dictionary):
    if not isinstance(text, str) or _KANA.search(text):
        return None
    if text in dictionary and classify_source(text) in ("EN", "CHS"):
        return dictionary[text]
    conv = _s2twp_output(text)
    return conv if conv != text else None
def has_kana(text):
    return isinstance(text, str) and _KANA.search(_TAG.sub(" ", text)) is not None
def _verified_target_pair(source, target, dictionary, *, japanese=False):
    if not (isinstance(source, str) and isinstance(target, str) and source != target and classify(target) == "CHT" and not has_kana(target)):
        return False
    return dictionary.get(source) == target if japanese else (classify_source(source) in ("EN", "CHS") and _translation_for(source, dictionary) == target)
def japanese_plugins(parsed):
    names = set()
    for p in parsed:
        if not _is_generated_fill(p):
            cjk = kana = 0
            for *_x, val in p["record"]["texts"]:
                if not isinstance(val, int):
                    txt = decode_text(val)
                    hk = has_kana(txt)
                    if hk or any(_is_cjk(c) for c in _TAG.sub(" ", txt)):
                        cjk += 1
                        kana += hk
            if kana >= JA_PLUGIN_MIN_KANA and kana >= JA_PLUGIN_SHARE * cjk:
                names.add(p["name"].casefold())
    return names
def is_japanese_source(text, *, japanese_plugin=False):
    return has_kana(text) or (japanese_plugin and any(_is_cjk(ch) for ch in _TAG.sub(" ", text)))
def _validated_pair(text, pair):
    return (isinstance(pair, tuple) and len(pair) == 2 and pair[1] == text and pair[0] != pair[1]
            and (classify_source(pair[0]) in ("EN", "CHS") or is_japanese_source(pair[0], japanese_plugin=True))
            and classify(pair[1]) == "CHT" and not has_kana(pair[1]))
def _owner_fold(text):
    for rule in owner_terms.load_rules():
        for old, new in rule.pairs:
            text = text.replace(old, new)
    return text
def _verified_owner_pair(source, target, dictionary):
    if not (isinstance(source, str) and isinstance(target, str) and source != target and classify_source(source) in ("EN", "CHS") and classify(target) == "CHT" and not has_kana(target)):
        return False
    exp = _translation_for(source, dictionary)
    return exp is not None and _owner_fold(exp) == _owner_fold(target)
def scan_class(text, pair, *, japanese_plugin=False):
    if _validated_pair(text, pair):
        return classify(text)
    return "JA" if is_japanese_source(text, japanese_plugin=japanese_plugin) else classify_source(text)
def _classify(text, *, source=False):
    cjk, st = False, (_TAG.sub(" ", text) if source else text)
    for ch in st:
        if _is_cjk(ch):
            cjk = True
            if ch in SIMPLIFIED_ONLY or (source and ch in _SOURCE_SIMPLIFIED_HINTS):
                return "CHS"
    if cjk:
        return "CHT"
    ascii_l = False
    for ch in (st if source else _TAG.sub(" ", text)):
        if ch.isalpha():
            if ord(ch) > 127:
                return "OTHER"
            ascii_l = True
    return ("ID" if is_identifier(text) else "EN") if ascii_l else "OTHER"
def classify(text):
    return _classify(text)
def classify_source(text):
    return _classify(text, source=True)
def is_identifier(text):
    return bool(_IDENT_CHARS.fullmatch(text)) and ("_" in text or bool(_CAMEL_OR_DIGIT.search(text)))
def decode_text(raw):
    raw = raw.split(b"\0", 1)[0]
    for codec in ("utf-8", "cp950", "gbk"):
        try:
            return raw.decode(codec)
        except UnicodeDecodeError:
            pass
    return raw.decode("cp1252", "replace")
def parse_strings(data, kind):
    return {sid: data[ts:end - 1].split(b"\0", 1)[0] for sid, _s, ts, end in _lstring_spans(data, kind, unique_ids=True)}
def _rewrite_strings(data, kind, fn):
    rows, changed = [], {}
    for sid, start, ts, end in _lstring_spans(data, kind, unique_ids=True):
        rep = fn(sid, data[ts:end - 1])
        rows.append((sid, data[start:end] if rep is None else _encode_strings_entry(kind, rep.encode("utf-8"))))
        if rep is not None:
            changed[sid] = rep
    return (_build_strings_table(rows) if changed else data), changed
def fill_strings(data, kind, dictionary):
    return _rewrite_strings(data, kind, lambda _sid, raw: _translation_for(decode_text(raw), dictionary) if dictionary else None)
_CORRUPT_Q, _WORD_OR_CJK = re.compile(r"\?{2,}|？{2,}"), re.compile(r"[\w\u4e00-\u9fff]")
def _decode_utf8(raw):
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return None
def _is_corrupted_string(raw):
    if (s := _decode_utf8(raw)) is not None:
        return "\ufffd" in s or (bool(_CORRUPT_Q.search(s)) and not _WORD_OR_CJK.search(s))
    try:
        s950 = raw.decode("cp950")
    except UnicodeDecodeError:
        return True
    return "\ufffd" in s950 or bool(_CORRUPT_Q.search(s950)) or not _WORD_OR_CJK.search(s950)
def _official_bsa_strings(game_dir, stem, kind, cache=None):
    stem_cf, kind_cf = stem.casefold(), kind.casefold()
    if not game_dir or stem_cf not in ("skyrim", "update", "dawnguard", "hearthfires", "dragonborn") or not (bsa := Path(game_dir) / "Data" / "Skyrim - Interface.bsa").is_file():
        return {}, {}
    if (key := (str(bsa), stem_cf, kind_cf)) not in (cache := {} if cache is None else cache):
        try:
            if (inv := cache.get(("inv", str(bsa)))) is None:
                inv = cache[("inv", str(bsa))] = {r["name"].casefold(): r for r in _archives.bsa_inventory(bsa)}
            total = bsa.stat().st_size
            with bsa.open("rb") as h:
                out = {lang: parse_strings(_archives._member(h, r["offset"], r["length"] & 0x3fffffff, total, bool(r["flags"] & 4) ^ bool(r["length"] & 0x40000000), bsa=True, embedded=bool(r["flags"] & 0x100), version=r["version"]), kind_cf)
                       for lang in ("chinese", "english") if (r := inv.get(f"strings/{stem_cf}_{lang}.{kind_cf}"))}
            cache[key] = (out.get("chinese", {}), out.get("english", {}))
        except (OSError, ValueError, struct.error, zlib.error):
            cache[key] = ({}, {})
    return cache[key]
def repair_corrupted_strings(data, kind, dictionary, cn_map, en_map):
    def fix(sid, raw):
        if not _is_corrupted_string(raw):
            return None
        txt, en_txt = _decode_utf8(raw), (decode_text(en_raw) if (en_raw := en_map.get(sid) if en_map else None) is not None else None)
        en_ok = bool(en_txt is not None and "\ufffd" not in en_txt and _WORD_OR_CJK.search(en_txt))
        if txt is not None and "\ufffd" not in txt and not en_ok:
            return None
        rep = _translation_for(en_txt, dictionary) if (en_txt is not None and dictionary) else None
        if (rep is None or "\ufffd" in rep) and cn_map and (cn_raw := cn_map.get(sid)) and not _is_corrupted_string(cn_raw):
            rep = owner_terms.apply(en_txt, _s2twp_output(cn_raw.decode("utf-8")))
        return None if (rep is None or "\ufffd" in rep or rep == txt) else rep
    return _rewrite_strings(data, kind, fix)
def _open_plugin(path, handler):
    with path.open("rb") as f:
        size = f.seek(0, 2)
        if size < 24:
            raise ValueError("plugin smaller than TES4 record header")
        f.seek(0)
        with mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as mm:
            return handler(mm, size)
def _origins(masters, path):
    return [m.casefold() for m in masters] + [path.name.casefold()]
def _record_error(path, kind, form_id, pos, exc):
    return PluginError(f"{path.name}: {kind.decode('latin-1')} {form_id:08X} at file offset {pos} (payload starts {pos + 24}): {exc}")
def read_plugin_text(path):
    res = {"masters": [], "localized": False, "records": set(), "texts": [], "errors": [], "edids": {}}
    def walk(mm, size):
        hdr = read_tes4(mm, size)
        res["masters"], res["localized"], origins = hdr["masters"], bool(hdr["flags"] & 0x80), _origins(hdr["masters"], path)
        for pos, kind, flags, fid, end, _d in iter_records(mm, size, hdr["start"], top=_TOP_GROUPS):
            if not fid:
                continue
            idx, oid = (fid >> 24) & 0xFF, fid & 0xFFFFFF
            if idx >= len(origins):
                res["errors"].append(f"unresolved FormID master index {idx} at offset {pos}")
                continue
            origin = origins[idx]
            res["records"].add((origin, oid))
            if (wanted := _SUBS.get(kind)) is None:
                continue
            seen, rtype = defaultdict(int), kind.decode()
            try:
                for sub, payload in iter_subrecords(_record_body(mm, pos, end, flags)):
                    if sub == b"EDID":
                        res["edids"][(origin, oid)] = payload.split(b"\0", 1)[0]
                    if sub in wanted:
                        name = sub.decode()
                        n = seen[name]
                        seen[name] += 1
                        val = struct.unpack("<I", payload)[0] if res["localized"] and len(payload) == 4 else payload.split(b"\0", 1)[0]
                        if val:
                            res["texts"].append((origin, oid, rtype, name, n, val))
            except (ValueError, struct.error, zlib.error) as exc:
                raise _record_error(path, kind, fid, pos, exc) from exc
    try:
        _open_plugin(path, walk)
    except (OSError, ValueError, struct.error, zlib.error) as exc:
        res["errors"].append(f"parse error: {type(exc).__name__}: {exc}")
    return res
def plugin_index(path):
    res = {"masters": [], "own": {}, "overrides": {}, "errors": []}
    def walk(mm, size):
        hdr = read_tes4(mm, size)
        res["masters"], origins, own_idx = hdr["masters"], _origins(hdr["masters"], path), len(hdr["masters"])
        for _p, kind, _f, fid, _e, _d in iter_records(mm, size, hdr["start"]):
            if fid:
                idx, oid = (fid >> 24) & 0xFF, fid & 0xFFFFFF
                if idx == own_idx:
                    res["own"][oid] = kind.decode()
                elif idx < own_idx:
                    res["overrides"][(origins[idx], oid)] = kind.decode()
                else:
                    res["errors"].append(f"unresolved FormID master index {idx}")
    try:
        _open_plugin(path, walk)
    except (OSError, ValueError, struct.error) as exc:
        res["errors"].append(f"parse error: {type(exc).__name__}: {exc}")
    return res
def plugin_header(path):
    def read(mm, size):
        hdr = read_tes4(mm, size)
        flags = hdr.pop("flags")
        for k in ("start", "raw_masters"):
            hdr.pop(k)
        return {**hdr, "flags": flags, "esl": bool(flags & 0x200), "localized": bool(flags & 0x80)}
    return _open_plugin(path, read)
class _BSAResource:
    def __init__(self, archive, relative, size, offset, flags, version):
        self.archive, self.relative, self.size, self.offset, self.flags, self.version = archive, relative, size, offset, flags, version
        self.name, self._data = relative.rsplit("/", 1)[-1], None
    def __str__(self):
        return f"{self.archive}::{self.relative}"
    def read_bytes(self):
        if self._data is None:
            with self.archive.open("rb") as h:
                self._data = _archives._member(h, self.offset, self.size & 0x3fffffff, self.archive.stat().st_size,
                                               bool(self.flags & 4) ^ bool(self.size & 0x40000000), bsa=True,
                                               embedded=bool(self.flags & 0x100), version=self.version)
        return self._data
def _resource_path(relative):
    rel = relative.replace("\\", "/").casefold()
    if ":" in rel or rel.startswith("/") or any(p in ("", ".", "..") for p in rel.split("/")):
        raise ValueError("unsafe resource path")
    return rel
def _decode_bsa_name(raw):
    for enc in ("utf-8", "cp1252", "latin-1"):
        try:
            return raw.decode(enc, errors="strict")
        except UnicodeDecodeError:
            pass
    raise AssertionError("unreachable")
def _bsa_resources(path):
    size = path.stat().st_size
    with path.open("rb") as h:
        def exact(n):
            if n > size - h.tell() or len(d := h.read(n)) != n:
                raise ValueError(f"truncated or out-of-bounds BSA directory: {path}")
            return d
        magic, ver, offset, flags, folders, files, _fb, name_bytes, _t = struct.unpack("<4s8I", exact(36))
        if magic != b"BSA\0" or ver not in (104, 105) or flags & 3 != 3:
            raise ValueError(f"unsupported BSA header/names: {path}")
        h.seek(offset)
        counts = [struct.unpack_from("<I", exact(24 if ver == 105 else 16), 8)[0] for _ in range(folders)]
        if sum(counts) != files:
            raise ValueError("BSA folder/file counts disagree")
        entries = []
        for cnt in counts:
            folder = _decode_bsa_name(exact(exact(1)[0]).rstrip(b"\0"))
            for _ in range(cnt):
                _hash, length, pos = struct.unpack("<QII", exact(16))
                if pos + (length & 0x3fffffff) > size:
                    raise ValueError("BSA file entry exceeds archive")
                entries.append((folder, length, pos))
        raw_names, names, at = exact(name_bytes), [], 0
        for i in range(files):
            if (term := raw_names.find(b"\0", at)) <= at:
                raise ValueError(f"BSA filename {i} missing or empty: {path}")
            names.append(raw_names[at:term])
            at = term + 1
        resources = {}
        for name, (folder, length, pos) in zip(names, entries):
            rel = _resource_path((folder + "/" if folder else "") + _decode_bsa_name(name))
            if rel.startswith("strings/") and rel.rsplit(".", 1)[-1] in ("strings", "dlstrings", "ilstrings") or _TRANSLATION_FILE.match(rel):
                if rel in resources:
                    raise ValueError("duplicate BSA resource")
                resources[rel] = _BSAResource(path, rel, length, pos, flags, ver)
        return resources
def _decode_ini_bytes(data):
    for codec in ("utf-8-sig", "cp1252", "mbcs"):
        try:
            return data.decode(codec)
        except (UnicodeDecodeError, LookupError):
            pass
    raise UnicodeDecodeError("utf-8", data, 0, min(1, len(data)), "no supported INI text encoding")
def _lenient_main_ini(data):
    lines, section, seen = [], None, set()
    for line in _decode_ini_bytes(data).splitlines():
        s = line.strip()
        if not s or s.startswith((";", "#")):
            continue
        if s.startswith("[") and (close := s.find("]")) > 1 and s[1:close].strip():
            section = s[1:close].strip()
            lines.append("[" + section.casefold() + "]")
        elif section is not None and "=" in line:
            key, val = line.split("=", 1)
            if (name := key.strip()) and (ident := (section.casefold(), name.casefold())) not in seen:
                seen.add(ident)
                lines.append(name + "=" + val)
    return "\n".join(lines) + "\n"
def _runtime_settings(ctx):
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    main = ctx.profile_dir / "Skyrim.ini"
    if not main.is_file() and getattr(ctx, "ini", None):
        main = ctx.ini / "Skyrim.ini"
    paths = ([ctx.game / "Skyrim_Default.ini"] if not main.is_file() and getattr(ctx, "game", None) else []) + ([main] if main.is_file() else [])
    paths.extend((ctx.profile_dir / "SkyrimCustom.ini", ctx.profile_dir / "initweaks.ini"))
    inputs = {}
    for p in paths:
        if p.is_file():
            raw = p.read_bytes()
            inputs[str(p)] = sha256_bytes(raw)
            parser.read_string(_lenient_main_ini(raw))
    if (lang := parser.get("general", "sLanguage", fallback="ENGLISH").casefold()) != "english":
        raise ValueError("CHT fill requires runtime sLanguage=ENGLISH")
    arcs = [n.strip() for k in ("sResourceArchiveList", "sResourceArchiveList2") for n in parser.get("archive", k, fallback="").split(",") if n.strip()]
    return {"language": lang, "configured_archives": arcs, "ini_inputs": inputs, "ini_ignored": []}
def runtime_resources(ctx, enabled, order):
    settings = _runtime_settings(ctx)
    folders = ([(GAME_LABEL, ctx.game / "Data")] if ctx.game else []) + [(m, ctx.mo2 / "mods" / m) for m in enabled] + [("(overwrite)", ctx.mo2 / "overwrite")]
    archives, plugin_inis = {}, {}
    for owner, folder in folders:
        if folder.is_dir():
            for p in sorted(folder.iterdir()):
                if p.is_file() and p.suffix.casefold() == ".bsa":
                    archives[p.name.casefold()] = (owner, p)
                elif p.is_file() and p.suffix.casefold() == ".ini":
                    plugin_inis[p.name.casefold()] = p
    names = list(settings["configured_archives"])
    for plugin in order:
        stem = Path(plugin).stem.casefold()
        if ini := plugin_inis.get(stem + ".ini"):
            raw = ini.read_bytes()
            settings["ini_inputs"][str(ini)] = sha256_bytes(raw)
            parser = configparser.ConfigParser(interpolation=None, strict=False)
            try:
                parser.read_string(_decode_ini_bytes(raw))
                names.extend(n.strip() for sec in parser.sections() if sec.casefold() == "archive"
                             for k in ("sResourceArchiveList", "sResourceArchiveList2") for n in parser.get(sec, k, fallback="").split(",") if n.strip())
            except (configparser.Error, UnicodeDecodeError) as exc:
                settings["ini_ignored"].append({"path": str(ini), "reason": type(exc).__name__})
        names.extend((stem + ".bsa", stem + " - textures.bsa"))
    found, loaded, settings["loaded_archives"] = defaultdict(list), set(), []
    for name in names:
        if (key := name.casefold()) not in loaded and key in archives:
            loaded.add(key)
            owner, p = archives[key]
            settings["loaded_archives"].append({"mod": owner, "path": str(p)})
            for rel, res in _bsa_resources(p).items():
                found[rel].append((owner, res))
    for rel, chain in resource_providers(ctx.mo2, enabled, ctx.game).items():
        found[rel].extend(chain)
    return dict(found), settings
def resource_providers(mo2, enabled_lowest_first, game=None):
    found = defaultdict(list)
    folders = ([(GAME_LABEL, game / "Data")] if game else []) + [(n, mo2 / "mods" / n) for n in enabled_lowest_first] + ([("(overwrite)", mo2 / "overwrite")] if game is not None else [])
    for name, folder in folders:
        if not folder.is_dir():
            continue
        if (strings := _child(folder, "strings")) and strings.is_dir():
            for p in strings.rglob("*"):
                if p.is_file() and p.suffix.casefold() in (".strings", ".dlstrings", ".ilstrings"):
                    found[("strings/" + p.relative_to(strings).as_posix()).casefold()].append((name, p))
        if (interface := _child(folder, "interface")) and interface.is_dir():
            for p in interface.rglob("*.txt"):
                if _TRANSLATION_FILE.match(rel := ("interface/" + p.relative_to(interface).as_posix()).casefold()):
                    found[rel].append((name, p))
            if (tween := _child(interface, "tweenoptions")) and tween.is_dir():
                for p in tween.glob("*.json"):
                    found[("interface/tweenoptions/" + p.name).casefold()].append((name, p))
                if (sub := _child(tween, "categories")) and sub.is_dir():
                    for p in sub.glob("*.json"):
                        found[("interface/tweenoptions/categories/" + p.name).casefold()].append((name, p))
        if (scripts := _child(folder, "scripts")) and scripts.is_dir():
            for p in scripts.glob("*.pex"):
                if p.is_file() and pex_notification_literals_for(p.stem):
                    found[("scripts/" + p.name).casefold()].append((name, p))
        if (mcm := _child(folder, "mcm")) and mcm.is_dir() and (cfg := _child(mcm, "config")) and cfg.is_dir():
            for sub in cfg.iterdir():
                if sub.is_dir() and (target := _child(sub, "config.json")) and target.is_file():
                    found[f"mcm/config/{sub.name}/config.json".casefold()].append((name, target))
    return dict(found)
def active_plugins(profile):
    return [x for x in active_plugins_list(profile) if x]
class _ModRow:
    def __init__(self, name):
        self.name, self.surfaces, self.plugins, self.samples, self.problems = name, {}, [], [], []
    def count(self, surface, key):
        self.surfaces.setdefault(surface, {c: 0 for c in CLASSES} | {"unresolved": 0, "overridden": 0})[key] += 1
    def sample(self, plugin, formid, record, subrecord, text, source=None):
        if len(self.samples) < SAMPLE_LIMIT:
            self.samples.append({"plugin": plugin, "formid": formid, "record": record, "subrecord": subrecord, "text": text[:120], **({"strings": source} if source else {})})
    def totals(self):
        out = {c: 0 for c in CLASSES} | {"unresolved": 0, "overridden": 0}
        for row in self.surfaces.values():
            for k, v in row.items():
                out[k] += v
        return out
    def as_dict(self):
        t = self.totals()
        untrans = t["EN"] + t["CHS"]
        judged = t["CHT"] + untrans + t["JA"]
        return {"mod": self.name, "plugins": sorted(self.plugins), "untranslated": untrans, "japanese_source": t["JA"],
                "percent_cht": round(100.0 * t["CHT"] / judged, 2) if judged else None, "totals": t,
                "surfaces": self.surfaces, "samples": self.samples, "problems": self.problems}
def _decode_data(raw):
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return raw.decode("utf-16")
    if b"\0" in raw[:200]:
        return raw.decode("utf-16-le", "replace")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return decode_text(raw)
def _parse_translation_txt_data(data):
    return {ln.partition("\t")[0].strip().casefold(): ln.partition("\t")[2].rstrip("\r\n")
            for raw_ln in _decode_data(data).splitlines() if (ln := raw_ln.lstrip("\ufeff")).startswith("$")}
def parse_translation_txt(path):
    return _parse_translation_txt_data(path.read_bytes())
_MISSING_TRANSLATION_KEYS = {"quicklootie_english.txt": (("$qlie_SortRule_Enchanted", "Enchanted Items"),)}
def add_missing_translation_keys(data, name):
    if not (missing := _MISSING_TRANSLATION_KEYS.get(name.casefold(), ())) or not data.startswith(b"\xff\xfe"):
        return data
    text = data[2:].decode("utf-16-le")
    have = {ln.partition("\t")[0].strip().casefold() for ln in text.splitlines()}
    extra = "".join(f"{k}\t{v}\r\n" for k, v in missing if k.casefold() not in have)
    return data + (("" if not text or text.endswith("\n") else "\r\n") + extra).encode("utf-16-le") if extra else data
def _rewrite_translation_txt(data, fn, *, check_delims=False):
    if not data.startswith(b"\xff\xfe"):
        raise ValueError("Interface translation must have a UTF-16LE BOM")
    parts, changed, offset = [data[:2]], {}, 2
    for line in data[2:].decode("utf-16-le").splitlines(keepends=True):
        enc, content = line.encode("utf-16-le"), line.rstrip("\r\n")
        key, sep, val = content.partition("\t")
        k_cf = key.strip().casefold()
        rep = fn(k_cf, val) if key.startswith("$") and sep else None
        if rep is None or rep == val:
            parts.append(data[offset:offset + len(enc)])
        else:
            if check_delims and any(c in rep for c in ("\r", "\n", "\t", "\0")):
                raise ValueError("Interface replacement contains a line/column delimiter")
            pfx, sfx = len((key + sep).encode("utf-16-le")), len(content.encode("utf-16-le"))
            parts.extend((data[offset:offset + pfx], rep.encode("utf-16-le"), data[offset + sfx:offset + len(enc)]))
            changed[k_cf] = rep
        offset += len(enc)
    return b"".join(parts), changed
def fill_translation_txt(data, dictionary):
    return _rewrite_translation_txt(data, lambda _k, v: _translation_for(v, dictionary) if dictionary else None, check_delims=True)
_MCM_TEXT_KEYS = frozenset({"text", "help", "pagedisplayname", "displayname", "label", "title", "description", "tooltip"})
def mcm_display_strings(node, parent_key=""):
    if isinstance(node, dict):
        for k, v in node.items():
            low = str(k).casefold()
            if isinstance(v, str) and low in _MCM_TEXT_KEYS:
                yield v
            elif low == "options" and isinstance(v, list):
                yield from (it for it in v if isinstance(it, str))
            else:
                yield from mcm_display_strings(v, low)
    elif isinstance(node, list):
        for it in node:
            yield from mcm_display_strings(it, parent_key)
_TWEEN_MENU_NAME = re.compile(r'("(?:menuName|top|left|right|bottom)"\s*:\s*)"((?:[^"\\]|\\.)*)"')
PEX_NOTIFICATIONS = {
    "pdgaxp_playerscript": ("PDGAXP Initialised!",), "sheson_dyndolod_quest": ("DynDOLOD successfully initialized",), "sheson_dyndolod_master": ("DynDOLOD successfully initialized",),
    "completionist_mcmscript": ("Completionist: Entry Complete - ", "Completionist: Entry Complete - Stone of Barenziah!", " Collectable Items!", " Has Collectable Items!", " Has ", "Loose Items", "Collectables", "Items On NPC's", "Items In Containers", "Completionist: Updated To Version: ", "Completionist: Update Failed", "Completionist: Start Up Tasks Complete", "Completionist: Running Updates...", "Completionist: Version: ", " - Ready To Use", " - Word 1 (", " - Word 2 (", ") - Learnt!", "Completionist: "),
    "completionist_updatescript": ("=== Completionist ===\nVersion 5.0.0.0 has undergone extensive changes to the patch framework\nPlease start a new game or alternatively make a manual save, exit the game and clean your save file with 'Resaver' to ensure the mod still works correctly.",),
    "ak69_tif__": ("Shale pulls you into a bear hug.", "This may need a unique key.", "Katana hugs you briefly but firmly.", "Megara gives you a tight, cheerful hug."),
    "ak69katanacheckrelationshipscript": ("Cautious: -5 | Civil: 0 | Friendly: 2 | Warm: 5 | Current: ",),
    "arniel_meetthere": ("Arniel will try to travel alone to the destination",), "cow_arnielmeetthere1": ("Arniel is waiting for you at the location",),
    "cow_arniel_meetthere2": ("Arniel is waiting for you at the location",), "cow_arnielstuckforreal": ("Arniel is waiting for you at the location",),
    "azuritepresets": ("No Seasons.", "Seasonal.", "The air humidifies.", "The climate normalizes.", "Your world views have been cleared."),
    "azuriteseasons": ("Evening Star: Beginning of Winter",), "convertspellstotomes": ("Spell not found in list", "Spell not found in right hand"),
    "ilqe_wine": ("The wine hasn't been poisoned", "There's no point in poisoning the wine anymore", "You can't do this while being observed", "The wine has already been poisoned", "The wine has been poisoned"),
    "ktn_weaponattunementscript": ("Weapon Attunement - Active", "Weapon Attunement - Inactive"), "leap_script": ("Nice jump!",), "mag_bloodclawsarmor_script": ("Spell cast!",),
    "quicklootiemaintenance": ("QuickLoot IE: Running updates...", "QuickLoot IE: Updated to version ", "Migrating control presets"),
    "refreshquestlogscript": ("Quest journal refresh finished", "Starting quest journal refresh"), "evgsr05leverpulldoor - orig": ("The lever cannot be pulled while submerged.",),
    "evgsr05luckyasfeasteregg": ("Failsafe: Player might be stuck between doors. Teleporting..",), "evgsr05watertimer": ("The button cannot be used right now.",),
    "evgsr06pelresurfacetrigsc1": ("Peletius has resurfaced..", "Peletius has been underwater for 20 seconds.."),
    "evgsr08cubeleverss": ("The lever handle broke!", "You replace the lever handle.", "The lever cannot be used without a new handle."),
    "evgsr08foundcrilnote": ("Tilael may want to see this..",), "evgsr09raisewater2": ("The button does nothing now.",),
    "fec_mcm": ("[FEC] MCM settings saved!", "[FEC] MCM settings reset!", "[FEC] Loaded NPC reset started", "[FEC] : ", " loaded NPCs reset; ", " had effects", " was successfully reset!", " has no effects applied", "No NPC reference selected!"),
    "fskr_teachshoutsscript": ("Falskaar's shout learned.", "Falskaar's shout Unlocked.", "Shout cooldown reset."),
    "fskr_tif__": ("Player is being confronted!", "Player is resisting arrest!", "Bounty paid!", "Sent to jail."),
    "hidequestitemsquestscript": ("Hide quest items cancelled: busy",), "j3xcrossbowautoschematicsscript": ("You have learned how to craft a new item!",),
    "randomquestmcmscript": ("You have disabled all location-independent quests. This may cause unimmersive dialog in certain locations if no enabled quests are available for that location.",),
    "tsr_ashantiunconscious": ("Ashanti is unconscious.",), "tsr_geldiscoastunconscious": ("Geldis is unconscious.",),
    "tsr_doormeltmessagescript": ("The hinges and lock have melted due to the heat. Find another way out!",),
    "vv02_tif__": ("Taliesin gave you Berwhale", "You gave back Berwhale", "Taliesin took back Berwhale", "Summon Taliesin added", "You and Taliesin are official.", "You and Taliesin agreed to remain friends", "Taliesin feels safe with you.", "Taliesin feels closer with you.", "Taliesin looks a little uncomfortable.", "Taliesin picked up Skjor's Dagger", "Taliesin is annoyed", "Taliesin gives you a flute"),
    "vv_tallysummonspellscript": ("Summon Taliesin added",), "ahzmainquest": ("Uninstalling moreHUD",),
    "ssgwanebarramaintancescript": ("Nebarra: Added To AFT Blacklist Faction", "Nebarra: Added To AI Overhaul Blacklist Faction"),
    "mus3bphysicsmanager": ("Apply Actor SMP Physics List done", "CBBE 3BA Physics Manager : Json load failed", "CBBE 3BA Physics Manager : Json Save failed"),
    "apheadchoppingscriptextension": ("dependence broken.",),
    "mus3baddonmcm": (" 3BA CBPC Mode", " 3BA SMP Mode", " is female", "Cannot use unless ", "Cannot use unless the Player's female", "Cleaning SMP Actor List done", "Cleaning SMP Actor List...", "Player 3BA CBPC Mode", "Player 3BA SMP Mode"),
}
_PEX_MAGIC = bytes((0xFA, 0x57, 0xC0, 0xDE))
_PEX_OP_ARGS = {0: 0, 1: 3, 2: 3, 3: 3, 4: 3, 5: 3, 6: 3, 7: 3, 8: 3, 9: 3, 10: 2, 11: 2, 12: 2, 13: 2, 14: 2, 15: 3,
                16: 3, 17: 3, 18: 3, 19: 3, 20: 1, 21: 2, 22: 2, 26: 1, 27: 3, 28: 3, 29: 3, 30: 2, 31: 2, 32: 3,
                33: 3, 34: 4, 35: 4, 36: 3, 37: 1, 38: 3, 39: 3, 40: 5, 41: 5, 42: 3, 43: 3, 44: 1, 45: 3, 46: 1, 47: 5}
_PEX_VARIADIC = {23: 3, 24: 2, 25: 3}
_PEX_NOTIFY_CALLS = frozenset({("debug", "notification"), ("debug", "messagebox")})
def pex_notification_literals_for(script):
    key = script.casefold()
    return PEX_NOTIFICATIONS.get(key, ()) + tuple(lit for pfx, lits in PEX_NOTIFICATIONS.items() if pfx.endswith("__") and key.startswith(pfx) for lit in lits)
def _pex_string_table(data):
    if data[:4] != _PEX_MAGIC:
        raise ValueError("not a Skyrim .pex")
    pos = 16
    for _ in range(3):
        pos += 2 + struct.unpack_from(">H", data, pos)[0]
    count, start, pos, strings = struct.unpack_from(">H", data, pos)[0], pos, pos + 2, []
    for _ in range(count):
        n = struct.unpack_from(">H", data, pos)[0]
        strings.append(data[pos + 2:pos + 2 + n])
        pos += 2 + n
    if pos > len(data):
        raise ValueError("truncated .pex string table")
    return start, strings, pos
def _pex_parse(data):
    _, strings, pos = _pex_string_table(data)
    def text(idx):
        return strings[idx].decode("utf-8", "replace")
    def u(fmt):
        nonlocal pos
        val = struct.unpack_from(fmt, data, pos)
        pos += struct.calcsize(fmt)
        return val[0] if len(val) == 1 else val
    def value():
        k = u(">B")
        if k not in (0, 1, 2, 3, 4, 5):
            raise ValueError("bad .pex value type")
        return (k, None) if k == 0 else (k, u(">H" if k in (1, 2) else (">i" if k in (3, 4) else ">B")))
    if u(">B"):
        pos += 8
        for _ in range(u(">H")):
            pos += 7
            lines = u(">H")
            pos += 2 * lines
    flags_cnt = u(">H")
    pos += 3 * flags_cnt
    found, variables = [], []
    def function(name):
        nonlocal pos
        u(">HHIB")
        for _ in range(2):
            cnt = u(">H")
            pos += 4 * cnt
        calls, lits, instrs = [], [], []
        for _ in range(u(">H")):
            op = u(">B")
            if op in _PEX_VARIADIC:
                args = [value() for _ in range(_PEX_VARIADIC[op])]
                args += [value() for _ in range(value()[1])]
                calls.append((op, [text(a[1]) for a in args if a[0] == 1]))
            elif op in _PEX_OP_ARGS:
                args = [value() for _ in range(_PEX_OP_ARGS[op])]
            else:
                raise ValueError("unknown .pex opcode")
            lits.extend(text(a[1]) for a in args if a[0] == 2)
            instrs.append((op, [(a[0], text(a[1])) if a[0] in (1, 2) else a for a in args]))
        found.append((name, calls, lits, instrs))
    for _ in range(u(">H")):
        u(">HIHHIH")
        for _ in range(u(">H")):
            vn, _, _ = u(">HHI")
            init = value()
            if init[0] == 2:
                variables.append((text(vn), text(init[1])))
        for _ in range(u(">H")):
            u(">HHHI")
            fl = u(">B")
            if fl & 4:
                u(">H")
            else:
                if fl & 1:
                    function("(get)")
                if fl & 2:
                    function("(set)")
        for _ in range(u(">H")):
            u(">H")
            for _ in range(u(">H")):
                function(text(u(">H")))
    if pos != len(data):
        raise ValueError("trailing bytes after .pex objects")
    return found, variables
def _pex_literal_parts(instrs, index, name, depth=0):
    if depth <= 8:
        mut = (1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 15, 16, 17, 18, 19, 30, 31, 36)
        for i in range(index - 1, -1, -1):
            op, args = instrs[i]
            if op in (13, 14, 27) and args and args[0] == (1, name):
                return [x for a in args[1:] for x in ([a[1]] if a[0] == 2 else (_pex_literal_parts(instrs, i, a[1], depth + 1) if a[0] == 1 else []))]
            if (op in (23, 25, 28, 32, 38) and len(args) > 2 and args[2] == (1, name)) or (op in mut and args and args[0] == (1, name)):
                return []
    return []
def pex_notification_literals(data):
    return [(name, call[1], [x for a in args[3:4] for x in ([a[1]] if a[0] == 2 else (_pex_literal_parts(instrs, idx, a[1]) if a[0] == 1 else []))])
            for name, _c, _l, instrs in _pex_parse(data)[0] for idx, (op, args) in enumerate(instrs)
            if op == 25 and len(args) >= 3 and args[0][0] == 1 and args[1][0] == 1 and (call := (args[0][1].casefold(), args[1][1].casefold())) in _PEX_NOTIFY_CALLS]
def fill_pex_notifications(data, script, dictionary):
    wanted, (start, strings, end) = pex_notification_literals_for(script), _pex_string_table(data)
    changed, out = {}, []
    for raw in strings:
        try:
            txt = raw.decode("utf-8")
        except UnicodeDecodeError:
            out.append(raw)
            continue
        target = None
        if txt in wanted and (val := dictionary.get(txt) or dictionary.get(core := txt.strip())) and val not in (txt, txt.strip()):
            core = txt.strip()
            target = (txt[:len(txt) - len(txt.lstrip())] + val + txt[len(txt.rstrip()):]) if val.strip() == val else val
        if target is None or len(enc := target.encode("utf-8")) > 0xFFFF:
            out.append(raw)
        else:
            changed[txt] = target
            out.append(enc)
    return (data[:start] + struct.pack(">H", len(out)) + b"".join(struct.pack(">H", len(x)) + x for x in out) + data[end:], changed) if changed else (data, {})
def fill_tween_json(data, dictionary):
    text, bom, changed = data.decode("utf-8-sig"), (b"\xef\xbb\xbf" if data.startswith(b"\xef\xbb\xbf") else b""), {}
    def swap(m):
        src = json.loads('"' + m.group(2) + '"')
        if classify_source(src) not in ("EN", "CHS") or (target := _translation_for(src, dictionary)) is None or target == src:
            return m.group(0)
        changed[src] = target
        return m.group(1) + json.dumps(target, ensure_ascii=False)
    return bom + _TWEEN_MENU_NAME.sub(swap, text).encode("utf-8"), changed
CE_TRANSLATION_INI = "SKSE/Plugins/CompareEquipmentNG_translation.ini"
CE_TRANSLATIONS = {"quickloot ie hint text": "比較", "buttoncomparetext": "比較", "comparingto": "比較對象", "damagelabeltext": "傷害:",
    "critlabeltext": "暴擊:", "nonetext": "無", "armortypelabeltext": "護甲類型:", "heavyarmor": "重甲", "lightarmor": "輕甲",
    "clotharmor": "布衣", "armorratinglabeltext": "護甲值:", "goldlabeltext": "金幣價值:", "effectslabeltext": "效果:",
    "equippedto": "裝備於", "slotslabeltext": "部位:", "lefthand": "左手", "righthand": "右手", "bothhands": "雙手",
    "speedlabeltext": "速度:", "reachlabeltext": "攻擊距離:", "staggerlabeltext": "硬直:", "keytext": "圖例:", "settingsreloaded": "CompareEquipmentNG：設定已重新載入",}
_CE_VALUE = re.compile(r"((?:<[^>]*>)*)([^<]*)((?:</[^>]*>)*)")
def fill_compare_translation_ini(data):
    bom, text, changed, out = (b"\xef\xbb\xbf" if data.startswith(b"\xef\xbb\xbf") else b""), data.decode("utf-8-sig"), {}, []
    for line in text.splitlines(keepends=True):
        body = line.rstrip("\r\n")
        key, sep, val = body.partition("=")
        low = key.strip().casefold()
        m = _CE_VALUE.fullmatch(val.strip()) if sep and not body.lstrip().startswith("#") and low in CE_TRANSLATIONS else None
        if m is None or classify_source(m.group(2)) != "EN":
            out.append(line)
        else:
            changed[low] = nv = m.group(1) + CE_TRANSLATIONS[low] + m.group(3)
            out.append(f"{key}={val[:len(val) - len(val.lstrip())]}{nv}{line[len(body):]}")
    return bom + "".join(out).encode("utf-8"), changed
def localize_compare_equipment_ini(mo2, backup_dir=None):
    path = Path(mo2) / "overwrite" / CE_TRANSLATION_INI
    if not path.is_file() or path.is_symlink():
        return 0
    raw = path.read_bytes()
    try:
        data, changed = fill_compare_translation_ini(raw)
    except UnicodeError:
        return 0
    if not changed:
        return 0
    if backup_dir is not None and not (bak := Path(backup_dir) / (path.name + ".orig")).exists():
        bak.parent.mkdir(parents=True, exist_ok=True)
        bak.write_bytes(raw)
    atomic_replace_bytes(path, data)
    return len(changed)
def fill_mcm_config(data, dictionary):
    bom, raw = (b"\xef\xbb\xbf" if data.startswith(b"\xef\xbb\xbf") else b""), data.decode("utf-8-sig")
    doc, changes = json.loads(raw), {}
    def val(txt):
        if txt.startswith("$") or not dictionary or (tr_txt := _translation_for(txt, dictionary)) is None:
            return txt
        if not isinstance(tr_txt, str):
            raise ValueError("MCM translation is not a string")
        changes[txt] = tr_txt
        return tr_txt
    def visit(node):
        if isinstance(node, dict):
            for k, it in node.items():
                low = str(k).casefold()
                if isinstance(it, str) and low in _MCM_TEXT_KEYS:
                    node[k] = val(it)
                elif low == "options" and isinstance(it, list):
                    node[k] = [val(x) if isinstance(x, str) else x for x in it]
                else:
                    visit(it)
        elif isinstance(node, list):
            for it in node:
                visit(it)
    visit(doc)
    return (bom + (json.dumps(doc, ensure_ascii=False, indent=2) + ("\n" if raw.endswith("\n") else "")).encode("utf-8"), changes) if changes else (data, {})
FILL_MOD, FILL_NAME, _PLACEHOLDER = "ModOps - CHT Fill", "ModOps - CHT Fill.esp", _TAG
CONFLICT_PATCH_MOD = "ModOps - Conflict Patch"
_CONFLICT_PATCH_NAME = re.compile(r"modops - conflict patch( \d+)?\.esp", re.IGNORECASE)
def _is_generated_fill(plugin):
    stem, name = Path(FILL_NAME).stem.casefold(), plugin["name"].casefold()
    return plugin["mod"] == FILL_MOD and (name == FILL_NAME.casefold() or (name.startswith(stem + " - ") and name.endswith(".esp")))
def _is_conflict_patch(plugin):
    return plugin["mod"] == CONFLICT_PATCH_MOD and _CONFLICT_PATCH_NAME.fullmatch(plugin["name"]) is not None
def conflict_patch_skip(plugins):
    last = {k: _is_conflict_patch(p) for p in plugins if not _is_generated_fill(p) for k in p["record"]["records"]}
    return {k for k, patch in last.items() if patch}
def conflict_patch_digest(records):
    return sha256_bytes("\n".join(f"{o}:{i:06X}" for o, i in sorted(records)).encode("utf-8"))
def conflict_patch_inputs(visible, active):
    parts, records = [], set()
    for name in active:
        if (it := visible.get(name.casefold())) and it.get("provider") == CONFLICT_PATCH_MOD and _CONFLICT_PATCH_NAME.fullmatch(it["name"]):
            parts.append([it["name"], hash_file(p := Path(it["path"]))])
            records |= read_plugin_text(p)["records"]
    return {"plugins": parts, "records": len(records), "skip_sha256": conflict_patch_digest(records)}
def _fill_source_prefix_matches(fill, source):
    if not (isinstance(fill, dict) and isinstance(source, dict) and all(k in source for k in ("name", "mod", "record")) and _is_generated_fill(fill) and not _is_generated_fill(source)):
        return False
    masters, own = fill["record"].get("masters", ()), source["record"].get("masters", ())
    idx, name = len(own), fill["name"].casefold()
    return (idx < len(masters) and tuple(n.casefold() for n in masters[:idx]) == tuple(n.casefold() for n in own)
            and masters[idx].casefold() == source["name"].casefold()
            and name in (FILL_NAME.casefold(), f"{Path(FILL_NAME).stem} - {Path(source['name']).stem}{Path(FILL_NAME).suffix}".casefold()))
def _original_fill_sources(parsed, final):
    original = {k: pos for pos, p in enumerate(parsed) if not _is_generated_fill(p) for k in p["record"]["records"]}
    fill_sources, sources = {}, {}
    for key, pos in final.items():
        if not _is_generated_fill(fill := parsed[pos]):
            continue
        if pos not in fill_sources:
            cands = sorted((len(s["record"]["masters"]), sp) for sp, s in enumerate(parsed)
                           if _fill_source_prefix_matches(fill, s) and any(original.get(k) == sp for k in fill["record"]["records"]))
            fill_sources[pos] = cands[0][1] if cands and (len(cands) == 1 or cands[0][0] != cands[1][0]) else None
        spos, opos = fill_sources[pos], original.get(key)
        if spos is not None and opos is not None:
            if opos == spos or parsed[opos]["name"].casefold() in {n.casefold() for n in fill["record"]["masters"][len(parsed[spos]["record"]["masters"]) + 1:]}:
                sources[key] = opos
    return sources
def _placeholders(text):
    return sorted(_PLACEHOLDER.findall(text))
class _Strings:
    def __init__(self, providers):
        self.providers, self.cache = providers, {}
    def _file(self, plugin, kind, mod):
        chain = self.providers.get(f"strings/{Path(plugin).stem}_english.{kind}".casefold(), ())
        return (chain[-1] if chain else None) if mod is None else next(((o, p) for o, p in reversed(chain) if o == mod), None)
    def table(self, plugin, kind, mod=None):
        key = (plugin.casefold(), kind, mod)
        if key not in self.cache:
            hit = self._file(plugin, kind, mod)
            try:
                self.cache[key] = (parse_strings(hit[1].read_bytes(), kind), hit[1].name) if hit else None
            except (OSError, ValueError, struct.error):
                self.cache[key] = None
        return self.cache[key]
    def lookup(self, plugin, sid, kind, mod=None):
        tbl = self.table(plugin, kind, mod)
        return (tbl[0][sid], tbl[1]) if tbl and sid in tbl[0] else (None, None)
class Scan:
    pass
def _catalogue_generated(ctx):
    try:
        from modops import _generated_mods
        return _generated_mods(ctx)
    except (AttributeError, ImportError, OSError, TypeError):
        return []
def _implicit_plugins(ctx):
    try:
        from modops import implicit_game_plugins
        return implicit_game_plugins(ctx)
    except (AttributeError, OSError, TypeError):
        from modops_conflicts import BASE_PLUGINS
        return BASE_PLUGINS
def _init_scan(ctx, extra=(), extra_resources=()):
    from modops import BASE_MASTERS
    from modops_conflicts import ordered_mods, plugin_paths
    sc = Scan()
    sc.ctx, sc.game, sc.enabled, sc.cache = ctx, getattr(ctx, "game", None), ordered_mods(ctx.profile_dir), {}
    sc.priority = {m: i for i, m in enumerate(sc.enabled)}
    sc.visible = plugin_paths(ctx.mo2, ctx.game, sc.enabled) | {n.casefold(): {"name": n, "path": Path(p), "provider": FILL_MOD} for n, p in extra}
    order, seen = [], set()
    for name in [*BASE_MASTERS, *active_plugins(ctx.profile_dir), *(n for n, _ in extra)]:
        if name.casefold() not in seen:
            seen.add(name.casefold())
            order.append(name)
    order = effective_load_order(order, sc.visible, implicit=_implicit_plugins(ctx))
    sc.providers, sc.runtime = runtime_resources(ctx, sc.enabled, [n for n in order if n.casefold() in sc.visible])
    for rel, path in extra_resources:
        sc.providers.setdefault(_resource_path(rel), []).append((FILL_MOD, Path(path)))
    return sc, order
def scan_profile(ctx, extra=(), extra_resources=(), *, validated_targets=None):
    from modops import BASE_MASTERS
    started = time.monotonic()
    sc, order = _init_scan(ctx, extra, extra_resources)
    sc.winners = {rel: ch[-1] for rel, ch in sc.providers.items()}
    sc.strings = _Strings(sc.providers)
    validated_targets, rows, sc.parsed, missing = validated_targets or {}, {}, [], []
    def row(mod):
        return rows.setdefault(mod, _ModRow(mod))
    for name in order:
        if (info := sc.visible.get(name.casefold())) is None:
            if name not in BASE_MASTERS:
                missing.append(name)
            continue
        mod, rec = info["provider"] or GAME_LABEL, read_plugin_text(info["path"])
        row(mod).plugins.append(info["name"])
        row(mod).problems.extend(f"{info['name']}: {e}" for e in rec["errors"][:5])
        sc.parsed.append({"name": info["name"], "mod": mod, "path": info["path"], "record": rec})
    final = {k: pos for pos, p in enumerate(sc.parsed) for k in p["record"]["records"]}
    sc.record_winners = {k: sc.parsed[pos]["path"] for k, pos in final.items()}
    sc.fill_source_positions = _original_fill_sources(sc.parsed, final)
    sc.original_winners = {k: pos for pos, p in enumerate(sc.parsed) if not _is_generated_fill(p) for k in p["record"]["records"]}
    sc.fill_record_winners = {k: sc.parsed[pos]["path"] for k, pos in sc.original_winners.items()}
    sc.patch_skip = conflict_patch_skip(sc.parsed)
    sc.refill_gaps, sc.gaps, sc.japanese_gaps = [], [], []
    sc.plugin_classes, sc.plugin_nonprose, sc.occurrences = defaultdict(lambda: defaultdict(int)), defaultdict(list), defaultdict(list)
    ja_plugins = japanese_plugins(sc.parsed)
    def source_gap(plugin, pos, origin, oid, rtype, sub, n, val, txt, cls, sfile):
        pn = plugin["name"]
        return {"mod": plugin["mod"], "surface": "plugin_text", "plugin": pn, "formid": f"{origin}:{oid:06X}", "record": rtype, "subrecord": sub,
                "n": n, "text": txt, "class": cls, "strings": sfile, "parsed": pos, "origin": origin, "object_id": oid,
                "string_id": val if isinstance(val, int) else None,
                "strings_path": f"strings/{Path(pn).stem}_english.{strings_kind(rtype, sub)}".casefold() if isinstance(val, int) else None}
    def add_surf_gap(t_row, mod, surface, rel, formid, rec_t, sub_t, txt, cls):
        t_row.count(surface, cls)
        if cls in ("EN", "CHS", "JA"):
            t_row.sample(rel, formid, rec_t, sub_t, txt)
            (sc.japanese_gaps if cls == "JA" else sc.gaps).append({"mod": mod, "surface": surface, "plugin": rel, "formid": formid, "record": rec_t, "subrecord": sub_t, "n": 0, "text": txt, "class": cls, "strings": None})
    for pos, plugin in enumerate(sc.parsed):
        p_row, pname, is_fill = row(plugin["mod"]), plugin["name"], _is_generated_fill(plugin)
        for origin, oid, rtype, sub, n, val in plugin["record"]["texts"]:
            rkey, key, spos, sfile = (origin, oid), (origin, oid, sub, n), sc.fill_source_positions.get((origin, oid)), None
            if isinstance(val, int):
                raw, sfile = sc.strings.lookup(pname, val, strings_kind(rtype, sub))
                if raw is None:
                    if final[rkey] == pos:
                        p_row.count("plugin_text", "unresolved")
                    continue
            else:
                raw = val
            txt = decode_text(raw)
            pair = validated_targets.get("plugin_text", {}).get(key)
            if isinstance(val, int):
                pair = validated_targets.get("localized_strings", {}).get((f"strings/{Path(pname).stem}_english.{strings_kind(rtype, sub)}".casefold(), val), pair)
            cls = scan_class(txt, pair, japanese_plugin=(pname.casefold() in ja_plugins or str(origin).casefold() in ja_plugins) and not is_fill)
            if cls in ("EN", "ID", "CHT") and not is_fill:
                sc.occurrences[key].append((cls, txt))
            if final[rkey] != pos:
                if cls in ("EN", "CHS", "JA") and (spos == pos or (_is_generated_fill(sc.parsed[final[rkey]]) and sc.original_winners.get(rkey) == pos)):
                    sc.refill_gaps.append(source_gap(plugin, pos, origin, oid, rtype, sub, n, val, txt, cls, sfile))
                p_row.count("plugin_text", "overridden")
                continue
            if is_fill and spos is None:
                p_row.count("plugin_text", "unresolved" if cls in ("EN", "CHS", "JA") else cls)
                if cls in ("EN", "CHS", "JA") and not p_row.problems:
                    p_row.problems.append(f"{pname}: generated override has no verified active source")
                continue
            src_p, src_pos = (sc.parsed[spos], spos) if is_fill else (plugin, pos)
            cur_gap, cur_row = source_gap(src_p, src_pos, origin, oid, rtype, sub, n, val, txt, cls, sfile), row(src_p["mod"])
            cur_row.count("plugin_text", cls)
            sc.plugin_classes[cur_gap["plugin"].casefold()][cls] += 1
            if cls in ("ID", "OTHER"):
                sc.plugin_nonprose[cur_gap["plugin"].casefold()].append({"plugin": cur_gap["plugin"], "formid": cur_gap["formid"], "record": rtype, "subrecord": sub, "class": cls, "text": txt})
            elif cls in ("EN", "CHS", "JA"):
                cur_row.sample(cur_gap["plugin"], cur_gap["formid"], rtype, sub, txt, sfile)
                (sc.japanese_gaps if cls == "JA" else sc.gaps).append(cur_gap)
    translations, mcm = [], []
    for rel, (mod, path) in sorted(sc.winners.items()):
        if mod == FILL_MOD and (mod := next((n for n, _ in reversed(sc.providers.get(rel, ())) if n != FILL_MOD), None)) is None:
            continue
        if (m := _TRANSLATION_FILE.match(rel)) and m.group(2) == "english":
            zh = sc.winners.get(rel[:-len("english.txt")] + "chinese.txt")
            entry = {"file": rel, "english_provider": mod, "chinese_provider": zh[0] if zh else None, "keys": 0, "missing_in_chinese": 0 if zh else None, "missing_samples": [], "problems": []}
            try:
                en_m, zh_m = parse_translation_txt(path), (parse_translation_txt(zh[1]) if zh else None)
            except (OSError, ValueError) as exc:
                entry["problems"].append(f"{type(exc).__name__}: {exc}")
                row(mod).problems.append(f"{rel}: {exc}")
                translations.append(entry)
                continue
            entry["keys"], t_row = len(en_m), row(mod)
            for k, v in en_m.items():
                if zh_m is not None and k not in zh_m:
                    entry["missing_in_chinese"] += 1
                    if len(entry["missing_samples"]) < 10:
                        entry["missing_samples"].append(k)
                add_surf_gap(t_row, mod, "translation_txt", rel, k, "txt", "value", v, scan_class(v, validated_targets.get("translation_txt", {}).get((rel, k))))
            entry["same_keys_in_chinese"] = zh_m is not None and set(zh_m) == set(en_m)
            translations.append(entry)
        elif rel.startswith("mcm/config/"):
            entry = {"file": rel, "provider": mod, "strings": 0, "cjk": 0, "keyed": 0}
            try:
                doc = json.loads(_decode_data(Path(path).read_bytes()))
            except (OSError, ValueError) as exc:
                entry["problems"] = [f"{type(exc).__name__}: {exc}"]
                row(mod).problems.append(f"{rel}: {exc}")
                mcm.append(entry)
                continue
            t_row = row(mod)
            for ordinal, txt in enumerate(mcm_display_strings(doc)):
                if txt.strip():
                    entry["strings"] += 1
                    if txt.startswith("$"):
                        entry["keyed"] += 1
                    else:
                        cls = scan_class(txt, validated_targets.get("mcm_config", {}).get((rel, ordinal)))
                        entry["cjk"] += cls in ("CHT", "CHS")
                        add_surf_gap(t_row, mod, "mcm_config", rel, "-", "json", "display text", txt, cls)
            mcm.append(entry)
    mods = sorted((r.as_dict() for r in rows.values()), key=lambda x: (-x["untranslated"], x["mod"].casefold()))
    counted = CLASSES + ("unresolved", "overridden")
    overall = {c: sum(m["totals"][c] for m in mods) for c in counted}
    judged = overall["CHT"] + overall["EN"] + overall["CHS"] + overall["JA"]
    surfaces = {}
    for m in mods:
        for sn, cnts in m["surfaces"].items():
            into = surfaces.setdefault(sn, {c: 0 for c in counted})
            for k, v in cnts.items():
                into[k] += v
    for cnts in surfaces.values():
        cnts["percent_cht"] = round(100.0 * cnts["CHT"] / j, 2) if (j := cnts["CHT"] + cnts["EN"] + cnts["CHS"] + cnts["JA"]) else None
    sc.report = {"schema": SCHEMA, "profile": ctx.profile, "plugins_scanned": len(sc.parsed), "active_plugins_not_found": missing,
                 "overall": {**overall, "untranslated": overall["EN"] + overall["CHS"], "japanese_source": overall["JA"],
                             "identifier_skipped": overall["ID"], "percent_cht": round(100.0 * overall["CHT"] / judged, 2) if judged else None},
                 "surfaces": surfaces, "mods": mods, "translation_files": translations, "mcm_configs": mcm,
                 "japanese_source": japanese_report(sc), "seconds": round(time.monotonic() - started, 1)}
    return sc
def installed_language_options(ctx, mod):
    rec = read_json_or(Path(ctx.mo2) / "mods" / mod / ".modops-install.json", encoding="utf-8") if getattr(ctx, "mo2", None) else None
    return [str(o) for o in rec.get("fomod", ()) if re.search(r"(?i)language|lang ", str(o))] if isinstance(rec, dict) else []
def japanese_report(sc, *, samples=5):
    mods = {}
    for g in sc.japanese_gaps:
        r = mods.setdefault(g["mod"], {"count": 0, "plugins": defaultdict(int), "surfaces": defaultdict(int), "samples": []})
        r["count"] += 1
        r["plugins"][g["plugin"]] += 1
        r["surfaces"][g["surface"]] += 1
        if len(r["samples"]) < samples:
            r["samples"].append({k: g.get(k) for k in ("plugin", "formid", "record", "subrecord", "text")})
    for mod, r in mods.items():
        r.update(plugins=dict(sorted(r["plugins"].items())), surfaces=dict(sorted(r["surfaces"].items())),
                 installed_language_options=installed_language_options(sc.ctx, mod), classification="japanese_source")
    return {"count": len(sc.japanese_gaps), "mods": dict(sorted(mods.items(), key=lambda kv: (-kv[1]["count"], kv[0].casefold())))}
def build_report(ctx):
    return scan_profile(ctx).report
def _nontext_records(path, own_origin):
    tf = {**_SUBS, **{k: frozenset((b"FULL", b"DESC")) for k in (b"ENCH", b"AVIF", b"LSCR", b"RACE", b"CLAS")}}
    def walk(mm, size):
        hdr = read_tes4(mm, size)
        origins = [*_origins(hdr["masters"], path)[:-1], own_origin]
        res = {}
        for pos, kind, flags, fid, end, _d in iter_records(mm, size, hdr["start"]):
            if not fid:
                continue
            if (fid >> 24) >= len(origins) or (key := (origins[fid >> 24], fid & 0xFFFFFF)) in res:
                raise ValueError(f"unresolved or duplicate FormID {fid:08X} at {pos}")
            dg = hashlib.sha256(kind + struct.pack("<I", flags & ~0x40000))
            try:
                for tag, payload in iter_subrecords(_record_body(mm, pos, end, flags)):
                    if tag not in tf.get(kind, ()):
                        dg.update(tag + struct.pack("<I", len(payload)) + payload)
            except (ValueError, struct.error, zlib.error) as exc:
                raise _record_error(path, kind, fid, pos, exc) from exc
            res[key] = dg.digest()
        return res
    return _open_plugin(path, walk)
def translation_fit(base_plugin_path, translated_plugin_path):
    bp, tp = Path(base_plugin_path), Path(translated_plugin_path)
    if any(re.fullmatch(r"(?:dyndolod|occlusion)\.(?:esp|esm|esl)", p.name.casefold()) for p in (bp, tp)):
        return {"fit": "STALE", "reasons": ["GENERATED_PLUGIN: load-order-generated plugin"], "counts": {}}
    base, other = plugin_index(bp), plugin_index(tp)
    if errors := [f"base: {e}" for e in base["errors"][:3]] + [f"translation: {e}" for e in other["errors"][:3]]:
        return {"fit": "UNKNOWN", "reasons": errors, "counts": {}}
    reasons, counts = [], {}
    ma, mb = {m.casefold() for m in base["masters"]}, {m.casefold() for m in other["masters"]}
    if ma != mb:
        reasons.append(f"masters differ: translation lacks {', '.join(sorted(ma - mb) or ['-'])}; adds {', '.join(sorted(mb - ma) or ['-'])}")
    elif [m.casefold() for m in base["masters"]] != [m.casefold() for m in other["masters"]]:
        return {"fit": "UNKNOWN", "reasons": ["master ordering differs; references cannot be compared safely"], "counts": {}}
    for label, a, b in (("new_records", base["own"], other["own"]), ("overrides", base["overrides"], other["overrides"])):
        dr, ad, rt = sorted(set(a) - set(b)), sorted(set(b) - set(a)), sorted(k for k in set(a) & set(b) if a[k] != b[k])
        counts[label] = {"base": len(a), "translation": len(b), "dropped": len(dr), "added": len(ad), "retyped": len(rt)}
        reasons.extend([*(f"{label}: translation drops {len(dr)} of {len(a)}" for _ in (1,) if dr),
                        *(f"{label}: translation adds {len(ad)}" for _ in (1,) if ad), *(f"{label}: {len(rt)} records changed type" for _ in (1,) if rt)])
    if not reasons:
        try:
            a, b = _nontext_records(bp, bp.name.casefold()), _nontext_records(tp, bp.name.casefold())
        except (OSError, ValueError, struct.error, zlib.error) as exc:
            return {"fit": "UNKNOWN", "reasons": [str(exc)], "counts": counts}
        changed = sorted(k for k in a.keys() & b.keys() if a[k] != b[k])
        counts["content_differences"] = len(changed)
        if changed:
            reasons.extend([f"CONTENT_DIFFERS: {len(changed)} overlapping records differ in non-text bytes/flags", *(f"{o}:{i:06X}" for o, i in changed[:5])])
    return {"fit": "STALE" if reasons else "MATCH", "reasons": reasons, "counts": counts}
def plugin_copies(sc):
    if "copies" not in sc.cache:
        chains, game = defaultdict(list), sc.ctx.game
        for mod, folder, prio in ([(GAME_LABEL, game / "Data", -1)] if game is not None else []) + [(m, sc.ctx.mo2 / "mods" / m, sc.priority[m]) for m in sc.enabled]:
            if folder.is_dir():
                for p in sorted(folder.iterdir()):
                    if p.is_file() and p.suffix.lower() in (".esp", ".esm", ".esl"):
                        chains[p.name.casefold()].append({"name": p.name, "mod": mod, "path": p, "priority": prio})
        sc.cache["copies"] = {k: v for k, v in chains.items() if len(v) > 1}
    return sc.cache["copies"]
def _decoded_copy(sc, copy):
    if "texts" not in copy:
        rec, owner = read_plugin_text(copy["path"]), (None if copy["mod"] == GAME_LABEL else copy["mod"])
        texts, counts, meta = {}, defaultdict(int), {}
        for origin, oid, rtype, sub, n, val in rec["texts"]:
            if (raw := sc.strings.lookup(copy["name"], val, strings_kind(rtype, sub), owner)[0] if isinstance(val, int) else val) is not None:
                cls = source_class(txt := decode_text(raw))
                texts[(origin, oid, sub, n)] = (cls, txt)
                meta[(origin, oid, sub, n)] = (rtype, rec.get("edids", {}).get((origin, oid)))
                counts[cls] += 1
        copy.update(record=rec, texts=texts, meta=meta, cht=counts["CHT"], en=counts["EN"])
    return copy
def fit_table(sc):
    rows = []
    for chain in sorted(plugin_copies(sc).values(), key=lambda c: c[0]["name"].casefold()):
        copies = [_decoded_copy(sc, c) for c in chain]
        base, top = min(copies, key=lambda c: (c["cht"], c["priority"])), max(c["priority"] for c in copies)
        winner = next(c["mod"] for c in copies if c["priority"] == top)
        for copy in copies:
            if copy is not base and copy["cht"] > base["cht"]:
                fit = translation_fit(base["path"], copy["path"])
                rows.append({"plugin": base["name"], "base_mod": base["mod"], "base_priority": base["priority"], "base_cht": base["cht"],
                             "base_en": base["en"], "translation_mod": copy["mod"], "translation_priority": copy["priority"],
                             "translation_cht": copy["cht"], "translation_en": copy["en"], "wins": copy["priority"] == top,
                             "winner": winner, "fit": fit["fit"], "reasons": fit["reasons"][:6]})
    return sorted(rows, key=lambda r: (r["plugin"].casefold(), r["translation_priority"]))
def _clear_tok(fn):
    def wrap(self, *a, **kw):
        self._cache_token = None
        return fn(self, *a, **kw)
    return wrap
class _CachedDict(dict):
    __slots__ = ("_cache_token",)
    def __init__(self, mapping=(), token=None):
        super().__init__(mapping)
        self._cache_token = token
    __setitem__, __delitem__ = _clear_tok(dict.__setitem__), _clear_tok(dict.__delitem__)
    update, pop, popitem, clear, __ior__ = _clear_tok(dict.update), _clear_tok(dict.pop), _clear_tok(dict.popitem), _clear_tok(dict.clear), _clear_tok(dict.__ior__)
    def setdefault(self, key, default=None):
        if key not in self:
            self._cache_token = None
        return super().setdefault(key, default)
_DICTIONARY_CACHE: dict[str, tuple[int, int, dict[str, str]]] = {}
def load_dictionary(path):
    path = Path(path)
    if not path.is_file():
        return {}
    try:
        st, key = path.stat(), str(path.resolve())
    except OSError:
        st = key = None
    if st is not None and key is not None and (cached := _DICTIONARY_CACHE.get(key)) is not None and cached[:2] == (st.st_mtime_ns, st.st_size):
        return _CachedDict(cached[2], (key, st.st_mtime_ns, st.st_size))
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    entries = data.get("entries") if isinstance(data, dict) else None
    if not isinstance(entries, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in entries.items()):
        raise ValueError(f"{path}: 'entries' must map EN text to CHT text")
    loaded = dict(entries)
    if st is not None and key is not None:
        _DICTIONARY_CACHE[key] = (st.st_mtime_ns, st.st_size, loaded)
        return _CachedDict(loaded, (key, st.st_mtime_ns, st.st_size))
    return loaded
_USABLE_FILL_CACHE: dict[tuple, tuple[dict[str, str], list[dict[str, str]]]] = {}
def merge_dictionary(hand, harvested):
    return _CachedDict(hand, hand._cache_token) if not harvested and isinstance(hand, _CachedDict) and hand._cache_token is not None else {**harvested, **hand}
def usable_dictionary(entries):
    usable, rejected = {}, []
    for en, cht in entries.items():
        rsn = ("kana (Japanese) text is not converted" if _KANA.search(en) or _KANA.search(cht) else
               "key is not plain English or Simplified Chinese text" if classify_source(en) not in ("EN", "CHS") else
               "value is not Traditional Chinese" if classify(cht) != "CHT" else "placeholders differ" if _placeholders(en) != _placeholders(cht) else None)
        if rsn:
            rejected.append({"en": en, "reason": rsn})
        else:
            usable[en] = cht
    return usable, rejected
def _usable_fill_dictionary(sc, dictionary):
    extra = {}
    for gap in (*sc.gaps, *getattr(sc, "refill_gaps", ())):
        if isinstance(txt := gap.get("text"), str) and txt not in dictionary and txt not in extra and not _KANA.search(txt) and (conv := _translation_for(txt, {})) is not None:
            extra[txt] = conv
    tok = dictionary._cache_token if isinstance(dictionary, _CachedDict) else None
    if tok is None:
        return usable_dictionary(owner_terms.apply_table({**dictionary, **extra} if extra else dictionary))
    key = (tok, id(owner_terms.apply_table), id(owner_terms.apply), tuple(id(r) for r in owner_terms.load_rules()), id(classify_source), id(classify))
    if (base := _USABLE_FILL_CACHE.get(key)) is None:
        base = _USABLE_FILL_CACHE[key] = usable_dictionary(owner_terms.apply_table(dictionary))
    if not extra:
        return dict(base[0]), [dict(r) for r in base[1]]
    eu, er = usable_dictionary(owner_terms.apply_table(extra))
    return {**base[0], **eu}, [dict(r) for r in base[1]] + er
_GLUED_EDID = re.compile(r"^[A-Za-z][A-Za-z0-9_]{3,}(?=[\u4e00-\u9fff])")
def broken_cht_copy(en, cht):
    return bool(m := _GLUED_EDID.match(cht)) and m.group(0).casefold() not in en.casefold()
def harvest_dictionary(sc):
    pairs, stats = defaultdict(lambda: defaultdict(int)), defaultdict(int)
    def feed(source, items):
        if not (chts := {t for c, t in items if c == "CHT"}):
            return
        stats[source + "_identifier_skipped"] += sum(1 for c, _ in items if c == "ID")
        for en in {t for c, t in items if c == "EN"}:
            for cht in chts:
                if broken_cht_copy(en, cht):
                    stats["broken_cht_skipped"] += 1
                elif _placeholders(en) != _placeholders(cht):
                    stats["placeholder_mismatch"] += 1
                else:
                    pairs[en][cht] += 1
                    stats[source + "_pairs"] += 1
    for ent in sc.occurrences.values():
        if len(ent) > 1:
            feed("load_order", ent)
    merged = defaultdict(list)
    for ch in plugin_copies(sc).values():
        for copy in ch:
            if copy["mod"] != FILL_MOD:
                for k, it in _decoded_copy(sc, copy)["texts"].items():
                    if it[0] in ("EN", "ID", "CHT"):
                        merged[(ch[0]["name"].casefold(),) + k].append(it)
    for ent in merged.values():
        feed("plugin_copies", ent)
    stems = defaultdict(lambda: defaultdict(list))
    for rel, ch in sc.providers.items():
        if m := _TRANSLATION_FILE.match(rel):
            for mod, path in ch:
                if mod != FILL_MOD:
                    try:
                        for k, v in parse_translation_txt(path).items():
                            stems[m.group(1)][k].append((source_class(v), v))
                    except (OSError, ValueError):
                        stats["interface_unreadable"] += 1
    for keys in stems.values():
        for items in keys.values():
            feed("interface", items)
    return {"entries": {en: next(iter(o)) for en, o in sorted(pairs.items()) if len(o) == 1},
            "conflicts": {en: dict(sorted(o.items(), key=lambda kv: (-kv[1], kv[0]))) for en, o in sorted(pairs.items()) if len(o) > 1},
            "sources": dict(sorted(stats.items())), "pairs_total": sum(len(v) for v in pairs.values())}
def harvest_positional(sc):
    found = {}
    if hasattr(sc, "cache"):
        for ch in plugin_copies(sc).values():
            if len(copies := [_decoded_copy(sc, c) for c in ch if c["mod"] != FILL_MOD]) >= 2:
                base = min(copies, key=lambda c: (c["cht"], c["priority"]))
                for copy in sorted(copies, key=lambda c: c["priority"]):
                    if copy is not base and copy["cht"] > base["cht"]:
                        for fld, (cls, txt) in copy["texts"].items():
                            src, (rt, edid) = base["texts"].get(fld), base["meta"].get(fld, (None, None))
                            if cls in ("CHT", "CHS") and src and src[0] == "EN" and rt and edid and (rt, edid) == copy["meta"].get(fld):
                                tgt = txt if cls == "CHT" else _s2twp_output(txt)
                                if classify(tgt) == "CHT" and not _KANA.search(tgt) and _placeholders(src[1]) == _placeholders(tgt) and re.findall(r"\d+", src[1]) == re.findall(r"\d+", tgt):
                                    found[(base["name"].casefold(), rt, *fld)] = (src[1], tgt)
    return found
def _rebuild_body(body, wanted, replacements):
    orig, rebuilt, seen, replaced = [], [], defaultdict(int), 0
    for kind, payload in iter_subrecords(body):
        orig.append(_encode_sub(kind, payload))
        if kind in wanted:
            name = kind.decode("latin-1")
            n = seen[name]
            seen[name] += 1
            if (new := replacements.get((name, n))) is not None:
                payload, replaced = new.encode("utf-8") + b"\0", replaced + 1
        rebuilt.append(_encode_sub(kind, payload))
    return None if b"".join(orig) != body else (b"".join(rebuilt), replaced)
def _record_bytes(source_header, body):
    return source_header[0:4] + struct.pack("<II", len(body), struct.unpack_from("<I", source_header, 8)[0] & ~0x00040000) + source_header[12:24] + body
def _tes4_bytes(raw_masters, record_count, description=b"ModOps CHT dictionary fill\0"):
    body = (_encode_sub(b"HEDR", struct.pack("<fII", 1.71, record_count, 0x800)) + _encode_sub(b"CNAM", b"ModOps\0")
            + _encode_sub(b"SNAM", description) + b"".join(_encode_sub(b"MAST", r) + _encode_sub(b"DATA", b"\0" * 8) for r in raw_masters))
    return b"TES4" + struct.pack("<II", len(body), 0x200) + struct.pack("<IIHH", 0, 0, 44, 0) + body
def _record_paths(mm, size, start):
    cursor, stack = start, []
    for rec in iter_records(mm, size, start, top=_TOP_GROUPS):
        pos = rec[0]
        while cursor < pos:
            while stack and cursor >= stack[-1][1]:
                stack.pop()
            if (end := cursor + struct.unpack_from("<I", mm, cursor + 4)[0]) <= pos:
                cursor = end
            else:
                stack.append((cursor, end))
                cursor += 24
        while stack and pos >= stack[-1][1]:
            stack.pop()
        yield rec, tuple(g[0] for g in stack)
        cursor = rec[4]
_PARENT_FORM_IDS = {b"DIAL": frozenset((b"BNAM", b"QNAM")),
                    b"CELL": frozenset((b"LTMP", b"XLCN", b"XCWT", b"XOWN", b"XILL", b"XCCM", b"XCAS", b"XEZN", b"XCMO", b"XCIM", b"XGLB")),
                    b"WRLD": frozenset((b"LTMP", b"XEZN", b"XLCN", b"WNAM", b"CNAM", b"NAM2", b"NAM3", b"INAM", b"ZNAM"))}
_PARENT_FORM_ID_ARRAYS = {b"DIAL": frozenset(), b"CELL": frozenset((b"XCLR",)), b"WRLD": frozenset()}
_PARENT_NON_FORM_IDS = {b"DIAL": frozenset((b"EDID", b"FULL", b"PNAM", b"DATA", b"SNAM", b"TIFC")),
    b"CELL": frozenset((b"EDID", b"FULL", b"DATA", b"XCLC", b"XCLL", b"XCLW", b"XNAM", b"XWEM", b"XRNK", b"TVDT", b"MHDT", b"LNAM", b"XWCN", b"XWCS", b"XWCU")),
    b"WRLD": frozenset((b"EDID", b"FULL", b"WCTR", b"PNAM", b"NAM4", b"DNAM", b"ICON", b"MICO", b"MODL", b"MODT", b"MNAM", b"ONAM", b"NAMA", b"DATA", b"NAM0", b"NAM9", b"TNAM", b"UNAM", b"XWEM", b"NNAM", b"XNAM", b"MHDT")),
}
_PARENT_FIXED_NO_IDS = {b"DIAL": {b"PNAM": (4,), b"DATA": (4,), b"SNAM": (4,), b"TIFC": (4,)}, b"CELL": {b"DATA": (1, 2), b"XCLW": (4,), b"XRNK": (4,)},
                        b"WRLD": {b"PNAM": (2,), b"NAM4": (4,), b"DNAM": (8,), b"ONAM": (16,), b"NAMA": (4,), b"DATA": (1,), b"NAM0": (8,), b"NAM9": (8,)}}
def _winning_parent_index(path, cache):
    if path not in cache:
        def collect(mm, size):
            hdr = read_tes4(mm, size)
            origins, rows = _origins(hdr["masters"], path), {}
            for (pos, kind, _fl, form, end, _d), _g in _record_paths(mm, size, hdr["start"]):
                if kind in _PARENT_FORM_IDS and form and (form >> 24) < len(origins):
                    k = (kind, (origins[form >> 24], form & 0xFFFFFF))
                    rows[k] = None if k in rows else bytes(mm[pos:end])
            return hdr["masters"], hdr["raw_masters"], bool(hdr["flags"] & 0x80), rows
        cache[path] = _open_plugin(path, collect)
    return cache[path]
def _inline_parent_full(path, kind, payload, resolve):
    if len(payload) != 4:
        raise ValueError("winning parent localized FULL is not a string ID")
    if (sid := struct.unpack("<I", payload)[0]) == 0:
        return b"\0"
    if not isinstance(txt := resolve(path, kind, b"FULL", sid), str) or "\0" in txt:
        raise ValueError(f"winning parent localized FULL ID {sid} is unavailable")
    return txt.encode("utf-8") + b"\0"
def _parent_offsets(kind, tag, payload, bad_prefix):
    name = tag.decode("latin-1")
    if kind == b"WRLD" and tag == b"RNAM":
        if len(payload) < 8 or len(payload) != 8 + 8 * struct.unpack_from("<I", payload, 4)[0]:
            raise ValueError(f"{bad_prefix} RNAM")
        return range(8, len(payload), 8)
    if tag in _PARENT_FORM_IDS[kind]:
        if len(payload) != 4:
            raise ValueError(f"{bad_prefix} {name}")
        return (0,)
    if tag in _PARENT_FORM_ID_ARRAYS[kind]:
        if len(payload) % 4:
            raise ValueError(f"{bad_prefix} {name}")
        return range(0, len(payload), 4)
    if tag in _PARENT_NON_FORM_IDS[kind]:
        if (allowed := _PARENT_FIXED_NO_IDS[kind].get(tag)) and len(payload) not in allowed:
            raise ValueError(f"{bad_prefix} {name}")
        return ()
    raise ValueError("winning parent has unmapped subrecord " + name)
def _unpack_parent_raw(raw, kind, prefix):
    if len(raw) < 24 or raw[:4] != kind or (hdr := struct.unpack_from("<III", raw, 4))[0] != len(raw) - 24:
        raise ValueError(f"{prefix}: record header/length")
    body = raw[24:]
    if hdr[1] & 0x00040000:
        if len(body) < 4 or len(body := zlib.decompress(body[4:])) != struct.unpack_from("<I", raw, 24)[0]:
            raise ValueError(f"{prefix}: compressed size")
    return hdr[1], hdr[2], body
def _remap_winning_parent(path, kind, identity, master_names, raw_masters, load_order, cache, resolve=None):
    wmasters, wraw, localized, entries = _winning_parent_index(path, cache)
    if (winner := entries.get((kind, identity))) is None or (localized and resolve is None):
        raise ValueError("winning parent is localized" if winner is not None else "winning parent record missing or ambiguous")
    origins = [*(n.casefold() for n in wmasters), path.name.casefold()]
    if len(set(origins)) != len(origins):
        raise ValueError("winning parent has duplicate master names")
    _fl, form, body = _unpack_parent_raw(winner, kind, "winning parent")
    values, chunks = [form], []
    for tag, payload in iter_subrecords(body):
        if kind == b"WRLD" and tag == b"OFST":
            continue
        if localized and tag == b"FULL":
            payload = _inline_parent_full(path, kind, payload, resolve)
        offsets = _parent_offsets(kind, tag, payload, "winning parent malformed subrecord")
        chunks.append((tag, payload, offsets))
        values.extend(struct.unpack_from("<I", payload, off)[0] for off in offsets)
    required = {path.name.casefold()}
    for val in values:
        if val:
            if (idx := val >> 24) >= 0xFE or idx >= len(origins):
                raise ValueError(f"winning parent unresolved or unsupported FormID {val:08X}")
            required.add(origins[idx])
    choices = {**{n.casefold(): (n, r) for n, r in zip(wmasters, wraw)}, path.name.casefold(): (path.name, path.name.encode("cp1252") + b"\0")}
    order, missing = {n.casefold(): i for i, n in enumerate(load_order)}, required - {n.casefold() for n in master_names}
    if any(n not in order for n in missing):
        raise ValueError("winning parent required master not in load order: " + ", ".join(sorted(missing - order.keys())))
    if len(master_names) + len(missing) > 254:
        raise ValueError("winning parent exceeds 254 full-master limit")
    extra = [choices[n] for n in sorted(missing, key=order.__getitem__)]
    final = {n.casefold(): i for i, n in enumerate((*master_names, *(n for n, _ in extra)))}
    def remap(v):
        return ((final[origins[v >> 24]] << 24) | (v & 0xFFFFFF)) if v else 0
    rebuilt = []
    for tag, payload, offsets in chunks:
        if offsets:
            buf = bytearray(payload)
            for off in offsets:
                struct.pack_into("<I", buf, off, remap(struct.unpack_from("<I", buf, off)[0]))
            payload = bytes(buf)
        rebuilt.append(_encode_sub(tag, payload))
    hdr = bytearray(winner[:24])
    struct.pack_into("<I", hdr, 12, remap(form))
    return _record_bytes(bytes(hdr), b"".join(rebuilt)), extra
def _parent_semantic_record(raw, kind, master_names, inline_full=None):
    pfx = "winning parent integrity mismatch"
    flags, form, body = _unpack_parent_raw(raw, kind, pfx)
    names = tuple(n.casefold() for n in master_names)
    if len(names) > 254 or len(set(names)) != len(names):
        raise ValueError(f"{pfx}: full-master limit or duplicates")
    def ref(val):
        if not val:
            return None
        if (idx := val >> 24) >= len(names) or idx >= 0xFE:
            raise ValueError(f"{pfx}: FormID master index")
        return names[idx], val & 0xFFFFFF
    fields = []
    for tag, payload in iter_subrecords(body):
        if kind == b"WRLD" and tag == b"OFST":
            continue
        if inline_full is not None and tag == b"FULL":
            payload = inline_full(payload)
        offsets = _parent_offsets(kind, tag, payload, f"{pfx}: subrecord")
        tmpl, refs = bytearray(payload), tuple(ref(struct.unpack_from("<I", payload, off)[0]) for off in offsets)
        for off in offsets:
            tmpl[off:off + 4] = b"\0\0\0\0"
        fields.append((tag, bytes(tmpl), refs))
    return kind, flags & ~0x00040000, raw[16:24], ref(form), tuple(fields)
def _assert_winning_parent_integrity(path, kind, identity, rewritten, master_names, extra, cache, resolve=None):
    masters, _raw, localized, rows = _winning_parent_index(path, cache)
    if (orig := rows.get((kind, identity))) is None or (localized and resolve is None) or len(targets := [*master_names, *(n for n, _ in extra)]) > 254:
        raise ValueError("winning parent integrity mismatch")
    if _parent_semantic_record(orig, kind, [*masters, path.name], (lambda p: _inline_parent_full(path, kind, p, resolve)) if localized else None) != _parent_semantic_record(rewritten, kind, targets):
        raise ValueError("winning parent integrity mismatch: subrecord or FormID differs")
def _fill_one(plugin, items, record_winners, *, load_order=(), winning_cache=None, localized_lookup=None, dictionary=None, force=()):
    wanted = defaultdict(dict)
    for idx, gap, cht in items:
        wanted[(gap["origin"], gap["object_id"])][(gap["subrecord"], gap["n"])] = (idx, gap, cht)
    for k in force:
        wanted.setdefault(k, {})
    out = {"records": 0, "strings": 0, "filled": set(), "skipped": [], "validated_targets": {}, "parent_keys": set(), "keys": set()}
    selected, parents, tree, winning_cache = {}, {}, {}, ({} if winning_cache is None else winning_cache)
    loc_fields = defaultdict(dict)
    if plugin["record"]["localized"]:
        for origin, oid, k, sub, n, val in plugin["record"]["texts"]:
            if isinstance(val, int):
                loc_fields[(origin, oid, k)][(sub, n)] = val
    def parent_text(path, kind, tag, sid):
        raw = localized_lookup(path.name, sid, strings_kind(kind.decode(), tag.decode()))[0] if localized_lookup else None
        return (dictionary or {}).get(txt := decode_text(raw), txt) if raw is not None else None
    def build(mm, size):
        hdr = read_tes4(mm, size)
        out["masters"] = [*hdr["masters"], plugin["name"]]
        try:
            src_mast = plugin["name"].encode("cp1252") + b"\0"
            for r in hdr["raw_masters"]:
                r.rstrip(b"\0").decode("cp1252")
        except UnicodeError as exc:
            out["skipped"].append({"plugin": plugin["name"], "record": "TES4", "reason": f"master filename is not representable in cp1252: {exc}"})
            return
        out["raw_masters"], origins = [*hdr["raw_masters"], src_mast], _origins(hdr["masters"], plugin["path"])
        for (pos, kind, flags, fid, end, _d), path in _record_paths(mm, size, hdr["start"]):
            if kind in (b"WRLD", b"CELL", b"DIAL"):
                parents[(kind, fid)] = (pos, end, path)
            if (subs := _SUBS.get(kind)) is None or not fid or (key := ((origins[(fid >> 24) & 0xFF], fid & 0xFFFFFF) if ((fid >> 24) & 0xFF) < len(origins) else None)) not in wanted:
                continue
            replacements, loc_targets, fk_str = {sub: cht for sub, (_i, _g, cht) in wanted[key].items()}, {}, f"{key[0]}:{key[1]:06X}"
            if plugin["record"]["localized"]:
                audited, rec_loc = _LOCALIZED_TEXT_LAYOUTS.get(kind), loc_fields.get((key[0], key[1], kind.decode()), {})
                if audited is None or not {s.encode() for s, _ in replacements} <= audited or any(s.encode() not in audited for s, _ in rec_loc):
                    out["skipped"].append({"formid": fk_str, "record": kind.decode(), "reason": "localized inline record type not audited"})
                    continue
                unres = None
                for fld, sid in rec_loc.items():
                    if fld not in replacements:
                        raw = localized_lookup(plugin["name"], sid, strings_kind(kind.decode(), fld[0]))[0] if localized_lookup else None
                        if localized_lookup is None or raw is None or "\0" in (txt := decode_text(raw)):
                            unres = f"{fld[0]} ID {sid}: {'no localized resource resolver' if localized_lookup is None else ('localized resource unavailable' if raw is None else 'invalid localized text')}"
                            break
                        replacements[fld] = tgt = (dictionary or {}).get(txt, txt)
                        if _verified_target_pair(txt, tgt, dictionary or {}):
                            loc_targets[fld] = (txt, tgt)
                if unres:
                    out["skipped"].append({"formid": fk_str, "record": kind.decode(), "reason": unres})
                    continue
            try:
                built = _rebuild_body(_record_body(mm, pos, end, flags), subs, replacements)
            except (ValueError, struct.error, zlib.error) as exc:
                raise _record_error(plugin["path"], kind, fid, pos, exc) from exc
            if built is None or built[1] != len(replacements):
                out["skipped"].append({"formid": fk_str, "record": kind.decode(), "reason": "record layout does not round-trip" if built is None else "text subrecord not found at its occurrence"})
                continue
            if not path:
                raise ValueError(f"fill record has no top-level GRUP at {pos}")
            required, losing, next_names, next_raw = {}, None, list(out["masters"]), list(out["raw_masters"])
            for depth, gpos in enumerate(path):
                label, gtype = struct.unpack_from("<II", mm, gpos + 8)
                if pkind := {1: b"WRLD", 6: b"CELL", 7: b"DIAL"}.get(gtype):
                    if (parent := parents.get((pkind, label))) is None or parent[2] != path[:depth] or (label >> 24) >= len(origins):
                        raise ValueError(f"missing/misplaced/unresolved {pkind.decode()} parent at {gpos}")
                    p_pos, p_end, p_path = parent
                    pkey, winner = (origins[label >> 24], label & 0xFFFFFF), record_winners.get((origins[label >> 24], label & 0xFFFFFF))
                    if winner == plugin["path"]:
                        required[p_pos] = (p_path, bytes(mm[p_pos:p_end]))
                    elif p_pos in selected:
                        required[p_pos] = selected[p_pos]
                    else:
                        try:
                            if not isinstance(winner, Path) or (winner.name.casefold().startswith(Path(FILL_NAME).stem.casefold()) and winner.parent.name == FILL_MOD):
                                raise ValueError("winning parent is not a real active plugin")
                            data, extra = _remap_winning_parent(winner, pkind, pkey, next_names, next_raw, load_order, winning_cache, resolve=parent_text)
                            _assert_winning_parent_integrity(winner, pkind, pkey, data, next_names, extra, winning_cache, resolve=parent_text)
                            next_names.extend(n for n, _ in extra)
                            next_raw.extend(r for _, r in extra)
                            required[p_pos] = (p_path, data)
                            out["parent_keys"].add(pkey)
                        except (OSError, UnicodeError, ValueError, struct.error, zlib.error, PluginError) as exc:
                            losing = {"formid": fk_str, "record": kind.decode(), "parent": f"{pkey[0]}:{pkey[1]:06X}", "winner": str(winner), "reason": str(exc)}
                            break
                elif gtype in (8, 9, 10) and (depth == 0 or struct.unpack_from("<II", mm, path[depth - 1] + 8) != (label, 6)):
                    raise ValueError(f"CELL child GRUP has a mismatched parent at {gpos}")
            if losing:
                out["skipped"].append(losing)
                continue
            out["masters"], out["raw_masters"] = next_names, next_raw
            for p_pos, par in required.items():
                selected.setdefault(p_pos, par)
            selected[pos] = (path, _record_bytes(bytes(mm[pos:pos + 24]), built[0]))
            out["keys"].add(key)
            out["strings"] += len(wanted[key])
            out["filled"].update(i for i, _g, _c in wanted[key].values() if i is not None)
            for (sub, n), (_i, gap, tgt) in wanted[key].items():
                if _verified_target_pair(src := gap["text"], tgt, {src: tgt} if gap.get("positional") else dictionary or {}, japanese=bool(gap.get("japanese_source"))):
                    out["validated_targets"][(key[0], key[1], sub, n)] = (src, tgt)
            for (sub, n), pair in loc_targets.items():
                out["validated_targets"][(key[0], key[1], sub, n)] = pair
        for pos, (path, data) in selected.items():
            branch = tree
            for gpos in path:
                branch = branch.setdefault(gpos, (bytes(mm[gpos:gpos + 24]), {}))[1]
            branch[pos] = data
    _open_plugin(plugin["path"], build)
    if not selected:
        out["data"] = b""
        return out
    def emit(branch):
        parts, gcnt = [], 0
        for pos in sorted(branch):
            if isinstance(node := branch[pos], bytes):
                parts.append(node)
            else:
                content, nested = emit(node[1])
                parts.append(node[0][:4] + struct.pack("<I", 24 + len(content)) + node[0][8:] + content)
                gcnt += 1 + nested
        return b"".join(parts), gcnt
    content, gcnt = emit(tree)
    out["records"] = len(selected)
    out["data"] = _tes4_bytes(out["raw_masters"], out["records"] + gcnt) + content
    return out
_CHT_SKSE_FONT, _CHT_FULL_CJK_FONT = "NotoSansJP-Medium.ttf", "JunkItOverlay-CJK.ttf"
_CHT_FONT_TARGETS = (
    ("Dialogue History ", "Interface/DialogueHistory/fonts.ini", frozenset({"buttonfont", "titlefont", "localhistoryfont", "globalhistoryfont"})),
    ("Floating Subtitles ", "Interface/FloatingSubtitles/fonts.ini", frozenset({"primaryfont", "secondaryfont"})),)
def _res_info(relative, source, mod, surface, strings, raw, data, **extra):
    return {"relative": relative, "source": str(source), "source_mod": mod, "surface": surface, "strings": strings,
            "source_sha256": sha256_bytes(raw), "sha256": sha256_bytes(data), **extra}
def _patch_cht_font_ini(raw, sections, *, font=_CHT_SKSE_FONT):
    bom = b"\xef\xbb\xbf" if raw.startswith(b"\xef\xbb\xbf") else b""
    try:
        text = raw.decode("utf-8-sig")
        parser = configparser.ConfigParser(interpolation=None, strict=True)
        parser.read_string(text)
    except (UnicodeError, configparser.Error):
        return raw, {}
    present = {s.casefold(): s for s in parser.sections()}
    if not sections <= set(present) or any(not parser.has_option(present[s], "sFont") for s in sections):
        return raw, {}
    changed, current, parts = {}, None, []
    for line in text.splitlines(keepends=True):
        body = line.rstrip("\r\n")
        if hd := re.fullmatch(r"\s*\[\s*([^\]\r\n]+?)\s*\]\s*", body):
            current = hd.group(1).strip().casefold()
        if current in sections and (m := re.fullmatch(r"(\s*sFont\s*=\s*)([^;#\r\n]*?)(\s*(?:[;#].*)?)", body, flags=re.IGNORECASE)) and m.group(2).strip() != font:
            body = m.group(1) + font + m.group(3)
            changed[current] = font
        parts.append(body + line[len(line.rstrip("\r\n")):])
    return (bom + "".join(parts).encode("utf-8"), changed) if changed else (raw, {})
def _cht_skse_font_fills(sc):
    ctx, enabled = getattr(sc, "ctx", None), getattr(sc, "enabled", ())
    if (mo2 := getattr(ctx, "mo2", None)) is None or not enabled:
        return []
    base = Path(mo2) / "mods"
    if not any((base / m / "Interface/ImGuiIcons/Fonts" / _CHT_SKSE_FONT).is_file() and (base / m / "Interface/ImGuiIcons/Fonts/OFL.txt").is_file() for m in enabled if m != FILL_MOD):
        return []
    selected_font, cjk_src = _CHT_SKSE_FONT, None
    for mod in enabled:
        if mod.startswith("Junk It ") and mod != FILL_MOD:
            names = (_CHT_FULL_CJK_FONT, "LICENSE.md", "OFL.txt", "ResourceHanRounded-OFL.txt")
            paths = {n: base / mod / "Interface/JunkIt" / n for n in names}
            if all(p.is_file() for p in paths.values()):
                try:
                    lic = {n: paths[n].read_bytes() for n in names[1:]}
                    if b"SIL OPEN FONT LICENSE" in lic["OFL.txt"] and b"SIL OPEN FONT LICENSE" in lic["ResourceHanRounded-OFL.txt"] and b"JunkItOverlay-CJK.ttf" in lic["LICENSE.md"]:
                        selected_font, cjk_src = _CHT_FULL_CJK_FONT, (mod, paths, lic)
                        break
                except OSError:
                    pass
    prepared = []
    for mod_pfx, rel, sections in _CHT_FONT_TARGETS:
        if any(m.startswith(mod_pfx) and (base / m / rel).is_file() for m in enabled) and not (Path(mo2) / "overwrite" / rel).exists():
            if src := next(((m, base / m / rel) for m in reversed(enabled) if m != FILL_MOD and (base / m / rel).is_file()), None):
                try:
                    raw = src[1].read_bytes()
                    data, changed = _patch_cht_font_ini(raw, sections, font=selected_font)
                    if changed:
                        prepared.append((rel.casefold(), _res_info(rel, src[1], src[0], "font_ini", len(changed), raw, data), data, changed))
                except OSError:
                    pass
    if prepared and cjk_src is not None:
        mod, paths, lic = cjk_src
        for orig, dest, surf in ((_CHT_FULL_CJK_FONT, _CHT_FULL_CJK_FONT, "font_asset"), ("LICENSE.md", "JunkItOverlay-CJK-LICENSE.md", "font_license"),
                                 ("OFL.txt", "JunkItOverlay-CJK-Quicksand-OFL.txt", "font_license"), ("ResourceHanRounded-OFL.txt", "JunkItOverlay-CJK-ResourceHanRounded-OFL.txt", "font_license")):
            data, rel = (paths[orig].read_bytes() if orig == _CHT_FULL_CJK_FONT else lic[orig]), "Interface/ImGuiIcons/Fonts/" + dest
            prepared.append((rel.casefold(), _res_info(rel, paths[orig], mod, surf, 0, data, data), data, {}))
    return prepared
def _resource_fills(sc, dictionary):
    localized = {Path(p["name"]).stem.casefold() for p in sc.parsed if p["record"]["localized"]}
    prepared, bsa_cache = [], {}
    for rel, (owner, source) in sorted(sc.winners.items()):
        if owner == FILL_MOD:
            if (orig := next(((m, p) for m, p in reversed(sc.providers.get(rel, ())) if m != FILL_MOD), None)) is None:
                continue
            owner, source = orig
        if (m := _TRANSLATION_FILE.match(rel)) and m.group(2) == "english":
            if not any(_translation_for(v, dictionary) is not None for v in parse_translation_txt(source).values()):
                continue
            raw = add_missing_translation_keys(source.read_bytes(), source.name)
            data, changed = fill_translation_txt(raw, dictionary)
            relative, surface = "Interface/" + ("Translations/" if rel.startswith("interface/translations/") else "") + source.name, "translation_txt"
        elif rel.startswith("strings/") and "_english." in rel:
            stem, kind = rel[len("strings/"):].rsplit("_english.", 1)
            if stem not in localized:
                continue
            raw = source.read_bytes()
            data, changed = fill_strings(raw, kind, dictionary)
            data, repaired = repair_corrupted_strings(data, kind, dictionary, *_official_bsa_strings(getattr(sc, "game", getattr(getattr(sc, "ctx", None), "game", None)), stem, kind, bsa_cache))
            changed.update(repaired)
            relative, surface = "Strings/" + source.name, "localized_strings"
        elif re.fullmatch(r"interface/tweenoptions/(?:categories/)?[^/]+\.json", rel):
            raw = source.read_bytes()
            try:
                data, changed = fill_tween_json(raw, dictionary)
            except (UnicodeError, ValueError):
                continue
            relative = "Interface/tweenoptions/" + ("categories/" if "/categories/" in rel else "") + source.name
            surface = "tween_json"
        elif re.fullmatch(r"scripts/[^/]+\.pex", rel):
            raw = source.read_bytes()
            try:
                data, changed = fill_pex_notifications(raw, source.stem, dictionary)
            except (ValueError, struct.error):
                continue
            relative, surface = "Scripts/" + source.name, "pex_notifications"
        elif re.fullmatch(r"mcm/config/[^/]+/config\.json", rel):
            raw = source.read_bytes()
            try:
                data, changed = fill_mcm_config(raw, dictionary)
            except (UnicodeError, ValueError):
                continue
            relative, surface = f"MCM/Config/{source.parent.name}/{source.name}", "mcm_config"
        else:
            continue
        if not changed:
            continue
        if owner == "(overwrite)":
            raise ValueError(f"MO2 overwrite would outrank the fill mod: {rel}")
        occ = sum(t in changed for t in mcm_display_strings(json.loads(raw.decode("utf-8-sig")))) if surface == "mcm_config" else len(changed)
        prepared.append((rel, _res_info(relative, source, owner, surface, occ, raw, data), data, changed, raw))
    _owner_term_fills(sc, prepared)
    prepared.extend(_cht_skse_font_fills(sc))
    return prepared
def owner_term_strings(base, current, kind, skip=()):
    rules, english = owner_terms.load_rules(), parse_strings(base, kind)
    def rewrite(sid, raw):
        if sid in english and sid not in skip and (old := _decode_utf8(raw)) is not None:
            return new if (new := owner_terms.apply(decode_text(english[sid]), old, rules)) != old else None
        return None
    return _rewrite_strings(current, kind, rewrite)
def owner_term_txt(base, current, skip=()):
    rules, english = owner_terms.load_rules(), _parse_translation_txt_data(base)
    return _rewrite_translation_txt(current, lambda k, v: owner_terms.apply(english.get(k), v, rules) if k not in skip else v)
def _owner_term_fills(sc, prepared):
    if not owner_terms.load_rules():
        return
    localized = {Path(p["name"]).stem.casefold() for p in sc.parsed if p["record"]["localized"]}
    index, sc.owner_term_skips = {it[0]: n for n, it in enumerate(prepared)}, []
    for rel in sorted(sc.winners):
        m, is_str = _TRANSLATION_FILE.match(rel), (rel.startswith("strings/") and "_english." in rel)
        if not (is_str or (m and m.group(2) == "english")):
            continue
        chain = [it for it in sc.providers.get(rel, ()) if it[0] != FILL_MOD]
        if len(chain) < 2 or (is_str and rel[len("strings/"):].rsplit("_english.", 1)[0] not in localized) or chain[-1][0] == "(overwrite)":
            continue
        w_owner, w_src, slot = chain[-1][0], chain[-1][1], index.get(rel)
        try:
            base, raw = chain[0][1].read_bytes(), w_src.read_bytes()
            cur = prepared[slot][2] if slot is not None else raw
            data, changed = owner_term_strings(base, cur, rel.rsplit(".", 1)[-1]) if is_str else owner_term_txt(base, cur)
        except (OSError, ValueError, struct.error, UnicodeError, zlib.error) as exc:
            sc.owner_term_skips.append({"resource": rel, "provider": w_owner, "reason": f"{type(exc).__name__}: {exc}"[:160]})
            continue
        if not changed:
            continue
        if slot is not None:
            o_rel, info, _, o_chg, s_data = prepared[slot]
            prepared[slot] = (o_rel, {**info, "strings": info["strings"] + len(set(changed) - set(o_chg)), "sha256": sha256_bytes(data)}, data, {**o_chg, **changed}, s_data)
        else:
            rel_out = ("Strings/" + w_src.name) if is_str else ("Interface/" + ("Translations/" if rel.startswith("interface/translations/") else "") + w_src.name)
            prepared.append((rel, _res_info(rel_out, w_src, w_owner, "localized_strings" if is_str else "translation_txt", len(changed), raw, data, owner_terms=True), data, changed, raw))
def _iter_resource_pairs(rel, surface, source_data, output_data):
    if surface == "translation_txt":
        src_m, out_m = _parse_translation_txt_data(source_data), _parse_translation_txt_data(output_data)
        yield from ((k, st, out_m[k]) for k, st in src_m.items() if k in out_m)
    elif surface == "localized_strings":
        kind = rel.rsplit(".", 1)[-1]
        src_m, out_m = parse_strings(source_data, kind), parse_strings(output_data, kind)
        yield from ((sid, decode_text(sr), decode_text(out_m[sid])) for sid, sr in src_m.items() if sid in out_m)
    elif surface == "mcm_config":
        sv, ov = list(mcm_display_strings(json.loads(source_data.decode("utf-8-sig")))), list(mcm_display_strings(json.loads(output_data.decode("utf-8-sig"))))
        if len(sv) == len(ov):
            yield from ((i, s, o) for i, (s, o) in enumerate(zip(sv, ov)))
def _validated_resource_targets(rel, info, data, changed, dictionary, source_data=None):
    if (surface := info.get("surface")) not in ("translation_txt", "localized_strings", "mcm_config"):
        return {}
    source_data = Path(info["source"]).read_bytes() if source_data is None else source_data
    if sha256_bytes(source_data) != info["source_sha256"] or sha256_bytes(data) != info["sha256"]:
        raise ValueError(f"fill source/output digest mismatch: {info['relative']}")
    return {(rel, k): (s, o) for k, s, o in _iter_resource_pairs(rel, surface, source_data, data)
            if o != s and changed.get(s if surface == "mcm_config" else k) == o and (_verified_target_pair(s, o, dictionary) or _verified_owner_pair(s, o, dictionary))}
def _plugin_field_text(sc, plugin, identity, *, original=False):
    for origin, oid, rtype, sub, n, val in plugin["record"]["texts"]:
        if (origin, oid, sub, n) == identity:
            if isinstance(val, int):
                kind = strings_kind(rtype, sub)
                owner = None
                if original and (owner := next((nm for nm, _ in reversed(sc.providers.get(f"strings/{Path(plugin['name']).stem}_english.{kind}".casefold(), ())) if nm != FILL_MOD), None)) is None:
                    return None
                raw = sc.strings.lookup(plugin["name"], val, kind, owner)[0]
                return decode_text(raw) if raw is not None else None
            return decode_text(val)
    return None
def _validated_installed_fill_targets(sc, dictionary):
    targets = {"plugin_text": {}, "localized_strings": {}, "translation_txt": {}, "mcm_config": {}}
    for fill in sc.parsed:
        if _is_generated_fill(fill):
            for origin, oid, _rt, sub, n, _v in fill["record"]["texts"]:
                if (spos := sc.fill_source_positions.get((origin, oid))) is not None:
                    ident = (origin, oid, sub, n)
                    src, tgt = _plugin_field_text(sc, sc.parsed[spos], ident, original=True), _plugin_field_text(sc, fill, ident)
                    if src is not None and tgt is not None and _verified_target_pair(src, tgt, dictionary):
                        targets["plugin_text"][ident] = (src, tgt)
    for rel, (owner, out_path) in sc.winners.items():
        if owner == FILL_MOD and (src_hit := next(((n, p) for n, p in reversed(sc.providers.get(rel, ())) if n != FILL_MOD), None)):
            surf = ("translation_txt" if _TRANSLATION_FILE.match(rel) and rel.endswith("_english.txt") else
                    "localized_strings" if rel.startswith("strings/") and "_english." in rel else
                    "mcm_config" if re.fullmatch(r"mcm/config/[^/]+/config\.json", rel) else None)
            if surf:
                try:
                    for key, src, tgt in _iter_resource_pairs(rel, surf, src_hit[1].read_bytes(), out_path.read_bytes()):
                        if tgt != src and _verified_target_pair(src, tgt, dictionary):
                            targets[surf][(rel, key)] = (src, tgt)
                except (OSError, UnicodeError, ValueError, struct.error, zlib.error):
                    pass
    return targets
SOURCE_RECEIPT_NAME, SOURCE_RECEIPT_SCHEMA = "cht-fill-source-receipt.json", "modops.cht-fill-source-receipt.v1"
def _edge_ws(s):
    return s[:len(s) - len(s.lstrip())], s[len(s.rstrip()):]
def reuse_problem(en, cht):
    if not (isinstance(en, str) and isinstance(cht, str) and cht):
        return "not text"
    if _KANA.search(en) or _KANA.search(cht):
        return "kana (Japanese) text"
    if en == cht:
        return "target equals source"
    if classify_source(en) not in ("EN", "CHS"):
        return "source is not English or Simplified Chinese"
    if (en != en.strip() or cht != cht.strip()) and _edge_ws(en) != _edge_ws(cht):
        return "edge whitespace differs"
    return batch_problems(en, cht) or ("placeholders differ" if _placeholders(en) != _placeholders(cht) else None)
_T6A = {}
def _t6a_problem(ctx, gap, cht):
    try:
        off = p if (p := Path(getattr(ctx, "official_cache", None) or (Path(ctx.profile_dir) / "modops-cht-official.json"))).is_file() else None
        stamp = (str(off), off.stat().st_mtime_ns if off else None)
        if _T6A.get("official") != stamp or "rules" not in _T6A:
            import modops_closure
            _T6A["rules"], _T6A["official"] = modops_closure.Rules(official_cache=off), stamp
        return _T6A["rules"].problem({"en": gap["text"], "class": gap.get("class", "EN"), "record": gap.get("record", ""), "field": gap.get("subrecord", ""), "plugin": gap.get("plugin", "")}, cht)
    except Exception as exc:
        return "validator unavailable: " + type(exc).__name__
def _read_source_receipts(sc):
    hits, stats, seen = {}, {"used": 0, "by_plugin": defaultdict(int), "rejected": defaultdict(int), "receipts": 0}, {}
    for fill in getattr(sc, "parsed", ()):
        if not _is_generated_fill(fill):
            continue
        folder = Path(fill["path"]).parent
        if folder not in seen:
            d = read_json_or(folder / SOURCE_RECEIPT_NAME, encoding="utf-8")
            seen[folder] = d["fills"] if isinstance(d, dict) and d.get("schema") == SOURCE_RECEIPT_SCHEMA and isinstance(d.get("fills"), dict) else None
            stats["receipts"] += seen[folder] is not None
        if not isinstance(entry := (seen[folder] or {}).get(fill["name"]), dict):
            continue
        try:
            dg = hash_file(Path(fill["path"]))
        except OSError:
            continue
        if dg != entry.get("sha256"):
            stats["rejected"]["fill changed since the receipt"] += 1
            continue
        cur = {(o, i, s, n): decode_text(v) for o, i, _r, s, n, v in fill["record"]["texts"] if not isinstance(v, int)}
        for row in entry.get("entries", ()):
            try:
                plg, o, i, s, n, en, cht = row
                key = (o, int(i), s, int(n))
            except (TypeError, ValueError):
                stats["rejected"]["malformed row"] += 1
                continue
            if prob := ("fill text differs from the receipt" if cur.get(key) != cht else reuse_problem(en, cht)):
                stats["rejected"][prob] += 1
            else:
                hits[(plg.casefold(), *key)] = (en, cht)
    return hits, stats
JAPANESE_SOURCE_SCHEMA, JAPANESE_SOURCE_PATH = "modops.cht-japanese-source.v1", ROOT / "config/cht-japanese-source.json"
_JA_FORMID = re.compile(r"^([^:]+):([0-9A-Fa-f]{1,8})$")
def japanese_problem(ja, cht):
    if not (isinstance(ja, str) and isinstance(cht, str) and cht.strip()):
        return "not text"
    if _KANA.search(cht):
        return "target still has kana"
    if ja == cht:
        return "target equals source"
    if classify(cht) != "CHT":
        return "target is not Traditional Chinese"
    if _edge_ws(ja) != _edge_ws(cht):
        return "edge whitespace differs"
    return "placeholders differ" if _placeholders(ja) != _placeholders(cht) else ("tags, placeholders, numbers or line breaks differ" if protected_tokens(ja) != protected_tokens(cht) else None)
def read_japanese_source(path=None):
    hits, rejected = {}, defaultdict(int)
    if (data := read_json_or(Path(path) if path else JAPANESE_SOURCE_PATH, encoding="utf-8")) is None:
        return hits, {}
    if not isinstance(data, dict) or data.get("schema") != JAPANESE_SOURCE_SCHEMA:
        return hits, {"schema": 1}
    for row in data.get("entries", ()):
        try:
            m = _JA_FORMID.match(row["formid"])
            key = (m.group(1).casefold(), int(m.group(2), 16), row["subrecord"], int(row.get("n", 0)))
            row["plugin"].casefold()
            ja, cht = row["ja"], row["cht"]
        except (KeyError, AttributeError, TypeError, ValueError):
            rejected["malformed row"] += 1
            continue
        if prob := (japanese_problem(ja, cht) or ("source is not Japanese" if not is_japanese_source(ja, japanese_plugin=True) else None)):
            rejected[prob] += 1
        else:
            hits.setdefault(key, {})[ja] = cht
    return hits, dict(rejected)
def build_cht_fill(ctx, dictionary, out_path, scan=None, japanese_source=None):
    from modops import BASE_MASTERS
    from modops_conflicts import generator_owners, is_foreign_generator_output
    sc = scan or scan_profile(ctx)
    usable, rejected = _usable_fill_dictionary(sc, dictionary)
    ja_hits, ja_rejected = read_japanese_source(japanese_source)
    receipt_hits, receipt_stats = _read_source_receipts(sc)
    out_path, by_plugin = Path(out_path), defaultdict(list)
    skipped = {"localized": defaultdict(int), "unsupported_record": defaultdict(int), "no_dictionary_entry": 0, "records": [], "conflict_patch_wins": 0}
    src_over = {(g["origin"], g["object_id"], g["subrecord"], g["n"]): g for g in getattr(sc, "refill_gaps", ())}
    candidates = {(g["origin"], g["object_id"], g["subrecord"], g["n"]): ((idx if o["text"] == g["text"] else None, o) if (o := src_over.get((g["origin"], g["object_id"], g["subrecord"], g["n"]))) is not None else (idx, g))
                  for idx, g in enumerate(sc.gaps) if g["surface"] == "plugin_text"}
    for k, g in src_over.items():
        candidates.setdefault(k, (None, g))
    positional = harvest_positional(sc)
    for g in getattr(sc, "japanese_gaps", ()):
        if g["surface"] == "plugin_text":
            candidates.setdefault((g["origin"], g["object_id"], g["subrecord"], g["n"]), (None, g))
    ja_skips, ja_emitted, refill_skips, refill_emitted = [], [], [], []
    def add_skip(lst, gap, reason):
        lst.append({k: gap.get(k) for k in ("mod", "plugin", "formid", "record", "subrecord", "n", "text")} | {"reason": reason})
    owners = generator_owners(Path(mo2) / "mods", generated=_catalogue_generated(ctx)) if (mo2 := getattr(ctx, "mo2", None)) is not None else {}
    if foreign := {i for i, p in enumerate(sc.parsed) if p["mod"] != GAME_LABEL and is_foreign_generator_output(p["name"], p["mod"], owners)}:
        for idx, g in candidates.values():
            if idx is None and g.get("parsed") in foreign:
                add_skip(refill_skips, g, "generator_output_not_owned")
        candidates = {k: v for k, v in candidates.items() if v[1].get("parsed") not in foreign}
    patch_skip, patch_pos, patch_base = getattr(sc, "patch_skip", None) or set(), {i for i, p in enumerate(sc.parsed) if _is_conflict_patch(p)}, {}
    if patch_pos:
        patch_base = {k: p["name"] for i, p in enumerate(sc.parsed) if i not in patch_pos and not _is_generated_fill(p) for k in p["record"]["records"]}
        patch_gaps = {(g["origin"], g["object_id"], g["subrecord"], g["n"]): (i, g) for i, g in enumerate(sc.gaps) if g["surface"] == "plugin_text" and g.get("parsed") in patch_pos}
        kept = {}
        for ck, (idx, g) in candidates.items():
            if (g["origin"], g["object_id"]) in patch_skip and g.get("parsed") not in patch_pos:
                skipped["conflict_patch_wins"] += 1
                if idx is None:
                    add_skip(refill_skips, g, "conflict patch wins the record")
                if ck in patch_gaps:
                    kept[ck] = patch_gaps[ck]
            else:
                kept[ck] = (idx, g)
        candidates = kept
    for idx, gap in candidates.values():
        if gap.get("class") == "JA":
            hit = ja_hits.get((str(gap["origin"]).casefold(), gap["object_id"], gap["subrecord"], gap["n"]))
            if gap.get("string_id") is not None or hit is None or gap["text"] not in hit:
                add_skip(ja_skips, gap, "japanese source in a localized STRINGS table is not filled" if gap.get("string_id") is not None else ("no japanese-source translation at this field" if hit is None else "japanese source text changed"))
            else:
                by_plugin[gap["parsed"]].append((None, {**gap, "positional": True, "japanese_source": True}, hit[gap["text"]]))
                ja_emitted.append(gap)
            continue
        if (cht := usable.get(gap["text"])) is not None:
            if not (sc.parsed[gap["parsed"]]["record"]["localized"] and gap.get("string_id") is not None):
                by_plugin[gap["parsed"]].append((idx, gap, cht))
                if idx is None:
                    refill_emitted.append(gap)
            continue
        hit = positional.get((gap["plugin"].casefold(), gap["record"], gap["origin"], gap["object_id"], gap["subrecord"], gap["n"]))
        if hit is None and gap.get("parsed") in patch_pos and (holder := patch_base.get((gap["origin"], gap["object_id"]))):
            hit = positional.get((holder.casefold(), gap["record"], gap["origin"], gap["object_id"], gap["subrecord"], gap["n"]))
        if hit is None and gap.get("string_id") is None and (kept := receipt_hits.get((gap["plugin"].casefold(), gap["origin"], gap["object_id"], gap["subrecord"], gap["n"]))) is not None:
            if kept[0] == gap["text"]:
                hit = kept
                receipt_stats["used"] += 1
                receipt_stats["by_plugin"][gap["plugin"]] += 1
            else:
                receipt_stats["rejected"]["source English changed"] += 1
        if hit and hit[0] == gap["text"] and gap.get("string_id") is None:
            reused = owner_terms.apply(hit[0], hit[1])
            if prob := (reuse_problem(hit[0], reused) or _t6a_problem(ctx, gap, reused)):
                receipt_stats["rejected"][prob] += 1
                if idx is not None:
                    skipped["no_dictionary_entry"] += 1
                else:
                    add_skip(refill_skips, gap, "refill: positional translation rejected: " + prob)
            else:
                by_plugin[gap["parsed"]].append((idx, {**gap, "positional": True}, reused))
                if idx is None:
                    refill_emitted.append(gap)
        elif idx is not None:
            skipped["no_dictionary_entry"] += 1
        else:
            add_skip(refill_skips, gap, "refill: no dictionary, harvested, positional or receipt translation for the winner's text")
    winners, order, win_cache = getattr(sc, "fill_record_winners", sc.record_winners), [p["name"] for p in sc.parsed if not _is_generated_fill(p)], {}
    def one(pos, items, force=()):
        res = _fill_one(sc.parsed[pos], items, winners, load_order=order, winning_cache=win_cache, localized_lookup=sc.strings.lookup, dictionary=usable, force=force)
        res["items"] = items
        return sc.parsed[pos], res
    built = [one(pos, it) for pos, it in sorted(by_plugin.items()) if pos not in patch_pos]
    reasserted = (set().union(*(b["parent_keys"] for _, b in built)) if built else set()) & patch_skip
    for pos in sorted(patch_pos):
        force = {k for k in reasserted if k in sc.parsed[pos]["record"]["records"]}
        if by_plugin.get(pos) or force:
            built.append(one(pos, by_plugin.get(pos, []), force))
            if miss := force - built[-1][1]["keys"]:
                raise ValueError("conflict patch fill could not re-assert " + ", ".join(f"{o}:{i:06X}" for o, i in sorted(miss)))
    if miss := reasserted - (set().union(*(sc.parsed[p]["record"]["records"] for p in patch_pos)) if patch_pos else set()):
        raise ValueError("conflict patch fill could not re-assert " + ", ".join(f"{o}:{i:06X}" for o, i in sorted(miss)))
    refusals = defaultdict(list)
    for p, b in built:
        skipped["records"].extend(b["skipped"])
        for e in b["skipped"]:
            if e.get("formid") or e.get("plugin"):
                refusals[(p["name"].casefold(), e.get("formid"))].append(e["reason"])
    loaded, kept_built = {p["name"].casefold() for p in sc.parsed if not _is_generated_fill(p)} | {m.casefold() for m in BASE_MASTERS}, []
    for p, b in built:
        if (absent := [m for m in b.get("masters", ()) if m.casefold() not in loaded]) and b["records"] and not _is_conflict_patch(p):
            rsn = "fill master inactive or absent: " + ", ".join(absent)
            skipped["records"].append({"plugin": p["name"], "mod": p["mod"], "reason": rsn})
            refusals[(p["name"].casefold(), None)].append(rsn)
        else:
            kept_built.append((p, b))
    emitted_keys = {(p["path"], k) for p, b in kept_built for k in b["keys"]}
    def refusal_msg(gap, default):
        pn = sc.parsed[gap["parsed"]]["name"].casefold()
        return "; ".join(dict.fromkeys(r)) if (r := refusals.get((pn, gap["formid"]), ()) or refusals.get((pn, None), ())) else default
    for lst, emitted, msg in ((refill_skips, refill_emitted, "refill record not emitted despite a translation"),
                              (ja_skips, ja_emitted, "japanese-source record not emitted despite a translation")):
        for g in emitted:
            if (sc.parsed[g["parsed"]]["path"], (g["origin"], g["object_id"])) not in emitted_keys:
                add_skip(lst, g, refusal_msg(g, msg))
    built = [(p, b) for p, b in kept_built if b["records"]]
    resources, files, filled, receipt_fills = _resource_fills(sc, usable), [], set(), {}
    validated_targets = {"plugin_text": {}, "localized_strings": {}, "translation_txt": {}, "mcm_config": {}}
    if built:
        out_path.parent.mkdir(parents=True, exist_ok=True)
    for plugin, b in built:
        target = out_path if len(built) == 1 else out_path.with_name(f"{out_path.stem} - {Path(plugin['name']).stem}{out_path.suffix}")
        target.write_bytes(b["data"])
        receipt_fills[target.name] = {"sha256": sha256_bytes(b["data"]), "entries": [
            [plugin["name"], g["origin"], g["object_id"], g["subrecord"], g["n"], g["text"], cht]
            for _, g, cht in b.get("items", ()) if g.get("positional") and not g.get("japanese_source") and (g["origin"], g["object_id"]) in b["keys"]]}
        actual = {(o, i, s, n): decode_text(v) for o, i, _r, s, n, v in read_plugin_text(target)["texts"] if not isinstance(v, int)}
        for ident, pair in b["validated_targets"].items():
            if actual.get(ident) != pair[1]:
                raise ValueError(f"fill replacement did not round-trip: {plugin['name']} {ident[0]}:{ident[1]:06X} {ident[2]}.{ident[3]}")
            validated_targets["plugin_text"][ident] = pair
        filled |= b["filled"]
        files.append({"path": str(target), "source": plugin["name"], "source_mod": plugin["mod"], "records": b["records"], "strings": b["strings"], "masters": b["masters"]})
    if receipt_fills:
        (out_path.parent / SOURCE_RECEIPT_NAME).write_text(json.dumps({"schema": SOURCE_RECEIPT_SCHEMA, "fills": receipt_fills}, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    resource_files, changes = [], {}
    for res in resources:
        rel, info, data, changed, src_data = (*res, None) if len(res) == 4 else res
        if info["surface"] in ("localized_strings", "translation_txt", "mcm_config"):
            validated_targets[info["surface"]].update(_validated_resource_targets(rel, info, data, changed, usable, src_data))
        target = out_path.parent / info["relative"]
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        resource_files.append({**info, "path": str(target)})
        changes[rel] = changed
    for idx, gap in enumerate(sc.gaps):
        rel, key = (gap["plugin"], gap["formid"]) if gap["surface"] == "translation_txt" else ((gap["plugin"], gap["text"]) if gap["surface"] == "mcm_config" else (gap.get("strings_path"), gap.get("string_id")))
        if key in changes.get(rel, {}) and (usable.get(gap["text"]) == changes[rel][key] or (gap["text"] in usable and _owner_fold(usable[gap["text"]]) == _owner_fold(changes[rel][key]))):
            filled.add(idx)
    counts = {"plugin_text": sum(f["strings"] for f in files), "translation_txt": 0, "localized_strings": 0}
    for res in resource_files:
        counts[res["surface"]] = counts.get(res["surface"], 0) + res["strings"]
    rej_by_text = {r["en"]: r["reason"] for r in rejected}
    skipped_gaps, reasons, by_mod = [], defaultdict(int), defaultdict(lambda: defaultdict(int))
    for idx, gap in enumerate(sc.gaps):
        if idx not in filled:
            txt = gap["text"]
            rsn = ("generator_output_not_owned" if gap["surface"] == "plugin_text" and gap.get("parsed") in foreign else
                   ("resource not emitted or source text mismatch" if gap["surface"] != "plugin_text" else
                    "localized STRINGS resource not emitted or ID missing" if gap.get("string_id") is not None else
                    refusal_msg(gap, "plugin record not emitted despite usable dictionary")) if txt in usable else
                   f"dictionary rejected: {rej_by_text[txt]}" if txt in rej_by_text else "no_dictionary_entry")
            skipped_gaps.append({k: gap.get(k) for k in ("mod", "plugin", "formid", "record", "subrecord", "n", "surface", "text", "string_id", "strings_path")} | {"reason": rsn})
            reasons[rsn] += 1
            by_mod[gap["mod"]][rsn] += 1
    for it in (*refill_skips, *ja_skips):
        reasons[it["reason"]] += 1
    skipped.update({"gaps": skipped_gaps, "refill": refill_skips,
        "receipt_reuse": {"receipts": receipt_stats["receipts"], "used": receipt_stats["used"], "by_plugin": dict(sorted(receipt_stats["by_plugin"].items())), "rejected": dict(sorted(receipt_stats["rejected"].items()))},
        "japanese_source": {"gaps": ja_skips, "rejected_entries": ja_rejected, "emitted": len(ja_emitted) - sum(1 for it in ja_skips if it["reason"].startswith("japanese-source record not emitted"))},
        "by_reason": dict(sorted(reasons.items())), "by_mod": {n: dict(sorted(c.items())) for n, c in sorted(by_mod.items())},
        "owner_terms": list(getattr(sc, "owner_term_skips", ())), "localized": dict(skipped["localized"]), "unsupported_record": dict(skipped["unsupported_record"]),
    })
    return {"files": files, "resource_files": resource_files, "surface_strings": counts, "strings": sum(counts.values()),
            "records": sum(f["records"] for f in files), "skipped": skipped, "rejected_entries": rejected,
            "filled": filled, "validated_targets": validated_targets, "scan": sc}
_PROTECTED = re.compile(r"<[^>]*>|%[-+#0-9.]*[a-zA-Z%]|\$[A-Za-z_][A-Za-z0-9_]*|\{[0-9]+\}|[0-9]+(?:\.[0-9]+)?")
_WORD, _MAX_TERM_WORDS = re.compile(r"[A-Za-z0-9']+"), 8
_GLOSSARY_STOPWORDS = frozenset(("a an the i me my mine myself we us our ours ourselves you your yours yourself yourselves he him his himself she her hers herself it its itself they them their theirs themselves this these that those who whom whose whoever what which whatever whichever someone anyone everyone nobody somebody anybody everybody something anything everything nothing each every either neither both all any some none few many much more most another other others such several enough less little of in on at to for from with by as into onto upon out off up down over under above below across through between among around about along against beside besides behind beyond before after during since until till within without toward towards throughout underneath and or but nor yet if than then because although though unless while whereas whether so lest am is are was were be been being do does did doing done have has had having can could may might must shall should will would not no yes oh ah uh um hmm hey hi okay ok oops alas aye").split())
def is_glossary_stopword(term):
    return isinstance(term, str) and term.strip().rstrip(".,!?;:…'\"’”)]}").casefold() in _GLOSSARY_STOPWORDS
def protected_tokens(text):
    return sorted(_PROTECTED.findall(text)), text.count("\n")
def source_class(text):
    return "JA" if isinstance(text, str) and _KANA.search(text) else classify_source(text)
def batch_problems(source, translation, *, english_words=()):
    if isinstance(translation, str) and _KANA.search(translation):
        return "value contains kana (Japanese text is not Chinese)"
    if classify(translation) != "CHT" and not (source == translation and protected_only_source(source, english_words=english_words)):
        return "value is not Traditional Chinese"
    return "tags, placeholders, numbers or line breaks differ" if protected_tokens(source) != protected_tokens(translation) else None
_CORPUS_NONPROSE = re.compile(r"(?i)<[^>]*>|https?://[^\s<>\"']+|\bwww\.[^\s<>\"']+|\b(?:img|image|icon|path|file):[^\s<>\"']+|(?<!\w)[A-Za-z]:[\\/][^\s<>\"']+|(?<!\w)[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)+(?:[/\\][^\s<>\"']*)?|(?<!\w)[A-Za-z0-9_-]+(?:[/\\][A-Za-z0-9_.-]+)+")
def corpus_case_counts(texts, counts=None):
    counts = {} if counts is None else counts
    for txt in texts:
        if isinstance(txt, str):
            clean = _CORPUS_NONPROSE.sub(lambda m: " " * len(m.group()), txt)
            for tok in _WORD.finditer(clean):
                w, k = tok.group(), tok.group().casefold()
                if w.islower():
                    counts.setdefault(k, [0, 0])[0] += 1
                elif w[:1].isupper() and (pfx := clean[:tok.start()].rstrip(" \t")) and pfx[-1] not in ".!?…\n\r\"'“”‘’<>:)]}":
                    counts.setdefault(k, [0, 0])[1] += 1
    return counts
def lowercase_corpus_words(texts):
    return {k for k, (low, _cap) in corpus_case_counts(texts).items() if low}
def is_enforced_glossary_term(term, lowercase_words=()):
    return bool(isinstance(term, str) and not is_glossary_stopword(term) and (words := _WORD.findall(term)) and (len(words) != 1 or words[0].casefold() not in lowercase_words))
_GLOSSARY_EN_ENDINGS, _GLOSSARY_ZH_SENTENCE = (".", "?", "!", "…"), frozenset("。？！；，…")
_HTML_TAG_RE = re.compile(r"<[^>]*>")
_GLOSSARY_MISS = object()
_GLOSSARY_ENTRY_CACHE: dict[tuple, dict] = {}
@lru_cache(maxsize=32)
def _mainland_re(terms):
    return re.compile("|".join(parts)) if (parts := [re.escape(t) for t in terms if t]) else None
def glossary_ambiguous_keys(entries, official_ambiguous=(), chosen_keys=()):
    seen, collisions = {}, set()
    for en, zh in entries.items():
        if isinstance(en, str) and isinstance(zh, str):
            if (prev := seen.get(k := en.casefold())) is None:
                seen[k] = zh
            elif prev != zh:
                collisions.add(k)
    return frozenset(collisions | ({e.casefold() for e in official_ambiguous if isinstance(e, str)} - {e.casefold() for e in chosen_keys if isinstance(e, str)}))
def glossary_term_value(en, zh, *, lowercase_words=(), ambiguous_keys=(), mainland_terms=()):
    if not (isinstance(zh, str) and zh and is_enforced_glossary_term(en, lowercase_words)):
        return None
    words, mre = _WORD.findall(en), _mainland_re(tuple(mainland_terms))
    if not words or len(words) > 4 or en.rstrip().endswith(_GLOSSARY_EN_ENDINGS) or any(m in zh for m in _GLOSSARY_ZH_SENTENCE) or en.casefold() in ambiguous_keys or (mre is not None and mre.search(zh) is not None):
        return None
    disp = _HTML_TAG_RE.sub("", zh) if "<" in zh else zh
    return None if len("".join(disp.split())) > max(10, 4 * len(words) + 6) else zh
class _GlossaryIndex(dict):
    def __init__(self):
        super().__init__()
        self.forms = {}
_REAL_GLOSSARY_TERM_VALUE, _REAL_IS_ENFORCED_GLOSSARY_TERM, _REAL_IS_GLOSSARY_STOPWORD = glossary_term_value, is_enforced_glossary_term, is_glossary_stopword
def _add_glossary_fallback(index, en, cht, limit_words, lowercase_words, blocked, mainland_terms):
    if 0 < len(words := _WORD.findall(en)) <= limit_words and len(en) <= 80 and en.strip() == en and "{" not in en and "{" not in cht and glossary_term_value(en, cht, lowercase_words=lowercase_words, ambiguous_keys=blocked, mainland_terms=mainland_terms) is not None:
        if index.setdefault(key := " ".join(w.casefold() for w in words), (en, cht))[1] == cht and en not in (v := index.forms.setdefault(key, [])):
            v.append(en)
def glossary_index(entries, limit_words=_MAX_TERM_WORDS, *, lowercase_words=(), ambiguous_keys=(), mainland_terms=()):
    blocked, index = glossary_ambiguous_keys(entries, ambiguous_keys), _GlossaryIndex()
    if glossary_term_value is _REAL_GLOSSARY_TERM_VALUE and is_enforced_glossary_term is _REAL_IS_ENFORCED_GLOSSARY_TERM and is_glossary_stopword is _REAL_IS_GLOSSARY_STOPWORD and isinstance(limit_words, int):
        mterms = tuple(mainland_terms)
        lc_set = lowercase_words if isinstance(lowercase_words, (set, frozenset)) else frozenset(lowercase_words)
        if (cache := _GLOSSARY_ENTRY_CACHE.get(mterms)) is None:
            if len(_GLOSSARY_ENTRY_CACHE) >= 16:
                _GLOSSARY_ENTRY_CACHE.pop(next(iter(_GLOSSARY_ENTRY_CACHE)))
            cache = _GLOSSARY_ENTRY_CACHE[mterms] = {}
        mre, miss = _mainland_re(mterms), _GLOSSARY_MISS
        for en, cht in entries.items():
            if not (isinstance(en, str) and isinstance(cht, str)):
                _add_glossary_fallback(index, en, cht, limit_words, lowercase_words, blocked, mainland_terms)
                continue
            if (cached := cache.get(pair := (en, cht), miss)) is miss:
                words = _WORD.findall(en)
                nwords = len(words)
                if not words or nwords > 4 or len(en) > 80 or not cht or en.strip() != en or "{" in en or "{" in cht or is_glossary_stopword(en) or en.rstrip().endswith(_GLOSSARY_EN_ENDINGS) or any(m in cht for m in _GLOSSARY_ZH_SENTENCE) or (mre is not None and mre.search(cht) is not None):
                    cached = None
                else:
                    disp = _HTML_TAG_RE.sub("", cht) if "<" in cht else cht
                    cached = None if len("".join(disp.split())) > max(10, 4 * nwords + 6) else (nwords, words[0].casefold() if nwords == 1 else None, " ".join(w.casefold() for w in words), en.casefold())
                if len(cache) < 200000:
                    cache[pair] = cached
            if cached is not None and cached[0] <= limit_words and (cached[1] is None or cached[1] not in lc_set) and cached[3] not in blocked:
                if index.setdefault(key := cached[2], pair)[1] == cht and en not in (v := index.forms.setdefault(key, [])):
                    v.append(en)
        return index
    for en, cht in entries.items():
        _add_glossary_fallback(index, en, cht, limit_words, lowercase_words, blocked, mainland_terms)
    return index
_GLOSSARY_HIDDEN = re.compile(r"<[^>]*>|\[[^\]]*\]|%(?:[0-9]+\$)?[-+#0-9.]*[A-Za-z%]|\$[A-Za-z_][A-Za-z0-9_]*|\{[0-9]+\}")
_SCRIPT_FONT_FACES = frozenset(("magescriptfont", "dwemerfont", "daedricfont", "falmerfont", "dragonfont"))
_SOURCE_TAG, _FONT_FACE = re.compile(r"<!--.*?-->|<[^>]*>", re.DOTALL), re.compile(r"""\bface\s*=\s*(['"])\$([A-Za-z]+Font)\1""", re.I)
_KEEP_CODES = frozenset(("NOTUSED", "PDGAXP", "PLAYSTATION", "OohQ", "Th", "ARMR", "BFCO", "FEC", "MCE", "RIT", "XBOW", "XBOX", "ZAP", "HUD"))
_KEEP_SOURCE_BRACKET, _KEEP_BOOK_TAG = re.compile(r"\[([A-Za-z0-9_/-]+)\]\Z"), re.compile(r"\[pagebreak\]|<\s*/?\s*(?:font|p|br|b|i|u|div|span|center|strong|em|img|hr)\b[^>]*>", re.I)
@lru_cache(maxsize=1)
def _keep_source_dictionary_words():
    words = set(_GLOSSARY_STOPWORDS) | set(("sky junk iron sword armor armour bow blade blades load heavy dummy vanilla sack vile maul conditioning inhale shout shouts spell dragon attack press start save cancel open close play yes no hello world word words item items name names page light dark water fire steel gold silver stone music temp teleport").split())
    if isinstance(ent := (read_json_or(ROOT / "config/cht-dictionary.json", {}) or {}).get("entries"), dict):
        words.update(k.casefold() for k in ent if isinstance(k, str) and re.fullmatch(r"[A-Za-z]{2,}", k))
    return frozenset(words)
def _script_font_only_source(text):
    if not isinstance(text, str) or "<font" not in text.casefold():
        return False
    active, prev, letters = [], 0, False
    for tag in _SOURCE_TAG.finditer(text):
        if any(c.isalpha() for c in text[prev:tag.start()]):
            if not active or not active[-1]:
                return False
            letters = True
        mk = tag.group()
        if re.match(r"<\s*/\s*font\b", mk, re.I):
            if not active:
                return False
            active.pop()
        elif re.match(r"<\s*font\b", mk, re.I):
            active.append((f.group(2).casefold() in _SCRIPT_FONT_FACES) if (f := _FONT_FACE.search(mk)) else (active[-1] if active and "face" not in mk.casefold() else False))
        prev = tag.end()
    return bool(active and active[-1]) if any(c.isalpha() for c in text[prev:]) else letters
def keep_source_reason(text, *, english_words=()):
    if _script_font_only_source(text):
        return "cipher script text (Dwemer, Daedric, Falmer, Dragon or mage font)"
    if not isinstance(text, str):
        return None
    if bm := _KEEP_SOURCE_BRACKET.fullmatch(text):
        tok, parts = bm.group(1), bm.group(1).split("-")
        if re.fullmatch(r"/[A-Za-z_][A-Za-z0-9_-]*/|(?:is|has)[A-Z][A-Za-z0-9_]*|[a-z][A-Za-z0-9_]*[A-Z][A-Za-z0-9_]*", tok) or (len(parts) > 1 and all(re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", p) for p in parts) and any(re.search(r"[a-z][A-Z]|[0-9]|_", p) for p in parts)):
            return "technical id (animation or keyword tag)"
    if _KEEP_BOOK_TAG.search(text) and (vp := "".join(_KEEP_BOOK_TAG.sub("", text).split())) and all(unicodedata.category(c).startswith("P") for c in vp):
        return "format token (book markup around punctuation only)"
    vis = _GLOSSARY_HIDDEN.sub(" ", text).strip()
    if not vis or len("".join(vis.split())) > 12 or not re.fullmatch(r"[A-Za-z0-9]+(?:[ \t-]+[A-Za-z0-9]+)*", vis):
        return None
    if vis == "CBBE 3BA":
        return "technical id (body mesh code)"
    if (len(vis) == 1 and vis.isupper()) or re.fullmatch(r"[IVXLCDM]{1,7}", vis):
        return "format token (single letter or roman numeral)"
    words = re.findall(r"[A-Za-z]+", vis)
    if any(len(w) > 1 and w.islower() for w in words):
        return None
    ordinary = _keep_source_dictionary_words()
    corpus = english_words if isinstance(english_words, (set, frozenset)) else frozenset(w.casefold() for w in english_words if isinstance(w, str))
    if any(w not in _KEEP_CODES and (w.casefold() in ordinary or w.casefold() in corpus) for w in words):
        return None
    coded = bool(re.search(r"[0-9-]", vis))
    return "technical id (acronym or product code)" if all(
        w in _KEEP_CODES or (w.isupper() and (len(w) <= 2 or (len(w) <= 4 and (coded or not any(c in "AEIOUY" for c in w)))))
        or (sum(c.isupper() for c in w) >= 3 and any(c.islower() for c in w) and re.fullmatch(r"(?:[A-Z][a-z]?){3,6}", w)) for w in words) else None
def keep_source_text(text, *, english_words=()):
    return keep_source_reason(text, english_words=english_words) is not None
def protected_only_source(text, *, english_words=()):
    return isinstance(text, str) and ((_GLOSSARY_HIDDEN.search(text) is not None and all(re.search(r"[A-Za-z]", s) is None for s in _glossary_visible_segments(text))) or keep_source_text(text, english_words=english_words))
def _glossary_visible_segments(text):
    prev = 0
    for m in _GLOSSARY_HIDDEN.finditer(text):
        if prev < m.start():
            yield text[prev:m.start()]
        prev = m.end()
    if prev < len(text):
        yield text[prev:]
_GLOSSARY_CONTEXT_PATTERNS = {k: tuple(re.compile(e, re.I) for e in v) for k, v in {
    "iron": (r"\bIron Maiden\b", r"\bMeteoric Iron\b", r"\bAtronach Iron\b", r"\bIron Hearts\b", r"\bHot Iron\b", r"\bIron as Tribute\b"),
    "load": (r"\bHeavy[- ]Load\b", r"\bHowl Load\b"), "dummy": (r"\b(?:Animal Strength|Animal Vitality|Totem Blessing) Dummy\b", r"\bDummy Ability\b"),
    "vanilla": (r"\bVanilla (?:Cake|Extract|Bean|Powder|Icing|Cream)\b", r"\bChocolate Vanilla\b", r"\bExtract from Vanilla Plant\b", r"\b(?:tsp|teaspoons?|cups?)\s+(?:of\s+)?Vanilla\b"),
    "sack": (r"\bSack of Flour\b",), "bow": (r"\bBow down\b",), "the pale": (r"\bthe Pale Lady\b",), "shouts": (r"\bShouts from\b",),
    "vile": (r"(?:^|[.!?…]\s+)Vile[.!?…]",), "maul": (r"\bSpiked Maul\b",), "conditioning": (r"\bConditioning Kit\b",), "blades": (r"\bBlades of Akatosh\b",), "inhale": (r"\(\s*Inhale\s*\)",),
}.items()}
def glossary_context_advisory(source, term):
    words = _WORD.findall(term) if isinstance(source, str) and isinstance(term, str) else ()
    if not words or not (contexts := _GLOSSARY_CONTEXT_PATTERNS.get(" ".join(w.casefold() for w in words))):
        return False
    find, seen = re.compile(r"(?<![A-Za-z0-9_])" + r"\s+".join(map(re.escape, words)) + r"(?![A-Za-z0-9_])", re.I), False
    for seg in _glossary_visible_segments(source):
        for m in find.finditer(seg):
            seen = True
            if not any(c.start() <= m.start() and m.end() <= c.end() for p in contexts for c in p.finditer(seg)):
                return False
    return seen
def glossary_term_occurs(text, term, surface_forms=()):
    if not (isinstance(text, str) and isinstance(term, str) and term):
        return False
    vis = tuple(_glossary_visible_segments(text))
    return any(isinstance(f, str) and f and not (len(toks := _WORD.findall(f)) == 1 and toks[0].islower())
               and any(re.search(r"(?<!\w)(?<![A-Za-z]-)" + re.escape(f) + r"(?!\w)(?!-[A-Za-z])", p) for p in vis) for f in (term, *surface_forms))
def _glossary_surface_at(segment, start, end, forms):
    if ((start and (segment[start - 1].isalnum() or segment[start - 1] == "_")) or (end < len(segment) and (segment[end].isalnum() or segment[end] == "_"))
            or (start >= 2 and segment[start - 1] == "-" and segment[start - 2].isalpha()) or (end + 1 < len(segment) and segment[end] == "-" and segment[end + 1].isalpha())):
        return None
    surf = segment[start:end]
    return next((f for f in forms if f == surf and (w := _WORD.findall(f)) and not (len(w) == 1 and w[0].islower())), None)
def glossary_hits(text, index, limit=14):
    hits, seen_keys = [], set()
    for seg in _glossary_visible_segments(text):
        words = list(_WORD.finditer(seg))
        taken = [False] * len(words)
        for sz in range(min(_MAX_TERM_WORDS, len(words)), 0, -1):
            for st in range(len(words) - sz + 1):
                if any(taken[st:st + sz]) or (surf := " ".join(m.group().casefold() for m in words[st:st + sz])) in seen_keys:
                    continue
                if not (found := index.get(surf)) or is_glossary_stopword(found[0]):
                    continue
                if (matched := _glossary_surface_at(seg, words[st].start(), words[st + sz - 1].end(), getattr(index, "forms", {}).get(surf, (found[0],)))) is None or text.strip().casefold() == found[0].casefold() or glossary_context_advisory(text, matched):
                    continue
                hits.append([matched, found[1]])
                seen_keys.add(surf)
                taken[st:st + sz] = [True] * sz
                if len(hits) >= limit:
                    return hits
    return hits
_GLOSSARY_SUPPORT_CACHE = {}
def _glossary_support_copy(ev):
    return {k: (v.copy() if isinstance(v, dict) else list(v) if isinstance(v, list) else v) for k, v in ev.items()}
def glossary_supported_keys(index, known_pairs, authoritative_keys=(), min_contexts=3, consensus_pct=60, *, official_keys=(), case_counts=None):
    trusted = {" ".join(w.casefold() for w in _WORD.findall(en)) for en in authoritative_keys if isinstance(en, str)}
    official_pairs, off_keys = (official_keys if isinstance(official_keys, dict) else {}), frozenset(" ".join(w.casefold() for w in _WORD.findall(en)) for en in official_keys if isinstance(en, str))
    case_counts, h = (case_counts if isinstance(case_counts, dict) else {}), hashlib.sha256()
    def put(*vals):
        for v in vals:
            h.update(len(b := str(v).encode("utf-8")).to_bytes(4, "big") + b)
    put("support.v3.value-core.official-or-combined", min_contexts, consensus_pct)
    for tag, seq in (("reviewed", sorted(trusted)), ("official", sorted(off_keys))):
        for k in seq:
            put(tag, k)
    for k, (en, zh) in sorted(index.items()):
        put("term", k, en, zh, *(x for f in getattr(index, "forms", {}).get(k, ()) for x in ("form", f)), *(("caps", k, repr(case_counts.get(k))) if k in off_keys else ()))
    for tag, sm in (("pair", known_pairs), ("official-pair", official_pairs)):
        for en, zh in sorted(sm.items()):
            if isinstance(en, str) and isinstance(zh, str):
                put(tag, en, zh)
    if (cached := _GLOSSARY_SUPPORT_CACHE.get(ckey := h.digest())) is not None:
        return set(cached[0]), _glossary_support_copy(cached[1])
    vals, off_vals, tot, agr, off_tot, off_agr = defaultdict(list), defaultdict(list), defaultdict(int), defaultdict(int), defaultdict(int), defaultdict(int)
    forms, max_w = getattr(index, "forms", {}), max((len(k.split(" ")) for k in index), default=0)
    for en, zh in known_pairs.items():
        if not (isinstance(en, str) and isinstance(zh, str)):
            continue
        obs = set()
        for seg in _glossary_visible_segments(en):
            words = list(_WORD.finditer(seg))
            for st in range(len(words)):
                part = []
                for ln in range(1, min(max_w, len(words) - st) + 1):
                    part.append(words[st + ln - 1].group().casefold())
                    if (k := " ".join(part)) in index and k not in obs and en.casefold() != index[k][0].casefold() and _glossary_surface_at(seg, words[st].start(), words[st + ln - 1].end(), forms.get(k, (index[k][0],))) is not None:
                        obs.add(k)
        is_off = en in official_pairs and official_pairs[en] == zh
        for k in obs:
            full = index[k][1]
            vals[k].append(zh)
            tot[k] += 1
            agr[k] += full in zh
            if is_off:
                off_vals[k].append(zh)
                off_tot[k] += 1
                off_agr[k] += full in zh
    def passes(c, m):
        return c >= min_contexts and m * 100 >= c * consensus_pct
    supported, enforced_values, basis = set(), {}, {}
    for k, (_en, full) in index.items():
        if (n := tot[k]) < min_contexts:
            if k in trusted:
                supported.add(k)
                enforced_values[k], basis[k] = full, "reviewed-no-evidence"
            continue
        chosen, why = (full, "official-full") if passes(off_tot[k], off_agr[k]) else ((full, "combined-full") if passes(n, agr[k]) else (None, None))
        if chosen is None:
            for ln in range(len(full) - 1, 1, -1):
                core = full[:ln]
                if all(0x3400 <= ord(c) <= 0x9fff or 0xf900 <= ord(c) <= 0xfaff or 0x20000 <= ord(c) <= 0x2ebef for c in core):
                    if passes(off_tot[k], sum(core in t for t in off_vals[k])):
                        chosen, why = core, "official-core"
                        break
                    if passes(n, sum(core in t for t in vals[k])):
                        chosen, why = core, "combined-core"
                        break
        if chosen is not None:
            supported.add(k)
            enforced_values[k], basis[k] = chosen, why
    ev = {"tested": len(index), "supported": len(supported), "total": dict(tot), "agree": dict(agr), "official_total": dict(off_tot), "official_agree": dict(off_agr), "enforced_values": enforced_values, "basis": basis}
    _GLOSSARY_SUPPORT_CACHE.clear()
    _GLOSSARY_SUPPORT_CACHE[ckey] = (frozenset(supported), _glossary_support_copy(ev))
    return supported, ev
def glossary_filter_supported(index, supported, enforced_values=None):
    ev, sel = enforced_values or {}, _GlossaryIndex()
    for k, pair in index.items():
        if k in supported:
            sel[k] = (pair[0], ev.get(k, pair[1]))
            if k in index.forms:
                sel.forms[k] = list(index.forms[k])
    return sel
def todo_batches(sc, known=(), skip_mods=(), size=300, index=None, include_kept_source=False, english_words=()):
    known, skip_mods, items = set(known), tuple(skip_mods), {}
    for gap in sc.gaps:
        if (txt := gap["text"]) in known or (not include_kept_source and keep_source_text(txt, english_words=english_words)) or (skip_mods and gap["mod"].startswith(skip_mods)):
            continue
        rank = 1 if gap["surface"] != "plugin_text" else (2 if sc.parsed[gap["parsed"]]["record"]["localized"] else 0)
        it = items.setdefault(txt, {"en": txt, "count": 0, "class": gap["class"], "where": f"{gap['record']}.{gap['subrecord']} {gap['plugin']}", "rank": rank})
        it["count"] += 1
        it["rank"] = min(it["rank"], rank)
    ordered = sorted(items.values(), key=lambda i: (i["rank"], -i["count"], i["en"]))
    for it in ordered:
        it["terms"] = glossary_hits(it["en"], index) if index and it["class"] == "EN" else []
    return [ordered[i:i + size] for i in range(0, len(ordered), size)]
def merge_batch(batch, answers, dictionary):
    wanted, added, problems = {it["en"] for it in batch}, 0, []
    for en, cht in answers.items():
        if rsn := ("not in this batch" if en not in wanted else batch_problems(en, cht)):
            problems.append({"en": en, "cht": cht, "reason": rsn})
        else:
            added += en not in dictionary
            dictionary[en] = cht
    return {"added": added, "problems": problems}
def save_dictionary(path, entries):
    path = Path(path)
    existing = json.loads(path.read_text(encoding="utf-8-sig")) if path.is_file() else {}
    existing["entries"] = dict(sorted(entries.items()))
    existing.setdefault("schema", "modops.cht-dictionary.v1")
    path.write_text(json.dumps(existing, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
def cht_todo(sc, filled=(), dictionary=None, *, excluded_texts=(), english_words=()):
    dictionary, filled, excluded_texts = dictionary or {}, set(filled), set(excluded_texts)
    excluded, surfaces, mod_surfaces, kept_source, kept_where, mods = defaultdict(int), defaultdict(int), defaultdict(lambda: defaultdict(int)), defaultdict(int), {}, defaultdict(dict)
    for idx, gap in enumerate(sc.gaps):
        if idx in filled or gap["class"] not in ("EN", "CHS"):
            continue
        txt = gap["text"]
        if rsn := keep_source_reason(txt, english_words=english_words):
            kept_source[txt] += 1
            kept_where.setdefault(txt, {"mods": set(), "reason": rsn})["mods"].add(gap["mod"])
        elif txt in excluded_texts:
            excluded[txt] += 1
        else:
            surf = "localized_strings" if gap.get("string_id") is not None else gap["surface"]
            surfaces[surf] += 1
            mod_surfaces[gap["mod"]][surf] += 1
            entry = mods[gap["mod"]].setdefault(txt, {"text": txt, "count": 0, "class": gap["class"],
                                                      "context": {k: gap[k] for k in ("surface", "plugin", "formid", "record", "subrecord")},
                                                      **({"suggestion": dictionary[txt]} if txt in dictionary else {})})
            entry["count"] += 1
    rows = sorted(({"mod": m, "strings": sum(e["count"] for e in ent), "unique": len(ent), "surfaces": dict(sorted(mod_surfaces[m].items())), "entries": ent}
                   for m, txts in mods.items() for ent in (sorted(txts.values(), key=lambda e: (-e["count"], e["text"])),)),
                  key=lambda r: (-r["unique"], r["mod"].casefold()))
    return {"schema": "modops.cht-todo.v1", "profile": sc.ctx.profile, "strings": sum(r["strings"] for r in rows), "unique": sum(r["unique"] for r in rows),
            "surfaces": dict(sorted(surfaces.items())), "excluded": {"strings": sum(excluded.values()), "unique": len(excluded)},
            "kept_source": {"strings": sum(kept_source.values()), "unique": len(kept_source)},
            "kept_source_entries": [{"text": t, "count": kept_source[t], "reason": kept_where[t]["reason"], "mods": sorted(kept_where[t]["mods"])} for t in sorted(kept_source)],
            "mods": rows}
STALE_RECEIPT, STALE_ERRORS = "modops-cht-stale.json", []
def stale_plugins(profile_dir):
    if not (path := Path(profile_dir) / STALE_RECEIPT).is_file():
        return []
    try:
        return sorted({r["plugin"] for m in json.loads(path.read_text(encoding="utf-8-sig")).get("mods", {}).values()
                       for r in m.get("plugins", ()) if isinstance(r, dict) and isinstance(r.get("plugin"), str)}, key=str.casefold)
    except (OSError, ValueError, AttributeError) as exc:
        STALE_ERRORS.append(f"{STALE_RECEIPT}: {type(exc).__name__}: {exc}")
        return []
def stale_english_counts(sc, plugins, *, english_words=()):
    wanted, keys = {n.casefold(): n for n in plugins}, ("total", "CHT", "left", "left_chs", "kept", "identifiers", "other")
    rows, kept, left, other = {n: dict.fromkeys(keys, 0) for n in wanted.values()}, [], [], []
    for k, cm in sc.plugin_classes.items():
        if k in wanted:
            rows[wanted[k]]["total"], rows[wanted[k]]["CHT"] = sum(cm.values()), cm.get("CHT", 0)
    for k, items in sc.plugin_nonprose.items():
        if k in wanted:
            for it in items:
                if it["class"] == "ID":
                    rows[wanted[k]]["identifiers"] += 1
                    kept.append({**it, "reason": "editor-style identifier (technical id, not prose)"})
                else:
                    rows[wanted[k]]["other"] += 1
                    other.append(it)
    for gap in sc.gaps:
        if gap["surface"] == "plugin_text" and (name := wanted.get(gap["plugin"].casefold())) and gap["class"] in ("EN", "CHS"):
            it = {"plugin": name, **{k: gap[k] for k in ("formid", "record", "subrecord", "class", "text")}}
            if rsn := keep_source_reason(gap["text"], english_words=english_words):
                rows[name]["kept"] += 1
                kept.append({**it, "reason": rsn})
            else:
                rows[name]["left"] += 1
                rows[name]["left_chs"] += gap["class"] == "CHS"
                left.append(it)
    totals = {k: sum(r[k] for r in rows.values()) for k in keys}
    totals["english_after"] = totals["left"] + totals["kept"] + totals["identifiers"]
    return {"plugins": dict(sorted(rows.items(), key=lambda kv: kv[0].casefold())), "totals": totals, "kept": kept, "left": left, "other": other}
def _scan_with_prior_fill(ctx, hand_path):
    src_scan = scan_profile(ctx)
    hand, harvested = load_dictionary(hand_path), harvest_dictionary(src_scan)
    merged = merge_dictionary(hand, harvested["entries"])
    targets = _validated_installed_fill_targets(src_scan, _usable_fill_dictionary(src_scan, merged)[0])
    return (scan_profile(ctx, validated_targets=targets) if any(targets.values()) else src_scan), hand, harvested, merged
def stale_report(ctx, dictionary_path=None, plugins=None):
    hp = Path(dictionary_path) if dictionary_path else (p if (p := ctx.profile_dir / "modops-translate-dictionary.json").is_file() else ROOT / "config/cht-dictionary.json")
    return stale_english_counts(_scan_with_prior_fill(ctx, hp)[0], stale_plugins(ctx.profile_dir) if plugins is None else plugins)
def cht_pipeline_inputs(ctx, dictionary_path=None, scan=None, *, excluded_texts=()):
    sc = scan if scan is not None else _init_scan(ctx)[0]
    paths = {it["path"] for it in sc.visible.values()} | {c["path"] for ch in plugin_copies(sc).values() for c in ch} | {
        Path(dictionary_path) if dictionary_path else ROOT / "config/cht-dictionary.json", Path(__file__),
        Path(__import__("modops_conflicts").__file__), owner_terms.DEFAULT_PATH, Path(owner_terms.__file__),
        JAPANESE_SOURCE_PATH, Path(__import__("modops_closure").__file__), Path(s2twp.__file__),
        ROOT / "config/cht-glossary-overrides.json", ROOT / "config/cht-taiwan-terms.json", ROOT / "config/cht-s2t-ambiguous.json",
        *([bsa] if (g := getattr(ctx, "game", None)) and (bsa := Path(g) / "Data" / "Skyrim - Interface.bsa").is_file() else ()),}
    return {"language": "english", "enabled_low_first": sc.enabled, "active_plugins": active_plugins(ctx.profile_dir), "runtime": sc.runtime,
            "files": {str(p): (hash_file(p) if p.is_file() else None) for p in sorted(paths)},
            "resources": {rel: [{"mod": m, "source": str(s), "sha256": sha256_bytes(s.read_bytes())} for m, s in ch] for rel, ch in sorted(sc.providers.items())},
            "excluded_texts": sorted(set(excluded_texts))}
def cht_pipeline(ctx, out_dir, dictionary_path=None, *, excluded_texts=()):
    out_dir, hand_path = Path(out_dir), (Path(dictionary_path) if dictionary_path else ROOT / "config/cht-dictionary.json")
    out_dir.mkdir(parents=True, exist_ok=True)
    sc, hand, harvested, merged = _scan_with_prior_fill(ctx, hand_path)
    fits, excluded_texts = fit_table(sc), tuple(sorted(set(excluded_texts)))
    inputs = cht_pipeline_inputs(ctx, hand_path, sc, excluded_texts=excluded_texts)
    fill = build_cht_fill(ctx, merged, out_dir / "fill" / FILL_NAME, scan=sc)
    after = scan_profile(ctx, extra=[(Path(f["path"]).name, f["path"]) for f in fill["files"]], extra_resources=[(f["relative"], f["path"]) for f in fill["resource_files"]], validated_targets=fill["validated_targets"])
    before, now, todo = sc.report["overall"], after.report["overall"], cht_todo(after, dictionary=merged, excluded_texts=excluded_texts)
    ck = ("CHT", "CHS", "EN", "ID", "OTHER", "JA", "untranslated", "percent_cht")
    summary = {"schema": "modops.cht-fill.v1", "profile": ctx.profile, "fingerprint": sha256_json(inputs), "inputs": inputs,
        "dictionary": {"hand": len(hand), "harvested": len(harvested["entries"]), "merged": len(merged), "conflicts": len(harvested["conflicts"]),
                       "sources": harvested["sources"], "rejected_entries": fill["rejected_entries"][:50], "rejected_count": len(fill["rejected_entries"])},
        "identifiers": {"skipped": before["ID"], "en_with_identifiers": before["EN"] + before["ID"], "en_without_identifiers": before["EN"]},
        "fill": {**{k: fill[k] for k in ("files", "records", "strings", "resource_files", "surface_strings", "skipped")}, "load_order": "load the whole fill mod and its plugins last"},
        "coverage": {"before": {k: before[k] for k in ck}, "after": {k: now[k] for k in ck}},
        "japanese_source": {"before": sc.report["japanese_source"]["count"], "after": after.report["japanese_source"]["count"], "mods_after": after.report["japanese_source"]["mods"]},
        "todo": {"strings": todo["strings"], "unique": todo["unique"], "mods": len(todo["mods"])},
        "fit": {"rows": len(fits), "match": sum(r["fit"] == "MATCH" for r in fits), "stale": sum(r["fit"] == "STALE" for r in fits), "unknown": sum(r["fit"] == "UNKNOWN" for r in fits)},
    }
    del STALE_ERRORS[:]
    stale = stale_plugins(ctx.profile_dir)
    if STALE_ERRORS:
        summary["stale_cht_error"] = list(STALE_ERRORS)
    if stale:
        cnts = stale_english_counts(after, stale)
        summary["stale_cht"] = {"plugins": cnts["plugins"], "totals": cnts["totals"], "kept": cnts["kept"], "left": cnts["left"][:200]}
    for name, payload in (("cht-fit.json", fits), ("cht-dictionary-harvested.json", {"schema": "modops.cht-dictionary.v1", **harvested}), ("cht-fill-summary.json", summary), ("cht-todo.json", todo)):
        (out_dir / name).write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=False) + "\n", encoding="utf-8", newline="\n")
    summary["scan_after"] = after
    return summary
def render_markdown(report, mod_limit=None):
    o, pct = report["overall"], lambda v: "n/a" if v is None else f"{v:.2f}%"
    lines = ["# Traditional Chinese coverage", "",
        f"Profile `{report['profile']}`: {report['plugins_scanned']} plugins scanned, **{pct(o['percent_cht'])} CHT** ({o['CHT']} CHT, {o['CHS']} CHS, {o['EN']} EN, {o['ID']} editor-style identifiers skipped, {o['OTHER']} other, {o['JA']} Japanese source (kana, never counted as CHT), {o['overridden']} overridden by a later plugin, {o['unresolved']} unresolved string IDs). Untranslated = EN + CHS = **{o['untranslated']}**. Read-only; plugins are never edited.",
        "", "## By surface", "", "| Surface | CHT | CHS | EN | ID | OTHER | Unresolved | % CHT |", "|---|---:|---:|---:|---:|---:|---:|---:|",
        *(f"| {n} | {c['CHT']} | {c['CHS']} | {c['EN']} | {c['ID']} | {c['OTHER']} | {c['unresolved']} | {pct(c['percent_cht'])} |" for n, c in sorted(report["surfaces"].items())),
        "", "## Mods by untranslated strings", "", "| Mod | Untranslated | CHT | CHS | EN | ID | OTHER | % CHT | Plugins |", "|---|---:|---:|---:|---:|---:|---:|---:|---|",
        *(f"| {m['mod']} | {m['untranslated']} | {m['totals']['CHT']} | {m['totals']['CHS']} | {m['totals']['EN']} | {m['totals']['ID']} | {m['totals']['OTHER']} | {pct(m['percent_cht'])} | {', '.join(m['plugins'])} |" for m in report["mods"][:mod_limit]),
        "", "## First untranslated samples", "",]
    for m in report["mods"]:
        if not m["untranslated"]:
            break
        lines.extend([f"### {m['mod']} ({m['untranslated']})", *(f"- `{s['plugin']}` {s['formid']} {s['record']}.{s['subrecord']}: {s['text'].replace('|', '\\|').replace(chr(10), ' ')}" for s in m["samples"][:5]), ""])
    lines.extend(["## Interface translation files", "", "| File | English from | Chinese from | Keys | Missing in Chinese |", "|---|---|---|---:|---:|",
        *(f"| {t['file']} | {t['english_provider']} | {t['chinese_provider'] or '-'} | {t['keys']} | {'-' if t['missing_in_chinese'] is None else t['missing_in_chinese']} |" for t in report["translation_files"]),
        "", "## MCM config.json", "", "| File | Provider | Strings | CJK | `$key` references |", "|---|---|---:|---:|---:|",
        *(f"| {e['file']} | {e['provider']} | {e['strings']} | {e['cjk']} | {e['keyed']} |" for e in report["mcm_configs"]),
        *(["", "## Active plugins with no file found", "", *(f"- {n}" for n in report["active_plugins_not_found"])] if report["active_plugins_not_found"] else []),
        *(["", "## Problems", "", *(f"- {mod}: {p}" for mod, p in probs)] if (probs := [(m["mod"], p) for m in report["mods"] for p in m["problems"]]) else []),
    ])
    return "\n".join(lines) + "\n"
def write_report(report, out_dir):
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    jp, mp = out_dir / "modops-translate.json", out_dir / "modops-translate.md"
    jp.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    mp.write_text(render_markdown(report), encoding="utf-8", newline="\n")
    return jp, mp
def run(args, out_dir=None):
    import modops
    if not (ctx := modops.Context(args)).profile_dir.is_dir():
        raise modops.ModopsError("MO2 profile does not exist")
    report = build_report(ctx)
    _, md_path = write_report(report, out_dir or ctx.profile_dir)
    o = report["overall"]
    print(f"[translate] {report['plugins_scanned']} plugins: {o['percent_cht']}% CHT, {o['untranslated']} untranslated (EN {o['EN']}, CHS {o['CHS']}); {md_path}")
    return 0
def main(argv=None):
    import argparse
    import modops
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("mo2", "game-root", "ini-dir", "backup-dir", "tools-dir", "downloads", "catalog", "out", "fill-dir", "dictionary"):
        parser.add_argument(f"--{name}", default=None)
    parser.add_argument("--profile", required=True)
    parser.add_argument("--stale-report", action="store_true")
    args = parser.parse_args(argv)
    if args.stale_report:
        rep = stale_report(modops.Context(args), args.dictionary)
        if args.out:
            Path(args.out).mkdir(parents=True, exist_ok=True)
            (Path(args.out) / "stale-english.json").write_text(json.dumps(rep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
        t = rep["totals"]
        print(f"[translate] stale plugins: {t['total']} strings, {t['CHT']} CHT, {t['english_after']} English after the fill ({t['kept']} kept source, {t['identifiers']} identifiers, {t['left']} left: {t['left'] - t['left_chs']} EN, {t['left_chs']} CHS)")
        return 0
    code = run(args, out_dir=args.out)
    if args.fill_dir:
        s = cht_pipeline(modops.Context(args), args.fill_dir, args.dictionary)
        c = s["coverage"]
        print(f"[translate] fill: {s['fill']['strings']} strings in {s['fill']['records']} records, {len(s['fill']['files'])} plugin(s); CHT {c['before']['percent_cht']}% -> {c['after']['percent_cht']}%; {s['todo']['unique']} unique texts left for a translator")
    return code
if __name__ == "__main__":
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    raise SystemExit(main())

import contextlib, os, re, struct, zlib
from pathlib import Path
from modops_conflicts import COMPRESSED, decompress_record, iter_subrecords
from modops_shared import (
    REPO_ROOT, StatMemo, ag, ap, cf, cfin, cfne, dec_u, gd, gf, gl, gs, gt, is_dict, is_list, is_text, isd_ns, j0,
    leq, lne, load_consts, mk, nany, ncf, ndict, nsw, rbytes, read_json, sha256_bytes, sk, sl, strip_s, sub2, uniq,
    veq, vi, vin, vit, vne, vnin, vs, vstrip,
)
from re import I as _RI, compile as _rcomp
load_consts(globals(), "bashtags_c")
class Unknown:
    _instance = None
    def __new__(cls):
        if cls._instance is None: cls._instance = super().__new__(cls)
        return cls._instance
    def __bool__(self): return False
    def __repr__(self): return "UNKNOWN"
UNKNOWN = Unknown()
class MasterlistError(ValueError): pass
def _scan(text, flow=False):
    quote = None
    depth = 0
    i = 0
    while i < len(text):
        c = text[i]
        if quote == "'":
            if c == "'" and text[i + 1:i + 2] == "'": i += 1
            elif c == "'": quote = None
        elif quote == '"':
            if c == "\\": i += 1
            elif c == '"': quote = None
        elif c in "'\"" and (flow or i == 0 or vin(text, i - 1, " \t[{,:-")): quote = c
        elif flow and c in "[{": depth += 1
        elif flow and c in "]}": depth -= 1
        elif not flow and c == "#" and (i == 0 or vin(text, i - 1, " \t")): return text[:i], None
        i += 1
    return (depth <= 0 and quote is None) if flow else (text, quote)
def _flow_complete(text): return _scan(text, flow=True)
def _plain(text):
    t = text.strip()
    if t in _QT12: return
    return True if t in _QT11 else (False if t in _QT10 else (int(t) if _QR100.fullmatch(t) else t))
def _quoted(text, pos):
    quote = text[pos]
    out = []
    i = pos + 1
    while i < len(text):
        c = text[i]
        if quote == "'":
            if c == "'" and text[i + 1:i + 2] == "'":
                out.append("'")
                i += 2
                continue
            if c == "'": return j0(out), i + 1
        elif c == "\\":
            out.append(mk('n t " \\ / 0', "\n", "\t", '"', "\\", "/", "\0").get(nxt := text[i + 1:i + 2], nxt))
            i += 2
            continue
        elif c == '"': return j0(out), i + 1
        out.append(c)
        i += 1
    raise MasterlistError(f"unterminated quoted scalar: {text[pos:pos + 40]!r}")
class _Flow:
    def __init__(self, text, anchors): self.s, self.i, self.anchors = text, 0, anchors
    def _ws(self):
        while self.i < len(self.s) and vin(self.s, self.i, " \t\n"): self.i += 1
    def _next(self, ch):
        self._ws()
        if self.s[self.i:self.i + 1] == ch:
            self.i += 1
            return True
        return False
    def value(self):
        self._ws()
        if self.i >= len(self.s): raise MasterlistError("empty flow value")
        if (c := self.s[self.i]) in _QT8:
            self.i += 1
            end_ch = "]" if c == "[" else "}"
            items = []
            out = {}
            while not self._next(end_ch):
                if c == "[": items.append(self.value())
                else:
                    key = self.scalar(stop=":,}")
                    out[key] = self.value() if self._next(":") else None
                self._next(",")
            return items if c == "[" else out
        return self.anchors[self.scalar(stop=",]}")[1:]] if c == "*" else self.scalar(stop=",]}")
    def scalar(self, stop):
        self._ws()
        if self.s[self.i:self.i + 1] in _QT7:
            val, self.i = _quoted(self.s, self.i)
            return val
        start = self.i
        while self.i < len(self.s) and vnin(self.s, self.i, stop):
            self.i += 1
            if veq(self.s, self.i - 1, ":") and ":" in stop and self.s[self.i:self.i + 1] not in _QT9: continue
        raw = self.s[start:self.i].strip()
        return raw if raw.startswith("*") else _plain(raw)
def _find_key(text):
    if not text: return
    if vin(text, 0, _QT7):
        try: key, pos = _quoted(text, 0)
        except MasterlistError: return
        rest = text[pos:].lstrip()
        return (key, rest[1:].strip()) if rest.startswith(":") and (leq(rest, 1) or veq(rest, 1, " ")) else None
    if vin(text, 0, "[{*&"): return
    m = _QR101.match(text)
    return (vstrip(m, 1), (m[2] or "").strip()) if m and nsw(text, "- ") else None
def parse_yaml(text):
    lines = []
    buf = None
    for raw in text.lstrip("\ufeff").splitlines():
        if buf is not None: buf[1] += " " + raw.strip()
        else:
            if not raw.strip(): continue
            buf = [len(raw) - len(raw.lstrip(" ")), raw.strip()]
            if "\t" in raw[:buf[0] + 1]: raise MasterlistError("tab indentation is not supported")
        line, quote = _scan(buf[1])
        if quote is not None: continue
        if not (line := line.strip()): buf = None
        elif _is_open_flow(line): buf[1] = line
        else:
            ap(lines, buf[0], line)
            buf = None
    if buf is not None: raise MasterlistError("unterminated quoted scalar or flow collection")
    result, pos = _block(lines, 0, 0, {})
    if pos != len(lines): raise MasterlistError('unparsed content at line item {}: {!r}'.format(pos, sub2(lines, pos, 1)[:60]))
    return result
def _is_open_flow(body):
    t = body
    while t.startswith("- "): t = t[2:].lstrip()
    val = _QR102.sub("", found[1] if (found := _find_key(t)) is not None else t)
    return val[:1] in _QT8 and not _flow_complete(val)
def _block(lines, pos, indent, anchors):
    if pos >= len(lines): return None, pos
    ind, body = lines[pos]
    if body.startswith("- ") or body == "-": return _sequence(lines, pos, ind, anchors)
    return _mapping(lines, pos, ind, anchors) if _find_key(body) is not None else (_inline(body, anchors), pos + 1)
def _inline(rest, anchors):
    anchor = None
    if (m := _QR103.match(rest)): anchor, rest = m[1], m[2]
    if rest.startswith("*"): val = anchors[rest[1:].strip()]
    elif rest[:1] in _QT8: val = _Flow(rest, anchors).value()
    elif rest[:1] in _QT7:
        val, end = _quoted(rest, 0)
        if rest[end:].strip(): raise MasterlistError(f"trailing text after quoted scalar: {rest[:60]!r}")
    elif rest[:1] in _QT6: raise MasterlistError("block scalars are not supported")
    else: val = _plain(rest)
    if anchor is not None: anchors[anchor] = val
    return val
def _sequence(lines, pos, indent, anchors):
    items = []
    while pos < len(lines) and sub2(lines, pos, 0) == indent and (sub2(lines, pos, 1).startswith("- ") or sub2(lines, pos, 1) == "-"):
        body = sub2(lines, pos, 1)
        rest = sub2(lines, pos, 1)[1:].lstrip(" ")
        if not rest or _QR104.match(rest):
            anchor = rest[1:] if rest else None
            nxt = pos + 1
            val, pos = _block(lines, nxt, sub2(lines, nxt, 0), anchors) if nxt < len(lines) and sub2(lines, nxt, 0) > indent else (None, nxt)
            if anchor is not None: anchors[anchor] = val
        elif _find_key(rest) is not None:
            lines[pos] = (offset := indent + (len(body) - len(rest)), rest)
            val, pos = _mapping(lines, pos, offset, anchors)
        else: val, pos = _inline(rest, anchors), pos + 1
        items.append(val)
    return items, pos
def _mapping(lines, pos, indent, anchors):
    out = {}
    merges = []
    while pos < len(lines) and sub2(lines, pos, 0) == indent and (found := _find_key(sub2(lines, pos, 1))) is not None:
        key, rest = found
        pos, anchor = pos + 1, None
        if (m := _QR103.match(rest)): anchor, rest = m[1], m[2]
        if rest: val = _inline(rest, anchors)
        elif pos < len(lines) and (sub2(lines, pos, 0) > indent or (sub2(lines, pos, 0) == indent and (sub2(lines, pos,
                1).startswith("- ") or sub2(lines, pos, 1) == "-"))): val, pos = _block(lines, pos, sub2(lines, pos, 0), anchors)
        else: val = None
        if anchor is not None: anchors[anchor] = val
        merges.append(val) if key == "<<" else out.__setitem__(key, val)
    return {**{k: v for src in merges for item in (src if is_list(src) else [src]) if is_dict(item) for k, v in item.items()}, **out}, pos
def is_regex_name(name): return any(c in REGEX_CHARS for c in str(name))
def _list(value): return [] if value is None else (value if is_list(value) else [value])
def _text(content):
    if is_text(content): return content
    if is_list(content):
        for r in content:
            if is_dict(r) and str(gs(r, "lang")).lower().startswith("en"): return str(gs(r, "text"))
        for r in content:
            if is_dict(r) and "text" in r: return vs(r, "text")
            if is_text(r): return r
    return ""
def format_message(content, subs):
    text, parts = _text(content), [str(s) for s in _list(subs)]
    return _QR105.sub(lambda m: parts[vi(m, 1)] if vi(m, 1) < len(parts) else m[0], text)
def message_urls(text):
    seen = set()
    rows = []
    for _lbl, url in _LINK.findall(text):
        seen.add(url)
        rows.append(url)
    for url in _URL.findall(text):
        url = url.rstrip(".,;")
        if url not in seen and nany((url in o for o in seen)):
            seen.add(url)
            rows.append(url)
    return [{"url": u, "nexus_game": m.group("game").lower() if m else None, "nexus_mod_id": int(m.group("id")) if m else None}
            for u in rows for m in (NEXUS_MOD.match(u),)]
class Tag:
    def __init__(self, name, remove=False, condition=None): self.name, self.remove, self.condition = name, remove, condition
    def __repr__(self): return 'Tag({}{}, if={!r})'.format('-' if self.remove else '', self.name, self.condition)
class Message:
    def __init__(self, kind, content, subs, condition, raw=None): self.kind, self.content, self.subs, self.condition, self.raw = kind, content, subs, condition, raw or {}
    @property
    def text(self): return format_message(self.content, self.subs)
    def __repr__(self): return 'Message({}, {!r})'.format(self.kind, self.text[:50])
class PluginEntry:
    def __init__(self, raw):
        self.raw, self.name, self.regex, self._pattern, self.position = raw, str(gs(raw, "name")), is_regex_name(str(gs(raw, "name"))), None, 0
        self.tags = [t for t in (self._tag(x) for x in _list(raw.get("tag"))) if t is not None]
        self.messages = [Message(str(m.get("type", "say")), m.get("content"), _list(m.get("subs")), m.get("condition"),
            m) for m in _list(raw.get("msg")) if is_dict(m)]
        self.inc, self.req, self.after = [self._file(x) for x in _list(raw.get("inc"))], [self._file(x) for x in _list(raw.get("req"))], [self._file(x) for x in _list(raw.get("after"))]
    @staticmethod
    def _tag(item):
        if is_text(item): return Tag(item[1:], True) if item.startswith("-") else Tag(item)
        if is_dict(item) and "name" in item: return Tag((n := vs(item, "name")).removeprefix("-"), n.startswith("-"), item.get("condition"))
        return
    @staticmethod
    def _file(item): return {"name": str(gs(item, "name")), "display": item.get("display"),
        "condition": item.get("condition")} if is_dict(item) else {"name": str(item), "display": None, "condition": None}
    def matches(self, plugin_name):
        if not self.regex: return ncf(self) == cf(plugin_name)
        if self._pattern is None:
            try: self._pattern = _rcomp(self.name, _RI)
            except re.error: self._pattern = False
        return bool(self._pattern) and self._pattern.fullmatch(str(plugin_name)) is not None
    def __repr__(self): return f"PluginEntry({self.name!r})"
class Masterlist:
    def __init__(self, data, sha256=None):
        if ndict(data): raise MasterlistError("masterlist root is not a mapping")
        self.sha256, self.bash_tags, self.plugins, self._exact, self.regexes = sha256, [str(t)
                for t in _list(data.get("bash_tags"))], [PluginEntry(p) for p in _list(data.get("plugins")) if is_dict(p)], {}, []
        for pos, entry in enumerate(self.plugins):
            entry.position = pos
            (self.regexes if entry.regex else self._exact.setdefault(ncf(entry), [])).append(entry)
    def entries_for(self, plugin_name):
        return sk(list(gl(self._exact, cf(plugin_name))) + [e for e in self.regexes if e.matches(plugin_name)], ag('position'))
def load_masterlist(path, expected_sha256=None):
    raw = rbytes(path)
    if expected_sha256 and cfne(digest := sha256_bytes(raw),
            cf(expected_sha256)): raise MasterlistError('masterlist sha256 {} does not match the pin {}'.format(digest, expected_sha256))
    return Masterlist(parse_yaml(raw.decode("utf-8-sig")), sha256_bytes(raw))
def _tokens(text):
    out, pos, text = [], 0, text.strip()
    while pos < len(text):
        if not (m := _TOKEN.match(text, pos)) or m.end() == pos: raise ValueError(f"cannot tokenize at {text[pos:pos + 20]!r}")
        pos = m.end()
        kind = m.lastgroup
        ap(out, kind, m.group(kind)[1:-1] if kind == "str" else m.group(kind))
    return out
def _kleene_and(a, b): return False if (a is False or b is False) else (UNKNOWN if (a is UNKNOWN or b is UNKNOWN) else True)
def _kleene_or(a, b): return True if (a is True or b is True) else (UNKNOWN if (a is UNKNOWN or b is UNKNOWN) else False)
def _kleene_not(a): return UNKNOWN if a is UNKNOWN else (not a)
def compare_versions(left, right):
    def parts(v): return [int(p) if p.isdigit() else p.casefold() for p in _QR106.findall(str(v))]
    a = parts(left)
    b = parts(right)
    for i in range(max(len(a), len(b))):
        x = a[i] if i < len(a) else 0
        y = b[i] if i < len(b) else 0
        kx = (1, x) if isinstance(x, int) else (0, x)
        ky = (1, y) if isinstance(y, int) else (0, y)
        if kx != ky: return -1 if kx < ky else 1
    return 0
_OPS = mk('== != < <= > >=', lambda c: c == 0, lambda c: c != 0, lambda c: c < 0, lambda c: c <= 0, lambda c: c > 0, lambda c: c >= 0)
class ConditionContext:
    def __init__(self, active=(), files=None, list_dir=None, versions=None, checksums=None, is_master=None, product_versions=None):
        self.active = {cf(n) for n in active}
        self.files, self.list_dir, self.versions, self.checksums, self.is_master, self.product_versions, self._regex = files, list_dir, versions, checksums, is_master, product_versions, {}
    def regex(self, pattern):
        if pattern not in self._regex:
            try: self._regex[pattern] = _rcomp(pattern, _RI)
            except re.error: self._regex[pattern] = None
        return self._regex[pattern]
    def exists(self, path):
        norm = str(path)
        last = norm.rsplit("/", 1)[-1]
        if is_regex_name(last) and self.list_dir is not None:
            names = self.list_dir(norm.rsplit("/", 1)[0] if "/" in norm else "")
            rx = self.regex(last)
            return UNKNOWN if names is None or rx is None else any(rx.fullmatch(n) for n in names)
        return UNKNOWN if self.files is None or (res := self.files(norm)) is None else bool(res)
    def count_files(self, path):
        if self.list_dir is None: return UNKNOWN
        norm = str(path)
        names = self.list_dir(norm.rsplit("/", 1)[0] if "/" in norm else "")
        rx = self.regex(norm.rsplit("/", 1)[-1])
        return UNKNOWN if names is None or rx is None else sum(1 for n in names if rx.fullmatch(n))
class _Parser:
    def __init__(self, tokens, ctx): self.t, self.i, self.ctx = tokens, 0, ctx
    def peek(self): return self.t[self.i] if self.i < len(self.t) else _QT107
    def take(self, kind=None, word=None):
        tok = self.peek()
        if kind and vne(tok, 0, kind) or word and vne(tok, 1, word): raise ValueError('expected {}, got {}'.format(kind or word, tok))
        self.i += 1
        return tok
    def _bin(self, sub, op, fn):
        left = sub()
        while self.peek() == ("word", op):
            self.i += 1
            left = fn(left, sub())
        return left
    def expr(self): return self._bin(self.and_expr, "or", _kleene_or)
    def and_expr(self): return self._bin(self.not_expr, "and", _kleene_and)
    def not_expr(self):
        if self.peek() == _QT5:
            self.i += 1
            return _kleene_not(self.not_expr())
        if vne(self.peek(), 0, "lp"): return self.func()
        self.i += 1
        val = self.expr()
        self.take("rp")
        return val
    def func(self):
        name = self.take("word")[1]
        self.take("lp")
        args = []
        while vne(self.peek(), 0, "rp"):
            kind, val = self.take()
            if kind not in _QT4: raise ValueError(f"unexpected argument {val!r}")
            ap(args, kind, val)
            if veq(self.peek(), 0, "comma"): self.i += 1
        self.take("rp")
        return self.call(name, args)
    def call(self, name, args):
        ctx = self.ctx
        strs = [v for k, v in args if k == "str"]
        def has(p): return True if cfin(p, ctx.active) else ctx.exists(p)
        if name == "active" and leq(args, 1) and strs:
            _c0 = strs[0]
            return (UNKNOWN if (rx := ctx.regex(_c0)) is None else any(rx.fullmatch(n) for n in ctx.active)) if is_regex_name(_c0) else (cfin(_c0, ctx.active))
        if name in _QT3 and strs: return UNKNOWN if (rx := ctx.regex(strs[0])) is None else sum(1 for n in ctx.active if rx.fullmatch(n)) > 1
        if name in _QT2 and leq(args, 1) and strs: return has(strs[0])
        if name == "many" and strs: return UNKNOWN if (c := ctx.count_files(strs[0])) is UNKNOWN else c > 1
        if name == "is_master" and strs: return UNKNOWN if ctx.is_master is None or (ans := ctx.is_master(strs[0])) is None else bool(ans)
        if name == "checksum" and leq(args, 2) and sub2(args, 0, 0) == "str":
            if ctx.checksums is None or (ex := has(strs[0])) is not True: return UNKNOWN if ctx.checksums is None else ex
            if (crc := ctx.checksums(strs[0])) is None: return UNKNOWN
            try: return crc == int(sub2(args, 1, 1), 16)
            except ValueError: return UNKNOWN
        if name in _QT1 and leq(args, 3) and [a[0] for a in args] == ["str", "op", "str"]:
            op = sub2(args, 1, 1)
            src = ctx.versions if name == "version" else ctx.product_versions
            if (ex := has(strs[0])) is False: return op in _QT0
            return UNKNOWN if src is None or ex is UNKNOWN or (have := src(strs[0])) is None else _OPS[op](compare_versions(have, sub2(args, 2, 1)))
        return UNKNOWN
def evaluate(condition, ctx):
    if condition is None or not strip_s(condition): return True
    try: return val if (p := _Parser(_tokens(str(condition)), ctx)) and ((val := p.expr()) or True) and p.i == len(p.t) else UNKNOWN
    except (ValueError, IndexError, KeyError, re.error): return UNKNOWN
def tags_for(masterlist, plugin_name, ctx):
    add = set()
    remove = set()
    unknown = set()
    urem = set()
    for entry in masterlist.entries_for(plugin_name):
        for tag in entry.tags:
            if (st := evaluate(tag.condition, ctx)) is UNKNOWN:
                unknown.add(tag.name)
                if tag.remove: urem.add(tag.name)
            elif st: (remove if tag.remove else add).add(tag.name)
    return {"add": (add := add - remove - urem), "remove": remove, "unknown": unknown - add - remove}
def parse_bash_tags(text): return uniq((p.strip() for g in _BASH.findall(text or "") for p in g.split(",") if p.strip()))
def read_description(path):
    with (path := Path(path)).open("rb") as s:
        if lne(head := s.read(24), 24) or head[:4] != b"TES4": raise ValueError(f"{path.name} does not start with TES4")
        size, flags = struct.unpack_from("<II", head, 4)
        if lne(body := s.read(size), size): raise ValueError(f"{path.name} TES4 body is truncated")
    for _t, payload in iter_subrecords(decompress_record(body) if flags & COMPRESSED else body, wanted={b"SNAM"}):
        raw = payload.split(b"\0", 1)[0]
        try: return dec_u(raw)
        except UnicodeDecodeError: return raw.decode("cp1252", "replace")
    return ""
def description_version(path): return m[1] if (m := _VERSION.search(read_description(path))) else None
def read_description_tags(path): return parse_bash_tags(read_description(path))
class DataFileResolver:
    def __init__(self, data_roots, game_root=None): self.data_roots, self.game_root, self._index, self._dirs, self._crc = [Path(r) for r in data_roots], (Path(game_root) if game_root else None), None, None, {}
    def _build(self):
        self._index, self._dirs, stack = {}, {}, []
        for root in self.data_roots:
            if root.is_dir(): ap(stack, root, "")
            while stack:
                folder, prefix = stack.pop()
                dkey = prefix[:-1]
                with contextlib.suppress(PermissionError), os.scandir(folder) as it:
                    for entry in it:
                        low = ncf(entry)
                        rel = prefix + low
                        if isd_ns(entry): ap(stack, entry.path, rel + "/")
                        elif entry.is_file():
                            self._index[rel] = Path(entry.path)
                            self._dirs.setdefault(dkey, {})[low] = entry.name
    def _resolve(self, path):
        norm = sl(str(path)).strip("/")
        if norm.startswith("../"): return None if self.game_root is None else (t if (t := self.game_root / norm[3:]).is_file() else False)
        if self._index is None: self._build()
        return gf(self._index, norm.casefold())
    def files(self, path): return None if (found := self._resolve(path)) is None else bool(found)
    def list_dir(self, directory):
        if (d := sl(str(directory)).strip("/")).startswith(".."):
            if self.game_root is None: return
            try: return [p.name for p in (self.game_root / d[3:].strip("/")).iterdir() if p.is_file()]
            except OSError: return []
        if self._index is None: self._build()
        return list(gd(self._dirs, d.casefold()).values())
    def checksums(self, path):
        if not (found := self._resolve(path)): return
        if file_crc32 is _REAL_CRC32: return _CRC_MEMO.get_or_compute(found, file_crc32)
        if (hit := self._crc.get(k := str(found))) is None: hit = self._crc[k] = file_crc32(found)
        return hit
HEADER_FLAGS = "~FLAGS"
def _f(partial, merge, phase1, src, note): return mk('partial_subrecord merge phase1 src note', partial, merge, phase1, src, note)
_TAG_DATA = read_json(REPO_ROOT / 'config/bash-tag-facts.json')
TAG_COVERAGE = {tag: [(set(types.split()), set(subs.split())) for types, subs in rows] for tag, rows in vit(_TAG_DATA, "coverage")}
TAG_FACTS = {r[0]: _f(*r[1:]) for r in _TAG_DATA["facts"]}
FORMID_LAYOUT = {(t, s): {k: tuple(v) if k.endswith("fids") else v for k, v in row.items()} for t, s, row in _TAG_DATA["formid_layout"]}
PHASE1_TAGS = {k: tuple(v) for k, v in vit(_TAG_DATA, "phase1_tags")}
TAG_ALIASES = _TAG_DATA["tag_aliases"]
def tags_covering(record_type, subrecord, tag_names):
    rt = record_type.decode() if isinstance(record_type, bytes) else str(record_type)
    sub = subrecord.decode() if isinstance(subrecord, bytes) else str(subrecord)
    return [name for name in (t for n in tag_names for t in TAG_ALIASES.get(n,
            [n])) if any((ts is None or rt in ts) and (ss is None or sub in ss) for ts, ss in gt(TAG_COVERAGE, name))]
def file_crc32(path):
    crc = 0
    with open(path, "rb") as h:
        for blk in iter(lambda: h.read(1 << 20), b""): crc = zlib.crc32(blk, crc)
    return crc & 0xffffffff
_CRC_MEMO = StatMemo(4096, copy_on_return=False)
_REAL_CRC32 = file_crc32

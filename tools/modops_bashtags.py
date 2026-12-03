"""LOOT masterlist reader: Bash Tags, patch messages, conditions and TES4 {{BASH:...}} tags."""
from __future__ import annotations
import re, struct, zlib
from pathlib import Path
from modops_conflicts import COMPRESSED, decompress_record, iter_subrecords
from modops_shared import sha256_bytes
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
    quote, depth, i = None, 0, 0
    while i < len(text):
        c = text[i]
        if quote == "'":
            if c == "'" and text[i + 1:i + 2] == "'": i += 1
            elif c == "'": quote = None
        elif quote == '"':
            if c == "\\": i += 1
            elif c == '"': quote = None
        elif c in "'\"" and (flow or i == 0 or text[i - 1] in " \t[{,:-"): quote = c
        elif flow and c in "[{": depth += 1
        elif flow and c in "]}": depth -= 1
        elif not flow and c == "#" and (i == 0 or text[i - 1] in " \t"): return text[:i], None
        i += 1
    return (depth <= 0 and quote is None) if flow else (text, quote)
def _strip_comment(text): return _scan(text)[0]
def _flow_complete(text): return _scan(text, flow=True)
def _plain(text):
    t = text.strip()
    if t in ("~", "null", "Null", "NULL", ""): return None
    if t in ("true", "True"): return True
    if t in ("false", "False"): return False
    return int(t) if re.fullmatch(r"-?\d+", t) else t
def _quoted(text, pos):
    quote, out, i = text[pos], [], pos + 1
    while i < len(text):
        c = text[i]
        if quote == "'":
            if c == "'" and text[i + 1:i + 2] == "'":
                out.append("'")
                i += 2
                continue
            if c == "'": return "".join(out), i + 1
        elif c == "\\":
            out.append({"n": "\n", "t": "\t", '"': '"', "\\": "\\", "/": "/", "0": "\0"}.get(nxt := text[i + 1:i + 2], nxt))
            i += 2
            continue
        elif c == '"': return "".join(out), i + 1
        out.append(c)
        i += 1
    raise MasterlistError(f"unterminated quoted scalar: {text[pos:pos + 40]!r}")
class _Flow:
    def __init__(self, text, anchors): self.s, self.i, self.anchors = text, 0, anchors
    def _ws(self):
        while self.i < len(self.s) and self.s[self.i] in " \t\n": self.i += 1
    def _next(self, ch):
        self._ws()
        if self.s[self.i:self.i + 1] == ch:
            self.i += 1
            return True
        return False
    def value(self):
        self._ws()
        if self.i >= len(self.s): raise MasterlistError("empty flow value")
        if (c := self.s[self.i]) in ("[", "{"):
            self.i += 1
            end_ch, items, out = ("]" if c == "[" else "}"), [], {}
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
        if self.s[self.i:self.i + 1] in ("'", '"'):
            val, self.i = _quoted(self.s, self.i)
            return val
        start = self.i
        while self.i < len(self.s) and self.s[self.i] not in stop:
            self.i += 1
            if self.s[self.i - 1] == ":" and ":" in stop and self.s[self.i:self.i + 1] not in (" ", ""): continue
        raw = self.s[start:self.i].strip()
        return raw if raw.startswith("*") else _plain(raw)
def _find_key(text):
    if not text: return None
    if text[0] in ("'", '"'):
        try: key, pos = _quoted(text, 0)
        except MasterlistError: return None
        rest = text[pos:].lstrip()
        return (key, rest[1:].strip()) if rest.startswith(":") and (len(rest) == 1 or rest[1] == " ") else None
    if text[0] in "[{*&": return None
    m = re.match(r"([^:]+?)\s*:(?:\s+(.*))?$", text)
    return (m.group(1).strip(), (m.group(2) or "").strip()) if m and not text.startswith("- ") else None
def parse_yaml(text):
    lines, buf = [], None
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
            lines.append((buf[0], line))
            buf = None
    if buf is not None: raise MasterlistError("unterminated quoted scalar or flow collection")
    result, pos = _block(lines, 0, 0, {})
    if pos != len(lines): raise MasterlistError(f"unparsed content at line item {pos}: {lines[pos][1][:60]!r}")
    return result
def _is_open_flow(body):
    t = body
    while t.startswith("- "): t = t[2:].lstrip()
    val = re.sub(r"^&\S+\s*", "", found[1] if (found := _find_key(t)) is not None else t)
    return val[:1] in ("[", "{") and not _flow_complete(val)
def _block(lines, pos, indent, anchors):
    if pos >= len(lines): return None, pos
    ind, body = lines[pos]
    if body.startswith("- ") or body == "-": return _sequence(lines, pos, ind, anchors)
    if _find_key(body) is not None: return _mapping(lines, pos, ind, anchors)
    return _inline(body, anchors), pos + 1
def _inline(rest, anchors):
    anchor = None
    if (m := re.match(r"&(\S+)\s*(.*)$", rest)): anchor, rest = m.group(1), m.group(2)
    if rest.startswith("*"): val = anchors[rest[1:].strip()]
    elif rest[:1] in ("[", "{"): val = _Flow(rest, anchors).value()
    elif rest[:1] in ("'", '"'):
        val, end = _quoted(rest, 0)
        if rest[end:].strip(): raise MasterlistError(f"trailing text after quoted scalar: {rest[:60]!r}")
    elif rest[:1] in ("|", ">"): raise MasterlistError("block scalars are not supported")
    else: val = _plain(rest)
    if anchor is not None: anchors[anchor] = val
    return val
def _sequence(lines, pos, indent, anchors):
    items = []
    while pos < len(lines) and lines[pos][0] == indent and (lines[pos][1].startswith("- ") or lines[pos][1] == "-"):
        body, rest = lines[pos][1], lines[pos][1][1:].lstrip(" ")
        if not rest or re.match(r"&(\S+)$", rest):
            anchor, nxt = (rest[1:] if rest else None), pos + 1
            val, pos = _block(lines, nxt, lines[nxt][0], anchors) if nxt < len(lines) and lines[nxt][0] > indent else (None, nxt)
            if anchor is not None: anchors[anchor] = val
        elif _find_key(rest) is not None:
            lines[pos] = (offset := indent + (len(body) - len(rest)), rest)
            val, pos = _mapping(lines, pos, offset, anchors)
        else: val, pos = _inline(rest, anchors), pos + 1
        items.append(val)
    return items, pos
def _mapping(lines, pos, indent, anchors):
    out, merges = {}, []
    while pos < len(lines) and lines[pos][0] == indent and (found := _find_key(lines[pos][1])) is not None:
        key, rest = found
        pos, anchor = pos + 1, None
        if (m := re.match(r"&(\S+)\s*(.*)$", rest)): anchor, rest = m.group(1), m.group(2)
        if rest: val = _inline(rest, anchors)
        elif pos < len(lines) and (lines[pos][0] > indent or (lines[pos][0] == indent and (lines[pos][1].startswith("- ") or lines[pos][1] == "-"))): val, pos = _block(lines, pos, lines[pos][0], anchors)
        else: val = None
        if anchor is not None: anchors[anchor] = val
        merges.append(val) if key == "<<" else out.__setitem__(key, val)
    merged = {k: v for src in merges for item in (src if isinstance(src, list) else [src]) if isinstance(item, dict) for k, v in item.items()}
    return {**merged, **out}, pos
REGEX_CHARS = set(":\\*?|")
def is_regex_name(name): return any(c in REGEX_CHARS for c in str(name))
def _list(value): return [] if value is None else (value if isinstance(value, list) else [value])
def _text(content):
    if isinstance(content, str): return content
    if isinstance(content, list):
        for r in content:
            if isinstance(r, dict) and str(r.get("lang", "")).lower().startswith("en"): return str(r.get("text", ""))
        for r in content:
            if isinstance(r, dict) and "text" in r: return str(r["text"])
            if isinstance(r, str): return r
    return ""
_LINK = re.compile(r"\[([^\]]*)\]\((https?://[^)\s]+)\)")
_URL = re.compile(r"https?://[^\s)\]>'\"]+")
NEXUS_MOD = re.compile(r"https?://(?:www\.)?nexusmods\.com/(?P<game>[a-z0-9]+)/mods/(?P<id>\d+)", re.I)
def format_message(content, subs):
    text, parts = _text(content), [str(s) for s in _list(subs)]
    return re.sub(r"\{(\d+)\}", lambda m: parts[int(m.group(1))] if int(m.group(1)) < len(parts) else m.group(0), text)
def message_urls(text):
    seen, rows = set(), []
    for _lbl, url in _LINK.findall(text):
        seen.add(url)
        rows.append(url)
    for url in _URL.findall(text):
        url = url.rstrip(".,;")
        if url not in seen and not any(url in o for o in seen):
            seen.add(url)
            rows.append(url)
    return [{"url": u, "nexus_game": m.group("game").lower() if m else None, "nexus_mod_id": int(m.group("id")) if m else None}
            for u in rows for m in (NEXUS_MOD.match(u),)]
class Tag:
    def __init__(self, name, remove=False, condition=None): self.name, self.remove, self.condition = name, remove, condition
    def __repr__(self): return f"Tag({'-' if self.remove else ''}{self.name}, if={self.condition!r})"
class Message:
    def __init__(self, kind, content, subs, condition, raw=None): self.kind, self.content, self.subs, self.condition, self.raw = kind, content, subs, condition, raw or {}
    @property
    def text(self): return format_message(self.content, self.subs)
    def __repr__(self): return f"Message({self.kind}, {self.text[:50]!r})"
class PluginEntry:
    def __init__(self, raw):
        self.raw, self.name, self.regex, self._pattern, self.position = raw, str(raw.get("name", "")), is_regex_name(str(raw.get("name", ""))), None, 0
        self.tags = [t for t in (self._tag(x) for x in _list(raw.get("tag"))) if t is not None]
        self.messages = [Message(str(m.get("type", "say")), m.get("content"), _list(m.get("subs")), m.get("condition"), m) for m in _list(raw.get("msg")) if isinstance(m, dict)]
        self.inc, self.req, self.after = [self._file(x) for x in _list(raw.get("inc"))], [self._file(x) for x in _list(raw.get("req"))], [self._file(x) for x in _list(raw.get("after"))]
    @staticmethod
    def _tag(item):
        if isinstance(item, str): return Tag(item[1:], True) if item.startswith("-") else Tag(item)
        if isinstance(item, dict) and "name" in item: return Tag((n := str(item["name"])).removeprefix("-"), n.startswith("-"), item.get("condition"))
        return None
    @staticmethod
    def _file(item): return {"name": str(item.get("name", "")), "display": item.get("display"), "condition": item.get("condition")} if isinstance(item, dict) else {"name": str(item), "display": None, "condition": None}
    def matches(self, plugin_name):
        if not self.regex: return self.name.casefold() == str(plugin_name).casefold()
        if self._pattern is None:
            try: self._pattern = re.compile(self.name, re.I)
            except re.error: self._pattern = False
        return bool(self._pattern) and self._pattern.fullmatch(str(plugin_name)) is not None
    def __repr__(self): return f"PluginEntry({self.name!r})"
class Masterlist:
    def __init__(self, data, sha256=None):
        if not isinstance(data, dict): raise MasterlistError("masterlist root is not a mapping")
        self.sha256, self.bash_tags, self.plugins, self._exact, self.regexes = sha256, [str(t) for t in _list(data.get("bash_tags"))], [PluginEntry(p) for p in _list(data.get("plugins")) if isinstance(p, dict)], {}, []
        for pos, entry in enumerate(self.plugins):
            entry.position = pos
            (self.regexes if entry.regex else self._exact.setdefault(entry.name.casefold(), [])).append(entry)
    def entries_for(self, plugin_name):
        return sorted(list(self._exact.get(str(plugin_name).casefold(), [])) + [e for e in self.regexes if e.matches(plugin_name)], key=lambda e: e.position)
def load_masterlist(path, expected_sha256=None):
    raw = Path(path).read_bytes()
    if expected_sha256 and (digest := sha256_bytes(raw)).casefold() != str(expected_sha256).casefold(): raise MasterlistError(f"masterlist sha256 {digest} does not match the pin {expected_sha256}")
    return Masterlist(parse_yaml(raw.decode("utf-8-sig")), sha256_bytes(raw))
_TOKEN = re.compile(r'\s*(?:(?P<str>"(?:[^"\\]|\\.)*")|(?P<op>==|!=|<=|>=|<|>)|(?P<lp>\()|(?P<rp>\))|(?P<comma>,)|(?P<num>0[xX][0-9A-Fa-f]+)|(?P<word>[A-Za-z_0-9]+))')
def _tokens(text):
    out, pos, text = [], 0, text.strip()
    while pos < len(text):
        if not (m := _TOKEN.match(text, pos)) or m.end() == pos: raise ValueError(f"cannot tokenize at {text[pos:pos + 20]!r}")
        pos, kind = m.end(), m.lastgroup
        out.append((kind, m.group(kind)[1:-1] if kind == "str" else m.group(kind)))
    return out
def _kleene_and(a, b): return False if (a is False or b is False) else (UNKNOWN if (a is UNKNOWN or b is UNKNOWN) else True)
def _kleene_or(a, b): return True if (a is True or b is True) else (UNKNOWN if (a is UNKNOWN or b is UNKNOWN) else False)
def _kleene_not(a): return UNKNOWN if a is UNKNOWN else (not a)
def compare_versions(left, right):
    parts = lambda v: [int(p) if p.isdigit() else p.casefold() for p in re.findall(r"\d+|[A-Za-z]+", str(v))]
    a, b = parts(left), parts(right)
    for x, y in zip(a, b):
        if x != y: return (-1 if x < y else 1) if (isinstance(x, int) and isinstance(y, int)) else (1 if isinstance(x, int) else -1 if isinstance(y, int) else (-1 if x < y else 1))
    if len(a) == len(b): return 0
    tail, sign = (a if len(a) > len(b) else b)[min(len(a), len(b))], (1 if len(a) > len(b) else -1)
    return (sign if tail else 0) if isinstance(tail, int) else -sign
_OPS = {"==": lambda c: c == 0, "!=": lambda c: c != 0, "<": lambda c: c < 0, "<=": lambda c: c <= 0, ">": lambda c: c > 0, ">=": lambda c: c >= 0}
class ConditionContext:
    def __init__(self, active=(), files=None, list_dir=None, versions=None, checksums=None, is_master=None, product_versions=None):
        self.active = {str(n).casefold() for n in active}
        self.files, self.list_dir, self.versions, self.checksums, self.is_master, self.product_versions, self._regex = files, list_dir, versions, checksums, is_master, product_versions, {}
    def regex(self, pattern):
        if pattern not in self._regex:
            try: self._regex[pattern] = re.compile(pattern, re.I)
            except re.error: self._regex[pattern] = None
        return self._regex[pattern]
    def exists(self, path):
        norm = str(path)
        last = norm.rsplit("/", 1)[-1]
        if any(c in last for c in "*?|\\[]()+") and self.list_dir is not None:
            names, rx = self.list_dir(norm.rsplit("/", 1)[0] if "/" in norm else ""), self.regex(last)
            return UNKNOWN if names is None or rx is None else any(rx.fullmatch(n) for n in names)
        return UNKNOWN if self.files is None or (res := self.files(norm)) is None else bool(res)
    def count_files(self, path):
        if self.list_dir is None: return UNKNOWN
        norm = str(path)
        names, rx = self.list_dir(norm.rsplit("/", 1)[0] if "/" in norm else ""), self.regex(norm.rsplit("/", 1)[-1])
        return UNKNOWN if names is None or rx is None else sum(1 for n in names if rx.fullmatch(n))
def _is_regex_path(text): return any(c in text for c in "*?|\\[]()+{}^$")
class _Parser:
    def __init__(self, tokens, ctx): self.t, self.i, self.ctx = tokens, 0, ctx
    def peek(self): return self.t[self.i] if self.i < len(self.t) else (None, None)
    def take(self, kind=None, word=None):
        tok = self.peek()
        if kind and tok[0] != kind or word and tok[1] != word: raise ValueError(f"expected {kind or word}, got {tok}")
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
        if self.peek() == ("word", "not"):
            self.i += 1
            return _kleene_not(self.not_expr())
        if self.peek()[0] != "lp": return self.func()
        self.i += 1
        val = self.expr()
        self.take("rp")
        return val
    def func(self):
        name = self.take("word")[1]
        self.take("lp")
        args = []
        while self.peek()[0] != "rp":
            kind, val = self.take()
            if kind not in ("str", "op", "num", "word"): raise ValueError(f"unexpected argument {val!r}")
            args.append((kind, val))
            if self.peek()[0] == "comma": self.i += 1
        self.take("rp")
        return self.call(name, args)
    def call(self, name, args):
        ctx, strs = self.ctx, [v for k, v in args if k == "str"]
        has = lambda p: True if p.casefold() in ctx.active else ctx.exists(p)
        if name == "active" and len(args) == 1 and strs:
            return (UNKNOWN if (rx := ctx.regex(strs[0])) is None else any(rx.fullmatch(n) for n in ctx.active)) if _is_regex_path(strs[0]) else (strs[0].casefold() in ctx.active)
        if name in ("many_active", "many_plugins") and strs: return UNKNOWN if (rx := ctx.regex(strs[0])) is None else sum(1 for n in ctx.active if rx.fullmatch(n)) > 1
        if name in ("file", "readable") and len(args) == 1 and strs: return has(strs[0])
        if name == "many" and strs: return UNKNOWN if (c := ctx.count_files(strs[0])) is UNKNOWN else c > 1
        if name == "is_master" and strs: return UNKNOWN if ctx.is_master is None or (ans := ctx.is_master(strs[0])) is None else bool(ans)
        if name == "checksum" and len(args) == 2 and args[0][0] == "str":
            if ctx.checksums is None or (ex := has(strs[0])) is not True: return UNKNOWN if ctx.checksums is None else ex
            if (crc := ctx.checksums(strs[0])) is None: return UNKNOWN
            try: return crc == int(args[1][1], 16)
            except ValueError: return UNKNOWN
        if name in ("version", "product_version") and len(args) == 3 and [a[0] for a in args] == ["str", "op", "str"]:
            op, src = args[1][1], (ctx.versions if name == "version" else ctx.product_versions)
            if (ex := has(strs[0])) is False: return op in ("!=", "<", "<=")
            if src is None or ex is UNKNOWN or (have := src(strs[0])) is None: return UNKNOWN
            return _OPS[op](compare_versions(have, args[2][1]))
        return UNKNOWN
def evaluate(condition, ctx):
    if condition is None or not str(condition).strip(): return True
    try: return val if (p := _Parser(_tokens(str(condition)), ctx)) and ((val := p.expr()) or True) and p.i == len(p.t) else UNKNOWN
    except (ValueError, IndexError, KeyError, re.error): return UNKNOWN
def tags_for(masterlist, plugin_name, ctx):
    add, remove, unknown, urem = set(), set(), set(), set()
    for entry in masterlist.entries_for(plugin_name):
        for tag in entry.tags:
            if (st := evaluate(tag.condition, ctx)) is UNKNOWN:
                unknown.add(tag.name)
                if tag.remove: urem.add(tag.name)
            elif st: (remove if tag.remove else add).add(tag.name)
    return {"add": (add := add - remove - urem), "remove": remove, "unknown": unknown - add - remove}
def active_messages(masterlist, plugin_name, ctx):
    return [(m, st) for e in masterlist.entries_for(plugin_name) for m in e.messages if (st := evaluate(m.condition, ctx)) is not False]
_BASH = re.compile(r"\{\{\s*BASH\s*:([^}]*)\}\}", re.I)
def parse_bash_tags(text): return list(dict.fromkeys(p.strip() for g in _BASH.findall(text or "") for p in g.split(",") if p.strip()))
def read_description(path):
    with (path := Path(path)).open("rb") as s:
        if len(head := s.read(24)) != 24 or head[:4] != b"TES4": raise ValueError(f"{path.name} does not start with TES4")
        size, flags = struct.unpack_from("<II", head, 4)
        if len(body := s.read(size)) != size: raise ValueError(f"{path.name} TES4 body is truncated")
    for _t, payload in iter_subrecords(decompress_record(body) if flags & COMPRESSED else body, wanted={b"SNAM"}):
        raw = payload.split(b"\0", 1)[0]
        try: return raw.decode("utf-8")
        except UnicodeDecodeError: return raw.decode("cp1252", "replace")
    return ""
_VERSION = re.compile(r"\bversion\b[^0-9A-Za-z]{0,3}v?(\d+(?:\.\d+)*[A-Za-z]?)", re.I)
def description_version(path): return m.group(1) if (m := _VERSION.search(read_description(path))) else None
def read_description_tags(path): return parse_bash_tags(read_description(path))
class DataFileResolver:
    def __init__(self, data_roots, game_root=None): self.data_roots, self.game_root, self._index, self._crc = [Path(r) for r in data_roots], (Path(game_root) if game_root else None), None, {}
    def _build(self): self._index = {item.relative_to(root).as_posix().casefold(): item for root in self.data_roots if root.is_dir() for item in root.rglob("*") if item.is_file()}
    def _resolve(self, path):
        norm = str(path).replace("\\", "/").strip("/")
        if norm.startswith("../"): return None if self.game_root is None else (t if (t := self.game_root / norm[3:]).is_file() else False)
        if self._index is None: self._build()
        return self._index.get(norm.casefold(), False)
    def files(self, path): return None if (found := self._resolve(path)) is None else bool(found)
    def list_dir(self, directory):
        if (d := str(directory).replace("\\", "/").strip("/")).startswith(".."):
            if self.game_root is None: return None
            try: return [p.name for p in (self.game_root / d[3:].strip("/")).iterdir() if p.is_file()]
            except OSError: return []
        if self._index is None: self._build()
        prefix = d.casefold() + "/" if d else ""
        return [it.name for rel, it in self._index.items() if rel.startswith(prefix) and "/" not in rel[len(prefix):]]
    def checksums(self, path):
        if not (found := self._resolve(path)): return None
        return self._crc.setdefault(str(found), file_crc32(found))
WB_REPO, WB_COMMIT = "wrye-bash/wrye-bash", "722ff16d071d7b4bfdde2813b9df46bac765c69d"
WB_SOURCES = {"SK": "Mopy/bash/game/skyrim/__init__.py", "SKR": "Mopy/bash/game/skyrim/records.py", "PG": "Mopy/bash/game/patch_game.py", "GI": "Mopy/bash/game/__init__.py", "COM": "Mopy/bash/brec/common_subrecords.py", "CR": "Mopy/bash/brec/common_records.py", "PRE": "Mopy/bash/patcher/patchers/preservers.py", "MRG": "Mopy/bash/patcher/patchers/mergers.py", "BOSH": "Mopy/bash/bosh/__init__.py"}
_CITATION, HEADER_FLAGS, _ANY = re.compile(r"^([A-Z]+):(\d+)(?:-(\d+))?$"), "~FLAGS", None
_NAMES = {"ACTI", "ALCH", "AMMO", "APPA", "ARMO", "AVIF", "BOOK", "CLAS", "CLFM", "CONT", "DOOR", "ENCH", "EXPL", "EYES", "FACT", "FLOR", "FURN", "HAZD", "HDPT", "INGR", "KEYM", "LCTN", "LIGH", "MESG", "MGEF", "MISC", "MSTT", "NPC_", "PERK", "PROJ", "QUST", "RACE", "SCRL", "SHOU", "SLGM", "SNCT", "SPEL", "TACT", "TREE", "WATR", "WEAP", "WOOP"}
_KEYWORDS = {"ACTI", "ALCH", "AMMO", "ARMO", "BOOK", "FLOR", "FURN", "INGR", "KEYM", "LCTN", "MGEF", "MISC", "NPC_", "RACE", "SCRL", "SLGM", "SPEL", "TACT", "WEAP"}
_BOUNDS = {"ACTI", "ADDN", "ALCH", "AMMO", "APPA", "ARMO", "ARTO", "ASPC", "BOOK", "CONT", "DOOR", "DUAL", "ENCH", "EXPL", "FLOR", "FURN", "GRAS", "HAZD", "IDLM", "INGR", "KEYM", "LIGH", "LVLI", "LVLN", "LVSP", "MISC", "MSTT", "NPC_", "PROJ", "SCRL", "SLGM", "SOUN", "SPEL", "STAT", "TACT", "TREE", "TXST", "WEAP"}
_DESTRUCTIBLE = {"ACTI", "ALCH", "AMMO", "APPA", "ARMO", "BOOK", "CONT", "DOOR", "FLOR", "FURN", "KEYM", "LIGH", "MISC", "MSTT", "NPC_", "PROJ", "SCRL", "SLGM", "TACT", "WEAP"}
_SOUND_TYPES = {"ACTI", "ADDN", "ALCH", "AMMO", "APPA", "ARMA", "ARMO", "ASPC", "BOOK", "CONT", "DOOR", "EFSH", "EXPL", "FLOR", "HAZD", "INGR", "IPCT", "KEYM", "LIGH", "MGEF", "MISC", "MSTT", "PROJ", "SCRL", "SLGM", "SNCT", "SNDR", "SOPM", "SOUN", "TACT", "TREE", "WATR", "WEAP", "WTHR"}
_GRAPHICS_TYPES = {"ACTI", "ALCH", "AMMO", "APPA", "ARMA", "ARMO", "AVIF", "BOOK", "CLAS", "CONT", "DOOR", "EFSH", "EXPL", "FLOR", "FURN", "GRAS", "HDPT", "INGR", "IPCT", "KEYM", "LIGH", "LSCR", "MGEF", "MISC", "PERK", "PROJ", "SCRL", "SLGM", "SPEL", "STAT", "TREE", "TXST", "WEAP", "WTHR"}
_STATS_TYPES = {"ALCH", "AMMO", "APPA", "ARMO", "BOOK", "EYES", "HDPT", "INGR", "KEYM", "LIGH", "MISC", "SLGM", "WEAP"}
_TEXT_TYPES = {"ACTI", "ALCH", "AMMO", "APPA", "ARMO", "ASTP", "AVIF", "BOOK", "CLAS", "COLL", "FLOR", "LSCR", "MESG", "MGEF", "NPC_", "PERK", "QUST", "SCRL", "SHOU", "SPEL", "WEAP", "WOOP"}
TAG_COVERAGE = {
    "Names": [(_NAMES, {"FULL"})], "Keywords": [(_KEYWORDS, {"KSIZ", "KWDA"})], "ObjectBounds": [(_BOUNDS, {"OBND"})], "Destructible": [(_DESTRUCTIBLE, {"DEST", "DSTD", "DSTF", "DMDL", "DMDT", "DMDS", "DMDC"})],
    "Enchantments": [({"ARMO", "EXPL", "WEAP"}, {"EITM"})], "SpellStats": [({"SCRL", "SPEL"}, {"SPIT"})], "Text": [(_TEXT_TYPES, {"DESC", "CNAM", "DNAM", "ONAM", "SHRT", "RNAM", "TNAM", "ANAM"})],
    "Stats": [(_STATS_TYPES, {"DATA", "ENIT", "DNAM", "CRDT"})], "EffectStats": [({"MGEF"}, {"DATA"})], "EnchantmentStats": [({"ENCH"}, {"ENIT"})],
    "Graphics": [(_GRAPHICS_TYPES, {"MODL", "MODT", "MODC", "MODS", "MODF", "ICON", "MICO", "ICO2", "MIC2", "MOD2", "MOD3", "MOD4", "MOD5", "MO2T", "MO3T", "MO4T", "MO5T", "NAM0", "NAM1", "NAM3", "NAM4", "NAM5", "NAM6", "NAM7", "NAM8", "NAM9", "DATA", "DNAM", "BOD2", "BODT", "MNAM", "FNAM", "YNAM", "ZNAM", "SCRN", "NNAM", "EAMT", "HNAM", "LNAM", "PNAM", "TNAM", "ENAM", "TX00", "TX01", "TX02", "TX03", "TX04", "TX05", "TX06", "TX07", "INAM", "ONAM", "DODT", "DMDL", "ICO1", "NAM2"})],
    "Sound": [({"SNDR"}, {"GNAM", "ONAM", "ANAM", "BNAM", "LNAM"}), ({"SOPM"}, {"DATA", "MNAM", "ONAM", "ANAM"}), ({"SOUN"}, {"SDSC"}), (_SOUND_TYPES - {"SNDR", "SOPM", "SOUN"}, {"SNAM", "QNAM", "YNAM", "ZNAM", "VNAM", "SNDD", "NAM7", "NAM8", "WAIT", "UNAM", "XNAM", "PNAM", "MNAM", "DATA", "DNAM", "ENAM", "FNAM", "LNAM", "TNAM", "NAM1", "NAM2", "SDSC", "ANAM", "BNAM", "CNAM", "ONAM"})],
    **{k: [({"NPC_", "CONT", "COBJ"}, {"CNTO", "COCT", "COED"})] for k in ("Invent.Add", "Invent.Change", "Invent.Remove")}, **{k: [({"OTFT"}, {"INAM"})] for k in ("Outfits.Add", "Outfits.Remove")}, **{k: [({"LVLI", "LVLN", "LVSP"}, {"LVLO", "LLCT", "COED", "LVLD", "LVLF", "LVLG"})] for k in ("Relev", "Delev")},
    **{k: [({"NPC_"}, {"SPLO", "SPCT"})] for k in ("Actors.Spells", "Actors.SpellsForceAdd")}, **{k: [({"NPC_"}, {"PKID"})] for k in ("Actors.AIPackages", "Actors.AIPackagesForceAdd")}, **{k: [({"NPC_"}, {"SNAM"})] for k in ("Actors.Factions.Add", "Actors.Factions.Change", "Actors.Factions.Remove")},
    **{k: [({"NPC_"}, {"PRKR", "PRKZ"})] for k in ("NPC.Perks.Add", "NPC.Perks.Change", "NPC.Perks.Remove")}, **{k: [({"FACT"}, {"XNAM"})] for k in ("Relations.Add", "Relations.Change", "Relations.Remove")}, **{k: [({"RACE"}, {"XNAM"})] for k in ("R.Relations.Add", "R.Relations.Change", "R.Relations.Remove")}, **{k: [({"RACE"}, {"SPLO", "SPCT"})] for k in ("R.AddSpells", "R.ChangeSpells")},
    "Actors.ACBS": [({"NPC_"}, {"ACBS"})], "Actors.AIData": [({"NPC_"}, {"AIDT"})], "Actors.Stats": [({"NPC_"}, {"DNAM"})], "Actors.RecordFlags": [({"NPC_"}, {HEADER_FLAGS})], "Actors.CombatStyle": [({"NPC_"}, {"ZNAM"})], "Actors.DeathItem": [({"NPC_"}, {"INAM"})], "Actors.Voice": [({"NPC_"}, {"VTCK"})], "NPC.AIPackageOverrides": [({"NPC_"}, {"SPOR", "OCOR", "GWOR", "ECOR"})], "NPC.AttackRace": [({"NPC_"}, {"ATKR"})], "NPC.Class": [({"NPC_"}, {"CNAM"})], "NPC.CrimeFaction": [({"NPC_"}, {"CRIF"})], "NPC.DefaultOutfit": [({"NPC_"}, {"DOFT"})], "NPC.Race": [({"NPC_"}, {"RNAM"})],
    **{k: [({"RACE"}, {"DATA"})] for k in ("R.Body-Size-F", "R.Body-Size-M", "R.Skills", "R.Stats")}, "R.Description": [({"RACE"}, {"DESC"})], "R.Voice-F": [({"RACE"}, {"VTCK"})], "R.Voice-M": [({"RACE"}, {"VTCK"})],
    "C.Acoustic": [({"CELL"}, {"XCAS"})], "C.Climate": [({"CELL"}, {"XCCM", "DATA"})], "C.Encounter": [({"CELL"}, {"XEZN"})], "C.ForceHideLand": [({"CELL"}, {"XCLC"})], "C.ImageSpace": [({"CELL"}, {"XCIM"})], "C.Light": [({"CELL"}, {"XCLL", "LTMP"})], "C.Location": [({"CELL"}, {"XLCN"})], "C.LockList": [({"CELL"}, {"XILL"})], "C.MiscFlags": [({"CELL"}, {"DATA"})], "C.Music": [({"CELL"}, {"XCMO"})], "C.Name": [({"CELL"}, {"FULL"})], "C.Owner": [({"CELL"}, {"XOWN", "XRNK", "DATA"})], "C.RecordFlags": [({"CELL"}, {HEADER_FLAGS})], "C.Regions": [({"CELL"}, {"XCLR"})], "C.SkyLighting": [({"CELL"}, {"DATA"})], "C.Water": [({"CELL"}, {"XCLW", "XNAM", "XCWT", "XWEM", "DATA"})],
}
def _f(partial, merge, phase1, src, note): return dict(partial_subrecord=partial, merge=merge, phase1=phase1, src=src, note=note)
_FACT_ROWS = (
    ("Names", False, "attr", None, ["SK:753-760", "PRE:317-324", "SKR:865-960"], "FULL only, for the record types in names_types."), ("Text", False, "attr", None, ["SK:1053-1080", "PRE:378-380"], "Per-type text attributes (DESC, BOOK CNAM text and others); signatures other than DESC are not yet checked record by record."), ("Keywords", False, "attr", "SAFE", ["SK:1044-1050", "PRE:308-311", "COM:906-914"], "KSIZ count plus KWDA FormID array; the count is regenerated from the array. The list replaces the winner's list; it is not a union."), ("ObjectBounds", False, "attr", "SAFE", ["SK:1083-1089", "PRE:327-329", "COM:272-278"], "OBND is six int16 values, no FormIDs."), ("Destructible", False, "attr", None, ["SK:1116-1121", "PRE:281-285", "SKR:214-245"], "DEST group with DSTD stages (FormIDs inside) and DMDL models."), ("Enchantments", False, "attr", None, ["SK:1470", "PRE:295-298", "COM:471-475"], "EITM FormID on ARMO, EXPL and WEAP; a separate tag from EnchantmentStats."), ("SpellStats", False, "attr", None, ["SK:1191-1202", "PRE:347-356"], "All nine SPIT fields; the casting perk FormID is at offset 32."), ("Stats", True, "attr", None, ["SK:765-801", "PRE:360-374"], "Only weight, value, damage, armor rating, speed, reach, stagger, critical fields and light duration are carried, from DATA, ENIT, DNAM and CRDT of ALCH AMMO APPA ARMO BOOK EYES HDPT INGR KEYM LIGH MISC SLGM WEAP. Never forward a whole DATA or DNAM."),
    ("EffectStats", True, "attr", None, ["SK:1435-1445", "PRE:288-292"], "MGEF DATA only partly: AI delay time and three FormIDs (associated item, equip ability, perk to apply)."), ("EnchantmentStats", True, "attr", None, ["SK:1426-1431", "PRE:301-305"], "ENCH ENIT only partly: cost, flags, charge time and two FormIDs; cast type, amount, target type and enchant type are not carried."), ("Graphics", True, "attr", None, ["SK:910-1037", "PRE:501-504"], "Field level inside DATA, DNAM and BOD2 for several types (for example LIGH light fields, ARMO biped flags). Signature list is approximate."), ("Sound", True, "attr", None, ["SK:804-866", "PRE:337-341", "COM:2160-2200"], "Not whole records: SNDR carries GNAM, ONAM, ANAM, BNAM and LNAM only (LNAM partly) and never CNAM, SNAM, FNAM or the CTDA conditions. Other types carry only their sound fields. Signatures outside SNDR, SOPM and SOUN are approximate."), ("Invent.Add", False, "entries", "SAFE_IF", ["SK:1039", "MRG:291-301", "COM:44-72"], "Entry merge keyed by item FormID over NPC_, CONT and COBJ (not OTFT). SAFE only as an entry merge, never as a whole CNTO/COED replacement, and only if COED's second dword is remapped only when the owner is an NPC_ (see FORMID_LAYOUT)."), ("Invent.Change", False, "entries", None, ["MRG:291-301", "COM:44-72"], "Entry merge, same layout."), ("Invent.Remove", False, "entries", "SAFE_IF", ["SK:1039", "MRG:291-301", "COM:44-72"], "Same as Invent.Add."), ("Outfits.Add", False, "entries", "SAFE", ["MRG:304-309", "CR:700-707"], "OTFT INAM is a FormID array; merge as a set."), ("Outfits.Remove", False, "entries", "SAFE", ["MRG:304-309", "CR:700-707"], "Same as Outfits.Add."), ("Relev", False, "entries", "SAFE_IF", ["SK:748", "SK:232", "MRG:861-873", "CR:410-500", "SKR:1871-1885", "SKR:339-345"], "Leveled-list merge over LVLI, LVLN and LVSP: entries by listId plus LVLD chance-none, LVLG global (LVLI and LVLN only; LVLN also copies its model) and LVLF flags (Relev replaces them). Merge only, never a whole-record forward; keep the 255 entry cap."), ("Delev", False, "entries", "SAFE_IF", ["SK:748", "SK:232", "MRG:861-873", "CR:410-500", "SKR:1871-1885", "SKR:339-345"], "Same as Relev; Delev removes entries and does not replace the top attributes."), ("Actors.Spells", False, "entries", "SAFE_IF", ["PG:184-185", "MRG:504-560", "COM:2285-2297"], "NPC_ SPLO FormID list plus SPCT count (regenerate the count). Merge as a set of added and deleted spells."), ("Actors.SpellsForceAdd", False, "entries", None, ["MRG:504-560"], "Force-add variant of Actors.Spells."), ("Actors.AIPackages", False, "entries", "SAFE_IF", ["PG:184", "MRG:378-430", "COM:153-157"], "NPC_ PKID FormID list; order matters, so merge with position-aware insertion, never a blind replace."), ("Actors.AIPackagesForceAdd", False, "entries", None, ["MRG:378-430"], "Force-add variant."),
    ("Actors.Factions.Add", False, "entries", "SAFE_IF", ["PG:184", "MRG:331-350", "COM:568-580", "BOSH:218-248"], "NPC_ SNAM is 8 bytes (faction FormID, rank byte, 3 unused) keyed by faction. The legacy tags Factions and Actors.Factions expand to Add, Change and Remove."), ("Actors.Factions.Change", False, "entries", "SAFE_IF", ["MRG:331-350", "COM:568-580", "BOSH:218-248"], "Same as Actors.Factions.Add."), ("Actors.Factions.Remove", False, "entries", "SAFE_IF", ["MRG:331-350", "COM:568-580", "BOSH:218-248"], "Same as Actors.Factions.Add."), ("NPC.Perks.Add", False, "entries", None, ["MRG:279-289", "COM:1468-1484", "BOSH:221-223"], "PRKR is 8 bytes (perk FormID, rank, 3 unused) keyed by perk. Actors.Perks.* are legacy aliases."), ("NPC.Perks.Change", False, "entries", None, ["MRG:279-289", "COM:1468-1484"], "Same layout."), ("NPC.Perks.Remove", False, "entries", None, ["MRG:279-289", "COM:1468-1484"], "Same layout."), ("Relations.Add", False, "entries", None, ["SK:1421", "MRG:355-365", "COM:1987-1998"], "FACT XNAM (faction FormID, modifier int32, group combat reaction). The legacy tag Relations expands to Add and Change; Derel to Remove."), ("Relations.Change", False, "entries", None, ["MRG:355-365", "COM:1987-1998"], "Same layout."), ("Relations.Remove", False, "entries", None, ["MRG:355-365", "COM:1987-1998"], "Same layout."), ("R.Relations.Add", False, "entries", None, ["MRG:312-322"], "RACE XNAM, same entry layout."), ("R.Relations.Change", False, "entries", None, ["MRG:312-322"], "RACE XNAM."), ("R.Relations.Remove", False, "entries", None, ["MRG:312-322"], "RACE XNAM."), ("R.AddSpells", False, "entries", None, ["MRG:936-960"], "RACE SPLO merge."), ("R.ChangeSpells", False, "entries", None, ["MRG:936-960"], "RACE SPLO merge."), ("Actors.ACBS", True, "attr", None, ["SK:1125-1145", "SKR:2159-2164"], "Most ACBS fields, but not template_flags and not the use-template flag; so never forward the whole ACBS."), ("Actors.AIData", True, "attr", None, ["SK:1146-1150", "SKR:2180-2183"], "AIDT fields except the unknown byte."), ("Actors.Stats", True, "attr", None, ["SK:1154-1166", "SKR:2190-2205"], "DNAM skill values, offsets, health, magicka and stamina; not the far-away model distance, geared-up weapons or padding."), ("Actors.RecordFlags", False, "attr", None, ["SK:1151"], "Record header flags (flags1), not a subrecord."), ("Actors.CombatStyle", False, "attr", None, ["SK:1170", "COM:345-350"], "ZNAM FormID."), ("Actors.DeathItem", False, "attr", None, ["SK:1171", "COM:386-390"], "INAM FormID."), ("Actors.Voice", False, "attr", None, ["SK:1172", "COM:2403-2407"], "VTCK FormID."), ("Actors.Factions", False, "entries", None, [], ""), ("NPC.AIPackageOverrides", False, "attr", None, ["SK:1173-1178", "COM:1496-1505"], "SPOR, OCOR, GWOR and ECOR FormIDs."), ("NPC.AttackRace", False, "attr", None, ["SK:1179", "COM:225-229"], "ATKR FormID."), ("NPC.Class", False, "attr", None, ["SK:1180", "COM:1432-1436"], "CNAM FormID."), ("NPC.CrimeFaction", False, "attr", None, ["SK:1181", "COM:1456-1466"], "CRIF FormID."), ("NPC.DefaultOutfit", False, "attr", None, ["SK:1182", "COM:1456-1466"], "DOFT only; the sleeping outfit SOFT is not carried."), ("NPC.Race", False, "attr", None, ["SK:1183", "COM:1682-1688"], "RNAM FormID."), ("R.Body-Size-F", True, "attr", None, ["SK:1448-1453"], "Two floats inside RACE DATA."), ("R.Body-Size-M", True, "attr", None, ["SK:1448-1453"], "Two floats inside RACE DATA."), ("R.Description", False, "attr", None, ["SK:1452"], "RACE DESC."), ("R.Skills", True, "attr", None, ["SK:1453"], "Skill bonuses inside RACE DATA."), ("R.Stats", True, "attr", None, ["SK:1454-1459"], "Health, magicka, stamina, carry weight, regen and unarmed fields inside RACE DATA."), ("R.Voice-F", True, "attr", None, ["SK:1460-1465", "COM:1787-1800"], "Female FormID inside the two-FormID RACE VTCK."), ("R.Voice-M", True, "attr", None, ["SK:1460-1465", "COM:1787-1800"], "Male FormID inside the two-FormID RACE VTCK."),
    ("C.Acoustic", False, "cell", "SAFE", ["SK:871", "SKR:956", "PRE:386-499"], "XCAS FormID."), ("C.Climate", True, "cell", "SAFE_IF", ["SK:872", "SKR:876-886", "SKR:912-914", "SKR:955"], "XCCM FormID plus the show-sky bit (bit 7 of the first DATA byte). XCCM alone is safe; the bit must not be taken from a whole DATA."), ("C.Encounter", False, "cell", "SAFE", ["SK:873", "SKR:957"], "XEZN FormID."), ("C.ForceHideLand", True, "cell", None, ["SK:874", "SKR:916-917", "BOSH:229"], "Only the land-flags byte (offset 8) of XCLC; the cell coordinates are not carried. Legacy name C.GridFlags."), ("C.ImageSpace", False, "cell", "SAFE", ["SK:875", "SKR:959"], "XCIM FormID."), ("C.Light", False, "cell", "SAFE", ["SK:877-891", "SKR:918-942"], "The whole XCLL struct (all lighting fields and the inherit flags; older plugins have shorter XCLL, copy the bytes as they are) plus the LTMP light-template FormID. Not LNAM. XCLL holds no FormIDs."), ("C.Location", False, "cell", "SAFE", ["SK:892", "SKR:949"], "XLCN FormID."), ("C.LockList", False, "cell", "SAFE", ["SK:893", "SKR:953"], "XILL FormID."), ("C.MiscFlags", True, "cell", None, ["SK:894-895", "SKR:876-886"], "Four bits of the first DATA byte: interior, cannot fast travel, no LOD water, hand changed."), ("C.Music", False, "cell", "SAFE", ["SK:896", "SKR:958"], "XCMO FormID."), ("C.Name", False, "cell", None, ["SK:897", "SKR:910"], "FULL."), ("C.Owner", True, "cell", None, ["SK:898", "COM:1507-1519", "SKR:876-886"], "XOWN FormID and XRNK int32 together plus the public-place bit (bit 5 of the first DATA byte). Shares DATA with C.Climate, C.Water and C.MiscFlags."), ("C.RecordFlags", False, "cell", None, ["SK:899"], "Record header flags (flags1), not the DATA flags."), ("C.Regions", False, "cell", "SAFE", ["SK:900", "COM:1839-1843", "SKR:948"], "XCLR FormID array, kept sorted; a set."), ("C.SkyLighting", True, "cell", None, ["SK:901", "SKR:887-889", "SKR:912-914"], "The use-sky-lighting flag, the second byte of DATA; not XCLL."), ("C.Water", True, "cell", "UNSAFE", ["SK:902-904", "SK:905", "SKR:876-886", "SKR:946-954"], "XCLW water height (exterior cells only; interior cells skip it), XNAM noise texture, XCWT water FormID, XWEM environment map and the has-water bit (bit 1 of the first DATA byte). The bit makes it partial; forward the others without the bit and the cell can name a water that is switched off."),
)
TAG_FACTS = {r[0]: _f(*r[1:]) for r in _FACT_ROWS if r[0] != "Actors.Factions"}
FORMID_LAYOUT = {
    **{("CELL", k): dict(size=4, fids=(0,), src=[s]) for k, s in (("XCAS", "SKR:956"), ("XCCM", "SKR:955"), ("XEZN", "SKR:957"), ("XCIM", "SKR:959"), ("LTMP", "SKR:942"), ("XLCN", "SKR:949"), ("XILL", "SKR:953"), ("XCMO", "SKR:958"), ("XCWT", "SKR:951"), ("XOWN", "COM:1507-1519"))},
    ("CELL", "XCLR"): dict(element=4, fids=(0,), src=["COM:1839-1843"]), ("CELL", "XCLL"): dict(size=None, fids=(), src=["SKR:918-941"]), ("*", "OBND"): dict(size=12, fids=(), src=["COM:272-278"]), ("*", "KSIZ"): dict(size=4, fids=(), src=["COM:906-914"]), ("*", "KWDA"): dict(element=4, fids=(0,), src=["COM:906-914"]),
    ("NPC_", "SPCT"): dict(size=4, fids=(), src=["COM:2285-2289"]), ("NPC_", "SPLO"): dict(size=4, fids=(0,), src=["COM:2292-2296", "SKR:2171"]), ("NPC_", "PKID"): dict(size=4, fids=(0,), src=["COM:153-157", "SKR:2184"]), ("NPC_", "SNAM"): dict(size=8, fids=(0,), src=["COM:568-580"]), ("NPC_", "PRKR"): dict(size=8, fids=(0,), src=["COM:1468-1484"]), ("*", "COCT"): dict(size=4, fids=(), src=["COM:56-72"]),
    ("*", "CNTO"): dict(size=8, fids=(0,), src=["COM:56-72"]), ("*", "COED"): dict(size=12, fids=(0,), conditional_fids=(4,), src=["COM:44-53"]), ("OTFT", "INAM"): dict(element=4, fids=(0,), src=["CR:700-707"]), **{(t, "LVLO"): dict(size=12, fids=(4,), src=["SKR:339-345"]) for t in ("LVLI", "LVLN", "LVSP")}, ("*", "LLCT"): dict(size=1, fids=(), src=["COM:75-95"]), ("*", "LVLD"): dict(size=1, fids=(), src=["COM:1098-1103"]), ("*", "LVLF"): dict(size=1, fids=(), src=["COM:1122-1125"]), ("*", "LVLG"): dict(size=4, fids=(0,), src=["COM:1131-1135"]),
}
PHASE1_TAGS = {**{k: (k,) for k in ("Keywords", "C.ImageSpace", "C.Acoustic", "C.Encounter", "C.Location", "C.Music", "C.LockList", "C.Regions", "C.Water", "C.Climate", "C.Light", "Invent.Add", "Invent.Remove", "Actors.Spells", "Actors.AIPackages", "Relev", "Delev", "ObjectBounds")}, "Factions": ("Actors.Factions.Add", "Actors.Factions.Change", "Actors.Factions.Remove"), "Outfits": ("Outfits.Add", "Outfits.Remove")}
TAG_ALIASES = {"Actors.Factions": ["Actors.Factions.Add", "Actors.Factions.Change", "Actors.Factions.Remove"], "Actors.Perks.Add": ["NPC.Perks.Add"], "Actors.Perks.Change": ["NPC.Perks.Change"], "Actors.Perks.Remove": ["NPC.Perks.Remove"], "Body-Size-F": ["R.Body-Size-F"], "Body-Size-M": ["R.Body-Size-M"], "C.GridFlags": ["C.ForceHideLand"], "Derel": ["Relations.Remove"], "Factions": ["Actors.Factions.Add", "Actors.Factions.Change", "Actors.Factions.Remove"], "Invent": ["Invent.Add", "Invent.Remove"], "InventOnly": ["Invent.Add", "Invent.Remove"], "R.Relations": ["R.Relations.Add", "R.Relations.Change", "R.Relations.Remove"], "Relations": ["Relations.Add", "Relations.Change"], "Voice-F": ["R.Voice-F"], "Voice-M": ["R.Voice-M"]}
INACTIVE_FOR_SSE = {"Scripts", "NPC.Eyes", "NPC.Hair", "NPC.FaceGen", "NpcFaces", "NpcFacesForceFullImport", "R.Body-F", "R.Body-M", "R.Eyes", "R.Hair", "R.Head", "R.Mouth", "R.Teeth", "R.Ears", "R.Attributes-F", "R.Attributes-M"}
UNKNOWN_TO_WB = {"C.Region", "C.Imagespace", "C.Locklist", "NPC.HairOnly", "Actors.Perks"}
NON_FIELD_TAGS = {"NoMerge", "Deactivate", "Filter", "IIM", "MustBeActiveIfImported", "IgnoreDirty"}
def tag_facts(tag): return [TAG_FACTS[t] for t in TAG_ALIASES.get(tag, [tag]) if t in TAG_FACTS]
def check_citation(text): return bool((f := _CITATION.match(text)) and f.group(1) in WB_SOURCES and 0 < int(f.group(2)) <= int(f.group(3) or f.group(2)))
def tags_covering(record_type, subrecord, tag_names):
    rt, sub = (record_type.decode() if isinstance(record_type, bytes) else str(record_type)), (subrecord.decode() if isinstance(subrecord, bytes) else str(subrecord))
    return [name for name in (t for n in tag_names for t in TAG_ALIASES.get(n, [n])) if any((ts is None or rt in ts) and (ss is None or sub in ss) for ts, ss in TAG_COVERAGE.get(name, ()))]
def _crc_value(value):
    if isinstance(value, int): return value & 0xffffffff
    try: return int(str(value).strip(), 16) & 0xffffffff
    except ValueError: return None
def _count(value):
    try: return int(value)
    except (TypeError, ValueError): return 0
def cleaning_entries(masterlist, plugin_name):
    out = {"dirty": [], "clean": []}
    for entry in masterlist.entries_for(plugin_name):
        for key in ("dirty", "clean"):
            for item in _list(entry.raw.get(key)):
                if isinstance(item, dict) and (crc := _crc_value(item.get("crc"))) is not None:
                    out[key].append({"crc": crc, "util": str(item.get("util", "")), **({"itm": _count(item.get("itm")), "udr": _count(item.get("udr")), "nav": _count(item.get("nav"))} if key == "dirty" else {})})
    return out
def file_crc32(path):
    crc = 0
    with open(path, "rb") as h:
        for blk in iter(lambda: h.read(1 << 20), b""): crc = zlib.crc32(blk, crc)
    return crc & 0xffffffff
def cleaning_status(masterlist, plugin_name, crc):
    info = cleaning_entries(masterlist, plugin_name)
    return next(((key, row) for key in ("dirty", "clean") for row in info[key] if row["crc"] == crc), ("unknown", None))

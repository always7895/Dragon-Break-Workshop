"""LOOT masterlist reader: Bash Tags, patch messages, conditions and TES4 {{BASH:...}} tags."""
import contextlib, os, re, struct, zlib
from pathlib import Path
from modops_conflicts import COMPRESSED, decompress_record, iter_subrecords
from modops_shared import read_json, sha256_bytes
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
    for i in range(max(len(a), len(b))):
        x, y = (a[i] if i < len(a) else 0), (b[i] if i < len(b) else 0)
        kx, ky = ((1, x) if isinstance(x, int) else (0, x)), ((1, y) if isinstance(y, int) else (0, y))
        if kx != ky: return -1 if kx < ky else 1
    return 0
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
        if is_regex_name(last) and self.list_dir is not None:
            names, rx = self.list_dir(norm.rsplit("/", 1)[0] if "/" in norm else ""), self.regex(last)
            return UNKNOWN if names is None or rx is None else any(rx.fullmatch(n) for n in names)
        return UNKNOWN if self.files is None or (res := self.files(norm)) is None else bool(res)
    def count_files(self, path):
        if self.list_dir is None: return UNKNOWN
        norm = str(path)
        names, rx = self.list_dir(norm.rsplit("/", 1)[0] if "/" in norm else ""), self.regex(norm.rsplit("/", 1)[-1])
        return UNKNOWN if names is None or rx is None else sum(1 for n in names if rx.fullmatch(n))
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
            return (UNKNOWN if (rx := ctx.regex(strs[0])) is None else any(rx.fullmatch(n) for n in ctx.active)) if is_regex_name(strs[0]) else (strs[0].casefold() in ctx.active)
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
    def _build(self):
        self._index, stack = {}, []
        for root in self.data_roots:
            if root.is_dir(): stack.append((root, ""))
            while stack:
                folder, prefix = stack.pop()
                with contextlib.suppress(PermissionError), os.scandir(folder) as it:
                    for entry in it:
                        rel = prefix + entry.name.casefold()
                        if entry.is_dir(follow_symlinks=False): stack.append((entry.path, rel + "/"))
                        elif entry.is_file(): self._index[rel] = Path(entry.path)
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
HEADER_FLAGS = "~FLAGS"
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
TAG_FACTS = {r[0]: _f(*r[1:]) for r in read_json(Path(__file__).resolve().parents[1] / "config" / "bash-tag-facts.json")}
FORMID_LAYOUT = {
    **{("CELL", k): dict(size=4, fids=(0,), src=[s]) for k, s in (("XCAS", "SKR:956"), ("XCCM", "SKR:955"), ("XEZN", "SKR:957"), ("XCIM", "SKR:959"), ("LTMP", "SKR:942"), ("XLCN", "SKR:949"), ("XILL", "SKR:953"), ("XCMO", "SKR:958"), ("XCWT", "SKR:951"), ("XOWN", "COM:1507-1519"))},
    ("CELL", "XCLR"): dict(element=4, fids=(0,), src=["COM:1839-1843"]), ("CELL", "XCLL"): dict(size=None, fids=(), src=["SKR:918-941"]), ("*", "OBND"): dict(size=12, fids=(), src=["COM:272-278"]), ("*", "KSIZ"): dict(size=4, fids=(), src=["COM:906-914"]), ("*", "KWDA"): dict(element=4, fids=(0,), src=["COM:906-914"]),
    ("NPC_", "SPCT"): dict(size=4, fids=(), src=["COM:2285-2289"]), ("NPC_", "SPLO"): dict(size=4, fids=(0,), src=["COM:2292-2296", "SKR:2171"]), ("NPC_", "PKID"): dict(size=4, fids=(0,), src=["COM:153-157", "SKR:2184"]), ("NPC_", "SNAM"): dict(size=8, fids=(0,), src=["COM:568-580"]), ("NPC_", "PRKR"): dict(size=8, fids=(0,), src=["COM:1468-1484"]), ("*", "COCT"): dict(size=4, fids=(), src=["COM:56-72"]),
    ("*", "CNTO"): dict(size=8, fids=(0,), src=["COM:56-72"]), ("*", "COED"): dict(size=12, fids=(0,), conditional_fids=(4,), src=["COM:44-53"]), ("OTFT", "INAM"): dict(element=4, fids=(0,), src=["CR:700-707"]), **{(t, "LVLO"): dict(size=12, fids=(4,), src=["SKR:339-345"]) for t in ("LVLI", "LVLN", "LVSP")}, ("*", "LLCT"): dict(size=1, fids=(), src=["COM:75-95"]), ("*", "LVLD"): dict(size=1, fids=(), src=["COM:1098-1103"]), ("*", "LVLF"): dict(size=1, fids=(), src=["COM:1122-1125"]), ("*", "LVLG"): dict(size=4, fids=(0,), src=["COM:1131-1135"]),
}
PHASE1_TAGS = {**{k: (k,) for k in ("Keywords", "C.ImageSpace", "C.Acoustic", "C.Encounter", "C.Location", "C.Music", "C.LockList", "C.Regions", "C.Water", "C.Climate", "C.Light", "Invent.Add", "Invent.Remove", "Actors.Spells", "Actors.AIPackages", "Relev", "Delev", "ObjectBounds")}, "Factions": ("Actors.Factions.Add", "Actors.Factions.Change", "Actors.Factions.Remove"), "Outfits": ("Outfits.Add", "Outfits.Remove")}
TAG_ALIASES = {"Actors.Factions": ["Actors.Factions.Add", "Actors.Factions.Change", "Actors.Factions.Remove"], "Actors.Perks.Add": ["NPC.Perks.Add"], "Actors.Perks.Change": ["NPC.Perks.Change"], "Actors.Perks.Remove": ["NPC.Perks.Remove"], "Body-Size-F": ["R.Body-Size-F"], "Body-Size-M": ["R.Body-Size-M"], "C.GridFlags": ["C.ForceHideLand"], "Derel": ["Relations.Remove"], "Factions": ["Actors.Factions.Add", "Actors.Factions.Change", "Actors.Factions.Remove"], "Invent": ["Invent.Add", "Invent.Remove"], "InventOnly": ["Invent.Add", "Invent.Remove"], "R.Relations": ["R.Relations.Add", "R.Relations.Change", "R.Relations.Remove"], "Relations": ["Relations.Add", "Relations.Change"], "Voice-F": ["R.Voice-F"], "Voice-M": ["R.Voice-M"]}
def tags_covering(record_type, subrecord, tag_names):
    rt, sub = (record_type.decode() if isinstance(record_type, bytes) else str(record_type)), (subrecord.decode() if isinstance(subrecord, bytes) else str(subrecord))
    return [name for name in (t for n in tag_names for t in TAG_ALIASES.get(n, [n])) if any((ts is None or rt in ts) and (ss is None or sub in ss) for ts, ss in TAG_COVERAGE.get(name, ()))]
def file_crc32(path):
    crc = 0
    with open(path, "rb") as h:
        for blk in iter(lambda: h.read(1 << 20), b""): crc = zlib.crc32(blk, crc)
    return crc & 0xffffffff

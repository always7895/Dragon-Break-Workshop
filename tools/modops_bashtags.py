"""LOOT masterlist reader: Bash Tags, patch messages, conditions and TES4 {{BASH:...}} tags.

Standard library only. The YAML reader handles exactly the subset the LOOT masterlist uses (block
mappings and sequences, flow lists and mappings, quoted and plain scalars, anchors, aliases and
`<<` merges). Conditions use three-valued logic: a function or a fact that is not supported or not
known gives UNKNOWN, never a guess, and `and`/`or`/`not` follow Kleene rules.
"""
from __future__ import annotations

import hashlib
import re
import struct
import zlib
from pathlib import Path

from modops_conflicts import iter_subrecords


class Unknown:
    """The third truth value of a condition. Falsy, so it must be compared with `is UNKNOWN`."""

    _instance = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __bool__(self):
        return False

    def __repr__(self):
        return "UNKNOWN"


UNKNOWN = Unknown()


class MasterlistError(ValueError):
    """Masterlist that does not parse in the supported subset, or does not match its pin."""


# ---------------------------------------------------------------- YAML subset

def _scan(text):
    """(text without a trailing comment, open quote char or None) for one logical line."""
    quote = None
    i = 0
    while i < len(text):
        c = text[i]
        if quote == "'":
            if c == "'":
                if text[i + 1:i + 2] == "'":
                    i += 1
                else:
                    quote = None
        elif quote == '"':
            if c == "\\":
                i += 1
            elif c == '"':
                quote = None
        elif c in "'\"" and (i == 0 or text[i - 1] in " \t[{,:-"):
            quote = c
        elif c == "#" and (i == 0 or text[i - 1] in " \t"):
            return text[:i], None
        i += 1
    return text, quote


def _strip_comment(text):
    return _scan(text)[0]


def _plain(text):
    text = text.strip()
    if text in ("~", "null", "Null", "NULL", ""):
        return None
    if text in ("true", "True"):
        return True
    if text in ("false", "False"):
        return False
    if re.fullmatch(r"-?\d+", text):
        return int(text)
    return text


def _quoted(text, pos):
    """Parse a quoted scalar starting at text[pos]; return (value, next position)."""
    quote = text[pos]
    out = []
    i = pos + 1
    while i < len(text):
        c = text[i]
        if quote == "'":
            if c == "'":
                if text[i + 1:i + 2] == "'":
                    out.append("'")
                    i += 2
                    continue
                return "".join(out), i + 1
        elif c == "\\":
            nxt = text[i + 1:i + 2]
            out.append({"n": "\n", "t": "\t", '"': '"', "\\": "\\", "/": "/", "0": "\0"}.get(nxt, nxt))
            i += 2
            continue
        elif c == '"':
            return "".join(out), i + 1
        out.append(c)
        i += 1
    raise MasterlistError(f"unterminated quoted scalar: {text[pos:pos + 40]!r}")


class _Flow:
    def __init__(self, text, anchors):
        self.s = text
        self.i = 0
        self.anchors = anchors

    def _ws(self):
        while self.i < len(self.s) and self.s[self.i] in " \t\n":
            self.i += 1

    def value(self):
        self._ws()
        if self.i >= len(self.s):
            raise MasterlistError("empty flow value")
        c = self.s[self.i]
        if c == "[":
            self.i += 1
            items = []
            while True:
                self._ws()
                if self.s[self.i:self.i + 1] == "]":
                    self.i += 1
                    return items
                items.append(self.value())
                self._ws()
                if self.s[self.i:self.i + 1] == ",":
                    self.i += 1
        if c == "{":
            self.i += 1
            out = {}
            while True:
                self._ws()
                if self.s[self.i:self.i + 1] == "}":
                    self.i += 1
                    return out
                key = self.scalar(stop=":,}")
                self._ws()
                if self.s[self.i:self.i + 1] == ":":
                    self.i += 1
                    val = self.value()
                else:
                    val = None
                out[key] = val
                self._ws()
                if self.s[self.i:self.i + 1] == ",":
                    self.i += 1
        if c == "*":
            name = self.scalar(stop=",]}")
            return self.anchors[name[1:]]
        return self.scalar(stop=",]}")

    def scalar(self, stop):
        self._ws()
        c = self.s[self.i:self.i + 1]
        if c in ("'", '"'):
            value, self.i = _quoted(self.s, self.i)
            return value
        start = self.i
        while self.i < len(self.s) and self.s[self.i] not in stop:
            if self.s[self.i] == ":" and ":" in stop and self.s[self.i + 1:self.i + 2] not in (" ", ""):
                self.i += 1
                continue
            self.i += 1
        raw = self.s[start:self.i].strip()
        if raw.startswith("*"):
            return raw
        return _plain(raw)


def _flow_complete(text):
    depth, quote, i = 0, None, 0
    while i < len(text):
        c = text[i]
        if quote == "'":
            if c == "'":
                if text[i + 1:i + 2] == "'":
                    i += 1
                else:
                    quote = None
        elif quote == '"':
            if c == "\\":
                i += 1
            elif c == '"':
                quote = None
        elif c in "'\"":
            quote = c
        elif c in "[{":
            depth += 1
        elif c in "]}":
            depth -= 1
        i += 1
    return depth <= 0 and quote is None


def _find_key(text):
    """(key, rest) when `text` is `key: rest`, else None. Quoted keys are supported."""
    if not text:
        return None
    if text[0] in ("'", '"'):
        try:
            key, pos = _quoted(text, 0)
        except MasterlistError:
            return None
        rest = text[pos:].lstrip()
        if rest.startswith(":") and (len(rest) == 1 or rest[1] == " "):
            return key, rest[1:].strip()
        return None
    if text[0] in "[{*&":
        return None
    m = re.match(r"([^:]+?)\s*:(?:\s+(.*))?$", text)
    if m and not text.startswith("- "):
        return m.group(1).strip(), (m.group(2) or "").strip()
    return None


def parse_yaml(text):
    """Parse the masterlist's YAML subset into dicts, lists and scalars."""
    lines = []
    buffer = None
    for raw in text.lstrip(chr(0xfeff)).splitlines():
        if buffer is not None:
            # a quoted scalar or flow collection continues: fold the line in with one space
            buffer[1] += " " + raw.strip()
        else:
            if not raw.strip():
                continue
            buffer = [len(raw) - len(raw.lstrip(" ")), raw.strip()]
            if "\t" in raw[:buffer[0] + 1]:
                raise MasterlistError("tab indentation is not supported")
        line, quote = _scan(buffer[1])
        if quote is not None:
            continue
        line = line.strip()
        if not line:
            buffer = None
            continue
        if _is_open_flow(line):
            buffer[1] = line
            continue
        lines.append((buffer[0], line))
        buffer = None
    if buffer is not None:
        raise MasterlistError("unterminated quoted scalar or flow collection")
    anchors = {}
    result, pos = _block(lines, 0, 0, anchors)
    if pos != len(lines):
        raise MasterlistError(f"unparsed content at line item {pos}: {lines[pos][1][:60]!r}")
    return result


def _is_open_flow(body):
    """True when the value of this line starts a flow collection that is not closed on it."""
    text = body
    while text.startswith("- "):
        text = text[2:].lstrip()
    found = _find_key(text)
    value = found[1] if found is not None else text
    value = re.sub(r"^&\S+\s*", "", value)
    return value[:1] in ("[", "{") and not _flow_complete(value)


def _block(lines, pos, indent, anchors):
    if pos >= len(lines):
        return None, pos
    ind, body = lines[pos]
    if body.startswith("- ") or body == "-":
        return _sequence(lines, pos, ind, anchors)
    if _find_key(body) is not None:
        return _mapping(lines, pos, ind, anchors)
    # a lone scalar / flow / alias line
    return _inline(body, anchors), pos + 1


def _inline(rest, anchors):
    """Parse the value text that follows `key:` or `- ` when it is on the same line."""
    anchor = None
    m = re.match(r"&(\S+)\s*(.*)$", rest)
    if m:
        anchor, rest = m.group(1), m.group(2)
    if rest.startswith("*"):
        value = anchors[rest[1:].strip()]
    elif rest[:1] in ("[", "{"):
        flow = _Flow(rest, anchors)
        value = flow.value()
    elif rest[:1] in ("'", '"'):
        value, end = _quoted(rest, 0)
        if rest[end:].strip():
            raise MasterlistError(f"trailing text after quoted scalar: {rest[:60]!r}")
    elif rest[:1] in ("|", ">"):
        raise MasterlistError("block scalars are not supported")
    else:
        value = _plain(rest)
    if anchor is not None:
        anchors[anchor] = value
    return value


def _sequence(lines, pos, indent, anchors):
    items = []
    while pos < len(lines) and lines[pos][0] == indent and (
            lines[pos][1].startswith("- ") or lines[pos][1] == "-"):
        body = lines[pos][1]
        rest = body[1:].lstrip(" ")
        offset = indent + (len(body) - len(rest))
        if not rest:
            nxt = pos + 1
            if nxt < len(lines) and lines[nxt][0] > indent:
                value, pos = _block(lines, nxt, lines[nxt][0], anchors)
            else:
                value, pos = None, nxt
            items.append(value)
            continue
        anchor = None
        m = re.match(r"&(\S+)$", rest)
        if m:
            anchor = m.group(1)
            nxt = pos + 1
            if nxt < len(lines) and lines[nxt][0] > indent:
                value, pos = _block(lines, nxt, lines[nxt][0], anchors)
            else:
                value, pos = None, nxt
            anchors[anchor] = value
            items.append(value)
            continue
        if _find_key(rest) is not None:
            # `- key: value` opens a mapping whose indent is the column of `key`
            lines[pos] = (offset, rest)
            value, pos = _mapping(lines, pos, offset, anchors)
            items.append(value)
            continue
        items.append(_inline(rest, anchors))
        pos += 1
    return items, pos


def _mapping(lines, pos, indent, anchors):
    out = {}
    merges = []
    while pos < len(lines) and lines[pos][0] == indent:
        found = _find_key(lines[pos][1])
        if found is None:
            break
        key, rest = found
        pos += 1
        anchor = None
        m = re.match(r"&(\S+)\s*(.*)$", rest)
        if m:
            anchor, rest = m.group(1), m.group(2)
        if rest:
            value = _inline(rest, anchors)
        else:
            nxt = pos
            if nxt < len(lines) and (lines[nxt][0] > indent or (
                    lines[nxt][0] == indent and (lines[nxt][1].startswith("- ") or lines[nxt][1] == "-"))):
                value, pos = _block(lines, nxt, lines[nxt][0], anchors)
            else:
                value = None
        if anchor is not None:
            anchors[anchor] = value
        if key == "<<":
            merges.append(value)
        else:
            out[key] = value
    merged = {}
    for source in merges:
        for item in (source if isinstance(source, list) else [source]):
            if isinstance(item, dict):
                merged.update(item)
    merged.update(out)
    return merged, pos


# ---------------------------------------------------------------- masterlist model

REGEX_CHARS = set(":\\*?|")


def is_regex_name(name):
    """LOOT treats a plugin name as a regular expression when it holds any of : \\ * ? |"""
    return any(c in REGEX_CHARS for c in str(name))


def _list(value):
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def _text(content):
    """Message content is a string, or a list of {lang, text}; prefer English."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        for row in content:
            if isinstance(row, dict) and str(row.get("lang", "")).lower().startswith("en"):
                return str(row.get("text", ""))
        for row in content:
            if isinstance(row, dict) and "text" in row:
                return str(row["text"])
            if isinstance(row, str):
                return row
    return ""


_LINK = re.compile(r"\[([^\]]*)\]\((https?://[^)\s]+)\)")
_URL = re.compile(r"https?://[^\s)\]>'\"]+")
NEXUS_MOD = re.compile(
    r"https?://(?:www\.)?nexusmods\.com/(?P<game>[a-z0-9]+)/mods/(?P<id>\d+)", re.I)


def format_message(content, subs):
    """Fill {0}, {1} ... of a message with its substitutions (missing ones stay as written)."""
    text = _text(content)
    parts = [str(s) for s in _list(subs)]

    def repl(m):
        idx = int(m.group(1))
        return parts[idx] if idx < len(parts) else m.group(0)

    return re.sub(r"\{(\d+)\}", repl, text)


def message_urls(text):
    """Every http(s) URL in a message, with the Nexus mod id when it is a Nexus mod page."""
    seen, rows = set(), []
    for _label, url in _LINK.findall(text):
        seen.add(url)
        rows.append(url)
    for url in _URL.findall(text):
        url = url.rstrip(".,;")
        if url not in seen and not any(url in other for other in seen):
            seen.add(url)
            rows.append(url)
    out = []
    for url in rows:
        m = NEXUS_MOD.match(url)
        out.append({"url": url, "nexus_game": m.group("game").lower() if m else None,
                    "nexus_mod_id": int(m.group("id")) if m else None})
    return out


class Tag:
    """One Bash Tag entry of a plugin: name, whether it is a removal (`-Name`) and its condition."""

    def __init__(self, name, remove=False, condition=None):
        self.name, self.remove, self.condition = name, remove, condition

    def __repr__(self):
        return f"Tag({'-' if self.remove else ''}{self.name}, if={self.condition!r})"


class Message:
    def __init__(self, kind, content, subs, condition, raw=None):
        self.kind, self.content, self.subs, self.condition = kind, content, subs, condition
        self.raw = raw or {}

    @property
    def text(self):
        return format_message(self.content, self.subs)

    def __repr__(self):
        return f"Message({self.kind}, {self.text[:50]!r})"


class PluginEntry:
    def __init__(self, raw):
        self.raw = raw
        self.name = str(raw.get("name", ""))
        self.regex = is_regex_name(self.name)
        self._pattern = None
        self.position = 0
        self.tags = [t for t in (self._tag(x) for x in _list(raw.get("tag"))) if t is not None]
        self.messages = [Message(str(m.get("type", "say")), m.get("content"), _list(m.get("subs")),
                                 m.get("condition"), m)
                         for m in _list(raw.get("msg")) if isinstance(m, dict)]
        self.inc = [self._file(x) for x in _list(raw.get("inc"))]
        self.req = [self._file(x) for x in _list(raw.get("req"))]
        self.after = [self._file(x) for x in _list(raw.get("after"))]

    @staticmethod
    def _tag(item):
        if isinstance(item, str):
            return Tag(item[1:], True) if item.startswith("-") else Tag(item)
        if isinstance(item, dict) and "name" in item:
            name = str(item["name"])
            remove = name.startswith("-")
            return Tag(name[1:] if remove else name, remove, item.get("condition"))
        return None

    @staticmethod
    def _file(item):
        if isinstance(item, dict):
            return {"name": str(item.get("name", "")), "display": item.get("display"),
                    "condition": item.get("condition")}
        return {"name": str(item), "display": None, "condition": None}

    def matches(self, plugin_name):
        if not self.regex:
            return self.name.casefold() == str(plugin_name).casefold()
        if self._pattern is None:
            try:
                self._pattern = re.compile(self.name, re.I)
            except re.error:
                self._pattern = False
        return bool(self._pattern) and self._pattern.fullmatch(str(plugin_name)) is not None

    def __repr__(self):
        return f"PluginEntry({self.name!r})"


class Masterlist:
    def __init__(self, data, sha256=None):
        if not isinstance(data, dict):
            raise MasterlistError("masterlist root is not a mapping")
        self.sha256 = sha256
        self.bash_tags = [str(t) for t in _list(data.get("bash_tags"))]
        self.plugins = [PluginEntry(p) for p in _list(data.get("plugins")) if isinstance(p, dict)]
        for position, entry in enumerate(self.plugins):
            entry.position = position
        self._exact = {}
        self.regexes = []
        for entry in self.plugins:
            if entry.regex:
                self.regexes.append(entry)
            else:
                self._exact.setdefault(entry.name.casefold(), []).append(entry)

    def entries_for(self, plugin_name):
        """Every entry (exact and regex) that applies to `plugin_name`, in masterlist order."""
        rows = list(self._exact.get(str(plugin_name).casefold(), []))
        rows.extend(e for e in self.regexes if e.matches(plugin_name))
        rows.sort(key=lambda e: e.position)
        return rows


def load_masterlist(path, expected_sha256=None):
    """Read a masterlist file. With `expected_sha256` the hash must match or MasterlistError."""
    raw = Path(path).read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if expected_sha256 and digest.casefold() != str(expected_sha256).casefold():
        raise MasterlistError(f"masterlist sha256 {digest} does not match the pin {expected_sha256}")
    return Masterlist(parse_yaml(raw.decode("utf-8-sig")), digest)


# ---------------------------------------------------------------- conditions

_TOKEN = re.compile(r"""\s*(?:
    (?P<str>"(?:[^"\\]|\\.)*")
  | (?P<op>==|!=|<=|>=|<|>)
  | (?P<lp>\()|(?P<rp>\))|(?P<comma>,)
  | (?P<num>0[xX][0-9A-Fa-f]+)
  | (?P<word>[A-Za-z_0-9]+)
)""", re.X)


def _tokens(text):
    out, pos = [], 0
    text = text.strip()
    while pos < len(text):
        m = _TOKEN.match(text, pos)
        if not m or m.end() == pos:
            raise ValueError(f"cannot tokenize at {text[pos:pos + 20]!r}")
        pos = m.end()
        kind = m.lastgroup
        value = m.group(kind)
        if kind == "str":
            value = value[1:-1]  # regex backslashes stay as written
        out.append((kind, value))
    return out


def _kleene_and(a, b):
    if a is False or b is False:
        return False
    if a is UNKNOWN or b is UNKNOWN:
        return UNKNOWN
    return True


def _kleene_or(a, b):
    if a is True or b is True:
        return True
    if a is UNKNOWN or b is UNKNOWN:
        return UNKNOWN
    return False


def _kleene_not(a):
    return UNKNOWN if a is UNKNOWN else (not a)


def compare_versions(left, right):
    """-1, 0 or 1 for two version strings, comparing numeric and text parts piecewise."""
    def parts(v):
        return [int(p) if p.isdigit() else p.casefold() for p in re.findall(r"\d+|[A-Za-z]+", str(v))]
    a, b = parts(left), parts(right)
    for x, y in zip(a, b):
        if x == y:
            continue
        if isinstance(x, int) and isinstance(y, int):
            return -1 if x < y else 1
        if isinstance(x, int):
            return 1
        if isinstance(y, int):
            return -1
        return -1 if x < y else 1
    # trailing numeric parts beat nothing; trailing text is a pre-release marker
    if len(a) == len(b):
        return 0
    longer, sign = (a, 1) if len(a) > len(b) else (b, -1)
    tail = longer[min(len(a), len(b))]
    if isinstance(tail, int):
        return sign if tail else 0
    return -sign


_OPS = {"==": lambda c: c == 0, "!=": lambda c: c != 0, "<": lambda c: c < 0,
        "<=": lambda c: c <= 0, ">": lambda c: c > 0, ">=": lambda c: c >= 0}


class ConditionContext:
    """Facts for condition evaluation.

    active:       iterable of active plugin file names.
    files:        callable(path) -> True/False/None (None = unknown). Paths are relative to the
                  Data folder and may start with "../" for the game folder. A path whose last
                  component holds regex characters is passed to `list_dir` instead when given.
    list_dir:     optional callable(dir_path) -> iterable of names or None.
    versions:     optional callable(path) -> version string or None.
    checksums:    optional callable(path) -> int CRC32 or None.
    is_master:    optional callable(name) -> True/False/None.
    product_versions: optional callable(path) -> version string or None.
    Any facts a callable does not supply make the dependent function UNKNOWN.
    """

    def __init__(self, active=(), files=None, list_dir=None, versions=None, checksums=None,
                 is_master=None, product_versions=None):
        self.active = {str(n).casefold() for n in active}
        self.files = files
        self.list_dir = list_dir
        self.versions = versions
        self.checksums = checksums
        self.is_master = is_master
        self.product_versions = product_versions
        self._regex = {}

    def regex(self, pattern):
        if pattern not in self._regex:
            try:
                self._regex[pattern] = re.compile(pattern, re.I)
            except re.error:
                self._regex[pattern] = None
        return self._regex[pattern]

    def exists(self, path):
        """True/False/UNKNOWN for a file path (plugins in `active` also count as present)."""
        norm = str(path)  # masterlist paths use "/"; a backslash is part of a regex
        last = norm.rsplit("/", 1)[-1]
        if any(c in last for c in "*?|\\[]()+") and self.list_dir is not None:
            parent = norm.rsplit("/", 1)[0] if "/" in norm else ""
            names = self.list_dir(parent)
            if names is None:
                return UNKNOWN
            rx = self.regex(last)
            if rx is None:
                return UNKNOWN
            return any(rx.fullmatch(n) for n in names)
        if self.files is None:
            return UNKNOWN
        result = self.files(norm)
        return UNKNOWN if result is None else bool(result)

    def count_files(self, path):
        norm = str(path)
        if self.list_dir is None:
            return UNKNOWN
        parent = norm.rsplit("/", 1)[0] if "/" in norm else ""
        names = self.list_dir(parent)
        rx = self.regex(norm.rsplit("/", 1)[-1])
        if names is None or rx is None:
            return UNKNOWN
        return sum(1 for n in names if rx.fullmatch(n))


def _is_regex_path(text):
    return any(c in text for c in "*?|\\[]()+{}^$")


class _Parser:
    def __init__(self, tokens, ctx):
        self.t, self.i, self.ctx = tokens, 0, ctx

    def peek(self):
        return self.t[self.i] if self.i < len(self.t) else (None, None)

    def take(self, kind=None, word=None):
        tok = self.peek()
        if kind and tok[0] != kind or word and tok[1] != word:
            raise ValueError(f"expected {kind or word}, got {tok}")
        self.i += 1
        return tok

    def expr(self):
        left = self.and_expr()
        while self.peek() == ("word", "or"):
            self.i += 1
            left = _kleene_or(left, self.and_expr())
        return left

    def and_expr(self):
        left = self.not_expr()
        while self.peek() == ("word", "and"):
            self.i += 1
            left = _kleene_and(left, self.not_expr())
        return left

    def not_expr(self):
        if self.peek() == ("word", "not"):
            self.i += 1
            return _kleene_not(self.not_expr())
        if self.peek()[0] == "lp":
            self.i += 1
            value = self.expr()
            self.take("rp")
            return value
        return self.func()

    def func(self):
        name = self.take("word")[1]
        self.take("lp")
        args = []
        while self.peek()[0] != "rp":
            kind, value = self.take()
            if kind not in ("str", "op", "num", "word"):
                raise ValueError(f"unexpected argument {value!r}")
            args.append((kind, value))
            if self.peek()[0] == "comma":
                self.i += 1
        self.take("rp")
        return self.call(name, args)

    def call(self, name, args):
        ctx = self.ctx
        strs = [v for k, v in args if k == "str"]
        if name == "active" and len(args) == 1 and strs:
            target = strs[0]
            if _is_regex_path(target):
                rx = ctx.regex(target)
                if rx is None:
                    return UNKNOWN
                return any(rx.fullmatch(n) for n in ctx.active)
            return target.casefold() in ctx.active
        if name in ("many_active", "many_plugins") and strs:
            rx = ctx.regex(strs[0])
            if rx is None:
                return UNKNOWN
            return sum(1 for n in ctx.active if rx.fullmatch(n)) > 1
        if name in ("file", "readable") and len(args) == 1 and strs:
            path = strs[0]
            if path.casefold() in ctx.active:
                return True
            return ctx.exists(path)
        if name == "many" and strs:
            count = ctx.count_files(strs[0])
            return UNKNOWN if count is UNKNOWN else count > 1
        if name == "is_master" and strs:
            present = strs[0].casefold() in ctx.active
            if not present and ctx.is_master is None:
                return UNKNOWN
            if ctx.is_master is None:
                return UNKNOWN
            answer = ctx.is_master(strs[0])
            return UNKNOWN if answer is None else bool(answer)
        if name == "checksum" and len(args) == 2 and args[0][0] == "str":
            if ctx.checksums is None:
                return UNKNOWN
            exists = ctx.exists(strs[0]) if strs[0].casefold() not in ctx.active else True
            if exists is False:
                return False
            if exists is UNKNOWN:
                return UNKNOWN
            crc = ctx.checksums(strs[0])
            if crc is None:
                return UNKNOWN
            try:
                want = int(args[1][1], 16)  # hex, with or without 0x
            except ValueError:
                return UNKNOWN
            return crc == want
        if name in ("version", "product_version") and len(args) == 3 \
                and args[0][0] == "str" and args[1][0] == "op" and args[2][0] == "str":
            op = args[1][1]
            source = ctx.versions if name == "version" else ctx.product_versions
            exists = True if strs[0].casefold() in ctx.active else ctx.exists(strs[0])
            if exists is False:
                # LOOT: a missing file satisfies only the "not equal / lower" comparisons
                return op in ("!=", "<", "<=")
            if source is None or exists is UNKNOWN:
                return UNKNOWN
            have = source(strs[0])
            if have is None:
                return UNKNOWN
            return _OPS[op](compare_versions(have, args[2][1]))
        return UNKNOWN


def evaluate(condition, ctx):
    """True, False or UNKNOWN for a LOOT condition string. An empty condition is True."""
    if condition is None or not str(condition).strip():
        return True
    try:
        parser = _Parser(_tokens(str(condition)), ctx)
        value = parser.expr()
        if parser.i != len(parser.t):
            return UNKNOWN
        return value
    except (ValueError, IndexError, KeyError, re.error):
        return UNKNOWN


# ---------------------------------------------------------------- applying the masterlist

def tags_for(masterlist, plugin_name, ctx):
    """Bash Tags of one plugin from the masterlist.

    Returns {"add": set, "remove": set, "unknown": set} of tag names. An entry's tags apply when
    their condition is True; a UNKNOWN condition puts the tag in "unknown" and never in "add".
    Removals are applied after additions, as LOOT does.
    """
    add, remove, unknown, unknown_remove = set(), set(), set(), set()
    for entry in masterlist.entries_for(plugin_name):
        for tag in entry.tags:
            state = evaluate(tag.condition, ctx)
            if state is UNKNOWN:
                unknown.add(tag.name)
                if tag.remove:
                    unknown_remove.add(tag.name)
            elif state:
                (remove if tag.remove else add).add(tag.name)
    # A removal we cannot evaluate may cancel an unconditional add: fail closed, tag stays unknown.
    add = add - remove - unknown_remove
    return {"add": add, "remove": remove, "unknown": unknown - add - remove}


def active_messages(masterlist, plugin_name, ctx):
    """[(Message, state)] for every message of a plugin whose condition is not False."""
    rows = []
    for entry in masterlist.entries_for(plugin_name):
        for message in entry.messages:
            state = evaluate(message.condition, ctx)
            if state is not False:
                rows.append((message, state))
    return rows


# ---------------------------------------------------------------- TES4 description tags

_BASH = re.compile(r"\{\{\s*BASH\s*:([^}]*)\}\}", re.I)


def parse_bash_tags(text):
    """Tag names of every {{BASH:A,B,C}} marker in a description."""
    names = []
    for group in _BASH.findall(text or ""):
        for part in group.split(","):
            part = part.strip()
            if part and part not in names:
                names.append(part)
    return names


def read_description(path):
    """Text of a plugin's TES4 description (SNAM), "" when it has none."""
    path = Path(path)
    with path.open("rb") as stream:
        head = stream.read(24)
        if len(head) != 24 or head[:4] != b"TES4":
            raise ValueError(f"{path.name} does not start with TES4")
        size, flags = struct.unpack_from("<II", head, 4)
        body = stream.read(size)
    if len(body) != size:
        raise ValueError(f"{path.name} TES4 body is truncated")
    if flags & 0x00040000:
        body = zlib.decompress(body[4:])
    for _tag, payload in iter_subrecords(body, wanted={b"SNAM"}):
        raw = payload.split(b"\0", 1)[0]
        try:
            return raw.decode("utf-8")
        except UnicodeDecodeError:
            return raw.decode("cp1252", "replace")
    return ""


_VERSION = re.compile(r"\bversion\b[^0-9A-Za-z]{0,3}v?(\d+(?:\.\d+)*[A-Za-z]?)", re.I)


def description_version(path):
    """Version a plugin states in its description as `Version: 1.2.3`; None when it states none."""
    match = _VERSION.search(read_description(path))
    return match.group(1) if match else None


def read_description_tags(path):
    """Bash Tags written in a plugin's TES4 description (SNAM). [] when there are none."""
    return parse_bash_tags(read_description(path))


# ---------------------------------------------------------------- file facts for conditions

class DataFileResolver:
    """File facts for ConditionContext from a virtual Data folder.

    `data_roots` are directories whose files appear under Data (mod folders and the game's Data);
    `game_root` serves paths that start with "../". Paths are matched case-insensitively. CRC32 of a
    file is computed on demand and cached. Versions are not read: they stay UNKNOWN.
    """

    def __init__(self, data_roots, game_root=None):
        self.data_roots = [Path(r) for r in data_roots]
        self.game_root = Path(game_root) if game_root else None
        self._index = None
        self._crc = {}

    def _build(self):
        index = {}
        for root in self.data_roots:
            if not root.is_dir():
                continue
            for item in root.rglob("*"):
                if item.is_file():
                    rel = item.relative_to(root).as_posix().casefold()
                    index[rel] = item
        self._index = index

    def _resolve(self, path):
        norm = str(path).replace("\\", "/").strip("/")
        if norm.startswith("../"):
            if self.game_root is None:
                return None
            target = self.game_root / norm[3:]
            return target if target.is_file() else False
        if self._index is None:
            self._build()
        return self._index.get(norm.casefold(), False)

    def files(self, path):
        found = self._resolve(path)
        return None if found is None else bool(found)

    def list_dir(self, directory):
        directory = str(directory).replace("\\", "/").strip("/")
        if directory.startswith(".."):
            if self.game_root is None:
                return None
            base = self.game_root / directory[3:].strip("/")
            try:
                return [p.name for p in base.iterdir() if p.is_file()]
            except OSError:
                return []
        if self._index is None:
            self._build()
        prefix = directory.casefold() + "/" if directory else ""
        names = []
        for rel, item in self._index.items():
            if rel.startswith(prefix) and "/" not in rel[len(prefix):]:
                names.append(item.name)
        return names

    def checksums(self, path):
        found = self._resolve(path)
        if not found:
            return None
        key = str(found)
        if key not in self._crc:
            crc = 0
            with Path(found).open("rb") as stream:
                for block in iter(lambda: stream.read(1 << 20), b""):
                    crc = zlib.crc32(block, crc)
            self._crc[key] = crc & 0xffffffff
        return self._crc[key]


# ---------------------------------------------------------------- what a tag forwards

# Facts about which fields each Bash Tag carries for Skyrim SE, checked by reading Wrye Bash at a
# pinned commit (T12b-1). Only facts are recorded here (record types, subrecord signatures,
# byte offsets, line numbers); no Wrye Bash code is copied. Skyrim SE shares the Skyrim tables:
# game/skyrimse/__init__.py subclasses ASkyrimGameInfo and game/skyrimse/records.py adds only
# LENS and VOLI.
WB_REPO = "wrye-bash/wrye-bash"
WB_COMMIT = "722ff16d071d7b4bfdde2813b9df46bac765c69d"
# Citation keys -> path under the repository root. A citation is "KEY:first-last" or "KEY:line"
# (inclusive line numbers at WB_COMMIT; a range may include a trailing blank or comment line).
WB_SOURCES = {
    "SK": "Mopy/bash/game/skyrim/__init__.py",
    "SKR": "Mopy/bash/game/skyrim/records.py",
    "PG": "Mopy/bash/game/patch_game.py",
    "GI": "Mopy/bash/game/__init__.py",
    "COM": "Mopy/bash/brec/common_subrecords.py",
    "CR": "Mopy/bash/brec/common_records.py",
    "PRE": "Mopy/bash/patcher/patchers/preservers.py",
    "MRG": "Mopy/bash/patcher/patchers/mergers.py",
    "BOSH": "Mopy/bash/bosh/__init__.py",
}
_CITATION = re.compile(r"^([A-Z]+):(\d+)(?:-(\d+))?$")

# Header flags of a record are not a subrecord; this marker stands for them.
HEADER_FLAGS = "~FLAGS"

# Bash Tag -> [(record types or None for any, subrecord signatures or None for any)].
# "Coverage" means the tag may carry fields that live in these subrecords. For a tag whose entry
# in TAG_FACTS says partial_subrecord True, Wrye Bash copies only some fields of a listed
# subrecord (or one flag of it), so the whole subrecord must never be forwarded.
_ANY = None
_NAMES = {"ACTI", "ALCH", "AMMO", "APPA", "ARMO", "AVIF", "BOOK", "CLAS", "CLFM", "CONT", "DOOR",
          "ENCH", "EXPL", "EYES", "FACT", "FLOR", "FURN", "HAZD", "HDPT", "INGR", "KEYM", "LCTN",
          "LIGH", "MESG", "MGEF", "MISC", "MSTT", "NPC_", "PERK", "PROJ", "QUST", "RACE", "SCRL",
          "SHOU", "SLGM", "SNCT", "SPEL", "TACT", "TREE", "WATR", "WEAP", "WOOP"}
_KEYWORDS = {"ACTI", "ALCH", "AMMO", "ARMO", "BOOK", "FLOR", "FURN", "INGR", "KEYM", "LCTN", "MGEF",
             "MISC", "NPC_", "RACE", "SCRL", "SLGM", "SPEL", "TACT", "WEAP"}
_BOUNDS = {"ACTI", "ADDN", "ALCH", "AMMO", "APPA", "ARMO", "ARTO", "ASPC", "BOOK", "CONT", "DOOR",
           "DUAL", "ENCH", "EXPL", "FLOR", "FURN", "GRAS", "HAZD", "IDLM", "INGR", "KEYM", "LIGH",
           "LVLI", "LVLN", "LVSP", "MISC", "MSTT", "NPC_", "PROJ", "SCRL", "SLGM", "SOUN", "SPEL",
           "STAT", "TACT", "TREE", "TXST", "WEAP"}
_DESTRUCTIBLE = {"ACTI", "ALCH", "AMMO", "APPA", "ARMO", "BOOK", "CONT", "DOOR", "FLOR", "FURN",
                 "KEYM", "LIGH", "MISC", "MSTT", "NPC_", "PROJ", "SCRL", "SLGM", "TACT", "WEAP"}
_SOUND_TYPES = {"ACTI", "ADDN", "ALCH", "AMMO", "APPA", "ARMA", "ARMO", "ASPC", "BOOK", "CONT",
                "DOOR", "EFSH", "EXPL", "FLOR", "HAZD", "INGR", "IPCT", "KEYM", "LIGH", "MGEF",
                "MISC", "MSTT", "PROJ", "SCRL", "SLGM", "SNCT", "SNDR", "SOPM", "SOUN", "TACT",
                "TREE", "WATR", "WEAP", "WTHR"}
_GRAPHICS_TYPES = {"ACTI", "ALCH", "AMMO", "APPA", "ARMA", "ARMO", "AVIF", "BOOK", "CLAS", "CONT",
                   "DOOR", "EFSH", "EXPL", "FLOR", "FURN", "GRAS", "HDPT", "INGR", "IPCT", "KEYM",
                   "LIGH", "LSCR", "MGEF", "MISC", "PERK", "PROJ", "SCRL", "SLGM", "SPEL", "STAT",
                   "TREE", "TXST", "WEAP", "WTHR"}
_STATS_TYPES = {"ALCH", "AMMO", "APPA", "ARMO", "BOOK", "EYES", "HDPT", "INGR", "KEYM", "LIGH",
                "MISC", "SLGM", "WEAP"}
_TEXT_TYPES = {"ACTI", "ALCH", "AMMO", "APPA", "ARMO", "ASTP", "AVIF", "BOOK", "CLAS", "COLL",
               "FLOR", "LSCR", "MESG", "MGEF", "NPC_", "PERK", "QUST", "SCRL", "SHOU", "SPEL",
               "WEAP", "WOOP"}

TAG_COVERAGE = {
    # --- one attribute that is a whole subrecord (or several whole subrecords)
    "Names": [(_NAMES, {"FULL"})],
    "Keywords": [(_KEYWORDS, {"KSIZ", "KWDA"})],
    "ObjectBounds": [(_BOUNDS, {"OBND"})],
    "Destructible": [(_DESTRUCTIBLE, {"DEST", "DSTD", "DSTF", "DMDL", "DMDT", "DMDS", "DMDC"})],
    "Enchantments": [({"ARMO", "EXPL", "WEAP"}, {"EITM"})],
    "SpellStats": [({"SCRL", "SPEL"}, {"SPIT"})],
    # --- tags that carry only some fields of a subrecord (see TAG_FACTS partial_subrecord)
    "Text": [(_TEXT_TYPES, {"DESC", "CNAM", "DNAM", "ONAM", "SHRT", "RNAM", "TNAM", "ANAM"})],
    "Stats": [(_STATS_TYPES, {"DATA", "ENIT", "DNAM", "CRDT"})],
    "EffectStats": [({"MGEF"}, {"DATA"})],
    "EnchantmentStats": [({"ENCH"}, {"ENIT"})],
    "Graphics": [(_GRAPHICS_TYPES, {"MODL", "MODT", "MODC", "MODS", "MODF", "ICON", "MICO", "ICO2",
                                    "MIC2", "MOD2", "MOD3", "MOD4", "MOD5", "MO2T", "MO3T", "MO4T",
                                    "MO5T", "NAM0", "NAM1", "NAM3", "NAM4", "NAM5", "NAM6", "NAM7",
                                    "NAM8", "NAM9", "DATA", "DNAM", "BOD2", "BODT", "MNAM", "FNAM",
                                    "YNAM", "ZNAM", "SCRN", "NNAM", "EAMT", "HNAM", "LNAM", "PNAM",
                                    "TNAM", "ENAM", "TX00", "TX01", "TX02", "TX03", "TX04", "TX05",
                                    "TX06", "TX07", "INAM", "FNAM", "ONAM", "DODT", "DMDL",
                                    "ICO1", "NAM2"})],
    # Sound: SNDR carries GNAM, ONAM, ANAM, BNAM and LNAM only (not CNAM, SNAM, FNAM, CTDA).
    # The other record types are listed with the sound-bearing subrecords only approximately.
    "Sound": [({"SNDR"}, {"GNAM", "ONAM", "ANAM", "BNAM", "LNAM"}),
              ({"SOPM"}, {"DATA", "MNAM", "ONAM", "ANAM"}),
              ({"SOUN"}, {"SDSC"}),
              (_SOUND_TYPES - {"SNDR", "SOPM", "SOUN"},
               {"SNAM", "QNAM", "YNAM", "ZNAM", "VNAM", "SNDD", "NAM7", "NAM8", "WAIT", "UNAM",
                "XNAM", "PNAM", "MNAM", "DATA", "DNAM", "ENAM", "FNAM", "LNAM", "TNAM", "NAM1",
                "NAM2", "SDSC", "ANAM", "BNAM", "CNAM", "ONAM"})],
    # --- merged entry by entry (add, change or remove one entry at a time)
    "Invent.Add": [({"NPC_", "CONT", "COBJ"}, {"CNTO", "COCT", "COED"})],
    "Invent.Change": [({"NPC_", "CONT", "COBJ"}, {"CNTO", "COCT", "COED"})],
    "Invent.Remove": [({"NPC_", "CONT", "COBJ"}, {"CNTO", "COCT", "COED"})],
    "Outfits.Add": [({"OTFT"}, {"INAM"})],
    "Outfits.Remove": [({"OTFT"}, {"INAM"})],
    "Relev": [({"LVLI", "LVLN", "LVSP"}, {"LVLO", "LLCT", "COED", "LVLD", "LVLF", "LVLG"})],
    "Delev": [({"LVLI", "LVLN", "LVSP"}, {"LVLO", "LLCT", "COED", "LVLD", "LVLF", "LVLG"})],
    "Actors.Spells": [({"NPC_"}, {"SPLO", "SPCT"})],
    "Actors.SpellsForceAdd": [({"NPC_"}, {"SPLO", "SPCT"})],
    "Actors.AIPackages": [({"NPC_"}, {"PKID"})],
    "Actors.AIPackagesForceAdd": [({"NPC_"}, {"PKID"})],
    "Actors.Factions.Add": [({"NPC_"}, {"SNAM"})],
    "Actors.Factions.Change": [({"NPC_"}, {"SNAM"})],
    "Actors.Factions.Remove": [({"NPC_"}, {"SNAM"})],
    "NPC.Perks.Add": [({"NPC_"}, {"PRKR", "PRKZ"})],
    "NPC.Perks.Change": [({"NPC_"}, {"PRKR", "PRKZ"})],
    "NPC.Perks.Remove": [({"NPC_"}, {"PRKR", "PRKZ"})],
    "Relations.Add": [({"FACT"}, {"XNAM"})],
    "Relations.Change": [({"FACT"}, {"XNAM"})],
    "Relations.Remove": [({"FACT"}, {"XNAM"})],
    "R.Relations.Add": [({"RACE"}, {"XNAM"})],
    "R.Relations.Change": [({"RACE"}, {"XNAM"})],
    "R.Relations.Remove": [({"RACE"}, {"XNAM"})],
    "R.AddSpells": [({"RACE"}, {"SPLO", "SPCT"})],
    "R.ChangeSpells": [({"RACE"}, {"SPLO", "SPCT"})],
    # --- NPC_ single-field tags
    "Actors.ACBS": [({"NPC_"}, {"ACBS"})],
    "Actors.AIData": [({"NPC_"}, {"AIDT"})],
    "Actors.Stats": [({"NPC_"}, {"DNAM"})],
    "Actors.RecordFlags": [({"NPC_"}, {HEADER_FLAGS})],
    "Actors.CombatStyle": [({"NPC_"}, {"ZNAM"})],
    "Actors.DeathItem": [({"NPC_"}, {"INAM"})],
    "Actors.Voice": [({"NPC_"}, {"VTCK"})],
    "NPC.AIPackageOverrides": [({"NPC_"}, {"SPOR", "OCOR", "GWOR", "ECOR"})],
    "NPC.AttackRace": [({"NPC_"}, {"ATKR"})],
    "NPC.Class": [({"NPC_"}, {"CNAM"})],
    "NPC.CrimeFaction": [({"NPC_"}, {"CRIF"})],
    "NPC.DefaultOutfit": [({"NPC_"}, {"DOFT"})],
    "NPC.Race": [({"NPC_"}, {"RNAM"})],
    # --- RACE
    "R.Body-Size-F": [({"RACE"}, {"DATA"})],
    "R.Body-Size-M": [({"RACE"}, {"DATA"})],
    "R.Description": [({"RACE"}, {"DESC"})],
    "R.Skills": [({"RACE"}, {"DATA"})],
    "R.Stats": [({"RACE"}, {"DATA"})],
    "R.Voice-F": [({"RACE"}, {"VTCK"})],
    "R.Voice-M": [({"RACE"}, {"VTCK"})],
    # --- CELL (all attributes of the CELL record; interior and exterior)
    "C.Acoustic": [({"CELL"}, {"XCAS"})],
    "C.Climate": [({"CELL"}, {"XCCM", "DATA"})],
    "C.Encounter": [({"CELL"}, {"XEZN"})],
    "C.ForceHideLand": [({"CELL"}, {"XCLC"})],
    "C.ImageSpace": [({"CELL"}, {"XCIM"})],
    "C.Light": [({"CELL"}, {"XCLL", "LTMP"})],
    "C.Location": [({"CELL"}, {"XLCN"})],
    "C.LockList": [({"CELL"}, {"XILL"})],
    "C.MiscFlags": [({"CELL"}, {"DATA"})],
    "C.Music": [({"CELL"}, {"XCMO"})],
    "C.Name": [({"CELL"}, {"FULL"})],
    "C.Owner": [({"CELL"}, {"XOWN", "XRNK", "DATA"})],
    "C.RecordFlags": [({"CELL"}, {HEADER_FLAGS})],
    "C.Regions": [({"CELL"}, {"XCLR"})],
    "C.SkyLighting": [({"CELL"}, {"DATA"})],
    "C.Water": [({"CELL"}, {"XCLW", "XNAM", "XCWT", "XWEM", "DATA"})],
}

# Per-tag facts. Keys: partial_subrecord (bool: only some fields or one flag of a covered
# subrecord are carried), merge ("attr": the last tagged plugin's attribute value replaces the
# winner's; "entries": Wrye Bash merges entry by entry, so forwarding a whole subrecord is wrong;
# "cell": per CELL attribute), phase1 (SAFE, SAFE_IF, UNSAFE or None when the tag is not on the
# Phase 1 whitelist), src (citations, see WB_SOURCES), note.
# SAFE: the tag forwards whole subrecords whose FormID layout is in FORMID_LAYOUT.
# SAFE_IF: safe only under the stated condition; UNSAFE: do not forward in Phase 1.
TAG_FACTS = {
    "Names": dict(partial_subrecord=False, merge="attr", phase1=None,
                  src=["SK:753-760", "PRE:317-324", "SKR:865-960"],
                  note="FULL only, for the record types in names_types."),
    "Text": dict(partial_subrecord=False, merge="attr", phase1=None,
                 src=["SK:1053-1080", "PRE:378-380"],
                 note="Per-type text attributes (DESC, BOOK CNAM text and others); signatures "
                      "other than DESC are not yet checked record by record."),
    "Keywords": dict(partial_subrecord=False, merge="attr", phase1="SAFE",
                     src=["SK:1044-1050", "PRE:308-311", "COM:906-914"],
                     note="KSIZ count plus KWDA FormID array; the count is regenerated from the "
                          "array. The list replaces the winner's list; it is not a union."),
    "ObjectBounds": dict(partial_subrecord=False, merge="attr", phase1="SAFE",
                         src=["SK:1083-1089", "PRE:327-329", "COM:272-278"],
                         note="OBND is six int16 values, no FormIDs."),
    "Destructible": dict(partial_subrecord=False, merge="attr", phase1=None,
                         src=["SK:1116-1121", "PRE:281-285", "SKR:214-245"],
                         note="DEST group with DSTD stages (FormIDs inside) and DMDL models."),
    "Enchantments": dict(partial_subrecord=False, merge="attr", phase1=None,
                         src=["SK:1470", "PRE:295-298", "COM:471-475"],
                         note="EITM FormID on ARMO, EXPL and WEAP; a separate tag from "
                              "EnchantmentStats."),
    "SpellStats": dict(partial_subrecord=False, merge="attr", phase1=None,
                       src=["SK:1191-1202", "PRE:347-356"],
                       note="All nine SPIT fields; the casting perk FormID is at offset 32."),
    "Stats": dict(partial_subrecord=True, merge="attr", phase1=None,
                  src=["SK:765-801", "PRE:360-374"],
                  note="Only weight, value, damage, armor rating, speed, reach, stagger, "
                       "critical fields and light duration are carried, from DATA, ENIT, DNAM "
                       "and CRDT of ALCH AMMO APPA ARMO BOOK EYES HDPT INGR KEYM LIGH MISC "
                       "SLGM WEAP. Never forward a whole DATA or DNAM."),
    "EffectStats": dict(partial_subrecord=True, merge="attr", phase1=None,
                        src=["SK:1435-1445", "PRE:288-292"],
                        note="MGEF DATA only partly: AI delay time and three FormIDs "
                             "(associated item, equip ability, perk to apply)."),
    "EnchantmentStats": dict(partial_subrecord=True, merge="attr", phase1=None,
                             src=["SK:1426-1431", "PRE:301-305"],
                             note="ENCH ENIT only partly: cost, flags, charge time and two "
                                  "FormIDs; cast type, amount, target type and enchant type "
                                  "are not carried."),
    "Graphics": dict(partial_subrecord=True, merge="attr", phase1=None,
                     src=["SK:910-1037", "PRE:501-504"],
                     note="Field level inside DATA, DNAM and BOD2 for several types (for "
                          "example LIGH light fields, ARMO biped flags). Signature list is "
                          "approximate."),
    "Sound": dict(partial_subrecord=True, merge="attr", phase1=None,
                  src=["SK:804-866", "PRE:337-341", "COM:2160-2200"],
                  note="Not whole records: SNDR carries GNAM, ONAM, ANAM, BNAM and LNAM only "
                       "(LNAM partly) and never CNAM, SNAM, FNAM or the CTDA conditions. "
                       "Other types carry only their sound fields. Signatures outside SNDR, "
                       "SOPM and SOUN are approximate."),
    "Invent.Add": dict(partial_subrecord=False, merge="entries", phase1="SAFE_IF",
                       src=["SK:1039", "MRG:291-301", "COM:44-72"],
                       note="Entry merge keyed by item FormID over NPC_, CONT and COBJ (not "
                            "OTFT). SAFE only as an entry merge, never as a whole CNTO/COED "
                            "replacement, and only if COED's second dword is remapped only "
                            "when the owner is an NPC_ (see FORMID_LAYOUT)."),
    "Invent.Change": dict(partial_subrecord=False, merge="entries", phase1=None,
                          src=["MRG:291-301", "COM:44-72"], note="Entry merge, same layout."),
    "Invent.Remove": dict(partial_subrecord=False, merge="entries", phase1="SAFE_IF",
                          src=["SK:1039", "MRG:291-301", "COM:44-72"],
                          note="Same as Invent.Add."),
    "Outfits.Add": dict(partial_subrecord=False, merge="entries", phase1="SAFE",
                        src=["MRG:304-309", "CR:700-707"],
                        note="OTFT INAM is a FormID array; merge as a set."),
    "Outfits.Remove": dict(partial_subrecord=False, merge="entries", phase1="SAFE",
                           src=["MRG:304-309", "CR:700-707"], note="Same as Outfits.Add."),
    "Relev": dict(partial_subrecord=False, merge="entries", phase1="SAFE_IF",
                  src=["SK:748", "SK:232", "MRG:861-873", "CR:410-500", "SKR:1871-1885",
                       "SKR:339-345"],
                  note="Leveled-list merge over LVLI, LVLN and LVSP: entries by listId plus "
                       "LVLD chance-none, LVLG global (LVLI and LVLN only; LVLN also copies its model) and LVLF flags "
                       "(Relev replaces them). Merge only, never a whole-record forward; keep the 255 entry "
                       "cap."),
    "Delev": dict(partial_subrecord=False, merge="entries", phase1="SAFE_IF",
                  src=["SK:748", "SK:232", "MRG:861-873", "CR:410-500", "SKR:1871-1885",
                       "SKR:339-345"],
                  note="Same as Relev; Delev removes entries and does not replace the top "
                       "attributes."),
    "Actors.Spells": dict(partial_subrecord=False, merge="entries", phase1="SAFE_IF",
                          src=["PG:184-185", "MRG:504-560", "COM:2285-2297"],
                          note="NPC_ SPLO FormID list plus SPCT count (regenerate the count). "
                               "Merge as a set of added and deleted spells."),
    "Actors.SpellsForceAdd": dict(partial_subrecord=False, merge="entries", phase1=None,
                                  src=["MRG:504-560"], note="Force-add variant of Actors.Spells."),
    "Actors.AIPackages": dict(partial_subrecord=False, merge="entries", phase1="SAFE_IF",
                              src=["PG:184", "MRG:378-430", "COM:153-157"],
                              note="NPC_ PKID FormID list; order matters, so merge with "
                                   "position-aware insertion, never a blind replace."),
    "Actors.AIPackagesForceAdd": dict(partial_subrecord=False, merge="entries", phase1=None,
                                      src=["MRG:378-430"], note="Force-add variant."),
    "Actors.Factions.Add": dict(partial_subrecord=False, merge="entries", phase1="SAFE_IF",
                                src=["PG:184", "MRG:331-350", "COM:568-580", "BOSH:218-248"],
                                note="NPC_ SNAM is 8 bytes (faction FormID, rank byte, 3 unused) "
                                     "keyed by faction. The legacy tags Factions and "
                                     "Actors.Factions expand to Add, Change and Remove."),
    "Actors.Factions.Change": dict(partial_subrecord=False, merge="entries", phase1="SAFE_IF",
                                   src=["MRG:331-350", "COM:568-580", "BOSH:218-248"],
                                   note="Same as Actors.Factions.Add."),
    "Actors.Factions.Remove": dict(partial_subrecord=False, merge="entries", phase1="SAFE_IF",
                                   src=["MRG:331-350", "COM:568-580", "BOSH:218-248"],
                                   note="Same as Actors.Factions.Add."),
    "NPC.Perks.Add": dict(partial_subrecord=False, merge="entries", phase1=None,
                          src=["MRG:279-289", "COM:1468-1484", "BOSH:221-223"],
                          note="PRKR is 8 bytes (perk FormID, rank, 3 unused) keyed by perk. "
                               "Actors.Perks.* are legacy aliases."),
    "NPC.Perks.Change": dict(partial_subrecord=False, merge="entries", phase1=None,
                             src=["MRG:279-289", "COM:1468-1484"], note="Same layout."),
    "NPC.Perks.Remove": dict(partial_subrecord=False, merge="entries", phase1=None,
                             src=["MRG:279-289", "COM:1468-1484"], note="Same layout."),
    "Relations.Add": dict(partial_subrecord=False, merge="entries", phase1=None,
                          src=["SK:1421", "MRG:355-365", "COM:1987-1998"],
                          note="FACT XNAM (faction FormID, modifier int32, group combat "
                               "reaction). The legacy tag Relations expands to Add and Change; "
                               "Derel to Remove."),
    "Relations.Change": dict(partial_subrecord=False, merge="entries", phase1=None,
                             src=["MRG:355-365", "COM:1987-1998"], note="Same layout."),
    "Relations.Remove": dict(partial_subrecord=False, merge="entries", phase1=None,
                             src=["MRG:355-365", "COM:1987-1998"], note="Same layout."),
    "R.Relations.Add": dict(partial_subrecord=False, merge="entries", phase1=None,
                            src=["MRG:312-322"], note="RACE XNAM, same entry layout."),
    "R.Relations.Change": dict(partial_subrecord=False, merge="entries", phase1=None,
                               src=["MRG:312-322"], note="RACE XNAM."),
    "R.Relations.Remove": dict(partial_subrecord=False, merge="entries", phase1=None,
                               src=["MRG:312-322"], note="RACE XNAM."),
    "R.AddSpells": dict(partial_subrecord=False, merge="entries", phase1=None,
                        src=["MRG:936-960"], note="RACE SPLO merge."),
    "R.ChangeSpells": dict(partial_subrecord=False, merge="entries", phase1=None,
                           src=["MRG:936-960"], note="RACE SPLO merge."),
    "Actors.ACBS": dict(partial_subrecord=True, merge="attr", phase1=None,
                        src=["SK:1125-1145", "SKR:2159-2164"],
                        note="Most ACBS fields, but not template_flags and not the use-template "
                             "flag; so never forward the whole ACBS."),
    "Actors.AIData": dict(partial_subrecord=True, merge="attr", phase1=None,
                          src=["SK:1146-1150", "SKR:2180-2183"],
                          note="AIDT fields except the unknown byte."),
    "Actors.Stats": dict(partial_subrecord=True, merge="attr", phase1=None,
                         src=["SK:1154-1166", "SKR:2190-2205"],
                         note="DNAM skill values, offsets, health, magicka and stamina; not "
                              "the far-away model distance, geared-up weapons or padding."),
    "Actors.RecordFlags": dict(partial_subrecord=False, merge="attr", phase1=None,
                               src=["SK:1151"], note="Record header flags (flags1), not a "
                                                      "subrecord."),
    "Actors.CombatStyle": dict(partial_subrecord=False, merge="attr", phase1=None,
                               src=["SK:1170", "COM:345-350"], note="ZNAM FormID."),
    "Actors.DeathItem": dict(partial_subrecord=False, merge="attr", phase1=None,
                             src=["SK:1171", "COM:386-390"], note="INAM FormID."),
    "Actors.Voice": dict(partial_subrecord=False, merge="attr", phase1=None,
                         src=["SK:1172", "COM:2403-2407"], note="VTCK FormID."),
    "NPC.AIPackageOverrides": dict(partial_subrecord=False, merge="attr", phase1=None,
                                   src=["SK:1173-1178", "COM:1496-1505"],
                                   note="SPOR, OCOR, GWOR and ECOR FormIDs."),
    "NPC.AttackRace": dict(partial_subrecord=False, merge="attr", phase1=None,
                           src=["SK:1179", "COM:225-229"], note="ATKR FormID."),
    "NPC.Class": dict(partial_subrecord=False, merge="attr", phase1=None,
                      src=["SK:1180", "COM:1432-1436"], note="CNAM FormID."),
    "NPC.CrimeFaction": dict(partial_subrecord=False, merge="attr", phase1=None,
                             src=["SK:1181", "COM:1456-1466"], note="CRIF FormID."),
    "NPC.DefaultOutfit": dict(partial_subrecord=False, merge="attr", phase1=None,
                              src=["SK:1182", "COM:1456-1466"],
                              note="DOFT only; the sleeping outfit SOFT is not carried."),
    "NPC.Race": dict(partial_subrecord=False, merge="attr", phase1=None,
                     src=["SK:1183", "COM:1682-1688"], note="RNAM FormID."),
    "R.Body-Size-F": dict(partial_subrecord=True, merge="attr", phase1=None,
                          src=["SK:1448-1453"], note="Two floats inside RACE DATA."),
    "R.Body-Size-M": dict(partial_subrecord=True, merge="attr", phase1=None,
                          src=["SK:1448-1453"], note="Two floats inside RACE DATA."),
    "R.Description": dict(partial_subrecord=False, merge="attr", phase1=None,
                          src=["SK:1452"], note="RACE DESC."),
    "R.Skills": dict(partial_subrecord=True, merge="attr", phase1=None,
                     src=["SK:1453"], note="Skill bonuses inside RACE DATA."),
    "R.Stats": dict(partial_subrecord=True, merge="attr", phase1=None,
                    src=["SK:1454-1459"], note="Health, magicka, stamina, carry weight, regen "
                                                "and unarmed fields inside RACE DATA."),
    "R.Voice-F": dict(partial_subrecord=True, merge="attr", phase1=None,
                      src=["SK:1460-1465", "COM:1787-1800"],
                      note="Female FormID inside the two-FormID RACE VTCK."),
    "R.Voice-M": dict(partial_subrecord=True, merge="attr", phase1=None,
                      src=["SK:1460-1465", "COM:1787-1800"],
                      note="Male FormID inside the two-FormID RACE VTCK."),
    "C.Acoustic": dict(partial_subrecord=False, merge="cell", phase1="SAFE",
                       src=["SK:871", "SKR:956", "PRE:386-499"], note="XCAS FormID."),
    "C.Climate": dict(partial_subrecord=True, merge="cell", phase1="SAFE_IF",
                      src=["SK:872", "SKR:876-886", "SKR:912-914", "SKR:955"],
                      note="XCCM FormID plus the show-sky bit (bit 7 of the first DATA byte). "
                           "XCCM alone is safe; the bit must not be taken from a whole DATA."),
    "C.Encounter": dict(partial_subrecord=False, merge="cell", phase1="SAFE",
                        src=["SK:873", "SKR:957"], note="XEZN FormID."),
    "C.ForceHideLand": dict(partial_subrecord=True, merge="cell", phase1=None,
                            src=["SK:874", "SKR:916-917", "BOSH:229"],
                            note="Only the land-flags byte (offset 8) of XCLC; the cell "
                                 "coordinates are not carried. Legacy name C.GridFlags."),
    "C.ImageSpace": dict(partial_subrecord=False, merge="cell", phase1="SAFE",
                         src=["SK:875", "SKR:959"], note="XCIM FormID."),
    "C.Light": dict(partial_subrecord=False, merge="cell", phase1="SAFE",
                    src=["SK:877-891", "SKR:918-942"],
                    note="The whole XCLL struct (all lighting fields and the inherit flags; "
                         "older plugins have shorter XCLL, copy the bytes as they are) plus "
                         "the LTMP light-template FormID. Not LNAM. XCLL holds no FormIDs."),
    "C.Location": dict(partial_subrecord=False, merge="cell", phase1="SAFE",
                       src=["SK:892", "SKR:949"], note="XLCN FormID."),
    "C.LockList": dict(partial_subrecord=False, merge="cell", phase1="SAFE",
                       src=["SK:893", "SKR:953"], note="XILL FormID."),
    "C.MiscFlags": dict(partial_subrecord=True, merge="cell", phase1=None,
                        src=["SK:894-895", "SKR:876-886"],
                        note="Four bits of the first DATA byte: interior, cannot fast travel, "
                             "no LOD water, hand changed."),
    "C.Music": dict(partial_subrecord=False, merge="cell", phase1="SAFE",
                    src=["SK:896", "SKR:958"], note="XCMO FormID."),
    "C.Name": dict(partial_subrecord=False, merge="cell", phase1=None,
                   src=["SK:897", "SKR:910"], note="FULL."),
    "C.Owner": dict(partial_subrecord=True, merge="cell", phase1=None,
                    src=["SK:898", "COM:1507-1519", "SKR:876-886"],
                    note="XOWN FormID and XRNK int32 together plus the public-place bit (bit 5 "
                         "of the first DATA byte). Shares DATA with C.Climate, C.Water and "
                         "C.MiscFlags."),
    "C.RecordFlags": dict(partial_subrecord=False, merge="cell", phase1=None,
                          src=["SK:899"],
                          note="Record header flags (flags1), not the DATA flags."),
    "C.Regions": dict(partial_subrecord=False, merge="cell", phase1="SAFE",
                      src=["SK:900", "COM:1839-1843", "SKR:948"],
                      note="XCLR FormID array, kept sorted; a set."),
    "C.SkyLighting": dict(partial_subrecord=True, merge="cell", phase1=None,
                          src=["SK:901", "SKR:887-889", "SKR:912-914"],
                          note="The use-sky-lighting flag, the second byte of DATA; not XCLL."),
    "C.Water": dict(partial_subrecord=True, merge="cell", phase1="UNSAFE",
                    src=["SK:902-904", "SK:905", "SKR:876-886", "SKR:946-954"],
                    note="XCLW water height (exterior cells only; interior cells skip it), "
                         "XNAM noise texture, XCWT water FormID, XWEM environment map and the "
                         "has-water bit (bit 1 of the first DATA byte). The bit makes it "
                         "partial; forward the others without the bit and the cell can name a "
                         "water that is switched off."),
}

# FormID offsets inside the subrecords the Phase 1 tags carry (little-endian uint32 each).
# "size" is the fixed payload size or None for an array of the stated element size. Sources as
# in WB_SOURCES. A subrecord not listed here must fail closed.
FORMID_LAYOUT = {
    ("CELL", "XCAS"): dict(size=4, fids=(0,), src=["SKR:956"]),
    ("CELL", "XCCM"): dict(size=4, fids=(0,), src=["SKR:955"]),
    ("CELL", "XEZN"): dict(size=4, fids=(0,), src=["SKR:957"]),
    ("CELL", "XCIM"): dict(size=4, fids=(0,), src=["SKR:959"]),
    ("CELL", "LTMP"): dict(size=4, fids=(0,), src=["SKR:942"]),
    ("CELL", "XLCN"): dict(size=4, fids=(0,), src=["SKR:949"]),
    ("CELL", "XILL"): dict(size=4, fids=(0,), src=["SKR:953"]),
    ("CELL", "XCMO"): dict(size=4, fids=(0,), src=["SKR:958"]),
    ("CELL", "XCWT"): dict(size=4, fids=(0,), src=["SKR:951"]),
    ("CELL", "XOWN"): dict(size=4, fids=(0,), src=["COM:1507-1519"]),
    ("CELL", "XCLR"): dict(element=4, fids=(0,), src=["COM:1839-1843"]),
    ("CELL", "XCLL"): dict(size=None, fids=(), src=["SKR:918-941"]),
    ("*", "OBND"): dict(size=12, fids=(), src=["COM:272-278"]),
    ("*", "KSIZ"): dict(size=4, fids=(), src=["COM:906-914"]),
    ("*", "KWDA"): dict(element=4, fids=(0,), src=["COM:906-914"]),
    ("NPC_", "SPCT"): dict(size=4, fids=(), src=["COM:2285-2289"]),
    ("NPC_", "SPLO"): dict(size=4, fids=(0,), src=["COM:2292-2296", "SKR:2171"]),
    ("NPC_", "PKID"): dict(size=4, fids=(0,), src=["COM:153-157", "SKR:2184"]),
    ("NPC_", "SNAM"): dict(size=8, fids=(0,), src=["COM:568-580"]),
    ("NPC_", "PRKR"): dict(size=8, fids=(0,), src=["COM:1468-1484"]),
    ("*", "COCT"): dict(size=4, fids=(), src=["COM:56-72"]),
    ("*", "CNTO"): dict(size=8, fids=(0,), src=["COM:56-72"]),
    # COED: owner FormID at 0; the next dword is a global FormID only when the owner is an NPC_,
    # a signed rank when the owner is a FACT, and zero otherwise (Wrye Bash itself notes it needs a
    # custom unpacker and treats it as a FormID). So offset 4 is NOT remapped blindly.
    ("*", "COED"): dict(size=12, fids=(0,), conditional_fids=(4,), src=["COM:44-53"]),
    ("OTFT", "INAM"): dict(element=4, fids=(0,), src=["CR:700-707"]),
    ("LVLI", "LVLO"): dict(size=12, fids=(4,), src=["SKR:339-345"]),
    ("LVLN", "LVLO"): dict(size=12, fids=(4,), src=["SKR:339-345"]),
    ("LVSP", "LVLO"): dict(size=12, fids=(4,), src=["SKR:339-345"]),
    ("*", "LLCT"): dict(size=1, fids=(), src=["COM:75-95"]),
    ("*", "LVLD"): dict(size=1, fids=(), src=["COM:1098-1103"]),
    ("*", "LVLF"): dict(size=1, fids=(), src=["COM:1122-1125"]),
    ("*", "LVLG"): dict(size=4, fids=(0,), src=["COM:1131-1135"]),
}

# Phase 1 whitelist as written in PLAN-T12.md, with the Wrye Bash tag names each one stands for.
PHASE1_TAGS = {
    "Keywords": ("Keywords",),
    "C.ImageSpace": ("C.ImageSpace",),
    "C.Acoustic": ("C.Acoustic",),
    "C.Encounter": ("C.Encounter",),
    "C.Location": ("C.Location",),
    "C.Music": ("C.Music",),
    "C.LockList": ("C.LockList",),
    "C.Regions": ("C.Regions",),
    "C.Water": ("C.Water",),
    "C.Climate": ("C.Climate",),
    "C.Light": ("C.Light",),
    "Invent.Add": ("Invent.Add",),
    "Invent.Remove": ("Invent.Remove",),
    "Actors.Spells": ("Actors.Spells",),
    "Actors.AIPackages": ("Actors.AIPackages",),
    "Factions": ("Actors.Factions.Add", "Actors.Factions.Change", "Actors.Factions.Remove"),
    "Outfits": ("Outfits.Add", "Outfits.Remove"),
    "Relev": ("Relev",),
    "Delev": ("Delev",),
    "ObjectBounds": ("ObjectBounds",),
}

# Old or alternative spellings -> current tags, exactly as Wrye Bash resolves them
# (bosh/__init__.py:218-248). LOOT still ships several of them.
TAG_ALIASES = {
    "Actors.Factions": ["Actors.Factions.Add", "Actors.Factions.Change", "Actors.Factions.Remove"],
    "Actors.Perks.Add": ["NPC.Perks.Add"],
    "Actors.Perks.Change": ["NPC.Perks.Change"],
    "Actors.Perks.Remove": ["NPC.Perks.Remove"],
    "Body-Size-F": ["R.Body-Size-F"],
    "Body-Size-M": ["R.Body-Size-M"],
    "C.GridFlags": ["C.ForceHideLand"],
    "Derel": ["Relations.Remove"],
    "Factions": ["Actors.Factions.Add", "Actors.Factions.Change", "Actors.Factions.Remove"],
    "Invent": ["Invent.Add", "Invent.Remove"],
    "InventOnly": ["Invent.Add", "Invent.Remove"],
    "R.Relations": ["R.Relations.Add", "R.Relations.Change", "R.Relations.Remove"],
    "Relations": ["Relations.Add", "Relations.Change"],
    "Voice-F": ["R.Voice-F"],
    "Voice-M": ["R.Voice-M"],
}
# Tags that exist in Wrye Bash but belong to a patcher that is not enabled for Skyrim SE
# (face tags, most R.* head tags, Scripts): they carry nothing here. See TAG_FACTS notes.
INACTIVE_FOR_SSE = {
    "Scripts",  # scripts_types is empty (PG:172) and ImportScripts is not in SK:235-246
    "NPC.Eyes", "NPC.Hair", "NPC.FaceGen", "NpcFaces", "NpcFacesForceFullImport",
    "R.Body-F", "R.Body-M", "R.Eyes", "R.Hair", "R.Head", "R.Mouth", "R.Teeth", "R.Ears",
    "R.Attributes-F", "R.Attributes-M",
}
# Spellings LOOT carries that Wrye Bash does not know; it drops unknown tags (BOSH:262-263).
UNKNOWN_TO_WB = {"C.Region", "C.Imagespace", "C.Locklist", "NPC.HairOnly", "Actors.Perks"}
# Tags that steer the patcher but forward no field.
NON_FIELD_TAGS = {"NoMerge", "Deactivate", "Filter", "IIM", "MustBeActiveIfImported", "IgnoreDirty"}


def tag_facts(tag):
    """TAG_FACTS entries for a tag name, resolving aliases; a list (one per current tag)."""
    return [TAG_FACTS[t] for t in TAG_ALIASES.get(tag, [tag]) if t in TAG_FACTS]


def check_citation(text):
    """True when a citation is well formed and names a known source file."""
    found = _CITATION.match(text)
    if not found or found.group(1) not in WB_SOURCES:
        return False
    first = int(found.group(2))
    last = int(found.group(3) or first)
    return 0 < first <= last


def tags_covering(record_type, subrecord, tag_names):
    """Names from `tag_names` whose coverage includes this record type and subrecord group."""
    rtype = record_type.decode() if isinstance(record_type, bytes) else str(record_type)
    sub = subrecord.decode() if isinstance(subrecord, bytes) else str(subrecord)
    hits = []
    expanded = []
    for name in tag_names:
        expanded.extend(TAG_ALIASES.get(name, [name]))
    for name in expanded:
        for types, subs in TAG_COVERAGE.get(name, ()):
            if (types is None or rtype in types) and (subs is None or sub in subs):
                hits.append(name)
                break
    return hits


# ---------------------------------------------------------------- cleaning info (T12b-0)

def _crc_value(value):
    """CRC as an int from a masterlist scalar ('0x17AB5E20', 'ABCD1234', or an int)."""
    if isinstance(value, int):
        return value & 0xffffffff
    text = str(value).strip()
    try:
        return int(text, 16) & 0xffffffff
    except ValueError:
        return None


def _count(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def cleaning_entries(masterlist, plugin_name):
    """{"dirty": [...], "clean": [...]} for a plugin, over every exact and regex entry.

    A dirty row is {crc, util, itm, udr, nav}; a clean row is {crc, util}. Rows without a readable
    crc are dropped. `nav` is the masterlist's deleted-navmesh count.
    """
    out = {"dirty": [], "clean": []}
    for entry in masterlist.entries_for(plugin_name):
        for key in ("dirty", "clean"):
            for item in _list(entry.raw.get(key)):
                if not isinstance(item, dict):
                    continue
                crc = _crc_value(item.get("crc"))
                if crc is None:
                    continue
                row = {"crc": crc, "util": str(item.get("util", ""))}
                if key == "dirty":
                    row.update(itm=_count(item.get("itm")), udr=_count(item.get("udr")),
                               nav=_count(item.get("nav")))
                out[key].append(row)
    return out


def file_crc32(path):
    """CRC32 of a whole file, as LOOT computes it."""
    crc = 0
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            crc = zlib.crc32(block, crc)
    return crc & 0xffffffff


def cleaning_status(masterlist, plugin_name, crc):
    """'dirty' (crc matches a dirty row), 'clean' (matches a clean row) or 'unknown', plus the row."""
    info = cleaning_entries(masterlist, plugin_name)
    for key in ("dirty", "clean"):
        for row in info[key]:
            if row["crc"] == crc:
                return key, row
    return "unknown", None

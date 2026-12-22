"""Owner terminology layer: config/cht-owner-terms.json rewrites CHT values by English trigger."""
import re
from contextlib import contextmanager
from pathlib import Path
from modops_shared import hash_file, read_json
ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PATH = ROOT / "config" / "cht-owner-terms.json"
SCHEMA = "modops.owner-terms.v1"
_CACHE = {}
_RUN = []  # stamps already read by the run that holds one_stat_per_run
def file_stamp(path):
    """(path, size, mtime_ns), or (path, None, None) for a missing file: read once per held run, else on every call."""
    if _RUN and path in _RUN[-1]: return _RUN[-1][path]
    try: stamp = (str(path), (st := path.stat()).st_size, st.st_mtime_ns)
    except OSError: stamp = (str(path), None, None)
    if _RUN: _RUN[-1][path] = stamp
    return stamp
@contextmanager
def one_stat_per_run():
    """Every text of one scan, fill or pipeline sees the same rules; a config edit counts from the next run on."""
    _RUN.append(_RUN[-1] if _RUN else {})
    try: yield
    finally: _RUN.pop()
class Rule:
    __slots__ = ("id", "trigger", "pairs", "scope", "reason", "accept")
    def __init__(self, id, trigger, pairs, scope, reason, accept=()):
        self.id, self.trigger, self.pairs = id, trigger, pairs
        self.scope, self.reason, self.accept = scope, reason, tuple(accept)
    def forms(self): return tuple(dict.fromkeys((*(new for _old, new in self.pairs), *self.accept)))
    def matches(self, english): return isinstance(english, str) and self.trigger.search(english) is not None
def _req(ok, msg):
    if not ok: raise ValueError(msg)
def _parse(data):
    _req(isinstance(data, dict) and data.get("schema") == SCHEMA and isinstance(data.get("rules"), list), "owner terms: bad schema")
    rules, seen = [], set()
    for row in data["rules"]:
        _req(isinstance(row, dict), "owner terms: rule is not an object")
        rid, trig, flags = row.get("id"), row.get("trigger"), row.get("flags", "")
        _req(isinstance(rid, str) and rid and rid not in seen and isinstance(trig, str), "owner terms: rule needs a unique id and a trigger")
        _req(flags in ("", "i"), f"owner terms {rid}: flags must be '' or 'i'")
        seen.add(rid)
        try: regex = re.compile(trig, re.I if flags == "i" else 0)
        except re.error as exc: raise ValueError(f"owner terms {rid}: bad trigger ({exc})") from None
        pairs = []
        for p in row.get("replace", ()):
            _req(isinstance(p, list) and len(p) == 2 and all(isinstance(x, str) and x for x in p) and p[0] != p[1], f"owner terms {rid}: replace needs [old, new] strings")
            pairs.append((p[0], p[1]))
        accept = row.get("accept", [])
        _req(isinstance(accept, list) and all(isinstance(x, str) and x for x in accept), f"owner terms {rid}: accept must be a list of strings")
        _req(bool(pairs) or bool(accept), f"owner terms {rid}: no replacements")
        _req(not any(old in new for old, _ in pairs for _, new in pairs), f"owner terms {rid}: a new form contains an old form")
        for field in ("scope", "reason"): _req(isinstance(row.get(field), str) and row[field].strip(), f"owner terms {rid}: {field} is required")
        rules.append(Rule(rid, regex, tuple(pairs), row["scope"], row["reason"], accept))
    return tuple(rules)
def load_rules(path=None):
    if (key := file_stamp(path := Path(path or DEFAULT_PATH)))[1] is None: return ()
    if key not in _CACHE:
        _CACHE.clear()
        _CACHE[key] = _parse(read_json(path))
    return _CACHE[key]
def digest(path=None):
    try: return hash_file(Path(path or DEFAULT_PATH))
    except OSError: return None
def apply(english, cht, rules=None):
    if not (isinstance(english, str) and isinstance(cht, str)): return cht
    for rule in (load_rules() if rules is None else rules):
        if rule.matches(english):
            for old, new in rule.pairs: cht = cht.replace(old, new)
    return cht
def apply_table(entries, rules=None):
    rules = load_rules() if rules is None else rules
    return {en: apply(en, cht, rules) for en, cht in entries.items()} if rules else dict(entries)
def old_forms(english, cht, rules=None):
    if not (isinstance(english, str) and isinstance(cht, str)): return []
    return [(r.id, o, n) for r in (load_rules() if rules is None else rules) if r.matches(english) for o, n in r.pairs if o in cht]
def missing_forms(english, cht, rules=None):
    if not (isinstance(english, str) and isinstance(cht, str)): return []
    return [(r.id, r.forms()) for r in (load_rules() if rules is None else rules) if r.matches(english) and not any(f in cht for f in r.forms())]

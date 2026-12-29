import re
from contextlib import contextmanager
from pathlib import Path
from modops_shared import (
    REPO_ROOT, ap, geq, gg, gl, gs, gt, hash_file, is_dict, is_list, is_text, leq, load_consts, nany, read_json,
    sub2, vne, vno, vstrip,
)
load_consts(globals(), "owner_terms_c")
ROOT = REPO_ROOT
DEFAULT_PATH = ROOT / 'config/cht-owner-terms.json'
SCHEMA = "modops.owner-terms.v1"
_CACHE = {}
_RUN = []  # stamps already read by the run that holds one_stat_per_run
def file_stamp(path):
    if _RUN and path in _RUN[-1]: return sub2(_RUN, -1, path)
    try: stamp = (str(path), (st := path.stat()).st_size, st.st_mtime_ns)
    except OSError: stamp = (str(path), None, None)
    if _RUN: _RUN[-1][path] = stamp
    return stamp
@contextmanager
def one_stat_per_run():
    _RUN.append(_RUN[-1] if _RUN else {})
    try: yield
    finally: _RUN.pop()
class Rule:
    __slots__ = _QT100
    def __init__(self, id, trigger, pairs, scope, reason, accept=()):
        self.id, self.trigger, self.pairs = id, trigger, pairs
        self.scope, self.reason, self.accept = scope, reason, tuple(accept)
    def forms(self): return tuple(dict.fromkeys((*(new for _old, new in self.pairs), *self.accept)))
    def matches(self, english): return is_text(english) and self.trigger.search(english) is not None
def _req(ok, msg):
    if not ok: raise ValueError(msg)
def _parse(data):
    _req(is_dict(data) and geq(data, "schema", SCHEMA) and is_list(data.get("rules")), "owner terms: bad schema")
    rules = []
    seen = set()
    for row in data["rules"]:
        _req(is_dict(row), "owner terms: rule is not an object")
        rid, trig = gg(row, 'id trigger')
        flags = gs(row, "flags")
        _req(is_text(rid) and rid and rid not in seen and is_text(trig), "owner terms: rule needs a unique id and a trigger")
        _req(flags in _QT101, f"owner terms {rid}: flags must be '' or 'i'")
        seen.add(rid)
        try: regex = re.compile(trig, re.I if flags == "i" else 0)
        except re.error as exc: raise ValueError('owner terms {}: bad trigger ({})'.format(rid, exc)) from None
        pairs = []
        for p in gt(row, "replace"):
            _req(is_list(p) and leq(p, 2) and all(is_text(x) and x for x in p) and vne(p, 0, p[1]), f"owner terms {rid}: replace needs [old, new] strings")
            ap(pairs, p[0], p[1])
        accept = gl(row, "accept")
        _req(is_list(accept) and all(is_text(x) and x for x in accept), f"owner terms {rid}: accept must be a list of strings")
        _req(bool(pairs) or bool(accept), f"owner terms {rid}: no replacements")
        _req(nany((old in new for old, _ in pairs for _, new in pairs)), f"owner terms {rid}: a new form contains an old form")
        for field in _QT102: _req(is_text(row.get(field)) and vstrip(row, field), 'owner terms {}: {} is required'.format(rid, field))
        rules.append(Rule(rid, regex, tuple(pairs), row["scope"], row["reason"], accept))
    return tuple(rules)
def load_rules(path=None):
    if vno(key := file_stamp(path := Path(path or DEFAULT_PATH)), 1): return ()
    if key not in _CACHE:
        _CACHE.clear()
        _CACHE[key] = _parse(read_json(path))
    return _CACHE[key]
def digest(path=None):
    try: return hash_file(Path(path or DEFAULT_PATH))
    except OSError: return
def apply(english, cht, rules=None):
    if not (is_text(english) and is_text(cht)): return cht
    for rule in (load_rules() if rules is None else rules):
        if rule.matches(english):
            for old, new in rule.pairs: cht = cht.replace(old, new)
    return cht
def apply_table(entries, rules=None):
    rules = load_rules() if rules is None else rules
    return {en: apply(en, cht, rules) for en, cht in entries.items()} if rules else dict(entries)
def old_forms(english, cht, rules=None):
    return [] if not (is_text(english) and is_text(cht)) else [(r.id, o, n) for r in (load_rules() if rules is None else rules) if r.matches(english) for o,
        n in r.pairs if o in cht]
def missing_forms(english, cht, rules=None):
    return [] if not (is_text(english) and is_text(cht)) else [(r.id,
        r.forms()) for r in (load_rules() if rules is None else rules) if r.matches(english) and nany((f in cht for f in r.forms()))]

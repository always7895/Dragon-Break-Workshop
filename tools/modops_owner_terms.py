"""Owner terminology layer: config/cht-owner-terms.json rewrites CHT values by English trigger.

Standard library only. The layer runs after the authority merge (official > hand > overrides >
model), so the owner's terms win everywhere the player sees them. A rule has an English trigger
(regex on the source text), replacement pairs (old CHT form to new), a scope note and a reason.
"""

import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PATH = ROOT / "config" / "cht-owner-terms.json"
SCHEMA = "modops.owner-terms.v1"
_CACHE = {}


class Rule:
    __slots__ = ("id", "trigger", "pairs", "scope", "reason", "accept")

    def __init__(self, id, trigger, pairs, scope, reason, accept=()):
        self.id, self.trigger, self.pairs = id, trigger, pairs
        self.scope, self.reason = scope, reason
        self.accept = tuple(accept)  # official compounds that stand in for the new form

    def forms(self):
        """The CHT forms that satisfy this rule when its trigger matches."""
        return tuple(dict.fromkeys((*(new for _old, new in self.pairs), *self.accept)))

    def matches(self, english):
        return isinstance(english, str) and self.trigger.search(english) is not None


def load_rules(path=None):
    """Parse the rule file (cached by path, size and mtime). Malformed data raises ValueError."""
    path = Path(path or DEFAULT_PATH)
    try:
        stat = path.stat()
    except OSError:
        return ()
    key = (str(path), stat.st_size, stat.st_mtime_ns)
    if key not in _CACHE:
        _CACHE.clear()
        _CACHE[key] = _parse(json.loads(path.read_text(encoding="utf-8-sig")))
    return _CACHE[key]


def _parse(data):
    if not isinstance(data, dict) or data.get("schema") != SCHEMA \
            or not isinstance(data.get("rules"), list):
        raise ValueError("owner terms: bad schema")
    rules, seen = [], set()
    for row in data["rules"]:
        if not isinstance(row, dict):
            raise ValueError("owner terms: rule is not an object")
        rid, trig = row.get("id"), row.get("trigger")
        if not (isinstance(rid, str) and rid and rid not in seen and isinstance(trig, str)):
            raise ValueError("owner terms: rule needs a unique id and a trigger")
        seen.add(rid)
        flags = row.get("flags", "")
        if flags not in ("", "i"):
            raise ValueError(f"owner terms {rid}: flags must be '' or 'i'")
        try:
            regex = re.compile(trig, re.I if flags == "i" else 0)
        except re.error as exc:
            raise ValueError(f"owner terms {rid}: bad trigger ({exc})") from None
        pairs = []
        for pair in row.get("replace", ()):
            if not (isinstance(pair, list) and len(pair) == 2
                    and all(isinstance(x, str) and x for x in pair) and pair[0] != pair[1]):
                raise ValueError(f"owner terms {rid}: replace needs [old, new] strings")
            pairs.append((pair[0], pair[1]))
        if not pairs:
            raise ValueError(f"owner terms {rid}: no replacements")
        for old, _new in pairs:
            if any(old in new for _o, new in pairs):
                raise ValueError(f"owner terms {rid}: a new form contains an old form")
        for field in ("scope", "reason"):
            if not (isinstance(row.get(field), str) and row[field].strip()):
                raise ValueError(f"owner terms {rid}: {field} is required")
        accept = row.get("accept", [])
        if not (isinstance(accept, list) and all(isinstance(x, str) and x for x in accept)):
            raise ValueError(f"owner terms {rid}: accept must be a list of strings")
        rules.append(Rule(rid, regex, tuple(pairs), row["scope"], row["reason"], accept))
    return tuple(rules)


def digest(path=None):
    """Identity of the rule set, for cache keys."""
    path = Path(path or DEFAULT_PATH)
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None


def apply(english, cht, rules=None):
    """The CHT value with every matching rule applied."""
    if not isinstance(english, str) or not isinstance(cht, str):
        return cht
    for rule in (load_rules() if rules is None else rules):
        if rule.matches(english):
            for old, new in rule.pairs:
                cht = cht.replace(old, new)
    return cht


def apply_table(entries, rules=None):
    """{EN: CHT} with the layer applied (a new dict)."""
    rules = load_rules() if rules is None else rules
    if not rules:
        return dict(entries)
    return {en: apply(en, cht, rules) for en, cht in entries.items()}


def old_forms(english, cht, rules=None):
    """[(rule id, old form, new form)] still present in `cht` for an English text a rule matches."""
    found = []
    if isinstance(english, str) and isinstance(cht, str):
        for rule in (load_rules() if rules is None else rules):
            if rule.matches(english):
                found.extend((rule.id, old, new) for old, new in rule.pairs if old in cht)
    return found


def missing_forms(english, cht, rules=None):
    """[(rule id, accepted forms)] of every rule the English text triggers whose CHT form is absent.

    Rewriting old forms is not enough: a transliteration (艾迪拉, 戴德拉) or a synonym (惡魔) is
    neither an old form nor the owner's form. A triggered rule needs its new form, or one of its
    accepted official compounds (魔侯 for a Daedric Prince), in the value."""
    found = []
    if isinstance(english, str) and isinstance(cht, str):
        for rule in (load_rules() if rules is None else rules):
            if rule.matches(english) and not any(form in cht for form in rule.forms()):
                found.append((rule.id, rule.forms()))
    return found

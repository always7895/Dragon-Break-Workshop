"""English closure (T6a): export the English left in the final load order, import translations.

Read-only against the install. Standard library only.

    export  scan the profile (modops_translate.scan_profile), take every winning EN/CHS string that
            is not kept source, drop repeated texts, and write JSONL work files per mod, about
            `--chunk` (500) lines each, plus manifest.json.
    import  read translated JSONL files (the exported lines with a `cht` field filled in), validate
            every line and merge the accepted ones into the dictionary the fill reads
            (config/cht-dictionary.json, `entries`: EN text to CHT text). A rejected line is written
            to <out>/rejected/ and stays todo. Importing the same file twice changes nothing.
    status  how many exported lines already have a valid dictionary entry.

How a translation reaches the fill: go's CHT step merges config/cht-dictionary.json into the
profile dictionary (modops_model_translate.sync_hand_dictionary), then build_cht_fill writes a
`ModOps - CHT Fill` plugin / strings / txt for every gap whose exact English text has a usable
entry (modops_translate.usable_dictionary: Traditional value, same placeholders). The dictionary
is keyed by text, not by FormID, so one answer serves every occurrence of that text.
"""

import argparse
import hashlib
import json
import os
import re
import struct
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

import modops_owner_terms as owner_terms  # noqa: E402
import modops_translate as tr  # noqa: E402
from modops_conflicts import iter_records, iter_subrecords, read_tes4  # noqa: E402

SCHEMA = "modops.closure.v1"
DEFAULT_CHUNK = 500
DEFAULT_DICTIONARY = ROOT / "config" / "cht-dictionary.json"
MAX_ALSO = 5
_BRACKET = re.compile(r"\[[^\]\r\n]*\]")


# ---------------------------------------------------------------- export

def text_id(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def mod_slug(mod):
    slug = re.sub(r"[^A-Za-z0-9]+", "-", mod).strip("-")[:48] or "mod"
    return slug.lower() + "-" + hashlib.sha256(mod.encode("utf-8")).hexdigest()[:6]


def remaining_gaps(sc, *, english_words=()):
    """Winning EN/CHS gaps that still need a translation (same filter as the final-winner scan)."""
    for gap in sc.gaps:
        if gap["class"] not in ("EN", "CHS"):
            continue
        if gap["surface"] == "translation_txt" and gap["text"].startswith("$"):
            continue
        if tr.keep_source_reason(gap["text"], english_words=english_words):
            continue
        yield gap


def _edid_map(sc):
    out = {}
    for plugin in getattr(sc, "parsed", ()):
        for key, raw in plugin["record"].get("edids", {}).items():
            out.setdefault(key, raw.decode("utf-8", "replace") if isinstance(raw, bytes) else str(raw))
    return out


def _fid(origins, value):
    index = (value >> 24) & 0xFF
    if index >= len(origins):
        return None
    return (origins[index], value & 0xFFFFFF)


def dialogue_context(path, sc=None):
    """{(origin, object_id): {...}} for every INFO of one plugin: topic, quest and speaker.

    Best effort. A failure returns what was read so far; context never blocks an export.
    """
    out = {}
    edids = _edid_map(sc) if sc is not None else {}
    path = Path(path)

    def label(key):
        if key is None:
            return None
        name = edids.get(key)
        return f"{key[0]}:{key[1]:06X}" + (f" {name}" if name else "")

    def handler(mm, size):
        header = read_tes4(mm, size)
        origins = tr._origins(header["masters"], path)
        dial = {}
        for pos, kind, flags, form_id, end, dial_pos in iter_records(
                mm, size, header["start"], top=frozenset((b"DIAL",))):
            if kind not in (b"DIAL", b"INFO") or not form_id:
                continue
            try:
                body = tr._record_body(mm, pos, end, flags)
            except (ValueError, struct.error):
                continue
            subs, conditions = {}, []
            for name, payload in iter_subrecords(body):
                subs.setdefault(name, payload)
                if name == b"CTDA" and len(payload) >= 20:
                    conditions.append(payload)
            if kind == b"DIAL":
                quest = _fid(origins, struct.unpack("<I", subs[b"QNAM"])[0]) \
                    if len(subs.get(b"QNAM", b"")) == 4 else None
                full = subs.get(b"FULL", b"")
                dial[pos] = {
                    "topic": subs.get(b"EDID", b"").split(b"\0", 1)[0].decode("utf-8", "replace"),
                    "topic_text": (full.split(b"\0", 1)[0].decode("utf-8", "replace")
                                   if len(full) != 4 else ""),
                    "quest": label(quest)}
                continue
            speaker = _fid(origins, struct.unpack("<I", subs[b"ANAM"])[0]) \
                if len(subs.get(b"ANAM", b"")) == 4 else None
            ctx = dict(dial.get(dial_pos, {}))
            # The real speaker is rarely ANAM: it is the GetIsID condition (function 72, param 1
            # the NPC_), else GetIsVoiceType (426, param 1 the VTYP) or GetIsAliasRef (566, the
            # quest alias id) of the response's CTDA conditions.
            speakers, voices, aliases = [], [], []
            for payload in conditions:
                function, param = struct.unpack_from("<H", payload, 8)[0], \
                    struct.unpack_from("<I", payload, 12)[0]
                if function == 72 and label(_fid(origins, param)):
                    speakers.append(label(_fid(origins, param)))
                elif function == 426 and label(_fid(origins, param)):
                    voices.append(label(_fid(origins, param)))
                elif function == 566:
                    aliases.append(str(param))
            if speaker is not None:
                speakers.insert(0, label(speaker))
            ctx["speaker"] = ", ".join(list(dict.fromkeys(speakers))[:3]) or None
            ctx["voice_type"] = ", ".join(list(dict.fromkeys(voices))[:3]) or None
            ctx["quest_alias"] = ", ".join(list(dict.fromkeys(aliases))[:3]) or None
            key = _fid(origins, form_id)
            if key:
                out[key] = {k: v for k, v in ctx.items() if v}

    try:
        tr._open_plugin(path, handler)
    except (OSError, ValueError, struct.error, tr.PluginError, tr.zlib.error):
        pass
    return out


def collect_items(sc, *, english_words=(), known=None):
    """One item per distinct text, assigned to the mod holding most of its occurrences.

    The dictionary is keyed by text, so a text shared by several mods is translated once.
    `known` ({EN: CHT} of usable hand, override and official values): such a text gets
    `has_entry` and `known_cht`; a go rebuild closes it, it needs no translator.
    """
    known = known or {}
    edids = _edid_map(sc)
    by_text = {}
    for gap in remaining_gaps(sc, english_words=english_words):
        by_text.setdefault(gap["text"], []).append(gap)
    contexts = {}
    items = []
    for text, gaps in by_text.items():
        counts = Counter(g["mod"] for g in gaps)
        mod = sorted(counts, key=lambda m: (-counts[m], m.casefold()))[0]
        first = next(g for g in gaps if g["mod"] == mod)
        item = {"id": text_id(text), "mod": mod, "surface": first["surface"],
                "plugin": first["plugin"], "record": first["record"], "formid": first["formid"],
                "field": first["subrecord"], "en": text, "class": first["class"], "count": len(gaps)}
        if text in known:
            item["has_entry"] = True
            item["known_cht"] = known[text]
        if first["surface"] == "plugin_text":
            key = (first.get("origin"), first.get("object_id"))
            if edids.get(key):
                item["editor_id"] = edids[key]
            if first["record"] == "INFO" and first.get("parsed") is not None:
                if first["parsed"] not in contexts:
                    contexts[first["parsed"]] = dialogue_context(
                        sc.parsed[first["parsed"]]["path"], sc)
                info = contexts[first["parsed"]].get(key)
                if info:
                    item["context"] = info
        else:
            item["editor_id"] = str(first["formid"])  # txt key, or "-" for MCM display text
        others = [f"{g['plugin']}|{g['formid']}|{g['record']}.{g['subrecord']}"
                  for g in gaps if g is not first and g["mod"] == mod][:MAX_ALSO]
        if others:
            item["also"] = others
        other_mods = sorted(m for m in counts if m != mod)
        if other_mods:
            item["shared_with"] = other_mods
        items.append(item)
    return items


def _line(row):
    return json.dumps(row, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def export_batches(sc, out_dir, *, chunk=DEFAULT_CHUNK, english_words=(), known=None,
                   skip_known=False):
    """Write <out>/<mod-slug>-NNN.jsonl and <out>/manifest.json; returns the manifest."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    items = collect_items(sc, english_words=english_words, known=known)
    skipped_known = [i for i in items if i.get("has_entry")] if skip_known else []
    if skip_known:
        items = [i for i in items if not i.get("has_entry")]
    by_mod = defaultdict(list)
    for item in items:
        by_mod[item["mod"]].append(item)
    rank = {"plugin_text": 0, "translation_txt": 1, "mcm_config": 2}
    mods, written = [], set()
    for mod in sorted(by_mod, key=lambda m: (-len(by_mod[m]), m.casefold())):
        rows = sorted(by_mod[mod], key=lambda i: (rank.get(i["surface"], 9), i["plugin"].casefold(),
                                                  i["record"], i["formid"], i["field"], i["en"]))
        files = []
        for start in range(0, len(rows), chunk):
            name = f"{mod_slug(mod)}-{start // chunk + 1:03d}.jsonl"
            (out / name).write_text("".join(_line(r) + "\n" for r in rows[start:start + chunk]),
                                    encoding="utf-8", newline="\n")
            written.add(name)
            files.append({"file": name, "lines": len(rows[start:start + chunk])})
        mods.append({"mod": mod, "unique": len(rows),
                     "strings": sum(r["count"] for r in rows), "batches": len(files), "files": files})
    for stale in out.glob("*.jsonl"):  # a rerun after progress must not leave old chunk files
        if stale.name not in written:
            stale.unlink()
    manifest = {"schema": SCHEMA, "profile": sc.ctx.profile if hasattr(sc, "ctx") else None,
                "chunk": chunk, "mods": mods, "skipped_known": len(skipped_known),
                "flagged_known": sum(1 for i in items if i.get("has_entry")),
                "totals": {"mods": len(mods), "unique": len(items),
                           "strings": sum(i["count"] for i in items),
                           "batches": sum(m["batches"] for m in mods)}}
    (out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
                                       encoding="utf-8", newline="\n")
    return manifest


# ---------------------------------------------------------------- validation

# Mainland vocabulary that cht-taiwan-terms.json does not list; rejected in every answer.
MAINLAND_EXTRA = ("插件", "信息", "質量", "默認", "激活", "用戶", "登錄", "網絡", "鼠標", "屏幕",
                  "文件夾", "服務器", "硬盤", "打印", "軟件", "硬件", "視頻", "音頻", "調試")
_INTERJECTIONS = frozenset(("hello", "greetings", "welcome", "well", "yes", "no", "please", "thanks",
                            "sorry", "listen", "look", "come", "go", "stop", "wait", "help"))
_WORDS = re.compile(r"[A-Za-z](?:[A-Za-z']*[A-Za-z])?")
_EDGE = re.compile(r"\A(\s*).*?(\s*)\Z", re.S)
_TABLE_ROW = re.compile(r"^\|\s*([^|]+?)\s*\|\s*([^|]+?)\s*\|\s*$")
_CJK = re.compile("[一-鿿]")
LABEL_FIELDS = ("FULL", "ITXT")


def glossary_table_terms(path):
    """{English: CHT} from the `| English | CHT |` tables of a glossary markdown file.

    Rows with alternatives or notes (slash, parentheses) are not exact terms and are skipped."""
    terms = {}
    try:
        text = Path(path).read_text(encoding="utf-8-sig")
    except OSError:
        return terms
    for line in text.splitlines():
        m = _TABLE_ROW.match(line)
        if not m:
            continue
        en, zh = m.group(1), m.group(2)
        if (en in ("English", "---") or not _CJK.search(zh) or re.search(r"[/(),;]", en + zh)
                or len(en) > 40 or "|" in zh):
            continue
        terms.setdefault(en, zh)
    return terms


VERB_STARTS = frozenset((
    "Explore Retrieve Return Talk Find Speak Defeat Kill Collect Deliver Bring Visit Go Enter Travel "
    "Meet Ask Read Obtain Complete Investigate Escort Clear Destroy Steal Learn Take Use Open Get "
    "Search Follow Report Protect Rescue Help Check Fight Join Seek Convince Persuade Examine "
    "Discover Reach Stop Choose Wait Start Give Cast Accept Activate Pick Optional").split())
# Forms official text uses besides the single pair value (Tamriel 泰姆瑞爾 and 泰姆瑞爾大陸, Dwemer
# 鍛莫 and 矮人, ...). A term listed here is enforced even when the English word is also ordinary.
ALT_FORMS = {
    "Tamriel": ("泰姆瑞爾",), "Dwemer": ("鍛莫", "矮人"), "The Rift": ("裂痕", "裂谷"),
    "Bosmer": ("木精靈", "波茲莫"), "Dunmer": ("丹莫", "暗精靈"), "Altmer": ("傲爾特莫", "高等精靈"),
    "Orsimer": ("歐瑞斯莫", "獸人"), "Daedra": ("魔神",), "Shrine of Mehrunes Dagon": ("神殿", "祭壇"),
    "Whiterun": ("白漫",), "Solitude": ("獨孤城",), "Dragonborn": ("龍裔",), "Skyrim": ("天際",),
}
_QUOTED = re.compile(r"[（(「『\"“][^）)」』\"”]*[）)」』\"”]")


class Rules:
    """Everything a translated line is checked against. Offline; reads config files only."""

    def __init__(self, *, official_cache=None, overrides_path=None, glossary_md=None):
        import modops_model_translate as mt
        taiwan = tuple(dict.fromkeys((*mt._taiwan_terms(), *MAINLAND_EXTRA)))
        self.ambiguous = mt._ambiguous_examples()
        self.owner = owner_terms.load_rules()  # owner terms beat official, hand and override forms
        overrides = owner_terms.apply_table(mt._overrides(overrides_path), self.owner)
        official = {}
        ambiguous_official, case_counts, lowercase = {}, None, ()
        if official_cache:
            data = mt._json(official_cache, {})
            if isinstance(data, dict) and isinstance(data.get("entries"), dict):
                official = {k: v for k, v in data["entries"].items()
                            if isinstance(k, str) and isinstance(v, str)}
                official = owner_terms.apply_table(official, self.owner)
                ambiguous_official = {
                    en: ({owner_terms.apply(en, v, self.owner): n for v, n in variants.items()}
                         if isinstance(variants, dict) else variants)
                    for en, variants in (data.get("ambiguous", {}) or {}).items()}
                case_counts = data.get("case_counts")
                lowercase = frozenset(data.get("lowercase_words", ()) or ())
        # The official cache keeps a text with one remaining variant under "ambiguous" only; once
        # the owner layer has folded the variants (Daedra: 魔族 / 外來神 -> 魔神) it is a plain pair.
        for en, variants in ambiguous_official.items():
            if isinstance(variants, dict) and len(variants) == 1:
                official.setdefault(en, next(iter(variants)))
        # Official usage overrides the mainland list: 高級結界術 is the official spelling.
        blob = chr(10).join(official.values())
        self.taiwan = tuple(t for t in taiwan if blob.count(t) < 3)
        fixed = {**official, **overrides}
        keys = tr.glossary_ambiguous_keys(fixed, ambiguous_official, chosen_keys=overrides)
        index = tr.glossary_index(fixed, lowercase_words=lowercase, ambiguous_keys=keys,
                                  mainland_terms=self.taiwan)
        supported, evidence = tr.glossary_supported_keys(
            index, fixed, authoritative_keys=overrides, official_keys=official,
            case_counts=case_counts)
        self.index = tr.glossary_filter_supported(index, supported, evidence["enforced_values"])
        self.lowercase = lowercase
        self.ambiguous_keys = keys
        self.mt = mt
        # Whole-text authority: a reviewed override, else an unambiguous official pair. It always
        # wins over every term rule below.
        # An official text with several renderings is ambiguous, unless the owner layer folded them
        # into one (Daedra: 魔族 or 外來神 both became 魔神): then the owner form is its exact pair.
        blocked = {k.casefold() for k, variants in ambiguous_official.items()
                   if not (isinstance(variants, dict) and len(variants) == 1)}
        self.exact = {k: v for k, v in official.items() if k.casefold() not in blocked}
        self.exact.update(overrides)
        self._ordinary = (tr._keep_source_dictionary_words() | tr._GLOSSARY_STOPWORDS
                          | _INTERJECTIONS)
        self.proper = self._proper_nouns(official)
        # Terms checked inside longer text: every override and glossary-file row, plus official
        # multi-word names and single words that the official corpus only ever writes as names.
        terms = {}
        for en, zh in official.items():
            if en.casefold() not in blocked and self._official_term(en, zh):
                terms[en] = zh
        terms.update(owner_terms.apply_table(glossary_table_terms(glossary_md))
                     if glossary_md else {})
        terms.update(overrides)
        self.terms, self.whole_text_only = {}, set()
        for en, zh in terms.items():
            if tr.is_glossary_stopword(en):
                continue
            if " " not in en and en not in ALT_FORMS and self._common_word(en):
                self.whole_text_only.add(en)  # Health, Calm, Poison, Smithing ...: exact match only
                continue
            forms = {zh, *ALT_FORMS.get(en, ())}
            for variant in ambiguous_official.get(en, ()) if isinstance(ambiguous_official, dict) else ():
                forms.add(variant)
            for rule in self.owner:  # 迪德拉, 伊德拉 and 魔侯 are allowed next to 魔神 and 聖靈
                if rule.matches(en):
                    forms.update(rule.forms())
            self.terms[en] = frozenset(forms)
        # Official phrases (2 to 6 words): when one is in the English and its official CHT is in the
        # answer, the single-term rules for the words inside it are not enforced there.
        self._phrases = defaultdict(list)
        for en, zh in official.items():
            words = en.split()
            if (2 <= len(words) <= 6 and len(en) <= 60 and len(zh) <= 24 and _CJK.search(zh)
                    and re.fullmatch(r"[A-Za-z' ,.-]+", en)):
                self._phrases[_WORDS.findall(en)[0].casefold()].append((en.rstrip(" ."), zh))
        # Official multi-word names (Merryfair Farm, The Ragged Flagon, Agent Lorcalin ...) that the
        # term table above does not hold: every word capitalised (or of/the/and), 2 to 4 words, a
        # short plain Chinese value. They are checked case-sensitively, as whole phrases.
        self.names = {}
        for en, zh in official.items():
            words = en.split()
            if (en.casefold() in blocked or en in self.terms or not 2 <= len(words) <= 4
                    or len(en) > 40 or not re.fullmatch(r"[A-Z][A-Za-z'-]*(?: (?:of|the|and|[A-Z][A-Za-z'-]*))+", en)
                    or words[0] in VERB_STARTS or words[0] in ("Board", "Take", "Leave", "Pick") or not 2 <= len(zh) <= 10
                    or not re.fullmatch(r"[一-鿿．·-]+", zh)):
                continue
            self.names[en] = zh
        self._by_word = defaultdict(list)
        for en in self.terms:
            self._by_word[_WORDS.findall(en)[0].casefold()].append(en)

    def _owner_form_present(self, term, cht):
        """True when an owner rule the term triggers has one of its allowed forms in `cht`; the
        owner check (`missing_forms`) already enforces it, so the glossary row must not object."""
        return any(f in cht for rule in self.owner if rule.matches(term) for f in rule.forms())

    def _common_word(self, word):
        folded = word.casefold()
        return (folded in self.lowercase or folded in self._ordinary or word not in self.proper)

    @staticmethod
    def _proper_nouns(official):
        """Words the official corpus writes capitalised in mid-sentence at least twice, never lower."""
        capital, lower = Counter(), Counter()
        for text in official:
            for i, m in enumerate(_WORDS.finditer(text)):
                word = m.group()
                if word[0].islower():
                    lower[word.casefold()] += 1
                elif i:
                    capital[word] += 1
        return frozenset(w for w, n in capital.items() if n >= 2 and not lower[w.casefold()])

    def _official_term(self, en, zh):
        words = en.split()
        if not (3 <= len(en) <= 40 and 1 <= len(words) <= 4 and en[0].isupper()
                and re.fullmatch(r"[A-Za-z' -]+", en) and 1 <= len(zh) <= 12
                and _CJK.search(zh) and not re.search(r"[，。？！：；、「」…<>%$\[\]{}\d]", zh)
                and words[0] not in VERB_STARTS):
            return False
        if len(words) == 1:
            return len(en) >= 5 and en in self.proper and en.casefold() not in self._ordinary
        if any(w == "the" and (i == 0 or words[i - 1] != "of") for i, w in enumerate(words)):
            return False  # a sentence fragment such as "Defeat the Guardian Wolf"
        if not all(w[0].isupper() or w in ("of", "the") for w in words):
            return False
        # A name holds at least one proper-noun word of the official corpus.
        return any(w in self.proper for w in words if w not in ("of", "the"))

    def _term_problem(self, en, cht):
        visible = tr._GLOSSARY_HIDDEN.sub(lambda m: " " * len(m.group()), en)
        folded = {w.casefold() for w in _WORDS.findall(visible)}
        for word in folded:
            for phrase, zh in self._phrases.get(word, ()):
                if zh in cht and phrase in visible:
                    visible = visible.replace(phrase, " " * len(phrase))
        folded = {w.casefold() for w in _WORDS.findall(visible)}
        folded |= {w[:-2] for w in folded if w.endswith("'s") and len(w) > 3}  # Ogmund's -> ogmund
        found = []
        for word in folded:
            for term in self._by_word.get(word, ()):
                flags = re.I if " " in term else 0  # multi-word names ignore Title Case variants
                for m in re.finditer(r"(?<![A-Za-z0-9-])" + re.escape(term) + r"(?![A-Za-z0-9-])",
                                     visible, flags):
                    surface = m.group().split()
                    if all(w[0].isupper() or w in ("of", "the", "and", "in") for w in surface)                             or not term[0].isupper():
                        found.append((m.start(), m.end(), term))
        for start, end, term in sorted(set(found)):
            if any(o != (start, end, term) and o[0] <= start and end <= o[1] and o[1] - o[0] > end - start
                   for o in found):
                continue  # inside a longer name that is checked on its own
            forms = self.terms[term]
            if any(f in cht or (len(f) >= 3 and f[:-1] in cht) for f in forms):
                continue  # 邊塞領 may be written 邊塞
            if " " not in term and any(f.endswith("人") for f in forms) \
                    and re.match(r" [A-Z]", visible[end:]):
                continue  # a race word as an adjective: Imperial City
            lead = visible[:start].rstrip(" \"'(")
            if (" " not in term and (not lead or lead[-1] in ".!?:\n")
                    and term.casefold() in self._ordinary):
                continue  # a sentence-initial ordinary word is not the name
            return "glossary term not preserved: " + term + " (" + " or ".join(sorted(forms)) + ")"
        return None

    def _name_problem(self, en, cht):
        """An official multi-word name in `en` must appear with its official value in `cht`.

        A name inside a longer Title Case phrase (Cyrod Leather Hood, Giant Ebony Greatsword) is a
        different item and is skipped, as is a quest line that merely starts like an official one."""
        visible = tr._GLOSSARY_HIDDEN.sub(lambda m: " " * len(m.group()), en)
        hits = []
        for name, zh in self.names.items():
            if name not in visible:
                continue
            for m in re.finditer(r"(?<![A-Za-z0-9-])" + re.escape(name) + r"(?![A-Za-z0-9-])", visible):
                before = re.search(r"([A-Za-z'-]+)[ ]$", visible[:m.start()])
                after = re.match(r" ([A-Za-z'-]+)", visible[m.end():])
                if before and before.group(1)[0].isupper() and not before.group(1).endswith("'s"):
                    continue  # embedded in a longer Title Case phrase
                if after and after.group(1)[0].isupper():
                    continue
                if re.match(r" of [A-Z]", visible[m.end():]):
                    continue  # "The Pit of Strife" is another name, not The Pit
                hits.append((m.start(), m.end(), name, zh))
        for start, end, name, zh in sorted(hits):
            if any(o[:3] != (start, end, name) and o[0] <= start and end <= o[1] and o[1] - o[0] > end - start
                   for o in hits):
                continue  # inside a longer official name
            if zh not in cht and (len(zh) < 3 or zh[:-1] not in cht):
                return "official name not preserved: " + name + " (" + zh + ")"
        return None

    def _english_left(self, en, cht):
        if en == cht:
            return None
        allowed = set(_WORDS.findall(tr._GLOSSARY_HIDDEN.sub(" ", en)))
        folded = {w.casefold() for w in allowed}
        visible = tr._GLOSSARY_HIDDEN.sub(" ", cht)
        for m in _QUOTED.finditer(visible):  # a quoted or bracketed source word: （indigo）
            words = _WORDS.findall(m.group())
            if words and all(w.casefold() in folded for w in words):
                visible = visible.replace(m.group(), " ")
        left = []
        for word in _WORDS.findall(visible):
            if len(word) == 1 or (word.isupper() and word.casefold() in folded):
                continue
            if word in allowed and word[0].isupper() and word.casefold() not in self._ordinary:
                continue
            left.append(word)
        if left:
            return "English words left: " + ", ".join(list(dict.fromkeys(left))[:5])
        return None

    def problem(self, row, cht):
        """Why `cht` may not stand for row["en"], or None."""
        en = row["en"]
        if not isinstance(cht, str) or not cht.strip():
            return "empty translation"
        if _EDGE.match(cht).groups() != _EDGE.match(en).groups():
            return "leading or trailing whitespace differs"
        if tr._KANA.search(en) or tr._KANA.search(cht):
            return "kana (Japanese) text"
        stale = owner_terms.old_forms(en, cht, self.owner)
        if stale:
            return "owner term: " + ", ".join(f"use {new} not {old}" for _r, old, new in stale)
        if self.exact.get(en) != cht:
            absent = owner_terms.missing_forms(en, cht, self.owner)
            if absent:
                return "owner term: " + ", ".join(
                    f"{rid} needs " + " or ".join(forms) for rid, forms in absent)
        if len(_BRACKET.findall(en)) != len(_BRACKET.findall(cht)) or \
                en.count("[") != cht.count("[") or en.count("]") != cht.count("]"):
            return "square brackets differ"
        fields = {row.get("field", "")} | {x.rsplit(".", 1)[-1] for x in row.get("also", ()) or ()}
        if fields & set(LABEL_FIELDS) and len(cht) > max(16, len(en)):
            return "short player-visible label too long"
        exact = self.exact.get(en)
        terms = [] if exact == cht or row.get("class") != "EN" else [
            h for h in tr.glossary_hits(en, self.index) if h[0] not in self.whole_text_only
            and not self._owner_form_present(h[0], cht)]
        item = {"en": en, "terms": terms,
                "where": f"{row.get('record', '')}.{row.get('field', '')} {row.get('plugin', '')}"}
        reason = self.mt.check_answer(item, cht, taiwan=self.taiwan, ambiguous=self.ambiguous,
                                      exact=exact, lowercase_words=self.lowercase,
                                      ambiguous_keys=self.ambiguous_keys)
        if reason and exact is not None and reason.startswith("authoritative"):
            return reason + ": use " + exact
        if exact == cht:
            return reason  # the official pair for the whole text always wins over a term rule
        return (reason or self._term_problem(en, cht) or self._name_problem(en, cht)
                or self._english_left(en, cht))


# ---------------------------------------------------------------- import

def _read_jsonl(path):
    rows = []
    for number, raw in enumerate(Path(path).read_text(encoding="utf-8-sig").splitlines(), 1):
        if not raw.strip():
            continue
        try:
            row = json.loads(raw)
        except ValueError as exc:
            rows.append({"_error": f"line {number}: invalid JSON ({exc})", "_line": number})
            continue
        if not isinstance(row, dict):
            rows.append({"_error": f"line {number}: not an object", "_line": number})
            continue
        row["_line"] = number
        rows.append(row)
    return rows


def import_files(paths, *, dictionary_path=DEFAULT_DICTIONARY, rules=None, reject_dir=None,
                 dry_run=False):
    """Validate translated JSONL files and merge accepted lines into the dictionary.

    A line is {"en", "cht", ...exported fields}. Accepted: new entries and identical re-imports.
    An existing entry with a different value is kept (the hand dictionary wins) and reported.
    Returns a summary; the dictionary file is rewritten only when entries were added.
    """
    rules = rules or Rules()
    dictionary_path = Path(dictionary_path)
    data = json.loads(dictionary_path.read_text(encoding="utf-8-sig")) if dictionary_path.is_file() \
        else {"schema": "modops.cht-dictionary.v1", "entries": {}}
    entries = dict(data.get("entries", {}))
    summary = {"files": 0, "lines": 0, "accepted": 0, "added": 0, "unchanged": 0, "kept_existing": 0,
               "todo": 0, "rejected": 0, "source_chinese": 0, "reasons": Counter(), "per_file": []}
    pending = {}
    for path in paths:
        path = Path(path)
        rows = _read_jsonl(path)
        rejected, stats = [], Counter()
        for row in rows:
            summary["lines"] += 1
            if "_error" in row:
                rejected.append({"line": row["_line"], "reason": row["_error"]})
                continue
            en, cht = row.get("en"), row.get("cht")
            if not isinstance(en, str) or not en:
                rejected.append({"line": row["_line"], "reason": "missing en"})
                continue
            if tr.classify_source(en) == "CHS":
                stats["source_chinese"] += 1  # already Chinese: not an English gap, nothing to import
                continue
            if row.get("id") not in (None, text_id(en)):
                rejected.append({"id": text_id(en), "line": row["_line"], "en": en, "reason": "id does not match en"})
                continue
            if cht in (None, ""):
                stats["todo"] += 1
                continue
            if isinstance(cht, str) and cht.strip():  # copy the source edge whitespace
                lead = en[:len(en) - len(en.lstrip())]
                trail = en[len(en.rstrip()):]
                cht = lead + cht.strip() + trail
            reason = rules.problem(row, cht)
            if reason:
                rejected.append({"id": text_id(en), "line": row["_line"], "en": en, "cht": cht, "reason": reason})
                continue
            if pending.get(en, cht) != cht:
                rejected.append({"id": text_id(en), "line": row["_line"], "en": en, "cht": cht,
                                 "reason": "another line of this import gives a different value"})
                continue
            pending[en] = cht
            stats["accepted"] += 1
        for item in rejected:
            summary["reasons"][item["reason"].split(":")[0]] += 1
        if reject_dir is not None and not dry_run:
            target = Path(reject_dir) / (path.stem + ".rejected.jsonl")
            if rejected:
                Path(reject_dir).mkdir(parents=True, exist_ok=True)
                target.write_text("".join(_line(r) + "\n" for r in rejected), encoding="utf-8",
                                  newline="\n")
            elif target.exists():
                target.unlink()
        summary["files"] += 1
        summary["accepted"] += stats["accepted"]
        summary["todo"] += stats["todo"]
        summary["source_chinese"] += stats["source_chinese"]
        summary["rejected"] += len(rejected)
        summary["per_file"].append({"file": path.name, "accepted": stats["accepted"],
                                    "todo": stats["todo"], "rejected": len(rejected)})
    for en, cht in pending.items():
        if en not in entries:
            entries[en] = cht
            summary["added"] += 1
        elif entries[en] == cht:
            summary["unchanged"] += 1
        else:
            summary["kept_existing"] += 1
    if summary["added"] and not dry_run:
        data["entries"] = dict(sorted(entries.items()))
        data.setdefault("schema", "modops.cht-dictionary.v1")
        temporary = dictionary_path.with_name(dictionary_path.name + ".pending")
        temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n",
                             encoding="utf-8", newline="\n")
        os.replace(temporary, dictionary_path)
    summary["reasons"] = dict(summary["reasons"])
    return summary


def known_values(dictionary_path=DEFAULT_DICTIONARY):
    """{EN: CHT} the next fill already writes: usable hand dictionary entries and reviewed overrides."""
    import modops_model_translate as mt
    usable, _rejected = tr.usable_dictionary({**tr.load_dictionary(dictionary_path), **mt._overrides()})
    return usable


def status(batch_dir, dictionary_path=DEFAULT_DICTIONARY):
    entries = tr.load_dictionary(dictionary_path)
    done = total = 0
    per_mod = {}
    for path in sorted(Path(batch_dir).glob("*.jsonl")):
        for row in _read_jsonl(path):
            if "en" not in row:
                continue
            total += 1
            hit = row["en"] in entries
            done += hit
            slot = per_mod.setdefault(row.get("mod", path.stem), [0, 0])
            slot[0] += hit
            slot[1] += 1
    return {"done": done, "total": total, "todo": total - done,
            "per_mod": {m: {"done": d, "total": t} for m, (d, t) in sorted(per_mod.items())}}


# ---------------------------------------------------------------- CHT translation mods (Nexus)

_ZH_NAME = re.compile(r"chinese|traditional|\bcht\b|cht[ _-]|[ _-]cht|taiwan|\bzh\b|\btw\b|"
                      r"\btc\b|繁|中文|漢化|汉化|正體|正体|國語", re.I)


def search_key(mod_name, version=""):
    """Nexus search text of a catalogue mod name: version dropped, cut at the first ' - '."""
    name = mod_name[:-len(version)].rstrip() if version and mod_name.endswith(version) else mod_name
    return name.split(" - ")[0].strip() or name


# The Nexus page name is not always the catalogue name; extra search texts per search key.
SEARCH_ALIASES = {
    "Alternate Start": ("Live Another Life",),
    "OBIS SE": ("Organized Bandits",),
    "The Notice Board SE": ("Notice Board",),
    "Lore Weapon Expansion SE": ("Lore Weapon Expansion",),
    "VIGILANT SE": ("Vigilant",),
    "Wet and Cold SE": ("Wet and Cold",),
    "Zim's Immersive Artifacts": ("Immersive Artifacts",),
    "Even Better Quest Objectives SE": ("Better Quest Objectives",),
    "New Beginnings": ("Live Another Life Extension",),
}


def find_cht_mods(names, catalogue_path=None, *, query=None, files=None, pages=3, page_size=100):
    """For each mod name: Nexus mods whose name matches it and looks Traditional Chinese.

    `query(graphql, variables)` and `files(mod_id)` default to the toolkit's Nexus metadata client
    (modops.nexus_query / modops.nexus_files; metadata only, no web scraping). Returns rows
    {mod, search, base_modid, candidates: [{modid, name, files: [...], in_catalogue}]}.
    """
    import modops
    query = query or modops.nexus_query
    files = files or modops.nexus_files
    path = Path(catalogue_path) if catalogue_path else ROOT / "config" / "modlist-catalog.json"
    entries = json.loads(path.read_text(encoding="utf-8-sig")).get("entries", [])
    by_name = {e.get("name"): e for e in entries}
    known = {}
    for e in entries:
        for mid in [e.get("modid"), *(e.get("nexus_alias_modids") or [])]:
            if isinstance(mid, int) and mid:
                known.setdefault(mid, e.get("name"))
    graphql = ("query($f:ModsFilter,$o:Int,$c:Int){mods(filter:$f,offset:$o,count:$c)"
               "{totalCount nodes{modId name}}}")
    rows = []
    for name in names:
        entry = by_name.get(name) or {}
        key = search_key(name, str(entry.get("version") or ""))
        seen, found, total = set(), [], 0
        for text in (key, *SEARCH_ALIASES.get(key, ())):
            for page in range(pages):
                data = query(graphql, {"o": page * page_size, "c": page_size, "f": {
                    "name": [{"value": text, "op": "WILDCARD"}],
                    "gameDomainName": [{"value": "skyrimspecialedition"}]}})
                block = data.get("mods") or {}
                if page == 0:
                    total += block.get("totalCount") or 0
                nodes = block.get("nodes") or []
                for node in nodes:
                    mid, title = node.get("modId"), str(node.get("name") or "")
                    if mid in seen or not _ZH_NAME.search(title):
                        continue
                    seen.add(mid)
                    found.append({"modid": mid, "name": title})
                if len(nodes) < page_size:
                    break
        for item in found:
            item["in_catalogue"] = known.get(item["modid"])
            try:
                item["files"] = [{"fileid": f.get("fileId"), "name": f.get("name"),
                                  "version": f.get("version"), "category": f.get("category")}
                                 for f in files(item["modid"])]
            except Exception as exc:  # one dead mod page must not drop the others
                item["files"] = []
                item["files_error"] = type(exc).__name__
        rows.append({"mod": name, "search": key, "base_modid": entry.get("modid"),
                     "nexus_matches": total, "candidates": found})
    return rows


# ---------------------------------------------------------------- CLI

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    exp = sub.add_parser("export", help="write JSONL work files for the English left")
    for name in ("mo2", "game-root", "ini-dir", "backup-dir", "tools-dir", "downloads", "catalog"):
        exp.add_argument(f"--{name}", default=None)
    exp.add_argument("--profile", required=True)
    exp.add_argument("--out", required=True)
    exp.add_argument("--chunk", type=int, default=DEFAULT_CHUNK)
    exp.add_argument("--mark-known", action="store_true",
                     help="flag texts that already have a usable hand dictionary or override entry")
    exp.add_argument("--skip-known", action="store_true", help="leave those texts out (implies --mark-known)")
    imp = sub.add_parser("import", help="validate translated JSONL and merge into the dictionary")
    imp.add_argument("files", nargs="+")
    imp.add_argument("--dictionary", default=str(DEFAULT_DICTIONARY))
    imp.add_argument("--official-cache", default=None,
                     help="profile modops-cht-official.json (read only) for official glossary terms")
    imp.add_argument("--glossary", default=None,
                     help="glossary markdown whose | English | CHT | rows are enforced as terms")
    imp.add_argument("--reject-dir", default=None)
    imp.add_argument("--dry-run", action="store_true")
    cht = sub.add_parser("cht-mods", help="Nexus Traditional Chinese translation mods of the top mods")
    cht.add_argument("batch_dir")
    cht.add_argument("--top", type=int, default=20)
    cht.add_argument("--out", required=True)
    stat = sub.add_parser("status", help="how many exported lines already have an entry")
    stat.add_argument("batch_dir")
    stat.add_argument("--dictionary", default=str(DEFAULT_DICTIONARY))
    args = parser.parse_args(argv)
    if args.cmd == "export":
        import modops
        sc = tr.scan_profile(modops.Context(args))
        known = known_values() if args.mark_known or args.skip_known else None
        manifest = export_batches(sc, args.out, chunk=args.chunk, known=known,
                                  skip_known=args.skip_known)
        print(json.dumps(manifest["totals"], indent=1))
        return 0
    if args.cmd == "import":
        reject = args.reject_dir or str(Path(args.files[0]).resolve().parent / "rejected")
        summary = import_files(args.files, dictionary_path=args.dictionary,
                               rules=Rules(official_cache=args.official_cache,
                                           glossary_md=args.glossary),
                               reject_dir=reject, dry_run=args.dry_run)
        print(json.dumps({k: v for k, v in summary.items() if k != "per_file"},
                         ensure_ascii=False, indent=1))
        return 0 if not summary["rejected"] else 2
    if args.cmd == "cht-mods":
        manifest = json.loads((Path(args.batch_dir) / "manifest.json").read_text(encoding="utf-8"))
        top = sorted(manifest["mods"], key=lambda m: (-m["strings"], m["mod"]))[:args.top]
        rows = find_cht_mods([m["mod"] for m in top])
        for row, mod in zip(rows, top):
            row["strings"] = mod["strings"]
        Path(args.out).write_text(json.dumps(rows, ensure_ascii=False, indent=2) + "\n",
                                  encoding="utf-8", newline="\n")
        print(json.dumps([{"mod": r["mod"], "candidates": len(r["candidates"])} for r in rows],
                         ensure_ascii=False, indent=1))
        return 0
    print(json.dumps(status(args.batch_dir, args.dictionary), ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

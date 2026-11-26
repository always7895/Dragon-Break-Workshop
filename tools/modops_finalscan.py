"""Final-winner localisation gate (E7): English left in the final load order, translation files, raw `$` keys.

Read-only, standard library only. It works on modops_translate.scan_profile, which already resolves
the final load order (conflict patch, CHT fill, Face Forward, DynDOLOD, Occlusion are ordinary
plugins) and the winning resource of every path, localized plugins through the lstring reader.

Three checks, one report (`verify_final_winners`, schema modops.finalscan.v1):

1. English. Every winning player-visible string (FULL, DESC, ITXT, ... of plugins, translation
   files, MCM config text) still classed EN or CHS is a finding unless it is
   - kept source with a reason (modops_translate.keep_source_reason), or
   - on the allowlist file (config/final-english-allowlist.json), every entry with a reason.
   The records the conflict patch wins (NPC_ and LCTN copied from localized plugins) are listed in
   `conflict_patch` and must be CHT after the patch fill.
2. Translation files (G3). For every winning Interface/Translations/<name>_english.txt the runtime
   language file (<name>_<language>.txt; the toolkit runs sLanguage=ENGLISH, so the fill replaces
   the english file itself) must exist, be UTF-16 LE with a BOM, parse strictly, and carry every key of
   the English source (the highest non-generated provider).
3. Raw `$` keys (F5). A winning MCM config text or plugin text that starts with `$KEY` while no
   winning runtime translation file defines KEY would show the raw key in the UI.

`ok` is false when any of these has findings. The controller hooks `verify_final_winners` into go's
final VERIFY; this module changes nothing on disk.
"""

import json
import re
from collections import Counter
from pathlib import Path

import modops_translate as tr

SCHEMA = "modops.finalscan.v1"
ALLOWLIST = Path(__file__).resolve().parents[1] / "config" / "final-english-allowlist.json"
_FILE = re.compile(r"^interface/(?:translations/)?([^/]+)_(english|traditional_chinese|chinese)\.txt$")
_KEY = re.compile(r"^\$([A-Za-z_][^\r\n]*)$")
_MATCH_FIELDS = ("surface", "mod", "plugin", "formid", "record", "subrecord", "text")


def load_allowlist(path=None):
    """(entries, problems). An entry needs a reason and at least one matcher field."""
    path = Path(path) if path else ALLOWLIST
    if not path.is_file():
        return [], []
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        return [], [f"allowlist {path.name}: {type(exc).__name__}: {exc}"]
    entries, problems = [], []
    for i, entry in enumerate(data.get("entries", []) if isinstance(data, dict) else []):
        if (not isinstance(entry, dict) or not str(entry.get("reason", "")).strip()
                or not any(entry.get(f) not in (None, "") for f in _MATCH_FIELDS)):
            problems.append(f"allowlist entry {i}: needs a reason and a matcher field")
            continue
        entries.append(entry)
    return entries, problems


def _allowed(gap, entries):
    for entry in entries:
        if all(str(entry[f]).casefold() == str(gap.get(f, "")).casefold()
               for f in ("surface", "mod", "plugin", "formid", "record", "subrecord")
               if entry.get(f) not in (None, "")) and \
                (entry.get("text") in (None, "") or entry["text"] == gap.get("text")):
            return entry["reason"]
    return None


def _winning_text(sc):
    """{(origin, object_id): (plugin, [texts])} of the record-level last winner, like the scanner."""
    final = {}
    for plugin in sc.parsed:
        by_record = {}
        for item in plugin["record"]["texts"]:
            by_record.setdefault((item[0], item[1]), []).append(item)
        for key in plugin["record"]["records"]:
            final[key] = (plugin, by_record.get(key, []))
    return final


def _patch_checks(sc):
    """Texts of NPC_/LCTN records whose last real (non-fill) owner is a conflict patch."""
    final = _winning_text(sc)
    out = {"records": 0, "texts": Counter(), "by_record": {}, "english": []}
    patch_paths = {p["path"] for p in sc.parsed if tr._is_conflict_patch(p)}
    for key, owner in sc.fill_record_winners.items():
        if owner not in patch_paths or key not in final:
            continue
        plugin, texts = final[key]
        texts = [t for t in texts if t[2] in ("NPC_", "LCTN")]
        if not texts:
            continue
        out["records"] += 1
        for origin, oid, rtype, sub, n, value in texts:
            if isinstance(value, int):
                raw, _src = sc.strings.lookup(plugin["name"], value, tr.strings_kind(rtype, sub))
                if raw is None:
                    continue
            else:
                raw = value
            text = tr.decode_text(raw)
            cls = tr.classify(text)
            out["texts"][cls] += 1
            out["by_record"][rtype] = out["by_record"].get(rtype, 0) + 1
            # Kana text is Japanese, never Chinese: it fails the patch gate even when
            # classify() calls the mixed kanji and kana string CHT.
            if (cls in ("EN", "CHS") and not tr.keep_source_reason(text)) or tr.has_kana(text):
                out["english"].append({"formid": f"{origin}:{oid:06X}", "record": rtype,
                                       "subrecord": sub, "text": text, "plugin": plugin["name"]})
    out["texts"] = dict(out["texts"])
    return out


def _translation_files(sc, language):
    """G3 over every winning english translation file; returns (rows, problems, runtime_keys)."""
    rows, problems, runtime_keys = [], [], set()
    for rel in sorted(sc.winners):
        m = _FILE.match(rel)
        if not m or m.group(2) != "english":
            continue
        target_rel = rel[:-len("english.txt")] + language + ".txt"
        english_mod, english_path = sc.winners[rel]
        # The English source: the highest provider that is not our generated fill.
        source = next(((mod, path) for mod, path in reversed(sc.providers.get(rel, ()))
                       if mod != tr.FILL_MOD), (english_mod, english_path))
        row = {"file": rel, "runtime_file": target_rel, "provider": None, "problems": []}
        winner = sc.winners.get(target_rel)
        if winner is None:
            row["problems"].append("no winning counterpart for the runtime language")
        else:
            row["provider"] = winner[0]
            try:
                raw = winner[1].read_bytes()
                if not raw.startswith(b"\xff\xfe"):
                    row["problems"].append("not UTF-16 LE with a BOM")
                else:
                    raw[2:].decode("utf-16-le")  # strict: a lone surrogate or odd length fails
                keys = tr._parse_translation_txt_data(raw)
                wanted = tr.parse_translation_txt(source[1])
                missing = sorted(set(wanted) - set(keys))
                if missing:
                    row["problems"].append(
                        f"{len(missing)} English key(s) missing, e.g. {', '.join(missing[:3])}")
                row["keys"] = len(keys)
            except (OSError, ValueError) as exc:
                row["problems"].append(f"{type(exc).__name__}: {exc}")
        for p in row["problems"]:
            problems.append(f"{rel}: {p}")
        rows.append(row)
    for rel, (_mod, path) in sc.winners.items():  # every winning language file feeds the runtime
        m = _FILE.match(rel)
        if m and m.group(2) == language:
            try:
                runtime_keys.update(tr.parse_translation_txt(path))
            except (OSError, ValueError):
                pass
    return rows, problems, runtime_keys


def _raw_keys(sc, runtime_keys):
    """F5: {key: [locations]} for `$KEY` texts that no winning runtime translation file defines."""
    found = {}

    def check(text, where):
        m = _KEY.match(text.strip()) if isinstance(text, str) else None
        # The whole text is the key (keys may hold spaces: `$Item List`). Parameters are written
        # `$SKI_INFO1{$Medium}` in the config and `$SKI_INFO1{}` in the translation file.
        full = "$" + m.group(1).strip() if m else None
        cands = {full.casefold(), re.sub(r"\{.*\}", "{}", full).casefold(),
                 full.split("{")[0].casefold()} if full else set()
        key = full if full and not cands & runtime_keys else None
        if key:
            found.setdefault(key, []).append(where)

    for rel, (mod, path) in sorted(sc.winners.items()):
        if not rel.startswith("mcm/config/") or not rel.endswith(".json"):
            continue
        try:
            data = json.loads(tr._decode_data(path.read_bytes()))
        except (OSError, ValueError):
            continue
        for text in tr.mcm_display_strings(data):
            check(text, f"{rel} ({mod})")
    for key, (plugin, texts) in _winning_text(sc).items():
        for origin, oid, rtype, sub, n, value in texts:
            if isinstance(value, int):
                raw, _src = sc.strings.lookup(plugin["name"], value, tr.strings_kind(rtype, sub))
                if raw is None:
                    continue
            else:
                raw = value
            check(tr.decode_text(raw), f"{plugin['name']} {origin}:{oid:06X} {rtype}.{sub}")
    return found


def verify_final_winners(ctx, *, allowlist_path=None, scan=None, language="english",
                         sample_limit=40):
    """The final-winner gate. `scan` may be a scan_profile result taken after the last fill."""
    sc = scan if scan is not None else tr.scan_profile(ctx)
    entries, allow_problems = load_allowlist(allowlist_path)
    left, kept, allowed = [], 0, 0
    for gap in sc.gaps:
        if gap["class"] not in ("EN", "CHS"):
            continue
        if gap["surface"] == "translation_txt" and gap["text"].startswith("$"):
            continue
        if tr.keep_source_reason(gap["text"]):
            kept += 1
        elif _allowed(gap, entries) is not None:
            allowed += 1
        else:
            left.append(gap)
    # Japanese source text the fill did not replace is player-visible Japanese: scan_profile keeps
    # it out of sc.gaps (class JA), so it is gated here. Text kept as source (names, codes) and
    # allowlisted entries follow the same rules as English.
    japanese = []
    for gap in getattr(sc, "japanese_gaps", ()):
        if gap["surface"] == "translation_txt" and gap["text"].startswith("$"):
            continue
        if tr.keep_source_reason(gap["text"]) or _allowed(gap, entries) is not None:
            continue
        japanese.append(gap)
    by_mod = Counter(g["mod"] for g in left)
    by_plugin = Counter(g["plugin"] for g in left)
    by_surface = Counter(g["surface"] for g in left)
    patch = _patch_checks(sc)
    files, file_problems, runtime_keys = _translation_files(sc, language)
    raw = _raw_keys(sc, runtime_keys)
    counts = {"english_left": len(left), "japanese_left": len(japanese),
              "english_kept_source": kept, "english_allowlisted": allowed,
              "translation_files": len(files), "translation_file_problems": len(file_problems),
              "raw_keys": len(raw), "raw_key_uses": sum(len(v) for v in raw.values()),
              "conflict_patch_records": patch["records"],
              "conflict_patch_english": len(patch["english"]),
              "allowlist_problems": len(allow_problems)}
    return {
        "schema": SCHEMA, "profile": ctx.profile, "plugins_scanned": len(sc.parsed),
        "ok": not (left or japanese or file_problems or raw or patch["english"] or allow_problems),
        "counts": counts, "by_surface": dict(by_surface),
        "top_mods": by_mod.most_common(15), "top_plugins": by_plugin.most_common(15),
        "samples": [{k: g[k] for k in ("mod", "surface", "plugin", "formid", "record",
                                        "subrecord", "text", "class")} for g in left[:sample_limit]],
        "japanese_samples": [{k: g[k] for k in ("mod", "surface", "plugin", "formid", "record",
                                                "subrecord", "text", "class")}
                             for g in japanese[:sample_limit]],
        "conflict_patch": patch, "translation_problems": file_problems,
        "raw_key_samples": {k: v[:3] for k, v in sorted(raw.items())[:sample_limit]},
        "allowlist_problems": allow_problems}


def main(argv=None):
    import argparse
    import modops
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("mo2", "game-root", "ini-dir", "backup-dir", "tools-dir", "downloads", "catalog"):
        parser.add_argument(f"--{name}", default=None)
    parser.add_argument("--profile", required=True)
    parser.add_argument("--allowlist", default=None)
    parser.add_argument("--out", default=None, help="write the JSON report here")
    args = parser.parse_args(argv)
    report = verify_final_winners(modops.Context(args), allowlist_path=args.allowlist)
    text = json.dumps(report, ensure_ascii=False, indent=2, default=list) + "\n"
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8", newline="\n")
    print(json.dumps({"ok": report["ok"], **report["counts"]}, indent=1))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    raise SystemExit(main())

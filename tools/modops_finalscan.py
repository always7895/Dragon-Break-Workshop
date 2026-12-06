"""Final-winner localisation gate (E7): English, Hangul, Kana and Simplified Chinese left in the final load order,
CHT font glyphs, translation files and raw `$` keys (M3 X-12, WH-11, WH-12)."""
import json, re
from collections import Counter
from pathlib import Path
import modops_contracts_leaf as cc
from modops_size import load_order_master_digest
import modops_translate as tr
SCHEMA = "modops.finalscan.v1"
LEAK_CODES = (("korean_left", "KOREAN_LEFT"), ("japanese_left", "KANA_LEFT"), ("simplified_left", "SIMPLIFIED_LEFT"))
def script_leak_gate(counts):
    """Hangul, Kana and Simplified Chinese leaks each fail closed, in that order."""
    for key, code in LEAK_CODES:
        if counts.get(key, 0): raise RuntimeError(f"{code}: {counts[key]} winning strings leak")
def font_glyph_gate(strings, glyphs):
    """Every visible non-ASCII character must exist in the shipped CHT font (no tofu); no table fails closed."""
    if (missing := sorted({ch for s in strings for ch in cc.missing_glyphs(s, glyphs)})):
        raise RuntimeError(f"CHT_GLYPH_MISSING: {len(missing)} glyphs: {''.join(missing[:32])}")
def ess_master_lock(ess_masters, active_order):
    """The save's master list must survive, in its order, inside the new active order."""
    wanted = {m.casefold() for m in ess_masters}
    kept = [p for p in active_order if p.casefold() in wanted]
    return None if load_order_master_digest(kept) == load_order_master_digest(ess_masters) else "ESS_MASTER_DIGEST_MISMATCH"
ALLOWLIST = Path(__file__).resolve().parents[1] / "config" / "final-english-allowlist.json"
_FILE = re.compile(r"^interface/(?:translations/)?([^/]+)_(english|traditional_chinese|chinese)\.txt$")
_KEY = re.compile(r"^\$([A-Za-z_][^\r\n]*)$")
_MATCH_FIELDS = ("surface", "mod", "plugin", "formid", "record", "subrecord", "text")
def load_allowlist(path=None):
    path = Path(path) if path else ALLOWLIST
    if not path.is_file(): return [], []
    try: data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc: return [], [f"allowlist {path.name}: {type(exc).__name__}: {exc}"]
    entries, problems = [], []
    for i, entry in enumerate(data.get("entries", []) if isinstance(data, dict) else []):
        if not isinstance(entry, dict) or not str(entry.get("reason", "")).strip() or not any(entry.get(f) not in (None, "") for f in _MATCH_FIELDS):
            problems.append(f"allowlist entry {i}: needs a reason and a matcher field")
        else: entries.append(entry)
    return entries, problems
def _allowed(gap, entries):
    for e in entries:
        if (all(str(e[f]).casefold() == str(gap.get(f, "")).casefold() for f in _MATCH_FIELDS[:-1] if e.get(f) not in (None, "")) and (e.get("text") in (None, "") or e["text"] == gap.get("text"))):
            return e["reason"]
    return None
def _winning_text(sc):
    final = {}
    for plugin in sc.parsed:
        by_rec = {}
        for item in plugin["record"]["texts"]: by_rec.setdefault((item[0], item[1]), []).append(item)
        for key in plugin["record"]["records"]: final[key] = (plugin, by_rec.get(key, []))
    return final
def _patch_checks(sc):
    final, out, patch_paths = _winning_text(sc), {"records": 0, "texts": Counter(), "by_record": {}, "english": []}, {p["path"] for p in sc.parsed if tr._is_conflict_patch(p)}
    for key, owner in sc.fill_record_winners.items():
        if owner not in patch_paths or key not in final: continue
        plugin, texts = final[key]
        texts = [t for t in texts if t[2] in ("NPC_", "LCTN")]
        if not texts: continue
        out["records"] += 1
        for origin, oid, rtype, sub, _, value in texts:
            raw = sc.strings.lookup(plugin["name"], value, tr.strings_kind(rtype, sub))[0] if isinstance(value, int) else value
            if raw is None: continue
            text = tr.decode_text(raw)
            cls = tr.classify(text)
            out["texts"][cls] += 1
            out["by_record"][rtype] = out["by_record"].get(rtype, 0) + 1
            if (cls in ("EN", "CHS") and not tr.keep_source_reason(text)) or tr.has_kana(text):
                out["english"].append({"formid": f"{origin}:{oid:06X}", "record": rtype, "subrecord": sub, "text": text, "plugin": plugin["name"]})
    out["texts"] = dict(out["texts"])
    return out
def _translation_files(sc, language):
    rows, problems, runtime_keys = [], [], set()
    for rel in sorted(sc.winners):
        m = _FILE.match(rel)
        if not m or m.group(2) != "english": continue
        target_rel = rel[:-len("english.txt")] + language + ".txt"
        source = next(((mod, p) for mod, p in reversed(sc.providers.get(rel, ())) if mod != tr.FILL_MOD), sc.winners[rel])
        row, winner = {"file": rel, "runtime_file": target_rel, "provider": None, "problems": []}, sc.winners.get(target_rel)
        if winner is None: row["problems"].append("no winning counterpart for the runtime language")
        else:
            row["provider"] = winner[0]
            try:
                raw = winner[1].read_bytes()
                if not raw.startswith(b"\xff\xfe"): row["problems"].append("not UTF-16 LE with a BOM")
                else: raw[2:].decode("utf-16-le")
                keys, wanted = tr._parse_translation_txt_data(raw), tr.parse_translation_txt(source[1])
                if (missing := sorted(set(wanted) - set(keys))): row["problems"].append(f"{len(missing)} English key(s) missing, e.g. {', '.join(missing[:3])}")
                row["keys"] = len(keys)
            except (OSError, ValueError) as exc: row["problems"].append(f"{type(exc).__name__}: {exc}")
        problems.extend(f"{rel}: {p}" for p in row["problems"])
        rows.append(row)
    for rel, (_, path) in sc.winners.items():
        if (m := _FILE.match(rel)) and m.group(2) == language:
            try: runtime_keys.update(tr.parse_translation_txt(path))
            except (OSError, ValueError): pass
    return rows, problems, runtime_keys
def _winning_strings(sc):
    out = []
    for plugin, texts in _winning_text(sc).values():
        for origin, oid, rtype, sub, _, value in texts:
            raw = sc.strings.lookup(plugin["name"], value, tr.strings_kind(rtype, sub))[0] if isinstance(value, int) else value
            if raw is not None: out.append((f"{plugin['name']} {origin}:{oid:06X} {rtype}.{sub}", tr.decode_text(raw)))
    return out
def _raw_keys(sc, runtime_keys, strings):
    found = {}
    def check(text, where):
        if isinstance(text, str) and (m := _KEY.match(text.strip())):
            full = "$" + m.group(1).strip()
            if not {full.casefold(), re.sub(r"\{.*\}", "{}", full).casefold(), full.split("{")[0].casefold()} & runtime_keys: found.setdefault(full, []).append(where)
    for rel, (mod, path) in sorted(sc.winners.items()):
        if rel.startswith("mcm/config/") and rel.endswith(".json"):
            try:
                for text in tr.mcm_display_strings(json.loads(tr._decode_data(path.read_bytes()))): check(text, f"{rel} ({mod})")
            except (OSError, ValueError): pass
    for where, text in strings: check(text, where)
    return found
def verify_final_winners(ctx, *, allowlist_path=None, scan=None, language="english", sample_limit=40, simplified_only=None, glyphs=None):
    """simplified_only defaults to the OpenCC STCharacters simplified set minus TW-valid characters (tr.SIMPLIFIED_ONLY)."""
    sc = scan if scan is not None else tr.scan_profile(ctx)
    entries, allow_problems = load_allowlist(allowlist_path)
    left, kept, allowed, japanese = [], 0, 0, []
    for gap in sc.gaps:
        if gap["class"] not in ("EN", "CHS") or (gap["surface"] == "translation_txt" and gap["text"].startswith("$")): continue
        if tr.keep_source_reason(gap["text"]): kept += 1
        elif _allowed(gap, entries) is not None: allowed += 1
        else: left.append(gap)
    for gap in getattr(sc, "japanese_gaps", ()):
        if not (gap["surface"] == "translation_txt" and gap["text"].startswith("$")) and not tr.keep_source_reason(gap["text"]) and _allowed(gap, entries) is None:
            japanese.append(gap)
    patch, (files, file_problems, runtime_keys) = _patch_checks(sc), _translation_files(sc, language)
    strings = _winning_strings(sc)
    raw, texts = _raw_keys(sc, runtime_keys, strings), [t for _, t in strings]
    leak, gate_problems = cc.leak_counts(texts, tr.SIMPLIFIED_ONLY if simplified_only is None else frozenset(simplified_only)), []
    counts = {"english_left": len(left), "japanese_left": len(japanese), "korean_left": leak["korean_left"], "simplified_left": leak["simplified_left"], "english_kept_source": kept, "english_allowlisted": allowed, "translation_files": len(files), "translation_file_problems": len(file_problems), "raw_keys": len(raw), "raw_key_uses": sum(len(v) for v in raw.values()), "conflict_patch_records": patch["records"], "conflict_patch_english": len(patch["english"]), "allowlist_problems": len(allow_problems)}
    try: script_leak_gate(counts)
    except RuntimeError as exc: gate_problems.append(str(exc))
    try:
        if glyphs is not None: font_glyph_gate(texts, glyphs)  # glyph table comes from the shipped CHT font
    except RuntimeError as exc: gate_problems.append(str(exc))
    sample_fields = ("mod", "surface", "plugin", "formid", "record", "subrecord", "text", "class")
    return {"schema": SCHEMA, "profile": ctx.profile, "plugins_scanned": len(sc.parsed), "ok": not (left or japanese or file_problems or raw or patch["english"] or allow_problems or gate_problems), "counts": counts, "gate_problems": gate_problems, "by_surface": dict(Counter(g["surface"] for g in left)), "top_mods": Counter(g["mod"] for g in left).most_common(15), "top_plugins": Counter(g["plugin"] for g in left).most_common(15), "samples": [{k: g[k] for k in sample_fields} for g in left[:sample_limit]], "japanese_samples": [{k: g[k] for k in sample_fields} for g in japanese[:sample_limit]], "conflict_patch": patch, "translation_problems": file_problems, "raw_key_samples": {k: v[:3] for k, v in sorted(raw.items())[:sample_limit]}, "allowlist_problems": allow_problems}
def main(argv=None):
    import argparse
    import modops
    p = argparse.ArgumentParser(description=__doc__)
    for n in ("mo2", "game-root", "ini-dir", "backup-dir", "tools-dir", "downloads", "catalog"): p.add_argument(f"--{n}", default=None)
    for a, kw in (("--profile", {"required": True}), ("--allowlist", {"default": None}), ("--out", {"default": None})): p.add_argument(a, **kw)
    args = p.parse_args(argv)
    report = verify_final_winners(modops.Context(args), allowlist_path=args.allowlist)
    if args.out: Path(args.out).write_text(json.dumps(report, ensure_ascii=False, indent=2, default=list) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({"ok": report["ok"], **report["counts"]}, indent=1))
    return 0 if report["ok"] else 1
if __name__ == "__main__":
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    raise SystemExit(main())

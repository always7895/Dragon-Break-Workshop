"""Metadata-only Nexus public-source probe for T15 owner-local catalogue rows."""
from __future__ import annotations
import argparse, json, re
from pathlib import Path
import modops
from modops_owner_click import _normalized_title
EXCLUDED_PREFIXES = ("cht -", "zz -", "runtime output -", "easynpc output", "easynpc missing", "save system configuration")
EXCLUDED_PIECES = ("runtime recovery", "generation resource")
def search_term(name):
    low = name.casefold()
    if low.startswith(EXCLUDED_PREFIXES) or any(p in low for p in EXCLUDED_PIECES): return None
    term = re.sub(r"^V\d+\s*T\d+\s*[-:]\s*", "", name, flags=re.I)
    term = re.sub(r"[- ](?:v)?\d+(?:[.]\d+){1,4}(?:[a-z]\d*)?$", "", term, flags=re.I)
    term = re.sub(r"\s+(?:[1248]K(?:-[1248]K)?)\s*$", "", term, flags=re.I)
    return term.strip() if len(_normalized_title(term)) >= 8 else None
def shorter_term(term):
    short = re.sub(r"\s+(?:[1248]K)\b", "", re.sub(r"\s+(?:SSE|SE|AE|LE)\b", "", term, flags=re.I).strip(), flags=re.I).strip()
    return short if short != term and len(_normalized_title(short).split()) >= 2 else None
def _candidate(name, term, candidates, *, exact):
    ttokens = set(_normalized_title(term).split())
    if len(ttokens) < 2: return None
    best, modifiers = [], {"patch", "patches", "translation", "translated", "skin", "resource", "addon"}
    for item in candidates or []:
        if not isinstance(item, dict) or type(item.get("modId")) is not int: continue
        mid, title = item["modId"], item.get("name") or ""
        tokens = set(_normalized_title(title).split())
        if not tokens or ((tokens & modifiers) - ttokens) or ((ttokens & modifiers) - tokens): continue
        if exact and _normalized_title(title) != _normalized_title(term): continue
        overlap, shared = len(tokens & ttokens) / len(ttokens), len(tokens & ttokens) / len(tokens)
        if overlap >= 0.86 and shared >= 0.48: best.append((overlap * 0.7 + shared * 0.3, mid, title, item.get("version")))
    best.sort(key=lambda r: (-r[0], r[1]))
    if not best or (len(best) > 1 and best[1][0] >= best[0][0] - 0.05): return None
    score, mid, title, ver = best[0]
    return {"modid": mid, "candidate_name": title, "version": ver, "source": "nexus_graphql_public_mods_name", "evidence": {"search_term": term, "exact": exact, "score": round(score, 3)}}
def _query_batch(batch, operator):
    variables, decls, fields = {}, [], []
    for idx, (_, term) in enumerate(batch):
        k = f"f{idx}"
        decls.append(f"${k}:ModsFilter")
        variables[k] = {"gameId": [{"op": "EQUALS", "value": "1704"}], "name" if operator == "exact" else "nameStemmed": [{"op": "EQUALS" if operator == "exact" else "MATCHES", "value": term}]}
        fields.append(f"r{idx}:mods(filter:${k},count:20){{totalCount nodes{{modId name version}}}}")
    res = modops.nexus_query(f"query({','.join(decls)}){{{' '.join(fields)}}}", variables)
    if not isinstance(res, dict): raise ValueError("Nexus metadata response invalid")
    return [res.get(f"r{i}") or {} for i in range(len(batch))]
def probe(*, audit, candidates_path, evidence_path, batch_size=6, max_rows=None):
    names = modops.load_json(Path(audit))["sections"]["masters"]["absent_owner_local_entries"]
    selected, found = names[:max_rows] if max_rows else names, {}
    evidence = {"schema": "dbw.owner-local-nexus-evidence.v1", "metadata_only": True, "no_downloads": True, "requested": len(selected), "total_owner_local": len(names), "results": {n: {"query_status": "PENDING"} for n in selected}, "query_errors": []}
    for n in selected:
        if search_term(n) is None: evidence["results"][n] = {"query_status": "NO_PUBLIC_SOURCE", "reason": "owner-specific/custom or insufficient unique name"}
    def save():
        Path(candidates_path).write_text(json.dumps(found, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
        Path(evidence_path).write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    save()
    pending = [(n, t) for n in selected if (t := search_term(n))]
    for op in ("exact", "stem", "short"):
        todo = [(n, shorter_term(t) if op == "short" else t) for n, t in pending if n not in found and (op != "short" or shorter_term(t))]
        for i in range(0, len(todo), batch_size):
            batch = todo[i:i + batch_size]
            try: results = _query_batch(batch, "stem" if op == "short" else op)
            except (modops.ModopsError, ValueError, OSError) as exc:
                evidence["query_errors"].append({"mode": op, "offset": i, "error": f"public Nexus metadata unavailable: {type(exc).__name__}"})
                save()
                continue
            for (name, term), page in zip(batch, results):
                nodes = page.get("nodes") if isinstance(page, dict) and isinstance(page.get("nodes"), list) else []
                chosen = _candidate(name, term, nodes, exact=(op == "exact"))
                evidence["results"][name] = {"query_status": "NEXUS_CANDIDATE" if chosen else "NO_PUBLIC_SOURCE", "term": term, "mode": op, "matches_seen": [{"modid": r.get("modId"), "name": r.get("name"), "version": r.get("version")} for r in nodes if isinstance(r, dict)], "total_count": page.get("totalCount") if isinstance(page, dict) else None, "candidate": chosen}
                if chosen: found[name] = chosen
            save()
            print(f"[{op}] {min(i + len(batch), len(todo))}/{len(todo)} requests done, {len(found)} public candidates", flush=True)
    evidence["completed"] = sum(e["query_status"] != "PENDING" for e in evidence["results"].values())
    evidence["candidates"] = len(found)
    evidence["no_public_source"] = sum(e["query_status"] == "NO_PUBLIC_SOURCE" for e in evidence["results"].values())
    save()
    print(f"DONE owners={len(selected)} candidates={len(found)} metadata_gaps={len(selected) - len(found)} errors={len(evidence['query_errors'])}", flush=True)
if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for a, kw in (("--audit", {"required": True}), ("--candidates", {"required": True}), ("--evidence", {"required": True}), ("--batch-size", {"type": int, "default": 6}), ("--max-rows", {"type": int, "default": None})): p.add_argument(a, **kw)
    args = p.parse_args()
    if not 1 <= args.batch_size <= 8: p.error("batch size must be 1..8")
    probe(audit=args.audit, candidates_path=args.candidates, evidence_path=args.evidence, batch_size=args.batch_size, max_rows=args.max_rows)

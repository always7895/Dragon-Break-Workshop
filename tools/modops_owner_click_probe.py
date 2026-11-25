"""Metadata-only Nexus public-source probe for T15 owner-local catalogue rows.

Queries the official public Nexus GraphQL mods list. Never downloads files or
requests authenticated download links. Writes checkpoints after small batches.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys

import modops
from modops_owner_click import _normalized_title

EXCLUDED_PREFIXES = (
    "cht -", "zz -", "runtime output -", "easynpc output",
    "easynpc missing", "save system configuration",
)
EXCLUDED_PIECES = ("runtime recovery", "generation resource")


def search_term(name):
    low = name.casefold()
    if low.startswith(EXCLUDED_PREFIXES) or any(piece in low for piece in EXCLUDED_PIECES):
        return None
    term = re.sub(r"^V\d+\s*T\d+\s*[-:]\s*", "", name, flags=re.I)
    term = re.sub(r"[- ](?:v)?\d+(?:[.]\d+){1,4}(?:[a-z]\d*)?$", "", term, flags=re.I)
    term = re.sub(r"\s+(?:[1248]K(?:-[1248]K)?)\s*$", "", term, flags=re.I)
    return term.strip() if len(_normalized_title(term)) >= 8 else None


def shorter_term(term):
    # A Nexus page is often titled "Special Edition" while a local folder
    # is labelled SSE/SE. Search with that transport label removed, without
    # relaxing the strict matching of meaningful title tokens.
    short = re.sub(r"\s+(?:SSE|SE|AE|LE)\b", "", term, flags=re.I).strip()
    short = re.sub(r"\s+(?:[1248]K)\b", "", short, flags=re.I).strip()
    return short if short != term and len(_normalized_title(short).split()) >= 2 else None


def _candidate(name, term, candidates, *, exact):
    term_tokens = set(_normalized_title(term).split())
    if len(term_tokens) < 2:
        return None
    best = []
    for item in candidates or []:
        if not isinstance(item, dict) or type(item.get("modId")) is not int:
            continue
        mid = item["modId"]
        title = item.get("name") or ""
        tokens = set(_normalized_title(title).split())
        if not tokens:
            continue
        # Never replace a specific patch/skin/translation with its base mod,
        # or substitute an unrelated add-on for the requested original.
        modifiers = {"patch", "patches", "translation", "translated", "skin", "resource", "addon"}
        if (tokens & modifiers) - term_tokens:
            continue
        if (term_tokens & modifiers) - tokens:
            continue
        overlap = len(tokens & term_tokens) / len(term_tokens)
        shared = len(tokens & term_tokens) / len(tokens)
        if exact and _normalized_title(title) != _normalized_title(term):
            continue
        if overlap < 0.86 or shared < 0.48:
            continue
        score = overlap * 0.7 + shared * 0.3
        best.append((score, mid, title, item.get("version")))
    best.sort(key=lambda r: (-r[0], r[1]))
    if not best:
        return None
    if len(best) > 1 and best[1][0] >= best[0][0] - 0.05:
        return None  # ambiguous metadata; do not invent exact identity
    score, mid, title, version = best[0]
    return {"modid": mid, "candidate_name": title, "version": version,
            "source": "nexus_graphql_public_mods_name",
            "evidence": {"search_term": term, "exact": exact, "score": round(score, 3)}}


def _query_batch(batch, operator):
    variables = {}
    declarations = []
    fields = []
    for idx, (_, term) in enumerate(batch):
        key = "f" + str(idx)
        declarations.append("$" + key + ":ModsFilter")
        variables[key] = {
            "gameId": [{"op": "EQUALS", "value": "1704"}],
            "name" if operator == "exact" else "nameStemmed":
                [{"op": "EQUALS" if operator == "exact" else "MATCHES", "value": term}]
        }
        fields.append("r%d:mods(filter:$%s,count:20){totalCount nodes{modId name version}}" %
                      (idx, key))
    query = "query(" + ",".join(declarations) + "){" + " ".join(fields) + "}"
    result = modops.nexus_query(query, variables)
    if not isinstance(result, dict):
        raise ValueError("Nexus metadata response invalid")
    return [result.get("r" + str(i)) or {} for i in range(len(batch))]


def probe(*, audit, candidates_path, evidence_path, batch_size=6, max_rows=None):
    report = modops.load_json(Path(audit))
    names = report["sections"]["masters"]["absent_owner_local_entries"]
    selected = names[:max_rows] if max_rows else names
    found = {}
    evidence = {"schema": "dbw.owner-local-nexus-evidence.v1",
                "metadata_only": True, "no_downloads": True,
                "requested": len(selected), "total_owner_local": len(names),
                "results": {n: {"query_status": "PENDING"} for n in selected},
                "query_errors": []}
    for name in selected:
        if search_term(name) is None:
            evidence["results"][name] = {"query_status": "NO_PUBLIC_SOURCE",
                                         "reason": "owner-specific/custom or insufficient unique name"}
    def save():
        Path(candidates_path).write_text(
            json.dumps(found, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8", newline="\n")
        Path(evidence_path).write_text(
            json.dumps(evidence, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8", newline="\n")
    save()
    pending = [(n, search_term(n)) for n in selected if search_term(n)]
    for operator in ("exact", "stem", "short"):
        todo = [(n, shorter_term(t) if operator == "short" else t)
                for n, t in pending if n not in found and
                (operator != "short" or shorter_term(t))]
        for i in range(0, len(todo), batch_size):
            batch = todo[i:i + batch_size]
            try:
                results = _query_batch(batch, "stem" if operator == "short" else operator)
            except (modops.ModopsError, ValueError, OSError) as exc:
                msg = "public Nexus metadata unavailable: " + type(exc).__name__
                evidence["query_errors"].append({"mode": operator, "offset": i, "error": msg})
                save()
                continue
            for (name, term), page in zip(batch, results):
                nodes = page.get("nodes") if isinstance(page, dict) else None
                nodes = nodes if isinstance(nodes, list) else []
                chosen = _candidate(name, term, nodes, exact=(operator == "exact"))
                evidence["results"][name] = {
                    "query_status": "NEXUS_CANDIDATE" if chosen else "NO_PUBLIC_SOURCE",
                    "term": term, "mode": operator,
                    "matches_seen": [{"modid": r.get("modId"), "name": r.get("name"),
                                      "version": r.get("version")}
                                     for r in nodes if isinstance(r, dict)],
                    "total_count": page.get("totalCount") if isinstance(page, dict) else None,
                    "candidate": chosen,
                }
                if chosen:
                    found[name] = chosen
            save()
            print("[%s] %d/%d requests done, %d public candidates" %
                  (operator, min(i+len(batch),len(todo)), len(todo), len(found)),
                  flush=True)
    evidence["completed"] = sum(e["query_status"] != "PENDING"
                                for e in evidence["results"].values())
    evidence["candidates"] = len(found)
    evidence["no_public_source"] = sum(
        e["query_status"] == "NO_PUBLIC_SOURCE" for e in evidence["results"].values())
    save()
    print("DONE owners=%d candidates=%d metadata_gaps=%d errors=%d" %
          (len(selected), len(found), len(selected)-len(found), len(evidence["query_errors"])),
          flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--audit", required=True)
    p.add_argument("--candidates", required=True)
    p.add_argument("--evidence", required=True)
    p.add_argument("--batch-size", type=int, default=6)
    p.add_argument("--max-rows", type=int, default=None)
    args = p.parse_args()
    if args.batch_size < 1 or args.batch_size > 8:
        p.error("batch size must be 1..8")
    probe(audit=args.audit, candidates_path=args.candidates,
          evidence_path=args.evidence, batch_size=args.batch_size,
          max_rows=args.max_rows)

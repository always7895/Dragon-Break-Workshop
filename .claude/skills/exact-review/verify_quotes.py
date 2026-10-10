"""Deterministic verification of reviewer quotes.

Usage: python verify_quotes.py <review.json> <report.json> [--root <checkout>]

<review.json> holds {"lenses": [{"lens", "checks": [{"id", "verdict", "quotes": [...]}], "findings": [{..., "quotes": [...]}]}]}.
Each quote is {file, line, text}. A quote holds when `text.strip()` (at least 20 characters) is a substring of one line within
+-3 lines of `line` in `file` (resolved against the checkout root unless absolute). Results: OK, TOO_SHORT, NO_FILE, WRONG_LINE (text
found elsewhere in the file) and NOT_FOUND. A lens with any NOT_FOUND or NO_FILE quote is DISCARDED; any other failure makes it WARN. A
PASS check with no quote is listed in pass_without_quote (treat it as UNVERIFIED). Writes <report.json> (must not exist) and prints a summary."""
import json
import os
import sys

args = sys.argv[1:]
root = os.getcwd()
if "--root" in args:
    i = args.index("--root")
    root = args[i + 1]
    del args[i:i + 2]
src, out = args
doc = json.load(open(src, encoding="utf-8"))
cache = {}


def lines_of(path):
    p = path if os.path.isabs(path) else os.path.join(root, path)
    p = os.path.normpath(p)
    if p not in cache:
        try:
            cache[p] = open(p, encoding="utf-8-sig", errors="replace").read().split("\n")
        except OSError:
            cache[p] = None
    return cache[p]


def check(q):
    text = (q.get("text") or "").strip()
    if len(text) < 20:
        return "TOO_SHORT"
    lines = lines_of(q.get("file") or "")
    if lines is None:
        return "NO_FILE"
    n = int(q.get("line") or 0)
    for k in range(max(1, n - 3), min(len(lines), n + 3) + 1):
        if text in lines[k - 1]:
            return "OK"
    if any(text in ln for ln in lines):
        return "WRONG_LINE"
    return "NOT_FOUND"


report = {"lenses": []}
for lens in doc.get("lenses", []):
    bad, total, unverified_pass = [], 0, []
    for kind in ("checks", "findings"):
        for item in lens.get(kind, []):
            quotes = item.get("quotes") or []
            if kind == "checks" and item.get("verdict") == "PASS" and not quotes:
                unverified_pass.append(item.get("id"))
            for q in quotes:
                total += 1
                r = check(q)
                if r != "OK":
                    bad.append({"kind": kind, "item": item.get("id") or item.get("title"), "result": r, "quote": q})
    status = "DISCARDED" if any(b["result"] in ("NOT_FOUND", "NO_FILE") for b in bad) else ("WARN" if bad else "OK")
    report["lenses"].append({"lens": lens.get("lens"), "quotes": total, "failed": bad, "status": status,
                             "pass_without_quote": unverified_pass,
                             "findings": len(lens.get("findings", [])), "checks": len(lens.get("checks", []))})
with open(out, "x", encoding="utf-8", newline="\n") as f:
    json.dump(report, f, indent=1)
    f.write("\n")
for r in report["lenses"]:
    print(f"{r['lens']}: {r['status']} quotes={r['quotes']} failed={len(r['failed'])} "
          f"({', '.join(sorted(set(b['result'] for b in r['failed']))) or '-'}) checks={r['checks']} findings={r['findings']} "
          f"pass_without_quote={len(r['pass_without_quote'])}")

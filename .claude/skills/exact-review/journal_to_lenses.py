"""Collect the lens results of one workflow run from its journal.jsonl into {"lenses": [...]} (create-only), then print a
per-lens summary of non-PASS checks and findings by severity.

Usage: python journal_to_lenses.py <journal.jsonl> <out.json>"""
import json
import sys

journal, out = sys.argv[1], sys.argv[2]
lenses = []
for line in open(journal, encoding="utf-8"):
    d = json.loads(line)
    if d.get("type") != "result":
        continue
    v = d.get("value") or d.get("result")
    if isinstance(v, str):
        try:
            v = json.loads(v)
        except ValueError:
            continue
    if isinstance(v, dict) and "checks" in v:
        lenses.append(v)
with open(out, "x", encoding="utf-8", newline="\n") as f:
    f.write(json.dumps({"lenses": lenses}, indent=1, ensure_ascii=False) + "\n")
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
for i, lens in enumerate(lenses):
    bad = [(c["id"], c["verdict"]) for c in lens["checks"] if c["verdict"] != "PASS"]
    sev = {}
    for f in lens["findings"]:
        sev[f["severity"]] = sev.get(f["severity"], 0) + 1
    print(f"L{i} {lens.get('lens', '')[:40]}: checks={len(lens['checks'])} not_pass={bad} findings={sev}")
    for j, f in enumerate(lens["findings"]):
        print(f"   [L{i}F{j} {f['severity']}] {f['title'][:180]} -- {f['file'].split('/')[-1]}:{f['line']}")

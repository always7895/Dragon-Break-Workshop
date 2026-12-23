import os, sys
from pathlib import Path
sw, pf, seen, vals, tgts = {"-sse", "-checkforerrors", "-dontcache", "-nobuildrefs"}, {"-d:", "-i:", "-p:", "-r:", "-t:"}, set(), {}, []
for a in sys.argv[1:]:
    low = a.lower()
    if low in sw:
        if low in seen: sys.exit(90)
        seen.add(low)
    elif low[:3] in pf:
        if low[:3] in vals or not a[3:]: sys.exit(90)
        vals[low[:3]] = Path(a[3:])
    elif a.startswith("-"): sys.exit(91)
    else:
        if any(c in a for c in "/\\:") or a.startswith(".") or Path(a).suffix.lower() not in (".esm", ".esp", ".esl"): sys.exit(92)
        tgts.append(a)
if seen != sw or set(vals) != pf or len(tgts) != 1: sys.exit(93)
t, (log, sel, tmp) = tgts[0], (vals[k] for k in ("-r:", "-p:", "-t:"))
if not all(p.is_absolute() for p in vals.values()) or not vals["-d:"].is_dir() or not vals["-i:"].is_file() or not tmp.is_dir() or sel.parent != log.parent or tmp.parent != log.parent or log.exists(): sys.exit(94)
if sel.read_text(encoding="utf-8-sig").splitlines() != ["*" + t]: sys.exit(95)
if not (sel.parent / "loadorder.txt").is_file(): sys.exit(96)
m = os.environ.get("FAKE_XEDIT_MODE", "clean")
if m == "missing-log": print("Start: Checking for Errors") or sys.exit(0)
chk = "Skyrim.esm" if m in ("wrong-target", "master-detail") else t
st = f"[00:01] Start: Checking for Errors\n[00:01] Checking for Errors in [02] {chk}\n"
det = "[00:01] BrokenReference [REFR:02000123]\n[00:01]     NAME - Base -> [03001234] <Error: Could not be resolved>\n[00:01]     XESP - Enable Parent -> [03005678] <Error: Could not be resolved>\n"
bad = m in ("invalid-link", "master-detail")
sm = f"[00:02] Done: Checking for Errors, Processed Records: 17, Errors found: {1 if bad else 0}, Elapsed Time: 00:01\n"
ft = "[00:02] --= All Done =--\n[00:02] None of your active modules required changes.\n"
txt = st if m in ("missing-marker", "nonzero-no-marker") else st + sm if m == "missing-footer" else st + (det if bad else "") + sm + ft
if m == "loader-error": txt += "[00:03] --= Error =--\n"
elif m == "partial": txt = txt.rstrip("\n")
elif m == "repeated": txt += txt
elif m == "conflicting": txt += st + sm.replace("Records: 17", "Records: 18") + ft
elif m == "multiple-targets": txt = st + "[00:01] Checking for Errors in [00] Skyrim.esm\n" + sm + ft
log.write_text(txt, encoding="utf-8")
if m == "stale": os.utime(log, ns=(1000000000, 1000000000))
if m == "changed-input": Path(os.environ["FAKE_XEDIT_TARGET"]).write_bytes(b"changed during check")
if m == "changed-exe": Path(__file__).write_bytes(b"changed executable")
if m == "deleted-input": Path(os.environ["FAKE_XEDIT_TARGET"]).unlink()
if m == "deleted-exe": Path(__file__).unlink()
sys.exit(7 if m in ("nonzero", "nonzero-no-marker") else 1 if bad else 0)

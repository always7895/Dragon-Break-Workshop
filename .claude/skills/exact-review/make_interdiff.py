"""Rebuild the reviewed bytes (base + reviewed patch) in a scratch folder and write the interdiff reviewed -> current working tree
for the given paths, run from the checkout root. Usage: make_interdiff.py <base sha> <reviewed.patch> <paths.txt> <out.patch> <scratch-dir>
(<paths.txt>: one repository path per line; <scratch-dir> and <out.patch> must not exist)."""
import hashlib
import shutil
import subprocess
import sys
from pathlib import Path

BASE = sys.argv[1]
patch, paths_file, out, scratch = (Path(a) for a in sys.argv[2:6])
paths = [p.strip() for p in paths_file.read_text(encoding="utf-8").splitlines() if p.strip()]
if scratch.exists():
    sys.exit("scratch exists; refusing")
scratch.mkdir(parents=True)
subprocess.run(["git", "init", "-q", str(scratch)], check=True)
for p in paths:
    blob = subprocess.run(["git", "cat-file", "-e", f"{BASE}:{p}"], capture_output=True)
    if blob.returncode == 0:
        data = subprocess.run(["git", "show", f"{BASE}:{p}"], capture_output=True, check=True).stdout
        (scratch / p).parent.mkdir(parents=True, exist_ok=True)
        (scratch / p).write_bytes(data)
subprocess.run(["git", "-C", str(scratch), "apply", "--whitespace=nowarn", str(patch.resolve())], check=True)
subprocess.run(["git", "-C", str(scratch), "add", "-A"], check=True)
subprocess.run(["git", "-C", str(scratch), "-c", "user.name=x", "-c", "user.email=x@local.invalid", "commit", "-q", "-m", "reviewed"], check=True)
for p in paths:
    dst = scratch / p
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(p, dst)
subprocess.run(["git", "-C", str(scratch), "add", "-A"], check=True)
diff = subprocess.run(["git", "-C", str(scratch), "diff", "--cached", "--binary", "HEAD"], capture_output=True, check=True).stdout
with open(out, "xb") as f:  # create-only: an earlier round's interdiff may already be quoted by a review
    f.write(diff)
print(out, len(diff), hashlib.sha256(diff).hexdigest())

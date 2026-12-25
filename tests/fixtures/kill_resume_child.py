import argparse, json, os, shutil, sys
from pathlib import Path
from unittest import mock
spec = json.loads(sys.argv[1])
sys.path.insert(0, spec["tools"])
import modops, modops_gui_run
ctx = modops.Context(argparse.Namespace(**spec["args"]))
ctx.rules, ctx.verified_nexus_md5 = {}, spec.get("md5", {})
real_replace, real_extract, real_copytree, kill, current, copied = os.replace, modops.extract, shutil.copytree, spec["kill"], [None], []
def replace(src, dst):
    if (kill == "install-publish" and current[0] == spec.get("victim") and Path(src).name == "staged") or (kill == "output-publish" and Path(src).name.endswith(".modops-new")): os._exit(9)
    real_replace(src, dst)
def extract(*a, **k):
    real_extract(*a, **k)
    if kill == "install-extract" and current[0] == spec.get("victim"): os._exit(9)
copy_one = lambda s, d: os._exit(9) if copied else (copied.append(s), shutil.copy2(s, d))[-1]
generator = lambda ctx_, exe, argv, label, **k: ((out := Path(spec["partial"])).mkdir(parents=True, exist_ok=True), (out / "half.esp").write_bytes(b"partial"), os._exit(9))
with mock.patch.object(modops.os, "replace", replace), mock.patch.object(modops, "extract", extract):
    if kill.startswith("install"):
        for row in spec["entries"]:
            current[0] = row["name"]
            modops.install_one(ctx, row, Path(row["_archive"]), replace=(ctx.mo2 / "mods" / row["name"]).is_dir())
    elif kill.startswith("output"):
        with (mock.patch.object(modops_gui_run.shutil, "copytree", lambda s, d, *a, **k: real_copytree(s, d, copy_function=copy_one)) if kill == "output-copy" else mock.patch.dict({})): modops_gui_run.install_output(ctx, lambda *a, **k: None, lambda *a, **k: None, Path(spec["produced"]), spec["mod"], schema="test.v1", fingerprint="new")
    else:
        ctx.pandora = Path(spec["exe"])
        with mock.patch.object(modops, "find_pgpatcher", return_value=Path(spec["exe"])), mock.patch.object(modops, "run_mo2_generator", generator): modops.generate(ctx, spec["entries"])
os._exit(0)
"""Installs the pinned xEdit that cleans plugins."""
import contextlib, os, shutil
from pathlib import Path
import modops
from modops_shared import (
    inherited_temp_dir, mkdirs, extl, cfeq, cfk, lne,
)
from modops_tool_engine import manifest
PIN = manifest("xedit_check")["release"]
def ensure_xedit(ctx):
    tools = Path(ctx.tools).resolve()
    exe = modops.safe_target(tools, PIN["path"])
    if not exe.resolve().is_relative_to(tools): raise modops.ModopsError("xEdit installation escapes tools directory")
    archive = tools / "downloads" / modops.archive_name(PIN["asset"])
    if archive.exists(): modops.check_hash(archive, PIN["sha256"])
    if exe.exists(): modops.check_hash(exe, PIN["exe_sha256"])
    else:
        mkdirs(tools)
        modops.download_verified(PIN["url"], archive, PIN["sha256"])
        modops.check_hash(archive, PIN["sha256"])
        with contextlib.ExitStack() as stages:
            staging = stages.enter_context(inherited_temp_dir(tools, ".xedit-stage-"))
            modops.extract(archive, staging, None if extl(archive) == ".zip" else modops.ensure_7zip(ctx))
            cands = [p for p in staging.rglob("*") if p.is_file() and cfeq(p.name, cfk(PIN, "archive_executable"))]
            if lne(cands, 1): raise modops.ModopsError("xEdit archive must contain exactly one pinned executable")
            _c0 = cands[0]
            modops.check_hash(_c0, PIN["exe_sha256"])
            published = staging / exe.name
            if _c0 != published: os.replace(_c0, published)
            mkdirs(exe.parent)
            for item in staging.iterdir():
                if item != published:
                    dest = exe.parent / item.name
                    shutil.copytree(item, dest, dirs_exist_ok=True) if item.is_dir() else shutil.copy2(item, dest)
            os.replace(published, exe)
    modops.check_hash(exe, PIN["exe_sha256"])
    return exe

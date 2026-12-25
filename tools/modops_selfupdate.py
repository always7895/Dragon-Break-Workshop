"""The program renews itself while nothing runs, and Windows Defender sees every program file before it is installed."""
import os, re, shutil, subprocess, sys, tempfile, time
from pathlib import Path
from modops_shared import read_json_or, run_hidden, say
VERSION, REPO, ROOT = "2.0.0", "always7895/Dragon-Break-Workshop", Path(__file__).resolve().parents[1]
PARTS = ("go.cmd", "uninstall.cmd", "README.md", "LICENSE", "LICENSE-THIRD-PARTY.md", "tools", "config", "docs", "DragonBreak.exe")
SCANNER = Path(os.environ.get("ProgramFiles") or r"C:\Program Files") / "Windows Defender" / "MpCmdRun.exe"
class Refused(OSError): pass  # this version is broken here: not tried again
def defender_hit(folder, label, *, run=run_hidden):
    """One sentence when Windows Defender finds a threat in a DLL or EXE below folder, else None."""
    files = [p for p in Path(folder).rglob("*") if p.suffix.lower() in (".dll", ".exe") and p.is_file()]
    if not files or not SCANNER.is_file() or run is run_hidden and "unittest" in sys.modules: return None
    with tempfile.TemporaryDirectory(prefix="modops-scan-", ignore_cleanup_errors=True) as temp:  # one call per archive, without its textures
        copies = [Path(temp) / f"{i}-{p.name}" for i, p in enumerate(files)]
        try:
            for pair in zip(files, copies): shutil.copyfile(*pair)
        except OSError as exc:
            if getattr(exc, "winerror", None) not in (225, 226): raise  # the live protection already found a virus
        # DisableRemediation only reports, and also looks into folders the owner excluded
        try: out = run([str(SCANNER), "-Scan", "-ScanType", "3", "-File", temp, "-DisableRemediation"], text=False, timeout=600).stdout
        except (OSError, subprocess.TimeoutExpired): out = b""
        bad = {p.name for p, copy in zip(files, copies) if not copy.is_file()}  # the live protection took it away
    if re.search(rb"LIST OF DETECTED THREATS|found [1-9]\d* threat", out):
        bad |= {files[int(i)].name for i in re.findall(rb"[\\/](\d+)-", out) if int(i) < len(files)} or {"?"}
    if not bad and b"found no threats" not in out: print(f"[defender] not checked, Windows Defender is off or busy: {label}")
    if not bad: return None
    for path in files: path.unlink(missing_ok=True)  # a tool folder without its program counts as not installed
    return say("go", "threat", label, ", ".join(sorted(bad)))
def newest():
    """(tag, asset) of a newer public release, or None: offline, private and up to date look the same."""
    import modops
    try:
        tag = str(modops.request_json(f"{modops.GITHUB_API}/repos/{REPO}/releases/latest").get("tag_name"))
        if not re.fullmatch(r"v\d+\.\d+\.\d+", tag) or [*map(int, tag[1:].split("."))] <= [*map(int, VERSION.split("."))]: return None
        return tag, modops.github_asset(REPO, tag, f"DragonBreak-Workshop-{tag}.zip")
    except (modops.ModopsError, OSError): return None
SYSTEM = {"ntfs_last_access", "ntfs_8dot3", "mpo"}
def undo_windows(root=ROOT, system=False):
    """Before removal: Windows gets its own settings back, newest change first, so the oldest state wins. Prints what stays; 22: no permission.
    The user's settings are restored here, those of the PC (system) in one elevated copy, which may run under an administrator's account."""
    import modops_elevate as el, modops_hardware as hw
    mo2, note, left, steps = (read_json_or(root / "config" / "local-settings.json") or {}).get("mo2_root") or root / "MO2", root / "undo-left.txt", [], []
    runs = sorted((p for p in root.glob(".bootstrap/elevate/*/rollback.json") if p.stat().st_size), key=lambda p: p.stat().st_mtime, reverse=True)
    for snap in (tuned := sorted(Path(mo2).glob("profiles/*/os-optimize-backup-*.json"), key=lambda p: p.name, reverse=True)):
        try: steps += hw._revert_plan(snap, hw._run)
        except (OSError, ValueError): left.append(snap.name)
    def undone(step):
        if hw._os_step(step, hw._run, hw._reg_write, revert=True)["status"] == "RESTORED": return True
        code, plans = hw._out(hw._run, ["powercfg", "/list"]) if step["name"] == "power_plan" else (1, "")
        return code == 0 and hw.MODOPS_ULTIMATE not in plans.lower()  # already gone
    left += [step["name"] for step in steps if (step["name"] in SYSTEM) == system and not undone(step)]
    for run in runs if system else ():
        el._LATCH.clear()  # this copy is elevated: no second prompt
        failed, names = el.launch_elevated(el.PS1, run.with_name("task.json"), el._sha256(run), rollback=True), run.with_name("left.txt")
        if failed: left += names.read_text("utf-8").split() if names.is_file() else ["windows"]
        else: run.replace(run.with_suffix(".undone"))
    if system: return note.write_text("\n".join(left), "utf-8") * 0
    if runs or any(step["name"] in SYSTEM for step in steps):
        code = el._shell_execute(sys.executable, subprocess.list2cmdline(["-B", str(Path(__file__).resolve()), "--undo-windows", "system"]))
        if code == 22: return 22
        left += note.read_text("utf-8").splitlines() if code == 0 and note.is_file() else ["windows"]
        note.unlink(missing_ok=True)
    for snap in tuned if not left else (): snap.replace(snap.with_suffix(".undone"))  # a later removal must not bring these values back
    return print("\n".join(dict.fromkeys(left))) or int(bool(left))
def undo(done, mark):
    mark.touch()
    for src, dst in reversed(done): os.replace(src, dst)
    mark.unlink()
def swap(root, new, old):
    """The exe goes last, and a mark lies there meanwhile: after a power cut the next start or a fresh download (Home.Repair) puts the old version back."""
    done, mark = [], old.with_name("swapping")
    mark.touch()
    try:
        for src, dst in ((a / name, b / name) for name in PARTS for a, b in ((root, old), (new, root))):
            if src.exists(): os.replace(src, dst) or done.append((dst, src))
    except OSError:  # a locked folder: all as before, tomorrow again
        undo(done, mark)
        raise
    return mark.unlink() or done
def launchers():
    from modops_stability import _toolhelp_processes
    return {pid for pid, (_, exe) in _toolhelp_processes(strict=True).items() if exe.casefold() == "dragonbreak.exe"}
def comes_up(before, *, wait=240, steady=20, clock=time.monotonic, sleep=time.sleep):
    """The open launcher sees its new exe and restarts itself; the new process has to stay."""
    first, end = {}, clock() + wait
    while clock() < end:
        first = {pid: first.get(pid, clock()) for pid in launchers() - before}
        if any(clock() - at >= steady for at in first.values()): return True
        sleep(2)
    return False
def starts(new):
    if not re.fullmatch(r"[0-9a-f]{40}", run_hidden([str(new / "DragonBreak.exe"), "--version"], timeout=60).stdout.strip()): return False
    # -c, because the embedded Python looks for modules in the installed tools folder and not beside the script
    trial = "import runpy, sys; sys.path.insert(0, sys.argv[1]); script = sys.argv[1] + '/modops.py'; sys.argv = [script, '--help']; runpy.run_path(script, run_name='__main__')"
    return not run_hidden([sys.executable, "-B", "-c", trial, str(new / "tools")], timeout=600).returncode
def main(root=ROOT, source=None):
    """source: an unpacked release instead of the newest one from GitHub."""
    import modops
    from modops_hostlock import HostLockError, held, skyrim_live
    new, old, refused = ((work := root / ".update") / n for n in ("new", "old", "refused"))
    if any((root / n).exists() for n in (".git", ".update/swapping")) or not (root / "DragonBreak.exe").is_file(): return 0  # renewed with git; repaired at the next start
    tag, asset = (str(source), None) if source else newest() or (None, None)
    if not tag or not source and refused.is_file() and refused.read_text("utf-8") == tag: return 0
    try:
        for folder in (new, old): shutil.rmtree(folder, ignore_errors=True) or folder.mkdir(parents=True, exist_ok=True)
        if source: shutil.copytree(source, new, dirs_exist_ok=True, ignore=shutil.ignore_patterns("local-settings.json*", ".*"))
        else:
            modops.extract(archive := modops.download_verified(asset["url"], work / asset["name"], asset["sha256"]), new)
            archive.unlink()
        if not starts(new): raise Refused("the new version does not start")
        with held("self update", timeout=0):  # until the new one runs: no installation begins on a version that may go back
            if skyrim_live(): return 0
            if (own := root / "config" / "local-settings.json").is_file(): shutil.copy2(own, new / "config" / own.name)  # the one personal file in here
            before, done = launchers(), swap(root, new, old)
            if before and not comes_up(before):
                undo(done, work / "swapping")
                if not launchers(): subprocess.Popen([str(root / "DragonBreak.exe"), "--service"], cwd=root, creationflags=subprocess.CREATE_NO_WINDOW)
                raise Refused("the new version did not come up; the old one is back")
    except HostLockError: return 0  # busy: the next check tries again
    except (OSError, subprocess.SubprocessError, modops.ModopsError) as exc:
        if isinstance(exc, Refused): refused.write_text(tag, "utf-8")
        return print(f"[selfupdate] {exc}") or 1
    return print(f"[selfupdate] {tag} is in place") or 0
if __name__ == "__main__": raise SystemExit(undo_windows(system="system" in sys.argv) if "--undo-windows" in sys.argv else main(source=(sys.argv[1:] or [None])[0]))

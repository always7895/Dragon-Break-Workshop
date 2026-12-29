import json, os, re, shutil, subprocess, sys, tempfile, time
from pathlib import Path
from modops_shared import (
    REPO_ROOT, ap, cfeq, env, extl, fmtime, fsz, ga, hash_file, is_dict, is_int, is_list, load_consts, mkdirs, nfm,
    nisf, read_json_or, run_hidden, say, scf, unlink_ok, veq, vin,
)
load_consts(globals(), "selfupdate_c")
VERSION, REPO, ROOT = "2.0.0", "always7895/Dragon-Break-Workshop", REPO_ROOT
PARTS = _QT100
SCANNER = Path(env("ProgramFiles") or r"C:\Program Files", 'Windows Defender/MpCmdRun.exe')
class Refused(OSError): pass  # this version is broken here: not tried again
DEFENDER_GUID = "{d68ddc3a-831f-4fae-9e44-da132c1acf46}"
_AV_THREAT_WINERRORS = (225, 226, 5)
def query_defender_status(*, run=run_hidden):
    cmd = ("$svc=(Get-Service WinDefend -ErrorAction SilentlyContinue).Status; "
           "$st=Get-CimInstance -Namespace root/Microsoft/Windows/Defender -ClassName MSFT_MpComputerStatus -ErrorAction SilentlyContinue; "
           "@{service=[string]$svc;mode=[string]$st.AMRunningMode;enabled=[bool]$st.AntivirusEnabled} | ConvertTo-Json -Compress")
    try:
        r = run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", cmd], timeout=30)
        if r.returncode != 0 or not (r.stdout or "").strip(): return None
        doc = json.loads(r.stdout)
        if not is_dict(doc): return None
        mode = str(doc.get("mode") or "")
        running = cfeq(str(doc.get("service") or ""), "running")
        active = bool(running and (cfeq(mode, "normal") or (not mode and doc.get("enabled"))))
        return {"active": active, "mode": mode or ("Running" if running else "Stopped"), "service_running": running}
    except (OSError, ValueError, subprocess.SubprocessError): return None
def query_securitycenter2_av(*, run=run_hidden):
    cmd = ("@(Get-CimInstance -Namespace root/SecurityCenter2 -ClassName AntiVirusProduct -ErrorAction SilentlyContinue | "
           "Select-Object displayName,instanceGuid,productState) | ConvertTo-Json -Compress")
    try:
        r = run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", cmd], timeout=30)
        if r.returncode != 0 or not (r.stdout or "").strip(): return []
        data = json.loads(r.stdout)
        return [data] if is_dict(data) else (data if is_list(data) else [])
    except (OSError, ValueError, subprocess.SubprocessError): return []
def has_healthy_third_party_av(products):
    for p in (products or ()):
        if not is_dict(p): continue
        guid = scf(str(p.get("instanceGuid") or ""))
        if guid == DEFENDER_GUID: continue
        state = p.get("productState")
        if is_int(state) and (state & 0x1000) != 0 and (state & 0x00F0) == 0:
            return str(p.get("displayName") or guid or "ThirdPartyAV")
    return None
def _motw_sync_read(path, expected_sha):
    try:
        got = hash_file(path)
    except OSError as exc:
        if ga(exc, "winerror") in _AV_THREAT_WINERRORS: return "AV_THREAT_DETECTED"
        return "AV_THREAT_OR_SCAN_FAILURE"
    return "OK" if (not expected_sha or got == expected_sha.lower()) else "AV_THREAT_DETECTED"
def verify_payload_av(path, *, expected_sha256=None, run=run_hidden, scanner=None, status_fn=None, av_products_fn=None, signed_fn=None):
    p = Path(path)
    try:
        sha = expected_sha256.lower() if expected_sha256 else hash_file(p)
        if expected_sha256 and hash_file(p) != sha: return {"status": "FAIL", "code": "AV_THREAT_DETECTED"}
    except OSError as exc:
        return {"status": "FAIL", "code": "AV_THREAT_DETECTED" if ga(exc, "winerror") in _AV_THREAT_WINERRORS else "AV_THREAT_OR_SCAN_FAILURE"}
    exe = Path(scanner) if scanner else SCANNER
    rc = None
    if exe.is_file():
        try: rc = run([str(exe), "-Scan", "-ScanType", "3", "-File", str(p), "-DisableRemediation"], text=False, timeout=600).returncode
        except (OSError, subprocess.SubprocessError): rc = -1
    if nisf(p): return {"status": "FAIL", "code": "AV_THREAT_DETECTED"}
    if rc == 0:
        ok = _motw_sync_read(p, sha) == "OK"
        return {"status": "PASS", "code": "CLEAN", "engine": "defender"} if ok else {"status": "FAIL", "code": "AV_THREAT_DETECTED"}
    if rc == 2: return {"status": "FAIL", "code": "AV_THREAT_DETECTED"}
    st = (status_fn or query_defender_status)()
    if not is_dict(st) or st.get("active") is not False or cfeq(str(st.get("mode") or ""), "normal"):
        return {"status": "FAIL", "code": "AV_THREAT_OR_SCAN_FAILURE"}
    av = has_healthy_third_party_av((av_products_fn or query_securitycenter2_av)())
    if not av: return {"status": "FAIL", "code": "AV_THREAT_OR_SCAN_FAILURE"}
    if signed_fn is not None and not signed_fn(p): return {"status": "FAIL", "code": "AV_THREAT_OR_SCAN_FAILURE"}
    read_rc = _motw_sync_read(p, sha)
    return {"status": "PASS", "code": "CLEAN_THIRD_PARTY_AV", "engine": av} if read_rc == "OK" else {"status": "FAIL", "code": read_rc}
def defender_hit(folder, label, *, run=run_hidden, status_fn=None, av_products_fn=None, signed_fn=None):
    files = [p for p in Path(folder).rglob("*") if extl(p) in _QT101 and p.is_file()]
    if not files or nisf(SCANNER) or run is run_hidden and "unittest" in sys.modules: return
    bad = set()
    with tempfile.TemporaryDirectory(prefix="modops-scan-", ignore_cleanup_errors=True) as temp:
        copies, shas = [Path(temp, f"{i}-{p.name}") for i, p in enumerate(files)], {}
        try:
            for src, dst in zip(files, copies):
                shutil.copyfile(src, dst)
                shas[dst] = hash_file(dst)
        except OSError as exc:
            if ga(exc, "winerror") not in _QT102: raise
            bad |= {p.name for p, c in zip(files, copies) if nisf(c)} or {files[0].name}
        rc = None
        if not bad:
            try: rc = run([str(SCANNER), "-Scan", "-ScanType", "3", "-File", temp, "-DisableRemediation"], text=False, timeout=600).returncode
            except (OSError, subprocess.TimeoutExpired): rc = -1
        for p, c in zip(files, copies):
            if nisf(c) or (c in shas and _motw_sync_read(c, shas[c]) != "OK"): bad.add(p.name)
    if rc == 0 and not bad: return
    if rc == 2: bad |= {p.name for p in files}
    elif not bad:
        st = (status_fn or query_defender_status)()
        av = has_healthy_third_party_av((av_products_fn or query_securitycenter2_av)()) if is_dict(st) and st.get("active") is False else None
        if av and (signed_fn is None or all(signed_fn(p) for p in files)) and all(_motw_sync_read(p, None) == "OK" for p in files):
            print(f"[defender] passive ({st.get('mode')}); verified via {av}: {label}")
            return
        bad.add("AV_THREAT_OR_SCAN_FAILURE")
    for path in files: unlink_ok(path)
    return say("go", "threat", label, ", ".join(sorted(bad)))
def newest():
    import modops
    try:
        tag = str(modops.request_json(f"{modops.GITHUB_API}/repos/{REPO}/releases/latest").get("tag_name"))
        if nfm(_QR103, tag) or [*map(int, tag[1:].split("."))] <= [*map(int, VERSION.split("."))]: return None
        return tag, modops.github_asset(REPO, tag, f"DragonBreak-Workshop-{tag}.zip")
    except (modops.ModopsError, OSError): return
SYSTEM = {"ntfs_last_access", "ntfs_8dot3", "mpo"}
def undo_windows(root=ROOT, system=False):
    import modops_elevate as el, modops_hardware as hw
    mo2, note, left, steps = (read_json_or(root / 'config/local-settings.json') or {}).get("mo2_root") or root / "MO2", root / "undo-left.txt", [], []
    runs = sorted((p for p in root.glob(".bootstrap/elevate/*/rollback.json") if fsz(p)), key=lambda p: fmtime(p), reverse=True)
    for snap in (tuned := sorted(Path(mo2).glob("profiles/*/os-optimize-backup-*.json"), key=lambda p: p.name, reverse=True)):
        try: steps += hw._revert_plan(snap, hw._run)
        except (OSError, ValueError): left.append(snap.name)
    def undone(step):
        if veq(hw._os_step(step, hw._run, hw._reg_write, revert=True), "status", "RESTORED"): return True
        code, plans = hw._out(hw._run, ["powercfg", "/list"]) if veq(step, "name", "power_plan") else _QT104
        return code == 0 and hw.MODOPS_ULTIMATE not in plans.lower()  # already gone
    left += [step["name"] for step in steps if (vin(step, "name", SYSTEM)) == system and not undone(step)]
    for run in runs if system else ():
        el._LATCH.clear()  # this copy is elevated: no second prompt
        failed = el.launch_elevated(el.PS1, run.with_name("task.json"), el._sha256(run), rollback=True)
        names = run.with_name("left.txt")
        if failed: left += names.read_text("utf-8").split() if names.is_file() else ["windows"]
        else: run.replace(run.with_suffix(".undone"))
    if system: return note.write_text("\n".join(left), "utf-8") * 0
    if runs or any(vin(step, "name", SYSTEM) for step in steps):
        code = el._shell_execute(sys.executable, subprocess.list2cmdline(["-B", str(Path(__file__).resolve()), "--undo-windows", "system"]))
        if code == 22: return 22
        left += note.read_text("utf-8").splitlines() if code == 0 and note.is_file() else ["windows"]
        unlink_ok(note)
    for snap in tuned if not left else (): snap.replace(snap.with_suffix(".undone"))  # a later removal must not bring these values back
    return print("\n".join(dict.fromkeys(left))) or int(bool(left))
def undo(done, mark):
    mark.touch()
    for src, dst in reversed(done): os.replace(src, dst)
    mark.unlink()
def swap(root, new, old):
    done = []
    mark = old.with_name("swapping")
    mark.touch()
    try:
        for src, dst in ((a / name, b / name) for name in PARTS for a, b in ((root, old), (new, root))):
            if src.exists(): os.replace(src, dst) or ap(done, dst, src)
    except OSError:  # a locked folder: all as before, tomorrow again
        undo(done, mark)
        raise
    return mark.unlink() or done
def launchers():
    from modops_stability import _toolhelp_processes
    return {pid for pid, (_, exe) in _toolhelp_processes(strict=True).items() if cfeq(exe, "dragonbreak.exe")}
def comes_up(before, *, wait=240, steady=20, clock=time.monotonic, sleep=time.sleep):
    first = {}
    end = clock() + wait
    while clock() < end:
        first = {pid: first.get(pid, clock()) for pid in launchers() - before}
        if any(clock() - at >= steady for at in first.values()): return True
        sleep(2)
    return False
def starts(new):
    if nfm(_QR105, run_hidden([str(new / "DragonBreak.exe"), "--version"], timeout=60).stdout.strip()): return False
    # -c, because the embedded Python looks for modules in the installed tools folder and not beside the script
    trial = "import runpy, sys; sys.path.insert(0, sys.argv[1]); script = sys.argv[1] + '/modops.py'; sys.argv = [script, '--help']; runpy.run_path(script, run_name='__main__')"
    return not run_hidden([sys.executable, "-B", "-c", trial, str(new / "tools")], timeout=600).returncode
def main(root=ROOT, source=None):
    import modops
    from modops_hostlock import HostLockError, held, skyrim_live
    new, old, refused = ((work := root / ".update") / n for n in _QT106)
    if any((root / n).exists() for n in (".git",
            ".update/swapping")) or nisf(root / "DragonBreak.exe"): return 0  # renewed with git; repaired at the next start
    tag, asset = (str(source), None) if source else newest() or _QT108
    if not tag or not source and refused.is_file() and refused.read_text("utf-8") == tag: return 0
    try:
        for folder in (new, old): shutil.rmtree(folder, ignore_errors=True) or mkdirs(folder)
        if source: shutil.copytree(source, new, dirs_exist_ok=True, ignore=shutil.ignore_patterns("local-settings.json*", ".*"))
        else:
            modops.extract(archive := modops.download_verified(asset["url"], work / asset["name"], asset["sha256"]), new)
            archive.unlink()
        if not starts(new): raise Refused("the new version does not start")
        with held("self update", timeout=0):  # until the new one runs: no installation begins on a version that may go back
            if skyrim_live(): return 0
            if (own := root / 'config/local-settings.json').is_file(): shutil.copy2(own, new / "config" / own.name)  # the one personal file in here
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

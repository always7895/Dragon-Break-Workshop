"""Pinned, opt-in xEdit checks for one winning generated plugin at a time.

Independently authored Python; no xEdit implementation code is incorporated.
Native CheckForErrors loads the target's masters but checks only the target.
Header format support is not native runtime qualification. MO2's child exit-code
propagation still needs live qualification; completed native run-owned log
evidence, not a zero MO2 status alone, is required by the controller.
"""

from __future__ import annotations

import codecs
import contextlib
import hashlib
import locale
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time
import uuid

import modops
from modops_conflicts import ordered_mods, plugin_paths
from modops_shared import inherited_temp_dir, xedit_skip_developer_message


PIN = {
    "repository": "TES5Edit/TES5Edit",
    "version": "4.1.5f",
    "tag": "xedit-4.1.5f",
    "commit": "f5c00f3fa3ee39511185515802647246c807f759",
    "asset": "xEdit.4.1.5f.7z",
    "asset_id": 164685964,
    "url": "https://github.com/TES5Edit/TES5Edit/releases/download/xedit-4.1.5f/xEdit.4.1.5f.7z",
    "sha256": "54c014da621f83f06a64fd92ddb8e32ed3082d1c65f543dc1c4e432130dced08",
    "exe_sha256": "659faddd8dc061a9d2eddd20de925821b87e377284ce179f4538ff78bb2420cd",
    "path": "xEdit-4.1.5f/SSEEdit64.exe",
    "archive_executable": "xTESEdit64.exe",
}
_ELAPSED = r"(?:[1-9][0-9]*:)?[0-5][0-9]:[0-5][0-9]"
_TIMESTAMP = re.compile(r"^\[" + _ELAPSED + r"\]\s?")
_START = "Start: Checking for Errors"
_TARGET = "Checking for Errors in "
_DONE = "--= All Done =--"
_COUNTERS = re.compile(
    r"Done: Checking for Errors, Processed Records: ([0-9]+), "
    r"Errors found: ([0-9]+), Elapsed Time: " + _ELAPSED)
_FILE_HEADER = re.compile(
    r"(?:\[[0-9A-Fa-f]{2}(?:[ :][0-9A-Fa-f]{3})?\] )?(.+)")
_CHECK_TIMEOUT_SECONDS = 120


def _catalogue(ctx):
    value = modops.load_json(ctx.catalogue)
    if not isinstance(value, dict):
        raise modops.ModopsError("invalid xEdit catalogue")
    configured = value.get("xedit")
    if "xedit" in value:
        if not isinstance(configured, dict):
            raise modops.ModopsError("catalogue xedit must be an object")
        for key, expected in PIN.items():
            if configured.get(key) != expected:
                raise modops.ModopsError(f"catalogue xedit pin disagrees with approved {key}")
    return value


def ensure_xedit(ctx) -> Path:
    """Verify or provision the exact approved release without executing it."""
    _catalogue(ctx)
    tools = Path(ctx.tools).resolve()
    exe = modops.safe_target(tools, PIN["path"])
    if not exe.resolve().is_relative_to(tools):
        raise modops.ModopsError("xEdit installation escapes tools directory")
    archive = tools / "downloads" / modops.archive_name(PIN["asset"])
    if archive.exists():
        modops.check_hash(archive, PIN["sha256"])
    if exe.exists():
        modops.check_hash(exe, PIN["exe_sha256"])
    if not exe.exists():
        tools.mkdir(parents=True, exist_ok=True)
        modops.download_verified(PIN["url"], archive, PIN["sha256"])
        modops.check_hash(archive, PIN["sha256"])
        stages = contextlib.ExitStack()
        try:
            staging = stages.enter_context(inherited_temp_dir(tools, ".xedit-stage-"))
            seven_zip = None if archive.suffix.lower() == ".zip" else modops.ensure_7zip(ctx)
            modops.extract(archive, staging, seven_zip)
            candidates = [p for p in staging.rglob("*")
                          if p.is_file() and p.name.casefold() == PIN["archive_executable"].casefold()]
            if len(candidates) != 1:
                raise modops.ModopsError("xEdit archive must contain exactly one pinned executable")
            native = candidates[0]
            modops.check_hash(native, PIN["exe_sha256"])
            published = staging / exe.name
            if native != published:
                os.replace(native, published)
            # Preserve all package support files and notices, even with a partial
            # existing installation. Publish the verified executable last.
            exe.parent.mkdir(parents=True, exist_ok=True)
            for item in staging.iterdir():
                if item == published:
                    continue
                destination = exe.parent / item.name
                if item.is_dir():
                    shutil.copytree(item, destination, dirs_exist_ok=True)
                else:
                    shutil.copy2(item, destination)
            os.replace(published, exe)
        finally:
            stages.close()
    modops.check_hash(exe, PIN["exe_sha256"])
    return exe


def _plugin_name(value):
    name = modops.simple_name(value)
    if Path(name).suffix.casefold() not in (".esp", ".esm", ".esl"):
        raise modops.ModopsError("xEdit target must be a plugin basename")
    return name


def generated_targets(ctx) -> list[dict]:
    """Return only winning visible plugins from the recognized output mods."""
    catalogue = _catalogue(ctx)
    providers = {"modops - cht fill": "cht_fill", "pandora output": "pandora"}
    synthesis = catalogue.get("synthesis", {})
    if isinstance(synthesis, dict):
        name = modops.simple_name(synthesis.get("output_mod", "Synthesis Output"))
        if name.casefold() in providers:
            raise modops.ModopsError("Synthesis output overlaps another generated provider")
        providers[name.casefold()] = "synthesis"
    for entry in catalogue.get("entries", []):
        if (isinstance(entry, dict) and entry.get("enabled", True)
                and entry.get("kind") == "github"
                and entry.get("repo", "").casefold() == modops.PANDORA_REPO.casefold()
                and any(isinstance(name, str) and name.casefold() == "fnis.esp"
                        for name in entry.get("plugins", []))):
            name = modops.simple_name(entry.get("name"))
            if providers.get(name.casefold(), "pandora") != "pandora":
                raise modops.ModopsError("Pandora plugin overlaps another generated provider")
            providers[name.casefold()] = "pandora"
    enabled = ordered_mods(ctx.profile_dir)
    # Reject modlist traversal before the shared resolver visits any directory.
    for name in enabled:
        modops.simple_name(name)
    visible = plugin_paths(ctx.mo2, ctx.game, enabled)
    targets = []
    mods = (ctx.mo2 / "mods").resolve()
    for row in visible.values():
        provider = row["provider"]
        kind = providers.get(provider.casefold()) if isinstance(provider, str) else None
        if kind is None:
            continue
        name = _plugin_name(row["name"])
        if kind == "pandora" and name.casefold() != "fnis.esp":
            continue
        path = Path(row["path"])
        expected = mods / provider / name
        if (not path.is_file() or path.resolve() != expected
                or not path.resolve().is_relative_to(mods)
                or path.resolve().parent != mods / provider):
            raise modops.ModopsError(f"unsafe generated plugin path: {name}")
        targets.append({"plugin": name, "path": path, "provider": provider, "kind": kind})
    return sorted(targets, key=lambda row: row["plugin"].casefold())


def _decode_log(data):
    if data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return data.decode("utf-16", errors="replace")
    if len(data) >= 4 and (data[1::2].count(0) > len(data) // 4
                           or data[0::2].count(0) > len(data) // 4):
        encoding = "utf-16-le" if data[1::2].count(0) > data[0::2].count(0) else "utf-16-be"
        return data.decode(encoding, errors="replace")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        # Native xEdit SaveLog uses the Windows ANSI code page, not OEM text.
        encoding = "mbcs" if os.name == "nt" else locale.getpreferredencoding(False)
        try:
            return data.decode(encoding)
        except (UnicodeDecodeError, LookupError):
            return data.decode("cp1252", errors="replace")


def parse_check_log(path, *, started_ns, returncode=0, plugin=None) -> dict:
    """Require one verified target operation and its native terminal footer.

    SaveLog appends whole message snapshots. Complete identical operations may
    repeat, but incomplete operations, differing targets/counts/details, loader
    failures and truncated final lines are not completion evidence. Counts are
    native bad-record counts, not the number of subrecord detail lines.
    """
    path = Path(path)
    result = {"status": "INCOMPLETE", "scope": "target", "plugin": None,
              "errors": None, "records": None, "marker_found": False, "details": []}
    try:
        if path.is_symlink():
            result["reason"] = "run log is linked"
            return result
        before = path.stat()
        data = path.read_bytes()
        after = path.stat()
    except OSError as exc:
        result["reason"] = f"run log unavailable: {exc}"
        return result
    result["evidence"] = {"path": str(path), "mtime_ns": after.st_mtime_ns,
                          "size": len(data), "sha256": hashlib.sha256(data).hexdigest()}
    if (before.st_mtime_ns != after.st_mtime_ns or before.st_size != after.st_size
            or before.st_ino != after.st_ino or before.st_dev != after.st_dev
            or before.st_nlink != 1 or after.st_nlink != 1
            or after.st_size != len(data)):
        result["reason"] = "run log changed while being read"
        return result
    if after.st_mtime_ns < started_ns:
        result["reason"] = "run log is stale"
        return result
    text = _decode_log(data)
    if not text.endswith(("\r", "\n")) or "\ufffd" in text or "\0" in text:
        result["reason"] = "run log is truncated or undecodable"
        return result
    expected = _plugin_name(plugin) if plugin is not None else None
    state = "outside"
    verified = None
    snapshots = []
    details = []
    counters = None
    invalid = False
    # Pinned f5c00f3f: xeMainForm.pas:3206-3234,3334-3364,
    # 14520-14581,17356-17441. Error details need no filename prefix.
    for raw in text.splitlines():
        line = _TIMESTAMP.sub("", raw)
        token = line.strip()
        lower = token.casefold()
        if (token == "--= Error =--"
                or lower.startswith(("aborted:", "error during ", "error:", "fatal:",
                                     "an error occured", "errors have occured"))
                or (lower.startswith("background loader:")
                    and re.search(r"\b(?:error|fatal|exception|aborted)\b", lower))):
            invalid = True
        if token == _START:
            if state not in ("outside", "complete"):
                invalid = True
            state, verified, details, counters = "started", None, [], None
        elif token.startswith(_TARGET):
            if state != "started":
                invalid = True
            match = _FILE_HEADER.fullmatch(token[len(_TARGET):])
            try:
                verified = _plugin_name(match[1]) if match else None
            except modops.ModopsError:
                verified = None
            if verified is None or (expected and verified.casefold() != expected.casefold()):
                invalid = True
            state = "checking"
        elif token.startswith("Done: Checking for Errors"):
            match = _COUNTERS.fullmatch(token)
            if state != "checking" or verified is None or match is None:
                invalid = True
            else:
                try:
                    counters = (int(match[2]), int(match[1]))
                except ValueError:
                    invalid = True
                if counters and counters[0] == 0 and details:
                    invalid = True
            state = "summarized"
        elif token == _DONE:
            if state != "summarized" or counters is None or verified is None:
                invalid = True
            else:
                snapshots.append((verified.casefold(), counters, tuple(details)))
            state = "complete"
        elif " -> " in line:
            if state != "checking" or verified is None:
                invalid = True
            else:
                details.append(line)
        elif (token.startswith(("Start: Checking for Errors", "Checking for Errors",
                                "--= All Done", "Done: Checking"))
              or "Processed Records:" in token or "Errors found:" in token):
            invalid = True
    if invalid or state != "complete" or not snapshots or len(set(snapshots)) != 1:
        result["reason"] = "native target check is incomplete, invalid or conflicting"
        return result
    result.update(plugin=verified, errors=counters[0], records=counters[1],
                  marker_found=True, details=details)
    if returncode is None:
        result["reason"] = "process completion is unknown"
    elif returncode != 0 and returncode != min(result["errors"], 127):
        result["status"] = "FAIL"
        result["reason"] = f"process exited with status {returncode}"
    else:
        result["status"] = "FAIL" if result["errors"] else "PASS"
    return result


def check_generated_plugin(ctx, plugin, *, runner=None) -> dict:
    """Check exactly one safe generated winner, retaining isolated evidence."""
    requested = _plugin_name(plugin)
    matches = [row for row in generated_targets(ctx)
               if row["plugin"].casefold() == requested.casefold()]
    if len(matches) != 1:
        raise modops.ModopsError(f"not one winning generated target: {requested}")
    target = matches[0]
    if ctx.game is None or not (ctx.game / "Data").is_dir() or not (ctx.ini / "Skyrim.ini").is_file():
        raise modops.ModopsError("xEdit requires configured game Data and Skyrim.ini")
    exe = ensure_xedit(ctx).resolve()
    input_path = Path(target["path"]).resolve()
    input_sha256 = modops.sha256(target["path"])
    exe_sha256 = modops.check_hash(exe, PIN["exe_sha256"])
    runs = Path(ctx.tools).resolve() / "xedit-checks"
    runs.mkdir(parents=True, exist_ok=True)
    run_dir = runs / uuid.uuid4().hex
    run_dir.mkdir(exist_ok=False)
    selection = run_dir / "plugins.txt"
    modops.write_text(selection, "*" + target["plugin"] + "\n")
    order = ctx.profile_dir / "loadorder.txt"
    if order.is_file():
        shutil.copy2(order, run_dir / "loadorder.txt")
    log = run_dir / "xedit.log"
    temporary = run_dir / "temp"
    temporary.mkdir()
    # f5c00f3f xeInit.pas:549-596,696-698 (explicit modes),354-359,
    # 447,493,534 (T/D/I/P/R),903 (DontCache),1291-1295 (target),
    # 1385-1386 (nobuildrefs). Autoload/autoexit are tmEdit-only:1063-1100.
    arguments = ["-sse", "-CheckForErrors", "-nobuildrefs", "-DontCache",
                 "-D:" + str(ctx.game / "Data"), "-I:" + str(ctx.ini / "Skyrim.ini"),
                 "-T:" + str(temporary) + os.sep, "-P:" + str(selection),
                 "-R:" + str(log), target["plugin"]]
    xedit_skip_developer_message()
    command = [str(ctx.mo2 / "ModOrganizer.exe"), "-p", ctx.profile, "run",
               "--arguments", subprocess.list2cmdline(arguments), str(exe)]
    result = {"command": command, "arguments": arguments, "run_dir": str(run_dir),
              "log_path": str(log), "plugin": target["plugin"],
              "input_sha256": input_sha256, "exe_sha256": exe_sha256,
              "returncode": None,
              "process_status": "INCOMPLETE"}
    started_ns = time.time_ns()
    result["started_ns"] = started_ns
    process_error = None
    returncode = None
    timed_out = False
    try:
        if runner is None:
            launched = modops.run_mo2_generator(
                ctx, exe, arguments, "xEdit generated plugin check",
                timeout=_CHECK_TIMEOUT_SECONDS, check=False)
        else:
            launched = runner(ctx, exe, arguments, "xEdit generated plugin check")
        if launched is None:
            returncode = 0
        elif isinstance(launched, int) and not isinstance(launched, bool):
            returncode = launched
        elif isinstance(launched, subprocess.CompletedProcess):
            returncode = launched.returncode
        else:
            process_error = "runner did not report process completion"
    except subprocess.CalledProcessError as exc:
        returncode = exc.returncode
    except modops.ModopsError as exc:
        process_error = f"{type(exc).__name__}: {exc}"
    except subprocess.TimeoutExpired as exc:
        timed_out = True
        process_error = (f"no auto-close within {exc.timeout} seconds "
                         "(likely loader error or check exception)")
    except OSError as exc:
        process_error = f"{type(exc).__name__}: {exc}"
    result["returncode"] = returncode
    if process_error:
        result["process_error"] = process_error
    check = parse_check_log(log, started_ns=started_ns, returncode=returncode,
                            plugin=target["plugin"])
    if timed_out:
        check["status"] = "INCOMPLETE"
        check["reason"] = process_error
    if returncode == 0:
        result["process_status"] = "SUCCESS"
    elif returncode is not None:
        result["process_status"] = (
            "COMPLETED" if check["marker_found"] and returncode == min(check["errors"], 127)
            else "FAILED")
    invalidations = []
    for path, expected, label in ((target["path"], input_sha256, "target plugin"),
                                  (exe, exe_sha256, "xEdit executable")):
        trusted = input_path if label == "target plugin" else exe
        if path.is_symlink() or path.resolve() != trusted:
            invalidations.append(label + " is linked or escaped after check")
        try:
            actual = modops.sha256(path)
            if label == "target plugin":
                result["output_sha256"] = actual
            if actual != expected:
                invalidations.append(label + " changed during check")
        except OSError as exc:
            invalidations.append(f"{label} unavailable after check: {exc}")
    if log.is_symlink() or not log.resolve().is_relative_to(run_dir):
        invalidations.append("run log is not run-owned")
    if invalidations:
        check["status"] = "INCOMPLETE"
        check["reason"] = "; ".join(invalidations)
    result["check"] = check
    result["status"] = check["status"]
    return result

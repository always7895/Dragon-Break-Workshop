"""Unattended LOD (TexGen, xLODGen, DynDOLOD), EasyNPC, HIMBO BodySlide and grass steps.

Owner rule 2026-11-24: no manual work. The only manual step left is the Nexus website
download click (Nexus ToS 11). DynDOLOD Standalone and DynDOLOD Resources are published
only on Nexus (dyndolod.info Downloads links to Nexus), so they are catalogue entries
that reach the click page; xLODGen is a renamed xEdit and is derived from the pinned
official GitHub xEdit release (SHA-256 verified by modops_xedit.ensure_xedit).

Everything runs through seams (modops_gui_run.Hooks) and never starts by itself in a
dry run. The default window names below follow the documented tool workflow and are
overridable per tool in the catalogue block lod_generation.automation; a wrong name
fails closed with evidence instead of guessing.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import time

from modops_gui_run import (AutogenError, COMPLETION_DIALOGS, Hooks, guard, install_output, read_state,
                            run_gui_tool, sha256_text, write_state)
import modops_toolpins as toolpins

PLUGIN_SUFFIXES = (".esp", ".esm", ".esl")
REJECTED_STATES = ("ROLLED_BACK", "REJECTED")
OUTPUT_RE = re.compile(r"(?i)^(dyndolod output|texgen output|xlodgen .*output|pgpatcher output)")
CRLF = chr(13) + chr(10)
LOD_TOOL_ORDER = ("texgen", "xlodgen", "dyndolod")
DYNDOLOD_STANDALONE_MODID = 68518
DYNDOLOD_RESOURCES_MODID = 52897
TOOL_EXE_CANDIDATES = {
    "texgen": ("TexGenx64.exe", "TexGen.exe"),
    "dyndolod": ("DynDOLODx64.exe", "DynDOLOD.exe"),
}
DEFAULT_WORLDSPACES = ["Tamriel", "DLC2SolstheimWorld", "DLC01SoulCairn", "DLC2ApocryphaWorld",
                       "DLC01FalmerValley"]
# Real success lines. TexGen: "[02:32] TexGen completed successfully" (live log 20261124, line 2184;
# it never prints "Done"). DynDOLOD: Generation-Instructions ("It should end with the log message
# 'DynDOLOD plugins generated successfully' and lines like 'LODGen generated object LOD for
# [WORLDSPACE] successfully' for each selected worldspace"); its executable also holds the
# "%s completed successfully" format TexGen prints, so polling accepts either line.
TEXGEN_SUCCESS = r"(?m)^.*TexGen completed successfully.*$"
DYNDOLOD_SUCCESS = r"(?m)^.*DynDOLOD (?:completed|plugins generated) successfully.*$"
DYNDOLOD_PLUGINS_DONE = r"(?m)^.*DynDOLOD plugins generated successfully.*$"
# Path switches of Help_Command-Line-Argument ("TexGen/DynDOLOD ... support the same Command Line
# Switches of xEdit"), parsed by xEdit 4.1.5f xeInit.pas (O:423, T:355, D:360, M:433, P:494).
# A folder ends with a backslash; -p: names plugins.txt.
LOD_SWITCHES = (r"-sse", r"-[omdtOMDT]:[^\"]+\\", r"-[pP]:[^\"]+\.txt")
# Log lines that mean the run did not finish properly (strings of TexGenx64/DynDOLODx64 Alpha-221,
# read-only scan). "<Error: File not found ...>" is not here: the Messages page calls those OS
# messages and TexGen still completes with them (live log 20261124).
# A line that starts with "Error: " (after the "[mm:ss] " stamp) is a modal error that stops the run
# (L1 run 13: "Error: Found <plugin>. It contains DynDOLOD.esp as a master."); fail fast on it.
LOD_FAILURE_REGEX = (r"(?mi)^(?:.*\bfatal\b.*|(?:\[[0-9:]+\]\s*)?Error: (?!File not found).*)$")
LOD_LOG_ERRORS = (r"(?m)^.*(?:\bFatal: |LODGen process error, exit code|LOD generation error: "
                  r"|LOD meshes generation error: |Occlusion generation aborted|Occlusion\.esp is not "
                  r"the last plugin|Not all textures were converted|Executing Texconv failure"
                  r"|Error: Could not save: |Error: Unable to save file: "
                  r"|LODGen failed to generate object LOD).*$")
DEFAULT_TOOLS = {
    "texgen": {"exe": "TexGen.exe", "process": "TexGen64", "title_regex": "TexGen",
               "output_mod": "TexGen Output", "log": "Logs/TexGen_SSE_log.txt",
               "error_pane": "Exit TexGen",
               "success_regex": TEXGEN_SUCCESS, "failure_regex": LOD_FAILURE_REGEX,
               "timeout_seconds": 7200},
    "xlodgen": {"exe": "xLODGen.exe", "process": "xLODGen", "title_regex": "LODGen",
                "output_mod": "xLODGen Terrain Output", "log": "xLODGen_log.txt",
                "success_regex": r"(?m)^.*\bDone\b.*$", "failure_regex": LOD_FAILURE_REGEX,
                "timeout_seconds": 7200},
    "dyndolod": {"exe": "DynDOLOD.exe", "process": "DynDOLOD64", "title_regex": "DynDOLOD",
                 "output_mod": "DynDOLOD Output", "log": "Logs/DynDOLOD_SSE_log.txt",
                 "error_pane": "Exit DynDOLOD",
                 "success_regex": DYNDOLOD_SUCCESS, "failure_regex": LOD_FAILURE_REGEX,
                 "exit_wait_seconds": 300,
                 "timeout_seconds": 10800},
}


# TexGen and DynDOLOD ignore -o: and write next to the executable (live run 20261124-181524: 2238
# files in <tool dir>/TexGen_Output while the -o folder stayed empty); xLODGen honours -o:.
NATIVE_OUTPUT_DIRS = {"texgen": "TexGen_Output", "dyndolod": "DynDOLOD_Output"}

STAGED_TOOL_DIR = "dyndolod-standalone"
_KEEP_STAGED = (".ini",)


def _ensure_dyndolod_wizard_ini(staged_dir: Path):
    """Ensure a staged DynDOLOD_SSE.ini opens DynDOLOD Wizard (Wizard=1, Expert=0)."""
    ini = Path(staged_dir) / "Edit Scripts" / "DynDOLOD" / "DynDOLOD_SSE.ini"
    if not ini.is_file():
        return
    try:
        text = ini.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return
    updated, changed = [], False
    newline = "\r\n" if "\r\n" in text else "\n"
    for line in text.splitlines(keepends=True):
        stripped = line.strip()
        if re.match(r"(?i)^Wizard\s*=\s*0\b", stripped):
            line = "Wizard=1" + newline
            changed = True
        elif re.match(r"(?i)^Expert\s*=\s*1\b", stripped):
            line = "Expert=0" + newline
            changed = True
        updated.append(line)
    if changed:
        ini.write_text("".join(updated), encoding="utf-8", newline="")


def stage_standalone_tool(ctx, exe):
    """Copy the DynDOLOD/TexGen folder outside the game data tree and return the staged exe.

    DynDOLOD and TexGen refuse to run from a path that MO2's virtual file system shows under
    the game Data folder ("Installation path not allowed", live run 20261124-144547), which is
    where a mod-folder install appears. A real folder under the toolkit tools directory is
    allowed; the resources and plugins still come through MO2's `run` virtual Data.
    """
    exe = Path(exe)
    source = exe.parent
    target = Path(ctx.tools) / STAGED_TOOL_DIR
    target.mkdir(parents=True, exist_ok=True)
    for src in sorted(p for p in source.rglob("*") if p.is_file()):
        rel = src.relative_to(source)
        if rel.parts and rel.parts[0].casefold() in ("logs", "docs"):
            continue
        dst = target / rel
        if dst.exists() and (dst.suffix.casefold() in _KEEP_STAGED or (
                dst.stat().st_size == src.stat().st_size
                and int(dst.stat().st_mtime) >= int(src.stat().st_mtime))):
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
    _ensure_dyndolod_wizard_ini(target)
    return target / exe.name


def mo2_launcher(ctx):
    """Non-blocking MO2 `run` launcher; the engine owns the returned process."""
    def launch(exe, args):
        command = [str(ctx.mo2 / "ModOrganizer.exe"), "-p", ctx.profile, "run",
                   "--arguments", subprocess.list2cmdline(args), str(exe)]
        return subprocess.Popen(command, cwd=ctx.mo2)
    return launch


def default_hooks(ctx):
    from modops_uia import UiaPowerShell
    return Hooks(launch=mo2_launcher(ctx), uia=UiaPowerShell())


def output_row_matches(name, base):
    """True when a modlist row names the output folder of `base` (also run-suffixed ones)."""
    low, key = str(name).casefold(), base.casefold()
    return low == key or low.startswith(key + " - ")


def hidden_outputs(tools):
    """Output mod bases a run must not see. `tools` holds tool keys (default names) or built
    tool dicts, whose output_mod already carries catalogue overrides."""
    return [t["output_mod"] if isinstance(t, dict) else DEFAULT_TOOLS[t]["output_mod"]
            for t in tools]


def _worldqa_sidecars(path):
    import modops_worldqa as wq
    return wq._sidecars(Path(path))


class LodOutputsHidden:
    """Disable the previous LOD output rows in modlist.txt while one generator runs.

    Backs up modlist.txt and plugins.txt next to the files (worldqa ProfileFile sidecars, so
    restore_stale_overrides repairs a killed run at the start of the next go) and restores
    the original bytes on exit, even after an error. Nothing is deleted: the old outputs stay on
    disk until install_output replaces them. `deactivate` (plugin files, or bare names) are also
    renamed to `.mohidden` for the run: DynDOLOD lists plugins from the VFS Data folder, not only
    the active ones, so un-starring a row in plugins.txt was not enough (L1 run 22).
    """

    def __init__(self, profile_dir, bases, deactivate=()):
        self.profile_dir = Path(profile_dir)
        self.bases = list(bases)
        self.deactivate = {Path(str(n)).name.casefold() for n in deactivate}
        self._plugin_files = [Path(n) for n in deactivate if Path(str(n)).is_file()]
        self._renamed = []
        self.hidden = []
        self._files = []

    def _unhide(self):
        error = None
        while self._renamed:
            path = self._renamed.pop()
            try:
                os.replace(path.with_name(path.name + ".mohidden"), path)
            except OSError as caught:
                error = error or caught
        if error is not None:
            raise error

    def _render(self, text):
        out = []
        for line in text.splitlines(keepends=True):
            body = line.rstrip(CRLF)
            if body.startswith("+") and any(output_row_matches(body[1:], b) for b in self.bases):
                self.hidden.append(body[1:])
                line = "-" + line[1:]
            out.append(line)
        return "".join(out).encode("utf-8")

    def __enter__(self):
        import modops_worldqa as wq
        owner = self

        class _ModList(wq.ProfileFile):
            def render(self, text):
                return owner._render(text)

        class _Plugins(wq.ProfileFile):
            def render(self, text):
                # DynDOLOD refuses a plugin that masters its own outputs; the sidecar restores the row.
                if not owner.deactivate:
                    return None
                return "".join(
                    line[1:] if line.startswith("*") and line.strip()[1:].casefold() in owner.deactivate
                    else line for line in text.splitlines(keepends=True)).encode("utf-8")

        self._files = [_ModList(self.profile_dir / "modlist.txt"),
                       _Plugins(self.profile_dir / "plugins.txt")]
        entered = []
        try:
            for item in self._files:
                item.__enter__()
                entered.append(item)
            for path in self._plugin_files:
                os.replace(path, path.with_name(path.name + ".mohidden"))
                self._renamed.append(path)
        except BaseException:
            try:
                self._unhide()
            finally:
                for item in reversed(entered):
                    item.__exit__(None, None, None)
            raise
        return self

    def __exit__(self, *exc):
        error = None
        try:
            self._unhide()
        except OSError as caught:
            error = caught
        for item in reversed(self._files):
            try:
                item.__exit__(*exc)
            except OSError as caught:
                error = error or caught
        if error is not None:
            left = [str(f.path) for f in self._files
                    if any(side.exists() for side in _worldqa_sidecars(f.path))]
            print("[autogen] WARNING: modlist restore failed (" + str(error) + "); backup sidecar left "
                  "for " + ", ".join(left or ["the profile"]) + "; the next go restores it")
            raise error
        return False


def _plugins(folder: Path):
    try:
        return sorted(p for p in folder.iterdir() if p.is_file() and p.suffix.casefold() in PLUGIN_SUFFIXES)
    except OSError:
        return []


def lod_output_dependents(ctx):
    """Plugins of enabled mods whose masters name DynDOLOD.esm/.esp or Occlusion.esp (the tail the
    previous go rebuilt after LOD); a LOD tool refuses to run while one is present. Returns file paths."""
    from modops_conflicts import _plugin_masters
    found = []
    for mod in enabled_mods(ctx.profile_dir):
        # A go killed mid-LOD leaves LodOutputsHidden renames behind; restore them first.
        folder = ctx.mo2 / "mods" / mod
        for stale in (folder.glob("*.mohidden") if folder.is_dir() else ()):
            orig = stale.with_name(stale.name[:-len(".mohidden")])
            # A generator output name hidden here is a stale copy hidden by hide_stale_generator_copies,
            # not a dependent hidden by LodOutputsHidden: restoring it re-creates "DynDOLOD.esp already exists".
            if (orig.suffix.casefold() in PLUGIN_SUFFIXES and not orig.exists()
                    and orig.name.casefold() not in LOD_OUTPUT_PLUGIN_NAMES
                    and any(str(m).casefold() in LOD_OUTPUT_PLUGIN_NAMES
                            for m in _plugin_masters({"path": stale}))):
                os.replace(stale, orig)
        for plugin in _plugins(folder):
            masters = _plugin_masters({"path": plugin})
            if (plugin.name.casefold() not in LOD_OUTPUT_PLUGIN_NAMES
                    and any(str(m).casefold() in LOD_OUTPUT_PLUGIN_NAMES for m in masters)):
                found.append(plugin)
    return found


def enabled_mods(profile_dir: Path):
    path = profile_dir / "modlist.txt"
    try:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except OSError:
        return []
    return [line[1:] for line in lines if line.startswith("+")]


def plugin_fingerprint(ctx, *, skip=None):
    """Hash of enabled mods in order with their root plugin names and sizes."""
    skip = skip or (lambda name: False)
    rows = []
    for mod in enabled_mods(ctx.profile_dir):
        if skip(mod):
            continue
        for plugin in _plugins(ctx.mo2 / "mods" / mod):
            rows.append([mod, plugin.name, plugin.stat().st_size])
    return sha256_text(rows)


def register_fresh_output(ctx, mod, kind, state_path, fingerprint):
    """Remember an output generated in this go so a crash can be attributed and rolled back."""
    rows = getattr(ctx, "_autogen_fresh", None)
    if rows is None:
        rows = []
        try:
            ctx._autogen_fresh = rows
        except AttributeError:
            return
    rows[:] = [r for r in rows if str(r.get("mod", "")).casefold() != str(mod).casefold()]
    rows.append({"mod": mod, "kind": kind, "state_path": str(state_path), "fingerprint": fingerprint})


def disable_output(ctx, mod):
    """Switch one output mod off in modlist.txt (+ to -); returns True when a row changed."""
    modlist = Path(ctx.profile_dir) / "modlist.txt"
    try:
        lines = modlist.read_text(encoding="utf-8-sig").splitlines(keepends=True)
    except OSError:
        return False
    changed, out = False, []
    for line in lines:
        if line.startswith("+") and line[1:].strip().casefold() == str(mod).casefold():
            line = "-" + line[1:]
            changed = True
        out.append(line)
    if changed:
        tmp = modlist.with_name(modlist.name + ".tmp")
        tmp.write_text("".join(out), encoding="utf-8", newline="\n")
        os.replace(tmp, modlist)
    return changed


def quarantine_digest(folder):
    """Receipt digest that keeps a quarantined mod or output off until its receipt changes."""
    folder = Path(folder)
    for name in (".modops-install.json", ".modops-autogen.json"):
        receipt = folder / name
        if receipt.is_file():
            return hashlib_sha256(receipt)
    return ""


def hashlib_sha256(path):
    import hashlib
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def quarantine_outputs(ctx, mods):
    """Add generated outputs to modops-quarantine.json (same file and rule as installed mods)."""
    path = Path(ctx.profile_dir) / "modops-quarantine.json"
    data = read_state(path)
    for mod in mods:
        data[mod] = quarantine_digest(Path(ctx.mo2) / "mods" / mod)
    write_state(path, data)


def unquarantine_outputs(ctx, mods):
    """Drop generated outputs from modops-quarantine.json (a complete, consistent chain)."""
    path = Path(ctx.profile_dir) / "modops-quarantine.json"
    data = read_state(path)
    keys = {str(m).casefold() for m in mods}
    kept = {k: v for k, v in data.items() if str(k).casefold() not in keys}
    if kept != data:
        write_state(path, kept)


PENDING_LOD_FILE = "modops-autogen-fresh.json"


def write_pending_lod(ctx, rows):
    """Record a newly generated LOD chain as pending: the next go enables it before verify."""
    write_state(Path(ctx.profile_dir) / PENDING_LOD_FILE,
                {"schema": "modops.autogen-fresh.v1", "rows": [dict(r) for r in rows]})


def clear_pending_lod(ctx):
    """The pending chain passed a verify (or was rolled back): forget it."""
    try:
        (Path(ctx.profile_dir) / PENDING_LOD_FILE).unlink(missing_ok=True)
    except OSError:
        pass
    rows = getattr(ctx, "_autogen_fresh", None)
    if rows is not None:
        # An accepted or forgotten chain is no longer a crash suspect.
        rows[:] = [r for r in rows if r.get("kind") != "lod"]


def recover_killed_lod(ctx):
    """A LOD run killed mid-install leaves state RUNNING: disable a partial or mixed chain."""
    path = Path(ctx.profile_dir) / "modops-lod-auto.json"
    state = read_state(path)
    if state.get("status") != "RUNNING":
        return []
    disabled = disable_partial_lod_chain(ctx)
    write_state(path, {**state, "status": "INTERRUPTED"})
    return disabled


def load_pending_lod(ctx):
    """Load a pending LOD chain into ctx._autogen_fresh so a crash or failed save-check rolls it back.

    A chain that is no longer complete and consistent is never enabled: it is disabled,
    quarantined and forgotten. Returns the registered rows.
    """
    data = read_state(Path(ctx.profile_dir) / PENDING_LOD_FILE)
    rows = [r for r in (data.get("rows") or []) if isinstance(r, dict) and r.get("mod")]
    if not rows:
        return []
    if not lod_chain_state(ctx)["complete"]:
        disable_partial_lod_chain(ctx)
        clear_pending_lod(ctx)
        return []
    for row in rows:
        register_fresh_output(ctx, row["mod"], row.get("kind", "lod"),
                              row.get("state_path", ""), row.get("fingerprint"))
    return rows


def rollback_fresh_outputs(ctx, reason):
    """Disable and quarantine every output generated in this go after a crash or failed load.

    The game crash log names the victim (here moreHUD), never the generated plugin, so a
    fresh output is the first suspect. Returns one row per rolled-back output.
    """
    rows = list(getattr(ctx, "_autogen_fresh", None) or [])
    done = []
    for row in rows:
        mod = row["mod"]
        quarantine_outputs(ctx, [mod])
        disable_output(ctx, mod)
        state_path = Path(row["state_path"])
        state = read_state(state_path)
        state.update(status="ROLLED_BACK", reason=reason,
                     input_fingerprint=row.get("fingerprint") or state.get("input_fingerprint"))
        write_state(state_path, state)
        done.append({"mod": mod, "kind": row.get("kind"), "status": "ROLLED_BACK", "reason": reason})
    if rows:
        ctx._autogen_fresh = []
    if any(r.get("kind") == "lod" for r in rows):
        clear_pending_lod(ctx)
    return done


# Plugins whose content cannot change LOD geometry: CHT fill and lstring repair only touch strings
# (a post-LOD fill pass covers names). The conflict patch and Cleaned Plugins overlay are NOT listed.
LOD_STRING_ONLY_RE = re.compile(r"(?i)^modops - cht (fill|lstring repair)")
_LOD_SHA_CACHE = {}


def _cached_sha(path, cache):
    """sha256 of a file, cached by path, size and mtime_ns in `cache`."""
    stat = os.stat(path)
    row = cache.get(str(path))
    if row and row[0] == stat.st_size and row[1] == stat.st_mtime_ns:
        return row[2]
    digest = hashlib.sha256(Path(path).read_bytes()).hexdigest()
    cache[str(path)] = [stat.st_size, stat.st_mtime_ns, digest]
    return digest


def lod_skipped(name):
    return bool(OUTPUT_RE.match(name)) or bool(LOD_STRING_ONLY_RE.match(name))


CONFLICT_PATCH_MOD = "ModOps - Conflict Patch"
LOD_OUTPUT_PLUGIN_NAMES = ("dyndolod.esp", "dyndolod.esm", "occlusion.esp")


def _patch_rows(ctx, mod, plugins, cache):
    """Rows of the conflict patch. Its bytes include the DynDOLOD.esp and Occlusion.esp bases, so
    hashing them would stale LOD after every LOD run; use the receipt's lod_fingerprint (patch inputs
    without the LOD outputs) instead. A receipt without it falls back to the file bytes."""
    receipt = read_state(ctx.mo2 / "mods" / mod / ".modops-generate.json")
    value = receipt.get("lod_fingerprint") if isinstance(receipt, dict) else None
    if isinstance(value, str) and value:
        return [[mod, "patch-inputs", value]]
    rows = []
    for plugin in plugins:
        try:
            digest = _cached_sha(plugin, cache)
        except OSError:
            digest = "unreadable"
        rows.append([mod, plugin.name, digest])
    return rows


def _active_plugin_rows(ctx, output_plugins):
    """Active plugins.txt names in order, without LOD outputs and string-only CHT plugins."""
    try:
        from modops_conflicts import read_plugin_list
        names = read_plugin_list(Path(ctx.profile_dir) / "plugins.txt", active_only=True)
    except (OSError, ValueError, ImportError):
        return []
    return [n for n in names if n.casefold() not in output_plugins and not LOD_STRING_ONLY_RE.match(n)
            and n.casefold() not in LOD_OUTPUT_PLUGIN_NAMES]


def lod_fingerprint(ctx, cache=None):
    """LOD-relevant load order by content: mod, plugin name and sha256 of every plugin that feeds LOD,
    then the active plugins.txt rows in order.

    Output mods and the string-only CHT plugins are excluded so a finished run stays current and a
    translation change does not force LOD regeneration; a same-size content change does stale it."""
    cache = _LOD_SHA_CACHE if cache is None else cache
    rows, output_plugins = [], set()
    for mod in enabled_mods(ctx.profile_dir):
        plugins = _plugins(ctx.mo2 / "mods" / mod)
        if lod_skipped(mod):
            if OUTPUT_RE.match(mod):
                output_plugins.update(p.name.casefold() for p in plugins)
            continue
        if mod.casefold().startswith(CONFLICT_PATCH_MOD.casefold()):
            rows.extend(_patch_rows(ctx, mod, plugins, cache))
            continue
        for plugin in plugins:
            try:
                digest = _cached_sha(plugin, cache)
            except OSError:
                digest = "unreadable"
            rows.append([mod, plugin.name, digest])
    rows.append(["plugins.txt", _active_plugin_rows(ctx, output_plugins)])
    return sha256_text(rows)


def resolve_output_mod(mods_dir: Path, base: str):
    """Reuse an existing run-suffixed output folder (e.g. "DynDOLOD Output - E115")."""
    try:
        names = sorted(p.name for p in mods_dir.iterdir() if p.is_dir())
    except OSError:
        names = []
    for name in names:
        low = name.casefold()
        if low == base.casefold() or low.startswith(base.casefold() + " - "):
            return name
    return base


def _read_install_receipt(folder: Path):
    receipt = folder / ".modops-install.json"
    if not receipt.is_file():
        return {}
    try:
        data = json.loads(receipt.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _catalogue_entries(ctx):
    catalogue = getattr(ctx, "catalogue", None)
    if not catalogue or not Path(catalogue).is_file():
        return []
    try:
        data = json.loads(Path(catalogue).read_text(encoding="utf-8"))
        entries = data.get("entries")
        return entries if isinstance(entries, list) else []
    except (OSError, ValueError):
        return []


def _is_dyndolod_standalone_entry(entry):
    if entry.get("modid") == DYNDOLOD_STANDALONE_MODID:
        return True
    name = str(entry.get("name", "")).casefold()
    return "dyndolod" in name and "standalone" in name


def _is_dyndolod_resources_entry(entry):
    if entry.get("modid") == DYNDOLOD_RESOURCES_MODID:
        return True
    return "dyndolod resources" in str(entry.get("name", "")).casefold()


def _version_key(version_str, name_str=""):
    text = str(version_str or "").strip()
    if not text:
        match = re.search(r"(?i)((?:alpha|beta|rc|v)?\d+(?:[.\-_]\d+)*)$", str(name_str or "").strip())
        text = match.group(1) if match else str(name_str or "")
    parts = []
    for tok in re.split(r"[^A-Za-z0-9]+", text):
        if not tok:
            continue
        for sub in re.findall(r"\d+|[A-Za-z]+", tok):
            if sub.isdigit():
                parts.append((1, int(sub), ""))
            else:
                parts.append((0, 0, sub.casefold()))
    return tuple(parts)


def _match_mod_folders(mods_dir: Path, entries, *, modid=None, name_pred=None):
    """Find installed non-output mod folders matching enabled entries or receipts, newest version first."""
    if not mods_dir.is_dir():
        return []
    matching_entries = [
        entry for entry in entries
        if (modid is not None and entry.get("modid") == modid) or (name_pred and name_pred(entry))
    ]
    entry_versions = {}
    for entry in matching_entries:
        name = str(entry.get("name", ""))
        if name:
            entry_versions[name.casefold()] = _version_key(entry.get("version", ""), name)
    try:
        folders = [p for p in mods_dir.iterdir()
                   if p.is_dir() and not p.is_symlink() and not OUTPUT_RE.match(p.name)]
    except OSError:
        return []
    candidates = []
    for folder in folders:
        folded = folder.name.casefold()
        receipt = _read_install_receipt(folder)
        r_name = str(receipt.get("name", "")).casefold()
        if folded in entry_versions:
            ver = entry_versions[folded] or _version_key(receipt.get("version", ""), folder.name)
            candidates.append((ver, 1, folder))
        elif (modid is not None and receipt.get("modid") == modid) or (r_name and r_name in entry_versions):
            ver = _version_key(receipt.get("version", ""), receipt.get("name") or folder.name)
            candidates.append((ver, 0, folder))
    candidates.sort(key=lambda item: (item[0], item[1], item[2].name.casefold()), reverse=True)
    return [folder for _, _, folder in candidates]


def find_tool(mods_dir: Path, exe_name, *, max_depth=3, preferred_mods=(), strict=False):
    """Locate a standalone tool executable in a mod folder (never inside an Output mod)."""
    candidates = [exe_name] if isinstance(exe_name, str) else list(exe_name)
    folded_candidates = [c.casefold() for c in candidates if c]
    preferred = [Path(p) for p in preferred_mods if Path(p).is_dir()]
    if strict:
        ordered_mods = preferred
    else:
        try:
            all_mods = sorted(p for p in mods_dir.iterdir() if p.is_dir() and not OUTPUT_RE.match(p.name))
        except OSError:
            return None
        pref_keys = {p.name.casefold() for p in preferred}
        ordered_mods = preferred + [p for p in all_mods if p.name.casefold() not in pref_keys]
    for mod in ordered_mods:
        found = {}
        stack = [(mod, 0)]
        while stack:
            folder, depth = stack.pop()
            try:
                children = sorted(folder.iterdir())
            except OSError:
                continue
            for child in children:
                if child.is_file() and child.name.casefold() in folded_candidates:
                    found.setdefault(child.name.casefold(), child)
                elif child.is_dir() and depth < max_depth:
                    stack.append((child, depth + 1))
        for wanted in folded_candidates:
            if wanted in found:
                return found[wanted]
    return None


def _active_entry_names(entries):
    return {
        str(e.get("name", "")).casefold() for e in entries
        if e.get("enabled", True) is not False and not e.get("profile_disabled")
    }


def _dyndolod_resources_folders(mods_dir: Path, entries=()):
    """Return DynDOLOD Resources folders: receipted modid==52897 or receipt-less legacy folders."""
    if not mods_dir.is_dir():
        return []
    active = _active_entry_names(entries)
    folders = []
    for folder in sorted(p for p in mods_dir.iterdir()
                         if p.is_dir() and not p.is_symlink() and not OUTPUT_RE.match(p.name)):
        has_receipt = (folder / ".modops-install.json").is_file()
        if has_receipt:
            receipt = _read_install_receipt(folder)
            if receipt.get("modid") == DYNDOLOD_RESOURCES_MODID:
                folders.append(folder)
        elif "dyndolod resources" in folder.name.casefold() and folder.name.casefold() not in active:
            folders.append(folder)
    return folders


def _canonical_resources_folder(ctx, entries, folders):
    if not folders:
        return None
    selected = [
        e for e in entries
        if e.get("enabled", True) is not False and not e.get("profile_disabled")
        and _is_dyndolod_resources_entry(e)
    ]
    selected.sort(key=lambda e: _version_key(e.get("version", ""), e.get("name", "")), reverse=True)
    by_folded = {f.name.casefold(): f for f in folders}
    for entry in selected:
        folder = by_folded.get(str(entry.get("name", "")).casefold())
        if folder is not None:
            return folder
    owned = [f for f in folders if _read_install_receipt(f).get("modid") == DYNDOLOD_RESOURCES_MODID]
    if owned:
        owned.sort(key=lambda f: _version_key(_read_install_receipt(f).get("version", ""), f.name), reverse=True)
        return owned[0]
    ordered = sorted(folders, key=lambda f: _version_key("", f.name), reverse=True)
    return ordered[0]


def stale_dyndolod_resources(ctx, entries):
    """Secondary receipt-owned (modid 52897) DynDOLOD Resources folders outside active selection."""
    mods_dir = ctx.mo2 / "mods"
    folders = _dyndolod_resources_folders(mods_dir, entries)
    if len(folders) <= 1:
        return []
    keep = _canonical_resources_folder(ctx, entries, folders)
    active = _active_entry_names(entries)
    return [
        f for f in folders
        if f != keep
        and f.name.casefold() not in active
        and (f / ".modops-install.json").is_file()
        and _read_install_receipt(f).get("modid") == DYNDOLOD_RESOURCES_MODID
    ]


def disable_extra_dyndolod_resources(ctx, entries):
    """Disable secondary receipt-less DynDOLOD Resources folders in modlist.txt."""
    if getattr(ctx, "dry", False):
        return []
    mods_dir = ctx.mo2 / "mods"
    folders = _dyndolod_resources_folders(mods_dir, entries)
    if len(folders) <= 1:
        return []
    keep = _canonical_resources_folder(ctx, entries, folders)
    active = _active_entry_names(entries)
    extra = {
        f.name.casefold() for f in folders
        if f != keep and f.name.casefold() not in active and not (f / ".modops-install.json").is_file()
    }
    if not extra:
        return []
    modlist = ctx.profile_dir / "modlist.txt"
    if not modlist.is_file():
        return []
    lines = modlist.read_text(encoding="utf-8-sig").splitlines(keepends=True)
    changed, disabled = False, []
    out = []
    for line in lines:
        if line.startswith("+"):
            name = line[1:].strip()
            if name.casefold() in extra:
                line = "-" + line[1:]
                changed = True
                disabled.append(name)
        out.append(line)
    if changed:
        tmp = modlist.with_name(modlist.name + ".tmp")
        tmp.write_text("".join(out), encoding="utf-8", newline="\n")
        os.replace(tmp, modlist)
    return disabled


def reconcile_dyndolod_resources(ctx, entries, *, retire_fn=None):
    """Ensure only one DynDOLOD Resources folder is enabled (retire receipted, disable receipt-less)."""
    retired = []
    stale = stale_dyndolod_resources(ctx, entries)
    if stale and retire_fn is not None and not getattr(ctx, "dry", False):
        retired = retire_fn(ctx, stale)
    disabled = disable_extra_dyndolod_resources(ctx, entries)
    return {"retired": retired, "disabled": disabled}


def choose_preset(automation, free_ram_gb):
    """Medium or High per the hardware plan; an explicit catalogue preset wins."""
    forced = automation.get("preset")
    if forced in ("Medium", "High"):
        return forced
    high_ram = float(automation.get("high_min_free_ram_gb", 24))
    return "High" if (free_ram_gb or 0) >= high_ram else "Medium"


def xlodgen_supports_terrain(exe_path):
    """True unless the xEdit/xLODGen binary has TfrmLODGen/cbObjectsLOD without Terrain LOD."""
    try:
        data = Path(exe_path).read_bytes()
    except OSError:
        return False
    if b"TfrmLODGen" not in data and b"cbObjectsLOD" not in data:
        return True
    return b"cbTerrain" in data or b"Terrain LOD" in data


def prepare_xlodgen(ctx, ensure_xedit):
    """xLODGen is a renamed xEdit: copy the verified pinned executable under its documented name."""
    xedit = Path(ensure_xedit(ctx))
    target_dir = Path(ctx.tools) / "xlodgen"
    target = target_dir / "xLODGen.exe"
    target_dir.mkdir(parents=True, exist_ok=True)
    if not toolpins.matches("xlodgen", target):
        shutil.copy2(xedit, target)
    return toolpins.require("xlodgen", target)


MODULE_SELECTION = {"op": "click", "id": "btnOK", "name": "OK", "window": "Module Selection",
                    "optional": True, "timeout": 300}


def ui_steps(tool, preset, worldspaces):
    """Default UI Automation flow per tool; catalogue ui_* keys override each list.

    Control names come from the Delphi forms inside the DynDOLOD 3 Alpha-221 executables:
    frmModuleSelect (btnOK, title "Module Selection") opens first, then frmTexGen ("TexGen
    Options", button Start) or frmDynDOLOD ("DynDOLOD Wizard": CheckListWorlds and the
    ButtonLow/ButtonMedium/ButtonHigh preset buttons, which start the generation).
    """
    if tool == "dyndolod":
        select = [{"op": "check", "name": w, "state": True, "window": "DynDOLOD Wizard",
                   "optional": w != worldspaces[0], "timeout": 1800 if w == worldspaces[0] else 10}
                  for w in worldspaces]
        return {"setup_steps": [dict(MODULE_SELECTION)] + select,
                "start_steps": [{"op": "click", "id": "Button" + preset, "name": preset,
                                 "window": "DynDOLOD Wizard", "timeout": 600}],
                "finish_steps": [{"op": "click", "name": "Save and Exit",
                                  "fallbacks": ["Save & Exit", "Exit DynDOLOD"]}]}
    if tool == "xlodgen":
        select = [{"op": "check", "name": w, "state": True, "window": "LODGen Options",
                   "optional": w != worldspaces[0], "timeout": 1800 if w == worldspaces[0] else 10}
                  for w in worldspaces]
        return {"setup_steps": [dict(MODULE_SELECTION)] + select,
                "start_steps": [{"op": "click", "name": "Generate"}],
                "finish_steps": [{"op": "click", "name": "Save and Exit"}]}
    return {"setup_steps": [dict(MODULE_SELECTION)],
            "start_steps": [{"op": "click", "id": "Start", "name": "Start", "fallbacks": ["&Start"],
                             "window": "TexGen Options", "timeout": 1800}],
            "finish_steps": [{"op": "click", "name": "Exit"}]}


def _has_files(folder):
    try:
        return Path(folder).is_dir() and any(p.is_file() for p in Path(folder).rglob("*"))
    except OSError:
        return False


def produced_output_dir(tool):
    """The folder holding what the tool generated: the -o folder, else the tool's own default folder."""
    out = Path(tool["output_dir"])
    native = tool.get("native_output_dir")
    if not _has_files(out) and native and _has_files(native):
        return Path(native)
    return out


def build_lod_tools(ctx, automation, paths, work: Path, preset):
    """Ordered tool descriptions for texgen, xlodgen, dyndolod."""
    worldspaces = list(automation.get("worldspaces") or DEFAULT_WORLDSPACES)
    tools = []
    for key in LOD_TOOL_ORDER:
        default = DEFAULT_TOOLS[key]
        override = (automation.get("tools") or {}).get(key, {})
        exe = Path(paths[key])
        out = work / key
        flow = ui_steps(key, preset, worldspaces)
        for name in ("setup_steps", "start_steps", "finish_steps"):
            if isinstance(override.get("ui_" + name), list):
                flow[name] = override["ui_" + name]
        log_rel = override.get("log", default["log"])
        process = override.get("process")
        if not process:
            process = (f"{exe.stem}|{default['process']}"
                       if exe.stem.casefold() != default["process"].casefold()
                       else default["process"])
        tools.append({
            "key": key, "label": key, "exe": str(exe),
            "args": ["-sse", f'-o:{out}\\', f'-t:{work / "tmp"}\\'],
            "process": process,
            "title_regex": override.get("title_regex", default["title_regex"]),
            "error_pane": override.get("error_pane", default.get("error_pane", "")),
            "log_path": str(exe.parent / log_rel),
            "success_regex": override.get("success_regex", default["success_regex"]),
            "failure_regex": override.get("failure_regex", default["failure_regex"]),
            "timeout_seconds": int(override.get("timeout_seconds", default["timeout_seconds"])),
            "exit_wait_seconds": int(override.get("exit_wait_seconds", default.get("exit_wait_seconds", 60))),
            "idle_wait_seconds": int(automation.get("idle_wait_seconds", 1800)),
            "ui_timeout_seconds": int(override.get("ui_timeout_seconds", 600)),
            "output_dir": out, "output_mod": override.get("output_mod", default["output_mod"]),
            **flow})
        native_name = NATIVE_OUTPUT_DIRS.get(key)
        if native_name:
            native_dir = exe.parent / native_name
            tools[-1]["native_output_dir"] = native_dir
            tools[-1]["completion_ready"] = lambda d=native_dir, o=out: _has_files(d) or _has_files(o)
        if key in COMPLETION_DIALOGS:
            tools[-1]["completion_dialog"] = COMPLETION_DIALOGS[key]
        tools[-1]["allowed_switches"] = LOD_SWITCHES
        required = {"texgen": [TEXGEN_SUCCESS],
                    "dyndolod": [DYNDOLOD_PLUGINS_DONE] + [
                        rf"(?mi)^.*\bLODGen\S* generated object LOD for {re.escape(w)} successfully.*$"
                        for w in worldspaces]}.get(key, [])
        tools[-1]["final_log"] = {"required": required, "errors": LOD_LOG_ERRORS}
    return tools


def _reusable_tool_output(mods: Path, tool, fingerprint: str):
    """Return existing mod_name when its .modops-autogen.json matches this fingerprint and tool."""
    mod_name = resolve_output_mod(mods, tool["output_mod"])
    folder = mods / mod_name
    receipt_path = folder / ".modops-autogen.json"
    if not folder.is_dir() or not receipt_path.is_file():
        return None
    receipt = read_state(receipt_path)
    if (receipt.get("schema") != "modops.lod-auto.v1"
            or receipt.get("input_fingerprint") != fingerprint
            or receipt.get("tool") != tool["key"]):
        return None
    try:
        has_other = any(
            p.is_file() and p.name != ".modops-autogen.json"
            for p in folder.rglob("*")
        )
    except OSError:
        return None
    return mod_name if has_other else None


def autogen_lod(ctx, spec, hooks: Hooks, *, snapshot, restore, ensure_xedit, free_ram_gb=None,
                execute=True):
    """Generate TexGen, xLODGen and DynDOLOD output unattended. Returns a status dict."""
    automation = (spec or {}).get("automation") or {}
    if not automation.get("enabled"):
        return {"status": "DISABLED"}
    fingerprint = lod_fingerprint(ctx)
    mods = ctx.mo2 / "mods"
    state_path = ctx.profile_dir / "modops-lod-auto.json"
    state = read_state(state_path)
    xlod_state = (state.get("tools") or {}).get("xlodgen") or {}
    xlod_preserved = xlod_state.get("status") == "PRESERVED_PREBUILT"
    required_tools = [k for k in LOD_TOOL_ORDER if not (k == "xlodgen" and xlod_preserved)]
    present = all((mods / resolve_output_mod(mods, DEFAULT_TOOLS[k]["output_mod"])).is_dir()
                  for k in required_tools)
    if xlod_preserved:
        # A prebuilt terrain output that is not on disk is a missing link, never a complete chain.
        present = present and bool(xlod_state.get("mod")) and (mods / xlod_state["mod"]).is_dir()
    if (state.get("input_fingerprint") == fingerprint and present and state.get("status") == "CURRENT"
            and lod_chain_state(ctx, prebuilt_xlodgen=xlod_preserved)["complete"]):
        return {"status": "CURRENT", "fingerprint": fingerprint}
    if state.get("input_fingerprint") == fingerprint and state.get("status") in REJECTED_STATES:
        return {"status": "REJECTED", "fingerprint": fingerprint, "reason": state.get("reason")}
    all_entries = _catalogue_entries(ctx)
    entries = [e for e in all_entries
               if e.get("enabled", True) is not False and not e.get("profile_disabled")]
    preferred_standalone = _match_mod_folders(
        mods, entries, modid=DYNDOLOD_STANDALONE_MODID, name_pred=_is_dyndolod_standalone_entry)
    forced_mod = automation.get("standalone_mod")
    if forced_mod and (mods / forced_mod).is_dir():
        preferred_standalone = [mods / forced_mod] + [
            p for p in preferred_standalone if p.name.casefold() != str(forced_mod).casefold()]
    strict_match = bool(all_entries or forced_mod)
    tool_overrides = automation.get("tools") or {}
    paths, missing = {}, []
    for key in ("texgen", "dyndolod"):
        override_exe = (tool_overrides.get(key) or {}).get("exe")
        candidates = (override_exe,) if override_exe else TOOL_EXE_CANDIDATES[key]
        found = find_tool(mods, candidates, preferred_mods=preferred_standalone, strict=strict_match)
        if found:
            # An installed but unpinned TexGen/DynDOLOD build is refused, never run.
            paths[key] = toolpins.require(key, found)
        else:
            missing.append(override_exe or DEFAULT_TOOLS[key]["exe"])
    resources_entries = [e for e in entries if _is_dyndolod_resources_entry(e)]
    if resources_entries:
        resources_entries.sort(
            key=lambda e: _version_key(e.get("version", ""), e.get("name", "")), reverse=True)
        resources_folders = _match_mod_folders(
            mods, resources_entries, modid=DYNDOLOD_RESOURCES_MODID,
            name_pred=_is_dyndolod_resources_entry)
        modlist_file = ctx.profile_dir / "modlist.txt"
        enabled_set = {m.casefold() for m in enabled_mods(ctx.profile_dir)} if modlist_file.is_file() else None
        active_resources = (
            [f for f in resources_folders if f.name.casefold() in enabled_set]
            if enabled_set is not None else resources_folders
        )
        if not active_resources:
            missing.append(resources_entries[0].get("name", "DynDOLOD Resources"))
    if missing:
        return {"status": "WAITING_FOR_NEXUS_CLICK", "missing": missing,
                "note": "DynDOLOD Standalone and Resources are Nexus-only; the click page lists them"}
    if not execute:
        return {"status": "NEEDS_GENERATION", "fingerprint": fingerprint}
    paths["xlodgen"] = prepare_xlodgen(ctx, ensure_xedit)
    for key in ("texgen", "dyndolod"):
        paths[key] = toolpins.require(key, stage_standalone_tool(ctx, paths[key]), origin="staged copy")
    work = ctx.mo2 / "modops" / "autogen" / "lod"
    shutil.rmtree(work, ignore_errors=True)
    (work / "tmp").mkdir(parents=True, exist_ok=True)
    preset = choose_preset(automation, free_ram_gb)
    # A killed run leaves RUNNING behind; the next go disables a partial or mixed chain.
    write_state(state_path, {**state, "status": "RUNNING", "input_fingerprint": fingerprint})
    result = {"status": "RUNNING", "fingerprint": fingerprint, "preset": preset, "tools": {}}
    installed_snapshots = []
    dependents = lod_output_dependents(ctx)
    try:
        built = build_lod_tools(ctx, automation, paths, work, preset)
        skip_reasons = {}
        for tool in built:
            key = tool["key"]
            if key == "xlodgen" and not xlodgen_supports_terrain(tool["exe"]):
                existing_mod = resolve_output_mod(mods, tool["output_mod"])
                skip_reasons[key] = (
                    "PRESERVED_PREBUILT",
                    existing_mod if (mods / existing_mod).is_dir() else None,
                )
            else:
                reused_mod = _reusable_tool_output(mods, tool, fingerprint)
                if reused_mod is not None:
                    skip_reasons[key] = ("REUSED_CURRENT", reused_mod)
        for index, tool in enumerate(built):
            key = tool["key"]
            if key in skip_reasons:
                kind, mod_name = skip_reasons[key]
                if kind == "PRESERVED_PREBUILT":
                    result["tools"][key] = {
                        "status": "PRESERVED_PREBUILT",
                        "reason": "XEDIT_NO_TERRAIN_LOD",
                        "mod": mod_name,
                    }
                else:
                    register_fresh_output(ctx, mod_name, "lod", state_path, fingerprint)
                    result["tools"][key] = {
                        "evidence": "REUSED_CURRENT",
                        "mod": mod_name,
                        "reused": True,
                    }
                continue
            tool["output_dir"].mkdir(parents=True, exist_ok=True)
            # A leftover default output folder of the staged tool would be mistaken for this run.
            if tool.get("native_output_dir"):
                shutil.rmtree(tool["native_output_dir"], ignore_errors=True)
            # Tools that already regenerated (or are preserved/reused) keep their output visible;
            # the old output of this tool and of every later tool that will run is hidden from the VFS.
            pending = [t for t in built[index:] if t["key"] not in skip_reasons]
            with LodOutputsHidden(ctx.profile_dir, hidden_outputs(pending), dependents) as hidden:
                tool["hidden_outputs"] = list(hidden.hidden)
                evidence = run_gui_tool(hooks, tool, evidence_path=work / f"{key}-evidence.json")
            evidence["hidden_outputs"] = tool["hidden_outputs"]
            installed = install_output(
                ctx, snapshot, restore, produced_output_dir(tool),
                resolve_output_mod(mods, tool["output_mod"]),
                schema="modops.lod-auto.v1", fingerprint=fingerprint,
                extra={"tool": key, "preset": preset})
            installed_snapshots.append((installed["mod"], installed.get("snapshot")))
            result["tools"][key] = {"evidence": evidence["status"], **installed}
            register_fresh_output(ctx, installed["mod"], "lod", state_path, fingerprint)
        absent = [k for k in LOD_TOOL_ORDER if k not in result["tools"]]
        # A prebuilt terrain output counts only when its folder exists (mod is None otherwise).
        absent += [k for k, row in result["tools"].items()
                   if row.get("status") == "PRESERVED_PREBUILT" and not row.get("mod")]
        if absent:
            raise AutogenError("LOD_CHAIN_INCOMPLETE: missing " + ", ".join(sorted(set(absent))))
        prebuilt = (result["tools"].get("xlodgen") or {}).get("status") == "PRESERVED_PREBUILT"
        if not lod_chain_state(ctx, prebuilt_xlodgen=prebuilt)["complete"]:
            raise AutogenError("LOD_CHAIN_INCOMPLETE: outputs do not share one input fingerprint")
    except (AutogenError, OSError) as exc:
        # OSError includes a failed modlist restore: recorded, and repaired by restore_stale on
        # the next go. Autogen never fails go. A partial chain is never kept.
        result.update(status="FAILED", error=str(exc))
        result.update(rollback_lod_chain(ctx, restore, installed_snapshots))
        if getattr(exc, "ui_tree", None):
            result["ui_tree"] = exc.ui_tree
        write_state(state_path, {**result, "input_fingerprint": fingerprint})
        return result
    except BaseException:
        rollback_lod_chain(ctx, restore, installed_snapshots)
        write_state(state_path, state)
        raise
    result["status"] = "CURRENT"
    write_state(state_path, {**result, "input_fingerprint": fingerprint})
    return result


def rollback_lod_chain(ctx, restore, installed_snapshots):
    """Undo the outputs this run installed so a partial TexGen/xLODGen/DynDOLOD chain never stays.

    Snapshots are restored newest first, so the profile and every output folder return to their
    state before the first install of this run. Returns {"rolled_back": [...]} plus a
    rollback_error when a restore failed (the next run repairs or retries).
    """
    done, error = [], None
    for mod, snap in reversed(installed_snapshots):
        try:
            if snap:
                restore(Path(snap))
            done.append(mod)
        except Exception as exc:  # noqa: BLE001 - recorded, never masks the original failure
            error = error or f"{type(exc).__name__}: {exc}"
            print(f"[autogen] WARNING: LOD rollback of {mod} failed: {exc}")
    rows = getattr(ctx, "_autogen_fresh", None)
    if rows is not None:
        gone = {m.casefold() for m in done}
        rows[:] = [r for r in rows if str(r.get("mod", "")).casefold() not in gone]
    out = {"rolled_back": list(reversed(done))}
    if error:
        out["rollback_error"] = error
    return out


def lod_chain_state(ctx, prebuilt_xlodgen=None):
    """State of the three LOD output folders.

    Returns {"present", "missing", "mixed", "complete"}. A chain is complete only when all three
    folders exist and their .modops-autogen.json receipts share one input_fingerprint. A prebuilt
    xLODGen output (PRESERVED_PREBUILT) may carry its own receipt or none; it only has to exist.
    """
    mods = Path(ctx.mo2) / "mods"
    if prebuilt_xlodgen is None:
        state = read_state(Path(ctx.profile_dir) / "modops-lod-auto.json")
        prebuilt_xlodgen = ((state.get("tools") or {}).get("xlodgen") or {}).get(
            "status") == "PRESERVED_PREBUILT"
    present, missing, prints = [], [], []
    for key in LOD_TOOL_ORDER:
        name = resolve_output_mod(mods, DEFAULT_TOOLS[key]["output_mod"])
        folder = mods / name
        if not folder.is_dir():
            missing.append(name)
            continue
        present.append(name)
        receipt = read_state(folder / ".modops-autogen.json")
        if key == "xlodgen" and (prebuilt_xlodgen or not receipt):
            continue
        # An output without a modops.lod-auto.v1 receipt is legacy and compatible.
        if receipt.get("schema") == "modops.lod-auto.v1":
            prints.append(receipt.get("input_fingerprint"))
    mixed = len(set(prints)) > 1
    return {"present": present, "missing": missing, "mixed": mixed,
            "complete": not missing and not mixed}


def disable_partial_lod_chain(ctx):
    """Disable and quarantine every LOD output of a partial or mixed chain; drop its plugins.

    The quarantine is the same durable rule write_profile honours, so the next go cannot re-enable
    the folders. A complete chain (or no output at all) is left alone. Returns the disabled names.
    """
    state = lod_chain_state(ctx)
    if not state["present"] or state["complete"]:
        return []
    mods = Path(ctx.mo2) / "mods"
    plugin_names = set()
    for mod in state["present"]:
        disable_output(ctx, mod)
        plugin_names.update(p.name.casefold() for p in _plugins(mods / mod))
    quarantine_outputs(ctx, state["present"])
    plugins = Path(ctx.profile_dir) / "plugins.txt"
    try:
        lines = plugins.read_text(encoding="utf-8-sig").splitlines()
    except OSError:
        return list(state["present"])
    kept = [line for line in lines if line.lstrip("*").strip().casefold() not in plugin_names]
    if kept != lines:
        tmp = plugins.with_name(plugins.name + ".tmp")
        tmp.write_text("\n".join(kept) + "\n", encoding="utf-8", newline="\n")
        os.replace(tmp, plugins)
    return list(state["present"])


# EasyNPC -----------------------------------------------------------------------------

# EasyNPC 0.9.6 CLI switches (inspected from EasyNPC.exe): -d/--debug, --force-intro,
# -g/--game, -p/--game-path, -m/--mo2-exe, -z/--post-build, -r/--report-path,
# --vortex-manifest. There is no headless build or -o output switch. The log marks a plugin
# that Mutagen cannot analyse (e.g. strings length mismatch) as "[ERR] Analysis failed for X";
# the build carries on, so only other [ERR] lines count as failure (run 20261124-120448).
EASYNPC_DEFAULTS = {
    "exe": "EasyNPC.exe", "process": "EasyNPC", "title_regex": "EasyNPC",
    "output_mod": "EasyNPC Output", "log": "EasyNPC.log",
    "args": [],
    "ui_timeout_seconds": 300,
    "success_regex": (
        r"(?m)^.*(?:\b(Build|Merge) (complete|finished|done)\b|All tasks completed).*$"
    ),
    "failure_regex": (
        r"(?mi)^.*(?:\[ERR\](?! Analysis failed for )|\[FTL\]|\b(fatal|unhandled exception|Faulted)\b"
        r"|cannot complete|failed to complete(?: or cancel)?|Unexpected error during build"
        r"|Exception was not handled).*$"
    ),
    "timeout_seconds": 5400,
    "setup_steps": [
        {"op": "click", "id": "IgnoreButton", "name": "Proceed Anyway", "optional": True, "timeout": 10},
        {"op": "click", "id": "WelcomeDoneButton", "name": "I'm Done", "optional": True, "timeout": 10},
        {"op": "click", "id": "ConfirmLoad", "name": "OK", "optional": True, "timeout": 180},
        {"op": "click", "id": "ContinueButton", "name": "Continue to Profile", "optional": True, "timeout": 15},
        {"op": "click", "name": "Build", "optional": True, "timeout": 60},
    ],
    "start_steps": [
        {"op": "click", "id": "BuildButton", "name": "Build", "fallbacks": ["Build Anyway"]},
    ],
    "finish_steps": [
        {"op": "close"},
    ],
}


def lstring_repair_rows(ctx):
    """Name and content hash of every plugin in the enabled lstring repair overlay (T42)."""
    from modops_lstring import OVERLAY_MOD
    if OVERLAY_MOD.casefold() not in {m.casefold() for m in enabled_mods(ctx.profile_dir)}:
        return []
    folder = ctx.mo2 / "mods" / OVERLAY_MOD
    rows = []
    for plugin in _plugins(folder):
        try:
            digest = hashlib.sha256(plugin.read_bytes()).hexdigest()
        except OSError:
            digest = "unreadable"
        rows.append([plugin.name, digest])
    return rows


def easynpc_fingerprint(ctx):
    """EasyNPC input fingerprint: the enabled plugin set plus the exact lstring repair outputs, so a
    repair of the plugins EasyNPC failed to analyse allows exactly one new attempt. Without a
    repair overlay it equals the plugin fingerprint."""
    base = plugin_fingerprint(ctx, skip=lambda n: bool(OUTPUT_RE.match(n)) or n.casefold().startswith(
        ("easynpc", "modops - cht fill", "modops - conflict patch", "modops - face forward")))
    repair = lstring_repair_rows(ctx)
    return sha256_text([base, repair]) if repair else base


def _easynpc_app_dir(local_appdata=None):
    if local_appdata is not None:
        base = Path(local_appdata)
        if base.name.casefold() == "easynpc" or (base / "Settings.json").is_file():
            return base
        return base / "EasyNPC"
    env_dir = os.environ.get("LOCALAPPDATA")
    return (Path(env_dir) / "EasyNPC") if env_dir else None


def _easynpc_mod_roots(mods_dir: Path, app_dir):
    roots = []
    seen = set()
    if mods_dir.is_dir():
        roots.append(mods_dir)
        seen.add(str(mods_dir.resolve()).casefold())
    if app_dir is not None:
        settings_path = app_dir / "Settings.json"
        if settings_path.is_file():
            try:
                settings = json.loads(settings_path.read_text(encoding="utf-8-sig"))
            except (OSError, ValueError):
                settings = {}
            custom = settings.get("modRootDirectory") if isinstance(settings, dict) else None
            if isinstance(custom, str) and custom.strip():
                custom_path = Path(custom.strip())
                if custom_path.is_dir():
                    key = str(custom_path.resolve()).casefold()
                    if key not in seen:
                        roots.append(custom_path)
                        seen.add(key)
    return roots


def _easynpc_log_resolver(exe_dir: Path, cfg_log: str, started_wall: float, app_dir=None):
    """Return the active EasyNPC log path: local file if present, else newest %LOCALAPPDATA%/EasyNPC/Log_*.txt."""
    direct = exe_dir / cfg_log

    def resolve():
        if direct.is_file():
            return direct
        if app_dir is not None and app_dir.is_dir():
            candidates = sorted(
                (p for p in app_dir.glob("Log_*.txt") if p.is_file() and p.stat().st_mtime >= started_wall - 2),
                key=lambda p: p.stat().st_mtime,
            )
            if candidates:
                return candidates[-1]
        return direct

    return resolve


def _collect_easynpc_output(roots, out_dir: Path, output_mod: str, started_wall: float):
    """Use out_dir if populated by a test seam, else stage a fresh EasyNPC output folder."""
    if out_dir.is_dir() and any(p.is_file() for p in out_dir.rglob("*")):
        return out_dir, None
    candidates = []
    for root in roots:
        if not root.is_dir():
            continue
        for folder in root.iterdir():
            if not folder.is_dir() or folder.is_symlink() or folder.name.casefold() == output_mod.casefold():
                continue
            info = folder / "build_info.json"
            esp = folder / "NPC Appearances Merged.esp"
            if not (info.is_file() or esp.is_file()):
                continue
            if not folder.name.casefold().startswith("npc merge ") and not info.is_file():
                continue
            marker = info if info.is_file() else esp
            if marker.stat().st_mtime < started_wall - 2 and folder.stat().st_mtime < started_wall - 2:
                continue
            fresh_files = [p for p in folder.rglob("*") if p.is_file() and p.stat().st_mtime >= started_wall - 2]
            if not fresh_files:
                continue
            candidates.append((max(p.stat().st_mtime for p in fresh_files), folder))
    if not candidates:
        return out_dir, None
    _, src = max(candidates, key=lambda item: item[0])
    shutil.rmtree(out_dir, ignore_errors=True)
    shutil.copytree(src, out_dir)
    return out_dir, src


def autogen_easynpc(ctx, spec, hooks: Hooks, *, snapshot, restore, execute=True):
    """Regenerate EasyNPC Output only when its inputs changed."""
    spec = spec or {}
    if not spec.get("enabled"):
        return {"status": "DISABLED"}
    mods = ctx.mo2 / "mods"
    fingerprint = easynpc_fingerprint(ctx)
    state_path = ctx.profile_dir / "modops-easynpc-auto.json"
    state = read_state(state_path)
    output_mod = resolve_output_mod(mods, spec.get("output_mod", EASYNPC_DEFAULTS["output_mod"]))
    # The profile state and the output folder are restored independently (a go failure rolls the
    # profile back but keeps the output): CURRENT also needs the output's receipt to name these
    # inputs, else the state describes another build and EasyNPC runs again. A foreign edit of a
    # CURRENT output keeps its receipt and is left to the generator ownership check.
    if state.get("input_fingerprint") == fingerprint and state.get("status") == "CURRENT" \
            and (mods / output_mod).is_dir() and (state.get("assessment") or {}).get("complete") is True \
            and read_state(mods / output_mod / ".modops-autogen.json").get("input_fingerprint") == fingerprint:
        return {"status": "CURRENT", "fingerprint": fingerprint}
    # A build already judged incomplete or crashing for these exact inputs is not repeated;
    # a changed plugin set changes the fingerprint and allows a new attempt.
    if state.get("input_fingerprint") == fingerprint and (
            state.get("status") in REJECTED_STATES
            or (state.get("status") == "FAILED"
                and str(state.get("error", "")).startswith("OUTPUT_INCOMPLETE"))):
        disabled = _disable_installed_output(ctx, mods, output_mod)
        return {"status": "REJECTED", "fingerprint": fingerprint,
                "reason": state.get("reason") or state.get("error"), "disabled": disabled}
    exe = None
    for root in (ctx.mo2 / "tools", mods):
        exe = find_tool(root, spec.get("exe", EASYNPC_DEFAULTS["exe"])) if root.is_dir() else None
        if exe:
            break
    if exe is None:
        disabled = _disable_mismatched_output(ctx, mods, output_mod)
        return {"status": "TOOL_MISSING", "note": "EasyNPC executable not found under MO2 tools or mods",
                "disabled": disabled}
    toolpins.require("easynpc", exe)
    toolpins.check_dotnet("easynpc", exe)
    if not execute:
        disabled = _disable_mismatched_output(ctx, mods, output_mod)
        return {"status": "NEEDS_GENERATION", "fingerprint": fingerprint, "disabled": disabled}
    work = ctx.mo2 / "modops" / "autogen" / "easynpc"
    shutil.rmtree(work, ignore_errors=True)
    out = work / "output"
    out.mkdir(parents=True, exist_ok=True)
    cfg = dict(EASYNPC_DEFAULTS, **{k: v for k, v in spec.items() if k in EASYNPC_DEFAULTS})
    started_wall = time.time()
    app_dir = _easynpc_app_dir(spec.get("local_appdata"))
    log_resolver = _easynpc_log_resolver(exe.parent, cfg["log"], started_wall, app_dir=app_dir)
    roots = _easynpc_mod_roots(mods, app_dir)
    tool = {"label": "easynpc", "exe": str(exe), "args": list(cfg.get("args", [])),
            "process": cfg["process"], "title_regex": cfg["title_regex"],
            "ui_timeout_seconds": int(cfg.get("ui_timeout_seconds", 300)),
            "setup_steps": cfg["setup_steps"], "start_steps": cfg["start_steps"],
            "finish_steps": cfg["finish_steps"], "log_path": log_resolver,
            "success_regex": cfg["success_regex"], "failure_regex": cfg["failure_regex"],
            "timeout_seconds": int(cfg["timeout_seconds"]),
            "idle_wait_seconds": int(spec.get("idle_wait_seconds", 1800))}
    result = {"status": "RUNNING", "fingerprint": fingerprint}
    try:
        evidence = run_gui_tool(hooks, tool, evidence_path=work / "evidence.json")
        log_text = hooks.read_text(log_resolver())
        if re.search(cfg["failure_regex"], log_text, re.M):
            raise AutogenError("GENERATION_FAILURE: easynpc: error or fault recorded in log")
        produced, staged_src = _collect_easynpc_output(roots, out, output_mod, started_wall)
        if not produced.is_dir() or not any(p.is_file() for p in produced.rglob("*")):
            raise AutogenError("OUTPUT_EMPTY: easynpc produced no fresh output")
        from modops_easynpc_check import assess_output
        assessment = assess_output(produced, log_text, context=_face_context(ctx, output_mod))
        write_state(work / "assessment.json", assessment)
        result["assessment"] = assessment
        if not assessment["complete"]:
            if staged_src is not None and staged_src.is_dir():
                shutil.rmtree(staged_src, ignore_errors=True)
            from modops_easynpc_check import malformed_sources
            assessment["malformed_sources"] = {
                k: [list(v) for v in rows] for k, rows in
                malformed_sources(mods, assessment.get("failed_plugins", [])).items()}
            write_state(work / "assessment.json", assessment)
            raise AutogenError("OUTPUT_INCOMPLETE: easynpc: " + "; ".join(assessment["problems"]))
        installed = install_output(ctx, snapshot, restore, produced, output_mod,
                                   schema="modops.easynpc-auto.v1", fingerprint=fingerprint,
                                   extra={"assessment": assessment})
        register_fresh_output(ctx, output_mod, "easynpc", state_path, fingerprint)
        if staged_src is not None and staged_src.is_dir():
            if mods.is_dir() and staged_src.parent.resolve() == mods.resolve():
                snapshot(ctx, mods=[staged_src.name])
                shutil.rmtree(staged_src, ignore_errors=True)
            else:
                backup_base = getattr(ctx, "backup", None)
                if backup_base:
                    dest = Path(backup_base) / f"easynpc-staged-{int(started_wall)}" / staged_src.name
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(staged_src), str(dest))
        result.update(status="CURRENT", evidence=evidence["status"], **installed)
    except AutogenError as exc:
        result.update(status="FAILED", error=str(exc))
        if getattr(exc, "ui_tree", None):
            result["ui_tree"] = exc.ui_tree
        # Any failed regeneration (not only a rejected build) leaves the earlier output in place;
        # it stays enabled only when its receipt proves a complete build with these files.
        result["disabled"] = _disable_installed_output(ctx, mods, output_mod)
    write_state(state_path, {**result, "input_fingerprint": fingerprint})
    return result


def _face_context(ctx, output_mod):
    """Load-order inputs of the EasyNPC face check; None without a profile load order."""
    if not (Path(ctx.profile_dir) / "modlist.txt").is_file():
        return None
    from modops_conflicts import ordered_mods, read_plugin_list
    game = getattr(ctx, "game", None)
    names = read_plugin_list(Path(ctx.profile_dir) / "plugins.txt", active_only=True)
    return {"mods_dir": ctx.mo2 / "mods", "mods_lowest_first": ordered_mods(ctx.profile_dir),
            "game_data": (Path(game) / "Data") if game else None,
            "plugin_names": names or None, "output_mod": output_mod,
            "implicit_plugins": implicit_plugins(ctx)}


def implicit_plugins(ctx):
    """Implicit game plugins in engine order (base five, then Skyrim.ccc creations; see
    modops.implicit_game_plugins)."""
    try:
        from modops import implicit_game_plugins
        return implicit_game_plugins(ctx)
    except (AttributeError, OSError, TypeError):
        from modops_conflicts import BASE_PLUGINS
        return list(BASE_PLUGINS)


def _disable_installed_output(ctx, mods, output_mod):
    """Never keep an earlier output enabled unless its receipt proves a complete build whose files
    are the ones on disk (a partial rollback can leave an older plugin next to a newer receipt)."""
    folder = mods / output_mod
    if not folder.is_dir() or getattr(ctx, "dry", False):
        return False
    receipt = _read_install_receipt(folder) or read_state(folder / ".modops-autogen.json")
    if (receipt.get("assessment") or {}).get("complete") is True and receipt_files_match(folder, receipt):
        return False
    quarantine_outputs(ctx, [output_mod])
    return disable_output(ctx, output_mod)


def _disable_mismatched_output(ctx, mods, output_mod):
    """Disable an output whose generator receipt names other files than the ones on disk (the
    paths that return before a regeneration: the ownership check would fail go on it anyway)."""
    folder = mods / output_mod
    if not folder.is_dir() or getattr(ctx, "dry", False):
        return False
    receipt = read_state(folder / ".modops-autogen.json")
    if not receipt.get("files") or receipt_files_match(folder, receipt):
        return False
    quarantine_outputs(ctx, [output_mod])
    return disable_output(ctx, output_mod)


def receipt_files_match(folder, receipt):
    """True when every file the receipt hashes exists under `folder` with that sha256."""
    files = receipt.get("files") if isinstance(receipt, dict) else None
    if not isinstance(files, dict) or not files:
        return False
    for rel, digest in files.items():
        path = Path(folder).joinpath(*str(rel).split("/"))
        try:
            if not path.is_file() or hashlib_sha256(path) != str(digest).casefold():
                return False
        except OSError:
            return False
    return True


# HIMBO BodySlide ---------------------------------------------------------------------

BODY_PARTS = ("SliderPresets", "SliderGroups", "SliderSets")
BODYSLIDE_TREE_PARTS = ("SliderSets", "SliderGroups", "SliderPresets", "ShapeData", "SliderCategories")


def _xml_names(folder: Path, tag, *, pattern="*.xml"):
    import xml.etree.ElementTree as ET
    names = []
    if not folder.is_dir():
        return names
    for file in sorted(folder.glob(pattern)):
        try:
            root = ET.parse(file).getroot()
        except (ET.ParseError, OSError):
            continue
        names += [(file.name, node.attrib["name"]) for node in root.iter()
                  if node.tag == tag and node.attrib.get("name")]
    return names


def _himbo_candidate_mods(ctx, body):
    """Ordered unique mod names (lowest priority first) to scan for HIMBO files."""
    mods_dir = ctx.mo2 / "mods"
    output_mod = str(body.get("output_mod", "")).casefold()
    candidates = []
    seen = set()

    def add(name):
        key = str(name).casefold()
        if not key or key == output_mod or OUTPUT_RE.match(name) or key in seen:
            return
        if (mods_dir / name).is_dir():
            seen.add(key)
            candidates.append(name)

    if (ctx.profile_dir / "modlist.txt").is_file():
        from modops_conflicts import ordered_mods
        ordered = ordered_mods(ctx.profile_dir)
        ordered_keys = {m.casefold() for m in ordered}
        for name in body.get("source_mods", ()):
            if str(name).casefold() not in ordered_keys:
                add(name)
        for name in ordered:
            if (mods_dir / name / "CalienteTools" / "BodySlide").is_dir():
                add(name)
    else:
        for name in body.get("source_mods", ()):
            add(name)
        if mods_dir.is_dir():
            for folder in sorted(p for p in mods_dir.iterdir() if p.is_dir() and not p.is_symlink()):
                if (folder / "CalienteTools" / "BodySlide").is_dir():
                    add(folder.name)
    return candidates


def resolve_himbo(ctx, body, himbo):
    """Pick the HIMBO preset, male groups and effective source_mods (lowest priority first).

    Order: the preset recorded in BodySlide Config.xml or BodySlide.xml (LastPreset),
    then the preset named in a built output's metadata, then the documented default
    preference list. Scans SliderPresets, SliderGroups and SliderSets in lowest-priority
    first order so higher-priority mods override lower-priority ones when staged.
    Requires 'himbo' in group names; when ksa_only is True, requires KSA groups and
    records NOT_APPLICABLE when HIMBO has no KSA groups.
    """
    presets, groups, sets = [], [], []
    candidate_mods = _himbo_candidate_mods(ctx, body)
    base_keys = {str(s).casefold() for s in body.get("source_mods", ())}
    discovered_sources = []
    for mod in candidate_mods:
        root = ctx.mo2 / "mods" / mod / "CalienteTools" / "BodySlide"
        mod_presets = _xml_names(root / "SliderPresets", "Preset")
        mod_groups = _xml_names(root / "SliderGroups", "Group")
        mod_sets = _xml_names(root / "SliderSets", "SliderSet", pattern="*.osp")
        presets += mod_presets
        groups += mod_groups
        sets += mod_sets
        has_himbo = (
            "himbo" in mod.casefold()
            or any("himbo" in f.casefold() or "himbo" in n.casefold()
                   for f, n in mod_presets + mod_groups + mod_sets)
        )
        if mod.casefold() in base_keys or (has_himbo and any(
                (root / part).is_dir() and any((root / part).iterdir()) for part in BODYSLIDE_TREE_PARTS)):
            discovered_sources.append(mod)
    for name in body.get("source_mods", ()):
        if name.casefold() not in {s.casefold() for s in discovered_sources}:
            discovered_sources.insert(0, name)
    preset_names = {name for _, name in presets}
    himbo_presets = [n for f, n in presets if "himbo" in f.casefold() or "himbo" in n.casefold()]
    recorded = None
    tool_root = ctx.mo2 / "mods" / body["tool_mod"] / "CalienteTools" / "BodySlide"
    for config in (tool_root / "Config.xml", tool_root / "BodySlide.xml"):
        try:
            text = config.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        match = re.search(r"<(?:LastPreset|SelectedPreset)>([^<]+)</", text)
        if match and match.group(1).strip() in preset_names and "himbo" in match.group(1).casefold():
            recorded = match.group(1).strip()
            break
    source = "config" if recorded else None
    chosen = recorded
    if not chosen:
        meta = ctx.mo2 / "mods" / body["output_mod"]
        for receipt in sorted(meta.glob(".modops-bodyslide-*.json")):
            try:
                value = json.loads(receipt.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            name = value.get("preset") if isinstance(value, dict) else None
            if name in himbo_presets:
                chosen, source = name, "output-metadata"
                break
    if not chosen:
        for wanted in himbo.get("preset_preferences", ["HIMBO"]):
            for name in himbo_presets:
                if name.casefold() == str(wanted).casefold():
                    chosen, source = name, "documented-default"
                    break
            if chosen:
                break
    if not chosen and himbo_presets:
        chosen, source = himbo_presets[0], "first-himbo-preset"
    himbo_groups = sorted({n for _, n in groups if re.search(r"(?i)himbo", n)})
    ksa_groups = sorted({n for n in himbo_groups if re.search(r"(?i)\bksa\b", n)})
    if himbo.get("ksa_only"):
        if not ksa_groups:
            return {"status": "NOT_APPLICABLE", "reason": "HIMBO ships no KSA groups"}
        wanted_groups = ksa_groups
    else:
        wanted_groups = himbo_groups
    if not chosen or not wanted_groups:
        return {"status": "UNRESOLVED", "reason": "no HIMBO preset or group in the source mods"}
    return {"status": "OK", "preset": chosen, "groups": wanted_groups,
            "source": source, "source_mods": discovered_sources}


def run_himbo(ctx, body, himbo, *, run_bodyslide, runner=None):
    """Build the missing HIMBO groups through the existing merge_missing path."""
    if not isinstance(himbo, dict) or not himbo.get("enabled"):
        return {"status": "DISABLED"}
    picked = resolve_himbo(ctx, body, himbo)
    if picked["status"] == "NOT_APPLICABLE":
        return {"status": "NOT_APPLICABLE", "reason": picked["reason"]}
    if picked["status"] != "OK":
        return {"status": "UNVERIFIED", "reason": picked["reason"]}
    config = dict(body,
                  source_mods=picked.get("source_mods", body["source_mods"]),
                  preset=picked["preset"], groups=picked["groups"], merge_missing=True,
                  receipt=himbo.get("receipt", ".modops-bodyslide-additions-himbo.json"))
    try:
        result = run_bodyslide(ctx, config, execute=True, publish=True, runner=runner)
    except ValueError as exc:
        return {"status": "UNVERIFIED", "reason": str(exc)}
    return dict(result, preset=picked["preset"], groups=picked["groups"], source=picked["source"])


# Grass -------------------------------------------------------------------------------

GRASS_READY = ("PASS", "ALREADY_DONE", "PREGENERATED", "CACHE_CLAIMED", "VERIFIED")


def grass_after_verify(ctx, scale, hooks: Hooks, *, grass_precache, fingerprint):
    """Run the grass precache once per input fingerprint after verify passed.

    Never raises: a failure is recorded and play stays possible.
    """
    if not scale.get("grass_precache", False):
        return {"status": "DISABLED"}
    state_path = ctx.profile_dir / "modops-grass-auto.json"
    state = read_state(state_path)
    try:
        current = grass_precache(ctx, execute=False)
    except Exception as exc:  # noqa: BLE001 - evidence only, never blocks play
        return {"status": "SKIPPED", "reason": f"{type(exc).__name__}: {exc}",
                "error": f"{type(exc).__name__}: {exc}"}
    if current.get("status") in GRASS_READY:
        return {"status": "CURRENT", "cache": current.get("status")}
    if current.get("status") not in ("NEEDS_PRECACHE", "NEEDS_CONSUMER_CONFIG"):
        return {"status": "SKIPPED", "reason": str(current.get("status"))}
    if state.get("fingerprint") == fingerprint and state.get("status") == "FAILED":
        return {"status": "ALREADY_TRIED", "previous": "FAILED"}
    # A DONE receipt whose cache is no longer ready (or no longer loaded) is not a pass: the cache
    # is rebuilt or re-claimed once; a failed retry is recorded as FAILED and not repeated.
    retried = state.get("fingerprint") == fingerprint and state.get("status") == "DONE"
    budget = int(scale.get("grass_timeout_seconds", 10800))
    result = {"fingerprint": fingerprint, "budget_seconds": budget}
    if retried:
        result["retry_of_done"] = str(current.get("status"))
    try:
        guard(hooks, "grass precache", idle_wait_seconds=int(scale.get("grass_idle_wait_seconds", 1800)))
        outcome = grass_precache(ctx, execute=True, timeout_seconds=budget)
        result.update(status="DONE", cache=outcome.get("status"))
    except Exception as exc:  # noqa: BLE001
        result.update(status="FAILED", error=f"{type(exc).__name__}: {exc}")
    write_state(state_path, result)
    return result

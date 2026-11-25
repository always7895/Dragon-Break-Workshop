"""Pandora patch activation and post-generation verification.

Pandora keeps one flag per behavior patch in Pandora_Engine/ActiveMods.json. The
pinned release has no command-line option to choose patches (only --auto_run,
--auto_close, --output, --tesv and --skyrim_debug64), so the toolkit writes the
file before each run. Patches shipped by an enabled non-Pandora mod are always
active. Patches built into Pandora follow the Nemesis "auto" rule of their
info.ini (activate when that plugin or file is present) or an explicit entry in
the catalogue "pandora_patches" block. After generation every active patch with a
verify rule must leave its mark in the output graphs, otherwise PANDORA_PATCH_MISSING.

Pandora writes only the "character" project to the --output folder. Creature
projects (giant) and the first-person files are written through the MO2 virtual
file system into MO2's overwrite folder, so adopt_overwrite_outputs() moves those
fresh .hkx files into the output mod before verification.

Pandora also rewrites files that already exist in a source mod in place (the VFS
writes through to the winning mod folder). snapshot_meshes() records them before
the run; relocate_in_place() moves the changed bytes into the output mod and
restores the original from the archive (ArchiveOriginals). find_leaked() and
recover_leaked() repair damage left by an earlier run.
"""
from __future__ import annotations

import configparser
import copy
import hashlib
import json
import os
import shutil
import tempfile
from pathlib import Path

PANDORA_BASE_PREFIX = "pandora behaviour engine"
ACTIVE_FILE = Path("Pandora_Engine") / "ActiveMods.json"
# Folders of a patch that do not name a behavior graph.
NON_GRAPH_DIRS = {"animationdatasinglefile", "defaultfemale", "defaultmale", "_1stperson"}
ENGINE_DIRS = ("Nemesis_Engine", "Pandora_Engine")


class PandoraPatchMissing(RuntimeError):
    """A patch marked active left no trace in the generated graphs."""


def _read_info(path: Path) -> dict:
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    try:
        parser.read_string("[i]\n" + path.read_text(encoding="utf-8-sig", errors="replace"))
    except configparser.Error:
        return {}
    return {k.casefold(): v.strip() for k, v in parser["i"].items()}


def discover_patches(mods_dir: Path, enabled_mods):
    """Return {code: patch} for every Pandora/Nemesis patch folder of an enabled mod."""
    patches = {}
    for mod in enabled_mods:
        for engine in ENGINE_DIRS:
            root = mods_dir / mod / engine / "mod"
            if not root.is_dir():
                continue
            for folder in sorted(p for p in root.iterdir() if p.is_dir()):
                code = folder.name.casefold()
                builtin = mod.casefold().startswith(PANDORA_BASE_PREFIX)
                if builtin and code in patches and not patches[code]["builtin"]:
                    # One code, one patch: a copy shipped by an enabled mod (TK Dodge RE's
                    # tkuc) wins over the same-code Pandora built-in, whatever the mod
                    # order, so the code is active once and never twice.
                    continue
                info = _read_info(folder / "info.ini") if (folder / "info.ini").is_file() else {}
                graphs = sorted(d.name.casefold() for d in folder.iterdir()
                                if d.is_dir() and d.name.casefold() not in NON_GRAPH_DIRS)
                patches[code] = {
                    "code": code, "mod": mod, "name": info.get("name", code),
                    "auto": info.get("auto", ""), "hidden": info.get("hidden", "").casefold() == "true",
                    "builtin": builtin,
                    "graphs": graphs, "folder": str(folder),
                }
    return patches


def _auto_satisfied(auto, plugins, file_exists):
    value = (auto or "").strip()
    if not value or value.casefold() == "null":
        return False
    low = value.casefold()
    if low.endswith((".esp", ".esm", ".esl")):
        return low in plugins
    return bool(file_exists(value.replace("\\", "/")))


def desired_active(patches, spec, plugins, file_exists):
    """Return ({code: reason}, [codes forced off]) for the patches that must be active."""
    spec = spec or {}
    activate = {str(c).casefold() for c in spec.get("activate", [])}
    deactivate = {str(c).casefold() for c in spec.get("deactivate", [])}
    plugins = {str(p).casefold() for p in plugins}
    chosen = {}
    for code, patch in sorted(patches.items()):
        if code in deactivate or patch["hidden"]:
            continue
        if not patch["builtin"]:
            chosen[code] = "shipped by " + patch["mod"]
        elif code in activate:
            chosen[code] = "catalogue pandora_patches.activate"
        elif _auto_satisfied(patch["auto"], plugins, file_exists):
            chosen[code] = "auto condition present: " + patch["auto"]
    return chosen, sorted(deactivate & set(patches))


def check_spec(plan, spec):
    """Offline sanity check of every active patch before Pandora runs.

    Each active patch needs a verify rule or an explicit "no_check" reason. A
    graph named by a rule must be a graph folder of that very patch, so a wrong
    assumption fails here (cheap) and not after a 30 minute generation. Returns
    (errors, unchecked): errors are rules contradicting the patch files,
    unchecked are active patches without any rule (reported, not fatal).
    """
    rules = {str(c).casefold(): v for c, v in ((spec or {}).get("verify") or {}).items()}
    errors, unchecked = [], []
    for code in plan["active"]:
        rule = rules.get(code)
        if not isinstance(rule, dict):
            unchecked.append(code)
            continue
        wanted = [str(g).casefold() for g in rule.get("graphs", [])]
        keys = rule.get("key_strings", [])
        if not (wanted or keys or rule.get("no_check")):
            errors.append(f"{code}: verify rule has no graphs, key_strings or no_check reason")
        patch = (plan.get("patches") or {}).get(code)
        if patch is not None:
            errors += [f"{code}: graph {g} is not a graph folder of the patch {patch['graphs']}"
                       for g in wanted if g not in patch["graphs"]]
    return errors, unchecked


def adopt_overwrite_outputs(overwrite: Path, output: Path):
    """Move the .hkx files Pandora wrote through the MO2 VFS into the output mod.

    Called right after a Pandora run, when stale overwrite behaviors are already
    removed, so every actors .hkx in overwrite belongs to this run.
    """
    moved = []
    root = overwrite / "meshes" / "actors"
    if not root.is_dir():
        return moved
    for path in sorted(root.rglob("*.hkx")):
        if path.is_symlink() or not path.is_file():
            continue
        rel = path.relative_to(overwrite)
        target = output / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        os.replace(path, target)
        moved.append(rel.as_posix())
    for directory in sorted([p for p in root.rglob("*") if p.is_dir()] + [root],
                            key=lambda p: len(p.parts), reverse=True):
        try:
            directory.rmdir()
        except OSError:
            pass
    return moved


def merge_active_mods(existing, codes, off=()):
    """Merge into an ActiveMods.json list; unknown codes get the next priority."""
    rows = [dict(r) for r in existing if isinstance(r, dict) and "code" in r]
    seen = {r["code"].casefold(): r for r in rows}
    top = max([int(r.get("priority", 0)) for r in rows] + [0])
    for code in sorted(codes):
        row = seen.get(code)
        if row is None:
            top += 1
            row = {"code": code, "active": True, "priority": top}
            rows.append(row)
            seen[code] = row
        row["active"] = True
    for code in off:
        if code in seen:
            seen[code]["active"] = False
    return rows


def active_set(rows):
    return sorted(r["code"].casefold() for r in rows if r.get("active"))


def prepare_active_mods(output: Path, mods_dir: Path, enabled_mods, plugins, spec, dry=False):
    """Write ActiveMods.json for the next run. Return the plan used in the receipt."""
    patches = discover_patches(mods_dir, enabled_mods)

    def file_exists(rel):
        return any((mods_dir / m / rel).is_file() for m in enabled_mods)

    chosen, off = desired_active(patches, spec, plugins, file_exists)
    path = output / ACTIVE_FILE
    try:
        existing = json.loads(path.read_text(encoding="utf-8-sig")) if path.is_file() else []
    except (OSError, ValueError):
        existing = []
    if not isinstance(existing, list):
        existing = []
    rows = merge_active_mods(existing, chosen, off)
    changed = rows != existing
    if changed and not dry:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8", newline="\n")
        os.replace(tmp, path)
    return {"active": active_set(rows), "chosen": chosen, "changed": changed,
            "patches": {c: patches[c] for c in active_set(rows) if c in patches}}


def verify_output(output: Path, plan, spec):
    """Raise PandoraPatchMissing unless each verified active patch shows up.

    The catalogue "pandora_patches.verify" block names, per patch code, the
    output graphs that must exist ("graphs", file stem) and strings that must
    occur in at least one output graph ("key_strings"). Only active patches are
    checked; an inactive patch is never claimed.
    """
    spec = spec or {}
    meshes = output / "meshes"
    graphs = {}
    if meshes.is_dir():
        for p in meshes.rglob("*"):
            if p.is_file() and p.suffix.casefold() in (".hkx", ".xml"):
                graphs.setdefault(p.stem.casefold(), []).append(p)
    rules = {str(c).casefold(): v for c, v in (spec.get("verify") or {}).items()}
    missing, blobs = [], {}
    try:
        saved = json.loads((output / ACTIVE_FILE).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        saved = None
    if isinstance(saved, list):
        now = set(active_set(saved))
        missing += [f"{c}: not active in ActiveMods.json after the run"
                    for c in plan["active"] if c not in now]

    def blob(path):
        if path not in blobs:
            blobs[path] = path.read_bytes()
        return blobs[path]

    for code in plan["active"]:
        rule = rules.get(code)
        if not rule:
            continue
        for graph in rule.get("graphs", []):
            if str(graph).casefold() not in graphs:
                missing.append(f"{code}: graph {graph} absent from output")
        for text in rule.get("key_strings", []):
            needle = str(text).encode("utf-8")
            if not any(needle in blob(p) for files in graphs.values() for p in files):
                missing.append(f"{code}: key string {text} not in any output graph")
    if missing:
        raise PandoraPatchMissing("PANDORA_PATCH_MISSING " + "; ".join(missing))
    return sorted(c for c in plan["active"] if c in rules)


# ---- in-place writes through the MO2 VFS ----------------------------------------

WATCH_ROOT = Path("meshes") / "actors"
WATCH_SUFFIXES = (".hkx", ".hkt")
OUTPUT_MOD = "pandora output"


class PandoraInPlaceError(RuntimeError):
    """An in-place Pandora write could not be moved out and restored."""


def _sha(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _md5(path: Path) -> str:
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def snapshot_meshes(mods_dir: Path, enabled_mods):
    """{(mod, rel): (size, mtime_ns, sha256)} for behaviour files of enabled mods.

    Only meshes/actors/**/*.hkx|.hkt are watched; Pandora Output is skipped
    because Pandora owns it.
    """
    snap = {}
    for mod in enabled_mods:
        if mod.casefold() == OUTPUT_MOD:
            continue
        root = mods_dir / mod / WATCH_ROOT
        if not root.is_dir():
            continue
        for path in root.rglob("*"):
            if (path.suffix.casefold() not in WATCH_SUFFIXES or path.is_symlink()
                    or not path.is_file()):
                continue
            st = path.stat()
            rel = path.relative_to(mods_dir / mod).as_posix()
            snap[(mod, rel)] = (st.st_size, st.st_mtime_ns, _sha(path))
    return snap


def changed_in_place(snap, mods_dir: Path):
    """Snapshot entries whose file now differs: [(mod, rel, before_sha, now_sha)]."""
    out = []
    for (mod, rel), (size, mtime, digest) in sorted(snap.items()):
        path = mods_dir / mod / rel
        try:
            st = path.stat()
        except OSError:
            continue
        if st.st_size == size and st.st_mtime_ns == mtime:
            continue
        now = _sha(path)
        if now != digest:
            out.append((mod, rel, digest, now))
    return out


def _copy_atomic(src: Path, dst: Path):
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(dst.name + ".tmp")
    shutil.copyfile(src, tmp)
    os.replace(tmp, dst)


def _move_out_and_restore(items, mods_dir: Path, output: Path, originals):
    """items: [(mod, rel, original_sha, generated_sha)]. Fail closed on any problem."""
    by_mod = {}
    for mod, rel, _want, _now in items:
        by_mod.setdefault(mod, []).append(rel)
    staged = {}
    try:
        for mod, rels in by_mod.items():  # fetch every original before touching anything
            got = originals(mod, rels)
            for rel in rels:
                src = (got or {}).get(rel)
                if src is None or not Path(src).is_file():
                    raise PandoraInPlaceError(f"{mod}: no archive original for {rel}")
                staged[(mod, rel)] = Path(src)
        for mod, rel, want, _now in items:
            if _sha(staged[(mod, rel)]) != want:
                raise PandoraInPlaceError(
                    f"{mod}: archive original of {rel} is not the expected {want[:12]}")
    except PandoraInPlaceError:
        raise
    except Exception as exc:
        raise PandoraInPlaceError(f"restore impossible: {exc}") from exc
    moved = []
    for mod, rel, want, now in items:
        live = mods_dir / mod / rel
        try:
            if _sha(live) != now:
                raise PandoraInPlaceError(f"{mod}: {rel} changed again while moving")
            _copy_atomic(live, output / rel)
            _copy_atomic(staged[(mod, rel)], live)
        except OSError as exc:
            raise PandoraInPlaceError(f"{mod}: {rel} move failed: {exc}") from exc
        moved.append({"mod": mod, "path": rel, "generated_sha256": now,
                      "restored_sha256": want})
    return moved


def relocate_in_place(snap, mods_dir: Path, output: Path, originals):
    """After a run: move in-place changed files into output, restore the originals.

    originals(mod, rels) -> {rel: Path of the archive original}. Returns the list
    for the Pandora Output receipt (key "in_place_moved"). Raises
    PandoraInPlaceError (fail closed) when an original cannot be produced.
    """
    items = changed_in_place(snap, mods_dir)
    return _move_out_and_restore(items, mods_dir, output, originals) if items else []


def previous_output_paths(output: Path):
    """meshes/... relative paths listed in Pandora_Engine/PreviousOutput.txt."""
    path = output / "Pandora_Engine" / "PreviousOutput.txt"
    rels = []
    if not path.is_file():
        return rels
    for line in path.read_text(encoding="utf-8-sig", errors="replace").splitlines():
        line = line.strip().replace("\\", "/")
        marker = line.casefold().rfind("data/meshes/")
        if marker >= 0:
            rels.append(line[marker + 5:])
    return rels


def find_leaked(mods_dir: Path, enabled_mods, output: Path, originals):
    """Mod-folder files listed in PreviousOutput.txt whose hash differs from the archive.

    Returns {"leaked": [(mod, rel, original_sha, current_sha)], "unknown": [(mod, rel, why)]}.
    A differing file counts as leaked only when its mtime is newer than the mod's install
    receipt; an older differing file (a FOMOD variant the sandbox cannot rebuild) is unknown.
    A mod whose listed files are all older than the receipt is not reinstalled at all.
    """
    wanted = previous_output_paths(output)
    leaked, unknown, by_mod = [], [], {}
    for mod in enabled_mods:
        if mod.casefold() == OUTPUT_MOD:
            continue
        hits = [rel for rel in wanted if (mods_dir / mod / rel).is_file()]
        if not hits:
            continue
        try:
            stamp = (mods_dir / mod / ".modops-install.json").stat().st_mtime_ns
        except OSError:
            stamp = -1  # no receipt: the reinstall provider will report it unknown
        # An installed payload is never newer than its receipt; a Pandora write is.
        if any((mods_dir / mod / r).stat().st_mtime_ns > stamp for r in hits):
            by_mod[mod] = (hits, stamp)
    for mod, (rels, stamp) in by_mod.items():
        try:
            got = originals(mod, rels)
        except Exception as exc:
            unknown += [(mod, r, str(exc)) for r in rels]
            continue
        for rel in rels:
            src = (got or {}).get(rel)
            if src is None or not Path(src).is_file():
                unknown.append((mod, rel, "file absent from the archive reinstall"))
                continue
            want, now = _sha(Path(src)), _sha(mods_dir / mod / rel)
            if want == now:
                continue
            if (mods_dir / mod / rel).stat().st_mtime_ns > stamp:
                leaked.append((mod, rel, want, now))
            else:
                unknown.append((mod, rel, "differs from archive but predates the install receipt"))
    return {"leaked": leaked, "unknown": unknown}


def recover_leaked(report, mods_dir: Path, output: Path, originals, dry=True):
    """Move leaked files into output and restore archive originals (dry by default)."""
    items = report["leaked"]
    if report["unknown"] and not dry:
        raise PandoraInPlaceError("unknown originals: " + "; ".join(
            f"{m}/{r}: {why}" for m, r, why in report["unknown"]))
    if dry or not items:
        return [{"mod": m, "path": r, "generated_sha256": n, "restored_sha256": w}
                for m, r, w, n in items]
    return _move_out_and_restore(items, mods_dir, output, originals)


RECEIPT_KEYS = ("sha256", "fomod", "excluded", "transformed", "install_transform",
                "install_rule_inputs", "esl_flag_clears")


class ArchiveOriginals:
    """originals provider backed by the installer: reinstall the mod into a temp tree.

    Runs modops.install_one on a copy of ctx whose mo2 is a temp dir (dry, no cache
    retention), so the real MO2 is never written. entries maps mod name to the
    catalogue entry (fallback: the install receipt). Call close() when done.
    """

    def __init__(self, ctx, modops, entries=None):
        self.ctx, self.modops, self.entries = ctx, modops, entries or {}
        self.tmp = Path(tempfile.mkdtemp(prefix="pandora-orig-"))
        self.done = {}

    def __call__(self, mod, rels):
        if mod not in self.done:
            self.done[mod] = self._install(mod)
        return {rel: self.done[mod] / rel for rel in rels}

    def _install(self, mod):
        ctx, m = self.ctx, self.modops
        folder = ctx.mo2 / "mods" / mod
        meta = folder / ".modops-install.json"
        if not meta.is_file():
            raise PandoraInPlaceError(f"{mod}: no install receipt")
        receipt = m.load_json(meta)
        entry = dict(self.entries.get(mod) or {})
        if not entry:
            entry = {k: receipt.get(k) for k in ("name", "kind", "modid", "fileid", "version")}
        cache = getattr(ctx, "download_cache", None)
        archive = (cache / receipt["archive"]) if cache and receipt.get("archive") else None
        if archive is None or not archive.is_file():
            raise PandoraInPlaceError(f"{mod}: archive {receipt.get('archive')} not in cache")
        if not receipt.get("sha256"):
            raise PandoraInPlaceError(f"{mod}: install receipt has no sha256")
        sandbox = Path(tempfile.mkdtemp(dir=self.tmp))
        (sandbox / "mods").mkdir()
        c2 = copy.copy(ctx)
        c2.mo2, c2.dry, c2.acquire_only = sandbox, True, False
        c2.download_cache = None  # never retain or index into the real cache
        if entry.get("kind") == "nexus":
            known = getattr(ctx, "verified_nexus_md5", {}) or {}
            c2.verified_nexus_md5 = {mod: known.get(mod) or _md5(archive)}
        try:
            m.install_one(c2, entry, archive, expected_sha256=receipt.get("sha256"))
        except Exception as exc:
            raise PandoraInPlaceError(f"{mod}: archive reinstall failed: {exc}") from exc
        got = sandbox / "mods" / mod
        fresh = m.load_json(got / ".modops-install.json")
        diff = [k for k in RECEIPT_KEYS if fresh.get(k) != receipt.get(k)]
        if diff:
            raise PandoraInPlaceError(
                f"{mod}: reinstall differs from the live install receipt ({', '.join(diff)})")
        return got

    def close(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

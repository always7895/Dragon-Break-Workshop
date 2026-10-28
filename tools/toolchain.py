"""Fixed baseline manifest, S2b supply-chain admission and bounded tool machinery.

The immutable S2a manifest names only the candidate-agnostic portable 7-Zip;
Python is a host prerequisite, not a provisioned tool. A separately pinned S2b
sidecar records the admitted component/dependency/license inventory. SHA256 is
byte identity, not authenticity or permission.

The parent guards setup, child launch and cleanup, preflights each target volume,
and owns the lock/workspace. Its internal scan-first child reuses the fixed
download pins and bounded extraction adapter from modops.py without changing
that module or its standalone ensure-tools route. Downloaded code is scanned
before execution; extracted files are scanned before publication. No installer
is executed. Failed child outputs have no transferred creation-time ownership
and remain evidence; rollback removes only directly created empty setup paths.

Offline reuse requires matching scan receipts and rehashed bytes. Refusals are
ToolchainError with stable codes. APIs are injected for tests; only the internal
CLI loads modops.py explicitly from its bundled path.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import stat
import sys
import importlib.util

MANIFEST_SCHEMA = "modops.tool-manifest.v1"
PROVISION_SCHEMA = "modops.baseline-provision.v1"
BASELINE_PATH = "config/tool-manifests/baseline.json"
# The SHA256 of the committed manifest bytes (LF). The manifest is fixed before any candidate is looked at: an edit needs a reviewed commit that changes this pin, and a
# changed manifest changes what the installation user consented to, so the consent revision is raised with it (tools/autonomy.py CONSENT_REVISION).
BASELINE_MANIFEST_SHA256 = "30a92fadabd06eaf1441e4fc08144e95f865d90996a6099818eff5bd20f0e07c"
SUPPLY_CHAIN_PATH = "config/tool-manifests/baseline-supply-chain.json"
SUPPLY_CHAIN_SHA256 = "3d715754c0561bf983f40066945dc53e1a3319eb8bba1f9ac39a8f79286a3fd3"
BASELINE_SCOPE = "candidate_agnostic_baseline"
BASELINE_ROLES = ("hardware_capture", "source_discovery", "catalogue_processing", "plan_calculation")
BASELINE_TOOLS = ("7zip",)
SOURCE_HOSTS = ("github.com",)
# Words that name a tool, or a role, that only a possible mod would need (sorter, SKSE plugin, xEdit, behaviour, LOD/TexGen, shader/cache, animation or any generator).
# An entry that carries one is TOOLCHAIN_MOD_CONDITIONED; an entry outside the closed role and tool lists is TOOLCHAIN_NOT_BASELINE either way.
MOD_CONDITIONED_TERMS = ("sorter", "loot", "xedit", "sseedit", "tes5edit", "skse", "plugin", "behavior", "behaviour", "nemesis", "pandora", "lod", "texgen", "shader", "cache",
                         "animation", "generator", "patcher", "synthesis", "bodyslide", "fnis", "dyndolod")
MANIFEST_LIMIT = 1 << 16
HASH_BLOCK = 1 << 20
FILE_LIMIT = 1 << 28
RUN_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}")
HEX64 = re.compile(r"[0-9a-f]{64}")
FILE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.+-]{0,63}")
VERSION = re.compile(r"\d{1,4}(\.\d{1,4}){0,3}")
WINDOWS_DEVICES = frozenset({"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))})
LOCK_NAME = ".toolchain-baseline.lock"
WORK_MARKER = ".modops-toolchain-work"
WORK_MARKER_BYTES = b"modops.toolchain-work.v1\n"
# Two downloads (90 s each), two bounded scans (960 s each), extraction (600 s), margin.
ROUTES = {"seven_zip_bootstrap": {"stage": re.compile(r"\.7zip-stage-[0-9a-f]{32}"), "seconds": 3000, "output_bytes": 1 << 16}}


class ToolchainError(Exception):
    """A refusal with a stable `code`. `record` carries the evidence of a rollback (what was removed or retained) when there is one."""

    def __init__(self, code, detail="", record=None):
        self.code, self.detail, self.record = code, detail, record
        super().__init__(f"{code}: {detail}" if detail else code)


def _sha256(raw):
    return hashlib.sha256(raw).hexdigest()


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")


def _reparse(st):
    return stat.S_ISLNK(st.st_mode) or bool(getattr(st, "st_reparse_tag", 0)) or bool(getattr(st, "st_file_attributes", 0) & 0x400)


def _identity(st):
    """(volume, file index) of an lstat result, or None when the file system gives no usable index: an identity that cannot be read proves nothing."""
    return (st.st_dev, st.st_ino) if st.st_ino else None


# ---------------------------------------------------------------------------------------------------------------- the manifest
def _fail(path):
    raise ToolchainError("TOOLCHAIN_MANIFEST_INVALID", path)


def _obj(value, keys, path):
    if not isinstance(value, dict) or set(value) != set(keys):
        _fail(path)


def _str(value, path, high=200):
    if not isinstance(value, str) or not 1 <= len(value) <= high or value != value.strip() or any(ord(c) < 32 for c in value):
        _fail(path)


def _int(value, path, low, high):
    if type(value) is not int or not low <= value <= high:
        _fail(path)


def _hex(value, path):
    if not isinstance(value, str) or not HEX64.fullmatch(value):
        _fail(path)


def _file(value, path):
    if not isinstance(value, str) or not FILE_NAME.fullmatch(value) or value.rstrip(". ") != value or value.upper().split(".")[0] in WINDOWS_DEVICES:
        _fail(path)


def _url(value, path, tail=None):
    if not isinstance(value, str) or not re.fullmatch(r"https://[a-z0-9.-]+/[A-Za-z0-9_.+/-]+", value) or "//" in value[8:] or ".." in value:
        _fail(path)
    if value[8:].split("/", 1)[0] not in SOURCE_HOSTS or (tail is not None and value.rsplit("/", 1)[1] != tail):
        _fail(path)


def validate_tool(entry, where="tool"):
    """Structure of one tool entry: closed keys, exact types, version, source, license evidence, SHA256 and size of every file. Raises TOOLCHAIN_MANIFEST_INVALID naming the
    field. It says nothing about whether a tool belongs in the baseline (validate_baseline does)."""
    _obj(entry, ("name", "version", "role", "condition", "route", "publisher", "source_url", "license", "sources", "outputs", "executable", "receipt_file", "limits"), where)
    _str(entry["name"], where + ".name", 40)
    if not isinstance(entry["version"], str) or not VERSION.fullmatch(entry["version"]):
        _fail(where + ".version")
    for key in ("role", "condition", "publisher"):
        _str(entry[key], f"{where}.{key}", 80)
    if not isinstance(entry["route"], str) or entry["route"] not in ROUTES:
        _fail(where + ".route")
    _url(entry["source_url"], where + ".source_url")
    lic = entry["license"]
    _obj(lic, ("id", "evidence_file", "evidence_sha256"), where + ".license")
    _str(lic["id"], where + ".license.id", 200)
    _file(lic["evidence_file"], where + ".license.evidence_file")
    _hex(lic["evidence_sha256"], where + ".license.evidence_sha256")
    names = []
    for group, fields in (("sources", ("file", "url", "bytes", "sha256")), ("outputs", ("file", "bytes", "sha256"))):
        rows = entry[group]
        if not isinstance(rows, list) or not 1 <= len(rows) <= 16:
            _fail(f"{where}.{group}")
        for index, row in enumerate(rows):
            here = f"{where}.{group}[{index}]"
            _obj(row, fields, here)
            _file(row["file"], here + ".file")
            _int(row["bytes"], here + ".bytes", 1, FILE_LIMIT)
            _hex(row["sha256"], here + ".sha256")
            if group == "sources":
                _url(row["url"], here + ".url", tail=row["file"])
            names.append(row["file"])
    _file(entry["receipt_file"], where + ".receipt_file")
    names.append(entry["receipt_file"])
    if len({n.lower() for n in names}) != len(names):
        _fail(where + ".files")
    outputs = {row["file"]: row for row in entry["outputs"]}
    _file(entry["executable"], where + ".executable")
    if entry["executable"] not in outputs or lic["evidence_file"] not in outputs or outputs[lic["evidence_file"]]["sha256"] != lic["evidence_sha256"]:
        _fail(where + ".executable_or_license")
    _obj(entry["limits"], ("seconds", "output_bytes"), where + ".limits")
    _int(entry["limits"]["seconds"], where + ".limits.seconds", 1, 1800)
    _int(entry["limits"]["output_bytes"], where + ".limits.output_bytes", 1, 1 << 26)


def _mod_conditioned(text):
    low = text.lower()
    return any(term in low for term in MOD_CONDITIONED_TERMS)


def validate_baseline(doc):
    """The baseline manifest: a valid document of the one fixed scope whose every tool is unconditional, serves a baseline role and is on the closed baseline tool list.
    A tool that only a possible mod would need is TOOLCHAIN_MOD_CONDITIONED (a condition other than `none`, or a role or name that says so); any other tool or role outside the
    closed lists is TOOLCHAIN_NOT_BASELINE. Nothing is installed because a candidate might need it."""
    _obj(doc, ("schema", "manifest", "scope", "revision", "tools"), "manifest")
    if doc["schema"] != MANIFEST_SCHEMA or doc["manifest"] != "baseline" or doc["scope"] != BASELINE_SCOPE:
        _fail("manifest.schema_or_scope")
    _int(doc["revision"], "manifest.revision", 1, 1000)
    tools = doc["tools"]
    if not isinstance(tools, list) or not 1 <= len(tools) <= 8:
        _fail("manifest.tools")
    for index, entry in enumerate(tools):
        validate_tool(entry, f"tools[{index}]")
        if entry["condition"] != "none":
            raise ToolchainError("TOOLCHAIN_MOD_CONDITIONED", f"tools[{index}].condition")
        if entry["role"] not in BASELINE_ROLES:
            raise ToolchainError("TOOLCHAIN_MOD_CONDITIONED" if _mod_conditioned(entry["role"]) else "TOOLCHAIN_NOT_BASELINE", f"tools[{index}].role")
        if _mod_conditioned(entry["name"]):
            raise ToolchainError("TOOLCHAIN_MOD_CONDITIONED", f"tools[{index}].name")
        if entry["name"] not in BASELINE_TOOLS:
            raise ToolchainError("TOOLCHAIN_NOT_BASELINE", f"tools[{index}].name")
    if len({t["name"] for t in tools}) != len(tools):
        _fail("manifest.tools.duplicate")


def _no_duplicate_keys(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError("duplicate key")
        out[key] = value
    return out


def _refuse_constant(name):
    raise ValueError("non-finite number")


def parse_manifest(raw):
    """The JSON of a manifest, strictly: UTF-8 without a byte-order mark, no duplicate key, no NaN or Infinity."""
    try:
        if not isinstance(raw, bytes) or raw[:3] == b"\xef\xbb\xbf":
            raise ValueError("encoding")
        return json.loads(raw.decode("utf-8"), object_pairs_hook=_no_duplicate_keys, parse_constant=_refuse_constant)
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise ToolchainError("TOOLCHAIN_MANIFEST_UNREADABLE") from None


def _read_plain(path, limit):
    try:
        st = os.lstat(path)
        if not stat.S_ISREG(st.st_mode) or _reparse(st) or st.st_size > limit:
            raise ToolchainError("TOOLCHAIN_MANIFEST_UNREADABLE", "not a plain file within its limit")
        with open(path, "rb") as fh:
            raw = fh.read(limit + 1)
        if len(raw) != st.st_size:
            raise ToolchainError("TOOLCHAIN_MANIFEST_UNREADABLE", "changed while read")
        return raw
    except OSError:
        raise ToolchainError("TOOLCHAIN_MANIFEST_UNREADABLE") from None


def load_baseline(toolkit=None, *, raw=None):
    """The committed baseline manifest. Its bytes must equal the pin in this file (TOOLCHAIN_MANIFEST_NOT_FIXED otherwise) before they are parsed; `raw` replaces the file read
    only for a test that proves the pin refuses other bytes."""
    if raw is None:
        raw = _read_plain((Path(toolkit) if toolkit is not None else Path(__file__).resolve().parents[1]) / BASELINE_PATH, MANIFEST_LIMIT)
    if _sha256(raw) != BASELINE_MANIFEST_SHA256:
        raise ToolchainError("TOOLCHAIN_MANIFEST_NOT_FIXED")
    doc = parse_manifest(raw)
    validate_baseline(doc)
    return doc


def baseline_entry(manifest):
    """The one baseline tool the S2a manifest holds."""
    return next(entry for entry in manifest["tools"] if entry["name"] == "7zip")


def pins_problem(manifest, api):
    """None when the manifest's 7-Zip entry equals the pins `modops.py` carries for the bootstrap (tag, both pinned downloads, the three qualified outputs and the bounds); else a
    fixed reason. The code pins stay the single source: the manifest only restates them, and a divergence in either direction refuses."""
    entry = baseline_entry(manifest)
    boot, out = api.SEVEN_ZIP_BOOTSTRAP, api.SEVEN_ZIP_OUTPUT_PINS
    if entry["version"] != boot["tag"]:
        return "PINS_VERSION"
    if sorted((r["file"], r["url"], r["bytes"], r["sha256"]) for r in entry["sources"]) != sorted((n, v[0], v[1], v[2]) for n, v in boot.items() if n != "tag"):
        return "PINS_SOURCES"
    if sorted((r["file"], r["bytes"], r["sha256"]) for r in entry["outputs"]) != sorted((n, v[0], v[1]) for n, v in out.items()):
        return "PINS_OUTPUTS"
    if entry["limits"] != {"seconds": api.SEVEN_ZIP_MAX_TIME, "output_bytes": api.SEVEN_ZIP_MAX_OUTPUT}:
        return "PINS_LIMITS"
    return None


def baseline_manifest(api, toolkit=None):
    """The validated baseline manifest whose pins equal the code's. Reads one small file; touches no tool and writes nothing."""
    manifest = load_baseline(toolkit)
    problem = pins_problem(manifest, api)
    if problem is not None:
        raise ToolchainError("TOOLCHAIN_PINS_DIVERGE", problem)
    return manifest


# ---------------------------------------------------------------------------------------------------------------- tool bytes
def _plain_dir(path):
    """`path` as an absolute plain directory: every component exists and is a real directory, never a link or reparse point."""
    raw = os.fspath(path)
    if not raw or "\x00" in raw or not os.path.isabs(raw) or ".." in Path(raw).parts:
        raise ToolchainError("TOOLCHAIN_ROOT_UNSAFE", "not an absolute path")
    root = Path(os.path.abspath(raw))
    cur = Path(root.anchor)
    for part in root.parts[1:]:
        cur = cur / part
        try:
            st = os.lstat(cur)
        except OSError:
            raise ToolchainError("TOOLCHAIN_ROOT_UNSAFE", "a component cannot be read") from None
        if not stat.S_ISDIR(st.st_mode) or _reparse(st):
            raise ToolchainError("TOOLCHAIN_ROOT_UNSAFE", "a component is not a plain directory")
    return root


def _hash_file(path, size):
    """SHA256 of a plain single-link file of exactly `size` bytes, read once and unchanged while read. TOOLCHAIN_TOOL_HASH_MISMATCH for another kind of file or size,
    TOOLCHAIN_TOOL_MISSING for a file that cannot be read."""
    try:
        before = os.lstat(path)
        if not stat.S_ISREG(before.st_mode) or _reparse(before) or before.st_nlink != 1 or before.st_size != size or _identity(before) is None:
            raise ToolchainError("TOOLCHAIN_TOOL_HASH_MISMATCH", "not a plain single-link file of the pinned size and identity")
        digest, seen = hashlib.sha256(), 0
        with open(path, "rb") as fh:
            opened = os.fstat(fh.fileno())
            if _identity(opened) != _identity(before):
                raise ToolchainError("TOOLCHAIN_TOOL_HASH_MISMATCH", "replaced before open")
            while True:
                block = fh.read(min(HASH_BLOCK, size + 1 - seen))
                if not block:
                    break
                seen += len(block)
                digest.update(block)
            finished = os.fstat(fh.fileno())
        after = os.lstat(path)
        if (seen != size or _identity(after) != _identity(before) or _identity(finished) != _identity(before)
                or any(not stat.S_ISREG(st.st_mode) or _reparse(st) or st.st_nlink != 1
                       or (st.st_size, st.st_mtime_ns) != (before.st_size, before.st_mtime_ns) for st in (opened, finished, after))):
            raise ToolchainError("TOOLCHAIN_TOOL_HASH_MISMATCH", "changed while read")
        return digest.hexdigest()
    except OSError:
        raise ToolchainError("TOOLCHAIN_TOOL_MISSING", "a pinned file cannot be read") from None


def verify_tool(entry, root):
    """Re-hash every byte of a tool's folder against its manifest entry, on every call (nothing is cached): the folder holds exactly the declared sources and outputs plus the
    route's receipt file, each a plain single-link file of the pinned size and SHA256. Returns {"path": executable, "files": [{file, bytes, sha256}]}. TOOLCHAIN_TOOL_MISSING
    for a missing file or folder, TOOLCHAIN_TOOL_UNDECLARED for an extra entry, TOOLCHAIN_TOOL_HASH_MISMATCH for other bytes."""
    if not os.path.lexists(root):
        raise ToolchainError("TOOLCHAIN_TOOL_MISSING", "no tool folder")
    root = _plain_dir(root)
    declared = {row["file"]: row for row in entry["sources"] + entry["outputs"]}
    try:
        present = {p.name for p in root.iterdir()}
    except OSError:
        raise ToolchainError("TOOLCHAIN_TOOL_MISSING", "the tool folder cannot be listed") from None
    if not (set(declared) | {entry["receipt_file"]}) <= present:
        raise ToolchainError("TOOLCHAIN_TOOL_MISSING", "a declared file is absent")
    if present - set(declared) - {entry["receipt_file"]}:
        raise ToolchainError("TOOLCHAIN_TOOL_UNDECLARED", "the folder holds a file the manifest does not declare")
    receipt = os.lstat(root / entry["receipt_file"])
    if not stat.S_ISREG(receipt.st_mode) or _reparse(receipt) or receipt.st_nlink != 1:
        raise ToolchainError("TOOLCHAIN_TOOL_HASH_MISMATCH", "the receipt is not a plain file")
    files = []
    for name in sorted(declared):
        row = declared[name]
        if _hash_file(root / name, row["bytes"]) != row["sha256"]:
            raise ToolchainError("TOOLCHAIN_TOOL_HASH_MISMATCH", name)
        files.append({"file": name, "bytes": row["bytes"], "sha256": row["sha256"]})
    return {"path": root / entry["executable"], "files": files}


def _check_pending(root, *, provisioning=False):
    parent = Path(root).parent
    if os.path.lexists(parent / LOCK_NAME):
        raise ToolchainError("TOOLCHAIN_LOCKED", "an unresolved provisioning attempt exists")
    if os.path.lexists(parent):
        _plain_dir(parent)
        # Bare ensure-tools stages are forensic evidence, not toolchain-owned intent.
        # Only a new provisioning attempt must refuse them; offline use checks our lock.
        if provisioning and any(ROUTES["seven_zip_bootstrap"]["stage"].fullmatch(name) for name in _snapshot(parent)):
            raise ToolchainError("TOOLCHAIN_ROLLBACK_RETAINED", "an earlier bootstrap stage is unresolved")


def require_baseline(api, root=None, *, toolkit=None):
    """The 7-Zip executable of the ready baseline, or a fixed refusal; nothing is guessed, downloaded or written. The route's own receipt validation (which re-hashes the pinned
    bytes) and the manifest-bound re-hash both have to agree, and the manifest has to equal the code's pins."""
    manifest = baseline_manifest(api, toolkit)
    entry = baseline_entry(manifest)
    try:
        base = Path(root) if root is not None else Path(api.seven_zip_root())
    except api.ModopsError:
        raise ToolchainError("TOOLCHAIN_TOOL_MISSING", "no baseline folder is configured") from None
    _check_pending(base)
    if not os.path.lexists(base):
        raise ToolchainError("TOOLCHAIN_TOOL_MISSING", "the baseline folder does not exist")
    base = _plain_dir(base)
    managed = api._seven_zip_managed_valid(base)
    if managed is None:
        raise ToolchainError("TOOLCHAIN_TOOL_MISSING", "the managed folder does not match its receipt")
    handle = verify_tool(entry, base)
    if Path(managed) != handle["path"]:
        raise ToolchainError("TOOLCHAIN_TOOL_MISSING", "the route and the manifest name different executables")
    supply_chain_gate(manifest)
    scan_evidence_gate(entry, base)
    return handle["path"]


# ---------------------------------------------------------------------------------------------------------------- bounded runs
def run_bounded(api, argv, cwd, env, seconds, limit):
    """(exit code, stdout) of `argv` in a kill-on-close job object with a hard deadline: when the run stops, times out or finishes, the whole process tree is ended, and a tree
    that cannot be proven gone is an error. This is the existing bounded runner of `modops.py` (run_cli); only its errors are renamed to fixed toolchain codes."""
    try:
        return api.run_cli("TOOLCHAIN", argv, b"", str(cwd), env, seconds, limit=limit)
    except api.ModopsError as exc:
        code = exc.code if isinstance(exc.code, str) and exc.code.startswith("TOOLCHAIN_") else "TOOLCHAIN_RUN_FAILED"
        raise ToolchainError(code, "the bounded run ended without a result") from None


class Workspace:
    """A working directory this module created for one run: exclusive creation, a marker with the run id, and the identity of both. The tool runs in it with TEMP and TMP
    pointing at it, and only the outputs the caller declared are accepted from it. Nothing else is adopted and nothing outside it is touched."""

    def __init__(self, parent, run_id):
        if not isinstance(run_id, str) or not RUN_ID.fullmatch(run_id):
            raise ToolchainError("TOOLCHAIN_WORKDIR_INVALID", "run id")
        parent = _plain_dir(parent)
        self.path = parent / f"work-{run_id[:40]}-{secrets.token_hex(8)}"
        self.marker = self.path / WORK_MARKER
        self.marker_raw = WORK_MARKER_BYTES + run_id.encode("ascii") + b"\n"
        self.identity = self.marker_identity = None
        try:
            os.mkdir(self.path)
            self.identity = _identity(os.lstat(self.path))
            fd = os.open(self.marker, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0))
            self.marker_identity = _identity(os.fstat(fd))
            try:
                os.write(fd, self.marker_raw)
            finally:
                os.close(fd)
            self.check()
            if self.identity is None or self.marker_identity is None:
                raise OSError("no file identity")
        except OSError:
            # Never adopt a collision or a replacement merely because its name matches.
            if self.identity is not None:
                try:
                    st = os.lstat(self.path)
                    if _identity(st) != self.identity or _reparse(st):
                        raise OSError("directory identity changed")
                    if self.marker_identity is not None:
                        mk = os.lstat(self.marker)
                        if _identity(mk) != self.marker_identity or _reparse(mk):
                            raise OSError("marker identity changed")
                        os.unlink(self.marker)
                    os.rmdir(self.path)
                except OSError:
                    raise ToolchainError("TOOLCHAIN_ROLLBACK_RETAINED", "workspace creation left unproven bytes") from None
            raise ToolchainError("TOOLCHAIN_WORKDIR_INVALID", "the directory could not be created exclusively") from None

    def check(self):
        """The directory and the marker are still the ones created here (same identity, plain, marker bytes unchanged); else TOOLCHAIN_WORKDIR_CHANGED."""
        try:
            _plain_dir(self.path)
            st, mk = os.lstat(self.path), os.lstat(self.marker)
            ok = (stat.S_ISDIR(st.st_mode) and not _reparse(st) and _identity(st) == self.identity and stat.S_ISREG(mk.st_mode) and not _reparse(mk)
                  and mk.st_nlink == 1 and mk.st_size == len(self.marker_raw)
                  and _identity(mk) == self.marker_identity and self.marker.read_bytes() == self.marker_raw)
        except (OSError, ToolchainError):
            ok = False
        if not ok:
            raise ToolchainError("TOOLCHAIN_WORKDIR_CHANGED")

    def output(self, name):
        """The path an output of this run is written to; a name with a separator or a reserved spelling is refused."""
        if (not isinstance(name, str) or not FILE_NAME.fullmatch(name) or name.rstrip(". ") != name
                or name.upper().split(".")[0] in WINDOWS_DEVICES):
            raise ToolchainError("TOOLCHAIN_WORKDIR_INVALID", "output name")
        return self.path / name

    def collect(self, declared):
        """{name: max bytes} -> [{file, bytes, sha256}] for the declared outputs that exist. The directory may hold the marker and declared outputs only; an extra entry, a link,
        a directory or a file over its bound is TOOLCHAIN_OUTPUT_UNDECLARED, and nothing is deleted."""
        self.check()
        for name, high in declared.items():
            self.output(name)
            if type(high) is not int or not 1 <= high <= FILE_LIMIT:
                raise ToolchainError("TOOLCHAIN_RUN_INVALID", "output bound")
        try:
            names = sorted(p.name for p in self.path.iterdir())
        except OSError:
            raise ToolchainError("TOOLCHAIN_WORKDIR_CHANGED") from None
        if set(names) - set(declared) - {WORK_MARKER}:
            raise ToolchainError("TOOLCHAIN_OUTPUT_UNDECLARED", "the directory holds a file the run did not declare")
        rows = []
        for name in names:
            if name == WORK_MARKER:
                continue
            st = os.lstat(self.path / name)
            if not stat.S_ISREG(st.st_mode) or _reparse(st) or st.st_nlink != 1 or st.st_size > declared[name] or _identity(st) is None:
                raise ToolchainError("TOOLCHAIN_OUTPUT_UNDECLARED", "an output is not a plain single-link file within its bound")
            rows.append({"file": name, "bytes": st.st_size, "sha256": _hash_file(self.path / name, st.st_size)})
        return rows

    def discard(self):
        """Remove only the empty workspace and its creation-bound marker.

        collect() observes outputs; it does not prove their creation-time ownership.
        Never delete such files, even when their names and hashes are expected.
        """
        self.check()
        removed = []
        try:
            if {p.name for p in self.path.iterdir()} != {WORK_MARKER}:
                raise ToolchainError("TOOLCHAIN_ROLLBACK_RETAINED", "workspace output has no creation-time ownership proof")
            os.unlink(self.marker)
            removed.append(str(self.marker))
            os.rmdir(self.path)
            removed.append(str(self.path))
        except OSError:
            raise ToolchainError("TOOLCHAIN_ROLLBACK_RETAINED", "the working directory could not be removed",
                                 {"removed": removed, "retained": [str(self.path)]}) from None
        return removed


def run_tool(api, entry, root, args, workspace, *, seconds, outputs=None, stdout_limit=None):
    """List a pinned baseline source archive with one closed, read-only 7-Zip recipe.

    No extraction, arbitrary switches, external inputs or output paths are admitted.
    The owned workspace is not a sandbox; argv restrictions enforce the write boundary.
    """
    validate_tool(entry)
    if (not isinstance(args, (list, tuple)) or not all(isinstance(a, str) and "\x00" not in a for a in args) or type(seconds) not in (int, float)
            or not 0 < seconds <= entry["limits"]["seconds"]):
        raise ToolchainError("TOOLCHAIN_RUN_INVALID", "arguments or time limit")
    limit = entry["limits"]["output_bytes"] if stdout_limit is None else stdout_limit
    if type(limit) is not int or not 1 <= limit <= entry["limits"]["output_bytes"]:
        raise ToolchainError("TOOLCHAIN_RUN_INVALID", "output limit")
    fixed = baseline_manifest(api)
    if entry != baseline_entry(fixed):
        raise ToolchainError("TOOLCHAIN_MANIFEST_NOT_FIXED")
    allowed = [["l", "-slt", "-sccUTF-8", "--", str(Path(root) / row["file"])]
               for row in entry["sources"] if row["file"] != "7zr.exe"]
    if list(args) not in allowed or outputs not in (None, {}):
        raise ToolchainError("TOOLCHAIN_RUN_INVALID", "only the pinned source listing is admitted")
    _check_pending(root)
    handle = verify_tool(entry, root)
    supply_chain_gate(fixed)
    scan_evidence_gate(entry, root)
    workspace.check()
    env = {"SystemRoot": os.environ.get("SystemRoot", ""), "TEMP": str(workspace.path), "TMP": str(workspace.path)}
    code, out = run_bounded(api, [str(handle["path"]), *args], workspace.path, env, seconds, limit)
    try:
        unchanged = verify_tool(entry, root)["files"] == handle["files"]
    except ToolchainError:
        unchanged = False
    if not unchanged:
        raise ToolchainError("TOOLCHAIN_TOOL_CHANGED", "the tool bytes changed while it ran")
    produced = workspace.collect(outputs or {})
    return {"exit_code": code, "stdout": out, "outputs": produced, "tool_sha256": next(f["sha256"] for f in handle["files"] if f["file"] == entry["executable"])}


# ---------------------------------------------------------------------------------------------------------------- provisioning
def _snapshot(directory):
    """{name: (kind, identity)} of a folder; a link or reparse point is its own kind. An unreadable folder is an error."""
    rows = {}
    try:
        with os.scandir(directory) as it:
            for item in it:
                # Windows DirEntry.stat() reports st_ino=0; lstat supplies the file index.
                st = os.lstat(item.path)
                ident = _identity(st)
                if ident is None:
                    raise ToolchainError("TOOLCHAIN_PROVISION_FAILED", "a tools folder entry has no identity")
                kind = "link" if _reparse(st) else "dir" if stat.S_ISDIR(st.st_mode) else "file" if stat.S_ISREG(st.st_mode) else "other"
                rows[item.name] = (kind, ident)
    except OSError:
        raise ToolchainError("TOOLCHAIN_PROVISION_FAILED", "the tools folder cannot be listed") from None
    return rows


def _release_lock(directory, lock):
    """Remove the lock this attempt created, only while it still has the identity it was created with; else TOOLCHAIN_LOCK_LOST (the file is left)."""
    path = Path(directory) / LOCK_NAME
    try:
        st = os.lstat(path)
        if lock is None or _identity(st) != lock or not stat.S_ISREG(st.st_mode) or _reparse(st) or st.st_nlink != 1:
            raise ToolchainError("TOOLCHAIN_LOCK_LOST")
        os.unlink(path)
    except OSError:
        raise ToolchainError("TOOLCHAIN_LOCK_LOST") from None


def _rollback(directory, before, created_dirs, lock, workspace):
    """Remove only directly created empty workspace/parents, never inferred child outputs.

    The existing CLI does not return creation-time file identities. A name, a pinned
    hash or a post-failure identity cannot prove who created a new stage or target.
    Preserve those bytes and the lock for manual inspection.
    """
    try:
        after = _snapshot(directory)
    except ToolchainError:
        raise ToolchainError("TOOLCHAIN_ROLLBACK_RETAINED", "tools folder unreadable",
                             {"removed": [], "retained": ["<tools folder unreadable>"]}) from None
    retained = sorted(name for name in after if name not in before and name != LOCK_NAME)
    retained += sorted(name for name in before if after.get(name) != before[name])
    if retained:
        raise ToolchainError("TOOLCHAIN_ROLLBACK_RETAINED", "unproven child outputs or changed entries",
                             {"removed": [], "retained": sorted(set(retained))})
    removed = []
    try:
        removed.extend(workspace.discard())
        for index, (path, ident) in enumerate(created_dirs):
            st = os.lstat(path)
            if ident is None or _identity(st) != ident or _reparse(st):
                raise ToolchainError("TOOLCHAIN_ROLLBACK_RETAINED", "a parent changed identity")
            expected = {created_dirs[index + 1][0].name} if index + 1 < len(created_dirs) else {LOCK_NAME}
            if {p.name for p in path.iterdir()} != expected:
                raise ToolchainError("TOOLCHAIN_ROLLBACK_RETAINED", "a created parent holds foreign entries")
        _release_lock(directory, lock)
        removed.append(str(Path(directory) / LOCK_NAME))
        for path, ident in reversed(created_dirs):
            st = os.lstat(path)
            if _identity(st) != ident or _reparse(st):
                raise ToolchainError("TOOLCHAIN_ROLLBACK_RETAINED", "a parent changed identity")
            os.rmdir(path)
            removed.append(str(path))
    except (OSError, ToolchainError) as exc:
        partial = exc.record if isinstance(exc, ToolchainError) and exc.record else {}
        retained, unverified = [], []
        paths = (workspace.marker, workspace.path, Path(directory) / LOCK_NAME,
                 *(path for path, _ in reversed(created_dirs)))
        for path in dict.fromkeys(paths):
            try:
                os.lstat(path)
            except FileNotFoundError:
                continue
            except OSError:
                # An unreadable path is not evidence of absence; never omit it.
                unverified.append(str(path))
            retained.append(str(path))
        record = {"removed": removed + partial.get("removed", []), "retained": retained}
        if unverified:
            record["unverified"] = unverified
        raise ToolchainError("TOOLCHAIN_ROLLBACK_RETAINED", "owned cleanup could not be proven", record) from exc
    return {"removed": removed, "retained": []}


def _record(status, run_id, entry, files, native=None):
    body = {"schema": PROVISION_SCHEMA, "status": status, "run_id": run_id, "manifest_sha256": BASELINE_MANIFEST_SHA256, "tool": entry["name"], "version": entry["version"],
            "route": entry["route"], "files": files, "native": native}
    return dict(body, sha256=_sha256(_canonical(body)))


def _take_lock(tools, run_id):
    """Create the lock exclusively and return its identity. FileExistsError means an earlier attempt's lock is there."""
    path = tools / LOCK_NAME
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0))
    try:
        ident = _identity(os.fstat(fd))
        os.write(fd, _canonical({"run_id": run_id, "manifest_sha256": BASELINE_MANIFEST_SHA256}))
    finally:
        os.close(fd)
    if ident is None or _identity(os.lstat(path)) != ident:
        raise ToolchainError("TOOLCHAIN_LOCK_LOST")
    return ident


def _retained_guard(before_mutation, stop_type, phase, tools, native=None):
    """Keep the caller's typed safety/stop exception; retained state is additional evidence."""
    try:
        before_mutation()
    except stop_type as exc:
        record = {"removed": [], "retained": [str(tools)], "phase": phase}
        if native is not None:
            record["native"] = native
        details = dict(exc.details) if isinstance(exc.details, dict) else ({"guard_details": exc.details} if exc.details is not None else {})
        exc.details = dict(details, toolchain_retained=record)
        raise
    except Exception as exc:
        record = {"removed": [], "retained": [str(tools)], "phase": phase}
        if native is not None:
            record["native"] = native
        raise ToolchainError("TOOLCHAIN_ROLLBACK_RETAINED", phase + " guard refused", record) from exc


def provision_baseline(api, manifest, root=None, *, before_mutation, run_id, guard_stop_type=()):
    """Provision the fixed baseline through toolchain.py's scan-first bounded child,
    or confirm it is there. Downloaded native code is scanned before extraction;
    extracted code is scanned before publication. The existing ensure-tools CLI
    remains unchanged and is not this pipeline's provisioning route.

    Order: validate the fixed manifest and pins, refuse an unresolved lock, then verify
    a present baseline without mutation, leaving unrelated forensic stages untouched.
    Otherwise refuse prior stages, guard the first write, create the owned parents,
    lock and workspace, and guard again immediately before the child.
    Guard cleanup separately. If a guard refuses after setup, retain state and lock.
    Failed child output is never deleted: the CLI supplies no creation-time identities.
    Only directly owned empty setup paths can be rolled back. Any unproven state is
    TOOLCHAIN_ROLLBACK_RETAINED; a later attempt must not replay it. A caller's
    guard_stop_type is preserved, with retained-state evidence added to its details.
    """
    if not callable(before_mutation) or not isinstance(run_id, str) or not RUN_ID.fullmatch(run_id):
        raise ToolchainError("TOOLCHAIN_GUARD_MISSING", "a deferral callback and a run id are required")
    validate_baseline(manifest)
    entry = baseline_entry(manifest)
    problem = pins_problem(manifest, api)
    if problem is not None:
        raise ToolchainError("TOOLCHAIN_PINS_DIVERGE", problem)
    if manifest != load_baseline():
        raise ToolchainError("TOOLCHAIN_MANIFEST_NOT_FIXED")
    try:
        target = api._seven_zip_plain_root(Path(root) if root is not None else api.seven_zip_root())
    except api.ModopsError:
        raise ToolchainError("TOOLCHAIN_ROOT_UNSAFE", "the baseline folder is not usable") from None
    tools = target.parent
    _check_pending(target)
    if os.path.lexists(target):
        try:
            files = verify_tool(entry, target)["files"]
            if api._seven_zip_managed_valid(target) is None:
                raise ToolchainError("TOOLCHAIN_ROOT_DRIFT", "the folder does not match its receipt")
        except ToolchainError as exc:
            raise ToolchainError("TOOLCHAIN_ROOT_DRIFT", exc.code) from None
        supply_chain_gate(manifest)
        scan_evidence_gate(entry, target)
        return _record("PRESENT", run_id, entry, files)
    _check_pending(target, provisioning=True)
    before_mutation()
    supply_chain_gate(manifest)
    bootstrap_preflight(entry, target)
    missing, cur = [], tools
    while not os.path.lexists(cur):
        missing.append(cur)
        cur = cur.parent
    created, lock = [], None
    try:
        for path in reversed(missing):
            os.mkdir(path)
            created.append((path, _identity(os.lstat(path))))
        tools = _plain_dir(tools)
        lock = _take_lock(tools, run_id)
    except FileExistsError:
        raise ToolchainError("TOOLCHAIN_LOCKED", "an earlier attempt left its lock; it is not repaired automatically") from None
    except (OSError, ToolchainError):
        raise ToolchainError("TOOLCHAIN_ROLLBACK_RETAINED", "setup failed; preserve all paths for inspection") from None
    try:
        workspace = Workspace(tools, run_id)
        before = _snapshot(tools)
    except (OSError, ToolchainError):
        raise ToolchainError("TOOLCHAIN_ROLLBACK_RETAINED", "workspace setup failed; lock and setup paths retained") from None
    spec = ROUTES[entry["route"]]
    argv = [sys.executable, "-I", "-B", str(Path(__file__).resolve()), "ensure-tools", "--root", str(target)]
    # modops.py needs a home folder to import (Path.home() is evaluated for a default): the working directory, so the child never reads the owner's profile or settings.
    env = {"SystemRoot": os.environ.get("SystemRoot", ""), "TEMP": str(workspace.path), "TMP": str(workspace.path), "USERPROFILE": str(workspace.path),
           "MODOPS_7Z": str(workspace.path / "no-configured-7z" / "7z.exe")}
    # A refusal here must not trigger cleanup while the owner is active or protection failed.
    _retained_guard(before_mutation, guard_stop_type, "launch", tools)
    code, out = None, b""
    try:
        code, out = run_bounded(api, argv, workspace.path, env, spec["seconds"], spec["output_bytes"])
        if code != 0:
            raise ToolchainError("TOOLCHAIN_PROVISION_FAILED", f"scan-first bootstrap exit {code}")
        handle = verify_tool(entry, target)
        if api._seven_zip_managed_valid(target) != handle["path"]:
            raise ToolchainError("TOOLCHAIN_PROVISION_FAILED", "the route did not publish the managed baseline")
        scan_evidence_gate(entry, target)
        after = _snapshot(tools)
        if (any(after.get(name) != value for name, value in before.items())
                or set(after) - set(before) != {target.name}):
            raise ToolchainError("TOOLCHAIN_ROLLBACK_RETAINED", "unexpected bootstrap side effects")
    except Exception as exc:
        cause = (exc.detail if exc.code == "TOOLCHAIN_PROVISION_FAILED" else exc.code) if isinstance(exc, ToolchainError) else type(exc).__name__
        native = {"argv": argv, "exit_code": code, "stdout": out.decode("utf-8", "replace")}
        if not isinstance(exc, ToolchainError) or cause in ("TOOLCHAIN_CLEANUP_UNPROVEN", "TOOLCHAIN_ROLLBACK_RETAINED"):
            raise ToolchainError("TOOLCHAIN_ROLLBACK_RETAINED", cause,
                                 {"removed": [], "retained": ["<unproven process tree or outputs>"], "native": native}) from None
        _retained_guard(before_mutation, guard_stop_type, "rollback", tools, native)
        try:
            record = _rollback(tools, before, created, lock, workspace)
        except ToolchainError as rollback:
            rollback.record = dict(rollback.record or {}, native=native)
            raise
        raise ToolchainError("TOOLCHAIN_PROVISION_FAILED", cause, dict(record, native=native)) from None
    _retained_guard(before_mutation, guard_stop_type, "cleanup", tools,
                    {"argv": argv, "exit_code": code, "stdout": out.decode("utf-8", "replace")})
    try:
        workspace.discard()
        _release_lock(tools, lock)
    except (OSError, ToolchainError) as exc:
        raise ToolchainError("TOOLCHAIN_ROLLBACK_RETAINED", "postflight cleanup failed",
                             {"removed": [], "retained": ["<cleanup incomplete>"],
                              "native": {"argv": argv, "exit_code": code, "stdout": out.decode("utf-8", "replace")}}) from exc
    return _record("PROVISIONED", run_id, entry, handle["files"], {"argv": argv, "exit_code": code, "stdout": out.decode("utf-8", "replace")})


def _local_module(name):
    """Load one fixed sibling under isolated/embedded Python, never from PATH."""
    if name not in ("path_preflight", "modops"):
        raise ToolchainError("TOOLCHAIN_MODULE_INVALID")
    key = "_modops_s2b_" + name
    if key not in sys.modules:
        spec = importlib.util.spec_from_file_location(key, Path(__file__).with_name(name + ".py"))
        module = importlib.util.module_from_spec(spec)
        sys.modules[key] = module
        try:
            spec.loader.exec_module(module)
        except BaseException:
            del sys.modules[key]
            raise
    return sys.modules[key]


def validate_supply_chain(doc, manifest):
    """Closed BOM; dependency, license, provenance and identity are separate gates."""
    def fail(code, detail):
        raise ToolchainError(code, detail)
    def obj(value, keys):
        if not isinstance(value, dict) or set(value) != set(keys):
            fail("TOOLCHAIN_SUPPLY_INVALID", "closed supply-chain fields required")
    obj(doc, ("schema", "revision", "baseline_sha256", "inventory_scope", "supported_runtime", "tools", "components", "assurance"))
    if doc["schema"] != "modops.baseline-supply-chain.v1" or type(doc["revision"]) is not int or doc["revision"] != 1:
        fail("TOOLCHAIN_SUPPLY_INVALID", "unsupported sidecar revision")
    if doc["baseline_sha256"] != BASELINE_MANIFEST_SHA256 or manifest != load_baseline():
        fail("TOOLCHAIN_SUPPLY_BASELINE_MISMATCH", "sidecar does not bind the immutable baseline")
    if doc["supported_runtime"] != {"os": "Windows", "architecture": "x64", "filesystem": "NTFS", "game": "candidate_agnostic"}:
        fail("TOOLCHAIN_SUPPLY_RUNTIME", "unsupported tool runtime")
    entry = baseline_entry(manifest)
    files = {r["file"]: r for r in entry["sources"] + entry["outputs"]}
    if doc["tools"] != [{"name": "7zip", "roots": list(files), "adapter": "seven_zip_scan_first",
                         "argv": ["7zr.exe", "x", "7z2603-x64.exe", "-o<owned-work>", "-y", "7z.exe", "7z.dll", "License.txt"]}]:
        fail("TOOLCHAIN_SUPPLY_ADAPTER", "unqualified adapter or tool roots")
    obj(doc["assurance"], ("hash", "authenticity", "source", "redistribution"))
    if (doc["assurance"]["hash"] != "BYTE_IDENTITY_ONLY" or doc["assurance"]["authenticity"] != "NOT_CRYPTOGRAPHICALLY_VERIFIED"
            or doc["assurance"]["redistribution"] != "NEVER_REDISTRIBUTE"):
        fail("TOOLCHAIN_SUPPLY_INVALID", "hash does not establish authenticity or permission")
    if any(not isinstance(v, str) or not 1 <= len(v) <= 1000 for v in (doc["inventory_scope"], doc["assurance"]["source"])):
        fail("TOOLCHAIN_SUPPLY_INVALID", "inventory and evidence scope required")
    rows = doc["components"]
    if not isinstance(rows, list) or not 1 <= len(rows) <= 64:
        fail("TOOLCHAIN_SUPPLY_INVALID", "bounded bill of materials required")
    graph, whole = {}, set()
    for row in rows:
        obj(row, ("id", "file", "version", "sha256", "identity_scope", "publisher", "source", "dependencies",
                  "license", "binary_redistribution", "signing", "provenance"))
        ident = row["id"]
        if not isinstance(ident, str) or not FILE_NAME.fullmatch(ident) or ident in graph:
            fail("TOOLCHAIN_SUPPLY_DEPENDENCY", "duplicate or malformed component identity")
        if (row["file"] not in files or row["sha256"] != files[row["file"]]["sha256"] or row["version"] != entry["version"]
                or row["identity_scope"] not in ("whole_file", "containing_binary")):
            fail("TOOLCHAIN_SUPPLY_IDENTITY", ident)
        if row["identity_scope"] == "whole_file":
            if ident != row["file"] or ident in whole:
                fail("TOOLCHAIN_SUPPLY_IDENTITY", ident)
            whole.add(ident)
        if not isinstance(row["publisher"], str) or not 1 <= len(row["publisher"]) <= 200:
            fail("TOOLCHAIN_SUPPLY_PROVENANCE", ident)
        if (row["provenance"] != "PINNED_OFFICIAL_HTTPS" or row["source"] not in
                {entry["source_url"], *(f["url"] for f in entry["sources"])} or row["signing"] != "NOT_VERIFIED"):
            fail("TOOLCHAIN_SUPPLY_PROVENANCE", ident)
        license = row["license"]
        obj(license, ("id", "evidence_file", "evidence_sha256", "applicability", "local_use", "terms"))
        if (not isinstance(license["id"], str) or license["id"].lower() in ("", "unknown", "unresolved")
                or not isinstance(license["terms"], str) or not 1 <= len(license["terms"]) <= 1000
                or license["local_use"] != "ALLOW_UNMODIFIED_LOCAL_USE" or license["applicability"] != "BUNDLED_BINARY_LICENSE"
                or license["evidence_file"] != entry["license"]["evidence_file"]
                or license["evidence_sha256"] != entry["license"]["evidence_sha256"]):
            fail("TOOLCHAIN_SUPPLY_LICENSE", ident + ": publisher/license applicability or terms need resolution; do not install")
        if row["binary_redistribution"] != "NOT_AUTHORIZED":
            fail("TOOLCHAIN_SUPPLY_REDISTRIBUTION", ident + ": local use is not binary redistribution permission")
        deps = row["dependencies"]
        if (not isinstance(deps, list) or len(deps) > 64 or any(not isinstance(d, str) for d in deps)
                or len(set(deps)) != len(deps)):
            fail("TOOLCHAIN_SUPPLY_DEPENDENCY", ident)
        graph[ident] = deps
    if whole != set(files) or set(graph) != set(files) | {"rar", "lzfse", "zstd", "xxh64"}:
        fail("TOOLCHAIN_SUPPLY_DEPENDENCY", "baseline or embedded component absent from inventory")
    if graph["7z.exe"] != ["7z.dll"] or set(graph["7z.dll"]) != {"rar", "lzfse", "zstd", "xxh64"}:
        fail("TOOLCHAIN_SUPPLY_DEPENDENCY", "qualified dynamic and embedded dependencies required")
    active, done = set(), set()
    def visit(ident):
        if ident not in graph or ident in active:
            fail("TOOLCHAIN_SUPPLY_DEPENDENCY", "missing or cyclic dependency")
        if ident in done:
            return
        active.add(ident)
        for dep in graph[ident]:
            visit(dep)
        active.remove(ident)
        done.add(ident)
    for ident in files:
        visit(ident)
    if done != set(graph):
        fail("TOOLCHAIN_SUPPLY_DEPENDENCY", "unreachable component")
    return doc


def supply_chain_gate(manifest):
    raw = _read_plain(Path(__file__).resolve().parents[1] / SUPPLY_CHAIN_PATH, MANIFEST_LIMIT)
    if _sha256(raw) != SUPPLY_CHAIN_SHA256:
        raise ToolchainError("TOOLCHAIN_SUPPLY_NOT_FIXED", "sidecar bytes need independent review and rebind")
    return validate_supply_chain(parse_manifest(raw), manifest)


def _bootstrap_suffix_units(entry, target):
    """UTF-16 allowance beyond target for every owned bootstrap path."""
    stage = Path(".7zip-stage-" + "0" * 32)
    scratch = stage / ("work-" + _DefenderScratch.RUN_ID + "-" + "0" * 16)
    relatives = [scratch / name for name, _ in _DefenderScratch.OUTPUTS]
    relatives += [stage / (row["file"] + ".rejected") for row in entry["sources"]]
    relatives += [stage / "work" / row["file"] for row in entry["outputs"]]
    relatives += [stage / entry["receipt_file"], Path("work-" + "r" * 40 + "-" + "0" * 16) / WORK_MARKER]
    units = lambda value: len(str(value).encode("utf-16-le")) // 2
    # Sibling stage/workspace paths replace the target's final component.
    sibling = max(units(path) for path in relatives) - units(Path(target).name)
    published = max(units(row["file"]) + 1 for row in entry["sources"] + entry["outputs"])
    return max(sibling, published, units(entry["receipt_file"]) + 1)


def bootstrap_preflight(entry, target):
    pp = _local_module("path_preflight")
    source_bytes = sum(row["bytes"] for row in entry["sources"])
    output_bytes = sum(row["bytes"] for row in entry["outputs"])
    # Reserve the *enforced expansion ceiling*, not only the expected small outputs.
    # Explicit zeros: baseline creates no mods, generated files or snapshots.
    costs = dict(partial_downloads=source_bytes, quarantine=source_bytes,
                 extraction=entry["limits"]["output_bytes"], tool_install=source_bytes + output_bytes,
                 mo2_mods=0, generated_outputs=0, snapshots=0, rollback=16 << 20)
    try:
        allowance = _bootstrap_suffix_units(entry, target)
        return pp.preflight([{"kind": kind, "path": str(target), "bytes": costs[kind]} for kind in pp.KINDS],
                            probe=lambda path: pp.inspect_path(path, suffix_units=allowance))
    except pp.PreflightError as exc:
        raise ToolchainError("TOOLCHAIN_" + exc.code, exc.detail) from None


def _scan_clean(record):
    fields = {"exit_code", "reason", "root_exited", "tree_clean", "post_exit", "signature_before", "signature_after",
              "threats", "stdout_sha256", "stdout_utf8_valid"}
    return (isinstance(record, dict) and set(record) == fields
            and type(record["exit_code"]) is int and record["exit_code"] == 0 and record["reason"] == "PASS"
            and record["root_exited"] is True and record["tree_clean"] is True and record["post_exit"] == "POST_EXIT_EMPTY"
            and record["stdout_utf8_valid"] is True and isinstance(record["stdout_sha256"], str)
            and HEX64.fullmatch(record["stdout_sha256"]) is not None and record["threats"] == []
            and isinstance(record["signature_before"], str) and re.fullmatch(r"[0-9]+(?:\.[0-9]+){1,5}", record["signature_before"]) is not None
            and record["signature_before"] == record["signature_after"])


def _file_inventory(rows, root):
    root = _plain_dir(root)
    names = {r["file"] for r in rows}
    if {p.name for p in root.iterdir()} != names:
        raise ToolchainError("TOOLCHAIN_SCAN_CONTENT", "scan root must contain exactly the pinned files")
    out = []
    for row in sorted(rows, key=lambda r: r["file"]):
        if _hash_file(root / row["file"], row["bytes"]) != row["sha256"]:
            raise ToolchainError("TOOLCHAIN_TOOL_HASH_MISMATCH", row["file"])
        out.append({k: row[k] for k in ("file", "bytes", "sha256")})
    return out


def _defender_environment(scratch):
    """Resolve machine locations through Windows, never inherited environment."""
    import ctypes
    from ctypes import wintypes as w
    if os.name != "nt":
        raise OSError("Windows system locations unavailable")
    import winreg
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    locations = []
    for name in ("GetWindowsDirectoryW", "GetSystemDirectoryW"):
        query = getattr(kernel, name)
        query.argtypes, query.restype = (w.LPWSTR, w.UINT), w.UINT
        buffer = ctypes.create_unicode_buffer(32768)
        length = query(buffer, len(buffer))
        if not 0 < length < len(buffer):
            raise OSError("Windows directory query failed")
        locations.append(_plain_dir(Path(buffer.value)))
    windows, system = locations
    # Known-folder APIs expand some defaults through the caller's environment.
    # Use the machine's literal 64-bit registry paths instead; never expand them.
    folders = []
    for suffix, name in (("", "ProgramFilesDir"), (r"\Explorer\Shell Folders", "Common AppData")):
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion" + suffix,
                            0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as key:
            value, kind = winreg.QueryValueEx(key, name)
        if (kind != winreg.REG_SZ or not isinstance(value, str) or "%" in value or
                not Path(value).is_absolute() or len(Path(value).drive) != 2):
            raise OSError("Windows machine directory is not a literal local path")
        folders.append(_plain_dir(Path(value)))
    program_files, program_data = folders
    env = {"SystemRoot": str(windows), "windir": str(windows), "SystemDrive": windows.drive,
           "ProgramFiles": str(program_files), "ProgramData": str(program_data), "ALLUSERSPROFILE": str(program_data),
           "TEMP": str(scratch), "TMP": str(scratch), "USERPROFILE": str(scratch)}
    return system / "WindowsPowerShell/v1.0/powershell.exe", env


class _DefenderScratch(Workspace):
    """Pre-create scanner/profile outputs; never adopt child-created files."""
    RUN_ID = "defender-scan"
    OUTPUTS = (("AppData", True), ("AppData/Local", True), ("AppData/Roaming", True),
               ("AppData/Local/Microsoft", True), ("AppData/Local/Microsoft/Windows", True),
               ("AppData/Local/Microsoft/Windows/PowerShell", True),
               ("AppData/Local/Microsoft/Windows/PowerShell/StartupProfileData-NonInteractive", False),
               ("MpCmdRun.log", False))

    def __init__(self, parent):
        super().__init__(parent, self.RUN_ID)
        self.owned = []
        # Observed Windows PowerShell startup-profile and MpCmdRun log paths.
        for name, directory in self.OUTPUTS:
            path = self.path / name
            if directory:
                os.mkdir(path)
                identity = _identity(os.lstat(path))
            else:
                with open(path, "xb") as output:
                    identity = _identity(os.fstat(output.fileno()))
            if identity is None:
                raise ToolchainError("TOOLCHAIN_ROLLBACK_RETAINED", "scanner output creation identity unavailable")
            self.owned.append((path, identity, directory))

    def discard(self):
        self.check()
        # Validate every ancestor before enumerating its children, and all
        # identities before deleting anything. Unknown/replaced outputs stay.
        children = {self.path: {WORK_MARKER}}
        for path, identity, directory in self.owned:
            st = os.lstat(path)
            if (_reparse(st) or _identity(st) != identity or
                    (directory and not stat.S_ISDIR(st.st_mode)) or
                    (not directory and (not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or st.st_size > 1 << 20))):
                raise ToolchainError("TOOLCHAIN_ROLLBACK_RETAINED", "scanner output identity or bound changed")
            children.setdefault(path.parent, set()).add(path.name)
            if directory:
                children.setdefault(path, set())
        for path, names in children.items():
            if {p.name for p in path.iterdir()} != names:
                raise ToolchainError("TOOLCHAIN_ROLLBACK_RETAINED", "undeclared scanner output retained")
        for path, identity, directory in reversed(self.owned):
            if _identity(os.lstat(path)) != identity:
                raise ToolchainError("TOOLCHAIN_ROLLBACK_RETAINED", "scanner output changed before cleanup")
            os.rmdir(path) if directory else os.unlink(path)
        return super().discard()


_DEFENDER_ENV_KEYS = sorted(("SystemRoot", "windir", "SystemDrive", "ProgramFiles", "ProgramData",
                             "ALLUSERSPROFILE", "TEMP", "TMP", "USERPROFILE"))
_DEFENDER_WRAPPER = "scripts/development/Defender-Scan.ps1"


def _defender_wrapper_identity():
    path = Path(__file__).resolve().parents[1] / _DEFENDER_WRAPPER
    return {"path": _DEFENDER_WRAPPER, "sha256": _sha256(_read_plain(path, MANIFEST_LIMIT))}


def _defender_argv(shell, root):
    script = Path(__file__).resolve().parents[1] / _DEFENDER_WRAPPER
    return [str(shell), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(script), "-Path", str(root)]


def scan_tool_files(api, root, rows):
    """Defender's one on-demand/no-remediation route; rehash both sides of scan."""
    before = _file_inventory(rows, root)
    code, raw, record, error_code = None, b"", None, None
    argv, environment_keys = None, []
    wrapper, error_details = None, None
    phase = "SCRATCH_SETUP_FAILED"
    try:
        scratch = _DefenderScratch(Path(root).parent)
        phase = "SYSTEM_ENVIRONMENT_UNAVAILABLE"
        shell, env = _defender_environment(scratch.path)
        argv = _defender_argv(shell, root)
        wrapper = _defender_wrapper_identity()
        environment_keys = sorted(env)
        phase = "SCAN_START_FAILED"
        code, raw = run_bounded(api, argv, scratch.path, env, 960, 1 << 16)
        record = parse_manifest(raw)
    except Exception as exc:
        if phase == "SCRATCH_SETUP_FAILED":
            error_code = phase
            error_details = {"original_code": getattr(exc, "code", type(exc).__name__)}
            record = {"reason": phase}
        elif isinstance(exc, ToolchainError):
            if exc.code == "TOOLCHAIN_CLEANUP_UNPROVEN":
                raise
            error_code = exc.code
        elif isinstance(exc, OSError):
            record = {"reason": phase}
            error_code = phase
        else:
            raise
    if code != 0 or not _scan_clean(record):
        handoff = {"action": "STOP; owner/vendor must resolve Defender result; no retry, exclusion, policy change or hash-only override",
                   "tool": "7zip", "version": "26.03", "publisher": "Igor Pavlov (ip7z/7zip)",
                   "source": "https://github.com/ip7z/7zip/releases/tag/26.03", "files": before,
                   "scan_exit_code": record.get("exit_code") if isinstance(record, dict) else None,
                   "scan_reason": record.get("reason") if isinstance(record, dict) else "UNKNOWN",
                   "wrapper_exit_code": code, "wrapper_stdout_sha256": _sha256(raw),
                   "scan_error_code": error_code,
                   "scan_error_details": error_details, "wrapper": wrapper,
                   "argv": argv, "environment_keys": environment_keys,
                   "scan_result": record}
        raise ToolchainError("TOOLCHAIN_DEFENDER_REFUSED", "Defender scan is unknown, failed or detected content", handoff)
    _file_inventory(rows, root)
    scratch.discard()
    return {"files": before, "result": record, "argv": argv, "environment_keys": environment_keys, "wrapper": wrapper}


def scan_evidence_gate(entry, root):
    """Offline reuse requires scans bound to every presently rehashed tool byte."""
    try:
        root = _plain_dir(Path(root))
        receipt = parse_manifest(_read_plain(Path(root) / entry["receipt_file"], MANIFEST_LIMIT))
        evidence = receipt["supply_chain"]
        if not isinstance(evidence, dict) or set(evidence) != {"sidecar_sha256", "sources", "outputs"} or evidence["sidecar_sha256"] != SUPPLY_CHAIN_SHA256:
            raise ValueError()
        wrapper = _defender_wrapper_identity()
        for key in ("sources", "outputs"):
            scan = evidence[key]
            expected = [{k: row[k] for k in ("file", "bytes", "sha256")} for row in sorted(entry[key], key=lambda row: row["file"])]
            if (not isinstance(scan, dict) or set(scan) != {"files", "result", "argv", "environment_keys", "wrapper"}
                    or scan["files"] != expected or not _scan_clean(scan["result"])
                    or scan["environment_keys"] != _DEFENDER_ENV_KEYS
                    or scan["wrapper"] != wrapper
                    or not isinstance(scan["argv"], list) or len(scan["argv"]) != 9
                    or not all(isinstance(arg, str) and "\x00" not in arg for arg in scan["argv"])):
                raise ValueError()
        source = Path(evidence["sources"]["argv"][-1])
        if (not source.is_absolute() or source.parent != root.parent
                or not re.fullmatch(r"\.7zip-stage-[0-9a-f]{32}", source.name)):
            raise ValueError()
        shell, _ = _defender_environment(root)
        for key, scanned_root in (("sources", source), ("outputs", source / "work")):
            argv = evidence[key]["argv"]
            script = Path(argv[6])
            expected = _defender_argv(shell, scanned_root)
            # Keep the original dispatch as evidence, but toolkit installation
            # roots are not identity. Only the fixed relative wrapper and bytes are.
            if (not script.is_absolute() or script.parts[-3:] != Path(_DEFENDER_WRAPPER).parts
                    or argv[:6] != expected[:6] or argv[7:] != expected[7:]):
                raise ValueError()
    except (ToolchainError, OSError, ValueError, KeyError, TypeError):
        raise ToolchainError("TOOLCHAIN_SCAN_EVIDENCE_INVALID", "baseline has no matching clean source/output scans; never adopt or execute it") from None
    return evidence


def bootstrap_scan_first(api, target):
    """Internal bounded child: fixed downloads, source scan, extract, output scan.

    Failed child stages stay as evidence. No stage from a prior attempt is adopted
    or deleted; the parent's creation-identity cleanup remains the only rollback.
    """
    import base64
    manifest = baseline_manifest(api)
    supply_chain_gate(manifest)
    entry = baseline_entry(manifest)
    target = api._seven_zip_plain_root(Path(target))
    parent = _plain_dir(target.parent)
    cwd = _plain_dir(Path.cwd())
    # The parent owns the lock and workspace. Direct CLI use cannot create them.
    if (cwd.parent != parent or not re.fullmatch(r"work-[A-Za-z0-9_.-]{1,40}-[0-9a-f]{16}", cwd.name)
            or not os.path.lexists(parent / LOCK_NAME) or not os.path.lexists(cwd / WORK_MARKER)
            or os.path.lexists(target)):
        raise ToolchainError("TOOLCHAIN_CHILD_CONTEXT", "fresh parent-owned lock/workspace required")
    lock = parse_manifest(_read_plain(parent / LOCK_NAME, 4096))
    marker = _read_plain(cwd / WORK_MARKER, 4096)
    if (not isinstance(lock, dict) or set(lock) != {"run_id", "manifest_sha256"}
            or lock["manifest_sha256"] != BASELINE_MANIFEST_SHA256
            or not isinstance(lock["run_id"], str) or not RUN_ID.fullmatch(lock["run_id"])
            or marker != WORK_MARKER_BYTES + lock["run_id"].encode("ascii") + b"\n"):
        raise ToolchainError("TOOLCHAIN_CHILD_CONTEXT", "lock/workspace run identity mismatch")
    bootstrap_preflight(entry, target)
    stage = parent / (".7zip-stage-" + secrets.token_hex(16))
    os.mkdir(stage)
    for row in entry["sources"]:
        api._seven_zip_download(row["url"], stage / row["file"], row["bytes"], row["sha256"])
    source_scan = scan_tool_files(api, stage, entry["sources"])
    work = stage / "work"
    os.mkdir(work)
    argv = [str(stage / "7zr.exe"), "x", str(stage / "7z2603-x64.exe"),
            "-o" + str(work), "-y", "7z.exe", "7z.dll", "License.txt"]
    # Rehash immediately before dispatch; the preceding scanner is not identity.
    for row in entry["sources"]:
        if _hash_file(stage / row["file"], row["bytes"]) != row["sha256"]:
            raise ToolchainError("TOOLCHAIN_TOOL_HASH_MISMATCH", row["file"])
    code, stdout = api.newinstall_native(argv, entry["limits"]["seconds"], stage)
    if code != 0:
        raise ToolchainError("TOOLCHAIN_PROVISION_FAILED", "pinned extraction failed; installer was never executed")
    output_scan = scan_tool_files(api, work, entry["outputs"])
    for row in entry["outputs"]:
        os.rename(work / row["file"], stage / row["file"])
    os.rmdir(work)
    # Source files may have changed while extraction ran, so rehash the whole set.
    files = _file_inventory(entry["sources"] + entry["outputs"], stage)
    pins = {r["file"]: [r["url"], r["bytes"], r["sha256"]] for r in entry["sources"]}
    pins["tag"] = entry["version"]
    receipt = {"schema": "modops.seven-zip-bootstrap.v1", "pins": pins,
               "sources": {r["file"]: {"bytes": r["bytes"], "sha256": r["sha256"]} for r in entry["sources"]},
               "outputs": {r["file"]: {"bytes": r["bytes"], "sha256": r["sha256"]} for r in files},
               "native_extraction": {"argv": argv, "exit_code": code, "stdout_bytes": len(stdout),
                                     "stdout_base64": base64.b64encode(stdout).decode("ascii")},
               "supply_chain": {"sidecar_sha256": SUPPLY_CHAIN_SHA256, "sources": source_scan, "outputs": output_scan}}
    with open(stage / entry["receipt_file"], "xb") as fh:
        fh.write(_canonical(receipt))
        fh.flush()
        os.fsync(fh.fileno())
    verify_tool(entry, stage)
    scan_evidence_gate(entry, stage)
    if api._seven_zip_managed_valid(stage) is None:
        raise ToolchainError("TOOLCHAIN_PROVISION_FAILED", "staged receipt does not match the original pinned contract")
    _plain_dir(parent)
    if os.path.lexists(target):
        raise ToolchainError("TOOLCHAIN_ROOT_DRIFT", "destination appeared; preserve both paths")
    os.rename(stage, target)
    verify_tool(entry, target)
    scan_evidence_gate(entry, target)
    return {"status": "PROVISIONED", "sidecar_sha256": SUPPLY_CHAIN_SHA256, "files": files}


def _main():
    import argparse
    parser = argparse.ArgumentParser(description="Internal scan-first baseline child; not a pipeline enablement route")
    parser.add_argument("command", choices=("ensure-tools",))
    parser.add_argument("--root", required=True)
    args = parser.parse_args()
    try:
        print(json.dumps(bootstrap_scan_first(_local_module("modops"), args.root), sort_keys=True))
        return 0
    except Exception as exc:
        # No raw exception/path text. Preserve the exact structured scan handoff.
        print(json.dumps({"status": "REFUSED", "code": getattr(exc, "code", type(exc).__name__),
                          "handoff": exc.record if isinstance(exc, ToolchainError) else None}, sort_keys=True))
        return 1


if __name__ == "__main__":
    raise SystemExit(_main())

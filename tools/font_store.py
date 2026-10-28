"""Private, exact-byte font-library store for the owner's dedicated disposable trials.

The policy remains the sole closed admission list. Only the listed fontconfig and SWF
members are copied; translations and other third-party content are neither imported
nor included in the private staged ZIP. No file from this store ships in a bundle.
"""
from __future__ import annotations

from contextlib import contextmanager
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import stat
import tempfile
import uuid
import zipfile

api = _modops_api
DEFAULT_ROW = "cht-university-base"
SCHEMA = "modops.font-store.v1"
SELECTION_SCHEMA = "modops.font-store-selection.v1"
ARCHIVE = "library.zip"
RECEIPT = "manifest.json"
SELECTION = "selection.json"
MAX_MEMBERS = 8
MAX_SWF = 32 << 20
MAX_CONFIG = 1 << 20
MAX_SOURCE_ENTRIES = 10000
MAX_ARCHIVE = 4 << 30
REPARSE = 0x400


def refuse(code, detail):
    raise api.ModopsError(code, detail)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _sha_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _json(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")


def _plain(path, *, file=False, missing=False):
    """Reject reparse ancestors, junctions, links, multiple-name files and unsafe paths."""
    path = Path(path)
    if not path.is_absolute() or ".." in path.parts:
        refuse("FONT_PATH_UNSAFE", "font path must be absolute without parent traversal")
    current = Path(path.anchor)
    absent = False
    for i, part in enumerate(path.parts[1:]):
        current /= part
        if absent:
            continue
        try:
            st = current.lstat()
        except FileNotFoundError:
            if missing:
                absent = True
                continue
            refuse("FONT_PATH_UNSAFE", "font path is missing")
        except OSError:
            refuse("FONT_PATH_UNSAFE", "font path metadata is unreadable")
        if stat.S_ISLNK(st.st_mode) or getattr(st, "st_file_attributes", 0) & REPARSE:
            refuse("FONT_PATH_UNSAFE", "font path crosses a reparse point")
        final = i == len(path.parts) - 2
        if final and file:
            if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
                refuse("FONT_PATH_UNSAFE", "font source is not a plain, single-link file")
        elif not stat.S_ISDIR(st.st_mode):
            refuse("FONT_PATH_UNSAFE", "font path crosses a non-directory")
    return path


def store_root(*, create=False):
    local = api.toolkit_sibling("autonomy")._local_appdata()
    if local is None or not Path(local).is_absolute():
        refuse("FONT_STORE_UNAVAILABLE", "Windows local data location is unavailable")
    root = Path(local) / "SkyrimModOps" / "font-store"
    _plain(root, missing=True)
    if create:
        root.mkdir(parents=True, exist_ok=True)
        _plain(root)
    return root


def rows(policy):
    items = api.toolkit_sibling("autonomy").font_rows(policy)
    return {r["id"]: r for r in items if isinstance(r, dict) and r.get("kind") == "local"}


def selected_id(policy):
    selection = store_root() / SELECTION
    _plain(selection, file=True, missing=True)
    if not selection.exists():
        value = DEFAULT_ROW
    else:
        try:
            raw = selection.read_bytes()
            if len(raw) > 4096:
                raise ValueError("oversized selection")
            data = json.loads(raw.decode("utf-8"))
            if set(data) != {"schema", "row"} or data["schema"] != SELECTION_SCHEMA:
                raise ValueError("invalid selection")
            value = data["row"]
        except (OSError, UnicodeError, ValueError, TypeError, AttributeError):
            refuse("FONT_SELECTION_UNKNOWN", "font selection is unreadable or invalid")
    if not isinstance(value, str) or value not in rows(policy):
        refuse("FONT_SELECTION_UNKNOWN", "font selection does not name one admitted local policy row")
    return value


def selected_row(policy):
    return rows(policy)[selected_id(policy)]


def _selection_idle():
    root = api.AUTOPILOT_MO2_ROOT
    if not root:
        return
    if not isinstance(root, str) or not Path(root).is_absolute():
        refuse("FONT_SELECTION_ACTIVE", "the dedicated instance setting is not an absolute path")
    lock = Path(root) / "modops" / "new-installs" / api.NI_LOCK
    if api.ni_lookup(lock) != "absent":
        refuse("FONT_SELECTION_ACTIVE", "the dedicated instance has an installer lease")


def select(policy, row_id):
    if not isinstance(row_id, str) or row_id not in rows(policy):
        refuse("FONT_SELECTION_UNKNOWN", "font row not admitted by the current policy")
    _selection_idle()
    root = store_root(create=True)
    path = root / SELECTION
    _plain(path, file=True, missing=True)
    raw = _json({"schema": SELECTION_SCHEMA, "row": row_id})
    if path.exists() and path.read_bytes() == raw:
        return row_id
    # Only a private toolkit setting changes; no policy, consent or MO2 file changes.
    temp = root / (".selection-" + uuid.uuid4().hex)
    try:
        with temp.open("xb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        _plain(path, file=True, missing=True)
        _selection_idle()
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)
    return row_id


def _wanted(row):
    result = {row["fontconfig"]["path"]: row["fontconfig"]["sha256"]}
    for path, value in row["members"].items():
        result[path] = value if isinstance(value, str) else value["sha256"]
    if len(result) > MAX_MEMBERS:
        refuse("FONT_ROW_INVALID", "font row has too many members")
    return result


def _read_file(path, limit):
    _plain(path, file=True)
    with path.open("rb") as stream:
        raw = stream.read(limit + 1)
    if len(raw) > limit:
        refuse("FONT_MEMBER_LIMIT", "font member exceeds its size limit")
    return raw


def _folder_members(folder, row):
    _plain(folder)
    wanted = _wanted(row)
    actual = {}
    count = 0
    for parent, dirs, files in os.walk(folder, followlinks=False):
        for name in dirs + files:
            count += 1
            if count > MAX_SOURCE_ENTRIES:
                refuse("FONT_MEMBER_LIMIT", "source folder has too many entries")
            item = Path(parent) / name
            _plain(item, file=name in files)
            if name in files:
                rel = item.relative_to(folder).as_posix()
                key = rel.casefold()
                if key in actual:
                    refuse("FONT_MEMBER_INVALID", "duplicate casefolded member")
                actual[key] = item
    known = {key.casefold() for key in wanted}
    if any(k.endswith((".swf", ".gfx")) and k not in known for k in actual):
        refuse("FONT_MEMBER_INVALID", "unlisted SWF or GFX in source")
    if not known <= set(actual):
        refuse("FONT_MEMBER_MISSING", "source misses an admitted font member")
    return {path: _read_file(actual[path.casefold()], MAX_CONFIG if path.lower().endswith(".txt") else MAX_SWF)
            for path in wanted}, len(actual) - len(wanted)


def _archive_members(archive, row, root):
    supply = api.toolkit_sibling("autonomy_supply")
    archive = _plain(archive, file=True)
    if archive.suffix.lower() not in (".zip", ".7z", ".rar") or archive.stat().st_size > MAX_ARCHIVE:
        refuse("FONT_ARCHIVE_INVALID", "unsupported or over-limit font source archive")
    exe = None
    if archive.suffix.lower() != ".zip":
        exe = api.ensure_seven_zip(allow_bootstrap=False)  # never download a tool during import
    wanted = _wanted(row)
    with tempfile.TemporaryDirectory(dir=root, prefix=".read-") as temp:
        work = Path(temp)
        try:
            limits = api.ni_default_limits()
            kind, entries = supply.list_archive(archive, limits, work, seven_zip=exe)
            api.ni_layout([(parts, size is None) for parts, size in entries], "font archive")
        except (OSError, ValueError, api.ModopsError):
            refuse("FONT_ARCHIVE_INVALID", "font archive listing failed")
        found = {}
        for parts, size in entries:
            if size is None:
                continue
            for offset, item in enumerate(parts):
                if item.casefold() != "interface":
                    continue
                rel = "/".join(parts[offset:])
                if rel.casefold() in {x.casefold() for x in wanted}:
                    found.setdefault(rel.casefold(), []).append((parts, size))
            if parts[-1].casefold().endswith((".swf", ".gfx")):
                if not any("/".join(parts[i:]).casefold() in {x.casefold() for x in wanted}
                           for i, part in enumerate(parts) if part.casefold() == "interface"):
                    refuse("FONT_MEMBER_INVALID", "unlisted SWF or GFX in archive")
        if set(found) != {x.casefold() for x in wanted} or any(len(x) != 1 for x in found.values()):
            refuse("FONT_MEMBER_MISSING", "archive must contain every font member once")
        result = {}
        for path in wanted:
            parts, size = found[path.casefold()][0]
            if size > (MAX_CONFIG if path.lower().endswith(".txt") else MAX_SWF):
                refuse("FONT_MEMBER_LIMIT", "font archive member exceeds limit")
            with tempfile.TemporaryDirectory(dir=work, prefix="member-") as member_dir:
                try:
                    target, _ = supply._extract_member(archive, kind, parts, size, Path(member_dir), limits, work, seven_zip=exe)
                    result[path] = _read_file(target, MAX_CONFIG if path.lower().endswith(".txt") else MAX_SWF)
                except (OSError, api.ModopsError):
                    refuse("FONT_ARCHIVE_INVALID", "font archive extraction failed")
        return result, sum(size is not None for _, size in entries) - len(wanted)


def _verify(row, members):
    wanted = _wanted(row)
    if set(members) != set(wanted) or any(sha(raw) != wanted[name] for name, raw in members.items()):
        refuse("FONT_MEMBER_HASH", "at least one font member differs from the admitted policy SHA256")
    font = api.toolkit_sibling("font_coverage")
    autonomy = api.toolkit_sibling("autonomy")
    config = row["fontconfig"]["path"]
    decoded = font.decode_config(members[config])
    if decoded is None:
        refuse("FONT_CONFIG_INVALID", "fontconfig is not decodable")
    targets = font.fontlib_targets(decoded)
    for path, pin in row["members"].items():
        if path.casefold().removeprefix("interface/") not in targets:
            refuse("FONT_CONFIG_INVALID", "pinned fontconfig does not load a pinned SWF")
        try:
            font.font_swf_proof(members[path], autonomy.font_pin(sha(members[path])) if isinstance(pin, dict) else None)
        except font.FontError:
            refuse("FONT_SWF_INVALID", "font SWF failed the exact-tag admission")
    actual_swf = {p.casefold(): (p, sha(raw)) for p, raw in members.items() if p.lower().endswith(".swf")}
    match, _ = autonomy.font_row_match([row], actual_swf, {config.casefold(): sha(members[config])},
                                      community="owner-supplied")
    if match is not row:
        refuse("FONT_ROW_MISMATCH", "verified members do not uniquely match the admitted font row")


def _sealed_zip(path, members):
    with zipfile.ZipFile(path, "x", compression=zipfile.ZIP_STORED, allowZip64=True) as z:
        for name, raw in sorted(members.items()):
            meta = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            meta.compress_type = zipfile.ZIP_STORED
            meta.external_attr = 0o600 << 16
            z.writestr(meta, raw)


def _receipt(row, members, archive):
    return {"schema": SCHEMA, "row": row["id"],
            "row_sha256": sha(_json(row)), "archive_sha256": _sha_file(archive),
            "files": {k: {"sha256": sha(v), "size": len(v)} for k, v in sorted(members.items())}}


def stored(policy, row_id):
    row = rows(policy).get(row_id)
    if row is None:
        refuse("FONT_SELECTION_UNKNOWN", "font row not admitted by current policy")
    directory = store_root() / row_id
    _plain(directory, missing=True)
    if not directory.is_dir():
        refuse("FONT_STORE_MISSING", "import the selected font library before starting the dedicated trial")
    archive, receipt = directory / ARCHIVE, directory / RECEIPT
    raw = _read_file(receipt, 64 << 10)
    try:
        manifest = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeError):
        refuse("FONT_STORE_CHANGED", "stored font receipt invalid")
    if not isinstance(manifest, dict) or set(manifest) != {"schema", "row", "row_sha256", "archive_sha256", "files"}:
        refuse("FONT_STORE_CHANGED", "stored font receipt malformed")
    if manifest["schema"] != SCHEMA or manifest["row"] != row_id or manifest["row_sha256"] != sha(_json(row)):
        refuse("FONT_STORE_CHANGED", "stored font policy binding changed")
    members = {path: _read_file(directory / "members" / Path(*path.split("/")),
                                MAX_CONFIG if path.lower().endswith(".txt") else MAX_SWF)
               for path in _wanted(row)}
    _verify(row, members)
    if manifest["files"] != {k: {"sha256": sha(v), "size": len(v)} for k, v in sorted(members.items())}:
        refuse("FONT_STORE_CHANGED", "stored file receipt does not match")
    _plain(archive, file=True)
    if archive.stat().st_size > MAX_ARCHIVE:
        refuse("FONT_STORE_CHANGED", "stored font archive is too large")
    try:
        with zipfile.ZipFile(archive) as z:
            infos = z.infolist()
            if len(infos) != len(members) or set(z.namelist()) != set(members):
                refuse("FONT_STORE_CHANGED", "stored archive has extra, missing or duplicate members")
            for info in infos:
                if info.file_size != len(members[info.filename]) or z.read(info.filename) != members[info.filename]:
                    refuse("FONT_STORE_CHANGED", "stored archive content changed")
    except (zipfile.BadZipFile, zipfile.LargeZipFile, EOFError, OSError, RuntimeError):
        refuse("FONT_STORE_CHANGED", "stored font archive cannot be read")
    if _sha_file(archive) != manifest["archive_sha256"]:
        refuse("FONT_STORE_CHANGED", "stored archive SHA256 changed")
    return archive, manifest


def import_font(policy, source, row_id=None):
    row_id = row_id or selected_id(policy)
    row = rows(policy).get(row_id)
    if row is None:
        refuse("FONT_SELECTION_UNKNOWN", "font row not admitted by policy")
    root = store_root(create=True)
    source = Path(source)
    if source.is_dir():
        members, ignored = _folder_members(source, row)
    else:
        members, ignored = _archive_members(source, row, root)
    _verify(row, members)
    dest = root / row_id
    _plain(dest, missing=True)
    if dest.exists():
        archive, receipt = stored(policy, row_id)
        if receipt["files"] != {k: {"sha256": sha(v), "size": len(v)} for k, v in sorted(members.items())}:
            refuse("FONT_STORE_CHANGED", "an existing immutable font store differs")
        return {"row": row_id, "archive": str(archive), "sha256": receipt["archive_sha256"], "ignored_other_members": ignored, "already_present": True}
    with tempfile.TemporaryDirectory(dir=root, prefix=".import-") as temp:
        stage = Path(temp)
        for name, raw in members.items():
            dest_file = stage / "members" / Path(*name.split("/"))
            dest_file.parent.mkdir(parents=True, exist_ok=True)
            with dest_file.open("xb") as stream:
                stream.write(raw)
        bundle = stage / ARCHIVE
        _sealed_zip(bundle, members)
        receipt = _receipt(row, members, bundle)
        (stage / RECEIPT).write_bytes(_json(receipt))
        _plain(dest, missing=True)
        if dest.exists():
            refuse("FONT_STORE_CHANGED", "font store was concurrently created")
        os.rename(stage, dest)  # same-volume, create-only publication; no overwrite
    stored(policy, row_id)
    return {"row": row_id, "archive": str(dest / ARCHIVE), "sha256": receipt["archive_sha256"], "ignored_other_members": ignored, "already_present": False}


def inspect(policy, source):
    """Run the existing read-only SWF inspector, writing an unadmitted proposal locally."""
    root = store_root(create=True)
    source = Path(source)
    _plain(source, file=not source.is_dir())
    rid = "proposed-" + uuid.uuid4().hex[:12]
    folder = root / rid
    candidate = {"id": rid, "files": [], "archives": []}
    if source.is_dir():
        for item in (source / "Interface").iterdir():
            _plain(item, file=True)
            if item.suffix.lower() in (".swf", ".gfx"):
                candidate["files"].append({"path": str(item), "sha256": None})
            elif item.name.casefold() == "fontconfig.txt":
                candidate["fontconfig"] = {"path": str(item), "sha256": None}
    else:
        candidate["archives"] = [{"path": str(source), "sha256": None}]
    spec = {"schema": "modops.font-inspect-input.v1", "libraries": [candidate], "corpus": []}
    with tempfile.TemporaryDirectory(dir=root, prefix=".inspect-input-") as temp:
        info = Path(temp) / "input.json"
        info.write_bytes(_json(spec))
        path = Path(__file__).with_name("font_inspect.py")
        loader = importlib.util.spec_from_file_location("_modops_private_font_inspect", path)
        module = importlib.util.module_from_spec(loader)
        loader.loader.exec_module(module)
        try:
            report_hash, report = module.run(info, folder)
        except module.InspectError as exc:
            refuse("FONT_INSPECT_REFUSED", str(exc))
    detail = report["libraries"][0]
    # A review proposal is NOT an admitted policy row; no pin object is invented.
    filenames = (detail["archives"][0].get("files", []) if detail["archives"] else detail["files"])
    configs = (detail["archives"][0].get("fontconfigs", []) if detail["archives"] else
               ([{"name": "Interface/fontconfig.txt", **detail["fontconfig"]}] if detail["fontconfig"] else []))
    proposed = {"admitted": False, "requires_reviewed_policy_commit": True,
                "row": {"kind": "local", "id": rid, "label": source.stem, "entries": ["owner_archive"],
                        "fontconfig": {"path": "Interface/fontconfig.txt", "sha256": configs[0]["sha256"]} if configs else None,
                        "members": {"Interface/" + Path(x["name"]).name: x["sha256"] for x in filenames if x.get("sha256") and x["name"].lower().endswith(".swf")}},
                "inspection_report_sha256": report_hash}
    (folder / "proposed-row.json").write_bytes(_json(proposed))
    return str(folder / "proposed-row.json")


def _stage_guard(run, target):
    """Read-only checks shared by both publication boundaries; never adopt a run."""
    ap = api.toolkit_sibling("autopilot")
    if (api.launch_restore_pending(target) or
            any(api.ni_lookup(run / name) != "absent" for name in (ap.RUN_MARKER, ap.RunOwnership.NAME))):
        refuse("FONT_STAGE_ACTIVE", "a run or launch-restore marker already exists")
    identity = api.dedicated_check(target, only={"U1", "P3", "P4", "P5", "P6", "P8", "P9", "P10"})
    if identity["ok"] is not True:
        refuse("FONT_STAGE_TARGET_INVALID", "dedicated-instance identity is not proven")


@contextmanager
def _stage_claim(p):
    """Borrow the installer's O_EXCL name so a pipeline cannot own this target mid-copy."""
    lock = p.target / "modops" / "new-installs" / api.NI_LOCK
    _plain(lock.parent, missing=True)
    try:
        lock.parent.mkdir()
        created = True
        parent_id = api.ni_file_id(lock.parent)
    except FileExistsError:
        created = False
    try:
        token = os.urandom(32)
        try:
            with api.ni_create(lock) as stream:
                st = os.fstat(stream.fileno())
                identity = [st.st_dev, st.st_ino]
                stream.write(token)
                stream.flush()
                os.fsync(stream.fileno())
        except FileExistsError:
            refuse("FONT_STAGE_ACTIVE", "another installer or pre-run copy holds this instance")
        def verify():
            _plain(lock, file=True)
            if api.ni_file_id(lock) != identity or lock.read_bytes() != token:
                refuse("FONT_STAGE_ACTIVE", "pre-run ownership changed; the foreign lock is retained")
        try:
            yield verify
        finally:
            verify()
            lock.unlink()
    finally:
        if created:
            _plain(lock.parent)
            if api.ni_file_id(lock.parent) != parent_id:
                refuse("FONT_STAGE_ACTIVE", "pre-run lease folder changed; it is retained")
            try:
                lock.parent.rmdir()
            except OSError:
                if not any(lock.parent.iterdir()):
                    raise


def _stage_present(output, expected):
    if api.ni_lookup(output) == "absent":
        return False
    try:
        _plain(output, file=True)
        matches = api.sha256_file(output) == expected
    except (OSError, api.ModopsError):
        matches = False
    if not matches:
        refuse("FONT_STAGE_CONFLICT", "an existing download is not the exact stored archive")
    return True


def stage_for_run(run, downloads, target, trial, runtime, *, series_spent=None, observed_launch=False):
    """Pre-run equivalent of placing an owner-supplied archive in dedicated downloads.

    No run, journal, consent or policy is created. The installer lease excludes an
    owned pipeline while copying; the later normal preflight admits the archive.
    """
    # Windows rename never replaces a racing destination.
    if os.name != "nt":
        refuse("FONT_STAGE_TARGET_INVALID", "exclusive Windows rename is required")
    ap = api.toolkit_sibling("autopilot")
    p = ap.DownloadsPreflight.inspect(run, downloads, target, trial, runtime, series_spent=series_spent,
                                      runtime_request=dict(ap.OBSERVED_REQUEST) if observed_launch else None)
    if observed_launch and (p.runtime_refusal is not None or p.runtime_plan is None):
        return None
    autonomy = api.toolkit_sibling("autonomy")
    if not autonomy.font_gate_open(p.snapshot, *p.policy, launch=observed_launch, launch_trial=observed_launch):
        return None
    # POSIX rename would replace; never fall back to those semantics.
    run, target = Path(run), Path(target)
    _plain(run, missing=True)
    _plain(target)
    _stage_guard(run, target)
    lock = target / "modops" / "new-installs" / api.NI_LOCK
    if api.ni_lookup(lock) != "absent":
        refuse("FONT_STAGE_ACTIVE", "an existing installer lease prevents pre-run staging")
    # The same preflight snapshot decides whether the library can be admitted.
    if p.downloads != p.target / "downloads" and (p.mo2_downloads is None or p.downloads != p.mo2_downloads):
        refuse("FONT_STORE_DOWNLOADS_UNSAFE", "downloads must be the dedicated MO2 downloads directory")
    if not api._acq_within(p.downloads, p.target):
        refuse("FONT_STORE_DOWNLOADS_UNSAFE", "downloads must be under the dedicated instance")
    row_id = p.bound_font_row()
    archive, receipt = stored(p.policy[1], row_id)
    if "owner_supplied" not in p.policy[1]["acquisition"]["routes"]:
        refuse("FONT_ROUTE_DISABLED", "owner-supplied route not enabled")
    output = p.downloads / ("modops-font-" + row_id + ".zip")
    result = {"row": row_id, "path": str(output), "sha256": receipt["archive_sha256"]}
    if p.owner_active():
        raise ap.Stop("FONT_OWNER_ACTIVE", "DEFER", 4)
    p.before_mutation()
    _stage_guard(run, target)
    if _stage_present(output, receipt["archive_sha256"]):
        return dict(result, code="FONT_STAGE_PRESENT", already_present=True)
    p.root_check()
    with _stage_claim(p) as claim:
        _stage_guard(run, target)
        temp = output.with_name("." + output.name + "." + uuid.uuid4().hex + ".tmp")
        created = False
        try:
            with archive.open("rb") as src, temp.open("xb") as dst:
                created = True
                h = hashlib.sha256()
                while block := src.read(1 << 20):
                    h.update(block)
                    dst.write(block)
                dst.flush()
                os.fsync(dst.fileno())
            if h.hexdigest() != receipt["archive_sha256"]:
                refuse("FONT_STORE_CHANGED", "font store changed while copying")
            if p.owner_active():
                raise ap.Stop("FONT_OWNER_ACTIVE", "DEFER", 4)
            p.before_mutation()
            _stage_guard(run, target)
            claim()
            if _stage_present(output, receipt["archive_sha256"]):
                return dict(result, code="FONT_STAGE_PRESENT", already_present=True)
            try:
                os.rename(temp, output)
            except FileExistsError:
                if _stage_present(output, receipt["archive_sha256"]):
                    return dict(result, code="FONT_STAGE_PRESENT", already_present=True)
                refuse("FONT_STAGE_CONFLICT", "the racing download disappeared before verification")
        finally:
            if created:
                temp.unlink(missing_ok=True)
        if api.sha256_file(output) != receipt["archive_sha256"]:
            refuse("FONT_STAGE_CONFLICT", "font download failed post-write verification")
    return dict(result, code="FONT_STAGED", already_present=False)

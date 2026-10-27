"""S1b: read-only runtime identity and explicit machine-bound configuration inputs.

S1's inventory and objective remain unchanged. Qualification is a separate, closed
matrix decision; observing a file never adds a supported row or grants rights.
"""
import copy
import ctypes
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys

MATRIX = Path(__file__).resolve().parents[1] / "config" / "runtime-support-matrix.json"
SCHEMA = "modops.supported-runtime.v1"
HEX = re.compile(r"[0-9a-f]{64}")
VERSION = re.compile(r"\d+\.\d+\.\d+\.\d+")
DATA_SUFFIXES = {".esm", ".esp", ".esl", ".bsa", ".ba2"}
INVALIDATES = ["plan", "acquisition", "installation", "qa", "promotion"]


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def is_hash(value):
    return isinstance(value, str) and HEX.fullmatch(value) is not None


def load_matrix(path=MATRIX):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("duplicate matrix key")
            result[key] = value
        return result
    with Path(path).open("rb") as stream:
        raw = stream.read((1 << 20) + 1)
    if len(raw) > 1 << 20:
        raise ValueError("matrix too large")
    value = json.loads(raw, object_pairs_hook=unique)
    validate_matrix(value)
    return value


def _mapping(value, runtime):
    return (isinstance(value, dict) and set(value) == {"version", "runtime", "source", "evidence_sha256"}
            and isinstance(value["version"], str) and bool(value["version"])
            and value["runtime"] == runtime and isinstance(value["source"], str)
            and value["source"].startswith("https://") and is_hash(value["evidence_sha256"]))


def validate_matrix(matrix):
    if (not isinstance(matrix, dict) or set(matrix) != {"schema", "revision", "default_game", "windows", "games"}
            or matrix["schema"] != "modops.runtime-support-matrix.v1"
            or type(matrix["revision"]) is not int or matrix["revision"] < 1
            or not isinstance(matrix["windows"], list) or not isinstance(matrix["games"], list)):
        raise ValueError("matrix schema")
    seen = set()
    for row in matrix["windows"]:
        if (not isinstance(row, dict) or set(row) != {"system", "architecture", "build", "ubr", "qualification_sha256"}
                or row["system"] != "Windows" or row["architecture"] != "x64"
                or not isinstance(row["build"], str) or not re.fullmatch(r"10\.0\.\d+", row["build"])
                or type(row["ubr"]) is not int or row["ubr"] < 0 or not is_hash(row["qualification_sha256"])):
            raise ValueError("Windows qualification row")
        key = (row["build"], row["ubr"])
        if key in seen:
            raise ValueError("duplicate Windows row")
        seen.add(key)
    seen, tuples = set(), set()
    keys = {"id", "store", "edition", "runtime", "file_version", "status", "qualification_sha256", "executable_sha256",
            "data_sha256", "languages", "skse", "crash_logger", "required_plugin_abis", "reshade", "reason"}
    for row in matrix["games"]:
        if not isinstance(row, dict) or set(row) != keys:
            raise ValueError("game row schema")
        if any(not isinstance(row[k], str) or not row[k] for k in ("id", "store", "edition", "runtime", "file_version", "reason")):
            raise ValueError("game row identity")
        key = (row["store"], row["edition"], row["runtime"])
        if row["id"] in seen or key in tuples or not VERSION.fullmatch(row["file_version"]):
            raise ValueError("duplicate or malformed game row")
        seen.add(row["id"])
        tuples.add(key)
        if row["status"] not in ("QUALIFIED", "NOT_QUALIFIED"):
            raise ValueError("game qualification state")
        if row["status"] == "QUALIFIED":
            if (any(not is_hash(row[k]) for k in ("qualification_sha256", "executable_sha256", "data_sha256"))
                    or not isinstance(row["languages"], list) or not row["languages"]
                    or any(not isinstance(v, str) or not re.fullmatch(r"[a-z][a-z0-9_-]{1,31}", v) for v in row["languages"])
                    or not _mapping(row["skse"], row["runtime"])
                    or row["crash_logger"] is not None and not _mapping(row["crash_logger"], row["runtime"])
                    or row["required_plugin_abis"] is not None and (
                        not isinstance(row["required_plugin_abis"], list) or not row["required_plugin_abis"]
                        or any(not _mapping(v, row["runtime"]) for v in row["required_plugin_abis"]))
                    or row["reshade"] != {"status": "NOT_SELECTED"}):
                raise ValueError("incomplete game qualification")
    if matrix["default_game"] not in seen:
        raise ValueError("default row absent")


def hash_file(path, limit=32 << 30, check=lambda: None):
    """Hash plain files only, bounded and checked for replacement while reading."""
    path = Path(path)
    for parent in (path, *path.parents):
        info = parent.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
            raise ValueError("reparse input")
    before = path.stat()
    if not stat.S_ISREG(before.st_mode) or before.st_size > limit:
        raise ValueError("non-file or size limit")
    value, total = hashlib.sha256(), 0
    with path.open("rb") as stream:
        while True:
            check()
            chunk = stream.read(1 << 20)
            if not chunk:
                break
            total += len(chunk)
            if total > limit:
                raise ValueError("file grew beyond limit")
            value.update(chunk)
        opened = os.fstat(stream.fileno())
    after = path.stat()
    fields = ("st_dev", "st_ino", "st_size", "st_mtime_ns")
    if total != before.st_size or any(getattr(before, k) != getattr(other, k) for other in (opened, after) for k in fields):
        raise ValueError("input changed while reading")
    return value.hexdigest()


def data_inventory(root, check=lambda: None):
    data = Path(root) / "Data"
    before = data.stat()
    rows, names = [], set()
    for index, path in enumerate(data.iterdir()):
        check()
        if index >= 20000:
            raise ValueError("data entry limit")
        if path.suffix.lower() not in DATA_SUFFIXES:
            continue
        key = path.name.casefold()
        if key in names:
            raise ValueError("ambiguous data name")
        names.add(key)
        rows.append({"name_sha256": hashlib.sha256(key.encode()).hexdigest(), "sha256": hash_file(path, check=check)})
    for name in ("Skyrim.ccc", "Skyrim.ini"):
        path = Path(root) / name
        if path.exists():
            rows.append({"name_sha256": hashlib.sha256(name.casefold().encode()).hexdigest(), "sha256": hash_file(path, 1 << 20, check)})
    after = data.stat()
    if before.st_mtime_ns != after.st_mtime_ns or not rows:
        raise ValueError("data inventory incomplete or changed")
    return sorted(rows, key=lambda row: row["name_sha256"])


def stat_identity(root, check=lambda: None):
    """Cheap change detector between full captures; never a content qualification."""
    root = Path(root)
    fields = ("st_dev", "st_ino", "st_size", "st_mtime_ns")
    def observe(path, *, directory=False, optional=False):
        check()
        try:
            info = path.lstat()
        except FileNotFoundError:
            if optional:
                return None
            raise
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
            raise ValueError("reparse identity input")
        if not (stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode)):
            raise ValueError("identity input type")
        return [getattr(info, field) for field in fields]
    for parent in root.parents:
        observe(parent, directory=True)
    root_stat = observe(root, directory=True, optional=True)
    data = root / "Data"
    data_stat = observe(data, directory=True, optional=True)
    rows = {}
    for name in ("SkyrimSE.exe", "Skyrim.ccc", "Skyrim.ini"):
        rows[name] = observe(root / name, optional=True)
    if root.parent.name.casefold() == "common" and root.parent.parent.name.casefold() == "steamapps":
        rows["steam-manifest"] = observe(root.parent.parent / "appmanifest_489830.acf", optional=True)
    names = set()
    if data_stat is not None:
        for index, path in enumerate(data.iterdir()):
            check()
            if index >= 20000:
                raise ValueError("data entry limit")
            if path.suffix.lower() not in DATA_SUFFIXES:
                continue
            key = path.name.casefold()
            if key in names:
                raise ValueError("ambiguous data name")
            names.add(key)
            rows["data/" + key] = observe(path)
    if (root_stat != observe(root, directory=True, optional=True)
            or data_stat != observe(data, directory=True, optional=True)):
        raise ValueError("identity directory changed")
    return digest({"root": root_stat, "data": data_stat, "files": rows})


def steam_state(root):
    """Read only the selected app manifest; never Steam account/config files.

    Values are whitelisted; raw manifest bytes and their digest are not returned.
    LastOwner and other account identifiers must not enter machine evidence.
    """
    root = Path(root)
    if root.parent.name.casefold() != "common" or root.parent.parent.name.casefold() != "steamapps":
        return None
    manifest = root.parent.parent / "appmanifest_489830.acf"
    before = hash_file(manifest, 1 << 20)
    with manifest.open("rb") as stream:
        raw = stream.read((1 << 20) + 1)
    if len(raw) > 1 << 20 or hashlib.sha256(raw).hexdigest() != before:
        raise ValueError("manifest changed")
    text = raw.decode("utf-8-sig")
    tokens = re.findall(r'"((?:\\.|[^"\\])*)"|([{}])|(\S+)', text)
    stack, objects = [], {}
    pending = None
    for quoted, brace, bare in tokens:
        if bare:
            raise ValueError("unrecognized manifest token")
        if brace == "{":
            if pending is None:
                raise ValueError("manifest object without key")
            stack.append(pending)
            pending = None
        elif brace == "}":
            if pending is not None or not stack:
                raise ValueError("unbalanced manifest")
            stack.pop()
        elif pending is None:
            pending = quoted.casefold()
        else:
            key = tuple(stack) + (pending,)
            if key in objects:
                raise ValueError("duplicate manifest value")
            objects[key], pending = quoted, None
    if stack or pending is not None:
        raise ValueError("incomplete manifest")
    def get(key):
        return objects.get(("appstate", key))
    if get("appid") != "489830" or get("installdir") != root.name:
        raise ValueError("manifest install mismatch")
    result = {key: get(key) for key in ("buildid", "stateflags", "lastupdated", "autoupdatebehavior", "bytestodownload", "bytesdownloaded")}
    if any(value is None or not re.fullmatch(r"\d{1,20}", value) for value in result.values()):
        raise ValueError("Steam update indicators unknown")
    language = objects.get(("appstate", "userconfig", "language"))
    if language is None or not re.fullmatch(r"[a-z][a-z0-9_-]{1,31}", language):
        raise ValueError("Steam language unknown")
    result["language"] = language
    return result


def windows_state():
    if os.name != "nt":
        return {"system": sys.platform, "architecture": None, "build": None, "ubr": None}
    import winreg
    version = sys.getwindowsversion()
    # SYSTEM_INFO begins with processor architecture (WORD); ample aligned storage.
    info = (ctypes.c_ulonglong * 8)()
    ctypes.windll.kernel32.GetNativeSystemInfo(ctypes.byref(info))
    arch = ctypes.cast(ctypes.byref(info), ctypes.POINTER(ctypes.c_ushort))[0]
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion") as key:
        ubr = winreg.QueryValueEx(key, "UBR")[0]
    return {"system": "Windows", "architecture": "x64" if arch == 9 else "UNSUPPORTED",
            "build": f"{version.major}.{version.minor}.{version.build}", "ubr": ubr}


def pagefile_state():
    """Configured sizes only; no path, account data, registry write or child."""
    if os.name != "nt":
        return None
    import winreg
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Memory Management") as key:
        values, kind = winreg.QueryValueEx(key, "PagingFiles")
    if kind != winreg.REG_MULTI_SZ or not isinstance(values, list):
        raise ValueError("pagefile configuration unknown")
    rows = []
    for value in values:
        match = re.fullmatch(r".+\s+(\d+)\s+(\d+)", value)
        if not match:
            raise ValueError("pagefile sizes unknown")
        low, high = map(int, match.groups())
        if (low == 0) != (high == 0) or low > high:
            raise ValueError("pagefile sizes invalid")
        rows.append({"mode": "SYSTEM_MANAGED" if high == 0 else "FIXED_LIMITS", "initial_mib": low, "maximum_mib": high})
    return {"configured": sorted(rows, key=lambda r: (r["mode"], r["initial_mib"], r["maximum_mib"])),
            "allocated_bytes": None, "allocation_status": "UNKNOWN", "mutation_allowed": False}


def collect_runtime(api, root=None, check=lambda: None):
    """Local facts only. All errors become named unknown fields, never guessed values."""
    unknown = []
    def capture(field, operation):
        try:
            return operation()
        except (OSError, ValueError, TypeError, AttributeError):
            unknown.append(field)
            return None
    os_state = capture("os", windows_state)
    pagefile = capture("pagefile", pagefile_state)
    discovery = capture("game.path", lambda: api.discover_game(api.InventoryProbe())) if root is None else None
    if root is None and discovery and discovery["state"] == "FOUND":
        root = discovery["path"]
    game = {"state": "ABSENT" if root is None else "FOUND", "install_root_sha256": None, "install_root": None,
            "executable_sha256": None, "file_version": None, "runtime": None, "store": None, "edition": None,
            "language": None, "data": None, "data_sha256": None, "update": None}
    if root is not None:
        root = Path(root)
        game.update(install_root_sha256=api.path_digest(root), install_root=api.redact_path(root, api.known_folder_path(api.FOLDERID_PROFILE)))
        game["executable_sha256"] = capture("game.executable_sha256", lambda: hash_file(root / "SkyrimSE.exe", 256 << 20, check))
        game["file_version"] = capture("game.file_version", lambda: api.read_file_version(str(root / "SkyrimSE.exe")))
        game["update"] = capture("game.update", lambda: steam_state(root))
        if game["update"] is not None:
            game["store"], game["language"] = "Steam", game["update"]["language"]
        game["data"] = capture("game.data", lambda: data_inventory(root, check))
        if game["data"] is not None:
            game["data_sha256"] = digest(game["data"])
        matrix = capture("matrix", load_matrix)
        # Edition/runtime are matrix labels, not a purchased-DLC or ownership claim.
        matches = [r for r in matrix["games"] if r["store"] == game["store"] and r["file_version"] == game["file_version"]] if matrix else []
        if len(matches) == 1:
            game["edition"], game["runtime"] = matches[0]["edition"], matches[0]["runtime"]
    return {"os": os_state, "game": game, "pagefile": pagefile, "unknown": sorted(unknown)}


def configuration_variants(inventory, runtime):
    gpu = inventory.get("primary_gpu", {})
    body = {"display": inventory.get("primary_display"), "driver_version": gpu.get("driver_version"),
            "vram_bytes": gpu.get("vram_bytes"), "ram_bytes": inventory.get("memory", {}).get("ram_bytes"),
            "cpu": inventory.get("cpu"), "cpu_bottleneck": {"status": "UNKNOWN", "measurement": None},
            "vram_headroom": {"status": "UNKNOWN", "measured_peak_bytes": None}, "pagefile": runtime.get("pagefile"),
            "texture_resolution_alternatives": [1024, 2048, 4096],
            "ini_alternatives": [{"id": "display-native", "resolution": inventory.get("primary_display"),
                                  "frame_budget_ms": inventory.get("objective", {}).get("effective_budget_ms")},
                                 {"id": "owner-supplied", "sha256": None, "status": "UNKNOWN"}],
            "selection_status": "UNSELECTED", "requires": ["variant_content_sha256", "measured_resource_cost", "T6"]}
    return body | {"sha256": digest(body)}


def qualify(runtime, matrix):
    """No writes. Required unknowns stay UNKNOWN; absent/unsupported rows are NOT_QUALIFIED."""
    reasons, status, row_id = [], "QUALIFIED", None
    try:
        validate_matrix(matrix)
    except (ValueError, TypeError):
        return {"status": "NOT_QUALIFIED", "reasons": ["MATRIX_INVALID"], "row": None}
    os_state, game = runtime.get("os"), runtime.get("game")
    if not isinstance(os_state, dict) or any(os_state.get(k) is None for k in ("system", "architecture", "build", "ubr")):
        reasons.append("OS_IDENTITY_UNKNOWN")
        status = "UNKNOWN"
    elif not any(all(os_state.get(k) == row[k] for k in ("system", "architecture", "build", "ubr")) for row in matrix["windows"]):
        reasons.append("OS_BUILD_NOT_QUALIFIED")
    if not isinstance(game, dict) or game.get("state") != "FOUND":
        reasons.append("GAME_INSTALL_ABSENT_OR_UNRECOGNIZED")
    else:
        rows = [r for r in matrix["games"] if all(game.get(k) == r[k] for k in ("store", "edition", "runtime"))]
        if len(rows) != 1:
            reasons.append("GAME_TUPLE_NOT_QUALIFIED")
        else:
            row = rows[0]
            row_id = row["id"]
            if row["status"] != "QUALIFIED":
                reasons.append("GAME_ROW_NOT_QUALIFIED")
            else:
                for key in ("executable_sha256", "file_version", "data_sha256"):
                    if game.get(key) != row[key]:
                        reasons.append("GAME_" + key.upper() + "_MISMATCH")
                if game.get("language") not in row["languages"]:
                    reasons.append("GAME_LANGUAGE_NOT_QUALIFIED")
        if (not is_hash(game.get("install_root_sha256")) or not isinstance(game.get("data"), list) or not game["data"]
                or digest(game["data"]) != game.get("data_sha256")):
            reasons.append("GAME_IDENTITY_UNKNOWN")
            status = "UNKNOWN"
        update = game.get("update")
        if game.get("store") == "Steam":
            keys = ("buildid", "stateflags", "lastupdated", "autoupdatebehavior", "bytestodownload", "bytesdownloaded", "language")
            if not isinstance(update, dict) or any(update.get(k) is None for k in keys):
                reasons.append("GAME_UPDATE_UNKNOWN")
                status = "UNKNOWN"
            elif update["stateflags"] != "4" or update["bytestodownload"] != update["bytesdownloaded"]:
                reasons.append("GAME_UPDATE_PENDING")
    if runtime.get("unknown"):
        reasons.extend("UNKNOWN_" + name for name in runtime["unknown"])
        status = "UNKNOWN"
    if reasons and status == "QUALIFIED":
        status = "NOT_QUALIFIED"
    return {"status": status, "reasons": sorted(set(reasons)), "row": row_id}


def supported_inventory(inventory, runtime, matrix, previous=None):
    """Bind S1, OS, game/update, pagefile and alternatives, invalidating all dependents."""
    decision = qualify(runtime, matrix)
    variants = configuration_variants(inventory, runtime)
    body = copy.deepcopy({"matrix_sha256": digest(matrix), "machine": inventory.get("fingerprint"), "objective": inventory.get("objective"),
                          "runtime": runtime, "variants": variants})
    # Free capacity is observed, not identity; it changes with unrelated downloads.
    if isinstance(body["objective"], dict):
        body["objective"] = {k: v for k, v in body["objective"].items() if k != "observed"}
    current = digest(body)
    status, reasons = decision["status"], decision["reasons"][:]
    if not inventory.get("fingerprint", {}).get("complete") or inventory.get("objective", {}).get("status") != "DERIVED":
        status = "UNKNOWN"
        reasons.append("MACHINE_INPUT_UNKNOWN")
    if runtime.get("pagefile") is None:
        status = "UNKNOWN"
        reasons.append("PAGEFILE_UNKNOWN")
    if previous is not None:
        if not valid_binding(previous) or previous["status"] == "HARD_STOP":
            status, reasons = "HARD_STOP", ["PREVIOUS_BINDING_INVALID"]
        elif previous["binding_sha256"] != current:
            old_game = previous["binding"]["runtime"]["game"] or {}
            game = runtime.get("game") or {}
            drift = any(old_game.get(k) != game.get(k) for k in ("executable_sha256", "file_version", "runtime", "data_sha256"))
            status, reasons = ("HARD_STOP", ["GAME_IDENTITY_DRIFT"]) if drift else ("NOT_QUALIFIED", ["MACHINE_BINDING_CHANGED"])
    expected_row = next((row for row in matrix.get("games", []) if row.get("id") == (decision["row"] or matrix.get("default_game"))), {})
    handoff = None if status == "QUALIFIED" else {"failed_prerequisites": reasons, "row": decision["row"],
        "expected": {"default_game": matrix.get("default_game"), "matrix_sha256": body["matrix_sha256"],
                     "game": {key: expected_row.get(key) for key in ("id", "store", "edition", "runtime", "file_version",
                                                                   "executable_sha256", "data_sha256", "languages")},
                     "windows": [{key: row.get(key) for key in ("system", "architecture", "build", "ubr")} for row in matrix.get("windows", [])]},
        "observed": runtime.get("game"), "observed_os": runtime.get("os"),
        "action": "Start a separate new run only after supported inputs or exact qualification evidence changes. Game install/account/update/downgrade actions are owner-only; no automatic retry."}
    return {"schema": SCHEMA, "status": status, "reasons": reasons, "binding": body, "binding_sha256": current,
            "invalidates": [] if status == "QUALIFIED" else INVALIDATES[:], "handoff": handoff,
            "qualification_scope": "BASE_GAME_SKSE", "runtime_accepted": False, "authorizes_mutation": False}


def valid_binding(value):
    try:
        return (isinstance(value, dict) and value.get("schema") == SCHEMA
                and value.get("status") in ("QUALIFIED", "NOT_QUALIFIED", "UNKNOWN", "HARD_STOP")
                and is_hash(value.get("binding_sha256")) and digest(value["binding"]) == value["binding_sha256"]
                and (isinstance(value["binding"]["runtime"]["game"], dict)
                     or value["binding"]["runtime"]["game"] is None and value["status"] != "QUALIFIED"))
    except (KeyError, ValueError, TypeError):
        return False


def capture_supported(api, *, root=None, previous=None, check=lambda: None):
    inventory = api.build_inventory(api.collect_inventory(api.InventoryProbe()))
    runtime = collect_runtime(api, root, check)
    return supported_inventory(inventory, runtime, load_matrix(), previous)

"""Synthetic MO2 instances for the modops tests (standard library only; never touches a real instance)."""
import configparser
import contextlib
import hashlib
import os
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import modops  # noqa: E402

LISTS = {"modlist": "modlist.txt", "plugins": "plugins.txt", "loadorder": "loadorder.txt", "archives": "archives.txt"}


def _bytes(value) -> bytes:
    return value if isinstance(value, bytes) else value.encode("utf-8")


# Tests never read the owner's real launcher model choice (%APPDATA%\SkyrimModOps\model.json) or Nexus API key, and
# never ask Nexus for a download list's file names.
os.environ["MODOPS_NO_MODEL_CONFIG"] = "1"
os.environ["MODOPS_NO_NEXUS_KEY"] = "1"
os.environ["MODOPS_NEXUS_OFFLINE"] = "1"


def make_mo2(tmp, mods=None, meta=None, profiles=None, ini=None) -> Path:
    """Build a fake MO2 root under `tmp`.

    mods:     {mod name: {relative path: bytes or text}}
    meta:     {mod name: {meta.ini [General] key: value}}
    profiles: {profile name: {"modlist" | "plugins" | "loadorder" | "archives": bytes or text}}
    ini:      ModOrganizer.ini content
    """
    mo2 = Path(tmp) / "MO2"
    (mo2 / "mods").mkdir(parents=True, exist_ok=True)
    (mo2 / "profiles").mkdir(exist_ok=True)
    for name, files in (mods or {}).items():
        (mo2 / "mods" / name).mkdir(parents=True, exist_ok=True)
        for rel, data in files.items():
            path = mo2 / "mods" / name / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(_bytes(data))
    for name, values in (meta or {}).items():
        cfg = configparser.ConfigParser(interpolation=None)
        cfg.optionxform = str
        cfg["General"] = {k: str(v) for k, v in values.items()}
        (mo2 / "mods" / name).mkdir(parents=True, exist_ok=True)
        with open(mo2 / "mods" / name / "meta.ini", "w", encoding="utf-8") as fh:
            cfg.write(fh, space_around_delimiters=False)
    for name, lists in (profiles or {}).items():
        pdir = mo2 / "profiles" / name
        pdir.mkdir(parents=True, exist_ok=True)
        for key, data in lists.items():
            (pdir / LISTS[key]).write_bytes(_bytes(data))
    if ini is not None:
        (mo2 / "ModOrganizer.ini").write_bytes(_bytes(ini))
    return mo2


def tree_hashes(root) -> dict:
    """{relative posix path: sha256} for every file under root, to prove a command wrote nothing."""
    root = Path(root)
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(root.rglob("*")) if p.is_file()}


@contextlib.contextmanager
def fake_tasklist(csv_text=""):
    """Replace the process listing so the tool guard sees only `csv_text`."""
    saved = modops.tasklist_csv
    modops.tasklist_csv = lambda: csv_text
    try:
        yield
    finally:
        modops.tasklist_csv = saved


OLD_BUILD, NEW_BUILD = 1700000000, 1790000000  # inside and after SKSE 2.3.1's "must be recompiled" window


def _pe(exports: dict, timestamp: int) -> bytes:
    """A minimal PE32+ image with one section holding a named export table (enough for modops.PEFile)."""
    names = sorted(exports)
    n, rva = len(names), 0x1000
    afuncs, anames, aords = 40, 40 + 4 * n, 40 + 8 * n
    pos, name_at, data_at = aords + 2 * n, [], []
    for name in names:
        name_at.append(pos)
        pos += len(name) + 1
    for name in names:
        data_at.append(pos)
        pos += len(exports[name])
    sec = bytearray(pos)
    struct.pack_into("<IIIII", sec, 20, n, n, rva + afuncs, rva + anames, rva + aords)
    for i, name in enumerate(names):
        struct.pack_into("<I", sec, afuncs + 4 * i, rva + data_at[i])
        struct.pack_into("<I", sec, anames + 4 * i, rva + name_at[i])
        struct.pack_into("<H", sec, aords + 2 * i, i)
        sec[name_at[i]:name_at[i] + len(name)] = name.encode()
        sec[data_at[i]:data_at[i] + len(exports[name])] = exports[name]
    head = bytearray(0x200)
    head[0:2] = b"MZ"
    struct.pack_into("<I", head, 0x3C, 0x40)
    head[0x40:0x44] = b"PE\0\0"
    struct.pack_into("<HHIIIHH", head, 0x44, 0x8664, 1, timestamp, 0, 0, 240, 0x2022)
    struct.pack_into("<H", head, 0x58, 0x20B)
    struct.pack_into("<II", head, 0x58 + 112, rva, 40)
    struct.pack_into("<8sIIII", head, 0x58 + 240, b".edata", len(sec), rva, len(sec), 0x200)
    return bytes(head) + bytes(sec)


def skse_dll(verdict: str, name: str = "Plugin") -> bytes:
    """DLL bytes that modops.skse_plugin_info judges as `verdict` (LOADS, LOADS_UNVERIFIED, REJECT or LEGACY_SE_ONLY)."""
    if verdict == "LEGACY_SE_ONLY":
        return _pe({"SKSEPlugin_Query": b"\xc3"}, NEW_BUILD)
    al, s629, v5 = modops.AL_POST_AE, modops.STRUCTS_POST_629, modops.EX_ADDRESS_LIBRARY_V5
    ind, ind_ex, build = {"LOADS": (al | s629, v5, NEW_BUILD), "LOADS_UNVERIFIED": (al | s629, 0, NEW_BUILD),
                          "REJECT": (al | s629, 0, OLD_BUILD)}[verdict]
    data = bytearray(848)
    struct.pack_into("<II", data, 0, 1, 1 << 24)
    data[8:8 + len(name)] = name.encode()
    struct.pack_into("<II", data, 772, ind_ex, ind)
    return _pe({"SKSEPlugin_Version": bytes(data)}, build)


def run(argv) -> int:
    """Run modops.main and return its exit code."""
    try:
        modops.main(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else 1
    return 0

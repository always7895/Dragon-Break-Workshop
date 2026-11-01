"""Synthetic MO2 instances for the modops tests (standard library only; never touches a real instance)."""
import configparser
import contextlib
import hashlib
import os
import struct
import sys
import tempfile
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
# Each test process owns its provider-stop namespace; TemporaryDirectory removes it at exit.
_provider_stops = tempfile.TemporaryDirectory(prefix="modops-provider-stops-")
os.environ["MODOPS_PROVIDER_STOP_DIR"] = str(Path(_provider_stops.name).resolve())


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


RSRC_RVA, RSRC_RAW = 0x1000, 0x200  # where exe_image puts its one .rsrc section (virtual address, file offset)


def manifest_xml(level: str = "asInvoker", *, element: bool = True, extra: str = "") -> bytes:
    """An application manifest (UTF-8, the shape Visual Studio writes) that asks for `level`; element=False writes none."""
    ask = f'<requestedExecutionLevel level="{level}" uiAccess="false"/>' if element else ""
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n' + extra
            + '<assembly xmlns="urn:schemas-microsoft-com:asm.v1" manifestVersion="1.0">\n'
            '  <trustInfo xmlns="urn:schemas-microsoft-com:asm.v3"><security><requestedPrivileges>' + ask + '</requestedPrivileges></security></trustInfo>\n'
            '</assembly>\n').encode("utf-8")


def exe_image(manifest=None, *, resources=None, pe32: bool = False, edit=None) -> bytes:
    """A minimal PE32+ image (PE32 with pe32=True) with one .rsrc section holding `resources` {type: {name: {language: bytes}}}; `manifest` (bytes) is the shorthand for
    {24: {1: {1033: manifest}}}, and no resources at all leaves the resource directory empty. `edit(head, section)` may change the header and section bytes (bytearrays) before
    they are joined, for the malformed cases. Enough for modops.PEFile.manifests."""
    tree = dict(resources or {})
    if manifest is not None:
        tree.setdefault(24, {})[1] = {1033: manifest}
    types = sorted(tree)
    pos = 16 + 8 * len(types)
    type_at, name_at, leaf_at, blob_at = {}, {}, {}, {}
    for t in types:
        type_at[t], pos = pos, pos + 16 + 8 * len(tree[t])
    for t in types:
        for n in sorted(tree[t]):
            name_at[t, n], pos = pos, pos + 16 + 8 * len(tree[t][n])
    for t in types:
        for n in sorted(tree[t]):
            for lang in sorted(tree[t][n]):
                leaf_at[t, n, lang], pos = pos, pos + 16
    for t in types:
        for n in sorted(tree[t]):
            for lang in sorted(tree[t][n]):
                blob_at[t, n, lang], pos = pos, pos + (len(tree[t][n][lang]) + 3) // 4 * 4
    sec = bytearray(pos if tree else 16)
    if tree:
        struct.pack_into("<IIHHHH", sec, 0, 0, 0, 0, 0, 0, len(types))
    for i, t in enumerate(types):
        struct.pack_into("<II", sec, 16 + 8 * i, t, 0x80000000 | type_at[t])
        struct.pack_into("<IIHHHH", sec, type_at[t], 0, 0, 0, 0, 0, len(tree[t]))
        for j, n in enumerate(sorted(tree[t])):
            struct.pack_into("<II", sec, type_at[t] + 16 + 8 * j, n, 0x80000000 | name_at[t, n])
            struct.pack_into("<IIHHHH", sec, name_at[t, n], 0, 0, 0, 0, 0, len(tree[t][n]))
            for k, lang in enumerate(sorted(tree[t][n])):
                data = tree[t][n][lang]
                struct.pack_into("<II", sec, name_at[t, n] + 16 + 8 * k, lang, leaf_at[t, n, lang])
                struct.pack_into("<IIII", sec, leaf_at[t, n, lang], RSRC_RVA + blob_at[t, n, lang], len(data), 0, 0)
                sec[blob_at[t, n, lang]:blob_at[t, n, lang] + len(data)] = data
    opt_size, dirs = (224, 0x58 + 96) if pe32 else (240, 0x58 + 112)
    head = bytearray(RSRC_RAW)
    head[0:2] = b"MZ"
    struct.pack_into("<I", head, 0x3C, 0x40)
    head[0x40:0x44] = b"PE\0\0"
    struct.pack_into("<HHIIIHH", head, 0x44, 0x14C if pe32 else 0x8664, 1, 0, 0, 0, opt_size, 0x2022)
    struct.pack_into("<H", head, 0x58, 0x10B if pe32 else 0x20B)
    struct.pack_into("<I", head, dirs - 4, 16)
    struct.pack_into("<II", head, dirs + 16, RSRC_RVA if tree else 0, len(sec) if tree else 0)
    struct.pack_into("<8sIIII", head, 0x58 + opt_size, b".rsrc", len(sec), RSRC_RVA, len(sec), RSRC_RAW)
    if edit is not None:
        edit(head, sec)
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

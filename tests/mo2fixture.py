"""Synthetic MO2 instances for the modops tests (standard library only; never touches a real instance)."""
import configparser
import contextlib
import hashlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import modops  # noqa: E402

LISTS = {"modlist": "modlist.txt", "plugins": "plugins.txt", "loadorder": "loadorder.txt", "archives": "archives.txt"}


def _bytes(value) -> bytes:
    return value if isinstance(value, bytes) else value.encode("utf-8")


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


def run(argv) -> int:
    """Run modops.main and return its exit code."""
    try:
        modops.main(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else 1
    return 0

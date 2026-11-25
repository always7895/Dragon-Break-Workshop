"""Normal GO/PLAY pinned first-run native component (offline, snapshot-owned).

No window automation. Noninteractive survival defaults are handled by a
version-pinned SKSE plugin built from checked source; other SKSE DLL modal
risks remain separately audited and must not be silently marked resolved.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from modops_shared import atomic_replace_bytes

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "tools" / "first_run" / "ModOpsFirstRun.cpp"
DLL = ROOT / "tools" / "first_run" / "dist" / "ModOpsFirstRun.dll"
POLICY = ROOT / "config" / "first-run-policy.json"
MOD_NAME = "ModOps - First Run"
REL = "SKSE/Plugins/ModOpsFirstRun.dll"
RECEIPT = ".modops-first-run.json"
SCHEMA = "modops.first-run.v1"


class FirstRunError(RuntimeError):
    pass


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_pin():
    """Read-only proof for the exact C++ source and ABI-compatible built DLL."""
    try:
        policy = json.loads(POLICY.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise FirstRunError("missing first-run policy") from exc
    if (policy.get("schema") != "modops.first-run-policy.v1" or
            policy.get("runtime") != "1.7.104" or
            policy.get("plugin") != "ModOpsFirstRun" or
            policy.get("mo2_mod") != MOD_NAME or
            policy.get("normal_go_play") is not True):
        raise FirstRunError("invalid normal GO/PLAY first-run policy")
    for path, key in ((SOURCE, "source_sha256"), (DLL, "dll_sha256")):
        if not path.is_file() or sha256(path) != policy.get(key):
            raise FirstRunError(f"first-run {key} pin mismatch")
    from modops_stability import parse_skse_version
    header = parse_skse_version(DLL)
    if (header.get("status") != "HEADER_OK" or
            header.get("name") != "ModOpsFirstRun" or
            not header.get("compatible")):
        raise FirstRunError("first-run native DLL header is not compatible")
    return policy


def _no_links(path: Path):
    if path.is_symlink() or getattr(path, "is_junction", lambda: False)():
        raise FirstRunError(f"first-run destination is a link: {path}")


def install(ctx):
    """Install/enable only a fully pinned new managed folder after GO snapshot.

    Never adopts existing unowned data, never launches a process and never
    touches the game root. GO rollback captures this managed folder beforehand.
    """
    policy = verify_pin()
    mods = Path(ctx.mo2) / "mods"
    folder = mods / MOD_NAME
    target = folder / REL
    receipt = folder / RECEIPT
    for component in (mods, folder, folder / "SKSE",
                      folder / "SKSE" / "Plugins", target, receipt):
        _no_links(component)
    if folder.exists() and not folder.is_dir():
        raise FirstRunError("first-run managed folder is not a directory")
    if folder.is_dir():
        if not receipt.is_file():
            # No adoption without an exact managed receipt: never overwrite.
            raise FirstRunError("first-run mod folder exists without owned receipt")
        try:
            saved = json.loads(receipt.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise FirstRunError("invalid first-run receipt") from exc
        if (not isinstance(saved, dict) or saved.get("schema") != SCHEMA or
                saved.get("name") != MOD_NAME or not target.is_file()):
            raise FirstRunError("existing first-run mod modified; refusing overwrite")
        on_disk = sha256(target)
        if saved.get("dll_sha256") == policy["dll_sha256"] and on_disk == policy["dll_sha256"]:
            return {"status": "EXACT", "path": str(target),
                    "sha256": policy["dll_sha256"]}
        # Upgrade only an unmodified older component: the DLL must still match the
        # receipt's own digest (or already be the new pin after an interrupted upgrade).
        if on_disk not in (saved.get("dll_sha256"), policy["dll_sha256"]):
            raise FirstRunError("existing first-run mod modified; refusing overwrite")
        _write_component(target, receipt, policy)
        return {"status": "UPGRADED", "path": str(target),
                "sha256": policy["dll_sha256"]}
    folder.mkdir(parents=True, exist_ok=False)
    _write_component(target, receipt, policy)
    return {"status": "INSTALLED", "path": str(target),
            "sha256": policy["dll_sha256"]}


def _write_component(target, receipt, policy):
    """Write the pinned DLL, verify it, then the receipt; each write is atomic."""
    atomic_replace_bytes(target, DLL.read_bytes(), make_parents=True, durable=True)
    if sha256(target) != policy["dll_sha256"]:
        raise FirstRunError("first-run installed DLL verification failed")
    saved = {"schema": SCHEMA, "name": MOD_NAME,
             "dll_sha256": policy["dll_sha256"],
             "source_sha256": policy["source_sha256"],
             "runtime": policy["runtime"], "normal_go_play": True,
             "file": REL}
    atomic_replace_bytes(receipt,
                         (json.dumps(saved, sort_keys=True, indent=2) + "\n").encode("utf-8"),
                         make_parents=True, durable=True)

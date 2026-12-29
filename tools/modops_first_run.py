"""Normal GO/PLAY pinned first-run native component (offline, snapshot-owned)."""
import json
from pathlib import Path
from modops_shared import (
    _E_OV, atomic_replace_bytes, enc_u, geq, gne, hash_file, is_dict, mk, ndict, ng, nisd, nisf, read_json,
)
from modops_tool_engine import ROOT
from modops_shared import mp
SOURCE = ROOT / 'tools/first_run/ModOpsFirstRun.cpp'
DLL = ROOT / 'tools/first_run/dist/ModOpsFirstRun.dll'
POLICY = ROOT / 'config/first-run-policy.json'
MOD_NAME = "ModOps - First Run"
REL = "SKSE/Plugins/ModOpsFirstRun.dll"
RECEIPT = ".modops-first-run.json"
SCHEMA = "modops.first-run.v1"
sha256 = hash_file
class FirstRunError(RuntimeError): pass
def verify_pin():
    try: policy = read_json(POLICY, encoding="utf-8")
    except _E_OV as exc: raise FirstRunError("missing first-run policy") from exc
    if gne(policy, "schema", "modops.first-run-policy.v1") or gne(policy, "runtime", "1.7.104") or gne(policy, "plugin",
            "ModOpsFirstRun") or gne(policy, "mo2_mod",
                    MOD_NAME) or policy.get("normal_go_play") is not True: raise FirstRunError("invalid normal GO/PLAY first-run policy")
    for path, key in ((SOURCE, "source_sha256"), (DLL, "dll_sha256")):
        if nisf(path) or sha256(path) != policy.get(key): raise FirstRunError(f"first-run {key} pin mismatch")
    header = __import__("modops_stability").parse_skse_version(DLL)
    if gne(header, "status", "HEADER_OK") or gne(header, "name", "ModOpsFirstRun") or ng(header,
            "compatible"): raise FirstRunError("first-run native DLL header is not compatible")
    return policy
def _no_links(path):
    if path.is_symlink() or getattr(path, "is_junction", lambda: False)(): raise FirstRunError(f"first-run destination is a link: {path}")
def install(ctx):
    policy = verify_pin()
    mods = mp(ctx)
    folder = mods / MOD_NAME
    target = folder / REL
    receipt = folder / RECEIPT
    for comp in (mods, folder, folder / "SKSE", folder / 'SKSE/Plugins', target, receipt): _no_links(comp)
    if folder.exists() and nisd(folder): raise FirstRunError("first-run managed folder is not a directory")
    if folder.is_dir():
        if nisf(receipt): raise FirstRunError("first-run mod folder exists without owned receipt")
        try: saved = read_json(receipt, encoding="utf-8")
        except _E_OV as exc: raise FirstRunError("invalid first-run receipt") from exc
        if ndict(saved) or gne(saved, "schema", SCHEMA) or gne(saved, "name",
                MOD_NAME) or nisf(target): raise FirstRunError("existing first-run mod modified; refusing overwrite")
        on_disk = sha256(target)
        _k0 = policy["dll_sha256"]
        if geq(saved, "dll_sha256", _k0) and on_disk == _k0: return {"status": "EXACT", "path": str(target), "sha256": _k0}
        if on_disk not in (saved.get("dll_sha256"), _k0): raise FirstRunError("existing first-run mod modified; refusing overwrite")
        _write_component(target, receipt, policy)
        return {"status": "UPGRADED", "path": str(target), "sha256": _k0}
    folder.mkdir(parents=True, exist_ok=False)
    _write_component(target, receipt, policy)
    return {"status": "INSTALLED", "path": str(target), "sha256": policy["dll_sha256"]}
def _write_component(target, receipt, policy):
    atomic_replace_bytes(target, DLL.read_bytes(), make_parents=True, durable=True)
    if sha256(target) != policy["dll_sha256"]: raise FirstRunError("first-run installed DLL verification failed")
    saved = mk('schema name dll_sha256 source_sha256 runtime normal_go_play file', SCHEMA, MOD_NAME, policy["dll_sha256"], policy["source_sha256"],
            policy["runtime"], True, REL)
    atomic_replace_bytes(receipt, enc_u(json.dumps(saved, sort_keys=True, indent=2) + "\n"), make_parents=True, durable=True)

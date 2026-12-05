"""F11: deleted navmeshes and deleted references (UDR) in the active load order, pure Python."""
import argparse
from pathlib import Path
from types import SimpleNamespace
from modops_vfs_engine import (DR_SCHEMA as SCHEMA, DR_REPORT as REPORT,
    DR_CACHE as CACHE, DR_CACHE_SCHEMA as CACHE_SCHEMA, DELETED_FLAG, GATE_OK,
    LIST_LIMIT, LOAD_ORDERS_KEPT, NAVMESH, OFFICIAL_CLEAN_MASTERS, QAC_ALLOWLIST,
    REFERENCES, WATCHED, XEDIT_NOT_RUN, _dr_key as _key, _implicit, _read_cache,
    _sha, _write, _xedit_status, dr_run as run, dr_scan_plugin as scan_plugin,
    dr_summary as summary, evaluate, load_order, qac_allowlist)
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    for opt, req in (("--mo2", True), ("--profile", True), ("--game", False), ("--cache", True), ("--output", True)): ap.add_argument(opt, type=Path, required=req, default=None if not req else ...)
    args = ap.parse_args(argv)
    report = run(SimpleNamespace(mo2=args.mo2, profile_dir=args.profile, game=args.game, catalogue=None), cache_path=args.cache, report_path=args.output)
    print(summary(report))
    for row in report["navmesh"]["winning_deleted"]: print(f"  FAIL {row['plugin']}: deleted NAVM {row['form_id']} ({row['origin']} {row['object_id']})")
    for plugin, count in sorted(report["udr"]["by_plugin"].items(), key=lambda kv: -kv[1])[:20]: print(f"  WARN {plugin}: {count} winning deleted reference(s)")
    return 1 if report["status"] == "FAIL" else 0
if __name__ == "__main__": raise SystemExit(main())

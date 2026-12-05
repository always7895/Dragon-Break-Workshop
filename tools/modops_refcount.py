"""Read-only placed-reference count across the active load order (E12)."""
import argparse, json, sys
from pathlib import Path
from modops_vfs_engine import (COUNTED_TYPES, ESL_FLAG, ESM_FLAG, FAIL_THRESHOLD,
    PERSISTENT_FLAG, SOURCE, TOP_N, _index_locations, active_plugins, count_plugin,
    count_refs, verdict)
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--mo2", type=Path, required=True)
    ap.add_argument("--profile", type=Path, required=True)
    ap.add_argument("--game-data", type=Path, default=None)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    res = count_refs(args.mo2, args.profile, args.game_data)
    if args.json:
        json.dump(res, sys.stdout, indent=2, ensure_ascii=False)
        sys.stdout.write("\n")
    else:
        print(f"status={res['status']} spec_count={res['spec_count']} total={res['total']} plugins={res['plugins']}\n{res.get('label', res.get('error', ''))}")
        for row in res["top"]: print(f"{row['count']:>9} {row['plugin']} [{row['provider']}]")
    return 0
if __name__ == "__main__": raise SystemExit(main())

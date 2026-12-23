"""Start-of-run redundancy check: bounded retention of toolkit-owned leftovers."""
import shutil
from modops_vfs_engine import LAST_GOOD, LEAN_SCHEMA as SCHEMA, _Run, backup_victims, default_runner, snapshots_since_good, lean_run as run, qa_run_victims

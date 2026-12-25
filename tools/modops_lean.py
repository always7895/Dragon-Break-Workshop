"""Start-of-run redundancy check: bounded retention of toolkit-owned leftovers."""
import shutil
from modops_vfs_engine import LAST_GOOD, LEAN_SCHEMA as SCHEMA, _Run, backup_victims, default_runner, os_backup_victims, retired_owned_mod_victims, shadowed_mod_victims, snapshots_since_good, lean_run as run, qa_run_victims

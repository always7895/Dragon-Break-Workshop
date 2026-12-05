"""Start-of-run redundancy check: bounded retention of toolkit-owned leftovers."""
import shutil
from modops_vfs_engine import (BACKUP_REF, KEEP_QA_RUNS, KEEP_RUNNER, KEEP_SAVES,
    KEEP_SNAPSHOTS, LEAN_SCHEMA as SCHEMA, RUNNER_FILE, RUN_NAME, TEMP_MAX_AGE,
    TEMP_PREFIXES, _Run, _backup_key, _catalogue_keep, _inside, is_link as _link,
    _listed_mods, _measure, _mtime, _mtime_ns, _newest, _unlock, backup_victims,
    default_runner, default_service_queue, empty_mod_victims, lean_run as run,
    orphan_report, qa_pass, qa_run_victims, referenced_backup_names, runner_victims,
    temp_victims)

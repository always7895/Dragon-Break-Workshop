"""Remove stale MO2 overwrite files that shadow generator outputs."""
from modops_shared import hash_file as _sha256
from modops_vfs_engine import (OW_QUARANTINE_MOD as QUARANTINE_MOD,
    OW_RECEIPT as RECEIPT, OW_RETENTION_DAYS as RETENTION_DAYS, OW_SCHEMA as SCHEMA,
    OW_USER_CONFIG_EXT as USER_CONFIG_EXT, is_link as _is_link, _is_behavior,
    _is_user_config, _load_receipt, _owning_mod, _prune_empty_dirs, _write_receipt,
    cleanup, pending, quarantine, scan)

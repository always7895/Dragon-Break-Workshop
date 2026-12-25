"""Remove stale MO2 overwrite files that shadow generator outputs."""
from modops_vfs_engine import (OW_QUARANTINE_MOD as QUARANTINE_MOD, OW_RECEIPT as RECEIPT, OW_SCHEMA as SCHEMA, _write_receipt, cleanup,
    pending, quarantine)

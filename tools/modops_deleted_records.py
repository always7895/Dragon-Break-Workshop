"""F11: deleted navmeshes and deleted references (UDR) in the active load order, pure Python."""
from modops_vfs_engine import (
    DR_SCHEMA as SCHEMA, DR_REPORT as REPORT, DR_CACHE as CACHE, OFFICIAL_CLEAN_MASTERS,
    dr_run as run, dr_scan_plugin as scan_plugin, dr_summary as summary, load_order, qac_allowlist)

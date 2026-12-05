"""Read-only, time-bounded missing-texture QA of winning SSE game meshes."""
from modops_vfs_engine import (TEXTURE_CACHE_SCHEMA as CACHE_SCHEMA,
    DEFAULT_BUDGET_SECONDS, DEGRADED_SUFFIXES, FACEGEOM_FOLDER_RE, MAX_NIF_SIZE,
    PARSER_VERSION, PGPATCHER_RERUN_TOKEN, SEVERITY_ORDER,
    _allowed_texture_references, _budget, _facegen_not_loaded, _is_diffuse,
    _length_prefixed_dds, _normalize_texture, _source_has, _texture_info,
    _unreachable, _walk_files, bsa_inventory, gate_line, pgpatcher_purple_signature,
    purple_gate, texture_qa, texture_slots, texture_summary as summary)
def texture_strings(raw): return sorted({r["path"] for r in texture_slots(raw)})

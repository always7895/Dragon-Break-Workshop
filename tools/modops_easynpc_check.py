"""Offline completeness check for an EasyNPC build (standard library only)."""
from modops_vfs_engine import (BASE_GAME_PLUGINS, ESP_NAME, FACEGEOM_RE,
    FACETINT_RE, FACE_SUBS, FAILED_RE, FORMID_FACE_SUBS, GAME_FACEGEN_DIRS,
    HEAD_FIELDS, PLUGIN_EXTS as PLUGIN_SUFFIXES, FaceModel, HeadTables, _masters,
    _npc_header as _plugin_header, _owns, _read_top, _records, _ref, _scan_bsa,
    _scan_loose, analysis_failures, bsa_paths, face_coverage, face_diff,
    facegen_keys, facegen_sources, localized_inline_npc_names, malformed_sources,
    npc_face_records, npc_records, assess_output, output_facegen,
    output_facegen_split, plugin_files, read_plugin)

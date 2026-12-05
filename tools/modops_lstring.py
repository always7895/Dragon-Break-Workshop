"""Localized-string integrity of Skyrim plugins (stdlib only)."""
from pathlib import Path
RECEIPT_NAME, SCHEMA = ".modops-lstring-repair.json", "modops.lstring-repair-receipt.v1"
from modops_vfs_engine import (COMPRESSED, KINDS, LOCALIZED_FLAG, OVERLAY_MOD,
    _COMMON, _EXTRA, _NO_COMMON, _ONLY, Unrepairable, _body, _child, _iter_ids,
    _looks_inline4, _rewrite_range, _scan_bytes, _tes4_end, build_table, cht_owned,
    classify, clear_localized_flag, encode_entry, entry_text, find_defects,
    generator_owners, is_foreign_generator_output, ls_scan_plugin as scan_plugin,
    lstring_subrecords, move_inline_to_tables, open_plugin,
    pack_subrecord as _sub_bytes, plugin_paths, plugin_winners, string_spans,
    table_entries, table_kind, unresolved_ids, verify_plugin)
def repair_row(mo2, enabled_lowest_first, row):
    path = Path(row["path"])
    data = path.read_bytes()
    if row["class"] == "all_inline_localized":
        fixed = clear_localized_flag(data)
        probs = verify_plugin(fixed)
        if probs: raise Unrepairable("; ".join(probs))
        return {path.name: fixed}
    if row["class"] != "inline_in_localized": raise Unrepairable(f"no automatic repair for {row['class']}")
    needed = {k for k, _ in _iter_ids(data)}
    mods = [row["mod"]] + [m for m in reversed(list(enabled_lowest_first)) if m.casefold() != OVERLAY_MOD.casefold()]
    tables, names = {}, {}
    for kind in KINDS:
        want = f"{path.stem}_english.{kind}".casefold()
        hit = next((h for m in mods if (sd := _child(Path(mo2) / "mods" / m, "strings")) and sd.is_dir() and (h := _child(sd, want)) and h.is_file()), None)
        if hit is None:
            if kind in needed: raise Unrepairable(f"{path.stem}_English.{kind.upper()} not found but IDs reference it")
            tables[kind], names[kind] = [], f"{path.stem}_English.{kind.upper()}"
        else:
            try: tables[kind], names[kind] = table_entries(hit.read_bytes(), kind), hit.name
            except ValueError as exc: raise Unrepairable(f"{hit.name}: {exc}") from exc
    before = unresolved_ids(data, tables)
    fixed, new_tables, _ = move_inline_to_tables(data, tables)
    probs = verify_plugin(fixed, new_tables, before)
    if probs: raise Unrepairable("; ".join(probs[:3]))
    return {path.name: fixed, **{"Strings/" + names[k]: build_table(new_tables[k]) for k in KINDS if len(new_tables[k]) != len(tables[k])}}

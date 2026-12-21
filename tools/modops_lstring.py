"""Localized-string integrity of Skyrim plugins (stdlib only)."""
import struct, zlib
from pathlib import Path
RECEIPT_NAME, SCHEMA = ".modops-lstring-repair.json", "modops.lstring-repair-receipt.v1"
from modops_vfs_engine import (COMPRESSED, KINDS, LOCALIZED_FLAG, OVERLAY_MOD,
    _COMMON, _EXTRA, _NO_COMMON, _ONLY, PluginError, Unrepairable, _body, _child, _iter_ids,
    _looks_inline4, _rewrite_range, _scan_bytes, _tes4_end, build_table, cht_owned,
    classify, clear_localized_flag, encode_entry, entry_text, find_defects,
    generator_owners, is_foreign_generator_output, iter_subrecords, ls_scan_plugin as scan_plugin,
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
UNSAFE_ALIAS_CTDA, ACTOR_GUARD_FUNCS = frozenset((286, 287, 289, 568)), frozenset((353, 69, 72))  # these read a NULL Actor* on a non-actor alias candidate
IS_ACTOR_CTDA = struct.pack("<BB2xfHHIIIII", 0, 0, 1.0, 353, 0, 0, 0, 0, 0, 0xFFFFFFFF)
def _spans(data, pos, end):
    while pos < end:
        kind, size = data[pos:pos + 4], struct.unpack_from("<I", data, pos + 4)[0]
        if (stop := pos + (size if kind == b"GRUP" else 24 + size)) > end or (kind == b"GRUP" and size < 24): raise PluginError(f"truncated or bad size at offset {pos}")
        yield kind, pos, stop
        pos = stop
def _unguarded(ctdas):
    in_or = guarded = False
    for cv in ctdas:
        op, _, comp, func, _, _, _, runon = struct.unpack_from("<BB2xfHHIII", cv)  # runOn at offset 20
        if func in UNSAFE_ALIAS_CTDA and not runon and not op & 0x10 and not guarded: return True
        guarded = guarded or (not in_or and not op & 0xF5 and not runon and comp == 1.0 and func in ACTOR_GUARD_FUNCS)  # 0xF5: compare op, UseGlobal, swap, OR
        in_or = bool(op & 1)
    return False
def _guard_aliases(subs):
    cuts, n = [i for i, (t, _) in enumerate(subs) if t in (b"ALST", b"ALLS", b"ALED")] + [len(subs)], 0
    for a, b in reversed(list(zip(cuts, cuts[1:]))):
        if subs[a][0] == b"ALST" and (cs := [i for i in range(a, b) if subs[i][0] == b"CTDA" and len(subs[i][1]) in (28, 32)]) and _unguarded([subs[i][1] for i in cs]):
            subs.insert(cs[0], (b"CTDA", IS_ACTOR_CTDA))
            n += 1
    return subs, n
def guard_qust_alias_ctdas(data):
    if b"QUST" not in data: return data, 0  # zlib hides ALST/CTDA
    out, total = [bytes(data[:(start := _tes4_end(data))])], 0
    for kind, pos, stop in _spans(data, start, len(data)):
        if kind != b"GRUP" or data[pos + 8:pos + 12] != b"QUST" or struct.unpack_from("<I", data, pos + 12)[0]: out.append(data[pos:stop])
        else:
            inner = []
            for rk, r, rs in _spans(data, pos + 24, stop):
                flags, n = struct.unpack_from("<I", data, r + 8)[0], 0
                if rk == b"QUST" and not flags & 0x20 and b"ALST" in (body := _body(data, r, rs, flags)) and b"CTDA" in body: subs, n = _guard_aliases(list(iter_subrecords(body)))
                if n:
                    body = b"".join(_sub_bytes(t, p) for t, p in subs)
                    body = struct.pack("<I", len(body)) + zlib.compress(body) if flags & COMPRESSED else body
                    inner.append(rk + struct.pack("<I", len(body)) + data[r + 8:r + 24] + body)
                    total += n
                else: inner.append(data[r:rs])
            out.append(b"GRUP" + struct.pack("<I", 24 + len(inner := b"".join(inner))) + data[pos + 8:pos + 24] + inner)
    return (b"".join(out), total) if total else (data, 0)

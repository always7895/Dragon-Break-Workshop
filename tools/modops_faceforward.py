"""Face Forward: a small generated override that repairs NPC faces whose head parts no longer exist.

A winning NPC_ record can name head parts (PNAM) that no active plugin defines any more: the
Vampire Lord Expansion FastLean patch was built against an old merged plugin whose custom head parts
are gone, so Vingalmo, Harkon and others no longer fit the facegen they ship with (a black-face
trigger). For every such winning NPC this module copies the current winning record (scripts,
spells, translated names stay) and replaces only its face subrecords with those of the record the
engine's facegen was baked from (modops_easynpc_check.FaceModel). The plugin is ESL-flagged, has the
winner's master list plus the masters its head parts need, and is placed after the CHT fill.

Standard library only. The pipeline entry is run_face_forward(); detection and building are pure
functions of the load order so they can be tested offline.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import zlib

import modops_easynpc_check as chk

MOD = "ModOps - Face Forward"
PLUGIN = "ModOps - Face Forward.esp"
SCHEMA = "modops.face-forward-receipt.v1"
RECEIPT = ".modops-generate.json"
STATE = "modops-face-forward.json"
FACE_TAGS = frozenset(chk.FACE_SUBS)
HEAD_GROUP = (b"PNAM", b"HCLF")   # written where the winner had its head parts
SKIN_GROUP = (b"FTST", b"QNAM", b"NAM9", b"NAMA", b"TINI", b"TINC", b"TINV", b"TIAS", b"TIND")
# NPC_ order (xEdit): the skin group follows the combat style, outfit and crime fields.
SKIN_ANCHORS = frozenset((b"ZNAM", b"GNAM", b"NAM5", b"NAM6", b"NAM7", b"NAM8", b"CSDT", b"CSCR",
                          b"DOFT", b"SOFT", b"DPLT", b"CRIF"))
FILL_PREFIX = "modops - cht fill"
PATCH_PREFIX = "modops - conflict patch"


def _header(path):
    """(master names in file case, offset of the first group) of a plugin."""
    with open(path, "rb") as stream:
        head = stream.read(24)
        if head[:4] != b"TES4":
            raise ValueError("not a plugin: " + str(path))
        size = struct.unpack_from("<I", head, 4)[0]
        body = stream.read(size)
    masters, off = [], 0
    while off + 6 <= len(body):
        length = struct.unpack_from("<H", body, off + 4)[0]
        if body[off:off + 4] == b"MAST":
            masters.append(body[off + 6:off + 6 + length].split(b"\0", 1)[0].decode("latin-1"))
        off += 6 + length
    return masters, 24 + size


def _localized(path):
    with open(path, "rb") as stream:
        head = stream.read(24)
    return bool(struct.unpack_from("<I", head, 8)[0] & 0x80)


def _raw_npcs(path, keys):
    """{key: (record header bytes, [(tag, payload)], plugin name list in file case)} for NPC_ keys."""
    masters, offset = _header(path)
    names = masters + [Path(path).name]
    folded = [n.casefold() for n in names]
    found = {}
    for _, blob in chk._top_groups(path, (b"NPC_",), offset):
        pos = 0
        while pos + 24 <= len(blob):
            tag = blob[pos:pos + 4]
            length, flags, form = struct.unpack_from("<III", blob, pos + 4)
            if tag == b"GRUP":
                pos += 24
                continue
            header = blob[pos:pos + 24]
            body = blob[pos + 24:pos + 24 + length]
            pos += 24 + length
            key = (folded[min(form >> 24, len(folded) - 1)], "%08x" % (form & 0xFFFFFF))
            if tag != b"NPC_" or key not in keys:
                continue
            if flags & 0x40000:
                body = zlib.decompress(body[4:])
            subs, off, big = [], 0, None
            while off + 6 <= len(body):
                sub = body[off:off + 4]
                size = struct.unpack_from("<H", body, off + 4)[0]
                if sub == b"XXXX":
                    big = struct.unpack_from("<I", body, off + 6)[0]
                    off += 10
                    continue
                if big is not None:
                    size, big = big, None
                subs.append((sub, body[off + 6:off + 6 + size]))
                off += 6 + size
            found[key] = (header, subs, names)
    return found


def _sub(tag, payload):
    if len(payload) > 0xFFFF:
        return b"XXXX" + struct.pack("<HI", 4, len(payload)) + tag + struct.pack("<H", 0) + payload
    return tag + struct.pack("<H", len(payload)) + payload


def _load_order(ctx_like):
    """(FaceModel over every NPC of the active load order without the Face Forward mod)."""
    mods = [m for m in ctx_like["mods_lowest_first"] if m.casefold() != MOD.casefold()]
    names = [n for n in (ctx_like.get("plugin_names") or ()) if n.casefold() != PLUGIN.casefold()]
    return chk.FaceModel(ctx_like["mods_dir"], mods, ctx_like.get("game_data"), names or None, wanted=None,
                         implicit=ctx_like.get("implicit_plugins"))


def detect(model):
    """[(key, winner plugin, source plugin or None, winner row)] of winning NPCs with dangling head parts."""
    keys = set()
    for rows in model.records.values():
        keys.update(rows)
    flagged = []
    for key in sorted(keys):
        win = model.winner(key)
        if win is None:
            continue
        row = model.records[win][key]
        if row["templated"]:
            continue
        parts = [p.decode("latin-1") for t, p in row["face"] if t == b"PNAM"]
        if not parts or all(model.tables.exists(p) for p in parts):
            continue
        verdict, _, _, plugin, src, geom, _ = model.assess(key)
        usable = (src is not None and plugin is not None and geom is not None
                  and all(model.tables.exists(p.decode("latin-1")) for t, p in src["face"] if t == b"PNAM"))
        flagged.append((key, win, plugin if usable else None, row))
    return flagged


def build(model, flagged):
    """(plugin bytes, kept [(key, winner, source)], skipped [(key, reason)]) for the fixable NPCs."""
    wanted = {key for key, _, source, _ in flagged if source}
    by_winner, by_source = {}, {}
    for key, win, source, _ in flagged:
        if source:
            by_winner.setdefault(win, set()).add(key)
            by_source.setdefault(source, set()).add(key)
    raw = {win: _raw_npcs(model.plugins[win], keys) for win, keys in by_winner.items()}
    src_raw = {src: _raw_npcs(model.plugins[src], keys) for src, keys in by_source.items()}
    # Master list: the longest winner list (its masters and the winner itself), others must be a prefix.
    lists = {win: next(iter(rows.values()))[2] for win, rows in raw.items() if rows}
    skipped = []
    base = max(lists.values(), key=len) if lists else []
    kept_winners = {}
    for win, names in lists.items():
        if _localized(model.plugins[win]):
            # Its FULL/SHRT are 4 byte string ids that mean nothing in a non-localized plugin.
            for key in by_winner[win]:
                skipped.append((key, "LOCALIZED_WINNER"))
        elif [n.casefold() for n in base[:len(names)]] == [n.casefold() for n in names]:
            kept_winners[win] = raw[win]
        else:
            for key in by_winner[win]:
                skipped.append((key, "MASTER_LISTS_DIFFER"))
    # The list ends with the winner itself: as a master of the new plugin it keeps the winner's own
    # form ids (and so its scripts and spells) valid.
    masters = list(base)
    index = {n.casefold(): i for i, n in enumerate(masters)}

    def master_index(name, source_names):
        folded = name.casefold()
        if folded not in index:
            original = next((n for n in source_names if n.casefold() == folded), name)
            index[folded] = len(masters)
            masters.append(original)
        return index[folded]

    records, kept = b"", []
    for key, win, source, _ in flagged:
        if not source or win not in kept_winners or key not in kept_winners[win]:
            continue
        header, subs, _ = kept_winners[win][key]
        s_header, s_subs, s_names = src_raw[source][key]
        head_part, skin = [], []
        for tag, payload in s_subs:
            if tag not in FACE_TAGS:
                continue
            if tag in chk.FORMID_FACE_SUBS and len(payload) == 4:
                ref = struct.unpack("<I", payload)[0]
                origin = s_names[min(ref >> 24, len(s_names) - 1)]
                payload = struct.pack("<I", (master_index(origin, s_names) << 24) | (ref & 0xFFFFFF))
            (head_part if tag in HEAD_GROUP else skin).append((tag, payload))
        # Canonical NPC_ order: head parts and hair colour where the winner had them, the skin group
        # (FTST QNAM NAM9 NAMA tint layers) after the combat style, outfit and crime fields.
        skin.sort(key=lambda row: SKIN_GROUP.index(row[0]) if row[0] in SKIN_GROUP[:4] else 4)
        out, spot = [], None
        for tag, payload in subs:
            if tag in FACE_TAGS:
                if spot is None:
                    spot = len(out)
                continue
            out.append((tag, payload))
        spot = len(out) if spot is None else spot
        out[spot:spot] = head_part
        anchors = [i for i, (tag, _) in enumerate(out) if tag in SKIN_ANCHORS and i >= spot]
        place = (anchors[-1] + 1) if anchors else spot + len(head_part)
        out[place:place] = skin
        body = b"".join(_sub(t, p) for t, p in out)
        flags = struct.unpack_from("<I", header, 8)[0] & ~0x40000
        records += header[:4] + struct.pack("<II", len(body), flags) + header[12:] + body
        kept.append((key, win, source))
    head = _sub(b"HEDR", struct.pack("<fII", 1.7, len(kept), 0x800)) + _sub(b"CNAM", b"ModOps\0")
    for name in masters:
        head += _sub(b"MAST", name.encode("latin-1") + b"\0") + _sub(b"DATA", b"\0" * 8)
    tes4 = b"TES4" + struct.pack("<IIIIHH", len(head), 0x200, 0, 0, 44, 0) + head
    group = b"GRUP" + struct.pack("<I", 24 + len(records)) + b"NPC_" + struct.pack("<IHHI", 0, 0, 0, 0) + records
    return (tes4 + group if kept else b""), kept, skipped


def validate(path, model, kept, flagged_rows):
    """Re-parse the plugin: no dangling head part and every non-face subrecord of the winner kept."""
    problems = []
    rows = chk.npc_records(path)
    for key, win, source in kept:
        row = rows.get(key)
        if row is None:
            problems.append("MISSING_RECORD " + "%s:%s" % key)
            continue
        for tag, payload in row["face"]:
            if tag == b"PNAM" and not model.tables.exists(payload.decode("latin-1")):
                problems.append("DANGLING_PNAM " + "%s:%s" % key)
        original = _raw_npcs(model.plugins[win], {key})[key][1]
        mine = _raw_npcs(path, {key})[key][1]
        if [(t, p) for t, p in original if t not in FACE_TAGS] != [(t, p) for t, p in mine if t not in FACE_TAGS]:
            problems.append("NON_FACE_CHANGED " + "%s:%s" % key)
    return problems


def _sha(path, cache):
    """sha256 of a file, cached by (size, mtime_ns) in `cache`."""
    stat = os.stat(path)
    row = cache.get(str(path))
    if row and row[0] == stat.st_size and row[1] == stat.st_mtime_ns:
        return row[2]
    digest = hashlib.sha256(Path(path).read_bytes()).hexdigest()
    cache[str(path)] = [stat.st_size, stat.st_mtime_ns, digest]
    return digest


def fingerprint(ctx_like, mods_dir, inputs=(), cache=None):
    """(digest, hash cache) of the load-order inputs.

    Active plugin names up to the last CHT fill plugin plus any conflict patch part after it, without
    this plugin (anything else that loads after the fill, Face Forward and Synthesis outputs, is not
    an input); size and mtime of those
    plugins, of the archives next to them and of the loose facegeom folder of each mod; the game's
    ESMs and BSAs; and the sha256 (cached by size and mtime) of `inputs`, the winners, sources and
    fill plugins the last build used.
    """
    cache = {} if cache is None else cache
    names = list(ctx_like.get("plugin_names") or ())
    fills = [i for i, name in enumerate(names) if name.casefold().startswith(FILL_PREFIX)]
    if fills:
        # A conflict patch part that loads after the last fill is still an input: Face Forward
        # copies the final winner, which then may be the patch.
        late = [n for n in names[fills[-1] + 1:] if n.casefold().startswith(PATCH_PREFIX)]
        names = names[:fills[-1] + 1] + late
    names = [n for n in names if n.casefold() != PLUGIN.casefold()]
    kept = {n.casefold() for n in names}
    rows, paths = [names], {}
    for mod in ctx_like["mods_lowest_first"]:
        if mod.casefold() == MOD.casefold():
            continue
        folder = Path(mods_dir) / mod
        try:
            entries = sorted(os.scandir(folder), key=lambda e: e.name)
        except OSError:
            continue
        owns = False
        for entry in entries:
            low = entry.name.casefold()
            if entry.is_file() and low.endswith(chk.PLUGIN_SUFFIXES) and low in kept:
                stat = entry.stat()
                rows.append([mod, entry.name, stat.st_size, stat.st_mtime_ns])
                paths[low] = entry.path
                owns = True
        if owns:
            for entry in entries:
                if entry.is_file() and entry.name.lower().endswith(".bsa"):
                    stat = entry.stat()
                    rows.append([mod, entry.name, stat.st_size, stat.st_mtime_ns])
        loose = folder / "meshes" / "actors" / "character" / "facegendata" / "facegeom"
        try:
            rows.append([mod, "facegeom", loose.stat().st_mtime_ns])
        except OSError:
            pass
    game = ctx_like.get("game_data")
    if game and Path(game).is_dir():
        for entry in sorted(os.scandir(game), key=lambda e: e.name):
            low = entry.name.lower()
            if entry.is_file() and (low.endswith(".esm") or low.endswith(".bsa")):
                stat = entry.stat()
                rows.append([entry.name, stat.st_size, stat.st_mtime_ns])
                if low.endswith(".esm"):
                    paths.setdefault(low, entry.path)
    for name in sorted({str(n).casefold() for n in inputs}):
        if name in paths:
            rows.append(["sha256", name, _sha(paths[name], cache)])
    return hashlib.sha256(json.dumps(rows, sort_keys=True).encode("utf-8")).hexdigest(), cache


def owned(folder):
    """True when `folder` is this generator's own mod (receipt schema and mod name)."""
    try:
        receipt = json.loads((Path(folder) / RECEIPT).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return False
    return isinstance(receipt, dict) and receipt.get("schema") == SCHEMA and receipt.get("mod") == MOD


def run(ctx_like, mo2, state_path, *, enabled=True):
    """Generate, refresh or remove the Face Forward mod. Returns a status dict.

    The plugin is rebuilt only when the fingerprint of its inputs changed. With nothing flagged no
    plugin is written and a stale own mod is removed. A folder that is not this generator's own is
    never touched.
    """
    folder = Path(mo2) / "mods" / MOD
    state = {}
    try:
        state = json.loads(Path(state_path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        pass
    if folder.exists() and not owned(folder):
        return {"status": "FOREIGN_FOLDER", "changed": False}
    if not enabled:
        removed = folder.is_dir()
        if removed:
            shutil.rmtree(folder)
        return {"status": "DISABLED", "changed": removed}
    cache = dict(state.get("hash_cache") or {})
    digest, cache = fingerprint(ctx_like, ctx_like["mods_dir"], state.get("inputs") or (), cache)
    if state.get("fingerprint") == digest and state.get("schema") == SCHEMA \
            and (folder / PLUGIN).is_file() == bool(state.get("npcs")):
        return {"status": "CURRENT", "changed": False, "npcs": state.get("npcs", [])}
    model = _load_order(ctx_like)
    flagged = detect(model)
    used = {win for _, win, _, _ in flagged} | {src for _, _, src, _ in flagged if src}
    used |= {n.casefold() for n in (ctx_like.get("plugin_names") or ()) if n.casefold().startswith(FILL_PREFIX)}
    inputs = sorted(used)
    digest, cache = fingerprint(ctx_like, ctx_like["mods_dir"], inputs, cache)
    data, kept, skipped = build(model, flagged)
    unfixed = [("%s:%s" % key, "NO_FACEGEN_SOURCE") for key, _, source, _ in flagged if not source]
    unfixed += [("%s:%s" % key, reason) for key, reason in skipped]
    changed = False
    if not kept:
        if folder.is_dir():
            shutil.rmtree(folder)
            changed = True
        status = "NONE_FLAGGED" if not flagged else "UNFIXABLE"
        result = {"status": status, "changed": changed, "npcs": [], "unfixed": unfixed}
    else:
        folder.mkdir(parents=True, exist_ok=True)
        temp = folder / (PLUGIN + ".tmp")
        temp.write_bytes(data)
        problems = validate(temp, model, kept, flagged)
        if problems:
            temp.unlink()
            if not owned(folder):
                shutil.rmtree(folder, ignore_errors=True)
            return {"status": "VALIDATION_FAILED", "changed": False, "problems": problems[:10]}
        os.replace(temp, folder / PLUGIN)
        names = ["%s:%s" % key for key, _, _ in kept]
        receipt = {"schema": SCHEMA, "mod": MOD, "plugins": [PLUGIN], "fingerprint": digest, "npcs": names,
                   "files": {PLUGIN: hashlib.sha256(data).hexdigest()}}
        (folder / RECEIPT).write_text(json.dumps(receipt, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        changed = True
        result = {"status": "GENERATED", "changed": True, "npcs": names, "unfixed": unfixed}
    state_text = json.dumps({"schema": SCHEMA, "fingerprint": digest, "npcs": result["npcs"],
                             "status": result["status"], "unfixed": unfixed, "inputs": inputs,
                             "hash_cache": cache}, indent=1, sort_keys=True) + "\n"
    Path(state_path).write_text(state_text, encoding="utf-8")
    return result

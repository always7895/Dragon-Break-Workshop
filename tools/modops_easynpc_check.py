"""Offline completeness check for an EasyNPC build (standard library only).

EasyNPC logs "[ERR] Analysis failed for X" for a plugin it cannot read and then builds
anyway. Run 20261124-135303 loaded such an output and crashed in the save-check load:
the merged plugin overrode 748 NPCs (master AI Overhaul.esp had failed analysis) while its
BSA carried facegen for only 3 of them. A build counts as complete only when

* no plugin that the merged plugin lists as a master failed analysis, and
* when any other plugin failed analysis, every NPC the output overrides has facegen
  (facegeom mesh) inside the output itself, and
* (face check, needs a load-order context) the output does not add face/facegen mismatches. The
  engine reads facegen only at facegeom/<origin plugin>/<id>.nif and facetint/<origin>/<id>.dds;
  an NPC is a black-face candidate when the record that wins it (head parts completed with the race
  defaults, PNAM FTST NAM9 QNAM NAMA TINI TINC TINV HCLF TIND RNAM) differs from the record of
  the plugin that provides that facegen. Each NPC is assessed with the output and without it; the
  check fails when any NPC is a candidate with the output and not without it (net fixes on other
  NPCs do not hide it), and reports both counts. Later
  plugins override some merged records, so the output does not win every NPC it lists
  (`overridden_later`).
"""
from __future__ import annotations

import os
from pathlib import Path
import re
import struct
import zlib

ESP_NAME = "NPC Appearances Merged.esp"
FAILED_RE = re.compile(r"(?m)^[^\r\n]*\[ERR\] Analysis failed for (.+?)[ \t]*\r?$")
FACEGEOM_RE = re.compile(
    r"^meshes/actors/character/facegendata/facegeom/([^/]+)/([0-9a-f]{8})\.nif$")


def analysis_failures(log_text):
    """Casefolded names of plugins that EasyNPC could not analyse."""
    return {m.group(1).strip().casefold() for m in FAILED_RE.finditer(log_text or "")}


def read_plugin(path):
    """Return (masters, npc_formids, record_count) from a TES4 plugin without compression support."""
    data = Path(path).read_bytes()
    if data[:4] != b"TES4":
        raise ValueError("not a plugin: " + str(path))
    size = struct.unpack_from("<I", data, 4)[0]
    masters, offset, end = [], 24, 24 + size
    while offset + 6 <= end:
        tag = data[offset:offset + 4]
        length = struct.unpack_from("<H", data, offset + 4)[0]
        if tag == b"MAST":
            masters.append(data[offset + 6:offset + 6 + length].split(b"\0", 1)[0].decode("latin-1"))
        offset += 6 + length
    npcs, count = [], 0
    pos = end
    while pos + 24 <= len(data):
        tag = data[pos:pos + 4]
        length = struct.unpack_from("<I", data, pos + 4)[0]
        if tag == b"GRUP":
            pos += 24  # descend: the group's records follow the 24 byte header
            continue
        count += 1
        if tag == b"NPC_":
            npcs.append(struct.unpack_from("<I", data, pos + 12)[0])
        pos += 24 + length
    return masters, npcs, count


def localized_inline_npc_names(path):
    """Count NPC_ FULL names that are inline strings inside a plugin flagged localized.

    A localized plugin must carry 4 byte string ids. An inline name there is malformed, and
    Mutagen (EasyNPC) fails with "String in Strings File format had unexpected length: N != 4"
    the moment it compares that NPC (run 20261124-152641: the overlay copies of Unofficial
    Skyrim Modders Patch.esp and AlternatePerspective.esp). Returns 0 for a sound plugin.
    """
    data = Path(path).read_bytes()
    if data[:4] != b"TES4" or not struct.unpack_from("<I", data, 8)[0] & 0x80:
        return 0
    pos = 24 + struct.unpack_from("<I", data, 4)[0]
    bad = 0
    while pos + 24 <= len(data):
        tag = data[pos:pos + 4]
        length = struct.unpack_from("<I", data, pos + 4)[0]
        if tag == b"GRUP":
            pos += 24
            continue
        if tag == b"NPC_":
            body = data[pos + 24:pos + 24 + length]
            if struct.unpack_from("<I", data, pos + 8)[0] & 0x40000:
                try:
                    body = zlib.decompress(body[4:])
                except zlib.error:
                    body = b""
            off = 0
            while off + 6 <= len(body):
                sub = body[off:off + 4]
                size = struct.unpack_from("<H", body, off + 4)[0]
                if sub == b"XXXX":
                    off += 10
                    continue
                if sub == b"FULL" and size != 4:
                    bad += 1
                off += 6 + size
        pos += 24 + length
    return bad


def malformed_sources(mods_dir, failed_names):
    """{plugin casefold: [(mod folder, bad NPC names)]} for failed plugins that are themselves malformed."""
    wanted = {str(n).casefold() for n in failed_names}
    found = {}
    try:
        folders = sorted(p for p in Path(mods_dir).iterdir() if p.is_dir())
    except OSError:
        return found
    for folder in folders:
        for name in wanted:
            for candidate in (folder / name, *(c for c in folder.glob("*") if c.name.casefold() == name)):
                try:
                    bad = localized_inline_npc_names(candidate) if candidate.is_file() else 0
                except (OSError, struct.error):
                    bad = 0
                if bad:
                    found.setdefault(name, []).append((folder.name, bad))
                    break
    return found


def bsa_paths(path):
    """Lowercase 'folder/file' paths of a v103/v104/v105 BSA read from its index only."""
    with open(path, "rb") as stream:
        head = stream.read(36)
        if len(head) < 36 or head[:4] != b"BSA\0":
            return set()
        _, version, offset, flags, folders, files, _, name_bytes, _ = struct.unpack("<4sIIIIIIII", head)
        if version not in (103, 104, 105) or (flags & 3) != 3:
            return set()
        record = 24 if version == 105 else 16
        stream.seek(offset)
        counts = []
        for _ in range(folders):
            row = stream.read(record)
            counts.append(struct.unpack_from("<I", row, 8)[0])
        stream.seek(offset + record * folders)
        names = []
        for count in counts:
            length = stream.read(1)[0]
            folder = stream.read(length).rstrip(b"\0").decode("latin-1")
            stream.seek(16 * count, 1)
            names.append((folder, count))
        blob = stream.read(name_bytes).split(b"\0")
    out, index = set(), 0
    for folder, count in names:
        for _ in range(count):
            if index >= len(blob):
                break
            out.add((folder.replace("\\", "/") + "/" + blob[index].decode("latin-1")).lower())
            index += 1
    return out


def facegen_keys(root):
    """(plugin casefold, 8 hex form id) pairs of facegeom meshes loose or packed under root."""
    root = Path(root)
    keys = set()

    def add(rel):
        match = FACEGEOM_RE.match(rel.replace("\\", "/").lower())
        if match:
            keys.add((match.group(1), match.group(2)))

    for path in root.rglob("*"):
        if path.is_file():
            if path.suffix.lower() == ".bsa":
                try:
                    for rel in bsa_paths(path):
                        add(rel)
                except (OSError, ValueError, struct.error, IndexError):
                    continue
            elif path.suffix.lower() == ".nif":
                add(path.relative_to(root).as_posix())
    return keys


FACE_SUBS = (b"PNAM", b"FTST", b"NAM9", b"QNAM", b"NAMA", b"TINI", b"TINC", b"TINV", b"TIAS",
             b"HCLF", b"TIND")
FORMID_FACE_SUBS = frozenset((b"PNAM", b"FTST", b"HCLF"))
FACETINT_RE = re.compile(
    r"^textures/actors/character/facegendata/facetint/([^/]+)/([0-9a-f]{8})\.dds$")
PLUGIN_SUFFIXES = (".esm", ".esp", ".esl")
GAME_FACEGEN_DIRS = (("geom", "meshes/actors/character/facegendata/facegeom", ".nif"),
                     ("tint", "textures/actors/character/facegendata/facetint", ".dds"))
HEAD_FIELDS = frozenset(("PNAM", "RNAM"))


def _plugin_header(path):
    """(casefolded master names + own name, offset of the first group) of a plugin."""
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
            masters.append(body[off + 6:off + 6 + length].split(b"\0", 1)[0].decode("latin-1").casefold())
        off += 6 + length
    return masters + [Path(path).name.casefold()], 24 + size


def _top_groups(path, labels, offset):
    """Yield (label, blob) of the top level GRUPs with one of `labels`, seeking over the others."""
    with open(path, "rb") as stream:
        stream.seek(offset)
        while True:
            head = stream.read(24)
            if len(head) < 24 or head[:4] != b"GRUP":
                return
            size = struct.unpack_from("<I", head, 4)[0]
            if head[8:12] in labels:
                yield head[8:12], stream.read(size - 24)
            else:
                stream.seek(size - 24, 1)


def _records(blob):
    """Yield (tag, form id, subrecords) of every record below a top level group."""
    pos = 0
    while pos + 24 <= len(blob):
        tag = blob[pos:pos + 4]
        length, flags, form = struct.unpack_from("<III", blob, pos + 4)
        if tag == b"GRUP":
            pos += 24
            continue
        body = blob[pos + 24:pos + 24 + length]
        pos += 24 + length
        if flags & 0x40000:
            try:
                body = zlib.decompress(body[4:])
            except zlib.error:
                continue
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
        yield tag, form, subs


def _ref(names, form):
    return names[min(form >> 24, len(names) - 1)] + ":%06x" % (form & 0xFFFFFF)


def npc_records(path, wanted=None):
    """{(origin plugin casefold, 8 hex form id): NPC dict} for the NPC_ records of a plugin.

    The dict holds `face` (tuple of (tag, payload) for the face subrecords; FormID values PNAM,
    FTST and HCLF are resolved through the plugin's own masters to "origin:id"), `rnam` (race
    "origin:id"), `female`, `templated` (TPLT plus the ACBS Use Traits flag: the engine takes the
    traits from the template) and `edid`. `wanted` limits decoding to those keys.
    """
    names, offset = _plugin_header(path)
    rows = {}
    for _, blob in _top_groups(path, (b"NPC_",), offset):
        for tag, form, subs in _records(blob):
            if tag != b"NPC_":
                continue
            key = (names[min(form >> 24, len(names) - 1)], "%08x" % (form & 0xFFFFFF))
            if wanted is not None and key not in wanted:
                continue
            row = {"face": [], "rnam": None, "female": False, "templated": False, "edid": ""}
            template = False
            for sub, payload in subs:
                if sub in FACE_SUBS:
                    if sub in FORMID_FACE_SUBS and len(payload) == 4:
                        payload = _ref(names, struct.unpack("<I", payload)[0]).encode("latin-1")
                    row["face"].append((sub, payload))
                elif sub == b"RNAM" and len(payload) == 4:
                    row["rnam"] = _ref(names, struct.unpack("<I", payload)[0])
                elif sub == b"ACBS" and len(payload) >= 20:
                    row["female"] = bool(struct.unpack_from("<I", payload, 0)[0] & 1)
                    row["templated"] = bool(struct.unpack_from("<H", payload, 18)[0] & 1)
                elif sub == b"TPLT":
                    template = True
                elif sub == b"EDID":
                    row["edid"] = payload.split(b"\0", 1)[0].decode("latin-1")
            row["face"] = tuple(row["face"])
            row["templated"] = row["templated"] and template
            rows[key] = row
    return rows


def npc_face_records(path):
    """{key: face tuple} of npc_records (kept for callers that only need the face fields)."""
    return {k: v["face"] for k, v in npc_records(path).items()}


class HeadTables:
    """HDPT types and RACE default head parts per sex, read lazily from the origin plugins.

    A RACE or HDPT type override is taken from the plugin that is last in `order`, whichever plugin is read first
    (set iteration made it hash-seed dependent: Dawnguard's vampire races were sometimes replaced by
    Skyrim.esm's and 61 vampires showed a false PNAM mismatch).
    """

    def __init__(self, plugins, order=()):
        self.plugins = plugins
        self.rank = {n: i for i, n in enumerate(order)}
        self.race_rank = {}
        self.type_rank = {}
        self._loaded = set()
        self.types = {}
        self.defined = set()
        self.races = {}

    def _load(self, origin):
        if origin in self._loaded:
            return
        self._loaded.add(origin)
        path = self.plugins.get(origin)
        if path is None:
            return
        try:
            names, offset = _plugin_header(path)
            for label, blob in _top_groups(path, (b"HDPT", b"RACE"), offset):
                for tag, form, subs in _records(blob):
                    key = _ref(names, form)
                    if tag == b"HDPT":
                        self.defined.add(key)
                        for sub, payload in subs:
                            rank = self.rank.get(origin, -1)
                            if sub == b"PNAM" and len(payload) == 4 and rank >= self.type_rank.get(key, -1):
                                self.types[key] = struct.unpack("<I", payload)[0]
                                self.type_rank[key] = rank
                    elif tag == b"RACE":
                        heads, inhead, sex = {0: [], 1: []}, False, None
                        for sub, payload in subs:
                            if sub == b"NAM0":
                                inhead = True
                            elif inhead and sub == b"MNAM":
                                sex = 0
                            elif inhead and sub == b"FNAM":
                                sex = 1
                            elif inhead and sex is not None and sub == b"HEAD" and len(payload) == 4:
                                heads[sex].append(_ref(names, struct.unpack("<I", payload)[0]))
                        if self.rank.get(origin, -1) >= self.race_rank.get(key, -1):
                            self.races[key], self.race_rank[key] = heads, self.rank.get(origin, -1)
        except (OSError, ValueError, struct.error):
            return

    def exists(self, ref):
        """True when an HDPT record for this origin:id reference is defined by its origin plugin."""
        self._load(ref.split(":", 1)[0])
        return ref in self.defined

    def head_type(self, ref):
        self._load(ref.split(":", 1)[0])
        return self.types.get(ref)

    def race_defaults(self, race, female):
        if not race:
            return []
        self._load(race.split(":", 1)[0])
        return self.races.get(race, {}).get(1 if female else 0, [])

    def effective_parts(self, row):
        """Explicit head parts plus the race default of every head part type the NPC leaves unset."""
        parts = {p.decode("latin-1") for t, p in row["face"] if t == b"PNAM"}
        have = {self.head_type(p) for p in parts} - {None}
        for default in self.race_defaults(row["rnam"], row["female"]):
            kind = self.head_type(default)
            if kind is not None and kind not in have:
                parts.add(default)
                have.add(kind)
        return parts


def face_diff(a, b, tables):
    """Names of the fields in which two NPC dicts describe different faces.

    PNAM compares as the effective head part set (race defaults completed), RNAM as the race, QNAM
    floats within 1/100, tint layers (TINI with TINC colour and TINV value) as one TINT group, the
    other fields byte for byte. TIAS is not compared: it is the layer's chargen preset index
    (CommonLibSSE TESNPC::Layer::preset), while the colour and value it picked are stored in TINC
    and TINV, so it does not change the face. EasyNPC writes -1 there where USSEP keeps the preset
    (dunBluePalaceMareMaiden, run 2026-11-26: identical layers, TIAS only).
    """
    diff = set()
    if a["rnam"] != b["rnam"]:
        diff.add("RNAM")
    if tables.effective_parts(a) != tables.effective_parts(b):
        diff.add("PNAM")

    def group(row):
        fields, layers = {}, []
        for tag, payload in row["face"]:
            if tag == b"TINI":
                layers.append([payload])
            elif tag in (b"TINC", b"TINV", b"TIND") and layers:
                layers[-1].append((tag, payload))
            elif tag == b"TIAS":
                continue
            elif tag != b"PNAM":
                fields.setdefault(tag, []).append(payload)
        return fields, sorted(map(repr, layers))

    def near(x, y):
        if len(x) != len(y) or len(x) % 4:
            return False
        count = len(x) // 4
        return max(abs(i - j) for i, j in zip(struct.unpack("<%df" % count, x), struct.unpack("<%df" % count, y))) < 0.01

    (fa, la), (fb, lb) = group(a), group(b)
    for tag in (b"FTST", b"HCLF", b"NAM9", b"QNAM", b"NAMA"):
        x, y = fa.get(tag, []), fb.get(tag, [])
        if x == y:
            continue
        if tag in (b"NAM9", b"QNAM") and len(x) == len(y) == 1 and near(x[0], y[0]):
            continue
        diff.add(tag.decode())
    if la != lb:
        diff.add("TINT")
    return diff


def _scan_loose(base, sub, ext):
    out = set()
    root = Path(base) / sub
    try:
        folders = [p for p in root.iterdir() if p.is_dir()]
    except OSError:
        return out
    for folder in folders:
        try:
            for entry in os.scandir(folder):
                if entry.is_file() and entry.name.lower().endswith(ext) and len(entry.name) == 8 + len(ext):
                    out.add((folder.name.casefold(), entry.name[:8].lower()))
        except OSError:
            continue
    return out


def _scan_bsa(path):
    geom, tint = set(), set()
    try:
        rels = bsa_paths(path)
    except (OSError, ValueError, struct.error, IndexError):
        return geom, tint
    for rel in rels:
        match = FACEGEOM_RE.match(rel)
        if match:
            geom.add((match.group(1), match.group(2)))
            continue
        match = FACETINT_RE.match(rel)
        if match:
            tint.add((match.group(1), match.group(2)))
    return geom, tint


def output_facegen(root):
    """({(folder, id)} facegeom, {(folder, id)} facetint) loose or packed under an output folder."""
    root = Path(root)
    geom, tint = set(), set()
    for kind, sub, ext in GAME_FACEGEN_DIRS:
        (geom if kind == "geom" else tint).update(_scan_loose(root, sub, ext))
    for path in root.rglob("*.bsa"):
        found_geom, found_tint = _scan_bsa(path)
        geom |= found_geom
        tint |= found_tint
    return geom, tint


def _owns(archive_name, stem):
    name = archive_name.lower()
    return name == stem + ".bsa" or name.startswith(stem + " - ")


def plugin_files(mods_dir, mods_lowest_first, game_data):
    """({plugin casefold: path}, {plugin casefold: mod or None}); a later mod's copy wins."""
    plugins, owner = {}, {}
    if game_data and Path(game_data).is_dir():
        for entry in os.scandir(game_data):
            if entry.is_file() and entry.name.lower().endswith(PLUGIN_SUFFIXES):
                plugins[entry.name.casefold()] = Path(entry.path)
                owner[entry.name.casefold()] = None
    owners = _generator_owners(mods_dir, mods_lowest_first)
    for mod in mods_lowest_first:
        folder = Path(mods_dir) / mod
        try:
            names = [e.name for e in os.scandir(folder) if e.is_file() and e.name.lower().endswith(PLUGIN_SUFFIXES)]
        except OSError:
            continue
        for name in names:
            if _foreign_generator_copy(name, mod, owners):
                continue
            plugins[name.casefold()] = folder / name
            owner[name.casefold()] = mod
    return plugins, owner


def _generator_owners(mods_dir, mods):
    try:
        from modops_conflicts import generator_owners
        return generator_owners(mods_dir, list(mods))
    except (ImportError, OSError):
        return {}


def _foreign_generator_copy(name, mod, owners):
    """True for a generator output plugin name held by a mod that is not its generator (a stale copy
    that go hides, so it neither wins nor provides records or archives)."""
    from modops_conflicts import GENERATOR_PLUGIN_NAMES
    key = name.casefold()
    if key not in GENERATOR_PLUGIN_NAMES and key not in owners:
        return False
    return mod.casefold() not in {m.casefold() for m in owners.get(key, {})}


def facegen_sources(mods_dir, mods_lowest_first, game_data, order):
    """{'geom'|'tint': {(folder, id): [(priority, source)]}} of the installed load order.

    A source is ("loose", mod), ("bsa", mod, owner plugin) or ("game",). Priority is a tuple: a mod's
    loose files rank by mod order and beat every archive; archives rank by the load order position
    of the plugin that owns them (`stem.bsa` or `stem - *.bsa` next to the plugin; later plugins
    win); the game's archives and loose Data files rank lowest. `order` is the effective plugin
    order (casefolded names); archives of plugins outside it are not loaded.
    """
    index = {"geom": {}, "tint": {}}
    position = {name: i for i, name in enumerate(order)}
    owners = _generator_owners(mods_dir, mods_lowest_first)

    def put(kind, keys, priority, source):
        table = index[kind]
        for key in keys:
            table.setdefault(key, []).append((priority, source))

    def archives(folder):
        try:
            return sorted(e.path for e in os.scandir(folder) if e.is_file() and e.name.lower().endswith(".bsa"))
        except OSError:
            return []

    if game_data and Path(game_data).is_dir():
        for bsa in archives(game_data):
            geom, tint = _scan_bsa(bsa)
            put("geom", geom, (0, -1), ("game",))
            put("tint", tint, (0, -1), ("game",))
        for kind, sub, ext in GAME_FACEGEN_DIRS:
            put(kind, _scan_loose(game_data, sub, ext), (0, 0), ("game",))
    for rank, mod in enumerate(mods_lowest_first):
        folder = Path(mods_dir) / mod
        try:
            names = [e.name for e in os.scandir(folder) if e.is_file() and e.name.lower().endswith(PLUGIN_SUFFIXES)]
        except OSError:
            continue
        for bsa in archives(folder):
            base = os.path.basename(bsa)
            for name in names:
                if _foreign_generator_copy(name, mod, owners):
                    continue
                if _owns(base, os.path.splitext(name)[0].lower()) and name.casefold() in position:
                    geom, tint = _scan_bsa(bsa)
                    source = ("bsa", mod, name.casefold())
                    put("geom", geom, (1, position[name.casefold()]), source)
                    put("tint", tint, (1, position[name.casefold()]), source)
                    break
        for kind, sub, ext in GAME_FACEGEN_DIRS:
            put(kind, _scan_loose(folder, sub, ext), (2, rank), ("loose", mod))
    return index


BASE_GAME_PLUGINS = ("skyrim.esm", "update.esm", "dawnguard.esm", "hearthfires.esm", "dragonborn.esm")


def output_facegen_split(root):
    """(loose geom, loose tint, archive geom, archive tint) key sets under an output folder."""
    root = Path(root)
    loose = {"geom": set(), "tint": set()}
    for kind, sub, ext in GAME_FACEGEN_DIRS:
        loose[kind].update(_scan_loose(root, sub, ext))
    geom, tint = set(), set()
    for path in root.rglob("*.bsa"):
        found_geom, found_tint = _scan_bsa(path)
        geom |= found_geom
        tint |= found_tint
    return loose["geom"], loose["tint"], geom, tint


class FaceModel:
    """The engine's face/facegen model over a load order (see face_coverage).

    `esp` is a merged plugin that is not installed yet (the fresh EasyNPC output, `produced` its
    folder); `output_mod` is the installed mod of the same name, which is left out of the order
    when `esp` is given. `wanted` is the set of (origin plugin, id) NPC keys to decode (None: all).
    """

    def __init__(self, mods_dir, mods_lowest_first, game_data, plugin_names=None, esp=None,
                 esp_name=ESP_NAME, produced=None, output_mod=None, wanted=None, implicit=None):
        from modops_conflicts import BASE_PLUGINS
        implicit = BASE_PLUGINS if implicit is None else implicit
        self.own = esp_name.casefold()
        skip = (output_mod or "").casefold() if esp is not None else ""
        mods = [m for m in mods_lowest_first if m.casefold() != skip]
        self.plugins, self.owner = plugin_files(mods_dir, mods, game_data)
        if esp is not None:
            self.plugins.pop(self.own, None)
        listed = [n for n in (plugin_names or ()) if n.casefold() in self.plugins or n.casefold() == self.own]
        if plugin_names is None:
            listed = sorted(self.plugins, key=lambda n: (self.owner.get(n) is not None, n))
        else:
            # MO2 writes plugins.txt without the implicit game plugins (base masters, Skyrim.ccc
            # creations); the engine loads them first anyway, in its own order (effective_load_order
            # pins them). Without them every vanilla facegen source has no record (source_unknown).
            have = {n.casefold() for n in listed}
            listed += [self.plugins[str(n).casefold()].name for n in implicit
                       if str(n).casefold() in self.plugins and str(n).casefold() not in have]
        if esp is not None and self.own not in {n.casefold() for n in listed}:
            listed.append(esp_name)
        from modops_conflicts import effective_load_order
        visible = {n.casefold(): {"path": self.plugins.get(n.casefold(), esp)} for n in listed}
        self.order = [n.casefold() for n in effective_load_order(listed, visible, implicit=implicit)]
        self.position = {n: i for i, n in enumerate(self.order)}
        self.index = facegen_sources(mods_dir, mods, game_data, self.order)
        self.wanted = wanted
        self.out_rows = npc_records(esp) if esp is not None else {}
        if wanted is None and esp is not None:
            self.wanted = set(self.out_rows)
        self.records = {self.own: self.out_rows} if esp is not None else {}
        self.masters = {}
        origins = {o for o, _ in self.wanted} if self.wanted is not None else None
        for name in self.order:
            path = self.plugins.get(name)
            if path is None or (esp is not None and name == self.own):
                continue
            try:
                names, _ = _plugin_header(path)
                self.masters[name] = names[:-1]
                if origins is not None and not (origins & set(names)):
                    continue
                rows = npc_records(path, self.wanted)
            except (OSError, ValueError, struct.error):
                continue
            if rows:
                self.records[name] = rows
        if esp is not None:
            self.masters[self.own] = _plugin_header(esp)[0][:-1]
        # Output facegen: archives rank by the merged plugin's position, loose files by mod order.
        self.out_loose_geom = self.out_loose_tint = self.out_bsa_geom = self.out_bsa_tint = set()
        if produced is not None:
            self.out_loose_geom, self.out_loose_tint, self.out_bsa_geom, self.out_bsa_tint = \
                output_facegen_split(produced)
        lowered = [m.casefold() for m in mods_lowest_first]
        spot = lowered.index((output_mod or "").casefold()) if (output_mod or "").casefold() in lowered else len(lowered)
        self.out_rank = spot - 0.5
        self.tables = HeadTables(dict(self.plugins, **({self.own: esp} if esp is not None else {})), self.order)
        self._dropped = None

    def dropped_without_output(self):
        """Plugins the masters guard removes when the output is off: those that master it, transitively."""
        if self._dropped is None:
            gone = {self.own}
            changed = True
            while changed:
                changed = False
                for name, masters in self.masters.items():
                    if name not in gone and any(m in gone for m in masters):
                        gone.add(name)
                        changed = True
            self._dropped = gone
        return self._dropped

    def winner(self, key, on=True):
        gone = set() if on else self.dropped_without_output()
        best = None
        for name in self.order:
            if name in gone:
                continue
            if key in self.records.get(name, {}):
                best = name
        return best

    def provider(self, kind, key, on=True):
        origin, ident = key
        best = None
        for priority, source in self.index[kind].get((origin, ident), ()):
            if best is None or priority > best[0]:
                best = (priority, source)
        if on and self.own in self.position:
            loose = self.out_loose_geom if kind == "geom" else self.out_loose_tint
            bsa = self.out_bsa_geom if kind == "geom" else self.out_bsa_tint
            for found, priority in ((loose, (2, self.out_rank)), (bsa, (1, self.position[self.own]))):
                if (origin, ident) in found and (best is None or priority > best[0]):
                    best = (priority, ("output",))
        return best

    def source_row(self, key, source):
        """(plugin, NPC dict) of the record the facegen from `source` was baked from."""
        origin = key[0]
        plugin = None
        if source[0] == "output":
            plugin = self.own
        elif source[0] == "game":
            held = [n for n in self.order if n in BASE_GAME_PLUGINS and key in self.records.get(n, {})]
            plugin = held[-1] if held else None
        elif source[0] == "bsa" and key in self.records.get(source[2], {}):
            plugin = source[2]
        elif source[0] in ("bsa", "loose"):
            mine = [n for n in self.order if self.owner.get(n) == source[1] and key in self.records.get(n, {})]
            plugin = mine[-1] if mine else None
        if plugin is None:
            plugin = origin if key in self.records.get(origin, {}) else None
        return plugin, (self.records.get(plugin, {}).get(key) if plugin else None)

    def assess(self, key, on=True):
        """(verdict, winner, row, source plugin, source row, geom source, diff) of one NPC key."""
        win = self.winner(key, on)
        if win is None:
            return "no_record", None, None, None, None, None, set()
        row = self.records[win][key]
        if row["templated"]:
            return "templated", win, row, None, None, None, set()
        geom = self.provider("geom", key, on)
        if geom is None:
            return "no_facegeom", win, row, None, None, None, set()
        plugin, src = self.source_row(key, geom[1])
        if self.provider("tint", key, on) is None:
            return "geom_no_tint", win, row, plugin, src, geom[1], set()
        if src is None:
            return "source_unknown", win, row, plugin, None, geom[1], set()
        diff = face_diff(row, src, self.tables)
        return ("mismatch" if diff else "match"), win, row, plugin, src, geom[1], diff


def face_coverage(produced, esp_name, mods_dir, mods_lowest_first, game_data=None, plugin_names=None,
                  output_mod=None, implicit=None):
    """Count NPCs whose face data differs from the facegen the engine loads, with and without the output.

    Engine model: the winner of an NPC is the last active plugin with a record for it; facegen is read
    only at `facegeom/<origin plugin>/<id>.nif` and `facetint/<origin>/<id>.dds` (loose files by mod
    order, then archives by the load order of their plugin, then the game); its record is the one of
    the plugin that owns the winning archive or of the providing mod's last plugin with that record;
    for the game's archives it is the last of Skyrim, Update, Dawnguard, HearthFires and Dragonborn
    holding the record (what the vanilla facegen was baked from), else the origin master. Head parts
    are compared completed with the race defaults (RACE HEAD per sex for every HDPT type the NPC
    leaves unset) because EasyNPC writes them explicitly. NPCs that take their traits from a
    template are skipped; a facegeom mesh without facetint is counted as geom_no_tint.

    The output ("on") is compared with the load order without it ("off", with the plugins that master
    it dropped as the go masters guard does). A later plugin can override some merged records, so
    the output does not win all of them: `overridden_later` counts those. The gate is per NPC: the
    output regresses when any NPC is a mismatch with it and not without it (`new_mismatches`, EDID
    and form); the counts are reported only, since net fixes on other NPCs must not hide a new
    black face. A new mismatch won by a later plugin (such as a patch that masters the output and so
    loads only with it) whose head parts dangle and whose facegen source is usable is what Face
    Forward repairs later in the same go (modops_faceforward.detect): it is listed in
    `left_to_face_forward`, not in the regression, and go_face_forward reports it if it stays
    unfixed. `implicit` lists the implicit game plugins in engine order (default: the base five).
    Returns {"on": counts, "off": counts, "regression", "new_mismatches", "left_to_face_forward",
    "head_candidates", "tint_only", ...}.
    """
    produced = Path(produced)
    esp = next((p for p in produced.rglob("*.esp") if p.name.casefold() == esp_name.casefold()), None)
    model = FaceModel(mods_dir, mods_lowest_first, game_data, plugin_names, esp, esp_name, produced, output_mod,
                      implicit=implicit)
    result = {"on": {}, "off": {}, "overrides": len(model.out_rows), "head_candidates": [], "tint_only": 0,
              "overridden_later": 0, "new_mismatches": [], "left_to_face_forward": []}
    with_output = {}
    for on in (True, False):
        counts = {}
        for key in sorted(model.out_rows):
            verdict, win, row, plugin, src, geom, diff = model.assess(key, on)
            if on:
                with_output[key] = (verdict, win, row, diff)
            elif with_output[key][0] == "mismatch" and verdict != "mismatch":
                _, owin, orow, odiff = with_output[key]
                result["new_mismatches"].append({
                    "edid": orow["edid"], "form": "%s:%s" % key, "winner": owin,
                    "fields": sorted(odiff), "without": verdict})
            if on and win is not None and win != model.own:
                result["overridden_later"] += 1
            if on and verdict == "mismatch":
                if diff & HEAD_FIELDS:
                    result["head_candidates"].append({
                        "edid": row["edid"], "form": "%s:%s" % key, "winner": win,
                        "facegen": "%s (%s)" % (plugin, "/".join(geom[:2])), "fields": sorted(diff)})
                else:
                    result["tint_only"] += 1
            counts[verdict] = counts.get(verdict, 0) + 1
        result["on" if on else "off"] = counts
    later = [m for m in result["new_mismatches"] if m["winner"] != model.own]
    if later:
        from modops_faceforward import detect
        repairable = {"%s:%s" % key for key, _, source, _ in detect(model) if source}
        result["left_to_face_forward"] = [m for m in later if m["form"] in repairable]
        result["new_mismatches"] = [m for m in result["new_mismatches"]
                                    if m not in result["left_to_face_forward"]]
    result["regression"] = bool(result["new_mismatches"])
    return result


def assess_output(produced, log_text, esp_name=ESP_NAME, context=None):
    """Return the completeness verdict of an EasyNPC output folder."""
    produced = Path(produced)
    verdict = {"complete": False, "problems": [], "overrides": 0, "facegen": 0,
               "facegen_missing": 0, "failed_plugins": [], "failed_masters": []}
    esp = next((p for p in produced.rglob("*.esp") if p.name.casefold() == esp_name.casefold()), None)
    if esp is None:
        verdict["problems"].append("MERGED_PLUGIN_MISSING")
        return verdict
    try:
        masters, npcs, _ = read_plugin(esp)
    except (OSError, ValueError, struct.error) as exc:
        verdict["problems"].append("MERGED_PLUGIN_UNREADABLE: " + type(exc).__name__)
        return verdict
    failed = analysis_failures(log_text)
    failed_masters = sorted(m for m in masters if m.casefold() in failed)
    verdict.update(overrides=len(npcs), failed_plugins=sorted(failed), failed_masters=failed_masters)
    if failed_masters:
        verdict["problems"].append("ANALYSIS_FAILED_FOR_OVERRIDDEN_MASTER: " + ", ".join(failed_masters))
    if failed:
        have = facegen_keys(produced)
        wanted = set()
        for form in npcs:
            index = form >> 24
            plugin = masters[index] if index < len(masters) else esp.name
            wanted.add((plugin.casefold(), "%08x" % (form & 0xFFFFFF)))
        missing = wanted - have
        verdict.update(facegen=len(wanted) - len(missing), facegen_missing=len(missing))
        if missing and not failed_masters:
            verdict["problems"].append(
                f"FACEGEN_MISSING: {len(missing)} of {len(wanted)} overridden NPCs while analysis "
                "failed for " + ", ".join(sorted(failed)))
    if context:
        try:
            cover = face_coverage(produced, esp.name, context["mods_dir"], context["mods_lowest_first"],
                                  context.get("game_data"), context.get("plugin_names"),
                                  context.get("output_mod"), context.get("implicit_plugins"))
        except (OSError, ValueError, struct.error, ImportError) as exc:
            verdict["problems"].append("FACE_COVERAGE_UNREADABLE: " + type(exc).__name__)
        else:
            verdict["face_coverage"] = cover
            if cover["regression"]:
                new = cover["new_mismatches"]
                shown = ", ".join("%s %s (%s)" % (m["edid"], m["form"], "/".join(m["fields"])) for m in new[:10])
                verdict["problems"].append(
                    f"FACE_COVERAGE_REGRESSION: the output adds face/facegen mismatches on {len(new)} NPC(s): "
                    f"{shown}{', ...' if len(new) > 10 else ''} "
                    f"({cover['on'].get('mismatch', 0)} with it, {cover['off'].get('mismatch', 0)} without)")
    verdict["complete"] = not verdict["problems"]
    return verdict

"""Offline completeness check for an EasyNPC build (standard library only)."""
from __future__ import annotations
import os, re, struct, zlib
from pathlib import Path
from modops_archive_refs import bsa_inventory
from modops_conflicts import (BASE_PLUGINS, COMPRESSED, PLUGIN_EXTS, decompress_record, effective_load_order,
                              generator_owners, is_foreign_generator_output, iter_records, iter_subrecords, read_tes4)
ESP_NAME = "NPC Appearances Merged.esp"
FAILED_RE = re.compile(r"(?m)^[^\r\n]*\[ERR\] Analysis failed for (.+?)[ \t]*\r?$")
FACEGEOM_RE = re.compile(r"^meshes/actors/character/facegendata/facegeom/([^/]+)/([0-9a-f]{8})\.nif$")
FACETINT_RE = re.compile(r"^textures/actors/character/facegendata/facetint/([^/]+)/([0-9a-f]{8})\.dds$")
FACE_SUBS = (b"PNAM", b"FTST", b"NAM9", b"QNAM", b"NAMA", b"TINI", b"TINC", b"TINV", b"TIAS", b"HCLF", b"TIND")
FORMID_FACE_SUBS, PLUGIN_SUFFIXES, HEAD_FIELDS = frozenset((b"PNAM", b"FTST", b"HCLF")), PLUGIN_EXTS, frozenset(("PNAM", "RNAM"))
GAME_FACEGEN_DIRS = (("geom", "meshes/actors/character/facegendata/facegeom", ".nif"), ("tint", "textures/actors/character/facegendata/facetint", ".dds"))
BASE_GAME_PLUGINS = tuple(n.casefold() for n in BASE_PLUGINS)
def analysis_failures(log_text): return {m.group(1).strip().casefold() for m in FAILED_RE.finditer(log_text or "")}
def read_plugin(path):
    size = (path := Path(path)).stat().st_size
    with path.open("rb") as f:
        tes4 = read_tes4(f, size)
        npcs, count = [], 0
        for _p, tag, _fl, fid, _e, _d in iter_records(f, size, tes4["start"]):
            count += 1
            if tag == b"NPC_": npcs.append(fid)
    return tes4["masters"], npcs, count
def localized_inline_npc_names(path):
    size = (path := Path(path)).stat().st_size
    with path.open("rb") as f:
        tes4 = read_tes4(f, size)
        if not tes4["flags"] & 0x80: return 0
        bad = 0
        for pos, tag, flags, _fid, end, _d in iter_records(f, size, tes4["start"], top=(b"NPC_",)):
            if tag != b"NPC_": continue
            f.seek(pos + 24)
            body = f.read(end - pos - 24)
            if flags & COMPRESSED:
                try: body = decompress_record(body)
                except (ValueError, zlib.error): continue
            bad += sum(1 for _s, p in iter_subrecords(body, wanted={b"FULL"}) if len(p) != 4)
    return bad
def malformed_sources(mods_dir, failed_names):
    wanted, found = {str(n).casefold() for n in failed_names}, {}
    try: folders = sorted(p for p in Path(mods_dir).iterdir() if p.is_dir())
    except OSError: return found
    for folder in folders:
        for name in wanted:
            for cand in (folder / name, *(c for c in folder.glob("*") if c.name.casefold() == name)):
                try: bad = localized_inline_npc_names(cand) if cand.is_file() else 0
                except (OSError, ValueError, struct.error): bad = 0
                if bad:
                    found.setdefault(name, []).append((folder.name, bad))
                    break
    return found
def bsa_paths(path):
    try: return {r["name"].lower() for r in bsa_inventory(path)}
    except (OSError, ValueError, struct.error): return set()
def facegen_keys(root):
    root, keys = Path(root), set()
    def add(rel):
        if (m := FACEGEOM_RE.match(rel.replace("\\", "/").lower())): keys.add((m.group(1), m.group(2)))
    for p in root.rglob("*"):
        if p.is_file():
            if p.suffix.lower() == ".bsa":
                for rel in bsa_paths(p): add(rel)
            elif p.suffix.lower() == ".nif": add(p.relative_to(root).as_posix())
    return keys
def _plugin_header(path):
    with (p := Path(path)).open("rb") as f: tes4 = read_tes4(f, p.stat().st_size)
    return [m.casefold() for m in tes4["masters"]] + [p.name.casefold()], tes4["start"]
def _records(blob):
    pos = 0
    while pos + 24 <= len(blob):
        tag, (length, flags, form) = blob[pos:pos + 4], struct.unpack_from("<III", blob, pos + 4)
        pos += 24
        if tag == b"GRUP": continue
        body, pos = blob[pos:pos + length], pos + length
        if flags & COMPRESSED:
            try: body = decompress_record(body)
            except (ValueError, zlib.error): continue
        yield tag, form, list(iter_subrecords(body))
def _masters(path): return _plugin_header(path)[0]
def _read_top(path, labels):
    size = (p := Path(path)).stat().st_size
    with p.open("rb") as f:
        tes4 = read_tes4(f, size)
        names = [m.casefold() for m in tes4["masters"]] + [p.name.casefold()]
        for pos, tag, flags, form, end, _d in iter_records(f, size, tes4["start"], top=labels):
            if tag not in labels: continue
            f.seek(pos + 24)
            body = f.read(end - pos - 24)
            if flags & COMPRESSED:
                try: body = decompress_record(body)
                except (ValueError, zlib.error): continue
            yield names, tag, form, list(iter_subrecords(body))
def _ref(names, form): return f"{names[min(form >> 24, len(names) - 1)]}:{(form & 0xFFFFFF):06x}"
def npc_records(path, wanted=None):
    rows = {}
    for names, _tag, form, subs in _read_top(path, (b"NPC_",)):
        key = (names[min(form >> 24, len(names) - 1)], f"{form & 0xFFFFFF:08x}")
        if wanted is not None and key not in wanted: continue
        row, template = {"face": [], "rnam": None, "female": False, "templated": False, "edid": ""}, False
        for sub, payload in subs:
            if sub in FACE_SUBS:
                if sub in FORMID_FACE_SUBS and len(payload) == 4: payload = _ref(names, struct.unpack("<I", payload)[0]).encode("latin-1")
                row["face"].append((sub, payload))
            elif sub == b"RNAM" and len(payload) == 4: row["rnam"] = _ref(names, struct.unpack("<I", payload)[0])
            elif sub == b"ACBS" and len(payload) >= 20: row["female"], row["templated"] = bool(struct.unpack_from("<I", payload, 0)[0] & 1), bool(struct.unpack_from("<H", payload, 18)[0] & 1)
            elif sub == b"TPLT": template = True
            elif sub == b"EDID": row["edid"] = payload.split(b"\0", 1)[0].decode("latin-1")
        row["face"], row["templated"] = tuple(row["face"]), row["templated"] and template
        rows[key] = row
    return rows
def npc_face_records(path): return {k: v["face"] for k, v in npc_records(path).items()}
class HeadTables:
    def __init__(self, plugins, order=()):
        self.plugins, self.rank, self.race_rank, self.type_rank, self._loaded, self.types, self.defined, self.races = plugins, {n: i for i, n in enumerate(order)}, {}, {}, set(), {}, set(), {}
    def _load(self, origin):
        if origin in self._loaded or (path := self.plugins.get(origin)) is None:
            self._loaded.add(origin)
            return
        self._loaded.add(origin)
        try:
            rank = self.rank.get(origin, -1)
            for names, tag, form, subs in _read_top(path, (b"HDPT", b"RACE")):
                key = _ref(names, form)
                if tag == b"HDPT":
                    self.defined.add(key)
                    for sub, payload in subs:
                        if sub == b"PNAM" and len(payload) == 4 and rank >= self.type_rank.get(key, -1):
                            self.types[key], self.type_rank[key] = struct.unpack("<I", payload)[0], rank
                elif tag == b"RACE":
                    heads, inhead, sex = {0: [], 1: []}, False, None
                    for sub, payload in subs:
                        if sub == b"NAM0": inhead = True
                        elif inhead and sub in (b"MNAM", b"FNAM"): sex = 0 if sub == b"MNAM" else 1
                        elif inhead and sex is not None and sub == b"HEAD" and len(payload) == 4: heads[sex].append(_ref(names, struct.unpack("<I", payload)[0]))
                    if rank >= self.race_rank.get(key, -1): self.races[key], self.race_rank[key] = heads, rank
        except (OSError, ValueError, struct.error): return
    def exists(self, ref):
        self._load(ref.split(":", 1)[0])
        return ref in self.defined
    def head_type(self, ref):
        self._load(ref.split(":", 1)[0])
        return self.types.get(ref)
    def race_defaults(self, race, female):
        if not race: return []
        self._load(race.split(":", 1)[0])
        return self.races.get(race, {}).get(1 if female else 0, [])
    def effective_parts(self, row):
        parts = {p.decode("latin-1") for t, p in row["face"] if t == b"PNAM"}
        have = {self.head_type(p) for p in parts} - {None}
        for d in self.race_defaults(row["rnam"], row["female"]):
            if (k := self.head_type(d)) is not None and k not in have:
                parts.add(d)
                have.add(k)
        return parts
def face_diff(a, b, tables):
    diff = set()
    if a["rnam"] != b["rnam"]: diff.add("RNAM")
    if tables.effective_parts(a) != tables.effective_parts(b): diff.add("PNAM")
    def group(row):
        fields, layers = {}, []
        for tag, payload in row["face"]:
            if tag == b"TINI": layers.append([payload])
            elif tag in (b"TINC", b"TINV", b"TIND") and layers: layers[-1].append((tag, payload))
            elif tag not in (b"TIAS", b"PNAM"): fields.setdefault(tag, []).append(payload)
        return fields, sorted(map(repr, layers))
    near = lambda x, y: len(x) == len(y) and not len(x) % 4 and max(abs(i - j) for i, j in zip(struct.unpack(f"<{len(x)//4}f", x), struct.unpack(f"<{len(x)//4}f", y))) < 0.01
    (fa, la), (fb, lb) = group(a), group(b)
    for tag in (b"FTST", b"HCLF", b"NAM9", b"QNAM", b"NAMA"):
        x, y = fa.get(tag, []), fb.get(tag, [])
        if x != y and not (tag in (b"NAM9", b"QNAM") and len(x) == len(y) == 1 and near(x[0], y[0])): diff.add(tag.decode())
    if la != lb: diff.add("TINT")
    return diff
def _scan_loose(base, sub, ext):
    out, root = set(), Path(base) / sub
    try: folders = [p for p in root.iterdir() if p.is_dir()]
    except OSError: return out
    for folder in folders:
        try:
            for e in os.scandir(folder):
                if e.is_file() and e.name.lower().endswith(ext) and len(e.name) == 8 + len(ext): out.add((folder.name.casefold(), e.name[:8].lower()))
        except OSError: continue
    return out
def _scan_bsa(path):
    geom, tint = set(), set()
    for rel in bsa_paths(path):
        if (m := FACEGEOM_RE.match(rel)): geom.add((m.group(1), m.group(2)))
        elif (m := FACETINT_RE.match(rel)): tint.add((m.group(1), m.group(2)))
    return geom, tint
def output_facegen(root):
    g_loose, t_loose, g_bsa, t_bsa = output_facegen_split(root)
    return g_loose | g_bsa, t_loose | t_bsa
def _owns(archive_name, stem): return (n := archive_name.lower()) == stem + ".bsa" or n.startswith(stem + " - ")
def plugin_files(mods_dir, mods_lowest_first, game_data):
    plugins, owner = {}, {}
    if game_data and Path(game_data).is_dir():
        for e in os.scandir(game_data):
            if e.is_file() and e.name.lower().endswith(PLUGIN_SUFFIXES): plugins[e.name.casefold()], owner[e.name.casefold()] = Path(e.path), None
    owners = generator_owners(mods_dir, list(mods_lowest_first))
    for mod in mods_lowest_first:
        folder = Path(mods_dir) / mod
        try: names = [e.name for e in os.scandir(folder) if e.is_file() and e.name.lower().endswith(PLUGIN_SUFFIXES)]
        except OSError: continue
        for name in names:
            if not is_foreign_generator_output(name, mod, owners): plugins[name.casefold()], owner[name.casefold()] = folder / name, mod
    return plugins, owner
def facegen_sources(mods_dir, mods_lowest_first, game_data, order):
    index, position, owners = {"geom": {}, "tint": {}}, {n: i for i, n in enumerate(order)}, generator_owners(mods_dir, list(mods_lowest_first))
    def put(kind, keys, prio, src):
        for k in keys: index[kind].setdefault(k, []).append((prio, src))
    def archives(folder):
        try: return sorted(e.path for e in os.scandir(folder) if e.is_file() and e.name.lower().endswith(".bsa"))
        except OSError: return []
    def add_bsa(bsa, prio, src):
        g, t = _scan_bsa(bsa)
        put("geom", g, prio, src)
        put("tint", t, prio, src)
    if game_data and Path(game_data).is_dir():
        for bsa in archives(game_data): add_bsa(bsa, (0, -1), ("game",))
        for kind, sub, ext in GAME_FACEGEN_DIRS: put(kind, _scan_loose(game_data, sub, ext), (0, 0), ("game",))
    for rank, mod in enumerate(mods_lowest_first):
        folder = Path(mods_dir) / mod
        try: names = [e.name for e in os.scandir(folder) if e.is_file() and e.name.lower().endswith(PLUGIN_SUFFIXES)]
        except OSError: continue
        for bsa in archives(folder):
            base = os.path.basename(bsa)
            for name in names:
                if not is_foreign_generator_output(name, mod, owners) and _owns(base, os.path.splitext(name)[0].lower()) and name.casefold() in position:
                    add_bsa(bsa, (1, position[name.casefold()]), ("bsa", mod, name.casefold()))
                    break
        for kind, sub, ext in GAME_FACEGEN_DIRS: put(kind, _scan_loose(folder, sub, ext), (2, rank), ("loose", mod))
    return index
def output_facegen_split(root):
    root = Path(root)
    loose = {k: _scan_loose(root, sub, ext) for k, sub, ext in GAME_FACEGEN_DIRS}
    geom, tint = set(), set()
    for p in root.rglob("*.bsa"):
        g, t = _scan_bsa(p)
        geom |= g
        tint |= t
    return loose["geom"], loose["tint"], geom, tint
class FaceModel:
    def __init__(self, mods_dir, mods_lowest_first, game_data, plugin_names=None, esp=None, esp_name=ESP_NAME, produced=None, output_mod=None, wanted=None, implicit=None):
        implicit, self.own = (BASE_PLUGINS if implicit is None else implicit), esp_name.casefold()
        mods = [m for m in mods_lowest_first if m.casefold() != ((output_mod or "").casefold() if esp is not None else "")]
        self.plugins, self.owner = plugin_files(mods_dir, mods, game_data)
        if esp is not None: self.plugins.pop(self.own, None)
        if plugin_names is None: listed = sorted(self.plugins, key=lambda n: (self.owner.get(n) is not None, n))
        else:
            listed = [n for n in plugin_names if n.casefold() in self.plugins or n.casefold() == self.own]
            have = {n.casefold() for n in listed}
            listed += [self.plugins[str(n).casefold()].name for n in implicit if str(n).casefold() in self.plugins and str(n).casefold() not in have]
        if esp is not None and self.own not in {n.casefold() for n in listed}: listed.append(esp_name)
        self.order = [n.casefold() for n in effective_load_order(listed, {n.casefold(): {"path": self.plugins.get(n.casefold(), esp)} for n in listed}, implicit=implicit)]
        self.position, self.index, self.out_rows = {n: i for i, n in enumerate(self.order)}, facegen_sources(mods_dir, mods, game_data, self.order), (npc_records(esp) if esp is not None else {})
        self.wanted = set(self.out_rows) if (wanted is None and esp is not None) else wanted
        self.records, self.masters, origins = ({self.own: self.out_rows} if esp is not None else {}), {}, ({o for o, _ in self.wanted} if self.wanted is not None else None)
        for name in self.order:
            if (path := self.plugins.get(name)) is None or (esp is not None and name == self.own): continue
            try:
                names = _masters(path)
                self.masters[name] = names[:-1]
                if (origins is None or (origins & set(names))) and (rows := npc_records(path, self.wanted)): self.records[name] = rows
            except (OSError, ValueError, struct.error): continue
        if esp is not None: self.masters[self.own] = _masters(esp)[:-1]
        self.out_loose_geom, self.out_loose_tint, self.out_bsa_geom, self.out_bsa_tint = output_facegen_split(produced) if produced is not None else (set(), set(), set(), set())
        lowered = [m.casefold() for m in mods_lowest_first]
        self.out_rank = (lowered.index((output_mod or "").casefold()) if (output_mod or "").casefold() in lowered else len(lowered)) - 0.5
        self.tables, self._dropped = HeadTables(dict(self.plugins, **({self.own: esp} if esp is not None else {})), self.order), None
    def dropped_without_output(self):
        if self._dropped is None:
            gone = {self.own}
            while (add := {n for n, ms in self.masters.items() if n not in gone and any(m in gone for m in ms)}): gone |= add
            self._dropped = gone
        return self._dropped
    def winner(self, key, on=True):
        gone = set() if on else self.dropped_without_output()
        return next((n for n in reversed(self.order) if n not in gone and key in self.records.get(n, {})), None)
    def provider(self, kind, key, on=True):
        best = max(self.index[kind].get(key, ()), key=lambda x: x[0], default=None)
        if on and self.own in self.position:
            for found, prio in (((self.out_loose_geom if kind == "geom" else self.out_loose_tint), (2, self.out_rank)), ((self.out_bsa_geom if kind == "geom" else self.out_bsa_tint), (1, self.position[self.own]))):
                if key in found and (best is None or prio > best[0]): best = (prio, ("output",))
        return best
    def source_row(self, key, source):
        plugin = self.own if source[0] == "output" else (next((n for n in reversed(self.order) if n in BASE_GAME_PLUGINS and key in self.records.get(n, {})), None) if source[0] == "game" else (source[2] if source[0] == "bsa" and key in self.records.get(source[2], {}) else next((n for n in reversed(self.order) if self.owner.get(n) == source[1] and key in self.records.get(n, {})), None)))
        if plugin is None: plugin = key[0] if key in self.records.get(key[0], {}) else None
        return plugin, (self.records.get(plugin, {}).get(key) if plugin else None)
    def assess(self, key, on=True):
        if (win := self.winner(key, on)) is None: return "no_record", None, None, None, None, None, set()
        if (row := self.records[win][key])["templated"]: return "templated", win, row, None, None, None, set()
        if (geom := self.provider("geom", key, on)) is None: return "no_facegeom", win, row, None, None, None, set()
        plugin, src = self.source_row(key, geom[1])
        if self.provider("tint", key, on) is None: return "geom_no_tint", win, row, plugin, src, geom[1], set()
        if src is None: return "source_unknown", win, row, plugin, None, geom[1], set()
        return ("mismatch" if (diff := face_diff(row, src, self.tables)) else "match"), win, row, plugin, src, geom[1], diff
def face_coverage(produced, esp_name, mods_dir, mods_lowest_first, game_data=None, plugin_names=None, output_mod=None, implicit=None):
    esp = next((p for p in Path(produced).rglob("*.esp") if p.name.casefold() == esp_name.casefold()), None)
    model = FaceModel(mods_dir, mods_lowest_first, game_data, plugin_names, esp, esp_name, produced, output_mod, implicit=implicit)
    result, with_output = {"on": {}, "off": {}, "overrides": len(model.out_rows), "head_candidates": [], "tint_only": 0, "overridden_later": 0, "new_mismatches": [], "left_to_face_forward": []}, {}
    for on in (True, False):
        counts = {}
        for key in sorted(model.out_rows):
            verdict, win, row, plugin, src, geom, diff = model.assess(key, on)
            if on:
                with_output[key] = (verdict, win, row, diff)
                if win is not None and win != model.own: result["overridden_later"] += 1
                if verdict == "mismatch":
                    if diff & HEAD_FIELDS: result["head_candidates"].append({"edid": row["edid"], "form": f"{key[0]}:{key[1]}", "winner": win, "facegen": f"{plugin} ({'/'.join(geom[:2])})", "fields": sorted(diff)})
                    else: result["tint_only"] += 1
            elif with_output[key][0] == "mismatch" and verdict != "mismatch":
                _, owin, orow, odiff = with_output[key]
                result["new_mismatches"].append({"edid": orow["edid"], "form": f"{key[0]}:{key[1]}", "winner": owin, "fields": sorted(odiff), "without": verdict})
            counts[verdict] = counts.get(verdict, 0) + 1
        result["on" if on else "off"] = counts
    if (later := [m for m in result["new_mismatches"] if m["winner"] != model.own]):
        repairable = {f"{k[0]}:{k[1]}" for k, _, s, _ in __import__("modops_faceforward").detect(model) if s}
        result["left_to_face_forward"] = [m for m in later if m["form"] in repairable]
        result["new_mismatches"] = [m for m in result["new_mismatches"] if m not in result["left_to_face_forward"]]
    result["regression"] = bool(result["new_mismatches"])
    return result
def assess_output(produced, log_text, esp_name=ESP_NAME, context=None):
    produced, verdict = Path(produced), {"complete": False, "problems": [], "overrides": 0, "facegen": 0, "facegen_missing": 0, "failed_plugins": [], "failed_masters": []}
    if (esp := next((p for p in produced.rglob("*.esp") if p.name.casefold() == esp_name.casefold()), None)) is None: return {**verdict, "problems": ["MERGED_PLUGIN_MISSING"]}
    try: masters, npcs, _ = read_plugin(esp)
    except (OSError, ValueError, struct.error) as exc: return {**verdict, "problems": ["MERGED_PLUGIN_UNREADABLE: " + type(exc).__name__]}
    failed = analysis_failures(log_text)
    verdict.update(overrides=len(npcs), failed_plugins=sorted(failed), failed_masters=(fm := sorted(m for m in masters if m.casefold() in failed)))
    if fm: verdict["problems"].append("ANALYSIS_FAILED_FOR_OVERRIDDEN_MASTER: " + ", ".join(fm))
    if failed:
        wanted = {((masters[f >> 24] if (f >> 24) < len(masters) else esp.name).casefold(), f"{f & 0xFFFFFF:08x}") for f in npcs}
        missing = wanted - facegen_keys(produced)
        verdict.update(facegen=len(wanted) - len(missing), facegen_missing=len(missing))
        if missing and not fm: verdict["problems"].append(f"FACEGEN_MISSING: {len(missing)} of {len(wanted)} overridden NPCs while analysis failed for " + ", ".join(sorted(failed)))
    if context:
        try: cover = face_coverage(produced, esp.name, context["mods_dir"], context["mods_lowest_first"], context.get("game_data"), context.get("plugin_names"), context.get("output_mod"), context.get("implicit_plugins"))
        except (OSError, ValueError, struct.error, ImportError) as exc: verdict["problems"].append("FACE_COVERAGE_UNREADABLE: " + type(exc).__name__)
        else:
            verdict["face_coverage"] = cover
            if cover["regression"]:
                new = cover["new_mismatches"]
                verdict["problems"].append(f"FACE_COVERAGE_REGRESSION: the output adds face/facegen mismatches on {len(new)} NPC(s): " + ", ".join(f"{m['edid']} {m['form']} ({'/'.join(m['fields'])})" for m in new[:10]) + f"{', ...' if len(new) > 10 else ''} ({cover['on'].get('mismatch', 0)} with it, {cover['off'].get('mismatch', 0)} without)")
    verdict["complete"] = not verdict["problems"]
    return verdict

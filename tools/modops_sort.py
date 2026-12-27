"""Deterministic topological MO2 load ordering."""
import collections, functools, heapq, io, json, os, re, shutil, struct, time, zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from modops_shared import read_json, read_json_or, try_or, write_json
_PLUGIN_EXTS, _SHAPE_CACHE = (".esp", ".esm", ".esl"), {}
def _fields(kind, flags, body, *, skip_xxxx=False):
    """[(tag, value)] of one record; raises when the sizes do not add up, as in a navmesh that lost six bytes."""
    lbl = kind.decode("latin-1")
    if flags & 0x40000:
        if len(body) < 4: raise ValueError(f"{lbl} compressed record is truncated")
        exp = struct.unpack_from("<I", body, 0)[0]
        try: body = zlib.decompress(body[4:])
        except zlib.error as exc: raise ValueError(f"{lbl} compressed record failed to decompress") from exc
        if len(body) != exp: raise ValueError(f"{lbl} compressed record size mismatch")
    pos, big, out = 0, None, []
    while pos < len(body):
        if pos + 6 > len(body): raise ValueError(f"{lbl} subrecord header is truncated")
        tag, size = struct.unpack_from("<4sH", body, pos)
        pos += 6
        if big is not None:
            if tag == b"XXXX": raise ValueError(f"{lbl} consecutive XXXX subrecords")
            size, big = big, None
        if tag == b"XXXX":
            if size != 4 or pos + 4 > len(body): raise ValueError(f"{lbl} XXXX subrecord is broken")
            big = struct.unpack_from("<I", body, pos)[0]
            if skip_xxxx:
                pos += 4
                continue
        if pos + size > len(body) or sum(c < 32 for c in tag) > 1: raise ValueError(f"{lbl} record is broken")
        out.append((tag, body[pos:pos + size]))
        pos += size
    if big is not None: raise ValueError(f"{lbl} dangling XXXX subrecord")
    return out
def _walk_plugin(path, *, shape=False):
    from modops_conflicts import read_tes4
    p = Path(path)
    st = p.stat()
    key = (os.path.normcase(os.path.normpath(os.path.abspath(p))), st.st_mtime_ns, st.st_size)
    if shape and key in _SHAPE_CACHE: return _SHAPE_CACHE[key]
    data = p.read_bytes()
    head = read_tes4(io.BytesIO(data), size := len(data))
    masters = tuple(m.casefold() for m in head["masters"])
    if shape and len(set(masters)) != len(masters): raise ValueError("duplicate masters")
    pos, ends, out, seen = head["start"], [], ([("TES4", data[:head["start"]])] if shape else {}), collections.Counter()
    while pos < size:
        while ends and (pos == ends[-1][0] if shape else pos >= ends[-1][0]):
            ends.pop()
            if shape: out.append(("END",))
        if pos + 24 > size: raise ValueError("truncated header")
        kind, rsz, flg, form = struct.unpack_from("<4sIII", data, pos)
        if kind == b"GRUP":
            if rsz < 24 or pos + rsz > size or (shape and ends and pos + rsz > ends[-1][0]): raise ValueError("bad GRUP size")
            ends.append((pos + rsz, data[pos + 8:pos + 16]))
            if shape: out.append(("GRUP", data[pos + 8:pos + 24]))
            pos += 24
        else:
            if (end := pos + 24 + rsz) > size or (shape and ends and end > ends[-1][0]): raise ValueError("truncated record")
            if shape and form and form >> 24 > len(masters): raise ValueError("unresolved record master index")
            body = data[pos + 24:end]
            if shape: out.append(("record", kind, flg & ~0x40000, form, data[pos + 16:pos + 24], tuple(_fields(kind, flg, body, skip_xxxx=True))))
            else:
                out[(form, seen[form])] = (kind, flg, body, tuple(g for _, g in ends))
                seen[form] += 1
            pos = end
    if not shape: return list(masters), head["flags"] & 0x281, out
    while ends and pos == ends[-1][0]:
        ends.pop()
        out.append(("END",))
    if ends: raise ValueError("unclosed group")
    res = (masters, head["flags"], out)
    if (time.time_ns() - st.st_mtime_ns > 2_000_000_000 and size == st.st_size
            and (st2 := try_or(p.stat, None, OSError)) is not None and (st2.st_mtime_ns, st2.st_size) == (st.st_mtime_ns, st.st_size)):
        if len(_SHAPE_CACHE) >= 2048: _SHAPE_CACHE.clear()
        _SHAPE_CACHE[key] = res
    return res
def _promotion_shape(path): return _walk_plugin(path, shape=True)
def _records(path): return _walk_plugin(path)
def _promotion_proof(base, translation):
    from modops_translate import RECORD_SUBRECORDS
    unambiguous = frozenset(("FULL", "DESC", "SHRT", "ITXT"))
    text_fields = {k.encode(): frozenset(t.encode() for t in tags if t in unambiguous) for k, tags in RECORD_SUBRECORDS.items()}
    for k in (b"ENCH", b"AVIF", b"LSCR", b"RACE", b"CLAS"): text_fields[k] = frozenset((b"FULL", b"DESC"))
    try:
        (ma, fa, a), (mb, fb, b) = _promotion_shape(base), _promotion_shape(translation)
        if ma != mb: return "master ordering differs; binary references cannot be compared safely"
        if fa != fb or len(a) != len(b): return "plugin headers or record/group structure differ"
        for left, right in zip(a, b):
            if left == right: continue
            if left[0] != "record" or right[0] != "record" or left[:-1] != right[:-1]: return "record headers or group structure differ"
            if len(left[-1]) != len(right[-1]): return "record subrecord structure differs"
            for (ta, va), (tb, vb) in zip(left[-1], right[-1]):
                if (ta, va) == (tb, vb): continue
                if ta != tb or ta not in text_fields.get(left[1], ()) or fa & 0x80: return "non-text or ambiguous subrecord differs"
                for val in (va, vb):
                    if not val.endswith(b"\0") or b"\0" in val[:-1]: return "ambiguous inline text payload"
                    if any(ord(c) < 32 and c not in "\t\r\n" for c in val[:-1].decode("utf-8")): return "ambiguous inline text control characters"
        return None
    except (OSError, ValueError, struct.error, zlib.error) as exc: return f"binary safety proof failed: {type(exc).__name__}: {exc}"
CATEGORIES = ("Core", "1 Fixes, engine and SKSE frameworks", "2 UI, HUD, QoL", "3 Textures: landscape, architecture, clutter", "4 Lighting, weather, water, sky", "5 Flora, trees, grass", "6 NPC and creature appearance, AI, behaviour", "7 Animation, combat, movement (OAR/BFCO-compatible)", "8 Gameplay: perks, magic, economy, survival, alchemy, smithing", "9 Quests, new lands, dungeons, followers", "10 Audio, music, immersion", "11 Armour, weapons, items (distributed by SPID/KID)", "Translation", "Generated", "Patches")
_COMPILED_CATEGORY_RULES = tuple((CATEGORIES[i], re.compile(p, re.I)) for i, p in read_json(Path(__file__).resolve().parents[1] / "config" / "sort-categories.json"))
_CATEGORY_ALIASES = {k: cat for cat in CATEGORIES for k in (cat.casefold(), re.sub(r"^\d+\s+", "", cat).casefold())}
def entry_category(entry):
    if (override := entry.get("category")) is not None:
        if not isinstance(override, str): raise ValueError("category must be a string")
        if (cat := _CATEGORY_ALIASES.get(re.sub(r"^(\d+)[.)]\s*", r"\1 ", override.strip()).casefold())) is None: raise ValueError(f"unknown category: {override}")
        return cat
    if (kind := str(entry.get("kind", "")).casefold()) in ("translation", "generated"): return kind.title()
    name = str(entry.get("name", ""))
    if re.search(r"\b(?:cht|traditional chinese|taiwan.*(?:translation|overlay|localization))\b", name, re.I): return "Translation"
    if entry.get("patch_for") or re.search(r"\bpatch(?:es)?\b", name, re.I): return "Patches"
    return next((cat for cat, pat in _COMPILED_CATEGORY_RULES if pat.search(name)), "Core")
def category_counts(entries):
    counts = dict.fromkeys(CATEGORIES, 0)
    for e in entries: counts[entry_category(e)] += 1
    return counts
def topological(nodes, predecessors, rank=None):
    nodes = list(nodes)
    if len(nodes) != len(set(nodes)): raise ValueError("duplicate entries")
    available, dep, after = set(nodes), {n: set(predecessors.get(n, ())) for n in nodes}, {n: [] for n in nodes}
    if any(n in s or not s <= available for n, s in dep.items()): raise ValueError("invalid dependency reference")
    for n, req in dep.items():
        for p in req: after[p].append(n)
    rank, pos, ordered = rank or {}, {n: i for i, n in enumerate(nodes)}, []
    key = lambda n: (rank.get(n, pos[n]), pos[n], n)  # pos is unique: the node itself is never compared
    heapq.heapify(ready := [key(n) for n, req in dep.items() if not req])
    while ready:
        ordered.append(picked := heapq.heappop(ready)[2])
        for n in after[picked]:
            dep[n].remove(picked)
            if not dep[n]: heapq.heappush(ready, key(n))
    if len(ordered) != len(nodes): raise ValueError("dependency cycle")
    return ordered
_RES = lambda alt: rf"(?<![a-z0-9])(?:{alt})(?![a-z0-9])"
_NEG_PBR = re.compile(r"(?i)(?<![a-z0-9])(?:(?:non|no|not|without)[\s_-]+(?:true[\s_-]*)?pbr(?:-?ed)?|(?:true[\s_-]*)?pbr(?:-?ed)?[\s_-]+free)(?![a-z0-9])")
_PBR_ANY = re.compile(_RES(r"true[\s_-]*pbr|pbr(?:-?ed)?"), re.I)
_PBR_VAN = re.compile(r"(?i)(?:^vanilla\s+pbr|\bvanilla\s+pbr\s+aio)\b")
_PBR_BASE = re.compile(r"(?i)(?:^(?:vanilla|smim)\s+pbr|\bsmim\s+pbr|\bvanilla\s+pbr\s+aio)\b")
_PBR_AIO = re.compile(r"(?i)(?:skurkbro'?s\s+(?:retexture\s+project|.*aio)|vanaheimr\b.*\baio)\b")
def _pbr_kind(name, rx): return not _NEG_PBR.search(s := str(name or "")) and bool(rx.search(s))
def _has_pbr_name(name): return _pbr_kind(name, _PBR_ANY)
_MAP = re.compile(r"_(?:n|p|g|s|f|m|h|em|sk|cnr|rmaos|msn)\.dds$")
@functools.lru_cache(4096)
def _pbr_size(root, _mtime):
    """Median width of up to 16 colour textures under textures/pbr; None without any."""
    paths, sizes = sorted(p for d, _, names in os.walk(root / "textures/pbr") for n in names if (p := os.path.join(d, n).casefold()).endswith(".dds") and not _MAP.search(p)), []
    for p in paths[::max(1, len(paths) // 16)]:
        with open(p, "rb") as f: sizes += [max(struct.unpack_from("<2I", head, 12))] if len(head := f.read(20)) == 20 else []
    return sorted(sizes)[len(sizes) // 2] if sizes else None
def quality_vfs_rank(name, entry=None, root=None):
    try: pbr = root is not None and any(c.name.casefold() == "pbrnifpatcher" and c.is_dir() for c in Path(root).iterdir())
    except OSError: pbr = False
    f = lambda pat: re.search(pat, str(name), re.I)
    fn = lambda pat: re.search(pat, f"{name} {(entry or {}).get('file_name') or ''}", re.I)
    if entry_category(d := {**(entry or {}), "name": name}) == "Translation" and not any(d.get(k) for k in ("requires", "patch_for", "dependencies", "after", "before")): return 0
    if _pbr_kind(name, _PBR_BASE): return 1
    if _pbr_kind(name, _PBR_AIO): return 0.95
    if pbr or _has_pbr_name(name):
        try: size = _pbr_size(Path(root), os.stat(root).st_mtime_ns) if root is not None else None
        except OSError: size = None
        if size is not None: return 0.9 * (1 - min(size, 8192) / 8192)
        if fn(_RES("8k")): return 0.0
        if fn(_RES("4k")): return 0.45
        if fn(_RES("2k")): return 0.675
        if fn(_RES("1k|512")): return 0.7875
        try: has_bsa = root is not None and any(c.suffix.casefold() == ".bsa" and c.is_file() for c in Path(root).iterdir())
        except OSError: has_bsa = False
        return 0.55 if has_bsa else 0
    if fn(r"\bcomplex\s+(?:materials?|parallax)\b"): return 2
    if f(r"^(?:skyrim\s+202x(?!\s+downscale)|skyland\s+aio)\b"): return 3.5
    if fn(_RES("8k|4k") + r"|\bhigh[- ]poly\b") and not fn(r"\bdownscale\b"): return 3
    if fn(_RES("2k") + r"|\bhd[- ]2k\b|^skyland\b"): return 5
    return 6 if fn(_RES("1k|512|x1024") + r"|\(\s*leg[ae]cy\s*\)|\b201[67]\b|\b(?:osmodius|noble skyrim)\b") else 4
def sort_mod_priority(selected, dependencies, rules=(), *, sealed_rules=None, name_key=str.casefold, rank=None):
    selected = list(selected)
    deps = {n: list(dependencies.get(n, ())) for n in selected}
    topological(selected, deps)
    reverse = {n: [] for n in selected}
    for node, parents in deps.items():
        for p in parents: reverse[p].append(node)
    for rule in rules:
        if rule.get("kind") == "mod_after": reverse[rule["dependency"]].append(rule["mod"])
    return topological(selected, reverse, rank=rank)
def pgpatcher_priority(names):
    names = list(names)
    pg, built = [n for n in names if n.casefold() == "pgpatcher output"], [n for n in names if n.casefold() in ("bodyslide output", "pandora output")]
    if not pg and not built: return names
    keep = re.compile(
        r"(?:modops - (?:cht fill|cht lstring repair|cht skypatcher name preserve|cleaned vanilla masters"
        r"|mcm presets|first run|face forward|conflict patch|classic mcm globals)"
        r"|easynpc[ _]output|(?:dyndolod|texgen|xlodgen(?:[ _]terrain)?)[ _]output(?: - .+)?)\Z"
    )
    top = [n for n in names if keep.match(n.casefold())] if pg else []
    return top + pg + built + [n for n in names if n not in top and n not in pg and n not in built]
def sort_plugin_order(plugins, masters, rank=None): return topological(plugins, masters, rank)
def cht_safe_priority(ctx, ordered, entries, disabled=()):
    from modops_conflicts import scan_files
    from modops_translate import Scan, _Strings, _decoded_copy, fit_row, fit_table, plugin_copies, resource_providers
    result, entries = list(ordered), tuple(entries)
    names = {n.casefold(): n for n in result}
    if len(names) != len(result): raise ValueError("duplicate modlist names")
    disabled_keys = {n.casefold() for n in disabled}
    enabled, sc = [n for n in reversed(result) if n.casefold() not in disabled_keys], Scan()
    sc.ctx, sc.enabled, sc.priority, sc.providers, sc.cache = ctx, enabled, {n: i for i, n in enumerate(enabled)}, resource_providers(ctx.mo2, enabled), {}
    sc.strings = _Strings(sc.providers)
    fits, translations = fit_table(sc), {str(e["name"]).casefold() for e in entries if e.get("name") and entry_category(e) == "Translation"}
    reported = {(r["plugin"].casefold(), r["translation_mod"].casefold()) for r in fits}
    for key, chain in sorted(plugin_copies(sc).items()):
        copies = [_decoded_copy(sc, c) for c in chain]
        base = min(copies, key=lambda c: (c["cht"], c["priority"]))
        for copy in copies:
            if copy["priority"] < 0 or copy["mod"].casefold() not in translations or (ident := (key, copy["mod"].casefold())) in reported: continue
            ref = base if base is not copy else min((o for o in copies if o is not copy), key=lambda o: (o["cht"], o["priority"]))
            fits.append(fit_row(ref, copy, copies))
            reported.add(ident)
    fits.sort(key=lambda r: (r["plugin"].casefold(), r["translation_priority"]))
    copies_by_key = plugin_copies(sc)
    for row in fits:
        row["skeleton_fit"] = row["fit"]
        if row["fit"] == "MATCH":
            ch = copies_by_key[row["plugin"].casefold()]
            if (reason := _promotion_proof(next(c for c in ch if c["priority"] == row["base_priority"])["path"], next(c for c in ch if c["priority"] == row["translation_priority"])["path"])):
                row["fit"], row["reasons"] = "UNKNOWN", [reason]
    collisions = {p: (*col["losers"], col["winner"]) for col in scan_files(ctx.mo2 / "mods", enabled)
                  if (p := col["file"].replace("\\", "/").casefold()) not in ("meta.ini", ".modops-install.json", ".modops-generate.json") and not p.endswith(".mohidden")}
    edges = set()
    for entry in entries:
        if (target := names.get(str(entry.get("name", "")).casefold())) is None: continue
        for field in ("requires", "dependencies", "patch_for", "after", "before"):
            refs = entry.get(field) or ()
            for ref in ((refs,) if isinstance(refs, str) else refs):
                if (other := names.get(str(ref).casefold())) is not None and other != target: edges.add((other, target) if field == "before" else (target, other))
    pos_of = lambda o: {n: i for i, n in enumerate(o)}
    def pwin(o):
        rk = pos_of(o)
        return {k: min(ch, key=lambda c: rk.get(c["mod"], len(rk)) if c["priority"] >= 0 else len(rk))["mod"] for k, ch in sc.cache["copies"].items()}
    def cwin(o):
        rk = pos_of(o)
        return {p: min(owners, key=rk.__getitem__) for p, owners in collisions.items()}
    prio, rows = sorted(range(len(fits)), key=lambda i: (fits[i]["plugin"].casefold(), -fits[i]["translation_cht"], -fits[i]["translation_priority"])), [dict(r, status="", reason="", changed_paths=[]) for r in fits]
    def consider(i):
        nonlocal result
        row = rows[i]
        row["changed_paths"] = []
        plugin, provider, visible = row["plugin"].casefold(), (names.get(row["translation_mod"].casefold()) if row["translation_priority"] >= 0 else None), pwin(result)
        winner = visible.get(plugin)
        def block(st, rsn):
            row["status"], row["reason"] = st, rsn
            return False
        if re.fullmatch(r"(?:dyndolod|occlusion)\.(?:esp|esm|esl)", plugin): return block("blocked", "load-order-generated plugin is not promotable")
        if row["fit"] != "MATCH": return block(row["fit"].lower(), "; ".join(row["reasons"]) or "translation fit is not MATCH")
        if provider is None: return block("blocked", "game Data cannot be moved")
        if winner == provider: return block(row["status"], row["reason"]) if row["status"] == "promoted" else block("already_wins", "matching translation already wins")
        if any(o["plugin"].casefold() == plugin and o["skeleton_fit"] == "MATCH" and o["translation_mod"] == winner for o in fits): return block("existing_match_wins", "another matching translation already wins")
        if winner is None: return block("blocked", "winning provider cannot be moved above")
        chain = copies_by_key[plugin]
        if (reason := _promotion_proof(next(c for c in chain if c["mod"] == winner)["path"], next(c for c in chain if c["priority"] == row["translation_priority"])["path"])):
            row["fit"], row["reasons"] = "UNKNOWN", [reason]
            return block("unknown", reason)
        proposed = result.copy()
        proposed.remove(provider)
        proposed.insert(proposed.index(winner), provider)
        old_pos, new_pos, bf, af, nv = pos_of(result), pos_of(proposed), cwin(result), cwin(proposed), pwin(proposed)
        broken = sorted((h, l) for h, l in edges if old_pos[h] < old_pos[l] and new_pos[h] > new_pos[l])
        changed = ({p for p in bf if bf[p] != af[p]} | {k for k in visible if visible[k] != nv[k]}) - {plugin}
        if broken or changed:
            row["changed_paths"] = sorted(changed)
            return block("blocked", "; ".join((["priority constraints: " + ", ".join(f"{a} above {b}" for a, b in broken)] if broken else []) + (["other VFS winners would change"] if changed else [])))
        result, row["status"], row["reason"] = proposed, "promoted", "binary-equivalent translation promoted; BSA resource winners are not checked"
        return True
    while any(consider(i) for i in prio): pass
    return result, rows
def cht_new_unsafe_winners(ctx, proposed_high_first, disabled, fit_rows):
    from modops_conflicts import ordered_mods, plugin_paths
    from modops_translate import GAME_LABEL
    dis, old = {n.casefold() for n in disabled}, plugin_paths(ctx.mo2, ctx.game, list(ordered_mods(ctx.profile_dir)))
    proposed = plugin_paths(ctx.mo2, ctx.game, [n for n in reversed(list(proposed_high_first)) if n.casefold() not in dis])
    unsafe = []
    for row in fit_rows:
        if row["fit"] not in ("MATCH", "STALE", "UNKNOWN") or (winner := proposed.get(key := row["plugin"].casefold())) is None: continue
        provider, is_data = winner["provider"], row.get("translation_priority") == -1
        if (is_data and provider is not None) or (not is_data and (provider is None or provider.casefold() != row["translation_mod"].casefold())): continue
        prev = old.get(key)
        old_prov = prev["provider"] if prev is not None else None
        if prev is not None and ((old_prov is None and provider is None) or (old_prov is not None and provider is not None and old_prov.casefold() == provider.casefold())): continue
        fit, reasons = row["fit"], list(row["reasons"])
        if fit == "MATCH" and prev is not None and (reason := _promotion_proof(prev["path"], winner["path"])): fit, reasons = "UNKNOWN", [reason]
        if fit != "MATCH": unsafe.append({"plugin": row["plugin"], "old_provider": GAME_LABEL if prev is not None and old_prov is None else old_prov, "new_provider": GAME_LABEL if provider is None else provider, "translation_mod": None if is_data else row["translation_mod"], "base_mod": row.get("base_mod"), "fit": fit, "reasons": reasons})
    return unsafe
CORE_SKYUI_SWFS = frozenset(("inventorymenu.swf", "magicmenu.swf", "favoritesmenu.swf", "bartermenu.swf", "containermenu.swf", "craftingmenu.swf", "map.swf", "quest_journal.swf"))
NORDIC_UI = "nordic ui - interface overhaul"
_UI_PINNED = re.compile(
    r"^(?:modops - |easynpc(?:[ _]output|\b.*\boutput|\b.*missing asset)"
    r"|(?:dyndolod|texgen|xlodgen(?:[ _]terrain)?|pgpatcher|pandora|bodyslide)[ _]output"
    r"|grass cache(?:\s*\(|$|\s+\d))",
    re.I,
)
_UI_CHT = re.compile(r"\b(?:cht|chinese|translation)\b", re.I)
_UI_STYLED = re.compile(r"\b(?:nordic|reskin|dear\s*diary|untarnished|edge\s*ui|cht|chinese|translation)\b", re.I)
_UI_RESKIN = re.compile(r"\b(?:reskin|nordic(?:\s+ui|-ish))\b", re.I)
_UI_NOISE = frozenset("nordic reskin dragonborn patch patches style styled skin like retexture menu menus overhaul skyui skyrim refined edition special interface the for and with from".split())
def _ui_subject(name): return {t[:-2] if t.endswith("ie") and len(t) > 5 else t for t in re.findall(r"[a-z]{3,}", name.casefold().replace("quick loot", "quickloot")) if t not in _UI_NOISE}
def _swf_skyui_state(path):
    raw = path.read_bytes()
    if len(raw) < 16 or raw[:3] not in (b"FWS", b"CWS", b"ZWS", b"GFX", b"CFX"): return "corrupt"
    if raw[:3] == b"ZWS": return "valid"
    try: payload = (zlib.decompress(raw[8:]) if raw[:1] == b"C" else raw).lower()
    except zlib.error: return "corrupt"
    return "skyui" if b"skyui" in payload or b"ski_" in payload else "plain"
def _paper_map(root, top):
    lod, tex = root / "meshes/terrain/tamriel", root / "textures/terrain/tamriel"
    if any(n.startswith("fwmf") and n.endswith(".ini") for n in top) or any((tex / n).is_file() for n in ("skyrim.dds", "back.dds")): return True
    return (lod / "tamriel.32.0.0.btr").is_file() and not any(any(lod.glob(f"tamriel.{n}.*.btr")) for n in (4, 8, 16))
_SUPERSEDED = re.compile(r"[\[(]\s*(?:super[sc]eded|outdated|deprecated|obsolete|old(?: version)?|redundant)\s*[\])]", re.I)
_ADDON, _UPGRADE_CHAINS = re.compile(r"\b(?:patch|patches|addon)\b", re.I), None
def _upgrade_chains():  # (legacy_rx, successor_rx) from config/renewal-slots.json, loaded once
    global _UPGRADE_CHAINS
    if _UPGRADE_CHAINS is None:
        try: _UPGRADE_CHAINS = tuple((re.compile(c["legacy"], re.I), re.compile(c["successor"], re.I)) for c in read_json(Path(__file__).resolve().parents[1] / "config" / "renewal-slots.json").get("upgrade_chains", ()))
        except (OSError, ValueError, KeyError, TypeError, re.error): _UPGRADE_CHAINS = ()
    return _UPGRADE_CHAINS
_FEM = re.compile(r"\b(?:princess horse riding|sidesaddle|pretty (?:combat|jump) animations|2b dodge|female|feminine|girly|wom[ae]n|ladies|kunoichi|valkyrie|catwalk|high\s*heels?)\b", re.I)
_DUPES = {"animals report no crime - skypatcher": "skypatcher - narc remade - no animals report crimes"}
_TOOL_EXES = frozenset(("bethini.exe", "facefxwrapper.exe", "sse nif optimizer.exe", "sseedit.exe", "sseedit64.exe", "sseeditquickautoclean.exe"))
_OBSOLETE_TEX = re.compile(r"^(?:skyrim 20(?:1[789]|20)|skyrim 202x downscale|skyrim hd(?: se| - 2k)?|tamriel retextured|optimized sse textures)\b|\(\s*leg[ae]cy\s*\)", re.I)
_MODERN_TEX = re.compile(r"\b(?:pbr|complex (?:material|parallax)|skyrim 202x(?! downscale))\b", re.I)
_VER = r"(?:v\d+(?:\.\d+)*|\d+\.\d+(?:\.\d+)*)"
def _dup_stem(s):  # keeps pbr/parallax/part: an addon never collapses onto its base
    s = re.sub(rf"(?:\s+{_VER})?$", "", s, flags=re.I)
    while (t := re.sub(rf"(?:\s*[-\u2014]\s*|\s+)(?:se|sse|hq|8k|4k-2k|4k|2k-1k|2k|1k|optimized|downscale|lite|reduced|{_VER})$", "", s, flags=re.I)) != s: s = t
    return " ".join(s.split()).casefold()
def _dup_score(s): return next((v for v, alt in ((0, "optimized|downscale|lite|reduced"), (3, "8k|4k"), (0, "2k"), (-1, "1k|512|x1024")) if re.search(_RES(alt), s, re.I)), 1)
def _subject(name): return set(re.findall(r"[a-z]+", _SUPERSEDED.sub("", name).casefold())) - {"animations", "animation", "and", "ii", "iii", "the"}
def _read_low(p, fold=str.casefold):
    try: return fold(p.read_bytes().decode("utf-8", "replace"))
    except OSError: return ""
def _oar_fem(p):  # an OAR config.json gating on IsFemale directly or through a non-empty condition preset
    if not (raw := _read_low(p)): return False
    try: doc = json.loads(raw)
    except ValueError: return "isfemale" in raw
    cj = json.dumps(doc.get("conditions")) if isinstance(doc, dict) else ""
    return isinstance(doc, dict) and bool(doc.get("conditionpresets") or "isfemale" in cj or '"condition": "preset"' in cj)
def _hkx_leak(base):  # .hkx males can play: loose, or DAR/OAR without IsFemale
    if not base.is_dir(): return False
    for p, s in ((p, [s.casefold() for s in p.relative_to(base).parts]) for p in base.rglob("*") if p.is_file()):
        if not s[-1].endswith(".hkx") or "female" in s: continue
        if (k := next((i for i, t in enumerate(s) if t in ("openanimationreplacer", "dynamicanimationreplacer")), None)) is None:
            if "male" not in s[:-1]: return True
        elif s[k][0] == "d":  # only this file's own DAR ancestors, never a sibling condition folder
            if (c := "".join(_read_low(d / "_conditions.txt") for d in p.parents[:len(s) - k - 1])) and "isfemale" not in c: return True
        elif (cfgs := [d / "config.json" for d in p.parents[:len(s) - k - 1] if (d / "config.json").is_file()]) and not any(_oar_fem(c) for c in cfgs): return True
    return False
def _female_leak(anim):  # character/animations, or a mod root (plus horse/mount)
    if (anim.name.casefold(), anim.parent.name.casefold()) == ("animations", "character"): return _hkx_leak(anim)
    return any(_hkx_leak(anim / "meshes/actors" / s) for s in ("character/animations", "horse"))
def _text_mod(name): return bool(_UI_PINNED.match(name) or _UI_CHT.search(name)) or name.casefold().startswith("zz - ")
def _shipped(root):
    files = (os.path.join(d, n) for d, _, names in os.walk(root) for n in names)
    return (r for f in files if not (r := os.path.relpath(f, root).replace("\\", "/").casefold()).startswith((".modops", "meta.ini", "install-selection", "source/", "scripts/source/")))
def _code(data):
    """What a compiled script does, without its texts, line numbers and temporary names; None when it cannot be read."""
    from modops_translate import _pex_parse
    try: functions, _, names = _pex_parse(data)  # shortcut: starting values of variables are not compared, extend _pex_parse when one matters
    except (ValueError, IndexError, struct.error): return None
    plain = lambda a: 2 if a[0] == 2 else a[1].casefold() if a[0] == 1 else tuple(a)
    return [(name.casefold(), [(op, [plain(a) for a in args]) for op, args in body]) for name, _, _, body in functions], {n for n in names if not n.startswith("::temp")}
def script_conflicts(mods_dir, ordered):
    """Loose scripts that several mods ship in different builds: [{script, winner, expected, rule, mods}], `ordered` lowest priority first.
    An add-on (its plugin masters, or its MCM/Config folder names, a plugin of every other provider) should win, else the newest compile time (kept in the PEX header).
    A mod of nothing but replacement scripts, such as a settings loader, exists to win: it counts as 90 days newer. Generated and translated copies are not compared."""
    from modops_vfs_engine import _plugin_masters
    owners, rows = {}, []
    for mod in (m for m in ordered if not _text_mod(m)):
        for p in (Path(mods_dir) / mod / "scripts").glob("*.pex"): owners.setdefault(p.name.casefold(), []).append((mod, p))
    @functools.lru_cache(None)
    def header(mod):  # (own plugins, plugins it builds on)
        own = [p for p in (Path(mods_dir) / mod).iterdir() if p.suffix.casefold() in _PLUGIN_EXTS]
        return {p.name.casefold() for p in own}, {m.casefold() for p in own for m in _plugin_masters({"path": p})} | {p.name.casefold() + ext for p in (Path(mods_dir) / mod).glob("MCM/Config/*") for ext in _PLUGIN_EXTS}
    override = functools.lru_cache(None)(lambda mod: all(f.endswith(".pex") and len(owners.get(f[8:], ())) > 1 for f in _shipped(Path(mods_dir) / mod)))
    for script, found in sorted((k, v) for k, v in owners.items() if len(v) > 1):
        built = {mod: (int.from_bytes(data[8:16], "big") if (data := path.read_bytes())[:4] == b"\xfa\x57\xc0\xde" else 0, data[16:]) for mod, path in found}
        mods = list(built)
        addon = [m for m in mods if all(o == m or header(o)[0] & header(m)[1] for o in mods)]
        best = max(addon or mods, key=lambda m: (built[m][0] + override(m) * 7776000, mods.index(m)))
        rows.append({"script": script, "winner": mods[-1], "expected": mods[-1] if built[best][1] == built[mods[-1]][1] or (code := _code(dict(found)[best].read_bytes())) and code == _code(dict(found)[mods[-1]].read_bytes()) else best, "rule": "ADDON_OF_THE_OTHERS" if addon else "NEWER_BUILD", "mods": mods})
    return rows
def vfs_ui_map_guard(mo2_dir, available_high_first, disabled=(), *, extra_plugins=()):
    """Disable orphan/broken UI and map mods, superseded or duplicate mods and female animations leaking to males;
    put reskins above their base. Returns (order, {mod: reason}, moves), highest priority first."""
    order, off, moves, mods_dir, skip = list(available_high_first), {}, [], Path(mo2_dir) / "mods", {str(n).casefold() for n in disabled}
    enabled, tops, ui = [n for n in order if n.casefold() not in skip], {}, {}
    for name in enabled:
        root = mods_dir / name
        tops[name] = {p.name.casefold() for p in root.iterdir()} if root.is_dir() else set()
        found = [p for top, rel in (("interface", "interface"), ("skse", "skse/plugins/wheeler")) if top in tops[name] for p in (root / rel).rglob("*") if p.is_file()]
        ui[name] = {p.relative_to(root).as_posix().casefold(): p for p in found}
    pinned = lambda n: _UI_PINNED.match(n) is not None
    guarded = lambda n: pinned(n) or n.casefold() in ("skyui", NORDIC_UI)
    live = lambda: [n for n in enabled if n not in off]
    free = lambda: [n for n in live() if not guarded(n)]
    def move(name, base, below=0):
        order.remove(name)
        order.insert(order.index(base) + below, name)
        moves.append({"mod": name, "action": f"{'below' if below else 'above'} {base}"})
    has_plugin = lambda n: any(t.endswith(_PLUGIN_EXTS) for t in tops[n])
    plugins = {t for n in enabled for t in tops[n] if t.endswith(_PLUGIN_EXTS)} | {str(p).casefold() for p in extra_plugins}
    if not any(p.startswith("fwmf") and p.endswith(".esp") for p in plugins): off.update({n: "ORPHAN_PAPER_MAP" for n in enabled if not guarded(n) and _paper_map(mods_dir / n, tops[n])})
    sup = [n for n in live() if _SUPERSEDED.search(n)]
    off.update({n: "SUPERSEDED_MOD" for n in sup if not guarded(n) and _subject(n) and any(_subject(n) <= _subject(o) for o in live() if o not in sup and not _ADDON.search(o))})
    off.update({n: "FEMALE_ANIM_SHARED_LEAK" for n in free() if _FEM.search(n) and not re.search(r"\b(?:male|unisex)\b", n, re.I) and _female_leak(mods_dir / n)})
    lk = {n.casefold(): n for n in live()}
    if "relationship dialogue overhaul - update and mcm" not in lk and (rdo_l := lk.get("relationship dialogue overhaul - update and mcm - legacy settings loader")): off[rdo_l] = "ORPHAN_SETTINGS_LOADER"
    off.update({lk[d]: "DUPLICATE_EXCLUSIVE_MOD" for d, k in _DUPES.items() if d in lk and k in lk})
    bare = lambda n: not guarded(n) and not any(t == "skse" or t.endswith((".bsa", *_PLUGIN_EXTS)) for t in tops[n])
    off.update({n: "STANDALONE_TOOL_MOD" for n in live() if bare(n) and tops[n] & _TOOL_EXES})
    hp = r"\b(?:patch(?:es)?|consistency)\b"
    if not any(re.match(r"vanilla hair remake\b", o, re.I) and not re.search(hp, o, re.I) for o in live()):
        off.update({n: "ORPHAN_HAIR_PATCH" for n in free() if re.search(r"\bvanilla hair remake\b.*" + hp, n, re.I)})
    if any(_MODERN_TEX.search(o) and not (bare(o) and _OBSOLETE_TEX.search(o)) for o in live()): off.update({n: "OBSOLETE_DOWNSCALE_PACK" for n in live() if bare(n) and _OBSOLETE_TEX.search(n)})
    stem, meta = {n: _dup_stem(n) for n in live()}, {"meta.ini", ".modops-install.json", "pics", "images", "photos", "docs", "readme.txt"}
    for n in [n for n in live() if bare(n) and not tops[n] & {"pbrnifpatcher", "lightplacer"} and len(stem[n]) >= 5]:
        if any(o != n and stem[o] == stem[n] and "textures" in tops[n] & tops[o] and tops[n] - meta <= tops[o]
           and (bare(o) or _dup_score(o) >= 3) and _dup_score(o) > _dup_score(n) for o in live()): off[n] = "LOWER_RES_DUPLICATE"
    for lx, sx in _upgrade_chains():  # only a real base successor (never an addon/CHT/legacy pack) retires it
        if any(sx.search(o) and not (lx.search(o) or _ADDON.search(o) or _UI_CHT.search(o) or _SUPERSEDED.search(o) or _OBSOLETE_TEX.search(o)) for o in live()): off.update({n: "SUPERSEDED_BY_UPGRADE_CHAIN" for n in free() if lx.search(n)})
    hph = lambda n: re.search(r"\b(?:for\s+hph|with\s+high\s+poly\s+head)\b", n, re.I) and "meshes" in tops[n]
    cas = lambda n: (mods_dir / n / "meshes/actors/character/character assets").rglob("*.nif")
    big = lambda n: any(p.name.casefold() == "femalehead.nif" and p.stat().st_size > 2e5 for p in cas(n))
    if "high poly head.esm" not in plugins and not any(not hph(n) and big(n) for n in live()): off.update({n: "ORPHAN_HPH_MOD" for n in free() if hph(n)})
    swf = {n: {rel: _swf_skyui_state(p) for rel, p in ui[n].items() if rel.startswith("interface/") and rel.endswith(".swf")} for n in live()}
    off.update({n: "CORRUPT_SWF" for n in free() if "corrupt" in swf[n].values()})
    core, names = {f"interface/{n}" for n in CORE_SKYUI_SWFS}, live()
    has_dll = {n: "skse" in tops[n] and any((mods_dir / n / "skse/plugins").rglob("*.dll")) for n in names if ui[n]}
    if any(tops[n] & {"skyui_se.esp", "skyui_se.bsa"} or any(swf[n].get(r) == "skyui" for r in core) for n in names):
        for i, name in enumerate(names):
            if guarded(name) or not (plain := [r for r in core if swf[name].get(r) == "plain"]): continue
            if any(o.casefold() == "skyui" or tops[o] & {"skyui_se.esp", "skyui_se.bsa"} or any(swf[o].get(r) == "skyui" for r in plain) for o in names[i + 1:]): off[name] = "VANILLA_SWF_REGRESSION"
    if not any("interface/deardiary/config.txt" in ui[n] for n in live()):
        off.update({n: "ORPHAN_UI_SKIN" for n in live()
                    if not guarded(n) and any(r.startswith("interface/deardiary/") for r in ui[n]) and not has_dll[n] and not has_plugin(n)})
    names = live()
    nordic = next((n for n in names if n.casefold() == NORDIC_UI), None)
    icons = {f"interface/{n}menu.swf" for n in ("inventory", "barter", "container", "crafting")}
    for name in reversed(names[:names.index(nordic)] if nordic else []):
        if guarded(name) or len(icons & ui[name].keys()) < 2 or has_dll[name] or _UI_STYLED.search(name): continue
        move(name, nordic, 1)
    for skin in [n for n in names if ui[n] and n != nordic and not guarded(n) and not has_dll[n] and _UI_RESKIN.search(n)]:
        above = [n for n in order[:order.index(skin)] if n in has_dll and n not in off and ui[n].keys() & ui[skin].keys()]
        stop = max((i for i, n in enumerate(above) if pinned(n) or _UI_CHT.search(n)), default=-1)
        bases = [n for n in above[stop + 1:] if _ui_subject(skin) & _ui_subject(n) and (has_dll[n] or not _UI_RESKIN.search(n))]
        if bases: move(skin, bases[0])
    upd = re.compile(r"^(.+?)[\s_-]+(?:v?\d+(?:\.\d+)*[\s_-]+)?(?:update|fix|hotfix)\b", re.I)
    for n in [n for n in free() if tops[n] & {"textures", "meshes"} and upd.match(n)]:
        above, pre, on = order[:order.index(n)], upd.match(n)[1].casefold(), set(live())
        if " " not in pre: continue
        text = has_plugin(n) or tops[n] & {"interface", "scripts", "strings"}  # only text can hide a translation that lies between the fix and its base
        stop = max((i for i, o in enumerate(above) if text and (pinned(o) or _UI_CHT.search(o))), default=-1)
        if bases := [o for o in above[stop + 1:] if o in on and re.match(rf"{re.escape(pre)}(?:$|[\s\-_:(])", o, re.I) and not upd.match(o)]: move(n, bases[0])
    on = set(live())
    contested = script_conflicts(mods_dir, [n for n in reversed(order) if n in on])
    for n in dict.fromkeys(r["expected"] for r in contested if r["winner"] != r["expected"]):  # up it goes, unless that changes the winner of any other file
        rows = [r for r in contested if n in r["mods"]]
        above = [o for o in order[:order.index(n)] if o in on]
        passed = above[above.index(base := min((r["winner"] for r in rows if r["expected"] == n), key=order.index)):]
        if any(r["expected"] != n and r["winner"] in passed for r in rows): continue
        wins = lambda f: next((o for o in above if f.split("/")[0] in tops[o] and (_text_mod(o) or not f.endswith(".pex")) and (mods_dir / o / f).is_file()), None)
        if not any(wins(f) in passed for f in _shipped(mods_dir / n)): move(n, base)
    return order, off, moves
REPAIR_MOD = "EasyNPC Missing Asset Repair"
# Who may win a file: a translated copy of a plugin only while it carries the game data of the mod it translates, a patch always over the mod it is made for.
SOURCES, EXTS = "ModOps - CHT Sources", (".esp", ".esm", ".esl")
TRANSLATION = re.compile(r"(?i)\b(?:cht|chinese|zh[-_ ]?tw)\b|taiwan.*(?:translation|overlay|localization)|中文|漢化")
def _bare(vmad):  # script properties without their texts
    from modops_translate import _vmad_spans
    out, last = [], 0
    for start, end, *_ in _vmad_spans(vmad, all_strings=True): out, last = [*out, vmad[last:start]], end
    return b"".join([*out, vmad[last:]])
def _damage(base, copy):
    from modops_translate import _SUBS
    (masters, flags, old), (masters2, flags2, new) = _records(base), _records(copy)
    if masters != masters2 or flags != flags2: return "it belongs to another version (masters or header differ)"
    if gone := len(old.keys() ^ new.keys()): return f"it belongs to another version ({gone} records only in one of them)"
    for (form, _), was in old.items():
        if (now := new[(form, _)]) == was: continue
        text, kind = _SUBS.get(was[0], frozenset()) | {b"FULL"}, was[0].decode("latin-1")
        try: a, b = _fields(*was[:3]), _fields(*now[:3])
        except (ValueError, struct.error, zlib.error) as exc: return f"{kind} {form:08X}: {exc}"
        if (
            now[0] != was[0] or now[3] != was[3]
            or (now[1] & ~0x40000) != (was[1] & ~0x40000)
            or [t for t, _ in a] != [t for t, _ in b]
        ):
            return f"{kind} {form:08X} has other fields"
        gmst_str = was[0] != b"GMST" or any(v[:1].lower() == b"s" for t, v in a if t == b"EDID")
        for (tag, x), (_, y) in zip(a, b):
            if x == y or (tag in text and (tag != b"DATA" or gmst_str)) or tag == b"VMAD" and _bare(x) == _bare(y): continue
            if tag == b"CTDA" and len(x) == len(y) and {i for i, (p, q) in enumerate(zip(x, y)) if p != q} <= {1, 2, 3, 10, 11}: continue  # bytes the game does not read
            return f"{kind} {form:08X}: {tag.decode('latin-1')} is no text and was changed"
    return ""
def damage(mo2, base, copy):
    """What the copy changes besides texts, "" when nothing; kept until one of the two files changes."""
    from modops_translate import _parsed
    stats = [(str(p), (s := os.stat(p)).st_size, s.st_mtime_ns) for p in (base, copy)]
    try: return _parsed(mo2, f"{copy}|{base}|truecopy2", stats, lambda: _damage(base, copy))
    except (OSError, ValueError, struct.error, zlib.error) as exc: return f"unreadable: {exc}"
def _plugins(folder): return [p for p in sorted(folder.iterdir()) if p.is_file() and p.suffix.casefold() in EXTS] if folder.is_dir() else []
def _chains(mo2, high_first):
    out = collections.defaultdict(list)
    for name in high_first:
        if not name.startswith("ModOps - "):
            for p in _plugins(Path(mo2) / "mods" / name): out[p.name.casefold()].append((name, p))
    return out
def _base(chain): return next((p for name, p in chain[1:] if not TRANSLATION.search(name)), None) if TRANSLATION.search(chain[0][0]) else None
def _stale_scripts(mo2, high_first, plugins=()):
    """Translated copies of scripts that win although the script of the mod they translate does something else, such as SkyUI's of years ago."""
    from modops_translate import _archives, _BSAResource
    names, loose = [n for n in high_first if not n.startswith("ModOps - ")], {}
    for n in names:
        for p in (Path(mo2) / "mods" / n / "scripts").glob("*.pex"): loose.setdefault(p.name.casefold(), []).append((n, p))
    copies = {k: chain for k, chain in loose.items() if TRANSLATION.search(chain[0][0])}
    bases, rank = {k: [b] for k, chain in copies.items() if (b := _base(chain))}, {Path(p).stem.casefold(): i for i, p in enumerate(plugins)}
    packed = {k: [] for k in copies.keys() - bases.keys()}
    for n in names if packed else ():
        if TRANSLATION.search(n): continue
        for bsa in (Path(mo2) / "mods" / n).glob("*.bsa"):
            try: rows = _archives.bsa_inventory(bsa)
            except (OSError, ValueError, struct.error): continue
            for r in rows:
                folder, _, file = (rel := r["name"].replace("\\", "/").casefold()).rpartition("/")
                if folder == "scripts" and file in packed: packed[file].append((rank.get(bsa.stem.casefold(), -1), _BSAResource(bsa, rel, r)))
    for k, found in packed.items(): bases[k] = [r for i, r in found if i == max(i for i, _ in found)]  # the game takes the archive of the last plugin; any of them while the order is unknown
    for k, chain in sorted(copies.items()):
        try: codes = [c for b in bases[k] if (c := _code(b.read_bytes()))]
        except (OSError, ValueError, struct.error, zlib.error): continue
        if codes and _code(chain[0][1].read_bytes()) not in codes: yield chain[0][1], chain[0][0], "its code is not that of the script it translates"
def unsafe(mo2, high_first, plugins=()):
    """[(file, mod, what is wrong)]: translated copies of plugins and scripts that win although the game data of the mod below differ."""
    return [*((chain[0][1], chain[0][0], why) for _, chain in sorted(_chains(mo2, high_first).items()) if len(chain) > 1 and (base := _base(chain)) and (why := damage(mo2, base, chain[0][1]))),
            *_stale_scripts(mo2, high_first, plugins)]
def _load_order(ctx): return p.read_text(encoding="utf-8-sig", errors="replace").splitlines() if (p := Path(ctx.profile_dir) / "loadorder.txt").is_file() else []
def guard(ctx, high_first, off=(), *, snapshot=None):
    """Such copies leave the game. Of a plugin the texts are still read, out of a mod below all others; a script is only hidden, as a loose one beats every archive from any place. -> the list with that mod at the bottom."""
    folder, names = Path(ctx.mo2) / "mods" / SOURCES, [n for n in high_first if n != SOURCES]
    live, rows = [n for n in names if n not in off], []
    while found := unsafe(ctx.mo2, live, _load_order(ctx)):
        if snapshot: snapshot(ctx, mod_files=[p for p, _, _ in found])
        for p, name, why in found:
            if not (script := p.suffix.casefold() == ".pex") and not (kept := folder / p.name).exists():
                folder.mkdir(exist_ok=True)
                shutil.copy2(p, kept)
            p.replace(next(q for n in range(99) if not (q := p.with_name(p.name + ".mohidden" + f".{n}" * (n > 0))).exists()))
            rows.append({"plugin": p.name, "mod": name, "why": why})
            print(f"[cht] {p.name} from {name} no longer wins ({why})" + "; its texts are still used" * (not script))
    if rows: write_json(Path(ctx.profile_dir) / "modops-truecopy.json", {"schema": "modops.truecopy.v1", "moved": rows})
    if not folder.is_dir(): return names
    known = _chains(ctx.mo2, live)
    for p in [*_plugins(folder), *folder.glob("*.mohidden")]:  # without the mod itself the copy would be the plugin
        plain = p.name.removesuffix(".mohidden")
        if (wanted := plain if plain.casefold() in known else plain + ".mohidden") != p.name: p.replace(p.with_name(wanted))
    return [*names, SOURCES]
def patch_edges(mo2, names):
    """{mod: the mods it is made for}: its plugin needs theirs and both bring the same file. Scripts and menus stay out: many mods carry old copies of SkyUI's.
    Also {mod with whole faces: the mods with nothing but face tints}: a tint made for another head does not fit."""
    from modops_conflicts import read_tes4
    root, owner, needs = Path(mo2) / "mods", {}, {}
    for n in names:
        if n.startswith("ModOps - ") or TRANSLATION.search(n): continue
        for p in _plugins(root / n):
            owner.setdefault(p.name.casefold(), set()).add(n)
            try:
                with open(p, "rb") as f: needs.setdefault(n, set()).update(m.casefold() for m in read_tes4(f, p.stat().st_size)["masters"])
            except (OSError, ValueError, struct.error): continue
    trees, out = {}, {}
    _PATCH_TOPS = ("meshes", "textures", "sound", "materials", "pbrnifpatcher", "lightplacer", "baseobjectswapper",
                   "skse/plugins/xpmf", "skse/plugins/skypatcher")
    def files(n):
        if n not in trees:
            trees[n] = {str(Path(d, f).relative_to(root / n)).casefold(): os.path.getsize(Path(d, f))
                        for top in _PATCH_TOPS for d, _, fs in os.walk(root / n / top) for f in fs}
        return trees[n]
    for n, masters in needs.items():
        for other in set().union(*(owner.get(m, ()) for m in masters)) - {n}:
            if needs.get(other, set()) & {p for p, o in owner.items() if n in o}: continue  # they need each other
            if files(n).keys() & files(other).keys(): out.setdefault(n, []).append(other)
    xpmf = {n: {p.relative_to(root / n).as_posix().casefold() for p in (root / n / "skse/plugins/xpmf").rglob("*.json")} for n in names if not n.startswith("ModOps - ") and not TRANSLATION.search(n) and (root / n / "skse/plugins/xpmf").is_dir()}
    for fw in (n for n, js in xpmf.items() if js and not _plugins(root / n) and re.search(r"\bxpmf\b", n, re.I) and not re.search(r"\b(?:patch|addon|fix)\b", n, re.I)):
        for consumer in (o for o, js in xpmf.items() if o != fw and js & xpmf[fw]):
            if fw not in out.get(consumer, ()): out.setdefault(consumer, []).append(fw)
    def faces(n, kind, ext): return {p.relative_to(root / n / kind).with_suffix("").as_posix().casefold() for p in (root / n / kind).rglob("*" + ext)}
    geom, tint = "meshes/actors/character/facegendata/facegeom", "textures/actors/character/facegendata/facetint"
    tints = {n: faces(n, tint, ".dds") for n in names if not n.startswith("ModOps - ") and (root / n / tint).is_dir()}
    heads = {n: faces(n, geom, ".nif") for n in tints}
    for n, whole in ((n, t & heads[n]) for n, t in tints.items() if heads[n]):
        for other in (o for o in tints if o != n and not heads[o] and tints[o] & whole):
            if not needs.get(other, set()) & {p for p, o in owner.items() if n in o} and other not in out.get(n, ()): out.setdefault(n, []).append(other)
    return {n: sorted(v) for n, v in out.items()}
def with_patches_above(ctx, entries):
    """The entries, each patch after the mods it is made for."""
    names = [e["name"] for e in entries]
    key = [(n, os.stat(p).st_mtime_ns if (p := Path(ctx.mo2) / "mods" / n).is_dir() else 0) for n in names]
    if (known := getattr(ctx, "_patch_edges", None)) is None or known[0] != key: known = ctx._patch_edges = (key, patch_edges(ctx.mo2, names))
    return [{**e, "after": [*(e.get("after") or ()), *known[1][e["name"]]]} if e["name"] in known[1] else e for e in entries]
def problems(ctx):
    """What is wrong with the order MO2 has now: one line per file or pair."""
    from modops_vfs_engine import ordered_mods
    high = [*reversed(ordered_mods(ctx.profile_dir))]
    place = {n: i for i, n in enumerate(high)}
    return [*(f"{p.name}：{name} 的中文版蓋過原模組，但遊戲資料不同（{why}）" for p, name, why in unsafe(ctx.mo2, high, _load_order(ctx))),
            *(f"{patch} 應該蓋過 {base}" for patch, bases in patch_edges(ctx.mo2, high).items() for base in bases if place[patch] > place[base])]
def repair_lowest_priority(names):
    return sorted(names, key=lambda n: (n.casefold() == SOURCES.casefold(), n.casefold() == REPAIR_MOD.casefold()))
LABELS = read_json(Path(__file__).resolve().parents[1] / "config" / "mo2-labels.json")
KINDS = {k: (i, k) for i, t in enumerate(LABELS["themes"]) for k in t["kinds"]}
def theme(entry):
    """(number in LABELS["themes"], kind or ""); what the toolkit makes itself is one theme, except the repair mod that must lose to everything."""
    made = _UI_PINNED.match(entry["name"]) and entry["name"] not in (REPAIR_MOD, SOURCES) and not entry.get("modid")
    cat = "Generated" if made else entry_category(entry)
    return KINDS.get(entry.get("subtype") if cat not in ("Generated", "Translation") else None) or (next(i for i, t in enumerate(LABELS["themes"]) if cat in t["from"]), "")
def label(place, lang): return (row["kinds"][place[1]] if place[1] else row)[lang] if (row := LABELS["themes"][place[0]]) else ""
def _asset_keys(folder):  # every file, plus one key per texture set: PGPatcher takes the material of the highest mod that has any map of it
    keys, todo = set(), [(str(folder), "")]
    while todo:
        base, rel = todo.pop()
        with os.scandir(base) as found: rows = [(e, rel + e.name.casefold()) for e in found]
        todo += [(e.path, r + "/") for e, r in rows if e.is_dir(follow_symlinks=False)]
        keys.update(r for e, r in rows if not e.is_dir(follow_symlinks=False) and r != "meta.ini" and not r.startswith((".modops", "fomod/")))
    return keys | {"*" + _MAP.sub("", k.replace("textures/pbr/", "textures/")).removesuffix(".dds") for k in keys if k.startswith("textures/") and k.endswith(".dds")}
def _blocks(low, above, group):
    """`low` (lowest priority first) as [(group, [mods])], in as few blocks as a simple search finds; each mod stays below the mods in above[mod]."""
    inside, need = {n: i for i, n in enumerate(low)}, collections.Counter()
    for n in low: need.update(m for m in above[n] if m in inside)
    def fill(order):  # the mods of each block, or None when some find no place
        left, ready, blocks = need.copy(), collections.defaultdict(list), []
        for n in low:
            if not left[n]: ready[group[n]].append(n)
        for g in order:
            block, todo = [], ready.pop(g, [])
            while todo:
                block.append(n := todo.pop())
                for m in (m for m in above[n] if m in inside):
                    left[m] -= 1
                    if not left[m]: (todo if group[m] == g else ready[group[m]]).append(m)
            blocks.append(block)
        return blocks if sum(map(len, blocks)) == len(low) else None
    order, groups = [], sorted({group[n] for n in low})
    while (blocks := fill(order)) is None:
        if len(order) > max(1, len(low)) * max(1, len(groups)): raise ValueError("cycle in group_mods constraints")
        order += groups
    kept = dict(enumerate(order))
    for i in sorted(kept, reverse=True):  # never by size: one more mod would then move the others
        if fill([g for k, g in kept.items() if k != i]) is not None: del kept[i]
    return [(g, sorted(b, key=inside.__getitem__)) for g, b in zip(kept.values(), fill(kept.values()))]
def group_mods(mods_dir, high_first, off, places, rules=()):
    """[((theme, kind), [mods])] in MO2's lowest-priority-first direction: overwrite chains always win over category grouping."""
    low, on = list(reversed(high_first)), [n for n in high_first if n not in off]
    at, prev, above, rows = {n: i for i, n in enumerate(low)}, {}, {n: set() for n in low}, []
    with ThreadPoolExecutor(8) as pool:
        for name, keys in zip(on, pool.map(lambda n: _asset_keys(Path(mods_dir) / n), on)):
            for key in keys:
                if (over := prev.get(key)) is not None: above[name].add(over)
                prev[key] = name
    made = len(LABELS["themes"]) - 1
    for g in (n for n in on if places[n][0] == made and _UI_PINNED.match(n)):
        is_grass = g.casefold() == "grass cache"
        for n in on:
            if at[n] < at[g]: above[n].add(g)
            elif at[g] < at[n] and (is_grass or places[n][0] == made): above[g].add(n)
    for bottom in (n for n in on if n.casefold() in (SOURCES.casefold(), REPAIR_MOD.casefold())):
        above[bottom].update(m for m in on if at[bottom] < at[m])
    pbr_spec = {n for n in on if not _pbr_kind(n, _PBR_BASE) and not _pbr_kind(n, _PBR_AIO) and (_has_pbr_name(n) or (Path(mods_dir) / n / "PBRNifPatcher").is_dir())}
    aio_set = {n for n in on if _pbr_kind(n, _PBR_AIO) and not _pbr_kind(n, _PBR_BASE)}
    smim_set = {n for n in on if _pbr_kind(n, _PBR_BASE) and not _pbr_kind(n, _PBR_VAN)}
    for base in (n for n in on if _pbr_kind(n, _PBR_BASE)): above[base].update(m for m in pbr_spec | aio_set if at[base] < at[m])
    for van in (n for n in on if _pbr_kind(n, _PBR_VAN)): above[van].update(m for m in smim_set if at[van] < at[m])
    for aio in aio_set: above[aio].update(m for m in pbr_spec if at[aio] < at[m])
    by_cf = {n.casefold(): n for n in on}
    for a, b in (sorted((by_cf[p[0].casefold()], by_cf[p[1].casefold()]), key=at.__getitem__) for p in rules if isinstance(p[0], str) and isinstance(p[1], str) and p[0].casefold() != p[1].casefold() and {p[0].casefold(), p[1].casefold()} <= by_cf.keys()): above[a].add(b)
    order = {n: [*LABELS["themes"][t]["kinds"]].index(k) if k else -1 for n, (t, k) in places.items()}
    for t, block in _blocks(low, above, {n: p[0] for n, p in places.items()}):
        rows.append(((t, ""), []))
        for _, names in _blocks(block, above, order):
            if (kind := places[names[0]][1]) in ("", rows[-1][0][1]) or len(names) < LABELS["min_again" if any(r[0] == (t, kind) for r in rows) else "min_kind"]: rows[-1][1].extend(names)
            else: rows.append(((t, kind), names))
    return rows
def write_purposes(ctx, ask=None, batch=40):
    """A Chinese sentence and a kind for mods that joined the list without them, `batch` a run. Returns how many got one."""
    import modops, modops_models
    if getattr(ctx, "lang", "zh") == "en": return 0
    catalogue = modops.load_json(ctx.catalogue)
    todo = dict(enumerate([e for e in catalogue["entries"] if e.get("enabled", True) and e.get("why") and not e.get("purpose_zh")][:batch]))
    rows = [{"i": i, **{k: e[k] for k in ("name", "category", "why", "patch_for") if e.get(k)}} for i, e in todo.items()]
    reply = (ask or modops_models.run)("translate", "\n".join(LABELS["prompt"]) + "\n" + json.dumps(rows, ensure_ascii=False), timeout=300, profile_dir=ctx.profile_dir) if rows else {}
    count = 0
    for a in (reply.get("answer") or {}).get("items") or ():
        if (e := todo.get(a.get("i"))) is None or not 4 <= len(text := str(a.get("zh"))) <= 30 or not re.search("[\u4e00-\u9fff]", text) or re.search(LABELS["refuse"], text): continue
        e.update(purpose_zh=text, **{"subtype": a["c"]} if a.get("c") in KINDS else {})
        count += 1
    if count: modops.write_catalogue(ctx.catalogue, catalogue)
    return count
def _put_ini(path, *pairs):  # keeps every other byte: a name in an unknown encoding, the line ends
    from modops_bootstrap import set_ini
    old = path.read_bytes().decode("utf-8-sig", "surrogateescape") if path.is_file() else ""
    text = functools.reduce(lambda t, pair: set_ini(t, *pair), pairs, old)
    if (text := text if "\r\n" in old else text.replace("\r\n", "\n")) != old: path.write_bytes(text.encode("utf-8", "surrogateescape"))
def _ini_text(raw, key):
    text = m[1] if (m := re.search(rf'(?m)^{key}="?(.*?)"?\r?$', raw)) else ""
    return re.sub(r"\\(?:x([0-9a-f]{1,4})|(.))", lambda m: chr(int(m[1], 16)) if m[1] else m[2], text)
def label_mods(mo2, lang, entries):
    """MO2's own language, its category list, and category and comment of each mod. A comment the owner wrote stays."""
    mo2, first, path = Path(mo2), LABELS["first_id"], Path(mo2) / "modops" / "mo2-labels.json"
    was, now, ours = read_json_or(path, {}) or {}, {}, {}
    ids = {(i, k): (first + i) * 100 ** bool(k) + j for i, t in enumerate(LABELS["themes"]) for j, k in enumerate(("", *t["kinds"]))}
    for (i, k), n in ids.items(): ours[str(n)] = f"{n}|{re.sub(r'^(?:[一二三四五六七八九十之]+[、　]|[0-9.]+ )', '', label((i, k), lang))}|{first + i if k else 0}"
    cats = mo2 / "categories.dat"
    others = [r for r in _read_low(cats, str).splitlines() if "|" in r and r.split("|")[0] not in ours]
    if _read_low(cats, str) != (rows := "".join(r + "\n" for r in (*others, *ours.values()))): cats.write_text(rows, encoding="utf-8", newline="\n")
    if not (nexus := mo2 / "nexuscatmap.dat").exists(): nexus.touch()  # without it MO2 adds its own English categories
    if (main := mo2 / "ModOrganizer.ini").is_file(): _put_ini(main, ("Settings", "language", {"zh": "zh_TW", "en": "en_US"}[lang]))
    for e in entries:
        made = next((n[1:] for n in LABELS["notes"] if not e.get("modid") and re.search(n[0], e["name"], re.I)), None)
        texts = dict(zip(("zh", "en"), made or (e.get("purpose_zh") or "", e.get("why") or "")))
        ini, place = mo2 / "mods" / e["name"] / "meta.ini", theme(e)
        stamp, number, text = lambda: ini.stat().st_mtime_ns if ini.is_file() else 0, ",".join(str(ids[p]) for p in dict.fromkeys((place, (place[0], "")))), " ".join(texts[lang].split())
        row = was.get(e["name"])
        if row != [stamp(), number, text]:
            raw = _read_low(ini, str)
            said, mine = _ini_text(raw, "comments"), [c for c in _ini_text(raw, "category").split(",") if any(r.split("|")[0] == c for r in others)]
            pairs = [("General", "category", '"' + ",".join([number, *mine]) + ',"')]
            if said in ("", *texts.values(), row[2] if row else "") or re.search(LABELS["replace"], said): pairs.append(("General", "comments", json.dumps(text, ensure_ascii=False)))
            _put_ini(ini, *pairs)
            row = [stamp(), number, text]
        now[e["name"]] = row
    if now != was: write_json(path, now)

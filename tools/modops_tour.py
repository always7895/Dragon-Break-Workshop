import mmap, re, struct, time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import modops_combat_qa as cq, modops_rules as rules, modops_vfs_engine as v, modops_vision as vision, modops_visits as visits, modops_worldqa as wq
from modops_shared import (
    _unverified, active_plugins_list, ap, cf, cfin, enabled_mods, fsz, g0, g2, ga, geq, gin, gmap, gne, gnum, gseq,
    gt, gt1, gv, is_text, isd, isf, lge, lgt, llt, load_consts, mk, mp, ncf, nfm, ng, nsw, nx, pf, profile_text,
    push, read_json, read_json_dict, read_json_or, sha256_bytes, sha256_json, sk, sub2, text_of, uniq, unlink_ok,
    upd_k, veq, vget, vgt, vin, vit, vlt, vne, vnin, write_json,
)
from struct import error as _serr, unpack_from as _upf
load_consts(globals(), "tour_c")
CFG = read_json(rules.ROOT / 'config/tour.json')
RECEIPT = "modops-tour.json"
LIMITS, DEFECTS = gv(CFG, 'limits defects')
KINDS = _QT100
OPEN, TRIES = _QN101  # rows that still need a visit or a verdict
def _low(fid): return fid & (0xFFF if fid >> 24 == 0xFE else 0xFFFFFF)
def _key(cell):
    a, b = cell.rsplit(":", 1)
    return a.casefold(), int(b, 16)
def load(ctx): return {"schema": "modops.tour.v1", "stops": {}, "tried": {}, "redo": [], **read_json_or(pf(ctx, RECEIPT), {})}
def _model(name): return ("" if (low := name.casefold().replace("\\", "/")).startswith("meshes/") else "meshes/") + low
def _save(ctx, receipt): write_json(pf(ctx, RECEIPT), receipt)
def cells(path):
    with v._plugin(path) as (f, size, head), mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as data:
        inside, names, rows, world, pos = 0, [m.casefold() for m in head["masters"]] + [ncf(Path(path))], [], None, head["start"]
        while pos + 24 <= size:
            tag, count, label, group = _upf("<4sI4si", data, pos)
            if tag != b"GRUP":
                if tag == b"WRLD" or tag == b"CELL" and inside != 1:  # directly under its world: the persistent cell, which is no place
                    fid = _upf("<I", data, pos + 12)[0]
                    key = names[min(fid >> 24, len(names) - 1)], fid & 0xFFFFFF
                    if tag == b"WRLD": world = key
                    rows.append((*key, world, -pos if tag == b"WRLD" else pos, pos + 24 + count))
                pos += 24 + count
            elif count < 24: raise v.PluginError(f"bad GRUP size at offset {pos}")
            elif group == 0 and label not in (b"CELL", b"WRLD"): pos += count
            elif group == 6:  # the references of the cell just read
                if inside != 1: rows[-1] = (*rows[-1][:4], pos + count)
                pos += count
            else: world, inside, pos = None if group == 0 else world, group, pos + 24
        return rows
class Install:
    def __init__(self, ctx):
        self.files, self.plugins, self.archives, self.index, self.packed, self.sums = {}, {}, [], {}, None, {}
        for owner, rows in rules.scan(ctx):
            for name, path, size, mtime, *_ in rows:
                if name.startswith(_QT102): self.files[name] = owner, f"{owner}|{size}:{mtime}", path, None
                elif "/" not in name and name.endswith(v.PLUGIN_EXTS): self.plugins[name] = owner, path
                elif "/" not in name and name.endswith(".bsa"): ap(self.archives, owner, path, size, mtime)
        borders = (gseq(gmap(read_json_or(pf(ctx, "modops-conflict-patch.json"), {}), "world"), "navmesh"))
        self.borders = {tuple(at) for row in borders for at in row["cells"]}  # shortcut: X6 names no world, so Skyrim's own is taken
        implicit = __import__("modops").implicit_game_plugins(ctx)
        for name in dict.fromkeys(n.casefold() for n in (*implicit, *active_plugins_list(ctx.profile_dir)) if cfin(n, self.plugins)):
            try: found = cells(sub2(self.plugins, name, 1))
            except (OSError, ValueError, IndexError, _serr): continue  # the plugin gates report it
            for row in found: push(self.index, row[:2], (name, *row[2:]))
    def file(self, name):
        if name in self.files: return self.files[name]
        if self.packed is None:  # only read when a loose file does not answer. shortcut: archives count in mod order, as MO2 shows them
            self.packed = {}
            for owner, path, size, mtime in self.archives:
                try: rows = v.bsa_inventory(path)
                except (OSError, ValueError, _serr): continue
                self.packed.update((k, (owner, f"{owner}|{size}:{mtime}", path, r)) for r in rows if (k := r["name"].casefold()).startswith(_QT102))
        return self.packed.get(name)
    def textures(self, model):
        if not (hit := self.file(model)): return []
        try:
            with open(hit[2], "rb") as f: raw = v.bsa_member_data(f, hit[3], fsz(Path(hit[2]))) if hit[3] else f.read()
            return [(t["path"], veq(t, "slot", 0)) for t in v.texture_slots(raw)]
        except (OSError, ValueError): return []
    def records(self, key):
        for name, _world, pos, end in gt(self.index, key):
            if (name, pos) not in self.sums:
                with open(sub2(self.plugins, name, 1), "rb") as f: self.sums[name, pos] = (f.seek(abs(pos)), sha256_bytes(f.read(end - abs(pos))))[1]
            yield name, self.sums[name, pos]
    def edid(self, name, pos):
        with open(sub2(self.plugins, name, 1), "rb") as f:
            size, flags = struct.unpack("<II", (f.seek(pos + 4), f.read(8))[1])
            got = dict(v.iter_subrecords(v._record_body(f, pos, pos + 24 + size, flags) or b"", wanted={b"EDID", b"XCLC"}))
        return got.get(b"EDID", b"").rstrip(b"\0").decode("latin-1"), _upf("<ii", got[b"XCLC"]) if b"XCLC" in got else None
    def owner(self, plugin): return None if (o := self.plugins.get(cf(plugin), (None,))[0]) == "<game>" else o
    def added(self):
        best = {}
        home = _QT103
        for (plugin, fid), rows in self.index.items() if self.borders else ():
            if plugin == home[0] and veq(rows[0], 1, home) and vgt(rows[0], 2, 0) and (at := self.edid(plugin, sub2(rows, 0, 2))[1]) in self.borders:
                _c0 = at[0]
                _c1 = at[1]
                yield mk('id zh en cell go out', f"border {_c0} {_c1}", f"路網接縫 {_c0}, {_c1}", f"Road edge {_c0}, {_c1}", f"{plugin}:{fid:06X}",
                        f"cow tamriel {_c0} {_c1}", True)
        for (plugin, fid), rows in self.index.items():
            if not self.owner(plugin) or plugin in {n.casefold() for n in v.BASE_PLUGINS}: continue
            for name, world, pos, end in rows:
                if name == plugin and pos > 0 and (world is None or veq(world, 0, plugin)): best[plugin, world] = max(best.get((plugin, world), (0,)),
                        (end - pos, fid, pos))
        for (plugin, world), (size, fid, pos) in sk(best.items(), lambda b: -sub2(b, 1, 0)):
            edid, at = self.edid(plugin, pos)
            if world: edid = next((self.edid(plugin, -p)[0] for n, _, p, _ in gt(self.index, world) if n == plugin and p < 0), "")
            if world and not at or not world and size < LIMITS["min_interior_bytes"] or nfm(_QR104, edid): continue
            yield mk('id zh en cell go out sky',
                f"{plugin}:{fid:06x}", f"{self.owner(plugin)}：{edid}", f"{self.owner(plugin)}: {edid}", f"{plugin}:{fid:06X}",
                f"cow {edid} {at[0]} {at[1]}" if world else f"coc {edid}", bool(world), False,
            )
def fingerprint(stop, row,
        install): return sha256_json([2, {k: stop.get(k) for k in ("go", "do")}, [[n, (install.file(n) or (0, "missing"))[1]] for n in gt(row,
                "files")], list(install.records(_key(stop["cell"])))])
def plan(receipt, install):
    kinds = [[*CFG["places"], *install.added()], CFG["states"], CFG["menus"]]
    every = [dict(s, kind=k) for k, stops in zip(KINDS, kinds) for s in stops if cfin(s["cell"].rsplit(":", 1)[0], install.plugins)]
    receipt["stops"] = {s["id"]: sub2(receipt, "stops", s["id"]) for s in every if vin(s, "id", receipt["stops"])}
    def fresh(s): return (r := vget(receipt, "stops", s["id"])) and vnin(r, "status", OPEN) and veq(r, "print", fingerprint(s, r, install))
    todo = [s for s in every if not fresh(s)]
    fixed = sum(vne(s, "kind", "place") for s in todo)
    places = [s for s in todo if veq(s, "kind", "place")][:max(0, LIMITS["stops"] - fixed)]
    receipt["left"], names = len(todo) - fixed - len(places), list(CFG["weathers"])
    turn = receipt["runs"] = g0(receipt, "runs") + 1
    for i, s in enumerate(places + (rest := [s for s in todo if vne(s, "kind", "place")])):
        spin = veq(s, "kind", "place")
        s["weather"] = names[(i + turn) % len(names)] if spin and s.get("out") and gt1(s, "sky") else None
        s.setdefault("hour", sub2(CFG, "hours", (i + turn) % 4) if spin else 12)
    return places + rest
def run_stage(tour, *, native, sender, view, wait, sample, alive, crash_probe, stability, clock=time.monotonic, vram=cq.gpu_vram_used_mib, mark=lambda _event: None, **_):
    start, first_tick, laps, rows = clock(), stability._last_input_tick(), tour.setdefault("laps", []), tour["rows"]
    def owner_is_back(): return stability._last_input_tick() not in (first_tick, ga(sender, "_last_injected_tick"))
    def ask(command):  # a refused command proves nothing that follows it
        if (reply := native.request(command)).get("ok") is not True: raise RuntimeError("REFUSED " + command)
        return reply
    def do(line):
        verb, _, rest = line.partition(" ")
        if verb == "wait": return wait(float(rest))
        sender.key(rest) if verb == "key" else ask(verb[1:] if veq(verb, 0, "!") else "tour " + line)
        return wait(0.3)
    def here():  # ids without the load-order part, so a stop needs no load order
        got = sample()
        return dict(got,
                cell=dict(got["cell"], formId=f"{_low(int(sub2(got, 'cell', 'formId'), 16)):08X}", worldspaceFormId="00000000")) if got.get("cell") else got
    def go(stop):
        spec = mk('command editor_id form_id kind worldspace_form_id exact',
            stop["go"], stop["id"], _low(_key(stop["cell"])[1]), "exterior" if stop.get("out") else "interior", 0, True,
        )
        def send(_before): return ask("tour " + stop["go"]) and {"status": "SENT"}
        return visits.run_visit(spec, send=send, sample=here, tick=wait, alive=alive, crash_probe=crash_probe, clock=clock, sleep_s=0.5, arrival_timeout=60.0, stable_s=2.0)
    def look(stop, shoot):
        kind = stop["kind"]
        label = "tour-" + _QR107.sub("_", stop["id"])
        frames = []
        seen = []
        ask("camera_first" if kind == "place" else "camera_third")
        sky = f"fw {sub2(CFG, 'weathers', stop['weather'])}" if stop.get("weather") else "releaseweatheroverride"
        if any(do(line) for line in (sky, f"set gamehour to {stop['hour']}", "!perf_reset", "!perf_start", *(gt(stop, "do") if shoot else ()),
            "wait 2")): return
        for n in range(1 if not shoot else 2 if kind == "menu" else 3):
            if n and kind != "menu": ask("camera_first" if kind == "state" and n == 2 else f"tour player.setangle z {n * 120}")
            if n and wait(0.7): return
            if shoot: frames.append(view(f"{label}-{n}"))
            if shoot and not n and kind == "place": again = view(label + "-same")  # the same view twice: surfaces that flicker differ
            seen.append(ask("survey"))
        perf = cq.native_perf(ask("perf_stop")) or {}
        last = seen[-1]
        surveys = [gmap(r, "survey") for r in seen]
        s = surveys[-1]
        if kind == "menu": ask("menus_close")
        if veq(stop, "id", "m-race"): native.request("equipment_restore")  # undo race-menu edits before endurance laps & final restore
        images = [f["image"] for f in frames if f.get("image")]
        want = gmap(stop, "want")
        reached = want in (gseq(last, "open_menus")) if is_text(want) else all(geq({**last, **s}, k, x) for k, x in want.items())
        why = "STATE_NOT_REACHED" if not reached else "NO_FRAME" if any(ng(f, "path") for f in frames) else ""
        facts = {k: s.get(k) for k in _QT108}
        tour.setdefault("settings", s.get("settings"))
        upd_k(facts, 'fps p1 vram_mb purple luma flicker', perf.get("median_fps"), perf.get("p1_low_fps"), vram(),
                max((g0(i, "purple_share") for i in images), default=0), max((i["mean_luma"] for i in images),
                        default=None), wq.grid_luminance_difference(images[0],
                                again["image"]) if shoot and kind == "place" and images and again.get("image") else None)
        return mk('status why facts frames objects suspects',
            "UNREACHED" if why else "SEEN", why, facts, [f["path"] for f in frames if f.get("path")],
            sorted({tuple(r) for x in surveys for r in gseq(x, "seen")}), [r for x in surveys for r in gseq(x, "suspects")][:8],
        )
    def visit(stop, shoot=True):
        try:
            ask("menus_close")  # of a stop that broke off
            arrived, stopped = go(stop)
            if stopped or vin(arrived, "reason", _QT109): return
            return {"status": "UNREACHED",
                "why": arrived["reason"]} if vne(arrived, "status", "PASS") and vne(arrived, "reason", "ALREADY_AT_TARGET") else (row := look(stop,
                shoot)) and dict(row, arrival_s=arrived["arrival_s"])
        except Exception as exc:  # a refused key or a lost reply spoils one stop, never the tour
            return None if crash_probe() or not alive() else {"status": "UNREACHED", "why": f"{type(exc).__name__}:{exc}"[:100]}
    def end(why):
        upd_k(tour, 'why at seconds', why, None, round(clock() - start, 1))
        mark("tour_end")
    mark("tour_start")
    for stop in tour["stops"]:
        if owner_is_back() or clock() - start > LIMITS["visit_seconds"]: return end("OWNER_BACK" if owner_is_back() else "TIME")
        tour["at"] = stop["id"]
        tour["save"](stop, {"status": "AGAIN", "why": "INTERRUPTED"})  # written first: a dead PC still names the stop
        if (row := visit(stop)) is None: return True
        tour["save"](stop, row)
        tour["done"] += 1
    places = [p for p in tour["stops"] if veq(p, "kind", "place") and veq(rows[p["id"]], "status", "SEEN")]
    if callable(kick := tour.get("start_judge")): kick()  # overlap VLM judging with screenshot-free endurance laps
    while lge(places, LIMITS["stops"] // 3) and (clock() - start < LIMITS["full_seconds"] or llt(laps, 2)):
        laps.append(lap := {})
        for stop in places:
            if owner_is_back(): return end("OWNER_BACK")
            tour["at"] = stop["id"]
            if (row := visit(dict(stop, weather=None, hour=12), shoot=False)) is None: return True
            lap[stop["id"]] = gmap(row, "facts")
    end("DONE")
def endurance(laps):
    if llt(laps, 2): return _unverified("TOUR_TOO_SHORT")
    def growth(field, ratio=False):
        pairs = [(sub2(a, k, field), sub2(laps[-1], k, field)) for a in laps[-2:-1] for k in a if k in laps[-1] and vget(a, k, field) and vget(laps[-1],
                k, field)]
        return round(sorted(b / a if ratio else b - a for a, b in pairs)[len(pairs) // 2], 3) if pairs else None
    out = mk('memory_mb vram_mb fps_ratio stacks laps',
        growth("memory_mb"), growth("vram_mb"), growth("fps", True), max((gnum(f, "stacks") for f in list(laps[-1].values())[-3:]), default=0),
        len(laps),
    )
    bad = [n for n, hit in (("memory", (out["memory_mb"] or 0) > LIMITS["memory_mb_per_lap"]), ("vram", (out["vram_mb"] or 0) > LIMITS["vram_mb_per_lap"]),
        ("slower", bool(out["fps_ratio"]) and 1 / out["fps_ratio"] > LIMITS["frame_time_growth"]), ("scripts", vgt(out, "stacks", LIMITS["stacks"]))) if hit]
    return {**out, **(_unverified("TOUR_FACTS_MISSING") if None in out.values() and not bad else {"status": "FAIL" if bad else "PASS", "bad": bad})}
def judge(row, stop, look, lang="zh"):
    choices = {"clean": "No clear defect",
            **{k: (d.get(f"see_{lang}") or d["see"]) for k, d in DEFECTS.items() if "see" in d and gin(d, "of", (None, stop["kind"], stop.get("id")))}}
    tpl = stop.get("ask") or vget(CFG, "questions", f"{stop['kind']}_{lang}") or sub2(CFG, "questions", stop["kind"])
    question = tpl.format(stop.get(lang) or stop["zh"], sex="woman" if vget(row, "facts", "female") else "man") + sub2(CFG, "questions", "words")
    if not (asked := [look(p, question, choices, "clean") for p in row["frames"]]): return dict(row, status="UNREACHED", why="NO_FRAME")
    if any(str(a.get("reason")).startswith("VISION_NO_VERIFIED_BACKEND") for a in asked): return dict(row,
            status="SEEN" if (n := g0(row, "unjudged") + 1) < 3 else "DOUBT", why="NO_JUDGE", unjudged=n)
    facts = row["facts"]
    votes = Counter(g2(a, "answer", "choice") for a in asked if geq(a, "status", "FAIL"))
    crushed = (geq(stop, "kind", "place") and ng(stop, "out")
               and any(__import__("modops_uiqa").interior_shadow_crush(p) for p in row["frames"]))
    hints = {
        "missing_or_purple": vgt(facts, "purple", LIMITS["purple_share"]) or row.get("untextured"),
        "floating_or_buried": facts["floating"],
        "bad_light": (facts["luma"] is not None and vlt(facts, "luma", visits.PITCH_BLACK_LUMA)) or crushed,
    }
    sure = uniq([c for c, n in votes.items() if n >= 2 or hints.get(c)]
        + [c for c, hit in (("missing_file", row.get("missing")), ("slow", facts["fps"] and vlt(facts, "fps", LIMITS["min_fps"])), ("bad_light",
                crushed)) if hit])
    text = uniq((t for a in asked for t in gseq(gmap(a, "answer"), "english_text")))
    flicker = ["flicker"] * ((facts["flicker"] or 0) > LIMITS["flicker_luma"])  # lightning does it too, so never more than a doubt
    unsure = sorted({*flicker, *(g2(a, "answer", "choice") or "?" for a in asked if gne(a, "status", "PASS"))} - set(sure))
    return {**row, "status": "DEFECT" if sure else "DOUBT" if unsure else "CLEAN", "why": "", "defects": sure, "doubts": unsure, "text": text}
def attribute(row, defect, install, stop=None):
    if "{}" not in sub2(DEFECTS, defect, "fix"): return []  # what stands nearby says nothing about words, layout or movement
    internal = _QT110
    if defect == "missing_file": votes = [install.owner(by) for _, by in row["missing"]]
    elif defect in _QT111:
        cell_owner = install.owner(sub2(row, "facts", "cell_winner"))
        if stop and ":" in text_of(stop.get("cell")) and (not cell_owner or cell_owner.startswith(internal)):
            cell_owner = nx((o for row in reversed(gt(install.index, _key(stop["cell"]))) if (o := install.owner(row[0] if isinstance(row,
                    tuple) else row)) and nsw(o, internal)))
        votes = [m for m in ([install.owner(r[1]) for why, r in row["suspects"] if why == "floating" and veq(defect, 0, "f")] + [cell_owner])
                 if m and nsw(m, internal)]
    else: votes = [(install.file(n) or (None,))[0] for n in row["files"]]
    return [m for m, _ in Counter(m for m in votes if m and m != "<game>").most_common(3)]
def _homes(ctx, tool):
    at = sub2(rules.RULES, tool, "receipt")
    if "mod" not in at and veq(at, "file", rules.MARKS):
        p = pf(ctx, at["file"])
        return [(p, read_json_dict(p), at["field"])] if isf(p) or isd(ctx.profile_dir) else []
    roots = [mp(ctx, m) for m in enabled_mods(ctx.profile_dir) if rules._owned(m, [at["mod"]])] if "mod" in at else [Path(ctx.profile_dir)]
    return [(r / at["file"], data, at["field"]) for r in roots if (data := read_json_or(r / at["file"], {}))]
def stale(ctx, tool):
    for path, data, field in (homes := _homes(ctx, tool)): write_json(path, {**data, field: None})
    return bool(homes)
def repairs_pending(ctx): return [t for t in gt(load(ctx), "redo") if any(ng(data, field) for _, data, field in _homes(ctx, t))]
def _prep_row(row, install):
    if "objects" not in row: return row
    models = {_model(o[3]): o[2] for o in row.pop("objects") if o[3]}
    skins = {t: main for m in models for t, main in install.textures(m)}
    lost = [[m, r[2]] for why, r in row["suspects"] if why == "unloaded" and r[3] and install.owner(r[2]) and not install.file(m := _model(r[3]))]
    upd_k(row, 'files missing untextured', sorted({*models, *skins}), lost, [t for t, main in skins.items() if main and not install.file(t)][:8])
    return row
def finish(ctx, receipt, stops, install, look, *, pre=None):
    todo = [(s, _prep_row(sub2(receipt, "stops", s["id"]), install)) for s in stops if g2(receipt["stops"], s["id"], "status") == "SEEN"]
    with ThreadPoolExecutor(5) as pool:
        futs = [pre[s["id"]] if pre and vin(s, "id", pre) else pool.submit(judge, r, s, look, _lang(ctx)) for s, r in todo]
        for (stop, _), fut in zip(todo, futs):  # kept one by one: verdicts cost time
            row = fut.result()
            tools = {t for d in gt(row, "defects") if (t := sub2(DEFECTS, d, "tool")) and vnin(stop, "id", gt(receipt["tried"], t))}
            if again := [t for t in sorted(tools) if t in receipt["redo"] or stale(ctx, t)]: row["status"] = "REPAIRING"
            for t in again: receipt["redo"], receipt["tried"][t] = sorted({*receipt["redo"], t}), [*gt(receipt["tried"], t), stop["id"]]
            row.update(print=fingerprint(stop, row, install), mods={d: attribute(row, d, install, stop) for d in gt(row, "defects")})
            if veq(row, "status", "CLEAN"):
                for p in row.pop("frames"): unlink_ok(Path(p))
                row.pop("crashes", None)
                receipt["tried"] = {t: [i for i in ids if i != stop["id"]] for t, ids in vit(receipt, "tried")}
            receipt["stops"][stop["id"]] = row
            _save(ctx, receipt)
def unjudged(receipt): return sum(geq(r, "why", "NO_JUDGE") for r in receipt["stops"].values())
def state(ctx):
    n = unjudged(receipt := load(ctx))
    seen = sum(r.get("status") not in _QT112 for r in receipt["stops"].values())
    return ("tour_not_viewed", n) if n else ("tour_done" if receipt.get("state_hash") else "tour_none", seen)
def settings(ctx, got):
    text = "\n".join(profile_text(p) for n in _QT113 if isf(p := pf(ctx, n)))
    want = lambda name, fixed: fixed if fixed is not None else nx((float(x) for x in re.findall(rf"(?mi)^{name.split(':')[0]}\s*=\s*([\d.]+)", text)[-1:]))
    return [[name, want(name, fixed), (got or {}).get(name)] for name, fixed in vit(CFG, "settings")]
def _lang(ctx): return "en" if getattr(ctx, "lang", "zh") == "en" else "zh"
def _where(sid, row, lang): return row.get(lang) or row.get("zh", sid)
def report(receipt, lang="zh"):
    say = sub2(CFG, "words", lang)
    rows = receipt["stops"]
    count = Counter(r["status"] for r in receipt["stops"].values())
    unseen = count["UNREACHED"] + count["AGAIN"]
    out = [say["head"].format(len(rows) - unseen, count["CLEAN"], count["DEFECT"] + count["REPAIRING"] + count["CRASH"], count["DOUBT"], unseen,
            g0(receipt, "left"))]
    if n := unjudged(receipt): out.append(say["not_viewed"].format(n))
    out += [say["setting"].format(name, want, got) for name, want, got in gseq(receipt, "settings") if want not in (None, got)]
    for sid, row in rows.items():
        words = say["quote"].format(say["join"].join(row["text"][:3])) if row.get("text") else ""
        where = _where(sid, row, lang)
        if "error_notice" in (gseq(row, "doubts")): out.append(say["notice"].format(where, words))
        for name in gseq(row, "defects"):
            mods = say["join"].join(gseq(gmap(row, "mods"), name)) or say["who"]
            d = DEFECTS[name]
            out.append(say["defect"].format(where, d[lang], words if name in _QT114 else "") + (say["once"] if veq(row, "status", "AGAIN")
                else say["redo"].format(sub2(rules.RULES, d["tool"], "label")) if veq(row, "status",
                        "REPAIRING") and d["tool"] else say["advice"].format(d["fix_en" if lang == "en" else "fix"].format(mods))))
    end = gmap(receipt, "endurance")
    return out + ([say["long"].format(say["join"].join(say[b] for b in end["bad"]) or say["steady"])] if gin(end, "status", _QT115) else [])
def blockers(ctx):
    lang = _lang(ctx)
    return [sub2(CFG["words"], lang, "blocker").format(_where(i, r, lang), sub2(DEFECTS, d, lang)) for i, r in vit(load(ctx), "stops") if vin(r,
        "status", ("DEFECT",
        "REPAIRING", "CRASH")) for d in gseq(r, "defects") if vget(DEFECTS, d, "serious")]
def wanted(ctx):
    import modops_ready
    if (receipt := load(ctx)) and repairs_pending(ctx): return False  # the repair comes first, then the second look
    due = gne(receipt, "state_hash", modops_ready.state_hash(ctx)) or receipt.get("left") or any(vin(r, "status", OPEN) for r in receipt["stops"].values())
    return bool(due and not {*modops_ready.gate(ctx, deep=False)["blockers"]} - {"WORLD_TOUR"})  # its own finding must not stop the second look
def run(ctx, *, probe=None, look=None, install=None):
    import functools, modops, modops_models, modops_ready
    receipt, install = load(ctx), install or Install(ctx)
    receipt["redo"] = repairs_pending(ctx)
    look = look or functools.partial(vision.judge, profile_dir=ctx.profile_dir, listing=modops_models.detect(profile_dir=ctx.profile_dir))
    stops = plan(receipt, install)
    waiting = [s for s in stops if geq(r := gmap(receipt["stops"],
        s["id"]), "status", "SEEN") and r.get("frames") and all(isf(p) for p in r["frames"])]
    finish(ctx, receipt, waiting, install, look)  # frames of a tour that ended before its verdicts
    stops = [s for s in stops if s not in waiting]
    if stops:
        def save(stop, row):
            old = gmap(receipt["stops"], stop["id"])
            tries = g0(old, "tries") + (veq(row, "status", "UNREACHED"))
            if veq(row, "status", "UNREACHED") and tries < TRIES: row = dict(row, status="AGAIN")
            row = {**row, "zh": stop["zh"], "en": stop.get("en"), "tries": tries, "crashes": g0(old, "crashes"), "at": time.strftime("%Y-%m-%d %H:%M")}
            receipt["stops"][stop["id"]] = {**row, "print": fingerprint(stop, row, install)}
            _save(ctx, receipt)
        bg_pool = None
        bg_futs = {}
        def start_judge():
            nonlocal bg_pool
            if bg_pool is not None: return
            bg_pool = ThreadPoolExecutor(5)
            for s in stops:
                if geq(r := gmap(receipt["stops"], s["id"]), "status", "SEEN") and r.get("frames"): bg_futs[s["id"]] = bg_pool.submit(judge,
                    dict(_prep_row(r, install)), s, look, _lang(ctx))
        tour = mk('stops save rows session_s done start_judge', stops, save, receipt["stops"], LIMITS["session_seconds"], 0, start_judge)
        modops.game_save_backup(ctx)
        _c0 = tour.get
        try:
            world = (probe or wq.live_world_probe)(ctx, tour=tour)
            _c1 = world.get
            receipt["last"] = mk('status reason why seconds evidence_dir', _c1("status"), _c1("reason"), _c0("why"), _c0("seconds"), _c1("evidence_dir"))
            if _c1("status") == "CRASH" and _c0("at"):
                row = sub2(receipt, "stops", tour["at"])
                blame = {}
                menu = next(s["kind"] for s in stops if veq(s, "id", tour["at"])) == "menu"  # opened by the tour in its own way: maybe its own fault
                off = [] if menu else (modops.verify_crash_diagnosis(ctx, blame), modops.crash_culprit(ctx, blame, world))[1]  # both can switch a mod off
                row["crashes"] = g0(row, "crashes") + 1  # one crash can be chance: look once more before it blocks
                upd_k(row, 'status why doubts defects mods', "DOUBT" if menu else "AGAIN" if off or vlt(row, "crashes", 2) else "CRASH",
                        str(_c1("reason")), ["crash"], [] if menu else ["crash"], {"crash": off or [m for m in [_c1("probable_mod")] if m and m != "unknown"]})
            elif (at := _c0("at")) and veq(sub2(receipt, "stops", at), "status", "AGAIN"): save(next(s for s in stops if veq(s, "id", at)),
                    {"status": "UNREACHED", "why": str(_c1("reason"))})  # a message box, a hang
            receipt["left"] += len(stops) - tour["done"]
            if ts := _c0("settings"): receipt["settings"] = settings(ctx, ts)
            if lgt(gt(tour, "laps"), 1): receipt["endurance"] = endurance(tour["laps"])
            finish(ctx, receipt, stops, install, look, pre=bg_futs)
        finally:
            if bg_pool is not None: bg_pool.shutdown(wait=True)
    receipt.update(state_hash=modops_ready.state_hash(ctx), report=(lines := report(receipt, _lang(ctx))))
    _save(ctx, receipt)
    path = pf(ctx, "modops-report.txt")  # what the window opens: Settings -> Report
    old = re.split("|".join(w["head"].split("{", 1)[0] for w in CFG["words"].values()), path.read_text("utf-8-sig"))[0].rstrip() if isf(path) else ""
    path.write_text("\n\n".join(filter(None, (old, "\n".join(lines) + "\n"))), encoding="utf-8-sig")
    print("\n".join("[tour] " + line for line in lines))
    return receipt

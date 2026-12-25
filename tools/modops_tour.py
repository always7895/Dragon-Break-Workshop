"""World tour: a slow second test of the idle PC. Looks at about 60 places, states and menus, names each defect and what repairs it."""
import mmap, re, struct, time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import modops_combat_qa as cq, modops_rules as rules, modops_vfs_engine as v, modops_vision as vision, modops_visits as visits, modops_worldqa as wq
from modops_shared import _unverified, active_plugins_list, enabled_mods, profile_text, read_json, read_json_or, sha256_bytes, sha256_json, write_json
CFG, RECEIPT = read_json(rules.ROOT / "config" / "tour.json"), "modops-tour.json"
LIMITS, DEFECTS, KINDS = CFG["limits"], CFG["defects"], ("place", "state", "menu")
OPEN, TRIES = ("AGAIN", "SEEN", "REPAIRING"), 2  # rows that still need a visit or a verdict
def _low(fid): return fid & (0xFFF if fid >> 24 == 0xFE else 0xFFFFFF)
def _key(cell):
    a, b = cell.rsplit(":", 1)
    return a.casefold(), int(b, 16)
def load(ctx): return {"schema": "modops.tour.v1", "stops": {}, "tried": {}, "redo": [], **read_json_or(Path(ctx.profile_dir) / RECEIPT, {})}
def _model(name): return ("" if (low := name.casefold().replace("\\", "/")).startswith("meshes/") else "meshes/") + low
def _save(ctx, receipt): write_json(Path(ctx.profile_dir) / RECEIPT, receipt)
def cells(path):
    """[(plugin, id, world, file position, end with its references)] of every cell in one plugin; world rows have a negative position."""
    with v._plugin(path) as (f, size, head), mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as data:
        inside, names, rows, world, pos = 0, [m.casefold() for m in head["masters"]] + [Path(path).name.casefold()], [], None, head["start"]
        while pos + 24 <= size:
            tag, count, label, group = struct.unpack_from("<4sI4si", data, pos)
            if tag != b"GRUP":
                if tag == b"WRLD" or tag == b"CELL" and inside != 1:  # directly under its world: the persistent cell, which is no place
                    fid = struct.unpack_from("<I", data, pos + 12)[0]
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
    """What wins in the install: files by path, records by cell. Built once per tour."""
    def __init__(self, ctx):
        self.files, self.plugins, self.archives, self.index, self.packed, self.sums = {}, {}, [], {}, None, {}
        for owner, rows in rules.scan(ctx):
            for name, path, size, mtime in rows:
                if name.startswith(("meshes/", "textures/")): self.files[name] = owner, f"{owner}|{size}:{mtime}", path, None
                elif "/" not in name and name.endswith(v.PLUGIN_EXTS): self.plugins[name] = owner, path
                elif "/" not in name and name.endswith(".bsa"): self.archives.append((owner, path, size, mtime))
        borders = ((read_json_or(Path(ctx.profile_dir) / "modops-conflict-patch.json", {}).get("world") or {}).get("navmesh") or ())
        self.borders = {tuple(at) for row in borders for at in row["cells"]}  # shortcut: X6 names no world, so Skyrim's own is taken
        implicit = __import__("modops").implicit_game_plugins(ctx)
        for name in dict.fromkeys(n.casefold() for n in (*implicit, *active_plugins_list(ctx.profile_dir)) if n.casefold() in self.plugins):
            try: found = cells(self.plugins[name][1])
            except (OSError, ValueError, IndexError, struct.error): continue  # the plugin gates report it
            for row in found: self.index.setdefault(row[:2], []).append((name, *row[2:]))
    def file(self, name):
        if name in self.files: return self.files[name]
        if self.packed is None:  # only read when a loose file does not answer. shortcut: archives count in mod order, as MO2 shows them
            self.packed = {}
            for owner, path, size, mtime in self.archives:
                try: rows = v.bsa_inventory(path)
                except (OSError, ValueError, struct.error): continue
                self.packed.update((k, (owner, f"{owner}|{size}:{mtime}", path, r)) for r in rows if (k := r["name"].casefold()).startswith(("meshes/", "textures/")))
        return self.packed.get(name)
    def textures(self, model):
        if not (hit := self.file(model)): return []
        try:
            with open(hit[2], "rb") as f: raw = v.bsa_member_data(f, hit[3], Path(hit[2]).stat().st_size) if hit[3] else f.read()
            return [(t["path"], t["slot"] == 0) for t in v.texture_slots(raw)]
        except (OSError, ValueError): return []
    def records(self, key):
        for name, _world, pos, end in self.index.get(key, ()):
            if (name, pos) not in self.sums:
                with open(self.plugins[name][1], "rb") as f: self.sums[name, pos] = (f.seek(abs(pos)), sha256_bytes(f.read(end - abs(pos))))[1]
            yield name, self.sums[name, pos]
    def edid(self, name, pos):
        with open(self.plugins[name][1], "rb") as f:
            size, flags = struct.unpack("<II", (f.seek(pos + 4), f.read(8))[1])
            got = dict(v.iter_subrecords(v._record_body(f, pos, pos + 24 + size, flags) or b"", wanted={b"EDID", b"XCLC"}))
        return got.get(b"EDID", b"").rstrip(b"\0").decode("latin-1"), struct.unpack_from("<ii", got[b"XCLC"]) if b"XCLC" in got else None
    def owner(self, plugin): return None if (o := self.plugins.get(str(plugin).casefold(), (None,))[0]) == "<game>" else o
    def added(self):
        """One stop in every worldspace and in the biggest interior each enabled mod adds, biggest first."""
        best, home = {}, ("skyrim.esm", 0x3C)
        for (plugin, fid), rows in self.index.items() if self.borders else ():
            if plugin == home[0] and rows[0][1] == home and rows[0][2] > 0 and (at := self.edid(plugin, rows[0][2])[1]) in self.borders:
                yield {"id": f"border {at[0]} {at[1]}", "zh": f"路網接縫 {at[0]}, {at[1]}", "en": f"Road edge {at[0]}, {at[1]}", "cell": f"{plugin}:{fid:06X}", "go": f"cow tamriel {at[0]} {at[1]}", "out": True}
        for (plugin, fid), rows in self.index.items():
            if not self.owner(plugin) or plugin in {n.casefold() for n in v.BASE_PLUGINS}: continue
            for name, world, pos, end in rows:
                if name == plugin and pos > 0 and (world is None or world[0] == plugin): best[plugin, world] = max(best.get((plugin, world), (0,)), (end - pos, fid, pos))
        for (plugin, world), (size, fid, pos) in sorted(best.items(), key=lambda b: -b[1][0]):
            edid, at = self.edid(plugin, pos)
            if world: edid = next((self.edid(plugin, -p)[0] for n, _, p, _ in self.index.get(world, ()) if n == plugin and p < 0), "")
            if world and not at or not world and size < LIMITS["min_interior_bytes"] or not re.fullmatch(r"\w{1,60}", edid): continue
            yield {"id": f"{plugin}:{fid:06x}", "zh": f"{self.owner(plugin)}：{edid}", "en": f"{self.owner(plugin)}: {edid}", "cell": f"{plugin}:{fid:06X}",
                "go": f"cow {edid} {at[0]} {at[1]}" if world else f"coc {edid}", "out": bool(world), "sky": False}
def fingerprint(stop, row, install): return sha256_json([2, {k: stop.get(k) for k in ("go", "do")}, [[n, (install.file(n) or (0, "missing"))[1]] for n in row.get("files", ())], list(install.records(_key(stop["cell"])))])
def plan(receipt, install):
    """The stops of the next tour: never seen, unfinished or changed since; places first, the race menu last."""
    kinds = [[*CFG["places"], *install.added()], CFG["states"], CFG["menus"]]
    every = [dict(s, kind=k) for k, stops in zip(KINDS, kinds) for s in stops if s["cell"].rsplit(":", 1)[0].casefold() in install.plugins]
    receipt["stops"] = {s["id"]: receipt["stops"][s["id"]] for s in every if s["id"] in receipt["stops"]}
    fresh = lambda s: (r := receipt["stops"].get(s["id"])) and r["status"] not in OPEN and r["print"] == fingerprint(s, r, install)
    todo = [s for s in every if not fresh(s)]
    fixed = sum(s["kind"] != "place" for s in todo)
    places = [s for s in todo if s["kind"] == "place"][:max(0, LIMITS["stops"] - fixed)]
    receipt["left"], names = len(todo) - fixed - len(places), list(CFG["weathers"])
    turn = receipt["runs"] = receipt.get("runs", 0) + 1
    for i, s in enumerate(places + (rest := [s for s in todo if s["kind"] != "place"])):
        spin = s["kind"] == "place"
        s["weather"] = names[(i + turn) % len(names)] if spin and s.get("out") and s.get("sky", True) else None
        s.setdefault("hour", CFG["hours"][(i + turn) % 4] if spin else 12)
    return places + rest
def run_stage(tour, *, native, sender, view, wait, sample, alive, crash_probe, stability, clock=time.monotonic, vram=cq.gpu_vram_used_mib, mark=lambda _event: None, **_):
    """Visit every stop, then walk the same places again until the run is long enough to show a leak. True = the game stopped."""
    start, first_tick, laps, rows = clock(), stability._last_input_tick(), tour.setdefault("laps", []), tour["rows"]
    owner_is_back = lambda: stability._last_input_tick() not in (first_tick, getattr(sender, "_last_injected_tick", None))
    def ask(command):  # a refused command proves nothing that follows it
        if (reply := native.request(command)).get("ok") is not True: raise RuntimeError("REFUSED " + command)
        return reply
    def do(line):
        verb, _, rest = line.partition(" ")
        if verb == "wait": return wait(float(rest))
        sender.key(rest) if verb == "key" else ask(verb[1:] if verb[0] == "!" else "tour " + line)
        return wait(0.3)
    def here():  # ids without the load-order part, so a stop needs no load order
        got = sample()
        return dict(got, cell=dict(got["cell"], formId=f"{_low(int(got['cell']['formId'], 16)):08X}", worldspaceFormId="00000000")) if got.get("cell") else got
    def go(stop):
        spec = {"command": stop["go"], "editor_id": stop["id"], "form_id": _low(_key(stop["cell"])[1]),
            "kind": "exterior" if stop.get("out") else "interior", "worldspace_form_id": 0, "exact": True}
        send = lambda _before: ask("tour " + stop["go"]) and {"status": "SENT"}
        return visits.run_visit(spec, send=send, sample=here, tick=wait, alive=alive, crash_probe=crash_probe, clock=clock, sleep_s=0.5, arrival_timeout=60.0, stable_s=2.0)
    def look(stop, shoot):
        kind, label, frames, seen = stop["kind"], "tour-" + re.sub(r"\W+", "_", stop["id"]), [], []
        ask("camera_first" if kind == "place" else "camera_third")
        sky = f"fw {CFG['weathers'][stop['weather']]}" if stop.get("weather") else "releaseweatheroverride"
        if any(do(line) for line in (sky, f"set gamehour to {stop['hour']}", "!perf_reset", "!perf_start", *(stop.get("do", ()) if shoot else ()), "wait 2")): return None
        for n in range(1 if not shoot else 2 if kind == "menu" else 3):
            if n and kind != "menu": ask("camera_first" if kind == "state" and n == 2 else f"tour player.setangle z {n * 120}")
            if n and wait(0.7): return None
            if shoot: frames.append(view(f"{label}-{n}"))
            if shoot and not n and kind == "place": again = view(label + "-same")  # the same view twice: surfaces that flicker differ
            seen.append(ask("survey"))
        perf, last, surveys = cq.native_perf(ask("perf_stop")) or {}, seen[-1], [r.get("survey") or {} for r in seen]
        s = surveys[-1]
        if kind == "menu": ask("menus_close")
        if stop["id"] == "m-race": native.request("equipment_restore")  # undo race-menu edits before endurance laps & final restore
        images, want = [f["image"] for f in frames if f.get("image")], stop.get("want") or {}
        reached = want in (last.get("open_menus") or ()) if isinstance(want, str) else all({**last, **s}.get(k) == x for k, x in want.items())
        why = "STATE_NOT_REACHED" if not reached else "NO_FRAME" if any(not f.get("path") for f in frames) else ""
        facts = {k: s.get(k) for k in ("refs", "actors", "unloaded", "floating", "memory_mb", "stacks", "overstressed", "cell_winner", "female")}
        tour.setdefault("settings", s.get("settings"))
        facts.update(fps=perf.get("median_fps"), p1=perf.get("p1_low_fps"), vram_mb=vram(),
            purple=max((i.get("purple_share", 0) for i in images), default=0), luma=max((i["mean_luma"] for i in images), default=None),
            flicker=wq.grid_luminance_difference(images[0], again["image"]) if shoot and kind == "place" and images and again.get("image") else None)
        return {"status": "UNREACHED" if why else "SEEN", "why": why, "facts": facts, "frames": [f["path"] for f in frames if f.get("path")],
            "objects": sorted({tuple(r) for x in surveys for r in x.get("seen") or ()}), "suspects": [r for x in surveys for r in x.get("suspects") or ()][:8]}
    def visit(stop, shoot=True):
        try:
            ask("menus_close")  # of a stop that broke off
            arrived, stopped = go(stop)
            if stopped or arrived["reason"] in ("NEW_CRASH_LOG", "PROCESS_EXIT"): return None
            if arrived["status"] != "PASS" and arrived["reason"] != "ALREADY_AT_TARGET": return {"status": "UNREACHED", "why": arrived["reason"]}
            return (row := look(stop, shoot)) and dict(row, arrival_s=arrived["arrival_s"])
        except Exception as exc:  # a refused key or a lost reply spoils one stop, never the tour
            return None if crash_probe() or not alive() else {"status": "UNREACHED", "why": f"{type(exc).__name__}:{exc}"[:100]}
    def end(why):
        tour.update(why=why, at=None, seconds=round(clock() - start, 1))
        mark("tour_end")
    mark("tour_start")
    for stop in tour["stops"]:
        if owner_is_back() or clock() - start > LIMITS["visit_seconds"]: return end("OWNER_BACK" if owner_is_back() else "TIME")
        tour["at"] = stop["id"]
        tour["save"](stop, {"status": "AGAIN", "why": "INTERRUPTED"})  # written first: a dead PC still names the stop
        if (row := visit(stop)) is None: return True
        tour["save"](stop, row)
        tour["done"] += 1
    places = [p for p in tour["stops"] if p["kind"] == "place" and rows[p["id"]]["status"] == "SEEN"]
    if callable(kick := tour.get("start_judge")): kick()  # overlap VLM judging with screenshot-free endurance laps
    while len(places) >= LIMITS["stops"] // 3 and (clock() - start < LIMITS["full_seconds"] or len(laps) < 2):
        laps.append(lap := {})
        for stop in places:
            if owner_is_back(): return end("OWNER_BACK")
            tour["at"] = stop["id"]
            if (row := visit(dict(stop, weather=None, hour=12), shoot=False)) is None: return True
            lap[stop["id"]] = row.get("facts") or {}
    end("DONE")
def endurance(laps):
    """The same places compared between two laps: memory, graphics memory, frame time and script backlog must not climb."""
    if len(laps) < 2: return _unverified("TOUR_TOO_SHORT")
    def growth(field, ratio=False):
        pairs = [(a[k][field], laps[-1][k][field]) for a in laps[-2:-1] for k in a if k in laps[-1] and a[k].get(field) and laps[-1][k].get(field)]
        return round(sorted(b / a if ratio else b - a for a, b in pairs)[len(pairs) // 2], 3) if pairs else None
    out = {"memory_mb": growth("memory_mb"), "vram_mb": growth("vram_mb"), "fps_ratio": growth("fps", True),
        "stacks": max((f.get("stacks") or 0 for f in list(laps[-1].values())[-3:]), default=0), "laps": len(laps)}
    bad = [n for n, hit in (("memory", (out["memory_mb"] or 0) > LIMITS["memory_mb_per_lap"]), ("vram", (out["vram_mb"] or 0) > LIMITS["vram_mb_per_lap"]),
        ("slower", bool(out["fps_ratio"]) and 1 / out["fps_ratio"] > LIMITS["frame_time_growth"]), ("scripts", out["stacks"] > LIMITS["stacks"])) if hit]
    return {**out, **(_unverified("TOUR_FACTS_MISSING") if None in out.values() and not bad else {"status": "FAIL" if bad else "PASS", "bad": bad})}
def judge(row, stop, look, lang="zh"):
    """The verdict of one stop. A class counts when two frames show it, or one frame and a fact; anything less is a doubt."""
    choices = {"clean": "No clear defect", **{k: d["see"] for k, d in DEFECTS.items() if "see" in d and d.get("of") in (None, stop["kind"], stop.get("id")) and not (k == "english_text" and lang == "en")}}
    tpl = stop.get("ask") or CFG["questions"].get(f"{stop['kind']}_{lang}") or CFG["questions"][stop["kind"]]
    question = tpl.format(stop.get(lang) or stop["zh"], sex="woman" if row["facts"].get("female") else "man") + CFG["questions"]["words"]
    asked = [look(p, question, choices, "clean") for p in row["frames"]]
    if not asked: return dict(row, status="UNREACHED", why="NO_FRAME")
    if any(str(a.get("reason")).startswith("VISION_NO_VERIFIED_BACKEND") for a in asked): return dict(row, status="SEEN" if (n := row.get("unjudged", 0) + 1) < 3 else "DOUBT", why="NO_JUDGE", unjudged=n)
    facts, votes = row["facts"], Counter((a.get("answer") or {}).get("choice") for a in asked if a.get("status") == "FAIL")
    hints = {"missing_or_purple": facts["purple"] > LIMITS["purple_share"] or row.get("untextured"), "floating_or_buried": facts["floating"], "bad_light": facts["luma"] is not None and facts["luma"] < visits.PITCH_BLACK_LUMA}
    sure = [c for c, n in votes.items() if n >= 2 or hints.get(c)] + [c for c, hit in (("missing_file", row.get("missing")), ("slow", facts["fps"] and facts["fps"] < LIMITS["min_fps"])) if hit]
    text = list(dict.fromkeys(t for a in asked for t in (a.get("answer") or {}).get("english_text") or ()))
    flicker = ["flicker"] * ((facts["flicker"] or 0) > LIMITS["flicker_luma"])  # lightning does it too, so never more than a doubt
    unsure = sorted({*flicker, *((a.get("answer") or {}).get("choice") or "?" for a in asked if a.get("status") != "PASS")} - set(sure))
    return {**row, "status": "DEFECT" if sure else "DOUBT" if unsure else "CLEAN", "why": "", "defects": sure, "doubts": unsure, "text": text}
def attribute(row, defect, install, stop=None):
    """The mods that own what stands at that spot, the best evidence first; the game's own files are nobody's fault."""
    if "{}" not in DEFECTS[defect]["fix"]: return []  # what stands nearby says nothing about words, layout or movement
    internal = ("ModOps - ", "DynDOLOD Output", "TexGen Output", "xLODGen")
    if defect == "missing_file": votes = [install.owner(by) for _, by in row["missing"]]
    elif defect in ("ground_hole", "floating_or_buried", "flicker", "bad_light"):
        cell_owner = install.owner(row["facts"]["cell_winner"])
        if stop and ":" in str(stop.get("cell") or "") and (not cell_owner or cell_owner.startswith(internal)):
            cell_owner = next((o for row in reversed(install.index.get(_key(stop["cell"]), ())) if (o := install.owner(row[0] if isinstance(row, tuple) else row)) and not o.startswith(internal)), None)
        votes = [m for m in ([install.owner(r[1]) for why, r in row["suspects"] if why == "floating" and defect[0] == "f"] + [cell_owner])
                 if m and not m.startswith(internal)]
    else: votes = [(install.file(n) or (None,))[0] for n in row["files"]]
    return [m for m, _ in Counter(m for m in votes if m and m != "<game>").most_common(3)]
def _homes(ctx, tool):
    at = rules.RULES[tool]["receipt"]
    if "mod" not in at and at["file"] == rules.MARKS:
        p = Path(ctx.profile_dir) / at["file"]
        return [(p, read_json_or(p, {}) or {}, at["field"])] if p.is_file() else []
    roots = [Path(ctx.mo2) / "mods" / m for m in enabled_mods(ctx.profile_dir) if rules._owned(m, [at["mod"]])] if "mod" in at else [Path(ctx.profile_dir)]
    return [(r / at["file"], data, at["field"]) for r in roots if (data := read_json_or(r / at["file"], {}))]
def stale(ctx, tool):
    """Take back the fingerprint of a tool's last good run, so the next go runs it once more. False: it never ran here."""
    for path, data, field in (homes := _homes(ctx, tool)): write_json(path, {**data, field: None})
    return bool(homes)
def repairs_pending(ctx): return [t for t in load(ctx).get("redo", ()) if any(not data.get(field) for _, data, field in _homes(ctx, t))]
def _prep_row(row, install):
    if "objects" not in row: return row
    models = {_model(o[3]): o[2] for o in row.pop("objects") if o[3]}
    skins = {t: main for m in models for t, main in install.textures(m)}
    lost = [[m, r[2]] for why, r in row["suspects"] if why == "unloaded" and r[3] and install.owner(r[2]) and not install.file(m := _model(r[3]))]
    row.update(files=sorted({*models, *skins}), missing=lost, untextured=[t for t, main in skins.items() if main and not install.file(t)][:8])
    return row
def finish(ctx, receipt, stops, install, look, *, pre=None):
    """After the game: judge what was seen, run each repairing tool once more per stop, name the mods behind the rest."""
    todo = [(s, _prep_row(receipt["stops"][s["id"]], install)) for s in stops if (receipt["stops"].get(s["id"]) or {}).get("status") == "SEEN"]
    with ThreadPoolExecutor(5) as pool:
        pre = pre or {}
        judged = [pre[s["id"]].result() if s["id"] in pre else pool.submit(judge, r, s, look, _lang(ctx)).result() for s, r in todo] if pre else list(pool.map(lambda sr: judge(sr[1], sr[0], look, _lang(ctx)), todo))
        for (stop, _), row in zip(todo, judged):  # kept one by one: verdicts cost time
            tools = {t for d in row.get("defects", ()) if (t := DEFECTS[d]["tool"]) and stop["id"] not in receipt["tried"].get(t, ())}
            if again := [t for t in sorted(tools) if t in receipt["redo"] or stale(ctx, t)]: row["status"] = "REPAIRING"
            for t in again: receipt["redo"], receipt["tried"][t] = sorted({*receipt["redo"], t}), [*receipt["tried"].get(t, ()), stop["id"]]
            row.update(print=fingerprint(stop, row, install), mods={d: attribute(row, d, install, stop) for d in row.get("defects", ())})
            if row["status"] == "CLEAN":
                for p in row.pop("frames"): Path(p).unlink(missing_ok=True)
                row.pop("crashes", None)
                receipt["tried"] = {t: [i for i in ids if i != stop["id"]] for t, ids in receipt["tried"].items()}
            receipt["stops"][stop["id"]] = row
            _save(ctx, receipt)
def unjudged(receipt): return sum(r.get("why") == "NO_JUDGE" for r in receipt["stops"].values())
def state(ctx):
    """(key of ready-messages details, number): what the gate may claim about the tour."""
    n = unjudged(receipt := load(ctx))
    seen = sum(r.get("status") not in ("AGAIN", "UNREACHED") for r in receipt["stops"].values())
    return ("tour_not_viewed", n) if n else ("tour_done" if receipt.get("state_hash") else "tour_none", seen)
def settings(ctx, got):
    """[name, expected, what the running game holds]; expected null in tour.json: the value of the profile."""
    text = "\n".join(profile_text(p) for n in ("Skyrim.ini", "SkyrimPrefs.ini") if (p := Path(ctx.profile_dir) / n).is_file())
    want = lambda name, fixed: fixed if fixed is not None else next((float(x) for x in re.findall(rf"(?mi)^{name.split(':')[0]}\s*=\s*([\d.]+)", text)[-1:]), None)
    return [[name, want(name, fixed), (got or {}).get(name)] for name, fixed in CFG["settings"].items()]
def _lang(ctx): return "en" if getattr(ctx, "lang", "zh") == "en" else "zh"
def _where(sid, row, lang): return row.get(lang) or row.get("zh", sid)
def report(receipt, lang="zh"):
    """The owner's lines: what was seen, what is wrong, what is done about it."""
    say, rows, count = CFG["words"][lang], receipt["stops"], Counter(r["status"] for r in receipt["stops"].values())
    unseen = count["UNREACHED"] + count["AGAIN"]
    out = [say["head"].format(len(rows) - unseen, count["CLEAN"], count["DEFECT"] + count["REPAIRING"] + count["CRASH"], count["DOUBT"], unseen, receipt.get("left", 0))]
    if n := unjudged(receipt): out.append(say["not_viewed"].format(n))
    out += [say["setting"].format(name, want, got) for name, want, got in receipt.get("settings") or () if want not in (None, got)]
    for sid, row in rows.items():
        words, where = say["quote"].format(say["join"].join(row["text"][:3])) if row.get("text") else "", _where(sid, row, lang)
        if "error_notice" in (row.get("doubts") or ()): out.append(say["notice"].format(where, words))
        for name in row.get("defects") or ():
            mods, d = say["join"].join((row.get("mods") or {}).get(name) or ()) or say["who"], DEFECTS[name]
            out.append(say["defect"].format(where, d[lang], words if name in ("error_notice", "english_text") else "") + (say["once"] if row["status"] == "AGAIN"
                else say["redo"].format(rules.RULES[d["tool"]]["label"]) if row["status"] == "REPAIRING" and d["tool"] else say["advice"].format(d["fix_en" if lang == "en" else "fix"].format(mods))))
    end = receipt.get("endurance") or {}
    return out + ([say["long"].format(say["join"].join(say[b] for b in end["bad"]) or say["steady"])] if end.get("status") in ("PASS", "FAIL") else [])
def blockers(ctx):
    """The crashes and serious defects of the installed set: the only results that hold "ready to play" back."""
    lang = _lang(ctx)
    return [CFG["words"][lang]["blocker"].format(_where(i, r, lang), DEFECTS[d][lang]) for i, r in load(ctx)["stops"].items() if r["status"] in ("DEFECT", "REPAIRING", "CRASH") for d in r.get("defects") or () if DEFECTS[d].get("serious")]
def wanted(ctx):
    """Cheap: does the idle PC still owe a tour? Only after "ready to play"; one stat of the profile, no scan."""
    import modops_ready
    if (receipt := load(ctx)) and repairs_pending(ctx): return False  # the repair comes first, then the second look
    due = receipt.get("state_hash") != modops_ready.state_hash(ctx) or receipt.get("left") or any(r["status"] in OPEN for r in receipt["stops"].values())
    return bool(due and not {*modops_ready.gate(ctx, deep=False)["blockers"]} - {"WORLD_TOUR"})  # its own finding must not stop the second look
def run(ctx, *, probe=None, look=None, install=None):
    """One tour: plan, launch once, look, close the game, judge, repair. A later call resumes what is left."""
    import functools, modops, modops_models, modops_ready
    receipt, install = load(ctx), install or Install(ctx)
    receipt["redo"] = repairs_pending(ctx)
    look = look or functools.partial(vision.judge, profile_dir=ctx.profile_dir, listing=modops_models.detect(profile_dir=ctx.profile_dir))
    stops = plan(receipt, install)
    waiting = [s for s in stops if (r := receipt["stops"].get(s["id"]) or {}).get("status") == "SEEN" and r.get("frames") and all(Path(p).is_file() for p in r["frames"])]
    finish(ctx, receipt, waiting, install, look)  # frames of a tour that ended before its verdicts
    stops = [s for s in stops if s not in waiting]
    if stops:
        def save(stop, row):
            old = receipt["stops"].get(stop["id"]) or {}
            tries = old.get("tries", 0) + (row["status"] == "UNREACHED")
            if row["status"] == "UNREACHED" and tries < TRIES: row = dict(row, status="AGAIN")
            row = {**row, "zh": stop["zh"], "en": stop.get("en"), "tries": tries, "crashes": old.get("crashes", 0), "at": time.strftime("%Y-%m-%d %H:%M")}
            receipt["stops"][stop["id"]] = {**row, "print": fingerprint(stop, row, install)}
            _save(ctx, receipt)
        bg_pool, bg_futs = None, {}
        def start_judge():
            nonlocal bg_pool
            if bg_pool is not None: return
            bg_pool = ThreadPoolExecutor(5)
            for s in stops:
                if (r := receipt["stops"].get(s["id"]) or {}).get("status") == "SEEN" and r.get("frames"): bg_futs[s["id"]] = bg_pool.submit(judge, dict(_prep_row(r, install)), s, look, _lang(ctx))
        tour = {"stops": stops, "save": save, "rows": receipt["stops"], "session_s": LIMITS["session_seconds"], "done": 0, "start_judge": start_judge}
        modops.game_save_backup(ctx)
        try: world = (probe or wq.live_world_probe)(ctx, tour=tour)
        finally:
            if bg_pool is not None and not bg_futs: bg_pool.shutdown(wait=False)
        receipt["last"] = {"status": world.get("status"), "reason": world.get("reason"), "why": tour.get("why"), "seconds": tour.get("seconds"), "evidence_dir": world.get("evidence_dir")}
        if world.get("status") == "CRASH" and tour.get("at"):
            row, blame = receipt["stops"][tour["at"]], {}
            menu = next(s["kind"] for s in stops if s["id"] == tour["at"]) == "menu"  # opened by the tour in its own way: maybe its own fault
            off = [] if menu else (modops.verify_crash_diagnosis(ctx, blame), modops.crash_culprit(ctx, blame, world))[1]  # both can switch a mod off
            row["crashes"] = row.get("crashes", 0) + 1  # one crash can be chance: look once more before it blocks
            row.update(status="DOUBT" if menu else "AGAIN" if off or row["crashes"] < 2 else "CRASH", why=str(world.get("reason")), doubts=["crash"], defects=[] if menu else ["crash"],
                mods={"crash": off or [m for m in [world.get("probable_mod")] if m and m != "unknown"]})
        elif (at := tour.get("at")) and receipt["stops"][at]["status"] == "AGAIN": save(next(s for s in stops if s["id"] == at), {"status": "UNREACHED", "why": str(world.get("reason"))})  # a message box, a hang
        receipt["left"] += len(stops) - tour["done"]
        if ts := tour.get("settings"): receipt["settings"] = settings(ctx, ts)
        if len(tour.get("laps", ())) > 1: receipt["endurance"] = endurance(tour["laps"])
        try: finish(ctx, receipt, stops, install, look, pre=bg_futs)
        finally:
            if bg_pool is not None: bg_pool.shutdown(wait=True)
    receipt.update(state_hash=modops_ready.state_hash(ctx), report=(lines := report(receipt, _lang(ctx))))
    _save(ctx, receipt)
    path = Path(ctx.profile_dir) / "modops-report.txt"  # what the window opens: Settings -> Report
    old = re.split("|".join(w["head"].split("{", 1)[0] for w in CFG["words"].values()), path.read_text(encoding="utf-8-sig"))[0].rstrip() if path.is_file() else ""
    path.write_text("\n\n".join(filter(None, (old, "\n".join(lines) + "\n"))), encoding="utf-8-sig")
    print("\n".join("[tour] " + line for line in lines))
    return receipt

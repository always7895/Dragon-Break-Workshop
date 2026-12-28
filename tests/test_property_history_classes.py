"""Property tests for historic bug classes that only had example tests (seeded; replay with MODOPS_PROPERTY_SEED)."""
import collections, contextlib, json, os, struct, subprocess, tempfile, unittest, zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from fixture import FakeMO2, modops, put
from _helpers import group, plugin_bytes, record, sub
import modops_autogen as ag, modops_combat_qa as cq, modops_conflict_patch as cp, modops_gui_run as gr, modops_leveled as lv
import modops_lod as lod, modops_loggates as lg, modops_shared as shared, modops_stability as st
import modops_translate as tr, modops_vfs_engine as vfs, modops_worldqa as wq
import test_action_qa as _aq
from test_property_bug_regressions import SEED, rng, word

mix = lambda r, s: "".join(c.upper() if r.random() < 0.5 else c.lower() for c in s)
U32 = lambda n: struct.pack("<I", n)

class TransientFailureNeverLatches(unittest.TestCase):
    def test_only_a_run_that_spent_its_budget_blocks_the_next_try(self):
        r = rng("LATCH")
        for i in range(24):
            with tempfile.TemporaryDirectory() as t, self.subTest(seed=SEED, i=i):
                ctx, ran, free = SimpleNamespace(profile_dir=Path(t)), [], [False]
                why = r.choice(("gpu", "lease", "tool"))
                def lease(_label):
                    if why == "lease" and not free[0]: raise gr.AutogenError("LEASE_DENIED")
                def precache(_ctx, execute=False, timeout_seconds=None):
                    if not execute: return {"status": "NEEDS_PRECACHE"}
                    ran.append(timeout_seconds)
                    if why == "tool": raise ValueError("FasterNGIO exited 1")
                    return {"status": "PASS"}
                hooks = ag.Hooks(now=lambda: 0.0, sleep=lambda _s: None, lease=lease, fetch_json=lambda _u: {"queue_running": [1] if why == "gpu" and not free[0] else []})
                go = lambda budget: ag.grass_after_verify(ctx, {"grass_precache": True, "grass_timeout_seconds": budget, "grass_idle_wait_seconds": 0}, hooks, grass_precache=precache, fingerprint="f")["status"]
                budget = r.randint(60, 9999)
                self.assertEqual("FAILED", go(budget))
                free[0] = True
                self.assertEqual("ALREADY_TRIED" if why == "tool" else "DONE", go(budget))
                if why == "tool": self.assertEqual(("ALREADY_TRIED", "FAILED"), (go(budget - r.randint(0, 50)), go(budget + r.randint(1, 50))))

class LogGatesReadOnlyThisSession(unittest.TestCase):
    CS = "[00:00:01.000] [ 12] [I] "
    GOOD = {"cs": (lg.gate_community_shaders, "CommunityShaders v2.0.6", ["[Frame Generation] Frame Generation enabled", "[Streamline] DLSS is available"]),
            "cht": (lg.gate_cs_cht, "CommunityShaders v2.0.6", ["[I18n] Switched to locale 'zh_TW'", "Rebuilt font atlas with locale glyph support for 'zh_TW'"]),
            "skse": (lg.gate_skse_cosave, "SKSE64 runtime: initialize (version = 2.3.1)", ["Loading plugin list:", "\t(0 -> 0)\tSkyrim.esm", "\t(1 -> 1)\tUpdate.esm"])}
    LOST = "\t(%d -> %d)\tGone.esp"
    BAD = {"cs": "[00:00:02.000] [ 12] [E] Failed to compile shader", "cht": "[00:00:02.000] [ 12] [W] [I18n] No supplemental CJK font for 'zh_TW'", "skse": "plugin C:\\x\\Bad.dll (00000001 Bad 1) disabled, incompatible with current version of the game"}
    def test_an_older_session_never_changes_the_verdict_of_the_last_one(self):
        r = rng("SESSION")
        for i in range(150):
            name = r.choice(sorted(self.GOOD))
            gate, head, body = self.GOOD[name]
            pre = "" if name == "skse" else self.CS
            def session(kind):
                rows = [pre + b for b in body] if kind != "empty" else []
                if pre and r.random() < 0.3: rows.append("[00:00:03.000] [12 ] [D] [I18n] zh_TW shader compile failed, retrying")  # debug lines never fail
                if kind == "bad" and name == "skse" and r.random() < 0.5: rows.append(self.LOST % ((slot := r.choice((255, 65535))), slot))
                elif kind == "bad": rows.insert(r.randint(0, len(rows)) if name != "skse" else 0, self.BAD[name])
                return "\n".join([pre + head, *rows]) + "\n"
            last = r.choice(("good", "bad", "empty"))
            older = [r.choice(("good", "bad", "empty")) for _ in range(r.randint(1, 3))]
            now = session(last)
            alone = gate(now)
            after = gate("".join(map(session, older)) + now)
            with self.subTest(seed=SEED, i=i, gate=name, last=last, older=older):
                self.assertEqual(({'good': 'PASS', 'bad': 'FAIL', 'empty': 'UNVERIFIED'}[last], (alone['status'], alone['reason']), 'UNVERIFIED'),
                    (alone['status'], (after['status'], after['reason']), gate(''.join((ln + '\n' for ln in ('noise', word(r)))))['status']))
                if name == "cs":  # frame generation switched off on purpose
                    self.assertEqual("PASS" if last == "good" else alone["status"], gate(now.replace(body[0], "x"), expect_fg=False)["status"])
                    if last == "good": self.assertEqual("UNVERIFIED", gate(now.replace(body[r.randint(0, 1)], "x"))["status"])
                    with tempfile.TemporaryDirectory() as d:
                        put(Path(d) / "SKSE/CommunityShaders.log", "".join(map(session, older)) + now)
                        self.assertEqual("Generation enabled" in now, lg.frame_generation_enabled(SimpleNamespace(ini=Path(d)), None))
                if name == "cht" and last == "good": self.assertEqual(("PASS", "UNVERIFIED"), tuple(gate(now + pre + f"[I18n] Switched to locale '{x}'\n")["status"] for x in ("zh_TW", "en")))
    def test_a_log_older_than_the_launch_or_empty_is_never_evidence(self):
        r = rng("OLDLOG")
        with tempfile.TemporaryDirectory() as t:
            for i in range(40):
                p, launch, at, text = Path(t) / "x.log", 1_700_000_000.0, 1_700_000_000 + r.randint(-3, 3), r.choice(("", " \n", "[I] ok"))
                p.write_text(text, "utf-8")
                os.utime(p, (at, at))
                with self.subTest(seed=SEED, i=i, at=at, text=text): self.assertEqual((None, "STALE_LOG") if at < launch else (text, None) if text.strip() else (None, "EMPTY_LOG"), lg.read_run_log(p, launch))

class ToolCompletionIsNeverGuessed(unittest.TestCase):
    def test_log_wait_equals_the_event_oracle(self):
        r = rng("WAIT")
        for i in range(300):
            clock, at = [0.0], {k: r.choice((None, r.randint(0, 40))) for k in ("ok", "bad", "exit")}
            limit = r.randint(1, 40)
            poll = r.randint(1, 7)
            seen = lambda k: at[k] is not None and clock[0] >= at[k]
            hooks = gr.Hooks(now=lambda: clock[0], sleep=lambda s: clock.__setitem__(0, clock[0] + s), lease=lambda _l: None, read_text=lambda _p: ("made it\n" if seen("ok") else "") + ("broke\n" if seen("bad") else ""))
            got = gr.wait_for_log(hooks, "log", "made it", "broke", limit, poll_seconds=poll, process=SimpleNamespace(poll=lambda: 0 if seen("exit") else None))
            t = 0
            while True:
                hit = next((n for k, n in (("bad", "FAILURE"), ("ok", "SUCCESS"), ("exit", "EXITED")) if at[k] is not None and t >= at[k]), "TIMEOUT" if t >= limit else "")
                if hit: break
                t += poll
            with self.subTest(seed=SEED, i=i, at=at, limit=limit, poll=poll): self.assertEqual(hit, got)
    def test_only_the_completion_prompt_gets_a_click_and_never_an_unsafe_button(self):
        r = rng("DIALOG")
        for i in range(300):
            key = r.choice(sorted(gr.COMPLETION_DIALOGS))
            spec = gr.COMPLETION_DIALOGS[key]
            tool = {"completion_dialog": gr.COMPLETION_DIALOGS[key]}
            real = {"texgen": "Exit TexGen, check log or restart?", "dyndolod": "Save DynDOLOD plugins, save plugins and zip output, exit DynDOLOD without saving, check the log?"}[key]
            text = r.choice((real, "Unresolved FormID [FE%06X]" % r.randrange(1 << 24), "Deleted large references found", "Item not found: " + word(r)))
            buttons = r.sample([*spec["buttons"], "Exit " + key, "Check log", "Cancel", "Ignore", "Restart", "Zip and Exit", "Close"], r.randint(1, 5))
            got = gr.completion_button(tool, f"{text} [buttons: {', '.join(buttons)}]")
            with self.subTest(seed=SEED, i=i, text=text, buttons=buttons):
                if got: self.assertTrue(got.casefold() in {b.casefold() for b in spec["buttons"]} and got in buttons and not gr._UNSAFE_BUTTON.search(got))
                if text != real: self.assertEqual("", got)
                elif set(spec["buttons"]) & set(buttons): self.assertTrue(got)

class NamesAreCaseInsensitive(unittest.TestCase):
    def test_a_respelled_profile_gives_the_same_rows(self):
        r = rng("CASE")
        low = lambda rows: [x.casefold() for x in rows]
        for i in range(30):
            names = [f"{word(r, 5).lower()}{n}{r.choice(('.esp', '.esm', '.esl'))}" for n in range(r.randint(2, 7))] + r.sample(["DynDOLOD.esm", "DynDOLOD.esp", "Occlusion.esp", "ModOps - Conflict Patch.esp"], r.randint(0, 4))
            r.shuffle(names)
            active, tail = {n for n in names if r.random() < 0.7}, [n for n in names if r.random() < 0.2]
            want, drop = r.sample(names, 2), r.sample(names, 1)
            def run(spell):
                with tempfile.TemporaryDirectory() as t:
                    p = Path(t)
                    is_master = lambda n: str(n).casefold().endswith((".esm", ".esl"))
                    (p / "plugins.txt").write_text("".join(("*" if n in active else "") + spell(n) + "\n" for n in names), "utf-8")
                    (p / "loadorder.txt").write_text("".join(spell(n) + "\n" for n in names), "utf-8")
                    out = [low(shared.enable_plugin_lines(p, [spell(n) for n in want], drop=[spell(n) for n in drop]))]
                    lod.lock_lod_order(p, is_master, lambda q, text: q.write_text(text, "utf-8"), tail=[spell(n) for n in tail])
                    return out + [low((p / f).read_text("utf-8").splitlines()) for f in ("plugins.txt", "loadorder.txt")] + [low(vfs.effective_load_order([spell(n) for n in names], implicit=[spell(names[-1])]))]
            with self.subTest(seed=SEED, i=i, names=names): self.assertEqual(run(str), run(lambda n: mix(r, n)))

class EngineLoadOrder(unittest.TestCase):
    def test_masters_and_what_they_need_load_first_and_nothing_else_moves(self):
        r = rng("ENGINE")
        with tempfile.TemporaryDirectory() as t:
            for i in range(40):
                names = [f"p{n}{r.choice(('.esp', '.esp', '.esm', '.esl'))}" for n in range(r.randint(3, 8))]
                needs = {n: set(r.sample(names, r.randint(0, 2))) - {n} for n in names}
                flag = {n for n in names if not n.endswith(".esp") or r.random() < 0.2}
                visible = {}
                for n in names:
                    raw = bytearray(plugin_bytes([], masters=[mix(r, m) for m in needs[n]]))
                    raw[8] |= n in flag
                    visible[n] = {"name": n, "path": put(Path(t) / str(i) / n, bytes(raw)), "provider": "M"}
                early = set(flag)
                todo = list(flag)
                while todo: todo += [m for m in needs[todo.pop()] if m not in early and not early.add(m)]
                pinned = r.sample(names, r.randint(0, 2))
                want = pinned + [n for n in names if n in early and n not in pinned] + [n for n in names if n not in early and n not in pinned]
                with self.subTest(seed=SEED, i=i, needs=needs, flag=flag): self.assertEqual(want, vfs.effective_load_order(names, visible, implicit=pinned))

class ProcessTreeStopsOnlyRealDescendants(unittest.TestCase):
    def test_a_reused_parent_pid_never_adopts_an_older_process(self):
        r = rng("PIDREUSE")
        for i in range(200):
            start = {1: 100}
            parents = {1: 0}
            real = {1}
            for pid in range(2, r.randint(4, 14)):
                parents[pid], start[pid] = r.choice([*start, 77]), r.randint(1, 300)  # 77 is a dead parent; an older child kept a reused number
                if parents[pid] in real and start[pid] >= start[parents[pid]]: real.add(pid)
            kernel = SimpleNamespace(OpenProcess=lambda _a, _i, pid: pid, CloseHandle=lambda _h: True)
            with mock.patch.object(st, "_windows_process_api", lambda: kernel), mock.patch.object(st, "_windows_process_parents", lambda: dict(parents)), mock.patch.object(st, "_process_start_time", lambda _k, h: start[h]):
                got = st._grass_windows_descendant_handles(1)[1]
            with self.subTest(seed=SEED, i=i, parents=parents, start=start): self.assertEqual(sorted(real - {1}), sorted(got))

class FomodFileStates(unittest.TestCase):
    def test_every_file_is_in_exactly_one_state_and_groups_follow_boolean_logic(self):
        import xml.etree.ElementTree as ET
        r = rng("FOMOD")
        state = {f"p{n}.esp": s for n, s in enumerate(("Active", "Inactive", "Missing"))}
        active = lambda f: state[f] == "Active"
        installed = lambda f: state[f] != "Missing"
        def build(depth):
            if depth == 0 or r.random() < 0.3:
                if r.random() < 0.3: return f'<flagDependency flag="{(f := r.choice("ab"))}" value="{(v := r.choice("01"))}"/>', {"a": "1"}.get(f, "") == v
                f = r.choice(sorted(state))
                want = r.choice(("Active", "Inactive", "Missing"))
                return f'<fileDependency file="{f}" state="{want}"/>', state[f] == want
            op = r.choice(("And", "Or"))
            kids = [build(depth - 1) for _ in range(r.randint(1, 3))]
            tag = r.choice(("dependencies", "compositeDependency"))
            return f'<{tag} operator="{op}">{"".join(k for k, _ in kids)}</{tag}>', (any if op == "Or" else all)(v for _, v in kids)
        for i in range(300):
            xml, want = build(3)
            with self.subTest(seed=SEED, i=i, xml=xml): self.assertIs(want, modops._fomod_deps(ET.fromstring(f"<dependencies>{xml}</dependencies>"), {"a": "1"}, active, installed))
            if "Inactive" not in xml and "Missing" not in xml: self.assertIs(want, modops._fomod_deps(ET.fromstring(f"<moduleDependencies><dependencies>{xml}</dependencies></moduleDependencies>"), {"a": "1"}, active))
    def test_any_declared_and_real_encoding_gives_the_same_text(self):
        r = rng("FOMODXML")
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "ModuleConfig.xml"
            for i in range(120):
                real = r.choice(("utf-8", "utf-8-sig", "utf-16", "utf-16-le", "utf-16-be", "cp1252"))
                declared = r.choice(("", "utf-8", "UTF-16", "windows-1252", "no-such-codec"))
                name = "Caf\u00e9 " + ("" if real == "cp1252" else r.choice(("", "\u4e2d\u6587"))) + word(r)
                xml = (f'<?xml version="1.0" encoding="{declared}"?>' if declared else "") + f"<config><moduleName>{name}</moduleName></config>"
                if real == "cp1252" and declared == "UTF-16": continue  # no reader can tell these apart
                p.write_bytes(xml.encode(real))
                with self.subTest(seed=SEED, i=i, real=real, declared=declared): self.assertEqual(name, modops.read_fomod_xml(p).findtext("moduleName"))
                evil = r.choice((xml[:-r.randint(1, 9)], '<!DOCTYPE l [<!ENTITY a "x">]>' + xml.split("?>")[-1], ""))
                p.write_bytes(evil.encode("utf-8" if real == "cp1252" else real))
                with self.subTest(seed=SEED, i=i, evil=evil), self.assertRaises(modops.ModopsError): modops.read_fomod_xml(p)

class ArchiveFolderCase(unittest.TestCase):
    def test_folders_merge_across_case_and_colliding_files_are_refused(self):
        r = rng("ARCHIVE")
        for i in range(30):
            rows = {}
            for n in range(r.randint(1, 8)): rows["/".join(mix(r, r.choice(("meshes", "textures", "armor"))) for _ in range(r.randint(1, 3))) + f"/f{r.randint(0, 5)}.nif"] = str(n)
            clash = len({k.casefold() for k in rows}) != len(rows)
            with tempfile.TemporaryDirectory() as t, self.subTest(seed=SEED, i=i, rows=rows):
                with zipfile.ZipFile(Path(t) / "a.zip", "w") as z:
                    for name, text in rows.items(): z.writestr(name, text)
                if clash: self.assertRaises(modops.ModopsError, modops.extract, Path(t) / "a.zip", Path(t) / "out")
                else:
                    modops.extract(Path(t) / "a.zip", Path(t) / "out")
                    got = {p.relative_to(Path(t) / "out").as_posix(): p for p in (Path(t) / "out").rglob("*")}
                    self.assertEqual({k.casefold(): v for k, v in rows.items()}, {k.casefold(): p.read_text() for k, p in got.items() if p.is_file()})
                    self.assertEqual(len(got), len({k.casefold() for k in got}))
                    options = [Path(t) / "o0", Path(t) / "o1"]  # the same files spread over two FOMOD option folders
                    for name, text in rows.items(): put(options[r.randint(0, 1)] / name, text)
                    modops._copy_payloads([(o, Path(t) / "in") for o in options if o.is_dir()], Path(t) / "in")
                    self.assertEqual({k.casefold(): v for k, v in rows.items()}, {p.relative_to(Path(t) / "in").as_posix().casefold(): p.read_text() for p in (Path(t) / "in").rglob("*") if p.is_file()})

class WinnerIsIndependentOfReadOrder(unittest.TestCase):
    def test_race_and_head_parts_come_from_the_last_plugin_in_the_load_order(self):
        r = rng("HEADS")
        with tempfile.TemporaryDirectory() as t:
            for i in range(40):
                order = [f"m{n}.esm" for n in range(r.randint(2, 4))]
                paths = {}
                want = {}
                for n, name in enumerate(order):  # every later plugin overrides records of m0
                    masters = order[:1] if n else ()
                    recs = []
                    races = []
                    for part in (1, 2, 3):
                        if n == 0 or r.random() < 0.6:
                            kind = r.randint(1, 6)
                            extra = r.choice((1, 2, 3))
                            recs.append(record("HDPT", part, [sub("PNAM", U32(kind)), sub("HNAM", U32(extra))]))
                            want[part] = (kind, (f"m0.esm:{extra:06x}",))
                    if n == 0 or r.random() < 0.6:
                        head = r.choice((1, 2, 3))
                        races.append(record("RACE", 9, [sub("NAM0", b""), sub("MNAM", b""), sub("HEAD", U32(head))]))
                        want["race"] = [f"m0.esm:{head:06x}"]
                    paths[name] = put(Path(t) / str(i) / name, plugin_bytes([group("HDPT", b"".join(recs)), group("RACE", b"".join(races))], masters=masters))
                heads = vfs.HeadTables(paths, order)
                for name in r.sample(order, len(order)): heads._load(name)
                norm = lambda ref: ref.casefold()
                with self.subTest(seed=SEED, i=i):
                    key = next(iter(heads.races))
                    self.assertEqual([x[-6:] for x in want["race"]], [x[-6:].casefold() for x in heads.race_defaults(key, False)])
                    for ref in heads.defined: self.assertEqual((want[int(ref[-6:], 16)][0], [x[-6:] for x in want[int(ref[-6:], 16)][1]]), (heads.head_type(ref), [x[-6:].casefold() for x in heads.extra_parts(ref)]))

class MergesLoseNothing(unittest.TestCase):
    def test_three_way_list_merge_equals_the_set_oracle(self):
        r = rng("MERGE")
        for i in range(400):
            pick = lambda: [(k, r.randint(0, 2)) for k in r.sample("abcdefg", r.randint(0, 6))]
            base = pick()
            win = pick()
            lose = pick()
            add, remove, change, ordered = (r.random() < 0.5 for _ in range(4))
            got = cp.merge_items(win, base, lose, add=add, remove=remove, change=change, ordered=ordered)
            b, w, l = map(dict, (base, win, lose))
            want = {k: (l[k] if change and k in b and k in l and l[k] != b[k] else v) for k, v in w.items() if not (remove and k in b and k not in l)}
            want |= {k: v for k, v in l.items() if add and k not in b and k not in want}
            with self.subTest(seed=SEED, i=i, base=base, win=win, lose=lose, flags=(add, remove, change, ordered)):
                self.assertEqual(((want, len(got)), got),
                    ((dict(got), len(dict(got))), cp.merge_items(got, base, lose, add=add, remove=remove, change=change, ordered=ordered)))

class PassNeedsEveryPieceOfEvidence(unittest.TestCase):
    def test_removing_or_failing_any_evidence_never_leaves_a_pass(self):
        r = rng("PROOF")
        frames = lambda: {"frames": 900, "seconds": 60.0, "median_fps": float(r.randint(40, 200)), "p1_low_fps": float(r.randint(31, 39)), "avg_fps": float(r.randint(40, 200)), "max_frame_ms": float(r.randint(5, 90))}
        for i in range(200):
            fg = r.choice((True, False, None))
            mon = SimpleNamespace(baseline_mib=1000, peak_mib=1000 + r.randint(0, 20000), samples=9)
            good = {"combat_qa": {"status": "PASS"}, "perf": cq.evaluate_perf(frames(), mon, None, fg), "face_discoloration_fix": {"status": "PASS"}}
            with self.subTest(seed=SEED, i=i):
                self.assertIsNone(cq.world_gate(good))
                key = r.choice(sorted(good))
                for bad in (None, {}, {"status": r.choice((None, "UNVERIFIED", "FAIL", "pass", True))}): self.assertTrue(cq.world_gate({**good, key: bad}), (key, bad))
                self.assertTrue(
                    (cq.world_gate({k: v for k, v in good.items() if k != key}))
                    and (cq.world_gate(good, combat_vision={'tpose-midswing': {'status': 'FAIL'}}))
                )
                f = frames()
                for hurt in ({"frames": 0}, {"seconds": 0.5}, {"median_fps": 1.0}, {"avg_fps": 1.0, "p1_low_fps": 1.0}, {"avg_fps": 1.0, "max_frame_ms": 9999.0}): self.assertNotEqual("PASS", cq.evaluate_perf({**f, **hurt}, mon, None, fg)["status"], hurt)
                self.assertNotEqual("PASS", cq.evaluate_perf(f, SimpleNamespace(baseline_mib=None, peak_mib=5, samples=0), None, fg)["status"])
                self.assertNotEqual("PASS", cq.merge_vista(cq.evaluate_perf(f, mon, None, fg), cq.evaluate_vista_perf(f, None, fg))["status"])

class FingerprintsFollowOnlyMeaning(FakeMO2, unittest.TestCase):
    GRASS = {"backend": "fasterngio", "version": "1.6", "worlds": ["all"]}
    def test_random_edits_move_exactly_the_receipts_that_depend_on_them(self):
        r, mods, prof = rng("PRINT"), self.mo2 / "mods", self.ctx.profile_dir
        plug = lambda n, *changed: plugin_bytes([group("STAT", b"".join(record("STAT", form, [sub("EDID", b"Rock%03d\0" % n)]) for form in (*changed, 0x01000800)))], masters=("Skyrim.esm",))
        for mod, rel, raw in (("Land", "Land.esp", plug(0, 0x900)), ("Land", "meshes/tree.nif", b"T" * 99), ("Armour", "Armour.esp", plug(1, 0x900)), ("Armour", "meshes/armor/x.nif", b"A" * 99), ("ModOps - CHT Fill", "ModOps - CHT Fill.esp", plug(2)),
                              ("PGPatcher Output", "meshes/big.nif", b"B" * 70000), ("Off", "Off.esp", plug(3)),
                              ("ModOps - Conflict Patch", "ModOps - Conflict Patch.esp", plug(4)), ("ModOps - Cleaned Plugins", "Clean.esm", plug(5)), ("DynDOLOD Output", "DynDOLOD.esp", plug(6))): put(mods / mod / rel, raw)
        for name in ("Skyrim.esm", "ccTest.esl"): put(self.game / "Data" / name, plug(9))
        put(self.game / "Skyrim.ccc", "CCTEST.esl\nccGone.esl\n")
        plugins, base, fade = ["Land.esp", "Armour.esp", "Clean.esm", "ModOps - Conflict Patch.esp", "ModOps - CHT Fill.esp"], [*modops.BASE_MASTERS, "ccTest.esl"], ["7000"]
        self.profile_files(modlist="+DynDOLOD Output\n+ModOps - Conflict Patch\n+ModOps - Cleaned Plugins\n+PGPatcher Output\n+ModOps - CHT Fill\n+Armour\n+Land\n-Off\n", plugins="".join(f"*{p}\n" for p in base + plugins))
        ini = lambda key="iMaxGrassTypesPerTexure", v="2", note="": put(self.ini / "Skyrim.ini", f"[Grass]\n{note}{key}={v}\nfGrassStartFadeDistance={fade[0]}\n")
        ini()
        clock = [1_700_000_000]
        def flip(rel):
            p = mods / rel
            raw = bytearray(p.read_bytes())
            raw[-2] ^= 1  # same size, new bytes
            p.write_bytes(raw)
            stamp(p)
        def stamp(p): clock[0] += 5; os.utime(p, (clock[0], clock[0]))
        def swap(): a, b = map(plugins.index, ("Land.esp", "Armour.esp")); plugins[a], plugins[b] = plugins[b], plugins[a]; self.profile_files(plugins="".join(f"*{p}\n" for p in base + plugins))
        def stranger(): plugins.insert(2 * (plugins[0] == "Clean.esm"), plugins.pop(plugins.index("Clean.esm"))); self.profile_files(plugins="".join(f"*{p}\n" for p in base + plugins))
        def refade(): fade[0] = str(int(fade[0]) + 1); ini(v=grass_v[0])
        def regrass(): grass_v[0] = str(int(grass_v[0]) + 1); ini(v=grass_v[0])
        grass_v = ["2"]
        ops = {"touch": (lambda: [stamp(p) for p in mods.rglob("*") if p.is_file()], ""), "translation": (lambda: flip("ModOps - CHT Fill/ModOps - CHT Fill.esp"), ""), "land": (lambda: flip("Land/Land.esp"), "lod grass loot"),
               "patch": (lambda: flip("ModOps - Conflict Patch/ModOps - Conflict Patch.esp"), ""), "moved ground": (lambda: put(prof / "modops-conflict-patch.json", json.dumps({"world": {"ground_moved": word(r, 9)}})), "lod grass"), "LOD output": (lambda: flip("DynDOLOD Output/DynDOLOD.esp"), ""), "cleaned": (lambda: flip("ModOps - Cleaned Plugins/Clean.esm"), "lod grass loot"),
               "tree": (lambda: flip("Land/meshes/tree.nif"), "grass"), "worn": (lambda: flip("Armour/meshes/armor/x.nif"), ""), "patched mesh": (lambda: flip("PGPatcher Output/meshes/big.nif"), ""), "disabled mod": (lambda: flip("Off/Off.esp"), ""),
               "order of two that change one record": (swap, "lod grass loot"), "order of strangers": (stranger, "loot"), "fade": (refade, ""), "grass ini": (regrass, "grass"), "ini comment": (lambda: ini(v=grass_v[0], note="; " + word(r) + "\n"), ""),
               "MO2 drops the base rows and keeps an inactive one": (lambda: self.profile_files(plugins="".join(f"*{p}\n" for p in plugins) + "# note\nGhost.esp\n"), "")}
        prints = {"lod": lambda: ag.lod_fingerprint(self.ctx, {}), "grass": lambda: st._grass_inputs(self.ctx, self.GRASS)[0], "loot": lambda: st.loot_reuse(self.ctx)[1]["fingerprint"]}
        before = {k: f() for k, f in prints.items()}
        for i in range(45):
            name = r.choice(sorted(ops))
            ops[name][0]()
            now = {k: f() for k, f in prints.items()}
            with self.subTest(seed=SEED, i=i, op=name): self.assertEqual(ops[name][1].split(), [k for k in ("lod", "grass", "loot")[:2 if "MO2" in name else 3] if now[k] != before[k]])  # go writes the base rows back before LOOT
            if "MO2" in name: self.profile_files(plugins="".join(f"*{p}\n" for p in base + plugins))
            else: before = now

class MergedLeveledListsKeepTheirWeights(unittest.TestCase):
    def test_every_new_entry_keeps_the_count_its_author_gave_it(self):
        r = rng("LEVELED")
        for i in range(200):
            names, key = [f"m{n}.esp" for n in range(r.randint(3, 5))], ("m0.esp", 0x800)
            new = lambda n: [[(f"m{n}.esp", 0x900 + r.randint(0, 2)), r.randint(1, 2), 1, None, (0, 0, 0)] for _ in range(r.randint(0, 5))]
            base = [[("m0.esp", 0x900 + k), 1, 1, None, (0, 0, 0)] for k in range(2)]
            lists = {n: base + (new(k) if k else []) for k, n in enumerate(names)}
            rec = lambda rows: {"type": b"LVLI", "flags": 0, "subs": [], "entries": rows, "lvlg": None, "problems": []}
            got = lv.analyse(names, {n: {"path": n, "name": n} for n in names}, reader=lambda n: {"masters": ["m0.esp"], "lists": {key: rec(lists[n])}, "errors": []})
            count = lambda rows: collections.Counter(map(lv._entry_key, rows))
            want = sum((count(lists[n][2:]) for n in names[1:]), count(base))
            with self.subTest(seed=SEED, i=i, lists=lists): self.assertEqual(want, count(got["plan"][0]["entries"]) if got["plan"] else count(lists[names[-1]]))

class HungToolIsToldFromASlowOne(unittest.TestCase):
    def test_only_a_stretch_without_new_files_counts_as_a_stall(self):
        r = rng("STALL")
        for i in range(60):
            clock, files, plan, limit = [0.0], [0], [r.choice((0, 0, 1, 5)) for _ in range(80)], r.randint(300, 2400)
            def communicate(timeout):
                clock[0] += timeout
                files[0] += plan[min(int(clock[0] // 30), 79)]
                raise subprocess.TimeoutExpired("tool", timeout)
            with mock.patch.object(st.time, "monotonic", lambda: clock[0]), mock.patch.object(st.os, "walk", lambda _d: [("", [], range(files[0]))]), self.subTest(seed=SEED, i=i, limit=limit, plan=plan):
                try: st._grass_wait(SimpleNamespace(communicate=communicate), "out", limit)
                except st._GrassStall: stalled = True
                except subprocess.TimeoutExpired: stalled = False
                quiet = lambda k: k - max([j for j in range(1, k + 1) if plan[min(j, 79)]] or [1])  # polls since the last new file
                hangs = lambda k: quiet(k) >= (4 if any(plan[1:k + 1]) else 10)  # noqa: B023  a start may take long, a pause after the first file may not
                end = int(clock[0] // 30)
                self.assertEqual((stalled, (stalled, False)), (clock[0] < limit, (hangs(end), any(map(hangs, range(1, end))))))
        with self.assertRaises(subprocess.TimeoutExpired) as late: st._grass_wait(SimpleNamespace(communicate=lambda timeout: self.fail() if timeout < 500 else (_ for _ in ()).throw(subprocess.TimeoutExpired("tool", timeout))), None, st.time.monotonic() + 600)  # nothing to count: one wait to the deadline
        self.assertGreater(late.exception.timeout, 500)
        self.assertEqual("log", st._grass_wait(SimpleNamespace(communicate=lambda timeout: ("log", None)), "out", st.time.monotonic() + 9))

class ActionPassMeansTheActionsHappened(unittest.TestCase):
    def test_random_lost_inputs_and_late_states_never_give_a_false_pass(self):
        r = rng("ACTIONS")
        for i in range(40):
            lost = r.randint(0, 3) if i % 2 else None  # odd rounds lose only the sheathe key; two losses are retried
            drop, seen, did = {("R", 2 + k) for k in range(lost)} if lost is not None else {(n, k) for n in ("R", "F", "left", "right") for k in range(1, 6) if r.random() < 0.12}, collections.Counter(), collections.Counter()
            off = [(a, a + r.uniform(0.5, 6)) for a in (r.uniform(2, 60) for _ in range(r.randint(0, 2)))] if lost is None else []
            class Outage(_aq.PollingBridge):
                on = True
                def request(s, command, **kw):
                    reply = super().request(command, **kw)
                    s.on = not any(a <= s.clock.monotonic() < b for a, b in off)
                    return reply if s.on else {**reply, **dict.fromkeys(("jump_input_enabled", "ready_weapon_input_enabled", "sprint_input_enabled"), False)}
            class Lossy(_aq.Sender):
                def key(s, name, ms=80, *, during=None):
                    seen[name] += 1
                    if not s.bridge.on: did["blind"] += 1
                    if (name, seen[name]) in drop: return s.action(name, ms, during)
                    if name == "R": did["sheathe" if s.bridge.state["weapon_drawn"] else "draw"] += 1
                    super().key(name, ms, during=during)
                def button(s, name, ms, *, during=None):
                    seen[name] += 1
                    if (name, seen[name]) in drop: return s.action(name, ms, during)
                    did[name if name == "left" else "cast" if s.bridge.state["flames_left"] else "block"] += 1
                    super().button(name, ms, during=during)
            with mock.patch.object(_aq, "Sender", Lossy): res, _snd, br = _aq.ActionQAOffline().run_actions(bridge_factory=Outage)
            with self.subTest(seed=SEED, i=i, drop=sorted(drop), off=off, did=dict(did)):
                self.assertEqual(0, did["blind"])
                if lost is not None: self.assertEqual("PASS" if lost < 3 else "UNVERIFIED", res["status"], res.get("reason"))
                if res["status"] == "PASS": self.assertTrue(all(did[k] for k in ("draw", "sheathe", "block", "cast")) and did["left"] >= 2 and not br.state["weapon_drawn"], did)
                else: self.assertTrue(res["status"] == "UNVERIFIED" and (drop or off) and res["failed_group"], res.get("reason"))
                self.assertLessEqual(res["elapsed_s"], wq.ACTION_QA_BUDGET_S + 5)
    def test_a_state_left_over_from_before_the_click_is_not_evidence(self):
        r = rng("ATTACK")
        for i in range(300):
            power = r.random() < 0.5
            key = "power_attack_events" if power else "attack_events"
            base, now = ({key: r.choice((None, 0, 3, 9)), "attack_state": r.choice((None, 0, 1, 2))} for _ in range(2))
            fresh = type(now[key]) is int and now[key] > (base[key] or 0) or base["attack_state"] == 0 and (now["attack_state"] or 0) > 0
            with self.subTest(seed=SEED, i=i, base=base, now=now): self.assertIs(bool(fresh), wq.qa_attack_evidence(power, base, now))

class HarvestedTranslationBelongsToItsRecord(unittest.TestCase):
    def test_only_a_clean_chinese_text_of_the_same_record_is_taken(self):
        r = rng("HARVEST")
        words = {"CHT": "\u9435\u528d\u8207\u76fe\u724c", "KANA": "\u9244\u306e\u5263\u3068\u76fe", "EN": "Iron Sword"}
        clean = 0
        for i in range(300):
            kind, same, digits, holder = r.choice(sorted(words)), r.random() < 0.7, r.choice(("5", "5", "6")), r.choice(("%s", "%s", "%d"))
            field = ("a.esp", 0x800, "FULL", 0)
            old = {"name": "A.esp", "mod": "Old CHT", "priority": 2, "cht": 9, "en": 0, "texts": {field: ("EN" if kind == "EN" else "JP" if kind == "KANA" else "CHT", f"{words[kind]} {digits} {holder}")}, "meta": {field: ("WEAP", "Iron" if same else r.choice(("Steel", None)))}}
            if kind == "KANA": old["texts"][field] = ("CHT", old["texts"][field][1])  # a classifier slip must still be caught
            base = {"name": "A.esp", "mod": "Base", "priority": 1, "cht": 0, "en": 9, "texts": {field: ("EN", "Iron Sword 5 %s")}, "meta": {field: ("WEAP", "Iron")}}
            got = tr.harvest_positional(SimpleNamespace(cache={"copies": {"a.esp": [base, old]}}))
            good = kind == "CHT" and same and digits == "5" and holder == "%s"
            clean += good
            with self.subTest(seed=SEED, i=i, old=old): self.assertEqual({("a.esp", "WEAP", *field): ("Iron Sword 5 %s", old["texts"][field][1])} if good else {}, got)
        self.assertGreater(clean, 20)

class TemporaryProfileEditsAreAlwaysUndone(unittest.TestCase):
    def test_hidden_outputs_come_back_byte_for_byte_after_any_exit(self):
        r = rng("HIDE")
        for i in range(30):
            with tempfile.TemporaryDirectory() as t, self.subTest(seed=SEED, i=i):
                p = Path(t)
                nl = r.choice(("\n", "\r\n"))
                mods = [r.choice("+-") + n for n in r.sample(["DynDOLOD Output", "dyndolod output - old", "TexGen Output", "Lux", "SkyUI", "DynDOLOD Output X"], r.randint(1, 6))]
                files = {"modlist.txt": mods, "plugins.txt": [r.choice(("*", "")) + n for n in ("Lux.esp", "Fill.esp")], "loadorder.txt": ["Lux.esp", "Fill.esp"]}
                for name, rows in files.items(): (p / name).write_bytes((r.choice(("", "\ufeff")) + nl.join(rows) + nl).encode("utf-8"))
                dep = put(p / "mods/Fill/Fill.esp", b"plugin")
                before = {q: q.read_bytes() for q in p.rglob("*") if q.is_file()}
                boom = r.choice((None, OSError, KeyboardInterrupt, gr.AutogenError))
                with contextlib.suppress(*((boom,) if boom else ())), ag.LodOutputsHidden(p, ["DynDOLOD Output", "TexGen Output"], [dep]) as box:
                    self.assertEqual([m[1:] for m in mods if m[0] == "+" and any(lod._matches(m[1:], b) for b in box.bases)], box.hidden)
                    rows = (p / "modlist.txt").read_text("utf-8-sig").splitlines()
                    self.assertFalse(dep.exists() or any(x[0] == "+" and any(lod._matches(x[1:], b) for b in ("DynDOLOD Output", "TexGen Output")) for x in rows) or "*Fill.esp" in (p / "plugins.txt").read_text("utf-8-sig"))
                    if boom: raise boom("stop")
                self.assertEqual(before, {q: q.read_bytes() for q in p.rglob("*") if q.is_file()})

"""W20 W4-CAT: one mod list for every PC, this PC's changes beside it, and Nexus Premium downloads. Offline, all replies are fakes."""
import contextlib, copy, hashlib, io, json, random, struct, unittest, urllib.error
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from fixture import FakeMO2, modops
import modops_catalog as cat, modops_nexus_api as nx
SHIPPED = {"schema": "s", "profile": "p", "scale": {"size": 1000, "tier_status": {"1500": "VERIFIED"}}, "stability_baseline": [], "patches": [], "entries": []}

def plugin(*masters):
    body = b"".join(b"MAST" + struct.pack("<H", len(m) + 1) + m.encode() + b"\0" for m in masters)
    return b"TES4" + struct.pack("<I", len(body)) + bytes(16) + body

def rows(rng, count, start=0):
    out = [{"name": f"M{i:05}", "enabled": rng.random() < .9, "kind": rng.choice(("nexus", "github")), "modid": i + 1, "fileid": rng.randint(1, 99), "requires": [],
            "patch_for": [], "plugins": [], "priority": i - start} for i in range(start, start + count)]
    for r in out:
        if r["enabled"] and rng.random() < .3 and (on := [x["name"] for x in out[:r["priority"]] if x["enabled"]]): r["requires"] = [rng.choice(on)]
    return out

class TwoFiles(unittest.TestCase):
    def test_shipped_list_plus_changes_is_the_list_and_survives_a_new_shipped_list(self):
        for seed in range(60):
            rng = random.Random(seed)
            ship = {**SHIPPED, "entries": rows(rng, 30)}
            mine = [dict(r) for r in ship["entries"] if rng.random() < .95]
            for r in mine:
                if rng.random() < .2: r.update(rng.choice(({"enabled": False}, {"fileid": 200}, {"fileid": 0}, {"exclude_files": ["x"]})))
            for r in rows(rng, 5, 500): mine.insert(rng.randrange(len(mine)), {**r, "requires": []})
            mine = {**ship, "patches": ["own"], "entries": [{**r, "priority": i} for i, r in enumerate(mine)]}
            changes = json.loads(json.dumps(cat.changes_of(mine, ship)))
            bare = lambda c: [{k: v for k, v in r.items() if k != "priority"} for r in cat.in_order(c["entries"])]
            with self.subTest(seed=seed): self.assertEqual((bare(mine), ["own"]), (bare(got := cat.merged(ship, changes)), got["patches"]))
            new = {**ship, "entries": [{**r, "fileid": 150, "priority": r["priority"] + 7} for r in ship["entries"]] + rows(rng, 3, 900)}
            now, had = {r["name"]: r for r in cat.merged(new, changes)["entries"]}, {r["name"]: r for r in mine["entries"]}
            for name, row in now.items():
                own = had.get(name)
                with self.subTest(seed=seed, name=name):
                    if name.startswith("M005"): self.assertEqual(own["fileid"], row["fileid"])
                    elif own: self.assertEqual((own["enabled"], max(150, own["fileid"])), (row["enabled"], row["fileid"]))
                    else: self.assertTrue(name.startswith("M009"))

class CatalogueOnThisPC(FakeMO2, unittest.TestCase):
    def test_every_size_of_the_shipped_list_installs_on_a_pc_that_tested_none(self):
        self.ctx.catalogue = cat.REPO
        for size in (1000, 1500, 2000, 2500, 3000, 4000, 5000):
            self.ctx.size = size
            with self.subTest(size=size), contextlib.redirect_stdout(io.StringIO()): modops.enforce_install_budget(self.ctx, modops.read_catalogue(self.ctx))
    def test_changes_live_beside_mo2_and_the_shipped_file_is_never_written(self):
        (self.mo2 / "ModOrganizer.exe").write_bytes(b"x")
        repo, settings = self.base / "shipped.json", {"mo2_root": str(self.mo2)}
        modops.write_catalogue(repo, {**SHIPPED, "entries": rows(random.Random(1), 9)})
        with mock.patch.object(cat, "REPO", repo.resolve()):
            path = cat.own_list(repo, self.mo2, settings)
            before, first = repo.read_bytes(), path.read_bytes()
            self.assertEqual(self.mo2 / "modops", path.parent)
            mine = modops.load_json(path)
            mine["entries"].append({"name": "Mine", "kind": "nexus", "enabled": True, "priority": 99})
            modops.write_catalogue(path, mine)
            path.write_bytes(first)  # a rollback that does not go through write_catalogue
            cat.own_list(repo, self.mo2, settings)
            self.assertEqual({}, modops.load_json(path.with_name(cat.CHANGES))["changes"]["rows"])
            modops.write_catalogue(path, mine)
            self.assertEqual(before, repo.read_bytes())
            modops.write_catalogue(repo, {**SHIPPED, "entries": rows(random.Random(1), 12)})
            self.assertLessEqual({"Mine", "M00011"}, {e["name"] for e in modops.load_json(cat.own_list(repo, self.mo2, settings))["entries"]})

    def test_a_mod_leaves_the_list_only_when_all_its_plugins_need_a_missing_creation(self):
        for name, files in (("All", {"a.esp": plugin("Skyrim.esm", "ccBGSSSE001-Fish.esm")}), ("Some", {"a.esp": plugin("ccBGSSSE001-Fish.esm"), "b.esp": plugin("Skyrim.esm")})):
            (folder := self.mo2 / "mods" / name).mkdir(parents=True)
            for n, raw in files.items(): (folder / n).write_bytes(raw)
        need = {n: cat.game_files(self.mo2 / "mods" / n) for n in ("All", "Some")}
        self.assertEqual({"All": ["ccbgssse001-fish.esm"], "Some": []}, need)
        self.catalog([self.entry(n, kind="local", priority=i, game_files=f) for i, (n, f) in enumerate(need.items())] + [self.entry("Child", kind="local", priority=5, requires=["All"])])
        (data := self.ctx.game / "Data").mkdir(parents=True, exist_ok=True)
        read = lambda: [e["name"] for e in modops.read_catalogue(self.ctx)]
        self.assertEqual(["All", "Some", "Child"], read())  # not a real game folder: no answer
        (self.ctx.game / "Skyrim.ccc").write_text("ccBGSSSE001-Fish.esm\n", encoding="utf-8")
        self.assertEqual(["Some"], read())
        (data / "ccBGSSSE001-Fish.esm").write_bytes(b"x")
        self.assertEqual(["All", "Some", "Child"], read())

class OwnerInMO2(FakeMO2, unittest.TestCase):
    def run_go(self, body=lambda: None):  # as main() does it: look at MO2, work, leave a record
        cat.owner_switches(self.ctx)
        with contextlib.redirect_stdout(io.StringIO()): modops.write_profile(self.ctx, modops.read_catalogue(self.ctx))
        body()
        cat.seal(self.ctx, True)
        return [r for r in modops.read_modlist_lines(self.ctx.profile_dir)]
    def test_what_the_owner_did_in_mo2_is_still_there_after_every_go(self):
        lists, mods = self.ctx.profile_dir, self.mo2 / "mods"
        write = lambda rows: (lists / "modlist.txt").write_text("# This file was automatically generated by Mod Organizer.\n" + "\n".join(rows) + "\n", encoding="utf-8")
        put = lambda name, raw=None: (mods / name).mkdir() or raw and (mods / name / f"{name}.esp").write_bytes(raw)
        ours = [f"Listed {i}" for i in range(12)]
        for i, n in enumerate(ours): put(n, plugin("Skyrim.esm") if i % 3 == 0 else None)
        self.catalog([self.entry(n, priority=i, requires=[ours[i - 1]] if i % 4 == 1 else []) for i, n in enumerate(ours)])
        self.ctx.lang = "en"
        (self.game / "Data" / "Skyrim.esm").write_bytes(plugin())
        put("Listed 3 0.9.1")
        lists.mkdir(parents=True, exist_ok=True)
        write(["+Listed 3 0.9.1"])  # an old version from before the record existed is not the owner's
        rows, own, off = self.run_go(), [], set()
        plain = [r for r in rows if not r.endswith("_separator")]
        self.assertEqual(sorted("+" + n for n in ours), sorted(plain))
        rng = random.Random(7)
        for turn in range(12):
            for _ in range(rng.randint(0, 2)):
                sep = rng.random() < .3
                put(name := f"Mine {len(own)}{'_separator' if sep else ''}", None if sep else plugin("Skyrim.esm"))
                own.append(name)
                rows.insert(rng.randint(0, len(rows)), ("-" if sep else "+") + name)
            for i, r in enumerate(rows):
                if rng.random() < .1 and not r.endswith("_separator"):
                    rows[i] = ("-" if r[0] == "+" else "+") + r[1:]
                    if r[1:] in ours: (off.discard if r[0] == "-" else off.add)(r[1:])
            write(rows)
            theirs, crash = [r for r in rows if r[1:] in own], rng.choice(ours)
            names = [f"{r[1:]}.esp" for r in theirs if r[0] == "+"]
            rng.shuffle(names)
            ticks = [rng.choice(("*", "*", "")) + n for n in names]
            kept = [l for l in (lists / "plugins.txt").read_text(encoding="utf-8").splitlines() if "Mine" not in l]
            (lists / "plugins.txt").write_text("\n".join([*kept, *ticks]) + "\n", encoding="utf-8")
            def ours_off():  # the run itself switches a mod off, as after a crash
                now = [("-" if r[1:] == crash else r[0]) + r[1:] for r in modops.read_modlist_lines(lists)]
                write(now)
            rows = self.run_go(ours_off if turn % 3 == 0 else lambda: None)
            with self.subTest(turn=turn):
                self.assertEqual(theirs, [r for r in rows if r[1:] in own])
                self.assertEqual(off, {e["name"] for e in modops.load_json(self.ctx.catalogue)["entries"] if e.get("owner_off")})
                if turn % 3: self.assertEqual({n: "-" if n in off else "+" for n in ours}, {r[1:]: r[0] for r in rows if r[1:] in ours})
                self.assertEqual([r[1:] for r in plain], [r[1:] for r in rows if r[1:] in ours])  # our own order
                self.assertEqual(ticks, [l for l in (lists / "plugins.txt").read_text(encoding="utf-8").splitlines() if "Mine" in l])

class Export(unittest.TestCase):
    def test_levels_hold_what_they_say_and_the_export_is_a_fixed_point_without_private_text(self):
        rng = random.Random(3)
        live = rows(rng, 2900) + [{"name": "Only here", "enabled": True, "kind": "local"}, {"name": "Folder", "enabled": True, "kind": "local", "why": "added by owner URL"},
                                 {"name": "Made", "enabled": True, "kind": "local", "generated_output": True}, {"name": "Tool", "enabled": True, "kind": "nexus", "modid": 777777},
                                 {"name": "Refits", "enabled": True, "kind": "nexus", "modid": 5, "generated_output": True}]
        live[0].update(enabled=False, exclude_reason="T16 2026-12-14 (T15 audit): too old. Owner decision: off.", archive_evidence="note")
        sync = {"obtain": {"Folder": {"kind": "nexus", "modid": 9999, "fileid": 1}}, "gone": {}, "tools": [777777], "votes": {str(i): rng.randint(0, 9) for i in range(3000)}}
        for r in live: r["requires"] = [n for n in r.get("requires") or () if n != live[0]["name"]]
        with mock.patch.object(cat, "smoke_names", lambda: frozenset()):
            made, left = cat.export({"entries": live}, copy.deepcopy(SHIPPED), sync)
            self.assertEqual((made, {}), cat.export(made, made, sync))
            with self.assertRaisesRegex(SystemExit, "Child needs only here"): cat.export({"entries": live + [{"name": "Child", "kind": "nexus", "requires": ["Only here"]}]}, SHIPPED, sync)
        on = {e["name"]: e for e in made["entries"] if e.get("enabled") is not False}
        self.assertEqual(({"Only here": "local"}, "too old."), (left, next(e for e in made["entries"] if e["name"] == "M00000")["exclude_reason"]))
        self.assertEqual(["nexus", "generated", "nexus"], [on[n]["kind"] for n in ("Folder", "Made", "Refits")])
        self.assertEqual([1000, 1500, 2000, 2500, len(on)], [sum(e["tier"] <= n for e in on.values()) for n in (1000, 1500, 2000, 2500, 3000)])
        self.assertEqual(1000, on["Tool"]["tier"])
        self.assertTrue(all(on[n]["tier"] <= e["tier"] for e in on.values() for n in e["requires"]))
        self.assertNotRegex(json.dumps(made), "owner|audit|archive_evidence|tier_status")

class GoneRepository(unittest.TestCase):
    def test_a_404_is_remembered_until_the_repository_answers_again(self):
        url, cache = "https://api.github.com/repos/a/b/releases/latest", nx.MetaCache(None)
        def ask(code):
            def fetch(headers, **kw):
                if code: raise urllib.error.HTTPError(url, code, "x", {}, None)
                return {}
            with mock.patch.object(nx, "GITHUB_ETAGS", cache), mock.patch.object(nx, "_gh_cli_token", lambda: ""), contextlib.suppress(urllib.error.HTTPError): nx.github_fetch(url, {}, fetch)
            return cache.get("gone:a/b")
        self.assertEqual([None, None, True, True, False], [ask(c) for c in (0, 500, 404, 403, 0)])

class Premium(FakeMO2, unittest.TestCase):
    def fetch(self, *, premium=True, body=b"mod", trouble=()):
        trouble, self.sent, self.slept = list(trouble), [], []
        def api(req):
            end = req.full_url.rsplit("/", 1)[-1]
            if end == "validate.json": return 200, {}, json.dumps({"is_premium": premium}).encode()
            if end == "download_link.json":
                if trouble and (hit := trouble.pop(0)): return hit
                return 200, {}, json.dumps([{"URI": "https://evil.example/x.7z"}, {"URI": "https://files.nexus-cdn.com/1/My mod.7z?md5=SECRET&expires=1"}]).encode()
            return 200, {}, json.dumps([{"mod": {"mod_id": 1}, "file_details": {"file_id": 2}}] if hashlib.md5(b"mod").hexdigest() in end else []).encode()
        opener = SimpleNamespace(open=lambda req, timeout: self.sent.append(req) or contextlib.closing(io.BytesIO(body)))
        clock = [0.0]
        br = nx.Breaker(clock=lambda: clock[0], sleep=lambda s: self.slept.append(s) or clock.__setitem__(0, clock[0] + s))
        with mock.patch.object(nx, "read_credential", lambda: nx.SecretBuffer(bytearray(b"K" * 40))), contextlib.redirect_stdout(out := io.StringIO()), contextlib.redirect_stderr(out):
            got = list(nx.premium_files(self.ctx, {(1, 2): {"name": "Mod"}}, breaker=br, transport=api, opener=opener))
        self.assertFalse([w for w in ("SECRET", "K" * 40) if w in out.getvalue()])
        self.assertFalse(any("apikey" in {k.lower() for k in {**r.headers, **r.unredirected_hdrs}} for r in self.sent))
        self.assertEqual([p.name for _, p, _ in got], [p.name for p in self.ctx.downloads.glob("*")])
        return [p.read_bytes() for _, p, _ in got]

    def test_only_a_premium_account_and_only_the_exact_file(self):
        self.ctx.downloads.mkdir(parents=True, exist_ok=True)
        for case, want in (({"premium": False}, []), ({"body": b"other"}, []), ({"trouble": [(403, {}, b"")] * 2}, []), ({}, [b"mod"])):
            with self.subTest(case=case): self.assertEqual(want, self.fetch(**case))

    def test_a_used_up_hour_is_waited_out(self):
        self.ctx.downloads.mkdir(parents=True, exist_ok=True)
        self.assertEqual(([b"mod"], [1800.0]), (self.fetch(trouble=[(429, {"Retry-After": "1800"}, b"")]), self.slept))

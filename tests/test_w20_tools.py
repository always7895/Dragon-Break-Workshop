"""W4-TOOLS: newer tool versions are taken, tried and given back without a person. Publishers, programs and folders are fakes."""
import base64, contextlib, copy, hashlib, io, itertools, shutil, subprocess, unittest, zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from fixture import FakeMO2, modops, put
import modops_rules, modops_selfupdate, modops_stability, modops_toolpins as pins
sha, git_sha = lambda data: hashlib.sha256(data).hexdigest(), lambda data: hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()
FLAGS = " ".join("--" + f for f in "data plugins out world reject placement game-ini-dir seasons write-empty-cells".split())
class Publisher(FakeMO2, unittest.TestCase):
    """GitHub with one release and one list head; every other tool is up to date."""
    def setUp(self):
        super().setUp()
        self.addCleanup(lambda: pins.apply(self.base / "nothing"))
        self.latest, self.said, self.threat, self.list_text = {s["repo"]: s["tag"] for s in pins.SOURCES.values() if "tag" in s}, None, None, b"plugins: []\n"
        self.commits = {s["repo"]: s["commit"] for s in pins.LISTS.values()}
        for target, name, value in ((modops, "github_latest", lambda repo: self.latest[repo]), (modops, "github_asset", self.asset), (modops, "request_json", self.api), (modops, "download_verified", self.download),
                                    (modops, "ensure_7zip", lambda ctx: None), (modops, "extract", lambda archive, out, _7z=None: zipfile.ZipFile(archive).extractall(out)), (modops_selfupdate, "defender_hit", lambda *a, **k: self.threat),
                                    (pins, "run_hidden", self.program), (pins, "is_pinned", lambda tid, digest: digest in pins.TOOL_PINS[tid]["sha256"]), (modops, "require_tool_dotnet", lambda *a: {"dotnet": "BUNDLED"}), (modops_rules, "pending", lambda ctx: self.due)): self.enterContext(mock.patch.object(target, name, value))
    def program(self, argv, **kw): return subprocess.CompletedProcess(argv, 0, (FLAGS if self.said is None else self.said).encode())
    def body(self, tag, exe): return f"{exe} {tag}".encode()
    def asset(self, repo, tag, name): return {"name": name, "sha256": sha(f"{repo} {tag} {name}".encode())}
    def download(self, url, path, expected):
        exe = next((e["exe"] for e in pins.REGISTRY.values() if (e["source"].get("repo") or "?") in url), "")
        with contextlib.closing(zipfile.ZipFile(io.BytesIO() if "raw." in url else put(path), "w")) as z: z.writestr("bin/" + exe, self.body(url.split("/")[-2], exe))
        return put(path, self.list_text) if "raw." in url else path
    def api(self, url, **kw):
        repo = "/".join(url.split("/")[4:6])
        if "/branches" in url: return [{"name": n, "commit": {"sha": c}} for n, c in (("v0.9", "old"), ("v0.29", self.commits[repo]), ("v9999.0", "too new for this LOOT"), ("test", "x"))]
        if "/contents" in url: return [{"name": Path(s["path"]).name, "sha": git_sha(self.list_text)} for s in pins.LISTS.values() if s["repo"] == repo]
        return {"content": base64.b64encode(self.list_text + self.damage).decode()}
    damage, due = b"", {}
    def quiet(self, fn, *a):
        with contextlib.redirect_stdout(io.StringIO()) as out: fn(self.ctx, *a)
        return out.getvalue()
    def ran(self, tid, reason="exe changed"): self.ctx._go_report = {"tools": {modops_rules.RULES[pins._rule(tid)]["label"]: [{"decision": "RAN", "reason": reason}]}}
    def test_every_source_is_taken_only_after_hash_scan_and_trial_and_the_real_run_decides(self):
        tools = [t for t in pins.SOURCES if t not in pins.LISTS and t != "sevenzip"]  # 7-Zip has no real run of its own: its trial is complete
        self.assertEqual({"fasterngio", "pandora", "loot", "pgpatcher", "xlodgen", "easynpc"}, set(tools))
        for tid, how in itertools.product(tools, ("good", "bad run", "virus", "silent")):
            if how == "silent" and not pins.manifest(pins.pin_id(tid)).get("trial"): continue
            with self.subTest(tool=tid, how=how):
                self.ctx._go_report, pid, repo, exe = {}, pins.pin_id(tid), pins.SOURCES[tid]["repo"], pins.REGISTRY[tid]["exe"]
                shutil.rmtree(self.ctx.tools, ignore_errors=True), pins.apply(self.ctx.tools)
                was = copy.deepcopy((pins.SOURCES[tid], pins.TOOL_PINS[pid]))
                before, self.latest[repo], self.threat, self.said = self.latest[repo], "v999.0", "virus" if how == "virus" else None, "" if how == "silent" else None
                self.quiet(pins.renew)
                if how in ("good", "bad run"):
                    self.assertEqual(({sha(self.body("v999.0", exe))}, "v999.0"), (set(pins.TOOL_PINS[pid]["sha256"]), pins.REGISTRY[tid]["source"]["tag"]))
                    self.assertEqual(self.body("v999.0", exe), modops.ensure_registry_tool(self.ctx, tid).read_bytes())
                    self.quiet(pins.settle)  # the tool did not run in this go: nothing is decided
                    self.assertTrue(pins._state(self.ctx.tools)["raised"][tid]["on_trial"])
                    self.ran(tid, "no PASS, no receipt" if (tid, how) == ("loot", "bad run") else "exe changed")
                    self.due = {pins._rule(tid): "still due"} if how == "bad run" or tid == "loot" else {}
                    self.quiet(pins.settle)
                kept = pins._state(self.ctx.tools)
                self.assertEqual((how == "good", how != "good"), (tid in kept["raised"], kept["refused"].get(tid) == ["v999.0"]))
                if how != "good":
                    self.assertEqual((was, []), ((pins.SOURCES[tid], pins.TOOL_PINS[pid]), list((self.ctx.tools / pid).glob("*/"))))
                    self.assertEqual("", self.quiet(pins.renew))  # refused once, not tried again
                    self.latest[repo], self.threat, self.said = "v999.1", None, None
                    self.quiet(pins.renew)
                    self.assertEqual("v999.1", pins.SOURCES[tid]["tag"])
                self.latest[repo] = before
    def test_the_loot_list_follows_the_loot_version_and_the_hash_git_states(self):
        target, old = self.ctx.tools / "loot-data" / pins.LISTS["masterlist"]["path"], dict(pins.LISTS["masterlist"])
        pins._SHIPPED[0]["masterlist"]["pinned"] = "2020-01-01"
        self.addCleanup(pins._SHIPPED[0]["masterlist"].update, old)
        self.commits["loot/skyrimse"], self.damage = "c" * 40, b"x"
        self.assertIn("hash mismatch", self.quiet(pins.renew))
        self.damage = b""
        self.quiet(pins.renew)
        self.assertEqual(("c" * 40, "v0.29", sha(self.list_text), self.list_text), (*(modops_stability.LOOT_MASTERLIST_PIN[k] for k in ("commit", "branch", "sha256")), target.read_bytes()))
        self.ran("masterlist", "no PASS, no receipt"), self.quiet(pins.settle)
        self.assertEqual((old["commit"], ["c" * 12], ""), (pins.LISTS["masterlist"]["commit"], pins._state(self.ctx.tools)["refused"]["masterlist"], self.quiet(pins.renew)))
    def test_a_clicked_tool_counts_beside_the_old_one_and_a_newer_program_version_wins(self):
        entry = {"name": "BodySlide", "modid": 201, "version": "6.2.0"}
        put(self.mo2 / "mods/BodySlide/CalienteTools/BodySlide/BodySlide.exe", b"new BodySlide")
        old = set(pins.TOOL_PINS["bodyslide"]["sha256"])
        pins.adopt(self.ctx, entry), pins.adopt(self.ctx, {"name": "Any mod", "modid": 5})
        self.assertEqual((old | {sha(b"new BodySlide")}, "6.2.0"), (set(pins.TOOL_PINS["bodyslide"]["sha256"]), pins.TOOL_PINS["bodyslide"]["version"]))
        pins._SHIPPED[1]["bodyslide"]["version"] = "6.3.0"
        self.addCleanup(pins._SHIPPED[1]["bodyslide"].update, version="6.1.0")
        pins.apply(self.ctx.tools)
        self.assertEqual((old, "6.3.0"), (set(pins.TOOL_PINS["bodyslide"]["sha256"]), pins.TOOL_PINS["bodyslide"]["version"]))
    def test_a_failed_build_judges_the_tools_before_the_profile_goes_back(self):
        go, calls = SimpleNamespace(ctx=self.ctx, snap="snapshot", tuning=None, waiting_parents=[], open=[]), []
        with mock.patch.object(modops, "go_run_steps", side_effect=ValueError), mock.patch.object(pins, "settle", lambda ctx: calls.append("settle")), mock.patch.object(modops, "restore_go_failure", lambda *a: calls.append("restore")), self.assertRaises(ValueError): modops.go_build(go)
        self.assertEqual(["settle", "restore"], calls)

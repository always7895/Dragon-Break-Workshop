"""plan-new-modlist: a new modlist chosen from reviewed candidates. Every candidate, score, cost and hardware figure here is
invented example data for the solver, not a recommendation or a compatibility fact about any real mod."""
import contextlib
import copy
import hashlib
import inspect
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from mo2fixture import make_mo2, modops, run  # noqa: E402

RUNTIME = "1.7.104"


def dep(*ids, kind="required", version="1.0.0"):
    return {"kind": kind, "any_of": [{"id": i, "version": version} for i in ids], "reason": "synthetic dependency"}


def cand(cid, cats, *, version="1.0.0", family=None, score=50, scores=None, deps=(), conflicts=(), res=None, **over):
    c = {"id": cid, "name": f"Example {cid}", "version": version, "family": family or cid, "categories": list(cats),
         "source": {"community": "forum.example", "page_url": f"https://mods.example.invalid/{cid}?tab=files", "release": version,
                    "file_id": f"file-{cid}", "file_name": f"{cid}-{version}.7z", "sha256": hashlib.sha256(cid.encode()).hexdigest(),
                    "hash_trust": "publisher-digest"},
         "rights": {"acquire": "allowed", "modify": "allowed", "translate": "allowed", "redistribute": "restricted",
                    "evidence": ["synthetic:rights"]},
         "cost": "free",
         "runtime": {"supports": [RUNTIME], "status": "documented", "evidence": ["synthetic:runtime"]},
         "skse": {"plugins": False, "status": "not-applicable", "evidence": []},
         "install": {"fomod": "none", "choose": []},
         "resources": {"disk_mib": 100, "vram_mib": 100, "ram_mib": 50, "full_plugins": 1, "light_plugins": 0,
                       "basis": "declared-estimate", "evidence": ["synthetic:estimate"]} | (res or {}),
         "ranking": dict.fromkeys(modops.NEW_PLAN_RANK, score) | (scores or {}) | {"reviewed_on": "2026-09-29",
                                                                                   "evidence": ["synthetic:review"]},
         "localization": {"zh_tw": "complete"}, "dependencies": list(deps), "conflicts": list(conflicts), "generators": []}
    c.update(over)
    return c


def catalogue(cands, qualification="synthetic"):
    return {"schema": modops.NEW_PLAN_CANDIDATES, "catalogue": {"id": "synthetic-test", "qualification": qualification,
                                                                "reviewed_on": "2026-09-29", "evidence": []}, "candidates": cands}


def request(required, optional=(), **over):
    r = {"schema": modops.NEW_PLAN_REQUEST, "game_runtime": RUNTIME, "target_resolution": {"width": 2560, "height": 1440},
         "required_categories": list(required), "optional_categories": list(optional), "optional_dependencies": [], "pins": [],
         "exclude": [], "budgets": {"disk_mib": 100000, "vram_mib": 8000, "ram_mib": 16000, "full_plugins": 200, "light_plugins": 1000},
         "search_limit": 10000}
    r.update(over)
    return r


def hardware(**over):
    h = {"schema": modops.NEW_PLAN_HARDWARE, "origin": "owner-declared", "gpu": {"name": "Example GPU", "vram_mib": 12288},
         "ram_mib": 32768, "disk_free_mib": 500000, "display": {"width": 2560, "height": 1440, "refresh_hz": 144}}
    h.update(over)
    return h


def plan(cands, req, hw=None, target=None):
    cat, by_id = modops.plan_candidates(copy.deepcopy(catalogue(cands)))
    return modops.plan_new_modlist(cat, by_id, modops.plan_request(copy.deepcopy(req)), modops.plan_hardware(hw or hardware()),
                                   {"candidates": {}, "request": {}, "hardware": {}}, target)


def reasons(p, cid):
    return next(r["reasons"] for r in p["rejected"] if r["id"] == cid)


def codes(p):
    return [b["code"] for b in p["blocked"]]


def tree(root: Path) -> list:
    """Every path under root, folders included, with the bytes of files: proves nothing was written or created."""
    return [(p.relative_to(root).as_posix(), p.read_bytes() if p.is_file() else None) for p in sorted(root.rglob("*"))]


def base_catalogue():
    return [cand("ex.sky-a", ["weather"], score=90, deps=[dep("ex.lib-core"), dep("ex.sky-extras", kind="optional")]),
            cand("ex.sky-b", ["weather"], score=90, scores={"quality": 70}),
            cand("ex.lib-core", ["framework"], score=60, skse={"plugins": True, "status": "documented", "evidence": ["synthetic:skse"]},
                 generators=["example-generator"], localization={"zh_tw": "not-applicable"}),
            cand("ex.hud", ["interface"], score=80, deps=[dep("ex.lib-core")], localization={"zh_tw": "partial"},
                 install={"fomod": "answers", "choose": ["Main Files"]}),
            cand("ex.sky-extras", ["weather-addon"], score=40),
            cand("ex.unused", ["other"], score=99)]


class CommandTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, name, data, raw=None):
        path = self.dir / name
        path.write_bytes(raw if raw is not None else json.dumps(data, indent=1).encode("utf-8"))
        return path

    def cli(self, cands, req, hw=None, out="plan.json", extra=(), raw_request=None):
        argv = ["--report", str(self.dir / "report.json"), "plan-new-modlist", "--candidates", str(self.write("c.json", catalogue(cands))),
                "--request", str(self.write("r.json", req, raw_request)), "--hardware", str(self.write("h.json", hw or hardware())),
                "--out", str(self.dir / out), *extra]
        code = run(argv)
        path = self.dir / out
        return code, (json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None), \
            json.loads((self.dir / "report.json").read_text(encoding="utf-8"))

    def test_complete_plan_for_an_empty_synthetic_mo2_writes_nothing_there(self):
        mo2 = make_mo2(self.dir / "target", profiles={"Fresh": {"modlist": "# empty\r\n"}})
        before = tree(mo2)
        code, p, rep = self.cli(base_catalogue(), request(["weather", "interface"], ["sound"]), extra=["--target-mo2", str(mo2)])
        self.assertEqual((code, p["status"], rep["status"]), (0, "SELECTED", "PASS"))
        self.assertEqual(tree(mo2), before)
        self.assertIs(p["authorizes_download_or_install"], False)
        self.assertEqual(p["install_order"], ["ex.lib-core", "ex.hud", "ex.sky-a"])  # dependencies first, then by id
        self.assertEqual(p["selected"][0]["why"], ["required dependency of ex.sky-a", "required dependency of ex.hud"])
        self.assertEqual([a["id"] for a in p["acquisition"]], p["install_order"])
        self.assertEqual([i["id"] for i in p["install_inputs"]], p["install_order"])
        self.assertEqual({a["status"] for a in p["acquisition"]}, {"NOT_ACQUIRED"})
        hud = p["install_inputs"][1]
        self.assertEqual((hud["archive"], hud["choose"], hud["after"]), ("ex.hud-1.0.0.7z", ["Main Files"], ["ex.lib-core"]))
        self.assertEqual({c["category"]: c.get("selected") for c in p["categories"]},
                         {"weather": "ex.sky-a", "interface": "ex.hud", "sound": None})
        self.assertEqual(p["categories"][2]["unfilled"], "no catalogue candidate provides it")
        self.assertEqual(p["dependencies"], [{"from": "ex.hud", "to": "ex.lib-core"}, {"from": "ex.sky-a", "to": "ex.lib-core"}])
        self.assertEqual(p["optional_dependencies_not_included"],
                         [{"of": "ex.sky-a", "any_of": ["ex.sky-extras"], "reason": "optional and not requested"}])
        self.assertEqual(reasons(p, "ex.sky-extras"), ["NOT_NEEDED: no requested category or selected dependency uses it"])
        self.assertEqual(reasons(p, "ex.sky-b"), ["RANKED_BELOW: ex.sky-a is preferred for category weather (quality 90 > 70)"])
        stages = {s["stage"]: s for s in p["stages"]}
        self.assertEqual(stages["acquire"]["status"], "NOT_AUTHORIZED")
        self.assertEqual(stages["skse-scan"]["items"], ["ex.lib-core"])
        self.assertEqual(stages["generators"]["items"], ["example-generator"])
        self.assertEqual(stages["localization"]["items"], [{"id": "ex.hud", "zh_tw": "partial", "translate_rights": "allowed"}])
        self.assertEqual(stages["conflict-review"]["status"], "NOT_IMPLEMENTED")
        gaps = [g.split(":")[0] for g in p["gaps"]]
        for gap in ("ACQUISITION_NOT_AUTHORIZED", "ARTIFACTS_NOT_VERIFIED", "CONFLICTS_NOT_ANALYSED", "RUNTIME_NOT_QUALIFIED",
                    "CATALOGUE_SYNTHETIC", "RUNTIME_DOCUMENTED_ONLY", "RESOURCES_ESTIMATED", "ZH_TW_INCOMPLETE"):
            self.assertIn(gap, gaps)
        self.assertEqual(p["target"], {"inspected": True, "existing_mod_folders": 0, "collisions": []})
        self.assertEqual(p["resource_totals"]["vram_mib"], 300)
        self.assertIn("ACQUISITION_NOT_AUTHORIZED", [f["code"] for f in rep["findings"] if f["severity"] == "warn"])

    def test_requested_optional_dependency_is_included_and_accounted(self):
        code, p, _ = self.cli(base_catalogue(), request(["weather", "interface"], optional_dependencies=["ex.sky-extras"]))
        self.assertEqual(code, 0)
        self.assertIn("ex.sky-extras", p["install_order"])
        self.assertEqual(p["optional_dependencies_not_included"], [])
        self.assertEqual(p["selected"][p["install_order"].index("ex.sky-extras")]["why"], ["requested optional dependency of ex.sky-a"])

    def test_repeat_is_byte_identical_and_binds_the_raw_input_bytes(self):
        cands, req = base_catalogue(), request(["weather", "interface"])
        self.cli(cands, req)
        first = (self.dir / "plan.json").read_bytes()
        _, p, rep = self.cli(cands, req)
        self.assertEqual((self.dir / "plan.json").read_bytes(), first)
        for label, name in (("candidates", "c.json"), ("request", "r.json"), ("hardware", "h.json")):
            raw = (self.dir / name).read_bytes()
            self.assertEqual(p["inputs"][label], {"file": name, "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()})
            self.assertEqual(rep["inputs"][str(self.dir / name)], hashlib.sha256(raw).hexdigest())
        _, changed, _ = self.cli(cands, req, raw_request=json.dumps(req, indent=4).encode("utf-8"))  # same data, other bytes
        self.assertNotEqual(changed["inputs"]["request"]["sha256"], p["inputs"]["request"]["sha256"])
        self.assertNotEqual(changed["plan_id"], p["plan_id"])
        self.assertEqual(changed["install_order"], p["install_order"])

    def test_catalogue_order_does_not_change_the_choice(self):
        forward = plan(base_catalogue(), request(["weather", "interface"]))
        backward = plan(list(reversed(base_catalogue())), request(["weather", "interface"]))
        self.assertEqual((forward["install_order"], forward["rejected"]), (backward["install_order"], backward["rejected"]))

    def test_absent_required_category_blocks_and_selects_nothing(self):
        code, p, rep = self.cli(base_catalogue(), request(["weather", "lighting"]))
        self.assertEqual((code, p["status"], rep["status"]), (3, "BLOCKED", "NEEDS_HUMAN"))
        self.assertEqual(codes(p), ["CATEGORY_ABSENT"])
        self.assertEqual((p["install_order"], p["acquisition"], p["install_inputs"], p["selected"]), ([], [], [], []))
        self.assertTrue(p["gaps"][0].startswith("PLAN_BLOCKED"))
        self.assertEqual(rep["human_actions"][0]["code"], "CATEGORY_ABSENT")

    def test_invalid_input_writes_no_plan(self):
        code, p, rep = self.cli(base_catalogue(), None, raw_request=b'{"schema": "x", "schema": "y"}')
        self.assertEqual((code, p), (1, None))
        self.assertEqual(rep["findings"][0]["code"], "PLAN_INPUT_INVALID")
        self.assertIn("duplicate key", rep["findings"][0]["detail"])

    def test_out_inside_the_target_is_refused(self):
        mo2 = make_mo2(self.dir / "target")
        before = tree(mo2)
        code, p, rep = self.cli(base_catalogue(), request(["weather"]), out="target/MO2/plan.json", extra=["--target-mo2", str(mo2)])
        self.assertEqual((code, p, rep["findings"][0]["code"]), (1, None, "PLAN_OUT_IN_TARGET"))
        self.assertEqual(tree(mo2), before)

    def raw_cli(self, out, report=None, request_path=None, raw_request=None, extra=()):
        """Run with explicit destinations; returns (exit code, stderr). Inputs are c.json, r.json (or request_path), h.json."""
        req = request_path or self.dir / "r.json"
        if request_path is None or not req.exists():
            req.write_bytes(raw_request if raw_request is not None else json.dumps(request(["weather"]), indent=1).encode("utf-8"))
        argv = (["--report", str(report)] if report else []) + [
            "plan-new-modlist", "--candidates", str(self.write("c.json", catalogue(base_catalogue()))), "--request", str(req),
            "--hardware", str(self.write("h.json", hardware())), "--out", str(out), *extra]
        err = io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            code = run(argv)
        return code, err.getvalue()

    def test_report_inside_the_target_is_refused_and_never_written(self):
        mo2 = make_mo2(self.dir / "target", profiles={"Fresh": {"modlist": "# empty\r\n"}})
        before = tree(mo2)
        for invalid in (False, True):  # valid inputs, and a request that fails validation
            for report in (mo2 / "profiles" / "Fresh" / "modlist.txt", mo2 / "profiles" / "Fresh" / "new-report.json"):
                with self.subTest(invalid=invalid, report=report.name):
                    code, err = self.raw_cli(self.dir / "plan.json", report=report, extra=["--target-mo2", str(mo2)],
                                             raw_request=b'{"schema": "x", "schema": "y"}' if invalid else None)
                    self.assertEqual(code, 1)
                    self.assertIn("--report must not be inside the target MO2 instance", err)
                    self.assertEqual(tree(mo2), before)  # the existing profile file is byte-identical, the new one absent
                    self.assertFalse((self.dir / "plan.json").exists())

    def test_output_that_is_an_input_or_the_report_is_refused(self):
        req_bytes = json.dumps(request(["weather"]), indent=1).encode("utf-8")
        # --out is the request: refused before reading, the request keeps its bytes, the (valid) report says why
        code, _ = self.raw_cli(self.dir / "r.json", report=self.dir / "report.json")
        self.assertEqual(code, 1)
        self.assertEqual((self.dir / "r.json").read_bytes(), req_bytes)
        rep = json.loads((self.dir / "report.json").read_text(encoding="utf-8"))
        self.assertEqual((rep["findings"][0]["code"], rep["inputs"]), ("PLAN_OUTPUT_UNSAFE", {}))
        self.assertIn("--out is the same file as --request", rep["findings"][0]["detail"])
        # --report is the request: refused, and the final report does not overwrite it
        code, err = self.raw_cli(self.dir / "plan.json", report=self.dir / "r.json")
        self.assertEqual(code, 1)
        self.assertIn("--report is the same file as --request", err)
        self.assertEqual((self.dir / "r.json").read_bytes(), req_bytes)
        self.assertFalse((self.dir / "plan.json").exists())
        # --out and --report are one file (another spelling of the same path): neither is written
        code, err = self.raw_cli(self.dir / "same.json", report=self.dir / "sub" / ".." / "SAME.json")
        self.assertEqual(code, 1)
        self.assertIn("--report is the same file as --out", err)
        self.assertFalse((self.dir / "same.json").exists())
        self.assertFalse((self.dir / "sub").exists())
        # a folder is not a plan file
        (self.dir / "folder").mkdir()
        code, err = self.raw_cli(self.dir / "folder", report=self.dir / "report2.json")
        self.assertEqual(code, 1)
        self.assertEqual(list((self.dir / "folder").iterdir()), [])

    def test_hard_and_symbolic_links_are_refused(self):
        req_bytes = json.dumps(request(["weather"]), indent=1).encode("utf-8")
        (self.dir / "r.json").write_bytes(req_bytes)
        os.link(self.dir / "r.json", self.dir / "alias.json")  # another name of an input
        (self.dir / "other.txt").write_bytes(b"owner file")
        os.link(self.dir / "other.txt", self.dir / "linked.json")  # another name of an unrelated file
        for out, report in ((self.dir / "alias.json", None), (self.dir / "linked.json", None),
                            (self.dir / "plan.json", self.dir / "alias.json"), (self.dir / "plan.json", self.dir / "linked.json")):
            with self.subTest(out=out.name, report=report and report.name):
                code, err = self.raw_cli(out, report=report, request_path=self.dir / "r.json")
                self.assertEqual(code, 1)
                self.assertIn("has 2 hard links", err)
                self.assertEqual((self.dir / "r.json").read_bytes(), req_bytes)
                self.assertEqual((self.dir / "alias.json").read_bytes(), req_bytes)
                self.assertEqual((self.dir / "other.txt").read_bytes(), b"owner file")
                self.assertFalse((self.dir / "plan.json").exists())
        with self.assertRaises(modops.ModopsError) as ctx:  # the writer checks again just before it replaces the file
            modops.plan_write(self.dir / "linked.json", b"new", set())
        self.assertEqual(ctx.exception.code, "PLAN_OUTPUT_UNSAFE")
        self.assertEqual((self.dir / "linked.json").read_bytes(), b"owner file")
        self.assertEqual([p.name for p in self.dir.iterdir() if p.name.endswith(".modops-tmp")], [])
        try:
            os.symlink(self.dir / "other.txt", self.dir / "sym.json")
        except OSError:
            self.skipTest("this Windows account cannot create symbolic links")
        for out, report in ((self.dir / "sym.json", None), (self.dir / "plan.json", self.dir / "sym.json")):
            with self.subTest(out=out.name, report=report and report.name):
                code, err = self.raw_cli(out, report=report, request_path=self.dir / "r.json")
                self.assertEqual(code, 1)
                self.assertIn("symbolic link", err)
                self.assertTrue((self.dir / "sym.json").is_symlink())
                self.assertEqual((self.dir / "other.txt").read_bytes(), b"owner file")
        os.symlink(self.dir / "plan.json", self.dir / "req-link.json")  # an input that is a link to --out
        (self.dir / "plan.json").write_bytes(req_bytes)
        code, err = self.raw_cli(self.dir / "plan.json", request_path=self.dir / "req-link.json")
        self.assertEqual(code, 1)
        self.assertIn("--out is the same file as --request", err)
        self.assertEqual((self.dir / "plan.json").read_bytes(), req_bytes)

    def test_temporary_file_is_unique_and_never_clobbers(self):
        old_tmp = self.dir / "plan.json.modops-tmp"  # the fixed temporary name an earlier writer used, here an input
        old_tmp.write_bytes(json.dumps(request(["weather"]), indent=1).encode("utf-8"))
        req_bytes = old_tmp.read_bytes()
        (self.dir / "report.json.modops-tmp").write_bytes(b"owner file")
        code, _ = self.raw_cli(self.dir / "plan.json", report=self.dir / "report.json", request_path=old_tmp)
        self.assertEqual(code, 0)
        self.assertEqual(old_tmp.read_bytes(), req_bytes)
        self.assertEqual((self.dir / "report.json.modops-tmp").read_bytes(), b"owner file")
        self.assertEqual(sorted(p.name for p in self.dir.iterdir()), ["c.json", "h.json", "plan.json", "plan.json.modops-tmp",
                                                                      "report.json", "report.json.modops-tmp"])
        self.assertEqual(json.loads((self.dir / "plan.json").read_text(encoding="utf-8"))["status"], "SELECTED")
        # a failed replace keeps the previous plan and removes only its own temporary file
        previous = (self.dir / "plan.json").read_bytes()
        with mock.patch.object(modops.os, "replace", side_effect=OSError(13, "denied")):
            with self.assertRaises(OSError):
                self.raw_cli(self.dir / "plan.json", request_path=old_tmp)
        self.assertEqual((self.dir / "plan.json").read_bytes(), previous)
        self.assertEqual(old_tmp.read_bytes(), req_bytes)
        self.assertEqual(len(list(self.dir.iterdir())), 6)

    def test_refusal_keeps_an_existing_plan_and_leaves_an_absent_one_absent(self):
        (self.dir / "old-plan.json").write_bytes(b"previous plan")
        for out in (self.dir / "old-plan.json", self.dir / "new-plan.json"):
            with self.subTest(out=out.name):
                code, _ = self.raw_cli(out, report=self.dir / "report.json", raw_request=b'{"schema": "x", "schema": "y"}')
                self.assertEqual(code, 1)
                rep = json.loads((self.dir / "report.json").read_text(encoding="utf-8"))
                self.assertEqual(rep["findings"][0]["code"], "PLAN_INPUT_INVALID")
        self.assertEqual((self.dir / "old-plan.json").read_bytes(), b"previous plan")
        self.assertFalse((self.dir / "new-plan.json").exists())

    @unittest.skipUnless(os.name == "nt", "Windows path spellings")
    def test_windows_namespace_and_alias_spellings_are_refused_before_any_write(self):
        def spellings(path: Path):  # the same file through the extended-length, device and NT prefixes, with both slash kinds
            p = str(path)
            return {"ext": "\\\\?\\" + p, "ext-slash": "//?/" + p.replace("\\", "/"), "ext-mixed": "/\\?\\" + p,
                    "dev": "\\\\.\\" + p, "dev-mixed": "\\/.\\" + p, "nt": "\\??\\" + p}
        mo2 = make_mo2(self.dir / "target", profiles={"Fresh": {"modlist": "# empty\r\n"}})
        before = tree(mo2)
        # the report is an existing profile file of the target, spelled with a namespace prefix; valid or malformed request
        for raw in (None, b'{"schema": "x", "schema": "y"}', b'{"schema": '):
            for label, report in spellings(mo2 / "profiles" / "Fresh" / "modlist.txt").items():
                with self.subTest(request=raw, report=label):
                    code, err = self.raw_cli(self.dir / "plan.json", report=report, extra=["--target-mo2", str(mo2)], raw_request=raw)
                    self.assertEqual(code, 1)
                    self.assertIn("--report uses a Windows device or extended-length namespace prefix", err)
                    self.assertEqual(tree(mo2), before)
                    self.assertFalse((self.dir / "plan.json").exists())
        # --out and --report name one file, absent or holding an earlier plan: neither is written, whichever is spelled oddly
        plan_path = self.dir / "plan.json"
        for existing in (False, True):
            if existing:
                plan_path.write_bytes(b"previous plan")
            alias = spellings(plan_path)
            cases = [(plan_path, alias["ext"], "--report"), (alias["ext"], plan_path, "--out"), (plan_path, alias["dev-mixed"], "--report"),
                     (plan_path, str(plan_path) + ".", "--report"), (plan_path, str(plan_path) + " ", "--report"),
                     (plan_path, str(plan_path) + "::$DATA", "--report")]
            for out, report, refused in cases:
                with self.subTest(existing=existing, out=str(out)[-14:], report=str(report)[-14:]):
                    code, err = self.raw_cli(out, report=report)
                    self.assertEqual(code, 1)
                    self.assertIn(f"{refused} ", err)
                    self.assertIn("use an ordinary path", err)
                    self.assertEqual(plan_path.read_bytes() if existing else plan_path.exists(), b"previous plan" if existing else False)
                    self.assertEqual(sorted(p.name for p in self.dir.iterdir()),
                                     sorted(["c.json", "h.json", "r.json", "target"] + (["plan.json"] if existing else [])))
        # a namespace --target-mo2 or input is refused as well; ordinary spellings still pass the check
        code, err = self.raw_cli(mo2 / "plan.json", extra=["--target-mo2", spellings(mo2)["ext"]])
        self.assertEqual(code, 1)
        self.assertIn("--target-mo2 uses a Windows device", err)
        self.assertEqual(tree(mo2), before)
        code, err = self.raw_cli(self.dir / "new-plan.json", request_path=Path(spellings(self.dir / "r.json")["nt"]))
        self.assertEqual((code, (self.dir / "new-plan.json").exists()), (1, False))
        self.assertIn("--request uses a Windows device", err)
        here = str(self.dir)
        unc = "\\\\localhost\\" + here[0] + "$" + here[2:]  # an ordinary UNC spelling (the admin share of this folder)
        for ordinary in (str(plan_path), self.dir.as_posix() + "/y.json", "plan.json", ".\\a\\..\\plan.json", here[:2] + "plan.json",
                         unc + "\\plan.json", unc.replace("\\", "/") + "/.x/plan.json", "\\x\\.hidden\\plan.json"):
            self.assertIsNone(modops._plan_path_spelling(ordinary), ordinary)

    @unittest.skipUnless(os.name == "nt", "Windows namespace comparisons")
    def test_cross_namespace_aliases_are_refused_before_either_writer(self):
        mo2 = make_mo2(self.dir / "target", profiles={"Fresh": {"modlist": "# preserve\r\n"}})
        before = tree(mo2)
        out = self.dir / "plan.json"
        def unc(path):
            text = str(path)
            return Path("\\\\localhost\\" + text[0] + "$" + text[2:])
        resolve = Path.resolve
        def resolved(path, *args, **kwargs):
            # No SMB/account access: the reviewed stable UNC result is supplied by a fake resolver.
            return path if path.drive.startswith("\\\\") else resolve(path, *args, **kwargs)
        for existing in (False, True):
            if existing:
                out.write_bytes(b"previous plan")
            for raw in (None, b'{"schema": '):
                for destination in (unc(mo2 / "profiles" / "Fresh" / "modlist.txt"), unc(out)):
                    with self.subTest(existing=existing, raw=raw, destination=destination.name):
                        with mock.patch.object(Path, "resolve", resolved), mock.patch.object(modops, "plan_write") as writer, \
                                mock.patch.object(modops, "_plan_file_id", return_value=None), \
                                mock.patch.object(modops, "_plan_dest_problem", return_value=None):
                            code, err = self.raw_cli(out, report=destination, extra=["--target-mo2", str(mo2)], raw_request=raw)
                        self.assertEqual(code, 1)
                        self.assertIn("cross-namespace aliases cannot be verified", err)
                        writer.assert_not_called()
                        self.assertEqual(tree(mo2), before)
                        self.assertEqual(out.read_bytes() if existing else out.exists(), b"previous plan" if existing else False)

    @unittest.skipUnless(os.name == "nt", "Windows namespace comparisons")
    def test_namespace_roots_include_resolved_mappings_and_preserve_same_root_paths(self):
        import argparse
        share = Path("//planner-host/one")
        other = Path("//planner-host/two")
        with mock.patch.object(Path, "resolve", lambda p, **kw: p):
            self.assertEqual(modops._plan_namespace_root(share / "a"), modops._plan_namespace_root(Path("//PLANNER-HOST/ONE/b")))
            self.assertNotEqual(modops._plan_namespace_root(share / "a"), modops._plan_namespace_root(other / "b"))
        def args(report):
            return argparse.Namespace(report=str(report), out=str(share / "out"), target_mo2=None,
                                      candidates=str(share / "c"), request=str(share / "r"), hardware=str(share / "h"))
        with mock.patch.object(Path, "resolve", lambda p, **kw: p), mock.patch.object(modops, "_plan_file_id", return_value=None), \
                mock.patch.object(modops, "_plan_dest_problem", return_value=None):
            same = args(share / "report")
            modops.plan_destinations(same)
            self.assertTrue(callable(same.write_out) and callable(same.write_report))
            mixed = args(other / "report")
            with self.assertRaisesRegex(modops.ModopsError, "cross-namespace"):
                modops.plan_destinations(mixed)
            self.assertFalse(hasattr(mixed, "write_report"))
        # A drive spelling resolved by Windows into a mapped share must use the resolved root, not its drive letter.
        with mock.patch.object(Path, "resolve", return_value=share / "mapped"):
            self.assertEqual(modops._plan_namespace_root(self.dir / "mapped"), ("unc", os.path.normcase(share.drive)))
        import ctypes
        for kind in (0, 1, 4):
            with mock.patch.object(ctypes.windll.kernel32, "GetDriveTypeW", return_value=kind):
                with self.assertRaisesRegex(modops.ModopsError, "mapped or unknown drive"):
                    modops._plan_namespace_root(self.dir)

    def test_existing_target_folders_are_reported_not_touched(self):
        mo2 = make_mo2(self.dir / "target", mods={"example ex.hud": {"a.txt": "x"}})
        before = tree(mo2)
        code, p, _ = self.cli(base_catalogue(), request(["interface"]), extra=["--target-mo2", str(mo2)])
        self.assertEqual(code, 0)
        self.assertEqual(p["target"]["collisions"], ["Example ex.hud"])
        self.assertIn("TARGET_NOT_EMPTY: 1 mod folders already exist", p["gaps"])
        self.assertEqual(tree(mo2), before)

    def test_hardware_command_output_is_accepted(self):
        gib = 1024 ** 3
        hw = modops.hardware_profile([{"name": "Example GPU", "vram_bytes": 12 * gib}], {"width": 2560, "height": 1440, "refresh_hz": 144},
                                     32 * gib, {"name": "Example CPU", "logical_cores": 8}, {"mo2": 400.0, "game": 100.0})
        code, p, _ = self.cli(base_catalogue(), request(["weather"]), hw=json.loads(json.dumps(hw)))
        self.assertEqual(code, 0)
        self.assertEqual(p["assumptions"]["hardware"]["vram_mib"], 12236)  # 12.0 GiB less the 0.05 GiB rounding margin
        self.assertTrue(p["assumptions"]["display_matches_target"])
        hw["disks_free_gib"]["game"] = None  # hardware could not read it: unknown is refused, never zero
        code, p, rep = self.cli(base_catalogue(), request(["weather"]), hw=hw, out="plan-null.json")
        self.assertEqual((code, p), (1, None))
        self.assertIn("null is not allowed", rep["findings"][0]["detail"])


class StrictInputTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.tmp.cleanup()

    def refused(self, raw: bytes, why: str):
        path = Path(self.tmp.name, "in.json")
        path.write_bytes(raw)
        with self.assertRaises(modops.ModopsError) as ctx:
            modops.plan_input(path, "request")
        self.assertEqual(ctx.exception.code, "PLAN_INPUT_INVALID")
        self.assertIn(why, str(ctx.exception))

    def test_malformed_json_is_refused(self):
        cases = [(b'{"a": 1, "a": 2}', "duplicate key"), (b'{"a": NaN}', "NaN"), (b'{"a": Infinity}', "Infinity"),
                 (b'{"a": -Infinity}', "Infinity"), (b'{"a": 1e999}', "beyond a double"), (b'{"a": 1' + b"0" * 400 + b"}", "beyond a double"),
                 (b'{"a": null}', "null is not allowed"), (b'{"a": "\\ud800"}', "unpaired surrogate"), (b'{"\\udfff": 1}', "unpaired surrogate"),
                 (b'{"a": "\xff"}', "not UTF-8"), (b"\xef\xbb\xbf{}", "byte order mark"), (b"{}{}", "not one JSON value"),
                 (b'{"a": "x\\u0001"}', "control character"), (b"[" * 40 + b"]" * 40, "nested deeper"), (b"", "not one JSON value")]
        for raw, why in cases:
            with self.subTest(raw=raw[:30]):
                self.refused(raw, why)

    def test_size_limit(self):
        with mock.patch.object(modops, "NEW_PLAN_INPUT_LIMIT", 10):
            self.refused(b'{"a": "0123456789"}', "larger than 10 bytes")

    def test_valid_escapes_and_unicode_are_kept(self):
        path = Path(self.tmp.name, "in.json")
        path.write_bytes('{"mo\\u0064e": "繁體中文 \\ud83d\\ude00"}'.encode("utf-8"))
        self.assertEqual(modops.plan_input(path, "request")[0], {"mode": "繁體中文 \U0001F600"})

    def assert_invalid(self, cands=None, req=None, hw=None, why=""):
        with self.assertRaises(modops.ModopsError) as ctx:
            if cands is not None:
                modops.plan_candidates(catalogue(cands))
            if req is not None:
                modops.plan_request(req)
            if hw is not None:
                modops.plan_hardware(hw)
        self.assertEqual(ctx.exception.code, "PLAN_INPUT_INVALID")
        self.assertIn(why, str(ctx.exception))

    def test_unknown_fields_are_refused_popularity_included(self):
        self.assert_invalid([cand("ex.a", ["x"], endorsements=5000)], why="unknown field(s) 'endorsements'")
        c = cand("ex.a", ["x"])
        c["ranking"]["downloads"] = 9
        self.assert_invalid([c], why="'downloads'")
        c = cand("ex.a", ["x"])
        c["source"]["mirror"] = "https://mirror.example.invalid"
        self.assert_invalid([c], why="'mirror'")
        self.assert_invalid(req=request(["x"], prefer_framework="any"), why="'prefer_framework'")
        self.assert_invalid(hw=hardware(cpu_score=1), why="'cpu_score'")

    def test_missing_and_wrongly_typed_fields_are_refused(self):
        c = cand("ex.a", ["x"])
        del c["cost"]
        self.assert_invalid([c], why="missing field(s) cost")
        r = request(["x"])
        r["budgets"]["full_plugins"] = True
        self.assert_invalid(req=r, why="full_plugins")
        r = request(["x"])
        r["budgets"]["vram_mib"] = 8000.0
        self.assert_invalid(req=r, why="vram_mib")
        r = request(["x"])
        r["budgets"]["full_plugins"] = 255
        self.assert_invalid(req=r, why="from 0 to 254")
        self.assert_invalid(req=request(["x"], search_limit=0), why="search_limit")
        self.assert_invalid(req=request(["x"], optional_categories=["x"]), why="either required or optional")
        self.assert_invalid(req=request(["x"], pins=[{"category": "y", "candidate": "ex.a"}]), why="not a requested category")
        self.assert_invalid(req=request(["x"], pins=[{"category": "x", "candidate": "ex.a"}], exclude=["ex.a"]), why="pinned and excluded")
        self.assert_invalid(req=request([]), why="required_categories")
        self.assert_invalid(req=request(["x", "x"]), why="duplicate item")
        self.assert_invalid(hw=hardware(gpu={"name": "Example GPU", "vram_mib": -1}), why="vram_mib")
        self.assert_invalid(hw={"schema": "other"}, why="hardware.schema")

    def test_hardware_command_output_is_checked_field_by_field(self):
        gib = 1024 ** 3
        good = json.loads(json.dumps(modops.hardware_profile(
            [{"name": "Example GPU", "vram_bytes": 12 * gib}, {"name": "Example iGPU", "vram_bytes": gib},
             {"name": "Example iGPU", "vram_bytes": gib}], {"width": 2560, "height": 1440, "refresh_hz": 144}, 12 * gib,
            {"name": "Example CPU", "logical_cores": 8}, {"mo2": 400.0, "game": 100.0})))
        self.assertEqual(good["notes"], ["system RAM under 16 GiB caps the tier at medium"])
        self.assertEqual(modops.plan_hardware(copy.deepcopy(good))["vram_mib"], 12236)  # repeated GPU names are real output
        cases = [("cpu", True, "hardware.cpu"), ("cpu", {"name": "Example CPU"}, "logical_cores"),
                 ("cpu", {"name": "Example CPU", "logical_cores": 8, "score": 1}, "'score'"),
                 ("cpu", {"name": "Example CPU", "logical_cores": 8.0}, "logical_cores"), ("cpu", {"name": 7, "logical_cores": 8}, "cpu.name"),
                 ("recommended", {"endorsements": 1}, "'endorsements'"), ("recommended", "2K", "hardware.recommended"),
                 ("other_gpus", [1], "other_gpus[0]"), ("other_gpus", "Example GPU", "other_gpus"), ("other_gpus", [""], "other_gpus[0]"),
                 ("tier", "extreme", "hardware.tier"), ("tier", 3, "hardware.tier"), ("notes", "none", "hardware.notes"),
                 ("notes", [5], "hardware.notes[0]")]
        for key, value, why in cases:
            with self.subTest(key=key, value=value):
                self.assert_invalid(hw=good | {key: value}, why=why)
        for key, value, why in (("vsync", "yes", "recommended.vsync"), ("borderless", 1, "recommended.borderless"),
                                ("frame_cap", 141.0, "recommended.frame_cap"), ("max_refresh", True, "recommended.max_refresh"),
                                ("texture_resolution", "8K", "texture_resolution")):
            with self.subTest(recommended=key, value=value):
                self.assert_invalid(hw=good | {"recommended": good["recommended"] | {key: value}}, why=why)

    def test_inexact_or_unsafe_identity_is_refused(self):
        bad = [({"version": "latest"}, "needs a digit"), ({"version": ">=1.0"}, "version"), ({"version": "1.*"}, "version"),
               ({"version": "1.0 beta"}, "version"), ({"id": "Ex.Upper"}, "id"), ({"name": "a/b"}, "folder name"),
               ({"name": "NUL"}, "folder name"), ({"name": "..hidden"}, "folder name"), ({"categories": []}, "categories"),
               ({"categories": ["x", "x"]}, "duplicate item")]
        for over, why in bad:
            with self.subTest(over=over):
                c = cand("ex.a", ["x"])
                c.update(over)
                self.assert_invalid([c], why=why)
        for src, why in (({"page_url": "http://mods.example.invalid/a"}, "https"), ({"page_url": "https://u:p@mods.example.invalid/a"}, "https"),
                         ({"page_url": "https://cdn.example.invalid/a.7z?token=abc&expires=1"}, "signed"),
                         ({"file_name": "sub/a.7z"}, "archive"), ({"file_name": "a.exe"}, "archive"), ({"file_name": "CON.7z"}, "archive"),
                         ({"sha256": "ABC"}, "sha256"), ({"sha256": "unknown"}, "unknown SHA256 can only be unverified"),
                         ({"community": "Forum Example"}, "community")):
            with self.subTest(src=src):
                c = cand("ex.a", ["x"])
                c["source"].update(src)
                self.assert_invalid([c], why=why)

    def test_claims_need_evidence_and_consistent_status(self):
        cases = [("runtime", {"supports": [RUNTIME], "status": "documented", "evidence": []}, "evidence"),
                 ("runtime", {"supports": [], "status": "tested", "evidence": ["x"]}, "lists the runtimes"),
                 ("runtime", {"supports": ["1.7"], "status": "unknown", "evidence": []}, "supports"),
                 ("skse", {"plugins": True, "status": "not-applicable", "evidence": []}, "not-applicable exactly"),
                 ("skse", {"plugins": "yes", "status": "unknown", "evidence": []}, "true or false"),
                 ("install", {"fomod": "answers", "choose": []}, "exactly when fomod is answers"),
                 ("install", {"fomod": "none", "choose": ["A"]}, "exactly when fomod is answers"),
                 ("rights", {"acquire": "allowed", "modify": "unknown", "translate": "unknown", "redistribute": "unknown",
                             "evidence": []}, "evidence"),
                 ("resources", "estimated", "must be an object"), ("ranking", "pending", "must be an object"),
                 ("cost", "0", "cost"), ("localization", {"zh_tw": "yes"}, "zh_tw")]
        for key, value, why in cases:
            with self.subTest(key=key, value=value):
                self.assert_invalid([cand("ex.a", ["x"], **{key: value})], why=why)
        c = cand("ex.a", ["x"])
        c["ranking"]["quality"] = 101
        self.assert_invalid([c], why="quality")
        c = cand("ex.a", ["x"])
        c["ranking"]["reviewed_on"] = "2026-02-30"
        self.assert_invalid([c], why="calendar date")
        self.assert_invalid([cand("ex.a", ["x"], deps=[dep("ex.a")])], why="depend on itself")
        self.assert_invalid([cand("ex.a", ["x"], deps=[dep("ex.b", "ex.b")])], why="duplicate item")
        self.assert_invalid([cand("ex.a", ["x"], conflicts=[{"family": "ex.a", "reason": "r"}])], why="conflict with itself")
        self.assert_invalid([cand("ex.a", ["x"], conflicts=[{"candidate": "ex.b", "family": "ex.b", "reason": "r"}])], why="exactly one")
        cat = catalogue([cand("ex.a", ["x"])], qualification="owner-reviewed")
        with self.assertRaises(modops.ModopsError):
            modops.plan_candidates(cat)  # an owner-reviewed catalogue names its review evidence

    def test_duplicate_ids_names_archives_and_hashes_are_refused(self):
        a = cand("ex.a", ["x"])
        self.assert_invalid([a, cand("ex.a", ["y"])], why="duplicate candidate id")
        self.assert_invalid([a, cand("ex.b", ["x"], name="EXAMPLE EX.A")], why="name is also used by ex.a")
        b = cand("ex.b", ["x"])
        b["source"]["file_name"] = "EX.A-1.0.0.7z"
        self.assert_invalid([a, b], why="file_name is also used by ex.a")
        b = cand("ex.b", ["x"])
        b["source"]["sha256"] = a["source"]["sha256"]
        self.assert_invalid([a, b], why="sha256 is also used by ex.a")


class SolverTests(unittest.TestCase):
    def test_unknown_or_unqualified_data_is_never_selected(self):
        bad = {
            "ex.rights": ({"rights": {"acquire": "unknown", "modify": "unknown", "translate": "unknown", "redistribute": "unknown",
                                      "evidence": []}}, "RIGHTS_ACQUIRE_UNKNOWN"),
            "ex.restricted": ({"rights": {"acquire": "restricted", "modify": "unknown", "translate": "unknown", "redistribute": "unknown",
                                          "evidence": ["synthetic"]}}, "RIGHTS_ACQUIRE_RESTRICTED"),
            "ex.paid": ({"cost": "paid"}, "COST_PAID"), "ex.cost": ({"cost": "unknown"}, "COST_UNKNOWN"),
            "ex.hash": ({}, "HASH_UNTRUSTED"),
            "ex.old-runtime": ({"runtime": {"supports": ["1.6.1170"], "status": "tested", "evidence": ["synthetic"]}}, "RUNTIME_UNSUPPORTED"),
            "ex.runtime": ({"runtime": {"supports": [], "status": "unknown", "evidence": []}}, "RUNTIME_UNKNOWN"),
            "ex.skse": ({"skse": {"plugins": True, "status": "unknown", "evidence": []}}, "SKSE_UNKNOWN"),
            "ex.fomod": ({"install": {"fomod": "unknown", "choose": []}}, "FOMOD_ANSWERS_UNKNOWN"),
            "ex.resources": ({"resources": "unknown"}, "RESOURCES_UNKNOWN"),
            "ex.ranking": ({"ranking": "unreviewed"}, "RANKING_UNREVIEWED")}
        cands = []
        for cid, (over, _) in bad.items():
            c = cand(cid, ["weather"], score=99, **over)
            if cid == "ex.hash":
                c["source"].update(sha256="unknown", hash_trust="unverified")
            cands.append(c)
        p = plan(cands + [cand("ex.good", ["weather"], score=10)], request(["weather"]))
        self.assertEqual((p["status"], p["install_order"]), ("SELECTED", ["ex.good"]))
        for cid, (_, code) in bad.items():
            self.assertTrue(reasons(p, cid)[0].startswith(code), (cid, reasons(p, cid)))
        p = plan(cands, request(["weather"]))
        self.assertEqual((p["status"], codes(p)), ("BLOCKED", ["CATEGORY_NO_ELIGIBLE_CANDIDATE"]))
        self.assertIn("ex.paid: COST_PAID", p["blocked"][0]["detail"])

    def test_declared_conflict_takes_the_lower_ranked_compatible_alternative(self):
        for conflict in ({"candidate": "ex.water"}, {"family": "water-family"}):
            with self.subTest(conflict=conflict):
                p = plan([cand("ex.sky-a", ["weather"], score=90, conflicts=[conflict | {"reason": "synthetic"}]),
                          cand("ex.sky-b", ["weather"], score=60), cand("ex.water", ["water"], family="water-family")],
                         request(["weather", "water"]))
                self.assertEqual((p["status"], p["install_order"]), ("SELECTED", ["ex.sky-b", "ex.water"]))
                self.assertEqual(reasons(p, "ex.sky-a"), ["SEARCH_NO_COMPLETE_PLAN_WITH_IT: after choosing it, ex.water: CONFLICT: "
                                                          "declared conflict with ex.sky-a"])

    def test_resource_budget_takes_the_smaller_variant(self):
        cands = [cand("ex.tex-4k", ["textures"], family="ex.tex", score=90, scores={"quality": 95}, res={"vram_mib": 6000}),
                 cand("ex.tex-2k", ["textures"], family="ex.tex", score=90, scores={"quality": 80}, res={"vram_mib": 3000}),
                 cand("ex.city", ["city"], res={"vram_mib": 4000})]
        p = plan(cands, request(["textures", "city"]))
        self.assertEqual(p["install_order"], ["ex.city", "ex.tex-2k"])
        self.assertEqual(reasons(p, "ex.tex-4k"), ["SEARCH_NO_COMPLETE_PLAN_WITH_IT: after choosing it, ex.city: BUDGET_VRAM_MIB: "
                                                   "6000 + 4000 > 8000"])
        self.assertEqual(p["resource_totals"]["vram_mib"], 7000)
        roomy = request(["textures", "city"])
        roomy["budgets"]["vram_mib"] = 10000
        self.assertEqual(plan(cands, roomy)["install_order"], ["ex.city", "ex.tex-4k"])

    def test_plugin_budget_takes_the_light_variant(self):
        cands = [cand("ex.a", ["a"]), cand("ex.b-full", ["b"], score=90), cand("ex.b-light", ["b"], score=40,
                                                                                  res={"full_plugins": 0, "light_plugins": 1})]
        req = request(["a", "b"])
        req["budgets"]["full_plugins"] = 1
        p = plan(cands, req)
        self.assertEqual(p["install_order"], ["ex.a", "ex.b-light"])
        self.assertEqual((p["resource_totals"]["full_plugins"], p["resource_totals"]["light_plugins"]), (1, 1))

    def test_one_family_variant_only(self):
        p = plan([cand("ex.v1", ["one"], family="ex.v"), cand("ex.v2", ["two"], family="ex.v")], request(["one", "two"]))
        self.assertEqual(codes(p), ["NO_COMPATIBLE_SELECTION"])
        self.assertIn("FAMILY_TAKEN: family ex.v is already provided by ex.v1", p["blocked"][0]["detail"])

    def test_budget_and_single_candidate_limits(self):
        p = plan([cand("ex.huge", ["x"], res={"disk_mib": 200000}), cand("ex.small", ["x"], score=1)], request(["x"]))
        self.assertEqual(p["install_order"], ["ex.small"])
        self.assertTrue(reasons(p, "ex.huge")[0].startswith("OVER_BUDGET: disk_mib 200000"))
        req = request(["x"])
        req["budgets"]["vram_mib"] = 20000
        p = plan([cand("ex.small", ["x"])], req)
        self.assertEqual(codes(p), ["BUDGET_EXCEEDS_HARDWARE"])

    def test_forced_dependency_cycle_is_ineligible_and_an_alternative_is_used(self):
        p = plan([cand("ex.a", ["weather"], score=90, deps=[dep("ex.b")]), cand("ex.b", ["lib"], deps=[dep("ex.a")]),
                  cand("ex.c", ["weather"], score=30)], request(["weather"]))
        self.assertEqual(p["install_order"], ["ex.c"])
        for cid in ("ex.a", "ex.b"):
            self.assertTrue(reasons(p, cid)[0].startswith("DEPENDENCY_CYCLE"))
        p = plan([cand("ex.a", ["weather"], deps=[dep("ex.b")]), cand("ex.b", ["lib"], deps=[dep("ex.a")])], request(["weather"]))
        self.assertEqual(codes(p), ["CATEGORY_NO_ELIGIBLE_CANDIDATE"])

    def test_cycle_through_a_choice_backtracks_to_the_other_choice(self):
        p = plan([cand("ex.a", ["weather"], deps=[dep("ex.b", "ex.d")]), cand("ex.b", ["lib"], score=90, deps=[dep("ex.a")]),
                  cand("ex.d", ["lib"], score=50)], request(["weather"]))
        self.assertEqual((p["install_order"], p["dependencies"]), (["ex.d", "ex.a"], [{"from": "ex.a", "to": "ex.d"}]))
        self.assertTrue(any(r.startswith("SEARCH_DEPENDENCY_CYCLE") for r in reasons(p, "ex.b")))

    def test_transitive_closure_in_dependency_order(self):
        p = plan([cand("ex.a", ["top"], deps=[dep("ex.b"), dep("ex.d")]), cand("ex.b", ["lib"], deps=[dep("ex.c")]),
                  cand("ex.c", ["lib"], deps=[dep("ex.d")]), cand("ex.d", ["lib"])], request(["top"]))
        self.assertEqual(p["install_order"], ["ex.d", "ex.c", "ex.b", "ex.a"])
        self.assertEqual(p["selected"][0]["why"], ["required dependency of ex.a", "required dependency of ex.c"])

    def test_unresolved_and_ineligible_dependencies(self):
        p = plan([cand("ex.a", ["x"], score=90, deps=[dep("ex.missing")]), cand("ex.b", ["x"], score=80, deps=[dep("ex.lib", version="2.0.0")]),
                  cand("ex.c", ["x"], score=70, deps=[dep("ex.paid")]), cand("ex.lib", ["lib"]), cand("ex.paid", ["lib"], cost="paid"),
                  cand("ex.ok", ["x"], score=10)], request(["x"]))
        self.assertEqual(p["install_order"], ["ex.ok"])
        self.assertEqual(reasons(p, "ex.a"), ["DEPENDENCY_UNRESOLVED: dependency 0: ex.missing is not in the catalogue"])
        self.assertEqual(reasons(p, "ex.b"), ["DEPENDENCY_UNRESOLVED: dependency 0: ex.lib is version 1.0.0, not 2.0.0"])
        self.assertTrue(reasons(p, "ex.c")[0].startswith("DEPENDENCY_INELIGIBLE"))

    def test_equal_scores_are_ambiguous_until_pinned_or_differentiated(self):
        cands = [cand("ex.a", ["x"], score=70), cand("ex.b", ["x"], score=70)]
        p = plan(cands, request(["x"]))
        self.assertEqual((p["status"], codes(p)), ("BLOCKED", ["AMBIGUOUS_CHOICE"]))
        self.assertEqual(p["install_order"], [])
        pinned = plan(cands, request(["x"], pins=[{"category": "x", "candidate": "ex.b"}]))
        self.assertEqual((pinned["status"], pinned["install_order"]), ("SELECTED", ["ex.b"]))
        self.assertEqual(plan(cands, request(["x"], exclude=["ex.a"]))["install_order"], ["ex.b"])
        cands[1]["ranking"]["coherence"] = 71  # a reviewed difference in the last criterion decides
        p = plan(cands, request(["x"]))
        self.assertEqual(p["install_order"], ["ex.b"])
        self.assertEqual(reasons(p, "ex.a"), ["RANKED_BELOW: ex.b is preferred for category x (coherence 71 > 70)"])

    def test_policy_order_decides_not_names(self):
        cands = [cand("ex.pbr-material", ["materials"], name="Example PBR BFCO Material", score=80, scores={"quality": 60}),
                 cand("ex.plain-material", ["materials"], score=10, scores={"quality": 61})]
        self.assertEqual(plan(cands, request(["materials"]))["install_order"], ["ex.plain-material"])
        cands[0]["ranking"]["quality"] = 62
        self.assertEqual(plan(cands, request(["materials"]))["install_order"], ["ex.pbr-material"])
        source = "".join(inspect.getsource(f) for f in (modops.plan_new_modlist, modops.plan_search, modops.plan_static_reasons,
                                                         modops.plan_candidates, modops.plan_request)).lower()
        self.assertNotIn("pbr", source)
        self.assertNotIn("bfco", source)

    def test_search_limit_fails_closed(self):
        cands = [cand("ex.a", ["x"], score=90, conflicts=[{"candidate": "ex.y", "reason": "synthetic"}]), cand("ex.b", ["x"], score=10),
                 cand("ex.y", ["y"])]
        self.assertEqual(plan(cands, request(["x", "y"]))["install_order"], ["ex.b", "ex.y"])
        p = plan(cands, request(["x", "y"], search_limit=2))
        self.assertEqual((p["status"], codes(p), p["install_order"]), ("BLOCKED", ["SEARCH_LIMIT_REACHED"], []))

    def test_exhaustion_explains_every_attempt(self):
        p = plan([cand("ex.a", ["x"], conflicts=[{"candidate": "ex.b", "reason": "synthetic"}]), cand("ex.b", ["y"])], request(["x", "y"]))
        self.assertEqual(codes(p), ["NO_COMPATIBLE_SELECTION"])
        self.assertIn("ex.b: CONFLICT: declared conflict with ex.a", p["blocked"][0]["detail"])

    def test_optional_category_is_filled_when_it_fits_and_skipped_when_not(self):
        cands = [cand("ex.a", ["x"]), cand("ex.snd", ["sound"], conflicts=[{"candidate": "ex.a", "reason": "synthetic"}]),
                 cand("ex.snd2", ["sound"], score=10)]
        p = plan(cands, request(["x"], ["sound"]))
        self.assertEqual(p["install_order"], ["ex.a", "ex.snd2"])
        p = plan(cands[:2], request(["x"], ["sound"]))
        self.assertEqual((p["status"], p["install_order"]), ("SELECTED", ["ex.a"]))
        self.assertEqual(p["categories"][1]["unfilled"], "optional; no eligible candidate fits the rest of the plan")

    def test_cross_file_references_block(self):
        p = plan(base_catalogue(), request(["weather"], pins=[{"category": "weather", "candidate": "ex.hud"}], exclude=["ex.nothing"],
                                           optional_dependencies=["ex.nowhere"]))
        self.assertEqual(sorted(codes(p)), ["EXCLUDE_UNKNOWN", "OPTIONAL_UNKNOWN", "PIN_INVALID"])
        p = plan(base_catalogue(), request(["interface"], optional_dependencies=["ex.sky-extras"]))
        self.assertEqual(codes(p), ["REQUESTED_OPTIONAL_UNUSED"])

    def test_any_of_uses_one_explicit_acyclic_witness(self):
        # ex.a needs ex.b; ex.b needs ex.a or ex.d. ex.a is already selected, but only ex.d gives an install order.
        cands = [cand("ex.a", ["x"], deps=[dep("ex.b")]), cand("ex.b", ["lib"], deps=[dep("ex.a", "ex.d")]), cand("ex.d", ["y"])]
        for req in (request(["x"]), request(["x", "y"]), request(["y", "x"])):  # ex.d new, or already selected for y
            with self.subTest(order=req["required_categories"]):
                p = plan(cands, req)
                self.assertEqual((p["status"], p["install_order"]), ("SELECTED", ["ex.d", "ex.b", "ex.a"]))
                self.assertEqual(p["dependencies"], [{"from": "ex.a", "to": "ex.b"}, {"from": "ex.b", "to": "ex.d"}])
                self.assertEqual([i["after"] for i in p["install_inputs"]], [[], ["ex.d"], ["ex.b"]])
                self.assertIn("required dependency of ex.b", p["selected"][0]["why"])
        # a satisfied alternative that is not the witness adds no edge: ex.c needs ex.a or ex.d, both selected anyway
        p = plan([cand("ex.a", ["x"], deps=[dep("ex.c")]), cand("ex.c", ["lib"], deps=[dep("ex.a", "ex.d")]), cand("ex.d", ["y"])],
                 request(["y", "x"]))
        self.assertEqual(p["dependencies"], [{"from": "ex.a", "to": "ex.c"}, {"from": "ex.c", "to": "ex.d"}])

    def test_ambiguity_needs_two_distinct_complete_plans(self):
        # equal ex.a and ex.b fill x, but ex.a conflicts with the only provider of y: the one complete plan is unambiguous
        p = plan([cand("ex.a", ["x"], conflicts=[{"candidate": "ex.y", "reason": "synthetic"}]), cand("ex.b", ["x"]), cand("ex.y", ["y"])],
                 request(["x", "y"]))
        self.assertEqual((p["status"], p["install_order"]), ("SELECTED", ["ex.b", "ex.y"]))
        self.assertTrue(reasons(p, "ex.a")[0].startswith("SEARCH_NO_COMPLETE_PLAN_WITH_IT"), reasons(p, "ex.a"))
        # equal ex.a (x, y) and ex.b (x, z) are both unavoidable: which one is credited with x changes nothing installed
        p = plan([cand("ex.a", ["x", "y"]), cand("ex.b", ["x", "z"])], request(["x", "y", "z"]))
        self.assertEqual((p["status"], p["install_order"]), ("SELECTED", ["ex.a", "ex.b"]))
        self.assertGreater(p["search"]["attempts"], 3)  # the tie check ran and was counted
        # an equal option that is already selected installs nothing more, so it is no real choice, whichever id sorts first
        for reused, other in (("ex.a", "ex.b"), ("ex.z", "ex.b")):
            with self.subTest(reused=reused):
                p = plan([cand(reused, ["x", "y"]), cand(other, ["y"])], request(["x", "y"]))
                self.assertEqual((p["status"], p["install_order"]), ("SELECTED", [reused]))
                self.assertEqual(reasons(p, other), [f"RANKED_BELOW: {reused} is preferred for category y (identical scores; "
                                                     f"{reused} was already selected)"])
        # two equal alternatives of one dependency that both complete the plan with different candidates are ambiguous
        p = plan([cand("ex.top", ["x"], deps=[dep("ex.l1", "ex.l2")]), cand("ex.l1", ["lib"]), cand("ex.l2", ["lib"])], request(["x"]))
        self.assertEqual((p["status"], codes(p), p["install_order"]), ("BLOCKED", ["AMBIGUOUS_CHOICE"], []))
        self.assertIn("a dependency of ex.top: ex.l1 and ex.l2", p["blocked"][0]["detail"])
        # a later tie of the plan is checked as well
        p = plan([cand("ex.a", ["x", "y"]), cand("ex.b", ["x", "z"]), cand("ex.w1", ["w"]), cand("ex.w2", ["w"])],
                 request(["x", "y", "z", "w"]))
        self.assertEqual(codes(p), ["AMBIGUOUS_CHOICE"])
        self.assertIn("category w: ex.w1 and ex.w2", p["blocked"][0]["detail"])
        self.assertIn("only in one: ex.w1; only in the other: ex.w2", p["blocked"][0]["detail"])

    def test_equally_ranked_plan_with_extra_candidates_is_not_a_rival(self):
        # the tie at x gives {a} or {a, b}: b adds nothing, whichever id sorts first
        for first, second in (("ex.a", "ex.b"), ("ex.b", "ex.a")):
            with self.subTest(first=first):
                p = plan([cand(first, ["x", "y"]), cand(second, ["x"])], request(["x", "y"]))
                self.assertEqual((p["status"], p["install_order"]), ("SELECTED", [first]))
                self.assertEqual(reasons(p, second), ["EQUAL_RANK_NOT_NEEDED: an equally ranked complete plan with it also has "
                                                      "every candidate of this plan"])
                self.assertEqual(p["search"]["tie_check"], {"complete_plans": 2, "candidate_sets": 2})
        # the extra candidate only appears in an equivalent plan's own tie: ex.b's any_of(ex.l1, ex.l2) comes first there
        p = plan([cand("ex.a", ["x", "y"], deps=[dep("ex.l1")]), cand("ex.b", ["x", "z"], deps=[dep("ex.l1", "ex.l2")]),
                  cand("ex.l1", ["lib"]), cand("ex.l2", ["lib"])], request(["x", "y", "z"]))
        self.assertEqual((p["status"], p["install_order"]), ("SELECTED", ["ex.l1", "ex.a", "ex.b"]))
        self.assertEqual(p["search"]["tie_check"], {"complete_plans": 3, "candidate_sets": 2})
        self.assertEqual(reasons(p, "ex.l2"), ["RANKED_BELOW: ex.l1 is preferred for a dependency of ex.b (identical scores; ex.l1 "
                                               "was already selected)"])

    def test_tie_check_is_within_the_search_limit(self):
        cands = [cand("ex.a", ["x", "y"]), cand("ex.b", ["x", "z"])]
        full = plan(cands, request(["x", "y", "z"]))
        needed = full["search"]["attempts"]
        self.assertEqual(plan(cands, request(["x", "y", "z"], search_limit=needed))["status"], "SELECTED")
        p = plan(cands, request(["x", "y", "z"], search_limit=3))  # the first plan needs 3 attempts, its tie check more
        self.assertEqual((p["status"], codes(p), p["install_order"]), ("BLOCKED", ["SEARCH_LIMIT_REACHED"], []))
        self.assertIn("a plan was found, but its equally ranked alternatives were not all checked", p["blocked"][0]["detail"])
        p = plan([cand("ex.a", ["x"]), cand("ex.b", ["x"])], request(["x"], search_limit=1))  # a real tie is not hidden either
        self.assertEqual((p["status"], codes(p)), ("BLOCKED", ["SEARCH_LIMIT_REACHED"]))

    def test_requested_optional_dependency_is_part_of_the_search(self):
        # only the lower-ranked ex.b declares the requested optional ex.d: the search takes ex.b and ex.d
        cands = [cand("ex.a", ["x"], score=90), cand("ex.b", ["x"], score=40, deps=[dep("ex.d", kind="optional")]), cand("ex.d", ["lib"])]
        p = plan(cands, request(["x"], optional_dependencies=["ex.d"]))
        self.assertEqual((p["status"], p["install_order"]), ("SELECTED", ["ex.d", "ex.b"]))
        self.assertEqual(p["selected"][0]["why"], ["requested optional dependency of ex.b"])
        self.assertIn("REQUESTED_OPTIONAL_UNUSED", reasons(p, "ex.a")[0])
        self.assertEqual(plan(cands, request(["x"]))["install_order"], ["ex.a"])
        # selected for a category, but no selected candidate declares it optional: blocked, not reported as used
        cands = [cand("ex.a", ["x"], score=90, deps=[dep("ex.d", kind="optional")],
                      conflicts=[{"candidate": "ex.y", "reason": "synthetic"}]),
                 cand("ex.b", ["x"], score=40), cand("ex.y", ["y"]), cand("ex.d", ["w"])]
        p = plan(cands, request(["x", "y", "w"], optional_dependencies=["ex.d"]))
        self.assertEqual((p["status"], codes(p)), ("BLOCKED", ["REQUESTED_OPTIONAL_UNUSED"]))
        self.assertIn("ex.d was requested, but no complete selection", p["blocked"][0]["detail"])
        self.assertEqual(plan(cands, request(["x", "y", "w"]))["install_order"], ["ex.b", "ex.d", "ex.y"])
        # nothing eligible declares it at all: blocked before the search
        p = plan([cand("ex.a", ["x"]), cand("ex.d", ["w"])], request(["x", "w"], optional_dependencies=["ex.d"]))
        self.assertEqual((codes(p), p["search"]["status"]), (["REQUESTED_OPTIONAL_UNUSED"], "NOT_RUN"))

    def test_reused_dependency_witnesses_are_tie_checked(self):
        # ex.a needs ex.b or ex.c, both already selected by ex.root; ex.b needs ex.a or the lower-ranked ex.d. With the witness
        # a -> b, b -> a would loop, so ex.d is added; the equally ranked reused witness a -> c needs only the 4 candidates.
        def graph(c_id):
            return [cand("ex.root", ["x"], deps=[dep("ex.a"), dep("ex.b"), dep(c_id)]), cand("ex.a", ["lib"], deps=[dep("ex.b", c_id)]),
                    cand("ex.b", ["lib"], deps=[dep("ex.a", "ex.d")]), cand(c_id, ["lib"]), cand("ex.d", ["lib"], score=40)]
        for c_id in ("ex.c", "ex.0"):  # the leaner witness sorts after, or before, the one that needs ex.d
            with self.subTest(c=c_id):
                p = plan(graph(c_id), request(["x"]))
                self.assertEqual((p["status"], p["install_order"]), ("SELECTED", [c_id, "ex.a", "ex.b", "ex.root"]))
                self.assertEqual(p["dependencies"], sorted([{"from": "ex.a", "to": c_id}, {"from": "ex.b", "to": "ex.a"},
                                                            {"from": "ex.root", "to": "ex.a"}, {"from": "ex.root", "to": "ex.b"},
                                                            {"from": "ex.root", "to": c_id}], key=lambda e: (e["from"], e["to"])))
                self.assertEqual(p["search"]["tie_check"], {"complete_plans": 2, "candidate_sets": 2})
                self.assertIn("ex.d", {r["id"] for r in p["rejected"]})
                # the tie check over the reused witness counts against the limit
                q = plan(graph(c_id), request(["x"], search_limit=p["search"]["attempts"] - 1))
                self.assertEqual((q["status"], codes(q)), ("BLOCKED", ["SEARCH_LIMIT_REACHED"]))
        # two reused witnesses that each need a different, equally ranked extra candidate are a real ambiguity
        p = plan([cand("ex.root", ["x"], deps=[dep("ex.a"), dep("ex.b"), dep("ex.c")]), cand("ex.a", ["lib"], deps=[dep("ex.b", "ex.c")]),
                  cand("ex.b", ["lib"], deps=[dep("ex.a", "ex.d")]), cand("ex.c", ["lib"], deps=[dep("ex.a", "ex.e")]),
                  cand("ex.d", ["lib"], score=40), cand("ex.e", ["lib"], score=40)], request(["x"]))
        self.assertEqual((p["status"], codes(p), p["install_order"]), ("BLOCKED", ["AMBIGUOUS_CHOICE"], []))
        self.assertIn("a dependency of ex.a: ex.b and ex.c", p["blocked"][0]["detail"])
        self.assertIn("only in one: ex.d; only in the other: ex.e", p["blocked"][0]["detail"])


if __name__ == "__main__":
    unittest.main()

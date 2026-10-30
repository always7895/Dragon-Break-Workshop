"""AUTO-S2a: the fixed baseline manifest, the toolchain machinery (tools/toolchain.py) and its gate in the pipeline (tools/autopilot.py).

Synthetic provisioning inputs; no network, MO2, game or saves. Native tests exercise the bounded Python process-tree
timeout and build a launcher in a disposable public-style tree, reading its resources without launching its UI.
The export test supplies an archive transport fixture and exercises the real payload filter and materializer.
"""
import base64
import contextlib
import copy
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import tarfile
import tempfile
import textwrap
import time
import unittest
from types import SimpleNamespace
from unittest import mock

from mo2fixture import modops  # noqa: F401  (puts tools/ on the path)

ROOT = Path(__file__).resolve().parents[1]
ap = modops.toolkit_sibling("autopilot")
autonomy = modops.toolkit_sibling("autonomy")
tc = ap.toolchain_module()          # the one module object the pipeline uses; patching it patches the pipeline's view too
RUN = "run-20261024T000000000Z-aaaaaaaa"
SYN = {"7zr.exe": b"synthetic extractor bytes", "7z2603-x64.exe": b"synthetic installer payload bytes", "7z.exe": b"synthetic seven zip executable",
       "7z.dll": b"synthetic seven zip library", "License.txt": b"synthetic license text"}


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def manifest_doc():
    return json.loads((ROOT / tc.BASELINE_PATH).read_bytes().decode("utf-8"))


def synthetic_manifest():
    """The committed manifest with synthetic sizes and hashes (the structure, URLs, roles and bounds are the real ones)."""
    doc = manifest_doc()
    entry = doc["tools"][0]
    for group in ("sources", "outputs"):
        for row in entry[group]:
            row["bytes"], row["sha256"] = len(SYN[row["file"]]), sha(SYN[row["file"]])
    entry["license"]["evidence_sha256"] = sha(SYN["License.txt"])
    return doc


def junction(link, target):
    """A directory junction (no privilege needed), or a skip when the volume cannot make one."""
    done = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], capture_output=True)
    if done.returncode != 0:
        raise unittest.SkipTest("a directory junction cannot be created here")


def tree(path):
    """{relative path: (kind, size, sha256 or None, file index)} of everything below `path`, links included as their own kind."""
    out = {}
    path = Path(path)
    if not path.exists():
        return out
    for item in sorted(path.rglob("*")):
        st = os.lstat(item)
        kind = "dir" if item.is_dir() and not item.is_symlink() else "file" if item.is_file() else "other"
        out[item.relative_to(path).as_posix()] = (kind, st.st_size, sha(item.read_bytes()) if kind == "file" else None, st.st_ino)
    return out


class StandIn:
    """What modops.py is to toolchain.py, with synthetic pins and a synthetic bootstrap: no network, no native process. `run_cli` also stands in for the child that
    provision_baseline starts (`python -I -B toolchain.py ensure-tools --root R`): it records what the child would have been given and runs `bootstrap(R)` in this process."""
    __file__ = str(ROOT / "tools" / "modops.py")
    ModopsError = modops.ModopsError
    seven_zip_root = staticmethod(modops.seven_zip_root)
    _seven_zip_plain_root = staticmethod(modops._seven_zip_plain_root)
    toolkit_sibling = staticmethod(modops.toolkit_sibling)
    ni_lookup = staticmethod(modops.ni_lookup)

    def __init__(self, manifest):
        entry = manifest["tools"][0]
        self.SEVEN_ZIP_BOOTSTRAP = {"tag": entry["version"], **{r["file"]: (r["url"], r["bytes"], r["sha256"]) for r in entry["sources"]}}
        self.SEVEN_ZIP_OUTPUT_PINS = {r["file"]: (r["bytes"], r["sha256"]) for r in entry["outputs"]}
        self.SEVEN_ZIP_MAX_TIME, self.SEVEN_ZIP_MAX_OUTPUT = entry["limits"]["seconds"], entry["limits"]["output_bytes"]
        self.SEVEN_ZIP = str(Path(tempfile.gettempdir()) / "modops-s2a-no-such-configured-7z" / "7z.exe")
        self.bootstrap, self.child_calls, self.configured_seen, self.global_seen, self.run_calls = self.publish, 0, [], [], []
        self.run_result, self.child_exit = (0, b"ok"), 0

    def _seven_zip_managed_valid(self, root):
        return Path(root) / "7z.exe" if (Path(root) / "receipt.json").is_file() else None

    @staticmethod
    def stage_files(stage, names=None):
        for name in names or SYN:
            (stage / name).write_bytes(SYN[name])
        (stage / "receipt.json").write_bytes(b"{}")

    def publish(self, target):
        stage = target.parent / (".7zip-stage-" + secrets.token_hex(16))
        stage.mkdir()
        self.stage_files(stage)
        os.replace(stage, target)

    def run_cli(self, tag, argv, stdin, cwd, env, timeout, on_event=None, limit=None):
        self.run_calls.append({"tag": tag, "argv": argv, "cwd": cwd, "env": env, "timeout": timeout, "limit": limit})
        if "ensure-tools" in argv:
            self.child_calls += 1
            self.configured_seen.append(Path(env["MODOPS_7Z"]).exists())
            self.global_seen.append(self.SEVEN_ZIP)
            try:
                self.bootstrap(Path(argv[argv.index("--root") + 1]))
            except modops.ModopsError as exc:
                if exc.code.startswith("TOOLCHAIN_"):
                    raise                                   # an error of the bounded runner itself, not of the child
                return 1, b""
            return self.child_exit, b"7-Zip ready: synthetic\n"
        return self.run_result


class Fixture(unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.tmp = Path(tempfile.mkdtemp(prefix="s2a-", dir=os.environ.get("TEST_TMP") or None)).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.manifest = synthetic_manifest()
        self.api = StandIn(self.manifest)
        self.tools = self.tmp / "tools"
        self.target = self.tools / "7zip"
        # S2a fixtures contain synthetic native bytes, never a real supply-chain
        # admission. S2b tests separately exercise each gate without these mocks.
        for name in ("supply_chain_gate", "bootstrap_preflight", "scan_evidence_gate"):
            patcher = mock.patch.object(tc, name, return_value={})
            patcher.start()
            self.addCleanup(patcher.stop)

    def provision(self, guard=None, **kw):
        with mock.patch.object(tc, "load_baseline", return_value=self.manifest):
            return tc.provision_baseline(self.api, self.manifest, kw.pop("root", self.target), before_mutation=guard or (lambda: None), run_id=RUN, **kw)

    def run_tool(self, entry, root, workspace, *, args=None, **kw):
        recipe = ["l", "-slt", "-sccUTF-8", "--", str(root / "7z2603-x64.exe")] if args is None else args
        with mock.patch.object(tc, "load_baseline", return_value=self.manifest):
            return tc.run_tool(self.api, entry, root, recipe, workspace, **kw)

    def stopped(self, code, fn):
        with self.assertRaises(ap.Stop) as caught:
            fn()
        self.assertEqual(caught.exception.code, code)
        return caught.exception

    def refused(self, code, fn):
        with self.assertRaises(tc.ToolchainError) as caught:
            fn()
        self.assertEqual(caught.exception.code, code)
        return caught.exception


class ManifestTests(Fixture):
    def test_baseline_manifest_is_fixed_and_candidate_agnostic(self):
        raw = (ROOT / tc.BASELINE_PATH).read_bytes()
        self.assertEqual(sha(raw), tc.BASELINE_MANIFEST_SHA256, "the committed manifest bytes are the pinned ones")
        self.assertNotIn(b"\r", raw)
        loaded = tc.load_baseline()
        self.assertEqual((loaded["manifest"], loaded["scope"]), ("baseline", "candidate_agnostic_baseline"))
        self.assertTrue(all(entry["condition"] == "none" for entry in loaded["tools"]), "no tool is conditional on a candidate")
        self.assertIsNone(tc.pins_problem(loaded, modops))
        # the pins restate modops.py exactly (nothing is pinned a second time in code)
        entry = loaded["tools"][0]
        self.assertEqual(entry["version"], modops.SEVEN_ZIP_BOOTSTRAP["tag"])
        self.assertEqual({r["file"]: (r["url"], r["bytes"], r["sha256"]) for r in entry["sources"]},
                         {n: v for n, v in modops.SEVEN_ZIP_BOOTSTRAP.items() if n != "tag"})
        self.assertEqual({r["file"]: (r["bytes"], r["sha256"]) for r in entry["outputs"]}, modops.SEVEN_ZIP_OUTPUT_PINS)
        self.assertEqual(entry["limits"], {"seconds": modops.SEVEN_ZIP_MAX_TIME, "output_bytes": modops.SEVEN_ZIP_MAX_OUTPUT})
        # one changed byte, an appended newline, a BOM, a duplicate key or a non-finite number: not the fixed manifest
        for other in (raw[:-2] + b" \n", raw + b"\n", b"\xef\xbb\xbf" + raw, raw.replace(b"\n", b"\r\n")):
            self.refused("TOOLCHAIN_MANIFEST_NOT_FIXED", lambda other=other: tc.load_baseline(raw=other))
        self.refused("TOOLCHAIN_MANIFEST_UNREADABLE", lambda: tc.parse_manifest(b'{"a": 1, "a": 2}'))
        self.refused("TOOLCHAIN_MANIFEST_UNREADABLE", lambda: tc.parse_manifest(b'{"a": NaN}'))
        self.refused("TOOLCHAIN_MANIFEST_UNREADABLE", lambda: tc.parse_manifest(b"\xef\xbb\xbf{}"))
        with mock.patch.object(tc, "BASELINE_MANIFEST_SHA256", "f" * 64):
            self.refused("TOOLCHAIN_MANIFEST_NOT_FIXED", tc.load_baseline)
            self.stopped("TOOL_MISSING", ap.baseline_manifest)

    def test_manifest_pins_must_equal_the_bootstrap_pins(self):
        for label, change in (("PINS_VERSION", lambda api: api.SEVEN_ZIP_BOOTSTRAP.update(tag="26.04")),
                              ("PINS_SOURCES", lambda api: api.SEVEN_ZIP_BOOTSTRAP.update({"7zr.exe": ("https://github.com/ip7z/7zip/releases/download/26.03/7zr.exe", 1, "a" * 64)})),
                              ("PINS_OUTPUTS", lambda api: api.SEVEN_ZIP_OUTPUT_PINS.update({"7z.dll": (1, "a" * 64)})),
                              ("PINS_LIMITS", lambda api: setattr(api, "SEVEN_ZIP_MAX_TIME", 1))):
            with self.subTest(label):
                api = StandIn(self.manifest)
                self.assertIsNone(tc.pins_problem(self.manifest, api))
                change(api)
                self.assertEqual(tc.pins_problem(self.manifest, api), label)
                self.refused("TOOLCHAIN_PINS_DIVERGE", lambda api=api: tc.provision_baseline(api, self.manifest, self.target, before_mutation=lambda: None, run_id=RUN))
        self.assertFalse(self.tools.exists(), "a divergence is refused before any write")
        with mock.patch.dict(modops.SEVEN_ZIP_OUTPUT_PINS, {"7z.dll": (1, "a" * 64)}):
            self.stopped("TOOL_MISSING", ap.baseline_manifest)

    def test_baseline_contains_only_discovery_and_planning_minimum(self):
        loaded = tc.load_baseline()
        self.assertEqual(tc.BASELINE_ROLES, ("hardware_capture", "source_discovery", "catalogue_processing", "plan_calculation"))
        self.assertEqual(tc.BASELINE_TOOLS, ("7zip",))
        self.assertEqual([t["name"] for t in loaded["tools"]], ["7zip"], "the minimum is the pinned 7-Zip; the standard-library Python is the runtime, not a tool")
        entry = loaded["tools"][0]
        self.assertEqual((entry["role"], entry["executable"], entry["route"]), ("catalogue_processing", "7z.exe", "seven_zip_bootstrap"))
        self.assertIn(entry["role"], tc.BASELINE_ROLES)
        self.assertEqual(sorted(r["file"] for r in entry["sources"] + entry["outputs"]), sorted(["7zr.exe", "7z2603-x64.exe", "7z.exe", "7z.dll", "License.txt"]))
        text = (ROOT / tc.BASELINE_PATH).read_text("utf-8").lower()
        for word in tc.MOD_CONDITIONED_TERMS:
            self.assertNotIn(word, text, word)
        self.assertEqual(tc.MOD_CONDITIONED_TERMS, ("sorter", "loot", "xedit", "sseedit", "tes5edit", "skse", "plugin", "behavior", "behaviour", "nemesis", "pandora", "lod",
                                                    "texgen", "shader", "cache", "animation", "generator", "patcher", "synthesis", "bodyslide", "fnis", "dyndolod"))
        # an extra tool with a baseline role but outside the closed list is not part of the baseline either
        extra = copy.deepcopy(manifest_doc())
        extra["tools"].append(dict(copy.deepcopy(extra["tools"][0]), name="fooutil"))
        self.refused("TOOLCHAIN_NOT_BASELINE", lambda: tc.validate_baseline(extra))
        extra["tools"][1]["name"], extra["tools"][1]["role"] = "7zip", "unlisted_role"
        self.refused("TOOLCHAIN_NOT_BASELINE", lambda: tc.validate_baseline(extra))
        extra["tools"][1]["role"] = "catalogue_processing"
        self.refused("TOOLCHAIN_MANIFEST_INVALID", lambda: tc.validate_baseline(extra))   # the same tool twice
        self.assertIsNone(tc.validate_baseline(manifest_doc()))

    def test_baseline_rejects_mod_conditioned_tool(self):
        base = manifest_doc()
        cases = [("name", name) for name in ("pandora", "loot", "xedit", "SSEEdit", "synthesis", "dyndolod", "texgen", "bodyslide", "nemesis", "skse64-loader", "shader-cache",
                                             "animation-tool", "lod-generator", "behavior-patcher", "mod-sorter")]
        cases += [("role", role) for role in ("sorter", "skse_plugin", "xedit", "behavior", "lod", "texgen", "shader", "cache", "animation", "generator")]
        cases += [("condition", cond) for cond in ("candidate", "mod:12345", "selected", "if-needed")]
        for field, value in cases:
            with self.subTest(field=field, value=value):
                doc = copy.deepcopy(base)
                doc["tools"][0][field] = value
                self.refused("TOOLCHAIN_MOD_CONDITIONED", lambda doc=doc: tc.validate_baseline(doc))
        # an added entry is judged the same way, and the real one still passes next to nothing else
        doc = copy.deepcopy(base)
        doc["tools"].append(dict(copy.deepcopy(base["tools"][0]), name="xedit"))
        self.refused("TOOLCHAIN_MOD_CONDITIONED", lambda: tc.validate_baseline(doc))
        # reaching the pipeline: a manifest that carries one is no baseline at all
        with mock.patch.object(tc, "BASELINE_MANIFEST_SHA256", sha(json.dumps(doc).encode("utf-8"))), mock.patch.object(tc, "_read_plain", return_value=json.dumps(doc).encode("utf-8")):
            self.refused("TOOLCHAIN_MOD_CONDITIONED", tc.load_baseline)
            self.stopped("TOOL_MISSING", ap.baseline_manifest)

    def test_manifest_requires_version_hash_license_and_source(self):
        base = manifest_doc()
        required = [("version",), ("role",), ("condition",), ("route",), ("publisher",), ("source_url",), ("license",), ("license", "id"), ("license", "evidence_file"),
                    ("license", "evidence_sha256"), ("sources",), ("outputs",), ("executable",), ("receipt_file",), ("limits",), ("limits", "seconds"), ("limits", "output_bytes"),
                    ("sources", 0, "url"), ("sources", 0, "bytes"), ("sources", 0, "sha256"), ("sources", 0, "file"), ("outputs", 0, "bytes"), ("outputs", 0, "sha256"),
                    ("outputs", 2, "file")]

        def walk(doc, path):
            node = doc["tools"][0]
            for step in path[:-1]:
                node = node[step]
            return node, path[-1]
        for path in required:
            with self.subTest(missing=path):
                doc = copy.deepcopy(base)
                node, key = walk(doc, path)
                del node[key]
                self.refused("TOOLCHAIN_MANIFEST_INVALID", lambda doc=doc: tc.validate_baseline(doc))
        wrong = [(("version",), 26), (("version",), "26.x"), (("version",), ""), (("source_url",), "http://github.com/ip7z/7zip/releases/tag/26.03"),
                 (("source_url",), "https://example.com/ip7z/7zip/releases/tag/26.03"), (("source_url",), "https://user:pw@github.com/a/b"),
                 (("sources", 0, "url"), "https://github.com/ip7z/7zip/releases/download/26.03/other.exe"), (("sources", 0, "url"), "ftp://github.com/x/7zr.exe"),
                 (("sources", 0, "sha256"), "AD4C82FADCBDF93C03B4FC440F300509C7D60C5C2F4D183E35D9D70D6957037D"), (("sources", 0, "sha256"), "abc"),
                 (("sources", 0, "bytes"), True), (("sources", 0, "bytes"), 0), (("sources", 0, "bytes"), "602624"), (("sources", 0, "bytes"), 602624.0),
                 (("outputs", 0, "sha256"), None), (("outputs", 0, "bytes"), -1), (("outputs", 0, "file"), "..\\7z.exe"), (("outputs", 0, "file"), "sub/7z.exe"),
                 (("license", "id"), ""), (("license", "evidence_sha256"), "0" * 64), (("license", "evidence_file"), "7z.dll"), (("license", "evidence_file"), "Missing.txt"),
                 (("executable",), "7zz.exe"), (("limits", "seconds"), 0), (("limits", "seconds"), 99999), (("limits", "output_bytes"), 1 << 40), (("route",), "downloader"),
                 (("receipt_file",), "7z.exe"), (("name",), 7), (("outputs", 1, "file"), "NUL.exe"), (("outputs", 1, "file"), "CON"), (("outputs", 1, "file"), "7z.dll."), (("publisher",), " padded "),
                 (("publisher",), "tab	here"), (("name",), "x" * 41), (("license", "id"), "x" * 201), (("role",), None), (("revision",), 1)]
        wrong.extend([(("executable",), []), (("executable",), {}), (("executable",), None)])
        for path, value in wrong:
            with self.subTest(wrong=path, value=value):
                doc = copy.deepcopy(base)
                node, key = walk(doc, path)
                node[key] = value
                self.refused("TOOLCHAIN_MANIFEST_INVALID", lambda doc=doc: tc.validate_baseline(doc))
        for label, change in (("an extra tool key", lambda d: d["tools"][0].update(extra=1)), ("an extra file key", lambda d: d["tools"][0]["outputs"][0].update(extra=1)),
                              ("an extra top key", lambda d: d.update(extra=1)), ("a missing top key", lambda d: d.pop("revision")), ("another scope", lambda d: d.update(scope="selected")),
                              ("another schema", lambda d: d.update(schema="modops.tool-manifest.v2")), ("a boolean revision", lambda d: d.update(revision=True)),
                              ("no tools", lambda d: d.update(tools=[])), ("tools not a list", lambda d: d.update(tools={}))):
            with self.subTest(label):
                doc = copy.deepcopy(base)
                change(doc)
                self.refused("TOOLCHAIN_MANIFEST_INVALID", lambda doc=doc: tc.validate_baseline(doc))
        self.assertIsNone(tc.validate_baseline(base))


class ToolBytesTests(Fixture):
    def make_tool(self, root=None):
        root = root or self.target
        root.mkdir(parents=True)
        StandIn.stage_files(root)
        return root

    def entry(self):
        return tc.baseline_entry(self.manifest)

    def test_tool_bytes_rehashed_before_use(self):
        entry, root = self.entry(), self.make_tool()
        workspace = tc.Workspace(self.tmp, RUN)
        hashed = []
        real = tc._hash_file

        def spy(path, size):
            hashed.append(Path(path).name)
            return real(path, size)
        with mock.patch.object(tc, "_hash_file", spy):
            first = self.run_tool(entry, root, workspace, seconds=5)
            once = len(hashed)
            self.run_tool(entry, root, workspace, seconds=5)
        self.assertEqual(first["exit_code"], 0)
        self.assertGreaterEqual(once, 2 * 5, "every declared file is hashed before and after the run")
        self.assertEqual(len(hashed), 2 * once, "nothing is cached between two uses")
        self.assertEqual(len(self.api.run_calls), 2)
        self.assertEqual(self.api.run_calls[0]["argv"], [str(root / "7z.exe"), "l", "-slt", "-sccUTF-8", "--", str(root / "7z2603-x64.exe")])
        # one changed byte of the same size, a changed size, an extra file, a missing file and a hard link: no process starts
        calls = len(self.api.run_calls)
        exe = root / "7z.exe"
        original = exe.read_bytes()
        for label, code, damage, repair in (
                ("flip", "TOOLCHAIN_TOOL_HASH_MISMATCH", lambda: exe.write_bytes(original[:-1] + b"X"), lambda: exe.write_bytes(original)),
                ("grow", "TOOLCHAIN_TOOL_HASH_MISMATCH", lambda: exe.write_bytes(original + b"!"), lambda: exe.write_bytes(original)),
                ("extra", "TOOLCHAIN_TOOL_UNDECLARED", lambda: (root / "extra.dll").write_bytes(b"x"), lambda: (root / "extra.dll").unlink()),
                ("missing", "TOOLCHAIN_TOOL_MISSING", lambda: (root / "7z.dll").rename(root / "7z.dll.moved"), lambda: (root / "7z.dll.moved").rename(root / "7z.dll")),
                ("receipt", "TOOLCHAIN_TOOL_MISSING", lambda: (root / "receipt.json").unlink(), lambda: (root / "receipt.json").write_bytes(b"{}")),
                ("receipt is a folder", "TOOLCHAIN_TOOL_HASH_MISMATCH", lambda: ((root / "receipt.json").unlink(), (root / "receipt.json").mkdir()),
                 lambda: ((root / "receipt.json").rmdir(), (root / "receipt.json").write_bytes(b"{}"))),
                ("link", "TOOLCHAIN_TOOL_HASH_MISMATCH", lambda: os.link(exe, self.tmp / "second-name"), lambda: (self.tmp / "second-name").unlink())):
            with self.subTest(label):
                damage()
                try:
                    self.refused(code, lambda: self.run_tool(entry, root, workspace, seconds=5))
                    self.assertEqual(len(self.api.run_calls), calls, "the refusal comes before the process")
                finally:
                    repair()
        self.run_tool(entry, root, workspace, seconds=5)    # control: repaired, it runs again
        # bytes that change while the tool runs are found after it ends
        self.api.run_cli = lambda *a, **k: (exe.write_bytes(original[:-1] + b"Y"), (0, b""))[1]
        self.refused("TOOLCHAIN_TOOL_CHANGED", lambda: self.run_tool(entry, root, workspace, seconds=5))

    def test_replaced_file_with_identical_bytes_and_timestamp_is_refused(self):
        root = self.make_tool()
        victim = root / "7z.exe"
        real_open = open
        for when in ("before_open", "after_read"):
            with self.subTest(when=when):
                before = os.stat(victim)
                def replace():
                    replacement = root / "replacement.bin"
                    with real_open(replacement, "wb") as fh:
                        fh.write(SYN["7z.exe"])
                    os.utime(replacement, ns=(before.st_atime_ns, before.st_mtime_ns))
                    os.replace(replacement, victim)
                @contextlib.contextmanager
                def swapping_open(path, *args, **kw):
                    if Path(path) == victim and when == "before_open":
                        replace()
                    with real_open(path, *args, **kw) as fh:
                        yield fh
                    if Path(path) == victim and when == "after_read":
                        replace()
                with mock.patch("builtins.open", swapping_open):
                    self.refused("TOOLCHAIN_TOOL_HASH_MISMATCH", lambda: tc._hash_file(victim, len(SYN["7z.exe"])))
                self.assertEqual(victim.read_bytes(), SYN["7z.exe"])
                self.assertEqual(os.stat(victim).st_mtime_ns, before.st_mtime_ns)

    def test_the_pipeline_rehashes_the_pinned_payload_on_every_use(self):
        root = self.tmp / "managed"
        root.mkdir()
        valid = mock.Mock(return_value=root / "7z.exe")
        with mock.patch.object(modops, "seven_zip_root", return_value=root), mock.patch.object(modops, "_seven_zip_managed_valid", valid), \
                mock.patch.object(modops, "_seven_zip_download", side_effect=AssertionError("no bootstrap")):
            with ap.offline_seven_zip():
                before = valid.call_count
                self.assertEqual(modops.ensure_seven_zip(), root / "7z.exe")
                self.assertEqual(modops.ensure_seven_zip(), root / "7z.exe")
                self.assertEqual(valid.call_count, before + 2, "the receipt and every pinned byte are checked at each use")
                valid.return_value = None
                self.stopped("TOOL_MISSING", modops.ensure_seven_zip)

    def test_run_inputs_are_closed(self):
        entry, root = self.entry(), self.make_tool()
        workspace = tc.Workspace(self.tmp, RUN)
        for args, seconds, extra in ((["a\x00b"], 5, {}), ("l", 5, {}), ([1], 5, {}), (["l"], 0, {}), (["l"], entry["limits"]["seconds"] + 1, {}), (["l"], True, {}),
                                     (["l"], 5, {"stdout_limit": 0}), (["l"], 5, {"stdout_limit": entry["limits"]["output_bytes"] + 1})):
            with self.subTest(args=args, seconds=seconds, extra=extra):
                self.refused("TOOLCHAIN_RUN_INVALID", lambda: self.run_tool(entry, root, workspace, args=args, seconds=seconds, **extra))
        self.assertEqual(self.api.run_calls, [])

    def test_require_baseline_is_ready_only_when_route_and_manifest_agree(self):
        entry, root = self.entry(), self.make_tool()
        with mock.patch.object(tc, "baseline_manifest", return_value=self.manifest):
            self.assertEqual(tc.require_baseline(self.api, root), root / "7z.exe")
            (root / "7z.dll").write_bytes(b"other bytes")
            self.refused("TOOLCHAIN_TOOL_HASH_MISMATCH", lambda: tc.require_baseline(self.api, root))
            (root / "7z.dll").write_bytes(SYN["7z.dll"])
            (root / "receipt.json").unlink()
            self.refused("TOOLCHAIN_TOOL_MISSING", lambda: tc.require_baseline(self.api, root))
            self.refused("TOOLCHAIN_TOOL_MISSING", lambda: tc.require_baseline(self.api, self.tmp / "nowhere"))
            (root / "receipt.json").write_bytes(b"{}")
            self.api._seven_zip_managed_valid = lambda folder: Path(folder) / "7z.dll"
            self.refused("TOOLCHAIN_TOOL_MISSING", lambda: tc.require_baseline(self.api, root))
            del self.api._seven_zip_managed_valid
            self.assertEqual(tc.require_baseline(self.api, root), root / "7z.exe", "control")

    def test_a_tool_folder_that_is_a_junction_is_not_a_tool_folder(self):
        entry, root = self.entry(), self.make_tool()
        link = self.tmp / "linked-tool"
        junction(link, root)
        self.refused("TOOLCHAIN_ROOT_UNSAFE", lambda: tc.verify_tool(entry, link))
        self.refused("TOOLCHAIN_TOOL_MISSING", lambda: tc.verify_tool(entry, self.tmp / "nowhere"))
        self.assertEqual(tc.verify_tool(entry, root)["path"], root / "7z.exe", "control")



class RunTests(Fixture):
    def test_timeout_kills_owned_process_tree(self):
        if os.name != "nt":
            self.skipTest("kill-on-close job objects are Windows only")
        script, pidfile = self.tmp / "tree.py", self.tmp / "grandchild.pid"
        script.write_text(textwrap.dedent('''
            import os, subprocess, sys, time
            pidfile = sys.argv[1]
            subprocess.Popen([sys.executable, "-I", "-c", "import os, sys, time; open(sys.argv[1], 'w').write(str(os.getpid())); time.sleep(300)", pidfile])
            for _ in range(600):
                if os.path.exists(pidfile) and os.path.getsize(pidfile) > 0:
                    break
                time.sleep(0.05)
            time.sleep(300)
        '''), encoding="utf-8")
        env = {"SystemRoot": os.environ.get("SystemRoot", ""), "TEMP": str(self.tmp), "TMP": str(self.tmp)}
        started = time.monotonic()
        exc = self.refused("TOOLCHAIN_TIMEOUT", lambda: tc.run_bounded(modops, [sys.executable, "-I", str(script), str(pidfile)], self.tmp, env, 8, 4096))
        self.assertLess(time.monotonic() - started, 60, "the run ended at its deadline, not when the children ended")
        self.assertTrue(pidfile.is_file() and pidfile.stat().st_size > 0, "the grandchild was running when the deadline came (inconclusive otherwise)")
        pid = int(pidfile.read_text("ascii"))
        self.addCleanup(self.end_leftover, pid)    # only does something if the assertion below is about to fail
        self.assertNotEqual(pid, os.getpid())
        self.assertFalse(self.alive(pid), "the whole tree is gone, the grandchild included")
        self.assertIn("TOOLCHAIN_TIMEOUT", str(exc))

    def end_leftover(self, pid):
        """A grandchild that outlived the run is a Python process of this test: end it (by PID, after checking the image name) so a failing test leaves nothing behind."""
        if self.alive(pid):
            listing = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"], capture_output=True, text=True).stdout.lower()
            if "python" in listing:
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)], capture_output=True)

    @staticmethod
    def alive(pid):
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.OpenProcess.argtypes, k32.OpenProcess.restype = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD], wintypes.HANDLE
        k32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
        k32.CloseHandle.argtypes = [wintypes.HANDLE]
        handle = k32.OpenProcess(0x1000, False, pid)   # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        try:
            code = wintypes.DWORD()
            return bool(k32.GetExitCodeProcess(handle, ctypes.byref(code))) and code.value == 259   # STILL_ACTIVE
        finally:
            k32.CloseHandle(handle)

    def test_a_run_error_is_a_fixed_toolchain_code(self):
        def failing(*a, **k):
            raise modops.ModopsError("TOOLCHAIN_CLEANUP_UNPROVEN", "text that names a private folder")
        self.api.run_cli = failing
        exc = self.refused("TOOLCHAIN_CLEANUP_UNPROVEN", lambda: tc.run_bounded(self.api, ["x"], self.tmp, {}, 1, 1))
        self.assertNotIn("private folder", str(exc))
        self.api.run_cli = mock.Mock(side_effect=modops.ModopsError("OTHER", "x"))
        self.refused("TOOLCHAIN_RUN_FAILED", lambda: tc.run_bounded(self.api, ["x"], self.tmp, {}, 1, 1))

    def tool(self):
        root = self.target
        root.mkdir(parents=True)
        StandIn.stage_files(root)
        return tc.baseline_entry(self.manifest), root

    def test_working_directory_and_outputs_are_owned(self):
        entry, root = self.tool()
        workspace = tc.Workspace(self.tmp, RUN)
        result = self.run_tool(entry, root, workspace, seconds=5)
        self.assertEqual(result["outputs"], [])
        self.assertEqual(self.api.run_calls[-1]["cwd"], str(workspace.path))
        self.assertFalse(any(k in self.api.run_calls[-1]["env"] for k in ("PATH", "GITHUB_TOKEN", "PYTHONPATH")))
        workspace.discard()
        self.assertFalse(workspace.path.exists())

        # Declared outputs can be inspected, but observation is not deletion authority.
        workspace = tc.Workspace(self.tmp, RUN)
        output = workspace.output("result.txt")
        output.write_bytes(b"declared output")
        self.assertEqual(workspace.collect({"result.txt": 100}), [{"file": "result.txt", "bytes": 15, "sha256": sha(b"declared output")}])
        before = tree(workspace.path)
        self.refused("TOOLCHAIN_ROLLBACK_RETAINED", workspace.discard)
        self.assertEqual(tree(workspace.path), before)
        self.refused("TOOLCHAIN_OUTPUT_UNDECLARED", lambda: workspace.collect({"result.txt": 10}))
        foreign = workspace.path / "foreign.txt"
        foreign.write_bytes(b"foreign")
        self.refused("TOOLCHAIN_OUTPUT_UNDECLARED", lambda: workspace.collect({"result.txt": 100}))
        for name in ("..\\x.txt", "a/b.txt", "..", "", ".hidden", "x.txt.", "NUL", "CON.txt", "COM1.bin"):
            with self.subTest(name=name):
                self.refused("TOOLCHAIN_WORKDIR_INVALID", lambda: workspace.output(name))
        self.refused("TOOLCHAIN_WORKDIR_INVALID", lambda: tc.Workspace(self.tmp, "../escape"))
        self.refused("TOOLCHAIN_ROOT_UNSAFE", lambda: tc.Workspace(self.tmp / "no-such-parent", RUN))

    def test_only_read_only_pinned_archive_listing_is_admitted(self):
        entry, root = self.tool()
        workspace = tc.Workspace(self.tmp, RUN)
        for args in (["x", str(root / "7z2603-x64.exe"), "-o" + str(self.tmp / "outside")],
                     ["l", "-slt", "-sccUTF-8", "--", str(self.tmp / "foreign.7z")],
                     ["l", "-slt", "-sccUTF-8", "-o" + str(self.tmp / "outside"), "--", str(root / "7z2603-x64.exe")]):
            with self.subTest(args=args):
                self.refused("TOOLCHAIN_RUN_INVALID", lambda: self.run_tool(entry, root, workspace, args=args, seconds=5))
        self.refused("TOOLCHAIN_RUN_INVALID", lambda: self.run_tool(entry, root, workspace, seconds=5, outputs={"out.bin": 10}))
        altered = copy.deepcopy(entry)
        altered["executable"] = "7z.dll"
        self.refused("TOOLCHAIN_MANIFEST_NOT_FIXED", lambda: self.run_tool(altered, root, workspace, seconds=5))
        self.assertEqual(self.api.run_calls, [])

    def test_a_replaced_working_directory_is_not_run_in_and_discard_keeps_foreign_files(self):
        entry, root = self.tool()
        workspace = tc.Workspace(self.tmp, RUN)
        shutil.rmtree(workspace.path)
        workspace.path.mkdir()                                     # same name, new directory, no marker
        calls = len(self.api.run_calls)
        self.refused("TOOLCHAIN_WORKDIR_CHANGED", lambda: self.run_tool(entry, root, workspace, seconds=5))
        self.assertEqual(len(self.api.run_calls), calls, "no process starts in a directory this module did not create")
        shutil.rmtree(workspace.path)
        # Inspecting output must never grant authority to remove another writer's bytes.
        owned = tc.Workspace(self.tmp, RUN)
        (owned.path / "out.bin").write_bytes(b"data")
        self.assertEqual(owned.collect({"out.bin": 10})[0]["bytes"], 4)
        (owned.path / "foreign.txt").write_bytes(b"not ours")
        self.refused("TOOLCHAIN_ROLLBACK_RETAINED", owned.discard)
        self.assertEqual((owned.path / "foreign.txt").read_bytes(), b"not ours")
        self.assertEqual((owned.path / "out.bin").read_bytes(), b"data", "nothing is removed unless the directory holds nothing else")
        self.assertTrue((owned.path / tc.WORK_MARKER).exists())
        (owned.path / "foreign.txt").unlink()
        self.refused("TOOLCHAIN_ROLLBACK_RETAINED", owned.discard)
        self.assertEqual((owned.path / "out.bin").read_bytes(), b"data")
        clean = tc.Workspace(self.tmp, RUN)
        clean.discard()
        self.assertFalse(clean.path.exists())


class WorkspaceTamperTests(Fixture):
    def test_the_directory_and_the_marker_must_be_the_ones_created_here(self):
        workspace = tc.Workspace(self.tmp, RUN)
        workspace.check()
        marker_bytes = workspace.marker.read_bytes()
        # the same bytes in another file: not the marker that was created
        copy_ = workspace.path / "marker.copy"
        copy_.write_bytes(marker_bytes)
        os.replace(copy_, workspace.marker)
        self.refused("TOOLCHAIN_WORKDIR_CHANGED", workspace.check)
        # the same file with other bytes
        fresh = tc.Workspace(self.tmp, RUN)
        with open(fresh.marker, "ab") as fh:
            fh.write(b"extra")
        self.refused("TOOLCHAIN_WORKDIR_CHANGED", fresh.check)
        # a marker that is a folder, or gone
        other = tc.Workspace(self.tmp, RUN)
        other.marker.unlink()
        other.marker.mkdir()
        self.refused("TOOLCHAIN_WORKDIR_CHANGED", other.check)
        # the directory moved away and another created under its name with an identical marker
        moved = tc.Workspace(self.tmp, RUN)
        stash = self.tmp / "moved-away"
        os.rename(moved.path, stash)
        moved.path.mkdir()
        moved.marker.write_bytes(moved.marker_raw)
        self.refused("TOOLCHAIN_WORKDIR_CHANGED", moved.check)

    def test_a_workspace_is_made_only_in_a_plain_folder(self):
        real = self.tmp / "real"
        real.mkdir()
        link = self.tmp / "link"
        junction(link, real)
        self.refused("TOOLCHAIN_ROOT_UNSAFE", lambda: tc.Workspace(link, RUN))
        self.assertEqual(list(real.iterdir()), [], "nothing was created behind the junction")
        self.refused("TOOLCHAIN_ROOT_UNSAFE", lambda: tc.Workspace("relative-folder", RUN))
        self.refused("TOOLCHAIN_ROOT_UNSAFE", lambda: tc.Workspace(real / ".." / "real", RUN))
        self.assertEqual(list(real.iterdir()), [], "a path with a parent step is refused before anything is made")

    def test_declared_output_bounds_are_checked_and_discard_checks_identity(self):
        workspace = tc.Workspace(self.tmp, RUN)
        (workspace.path / "out.bin").write_bytes(b"data")
        for bound in (0, -1, True, "5", 5.0, tc.FILE_LIMIT + 1):
            with self.subTest(bound=bound):
                self.refused("TOOLCHAIN_RUN_INVALID", lambda: workspace.collect({"out.bin": bound}))
        self.assertEqual(workspace.collect({"out.bin": 10}), [{"file": "out.bin", "bytes": 4, "sha256": sha(b"data")}])
        replacement = workspace.path / "out.new"
        replacement.write_bytes(b"data")
        os.replace(replacement, workspace.path / "out.bin")                 # same name and bytes, another file
        self.refused("TOOLCHAIN_ROLLBACK_RETAINED", workspace.discard)
        self.assertEqual((workspace.path / "out.bin").read_bytes(), b"data")
        self.assertTrue(workspace.marker.exists(), "nothing was removed")

    def test_workspace_collision_preserves_the_existing_empty_directory(self):
        token = "1" * 16
        collision = self.tmp / f"work-{RUN[:40]}-{token}"
        collision.mkdir()
        identity = os.lstat(collision).st_ino
        with mock.patch.object(tc.secrets, "token_hex", return_value=token):
            self.refused("TOOLCHAIN_WORKDIR_INVALID", lambda: tc.Workspace(self.tmp, RUN))
        self.assertTrue(collision.is_dir())
        self.assertEqual(os.lstat(collision).st_ino, identity)


def fails_after(action):
    """A stand-in bootstrap that does `action(target)` and then fails the way the real one does."""
    def bootstrap(target):
        action(target)
        raise modops.ModopsError("7ZIP_BOOTSTRAP_EXTRACT", "synthetic failure")
    return bootstrap


class ProvisionTests(Fixture):
    def test_baseline_bootstrap_rolls_back_only_owned_bytes(self):
        self.tools.mkdir()
        (self.tools / "foreign.txt").write_bytes(b"belongs to someone else")
        before = tree(self.tools)
        # No child output: only the setup workspace and lock can be proven owned.
        self.api.bootstrap = lambda target: None
        exc = self.refused("TOOLCHAIN_PROVISION_FAILED", self.provision)
        self.assertEqual(tree(self.tools), before)
        workspace = Path(self.api.run_calls[-1]["cwd"])
        self.assertEqual(exc.record["removed"], [str(workspace / tc.WORK_MARKER), str(workspace), str(self.tools / tc.LOCK_NAME)])
        self.assertEqual(exc.record["retained"], [])
        self.assertEqual(exc.record["native"]["exit_code"], 0)

    def test_partial_child_output_is_retained_without_creation_identity(self):
        stage_name = ".7zip-stage-" + "b" * 32
        def failing(target):
            stage = target.parent / stage_name
            stage.mkdir()
            (stage / "7zr.exe").write_bytes(SYN["7zr.exe"])
            raise modops.ModopsError("7ZIP_BOOTSTRAP_EXTRACT", "synthetic failure")
        self.api.bootstrap = failing
        exc = self.refused("TOOLCHAIN_ROLLBACK_RETAINED", self.provision)
        self.assertEqual(exc.record["retained"], [stage_name])
        self.assertEqual(exc.record["removed"], [])
        self.assertEqual(exc.record["native"]["exit_code"], 1)
        self.assertEqual((self.tools / stage_name / "7zr.exe").read_bytes(), SYN["7zr.exe"])
        self.assertTrue((self.tools / tc.LOCK_NAME).exists())

    def test_empty_setup_rollback_removes_only_the_parents_it_created(self):
        deep = self.tmp / "made" / "by" / "attempt" / "7zip"
        pre_existing = self.tmp / "made"
        pre_existing.mkdir()
        (pre_existing / "keep.txt").write_bytes(b"x")
        before = tree(pre_existing)
        self.api.bootstrap = lambda target: None
        exc = self.refused("TOOLCHAIN_PROVISION_FAILED", lambda: self.provision(root=deep))
        workspace = Path(self.api.run_calls[-1]["cwd"])
        self.assertEqual(exc.record["removed"], [str(workspace / tc.WORK_MARKER), str(workspace), str(deep.parent / tc.LOCK_NAME),
                                                str(deep.parent), str(deep.parent.parent)])
        self.assertEqual(tree(pre_existing), before)

    def test_rollback_keeps_anything_it_cannot_prove_it_created(self):
        self.tools.mkdir()
        stage_name = ".7zip-stage-" + "c" * 32

        def unexpected_file(target):
            stage = target.parent / stage_name
            stage.mkdir()
            (stage / "7zr.exe").write_bytes(SYN["7zr.exe"])
            (stage / "notes.txt").write_bytes(b"not something the route writes")
            raise modops.ModopsError("7ZIP_BOOTSTRAP_EXTRACT", "synthetic")
        self.api.bootstrap = unexpected_file
        exc = self.refused("TOOLCHAIN_ROLLBACK_RETAINED", self.provision)
        self.assertEqual(exc.record["retained"], [stage_name])
        self.assertEqual(exc.record["removed"], [])
        self.assertEqual(sorted(p.name for p in (self.tools / stage_name).iterdir()), ["7zr.exe", "notes.txt"], "nothing of it was touched")
        self.assertTrue((self.tools / tc.LOCK_NAME).exists(), "a retained state keeps the lock: nothing runs on top of it")
        calls = self.api.child_calls
        self.refused("TOOLCHAIN_LOCKED", self.provision)
        self.assertEqual(self.api.child_calls, calls)

    def test_rollback_keeps_what_does_not_belong_to_the_route_or_changed_identity(self):
        for label, bootstrap in (
                ("an unknown new entry", fails_after(lambda t: (t.parent / "appeared.txt").write_bytes(b"x"))),
                ("a new folder that is no stage folder", fails_after(lambda t: (t.parent / "newtool").mkdir())),
                ("a stage folder with a hard-linked file", None), ("a stage folder with a nested folder", None), ("a work folder with too many files", None)):
            with self.subTest(label):
                shutil.rmtree(self.tools, ignore_errors=True)
                self.tools.mkdir()
                stage = self.tools / (".7zip-stage-" + "d" * 32)
                outside = self.tmp / "outside-link"
                outside.write_bytes(b"shared")

                def make(target, label=label, bootstrap=bootstrap, stage=stage, outside=outside):
                    if bootstrap:
                        return bootstrap(target)
                    stage.mkdir()
                    if "hard" in label:
                        os.link(outside, stage / "7zr.exe")
                    elif "many" in label:
                        (stage / "work").mkdir()
                        for index in range(17):
                            (stage / "work" / f"file{index}.bin").write_bytes(b"x")
                    else:
                        (stage / "work" / "deeper").mkdir(parents=True)
                    raise modops.ModopsError("7ZIP_BOOTSTRAP_EXTRACT", "synthetic failure")
                self.api.bootstrap = make
                exc = self.refused("TOOLCHAIN_ROLLBACK_RETAINED", self.provision)
                self.assertTrue(exc.record["retained"])
                self.assertEqual(outside.read_bytes(), b"shared")
                for name in exc.record["retained"]:
                    self.assertTrue((self.tools / name).exists(), name)

    def test_failed_publication_is_retained_and_cannot_be_adopted(self):
        self.api.child_exit = 3
        exc = self.refused("TOOLCHAIN_ROLLBACK_RETAINED", self.provision)
        self.assertEqual(exc.record["native"]["exit_code"], 3)
        self.assertEqual(exc.record["removed"], [])
        self.assertEqual((self.target / "7z.exe").read_bytes(), SYN["7z.exe"])
        before, calls = tree(self.tools), self.api.child_calls
        self.refused("TOOLCHAIN_LOCKED", self.provision)
        with mock.patch.object(tc, "baseline_manifest", return_value=self.manifest):
            self.refused("TOOLCHAIN_LOCKED", lambda: tc.require_baseline(self.api, self.target))
        self.assertEqual(tree(self.tools), before)
        self.assertEqual(self.api.child_calls, calls)

    def test_unknown_receipt_and_timeout_preserve_child_outputs(self):
        for index, code in enumerate(("TOOLCHAIN_TIMEOUT", "TOOLCHAIN_RUN_FAILED", "bad_receipt")):
            with self.subTest(code=code):
                target = self.tmp / f"case-{index}" / "7zip"
                def fail(root, code=code):
                    self.api.publish(root)
                    if code != "bad_receipt":
                        raise modops.ModopsError(code, "synthetic")
                    self.api._seven_zip_managed_valid = lambda root: None
                self.api.bootstrap = fail
                exc = self.refused("TOOLCHAIN_ROLLBACK_RETAINED", lambda: self.provision(root=target))
                self.assertEqual(exc.record["removed"], [])
                self.assertEqual((target / "7z.exe").read_bytes(), SYN["7z.exe"])
                self.assertTrue((target.parent / tc.LOCK_NAME).exists())

    def test_a_failed_workspace_setup_retains_the_lock(self):
        with mock.patch.object(tc, "Workspace", side_effect=tc.ToolchainError("TOOLCHAIN_WORKDIR_INVALID", "x")):
            self.refused("TOOLCHAIN_ROLLBACK_RETAINED", self.provision)
        self.assertTrue((self.tools / tc.LOCK_NAME).exists())
        self.assertEqual(self.api.child_calls, 0)

    def test_a_process_tree_that_is_not_proven_gone_is_never_rolled_back_under(self):
        stage = self.tools / (".7zip-stage-" + "8" * 32)

        def unproven(target):
            stage.mkdir()
            (stage / "7zr.exe").write_bytes(SYN["7zr.exe"])
            raise modops.ModopsError("TOOLCHAIN_CLEANUP_UNPROVEN", "a child may still run")
        self.tools.mkdir()
        self.api.bootstrap = unproven
        exc = self.refused("TOOLCHAIN_ROLLBACK_RETAINED", self.provision)
        self.assertEqual(exc.record["removed"], [])
        self.assertEqual(exc.record["native"]["exit_code"], None)
        self.assertTrue((stage / "7zr.exe").exists(), "nothing is removed while a child may still be writing")
        self.assertTrue((self.tools / tc.LOCK_NAME).exists())
        calls = self.api.child_calls
        self.refused("TOOLCHAIN_LOCKED", self.provision)
        self.assertEqual(self.api.child_calls, calls)

    def test_a_receipt_the_route_does_not_accept_is_not_a_present_baseline(self):
        self.provision()
        guard = mock.Mock()
        self.api._seven_zip_managed_valid = lambda root: None
        self.refused("TOOLCHAIN_ROOT_DRIFT", lambda: self.provision(guard))
        guard.assert_not_called()
        self.assertTrue((self.target / "7z.exe").exists(), "preserved")

    def test_a_junction_below_the_stage_folder_is_never_followed(self):
        self.tools.mkdir()
        outside = self.tmp / "outside"
        outside.mkdir()
        (outside / "7z.exe").write_bytes(b"belongs to someone else")
        stage = self.tools / (".7zip-stage-" + "9" * 32)

        made = []

        def make(target):
            stage.mkdir()
            (stage / "7zr.exe").write_bytes(SYN["7zr.exe"])
            try:
                junction(stage / "work", outside)
                made.append(stage / "work")
            except unittest.SkipTest:
                pass
        self.api.bootstrap = fails_after(make)
        with self.assertRaises(tc.ToolchainError) as caught:
            self.provision()
        if not made:
            self.skipTest("a directory junction cannot be created here")
        exc = caught.exception
        self.assertEqual(exc.code, "TOOLCHAIN_ROLLBACK_RETAINED")
        self.assertEqual(exc.record["retained"], [stage.name])
        self.assertEqual((outside / "7z.exe").read_bytes(), b"belongs to someone else")
        self.assertTrue((stage / "7zr.exe").exists())

    def test_provisioning_refuses_a_manifest_that_is_not_the_baseline(self):
        guard = mock.Mock()
        for label, change, code in (("a mod-conditioned tool", lambda m: m["tools"].append(dict(copy.deepcopy(m["tools"][0]), name="xedit")), "TOOLCHAIN_MOD_CONDITIONED"),
                                    ("another scope", lambda m: m.update(scope="selected"), "TOOLCHAIN_MANIFEST_INVALID"),
                                    ("a conditional tool", lambda m: m["tools"][0].update(condition="candidate"), "TOOLCHAIN_MOD_CONDITIONED")):
            with self.subTest(label):
                manifest = copy.deepcopy(self.manifest)
                change(manifest)
                self.refused(code, lambda: tc.provision_baseline(self.api, manifest, self.target, before_mutation=guard, run_id=RUN))
        guard.assert_not_called()
        self.assertFalse(self.tools.exists())
        self.assertEqual(self.api.child_calls, 0)

    def test_a_lock_that_changed_during_the_attempt_is_not_removed(self):
        def swap_lock(target):
            self.api.publish(target)
            replacement = self.tools / "lock.new"
            replacement.write_bytes((self.tools / tc.LOCK_NAME).read_bytes())
            os.replace(replacement, self.tools / tc.LOCK_NAME)          # same bytes, another file
        self.api.bootstrap = swap_lock
        self.refused("TOOLCHAIN_ROLLBACK_RETAINED", self.provision)
        self.assertTrue((self.tools / tc.LOCK_NAME).exists(), "left for a person")
        self.assertTrue((self.target / "7z.exe").exists(), "the valid baseline stays")

    def test_deferral_comes_before_the_first_write(self):
        events = []

        class Active(Exception):
            pass

        def guard():
            events.append(("guard", self.tools.exists()))
            raise Active()
        self.api.bootstrap = lambda target: events.append(("bootstrap",))
        with self.assertRaises(Active):
            self.provision(guard)
        self.assertEqual(events, [("guard", False)], "asked once, before the tools folder, the lock or the bootstrap exists")
        self.assertFalse(self.tools.exists())
        self.assertEqual(self.api.child_calls, 0)
        # Recheck after setup, immediately before the child, and before cleanup.
        self.tools.mkdir()
        events.clear()
        self.api.bootstrap = lambda target: (events.append(("bootstrap",)), self.api.publish(target))
        record = self.provision(lambda: events.append(("guard",)))
        self.assertEqual(events, [("guard",), ("guard",), ("bootstrap",), ("guard",)])
        self.assertEqual(record["status"], "PROVISIONED")

    def test_provisioning_publishes_the_pinned_files_and_releases_its_lock(self):
        record = self.provision()
        self.assertEqual(record["status"], "PROVISIONED")
        self.assertEqual(sorted(p.name for p in self.tools.iterdir()), ["7zip"], "no lock, no stage folder, no extra file is left")
        self.assertEqual(sorted(p.name for p in self.target.iterdir()), sorted(list(SYN) + ["receipt.json"]))
        self.assertEqual({f["file"]: f["sha256"] for f in record["files"]}, {n: sha(b) for n, b in SYN.items()})
        self.assertEqual((record["tool"], record["version"], record["route"], record["manifest_sha256"]), ("7zip", "26.03", "seven_zip_bootstrap", tc.BASELINE_MANIFEST_SHA256))
        body = {k: v for k, v in record.items() if k != "sha256"}
        self.assertEqual(record["sha256"], sha(json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")))
        # the digest binds into the lifecycle: PREFLIGHTED, MACHINE_BOUND, BASELINE_READY
        first = autonomy.lifecycle_receipt("PREFLIGHTED", RUN, None, "a" * 64)
        second = autonomy.lifecycle_receipt("MACHINE_BOUND", RUN, first["sha256"], "b" * 64)
        third = autonomy.lifecycle_receipt("BASELINE_READY", RUN, second["sha256"], record["sha256"])
        self.assertIsNone(autonomy.lifecycle_problem([first, second, third]))

    def test_a_present_baseline_is_confirmed_without_a_write_or_a_deferral(self):
        self.provision()
        before = tree(self.tools)
        stamps = {p: os.lstat(p).st_mtime_ns for p in self.tools.rglob("*")}
        guard, calls = mock.Mock(), self.api.child_calls
        record = self.provision(guard)
        self.assertEqual(record["status"], "PRESENT")
        self.assertIsNone(record["native"])
        guard.assert_not_called()
        self.assertEqual(self.api.child_calls, calls)
        self.assertEqual(tree(self.tools), before)
        self.assertEqual({p: os.lstat(p).st_mtime_ns for p in self.tools.rglob("*")}, stamps)
        # a folder that is there but is not the baseline is preserved and refused, never repaired or overwritten
        (self.target / "7z.dll").write_bytes(b"drifted bytes")
        drifted = tree(self.tools)
        self.refused("TOOLCHAIN_ROOT_DRIFT", lambda: self.provision(guard))
        guard.assert_not_called()
        self.assertEqual(tree(self.tools), drifted)
        (self.target / "7z.dll").write_bytes(SYN["7z.dll"])
        self.provision(guard)                                          # control: repaired by hand, it is the baseline again
        (self.target / "extra.dll").write_bytes(b"x")
        self.refused("TOOLCHAIN_ROOT_DRIFT", lambda: self.provision(guard))
        guard.assert_not_called()

    def test_a_configured_seven_zip_is_never_the_baseline(self):
        configured = self.tmp / "installed" / "7z.exe"
        configured.parent.mkdir()
        configured.write_bytes(b"an unpinned 7-Zip somebody installed")
        self.api.SEVEN_ZIP = str(configured)
        record = self.provision()
        call = self.api.run_calls[0]
        work = Path(call["cwd"])
        self.assertEqual(self.api.configured_seen, [False], "the child was told a configured 7-Zip that does not exist, so it provisioned instead of adopting the installed copy")
        self.assertTrue(Path(call["env"]["MODOPS_7Z"]).is_relative_to(work) and not Path(call["env"]["MODOPS_7Z"]).exists(), "a path inside the owned working directory")
        self.assertEqual(self.api.global_seen, [str(configured)], "no global of modops.py was swapped: the stand-in's own name is what it was before, during and after")
        self.assertEqual(self.api.SEVEN_ZIP, str(configured))
        self.assertEqual((self.target / "7z.exe").read_bytes(), SYN["7z.exe"])
        # the child: exact argv, a minimal environment, the working directory, the runner's bounds
        self.assertEqual(call["argv"], [sys.executable, "-I", "-B", str(Path(tc.__file__).resolve()), "ensure-tools", "--root", str(self.target)])
        self.assertEqual(set(call["env"]), {"SystemRoot", "TEMP", "TMP", "USERPROFILE", "MODOPS_7Z"})
        self.assertEqual({call["env"][k] for k in ("TEMP", "TMP", "USERPROFILE")}, {str(work)})
        self.assertEqual((call["tag"], call["timeout"], call["limit"]), ("TOOLCHAIN", 3000, 1 << 16))
        self.assertEqual(work.parent, self.tools)
        self.assertFalse(work.exists(), "the working directory is gone after a success")
        # the original argv, exit code and output are kept in the record
        self.assertEqual(record["native"], {"argv": call["argv"], "exit_code": 0, "stdout": "7-Zip ready: synthetic\n"})
        shutil.rmtree(self.target)
        self.api.bootstrap = lambda target: (_ for _ in ()).throw(modops.ModopsError("X", "x"))
        self.refused("TOOLCHAIN_PROVISION_FAILED", self.provision)
        self.assertEqual(self.api.global_seen, [str(configured)] * 2)
        self.assertEqual(self.api.SEVEN_ZIP, str(configured))

    def test_an_interrupted_attempt_is_not_repaired(self):
        def interrupted(target):
            (target.parent / (".7zip-stage-" + "f" * 32)).mkdir()
            raise KeyboardInterrupt()
        self.api.bootstrap = interrupted
        with self.assertRaises(KeyboardInterrupt):
            self.provision()
        left = tree(self.tools)
        self.assertIn(tc.LOCK_NAME, left)
        self.assertIn(".7zip-stage-" + "f" * 32, left)
        self.assertEqual(len([name for name in left if name.startswith("work-") and "/" not in name]), 1, "the attempt's working directory is left too")
        self.api.bootstrap = self.api.publish
        calls = self.api.child_calls
        self.refused("TOOLCHAIN_LOCKED", self.provision)
        self.assertEqual(self.api.child_calls, calls)
        self.assertEqual(tree(self.tools), left, "nothing was removed, moved or retried")

    def test_fixed_metadata_cannot_be_replaced_by_an_equally_pinned_manifest(self):
        altered = copy.deepcopy(self.manifest)
        altered["tools"][0]["publisher"] = "another publisher"
        guard = mock.Mock()
        with mock.patch.object(tc, "load_baseline", return_value=self.manifest):
            self.refused("TOOLCHAIN_MANIFEST_NOT_FIXED", lambda: tc.provision_baseline(
                self.api, altered, self.target, before_mutation=guard, run_id=RUN))
        guard.assert_not_called()
        self.assertFalse(self.tools.exists())

    def test_prior_stage_blocks_provisioning_but_not_present_confirmation(self):
        self.tools.mkdir()
        stage = self.tools / (".7zip-stage-" + "a" * 32)
        stage.mkdir()
        (stage / "7zr.exe").write_bytes(b"earlier evidence")
        before = tree(self.tools)
        guard = mock.Mock()
        self.refused("TOOLCHAIN_ROLLBACK_RETAINED", lambda: self.provision(guard))
        self.assertEqual(tree(self.tools), before)
        self.api.publish(self.target)
        before = tree(self.tools)
        self.assertEqual(self.provision(guard)["status"], "PRESENT")
        self.assertEqual(tree(self.tools), before)
        guard.assert_not_called()
        self.assertEqual(self.api.child_calls, 0)

    def test_activity_before_child_or_cleanup_retains_state_without_replay(self):
        for phase in ("child", "cleanup", "rollback"):
            with self.subTest(phase=phase):
                root = self.tmp / phase / "7zip"
                calls = []
                def guard():
                    calls.append(1)
                    if len(calls) == (2 if phase == "child" else 3):
                        raise RuntimeError("owner active")
                self.api.bootstrap = (lambda target: None) if phase == "rollback" else self.api.publish
                before_calls = self.api.child_calls
                self.refused("TOOLCHAIN_ROLLBACK_RETAINED", lambda: self.provision(guard, root=root))
                self.assertEqual(self.api.child_calls - before_calls, 0 if phase == "child" else 1)
                self.assertTrue((root.parent / tc.LOCK_NAME).exists())
                if phase == "cleanup":
                    self.assertEqual((root / "7z.exe").read_bytes(), SYN["7z.exe"])
                left = tree(root.parent)
                self.refused("TOOLCHAIN_LOCKED", lambda: self.provision(root=root))
                self.assertEqual(tree(root.parent), left)

    def test_provisioning_needs_a_deferral_callback_and_a_run_id(self):
        for guard, run_id in ((None, RUN), (lambda: None, ""), (lambda: None, "../x"), (lambda: None, None), ("guard", RUN)):
            with self.subTest(run_id=run_id):
                self.refused("TOOLCHAIN_GUARD_MISSING", lambda: tc.provision_baseline(self.api, self.manifest, self.target, before_mutation=guard, run_id=run_id))
        self.assertFalse(self.tools.exists())
        relative = self.refused("TOOLCHAIN_ROOT_UNSAFE", lambda: self.provision(root=Path("relative") / "7zip"))
        self.assertFalse(Path("relative").exists())
        self.assertIn("TOOLCHAIN_ROOT_UNSAFE", str(relative))




class PipelineGateTests(Fixture):
    """tools/autopilot.py: the baseline is required by discovery and planning, and its bootstrap is its own gated capability."""

    def owned(self, *, honoured=True, reason="synthetic", stop=False, formal="UNCHANGED", active=False):
        run = Path(tempfile.mkdtemp(prefix="run-", dir=self.tmp))
        if stop:
            (run / "STOP").write_bytes(b"")

        def verify(final=False):
            if formal == "CHANGED":
                raise ap.Stop("FORMAL_SAVE_CHANGED")
        p = SimpleNamespace(snapshot={"code_paths": {"fixed_baseline": {"honoured": honoured, "reason": reason}}}, run=run, launcher_stop=self.tmp / "launcher-STOP",
                            owner_active=lambda: active, _formal_verify=verify)
        return SimpleNamespace(p=p)

    def pipeline_provision(self, owned, **kw):
        with mock.patch.object(tc, "load_baseline", return_value=self.manifest), mock.patch.object(ap, "api", self.api):
            return ap.provision_baseline(owned, root=self.target, **kw)

    def test_baseline_provisioning_is_its_own_gated_capability(self):
        self.assertFalse(json.loads((ROOT / "config/autonomy-policy.json").read_text("utf-8"))["code_paths"]["fixed_baseline"], "the path stays disabled in the committed policy")
        with mock.patch.object(time, "sleep", side_effect=AssertionError("no idle wait")):
            exc = self.stopped("AUTONOMY_DISABLED", lambda: self.pipeline_provision(self.owned(honoured=False, reason="CODE_PATH_DISABLED")))
            self.assertEqual((exc.terminal, exc.exit_code, exc.details), ("AUTONOMY_DISABLED", 3, {"fixed_baseline": "CODE_PATH_DISABLED"}))
            exc = self.stopped("NO_OBSERVATION_OWNER_ACTIVE", lambda: self.pipeline_provision(self.owned(active=True)))
            self.assertEqual((exc.terminal, exc.exit_code), ("DEFER", 4))
            self.stopped("STOPPED", lambda: self.pipeline_provision(self.owned(stop=True)))
            self.stopped("FORMAL_SAVE_CHANGED", lambda: self.pipeline_provision(self.owned(formal="CHANGED")))
        self.assertEqual(self.api.child_calls, 0)
        self.assertFalse(self.tools.exists(), "no refusal wrote anything")

    def test_activity_defers_with_the_exact_entry_and_no_new_writes(self):
        decision, seen = ap.stage_decision(self.owned(active=True), "baseline_provisioning")
        self.assertEqual(decision.record(), {"kind": "DEFER", "entry": "baseline_provisioning", "capability": "fixed_baseline", "reason": "OWNER_ACTIVE"})
        decision, seen = ap.stage_decision(self.owned(), "baseline_provisioning")
        self.assertEqual(decision.record(), {"kind": "PROCEED", "entry": "baseline_provisioning", "capability": "fixed_baseline", "reason": "CLEAR"})
        self.stopped("NO_OBSERVATION_OWNER_ACTIVE", lambda: self.pipeline_provision(self.owned(active=True)))
        self.assertEqual(self.api.child_calls, 0)
        self.assertFalse(self.tools.exists())

    def test_the_activity_observer_of_the_caller_decides(self):
        self.stopped("NO_OBSERVATION_OWNER_ACTIVE", lambda: self.pipeline_provision(self.owned(active=False), activity=lambda: True))
        self.assertEqual(self.api.child_calls, 0)
        self.assertFalse(self.tools.exists())
        self.pipeline_provision(self.owned(active=True), activity=lambda: False)
        self.assertEqual((self.target / "7z.exe").read_bytes(), SYN["7z.exe"])

    def test_provisioning_needs_the_baseline_manifest_first(self):
        with mock.patch.object(tc, "BASELINE_MANIFEST_SHA256", "e" * 64), \
                mock.patch.object(modops, "run_cli", side_effect=AssertionError("no process")):
            exc = self.stopped("TOOL_MISSING", lambda: ap.provision_baseline(self.owned(), root=self.target))
            self.assertEqual((exc.terminal, exc.exit_code), ("TOOL_MISSING", 3))
            self.assertEqual(exc.details["toolchain_code"], "TOOLCHAIN_MANIFEST_NOT_FIXED")
        self.assertFalse(self.tools.exists())

    def test_a_cleared_gate_publishes_and_verifies_the_baseline(self):
        record = self.pipeline_provision(self.owned(), run_id=RUN)
        self.assertEqual(record["status"], "PROVISIONED")
        self.assertEqual({p.name: p.read_bytes() for p in self.target.iterdir() if p.name != "receipt.json"}, SYN)
        self.assertFalse((self.tools / tc.LOCK_NAME).exists())

    def test_toolchain_failures_end_as_fixed_refusals(self):
        for code, terminal, exit_code in (("TOOLCHAIN_PROVISION_FAILED", "TOOL_MISSING", 3), ("TOOLCHAIN_ROOT_DRIFT", "TOOL_MISSING", 3), ("TOOLCHAIN_ROOT_UNSAFE", "TOOL_MISSING", 3),
                                          ("TOOLCHAIN_PINS_DIVERGE", "TOOL_MISSING", 3), ("TOOLCHAIN_ROLLBACK_RETAINED", "HARD_STOP", 1), ("TOOLCHAIN_LOCKED", "HARD_STOP", 1),
                                          ("TOOLCHAIN_LOCK_LOST", "HARD_STOP", 1), ("TOOLCHAIN_WORKDIR_CHANGED", "HARD_STOP", 1),
                                          ("TOOLCHAIN_OUTPUT_UNDECLARED", "HARD_STOP", 1)):
            retained = {"removed": ["owned"], "retained": ["foreign"]}
            for route in ("provision", "offline"):
                with self.subTest(code=code, route=route), \
                        mock.patch.object(tc, "provision_baseline" if route == "provision" else "_check_pending",
                                          side_effect=tc.ToolchainError(code, "x", retained)), \
                        mock.patch.object(modops, "seven_zip_root", return_value=self.target):
                    invoke = (lambda: ap.provision_baseline(self.owned(), root=self.target)) if route == "provision" else (lambda: ap.offline_seven_zip().__enter__())
                    exc = self.stopped(terminal, invoke)
                    self.assertEqual(exc.details, {"toolchain_code": code, "toolchain_record": retained})
                    self.assertEqual((exc.terminal, exc.exit_code), (terminal, exit_code))
                    self.assertIsInstance(exc.__cause__, tc.ToolchainError)
                    summary = ap.summary_document({"phase": "REFUSED", "finalized": False, "terminal": exc.terminal,
                                                   "code": exc.code, "exit": exc.exit_code, "runtime": "NOT_RUN", "run_reusable": False})
                    self.assertEqual(summary["code"], exc.code)

    def test_offline_scope_never_adopts_a_locked_published_baseline(self):
        self.tools.mkdir()
        self.api.publish(self.target)
        (self.tools / tc.LOCK_NAME).write_bytes(b"unresolved")
        before = tree(self.tools)
        with mock.patch.object(modops, "seven_zip_root", return_value=self.target), \
                mock.patch.object(modops, "_seven_zip_managed_valid", side_effect=AssertionError("must not adopt")):
            exc = self.stopped("HARD_STOP", lambda: ap.offline_seven_zip().__enter__())
        self.assertEqual(exc.details["toolchain_code"], "TOOLCHAIN_LOCKED")
        self.assertEqual((exc.terminal, exc.exit_code), ("HARD_STOP", 1))
        self.assertEqual(tree(self.tools), before)

    def test_missing_baseline_dependency_blocks_without_guess(self):
        root = self.tmp / "managed"
        root.mkdir()
        configured = self.tmp / "installed" / "7z.exe"
        configured.parent.mkdir()
        configured.write_bytes(b"a 7-Zip somebody installed")
        before = tree(self.tmp)
        with mock.patch.object(modops, "seven_zip_root", return_value=root), mock.patch.object(modops, "SEVEN_ZIP", str(configured)), \
                mock.patch.object(modops, "_seven_zip_download", side_effect=AssertionError("no download")), \
                mock.patch.object(modops, "newinstall_native", side_effect=AssertionError("no process")):
            # the discovery and planning scope: an empty managed folder is TOOL_MISSING; the configured 7-Zip is not tried, nothing is downloaded or written
            adapter = modops.ensure_seven_zip
            exc = self.stopped("TOOL_MISSING", lambda: ap.offline_seven_zip().__enter__())
            self.assertEqual((exc.terminal, exc.exit_code), ("TOOL_MISSING", 3))
            self.assertIs(modops.ensure_seven_zip, adapter, "the scope left the adapter as it found it")
            # the same fixed refusal from the toolchain's own check
            self.refused("TOOLCHAIN_TOOL_MISSING", lambda: tc.require_baseline(modops, root))
            self.refused("TOOLCHAIN_TOOL_MISSING", lambda: tc.require_baseline(modops, self.tmp / "no-such-folder"))
        self.assertEqual(tree(self.tmp), before, "no guess: nothing was created, downloaded or changed")
        # a baseline manifest that cannot be established ends the scope before the tool is even looked at
        valid = mock.Mock(return_value=root / "7z.exe")
        with mock.patch.object(modops, "seven_zip_root", return_value=root), mock.patch.object(modops, "_seven_zip_managed_valid", valid):
            with ap.offline_seven_zip():
                pass
            used = valid.call_count
            for patch in (mock.patch.object(tc, "BASELINE_MANIFEST_SHA256", "e" * 64), mock.patch.object(tc, "baseline_manifest", side_effect=tc.ToolchainError("TOOLCHAIN_PINS_DIVERGE")),
                          mock.patch.object(ap, "toolchain_module", side_effect=ImportError("toolchain"))):
                with patch:
                    self.stopped("TOOL_MISSING", lambda: ap.offline_seven_zip().__enter__())
                    self.assertEqual(valid.call_count, used, "refused before the tool bytes were consulted")
            # inside the scope the configured 7-Zip never answers, whatever is installed
            with mock.patch.object(modops, "SEVEN_ZIP", str(configured)), ap.offline_seven_zip():
                self.assertEqual(modops.ensure_seven_zip(), root / "7z.exe")



class BoundaryRegressionTests(Fixture):
    """Malformed inputs and filesystem races must refuse before unsafe access or cleanup."""

    @staticmethod
    def altered(st, **changes):
        fields = {key: getattr(st, key) for key in dir(st) if key.startswith("st_")}
        fields.update(changes)
        return SimpleNamespace(**fields)

    def ready(self):
        self.target.mkdir(parents=True)
        self.api.stage_files(self.target)
        return self.manifest["tools"][0]

    def test_manifest_container_types_names_and_urls_are_closed(self):
        bad = []
        doc = copy.deepcopy(self.manifest)
        doc["manifest"] = "other"
        bad.append(doc)
        doc = copy.deepcopy(self.manifest)
        doc["tools"] = tuple(doc["tools"])
        bad.append(doc)
        bad.append(list(self.manifest))
        for field, values in (
                ("source_url", [None, b"https://github.com/example", "https://github.com/a//b",
                                "https://github.com/a/../b", "https://github.com/a?b", "http://github.com/a"]),
                ("route", [[], {}]),
                ("receipt_file", ["a b.txt", "a:b.txt", "../receipt.json", "NUL"]),
                ("sources", [(), tuple(self.manifest["tools"][0]["sources"])]),
                ("outputs", [tuple(self.manifest["tools"][0]["outputs"])])):
            for value in values:
                doc = copy.deepcopy(self.manifest)
                doc["tools"][0][field] = value
                bad.append(doc)
        doc = copy.deepcopy(self.manifest)
        doc["tools"][0]["outputs"].extend(
            dict(doc["tools"][0]["outputs"][0], file=f"extra{i}.bin") for i in range(14))
        bad.append(doc)
        doc = copy.deepcopy(self.manifest)
        doc["tools"][0]["license"]["evidence_file"] = []
        bad.append(doc)
        for doc in bad:
            with self.subTest(document=doc):
                self.refused("TOOLCHAIN_MANIFEST_INVALID", lambda: tc.validate_baseline(doc))
        self.refused("TOOLCHAIN_MANIFEST_UNREADABLE", lambda: tc.parse_manifest(bytearray(b"{}")))

    def test_manifest_file_kind_size_and_read_failures_are_refusals(self):
        path = self.tmp / "manifest.json"
        raw = (ROOT / tc.BASELINE_PATH).read_bytes()
        path.write_bytes(raw)
        actual = os.lstat
        for changes in ({"st_mode": 0}, {"st_reparse_tag": 1}, {"st_size": tc.MANIFEST_LIMIT + 1}):
            with self.subTest(changes=changes):
                def status(p, *args, **kw):
                    st = actual(p, *args, **kw)
                    return self.altered(st, **changes) if Path(p) == path else st
                with mock.patch.object(tc.os, "lstat", side_effect=status), mock.patch("builtins.open", side_effect=AssertionError("untrusted bytes opened")):
                    self.refused("TOOLCHAIN_MANIFEST_UNREADABLE", lambda: tc._read_plain(path, tc.MANIFEST_LIMIT))
        with mock.patch("builtins.open", side_effect=PermissionError("read denied")):
            self.refused("TOOLCHAIN_MANIFEST_UNREADABLE", lambda: tc._read_plain(path, tc.MANIFEST_LIMIT))
        opener = open
        @contextlib.contextmanager
        def shortened(*args, **kw):
            with opener(*args, **kw) as fh:
                yield SimpleNamespace(read=lambda limit: fh.read(limit)[:-1])
        with mock.patch("builtins.open", side_effect=shortened):
            self.refused("TOOLCHAIN_MANIFEST_UNREADABLE", lambda: tc._read_plain(path, tc.MANIFEST_LIMIT))

    def test_non_directory_and_embedded_null_roots_are_refused(self):
        file = self.tmp / "file"
        file.write_bytes(b"x")
        for root in (str(self.tmp) + "\x00", str(file), "."):
            with self.subTest(root=root):
                self.refused("TOOLCHAIN_ROOT_UNSAFE", lambda: tc._plain_dir(root))

    def test_untrusted_file_metadata_is_rejected_before_any_byte_access(self):
        file = self.tmp / "file"
        file.write_bytes(b"bytes")
        actual = os.lstat
        for changes in ({"st_mode": 0}, {"st_reparse_tag": 1}, {"st_nlink": 2}, {"st_size": 4}, {"st_ino": 0}):
            with self.subTest(changes=changes):
                def status(p, *args, **kw):
                    st = actual(p, *args, **kw)
                    return self.altered(st, **changes) if Path(p) == file else st
                with mock.patch.object(tc.os, "lstat", side_effect=status), mock.patch("builtins.open", side_effect=AssertionError("untrusted bytes opened")):
                    self.refused("TOOLCHAIN_TOOL_HASH_MISMATCH", lambda: tc._hash_file(file, 5))
        self.refused("TOOLCHAIN_TOOL_MISSING", lambda: tc._hash_file(self.tmp / "absent", 5))

    def test_a_file_changed_during_read_is_not_reported_as_verified(self):
        file = self.tmp / "file"
        file.write_bytes(b"bytes")
        opener = open
        for change in ("timestamp", "hardlink", "short-read"):
            with self.subTest(change=change):
                before = os.stat(file)
                @contextlib.contextmanager
                def racing(*args, **kw):
                    with opener(*args, **kw) as fh:
                        if change == "short-read":
                            reads = iter((b"byte", b""))
                            yield SimpleNamespace(fileno=fh.fileno, read=lambda count: next(reads))
                        else:
                            yield fh
                    if change == "timestamp":
                        os.utime(file, ns=(before.st_atime_ns, before.st_mtime_ns + 1000000))
                    elif change == "hardlink":
                        os.link(file, self.tmp / "alias")
                with mock.patch("builtins.open", side_effect=racing):
                    self.refused("TOOLCHAIN_TOOL_HASH_MISMATCH", lambda: tc._hash_file(file, 5))
                if (self.tmp / "alias").exists():
                    (self.tmp / "alias").unlink()

    def test_receipt_links_and_unreadable_tool_directories_are_refused(self):
        entry = self.ready()
        receipt = self.target / "receipt.json"
        os.link(receipt, self.tmp / "alias")
        self.refused("TOOLCHAIN_TOOL_HASH_MISMATCH", lambda: tc.verify_tool(entry, self.target))
        (self.tmp / "alias").unlink()
        actual = os.lstat
        def status(p, *args, **kw):
            st = actual(p, *args, **kw)
            return self.altered(st, st_reparse_tag=1) if Path(p) == receipt else st
        with mock.patch.object(tc.os, "lstat", side_effect=status):
            self.refused("TOOLCHAIN_TOOL_HASH_MISMATCH", lambda: tc.verify_tool(entry, self.target))
        with mock.patch.object(Path, "iterdir", side_effect=PermissionError("listing denied")):
            self.refused("TOOLCHAIN_TOOL_MISSING", lambda: tc.verify_tool(entry, self.target))

    def test_managed_receipt_rejection_and_missing_configuration_are_not_adopted(self):
        self.ready()
        with mock.patch.object(tc, "load_baseline", return_value=self.manifest):
            with mock.patch.object(self.api, "_seven_zip_managed_valid", return_value=None):
                self.refused("TOOLCHAIN_TOOL_MISSING", lambda: tc.require_baseline(self.api, self.target))
            with mock.patch.object(self.api, "seven_zip_root", side_effect=modops.ModopsError("NO_ROOT", "absent")):
                self.refused("TOOLCHAIN_TOOL_MISSING", lambda: tc.require_baseline(self.api))

    def test_workspace_run_ids_and_output_types_are_closed(self):
        before = tree(self.tmp)
        for run_id in (None, [], 1, "", "a b", "a" * 129):
            with self.subTest(run_id=run_id):
                self.refused("TOOLCHAIN_WORKDIR_INVALID", lambda: tc.Workspace(self.tmp, run_id))
                self.assertEqual(tree(self.tmp), before)
        workspace = tc.Workspace(self.tmp, RUN)
        for name in (None, [], 1):
            self.refused("TOOLCHAIN_WORKDIR_INVALID", lambda: workspace.output(name))

    def test_collect_refuses_unproven_output_metadata_without_removing_bytes(self):
        workspace = tc.Workspace(self.tmp, RUN)
        output = workspace.path / "out.bin"
        output.write_bytes(b"data")
        actual = os.lstat
        for changes in ({"st_mode": 0}, {"st_reparse_tag": 1}, {"st_nlink": 2}, {"st_ino": 0}):
            with self.subTest(changes=changes):
                def status(p, *args, **kw):
                    st = actual(p, *args, **kw)
                    return self.altered(st, **changes) if Path(p) == output else st
                with mock.patch.object(tc.os, "lstat", side_effect=status):
                    self.refused("TOOLCHAIN_OUTPUT_UNDECLARED", lambda: workspace.collect({"out.bin": 4}))
                self.assertEqual(output.read_bytes(), b"data")

    def test_workspace_listing_and_cleanup_errors_preserve_state(self):
        workspace = tc.Workspace(self.tmp, RUN)
        with mock.patch.object(Path, "iterdir", side_effect=PermissionError("listing denied")):
            self.refused("TOOLCHAIN_WORKDIR_CHANGED", lambda: workspace.collect({}))
        with mock.patch.object(tc.os, "unlink", side_effect=PermissionError("remove denied")):
            self.refused("TOOLCHAIN_ROLLBACK_RETAINED", workspace.discard)
        self.assertEqual(workspace.marker.read_bytes(), workspace.marker_raw)
        with mock.patch.object(tc.os, "scandir", side_effect=PermissionError("listing denied")):
            self.refused("TOOLCHAIN_PROVISION_FAILED", lambda: tc._snapshot(self.tmp))

    def test_run_limits_and_argument_types_refuse_before_child_dispatch(self):
        entry = self.ready()
        workspace = tc.Workspace(self.tmp, RUN)
        recipe = ["l", "-slt", "-sccUTF-8", "--", str(self.target / "7z2603-x64.exe")]
        for args in (dict.fromkeys(recipe), [None], ["bad\x00arg"]):
            self.refused("TOOLCHAIN_RUN_INVALID", lambda: self.run_tool(entry, self.target, workspace, args=args, seconds=1))
        for seconds in (True, 0, -1, float("nan"), float("inf"), entry["limits"]["seconds"] + 1):
            self.refused("TOOLCHAIN_RUN_INVALID", lambda: self.run_tool(entry, self.target, workspace, seconds=seconds))
        for limit in (True, 1.0, 0, -1, entry["limits"]["output_bytes"] + 1):
            self.refused("TOOLCHAIN_RUN_INVALID", lambda: self.run_tool(entry, self.target, workspace, seconds=1, stdout_limit=limit))
        altered = copy.deepcopy(entry)
        altered["license"] = None
        self.refused("TOOLCHAIN_MANIFEST_INVALID", lambda: self.run_tool(altered, self.target, workspace, seconds=1))
        (self.tools / tc.LOCK_NAME).write_bytes(b"unresolved")
        self.refused("TOOLCHAIN_LOCKED", lambda: self.run_tool(entry, self.target, workspace, seconds=1))
        self.assertEqual(self.api.run_calls, [])

    def test_successful_child_cannot_change_or_add_sibling_entries(self):
        for kind in ("added", "replaced"):
            with self.subTest(kind=kind):
                root = self.tmp / kind / "7zip"
                root.parent.mkdir()
                foreign = root.parent / "foreign"
                foreign.write_bytes(b"old")
                def publish(target):
                    self.api.publish(target)
                    if kind == "added":
                        (target.parent / "new").write_bytes(b"new")
                    else:
                        replacement = target.parent / "replacement"
                        replacement.write_bytes(b"replacement")
                        os.replace(replacement, foreign)
                self.api.bootstrap = publish
                self.refused("TOOLCHAIN_ROLLBACK_RETAINED", lambda: self.provision(root=root))
                self.assertTrue((root.parent / tc.LOCK_NAME).exists())
                self.assertTrue(root.is_dir())
                self.assertEqual(foreign.read_bytes(), b"old" if kind == "added" else b"replacement")

    def test_unknown_child_state_never_triggers_cleanup(self):
        for failure in (RuntimeError("unknown"), modops.ModopsError("TOOLCHAIN_CLEANUP_UNPROVEN", "tree unknown")):
            with self.subTest(failure=failure):
                root = self.tmp / type(failure).__name__ / "7zip"
                def fail(target):
                    raise failure
                self.api.bootstrap = fail
                self.refused("TOOLCHAIN_ROLLBACK_RETAINED", lambda: self.provision(root=root))
                self.assertTrue((root.parent / tc.LOCK_NAME).exists())
                self.assertEqual(len(list(root.parent.glob("work-*"))), 1)

    def test_setup_race_and_permission_failure_do_not_launch_a_child(self):
        self.tools.mkdir()
        def collide():
            (self.tools / tc.LOCK_NAME).write_bytes(b"other attempt")
        self.refused("TOOLCHAIN_LOCKED", lambda: self.provision(guard=collide))
        self.assertEqual((self.tools / tc.LOCK_NAME).read_bytes(), b"other attempt")
        other = self.tmp / "denied" / "7zip"
        with mock.patch.object(tc.os, "mkdir", side_effect=PermissionError("create denied")):
            self.refused("TOOLCHAIN_ROLLBACK_RETAINED", lambda: self.provision(root=other))
        self.assertEqual(self.api.child_calls, 0)

    def test_lock_release_requires_creation_identity_plainness_and_single_link(self):
        self.tools.mkdir()
        lock = tc._take_lock(self.tools, RUN)
        path = self.tools / tc.LOCK_NAME
        original = path.read_bytes()
        actual = os.lstat
        for changes, identity in (({"st_mode": 0}, lock), ({"st_reparse_tag": 1}, lock), ({"st_nlink": 2}, lock), ({"st_ino": 0}, None)):
            with self.subTest(changes=changes):
                def status(p, *args, **kw):
                    st = actual(p, *args, **kw)
                    return self.altered(st, **changes) if Path(p) == path else st
                with mock.patch.object(tc.os, "lstat", side_effect=status):
                    self.refused("TOOLCHAIN_LOCK_LOST", lambda: tc._release_lock(self.tools, identity))
                self.assertEqual(path.read_bytes(), original)
        with mock.patch.object(tc.os, "unlink", side_effect=PermissionError("remove denied")):
            self.refused("TOOLCHAIN_LOCK_LOST", lambda: tc._release_lock(self.tools, lock))
        self.assertEqual(path.read_bytes(), original)

    def test_snapshot_requires_an_available_entry_identity(self):
        self.tools.mkdir()
        foreign = self.tools / "foreign"
        foreign.write_bytes(b"keep")
        before = tree(self.tools)
        actual = os.lstat
        def status(p, *args, **kw):
            st = actual(p, *args, **kw)
            return self.altered(st, st_ino=0) if Path(p) == foreign else st
        with mock.patch.object(tc.os, "lstat", side_effect=status):
            self.refused("TOOLCHAIN_PROVISION_FAILED", self.provision)
        self.assertEqual(self.api.child_calls, 0)
        self.assertEqual(foreign.read_bytes(), b"keep")
        self.assertEqual(tree(self.tools), before, "unproven existing entries refuse during read-only preflight")

    def test_failed_workspace_creation_cleans_only_proven_owned_setup(self):
        before = tree(self.tmp)
        with mock.patch.object(tc.os, "write", side_effect=PermissionError("write denied")):
            self.refused("TOOLCHAIN_WORKDIR_INVALID", lambda: tc.Workspace(self.tmp, RUN))
        self.assertEqual(tree(self.tmp), before)

    def test_workspace_creation_failure_preserves_replaced_directory_or_marker(self):
        for part in ("directory", "marker"):
            with self.subTest(part=part):
                parent = self.tmp / part
                parent.mkdir()
                path = parent / f"work-{RUN[:40]}-{'f' * 16}"
                marker = path / tc.WORK_MARKER
                close = os.close
                def replace_after_close(fd):
                    close(fd)
                    if part == "directory":
                        os.rename(path, parent / "original")
                        path.mkdir()
                        os.rename(parent / "original" / tc.WORK_MARKER, marker)
                    else:
                        other = parent / "replacement"
                        other.write_bytes(b"foreign marker")
                        os.replace(other, marker)
                with mock.patch.object(tc.secrets, "token_hex", return_value="f" * 16), \
                        mock.patch.object(tc.os, "write", side_effect=PermissionError("write denied")), \
                        mock.patch.object(tc.os, "close", side_effect=replace_after_close):
                    self.refused("TOOLCHAIN_ROLLBACK_RETAINED", lambda: tc.Workspace(parent, RUN))
                self.assertEqual(marker.read_bytes(), b"" if part == "directory" else b"foreign marker")

    def test_workspace_without_creation_identities_is_not_adopted(self):
        actual, fstat = os.lstat, os.fstat
        for part, code in (("directory", "TOOLCHAIN_WORKDIR_INVALID"), ("marker", "TOOLCHAIN_ROLLBACK_RETAINED")):
            with self.subTest(part=part):
                parent = self.tmp / part
                parent.mkdir()
                path = parent / f"work-{RUN[:40]}-{'e' * 16}"
                marker = path / tc.WORK_MARKER
                def status(p, *args, **kw):
                    st = actual(p, *args, **kw)
                    chosen = path if part == "directory" else marker
                    return self.altered(st, st_ino=0) if Path(p) == chosen else st
                def handle(fd):
                    st = fstat(fd)
                    return self.altered(st, st_ino=0) if part == "marker" else st
                with mock.patch.object(tc.secrets, "token_hex", return_value="e" * 16), \
                        mock.patch.object(tc.os, "lstat", side_effect=status), mock.patch.object(tc.os, "fstat", side_effect=handle):
                    self.refused(code, lambda: tc.Workspace(parent, RUN))
                self.assertTrue(marker.is_file())

    def test_workspace_ancestor_replaced_by_junction_is_not_reused(self):
        parent = self.tmp / "parent"
        parent.mkdir()
        workspace = tc.Workspace(parent, RUN)
        stash = self.tmp / "original-parent"
        os.rename(parent, stash)
        junction(parent, stash)
        self.refused("TOOLCHAIN_WORKDIR_CHANGED", workspace.check)
        self.assertEqual((stash / workspace.path.name / tc.WORK_MARKER).read_bytes(), workspace.marker_raw)

    def test_lock_creation_rejects_a_replaced_file_and_unknown_identity(self):
        actual_close, fstat = os.close, os.fstat
        for kind in ("replaced", "unknown"):
            with self.subTest(kind=kind):
                tools = self.tmp / kind
                tools.mkdir()
                path = tools / tc.LOCK_NAME
                def close(fd):
                    actual_close(fd)
                    if kind == "replaced":
                        replacement = tools / "replacement"
                        replacement.write_bytes(b"foreign lock")
                        os.replace(replacement, path)
                def status(fd):
                    st = fstat(fd)
                    return self.altered(st, st_ino=0) if kind == "unknown" else st
                with mock.patch.object(tc.os, "close", side_effect=close), mock.patch.object(tc.os, "fstat", side_effect=status):
                    self.refused("TOOLCHAIN_LOCK_LOST", lambda: tc._take_lock(tools, RUN))
                self.assertTrue(path.is_file())
                if kind == "replaced":
                    self.assertEqual(path.read_bytes(), b"foreign lock")

    def rollback_fixture(self, parent):
        tools = parent / "tools"
        tools.mkdir(parents=True)
        created = [(parent, tc._identity(os.lstat(parent))), (tools, tc._identity(os.lstat(tools)))]
        lock = tc._take_lock(tools, RUN)
        workspace = tc.Workspace(tools, RUN)
        return tools, created, lock, workspace, tc._snapshot(tools)

    def test_rollback_preserves_lock_when_snapshot_cannot_be_read(self):
        tools, created, lock, workspace, before = self.rollback_fixture(self.tmp / "parent")
        with mock.patch.object(tc.os, "scandir", side_effect=PermissionError("enumeration denied")):
            self.refused("TOOLCHAIN_ROLLBACK_RETAINED", lambda: tc._rollback(tools, before, created, lock, workspace))
        self.assertTrue((tools / tc.LOCK_NAME).exists())
        self.assertTrue(workspace.marker.exists())

    def test_rollback_does_not_release_lock_after_parent_replacement(self):
        parent = self.tmp / "parent"
        tools, created, lock, workspace, before = self.rollback_fixture(parent)
        stash = self.tmp / "old-parent"
        os.rename(parent, stash)
        parent.mkdir()
        os.rename(stash / "tools", tools)
        self.refused("TOOLCHAIN_ROLLBACK_RETAINED", lambda: tc._rollback(tools, before, created, lock, workspace))
        self.assertTrue((tools / tc.LOCK_NAME).exists())
        self.assertTrue(parent.is_dir())

    def test_rollback_does_not_release_lock_with_foreign_ancestor_entries(self):
        parent = self.tmp / "parent"
        tools, created, lock, workspace, before = self.rollback_fixture(parent)
        (parent / "foreign").write_bytes(b"keep")
        self.refused("TOOLCHAIN_ROLLBACK_RETAINED", lambda: tc._rollback(tools, before, created, lock, workspace))
        self.assertTrue((tools / tc.LOCK_NAME).exists())
        self.assertEqual((parent / "foreign").read_bytes(), b"keep")

    def test_rollback_rechecks_parent_identity_after_lock_release(self):
        parent = self.tmp / "parent"
        tools, created, lock, workspace, before = self.rollback_fixture(parent)
        release = tc._release_lock
        def replace_after_release(directory, identity):
            release(directory, identity)
            os.rename(tools, self.tmp / "original-tools")
            tools.mkdir()
        with mock.patch.object(tc, "_release_lock", side_effect=replace_after_release):
            self.refused("TOOLCHAIN_ROLLBACK_RETAINED", lambda: tc._rollback(tools, before, created, lock, workspace))
        self.assertTrue(tools.is_dir(), "the foreign empty replacement must not be removed")

    def test_pipeline_maps_import_and_directory_read_failures_to_missing_tool(self):
        with mock.patch.dict(sys.modules):
            sys.modules.pop("_modops_bundled_toolchain", None)
            with mock.patch("importlib.util.spec_from_file_location", side_effect=OSError("read denied")):
                self.stopped("TOOL_MISSING", ap.baseline_manifest)
        self.ready()
        with mock.patch.object(ap, "api", self.api), mock.patch.object(tc, "load_baseline", return_value=self.manifest), \
                mock.patch.object(self.api, "seven_zip_root", return_value=self.target), \
                mock.patch.object(tc, "_plain_dir", side_effect=tc.ToolchainError("TOOLCHAIN_ROOT_UNSAFE", "read denied")):
            self.stopped("TOOL_MISSING", lambda: ap.offline_seven_zip().__enter__())

    def test_open_time_replacement_is_refused_before_reading_the_other_file(self):
        file = self.tmp / "file"
        file.write_bytes(b"original")
        opener = open
        @contextlib.contextmanager
        def replaced(*args, **kw):
            other = self.tmp / "other"
            other.write_bytes(b"replaced")
            os.replace(other, file)
            with opener(*args, **kw) as fh:
                def forbidden(count):
                    raise AssertionError("replacement bytes must not be read")
                yield SimpleNamespace(fileno=fh.fileno, read=forbidden)
        with mock.patch("builtins.open", side_effect=replaced):
            self.refused("TOOLCHAIN_TOOL_HASH_MISMATCH", lambda: tc._hash_file(file, 8))

    def test_unknown_metadata_appearing_after_a_read_invalidates_the_tool(self):
        file = self.tmp / "file"
        file.write_bytes(b"bytes")
        actual = os.lstat
        for changes in ({"st_reparse_tag": 1}, {"st_mode": 0}):
            calls = 0
            def status(p, *args, **kw):
                nonlocal calls
                st = actual(p, *args, **kw)
                if Path(p) == file:
                    calls += 1
                    if calls > 1:
                        return self.altered(st, **changes)
                return st
            with mock.patch.object(tc.os, "lstat", side_effect=status):
                self.refused("TOOLCHAIN_TOOL_HASH_MISMATCH", lambda: tc._hash_file(file, 5))

    def test_pending_state_inspection_does_not_follow_a_parent_junction(self):
        actual = self.tmp / "actual"
        actual.mkdir()
        (actual / "foreign").write_bytes(b"keep")
        link = self.tmp / "link"
        junction(link, actual)
        self.refused("TOOLCHAIN_ROOT_UNSAFE", lambda: tc._check_pending(link / "7zip"))
        self.assertEqual((actual / "foreign").read_bytes(), b"keep")

    def test_workspace_directory_identity_is_required_even_with_the_original_marker(self):
        workspace = tc.Workspace(self.tmp, RUN)
        stash = self.tmp / "original"
        os.rename(workspace.path, stash)
        workspace.path.mkdir()
        os.rename(stash / tc.WORK_MARKER, workspace.marker)
        self.refused("TOOLCHAIN_WORKDIR_CHANGED", workspace.check)
        self.assertEqual(workspace.marker.read_bytes(), workspace.marker_raw)

    def test_marker_bytes_link_count_and_inconsistent_metadata_are_refused(self):
        workspace = tc.Workspace(self.tmp, RUN)
        os.link(workspace.marker, self.tmp / "alias")
        self.refused("TOOLCHAIN_WORKDIR_CHANGED", workspace.check)
        (self.tmp / "alias").unlink()
        actual = os.lstat
        for changes in ({"st_reparse_tag": 1}, {"st_mode": 0}, {"st_size": len(workspace.marker_raw) + 1}):
            def status(p, *args, **kw):
                st = actual(p, *args, **kw)
                return self.altered(st, **changes) if Path(p) == workspace.marker else st
            with mock.patch.object(tc.os, "lstat", side_effect=status):
                self.refused("TOOLCHAIN_WORKDIR_CHANGED", workspace.check)
        workspace.marker.write_bytes(b"x" * len(workspace.marker_raw))
        self.refused("TOOLCHAIN_WORKDIR_CHANGED", workspace.check)

    def test_reparse_metadata_during_failed_creation_prevents_cleanup(self):
        actual, close = os.lstat, os.close
        for part in ("directory", "marker"):
            parent = self.tmp / part
            parent.mkdir()
            path = parent / f"work-{RUN[:40]}-{'d' * 16}"
            marker = path / tc.WORK_MARKER
            failed = False
            def after_close(fd):
                nonlocal failed
                close(fd)
                failed = True
            def status(p, *args, **kw):
                st = actual(p, *args, **kw)
                chosen = path if part == "directory" else marker
                return self.altered(st, st_reparse_tag=1) if failed and Path(p) == chosen else st
            with mock.patch.object(tc.secrets, "token_hex", return_value="d" * 16), \
                    mock.patch.object(tc.os, "write", side_effect=PermissionError("write denied")), \
                    mock.patch.object(tc.os, "close", side_effect=after_close), mock.patch.object(tc.os, "lstat", side_effect=status):
                self.refused("TOOLCHAIN_ROLLBACK_RETAINED", lambda: tc.Workspace(parent, RUN))
            self.assertTrue(marker.is_file(), "unproven setup is retained, never removed")

    def test_embedded_null_in_the_exact_listing_recipe_is_a_run_refusal(self):
        entry = self.ready()
        workspace = tc.Workspace(self.tmp, RUN)
        root = self.tmp / "nul\x00root"
        self.refused("TOOLCHAIN_RUN_INVALID", lambda: self.run_tool(entry, root, workspace, seconds=1))
        self.assertEqual(self.api.run_calls, [])

    def test_lock_replacement_with_identical_bytes_is_not_removed(self):
        self.tools.mkdir()
        lock = tc._take_lock(self.tools, RUN)
        path = self.tools / tc.LOCK_NAME
        raw = path.read_bytes()
        other = self.tools / "other"
        other.write_bytes(raw)
        os.replace(other, path)
        self.refused("TOOLCHAIN_LOCK_LOST", lambda: tc._release_lock(self.tools, lock))
        self.assertEqual(path.read_bytes(), raw)

    def test_missing_parent_identity_and_reparse_transitions_block_rollback(self):
        actual = os.lstat
        for kind in ("unknown", "before-release", "after-release"):
            parent = self.tmp / kind
            tools, created, lock, workspace, before = self.rollback_fixture(parent)
            changed = False
            if kind == "unknown":
                created[0] = (parent, None)
            discard, release = workspace.discard, tc._release_lock
            def discard_then_change():
                nonlocal changed
                removed = discard()
                if kind == "before-release":
                    changed = True
                return removed
            def release_then_change(directory, identity):
                nonlocal changed
                release(directory, identity)
                if kind == "after-release":
                    changed = True
            def status(p, *args, **kw):
                st = actual(p, *args, **kw)
                if kind == "unknown" and Path(p) == parent:
                    return self.altered(st, st_ino=0)
                if changed and Path(p) == tools:
                    return self.altered(st, st_reparse_tag=1)
                return st
            with mock.patch.object(workspace, "discard", side_effect=discard_then_change), \
                    mock.patch.object(tc, "_release_lock", side_effect=release_then_change), mock.patch.object(tc.os, "lstat", side_effect=status):
                self.refused("TOOLCHAIN_ROLLBACK_RETAINED", lambda: tc._rollback(tools, before, created, lock, workspace))
            self.assertTrue(tools.is_dir())
            if kind != "after-release":
                self.assertTrue((tools / tc.LOCK_NAME).exists())

    def test_lock_creation_with_no_identity_never_dispatches_a_child(self):
        fstat = os.fstat
        calls = 0
        def status(fd):
            nonlocal calls
            calls += 1
            st = fstat(fd)
            return self.altered(st, st_ino=0) if calls == 1 else st
        with mock.patch.object(tc.os, "fstat", side_effect=status):
            self.refused("TOOLCHAIN_ROLLBACK_RETAINED", self.provision)
        self.assertEqual(self.api.child_calls, 0)
        self.assertTrue((self.tools / tc.LOCK_NAME).is_file())

    def test_two_missing_lock_identity_observations_do_not_prove_ownership(self):
        self.tools.mkdir()
        actual, fstat = os.lstat, os.fstat
        path = self.tools / tc.LOCK_NAME
        def status(p, *args, **kw):
            st = actual(p, *args, **kw)
            return self.altered(st, st_ino=0) if Path(p) == path else st
        with mock.patch.object(tc.os, "fstat", side_effect=lambda fd: self.altered(fstat(fd), st_ino=0)), \
                mock.patch.object(tc.os, "lstat", side_effect=status):
            self.refused("TOOLCHAIN_LOCK_LOST", lambda: tc._take_lock(self.tools, RUN))
        self.assertTrue(path.is_file())

    def test_postflight_lock_cleanup_failure_is_never_a_success(self):
        unlink = os.unlink
        def denied(path, *args, **kw):
            if Path(path) == self.tools / tc.LOCK_NAME:
                raise PermissionError("lock removal denied")
            return unlink(path, *args, **kw)
        with mock.patch.object(tc.os, "unlink", side_effect=denied):
            exc = self.refused("TOOLCHAIN_ROLLBACK_RETAINED", self.provision)
        self.assertEqual(exc.record["native"]["exit_code"], 0)
        self.assertTrue(self.target.is_dir())
        self.assertTrue((self.tools / tc.LOCK_NAME).exists())

    def test_unknown_descriptor_identity_after_read_is_not_verification(self):
        file = self.tmp / "file"
        file.write_bytes(b"bytes")
        fstat = os.fstat
        calls = 0
        def status(fd):
            nonlocal calls
            calls += 1
            st = fstat(fd)
            return self.altered(st, st_ino=0) if calls == 2 else st
        with mock.patch.object(tc.os, "fstat", side_effect=status):
            self.refused("TOOLCHAIN_TOOL_HASH_MISMATCH", lambda: tc._hash_file(file, 5))

    def test_directory_metadata_changed_after_ancestor_walk_blocks_workspace_reuse(self):
        workspace = tc.Workspace(self.tmp, RUN)
        actual = os.lstat
        for changes in ({"st_reparse_tag": 1}, {"st_mode": 0}):
            calls = 0
            def status(p, *args, **kw):
                nonlocal calls
                st = actual(p, *args, **kw)
                if Path(p) == workspace.path:
                    calls += 1
                    if calls > 1:
                        return self.altered(st, **changes)
                return st
            with mock.patch.object(tc.os, "lstat", side_effect=status):
                self.refused("TOOLCHAIN_WORKDIR_CHANGED", workspace.check)


class ShippingTests(Fixture):
    paths = ("tools/toolchain.py", "config/tool-manifests/baseline.json", "tools/path_preflight.py",
             "config/tool-manifests/baseline-supply-chain.json", "config/tool-manifests/baseline-supply-chain.schema.json")

    def test_export_materializes_both_baseline_files(self):
        script = ROOT / "scripts/export_public.py"
        if not script.exists():
            self.skipTest("the private export builder is not distributed in public snapshots")
        spec = importlib.util.spec_from_file_location("s2a_export", script)
        exporter = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(exporter)
        archive = io.BytesIO()
        with tarfile.open(fileobj=archive, mode="w") as tar:
            for rel in self.paths:
                data = (ROOT / rel).read_bytes()
                member = tarfile.TarInfo(rel)
                member.size = len(data)
                tar.addfile(member, io.BytesIO(data))
        def transport(*args):
            if args == ("archive", "--format=tar", "fixture"):
                return archive.getvalue()
            if args[0] == "show" and args[1] in {"fixture:" + value for value in exporter.REPLACE.values()}:
                return b"Public fixture document.\n"
            raise AssertionError(args)
        with mock.patch.object(exporter, "git", side_effect=transport):
            exporter.build("fixture", self.tmp)
        for rel in self.paths:
            self.assertEqual((self.tmp / rel).read_bytes(), (ROOT / rel).read_bytes())

    @unittest.skipUnless(os.name == "nt", "Windows launcher compiler")
    def test_bundle_resources_and_missing_payload_refusals(self):
        import re
        checkout = self.tmp / "public"
        for rel in ("tools", "scripts/runtime", "scripts/development", "docs/development"):
            shutil.copytree(ROOT / rel, checkout / rel, ignore=shutil.ignore_patterns("__pycache__", "bin"))
        launcher = (ROOT / "tools/Launcher/Build-Launcher.ps1").read_text(encoding="utf-8-sig")
        payload = re.search(r"(?m)^\$paths\s*=\s*(.+)$", launcher).group(1)
        for rel in re.findall(r"'([^']+)'", payload):
            source, dest = ROOT / rel, checkout / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            if source.is_dir():
                shutil.copytree(source, dest, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__", "bin"))
            else:
                shutil.copyfile(source, dest)
        def quote(value):
            return "'" + str(value).replace("'", "''") + "'"
        env = {k: v for k, v in os.environ.items() if k.upper() in ("SYSTEMROOT", "WINDIR", "COMSPEC", "PATH")}
        env.update(TEMP=str(self.tmp), TMP=str(self.tmp), USERPROFILE=str(self.tmp), LOCALAPPDATA=str(self.tmp),
                   MODOPS_NO_MODEL_CONFIG="1", PYTHONDONTWRITEBYTECODE="1")
        def build(label, inspect=False):
            out = self.tmp / label
            code = "$ErrorActionPreference='Stop'\n"
            code += "Import-Module Microsoft.PowerShell.Utility\nImport-Module Microsoft.PowerShell.Management\n"
            code += "try {\n& " + quote(checkout / "tools/Launcher/Build-Launcher.ps1") + " -OutDir " + quote(out) + " -Python " + quote(sys.executable) + "\n"
            if inspect:
                code += "$a=[Reflection.Assembly]::LoadFile(" + quote(out / "SkyrimModOps.exe") + ")\n"
                for rel in self.paths:
                    code += "$s=$a.GetManifestResourceStream(" + quote("payload/" + rel) + "); $m=New-Object IO.MemoryStream; $s.CopyTo($m)\n"
                    code += "[Console]::WriteLine('PAYLOAD:'+" + quote(rel + ":") + "+[Convert]::ToBase64String($m.ToArray())); $s.Dispose(); $m.Dispose()\n"
            code += "exit 0\n} catch { [Console]::WriteLine($_.Exception.Message); exit 1 }\n"
            argv = ["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand", base64.b64encode(code.encode("utf-16le")).decode("ascii")]
            # Keep native diagnostics: run_cli deliberately discards its separate stderr stream.
            argv = ["cmd.exe", "/d", "/s", "/c", subprocess.list2cmdline(argv) + " 2>&1"]
            rc, stdout = modops.run_cli("S2A_BUNDLE", argv, b"", str(checkout), env, 120, limit=4 << 20)
            return rc, stdout.decode("utf-8", errors="replace"), out / "SkyrimModOps.exe"
        rc, output, exe = build("complete", inspect=True)
        self.assertEqual(rc, 0, output)
        resources = {}
        for line in output.splitlines():
            if line.startswith("PAYLOAD:"):
                rel, encoded = line[len("PAYLOAD:"):].split(":", 1)
                resources[rel] = base64.b64decode(encoded, validate=True)
        self.assertEqual(resources, {rel: (ROOT / rel).read_bytes() for rel in self.paths})
        for index, rel in enumerate(self.paths):
            with self.subTest(missing=rel):
                source = checkout / rel
                data = source.read_bytes()
                source.unlink()
                try:
                    rc, output, exe = build("missing-" + str(index))
                    self.assertNotEqual(rc, 0, output)
                    self.assertFalse(exe.exists(), "an incomplete payload must not become a launcher")
                finally:
                    source.write_bytes(data)


class RoundTwoTests(Fixture):
    owned = PipelineGateTests.owned
    pipeline_provision = PipelineGateTests.pipeline_provision
    ready = BoundaryRegressionTests.ready

    def test_offline_payload_survives_unrelated_forensic_stage(self):
        self.ready()
        stage = self.tools / (".7zip-stage-" + "a" * 32)
        stage.mkdir()
        (stage / "forensic.txt").write_bytes(b"retained by ensure-tools")
        before = tree(self.tools)
        with mock.patch.object(ap, "api", self.api), mock.patch.object(tc, "load_baseline", return_value=self.manifest), \
                mock.patch.object(self.api, "seven_zip_root", return_value=self.target), \
                mock.patch.object(self.api, "ensure_seven_zip", create=True):
            with ap.offline_seven_zip():
                self.assertEqual(self.api.ensure_seven_zip(), self.target / "7z.exe")
        self.assertEqual(tree(self.tools), before)
        self.assertEqual(self.api.child_calls, 0)

    def test_post_setup_guards_preserve_stop_and_safety_classification(self):
        for phase in ("launch", "cleanup", "rollback"):
            for code in (*ap.SAFETY_FACTS, "STOPPED", "NO_OBSERVATION_OWNER_ACTIVE", "AUTONOMY_DISABLED"):
                with self.subTest(phase=phase, code=code):
                    self.tools = self.tmp / (phase + "-" + code)
                    self.target = self.tools / "7zip"
                    self.api = StandIn(self.manifest)
                    if phase == "rollback":
                        self.api.bootstrap = lambda target: None
                    terminal = {"STOPPED": "STOPPED", "NO_OBSERVATION_OWNER_ACTIVE": "DEFER",
                                "AUTONOMY_DISABLED": "AUTONOMY_DISABLED"}.get(code, "HARD_STOP")
                    original = ap.Stop(code, terminal, ap.TERMINAL_EXITS[terminal], details={"original": "guard"})
                    calls = 0
                    def guard(*args, **kwargs):
                        nonlocal calls
                        calls += 1
                        if calls == (2 if phase == "launch" else 3):
                            raise original
                    with mock.patch.object(ap, "stage_guard", side_effect=guard):
                        preserved = code in ap.SAFETY_FACTS or code == "STOPPED"
                        exc = self.stopped(code if preserved else "HARD_STOP",
                                           lambda: self.pipeline_provision(self.owned(), run_id=RUN))
                    if preserved:
                        self.assertIs(exc, original)
                    else:
                        self.assertIs(exc.__cause__, original)
                        self.assertEqual((exc.terminal, exc.exit_code), ("HARD_STOP", 1))
                        self.assertEqual(exc.details["toolchain_guard_code"], code)
                    self.assertEqual(exc.details["original"], "guard")
                    record = exc.details["toolchain_retained"]
                    self.assertEqual(record["phase"], phase)
                    self.assertEqual(record["removed"], [])
                    self.assertEqual(record["retained"], [str(self.tools)])
                    self.assertTrue((self.tools / tc.LOCK_NAME).is_file())
                    self.assertEqual(self.api.child_calls, 0 if phase == "launch" else 1)
                    previous = {"terminal": "DEFER", "exit": 4, "code": "NO_OBSERVATION_OWNER_ACTIVE",
                                "classification": {"kind": "DEFER", "reason": "synthetic"}}
                    outcome = ap.RunClosure.outcome(previous, exc)
                    if code in ap.SAFETY_FACTS:
                        self.assertEqual(outcome["code"], "AUTOPILOT_SAFETY_FACT")
                        self.assertEqual(outcome["classification"]["reason"], "FACT:" + ap.SAFETY_FACTS[code])
                    elif code == "STOPPED":
                        self.assertEqual((outcome["terminal"], outcome["code"], outcome["exit"]), ("STOPPED", "STOPPED", 3))
                    else:
                        self.assertEqual((outcome["terminal"], outcome["code"], outcome["exit"]), ("HARD_STOP", "HARD_STOP", 1))
                    advice = ap.TerminalReport.advice({"terminal": exc.terminal, "code": exc.code, "details": exc.details})
                    self.assertIn(tc.LOCK_NAME, advice)
                    self.assertNotIn("run again", advice.lower())
                    self.assertNotIn(ap.TerminalReport.NEW_RUN, advice)
                    self.assertNotIn("start a new run", advice.lower())
                    with mock.patch.object(ap, "OwnedSession", side_effect=exc):
                        result = ap.run_downloads(self.tmp / "refused-run", self.tmp / "downloads",
                                                  self.tmp / "mo2", "S2A", "1.7.104")
                    self.assertEqual((result["terminal"], result["code"], result["exit"]),
                                     (exc.terminal, exc.code, exc.exit_code))
                    self.assertFalse(result["run_reusable"])
                    self.assertIn(tc.LOCK_NAME, result["next_action"])
                    self.assertNotIn("run again", result["next_action"].lower())
                    self.assertEqual(ap.summary_document(result)["code"], exc.code)


class RoundThreeTests(Fixture):
    rollback_fixture = BoundaryRegressionTests.rollback_fixture
    owned = PipelineGateTests.owned
    pipeline_provision = PipelineGateTests.pipeline_provision

    def test_existing_baseline_lock_advice_requires_inspection_not_replay(self):
        self.tools.mkdir()
        tc._take_lock(self.tools, RUN)
        exc = self.stopped("HARD_STOP", lambda: self.pipeline_provision(self.owned(), run_id=RUN))
        self.assertEqual(exc.details["toolchain_code"], "TOOLCHAIN_LOCKED")
        advice = ap.TerminalReport.advice({"terminal": exc.terminal, "code": exc.code, "details": exc.details})
        self.assertIn(tc.LOCK_NAME, advice)
        self.assertNotIn("run again", advice.lower())
        self.assertNotIn(ap.TerminalReport.NEW_RUN, advice)
        self.assertNotIn("start a new run", advice.lower())
        with mock.patch.object(ap, "OwnedSession", side_effect=exc):
            result = ap.run_downloads(self.tmp / "refused-run", self.tmp / "downloads",
                                      self.tmp / "mo2", "S2A", "1.7.104")
        self.assertFalse(result["run_reusable"])
        self.assertIn(tc.LOCK_NAME, result["next_action"])
        self.assertNotIn("run again", result["next_action"].lower())
        self.assertEqual(self.api.child_calls, 0)

    def test_partial_cleanup_reports_exact_removed_and_retained_paths(self):
        for failure in ("workspace", "before-release", "after-release", "last-parent"):
            with self.subTest(failure=failure):
                parent = self.tmp / failure
                tools, created, lock, workspace, before = self.rollback_fixture(parent)
                remove_dir, release = os.rmdir, tc._release_lock
                blocked = {"workspace": workspace.path, "after-release": tools, "last-parent": parent}.get(failure)
                def rmdir(path, *args, **kwargs):
                    if Path(path) == blocked:
                        raise OSError("synthetic cleanup refusal")
                    return remove_dir(path, *args, **kwargs)
                def release_lock(directory, identity):
                    if failure == "before-release":
                        raise OSError("synthetic lock-release refusal")
                    return release(directory, identity)
                with mock.patch.object(tc.os, "rmdir", side_effect=rmdir), \
                        mock.patch.object(tc, "_release_lock", side_effect=release_lock):
                    exc = self.refused("TOOLCHAIN_ROLLBACK_RETAINED",
                                       lambda: tc._rollback(tools, before, created, lock, workspace))
                paths = [workspace.marker, workspace.path, tools / tc.LOCK_NAME, tools, parent]
                count = {"workspace": 1, "before-release": 2, "after-release": 3, "last-parent": 4}[failure]
                self.assertEqual(exc.record["removed"], [str(path) for path in paths[:count]])
                self.assertEqual(exc.record["retained"], [str(path) for path in paths[count:]])
                for path in paths[:count]:
                    self.assertFalse(os.path.lexists(path))
                for path in paths[count:]:
                    self.assertTrue(os.path.lexists(path))


class SelectedBoundaryTests(unittest.TestCase):
    def test_selected_tool_does_not_widen_baseline_listing_adapter(self):
        from test_modops_plan_seal import fixture_tool, H
        selected = fixture_tool(H)
        baseline = tc.load_baseline()
        self.assertEqual([e["name"] for e in baseline["tools"]], ["7zip"])
        with self.assertRaises(tc.ToolchainError):
            tc.validate_tool(selected)
        with self.assertRaises(tc.ToolchainError):
            tc.validate_selected_manifest(baseline)

    def test_selected_preflight_capacity_failure_is_nonmutating(self):
        pp = tc._local_module("path_preflight")
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / "never"
            with mock.patch.object(pp, "preflight", side_effect=pp.PreflightError("PATH_SPACE", "synthetic")), self.assertRaises(tc.ToolchainError) as caught:
                tc._selected_preflight(target, [])
            self.assertEqual(caught.exception.code, "SELECTED_PREFLIGHT")
            self.assertFalse(target.exists())

    def test_selected_process_cap_prevents_descendant_start(self):
        if os.name != "nt":
            self.skipTest("Windows active-process cap")
        with tempfile.TemporaryDirectory() as temp:
            marker = Path(temp) / "forbidden-child"
            script = ("# S5_CHILD_LIMIT\nimport pathlib,subprocess,sys\n"
                      "try:\n p=subprocess.Popen([sys.executable,'-I','-B','-c',"
                      "'import pathlib,sys; pathlib.Path(sys.argv[1]).write_bytes(b\"child\")',sys.argv[1]])\n"
                      "except OSError:\n print('CHILD_BLOCKED')\n"
                      "else:\n p.wait(); print('CHILD_STARTED')\n")
            code, raw = tc.run_bounded(modops, [sys.executable, "-I", "-B", "-c", script, str(marker)],
                                      temp, dict(os.environ, TEMP=temp, TMP=temp), 10, 4096, process_limit=1)
            self.assertEqual((code, raw.strip()), (0, b"CHILD_BLOCKED"))
            self.assertFalse(marker.exists())

    def test_invalid_process_cap_refuses_before_process_creation(self):
        for bound in (0, True, 65):
            with self.subTest(bound=bound), mock.patch.object(modops.subprocess, "Popen", side_effect=AssertionError("dispatch")):
                with self.assertRaises(tc.ToolchainError) as caught:
                    tc.run_bounded(modops, [], self, {}, 10, 4096, process_limit=bound)
                self.assertEqual(caught.exception.code, "TOOLCHAIN_LIMITS_INVALID")


    def test_selected_version_recipe_retains_native_cleanup_evidence(self):
        if os.name != "nt":
            self.skipTest("Windows bounded native recipe")
        with tempfile.TemporaryDirectory() as temp:
            # Existing interpreter is a harness probe, not a qualified candidate.
            try:
                result = tc._selected_native(modops, Path(sys.executable), Path(temp),
                                             {"seconds":30, "stdout_bytes":4096, "processes":3})
            except tc.ToolchainError as exc:
                self.fail(repr(exc.record))
            self.assertEqual(result["result"]["Stdout"].strip(), "Python " + sys.version.split()[0])
            self.assertEqual(result["result"]["PostExitAccounting"], "POST_EXIT_EMPTY")
            self.assertEqual(result["result"]["FinalCleanupAccounting"], "FINAL_CLEANUP_EMPTY")

if __name__ == "__main__":
    unittest.main()

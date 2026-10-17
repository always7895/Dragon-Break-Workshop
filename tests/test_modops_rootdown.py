"""H2b (F-p19-cloud): every check of a path under Documents or of a formal-save baseline root walks the UNRESOLVED path root down from DirEntry metadata and
refuses before anything resolves it. Synthetic folders only: no real Documents, My Games, saves or MO2 instance is read; link and cloud states are fake DirEntry
metadata injected through an os.scandir seam, and every resolving call under the synthetic Documents folder is patched to fail the test.
"""
import contextlib
import json
import os
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from mo2fixture import modops
import test_modops_autopilot as apt

ap = modops.toolkit_sibling("autopilot")

LINK = dict(mode=stat.S_IFLNK, attrs=0x400, tag=0xA000000C)
JUNCTION = dict(attrs=0x400, tag=0xA0000003)
RECALL = dict(attrs=0x400 | 0x40000, tag=0x9000601A)  # recall on open: a cloud reparse tag with a recall bit
OFFLINE = dict(attrs=0x400 | 0x1000, tag=0x9000601A)
RESIDENT = dict(attrs=0x400, tag=0x9000601A)  # resident, non-name-surrogate cloud entry: only the formal rule admits it
BIT_ONLY = dict(attrs=0x40000, tag=0)  # a recall bit with no reparse point (kept: the link rule admits it, the strict and formal rules refuse it)


class Entry:
    """A DirEntry stand-in with chosen metadata. Like the real call, stat(follow_symlinks=False) reports the entry itself (the injected link or cloud
    state) and stat(follow_symlinks=True) reports what a followed link leads to: a plain folder."""
    def __init__(self, name, st):
        self.name, self._st = name, st

    def stat(self, follow_symlinks=True):
        if follow_symlinks:
            return mock.Mock(st_mode=stat.S_IFDIR, st_nlink=1, st_file_attributes=0x10, st_reparse_tag=0)
        return self._st


def fake(real, *, mode=None, attrs=None, tag=0):
    return mock.Mock(st_mode=real.st_mode if mode is None else mode, st_nlink=1,
                     st_file_attributes=getattr(real, "st_file_attributes", 0) if attrs is None else attrs, st_reparse_tag=tag)


def key(path):
    return os.path.normcase(str(path))


class Fixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.docs = self.root / "documents"
        self.mygames = self.docs / "My Games"
        self.games = self.mygames / "Skyrim Special Edition"
        self.saves = self.games / "Saves"
        self.saves.mkdir(parents=True)
        (self.saves / "formal.ess").write_bytes(b"synthetic formal save: never a real save")

    def meta(self, node, spec):
        real = os.lstat(node)
        return fake(real, **spec)

    @contextlib.contextmanager
    def seam(self, overrides=None, inject=None, forbid=True):
        """Patch os.scandir (record every listed folder, replace chosen entries' metadata, list extra entries first) and make every call that
        resolves a path under the synthetic Documents folder fail. Yields the list of listed folders."""
        overrides, inject, calls, real = overrides or {}, inject or {}, [], os.scandir
        docs = key(self.docs)

        def scandir(path):
            folder = key(path)
            calls.append(folder)
            inner = real(path)

            class Listing:
                def __enter__(self):
                    inner.__enter__()
                    return self

                def __exit__(self, *exc):
                    return inner.__exit__(*exc)

                def __iter__(self):
                    yield from inject.get(folder, ())
                    for entry in inner:
                        child = key(os.path.join(folder, entry.name))
                        yield Entry(entry.name, overrides[child]) if child in overrides else entry
            return Listing()

        def under(value):
            return forbid and key(value).startswith(docs)
        real_resolve, real_realpath = Path.resolve, os.path.realpath

        def resolve(self_, *a, **k):
            if under(self_):
                raise AssertionError("Path.resolve of " + str(self_))
            return real_resolve(self_, *a, **k)

        def realpath(path, *a, **k):
            if under(path):
                raise AssertionError("realpath of " + str(path))
            return real_realpath(path, *a, **k)
        import nt
        real_final = nt._getfinalpathname

        def final(path, *a, **k):
            if under(path):
                raise AssertionError("_getfinalpathname of " + str(path))
            return real_final(path, *a, **k)
        with contextlib.ExitStack() as stack:
            stack.enter_context(mock.patch.object(os, "scandir", scandir))
            stack.enter_context(mock.patch.object(Path, "resolve", resolve))
            stack.enter_context(mock.patch.object(os.path, "realpath", realpath))
            stack.enter_context(mock.patch.object(nt, "_getfinalpathname", final))
            yield calls

    def assert_refused_untouched(self, node, calls):
        """A refused node is never enumerated, so nothing below it was listed either."""
        self.assertNotIn(key(node), calls)
        self.assertFalse([c for c in calls if c.startswith(key(node) + os.sep)], calls)


class WalkTests(Fixture):
    def test_a_plain_path_is_admitted_and_an_absent_one_is_absent(self):
        for admit in (modops.root_down_admit_link, modops.root_down_admit_strict, ap.formal_admit):
            with self.subTest(admit=admit.__name__):
                reason, exists, st = modops.root_down_walk(self.games, admit)
                self.assertEqual((reason, exists, stat.S_ISDIR(st.st_mode)), (None, True, True))
                self.assertEqual(modops.root_down_walk(self.games / "absent" / "deeper", admit), (None, False, None))

    def test_a_link_or_cloud_leaf_is_refused_by_its_rule(self):
        for label, spec in (("symlink", LINK), ("recall", RECALL)):
            for admit in (modops.root_down_admit_link, modops.root_down_admit_strict, ap.formal_admit):
                with self.subTest(case=label, rule=admit.__name__), self.seam({key(self.saves): self.meta(self.saves, spec)}):
                    self.assertIsNotNone(modops.root_down_walk(self.saves, admit)[0])

    def test_an_ancestor_that_is_not_a_folder_is_refused_by_the_link_and_formal_rules(self):
        for node in (self.mygames, self.games):
            for admit in (modops.root_down_admit_link, ap.formal_admit):
                with self.subTest(node=node.name, rule=admit.__name__), self.seam({key(node): self.meta(node, dict(mode=stat.S_IFREG))}):
                    self.assertIsNotNone(modops.root_down_walk(self.saves, admit)[0])

    def test_a_name_win32_would_rewrite_is_never_passed_on(self):
        for name in ("my games.", "my games ", "nul", "AUX.txt", "clock$", "conin$ .x", "com1", "lpt\u00b2"):
            folder = self.docs / name
            entry = Entry(name, self.meta(self.docs, {}))
            for admit in (modops.root_down_admit_link, modops.root_down_admit_strict, ap.formal_admit):
                with self.subTest(name=name, rule=admit.__name__), self.seam(inject={key(self.docs): [entry]}) as calls:
                    self.assertEqual(modops.root_down_walk(folder / "sub", admit)[0], "UNREADABLE")
                    self.assertNotIn(key(folder), calls)  # never handed to os.scandir
        for name in ("plain", "dot.in.the.middle", "console", "a.b"):
            self.assertFalse(modops._root_down_rewritten(name), name)

    def test_an_alias_that_maps_to_a_rewritten_long_name_is_unreadable_before_any_call_with_it(self):
        for long_name in ("x.", "x ", "NUL", "clock$"):
            entry = Entry(long_name, self.meta(self.docs, {}))  # the entry the alias denotes
            with self.subTest(long_name=long_name), mock.patch.object(modops, "_root_down_alias", return_value=long_name),                     self.seam(inject={key(self.docs): [entry]}) as calls:
                self.assertEqual(modops.root_down_walk(self.docs / "XXXXXX~1" / "sub", modops.root_down_admit_link)[0], "UNREADABLE")
                self.assertNotIn(key(self.docs / long_name), calls)

    def test_a_failing_listing_of_an_admitted_folder_is_never_absence(self):
        real = os.scandir
        for error in (FileNotFoundError(2, "gone"), NotADirectoryError(20, "not a directory"), PermissionError(5, "denied")):
            def scandir(path, *args, **kwargs):
                if key(path) == key(self.mygames):
                    raise error
                return real(path, *args, **kwargs)
            for tail in (("Skyrim Special Edition",), ("nosuch",)):  # an existing and an absent child of the folder that cannot be listed
                for admit in (modops.root_down_admit_link, modops.root_down_admit_strict, ap.formal_admit):
                    with self.subTest(error=type(error).__name__, tail=tail, rule=admit.__name__), mock.patch.object(os, "scandir", scandir):
                        self.assertEqual(modops.root_down_walk(self.mygames.joinpath(*tail), admit), ("UNREADABLE", True, None))
            for formal in (False, True):  # the sites, for every error: absent=True must not skip the walk
                with self.subTest(error=type(error).__name__, formal=formal), mock.patch.object(os, "scandir", scandir):
                    with self.assertRaises(ap.Stop):
                        ap.checked_path(str(self.mygames / "nosuch"), absent=True, formal=formal)

    def test_an_input_component_that_is_a_device_name_is_never_handed_to_the_kernel(self):
        import ctypes
        from ctypes import wintypes
        calls = []

        class Kernel:
            pass
        kernel = Kernel()
        kernel.FindFirstFileW = lambda path, data: calls.append(path) or wintypes.HANDLE(-1).value  # an unguarded call would read as "not found"
        kernel.FindNextFileW = lambda handle, data: 0
        kernel.FindClose = lambda handle: 1
        for name in ("com1", "nul", "clock$"):
            for admit in (modops.root_down_admit_link, modops.root_down_admit_strict, ap.formal_admit):
                with self.subTest(name=name, rule=admit.__name__), mock.patch.object(ctypes, "WinDLL", return_value=kernel), \
                        mock.patch.object(ctypes, "get_last_error", return_value=2), self.seam() as listed:
                    self.assertEqual(modops.root_down_walk(self.docs / name / "sub", admit), ("UNREADABLE", True, None))
                    self.assertNotIn(key(self.docs / name), listed)
        self.assertEqual(calls, [])

    def test_absence_is_decided_only_positively(self):
        self.assertEqual(modops.root_down_walk(self.mygames / "nosuch" / "deeper", modops.root_down_admit_link), (None, False, None))  # (c)
        with mock.patch.object(os, "lstat", side_effect=FileNotFoundError(2, "no such drive")):  # (a)
            self.assertEqual(modops.root_down_walk(self.docs, modops.root_down_admit_link), (None, False, None))
        with mock.patch.object(os, "lstat", side_effect=PermissionError(5, "denied")):
            self.assertEqual(modops.root_down_walk(self.docs, modops.root_down_admit_link), ("UNREADABLE", True, None))
        afile = self.docs / "afile"
        afile.write_bytes(b"x")
        with self.seam() as calls:  # (b) under the strict rule (the others refuse a file ancestor): nothing exists below an admitted file; it is never listed
            self.assertEqual(modops.root_down_walk(afile / "x" / "y", modops.root_down_admit_strict)[:2], (None, False))
            self.assertNotIn(key(afile), calls)
        self.assertEqual(modops.root_down_walk(afile / "x", modops.root_down_admit_link)[0], "NOT_FOLDER")

    def test_every_ancestor_folder_is_listed_once_root_down(self):
        with self.seam() as calls:
            modops.root_down_walk(self.games, modops.root_down_admit_strict)
        self.assertEqual(calls, [key(n.parent) for n in reversed((self.games, *self.games.parents)) if n != n.parent])

    def test_link_and_cloud_ancestors_refuse_without_resolution_or_enumeration(self):
        for node in (self.mygames, self.games):
            for label, spec in (("symlink", LINK), ("junction", JUNCTION), ("recall", RECALL), ("offline", OFFLINE)):
                for admit in (modops.root_down_admit_link, modops.root_down_admit_strict, ap.formal_admit):
                    with self.subTest(node=node.name, case=label, rule=admit.__name__):
                        with self.seam({key(node): self.meta(node, spec)}) as calls:
                            reason, exists, _ = modops.root_down_walk(self.saves, admit)
                        self.assertIsNotNone(reason)
                        self.assertTrue(exists)
                        self.assert_refused_untouched(node, calls)

    def test_a_resident_cloud_ancestor_is_admitted_only_by_the_formal_rule(self):
        for node in (self.mygames, self.games):
            st = {key(node): self.meta(node, RESIDENT)}
            with self.seam(st):
                self.assertEqual(modops.root_down_walk(self.saves, ap.formal_admit)[0], None)
                self.assertEqual(modops.root_down_walk(self.saves, modops.root_down_admit_link)[0], "REPARSE_POINT")
                self.assertEqual(modops.root_down_walk(self.saves, modops.root_down_admit_strict)[0], "REPARSE_POINT")

    def test_a_cloud_bit_without_a_reparse_point_keeps_each_rule(self):
        st = {key(self.mygames): self.meta(self.mygames, BIT_ONLY)}
        with self.seam(st):
            self.assertIsNone(modops.root_down_walk(self.saves, modops.root_down_admit_link)[0])  # as tf_plain and checked_path always were
            self.assertEqual(modops.root_down_walk(self.saves, modops.root_down_admit_strict)[0], "CLOUD_PLACEHOLDER")  # as qa_plain_problem
            self.assertEqual(modops.root_down_walk(self.saves, ap.formal_admit)[0], "FORMAL_SAFE_REFUSED")

    def test_two_case_insensitive_matches_refuse(self):
        twice = Entry("MY GAMES", self.meta(self.mygames, {}))
        for admit in (modops.root_down_admit_link, modops.root_down_admit_strict, ap.formal_admit):
            with self.subTest(rule=admit.__name__), self.seam(inject={key(self.docs): [twice]}) as calls:
                self.assertEqual(modops.root_down_walk(self.saves, admit)[0], "AMBIGUOUS")
                self.assertNotIn(key(self.mygames), calls)

    def test_the_entry_bound_refuses_and_a_unreadable_folder_is_unreadable(self):
        extra = [Entry("x%d" % i, self.meta(self.docs, {})) for i in range(3)]
        with mock.patch.object(modops, "ROOT_DOWN_ENTRY_LIMIT", 2), self.seam(inject={key(self.docs): extra}):
            with self.assertRaises(modops._RootDownStop) as caught:  # only the synthetic folder is listed: independent of any real folder's size
                modops._root_down_entry(self.docs, "My Games")
            self.assertEqual(caught.exception.reason, "TOO_MANY")
            self.assertEqual(modops.root_down_walk(self.saves, modops.root_down_admit_link)[0], "TOO_MANY")
        with mock.patch.object(modops, "ROOT_DOWN_ENTRY_LIMIT", 10), self.seam(inject={key(self.docs): extra}):
            self.assertEqual(modops._root_down_entry(self.docs, "My Games")[0].st_mode & stat.S_IFDIR, stat.S_IFDIR)  # below the bound
        with mock.patch.object(os, "scandir", side_effect=PermissionError(5, "denied")):
            self.assertEqual(modops.root_down_walk(self.saves, modops.root_down_admit_link)[0], "UNREADABLE")

    def test_a_real_junction_ancestor_is_refused(self):
        target = self.root / "target"
        (target / "Skyrim Special Edition").mkdir(parents=True)
        link = self.docs / "Linked"
        done = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], capture_output=True, text=True)
        if done.returncode != 0:
            self.skipTest("cannot create a junction here: " + (done.stdout + done.stderr)[:120])
        self.addCleanup(lambda: os.rmdir(link) if os.path.lexists(link) else None)
        for admit in (modops.root_down_admit_link, modops.root_down_admit_strict, ap.formal_admit):
            with self.subTest(rule=admit.__name__):
                reason, _, _ = modops.root_down_walk(link / "Skyrim Special Edition", admit)
                self.assertIsNotNone(reason)
        with self.seam():
            with self.assertRaises(ap.Stop):
                ap.checked_path(str(link / "Skyrim Special Edition"), absent=True)
            with self.assertRaises(ap.Stop):
                ap.checked_path(str(link / "Skyrim Special Edition"), absent=True, formal=True)
            with self.assertRaises(modops.ModopsError) as caught:
                modops.tf_checked(str(link / "Skyrim Special Edition"), "synthetic")
            self.assertEqual(caught.exception.code, "TRIALFEEDBACK_PATH_ALIAS")


class SiteFixture(Fixture):
    """Each site is a callable path -> admitted (True) or refused (False)."""
    def setUp(self):
        super().setUp()
        self.baseline = self.root / "FORMAL-SAVES.json"
        self.baseline.write_bytes(json.dumps({"roots": [str(self.saves)]}).encode("utf-8"))

    def checked(self, formal):
        def site():
            try:
                ap.checked_path(str(self.saves), absent=True, formal=formal)
            except ap.Stop:
                return False
            return True
        return site

    def tf_checked(self):
        try:
            modops.tf_checked(str(self.saves), "synthetic")
        except modops.ModopsError as exc:
            self.assertIn(exc.code, ("TRIALFEEDBACK_PATH_ALIAS", "TRIALFEEDBACK_PATH_UNREADABLE"))
            return False
        return True

    def tf_baseline(self):
        try:
            roots, _ = modops.tf_baseline(modops._TfRun(), self.baseline)
        except modops.ModopsError as exc:
            self.assertEqual(exc.code, "TRIALFEEDBACK_PATH_ALIAS")
            return False
        return roots == [self.saves]

    def baseline_read(self):
        try:
            roots, _ = ap.FormalSaves.baseline_read(modops._TfRun(), self.baseline)
        except ap.Stop as exc:
            self.assertEqual(exc.code, "FORMAL_SAVE_PROTECTION_FAILED")
            return False
        return roots == [self.saves]

    def p19(self, probe):
        """True when Table P passes row P19 for the probe (it then stops at the stubbed row P20)."""
        formal = mock.Mock(roots=[str(self.saves)] if probe == "BASELINE_ROOT" else [str(self.root / "other-saves")], configured=True)
        (self.root / "other-saves").mkdir(exist_ok=True)
        p = mock.Mock(target_spelling=self.root / "mo2", formal=formal, run=self.root / "run", tick=lambda: None)
        p.run.mkdir(exist_ok=True)
        with contextlib.ExitStack() as stack:
            stack.enter_context(mock.patch.object(modops, "dedicated_check", return_value={"ok": True}))
            stack.enter_context(mock.patch.object(modops, "dedicated_overlap", return_value=False))
            stack.enter_context(mock.patch.object(modops, "qa_documents_dir", return_value=self.docs))
            stack.enter_context(mock.patch.object(ap, "predicted_launch_paths", return_value=[]))
            stack.enter_context(mock.patch.object(modops, "exempt_set", return_value={"problem": {"reason": "STUB_P20"}}))
            plan, refusal = ap.observed_launch_table(p)
        self.assertIsNone(plan)
        self.last_refusal = refusal
        if refusal["row"] == "P20":
            return True
        self.assertEqual(refusal["row"], "P19", refusal)
        self.assertTrue(refusal["reason"].startswith(probe + "_"), refusal)
        return False

    def sites(self):
        return {"checked_path formal": (self.checked(True), "formal"), "checked_path strict": (self.checked(False), "link"),
                "tf_checked": (self.tf_checked, "link"), "tf_baseline": (self.tf_baseline, "link"),
                "FormalSaves.baseline_read": (self.baseline_read, "baseline"),
                "P19 MY_GAMES": (lambda: self.p19("MY_GAMES"), "strict"), "P19 BASELINE_ROOT": (lambda: self.p19("BASELINE_ROOT"), "strict")}


class SiteTests(SiteFixture):
    # verdict of each rule for each injected ancestor state; the rules are the ones the sites enforced before H2b
    # baseline_read: tf_baseline (link rule) first, then, only after a PATH_ALIAS refusal, the formal rule: a node either admits
    EXPECT = {
        "plain": {"formal": True, "link": True, "strict": True, "baseline": True},
        "symlink": {"formal": False, "link": False, "strict": False, "baseline": False},
        "junction": {"formal": False, "link": False, "strict": False, "baseline": False},
        "recall": {"formal": False, "link": False, "strict": False, "baseline": False},
        "offline": {"formal": False, "link": False, "strict": False, "baseline": False},
        "resident cloud": {"formal": True, "link": False, "strict": False, "baseline": True},
        "bit only": {"formal": False, "link": True, "strict": False, "baseline": True},
    }
    SPECS = {"plain": {}, "symlink": LINK, "junction": JUNCTION, "recall": RECALL, "offline": OFFLINE, "resident cloud": RESIDENT, "bit only": BIT_ONLY}

    def test_every_site_applies_its_unchanged_admission_rule_to_every_ancestor_state(self):
        for node in (self.mygames, self.games):
            for state, spec in self.SPECS.items():
                for name, (site, rule) in self.sites().items():
                    with self.subTest(node=node.name, state=state, site=name):
                        overrides = {key(node): self.meta(node, spec)} if spec else {}
                        forbid = not self.EXPECT[state][rule]
                        with self.seam(overrides, forbid=forbid) as calls:
                            admitted = site()
                        self.assertEqual(admitted, self.EXPECT[state][rule])
                        if not admitted:  # refused: before any resolution (the seam fails the test on one) and without listing the node or below
                            self.assert_refused_untouched(node, calls)

    def test_the_namespace_check_runs_only_after_the_walk_passed(self):
        with mock.patch.object(modops, "ni_named_roots", side_effect=modops.ModopsError("PLAN_PATH_UNSUPPORTED", "synthetic namespace drift")) as named:
            with self.assertRaises(modops.ModopsError) as caught:
                ap.checked_path(str(self.saves), absent=True)
            self.assertEqual(caught.exception.code, "PLAN_PATH_UNSUPPORTED")
            named.reset_mock()
            with self.seam({key(self.mygames): self.meta(self.mygames, LINK)}), self.assertRaises(ap.Stop):
                ap.checked_path(str(self.saves), absent=True)
            named.assert_not_called()  # the walk refused first: nothing that resolves ran

    def test_p19_maps_an_unlistable_ancestry_to_metadata_unreadable(self):
        real = os.scandir

        def scandir(path, *args, **kwargs):
            if key(path) == key(self.docs):
                raise PermissionError(5, "denied")
            return real(path, *args, **kwargs)
        for probe in ("MY_GAMES", "BASELINE_ROOT"):
            with self.subTest(probe=probe), mock.patch.object(os, "scandir", scandir):
                self.assertFalse(self.p19(probe))
                self.assertEqual((self.last_refusal["row"], self.last_refusal["reason"], self.last_refusal["codes"]),
                                 ("P19", probe + "_METADATA_UNREADABLE", ["METADATA_UNREADABLE"]))

    def test_a_plain_path_gives_the_same_result_as_before(self):
        self.assertEqual(ap.checked_path(str(self.saves), absent=True), self.saves)
        self.assertEqual(ap.checked_path(str(self.saves), absent=True, formal=True), self.saves)
        self.assertEqual(ap.checked_path(str(self.saves / "later"), absent=True), self.saves / "later")
        with self.assertRaises(ap.Stop) as caught:
            ap.checked_path(str(self.saves / "later"))
        self.assertEqual(caught.exception.code, "AUTOPILOT_PATH_UNSAFE")
        self.assertEqual(ap.checked_path(str(self.saves / "formal.ess"), directory=False), self.saves / "formal.ess")
        self.assertEqual(modops.tf_checked(str(self.saves), "synthetic")[0], self.saves)
        self.assertEqual(modops.tf_checked(str(self.saves / "absent"), "synthetic"), (self.saves / "absent", None))
        self.assertEqual(modops.tf_baseline(modops._TfRun(), self.baseline)[0], [self.saves])

    def test_two_case_insensitive_matches_refuse_at_every_site(self):
        twice = Entry("MY GAMES", self.meta(self.mygames, {}))
        for name, (site, _) in self.sites().items():
            with self.subTest(site=name), self.seam(inject={key(self.docs): [twice]}) as calls:
                self.assertFalse(site())
                self.assertNotIn(key(self.mygames), calls)

    def test_the_entry_bound_maps_to_each_sites_code(self):
        extra = [Entry("x%d" % i, self.meta(self.docs, {})) for i in range(3)]
        with mock.patch.object(modops, "ROOT_DOWN_ENTRY_LIMIT", 2), self.seam(inject={key(self.docs): extra}):
            with self.assertRaises(ap.Stop) as caught:
                ap.checked_path(str(self.saves), absent=True, formal=True)
            self.assertEqual(caught.exception.code, "FORMAL_SAVE_PROTECTION_FAILED")
            with self.assertRaises(ap.Stop) as caught:
                ap.checked_path(str(self.saves), absent=True)
            self.assertEqual(caught.exception.code, "AUTOPILOT_PATH_UNSAFE")
            with self.assertRaises(modops.ModopsError) as caught:
                modops.tf_checked(str(self.saves), "synthetic")
            self.assertEqual(caught.exception.code, "TRIALFEEDBACK_PATH_UNREADABLE")

    def test_the_resident_cloud_exception_does_not_cover_a_neighbouring_state(self):
        # formal rule: a resident cloud ancestor with an offline bit or a name-surrogate tag is refused, as formal_safe always did
        for spec in (dict(attrs=0x400 | 0x1000, tag=0x9000601A), dict(attrs=0x400, tag=0xA000000C), dict(attrs=0x400 | 0x400000, tag=0x9000601A)):
            with self.subTest(spec=spec), self.seam({key(self.mygames): self.meta(self.mygames, spec)}):
                self.assertFalse(self.checked(True)())


def short_name(path):
    """The 8.3 alias of the last component of an existing path (GetShortPathNameW), or None where the volume creates none."""
    import ctypes
    buffer = ctypes.create_unicode_buffer(1024)
    if not ctypes.windll.kernel32.GetShortPathNameW(str(path), buffer, 1024):
        return None
    name = Path(buffer.value).name
    return None if os.path.normcase(name) == os.path.normcase(Path(path).name) else name


class SymlinkTests(Fixture):
    """A real symbolic-link ancestor (needs the symlink privilege; skipped where creation is refused): DirEntry.stat() must not follow it."""
    def setUp(self):
        super().setUp()
        target = self.root / "symlink target"
        (target / "Skyrim Special Edition").mkdir(parents=True)
        self.link = self.docs / "linked games"
        try:
            os.symlink(target, self.link, target_is_directory=True)
        except (OSError, NotImplementedError) as exc:
            self.skipTest("cannot create a symbolic link here: " + str(exc)[:100])
        self.addCleanup(lambda: os.rmdir(self.link) if os.path.lexists(self.link) else None)

    def test_a_symbolic_link_ancestor_is_refused_everywhere_before_it_is_followed(self):
        for admit in (modops.root_down_admit_link, modops.root_down_admit_strict, ap.formal_admit):
            with self.subTest(rule=admit.__name__), self.seam() as calls:
                self.assertEqual(modops.root_down_walk(self.link / "Skyrim Special Edition", admit)[:2], ("REPARSE_POINT" if admit is not ap.formal_admit else "FORMAL_SAFE_REFUSED", True))
                self.assertNotIn(key(self.link), calls)
        for formal in (False, True):
            for absent in (False, True):
                with self.subTest(formal=formal, absent=absent), self.seam():
                    with self.assertRaises(ap.Stop):
                        ap.checked_path(str(self.link / "Skyrim Special Edition"), absent=absent, formal=formal)
        with self.seam():
            with self.assertRaises(modops.ModopsError) as caught:
                modops.tf_checked(str(self.link / "Skyrim Special Edition"), "synthetic")
            self.assertEqual(caught.exception.code, "TRIALFEEDBACK_PATH_ALIAS")


class LookupErrorTests(Fixture):
    """H2b repair 3: the outcomes of the 8.3 lookup that need no real alias (a fake kernel and a plain non-wildcard name), so they run on a volume that
    creates no 8.3 names too (AliasTests skips there)."""
    NAME = "NOALIAS~1"

    def test_lookup_outcomes_other_than_one_exact_alias_are_not_absent(self):
        with mock.patch.object(modops, "_root_down_alias", side_effect=modops._RootDownStop("UNREADABLE")):
            self.assertEqual(modops.root_down_walk(self.docs / self.NAME, modops.root_down_admit_link)[0], "UNREADABLE")
        with mock.patch.object(modops, "_root_down_alias", return_value="vanished after the lookup"):
            self.assertEqual(modops.root_down_walk(self.docs / self.NAME, modops.root_down_admit_link)[0], "UNREADABLE")
        for name in ("*", "a?b", "x:y"):
            with self.assertRaises(modops._RootDownStop):
                modops._root_down_alias(self.docs, name)

    def test_only_error_2_of_the_lookup_is_absent_and_3_206_and_the_rest_are_unreadable(self):
        import ctypes
        from ctypes import wintypes

        def fake_kernel(first):
            class Kernel:
                pass
            kernel = Kernel()
            kernel.FindFirstFileW = lambda path, data: first
            kernel.FindNextFileW = lambda handle, data: 0
            kernel.FindClose = lambda handle: 1
            return kernel
        invalid = wintypes.HANDLE(-1).value
        for error, expected in ((5, modops._RootDownStop), (3, modops._RootDownStop), (206, modops._RootDownStop), (2, FileNotFoundError)):
            with self.subTest(error=error), mock.patch.object(ctypes, "WinDLL", return_value=fake_kernel(invalid)), \
                    mock.patch.object(ctypes, "get_last_error", return_value=error):
                with self.assertRaises(expected):
                    modops._root_down_alias(self.docs, self.NAME)
        for error, reason in ((3, "UNREADABLE"), (206, "UNREADABLE"), (2, None)):  # through the walk: only 2 reads as absent
            with self.subTest(walk_error=error), mock.patch.object(ctypes, "WinDLL", return_value=fake_kernel(invalid)), \
                    mock.patch.object(ctypes, "get_last_error", return_value=error):
                self.assertEqual(modops.root_down_walk(self.docs / self.NAME / "sub", modops.root_down_admit_link),
                                 (reason, True, None) if reason else (None, False, None))


    def fake_kernel(self, long_name, alias, *, more=0):
        """A kernel whose FindFirstFileW fills the find data with one entry (long_name, alias): the 8.3 mapping without a volume that has 8.3 names."""
        calls = []

        class Kernel:
            pass
        kernel = Kernel()

        def first(path, ref):
            calls.append(path)
            ref._obj.cFileName, ref._obj.cAlternateFileName = long_name, alias
            return 4321
        kernel.FindFirstFileW = first
        kernel.FindNextFileW = lambda handle, data: more
        kernel.FindClose = lambda handle: calls.append("close") or 1
        return kernel, calls

    def mapped(self, kernel, error=18):
        import ctypes
        stack = contextlib.ExitStack()
        stack.enter_context(mock.patch.object(ctypes, "WinDLL", return_value=kernel))
        stack.enter_context(mock.patch.object(ctypes, "get_last_error", return_value=error))
        return stack

    def test_an_exact_alias_is_mapped_to_the_long_name_and_the_walk_goes_on_with_it(self):
        longdir = self.docs / "long name for h2b"
        (longdir / "sub").mkdir(parents=True)
        kernel, calls = self.fake_kernel(longdir.name, self.NAME)
        with self.mapped(kernel), self.seam() as listed:
            self.assertEqual(modops._root_down_alias(self.docs, self.NAME), longdir.name)
            self.assertEqual(modops.root_down_walk(self.docs / self.NAME / "sub", modops.root_down_admit_link)[:2], (None, True))
        self.assertIn(key(longdir), listed)  # the walk lists the long name, never the alias
        self.assertNotIn(key(self.docs / self.NAME), listed)
        self.assertEqual(calls.count("close"), 2)  # FindClose after every successful lookup

    def test_the_metadata_of_a_mapped_entry_is_the_listing_direntry_of_the_long_name(self):
        longdir = self.docs / "long name for h2b"
        (longdir / "sub").mkdir(parents=True)
        kernel, _ = self.fake_kernel(longdir.name, self.NAME)
        for label, spec in (("symlink", LINK), ("recall", RECALL)):
            with self.subTest(case=label), self.mapped(kernel), self.seam({key(longdir): self.meta(longdir, spec)}) as listed:
                reason, exists, _ = modops.root_down_walk(self.docs / self.NAME / "sub", modops.root_down_admit_link)
                self.assertEqual((reason, exists), ("REPARSE_POINT", True))
                self.assertNotIn(key(longdir), listed)  # refused: never listed

    def test_a_second_entry_a_foreign_alias_and_a_find_error_after_the_first_entry_are_unreadable(self):
        longdir = self.docs / "long name for h2b"
        longdir.mkdir()
        for label, kernel_args, error in (("second entry", (longdir.name, self.NAME, 1), 18), ("foreign alias", (longdir.name, "OTHER~1", 0), 18),
                                          ("find error", (longdir.name, self.NAME, 0), 5), ("empty long name", ("", self.NAME, 0), 18)):
            kernel, calls = self.fake_kernel(*kernel_args[:2], more=kernel_args[2])
            with self.subTest(case=label), self.mapped(kernel, error):
                with self.assertRaises(modops._RootDownStop):
                    modops._root_down_alias(self.docs, self.NAME)
                self.assertEqual(calls.count("close"), 1)  # FindClose on every path after a valid handle

    def test_a_clean_end_of_the_find_is_the_only_accepted_end(self):
        kernel, _ = self.fake_kernel("whatever", self.NAME)
        with self.mapped(kernel, 18):
            self.assertEqual(modops._root_down_alias(self.docs, self.NAME), "whatever")


class AliasTests(Fixture):
    """H2b repair 1: a component spelled as an 8.3 alias is mapped to its directory entry through the admitted parent; the walk goes on with the
    long name, so the alias neither reads as absent nor hides a link."""
    def setUp(self):
        super().setUp()
        self.longdir = self.docs / "long name for h2b"
        (self.longdir / "sub").mkdir(parents=True)
        self.alias = short_name(self.longdir)
        if self.alias is None:
            self.skipTest("this volume creates no 8.3 names")
        self.aliased = self.docs / self.alias

    def test_the_alias_of_an_existing_folder_gives_the_result_of_its_long_spelling(self):
        for formal in (False, True):
            for absent in (False, True):
                for tail in ((), ("sub",), ("later",)):
                    if tail == ("later",) and not absent:
                        continue
                    with self.subTest(formal=formal, absent=absent, tail=tail):
                        long_result = ap.checked_path(str(self.longdir.joinpath(*tail)), absent=absent, formal=formal)
                        self.assertEqual(ap.checked_path(str(self.aliased.joinpath(*tail)), absent=absent, formal=formal), long_result)
        self.assertEqual(modops.root_down_walk(self.aliased / "sub", modops.root_down_admit_link)[:2], (None, True))
        with self.assertRaises(ap.Stop):
            ap.checked_path(str(self.aliased / "later"))

    def test_tf_checked_still_refuses_an_alias_spelling_before_any_walk(self):
        with self.assertRaises(modops.ModopsError) as caught:
            modops.tf_checked(str(self.aliased), "synthetic")
        self.assertEqual(caught.exception.code, "TRIALFEEDBACK_PATH_UNSUPPORTED")
        self.assertEqual(modops.tf_checked(str(self.longdir), "synthetic")[0], self.longdir)

    def test_the_walk_lists_the_long_name_never_the_alias(self):
        with self.seam() as calls:
            modops.root_down_walk(self.aliased / "sub", modops.root_down_admit_link)
        self.assertIn(key(self.longdir), calls)
        self.assertNotIn(key(self.aliased), calls)

    def test_an_alias_looking_name_with_no_entry_is_absent(self):
        self.assertEqual(modops.root_down_walk(self.docs / "NOSUCH~1" / "sub", modops.root_down_admit_link), (None, False, None))
        with self.assertRaises(modops.ModopsError):  # absent to the walk; the existing member check then refuses a literal ~digit name, as before
            ap.checked_path(str(self.docs / "NOSUCH~1"), absent=True)
        with self.assertRaises(ap.Stop):
            ap.checked_path(str(self.docs / "NOSUCH~1"))

    def test_an_aliased_ancestor_in_a_link_or_cloud_state_is_refused_like_its_long_spelling(self):
        expect = {"symlink": (LINK, False, False), "junction": (JUNCTION, False, False), "recall": (RECALL, False, False), "offline": (OFFLINE, False, False),
                  "resident cloud": (RESIDENT, True, False)}  # (spec, formal admits, ordinary admits)
        for label, (spec, formal_ok, ordinary_ok) in expect.items():
            for formal, admitted in ((True, formal_ok), (False, ordinary_ok)):
                for absent in (False, True):
                    with self.subTest(case=label, formal=formal, absent=absent):
                        with self.seam({key(self.longdir): self.meta(self.longdir, spec)}, forbid=not admitted) as calls:
                            try:
                                ap.checked_path(str(self.aliased / "sub"), absent=absent, formal=formal)
                                result = True
                            except ap.Stop:
                                result = False
                        self.assertEqual(result, admitted)
                        if not admitted:
                            self.assert_refused_untouched(self.longdir, calls)
                            self.assertNotIn(key(self.aliased), calls)

    def test_an_aliased_real_junction_is_refused_before_it_is_followed(self):
        target = self.root / "junction target"
        (target / "sub").mkdir(parents=True)
        link = self.docs / "junction link for h2b"
        done = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], capture_output=True, text=True)
        if done.returncode != 0:
            self.skipTest("cannot create a junction here: " + (done.stdout + done.stderr)[:120])
        self.addCleanup(lambda: os.rmdir(link) if os.path.lexists(link) else None)
        alias = short_name(link)
        if alias is None:
            self.skipTest("this volume creates no 8.3 names")
        for formal in (False, True):
            for absent in (False, True):
                with self.subTest(formal=formal, absent=absent), self.seam():
                    with self.assertRaises(ap.Stop):
                        ap.checked_path(str(self.docs / alias / "sub"), absent=absent, formal=formal)

    def test_lookup_outcomes_other_than_one_exact_alias_are_not_absent(self):
        with self.assertRaises(modops._RootDownStop):  # an entry found by its long name is not an alias: never mapped
            modops._root_down_alias(self.docs, self.longdir.name)
        self.assertEqual(modops._root_down_alias(self.docs, self.alias), self.longdir.name)
        with self.assertRaises(FileNotFoundError):
            modops._root_down_alias(self.docs, "NOSUCH~1")

    def test_a_second_find_entry_is_unreadable(self):
        import ctypes
        real = ctypes.WinDLL

        class Kernel:
            def __init__(self):
                self.k = real("kernel32", use_last_error=True)

            def __getattr__(self, name):
                return getattr(self.k, name)
        calls = []
        kernel = real("kernel32", use_last_error=True)

        class Wrapper:
            FindFirstFileW = kernel.FindFirstFileW
            FindClose = kernel.FindClose

            @staticmethod
            def FindNextFileW(handle, data):
                calls.append(handle)
                return 1  # a second entry
        with mock.patch.object(ctypes, "WinDLL", return_value=Wrapper):
            with self.assertRaises(modops._RootDownStop) as caught:
                modops._root_down_alias(self.docs, self.alias)
        self.assertEqual((caught.exception.reason, len(calls)), ("UNREADABLE", 1))


class InspectTests(apt.ProtectionFixture):
    """DownloadsPreflight.inspect reaches the My Games folder through protected_path -> checked_path (root_check resolves nothing first)."""
    def setUp(self):
        super().setUp()
        self.docs = self.root / "documents"
        self.mygames = self.docs / "My Games"
        self.games = self.mygames / "Skyrim Special Edition"
        self.games.mkdir(parents=True)

    def forbidden(self, node, overrides, guard=True):
        docs = key(self.docs) if guard else "<no-guard>"  # no key starts with this: no call is forbidden
        calls, real_scandir, real_resolve, real_realpath = [], os.scandir, Path.resolve, os.path.realpath

        def scandir(path):
            calls.append(key(path))
            inner = real_scandir(path)

            class Listing:
                def __enter__(self):
                    inner.__enter__()
                    return self

                def __exit__(self, *exc):
                    return inner.__exit__(*exc)

                def __iter__(self):
                    for entry in inner:
                        child = key(os.path.join(key(path), entry.name))
                        yield Entry(entry.name, overrides[child]) if child in overrides else entry
            return Listing()

        def resolve(self_, *a, **k):
            if key(self_).startswith(docs):
                raise AssertionError("Path.resolve of " + str(self_))
            return real_resolve(self_, *a, **k)

        def realpath(path, *a, **k):
            if key(path).startswith(docs):
                raise AssertionError("realpath of " + str(path))
            return real_realpath(path, *a, **k)
        stack = contextlib.ExitStack()
        for patch in (mock.patch.object(os, "scandir", scandir), mock.patch.object(Path, "resolve", resolve),
                      mock.patch.object(os.path, "realpath", realpath)):
            stack.enter_context(patch)
        return stack, calls

    def test_a_link_or_cloud_my_games_is_refused_before_it_is_resolved_or_listed(self):
        for label, spec in (("symlink", LINK), ("junction", JUNCTION), ("recall", RECALL), ("resident cloud", RESIDENT)):
            for node in (self.mygames, self.games):
                with self.subTest(case=label, node=node.name):
                    stack, calls = self.forbidden(node, {key(node): fake(os.lstat(node), **spec)})
                    with stack, self.assertRaises(ap.Stop) as caught:
                        self.inspect_preflight()
                    self.assertEqual(caught.exception.code, "AUTOPILOT_PATH_UNSAFE")
                    self.assertNotIn(key(node), calls)
                    self.assertFalse([c for c in calls if c.startswith(key(node) + os.sep)], calls)

    def test_a_link_my_games_is_refused_before_membership_when_the_baseline_lies_outside_it(self):
        self.configure_baseline()  # roots: the formal-saves folder, outside My Games
        for label, spec in (("symlink", LINK), ("junction", JUNCTION), ("recall", RECALL)):
            with self.subTest(case=label):
                stack, calls = self.forbidden(self.mygames, {key(self.mygames): fake(os.lstat(self.mygames), **spec)})
                with stack, self.assertRaises(ap.Stop) as caught:
                    self.inspect_preflight()
                self.assertEqual(caught.exception.code, "AUTOPILOT_PATH_UNSAFE")
                self.assertNotIn(key(self.mygames), calls)
                self.assertFalse([c for c in calls if c.startswith(key(self.mygames) + os.sep)], calls)

    def test_without_baseline_roots_no_formal_walk_runs_and_a_bit_only_my_games_is_admitted_as_the_link_rule_does(self):
        base = self.inspect_preflight()  # no baseline configured: no roots
        self.assertEqual(base.formal.roots, [])
        stack, calls = self.forbidden(self.mygames, {key(self.mygames): fake(os.lstat(self.mygames), **BIT_ONLY)}, guard=False)
        with stack, mock.patch.object(ap, "checked_path", wraps=ap.checked_path) as checked:
            p = self.inspect_preflight()
        self.assertEqual(p.formal.roots, [])
        self.assertEqual(p.formal_protected, base.formal_protected)
        self.assertEqual([(label, str(path)) for label, path in p.protected], [(label, str(path)) for label, path in base.protected])
        formal_walks = [c for c in checked.call_args_list if c.kwargs.get("formal") and key(c.args[0]).startswith(key(self.docs))]
        self.assertEqual(formal_walks, [])

    def test_root_check_and_check_walk_my_games_before_they_resolve_anything(self):
        self.configure_baseline()
        p = self.inspect_preflight()
        p.root_check()
        p.check()
        for label, spec in (("symlink", LINK), ("junction", JUNCTION), ("recall", RECALL)):
            for call in (p.root_check, p.check):
                with self.subTest(case=label, call=call.__name__):
                    stack, calls = self.forbidden(self.mygames, {key(self.mygames): fake(os.lstat(self.mygames), **spec)})
                    with stack, self.assertRaises(ap.Stop) as caught:
                        call()
                    self.assertEqual(caught.exception.code, "AUTOPILOT_PATH_UNSAFE")
                    self.assertNotIn(key(self.mygames), calls)

    def test_protected_path_walks_a_baseline_root_chain_before_resolving_it(self):
        saves = self.games / "Saves"
        saves.mkdir()
        save = saves / "formal.ess"
        save.write_bytes(b"synthetic formal save: never a real save")
        self.configure_baseline({"roots": [str(saves)], "count": 1, "files": [
            {"path": str(save), "bytes": save.stat().st_size, "sha256": ap.digest(save.read_bytes()).upper()}]})
        p = self.inspect_preflight()
        self.assertIn(saves, p.formal_protected)
        for label, spec in (("symlink", LINK), ("recall", RECALL)):
            for protected in (saves, self.games):
                p.formal_protected.add(protected)
                with self.subTest(case=label, path=protected.name):
                    stack, calls = self.forbidden(self.mygames, {key(self.mygames): fake(os.lstat(self.mygames), **spec)})
                    with stack, self.assertRaises(ap.Stop) as caught:
                        p.protected_path(protected)
                    self.assertEqual(caught.exception.code, "AUTOPILOT_PATH_UNSAFE")
                    self.assertNotIn(key(self.mygames), calls)

    def test_a_resident_cloud_my_games_is_admitted_when_a_baseline_root_lies_in_it(self):
        saves = self.games / "Saves"
        saves.mkdir()
        save = saves / "formal.ess"
        save.write_bytes(b"synthetic formal save: never a real save")
        self.configure_baseline({"roots": [str(saves)], "count": 1, "files": [
            {"path": str(save), "bytes": save.stat().st_size, "sha256": ap.digest(save.read_bytes()).upper()}]})
        stack, calls = self.forbidden(self.mygames, {key(self.mygames): fake(os.lstat(self.mygames), **RESIDENT)}, guard=False)
        with stack:
            try:
                self.inspect_preflight()
            except ap.Stop as exc:  # the My Games chain is the formal chain: the exception must not be what stops this run
                self.assertNotEqual(exc.code, "AUTOPILOT_PATH_UNSAFE", exc.details)

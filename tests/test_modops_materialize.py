"""Tests of the shared managed-folder primitives that outlived the retired input materializer: the tree verifier, the ownership ledger
with its rollback, the exclusive writer, the append-only journal and the budgeted plain-file reader. They are used by the
Pandora tool provisioning and by the trial-localization publisher. Every test uses invented files in a temporary folder; no test
reads or writes a real MO2 instance, game, profile or save.
"""
import hashlib
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
from mo2fixture import modops  # noqa: E402
from test_modops_newaudit import AuditFixture, opened  # noqa: E402
from test_modops_newplan import tree  # noqa: E402


class MaterializeFilesystemTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def test_containment_recognizes_descendants_and_alias_spellings(self):
        root = self.root / "managed"
        self.assertTrue(modops.tm_contains(root, root / ".state" / "receipt.json"))
        self.assertFalse(modops.tm_contains(root, self.root / "outside" / "report.json"))

    def test_verifier_rejects_extras_hardlinks_and_budget_exhaustion(self):
        root = self.root / "tree"
        root.mkdir()
        f = root / "a.txt"
        f.write_bytes(b"a")
        digest = hashlib.sha256(b"a").hexdigest()
        with self.assertRaisesRegex(modops.ModopsError, "budget"):
            modops.tm_verify_tree(root, {"a.txt": [1, digest]}, [0])
        (root / "extra").write_bytes(b"x")
        with self.assertRaises(modops.ModopsError):
            modops.tm_verify_tree(root, {"a.txt": [1, digest]}, [10])
        (root / "extra").unlink()
        if hasattr(os, "link"):
            os.link(f, self.root / "hardlink")
            with self.assertRaises(modops.ModopsError):
                modops.tm_verify_tree(root, {"a.txt": [1, digest]}, [10])


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def junction(link, target):
    try:
        import _winapi
        _winapi.CreateJunction(str(target), str(link))  # a junction needs no privilege, unlike a symbolic link
    except (ImportError, AttributeError, OSError) as exc:
        raise unittest.SkipTest(f"junctions are unavailable: {exc}")


class TempCase(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()

    def decoy(self):
        """A folder standing in for an MO2 tree that nothing may ever be written through a junction into."""
        d = self.root / "decoy"
        (d / "meshes").mkdir(parents=True)
        (d / "sentinel.txt").write_bytes(b"sentinel")
        (d / "meshes" / "a.hkx").write_bytes(b"decoy behavior")
        return d


class MaterializeVerifierAdversarialTests(TempCase):
    def setUp(self):
        super().setUp()
        self.tree = self.root / "tree"
        (self.tree / "meshes").mkdir(parents=True)
        self.data = b"verified output bytes" * 30
        self.file = self.tree / "meshes" / "a.hkx"
        self.file.write_bytes(self.data)
        self.expected = {"meshes/a.hkx": [len(self.data), sha(self.data)]}

    def refused(self, code, expected=None, budget=None, **kw):
        with self.assertRaises(modops.ModopsError) as caught:
            modops.tm_verify_tree(self.tree, self.expected if expected is None else expected,
                                  [1 << 20] if budget is None else budget, **kw)
        self.assertEqual(caught.exception.code, code)

    def test_exact_budget_is_enough_and_is_fully_charged(self):
        budget = [len(self.data)]
        proof = modops.tm_verify_tree(self.tree, self.expected, budget)
        self.assertEqual((budget, proof["files"], proof["dirs"]), ([0], self.expected, ["meshes"]))

    def test_oversized_payload_is_refused_before_it_is_opened(self):
        self.file.write_bytes(self.data + b"x" * 5000)
        patch, log = opened([self.file])
        with patch:
            self.refused("MATERIALIZE_VERIFY_LIMIT")
        self.assertEqual(log["opens"], [])

    def test_insufficient_budget_is_refused_before_traversal_or_open(self):
        patch, log = opened([self.file])
        with patch:
            self.refused("MATERIALIZE_VERIFY_LIMIT", budget=[len(self.data) - 1])
        self.assertEqual(log["opens"], [])

    def test_a_payload_that_grows_while_hashed_is_never_read_past_its_size(self):
        def grow(path):
            with open(path, "ab") as fh:
                fh.write(b"g" * (1 << 20))
        patch, log = opened([self.file], on_read=grow)
        with patch:
            self.refused("MATERIALIZE_OUTPUT_UNPROVEN")
        self.assertLessEqual(log["read"], len(self.data))

    def test_an_entry_added_while_hashing_changes_the_entry_set_and_is_refused(self):
        def add(path):
            (self.tree / "late.txt").write_bytes(b"late")
        patch, _ = opened([self.file], on_read=add)
        with patch:
            self.refused("MATERIALIZE_OUTPUT_UNPROVEN")

    def test_excess_unknown_entries_are_refused_by_the_entry_bound_without_reading_them(self):
        for i in range(6):
            (self.tree / f"extra{i}.bin").write_bytes(b"x" * 10)
        patch, log = opened([self.tree / f"extra{i}.bin" for i in range(6)])
        with patch:
            self.refused("MATERIALIZE_VERIFY_LIMIT", max_entries=3)
        self.assertEqual(log["opens"], [])

    def test_enumeration_stops_at_the_entry_bound_instead_of_listing_a_whole_folder(self):
        for i in range(50):
            (self.tree / f"extra{i}.bin").write_bytes(b"x")
        real, seen = os.scandir, []

        class Counting:
            def __init__(self, path):
                self.scan = real(path)

            def __enter__(self):
                self.scan.__enter__()
                return self

            def __iter__(self):
                for entry in self.scan:
                    seen.append(entry.name)
                    yield entry

            def __exit__(self, *exc):
                return self.scan.__exit__(*exc)
        with mock.patch.object(os, "scandir", Counting):
            self.refused("MATERIALIZE_VERIFY_LIMIT", max_entries=3)
        self.assertLessEqual(len(seen), 4)

    def test_junctions_inside_and_at_the_root_are_never_followed(self):
        decoy = self.decoy()
        before = tree(decoy)
        junction(self.tree / "meshes2", decoy)
        patch, log = opened([decoy / "sentinel.txt", decoy / "meshes" / "a.hkx"])
        with patch:
            self.refused("MATERIALIZE_OUTPUT_UNPROVEN")
        self.assertEqual((log["opens"], tree(decoy)), ([], before))
        linked = self.root / "linked-root"
        junction(linked, self.tree)
        with self.assertRaises(modops.ModopsError) as caught:
            modops.tm_verify_tree(linked, self.expected, [1 << 20])
        self.assertEqual(caught.exception.code, "MATERIALIZE_OUTPUT_UNPROVEN")

    def test_malformed_expected_inventories_are_refused_before_any_traversal(self):
        good = sha(self.data)
        for name, expected in (("parent escape", {"../a.hkx": [1, good]}), ("absolute", {"C:/a.hkx": [1, good]}),
                               ("upper digest", {"a.hkx": [1, good.upper()]}), ("negative", {"a.hkx": [-1, good]}),
                               ("bool size", {"a.hkx": [True, good]}), ("short digest", {"a.hkx": [1, good[:10]]}),
                               ("case duplicates", {"a.hkx": [1, good], "A.HKX": [1, good]}),
                               ("long path", {"a/" * 130 + "b.hkx": [1, good]}), ("not a mapping", [["a", 1]])):
            with self.subTest(name):
                patch, log = opened([self.file])
                with patch:
                    self.refused("MATERIALIZE_VERIFY_LIMIT", expected=expected)
                self.assertEqual(log["opens"], [])

    def test_tampered_and_missing_payloads_are_refused(self):
        self.file.write_bytes(bytes([self.data[0] ^ 1]) + self.data[1:])
        self.refused("MATERIALIZE_OUTPUT_UNPROVEN")
        self.file.unlink()
        self.refused("MATERIALIZE_OUTPUT_UNPROVEN")


class MaterializeLedgerAdversarialTests(TempCase):
    def make(self):
        stage = self.root / "stage"
        ledger, pins = {}, []
        modops.tm_mkdir_owned(stage, pins, ledger)
        modops.tm_mkdir_owned(stage / "meshes", pins, ledger, pin=False)
        dest = stage / "meshes" / "a.hkx"
        # The file enters the ledger exactly as the retired bounded copier recorded its O_EXCL destination.
        dev, ino = modops.tm_write_new(dest, b"owned bytes", pins)
        ledger[str(dest)] = ("file", dev, ino)
        return stage, ledger, pins

    def test_rollback_removes_only_what_the_ledger_created(self):
        stage, ledger, pins = self.make()
        removed, kept = modops.tm_ledger_rollback(ledger, pins)
        self.assertEqual(kept, [])
        self.assertEqual(len(removed), 3)
        self.assertFalse(stage.exists())

    def test_a_foreign_entry_keeps_its_folder_and_everything_foreign(self):
        stage, ledger, pins = self.make()
        foreign = stage / "meshes" / "foreign.hkx"
        foreign.write_bytes(b"foreign")
        removed, kept = modops.tm_ledger_rollback(ledger, pins)
        self.assertEqual(foreign.read_bytes(), b"foreign")
        self.assertIn(str(stage / "meshes"), kept)
        self.assertIn(str(stage), kept)
        self.assertNotIn(str(foreign), removed)

    def test_a_hard_linked_owned_file_is_kept(self):
        stage, ledger, pins = self.make()
        alias = self.root / "alias.hkx"
        os.link(stage / "meshes" / "a.hkx", alias)
        removed, kept = modops.tm_ledger_rollback(ledger, pins)
        self.assertIn(str(stage / "meshes" / "a.hkx"), kept)
        self.assertEqual(alias.read_bytes(), b"owned bytes")

    def test_an_owned_parent_replaced_by_a_junction_is_never_followed(self):
        stage, ledger, pins = self.make()
        decoy = self.decoy()
        (decoy / "meshes" / "a.hkx").write_bytes(b"owned bytes")  # same name and bytes, different file object
        before = tree(decoy)
        (stage / "meshes").rename(self.root / "meshes.moved")
        junction(stage / "meshes", decoy / "meshes")
        removed, kept = modops.tm_ledger_rollback(ledger, pins)
        self.assertEqual(tree(decoy), before)
        self.assertEqual(removed, [])
        self.assertTrue((self.root / "meshes.moved" / "a.hkx").is_file())

    def test_a_replaced_pinned_stage_stops_the_whole_rollback(self):
        stage, ledger, pins = self.make()
        decoy = self.decoy()
        before = tree(decoy)
        stage.rename(self.root / "stage.moved")
        junction(stage, decoy)
        removed, kept = modops.tm_ledger_rollback(ledger, pins)
        self.assertEqual((removed, tree(decoy)), ([], before))
        self.assertEqual(len(kept), 3)
        self.assertTrue((self.root / "stage.moved" / "meshes" / "a.hkx").is_file())

    def test_managed_writes_never_replace(self):
        target = self.root / "receipt.json"
        target.write_bytes(b"committed")
        with self.assertRaises(modops.ModopsError) as caught:
            modops.tm_write_new(target, b"other", [])
        self.assertEqual(caught.exception.code, "MATERIALIZE_WRITE_FAILED")
        self.assertEqual(target.read_bytes(), b"committed")


class MaterializeJournalAppendTests(TempCase):
    ATTEMPT = "attempt-20200101T000000Z-deadbeef"

    def setUp(self):
        super().setUp()
        self.dir = self.root / self.ATTEMPT
        self.dir.mkdir()
        self.path = self.dir / "journal.jsonl"

    def ev(self, name, **kw):
        return {"event": name, "attempt": self.ATTEMPT, **kw}

    def test_appends_refuse_a_missing_hard_linked_or_oversized_journal_and_never_create_by_accident(self):
        event = self.ev("STAGE_CREATED")
        with self.assertRaises(modops.ModopsError) as caught:
            modops.tm_journal_append(self.path, event, [])
        self.assertEqual(caught.exception.code, "MATERIALIZE_JOURNAL_FAILED")
        self.assertFalse(self.path.exists())
        modops.tm_journal_append(self.path, self.ev("BEGIN"), [], create_new=True)
        modops.tm_journal_append(self.path, event, [])
        with self.assertRaises(modops.ModopsError):
            modops.tm_journal_append(self.path, self.ev("BEGIN"), [], create_new=True)  # never rewrites an existing journal
        alias = self.root / "alias.jsonl"
        os.link(self.path, alias)
        before = self.path.read_bytes()
        with self.assertRaises(modops.ModopsError):
            modops.tm_journal_append(self.path, self.ev("PUBLISH"), [])
        self.assertEqual(self.path.read_bytes(), before)
        alias.unlink()
        with mock.patch.object(modops, "TM_JOURNAL_LIMIT", len(before) + 5), self.assertRaises(modops.ModopsError):
            modops.tm_journal_append(self.path, self.ev("PUBLISH"), [])
        self.assertEqual(self.path.read_bytes(), before)


class MaterializeSharedPrimitiveTests(AuditFixture):
    def test_managed_state_readers_charge_the_shared_budget_and_keep_their_own_caps(self):
        path = self.dir / "managed.bin"
        path.write_bytes(b"x" * 10_000)
        shared = [1 << 20]
        data, _ = modops.tm_plain_file(path, 64 * 1024, "materializer journal", shared)
        self.assertEqual((len(data), shared[0]), (10_000, (1 << 20) - 10_000))
        short = [9_999]
        with self.assertRaises(modops.ModopsError) as caught:
            modops.tm_plain_file(path, 64 * 1024, "materializer journal", short)
        self.assertEqual((caught.exception.code, short[0]), ("AUDIT_LIMIT", 9_999))  # refused before reading, not charged
        roomy = [1 << 30]
        with self.assertRaises(modops.ModopsError) as caught:
            modops.tm_plain_file(path, 9_999, "materializer journal", roomy)
        self.assertEqual((caught.exception.code, roomy[0]), ("MATERIALIZE_STATE_UNKNOWN", 1 << 30))  # the per-file cap still applies

    def test_the_final_entry_set_recheck_stops_at_the_first_unexpected_entry(self):
        tree_root = self.root_dir = Path(tempfile.mkdtemp(dir=self.dir))
        (tree_root / "meshes").mkdir()
        data = b"verified output bytes" * 30
        victim = tree_root / "meshes" / "a.hkx"
        victim.write_bytes(data)
        expected = {"meshes/a.hkx": [len(data), sha(data)]}

        def flood(_):
            for i in range(400):
                (tree_root / f"foreign{i}.bin").write_bytes(b"x")
        real, seen = os.scandir, []

        class Counting:
            def __init__(self, path):
                self.scan = real(path)

            def __enter__(self):
                self.scan.__enter__()
                return self

            def __iter__(self):
                for entry in self.scan:
                    seen.append(entry.name)
                    yield entry

            def __exit__(self, *exc):
                return self.scan.__exit__(*exc)
        patch, _ = opened([victim], on_read=flood)
        with patch, mock.patch.object(os, "scandir", Counting):
            with self.assertRaises(modops.ModopsError) as caught:
                modops.tm_verify_tree(tree_root, expected, [1 << 20], max_entries=4)
        self.assertEqual(caught.exception.code, "MATERIALIZE_OUTPUT_UNPROVEN")
        self.assertLessEqual(len(seen), 6)  # two entries enumerated first, at most two more before the refusal


if __name__ == "__main__":
    unittest.main()

"""tests/private_only.py: a test that needs a file the public export does not ship fails when that file is missing in the private repository
and skips only in the public export. Synthetic folders only."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import private_only


class PrivateOnlyTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        patch = mock.patch.object(private_only, "ROOT", self.root)
        patch.start()
        self.addCleanup(patch.stop)

    def touch(self, name):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x")

    def test_the_markers_are_the_two_files_no_export_ships(self):
        self.assertEqual(private_only.PRIVATE_MARKERS, ("AGENTS.md", "scripts/export_public.py"))

    def test_a_present_file_passes_in_every_setting(self):
        self.touch("docs/x.md")
        self.assertIsNone(private_only.require("docs/x.md"))
        self.touch("AGENTS.md")
        self.assertIsNone(private_only.require("docs/x.md"))

    def test_a_missing_file_fails_in_the_private_repository_whichever_marker_shows_it(self):
        for marker in private_only.PRIVATE_MARKERS:
            with self.subTest(marker=marker):
                self.touch(marker)
                self.assertTrue(private_only.private_repository())
                with self.assertRaises(AssertionError) as caught:
                    private_only.require("docs/AUTONOMY-AMENDMENT.md")
                self.assertIn("docs/AUTONOMY-AMENDMENT.md", str(caught.exception))
                self.assertIn("private repository", str(caught.exception))
                (self.root / marker).unlink()

    def test_one_missing_file_among_present_ones_fails_and_names_only_the_missing_one(self):
        self.touch("AGENTS.md")
        self.touch("docs/a.md")
        with self.assertRaises(AssertionError) as caught:
            private_only.require("docs/a.md", "docs/b.md")
        self.assertIn("docs/b.md", str(caught.exception))
        self.assertNotIn("docs/a.md", str(caught.exception))
        self.assertEqual(private_only.missing("docs/a.md", "docs/b.md"), ["docs/b.md"])

    def test_a_missing_file_skips_in_the_public_export_and_says_why(self):
        self.assertFalse(private_only.private_repository())
        with self.assertRaises(unittest.SkipTest) as caught:
            private_only.require("docs/AUTONOMY-AMENDMENT.md")
        self.assertEqual(str(caught.exception), private_only.reason("docs/AUTONOMY-AMENDMENT.md"))
        self.assertTrue(str(caught.exception).startswith("private repository only: "))

    def test_the_failure_is_never_a_skip(self):
        self.touch("scripts/export_public.py")
        try:
            private_only.require("docs/x.md")
        except unittest.SkipTest:
            self.fail("a missing private file skipped in the private repository")
        except AssertionError:
            pass
        else:
            self.fail("a missing private file passed")


if __name__ == "__main__":
    unittest.main()

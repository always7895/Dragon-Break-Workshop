"""T18: the Nexus click page opens once on the owner desktop wherever clicks are needed."""
import os
import unittest
from pathlib import Path
from unittest import mock

from fixture import FakeMO2, ROOT, modops


class ClickPageOpens(FakeMO2, unittest.TestCase):
    def row(self):
        return self.entry("Open Page", kind="nexus", modid=9101, fileid=9102,
                          archive="open-page.zip", plugins=["OpenPage.esp"])

    def run_wait(self, **kwargs):
        opened = []
        clock = [0.0]

        def advance(seconds):
            clock[0] += seconds
        with mock.patch.dict(os.environ, {"DBW_NO_OPEN_PAGES": "0"}), \
             mock.patch.object(modops.os, "startfile", opened.append, create=True), \
             mock.patch.object(modops.time, "monotonic", side_effect=lambda: clock[0]), \
             mock.patch.object(modops.time, "sleep", side_effect=advance), \
             mock.patch.object(modops, "nexus_hash_batch",
                               side_effect=AssertionError("no query")):
            try:
                modops.resolve_nexus(self.ctx, [self.row()], **kwargs)
            except modops.ModopsError:
                pass
        return opened

    def test_service_deadline_wait_opens_page_once(self):
        opened = self.run_wait(wait_seconds=12)
        self.assertEqual([str(self.ctx.downloads / "modops-nexus-click.html")], opened)

    def test_acquire_only_inventory_wait_opens_page_once(self):
        self.assertEqual(1, len(self.run_wait(wait_seconds=7, inventory_only=True)))

    def test_opt_out_env_never_opens(self):
        opened = []
        with mock.patch.dict(os.environ, {"DBW_NO_OPEN_PAGES": "1"}), \
             mock.patch.object(modops.os, "startfile", opened.append, create=True):
            self.assertFalse(modops.open_click_page(Path("x.html")))
        self.assertEqual([], opened)


class SingleEntryDocs(unittest.TestCase):
    def test_readme_names_exe_service_and_no_console_path(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("DragonBreak.exe --service", readme)
        self.assertNotIn("--console", readme)

    def test_service_default_queue_is_the_legacy_runner_directory(self):
        service = (ROOT / "tools" / "launcher" / "Service.cs").read_text(encoding="utf-8")
        for name in ('"request"', '"stop"', '"service.lock"', '"runner.log"'):
            self.assertIn(name, service)
        self.assertIn('Queue = @"D:\\t\\runner"', service)


if __name__ == "__main__":
    unittest.main()

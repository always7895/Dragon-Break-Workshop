"""T18: the Nexus click page opens once on the owner desktop wherever clicks are needed."""
import os
import unittest
from pathlib import Path
from unittest import mock

from fixture import FakeMO2, ROOT, modops

class ClickPageOpens(FakeMO2, unittest.TestCase):
    def run_wait(self, **kwargs):
        opened, clock = [], [0.0]
        row = self.entry("Open Page", kind="nexus", modid=9101, fileid=9102, archive="open-page.zip", plugins=["OpenPage.esp"])
        with mock.patch.dict(os.environ, {"DBW_NO_OPEN_PAGES": "0"}), \
             mock.patch.object(modops.os, "startfile", opened.append, create=True), \
             mock.patch.object(modops.time, "monotonic", side_effect=lambda: clock[0]), \
             mock.patch.object(modops.time, "sleep", side_effect=lambda s: clock.__setitem__(0, clock[0] + s)), \
             mock.patch.object(modops, "nexus_hash_batch", side_effect=AssertionError("no query")):
            try:
                modops.resolve_nexus(self.ctx, [row], **kwargs)
            except modops.ModopsError:
                pass
        return opened

    def test_click_page_open_and_opt_out(self):
        self.assertEqual([str(self.ctx.downloads / "modops-nexus-click.html")], self.run_wait(wait_seconds=12))
        self.assertEqual(1, len(self.run_wait(wait_seconds=7, inventory_only=True)))
        opened = []
        with mock.patch.dict(os.environ, {"DBW_NO_OPEN_PAGES": "1"}), mock.patch.object(modops.os, "startfile", opened.append, create=True):
            self.assertFalse(modops.open_click_page(Path("x.html")))
        self.assertEqual([], opened)

class SingleEntryDocs(unittest.TestCase):
    def test_docs_and_service_contract(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("DragonBreak.exe --service", readme)
        self.assertNotIn("--console", readme)
        service = (ROOT / "tools" / "launcher" / "Service.cs").read_text(encoding="utf-8")
        for name in ('"request"', '"stop"', '"service.lock"', '"runner.log"'):
            self.assertIn(name, service)

if __name__ == "__main__":
    unittest.main()

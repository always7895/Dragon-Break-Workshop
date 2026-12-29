import os
import unittest
from pathlib import Path
from unittest import mock

from fixture import FakeMO2, ROOT, modops, po, rtxt, ae

class ClickPageOpens(FakeMO2, unittest.TestCase):
    def run_wait(self, **kwargs):
        opened = []
        clock = [0.0]
        row = self.entry("Open Page", kind="nexus", modid=9101, fileid=9102, archive="open-page.zip", plugins=["OpenPage.esp"])
        with mock.patch.dict(os.environ, {"DBW_NO_OPEN_PAGES": "0"}), \
             mock.patch.object(modops.os, "startfile", opened.append, create=True), \
             po(modops.time, "monotonic", se=lambda: clock[0]), \
             po(modops.time, "sleep", se=lambda s: clock.__setitem__(0, clock[0] + s)), \
             po(modops, "nexus_hash_batch", se=AssertionError("no query")):
            try:
                modops.resolve_nexus(self.ctx, [row], **kwargs)
            except modops.ModopsError:
                pass
        return opened

    def test_click_page_open_and_opt_out(self):
        ae(([str(self.ctx.downloads / 'modops-nexus-click.html')], 1),
            (self.run_wait(wait_seconds=12), len(self.run_wait(wait_seconds=7, inventory_only=True))))
        opened = []
        with mock.patch.dict(os.environ, {"DBW_NO_OPEN_PAGES": "1"}), mock.patch.object(modops.os, "startfile", opened.append, create=True):
            self.assertFalse(modops.open_click_page(Path("x.html")))
        ae([], opened)

class SingleEntryDocs(unittest.TestCase):
    def test_docs_and_service_contract(self):
        readme = rtxt(ROOT / "README.md")
        self.assertTrue(("DragonBreak.exe --service") in (readme) and ("--console") not in (readme))
        service = rtxt(ROOT / 'tools/launcher/Service.cs')
        for name in ('"request"', '"stop"', '"service.lock"', '"runner.log"'):
            self.assertIn(name, service)

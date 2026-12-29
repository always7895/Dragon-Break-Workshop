import unittest
from unittest import mock

from fixture import FakeMO2, modops, po, put, rtxt, md, ae
import modops_autogen, modops_build_pipeline as build, modops_sort

class BodySlideBeforePGPatcher(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        md(self.ctx.profile_dir)
        put(self.pf("modlist.txt"), "+A\n+BodySlide Output\n")
        self.exe = self.base / "PGPatcher.exe"
        put(self.exe, b"pg")
        self.entries = [self.entry("PGPatcher Output", kind="generated"), self.entry("PGPatcher 2.4.0", kind="github", tag="2.4.0")]
        modops.write_json(self.ctx.catalogue, {"schema": "modops.modlist-catalog.v1", "entries": [],
                          "build_pipeline": {"bodyslide": {"enabled": True, "output_mod": "BodySlide Output"}, "himbo": {"enabled": True}}})
        self.out, self.pg = self.mp('BodySlide Output'), self.mp('PGPatcher Output')
        self.built, self.version, self.himbo_version, self.log = "", "v1", "h1", []

    def fake_body(self, ctx, config, **kwargs):
        self.log.append("bodyslide")
        md(self.out / "meshes")
        modops.write_json(self.out / ".modops-bodyslide.json", {"input_fingerprint": self.version})
        if self.built != self.version: put(self.out / "meshes/body.nif", self.version)
        self.built = self.version
        return {"status": "CURRENT", "mesh_count": 1}

    def fake_himbo(self, ctx, body, himbo, run_bodyslide=None, runner=None):
        self.log.append("himbo")
        md(self.out)
        modops.write_json(self.out / ".modops-bodyslide-additions-himbo.json", {"input_fingerprint": self.himbo_version})
        return {"status": "CURRENT"}

    def fake_pg(self, ctx, exe, args, label, done_file=None):
        self.log.append("pgpatcher")
        md(self.pg)
        put(self.pg / "body.nif", "pg:" + rtxt(self.out / "meshes/body.nif"))
        put(done_file, b"TES4")

    def run_generate(self):
        self.log.clear()
        with po(modops, "find_pgpatcher", self.exe), \
             po(modops, "run_mo2_generator", se=self.fake_pg), \
             po(modops, "write_profile"), \
             po(build, "run_bodyslide", se=self.fake_body), \
             po(modops_autogen, "run_himbo", se=self.fake_himbo):
            return modops.generate(self.ctx, self.entries)

    def test_order_rerun_and_priority(self):
        self.run_generate()
        ae((["bodyslide", "himbo", "pgpatcher"], "pg:v1"), (self.log, rtxt(self.pg / "body.nif")))
        self.run_generate()
        self.assertNotIn("pgpatcher", self.log)
        put(self.pf("modlist.txt"), "+PGPatcher Output\n+BodySlide Output\n")
        self.version = "v2"
        self.run_generate()
        ae((["bodyslide", "himbo", "pgpatcher"], "pg:v2"), (self.log, rtxt(self.pg / "body.nif")))
        self.himbo_version = "h2"
        self.run_generate()
        self.assertNotIn("pgpatcher", self.log)  # rebuilt sliders gave the same meshes: only the receipt follows
        ae("h2", modops.load_json(self.pg / ".modops-generate.json")["body_inputs"][".modops-bodyslide-additions-himbo.json"])
        order = modops_sort.pgpatcher_priority(["BodySlide Output", "PGPatcher Output", "Mod"])
        self.assertLess(order.index("PGPatcher Output"), order.index("BodySlide Output"))

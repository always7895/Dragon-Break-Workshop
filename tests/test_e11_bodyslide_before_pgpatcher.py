import unittest
from unittest import mock

from fixture import FakeMO2, modops
import modops_autogen, modops_build_pipeline as build, modops_sort

class BodySlideBeforePGPatcher(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir(exist_ok=True)
        (self.ctx.profile_dir / "modlist.txt").write_text("+A\n+BodySlide Output\n", encoding="utf-8")
        self.exe = self.base / "PGPatcher.exe"
        self.exe.write_bytes(b"pg")
        self.entries = [self.entry("PGPatcher Output", kind="generated"), self.entry("PGPatcher 2.4.0", kind="github", tag="2.4.0")]
        modops.write_json(self.ctx.catalogue, {"schema": "modops.modlist-catalog.v1", "entries": [],
                          "build_pipeline": {"bodyslide": {"enabled": True, "output_mod": "BodySlide Output"}, "himbo": {"enabled": True}}})
        self.out, self.pg = self.mo2 / "mods" / "BodySlide Output", self.mo2 / "mods" / "PGPatcher Output"
        self.built, self.version, self.himbo_version, self.log = "", "v1", "h1", []

    def fake_body(self, ctx, config, **kwargs):
        self.log.append("bodyslide")
        (self.out / "meshes").mkdir(parents=True, exist_ok=True)
        modops.write_json(self.out / ".modops-bodyslide.json", {"input_fingerprint": self.version})
        if self.built != self.version: (self.out / "meshes/body.nif").write_text(self.version, encoding="utf-8")
        self.built = self.version
        return {"status": "CURRENT", "mesh_count": 1}

    def fake_himbo(self, ctx, body, himbo, run_bodyslide=None, runner=None):
        self.log.append("himbo")
        self.out.mkdir(parents=True, exist_ok=True)
        modops.write_json(self.out / ".modops-bodyslide-additions-himbo.json", {"input_fingerprint": self.himbo_version})
        return {"status": "CURRENT"}

    def fake_pg(self, ctx, exe, args, label, done_file=None):
        self.log.append("pgpatcher")
        self.pg.mkdir(parents=True, exist_ok=True)
        (self.pg / "body.nif").write_text("pg:" + (self.out / "meshes/body.nif").read_text(encoding="utf-8"), encoding="utf-8")
        done_file.write_bytes(b"TES4")

    def run_generate(self):
        self.log.clear()
        with mock.patch.object(modops, "find_pgpatcher", return_value=self.exe), \
             mock.patch.object(modops, "run_mo2_generator", side_effect=self.fake_pg), \
             mock.patch.object(modops, "write_profile"), \
             mock.patch.object(build, "run_bodyslide", side_effect=self.fake_body), \
             mock.patch.object(modops_autogen, "run_himbo", side_effect=self.fake_himbo):
            return modops.generate(self.ctx, self.entries)

    def test_order_rerun_and_priority(self):
        self.run_generate()
        self.assertEqual((["bodyslide", "himbo", "pgpatcher"], "pg:v1"), (self.log, (self.pg / "body.nif").read_text(encoding="utf-8")))
        self.run_generate()
        self.assertNotIn("pgpatcher", self.log)
        (self.ctx.profile_dir / "modlist.txt").write_text("+PGPatcher Output\n+BodySlide Output\n", encoding="utf-8")
        self.version = "v2"
        self.run_generate()
        self.assertEqual((["bodyslide", "himbo", "pgpatcher"], "pg:v2"), (self.log, (self.pg / "body.nif").read_text(encoding="utf-8")))
        self.himbo_version = "h2"
        self.run_generate()
        self.assertNotIn("pgpatcher", self.log)  # rebuilt sliders gave the same meshes: only the receipt follows
        self.assertEqual("h2", modops.load_json(self.pg / ".modops-generate.json")["body_inputs"][".modops-bodyslide-additions-himbo.json"])
        order = modops_sort.pgpatcher_priority(["BodySlide Output", "PGPatcher Output", "Mod"])
        self.assertLess(order.index("PGPatcher Output"), order.index("BodySlide Output"))

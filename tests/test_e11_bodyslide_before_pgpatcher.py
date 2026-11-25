import unittest
from unittest import mock

from fixture import FakeMO2, modops
import modops_autogen
import modops_build_pipeline as build


class BodySlideBeforePGPatcher(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir(exist_ok=True)
        (self.ctx.profile_dir / "modlist.txt").write_text("+A\n+BodySlide Output\n", encoding="utf-8")
        self.exe = self.base / "PGPatcher.exe"
        self.exe.write_bytes(b"pg")
        self.entries = [self.entry("PGPatcher Output", kind="generated"),
                        self.entry("PGPatcher 2.4.0", kind="github", tag="2.4.0")]
        body = {"enabled": True, "output_mod": "BodySlide Output"}
        modops.write_json(self.ctx.catalogue, {
            "schema": "modops.modlist-catalog.v1", "entries": [],
            "build_pipeline": {"bodyslide": body, "himbo": {"enabled": True}}})
        self.out = self.mo2 / "mods" / "BodySlide Output"
        self.pg = self.mo2 / "mods" / "PGPatcher Output"
        self.version = "v1"
        self.himbo_version = "h1"
        self.log = []
        self.published = {}

    def fake_body(self, ctx, config, **kwargs):
        self.log.append("bodyslide")
        self.out.mkdir(parents=True, exist_ok=True)
        modops.write_json(self.out / ".modops-bodyslide.json", {"input_fingerprint": self.version})
        (self.out / "body.nif").write_text(self.version, encoding="utf-8")
        return {"status": "CURRENT", "mesh_count": 1}

    def fake_himbo(self, ctx, body, himbo, run_bodyslide=None, runner=None):
        self.log.append("himbo")
        self.out.mkdir(parents=True, exist_ok=True)
        modops.write_json(self.out / ".modops-bodyslide-additions-himbo.json",
                          {"input_fingerprint": self.himbo_version})
        return {"status": "CURRENT"}

    def fake_pg(self, ctx, exe, args, label, done_file=None):
        self.log.append("pgpatcher")
        self.pg.mkdir(parents=True, exist_ok=True)
        (self.pg / "body.nif").write_text("pg:" + (self.out / "body.nif").read_text(encoding="utf-8"),
                                          encoding="utf-8")
        done_file.write_bytes(b"TES4")

    def run_generate(self):
        with mock.patch.object(modops, "find_pgpatcher", return_value=self.exe), \
             mock.patch.object(modops, "run_mo2_generator", side_effect=self.fake_pg), \
             mock.patch.object(modops, "write_profile"), \
             mock.patch.object(build, "run_bodyslide", side_effect=self.fake_body), \
             mock.patch.object(modops_autogen, "run_himbo", side_effect=self.fake_himbo):
            return modops.generate(self.ctx, self.entries)

    def test_order_and_rerun_rules(self):
        self.run_generate()
        self.assertEqual(["bodyslide", "himbo", "pgpatcher"], self.log)
        self.assertEqual("pg:v1", (self.pg / "body.nif").read_text(encoding="utf-8"))
        # nothing changed: no rerun
        self.log.clear()
        self.run_generate()
        self.assertNotIn("pgpatcher", self.log)
        # new BodySlide build: PGPatcher reruns from the new output
        self.version = "v2"
        self.log.clear()
        self.run_generate()
        self.assertEqual(["bodyslide", "himbo", "pgpatcher"], self.log)
        self.assertEqual("pg:v2", (self.pg / "body.nif").read_text(encoding="utf-8"))
        # HIMBO change alone also forces it
        self.himbo_version = "h2"
        self.log.clear()
        self.run_generate()
        self.assertIn("pgpatcher", self.log)
        self.log.clear()
        self.run_generate()
        self.assertNotIn("pgpatcher", self.log)

    def test_pgpatcher_stays_above_bodyslide(self):
        import modops_sort
        order = modops_sort.pgpatcher_priority(["BodySlide Output", "PGPatcher Output", "Mod"])
        self.assertLess(order.index("PGPatcher Output"), order.index("BodySlide Output"))


if __name__ == "__main__":
    unittest.main()

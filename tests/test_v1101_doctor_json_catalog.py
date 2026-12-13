"""v1.10.1: doctor --json keeps stdout pure JSON; local-settings.json may name the catalogue."""
import argparse
import contextlib
import io
import json
import os
import unittest
from pathlib import Path
from unittest import mock

from fixture import FakeMO2, ROOT, modops
import modops_audit

DEFAULT = ROOT / "config" / "modlist-catalog.json"


class DoctorJsonCatalogTests(FakeMO2, unittest.TestCase):
    def test_doctor_json_stdout_survives_pending_archive_diagnostic(self):
        def doctor(_ctx):
            print("[install] Nexus Pin: rule change pending archive")
            return {"schema": "modops.doctor.v1"}
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(modops_audit, "run_doctor", side_effect=doctor), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = modops.main(["doctor", "--json", "--mo2", str(self.mo2), "--profile", self.ctx.profile])
        self.assertEqual((0, "modops.doctor.v1"), (rc, json.loads(out.getvalue())["schema"]))
        self.assertIn("rule change pending archive", err.getvalue())

    def resolve(self, settings, catalog=None):
        (path := self.base / "settings.json").write_text(json.dumps(settings), encoding="utf-8")
        with mock.patch.dict(os.environ, {"MODOPS_LOCAL_SETTINGS": str(path)}):
            return modops.Context(argparse.Namespace(**{**vars(self.args), "catalog": catalog})).catalogue

    def test_catalog_precedence(self):
        custom = str(self.base / "cat-4000.json")
        self.assertEqual(Path(custom), self.resolve({"catalog": custom}))
        self.assertEqual(DEFAULT, self.resolve({}))
        self.assertEqual(DEFAULT, self.resolve({"catalog": "  "}))
        self.assertEqual(DEFAULT, self.resolve({"catalog": 4000}))
        self.assertEqual(Path("cli.json"), self.resolve({"catalog": custom}, "cli.json"))

    def test_cli_default_reads_settings_catalog(self):
        custom = str(self.base / "cat-4000.json")
        (path := self.base / "settings.json").write_text(json.dumps({"catalog": custom}), encoding="utf-8")
        with mock.patch.dict(os.environ, {"MODOPS_LOCAL_SETTINGS": str(path)}), mock.patch.object(modops, "run_health_command", return_value=0) as run:
            modops.main(["doctor", "--mo2", str(self.mo2), "--profile", self.ctx.profile])
            modops.main(["doctor", "--catalog", "cli.json", "--mo2", str(self.mo2), "--profile", self.ctx.profile])
        self.assertEqual([custom, "cli.json"], [c.args[0].catalog for c in run.call_args_list])

    def test_settings_catalog_strips_anchors_and_guards(self):
        custom = str(self.base / "cat-4000.json")
        self.assertEqual(str(ROOT / "config" / "custom.json"), modops.settings_catalog({"catalog": " config/custom.json "}))
        self.assertEqual(custom, modops.settings_catalog({"catalog": f"  {custom}\n"}))
        for bad in (None, [], 123, "x", {"catalog": None}):
            self.assertEqual(str(DEFAULT), modops.settings_catalog(bad))

    def test_corrupt_settings_do_not_break_parser(self):
        (path := self.base / "settings.json").write_text("{corrupt", encoding="utf-8")
        with mock.patch.dict(os.environ, {"MODOPS_LOCAL_SETTINGS": str(path)}):
            with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(SystemExit) as cm:
                modops.main(["--help"])
            self.assertEqual(0, cm.exception.code)
            with mock.patch.object(modops, "run_health_command", return_value=0) as run:
                modops.main(["doctor", "--catalog", "cli.json", "--mo2", str(self.mo2), "--profile", self.ctx.profile])
                modops.main(["doctor", "--mo2", str(self.mo2), "--profile", self.ctx.profile])
        self.assertEqual(["cli.json", str(DEFAULT)], [c.args[0].catalog for c in run.call_args_list])


if __name__ == "__main__":
    unittest.main()

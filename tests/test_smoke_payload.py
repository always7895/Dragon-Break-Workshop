import contextlib
import io
import unittest
import zipfile
from unittest import mock

from fixture import FakeMO2, modops
import modops_compat


class PayloadRepairSmoke(FakeMO2, unittest.TestCase):
    def row(self, **kwargs):
        return self.entry("Repair", kind="nexus", modid=117052, fileid=808124,
                          plugins=["Main.esp"],
                          required_files=["SKSE/Plugins/Engine.dll", "Scripts/Start.pex"],
                          **kwargs)

    def archive(self, *paths):
        archive = self.ctx.downloads / "Browser archive without meta.zip"
        with zipfile.ZipFile(archive, "w") as z:
            for path in paths:
                z.writestr(path, b"payload")
        return archive

    def test_own_payload_case_insensitive_and_reports_local_incomplete(self):
        row = self.row()
        folder = self.mo2 / "mods" / row["name"]
        (folder / "SkSe" / "plugins").mkdir(parents=True)
        (folder / "SkSe" / "plugins" / "ENGINE.DLL").write_bytes(b"dll")
        overlay = self.mo2 / "mods" / "Overlay"
        overlay.mkdir()
        (overlay / "Main.esp").write_bytes(b"esp")
        local = self.entry("Local", plugins=["Local.esp"])
        (self.mo2 / "mods" / "Local").mkdir()
        rows = modops.payload_report(self.ctx, [row, local])
        self.assertEqual(["Main.esp", "Scripts/Start.pex"], rows[0]["missing_paths"])
        self.assertEqual(["Local.esp"], rows[1]["missing_paths"])
        self.assertTrue(modops.requires_install(self.ctx, row))
        report = modops_compat.compat(self.ctx, entries=[row, local], write_reports=False, payload=rows)
        self.assertEqual(rows, report["payload"])
        with contextlib.redirect_stdout(io.StringIO()) as out:
            modops.print_incomplete_payload(rows)
        self.assertEqual(2, out.getvalue().count("INCOMPLETE"))

    def test_missing_then_verified_archive_repairs_under_snapshot(self):
        row = self.row()
        folder = self.mo2 / "mods" / row["name"]
        folder.mkdir()
        (folder / "old.txt").write_text("old", encoding="utf-8")
        with mock.patch.object(modops, "nexus_hash_batch", return_value={}):
            with self.assertRaises(modops.ModopsError):
                modops.acquire(self.ctx, [row], wait_seconds=0)
        page = (self.ctx.downloads / "modops-nexus-click.html").read_text(encoding="utf-8")
        self.assertIn("mods/117052?tab=files&amp;file_id=808124", page)
        archive = self.archive("main.ESP", "skse/plugins/engine.DLL", "scripts/start.PEX")
        digest = modops.md5(archive)
        with mock.patch.object(modops, "nexus_hash_batch", return_value={digest: [{"modId": 117052, "fileId": 808124}]}):
            incoming = modops.acquire(self.ctx, [row], wait_seconds=0)
        self.assertEqual(archive, incoming[row["name"]])
        snap = modops.snapshot(self.ctx, mods=[row["name"]], include_profile=False)
        modops.install_one(self.ctx, row, incoming[row["name"]], replace=True)
        self.assertFalse(modops.requires_install(self.ctx, row))
        self.assertEqual([], modops.missing_payload(folder, row))
        self.assertFalse((folder / "old.txt").exists())
        modops.restore(snap)
        self.assertEqual("old", (folder / "old.txt").read_text(encoding="utf-8"))

    def test_reinstall_token_once_and_failed_payload_is_unverified(self):
        row = self.row(reinstall="repair-1")
        archive = self.archive("Main.esp", "SKSE/Plugins/Engine.dll", "Scripts/Start.pex")
        self.ctx.verified_nexus_md5 = {row["name"]: modops.md5(archive)}
        modops.install_one(self.ctx, row, archive)
        self.assertFalse(modops.requires_install(self.ctx, row))
        row["reinstall"] = "repair-2"
        self.assertTrue(modops.requires_install(self.ctx, row))
        modops.install_one(self.ctx, row, archive, replace=True)
        self.assertEqual("repair-2", modops.installed_meta(self.ctx, row)["reinstall"])
        self.assertFalse(modops.requires_install(self.ctx, row))
        (self.mo2 / "mods" / row["name"] / "Scripts" / "Start.pex").unlink()
        report = modops.payload_report(self.ctx, [row], [row["name"]])
        self.assertEqual("UNVERIFIED", report[0]["status"])
        self.assertEqual("PAYLOAD_INCOMPLETE_AFTER_REINSTALL", report[0]["reason"])
        self.assertEqual(["Scripts/Start.pex"], report[0]["missing_paths"])

    def test_declared_root_plugin_survives_archive_with_data_folder(self):
        row = self.entry("Split layout", kind="https", plugins=["FNIS.esp"])
        archive = self.archive("Data/Nemesis_Engine/mod/example.txt", "FNIS.esp", "Optional.esp")
        modops.install_one(self.ctx, row, archive)
        folder = self.mo2 / "mods" / row["name"]
        self.assertTrue((folder / "Nemesis_Engine" / "mod" / "example.txt").is_file())
        self.assertTrue((folder / "FNIS.esp").is_file())
        self.assertFalse((folder / "Optional.esp").exists())
        self.assertEqual([], modops.missing_payload(folder, row))


if __name__ == "__main__":
    unittest.main()

import contextlib
import io
import unittest
import zipfile
from unittest import mock

from fixture import FakeMO2, modops, po, put, rtxt, md, ae, at
import modops_vfs_engine as vfs_cm

class PayloadRepairSmoke(FakeMO2, unittest.TestCase):
    def row(self, **kwargs):
        return self.entry("Repair", kind="nexus", modid=117052, fileid=808124,
                          plugins=["Main.esp"], required_files=["SKSE/Plugins/Engine.dll", "Scripts/Start.pex"], **kwargs)

    def archive(self, *paths):
        archive = self.ctx.downloads / "Browser archive without meta.zip"
        with zipfile.ZipFile(archive, "w") as z:
            for path in paths:
                z.writestr(path, b"payload")
        return archive

    def test_own_payload_case_insensitive_and_reports_local_incomplete(self):
        row = self.row()
        folder = self.mp(row["name"])
        md(folder / 'SkSe/plugins')
        put(folder / 'SkSe/plugins/ENGINE.DLL', b"dll")
        overlay = self.mp('Overlay')
        overlay.mkdir()
        put(overlay / "Main.esp", b"esp")
        local = self.entry("Local", plugins=["Local.esp"])
        (self.mp('Local')).mkdir()
        rows = modops.payload_report(self.ctx, [row, local])
        at(
            ((["Main.esp", "Scripts/Start.pex"], ["Local.esp"])) == ((rows[0]["missing_paths"], rows[1]["missing_paths"]))
            and (modops.requires_install(self.ctx, row))
            and (rows) == (vfs_cm.compat(self.ctx, entries=[row, local], write_reports=False, payload=rows)["payload"])
        )
        with contextlib.redirect_stdout(io.StringIO()) as out:
            modops.print_incomplete_payload(rows)
        ae(2, out.getvalue().count("INCOMPLETE"))

    def test_missing_then_verified_archive_repairs_under_snapshot(self):
        row = self.row()
        folder = self.mp(row["name"])
        folder.mkdir()
        put(folder / "old.txt", "old")
        with po(modops, "nexus_hash_batch", {}), self.assertRaises(modops.ModopsError):
            modops.acquire(self.ctx, [row], wait_seconds=0)
        self.assertIn("mods/117052?tab=files&amp;file_id=808124", rtxt(self.ctx.downloads / "modops-nexus-click.html"))
        archive = self.archive("main.ESP", "skse/plugins/engine.DLL", "scripts/start.PEX")
        with po(modops, "nexus_hash_batch", {modops.md5(archive): [{"modId": 117052, "fileId": 808124}]}):
            incoming = modops.acquire(self.ctx, [row], wait_seconds=0)
        ae(archive, incoming[row["name"]])
        snap = modops.snapshot(self.ctx, mods=[row["name"]], include_profile=False)
        modops.install_one(self.ctx, row, incoming[row["name"]], replace=True)
        at(
            not (modops.requires_install(self.ctx, row)) and ([]) == (modops.missing_payload(folder, row)) and not ((folder / "old.txt").exists())
        )
        modops.restore(snap)
        ae("old", rtxt(folder / "old.txt"))

    def test_reinstall_token_and_split_layout(self):
        row = self.row(reinstall="repair-1")
        archive = self.archive("Main.esp", "SKSE/Plugins/Engine.dll", "Scripts/Start.pex")
        self.ctx.verified_nexus_md5 = {row["name"]: modops.md5(archive)}
        modops.install_one(self.ctx, row, archive)
        self.assertFalse(modops.requires_install(self.ctx, row))
        row["reinstall"] = "repair-2"
        at(modops.requires_install(self.ctx, row))
        modops.install_one(self.ctx, row, archive, replace=True)
        at(("repair-2") == (modops.installed_meta(self.ctx, row)["reinstall"]) and not (modops.requires_install(self.ctx, row)))
        (self.mp(row["name"]) / 'Scripts/Start.pex').unlink()
        rep = modops.payload_report(self.ctx, [row], [row["name"]])[0]
        ae(("UNVERIFIED", "PAYLOAD_INCOMPLETE_AFTER_REINSTALL", ["Scripts/Start.pex"]),
                         (rep["status"], rep["reason"], rep["missing_paths"]))
        split = self.entry("Split layout", kind="https", plugins=["FNIS.esp"])
        modops.install_one(self.ctx, split, self.archive("Data/Nemesis_Engine/mod/example.txt", "FNIS.esp", "Optional.esp"))
        folder = self.mp(split["name"])
        at(
            ((folder / 'Nemesis_Engine/mod/example.txt').is_file() and (folder / 'FNIS.esp').is_file())
            and (not ((folder / 'Optional.esp').exists()))
        )
        ae([], modops.missing_payload(folder, split))

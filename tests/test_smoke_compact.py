"""Strict synthetic FormID compaction, backup, guard and restore coverage."""
import struct, unittest, zlib
from pathlib import Path
from unittest import mock
from fixture import FakeMO2, modops
import modops_compact as compact
from modops_stability import capacity, measure_plugin_budget, scan_formids, LIGHT_FLAG

sr = lambda tag, value: tag + struct.pack("<H", len(value)) + value

def record(tag, formid, body, *, compressed=False):
    hdr, payload = bytearray(24), (struct.pack("<I", len(body)) + zlib.compress(body)) if compressed else body
    struct.pack_into("<4sIII", hdr, 0, tag, len(payload), 0x40000 if compressed else 0, formid)
    struct.pack_into("<H", hdr, 20, 44)
    return bytes(hdr) + payload

def group(label, records, group_type=1):
    hdr = bytearray(24)
    struct.pack_into("<4sI", hdr, 0, b"GRUP", len(records) + 24)
    struct.pack_into("<II", hdr, 8, label, group_type)
    return bytes(hdr) + records

def plugin(records, *, esm=False):
    tes4, hdr = sr(b"HEDR", struct.pack("<fII", 1.7, 2, 0)), bytearray(24)
    struct.pack_into("<4sII", hdr, 0, b"TES4", len(tes4), 1 if esm else 0)
    struct.pack_into("<H", hdr, 20, 44)
    return bytes(hdr) + tes4 + records

def fixture(*, compressed=False, unsupported=False, esm=False):
    old1, old2 = 0x12345, 0x23111
    b1 = sr(b"EDID", b"TestObject\0") + sr(b"DATA", b"\x00" * 8) + sr(b"KSIZ", struct.pack("<I", 1)) + sr(b"KWDA", struct.pack("<I", old2))
    b2 = sr(b"EDID", b"Container\0") + sr(b"LNAM", struct.pack("<I", old1)) + (sr(b"QQQQ", b"\0" * 4) if unsupported else b"")
    return plugin(group(old1, record(b"MISC", old1, b1, compressed=compressed) + record(b"FLST", old2, b2)), esm=esm)

class CompactSmoke(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir()
        (self.ctx.profile_dir / "modlist.txt").write_text("+Mod\n", encoding="utf-8")
        self.folder = self.mo2 / "mods/Mod"
        self.folder.mkdir()
        self.path, self.original = self.folder / "Pack.esp", fixture()
        self.path.write_bytes(self.original)

    def _run_one(self, **kw):
        return compact.compact_one(self.ctx, "Pack.esp", **{"provider": "Mod", "allow": True, **kw})

    def _clear_meta(self):
        for p in (self.folder / ".modops-compact").glob("*"):
            if p.is_file():
                p.unlink()

    def test_allocation_headers_compressed_restore_and_archival(self):
        self.assertEqual({0x12345: 0x800, 0x23111: 0x801}, compact.allocation(scan_formids(self.path)))
        res = self._run_one()
        transformed, info = self.path.read_bytes(), scan_formids(self.path)
        self.assertTrue((res["status"], self._run_one()["status"]) == ("COMPACTED", "ALREADY_COMPACTED") and self.original != transformed and bool(info["flags"] & LIGHT_FLAG))
        self.assertEqual(([0x800, 0x801], 0x800, self.original, "RESTORED", self.original),
                         (info["new_ids"], struct.unpack_from("<I", transformed, 50)[0], (self.folder / ".modops-compact/Pack.esp.orig").read_bytes(),
                          compact.restore_compacted(self.path)["status"], self.path.read_bytes()))
        self._clear_meta()
        comp_bytes = fixture(compressed=True)
        self.path.write_bytes(comp_bytes)
        rc = self._run_one()
        self.assertTrue((rc["status"], rc["new_records"]) == ("COMPACTED", 2) and comp_bytes != self.path.read_bytes() and compact.restore_compacted(self.path)["status"] == "RESTORED")
        self._clear_meta()
        self.path.write_bytes(self.original)
        self.assertEqual("COMPACTED", self._run_one()["status"])
        restored = compact.restore_compact_cli(self.ctx, "Pack.esp", provider="Mod")
        arch = Path(restored["archived"])
        self.assertTrue(restored["status"] == "RESTORED" and (arch / "Pack.esp.orig").is_file() and (arch / "Pack.esp.json").is_file() and not (self.folder / ".modops-compact/Pack.esp.json").exists())
        self.assertEqual((self.original, "COMPACTED"), (self.path.read_bytes(), self._run_one()["status"]))
        self.path.write_bytes(self.original)
        self.assertEqual("COMPACTED", self._run_one()["status"])
        self.assertGreaterEqual(len(list((self.folder / ".modops-compact").glob("restored-*/Pack.esp.json"))), 1)

    def test_guards_unsupported_records_verifiers_and_hedr(self):
        self.path.write_bytes(fixture(unsupported=True))
        before = self.path.read_bytes()
        self.assertEqual(("UNSUPPORTED_RECORD", before, False), (self._run_one()["reason"], self.path.read_bytes(), (self.folder / ".modops-compact").exists()))
        self.path.write_bytes(fixture(esm=True))
        self.assertEqual("ESM_MASTER", self._run_one()["reason"])
        self.path.write_bytes(self.original)
        self.assertEqual(("HAS_ACTIVE_DEPENDENTS", "PRIOR_SOAK_REQUIRES_EXPLICIT_COMPACT"), (self._run_one(dependents=["Patch.esp"])["reason"], self._run_one(allow=False)["reason"]))
        r_fail = self._run_one(verifier=mock.Mock(side_effect=compact.CompactSkip("VERIFY_REVERSE_MISMATCH")))
        self.assertEqual(("VERIFY_REVERSE_MISMATCH", self.original, False), (r_fail["reason"], self.path.read_bytes(), (self.folder / ".modops-compact").exists()))
        mp = compact.allocation(scan_formids(self.path))
        cand, stats = compact.transform(self.original, mp, light=True)
        self.assertTrue(compact.verify_no_high_own_formids(cand))
        damaged = bytearray(cand)
        struct.pack_into("<I", damaged, damaged.index(b"LNAM") + 6, 0x12345)
        with self.assertRaisesRegex(compact.CompactSkip, "VERIFY_OWN_FORMID_HIGH"):
            compact.verify_no_high_own_formids(bytes(damaged))
        with self.assertRaises(compact.CompactSkip):
            compact.validate_rewrite(self.original, bytes(damaged), mp, stats)
        for kind, body in ((b"STAT", sr(b"MODS", b"\0" * 24)), (b"DIAL", sr(b"PNAM", struct.pack("<f", 3.5)))):
            data = plugin(group(0x12345, record(kind, 0x12345, sr(b"EDID", b"Test\0") + body)))
            self.path.write_bytes(data)
            self.assertTrue("UNSUPPORTED" in self._run_one()["reason"] and self.path.read_bytes() == data)
        old = 0x12345
        self.path.write_bytes(plugin(group(old, record(b"REFR", old, sr(b"NAME", struct.pack("<I", old)) + sr(b"XLCM", struct.pack("<i", old))))))
        self.assertEqual("COMPACTED", self._run_one()["status"])
        new = self.path.read_bytes()
        self.assertEqual(old, struct.unpack_from("<i", new, new.index(b"XLCM") + 6)[0])
        compact.restore_compacted(self.path)
        self._clear_meta()
        self.path.write_bytes(self.original)
        big = list(range(0x12000, 0x12000 + 2049))
        hinfo = {"new_ids": big, "masters": [], "new_records": len(big), "hedr_version": 1.70}
        with self.assertRaisesRegex(compact.CompactSkip, "FORM_VERSION_TOO_OLD"):
            compact.allocation(hinfo)
        hinfo["hedr_version"] = 1.71
        hmap = compact.allocation(hinfo)
        self.assertTrue(len(hmap) == 2049 and min(hmap.values()) == 1 and 0 not in hmap.values())
        self.catalog([self.entry("Mod", plugins=["Pack.esp"], cht=991)])
        self.assertEqual(("CHT_TRANSLATION_DEPENDENCY", self.original, (False, "CHT_TRANSLATION_DEPENDENCY")),
                         (self._run_one()["reason"], self.path.read_bytes(), compact.preview_one(self.ctx, "Pack.esp", provider="Mod")))

    def test_external_data_bsa_and_save_blockers(self):
        for rel, data, reason in (("meshes/actors/character/facegendata/facetint/Pack.esp/00.dds", b"face", "FACEGEN"), ("sound/voice/Pack.esp/test.wav", b"voice", "VOICE_FILES"),
                                  ("seq/Pack.seq", b"seq", "SEQ_FILE"), ("scripts/packed.pex", b"Pack.esp", "PEX_GETFORMFROMFILE"), ("SKSE/plugins/custom.ini", b"0x12345 Pack.esp", "CONFIG_FORMID_REFERENCE")):
            f = self.folder / rel
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(data)
            try:
                self.assertEqual(reason, self._run_one()["reason"])
            finally:
                f.unlink()
        modlist, foreign = self.ctx.profile_dir / "modlist.txt", self.mo2 / "mods/AnotherMod"
        old = modlist.read_text(encoding="utf-8")
        foreign.mkdir(parents=True)
        for rel, content, reason, is_for in (
            ("SKSE/plugins/oar.json", b'{"formID":"12345","pluginName":"Pack.esp"}', "CONFIG_FORMID_REFERENCE", False),
            ("SKSE/plugins/skypatcher.ini", b"filterByNpcs=Pack.esp|12345", "CONFIG_FORMID_REFERENCE", False),
            ("SKSE/plugins/mcm.json", b'"sourceForm":"Pack.esp|D62"', "CONFIG_FORMID_REFERENCE", False),
            ("SKSE/plugins/decimal.cfg", b"formid=74565 ; Pack.esp", "CONFIG_FORMID_REFERENCE", False),
            ("Scripts/Other.pex", b"some code Pack.esp get form", "PEX_GETFORMFROMFILE", True),
            ("SKSE/plugins/DLL.dll", b"\x00PACK.ESP\x00", "DLL_PLUGIN_REFERENCE", True),
            ("SKSE/plugins/Unicode.ini", "label=pack.esp".encode("utf-16le"), "CONFIG_FORMID_REFERENCE", True),
        ):
            modlist.write_text(old + "+AnotherMod\n", encoding="utf-8")
            f = (foreign if is_for else self.folder) / rel
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(content)
            try:
                self.assertEqual(reason, compact.external_blocker(self.ctx, self.path, "Mod"))
            finally:
                f.unlink()
        modlist.write_text(old, encoding="utf-8")
        ow = self.mo2 / "overwrite/SKSE/Plugins/MCM.json"
        ow.parent.mkdir(parents=True, exist_ok=True)
        ow.write_text('{"Plugin":"Pack.esp"}', encoding="utf-8")
        self.assertEqual("CONFIG_FORMID_REFERENCE", compact.external_blocker(self.ctx, self.path, "Mod"))
        ow.unlink()
        from modops_archive_refs import archive_reference
        arc, member, name = self.folder / "Scripts.bsa", b"Papyrus script uses Pack.esp", b"script.pex\x00"
        arc.write_bytes(struct.pack("<4s8I", b"BSA\x00", 104, 36, 3, 1, 1, 0, len(name), 0) + struct.pack("<QII", 0, 1, 0) + b"\x02a\x00" + struct.pack("<QII", 0, len(member), 36 + 16 + 3 + 16 + len(name)) + name + member)
        self.assertEqual(("ARCHIVE_SCRIPT_DLL_REFERENCE", "ARCHIVE_SCRIPT_DLL_REFERENCE"), (archive_reference(arc, "Pack.esp"), compact.external_blocker(self.ctx, self.path, "Mod")))
        arc.write_bytes(b"BSA\x00invalid")
        self.assertEqual("ARCHIVE_UNVERIFIED", compact.external_blocker(self.ctx, self.path, "Mod"))
        arc.unlink()
        from modops_saverefs import save_blocker
        from fixture_ess import make_sse_save
        for root in (self.ini / "Saves", self.ctx.profile_dir / "saves"):
            root.mkdir(parents=True, exist_ok=True)
            save = root / "TestSave.ess"
            save.write_bytes(make_sse_save(full=["Skyrim.esm", "Pack.esp"], light=["Light.esl"]))
            self.assertEqual(("SAVE_REFERENCES_PLUGIN", "SAVE_REFERENCES_PLUGIN", self.original), (save_blocker(self.ctx, "Pack.esp"), self._run_one()["reason"], self.path.read_bytes()))
            self.ctx.compact_plugins = ("Pack.esp",)
            self.assertEqual("COMPACTED", self._run_one()["status"])
            compact.restore_compacted(self.path)
            self._clear_meta()
            self.ctx.compact_plugins = ()
            save.unlink()
        (self.ini / "Saves/Unreadable.ess").write_bytes(b"TESV_SAVEGAME" + b"\0" * 20)
        self.assertEqual("SAVE_PLUGIN_LIST_UNVERIFIED", save_blocker(self.ctx, "Pack.esp"))

    def test_capacity_stages_snapshots_projections_budget_and_variants(self):
        (self.ctx.profile_dir / "plugins.txt").write_text("*Pack.esp\n", encoding="utf-8")
        (self.ctx.profile_dir / "modops-soak.json").write_text("{}", encoding="utf-8")
        self.assertEqual(("PRIOR_SOAK_REQUIRES_EXPLICIT_COMPACT", self.original), (capacity(self.ctx, fix=True)["skipped"][0]["reason"], self.path.read_bytes()))
        self.ctx.compact, init_snap = True, modops.snapshot(self.ctx)
        sec = capacity(self.ctx, fix=True)
        self.assertTrue(([r["plugin"] for r in sec["compacted"]], sec["counts"], sec["over_capacity"], sec["remaining_full"]) == (["Pack.esp"], {"full": 0, "light": 1}, False, [])
                        and (self.folder / ".modops-compact/Pack.esp.orig").is_file())
        modops.restore_go_failure(self.ctx, None, init_snap)
        self.assertEqual((self.original, False), (self.path.read_bytes(), (self.folder / ".modops-compact").exists()))
        import modops_stability as st
        (self.ctx.profile_dir / "plugins.txt").write_text("*Pack.esp\n*Other.esm\n", encoding="utf-8")
        (self.folder / "Other.esm").write_bytes(plugin(b"", esm=True))
        with mock.patch.object(st, "FULL_LIMIT", 0), self.assertRaisesRegex(ValueError, "BEFORE writes"):
            st.capacity(self.ctx, fix=True)
        self.assertTrue(self.path.read_bytes() == self.original and not (self.folder / ".modops-compact").exists())
        (self.folder / "Other.esm").unlink()
        entry = self.entry("Mod", plugins=["Pack.esp"], light=False)
        self.ctx.compact = False
        self.assertEqual([], compact.budget_compaction_projection(self.ctx, [entry]))
        self.ctx.compact = True
        with mock.patch.object(modops, "requires_install", return_value=False):
            self.assertEqual(["Pack.esp"], compact.budget_compaction_projection(self.ctx, [entry]))
            inact = self.mo2 / "mods/Disabled"
            inact.mkdir()
            base_b, mast = bytearray(plugin(record(b"FLST", 0x800, sr(b"LNAM", b"\x00\x00\x00\x00")))), sr(b"MAST", b"Pack.esp\x00")
            ln = struct.unpack_from("<I", base_b, 4)[0]
            out_b = bytearray(base_b[:24 + ln] + mast + base_b[24 + ln:])
            struct.pack_into("<I", out_b, 4, ln + len(mast))
            (inact / "Addon.esp").write_bytes(out_b)
            self.assertEqual([], compact.budget_compaction_projection(self.ctx, [entry]))
            (inact / "Addon.esp").unlink()
            self.assertEqual([], compact.budget_compaction_projection(self.ctx, [entry, self.entry("PlannedPatch", requires=["Mod"], plugins=[])]))
        with mock.patch.object(modops, "requires_install", return_value=True):
            self.assertEqual([], compact.budget_compaction_projection(self.ctx, [entry]))
        manual = self.mo2 / "mods/Manual"
        manual.mkdir()
        (manual / "Manual.esp").write_bytes(plugin(b""))
        (self.ctx.profile_dir / "modlist.txt").write_text("+Mod\n+Manual\n", encoding="utf-8")
        (self.ctx.profile_dir / "plugins.txt").write_text("*Pack.esp\n*Manual.esp\n", encoding="utf-8")
        with_m = measure_plugin_budget(self.ctx, [entry])
        (self.ctx.profile_dir / "plugins.txt").write_text("*Pack.esp\n", encoding="utf-8")
        no_m = measure_plugin_budget(self.ctx, [entry])
        self.assertTrue(with_m["full"] == no_m["full"] + 1 and with_m["measured_full"] >= no_m["measured_full"] + 1)
        with self.assertRaisesRegex(modops.ModopsError, "post-CHT plugin capacity"):
            modops.post_cht_capacity_gate(self.ctx, lambda *a, **k: {"schema": "modops.capacity.v1", "over_capacity": True, "counts": {"full": 255, "light": 0}})
        self.assertEqual((255, False), (modops.load_json(self.ctx.profile_dir / "modops-capacity-post-cht.json")["counts"]["full"],
                                        modops.post_cht_capacity_gate(self.ctx, lambda *a, **k: {"schema": "modops.capacity.v1", "over_capacity": False})["over_capacity"]))
        v_ent = {"fileid": 1, "plugins": ["Long.esp"], "light": False, "variants": [{"name": "Full ESP", "fileid": 2}, {"name": "SPID pluginless", "fileid": 3, "plugins": [], "light": True}]}
        chosen, chg = compact.prefer_pluginless_variant(v_ent)
        self.assertEqual((True, 3, [], 1), (chg, chosen["fileid"], chosen["plugins"], v_ent["fileid"]))
        self.assertTrue(all(not compact.prefer_pluginless_variant({"fileid": 12, "plugins": ["Pack.esp"], "light": False, "variants": [{"fileid": 13, "name": n}]})[1]
                            for n in ("Kidnapping Overhaul", "Boss Fights", "Diesel Paint")))
        out_v, chg_v = compact.prefer_pluginless_variant({"fileid": 12, "plugins": ["Pack.esp"], "light": False, "variants": [{"fileid": 13, "name": "SPID pluginless", "plugins": []}]})
        self.assertEqual((True, None), (chg_v, out_v["light"]))

if __name__ == "__main__":
    unittest.main()

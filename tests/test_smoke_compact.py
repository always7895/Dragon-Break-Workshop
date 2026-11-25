"""Strict synthetic FormID compaction, backup, guard and restore coverage."""
import hashlib
import os
import struct
import unittest
from unittest import mock
import zlib
from pathlib import Path

from fixture import FakeMO2, modops
import modops_compact as compact
from modops_stability import scan_formids, LIGHT_FLAG


def sr(tag, value):
    return tag + struct.pack("<H", len(value)) + value


def record(tag, formid, body, *, compressed=False):
    hdr = bytearray(24)
    if compressed:
        payload = struct.pack("<I", len(body)) + zlib.compress(body)
    else:
        payload = body
    struct.pack_into("<4sIII", hdr, 0, tag, len(payload),
                     0x40000 if compressed else 0, formid)
    struct.pack_into("<H", hdr, 20, 44)
    return bytes(hdr) + payload


def group(label, records, group_type=1):
    hdr = bytearray(24)
    struct.pack_into("<4sI", hdr, 0, b"GRUP", len(records) + 24)
    struct.pack_into("<II", hdr, 8, label, group_type)
    return bytes(hdr) + records


def plugin(records, *, esm=False):
    tes4 = sr(b"HEDR", struct.pack("<fII", 1.7, 2, 0))
    hdr = bytearray(24)
    struct.pack_into("<4sII", hdr, 0, b"TES4", len(tes4), 1 if esm else 0)
    struct.pack_into("<H", hdr, 20, 44)
    return bytes(hdr) + tes4 + records


def fixture(*, compressed=False, unsupported=False, esm=False):
    old1, old2 = 0x12345, 0x23111
    b1 = sr(b"EDID", b"TestObject\0") + sr(b"DATA", b"\x00" * 8)
    b1 += sr(b"KSIZ", struct.pack("<I", 1)) + sr(b"KWDA", struct.pack("<I", old2))
    b2 = sr(b"EDID", b"Container\0") + sr(b"LNAM", struct.pack("<I", old1))
    if unsupported:
        b2 += sr(b"QQQQ", b"\0" * 4)
    rows = record(b"MISC", old1, b1, compressed=compressed)
    rows += record(b"FLST", old2, b2)
    return plugin(group(old1, rows), esm=esm)


class CompactSmoke(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir()
        (self.ctx.profile_dir / "modlist.txt").write_text("+Mod\n", encoding="utf-8")
        self.folder = self.mo2 / "mods" / "Mod"
        self.folder.mkdir()
        self.path = self.folder / "Pack.esp"
        self.original = fixture()
        self.path.write_bytes(self.original)

    def test_allocate_preserves_in_range_and_uses_high_end_first(self):
        info = scan_formids(self.path)
        mapping = compact.allocation(info)
        self.assertEqual(2, len(mapping))
        self.assertEqual(0x800, mapping[0x12345])
        self.assertEqual(0x801, mapping[0x23111])

    def test_formids_in_headers_subrecords_and_grup_and_restore(self):
        result = compact.compact_one(self.ctx, "Pack.esp", provider="Mod", allow=True)
        self.assertEqual("COMPACTED", result["status"], result)
        self.assertEqual("ALREADY_COMPACTED", compact.compact_one(
            self.ctx, "Pack.esp", provider="Mod", allow=True)["status"])
        transformed = self.path.read_bytes()
        self.assertNotEqual(self.original, transformed)
        info = scan_formids(self.path)
        self.assertTrue(info["flags"] & LIGHT_FLAG)
        self.assertEqual([0x800, 0x801], info["new_ids"])
        self.assertEqual(0x800, struct.unpack_from("<I", transformed, 24 + 6 + 12 + 8)[0])
        old_saved = self.folder / ".modops-compact" / "Pack.esp.orig"
        self.assertEqual(self.original, old_saved.read_bytes())
        restored = compact.restore_compacted(self.path)
        self.assertEqual("RESTORED", restored["status"])
        self.assertEqual(self.original, self.path.read_bytes())

    def test_compressed_body_is_rewritten_and_verified(self):
        self.original = fixture(compressed=True)
        self.path.write_bytes(self.original)
        result = compact.compact_one(self.ctx, "Pack.esp", provider="Mod", allow=True)
        self.assertEqual("COMPACTED", result["status"], result)
        self.assertNotEqual(self.original, self.path.read_bytes())
        self.assertEqual(1, result["new_records"] - 1)
        self.assertEqual("RESTORED", compact.restore_compacted(self.path)["status"])

    def test_unknown_subrecord_is_skipped_without_writes(self):
        self.path.write_bytes(fixture(unsupported=True))
        before = self.path.read_bytes()
        result = compact.compact_one(self.ctx, "Pack.esp", provider="Mod", allow=True)
        self.assertEqual("UNSUPPORTED_RECORD", result["reason"])
        self.assertEqual(before, self.path.read_bytes())
        self.assertFalse((self.folder / ".modops-compact").exists())

    def test_esm_dependents_and_first_soak_guards(self):
        self.path.write_bytes(fixture(esm=True))
        self.assertEqual("ESM_MASTER", compact.compact_one(
            self.ctx, "Pack.esp", provider="Mod", allow=True)["reason"])
        self.path.write_bytes(self.original)
        self.assertEqual("HAS_ACTIVE_DEPENDENTS", compact.compact_one(
            self.ctx, "Pack.esp", provider="Mod", dependents=["Patch.esp"],
            allow=True)["reason"])
        self.assertEqual("PRIOR_SOAK_REQUIRES_EXPLICIT_COMPACT", compact.compact_one(
            self.ctx, "Pack.esp", provider="Mod", allow=False)["reason"])

    def test_external_data_guards(self):
        for name, relative, data, reason in [
            ("face", "meshes/actors/character/facegendata/facetint/Pack.esp/00.dds",
             b"face", "FACEGEN"),
            ("voice", "sound/voice/Pack.esp/test.wav", b"voice", "VOICE_FILES"),
            ("seq", "seq/Pack.seq", b"seq", "SEQ_FILE"),
            ("pex", "scripts/packed.pex", b"Pack.esp", "PEX_GETFORMFROMFILE"),
            ("config", "SKSE/plugins/custom.ini", b"0x12345 Pack.esp",
             "CONFIG_FORMID_REFERENCE")
        ]:
            with self.subTest(name=name):
                file = self.folder / relative
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_bytes(data)
                try:
                    result = compact.compact_one(self.ctx, "Pack.esp", provider="Mod", allow=True)
                    self.assertEqual(reason, result["reason"], result)
                finally:
                    file.unlink()

    def test_verification_failure_preserves_original(self):
        def fail(*args, **kwargs):
            raise compact.CompactSkip("VERIFY_REVERSE_MISMATCH")
        result = compact.compact_one(self.ctx, "Pack.esp", provider="Mod",
                                     allow=True, verifier=fail)
        self.assertEqual("VERIFY_REVERSE_MISMATCH", result["reason"])
        self.assertEqual(self.original, self.path.read_bytes())
        self.assertFalse((self.folder / ".modops-compact").exists())

    def test_capacity_stage_compacts_before_first_soak(self):
        from modops_stability import capacity
        (self.ctx.profile_dir / "plugins.txt").write_text("*Pack.esp\n", encoding="utf-8")
        self.ctx.compact = True  # only an explicit --compact can rewrite FormIDs
        result = capacity(self.ctx, fix=True)
        self.assertEqual(["Pack.esp"], [r["plugin"] for r in result["compacted"]])
        self.assertEqual({"full": 0, "light": 1}, result["counts"])
        self.assertFalse(result["over_capacity"])
        self.assertEqual([], result["remaining_full"])

    def test_prior_soak_requires_explicit_compact(self):
        from modops_stability import capacity
        (self.ctx.profile_dir / "plugins.txt").write_text("*Pack.esp\n", encoding="utf-8")
        (self.ctx.profile_dir / "modops-soak.json").write_text("{}", encoding="utf-8")
        first = capacity(self.ctx, fix=True)
        self.assertEqual("PRIOR_SOAK_REQUIRES_EXPLICIT_COMPACT",
                         first["skipped"][0]["reason"])
        self.assertEqual(self.original, self.path.read_bytes())
        self.ctx.compact = True
        second = capacity(self.ctx, fix=True)
        self.assertEqual("COMPACTED", second["compacted"][0]["status"])

    def test_pluginless_option_preference(self):
        entry = {"fileid": 1, "plugins": ["Long.esp"], "light": False,
                 "variants": [{"name": "Full ESP", "fileid": 2},
                              {"name": "SPID pluginless", "fileid": 3,
                               "plugins": [], "light": True}]}
        chosen, changed = compact.prefer_pluginless_variant(entry)
        self.assertTrue(changed)
        self.assertEqual(3, chosen["fileid"])
        self.assertEqual([], chosen["plugins"])
        self.assertEqual(1, entry["fileid"])


    def test_external_filename_hits_across_all_mods_and_encodings(self):
        import contextlib
        from modops_compact import external_blocker
        modlist = self.ctx.profile_dir / "modlist.txt"
        old = modlist.read_text(encoding="utf-8")
        foreign = self.mo2 / "mods" / "AnotherMod"
        foreign.mkdir(parents=True)
        for relative, content, reason, foreign_owner in (
            ("SKSE/plugins/oar.json", b'{"formID":"12345","pluginName":"Pack.esp"}',
             "CONFIG_FORMID_REFERENCE", False),
            ("SKSE/plugins/skypatcher.ini", b"filterByNpcs=Pack.esp|12345",
             "CONFIG_FORMID_REFERENCE", False),
            ("SKSE/plugins/mcm.json", b'"sourceForm":"Pack.esp|D62"',
             "CONFIG_FORMID_REFERENCE", False),
            ("SKSE/plugins/decimal.cfg", b"formid=74565 ; Pack.esp",
             "CONFIG_FORMID_REFERENCE", False),
            ("Scripts/Other.pex", b"some code Pack.esp get form",
             "PEX_GETFORMFROMFILE", True),
            ("SKSE/plugins/DLL.dll", b"\x00PACK.ESP\x00",
             "DLL_PLUGIN_REFERENCE", True),
            ("SKSE/plugins/Unicode.ini", "label=pack.esp".encode("utf-16le"),
             "CONFIG_FORMID_REFERENCE", True),
        ):
            with self.subTest(relative=relative):
                modlist.write_text(old+"+AnotherMod\n",encoding="utf-8")
                folder = foreign if foreign_owner else self.folder
                f=folder/relative
                f.parent.mkdir(parents=True,exist_ok=True)
                f.write_bytes(content)
                try:
                    self.assertEqual(reason,external_blocker(
                        self.ctx,self.path,"Mod"))
                finally:
                    f.unlink()
        modlist.write_text(old,encoding="utf-8")
        overwrite = self.mo2 / "overwrite" / "SKSE" / "Plugins" / "MCM.json"
        overwrite.parent.mkdir(parents=True,exist_ok=True)
        overwrite.write_text('{"Plugin":"Pack.esp"}',encoding="utf-8")
        self.assertEqual("CONFIG_FORMID_REFERENCE",external_blocker(
            self.ctx,self.path,"Mod"))
        overwrite.unlink()

    def test_bsa_with_embedded_pex_and_fail_closed_unknown_archive(self):
        from modops_archive_refs import archive_reference
        import struct
        archive=self.folder/"Scripts.bsa"
        member=b"Papyrus script uses Pack.esp"
        name=b"script.pex\x00"
        pos=36+16+3+16+len(name)
        header=struct.pack("<4s8I",b"BSA\x00",104,36,3,1,1,0,len(name),0)
        folder=struct.pack("<QII",0,1,0)
        contents=b"\x02a\x00"+struct.pack("<QII",0,len(member),pos)+name+member
        archive.write_bytes(header+folder+contents)
        self.assertEqual("ARCHIVE_SCRIPT_DLL_REFERENCE",
                         archive_reference(archive,"Pack.esp"))
        self.assertEqual("ARCHIVE_SCRIPT_DLL_REFERENCE",
                         compact.external_blocker(self.ctx,self.path,"Mod"))
        archive.write_bytes(b"BSA\x00invalid")
        self.assertEqual("ARCHIVE_UNVERIFIED",
                         compact.external_blocker(self.ctx,self.path,"Mod"))



    def test_save_headers_in_both_roots_block_even_explicit_compact(self):
        import struct
        from modops_saverefs import save_blocker
        for root in (self.ini/"Saves", self.ctx.profile_dir/"saves"):
            with self.subTest(root=str(root)):
                root.mkdir(parents=True, exist_ok=True)
                from fixture_ess import make_sse_save
                save = root/"TestSave.ess"
                save.write_bytes(make_sse_save(
                    full=["Skyrim.esm","Pack.esp"],light=["Light.esl"]))
                self.assertEqual("SAVE_REFERENCES_PLUGIN",save_blocker(self.ctx,"Pack.esp"))
                result=compact.compact_one(self.ctx,"Pack.esp",provider="Mod",allow=True)
                self.assertEqual("SAVE_REFERENCES_PLUGIN",result["reason"])
                self.assertEqual(self.original,self.path.read_bytes())
                self.ctx.compact_plugins = ("Pack.esp",)
                result=compact.compact_one(self.ctx,"Pack.esp",provider="Mod",allow=True)
                self.assertEqual("COMPACTED",result["status"])
                compact.restore_compacted(self.path)
                # Old receipts persist until PC6 fixes them; remove only in synthetic fixture.
                for saved in (self.folder/".modops-compact").glob("*"):
                    if saved.is_file(): saved.unlink()
                self.ctx.compact_plugins = ()
                save.unlink()
        bad=(self.ini/"Saves"/"Unreadable.ess")
        bad.write_bytes(b"TESV_SAVEGAME"+b"\0"*20)
        self.assertEqual("SAVE_PLUGIN_LIST_UNVERIFIED",save_blocker(self.ctx,"Pack.esp"))



    def test_go_failure_restores_compaction_and_receipts(self):
        from modops_stability import capacity
        (self.ctx.profile_dir/"plugins.txt").write_text("*Pack.esp\n",encoding="utf-8")
        self.ctx.compact = True
        initial = modops.snapshot(self.ctx)
        report = capacity(self.ctx, fix=True)
        self.assertEqual("COMPACTED", report["compacted"][0]["status"])
        self.assertTrue((self.folder/".modops-compact"/"Pack.esp.orig").is_file())
        modops.restore_go_failure(self.ctx, None, initial)
        self.assertEqual(self.original,self.path.read_bytes())
        self.assertFalse((self.folder/".modops-compact").exists())

    def test_capacity_raises_before_any_write_on_uncorrectable_overflow(self):
        import modops_stability as st
        (self.ctx.profile_dir/"plugins.txt").write_text(
            "*Pack.esp\n*Other.esm\n",encoding="utf-8")
        (self.folder/"Other.esm").write_bytes(plugin(b"", esm=True))
        self.ctx.compact = True
        with mock.patch.object(st,"FULL_LIMIT",0):
            with self.assertRaisesRegex(ValueError, "BEFORE writes"):
                st.capacity(self.ctx,fix=True)
        self.assertEqual(self.original,self.path.read_bytes())
        self.assertFalse((self.folder/".modops-compact").exists())
        self.assertFalse(getattr(self.ctx,"_extra_snapshots",[]))



    def test_projection_needs_optin_and_refuses_pending_and_inactive_dependents(self):
        from modops_stability import measure_plugin_budget
        entry=self.entry("Mod",plugins=["Pack.esp"],light=False)
        self.ctx.compact=False
        self.assertEqual([],compact.budget_compaction_projection(self.ctx,[entry]))
        self.ctx.compact=True
        with mock.patch.object(modops,"requires_install",return_value=False):
            self.assertEqual(["Pack.esp"],
                             compact.budget_compaction_projection(self.ctx,[entry]))
            inactive=self.mo2/"mods"/"Disabled"
            inactive.mkdir()
            (inactive/"Addon.esp").write_bytes(plugin(
                record(b"FLST",0x800,sr(b"LNAM",b"\x00\x00\x00\x00"))
            ).replace(b"HEDR",b"HEDR")) # master test below uses explicit MAST
            # Rebuild with MAST before the GRUP to prove inactive-master protection.
            master=sr(b"MAST",b"Pack.esp\x00")
            blob=bytearray((inactive/"Addon.esp").read_bytes())
            length=struct.unpack_from("<I",blob,4)[0]
            (inactive/"Addon.esp").write_bytes(
                blob[:24]+blob[24:24+length]+master+blob[24+length:])
            blob2=bytearray((inactive/"Addon.esp").read_bytes())
            struct.pack_into("<I",blob2,4,length+len(master))
            (inactive/"Addon.esp").write_bytes(blob2)
            self.assertEqual([],compact.budget_compaction_projection(self.ctx,[entry]))
            (inactive/"Addon.esp").unlink()
            pending=self.entry("PlannedPatch",requires=["Mod"],plugins=[])
            self.assertEqual([],compact.budget_compaction_projection(self.ctx,
                                                                     [entry,pending]))
        with mock.patch.object(modops,"requires_install",return_value=True):
            self.assertEqual([],compact.budget_compaction_projection(self.ctx,[entry]))

    def test_active_manual_plugin_counts_in_budget(self):
        from modops_stability import measure_plugin_budget
        entry=self.entry("Mod",plugins=["Pack.esp"],light=False)
        manual=self.mo2/"mods"/"Manual"
        manual.mkdir()
        (manual/"Manual.esp").write_bytes(plugin(b""))
        (self.ctx.profile_dir/"modlist.txt").write_text(
            "+Mod\n+Manual\n",encoding="utf-8")
        (self.ctx.profile_dir/"plugins.txt").write_text(
            "*Pack.esp\n*Manual.esp\n",encoding="utf-8")
        result=measure_plugin_budget(self.ctx,[entry])
        (self.ctx.profile_dir/"plugins.txt").write_text("*Pack.esp\n",encoding="utf-8")
        without_manual=measure_plugin_budget(self.ctx,[entry])
        self.assertEqual(without_manual["full"]+1,result["full"])
        self.assertGreaterEqual(result["measured_full"],without_manual["measured_full"]+1)



    def test_receipt_archival_reenables_second_compaction_and_cli(self):
        result=compact.compact_one(self.ctx,"Pack.esp",provider="Mod",allow=True)
        self.assertEqual("COMPACTED",result["status"])
        restored=compact.restore_compact_cli(self.ctx,"Pack.esp",provider="Mod")
        self.assertEqual("RESTORED",restored["status"])
        folder=Path(restored["archived"])
        self.assertTrue((folder/"Pack.esp.orig").is_file())
        self.assertTrue((folder/"Pack.esp.json").is_file())
        self.assertFalse((self.folder/".modops-compact"/"Pack.esp.json").exists())
        self.assertEqual(self.original,self.path.read_bytes())
        again=compact.compact_one(self.ctx,"Pack.esp",provider="Mod",allow=True)
        self.assertEqual("COMPACTED",again["status"])

    def test_receipt_restored_by_snapshot_hash_is_clean(self):
        result=compact.compact_one(self.ctx,"Pack.esp",provider="Mod",allow=True)
        self.assertEqual("COMPACTED",result["status"])
        self.path.write_bytes(self.original) # simulate external rollback only
        again=compact.compact_one(self.ctx,"Pack.esp",provider="Mod",allow=True)
        self.assertEqual("COMPACTED",again["status"],again)
        saved=list((self.folder/".modops-compact").glob("restored-*/Pack.esp.json"))
        self.assertEqual(1,len(saved))



    def test_independent_high_reference_audit_rejects_one_unmapped_value(self):
        info=scan_formids(self.path)
        mapping=compact.allocation(info)
        candidate, stats=compact.transform(self.original,mapping,light=True)
        self.assertTrue(compact.verify_no_high_own_formids(candidate))
        damaged=bytearray(candidate)
        start=damaged.index(b"LNAM")
        struct.pack_into("<I",damaged,start+6,0x12345)
        with self.assertRaisesRegex(compact.CompactSkip,"VERIFY_OWN_FORMID_HIGH"):
            compact.verify_no_high_own_formids(bytes(damaged))
        with self.assertRaises(compact.CompactSkip):
            compact.validate_rewrite(self.original,bytes(damaged),mapping,stats)



    def test_stat_mods_and_dialog_are_conservatively_unsupported(self):
        for name, kind, body in (
            ("alternate texture",b"STAT",sr(b"MODS",b"\0"*24)),
            ("dialog priority",b"DIAL",sr(b"PNAM",struct.pack("<f",3.5)))):
            with self.subTest(name=name):
                data=plugin(group(0x12345,
                        record(kind,0x12345,sr(b"EDID",b"Test\0")+body)))
                self.path.write_bytes(data)
                result=compact.compact_one(self.ctx,"Pack.esp",provider="Mod",allow=True)
                self.assertIn("UNSUPPORTED",result["reason"],result)
                self.assertEqual(data,self.path.read_bytes())
        self.path.write_bytes(self.original)

    def test_refr_xlcm_int32_is_not_rewritten_as_formid(self):
        old=0x12345
        data=plugin(group(old,record(b"REFR",old,
            sr(b"NAME",struct.pack("<I",old))+
            sr(b"XLCM",struct.pack("<i",old)))))
        self.path.write_bytes(data)
        result=compact.compact_one(self.ctx,"Pack.esp",provider="Mod",allow=True)
        self.assertEqual("COMPACTED",result["status"],result)
        new=self.path.read_bytes()
        self.assertEqual(old,struct.unpack_from("<i",new,new.index(b"XLCM")+6)[0])

    def test_hedr_171_allows_low_esl_ids_but_never_zero(self):
        big=list(range(0x12000,0x12000+2049))
        info={"new_ids":big,"masters":[],"new_records":len(big),
              "hedr_version":1.70}
        with self.assertRaisesRegex(compact.CompactSkip,"FORM_VERSION_TOO_OLD"):
            compact.allocation(info)
        info["hedr_version"]=1.71
        mapping=compact.allocation(info)
        self.assertEqual(2049,len(mapping))
        self.assertEqual(0x001,min(mapping.values()))
        self.assertNotIn(0,mapping.values())



    def test_cht_translation_in_catalogue_blocks_compaction(self):
        parent=self.entry("Mod", plugins=["Pack.esp"],cht=991)
        self.catalog([parent])
        result=compact.compact_one(self.ctx,"Pack.esp",provider="Mod",allow=True)
        self.assertEqual("CHT_TRANSLATION_DEPENDENCY",result["reason"])
        self.assertEqual(self.original,self.path.read_bytes())
        ok, reason=compact.preview_one(self.ctx,"Pack.esp",provider="Mod")
        self.assertFalse(ok)
        self.assertEqual("CHT_TRANSLATION_DEPENDENCY",reason)

    def test_post_cht_capacity_catches_new_full_plugin(self):
        self.ctx.profile_dir.mkdir(exist_ok=True,parents=True)
        with self.assertRaisesRegex(modops.ModopsError,"post-CHT plugin capacity"):
            modops.post_cht_capacity_gate(self.ctx,lambda *_args, **_kw: {
                "schema":"modops.capacity.v1","over_capacity":True,
                "counts":{"full":255,"light":0}})
        report=modops.load_json(self.ctx.profile_dir/"modops-capacity-post-cht.json")
        self.assertEqual(255,report["counts"]["full"])
        successful=modops.post_cht_capacity_gate(self.ctx,lambda *a,**kw: {
            "schema":"modops.capacity.v1","over_capacity":False})
        self.assertFalse(successful["over_capacity"])

    def test_pluginless_token_boundaries_and_explicit_light(self):
        for name in ("Kidnapping Overhaul", "Boss Fights", "Diesel Paint"):
            with self.subTest(name=name):
                _,changed=compact.prefer_pluginless_variant({
                    "fileid":12,"plugins":["Pack.esp"],"light":False,
                    "variants":[{"fileid":13,"name":name}]})
                self.assertFalse(changed)
        output,changed=compact.prefer_pluginless_variant({
            "fileid":12,"plugins":["Pack.esp"],"light":False,
            "variants":[{"fileid":13,"name":"SPID pluginless","plugins":[]}]})
        self.assertTrue(changed)
        self.assertIsNone(output["light"])



if __name__ == "__main__":
    unittest.main()

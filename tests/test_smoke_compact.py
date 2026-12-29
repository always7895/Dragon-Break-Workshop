import struct, unittest, zlib
from pathlib import Path
from unittest import mock
from fixture import FakeMO2, modops, pn, po, put, rbytes, rtxt, md, ae, at
from _helpers import group as _g, plugin_bytes, record as _rec, sub as sr
import modops_compact as compact
from modops_stability import capacity, measure_plugin_budget, scan_formids, LIGHT_FLAG
import json
_jl = json.loads

record = lambda tag, formid, body, *, compressed=False: _rec(tag, formid, body, compress=compressed)
group = lambda label, records, group_type=1: _g(label, records, group_type)
plugin = lambda records, *, esm=False: plugin_bytes([records], flags=1 if esm else 0)

def fixture(*, compressed=False, unsupported=False, esm=False):
    old1 = 0x12345
    old2 = 0x23111
    b1 = sr(b"EDID", b"TestObject\0") + sr(b"DATA", b"\x00" * 8) + sr(b"KSIZ", struct.pack("<I", 1)) + sr(b"KWDA", struct.pack("<I", old2))
    b2 = sr(b"EDID", b"Container\0") + sr(b"LNAM", struct.pack("<I", old1)) + (sr(b"QQQQ", b"\0" * 4) if unsupported else b"")
    return plugin(group(old1, record(b"MISC", old1, b1, compressed=compressed) + record(b"FLST", old2, b2)), esm=esm)

class CompactSmoke(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir()
        put(self.pf("modlist.txt"), "+Mod\n")
        self.folder = self.mp('Mod')
        self.folder.mkdir()
        self.path, self.original = self.folder / "Pack.esp", fixture()
        put(self.path, self.original)

    def _run_one(self, **kw):
        return compact.compact_one(self.ctx, "Pack.esp", **{"provider": "Mod", "allow": True, **kw})

    def _clear_meta(self):
        for p in (self.folder / ".modops-compact").glob("*"):
            if p.is_file():
                p.unlink()

    def test_allocation_headers_compressed_restore_and_archival(self):
        ae({0x12345: 0x800, 0x23111: 0x801}, compact.allocation(scan_formids(self.path)))
        res = self._run_one()
        transformed = rbytes(self.path)
        info = scan_formids(self.path)
        at((res["status"], self._run_one()["status"]) == ("COMPACTED",
            "ALREADY_COMPACTED") and self.original != transformed and bool(info["flags"] & LIGHT_FLAG))
        ae(([0x800, 0x801], 0x800, self.original, "RESTORED", self.original),
                         (info["new_ids"], struct.unpack_from("<I", transformed, 50)[0], rbytes(self.folder / ".modops-compact/Pack.esp.orig"),
                          compact.restore_compacted(self.path)["status"], rbytes(self.path)))
        self._clear_meta()
        comp_bytes = fixture(compressed=True)
        put(self.path, comp_bytes)
        rc = self._run_one()
        at((rc["status"], rc["new_records"]) == ("COMPACTED",
            2) and comp_bytes != rbytes(self.path) and compact.restore_compacted(self.path)["status"] == "RESTORED")
        self._clear_meta()
        put(self.path, self.original)
        ae("COMPACTED", self._run_one()["status"])
        restored = compact.restore_compact_cli(self.ctx, "Pack.esp", provider="Mod")
        arch = Path(restored["archived"])
        self.assertTrue(restored["status"] == "RESTORED" and (arch / "Pack.esp.orig").is_file() and (arch / "Pack.esp.json").is_file() and not (self.folder / ".modops-compact/Pack.esp.json").exists())
        ae((self.original, "COMPACTED"), (rbytes(self.path), self._run_one()["status"]))
        put(self.path, self.original)
        at(
            ("COMPACTED") == (self._run_one()["status"]) and (len(list((self.folder / ".modops-compact").glob("restored-*/Pack.esp.json")))) >= (1)
        )

    def test_guards_unsupported_records_verifiers_and_hedr(self):
        put(self.path, fixture(unsupported=True))
        before = rbytes(self.path)
        ae(("UNSUPPORTED_RECORD", before, False), (self._run_one()["reason"], rbytes(self.path), (self.folder / ".modops-compact").exists()))
        put(self.path, fixture(esm=True))
        ae("ESM_MASTER", self._run_one()["reason"])
        put(self.path, self.original)
        ae(("HAS_ACTIVE_DEPENDENTS", "PRIOR_SOAK_REQUIRES_EXPLICIT_COMPACT"), (self._run_one(dependents=["Patch.esp"])["reason"],
            self._run_one(allow=False)["reason"]))
        r_fail = self._run_one(verifier=mock.Mock(side_effect=compact.CompactSkip("VERIFY_REVERSE_MISMATCH")))
        ae(("VERIFY_REVERSE_MISMATCH", self.original, False), (r_fail["reason"], rbytes(self.path), (self.folder / ".modops-compact").exists()))
        mp = compact.allocation(scan_formids(self.path))
        cand, stats = compact.transform(self.original, mp, light=True)
        at(compact.verify_no_high_own_formids(cand))
        damaged = bytearray(cand)
        struct.pack_into("<I", damaged, damaged.index(b"LNAM") + 6, 0x12345)
        with self.assertRaisesRegex(compact.CompactSkip, "VERIFY_OWN_FORMID_HIGH"):
            compact.verify_no_high_own_formids(bytes(damaged))
        with self.assertRaises(compact.CompactSkip):
            compact.validate_rewrite(self.original, bytes(damaged), mp, stats)
        for kind, body in ((b"STAT", sr(b"MODS", b"\0" * 24)), (b"DIAL", sr(b"PNAM", struct.pack("<f", 3.5)))):
            data = plugin(group(0x12345, record(kind, 0x12345, sr(b"EDID", b"Test\0") + body)))
            put(self.path, data)
            at("UNSUPPORTED" in self._run_one()["reason"] and rbytes(self.path) == data)
        old = 0x12345
        put(self.path, plugin(group(old, record(b"REFR", old, sr(b"NAME", struct.pack("<I", old)) + sr(b"XLCM", struct.pack("<i", old))))))
        ae("COMPACTED", self._run_one()["status"])
        new = rbytes(self.path)
        ae(old, struct.unpack_from("<i", new, new.index(b"XLCM") + 6)[0])
        compact.restore_compacted(self.path)
        self._clear_meta()
        put(self.path, self.original)
        big = list(range(0x12000, 0x12000 + 2049))
        hinfo = {"new_ids": big, "masters": [], "new_records": len(big), "hedr_version": 1.70}
        with self.assertRaisesRegex(compact.CompactSkip, "FORM_VERSION_TOO_OLD"):
            compact.allocation(hinfo)
        hinfo["hedr_version"] = 1.71
        hmap = compact.allocation(hinfo)
        at(len(hmap) == 2049 and min(hmap.values()) == 1 and 0 not in hmap.values())
        self.catalog([self.entry("Mod", plugins=["Pack.esp"], cht=991)])
        ae(("CHT_TRANSLATION_DEPENDENCY", self.original, (False, "CHT_TRANSLATION_DEPENDENCY")),
                         (self._run_one()["reason"], rbytes(self.path), compact.preview_one(self.ctx, "Pack.esp", provider="Mod")))

    def test_external_data_bsa_and_save_blockers(self):
        for rel, data, reason in (("meshes/actors/character/facegendata/facetint/Pack.esp/00.dds", b"face", "FACEGEN"), ("sound/voice/Pack.esp/test.wav", b"voice", "VOICE_FILES"),
                                  ("seq/Pack.seq", b"seq", "SEQ_FILE"), ("scripts/packed.pex", b"Pack.esp", "PEX_GETFORMFROMFILE"), ("SKSE/plugins/custom.ini", b"0x12345 Pack.esp", "CONFIG_FORMID_REFERENCE")):
            f = self.folder / rel
            put(f, data)
            try:
                ae(reason, self._run_one()["reason"])
            finally:
                f.unlink()
        modlist = self.pf("modlist.txt")
        foreign = self.mp('AnotherMod')
        old = rtxt(modlist)
        md(foreign)
        for rel, content, reason, is_for in (
            ("SKSE/plugins/oar.json", b'{"formID":"12345","pluginName":"Pack.esp"}', "CONFIG_FORMID_REFERENCE", False),
            ("SKSE/plugins/skypatcher.ini", b"filterByNpcs=Pack.esp|12345", "CONFIG_FORMID_REFERENCE", False),
            ("SKSE/plugins/mcm.json", b'"sourceForm":"Pack.esp|D62"', "CONFIG_FORMID_REFERENCE", False),
            ("SKSE/plugins/decimal.cfg", b"formid=74565 ; Pack.esp", "CONFIG_FORMID_REFERENCE", False),
            ("Scripts/Other.pex", b"some code Pack.esp get form", "PEX_GETFORMFROMFILE", True),
            ("SKSE/plugins/DLL.dll", b"\x00PACK.ESP\x00", "DLL_PLUGIN_REFERENCE", True),
            ("SKSE/plugins/Unicode.ini", "label=pack.esp".encode("utf-16le"), "CONFIG_FORMID_REFERENCE", True),
        ):
            put(modlist, old + "+AnotherMod\n")
            f = (foreign if is_for else self.folder) / rel
            put(f, content)
            try:
                ae(reason, compact.external_blocker(self.ctx, self.path, "Mod"))
            finally:
                f.unlink()
        put(modlist, old)
        ow = self.mo2 / "overwrite/SKSE/Plugins/MCM.json"
        put(ow, '{"Plugin":"Pack.esp"}')
        ae("CONFIG_FORMID_REFERENCE", compact.external_blocker(self.ctx, self.path, "Mod"))
        ow.unlink()
        from modops_vfs_engine import archive_reference
        arc = self.folder / "Scripts.bsa"
        member = b"Papyrus script uses Pack.esp"
        name = b"script.pex\x00"
        put(arc, struct.pack("<4s8I", b"BSA\x00", 104, 36, 3, 1, 1, 0, len(name), 0) + struct.pack("<QII", 0, 1, 0) + b"\x02a\x00" + struct.pack("<QII", 0,
            len(member), 36 + 16 + 3 + 16 + len(name)) + name + member)
        ae(("ARCHIVE_SCRIPT_DLL_REFERENCE", "ARCHIVE_SCRIPT_DLL_REFERENCE"), (archive_reference(arc, "Pack.esp"), compact.external_blocker(self.ctx,
            self.path, "Mod")))
        put(arc, b"BSA\x00invalid")
        ae("ARCHIVE_UNVERIFIED", compact.external_blocker(self.ctx, self.path, "Mod"))
        arc.unlink()
        from modops_vfs_engine import save_blocker
        from fixture_ess import make_sse_save
        for root in (self.ini / "Saves", self.pf("saves")):
            md(root)
            save = root / "TestSave.ess"
            put(save, make_sse_save(full=["Skyrim.esm", "Pack.esp"], light=["Light.esl"]))
            ae(("SAVE_REFERENCES_PLUGIN", "SAVE_REFERENCES_PLUGIN", self.original), (save_blocker(self.ctx, "Pack.esp"),
                self._run_one()["reason"], rbytes(self.path)))
            self.ctx.compact_plugins = ("Pack.esp",)
            ae("COMPACTED", self._run_one()["status"])
            compact.restore_compacted(self.path)
            self._clear_meta()
            self.ctx.compact_plugins = ()
            save.unlink()
        put(self.ini / "Saves/Unreadable.ess", b"TESV_SAVEGAME" + b"\0" * 20)
        ae("SAVE_PLUGIN_LIST_UNVERIFIED", save_blocker(self.ctx, "Pack.esp"))

    def test_capacity_stages_snapshots_projections_budget_and_variants(self):
        put(self.pf("plugins.txt"), "*Pack.esp\n")
        put(self.pf("modops-soak.json"), "{}")
        ae(("PRIOR_SOAK_REQUIRES_EXPLICIT_COMPACT", self.original), (capacity(self.ctx, fix=True)["skipped"][0]["reason"], rbytes(self.path)))
        self.ctx.compact, init_snap = True, modops.snapshot(self.ctx)
        sec = capacity(self.ctx, fix=True)
        at(([r["plugin"] for r in sec["compacted"]], sec["counts"], sec["over_capacity"], sec["remaining_full"]) == (["Pack.esp"], {"full": 0, "light": 1},
            False, [])
                        and (self.folder / ".modops-compact/Pack.esp.orig").is_file())
        modops.restore_go_failure(self.ctx, None, init_snap)
        ae((self.original, False), (rbytes(self.path), (self.folder / ".modops-compact").exists()))
        import modops_stability as st
        put(self.pf("plugins.txt"), "*Pack.esp\n*Other.esm\n")
        put(self.folder / "Other.esm", plugin(b"", esm=True))
        with pn(st, "FULL_LIMIT", 0), self.assertRaisesRegex(ValueError, "BEFORE writes"):
            st.capacity(self.ctx, fix=True)
        at(rbytes(self.path) == self.original and not (self.folder / ".modops-compact").exists())
        (self.folder / "Other.esm").unlink()
        entry = self.entry("Mod", plugins=["Pack.esp"], light=False)
        self.ctx.compact = False
        ae([], compact.budget_compaction_projection(self.ctx, [entry]))
        self.ctx.compact = True
        with po(modops, "requires_install", False):
            ae(["Pack.esp"], compact.budget_compaction_projection(self.ctx, [entry]))
            inact = self.mp('Disabled')
            inact.mkdir()
            base_b = bytearray(plugin(record(b"FLST", 0x800, sr(b"LNAM", b"\x00\x00\x00\x00"))))
            mast = sr(b"MAST", b"Pack.esp\x00")
            ln = struct.unpack_from("<I", base_b, 4)[0]
            out_b = bytearray(base_b[:24 + ln] + mast + base_b[24 + ln:])
            struct.pack_into("<I", out_b, 4, ln + len(mast))
            put(inact / "Addon.esp", out_b)
            ae([], compact.budget_compaction_projection(self.ctx, [entry]))
            (inact / "Addon.esp").unlink()
            ae([], compact.budget_compaction_projection(self.ctx, [entry, self.entry("PlannedPatch", requires=["Mod"], plugins=[])]))
        with po(modops, "requires_install", True):
            ae([], compact.budget_compaction_projection(self.ctx, [entry]))
        manual = self.mp('Manual')
        manual.mkdir()
        put(manual / "Manual.esp", plugin(b""))
        put(self.pf("modlist.txt"), "+Mod\n+Manual\n")
        put(self.pf("plugins.txt"), "*Pack.esp\n*Manual.esp\n")
        with_m = measure_plugin_budget(self.ctx, [entry])
        put(self.pf("plugins.txt"), "*Pack.esp\n")
        no_m = measure_plugin_budget(self.ctx, [entry])
        at(with_m["full"] == no_m["full"] + 1 and with_m["measured_full"] >= no_m["measured_full"] + 1)
        with self.assertRaisesRegex(modops.ModopsError, "post-CHT plugin capacity"):
            modops.post_cht_capacity_gate(self.ctx, lambda *a, **k: _jl(
                '{"schema":"modops.capacity.v1","over_capacity":true,"counts":{"full":255,"light":0}}'
            ))
        ae((255, False), (modops.load_json(self.pf("modops-capacity-post-cht.json"))["counts"]["full"],
                                        modops.post_cht_capacity_gate(self.ctx, lambda *a, **k: {"schema": "modops.capacity.v1", "over_capacity": False})["over_capacity"]))
        v_ent = _jl(
            '{"fileid":1,"plugins":["Long.esp"],"light":false,"variants":[{"name":"Full ESP","fileid":2},{"name":'
            '"SPID pluginless","fileid":3,"plugins":[],"light":true}]}'
        )
        chosen, chg = compact.prefer_pluginless_variant(v_ent)
        ae((True, 3, [], 1), (chg, chosen["fileid"], chosen["plugins"], v_ent["fileid"]))
        at(all(not compact.prefer_pluginless_variant({"fileid": 12, "plugins": ["Pack.esp"], "light": False, "variants": [{"fileid": 13, "name": n}]})[1]
                            for n in ("Kidnapping Overhaul", "Boss Fights", "Diesel Paint")))
        out_v, chg_v = compact.prefer_pluginless_variant(_jl(
            '{"fileid":12,"plugins":["Pack.esp"],"light":false,"variants":[{"fileid":13,"name":"SPID pluginless",'
            '"plugins":[]}]}'
        ))
        ae((True, None), (chg_v, out_v["light"]))

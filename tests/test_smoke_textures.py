"""Offline texture QA and exclude_files regression tests; synthetic MO2 only."""
import json, os, struct, tempfile, unittest, zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from fixture import FakeMO2, modops
import modops_textures as tx
from modops_textures import summary, texture_qa, texture_slots

def fake_bsa(folder, members):
    """Minimal validated SSE v105 BSA with named member rows; content not extracted."""
    directory, names = folder.replace("/", "\\").encode("utf-8") + b"\0", b"".join(m.encode("utf-8") + b"\0" for m in members)
    cursor, payload, records = 36 + 24 + 1 + len(directory) + 16 * len(members) + len(names), [b"file-content"] * len(members), []
    for blob in payload:
        records.append(struct.pack("<QII", 0, len(blob), cursor))
        cursor += len(blob)
    return struct.pack("<4s8I", b"BSA\0", 105, 36, 3, 1, len(members), 0, len(names), 0) + struct.pack("<QIIQ", 0, len(members), 0, 0) + bytes([len(directory)]) + directory + b"".join(records) + names + b"".join(payload)

length_prefixed = lambda value: struct.pack("<I", len(b := value.encode("cp1252") if isinstance(value, str) else value)) + b

def proper_nif_fixture(raw):
    """Upgrade historical synthetic bare DDS fixtures to real NiStrings."""
    if b"BSShaderTextureSet\0" in raw:
        rem = raw.partition(b"BSShaderTextureSet\0")[2]
        if len(rem) >= 4 and 1 <= int.from_bytes(rem[:4], "little") <= 16: return raw
    return b"".join(length_prefixed(p) if p.lower().endswith(b".dds") else p + b"\0" for p in raw.replace(b"\\0", b"\0").split(b"\0") if p)

class TextureSmoke(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
    def add(self, mod, mesh="meshes/clutter/bucket02b.nif", raw=None):
        path = self.mo2 / "mods" / mod / mesh
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(proper_nif_fixture(raw if raw is not None else b"BSShaderTextureSet\0textures\\clutter\\Bucket02.dds\0"))
        return self.entry(mod)
    def _put(self, mod, rel, data=b"x"):
        f = self.mo2 / "mods" / mod / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(data)
        return f
    def test_allowlists_and_exact_mod_mesh_matching(self):
        mesh, allowed = "meshes/photomode/fullscreen01.nif", b"textures\\screenshots\\screenshot_0.dds"
        r1 = texture_qa(self.ctx, [self.add("Photo Mode 3.0.4 1.7.99+", mesh=mesh, raw=allowed)])
        self.assertTrue((0, 0, 1, "ALLOWED", ["textures/screenshots/screenshot_0.dds"]) == (r1["missing_count"], r1["purple_count"], r1["allowed_count"], r1["rows"][0]["status"], r1["rows"][0]["textures"]) and "runtime-generated screenshot" in r1["rows"][0]["reason"])
        wrong = texture_qa(self.ctx, [self.add("Wrong Photo Mod", mesh=mesh, raw=allowed)])
        self.assertEqual((1, 0), (wrong["missing_count"], wrong["allowed_count"]))
        (self.mo2 / "mods" / "Wrong Photo Mod" / mesh).unlink()
        rep = texture_qa(self.ctx, [self.add("Photo Mode 3.0.4 1.7.99+", mesh=mesh, raw=allowed + b"\0textures\\screenshots\\unrelated_missing.dds")])
        self.assertEqual((1, 1, ["textures/screenshots/unrelated_missing.dds"]), (rep["allowed_count"], rep["missing_count"], next(r["textures"] for r in rep["rows"] if r["status"] == "MISSING_TEXTURE")))
        raw6 = b"BSShaderTextureSet\0" + b"\0".join(("textures\\clutter\\skyking\\" + p).encode("ascii") for p in ("potionliquid_g.dds", "potionliquid_n.dds", "potionliquidpink.dds", "skooma.dds", "skooma_em.dds", "skooma_n.dds")) + b"\0"
        r6 = texture_qa(self.ctx, [self.add("Emissive Gemstones 1.0 - Subtle", mesh="meshes/emissivegemstonesnothing.nif", raw=raw6)])
        self.assertEqual((0, 0, 6, 6, {"ALLOWED"}), (r6["missing_count"], r6["purple_count"], r6["allowed_count"], len(r6["rows"]), {r["status"] for r in r6["rows"]}))
    def test_ascii_pbr_priority_archive_ba2_and_elsopa(self):
        row = self.add("Sopa", raw=b"BSShaderTextureSet\0textures\\clutter\\Have.dds\0BSEffectShaderProperty\0textures\\clutter\\Gone_n.dds\0textures\\pbr\\Normal.dds\0")
        self._put("Sopa", "textures/clutter/have.DDS")
        self._put("Sopa", "textures/pbr/normal.dds")
        r = texture_qa(self.ctx, [row])
        self.assertEqual((1, 0, ["textures/clutter/gone_n.dds"], ["textures/clutter/gone_n.dds"]), (r["missing_count"], r["unverified_count"], r["rows"][0]["textures"], sorted({s["path"] for s in texture_slots(length_prefixed(b"textures\\clutter\\Gone_n.dds"))})))
        hi, low = self.add("Higher", raw=b"textures\\clutter\\Source.dds\0"), self.entry("Lower")
        self._put("Lower", "textures/clutter/SOURCE.dds", b"texture")
        (self.ctx.profile_dir / "modlist.txt").write_text("+Higher\n+Lower\n", encoding="utf-8")
        self.assertEqual(0, texture_qa(self.ctx, [hi, low])["missing_count"])
        (self.game / "Data" / "Skyrim - Textures.bsa").write_bytes(fake_bsa("textures/clutter", ["bucket02.dds"]))
        rep = texture_qa(self.ctx, [self.add("Shader", raw=b"textures\\clutter\\bucket02.dds\0")])
        self.assertEqual((0, []), (rep["missing_count"], rep["archive_unverified"]))
        r_act = self.add("Shader2", raw=b"textures\\clutter\\shiny.dds\\0")
        r_act["plugins"] = ["Shader.esp"]
        (self.mo2 / "mods" / "Shader2" / "Shader.bsa").write_bytes(fake_bsa("textures/clutter", ["shiny.dds"]))
        for ptxt, exp in (("Shader.esp\n", 1), ("*Shader.esp\n", 0)):
            (self.ctx.profile_dir / "plugins.txt").write_text(ptxt, encoding="utf-8")
            self.assertEqual(exp, texture_qa(self.ctx, [r_act])["missing_count"])
        row2, alien = self.add("Shader3", raw=b"textures\\clutter\\unknown.dds\0"), self.mo2 / "mods" / "Shader3" / "Alien.ba2"
        alien.write_bytes(b"BTDX" + bytes(50))
        r1 = texture_qa(self.ctx, [row2])
        self.assertEqual((0, 1, "BA2_UNVERIFIED"), (r1["missing_count"], r1["unverified_count"], r1["archive_unverified"][0]["reason"]))
        alien.unlink()
        (self.game / "Data" / "Broken.bsa").write_bytes(b"bad")
        r2 = texture_qa(self.ctx, [row2])
        self.assertEqual((1, "UNVERIFIED"), (r2["unverified_count"], r2["rows"][0]["status"]))
        self.setUp()
        el = self.add("ElSopa - High Quality Buckets SE 1.1", raw=b"textures\\clutter\\Bucket02.dds\0textures\\clutter\\Bucket02_n.dds\0")
        (self.game / "Data" / "Skyrim - Meshes.bsa").write_bytes(fake_bsa("meshes/clutter", ["bucket02b.nif"]))
        rep2 = texture_qa(self.ctx, [el])
        self.assertTrue((rep2["missing_count"], rep2["rows"][0]["textures"], rep2["rows"][0]["vanilla_mesh"], rep2["rows"][0]["severity"]) == (1, ["textures/clutter/bucket02.dds", "textures/clutter/bucket02_n.dds"], "meshes/clutter/bucket02b.nif", "PURPLE") and "exclude_files" in rep2["rows"][0]["suggestion"] and "[textures] purple 1" in summary(rep2))
    def test_time_budget_winner_overwrite_and_slot_detection(self):
        high, mid, low = self.add("High", raw=b"textures\\clutter\\missing.dds"), self.add("Mid", mesh="meshes/clutter/mid.nif", raw=b"textures\\clutter\\fine.dds"), self.add("Low", mesh="meshes/clutter/low.nif", raw=b"textures\\clutter\\other.dds")
        (self.ctx.profile_dir / "modlist.txt").write_text("+High\n+Mid\n+Low\n", encoding="utf-8")
        clock, orig = {"value": 0.0}, tx.texture_slots
        with mock.patch.object(tx, "texture_slots", side_effect=lambda raw: (res := orig(raw), clock.__setitem__("value", 11.0), res)[0]), mock.patch("builtins.print") as pr:
            rep = texture_qa(self.ctx, [high, mid, low], budget_seconds=10, clock=lambda: clock["value"], progress_every=1)
        self.assertTrue((rep["status"], rep["scanned_meshes"], rep["rows"][0]["mod"], rep["mods_not_reached"]) == ("PARTIAL_TIME_LIMIT", 1, "High", ["Low", "Mid"]) and pr.call_count >= 1)
        early = texture_qa(self.ctx, [high], budget_seconds=0)
        self.assertTrue(early["status"] == "PARTIAL_TIME_LIMIT" and "High" in early["mods_not_reached"])
        self.setUp()
        lower, upper = self.add("Low", raw=b"textures\\clutter\\low_missing.dds\0"), self.add("High", raw=b"textures\\clutter\\high_missing.dds\0")
        (self.ctx.profile_dir / "modlist.txt").write_text("+High\n+Low\n", encoding="utf-8")
        r = texture_qa(self.ctx, [lower, upper])
        self.assertEqual((1, 1, 1, ["High"], ["textures/clutter/high_missing.dds"]), (r["winner_count"], r["loser_count"], r["scanned_meshes"], [x["mod"] for x in r["rows"]], r["rows"][0]["textures"]))
        ov = self.mo2 / "overwrite" / "meshes" / "clutter" / "bucket02b.nif"
        ov.parent.mkdir(parents=True)
        ov.write_bytes(length_prefixed(b"textures\\clutter\\overwrite_n.dds"))
        lat = texture_qa(self.ctx, [lower, upper])
        self.assertEqual(("OVERWRITE", "DEGRADED", False), (lat["rows"][0]["mod"], lat["rows"][0]["severity"], "suggestion" in lat["rows"][0]))
        self.setUp()
        nif = lambda slots: b"BSShaderTextureSet\0" + struct.pack("<I", len(slots)) + b"".join(struct.pack("<I", len(s)) + s for s in slots)
        dn = nif([b"textures\\clutter\\bucket_n.dds", b"textures\\clutter\\missing_normal.dds"])
        slots = texture_slots(dn)
        self.assertTrue([r["slot"] for r in slots] == [0, 1] and all(r["method"] == "NISTRING" for r in slots))
        entry = self.add("Slots", raw=dn)
        self.assertEqual("PURPLE", texture_qa(self.ctx, [entry])["rows"][0]["severity"])
        (self.mo2 / "mods" / "Slots" / "meshes" / "clutter" / "bucket02b.nif").write_bytes(nif([b"", b"textures\\clutter\\only_n.dds"]))
        sec = texture_qa(self.ctx, [entry])
        self.assertEqual(("DEGRADED", [1]), (sec["rows"][0]["severity"], [s["slot"] for s in sec["rows"][0]["texture_details"]]))
        fuzzy = texture_slots(length_prefixed(b"textures\\KS Hairdo's\\Hair&curl_n.dds"))
        self.assertEqual((["textures/ks hairdo's/hair&curl_n.dds"], "LENGTH_PREFIXED"), ([r["path"] for r in fuzzy], fuzzy[0]["method"]))
        for i, (mesh, reason) in enumerate((("meshes/dyndolod/lod/templ.nif", "LOD_RESOURCE"), ("meshes/enderal/lod/build.nif", "LOD_RESOURCE"), ("meshes/lod/rocks/a.nif", "LOD_RESOURCE"), ("meshes/calientetools/bodyslide/shapedata/shape.nif", "BODYSLIDE_SHAPE_DATA"), ("meshes/creationclub/Asvsse001/refit.nif", "CREATION_CLUB_NOT_ACTIVE"), ("meshes/shadertests/debug.nif", "SHADER_TEST"), ("meshes/_pgpatcher_dups/original.nif", "PGPATCHER_DUPLICATE"))):
            with self.subTest(mesh=mesh):
                res = texture_qa(self.ctx, [self.add(f"Resource{i}", mesh=mesh, raw=b"textures\\clutter\\missing.dds")])
                self.assertEqual(("UNREACHABLE", reason, False), (res["rows"][0]["severity"], res["rows"][0]["unreachable_reason"], "suggestion" in res["rows"][0]))
        cc = self.add("ActiveCC", mesh="meshes/creationclub/Asvsse001/refit.nif", raw=b"textures\\clutter\\missing.dds")
        (self.ctx.profile_dir / "plugins.txt").write_text("*ccAsvsse001.esm\n", encoding="utf-8")
        self.assertEqual("PURPLE", texture_qa(self.ctx, [cc])["rows"][0]["severity"])
    def test_pgpatcher_source_provenance_and_allowlist(self):
        base, gen = self.add("Original", raw=b"textures\\clutter\\one.dds"), self.add("PGPatcher Output", raw=b"textures\\clutter\\two.dds")
        (self.ctx.profile_dir / "modlist.txt").write_text("+PGPatcher Output\n+Original\n", encoding="utf-8")
        r = texture_qa(self.ctx, [base, gen])
        self.assertEqual(("PGPatcher Output", "Original", False), (r["rows"][0]["mod"], r["rows"][0]["source_mod"], "suggestion" in r["rows"][0]))
        self.setUp()
        mesh, raw, photo = "meshes/photomode/fullscreen01.nif", b"textures\\screenshots\\screenshot_0.dds", "Photo Mode 3.0.4 1.7.99+"
        gen2, src = self.add("PGPatcher Output", mesh=mesh, raw=raw), self.entry(photo, plugins=["PhotoMode.esp"])
        (self.ctx.profile_dir / "modlist.txt").write_text(f"+PGPatcher Output\n+{photo}\n", encoding="utf-8")
        folder = self.mo2 / "mods" / photo
        self._put(photo, "PhotoMode.bsa", fake_bsa("meshes/photomode", ["fullscreen01.nif"]))
        (self.ctx.profile_dir / "plugins.txt").write_text("*PhotoMode.esp\n", encoding="utf-8")
        bsa = texture_qa(self.ctx, [gen2, src])
        self.assertEqual((1, 0, photo), (bsa["allowed_count"], bsa["purple_count"], bsa["rows"][0]["source_mod"]))
        (folder / "PhotoMode.bsa").unlink()
        self.add(photo, mesh=mesh, raw=raw)
        self.assertEqual((1, 0), (lambda r: (r["allowed_count"], r["purple_count"]))(texture_qa(self.ctx, [gen2, src])))
        self.add(photo, mesh=mesh, raw=b"textures\\screenshots\\fixed.dds")
        self.assertEqual((0, 1), (lambda r: (r["allowed_count"], r["purple_count"]))(texture_qa(self.ctx, [gen2, src])))
        self.add(photo, mesh=mesh, raw=raw)
        self.add("PGPatcher Output", mesh=mesh, raw=b"textures\\screenshots\\unlisted.dds")
        self.assertEqual(1, texture_qa(self.ctx, [gen2, src])["purple_count"])
        self.setUp()
        gen3 = self.add("PGPatcher Output", mesh="meshes/zz/one.nif", raw=b"textures\\clutter\\missing.dds")
        for n in ("Alpha", "Zed"): self._put(n, f"{n}.bsa", fake_bsa("meshes/zz", ["one.nif"]))
        (self.ctx.profile_dir / "modlist.txt").write_text("+PGPatcher Output\n+Zed\n+Alpha\n", encoding="utf-8")
        (self.ctx.profile_dir / "plugins.txt").write_text("*Alpha.esp\n*Zed.esp\n", encoding="utf-8")
        self.assertEqual("Zed", texture_qa(self.ctx, [gen3, self.entry("Alpha", plugins=["Alpha.esp"]), self.entry("Zed", plugins=["Zed.esp"])])["rows"][0]["source_mod"])
        self.setUp()
        row = next(r for r in json.loads((Path(__file__).resolve().parents[1] / "config" / "texture-qa-allowlist.json").read_text(encoding="utf-8"))["entries"] if r["mod"].startswith("Shirley"))
        raw_s = row["texture"].replace("/", "\\").encode()
        (self.ctx.profile_dir / "modlist.txt").write_text("+PGPatcher Output\n+Unrelated Mod\n", encoding="utf-8")
        res_s = texture_qa(self.ctx, [self.add("PGPatcher Output", mesh=row["mesh"], raw=raw_s), self.add("Unrelated Mod", mesh=row["mesh"], raw=raw_s)])
        self.assertEqual((0, 1), (res_s["allowed_count"], res_s["purple_count"]))
    def test_go_advisory_and_exclusions_lifecycle(self):
        base = self.add("Broken")
        for label, prep, etype in (("game-none", lambda: setattr(self.ctx, "game", None), "ValueError"), ("bsa-throws", lambda: (self.game / "Data" / "Broken.bsa").write_bytes(b"header"), "RuntimeError"), ("non-utf8-plugins", lambda: (self.ctx.profile_dir / "plugins.txt").write_bytes(b"\x81\x8d\x8f\x90\x9d"), "ValueError")):
            with self.subTest(label=label):
                self.ctx.game = self.game
                (self.game / "Data" / "Broken.bsa").unlink(missing_ok=True)
                (self.ctx.profile_dir / "plugins.txt").unlink(missing_ok=True)
                prep()
                with mock.patch.object(tx, "bsa_inventory", **({"side_effect": RuntimeError("synthetic BSA failure")} if label == "bsa-throws" else {})), mock.patch("builtins.print") as pr: rep = modops.run_texture_qa(self.ctx, [base])
                self.assertTrue((rep["status"], rep["error_type"], json.loads((self.ctx.profile_dir / "modops-textures.json").read_text(encoding="utf-8"))["status"]) == ("ERROR", etype, "ERROR") and any("[textures] QA skipped:" in str(c) for c in pr.call_args_list))
        self.ctx.game = self.game
        (self.game / "Data" / "Broken.bsa").unlink(missing_ok=True)
        (self.ctx.profile_dir / "plugins.txt").unlink(missing_ok=True)
        with mock.patch.object(modops, "write_json", side_effect=OSError("profile is read only")): self.assertEqual("ERROR", modops.run_texture_qa(self.ctx, [base])["status"])
        self.setUp()
        entry = self.entry("Assets", kind="direct", plugins=["Main.esp"], required_files=["meshes/mandatory.nif"])
        for forbidden in ("main.ESP", "meshes/mandatory.nif", "archive.bsa", "container.BA2",
                          "Data/Engine.dll", "scripts/foo.pex", "anything.esm", "extra.esl"):
            with self.subTest(path=forbidden):
                entry["exclude_files"] = [forbidden]
                with self.assertRaisesRegex(modops.ModopsError, "INVALID_EXCLUDE_FILES"): modops.normalized_exclusions(entry)
        entry["exclude_files"] = ["meshes/optional.nif", "optional.esp"]
        self.assertEqual(entry["exclude_files"], modops.normalized_exclusions(entry))
        with mock.patch.object(Path, "rglob", side_effect=AssertionError("unexpected scan")): self.assertEqual([], modops._remove_excluded_files(self.base, {"exclude_files": []}))
        arch = self.base / "assets.zip"
        with zipfile.ZipFile(arch, "w") as z: z.writestr("Data/meshes/clutter/bucket02b.nif", b"bad"), z.writestr("Data/meshes/clutter/bucket01.nif", b"good")
        row = self.entry("Buckets", kind="direct", archive=arch.name)
        self.assertTrue(modops.install_one(self.ctx, row, arch) and not modops.requires_install(self.ctx, row))
        row["exclude_files"] = ["MESHES/clutter/bucket02b.nif"]
        self.assertTrue(modops.requires_install(self.ctx, row))
        modops.install_one(self.ctx, row, arch, replace=True)
        folder = self.mo2 / "mods" / "Buckets"
        self.assertTrue(not (folder / "meshes/clutter/bucket02b.nif").exists() and (folder / "meshes/clutter/bucket01.nif").exists() and not modops.requires_install(self.ctx, row) and modops.installed_meta(self.ctx, row)["excluded"] == row["exclude_files"])
        (folder / "meshes" / "clutter" / "Bucket02B.NIF").write_bytes(b"returned by owner")
        with mock.patch("builtins.print") as pr: self.assertTrue(modops.requires_install(self.ctx, row))
        self.assertTrue(any("excluded loose asset returned" in str(c) for c in pr.call_args_list))
        (folder / "meshes" / "clutter" / "Bucket02B.NIF").unlink()
        row["required_files"] = ["meshes/clutter/bucket02b.nif"]
        with self.assertRaisesRegex(modops.ModopsError, "INVALID_EXCLUDE_FILES"): modops.missing_payload(folder, row)
        row["required_files"], row["exclude_files"] = [], []
        self.assertTrue(modops.requires_install(self.ctx, row))
        for val in (["../bad.nif"], ["/rooted.nif"], ["C:/bad.nif"], ["sub\\bad.nif"]):
            with self.subTest(value=val):
                row["exclude_files"] = val
                with self.assertRaises(modops.ModopsError): modops.install_one(self.ctx, row, arch, replace=True)
                self.assertTrue((folder / "meshes/clutter/bucket01.nif").is_file())
        row["exclude_files"] = ["meshes/clutter/absent.nif"]
        with mock.patch("builtins.print") as logger: modops.install_one(self.ctx, row, arch, replace=True)
        self.assertTrue(any("EXCLUDE_FILE_NOT_IN_ARCHIVE" in str(c) for c in logger.call_args_list) and not modops.requires_install(self.ctx, row) and (folder / "meshes/clutter/bucket01.nif").is_file() and modops.installed_meta(self.ctx, row)["excluded"] == row["exclude_files"])
        row["exclude_files"] = ["meshes/clutter/Bucket01.nif", "meshes/C LUTTER/bucket01.nif"]
        modops.install_one(self.ctx, row, arch, replace=True)
        self.assertTrue(not (folder / "meshes/clutter/bucket01.nif").exists() and not modops.requires_install(self.ctx, row))
        row["exclude_files"] = ["meshes/clutter/bucket02b.nif"]
        self.assertTrue(modops.requires_install(self.ctx, row))
    def test_a_model_that_no_plugin_places_is_unused_and_a_placed_one_is_purple(self):
        from _helpers import group, plugin_bytes, record, sub, z
        model = lambda name, packed=False: record("STAT", 0x800, [sub("EDID", z("G")), sub("MODL", z(name))], compress=packed)
        grass = lambda sown: [group("GRAS", record("GRAS", 0x800, [sub("MODL", z("lib\\fern_1.nif"))])), group("LTEX", record("LTEX", 0x801, [sub("GNAM", struct.pack("<I", 0x800 + sown))]))]
        shapes = {"placed": ([group("STAT", model("Lib\\Fern_1.NIF"))], None, "PURPLE"), "packed": ([group("STAT", model("lib\\fern_1.nif", True))], None, "PURPLE"), "with folder": ([group("STAT", record("STAT", 0x800, [sub("MODL", z("meshes\\lib\\fern_0.nif"))]))], None, "PURPLE"),
                  "setting": ([group("STAT", model("other.nif"))], b'{"model": "lib\\\\fern_1.nif"}', "PURPLE"), "unused": ([group("STAT", model("other.nif"))], b"{}", "UNREACHABLE"), "unreadable plugin": (None, None, "PURPLE"),
                  "grass on some ground": (grass(0), None, "PURPLE"), "grass that no ground carries": (grass(9), None, "UNREACHABLE")}
        for name, (groups, setting, want) in shapes.items():
            with self.subTest(name=name):
                self.setUp()
                row = {**self.add("Library", mesh="meshes/lib/fern_1.nif", raw=b"textures\\lib\\fern.dds"), "plugins": ["Grass.esp"]}
                self._put("Library", "Grass.esp", b"TES4" if groups is None else plugin_bytes(groups))
                if setting is not None: self._put("Library", "SKSE/Plugins/x.json", setting)
                self.profile_files(modlist="+Library\n", plugins="*Grass.esp\n")
                self.assertEqual(want, texture_qa(self.ctx, [row])["rows"][0]["severity"])
    def test_a_misplaced_texture_is_copied_and_a_rest_of_two_models_turns_plain(self):
        rows = [self.add("Tiger", mesh=f"meshes/cats/m{n}.nif", raw=b"textures\\cats\\fur.dds" if n > 2 else (b"textures\\actors\\Tiger\\tail.dds", b"textures\\lost\\gem.dds\0textures\\lost\\gem_n.dds", b"textures\\cats\\fur.dds")[n]) for n in range(12)][:1]
        for rel, data in (("textures/cats/fur.dds", b"fur"), ("textures/Stock/Tiger/Tail.dds", b"tiger"), ("textures/Stock/White/Tail.dds", b"white"), ("textures/ACTORS/eye.dds", b"eye"), (".modops-install.json", b"{}")): self._put("Tiger", rel, data)
        self.profile_files(modlist="+Tiger\n", plugins="")
        before, at = texture_qa(self.ctx, rows), self.mo2 / "mods/Tiger/textures"
        with mock.patch("builtins.print"): self.assertEqual(["Tiger"], modops.repair_textures(self.ctx, before))
        self.assertEqual((2, 0, b"tiger", b"DDS "), (before["purple_count"], texture_qa(self.ctx, rows)["purple_count"], (at / "actors/Tiger/tail.dds").read_bytes(), (at / "lost/gem.dds").read_bytes()[:4]))
        self.assertEqual([], modops.repair_textures(self.ctx, before))  # nothing is written twice
        many = {"rows": [{"severity": "PURPLE", "mod": m, "mesh": f"meshes/x{n}.nif", "textures": [f"textures/gone/{n}.dds"]} for n in range(3) for m in ("Tiger", "By hand")]}
        self.assertEqual([], modops.repair_textures(self.ctx, many))  # three models: the mod is broken; and a mod this program did not install is never touched
    def test_bsa_packed_refit_is_an_orphan_only_when_its_archive_is_generated(self):
        for packer, want in (("BodySlide Output", ("UNREACHABLE", "GENERATED_REFIT_ORPHAN")), ("Real Armour", ("PURPLE", None))):
            with self.subTest(packer=packer):
                self.setUp()
                rows = [self.add("BodySlide Output", mesh="meshes/armor/kon/refit.nif", raw=b"textures\\armor\\kon\\missing.dds"), {**self.entry(packer), "plugins": ["Pack.esp"]}]
                for rel, data in (("Pack.bsa", fake_bsa("meshes/armor/kon", ["refit.nif"])), ("Pack.esp", b"TES4")): self._put(packer, rel, data)
                self.profile_files(modlist="".join(f"+{n}\n" for n in sorted({r["name"] for r in rows})), plugins="*Pack.esp\n")
                row, = texture_qa(self.ctx, rows[packer == "BodySlide Output":])["rows"]
                self.assertEqual(want, (row["severity"], row.get("unreachable_reason")))
    def test_n1_unreadable_shader_cache_and_generated_manifest(self):
        entry, folder = self.entry("ACL", kind="nexus", exclude_files=["meshes/optional.nif"]), self.mo2 / "mods" / "ACL"
        folder.mkdir(parents=True)
        modops.write_json(folder / ".modops-install.json", {"excluded": entry["exclude_files"], "fileid": entry.get("fileid")})
        orig = Path.iterdir
        with mock.patch.object(Path, "iterdir", new=lambda p: (_ for _ in ()).throw(PermissionError("synthetic file lock")) if p == folder else orig(p)), mock.patch("builtins.print") as log:
            self.assertTrue(modops.requires_install(self.ctx, entry) and modops.requires_install(self.ctx, entry))
        details = [str(c) for c in log.call_args_list]
        self.assertTrue(any("PermissionError: synthetic file lock" in d for d in details) and sum("excluded loose asset returned" in d for d in details) == 1)
        self.setUp()
        table = lambda *ps: struct.pack("<I", len(ps)) + b"".join(length_prefixed(p) for p in ps)
        r_two = self.add("MultiShape", mesh="meshes/armor/two-shapes.nif", raw=b"BSShaderTextureSet\0" + table("textures/clutter/existing.dds", "textures/clutter/existing_n.dds") + b"NiTriShape\0" + table("textures/armor/missing_second.dds", "textures/armor/existing_n.dds"))
        for rel in ("textures/clutter/existing.dds", "textures/clutter/existing_n.dds", "textures/armor/existing_n.dds"): self._put("MultiShape", rel, b"fixture")
        rep1 = texture_qa(self.ctx, [r_two])
        self.assertTrue((rep1["missing_count"], rep1["rows"][0]["textures"], rep1["rows"][0]["severity"], rep1["rows"][0]["texture_details"][0]["slot"], rep1["rows"][0]["method"]) == (1, ["textures/armor/missing_second.dds"], "PURPLE", 0, "NISTRING") and rep1["rows"][0]["texture_details"][0]["texture_set"] > 0)
        r_eff = self.add("Effect", mesh="meshes/effects/special.nif", raw=b"BSEffectShaderProperty\0textures\\effects\\shimmer.dds\0textures\\effects\\shimmer_n.dds\0")
        self._put("Effect", "textures/effects/shimmer.dds", b"fixture")
        rep2 = texture_qa(self.ctx, [r_eff])
        self.assertEqual((1, "DEGRADED", ["textures/effects/shimmer_n.dds"], "LENGTH_PREFIXED"), (rep2["missing_count"], rep2["rows"][0]["severity"], rep2["rows"][0]["textures"], rep2["rows"][0]["method"]))
        first, second, missing = "c:/program files (x86)/steam/steamapps/common/skyrim special edition/data/textures/armor/existing.dds", "textures/d:/game launchers/bethesda/data/textures/armor/second_existing.dds", "d:/game launchers/bethesda/data/textures/armor/still_missing.dds"
        r_abs = self.add("Absolute", raw=b"BSEffectShaderProperty\0" + first.encode() + b"\0" + second.encode() + b"\0")
        for rel in ("textures/armor/existing.dds", "textures/armor/second_existing.dds"): self._put("Absolute", rel, b"file")
        self.assertEqual(0, texture_qa(self.ctx, [r_abs])["missing_count"])
        (self.mo2 / "mods/Absolute/meshes/clutter/bucket02b.nif").write_bytes(proper_nif_fixture(b"BSEffectShaderProperty\0" + first.encode() + b"\0" + missing.encode() + b"\0"))
        rep3 = texture_qa(self.ctx, [r_abs])
        self.assertTrue(rep3["missing_count"] == 1 and rep3["rows"][0]["textures"] == ["textures/armor/still_missing.dds"] and "PATH_ABSOLUTE" in rep3["rows"][0]["note"] and any(i.get("absolute") for i in rep3["rows"][0]["texture_details"]))
        self.assertEqual(([], [], ["textures/effects/valid.dds"]), (texture_slots(b"garbage.dds\0"), texture_slots(b"textures/d9\x91\xb6b\xf7.dds\0"), [i["path"] for i in texture_slots(length_prefixed(b"textures\\effects\\valid.dds"))]))
        full = b"textures\\!_rudy_misc\\candle02.dds"
        nif_r = b"BSShaderTextureSet\0" + struct.pack("<I", 1) + length_prefixed(full)
        self._put("Rudy", "textures/!_rudy_misc/candle02.dds", b"present")
        r_ru = texture_qa(self.ctx, [self.add("Rudy", mesh="meshes/clutter/luxlantern.nif", raw=nif_r)])
        self.assertEqual((0, []), (r_ru["missing_count"], r_ru["rows"]))
        slots_r = texture_slots(nif_r + b"BSEffectShaderProperty\0" + length_prefixed(full))
        self.assertEqual((["textures/!_rudy_misc/candle02.dds"], "NISTRING"), ([i["path"] for i in slots_r], slots_r[0]["method"]))
        eff = b"BSEffectShaderProperty\0" + length_prefixed(b"textures\\effects\\!#spark.dds")
        self.assertEqual((["textures/effects/!#spark.dds"], "LENGTH_PREFIXED"), ([i["path"] for i in texture_slots(eff)], texture_slots(eff)[0]["method"]))
        raw_h = b"NiNode\x00" + length_prefixed(b"foo.dds") + b"BSShaderTextureSet\x00" + struct.pack("<I", 1) + length_prefixed(b"textures\\x\\foo.dds")
        self.assertEqual((["textures/x/foo.dds"], ["NISTRING"], []), ([i["path"] for i in texture_slots(raw_h)], [i["method"] for i in texture_slots(raw_h)], texture_slots(length_prefixed(b"foo.dds"))))
        self._put("Books", "textures/x/foo.dds", b"present")
        self.assertEqual("COMPLETE", texture_qa(self.ctx, [self.add("Books", mesh="meshes/clutter/apobookstack.nif", raw=raw_h)])["status"])
        raw_m = b"NiNode\x00" + length_prefixed(b"mountainslab01.dds") + b"BSShaderTextureSet\x00" + struct.pack("<I", 1) + length_prefixed(b"textures\\pbr\\landscape\\mountains\\mountainslab02.dds")
        self.assertEqual(["textures/pbr/landscape/mountains/mountainslab02.dds"], [i["path"] for i in texture_slots(raw_m)])
        self._put("PGPatcher Output", "textures/pbr/landscape/mountains/mountainslab02.dds", b"real NISTRING slot")
        self.assertEqual(0, texture_qa(self.ctx, [self.add("PGPatcher Output", raw=raw_m)])["purple_count"])
        self.setUp()
        row, mesh = self.add("Cached", mesh="meshes/props/sample.nif", raw=b"textures\\objects\\missing.dds"), self.mo2 / "mods/Cached/meshes/props/sample.nif"
        with tempfile.TemporaryDirectory(prefix="tex-cache-") as d:
            cache = Path(d) / "modops-textures-cache.json"
            with mock.patch.object(tx, "texture_slots", wraps=tx.texture_slots) as wrapped:
                first = texture_qa(self.ctx, [row], cache_path=cache)
                saved = json.loads(cache.read_text(encoding="utf-8"))
                self.assertEqual((0, 1, 1, tx.CACHE_SCHEMA, tx.PARSER_VERSION, 1), (first["cache_hits"], first["cache_misses"], wrapped.call_count, saved["schema"], saved["parser_version"], len(saved["items"])))
                second = texture_qa(self.ctx, [row], cache_path=cache)
                self.assertEqual((1, 0, 1, first["rows"]), (second["cache_hits"], second["cache_misses"], wrapped.call_count, second["rows"]))
                old = mesh.stat()
                mesh.write_bytes(length_prefixed(b"textures\\objects\\changed.dds"))
                os.utime(mesh, ns=(old.st_atime_ns, old.st_mtime_ns + 2_000_000_000))
                third = texture_qa(self.ctx, [row], cache_path=cache)
                self.assertEqual((1, 2, ["textures/objects/changed.dds"]), (third["cache_misses"], wrapped.call_count, third["rows"][0]["textures"]))
                cache.write_text("{broken json", encoding="utf-8")
                self.assertEqual((1, 3), (texture_qa(self.ctx, [row], cache_path=cache)["cache_misses"], wrapped.call_count))
                saved["parser_version"] = -1
                cache.write_text(json.dumps(saved), encoding="utf-8")
                self.assertEqual((1, 4), (texture_qa(self.ctx, [row], cache_path=cache)["cache_misses"], wrapped.call_count))
        ro, target = self.add("ReadOnlyProbe"), self.ctx.profile_dir / "modops-textures-cache.json"
        target.unlink(missing_ok=True)
        with mock.patch.object(modops, "write_json", side_effect=AssertionError("unexpected cache write")):
            rep_ro = texture_qa(SimpleNamespace(mo2=self.ctx.mo2, game=self.ctx.game, profile_dir=self.ctx.profile_dir, profile=self.ctx.profile), [ro])
        self.assertEqual(("COMPLETE", "READ_ONLY", False), (rep_ro["status"], rep_ro["cache_status"], target.exists()))
        m_van = "meshes/armor/vanilla/refit.nif"
        (self.game / "Data/Skyrim - Meshes.bsa").write_bytes(fake_bsa("meshes/armor/vanilla", ["refit.nif"]))
        (self.game / "Data/Skyrim - Textures.bsa").write_bytes(fake_bsa("textures/armor/vanilla", ["present.dds"]))
        rep_v = texture_qa(self.ctx, [self.add("BodySlide Output", mesh=m_van, raw=b"textures\\armor\\vanilla\\missing.dds")])
        self.assertTrue((rep_v["missing_count"], rep_v["rows"][0]["severity"], rep_v["rows"][0]["vanilla_mesh"]) == (1, "PURPLE", m_van) and "unreachable_reason" not in rep_v["rows"][0] and "exclude_files" in rep_v["rows"][0]["suggestion"])
        self.setUp()
        m_ref = "meshes/armor/knightsofthenine/refit.nif"
        r_bs = self.add("BodySlide Output", mesh=m_ref, raw=b"textures\\armor\\knightsofthenine\\missing.dds")
        rep_o = texture_qa(self.ctx, [r_bs])
        self.assertEqual(("UNREACHABLE", "GENERATED_REFIT_ORPHAN", False), (rep_o["rows"][0]["severity"], rep_o["rows"][0]["unreachable_reason"], "suggestion" in rep_o["rows"][0]))
        parent = self.add("Installed Armour", mesh=m_ref, raw=b"textures\\armor\\knightsofthenine\\provided.dds")
        self._put("Installed Armour", "textures/armor/knightsofthenine/provided.dds", b"installed parent texture")
        (self.ctx.profile_dir / "modlist.txt").write_text("+BodySlide Output\n+Installed Armour\n", encoding="utf-8")
        self.assertEqual("PURPLE", texture_qa(self.ctx, [r_bs, parent])["rows"][0]["severity"])
        r_src = self.add("A Source Mod With Refits", mesh=m_ref, raw=b"textures\\armor\\missing.dds")
        for val, exp in ((False, "PURPLE"), (True, "UNREACHABLE")):
            r_src["generated_output"] = val
            self.assertEqual(exp, texture_qa(self.ctx, [r_src])["rows"][0]["severity"])
        r_src.pop("generated_output")
        self.assertEqual("GENERATED_REFIT_ORPHAN", texture_qa(self.ctx, [r_src])["rows"][0]["unreachable_reason"])
        flagged = {row["name"] for row in modops.load_json(modops.ROOT / "config" / "modlist-catalog.json")["entries"] if row.get("generated_output") is True}
        expected = {"BodySlide Output", "HIMBO Creation Club Refits", "HIMBO BG-DG-DB Refits", "PGPatcher Output", "DynDOLOD Output - E115", "EasyNPC Output", "TexGen Output - E114", "xLODGen Terrain Output - E113", "Pandora Output", "ModOps - MCM Presets", "ModOps - CHT Fill"}
        self.assertTrue(expected <= flagged, sorted(expected - flagged))

"""Offline texture QA and exclude_files regression tests; synthetic MO2 only."""
import io
import json
import struct
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from fixture import FakeMO2, modops
from modops_textures import texture_qa, texture_strings, summary


def fake_bsa(folder, members):
    """Minimal validated SSE v105 BSA with named member rows; content not extracted."""
    directory = folder.replace("/", "\\").encode("utf-8") + b"\0"
    names = b"".join(name.encode("utf-8") + b"\0" for name in members)
    start = 36 + 24 + 1 + len(directory)
    first_blob = start + 16 * len(members) + len(names)
    payload = [b"file-content"] * len(members)
    cursor = first_blob
    records = []
    for blob in payload:
        records.append(struct.pack("<QII", 0, len(blob), cursor))
        cursor += len(blob)
    return (struct.pack("<4s8I", b"BSA\0", 105, 36, 3,
                        1, len(members), 0, len(names), 0) +
            struct.pack("<QIIQ", 0, len(members), 0, 0) +
            bytes([len(directory)]) + directory + b"".join(records) +
            names + b"".join(payload))


def length_prefixed(value):
    """Genuine NIF NiString/effect string: uint32 byte count + DDS bytes."""
    if isinstance(value, str):
        value = value.encode("cp1252")
    return struct.pack("<I", len(value)) + value


def proper_nif_fixture(raw):
    """Upgrade historical synthetic bare DDS fixtures to real NiStrings.

    Tests for structurally valid multi-slot tables are intentionally unchanged.
    No production fallback is introduced for invalid unprefixed test strings.
    """
    if b"BSShaderTextureSet\0" in raw:
        remainder = raw.partition(b"BSShaderTextureSet\0")[2]
        if len(remainder) >= 4 and 1 <= int.from_bytes(remainder[:4], "little") <= 16:
            return raw
    raw = raw.replace(b"\\0", b"\0")
    chunks = []
    for piece in raw.split(b"\0"):
        if not piece:
            continue
        if piece.lower().endswith(b".dds"):
            chunks.append(length_prefixed(piece))
        else:
            chunks.append(piece + b"\0")
    return b"".join(chunks)


class TextureSmoke(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)

    def add(self, mod, mesh="meshes/clutter/bucket02b.nif", raw=None):
        folder = self.mo2 / "mods" / mod
        path = folder / mesh
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(proper_nif_fixture(
            raw if raw is not None else
            b"BSShaderTextureSet\0textures\\clutter\\Bucket02.dds\0"))
        return self.entry(mod)

    def test_exact_photo_mode_runtime_texture_is_allowed(self):
        mesh = "meshes/photomode/fullscreen01.nif"
        raw = b"textures\\screenshots\\screenshot_0.dds"
        row = self.add("Photo Mode 3.0.4 1.7.99+", mesh=mesh, raw=raw)
        result = texture_qa(self.ctx, [row])
        self.assertEqual(0, result["missing_count"])
        self.assertEqual(0, result["purple_count"])
        self.assertEqual(1, result["allowed_count"])
        self.assertEqual("ALLOWED", result["rows"][0]["status"])
        self.assertIn("runtime-generated screenshot", result["rows"][0]["reason"])
        self.assertEqual(["textures/screenshots/screenshot_0.dds"],
                         result["rows"][0]["textures"])

    def test_exact_dummy_mesh_six_textures_are_allowed(self):
        owner = "Emissive Gemstones 1.0 - Subtle"
        mesh = "meshes/emissivegemstonesnothing.nif"
        paths = (
            "potionliquid_g.dds", "potionliquid_n.dds",
            "potionliquidpink.dds", "skooma.dds", "skooma_em.dds",
            "skooma_n.dds",
        )
        raw = b"BSShaderTextureSet\0" + b"\0".join(
            ("textures\\clutter\\skyking\\" + path).encode("ascii")
            for path in paths) + b"\0"
        row = self.add(owner, mesh=mesh, raw=raw)
        result = texture_qa(self.ctx, [row])
        self.assertEqual(0, result["missing_count"])
        self.assertEqual(0, result["purple_count"])
        self.assertEqual(6, result["allowed_count"], result)
        self.assertEqual(6, len(result["rows"]))
        self.assertEqual({"ALLOWED"}, {r["status"] for r in result["rows"]})

    def test_texture_allowlist_requires_exact_mod_mesh_and_texture(self):
        allowed = b"textures\\screenshots\\screenshot_0.dds"
        other = b"textures\\screenshots\\unrelated_missing.dds"
        mesh = "meshes/photomode/fullscreen01.nif"
        wrong_mod = self.add("Wrong Photo Mod", mesh=mesh, raw=allowed)
        wrong = texture_qa(self.ctx, [wrong_mod])
        self.assertEqual(1, wrong["missing_count"])
        self.assertEqual(0, wrong["allowed_count"])
        (self.mo2 / "mods" / "Wrong Photo Mod" / mesh).unlink()
        actual = self.add("Photo Mode 3.0.4 1.7.99+", mesh=mesh,
                          raw=allowed + b"\0" + other)
        report = texture_qa(self.ctx, [actual])
        self.assertEqual(1, report["allowed_count"])
        self.assertEqual(1, report["missing_count"])
        self.assertEqual(["textures/screenshots/unrelated_missing.dds"],
                         next(r["textures"] for r in report["rows"]
                              if r["status"] == "MISSING_TEXTURE"))

    def test_ascii_shader_paths_present_missing_and_pbr(self):
        row = self.add("Sopa", raw=(b"BSShaderTextureSet\0"
                      b"textures\\clutter\\Have.dds\0"
                      b"BSEffectShaderProperty\0textures\\clutter\\Gone_n.dds\0"
                      b"textures\\pbr\\Normal.dds\0"))
        (self.mo2 / "mods" / "Sopa" / "textures" / "clutter").mkdir(parents=True)
        (self.mo2 / "mods" / "Sopa" / "textures" / "clutter" / "have.DDS").write_bytes(b"x")
        (self.mo2 / "mods" / "Sopa" / "textures" / "pbr").mkdir(parents=True)
        (self.mo2 / "mods" / "Sopa" / "textures" / "pbr" / "normal.dds").write_bytes(b"x")
        result = texture_qa(self.ctx, [row])
        self.assertEqual(1, result["missing_count"])
        self.assertEqual(0, result["unverified_count"])
        self.assertEqual(["textures/clutter/gone_n.dds"], result["rows"][0]["textures"])
        self.assertEqual(["textures/clutter/gone_n.dds"],
                         [p for p in texture_strings(
                            length_prefixed(b"textures\\clutter\\Gone_n.dds"))])

    def test_lower_priority_mod_texture_counts_as_present(self):
        hi = self.add("Higher", raw=b"textures\\clutter\\Source.dds\0")
        low = self.entry("Lower")
        tex = self.mo2 / "mods" / "Lower" / "textures" / "clutter" / "SOURCE.dds"
        tex.parent.mkdir(parents=True)
        tex.write_bytes(b"texture")
        (self.ctx.profile_dir / "modlist.txt").write_text(
            "+Higher\n+Lower\n", encoding="utf-8")
        report = texture_qa(self.ctx, [hi, low])
        self.assertEqual(0, report["missing_count"])

    def test_only_bsa_provides_texture(self):
        row = self.add("Shader", raw=b"textures\\clutter\\bucket02.dds\0")
        bsa = self.game / "Data" / "Skyrim - Textures.bsa"
        bsa.write_bytes(fake_bsa("textures/clutter", ["bucket02.dds"]))
        report = texture_qa(self.ctx, [row])
        self.assertEqual(0, report["missing_count"])
        self.assertEqual([], report["archive_unverified"])

    def test_only_active_plugin_bsa_counts_as_resource(self):
        row = self.add("Shader", raw=b"textures\\clutter\\shiny.dds\\0")
        row["plugins"] = ["Shader.esp"]
        bsa = self.mo2 / "mods" / "Shader" / "Shader.bsa"
        bsa.write_bytes(fake_bsa("textures/clutter", ["shiny.dds"]))
        (self.ctx.profile_dir / "plugins.txt").write_text(
            "Shader.esp\n", encoding="utf-8")
        missing = texture_qa(self.ctx, [row])
        self.assertEqual(1, missing["missing_count"])
        (self.ctx.profile_dir / "plugins.txt").write_text(
            "*Shader.esp\n", encoding="utf-8")
        verified = texture_qa(self.ctx, [row])
        self.assertEqual(0, verified["missing_count"])

    def test_ba2_or_unreadable_archive_is_unverified(self):
        row = self.add("Shader", raw=b"textures\\clutter\\unknown.dds\0")
        alien = self.mo2 / "mods" / "Shader" / "Alien.ba2"
        alien.write_bytes(b"BTDX" + bytes(50))
        report = texture_qa(self.ctx, [row])
        self.assertEqual(0, report["missing_count"])
        self.assertEqual(1, report["unverified_count"])
        self.assertEqual("BA2_UNVERIFIED", report["archive_unverified"][0]["reason"])
        alien.unlink()
        (self.game / "Data" / "Broken.bsa").write_bytes(b"bad")
        report = texture_qa(self.ctx, [row])
        self.assertEqual(1, report["unverified_count"])
        self.assertEqual("UNVERIFIED", report["rows"][0]["status"])

    def test_elsopa_shape_missing_two_textures_and_vanilla_fallback(self):
        row = self.add("ElSopa - High Quality Buckets SE 1.1",
                       raw=b"textures\\clutter\\Bucket02.dds\0"
                           b"textures\\clutter\\Bucket02_n.dds\0")
        vanilla = self.game / "Data" / "Skyrim - Meshes.bsa"
        vanilla.write_bytes(fake_bsa("meshes/clutter", ["bucket02b.nif"]))
        report = texture_qa(self.ctx, [row])
        self.assertEqual(1, report["missing_count"])
        self.assertEqual(["textures/clutter/bucket02.dds",
                          "textures/clutter/bucket02_n.dds"],
                         report["rows"][0]["textures"])
        self.assertEqual("meshes/clutter/bucket02b.nif", report["rows"][0]["vanilla_mesh"])
        self.assertEqual("PURPLE", report["rows"][0]["severity"])
        self.assertIn("exclude_files", report["rows"][0]["suggestion"])
        self.assertIn("[textures] purple 1", summary(report))

    def test_time_budget_is_typed_partial_and_high_priority_first(self):
        import modops_textures as tx
        high = self.add("High", raw=b"textures\\clutter\\missing.dds")
        middle = self.add("Mid", mesh="meshes/clutter/mid.nif",
                          raw=b"textures\\clutter\\fine.dds")
        low = self.add("Low", mesh="meshes/clutter/low.nif",
                       raw=b"textures\\clutter\\other.dds")
        (self.ctx.profile_dir / "modlist.txt").write_text(
            "+High\n+Mid\n+Low\n", encoding="utf-8")
        clock = {"value": 0.0}
        original = tx.texture_slots
        def one_mesh(raw):
            result = original(raw)
            clock["value"] = 11.0
            return result
        with mock.patch.object(tx, "texture_slots", side_effect=one_mesh), \
             mock.patch("builtins.print") as printed:
            report = texture_qa(self.ctx, [high, middle, low],
                                budget_seconds=10, clock=lambda: clock["value"],
                                progress_every=1)
        self.assertEqual("PARTIAL_TIME_LIMIT", report["status"])
        self.assertEqual(1, report["scanned_meshes"])
        self.assertEqual("High", report["rows"][0]["mod"])
        self.assertEqual(["Low", "Mid"], report["mods_not_reached"])
        self.assertGreaterEqual(printed.call_count, 1)
        early = texture_qa(self.ctx, [high], budget_seconds=0)
        self.assertEqual("PARTIAL_TIME_LIMIT", early["status"])
        self.assertIn("High", early["mods_not_reached"])

    def test_winner_only_high_priority_and_overwrite_provenance(self):
        lower = self.add("Low", raw=b"textures\\clutter\\low_missing.dds\0")
        upper = self.add("High", raw=b"textures\\clutter\\high_missing.dds\0")
        (self.ctx.profile_dir / "modlist.txt").write_text(
            "+High\n+Low\n", encoding="utf-8")
        result = texture_qa(self.ctx, [lower, upper])
        self.assertEqual(1, result["winner_count"])
        self.assertEqual(1, result["loser_count"])
        self.assertEqual(1, result["scanned_meshes"])
        self.assertEqual(["High"], [row["mod"] for row in result["rows"]])
        self.assertEqual(["textures/clutter/high_missing.dds"],
                         result["rows"][0]["textures"])
        overlay = self.mo2 / "overwrite" / "meshes" / "clutter" / "bucket02b.nif"
        overlay.parent.mkdir(parents=True)
        overlay.write_bytes(length_prefixed(b"textures\\clutter\\overwrite_n.dds"))
        latest = texture_qa(self.ctx, [lower, upper])
        self.assertEqual("OVERWRITE", latest["rows"][0]["mod"])
        self.assertEqual("DEGRADED", latest["rows"][0]["severity"])
        self.assertNotIn("suggestion", latest["rows"][0])

    def test_nistring_slot_detection_and_suffix_fallback(self):
        from modops_textures import texture_slots
        def nif(slots):
            data = b"BSShaderTextureSet\0" + struct.pack("<I", len(slots))
            for slot in slots:
                data += struct.pack("<I", len(slot)) + slot
            return data
        diffuse_normal_named = nif([
            b"textures\\clutter\\bucket_n.dds", b"textures\\clutter\\missing_normal.dds"])
        slots = texture_slots(diffuse_normal_named)
        self.assertEqual([0, 1], [row["slot"] for row in slots])
        self.assertTrue(all(row["method"] == "NISTRING" for row in slots))
        entry = self.add("Slots", raw=diffuse_normal_named)
        result = texture_qa(self.ctx, [entry])
        self.assertEqual("PURPLE", result["rows"][0]["severity"],
                         "exact slot 0 beats a misleading _n suffix")
        file = self.mo2 / "mods" / "Slots" / "meshes" / "clutter" / "bucket02b.nif"
        file.write_bytes(nif([b"", b"textures\\clutter\\only_n.dds"]))
        second = texture_qa(self.ctx, [entry])
        self.assertEqual("DEGRADED", second["rows"][0]["severity"])
        self.assertEqual([1], [slot["slot"] for slot in
                               second["rows"][0]["texture_details"]])
        fuzzy = texture_slots(
            length_prefixed(b"textures\\KS Hairdo's\\Hair&curl_n.dds"))
        self.assertEqual(["textures/ks hairdo's/hair&curl_n.dds"],
                         [row["path"] for row in fuzzy])
        self.assertEqual("LENGTH_PREFIXED", fuzzy[0]["method"])

    def test_unreachable_lod_cc_bodyshape_shader_and_pgpatcher(self):
        meshes = [
            ("meshes/dyndolod/lod/templ.nif", "LOD_RESOURCE"),
            ("meshes/enderal/lod/build.nif", "LOD_RESOURCE"),
            ("meshes/lod/rocks/a.nif", "LOD_RESOURCE"),
            ("meshes/calientetools/bodyslide/shapedata/shape.nif",
             "BODYSLIDE_SHAPE_DATA"),
            ("meshes/creationclub/Asvsse001/refit.nif",
             "CREATION_CLUB_NOT_ACTIVE"),
            ("meshes/shadertests/debug.nif", "SHADER_TEST"),
            ("meshes/_pgpatcher_dups/original.nif", "PGPATCHER_DUPLICATE"),
        ]
        for i, (mesh, reason) in enumerate(meshes):
            with self.subTest(mesh=mesh):
                row = self.add("Resource" + str(i), mesh=mesh,
                               raw=b"textures\\clutter\\missing.dds")
                result = texture_qa(self.ctx, [row])
                self.assertEqual("UNREACHABLE", result["rows"][0]["severity"])
                self.assertEqual(reason, result["rows"][0]["unreachable_reason"])
                self.assertNotIn("suggestion", result["rows"][0])
        cc = self.add("ActiveCC",
                      mesh="meshes/creationclub/Asvsse001/refit.nif",
                      raw=b"textures\\clutter\\missing.dds")
        (self.ctx.profile_dir / "plugins.txt").write_text(
            "*ccAsvsse001.esm\n", encoding="utf-8")
        result = texture_qa(self.ctx, [cc])
        self.assertEqual("PURPLE", result["rows"][0]["severity"])

    def test_pgpatcher_winning_mod_records_source(self):
        base = self.add("Original", raw=b"textures\\clutter\\one.dds")
        generated = self.add("PGPatcher Output",
                             raw=b"textures\\clutter\\two.dds")
        (self.ctx.profile_dir / "modlist.txt").write_text(
            "+PGPatcher Output\n+Original\n", encoding="utf-8")
        result = texture_qa(self.ctx, [base, generated])
        self.assertEqual("PGPatcher Output", result["rows"][0]["mod"])
        self.assertEqual("Original", result["rows"][0]["source_mod"])
        self.assertNotIn("suggestion", result["rows"][0])

    def test_pgpatcher_mesh_uses_source_mod_allowlist_loose_and_bsa(self):
        mesh = "meshes/photomode/fullscreen01.nif"
        raw = b"textures\\screenshots\\screenshot_0.dds"
        photo = "Photo Mode 3.0.4 1.7.99+"
        generated = self.add("PGPatcher Output", mesh=mesh, raw=raw)
        (self.ctx.profile_dir / "modlist.txt").write_text(
            "+PGPatcher Output\n+" + photo + "\n", encoding="utf-8")
        # Source mesh only in the mod's active BSA: attributed through the archive.
        source = self.entry(photo)
        source["plugins"] = ["PhotoMode.esp"]
        folder = self.mo2 / "mods" / photo
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "PhotoMode.bsa").write_bytes(
            fake_bsa("meshes/photomode", ["fullscreen01.nif"]))
        (self.ctx.profile_dir / "plugins.txt").write_text("*PhotoMode.esp\n", encoding="utf-8")
        bsa = texture_qa(self.ctx, [generated, source])
        self.assertEqual((1, 0), (bsa["allowed_count"], bsa["purple_count"]))
        self.assertEqual(photo, bsa["rows"][0]["source_mod"])
        # Loose source mesh: the chain names it, and the allowlist keys on that source.
        (folder / "PhotoMode.bsa").unlink()
        self.add(photo, mesh=mesh, raw=raw)
        loose = texture_qa(self.ctx, [generated, source])
        self.assertEqual((1, 0), (loose["allowed_count"], loose["purple_count"]))
        # A texture the source mod has no allowlist entry for still fails.
        self.add("PGPatcher Output", mesh=mesh, raw=b"textures\\screenshots\\unlisted.dds")
        self.assertEqual(1, texture_qa(self.ctx, [generated, source])["purple_count"])

    def test_pgpatcher_exemption_ends_when_source_mesh_is_fixed(self):
        mesh = "meshes/photomode/fullscreen01.nif"
        raw = b"textures\\screenshots\\screenshot_0.dds"
        photo = "Photo Mode 3.0.4 1.7.99+"
        generated = self.add("PGPatcher Output", mesh=mesh, raw=raw)
        (self.ctx.profile_dir / "modlist.txt").write_text(
            "+PGPatcher Output\n+" + photo + "\n", encoding="utf-8")
        source = self.entry(photo)
        self.add(photo, mesh=mesh, raw=raw)
        self.assertEqual(1, texture_qa(self.ctx, [generated, source])["allowed_count"])
        self.add(photo, mesh=mesh, raw=b"textures\\screenshots\\fixed.dds")  # source no longer has the path
        result = texture_qa(self.ctx, [generated, source])
        self.assertEqual((0, 1), (result["allowed_count"], result["purple_count"]))

    def test_archive_owner_picks_highest_priority_mod_bsa(self):
        mesh = "meshes/zz/one.nif"
        generated = self.add("PGPatcher Output", mesh=mesh, raw=b"textures\\clutter\\missing.dds")
        for name in ("Alpha", "Zed"):  # Alpha sorts first, Zed is the higher priority
            folder = self.mo2 / "mods" / name
            folder.mkdir(parents=True, exist_ok=True)
            (folder / (name + ".bsa")).write_bytes(fake_bsa("meshes/zz", ["one.nif"]))
        (self.ctx.profile_dir / "modlist.txt").write_text(
            "+PGPatcher Output\n+Zed\n+Alpha\n", encoding="utf-8")
        (self.ctx.profile_dir / "plugins.txt").write_text("*Alpha.esp\n*Zed.esp\n", encoding="utf-8")
        result = texture_qa(self.ctx, [generated, self.entry("Alpha", plugins=["Alpha.esp"]),
                                       self.entry("Zed", plugins=["Zed.esp"])])
        self.assertEqual("Zed", result["rows"][0]["source_mod"])

    def test_allowlist_entry_of_unrelated_mod_does_not_exempt_pgpatcher_mesh(self):
        # Shirley's own entry (mesh + texture) must not apply when the source is another mod.
        row = next(r for r in json.loads((Path(__file__).resolve().parents[1] / "config" /
                   "texture-qa-allowlist.json").read_text(encoding="utf-8"))["entries"]
                   if r["mod"].startswith("Shirley"))
        raw = row["texture"].replace("/", "\\").encode()
        generated = self.add("PGPatcher Output", mesh=row["mesh"], raw=raw)
        other = self.add("Unrelated Mod", mesh=row["mesh"], raw=raw)
        (self.ctx.profile_dir / "modlist.txt").write_text(
            "+PGPatcher Output\n+Unrelated Mod\n", encoding="utf-8")
        result = texture_qa(self.ctx, [generated, other])
        self.assertEqual((0, 1), (result["allowed_count"], result["purple_count"]))

    def test_go_advisory_no_raise_on_bad_context_bsa_unicode_or_write(self):
        import modops_textures as tx
        base = self.add("Broken")
        examples = [
            ("game-none", lambda: setattr(self.ctx, "game", None)),
            ("bsa-throws", lambda: (
                (self.game / "Data" / "Broken.bsa").write_bytes(b"header"))),
            ("non-utf8-plugins", lambda: (
                (self.ctx.profile_dir / "plugins.txt").write_bytes(b"\xff"))),
        ]
        for label, prepare in examples:
            with self.subTest(label=label):
                self.ctx.game = self.game
                broken = self.game / "Data" / "Broken.bsa"
                broken.unlink(missing_ok=True)
                (self.ctx.profile_dir / "plugins.txt").unlink(missing_ok=True)
                prepare()
                kwargs = ({"side_effect": RuntimeError("synthetic BSA failure")}
                          if label == "bsa-throws" else {})
                with mock.patch.object(tx, "bsa_inventory", **kwargs), \
                     mock.patch("builtins.print") as printed:
                    report = modops.run_texture_qa(self.ctx, [base])
                self.assertEqual("ERROR", report["status"])
                self.assertEqual(report["error_type"],
                                 {"game-none": "ValueError",
                                  "bsa-throws": "RuntimeError",
                                  "non-utf8-plugins": "ValueError"}[label])
                self.assertTrue(any("[textures] QA skipped:" in str(call)
                                    for call in printed.call_args_list))
                saved = json.loads((self.ctx.profile_dir /
                                    "modops-textures.json").read_text(encoding="utf-8"))
                self.assertEqual("ERROR", saved["status"])
        self.ctx.game = self.game
        (self.game / "Data" / "Broken.bsa").unlink(missing_ok=True)
        (self.ctx.profile_dir / "plugins.txt").unlink(missing_ok=True)
        with mock.patch.object(modops, "write_json",
                               side_effect=OSError("profile is read only")):
            report = modops.run_texture_qa(self.ctx, [base])
        self.assertEqual("ERROR", report["status"])

    def test_exclusion_forbids_required_plugins_and_binaries(self):
        entry = self.entry("Assets", kind="direct", plugins=["Main.esp"],
                           required_files=["meshes/mandatory.nif"])
        for forbidden in (
                "main.ESP", "meshes/mandatory.nif", "archive.bsa",
                "container.BA2", "Data/Engine.dll", "scripts/foo.pex",
                "anything.esm", "extra.esl"):
            with self.subTest(path=forbidden):
                entry["exclude_files"] = [forbidden]
                with self.assertRaisesRegex(modops.ModopsError,
                                            "INVALID_EXCLUDE_FILES"):
                    modops.normalized_exclusions(entry)
        entry["exclude_files"] = ["meshes/optional.nif"]
        self.assertEqual(entry["exclude_files"],
                         modops.normalized_exclusions(entry))

    def test_empty_exclusions_do_not_walk_staged_payload(self):
        with mock.patch.object(Path, "rglob",
                               side_effect=AssertionError("unexpected scan")):
            self.assertEqual([], modops._remove_excluded_files(
                self.base, {"exclude_files": []}))

    def test_excluded_asset_returning_requires_reinstall(self):
        archive = self.base / "exclude.zip"
        with zipfile.ZipFile(archive, "w") as handle:
            handle.writestr("Data/meshes/clutter/bucket02b.nif", b"bad")
            handle.writestr("Data/meshes/clutter/good.nif", b"good")
        entry = self.entry("Returned", kind="direct", archive=archive.name,
                           exclude_files=["meshes/clutter/bucket02b.nif"])
        modops.install_one(self.ctx, entry, archive)
        self.assertFalse(modops.requires_install(self.ctx, entry))
        folder = self.mo2 / "mods" / "Returned" / "meshes" / "clutter"
        (folder / "Bucket02B.NIF").write_bytes(b"returned by owner")
        with mock.patch("builtins.print") as printed:
            self.assertTrue(modops.requires_install(self.ctx, entry))
        self.assertTrue(any("excluded loose asset returned" in str(call)
                            for call in printed.call_args_list))
        (folder / "Bucket02B.NIF").unlink()
        self.assertFalse(modops.requires_install(self.ctx, entry))

    def test_f1_two_nistring_sets_second_diffuse_is_purple(self):
        def table(*paths):
            result = struct.pack("<I", len(paths))
            for path in paths:
                raw = path.encode("ascii")
                result += struct.pack("<I", len(raw)) + raw
            return result
        raw = (b"BSShaderTextureSet\0" +
               table("textures/clutter/existing.dds",
                     "textures/clutter/existing_n.dds") +
               b"NiTriShape\0" +
               table("textures/armor/missing_second.dds",
                     "textures/armor/existing_n.dds"))
        row = self.add("MultiShape", mesh="meshes/armor/two-shapes.nif", raw=raw)
        for rel in ("textures/clutter/existing.dds",
                    "textures/clutter/existing_n.dds",
                    "textures/armor/existing_n.dds"):
            f = self.mo2 / "mods" / "MultiShape" / rel
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(b"fixture")
        report = texture_qa(self.ctx, [row])
        self.assertEqual(1, report["missing_count"], report)
        self.assertEqual(["textures/armor/missing_second.dds"],
                         report["rows"][0]["textures"])
        self.assertEqual("PURPLE", report["rows"][0]["severity"])
        self.assertEqual(0, report["rows"][0]["texture_details"][0]["slot"])
        self.assertEqual("NISTRING", report["rows"][0]["method"])
        self.assertGreater(report["rows"][0]["texture_details"][0]["texture_set"], 0)

    def test_f1_effect_shader_source_and_greyscale_missing(self):
        effect = (b"BSEffectShaderProperty\0"
                  b"textures\\effects\\shimmer.dds\0"
                  b"textures\\effects\\shimmer_n.dds\0")
        row = self.add("Effect", mesh="meshes/effects/special.nif", raw=effect)
        existing = self.mo2 / "mods" / "Effect" / "textures" / "effects" / "shimmer.dds"
        existing.parent.mkdir(parents=True)
        existing.write_bytes(b"fixture")
        report = texture_qa(self.ctx, [row])
        self.assertEqual(1, report["missing_count"])
        self.assertEqual("DEGRADED", report["rows"][0]["severity"])
        self.assertEqual(["textures/effects/shimmer_n.dds"],
                         report["rows"][0]["textures"])
        self.assertEqual("LENGTH_PREFIXED", report["rows"][0]["method"])

    def test_f2_author_absolute_and_data_tail_present_or_missing(self):
        from modops_textures import _normalize_texture, texture_slots
        first = ("c:/program files (x86)/steam/steamapps/common/"
                 "skyrim special edition/data/textures/armor/existing.dds")
        second = ("textures/d:/game launchers/bethesda/data/"
                  "textures/armor/second_existing.dds")
        missing = ("d:/game launchers/bethesda/data/"
                   "textures/armor/still_missing.dds")
        self.assertEqual("textures/armor/existing.dds", _normalize_texture(first))
        self.assertEqual("textures/armor/second_existing.dds",
                         _normalize_texture(second))
        row = self.add("Absolute", raw=b"BSEffectShaderProperty\0" +
                       first.encode() + b"\0" + second.encode() + b"\0")
        for rel in ("textures/armor/existing.dds",
                    "textures/armor/second_existing.dds"):
            f = self.mo2 / "mods" / "Absolute" / rel
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(b"file")
        report = texture_qa(self.ctx, [row])
        self.assertEqual(0, report["missing_count"])
        f = self.mo2 / "mods" / "Absolute" / "meshes" / "clutter" / "bucket02b.nif"
        f.write_bytes(proper_nif_fixture(
            b"BSEffectShaderProperty\0" + first.encode() + b"\0" +
            missing.encode() + b"\0"))
        report = texture_qa(self.ctx, [row])
        self.assertEqual(1, report["missing_count"])
        self.assertEqual(["textures/armor/still_missing.dds"],
                         report["rows"][0]["textures"])
        self.assertIn("PATH_ABSOLUTE", report["rows"][0]["note"])
        self.assertTrue(any(item.get("absolute") for item in
                            report["rows"][0]["texture_details"]))

    def test_f3_bodyslide_generated_orphan_not_purple(self):
        mesh = "meshes/armor/knightsofthenine/refit.nif"
        row = self.add("BodySlide Output", mesh=mesh,
                       raw=b"textures\\armor\\knightsofthenine\\missing.dds")
        report = texture_qa(self.ctx, [row])
        self.assertEqual("UNREACHABLE", report["rows"][0]["severity"])
        self.assertEqual("GENERATED_REFIT_ORPHAN",
                         report["rows"][0]["unreachable_reason"])
        self.assertNotIn("suggestion", report["rows"][0])
        parent = self.add("Installed Armour", mesh=mesh,
                          raw=b"textures\\armor\\knightsofthenine\\provided.dds")
        asset = (self.mo2 / "mods" / "Installed Armour" /
                 "textures" / "armor" / "knightsofthenine" / "provided.dds")
        asset.parent.mkdir(parents=True, exist_ok=True)
        asset.write_bytes(b"installed parent texture")
        (self.ctx.profile_dir / "modlist.txt").write_text(
            "+BodySlide Output\n+Installed Armour\n", encoding="utf-8")
        report = texture_qa(self.ctx, [row, parent])
        self.assertEqual("PURPLE", report["rows"][0]["severity"],
                         "same mesh path from an enabled upstream owner is reachable")

    def test_n2_high_byte_garbage_and_no_directory_rejected(self):
        from modops_textures import texture_slots
        self.assertEqual([], texture_slots(b"garbage.dds\0"))
        self.assertEqual([], texture_slots(b"textures/d9\x91\xb6b\xf7.dds\0"))
        self.assertEqual(["textures/effects/valid.dds"],
                         [item["path"] for item in texture_slots(
                             length_prefixed(b"textures\\effects\\valid.dds"))])

    def test_n1_unreadable_excluded_payload_reason_and_once_per_context(self):
        entry = self.entry("ACL", kind="nexus",
                           exclude_files=["meshes/optional.nif"])
        folder = self.mo2 / "mods" / "ACL"
        folder.mkdir(parents=True)
        modops.write_json(folder / ".modops-install.json", {
            "excluded": entry["exclude_files"], "fileid": entry.get("fileid")})
        original = Path.iterdir
        def unreadable(path):
            if path == folder:
                raise PermissionError("synthetic file lock")
            return original(path)
        with mock.patch.object(Path, "iterdir", new=unreadable), \
             mock.patch("builtins.print") as logged:
            self.assertTrue(modops.requires_install(self.ctx, entry))
            self.assertTrue(modops.requires_install(self.ctx, entry))
        details = [str(c) for c in logged.call_args_list]
        self.assertTrue(any("PermissionError: synthetic file lock" in d
                            for d in details), details)
        self.assertEqual(1, sum("excluded loose asset returned" in d
                                for d in details), details)

    def test_t1_exact_length_prefix_never_emits_truncated_suffix(self):
        full = b"textures\\!_rudy_misc\\candle02.dds"
        nif = (b"BSShaderTextureSet\0" + struct.pack("<I", 1) +
               length_prefixed(full))
        row = self.add("Rudy", mesh="meshes/clutter/luxlantern.nif", raw=nif)
        tex = self.mo2 / "mods" / "Rudy" / "textures" / "!_rudy_misc" / "candle02.dds"
        tex.parent.mkdir(parents=True)
        tex.write_bytes(b"present")
        report = texture_qa(self.ctx, [row])
        self.assertEqual(0, report["missing_count"])
        self.assertEqual([], report["rows"])
        from modops_textures import texture_slots
        slots = texture_slots(nif + b"BSEffectShaderProperty\0" +
                              length_prefixed(full))
        self.assertEqual(["textures/!_rudy_misc/candle02.dds"],
                         [item["path"] for item in slots])
        self.assertNotIn("textures/_rudy_misc/candle02.dds",
                         [item["path"] for item in slots])
        self.assertEqual("NISTRING", slots[0]["method"])
        # A true effect string with ! and # but no set still keeps its full path.
        effect = b"BSEffectShaderProperty\0" + length_prefixed(
            b"textures\\effects\\!#spark.dds")
        self.assertEqual(["textures/effects/!#spark.dds"],
                         [item["path"] for item in texture_slots(effect)])
        self.assertEqual("LENGTH_PREFIXED",
                         texture_slots(effect)[0]["method"])

    def test_t2_mesh_cache_cold_hot_invalidation_and_corruption(self):
        import tempfile
        import os
        import modops_textures as tx
        row = self.add("Cached", mesh="meshes/props/sample.nif",
                       raw=b"textures\\objects\\missing.dds")
        mesh = self.mo2 / "mods" / "Cached" / "meshes" / "props" / "sample.nif"
        with tempfile.TemporaryDirectory(prefix="tex-cache-") as d:
            cache = Path(d) / "modops-textures-cache.json"
            parser = tx.texture_slots
            with mock.patch.object(tx, "texture_slots", wraps=parser) as wrapped:
                first = texture_qa(self.ctx, [row], cache_path=cache)
                self.assertEqual((0, 1), (first["cache_hits"], first["cache_misses"]))
                self.assertEqual(1, wrapped.call_count)
                self.assertTrue(cache.is_file())
                saved = json.loads(cache.read_text(encoding="utf-8"))
                self.assertEqual(tx.CACHE_SCHEMA, saved["schema"])
                self.assertEqual(tx.PARSER_VERSION, saved["parser_version"])
                self.assertEqual(1, len(saved["items"]))
                second = texture_qa(self.ctx, [row], cache_path=cache)
                self.assertEqual((1, 0), (second["cache_hits"], second["cache_misses"]))
                self.assertEqual(1, wrapped.call_count, "warm scan must avoid NIF reparse")
                self.assertEqual(first["rows"], second["rows"])
                old = mesh.stat()
                mesh.write_bytes(length_prefixed(b"textures\\objects\\changed.dds"))
                os.utime(mesh, ns=(old.st_atime_ns, old.st_mtime_ns + 2_000_000_000))
                third = texture_qa(self.ctx, [row], cache_path=cache)
                self.assertEqual(1, third["cache_misses"])
                self.assertEqual(2, wrapped.call_count)
                self.assertEqual(["textures/objects/changed.dds"],
                                 third["rows"][0]["textures"])
                cache.write_text("{broken json", encoding="utf-8")
                fourth = texture_qa(self.ctx, [row], cache_path=cache)
                self.assertEqual(1, fourth["cache_misses"])
                self.assertEqual(3, wrapped.call_count)
                saved = json.loads(cache.read_text(encoding="utf-8"))
                saved["parser_version"] = -1
                cache.write_text(json.dumps(saved), encoding="utf-8")
                fifth = texture_qa(self.ctx, [row], cache_path=cache)
                self.assertEqual(1, fifth["cache_misses"])
                self.assertEqual(4, wrapped.call_count)

    def test_t2_direct_probe_defaults_to_read_only(self):
        from types import SimpleNamespace
        row = self.add("ReadOnlyProbe")
        context = SimpleNamespace(
            mo2=self.ctx.mo2, game=self.ctx.game,
            profile_dir=self.ctx.profile_dir, profile=self.ctx.profile)
        target = self.ctx.profile_dir / "modops-textures-cache.json"
        target.unlink(missing_ok=True)
        with mock.patch.object(modops, "write_json",
                               side_effect=AssertionError("unexpected cache write")):
            report = texture_qa(context, [row])
        self.assertEqual("COMPLETE", report["status"])
        self.assertEqual("READ_ONLY", report["cache_status"])
        self.assertFalse(target.exists())

    def test_t3_vanilla_bsa_refit_with_existing_texture_folder_is_purple(self):
        mesh = "meshes/armor/vanilla/refit.nif"
        row = self.add("BodySlide Output", mesh=mesh,
                       raw=b"textures\\armor\\vanilla\\missing.dds")
        (self.game / "Data" / "Skyrim - Meshes.bsa").write_bytes(
            fake_bsa("meshes/armor/vanilla", ["refit.nif"]))
        (self.game / "Data" / "Skyrim - Textures.bsa").write_bytes(
            fake_bsa("textures/armor/vanilla", ["present.dds"]))
        report = texture_qa(self.ctx, [row])
        self.assertEqual(1, report["missing_count"], report)
        self.assertEqual("PURPLE", report["rows"][0]["severity"])
        self.assertEqual(mesh, report["rows"][0]["vanilla_mesh"])
        self.assertNotIn("unreachable_reason", report["rows"][0])
        self.assertIn("exclude_files", report["rows"][0]["suggestion"])

    def test_exclude_files_install_receipt_reinstall_and_invalid(self):
        archive = self.base / "assets.zip"
        with zipfile.ZipFile(archive, "w") as out:
            out.writestr("Data/meshes/clutter/bucket02b.nif", b"broken")
            out.writestr("Data/meshes/clutter/bucket01.nif", b"good")
        row = self.entry("Buckets", kind="direct", archive=archive.name)
        self.assertTrue(modops.install_one(self.ctx, row, archive))
        self.assertFalse(modops.requires_install(self.ctx, row))
        row["exclude_files"] = ["MESHES/clutter/bucket02b.nif"]
        self.assertTrue(modops.requires_install(self.ctx, row))
        modops.install_one(self.ctx, row, archive, replace=True)
        folder = self.mo2 / "mods" / "Buckets"
        self.assertFalse((folder / "meshes" / "clutter" / "bucket02b.nif").exists())
        self.assertTrue((folder / "meshes" / "clutter" / "bucket01.nif").exists())
        self.assertEqual(row["exclude_files"], modops.installed_meta(self.ctx, row)["excluded"])
        self.assertFalse(modops.requires_install(self.ctx, row))
        row["required_files"] = ["meshes/clutter/bucket02b.nif"]
        with self.assertRaisesRegex(modops.ModopsError, "INVALID_EXCLUDE_FILES"):
            modops.missing_payload(folder, row)
        row["required_files"] = []
        row["exclude_files"] = []
        self.assertTrue(modops.requires_install(self.ctx, row))
        for value in (["../bad.nif"], ["/rooted.nif"], ["C:/bad.nif"],
                      ["sub\\bad.nif"]):
            with self.subTest(value=value):
                row["exclude_files"] = value
                with self.assertRaises(modops.ModopsError):
                    modops.install_one(self.ctx, row, archive, replace=True)
                self.assertTrue((folder / "meshes" / "clutter" / "bucket01.nif").is_file())
        # Missing optional exclusions are already fulfilled: install succeeds,
        # records the approved omission, and does not loop on the next go.
        row["exclude_files"] = ["meshes/clutter/absent.nif"]
        with mock.patch("builtins.print") as logger:
            modops.install_one(self.ctx, row, archive, replace=True)
        self.assertTrue(any("EXCLUDE_FILE_NOT_IN_ARCHIVE" in str(c)
                            for c in logger.call_args_list))
        self.assertEqual(row["exclude_files"], modops.installed_meta(self.ctx, row)["excluded"])
        self.assertFalse(modops.requires_install(self.ctx, row))
        self.assertTrue((folder / "meshes" / "clutter" / "bucket01.nif").is_file())
        row["exclude_files"] = ["meshes/clutter/Bucket01.nif",
                                "meshes/C LUTTER/bucket01.nif"]
        modops.install_one(self.ctx, row, archive, replace=True)
        self.assertFalse((folder / "meshes" / "clutter" / "bucket01.nif").exists())
        self.assertFalse(modops.requires_install(self.ctx, row))
        row["exclude_files"] = ["meshes/clutter/bucket02b.nif"]
        self.assertTrue(modops.requires_install(self.ctx, row),
                        "changing approved exclusions must trigger one reinstall")


    def test_m1_header_node_dds_name_not_texture_slot(self):
        from modops_textures import texture_slots
        # Header string table stores the node name foo.dds; only the actual
        # NiString slot is a texture reference.
        raw = (b"NiNode\x00" + length_prefixed(b"foo.dds") +
               b"BSShaderTextureSet\x00" + struct.pack("<I", 1) +
               length_prefixed(b"textures\x5cx\x5cfoo.dds"))
        slot = texture_slots(raw)
        self.assertEqual(["textures/x/foo.dds"], [item["path"] for item in slot])
        self.assertEqual(["NISTRING"], [item["method"] for item in slot])
        row = self.add("Books", mesh="meshes/clutter/apobookstack.nif", raw=raw)
        file = (self.mo2 / "mods" / "Books" / "textures" / "x" / "foo.dds")
        file.parent.mkdir(parents=True)
        file.write_bytes(b"present")
        report = texture_qa(self.ctx, [row])
        self.assertEqual("COMPLETE", report["status"])
        self.assertEqual(0, report["purple_count"])
        self.assertEqual([], report["rows"])
        self.assertEqual([], texture_slots(length_prefixed(b"foo.dds")),
                         "bare length-prefixed header text is not a texture")

    def test_m1_pgpatcher_header_mountainslab_name_is_not_texture(self):
        from modops_textures import texture_slots
        real_slot = b"textures\x5cpbr\x5clandscape\x5cmountains\x5cmountainslab02.dds"
        raw = (b"NiNode\x00" +
               length_prefixed(b"mountainslab01.dds") +
               b"BSShaderTextureSet\x00" + struct.pack("<I", 1) +
               length_prefixed(real_slot))
        slot = texture_slots(raw)
        self.assertEqual(["textures/pbr/landscape/mountains/mountainslab02.dds"],
                         [item["path"] for item in slot])
        row = self.add("PGPatcher Output", raw=raw)
        tex = (self.mo2 / "mods" / "PGPatcher Output" / "textures" /
               "pbr" / "landscape" / "mountains" / "mountainslab02.dds")
        tex.parent.mkdir(parents=True)
        tex.write_bytes(b"real NISTRING slot")
        report = texture_qa(self.ctx, [row])
        self.assertEqual(0, report["purple_count"])
        self.assertEqual([], report["rows"])

    def test_n1_explicit_false_refits_source_overrides_keyword_guess(self):
        mesh = "meshes/armor/knightsofthenine/refit.nif"
        row = self.add("A Source Mod With Refits", mesh=mesh,
                       raw=b"textures\x5carmor\x5cmissing.dds")
        row["generated_output"] = False
        source = texture_qa(self.ctx, [row])
        self.assertEqual("PURPLE", source["rows"][0]["severity"])
        self.assertNotIn("unreachable_reason", source["rows"][0])
        row["generated_output"] = True
        generated = texture_qa(self.ctx, [row])
        self.assertEqual("UNREACHABLE", generated["rows"][0]["severity"])
        self.assertEqual("GENERATED_REFIT_ORPHAN",
                         generated["rows"][0]["unreachable_reason"])
        row.pop("generated_output")
        legacy = texture_qa(self.ctx, [row])
        self.assertEqual("GENERATED_REFIT_ORPHAN",
                         legacy["rows"][0]["unreachable_reason"],
                         "unflagged legacy entries retain name fallback")

    def test_n1_catalogue_generated_flag_manifest(self):
        entries = modops.load_json(
            modops.ROOT / "config" / "modlist-catalog.json")["entries"]
        flagged = {row["name"] for row in entries
                   if row.get("generated_output") is True}
        expected = {
            "BodySlide Output", "HIMBO Creation Club Refits",
            "HIMBO BG-DG-DB Refits", "PGPatcher Output",
            "DynDOLOD Output - E115", "EasyNPC Output",
            "TexGen Output - E114", "xLODGen Terrain Output - E113",
            "Pandora Output", "ModOps - MCM Presets", "ModOps - CHT Fill"}
        self.assertTrue(expected <= flagged, sorted(expected - flagged))


if __name__ == "__main__":
    unittest.main()

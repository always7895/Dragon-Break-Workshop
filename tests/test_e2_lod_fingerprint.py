"""E2: the LOD fingerprint hashes plugin content and ignores string-only CHT plugins."""
from pathlib import Path
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fixture import ROOT  # noqa: E402,F401
import modops_autogen as ag  # noqa: E402
import modops_conflict_patch as cp  # noqa: E402

MODS = ("Base", "ModOps - CHT Fill - Base", "ModOps - CHT Lstring Repair", "ModOps - Conflict Patch",
        "ModOps - Cleaned Plugins", "DynDOLOD Output")


def build(tmp, **content):
    mo2 = Path(tmp) / "mo2"
    profile = mo2 / "profiles" / "P"
    profile.mkdir(parents=True)
    for mod in MODS:
        (mo2 / "mods" / mod).mkdir(parents=True)
        data = content.get(mod, b"1111")
        (mo2 / "mods" / mod / "x.esp").write_bytes(data)
    (profile / "modlist.txt").write_text("\n".join("+" + m for m in reversed(MODS)) + "\n", encoding="utf-8")
    return type("Ctx", (), {"mo2": mo2, "profile_dir": profile})()


def fp(tmp, **content):
    return ag.lod_fingerprint(build(tmp, **content), cache={})


class LodFingerprintTests(unittest.TestCase):
    def test_unchanged_is_current(self):
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            self.assertEqual(fp(a), fp(b))

    def test_same_size_content_change_is_stale(self):
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            self.assertNotEqual(fp(a), fp(b, Base=b"2222"))

    def test_translation_only_plugin_change_is_not_stale(self):
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            changed = {"ModOps - CHT Fill - Base": b"9999", "ModOps - CHT Lstring Repair": b"88888888"}
            self.assertEqual(fp(a), fp(b, **changed))

    def test_conflict_patch_change_is_stale(self):
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            self.assertNotEqual(fp(a), fp(b, **{"ModOps - Conflict Patch": b"3333"}))

    def test_output_mod_change_is_not_stale(self):
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            self.assertEqual(fp(a), fp(b, **{"DynDOLOD Output": b"7777"}))

    def test_cache_reuses_digest_by_size_and_mtime(self):
        with tempfile.TemporaryDirectory() as a:
            ctx = build(a)
            cache = {}
            first = ag.lod_fingerprint(ctx, cache=cache)
            self.assertTrue(cache)
            self.assertEqual(first, ag.lod_fingerprint(ctx, cache=cache))

    def test_in_place_change_with_new_mtime_invalidates_cache(self):
        with tempfile.TemporaryDirectory() as a:
            ctx = build(a)
            cache = {}
            first = ag.lod_fingerprint(ctx, cache=cache)
            plugin = ctx.mo2 / "mods" / "Base" / "x.esp"
            stat = plugin.stat()
            plugin.write_bytes(b"2222")
            os.utime(plugin, ns=(stat.st_atime_ns, stat.st_mtime_ns + 5_000_000_000))
            self.assertNotEqual(first, ag.lod_fingerprint(ctx, cache=cache))

    def test_esm_and_esl_are_hashed(self):
        with tempfile.TemporaryDirectory() as a:
            ctx = build(a)
            before = ag.lod_fingerprint(ctx, cache={})
            (ctx.mo2 / "mods" / "Base" / "b.esm").write_bytes(b"1")
            (ctx.mo2 / "mods" / "Base" / "c.esl").write_bytes(b"1")
            one = ag.lod_fingerprint(ctx, cache={})
            (ctx.mo2 / "mods" / "Base" / "c.esl").write_bytes(b"2")
            self.assertNotEqual(before, one)
            self.assertNotEqual(one, ag.lod_fingerprint(ctx, cache={}))

    def test_cleaned_plugins_overlay_is_hashed(self):
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            self.assertNotEqual(fp(a, **{"ModOps - Cleaned Plugins": b"1"}), fp(b, **{"ModOps - Cleaned Plugins": b"2"}))

    def test_active_plugin_set_and_order_matter(self):
        nl = chr(10)
        with tempfile.TemporaryDirectory() as a:
            ctx = build(a)
            plug = ctx.profile_dir / "plugins.txt"

            def put(*rows):
                plug.write_text(nl.join(rows) + nl, encoding="utf-8")
            put("*p.esp", "*q.esp")
            one = ag.lod_fingerprint(ctx, cache={})
            put("*q.esp", "*p.esp")
            two = ag.lod_fingerprint(ctx, cache={})
            put("*q.esp", "p.esp")
            three = ag.lod_fingerprint(ctx, cache={})
            self.assertEqual(3, len({one, two, three}))
            put("*q.esp", "*p.esp", "*DynDOLOD.esp", "*ModOps - CHT Fill - Base.esp")
            self.assertEqual(two, ag.lod_fingerprint(ctx, cache={}))

    def test_patch_rebuilt_only_for_dyndolod_keeps_lod_current(self):
        def run(tmp, patch_bytes, receipt_fp):
            ctx = build(tmp, **{"ModOps - Conflict Patch": patch_bytes})
            (ctx.mo2 / "mods" / "ModOps - Conflict Patch" / ".modops-generate.json").write_text(
                json.dumps({"lod_fingerprint": receipt_fp}), encoding="utf-8")
            return ag.lod_fingerprint(ctx, cache={})
        dirs = [tempfile.TemporaryDirectory() for _ in range(4)]
        try:
            names = [d.name for d in dirs]
            self.assertEqual(run(names[0], b"1111", "x"), run(names[1], b"5555", "x"))
            self.assertNotEqual(run(names[2], b"1111", "x"), run(names[3], b"1111", "y"))
        finally:
            for d in dirs:
                d.cleanup()

    def test_patch_input_fingerprint_ignores_lod_outputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = {}
            for name in ("Base.esp", "DynDOLOD.esp", "Occlusion.esp"):
                paths[name] = Path(tmp) / name
                paths[name].write_bytes(b"1111")
            order = list(paths)
            visible = {n.casefold(): {"path": str(p)} for n, p in paths.items()}
            before = cp.lod_input_fingerprint(order, visible, cache={})
            full = cp.fingerprint(order, visible, cache={})
            paths["DynDOLOD.esp"].write_bytes(b"2222")
            paths["Occlusion.esp"].write_bytes(b"3333")
            self.assertEqual(before, cp.lod_input_fingerprint(order, visible, cache={}))
            self.assertNotEqual(full, cp.fingerprint(order, visible, cache={}))
            paths["Base.esp"].write_bytes(b"4444")
            self.assertNotEqual(before, cp.lod_input_fingerprint(order, visible, cache={}))


if __name__ == "__main__":
    unittest.main()

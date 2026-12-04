"""E2: the LOD fingerprint hashes plugin content and ignores string-only CHT plugins."""
import json
import os
from pathlib import Path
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
        (mo2 / "mods" / mod / "x.esp").write_bytes(content.get(mod, b"1111"))
    (profile / "modlist.txt").write_text("\n".join("+" + m for m in reversed(MODS)) + "\n", encoding="utf-8")
    return type("Ctx", (), {"mo2": mo2, "profile_dir": profile})()

def fp(tmp, **content):
    return ag.lod_fingerprint(build(tmp, **content), cache={})

class LodFingerprintTests(unittest.TestCase):
    def test_plugin_content_overlays_cache_and_order(self):
        with tempfile.TemporaryDirectory() as root:
            mk = lambda tag, **kw: fp(Path(root) / tag, **kw)
            base = mk("base")
            self.assertEqual(base, mk("same"))
            self.assertNotEqual(base, mk("chg", Base=b"2222"))
            self.assertEqual(base, mk("cht", **{"ModOps - CHT Fill - Base": b"9999", "ModOps - CHT Lstring Repair": b"88888888"}))
            self.assertNotEqual(base, mk("cp", **{"ModOps - Conflict Patch": b"3333"}))
            self.assertEqual(base, mk("out", **{"DynDOLOD Output": b"7777"}))
            self.assertNotEqual(mk("cl1", **{"ModOps - Cleaned Plugins": b"1"}), mk("cl2", **{"ModOps - Cleaned Plugins": b"2"}))
            ctx = build(Path(root) / "cache_case")
            cache = {}
            first = ag.lod_fingerprint(ctx, cache=cache)
            self.assertTrue(cache and first == ag.lod_fingerprint(ctx, cache=cache))
            plugin = ctx.mo2 / "mods/Base/x.esp"
            st = plugin.stat()
            plugin.write_bytes(b"2222")
            os.utime(plugin, ns=(st.st_atime_ns, st.st_mtime_ns + 5_000_000_000))
            self.assertNotEqual(first, ag.lod_fingerprint(ctx, cache=cache))
            ctx_e = build(Path(root) / "esl_case")
            b0 = ag.lod_fingerprint(ctx_e, cache={})
            (ctx_e.mo2 / "mods/Base/b.esm").write_bytes(b"1")
            (ctx_e.mo2 / "mods/Base/c.esl").write_bytes(b"1")
            b1 = ag.lod_fingerprint(ctx_e, cache={})
            (ctx_e.mo2 / "mods/Base/c.esl").write_bytes(b"2")
            self.assertTrue(b0 != b1 and b1 != ag.lod_fingerprint(ctx_e, cache={}))
            ctx_o = build(Path(root) / "order_case")
            plug = ctx_o.profile_dir / "plugins.txt"
            put = lambda *rows: (plug.write_text("\n".join(rows) + "\n", encoding="utf-8"), ag.lod_fingerprint(ctx_o, cache={}))[1]
            o1, o2, o3 = put("*p.esp", "*q.esp"), put("*q.esp", "*p.esp"), put("*q.esp", "p.esp")
            self.assertEqual(3, len({o1, o2, o3}))
            self.assertEqual(o2, put("*q.esp", "*p.esp", "*DynDOLOD.esp", "*ModOps - CHT Fill - Base.esp"))
            game = Path(root) / "game_implicit"
            (game / "Data").mkdir(parents=True)
            for m in ("Skyrim.esm", "Update.esm", "Dawnguard.esm", "HearthFires.esm", "Dragonborn.esm", "ccBGSSSE001-Fish.esm"): (game / "Data" / m).write_bytes(b"")
            (game / "Skyrim.ccc").write_text("ccBGSSSE001-Fish.esm\n", encoding="utf-8")
            ctx_o.game = game
            full_imp = put("*Skyrim.esm", "*Update.esm", "*Dawnguard.esm", "*HearthFires.esm", "*Dragonborn.esm", "*ccBGSSSE001-Fish.esm", "*p.esp")
            self.assertEqual(full_imp, put("*p.esp"))

    def test_conflict_patch_receipt_and_lod_input_fingerprint(self):
        with tempfile.TemporaryDirectory() as root:
            def run(tag, patch_bytes, rfp):
                c = build(Path(root) / tag, **{"ModOps - Conflict Patch": patch_bytes})
                (c.mo2 / "mods/ModOps - Conflict Patch/.modops-generate.json").write_text(json.dumps({"lod_fingerprint": rfp}), encoding="utf-8")
                return ag.lod_fingerprint(c, cache={})
            self.assertEqual(run("r0", b"1111", "x"), run("r1", b"5555", "x"))
            self.assertNotEqual(run("r2", b"1111", "x"), run("r3", b"1111", "y"))
            paths = {n: Path(root) / n for n in ("Base.esp", "DynDOLOD.esp", "Occlusion.esp")}
            for p in paths.values():
                p.write_bytes(b"1111")
            order, vis = list(paths), {n.casefold(): {"path": str(p)} for n, p in paths.items()}
            before, full = cp.lod_input_fingerprint(order, vis, cache={}), cp.fingerprint(order, vis, cache={})
            paths["DynDOLOD.esp"].write_bytes(b"2222")
            paths["Occlusion.esp"].write_bytes(b"3333")
            self.assertEqual(before, cp.lod_input_fingerprint(order, vis, cache={}))
            self.assertNotEqual(full, cp.fingerprint(order, vis, cache={}))
            paths["Base.esp"].write_bytes(b"4444")
            self.assertNotEqual(before, cp.lod_input_fingerprint(order, vis, cache={}))

if __name__ == "__main__":
    unittest.main()

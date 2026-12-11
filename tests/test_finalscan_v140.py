"""v1.4.0 final-scan gates: SWF/TTF font glyphs, mojibake and Taiwan unification (synthetic TEMP fixtures)."""
import contextlib, io, json, lzma, struct, tempfile, types, unittest, zlib
from pathlib import Path
from unittest import mock

from fixture import FakeMO2, ROOT, modops  # noqa: F401
import modops_closure as closure, modops_finalscan as fs, modops_model_translate as mt, modops_translate as tr, test_smoke_translate as _t


def tag(code, body, long=False):
    return struct.pack("<HI", code << 6 | 0x3F, len(body)) + body if long or len(body) >= 0x3F else struct.pack("<H", code << 6 | len(body)) + body


def define_font(codes, code=75, wide_offsets=False):
    n, w = len(codes), 4 if wide_offsets else 2
    flags = (0x04 if code == 75 else 0) | (0x08 if wide_offsets else 0)
    table = struct.pack(f"<{n + 1}{'I' if wide_offsets else 'H'}", *([0] * n + [w * (n + 1)]))
    return tag(code, struct.pack("<HBBB", 1, flags, 0, 1) + b"F" + struct.pack("<H", n) + table + struct.pack(f"<{n}{'H' if code == 75 else 'B'}", *map(ord, codes)), long=True)


def swf(sig, *tags):
    rest = bytes([15 << 3]) + bytes(8) + struct.pack("<HH", 0x1800, 1) + b"".join(tags) + tag(0, b"")
    head = sig + bytes([10]) + struct.pack("<I", 8 + len(rest))
    if sig == b"CWS": return head + zlib.compress(rest)
    if sig == b"ZWS":
        alone = lzma.compress(rest, format=lzma.FORMAT_ALONE)
        return head + struct.pack("<I", len(alone) - 13) + alone[:5] + alone[13:]
    return head + rest


def ttf(pid=3, eid=1, include_f12=True, starts=(0x41, 0xFFFF), ends=(0x43, 0xFFFF), base=0):
    f4 = struct.pack(">7H", 4, 32, 0, 4, 4, 1, 0) + struct.pack(">2H", *ends) + b"\0\0" + struct.pack(">2H", *starts) + struct.pack(">2h", -0x40, 1) + struct.pack(">2H", 0, 0)
    if not include_f12:
        cmap = struct.pack(">HH", 0, 1) + struct.pack(">HHI", pid, eid, 12) + f4
        return struct.pack(">IHHHH", 0x10000, 1, 16, 0, 0) + b"cmap" + struct.pack(">III", 0, base + 28, len(cmap)) + cmap
    f12 = struct.pack(">HHIII", 12, 0, 28, 0, 1) + struct.pack(">3I", 0x20000, 0x20001, 5)
    cmap = struct.pack(">HH", 0, 2) + struct.pack(">HHI", pid, eid, 20) + struct.pack(">HHI", 3, 10, 20 + len(f4)) + f4 + f12
    return struct.pack(">IHHHH", 0x10000, 1, 16, 0, 0) + b"cmap" + struct.pack(">III", 0, base + 28, len(cmap)) + cmap


def unify(t, surface="plugin", include_owner=True): return t.replace("台", "臺").replace("点", "點")


def patched():
    stack = contextlib.ExitStack()
    stack.enter_context(mock.patch.object(tr, "is_mojibake_text", lambda t: "Ã" in t, create=True))
    calls = []
    stack.enter_context(mock.patch.object(tr, "taiwan_unify", lambda t, surface="plugin", include_owner=True, **_: calls.append((t, surface, include_owner)) or unify(t), create=True))
    return stack, calls


class FontExtractTests(unittest.TestCase):
    def test_swf_fws_cws_zws_and_ttf_cmap(self):
        tags = (define_font("龍劍"), define_font("書", wide_offsets=True), define_font("AB", code=48))
        for sig in (b"FWS", b"CWS", b"ZWS"):
            self.assertEqual(set("龍劍書AB"), fs._swf_glyphs(swf(sig, *tags)), sig)
        self.assertRaises(ValueError, fs._swf_glyphs, b"GIF89a")
        two = (define_font("龍劍"), tag(1, b"\0" * 16), define_font("書"))
        for sig in (b"FWS", b"CWS", b"ZWS"):
            blob = swf(sig, *two)
            for k in range(1, len(blob)):
                try:
                    got = fs._swf_glyphs(blob[:k])
                except (ValueError, struct.error, zlib.error, lzma.LZMAError):
                    continue
                self.assertEqual((b"ZWS", set("龍劍書")), (sig, got), (sig, k))
        oob = struct.pack("<HBBB", 1, 0x04, 0, 1) + b"F" + struct.pack("<HHH", 1, 0, 6)
        self.assertRaises(ValueError, fs._swf_glyphs, swf(b"FWS", tag(75, oob), tag(1, struct.pack("<H", ord("龍")))))
        oob_low = struct.pack("<HBBB", 1, 0x04, 0, 1) + b"F" + struct.pack("<HHH", 1, 0, 0) + b"\x00\x00"
        self.assertRaises(ValueError, fs._swf_glyphs, swf(b"FWS", tag(75, oob_low)))
        self.assertEqual({"A", "B", "C", chr(0x20000), chr(0x20001)}, fs._ttf_glyphs(ttf()))
        self.assertEqual({"A", "B", "C"}, fs._ttf_glyphs(ttf(pid=0, eid=3, include_f12=False)))
        self.assertEqual(set(), fs._ttf_glyphs(ttf(pid=3, eid=4, include_f12=False, starts=(0xA440, 0xFFFF), ends=(0xA441, 0xFFFF))))
        ttc_blob = b"ttcf" + struct.pack(">HHI", 1, 0, 1) + struct.pack(">I", 16) + ttf(include_f12=False, starts=(0x9F8D, 0xFFFF), ends=(0x9F8D, 0xFFFF), base=16)
        self.assertEqual({"龍"}, fs._ttf_glyphs(ttc_blob))


class FinalScanGateTests(FakeMO2, unittest.TestCase):
    mod, profile = _t.GapSmoke.mod, _t.GapSmoke.profile
    rec = staticmethod(lambda kind, fid, **t: _t.record(kind, fid, [_t.sub("EDID", _t.z("Id" + format(fid, "X")))] + [_t.sub(k, _t.z(v)) for k, v in t.items()]))

    def test_profile_fonts_route_book_text_and_fail_on_missing_glyphs(self):
        self.mod("Base", {"A.esp": _t.plugin_bytes([_t.group("WEAP", self.rec("WEAP", 0x800, FULL="龍劍")), _t.group("BOOK", self.rec("BOOK", 0x801, DESC="書"))]),
                          "Interface/Translations/Foo_english.txt": b"\xff\xfe" + "$A\t台\r\n".encode("utf-16-le")})
        self.profile(["Base"], ["A.esp"])
        self.assertIsNone(fs.extract_profile_font_glyphs(tr.scan_profile(self.ctx)))
        self.mod("Fonts", {"Interface/fontconfig.txt": 'fontlib "Interface\\fonts_en.swf"\nfontlib "Interface\\CJK.swf"\nfontlib "Interface\\X_SkyrimBooks_Y.swf"\n',
                           "Interface/CJK.swf": swf(b"CWS", define_font("龍臺台")), "Interface/X_SkyrimBooks_Y.swf": swf(b"FWS", define_font("書"))})
        self.profile(["Fonts", "Base"], ["A.esp"])
        sets = fs.extract_profile_font_glyphs(tr.scan_profile(self.ctx))
        self.assertEqual((set("龍臺台"), {"書"}, set(), set("龍臺台書")), (sets["ui"], sets["book"], sets["handwritten"], sets["all"]))
        stack, calls = patched()
        with stack: rep = fs.verify_final_winners(self.ctx)
        c = rep["counts"]
        self.assertEqual((False, 1, 0, 1), (rep["ok"], c["missing_glyphs"], c["mojibake_left"], c["taiwan_unify_left"]))
        self.assertEqual([{"where": "A.esp a.esp:000800 WEAP.FULL", "missing": "劍"}], rep["missing_glyph_samples"])
        self.assertIn("CHT_GLYPH_MISSING: 1 glyphs: 劍", rep["gate_problems"])
        self.assertIn(("台", "vmad", True), calls)
        self.assertIn(("書", "plugin", True), calls)

    def test_handwritten_book_uses_handwritten_font_not_book_union(self):
        self.mod("Base", {"A.esp": _t.plugin_bytes([_t.group("BOOK", self.rec("BOOK", 0x801, DESC='<font face="$HandwrittenFont">龍</font>')), _t.group("BOOK", self.rec("BOOK", 0x802, DESC='<font face="$HandwrittenFont">劍</font>'))])})
        self.mod("Fonts", {"Interface/fontconfig.txt": 'fontlib "Interface\\UI.swf"\nfontlib "Interface\\SkyrimBooks.swf"\nfontlib "Interface\\Handwritten_Font.swf"\n',
                           "Interface/UI.swf": swf(b"FWS", define_font("劍")), "Interface/SkyrimBooks.swf": swf(b"FWS", define_font("龍劍")), "Interface/Handwritten_Font.swf": swf(b"FWS", define_font("龍"))})
        self.profile(["Fonts", "Base"], ["A.esp"])
        stack, _ = patched()
        with stack: rep = fs.verify_final_winners(self.ctx)
        self.assertEqual((1, ["CHT_GLYPH_MISSING: 1 glyphs: 劍"], [{"where": "A.esp a.esp:000802 BOOK.DESC", "missing": "劍"}]),
                         (rep["counts"]["missing_glyphs"], rep["gate_problems"], rep["missing_glyph_samples"]))

    def test_unified_fontlib_falls_back_book_to_ui_and_declared_missing_fails_closed(self):
        self.mod("Base", {"A.esp": _t.plugin_bytes([_t.group("BOOK", self.rec("BOOK", 0x801, FULL="書名", DESC="書本內容"))])})
        self.mod("Unified", {"Interface/fontconfig.txt": 'fontlib "Interface\\fonts_cht.swf"\nmap "$SkyrimBooks" = "CHTFont" Normal\n',
                             "Interface/fonts_cht.swf": swf(b"FWS", define_font("書名內容本"))})
        self.profile(["Unified", "Base"], ["A.esp"])
        sets = fs.extract_profile_font_glyphs(tr.scan_profile(self.ctx))
        self.assertEqual(set("書名內容本"), sets["book"])
        stack, _ = patched()
        with stack: ok_rep = fs.verify_final_winners(self.ctx)
        self.assertEqual((True, 0), (ok_rep["ok"], ok_rep["counts"]["missing_glyphs"]))
        self.mod("Base", {"A.esp": _t.plugin_bytes([_t.group("BOOK", self.rec("BOOK", 0x802, FULL="書名", DESC="龍"))])})
        stack2, _ = patched()
        with stack2: miss_rep = fs.verify_final_winners(self.ctx)
        self.assertEqual((False, 1), (miss_rep["ok"], miss_rep["counts"]["missing_glyphs"]))
        self.mod("Unified", {"Interface/fontconfig.txt": 'fontlib "Interface\\fonts_cht.swf"\nfontlib "Interface\\SkyrimBooks_Missing.swf"\n'})
        self.assertEqual(set(), fs.extract_profile_font_glyphs(tr.scan_profile(self.ctx))["book"])
        stack3, _ = patched()
        with stack3: decl_rep = fs.verify_final_winners(self.ctx)
        self.assertEqual((False, 1, ["CHT_GLYPH_MISSING: 1 glyphs: 龍"]), (decl_rep["ok"], decl_rep["counts"]["missing_glyphs"], decl_rep["gate_problems"]))
        self.mod("Base", {"A.esp": _t.plugin_bytes([_t.group("BOOK", self.rec("BOOK", 0x803, FULL="書名", DESC='<font face="$HandwrittenFont">龍</font>'))])})
        self.mod("Unified", {"Interface/fontconfig.txt": 'fontlib "Interface\\fonts_cht.swf"\nfontlib "Interface\\SkyrimBooks_Ok.swf"\nfontlib "Interface\\Handwritten_Missing.swf"\n',
                             "Interface/SkyrimBooks_Ok.swf": swf(b"FWS", define_font("龍"))})
        stack4, _ = patched()
        with stack4: hw_rep = fs.verify_final_winners(self.ctx)
        self.assertEqual((False, 1, ["CHT_GLYPH_MISSING: 1 glyphs: 龍"]), (hw_rep["ok"], hw_rep["counts"]["missing_glyphs"], hw_rep["gate_problems"]))
        with self.assertRaisesRegex(ValueError, r"Interface\\Handwritten_Missing\.swf: unreadable font SWF \(ValueError\)"):
            self.mod("Unified", {"Interface/Handwritten_Missing.swf": b"FWSbad"})
            fs.extract_profile_font_glyphs(tr.scan_profile(self.ctx))

    def test_mojibake_and_taiwan_drift_fail_closed_with_allowlist(self):
        texts = [("Skyrim.esm", i, "WEAP", "FULL", 0, t.encode("utf-8")) for i, t in enumerate(("鐵劍", "Ã©x", "台灣", "点"))]
        plugin = {"name": "X.esp", "mod": "X", "path": "X.esp", "record": {"texts": texts, "records": [t[:2] for t in texts]}}
        sc = types.SimpleNamespace(gaps=[], parsed=[plugin], fill_record_winners={}, winners={}, providers={}, strings=None)
        with tempfile.TemporaryDirectory() as tmp:
            allow = Path(tmp) / "allow.json"
            allow.write_text(json.dumps({"entries": [{"plugin": "X.esp", "text": "台灣", "reason": "place name"}]}), encoding="utf-8")
            stack, _ = patched()
            with stack:
                got = fs.verify_final_winners(types.SimpleNamespace(profile="P"), scan=sc, allowlist_path=Path(tmp) / "missing.json")
                allowed = fs.verify_final_winners(types.SimpleNamespace(profile="P"), scan=sc, allowlist_path=allow)
        self.assertEqual((1, 1, 0), (got["counts"]["mojibake_left"], got["counts"]["taiwan_unify_left"], got["counts"]["missing_glyphs"]))
        self.assertEqual(["SIMPLIFIED_LEFT: 1 winning strings leak", "MOJIBAKE_LEFT: 1 corrupted/mojibake strings left", "TAIWAN_TERM_DRIFT: 1 non-unified strings left"], got["gate_problems"])
        self.assertEqual([("X.esp Skyrim.esm:000002 WEAP.FULL", "台灣")], got["taiwan_unify_samples"])
        self.assertEqual((0, ["SIMPLIFIED_LEFT: 1 winning strings leak", "MOJIBAKE_LEFT: 1 corrupted/mojibake strings left"]), (allowed["counts"]["taiwan_unify_left"], allowed["gate_problems"]))

    def test_real_allowlist_matches_vigilant_fill_winner_without_plugin_pin(self):
        entries, problems = fs.load_allowlist()
        self.assertEqual([], problems)
        self.assertIsNotNone(fs._allowed({"plugin": "ModOps - CHT Fill - Vigilant.esp", "formid": "vigilant.esm:51C040", "record": "MESG", "subrecord": "ITXT", "text": "????"}, entries))
        plugin = {"name": "ModOps - CHT Fill - Vigilant.esp", "mod": "ModOps - CHT Fill", "path": "ModOps - CHT Fill - Vigilant.esp",
                  "record": {"texts": [("vigilant.esm", 0x51C040, "MESG", "ITXT", 0, b"????")], "records": [("vigilant.esm", 0x51C040)]}}
        sc = types.SimpleNamespace(gaps=[], parsed=[plugin], fill_record_winners={}, winners={}, providers={}, strings=None)
        rep = fs.verify_final_winners(types.SimpleNamespace(profile="P"), scan=sc)
        self.assertEqual((True, 0, 0), (rep["ok"], rep["counts"]["mojibake_left"], rep["counts"]["allowlist_problems"]))

    def test_vmad_allowlist_book_cnam_and_mixed_handwritten_segments(self):
        b_ok = _t.plugin_bytes([_t.group("BOOK", self.rec("BOOK", 0x801, CNAM="劍", DESC='<font face="$HandwrittenFont"><font size="18">龍</font>虎</font>劍'))])
        b_bad = _t.plugin_bytes([_t.group("BOOK", self.rec("BOOK", 0x802, CNAM="虎", DESC='龍<font face="$HandwrittenFont">虎</font>劍')),
                                  _t.group("QUST", _t.record("QUST", 0x803, [_t.sub("EDID", _t.z("Q1")), _t.sub("VMAD", b"xx")]))])
        self.mod("Base", {"B.esp": b_ok})
        self.mod("Fonts", {"Interface/fontconfig.txt": 'fontlib "Interface\\UI.swf"\nfontlib "Interface\\SkyrimBooks.swf"\nfontlib "Interface\\Handwritten.swf"\n',
                           "Interface/UI.swf": swf(b"FWS", define_font("劍")), "Interface/SkyrimBooks.swf": swf(b"FWS", define_font("劍")), "Interface/Handwritten.swf": swf(b"FWS", define_font("龍虎"))})
        self.profile(["Fonts", "Base"], ["B.esp"])
        stack, _ = patched()
        with stack:
            ok_rep = fs.verify_final_winners(self.ctx)
        self.assertEqual((True, 0), (ok_rep["ok"], ok_rep["counts"]["missing_glyphs"]))
        q_plug = {"name": "Q.esp", "mod": "Q", "path": "Q.esp",
                  "record": {"texts": [("Q.esp", 0x803, "QUST", "VMAD", 0, b"\xe5\x8f\xb0\xe7\x81\xa3"),
                                       ("Q.esp", 0x802, "BOOK", "CNAM", 0, "虎".encode("utf-8")),
                                       ("Q.esp", 0x802, "BOOK", "DESC", 0, '龍<font face="$HandwrittenFont">虎</font>劍'.encode("utf-8"))],
                             "records": [("Q.esp", 0x802), ("Q.esp", 0x803)]}}
        sc = types.SimpleNamespace(gaps=[], parsed=[q_plug], fill_record_winners={}, winners={}, providers={}, strings=None)
        with tempfile.TemporaryDirectory() as tmp:
            allow = Path(tmp) / "allow.json"
            allow.write_text(json.dumps({"entries": [{"surface": "vmad", "record": "QUST", "subrecord": "VMAD", "text": "台灣", "reason": "ok"}]}), encoding="utf-8")
            with mock.patch.object(tr, "taiwan_unify", lambda t, surface="plugin", include_owner=True, **_: unify(t), create=True), \
                 mock.patch.object(tr, "is_mojibake_text", lambda t: False, create=True):
                rep = fs.verify_final_winners(types.SimpleNamespace(profile="P"), scan=sc, allowlist_path=allow, glyphs=None)
        self.mod("Bad", {"B.esp": b_bad})
        self.profile(["Fonts", "Bad"], ["B.esp"])
        stack2, _ = patched()
        with stack2:
            bad_rep = fs.verify_final_winners(self.ctx)
        self.assertEqual((0, 0), (rep["counts"]["taiwan_unify_left"], rep["counts"]["allowlist_problems"]))
        self.assertEqual((2, [{"where": "B.esp b.esp:000802 BOOK.CNAM", "missing": "虎"}, {"where": "B.esp b.esp:000802 BOOK.DESC", "missing": "龍"}]),
                         (bad_rep["counts"]["missing_glyphs"], bad_rep["missing_glyph_samples"]))

    def test_boundary_cascade_and_compound_protections_pass_final_scan_without_mocks(self):
        self.mod("Demo", {"Interface/Translations/Demo_english.txt": b"\xff\xfe" + "$A\t計算魔力消耗\r\n$B\t酸黃油\r\n$C\t三文魚幹\r\n$D\t計算法術傷害\r\n".encode("utf-16-le")})
        self.profile(["Demo"], [])
        res = tr.build_cht_fill(self.ctx, {}, self.base / "demo_fill" / tr.FILL_NAME)
        self.mod(tr.FILL_MOD, {r["relative"]: Path(r["path"]).read_bytes() for r in res["resource_files"]})
        self.profile([tr.FILL_MOD, "Demo"], [])
        out_txt = tr.parse_translation_txt(Path(res["resource_files"][0]["path"]))
        self.assertEqual({"$a": "計算法力消耗", "$b": "酸奶油", "$c": "鮭魚乾", "$d": "計算法術傷害"}, out_txt)
        rep = fs.verify_final_winners(self.ctx, glyphs=None)
        self.assertEqual((True, 0, []), (rep["ok"], rep["counts"]["taiwan_unify_left"], rep["gate_problems"]))

    def test_fill_mod_overwritten_txt_and_mcm_attribute_to_source_mod_for_allowlist(self):
        self.mod("DemoMod", {
            "Demo.esp": _t.plugin_bytes([_t.group("ACTI", self.rec("ACTI", 0x800, FULL="???", RNAM="Activate"))]),
            "Interface/Translations/Demo_english.txt": b"\xff\xfe" + "$A\tOne\r\n$B\t???\r\n".encode("utf-16-le"),
            "MCM/Config/Demo/config.json": json.dumps({"pages": [{"content": [{"text": "One"}, {"text": "???"}]}]}).encode("utf-8"),
        })
        self.profile(["DemoMod"], ["Demo.esp"])
        (self.ctx.profile_dir / "modops-translate-dictionary.json").write_text(json.dumps({"entries": {"One": "一", "Activate": "啟動"}}, ensure_ascii=False), encoding="utf-8")
        res = tr.build_cht_fill(self.ctx, {"One": "一", "Activate": "啟動"}, self.base / "src_attr_fill" / tr.FILL_NAME)
        self.mod(tr.FILL_MOD, {Path(f["path"]).name: Path(f["path"]).read_bytes() for f in res["files"]}
                 | {r["relative"]: Path(r["path"]).read_bytes() for r in res["resource_files"]})
        self.profile([tr.FILL_MOD, "DemoMod"], ["Demo.esp", *(Path(f["path"]).name for f in res["files"])])
        allow = self.base / "allow_src_mod.json"
        allow.write_text(json.dumps({"entries": [
            {"mod": "DemoMod", "text": "???", "reason": "intentional placeholder"},
            {"mod": "DemoMod", "plugin": "Demo.esp", "record": "ACTI", "subrecord": "FULL", "text": "???", "reason": "mystery"},
        ]}), encoding="utf-8")
        fail_rep = fs.verify_final_winners(self.ctx, allowlist_path=self.base / "missing_allow.json", glyphs=None)
        ok_rep = fs.verify_final_winners(self.ctx, allowlist_path=allow, glyphs=None)
        self.assertEqual(((False, 3), (True, 0, 0, 0)),
                         ((fail_rep["ok"], fail_rep["counts"]["mojibake_left"]),
                          (ok_rep["ok"], ok_rep["counts"]["mojibake_left"], ok_rep["counts"]["english_left"], ok_rep["counts"]["allowlist_problems"])))


class ClosureAndReportTests(unittest.TestCase):
    def test_closure_rejects_mojibake_and_unification_drift(self):
        r = closure.Rules.__new__(closure.Rules)
        r.owner, r.exact, r.index, r.whole_text_only, r.taiwan, r.ambiguous, r.lowercase, r.ambiguous_keys = (), {"Taiwan": "台"}, {}, set(), (), {}, (), set()
        r.terms, r.names, r._by_word, r._ordinary, r._phrases = {}, {}, {}, set(), {}
        r.mt = types.SimpleNamespace(check_answer=lambda *a, **k: None)
        stack, calls = patched()
        with stack:
            self.assertEqual("mojibake or corrupted characters", r.problem({"en": "Iron"}, "Ã©"))
            self.assertEqual("non-unified Taiwan terminology or glyph", r.problem({"en": "Isle", "surface": "mcm_config"}, "台島島"))
            self.assertIsNone(r.problem({"en": "Taiwan", "class": "EN"}, "台"))  # authoritative exact value wins
        self.assertEqual([("台島島", "vmad", False)], calls)
        self.assertEqual(("裂谷",), closure.ALT_FORMS["The Rift"])
        overrides = json.loads((ROOT / "config" / "cht-glossary-overrides.json").read_text(encoding="utf-8"))["overrides"]
        self.assertEqual("高麗菜", next(r["choose"] for r in overrides if r["english"] == "Cabbage"))

    def test_closure_accepts_unified_protected_compounds_and_rejects_mainland_terms(self):
        cl_rules = closure.Rules()
        self.assertIsNone(cl_rules.problem({"en": "Map Marker", "class": "EN", "surface": "plugin_text"}, "地圖標記"))
        self.assertIsNone(cl_rules.problem({"en": "Fuzzy Algorithm", "class": "EN", "surface": "mcm_config"}, "模糊演算法"))
        self.assertIsNone(cl_rules.problem({"en": "Calculate Magicka Cost", "class": "EN", "surface": "mcm_config"}, "計算法力消耗"))
        self.assertIsNone(cl_rules.problem({"en": "Sour Cream", "class": "EN", "surface": "plugin_text"}, "酸奶油"))
        self.assertEqual("mainland vocabulary: 圖標", cl_rules.problem({"en": "Map Icon", "class": "EN", "surface": "plugin_text"}, "地圖圖標"))
        self.assertEqual("mainland vocabulary: 酸奶", cl_rules.problem({"en": "Fresh Yogurt", "class": "EN", "surface": "plugin_text"}, "新鮮酸奶"))
        self.assertEqual("non-unified Taiwan terminology or glyph", cl_rules.problem({"en": "Map Marker", "class": "EN", "surface": "plugin_text"}, "地圖示記"))
        idx = tr.glossary_index({"Map Marker": "地圖標記", "Sour Cream": "酸奶油", "Map Icon": "地圖圖標"}, mainland_terms=cl_rules.taiwan)
        self.assertEqual({"map marker": ("Map Marker", "地圖標記"), "sour cream": ("Sour Cream", "酸奶油")}, dict(idx))
        with tempfile.TemporaryDirectory() as tmp:
            cp = Path(tmp) / "official.json"
            off_ent = {"Map Marker": "地圖標記", "Add Map Marker": "新增地圖標記", "Show Map Marker": "顯示地圖標記", "Hide Map Marker": "隱藏地圖標記",
                       "Sour Cream": "酸奶油", "Fresh Sour Cream": "新鮮酸奶油", "Add Sour Cream": "加入酸奶油", "Eat Sour Cream": "食用酸奶油"}
            cp.write_text(json.dumps({"entries": off_ent, "ambiguous": {}, "lowercase_words": [], "case_counts": {}}, ensure_ascii=False), encoding="utf-8")
            cl_off = closure.Rules(official_cache=cp)
            self.assertTrue("map marker" in cl_off.index and "sour cream" in cl_off.index)
            self.assertEqual("glossary term not preserved: Map Marker", cl_off.problem({"en": "Find Map Marker", "class": "EN", "surface": "plugin_text"}, "尋找地圖位置"))
            self.assertIsNone(cl_off.problem({"en": "Find Map Marker", "class": "EN", "surface": "plugin_text"}, "尋找地圖標記"))
            base_dig, unify_copy = mt._rules_digest({}, {}, {}, {}, (), ()), Path(tmp) / "unify.json"
            doc = json.loads(tr.TAIWAN_UNIFY_PATH.read_text(encoding="utf-8"))
            doc["protect"].append("臨時測試詞")
            unify_copy.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
            with mock.patch.object(tr, "TAIWAN_UNIFY_PATH", unify_copy):
                self.assertNotEqual(base_dig, mt._rules_digest({}, {}, {}, {}, (), ()))
        idx_off = tr.glossary_index({"Greater Ward": "高級結界術", "Greater Healing": "高級治癒術", "Greater Soul Gem": "高級靈魂石", "Greater Fear": "高級威懼術"}, mainland_terms=cl_rules.taiwan)
        self.assertEqual({"greater ward": ("Greater Ward", "高級結界術"), "greater healing": ("Greater Healing", "高級治癒術"), "greater soul gem": ("Greater Soul Gem", "高級靈魂石")}, dict(idx_off))
        self.assertIsNone(mt.check_answer({"en": "Greater Ward", "terms": []}, "高級結界術", taiwan=mt._taiwan_terms(), exact="高級結界術"))
        self.assertIsNone(cl_rules.problem({"en": "Greater Ward", "class": "EN", "surface": "plugin_text"}, "高級結界術"))
        self.assertEqual("mainland vocabulary: 高級", cl_rules.problem({"en": "Greater Fear", "class": "EN", "surface": "plugin_text"}, "高級威懼術"))
        self.assertEqual("mojibake or corrupted characters", mt.check_answer({"en": "Iron Sword", "terms": []}, "鐵劍\ufffd"))
        self.assertEqual("mojibake or corrupted characters", mt.check_answer({"en": "Boethiah's Pillow Book", "terms": []}, "Boethiah抯 Pillow Book"))
        with tempfile.TemporaryDirectory() as tmp2:
            off_cab, ov_cab = {"Cabbage": "捲心菜", "Cabbage Soup": "捲心菜湯", "Hot Cabbage Soup": "熱捲心菜湯", "Eat Cabbage Soup": "吃捲心菜湯", "Buy Cabbage Soup": "買捲心菜湯"}, {"Cabbage": "高麗菜"}
            cp_cab = Path(tmp2) / "off_cab.json"
            cp_cab.write_text(json.dumps({"entries": off_cab, "ambiguous": {}, "lowercase_words": [], "case_counts": {}}, ensure_ascii=False), encoding="utf-8")
            self.assertEqual("高麗菜", mt._authority_tables(off_cab, {}, ov_cab, {})["Cabbage"])
            self.assertEqual("高麗菜湯", mt._authority_tables(off_cab, {}, ov_cab, {})["Cabbage Soup"])
            self.assertIsNone(mt.check_answer({"en": "Cabbage", "terms": []}, "高麗菜", exact="高麗菜"))
            self.assertEqual("authoritative official/hand term differs", mt.check_answer({"en": "Cabbage", "terms": []}, "捲心菜", exact="高麗菜"))
            cl_cab = closure.Rules(official_cache=cp_cab)
            self.assertIsNone(cl_cab.problem({"en": "Eat Cabbage Soup.", "class": "EN", "surface": "plugin_text"}, "喝高麗菜湯。"))
            self.assertEqual("authoritative official/hand term differs: use 高麗菜", cl_cab.problem({"en": "Cabbage", "class": "EN", "surface": "plugin_text"}, "捲心菜"))
            self.assertEqual("glossary term not preserved: Cabbage Soup", cl_cab.problem({"en": "Order Cabbage Soup.", "class": "EN", "surface": "plugin_text"}, "點一碗蔬菜湯。"))
            self.assertEqual("魔族", mt._authority_tables({"Daedra": "魔族"}, {}, {}, {"Plain": "魔族"})["Plain"])
        for reason in (
            mt.check_answer({"en": "Iron Sword", "terms": []}, "鐵劍\ufffd"),
            mt.check_answer({"en": "Iron Sword", "terms": []}, "鉄の剣"),
            mt.check_answer({"en": "以后", "terms": []}, "從此"),
            mt.check_answer({"en": "鼠标", "terms": []}, "鼠標"),
            tr.batch_problems("Iron Sword", "鐵劍\ufffd"),
            tr.batch_problems("Iron Sword", "鉄の剣"),
        ):
            self.assertTrue(reason is not None and mt._is_validation_rejection(reason), reason)
        with tempfile.TemporaryDirectory() as tmp3:
            cp3, gp3 = Path(tmp3) / "amb.json", Path(tmp3)
            cp3.write_text(json.dumps({"entries": {"Whiterun Bread": "白漫麵包", "Bake Whiterun Bread": "烤白漫麵包", "Eat Whiterun Bread": "吃白漫麵包", "Sell Whiterun Bread": "賣白漫麵包"},
                                       "ambiguous": {"Whiterun": {"雪漫": 2, "白漫": 3}, "Snowdrift City": {"雪漫城": 2, "冰城": 3}, "Frost Hold": {"雪漫堡": 2, "白漫堡": 3}},
                                       "lowercase_words": [], "case_counts": {}}, ensure_ascii=False), encoding="utf-8")
            rc3 = closure.Rules(official_cache=cp3)
            self.assertTrue(rc3.exact["Whiterun"] == "白漫" and "whiterun" not in rc3.ambiguous_keys and "whiterun" in rc3.index)
            ctx3 = types.SimpleNamespace(mo2=gp3, game=gp3, profile="P", profile_dir=gp3)
            with mock.patch.object(mt, "_overrides", return_value={}), mock.patch.object(tr, "load_dictionary", return_value={"Snowdrift City": "雪漫城"}), mock.patch.object(tr, "harvest_dictionary", return_value={"entries": {}}):
                pl3 = mt._queue_plan(ctx3, gp3, scan=types.SimpleNamespace(gaps=[], refill_gaps=[], japanese_gaps=[], heal_gaps=[], parsed=[], cache={}),
                                     official_loader=lambda *_: json.loads(cp3.read_text(encoding="utf-8")))
            self.assertEqual("白漫城", pl3["fixed"]["Snowdrift City"])
            self.assertEqual("白漫堡", pl3["fixed"].get("Frost Hold"))
            self.assertTrue("snowdrift city" not in pl3["ambiguous_keys"] and "frost hold" not in pl3["ambiguous_keys"] and "Frost Hold" not in {r["en"] for r in pl3["todo"]}
                            and "Whiterun" not in pl3["ambiguous"] and "Frost Hold" not in pl3["ambiguous"]
                            and "Snowdrift City" in pl3["ambiguous"] and not (set(pl3["official_entries"]) & set(pl3["ambiguous"])))
            with tempfile.TemporaryDirectory() as tmp4:
                p4 = Path(tmp4)
                txt4 = p4 / "M_english.txt"
                txt4.write_bytes(b"\xff\xfe" + "$KR\t한글 테스트\r\n".encode("utf-16-le"))
                cfg4 = p4 / "config.json"
                cfg4.write_text('{"pages":[{"content":[{"text":"한국어"}]}]}', encoding="utf-8")
                sc4 = types.SimpleNamespace(gaps=[], parsed=[], fill_record_winners={}, providers={}, strings=None,
                                          winners={"interface/translations/m_english.txt": ("M", txt4), "mcm/config/demo/config.json": ("M", cfg4)})
                r4 = fs.verify_final_winners(types.SimpleNamespace(profile="P"), scan=sc4, allowlist_path=p4 / "none.json", glyphs=None)
                self.assertEqual((False, 2, ["KOREAN_LEFT: 2 winning strings leak"]), (r4["ok"], r4["counts"]["korean_left"], r4["gate_problems"]))

    def test_ui_surface_glossary_terms_align_with_ui_taiwan_unify(self):
        with tempfile.TemporaryDirectory() as tmp:
            cp = Path(tmp) / "off.json"
            cp.write_text(json.dumps({
                "entries": {"Auto Save": "自動保存", "Enable Auto Save": "啟用自動保存", "Disable Auto Save": "停用自動保存", "Toggle Auto Save": "切換自動保存"},
                "ambiguous": {}, "lowercase_words": [], "case_counts": {},
            }, ensure_ascii=False), encoding="utf-8")
            tr._T6A.clear()
            try:
                ctx = types.SimpleNamespace(profile_dir=Path(tmp), official_cache=cp)
                vmad_exact = {"text": "Auto Save", "class": "EN", "surface": "vmad", "record": "QUST", "subrecord": "VMAD", "plugin": "M.esp"}
                vmad_comp = {**vmad_exact, "text": "Auto Save Options"}
                plug_comp = {**vmad_comp, "surface": "plugin_text", "record": "MESG", "subrecord": "FULL"}
                self.assertIsNone(tr._t6a_problem(ctx, vmad_exact, tr.taiwan_unify("自動保存", surface="vmad")))
                self.assertIsNone(tr._t6a_problem(ctx, vmad_comp, "自動儲存選項"))
                self.assertIsNotNone(tr._t6a_problem(ctx, vmad_comp, "自動保存選項"))
                self.assertIsNone(tr._t6a_problem(ctx, plug_comp, "自動保存選項"))
            finally:
                tr._T6A.clear()

    def test_round15_chs_s2twp_taiwan_unify_alignment(self):
        cl_rules, tw, amb = closure.Rules(), mt._taiwan_terms(), mt._ambiguous_examples()
        ok_cases = [
            ("耐力药水", "精力藥水", "plugin_text"), ("黄油面包", "奶油麵包", "plugin_text"),
            ("指南针图标", "羅盤圖示", "plugin_text"), ("界面布局", "介面排版", "vmad"),
            ("界面布局", "介面排版", "plugin_text"), ("重置默认配置", "重設預設設定", "vmad"),
            ("高级配置", "高階設定", "vmad"), ("高级配置", "高階配置", "plugin_text"),
            ("魔族剑", "魔族劍", "plugin_text"), ("魔族剑", "魔神劍", "plugin_text"),
            ("压缩包", "壓縮檔", "plugin_text"),
        ]
        for en, cht, surf in ok_cases:
            where = "QUST.VMAD M.esp" if surf == "vmad" else "WEAP.FULL M.esp"
            self.assertIsNone(mt.check_answer({"en": en, "terms": [], "where": where, "surface": surf}, cht, taiwan=tw, ambiguous=amb, surface=surf), (en, cht, surf))
            self.assertIsNone(cl_rules.problem({"en": en, "class": "CHS", "surface": surf}, cht), (en, cht, surf))
            self.assertFalse(mt._learned_answer_is_stale(en, cht, [], book_sources=(), taiwan=tw, ambiguous=amb, lowercase_words=(), ambiguous_keys=()), (en, cht))
        bad_cases = [
            ("耐力药水", "耐力藥水", "plugin_text"), ("黄油面包", "黃油麵包", "plugin_text"),
            ("指南针图标", "指南針圖示", "plugin_text"), ("界面布局", "介面佈局", "vmad"),
            ("高级配置", "高階配置", "vmad"), ("压缩包", "壓縮包", "plugin_text"),
            ("发型", "發型", "plugin_text"), ("头发", "頭發", "plugin_text"),
        ]
        for en, cht, surf in bad_cases:
            where = "QUST.VMAD M.esp" if surf == "vmad" else "WEAP.FULL M.esp"
            self.assertIsNotNone(mt.check_answer({"en": en, "terms": [], "where": where, "surface": surf}, cht, taiwan=tw, ambiguous=amb, surface=surf), (en, cht, surf))
            self.assertIsNotNone(cl_rules.problem({"en": en, "class": "CHS", "surface": surf}, cht), (en, cht, surf))
        self.assertTrue(mt._learned_answer_is_stale("耐力药水", "耐力藥水", [], book_sources=(), taiwan=tw, ambiguous=amb, lowercase_words=(), ambiguous_keys=()))
        prompt = json.loads(mt._batch_prompt([
            {"en": "耐力药水", "class": "CHS", "where": "ALCH.FULL M.esp"},
            {"en": "界面布局", "class": "CHS", "where": "QUST.VMAD M.esp"},
            {"en": "压缩包", "class": "CHS", "where": "MISC.FULL M.esp"},
        ], taiwan=tw))
        self.assertEqual([("精力藥水"), ("介面排版"), None], [it.get("s2twp_baseline") for it in prompt["items"]])

    def test_round16_chs_blocked_bases_ui_terms_bsa_fonts_skse_tween_gmst_and_long_book(self):
        cl_rules, tw, amb = closure.Rules(), mt._taiwan_terms(), mt._ambiguous_examples()
        for en, cht, surf in (("游戏佈局", "遊戲排版", "plugin_text"), ("游戏中的闲置动作", "遊戲中的待機動作", "plugin_text")):
            where = "WEAP.FULL M.esp"
            self.assertIsNone(mt.check_answer({"en": en, "terms": [], "where": where, "surface": surf}, cht, taiwan=tw, ambiguous=amb, surface=surf), (en, cht))
            self.assertIsNone(cl_rules.problem({"en": en, "class": "CHS", "surface": surf}, cht), (en, cht))
            self.assertFalse(mt._learned_answer_is_stale(en, cht, [], book_sources=(), taiwan=tw, ambiguous=amb, lowercase_words=(), ambiguous_keys=()), (en, cht))
        self.assertEqual("ambiguous Simplified conversion differs: 游戏", mt.check_answer({"en": "游戏中的闲置动作", "terms": [], "where": "WEAP.FULL M.esp"}, "玩耍中的待機動作", taiwan=tw, ambiguous=amb))
        ui_item = {"en": "Choose Button Scheme", "where": "QUST.VMAD M.esp", "surface": "vmad", "terms": [["Button Scheme", "按鈕配置"]]}
        self.assertIsNone(mt.check_answer(ui_item, "選擇按鈕設定", taiwan=tw, surface="vmad"))
        self.assertIsNone(mt.check_answer({"en": "Auto Save", "where": "QUST.VMAD M.esp", "surface": "vmad", "terms": []}, "自動儲存", taiwan=tw, exact="自動保存", surface="vmad"))
        self.assertFalse(mt._learned_answer_is_stale("Choose Button Scheme", "選擇按鈕設定", [["Button Scheme", "按鈕配置"]], book_sources=(), taiwan=tw, ambiguous=amb, lowercase_words=(), ambiguous_keys=()))
        ui_p = json.loads(mt._batch_prompt([{**ui_item, "class": "EN"}], taiwan=tw))
        self.assertEqual([["Button Scheme", "按鈕設定"]], ui_p["items"][0]["terms"])
        sc_hb = types.SimpleNamespace(gaps=[], refill_gaps=[], heal_gaps=[{"record": "BOOK", "text": "A " * 2000}])
        self.assertEqual({"A " * 2000}, mt._verified_long_book_sources(sc_hb))

    def test_round16_bsa_font_skse_tween_and_gmst_gates(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            ctx = types.SimpleNamespace(mo2=p / "mo2", game=p / "game", profile="P", profile_dir=p / "mo2/profiles/P")
            (ctx.mo2 / "mods/BsaFont/Interface").mkdir(parents=True)
            (ctx.mo2 / "mods/BsaFont/BsaFont.bsa").write_bytes(_t.bsa_file({
                "interface/fontconfig.txt": b'fontlib "Interface\\bsa_ui.swf"\n',
                "interface/bsa_ui.swf": swf(b"CWS", define_font("龍劍")),
            }))
            (ctx.mo2 / "mods/SkseBad/SKSE/Plugins/CommunityShaders/Translations").mkdir(parents=True)
            (ctx.mo2 / "mods/SkseBad/SKSE/Plugins/CommunityShaders/Translations/zh-tw.json").write_text('{"k": "这是简体"}', encoding="utf-8")
            (ctx.mo2 / "mods/SkseBad/Interface/tweenoptions").mkdir(parents=True)
            (ctx.mo2 / "mods/SkseBad/Interface/tweenoptions/menu.json").write_text('{"menuName": "設置"}', encoding="utf-8")
            (ctx.mo2 / "mods/SkseBad/LocGMST.esp").write_bytes(_t.plugin_bytes([_t.group("GMST", _t.record("GMST", 0x900, [_t.sub("EDID", _t.z("sLocalizedIcon")), _t.sub("DATA", _t.U32(1))]))], localized=True))
            (ctx.mo2 / "mods/SkseBad/Strings").mkdir(parents=True)
            (ctx.mo2 / "mods/SkseBad/Strings/LocGMST_english.strings").write_bytes(_t.strings_file([(1, "$asset.dds")]))
            ctx.profile_dir.mkdir(parents=True)
            (ctx.profile_dir / "modlist.txt").write_text("+SkseBad\n+BsaFont\n", encoding="utf-8")
            (ctx.profile_dir / "plugins.txt").write_text("*LocGMST.esp\n", encoding="utf-8")
            (ctx.game / "Data").mkdir(parents=True)
            sc = tr.scan_profile(ctx)
            fonts = fs.extract_profile_font_glyphs(sc)
            self.assertEqual(set("龍劍"), fonts["ui"])
            rep = fs.verify_final_winners(ctx, scan=sc, allowlist_path=p / "none.json")
            self.assertEqual((False, 1, 1, 0), (rep["ok"], rep["counts"]["simplified_left"], rep["counts"]["taiwan_unify_left"], rep["counts"]["raw_keys"]))

    def test_round18_smf_and_community_shaders_font_gates_and_corrupt_fontconfig(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            ctx = types.SimpleNamespace(mo2=p / "mo2", game=p / "game", profile="P", profile_dir=p / "mo2/profiles/P")
            (ctx.mo2 / "mods/UIFonts/Interface").mkdir(parents=True)
            (ctx.mo2 / "mods/UIFonts/Interface/fontconfig.txt").write_text('fontlib "Interface\\ui.swf"\n', encoding="utf-8")
            (ctx.mo2 / "mods/UIFonts/Interface/ui.swf").write_bytes(swf(b"FWS", define_font("龍啓用中文字型模組")))
            (ctx.game / "Data").mkdir(parents=True)
            (ctx.game / "Data/Skyrim - Interface.bsa").write_bytes(_t.bsa_file({
                "interface/fonts_en.swf": swf(b"FWS", define_font("AB")),
                "interface/fonts_cn.swf": swf(b"FWS", define_font("模組控制面板")),
            }))
            (ctx.mo2 / "mods/SMF/SKSE/Plugins/fonts").mkdir(parents=True)
            (ctx.mo2 / "mods/SMF/SKSE/Plugins/fonts/fa.ttf").write_bytes(ttf(include_f12=False, starts=(0xF0D7, 0xFFFF), ends=(0xF0D7, 0xFFFF)))
            (ctx.mo2 / "mods/SMF/SKSE/Plugins/SKSEMenuFramework.ini").write_text("[Fonts]\nPrimaryFont = Futura Condensed (EN)\nEnableChinese = false\n", encoding="utf-8")
            (ctx.mo2 / "mods/SMF/SKSE/Plugins/SKSEMenuFrameworkStrings.json").write_text('{"k": "模組 \uf0d7"}', encoding="utf-8")
            (ctx.mo2 / "mods/CS/Interface/CommunityShaders/Fonts").mkdir(parents=True)
            (ctx.mo2 / "mods/CS/Interface/CommunityShaders/Fonts/latin.ttf").write_bytes(ttf(include_f12=False))
            (ctx.mo2 / "mods/CS/SKSE/Plugins/CommunityShaders/Translations").mkdir(parents=True)
            (ctx.mo2 / "mods/CS/SKSE/Plugins/CommunityShaders/Translations/en.json").write_text('{"a": "漢字"}', encoding="utf-8")
            (ctx.mo2 / "mods/CS/SKSE/Plugins/CommunityShaders/SettingsUser.json").write_text('{"General": {"Language": "en"}}', encoding="utf-8")
            ctx.profile_dir.mkdir(parents=True)
            (ctx.profile_dir / "modlist.txt").write_text("+SMF\n+CS\n+UIFonts\n", encoding="utf-8")
            (ctx.profile_dir / "plugins.txt").write_text("", encoding="utf-8")
            bad = fs.verify_final_winners(ctx, allowlist_path=p / "none.json")
            self.assertEqual((False, 4), (bad["ok"], bad["counts"]["missing_glyphs"]))
            (ctx.mo2 / "mods/CS/SKSE/Plugins/CommunityShaders/Translations/en.json").write_text('{"_meta": {"language": "English", "locale": "en"}, "a": "Active"}', encoding="utf-8")
            (ctx.mo2 / "mods/CS/SKSE/Plugins/CommunityShaders/Translations/zh_TW.json").write_text('{"_meta": {"language": "繁體中文", "locale": "zh_TW"}, "a": "啟用"}', encoding="utf-8")
            bad_cs = fs.verify_final_winners(ctx, allowlist_path=p / "none.json")
            self.assertEqual((False, 4), (bad_cs["ok"], bad_cs["counts"]["missing_glyphs"]))
            (ctx.mo2 / "mods/SMF/SKSE/Plugins/SKSEMenuFramework.ini").write_text("[Fonts]\nPrimaryFont = Futura Condensed (CN) ; cn\nEnableChinese = true ; yes\n", encoding="utf-8")
            (ctx.mo2 / "mods/CS/SKSE/Plugins/CommunityShaders/SettingsUser.json").write_text('{"General": {"Language": "zh_TW"}}', encoding="utf-8")
            wf = p / "win"
            (wf / "Fonts").mkdir(parents=True)
            (wf / "Fonts/msjh.ttc").write_bytes(b"ttcf" + struct.pack(">HHI", 1, 0, 1) + struct.pack(">I", 16) + ttf(include_f12=False, starts=(ord("啟"), ord("用")), ends=(ord("啟"), ord("用")), base=16))
            with mock.patch.dict("os.environ", {"WINDIR": str(wf)}):
                bad_cmt = fs.verify_final_winners(ctx, allowlist_path=p / "none.json")
                self.assertEqual((False, 2), (bad_cmt["ok"], bad_cmt["counts"]["missing_glyphs"]))
                (ctx.mo2 / "mods/SMF/SKSE/Plugins/SKSEMenuFramework.ini").write_text("[Fonts]\nPrimaryFont = Futura Condensed (CN)\nEnableChinese = true\n", encoding="utf-8")
                (ctx.mo2 / "mods/CS/SKSE/Plugins/CommunityShaders/SettingsUser.json").write_text('{"General": {"Language": "zh_CN"}}', encoding="utf-8")
                bad_lang = fs.verify_final_winners(ctx, allowlist_path=p / "none.json")
                self.assertEqual((False, 2), (bad_lang["ok"], bad_lang["counts"]["missing_glyphs"]))
                (ctx.mo2 / "mods/CS/SKSE/Plugins/CommunityShaders/SettingsUser.json").write_text('{"General": {"Language": "zh_TW"}}', encoding="utf-8")
                (ctx.mo2 / "mods/SMF/SKSE/Plugins/FollowerEquipControl/Localization").mkdir(parents=True)
                fec = ctx.mo2 / "mods/SMF/SKSE/Plugins/FollowerEquipControl/Localization/en.ini"
                fec.write_text("[S]\nk = 模組\n", encoding="utf-8")
                ok_rep = fs.verify_final_winners(ctx, allowlist_path=p / "none.json")
                self.assertEqual((True, 0, 0), (ok_rep["ok"], ok_rep["counts"]["missing_glyphs"], ok_rep["counts"]["english_left"]))
                fec.write_text("[S]\nk = 龍\n", encoding="utf-8")
                fec_miss = fs.verify_final_winners(ctx, allowlist_path=p / "none.json")
                self.assertEqual((False, 1), (fec_miss["ok"], fec_miss["counts"]["missing_glyphs"]))
            (bad_ttc := p / "bad.ttc").write_bytes(b"ttcf" + struct.pack(">HHI", 1, 0, 0xFFFFFFFF) + struct.pack(">I", 16))
            self.assertIsNone(fs._cached_ttf(bad_ttc))
            tw = mt._taiwan_terms()
            self.assertEqual((True, True), (mt._is_ui_item({"where": "skse.value a.json"}), mt._is_ui_item({"where": "tween.value b.json"})))
            self.assertEqual([[["Button Scheme", "按鈕設定"]]], [it["terms"] for it in json.loads(mt._batch_prompt([{"en": "Choose Button Scheme", "where": "skse.value a.json", "class": "EN", "terms": [["Button Scheme", "按鈕配置"]]}], taiwan=tw))["items"]])
            self.assertIsNone(mt.check_answer({"en": "Auto Save", "where": "tween.value b.json", "terms": []}, "自動儲存", taiwan=tw, exact="自動保存"))
            # Corrupt BSA holding fontconfig.txt raises ValueError cleanly
            (ctx.mo2 / "mods/UIFonts/Interface/fontconfig.txt").unlink()
            bad_bsa = _t.bsa_file({"interface/fontconfig.txt": b"A" * 64}, compressed=True, version=104)
            (ctx.mo2 / "mods/UIFonts/Bad.bsa").write_bytes(bad_bsa[:-16] + b"\x00" * 16)
            with self.assertRaisesRegex(ValueError, "interface/fontconfig.txt: unreadable"):
                fs.extract_profile_font_glyphs(tr.scan_profile(ctx))

    def test_final_english_report_prints_new_counts(self):
        with tempfile.TemporaryDirectory() as root, io.StringIO() as out:
            ctx = types.SimpleNamespace(profile_dir=Path(root), dry=False, profile="P", _go_report={})
            counts = {"english_left": 0, "japanese_left": 0, "raw_keys": 0, "translation_file_problems": 0, "mojibake_left": 1, "taiwan_unify_left": 2, "missing_glyphs": 3}
            with mock.patch("modops_finalscan.verify_final_winners", return_value={"ok": False, "counts": counts}), contextlib.redirect_stdout(out):
                modops.final_english_report(ctx)
            self.assertIn("FAIL; english_left=0 japanese_left=0 raw_keys=0 translation_file_problems=0 mojibake_left=1 taiwan_unify_left=2 missing_glyphs=3", out.getvalue())


if __name__ == "__main__":
    unittest.main()

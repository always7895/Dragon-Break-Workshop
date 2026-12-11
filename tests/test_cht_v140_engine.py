"""CHT v1.4.0 engine: record types, decoding, healing, VMAD, Taiwan unification and SKSE UI surfaces."""
import json, os, shutil, struct, tempfile, time, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
import test_smoke_translate as ts
from test_smoke_translate import U32, bsa_file, group, plugin_bytes, record, sub, z
import modops, modops_closure as cl, modops_finalscan as fs, modops_model_translate as mt, modops_translate as tr, modops_vfs_engine as vfs

def wstr(text):
    raw = text.encode("utf-8")
    return struct.pack("<H", len(raw)) + raw

def vmad(mod_name="My Mod", pages=("General", "$KEY"), version=5, tail=b"\x02\x00FRAGMENT-TAIL\x00\x01"):
    props = [wstr("ModName") + b"\x02\x01" + wstr(mod_name), wstr("SomeInt") + b"\x03\x01" + struct.pack("<i", 7),
             wstr("Pages") + b"\x0c\x01" + struct.pack("<I", len(pages)) + b"".join(wstr(p) for p in pages),
             wstr("Refs") + b"\x0b\x01" + struct.pack("<I", 1) + b"\0" * 8, wstr("Flag") + b"\x05\x01\x01"]
    return struct.pack("<hhH", version, 2, 1) + wstr("MyMCM") + b"\x00" + struct.pack("<H", len(props)) + b"".join(props) + tail

def texts(path):
    return {(t[2], t[1], t[3], t[4]): tr.decode_text(t[5]) for t in tr.read_plugin_text(path)["texts"] if not isinstance(t[5], int)}

class PureEngine(unittest.TestCase):
    def test_decode_repair_and_classify(self):
        for raw, exp in ((b"Boethiah\x92s Pillow Book", "Boethiah's Pillow Book"), (b"You\x92ll", "You'll"), (b"Hmm\x85if Bal", "Hmm...if Bal"),
                         (b"He said \x93Wait\x85\x94", 'He said "Wait..."'), (b"\xc9p\xe9e", "Épée"),
                         ("前廳".encode("cp950"), "前廳"), ("前臂".encode("cp950"), "前臂"),
                         ("Quest: 前".encode("cp950"), "Quest: 前"), ("Skyrim就".encode("cp950"), "Skyrim就"), ("Skyrim與".encode("cp950"), "Skyrim與"),
                         (b"experiment\xb4s outcome", "experiment's outcome"), (b"fianc\xe9", "fiancé"), (b"\xcc\xee\xf0\xee\xe7\xed\xfb\xe9 \xef\xe0\xf3\xea", "Морозный паук"),
                         (b"fianc\xe9\x92s", "fiancé's"), (b"He said \x93caf\xe9\x94", 'He said "café"'), (b"prot\xe9g\xe9\x92s ring", "protégé's ring"), (b"He said \x93\xc9p\xe9e\x94", 'He said "Épée"'),
                         ("鐵劍".encode("cp950"), "鐵劍"), ("鐵劍".encode("utf-8") + b"\0junk", "鐵劍"), ("\ufeff鐵劍".encode("utf-8"), "鐵劍")):
            self.assertEqual(exp, tr.decode_text(raw), raw)
        for bad, fixed in (("Boethiah抯 Pillow Book", "Boethiah's Pillow Book"), ("Hmm卛f", "Hmm...if"), ("flamb嶮!", "flambéd!"), ("experiment愀 outcome", "experiment's outcome"),
                           ("I抎 do it", "I'd do it"), ("don抰", "don't"), ("O払rien", "O'Brien"), ("Wait匢", "Wait...I")):
            self.assertEqual((fixed, True), (tr.repair_mojibake_text(bad), tr.is_mojibake_text(bad)), bad)
        for txt, moj in (("????????????", True), ("？？？", True), ("a\ufffdb", True), ("Ìîðîçíûé ïàóê", True), ("What??", False), ("fiancé", False),
                         ("risqué", False), ("flambée", False), ("café", False), ("鐵劍", False), ("NPC鐵劍", False), ("Lv鐵", False), ("NPC鐵", False),
                         ("DLC區", False), ("Mod就", False), ("SkyUI帽", False), ("TrueHUD尋", False), ("Skyrim與", False), ("RaceMenu儲", False), ("", False)):
            self.assertEqual(moj, tr.is_mojibake_text(txt), txt)
        for benign in ("NPC鐵劍", "DLC區", "Mod就", "SkyUI帽", "TrueHUD尋", "Skyrim與", "RaceMenu儲"):
            self.assertEqual(benign, tr.repair_mojibake_text(benign), benign)
        for txt, cls, src in (("fiancé", "EN", "EN"), ("risqué", "EN", "EN"), ("flambée", "EN", "EN"), ("Épée", "OTHER", "OTHER"), ("Морозный паук", "OTHER", "EN"),
                              ("123 - 4", "OTHER", "OTHER"), ("鐵劍", "CHT", "CHT"), ("Iron Sword", "EN", "EN")):
            self.assertEqual((cls, src), (tr.classify(txt), tr.classify_source(txt)), txt)

    def test_taiwan_unify_protect_scope_placeholders_and_idempotence(self):
        u = tr.taiwan_unify
        self.assertEqual("魔神的法力值與精力在天際，高級結界術，進階設定，演算法 算法 <Alias=魔族>·…—", u("魔族的魔力值與耐力在天霜，高級結界術，高級設定，演算法 算法 <Alias=魔族>・⋯─\ufeff"))
        self.assertEqual(("魔神與聖靈", "魔族與創世神"), (u("魔族與創世神"), u("魔族與創世神", include_owner=False)))
        self.assertEqual(("這只是設置常規", "這只是設定一般", "介面地圖標記與非常規律"), (u("這只是設置常規"), u("這只是設置常規", surface="vmad"), u("界麵地圖示記與非常規律")))
        self.assertEqual(("高級配置", "進階設定", "進階設定", "進階設定"), (u("高級配置"), u("高級配置", surface="mcm_config"), u("高級配置", surface="vmad"), u("高級配置", surface="skse_ui")))
        self.assertEqual(("Plain ・ text", None, "[pagebreak]魔神<b 魔族> %s", "這只在裡面"), (u("Plain ・ text"), u(None), u("[pagebreak]魔族<b 魔族> %s"), u("這只在裏面")))
        rules = json.loads(tr.TAIWAN_UNIFY_PATH.read_text(encoding="utf-8"))
        self.assertEqual("modops.cht-taiwan-unify.v1", rules["schema"])
        for val in (*rules["owner_pairs"].values(), *rules["common_pairs"].values(), *rules["ui_only_pairs"].values(), *rules["protect"]):
            for surf in ("plugin", "mcm_config"):
                self.assertEqual(u(val, surface=surf), u(u(val, surface=surf), surface=surf), val)
        self.assertEqual({"Daedra": "魔神"}, tr.usable_dictionary({"Daedra": "魔族"})[0])
        self.assertEqual(("魔族", "魔神"), (tr._translation_for("Daedra", {"Daedra": "魔族"}), tr._translation_for("Daedra", {"Daedra": "魔族"}, "plugin")))
        self.assertEqual("凱恩之和平", tr._translation_for("Kyne抯 Peace", {"Kyne's Peace": "凱恩之和平"}, "plugin"))
        self.assertEqual(("虎人", "於地圖標示", "發現羅納維德\r\n卷II", "厚顏無恥！", "亞歷山大·西蒙"),
                         (u("凱季特人"), u("於地圖標示"), u("發現羅納維德\r\n卷Ⅱ"), u("厚顏無恥\u200b！"), u("亞歷山大•西蒙")))
        for protected in ("富有忍耐力", "諾德人的外來神祇", "適配護甲"):
            self.assertEqual(protected, u(protected))
        self.assertEqual(("版面配置", "非均質過濾", "魔神"), (u("版面配置", surface="vmad"), u("非均質過濾", surface="vmad"), u("魔族外來神")))
        self.assertEqual((None, None, None, "這是簡體測試", "魔神"),
                         (tr._translation_for("我不想干涉別人的家事。", {}, "localized_strings"),
                          tr._translation_for("皮製高級煉金護腕", {}, "localized_strings"),
                          tr._translation_for("開啟所選項目", {}, "skse_ui"),
                          tr._translation_for("這是简体測試", {}, "plugin"),
                          tr._translation_for("魔族", {}, "plugin")))
        for prose in ("仰頭發出無言的勝利呼喊", "明白發生什麼事", "羅盤設定會另存為獨立的預設。", "以奇異、肅穆的隊列被帶往"):
            self.assertEqual(prose, u(prose))
        self.assertEqual("就緒佇列", u("就緒隊列", surface="skse_ui"))
        self.assertEqual(("全螢幕", "全螢幕模式", "聖地鎮", "聖地鎮", "冬堡"), (u("全屏幕"), u("全屏幕模式"), u("海爾根鎮"), u("赫爾根鎮"), u("冬駐堡")))
        self.assertEqual(("星圖標誌", "藍圖標示", "地圖標籤", "任務圖示"), (u("星圖標誌"), u("藍圖標示"), u("地圖標籤"), u("任務圖標")))
        self.assertEqual(("地圖標記", None), (tr.glossary_term_value("Map Marker", "地圖標記", mainland_terms=("圖標",)), tr.glossary_term_value("Map Icon", "地圖圖標", mainland_terms=("圖標",))))
        self.assertEqual((None, None), (tr._translation_for("铁\ufffd剑", {"Iron": "鐵"}, "plugin"), tr._translation_for("雪漫\ufffd城", {"Iron": "鐵"}, "plugin")))
        self.assertEqual(({}, {}, {}), (
            tr.fill_strings(ts.strings_file([(1, "铁\ufffd剑"), (2, "雪漫\ufffd城")]), "strings", {"Iron": "鐵"})[1],
            tr.fill_translation_txt(b"\xff\xfe" + "$A\t铁\ufffd剑\r\n$B\t雪漫\ufffd城\r\n".encode("utf-16-le"), {"Iron": "鐵"})[1],
            tr.fill_mcm_config('{"pages":[{"content":[{"text":"铁\ufffd剑"},{"text":"雪漫\ufffd城"}]}]}'.encode("utf-8"), {"Iron": "鐵"})[1],
        ))
        self.assertEqual(("模糊算法", "模糊演算法", "按你們的算法", "計算法術傷害", "計算法力消耗"),
                         (u("模糊算法"), u("模糊算法", surface="skse_ui"), u("按你們的算法"), u("計算法術傷害", surface="skse_ui"), u("計算魔力消耗", surface="skse_ui")))
        self.assertEqual(("酸奶油", "鮭魚乾", "晨風盔", "目前面", "梭默認為他也許", "大敵當前", "立方體端口", "操作連接埠"),
                         (u("酸黃油"), u("三文魚幹"), u("塵風盔"), u("當前麵"), u("梭默認為他也許"), u("大敵當前"), u("立方體端口"), u("操作端口", surface="skse_ui")))
        for surf in ("plugin", "skse_ui"):
            for txt in ("計算魔力消耗", "計算法術傷害", "酸黃油", "三文魚幹", "塵風盔", "當前麵", "梭默認為他也許", "大敵當前", "操作端口"):
                once = u(txt, surface=surf)
                self.assertEqual(once, u(once, surface=surf), (surf, txt))

    def test_vmad_round_trip_and_safe_skips(self):
        tail = b"\x02\x00FRAGMENT-TAIL\x00\x01"
        payload = vmad(tail=tail)
        self.assertEqual([b"My Mod"], [s[2] for s in tr._vmad_spans(payload)])
        new, count = tr._vmad_rewrite(payload, {0: "我的模組"})
        self.assertEqual((1, [b"\xe6\x88\x91\xe7\x9a\x84\xe6\xa8\xa1\xe7\xb5\x84"], True), (count, [s[2] for s in tr._vmad_spans(new)], new.endswith(tail)))
        self.assertEqual(payload, tr._vmad_rewrite(new, {0: "My Mod"})[0])
        self.assertEqual((payload, 0), tr._vmad_rewrite(payload, {0: "$Bad"}))
        self.assertEqual((payload, 0), tr._vmad_rewrite(payload, {0: "x" * 65536}))
        props = [wstr("EmptyProp") + b"\x00\x01", wstr("ModName") + b"\x02\x01" + wstr("My Mod")]
        with_none = struct.pack("<hhH", 5, 2, 1) + wstr("MyMCM") + b"\x00" + struct.pack("<H", len(props)) + b"".join(props) + tail
        self.assertEqual([b"My Mod"], [s[2] for s in tr._vmad_texts(with_none)])
        rew, rcnt = tr._vmad_rewrite(with_none, {0: "我的模組"})
        self.assertEqual((1, ["我的模組".encode()]), (rcnt, [s[2] for s in tr._vmad_texts(rew)]))
        v4 = vmad(version=4, tail=tail)
        self.assertEqual([b"My Mod"], [s[2] for s in tr._vmad_spans(v4)])
        v4_rew, v4_cnt = tr._vmad_rewrite(v4, {0: "我的模組"})
        self.assertEqual((1, True), (v4_cnt, v4_rew.endswith(tail)))
        for broken in (vmad(version=3), payload[:20], payload.replace(b"\x05\x01\x01", b"\x07\x01\x01")):
            self.assertEqual(([], (broken, 0)), (tr._vmad_texts(broken), tr._vmad_rewrite(broken, {0: "x"})))

    def test_skse_ui_json_ini_bsa_pex_fonts_and_config(self):
        en_json = '{\n    "_meta": {\n        "language": "English"\n    },\n    "common.active": "Active",\n    "common.esc": "Say \\"hi\\"",\n    "cs.keep": "Unlisted"\n}\n'
        data, changed = tr.fill_skse_ui(en_json.encode("utf-8"), "skse/plugins/communityshaders/translations/en.json", {"Active": "啟用", "English": "英文", 'Say "hi"': "說「嗨」"})
        out = data.decode("utf-8")
        self.assertEqual(({"Active": "啟用", 'Say "hi"': "說「嗨」"}, "English", "啟用"), (changed, json.loads(out)["_meta"]["language"], json.loads(out)["common.active"]))
        self.assertEqual([ln for ln in en_json.splitlines() if "Active" not in ln and "hi" not in ln], [ln for ln in out.splitlines() if "啟用" not in ln and "嗨" not in ln])
        ini = "\ufeffsNoTravelPackMessage=You cannot fast travel without a travel pack. \r\nbEnableOnlyOnSurvivalEnabled=false\r\n; sNote=Travel pack removed.\r\n"
        data, changed = tr.fill_skse_ui(ini.encode("utf-8"), "skse/plugins/journeyman.ini", {"You cannot fast travel without a travel pack.": "沒有旅行包無法快速旅行。", "false": "否"})
        self.assertEqual(("\ufeffsNoTravelPackMessage=沒有旅行包無法快速旅行。 \r\nbEnableOnlyOnSurvivalEnabled=false\r\n; sNote=Travel pack removed.\r\n", 1), (data.decode("utf-8"), len(changed)))
        self.assertEqual("Name = [npc]的[ashpile]\n", tr.fill_skse_ui(b"Name = [npc]'s [ashpile]\n", "skse/plugins/po3_namethoseashpiles.ini", {})[0].decode())
        tweaks_in = b"[Tweaks]\nSit To Wait = True\nScreenshot Directory = Default\nSilent Sneak Power Attacks = False\nsSitToWaitMessage = You cannot wait while standing.\n"
        tweaks_out, tweaks_chg = tr.fill_skse_ui(tweaks_in, "skse/plugins/po3_tweaks.ini", {"True": "是", "Default": "預設", "False": "否", "You cannot wait while standing.": "站立時無法等待。"})
        self.assertEqual((b"[Tweaks]\nSit To Wait = True\nScreenshot Directory = Default\nSilent Sneak Power Attacks = False\nsSitToWaitMessage = " + "站立時無法等待。\n".encode(), {"You cannot wait while standing.": "站立時無法等待。"}), (tweaks_out, tweaks_chg))
        cs_rel = "skse/plugins/communityshaders/translations/en.json"
        for payload in (json.dumps({"_meta": {"version": 1}, ":": "Active", "common.ok": "OK"}, indent=2).encode("utf-8"),
                        json.dumps({"version": 1, ":": "Active", "common.ok": "OK"}).encode("utf-8")):
            jdata, jchg = tr.fill_skse_ui(payload, cs_rel, {"Active": "啟用", "OK": "確定"})
            self.assertEqual(("啟用", "確定", {"Active": "啟用", "OK": "確定"}), (json.loads(jdata.decode("utf-8"))[":"], json.loads(jdata.decode("utf-8"))["common.ok"], jchg))
        arr_in = json.dumps({"arr": ["a", ":", "Active"], "common.ok": "OK"}, indent=2).encode("utf-8")
        arr_out, arr_chg = tr.fill_skse_ui(arr_in, cs_rel, {"Active": "啟用", "OK": "確定"})
        self.assertEqual((["a", ":", "Active"], "確定", {"OK": "確定"}), (json.loads(arr_out.decode("utf-8"))["arr"], json.loads(arr_out.decode("utf-8"))["common.ok"], arr_chg))
        self.assertEqual((b"x=Active\n", {}), tr.fill_skse_ui(b"x=Active\n", "skse/plugins/unlisted.ini", {"Active": "啟用"}))
        with tempfile.TemporaryDirectory() as tmp:
            arc = Path(tmp) / "Scripts.bsa"
            arc.write_bytes(bsa_file({"scripts/fec_mcm.pex": b"pex", "scripts/other.pex": b"x", "strings/a_english.strings": ts.strings_file([(1, "A")])}))
            found = tr._bsa_resources(arc)
            self.assertEqual((["scripts/fec_mcm.pex", "strings/a_english.strings"], "fec_mcm", b"pex"), (sorted(found), found["scripts/fec_mcm.pex"].stem, found["scripts/fec_mcm.pex"].read_bytes()))
        self.assertTrue(("Photo Mode ", "Interface/PhotoMode/fonts.ini", frozenset({"fonts"})) in tr._CHT_FONT_TARGETS)
        self.assertEqual({"fonts": tr._CHT_SKSE_FONT}, tr._patch_cht_font_ini(b"[Fonts]\nsFont = Arial.ttf\n", frozenset({"fonts"}))[1])
        self.assertTrue(isinstance(tr.PEX_NOTIFICATIONS["fec_mcm"], tuple) and len(tr.PEX_NOTIFICATIONS) == 43 and tr.CE_TRANSLATIONS["heavyarmor"] == "重甲")
        mcm = json.dumps({"pages": [{"content": [{"text": "TrueHUD"}, {"text": "FEC"}, {"text": "Unknown_Id"}]}]}).encode()
        self.assertEqual({"TrueHUD": "真實HUD", "FEC": "冰凍"}, tr.fill_mcm_config(mcm, {"TrueHUD": "真實HUD", "FEC": "冰凍", "Unknown_Id": "x"})[1])

    def test_localize_overwrite_ui_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            mo2, bak = Path(tmp), Path(tmp) / "bak"
            target = mo2 / "overwrite" / tr.MCM_UNLOCKED_JSON
            target.parent.mkdir(parents=True)
            raw = json.dumps({"X::A Matter of Time": {"Disabled": False, "Name": "A Matter of Time", "Position": 5}, "Y::$KEY": {"Name": "$KEY"}}, indent=4).encode()
            target.write_bytes(raw)
            (target.parent / "CompareEquipmentNG_translation.ini").write_text("HeavyArmor = Heavy\n", encoding="utf-8")
            self.assertEqual(2, tr.localize_overwrite_ui_files(mo2, bak, dictionary={"A Matter of Time": "時間問題"}))
            doc = json.loads(target.read_text(encoding="utf-8"))
            self.assertEqual(("時間問題", "$KEY", raw, 0), (doc["X::A Matter of Time"]["Name"], doc["Y::$KEY"]["Name"], (bak / (target.name + ".orig")).read_bytes(),
                                                             tr.localize_overwrite_ui_files(mo2, bak, dictionary={"A Matter of Time": "時間問題"})))
            self.assertEqual(0, tr.localize_overwrite_ui_files(mo2 / "absent"))

class ProfileEngine(ts._ProfileBase, unittest.TestCase):
    def install(self, res, mods, plugins):
        for item in res["files"]:
            self.mod(tr.FILL_MOD, {Path(item["path"]).name: Path(item["path"]).read_bytes()})
        for item in res["resource_files"]:
            self.mod(tr.FILL_MOD, {item["relative"]: Path(item["path"]).read_bytes()})
        self.profile([tr.FILL_MOD, *mods], [*plugins, *(Path(i["path"]).name for i in res["files"])])

    def fill(self, dictionary, name="out"):
        return tr.build_cht_fill(self.ctx, dictionary, self.base / name / tr.FILL_NAME)

    def test_new_record_types_and_gmst_filter_fill(self):
        gm = lambda fid, edid, data: record("GMST", fid, [sub("EDID", z(edid)), sub("DATA", data)])
        groups = [group("RACE", record("RACE", 0x800, [sub("EDID", z("KwamaRace")), sub("FULL", z("Kwama")), sub("DESC", z("A burrowing race.")), sub("DATA", b"\1" * 8)])),
                  group("FACT", record("FACT", 0x801, [sub("EDID", z("Guild")), sub("FULL", z("Guild")), sub("RNAM", U32(0)), sub("MNAM", z("Member")), sub("FNAM", z("Member"))])),
                  group("PERK", record("PERK", 0x802, [sub("EDID", z("P")), sub("FULL", z("Perk")), sub("EPF2", z("Harvest"))])),
                  group("LSCR", record("LSCR", 0x803, [sub("EDID", z("L")), sub("DESC", z("Loading tip."))])),
                  group("GMST", gm(0x804, "sHello", z("Hello World")) + gm(0x805, "fSpeed", struct.pack("<f", 1.5)) + gm(0x806, "sIcon", z("textures\\icon.dds"))
                        + gm(0x807, "sNumber", z("123")) + gm(0x808, "iCount", U32(1)) + gm(0x809, "sMesh", z("meshes/a.nif")) + gm(0x80A, "sVDSGManual", z("VDSG MANUAL")))]
        self.mod("Kwama", {"Kwama.esp": plugin_bytes(groups), "LocGMST.esp": plugin_bytes([group("GMST", gm(0x900, "sLocalizedIcon", U32(1)) + gm(0x901, "sLocalizedText", U32(2)))], localized=True),
                            "Strings/LocGMST_english.strings": ts.strings_file([(1, "foo.dds"), (2, "Loc Tip")])})
        self.profile(["Kwama"], ["Kwama.esp", "LocGMST.esp"])
        got = texts(self.mo2 / "mods/Kwama/Kwama.esp")
        self.assertEqual({("RACE", 0x800, "FULL", 0): "Kwama", ("RACE", 0x800, "DESC", 0): "A burrowing race.", ("FACT", 0x801, "FULL", 0): "Guild", ("FACT", 0x801, "MNAM", 0): "Member",
                          ("FACT", 0x801, "FNAM", 0): "Member", ("PERK", 0x802, "FULL", 0): "Perk", ("PERK", 0x802, "EPF2", 0): "Harvest", ("LSCR", 0x803, "DESC", 0): "Loading tip.",
                          ("GMST", 0x804, "DATA", 0): "Hello World"}, got)
        self.assertTrue(tr.RECORD_SUBRECORDS["AVIF"] == ("FULL", "DESC") and b"RACE" in tr._LOCALIZED_TEXT_LAYOUTS and b"PERK" not in tr._LOCALIZED_TEXT_LAYOUTS)
        res = self.fill({"Hello World": "哈囉世界", "Kwama": "誇瑪", "Member": "成員", "Harvest": "採集", "Loading tip.": "載入提示。", "Loc Tip": "在地提示"})
        filled = texts(Path(res["files"][0]["path"]))
        self.assertEqual({("GMST", 0x804, "DATA", 0): "哈囉世界", ("RACE", 0x800, "FULL", 0): "誇瑪", ("FACT", 0x801, "MNAM", 0): "成員", ("FACT", 0x801, "FNAM", 0): "成員", ("PERK", 0x802, "EPF2", 0): "採集",
                          ("LSCR", 0x803, "DESC", 0): "載入提示。"}, {k: v for k, v in filled.items() if v != got.get(k)})
        self.assertFalse(any(k[1] in (0x805, 0x806, 0x807, 0x808, 0x809, 0x80A) for k in filled))
        self.assertEqual([], [g for g in tr.scan_profile(self.ctx).gaps if g["text"] == "foo.dds"])
        str_out = next(r["path"] for r in res["resource_files"] if r["surface"] == "localized_strings")
        self.assertEqual({1: "foo.dds", 2: "在地提示"}, {k: tr.decode_text(v) for k, v in tr.parse_strings(Path(str_out).read_bytes(), "strings").items()})

    def test_corrupted_records_heal_and_cht_unify_survive_refill(self):
        npc = lambda fid, full, edid=None: record("NPC_", fid, [sub("EDID", z(edid or f"N{fid:X}")), sub("FULL", full if isinstance(full, bytes) else z(full))])
        weap = lambda fid, edid, full: record("WEAP", fid, [sub("EDID", z(edid)), sub("FULL", z(full))])
        self.mod("Base", {"Master.esm": plugin_bytes([group("NPC_", npc(0x800, "鐵劍") + npc(0x801, "Boethiah's Pillow Book") + npc(0x803, "魔族護甲") + npc(0x804, "雪精靈", "SkinNakedSnowElf")), group("WEAP", weap(0x806, "W6", "鐵劍"))])})
        self.mod("EasyNPC", {"Easy.esp": plugin_bytes([group("NPC_", npc(0x800, "????????????") + npc(0x801, "Boethiah抯 Pillow Book") + npc(0x802, b"Kyne\x92s Peace\0") + npc(0x01000805, "??????", "SkinNakedSnowElfPatched")),
                                                       group("WEAP", weap(0x806, "W6", "铁\ufffd剑") + weap(0x01000807, "W7", "铁\ufffd盾"))], masters=["Master.esm"])})
        self.profile(["EasyNPC", "Base"], ["Master.esm", "Easy.esp"])
        dictionary = {"Boethiah's Pillow Book": "波伊西亞的枕邊書", "Kyne's Peace": "凱恩之和平"}
        res = self.fill(dictionary)
        want = {0x800: "鐵劍", 0x801: "波伊西亞的枕邊書", 0x802: "凱恩之和平", 0x803: "魔神護甲", 0x805: "雪精靈", 0x806: "鐵劍"}
        got = {fid: t for p in res["files"] for (_r, fid, s, _n), t in texts(Path(p["path"])).items() if s == "FULL"}
        self.assertEqual(want, got)
        self.assertFalse(0x807 in got or any("\ufffd" in v for v in got.values()))
        self.install(res, ["EasyNPC", "Base"], ["Master.esm", "Easy.esp"])
        sc, *_ = tr._scan_with_prior_fill(self.ctx, self.base / "absent.json")
        again = tr.build_cht_fill(self.ctx, dictionary, self.base / "again" / tr.FILL_NAME, scan=sc)
        self.assertEqual(want, {fid: t for p in again["files"] for (_r, fid, s, _n), t in texts(Path(p["path"])).items() if s == "FULL"})
        # Phase 2B: the validated-targets rescan reuses the first pass's parsed plugins and equals a fresh scan
        src = tr.scan_profile(self.ctx)
        targets = tr._validated_installed_fill_targets(src, dictionary)
        with mock.patch.object(tr, "read_plugin_text", side_effect=AssertionError("unchanged plugin parsed twice")):
            reused = tr.scan_profile(self.ctx, validated_targets=targets, prior=src)
        fresh = tr.scan_profile(self.ctx, validated_targets=targets)
        state = lambda s: [s.gaps, s.refill_gaps, s.heal_gaps, s.japanese_gaps, s.fill_source_positions, s.record_winners, s.patch_skip, s.ja_plugins, sorted(s.occurrences.items()), {k: v for k, v in s.report.items() if k != "seconds"}]
        self.assertTrue(any(targets.values()) and state(reused) == state(fresh) and [p["record"] for p in reused.parsed] == [p["record"] for p in src.parsed])
        os.utime(easy := self.mo2 / "mods/EasyNPC/Easy.esp", ns=(easy.stat().st_atime_ns, easy.stat().st_mtime_ns + 10**9))  # a plugin rewritten between the passes is parsed again
        moved = tr.scan_profile(self.ctx, validated_targets=targets, prior=src)
        self.assertEqual([False, True], [moved.parsed[i]["record"] is src.parsed[i]["record"] for i in (next(i for i, p in enumerate(src.parsed) if p["name"] == "Easy.esp"), 0)])

    def test_vmad_mcm_strings_fill_skse_resources_and_pipeline(self):
        qust = record("QUST", 0x800, [sub("EDID", z("MyMCMQuest")), sub("VMAD", vmad()), sub("FULL", z("My Quest"))])
        self.mod("MCM Mod", {"MCM.esp": plugin_bytes([group("QUST", qust)]), "SKSE/Plugins/journeyman.ini": b"sTravelPackRemoveMessage=Travel pack removed.\n",
                             "SKSE/Plugins/CommunityShaders/Themes/Dark.json": b'{"DisplayName": "Dark Theme", "Version": "1.0"}'})
        self.profile(["MCM Mod"], ["MCM.esp"])
        sc = tr.scan_profile(self.ctx)
        self.assertEqual({("vmad", "My Mod"), ("plugin_text", "My Quest"), ("skse_ui", "Dark Theme"), ("skse_ui", "Travel pack removed.")}, {(g["surface"], g["text"]) for g in sc.gaps})
        dictionary = {"My Mod": "我的高級模組", "My Quest": "我的任務", "Travel pack removed.": "旅行包已移除。", "Dark Theme": "深色主題"}
        res = tr.build_cht_fill(self.ctx, dictionary, self.base / "out" / tr.FILL_NAME, scan=sc)
        fill = tr.read_plugin_text(Path(res["files"][0]["path"]))
        self.assertEqual(["我的進階模組"], [tr.decode_text(t[5]) for t in fill["texts"] if t[3] == "VMAD"])
        body = tr._open_plugin(Path(res["files"][0]["path"]), lambda mm, size: [p for t, p in tr.iter_subrecords(tr._record_body(mm, *next((r[0], r[4], r[2]) for r, _ in tr._record_paths(mm, size, tr.read_tes4(mm, size)["start"])))) if t == b"VMAD"])
        self.assertTrue(body[0].endswith(b"\x02\x00FRAGMENT-TAIL\x00\x01"))
        skse = {r["relative"]: Path(r["path"]).read_text(encoding="utf-8") for r in res["resource_files"] if r["surface"] == "skse_ui"}
        self.assertEqual({"SKSE/Plugins/journeyman.ini": "sTravelPackRemoveMessage=旅行包已移除。\n", "SKSE/Plugins/CommunityShaders/Themes/Dark.json": '{"DisplayName": "深色主題", "Version": "1.0"}'}, skse)
        hand = self.base / "dict.json"
        hand.write_text(json.dumps({"entries": dictionary}, ensure_ascii=False), encoding="utf-8")
        summary = tr.cht_pipeline(self.ctx, self.base / "pipe", hand)
        self.assertTrue({str(tr.TAIWAN_UNIFY_PATH), str(tr.PEX_NOTIFICATIONS_PATH), str(tr.SKSE_UI_CONFIG_PATH)} <= set(summary["inputs"]["files"])
                        and "skse/plugins/journeyman.ini" in summary["inputs"]["resources"] and summary["fill"]["surface_strings"].get("skse_ui") == 2)
        self.assertEqual([0], [it["rank"] for b in tr.todo_batches(sc) for it in b if it["en"] in ("My Mod",)])
        self.mod("MCM Mod", {"Interface/Translations/mcm_english.txt": b"\xff\xfe" + "$T1\tHello\r\n".encode("utf-16-le")})
        cl.export_batches(tr.scan_profile(self.ctx), self.base / "cl-out")
        rows = [json.loads(ln) for p in sorted((self.base / "cl-out").glob("*.jsonl")) for ln in p.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(["vmad", "translation_txt"], [r["surface"] for r in rows if r["surface"] in ("vmad", "translation_txt")])
        self.assertEqual({"MyMCMQuest"}, {r.get("editor_id") for r in rows if r["surface"] == "vmad"})
        partial = tr.build_cht_fill(self.ctx, {"My Quest": "我的任務"}, self.base / "vmad_bridge" / tr.FILL_NAME, scan=sc)
        self.install(partial, ["MCM Mod"], ["MCM.esp"])
        sc_bridge = tr.scan_profile(self.ctx)
        verified, amb = mt._verified_fill_identity_rows(sc_bridge, {("My Mod", "MCM Mod", "EN"): ("EN", "MCM Mod")})
        self.assertEqual(({("My Mod", "EN", "QUST.VMAD ModOps - CHT Fill.esp"): ("My Mod", "MCM Mod", "EN")}, set()), (verified, amb))

    def test_localized_bptd_implicit_ccc_and_positional_unify(self):
        bptd = record("BPTD", 0x801, [sub("EDID", z("DragonBPTD")), sub("BPTN", z("Torso"))])
        self.mod("LocMod", {"LocBPTD.esp": plugin_bytes([group("BPTD", bptd)], localized=True)})
        (self.game / "Data" / "ccA.esm").write_bytes(plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("C1")), sub("FULL", z("Iron Sword"))]))]))
        (self.game / "Data" / "ccDisabled.esm").write_bytes(plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("C2")), sub("FULL", z("Iron Sword"))]))]))
        (self.game / "Skyrim.ccc").write_text("ccA.esm\nccDisabled.esm\n", encoding="utf-8")
        self.mod("EngBase", {"B.esp": plugin_bytes([group("WEAP", record("WEAP", 0x802, [sub("EDID", z("B2")), sub("FULL", z("Iron Blade"))]) + record("WEAP", 0x803, [sub("EDID", z("B3")), sub("FULL", z("Atlas Map Markers"))]))])})
        self.mod("OldCht", {"B.esp": plugin_bytes([group("WEAP", record("WEAP", 0x802, [sub("EDID", z("B2")), sub("FULL", z("耐力之劍"))]) + record("WEAP", 0x803, [sub("EDID", z("B3")), sub("FULL", z("阿特拉斯 地圖示記"))]))])})
        self.mod("EngWin", {"B.esp": plugin_bytes([group("WEAP", record("WEAP", 0x802, [sub("EDID", z("B2")), sub("FULL", z("Iron Blade"))]) + record("WEAP", 0x803, [sub("EDID", z("B3")), sub("FULL", z("Atlas Map Markers"))]))])})
        self.profile(["EngWin", "OldCht", "EngBase", "LocMod"], ["LocBPTD.esp", "B.esp"])
        with (self.ctx.profile_dir / "plugins.txt").open("a", encoding="utf-8") as fh:
            fh.write("ccDisabled.esm\n")
        sc = tr.scan_profile(self.ctx)
        names = {p["name"] for p in sc.parsed}
        self.assertTrue("ccA.esm" in names and "ccDisabled.esm" not in names and b"BPTD" in tr._LOCALIZED_TEXT_LAYOUTS)
        inp0 = tr.cht_pipeline_inputs(self.ctx)
        self.assertEqual((sc.load_order, inp0), (inp0["load_order"], tr.cht_pipeline_inputs(self.ctx)))
        (self.game / "Skyrim.ccc").write_text("ccDisabled.esm\n", encoding="utf-8")
        inp1 = tr.cht_pipeline_inputs(self.ctx)
        self.assertTrue("ccA.esm" not in inp1["load_order"] and inp1 != inp0)
        (self.game / "Skyrim.ccc").write_text("ccA.esm\nccDisabled.esm\n", encoding="utf-8")
        ptxt = self.ctx.profile_dir / "plugins.txt"
        orig_ptxt = ptxt.read_text(encoding="utf-8")
        ptxt.write_text(orig_ptxt + "ccA.esm\n", encoding="utf-8")
        self.assertNotEqual(inp0, tr.cht_pipeline_inputs(self.ctx))
        ptxt.write_text(orig_ptxt, encoding="utf-8")
        res = tr.build_cht_fill(self.ctx, {"Torso": "軀幹", "Iron Sword": "鐵劍"}, self.base / "bptd" / tr.FILL_NAME, scan=sc)
        got = {Path(f["path"]).name: texts(Path(f["path"])) for f in res["files"]}
        self.assertEqual("軀幹", got["ModOps - CHT Fill - LocBPTD.esp"][("BPTD", 0x801, "BPTN", 0)])
        self.assertEqual("精力之劍", got["ModOps - CHT Fill - B.esp"][("WEAP", 0x802, "FULL", 0)])
        self.assertEqual("阿特拉斯 地圖標記", got["ModOps - CHT Fill - B.esp"][("WEAP", 0x803, "FULL", 0)])
        self.assertEqual("鐵劍", got["ModOps - CHT Fill - ccA.esp"][("WEAP", 0x800, "FULL", 0)])

    def test_stem_collision_and_remapped_parent_full_translation(self):
        self.mod("Stem", {
            "Foo.esm": plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("F1")), sub("FULL", z("Iron Sword"))]))]),
            "Foo.esp": plugin_bytes([group("WEAP", record("WEAP", 0x801, [sub("EDID", z("F2")), sub("FULL", z("Steel Sword"))]))]),
            "Bar.esp": plugin_bytes([group("WEAP", record("WEAP", 0x802, [sub("EDID", z("B1")), sub("FULL", z("Iron Sword"))]))]),
            "WorldSrc.esp": plugin_bytes([
                group("WRLD", record("WRLD", 0x800, [sub("EDID", z("W1")), sub("FULL", z("Modren Island"))]) + group(U32(0x800), record("CELL", 0x801, [sub("FULL", z("Child cell")), sub("DATA", b"\x01\0")]), 1)),
                group("WRLD", record("WRLD", 0x802, [sub("EDID", z("W2")), sub("FULL", z("雪漫城"))]) + group(U32(0x802), record("CELL", 0x803, [sub("FULL", z("Child cell")), sub("DATA", b"\x01\0")]), 1)),
            ]),
            "Patch.esp": plugin_bytes([
                group("WRLD", record("WRLD", 0x00000800, [sub("EDID", z("W1")), sub("FULL", z("Modren Island"))])),
                group("WRLD", record("WRLD", 0x00000802, [sub("EDID", z("W2")), sub("FULL", z("雪漫城"))])),
            ], masters=["WorldSrc.esp"]),
        })
        self.profile(["Stem"], ["Foo.esm", "Foo.esp", "Bar.esp", "WorldSrc.esp", "Patch.esp"])
        sc = tr.scan_profile(self.ctx)
        d = {"Iron Sword": "鐵劍", "Steel Sword": "鋼劍", "Modren Island": "莫德倫島", "Child cell": "子區域"}
        res = tr.build_cht_fill(self.ctx, d, self.base / "coll" / tr.FILL_NAME, scan=sc)
        names = [Path(f["path"]).name for f in res["files"]]
        self.assertEqual(len(names), len(set(names)))
        self.assertTrue({"ModOps - CHT Fill - Foo.esm.esp", "ModOps - CHT Fill - Foo.esp.esp", "ModOps - CHT Fill - Bar.esp"} <= set(names))
        got = {Path(f["path"]).name: texts(Path(f["path"])) for f in res["files"]}
        self.assertEqual(("鐵劍", "鋼劍"), (got["ModOps - CHT Fill - Foo.esm.esp"][("WEAP", 0x800, "FULL", 0)], got["ModOps - CHT Fill - Foo.esp.esp"][("WEAP", 0x801, "FULL", 0)]))
        self.assertEqual(("莫德倫島", "白漫城"), (got["ModOps - CHT Fill - Patch.esp"][("WRLD", 0x800, "FULL", 0)], got["ModOps - CHT Fill - Patch.esp"][("WRLD", 0x802, "FULL", 0)]))
        self.assertEqual(("莫德倫島", "白漫城"), (got["ModOps - CHT Fill - WorldSrc.esp"][("WRLD", 0x800, "FULL", 0)], got["ModOps - CHT Fill - WorldSrc.esp"][("WRLD", 0x802, "FULL", 0)]))
        parsed_by = {p["name"]: p for p in sc.parsed}
        for src_name, fill_name in (("Foo.esm", "ModOps - CHT Fill - Foo.esm.esp"), ("Foo.esp", "ModOps - CHT Fill - Foo.esp.esp")):
            fill_rec = tr.read_plugin_text(self.base / "coll" / fill_name)
            self.assertTrue(tr._fill_source_prefix_matches({"name": fill_name, "mod": tr.FILL_MOD, "record": fill_rec}, parsed_by[src_name]))

    def test_lscr_appa_gmst_slashes_corrupted_strings_peer_id_exact_and_heal_idx(self):
        self.assertEqual(("strings", frozenset({"BPTN"})), (vfs.table_kind("LSCR", "DESC"), vfs.lstring_subrecords("BPTD")))
        gm = lambda fid, edid, data: record("GMST", fid, [sub("EDID", z(edid)), sub("DATA", data)])
        self.mod("HealBase", {"HealBase.esm": plugin_bytes([group("WEAP", record("WEAP", 0x806, [sub("EDID", z("W2")), sub("FULL", z("Dragonborn Sword"))]))])})
        self.mod("Loc", {
            "Loc.esp": plugin_bytes([
                group("LSCR", record("LSCR", 0x800, [sub("EDID", z("L1")), sub("DESC", U32(1))])),
                group("APPA", record("APPA", 0x801, [sub("EDID", z("A1")), sub("FULL", z("Alembic")), sub("DESC", U32(3))])),
                group("CLAS", record("CLAS", 0x802, [sub("EDID", z("C1")), sub("FULL", z("Mage")), sub("DESC", U32(5))])),
            ], localized=True),
            "Strings/Loc_english.strings": ts.strings_file([(1, "Loading...")]),
            "Strings/Loc_english.dlstrings": ts.strings_file([(3, "Alchemical tool"), (5, "提高耐力")], "dlstrings"),
            "Gmst.esp": plugin_bytes([group("GMST", gm(0x803, "sSteal", z("<font color='#FF0000'>Steal</font>"))
                                           + gm(0x804, "sErr", z("The save/load operation failed.")) + gm(0x805, "sAsset", z("Data/Meshes/a")))]),
            "MCM.esp": plugin_bytes([group("WEAP", record("WEAP", 0x806, [sub("EDID", z("W2")), sub("FULL", z("Dragonborn\ufffd Sword"))]))], masters=["HealBase.esm"]),
            "MCM/Config/Demo/config.json": json.dumps({"pages": [{"content": [{"text": "ID_KANA"}, {"text": "ID_PH_{0}"}, {"text": "ID_OK_{0}"}]}]}).encode("utf-8"),
        })
        self.profile(["Loc", "HealBase"], ["HealBase.esm", "Loc.esp", "Gmst.esp", "MCM.esp"])
        sc = tr.scan_profile(self.ctx)
        self.assertTrue({"Loading...", "Alchemical tool", "<font color='#FF0000'>Steal</font>", "The save/load operation failed."} <= {g["text"] for g in sc.gaps})
        self.assertNotIn("Data/Meshes/a", {g["text"] for g in sc.gaps})
        d = {"Loading...": "載入中…", "Alembic": "蒸餾器", "Alchemical tool": "鍊金工具", "Mage": "法師",
             "<font color='#FF0000'>Steal</font>": "<font color='#FF0000'>偷竊</font>", "The save/load operation failed.": "儲存/載入失敗。",
             "Dragonborn Sword": "龍裔之劍", "ID_KANA": "甲ぬ", "ID_PH_{0}": "乙", "ID_OK_{0}": "丙{0}"}
        res = tr.build_cht_fill(self.ctx, d, self.base / "r2" / tr.FILL_NAME, scan=sc)
        got = {Path(f["path"]).name: texts(Path(f["path"])) for f in res["files"]}
        loc_str = next(r["path"] for r in res["resource_files"] if r["relative"] == "Strings/Loc_english.strings")
        self.assertEqual(("載入中…", "蒸餾器", "鍊金工具", "提高精力"),
                         (tr.decode_text(tr.parse_strings(Path(loc_str).read_bytes(), "strings")[1]),
                          got["ModOps - CHT Fill - Loc.esp"][("APPA", 0x801, "FULL", 0)],
                          got["ModOps - CHT Fill - Loc.esp"][("APPA", 0x801, "DESC", 0)], got["ModOps - CHT Fill - Loc.esp"][("CLAS", 0x802, "DESC", 0)]))
        self.assertIn(("GMST", 0x803, "DATA", 0), got["ModOps - CHT Fill - Gmst.esp"])
        self.assertIn("Dragonborn\ufffd Sword", [sc.gaps[i]["text"] for i in res["filled"]])
        mcm_out = json.loads(Path(next(r["path"] for r in res["resource_files"] if r["surface"] == "mcm_config")).read_text(encoding="utf-8"))
        self.assertEqual(["ID_KANA", "ID_PH_{0}", "丙{0}"], [x["text"] for x in mcm_out["pages"][0]["content"]])
        repaired, _ = tr.repair_corrupted_strings(ts.strings_file([(1, "???")]), "strings", {}, {1: "雪漫城".encode("utf-8")}, {1: b"Whiterun"})
        self.assertEqual("白漫城", tr.decode_text(tr.parse_strings(repaired, "strings")[1]))
        bad_u, bad_rej = tr.usable_dictionary({"Iron Sword": "鐵劍\ufffd", "Boethiah's Pillow Book": "Boethiah抯 Pillow Book", "Steel Sword": "鋼劍"})
        self.assertEqual({"Steel Sword": "鋼劍"}, bad_u)
        self.assertEqual({"Iron Sword": "value contains mojibake or corrupted characters", "Boethiah's Pillow Book": "value contains mojibake or corrupted characters"},
                         {r["en"]: r["reason"] for r in bad_rej})
        self.mod("CorruptCopy", {"Copy.esp": plugin_bytes([group("WEAP", record("WEAP", 0x810, [sub("EDID", z("W1")), sub("FULL", z("鐵劍\ufffd"))])
                                                                 + record("WEAP", 0x811, [sub("EDID", z("W2")), sub("FULL", z("Boethiah抯 Pillow Book"))]))])})
        self.mod("CleanWin", {"Copy.esp": plugin_bytes([group("WEAP", record("WEAP", 0x810, [sub("EDID", z("W1")), sub("FULL", z("Iron Sword"))])
                                                              + record("WEAP", 0x811, [sub("EDID", z("W2")), sub("FULL", z("Boethiah's Pillow Book"))]))])})
        self.mod("WaitRes", {"Interface/Translations/Demo_english.txt": b"\xff\xfe" + "$WAIT\tWait\u686aone\r\n".encode("utf-16-le"),
                             "MCM/Config/Demo/config.json": json.dumps({"pages": [{"content": [{"text": "Wait\u686aone"}]}]}).encode("utf-8")})
        self.profile(["CleanWin", "CorruptCopy", "WaitRes"], ["Copy.esp"])
        sc2 = tr.scan_profile(self.ctx)
        harv2 = tr.harvest_dictionary(sc2)
        self.assertTrue("Iron Sword" not in harv2["entries"] and "Boethiah's Pillow Book" not in harv2["entries"]
                        and tr.harvest_positional(sc2) == {} and harv2["sources"].get("broken_cht_skipped", 0) >= 2)
        res2 = tr.build_cht_fill(self.ctx, {"Iron Sword": "鐵劍", "Boethiah's Pillow Book": "波耶西亞的枕邊書", "Wait\u2014Done": "等待\u2014完成"},
                                 self.base / "r8" / tr.FILL_NAME, scan=sc2)
        res_texts = {r["surface"]: Path(r["path"]).read_text(encoding="utf-16-le" if r["surface"] == "translation_txt" else "utf-8") for r in res2["resource_files"]}
        self.assertIn("等待\u2014完成", res_texts["translation_txt"])
        self.assertIn("等待\u2014完成", res_texts["mcm_config"])
        self.assertEqual(set(range(len(sc2.gaps))), res2["filled"])
        self.assertEqual([], res2["skipped"]["gaps"])

    def test_cp1252_prose_linear_time_and_resource_mojibake_without_dict(self):
        t0 = time.monotonic()
        self.assertEqual("The naive cafés serve crème. " * 20 + "© 2024", tr.decode_text(b"The naive caf\xe9s serve cr\xe8me. " * 20 + b"\xa9 2024"))
        self.assertIn("\ufffd", tr.decode_text(b"The naive caf\xe9s serve cr\xe8me. " * 20 + b"\x81 2024"))
        self.assertEqual("\u201c" * 40 + "\u00a9", tr.decode_text(b"\x93" * 40 + b"\xa9"))
        self.assertIn("\ufffd", tr.decode_text(b"\x93" * 40 + b"\x81"))
        self.assertLess(time.monotonic() - t0, 0.5)
        self.mod("MojiRes", {
            "Loc.esp": plugin_bytes([group("WEAP", record("WEAP", 0x820, [sub("EDID", z("W1")), sub("FULL", U32(1))]))], localized=True),
            "Strings/Loc_english.strings": ts.strings_file([(1, "Boethiah抯 Pillow Book")]),
            "Interface/Translations/Demo_english.txt": b"\xff\xfe" + "$BOOK\tBoethiah抯 Pillow Book\r\n".encode("utf-16-le"),
            "MCM/Config/Demo/config.json": json.dumps({"pages": [{"content": [{"text": "Boethiah抯 Pillow Book"}]}]}).encode("utf-8"),
        })
        self.profile(["MojiRes"], ["Loc.esp"])
        sc = tr.scan_profile(self.ctx)
        self.assertEqual((0, 0.0, 3), (sc.report["overall"]["CHT"], sc.report["overall"]["percent_cht"], len(sc.gaps)))
        pipe = tr.cht_pipeline(self.ctx, self.base / "moji_pipe", self.base / "absent.json")
        self.assertEqual(0, fs.verify_final_winners(self.ctx, scan=pipe["scan_after"], glyphs=None)["counts"]["mojibake_left"])
        self.assertEqual({"Boethiah's Pillow Book"}, {g["text"] for g in pipe["scan_after"].gaps})
        self.mod("CorruptStr", {"Skyrim.esm": plugin_bytes([group("WEAP", record("WEAP", 0x821, [sub("EDID", z("S1")), sub("FULL", U32(1))]))], localized=True),
                                "Strings/Skyrim_english.strings": ts.strings_file([(1, "铁\ufffd剑")])})
        (self.game / "Data/Skyrim - Interface.bsa").write_bytes(bsa_file({
            "strings/skyrim_chinese.strings": ts.strings_file([(1, "鐵劍")]),
            "strings/skyrim_english.strings": ts.strings_file([(1, "Iron Sword")]),
        }))
        self.profile(["CorruptStr"], ["Skyrim.esm"])
        sc_rep = tr.scan_profile(self.ctx)
        rep_fill = tr.build_cht_fill(self.ctx, {}, self.base / "rep_fill" / tr.FILL_NAME, scan=sc_rep)
        str_out = next(r["path"] for r in rep_fill["resource_files"] if r["relative"] == "Strings/Skyrim_english.strings")
        self.assertEqual(("鐵劍", {0}, []), (tr.decode_text(tr.parse_strings(Path(str_out).read_bytes(), "strings")[1]), rep_fill["filled"], rep_fill["skipped"]["gaps"]))
        self.assertEqual('<img src="img://Textures/Act_Ⅰ.dds">鐵劍', tr.taiwan_unify('<img src="img://Textures/Act_Ⅰ.dds">鐵劍'))
        self.assertIsNone(tr.batch_problems('<img src="img://Textures/Act_Ⅰ.dds">Iron Sword', '<img src="img://Textures/Act_Ⅰ.dds">鐵劍'))
        cp950_rep, _ = tr.repair_corrupted_strings(ts.strings_file([(1, "???")]), "strings", {}, {1: "鐵劍".encode("cp950")}, {1: b"Iron Sword"})
        self.assertEqual("鐵劍", tr.decode_text(tr.parse_strings(cp950_rep, "strings")[1]))
        self.mod("HintMoji", {
            "Hint.esp": plugin_bytes([group("WEAP", record("WEAP", 0x830, [sub("EDID", z("H1")), sub("FULL", z("Boethiah抯 Pillow Book"))]))]),
            "Interface/Translations/Hint_english.txt": b"\xff\xfe" + "$HINT\tBoethiah抯 Pillow Book\r\n".encode("utf-16-le"),
            "MCM/Config/Hint/config.json": json.dumps({"pages": [{"content": [{"text": "Boethiah抯 Pillow Book"}]}]}).encode("utf-8"),
        })
        self.profile(["HintMoji"], ["Hint.esp"])
        hint_dict = self.base / "hint_dict.json"
        hint_dict.write_text(json.dumps({"entries": {"Boethiah's Pillow Book": "波伊西亞之万卷書"}}, ensure_ascii=False), encoding="utf-8")
        p_hint = tr.cht_pipeline(self.ctx, self.base / "hint_pipe", hint_dict)
        self.assertEqual((3, 0, 100.0), (p_hint["coverage"]["after"]["CHT"], p_hint["coverage"]["after"]["CHS"], p_hint["coverage"]["after"]["percent_cht"]))
        self.assertEqual((True, 0), (fs.verify_final_winners(self.ctx, scan=p_hint["scan_after"], glyphs=None)["ok"], fs.verify_final_winners(self.ctx, scan=p_hint["scan_after"], glyphs=None)["counts"]["english_left"]))
        self.mod("PostRes", {"Skyrim.esm": plugin_bytes([group("WEAP", record("WEAP", 0x831, [sub("EDID", z("P1")), sub("FULL", U32(1))]))], localized=True),
                             "Strings/Skyrim_english.strings": ts.strings_file([(1, "???")])})
        (self.game / "Data/Skyrim - Interface.bsa").write_bytes(bsa_file({
            "strings/skyrim_chinese.strings": ts.strings_file([(1, "筑波神劍")]),
            "strings/skyrim_english.strings": ts.strings_file([(1, "Tsukuba Sword")]),
        }))
        self.profile(["PostRes"], ["Skyrim.esm"])
        p_post = tr.cht_pipeline(self.ctx, self.base / "post_pipe", self.base / "absent.json")
        self.assertEqual((1, 0, True), (p_post["coverage"]["after"]["CHT"], p_post["coverage"]["after"]["CHS"], fs.verify_final_winners(self.ctx, scan=p_post["scan_after"], glyphs=None)["ok"]))
        self.install(tr.build_cht_fill(self.ctx, {}, self.base / "post_fill" / tr.FILL_NAME), ["PostRes"], ["Skyrim.esm"])
        self.assertEqual(0, tr._scan_with_prior_fill(self.ctx, self.base / "absent.json")[0].report["overall"]["untranslated"])
        self.mod("Cp1252Str", {"Skyrim.esm": plugin_bytes([group("WEAP", record("WEAP", 0x832, [sub("EDID", z("C1")), sub("FULL", U32(1))]))], localized=True),
                               "Strings/Skyrim_english.strings": ts.strings_file([(1, "BoethiahXs Pillow Book")]).replace(b"BoethiahXs", b"Boethiah\x92s")})
        (self.game / "Data/Skyrim - Interface.bsa").write_bytes(bsa_file({"strings/skyrim_chinese.strings": ts.strings_file([(1, "波伊西亞的枕邊書")])}))
        self.profile(["Cp1252Str"], ["Skyrim.esm"])
        f_cp = tr.build_cht_fill(self.ctx, {}, self.base / "cp_fill" / tr.FILL_NAME)
        self.assertEqual(({0}, [], ("Boethiah's Pillow Book", "波伊西亞的枕邊書")),
                         (f_cp["filled"], f_cp["skipped"]["gaps"], f_cp["validated_targets"]["localized_strings"].get(("strings/skyrim_english.strings", 1))))

    def test_parent_hint_inline_corrupt_id_exact_strings_cn_and_ini_regressions(self):
        child = record("CELL", 0x801, [sub("FULL", z("Child cell")), sub("DATA", b"\x01\0")])
        self.mod("ChildBase", {"Child.esp": plugin_bytes([group("WRLD", record("WRLD", 0x800, [sub("EDID", z("W1")), sub("FULL", z("Orig"))]) + group(U32(0x800), child, 1))])})
        self.mod("LocWin", {"LocWin.esp": plugin_bytes([group("WRLD", record("WRLD", 0x800, [sub("EDID", z("W1")), sub("FULL", U32(1))]))], masters=["Child.esp"], localized=True),
                            "Strings/LocWin_english.strings": ts.strings_file([(1, "Myriad Island")])})
        self.profile(["LocWin", "ChildBase"], ["Child.esp", "LocWin.esp"])
        f_par = tr.build_cht_fill(self.ctx, {"Myriad Island": "万象島", "Child cell": "子區域"}, self.base / "par_fill" / tr.FILL_NAME)
        self.assertEqual("万象島", texts(Path(f_par["files"][0]["path"]))[("WRLD", 0x800, "FULL", 0)])
        self.mod("LocWin", {"Strings/LocWin_english.strings": ts.strings_file([(1, "Tsukuba Island")])})
        pd = self.base / "pdict.json"
        pd.write_text(json.dumps({"entries": {"Tsukuba Island": "筑波島", "Child cell": "子區域"}}, ensure_ascii=False), encoding="utf-8")
        p_par = tr.cht_pipeline(self.ctx, self.base / "par_pipe", pd)
        self.assertEqual((2, 0, 100.0, True), (p_par["coverage"]["after"]["CHT"], p_par["coverage"]["after"]["CHS"], p_par["coverage"]["after"]["percent_cht"],
                                                fs.verify_final_winners(self.ctx, scan=p_par["scan_after"], glyphs=None)["ok"]))
        self.mod("InlineCorr", {"InlineCorr.esp": plugin_bytes([group("WEAP", record("WEAP", 0x840, [sub("EDID", z("I1")), sub("FULL", z("Dragonborn\ufffd Sword"))]))])})
        self.profile(["InlineCorr"], ["InlineCorr.esp"])
        f_in = tr.build_cht_fill(self.ctx, {"Dragonborn\ufffd Sword": "龍裔之劍"}, self.base / "in_fill" / tr.FILL_NAME)
        self.assertEqual(("龍裔之劍", {0}, []), (texts(Path(f_in["files"][0]["path"]))[("WEAP", 0x840, "FULL", 0)], f_in["filled"], f_in["skipped"]["gaps"]))
        self.mod("IdRaw", {
            "Skyrim.esm": plugin_bytes([group("WEAP", record("WEAP", 0x841, [sub("EDID", z("R1")), sub("FULL", U32(1))]))], localized=True),
            "Strings/Skyrim_english.strings": ts.strings_file([(1, "cafX")]).replace(b"cafX", b"caf\xe9"),
            "MCM/Config/Demo/config.json": json.dumps({"pages": [{"content": [{"text": "TrueHUD"}]}]}).encode("utf-8"),
        })
        (self.game / "Data/Skyrim - Interface.bsa").write_bytes(bsa_file({"strings/skyrim_chinese.strings": ts.strings_file([(1, "筑波咖啡")])}))
        self.profile(["IdRaw"], ["Skyrim.esm"])
        id_dict = self.base / "id_dict.json"
        id_dict.write_text(json.dumps({"entries": {"TrueHUD": "万象真實HUD"}}, ensure_ascii=False), encoding="utf-8")
        p_id = tr.cht_pipeline(self.ctx, self.base / "id_pipe", id_dict)
        self.assertEqual((0, 0, True), (p_id["coverage"]["after"]["CHS"], p_id["coverage"]["after"]["untranslated"], fs.verify_final_winners(self.ctx, scan=p_id["scan_after"], glyphs=None)["ok"]))
        self.mod("Utf8Moji", {
            "Skyrim.esm": plugin_bytes([group("WEAP", record("WEAP", 0x842, [sub("EDID", z("U1")), sub("FULL", U32(1))]) + record("WEAP", 0x843, [sub("EDID", z("U2")), sub("FULL", U32(2))]))], localized=True),
            "Strings/Skyrim_english.strings": ts.strings_file([(1, "Boethiah抯 Pillow Book"), (2, "Ìîðîçíûé ïàóê")]),
        })
        (self.game / "Data/Skyrim - Interface.bsa").write_bytes(bsa_file({"strings/skyrim_chinese.strings": ts.strings_file([(1, "波伊西亞的枕邊書"), (2, "冰霜蜘蛛")])}))
        self.profile(["Utf8Moji"], ["Skyrim.esm"])
        p_um = tr.cht_pipeline(self.ctx, self.base / "um_pipe", self.base / "absent.json")
        r_um = fs.verify_final_winners(self.ctx, scan=p_um["scan_after"], glyphs=None)
        self.assertEqual((True, 0, 0), (r_um["ok"], r_um["counts"]["english_left"], r_um["counts"]["mojibake_left"]))
        t0 = time.monotonic()
        self.assertIsNone(tr._INI_PAIR.search("a" + " " * 20000 + "\n"))
        self.assertLess(time.monotonic() - t0, 0.2)
        self.assertEqual("sTravelPackRemoveMessage=旅行包已移除。  \n", tr.fill_skse_ui(b"sTravelPackRemoveMessage=Travel pack removed.  \n", "skse/plugins/journeyman.ini", {"Travel pack removed.": "旅行包已移除。"})[0].decode("utf-8"))
        self.mod("DeName", {"SKSE/Plugins/CommunityShaders/Themes/Straße.json": b'{"DisplayName":"Dark Theme"}'})
        self.profile(["DeName"], [])
        f_de = tr.build_cht_fill(self.ctx, {"Dark Theme": "深色主題"}, self.base / "de_fill" / tr.FILL_NAME)
        self.assertEqual("SKSE/Plugins/CommunityShaders/Themes/Straße.json", f_de["resource_files"][0]["relative"])
        self.assertFalse(tr._verified_owner_pair("Daedra", "魔神\ufffd", {"Daedra": "魔族\ufffd"}))
        with mock.patch.object(tr, "TAIWAN_UNIFY_PATH", self.base / "absent-unify.json"):
            self.assertIs(tr._config(tr.TAIWAN_UNIFY_PATH, tr._unify_rules), tr._config(tr.TAIWAN_UNIFY_PATH, tr._unify_rules))

    def test_round12_refill_orig_strings_repaired_skip_cp1252_precedence_and_mcm_id(self):
        child = record("CELL", 0x801, [sub("FULL", z("Camp")), sub("DATA", b"\x01\0")])
        self.mod("ChildBase", {"Child.esp": plugin_bytes([group("WRLD", record("WRLD", 0x800, [sub("EDID", z("W1")), sub("FULL", z("Orig"))]) + group(U32(0x800), child, 1))])})
        self.mod("LocWin", {"LocWin.esp": plugin_bytes([group("WRLD", record("WRLD", 0x800, [sub("EDID", z("W1")), sub("FULL", U32(1))]))], masters=["Child.esp"], localized=True),
                            "Strings/LocWin_english.strings": ts.strings_file([(1, "Myriad Island")])})
        self.mod("LocPeer", {
            "LocPeer.esp": plugin_bytes([
                group("APPA", record("APPA", 0x800, [sub("EDID", z("A1")), sub("FULL", z("Inline Alembic")), sub("DESC", U32(1))])),
                group("CLAS", record("CLAS", 0x801, [sub("EDID", z("C1")), sub("FULL", z("Inline Class")), sub("DESC", U32(2))])),
            ], localized=True),
            "Strings/LocPeer_english.dlstrings": ts.strings_file([(1, "Myriad tool"), (2, "Old desc")], "dlstrings"),
        })
        mods, plugins = ["LocPeer", "LocWin", "ChildBase"], ["Child.esp", "LocWin.esp", "LocPeer.esp"]
        self.profile(mods, plugins)
        d1 = {"Myriad Island": "万象島", "Camp": "營地", "Inline Alembic": "內嵌蒸餾器", "Inline Class": "內嵌職業", "Myriad tool": "万象工具", "Old desc": "舊敘述"}
        res1 = self.fill(d1, "r12_run1")
        self.install(res1, mods, plugins)
        d2 = {**d1, "Camp": "營地2", "Inline Alembic": "新蒸餾器", "Inline Class": "新職業", "Old desc": "新敘述"}
        (d2p := self.base / "d2.json").write_text(json.dumps({"entries": d2}, ensure_ascii=False), encoding="utf-8")
        sc2, *_ = tr._scan_with_prior_fill(self.ctx, d2p)
        res2 = tr.build_cht_fill(self.ctx, d2, self.base / "r12_run2" / tr.FILL_NAME, scan=sc2)
        by_f = {Path(f["path"]).name: texts(Path(f["path"])) for f in res2["files"]}
        self.assertEqual("万象島", by_f["ModOps - CHT Fill - Child.esp"][("WRLD", 0x800, "FULL", 0)])
        self.assertEqual(("万象工具", "新敘述"), (by_f["ModOps - CHT Fill - LocPeer.esp"][("APPA", 0x800, "DESC", 0)], by_f["ModOps - CHT Fill - LocPeer.esp"][("CLAS", 0x801, "DESC", 0)]))
        self.mod("SkipRep", {
            "Skyrim.esm": plugin_bytes([group("WEAP", record("WEAP", 0x850, [sub("EDID", z("S1")), sub("FULL", U32(1))]) + record("WEAP", 0x851, [sub("EDID", z("S2")), sub("FULL", U32(2))]))], localized=True),
            "Strings/Skyrim_english.strings": ts.strings_file([(1, "Boethiah抯 Pillow Book"), (2, "???")]),
        })
        (self.game / "Data/Skyrim - Interface.bsa").write_bytes(bsa_file({"strings/skyrim_english.strings": ts.strings_file([(2, "Fortress Blade")])}))
        self.profile(["SkipRep"], ["Skyrim.esm"])
        f_sk = self.fill({"Boethiah's Pillow Book": "万象之書", "Fortress Blade": "筑城之劍"}, "r12_skip_rep")
        rep_str = next(Path(r["path"]) for r in f_sk["resource_files"] if r["relative"] == "Strings/Skyrim_english.strings")
        self.assertEqual({1: "万象之書", 2: "筑城之劍"}, {k: tr.decode_text(v) for k, v in tr.parse_strings(rep_str.read_bytes(), "strings").items()})
        raw_cp = ts.strings_file([(1, "BoethiahXs Pillow Book")]).replace(b"BoethiahXs", b"Boethiah\x92s")
        fixed_cp, chg_cp = tr.repair_corrupted_strings(raw_cp, "strings", {"Boethiah's Pillow Book": "自訂枕邊書"}, {1: "官方枕邊書".encode("utf-8")}, {})
        self.assertEqual(({1: "自訂枕邊書"}, {1: "自訂枕邊書"}), ({k: tr.decode_text(v) for k, v in tr.parse_strings(fixed_cp, "strings").items()}, chg_cp))
        mcm_in = json.dumps({"pages": [{"content": [{"text": "ID_KANA"}, {"text": "ID_MOJI"}, {"text": "ID_PH"}, {"text": "ID_PH_{0}"}, {"text": "ID_OK"}]}]}, ensure_ascii=False).encode("utf-8")
        mcm_out, mcm_chg = tr.fill_mcm_config(mcm_in, {"ID_KANA": "テスト設定", "ID_MOJI": "鐵\ufffd設定", "ID_PH": "遺失{0}", "ID_PH_{0}": "遺失佔位符", "ID_OK": "顯示設定"})
        self.assertEqual(({"ID_OK": "顯示設定"}, ["ID_KANA", "ID_MOJI", "ID_PH", "ID_PH_{0}", "顯示設定"]), (mcm_chg, list(tr.mcm_display_strings(json.loads(mcm_out.decode("utf-8"))))))
        with self.assertRaises(ValueError):
            tr.fill_mcm_config(b'{"text":"ID_NUM"}', {"ID_NUM": 123})

    def test_round13_cp1252_cn_guard_bsa_peer_repair_and_overwrite_dict(self):
        cp_samples = (b"experiment\xb4s outcome", b"Kyne\xb4s Peace", b"flamb\xe9d!", b"caf\xe9s", b"fianc\xe9s", b"\xc9p\xe9e")
        for idx, raw in enumerate(cp_samples, 1):
            self.assertTrue(tr._is_corrupted_string(raw), raw)
            tbl = ts.strings_file([(idx, "X" * len(raw))]).replace(b"X" * len(raw), raw)
            fixed, chg = tr.repair_corrupted_strings(tbl, "strings", {}, {idx: "官方翻譯".encode("utf-8")}, {idx: raw})
            self.assertEqual(({idx: "官方翻譯"}, {idx: "官方翻譯"}), ({k: tr.decode_text(v) for k, v in tr.parse_strings(fixed, "strings").items()}, chg), raw)
        for valid950 in ("前廳".encode("cp950"), "Quest: 前".encode("cp950"), "Skyrim與".encode("cp950")):
            self.assertFalse(tr._is_corrupted_string(valid950), valid950)
        cn_tbl, chg_cn = tr.repair_corrupted_strings(
            ts.strings_file([(1, "???"), (2, "???"), (3, "???")]), "strings", {},
            {1: "高級結界術".encode("utf-8"), 2: "铁剑".encode("utf-8"), 3: "万象之劍".encode("utf-8")},
            {1: b"Greater Ward", 2: b"Iron Sword", 3: b"Myriad Sword"},
        )
        self.assertEqual(({1: "高級結界術", 2: "鐵劍", 3: "万象之劍"}, {1: "高級結界術", 2: "鐵劍", 3: "万象之劍"}),
                         ({k: tr.decode_text(v) for k, v in tr.parse_strings(cn_tbl, "strings").items()}, chg_cn))
        self.mod("ChildBase", {"Child.esp": plugin_bytes([group("WRLD", record("WRLD", 0x800, [sub("EDID", z("W1")), sub("FULL", z("Orig"))])
                                                                    + group(U32(0x800), record("CELL", 0x801, [sub("FULL", z("Camp")), sub("DATA", b"\x01\0")]), 1))])})
        self.mod("LocWinCp", {"LocWin.esp": plugin_bytes([group("WRLD", record("WRLD", 0x800, [sub("EDID", z("W1")), sub("FULL", U32(2))]))], masters=["Child.esp"], localized=True),
                              "Strings/LocWin_english.strings": ts.strings_file([(2, "X" * 20)]).replace(b"X" * 20, b"experiment\xb4s outcome")})
        self.mod("BadCHT", {
            "Dragonborn.esm": plugin_bytes([group("APPA", record("APPA", 0x802, [sub("EDID", z("A1")), sub("FULL", z("Inline Alembic")), sub("DESC", U32(1))]))], localized=True),
            "Strings/Dragonborn_english.dlstrings": ts.strings_file([(1, "???")], "dlstrings"),
        })
        (self.game / "Data/Skyrim - Interface.bsa").write_bytes(bsa_file({
            "strings/dragonborn_english.dlstrings": ts.strings_file([(1, "Alchemical tool")], "dlstrings"),
            "strings/dragonborn_chinese.dlstrings": ts.strings_file([(1, "万象工具")], "dlstrings"),
        }))
        mods, plugins = ["BadCHT", "LocWinCp", "ChildBase"], ["Dragonborn.esm", "Child.esp", "LocWin.esp"]
        self.profile(mods, plugins)
        d_bsa = {"Inline Alembic": "內嵌蒸餾器", "Camp": "營地", "experiment's outcome": "實驗結果"}
        res_bsa = self.fill(d_bsa, "r13_bsa1")
        by_bsa = {Path(f["path"]).name: texts(Path(f["path"])) for f in res_bsa["files"]}
        self.assertEqual(("實驗結果", "万象工具"), (by_bsa["ModOps - CHT Fill - Child.esp"][("WRLD", 0x800, "FULL", 0)], by_bsa["ModOps - CHT Fill - Dragonborn.esp"][("APPA", 0x802, "DESC", 0)]))
        self.install(res_bsa, mods, plugins)
        (dp_bsa := self.base / "d_bsa.json").write_text(json.dumps({"entries": d_bsa}, ensure_ascii=False), encoding="utf-8")
        sc_bsa, *_ = tr._scan_with_prior_fill(self.ctx, dp_bsa)
        rep_bsa = fs.verify_final_winners(self.ctx, scan=sc_bsa, glyphs=None)
        self.assertEqual((0, 0, True, 0), (sc_bsa.report["overall"]["untranslated"], sc_bsa.report["overall"]["CHS"], rep_bsa["ok"], rep_bsa["counts"]["mojibake_left"]))
        ov_mcm = self.mo2 / "overwrite/SKSE/Plugins/MCM-Unlocked_UserData.json"
        ov_mcm.parent.mkdir(parents=True, exist_ok=True)
        ov_mcm.write_text('{"T::TrueHUD":{"Name":"TrueHUD"},"Y::OnlyLearnedSpaced":{"Name":"Only Learned Mod"}}', encoding="utf-8")
        (self.ctx.profile_dir / mt.LEARNED_FILE).write_text(json.dumps({"entries": {"TrueHUD": "真實HUD", "Only Learned Mod": "僅學得模組"}}, ensure_ascii=False), encoding="utf-8")
        self.assertEqual((2, "真實HUD", "僅學得模組"), (modops.localize_compare_equipment(self.ctx), (got_ov := json.loads(ov_mcm.read_text(encoding="utf-8")))["T::TrueHUD"]["Name"], got_ov["Y::OnlyLearnedSpaced"]["Name"]))
        self.assertEqual({"TrueHUD": "真實HUD"}, tr.fill_skse_ui(b'{"T::TrueHUD":{"Name":"TrueHUD"},"K::ID_KANA":{"Name":"ID_KANA"},"M::ID_MOJI":{"Name":"ID_MOJI"},"P::ID_PH":{"Name":"ID_PH"}}', tr.MCM_UNLOCKED_JSON, {"TrueHUD": "真實HUD", "ID_KANA": "テスト", "ID_MOJI": "鐵\ufffd", "ID_PH": "遺失{0}"})[1])

    def test_round14_cp1252_known_han_other_repair_and_finalscan(self):
        cp_samples = (
            (b"You\xb4re finally awake.", "You're finally awake."), (b"I\xb4ve seen worse.", "I've seen worse."),
            (b"He\xb4d never allow it.", "He'd never allow it."), (b"O\xb4Neill", "O'Neill"),
            (b"Mj\xf8lnir", "Mjølnir"), (b"\xc6therius", "Ætherius"), (b"[\xabhello\xbb]", "[«hello»]"),
            (b"t\xeate-\xe0-t\xeate", "tête-à-tête"), (b"vis-\xe0-vis", "vis-à-vis"), (b"\xc0 la carte", "À la carte"),
        )
        for raw, exp in cp_samples:
            self.assertEqual((exp, True, True), (tr.decode_text(raw), tr._is_cp1252_prose(raw), tr._is_corrupted_string(raw)), raw)
        for bad, fixed in (("Wait卻o", "Wait...so"), ("You愉e finally awake.", "You're finally awake."),
                           ("I扉e seen worse.", "I've seen worse."), ("He悲 never allow it.", "He'd never allow it."),
                           ("O就eill", "O'Neill"), ("Mj鷲nir", "Mjølnir")):
            self.assertEqual((True, fixed), (tr.is_mojibake_text(bad), tr.repair_mojibake_text(bad)), bad)
        for benign in ("前廳", "Quest: 前", "Skyrim就", "Skyrim與", "Mod就", "SkyUI帽", "TrueHUD尋", "RaceMenu儲", "NPC鐵劍", "DLC區", "Lv鐵"):
            self.assertEqual((False, benign), (tr.is_mojibake_text(benign), tr.repair_mojibake_text(benign)), benign)
        self.mod("M", {
            "M.esp": plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("W1")), sub("FULL", U32(1))])
                                               + record("WEAP", 0x801, [sub("EDID", z("W2")), sub("FULL", U32(2))])
                                               + record("WEAP", 0x802, [sub("EDID", z("W3")), sub("FULL", U32(3))]))], localized=True),
            "Strings/M_english.strings": ts.strings_file([(1, "XXXX"), (2, "YYYYY"), (3, "ZZZ")]).replace(b"XXXX", b"\xc9p\xe9e").replace(b"YYYYY", b"caf\xe9s").replace(b"ZZZ", b"1\x962"),
        })
        self.mod("MInline", {"MInline.esp": plugin_bytes([group("WEAP", record("WEAP", 0x810, [sub("EDID", z("I1")), sub("FULL", b"\xc9p\xe9e\0")])
                                                                       + record("WEAP", 0x811, [sub("EDID", z("I2")), sub("FULL", b"1\x962\0")]))])})
        mods, plugins = ["MInline", "M"], ["M.esp", "MInline.esp"]
        self.profile(mods, plugins)
        pre = fs.verify_final_winners(self.ctx, glyphs=None)
        self.assertEqual((False, 5), (pre["ok"], pre["counts"]["mojibake_left"]))
        (self.ctx.profile_dir / mt.LEARNED_FILE).write_text(json.dumps({"entries": {"Épée": "銳劍", "cafés": "咖啡館"}}, ensure_ascii=False), encoding="utf-8")
        res = self.fill({"Épée": "銳劍", "cafés": "咖啡館"}, "r14_other")
        self.assertEqual([], res["rejected_entries"])
        m_str = next(Path(r["path"]) for r in res["resource_files"] if r["relative"] == "Strings/M_english.strings")
        self.assertEqual({1: "銳劍", 2: "咖啡館", 3: "1\u20132"}, {k: tr.decode_text(v) for k, v in tr.parse_strings(m_str.read_bytes(), "strings").items()})
        self.assertEqual({("WEAP", 0x810, "FULL", 0): "銳劍", ("WEAP", 0x811, "FULL", 0): "1\u20132"}, {k: v for f in res["files"] for k, v in texts(Path(f["path"])).items() if k[0] == "WEAP"})
        self.install(res, mods, plugins)
        post = fs.verify_final_winners(self.ctx, glyphs=None)
        self.assertEqual((True, 0), (post["ok"], post["counts"]["mojibake_left"]))

    def test_round15_non_prose_raw_strings_precedence_accent_parent_inline_and_I_contraction(self):
        self.assertEqual(("I'd never allow it.", True), (tr.repair_mojibake_text("I悲 never allow it."), tr.is_mojibake_text("I悲 never allow it.")))
        for keep in ("I悲劇", "UI悲", "TrueHUD尋"):
            self.assertEqual((keep, False), (tr.repair_mojibake_text(keep), tr.is_mojibake_text(keep)), keep)
        self.assertEqual("咖啡館", tr._translation_for("caf廥", {"cafés": "咖啡館"}, "translation_txt"))
        self.assertEqual("天真", tr._translation_for("na鴳e", {"naïve": "天真"}, "mcm_config"))
        self.assertTrue(tr._verified_target_pair("caf廥", "咖啡館", {"cafés": "咖啡館"}, surface="translation_txt"))

        non_prose = ((1, b"2\xd72"), (2, b"\xa71.2"), (3, b"\xab1\xbb"), (4, b"Skyrim\x99"), (5, b"\xc9T\xc9"), (6, b"\xa1\x4b\xa1\x4b"), (7, b"???\x85\x85??????"), (8, b"foo\x81"))
        raw_tbl = ts.strings_file([(i, "X" * len(b)) for i, b in non_prose])
        for i, b in non_prose:
            raw_tbl = raw_tbl.replace(("X" * len(b)).encode("ascii"), b, 1)
        _rep_raw, rep_chg = tr.repair_corrupted_strings(raw_tbl, "strings", {}, {}, {})
        self.assertEqual({1: "2×2", 2: "§1.2", 3: "«1»", 4: "Skyrim™", 5: "ÉTÉ", 6: "……"}, rep_chg)

        self.mod("LocDead", {
            "LocDead.esp": plugin_bytes([group("WEAP", b"".join(record("WEAP", 0x800 + i, [sub("EDID", z(f"LD{i}")), sub("FULL", U32(i))]) for i in range(1, 7)))], localized=True),
            "Strings/LocDead_english.strings": ts.strings_file([(i, "X" * len(b)) for i, b in non_prose[:6]]),
        })
        ld_s = self.mo2 / "mods/LocDead/Strings/LocDead_english.strings"
        ld_b = ld_s.read_bytes()
        for _i, b in non_prose[:6]:
            ld_b = ld_b.replace(("X" * len(b)).encode("ascii"), b, 1)
        ld_s.write_bytes(ld_b)
        self.profile(["LocDead"], ["LocDead.esp"])
        (al_p := self.base / "allow.json").write_text(json.dumps({"schema": "modops.final-english-allowlist.v1", "entries": [{"mod": "LocDead", "text": "Skyrim™", "reason": "brand"}]}), encoding="utf-8")
        res_ld = self.fill({}, "r15_ld")
        self.install(res_ld, ["LocDead"], ["LocDead.esp"])
        fs_ld = fs.verify_final_winners(self.ctx, allowlist_path=al_p, glyphs=None)
        self.assertEqual((True, 0), (fs_ld["ok"], fs_ld["counts"]["mojibake_left"]))
        shutil.rmtree(self.mo2 / "mods" / tr.FILL_MOD, ignore_errors=True)

        self.mod("BaseClean", {"Base.esm": plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("B1")), sub("FULL", z("Base English Name"))]))])})
        self.mod("OverRaw", {"Over.esp": plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("B1")), sub("FULL", b"1\x962\0")]))], masters=["Base.esm"])})
        self.mod("ChildBase", {"Child.esp": plugin_bytes([group("WRLD", record("WRLD", 0x800, [sub("EDID", z("W1")), sub("FULL", z("Orig"))])
                                                                    + group(U32(0x800), record("CELL", 0x801, [sub("FULL", z("Camp")), sub("DATA", b"\x01\0")]), 1))])})
        self.mod("DynWin", {"DynDOLOD.esp": plugin_bytes([group("WRLD", record("WRLD", 0x800, [sub("EDID", z("W1")), sub("FULL", b"1\x962\0")]))], masters=["Child.esp"])})
        mods5, plugins5 = ["DynWin", "ChildBase", "OverRaw", "BaseClean"], ["Base.esm", "Over.esp", "Child.esp", "DynDOLOD.esp"]
        self.profile(mods5, plugins5)
        (self.ctx.profile_dir / mt.LEARNED_FILE).write_text(json.dumps({"entries": {"Base English Name": "舊武器名稱", "Camp": "營地"}}, ensure_ascii=False), encoding="utf-8")
        res5 = self.fill({"Base English Name": "舊武器名稱", "Camp": "營地"}, "r15_over_par")
        by_5 = {Path(f["path"]).name: texts(Path(f["path"])) for f in res5["files"]}
        self.assertEqual(("1\u20132", "1\u20132"), (by_5["ModOps - CHT Fill - Over.esp"][("WEAP", 0x800, "FULL", 0)], by_5["ModOps - CHT Fill - Child.esp"][("WRLD", 0x800, "FULL", 0)]))
        self.install(res5, mods5, plugins5)
        fs5 = fs.verify_final_winners(self.ctx, glyphs=None)
        self.assertEqual((True, 0), (fs5["ok"], fs5["counts"]["mojibake_left"]))

        self.mod("InlineRawEn", {"InlineRawEn.esp": plugin_bytes([
            group("WEAP", record("WEAP", 0x810, [sub("EDID", z("E1")), sub("FULL", b"Boethiah\x92s Pillow Book\0")])
                        + record("WEAP", 0x811, [sub("EDID", z("E2")), sub("FULL", b"caf\xe9s\0")]))
        ])})
        self.profile(["InlineRawEn"], ["InlineRawEn.esp"])
        res_empty = self.fill({}, "r15_en_empty")
        self.assertEqual("Boethiah's Pillow Book", texts(Path(res_empty["files"][0]["path"]))[("WEAP", 0x810, "FULL", 0)])
        self.mod("InlineRawEnCht", {"InlineRawEn.esp": plugin_bytes([
            group("WEAP", record("WEAP", 0x810, [sub("EDID", z("E1")), sub("FULL", z("波伊西亞的枕邊書"))])
                        + record("WEAP", 0x811, [sub("EDID", z("E2")), sub("FULL", z("cafés"))]))
        ])})
        self.profile(["InlineRawEn", "InlineRawEnCht"], ["InlineRawEn.esp"])
        res_pos = self.fill({"cafés": "筑波咖啡"}, "r15_en_pos")
        self.assertEqual("波伊西亞的枕邊書", texts(Path(res_pos["files"][0]["path"]))[("WEAP", 0x810, "FULL", 0)])
        self.install(res_pos, ["InlineRawEn", "InlineRawEnCht"], ["InlineRawEn.esp"])
        (emp_p := self.base / "emp.json").write_text(json.dumps({"entries": {"cafés": "筑波咖啡"}}, ensure_ascii=False), encoding="utf-8")
        sc_r2, *_ = tr._scan_with_prior_fill(self.ctx, emp_p)
        fs_r2 = fs.verify_final_winners(self.ctx, scan=sc_r2, glyphs=None)
        self.assertEqual((0, 0, True, 0), (sc_r2.report["overall"]["CHS"], sc_r2.report["overall"]["untranslated"], fs_r2["ok"], fs_r2["counts"]["mojibake_left"]))

    def test_round16_vmad_mcm_helper_loc_qust_gbk_cp1251_accent_and_verify_scan_none(self):
        self.assertEqual(("serve crème", "piñata"), (tr.repair_mojibake_text("serve cr鋗e"), tr.repair_mojibake_text("pi鎙ta")))
        self.assertEqual({}, tr.fill_mcm_config(b'{"text":"caf\\u00e9s"}', {"cafés": "テスト"})[1])
        with mock.patch.object(tr, "SKSE_UI_CONFIG_PATH", p := self.base / "skse.json"):
            p.write_text(json.dumps({"files": {}, "values": {}, "compare_equipment": {"buttoncomparetext": "動態比對"}}), encoding="utf-8")
            self.assertEqual("buttoncomparetext=動態比對\n", tr.fill_compare_translation_ini(b"buttoncomparetext=Compare\n")[0].decode("utf-8"))
        for gbk_s in ("铁剑", "雪漫城", "耐力药水", "恢复生命", "默认配置", "龍霄宮", "任务", "武器", "杂项", "兽人", "猎人", "狼人", "高手", "治疗", "我们走", "是我",
                      "尸鬼", "建筑", "确认", "价值", "剧毒", "衣柜", "广场", "丝绸", "告别", "特别", "毒蝎", "愿望", "昆虫", "战马", "根据", "胜利", "种族", "万象", "其余", "苹果", "叶子", "黑暗兄弟会", "你好，欢迎来到天际"):
            raw = gbk_s.encode("gbk")
            self.assertEqual((gbk_s, True), (tr.decode_text(raw), tr._is_corrupted_string(raw)), gbk_s)
        for non_p, exp in ((b"100\xb0C", "100°C"), (b"\xc9P\xc9E", "ÉPÉE"),
                           (b"always said \x81eRelease me\x81f", "always said 'Release me'"),
                           (b"Journeyman\x81fs Nook", "Journeyman's Nook"),
                           ("「アイアンソード」".encode("cp932"), "「アイアンソード」"),
                           (b"\x8d\x40", "\ufffd@")):
            self.assertEqual((exp, True), (tr.decode_text(non_p), tr._is_corrupted_string(non_p)), non_p)
        for ru in ("Дракон", "Кольцо", "Амулет", "Ёлка", "Воин", "Стрела", "Сила", "Свет", "Гора", "Море", "Небо", "Лицо", "Босмер", "Скелет", "воин"):
            raw = ru.encode("cp1251")
            self.assertEqual((ru, True), (tr.decode_text(raw), tr._is_corrupted_string(raw)), ru)
        for c950 in ("鐵劍", "錐錦錡", "解鎖", "[隱藏]"):
            raw = c950.encode("cp950")
            self.assertEqual((c950, False), (tr.decode_text(raw), tr._is_corrupted_string(raw)), c950)
        tbl = ts.strings_file([(1, "???"), (2, "Y" * 9)]).replace(b"Y" * 9, "铁\ufffd剑".encode("utf-8"))
        self.assertEqual({1: "Iron Sword", 2: "Steel Sword"}, tr.repair_corrupted_strings(tbl, "strings", {}, {}, {1: b"Iron Sword", 2: b"Steel Sword"})[1])
        gbk_tbl = ts.strings_file([(1, "X" * 6), (2, "Y" * 8)]).replace(b"X" * 6, "龍霄宮".encode("gbk")).replace(b"Y" * 8, "默认配置".encode("gbk"))
        self.assertEqual({1: "龍臨堡", 2: "預設配置"}, tr.repair_corrupted_strings(gbk_tbl, "strings", {}, {}, {})[1])

        self.mod("TrueHUDMod", {
            "TrueHUD.esl": plugin_bytes([group("QUST", record("QUST", 0x800, [sub("EDID", z("THMCM")), sub("VMAD", vmad("True HUD", ("General",))), sub("FULL", z("True HUD Quest"))]))]),
            "MCM/Config/TrueHUD/config.json": json.dumps({"modName": "TrueHUD", "displayName": "TrueHUD"}).encode("utf-8"),
        })
        self.mod("LocQust", {"LocQust.esp": plugin_bytes([group("QUST", record("QUST", 0x801, [sub("EDID", z("LQ")), sub("VMAD", vmad("Ignored", ("Page1",))), sub("FULL", U32(1))])
                                                                          + record("QUST", 0x802, [sub("EDID", z("LQ4")), sub("VMAD", struct.pack("<hh", 5, 2)), sub("FULL", U32(1))])
                                                                          + record("QUST", 0x803, [sub("EDID", z("LQBad")), sub("VMAD", b"\x81\x01\x02\x00\x00\x00"), sub("FULL", U32(1))]))], localized=True),
                             "Strings/LocQust_english.strings": ts.strings_file([(1, "Loc Quest")])})
        self.assertEqual([], [t for t in tr.read_plugin_text(self.mo2 / "mods/LocQust/LocQust.esp")["texts"] if t[3] == "VMAD"])
        self.mod("HealPref", {"BaseH.esp": plugin_bytes([group("WEAP", record("WEAP", 0x810, [sub("EDID", z("H1")), sub("FULL", z("Old Name"))]))])})
        self.mod("HealOver", {"OverH.esp": plugin_bytes([group("WEAP", record("WEAP", 0x810, [sub("EDID", z("H1")), sub("FULL", z("Boethiah抯 Pillow"))]))], masters=["BaseH.esp"])})
        self.mod("AccentMod", {"Accent.esp": plugin_bytes([group("WEAP", record("WEAP", 0x820, [sub("EDID", z("A1")), sub("FULL", z("cafés"))]) + record("WEAP", 0x821, [sub("EDID", z("A2")), sub("FULL", z("Épée"))]))])})
        self.mod("GbkInline", {"GbkInline.esp": plugin_bytes([group("WEAP", record("WEAP", 0x830, [sub("EDID", z("G1")), sub("FULL", "默认配置".encode("gbk") + b"\0")])
                                                                         + record("WEAP", 0x831, [sub("EDID", z("G2")), sub("FULL", "筑波劍".encode("utf-8") + b"\0")])
                                                                         + record("WEAP", 0x833, [sub("EDID", z("G4")), sub("FULL", "尸鬼".encode("gbk") + b"\0")])
                                                                         + record("WEAP", 0x832, [sub("EDID", z("G3")), sub("FULL", b"RejectPos\x92s Item\0")]))]),
                                "GbkInlineCht.esp": plugin_bytes([group("WEAP", record("WEAP", 0x832, [sub("EDID", z("G3")), sub("FULL", z("拒絕翻譯"))]))])})
        mods = ["GbkInline", "AccentMod", "HealOver", "HealPref", "LocQust", "TrueHUDMod"]
        plgs = ["TrueHUD.esl", "LocQust.esp", "BaseH.esp", "OverH.esp", "Accent.esp", "GbkInline.esp"]
        self.profile(mods, plgs)
        d16 = {"True HUD Quest": "真實任務", "True HUD": "真實 HUD", "General": "一般", "Loc Quest": "本地任務", "Old Name": "Old Name", "cafés": "咖啡館", "Boethiah's Pillow": "Boethiah's Pillow", "筑波劍": "筑波劍"}
        res16 = self.fill(d16, "r16_fill1")
        by16 = {Path(f["path"]).name: texts(Path(f["path"])) for f in res16["files"]}
        self.assertEqual({("QUST", 0x800, "FULL", 0): "真實任務", ("QUST", 0x800, "VMAD", 0): "True HUD"}, by16["ModOps - CHT Fill - TrueHUD.esp"])
        self.assertNotIn("LocQust", str(res16["skipped"]["records"]))
        self.assertEqual("咖啡館", by16["ModOps - CHT Fill - Accent.esp"][("WEAP", 0x820, "FULL", 0)])
        self.assertEqual("Boethiah's Pillow", by16["ModOps - CHT Fill - OverH.esp"][("WEAP", 0x810, "FULL", 0)])
        self.assertEqual(("預設配置", "尸鬼"), (by16["ModOps - CHT Fill - GbkInline.esp"][("WEAP", 0x830, "FULL", 0)], by16["ModOps - CHT Fill - GbkInline.esp"][("WEAP", 0x833, "FULL", 0)]))
        self.install(res16, mods, plgs)
        # Run 2 with empty learned dict on GbkInline default-config GBK + scan=None verify_final_winners
        res_empty = tr.build_cht_fill(self.ctx, {"True HUD Quest": "真實任務", "Loc Quest": "本地任務", "cafés": "咖啡館"}, self.base / "r16_fill2" / tr.FILL_NAME)
        by16_r2 = {Path(f["path"]).name: texts(Path(f["path"])) for f in res_empty["files"]}
        self.assertEqual("預設配置", by16_r2["ModOps - CHT Fill - GbkInline.esp"][("WEAP", 0x830, "FULL", 0)])
        # Test _t6a_problem rejection on raw_corrupt EN falling back to UTF-8 (RejectPos's Item)
        self.mod("RejectPosCht", {"GbkInline.esp": plugin_bytes([group("WEAP", record("WEAP", 0x832, [sub("EDID", z("G3")), sub("FULL", z("無關翻譯"))]))])})
        self.mod("GbkInline", {"GbkInline.esp": plugin_bytes([group("WEAP", record("WEAP", 0x830, [sub("EDID", z("G1")), sub("FULL", "默认配置".encode("gbk") + b"\0")])
                                                              + record("WEAP", 0x831, [sub("EDID", z("G2")), sub("FULL", z("Iron Sword"))])
                                                              + record("WEAP", 0x832, [sub("EDID", z("G3")), sub("FULL", b"RejectPos\x92s Item\0")]))])})
        self.profile(["GbkInline", "RejectPosCht", "AccentMod", "TrueHUDMod", "LocQust"], ["TrueHUD.esl", "LocQust.esp", "Accent.esp", "GbkInline.esp"])
        with mock.patch.object(tr, "reuse_problem", side_effect=lambda en, _c: "forced" if "RejectPos" in en else None):
            r_rej = tr.build_cht_fill(self.ctx, {"Iron Sword": "筑波之劍", "True HUD Quest": "真實任務", "Loc Quest": "本地任務", "cafés": "咖啡館", "Boethiah's Pillow": "波伊西亞之枕", "Boethiah's Pillow Book": "波伊西亞之書"}, self.base / "r16_rej" / tr.FILL_NAME)
        self.assertEqual("RejectPos's Item", texts(next(Path(f["path"]) for f in r_rej["files"] if f["source"] == "GbkInline.esp"))[("WEAP", 0x832, "FULL", 0)])
        (self.ctx.profile_dir / mt.LEARNED_FILE).write_text(json.dumps({"entries": {"Iron Sword": "筑波之劍", "True HUD Quest": "真實任務", "Loc Quest": "本地任務", "cafés": "咖啡館", "RejectPos's Item": "拒後名"}}, ensure_ascii=False), encoding="utf-8")
        r_ok = tr.build_cht_fill(self.ctx, tr.load_dictionary(self.ctx.profile_dir / mt.LEARNED_FILE), self.base / "r16_fin" / tr.FILL_NAME)
        self.install(r_ok, ["GbkInline", "RejectPosCht", "AccentMod", "TrueHUDMod", "LocQust"], ["TrueHUD.esl", "LocQust.esp", "Accent.esp", "GbkInline.esp"])
        rep_none = fs.verify_final_winners(self.ctx, glyphs=None)
        self.assertEqual((True, 0, 0, 0), (rep_none["ok"], rep_none["counts"]["english_left"], rep_none["counts"]["simplified_left"], rep_none["counts"]["mojibake_left"]))

        # R18-R20: SMF font patch (section/value comments stripped), CommunityShaders PascalCase & _sync_fill_dir casefold, skse_ui/tween_json validated_targets & fingerprint
        smf_ini = "[General]\nToggleKey = F1\n\n[Fonts] ; font config\nPrimaryFont = Futura Condensed (EN) ; comment\nEnableChinese = false ; off\nEnableJapanese = false\n\n[DebugFont] ; debug\nPrimaryFont = KeepMe\n"
        self.mod("SmfCsMod", {
            "SKSE/Plugins/SKSEMenuFramework.ini": smf_ini.replace("\n", "\r\n"),
            "SKSE/Plugins/CommunityShaders/Themes/Dark.json": '{"name": "Active"}\n',
            "SKSE/Plugins/CommunityShaders/Translations/en.json": '{\n  "_meta": {\n    "language": "English",\n    "locale": "en"\n  },\n  "common.active": "Active",\n  "common.missing": "Untranslated Key"\n}\n',
            "SKSE/Plugins/po3_NameThoseAshpiles.ini": "[Strings]\nname = [npc]'s [ashpile]\n",
            "Interface/tweenoptions/demo.json": '{"menuName": "Skills"}\n',
        })
        self.profile(["SmfCsMod"], [])
        inp_before = tr.cht_pipeline_inputs(self.ctx)
        self.assertTrue({"modops_lstring.py", "modops_vfs_engine.py"} <= {Path(p).name for p in inp_before["files"]})
        ov_smf = self.mo2 / "overwrite" / tr._SMF_FONT_INI
        ov_smf.parent.mkdir(parents=True, exist_ok=True)
        ov_smf.write_text(smf_ini, encoding="utf-8")
        self.assertNotEqual(inp_before, tr.cht_pipeline_inputs(self.ctx))
        ov_smf.unlink()
        self.assertEqual(inp_before, tr.cht_pipeline_inputs(self.ctx))
        sc18 = tr.scan_profile(self.ctx)
        patched_raw, patched_chg = tr._patch_smf_font_ini(smf_ini.encode("utf-8"))
        self.assertEqual(({"primaryfont": "Futura Condensed (CN)", "enablechinese": "true"}, {}, True), (
            patched_chg, tr._patch_smf_font_ini(patched_raw)[1], "PrimaryFont = KeepMe" in patched_raw.decode("utf-8")))
        self.assertEqual({"primaryfont": "Futura Condensed (CN)", "enablechinese": "true"}, tr._patch_smf_font_ini(b"[Fonts]\nPrimaryFont = Futura Condensed (CN) ; stale\nEnableChinese = true ; stale\n")[1])
        r18 = tr.build_cht_fill(self.ctx, {"Active": "啟用", "Skills": "技能"}, self.base / "r18_fill" / tr.FILL_NAME, scan=sc18)
        by_rel = {row["relative"]: Path(row["path"]) for row in r18["resource_files"]}
        self.assertNotIn("SKSE/Plugins/CommunityShaders/Translations/en.json", by_rel)
        self.assertIn("SKSE/Plugins/CommunityShaders/Themes/Dark.json", by_rel)
        self.assertEqual(("Futura Condensed (CN)", "true", "zh_TW", "繁體中文", "啟用", "Untranslated Key"), (
            next(l.split("=", 1)[1].strip() for l in by_rel["SKSE/Plugins/SKSEMenuFramework.ini"].read_text("utf-8").splitlines() if l.startswith("PrimaryFont")),
            next(l.split("=", 1)[1].strip() for l in by_rel["SKSE/Plugins/SKSEMenuFramework.ini"].read_text("utf-8").splitlines() if l.startswith("EnableChinese")),
            (cs_doc := json.loads(by_rel["SKSE/Plugins/CommunityShaders/Translations/zh_TW.json"].read_text("utf-8")))["_meta"]["locale"],
            cs_doc["_meta"]["language"], cs_doc["common.active"], cs_doc["common.missing"],
        ))
        self.assertNotIn("Interface/ImGuiIcons/Fonts/JunkItOverlay-CJK.ttf", by_rel)
        self.assertEqual([("skse_ui", "Untranslated Key")], [(g["surface"], g["text"]) for g in r18["skipped"]["gaps"]])
        self.assertIn("po3_NameThoseAshpiles.ini", ",".join(by_rel))
        sync_tgt = self.base / "sync_tgt"
        (sync_tgt / "SKSE/Plugins/communityshaders/themes").mkdir(parents=True)
        (sync_tgt / "SKSE/Plugins/communityshaders/themes/Dark.json").write_text("old", encoding="utf-8")
        modops._sync_fill_dir(self.base / "r18_fill", sync_tgt)
        self.assertEqual(json.loads(by_rel["SKSE/Plugins/CommunityShaders/Themes/Dark.json"].read_text("utf-8")), json.loads((sync_tgt / "SKSE/Plugins/communityshaders/themes/Dark.json").read_text("utf-8")))
        self.install(r18, ["SmfCsMod"], [])
        sc19_en = tr.scan_profile(self.ctx)
        self.assertEqual(1, sc19_en.report["overall"]["EN"])
        rep19 = fs.verify_final_winners(self.ctx, scan=sc19_en, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertEqual((False, 1), (rep19["ok"], rep19["counts"]["english_left"]))
        shutil.rmtree(self.mo2 / "mods" / tr.FILL_MOD, ignore_errors=True)
        self.mod("HintUiMod", {
            "SKSE/Plugins/CommunityShaders/Translations/en.json": '{"k": "Build"}\n',
            "Interface/tweenoptions/demo.json": '{"menuName": "Myriad"}\n',
        })
        self.profile(["HintUiMod"], [])
        (h20 := self.base / "dict20.json").write_text(json.dumps({"entries": {"Build": "筑城之劍", "Myriad": "万象之書"}}, ensure_ascii=False), encoding="utf-8")
        (self.ctx.profile_dir / mt.LEARNED_FILE).write_text(h20.read_text(encoding="utf-8"), encoding="utf-8")
        p20 = tr.cht_pipeline(self.ctx, self.base / "r20_pipe", h20)
        self.assertEqual((0, 2), (p20["coverage"]["after"]["CHS"], p20["coverage"]["after"]["CHT"]))
        f20 = tr.build_cht_fill(self.ctx, tr.load_dictionary(h20), self.base / "r20_fill" / tr.FILL_NAME)
        self.install(f20, ["HintUiMod"], [])
        r20 = fs.verify_final_winners(self.ctx, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertEqual((True, 0, 0), (r20["ok"], r20["counts"]["english_left"], r20["counts"]["simplified_left"]))
        # R21: scan_profile non-FILL_MOD .strings provenance prevents harvest poisoning on Run 2; skse_ui ID/values; intact() casefold
        shutil.rmtree(self.mo2 / "mods" / tr.FILL_MOD, ignore_errors=True)
        self.mod("ProvBase", {"ProvBase.esm": plugin_bytes([group("MGEF", record("MGEF", 0x800, [sub("EDID", z("PB")), sub("DNAM", U32(1))]))], localized=True),
                              "Strings/ProvBase_english.strings": ts.strings_file([(1, "原始繁中")])})
        self.mod("ProvMid", {"ProvMid.esp": plugin_bytes([group("MGEF", record("MGEF", 0x800, [sub("EDID", z("PB")), sub("DNAM", U32(1))]))], masters=["ProvBase.esm"], localized=True),
                             "Strings/ProvMid_english.strings": ts.strings_file([(1, "Drain Health")])})
        self.mod("ProvTop", {"ProvTop.esp": plugin_bytes([group("MGEF", record("MGEF", 0x800, [sub("EDID", z("PB")), sub("DNAM", U32(1))]))], masters=["ProvBase.esm"], localized=True),
                             "Strings/ProvTop_english.strings": ts.strings_file([(1, "Drain Health")])})
        self.profile(["ProvBase", "ProvMid", "ProvTop"], ["ProvBase.esm", "ProvMid.esp", "ProvTop.esp"])
        (d21 := self.base / "dict21.json").write_text(json.dumps({"entries": {"Drain Health": "吸取生命"}}, ensure_ascii=False), encoding="utf-8")
        (self.ctx.profile_dir / mt.LEARNED_FILE).write_text(d21.read_text(encoding="utf-8"), encoding="utf-8")
        p21_r1 = tr.cht_pipeline(self.ctx, self.base / "r21_p1", d21)
        self.assertEqual((100.0, 0), (p21_r1["coverage"]["after"]["percent_cht"], p21_r1["coverage"]["after"]["EN"]))
        self.install(tr.build_cht_fill(self.ctx, {"Drain Health": "吸取生命"}, self.base / "r21_f1" / tr.FILL_NAME), ["ProvBase", "ProvMid", "ProvTop"], ["ProvBase.esm", "ProvMid.esp", "ProvTop.esp"])
        p21_r2 = tr.cht_pipeline(self.ctx, self.base / "r21_p2", d21)
        self.assertEqual((100.0, 0, True, 0, "原始繁中"), (
            p21_r2["coverage"]["after"]["percent_cht"], p21_r2["coverage"]["after"]["EN"],
            (r21_v := fs.verify_final_winners(self.ctx, allowlist_path=self.base / "none.json", glyphs=None))["ok"], r21_v["counts"]["english_left"],
            tr.harvest_dictionary(tr.scan_profile(self.ctx))["entries"].get("Drain Health"),
        ))
        shutil.rmtree(self.mo2 / "mods" / tr.FILL_MOD, ignore_errors=True)
        self.mod("McmIdMod", {
            "SKSE/Plugins/MCM-Unlocked_UserData.json": '{"T::TrueHUD": {"Name": "TrueHUD"}}\n',
            "SKSE/Plugins/po3_NameThoseAshpiles.ini": "[Strings]\nname = [npc]'s [ashpile]\n",
        })
        self.profile(["McmIdMod"], [])
        (d21_ui := self.base / "dict21_ui.json").write_text(json.dumps({"entries": {"TrueHUD": "万象真實HUD"}}, ensure_ascii=False), encoding="utf-8")
        (self.ctx.profile_dir / mt.LEARNED_FILE).write_text(d21_ui.read_text(encoding="utf-8"), encoding="utf-8")
        self.assertTrue(tr._verified_target_pair("[npc]'s [ashpile]", "[npc]的[ashpile]", {}, surface="skse_ui"))
        p21_ui = tr.cht_pipeline(self.ctx, self.base / "r21_ui", d21_ui)
        self.install(tr.build_cht_fill(self.ctx, tr.load_dictionary(d21_ui), self.base / "r21_uif" / tr.FILL_NAME), ["McmIdMod"], [])
        r21_uiv = fs.verify_final_winners(self.ctx, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertEqual((0, 2, True, 0, 0), (p21_ui["coverage"]["after"]["CHS"], p21_ui["coverage"]["after"]["CHT"], r21_uiv["ok"], r21_uiv["counts"]["english_left"], r21_uiv["counts"]["simplified_left"]))
        self.mod("CsThemeOnly", {"SKSE/Plugins/CommunityShaders/Themes/Dark.json": '{"DisplayName": "Dark Theme"}\n'})
        self.profile(["CsThemeOnly"], [])
        (self.ctx.profile_dir / "loadorder.txt").write_text("", encoding="utf-8")
        (self.ctx.profile_dir / mt.LEARNED_FILE).write_text(json.dumps({"entries": {"Dark Theme": "深色主題"}}, ensure_ascii=False), encoding="utf-8")
        out_fill = self.mo2 / "mods" / tr.FILL_MOD
        stale_p = out_fill / "SKSE/Plugins/communityshaders/themes/Dark.json"
        stale_p.parent.mkdir(parents=True, exist_ok=True)
        stale_p.write_text("stale", encoding="utf-8")
        modops.write_json(out_fill / modops.CHT_FILL_RECEIPT, {"schema": "modops.cht-fill-receipt.v1", "mod": tr.FILL_MOD, "outputs": {"SKSE/Plugins/communityshaders/themes/Dark.json": modops.sha256(stale_p)}, "plugins": []})
        (cat_f := self.base / "empty_cat.json").write_text('{"entries": []}', encoding="utf-8")
        self.ctx.catalogue, real_sync = cat_f, modops._sync_fill_dir
        with mock.patch.object(modops, "_swap_fill_dir", side_effect=lambda o, p, _pv: (real_sync(p, o), "inplace")[1]), mock.patch.object(mt, "sync_hand_dictionary"):
            g1, g2 = modops.generate_cht_fill(self.ctx), modops.generate_cht_fill(self.ctx)
        self.assertEqual((False, True), (g1["cached"], g2["cached"]))

    def test_round22_decode_overlap_validation_receipts_and_copies(self):
        for w in ("独孤城", "魔法", "宝剑", "炼金", "金币", "巨龙", "帝国", "钢剑", "恶魔", "毁灭", "格挡", "等级", "关闭", "附魔", "扒窃", "皮革",
                  "强大", "强度", "进阶皮肤", "魔法值。", "你是从哪裡来到天际省的？", "物理次粗糙度倍率", "清空", "看着", "我们走着瞧", "黑暗兄弟会",
                  "兽人", "猎人", "狼人", "高手", "治疗", "我们走", "是我"):
            self.assertEqual(w, tr.decode_text(w.encode("gbk")), w)
        for ru in ("ВНИМАНИЕ", "ОРУЖИЕ", "СВИТОК", "ДРАКОН", "ВОИН", "ВОДА", "ЗМЕЯ", "МЕНЮ", "СТАТУС", "СТРЕЛА", "СИЛА", "ГОРА", "КОЛЬЦО", "ЁЛКА",
                   "Внимание", "Морозный паук"):
            self.assertEqual(ru, tr.decode_text(ru.encode("cp1251")), ru)
        for c950 in ("可悲", "令人悲傷", "HP 可悲", "參數", "敏捷", "僅 AO", "魔法值。"):
            self.assertEqual(c950, tr.decode_text(c950.encode("cp950")), c950)
        for raw, exp in ((b"I\xb4d", "I'd"), (b"don\xb4t", "don't"), (b"he\xb4s", "he's"), (b"I\xb4m", "I'm")):
            self.assertEqual(exp, tr.decode_text(raw), raw)

        self.mod("PosBase", {"PosBase.esp": plugin_bytes([
            group("WEAP", record("WEAP", 0x800, [sub("EDID", z("P1")), sub("FULL", z("Tsukuba Edge"))])
                        + record("WEAP", 0x801, [sub("EDID", z("P2")), sub("FULL", z("Tsukuba Edge"))]))
        ])})
        self.mod("PosCht", {"PosBase.esp": plugin_bytes([
            group("WEAP", record("WEAP", 0x800, [sub("EDID", z("P1")), sub("FULL", z("築波利刃"))])
                        + record("WEAP", 0x801, [sub("EDID", z("P2")), sub("FULL", z("築波鋒刃"))]))
        ])})
        ja_src = "ソリチュードの筑波刃"
        self.mod("JaShip", {"JaShip.esp": plugin_bytes([group("WEAP", record("WEAP", 0x810, [sub("EDID", z("J1")), sub("FULL", z(ja_src))]))])})
        self.mod("OwnerRes", {
            "Interface/Translations/OwnerRes_english.txt": b"\xff\xfe" + "$k1\tBanish Daedra\r\n".encode("utf-16-le"),
        })
        self.mod("OwnerResCht", {
            "Interface/Translations/OwnerRes_english.txt": b"\xff\xfe" + "$k1\t驅逐魔族筑壘\r\n".encode("utf-16-le"),
        })
        (ja_p := self.base / "ja22.json").write_text(json.dumps({
            "schema": tr.JAPANESE_SOURCE_SCHEMA,
            "entries": [{"plugin": "JaShip.esp", "formid": "jaship.esp:000810", "subrecord": "FULL", "n": 0, "ja": ja_src, "cht": "雪漫筑波之刃"}],
        }, ensure_ascii=False), encoding="utf-8")
        mods22 = ["OwnerResCht", "OwnerRes", "JaShip", "PosBase", "PosCht"]
        plgs22 = ["PosBase.esp", "JaShip.esp"]
        self.profile(mods22, plgs22)
        with mock.patch.object(tr, "JAPANESE_SOURCE_PATH", ja_p):
            built22 = tr.build_cht_fill(self.ctx, {}, self.base / "r22_fill" / tr.FILL_NAME, japanese_source=ja_p)
            ja_fill = texts(next(Path(f["path"]) for f in built22["files"] if f["source"] == "JaShip.esp"))[("WEAP", 0x810, "FULL", 0)]
            self.assertEqual("白漫筑波之刃", ja_fill)
            self.install(built22, mods22, plgs22)
            shutil.copy2(self.base / "r22_fill" / tr.SOURCE_RECEIPT_NAME, self.mo2 / "mods" / tr.FILL_MOD / tr.SOURCE_RECEIPT_NAME)
            self.assertEqual("築波利刃", texts(self.mo2 / "mods" / tr.FILL_MOD / "ModOps - CHT Fill - PosBase.esp")[("WEAP", 0x800, "FULL", 0)])
            self.assertEqual("驅逐魔神築壘", tr.parse_translation_txt(self.mo2 / "mods" / tr.FILL_MOD / "Interface/Translations/OwnerRes_english.txt")["$k1"])
            with mock.patch.object(tr, "_verified_target_pair", return_value=False):
                self.assertEqual(("驅逐魔族筑壘", "驅逐魔神築壘"), tr._validated_installed_fill_targets(tr.scan_profile(self.ctx), {})["translation_txt"][("interface/translations/ownerres_english.txt", "$k1", 0)])
            self.assertIn(("posbase.esp", 0x800, "FULL", 0), tr._validated_installed_fill_targets(tr.scan_profile(self.ctx), {})["plugin_text"])
            rep22 = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
            self.assertEqual((True, 0, 0, 0), (rep22["ok"], rep22["counts"]["english_left"], rep22["counts"]["japanese_left"], rep22["counts"]["taiwan_unify_left"]))
            self.profile(["OwnerResCht", "OwnerRes", "JaShip", "PosBase"], plgs22)
            self.install(built22, ["OwnerResCht", "OwnerRes", "JaShip", "PosBase"], plgs22)
            shutil.copy2(self.base / "r22_fill" / tr.SOURCE_RECEIPT_NAME, self.mo2 / "mods" / tr.FILL_MOD / tr.SOURCE_RECEIPT_NAME)
            self.assertIn(("posbase.esp", 0x800, "FULL", 0), tr._validated_installed_fill_targets(tr.scan_profile(self.ctx), {})["plugin_text"])
            rep_rec = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
            self.assertTrue(rep_rec["ok"])
            fill_p = self.mo2 / "mods" / tr.FILL_MOD / "ModOps - CHT Fill - PosBase.esp"
            fill_p.write_bytes(fill_p.read_bytes().replace("築波利刃".encode("utf-8"), "筑波亂改".encode("utf-8")))
            self.assertNotIn(("posbase.esp", 0x800, "FULL", 0), tr._validated_installed_fill_targets(tr.scan_profile(self.ctx), {})["plugin_text"])
            rep_bad = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
            self.assertEqual((False, 1), (rep_bad["ok"], rep_bad["counts"]["english_left"]))

        (self.game / "Data/Strings").mkdir(parents=True, exist_ok=True)
        (self.game / "Data/Update.esm").write_bytes(plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("U1")), sub("FULL", U32(1))]))], localized=True))
        (self.game / "Data/Strings/Update_english.strings").write_bytes(ts.strings_file([(1, "Goat")]))
        self.mod("CleanedMasters", {"Update.esm": plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("U1")), sub("FULL", U32(1))]))], localized=True)})
        self.mod(tr.FILL_MOD, {
            "Update.esm": plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("U1")), sub("FULL", z("山羊"))]))]),
            "Strings/Update_english.strings": ts.strings_file([(1, "山羊")]),
        })
        self.profile([tr.FILL_MOD, "CleanedMasters"], ["Update.esm"])
        sc_copy = tr.scan_profile(self.ctx)
        self.assertEqual([tr.GAME_LABEL, "CleanedMasters"], [c["mod"] for c in tr.plugin_copies(sc_copy)["update.esm"]])
        self.assertEqual((0, [], {}), (tr._decoded_copy(sc_copy, tr.plugin_copies(sc_copy)["update.esm"][0])["cht"], tr.fit_table(sc_copy), tr.harvest_dictionary(sc_copy)["entries"]))

    def test_round23_r22_adversarial_regressions(self):
        # Area 1: symbols/fullwidth, CJK+lowercase, GB2312 L2, _CYR_MIX, ok_p clean filter, acute CJK lookahead
        for w in ("等級１０", "●開啟", "○關閉", "※注意：★推薦★", "等級ＡＢＣ", "安裝mod後重新啟動", "開啟debug模式",
                  "請安裝skse後再試", "雙持重擊flag，用以簡化判定條件", "版本1的mod列表", "谷奪", "谷乾", "每賜", "求賜",
                  "I悲劇", "NPC悲劇", "HP悲劇", "Boss悲鳴", "A悲傷"):
            self.assertEqual(w, tr.decode_text(w.encode("cp950")), w)
        for w in ("等级１０", "攻击力＋１０", "开启debug模式", "召唤骷髅马", "召唤黑骷髅", "龙骨马铠", "雷霆斗篷", "雷霆风暴",
                  "翡翠谷", "德雷莫拉戟", "匕首风格 (大家)", "琥珀", "蝙蝠", "蜥蜴", "琥珀领", "湮灭引擎", "茱莉亚", "噤声"):
            self.assertEqual(w, tr.decode_text(w.encode("gbk")), w)
        for raw, exp in ((b"Mj\xf6llnir", "Mjöllnir"), (b"\xc9lan", "Élan")):
            self.assertEqual(exp, tr.decode_text(raw), raw)
        self.assertFalse({"é", "\uf0d7"} & tr._decode_stats()[5])

        # Area 2: _verified_owner_pair protection + reverse tamper + WEAP/VMAD CHS taiwan_unify
        self.assertTrue(tr._verified_owner_pair("驅逐外來神祇筑波", "驅逐魔神祇筑波", {}, surface="translation_txt"))
        self.assertFalse(tr._verified_owner_pair("Banish Daedra", "驅逐魔族筑波", {"Banish Daedra": "驅逐魔神筑波"}, surface="translation_txt"))
        self.mod("ChsUnifyMod", {"ChsUnify.esp": plugin_bytes([
            group("WEAP", record("WEAP", 0x800, [sub("EDID", z("W1")), sub("FULL", z("雪漫筑波劍"))])),
            group("QUST", record("QUST", 0x801, [sub("EDID", z("Q1")), sub("VMAD", vmad("全屏筑波配置"))])),
        ])})
        self.mod("QlMod", {"Interface/Translations/QuickLootIE_english.txt": b"\xff\xfe" + "$qlie_Other\tExit\r\n".encode("utf-16-le")})
        ql_dict = {"Exit": "離開", "Enchanted Items": "万象附魔物品"}
        self.profile(["QlMod", "ChsUnifyMod"], ["ChsUnify.esp"])
        (self.ctx.profile_dir / mt.LEARNED_FILE).write_text(json.dumps({"entries": ql_dict}, ensure_ascii=False), encoding="utf-8")
        built_u = tr.build_cht_fill(self.ctx, ql_dict, self.base / "r23_u" / tr.FILL_NAME)
        by_u = texts(Path(built_u["files"][0]["path"]))
        self.assertEqual(("白漫筑波劍", "全螢幕筑波設定"), (by_u[("WEAP", 0x800, "FULL", 0)], by_u[("QUST", 0x801, "VMAD", 0)]))
        self.install(built_u, ["QlMod", "ChsUnifyMod"], ["ChsUnify.esp"])
        shutil.copy2(self.base / "r23_u" / tr.SOURCE_RECEIPT_NAME, self.mo2 / "mods" / tr.FILL_MOD / tr.SOURCE_RECEIPT_NAME)
        rep_u = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertEqual((True, 0, 0), (rep_u["ok"], rep_u["counts"]["english_left"], rep_u["counts"]["taiwan_unify_left"]))

        # Cross-fill spoofing, stale receipt vs dict/PosCht, _t6a_problem receipt rejection, un-unified JA rejection
        self.mod("SpoofA", {"SpoofA.esp": plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("S1")), sub("FULL", z("Alpha Edge"))]))])})
        self.mod("SpoofB", {"SpoofB.esp": plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("S1")), sub("FULL", z("Alpha Edge"))]))])})
        self.mod("PosCht2", {"SpoofA.esp": plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("S1")), sub("FULL", z("萬象鋒刃"))]))])})
        fa = self.mo2 / "mods" / tr.FILL_MOD / "ModOps - CHT Fill - SpoofA.esp"
        fb = self.mo2 / "mods" / tr.FILL_MOD / "ModOps - CHT Fill - SpoofB.esp"
        self.mod(tr.FILL_MOD, {
            fa.name: plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("S1")), sub("FULL", z("筑波冒充"))]))], masters=["SpoofA.esp"]),
            fb.name: plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("S1")), sub("FULL", z("筑波冒充"))]))], masters=["SpoofB.esp"]),
        })
        (self.mo2 / "mods" / tr.FILL_MOD / tr.SOURCE_RECEIPT_NAME).write_text(json.dumps({
            "schema": tr.SOURCE_RECEIPT_SCHEMA,
            "fills": {fa.name: {"sha256": modops.sha256(fa), "entries": [["SpoofB.esp", "spoofb.esp", 0x800, "FULL", 0, "Alpha Edge", "筑波冒充"]]}},
        }, ensure_ascii=False), encoding="utf-8")
        self.profile([tr.FILL_MOD, "SpoofB", "SpoofA", "PosCht2"], ["SpoofA.esp", "SpoofB.esp", fa.name, fb.name])
        self.assertNotIn(("spoofb.esp", 0x800, "FULL", 0), tr._validated_installed_fill_targets(tr.scan_profile(self.ctx), {})["plugin_text"])
        (self.mo2 / "mods" / tr.FILL_MOD / tr.SOURCE_RECEIPT_NAME).write_text(json.dumps({
            "schema": tr.SOURCE_RECEIPT_SCHEMA,
            "fills": {fb.name: {"sha256": modops.sha256(fb), "entries": [["SpoofB.esp", "spoofb.esp", 0x800, "FULL", 0, "Alpha Edge", "筑波冒充"]]}},
        }, ensure_ascii=False), encoding="utf-8")
        self.assertNotIn(("spoofb.esp", 0x800, "FULL", 0), tr._validated_installed_fill_targets(tr.scan_profile(self.ctx), {"Alpha Edge": "阿爾法鋒刃"})["plugin_text"])
        self.mod("Worship", {"Worship.esp": plugin_bytes([group("WEAP", record("WEAP", 0x820, [sub("EDID", z("W2")), sub("FULL", z("Worship Aedra"))]))])})
        fw = self.mo2 / "mods" / tr.FILL_MOD / "ModOps - CHT Fill - Worship.esp"
        self.mod(tr.FILL_MOD, {fw.name: plugin_bytes([group("WEAP", record("WEAP", 0x820, [sub("EDID", z("W2")), sub("FULL", z("崇拜諸神筑波"))]))], masters=["Worship.esp"])})
        (self.mo2 / "mods" / tr.FILL_MOD / tr.SOURCE_RECEIPT_NAME).write_text(json.dumps({
            "schema": tr.SOURCE_RECEIPT_SCHEMA,
            "fills": {fw.name: {"sha256": modops.sha256(fw), "entries": [["Worship.esp", "worship.esp", 0x820, "FULL", 0, "Worship Aedra", "崇拜諸神筑波"]]}},
        }, ensure_ascii=False), encoding="utf-8")
        self.profile([tr.FILL_MOD, "Worship"], ["Worship.esp", fw.name])
        self.assertFalse(fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)["ok"])

        self.mod("JaUnify", {"JaUnify.esp": plugin_bytes([group("WEAP", record("WEAP", 0x830, [sub("EDID", z("J9")), sub("FULL", z("ソリチュードの刃"))]))])})
        fj = self.mo2 / "mods" / tr.FILL_MOD / "ModOps - CHT Fill - JaUnify.esp"
        self.mod(tr.FILL_MOD, {fj.name: plugin_bytes([group("WEAP", record("WEAP", 0x830, [sub("EDID", z("J9")), sub("FULL", z("雪漫筑波刃"))]))], masters=["JaUnify.esp"])})
        (ja_bad := self.base / "ja23.json").write_text(json.dumps({
            "schema": tr.JAPANESE_SOURCE_SCHEMA,
            "entries": [{"plugin": "JaUnify.esp", "formid": "jaunify.esp:000830", "subrecord": "FULL", "n": 0, "ja": "ソリチュードの刃", "cht": "雪漫筑波刃"}],
        }, ensure_ascii=False), encoding="utf-8")
        self.profile([tr.FILL_MOD, "JaUnify"], ["JaUnify.esp", fj.name])
        with mock.patch.object(tr, "JAPANESE_SOURCE_PATH", ja_bad):
            self.assertNotIn(("jaunify.esp", 0x830, "FULL", 0), tr._validated_installed_fill_targets(tr.scan_profile(self.ctx), {})["plugin_text"])

        # Malformed receipt / japanese source never crash
        for bad_entries in (None, [[123, "worship.esp", 0x820, "FULL", 0, "a", "b"]], [["Worship.esp", ["o"], 0x820, "FULL", 0, "a", "b"]], [["Worship.esp", "worship.esp", True, "FULL", 0, "a", "b"]]):
            (self.mo2 / "mods" / tr.FILL_MOD / tr.SOURCE_RECEIPT_NAME).write_text(json.dumps({
                "schema": tr.SOURCE_RECEIPT_SCHEMA, "fills": {fw.name: {"sha256": modops.sha256(fw), "entries": bad_entries}},
            }), encoding="utf-8")
            self.assertEqual({}, tr._read_source_receipts(tr.scan_profile(self.ctx))[0])
        for bad_ja in (None, [{"plugin": "J.esp", "formid": "j.esp:800", "subrecord": ["FULL"], "n": 0, "ja": "あ", "cht": "甲"}], [{"plugin": "J.esp", "formid": "j.esp:800", "subrecord": "FULL", "n": True, "ja": "あ", "cht": "甲"}]):
            ja_bad.write_text(json.dumps({"schema": tr.JAPANESE_SOURCE_SCHEMA, "entries": bad_ja}, ensure_ascii=False), encoding="utf-8")
            self.assertEqual(({}, {"malformed row": 1}), tr.read_japanese_source(ja_bad))

        # modops.py intact() non-string plugins & parked reports junction/symlink guard
        self.mod("TinyTheme", {"SKSE/Plugins/CommunityShaders/Themes/Dark.json": '{"DisplayName": "Dark Theme"}\n'})
        self.profile(["TinyTheme"], [])
        (self.ctx.profile_dir / "loadorder.txt").write_text("", encoding="utf-8")
        (self.ctx.profile_dir / mt.LEARNED_FILE).write_text(json.dumps({"entries": {"Dark Theme": "深色主題"}}, ensure_ascii=False), encoding="utf-8")
        (cat23 := self.base / "cat23.json").write_text('{"entries": []}', encoding="utf-8")
        self.ctx.catalogue, self.ctx.backup = cat23, self.base / "bak23"
        out23 = self.mo2 / "mods" / tr.FILL_MOD
        shutil.rmtree(out23, ignore_errors=True)
        with mock.patch.object(modops, "_swap_fill_dir", side_effect=lambda o, p, _pv: (shutil.copytree(p, o, dirs_exist_ok=True), "inplace")[1]), mock.patch.object(mt, "sync_hand_dictionary"):
            g_ok = modops.generate_cht_fill(self.ctx)
            rec_p = out23 / modops.CHT_FILL_RECEIPT
            rec_d = json.loads(rec_p.read_text(encoding="utf-8"))
            rec_d["plugins"] = [123]
            rec_p.write_text(json.dumps(rec_d), encoding="utf-8")
            g_nonstr = modops.generate_cht_fill(self.ctx)
            park_d = self.ctx.backup / modops.CHT_FILL_PARK
            shutil.copytree(out23, park_d / "output")
            (park_d / "reports").mkdir()
            for rname in modops.CHT_FILL_REPORTS:
                shutil.copy2(self.ctx.profile_dir / "modops-translate" / rname, park_d / "reports" / rname)
            shutil.rmtree(out23)
            with mock.patch.object(modops, "_is_link", side_effect=lambda p: Path(p) == park_d / "reports"):
                g_park = modops.generate_cht_fill(self.ctx)
        self.assertEqual((False, False, False), (g_ok["cached"], g_nonstr["cached"], g_park["cached"]))

    def test_round24_r23_adversarial_regressions(self):
        # 1. Out-of-sample CP950, ─ (em-dash), tags/[pagebreak], rare chars, and _EMBEDDED_CJK spacing
        for s in ("我們只能說，兩者皆是，也兩者皆非──那是神聖的奧秘。", "他說──不。",
                  "<p align=\"center\">飢腸轆轆</p>", "飢腸轆轆", "魚缸", "火砲", "櫥櫃",
                  "（打嗝）", "*嘟囔*", "亞沃", "黑檀岩驚厥戰錘", "[pagebreak]飢腸轆轆",
                  '<font face="$HandwrittenFont" size="18"><b>4E 201 飢腸轆轆</b></font>',
                  "有bug嗎", "按shift鍵", "第1頁mod", "【高】", "＃1 護甲"):
            self.assertEqual(s, tr.decode_text(s.encode("cp950")), s)
        for s in ("有bug吗", "按shift键", "第1页mod", "你是从哪里来到天际省的？"):
            self.assertEqual(s, tr.decode_text(s.encode("gbk")), s)
        for s in ("Mjöllnir", "Élan", "Épée", "L'Épée", "Dovahkiin’s Épée", "I’d", "don’t"):
            exp = s.translate(tr._ASCII_PUNCT)
            self.assertEqual(exp, tr.decode_text(s.encode("cp1252")), s)

        # 2. GBK Zone-1 punctuation vs CP950 symbols & corruption detection
        for g in ("【高】", "【低】", "【边框】", "【马厩】", "【剑】", "《龙》", "“好”", "“不”", "‘不’",
                  "「风」", "『冰』", "〈火〉", "〔雷〕", "那……", "不……", "嘿嘿……", "嘿嘿嘿嘿……"):
            raw = g.encode("gbk")
            self.assertEqual((g, True), (tr.decode_text(raw), tr._is_corrupted_string(raw)), g)
        self.assertFalse(tr._is_corrupted_string("【高】".encode("cp950")))
        self.assertFalse(tr._is_corrupted_string("＃1 護甲".encode("cp950")))

        # 10. Russian CP1251 mixed typography + 4-byte ALL-CAPS
        for ru in ("Всё", "Шёлк", "«Довакин пришёл» — и ушёл.", "ВОДА", "ВОИН", "ЗМЕЯ", "МЕНЮ"):
            self.assertEqual(ru, tr.decode_text(ru.encode("cp1251")), ru)

        # 4. usable_dictionary curly-quote ASCII alias
        u4, _ = tr.usable_dictionary({
            'You came here with “good intentions”…': "你懷著「善意」而來……",
            'That “test”': "顯式曲引號",
            'That "test"': "顯式直引號",
            "測試……": "繁體測試……",
        })
        self.assertEqual("你懷著「善意」而來……", u4.get('You came here with "good intentions"...'))
        self.assertEqual("顯式直引號", u4.get('That "test"'))
        self.assertNotIn("測試......", u4)
        self.assertEqual("你懷著「善意」而來……", tr._translation_for(tr.decode_text(b'You came here with \x93good intentions\x94\x85'), u4, "plugin"))

        # 5. _verified_owner_pair pure-CHT + swap guard + resource filled accounting
        self.assertTrue(tr._verified_owner_pair("驅逐外來神祇", "驅逐魔神祇", {}, surface="translation_txt"))
        self.assertFalse(tr._verified_owner_pair("魔神與外來神祇", "外來神與魔神祇", {}, surface="translation_txt"))
        self.assertFalse(tr._verified_owner_pair("驅逐魔神祇", "驅逐外來神祇", {}, surface="translation_txt"))
        self.mod("OwnR24Base", {"Interface/Translations/OwnR24_english.txt": b"\xff\xfe" + "$k1\tBanish Daedra\r\n".encode("utf-16-le")})
        self.mod("OwnR24Cht", {"Interface/Translations/OwnR24_english.txt": b"\xff\xfe" + "$k1\t驅逐外來神祇筑波\r\n".encode("utf-16-le")})
        # 6. QuickLootIE_english.txt already-CHT base still injects $qlie_SortRule_Enchanted
        self.mod("QlCht24", {"Interface/Translations/QuickLootIE_english.txt": b"\xff\xfe" + "$qlie_Other\t離開\r\n".encode("utf-16-le")})
        # 9. GBK inline identity re-encode validates on both runs
        self.mod("GbkId24", {"GbkId24.esp": plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("G1")), sub("FULL", "筑波劍".encode("gbk"))]))])})
        self.profile(["OwnR24Cht", "OwnR24Base", "QlCht24", "GbkId24"], ["GbkId24.esp"])
        b24 = tr.build_cht_fill(self.ctx, {"Enchanted Items": "附魔物品"}, self.base / "r24_b1" / tr.FILL_NAME)
        self.assertEqual([], b24["skipped"]["gaps"])
        self.assertEqual("附魔物品", tr.parse_translation_txt(next(Path(r["path"]) for r in b24["resource_files"] if "QuickLootIE" in r["relative"]))["$qlie_sortrule_enchanted"])
        self.install(b24, ["OwnR24Cht", "OwnR24Base", "QlCht24", "GbkId24"], ["GbkId24.esp"])
        shutil.copy2(self.base / "r24_b1" / tr.SOURCE_RECEIPT_NAME, self.mo2 / "mods" / tr.FILL_MOD / tr.SOURCE_RECEIPT_NAME)
        self.assertTrue(tr._validated_pair("筑波劍", ("筑波劍", "筑波劍")))
        rep24 = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertEqual((True, 0, 0), (rep24["ok"], rep24["counts"]["english_left"], rep24["counts"]["simplified_left"]))

        # 3. Cross-fill receipt spoofing rejected in both _read_source_receipts and build_cht_fill
        self.mod("SpfBase24", {"SpfBase24.esp": plugin_bytes([
            group("WEAP", record("WEAP", 0x800, [sub("EDID", z("S1")), sub("FULL", z("Alpha Edge"))])
                        + record("WEAP", 0x801, [sub("EDID", z("S2")), sub("FULL", z("Beta Edge"))]))
        ])})
        self.mod("SpfC24", {"SpfC24.esp": plugin_bytes([
            group("WEAP", record("WEAP", 0x800, [sub("EDID", z("S1")), sub("FULL", z("Alpha Edge"))]))
        ], masters=["SpfBase24.esp"])})
        self.mod("SpfA24", {"SpfA24.esp": plugin_bytes([
            group("WEAP", record("WEAP", 0x801, [sub("EDID", z("S2")), sub("FULL", z("Delta Edge"))]))
        ], masters=["SpfBase24.esp", "SpfC24.esp"])})
        fa24 = self.mo2 / "mods" / tr.FILL_MOD / "ModOps - CHT Fill - SpfA24.esp"
        fc24 = self.mo2 / "mods" / tr.FILL_MOD / "ModOps - CHT Fill - SpfC24.esp"
        f_one = self.mo2 / "mods" / tr.FILL_MOD / tr.FILL_NAME
        shutil.rmtree(self.mo2 / "mods" / tr.FILL_MOD, ignore_errors=True)
        self.mod(tr.FILL_MOD, {
            fa24.name: plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("S1")), sub("FULL", z("筑波冒充"))]) + record("WEAP", 0x801, [sub("EDID", z("S2")), sub("FULL", z("德爾塔鋒刃"))]))], masters=["SpfBase24.esp", "SpfC24.esp", "SpfA24.esp"]),
            fc24.name: plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("S1")), sub("FULL", z("筑波冒充"))]))], masters=["SpfBase24.esp", "SpfC24.esp"]),
            f_one.name: plugin_bytes([group("WEAP", record("WEAP", 0x801, [sub("EDID", z("S2")), sub("FULL", z("德爾塔鋒刃"))]))], masters=["SpfBase24.esp", "SpfC24.esp", "SpfA24.esp"]),
        })
        (self.mo2 / "mods" / tr.FILL_MOD / tr.SOURCE_RECEIPT_NAME).write_text(json.dumps({
            "schema": tr.SOURCE_RECEIPT_SCHEMA,
            "fills": {
                fa24.name: {"sha256": modops.sha256(fa24), "entries": [["SpfC24.esp", "spfbase24.esp", 0x800, "FULL", 0, "Alpha Edge", "筑波冒充"]]},
                f_one.name: {"sha256": modops.sha256(f_one), "entries": [["SpfC24.esp", "spfbase24.esp", 0x800, "FULL", 0, "Alpha Edge", "筑波冒充"], ["SpfA24.esp", "spfbase24.esp", 0x801, "FULL", 0, "Beta Edge", "德爾塔鋒刃"]]},
            },
        }, ensure_ascii=False), encoding="utf-8")
        self.profile([tr.FILL_MOD, "SpfBase24", "SpfC24", "SpfA24"], ["SpfBase24.esp", "SpfC24.esp", "SpfA24.esp", fa24.name, fc24.name])
        hits_m, stats_m = tr._read_source_receipts(tr.scan_profile(self.ctx), by_fill=False)
        self.assertEqual(({}, 1), (hits_m, stats_m["rejected"]["receipt plugin does not match fill"]))
        self.profile([tr.FILL_MOD, "SpfBase24", "SpfC24", "SpfA24"], ["SpfBase24.esp", "SpfC24.esp", "SpfA24.esp", f_one.name])
        hits_s, stats_s = tr._read_source_receipts(tr.scan_profile(self.ctx), by_fill=False)
        self.assertEqual((1, 1), (len(hits_s), stats_s["rejected"]["receipt plugin does not match fill"]))
        self.assertNotIn(("spfc24.esp", "spfbase24.esp", 0x800, "FULL", 0), hits_s)
        b_spoof = tr.build_cht_fill(self.ctx, {}, self.base / "r24_spoof" / tr.FILL_NAME)
        self.assertEqual(1, b_spoof["skipped"]["receipt_reuse"]["rejected"]["receipt plugin does not match fill"])
        self.assertFalse(any(f["source"] == "SpfC24.esp" for f in b_spoof["files"]))

        # 8. modops.py parked cache: bad plugins, early link guard before load_json, case-insensitive receipt ignore
        self.mod("TinyTheme24", {"SKSE/Plugins/CommunityShaders/Themes/Dark.json": '{"DisplayName": "Dark Theme"}\n'})
        self.profile(["TinyTheme24"], [])
        (self.ctx.profile_dir / "loadorder.txt").write_text("", encoding="utf-8")
        (self.ctx.profile_dir / mt.LEARNED_FILE).write_text(json.dumps({"entries": {"Dark Theme": "深色主題"}}, ensure_ascii=False), encoding="utf-8")
        (cat24 := self.base / "cat24.json").write_text('{"entries": []}', encoding="utf-8")
        self.ctx.catalogue, self.ctx.backup = cat24, self.base / "bak24"
        out24 = self.mo2 / "mods" / tr.FILL_MOD
        shutil.rmtree(out24, ignore_errors=True)
        with mock.patch.object(modops, "_swap_fill_dir", side_effect=lambda o, p, _pv: (shutil.copytree(p, o, dirs_exist_ok=True), "inplace")[1]), mock.patch.object(mt, "sync_hand_dictionary"):
            modops.generate_cht_fill(self.ctx)
            def stage_park():
                shutil.rmtree(park24, ignore_errors=True)
                shutil.copytree(out24, park24 / "output")
                (park24 / "reports").mkdir()
                for rname in modops.CHT_FILL_REPORTS:
                    shutil.copy2(self.ctx.profile_dir / "modops-translate" / rname, park24 / "reports" / rname)
            park24 = self.ctx.backup / modops.CHT_FILL_PARK
            stage_park()
            shutil.rmtree(out24)
            real_lj = modops.load_json
            with mock.patch.object(modops, "_is_link", side_effect=lambda p: Path(p) == park24 / "output"), mock.patch.object(modops, "load_json", side_effect=lambda p: (_ for _ in ()).throw(AssertionError("must not read linked park")) if Path(p) == park24 / "output" / modops.CHT_FILL_RECEIPT else real_lj(p)):
                modops.generate_cht_fill(self.ctx)
            stage_park()
            pr_p = park24 / "output" / modops.CHT_FILL_RECEIPT
            pr_d = json.loads(pr_p.read_text(encoding="utf-8"))
            pr_d["plugins"] = ["Missing.esp"]
            pr_p.write_text(json.dumps(pr_d), encoding="utf-8")
            shutil.rmtree(out24, ignore_errors=True)
            self.assertFalse(modops.generate_cht_fill(self.ctx)["cached"])
            stage_park()
            pr_d["plugins"] = []
            pr_p.unlink()
            (park24 / "output" / modops.CHT_FILL_RECEIPT.upper()).write_text(json.dumps(pr_d), encoding="utf-8")
            shutil.rmtree(out24, ignore_errors=True)
            g_up = modops.generate_cht_fill(self.ctx)
            self.assertFalse(g_up["cached"])
            self.assertEqual([modops.CHT_FILL_RECEIPT], [p.name for p in out24.iterdir() if p.name.casefold() == modops.CHT_FILL_RECEIPT])

    def test_round25_r24_adversarial_regressions(self):
        # 3, 4, 5, 7: GBK 〖〗, mid-word _CP1252_PROSE CJK+lower, Russian ALL-CAPS with Ё, CP950 fullwidth ？？
        for g in ("〖高〗", "〖低〗", "〖剑〗", "〖风〗", "〖马厩〗", "〖边框〗", "〖龙裔〗", "裝mod裡", "說bug誰"):
            raw = g.encode("gbk")
            self.assertEqual((g, True), (tr.decode_text(raw), tr._is_corrupted_string(raw)), g)
        for s in ("壞bug囉", "儲save囉", "歡mod囉", "讚mod囉", "亞沃", "*嘟囔*", "佩佩", "我們要怎麼跟老大交代？？"):
            raw = s.encode("cp950")
            self.assertEqual((s, False), (tr.decode_text(raw), tr._is_corrupted_string(raw)), s)
        for ru in ("ВСЁ", "ЕЩЁ", "ЛЁД", "МЁД", "СЧЁТ", "ШЁЛК"):
            self.assertEqual(ru, tr.decode_text(ru.encode("cp1251")), ru)
        for bad_q in ("鐵劍??".encode("cp950"), "？？？".encode("cp950")):
            self.assertTrue(tr._is_corrupted_string(bad_q), bad_q)

        # 8: usable_dictionary placeholder parity on synthesized ASCII-punct aliases
        u25, _ = tr.usable_dictionary({'<font face=“$HandwrittenFont”>Hello</font>': '<font face=“$HandwrittenFont”>你好</font>'})
        self.assertNotIn('<font face="$HandwrittenFont">Hello</font>', u25)

        # 1a: Single-fill with remapped winning WRLD parent depending on source plugin (Child + WinParent)
        def mk_child(wrld_txt, cell_txt, extra_recs=""):
            subs = group("WEAP", record("WEAP", 0x802, [sub("EDID", z("W2")), sub("FULL", z("鐵劍"))])
                         + (record("WEAP", 0x803, [sub("EDID", z("W3")), sub("FULL", z("鋼劍"))]) if extra_recs else b""))
            return plugin_bytes([group("WRLD", record("WRLD", 0x800, [sub("EDID", z("W0")), sub("FULL", z(wrld_txt))])
                                       + group(U32(0x800), record("CELL", 0x801, [sub("EDID", z("C1")), sub("FULL", z(cell_txt)), sub("DATA", b"\x01\0")]), 1)), subs])
        self.mod("ChildEn25", {"Child25.esp": mk_child("Myriad Island", "Tsukuba Camp")})
        self.mod("ChildCht25", {"Child25.esp": mk_child("萬象島", "筑波營地", extra_recs="1")})
        self.mod("WinPar25", {"WinPar25.esp": plugin_bytes([group("WRLD", record("WRLD", 0x800, [sub("EDID", z("W0")), sub("FULL", z("萬象群島"))]))], masters=["Child25.esp"])})
        self.profile(["ChildEn25", "ChildCht25", "WinPar25"], ["Child25.esp", "WinPar25.esp"])
        b_ch = tr.build_cht_fill(self.ctx, {}, self.base / "r25_ch" / tr.FILL_NAME)
        self.assertEqual([tr.FILL_NAME], [Path(f["path"]).name for f in b_ch["files"]])
        self.install(b_ch, ["ChildEn25", "WinPar25"], ["Child25.esp", "WinPar25.esp"])
        shutil.copy2(self.base / "r25_ch" / tr.SOURCE_RECEIPT_NAME, self.mo2 / "mods" / tr.FILL_MOD / tr.SOURCE_RECEIPT_NAME)
        self.assertIn(("child25.esp", "child25.esp", 0x801, "FULL", 0), tr._read_source_receipts(tr.scan_profile(self.ctx), by_fill=False)[0])
        self.assertTrue(fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)["ok"])
        self.profile(["ChildEn25", "WinPar25"], ["Child25.esp", "WinPar25.esp"])
        b_ch2 = tr.build_cht_fill(self.ctx, {}, self.base / "r25_ch2" / tr.FILL_NAME)
        self.assertEqual([], b_ch2["files"])
        # Reverse spoof claiming WinPar25 inside Child25's single fill is rejected
        rp25 = self.mo2 / "mods" / tr.FILL_MOD / tr.SOURCE_RECEIPT_NAME
        rd25 = json.loads(rp25.read_text(encoding="utf-8"))
        rd25["fills"][tr.FILL_NAME]["entries"] = [["WinPar25.esp", "child25.esp", 0x801, "FULL", 0, "Tsukuba Camp", "筑波營地"]]
        rp25.write_text(json.dumps(rd25, ensure_ascii=False), encoding="utf-8")
        self.profile([tr.FILL_MOD, "ChildEn25", "WinPar25"], ["Child25.esp", "WinPar25.esp", tr.FILL_NAME])
        self.assertEqual(({}, 1), (tr._read_source_receipts(tr.scan_profile(self.ctx), by_fill=False)[0],
                                  tr._read_source_receipts(tr.scan_profile(self.ctx), by_fill=False)[1]["rejected"]["receipt plugin does not match fill"]))

        # 1b: Single-fill with remapped winning DIAL parent (Base + SourceMod + ParentWinner)
        self.mod("BaseD25", {"BaseD25.esm": plugin_bytes([
            group("DIAL", record("DIAL", 0x800, [sub("EDID", z("D1")), sub("FULL", z("Topic"))])
                  + group(U32(0x800), record("INFO", 0x801, [sub("EDID", z("I1")), sub("NAM1", z("Old"))]), 7))
        ])})
        def mk_dial_src(txt, extra=False):
            return plugin_bytes([
                group("DIAL", record("DIAL", 0x00000800, [sub("EDID", z("D1")), sub("FULL", z("話題"))])
                      + group(U32(0x00000800), record("INFO", 0x00000801, [sub("EDID", z("I1")), sub("NAM1", z(txt))]), 7)),
                group("WEAP", record("WEAP", 0x802, [sub("EDID", z("D2")), sub("FULL", z("鐵劍" if extra else "鋼劍"))])
                      + (record("WEAP", 0x803, [sub("EDID", z("D3")), sub("FULL", z("銀劍"))]) if extra else b"")),
            ], masters=["BaseD25.esm"])
        self.mod("SrcD25", {"SrcD25.esp": mk_dial_src("Alpha Info")})
        self.mod("PosD25", {"SrcD25.esp": mk_dial_src("阿爾法筑波情報", extra=True)})
        self.mod("ParD25", {"ParD25.esp": plugin_bytes([group("DIAL", record("DIAL", 0x00000800, [sub("EDID", z("D1")), sub("FULL", z("話題"))]))], masters=["BaseD25.esm", "SrcD25.esp"])})
        self.profile(["SrcD25", "PosD25", "ParD25", "BaseD25"], ["BaseD25.esm", "SrcD25.esp", "ParD25.esp"])
        shutil.rmtree(self.mo2 / "mods" / tr.FILL_MOD, ignore_errors=True)
        b_dl = tr.build_cht_fill(self.ctx, {"Topic": "話題", "Old": "舊"}, self.base / "r25_dl" / tr.FILL_NAME)
        self.assertEqual([tr.FILL_NAME], [Path(f["path"]).name for f in b_dl["files"]])
        self.install(b_dl, ["BaseD25", "SrcD25", "ParD25"], ["BaseD25.esm", "SrcD25.esp", "ParD25.esp"])
        shutil.copy2(self.base / "r25_dl" / tr.SOURCE_RECEIPT_NAME, self.mo2 / "mods" / tr.FILL_MOD / tr.SOURCE_RECEIPT_NAME)
        self.assertIn(("srcd25.esp", "based25.esm", 0x801, "NAM1", 0), tr._read_source_receipts(tr.scan_profile(self.ctx), by_fill=False)[0])
        self.assertTrue(fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)["ok"])

        # 2: GBK CHS-identity re-encoding on localized .strings, localized inline sibling, and remapped winning parent
        self.mod("LocGbk25", {
            "LocGbk25.esp": plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("LG1")), sub("FULL", U32(1))]))], localized=True),
            "Strings/LocGbk25_english.strings": ts.strings_file([(1, "X" * 6)]).replace(b"X" * 6, "筑波劍".encode("gbk")),
            "PeerGbk25.esp": plugin_bytes([group("APPA", record("APPA", 0x800, [sub("EDID", z("PG1")), sub("FULL", z("Alembic")), sub("DESC", U32(1))]))], localized=True),
            "Strings/PeerGbk25_english.dlstrings": ts.strings_file([(1, "X" * 8)], "dlstrings").replace(b"X" * 8, "筑波工具".encode("gbk")),
            "BaseP25.esm": plugin_bytes([group("DIAL", record("DIAL", 0x800, [sub("EDID", z("BP")), sub("FULL", z("Topic"))])
                                               + group(U32(0x800), record("INFO", 0x801, [sub("EDID", z("BI")), sub("NAM1", z("Hello"))]), 7))]),
            "DynPar25.esp": plugin_bytes([group("DIAL", record("DIAL", 0x00000800, [sub("EDID", z("BP")), sub("FULL", "筑波劍".encode("gbk"))]))], masters=["BaseP25.esm"]),
        })
        self.profile(["LocGbk25"], ["BaseP25.esm", "DynPar25.esp", "LocGbk25.esp", "PeerGbk25.esp"])
        (self.ctx.profile_dir / mt.LEARNED_FILE).write_text(json.dumps({"entries": {"Alembic": "蒸餾器", "Hello": "哈囉"}}, ensure_ascii=False), encoding="utf-8")
        sum25 = tr.cht_pipeline(self.ctx, self.base / "r25_gbk", self.ctx.profile_dir / mt.LEARNED_FILE)
        self.assertEqual((0, 0), (sum25["coverage"]["after"]["CHS"], sum25["coverage"]["after"]["untranslated"]))
        self.assertTrue(fs.verify_final_winners(self.ctx, scan=sum25["scan_after"], allowlist_path=self.base / "none.json", glyphs=None)["ok"])
        shutil.rmtree(self.mo2 / "mods" / tr.FILL_MOD, ignore_errors=True)
        for row in sum25["fill"]["files"]:
            self.mod(tr.FILL_MOD, {Path(row["path"]).name: Path(row["path"]).read_bytes()})
        for row in sum25["fill"]["resource_files"]:
            self.mod(tr.FILL_MOD, {row["relative"]: Path(row["path"]).read_bytes()})
        self.profile([tr.FILL_MOD, "LocGbk25"], ["BaseP25.esm", "DynPar25.esp", "LocGbk25.esp", "PeerGbk25.esp", *(Path(r["path"]).name for r in sum25["fill"]["files"])])
        self.assertTrue(fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)["ok"])

        # 6: modops.py intact() & parked cache reject non-.esp / subdirectory / duplicate plugins
        self.mod("TinyTheme25", {"SKSE/Plugins/CommunityShaders/Themes/Dark.json": '{"DisplayName": "Dark Theme"}\n'})
        self.profile(["TinyTheme25"], [])
        (self.ctx.profile_dir / "loadorder.txt").write_text("", encoding="utf-8")
        (self.ctx.profile_dir / mt.LEARNED_FILE).write_text(json.dumps({"entries": {"Dark Theme": "深色主題"}}, ensure_ascii=False), encoding="utf-8")
        (cat25 := self.base / "cat25.json").write_text('{"entries": []}', encoding="utf-8")
        self.ctx.catalogue, self.ctx.backup = cat25, self.base / "bak25"
        out25 = self.mo2 / "mods" / tr.FILL_MOD
        shutil.rmtree(out25, ignore_errors=True)
        with mock.patch.object(modops, "_swap_fill_dir", side_effect=lambda o, p, _pv: (shutil.copytree(p, o, dirs_exist_ok=True), "inplace")[1]), mock.patch.object(mt, "sync_hand_dictionary"):
            modops.generate_cht_fill(self.ctx)
            rp_live = out25 / modops.CHT_FILL_RECEIPT
            rec25 = json.loads(rp_live.read_text(encoding="utf-8"))
            rec25["plugins"] = ["SKSE/Plugins/CommunityShaders/Themes/Dark.json"]
            rp_live.write_text(json.dumps(rec25), encoding="utf-8")
            self.assertFalse(modops.generate_cht_fill(self.ctx)["cached"])
            park25 = self.ctx.backup / modops.CHT_FILL_PARK
            shutil.copytree(out25, park25 / "output")
            (park25 / "reports").mkdir()
            for rname in modops.CHT_FILL_REPORTS:
                shutil.copy2(self.ctx.profile_dir / "modops-translate" / rname, park25 / "reports" / rname)
            shutil.rmtree(out25)
            pr25_p = park25 / "output" / modops.CHT_FILL_RECEIPT
            pr25_p.write_text(json.dumps(rec25), encoding="utf-8")
            self.assertFalse(modops.generate_cht_fill(self.ctx)["cached"])

    def test_round26_r25_adversarial_regressions(self):
        # 4, 5: CP950 0xA8+C0..DF, Cyrillic ALL-CAPS punctuation, and _CP1252_PROSE boundaries
        for s in ("佳績", "例證", "享騎", "佩館", "依斷NPC私點", "實例", "絕佳", "壞bug保", "壞bug富", "壞bug聚", "壞bug鎧"):
            self.assertEqual(s, tr.decode_text(s.encode("cp950")), s)
        for ru in ("«ИГРА»", "«СЧЁТ»", "ВОДА — СИЛА", "ВНИМАНИЕ…", "ВСЁ", "ШЁЛК", "ВОДА"):
            self.assertEqual(ru, tr.decode_text(ru.encode("cp1251")), ru)
        for raw, exp in (
            (b"\xc9LAN", "ÉLAN"), (b"\xc9LITE", "ÉLITE"), (b"\xc9CLAIR", "ÉCLAIR"),
            (b"Dovahkiin\x92s \xc9P\xc9E", "Dovahkiin's ÉPÉE"), (b"caf\xe9", "café"), (b"\xfcber", "über"),
            (b"r\xe9sum\xe9", "résumé"), (b"\xc0 la carte", "À la carte"), (b"I\xb4m ready", "I'm ready"),
            (b"don\xb4t", "don't"), (b"[\xabhello\xbb]", "[«hello»]"), (b"100\xb0C", "100°C"),
        ):
            self.assertEqual(exp, tr.decode_text(raw), raw)
        t0 = time.monotonic()
        self.assertIsNotNone(tr._CP1252_PROSE.fullmatch(b"Sword " * 170000 + b"\xc9P\xc9E"))
        self.assertLess(time.monotonic() - t0, 5.0)

        # 1a: Single-fill owner binding survives Run-2 overrides by late mod / Conflict Patch & missing original_winners
        def mk_ch26(wrld_txt, cell_txt, extra=False):
            subs = group("WEAP", record("WEAP", 0x802, [sub("EDID", z("W2")), sub("FULL", z("鐵劍"))])
                         + (record("WEAP", 0x803, [sub("EDID", z("W3")), sub("FULL", z("鋼劍"))]) if extra else b""))
            return plugin_bytes([group("WRLD", record("WRLD", 0x800, [sub("EDID", z("W0")), sub("FULL", z(wrld_txt))])
                                       + group(U32(0x800), record("CELL", 0x801, [sub("EDID", z("C1")), sub("FULL", z(cell_txt)), sub("DATA", b"\x01\0")]), 1)), subs])
        self.mod("ChildEn26", {"Child26.esp": mk_ch26("Myriad", "Camp")})
        self.mod("ChildCht26", {"Child26.esp": mk_ch26("萬象", "營地", extra=True)})
        self.mod("WinPar26", {"WinPar26.esp": plugin_bytes([group("WRLD", record("WRLD", 0x800, [sub("EDID", z("W0")), sub("FULL", z("勝出界"))]))], masters=["Child26.esp"])})
        self.mod("LatePar26", {"LatePar26.esp": plugin_bytes([
            group("WRLD", record("WRLD", 0x800, [sub("EDID", z("W0")), sub("FULL", z("後期界"))])),
            group("WEAP", record("WEAP", 0x802, [sub("EDID", z("W2")), sub("FULL", z("後期鐵劍"))])),
        ], masters=["Child26.esp"])})
        self.mod("SrcD26", {"SrcD26.esp": plugin_bytes([group("WEAP", record("WEAP", 0x805, [sub("EDID", z("D5")), sub("FULL", z("Iron"))]))], masters=["Child26.esp"])})
        self.mod(tr.CONFLICT_PATCH_MOD, {f"{tr.CONFLICT_PATCH_MOD}.esp": plugin_bytes([
            group("WRLD", record("WRLD", 0x800, [sub("EDID", z("W0")), sub("FULL", z("衝突界"))])),
            group("WEAP", record("WEAP", 0x805, [sub("EDID", z("D5")), sub("FULL", z("鋼"))])),
        ], masters=["Child26.esp", "SrcD26.esp"])})
        shutil.rmtree(self.mo2 / "mods" / tr.FILL_MOD, ignore_errors=True)
        self.profile(["ChildEn26", "ChildCht26", "WinPar26"], ["Child26.esp", "WinPar26.esp"])
        b_ch = tr.build_cht_fill(self.ctx, {}, self.base / "r26_ch" / tr.FILL_NAME)
        self.install(b_ch, ["ChildEn26", "WinPar26"], ["Child26.esp", "WinPar26.esp"])
        shutil.copy2(self.base / "r26_ch" / tr.SOURCE_RECEIPT_NAME, self.mo2 / "mods" / tr.FILL_MOD / tr.SOURCE_RECEIPT_NAME)
        f_child = self.mo2 / "mods" / tr.FILL_MOD / tr.FILL_NAME
        f_srcd = self.mo2 / "mods" / tr.FILL_MOD / "ModOps - CHT Fill - SrcD26.esp"
        self.mod(tr.FILL_MOD, {f_srcd.name: plugin_bytes([group("WEAP", record("WEAP", 0x805, [sub("EDID", z("D5")), sub("FULL", z("鋼鐵"))]))], masters=["Child26.esp", "SrcD26.esp"])})
        rp26 = self.mo2 / "mods" / tr.FILL_MOD / tr.SOURCE_RECEIPT_NAME
        rd26 = json.loads(rp26.read_text(encoding="utf-8"))
        rd26["fills"][tr.FILL_NAME]["entries"].append(["WinPar26.esp", "child26.esp", 0x801, "FULL", 0, "Camp", "營地"])
        rd26["fills"][f_srcd.name] = {"sha256": modops.sha256(f_srcd), "entries": [["SrcD26.esp", "child26.esp", 0x805, "FULL", 0, "Iron", "鋼鐵"]]}
        rp26.write_text(json.dumps(rd26, ensure_ascii=False), encoding="utf-8")
        self.profile([tr.FILL_MOD, "ChildEn26", "WinPar26", "LatePar26", "SrcD26", tr.CONFLICT_PATCH_MOD],
                     ["Child26.esp", "WinPar26.esp", "SrcD26.esp", "LatePar26.esp", f"{tr.CONFLICT_PATCH_MOD}.esp", f_srcd.name, f_child.name])
        sc_late = tr.scan_profile(self.ctx)
        for s_arg in (sc_late, SimpleNamespace(parsed=sc_late.parsed)):
            hits_l, st_l = tr._read_source_receipts(s_arg, by_fill=False)
            self.assertIn(("child26.esp", "child26.esp", 0x801, "FULL", 0), hits_l)
            self.assertIn(("srcd26.esp", "child26.esp", 0x805, "FULL", 0), hits_l)
            self.assertEqual(1, st_l["rejected"]["receipt plugin does not match fill"])

        # 1b: Forged cross-plugin merged single-fill rejected (both disjoint & overlapping) & unverified fill fails finalscan
        self.mod("DisjA26", {"DisjA26.esp": plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("DA")), sub("FULL", z("Iron Alpha"))]))])})
        self.mod("DisjB26", {"DisjB26.esp": plugin_bytes([group("WEAP", record("WEAP", 0x801, [sub("EDID", z("DB")), sub("FULL", z("Steel Beta"))]))], masters=["DisjA26.esp"])})
        shutil.rmtree(self.mo2 / "mods" / tr.FILL_MOD, ignore_errors=True)
        self.mod(tr.FILL_MOD, {tr.FILL_NAME: plugin_bytes([
            group("WEAP", record("WEAP", 0x800, [sub("EDID", z("DA")), sub("FULL", z("鐵阿爾法"))])),
            group("WEAP", record("WEAP", 0x801, [sub("EDID", z("DB")), sub("FULL", z("鋼貝塔"))])),
        ], masters=["DisjA26.esp", "DisjB26.esp"])})
        f_disj = self.mo2 / "mods" / tr.FILL_MOD / tr.FILL_NAME
        (self.mo2 / "mods" / tr.FILL_MOD / tr.SOURCE_RECEIPT_NAME).write_text(json.dumps({
            "schema": tr.SOURCE_RECEIPT_SCHEMA,
            "fills": {tr.FILL_NAME: {"sha256": modops.sha256(f_disj), "entries": [
                ["DisjA26.esp", "disja26.esp", 0x800, "FULL", 0, "Iron Alpha", "鐵阿爾法"],
                ["DisjB26.esp", "disjb26.esp", 0x801, "FULL", 0, "Steel Beta", "鋼貝塔"],
            ]}},
        }, ensure_ascii=False), encoding="utf-8")
        self.profile([tr.FILL_MOD, "DisjA26", "DisjB26"], ["DisjA26.esp", "DisjB26.esp", tr.FILL_NAME])
        sc_dj = tr.scan_profile(self.ctx)
        self.assertEqual({}, sc_dj.fill_source_positions)
        self.assertEqual(({}, 2), (tr._read_source_receipts(sc_dj, by_fill=False)[0], tr._read_source_receipts(sc_dj, by_fill=False)[1]["rejected"]["receipt plugin does not match fill"]))
        self.mod("BaseM26", {"BaseM26.esp": plugin_bytes([
            group("WEAP", record("WEAP", 0x800, [sub("EDID", z("M0")), sub("FULL", z("Base Alpha"))])
                        + record("WEAP", 0x801, [sub("EDID", z("M1")), sub("FULL", z("Base Beta"))]))
        ])})
        self.mod("SubM26", {"SubM26.esp": plugin_bytes([group("WEAP", record("WEAP", 0x801, [sub("EDID", z("M1")), sub("FULL", z("Silver Edge"))]))], masters=["BaseM26.esp"])})
        shutil.rmtree(self.mo2 / "mods" / tr.FILL_MOD, ignore_errors=True)
        for forged_m1, label in (("鍛造冒充", "fake_cht"), ("Forged English", "fake_en")):
            self.mod(tr.FILL_MOD, {tr.FILL_NAME: plugin_bytes([
                group("WEAP", record("WEAP", 0x800, [sub("EDID", z("M0")), sub("FULL", z("基礎阿爾法"))])
                            + record("WEAP", 0x801, [sub("EDID", z("M1")), sub("FULL", z(forged_m1))]))
            ], masters=["BaseM26.esp", "SubM26.esp"])})
            f_m26 = self.mo2 / "mods" / tr.FILL_MOD / tr.FILL_NAME
            (self.mo2 / "mods" / tr.FILL_MOD / tr.SOURCE_RECEIPT_NAME).write_text(json.dumps({
                "schema": tr.SOURCE_RECEIPT_SCHEMA,
                "fills": {tr.FILL_NAME: {"sha256": modops.sha256(f_m26), "entries": [
                    ["BaseM26.esp", "basem26.esp", 0x800, "FULL", 0, "Base Alpha", "基礎阿爾法"],
                    ["SubM26.esp", "basem26.esp", 0x801, "FULL", 0, "Silver Edge", forged_m1],
                ]}},
            }, ensure_ascii=False), encoding="utf-8")
            self.profile([tr.FILL_MOD, "BaseM26", "SubM26"], ["BaseM26.esp", "SubM26.esp", tr.FILL_NAME])
            sc_f = tr.scan_profile(self.ctx)
            self.assertNotIn(("basem26.esp", 0x801), sc_f.fill_source_positions, label)
            hits_ov, st_ov = tr._read_source_receipts(sc_f, by_fill=False)
            self.assertEqual((1, 1), (len(hits_ov), st_ov["rejected"]["receipt plugin does not match fill"]), label)
            self.assertNotIn(("subm26.esp", "basem26.esp", 0x801, "FULL", 0), hits_ov, label)
            fin_f = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
            self.assertFalse(fin_f["ok"], label)
            self.assertGreaterEqual(fin_f["counts"]["english_left"], 1, label)

        # 2: Legacy CP950/GBK ?? corruption not laundered into UTF-8, while explicit dictionary entry still passes
        self.mod("CorruptQ26", {
            "CorruptQ26.esp": plugin_bytes([
                group("WEAP", record("WEAP", 0x800, [sub("EDID", z("Q0")), sub("FULL", "鐵劍??".encode("cp950"))])
                            + record("WEAP", 0x801, [sub("EDID", z("Q1")), sub("FULL", "筑波劍??".encode("cp950"))])
                            + record("WEAP", 0x802, [sub("EDID", z("Q2")), sub("FULL", "铁剑??".encode("gbk"))])),
                group("WRLD", record("WRLD", 0x804, [sub("EDID", z("W4")), sub("FULL", "秘境??".encode("cp950"))])
                            + group(U32(0x804), record("CELL", 0x805, [sub("EDID", z("C5")), sub("FULL", z("Hello")), sub("DATA", b"\x01\0")]), 1)),
            ]),
            "ParQ26.esp": plugin_bytes([group("WRLD", record("WRLD", 0x00000804, [sub("EDID", z("W4")), sub("FULL", "铁境??".encode("gbk"))]))], masters=["CorruptQ26.esp"]),
            "LocQ26.esp": plugin_bytes([group("APPA", record("APPA", 0x800, [sub("EDID", z("LQ")), sub("FULL", z("Alembic")), sub("DESC", U32(1))]))], localized=True),
            "Strings/LocQ26_english.dlstrings": ts.strings_file([(1, "X" * 6)], "dlstrings").replace(b"X" * 6, "鐵劍??".encode("cp950")),
        })
        self.assertIsNone(tr._repair_string(1, "鐵劍??".encode("cp950"), {}, {}, {}))
        self.assertIsNone(tr._repair_string(2, "铁剑??".encode("gbk"), {}, {}, {}))
        self.assertEqual({}, tr.fill_strings(ts.strings_file([(1, "X" * 6)]).replace(b"X" * 6, "铁剑??".encode("gbk")), "strings", {}, allow_empty=True)[1])
        shutil.rmtree(self.mo2 / "mods" / tr.FILL_MOD, ignore_errors=True)
        self.profile(["CorruptQ26"], ["CorruptQ26.esp", "ParQ26.esp", "LocQ26.esp"])
        d26 = {"Hello": "哈囉", "Alembic": "蒸餾器", "筑波劍??": "筑波劍"}
        b_q26 = tr.build_cht_fill(self.ctx, d26, self.base / "r26_q" / tr.FILL_NAME)
        parsed_q = [tr.read_plugin_text(Path(f["path"])) for f in b_q26["files"]]
        filled_q = {k for p in parsed_q for k in p["records"]}
        raw_by_id = {(t[0], t[1], t[3]): t[5] for p in parsed_q for t in p["texts"]}
        self.assertIn(("corruptq26.esp", 0x801), filled_q)
        self.assertEqual("筑波劍".encode("utf-8"), raw_by_id[("corruptq26.esp", 0x801, "FULL")])
        self.assertNotIn(("corruptq26.esp", 0x800), filled_q)
        self.assertNotIn(("corruptq26.esp", 0x802), filled_q)
        self.assertIsNone(tr._decode_utf8(raw_by_id[("corruptq26.esp", 0x804, "FULL")]))
        self.assertNotIn(("locq26.esp", 0x800), filled_q)
        self.install(b_q26, ["CorruptQ26"], ["CorruptQ26.esp", "ParQ26.esp", "LocQ26.esp"])
        fin_q = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertFalse(fin_q["ok"])
        self.assertGreaterEqual(fin_q["counts"]["mojibake_left"], 1)

        # 3: modops.py intact() & parked reject rogue .esp/.esm AND truncated plugins: []
        self.mod("TinyEsp26", {"TinyEsp26.esp": plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("E0")), sub("FULL", z("Iron Sword"))]))])})
        self.profile(["TinyEsp26"], ["TinyEsp26.esp"])
        (self.ctx.profile_dir / "loadorder.txt").write_text("TinyEsp26.esp\n", encoding="utf-8")
        (self.ctx.profile_dir / mt.LEARNED_FILE).write_text(json.dumps({"entries": {"Iron Sword": "鐵劍"}}, ensure_ascii=False), encoding="utf-8")
        (cat26 := self.base / "cat26.json").write_text('{"entries": []}', encoding="utf-8")
        self.ctx.catalogue, self.ctx.backup = cat26, self.base / "bak26"
        out26, park26 = self.mo2 / "mods" / tr.FILL_MOD, self.ctx.backup / modops.CHT_FILL_PARK
        shutil.rmtree(out26, ignore_errors=True)
        shutil.rmtree(park26, ignore_errors=True)
        with mock.patch.object(modops, "_swap_fill_dir", side_effect=lambda o, p, _pv: (shutil.rmtree(o, ignore_errors=True), shutil.copytree(p, o))[1]), mock.patch.object(mt, "sync_hand_dictionary"), mock.patch.object(tr, "cht_pipeline", wraps=tr.cht_pipeline) as pipe_spy:
            modops.generate_cht_fill(self.ctx)
            self.assertEqual([tr.FILL_NAME], json.loads((out26 / modops.CHT_FILL_RECEIPT).read_text(encoding="utf-8"))["plugins"])
            shutil.copytree(out26, park26 / "output")
            (park26 / "reports").mkdir()
            for rname in modops.CHT_FILL_REPORTS:
                shutil.copy2(self.ctx.profile_dir / "modops-translate" / rname, park26 / "reports" / rname)
            shutil.rmtree(out26)
            self.profile(["TinyEsp26"], ["TinyEsp26.esp"])
            (self.ctx.profile_dir / "loadorder.txt").write_text("TinyEsp26.esp\n", encoding="utf-8")
            modops.generate_cht_fill(self.ctx)
            self.assertEqual(1, pipe_spy.call_count)  # positive control: clean park reused without rebuild
            def check_bad_cache(bad_plugins, add_file=None):
                def poison(root):
                    rec = json.loads((root / modops.CHT_FILL_RECEIPT).read_text(encoding="utf-8"))
                    if add_file:
                        (root / add_file).write_bytes(b"rogue")
                        rec["outputs"][add_file] = modops.sha256(root / add_file)
                    rec["plugins"] = list(bad_plugins)
                    (root / modops.CHT_FILL_RECEIPT).write_text(json.dumps(rec), encoding="utf-8")
                poison(out26)
                shutil.rmtree(park26, ignore_errors=True)
                n0 = pipe_spy.call_count
                self.assertFalse(modops.generate_cht_fill(self.ctx)["cached"], ("live", bad_plugins, add_file))
                self.assertEqual(n0 + 1, pipe_spy.call_count, ("live_rebuild", bad_plugins, add_file))
                shutil.copytree(out26, park26 / "output")
                (park26 / "reports").mkdir()
                for rname in modops.CHT_FILL_REPORTS:
                    shutil.copy2(self.ctx.profile_dir / "modops-translate" / rname, park26 / "reports" / rname)
                poison(park26 / "output")
                shutil.rmtree(out26)
                self.profile(["TinyEsp26"], ["TinyEsp26.esp"])
                (self.ctx.profile_dir / "loadorder.txt").write_text("TinyEsp26.esp\n", encoding="utf-8")
                self.assertFalse(modops.generate_cht_fill(self.ctx)["cached"], ("park", bad_plugins, add_file))
                self.assertEqual(n0 + 2, pipe_spy.call_count, ("park_rebuild", bad_plugins, add_file))
            check_bad_cache([])
            check_bad_cache([tr.FILL_NAME, "Rogue.esp"], "Rogue.esp")
            check_bad_cache([], "Rogue.esm")

    def test_round27_r26_adversarial_regressions(self):
        from test_finalscan_v140 import define_font, swf, ttf
        # 5: CP1252 EU/consecutives/guillemets/oeuvres, Cyrillic ALL-CAPS Yo, CP950 short/mixed/2-char, ReDoS
        for raw, exp in (
            ("The ÆGIR Shield".encode("cp1252"), "The ÆGIR Shield"), ("The JÄGER Bow".encode("cp1252"), "The JÄGER Bow"),
            ("The CHÂTEAU".encode("cp1252"), "The CHÂTEAU"), ("The Åse Ring".encode("cp1252"), "The Åse Ring"),
            ("The ÂME".encode("cp1252"), "The ÂME"), ("The ÂGE".encode("cp1252"), "The ÂGE"),
            ("Il a créé un sort".encode("cp1252"), "Il a créé un sort"), ("CRÉÉ".encode("cp1252"), "CRÉÉ"), ("CRÉÉE".encode("cp1252"), "CRÉÉE"),
            ("hors d’œuvre".encode("cp1252"), "hors d'œuvre"), ("Cœur".encode("cp1252"), "Cœur"),
            ("œuvre".encode("cp1252"), "œuvre"), ("Œuvre".encode("cp1252"), "Œuvre"), (b"[\xabhello\xbb]", "[«hello»]"),
        ):
            self.assertEqual(exp, tr.decode_text(raw), raw)
        for ru in ("АЛЁН", "ДАЁТ", "ДАЁМ", "БЬЁТ", "ВЬЁТ", "ВЛЁТ", "ВСЕГДА ДАЁТ", "ВЕЁТ", "ВОЁТ"):
            self.assertEqual(ru, tr.decode_text(ru.encode("cp1251")), ru)
        for s in ("的mod", "此mod", "已ok", "壞bug*", "壞bug", "用mod", "壞bug惡", "壞bug悶", "壞bug憋", "壞bug悲",
                  "歡mod惡", "讚mod憋", "試劑", "乾渴", "都懂", "佳績", "例證", "享騎", "佩館", "依斷NPC私點"):
            self.assertEqual(s, tr.decode_text(s.encode("cp950")), s)
        t0 = time.monotonic()
        for blob in (b"A\xc9" * 250000, b"a\xe9" * 250000):
            self.assertIsNotNone(tr._CP1252_PROSE.fullmatch(blob))
        for blob in (b"A" + b"\xc9" * 500000, b"a" + b"\xe9" * 500000, b"\xd6\xd0" * 500000):
            self.assertIsInstance(tr.decode_text(blob), str)
        self.assertLess(time.monotonic() - t0, 5.0)

        # 1a: Unverified fill fail-closed on sc.heal_gaps (Neon P1-1), standalone CELL merge, stripped/mismatched rtypes
        self.mod("ModA27", {"ModA27.esp": plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("A0")), sub("FULL", b"Dovahkiin\x92s Sword")])
                                                                       + record("WEAP", 0x801, [sub("EDID", z("A1")), sub("FULL", "铁剑".encode("gbk"))])
                                                                       + record("WEAP", 0x802, [sub("EDID", z("A2")), sub("FULL", "テストÃ©".encode("utf-8"))])
                                                                       + record("WEAP", 0x803, [sub("EDID", z("A3")), sub("FULL", "鐵劍??".encode("cp950"))]))])})
        self.mod("ModB27", {"ModB27.esp": plugin_bytes([group("WEAP", record("WEAP", 0x804, [sub("EDID", z("B4")), sub("FULL", z("鐵盾"))]))])})
        self.mod(tr.FILL_MOD, {tr.FILL_NAME: plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("A0")), sub("FULL", z("假譯零"))])
                                                                  + record("WEAP", 0x801, [sub("EDID", z("A1")), sub("FULL", z("假譯一"))])
                                                                  + record("WEAP", 0x802, [sub("EDID", z("A2")), sub("FULL", z("假譯二"))])
                                                                  + record("WEAP", 0x803, [sub("EDID", z("A3")), sub("FULL", z("假譯三"))])
                                                                  + record("WEAP", 0x01000804, [sub("EDID", z("B4")), sub("FULL", z("假譯四"))]))], masters=["ModA27.esp", "ModB27.esp"])})
        self.profile([tr.FILL_MOD, "ModA27", "ModB27"], ["ModA27.esp", "ModB27.esp", tr.FILL_NAME])
        fin_h = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertFalse(fin_h["ok"])
        self.assertGreaterEqual(fin_h["counts"]["english_left"], 2)
        self.assertGreaterEqual(fin_h["counts"]["japanese_left"], 1)
        self.assertGreaterEqual(fin_h["counts"]["mojibake_left"], 1)
        self.assertTrue(any("UNVERIFIED_FILL_OVERRIDE" in p for p in fin_h["gate_problems"]))

        self.mod("BaseM27", {"BaseM27.esp": plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("M0")), sub("FULL", z("Base Edge"))])),
                                                           group("WRLD", record("WRLD", 0x802, [sub("EDID", z("W2")), sub("FULL", z("Base Wild"))])
                                                                       + group(U32(0x802), record("CELL", 0x801, [sub("EDID", z("C1")), sub("FULL", z("Orig Cell")), sub("DATA", b"\x01\0")]), 1))])})
        self.mod("SubM27", {"SubM27.esp": plugin_bytes([group("WRLD", record("WRLD", 0x00000802, [sub("EDID", z("W2")), sub("FULL", z("Base Wild"))])
                                                                     + group(U32(0x00000802), record("CELL", 0x00000801, [sub("EDID", z("C1")), sub("FULL", z("Silver Cell")), sub("DATA", b"\x01\0")]), 1))], masters=["BaseM27.esp"])})
        shutil.rmtree(self.mo2 / "mods" / tr.FILL_MOD, ignore_errors=True)
        self.mod(tr.FILL_MOD, {tr.FILL_NAME: plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("M0")), sub("FULL", z("基礎鋒刃"))])),
                                                            group("WRLD", record("WRLD", 0x00000802, [sub("EDID", z("W2")), sub("FULL", z("Base Wild"))])
                                                                        + group(U32(0x00000802), record("CELL", 0x00000801, [sub("EDID", z("C1")), sub("FULL", z("鍛造冒充")), sub("DATA", b"\x01\0")]), 1))], masters=["BaseM27.esp", "SubM27.esp"])})
        self.profile([tr.FILL_MOD, "BaseM27", "SubM27"], ["BaseM27.esp", "SubM27.esp", tr.FILL_NAME])
        sc_cell = tr.scan_profile(self.ctx)
        self.assertNotIn(("basem27.esp", 0x801), sc_cell.fill_source_positions)
        self.assertFalse(fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)["ok"])
        syn_base = {"name": "BaseM27.esp", "mod": "BaseM27", "record": {"masters": [], "records": {("basem27.esp", 0x800), ("basem27.esp", 0x801)}, "rtypes": {("basem27.esp", 0x800): "WEAP", ("basem27.esp", 0x801): "WEAP"}}}
        syn_sub = {"name": "SubM27.esp", "mod": "SubM27", "record": {"masters": ["BaseM27.esp"], "records": {("basem27.esp", 0x801)}, "rtypes": {("basem27.esp", 0x801): "WEAP"}}}
        syn_fill = {"name": tr.FILL_NAME, "mod": tr.FILL_MOD, "record": {"masters": ["BaseM27.esp", "SubM27.esp"], "records": {("basem27.esp", 0x800), ("basem27.esp", 0x801)}, "rtypes": {("basem27.esp", 0x800): "WEAP", ("basem27.esp", 0x801): "CELL"}}}
        self.assertEqual({("basem27.esp", 0x800): 0}, tr._original_fill_sources([syn_base, syn_sub, syn_fill], {("basem27.esp", 0x800): 2, ("basem27.esp", 0x801): 2}))
        syn_fill["record"].pop("rtypes")
        self.assertEqual({("basem27.esp", 0x800): 0}, tr._original_fill_sources([syn_base, syn_sub, syn_fill], {("basem27.esp", 0x800): 2, ("basem27.esp", 0x801): 2}))

        # 1b: owner_terms drift on installed fill & Conflict Patch holder receipt spoofing
        self.mod("Worship27", {"Worship27.esp": plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("WA")), sub("FULL", z("Worship Aedra"))]))])})
        shutil.rmtree(self.mo2 / "mods" / tr.FILL_MOD, ignore_errors=True)
        self.mod(tr.FILL_MOD, {tr.FILL_NAME: plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("WA")), sub("FULL", z("崇拜創世神"))]))], masters=["Worship27.esp"])})
        self.profile([tr.FILL_MOD, "Worship27"], ["Worship27.esp", tr.FILL_NAME])
        fin_ot = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertFalse(fin_ot["ok"])
        self.assertGreaterEqual(fin_ot["counts"]["taiwan_unify_left"], 1)

        self.mod("BaseW27", {"BaseW27.esp": plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("BW")), sub("FULL", z("Misty Vale"))]))])})
        self.mod(tr.CONFLICT_PATCH_MOD, {f"{tr.CONFLICT_PATCH_MOD}.esp": plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("BW")), sub("FULL", z("Misty Vale"))]))], masters=["BaseW27.esp"])})
        shutil.rmtree(self.mo2 / "mods" / tr.FILL_MOD, ignore_errors=True)
        cp_fill = f"{Path(tr.FILL_NAME).stem} - {tr.CONFLICT_PATCH_MOD}{Path(tr.FILL_NAME).suffix}"
        self.mod(tr.FILL_MOD, {cp_fill: plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("BW")), sub("FULL", z("迷霧谷"))]))], masters=["BaseW27.esp", f"{tr.CONFLICT_PATCH_MOD}.esp"])})
        (self.mo2 / "mods" / tr.FILL_MOD / tr.SOURCE_RECEIPT_NAME).write_text(json.dumps({
            "schema": tr.SOURCE_RECEIPT_SCHEMA,
            "fills": {cp_fill: {"sha256": modops.sha256(self.mo2 / "mods" / tr.FILL_MOD / cp_fill), "entries": [["BaseW27.esp", "basew27.esp", 0x800, "FULL", 0, "Misty Vale", "迷霧谷"]]}},
        }, ensure_ascii=False), encoding="utf-8")
        self.profile([tr.FILL_MOD, "BaseW27", tr.CONFLICT_PATCH_MOD], ["BaseW27.esp", f"{tr.CONFLICT_PATCH_MOD}.esp", cp_fill])
        self.assertNotIn(("basew27.esp", 0x800, "FULL", 0), tr._validated_installed_fill_targets(tr.scan_profile(self.ctx), {})["plugin_text"])

        # 2: _read_source_receipts len(owners) == 1 subset check on independent plugins & named fill
        self.mod("IndA27", {"IndA27.esp": plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("IA")), sub("FULL", z("Iron Alpha"))]))])})
        self.mod("IndB27", {"IndB27.esp": plugin_bytes([group("WEAP", record("WEAP", 0x801, [sub("EDID", z("IB")), sub("FULL", z("Steel Beta"))]))])})
        shutil.rmtree(self.mo2 / "mods" / tr.FILL_MOD, ignore_errors=True)
        fn_a = f"{Path(tr.FILL_NAME).stem} - IndA27{Path(tr.FILL_NAME).suffix}"
        rec_ind = plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("IA")), sub("FULL", z("鐵阿爾法"))])),
                                group("WEAP", record("WEAP", 0x801, [sub("EDID", z("IB")), sub("FULL", z("鋼貝塔"))]))], masters=["IndA27.esp", "IndB27.esp"])
        self.mod(tr.FILL_MOD, {tr.FILL_NAME: rec_ind, fn_a: rec_ind})
        entries_ind = [["IndA27.esp", "inda27.esp", 0x800, "FULL", 0, "Iron Alpha", "鐵阿爾法"], ["IndA27.esp", "indb27.esp", 0x801, "FULL", 0, "Steel Beta", "鋼貝塔"]]
        (self.mo2 / "mods" / tr.FILL_MOD / tr.SOURCE_RECEIPT_NAME).write_text(json.dumps({
            "schema": tr.SOURCE_RECEIPT_SCHEMA,
            "fills": {tr.FILL_NAME: {"sha256": modops.sha256(self.mo2 / "mods" / tr.FILL_MOD / tr.FILL_NAME), "entries": entries_ind},
                      fn_a: {"sha256": modops.sha256(self.mo2 / "mods" / tr.FILL_MOD / fn_a), "entries": entries_ind}},
        }, ensure_ascii=False), encoding="utf-8")
        for plg_name in (tr.FILL_NAME, fn_a):
            self.profile([tr.FILL_MOD, "IndA27", "IndB27"], ["IndA27.esp", "IndB27.esp", plg_name])
            h_ind, st_ind = tr._read_source_receipts(tr.scan_profile(self.ctx), by_fill=False)
            self.assertEqual(({}, 2), (h_ind, st_ind["rejected"]["receipt plugin does not match fill"]), plg_name)

        # 3: Localized .strings GBK ?? & localized remapped parent ?? not laundered into UTF-8
        self.mod("LocGbkQ27", {
            "LocGbkQ27.esp": plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("LGQ")), sub("FULL", U32(1))]))], localized=True),
            "Strings/LocGbkQ27_english.strings": ts.strings_file([(1, "X" * 6)]).replace(b"X" * 6, "铁剑??".encode("gbk")),
            "PeerGbkQ27.esp": plugin_bytes([group("APPA", record("APPA", 0x800, [sub("EDID", z("PGQ")), sub("FULL", z("Alembic")), sub("DESC", U32(1))]))], localized=True),
            "Strings/PeerGbkQ27_english.dlstrings": ts.strings_file([(1, "X" * 10)], "dlstrings").replace(b"X" * 10, "铁剑工具??".encode("gbk")),
            "BaseW27Loc.esm": plugin_bytes([group("WRLD", record("WRLD", 0x800, [sub("EDID", z("WL")), sub("FULL", z("Old"))])
                                                  + group(U32(0x800), record("CELL", 0x801, [sub("EDID", z("CL")), sub("FULL", z("Hello")), sub("DATA", b"\x01\0")]), 1))]),
            "LocPar27.esp": plugin_bytes([group("WRLD", record("WRLD", 0x00000800, [sub("EDID", z("WL")), sub("FULL", U32(1))]))], masters=["BaseW27Loc.esm"], localized=True),
            "Strings/LocPar27_english.strings": ts.strings_file([(1, "X" * 6)]).replace(b"X" * 6, "秘境??".encode("cp950")),
        })
        shutil.rmtree(self.mo2 / "mods" / tr.FILL_MOD, ignore_errors=True)
        self.profile(["LocGbkQ27"], ["BaseW27Loc.esm", "LocPar27.esp", "LocGbkQ27.esp", "PeerGbkQ27.esp"])
        b_lq27 = tr.build_cht_fill(self.ctx, {"Alembic": "蒸餾器", "Hello": "哈囉"}, self.base / "r27_lq" / tr.FILL_NAME)
        self.assertEqual([], b_lq27["resource_files"])
        self.assertEqual([], b_lq27["files"])
        self.assertFalse(fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)["ok"])

        # 4: modops.py cache_ok & _owned_receipt strict link guard
        with mock.patch.object(modops, "_is_link", side_effect=lambda p: Path(p).name == modops.CHT_FILL_RECEIPT):
            with self.assertRaises(modops.ModopsError):
                modops._owned_receipt(self.base, modops.CHT_FILL_RECEIPT, "modops.cht-fill-receipt.v1", tr.FILL_MOD, strict=True)
        self.mod("TinyEsp27", {"TinyEsp27.esp": plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("E27")), sub("FULL", z("Iron Sword"))]))])})
        self.profile(["TinyEsp27"], ["TinyEsp27.esp"])
        (self.ctx.profile_dir / "loadorder.txt").write_text("TinyEsp27.esp\n", encoding="utf-8")
        (self.ctx.profile_dir / mt.LEARNED_FILE).write_text(json.dumps({"entries": {"Iron Sword": "鐵劍"}}, ensure_ascii=False), encoding="utf-8")
        (cat27 := self.base / "cat27.json").write_text('{"entries": []}', encoding="utf-8")
        self.ctx.catalogue, self.ctx.backup = cat27, self.base / "bak27"
        out27, park27 = self.mo2 / "mods" / tr.FILL_MOD, self.ctx.backup / modops.CHT_FILL_PARK
        shutil.rmtree(out27, ignore_errors=True)
        shutil.rmtree(park27, ignore_errors=True)
        with mock.patch.object(modops, "_swap_fill_dir", side_effect=lambda o, p, _pv: (shutil.rmtree(o, ignore_errors=True), shutil.copytree(p, o))[1]), mock.patch.object(mt, "sync_hand_dictionary"), mock.patch.object(tr, "cht_pipeline", wraps=tr.cht_pipeline) as spy27:
            modops.generate_cht_fill(self.ctx)
            self.assertTrue(modops.generate_cht_fill(self.ctx)["cached"])
            def check_bad27(bad_plugins, add_file=None, rename_fill=None):
                def poison(root, rep_root):
                    rec = json.loads((root / modops.CHT_FILL_RECEIPT).read_text(encoding="utf-8"))
                    sf_p = rep_root / "cht-fill-summary.json"
                    sf = json.loads(sf_p.read_text(encoding="utf-8"))
                    if rename_fill:
                        src = root / tr.FILL_NAME
                        src.rename(root / rename_fill)
                        rec["outputs"][rename_fill] = rec["outputs"].pop(tr.FILL_NAME)
                        sf["fill"]["files"][0]["path"] = str(out27 / rename_fill)
                    if add_file:
                        (p_add := root / add_file).parent.mkdir(parents=True, exist_ok=True)
                        p_add.write_bytes(b"rogue")
                        rec["outputs"][add_file] = modops.sha256(p_add)
                        if not add_file.endswith((".esp", ".esm", ".esl")):
                            sf["fill"]["resource_files"].append({"relative": add_file, "sha256": modops.sha256(p_add)})
                    rec["plugins"] = list(bad_plugins)
                    sf_p.write_text(json.dumps(sf), encoding="utf-8")
                    rec["report_outputs"]["cht-fill-summary.json"] = modops.sha256(sf_p)
                    (root / modops.CHT_FILL_RECEIPT).write_text(json.dumps(rec), encoding="utf-8")
                shutil.rmtree(park27, ignore_errors=True)
                poison(out27, self.ctx.profile_dir / "modops-translate")
                self.profile(["TinyEsp27"], ["TinyEsp27.esp"])
                (self.ctx.profile_dir / "loadorder.txt").write_text("TinyEsp27.esp\n", encoding="utf-8")
                n0 = spy27.call_count
                self.assertFalse(modops.generate_cht_fill(self.ctx)["cached"], ("live", bad_plugins, add_file, rename_fill))
                self.assertEqual(n0 + 1, spy27.call_count, ("live_rebuild", bad_plugins, add_file, rename_fill))
                shutil.copytree(out27, park27 / "output")
                (park27 / "reports").mkdir()
                for rname in modops.CHT_FILL_REPORTS:
                    shutil.copy2(self.ctx.profile_dir / "modops-translate" / rname, park27 / "reports" / rname)
                poison(park27 / "output", park27 / "reports")
                shutil.rmtree(out27)
                self.profile(["TinyEsp27"], ["TinyEsp27.esp"])
                (self.ctx.profile_dir / "loadorder.txt").write_text("TinyEsp27.esp\n", encoding="utf-8")
                self.assertFalse(modops.generate_cht_fill(self.ctx)["cached"], ("park", bad_plugins, add_file, rename_fill))
                self.assertEqual(n0 + 2, spy27.call_count, ("park_rebuild", bad_plugins, add_file, rename_fill))
            check_bad27(["ModOps - CHT Fill - Rogue.esp"], rename_fill="ModOps - CHT Fill - Rogue.esp")
            check_bad27([tr.FILL_NAME], add_file="sub/Rogue.esp")
            check_bad27([tr.FILL_NAME], add_file="SKSE/Plugins/Rogue.dll")
            check_bad27([tr.FILL_NAME], add_file="ModOps - CHT Fill.bsa")

        # 6: extract_profile_font_glyphs uses VFS winner per relative .ttf path
        self.mod("FontUi27", {"Interface/fontconfig.txt": 'fontlib "Interface\\UI.swf"\n', "Interface/UI.swf": swf(b"FWS", define_font("A"))})
        self.mod("FontLow27", {"SKSE/Plugins/fonts/A.ttf": ttf(include_f12=False, starts=(0x41, 0xFFFF), ends=(0x42, 0xFFFF))})
        self.mod("FontHigh27", {"SKSE/Plugins/fonts/A.ttf": ttf(include_f12=False, starts=(0x41, 0xFFFF), ends=(0x41, 0xFFFF))})
        self.profile(["FontHigh27", "FontLow27", "FontUi27"], [])
        sets27 = fs.extract_profile_font_glyphs(tr.scan_profile(self.ctx))
        self.assertIn("A", sets27["smf"])
        self.assertNotIn("B", sets27["smf"])

    def test_round28_r27_adversarial_regressions(self):
        # 1: Neon P1-1 & Carbon P1-1: forged child GRUP must not spoof WRLD/CELL/DIAL ownership
        self.mod("BaseM28", {"BaseM28.esp": plugin_bytes([
            group("WEAP", record("WEAP", 0x800, [sub("EDID", z("M0")), sub("FULL", z("Base Edge"))])),
            group("WRLD", record("WRLD", 0x802, [sub("EDID", z("W2")), sub("FULL", z("Base Wild"))])
                  + group(U32(0x802), record("CELL", 0x801, [sub("EDID", z("C1")), sub("FULL", z("Orig Cell")), sub("DATA", b"\x01\0")]), 1)),
        ])})
        self.mod("SubM28", {"SubM28.esp": plugin_bytes([
            group("WRLD", record("WRLD", 0x802, [sub("EDID", z("W2")), sub("FULL", z("Base Wild"))])
                  + group(U32(0x802), record("CELL", 0x801, [sub("EDID", z("C1")), sub("FULL", z("Untranslated Cell")), sub("DATA", b"\x01\0")]), 1)),
        ], masters=["BaseM28.esp"])})
        self.mod(tr.FILL_MOD, {tr.FILL_NAME: plugin_bytes([
            group("WRLD", record("WRLD", 0x802, [sub("EDID", z("W2")), sub("FULL", z("鍛造世界"))])
                  + group(U32(0x802), record("CELL", 0x801, [sub("EDID", z("C1")), sub("FULL", z("鍛造冒充")), sub("DATA", b"\x01\0")])
                          + group(U32(0x801), record("WEAP", 0x800, [sub("EDID", z("M0")), sub("FULL", z("基礎鋒刃"))]), 6), 1)),
        ], masters=["BaseM28.esp", "SubM28.esp"])})
        self.profile([tr.FILL_MOD, "BaseM28", "SubM28"], ["BaseM28.esp", "SubM28.esp", tr.FILL_NAME])
        sc_w28 = tr.scan_profile(self.ctx)
        self.assertNotIn(("basem28.esp", 0x801), sc_w28.fill_source_positions)
        self.assertNotIn(("basem28.esp", 0x802), sc_w28.fill_source_positions)
        fin_w28 = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertFalse(fin_w28["ok"])
        self.assertTrue(any("UNVERIFIED_FILL_OVERRIDE" in p for p in fin_w28["gate_problems"]))

        self.mod("BaseD28", {"BaseD28.esp": plugin_bytes([
            group("DIAL", record("DIAL", 0x810, [sub("EDID", z("D1")), sub("FULL", z("Topic One"))])
                  + record("DIAL", 0x820, [sub("EDID", z("D2")), sub("FULL", z("Topic Two"))])
                  + group(U32(0x820), record("INFO", 0x821, [sub("EDID", z("I2")), sub("NAM1", z("Info Two"))]), 7)),
        ])})
        self.mod("SubD28", {"SubD28.esp": plugin_bytes([
            group("DIAL", record("DIAL", 0x810, [sub("EDID", z("D1")), sub("FULL", z("Untranslated Topic One"))])),
        ], masters=["BaseD28.esp"])})
        shutil.rmtree(self.mo2 / "mods" / tr.FILL_MOD, ignore_errors=True)
        self.mod(tr.FILL_MOD, {tr.FILL_NAME: plugin_bytes([
            group("DIAL", record("DIAL", 0x810, [sub("EDID", z("D1")), sub("FULL", z("鍛造話題"))])
                  + group(U32(0x810), record("INFO", 0x821, [sub("EDID", z("I2")), sub("NAM1", z("資訊二"))]), 7)),
        ], masters=["BaseD28.esp", "SubD28.esp"])})
        self.profile([tr.FILL_MOD, "BaseD28", "SubD28"], ["BaseD28.esp", "SubD28.esp", tr.FILL_NAME])
        self.assertNotIn(("based28.esp", 0x810), tr.scan_profile(self.ctx).fill_source_positions)
        self.assertFalse(fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)["ok"])

        # 2: Neon P1-2, P3-1 & Carbon P3-1: cache_ok empty outputs / per-dir exts / source receipt sha256; _owned_receipt _is_link
        shutil.rmtree(self.mo2 / "mods" / tr.FILL_MOD, ignore_errors=True)
        self.mod("TinyEsp28", {"TinyEsp28.esp": plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("E28")), sub("FULL", z("Iron Sword"))]))])})
        self.profile(["TinyEsp28"], ["TinyEsp28.esp"])
        (self.ctx.profile_dir / "loadorder.txt").write_text("TinyEsp28.esp\n", encoding="utf-8")
        (self.ctx.profile_dir / mt.LEARNED_FILE).write_text(json.dumps({"entries": {"Iron Sword": "鐵劍"}}, ensure_ascii=False), encoding="utf-8")
        (cat28 := self.base / "cat28.json").write_text('{"entries": []}', encoding="utf-8")
        self.ctx.catalogue, self.ctx.backup = cat28, self.base / "bak28"
        out28, park28 = self.mo2 / "mods" / tr.FILL_MOD, self.ctx.backup / modops.CHT_FILL_PARK
        shutil.rmtree(park28, ignore_errors=True)
        with mock.patch.object(modops, "_swap_fill_dir", side_effect=lambda o, p, _pv: (shutil.rmtree(o, ignore_errors=True), shutil.copytree(p, o))[1]), mock.patch.object(mt, "sync_hand_dictionary"), mock.patch.object(tr, "cht_pipeline", wraps=tr.cht_pipeline) as spy28:
            modops.generate_cht_fill(self.ctx)
            def assert_cache_rejected(mutator):
                def apply_mut(root, rep_root):
                    rec = json.loads((root / modops.CHT_FILL_RECEIPT).read_text(encoding="utf-8"))
                    sf_p = rep_root / "cht-fill-summary.json"
                    sf = json.loads(sf_p.read_text(encoding="utf-8"))
                    mutator(root, rec, sf)
                    sf_p.write_text(json.dumps(sf), encoding="utf-8")
                    rec["report_outputs"]["cht-fill-summary.json"] = modops.sha256(sf_p)
                    (root / modops.CHT_FILL_RECEIPT).write_text(json.dumps(rec), encoding="utf-8")
                shutil.rmtree(park28, ignore_errors=True)
                apply_mut(out28, self.ctx.profile_dir / "modops-translate")
                self.profile(["TinyEsp28"], ["TinyEsp28.esp"])
                (self.ctx.profile_dir / "loadorder.txt").write_text("TinyEsp28.esp\n", encoding="utf-8")
                n0 = spy28.call_count
                self.assertFalse(modops.generate_cht_fill(self.ctx)["cached"])
                self.assertEqual(n0 + 1, spy28.call_count)
                shutil.copytree(out28, park28 / "output")
                (park28 / "reports").mkdir()
                for rn in modops.CHT_FILL_REPORTS: shutil.copy2(self.ctx.profile_dir / "modops-translate" / rn, park28 / "reports" / rn)
                apply_mut(park28 / "output", park28 / "reports")
                shutil.rmtree(out28)
                self.profile(["TinyEsp28"], ["TinyEsp28.esp"])
                (self.ctx.profile_dir / "loadorder.txt").write_text("TinyEsp28.esp\n", encoding="utf-8")
                self.assertFalse(modops.generate_cht_fill(self.ctx)["cached"])
                self.assertEqual(n0 + 2, spy28.call_count)
            def mut_empty(root, rec, sf):
                (root / tr.FILL_NAME).unlink()
                (root / tr.SOURCE_RECEIPT_NAME).unlink()
                rec["outputs"], rec["plugins"], sf["fill"]["files"], sf["fill"]["resource_files"] = {}, [], [], []
            def mut_cross_ext(root, rec, sf):
                (p_x := root / "Strings/rogue.pex").parent.mkdir(parents=True, exist_ok=True)
                p_x.write_bytes(b"rogue")
                rec["outputs"]["Strings/rogue.pex"] = modops.sha256(p_x)
                sf["fill"]["resource_files"].append({"relative": "Strings/rogue.pex", "sha256": modops.sha256(p_x)})
            def mut_stale_sr(root, rec, sf):
                (p_f := root / tr.FILL_NAME).write_bytes(plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("E28")), sub("FULL", z("假譯"))]))], masters=["TinyEsp28.esp"]))
                rec["outputs"][tr.FILL_NAME] = modops.sha256(p_f)
            assert_cache_rejected(mut_empty)
            assert_cache_rejected(mut_cross_ext)
            assert_cache_rejected(mut_stale_sr)
        (lnk_rec := self.base / "lnk.json").write_text('{"schema":"s","mod":"m"}', encoding="utf-8")
        with mock.patch.object(modops, "_is_link", side_effect=lambda p: Path(p) == lnk_rec):
            self.assertEqual({}, modops._owned_receipt(self.base, "lnk.json", "s", "m", strict=False))

        # 3: Carbon P1-2: Conflict Patch holder spoof & stripped-subrecord / deleted-SID forged fills
        shutil.rmtree(self.mo2 / "mods" / tr.FILL_MOD, ignore_errors=True)
        self.mod("BaseW28", {"BaseW28.esp": plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("BW")), sub("FULL", z("Misty Vale"))]))])})
        self.mod(tr.CONFLICT_PATCH_MOD, {f"{tr.CONFLICT_PATCH_MOD}.esp": plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("BW")), sub("FULL", z("Misty Vale"))]))], masters=["BaseW28.esp"])})
        cp_fill = f"{Path(tr.FILL_NAME).stem} - {tr.CONFLICT_PATCH_MOD}{Path(tr.FILL_NAME).suffix}"
        self.mod(tr.FILL_MOD, {cp_fill: plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("BW")), sub("FULL", z("迷霧谷"))]))], masters=["BaseW28.esp", f"{tr.CONFLICT_PATCH_MOD}.esp"])})
        (self.mo2 / "mods" / tr.FILL_MOD / tr.SOURCE_RECEIPT_NAME).write_text(json.dumps({"schema": tr.SOURCE_RECEIPT_SCHEMA, "fills": {cp_fill: {"sha256": modops.sha256(self.mo2 / "mods" / tr.FILL_MOD / cp_fill), "entries": [["BaseW28.esp", "basew28.esp", 0x800, "FULL", 0, "Misty Vale", "迷霧谷"]]}}}), encoding="utf-8")
        self.profile([tr.FILL_MOD, "BaseW28", tr.CONFLICT_PATCH_MOD], ["BaseW28.esp", f"{tr.CONFLICT_PATCH_MOD}.esp", cp_fill])
        fin_cp28 = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertFalse(fin_cp28["ok"])
        self.assertTrue(any("UNVERIFIED_FILL_OVERRIDE" in p for p in fin_cp28["gate_problems"]))

        self.mod("KrMod28", {"KrMod28.esp": plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("K0")), sub("FULL", "한글검".encode("utf-8") + b"\0")]))])})
        self.mod("OtherKr28", {"OtherKr28.esp": plugin_bytes([group("WEAP", record("WEAP", 0x801, [sub("EDID", z("O1")), sub("FULL", z("鐵盾"))]))])})
        for masters, recs in ((["KrMod28.esp", "OtherKr28.esp"], [record("WEAP", 0x800, [sub("EDID", z("K0"))]), record("WEAP", 0x01000801, [sub("EDID", z("O1"))])]), (["KrMod28.esp"], [record("WEAP", 0x800, [sub("EDID", z("K0"))])])):
            shutil.rmtree(self.mo2 / "mods" / tr.FILL_MOD, ignore_errors=True)
            self.mod(tr.FILL_MOD, {tr.FILL_NAME: plugin_bytes([group("WEAP", b"".join(recs))], masters=masters)})
            self.profile([tr.FILL_MOD, *(Path(m).stem for m in masters)], [*masters, tr.FILL_NAME])
            fin_kr = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
            self.assertFalse(fin_kr["ok"])
            self.assertTrue(any("UNVERIFIED_FILL_OVERRIDE" in p for p in fin_kr["gate_problems"]))

        shutil.rmtree(self.mo2 / "mods" / tr.FILL_MOD, ignore_errors=True)
        self.mod("DelLoc28", {"DelLoc28.esp": plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("DL")), sub("FULL", U32(1))]))], localized=True), "Strings/DelLoc28_english.strings": ts.strings_file([(1, "Iron Sword")])})
        self.mod(tr.FILL_MOD, {"Strings/DelLoc28_english.strings": ts.strings_file([(2, "假譯")])})
        self.profile([tr.FILL_MOD, "DelLoc28"], ["DelLoc28.esp"])
        fin_del = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertFalse(fin_del["ok"])
        self.assertTrue(any("UNVERIFIED_FILL_OVERRIDE" in p for p in fin_del["gate_problems"]))

        # 4: Carbon P1-3: owner_terms.missing_forms across inline, .strings, .txt, MCM, SKSE UI
        shutil.rmtree(self.mo2 / "mods" / tr.FILL_MOD, ignore_errors=True)
        self.mod("Owner28", {
            "Owner28.esp": plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("W0")), sub("FULL", z("Worship Aedra"))]))]),
            "LocD28.esp": plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("L0")), sub("FULL", U32(1))]))], localized=True),
            "Strings/LocD28_english.strings": ts.strings_file([(1, "Banish Daedra")]),
            "Interface/Translations/L28_english.txt": b"\xff\xfe" + "$D1\tBanish Daedra\r\n".encode("utf-16-le"),
            "MCM/Config/L28/config.json": json.dumps({"pages": [{"content": [{"text": "Banish Daedra"}]}]}).encode("utf-8"),
            "SKSE/Plugins/CommunityShaders/Translations/en.json": '{"a": "Banish Daedra"}\n',
        })
        self.mod(tr.FILL_MOD, {
            tr.FILL_NAME: plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("W0")), sub("FULL", z("崇拜艾德拉"))]))], masters=["Owner28.esp"]),
            "Strings/LocD28_english.strings": ts.strings_file([(1, "驅逐外來神祇")]),
            "Interface/Translations/L28_english.txt": b"\xff\xfe" + "$D1\t驅逐外來神祇\r\n".encode("utf-16-le"),
            "MCM/Config/L28/config.json": json.dumps({"pages": [{"content": [{"text": "驅逐外來神祇"}]}]}).encode("utf-8"),
            "SKSE/Plugins/CommunityShaders/Translations/zh_TW.json": '{"a": "驅逐外來神祇"}\n',
        })
        self.profile([tr.FILL_MOD, "Owner28"], ["Owner28.esp", "LocD28.esp", tr.FILL_NAME])
        fin_ot28 = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertEqual((False, 5), (fin_ot28["ok"], fin_ot28["counts"]["taiwan_unify_left"]))
        self.assertTrue(any("UNVERIFIED_FILL_OVERRIDE" in p for p in fin_ot28["gate_problems"]))

        # 5: Neon P2-1/P2-2/P3-2, Carbon P2-1/P3-2, Opus P2-1
        for raw, exp in (
            (b"DON\xb4T TOUCH IT", "DON'T TOUCH IT"), (b"I\xb4M READY", "I'M READY"),
            (b"DON\xb4T SAY IT\xb4S OVER.", "DON'T SAY IT'S OVER."), (b"Don\xb4t say it\xb4s over.", "Don't say it's over."),
            (b"Turn 45\xb0W toward the shrine.", "Turn 45°W toward the shrine."), (b"Temperature dropped to 32\xb0K.", "Temperature dropped to 32°K."),
            (b"The \x8cIL of Magnus", "The ŒIL of Magnus"), (b"The FU\xdfBALL match", "The FUßBALL match"),
            (b"The hammer of \xde\xf3r", "The hammer of Þór"), (b"\xde\xd3RR", "ÞÓRR"),
            ("HORS-D’ŒUVRE".encode("cp1252"), "HORS-D'ŒUVRE"), ("CŒUR D’OR".encode("cp1252"), "CŒUR D'OR"), (b"\xabBonjour\xbb\x85", "«Bonjour»..."),
            ("ЁМАЁ".encode("cp1251"), "ЁМАЁ"), ("祂當".encode("cp950"), "祂當"), ("例證".encode("cp950"), "例證"),
            ("聲Mod".encode("cp950"), "聲Mod"), ("蓋mod".encode("cp950"), "蓋mod"), ("權NPC".encode("cp950"), "權NPC"), ("懸OK".encode("cp950"), "懸OK"),
        ):
            self.assertEqual(exp, tr.decode_text(raw), raw)
        for keep in ("TrueHUD尋", "UI悲", "I悲劇", "佳績", "享騎", "佩館"):
            self.assertEqual((keep, keep, False), (tr.decode_text(keep.encode("cp950")), tr.repair_mojibake_text(keep), tr.is_mojibake_text(keep)), keep)
        for s in ("马厩", "边框", "借单", "常规", "重置", "屏幕", "严制"):
            self.assertEqual(s, tr.decode_text(s.encode("gbk")), s)
        for s in ("有bug的mod", "這mod有bug", "此mod的esp", "是skse的bug", "從a到b", "按e或r"):
            self.assertEqual(s, tr.decode_text(s.encode("cp950")), s)
            self.assertEqual(s, tr.decode_text(s.encode("gbk")), s)

        shutil.rmtree(self.mo2 / "mods" / tr.FILL_MOD, ignore_errors=True)
        (self.ctx.profile_dir / mt.LEARNED_FILE).unlink(missing_ok=True)
        self.mod("Ambig28", {"Ambig28.esp": plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("A0")), sub("FULL", "歡mod".encode("cp950") + b"\0")])
                                                                         + record("WEAP", 0x801, [sub("EDID", z("A1")), sub("FULL", "礦mod".encode("cp950") + b"\0")]))])})
        self.profile(["Ambig28"], ["Ambig28.esp"])
        res_amb = self.fill({}, "r28_amb")
        self.assertEqual([], res_amb["files"])
        self.assertGreaterEqual(fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)["counts"]["mojibake_left"], 2)

        # 6: Carbon P2-2 & Opus P3-2: localized UTF-8 ??? sibling and non-UTF-16 _english.txt
        self.mod("VigSib28", {
            "Vigilant.esm": plugin_bytes([group("ACTI", record("ACTI", 0x3F2EB4, [sub("EDID", z("VA")), sub("FULL", U32(1)), sub("RNAM", z("Activate"))]))], localized=True),
            "Strings/Vigilant_english.strings": ts.strings_file([(1, "???")]),
            "Interface/Translations/BadEnc28_english.txt": b"$A\tHello\r\n",
        })
        self.profile(["VigSib28"], ["Vigilant.esm"])
        res_vs = self.fill({"Activate": "啟動", "Hello": "哈囉"}, "r28_vs")
        self.assertEqual("啟動", texts(Path(res_vs["files"][0]["path"]))[("ACTI", 0x3F2EB4, "RNAM", 0)])
        self.assertEqual([], res_vs["skipped"]["records"])

    def test_round29_r28_adversarial_regressions(self):
        from test_finalscan_v140 import define_font, swf
        # 1: Carbon P1-1: _validated_installed_fill_targets rejects forged CHT on CP1252/GBK/UTF-8 mojibake & .strings while keeping GBK CHS->CHT identity
        shutil.rmtree(self.mo2 / "mods" / tr.FILL_MOD, ignore_errors=True)
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        (self.ctx.profile_dir / mt.LEARNED_FILE).write_text('{"entries": {}}', encoding="utf-8")
        self.mod("ModA29", {
            "ModA29.esp": plugin_bytes([group("WEAP",
                record("WEAP", 0x800, [sub("EDID", z("A0")), sub("FULL", b"Dovahkiin\x92s Sword\0")])
                + record("WEAP", 0x801, [sub("EDID", z("A1")), sub("FULL", "铁剑".encode("gbk") + b"\0")])
                + record("WEAP", 0x802, [sub("EDID", z("A2")), sub("FULL", "Don抯 touch".encode("utf-8") + b"\0")])
                + record("WEAP", 0x803, [sub("EDID", z("A3")), sub("FULL", "筑波劍".encode("gbk") + b"\0")]))]),
            "LocA29.esp": plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("L0")), sub("FULL", U32(1))]))], localized=True),
            "Strings/LocA29_english.strings": ts.strings_file([(1, "X" * 18)]).replace(b"X" * 18, b"Dovahkiin\x92s Shield"),
        })
        self.mod(tr.FILL_MOD, {
            tr.FILL_NAME: plugin_bytes([group("WEAP",
                record("WEAP", 0x800, [sub("EDID", z("A0")), sub("FULL", z("完全偽造零"))])
                + record("WEAP", 0x801, [sub("EDID", z("A1")), sub("FULL", z("完全偽造一"))])
                + record("WEAP", 0x802, [sub("EDID", z("A2")), sub("FULL", z("完全偽造二"))])
                + record("WEAP", 0x803, [sub("EDID", z("A3")), sub("FULL", z("筑波劍"))]))], masters=["ModA29.esp"]),
            "Strings/LocA29_english.strings": ts.strings_file([(1, "完全偽造盾")]),
        })
        self.profile([tr.FILL_MOD, "ModA29"], ["ModA29.esp", "LocA29.esp", tr.FILL_NAME])
        fin_p11 = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertFalse(fin_p11["ok"])
        self.assertIn("UNVERIFIED_FILL_OVERRIDE: 4", "\n".join(fin_p11["gate_problems"]))
        self.assertIn(("moda29.esp", 0x803, "FULL", 0), tr._validated_installed_fill_targets(tr.scan_profile(self.ctx), {})["plugin_text"])
        (self.ctx.profile_dir / mt.LEARNED_FILE).write_text(json.dumps({"entries": {"Dovahkiin's Sword": "龍裔之劍", "Don's touch": "別碰", "Dovahkiin's Shield": "龍裔之盾"}}, ensure_ascii=False), encoding="utf-8")
        self.mod(tr.FILL_MOD, {
            tr.FILL_NAME: plugin_bytes([group("WEAP",
                record("WEAP", 0x800, [sub("EDID", z("A0")), sub("FULL", z("龍裔之劍"))])
                + record("WEAP", 0x801, [sub("EDID", z("A1")), sub("FULL", z("鐵劍"))])
                + record("WEAP", 0x802, [sub("EDID", z("A2")), sub("FULL", z("別碰"))])
                + record("WEAP", 0x803, [sub("EDID", z("A3")), sub("FULL", z("筑波劍"))]))], masters=["ModA29.esp"]),
            "Strings/LocA29_english.strings": ts.strings_file([(1, "龍裔之盾")]),
        })
        self.assertTrue(fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)["ok"])

        # 2: Carbon P1-2 + Neon P2-2: GRUP "STAT" smuggling, BOOK->WEAP retyping (in BOOK & in WEAP), duplicate-FormID stripped trailing record
        shutil.rmtree(self.mo2 / "mods" / tr.FILL_MOD, ignore_errors=True)
        self.mod("Fonts29", {
            "Interface/fontconfig.txt": 'fontlib "Interface\\UI.swf"\nfontlib "Interface\\SkyrimBooks.swf"\n',
            "Interface/UI.swf": swf(b"FWS", define_font("書龍鐵劍盾")),
            "Interface/SkyrimBooks.swf": swf(b"FWS", define_font("書")),
        })
        self.mod("Base29", {"Base29.esp": plugin_bytes([
            group("WEAP", record("WEAP", 0x800, [sub("EDID", z("W0")), sub("FULL", z("鐵劍"))])
                        + record("WEAP", 0x801, [sub("EDID", z("W1")), sub("FULL", z("Iron Shield"))])),
            group("BOOK", record("BOOK", 0x802, [sub("EDID", z("B2")), sub("FULL", z("Book")), sub("DESC", z("龍"))])),
        ])})
        self.mod(tr.FILL_MOD, {tr.FILL_NAME: plugin_bytes([
            group("WEAP", record("WEAP", 0x801, [sub("EDID", z("W1")), sub("FULL", z("鐵盾"))]) + record("WEAP", 0x801, [sub("EDID", z("W1"))])),
            group("BOOK", record("WEAP", 0x802, [sub("EDID", z("B2")), sub("FULL", z("書")), sub("DESC", z("龍"))])),
            group("STAT", record("WEAP", 0x800, [sub("EDID", z("W0")), sub("FULL", "한글검".encode("utf-8") + b"\0")])),
        ], masters=["Base29.esp"])})
        self.profile([tr.FILL_MOD, "Base29", "Fonts29"], ["Base29.esp", tr.FILL_NAME])
        (self.ctx.profile_dir / mt.LEARNED_FILE).write_text(json.dumps({"entries": {"Iron Shield": "鐵盾", "Book": "書"}}, ensure_ascii=False), encoding="utf-8")
        sc_g29 = tr.scan_profile(self.ctx)
        f_rec29 = next(p["record"] for p in sc_g29.parsed if tr._is_generated_fill(p))
        self.assertTrue(bool(f_rec29["dups"]) and f_rec29["bad_groups"] and sc_g29.fill_source_positions == {})
        fin_g29 = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json")
        self.assertFalse(fin_g29["ok"])
        self.assertGreaterEqual(fin_g29["counts"]["korean_left"], 1)
        self.assertTrue(any("UNVERIFIED_FILL_OVERRIDE" in p for p in fin_g29["gate_problems"]))
        self.mod(tr.FILL_MOD, {tr.FILL_NAME: plugin_bytes([group("WEAP", record("WEAP", 0x802, [sub("EDID", z("B2")), sub("FULL", z("書")), sub("DESC", z("龍"))]))], masters=["Base29.esp"])})
        sc_rt29 = tr.scan_profile(self.ctx)
        self.assertEqual(({}, False), (sc_rt29.fill_source_positions, next(p["record"]["bad_groups"] for p in sc_rt29.parsed if tr._is_generated_fill(p))))
        self.assertTrue(any("UNVERIFIED_FILL_OVERRIDE" in p for p in fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json")["gate_problems"]))

        # 3: Neon P1-2 + Opus P1-1 + Carbon P1-3: resource fill empty / $ / key-mismatch / malformed bypasses
        shutil.rmtree(self.mo2 / "mods" / tr.FILL_MOD, ignore_errors=True)
        (self.ctx.profile_dir / mt.LEARNED_FILE).write_text('{"entries": {}}', encoding="utf-8")
        self.mod("ResSrc29", {
            "MCM/Config/Demo29/config.json": '{"pages": [{"content": [{"text": "Untranslated MCM"}]}]}',
            "MCM/Config/Bad29/config.json": '{"pages": [{"content": [{"text": "Untranslated 2"}]}]}',
            "SKSE/Plugins/CommunityShaders/Themes/Dark29.json": '{"name": "Untranslated Theme", "description": "한글설명"}',
            "SKSE/Plugins/CommunityShaders/Themes/Key29.json": '{"name": "Untranslated Name"}',
            "Interface/tweenoptions/demo29.json": '{"menuName": "Untranslated Tween"}',
            "Interface/Translations/Demo29_english.txt": b"\xff\xfe" + "$D1\tUntranslated Txt\r\n".encode("utf-16-le"),
        })
        self.mod(tr.FILL_MOD, {
            "MCM/Config/Demo29/config.json": '{"pages": []}',
            "MCM/Config/Bad29/config.json": '{corrupt_json',
            "SKSE/Plugins/CommunityShaders/Themes/Dark29.json": '{"name": "$SpoofKey", "description": ""}',
            "SKSE/Plugins/CommunityShaders/Themes/Key29.json": '{"description": "翻譯"}',
            "Interface/tweenoptions/demo29.json": '{corrupt_tween',
            "Interface/Translations/Demo29_english.txt": b"\xff\xfe",
        })
        self.profile([tr.FILL_MOD, "ResSrc29"], [])
        fin_res29 = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertFalse(fin_res29["ok"])
        self.assertIn("UNVERIFIED_FILL_OVERRIDE: 9", "\n".join(fin_res29["gate_problems"]))

        # 4: Neon P1-1 + Opus P1-2 + Carbon P2-1: raw_ambig localized sibling + raw_out + omoj + 2-letter contractions + O(N) repair
        shutil.rmtree(self.mo2 / "mods" / tr.FILL_MOD, ignore_errors=True)
        self.mod("AmbSib29", {
            "AmbSib29.esp": plugin_bytes([group("ACTI", record("ACTI", 0x800, [sub("EDID", z("AS")), sub("FULL", U32(1)), sub("RNAM", z("Activate"))]))], localized=True),
            "Strings/AmbSib29_english.strings": ts.strings_file([(1, "X" * 6)]).replace(b"X" * 6, "歡mods".encode("cp950")),
            "AmbIn29.esp": plugin_bytes([group("WEAP", record("WEAP", 0x801, [sub("EDID", z("AI")), sub("FULL", "歡mods".encode("cp950") + b"\0")]))]),
        })
        self.profile(["AmbSib29"], ["AmbSib29.esp", "AmbIn29.esp"])
        sc_a29 = tr.scan_profile(self.ctx)
        self.assertFalse(any(t[1] == "Åwmods" for t in sc_a29.occurrences.get(("ambin29.esp", 0x801, "FULL", 0), ())))
        b_a29 = tr.build_cht_fill(self.ctx, {"Activate": "啟動"}, self.base / "r29_amb" / tr.FILL_NAME, scan=sc_a29)
        self.assertEqual([], b_a29["files"])
        self.assertTrue(any("corrupted localized text" in r["reason"] for r in b_a29["skipped"]["records"]))
        for raw, exp in ((b"You\xb4re welcome.", "You're welcome."), (b"We\xb4ve arrived.", "We've arrived."), (b"WE\xb4LL SEE.", "WE'LL SEE."), (b"I\xb4LL GO.", "I'LL GO.")):
            self.assertEqual(exp, tr.decode_text(raw), raw)
        self.assertEqual(("WE'LL SEE.", "I'LL GO.", "DON'T TOUCH", "YOU're", "Don's touch"), (
            tr.repair_mojibake_text("WE尊L SEE."), tr.repair_mojibake_text("I尊L GO."), tr.repair_mojibake_text("DON幅 TOUCH"),
            tr.repair_mojibake_text("YOU愉e"), tr.repair_mojibake_text("Don抯 touch")))
        for keep in ("HUD幅", "DLC幅", "MOD幅", "TrueHUD尋", "UI悲", "I悲劇"):
            self.assertEqual((keep, False), (tr.repair_mojibake_text(keep), tr.is_mojibake_text(keep)), keep)
        self.assertTrue(tr._ambig_cp950("可悲".encode("cp950")))
        t_rep0 = time.monotonic()
        self.assertFalse(tr.is_mojibake_text("繁體中文長文本測試" * 18700))
        self.assertEqual(("A" * 50 + "幅") * 8000, tr.repair_mojibake_text(("A" * 50 + "幅") * 8000))
        self.assertEqual("DON'T " * 20000, tr.repair_mojibake_text("DON幅 " * 20000))
        self.assertLess(time.monotonic() - t_rep0, 1.0)

        # 5: Neon P1-3 + Carbon P2-2 + P3s (UTF-8 laundering, scan= pass-through, malformed QuickLootIE, case receipt, CP1251/CP950/GBK)
        self.mod("Laun29", {
            "Laun29.esp": plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("L0")), sub("FULL", "鐵劍??".encode("cp950"))])
                                                      + record("WEAP", 0x801, [sub("EDID", z("L1")), sub("FULL", "歡mod".encode("cp950"))]))]),
            "LocLaun29.esp": plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("LL0")), sub("FULL", U32(1))])
                                                       + record("WEAP", 0x801, [sub("EDID", z("LL1")), sub("FULL", U32(2))]))], localized=True),
            "Strings/LocLaun29_english.strings": ts.strings_file([(1, "X" * 6), (2, "YYY")]).replace(b"X" * 6, "鐵劍??".encode("cp950")).replace(b"YYY", b"1\x962"),
        })
        self.mod(tr.FILL_MOD, {
            tr.FILL_NAME: plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("L0")), sub("FULL", z("鐵劍??"))])
                                                      + record("WEAP", 0x801, [sub("EDID", z("L1")), sub("FULL", z("Åwmod"))]))], masters=["Laun29.esp"]),
            "Strings/LocLaun29_english.strings": ts.strings_file([(1, "鐵劍??"), (2, "1\u20132")]),
        })
        self.profile([tr.FILL_MOD, "Laun29"], ["Laun29.esp", "LocLaun29.esp", tr.FILL_NAME])
        fin_l29 = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertFalse(fin_l29["ok"])
        self.assertEqual(3, fin_l29["counts"]["mojibake_left"])
        self.assertIn("UNVERIFIED_FILL_OVERRIDE: 3", "\n".join(fin_l29["gate_problems"]))

        shutil.rmtree(self.mo2 / "mods" / tr.FILL_MOD, ignore_errors=True)
        self.mod("Sc29", {"Sc29.esp": plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("S0")), sub("FULL", z("Iron Sword"))]))])})
        self.mod(tr.FILL_MOD, {tr.FILL_NAME: plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("S0")), sub("FULL", z("未驗證假譯"))]))], masters=["Sc29.esp"])})
        self.profile([tr.FILL_MOD, "Sc29"], ["Sc29.esp", tr.FILL_NAME])
        fin_sc29 = fs.verify_final_winners(self.ctx, scan=tr.scan_profile(self.ctx), allowlist_path=self.base / "none.json", glyphs=None)
        self.assertFalse(fin_sc29["ok"])
        self.assertTrue(any("UNVERIFIED_FILL_OVERRIDE" in p for p in fin_sc29["gate_problems"]))

        sc_ql = SimpleNamespace(parsed=[], winners={"interface/translations/quicklootie_english.txt": ("M", SimpleNamespace(name="QuickLootIE_english.txt", read_bytes=lambda: b"\xff\xfe\x00"))}, providers={})
        self.assertEqual([], tr._resource_fills(sc_ql, {}))
        (rc_d := self.base / "rc29").mkdir(exist_ok=True)
        fp29 = rc_d / tr.FILL_NAME
        fp29.write_bytes(plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("W")), sub("FULL", z("鐵劍"))]))], masters=["A.esp"]))
        (rc_d / tr.SOURCE_RECEIPT_NAME).write_text(json.dumps({"schema": tr.SOURCE_RECEIPT_SCHEMA, "fills": {tr.FILL_NAME.lower(): {"sha256": tr.hash_file(fp29), "entries": [["A.esp", "a.esp", 0x800, "FULL", 0, "Iron Sword", "鐵劍"]]}}}), encoding="utf-8")
        sc_rc29 = SimpleNamespace(parsed=[{"name": "A.esp", "mod": "A", "path": rc_d / "A.esp", "record": {"masters": [], "records": {("a.esp", 0x800)}, "rtypes": {}, "parents": {}}},
                                          {"name": tr.FILL_NAME, "mod": tr.FILL_MOD, "path": fp29, "record": tr.read_plugin_text(fp29, all_groups=True)}])
        self.assertIn(("a.esp", "a.esp", 0x800, "FULL", 0), tr._read_source_receipts(sc_rc29)[0])
        self.assertEqual(("ЁКАЛ", "例證", "灰刃"), (tr.decode_text("ЁКАЛ".encode("cp1251")), tr.decode_text("例證".encode("cp950")), tr.decode_text("灰刃".encode("gbk"))))

    def test_round30_r29_adversarial_regressions(self):
        # 1: Neon P1-1 + Carbon P1-1: forged localized=True fill ESP rejected
        self.mod("LocF30", {"LocF30.esp": plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("W0")), sub("FULL", z("Iron Sword"))]))])})
        fill_loc = self.mo2 / "mods" / tr.FILL_MOD / tr.FILL_NAME
        self.mod(tr.FILL_MOD, {tr.FILL_NAME: plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("W0")), sub("FULL", U32(999))]))], masters=["LocF30.esp"], localized=True)})
        (self.mo2 / "mods" / tr.FILL_MOD / tr.SOURCE_RECEIPT_NAME).write_text(json.dumps({
            "schema": tr.SOURCE_RECEIPT_SCHEMA,
            "fills": {tr.FILL_NAME: {"sha256": tr.hash_file(fill_loc), "entries": [["LocF30.esp", "locf30.esp", 0x800, "FULL", 0, "Iron Sword", "鐵劍"]]}},
        }), encoding="utf-8")
        self.profile([tr.FILL_MOD, "LocF30"], ["LocF30.esp", tr.FILL_NAME])
        sc_lf = tr.scan_profile(self.ctx)
        self.assertEqual(({}, {}), (sc_lf.fill_source_positions, tr._read_source_receipts(sc_lf)[0]))
        fin_lf = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertFalse(fin_lf["ok"])
        self.assertTrue(any("UNVERIFIED_FILL_OVERRIDE" in p for p in fin_lf["gate_problems"]))

        # 2: Neon P1-2: shipped allowlist cannot waive _unv_target on forged skse_ui overwrite
        shutil.rmtree(self.mo2 / "mods" / tr.FILL_MOD, ignore_errors=True)
        self.mod("SkseAl30", {"SKSE/Plugins/CommunityShaders/Themes/Dark30.json": '{"name": "한글"}\n'})
        self.mod(tr.FILL_MOD, {"SKSE/Plugins/CommunityShaders/Themes/Dark30.json": '{"name": "DALC"}\n'})
        self.profile([tr.FILL_MOD, "SkseAl30"], [])
        fin_al = fs.verify_final_winners(self.ctx, scan=None, glyphs=None)
        self.assertFalse(fin_al["ok"])
        self.assertIn("UNVERIFIED_FILL_OVERRIDE: 1", "\n".join(fin_al["gate_problems"]))

        # 3: Neon P1-3 + Carbon P1-2 + Opus P3-2: GMST asset & VMAD modName bypasses vs legit unchanged TrueHUD VMAD
        shutil.rmtree(self.mo2 / "mods" / tr.FILL_MOD, ignore_errors=True)
        self.mod("Vmad30", {
            "TrueHUD30.esp": plugin_bytes([
                group("QUST", record("QUST", 0x800, [sub("EDID", z("Q0")), sub("VMAD", vmad("True HUD")), sub("FULL", z("True HUD Quest"))])),
                group("GMST", record("GMST", 0x801, [sub("EDID", z("sText30")), sub("DATA", z("Hello World"))])),
            ]),
            "MCM/Config/TrueHUD30/config.json": '{"modName": "True HUD", "displayName": "真實介面"}',
        })
        self.profile(["Vmad30"], ["TrueHUD30.esp"])
        d_vm = {"True HUD Quest": "真實任務", "Hello World": "哈囉世界"}
        (self.ctx.profile_dir / mt.LEARNED_FILE).write_text(json.dumps({"entries": d_vm}, ensure_ascii=False), encoding="utf-8")
        self.install(self.fill(d_vm, "r30_vm_ok"), ["Vmad30"], ["TrueHUD30.esp"])
        self.assertTrue(fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)["ok"])
        self.mod(tr.FILL_MOD, {
            tr.FILL_NAME: plugin_bytes([
                group("QUST", record("QUST", 0x800, [sub("EDID", z("Q0")), sub("VMAD", vmad("한글 해킹")), sub("FULL", z("真實任務"))])),
                group("GMST", record("GMST", 0x801, [sub("EDID", z("sText30")), sub("DATA", z("textures/hack.dds"))])),
            ], masters=["TrueHUD30.esp"]),
        })
        fin_vm1 = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertFalse(fin_vm1["ok"])
        self.assertGreaterEqual(fin_vm1["counts"]["korean_left"], 1)
        self.assertIn("UNVERIFIED_FILL_OVERRIDE: 2", "\n".join(fin_vm1["gate_problems"]))
        self.mod(tr.FILL_MOD, {
            tr.FILL_NAME: plugin_bytes([
                group("QUST", record("QUST", 0x800, [sub("EDID", z("Q0")), sub("VMAD", vmad("SpoofMod")), sub("FULL", z("真實任務"))])),
                group("GMST", record("GMST", 0x801, [sub("EDID", z("sText30")), sub("DATA", z("textures/hack.dds"))])),
            ], masters=["TrueHUD30.esp"]),
            "MCM/Config/Spoof30/config.json": '{"modName": "SpoofMod"}',
        })
        fin_vm2 = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertFalse(fin_vm2["ok"])
        self.assertTrue(any("UNVERIFIED_FILL_OVERRIDE" in p for p in fin_vm2["gate_problems"]))

        # 4: Neon P1-4 + Opus P3-3: non-ASCII upper in repair_mojibake_text & linear _MOJI_CJK
        self.assertEqual("AAAA WE尊É", tr.repair_mojibake_text("AAAA WE尊É"))
        t0_mj = time.monotonic()
        self.assertEqual("a" * 100000 + "é", tr.repair_mojibake_text("a" * 100000 + "é"))
        self.assertLess(time.monotonic() - t0_mj, 0.25)

        # 5: Carbon P1-3: duplicate-key shadowing in translation_txt and mcm_config
        shutil.rmtree(self.mo2 / "mods" / tr.FILL_MOD, ignore_errors=True)
        self.mod("Dup30", {
            "Interface/Translations/Dup30_english.txt": b"\xff\xfe" + "$D1\tUntranslated\r\n".encode("utf-16-le"),
            "MCM/Config/Dup30/config.json": '{"pages": [{"content": [{"text": "Untranslated"}]}]}',
        })
        (self.ctx.profile_dir / mt.LEARNED_FILE).write_text(json.dumps({"entries": {"Untranslated": "啟動"}}, ensure_ascii=False), encoding="utf-8")
        for txt_body, mcm_body in (
            ("$D1\t한글 해킹\r\n$D1\t啟動\r\n", '{"pages": [{"content": [{"text": "한글 해킹", "text": "啟動"}]}]}'),
            ("$D1\t啟動\r\n$D1\t한글 해킹\r\n", '{"pages": [{"content": [{"text": "啟動", "text": "한글 해킹"}]}]}'),
        ):
            self.mod(tr.FILL_MOD, {
                "Interface/Translations/Dup30_english.txt": b"\xff\xfe" + txt_body.encode("utf-16-le"),
                "MCM/Config/Dup30/config.json": mcm_body,
            })
            self.profile([tr.FILL_MOD, "Dup30"], [])
            fin_dup = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
            self.assertFalse(fin_dup["ok"])
            self.assertEqual(2, fin_dup["counts"]["korean_left"])
            self.assertTrue(any("UNVERIFIED_FILL_OVERRIDE" in p for p in fin_dup["gate_problems"]))
        self.mod("Dup30", {"Interface/Translations/Dup30_english.txt": b"\xff\xfe" + "$D1\tUntranslated\r\n$D1\tUntranslated\r\n".encode("utf-16-le"), "MCM/Config/Dup30/config.json": '{"pages": [{"content": [{"text": "Untranslated"}]}]}'})
        self.mod(tr.FILL_MOD, {"Interface/Translations/Dup30_english.txt": b"\xff\xfe" + "$D1\t啟動\r\n$D1\t啟動\r\n".encode("utf-16-le"), "MCM/Config/Dup30/config.json": '{"pages": [{"content": [{"text": "啟動"}]}]}'})
        self.assertTrue(fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)["ok"])

        # 6: Neon P2-1 + Neon P2-2: _CP1252_PAIR & _ambig_cp950
        for keep_cp in ("HUD幅", "DLC幅", "MOD幅", "I幅"):
            raw_cp = keep_cp.encode("cp950")
            self.assertEqual((keep_cp, True), (tr.decode_text(raw_cp), tr._ambig_cp950(raw_cp)), keep_cp)
        self.assertTrue(tr._ambig_cp950(b"It\xb4s " + "歡mod".encode("cp950")))
        for raw_c, exp_c in ((b"DON\xb4T", "DON'T"), (b"don\xb4t", "don't"), (b"Don\xb4t", "Don't"), (b"I\xb4m", "I'm"), (b"I\xb4LL", "I'LL")):
            self.assertEqual(exp_c, tr.decode_text(raw_c), raw_c)

        # 7: Neon P2-3 + Opus P2-1: skse_ui / tween_json mutating "$OrigKey" -> "$HijackedKey" or ""
        shutil.rmtree(self.mo2 / "mods" / tr.FILL_MOD, ignore_errors=True)
        self.mod("Dol30", {
            "Interface/Translations/Dol30_english.txt": b"\xff\xfe" + "$OrigKey\t已註冊\r\n$KeepMe\t保留\r\n$TweenKey\t選單\r\n".encode("utf-16-le"),
            "SKSE/Plugins/CommunityShaders/Themes/T30.json": '{"name": "$OrigKey", "displayName": "$KeepMe", "description": "Hello"}\n',
            "Interface/tweenoptions/d30.json": '{"menuName": "$TweenKey", "top": "Up"}\n',
        })
        (self.ctx.profile_dir / mt.LEARNED_FILE).write_text(json.dumps({"entries": {"Hello": "哈囉", "Up": "上"}}, ensure_ascii=False), encoding="utf-8")
        self.mod(tr.FILL_MOD, {
            "SKSE/Plugins/CommunityShaders/Themes/T30.json": '{"name": "$HijackedKey", "displayName": "", "description": "哈囉"}\n',
            "Interface/tweenoptions/d30.json": '{"menuName": "", "top": "上"}\n',
        })
        self.profile([tr.FILL_MOD, "Dol30"], [])
        fin_dol = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertFalse(fin_dol["ok"])
        self.assertIn("UNVERIFIED_FILL_OVERRIDE: 3", "\n".join(fin_dol["gate_problems"]))
        self.mod(tr.FILL_MOD, {"SKSE/Plugins/CommunityShaders/Themes/T30.json": '{"name": "$OrigKey", "displayName": "$KeepMe", "description": "哈囉"}\n', "Interface/tweenoptions/d30.json": '{"menuName": "$TweenKey", "top": "上"}\n'})
        self.assertTrue(fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)["ok"])

        # 8: Carbon P2-1: strict GRUP nesting validation in read_plugin_text(all_groups=True)
        gp = self.base / "grup30.esp"
        gp.write_bytes(plugin_bytes([
            group(b"DIAL", record("DIAL", 0x800, [sub("EDID", z("D0"))]) + group(U32(0x800), record("INFO", 0x801, []), 7)),
            group(b"CELL", record("CELL", 0x802, []) + group(U32(0x802), group(U32(0x802), record("REFR", 0x803, []), 8), 6)),
        ]))
        self.assertFalse(tr.read_plugin_text(gp, all_groups=True)["bad_groups"])
        for bad_body in (
            group(b"WEAP", group(b"WEAP", record("WEAP", 0x800, []), 2)),
            group(b"DIAL", record("INFO", 0x801, [])),
            group(b"WRLD", record("CELL", 0x802, [])),
            group(b"CELL", group(U32(0x802), group(U32(0x999), record("REFR", 0x803, []), 8), 6)),
        ):
            gp.write_bytes(plugin_bytes([bad_body]))
            self.assertTrue(tr.read_plugin_text(gp, all_groups=True)["bad_groups"])

        # 9: Carbon P2-2: scan=scan_profile on _SOURCE_SIMPLIFIED_HINTS & japanese_left on *_chinese.txt
        shutil.rmtree(self.mo2 / "mods" / tr.FILL_MOD, ignore_errors=True)
        self.mod("Hint30", {
            "Hint30.esp": plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("H0")), sub("FULL", "筑波劍".encode("gbk") + b"\0")]))]),
            "Interface/Translations/Hint30_chinese.txt": b"\xff\xfe" + "$K1\tあいう\r\n".encode("utf-16-le"),
        })
        self.profile(["Hint30"], ["Hint30.esp"])
        (self.ctx.profile_dir / mt.LEARNED_FILE).write_text('{"entries": {}}', encoding="utf-8")
        self.install(self.fill({}, "r30_h"), ["Hint30"], ["Hint30.esp"])
        fin_h30 = fs.verify_final_winners(self.ctx, scan=tr.scan_profile(self.ctx), allowlist_path=self.base / "none.json", glyphs=None)
        self.assertTrue(fin_h30["ok"])
        fin_ja = fs.verify_final_winners(self.ctx, language="chinese", allowlist_path=self.base / "none.json", glyphs=None)
        self.assertFalse(fin_ja["ok"])
        self.assertGreaterEqual(fin_ja["counts"]["japanese_left"], 1)
        self.assertTrue(any("KANA_LEFT" in p for p in fin_ja["gate_problems"]))

        # 10 & 11: Carbon P2-3 + Neon P3-1: corrupt resource skips & _decoded_copy skips raw_ambig
        sc_r30 = SimpleNamespace(parsed=[{"name": "Loc30.esp", "record": {"localized": True}}], providers={}, winners={
            "strings/loc30_english.strings": ("M30", SimpleNamespace(name="Loc30_english.strings", read_bytes=lambda: b"BAD")),
            "interface/translations/loc30_english.txt": ("M30", SimpleNamespace(name="Loc30_english.txt", read_bytes=lambda: (_ for _ in ()).throw(OSError("io")))),
        })
        self.assertEqual([], tr._resource_fills(sc_r30, {}))
        self.mod("AmbCopy30A", {"Copy30.esp": plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("C0")), sub("FULL", z("Iron Sword"))]))])})
        self.mod("AmbCopy30B", {"Copy30.esp": plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("C0")), sub("FULL", "歡mods".encode("cp950") + b"\0")]))])})
        self.profile(["AmbCopy30B", "AmbCopy30A"], ["Copy30.esp"])
        cp30 = tr.plugin_copies(tr.scan_profile(self.ctx))["copy30.esp"]
        self.assertEqual({}, tr._decoded_copy(tr.scan_profile(self.ctx), next(c for c in cp30 if c["mod"] == "AmbCopy30B"))["texts"])

        # 12: Opus P3-1: tampered FILL_MOD Strings/<active_loc>_english.strings (corrupt, dropped SID, extra SID, unverified mutation)
        shutil.rmtree(self.mo2 / "mods" / tr.FILL_MOD, ignore_errors=True)
        self.mod("Str30", {
            "Str30.esp": plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("S0")), sub("FULL", U32(1))]))], localized=True),
            "Strings/Str30_english.strings": ts.strings_file([(1, "Iron Sword"), (2, "Unused Line")]),
        })
        self.profile(["Str30"], ["Str30.esp"])
        (self.ctx.profile_dir / mt.LEARNED_FILE).write_text(json.dumps({"entries": {"Iron Sword": "鐵劍", "Unused Line": "未使用行"}}, ensure_ascii=False), encoding="utf-8")
        self.install(self.fill({"Iron Sword": "鐵劍", "Unused Line": "未使用行"}, "r30_str_ok"), ["Str30"], ["Str30.esp"])
        self.assertTrue(fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)["ok"])
        for blob in (b"\x00\x01", ts.strings_file([(1, "鐵劍")]), ts.strings_file([(1, "鐵劍"), (2, "Unused Line"), (99, "한글 해킹")]), ts.strings_file([(1, "鐵劍"), (2, "未驗證偷改")])):
            self.mod(tr.FILL_MOD, {"Strings/Str30_english.strings": blob})
            self.profile([tr.FILL_MOD, "Str30"], ["Str30.esp"])
            fin_st = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
            self.assertFalse(fin_st["ok"])
            self.assertTrue(any("UNVERIFIED_FILL_OVERRIDE" in p for p in fin_st["gate_problems"]))
            if b"\xed\x95\x9c" in blob: self.assertGreaterEqual(fin_st["counts"]["korean_left"], 1)

    def test_round31_r30_adversarial_regressions(self):
        import time

        def clear_fill():
            shutil.rmtree(self.mo2 / "mods" / tr.FILL_MOD, ignore_errors=True)
            (self.ctx.profile_dir / mt.LEARNED_FILE).unlink(missing_ok=True)
        def raw_strings(entries):
            d, body = b"", b""
            for sid, bval in entries:
                d, body = d + struct.pack("<II", sid, len(body)), body + (bval if isinstance(bval, bytes) else bval.encode("utf-8")) + b"\0"
            return struct.pack("<II", len(entries), len(body)) + d + body

        # 1: Opus P1-1 + Neon P1-2 + Neon P3-2: duplicate-key translation_txt & non-fill mcm_config duplicate JSON key
        clear_fill()
        mcm_dup_in = b'{"pages":[{"content":[{"text":"Alpha","text":"Beta"},{"text":"Alpha"}]}]}'
        self.mod("Dup31", {
            "Interface/Translations/Dup31_english.txt": ("\ufeff$DUP\tFirst\r\n$DUP\tSecond\r\n").encode("utf-16-le"),
            "MCM/Config/Dup31/config.json": mcm_dup_in,
        })
        self.profile(["Dup31"], [])
        sc1 = tr.scan_profile(self.ctx)
        self.assertTrue({"First", "Second", "Alpha", "Beta"} <= {g["text"] for g in sc1.gaps})
        d_dup = {"First": "第一", "Second": "第二", "Alpha": "阿爾法", "Beta": "貝塔"}
        res1 = self.fill(d_dup, "r31_dup_ok")
        mcm_r = next(r for r in res1["resource_files"] if r["relative"].casefold() == "mcm/config/dup31/config.json")
        self.assertEqual(2, mcm_r["strings"])
        mcm_out = Path(mcm_r["path"]).read_text("utf-8")
        self.assertEqual((1, 1), (mcm_out.count("貝塔"), mcm_out.count("阿爾法")))
        tx_ok = Path(next(r["path"] for r in res1["resource_files"] if r["relative"].casefold() == "interface/translations/dup31_english.txt")).read_bytes()
        self.install(res1, ["Dup31"], [])
        (self.ctx.profile_dir / mt.LEARNED_FILE).write_text(json.dumps({"entries": d_dup}, ensure_ascii=False), encoding="utf-8")
        self.assertTrue(fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)["ok"])
        clear_fill()
        self.mod(tr.FILL_MOD, {
            "Interface/Translations/Dup31_english.txt": ("\ufeff$DUP\t第一竄改\r\n$DUP\t第二\r\n").encode("utf-16-le"),
            "MCM/Config/Dup31/config.json": mcm_out.encode("utf-8"),
        })
        self.profile([tr.FILL_MOD, "Dup31"], [])
        st_tx = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertFalse(st_tx["ok"])
        self.assertTrue(any("UNVERIFIED_FILL_OVERRIDE" in p for p in st_tx["gate_problems"]))
        clear_fill()
        self.mod(tr.FILL_MOD, {
            "Interface/Translations/Dup31_english.txt": tx_ok,
            "MCM/Config/Dup31/config.json": '{"pages":[{"content":[{"text":"貝塔","text":"竄改"},{"text":"阿爾法"}]}]}'.encode("utf-8"),
        })
        self.profile([tr.FILL_MOD, "Dup31"], [])
        st_mcm = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertFalse(st_mcm["ok"])
        self.assertTrue(any("UNVERIFIED_FILL_OVERRIDE" in p for p in st_mcm["gate_problems"]))

        # 2: Neon P1-1 + Fix B: corrupt non-UTF-8 raw bytes vs clean CP950 punct & laundered FILL_MOD
        for raw in (b"\xe4\xb8", b"Test \xe4\xb8", b"\xaa\xbb", b"1\x962 " + "歡mod".encode("cp950"), b"\xe2\x80"):
            self.assertTrue(tr._raw_untrusted(raw), repr(raw))
        self.assertFalse(tr._raw_untrusted(b"\xa1\x4b\xa1\x4b"))
        clear_fill()
        self.mod("Raw31", {
            "Raw31.esp": plugin_bytes([group("WEAP",
                record("WEAP", 0x800, [sub("EDID", z("RW0")), sub("FULL", b"Test \xe4\xb8\0")]) +
                record("WEAP", 0x801, [sub("EDID", z("RW1")), sub("FULL", z("Iron Sword"))]))]),
            "RawLoc31.esp": plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("RL0")), sub("FULL", U32(1))]))], localized=True),
            "Strings/RawLoc31_english.strings": raw_strings([(1, b"\xaa\xbb")]),
        })
        self.profile(["Raw31"], ["Raw31.esp", "RawLoc31.esp"])
        st_raw = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertFalse(st_raw["ok"])
        self.assertGreaterEqual(st_raw["counts"]["mojibake_left"], 2)
        res_raw = self.fill({"Iron Sword": "鐵劍"}, "r31_raw_launder")
        self.install(res_raw, ["Raw31"], ["Raw31.esp", "RawLoc31.esp"])
        fill_esp = Path(res_raw["files"][0]["path"]).name
        (self.ctx.profile_dir / mt.LEARNED_FILE).write_text(json.dumps({"entries": {"Iron Sword": "鐵劍"}}, ensure_ascii=False), encoding="utf-8")
        self.mod(tr.FILL_MOD, {
            fill_esp: plugin_bytes([group("WEAP",
                record("WEAP", 0x800, [sub("EDID", z("RW0")), sub("FULL", tr.decode_text(b"Test \xe4\xb8").encode("utf-8") + b"\0")]) +
                record("WEAP", 0x801, [sub("EDID", z("RW1")), sub("FULL", "鐵劍".encode("utf-8") + b"\0")]))], masters=["Raw31.esp"]),
            "Strings/RawLoc31_english.strings": raw_strings([(1, tr.decode_text(b"\xaa\xbb").encode("utf-8"))]),
        })
        self.profile([tr.FILL_MOD, "Raw31"], ["Raw31.esp", "RawLoc31.esp", fill_esp])
        st_laund = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertFalse(st_laund["ok"])
        self.assertTrue(any("UNVERIFIED_FILL_OVERRIDE" in p for p in st_laund["gate_problems"]))
        self.assertTrue(any("MOJIBAKE_LEFT" in p for p in st_laund["gate_problems"]))

        # 3: Opus P2-1 + Neon P1-3 + nested/no-op .pex: Scripts/*.pex pex_notifications
        def mk_pex(strs):
            body = b"".join(struct.pack(">H", len(b := s.encode("utf-8"))) + b for s in strs)
            return tr._PEX_MAGIC + b"\x03\x09\x00\x00" + b"\x00" * 8 + b"\x00\x00" * 3 + struct.pack(">H", len(strs)) + body + b"\x00\x00"
        clear_fill()
        orig_pex = mk_pex(["pdgaxp_playerscript", "PDGAXP Initialised!"])
        self.mod("Pex31", {"Scripts/pdgaxp_playerscript.pex": orig_pex})
        self.profile(["Pex31"], [])
        d_pex = {"PDGAXP Initialised!": "PDGAXP 已初始化！"}
        res_pex = self.fill(d_pex, "r31_pex_ok")
        pex_r = next(r for r in res_pex["resource_files"] if r["relative"].casefold() == "scripts/pdgaxp_playerscript.pex")
        good_pex = Path(pex_r["path"]).read_bytes()
        self.install(res_pex, ["Pex31"], [])
        (self.ctx.profile_dir / mt.LEARNED_FILE).write_text(json.dumps({"entries": d_pex}, ensure_ascii=False), encoding="utf-8")
        self.assertTrue(fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)["ok"])
        for pfiles in (
            {"Scripts/pdgaxp_playerscript.pex": mk_pex(["pdgaxp_playerscript", "未驗證偷改"])},
            {"Scripts/pdgaxp_playerscript.pex": good_pex, "Scripts/evil.pex": mk_pex(["evil", "Bad"])},
            {"Scripts/pdgaxp_playerscript.pex": good_pex, "Scripts/sub/evil.pex": mk_pex(["evil", "Nested"])},
            {"Scripts/pdgaxp_playerscript.pex": orig_pex},
        ):
            clear_fill()
            self.mod(tr.FILL_MOD, pfiles)
            self.profile([tr.FILL_MOD, "Pex31"], [])
            st_p = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
            self.assertFalse(st_p["ok"], pfiles.keys())
            self.assertTrue(any("UNVERIFIED_FILL_OVERRIDE" in p for p in st_p["gate_problems"]))

        # 4: Carbon P1-1 (QUST.VMAD $-key, empty ModName, 2-VMAD shadowing, upstream $MissingUpstreamKey) + Neon P2-3 (orphan DIAL GRUP(7))
        clear_fill()
        q1_esp = plugin_bytes([group("QUST",
            record("QUST", 0x800, [sub("EDID", z("Q1")), sub("VMAD", vmad(mod_name="$VM_KEY", pages=("General",)))]) +
            record("QUST", 0x802, [sub("EDID", z("Q3")), sub("VMAD", vmad(mod_name="", pages=("General",)))]) +
            record("QUST", 0x803, [sub("EDID", z("Q4")), sub("VMAD", vmad(mod_name="Plain Opt", pages=("General",)))]))])
        q2_esp = plugin_bytes([group("QUST", record("QUST", 0x801, [sub("EDID", z("Q2")), sub("VMAD", vmad(mod_name="M", pages=("A",))), sub("VMAD", vmad(mod_name="M", pages=("B",)))]))])
        dial_esp = plugin_bytes([group("DIAL", group(U32(0x999999), record("INFO", 0x800, [sub("NAM1", z("Orphan"))]), group_type=7))])
        self.mod("Vmad31", {
            "Vmad31.esp": q1_esp,
            "Vmad2_31.esp": q2_esp,
            "OrphanDial31.esp": dial_esp,
            "Interface/Translations/Vmad31_english.txt": "\ufeff$OTHER\tOk\r\n".encode("utf-16-le"),
        })
        p_vmad = self.mo2 / "mods" / "Vmad31" / "Vmad31.esp"
        rt_v = tr.read_plugin_text(p_vmad, all_groups=True)
        self.assertFalse(rt_v["bad_groups"])
        vm_vals = {x[1]: x[5] for x in rt_v["texts"] if x[3] == "VMAD"}
        self.assertEqual({0x800: b"$VM_KEY", 0x802: b"", 0x803: b"Plain Opt"}, vm_vals)
        self.assertTrue(tr.read_plugin_text(self.mo2 / "mods" / "Vmad31" / "Vmad2_31.esp", all_groups=True)["bad_groups"])
        self.assertTrue(tr.read_plugin_text(self.mo2 / "mods" / "Vmad31" / "OrphanDial31.esp", all_groups=True)["bad_groups"])
        self.profile(["Vmad31"], ["Vmad31.esp"])
        res_v = self.fill({"Plain Opt": "一般選項", "Ok": "好"}, "r31_vmad")
        self.install(res_v, ["Vmad31"], ["Vmad31.esp"])
        (self.ctx.profile_dir / mt.LEARNED_FILE).write_text(json.dumps({"entries": {"Plain Opt": "一般選項", "Ok": "好"}}, ensure_ascii=False), encoding="utf-8")
        st_vm_rk = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertFalse(st_vm_rk["ok"])
        self.assertIn("$VM_KEY", st_vm_rk["raw_key_samples"])
        f_vm_esp = Path(res_v["files"][0]["path"]).name
        for bad_mn in ("$MissingUpstreamKey", ""):
            self.mod(tr.FILL_MOD, {f_vm_esp: plugin_bytes([group("QUST", record("QUST", 0x803, [sub("EDID", z("Q4")), sub("VMAD", vmad(mod_name=bad_mn, pages=("General",)))]))], masters=["Vmad31.esp"])})
            self.profile([tr.FILL_MOD, "Vmad31"], ["Vmad31.esp", f_vm_esp])
            st_vm_unv = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
            self.assertFalse(st_vm_unv["ok"], repr(bad_mn))
            self.assertTrue(any("UNVERIFIED_FILL_OVERRIDE" in p for p in st_vm_unv["gate_problems"]))

        # 5: Carbon P1-2 (GMST _ASSET_TEXT, DATA before EDID, truncated trailing subrecord, 2 DATA / 0 EDID / 2 EDID) + Fix A streaming WEAP.FULL
        self.assertTrue(tr._gmst_text(b"sMsg", b"foo.esp is cool\0", False, allow_asset=True))
        self.assertTrue(tr._gmst_text(b"sMsg", b"See readme.txt now\0", False, allow_asset=True))
        self.assertFalse(tr._gmst_text(b"sMsg", b"Skyrim.esm\0", False))
        self.assertFalse(tr._gmst_text(b"sMsg", b"readme.txt\0", False))
        gmst_dir = self.base / "gmst31"
        gmst_dir.mkdir(exist_ok=True)
        (p_bef := gmst_dir / "bef.esp").write_bytes(plugin_bytes([group("GMST", record("GMST", 0x800, [sub("DATA", z("Before Edid Text")), sub("EDID", z("sTestBefore"))]))]))
        self.assertIn(b"Before Edid Text", [t[5] for t in tr.read_plugin_text(p_bef)["texts"]])
        bad_weap = sub("EDID", z("W1")) + sub("FULL", z("Keep Preceding")) + b"\x01"
        (p_trunc := gmst_dir / "trunc.esp").write_bytes(plugin_bytes([group("WEAP", b"WEAP" + U32(len(bad_weap)) + struct.pack("<IIII", 0, 0x800, 0, 0) + bad_weap)]))
        rt_tr = tr.read_plugin_text(p_trunc)
        self.assertTrue(rt_tr["errors"])
        self.assertIn(b"Keep Preceding", [t[5] for t in rt_tr["texts"]])
        for fn, subs in (
            ("d2.esp", [sub("EDID", z("sG")), sub("DATA", z("A")), sub("DATA", z("B"))]),
            ("e0.esp", [sub("DATA", z("A"))]),
            ("e2.esp", [sub("EDID", z("sG")), sub("EDID", z("sG")), sub("DATA", z("A"))]),
        ):
            (pg := gmst_dir / fn).write_bytes(plugin_bytes([group("GMST", record("GMST", 0x800, subs))]))
            self.assertTrue(tr.read_plugin_text(pg, all_groups=True)["bad_groups"], fn)

        # 6: Neon P2-1: non-key "$한글" and "$500 Gold" across all 4 surfaces
        self.assertFalse(tr.is_translation_key("$한글"))
        self.assertFalse(tr.is_translation_key("$500 Gold"))
        self.assertTrue(tr.is_translation_key("$VALID_KEY"))
        clear_fill()
        self.mod("P21", {
            "MCM/Config/P21/config.json": b'{"pages":[{"content":[{"text":"$500 Gold"}]}]}',
            "SKSE/Plugins/CommunityShaders/Themes/t.json": b'{"displayname":"$500 Gold"}',
            "Interface/TweenOptions/P21.json": b'{"menuName":"$500 Gold"}',
            "Interface/Translations/P21_english.txt": "\ufeff$GOOD_K\t$한글\r\n$GOLD_K\t$500 Gold\r\n".encode("utf-16-le"),
        })
        self.profile(["P21"], [])
        st21 = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertFalse(st21["ok"])
        self.assertGreaterEqual(st21["counts"]["english_left"], 4)
        self.assertGreaterEqual(st21["counts"]["korean_left"], 1)

        # 7: Neon P2-2: CS Translations zh_tw.json language/locale + duplicate/swapped key hardening
        clear_fill()
        self.mod("CS31", {"SKSE/Plugins/CommunityShaders/Translations/en.json": json.dumps({"language": "English", "locale": "en_US", "greeting": "Good Morning"}).encode("utf-8")})
        self.profile(["CS31"], [])
        d_cs = {"Good Morning": "早安"}
        res_cs = self.fill(d_cs, "r31_cs_ok")
        self.install(res_cs, ["CS31"], [])
        (self.ctx.profile_dir / mt.LEARNED_FILE).write_text(json.dumps({"entries": d_cs}, ensure_ascii=False), encoding="utf-8")
        self.assertTrue(fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)["ok"])
        for cs_bad in (
            '{"language": "English", "locale": "zh_TW", "greeting": "早安"}',
            '{"language": "繁體中文", "locale": "en_US", "greeting": "早安"}',
            '{"locale": "zh_TW", "language": "繁體中文", "greeting": "早安"}',
            '{"language": "繁體中文", "language": "繁體中文", "locale": "zh_TW", "greeting": "早安"}',
        ):
            self.mod(tr.FILL_MOD, {"SKSE/Plugins/CommunityShaders/Translations/zh_tw.json": cs_bad.encode("utf-8")})
            st_cs = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
            self.assertFalse(st_cs["ok"], cs_bad)
            self.assertTrue(any("UNVERIFIED_FILL_OVERRIDE" in p for p in st_cs["gate_problems"]))

        # 8: Carbon P2-1 (clean non-CJK repair "100%" & inline heal "HUD") + P3 regressions
        self.assertTrue(tr._clean_repaired_text("100%"))
        self.assertTrue(tr._clean_repaired_text("HUD"))
        self.assertFalse(tr._clean_repaired_text("hello"))
        self.assertFalse(tr._clean_repaired_text("ààà"))
        self.assertFalse(tr._clean_repaired_text("Don愒"))
        self.assertTrue(tr._clean_target_ok(("OTHER", "100%"), "100%", {}, "plugin_text"))
        self.assertTrue(tr._clean_target_ok(("EN", "HUD"), "HUD", {}, "plugin_text"))
        clear_fill()
        loc_esp_b = plugin_bytes([group("ENCH", record("ENCH", 0x800, [sub("EDID", z("LP0")), sub("FULL", U32(1))]))], localized=True)
        inl_base_b = plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("IH0")), sub("FULL", z("HUD"))]))])
        inl_corrupt_b = plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("IH0")), sub("FULL", b"HUD\xe4\xb8\0")]))], masters=["InlineBase31.esp"])
        self.mod("HealBase31", {"InlineBase31.esp": inl_base_b})
        self.mod("Heal31", {"LocPct31.esp": loc_esp_b, "Strings/LocPct31_english.strings": ts.strings_file([(1, "100% ààà")]), "InlineCorrupt31.esp": inl_corrupt_b})
        self.profile(["Heal31", "HealBase31"], ["InlineBase31.esp", "InlineCorrupt31.esp", "LocPct31.esp"])
        rep_str_data, rep_str_map = tr.repair_corrupted_strings(raw_strings([(1, b"\xe4\xb8")]), "strings", {}, {}, {1: b"100%"})
        self.assertEqual("100%", rep_str_map[1])
        self.assertEqual({1: b"100%"}, tr.parse_strings(rep_str_data, "strings"))
        sc_h = tr.scan_profile(self.ctx)
        loc_p = next(p for p in sc_h.parsed if p["name"] == "LocPct31.esp")
        f_one = tr._fill_one(loc_p, [], sc_h.record_winners, localized_lookup=lambda *a: ("100% ààà".encode("utf-8"), "STRINGS"), repair_lookup=lambda *a: "100%", force=[("locpct31.esp", 0x800)])
        self.assertEqual(1, f_one["records"])
        self.assertEqual(("100% ààà", "100%"), f_one["validated_targets"][("locpct31.esp", 0x800, "FULL", 0)])
        self.profile(["Heal31", "HealBase31"], ["InlineBase31.esp", "InlineCorrupt31.esp"])
        res_inl = self.fill({"unrelated": "無關"}, "r31_inl_heal")
        self.install(res_inl, ["Heal31", "HealBase31"], ["InlineBase31.esp", "InlineCorrupt31.esp"])
        self.assertTrue(fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)["ok"])

        # Opus P3-1 + Neon P3-1 + Carbon P3-1
        for raw_p3, exp_p3 in (
            (b"<Alias=A>\xb4s sword and <Alias=B>\xb4s shield", "<Alias=A>'s sword and <Alias=B>'s shield"),
            (b"Ale \xb4n Tale and Mead \xb4n Bread", "Ale 'n Tale and Mead 'n Bread"),
            (b"WE\xb4RE GONE, \xb4CAUSE WE\xb4RE RICH", "WE'RE GONE, 'CAUSE WE'RE RICH"),
        ):
            self.assertEqual(exp_p3, tr.decode_text(raw_p3))
            self.assertFalse(tr._raw_untrusted(raw_p3, exp_p3))
        self.assertEqual("AAAA HUD幅é", tr.repair_mojibake_text("AAAA HUD幅é"))
        t0 = time.perf_counter()
        self.assertEqual(("A" * 50 + "幅") * 8000, tr.repair_mojibake_text(("A" * 50 + "幅") * 8000))
        self.assertLess(time.perf_counter() - t0, 0.5)
        t1 = time.perf_counter()
        self.assertIsNone(tr._CE_VALUE.fullmatch("</x>" * 10000 + "<"))
        self.assertLess(time.perf_counter() - t1, 0.2)

        # Neon P3-3: generate_cht_fill rejects a localized=True fill plugin at modops.py:3212
        clear_fill()
        self.mod("FillHdr31", {"FillHdr31.esp": plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("FH0")), sub("FULL", z("Iron Sword"))]))])})
        self.profile(["FillHdr31"], ["FillHdr31.esp"])
        (self.ctx.profile_dir / "loadorder.txt").write_text("FillHdr31.esp\n", encoding="utf-8")
        (self.ctx.profile_dir / mt.LEARNED_FILE).write_text(json.dumps({"entries": {"Iron Sword": "鐵劍"}}, ensure_ascii=False), encoding="utf-8")
        orig_hdr = tr.plugin_header
        def bad_loc_hdr(path):
            h = orig_hdr(path)
            return {**h, "localized": True} if Path(path).name.casefold().startswith(Path(tr.FILL_NAME).stem.casefold()) else h
        with mock.patch.object(tr, "plugin_header", side_effect=bad_loc_hdr):
            with self.assertRaisesRegex(modops.ModopsError, "invalid flags or inactive masters"):
                modops.generate_cht_fill(self.ctx)

    def test_round32_r31_adversarial_regressions(self):
        def clear_fill():
            shutil.rmtree(self.mo2 / "mods" / tr.FILL_MOD, ignore_errors=True)
            (self.ctx.profile_dir / mt.LEARNED_FILE).unlink(missing_ok=True)
        def raw_strings(entries):
            d, body = b"", b""
            for sid, bval in entries:
                d, body = d + struct.pack("<II", sid, len(body)), body + (bval if isinstance(bval, bytes) else bval.encode("utf-8")) + b"\0"
            return struct.pack("<II", len(entries), len(body)) + d + body
        def mk_pex(strs):
            body = b"".join(struct.pack(">H", len(b := s.encode("utf-8"))) + b for s in strs)
            return tr._PEX_MAGIC + b"\x03\x09\x00\x00" + b"\x00" * 8 + b"\x00\x00" * 3 + struct.pack(">H", len(strs)) + body + b"\x00\x00"
        def run_fs(scan=None):
            return fs.verify_final_winners(self.ctx, scan=scan, allowlist_path=self.base / "none.json", glyphs=None)

        # 1: Opus P1-1: truncated trailing UTF-8 sequence in non-UTF-8 raw bytes
        for raw in (b"Iron Sword \xe5\x81", b" - \xe5\xb7\xb2\xe5\x8f\xaf\xe4\xbd\xbf\xe7", b"Test \xe5\x81", b"Test \xe9\xad"):
            self.assertTrue(tr._raw_untrusted(raw), repr(raw))
            self.assertIsNone(tr._repair_string(1, raw, {}, {}, {}))
        self.assertFalse(tr._raw_untrusted("鐵劍".encode("utf-8")))
        self.assertFalse(tr._raw_untrusted("鐵劍".encode("cp950")))
        clear_fill()
        self.mod("Trunc32", {
            "Trunc32.esp": plugin_bytes([group("WEAP",
                record("WEAP", 0x800, [sub("EDID", z("TR0")), sub("FULL", b"Iron Sword \xe5\x81\0")]) +
                record("WEAP", 0x801, [sub("EDID", z("TR1")), sub("FULL", z("Steel Sword"))]))]),
            "TruncLoc32.esp": plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("TL0")), sub("FULL", U32(1))]))], localized=True),
            "Strings/TruncLoc32_english.strings": raw_strings([(1, b"Test \xe9\xad")]),
        })
        self.profile(["Trunc32"], ["Trunc32.esp", "TruncLoc32.esp"])
        st_tr = run_fs()
        self.assertFalse(st_tr["ok"])
        self.assertGreaterEqual(st_tr["counts"]["mojibake_left"], 2)
        b_tr = self.fill({"Steel Sword": "鋼劍"}, "r32_trunc")
        self.assertFalse(any(b"Iron Sword" in Path(f["path"]).read_bytes() for f in b_tr["files"]))
        self.assertEqual([], b_tr["resource_files"])
        f_tr_esp = Path(b_tr["files"][0]["path"]).name
        (self.ctx.profile_dir / mt.LEARNED_FILE).write_text(json.dumps({"entries": {"Steel Sword": "鋼劍"}}, ensure_ascii=False), encoding="utf-8")
        self.mod(tr.FILL_MOD, {
            f_tr_esp: plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("TR0")), sub("FULL", tr.decode_text(b"Iron Sword \xe5\x81").encode("utf-8") + b"\0")])
                                                 + record("WEAP", 0x801, [sub("EDID", z("TR1")), sub("FULL", "鋼劍".encode("utf-8") + b"\0")]))], masters=["Trunc32.esp"]),
            "Strings/TruncLoc32_english.strings": ts.strings_file([(1, "Test 欖")]),
        })
        self.profile([tr.FILL_MOD, "Trunc32"], ["Trunc32.esp", "TruncLoc32.esp", f_tr_esp])
        st_tr_laund = run_fs()
        self.assertFalse(st_tr_laund["ok"])
        self.assertTrue(any("UNVERIFIED_FILL_OVERRIDE" in p for p in st_tr_laund["gate_problems"]))

        # 2: Neon P1-1 + Opus P3-1 + Neon P2-1 + Step 4b: JSON structural hardening across all surfaces
        clear_fill()
        self.mod("NonFillZh32", {"SKSE/Plugins/CommunityShaders/Translations/zh_tw.json": json.dumps({"language": "English", "locale": "en_US", "k": "早安"}).encode("utf-8")})
        self.profile(["NonFillZh32"], [])
        self.assertTrue(run_fs()["ok"])

        clear_fill()
        self.mod("Json32", {
            "MCM/Config/Json32/config.json": json.dumps({"pages": [{"content": [{"text": "Alpha", "x": 1}, {"text": ["keep"]}, {"options": ["OptA", {"text": "KeepObj"}]}]}]}).encode("utf-8"),
            "SKSE/Plugins/CommunityShaders/Themes/t32.json": json.dumps({"displayname": "Beta", "flag": True, "description": ["KeepList"]}).encode("utf-8"),
            "Interface/TweenOptions/T32.json": json.dumps({"menuName": "Gamma", "nested": {"language": "en"}}).encode("utf-8"),
            "SKSE/Plugins/CommunityShaders/Translations/en.json": json.dumps({"language": "English", "locale": "en_US", "k": "Delta"}).encode("utf-8"),
        })
        self.profile(["Json32"], [])
        d_json = {"Alpha": "阿爾法", "OptA": "選項甲", "Beta": "貝塔", "Gamma": "伽瑪", "Delta": "德爾塔"}
        res_j = self.fill(d_json, "r32_json_ok")
        self.install(res_j, ["Json32"], [])
        (self.ctx.profile_dir / mt.LEARNED_FILE).write_text(json.dumps({"entries": d_json}, ensure_ascii=False), encoding="utf-8")
        self.assertTrue(run_fs()["ok"])
        fill_dir = self.mo2 / "mods" / tr.FILL_MOD
        j_rels = {
            "mcm": "MCM/Config/Json32/config.json",
            "theme": "SKSE/Plugins/CommunityShaders/Themes/t32.json",
            "tween": "Interface/tweenoptions/T32.json",
            "cs": "SKSE/Plugins/CommunityShaders/Translations/zh_TW.json",
        }
        j_good = {k: (fill_dir / rel).read_bytes() for k, rel in j_rels.items()}
        tampers = [
            ("mcm", '{"pages":[{"content":[{"text":"阿爾法","x":1,"x":2},{"text":["keep"]},{"options":["選項甲",{"text":"KeepObj"}]}]}]}', 0),
            ("mcm", '{"pages":[{"content":[{"text":"阿爾法","x":"1"},{"text":["keep"]},{"options":["選項甲",{"text":"KeepObj"}]}]}]}', 0),
            ("mcm", '{"pages":[{"content":[{"x":1,"text":"阿爾法"},{"text":["keep"]},{"options":["選項甲",{"text":"KeepObj"}]}]}]}', 0),
            ("mcm", '{"pages":[{"content":[{"text":"阿爾法","x":1},{"text":["한글"]},{"options":["選項甲",{"text":"KeepObj"}]}]}]}', 1),
            ("mcm", '{"pages":[{"content":[{"text":"阿爾法","x":1},{"text":["keep"]},{"options":["選項甲",{"text":"한글"}]}]}]}', 1),
            ("theme", '{"displayname":"貝塔","flag":true,"flag":false,"description":["KeepList"]}', 0),
            ("theme", '{"displayname":"貝塔","flag":true,"description":["KeepList"],"evil":"한글"}', 1),
            ("theme", '{"displayname":"貝塔","flag":true,"description":["한글"]}', 1),
            ("tween", '{"menuName":"伽瑪","nested":{"language":"ko"}}', 0),
            ("cs", '{"language":"繁體中文","language":"繁體中文","locale":"zh_TW","k":"德爾塔"}', 0),
        ]
        for slot, payload, min_ko in tampers:
            for k, rel in j_rels.items(): (fill_dir / rel).write_bytes(payload.encode("utf-8") if k == slot else j_good[k])
            st = run_fs()
            self.assertFalse(st["ok"], (slot, payload))
            self.assertTrue(any("UNVERIFIED_FILL_OVERRIDE" in p for p in st["gate_problems"]), (slot, st["gate_problems"]))
            if min_ko: self.assertGreaterEqual(st["counts"]["korean_left"], min_ko, (slot, payload))
        for k, rel in j_rels.items(): (fill_dir / rel).write_bytes(j_good[k])
        orphan_theme = fill_dir / "SKSE/Plugins/CommunityShaders/Themes/orphan32.json"
        orphan_theme.write_bytes('{"x":"한글","x":"ok"}'.encode("utf-8"))
        st_orph_j = run_fs()
        self.assertFalse(st_orph_j["ok"])
        self.assertGreaterEqual(st_orph_j["counts"]["korean_left"], 1)
        orphan_theme.unlink()
        cs_en_tamper = fill_dir / "SKSE/Plugins/CommunityShaders/Translations/en.json"
        cs_en_tamper.write_bytes('{"language":"English","locale":"en_US","k":"德爾塔"}'.encode("utf-8"))
        st_csen = run_fs()
        self.assertFalse(st_csen["ok"])
        self.assertTrue(any("UNVERIFIED_FILL_OVERRIDE" in p for p in st_csen["gate_problems"]))
        cs_en_tamper.unlink()

        # 3: Neon P1-2 + Carbon P1-1 + Neon P2-3: VMAD ver 4 valid vs ver 3 / truncated / stripped
        clear_fill()
        v4_ok = vmad(mod_name="$500 Gold", pages=("General",), version=4)
        self.mod("Vmad32", {"Vmad32.esp": plugin_bytes([group("QUST", record("QUST", 0x800, [sub("EDID", z("TH0")), sub("VMAD", v4_ok)]))])})
        rt_v4 = tr.read_plugin_text(self.mo2 / "mods/Vmad32/Vmad32.esp", all_groups=True)
        self.assertFalse(rt_v4["bad_groups"])
        self.assertEqual([b"$500 Gold"], [t[5] for t in rt_v4["texts"] if t[3] == "VMAD"])
        self.profile(["Vmad32"], ["Vmad32.esp"])
        d_vm = {"$500 Gold": "500 金幣"}
        res_v32 = self.fill(d_vm, "r32_vmad4")
        self.install(res_v32, ["Vmad32"], ["Vmad32.esp"])
        (self.ctx.profile_dir / mt.LEARNED_FILE).write_text(json.dumps({"entries": d_vm}, ensure_ascii=False), encoding="utf-8")
        self.assertTrue(run_fs()["ok"])
        fill_vm = Path(res_v32["files"][0]["path"]).name
        self.mod(tr.FILL_MOD, {fill_vm: plugin_bytes([group("QUST", record("QUST", 0x800, [sub("EDID", z("TH0"))]))], masters=["Vmad32.esp"])})
        self.profile([tr.FILL_MOD, "Vmad32"], ["Vmad32.esp", fill_vm])
        st_strip = run_fs()
        self.assertFalse(st_strip["ok"])
        self.assertTrue(any("UNVERIFIED_FILL_OVERRIDE" in p for p in st_strip["gate_problems"]))
        two_scripts_trunc = struct.pack("<hhH", 5, 2, 2) + wstr("S1") + b"\x00\x00\x00" + wstr("S2")
        bad_dir = self.base / "vmad32_bad"
        bad_dir.mkdir(exist_ok=True)
        for idx_b, raw_vm in enumerate((vmad(version=3), v4_ok[:10], two_scripts_trunc)):
            (pb := bad_dir / f"b{idx_b}.esp").write_bytes(plugin_bytes([group("QUST", record("QUST", 0x800, [sub("EDID", z("B0")), sub("VMAD", raw_vm)]))]))
            self.assertTrue(tr.read_plugin_text(pb, all_groups=True)["bad_groups"], idx_b)

        # 4: Neon P1-3 + Carbon P1-2 + Carbon P2-1 + Opus P3-2: uppercase GMST, slash phrases, sub_counts, INFO NAM1 x2
        self.assertTrue(tr._gmst_text(b"SHelloMsg", b"Yes/No/Cancel\0", False))
        self.assertTrue(tr._gmst_text(b"sMsg", b"On\\Off\0", False))
        for asset in (b"Meshes/actors/a.nif\0", b"hud.swf\0", b"C:\\Users\\a.txt\0"):
            self.assertFalse(tr._gmst_text(b"sPath", asset, False), asset)
        gm_dir = self.base / "gm32"
        gm_dir.mkdir(exist_ok=True)
        for fn, subs in (
            ("g_nodata.esp", [sub("EDID", z("sEmpty"))]),
            ("g_fspeed.esp", [sub("EDID", z("fSpeed")), sub("DATA", z("NotS"))]),
            ("g_intl.esp", [sub("EDID", b"sgfwlive\0"), sub("DATA", z("Live"))]),
        ):
            (pg := gm_dir / fn).write_bytes(plugin_bytes([group("GMST", record("GMST", 0x800, subs))]))
            self.assertTrue(tr.read_plugin_text(pg, all_groups=True)["bad_groups"], fn)

        clear_fill()
        self.mod("SubCnt32", {
            "W32.esp": plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("W0")), sub("FULL", z("Iron Sword"))]))]),
            "Dial32.esp": plugin_bytes([
                group("DIAL", record("DIAL", 0x800, [sub("EDID", z("D0")), sub("FULL", z("Topic"))]) +
                      group(U32(0x800), record("INFO", 0x801, [sub("EDID", z("I0")), sub("NAM1", z("Hello")), sub("NAM1", z("Goodbye"))]), group_type=7))]),
        })
        self.profile(["SubCnt32"], ["W32.esp", "Dial32.esp"])
        d_sub = {"Iron Sword": "鐵劍", "Topic": "主題", "Hello": "你好", "Goodbye": "再見"}
        res_sub = self.fill(d_sub, "r32_sub")
        self.install(res_sub, ["SubCnt32"], ["W32.esp", "Dial32.esp"])
        (self.ctx.profile_dir / mt.LEARNED_FILE).write_text(json.dumps({"entries": d_sub}, ensure_ascii=False), encoding="utf-8")
        self.assertTrue(run_fs()["ok"])
        f_w = next(Path(f["path"]).name for f in res_sub["files"] if f["source"] == "W32.esp")
        f_d = next(Path(f["path"]).name for f in res_sub["files"] if f["source"] == "Dial32.esp")
        self.mod(tr.FILL_MOD, {
            f_w: plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("W0")), sub("FULL", z("鐵劍")), sub("FULL", b"\0")]))], masters=["W32.esp"]),
        })
        self.profile([tr.FILL_MOD, "SubCnt32"], ["W32.esp", "Dial32.esp", f_w])
        st_weap = run_fs()
        self.assertFalse(st_weap["ok"])
        self.assertTrue(any("UNVERIFIED_FILL_OVERRIDE" in p for p in st_weap["gate_problems"]))
        clear_fill()
        (self.ctx.profile_dir / mt.LEARNED_FILE).write_text(json.dumps({"entries": d_sub}, ensure_ascii=False), encoding="utf-8")
        self.mod(tr.FILL_MOD, {
            f_d: plugin_bytes([group("DIAL", record("DIAL", 0x800, [sub("EDID", z("D0")), sub("FULL", z("主題"))]) +
                group(U32(0x800), record("INFO", 0x801, [sub("EDID", z("I0")), sub("NAM1", z("你好")), sub("NAM1", z("再見")), sub("NAM1", b"\0")]), group_type=7))], masters=["Dial32.esp"]),
        })
        self.profile([tr.FILL_MOD, "SubCnt32"], ["W32.esp", "Dial32.esp", f_d])
        st_info = run_fs()
        self.assertFalse(st_info["ok"])
        self.assertTrue(any("UNVERIFIED_FILL_OVERRIDE" in p for p in st_info["gate_problems"]))

        # 5: Neon P1-4 + Carbon P2-3 + Step 4b: FILL_MOD BSA (with/without pex) & orphan PEX scan= guard
        clear_fill()
        self.mod("BsaBase32", {"BsaBase32.esp": plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("BB")), sub("FULL", z("鐵劍"))]))])})
        self.mod(tr.FILL_MOD, {"ModOps - CHT Fill.bsa": bsa_file({
            "scripts/evil.pex": mk_pex(["evil", "한글 해킹"]),
            "scripts/sub/evil.pex": mk_pex(["subevil", "한글"]),
        })})
        self.profile([tr.FILL_MOD, "BsaBase32"], ["BsaBase32.esp"])
        (self.ctx.profile_dir / "Skyrim.ini").write_text("[General]\nsLanguage=ENGLISH\n[Archive]\nsResourceArchiveList=ModOps - CHT Fill.bsa\n", encoding="utf-8")
        st_bsa = run_fs()
        self.assertFalse(st_bsa["ok"])
        self.assertGreaterEqual(st_bsa["counts"]["korean_left"], 2)
        self.assertTrue(any("UNVERIFIED_FILL_OVERRIDE" in p for p in st_bsa["gate_problems"]))
        self.mod(tr.FILL_MOD, {"ModOps - CHT Fill.bsa": bsa_file({"meshes/dummy.nif": b"NIF"})})
        st_bsa_only = run_fs()
        self.assertFalse(st_bsa_only["ok"])
        self.assertTrue(any("UNVERIFIED_FILL_OVERRIDE" in p for p in st_bsa_only["gate_problems"]))
        clear_fill()
        (self.ctx.profile_dir / "Skyrim.ini").write_text("[General]\nsLanguage=ENGLISH\n", encoding="utf-8")
        self.mod(tr.FILL_MOD, {"Scripts/evil.pex": mk_pex(["evil", "한글 해킹"])})
        self.profile([tr.FILL_MOD, "BsaBase32"], ["BsaBase32.esp"])
        st_loose = run_fs(scan=tr.scan_profile(self.ctx))
        self.assertFalse(st_loose["ok"])
        self.assertGreaterEqual(st_loose["counts"]["korean_left"], 1)
        self.assertTrue(any("UNVERIFIED_FILL_OVERRIDE" in p for p in st_loose["gate_problems"]))

        # 6: Carbon P1-3 + Neon P2-2 + Neon P3-2: duplicate tx CHT-then-EN, per-line BOM, owner_term_txt positional isolation
        clear_fill()
        self.mod("DupTx32", {"Interface/Translations/DupTx32_english.txt": "\ufeff$K\t已翻譯\r\n\ufeff$K\tUntranslated Tail\r\n".encode("utf-16-le")})
        self.profile(["DupTx32"], [])
        sc_dtx = tr.scan_profile(self.ctx)
        self.assertIn("Untranslated Tail", {g["text"] for g in sc_dtx.gaps})
        self.assertEqual([("interface/translations/duptx32_english.txt", "DupTx32", ["已翻譯", "Untranslated Tail"])], list(mt._original_fill_txt_sources(sc_dtx)))
        res_dtx = self.fill({"Untranslated Tail": "未翻譯尾端"}, "r32_dtx")
        tx32_out = next(Path(r["path"]).read_bytes() for r in res_dtx["resource_files"] if r["relative"].casefold() == "interface/translations/duptx32_english.txt")
        self.assertEqual([("$k", "已翻譯"), ("$k", "未翻譯尾端")], tr._translation_txt_pairs(tx32_out))
        self.install(res_dtx, ["DupTx32"], [])
        (self.ctx.profile_dir / mt.LEARNED_FILE).write_text(json.dumps({"entries": {"Untranslated Tail": "未翻譯尾端"}}, ensure_ascii=False), encoding="utf-8")
        self.assertTrue(run_fs()["ok"])
        ot_base = b"\xff\xfe" + "$K\tDaedra Lord\r\n$K\tHuman Lord\r\n".encode("utf-16-le")
        ot_cur = b"\xff\xfe" + "$K\t魔族領主\r\n$K\t魔族平民\r\n".encode("utf-16-le")
        ot_out, _ = tr.owner_term_txt(ot_base, ot_cur)
        self.assertEqual([("$k", "魔神領主"), ("$k", "魔族平民")], tr._translation_txt_pairs(ot_out))

        # 7: Carbon P2-2 + Opus P3-3: expanded CP1252 apostrophes
        for raw_p, exp_p in (
            (b"ROCK \xb4N ROLL", "ROCK 'N ROLL"), (b"O\xb4Neill", "O'Neill"), (b"\xb4Tis time", "'Tis time"),
            (b"\xb4Cause of it", "'Cause of it"), (b"Alik\xb4r", "Alik'r"), (b"Rock\xb4n\xb4Roll", "Rock'n'Roll"), (b"ROCK\xb4N\xb4ROLL", "ROCK'N'ROLL"),
        ):
            self.assertEqual(exp_p, tr.decode_text(raw_p), raw_p)
            self.assertFalse(tr._raw_untrusted(raw_p, exp_p), raw_p)

        # 8: Neon P3-1 + Carbon P3-1: _clean_repaired_text & localized WRLD repair to "100%"
        self.assertTrue(tr._clean_repaired_text("100% HUD"))
        self.assertTrue(tr._clean_repaired_text("100°C"))
        self.assertFalse(tr._clean_repaired_text("한글"))
        clear_fill()
        wrld_base = plugin_bytes([group("WRLD", record("WRLD", 0x800, [sub("EDID", z("W0")), sub("FULL", z("WorldBase"))]))])
        wrld_win = plugin_bytes([group("WRLD", record("WRLD", 0x800, [sub("EDID", z("W0")), sub("FULL", U32(1))]))], masters=["WrldBase32.esm"], localized=True)
        wrld_child = plugin_bytes([group("WRLD", record("WRLD", 0x800, [sub("EDID", z("W0")), sub("FULL", z("WorldStub"))])
                                         + group(U32(0x800), record("CELL", 0x01000801, [sub("EDID", z("C1")), sub("FULL", z("Tavern"))]), group_type=1))], masters=["WrldBase32.esm"])
        inl100_base = plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("W1")), sub("FULL", z("100%"))]))])
        inl100_bad = plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("W1")), sub("FULL", b"100%\xe4\xb8\0")]))], masters=["Inl100Base.esp"])
        self.mod("WrldBase32", {"WrldBase32.esm": wrld_base, "Inl100Base.esp": inl100_base})
        self.mod("WrldChild32", {"Child32.esp": wrld_child})
        self.mod("WrldWin32", {"WrldWin32.esp": wrld_win, "Strings/WrldWin32_english.strings": ts.strings_file([(1, "100%")]), "Inl100Bad.esp": inl100_bad})
        plgs32 = ["WrldBase32.esm", "Inl100Base.esp", "Inl100Bad.esp", "Child32.esp", "WrldWin32.esp"]
        self.profile(["WrldWin32", "WrldChild32", "WrldBase32"], plgs32)
        sc_w32 = tr.scan_profile(self.ctx)
        child_p = next(p for p in sc_w32.parsed if p["name"] == "Child32.esp")
        cell_gap = next(g for g in sc_w32.gaps if g["plugin"] == "Child32.esp" and g["record"] == "CELL")
        f_w32 = tr._fill_one(child_p, [(0, cell_gap, "酒館")], sc_w32.record_winners, load_order=sc_w32.load_order, localized_lookup=lambda *a: ("100% ààà".encode("utf-8"), "STRINGS"), repair_lookup=lambda *a: "100%")
        self.assertEqual((2, ("100% ààà", "100%")), (f_w32["records"], f_w32["validated_targets"][("wrldbase32.esm", 0x800, "FULL", 0)]))
        res_w32 = self.fill({"Tavern": "酒館"}, "r32_inl100")
        self.install(res_w32, ["WrldWin32", "WrldChild32", "WrldBase32"], plgs32)
        (self.ctx.profile_dir / mt.LEARNED_FILE).write_text(json.dumps({"entries": {"Tavern": "酒館"}}, ensure_ascii=False), encoding="utf-8")
        self.assertTrue(run_fs()["ok"])

    def test_round33_r32_adversarial_regressions(self):
        import struct, time

        # 1: ReDoS linear time (<0.2s) & disjoint CP1252 contractions / CP950 protection
        t0 = time.perf_counter()
        _ = tr.decode_text(b"a\xb4n\xb4a" * 5000 + b"\x80")
        self.assertLess(time.perf_counter() - t0, 0.2)
        for blob in (b"a\xb4n\xb4a" * 5000 + b"\x81", b"ROCK\xb4N\xb4ROLL " * 5000 + b"\x81", b"Rock \xb4n\xb4 Roll " * 5000 + b"\x81"):
            t0 = time.perf_counter()
            out = tr.decode_text(blob)
            self.assertLess(time.perf_counter() - t0, 0.2)
            self.assertIn("\ufffd", out)
        for raw, exp in (
            (b'"\xb4Tis fine', '"\'Tis fine'), (b"the guards\xb4 shields", "the guards' shields"),
            (b"Rock \xb4n\xb4 Roll", "Rock 'n' Roll"), (b"Ma\xb4dran", "Ma'dran"),
            (b"the knights\xb4 honor", "the knights' honor"), (b"DON\xb4T", "DON'T"),
            ("DLC 就".encode("cp950"), "DLC 就"), ("DLC 悲".encode("cp950"), "DLC 悲"),
        ):
            self.assertEqual(exp, tr.decode_text(raw), raw)

        # 2: Non-fill short/suffixed truncated UTF-8 vs legal CP1252 endings
        for bad in ("此工作".encode("utf-8")[:-1], "此工作".encode("utf-8")[:-1] + b"!", b"Test \xe9\xad "):
            self.assertTrue(tr._is_truncated_utf8(bad), bad)
        for ok_b, exp in ((b"Touch\xe9", "Touché"), (b"Caf\xe9", "Café"), (b"Fu\xdf", "Fuß"), (b"Caf\xe9\x94", 'Café"')):
            self.assertFalse(tr._is_truncated_utf8(ok_b), ok_b)
            self.assertNotIn("\ufffd", tr.decode_text(ok_b), ok_b)
            self.assertEqual(exp, tr.decode_text(ok_b), ok_b)
        shutil.rmtree(self.mo2 / "mods" / tr.FILL_MOD, ignore_errors=True)
        self.mod("Trunc33", {"Trunc33.esp": plugin_bytes([group("WEAP",
            record("WEAP", 0x800, [sub("EDID", z("T0")), sub("FULL", "此工作".encode("utf-8")[:-1] + b"\0")])
            + record("WEAP", 0x801, [sub("EDID", z("T1")), sub("FULL", "測試".encode("utf-8")[:-1] + b"!\0")]))])})
        self.profile(["Trunc33"], ["Trunc33.esp"])
        sc_t = tr.scan_profile(self.ctx)
        self.assertEqual(0, sc_t.report["overall"]["CHT"])
        fin_t = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertEqual(False, fin_t["ok"])
        self.assertGreaterEqual(fin_t["counts"]["mojibake_left"], 2)

        # 3: Multi-rank FACT (MNAM/FNAM), multi-part BPTD (BPTN) & empty localized string ID
        shutil.rmtree(self.mo2 / "mods" / tr.FILL_MOD, ignore_errors=True)
        self.mod("Multi33", {
            "Multi33.esp": plugin_bytes([
                group("FACT", record("FACT", 0x800, [sub("EDID", z("F0")), sub("MNAM", z("Soldier")), sub("MNAM", z("Officer")), sub("FNAM", z("Dame")), sub("FNAM", z("Lady"))])),
                group("BPTD", record("BPTD", 0x801, [sub("EDID", z("B0")), sub("BPTN", z("Head")), sub("BPTN", z("Torso"))])),
            ]),
            "LocEmpty33.esp": plugin_bytes([group("WEAP",
                record("WEAP", 0x802, [sub("EDID", z("LE0")), sub("FULL", U32(0))])
                + record("WEAP", 0x803, [sub("EDID", z("LE1")), sub("FULL", U32(1))]))], localized=True),
            "Strings/LocEmpty33_english.strings": ts.strings_file([(1, "Shield")]),
        })
        self.profile(["Multi33"], ["Multi33.esp", "LocEmpty33.esp"])
        d3 = {"Soldier": "士兵", "Officer": "軍官", "Dame": "女士", "Lady": "夫人", "Head": "頭部", "Torso": "軀幹", "Shield": "盾牌"}
        res3 = self.fill(d3, "r33_multi")
        m_txt = next(texts(Path(f["path"])) for f in res3["files"] if f["source"] == "Multi33.esp")
        loc_r = next(Path(r["path"]).read_bytes() for r in res3["resource_files"] if r["relative"].casefold().endswith("locempty33_english.strings"))
        self.assertEqual("盾牌", tr.decode_text(tr.parse_strings(loc_r, "strings")[1]))
        self.assertEqual({("FACT", 0x800, "MNAM", 0): "士兵", ("FACT", 0x800, "MNAM", 1): "軍官", ("FACT", 0x800, "FNAM", 0): "女士",
                          ("FACT", 0x800, "FNAM", 1): "夫人", ("BPTD", 0x801, "BPTN", 0): "頭部", ("BPTD", 0x801, "BPTN", 1): "軀幹"}, m_txt)
        (self.ctx.profile_dir / mt.LEARNED_FILE).write_text(json.dumps({"entries": d3}, ensure_ascii=False), encoding="utf-8")
        self.install(res3, ["Multi33"], ["Multi33.esp", "LocEmpty33.esp"])
        self.assertTrue(fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)["ok"])
        (self.ctx.profile_dir / mt.LEARNED_FILE).unlink(missing_ok=True)

        # 4: Rogue FILL_MOD/Rogue.esp & .esl + VMAD (Pages / clear / reverse-inject)
        def mk_vmad(scripts):
            wstr = lambda s: struct.pack("<H", len(b := s.encode("utf-8"))) + b
            out = bytearray(struct.pack("<HHH", 5, 2, len(scripts)))
            for sname, props in scripts:
                out += wstr(sname) + b"\x00" + struct.pack("<H", len(props))
                for pname, val in props:
                    if isinstance(val, list):
                        out += wstr(pname) + b"\x0c\x01" + struct.pack("<I", len(val)) + b"".join(wstr(x) for x in val)
                    else:
                        out += wstr(pname) + b"\x02\x01" + wstr(val)
            return bytes(out)

        self.mod("Up33", {"Up33.esp": plugin_bytes([
            group("WEAP", record("WEAP", 0x800, [sub("EDID", z("W0")), sub("FULL", z("Iron Sword"))])),
            group("QUST", record("QUST", 0x801, [sub("EDID", z("Q0")), sub("VMAD", mk_vmad([("QScript", [("ModName", "My Quest"), ("Pages", ["總覽", "設定"])])]))])),
        ])})
        (self.ctx.profile_dir / mt.LEARNED_FILE).write_text(json.dumps({"entries": {"Iron Sword": "鐵劍", "My Quest": "我的任務"}}, ensure_ascii=False), encoding="utf-8")
        for rogue_name in ("Rogue.esp", "ModOps - CHT Fill.esl"):
            shutil.rmtree(self.mo2 / "mods" / tr.FILL_MOD, ignore_errors=True)
            self.mod(tr.FILL_MOD, {rogue_name: plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("W0")), sub("FULL", z("鐵劍"))]))], masters=["Up33.esp"])})
            self.profile([tr.FILL_MOD, "Up33"], ["Up33.esp", rogue_name])
            fin_r = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
            self.assertFalse(fin_r["ok"], rogue_name)
            self.assertIn("UNVERIFIED_FILL_OVERRIDE", "\n".join(fin_r["gate_problems"]), rogue_name)
        for bad_vmad, need_kr in (
            (mk_vmad([("QScript", [("ModName", "我的任務"), ("Pages", ["總覽", "設定"]), ("sExtra", "入侵")])]), False),
            (mk_vmad([]), False),
            (mk_vmad([("QScript", [("ModName", "我的任務"), ("Pages", ["한글", "設定"])])]), True),
        ):
            shutil.rmtree(self.mo2 / "mods" / tr.FILL_MOD, ignore_errors=True)
            self.mod(tr.FILL_MOD, {"ModOps - CHT Fill - Up33.esp": plugin_bytes([
                group("WEAP", record("WEAP", 0x800, [sub("EDID", z("W0")), sub("FULL", z("鐵劍"))])),
                group("QUST", record("QUST", 0x801, [sub("EDID", z("Q0")), sub("VMAD", bad_vmad)])),
            ], masters=["Up33.esp"])})
            self.profile([tr.FILL_MOD, "Up33"], ["Up33.esp", "ModOps - CHT Fill - Up33.esp"])
            fin_v = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
            self.assertFalse(fin_v["ok"])
            if need_kr: self.assertGreaterEqual(fin_v["counts"]["korean_left"], 1)
        shutil.rmtree(self.mo2 / "mods" / tr.FILL_MOD, ignore_errors=True)
        self.profile(["Up33"], ["Up33.esp"])
        res_v_ok = self.fill({"Iron Sword": "鐵劍", "My Quest": "我的任務"}, "r33_vmad_ok")
        self.install(res_v_ok, ["Up33"], ["Up33.esp"])
        self.assertTrue(fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)["ok"])

        # 5: SKSE .ini, (overwrite) CS en.json, MCM UTF-16LE/no-op, 2D list & upstream dups, WH-12 $KEY, corrupt orig_raw
        shutil.rmtree(self.mo2 / "mods" / tr.FILL_MOD, ignore_errors=True)
        shutil.rmtree(self.mo2 / "overwrite", ignore_errors=True)
        self.mod("Ui33", {
            "SKSE/Plugins/journeyman.ini": b"sTravelPackRemoveMessage=Travel pack removed.\n",
            "MCM/Config/Ui33/config.json": b'{"pages": [{"content": [{"text": "Enable Feature"}]}]}',
            "SKSE/Plugins/CommunityShaders/Themes/Wh12.json": b'{"DisplayName": "$MISSING_KEY_R33", "Name": "$PRESENT_KEY_R33"}',
            "Interface/Translations/Wh12_english.txt": b"\xff\xfe" + "$PRESENT_KEY_R33\tPresented\r\n".encode("utf-16-le"),
        })
        self.mod(tr.FILL_MOD, {
            "SKSE/Plugins/journeyman.ini": b"sTravelPackRemoveMessage=Travel pack removed.\n",
            "MCM/Config/Ui33/config.json": b"\xff\xfe" + '{"pages": [{"content": [{"text": "\u555f\u7528\u529f\u80fd"}]}]}'.encode("utf-16-le"),
            "Interface/Translations/Wh12_english.txt": b"\xff\xfe" + "$PRESENT_KEY_R33\t\u5df2\u5448\u73fe\r\n".encode("utf-16-le"),
        })
        (self.mo2 / "overwrite" / tr._CS_EN).parent.mkdir(parents=True, exist_ok=True)
        (self.mo2 / "overwrite" / tr._CS_EN).write_bytes(b'{"CS_KEY": "CS Bloom"}')
        (self.mo2 / "mods" / tr.FILL_MOD / tr._CS_ZHTW).parent.mkdir(parents=True, exist_ok=True)
        (self.mo2 / "mods" / tr.FILL_MOD / tr._CS_ZHTW).write_bytes('{"CS_KEY": "\u507d\u9020\u4eae\u5149"}'.encode("utf-8"))
        self.profile([tr.FILL_MOD, "Ui33"], [])
        fin_u = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertFalse(fin_u["ok"])
        self.assertEqual(1, fin_u["counts"]["raw_keys"])
        self.assertTrue("$MISSING_KEY_R33" in fin_u["raw_key_samples"] and "$PRESENT_KEY_R33" not in fin_u["raw_key_samples"])
        self.assertIn("UNVERIFIED_FILL_OVERRIDE", "\n".join(fin_u["gate_problems"]))
        # Isolated regression checks (INI no-op, MCM no-op, overwrite CS en.json -> zh_TW.json)
        shutil.rmtree(self.mo2 / "overwrite", ignore_errors=True)
        for mod_name, files, ovw in (
            ("IsoJ33", {"SKSE/Plugins/journeyman.ini": "sTravelPackRemoveMessage=\u65c5\u884c\u5305\u5df2\u79fb\u9664\u3002\n".encode("utf-8")}, None),
            ("IsoM33", {"MCM/Config/IsoM33/config.json": '{"pages": [{"content": [{"text": "\u555f\u7528\u529f\u80fd"}]}]}'.encode("utf-8")}, None),
            ("IsoC33", {}, (tr._CS_EN, b'{"CS_KEY": "CS Bloom"}', tr._CS_ZHTW, '{"CS_KEY": "\u507d\u9020\u4eae\u5149"}'.encode("utf-8"))),
        ):
            shutil.rmtree(self.mo2 / "mods" / tr.FILL_MOD, ignore_errors=True)
            shutil.rmtree(self.mo2 / "overwrite", ignore_errors=True)
            if files:
                self.mod(mod_name, files)
                self.mod(tr.FILL_MOD, files)
            if ovw:
                (self.mo2 / "overwrite" / ovw[0]).parent.mkdir(parents=True, exist_ok=True)
                (self.mo2 / "overwrite" / ovw[0]).write_bytes(ovw[1])
                (self.mo2 / "mods" / tr.FILL_MOD / ovw[2]).parent.mkdir(parents=True, exist_ok=True)
                (self.mo2 / "mods" / tr.FILL_MOD / ovw[2]).write_bytes(ovw[3])
            self.profile([tr.FILL_MOD, *(([mod_name]) if files else ())], [])
            fin_iso = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
            self.assertFalse(fin_iso["ok"], mod_name)
            self.assertIn("UNVERIFIED_FILL_OVERRIDE", "\n".join(fin_iso["gate_problems"]), mod_name)
        shutil.rmtree(self.mo2 / "overwrite", ignore_errors=True)
        # Direct _check_fill_json / _check_fill_ini edge checks (str inputs, 2-tuple returns)
        ok_2d, leaks_2d = fs._check_fill_json('{"options": [["Keep", "Tamper"]]}', '{"options": [["Keep", "Orig"]]}', lambda k, il: k == "options" if il else False)
        self.assertTrue(not ok_2d and "Tamper" in leaks_2d)
        self.assertEqual((True, []), fs._check_fill_json('{"A": "甲", "A": "乙"}', '{"A": "One", "A": "Two"}', lambda k, il: not il and k == "A", allow_orig_dups=True))
        self.assertEqual((False, ["한글"]), fs._check_fill_json('{"k": "한글"}', '{"k": "Broken', lambda *a: False))
        self.assertEqual((False, ["sBad=Changed"]), fs._check_fill_ini("sBad=Changed\n", "sBad=Orig\n", lambda k, il: k == "sGood"))
        self.assertEqual((True, []), fs._check_fill_ini("sGood=已譯\n", "sGood=Orig\n", lambda k, il: k == "sGood"))

        # 6: "100% HUD" & "100°C" end-to-end closure
        shutil.rmtree(self.mo2 / "mods" / tr.FILL_MOD, ignore_errors=True)
        self.assertTrue(tr.keep_source_reason("100% HUD") and tr.keep_source_reason("100°C"))
        self.mod("Hud33", {"Hud33.esp": plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("H0")), sub("FULL", z("100% HUD"))]) + record("WEAP", 0x801, [sub("EDID", z("H1")), sub("FULL", z("100°C"))]))])})
        self.profile(["Hud33"], ["Hud33.esp"])
        res_hud = self.fill({}, "r33_hud")
        self.install(res_hud, ["Hud33"], ["Hud33.esp"])
        self.assertTrue(fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)["ok"])

        # 7: No-tab owner_term_txt, add_missing_translation_keys inline BOM, dual-source QuickLootIE_english.txt _owner_term_fills
        shutil.rmtree(self.mo2 / "mods" / tr.FILL_MOD, ignore_errors=True)
        self.assertEqual([("$k1", "Hello")], tr._translation_txt_pairs(b"\xff\xfe" + "; no tab comment\r\n\ufeff$K1\tHello\r\n".encode("utf-16-le")))
        ql_pre = b"\xff\xfe" + "; comment\r\n\ufeff$qlie_SortRule_Enchanted\t已附魔\r\n".encode("utf-16-le")
        self.assertEqual(ql_pre, tr.add_missing_translation_keys(ql_pre, "QuickLootIE_english.txt"))
        self.mod("QLBase33", {"Interface/Translations/QuickLootIE_english.txt": b"\xff\xfe" + "; en header\r\n$K1\tBanish Daedra\r\n".encode("utf-16-le")})
        self.mod("QLCht33", {"Interface/Translations/QuickLootIE_english.txt": b"\xff\xfe" + "; cht header\r\n$K1\t放逐魔族\r\n".encode("utf-16-le")})
        self.profile(["QLCht33", "QLBase33"], [])
        res_ql = self.fill({"Enchanted Items": "附魔物品"}, "r33_ql")
        ql_txt = Path(next(r["path"] for r in res_ql["resource_files"] if r["relative"].casefold().endswith("quicklootie_english.txt"))).read_text(encoding="utf-16")
        self.assertTrue("$K1\t放逐魔神" in ql_txt and "$qlie_SortRule_Enchanted\t附魔物品" in ql_txt)
        (self.ctx.profile_dir / mt.LEARNED_FILE).write_text(json.dumps({"entries": {"Enchanted Items": "附魔物品"}}, ensure_ascii=False), encoding="utf-8")
        self.install(res_ql, ["QLCht33", "QLBase33"], [])
        self.assertTrue(fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)["ok"])
        (self.ctx.profile_dir / mt.LEARNED_FILE).unlink(missing_ok=True)
        shutil.rmtree(self.mo2 / "mods" / tr.FILL_MOD, ignore_errors=True)
        self.profile(["QLCht33", "QLBase33"], [])
        res_ql0 = self.fill({}, "r33_ql0")
        ql_txt0 = Path(next(r["path"] for r in res_ql0["resource_files"] if r["relative"].casefold().endswith("quicklootie_english.txt"))).read_text(encoding="utf-16")
        self.assertTrue("$K1\t放逐魔神" in ql_txt0 and "$qlie_SortRule_Enchanted\tEnchanted Items" in ql_txt0)
        self.assertIn(("interface/translations/quicklootie_english.txt", "$k1", 0), res_ql0["validated_targets"]["translation_txt"])

    def test_round34_r33_adversarial_regressions(self):
        import io
        # 1: Space-containing $KEYs, add_missing_translation_keys leading whitespace, rogue _chinese.txt & non-pair in FILL_MOD
        u16 = lambda s: b"\xff\xfe" + s.encode("utf-16-le")
        self.mod("Space34", {"Interface/Translations/Space34_english.txt": u16("$Item List\tItem List\r\n$Sub Menu\tSub Menu\r\n")})
        self.profile(["Space34"], [])
        d_sp = {"Item List": "物品清單", "Sub Menu": "子選單"}
        (self.ctx.profile_dir / mt.LEARNED_FILE).write_text(json.dumps({"entries": d_sp}, ensure_ascii=False), encoding="utf-8")
        res_sp = self.fill(d_sp, "r34_sp")
        self.assertEqual([], res_sp["rejected_entries"])
        self.assertTrue({("interface/translations/space34_english.txt", "$item list", 0), ("interface/translations/space34_english.txt", "$sub menu", 0)} <= set(res_sp["validated_targets"]["translation_txt"]))
        self.install(res_sp, ["Space34"], [])
        self.assertTrue(fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)["ok"])
        self.mod("SpaceRaw34", {"MCM/Config/SpaceRaw34/config.json": '{"pages":[{"content":[{"text":"$Missing Key"}]}]}'})
        self.profile(["SpaceRaw34"], [])
        fin_mk = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertTrue(not fin_mk["ok"] and fin_mk["counts"]["raw_keys"] >= 1)
        out_ql = tr.add_missing_translation_keys(u16("  $qlie_SortRule_Enchanted\tFake\r\n$K1\t一\r\n"), "QuickLootIE_english.txt")
        self.assertIn("$qlie_SortRule_Enchanted\tEnchanted Items", out_ql[2:].decode("utf-16-le"))
        shutil.rmtree(self.mo2 / "mods" / tr.FILL_MOD, ignore_errors=True)
        self.mod("BaseTxt34", {"Interface/Translations/BaseTxt34_english.txt": u16("$A\tOne\r\n")})
        self.mod(tr.FILL_MOD, {"Interface/Translations/BaseTxt34_english.txt": u16("$A\t一\r\nExtraRogueLine\r\n"), "Interface/Translations/Rogue34_chinese.txt": u16("$X\t한글\r\n")})
        self.profile([tr.FILL_MOD, "BaseTxt34"], [])
        fin_rogue = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertTrue(not fin_rogue["ok"] and fin_rogue["counts"]["korean_left"] >= 1 and any("UNVERIFIED_FILL_OVERRIDE" in p for p in fin_rogue["gate_problems"]))

        # 2: CP1252/Nordic prose, GBK/truncated-UTF8 parity, keep_source_reason, CHS/JA truncated downgrade
        nordic = ((b"Gungnir of \xd3\xf0inn", "Gungnir of Óðinn"), (b"\xde\xf3r", "Þór"), (b"\xc1sd\xeds", "Ásdís"),
                  (b"The Zo\xeb\xae Inn", "The Zoë® Inn"), (b"CH\xc2T", "CHÂT"), (b"CH\xc2TEAU", "CHÂTEAU"), (b"45\xb0[N]", "45°[N]"),
                  (b"the guards\x92[1]", "the guards'[1]"), (b"ROCK\x92n\x92ROLL", "ROCK'n'ROLL"), (b"twelve o\xb4clock", "twelve o'clock"),
                  (b"The Cap\xb4n", "The Cap'n"), (b"bos\xb4n", "bos'n"), (b"ne\xb4er-do-well", "ne'er-do-well"),
                  (b"Hors d\xb4oeuvre", "Hors d'oeuvre"), (b"\xb4Til death", "'Til death"), (b"O\xb4NEILL", "O'NEILL"), (b"The \xc6therius Stone", "The Ætherius Stone"))
        for raw_b, dec_exp in nordic:
            dec = tr.decode_text(raw_b)
            self.assertEqual((dec_exp, False, False, False), (dec, tr._raw_untrusted(raw_b, dec), tr.is_mojibake_text(dec), tr._is_truncated_utf8(raw_b)), raw_b)
        for gbk_txt in ("道路", "丝绸之路", "事发", "仿佛", "下摆", "下表", "一面倒", "阿娅", "这个mod", "中mod"):
            gb = gbk_txt.encode("gbk")
            self.assertEqual((gbk_txt, False, False), (tr.decode_text(gb), tr._is_truncated_utf8(gb), tr._raw_untrusted(gb, gbk_txt)), gbk_txt)
        for trunc in ("鐵劍".encode("utf-8")[:5] + b"!", "衰弱術".encode("utf-8")[:5] + b" ", "·鐵".encode("utf-8")[:-1]):
            self.assertTrue(tr._is_truncated_utf8(trunc), trunc)
        self.assertFalse(tr._is_truncated_utf8("鐵劍".encode("cp950")))
        self.assertTrue(tr._is_truncated_utf8("鐵\u0250".encode("utf-8") + b"\xe5\xbc"))
        for kept in ("100% HUD", "100°C", "-10°C", "37.5°C", "100 °C", "+5%", "50% FPS", "CBBE 3BA", "RTX 4090", "T-51", "DX11"):
            self.assertIsNotNone(tr.keep_source_reason(kept), kept)
        for trans in ("100% FREE", "100% CRIT", "100% DEAD", "100% HEAL", "100% BURN", "100% SAFE", "100% FAST", "100% GOOD", "0% CRIT", "F%CK", "X°Y"):
            self.assertIsNone(tr.keep_source_reason(trans), trans)
        self.mod("ChsTrunc34", {"ChsTrunc34.esp": plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("W0")), sub("FULL", "测试剑".encode("utf-8")[:5] + b"!\0")]))])})
        self.profile(["ChsTrunc34"], ["ChsTrunc34.esp"])
        sc_t = tr.scan_profile(self.ctx)
        self.assertTrue(len(sc_t.heal_gaps) >= 1 and sc_t.heal_gaps[0]["corrupted_source"] and sc_t.heal_gaps[0]["class"] == "OTHER")

        # 3: read_plugin_text nontext_digests/ACHR.VMAD/QUST.VMAD, zero_loc SID 0 -> b"\0", VMAD/DATA/ACHR tamper & orphan .strings
        tail_ok = b"\x02\x00ORIG-TAIL\x00\x01"
        kr_b = "한글".encode("utf-8")
        tail_kr = b"\x02\x00" + struct.pack("<H", len(kr_b)) + kr_b
        self.mod("Vm34", {"Vm34.esp": plugin_bytes([
            group("QUST", record("QUST", 0x800, [sub("EDID", z("Q0")), sub("FULL", U32(0)), sub("VMAD", vmad("Quest VMAD", tail=tail_ok))])),
            group("CELL", record("CELL", 0x810, [sub("EDID", z("C0"))]) + group(U32(0x810), record("ACHR", 0x811, [sub("EDID", z("A0")), sub("VMAD", vmad("Actor VMAD", tail=tail_ok))]), 8)),
            group("WEAP", record("WEAP", 0x820, [sub("EDID", z("W0")), sub("DATA", b"\x01\0\0\0"), sub("FULL", U32(1))])),
        ], localized=True), "Strings/Vm34_english.strings": ts.strings_file([(1, "Steel Blade")])})
        parsed_v34 = tr.read_plugin_text(self.mo2 / "mods/Vm34/Vm34.esp", all_groups=True)
        self.assertTrue(parsed_v34.get("nontext_digests"))
        self.assertTrue(parsed_v34["bad_groups"] and ("vm34.esp", 0x811) in parsed_v34["vmad_payloads"] and ("vm34.esp", 0x811) in parsed_v34["vmad_digests"])
        self.assertTrue(any(t[2] == "QUST" and t[3] == "VMAD" for t in parsed_v34["texts"]))

        shutil.rmtree(self.mo2 / "mods" / tr.FILL_MOD, ignore_errors=True)
        self.mod("LocZero34", {"LocZero34.esp": plugin_bytes([group("RACE", record("RACE", 0x800, [sub("EDID", z("R0")), sub("FULL", U32(0)), sub("DESC", z("Ancient Race"))]))], localized=True)})
        self.profile(["LocZero34"], ["LocZero34.esp"])
        d_lz = {"Ancient Race": "古老種族"}
        (self.ctx.profile_dir / mt.LEARNED_FILE).write_text(json.dumps({"entries": d_lz}, ensure_ascii=False), encoding="utf-8")
        res_lz = self.fill(d_lz, "r34_lz")
        raw_lz = Path(res_lz["files"][0]["path"]).read_bytes()
        tes4_lz, subs_lz = vfs.read_tes4(io.BytesIO(raw_lz), len(raw_lz)), {}
        for pos, _k, _fl, _fid, end, _ in vfs.iter_records(io.BytesIO(raw_lz), len(raw_lz), tes4_lz["start"]):
            for stag, spay in vfs.iter_subrecords(raw_lz[pos + 24:end]): subs_lz[stag] = spay
        self.assertEqual((b"\x00", "古老種族".encode("utf-8") + b"\x00"), (subs_lz.get(b"FULL"), subs_lz.get(b"DESC")))

        shutil.rmtree(self.mo2 / "mods" / tr.FILL_MOD, ignore_errors=True)
        self.mod("VmRaw34", {"VmRaw34.esp": plugin_bytes([
            group("QUST", record("QUST", 0x800, [sub("EDID", z("Q0")), sub("FULL", z("Raw Quest")), sub("VMAD", vmad("My Mod", tail=tail_ok))])),
            group("WEAP", record("WEAP", 0x820, [sub("EDID", z("W0")), sub("DATA", b"\x01\0\0\0"), sub("FULL", z("Iron Axe"))])),
            group("CELL", record("CELL", 0x810, [sub("EDID", z("C0"))]) + group(U32(0x810), record("ACHR", 0x811, [sub("EDID", z("A0"))]), 8)),
        ])})
        self.profile(["VmRaw34"], ["VmRaw34.esp"])
        d_vm = {"Raw Quest": "原始任務", "My Mod": "我的模組", "General": "一般", "$KEY": "$KEY", "Iron Axe": "鐵斧"}
        (self.ctx.profile_dir / mt.LEARNED_FILE).write_text(json.dumps({"entries": d_vm}, ensure_ascii=False), encoding="utf-8")
        res_vm = self.fill(d_vm, "r34_vm")
        self.install(res_vm, ["VmRaw34"], ["VmRaw34.esp"])
        self.assertTrue(fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)["ok"])
        fill_esp_name = Path(res_vm["files"][0]["path"]).name
        self.mod(tr.FILL_MOD, {fill_esp_name: plugin_bytes([
            group("QUST", record("QUST", 0x800, [sub("EDID", z("Q0")), sub("FULL", z("原始任務")), sub("VMAD", vmad("我的模組", ("一般", "$KEY"), tail=tail_kr))])),
            group("WEAP", record("WEAP", 0x820, [sub("EDID", z("W0")), sub("DATA", b"\x01\0\0\0"), sub("FULL", z("鐵斧"))])),
        ], masters=["VmRaw34.esp"])})
        fin_tail = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertTrue(not fin_tail["ok"] and fin_tail["counts"]["korean_left"] >= 1 and any("UNVERIFIED_FILL_OVERRIDE" in p for p in fin_tail["gate_problems"]))
        shutil.rmtree(self.mo2 / "mods" / tr.FILL_MOD, ignore_errors=True)
        self.mod("ChtW34", {"ChtW34.esp": plugin_bytes([group("WEAP", record("WEAP", 0x820, [sub("EDID", z("W0")), sub("DATA", b"\x01\0\0\0"), sub("FULL", z("鐵斧"))]))])})
        self.mod(tr.FILL_MOD, {tr.FILL_NAME: plugin_bytes([group("WEAP", record("WEAP", 0x820, [sub("EDID", z("W0")), sub("DATA", b"\x99\0\0\0"), sub("FULL", z("鐵斧"))]))], masters=["ChtW34.esp"])})
        self.profile([tr.FILL_MOD, "ChtW34"], ["ChtW34.esp", tr.FILL_NAME])
        fin_data = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertTrue(not fin_data["ok"] and any("UNVERIFIED_FILL_OVERRIDE" in p for p in fin_data["gate_problems"]))
        shutil.rmtree(self.mo2 / "mods" / tr.FILL_MOD, ignore_errors=True)
        self.mod(tr.FILL_MOD, {
            tr.FILL_NAME: plugin_bytes([group("CELL", record("CELL", 0x810, [sub("EDID", z("C0"))]) + group(U32(0x810), record("ACHR", 0x811, [sub("EDID", z("A0")), sub("VMAD", vmad("한글"))]), 8))], masters=["VmRaw34.esp"]),
            "Strings/Orphan34_english.strings": ts.strings_file([(1, "Untouched")]),
        })
        self.profile([tr.FILL_MOD, "VmRaw34"], ["VmRaw34.esp", tr.FILL_NAME])
        fin_achr = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertTrue(not fin_achr["ok"] and fin_achr["counts"]["english_left"] >= 1 and fin_achr["counts"]["korean_left"] >= 1 and any("UNVERIFIED_FILL_OVERRIDE" in p for p in fin_achr["gate_problems"]))

        # 4: Overwrite Community Shaders zh_TW.json double-skip + CE_TRANSLATION_INI & MCM_UNLOCKED_JSON exemptions
        shutil.rmtree(self.mo2 / "mods" / tr.FILL_MOD, ignore_errors=True)
        shutil.rmtree(self.mo2 / "overwrite", ignore_errors=True)
        self.mod("Cs34", {"SKSE/Plugins/CommunityShaders/translations/en.json": '{"common.a": "Active"}\n'})
        (ow_cs := self.mo2 / "overwrite/SKSE/Plugins/CommunityShaders/translations").mkdir(parents=True, exist_ok=True)
        (ow_cs / "zh_TW.json").write_text('{"common.a": "Untranslated", "common.b": "한글", "common.c": "简体"}\n', encoding="utf-8")
        self.profile(["Cs34"], [])
        fin_ow = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertEqual((False, 2, 1, 1), (fin_ow["ok"], fin_ow["counts"]["english_left"], fin_ow["counts"]["korean_left"], fin_ow["counts"]["simplified_left"]))
        (ow_cs / "zh_TW.json").unlink()
        self.profile([], [])
        (ce_p := self.mo2 / "overwrite" / tr.CE_TRANSLATION_INI).parent.mkdir(parents=True, exist_ok=True)
        ce_p.write_text("HeavyArmor = Item List\nCustom1 = 한글\nCustom2 = 简体\n", encoding="utf-8")
        fin_ce = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertEqual((False, 2, 1, 1), (fin_ce["ok"], fin_ce["counts"]["english_left"], fin_ce["counts"]["korean_left"], fin_ce["counts"]["simplified_left"]))
        ce_p.unlink()
        (mu_p := self.mo2 / "overwrite" / tr.MCM_UNLOCKED_JSON).parent.mkdir(parents=True, exist_ok=True)
        mu_p.write_text('{"Mod::Key": {"Name": "Item List"}}\n', encoding="utf-8")
        fin_mu = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertEqual((False, 1), (fin_mu["ok"], fin_mu["counts"]["english_left"]))
        ce_p.write_text("HeavyArmor = Item List\nCustom1 = 한글\nCustom2 = 简体\n", encoding="utf-8")
        self.profile(["Space34"], [])
        res_ow = self.fill(d_sp, "r34_ow")
        self.assertEqual([], [r["relative"] for r in res_ow["resource_files"] if "compareequipment" in r["relative"].lower() or "mcm-unlocked" in r["relative"].lower()])
        shutil.rmtree(self.mo2 / "overwrite", ignore_errors=True)

        # 5: CP1252 "??" end-to-end & _check_fill_ini trailing whitespace parity
        self.assertTrue(tr._raw_q_only(b"What\x92s that??", "What's that??"))
        self.assertFalse(tr._raw_q_only(b"What\x92s \x81??", "What's \x81??"))
        self.mod("Q34", {"Q34.esp": plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("W0")), sub("FULL", b"What\x92s that??\0")]))])})
        self.profile(["Q34"], ["Q34.esp"])
        d_q = {"What's that??": "那是什麼??"}
        (self.ctx.profile_dir / mt.LEARNED_FILE).write_text(json.dumps({"entries": d_q}, ensure_ascii=False), encoding="utf-8")
        res_q = self.fill(d_q, "r34_q")
        self.assertEqual([], res_q["rejected_entries"])
        self.install(res_q, ["Q34"], ["Q34.esp"])
        fin_q = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertTrue(fin_q["ok"] and fin_q["gate_problems"] == [])
        shutil.rmtree(self.mo2 / "mods" / tr.FILL_MOD, ignore_errors=True)
        self.mod("Ini34", {"SKSE/Plugins/journeyman.ini": b"sMsg=Fast travel disabled.\n"})
        self.mod(tr.FILL_MOD, {"SKSE/Plugins/journeyman.ini": b"sMsg=\xe7\xa6\x81\xe6\xad\xa2\xe5\xbf\xab\xe9\x80\x9f\xe6\x97\x85\xe8\xa1\x8c\xe3\x80\x82 \n"})
        self.profile([tr.FILL_MOD, "Ini34"], [])
        self.assertFalse(fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)["ok"])
        shutil.rmtree(self.mo2 / "mods" / tr.FILL_MOD, ignore_errors=True)
        self.profile(["Ini34"], [])
        d_ini = {"Fast travel disabled.": "禁止快速旅行。"}
        (self.ctx.profile_dir / mt.LEARNED_FILE).write_text(json.dumps({"entries": d_ini}, ensure_ascii=False), encoding="utf-8")
        self.install(self.fill(d_ini, "r34_ini"), ["Ini34"], [])
        self.assertTrue(fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)["ok"])

        # 6: 0-record fill ESP, empty MCM fill, non-fill MCM duplicate key
        shutil.rmtree(self.mo2 / "mods" / tr.FILL_MOD, ignore_errors=True)
        self.mod("EmptyEsp34", {"EmptyEsp34.esp": plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("W0")), sub("FULL", z("鐵劍"))]))])})
        self.mod(tr.FILL_MOD, {"ModOps - CHT Fill - Empty.esp": plugin_bytes([], masters=["EmptyEsp34.esp"])})
        self.profile([tr.FILL_MOD, "EmptyEsp34"], ["EmptyEsp34.esp", "ModOps - CHT Fill - Empty.esp"])
        fin_empty = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertTrue(not fin_empty["ok"] and any("UNVERIFIED_FILL_OVERRIDE" in p for p in fin_empty["gate_problems"]))
        shutil.rmtree(self.mo2 / "mods" / tr.FILL_MOD, ignore_errors=True)
        self.mod("McmBase34", {"MCM/Config/McmBase34/config.json": '{"pages":[{"content":[{"text":"Start"}]}]}'})
        self.mod(tr.FILL_MOD, {"MCM/Config/McmBase34/config.json": '{"pages":[]}'})
        self.profile([tr.FILL_MOD, "McmBase34"], [])
        fin_mcm_empty = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertTrue(not fin_mcm_empty["ok"] and any("UNVERIFIED_FILL_OVERRIDE" in p for p in fin_mcm_empty["gate_problems"]))
        shutil.rmtree(self.mo2 / "mods" / tr.FILL_MOD, ignore_errors=True)
        self.mod("McmDup34", {"MCM/Config/McmDup34/config.json": '{"pages":[{"content":[{"text":"Hidden English","text":"鐵劍"}]}]}'})
        self.profile(["McmDup34"], [])
        fin_dup = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertTrue(not fin_dup["ok"] and fin_dup["counts"]["english_left"] >= 1)

    def test_round35_r34_adversarial_regressions(self):
        u16 = lambda s: b"\xff\xfe" + s.encode("utf-16-le")
        raw_sf = lambda rows: struct.pack("<II", len(rows), len(db := b"".join(r[1] + b"\0" for r in rows))) + b"".join(struct.pack("<II", r[0], sum(len(x[1]) + 1 for x in rows[:i])) for i, r in enumerate(rows)) + db
        reset = lambda: (shutil.rmtree(self.mo2 / "mods" / tr.FILL_MOD, ignore_errors=True), shutil.rmtree(self.mo2 / "overwrite", ignore_errors=True), (self.ctx.profile_dir / mt.LEARNED_FILE).unlink(missing_ok=True))

        # 1: Neon P1-1 ReDoS + Neon P2-2 / Opus P3-2 (0xA9/0xAE Big5 collision) + resource_providers(overwrite)
        t0 = time.monotonic()
        self.assertIsNone(tr._CP1252_PROSE.fullmatch(b"A\xb4n\xb4N\xb4" * 2000 + b"\x81"))
        self.assertLess(time.monotonic() - t0, 0.5)
        self.assertIsNotNone(tr._CP1252_PROSE.fullmatch(b"A\xb4n\xb4N\xb4B"))
        for b5 in ("HP和MP", "5 套", "A 委", "HP命MP", "5 夏", "A 娘"):
            rb = b5.encode("cp950")
            self.assertEqual((b5, True, False), (tr.decode_text(rb), tr._is_known_cp950(rb), tr._raw_untrusted(rb, b5)), b5)
        ow_probe = self.mo2 / "overwrite/Interface/Translations/Ow35_english.txt"
        ow_probe.parent.mkdir(parents=True, exist_ok=True)
        ow_probe.write_bytes(u16("$A\tAlpha\r\n"))
        self.assertIn("interface/translations/ow35_english.txt", tr.resource_providers(self.mo2, []))
        reset()

        # 2: Neon P1-2 + Carbon P1-2 rogue interface/**/*.txt (loose + BSA) in FILL_MOD
        self.mod("BaseR35", {"BaseR35.esp": plugin_bytes([])})
        self.mod(tr.FILL_MOD, {
            "Interface/Translations/Rogue35.txt": u16("$R1\t한글\r\n"),
            "Interface/Evil35_japanese.txt": u16("$R2\tあいう\r\n"),
            tr.FILL_NAME: plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("W0")), sub("FULL", z("鐵劍"))]))], masters=["BaseR35.esp"]),
            "ModOps - CHT Fill.bsa": bsa_file({"interface/translations/bsarogue35.txt": u16("$B1\t한글BSA\r\n")}),
        })
        self.profile([tr.FILL_MOD, "BaseR35"], ["BaseR35.esp", tr.FILL_NAME])
        fin_r = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertTrue(not fin_r["ok"] and fin_r["counts"]["korean_left"] >= 2 and fin_r["counts"]["japanese_left"] >= 1 and any("UNVERIFIED_FILL_OVERRIDE" in p for p in fin_r["gate_problems"]))
        reset()

        # 3: Carbon P1-1 translation_txt \u2028 / \x85 handling (4 scenarios)
        self.mod("NlNonFill35", {"Interface/Translations/Zws35_english.txt": u16("$K1\t預設設定\u2028한글\r\n$K2\t預設設定\u2028简体\r\n$K3\t預設設定\u2028あいう\r\n$K4\t\u2028Untranslated English sentence\r\n")})
        self.profile(["NlNonFill35"], [])
        fin_nl = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertTrue(not fin_nl["ok"] and fin_nl["counts"]["english_left"] >= 1 and fin_nl["counts"]["korean_left"] >= 1 and fin_nl["counts"]["japanese_left"] >= 1 and fin_nl["counts"]["simplified_left"] >= 1)
        self.mod("NlChs35", {"Interface/Translations/Chs35_english.txt": u16("$K1\t默认配置\x85简体尾巴与한글\r\n")})
        self.profile(["NlChs35"], [])
        res_nlc = self.fill({}, "r35_nlc")
        self.install(res_nlc, ["NlChs35"], [])
        fin_nlc = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        chs_filled = Path(next(r["path"] for r in res_nlc["resource_files"] if "chs35" in r["relative"].lower())).read_text(encoding="utf-16")
        self.assertTrue("簡體尾巴與한글" in chs_filled and not fin_nlc["ok"] and fin_nlc["counts"]["korean_left"] >= 1)
        reset()
        self.mod("NlEn35", {"Interface/Translations/En35_english.txt": u16("$K1\tWait\x85 what?\r\n")})
        self.profile(["NlEn35"], [])
        d_nle = {"Wait\x85 what?": "等一下，什麼？"}
        (self.ctx.profile_dir / mt.LEARNED_FILE).write_text(json.dumps({"entries": d_nle}, ensure_ascii=False), encoding="utf-8")
        res_nle = self.fill(d_nle, "r35_nle")
        self.install(res_nle, ["NlEn35"], [])
        self.assertTrue(fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)["ok"])
        self.mod(tr.FILL_MOD, {"Interface/Translations/En35_english.txt": u16("$K1\t你好\u2028\ufeff\r\n")})
        self.profile([tr.FILL_MOD, "NlEn35"], [])
        fin_nlt = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertTrue(not fin_nlt["ok"] and any("UNVERIFIED_FILL_OVERRIDE" in p for p in fin_nlt["gate_problems"]))
        reset()

        # 4: Neon P1-3 (ver=5 fmt=1 QUST.VMAD) + Neon P2-6 / Carbon P2-4 / Neon P3-1 (duplicate VMAD, 33B tail collision, NUL tail) + Neon P1-4 (parent DIAL.DATA)
        vmad_f1 = struct.pack("<hhH", 5, 1, 0)
        self.mod("Fmt35", {"Fmt35.esp": plugin_bytes([group("QUST", record("QUST", 0x800, [sub("EDID", z("Q0")), sub("FULL", z("Steel Quest")), sub("VMAD", vmad_f1)]))])})
        self.profile(["Fmt35"], ["Fmt35.esp"])
        d_fmt = {"Steel Quest": "鋼鐵任務"}
        (self.ctx.profile_dir / mt.LEARNED_FILE).write_text(json.dumps({"entries": d_fmt}, ensure_ascii=False), encoding="utf-8")
        res_fmt = self.fill(d_fmt, "r35_fmt")
        self.install(res_fmt, ["Fmt35"], ["Fmt35.esp"])
        fill_p_fmt = self.mo2 / "mods" / tr.FILL_MOD / Path(res_fmt["files"][0]["path"]).name
        self.assertFalse(tr.read_plugin_text(fill_p_fmt, all_groups=True)["bad_groups"])
        self.assertTrue(fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)["ok"])
        fill_bad_f1 = plugin_bytes([group("QUST", record("QUST", 0x800, [sub("EDID", z("Q0")), sub("FULL", z("鋼鐵任務")), sub("VMAD", vmad_f1 + "한글".encode("utf-8"))]))], masters=["Fmt35.esp"])
        fill_p_fmt.write_bytes(fill_bad_f1)
        fin_f1 = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertTrue(not fin_f1["ok"] and fin_f1["counts"]["korean_left"] >= 1 and any("UNVERIFIED_FILL_OVERRIDE" in p for p in fin_f1["gate_problems"]))
        reset()
        kr33 = ("한글測試十一字".encode("utf-8") + b"a" * 33)[:33]
        tail_33 = b"\x02\x01\x00" + struct.pack("<H", 33) + kr33
        tail_nul = b"\x02\x00\x01\x00X\x00" + "한글尾".encode("utf-8") + b"\x00"
        self.mod("VmEdge35", {"VmEdge35.esp": plugin_bytes([
            group("CELL", record("CELL", 0x810, [sub("EDID", z("C0"))]) + group(U32(0x810), record("ACHR", 0x811, [sub("EDID", z("A0")), sub("VMAD", vmad("鐵劍")), sub("VMAD", vmad("鐵盾"))]), 8)),
            group("QUST", record("QUST", 0x820, [sub("EDID", z("Q1")), sub("FULL", z("Tail33"))]) + record("QUST", 0x821, [sub("EDID", z("Q2")), sub("FULL", z("TailNul"))])),
        ])})
        self.mod(tr.FILL_MOD, {tr.FILL_NAME: plugin_bytes([
            group("CELL", record("CELL", 0x810, [sub("EDID", z("C0"))]) + group(U32(0x810), record("ACHR", 0x811, [sub("EDID", z("A0")), sub("VMAD", vmad("한글 해킹")), sub("VMAD", vmad("鐵盾"))]), 8)),
            group("QUST", record("QUST", 0x820, [sub("EDID", z("Q1")), sub("FULL", z("尾巴33")), sub("VMAD", vmad("OK", tail=tail_33))])
                  + record("QUST", 0x821, [sub("EDID", z("Q2")), sub("FULL", z("尾巴Nul")), sub("VMAD", vmad("OK", tail=tail_nul))])),
        ], masters=["VmEdge35.esp"])})
        self.profile([tr.FILL_MOD, "VmEdge35"], ["VmEdge35.esp", tr.FILL_NAME])
        fin_ve = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertTrue(not fin_ve["ok"] and fin_ve["counts"]["korean_left"] >= 3 and any("UNVERIFIED_FILL_OVERRIDE" in p for p in fin_ve["gate_problems"]))
        reset()
        self.mod("DialBase35", {"DialBase35.esp": plugin_bytes([group("DIAL", record("DIAL", 0x800, [sub("EDID", z("D0")), sub("FULL", z("Topic A")), sub("DATA", U32(1))]) + group(U32(0x800), record("INFO", 0x801, [sub("EDID", z("I0")), sub("NAM1", z("Reply A"))]), 7))])})
        self.mod("Other35", {"Other35.esp": plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("OW0")), sub("FULL", z("鐵盾"))]))])})
        self.mod("Extra35", {"Extra35.esp": plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("EW0")), sub("FULL", z("鐵劍"))]))])})
        self.mod("DialWin35", {"DialWin35.esp": plugin_bytes([group("DIAL", record("DIAL", 0x01000800, [sub("EDID", z("D0")), sub("FULL", z("Topic A")), sub("QNAM", U32(0x02000900)), sub("DATA", U32(2))]))], masters=["Other35.esp", "DialBase35.esp"])})
        self.profile(["DialBase35", "Other35", "Extra35", "DialWin35"], ["DialBase35.esp", "Other35.esp", "Extra35.esp", "DialWin35.esp"])
        d_dial = {"Topic A": "話題甲", "Reply A": "回覆甲"}
        (self.ctx.profile_dir / mt.LEARNED_FILE).write_text(json.dumps({"entries": d_dial}, ensure_ascii=False), encoding="utf-8")
        res_dl = self.fill(d_dial, "r35_dl")
        self.install(res_dl, ["DialBase35", "Other35", "Extra35", "DialWin35"], ["DialBase35.esp", "Other35.esp", "Extra35.esp", "DialWin35.esp"])
        self.assertTrue(fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)["ok"])
        for fp in (self.mo2 / "mods" / tr.FILL_MOD).glob("*.esp"): fp.unlink()
        self.mod(tr.FILL_MOD, {tr.FILL_NAME: plugin_bytes([group("DIAL", record("DIAL", 0x800, [sub("EDID", z("D0")), sub("FULL", z("話題甲")), sub("QNAM", U32(0x02000900)), sub("DATA", U32(99))]) + group(U32(0x800), record("INFO", 0x801, [sub("EDID", z("I0")), sub("NAM1", z("回覆甲"))]), 7))], masters=["Other35.esp", "DialBase35.esp", "DialWin35.esp"])})
        self.profile([tr.FILL_MOD, "DialBase35", "Other35", "Extra35", "DialWin35"], ["DialBase35.esp", "Other35.esp", "Extra35.esp", "DialWin35.esp", tr.FILL_NAME])
        fin_dl = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertTrue(not fin_dl["ok"] and any("UNVERIFIED_FILL_OVERRIDE" in p for p in fin_dl["gate_problems"]))
        self.mod(tr.FILL_MOD, {tr.FILL_NAME: plugin_bytes([group("DIAL", record("DIAL", 0x800, [sub("EDID", z("D0")), sub("FULL", z("話題甲")), sub("QNAM", U32(0x02000900)), sub("DATA", U32(2))]) + group(U32(0x800), record("INFO", 0x801, [sub("EDID", z("I0")), sub("NAM1", z("回覆甲"))]), 7))], masters=["DialBase35.esp", "Extra35.esp", "Other35.esp", "DialWin35.esp"])})
        fin_dl_m = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertTrue(not fin_dl_m["ok"] and any("UNVERIFIED_FILL_OVERRIDE" in p for p in fin_dl_m["gate_problems"]))
        reset()

        # 5: Opus P2-1 + Opus P3-1 (CP1252 accented prose/words) + Opus P2-2 + Neon P2-4 (truncated UTF-8) + Neon P2-3 (raw_ambig)
        self.assertEqual(("Talk to Íñigo about the job.", False), (tr.decode_text(b_in := "Talk to Íñigo about the job.".encode("cp1252")), tr._raw_untrusted(b_in, "Talk to Íñigo about the job.")))
        self.assertEqual(("Ask Àvila about the job.", "EN", False), (tr.decode_text(b_av := "Ask Àvila about the job.".encode("cp1252")), tr.classify_source("Ask Àvila about the job."), tr._raw_untrusted(b_av, "Ask Àvila about the job.")))
        for bad_w in ("Õnne", "Ðóri", "Àrbol", "Íñigo"):
            bw = bad_w.encode("cp1252")
            self.assertTrue(tr._raw_untrusted(bw, tr.decode_text(bw)), bad_w)
        for tb in (b"Completionist\xef\xbc", "（嗅聞。）".encode("utf-8")[:2] + b"...", "Iron Sword：".encode("utf-8")[:-1], "ありがとう".encode("utf-8")[:-1] + b"!"):
            self.assertTrue(tr._is_truncated_utf8(tb) and tr._raw_untrusted(tb, tr.decode_text(tb)), tb)
        self.assertTrue(tr._raw_untrusted("精靈血".encode("utf-8")[:2]))
        self.mod("Acc35", {
            "Acc35.esp": plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("W0")), sub("FULL", "Talk to Íñigo about the job.".encode("cp1252") + b"\0")])
                                             + record("WEAP", 0x801, [sub("EDID", z("W1")), sub("FULL", "Õnne".encode("cp1252") + b"\0")])
                                             + record("WEAP", 0x802, [sub("EDID", z("W2")), sub("FULL", "精靈血".encode("utf-8")[:2] + b"\0")])
                                             + record("WEAP", 0x803, [sub("EDID", z("W3")), sub("FULL", b"Hello world, I\xb1\xaf be going now.\0")]))], localized=False),
            "LocAcc35.esp": plugin_bytes([group("WEAP", record("WEAP", 0x810, [sub("EDID", z("WL1")), sub("FULL", U32(1))])
                                               + record("WEAP", 0x811, [sub("EDID", z("WL2")), sub("FULL", U32(2))]))], localized=True),
            "Strings/LocAcc35_english.strings": raw_sf([(1, "Õnne".encode("cp1252")), (2, "精靈血".encode("utf-8")[:2])]),
        })
        self.profile(["Acc35"], ["Acc35.esp", "LocAcc35.esp"])
        res_acc = self.fill({}, "r35_acc")
        emitted_acc = texts(Path(res_acc["files"][0]["path"])) if res_acc["files"] else {}
        self.assertEqual({("WEAP", 0x800, "FULL", 0): "Talk to Íñigo about the job."}, emitted_acc)
        self.assertEqual(0, len(res_acc["resource_files"]))
        self.install(res_acc, ["Acc35"], ["Acc35.esp", "LocAcc35.esp"])
        fin_acc = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertTrue(not fin_acc["ok"] and fin_acc["counts"]["mojibake_left"] >= 4 and fin_acc["counts"]["english_left"] >= 1)
        reset()

        # 6: Neon P2-1 + Opus P3-4 ($-values in translation_txt & strict {_} in _TRANSLATION_KEY) + Neon P2-5/Carbon P3-7a/Opus P3-6 keep_source_reason
        self.assertFalse(tr.is_translation_key("$foo{Untranslated English}"))
        self.assertTrue(tr.is_translation_key("$INFO1{$Medium}") and tr.is_translation_key("$INFO1{2}") and tr.is_translation_key("$INFO1{}"))
        self.mod("Dol35", {
            "Interface/Translations/Dol35_english.txt": u16("$K1\t$Untranslated English sentence here!\r\n$K2\t$Enable Feature\r\n$K3\t$MissingKey\r\n$foo{}\t甲\r\n"),
            "MCM/Config/Dol35/config.json": '{"pages":[{"content":[{"text":"$foo{Untranslated English}"}]}]}',
        })
        self.profile(["Dol35"], [])
        fin_dol = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertTrue(not fin_dol["ok"] and fin_dol["counts"]["english_left"] >= 3 and fin_dol["counts"]["raw_keys"] >= 3)
        reset()
        for t_none in ("F<br>%CK", "100%-CRIT", "100% - CRIT", "50%-HEAL", "10%-20% BUFF", "30°C-HOT", "30°C - COLD", "VIVID", "CIVIL", "MILD", "MIX", "DID", "DIM", "MID", "LID", "MILL", "XXX"):
            self.assertIsNone(tr.keep_source_reason(t_none), t_none)
        for t_keep in ("<img src='a%20b.dds'>HUD", "HUD%s", "II", "IV", "XII", "MCM", "T-51", "100% HUD", "100°C", "-10°C"):
            self.assertIsNotNone(tr.keep_source_reason(t_keep), t_keep)

        # 7: Neon P2-7 + Carbon P2-3 (CS zh_TW.json cs_from_en & overwrite blocking) + Carbon P2-5 CE_INI + Carbon P2-6 (_raw_q_only in ACTI localized record)
        self.mod("Cs35", {"SKSE/Plugins/CommunityShaders/translations/en.json": '{"language":"English","locale":"en_US","cs.k":"100%"}\n'})
        self.mod(tr.FILL_MOD, {"SKSE/Plugins/CommunityShaders/Translations/zh_TW.json": '{"language":"繁體中文","locale":"zh_TW","cs.k":"100%"}\n'})
        self.profile([tr.FILL_MOD, "Cs35"], [])
        fin_cs = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertTrue(not fin_cs["ok"] and any("UNVERIFIED_FILL_OVERRIDE" in p for p in fin_cs["gate_problems"]))
        reset()
        (ow_cs2 := self.mo2 / "overwrite/SKSE/Plugins/CommunityShaders/translations").mkdir(parents=True, exist_ok=True)
        (ow_cs2 / "en.json").write_text('{"language":"English","locale":"en_US","cs.k":"Active"}\n', encoding="utf-8")
        (self.ctx.profile_dir / mt.LEARNED_FILE).write_text(json.dumps({"entries": {"Active": "啟用"}}, ensure_ascii=False), encoding="utf-8")
        self.mod(tr.FILL_MOD, {"SKSE/Plugins/CommunityShaders/Translations/zh_TW.json": '{"language":"繁體中文","locale":"zh_TW","cs.k":"啟用"}\n'})
        self.profile([tr.FILL_MOD], [])
        fin_cs_ow = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertTrue(not fin_cs_ow["ok"] and any("UNVERIFIED_FILL_OVERRIDE" in p for p in fin_cs_ow["gate_problems"]))
        reset()
        self.mod("CeOk35", {"SKSE/Plugins/CompareEquipmentNG_translation.ini": "HeavyArmor = 重甲\nnotApplicable = N/A\nnormalWrapperEnd = </font>\n"})
        self.profile(["CeOk35"], [])
        self.assertTrue(fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)["ok"])
        reset()
        self.mod("QActi35", {
            "QActi35.esp": plugin_bytes([group("ACTI", record("ACTI", 0x800, [sub("EDID", z("A0")), sub("FULL", U32(1)), sub("RNAM", z("Activate"))]))], localized=True),
            "Strings/QActi35_english.strings": raw_sf([(1, b"What\x92s that??")]),
        })
        self.profile(["QActi35"], ["QActi35.esp"])
        d_qa = {"What's that??": "那是什麼??", "Activate": "啟動"}
        (self.ctx.profile_dir / mt.LEARNED_FILE).write_text(json.dumps({"entries": d_qa}, ensure_ascii=False), encoding="utf-8")
        res_qa = self.fill(d_qa, "r35_qa")
        self.install(res_qa, ["QActi35"], ["QActi35.esp"])
        fin_qa = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertTrue(fin_qa["ok"] and fin_qa["gate_problems"] == [])

    def test_round36_r35_adversarial_regressions(self):
        u16 = lambda s: b"\xff\xfe" + s.encode("utf-16-le")
        reset = lambda: (shutil.rmtree(self.mo2 / "mods" / tr.FILL_MOD, ignore_errors=True), shutil.rmtree(self.mo2 / "overwrite", ignore_errors=True), (self.ctx.profile_dir / mt.LEARNED_FILE).unlink(missing_ok=True))
        reset()

        # 1: Carbon P0-1 generate_cht_fill with overwrite UI resource + Neon P0-1/Carbon P0-2/Neon P3-1 Junk It font-license .txt
        self.mod("OwBase36", {"OwBase36.esp": plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("W0")), sub("FULL", z("Iron Sword"))]))])})
        (ow_ce := self.mo2 / "overwrite" / tr.CE_TRANSLATION_INI).parent.mkdir(parents=True, exist_ok=True)
        ow_ce.write_text("HeavyArmor = 重甲\n", encoding="utf-8")
        self.profile(["OwBase36"], ["OwBase36.esp"])
        (self.ctx.profile_dir / "loadorder.txt").write_text("OwBase36.esp\n", encoding="utf-8")
        (self.ctx.profile_dir / mt.LEARNED_FILE).write_text(json.dumps({"entries": {"Iron Sword": "鐵劍"}}, ensure_ascii=False), encoding="utf-8")
        gen36 = modops.generate_cht_fill(self.ctx)
        self.assertTrue(not gen36["cached"] and len(gen36["plugins"]) == 1)
        reset()

        d_mod, i_mod, j_mod = "Dialogue History 1.0", "ImGui Icons 1.0", "Junk It 1.0"
        self.mod(i_mod, {"Interface/ImGuiIcons/Fonts/" + tr._CHT_SKSE_FONT: b"font", "Interface/ImGuiIcons/Fonts/OFL.txt": b"SIL OPEN FONT LICENSE"})
        self.mod(d_mod, {"Interface/DialogueHistory/fonts.ini": b"[ButtonFont]\nsFont = Jost.ttf\n[TitleFont]\nsFont = Jost.ttf\n[LocalHistoryFont]\nsFont = Jost.ttf\n[GlobalHistoryFont]\nsFont = Jost.ttf\n"})
        self.mod(j_mod, {"Interface/JunkIt/JunkItOverlay-CJK.ttf": b"full-cjk", "Interface/JunkIt/LICENSE.md": b"JunkItOverlay-CJK.ttf SIL OFL", "Interface/JunkIt/OFL.txt": b"SIL OPEN FONT LICENSE - Quicksand", "Interface/JunkIt/ResourceHanRounded-OFL.txt": b"SIL OPEN FONT LICENSE - Resource Han"})
        self.profile([j_mod, d_mod, i_mod], [])
        res_jk = self.fill({}, "r36_jk")
        self.install(res_jk, [j_mod, d_mod, i_mod], [])
        fin_jk = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertEqual((True, []), (fin_jk["ok"], fin_jk["gate_problems"]))
        ofl_out = self.mo2 / "mods" / tr.FILL_MOD / "Interface/ImGuiIcons/Fonts/JunkItOverlay-CJK-Quicksand-OFL.txt"
        ofl_out.write_bytes(u16("\ud55c\uae00\t甲\r\n"))
        fin_jkt = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertTrue(not fin_jkt["ok"] and fin_jkt["counts"]["korean_left"] >= 1 and any("UNVERIFIED_FILL_OVERRIDE" in p for p in fin_jkt["gate_problems"]))
        reset()

        # 2: Opus P1-1 / Neon P1-2 / Carbon P1-1 Big5 0xA9/0xAE + single-char decode + Opus P2-1 ReDoS
        tr._decode_stats()
        t0 = time.perf_counter()
        self.assertTrue(tr._raw_untrusted(b_s80 := b"s" * 80000 + b"\x81", tr.decode_text(b_s80)))
        self.assertLess(time.perf_counter() - t0, 1.5)
        for s16 in ("坤夜奉奇奈宛尚屈居孫宰害徒徑徐恙", "5 夜", "5 屈", "5 害", "HP夜MP", "Night 夜", "夜mod"):
            for ch in (s16 if s16 == "坤夜奉奇奈宛尚屈居孫宰害徒徑徐恙" else (s16,)):
                rb = ch.encode("cp950")
                self.assertEqual((ch, True, False), (tr.decode_text(rb), tr._is_known_cp950(rb), tr._raw_untrusted(rb, ch)), ch)
        for ch1 in ("杰", "几", "么", "于", "欸"):
            self.assertEqual(ch1, tr.decode_text(ch1.encode("cp950")), ch1)
        self.assertTrue(tr._raw_untrusted("杰".encode("cp950")))
        self.assertTrue(tr._raw_untrusted("[ALPHA 版]".encode("gbk")))
        self.assertEqual(("中mod", False), (tr.decode_text(zm := "中mod".encode("gbk")), tr._raw_untrusted(zm)))
        self.mod("B5P1", {"B5P1.esp": plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("W0")), sub("FULL", "5 夜".encode("cp950") + b"\0")])
                                                         + record("WEAP", 0x801, [sub("EDID", z("W1")), sub("FULL", "5 害".encode("cp950") + b"\0")])
                                                         + record("WEAP", 0x802, [sub("EDID", z("W2")), sub("FULL", "Night 夜".encode("cp950") + b"\0")])
                                                         + record("WEAP", 0x803, [sub("EDID", z("W3")), sub("FULL", "Iron Sword".encode("ascii") + b"\0")]))])})
        self.profile(["B5P1"], ["B5P1.esp"])
        d_b5 = {"Iron Sword": "鐵劍"}
        (self.ctx.profile_dir / mt.LEARNED_FILE).write_text(json.dumps({"entries": d_b5}, ensure_ascii=False), encoding="utf-8")
        res_b5 = self.fill(d_b5, "r36_b5")
        self.assertEqual({("WEAP", 0x803, "FULL", 0): "鐵劍"}, texts(Path(res_b5["files"][0]["path"])))
        self.install(res_b5, ["B5P1"], ["B5P1.esp"])
        fin_b5 = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertEqual((True, []), (fin_b5["ok"], fin_b5["gate_problems"]))
        reset()

        # 3: Neon P1-3 / Carbon P1-4 {$English} + Carbon P1-2 non-FILL_MOD non-UTF8 SKSE/Tween/MCM + Carbon P1-5 / Neon P2-4 keep_source_reason
        self.assertFalse(tr.is_translation_key("$INFO1{$Untranslated English sentence}"))
        self.mod("Brk36", {"Interface/Translations/Brk36_english.txt": u16("$INFO1{}\t甲{}\r\n"), "MCM/Config/Brk36/config.json": '{"pages":[{"content":[{"text":"$INFO1{$Untranslated English sentence}"}]}]}'})
        self.profile(["Brk36"], [])
        fin_brk = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertTrue(not fin_brk["ok"] and fin_brk["counts"]["english_left"] >= 1)
        reset()
        self.mod("BadIni36", {"SKSE/Plugins/po3_Tweaks.ini": b"; \x92\nsMsg = Untranslated\nsKo = \xed\x95\x9c\xea\xb8\x80\n"})
        self.profile(["BadIni36"], [])
        fin_bi = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertTrue(not fin_bi["ok"] and fin_bi["counts"]["mojibake_left"] >= 1)
        reset()
        self.mod("BadTw36", {"Interface/TweenOptions/menu.json": b'{"menuName":"Untranslated \x92","top":"\xed\x95\x9c\xea\xb8\x80"}'})
        self.profile(["BadTw36"], [])
        fin_bt = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertTrue(not fin_bt["ok"] and fin_bt["counts"]["mojibake_left"] >= 1)
        reset()
        self.mod("BadMcm36", {"MCM/Config/BadMcm36/config.json": b'{"pages":[{"content":[{"text":"\xed\x95!"}]}]}'})
        self.profile(["BadMcm36"], [])
        fin_bm = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertTrue(not fin_bm["ok"] and fin_bm["counts"]["mojibake_left"] >= 1)
        reset()
        for ks_n in ("[Quest Item] +5%", "[Untranslated English sentence here] 1", "10-20% BUFF", "10-20% CRIT", "30-40°C HOT", "100 CRIT", "100 BUFF"):
            self.assertIsNone(tr.keep_source_reason(ks_n), ks_n)
        for ks_y in ("[pagebreak] HUD", "100% HUD", "T-51", "CBBE 3BA", "RTX 4090", "DX11"):
            self.assertIsNotNone(tr.keep_source_reason(ks_y), ks_y)

        # 4: Opus P2-2/P3-1/P3-2 + Neon P1-4/P2-1/P2-2/P2-3 + Carbon P1-3/P2-1/P2-2 + Neon P3-2/Carbon P3-1 + Neon P3-3
        for s_ok in ("Ask Àvila about the job.", "Ask Ànima about the job.", "Ask Ãgua about the job.", "Ask Âme about the job.", "Ask Äpfel about the job.", "Ask Šárka about the job."):
            rb = s_ok.encode("cp1252")
            self.assertEqual((s_ok, False), (tr.decode_text(rb), tr._raw_untrusted(rb, s_ok)), s_ok)
        self.mod("Av36", {"Av36.esp": plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("W0")), sub("FULL", "Ask Àvila about the job.".encode("cp1252") + b"\0")]))])})
        self.profile(["Av36"], ["Av36.esp"])
        d_av = {"Ask Àvila about the job.": "去問問阿維拉關於工作的事。"}
        (self.ctx.profile_dir / mt.LEARNED_FILE).write_text(json.dumps({"entries": d_av}, ensure_ascii=False), encoding="utf-8")
        res_av = self.fill(d_av, "r36_av")
        self.install(res_av, ["Av36"], ["Av36.esp"])
        fin_av = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertEqual((True, []), (fin_av["ok"], fin_av["gate_problems"]))
        reset()
        for bad_w in ("Àvila", "Ànima", "Ãgua", "Áäen", "Õnne-Àrbol", "Ààen", '"Àvila"', "Ãgua!"):
            self.assertTrue(tr._raw_untrusted(bad_w.encode("cp1252")), bad_w)
        for bad_q in ("Õnne??", "Ðóri??", "Àrbol??", "Íñigo??"):
            bq = bad_q.encode("cp1252")
            self.assertFalse(tr._raw_q_only(bq, tr.decode_text(bq)), bad_q)
        for bad_t in ("秩序之牆".encode("utf-8")[:2], "系統".encode("utf-8")[:2], "衰弱毒藥".encode("utf-8")[:4], "衰弱毒藥".encode("utf-8")[:4] + b" Sword", b"SOS\xe7", "한".encode("utf-8")[:2] + b"!", "한이".encode("utf-8")[:-1] + b"M", "가".encode("utf-8")[:2], b"100%\xef\xbe", "한글".encode("euc-kr")):
            self.assertTrue(tr._raw_untrusted(bad_t), bad_t)
            self.mod("Tr36", {"Tr36.esp": plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("W0")), sub("FULL", bad_t + b"\0")]))])})
            self.profile(["Tr36"], ["Tr36.esp"])
            self.install(self.fill({}, "r36_tr"), ["Tr36"], ["Tr36.esp"])
            fin_tr = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
            self.assertFalse(fin_tr["ok"], bad_t)
            reset()
        bad_dial = record("DIAL", 0x800, [sub("EDID", z("D0")), sub("FULL", "测试".encode("utf-8")[:2] + b"!\0")])
        self.assertEqual((bad_dial, None), tr._translate_parent_full(bad_dial, {}))
        self.mod("Ce36", {"SKSE/Plugins/CompareEquipmentNG_translation.ini": b"HeavyArmor = <font color='#fff'>Heavy</font>\r\nnotApplicable = N/A\r\n"})
        self.profile(["Ce36"], [])
        self.install(res_ce := self.fill({}, "r36_ce"), ["Ce36"], [])
        ce_txt = Path(res_ce["resource_files"][0]["path"]).read_text(encoding="utf-8")
        fin_ce36 = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertTrue("<font color='#fff'>重甲</font>" in ce_txt and fin_ce36["ok"] and fin_ce36["gate_problems"] == [])
        reset()
        cr_ini = b"sA=Hello\rsB=\xed\x95\x9c\xea\xb8\x80\r"
        self.mod("Cr36", {"SKSE/Plugins/journeyman.ini": cr_ini})
        self.profile(["Cr36"], [])
        fin_cr = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertTrue(not fin_cr["ok"] and fin_cr["counts"]["english_left"] >= 1 and fin_cr["counts"]["korean_left"] >= 1)
        out_cr, chg_cr = tr.fill_skse_ui(cr_ini, "SKSE/Plugins/journeyman.ini", {"Hello": "哈囉"})
        self.assertTrue("sA=哈囉\r" in out_cr.decode("utf-8") and chg_cr == {"Hello": "哈囉"})
        reset()
        d254_p = self.base / "Fill254.esp"
        s254_p = self.base / "Src254.esp"
        m253 = [f"M{i}.esm" for i in range(253)]
        d254_rec = record("DIAL", 0xFD000800, [sub("EDID", z("D0")), sub("FULL", z("甲")), sub("QNAM", U32(0xFD000900)), sub("DATA", U32(1))])
        s254_rec = record("DIAL", 0xFD000800, [sub("EDID", z("D0")), sub("FULL", z("A")), sub("QNAM", U32(0xFD000900)), sub("DATA", U32(1))])
        d254_p.write_bytes(plugin_bytes([group("DIAL", d254_rec)], masters=[*m253, "Src254.esp"]))
        s254_p.write_bytes(plugin_bytes([group("DIAL", s254_rec)], masters=m253))
        self.assertTrue(fs._parent_nontext_ok({"name": "Fill254.esp", "path": d254_p, "record": {"rtypes": {("src254.esp", 0x800): "DIAL"}}}, {"name": "Src254.esp", "path": s254_p}, ("src254.esp", 0x800), {}))

    def test_round37_r36_adversarial_regressions(self):
        u16 = lambda s: b"\xff\xfe" + s.encode("utf-16-le")
        reset = lambda: (shutil.rmtree(self.mo2 / "mods" / tr.FILL_MOD, ignore_errors=True), shutil.rmtree(self.mo2 / "overwrite", ignore_errors=True), (self.ctx.profile_dir / mt.LEARNED_FILE).unlink(missing_ok=True))
        reset()

        # 1: Opus P1-1 Big5/GBK overlap (ambiguous Big5 never silently laundered into Fill; tw_phrases CP950 decoded & clean)
        ambig1 = ("郭", "曹", "楓", "暑", "勘", "5 郭", "Quest: 曹")
        tw2 = ("繫結", "蹦極")
        for s in ambig1:
            self.assertEqual((s, True), (tr.decode_text(b := s.encode("cp950")), tr._raw_untrusted(b, s)), s)
        for s in tw2:
            self.assertEqual((s, True, False), (tr.decode_text(b := s.encode("cp950")), tr._is_known_cp950(b), tr._raw_untrusted(b, s)), s)
        self.mod("B5Gbk37", {"B5Gbk37.esp": plugin_bytes([group("WEAP", b"".join(record("WEAP", 0x800 + i, [sub("EDID", z(f"W{i}")), sub("FULL", s.encode("cp950") + b"\0")]) for i, s in enumerate((*ambig1, *tw2))))])})
        self.profile(["B5Gbk37"], ["B5Gbk37.esp"])
        self.assertEqual([], (res_p1 := self.fill({}, "r37_p1"))["files"])
        fin_p1 = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertTrue(not fin_p1["ok"] and fin_p1["counts"]["mojibake_left"] >= len(ambig1) and fin_p1["counts"]["simplified_left"] == 0)
        reset()
        self.assertTrue(tr._raw_untrusted(b_cc := "曹操".encode("cp950")))
        self.mod("B5Cc37", {"B5Cc37.esp": plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("C0")), sub("FULL", b_cc + b"\0")]))])})
        self.profile(["B5Cc37"], ["B5Cc37.esp"])
        self.assertEqual([], (res_cc := self.fill({}, "r37_cc"))["files"])
        fin_cc = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertTrue(not fin_cc["ok"] and fin_cc["counts"]["mojibake_left"] >= 1)
        reset()
        self.mod("TwOk37", {"TwOk37.esp": plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("T0")), sub("FULL", "繫結".encode("cp950") + b"\0")])
                                                                       + record("WEAP", 0x801, [sub("EDID", z("T1")), sub("FULL", "蹦極".encode("cp950") + b"\0")]))])})
        self.profile(["TwOk37"], ["TwOk37.esp"])
        self.assertEqual([], (res_tw := self.fill({}, "r37_tw"))["files"])
        self.install(res_tw, ["TwOk37"], ["TwOk37.esp"])
        fin_tw = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertEqual((True, []), (fin_tw["ok"], fin_tw["gate_problems"]))
        reset()

        # 2: Opus P2-1 0xA8 Big5 pairs vs CP1251 Cyrillic
        a8_pairs = ("事例", "依依", "依例", "佳例", "使事", "供佳")
        for w in a8_pairs:
            self.assertEqual((w, False, False), (tr.decode_text(b := w.encode("cp950")), tr._is_cyr(b), tr._raw_untrusted(b, w)), w)
        self.mod("A8Pair37", {"A8Pair37.esp": plugin_bytes([group("WEAP", b"".join(record("WEAP", 0x800 + i, [sub("EDID", z(f"A{i}")), sub("FULL", w.encode("cp950") + b"\0")]) for i, w in enumerate(a8_pairs)))])})
        self.profile(["A8Pair37"], ["A8Pair37.esp"])
        self.assertEqual([], (res_a8 := self.fill({}, "r37_a8"))["files"])
        self.install(res_a8, ["A8Pair37"], ["A8Pair37.esp"])
        fin_a8 = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertEqual((True, []), (fin_a8["ok"], fin_a8["gate_problems"]))
        reset()
        for ru in ("ЁМАЁ", "ЁКАЛ", "ДАЁТ", "АЛЁН"):
            self.assertEqual((ru, True, True), (tr.decode_text(b := ru.encode("cp1251")), tr._is_cyr(b), tr._raw_untrusted(b, ru)), ru)
        for ru in ("Ёлка", "Всё", "Дракон", "ЁЛКА", "ВОИН", "ВСЕГДА ДАЁТ"):
            self.assertEqual((ru, True, False), (tr.decode_text(b := ru.encode("cp1251")), tr._is_cyr(b), tr._raw_untrusted(b, ru)), ru)

        # 3: Opus P3-1 mutant killers M16b, M15, M20
        self.assertIsNone(fs._KEY.match("$INFO1{$Untranslated English sentence}"))
        self.assertIsNotNone(fs._KEY.match("$INFO1{$Medium}"))
        self.mod("BadMcmKey37", {"Interface/Translations/BadMcmKey37_english.txt": u16("$K1\t甲\r\n"), "MCM/Config/BadMcmKey37/config.json": b'{"id":"\x92","pages":[{"content":[{"text":"$K1"}]}]}'})
        self.profile(["BadMcmKey37"], [])
        fin_mk = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertTrue(not fin_mk["ok"] and fin_mk["counts"]["mojibake_left"] >= 1)
        reset()
        self.mod("BadIniKey37", {"Interface/Translations/BadIniKey37_english.txt": u16("$K1\t甲\r\n"), "SKSE/Plugins/po3_Tweaks.ini": b"; \x92\nsMsg = $K1\n"})
        self.profile(["BadIniKey37"], [])
        fin_ik = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertTrue(not fin_ik["ok"] and fin_ik["counts"]["mojibake_left"] >= 1)
        reset()

        # 4: Opus P3-4 \xe7M truncation & Czech/Croatian CP1252 (Straže / DUŠAN)
        self.assertTrue(tr._raw_untrusted(b"\xe7M") and tr._raw_untrusted(b"LOD \xe7M"))
        self.assertEqual(("欸", True), (tr.decode_text(b_ei := "欸".encode("cp950")), tr._raw_untrusted(b_ei)))
        self.mod("E7M37", {"E7M37.esp": plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("E0")), sub("FULL", b"LOD \xe7M\0")]))])})
        self.profile(["E7M37"], ["E7M37.esp"])
        self.install(self.fill({}, "r37_e7m"), ["E7M37"], ["E7M37.esp"])
        fin_e7 = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertTrue(not fin_e7["ok"] and fin_e7["counts"]["mojibake_left"] >= 1)
        reset()
        for s_cz in ("Straže", "Ask Straže about it.", "Kráš", "Miloš", "Božena", "Blažej", "DUŠAN", "BLAŽEJ"):
            self.assertEqual((s_cz, False), (tr.decode_text(b := s_cz.encode("cp1252")), tr._raw_untrusted(b, s_cz)), s_cz)
        for bad_cz in ("Šárka", "Život", "šárka", "život"):
            self.assertTrue(tr._raw_untrusted(bad_cz.encode("cp1252")), bad_cz)

    def test_round38_r37_adversarial_regressions(self):
        reset = lambda: (shutil.rmtree(self.mo2 / "mods" / tr.FILL_MOD, ignore_errors=True), shutil.rmtree(self.mo2 / "overwrite", ignore_errors=True), (self.ctx.profile_dir / mt.LEARNED_FILE).unlink(missing_ok=True))
        reset()

        # 1: Opus P1-1 ReDoS on \x9a/\x9e in _CP1252_PROSE / _CP1252_PROSE_EXT
        tr._decode_stats()
        cz22 = ("Straže Božena Blažej Miloš Kráš " * 5 + "Šárka.").encode("cp1252")
        t0 = time.perf_counter()
        self.assertTrue(tr._raw_untrusted(b_9a := b"a\x9a" * 24 + b"\x81", tr.decode_text(b_9a)))
        self.assertTrue(tr._raw_untrusted(b_9e := b"a\x9e" * 24 + b"\x81", tr.decode_text(b_9e)))
        self.assertEqual((cz22.decode("cp1252"), False), (tr.decode_text(cz22), tr._raw_untrusted(cz22, cz22.decode("cp1252"))))
        self.assertLess(time.perf_counter() - t0, 0.2)

        # 2: Opus P1-2 Big5 2-char dictionary/OpenCC/reduplicated overlaps refused instead of laundered into Fill
        p12_words = ("嫌隙", "扞衛", "團團", "做做")
        for w in p12_words:
            self.assertTrue(tr._raw_untrusted(w.encode("cp950")), w)
        self.mod("B5P12_38", {"B5P12_38.esp": plugin_bytes([group("WEAP", b"".join(record("WEAP", 0x800 + i, [sub("EDID", z(f"P{i}")), sub("FULL", w.encode("cp950") + b"\0")]) for i, w in enumerate(p12_words)))])})
        self.profile(["B5P12_38"], ["B5P12_38.esp"])
        self.assertEqual([], self.fill({}, "r38_p12")["files"])
        fin_p12 = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertTrue(not fin_p12["ok"] and fin_p12["counts"]["mojibake_left"] >= len(p12_words))
        reset()

        # 3: Opus P2-1 Big5->Cyrillic (依戀/還願/舊事/並護/亞臨 clean Big5; 蹦蹦 refused & never laundered as ВЫВЫ)
        ok_cyr = ("依戀", "還願", "舊事", "並護", "亞臨")
        for w in ok_cyr:
            self.assertEqual((w, False), (tr.decode_text(b := w.encode("cp950")), tr._raw_untrusted(b, w)), w)
        self.mod("B5CyrOk38", {"B5CyrOk38.esp": plugin_bytes([group("WEAP", b"".join(record("WEAP", 0x800 + i, [sub("EDID", z(f"C{i}")), sub("FULL", w.encode("cp950") + b"\0")]) for i, w in enumerate(ok_cyr)))])})
        self.profile(["B5CyrOk38"], ["B5CyrOk38.esp"])
        self.assertEqual([], (res_co := self.fill({}, "r38_cyrok"))["files"])
        self.install(res_co, ["B5CyrOk38"], ["B5CyrOk38.esp"])
        fin_co = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertEqual((True, []), (fin_co["ok"], fin_co["gate_problems"]))
        reset()
        self.assertTrue(tr._raw_untrusted(b_bg := "蹦蹦".encode("cp950")))
        self.mod("B5Bong38", {"B5Bong38.esp": plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("BG")), sub("FULL", b_bg + b"\0")]))])})
        self.profile(["B5Bong38"], ["B5Bong38.esp"])
        self.assertEqual([], self.fill({}, "r38_bg")["files"])
        fin_bg = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertTrue(not fin_bg["ok"] and fin_bg["counts"]["mojibake_left"] >= 1)
        reset()

        # 4: Opus P2-2 GBK 1-char overlap (马/高/龙 refused; 钢剑/铁剑 translated)
        self.mod("Gbk1c38", {"Gbk1c38.esp": plugin_bytes([group("WEAP", b"".join(record("WEAP", 0x800 + i, [sub("EDID", z(f"G{i}")), sub("FULL", w.encode("gbk") + b"\0")]) for i, w in enumerate(("钢剑", "铁剑", "马", "高", "龙"))))])})
        self.profile(["Gbk1c38"], ["Gbk1c38.esp"])
        res_g1 = self.fill({}, "r38_p22")
        self.assertEqual({("WEAP", 0x800, "FULL", 0): "鋼劍", ("WEAP", 0x801, "FULL", 0): "鐵劍"}, texts(Path(res_g1["files"][0]["path"])))
        self.install(res_g1, ["Gbk1c38"], ["Gbk1c38.esp"])
        fin_g1 = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertTrue(not fin_g1["ok"] and fin_g1["counts"]["mojibake_left"] >= 3)
        reset()

        # 5: Opus P3-1 (M32) + P3-2 (M35) + P3-4 (媚/繅/乜/鈁/鋂/鑀)
        self.mod("BadTwTrunc38", {"Interface/TweenOptions/menu.json": b'{"menuName":"\xed\x95'})
        self.profile(["BadTwTrunc38"], [])
        fin_m32 = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertTrue(not fin_m32["ok"] and fin_m32["counts"]["mojibake_left"] >= 1)
        reset()
        b_m35 = "행멘".encode("euc-kr")
        self.assertTrue(tr._is_cyr(b_m35) and tr.decode_text(b_m35) == "青膏" and tr._raw_untrusted(b_m35))
        self.mod("EucM35", {"EucM35.esp": plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("E0")), sub("FULL", b_m35 + b"\0")]))])})
        self.profile(["EucM35"], ["EucM35.esp"])
        self.install(self.fill({}, "r38_m35"), ["EucM35"], ["EucM35.esp"])
        fin_m35 = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertTrue(not fin_m35["ok"] and fin_m35["counts"]["mojibake_left"] >= 1)
        reset()
        for b5_bad in ("媚", "繅", "乜", "鈁", "鋂", "鑀"):
            self.assertTrue(tr._raw_untrusted(b5_bad.encode("cp950")), b5_bad)
        self.assertEqual(("媚", "繅"), (tr.decode_text("媚".encode("cp950")), tr.decode_text("繅".encode("cp950"))))

    def test_round39_r38_adversarial_regressions(self):
        reset = lambda: (shutil.rmtree(self.mo2 / "mods" / tr.FILL_MOD, ignore_errors=True), shutil.rmtree(self.mo2 / "overwrite", ignore_errors=True), (self.ctx.profile_dir / mt.LEARNED_FILE).unlink(missing_ok=True))
        reset()

        # 1: Opus P2-A Russian punctuation (~|{ }@) + МГц + ВОДА~/ЕДА| fail-closed + M55 Big5 guard
        ru_ok = ("Привет~", "Меч|", "Меч{", "Вкл|Выкл", "{Квест}…", "@Меч", "МГц", "МЕЧ|")
        for s in ru_ok:
            self.assertEqual((s, True, False), (tr.decode_text(b := s.encode("cp1251")), tr._is_cyr(b), tr._raw_untrusted(b, s)), s)
        self.mod("RuPunct39", {"RuPunct39.esp": plugin_bytes([group("WEAP", b"".join(record("WEAP", 0x800 + i, [sub("EDID", z(f"R{i}")), sub("FULL", s.encode("cp1251") + b"\0")]) for i, s in enumerate(ru_ok[:4])))])})
        self.profile(["RuPunct39"], ["RuPunct39.esp"])
        self.assertEqual({("WEAP", 0x800 + i, "FULL", 0): s for i, s in enumerate(ru_ok[:4])}, texts(Path((res_rp := self.fill({}, "r39_rup"))["files"][0]["path"])))
        self.install(res_rp, ["RuPunct39"], ["RuPunct39.esp"])
        fin_rp = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertTrue(not fin_rp["ok"] and fin_rp["counts"]["english_left"] >= 4 and fin_rp["counts"]["mojibake_left"] == 0)
        reset()
        for bad_ru in ("ВОДА~", "ЕДА|"):
            self.assertTrue(tr._raw_untrusted(bad_ru.encode("cp1251")), bad_ru)
        for b5_ok in ("還願", "並護", "亞臨", "亞繼", "亞舉", "來觀"):
            self.assertEqual((b5_ok, False, False), (tr.decode_text(b := b5_ok.encode("cp950")), tr._is_cyr(b), tr._raw_untrusted(b, b5_ok)), b5_ok)

        # 2: Opus P2-B OpenCC Traditional phrases & reduplicated Big5 pairs never laundered into Fill
        p2b_words = ("票價", "參議", "傑傑", "濛濛", "探獲", "戚族", "挌鬥")
        for w in p2b_words:
            self.assertTrue(tr._raw_untrusted(w.encode("cp950")), w)
        self.mod("B5P2b39", {"B5P2b39.esp": plugin_bytes([group("WEAP", b"".join(record("WEAP", 0x800 + i, [sub("EDID", z(f"B{i}")), sub("FULL", w.encode("cp950") + b"\0")]) for i, w in enumerate(p2b_words)))])})
        self.profile(["B5P2b39"], ["B5P2b39.esp"])
        self.assertEqual([], self.fill({}, "r39_p2b")["files"])
        fin_p2b = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertTrue(not fin_p2b["ok"] and fin_p2b["counts"]["mojibake_left"] >= len(p2b_words))
        reset()

        # 3: Opus P3-2 CLEAN_SYM cp1252 parity (宵宵/軒闢) & padded 2-byte Big5+alpha
        for w in ("宵宵", "軒闢", "媚 ", "[媚]", "媚!", "(繅)"):
            self.assertTrue(tr._raw_untrusted(w.encode("cp950")), w)
        self.assertEqual(("100°C", False), (tr.decode_text(b"100\xb0C"), tr._raw_untrusted(b"100\xb0C", "100°C")))

        # 4: Opus P3-3 po3_Tweaks.ini comment-only/empty/numeric CP1252 pass vs value CP1252 fail
        for ini_ok in (b"; \x92\nbEnable = 1\n", b"; \x92\nsMsg = \n", b"; \x92\nsMsg = 123\n"):
            self.mod("IniOk39", {"SKSE/Plugins/po3_Tweaks.ini": ini_ok})
            self.profile(["IniOk39"], [])
            fin_io = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
            self.assertEqual((True, [], 0), (fin_io["ok"], fin_io["gate_problems"], fin_io["counts"]["mojibake_left"]), ini_ok)
            reset()
        self.mod("IniBad39", {"SKSE/Plugins/po3_Tweaks.ini": b"sMsg = \x92\n"})
        self.profile(["IniBad39"], [])
        fin_ib = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertTrue(not fin_ib["ok"] and fin_ib["counts"]["mojibake_left"] >= 1)
        reset()

        # 5: Opus P3-4 M51 & M52 mutant killers
        self.assertEqual(("阱詮", False, False), (tr.decode_text(b_jq := "阱詮".encode("cp950")), tr._is_cyr(b_jq), tr._raw_untrusted(b_jq)))
        self.assertFalse(tr._is_cyr("並詹".encode("cp950")))
        self.assertFalse(tr._raw_q_only(b_mq := "马??".encode("gbk"), tr.decode_text(b_mq)))

    def test_round40_r39_adversarial_regressions(self):
        reset = lambda: (shutil.rmtree(self.mo2 / "mods" / tr.FILL_MOD, ignore_errors=True), shutil.rmtree(self.mo2 / "overwrite", ignore_errors=True), (self.ctx.profile_dir / mt.LEARNED_FILE).unlink(missing_ok=True))
        reset()

        # 1: Opus P2-1 Russian next to [ ] _ ^ \ ` and vowel-bearing 4-byte Russian (ГДЕ|, Вор|) never laundered as CHT
        ru_bad = ("[КИНЖАЛ]", "ГДЕ|", "Вор|", "КИНЖАЛ_", "БУЛАВА^", "ШЛЕМ`", "ПОСОХ\\", "[Лук]", "ГДЕ}", "ГДЕ@")
        for s in ru_bad:
            self.assertTrue(tr._raw_untrusted(s.encode("cp1251")), s)
        self.mod("RuBad40", {"RuBad40.esp": plugin_bytes([group("WEAP", b"".join(record("WEAP", 0x800 + i, [sub("EDID", z(f"R{i}")), sub("FULL", s.encode("cp1251") + b"\0")]) for i, s in enumerate(ru_bad)))])})
        self.profile(["RuBad40"], ["RuBad40.esp"])
        self.assertEqual([], self.fill({}, "r40_rub")["files"])
        fin_rb = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertTrue(not fin_rb["ok"] and fin_rb["counts"]["mojibake_left"] >= len(ru_bad))
        reset()
        for s in ("Где|", "Вор!", "Меч|", "МГц"):
            self.assertEqual((s, False), (tr.decode_text(b := s.encode("cp1251")), tr._raw_untrusted(b, s)), s)

        # 2: M58 po3_Tweaks.ini non-UTF-8 values fail even when keep_source_reason would skip them
        for ini_bad in (b"sMsg = 5\xb0C\n", b"; \x92\nsMsg = 5\xb0C\n"):
            self.mod("IniBad40", {"SKSE/Plugins/po3_Tweaks.ini": ini_bad})
            self.profile(["IniBad40"], [])
            fin_ib = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
            self.assertTrue(not fin_ib["ok"] and fin_ib["counts"]["mojibake_left"] >= 1, ini_bad)
            reset()

        # 3: M60 reduplicated Big5 pair outside cht_bi1 with an attested GBK reading (話話 vs 杠杠) refused, never laundered
        self.assertTrue("話話" not in tr._decode_stats()[6] and "杠杠" in tr._decode_stats()[4] and tr._raw_untrusted(b_hh := "話話".encode("cp950")))
        self.mod("B5Redup40", {"B5Redup40.esp": plugin_bytes([group("WEAP", record("WEAP", 0x800, [sub("EDID", z("H0")), sub("FULL", b_hh + b"\0")]))])})
        self.profile(["B5Redup40"], ["B5Redup40.esp"])
        self.assertEqual([], self.fill({}, "r40_m60")["files"])
        fin_hh = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertTrue(not fin_hh["ok"] and fin_hh["counts"]["mojibake_left"] >= 1)
        reset()

        # 4: P3-3 padded Big5+alpha refused; R41 reverted the R40 UUl rule, so 周锡玮/嵫釐 read as Cyrillic EN (english_left), never silent CHT
        for w, enc in (("周锡玮", "gbk"), ("嵫釐", "cp950")):
            self.assertEqual("EN", tr.classify_source(tr.decode_text(w.encode(enc))), w)
        for w in ("媚-", "媚#", "媚%", "媚~", "媚|", "媚*", "<繅>"):
            self.assertTrue(tr._raw_untrusted(w.encode("cp950")), w)

    def test_round41_r40_adversarial_regressions(self):
        reset = lambda: (shutil.rmtree(self.mo2 / "mods" / tr.FILL_MOD, ignore_errors=True), shutil.rmtree(self.mo2 / "overwrite", ignore_errors=True), (self.ctx.profile_dir / mt.LEARNED_FILE).unlink(missing_ok=True))
        reset()

        # 1: Neon P2-1 Russian abbreviation + case ending (GBK/Big5-shaped) refused by Fill; the gate fails closed, never silent CHT/CHS
        # ДПСу/АПКу GBK readings (南洋/老鼠) carry cht_bi1 bigrams (cp950 parity guard); ГСВа -> 識轉 is held only by its lowercase vowel
        ru_abbr = ("НПСа", "НПСу", "НПСы", "МСМа", "ФПСа", "ПВПа", "ТЭЦа", "СМСа", "ДПСу", "АПКу", "ГСВа")
        for s in (*ru_abbr, "ГДЕ| ГДЕ|"):
            self.assertTrue(tr._raw_untrusted(s.encode("cp1251")), s)
        self.mod("RuAbbr41", {"RuAbbr41.esp": plugin_bytes([group("WEAP", b"".join(record("WEAP", 0x800 + i, [sub("EDID", z(f"R{i}")), sub("FULL", s.encode("cp1251") + b"\0")]) for i, s in enumerate(ru_abbr)))])})
        self.profile(["RuAbbr41"], ["RuAbbr41.esp"])
        self.assertEqual([], self.fill({}, "r41_abbr")["files"])
        fin_ra = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertTrue(not fin_ra["ok"] and fin_ra["counts"]["mojibake_left"] >= len(ru_abbr))
        reset()
        for s in ("у НПСа", "НПСом", "ПКа", "Меч|"):
            self.assertEqual((s, False), (tr.decode_text(b := s.encode("cp1251")), tr._raw_untrusted(b, s)), s)

        # 2: Neon P3-1 leading ASCII and several CJK runs keep the cht_bi1 exemption
        for w in ("並護", " 並護", "亞臨", "還願", "還願 還願", "還願, 並護"):
            self.assertEqual((w, False), (tr.decode_text(b := w.encode("cp950")), tr._raw_untrusted(b, w)), w)

        # 3: Neon P3-2/P3-4 every ASCII delimiter around 2-byte Big5+alpha and prefixed Russian punctuation stay refused
        for w in ("媚+", "媚/", "媚&", "媚=", "媚$", "媚@", "媚\\", "媚^", "媚_", "媚`", "_繅_", "$繅", "@繅"):
            self.assertTrue(tr._raw_untrusted(w.encode("cp950")), w)
        for s in ("_КИНЖАЛ", "^БУЛАВА", "\\ПОСОХ", "`ШЛЕМ", "[КИНЖАЛ"):
            self.assertTrue(tr._raw_untrusted(s.encode("cp1251")), s)

        # 4: 媚 1 keeps its cp1252 reading and 周锡玮 reads as Cyrillic; R42 adds padded 繅, and Fill + install still leave the gate failed
        gate = (("媚 1", "cp950"), ("周锡玮", "gbk"), ("繅 1", "cp950"), ("繅1", "cp950"), ("繅\x0b", "cp950"))
        self.mod("Gate41", {"Gate41.esp": plugin_bytes([group("WEAP", b"".join(record("WEAP", 0x800 + i, [sub("EDID", z(f"G{i}")), sub("FULL", s.encode(e) + b"\0")]) for i, (s, e) in enumerate(gate)))])})
        self.profile(["Gate41"], ["Gate41.esp"])
        self.install(self.fill({}, "r41_gate"), ["Gate41"], ["Gate41.esp"])
        fin_g = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        self.assertTrue(not fin_g["ok"] and fin_g["counts"]["english_left"] >= 2 and fin_g["counts"]["mojibake_left"] >= 3, fin_g["counts"])
        reset()

    def test_round42_r41_adversarial_regressions(self):
        reset = lambda: (shutil.rmtree(self.mo2 / "mods" / tr.FILL_MOD, ignore_errors=True), shutil.rmtree(self.mo2 / "overwrite", ignore_errors=True), (self.ctx.profile_dir / mt.LEARNED_FILE).unlink(missing_ok=True))
        verify = lambda: fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        gate = lambda name, items: (self.mod(name, {f"{name}.esp": plugin_bytes([group("WEAP", b"".join(record("WEAP", 0x800 + i, [sub("EDID", z(f"R{i}")), sub("FULL", s.encode(e) + b"\0")]) for i, (s, e) in enumerate(items)))])}),
                                    self.profile([name], [f"{name}.esp"]))
        reset()

        # 1: Neon P2-1 even-byte, Ё-bearing, soft-ending, 5-capital and °/№-adjacent Russian abbreviations fail closed through Fill, install and the gate
        ru = ("ГГов", "ГГам", "ГГах", "ДМов", "ВРом", "ГМом", "ВДВами", "МОДСом", "ЦББЕом", "ЭНБСом", "ПВПшку", "ГГом", "ДМом", "на ГГов", "на МОДСом", "на ЦББЕом", "ГГой", "ГГую",
              "НЁСа", "НЁСу", "МЁДа", "СЁЛа", "НЁСе", "НЁСи", "НЁСо", "НЁСы", "ПВПы", "НПСю", "НПСё", "НПСэ", "НПСь", "РПГю", "ГСВю", "ГУЛАГа", "ЦББЕМа",
              "ДПСу°C", "АПКу°C", "ГСВа°C", "№№ НПСа", "№№ МСМа", "ГЖГЖ 1", "ГКЯп")
        for s in ru:
            self.assertTrue(tr._raw_untrusted(s.encode("cp1251")), s)
        gate("Ru42", [(s, "cp1251") for s in ru])
        res = self.fill({}, "r42_ru")
        self.install(res, ["Ru42"], ["Ru42.esp"])
        fin_ru = verify()
        self.assertTrue(res["files"] == [] and not fin_ru["ok"] and fin_ru["counts"]["mojibake_left"] >= len(ru), fin_ru["counts"])
        reset()
        # real CHT/GBK and real Russian keep trust: boundaries, the cp1251-text check, 3-char runs and both bigram tables matter
        for w, enc in (("並詹", "cp950"), ("藥類", "cp950"), ("還願", "cp950"), ("並護", "cp950"), ("擺譜兒", "cp950"), ("輾轉流傳", "cp950"), ("輾轉到", "cp950"), ("纖纖", "cp950"),
                       ("人民团体", "gbk"), ("修格斯种族", "gbk"), ("七个", "gbk"), ("七种", "gbk"), ("于凌奎", "gbk"), ("了望台", "gbk"), ("МГц", "cp1251"), ("у НПСа", "cp1251"), ("НПСом", "cp1251"), ("ПКа", "cp1251"), ("Меч|", "cp1251")):
            self.assertEqual((w, False), (tr.decode_text(b := w.encode(enc)), tr._raw_untrusted(b, w)), w)
        # every CJK run must earn the cht_bi1 exemption, and a lone 1-char run never does
        for raw in ("還願 ".encode("cp950") + "ГДЕ|".encode("cp1251"), "還願 ".encode("cp950") + "Г|".encode("cp1251")):
            self.assertTrue(tr._raw_untrusted(raw), raw)

        # 2: Neon P2-2 lone Big5 char (C0-F9 lead, alpha trail) padded by digits or controls never launders as cp1252; 100°C-style symbol leads keep cp1252
        b5 = [c for hi in range(0xA4, 0xFA) for lo in [*range(0x41, 0x5B), *range(0x61, 0x7B)] if len(c := bytes([hi, lo]).decode("cp950", "ignore")) == 1 and tr._is_cjk(c)]
        silent = [(c, p) for c in b5 for p in (" 1", "1", "\x0b", "\x0c") if (d := tr.decode_text(b := c.encode("cp950") + p.encode())) != c + p and not tr._raw_untrusted(b, d) and tr.classify_source(d) not in ("EN", "ID")]
        self.assertEqual((4368, []), (len(b5), silent))
        for w in (b"100\xb0C", b"45\xb0[N]", "Þór", "AÉ", "The Zoë® Inn", "Ale ´n Tale", "Ask Àvila about the job.", "Ask Šárka about it.", "Straže", "I´d"):
            b = w if isinstance(w, bytes) else w.encode("cp1252")
            self.assertEqual((b.decode("cp1252").translate(tr._ASCII_PUNCT), False), (tr.decode_text(b), tr._raw_untrusted(b)), w)
        pads = ("繅 1", "繅1", "繅\x0b", "繅\x0c", "縹 1", "縵1", "翳 1", "1 繅")
        gate("B5Pad42", [(s, "cp950") for s in pads])
        res = self.fill({}, "r42_pad")
        self.install(res, ["B5Pad42"], ["B5Pad42.esp"])
        fin_pad = verify()
        self.assertTrue(res["files"] == [] and not fin_pad["ok"] and fin_pad["counts"]["mojibake_left"] >= len(pads), fin_pad["counts"])
        reset()

        # 3: Neon P3-1 _raw_q_only follows the Cyrillic guard; real CHT/GBK/cp1252 "??" stays exempt
        for s in ("НПСа??", "ДПСу??", "АПКу??", "ГСВа??", "ГДЕ|??"):
            self.assertEqual((True, False), (tr._raw_untrusted(b := s.encode("cp1251")), tr._raw_q_only(b, tr.decode_text(b))), s)
        for w, enc in (("還願??", "cp950"), ("铁剑??", "gbk"), ("What’s that??", "cp1252")):
            self.assertTrue(tr._raw_q_only(b := w.encode(enc), tr.decode_text(b)), w)

    def test_round43_r42_adversarial_regressions(self):
        reset = lambda: (shutil.rmtree(self.mo2 / "mods" / tr.FILL_MOD, ignore_errors=True), shutil.rmtree(self.mo2 / "overwrite", ignore_errors=True), (self.ctx.profile_dir / mt.LEARNED_FILE).unlink(missing_ok=True))
        verify = lambda: fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        gate = lambda name, items: (self.mod(name, {f"{name}.esp": plugin_bytes([group("WEAP", b"".join(record("WEAP", 0x800 + i, [sub("EDID", z(f"R{i}")), sub("FULL", s.encode(e) + b"\0")]) for i, (s, e) in enumerate(items)))])}),
                                    self.profile([name], [f"{name}.esp"]))
        reset()

        # 1: Neon P2-1 soft endings after А..Ж/Ё, non-leading Ё, ё endings and 4-letter endings; P2-2 №№-prefixed and °/№-suffixed even-capital abbreviations
        ru = ("ПВПю", "ПВПё", "ПВПь", "КГБё", "НЁСю", "НЁСэ", "НЁСь", "МЁДю", "СЁЛю", "ЦББЕМю", "ЦББЕМь", "ЦББЕМэ", "ЦББЕМё", "ГУЛАГё", "НЁСшку", "НЁСому", "МЁДшку", "МЁДому",
              "СЁЛшку", "СЁЛого", "ГГём", "ГГёв", "ДМём", "ВРём", "МОДСём", "ЦББЕём", "ЭНБСём", "ГГного", "ДМного", "МОДСного", "ЦББЕного", "АБВГшник", "АБВГками",
              "№№НПСа", "№№ДПСу", "№№АПКу", "№№ГСВа", "№№ГГов", "№№МОДСом", "ЦББЕа°C", "МОДСа°C", "УНПБа°C", "ЦББЕа№", "МОДСа№")
        for s in ru:
            self.assertTrue(tr._raw_untrusted(s.encode("cp1251")), s)
        gate("Ru43", [(s, "cp1251") for s in ru])
        res = self.fill({}, "r43_ru")
        self.install(res, ["Ru43"], ["Ru43.esp"])
        fin_ru = verify()
        self.assertTrue(res["files"] == [] and not fin_ru["ok"] and fin_ru["counts"]["mojibake_left"] >= len(ru), fin_ru["counts"])
        reset()
        for s in ("ПВПю??", "№№ДПСу??"):
            self.assertEqual((True, False), (tr._raw_untrusted(b := s.encode("cp1251")), tr._raw_q_only(b, tr.decode_text(b))), s)
        # bigram-attested readings stay refused by the unguarded case-ending rule, and bigram-less CJK readings of other Cyrillic words stay refused
        for s in ("ББбб", "ИЛДому", "Трёх", " Трёх "):
            self.assertTrue(tr._raw_untrusted(s.encode("cp1251")), s)
        # internal 0xB0/0xB9 GBK bytes and an unpaired « no longer read as Russian; B9-led GBK words and bigram-attested Ё/ё/soft readings keep trust
        for w, enc in (("矮人马铠", "gbk"), ("台湾版", "gbk"), ("台湾话", "gbk"), ("休戚相关", "gbk"), ("心脏瓣", "gbk"), ("修格斯种族", "gbk"), ("迁徙", "gbk"), ("观念", "gbk"), ("鼓舞", "gbk"), ("浪漫", "gbk"),
                       ("修正", "cp950"), ("藥類", "cp950"), ("НПСом", "cp1251"), ("у НПСа", "cp1251"), ("МГц", "cp1251")):
            self.assertEqual((w, False), (tr.decode_text(b := w.encode(enc)), tr._raw_untrusted(b, w)), w)

        # 2: Neon P2-3 0xFA..0xFF cp1252 pairs keep trust; a digit-padded 0xFA..0xFE GBK char never launders as cp1252
        for w in ("ýr", "út", "þa", "üs", "ÿa", "út.", "ÿa 1"):
            self.assertEqual((w, False), (tr.decode_text(b := w.encode("cp1252")), tr._raw_untrusted(b, w)), w)
        pads = ("鷗 1", "鸻 1")
        for w in pads:
            self.assertTrue(tr._raw_untrusted(w.encode("gbk")), w)
        gate("Pad43", [(s, "gbk") for s in pads])
        res = self.fill({}, "r43_pad")
        self.install(res, ["Pad43"], ["Pad43.esp"])
        fin_pad = verify()
        self.assertTrue(res["files"] == [] and not fin_pad["ok"] and fin_pad["counts"]["mojibake_left"] >= len(pads), fin_pad["counts"])
        reset()

    def test_round44_r43_adversarial_regressions(self):
        reset = lambda: (shutil.rmtree(self.mo2 / "mods" / tr.FILL_MOD, ignore_errors=True), shutil.rmtree(self.mo2 / "overwrite", ignore_errors=True), (self.ctx.profile_dir / mt.LEARNED_FILE).unlink(missing_ok=True))
        verify = lambda: fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        gate = lambda name, items: (self.mod(name, {f"{name}.esp": plugin_bytes([group("WEAP", b"".join(record("WEAP", 0x800 + i, [sub("EDID", z(f"R{i}")), sub("FULL", s + b"\0")]) for i, s in enumerate(items)))])}),
                                    self.profile([name], [f"{name}.esp"]))
        reset()

        # P2-1 №-led any-parity abbreviations, °°/№№ runs, digit-led °, and °/№ Russian that read as CJK; P2-2 per-match bigram support; P2-3 leading/trailing Ё
        ru = ("№ЦББЕа", "№МОДСа", "№УНПБа", "№ДМу", "№ВРу", "№ЦББЕю", "№ЦББЕь", "№ЦББЕё", "Вода 10°C", "Вода 0°C", "СНЕГ 10°C", "ВОДА 10°C", "ЦББЕ 10°C", "№№ Амулет", "№№ ВОДА",
              "№Меч", "Лук°C", "НПСа°°C", "ЦББЕа°°C", "ГСВа№№", "20°ЦББЕа", "20°МОДСа", "АЛВю ГГём", "Иэбз ГГём", "АЛВю ЦББЕём", "Иэбз ЦББЕём",
              "ЁЖом", "ЁЖам", "ЁЖей", "ЁЖов", "АБЁа", "ГГЁа", "ГГЁю", "ГГЁм", "№ХЫо^", "№АПоI")
        raws = [s.encode("cp1251") for s in ru] + ["ГГём ".encode("cp1251") + "浪漫".encode("gbk"), "宎 1".encode("gbk"), "渁".encode("gbk")]
        for b in raws:
            self.assertTrue(tr._raw_untrusted(b), b)
        gate("Ru44", raws)
        res = self.fill({}, "r44_ru")
        self.install(res, ["Ru44"], ["Ru44.esp"])
        fin_ru = verify()
        self.assertTrue(res["files"] == [] and not fin_ru["ok"] and fin_ru["counts"]["mojibake_left"] >= len(raws), fin_ru["counts"])
        reset()
        # bigram-attested or unmatched GBK/CHT words keep trust: №-led, Ё-led, odd-run Ё and symbol-final bytes; an unrelated supported word does not lend support to another match
        good = [(w, "gbk") for w in ("观念", "鼓舞", "挂念", "顾念", "矮人马铠", "台湾版", "休戚相关", "迁徙", "浪漫", "中 浪漫", "岩枪", "周台竹", "构鼓相", "剖腹")] + [(w, "cp950") for w in ("並護", "亞臨", "事例", "依依", "事", "亞", "並詹", "察覈", "藥典", "舊制", "薇睥", "凳亞噘")]
        for w, enc in good + [("НПСом", "cp1251"), ("у НПСа", "cp1251")]:
            self.assertEqual((w, False), (tr.decode_text(b := w.encode(enc)), tr._raw_untrusted(b, w)), w)
        # P3-1 0xFE pairs are never GBK/Big5; P3-2 keeps cp1252 punctuation or a no-break space before one letter, since only the Œ/œ leads are unambiguous
        for w in ("þa 1", "þz 1", "ÿa 1", "Œuvre", "Ask Šárka about it.", "100°C", "Tier\xa0A", "\xa0C", "’s", "—A"):
            self.assertEqual((w.translate(tr._ASCII_PUNCT), False), (tr.decode_text(b := w.encode("cp1252")), tr._raw_untrusted(b)), w)
        self.assertTrue(tr._raw_untrusted("浪漫 妹胳".encode("gbk")))
        # a long °/№ run is stripped in linear time
        t0 = time.perf_counter()
        tr._cyr_untrusted(b"\xb0\xb9" * 20000 + b"\x81", "")
        self.assertLess(time.perf_counter() - t0, 0.5)

    def test_round45_r44_adversarial_regressions(self):
        reset = lambda: (shutil.rmtree(self.mo2 / "mods" / tr.FILL_MOD, ignore_errors=True), shutil.rmtree(self.mo2 / "overwrite", ignore_errors=True), (self.ctx.profile_dir / mt.LEARNED_FILE).unlink(missing_ok=True))
        verify = lambda: fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        gate = lambda name, items: (self.mod(name, {f"{name}.esp": plugin_bytes([group("WEAP", b"".join(record("WEAP", 0x800 + i, [sub("EDID", z(f"R{i}")), sub("FULL", s + b"\0")]) for i, s in enumerate(items)))])}),
                                    self.profile([name], [f"{name}.esp"]))
        reset()

        # P2-1 only a 4-byte read keeps the symbol-final escape; P2-2 trailing °/№ runs win over a lone № and «/» bound them; P2-3 each CJK run needs its own bigram support
        p21 = ("Ветер°", "Зелье°", "Топор°", "Посох°", "Ветер№", "Зелье№", "Топор№", "Вода №№", "Амулет №№", "Свиток №№", "Кольцо №№", "Вода °°", "Вода°°", "Вода№№", "Амулет°°", "Амулет№№", "СНЕГ№№", "ЦББЕ°°", "МОДС°°")
        p22 = ("Вода №°C", "Свиток №°C", "Амулет №°C", "10°№Вода", "10°№Свиток", "10°№Амулет", "«№ЦББЕа»", "«№МОДСа»", "«№ДМу»", "«№Ветер»", "«№Гроза»", "«Лук°»", "«Меч»№")
        p23 = ("Лук°C АЛВю", "Лук°C Иэбз", "Вода 10°C иэиэ", "Вода 10°C Ёмдъ", "СНЕГ 10°C иэиэ", "№№ Амулет Ёмдъ")
        raws = [s.encode("cp1251") for s in p21 + p22 + p23] + [a.encode("cp1251") + w.encode(e) for a, w, e in (("Лук°C ", "浪漫", "gbk"), ("СНЕГ 10°C ", "浪漫", "gbk"), ("ЕЧёт", "纔跟", "cp950"))]
        for b in raws:
            self.assertTrue(tr._raw_untrusted(b), b)
        gate("Ru45", raws)
        res = self.fill({}, "r45_ru")
        self.install(res, ["Ru45"], ["Ru45.esp"])
        fin_ru = verify()
        self.assertTrue(res["files"] == [] and not fin_ru["ok"] and fin_ru["counts"]["mojibake_left"] >= len(raws), fin_ru["counts"])
        reset()
        # only the codec that produced txt supplies per-match support: a GBK reading of the same bytes never lends its bigram to a cp950 decode
        for b in ("观念 ".encode("gbk") + "並護".encode("cp950"), "薩捃".encode("cp950")):
            self.assertTrue(tr._raw_untrusted(b), b)
        # 4-byte symbol-final GBK words, bigram-attested runs and a lone CJK char beside a supported run keep trust
        good = [(w, "gbk") for w in ("岩枪", "览前", "周台竹", "观念", "鼓舞", "矮人马铠", "台湾版", "休戚相关", "中 浪漫", "浪漫")] + [(w, "cp950") for w in ("察覈", "藥典", "並護", "事例")]
        for w, enc in good:
            self.assertEqual((w, False), (tr.decode_text(b := w.encode(enc)), tr._raw_untrusted(b, w)), w)
        # P3-1 per-match support is a char-boundary set lookup, so long supported or symbol-heavy inputs stay linear
        for unit, enc, size in (("藥典 ", "cp950", 100000), ("观念 ", "gbk", 100000), ("°№", "cp1251", 40000), ("10°№", "cp1251", 40000), ("«№", "cp1251", 40000)):
            s = (unit.encode(enc) * size)[:size]
            t0 = time.perf_counter()
            tr._cyr_untrusted(s, tr.decode_text(s))
            self.assertLess(time.perf_counter() - t0, 0.5, unit)

    def test_round46_r45_adversarial_regressions(self):
        reset = lambda: (shutil.rmtree(self.mo2 / "mods" / tr.FILL_MOD, ignore_errors=True), shutil.rmtree(self.mo2 / "overwrite", ignore_errors=True), (self.ctx.profile_dir / mt.LEARNED_FILE).unlink(missing_ok=True))
        verify = lambda: fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        gate = lambda name, items: (self.mod(name, {f"{name}.esp": plugin_bytes([group("WEAP", b"".join(record("WEAP", 0x800 + i, [sub("EDID", z(f"R{i}")), sub("FULL", s + b"\0")]) for i, s in enumerate(items)))])}),
                                    self.profile([name], [f"{name}.esp"]))
        reset()

        # P2-1 the 4-byte symbol-final escape needs a GBK/Big5 L1 third byte; P2-2 »-adjacent and mixed °/№ runs and the Cyrillic °С unit are stripped; P2-3 punctuation-mixed Russian is judged after the strip
        p21 = ("Лук°", "Маг°", "Вор°", "Вор№", "Лёд°", "Мёд°", "Сон°", "Мир°", "Нож°", "Бог°", "Дух°", "Дом°", "Два°")
        p22 = ("«Меч»№Вода", "«Лук»№Вода", "«Меч»°Вода", "«№°Вода»", "10°№°Меч", "Вода (°С)", "Урон (°С)", "СНЕГ (°С)", "Амулет (°С)", "Вода °С", "Жара 40°С", "«Лук °С»Меч")
        p23 = ("[Вода] 10°C", "Вода_1 10°C", "[Амулет] 10°C", "[Лук] №№", "Лук_1 °°", "{СНЕГ} 10°C", "[Вода] (°С)")
        raws = [s.encode("cp1251") for s in p21 + p22 + p23]
        for b in raws:
            self.assertTrue(tr._raw_untrusted(b), b)
        gate("Ru46", raws)
        res = self.fill({}, "r46_ru")
        self.install(res, ["Ru46"], ["Ru46.esp"])
        fin_ru = verify()
        self.assertTrue(res["files"] == [] and not fin_ru["ok"] and fin_ru["counts"]["mojibake_left"] >= len(raws), fin_ru["counts"])
        reset()
        # 4-byte symbol-final GBK words, »/° GBK byte pairs (话), B0D1 (把/參) not at a word end or after a lead byte, and bigram-attested CHT words keep trust
        good = [(w, "gbk") for w in ("岩枪", "览前", "中 浪漫", "矮人马铠", "台湾版", "休戚相关", "观念", "鼓舞", "台湾话", "电话", "说话", " 把评", "老鼠把")] + [(w, "cp950") for w in ("察覈", "並護", "還願", " 參並")]
        for w, enc in good:
            self.assertEqual((w, False), (tr.decode_text(b := w.encode(enc)), tr._raw_untrusted(b, w)), w)
        # the widened °/№ strip stays linear on »/°С/№ heavy inputs
        for unit, size in (("»№°", 40000), ("°С", 40000), (" °С", 100000), ("«»№°", 100000), ("»°", 100000), ("10°№", 100000)):
            s = (unit.encode("cp1251") * size)[:size]
            t0 = time.perf_counter()
            tr._CYR_SYM.sub(lambda m: b"\0" * len(m[0]), s)
            tr._cyr_untrusted(s, tr.decode_text(s))
            self.assertLess(time.perf_counter() - t0, 0.5, unit)

    def test_round47_r46_adversarial_regressions(self):
        reset = lambda: (shutil.rmtree(self.mo2 / "mods" / tr.FILL_MOD, ignore_errors=True), shutil.rmtree(self.mo2 / "overwrite", ignore_errors=True), (self.ctx.profile_dir / mt.LEARNED_FILE).unlink(missing_ok=True))
        verify = lambda: fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        gate = lambda name, items: (self.mod(name, {f"{name}.esp": plugin_bytes([group("WEAP", b"".join(record("WEAP", 0x800 + i, [sub("EDID", z(f"R{i}")), sub("FULL", s + b"\0")]) for i, s in enumerate(items)))])}),
                                    self.profile([name], [f"{name}.esp"]))
        reset()

        # P2-1 the raw string keeps the unguarded punct-only check, the stripped one is judged only without bigram support: Big5/GBK words with ]/@ trail bytes beside 0xB0/0xB9 leads keep trust
        good = [(w, "cp950") for w in ("使館過道", "使魔雷電", "使魔過道", "使館雷電", "使魔到達", "使館到達", "還願過道", "使魔團", "使魔墓", "使館圖", "還願對", "並護實", "還願 參", "並護 對", "[察覈]", "察覈_1")]
        good += [(w, "gbk") for w in ("[骨行者]", "骨行者_1", "[云影]", "[修习]", "[修墓]", "[关了]", "[刮伤]", "[浪漫] 关门", "菅野", "紫砂")]
        for w, enc in good:
            self.assertEqual((w, False), (tr.decode_text(b := w.encode(enc)), tr._raw_untrusted(b, w)), w)
        # R46 P2-3 stays blocked; P2-2 «/—/–/… bound °/№ and °с/°К/°Ф units; P2-3 the 4-byte symbol-final escape needs a GBK/Big5 L1 first byte
        p46 = ("[Вода] 10°C", "Вода_1 10°C", "[Амулет] 10°C", "[Лук] №№", "Лук_1 °°", "{СНЕГ} 10°C", "[Вода] (°С)")
        p22 = ("Вода «°С»", "«°С» Вода", "СНЕГ «°С»", "Вода («°С»)", "[Вода] «°С»", "Вода °С«тест»", "Жара °С—Лук", "Жара °С–Лук", "Меч—°С", "Вода (°с)", "Вода °с", "Жара (°с)", "СНЕГ (°с)", "Вода (°К)", "Вода (°Ф)", "Жара°«Лук»", "Жара№«Лук»", "Урон°«Лук»", "СНЕГ№«Лук»", "Меч—№Лук", "Меч–№Лук", "Меч…№Лук", "Лук°–Лук", "Лук°—Лук", "Меч…°С", "Меч–°С")
        p23 = ("всё°", "всё№", "моё°", "моё№", "неё°", "неё№", "чьё°", "чьё№", "льё°", "ЯРЛ°", "ЯРЛ№", "ЭРА°", "ЭРА№", "ШАГ°", "ШАГ№", "ШУМ°", "ШУМ№", "ЮГА°", "ЩИТ°")
        raws = [s.encode("cp1251") for s in p46 + p22 + p23]
        for b in raws:
            self.assertTrue(tr._raw_untrusted(b), b)
        gate("Ru47", raws)
        res = self.fill({}, "r47_ru")
        self.install(res, ["Ru47"], ["Ru47.esp"])
        fin_ru = verify()
        self.assertTrue(res["files"] == [] and not fin_ru["ok"] and fin_ru["counts"]["mojibake_left"] >= len(raws), fin_ru["counts"])
        reset()

    def test_round48_r47_adversarial_regressions(self):
        reset = lambda: (shutil.rmtree(self.mo2 / "mods" / tr.FILL_MOD, ignore_errors=True), shutil.rmtree(self.mo2 / "overwrite", ignore_errors=True), (self.ctx.profile_dir / mt.LEARNED_FILE).unlink(missing_ok=True))
        verify = lambda: fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        gate = lambda name, items: (self.mod(name, {f"{name}.esp": plugin_bytes([group("WEAP", b"".join(record("WEAP", 0x800 + i, [sub("EDID", z(f"R{i}")), sub("FULL", s + b"\0")]) for i, s in enumerate(items)))])}),
                                    self.profile([name], [f"{name}.esp"]))
        reset()

        # P2-1 the 4-byte symbol-final escape needs a GBK L1 third byte too (< 0xD8); P3-2 repeated ° before a °С unit is stripped
        p21 = ("ВАШ°", "НАШ°", "ДУШ°", "ОСЬ°", "КЭШ°", "ТУШ°", "ЛЕЩ°", "ЛЕЩ№", "МОЩ°", "ЕЛЬ°", "КУШ°", "БОЯ°", "ДНЯ°", "ВАШ№", "ДУШ№", "ДНЯ№", "БОЯ№", "ЁРШ°", "ЁРШ№")
        p32 = ("Жара °°С«Лук»", "Вода [°°С]", "Жара °°°С")
        raws = [s.encode("cp1251") for s in p21 + p32]
        for b in raws:
            self.assertTrue(tr._raw_untrusted(b), b)
        gate("Ru48", raws)
        res = self.fill({}, "r48_ru")
        self.install(res, ["Ru48"], ["Ru48.esp"])
        fin_ru = verify()
        self.assertTrue(res["files"] == [] and not fin_ru["ok"] and fin_ru["counts"]["mojibake_left"] >= len(raws), fin_ru["counts"])
        reset()
        # GBK L1 words whose second lead is 0xD7 keep trust
        for w in ("下坠", "岩枪", "览前"):
            self.assertEqual((w, False), (tr.decode_text(b := w.encode("gbk")), tr._raw_untrusted(b, w)), w)
        # the repeated-° strip stays linear, also on one long ° run that fails at its end
        for s in [(u.encode("cp1251") * n)[:n] for u, n in (("°°С", 40000), ("°°С", 100000), (" °°С«", 100000))] + [("Ж" + "°" * 40000 + "Сж").encode("cp1251")]:
            t0 = time.perf_counter()
            tr._CYR_SYM.sub(lambda m: b"\0" * len(m[0]), s)
            tr._cyr_untrusted(s, tr.decode_text(s))
            self.assertLess(time.perf_counter() - t0, 0.5, s[:8])

    def test_round49_r48_adversarial_regressions(self):
        reset = lambda: (shutil.rmtree(self.mo2 / "mods" / tr.FILL_MOD, ignore_errors=True), shutil.rmtree(self.mo2 / "overwrite", ignore_errors=True), (self.ctx.profile_dir / mt.LEARNED_FILE).unlink(missing_ok=True))
        verify = lambda: fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        gate = lambda name, items: (self.mod(name, {f"{name}.esp": plugin_bytes([group("WEAP", b"".join(record("WEAP", 0x800 + i, [sub("EDID", z(f"R{i}")), sub("FULL", s + b"\0")]) for i, s in enumerate(items)))])}),
                                    self.profile([name], [f"{name}.esp"]))
        reset()

        # P2-1 a 4-byte symbol-final escape read as CP950 needs Big5 L1 leads on both characters (< 0xC6)
        p21 = ("МОЁ°", "МОЁ№", "НЕЁ°", "НЕЁ№", "ЧЬЁ°", "ЧЬЁ№", "Чьё°", "Чьё№", "ЁЖУ°", "ЁЖУ№", "ЁЛК°", "БАК°", "БАР№", "ДАЙ°", "ДАР№", "ВИН°", "ГУЛ°", "ГУТ°", "ЛИВ°")
        raws = [s.encode("cp1251") for s in p21]
        for b in raws:
            self.assertTrue(tr._raw_untrusted(b), b)
        gate("Ru49", raws)
        res = self.fill({}, "r49_ru")
        self.install(res, ["Ru49"], ["Ru49.esp"])
        fin_ru = verify()
        self.assertTrue(res["files"] == [] and not fin_ru["ok"] and fin_ru["counts"]["mojibake_left"] >= len(raws), fin_ru["counts"])
        reset()
        # Big5 L1 pairs whose highest lead is 0xC5 and GBK L1 pairs whose highest lead is 0xD7 keep trust
        for w, enc in (("鷗羅", "cp950"), ("阪酈", "cp950"), ("下坠", "gbk")):
            self.assertEqual((w, False), (tr.decode_text(b := w.encode(enc)), tr._raw_untrusted(b, w)), w)

    def test_m4_live_profile_regressions(self):
        reset = lambda: (shutil.rmtree(self.mo2 / "mods" / tr.FILL_MOD, ignore_errors=True), (self.ctx.profile_dir / mt.LEARNED_FILE).unlink(missing_ok=True))
        verify = lambda: fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / "none.json", glyphs=None)
        fill = lambda d, name: (tr.save_dictionary(self.ctx.profile_dir / mt.LEARNED_FILE, d), self.fill(d, name))[1]
        # B1: a CHT patch-won WRLD another fill borrows as a parent is not re-emitted alone and unchanged by the patch fill
        world, cell = (lambda full: record("WRLD", 0x800, [sub("EDID", z("W0")), sub("FULL", z(full))])), record("CELL", 0x801, [sub("EDID", z("C1"))])
        self.mod("WA", {"WA.esp": plugin_bytes([group("WRLD", world("World") + group(U32(0x800), cell, 1))])})
        self.mod("WX", {"WX.esp": plugin_bytes([group("WRLD", world("World") + group(U32(0x800), cell + group(U32(0x801), group(U32(0x801), record("REFR", 0x01000803, [sub("FULL", z("Marker"))]), 8), 6), 1))], masters=["WA.esp"])})
        self.mod(tr.CONFLICT_PATCH_MOD, {f"{tr.CONFLICT_PATCH_MOD}.esp": plugin_bytes([group("WRLD", world("天際"))], masters=["WA.esp"])})
        mods, plugins = [tr.CONFLICT_PATCH_MOD, "WX", "WA"], ["WA.esp", "WX.esp", f"{tr.CONFLICT_PATCH_MOD}.esp"]
        reset()
        self.profile(mods, plugins)
        res = fill({"Marker": "標記"}, "m4_patch")
        self.assertEqual(["WX.esp"], [f["source"] for f in res["files"]])
        self.install(res, mods, plugins)
        fin = verify()
        self.assertTrue(fin["ok"], (fin["counts"], fin["gate_problems"]))
        reset()
        # B2: Shift-JIS smart quotes inside ASCII English prose are trusted as ASCII quotes; kana, kanji, cp1252 mixes and bare quotes are not
        for raw, txt in ((b"I always said \x81eRelease me\x81f, friend.", "I always said 'Release me', friend."), (b"He said \x81gHello there\x81h to me.", 'He said "Hello there" to me.'),
                         (b"near Journeyman\x81fs Nook.", "near Journeyman's Nook.")):
            self.assertEqual((txt, False), (tr.decode_text(raw), tr._raw_untrusted(raw, txt)), raw)
        for raw in (b"abc \x81e def ghi", b"Hello world \x81e\x81e\x81e", b"I said \x81eHello\x81f \x82\xa0 there friend", b"Caf\xe9 said \x81eHi\x81f to you",
                    b"I said \x81eHello\x81f and \x81\x41 bye", b"\x81\x81eRelease me now", b"\x93\xfa\x96\x7b\x8c\xea", b"\x81eHi\x81f"):
            self.assertTrue(tr._raw_untrusted(raw), raw)
        self.mod("Sj", {"Sj.esp": plugin_bytes([group("BOOK", record("BOOK", 0x800, [sub("EDID", z("B0")), sub("FULL", z("Journal")), sub("DESC", b"I always said \x81eRelease me\x81f, friend.\0")]))])})
        self.profile(["Sj"], ["Sj.esp"])
        res = fill({"Journal": "日誌", "I always said 'Release me', friend.": "我總是說「放我走」，朋友。"}, "m4_sjis")
        self.assertEqual("我總是說「放我走」，朋友。", texts(Path(res["files"][0]["path"]))[("BOOK", 0x800, "DESC", 0)])
        self.install(res, ["Sj"], ["Sj.esp"])
        fin = verify()
        self.assertTrue(fin["ok"] and fin["counts"]["mojibake_left"] == 0, (fin["counts"], fin["gate_problems"]))
        # B5: an official master string that left an untranslated English block (Update.esm 0x30D2 shape) falls back to the official Chinese text with owner terms
        prose = ("The Daedric Scourge of the Archmage Syrabane is one of the most popular relics of myth and fable. In Tamriel's ancient history, Syrabane saved all of the "
                 "continent by judicious use of his ring and the power it gave him over the forces of magic and the wills of men.")
        part, en = f"<p>魔族災禍</p>[pagebreak]<p>{prose}</p>", f"<p>Daedric Scourge</p>[pagebreak]<p>{prose}</p>"
        cn_map, en_map = {7: "<p>魔族災禍</p>[pagebreak]<p>魔族災禍是大法師賽拉班最受歡迎的神話聖物之一。</p>".encode()}, {7: en.encode()}
        exp = "<p>魔神災禍</p>[pagebreak]<p>魔神災禍是大法師賽拉班最受歡迎的神話聖物之一。</p>"
        self.assertEqual(exp, tr._repair_string(7, part.encode(), {}, cn_map, en_map))
        self.assertEqual((None, None, None), (tr._repair_string(7, part.encode(), {}, cn_map, en_map, surface="plugin"), tr._repair_string(7, part.encode(), {}, {7: part.encode()}, en_map),
                                              tr._repair_string(7, "<p>魔族災禍</p><p>Daedric Scourge of the Deadlands</p>".encode(), {}, cn_map, en_map)))
        # P1-1: [pagebreak] tags, scattered proper nouns and one quoted English line never make a completed CHT book look untranslated
        book = "<p>蛆蟲之王 曼尼馬克</p>" + "".join(f"[pagebreak]<p>第{i}頁，死靈法師之王的故事。</p>" for i in range(15))
        quote = "<p>白河環繞的大城就此動工：</p><p>Thus began the building of the Great City, circled by the running of the White River...</p><p>這是古老的傳說。</p>"
        for t in (book + "<p>Mannimarco Arkay</p>", book.replace("[pagebreak]", "[PageBreak]") + "<p>Mannimarco</p>", quote):
            self.assertIsNone(tr._repair_string(9, t.encode(), {}, {9: book.replace("[pagebreak]", "").encode()}, {9: ("<p>King of Worms</p>" + "[pagebreak]<p>Page.</p>" * 15).encode()}), t)
        # P1-2: the partial-English branch takes the official Chinese text even when the dictionary holds another CHT string for the English source
        self.assertEqual(exp, tr._repair_string(7, part.encode(), {en: "<p>魔神災禍</p>[pagebreak]<p>另一個翻譯版本的內容。</p>"}, cn_map, en_map))
        # P2-1: an official Chinese entry that is blank, punctuation, digits, ASCII, kana or hangul never overwrites the string
        for bad in (b"   ", b"---", b"12345", b"OK", "テスト".encode(), "테스트".encode()):
            self.assertIsNone(tr._repair_string(7, part.encode(), {}, {7: bad}, en_map), bad)
        src = ts.strings_file([(7, part), (8, "鐵劍")], "dlstrings")
        data, changed = tr.repair_corrupted_strings(src, "dlstrings", {}, cn_map, en_map)
        info = {"surface": "localized_strings", "relative": "Strings/update_english.dlstrings", "source": "unused", "source_sha256": tr.sha256_bytes(src), "sha256": tr.sha256_bytes(data)}
        with mock.patch.object(tr, "_official_bsa_strings", lambda *a: (cn_map, en_map)):
            self.assertEqual(({7: exp}, {("strings/update_english.dlstrings", 7): (part, exp)}), (changed, tr._validated_resource_targets("strings/update_english.dlstrings", info, data, changed, {}, src, game=self.base)))
            # P1-2 end to end: build and final verification agree on the official text although the learned dictionary maps the English source elsewhere
            reset()
            self.mod("Upd", {"Update.esm": plugin_bytes([group("BOOK", record("BOOK", 0x800, [sub("EDID", z("B7")), sub("DESC", U32(7))]))], localized=True), "Strings/Update_english.dlstrings": src})
            self.profile(["Upd"], ["Update.esm"])
            res = fill({en: "<p>魔神災禍</p>[pagebreak]<p>另一個翻譯版本的內容。</p>"}, "m4_partial")
            out = next(r["path"] for r in res["resource_files"] if r["relative"].casefold() == "strings/update_english.dlstrings")
            self.assertEqual(exp, tr.decode_text(tr.parse_strings(Path(out).read_bytes(), "dlstrings")[7]))
            self.install(res, ["Upd"], ["Update.esm"])
            fin = verify()
            self.assertTrue(fin["ok"] and not fin["gate_problems"] and not any("UNVERIFIED_FILL_OVERRIDE" in p for p in fin["gate_problems"]), (fin["counts"], fin["gate_problems"]))
            reset()
        # B3/B4: CompareEquipmentNG keyInfo is localised and SkyUI $SKI_INFO1{key} help tokens are allowlisted exactly
        self.assertEqual("(總計 : T, 平均 : A, 最大 : M)", tr._ce_value_target("keyInfo", "(Total : T, Average : A, Max : M)"))
        al = fs.load_allowlist()[0]
        mcm = lambda t: {"surface": "mcm_config", "plugin": "mcm/config/skyui_se/config.json", "text": t}
        self.assertEqual((True, True, False), (fs._allowed(mcm("$SKI_INFO1{Space}"), al) is not None, fs._allowed(mcm("$3D Item"), al) is not None, fs._allowed(mcm("$SKI_INFO1{Press Space now}"), al) is not None))


if __name__ == "__main__":
    unittest.main()

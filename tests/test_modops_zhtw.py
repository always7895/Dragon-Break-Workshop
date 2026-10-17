"""zh-TW queue: deterministic validator, queue export/import and the optional local translator (M08)."""
import contextlib
import hashlib
import http.server
import io
import json
import struct
import tempfile
import threading
import unittest
import zlib
from pathlib import Path
from unittest import mock

from mo2fixture import fake_tasklist, make_mo2, modops, run

ROOT = Path(__file__).resolve().parents[1]
TMOD = "CHT - Updated Mod Translations"
TR = "Interface/Translations/Mod_english.txt"
RULES = {"schema": "modops.rules.v1", "translation_mod": TMOD, "glossary": {"Dragonborn": "龍裔"},
         "untranslatable": ["\\$\\w+", "[\\W\\d_]*"], "zhtw_terms": {"默認": "預設", "圖標": "圖示"}, "zhtw_terms_ok": ["地圖標"]}


def tr(rows):
    return modops.translation_bytes(rows)


def bsa(files, archive_flags=0x3):
    """A minimal v105 BSA with directory and file names; data stored as is."""
    import struct
    folders = {}
    for path, data in files.items():
        d, _, f = path.lower().rpartition("\\")
        folders.setdefault(d, []).append((f, data))
    header = 36
    records = len(folders) * 24
    blocks = b""
    for d, entries in folders.items():
        blocks += bytes([len(d) + 1]) + d.encode() + b"\0" + b"\0" * (16 * len(entries))
    names = b"".join(f.encode() + b"\0" for entries in folders.values() for f, _ in entries)
    data_at = header + records + len(blocks) + len(names)
    out_records, out_blocks, payload = b"", b"", b""
    for d, entries in folders.items():
        out_records += struct.pack("<QIIQ", 0, len(entries), 0, 0)
        out_blocks += bytes([len(d) + 1]) + d.encode() + b"\0"
        for f, data in entries:
            out_blocks += struct.pack("<QII", 0, len(data), data_at + len(payload))
            payload += data
    count = sum(len(e) for e in folders.values())
    head = b"BSA\0" + struct.pack("<IIIIIIIHH", 105, 36, archive_flags, len(folders), count, 0, len(names), 0, 0)
    return head + out_records + out_blocks + names + payload


class ValidatorTests(unittest.TestCase):
    rules = dict(modops.RULES_DEFAULTS, **{k: v for k, v in RULES.items() if k != "schema"})

    def check(self, source, target):
        return modops.validate_translation(source, target, self.rules)

    def test_table(self):
        cases = [
            ("Take %d items", "拿取 %d 件物品", []),
            ("Take %d items", "拿取物品", ["PLACEHOLDER"]),
            ("Open {0} of {name}", "開啟 {name} 的 {0}", []),
            ("Show <font color='#FF0000'>danger</font>", "顯示危險", ["PLACEHOLDER", "LENGTH_RATIO"]),
            ("Settings", "这个设定", ["SIMPLIFIED"]),
            ("Take all", "Take all", ["NO_CJK"]),
            ("The Dragonborn comes", "英雄降臨", ["GLOSSARY:Dragonborn"]),
            ("The Dragonborn comes", "龍裔降臨", []),
            ("$HK10", "$HK10", []),
            ("Line one\\nLine two", "第一行\\n第二行", []),
            ("Line one\\nLine two", "第一行\n第二行", ["PLACEHOLDER", "RAW_CONTROL"]),
            ("Name", "名\t稱", ["RAW_CONTROL"]),
            (" padded", "填充", ["WHITESPACE"]),
            ("A very long sentence about many things in the game world", "長", ["LENGTH_RATIO"]),
            ("Hi", "這是一段非常非常長而且完全不必要的翻譯文字", ["LENGTH_RATIO"]),
            ("Enable", "", ["EMPTY"]),
            ("50% damage", "50%傷害", []),
            # 2026-09-27: Mainland terms in the SkyUI overlay (默認值, 圖標); 地圖標記 (map marker) only contains 圖標.
            ("Default: {}", "默認值：{}", ["MAINLAND:默認"]),
            ("Default: {}", "預設值：{}", []),
            ("Icon Size", "圖標大小", ["MAINLAND:圖標"]),
            ("Map Markers", "地圖標記", []),
        ]
        for source, target, expected in cases:
            with self.subTest(source=source, target=target):
                self.assertEqual(self.check(source, target), expected)

    def test_shipped_terms_leave_taiwan_usage_alone(self):
        # Review 2026-09-27: 保存, 打開, 重置, 消息, 信息 and 設置 are also correct Taiwan words, so the shipped map holds only
        # terms without a Taiwan use; these phrases must pass with the production rules.
        rules = modops.load_rules(str(ROOT / "config" / "modops-rules.json"))
        for text in ("食物保存期限", "打開寶箱", "重置技能點數", "設置營地", "帝國常規軍", "禁用魔法", "最新消息", "地圖標記：最大尺寸",
                     "增加載重上限", "世界面臨毀滅", "酒館菜單"):  # second review: cross-word matches of kept terms
            with self.subTest(text=text):
                self.assertEqual(modops.mainland_terms(text, rules), [])
        self.assertEqual(modops.mainland_terms("地圖標記與圖標大小，默認值", rules), ["默認", "圖標"])  # a mask covers only its phrase

    def test_term_rules_are_validated(self):
        for bad in ({"默認": ""}, {"設置": "設置值"}, ["默認"], {"": "預設"}):
            with self.subTest(bad=bad):
                with self.assertRaises(modops.ModopsError):
                    modops._term_map(bad, "zhtw_terms")
        with self.assertRaises(modops.ModopsError):
            modops._phrases([""], "zhtw_terms_ok")

    def test_added_simplified_characters_are_not_in_big5(self):
        legacy = set("与听")  # in the original list, kept although Big5 has them
        for ch in sorted(modops.SIMPLIFIED_ONLY - legacy):
            with self.subTest(ch=ch):
                with self.assertRaises(UnicodeEncodeError):
                    ch.encode("cp950")


class QueueTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.rules = self.tmp / "rules.json"
        self.rules.write_text(json.dumps(RULES), encoding="utf-8")
        self.guard = fake_tasklist("")
        self.guard.__enter__()
        self.mo2 = make_mo2(self.tmp, mods={
            TMOD: {"meta.ini": "[General]\n"},
            "Overlay": {TR: tr([("$A", "拿取"), ("$B", "Take all"), ("$C", "这个"), ("$D", "Open"), ("$E", "$HK10")])},
            "Mod": {TR: tr([("$A", "Take"), ("$B", "Take all")])}},
            profiles={"QA": {"modlist": f"+{TMOD}\n+Overlay\n+Mod\n"}})

    def tearDown(self):
        self.guard.__exit__(None, None, None)
        self._tmp.cleanup()

    def cli(self, *argv):
        out = self.tmp / "stage.json"
        code = run(["--mo2", str(self.mo2), "--rules", str(self.rules), "--report", str(out), *argv])
        return code, json.loads(out.read_text(encoding="utf-8"))

    def export(self, name="queue.jsonl", *extra):
        code, _ = self.cli("zhtw-queue", "export", "--profile", "QA", "--out", str(self.tmp / name), *extra)
        self.assertEqual(code, 0)
        return [json.loads(l) for l in (self.tmp / name).read_text(encoding="utf-8").splitlines()]

    def test_export_rows_and_stable_ids(self):
        rows = self.export()
        self.assertEqual([(r["key"], r["source"], r["mod"]) for r in rows], [("$B", "Take all", "Overlay"), ("$C", "这个", "Overlay"),
                                                                              ("$D", "Open", "Overlay")])
        self.assertEqual(rows[0]["id"], modops.queue_id("interface/translations/mod_english.txt", "$B"))
        self.export("again.jsonl")
        self.assertEqual((self.tmp / "queue.jsonl").read_bytes(), (self.tmp / "again.jsonl").read_bytes())

    def test_export_queues_mainland_terms(self):
        (self.mo2 / "mods" / "Overlay" / TR).write_bytes(tr([("$A", "拿取"), ("$B", "全部拿取"), ("$F", "默認值：{}"),
                                                          ("$G", "地圖標記")]))  # keeps Mod's $A/$B, so none is lost
        rows = self.export()
        self.assertEqual([(r["key"], r["source"]) for r in rows], [("$F", "默認值：{}")])
        code, stage = self.cli("zhtw-check", "--profile", "QA")
        self.assertEqual(code, 0)
        self.assertIn("1 Mainland-term", " ".join(f["detail"] for f in stage["findings"] if f["code"] == "ZHTW_UNTRANSLATED"))

    def test_keys_lost_to_an_older_winning_copy_come_back(self):
        # 2026-09-27: an older zh-TW translate_english.txt won and hid 160 keys ($CREATIONS showed raw on the main menu).
        self.rules.write_text(json.dumps(RULES | {"translation_overlays": ["Overlay"]}), encoding="utf-8")
        (self.mo2 / "mods" / "Mod" / TR).write_bytes(tr([("$A", "Take"), ("$Z", "創作"), ("$K", "12"), ("$N", "New option")]))
        rows = {r["key"]: r for r in self.export()}
        self.assertEqual({k: (rows[k]["source"], rows[k]["current"]) for k in ("$Z", "$K", "$N")},
                         {"$Z": ("創作", None), "$K": ("12", None), "$N": ("New option", None)})  # a code is lost too
        code, stage = self.cli("zhtw-check", "--profile", "QA")
        self.assertIn("ZHTW_KEYS_LOST", [f["code"] for f in stage["findings"]])
        done = self.tmp / "done.jsonl"
        done.write_text("".join(json.dumps(rows[k] | {"target": rows[k]["source"]}, ensure_ascii=False) + "\n" for k in ("$Z", "$K")),
                        encoding="utf-8")
        code, _ = self.cli("zhtw-queue", "import", "--profile", "QA", "--in", str(done), "--apply")
        self.assertEqual(code, 0)
        merged = dict(modops.read_translation(self.mo2 / "mods" / TMOD / TR))
        self.assertEqual((merged["$Z"], merged["$K"], merged["$C"]), ("創作", "12", "这个"))  # the winner's other keys stay
        rules = modops.load_rules(self.rules)
        self.assertEqual([x["key"] for x in modops.lost_translation_keys(self.mo2, "QA", rules)], ["$N"])

    def test_a_key_the_mod_retired_stays_retired(self):
        # Review 2026-09-27: overlay-sync drops keys the mod no longer has; a key left only in an older overlay is not lost.
        self.rules.write_text(json.dumps(RULES | {"translation_overlays": ["Overlay"]}), encoding="utf-8")
        (self.mo2 / "mods" / TMOD / TR).parent.mkdir(parents=True, exist_ok=True)
        (self.mo2 / "mods" / TMOD / TR).write_bytes(tr([("$A", "拿取"), ("$B", "全部拿取")]))  # synced to Mod's keys
        rules = modops.load_rules(self.rules)
        self.assertEqual(modops.lost_translation_keys(self.mo2, "QA", rules), [])  # Overlay's $C/$D/$E are retired keys
        # A game-owned file has no copy outside the overlays: the lowest-priority copy is the authority.
        base = "Interface/Translate_ENGLISH.txt"
        (self.mo2 / "mods" / "Overlay" / base).write_bytes(tr([("$CREATIONS", "創作"), ("$OK", "確定")]))
        (self.mo2 / "mods" / TMOD / base).write_bytes(tr([("$OK", "確定")]))
        self.assertEqual([(x["key"], x["value"]) for x in modops.lost_translation_keys(self.mo2, "QA", rules)], [("$CREATIONS", "創作")])

    def test_game_keys_come_from_the_interface_bsa(self):
        # Nordic UI ships an older translate_english.txt; the game's own copy in Skyrim - Interface.bsa decides which keys
        # the game needs ($CREATIONS showed raw on 2026-09-27).
        game = self.tmp / "game"
        (game / "Data").mkdir(parents=True)
        (game / "Data" / "Skyrim - Interface.bsa").write_bytes(bsa({"interface\\translate_english.txt": tr([("$CREATIONS", "CREATIONS"),
                                                                                                            ("$OK", "OK")])}))
        (self.mo2 / "ModOrganizer.ini").write_text("[General]\ngamePath=@ByteArray(" + str(game).replace("\\", "\\\\") + ")\n",
                                                  encoding="utf-8")
        self.assertEqual(modops.mo2_game_dir(self.mo2), game)
        base = "Interface/Translate_ENGLISH.txt"
        (self.mo2 / "mods" / "Mod" / base).write_bytes(tr([("$OK", "OK"), ("$ModKey", "Mod text")]))  # the mod's older copy
        (self.mo2 / "mods" / "Overlay" / base).write_bytes(tr([("$OK", "確定"), ("$ModKey", "模組文字")]))
        rules = modops.load_rules(self.rules) | {"translation_overlays": ["Overlay"]}
        self.assertEqual([(x["key"], x["value"], x["from"]) for x in modops.lost_translation_keys(self.mo2, "QA", rules)],
                         [("$CREATIONS", "CREATIONS", "Skyrim - Interface.bsa")])
        good = bsa({"interface\\translate_english.txt": tr([("$CREATIONS", "CREATIONS")])})
        # Second review: a compressed entry, a truncated payload or cut-off records must fail closed, never read as fewer keys.
        into_header = bytearray(good)
        import struct
        struct.pack_into("<I", into_header, 36 + 24 + 1 + len("interface") + 1 + 12, 0)  # the file record's data offset -> 0
        for broken in (bsa({"interface\\translate_english.txt": b"x"}, archive_flags=0x7), good[:-4], good[:60], bytes(into_header)):
            (game / "Data" / "Skyrim - Interface.bsa").write_bytes(broken)
            with self.assertRaises(modops.ModopsError) as ctx:
                modops.game_translation(self.mo2)
            self.assertEqual(ctx.exception.code, "BSA_UNSUPPORTED")

    def test_an_empty_authority_still_retires_keys(self):
        # Second review: the mod's copy with no keys is still the authority; the older overlay's $Retired stays out.
        self.rules.write_text(json.dumps(RULES | {"translation_overlays": ["Overlay"]}), encoding="utf-8")
        (self.mo2 / "mods" / TMOD / TR).parent.mkdir(parents=True, exist_ok=True)
        (self.mo2 / "mods" / TMOD / TR).write_bytes(tr([]))
        (self.mo2 / "mods" / "Mod" / TR).write_bytes(tr([]))
        (self.mo2 / "mods" / "Overlay" / TR).write_bytes(tr([("$Retired", "舊選項")]))
        (self.mo2 / "profiles" / "QA" / "modlist.txt").write_text(f"+{TMOD}\n+Mod\n+Overlay\n", encoding="utf-8")  # the overlay lowest
        self.assertEqual(modops.lost_translation_keys(self.mo2, "QA", modops.load_rules(self.rules)), [])

    def test_an_untranslatable_text_stays_exactly_as_it_is(self):
        rules = dict(modops.RULES_DEFAULTS, untranslatable=["Shift|Control|Alt", "[\\W\\d_]*"])
        self.assertEqual(modops.validate_translation("Shift", "Shift", rules), [])
        self.assertEqual(modops.validate_translation("Shift", "Alt", rules), ["UNTRANSLATABLE_CHANGED"])
        self.assertEqual(modops.validate_translation("12", "99", rules), ["UNTRANSLATABLE_CHANGED"])

    def test_export_adds_overlay_sync_leftovers_once(self):
        log = self.tmp / "overlay-log.json"
        file = "interface/translations/other_english.txt"
        log.write_text(json.dumps({"schema": "modops.overlay-log.v1", "queue": [
            {"file": file, "mod": TMOD, "key": "$X", "source": "New option", "current": "New option"},
            {"file": "interface/translations/mod_english.txt", "mod": TMOD, "key": "$B", "source": "Take all"}]}), encoding="utf-8")
        rows = self.export("queue.jsonl", "--from", str(log))
        self.assertEqual([r["key"] for r in rows], ["$B", "$C", "$D", "$X"])

    def test_import_merges_by_key_and_keeps_other_lines(self):
        rows = self.export()
        good = [r | {"target": t} for r, t in zip(rows, ["全部拿取", "這個", "Open"])]  # the last one is still English
        (self.tmp / "translated.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in good), encoding="utf-8")
        code, stage = self.cli("zhtw-queue", "import", "--profile", "QA", "--in", str(self.tmp / "translated.jsonl"), "--apply")
        self.assertEqual((code, stage["status"]), (3, "NEEDS_HUMAN"))
        written = self.mo2 / "mods" / TMOD / TR
        self.assertEqual(modops.read_translation(written), [("$A", "拿取"), ("$B", "全部拿取"), ("$C", "這個"), ("$D", "Open"), ("$E", "$HK10")])
        base = (self.mo2 / "mods" / "Overlay" / TR).read_bytes().decode("utf-16").split("\r\n")
        now = written.read_bytes().decode("utf-16").split("\r\n")
        self.assertEqual([base[i] for i in (0, 3, 4)], [now[i] for i in (0, 3, 4)])  # untouched keys stay identical
        left = [json.loads(l) for l in (self.tmp / "translated.remaining.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual([(r["key"], r["errors"]) for r in left], [("$D", ["NO_CJK"])])
        self.assertIn("VALIDATED_NOT_REVIEWED", [f["code"] for f in stage["findings"]])
        # a second import merges into the translation mod's own copy and leaves its other keys alone
        fix = [left[0] | {"target": "開啟"}]
        (self.tmp / "fix.jsonl").write_text(json.dumps(fix[0], ensure_ascii=False) + "\n", encoding="utf-8")
        code, _ = self.cli("zhtw-queue", "import", "--profile", "QA", "--in", str(self.tmp / "fix.jsonl"), "--apply")
        self.assertEqual(code, 0)
        self.assertEqual(modops.read_translation(written)[3], ("$D", "開啟"))
        self.assertEqual(modops.read_translation(written)[1], ("$B", "全部拿取"))

    def test_import_rejects_a_changed_id(self):
        row = self.export()[0] | {"target": "全部拿取", "key": "$Other"}
        (self.tmp / "t.jsonl").write_text(json.dumps(row, ensure_ascii=False) + "\n", encoding="utf-8")
        code, _ = self.cli("zhtw-queue", "import", "--profile", "QA", "--in", str(self.tmp / "t.jsonl"), "--apply")
        self.assertEqual(code, 3)
        self.assertFalse((self.mo2 / "mods" / TMOD / TR).exists())


def packed_bsa(members, version=105, compressed=False, embedded=False):
    """Minimal hash-sorted writer from test_modops_packed, plus literal LZ4 frames for v105."""
    codec = modops.toolkit_sibling("localization_binary")
    folders = {}
    for path, data in members.items():
        folder, name = path.replace("/", "\\").rsplit("\\", 1)
        span = data
        if compressed:
            if version == 104:
                payload = zlib.compress(data)
            else:
                # One genuinely LZ4-coded all-literal block, with a checked frame descriptor.
                length = len(data)
                block = bytes([min(length, 15) << 4])
                if length >= 15:
                    block += b"\xff" * ((length - 15) // 255) + bytes([(length - 15) % 255])
                block += data
                descriptor = b"\x60\x40"
                payload = (b"\x04\x22\x4d\x18" + descriptor + bytes([(codec.xxh32(descriptor) >> 8) & 255])
                           + struct.pack("<I", len(block)) + block + b"\0" * 4)
            span = struct.pack("<I", len(data)) + payload
        if embedded:
            raw_name = (folder + "\\" + name).encode("ascii")
            span = bytes([len(raw_name)]) + raw_name + span
        folders.setdefault(folder, []).append((name, span))
    ordered = [(folder, sorted(rows, key=lambda row: codec.lookup_hash(row[0], True)))
               for folder, rows in sorted(folders.items(), key=lambda row: codec.lookup_hash(row[0], False))]
    names = b"".join(name.encode("ascii") + b"\0" for _, rows in ordered for name, _ in rows)
    folder_names = sum(len(folder.encode("ascii")) + 1 for folder, _ in ordered)
    block_at = 36 + len(ordered) * (16 if version == 104 else 24)
    data_at = block_at + folder_names + len(ordered) + 16 * len(members) + len(names)
    flags = 0x3 | (0x4 if compressed else 0) | (0x100 if embedded else 0)
    head = struct.pack("<4s7I2H", b"BSA\0", version, 36, flags, len(ordered), len(members), folder_names, len(names), 0, 0)
    records, blocks, payload = bytearray(), bytearray(), bytearray()
    for folder, rows in ordered:
        folder_hash = codec.lookup_hash(folder, False)
        if version == 104:
            records += struct.pack("<QII", folder_hash, len(rows), block_at + len(names))
        else:
            records += struct.pack("<QIIII", folder_hash, len(rows), 0, block_at + len(names), 0)
        raw_folder = folder.encode("ascii") + b"\0"
        block = bytearray(bytes([len(raw_folder)]) + raw_folder)
        for name, span in rows:
            block += struct.pack("<QII", codec.lookup_hash(name, True), len(span), data_at + len(payload))
            payload += span
        block_at += len(block)
        blocks += block
    return head + bytes(records) + bytes(blocks) + names + bytes(payload)


class PackedQueueTests(unittest.TestCase):
    plugin = b"TES4" + b"\0" * 20

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.tmp = Path(temp.name)
        self.data = self.tmp / "game" / "Data"
        self.data.mkdir(parents=True)
        patch = mock.patch.object(modops, "GAME_DATA", self.data)
        patch.start()
        self.addCleanup(patch.stop)
        guard = fake_tasklist("")
        guard.__enter__()
        self.addCleanup(guard.__exit__, None, None, None)
        self.rules = self.tmp / "rules.json"
        self.rules.write_text(json.dumps(RULES), encoding="utf-8")
        self.count = 0
        self.setup_mods()

    def setup_mods(self, mods=None, plugins="*Foo.esp\n", order=None):
        self.count += 1
        mods = {TMOD: {}, **(mods if mods is not None else {"Packed": {
            "Foo.esp": self.plugin, "Foo.bsa": packed_bsa({TR: tr([("$A", "Open"), ("$B", "Take all")])})}})}
        self.mo2 = make_mo2(self.tmp / str(self.count), mods=mods, profiles={"QA": {
            "modlist": "".join("+" + name + "\n" for name in (order or mods)), "plugins": plugins}})

    def cli(self, *argv):
        out = self.tmp / "stage.json"
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            code = run(["--mo2", str(self.mo2), "--rules", str(self.rules), "--report", str(out), *argv])
        return code, json.loads(out.read_text(encoding="utf-8"))

    def export(self, packed=True, *extra):
        queue = self.tmp / "queue.jsonl"
        code, stage = self.cli("zhtw-queue", "export", "--profile", "QA", "--out", str(queue),
                               *(["--packed"] if packed else []), *extra)
        self.assertEqual(code, 0, stage)
        return modops.read_jsonl(queue), stage

    def import_rows(self, rows, packed=True):
        path = self.tmp / "done.jsonl"
        modops.write_jsonl(path, rows)
        code, stage = self.cli("zhtw-queue", "import", "--profile", "QA", "--in", str(path), "--apply",
                               *(["--packed"] if packed else []))
        remaining = self.tmp / "done.remaining.jsonl"
        return code, stage, modops.read_jsonl(remaining) if remaining.is_file() else None

    def test_compressed_v104_v105_embedded_casefold_round_trip(self):
        member = "InTerFace/TransLations/MOD_ENGLISH.TXT"
        for version in (104, 105):
            with self.subTest(version=version):
                archive = packed_bsa({member: tr([("$A", "Open"), ("$B", "Take all")])}, version, True, True)
                self.setup_mods({"Packed": {"Foo.esp": self.plugin, "Foo.bsa": archive}}, order=["Packed", TMOD])
                rows, _ = self.export()
                self.assertEqual(len(rows), 2)
                self.assertEqual(rows[0]["file"], TR.lower())
                self.assertEqual(rows[0]["origin"], "packed")
                self.assertEqual(rows[0]["member"], member)
                self.assertEqual(rows[0]["archive"], {"mod": "Packed", "rel": "Foo.bsa", "bytes": len(archive),
                                                     "sha256": hashlib.sha256(archive).hexdigest()})
                code, stage = self.cli("zhtw-check", "--profile", "QA", "--packed")
                self.assertEqual(code, 0)
                self.assertIn("ZHTW_UNTRANSLATED", [f["code"] for f in stage["findings"]])
                code, stage, left = self.import_rows([rows[0] | {"target": "開啟"}])
                self.assertEqual((code, left), (0, []), stage)
                written = modops.find_ci(self.mo2 / "mods" / TMOD, member)
                self.assertEqual(written.read_bytes(), tr([("$A", "開啟"), ("$B", "Take all")]))
                self.assertIn("VALIDATED_NOT_REVIEWED", [f["code"] for f in stage["findings"]])
                self.assertTrue(Path(stage["rollback"]["snapshot"]).is_dir())
                self.assertEqual((self.mo2 / "mods" / "Packed" / "Foo.bsa").read_bytes(), archive)

    def test_loose_wins_even_below_packed_mod(self):
        self.setup_mods({"Packed": {"Foo.esp": self.plugin, "Foo.bsa": packed_bsa({TR: tr([("$A", "Packed")])})},
                         "Loose": {TR: tr([("$A", "Loose")])}})
        rows, _ = self.export()
        self.assertEqual([(r["source"], r["mod"]) for r in rows], [("Loose", "Loose")])
        self.assertNotIn("origin", rows[0])
        self.assertEqual(self.import_rows([rows[0] | {"target": "鬆散"}])[0], 0)

    def test_plugin_order_beats_mod_priority(self):
        self.setup_mods({"HigherMod": {"Foo.esp": self.plugin, "Foo.bsa": packed_bsa({TR: tr([("$A", "Earlier")])})},
                         "LowerMod": {"Bar.esp": self.plugin, "Bar.bsa": packed_bsa({TR: tr([("$A", "Later")])})}},
                        plugins="*Foo.esp\n*Bar.esp\n")
        rows, _ = self.export()
        self.assertEqual((rows[0]["source"], rows[0]["archive"]["mod"]), ("Later", "LowerMod"))

    def test_same_archive_name_uses_mo2_priority_and_ignores_shadowed_corruption(self):
        self.setup_mods({"Top": {"Foo.esp": self.plugin, "fOo.BSA": packed_bsa({TR: tr([("$A", "Visible")])})},
                         "Low": {"Foo.bsa": b"broken"}})
        rows, _ = self.export()
        self.assertEqual((rows[0]["source"], rows[0]["archive"]["mod"]), ("Visible", "Top"))

    def test_textures_association_and_non_bsa_suffix_filter(self):
        self.setup_mods({"Packed": {"Foo.esp": self.plugin, "Foo - Textures.bsa": packed_bsa({TR: tr([("$A", "Open")])}),
                                   "Foo.zip": b"broken", "Foo.ba2": b"broken"}})
        layer = modops.toolkit_sibling("container_layer")
        with mock.patch.object(layer, "_candidate_stems", wraps=layer._candidate_stems) as stems:
            rows, _ = self.export()
        self.assertEqual(rows[0]["archive"]["rel"], "Foo - Textures.bsa")
        self.assertEqual([c.args[0] for c in stems.call_args_list], ["Foo - Textures.bsa"])

    def test_same_plugin_and_multi_association_are_ambiguous(self):
        raw = packed_bsa({TR: tr([("$A", "Open")])})
        for files, active, reason in (
                ({"Foo.bsa": raw, "Foo - Textures.bsa": raw}, "*Foo.esp\n", "SAME_PLUGIN"),
                ({"Foo.bsa": raw, "Foo.esm": self.plugin}, "*Foo.esm\n*Foo.esp\n", "MULTI_ASSOCIATED"),
                ({"Foo - Textures.bsa": raw, "Foo - Textures.esp": self.plugin},
                 "*Foo.esp\n*Foo - Textures.esp\n", "MULTI_ASSOCIATED")):
            with self.subTest(reason=reason, active=active):
                self.setup_mods({"Packed": {"Foo.esp": self.plugin, **files}}, plugins=active)
                rows, stage = self.export()
                self.assertEqual(rows, [])
                finding = next(f for f in stage["findings"] if f["code"] == "ZHTW_PACKED_AMBIGUOUS")
                self.assertEqual(finding["severity"], "warn")
                self.assertIn(reason, finding["detail"])

    def test_inactive_and_unstarred_plugins_are_excluded(self):
        for plugins in ("", "Foo.esp\n"):
            with self.subTest(plugins=plugins):
                self.setup_mods({"Packed": {"Foo.esp": self.plugin, "Foo.bsa": b"broken"}}, plugins=plugins)
                self.assertEqual(self.export()[0], [])

    def test_plugin_provider_presence_controls_packed_rank(self):
        for archive in ("Foo.bsa", "Foo - Textures.bsa"):
            for provider in ("missing", "disabled", "enabled", "data"):
                with self.subTest(archive=archive, provider=provider):
                    self.data.joinpath("fOo.EsP").unlink(missing_ok=True)
                    self.setup_mods({"Packed": {archive: packed_bsa({TR: tr([("$A", "Open")])})},
                                     "Provider": {"fOo.EsP": self.plugin} if provider in ("disabled", "enabled") else {},
                                     "Other": {"Bar.esp": self.plugin, "Bar.bsa": packed_bsa({TR: tr([("$A", "Earlier")])})}},
                                    plugins="*Bar.esp\n*FOO.esp\n")
                    (self.mo2 / "profiles" / "QA" / "modlist.txt").write_text(
                        f"+{TMOD}\n+Packed\n+Other\n" + ("+" if provider == "enabled" else "-") + "Provider\n", encoding="utf-8")
                    if provider == "data":
                        self.data.joinpath("fOo.EsP").write_bytes(self.plugin)
                    rows, stage = self.export()
                    ambiguous = [f for f in stage["findings"] if f["code"] == "ZHTW_PACKED_AMBIGUOUS"]
                    if provider in ("missing", "disabled"):
                        self.assertEqual(rows, [])  # the unresolved archive also blocks the other packed copy
                        self.assertEqual([(f["subject"], f["severity"], f["detail"]) for f in ambiguous],
                                         [(TR.lower(), "warn", "plugin missing; packed copies skipped")])
                    else:
                        self.assertEqual([(r["source"], r["archive"]["rel"]) for r in rows], [("Open", archive)])
                        self.assertEqual(ambiguous, [])

    def test_ccc_order_presence_filter_and_shared_plugin_helper(self):
        self.data.joinpath("Skyrim.esm").write_bytes(self.plugin)
        (self.data.parent / "Skyrim.ccc").write_text("Missing.esl\nCC2.esl\nCC1.esl\n", encoding="utf-8")
        self.setup_mods({"CC": {"CC1.esl": self.plugin, "CC2.esl": self.plugin,
                         "CC1.bsa": packed_bsa({TR: tr([("$A", "Winner")])}),
                         "CC2.bsa": packed_bsa({TR: tr([("$A", "Earlier")])}), "Missing.bsa": b"broken"}},
                        plugins="*CC1.esl\n*CC2.esl\n")
        self.assertEqual(modops.plugin_load_list(self.mo2, "QA")[3], ["Skyrim.esm", "CC2.esl", "CC1.esl"])
        with mock.patch.object(modops, "plugin_load_list", wraps=modops.plugin_load_list) as shared:
            self.assertEqual(modops.plugin_problems(self.mo2, "QA", [])[0], [])
            rows, _ = self.export()
        self.assertEqual(shared.call_count, 2)
        self.assertEqual(rows[0]["source"], "Winner")

    def test_master_order_warning(self):
        self.setup_mods({"Packed": {"Foo.esp": self.plugin, "Late.esm": self.plugin}}, plugins="*Foo.esp\n*Late.esm\n")
        _, stage = self.export()
        warning = next(f for f in stage["findings"] if f["code"] == "ZHTW_PACKED_MASTER_ORDER")
        self.assertEqual((warning["severity"], warning["subject"]), ("warn", "Late.esm"))

    def test_ini_listed_inactive_archive_blocks_lower_packed_copy(self):
        self.setup_mods({"Packed": {"Foo.esp": self.plugin, "Foo.bsa": packed_bsa({TR: tr([("$A", "Open")])}),
                                   "Other.bsa": packed_bsa({TR: tr([("$A", "Unknown")])})}})
        (self.mo2 / "profiles" / "QA" / "SkyrimCustom.ini").write_text("[Archive]\nsResourceArchiveList=Other.bsa\n", encoding="utf-8")
        rows, stage = self.export()
        self.assertEqual(rows, [])
        self.assertTrue(any(f["code"] == "ZHTW_PACKED_AMBIGUOUS" and "INI-listed" in f["detail"] for f in stage["findings"]))

    def test_base_master_and_ini_subfolder_limits(self):
        self.data.joinpath("Skyrim.esm").write_bytes(self.plugin)
        self.setup_mods({"Packed": {"Skyrim.bsa": packed_bsa({TR: tr([("$A", "Base")])}), "sub/Other.bsa": b"bad"}}, plugins="")
        (self.mo2 / "profiles" / "QA" / "Skyrim.ini").write_text("[Archive]\nsResourceArchiveList=sub/Other.bsa\n", encoding="utf-8")
        rows, stage = self.export()
        self.assertEqual(rows, [])
        self.assertTrue(any(f["code"] == "ZHTW_PACKED_AMBIGUOUS" and "LOAD_UNKNOWN" in f["detail"] for f in stage["findings"]))

    def test_unreadable_ini_fails_whole_command(self):
        (self.mo2 / "profiles" / "QA" / "Skyrim.ini").write_bytes(b"[Archive]\nsResourceArchiveList=\xff")
        code, stage = self.cli("zhtw-queue", "export", "--profile", "QA", "--packed", "--out", str(self.tmp / "absent.jsonl"))
        self.assertEqual(code, 1)
        self.assertEqual(stage["findings"][-1]["code"], "ZHTW_PACKED_UNREADABLE")
        self.assertFalse((self.tmp / "absent.jsonl").exists())

    def test_all_unreadable_including_multi_and_ini_are_reported_before_writes(self):
        self.setup_mods({"Packed": {"Foo.esp": self.plugin, "Foo.bsa": b"broken", "Multi.esm": self.plugin,
                                   "Multi.esp": self.plugin, "Multi.bsa": b"broken", "Ini.bsa": b"broken"}},
                        plugins="*Multi.esm\n*Multi.esp\n*Foo.esp\n")
        (self.mo2 / "profiles" / "QA" / "Skyrim.ini").write_text("[Archive]\nsResourceArchiveList=Ini.bsa\n", encoding="utf-8")
        row = {"id": modops.queue_id(TR, "$A"), "file": TR, "key": "$A", "source": "Open", "target": "開啟"}
        modops.write_jsonl(self.tmp / "done.jsonl", [row])
        for cmd in (("zhtw-check",), ("zhtw-queue", "export", "--out", str(self.tmp / "out.jsonl")),
                    ("zhtw-queue", "import", "--in", str(self.tmp / "done.jsonl"), "--apply")):
            with self.subTest(cmd=cmd):
                code, stage = self.cli(*cmd, "--profile", "QA", "--packed")
                self.assertEqual(code, 1)
                finding = stage["findings"][-1]
                self.assertEqual(finding["code"], "ZHTW_PACKED_UNREADABLE")
                for name in ("Foo.bsa", "Multi.bsa", "Ini.bsa"):
                    self.assertIn("Packed/" + name, finding["detail"])
        self.assertFalse((self.tmp / "out.jsonl").exists())
        self.assertFalse((self.tmp / "done.remaining.jsonl").exists())
        self.assertEqual(list((self.mo2 / "mods" / TMOD).iterdir()), [])

    def test_extraction_decode_and_run_budgets_fail_closed(self):
        codec = modops.toolkit_sibling("localization_binary")
        for patch in (mock.patch.object(modops, "ZHTW_PACKED_META_LIMIT", 1),
                      mock.patch.object(modops, "ZHTW_PACKED_READ_LIMIT", 1),
                      mock.patch.object(modops, "ZHTW_PACKED_INDEX_LIMIT", 0),
                      mock.patch.object(codec, "MAX_FILES", 0),
                      mock.patch.object(codec, "extract_members", side_effect=codec.CodecError("LZ4_FRAME", "broken"))):
            with patch:
                code, stage = self.cli("zhtw-queue", "export", "--profile", "QA", "--packed", "--out", str(self.tmp / "out.jsonl"))
                self.assertEqual(code, 1)
                self.assertEqual(stage["findings"][-1]["code"], "ZHTW_PACKED_UNREADABLE")
                self.assertFalse((self.tmp / "out.jsonl").exists())
        (self.mo2 / "mods" / "Packed" / "Foo.bsa").write_bytes(packed_bsa({TR: b"\xff\xfeX"}))
        code, stage = self.cli("zhtw-check", "--profile", "QA", "--packed")
        self.assertEqual((code, stage["findings"][-1]["code"]), (1, "ZHTW_PACKED_UNREADABLE"))

    def test_invalid_utf8_member_refuses_whole_command_before_writes(self):
        loose = "Interface/Translations/A_english.txt"
        row = {"id": modops.queue_id(loose, "$A"), "file": loose, "key": "$A", "source": "Open", "target": "開啟"}
        modops.write_jsonl(self.tmp / "done.jsonl", [row])
        for data in (b"$B\tTake all\xff\n", b"\xef\xbb\xbf$B\tTake all\xff\n"):
            self.setup_mods({"Loose": {loose: tr([("$A", "Open")])},
                             "Packed": {"Foo.esp": self.plugin, "Foo.bsa": packed_bsa({TR: data})}})
            for cmd in (("zhtw-check", "--json", str(self.tmp / "check.json")),
                        ("zhtw-queue", "export", "--out", str(self.tmp / "out.jsonl")),
                        ("zhtw-queue", "import", "--in", str(self.tmp / "done.jsonl"), "--apply")):
                with self.subTest(data=data, cmd=cmd):
                    code, stage = self.cli(*cmd, "--profile", "QA", "--packed")
                    self.assertEqual(code, 1)
                    finding = stage["findings"][-1]
                    self.assertEqual(finding["code"], "ZHTW_PACKED_UNREADABLE")
                    self.assertIn("Packed/Foo.bsa", finding["detail"])
                    self.assertIn("utf-8", finding["detail"])
                    for name in ("check.json", "out.jsonl", "done.remaining.jsonl"):
                        self.assertFalse((self.tmp / name).exists())
                    self.assertEqual(list((self.mo2 / "mods" / TMOD).iterdir()), [])
                    self.assertEqual((self.mo2 / "mods" / "Loose" / loose).read_bytes(), tr([("$A", "Open")]))
                    self.assertEqual((self.mo2 / "mods" / "Packed" / "Foo.bsa").read_bytes(), packed_bsa({TR: data}))

    def test_grouped_scan_hash_extract_once_per_archive(self):
        other = "Interface/Translations/Other_english.txt"
        self.setup_mods({"Packed": {"Foo.esp": self.plugin, "Foo.bsa": packed_bsa({TR: tr([("$A", "Open")]), other: tr([("$B", "Close")])})}})
        codec = modops.toolkit_sibling("localization_binary")
        with mock.patch.object(codec, "scan_archive", wraps=codec.scan_archive) as scan, \
                mock.patch.object(codec, "extract_members", wraps=codec.extract_members) as extract, \
                mock.patch.object(modops, "sha256_file", wraps=modops.sha256_file) as hashes:
            code, _ = self.cli("zhtw-check", "--profile", "QA", "--packed")
        self.assertEqual(code, 0)
        self.assertEqual((scan.call_count, extract.call_count), (1, 1))
        self.assertEqual(len(extract.call_args.args[3]), 2)
        self.assertEqual(len([c for c in hashes.call_args_list if Path(c.args[0]).suffix.lower() == ".bsa"]), 1)

    def test_binding_missing_tampered_and_without_flag(self):
        row = self.export()[0][0] | {"target": "開啟"}
        mutations = [(dict(row, archive=None), True, "PACKED_BINDING_MISSING"),
                     ({k: v for k, v in row.items() if k not in ("origin", "archive", "member")}, True, "PACKED_BINDING_MISSING"),
                     (row | {"archive": row["archive"] | {"bytes": True}}, True, "PACKED_BINDING_MISSING"),
                     (row | {"archive": row["archive"] | {"rel": "Other.bsa"}}, True, "PACKED_WINNER_CHANGED"),
                     (row | {"member": "Interface/Translations/Other_english.txt"}, True, "PACKED_WINNER_CHANGED"),
                     (row | {"archive": row["archive"] | {"sha256": "0" * 64}}, True, "ARCHIVE_CHANGED"),
                     (row, False, "PACKED_NEEDS_FLAG")]
        for changed, packed, expected in mutations:
            with self.subTest(expected=expected, changed=changed):
                code, _, left = self.import_rows([changed], packed)
                self.assertEqual((code, left[0]["errors"]), (3, [expected]))
                self.assertEqual(list((self.mo2 / "mods" / TMOD).iterdir()), [])
        # Even one stray reserved field on a loose row requires the opt-in.
        for field in ("origin", "archive", "member"):
            loose = {k: v for k, v in row.items() if k not in ("origin", "archive", "member")} | {field: None}
            self.assertEqual(self.import_rows([loose], False)[2][0]["errors"], ["PACKED_NEEDS_FLAG"])

    def test_changed_archive_or_current_winner_is_refused(self):
        row = self.export()[0][0] | {"target": "開啟"}
        path = self.mo2 / "mods" / "Packed" / "Foo.bsa"
        path.write_bytes(packed_bsa({TR: tr([("$A", "Shut"), ("$B", "Take all")])}))
        self.assertEqual(self.import_rows([row])[2][0]["errors"], ["ARCHIVE_CHANGED"])
        other = self.mo2 / "mods" / "Packed"
        (other / "Bar.esp").write_bytes(self.plugin)
        (other / "Bar.bsa").write_bytes(packed_bsa({TR: tr([("$A", "Later")])}))
        (self.mo2 / "profiles" / "QA" / "plugins.txt").write_text("*Foo.esp\n*Bar.esp\n", encoding="utf-8")
        self.assertEqual(self.import_rows([row])[2][0]["errors"], ["PACKED_WINNER_CHANGED"])
        loose = other / TR
        loose.parent.mkdir(parents=True)
        loose.write_bytes(tr([("$A", "Loose")]))
        self.assertEqual(self.import_rows([row])[2][0]["errors"], ["PACKED_WINNER_CHANGED"])

    def test_own_packed_copy_without_a_baseline_never_loses_origin(self):
        self.setup_mods({TMOD: {"Foo.esp": self.plugin, "Foo.bsa": packed_bsa({TR: tr([("$A", "Open")])})}})
        row = self.export()[0][0] | {"target": "開啟"}
        self.assertEqual(row["origin"], "packed")
        self.assertEqual(self.import_rows([row], False)[2][0]["errors"], ["PACKED_NEEDS_FLAG"])
        self.assertEqual(self.import_rows([row])[2][0]["errors"], ["PACKED_WINNER_CHANGED"])
        self.assertIsNone(modops.find_ci(self.mo2 / "mods" / TMOD, TR))

    def test_second_import_and_export_after_own_loose_copy_keep_binding(self):
        rows = self.export()[0]
        code, _, left = self.import_rows([rows[0] | {"target": "開啟"}, rows[1] | {"target": "English"}])
        self.assertEqual(code, 3)
        self.assertEqual(left[0]["archive"], rows[1]["archive"])
        again = self.export()[0]
        self.assertEqual(len(again), 1)
        self.assertEqual(again[0]["archive"], rows[1]["archive"])
        self.assertEqual(self.import_rows([left[0] | {"target": "全部拿取"}])[0], 0)
        self.assertEqual(modops.read_translation(self.mo2 / "mods" / TMOD / TR), [("$A", "開啟"), ("$B", "全部拿取")])
        (self.mo2 / "mods" / "Packed" / "Foo.bsa").write_bytes(packed_bsa({TR: tr([("$A", "Different")])}))
        self.assertEqual(self.import_rows([left[0] | {"target": "全部拿取"}])[2][0]["errors"], ["ARCHIVE_CHANGED"])

    def test_loose_overlay_uses_packed_authority_for_lost_keys(self):
        self.rules.write_text(json.dumps(RULES | {"translation_overlays": ["Overlay"]}), encoding="utf-8")
        self.setup_mods({"Overlay": {TR: tr([("$A", "開啟")])}, "Packed": {
            "Foo.esp": self.plugin, "Foo.bsa": packed_bsa({TR: tr([("$A", "Open"), ("$New", "New option")])})}})
        rows = self.export()[0]
        self.assertEqual([(r["key"], r["current"]) for r in rows], [("$New", None)])
        self.assertNotIn("origin", rows[0])  # the lost-key row is unbound because its baseline is the loose overlay
        self.assertEqual(self.import_rows([rows[0] | {"target": "新選項"}])[0], 0)
        self.assertEqual(modops.read_translation(self.mo2 / "mods" / TMOD / TR), [("$A", "開啟"), ("$New", "新選項")])

    def test_packed_overlay_is_not_authority_and_lost_row_binds_packed_baseline(self):
        self.rules.write_text(json.dumps(RULES | {"translation_overlays": ["Overlay"]}), encoding="utf-8")
        self.setup_mods({TMOD: {TR: tr([("$A", "開啟")])}, "Overlay": {
            "Bar.esp": self.plugin, "Bar.bsa": packed_bsa({TR: tr([("$A", "Open"), ("$Retired", "Old")])})},
            "Packed": {"Foo.esp": self.plugin, "Foo.bsa": packed_bsa({TR: tr([("$A", "Open"), ("$New", "New option")])})}},
            plugins="*Foo.esp\n*Bar.esp\n")
        rows = self.export()[0]
        self.assertEqual([r["key"] for r in rows], ["$New"])
        self.assertEqual((rows[0]["current"], rows[0]["origin"], rows[0]["archive"]["mod"]), (None, "packed", "Overlay"))
        self.assertEqual(self.import_rows([rows[0] | {"target": "新選項"}])[0], 0)

    def test_translate_english_keeps_game_authority_and_lost_row_binding(self):
        base = "interface/translate_english.txt"
        self.setup_mods({"Packed": {"Foo.esp": self.plugin, "Foo.bsa": packed_bsa({base: tr([("$OK", "確定")])})}})
        (self.data / "Skyrim - Interface.bsa").write_bytes(bsa({base.replace("/", "\\"): tr([("$OK", "OK"), ("$NEW", "New option")])}))
        (self.mo2 / "ModOrganizer.ini").write_text("[General]\ngamePath=" + str(self.data.parent) + "\n", encoding="utf-8")
        rows = self.export()[0]
        self.assertEqual([(r["key"], r["current"], r["origin"]) for r in rows], [("$NEW", None, "packed")])
        self.assertEqual(self.import_rows([rows[0] | {"target": "新選項"}])[0], 0)

    def test_from_log_packed_rows_are_dropped_at_export(self):
        log = self.tmp / "overlay.json"
        log.write_text(json.dumps({"schema": "modops.overlay-log.v1", "queue": [
            {"file": TR, "mod": TMOD, "key": "$LogOnly", "source": "Extra"}]}), encoding="utf-8")
        rows, stage = self.export(True, "--from", str(log))
        self.assertNotIn("$LogOnly", [r["key"] for r in rows])
        self.assertIn("PACKED_FROM_UNSUPPORTED", [f["code"] for f in stage["findings"]])

    def test_flag_absent_queue_check_and_overlay_bytes_match_legacy(self):
        self.setup_mods({"Loose": {TR: tr([("$A", "Open"), ("$B", "確定")])}, "Packed": {"Foo.esp": self.plugin, "Foo.bsa": b"unreadable"}})
        rows, _ = self.export(False)
        expected = {"id": modops.queue_id(TR, "$A"), "file": TR.lower(), "mod": "Loose", "key": "$A", "source": "Open", "current": "Open"}
        self.assertEqual((self.tmp / "queue.jsonl").read_bytes(), (json.dumps(expected, ensure_ascii=False) + "\n").encode("utf-8"))
        out = self.tmp / "check.json"
        self.assertEqual(self.cli("zhtw-check", "--profile", "QA", "--json", str(out))[0], 0)
        expected_check = [{"file": TR.lower(), "mod": "Loose", "strings": 2, "english": 1, "simplified": 0, "mainland": 0, "examples": ["$A"]}]
        self.assertEqual(out.read_bytes(), (json.dumps(expected_check, ensure_ascii=False, indent=1) + "\n").encode("utf-8"))
        self.assertEqual(self.import_rows([rows[0] | {"target": "開啟"}], False)[0], 0)
        self.assertEqual((self.mo2 / "mods" / TMOD / TR).read_bytes(), tr([("$A", "開啟"), ("$B", "確定")]))
        self.assertEqual((self.tmp / "done.remaining.jsonl").read_bytes(), b"")

    def test_rules_boolean_default_and_cycle_both_flags(self):
        self.assertIs(modops.load_rules(self.rules)["zhtw_packed"], False)
        for bad in (1, "false", None, []):
            with self.assertRaises(modops.ModopsError):
                modops.load_rules(data=json.dumps(RULES | {"zhtw_packed": bad}).encode())
        for enabled in (False, True):
            with self.subTest(enabled=enabled):
                self.rules.write_text(json.dumps(RULES | {"zhtw_packed": enabled}), encoding="utf-8")
                cycle = modops.CycleRun({"mo2": str(self.mo2), "rules": str(self.rules), "evidence": str(self.tmp), "qa_profile": "QA"}, None)
                calls = []

                def step(entry, name, argv):
                    calls.append((name, argv))
                    entry["status"] = "PASS"
                    if name in ("zhtw-export", "zhtw-translate"):
                        Path(argv[argv.index("--out") + 1]).write_bytes(b"{}\n")

                with mock.patch.object(cycle, "step", side_effect=step), mock.patch.dict(modops.os.environ,
                        {"MODOPS_LLM_BASE_URL": "http://127.0.0.1:1", "MODOPS_LLM_MODEL": "not-called"}):
                    cycle.stage_zhtw(cycle.entry("zhtw"))
                self.assertEqual([name for name, _ in calls], ["zhtw-export", "zhtw-translate", "zhtw-import"])
                self.assertEqual(["--packed" in argv for _, argv in calls], [enabled, False, enabled])


class Stub(http.server.BaseHTTPRequestHandler):
    replies: list = []
    seen: list = []

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])).decode("utf-8"))
        Stub.seen.append((self.path, body))
        content = Stub.replies.pop(0) if Stub.replies else "[]"
        data = json.dumps({"choices": [{"message": {"content": content}}], "usage": {"prompt_tokens": 10, "completion_tokens": 5}}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


class TranslateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = http.server.HTTPServer(("127.0.0.1", 0), Stub)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.url = f"http://127.0.0.1:{cls.server.server_address[1]}/v1"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.rules = self.tmp / "rules.json"
        self.rules.write_text(json.dumps(RULES), encoding="utf-8")
        file = "interface/translations/mod_english.txt"
        self.rows = [{"id": modops.queue_id(file, k), "file": file, "mod": "Overlay", "key": k, "source": s, "current": s}
                     for k, s in (("$A", "Take %d items"), ("$B", "Open"))]
        (self.tmp / "queue.jsonl").write_text("".join(json.dumps(r) + "\n" for r in self.rows), encoding="utf-8")
        Stub.replies, Stub.seen = [], []
        self.guard = fake_tasklist("")
        self.guard.__enter__()

    def tearDown(self):
        self.guard.__exit__(None, None, None)
        self._tmp.cleanup()

    def translate(self, *extra, model="local-model", url=None):
        out = self.tmp / "stage.json"
        code = run(["--rules", str(self.rules), "--report", str(out), "zhtw-translate", "--in", str(self.tmp / "queue.jsonl"),
                    "--out", str(self.tmp / "translated.jsonl"), "--endpoint", url or self.url, "--model", model, *extra])
        return code, json.loads(out.read_text(encoding="utf-8"))

    def answers(self, *targets):
        return json.dumps([{"id": r["id"], "target": t} for r, t in zip(self.rows, targets)], ensure_ascii=False)

    def result(self):
        done = [json.loads(l) for l in (self.tmp / "translated.jsonl").read_text(encoding="utf-8").splitlines()]
        left = [json.loads(l) for l in (self.tmp / "translated.remaining.jsonl").read_text(encoding="utf-8").splitlines()]
        return [(r["key"], r["target"]) for r in done], [(r["key"], r["errors"]) for r in left]

    def test_valid_array_in_a_chatty_reply(self):
        Stub.replies = ["Here you go:\n```json\n" + self.answers("拿取 %d 件物品", "開啟") + "\n```"]
        code, stage = self.translate()
        self.assertEqual(code, 0)
        self.assertEqual(self.result(), ([("$A", "拿取 %d 件物品"), ("$B", "開啟")], []))
        path, body = Stub.seen[0]
        self.assertEqual((path, body["temperature"], body["model"]), ("/v1/chat/completions", 0, "local-model"))
        usage = json.loads(next(f for f in stage["findings"] if f["code"] == "LLM_USAGE")["detail"])
        self.assertEqual((usage["requests"], usage["prompt_tokens"], usage["completion_tokens"], usage["cost_usd"]), (1, 10, 5, 0))

    def test_thinking_is_switched_off_only_with_the_flag(self):
        # SX1: the xor 1.2 sidecar's llama-server serves /v1/chat/completions on loopback; MODOPS_LLM_NO_THINKING=1 keeps its reasoning block out of the answer
        for value, expected in ((None, False), ("1", True), ("0", False), ("true", False), ("", False), (" 1", False)):
            with self.subTest(flag=value):
                for name in ("translated.jsonl", "translated.remaining.jsonl", "stage.json"):
                    (self.tmp / name).unlink(missing_ok=True)
                Stub.replies, Stub.seen = [self.answers("拿取 %d 件物品", "開啟")], []
                with mock.patch.dict(modops.os.environ, {"MODOPS_LLM_NO_THINKING": value or ""}):
                    if value is None:
                        modops.os.environ.pop("MODOPS_LLM_NO_THINKING")
                    code, stage = self.translate()
                self.assertEqual(code, 0)
                path, body = Stub.seen[0]
                self.assertEqual((path, body["model"], body["temperature"]), ("/v1/chat/completions", "local-model", 0))
                if expected:
                    self.assertEqual(body["chat_template_kwargs"], {"enable_thinking": False})
                else:
                    self.assertNotIn("chat_template_kwargs", body)

    def test_packed_fields_pass_through_success_retry_remaining_and_untranslatable(self):
        binding = {"origin": "packed", "archive": {"mod": "Packed", "rel": "Foo.bsa", "bytes": 100, "sha256": "a" * 64},
                   "member": TR}
        kept = {"id": modops.queue_id(TR, "$K"), "file": TR.lower(), "key": "$K", "source": "12", "current": None}
        self.rows = [r | binding for r in self.rows] + [kept | binding]
        modops.write_jsonl(self.tmp / "queue.jsonl", self.rows)
        Stub.replies = [self.answers("拿取 %d 件物品", "English"), self.answers("拿取 %d 件物品", "English")]
        self.assertEqual(self.translate()[0], 3)
        done = modops.read_jsonl(self.tmp / "translated.jsonl")
        left = modops.read_jsonl(self.tmp / "translated.remaining.jsonl")
        self.assertEqual(({r["key"] for r in done}, {r["key"] for r in left}), ({"$A", "$K"}, {"$B"}))
        for row in done + left:
            self.assertEqual({k: row[k] for k in binding}, binding)
        modops.write_jsonl(self.tmp / "queue.jsonl", left)
        Stub.replies = [json.dumps([{"id": left[0]["id"], "target": "開啟"}], ensure_ascii=False)]
        self.assertEqual(self.translate()[0], 0)
        self.assertEqual({k: modops.read_jsonl(self.tmp / "translated.jsonl")[0][k] for k in binding}, binding)

    def test_one_bad_row_is_retried_once(self):
        Stub.replies = [self.answers("拿取物品", "開啟"), json.dumps([{"id": self.rows[0]["id"], "target": "拿取 %d 件物品"}], ensure_ascii=False)]
        code, _ = self.translate()
        self.assertEqual((code, len(Stub.seen)), (0, 2))
        self.assertIn("PLACEHOLDER", Stub.seen[1][1]["messages"][1]["content"])
        self.assertEqual(self.result()[0], [("$A", "拿取 %d 件物品"), ("$B", "開啟")])

    def test_an_untranslatable_row_is_kept_and_never_sent(self):
        # Review 2026-09-27: a lost key's code ("12") must come back unchanged, not as whatever the model answers.
        file = "interface/translations/mod_english.txt"
        code_row = {"id": modops.queue_id(file, "$K"), "file": file, "mod": "Overlay", "key": "$K", "source": "12", "current": None}
        (self.tmp / "queue.jsonl").write_text("".join(json.dumps(r) + "\n" for r in self.rows + [code_row]), encoding="utf-8")
        Stub.replies = [self.answers("拿取 %d 件物品", "開啟")]
        code, _ = self.translate()
        self.assertEqual(code, 0)
        self.assertIn(("$K", "12"), self.result()[0])
        self.assertNotIn("$K", Stub.seen[0][1]["messages"][1]["content"])

    def test_malformed_reply_keeps_the_rows_queued(self):
        Stub.replies = ["I cannot do that", "[{broken"]
        code, stage = self.translate()
        self.assertEqual((code, stage["status"], len(Stub.seen)), (3, "NEEDS_HUMAN", 2))
        self.assertEqual(self.result(), ([], [("$A", ["NO_ANSWER", "NO_ANSWER_ON_RETRY"]), ("$B", ["NO_ANSWER", "NO_ANSWER_ON_RETRY"])]))

    def test_any_model_allowed_remote_host_and_endpoint_down(self):
        # the owner lifted the Qwen/Terra ban (2026-09-26): model names are never refused
        for model in ("Qwen2.5-7B-Instruct", "terra-mini"):
            self.assertNotIn("MODEL_FORBIDDEN", [f["code"] for f in self.translate(model=model)[1]["findings"]])
        Stub.seen.clear()  # the refused remote hosts below must not reach any endpoint
        code, stage = self.translate(url="http://203.0.113.5:5000/v1")
        self.assertEqual((code, stage["findings"][0]["code"]), (1, "ENDPOINT_NOT_LOCAL"))
        self.assertEqual(self.translate(url="http://192.168.1.20:5000/v1")[1]["findings"][0]["code"], "ENDPOINT_NOT_LOCAL")
        self.assertEqual(Stub.seen, [])
        closed = http.server.HTTPServer(("127.0.0.1", 0), Stub)
        port = closed.server_address[1]
        closed.server_close()
        code, stage = self.translate(url=f"http://127.0.0.1:{port}/v1")
        self.assertEqual((code, stage["findings"][0]["code"]), (1, "ENDPOINT_UNREACHABLE"))

    def test_refused_while_the_game_runs(self):
        with fake_tasklist('"SkyrimSE.exe","1234","Console","1","2,000,000 K"\n'):
            code, stage = self.translate()
        self.assertEqual((code, stage["status"]), (4, "DEFER"))
        self.assertEqual(Stub.seen, [])


if __name__ == "__main__":
    unittest.main()

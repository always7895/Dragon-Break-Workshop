"""zh-TW queue: deterministic validator, queue export/import and the optional local translator (M08)."""
import http.server
import json
import tempfile
import threading
import unittest
from pathlib import Path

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

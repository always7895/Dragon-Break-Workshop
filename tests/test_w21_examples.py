"""W21: the mistakes of 2026-12-23 and 24 as pairs (the right case passes, the wrong one is caught) and what must hold whatever the hidden variables are:
letter case, order of the input, line ends, file times, compressed records, a second run."""
import contextlib, io, itertools, json, os, random, struct, unittest, zlib
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from _helpers import U32, group, plugin_bytes, record, sub, z
from fixture import FakeMO2, modops, put
import modops_finalscan as fs, modops_rules as rules, modops_sort as true, modops_translate as tr
SEEDS = range(24)
quiet = lambda: contextlib.redirect_stdout(io.StringIO())
mixed = lambda rng, s: "".join(rng.choice((c.upper(), c.lower())) for c in s)
def weapons(rng, count=4):
    """{form: {tag: value}}: what a small plugin says."""
    return {0x01000800 + i: {"EDID": z(f"W{i}"), "FULL": z(f"Sword {rng.random()}"), "DATA": U32(rng.randrange(9999)), "CTDA": bytes(rng.randrange(256) for _ in range(32)), "TNAM": U32(rng.randrange(1 << 32)), "DESC": z("Sharp")} for i in range(count)}
def build(rows, *, packed=False, masters=("Skyrim.esm",)):
    def one(form, fields):
        body = b"".join(sub(t, v) for t, v in fields.items())
        return record("WEAP", form, [struct.pack("<I", len(body)) + zlib.compress(body)] if packed else [body], *([0x40000] if packed else []))
    return plugin_bytes([group("WEAP", b"".join(one(f, v) for f, v in rows.items()))], masters=list(masters))
class Texts(FakeMO2, unittest.TestCase):
    def test_a_text_file_holds_every_line_of_its_copies_and_keeps_the_words_of_the_top_one(self):
        rel, u16 = "interface/translations/x_english.txt", lambda rows, end: b"\xff\xfe" + "".join(f"{k}\t{v}{end}" for k, v in rows).encode("utf-16-le")
        for seed in SEEDS:
            rng, chain, all_keys = random.Random(seed), [], {}
            for level in range(rng.randint(1, 4)):  # low to high
                rows = [(mixed(rng, f"$Key{k}"), f"{level}-{k}") for k in rng.sample(range(9), rng.randint(0, 6))]
                put(path := self.base / f"{seed}-{level}/X_english.txt", u16(rows, rng.choice(("\r\n", "\n"))))
                chain.append((f"M{level}", path)), all_keys.update({k.casefold(): v for k, v in rows})
            sc = SimpleNamespace(providers={rel: [*chain, (tr.FILL_MOD, put(self.base / f"{seed}-fill/X_english.txt", u16([("$Invented", "no")], "\n")) or self.base / f"{seed}-fill/X_english.txt")]})
            top = chain[-1][1]
            got = tr._parse_translation_txt_data(tr.translation_source(sc, rel, top))
            self.assertEqual(all_keys, got, seed)  # none lost, none invented, the higher copy speaks
            put(top, tr.translation_source(sc, rel, top))
            self.assertEqual(top.read_bytes(), tr.translation_source(sc, rel, top), seed)
    def test_only_the_letter_case_of_a_known_font_changes(self):
        from test_finalscan_v140 import define_font, swf
        for seed in SEEDS:
            rng = random.Random(seed)
            put(lib := self.base / "Interface/Ui.swf", swf(rng.choice((b"FWS", b"CWS")), define_font("龍", name="Wqy-MicroHei"), define_font("a", name="Plain")))
            known, other = mixed(rng, "wqy-microhei"), rng.choice(("Other", "Wqy", "Wqy-MicroHei-Bold"))
            config = f'fontlib "Interface\\Ui.swf"\r\nmap "$A" = "{known}" Normal\r\nmap "$B" = "{other}" Bold\r\nvalidNameChars " wqy-microhei"\r\n'.encode()
            data, changed = tr._exact_font_names(config, lambda rel: ("M", lib))
            self.assertEqual(config.replace(b'= "' + known.encode(), b'= "Wqy-MicroHei'), data, seed)
            self.assertEqual({known: "Wqy-MicroHei"} if known != "Wqy-MicroHei" else {}, changed)
            self.assertEqual((data, {}), tr._exact_font_names(data, lambda rel: ("M", lib)))
        self.assertEqual((config, {}), tr._exact_font_names(config, lambda rel: None))  # an unreadable library changes nothing
    def test_translating_a_script_never_renames_anything_in_it(self):
        from test_t32_pex_notifications import make_pex
        for seed in SEEDS:
            rng = random.Random(seed)
            tab, state = rng.choice(("General", "Main Menu", "Combat")), rng.choice(("General", "Main", "Idle"))
            names = [b"Menu", b"OnPageReset", b"a_page", b"::temp0", tab.encode(), b"AddHeaderOption", b"self", b"Hello there", state.encode(), b"GotoState"]
            code = [(15, [(1, 3), (1, 2), (2, 4)]), (23, [(1, 5), (1, 6), (1, 3), (3, 1), (2, 7)]), (23, [(1, 9), (1, 6), (1, 3), (3, 1), (2, 8)])]
            raw = make_pex(names, functions=[(1, code), (8, [])])  # a function carries the name of the state
            out, changed = tr.fill_pex_notifications(raw, "Menu", {"General": "一般", "Main Menu": "主選單", "Combat": "戰鬥", "Hello there": "哈囉", "Main": "主要", "Idle": "閒置"})
            self.assertEqual({"Hello there"} | ({tab} - {state}), set(changed), (seed, tab, state))
            self.assertEqual(tr._pex_parse(raw)[2], tr._pex_parse(out)[2])
            self.assertEqual(len(tr._pex_string_table(raw)[1]), len(tr._pex_string_table(out)[1]))
class Order(FakeMO2, unittest.TestCase):
    def test_any_change_but_a_text_makes_a_copy_unfit(self):
        for seed in SEEDS:
            rng = random.Random(seed)
            put(base := self.base / "a.esp", build(rows := weapons(rng), packed=rng.random() < .5))
            copy, form = self.base / "b.esp", rng.choice(list(rows))
            def look(change=None, **kw):
                new = {f: dict(v) for f, v in rows.items()}
                if change: change(new)
                put(copy, build(new, packed=rng.random() < .5, **kw))
                return true.damage(None, base, copy)
            text = lambda n: n[form].update(FULL=z("鐵劍"), DESC=z("很鋒利"))
            self.assertEqual("", look(), seed)
            self.assertEqual("", look(text), seed)
            self.assertEqual("", look(lambda n: n[form].update(CTDA=n[form]["CTDA"][:1] + b"\x77\x77\x77" + n[form]["CTDA"][4:])), seed)  # bytes nobody reads
            wrong = {"number": lambda n: n[form].update(DATA=U32(1 + struct.unpack("<I", rows[form]["DATA"])[0])), "form id as text": lambda n: n[form].update(TNAM=n[form]["TNAM"][:1] + b"\xef\xbf\xbd\0"), "condition": lambda n: n[form].update(CTDA=n[form]["CTDA"][:-1] + bytes([n[form]["CTDA"][-1] ^ 1])),
                     "record lost": lambda n: n.pop(form), "field lost": lambda n: n[form].pop("TNAM"), "record added": lambda n: n.update({0x01000999: rows[form]}), "text and number": lambda n: (text(n), n[form].update(DATA=b"\1\2"))}
            for what, change in wrong.items(): self.assertTrue(look(change), (seed, what))
            self.assertTrue(look(text, masters=("Skyrim.esm", "Update.esm")), seed)
    def test_the_guard_loses_nothing_and_leaves_no_damaged_winner(self):
        mods = self.mo2 / "mods"
        self.ctx.profile_dir.mkdir(parents=True, exist_ok=True)
        for seed in SEEDS:
            rng, names = random.Random(seed), [f"{seed} {n}" for n in ("Zeta CHT Pack", "Overlay CHT", "Base A", "Base B")]
            for plugin in ("A.esp", "B.esp", "C.esp"):
                rows = weapons(rng, 2)
                for name in rng.sample(names, rng.randint(1, 4)):
                    new = {f: dict(v) for f, v in rows.items()}
                    if "CHT" in name: new[0x01000800].update(FULL=z("鐵劍"), **({"DATA": U32(5)} if rng.random() < .5 else {}))
                    put(mods / name / (mixed(rng, plugin[0]) + ".esp"), build(new))
            for n in names: (mods / n).mkdir(parents=True, exist_ok=True)
            data = lambda: sorted({p.read_bytes() for p in mods.glob("*/*") if p.is_file()})
            before, order = data(), rng.sample(names, 4)
            with quiet(): after = true.guard(self.ctx, order)
            self.assertEqual((before, order), (data(), [n for n in after if n != true.SOURCES]), seed)
            self.assertEqual([], true.unsafe(self.mo2, after), seed)
            self.assertTrue(true.SOURCES not in after or after[-1] == true.SOURCES)
            shown = lambda: sorted(str(p) for p in mods.glob("*/*"))
            seen = shown()
            with quiet(): self.assertEqual((after, seen), (true.guard(self.ctx, after), shown()), seed)
            for n in (*names, true.SOURCES): __import__("shutil").rmtree(mods / n, ignore_errors=True)
    def test_every_patch_wins_whatever_order_the_list_comes_in(self):
        for seed in SEEDS:
            rng, names = random.Random(seed), [f"{seed}-{c}" for c in "abcdefgh"]
            wants = [(a, b) for b, a in itertools.combinations(names, 2) if rng.random() < .3]  # a is made for b
            for n in names:
                needs = [f"{b}.esp" for a, b in wants if a == n]
                put(self.mo2 / "mods" / n / f"{n}.esp", build({}, masters=["Skyrim.esm", *needs]))
                put(self.mo2 / "mods" / n / mixed(rng, "meshes") / mixed(rng, "shared.nif"), n.encode())
            for _ in range(4):  # between mods no rule relates, the order of the list itself decides: that is no accident but its last word
                rows = [self.entry(n) for n in rng.sample(names, len(names))]
                self.ctx._patch_edges = None
                order = modops.sort_mods(true.with_patches_above(self.ctx, rows), self.mo2)
                self.assertEqual(order, modops.sort_mods(true.with_patches_above(self.ctx, rows), self.mo2), seed)
                self.assertEqual(sorted(names), sorted(order))
                self.assertEqual([], [(a, b) for a, b in wants if order.index(a) > order.index(b)], seed)
class Reruns(FakeMO2, unittest.TestCase):
    def test_what_the_game_writes_itself_is_no_reason_to_run_a_tool_again(self):
        for rel in ("skse/plugins/mcm-unlocked_userdata.json", "seasons/serialization.ini"):
            self.assertTrue(rules.RUNTIME.fullmatch(rel), rel)
            put(self.mo2 / "overwrite" / rel, b"{}"), put(self.mo2 / "mods/M" / rel, b"{}")
            self.assertNotIn(rel, [r[0] for r in rules._tree(self.mo2 / "overwrite", True)])
            self.assertIn(rel, [r[0] for r in rules._tree(self.mo2 / "mods/M", False)])  # the same file shipped by a mod counts
        for rel in ("skse/plugins/mcm-unlocked.json", "seasons/mainformswap_win.ini"): self.assertFalse(rules.RUNTIME.fullmatch(rel), rel)
    def test_the_list_is_the_same_while_only_our_own_outputs_come_and_go(self):
        own, key = ["ModOps - CHT Fill", "DynDOLOD Output - E1", "TexGen Output"], None
        for n in ("Real", "Other", *own): put(self.mo2 / "mods" / n / f"{n}.esp")
        for seed in SEEDS:
            rng = random.Random(seed)
            made = rng.sample(own, rng.randint(0, 3))
            self.profile_files(modlist="".join(f"+{n}\n" for n in (*made, "Real", "Other")), plugins="".join(f"*{n}.esp\n" for n in ("Real", "Other", *made)))
            key = key or modops.list_key(self.ctx)
            self.assertEqual(key, modops.list_key(self.ctx), made)
        for mods, plugins in ((("Real",), ("Real",)), (("Real", "Other"), ("Real",)), (("Other", "Real"), ("Other", "Real"))):
            self.profile_files(modlist="".join(f"+{n}\n" for n in mods), plugins="".join(f"*{n}.esp\n" for n in plugins))
            self.assertNotEqual(key, modops.list_key(self.ctx), (mods, plugins))
if __name__ == "__main__": unittest.main()

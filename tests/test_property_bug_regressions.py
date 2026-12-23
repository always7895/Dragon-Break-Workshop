"""Pillar 3: every fixed bug class as a seeded property test (stdlib unittest + random.Random).

Set MODOPS_PROPERTY_SEED to replay a run; each failing subTest prints its seed and iteration.
"""
from __future__ import annotations
import ast, contextlib, html, inspect, io, itertools, json, os, random, re, shutil, string, struct, subprocess, sys, tempfile, time, unittest, zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fixture import ROOT, FakeBodySlide, FakeEasyNpc, FakeMO2, modops
from _helpers import bsa_file, group, plugin_bytes, record, sub
import modops_audit as audit, modops_elevate as el, modops_loggates as lg, modops_models as models, modops_nexus_api as nx
import modops_owner_click as oc, modops_pandora as pd, modops_refocus as rf, modops_shared as shared, modops_sources as src
import modops_stability as st, modops_vfs_engine as vfs, modops_worldqa as wq, modops_autodebug as ad, modops_c1 as c1, modops_translate as tr
import modops_combat_qa as cq, modops_sort as sort, modops_add as add, modops_lstring as ls, test_smoke_tune as _tune
import modops_build_pipeline as bp, modops_done as done_mod, modops_hardware as hwm, modops_mcm as mcm, test_m5b_optimize_and_doctor as _os, test_t32_pex_notifications as _pex
import modops_requirements as rq, test_s1h_idempotence as _idem

SEED = int(os.environ.get("MODOPS_PROPERTY_SEED", "20261214"))
def rng(tag): return random.Random(f"{SEED}:{tag}")
def word(r, n=6, alpha=string.ascii_letters + string.digits): return "".join(r.choice(alpha) for _ in range(r.randint(1, n)))


def paid_gate_violation(base_url, allow_paid, global_allow_paid, runtime_opt_in, key_env, env):
    """None when enforce_paid_api_dual_gate obeys the dual gate for this case, else a description (shared with INV7)."""
    host = base_url.split("://", 1)[1].split("/", 1)[0].split(":", 1)[0]
    key_ok = isinstance(key_env, str) and bool(re.fullmatch(r"[A-Z][A-Z0-9_]{2,63}", key_env)) and key_env not in models._ENV_ALLOWED
    paid = (global_allow_paid is True and allow_paid is True and env.get("MODOPS_ALLOW_PAID_API") == "1" and runtime_opt_in in (None, True)
            and key_ok and bool(env.get(key_env)))
    try: _, local, got = models.enforce_paid_api_dual_gate(base_url, allow_paid=allow_paid, api_key_env=key_env, global_allow_paid=global_allow_paid,
                                                           runtime_opt_in=runtime_opt_in, env_map=env)
    except models.ModelGuardError: got, local = None, None
    if host in models.LOOPBACK: want = (key_env, True) if paid else ((None, None) if key_env else ("", True))  # loopback: key only with both gates
    else: want = (key_env, False) if paid and base_url.startswith("https://") else (None, None)
    return None if (got, local) == want else f"got {(got, local)!r}, want {want!r}"


class C01SkseLogKeyword(unittest.TestCase):
    KEYS, REJECT = ("Disabled", "Incompatible", "FailedToLoad", "CouldNotLoad", "CrashedDuringLoad"), (
        "disabled, address library needs to be updated", "is incompatible with this version", "couldn't load plugin", "failed to load")
    def test_keyword_inside_dll_path_never_rejects_and_real_phrases_always_do(self):
        r = rng("C01")
        with tempfile.TemporaryDirectory() as d:
            ctx = SimpleNamespace(ini=Path(d))
            (Path(d) / "SKSE").mkdir()
            for i in range(60):
                rows, lines = [], []
                for n in range(r.randint(1, 5)):
                    stem = r.choice(self.KEYS) + r.choice(("", "_", " ", "-")) + word(r) + str(n)
                    path = r.choice(("Data\\SKSE\\Plugins\\", "C:\\Games\\Incompatible Mods\\Data\\SKSE\\Plugins\\", "")) + stem + ".dll"
                    q, ok = r.choice(("", '"')), r.random() < 0.5
                    lines += [f"checking plugin {q}{path}{q}", f"plugin {q}{path}{q} (00000001 {stem} 00000001) " + ("loaded correctly (handle 3)" if ok else r.choice(self.REJECT))]
                    rows.append("LOADED" if ok else "REJECTED")
                old = "SKSE64 runtime: initialize (version = 1.7.104 01070680 1DA0)\nplugin Old.dll (1 Old 1) disabled, stale launch\n"
                nl = r.choice(("\n", "\r\n"))
                text = old + nl.join(["SKSE64 runtime: initialize (version = 1.7.104 01070680 1DA0)", *lines]) + nl
                (Path(d) / "SKSE" / "skse64.log").write_bytes((b"\xef\xbb\xbf" if r.random() < 0.3 else b"") + text.encode())
                with self.subTest(seed=SEED, i=i):
                    self.assertEqual(rows, [e["status"] for e in vfs._read_log(ctx, (1, 7, 104, 0), [])["events"]])


class C02PandoraActiveMods(unittest.TestCase):
    def test_merge_is_casefold_total_and_priority_safe(self):
        r = rng("C02")
        names = ["foo", "bar", "nemesis", "pandora", "x1", "zed"]
        case = lambda s: "".join(c.upper() if r.random() < 0.5 else c for c in s)
        for i in range(150):
            existing = [{"code": case(r.choice(names)), "active": r.random() < 0.5, "priority": r.choice((1, 7, "x", None, 3.5, -2))} for _ in range(r.randint(0, 6))]
            existing += r.sample([None, "junk", {"code": ""}, {"active": True}, 5], r.randint(0, 3))
            pick = r.sample(names, r.randint(0, len(names)))
            chosen, off = [case(c) for c in pick[: len(pick) // 2]], [case(c) for c in pick[len(pick) // 2:]]
            top = max([p for e in existing if isinstance(e, dict) and e.get("code") and isinstance(p := e.get("priority"), int)] + [0])
            with self.subTest(seed=SEED, i=i):
                rows = pd.merge_active_mods(existing, chosen, off)
                act = set(pd.active_set(rows))
                self.assertLessEqual({c.casefold() for c in chosen}, act)
                self.assertFalse(act & {c.casefold() for c in off})
                fresh = [row["priority"] for row in rows[len([e for e in existing if isinstance(e, dict) and e.get("code")]):]]
                self.assertEqual(len(fresh), len(set(fresh)))
                self.assertTrue(all(p > top for p in fresh))
        self.assertIn("- ENGINE_CODES", Path(pd.__file__).read_text(encoding="utf-8"))  # engine codes are never switched off
        self.assertEqual(1, next(r for r in pd.merge_active_mods([{"code": "a", "priority": True}], ["b"]) if r["code"] == "b")["priority"])  # bool is no priority


class C03PandoraAllowlist(unittest.TestCase):
    def test_allowlist_anchors_and_error_fatal_always_block(self):
        allow = json.loads((ROOT / "config" / "log-gate-allowlists.json").read_text(encoding="utf-8"))
        for item in allow["pandora_warn_allowlist"]:
            self.assertTrue(item["pattern"].startswith("^WARN"), item["pattern"])
            re.compile(item["pattern"])
        r = rng("C03")
        for i in range(120):
            lines = [f"{r.choice(('WARN', 'INFO', 'ERROR', 'FATAL'))} {word(r, 8, string.ascii_lowercase)} {word(r, 8, string.ascii_lowercase)}" for _ in range(r.randint(0, 8))]
            lines += [f"WARN {word(r)}"] * r.randint(0, 2)
            bad = any(l.startswith(("ERROR", "FATAL")) for l in lines)
            shuffled = r.sample(lines, len(lines))
            with self.subTest(seed=SEED, i=i):
                a, b = lg.gate_pandora("\n".join(lines), allow), lg.gate_pandora("\n".join(shuffled + lines[:1]), allow)
                self.assertEqual((bad, bad), (a["blocking"], b["blocking"]))


class C04ResultFileToctou(unittest.TestCase):
    def test_any_reparse_point_on_the_chain_is_refused(self):
        r = rng("C04")
        with tempfile.TemporaryDirectory() as d:
            for i in range(60):
                chain = [Path(d)]
                for _ in range(r.randint(0, 4)): chain.append(chain[-1] / word(r, 6, string.ascii_lowercase))
                res = chain[-1] / "result.json"
                bad = set(r.sample([*chain, res], r.randint(0, 2)))
                host = SimpleNamespace(is_reparse=lambda p, bad=bad: Path(p) in bad)
                with self.subTest(seed=SEED, i=i):
                    self.assertEqual(not bad, el.verify_safe_result_path(res, host))


class C05UncBeforeResolve(unittest.TestCase):
    def test_every_unc_spelling_is_refused_without_resolve(self):
        r = rng("C05")
        with mock.patch.object(el.Path, "resolve", side_effect=AssertionError("resolve() probed a UNC path")):
            for i in range(150):
                lead = "".join(r.choice("\\/") for _ in range(2))
                val = lead + word(r) + r.choice("\\/") + word(r) + "".join(r.choice("\\/") + word(r) for _ in range(r.randint(0, 3)))
                with self.subTest(seed=SEED, i=i, val=val), self.assertRaisesRegex(el.ElevationError, "UNSAFE_PATH"): el._clean(val)


class C08PaidDualGate(unittest.TestCase):
    def test_random_gate_combinations_never_leak_the_key(self):
        r = rng("C08")
        for i in range(150):
            case = (r.choice(("https://api.example.com/v1", "http://api.example.com/v1", "http://127.0.0.1:8080/v1", "http://localhost:1/v1")),
                    r.choice((True, False, None, "true", 1)), r.choice((True, False, None, 1)), r.choice((None, True, False)),
                    r.choice(("OPENAI_API_KEY", "", None, "path", "PATH", "x-key")),
                    {k: v for k, v in (("MODOPS_ALLOW_PAID_API", r.choice(("1", "0", "true", None))), ("OPENAI_API_KEY", r.choice(("sk-x", "", None)))) if v is not None})
            with self.subTest(seed=SEED, i=i, case=case): self.assertIsNone(paid_gate_violation(*case))


class C10StaleEvidence(unittest.TestCase):
    def test_corrupt_empty_null_future_and_old_receipts_are_stale(self):
        r, now = rng("C10"), time.time()
        good = {"capacity": {"over_capacity": False}, "refcount": {"spec_count": 10}, "done": {"status": "DONE"}, "finalscan": {"ok": True}}
        with tempfile.TemporaryDirectory() as d:
            prof = Path(d)
            (prof / "plugins.txt").write_text("*A.esp\n", encoding="utf-8")
            os.utime(prof / "plugins.txt", (now - 1000, now - 1000))
            for i in range(80):
                want = []
                for name, body in good.items():
                    kind, p = r.choice(("ok", "missing", "empty", "bad", "null", "list", "nullval", "future", "old")), prof / f"modops-{name}.json"
                    p.unlink(missing_ok=True)
                    if kind == "missing": want.append(name)
                    if kind == "missing": continue
                    text = {"empty": "", "bad": "{bad", "null": "null", "list": "[1]", "nullval": json.dumps({k: None for k in body})}.get(kind, json.dumps(body))
                    p.write_text(text, encoding="utf-8")
                    t = {"future": now + 3600, "old": now - 2000}.get(kind, now)
                    os.utime(p, (t, t))
                    if kind != "ok": want.append(name)
                with self.subTest(seed=SEED, i=i): self.assertEqual(sorted(want), sorted(audit._stale_evidence(prof)))
            self.assertEqual(sorted(good), sorted(audit._stale_evidence(prof / "missing-profile")))


class C11OwnerClickFilter(unittest.TestCase):
    def test_none_non_dict_and_disabled_rows_never_crash_or_leak(self):
        r = rng("C11")
        junk = [None, 0, 1, "x", [], (), 3.5, True, {"enabled": False, "mod_name": "LEAK-DISABLED"}, {"profile_disabled": True, "mod_name": "LEAK-PROFILE"}]
        for i in range(100):
            rows = r.sample(junk, r.randint(0, len(junk)))
            with self.subTest(seed=SEED, i=i):
                self.assertFalse(any(oc.compat_download_ok(x) for x in rows))
                out = json.dumps(oc.owner_click_plan(required=rows, optional_4k=rows, compat_candidates=rows), default=str)
                self.assertNotIn("LEAK-", out)


class C12CorruptLocalSettings(unittest.TestCase):
    def test_any_corrupt_settings_file_is_a_modops_error(self):
        r, doc = rng("C12"), json.dumps({"mo2": "C:/MO2", "profile": "P", "downloads_dir": "C:/dl"})
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "local-settings.json"
            for i in range(60):
                data = r.choice((doc[: r.randrange(len(doc))].encode(), b"\xef\xbb\xbf" + doc[: r.randrange(1, len(doc))].encode(),
                                 r.choice((b"[]", b"null", b"1", b'"s"', b"true", b"[{}]"))))
                path.write_bytes(data)
                with self.subTest(seed=SEED, i=i, data=data), mock.patch.dict(os.environ, {"MODOPS_LOCAL_SETTINGS": str(path)}):
                    with self.assertRaises(modops.ModopsError): modops.Context(SimpleNamespace())


class C13JsonStdoutPurity(unittest.TestCase):
    def test_json_stdout_parses_whatever_callees_print(self):
        r = rng("C13")
        for i in range(40):
            res = {"status": r.choice(("PASS", "FAIL", "DIAGNOSED")), "hints": [], "n": r.randint(0, 9), "text": word(r, 20, string.printable)}
            def noisy(*_a, **_k):
                print(word(r, 30, string.printable))
                return res
            out, err = io.StringIO(), io.StringIO()
            with mock.patch.object(modops, "Context", return_value=SimpleNamespace()), mock.patch.object(lg, "diagnose_crash_log", side_effect=noisy), \
                 contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                modops.run_health_command(SimpleNamespace(json=True, command="diagnose-crash", log=Path("crash.log")))
            with self.subTest(seed=SEED, i=i): self.assertEqual(res, json.loads(out.getvalue()))


CFG = src._slots_cfg()
EXCL = [re.compile(p, re.I) for p in CFG["exclude_patterns"]] + [re.compile(c["legacy"], re.I) for c in CFG["upgrade_chains"]]


class C14C15RenewalPatterns(unittest.TestCase):
    def test_exclude_patterns_stay_linear_on_random_adversarial_text(self):
        r = rng("C14")
        alpha = sorted({c for p in CFG["exclude_patterns"] for c in p if c.isalnum() or c in " -_()[]."})
        t = time.process_time()
        for _ in range(20):
            s = "".join(r.choice(alpha) for _ in range(r.randint(40, 300))) * r.randint(20, 40)
            for p in EXCL: p.search(s)
        self.assertLess(time.process_time() - t, 2.0)

    def test_dual_edition_titles_are_kept(self):
        r = rng("C15")
        hit = lambda s: any(p.search(s) for p in EXCL)
        for i in range(100):
            title = f"{word(r, 8, string.ascii_letters)} {r.choice(('SE', 'AE', 'SE-AE', 'SSE'))} {r.choice(('', 'and VR', '- compatible with MCO', 'Patch'))}".strip()
            with self.subTest(seed=SEED, i=i, title=title): self.assertFalse(hit(title))


class C17PremiumCdnLink(unittest.TestCase):
    def test_bad_links_are_skipped_and_only_nexus_api_errors_escape(self):
        r, secret = rng("C17"), nx.SecretBuffer(bytearray(b"k" * 40))
        good = "https://cf-files.nexus-cdn.com/a.7z"
        bad = ["https://x.nexus-cdn.com:99999/a.7z", "https://x.nexus-cdn.com:-1/a", "http://cf-files.nexus-cdn.com/a.7z", "https://u:p@cf-files.nexus-cdn.com/a",
               "https://evil.example/a.7z", "https://nexus-cdn.com.evil/a", "https://x.nexus-cdn.com:8443/a", "https://[::1/a", 7, None]
        hdr = {"X-RL-Hourly-Remaining": "400", "X-RL-Daily-Remaining": "5000"}
        for i in range(100):
            links = [{"URI": u} if r.random() < 0.9 else u for u in r.sample(bad, r.randint(0, len(bad)))]
            if (valid := r.random() < 0.5): links.insert(r.randint(0, len(links)), {"URI": good})
            body = json.dumps(links).encode()
            call = lambda: nx.premium_download_url({"is_premium": True, "fresh": True}, 1, 2, secret=secret, breaker=nx.Breaker(sleep=lambda s: None),
                                                   transport=lambda req: (200, hdr, body))
            with self.subTest(seed=SEED, i=i):
                if valid: self.assertEqual(good, call())
                else: self.assertRaises(nx.NexusApiError, call)


class C18ReservedDeviceNames(unittest.TestCase):
    def test_every_reserved_spelling_is_refused_and_near_misses_pass(self):
        r = rng("C18")
        for i in range(150):
            stem = "".join(c.lower() if r.random() < 0.5 else c for c in r.choice(sorted(modops._ARCHIVE_RESERVED_NAMES)))
            name = stem + " " * r.randint(0, 2) + r.choice(("", ".7z", ".txt", ".a.b"))
            name = name.rstrip(" ") or stem
            with self.subTest(seed=SEED, i=i, name=name):
                self.assertRaises(modops.ModopsError, modops.simple_name, name)
                self.assertRaises(modops.ModopsError, modops.archive_member, "Data/" + name)
            near = stem + r.choice(("X", "0", "10", "_")) + r.choice(("", ".7z"))
            with self.subTest(seed=SEED, i=i, near=near): self.assertEqual(near, modops.simple_name(near))


class C22IniRoundTrip(unittest.TestCase):
    def test_section_values_round_trip_is_idempotent_and_keeps_newlines(self):
        r = rng("C22")
        for i in range(150):
            nl, secs, lines, orig = r.choice(("\n", "\r\n")), ["General", "Display", "OAR"], [], {}
            for s in r.sample(secs, r.randint(0, 3)):
                lines.append(f"[{s}]" + r.choice(("", " ; note")))
                for _ in range(r.randint(0, 4)):
                    k, v = "k" + word(r, 3, string.ascii_lowercase), word(r)
                    lines.append(f"{k} = {v}" + r.choice(("", " ; c")))
                    orig.setdefault((s.casefold(), k), v)
            text = nl.join(lines) + (nl if lines and r.random() < 0.8 else "")
            want = {(r.choice(secs), r.choice(["k" + word(r, 3, string.ascii_lowercase) for _ in range(2)] + [k for _, k in orig] or ["kx"])): word(r) for _ in range(r.randint(1, 4))}
            with self.subTest(seed=SEED, i=i):
                out = st._section_values(text, want)
                vals = st._tune_values(out)
                self.assertTrue(all(vals.get((s.casefold(), k.casefold())) == [str(v)] for (s, k), v in want.items()))
                wanted = {(s.casefold(), k.casefold()) for s, k in want}
                self.assertTrue(all(vals.get(key, [None])[0] == v for key, v in orig.items() if key not in wanted))
                self.assertEqual(out, st._section_values(out, want))
                if "\r\n" in text: self.assertNotRegex(out, r"(?<!\r)\n")
        self.assertIn("int(want) <= 65534", Path(st.__file__).with_name("modops_mcm.py").read_text(encoding="utf-8"))


class C24FullSlotsAndMd5(unittest.TestCase):
    def test_full_slots_follow_plugins_and_md5_passes_through(self):
        r = rng("C24")
        for i in range(150):
            plugs = [word(r) + r.choice((".esp", ".esm", ".esl")) for _ in range(r.randint(0, 5))]
            e = {"name": "M", "plugins": plugs, "light": r.random() < 0.2, "md5": r.choice(("0" * 32, "", None, 5))}
            with self.subTest(seed=SEED, i=i):
                c, more = src._cand_from_entry(e, "id"), src._cand_from_entry({**e, "plugins": plugs + ["x.esp"]}, "id")
                self.assertEqual(0 if c["esl"] else len(plugs), c["full_slots"])
                self.assertGreaterEqual(more["full_slots"], c["full_slots"] if not e["light"] else 0)
                self.assertEqual(e["md5"] if isinstance(e["md5"], str) and e["md5"] else None, c.get("md5"))


class C26ClickPageEscaping(unittest.TestCase):
    def test_every_href_is_https_and_every_text_is_escaped(self):
        r = rng("C26")
        evil = ['<b data-x="1">', '"><b data-x=1>', "javascript:alert(1)", "http://plain.example/x", "'; alert(1)//", "</script><b data-x>"]
        with tempfile.TemporaryDirectory() as d:
            for i in range(40):
                rows = [{"modid": r.randint(1, 9999), "fileid": r.randint(1, 9999), "name": r.choice(evil) + word(r), "url": r.choice(evil + ["https://ok.example/a"]),
                         "reason": r.choice(evil), "category": r.choice(evil)} for _ in range(r.randint(1, 6))]
                src.write_click_list_html(Path(d) / "p.html", r.choice(evil), rows)
                page = (Path(d) / "p.html").read_text(encoding="utf-8")
                with self.subTest(seed=SEED, i=i):
                    self.assertTrue(all(h.startswith("https://") for h in re.findall(r'href="([^"]*)"', page)))
                    self.assertNotIn("<b data-x", page)
                    self.assertEqual(html.escape(evil[0], quote=True), oc._esc(evil[0]))


class C33AtomicTmpCleanup(unittest.TestCase):
    def test_failed_replace_keeps_target_and_leaves_no_temp(self):
        r = rng("C33")
        with tempfile.TemporaryDirectory() as d:
            target = Path(d) / "t.bin"
            for i in range(60):
                old = os.urandom(r.randint(0, 64))
                target.write_bytes(old)
                durable = r.random() < 0.5
                boom = mock.Mock(side_effect=OSError("disk full"))
                with self.subTest(seed=SEED, i=i, durable=durable), self.assertRaises(OSError):
                    if durable: shared.atomic_replace_bytes(target, os.urandom(32), durable=True, replace=boom)
                    else:
                        with mock.patch.object(shared.os, "replace", boom): shared.atomic_replace_bytes(target, os.urandom(32))
                self.assertEqual(old, target.read_bytes())
                self.assertEqual(["t.bin"], [p.name for p in Path(d).iterdir()])


class C35ModalMessageBox(unittest.TestCase):
    def test_visible_modal_dialog_is_never_activated(self):
        r = rng("C35")
        for i in range(100):
            thief = {"hwnd": r.randint(1, 99), "exe": r.choice(("SkyrimSE.exe", "explorer.exe", "LOOT.exe")), "title": word(r), "class": "#32770", "pid": r.randint(10, 9999)}
            stab = SimpleNamespace(_skyrim_hwnd=lambda pid: 1, _foreground_hwnd=lambda: 2, _foreground_window_info=lambda t=thief: t, process_ancestry=lambda pid: [],
                                   FOCUS_UNSAFE_EXES=(), _last_input_tick=lambda: 0, _tick_ms=lambda: 10**6,
                                   _activate=mock.Mock(side_effect=AssertionError("modal dialog activated")))
            events = []
            with self.subTest(seed=SEED, i=i):
                self.assertFalse(rf.make_refocus(4242, stab, events=events, sleep=lambda s: None)())
                self.assertEqual("unsafe_foreground", events[-1]["reason"])


class C39CommunityShadersFg(unittest.TestCase):
    def test_fg_off_never_blocks_and_real_errors_always_do(self):
        r = rng("C39")
        line = lambda lv, msg: f"[20:0{r.randint(0, 9)}:00.000] [{r.randint(100, 99999)}] [{lv}] {msg}"
        for i in range(120):
            rows = [line("I", "CommunityShaders v1.4"), line("I", "[Upscaling] DLSS enabled")]
            rows += [line(r.choice("ID"), word(r, 12, string.ascii_lowercase + " ")) for _ in range(r.randint(0, 5))]
            fg, err = r.random() < 0.5, r.random() < 0.3
            if fg: rows.append(line("I", "[Frame Generation] Frame Generation enabled"))
            if err: rows.insert(r.randint(1, len(rows)), line(r.choice("EC"), "Shader compile failed"))
            expect = r.random() < 0.5
            with self.subTest(seed=SEED, i=i):
                res = lg.gate_community_shaders("\n".join(rows) + "\n", expect_fg=expect)
                self.assertEqual("FAIL" if err else ("PASS" if fg or not expect else "UNVERIFIED"), res["status"])


class PostloadConsoleRetry(unittest.TestCase):
    def test_transient_menu_blocked_retries_and_persistent_block_fails_closed(self):
        r, pid = rng("postload"), 4242
        good = {"pid": pid, "schema": "modops.qa-control.v1", "command": "state", "request_id": "0" * 32, "ok": True, "ready": True, "control_map_present": True,
                "movement_controls_enabled": True, "menu_blocked": False, "first_person": True, "third_person": False}
        for i in range(60):
            n = r.randint(0, 20)
            states = iter([dict(good, menu_blocked=True)] * n + [good] * 5)
            sleeps = []
            with mock.patch.object(wq, "require_desktop_lease"), self.subTest(seed=SEED, i=i, n=n):
                proof = wq._postload_console_proof({}, pid, lambda: next(states), lambda: None, sleeps.append)
                self.assertEqual(n < 16, proof["closed"])
                self.assertEqual(min(n, 15), len(sleeps))
                self.assertLessEqual(sum(sleeps), 3.0)
        with mock.patch.object(wq, "require_desktop_lease") as lease:  # Run 18: blocked on the first poll, clear on the second
            states, guard = iter([dict(good, menu_blocked=True), good]), mock.Mock()
            proof = wq._postload_console_proof({}, pid, lambda: next(states), guard, lambda s: None)
            self.assertEqual((True, "CLOSED_VERIFIED", 2, 2), (proof["closed"], proof["reason"], lease.call_count, guard.call_count))
            proof = wq._postload_console_proof({}, pid, lambda: dict(good, menu_blocked=True), guard, lambda s: None)
            self.assertEqual((False, "POSTLOAD_NATIVE_STATE_UNVERIFIED"), (proof["closed"], proof["reason"]))


class T15QualityFirst(unittest.TestCase):
    def test_higher_resolution_never_ranks_lower_above_the_fps_floor(self):
        r, pol = rng("T15"), CFG["policy"]
        order = pol["prefer_resolution_order"]
        for i in range(150):
            base, fps = r.randint(0, 5000), r.choice((None, 60, 75.5, 144))
            a, b = sorted(r.sample(range(len(order)), 2))  # order[a] is preferred over order[b]
            tier = lambda k: src._peer_tier(base, f"Rocks {order[k]}", pol, fps)
            with self.subTest(seed=SEED, i=i):
                self.assertGreaterEqual(min(tier(a), tier(b)), 1)
                self.assertGreaterEqual(tier(a), tier(b))

    def test_enabled_successors_only_add_exclusions(self):
        r, succ = rng("T15s"), [{"name": n} for n in ("Open Animation Replacer", "Lux", "Kontrol", "Community Shaders")]
        base = {p.pattern for p in src._excl(CFG, [])}
        for i in range(60):
            on = [dict(s, enabled=r.choice((True, False, None))) for s in r.sample(succ, r.randint(0, len(succ)))]
            with self.subTest(seed=SEED, i=i):
                pats = {p.pattern for p in src._excl(CFG, on)}
                self.assertLessEqual(base, pats)
                if all(s["enabled"] is False for s in on): self.assertEqual(base, pats)


def put_mods(root, mods):
    for mod, files in mods.items():
        for rel, text in files.items():
            (p := Path(root, mod, rel)).parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text if isinstance(text, str) else json.dumps(text), encoding="utf-8")


OAR = "meshes/actors/character/animations/OpenAnimationReplacer/Mal/"
SP = "SKSE/Plugins/SkyPatcher/weapon/w.ini"
DLL = lambda *names: {f"SKSE/Plugins/{n}": "" for n in names}


class CeLiveRunCounterexamples(unittest.TestCase):
    """CE-L1..CE-L7: every live-run failure class is caught statically, and the real fix clears it (lowest priority first)."""
    CASES = [
        ("CE-L1", {"sc": DLL("SmoothCam.dll"), "fb": DLL("SmoothCam_FollowBones_Default.txt")}, ["sc"], ["sc", "fb"]),
        ("CE-L1", {"p": DLL("PrismaUI.dll"), "lib": {"PrismaUI/libs/a.js": "x"}}, ["p"], ["p", "lib"]),
        ("CE-L2", {"e": DLL("EVLaS.dll"), "cs": DLL("CommunityShaders.dll")}, ["e", "cs"], ["cs"]),
        ("CE-L3", {"w": {SP: "filterByWeapons=Skyrim.esm|0x1:fullName=~Iron Sword~\n"}, "o": {SP: "filterByWeapons=Skyrim.esm|0x1:damage=5\n"},
                   "zh": {"SKSE/Plugins/SkyPatcher/a/z.ini": "filterByWeapons=Skyrim.esm|0x2:fullName=~鐵劍~\n"}}, ["zh", "w"], ["zh", "w", "o"]),
        ("CE-L4", {"cond": {OAR + "config.json": {"conditionPresets": [{"name": "Base", "conditions": []}]},
                            OAR + "sub/config.json": {"conditions": [{"condition": "OR", "Conditions": [{"condition": "PRESET", "Preset": "Base"}]}]}},
                   "old": {OAR + "config.json": {"name": "Mal"}}}, ["cond", "old"], ["old", "cond"]),
        ("CE-L5", {"dep": {"Interface/Controls/PC/controlmap.txt": "Cancel\t0x0f\t0x1\n"},
                   "k": {"Interface/Controls/PC/controlmap.txt": "// Creations Menu\nCancel\t!0,Tween Menu,!0,Pause\t0xff\n"}}, ["k", "dep"], ["dep", "k"]),
        ("CE-L5", {"fh": DLL("ForHonorPowerAttack.dll"), "sp": DLL("SimplePowerAttack.dll")}, ["fh", "sp"], []),
        ("CE-L6", {"n": DLL("NPCsNamesDistributor.dll"), "pk": {"SKSE/Plugins/NPCsNamesDistributor/names.json": "{}"}}, ["n"], ["n", "pk"]),
        ("CE-L6", {"n": DLL("NPCsNamesDistributor.dll"), "ini": {"SKSE/Plugins/NPCsNamesDistributor.ini": "[General]\nbObscurity = false\n"}}, ["n"], ["n", "ini"]),
        ("CE-L7", {"pg": DLL("Paraglider.dll"), "esp": {"Paragliding.esp": "x"}}, ["pg"], ["pg", "esp"]),
        ("CE-L7", {"acc": DLL("Accuracy.dll"), "cif": DLL("CoreImpactFramework.dll")}, ["acc"], ["acc", "cif"]),
        ("CE-L7", {"nm": {"SKSE/Plugins/NavmeshInfoCrashFix.ini": "[VisualDebugger]\nbEnabled = true\n"},
                   "off": {"SKSE/Plugins/NavmeshInfoCrashFix.ini": "[StartupScan]\nbEnabled=true\nbNotifyHud=false ; quiet\n[VisualDebugger]\nbEnabled=false\n"}},
         ["nm"], ["nm", "off"]),
    ]
    def test_each_live_class_is_caught_and_its_fix_clears_it(self):
        for i, (ce, mods, bad, good) in enumerate(self.CASES):
            with self.subTest(case=i, ce=ce), tempfile.TemporaryDirectory() as d:
                put_mods(d, mods)
                ids = lambda enabled: [r["id"] for r in vfs.audit_live_counterexamples(d, enabled)]
                self.assertIn(ce, ids(bad))
                self.assertEqual(ids(good), [])


class StaleModAndSkyPatcherCht(unittest.TestCase):
    def test_is_stale_mod_counts_months_and_never_ages_out_dll_frameworks(self):
        now, month = 2_000_000_000, 30.44 * 86400
        for age, extra, want in ((19, {}, True), (17, {}, False), (19, {"dlls": ["x.dll"]}, False), (None, {}, False)):
            e = {"name": "m", **({"file_date_epoch": int(now - age * month)} if age else {}), **extra}
            with self.subTest(age=age, extra=extra): self.assertIs(src.is_stale_mod(e, now=now, months=18), want)
        pol = json.loads((ROOT / "config" / "renewal-slots.json").read_text(encoding="utf-8"))["policy"]
        self.assertEqual((pol["staleness_months"], pol["auto_replace_stale_same_category"], pol["hardware_ceiling_maximize"]), (18, True, True))

    def test_strip_keeps_every_other_directive_and_clears_ce_l3(self):
        import modops_translate as tr
        src_ini = "; head\nfilterByWeapons=Skyrim.esm|0x1:fullName=~Iron Sword~\nfilterByWeapons=Skyrim.esm|0x2:fullName=~Steel~:damage=7\nfilterByArmors=Skyrim.esm|0x3:fullName=~鐵甲~\n"
        with tempfile.TemporaryDirectory() as d:
            put_mods(d, {"waccf": {SP: src_ini}})
            rows = tr.strip_skypatcher_english_names(d, ["waccf", "ovl"], Path(d, "ovl"))
            self.assertEqual(rows, [{"rel": SP.casefold(), "lines": 2}])
            self.assertEqual(Path(d, "ovl", SP).read_text(encoding="utf-8").split("\n"),
                             ["; head", "filterByWeapons=Skyrim.esm|0x2:damage=7", "filterByArmors=Skyrim.esm|0x3:fullName=~鐵甲~", ""])
            self.assertEqual(vfs.audit_live_counterexamples(d, ["waccf", "ovl"]), [])
            put_mods(d, {"waccf": {SP: "filterByWeapons=Skyrim.esm|0x1:damage=5\n"}})
            self.assertEqual(tr.strip_skypatcher_english_names(d, ["waccf", "ovl"], Path(d, "ovl")), [])
            self.assertFalse(Path(d, "ovl", SP).exists())

    def test_comments_case_variant_overlay_and_disabled_source(self):
        import modops_translate as tr
        body = "; filterByWeapons=Skyrim.esm|0x1:fullName=~Bandit~\n# fullName=~Iron~\nfilterByWeapons=Skyrim.esm|0x2:fullName=~Steel~:damage=7\n"
        with tempfile.TemporaryDirectory() as d:
            put_mods(d, {"waccf": {SP: body}, "Ovl": {"SKSE/Plugins/SkyPatcher/weapon/old.ini": "x\n"}})
            self.assertEqual(vfs.audit_live_counterexamples(d, ["waccf"]), [{"id": "CE-L3", "problem": f"{SP.casefold()}: 1 English fullName= token(s)"}])
            self.assertEqual(tr.strip_skypatcher_english_names(d, ["waccf", "ovl"], Path(d, "Ovl")), [{"rel": SP.casefold(), "lines": 1}])
            self.assertEqual(Path(d, "Ovl", SP).read_text(encoding="utf-8").split("\n")[:2], body.split("\n")[:2])  # comments untouched
            self.assertFalse(Path(d, "Ovl", "SKSE/Plugins/SkyPatcher/weapon/old.ini").exists())  # stale overlay dropped
            self.assertEqual(tr.strip_skypatcher_english_names(d, ["ovl"], Path(d, "Ovl")), [])  # source mod disabled
            self.assertFalse(Path(d, "Ovl", SP).exists())

    def test_cht_stale_key_tracks_owned_top_mods(self):
        with tempfile.TemporaryDirectory() as d:
            ctx = SimpleNamespace(mo2=Path(d), game=None)
            key = lambda owned: modops._cht_stale_key(ctx, ["A"], set(), [], owned)
            self.assertEqual(key((True, "Fill", False, None)), key((True, "Fill", False, None)))
            self.assertNotEqual(key((True, "Fill", False, None)), key((False, "Fill", False, None)))


class C40PurpleAndCrashSelfHealSafety(unittest.TestCase):
    KINDS = ("baseline", "generated", "has_dependent", "safe_addon", "safe_addon", "modops", "missing")
    def world(self, d, r):
        mo2, prof, mods, entries, base = Path(d) / "mo2", Path(d) / "prof", {}, [], []
        prof.mkdir(parents=True)
        for i in range(r.randint(2, 6)):
            k = r.choice(self.KINDS)
            m = ("ModOps - " if k == "modops" else "Addon") + f"{i}{word(r, 4, string.ascii_lowercase)}"
            mods[m] = (k, f"dll{i}.dll")
            if k != "missing":
                (mo2 / "mods" / m / "SKSE/Plugins").mkdir(parents=True)
                (mo2 / "mods" / m / "SKSE/Plugins" / f"dll{i}.dll").write_bytes(b"MZ")
            if k == "generated" and r.random() < 0.5: (mo2 / "mods" / m / ".modops-autogen.json").write_text("{}", encoding="utf-8")
            entries.append({"name": m, "kind": "generated" if k == "generated" else "mod"})
            if k == "baseline": base.append(r.choice((m, {"name": m.upper()})))
            if k == "has_dependent": entries.append({"name": f"Dep{i}", r.choice(("requires", "patch_for")): [m.casefold()]})
            if k == "safe_addon" and r.random() < 0.5: entries.append({"name": f"Off{i}", "enabled": False, "requires": [m]})  # disabled dependents never pin
        (prof / "modlist.txt").write_text("# h\n" + "".join(f"+{m}\n" for m in mods), encoding="utf-8")
        (cat := Path(d) / "cat.json").write_text(json.dumps({"stability_baseline": base}), encoding="utf-8")
        return SimpleNamespace(dry=False, catalogue=cat, mo2=mo2, profile_dir=prof), mods, entries
    def test_purple_quarantine_only_safe_culprits_then_rescan(self):
        r = rng("C40p")
        for i in range(60):
            with tempfile.TemporaryDirectory() as d, self.subTest(seed=SEED, i=i):
                ctx, mods, entries = self.world(d, r)
                culprits, gate = r.sample(sorted(mods), r.randint(1, min(3, len(mods)))), r.choice(("FAIL", "FAIL", "FAIL", "PASS"))
                rep = {"purple_gate": gate, "rows": [{"severity": "PURPLE", "mod": m} for m in culprits] + [{"severity": "DEGRADED", "mod": "Other"}]}
                with mock.patch.object(modops, "write_profile") as wp, mock.patch.object(modops, "run_texture_qa", return_value={"rescan": i}) as rq, contextlib.redirect_stdout(io.StringIO()):
                    got = modops._auto_quarantine_purple(ctx, entries, rep, ["T"])
                safe = gate == "FAIL" and all(mods[m][0] == "safe_addon" for m in culprits)
                q = json.loads((ctx.profile_dir / "modops-quarantine.json").read_text(encoding="utf-8")) if safe else {}
                self.assertEqual((got, wp.call_count, rq.call_count, getattr(ctx, "_go_disable", set()), set(q)),
                                 ({"rescan": i}, 1, 1, set(culprits), set(culprits)) if safe else (rep, 0, 0, set(), set()))
    def test_crash_dll_needs_two_fresh_strikes_on_a_safe_unique_culprit(self):
        r = rng("C40c")
        for i in range(40):
            with tempfile.TemporaryDirectory() as d:
                ctx, mods, entries = self.world(d, r)
                strikes = {}
                for j in range(8):
                    m, stale, sysdll = r.choice(sorted(mods)), r.random() < 0.3, r.random() < 0.15
                    dx = {"faulting": ("C:\\Windows\\System32\\ntdll.dll" if sysdll else f"D:\\mods\\{m}\\SKSE\\Plugins\\{mods[m][1].upper()}") + "+0x1A2B",
                          "stack_dlls": ["KERNELBASE.dll"], "stale": stale}
                    with contextlib.redirect_stdout(io.StringIO()): got = ad.auto_quarantine_crash_dll(ctx, dx, entries)
                    if counts := not stale and not sysdll and mods[m][0] == "safe_addon": strikes[m] = strikes.get(m, 0) + 1
                    with self.subTest(seed=SEED, i=i, j=j, kind=mods[m][0]): self.assertEqual(m if counts and strikes[m] >= 2 else None, got)


class C41DisplayStandbyWakeAndC1RelaunchPolarity(unittest.TestCase):
    def test_wake_sends_one_input_only_below_throttle_and_never_raises(self):
        r = rng("C41w")
        for i in range(150):
            hz, boom, sent, slept = r.choice((None, 0, -5.0, float("nan"), "60", r.uniform(0.5, 44.9), r.uniform(45, 240), 45.0, 30, RuntimeError("dwm"))), r.random() < 0.25, [], []
            def hz_fn(n, hz=hz):
                if isinstance(hz, Exception): raise hz
                return hz
            def send(boom=boom):
                sent.append(1)
                if boom: raise OSError("lease")
            out = wq.wake_display_if_standby(hz_fn, send, sleep=slept.append)
            low = type(hz) in (int, float) and 0 < hz < wq.DWM_THROTTLE_HZ
            with self.subTest(seed=SEED, i=i, hz=hz, boom=boom):
                self.assertEqual((len(sent), slept, out["woken"], "error" in out), (int(low), [0.25] if low and not boom else [], low and not boom, low and boom))
    def test_already_running_relaunches_at_most_once_and_only_when_idle_is_truthy(self):
        r = rng("C41c")
        for i in range(150):
            first = {"status": r.choice(("FAIL", "UNVERIFIED")), "reason": r.choice(("SKYRIM_ALREADY_RUNNING", "SKYRIM_ALREADY_RUNNING", "WORLD_TIMEOUT", None))}
            second, idle_v, idles = {"status": "FAIL", "reason": "SECOND_" + word(r)}, r.choice(({}, False, None, 0, {"idle": True}, True, {"waited": 3})), []
            runs = [first, second, {"status": "FAIL", "reason": "THIRD"}]
            got = c1._trial("P", "fg-off", {"name": "P"}, lambda: runs.pop(0), lambda p: None, 0, idle=lambda: idles.append(1) or idle_v)
            retry, busy = first["reason"] == "SKYRIM_ALREADY_RUNNING" and bool(idle_v), first["reason"] == "SKYRIM_ALREADY_RUNNING"
            with self.subTest(seed=SEED, i=i, first=first, idle=idle_v):
                self.assertEqual((len(runs), len(idles), got["reason"]), (2 - retry, 1 + busy, (second if retry else first)["reason"] or "C1_NOT_RUN"))


class C42SkseJsonPlaceholderAndSupersededSourceExclusion(unittest.TestCase):
    REL = "skse/plugins/swiftpotionng_translation.json"
    def test_swiftpotion_json_registered_and_placeholders_survive(self):
        self.assertIn(self.REL, json.loads((ROOT / "config/cht-skse-ui.json").read_text(encoding="utf-8"))["files"])
        entries = json.loads((ROOT / "config/cht-dictionary.json").read_text(encoding="utf-8"))["entries"]
        en = {f"k{i}": s for i, s in enumerate(("You have no {} potions", "You have no {} poisons", "You have no {} effect potions"))}
        data, changed = tr.fill_skse_ui(json.dumps(en).encode("utf-8"), self.REL, entries)
        out = json.loads(data.decode("utf-8-sig"))
        for k, s in en.items():
            with self.subTest(s=s):
                self.assertEqual((entries[s], 1, None), (out[k], out[k].count("{}"), tr.batch_problems(s, out[k])))
        self.assertEqual(3, len(changed))
    def test_stale_titles_rejected_and_mirrors_rank_before_click_rows(self):
        r = rng("C42")
        for i in range(120):
            tag = r.choice(("(Superseded)", "( superceded )", "OBSOLETE", "Deprecated", "", "Supersede", "deprecation", "(superseded by v2"))
            name, stale = f"Mod{word(r, 8, string.digits)} {tag} {word(r, 4, string.digits)}", tag in ("(Superseded)", "( superceded )", "OBSOLETE", "Deprecated")
            files = [{"name": name, "category": "MAIN", "fileId": 9, "version": "2"}, {"name": "Core", "category": "MAIN", "fileId": 3, "version": "1"}]
            with self.subTest(seed=SEED, i=i, name=name):
                self.assertEqual((stale, stale), (bool(src._STALE.search(name)), src._pick_main(files)["fileId"] == 3))
        ranked = next(n for n in ast.walk(ast.parse(inspect.getsource(src.curate_tier_batch))) if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "ranked")
        key = next(k.value for k in ranked.value.body.keywords if k.arg == "key")  # sort key leads with "not a direct mirror": mirrors first
        self.assertEqual("(m not in mir_ids and m not in dl_idx['by_mod'], pool[str(m)]['rank'], m)", ast.unparse(key.body))


class Wave22GraphicsPerfTrpClickAndVfsGuardProperties(unittest.TestCase):
    """正反例: perf spike exemption vs C1 demote, TRP DLSS 5 tune, owner click page, archive magic bytes, VFS tool/downscale guard."""
    def perf(self, avg, median, p1, max_ms, fg=None, delta=500):
        ft = {"frames": 5000, "seconds": 60, "avg_fps": avg, "median_fps": median, "p1_low_fps": p1, "max_frame_ms": max_ms}
        mon = SimpleNamespace(baseline_mib=2000, peak_mib=2000 + delta, samples=3)
        return ft, cq.evaluate_perf(ft, mon, frame_generation=fg), cq.evaluate_vista_perf(ft, {"ok": True, "vista_locked": True}, frame_generation=fg)

    def demote(self, ft, reason, fg=None, perf=None):
        cfg = c1.load_config()
        names = [p["name"] for p in cfg["presets"]]
        with tempfile.TemporaryDirectory() as d:
            c1.write_json(Path(d) / "modops-c1.json", {"winner": {"name": names[0]}, "presets": []})
            got = c1.demote(d, {"reason": reason, "perf": perf or {"frame_time": ft, "frame_generation": fg}}, lambda p: None, cfg)
        return got and (got["from"], got["to"]) == (names[0], names[1])

    def test_perf_spike_exemption_and_c1_demote_positive_and_counterexamples(self):
        r = random.Random(20261220)
        cases = [(89.33, 93.12, 20.66, 954.11), (52.30, 53.45, 27.92, 51.07)]
        cases += [(a := r.uniform(30.5, 150), max(30.0, a * r.uniform(0.95, 1.2)), r.uniform(5, 29.9), r.uniform(101, 1000)) for _ in range(40)]
        for i, case in enumerate(cases):
            ft, perf, vista = self.perf(*case)
            with self.subTest(i=i, case=case):
                self.assertEqual(("PASS", True, "PASS", True), (perf["status"], perf.get("spike_exempted"), vista["status"], vista.get("spike_exempted")))
                self.assertIsNone(self.demote(ft, "PERF_P1_LOW_FPS_BELOW_30"))
        fg_floor = cq.perf_floors(True)[0]  # demote follows the QA gate floor, never a stale hardcoded one
        for case, fg, reason in (((45.0, 0.0, 25.0, 40.0), None, "PERF_MEDIAN_FPS_BELOW_30"), ((45.0, fg_floor - 5, 25.0, 40.0), True, "PERF_MEDIAN_FPS_BELOW_%d" % fg_floor),
                                 ((30.0, 35.0, 19.0, 40.0), None, "PERF_P1_LOW_FPS_BELOW_30"), ((28.5, 31.5, 24.0, 45.0), None, "PERF_P1_LOW_FPS_BELOW_30")):
            ft, perf, vista = self.perf(*case, fg=fg)
            with self.subTest(case=case, fg=fg):
                self.assertEqual(("FAIL", reason, "FAIL"), (perf["status"], perf["reason"], vista["status"]))
                self.assertTrue(self.demote(ft, reason, fg))
        ft, perf, _ = self.perf(fg_floor + 15, fg_floor + 15, fg_floor + 10, 40.0, fg=True)  # FG above its gate floor: neither gate nor demote fires
        self.assertEqual(("PASS", None), (perf["status"], self.demote(ft, "PERF_P1_LOW_FPS_BELOW_30", True)))
        ft = {"frames": 2000, "seconds": 35.0, "avg_fps": 65.0, "median_fps": 70.0, "p1_low_fps": 20.0, "max_frame_ms": 60.0}
        for act in ({"frames": 300, "avg_fps": 25.0, "median_fps": 25.0}, {"frames": 300, "avg_fps": 27.0, "median_fps": 32.0}):  # slow combat window hidden by a fast whole run
            perf = cq.evaluate_perf(ft, SimpleNamespace(baseline_mib=2000, peak_mib=2500, samples=3), active=act)
            with self.subTest(active=act):
                self.assertEqual(("FAIL", act["avg_fps"], min(70.0, act["median_fps"])), (perf["status"], perf.get("avg_fps_gated"), perf.get("median_fps_gated")))
                self.assertTrue(self.demote(ft, perf["reason"], perf=perf))
        self.assertEqual(("FAIL", "PERF_VRAM_DELTA_ABOVE_27GB"), (lambda p: (p["status"], p["reason"]))(self.perf(120, 120, 100, 20, delta=28000)[1]))

    def trp(self, gpu="NVIDIA GeForce RTX 5090", hz=240, lang=True, dry=True):
        t = _tune.TuneSmoke("test_ngio_ied_oar_and_quickloot_files")
        t.setUp()
        self.addCleanup(t.doCleanups)
        t.add_mod("TRP", {"TheosRenderPipeline.dll": b"fixture", "TheosRenderPipeline.ini": "[FrameGeneration]\nEnabled=false\n", "TheosRenderPipeline.User.ini": "[Overlay]\nLanguage=en\n",
                          **({"TheosRenderPipeline/Lang/zh-TW.ini": ""} if lang else {})})
        hw = dict(t.hardware, gpu=gpu, refresh_hz=hz)
        modops.write_json(t.ctx.profile_dir / "modops-hardware-report.json", {"gpu": {"vram_bytes": 32607 << 20}})  # no report means the medium fallback
        t.cs.write_text(json.dumps({"Version": "2-0-6-0", **json.loads(t.cs.read_text(encoding="utf-8"))}), encoding="utf-8")  # the ultra preset needs CS 2 keys
        res = st.tune(t.ctx, dry_run=dry, hardware=hw)
        got = lambda suffix: {(s["section"], s["key"]): s["new"] for f in res["files"] if f["path"].endswith(suffix) for s in f["settings"]}
        return t, hw, res, got("TheosRenderPipeline.ini"), got("TheosRenderPipeline.User.ini"), got("SettingsUser.json")

    def test_trp_dlss5_neural_rendering_positive_and_counterexamples(self):
        t, hw, res, ini, user, _ = self.trp(dry=False)
        cs = json.loads(t.cs.read_text(encoding="utf-8"))["Upscaling"]
        self.assertEqual((0, False, False, False, 3, 0), tuple(cs[k] for k in ("frameGenerationMode", "reflexLowLatencyMode", "reflexLowLatencyBoost", "reflexUseMarkersToOptimize", "upscaleMethod", "qualityMode")))
        want = {("FrameGeneration", "Enabled"): "true", ("SourceDLSSG", "NeuralRenderingEnabled"): "true", ("SourceDLSSG", "ReflexMode"): "2", ("Overlay", "Language"): "zh-TW", ("Hotkeys", "ToggleOverlay"): "0x79"}
        for got in (ini, user): self.assertEqual(want, {k: got.get(k) for k in want})
        self.assertEqual(("PASS", []), (lambda b: (b["status"], b["differences"]))(st.readback(t.ctx, hardware=hw)))
        _, _, res, ini, user, cs = self.trp(hz=144)  # 144 Hz: DLSS-G off, neural rendering and Reflex stay
        self.assertEqual(("false", "true", "2", False), (ini[("FrameGeneration", "Enabled")], ini[("SourceDLSSG", "NeuralRenderingEnabled")], ini[("SourceDLSSG", "ReflexMode")], res["frame_generation"]))
        self.assertIn(cs.get(("Upscaling", "frameGenerationMode")), (0, "0", None))
        self.assertIsNone(self.trp(hz=None)[2]["frame_generation"])
        for gpu in ("AMD Radeon RX 7900 XTX", "NVIDIA GeForce GTX 1080"):
            with self.subTest(gpu=gpu): self.assertEqual(({}, {}), self.trp(gpu=gpu)[3:5])
        self.assertEqual("en", self.trp(lang=False)[3][("Overlay", "Language")])
        (t := _tune.TuneSmoke("test_ngio_ied_oar_and_quickloot_files")).setUp()  # no TRP: CS keeps Reflex markers on NVIDIA
        self.addCleanup(t.doCleanups)
        st.tune(t.ctx, dry_run=False, hardware=dict(t.hardware, gpu="NVIDIA GeForce RTX 5090", refresh_hz=240))
        self.assertIs(True, json.loads(t.cs.read_text(encoding="utf-8"))["Upscaling"]["reflexUseMarkersToOptimize"])

    def test_owner_click_html_positive_and_counterexamples(self):
        rows = lambda names: [{"name": n, "kind": "nexus", "modid": 100 + i, "fileid": 200 + i, "archive": n + ".7z"} for i, n in enumerate(names)]
        with tempfile.TemporaryDirectory() as d:
            page = Path(d) / oc.OWNER_CLICK_PAGE
            oc.write_owner_page(page, required=rows(["Alpha", "Beta"]), legacy=False)
            text = page.read_text(encoding="utf-8")
            for needle in ("ol a:link,ol a:visited,.todo", "dbw-owner-click-v2", "Array.isArray", "S[a.href]===1", 'S["#hide"]'): self.assertIn(needle, text)
            self.assertEqual({(100, 200), (101, 201)}, {(e["modid"], e["fileid"]) for e in add.pending_nexus_click_entries(page)})
            oc.write_owner_page(page, required=(), legacy=False)
            self.assertTrue("<script" not in (empty := page.read_text(encoding="utf-8")).lower() and 'id="dbw-bar"' not in empty)  # the style names #dbw-bar
        evil = ['<script>alert(1)</script>', '"><a href="javascript:x">', "</script><script src=//e>", "<img src=x onerror=alert(1)>"]
        def render(names, caveats):
            plan = oc.owner_click_plan(required=rows(names))
            plan["caveats"] = plan["caveats"] + caveats
            return oc.render_owner_download_html(plan).lower()
        ok, bad = render(["ok%d" % i for i in range(len(evil))], ["ok"] * len(evil)), render(evil, evil)
        tags = lambda s: len(re.findall(r'<[^<>]*\bhref="', s))  # real href attributes; escaped text may still spell href="
        self.assertEqual((1, tags(ok)), (bad.count("<script"), tags(bad)))
        self.assertEqual(-1, oc._CLICK_JS.find('href="'))

    def test_archive_ext_magic_bytes_positive_and_counterexamples(self):
        zip_, z7, rar, png = b"PK\x03\x04rest", b"7z\xbc\xaf\x27\x1crest", b"Rar!\x1a\x07rest", b"\x89PNG\r\n\x1a\n"
        cases = [("a1b2c3", z7, ".7z"), ("d4e5f6", zip_, ".zip"), ("0a9b8c", rar, ".rar"), ("x.crdownload", zip_, ""), (".hidden", z7, ""), ("n.txt", zip_, ""), ("n.png", zip_, ""),
                 ("img", png, ""), ("page", b"<!doctype html>", ""), ("empty", b"", "")]
        with tempfile.TemporaryDirectory() as d:
            for name, data, want in cases:
                (p := Path(d) / name).write_bytes(data)
                with self.subTest(name=name): self.assertEqual(want, modops._archive_ext(p))

    def test_progressive_size_defers_install_failures_and_fomod_locks_positive_and_counterexamples(self):
        src = inspect.getsource(modops.run_go)
        cond = re.search(r"if not (\(progressive and .+\)): raise\n\s+deferred\[name\] = ", src).group(1)
        dup, esc, sha = modops.ModopsError("a.zip: duplicate archive path"), modops.FomodEscalation({"step": "S1", "group_name": "G", "candidates": []}), modops.ModopsError("a.zip: SHA256 mismatch")
        prog = re.search(r"full_entries, progressive = entries, (.+)", src).group(1)
        def deferred(size, exc): return eval(cond, {**vars(modops), "progressive": eval(prog, {"ctx": mock.Mock(_size_selected=size)}), "exc": exc})
        single = [dup, esc, modops.FomodEscalation({"step": "Color Mismatch", "group_name": "G", "candidates": []}), modops.ModopsError("archive path case alias or file/directory collision"),
                  modops.ModopsError("Chooser: unrelated install failure"), zipfile.BadZipFile("bad magic")]
        unsafe = [sha, modops.ModopsError("MD5 mismatch"), modops.ModopsError("7-Zip: There is not enough space on the disk"), modops.ModopsError("Access is denied")]
        for size, exc in itertools.product((1000, 1500, 1501, 2500), single + unsafe):  # the selected size decides, not the row's tier
            with self.subTest(size=size, exc=str(exc)): self.assertIs(size > 1500 and exc in single, deferred(size, exc))
        rules = json.loads((ROOT / "config/modops-rules.json").read_text(encoding="utf-8"))["fomod_locks"]
        new = ["153681:731914", "73348:533426", "40257:159813", "86990:369994", "51346:544240", "4752:9860",
               "23026:80502", "38760:152629", "87955:406311", "42033:169701", "68069:285646", "132984:615039"]
        for key in new:
            for step, lock in rules[key].items():
                with self.subTest(key=key, step=step):
                    self.assertRegex(lock["candidates_sha256"], r"^[0-9a-f]{64}$")
                    self.assertTrue(lock["choice"] and len(set(lock["choice"])) == len(lock["choice"]))
        slots = json.loads((ROOT / "config/renewal-slots.json").read_text(encoding="utf-8"))
        self.assertIn("\\bMantella\\b", slots["exclude_patterns"])
        self.assertTrue({"98631", "113445"} <= set(slots["blocked_modids"]))
        pat, cat = re.compile(r"\bMantella\b", re.I), json.loads((ROOT / "config/modlist-catalog.json").read_text(encoding="utf-8"))["entries"]
        self.assertEqual([], [e["name"] for e in cat if pat.search(e["name"])])
        self.assertTrue(pat.search("Mantella - Bring NPCs to Life") and not pat.search("Mantellan Crux") and not pat.search("Amantella"))

    def test_orphan_rdo_settings_loader_blocked_and_4k_fomod_locks(self):
        loader, update = "Relationship Dialogue Overhaul - Update and MCM - Legacy Settings Loader", "Relationship Dialogue Overhaul - Update and MCM"
        def guard(names):
            with tempfile.TemporaryDirectory() as d:
                for n in names: ((p := Path(d) / "mods" / n / "Scripts/rdo_mcmconfig.pex").parent.mkdir(parents=True, exist_ok=True), p.write_bytes(b"x"))
                return sort.vfs_ui_map_guard(d, names)[1]
        self.assertEqual(({loader: "ORPHAN_SETTINGS_LOADER"}, {}), (guard([loader, "RDO Final"]), guard([loader, update, "RDO Final"])))
        self.assertIn("57212", json.loads((ROOT / "config/renewal-slots.json").read_text(encoding="utf-8"))["blocked_modids"])
        locks = json.loads((ROOT / "config/modops-rules.json").read_text(encoding="utf-8"))["fomod_locks"]
        self.assertEqual((["Dark"], ["INSTALL EVERYTHING"], 4), (locks["8429:21072"]["Rock Color/Rock Color"]["choice"], locks["58801:246028"]["well?/WELL?"]["choice"], len(locks["84607:714287"])))

    def test_vfs_guard_standalone_tools_and_obsolete_downscale_positive_and_counterexamples(self):
        tex = {"textures/x.dds": b"x"}
        def guard(mods):
            with tempfile.TemporaryDirectory() as d:
                for name, files in mods.items():
                    for rel, data in files.items(): ((p := Path(d) / "mods" / name / rel).parent.mkdir(parents=True, exist_ok=True), p.write_bytes(data))
                return sort.vfs_ui_map_guard(d, list(mods))[1]
        tools = {"BethINI": {"BethINI.exe": b"x"}, "SSEEdit": {"SSEEdit.exe": b"x"}, "SSE NIF Optimizer": {"SSE NIF Optimizer.exe": b"x"}, "SSE CreationKit Fixes": {"FaceFXWrapper.exe": b"x"}}
        kept = {"Tool Esp": {"BethINI.exe": b"x", "Helper.esp": b"x"}, "Tool Dll": {"BethINI.exe": b"x", "SKSE/Plugins/foo.dll": b"x"}, "Tool Bsa": {"BethINI.exe": b"x", "Pack.bsa": b"x"}, "ModOps - Generated": {"BethINI.exe": b"x"}}
        old = ["Skyrim 2019", "Skyrim 202X Downscale", "Skyrim HD SE", "Tamriel Retextured - HD Texture Pack", "Iconic's Real Hay (Legacy)", "Optimized SSE Textures -FPS BOOST-"]
        for modern in ("Skyrim 202X by Pfuscher", "Tomato's Complex Parallax Material Landscapes AIO"):
            with self.subTest(modern=modern):
                off = guard({**tools, **kept, modern: tex, **{n: tex for n in old}})
                self.assertEqual({**dict.fromkeys(tools, "STANDALONE_TOOL_MOD"), **dict.fromkeys(old, "OBSOLETE_DOWNSCALE_PACK")}, off)
        self.assertEqual({}, guard({"Skyrim 2019": tex, "Skyrim HD SE": tex}))  # no PBR / 202X successor active: old packs stay
        legacy = {"PBR Landscapes (Legacy)": tex, "Skyrim HD SE": tex}  # a legacy PBR pack is no successor of itself
        self.assertEqual({}, guard(legacy))
        self.assertEqual(dict.fromkeys(legacy, "OBSOLETE_DOWNSCALE_PACK"), guard({**legacy, "Tomato's Complex Parallax Material Landscapes AIO": tex}))


NIF = lambda *tex: b"BSShaderTextureSet\0" + b"".join(len(t).to_bytes(4, "little") + t.encode() for t in tex)
LANG, STEPS = "Please select a language.", (("日本語", "English"), ("Default", "No Low beams"))
def put(p, data=b"x"):
    Path(p).parent.mkdir(parents=True, exist_ok=True)
    Path(p).write_bytes(data.encode() if isinstance(data, str) else data)
    return Path(p)
def fomod_tree(d):  # every step: name "" and one group LANG, as in 109619:467705
    root = Path(d) / "x"
    for o in (o for opts in STEPS for o in opts): put(root / o / f"{o}.txt", o)
    opt = '<plugin name="{0}"><files><folder source="{0}"/></files><typeDescriptor><type name="Optional"/></typeDescriptor></plugin>'
    grp = lambda opts: f'<group name="{LANG}" type="SelectExactlyOne"><plugins>{"".join(opt.format(o) for o in opts)}</plugins></group>'
    steps = "".join(f'<installStep name=""><optionalFileGroups>{grp(o)}</optionalFileGroups></installStep>' for o in STEPS)
    put(root / "fomod/ModuleConfig.xml", f'<config><installSteps order="Explicit">{steps}</installSteps></config>')
    return root
def fomod_locks(picks):
    sha = modops.fomod_candidates_sha256
    return {f"{i}:/{LANG}": {"candidates_sha256": sha(o), "choice": [c]} for i, (o, c) in enumerate(zip(STEPS, picks))}
def fomod_run(d, rules, decide=None, entry=None):
    (tgt := Path(d) / f"t{len(os.listdir(d))}").mkdir()
    entry = entry or {"name": "Lang", "modid": 1, "fileid": 2, "tier": 2000}
    return modops._assemble_decided(fomod_tree(tempfile.mkdtemp(dir=d)), tgt, rules, entry, decide)
def culprit_world(r, n):  # n crash candidates through an SKSE fault plus DLL dialogs
    names = sorted({f"Mod{word(r, 5)}" for _ in range(n)})
    tri = {"faulting_module": "d0.dll+0x1" if names else ""}
    return names, {f"d{i}.dll": m for i, m in enumerate(names)}, tri, [f"d{i}.dll" for i in range(1, len(names))]


class Wave7AgiPropertyRegressions(FakeMO2, unittest.TestCase):
    def test_prop_texture_qa_disabled_modlist_exclusion_and_purple_quarantine(self):
        r, prof, mods = rng("W7tex"), self.ctx.profile_dir, self.mo2 / "mods"
        prof.mkdir(parents=True, exist_ok=True)
        for i in range(20):
            shutil.rmtree(mods)
            state = {f"M{j}{word(r, 3)}": r.choice("++-") for j in range(r.randint(2, 6))}
            for m in state:
                put(mods / m / "meshes/shared.nif", NIF(f"textures\\x\\{m}.dds"))
                put(mods / m / f"meshes/{m}.nif", NIF(f"textures\\x\\{m}.dds"))
            (prof / "modlist.txt").write_text("".join(f"{s}{m}\n" for m, s in state.items()), encoding="utf-8")
            rep = vfs.texture_qa(self.ctx, [self.entry(m) for m in state], cache_path=self.base / "c.json")
            with self.subTest(seed=SEED, i=i, state=state):
                self.assertEqual({m for m, s in state.items() if s == "+"}, {x["mod"] for x in rep["rows"]})
        shutil.rmtree(mods)
        names = ["Good A", "NOTWL Rock Replacer", "Good B"]  # run 6: one broken rock mesh pack
        for m in names:
            put(mods / m / f"meshes/{m}.nif", NIF(f"textures\\x\\{m}.dds"))
            if m != names[1]: put(mods / m / f"textures/x/{m}.dds", b"DDS ")
        self.catalog(entries := [self.entry(m) for m in names])
        (prof / "modlist.txt").write_text("".join(f"+{m}\n" for m in names), encoding="utf-8")
        rq = mock.patch.object(modops, "run_texture_qa", wraps=modops.run_texture_qa)
        with contextlib.redirect_stdout(io.StringIO()), rq as rq:
            first = modops.run_texture_qa(self.ctx, entries)
            got = modops._auto_quarantine_purple(self.ctx, entries, first, ["T"])
        rescan = rq.call_args.kwargs["changed_mods"]  # the culprit's cached winners are re-read
        self.assertEqual(("FAIL", "PASS", ["T", names[1]]), (first["purple_gate"], got["purple_gate"], rescan))
        self.assertIn(f"-{names[1]}", (prof / "modlist.txt").read_text(encoding="utf-8").splitlines())
        self.assertIn(names[1], json.loads((prof / "modops-quarantine.json").read_text(encoding="utf-8")))
    def test_prop_requirements_memoized_index_and_scan_files_scandir_oracle(self):
        import modops_conflicts as cf, modops_requirements as rq
        r, gm = rng("W7req"), ("skyrim.esm", "Update.esm", "DAWNGUARD.ESM", "x.esm")
        for i in range(25):
            with tempfile.TemporaryDirectory() as d, self.subTest(seed=SEED, i=i):
                rules = {"keep_disabled": [{"mod_glob": "*off*"}]}
                ctx = SimpleNamespace(profile_dir=Path(d), mo2=Path(d), game=Path(d), rules=rules)
                (Path(d) / "Data").mkdir()
                masters = {m.casefold() for m in gm[:3] if r.random() < 0.5 and put(Path(d) / "Data" / m.casefold())}
                rows, q = [{"name": f"{r.choice(('Mod', 'Off'))}{j}", "tier": r.choice((1000, 1500, 2000)),
                            "enabled": r.random() < 0.8, "keep_disabled": r.random() < 0.1} for j in range(8)], {}
                rec = lambda e: Path(d) / "mods" / e["name"] / ".modops-install.json"
                for e in (e for e in rows if r.random() < 0.4):
                    q[e["name"]] = r.choice((shared.hash_file(put(rec(e), e["name"])), "0" * 64))
                put(Path(d) / "modops-quarantine.json", json.dumps(q))
                held = lambda e: q.get(e["name"]) == (rec(e).is_file() and shared.hash_file(rec(e)))
                want = lambda e: ("keep_disabled" if e["keep_disabled"] else "quarantined by startup isolation" if held(e)
                                  else "above selected size" if e["tier"] > 1500 else "disabled" if not e["enabled"]
                                  else "keep_disabled by policy" if "Off" in e["name"] else None)
                memo = {}
                got = [rq._eligible(e, 1500, ctx, _memo=m) for m in (memo, None) for e in rows]
                self.assertEqual([want(e) for e in rows] * 2, got)
                got = [rq._game_master_present(ctx, m, _memo=k) for k in (memo, None) for m in gm]
                self.assertEqual([m.casefold() in masters for m in gm] * 2, got)
                mods, order, seen = Path(d) / "tree", [f"T{j}" for j in range(r.randint(1, 5))], {}
                for m in order:
                    for _ in range(r.randint(0, 6)):
                        put(mods / m / r.choice(("", "a/", "A/b/")) / r.choice(("x.dds", "y.NIF", "z.esp", ".modops-install.json")))
                    for rel in sorted(p.relative_to(mods / m).as_posix() for p in (mods / m).rglob("*") if p.is_file()):
                        if rel != ".modops-install.json": seen.setdefault(rel.casefold(), []).append((m, rel))
                oracle = [{"file": o[-1][1], "winner": w[-1], "losers": w[:-1], "expected_winner": None, "unexpected": False}
                          for _, o in sorted(seen.items()) if len(w := list(dict.fromkeys(n for n, _ in o))) > 1]
                self.assertEqual(oracle, cf.scan_files(mods, order))
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(rq._MASTERS_CACHE, clear=True):
            p, ns = Path(d) / "p.esp", time.time_ns() - 10**11
            for i, ms in enumerate((["A.esm"], ["A.esm", "Bb.esm"], ["Ab.esm", "C.esm"], ["Ac.esm", "D.esm"])):  # size moves, then mtime only
                put(p, plugin_bytes([], masters=ms))
                os.utime(p, ns=(ns + i * 1000, ns + i * 1000))
                self.assertEqual((ms, ms), (rq._verified_masters(p), rq._verified_masters(p)))
            put(p, b"TES3" + b"\0" * 40)
            for _ in range(2): self.assertRaises(ValueError, rq._verified_masters, p)
            self.assertEqual(4, len(rq._MASTERS_CACHE))
        with tempfile.TemporaryDirectory() as d:
            import modops_size as sz
            p, fixed_ns = Path(d) / "f.esp", 1_700_000_000_000_000_000  # same size + forced past utime never returns stale FormIDs
            for fid in (0xFFF, 0x1000):
                put(p, plugin_bytes([group("WEAP", record("WEAP", fid, [sub("EDID", b"W\0")]))]))
                os.utime(p, ns=(fixed_ns, fixed_ns))
                self.assertEqual([fid], st.scan_formids(p)["new_ids"])
            saved = sz._tier_memo()
            try: self.assertEqual([0x1000], st.scan_formids(p)["new_ids"])
            finally: sz._tier_memo(saved)
    def test_prop_step_indexed_duplicate_group_fomod_locks_and_decider_retry(self):
        locks = json.loads((ROOT / "config/modops-rules.json").read_text(encoding="utf-8"))["fomod_locks"]
        for key in ("109619:467705", "17083:61173"):
            picks = [c for v in locks[key].values() for c in v["choice"]]
            shas = [v["candidates_sha256"] for v in locks[key].values()]
            self.assertTrue(len(picks) == len(set(picks)) and all(re.fullmatch(r"[0-9a-f]{64}", h) for h in shas), key)
        self.assertEqual({f"1:/{LANG}", f"2:/{LANG}"}, set(locks["109619:467705"]))
        env = mock.patch.dict(os.environ, {"MODOPS_NO_MODEL_CONFIG": "0"})
        with tempfile.TemporaryDirectory() as d, env, contextlib.redirect_stdout(io.StringIO()):
            rules, cur = {"fomod_locks": {"1:2": fomod_locks(("English", "Default"))}}, modops.install_rule_inputs_current
            self.assertEqual([f"{LANG} / English", f"{LANG} / Default"], ans := fomod_run(d, rules))
            exp = modops.install_rule_inputs(rules, {"name": "Lang", "modid": 1, "fileid": 2})
            self.assertTrue(cur({"install_rule_inputs": {}, "fomod": ans}, exp))
            self.assertFalse(cur({"install_rule_inputs": {}, "fomod": ans[::-1]}, exp))  # steps swapped
            bare = {"fomod_locks": {"1: Textures": {"candidates_sha256": "0" * 64, "choice": ["4K"]}}}  # no slash: not a step prefix
            self.assertTrue(cur({"install_rule_inputs": {}, "fomod": ["1: Textures / 4K"]}, bare))
            slash = {"fomod_locks": {"0:Patches (1/2)/Lighting": {"candidates_sha256": "a" * 64, "choice": ["Lux"]}}}  # "/" inside step_name
            self.assertTrue(cur({"install_rule_inputs": {}, "fomod": ["Lighting / Lux"]}, slash))
            self.assertFalse(cur({"install_rule_inputs": {}, "fomod": ["Lighting / ELFX"]}, slash))
            for k in range(2):  # either step's answer tampered
                self.assertFalse(cur({"install_rule_inputs": {}, "fomod": [a if j != k else f"{LANG} / 日本語" for j, a in enumerate(ans)]}, exp))
            asked = []
            pick = lambda e, p: asked.append(p["step_idx"]) or [STEPS[p["step_idx"]][1 - p["step_idx"]]]
            self.assertEqual(ans, fomod_run(d, {}, pick))
            self.assertEqual([0, 1], asked)
            both = lambda e, p: [c["name"] for c in p["candidates"]]  # wrong arity for SelectExactlyOne
            for bad in (lambda e, p: None, lambda e, p: ["Klingon"], both, lambda e, p: 1 / 0):
                self.assertRaises(modops.FomodEscalation, fomod_run, d, {}, bad)
            verified = {"name": "Lang", "modid": 1, "fileid": 2, "tier": 1500}  # audited tiers never ask a model
            self.assertRaises(modops.FomodEscalation, fomod_run, d, {}, lambda e, p: ["English"], verified)
            with mock.patch("modops_size.VERIFIED_MAX", 500):  # tier 0 (SMOKE) is verified, never coerced to 1000
                self.assertRaises(modops.FomodEscalation, fomod_run, d, {}, lambda e, p: ["English"], {**verified, "tier": 0})
    def test_prop_female_horse_mount_oar_leak_and_quest_vmad_pex_audit(self):
        r, A = rng("W7anim"), "character/animations/"
        O, D = A + "OpenAnimationReplacer/S/", A + "DynamicAnimationReplacer/_CustomConditions/9/"
        LEAK = ({"horse/mt_ride.hkx": ""}, {O + "config.json": '{"conditions":[]}', O + "a.hkx": ""},
                {O + "config.json": '{"name":"Catwalk Preset","conditions":[],"conditionPresets":[]}', O + "a.hkx": ""},
                {A + "DynamicAnimationReplacer/_CustomConditions/8/_conditions.txt": "IsFemale()", A + "DynamicAnimationReplacer/_CustomConditions/8/a.hkx": "",
                 D + "_conditions.txt": "IsRidingMount()", D + "a.hkx": ""})
        SAFE = ({O + "config.json": '{"conditions":[{"condition":"IsFemale"}]}', O + "a.hkx": ""},
                {O + "config.json": '{"conditionPresets":[{"name":"Fem"}]}', O + "a.hkx": ""},
                {O + "config.json": '{"conditions":[{"condition":"PRESET","Preset":"Fem"}]}', O + "a.hkx": ""},
                {A + "female/a.hkx": "", A + "male/a.hkx": ""}, {D + "_conditions.txt": "IsFemale()", D + "a.hkx": ""})
        kinds = [("leak", f) for f in LEAK] + [("safe", f) for f in SAFE] + [("Unisex", LEAK[0]), ("Male", LEAK[1])]
        for i in range(20):
            with tempfile.TemporaryDirectory() as d:
                plan = {f"{r.choice(('Female', 'Girly', 'Princess Horse Riding'))} {k} {j}{word(r, 3)}": (k, f)
                        for j in range(r.randint(1, 6)) for k, f in [r.choice(kinds)]}
                for n, (_, files) in plan.items():
                    for rel, text in files.items(): put(Path(d) / "mods" / n / "meshes/actors" / rel, text)
                with self.subTest(seed=SEED, i=i, plan=list(plan)):
                    want = {n: "FEMALE_ANIM_SHARED_LEAK" for n, (k, _) in plan.items() if k == "leak"}
                    self.assertEqual(want, sort.vfs_ui_map_guard(d, list(plan))[1])
        vmad = lambda *ns: struct.pack("<hhH", 5, 2, len(ns)) + b"".join(struct.pack("<H", len(n)) + n.encode() + b"\0\0\0" for n in ns)
        for i in range(12):
            with tempfile.TemporaryDirectory() as d, self.subTest(seed=SEED, i=i):
                ctx, mod = SimpleNamespace(profile_dir=Path(d) / "p", mo2=Path(d), game=None), Path(d) / "mods/Q"
                scripts, deleted = [f"qf_{word(r, 5, string.ascii_lowercase)}_{k}" for k in range(r.randint(1, 4))], r.random() < 0.2
                self.assertEqual(scripts, ad.vmad_script_names(vmad(*scripts)))
                fate = {s: r.choice(("loose", "loose_be", "bsa", "missing", "corrupt")) for s in scripts}
                magic = {"loose": b"\xfa\x57\xc0\xde", "loose_be": b"\xde\xc0\x57\xfa", "corrupt": b"BAD!"}
                for s, f in fate.items():
                    if f in magic: put(mod / "scripts" / f"{s}.pex", magic[f] + b"\0" * 8)
                packed = {f"scripts/{s}.pex": magic["loose"] for s, f in fate.items() if f == "bsa"}
                put(mod / "Q.bsa", bsa_file(packed or {"scripts/none.pex": b"x"}))
                quest = record("QUST", 0x800, [sub("VMAD", vmad(*scripts))], 0x20 if deleted else 0)
                put(mod / "Q.esp", plugin_bytes([group("QUST", quest)]))
                put(ctx.profile_dir / "modlist.txt", "+Q\n"), put(ctx.profile_dir / "plugins.txt", "*Q.esp\n")
                rep, missing = audit.quest_script_audit(ctx), sorted(s for s, f in fate.items() if f == "missing")
                want = "FAIL" if deleted or "corrupt" in fate.values() else "WARN" if missing else "PASS"
                self.assertEqual((want, 1, missing), (rep["status"], rep["quests_checked"], rep["missing_pex"]))
                if not i:
                    sk = "meshes/actors/character/character assets/skeleton"
                    put(mod / "S.bsa", bsa_file({f"{sk}.nif": b"n", f"{sk}_female.nif": b"n"}))
                    put(ctx.profile_dir / "modops-vfs-guard.json", '{"ok": false}')
                    with mock.patch.dict(os.environ, {"MODOPS_NO_MODEL_CONFIG": "1"}):
                        dims = audit.holistic_qa(ctx)["dimensions"]
                    self.assertEqual((12, "FAIL", "PASS"), (len(dims), dims["patches"]["status"], dims["characters"]["status"]))
                    with mock.patch.dict(os.environ, {"MODOPS_NO_MODEL_CONFIG": "1"}):  # no load order and no game: unknown, never a FAIL
                        empty = audit.holistic_qa(SimpleNamespace(profile_dir=Path(d) / "empty", mo2=Path(d), game=None))["dimensions"]
                    self.assertEqual("UNKNOWN", empty["characters"]["status"])
    def test_prop_hostlock_llm_names_eviction_and_ambiguous_culprit_arbitration(self):
        import modops_hostlock as hl
        r, pool = rng("W7llm"), sorted(hl.LLM_NAMES) + ["SkyrimSE", "ModOrganizer", "explorer"]
        for i in range(40):
            mixed = lambda n: "".join(c.upper() if r.random() < 0.5 else c for c in n) + r.choice(("", ".exe", ".EXE"))
            rows = [(mixed(n), r.randint(1, 99999), n in hl.LLM_NAMES) for n in r.choices(pool, k=r.randint(0, 9))]
            text = "".join(f'"{n}","{p}","Console","1","1,024 K"\n' for n, p, _ in rows)
            with self.subTest(seed=SEED, i=i): self.assertEqual([p for _, p, llm in rows if llm], hl.llm_pids_from_tasklist(text))
        with mock.patch.object(ad, "_active_plugin_names", return_value=[]):
            for i in range(40):
                names, prov, tri, dlg = culprit_world(r, r.randint(2, 5))
                k, conf, how = r.randrange(len(names)), r.choice((0.75, 0.9, 0.5, 0.74)), r.choice(("ok", "none", "raise"))
                ans = {"choice": "none" if how == "none" else f"m{k}", "confidence": conf}
                fn = lambda *a, **kw: 1 / 0 if how == "raise" else {"ok": True, "answers": {"culprit": ans}}
                with mock.patch.object(ad, "_providers", return_value=prov):
                    got = ad.select_evidence_culprit(None, tri, dialog_dlls=dlg, decision_fn=fn)
                win = how == "ok" and conf >= 0.75 and len(names) > 1
                with self.subTest(seed=SEED, i=i): self.assertEqual((names[k] if win else "unknown", win), (got, "decision_arbitrated" in tri))


class AblationFailureModeRegressions(unittest.TestCase):
    def test_scalar_requires_and_locked_launcher_root(self):
        import modops_requirements as rq
        lux = [{"name": "Lux"}, {"name": "Lux Patch", "requires": "Lux", "patch_for": "Lux"}]
        self.assertEqual(lux, rq.curated_only(SimpleNamespace(lang="zh"), lux))
        self.assertEqual([lux[0]], rq.curated_only(SimpleNamespace(lang="zh"), [lux[0], {"name": "Orphan", "requires": "Missing"}]))
        with mock.patch.object(Path, "is_file", return_value=True), mock.patch.object(Path, "is_symlink", side_effect=PermissionError("locked")):
            self.assertEqual([], models.discover_launchers(roots=[Path("X:/locked")]))

    def test_resolve_nexus_rate_limit_failover_cache_keep_and_personal_archive_skip(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        dl, br = tmp / "dl", tmp / "browser"
        dl.mkdir(), br.mkdir()
        ctx = SimpleNamespace(downloads=dl, download_cache=None, mo2=tmp / "mo2")
        row = lambda mid, fid, arc: {"name": f"M{mid}-{fid}", "kind": "nexus", "modid": mid, "fileid": fid, "archive": arc}
        cache = lambda: json.loads((dl / ".modops-nexus-cache.json").read_text(encoding="utf-8"))
        limited = mock.patch.object(modops, "nexus_hash_batch", side_effect=modops.ModopsError("Nexus metadata API rate limited after bounded retries"))
        env = mock.patch.dict(os.environ, {"MODOPS_BROWSER_DOWNLOADS": str(br)})
        (a := br / "a.7z").write_bytes(b"7z\xbc\xaf\x27\x1c alpha")
        sec, digest = nx.SecretBuffer(bytearray(b"k" * 20)), modops.md5(a)
        with env, limited, mock.patch.object(nx, "read_credential", return_value=sec), mock.patch.object(nx, "md5_search", return_value=[{"modId": 5, "fileId": 6}]) as ms:
            self.assertEqual({"M5-6": dl / "a.7z"}, modops.resolve_nexus(ctx, [row(5, 6, "a.7z")], wait_seconds=0, write_page=False))
        self.assertEqual((digest, bytes(20), False), (ms.call_args.args[0], bytes(sec._buf), a.exists()))
        self.assertEqual([[{"modId": 5, "fileId": 6}]], [v["matches"] for v in cache().values()])  # the old browser path is pruned
        with env, mock.patch.object(modops, "nexus_hash_batch", side_effect=AssertionError("API")), mock.patch.object(nx, "md5_search", side_effect=AssertionError("API")):
            self.assertEqual({"M5-6": dl / "a.7z"}, modops.resolve_nexus(ctx, [row(5, 6, "a.7z")], wait_seconds=0, write_page=False))
        (b := dl / "b.7z").write_bytes(b"7z\xbc\xaf\x27\x1c beta")
        with env, limited, mock.patch.object(nx, "read_credential", return_value=None):
            with self.assertRaisesRegex(modops.ModopsError, "waiting for 1 manually clicked Nexus downloads"): modops.resolve_nexus(ctx, [row(7, 8, "b.7z")], wait_seconds=0, write_page=False)
            self.assertEqual((True, {"md5": modops.md5(b), "matches": None}), (b.exists(), cache()[next(k for k in cache() if k.startswith(str(b)))]))
            with self.assertRaisesRegex(modops.ModopsError, "rate limited"): modops.resolve_nexus(ctx, [row(7, 8, "b.7z")], wait_seconds=5, write_page=False)
        b.unlink()
        (ext := br / "ext.7z").write_bytes(b"7z\xbc\xaf\x27\x1c ext")
        keep, gone = f"{ext}|{(s := ext.stat()).st_size}|{s.st_mtime_ns}", f"{br / 'gone.7z'}|5|1"
        modops.write_json(dl / ".modops-nexus-cache.json", {**cache(), keep: {"md5": modops.md5(ext), "matches": []}, gone: {"md5": "0" * 32, "matches": []}})
        (dl / "c.7z").write_bytes(b"7z\xbc\xaf\x27\x1c gamma")
        with env, mock.patch.object(modops, "nexus_hash_batch", side_effect=lambda ds: {d: [] for d in ds}):
            self.assertEqual({}, modops.resolve_nexus(ctx, [row(9, 9, "z.7z")], wait_seconds=0, inventory_only=True, write_page=False))
        self.assertEqual((True, False, True), (keep in cache(), gone in cache(), any(k.startswith(str(dl / "c.7z")) for k in cache())))
        for name, data in (("notes.zip", b"PK\x03\x04 personal"), ("CoolMod-777-1-0-1700000000.7z", b"7z\xbc\xaf\x27\x1c cool"), ("uuid-blob", b"7z\xbc\xaf\x27\x1c blob")): (br / name).write_bytes(data)
        hits, notes = {modops.md5(br / "CoolMod-777-1-0-1700000000.7z"): [{"modId": 777, "fileId": 1}], modops.md5(br / "uuid-blob"): [{"modId": 777, "fileId": 2}]}, br / "notes.zip"
        with mock.patch.dict(os.environ, {"MODOPS_BROWSER_DOWNLOADS": ""}), mock.patch.object(modops, "_browser_download_dirs", return_value=[br]), mock.patch.object(modops, "md5", wraps=modops.md5) as hashed, \
                mock.patch.object(modops, "nexus_hash_batch", side_effect=lambda ds: {d: hits.get(d, []) for d in ds}) as q:
            got = modops.resolve_nexus(ctx, [row(777, 1, "CoolMod-777-1-0-1700000000.7z"), row(777, 2, "x.7z")], wait_seconds=0, write_page=False)
        self.assertEqual({"M777-1": dl / "CoolMod-777-1-0-1700000000.7z", "M777-2": dl / "uuid-blob.7z"}, got)
        self.assertEqual((True, False, False), (notes.exists(), any(c.args[0] == notes for c in hashed.call_args_list), any(modops.md5(notes) in c.args[0] for c in q.call_args_list)))

    def test_prop_caps_lock_shifted_digit_console_guard_and_balanced_keyup(self):
        import modops_newgame as ng
        shift = dict(zip("1234567890.", "!@#$%^&*()>"))
        def device(text, caps): return "".join(shift.get(c, c.upper()) if caps else c for c in text)  # BSWin32KeyboardDevice: CapsLock acts as Shift
        r = rng("caps-lock-console")
        cmds = ["coc bleakfallsbarrow01", "prid 8b466438", "player.moveto 8b3271ca"] + [" ".join(word(r, 8, string.ascii_lowercase + string.digits) for _ in range(r.randint(1, 3))) for _ in range(25)]
        self.assertEqual("COC BLEAKFALLSBARROW)!", device(cmds[0], True))
        self.assertEqual("PRID *B$^^$#*", device(cmds[1], True))
        self.assertEqual("PLAYER>MOVETO *B#@&!CA", device(cmds[2], True))
        with mock.patch.object(wq, "_send_input") as send:  # never reaches SendInput
            (wq._send_caps_vk(False), wq._send_caps_vk(True))
        self.assertEqual([(1, 0x14, 0x3A, 0), (1, 0x14, 0x3A, 0x2)], [(inp.type, inp.ki.wVk, inp.ki.wScan, inp.ki.dwFlags) for (inp, _), _k in send.call_args_list])
        for i, cmd in enumerate(cmds):
            with self.subTest(seed=SEED, i=i, cmd=cmd):
                st_ = {"caps": True}
                def vk(up, st_=st_):
                    if not up: st_["caps"] = not st_["caps"]  # the toggle flips on key down
                self.assertTrue(wq.clear_caps_lock(sleep=lambda s: None, lease=False, get_state=lambda st_=st_: int(st_["caps"]), send_vk=vk))
                self.assertEqual(cmd, device(cmd, st_["caps"]))
        for state in (0, 0xFFFE, -128):
            calls, sleeps = [], []
            with mock.patch.object(wq, "require_desktop_lease") as lease:
                self.assertFalse(wq.clear_caps_lock(sleep=sleeps.append, get_state=lambda state=state: state, send_vk=calls.append))
            self.assertEqual(([], [], 0), (calls, sleeps, lease.call_count), state)
        for state in (1, -127):
            for after, cleared in ((0, True), (1, False)):
                log, sleeps, reads = [], [], iter([state, after])
                with mock.patch.object(wq, "require_desktop_lease", side_effect=lambda name: log.append(("lease", name))):
                    self.assertEqual(cleared, wq.clear_caps_lock(sleep=sleeps.append, get_state=lambda: next(reads), send_vk=log.append))
                self.assertEqual(([("lease", "worldqa_caps_lock"), False, True], [0.06, 0.04]), (log, sleeps))
        def boom(s):
            if s == 0.06: raise RuntimeError("boom")
        log = []
        with self.assertRaisesRegex(RuntimeError, "boom"): wq.clear_caps_lock(sleep=boom, lease=False, get_state=lambda: 1, send_vk=log.append)
        self.assertEqual([False, True], log)
        def denied(up):
            log.append(up)
            if not up: raise wq.InputNotSent("denied")
        log = []
        with self.assertRaises(wq.InputNotSent): wq.clear_caps_lock(sleep=lambda s: None, lease=False, get_state=lambda: 1, send_vk=denied)
        self.assertEqual([False], log)
        class Raw:
            def __init__(self, scan): self._send_scan, self.sent, self.log = scan, 0, []
            def guard(self): self.log.append("guard")
            def key(self, code, *_): (self.log.append(code), setattr(self, "sent", self.sent + 1))
            def _mark_sent(self): self.log.append("mark")
        real = wq.clear_caps_lock
        for scan, states, head in ((lambda c, u: None, (1, 0), ["C"]), (wq._send_scan, (1, 0), ["guard", False, True, "mark", "C"]), (wq._send_scan, (1, 1), ["guard", False, True, "mark", "C"]), (wq._send_scan, (0,), ["guard", "C"])):
            raw, reads = Raw(scan), iter(states)  # (1, 1): readback stays on, yet VK_CAPITAL went out so _mark_sent still runs
            with mock.patch.object(wq, "clear_caps_lock", side_effect=lambda **k: real(**k, lease=False, get_state=lambda: next(reads), send_vk=raw.log.append)) as clr:  # Raw.key never reaches SendInput
                wq._type_console_chars(raw, cmds[0], lambda s: None)
            self.assertEqual((head, len(cmds[0])), (raw.log[:len(head)], raw.sent))
            self.assertEqual((0, None) if head == ["C"] else (1, raw._mark_sent), (clr.call_count, clr.call_args and clr.call_args.kwargs["on_emit"]))
        order = []
        with mock.patch.object(ng.KeySender, "send", lambda self, pid, key: order.append(key)), mock.patch.object(wq, "clear_caps_lock", side_effect=lambda **k: order.append(("caps", k["lease"]))) as clr:
            ng.type_text(ng.KeySender(lambda pid: None), 1, "prid 8b466438", sleep=(nap := lambda s: None), _ks=ng.KeySender.send)  # _ks = the send in place: stands in for the unpatched method
            self.assertEqual([("caps", False), *"prid", "space", *"8b466438"], order)
            self.assertEqual({"sleep": nap, "lease": False}, clr.call_args.kwargs)
            ng.type_text(ng.KeySender(lambda pid: None), 1, "prid 8b466438", sleep=lambda s: None)  # class-patched send, default _ks: no host CapsLock toggle
            inst, sent = ng.KeySender(lambda pid: None), []
            inst.send = lambda pid, key: sent.append(key)
            ng.type_text(inst, 1, "prid 8b466438", sleep=lambda s: None, _ks=ng.KeySender.send)
            ng.type_text(SimpleNamespace(send=lambda pid, key: sent.append(key)), 1, "prid 8b466438", sleep=lambda s: None)
            self.assertEqual((1, 26, 27), (clr.call_count, len(sent), len(order)))


class QustAliasActorGuardRegressions(FakeMO2, unittest.TestCase):
    UNSAFE, GUARDS = (286, 287, 289, 568), (353, 69, 72)

    @staticmethod
    def ctda(func, op=0, comp=1.0, runon=0, short=False):
        raw = struct.pack("<BB2xfHHIIIII", op, 0, comp, func, 0, 0, 0, runon, 0, 0xFFFFFFFF)
        return raw[:28] if short else raw

    def holds(self, cv, actor, truth):
        """Reference TESCondition item on a Subject ref; a non-actor (Container, FormType 28) crashes 1.7.104 under console TLS."""
        op, _, comp, func = struct.unpack_from("<BB2xfH", cv)
        runon = struct.unpack_from("<I", cv, 20)[0]
        if not runon and not op & 0x10 and not actor and func in self.UNSAFE: raise RuntimeError("EXCEPTION_ACCESS_VIOLATION SkyrimSE.exe+0CE325F reading 0x88")
        if op & 0x14: return bool(truth[cv])  # SwapSubjectAndTarget runs on the Target; UseGlobal compares a GLOB, not 1.0
        value = float(actor) if func == 353 and not runon else 0.0 if func in (69, 72) and not runon and not actor else float(truth[cv])
        return (value == comp) == (not op >> 5)

    def evaluate(self, ctdas, actor, truth):
        """OR binds to the next item; a false OR-clause stops the AND chain (short circuit)."""
        clause = False
        for cv in ctdas:
            clause = clause or self.holds(cv, actor, truth)
            if not cv[0] & 1:
                if not clause: return False
                clause = False
        return clause if ctdas and ctdas[-1][0] & 1 else True

    def segments(self, data):
        out = []
        for pos, kind, flags, _fid, end, _ in vfs.iter_records(io.BytesIO(data), len(data), vfs._tes4_end(data)):
            if kind == b"QUST":
                segs = [cur := ["quest", []]]
                for t, p in vfs.iter_subrecords(vfs._body(data, pos, end, flags)):
                    if t in (b"ALST", b"ALLS", b"ALED"): segs.append(cur := [t.decode(), []])
                    cur[1].append((t, p))
                out.append((flags, segs))
        return out

    @staticmethod
    def valid(seg): return [p for t, p in seg if t == b"CTDA" and len(p) in (28, 32)]

    def rand_ctda(self, r):
        return self.ctda(r.choice(self.UNSAFE + self.GUARDS + (46, 560, 1)), op=r.choice((0, 0, 0, 1, 1, 0x20, 0x21, 0x10, 0x04, 0x11)), comp=r.choice((1.0, 1.0, 0.0)),
                         runon=r.choice((0, 0, 0, 1, 2)), short=r.random() < 0.15)

    def rand_plugin(self, r):
        qusts = []
        for i in range(r.randint(1, 3)):
            subs = [sub("EDID", b"Q%d\0" % i)] + [sub("CTDA", self.rand_ctda(r)) for _ in range(r.randint(0, 2))]
            for k in range(r.randint(0, 4)):
                subs += [sub(r.choice(("ALST", "ALST", "ALLS")), struct.pack("<I", k)), sub("ALID", b"A\0"), *(sub("CTDA", self.rand_ctda(r)) for _ in range(r.randint(0, 5))), sub("ALED", b"")]
            subs += [sub("CTDA", self.rand_ctda(r)) for _ in range(r.randint(0, 1))]
            qusts.append(record("QUST", 0x800 + i, subs, flags=0x20 if r.random() < 0.08 else 0, compress=r.random() < 0.4))
        return plugin_bytes([group("NPC_", record("NPC_", 0x900, [sub("EDID", b"N\0")])), group("QUST", b"".join(qusts))])

    def alias_plugin(self, aliases, tag="ALST", quest=()):
        subs = [sub("EDID", b"Q\0"), *(sub("CTDA", c) for c in quest)]
        for k, conds in enumerate(aliases): subs += [sub(tag, struct.pack("<I", k)), sub("ALID", b"A\0"), *(sub("CTDA", c) for c in conds), sub("ALED", b"")]
        return plugin_bytes([group("QUST", record("QUST", 0x800, subs))])

    def check(self, raw, r, tag):
        fixed, n = ls.guard_qust_alias_ctdas(raw)
        self.assertEqual((fixed, 0), ls.guard_qust_alias_ctdas(fixed), tag)
        if not n: self.assertIs(raw, fixed, tag)
        before, after, inserted = self.segments(raw), self.segments(fixed), 0
        self.assertEqual([f for f, _ in before], [f for f, _ in after], tag)
        for (flags, s0), (_, s1) in zip(before, after):
            for (kind, a), (_, b) in zip(s0, s1):
                ca, cb = self.valid(a), self.valid(b)
                if kind != "ALST" or flags & 0x20 or a == b:
                    self.assertEqual(a, b, tag)
                else:
                    self.assertEqual(a[:(i := a.index((b"CTDA", ca[0])))] + [(b"CTDA", ls.IS_ACTOR_CTDA)] + a[i:], b, tag)
                    inserted += 1
                if kind != "ALST" or flags & 0x20: continue
                crashed = False
                for _ in range(4):
                    truth = {c: r.random() < 0.5 for c in ca + cb}
                    self.assertEqual(self.evaluate(ca, True, truth), self.evaluate(cb, True, truth), tag)
                    try: self.evaluate(ca, False, truth)
                    except RuntimeError: crashed = True
                    self.evaluate(cb, False, truth)
                truth = dict.fromkeys(ca + cb, True)
                try: self.evaluate(ca, False, truth)
                except RuntimeError: crashed = True
                self.assertTrue(not crashed or a != b, tag)
        self.assertEqual(n, inserted, tag)
        return fixed, n

    def test_prop_qust_alias_is_actor_guard_and_non_lod_crash_keep(self):
        r, c = rng("qust-alias-guard"), self.ctda
        smart = self.alias_plugin([[c(289), c(46, comp=0.0)]] * 3)
        horses = self.alias_plugin([[c(560, op=1), c(46), c(1), c(289, comp=0.0)]] * 20)
        for raw, want in ((smart, 3), (horses, 20)):
            ca = self.valid(self.segments(raw)[0][1][1][1])
            with self.assertRaises(RuntimeError): self.evaluate(ca, False, dict.fromkeys(ca, True))
            fixed, n = self.check(raw, r, "counterexample")
            cb = self.valid(self.segments(fixed)[0][1][1][1])
            self.assertEqual((want, False), (n, self.evaluate(cb, False, dict.fromkeys(cb, True))))
        safe = [self.alias_plugin([[c(289)]], tag="ALLS"), self.alias_plugin([[c(46)]], quest=[c(289)]), self.alias_plugin([[c(289, runon=1), c(568, runon=2)]]),
                *(self.alias_plugin([[c(g), c(286), c(289, op=1), c(568)]]) for g in self.GUARDS), self.alias_plugin([[c(353, short=True), c(287)]]), plugin_bytes([group("NPC_", record("NPC_", 0x900, []))])]
        for raw in safe: self.assertEqual((raw, 0), ls.guard_qust_alias_ctdas(raw))
        for conds in ([c(353, op=1), c(289)], [c(353, comp=0.0), c(289)], [c(353, op=0x20), c(289)], [c(46, op=1), c(353), c(289)], [c(353, runon=1), c(289)],
                      [c(353, op=0x10), c(289)], [c(353, op=0x04), c(289)], [c(69, op=0x10), c(289)]):
            self.assertEqual(1, self.check(self.alias_plugin([conds]), r, str(conds))[1])
        self.assertEqual(0, self.check(self.alias_plugin([[c(289, op=0x10)]]), r, "swapped 289")[1])
        seen = 0
        for i in range(160):
            with self.subTest(seed=SEED, i=i): seen += self.check(self.rand_plugin(r), r, f"plugin {i}")[1]
        self.assertGreater(seen, 20)
        with self.assertRaises(vfs.PluginError): ls.guard_qust_alias_ctdas(smart[:-5])
        # repair_lstring_defects: the overlay guards the winning QUST plugin, retries a NEW_CRASH_LOG LOD rollback and skips generator outputs
        prof, mods = self.ctx.profile_dir, self.mo2 / "mods"
        prof.mkdir(parents=True, exist_ok=True)
        for mod, fn, raw in (("Smart NPC Potions", "Smart_NPC_Potions.esp", smart), ("Clean Mod", "Clean.esp", safe[-1]), ("DynDOLOD Output", "DynDOLOD.esp", horses), ("Broken Mod", "Broken.esp", smart[:-5])):
            (mods / mod).mkdir(parents=True)
            (mods / mod / fn).write_bytes(raw)
        modops.write_text(prof / "modlist.txt", "+Smart NPC Potions\n+Clean Mod\n+DynDOLOD Output\n+Broken Mod\n")
        lod = {"status": "ROLLED_BACK", "reason": "VERIFY_CRASH:NEW_CRASH_LOG", "tools": {"dyndolod": {"mod": "DynDOLOD Output"}, "texgen": {"mod": "TexGen Output"}}}
        (prof / "modops-lod-auto.json").write_text(json.dumps(lod), encoding="utf-8")
        (prof / "modops-quarantine.json").write_text(json.dumps({"DynDOLOD Output": "a", "TexGen Output": "b", "Other": "c"}), encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()): rep = modops.repair_lstring_defects(self.ctx)
        overlay = mods / ls.OVERLAY_MOD
        self.assertEqual(([{"plugin": "Smart_NPC_Potions.esp", "mod": "Smart NPC Potions", "aliases_guarded": 3}], ["Smart_NPC_Potions.esp"], 0, smart),
                         (rep["qust_actor_guards"], sorted(p.name for p in overlay.glob("*.es*")), ls.guard_qust_alias_ctdas((overlay / "Smart_NPC_Potions.esp").read_bytes())[1], (mods / "Smart NPC Potions/Smart_NPC_Potions.esp").read_bytes()))
        self.assertEqual(("RECHECK", {"Other"}), (json.loads((prof / "modops-lod-auto.json").read_text(encoding="utf-8"))["status"], set(json.loads((prof / "modops-quarantine.json").read_text(encoding="utf-8")))))
        stamp = (overlay / "Smart_NPC_Potions.esp").stat().st_mtime_ns
        with contextlib.redirect_stdout(io.StringIO()): modops.repair_lstring_defects(self.ctx)
        self.assertEqual(stamp, (overlay / "Smart_NPC_Potions.esp").stat().st_mtime_ns)
        # rollback_fresh_autogen keeps LOD outputs only when a fresh NEW_CRASH_LOG names non-LOD plugins or an add-on DLL
        import modops_autogen
        fresh, crash = [{"mod": "DynDOLOD Output", "kind": "lod"}, {"mod": "TexGen Output", "kind": "lod"}, {"mod": "EasyNPC Output", "kind": "easynpc"}], {"status": "CRASH", "reason": "NEW_CRASH_LOG"}
        dx = lambda **k: {"status": "DIAGNOSED", "stale": False, "module": "SkyrimSE.exe", "plugins": ["Skyrim.esm", "Smart_NPC_Potions.esp"], "assets": [], **k}
        every = [r["mod"] for r in fresh]
        for report, world, want in (({"crash_diagnosis": dx()}, crash, ["EasyNPC Output"]), ({"crash_diagnosis": dx(module="po3_Tweaks.dll", plugins=[])}, crash, ["EasyNPC Output"]),
                                    ({"crash_diagnosis": dx(plugins=["DynDOLOD.esp"])}, crash, every), ({"crash_diagnosis": dx(assets=["textures/terrain/DynDOLOD/a.dds"])}, crash, every),
                                    ({"crash_diagnosis": dx(module="Occlusion.esp")}, crash, every), ({}, crash, every), ({"crash_diagnosis": dx(stale=True)}, crash, every),
                                    ({"crash_diagnosis": dx(plugins=[])}, crash, every), ({"crash_diagnosis": dx(module="ntdll.dll", plugins=[])}, crash, every),
                                    ({"crash_diagnosis": dx(status="ERROR")}, crash, every), ({"crash_diagnosis": dx(), "save_check": {"status": "FAIL", "reason": "x"}}, crash, every),
                                    ({"crash_diagnosis": dx()}, {"status": "CRASH", "reason": "CTD"}, every), ({"crash_diagnosis": dx(plugins=["Skyrim.esm"])}, crash, every),
                                    ({"crash_diagnosis": dx(plugins=["Skyrim.esm", "ccBGSSSE001-Fish.esm", "ccKRTSSE001_Altar.esl", "_ResourcePack.esl"])}, crash, every),
                                    *(({"crash_diagnosis": dx(plugins=["Smart_NPC_Potions.esp"], assets=[a])}, crash, every) for a in (r"meshes\terrain\tamriel\tamriel.4.0.0.btr", r"meshes\lod\whiterun\wr_lod.nif", r"lod\whiterun\whiterun.dds")),
                                    ({"crash_diagnosis": dx(assets=[r"meshes\actors\character\blood\spray.nif"])}, crash, ["EasyNPC Output"])):
            self.ctx._autogen_fresh = [dict(f) for f in fresh]
            with mock.patch.object(modops_autogen, "rollback_fresh_outputs", lambda ctx, reason, keep: [dict(f, reason=reason) for f in fresh if f["mod"] not in keep]), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(want, [row["mod"] for row in modops.rollback_fresh_autogen(self.ctx, report, world)], (report, world))
        gate = inspect.getsource(modops.run_one_game_stage)
        self.assertLess(gate.index("verify_crash_diagnosis(ctx, report, since=launch_ts)"), gate.index("rollback_fresh_autogen(ctx, report, world)"))



class Wave9HolisticVisualAndPbrInvariants(unittest.TestCase):
    def qa(self, ctx):
        with mock.patch.dict(os.environ, {"MODOPS_NO_MODEL_CONFIG": "1"}): return audit.holistic_qa(ctx)["dimensions"]
    def test_graphics_hdr_physical_sky_and_trp_sharpening_matrix(self):
        with tempfile.TemporaryDirectory() as d:
            ctx, mods = SimpleNamespace(profile_dir=Path(d) / "p", mo2=Path(d), game=None), Path(d) / "mods"
            trp, prof = mods / "Theo's Render Pipeline/SKSE/Plugins", ctx.profile_dir
            put(trp / "TRP.dll"), put(trp / "zh-TW.ini"), put(prof / "modlist.txt", "+Theo's Render Pipeline\n+Community Shaders\n")
            ini = lambda sharp: put(trp / "TheosRenderPipeline.ini", f"[Main]\nNeuralRenderingEnabled=true\n Sharpening = {sharp}\n")
            cs = lambda hdr, sky, ver="2.0.6-0": put(mods / "Community Shaders/SKSE/Plugins/CommunityShaders/SettingsUser.json",
                                                    json.dumps({"Version": ver, "HDR Display": {"enableHDR": hdr}, "Disable at Boot": {"PhysicalSky": sky}}))
            hw = lambda on: put(prof / "modops-hardware-report.json", json.dumps({"display": {"hdr_active": on}}))
            gfx = lambda: self.qa(ctx)["graphics"]
            ini("true"), put(prof / "plugins.txt", "*Skyrim.esm\n*Azurite Weathers III.esp\n")
            self.assertEqual(("WARN", ["TRP_DOUBLE_SHARPENING"]), (gfx()["status"], gfx()["missing"]))  # no hardware report and no CS 2 file: no new HDR code
            hw(True), cs(False, False, "1-1-1-0")
            self.assertEqual(["TRP_DOUBLE_SHARPENING"], gfx()["missing"])  # CS 1 has no HDR or PhysicalSky settings
            cs(False, False)
            g = gfx()
            self.assertEqual("WARN", g["status"])
            self.assertLessEqual({"CS_HDR_DISABLED_ON_HDR_DISPLAY", "CS_PHYSICAL_SKY_WEATHER_CONFLICT", "TRP_DOUBLE_SHARPENING"}, set(g["missing"]))
            cs(True, True), ini("false")
            self.assertEqual(("PASS", []), (gfx()["status"], gfx()["missing"]))
            put(mods.parent / "overwrite/SKSE/Plugins/TheosRenderPipeline.ini", "NeuralRenderingEnabled=1\nsharpening=TRUE\n")  # overwrite wins
            self.assertEqual(["TRP_DOUBLE_SHARPENING"], gfx()["missing"])
            (mods.parent / "overwrite/SKSE/Plugins/TheosRenderPipeline.ini").unlink()
            hw(False), cs(False, True), put(prof / "plugins.txt", "*Skyrim.esm\n*Lux - HDR.esp\n*Azurite Weathers III.esp\n")
            self.assertEqual(["LUX_HDR_ON_SDR_DISPLAY"], gfx()["missing"])
            (prof / "modops-hardware-report.json").unlink()
            self.assertEqual([], gfx()["missing"])  # unknown display: Lux HDR stays
            hw(False), put(prof / "plugins.txt", "*Skyrim.esm\nLux - HDR.esp\n")
            self.assertEqual(("PASS", []), (gfx()["status"], gfx()["missing"]))
            cs(True, False)
            self.assertEqual(["CS_HDR_ENABLED_ON_SDR_DISPLAY"], gfx()["missing"])  # weather plugin inactive: no PhysicalSky conflict
    def test_oar_preloading_override_warns_animations(self):
        with tempfile.TemporaryDirectory() as d:
            ctx, mods = SimpleNamespace(profile_dir=Path(d) / "p", mo2=Path(d), game=None), Path(d) / "mods"
            put(ctx.profile_dir / "modlist.txt", "+OAR\n")
            anim = lambda: (lambda a: (a["status"], a.get("warnings")))(self.qa(ctx)["animations"])
            self.assertEqual(("PASS", None), anim())  # no OAR ini
            for text, want in (("[Experimental]\nbDisablePreloading = false\n", ("WARN", ["OAR_PRELOADING_ENABLED"])),
                               ("[Experimental]\nbDisablePreloading=0\n", ("WARN", ["OAR_PRELOADING_ENABLED"])),
                               ("[Experimental]\nbDisablePreloading = true\n", ("PASS", None)),
                               ("[UI]\nbShowWelcomeBanner = false\n", ("PASS", None)),
                               ("[General]\nbDisablePreloading = false\n", ("PASS", None)),
                               ("[General]\nbDisablePreloading = false\n[Experimental]\nbDisablePreloading = true\n", ("PASS", None))):
                put(mods / "OAR/SKSE/Plugins/OpenAnimationReplacer.ini", text)
                self.assertEqual(want, anim(), text)
    def test_smp_hair_without_hdtsmp_dll_warns_and_disabled_dll_reinstalls(self):
        with tempfile.TemporaryDirectory() as d:
            ctx, mods = SimpleNamespace(profile_dir=Path(d) / "p", mo2=Path(d), game=None), Path(d) / "mods"
            anim = lambda: (lambda a: (a["status"], a.get("warnings")))(self.qa(ctx)["animations"])
            put(ctx.profile_dir / "modlist.txt", "+Vanilla hair - Salt and Wind 1.0\n")
            put(mods / "Vanilla hair - Salt and Wind 1.0/meshes/hair.nif")
            self.assertEqual(("PASS", None), anim())  # non-SMP hair needs no DLL
            put(ctx.profile_dir / "modlist.txt", "+Vanilla hair remake SMP - NPCs\n+Faster HDT-SMP\n")
            put(mods / "Vanilla hair remake SMP - NPCs/meshes/hair.nif")
            put(mods / "Faster HDT-SMP/SKSE/Plugins/hdtsmp64.dll.disabled-1.6.1170")
            self.assertEqual(("WARN", ["SMP_PHYSICS_DLL_MISSING"]), anim())
            put(mods / "Faster HDT-SMP/SKSE/Plugins/hdtsmp64.dll")
            self.assertEqual(("PASS", None), anim())
        for files, want in ((("SKSE/Plugins/hdtsmp64.dll.disabled-1.6.1170", "Tools/helper.dll"), False), (("SKSE/Plugins/hdtsmp64.dll.disabled-1.6.1170", "SKSE/Plugins/hdtsmp64.dll"), True), (("SKSE/Plugins/hdtsmp64.dll",), True)):
            with self.subTest(files=files), tempfile.TemporaryDirectory() as d:
                for rel in (*files, "Readme.txt"): put(Path(d) / rel)
                self.assertIs(want, modops.github_folder_intact(Path(d), {"sha256": "a" * 64}))
    def test_bos_subfolder_swap_ini_couples_formid_plugins(self):
        for rel in ("clutter_SWAP.ini", "BaseObjectSwapper/clutter_SWAP.ini", "baseobjectswapper/clutter_SWAP.ini"):
            with self.subTest(rel=rel), tempfile.TemporaryDirectory() as d:
                put(Path(d) / "Mod" / rel, "[Forms]\n0x800~TargetMod.esp|0x801~Other.esp\n")
                hit = audit._formid_coupled([Path(d) / "Mod"])
                self.assertEqual(("FORMID_CONFIG_REFERENCE",) * 2, (hit.get("targetmod.esp"), hit.get("other.esp")))
        with tempfile.TemporaryDirectory() as d:
            put(Path(d) / "Mod/BaseObjectSwapper/readme.txt", "0x800~TargetMod.esp")
            self.assertNotIn("targetmod.esp", audit._formid_coupled([Path(d) / "Mod"]))
    def test_vfs_pbr_clobbers_follow_priority_and_skip_generated_output(self):
        with tempfile.TemporaryDirectory() as d:
            ctx, mods = SimpleNamespace(profile_dir=Path(d) / "p", mo2=Path(d), game=None), Path(d) / "mods"
            pbr, sky, out = mods / "Illustrious Whiterun PBR", mods / "Skyland Whiterun", mods / "PGPatcher Output"
            put(pbr / "PBRNifPatcher/a.json", "{}"), put(pbr / "textures/whiterun/stone.dds"), put(pbr / "textures/whiterun/stone_rmaos.dds")
            put(pbr / "textures/terrain/tamriel/lod.dds"), put(sky / "textures/terrain/tamriel/lod.dds"), put(sky / "textures/whiterun/stone.dds")
            put(sky / "textures/whiterun/roof.dds"), put(out / "textures/whiterun/stone.dds"), put(ctx.profile_dir / "modops-textures.json", '{"purple_gate": "PASS"}')
            for top, want, status in (("Skyland Whiterun\n+Illustrious Whiterun PBR", (1, ["Skyland Whiterun"]), "WARN"), ("Illustrious Whiterun PBR\n+Skyland Whiterun", (0, []), "PASS")):
                with self.subTest(top=top):
                    put(ctx.profile_dir / "modlist.txt", f"+PGPatcher Output\n+{top}\n")
                    rep, tex = audit.vfs_pbr_clobbers(ctx), self.qa(ctx)["textures"]
                    self.assertEqual(want, (rep["clobbered_files"], rep["top_clobberers"]))
                    self.assertEqual((status, want[0], want[1]), (tex["status"], tex["pbr_clobbered"], tex["pbr_clobberers"]))
            put(sky / "PBRNifPatcher/b.json", "{}")  # a second PBR provider on top restores the PBR winner
            put(ctx.profile_dir / "modlist.txt", "+Skyland Whiterun\n+Illustrious Whiterun PBR\n")
            self.assertEqual(0, audit.vfs_pbr_clobbers(ctx)["clobbered_files"])
    def test_visual_fidelity_flags_clipped_sky_and_ringing_but_not_a_clean_frame(self):
        w, h = 64, 48
        frame = lambda f: bytes(c for y in range(h) for x in range(w) for c in f(x, y))
        ring = frame(lambda x, y: (255,) * 3 if y < h // 4 else (50, 200, 100, 0)[x % 4:x % 4 + 1] * 3)
        clean = frame(lambda x, y: (60 + y, 120 + y, 255) if y < h // 4 else (min(200, max(40, 40 + (x - 29) * 40)),) * 3)
        bad, good = wq.visual_fidelity_metrics(w, h, ring), wq.frame_metrics(w, h, clean)["visual_fidelity"]
        self.assertLessEqual({"SKY_WHITE_CLIPPED", "SEVERE_HALO_RINGING"}, set(bad["warnings"]))
        self.assertEqual((1.0, 1.0), (bad["sky_clip_fraction"], bad["halo_overshoot_ratio"]))
        self.assertEqual(([], 0.0, 0.0, 0.0), (good["warnings"], good["sky_clip_fraction"], good["halo_overshoot_ratio"], good["black_crush_fraction"]))
        self.assertGreaterEqual(good["dynamic_range_p95_p05"], 100.0)
        flat = wq.visual_fidelity_metrics(w, h, bytes([128]) * (w * h * 3))
        self.assertEqual((["FLAT_DYNAMIC_RANGE"], 0.0), (flat["warnings"], flat["dynamic_range_p95_p05"]))
        big = wq.visual_fidelity_metrics(3840, 2160, bytes(3840 * 2160 * 3))
        self.assertEqual((1.0, 0.0), (big["black_crush_fraction"], big["sky_clip_fraction"]))



class TestWaveW9bHolisticAndRenewalArbitration(FakeMO2, unittest.TestCase):
    @staticmethod
    def cand(i, **kw): return {"id": i, "name": i.upper(), "quality_tier": 2, "cht_coverage": 0.0, "esl": True, "supersedes": [], "known_defects": 0, "full_slots": 0,
                               "plugins": [], "dll": False, "runtimes": [], "save_safe": True, "pin_verified": True, **kw}
    def slots(self, *cs, locked=False): return {"s": {"current": "cur", "save_locked": locked, "candidates": [self.cand("cur", quality_tier=1), *cs]}}
    def arbitrate(self, slots, answer):
        calls, before = [], json.loads(json.dumps(slots))
        def fn(state, q):
            calls.append((state, q))
            if isinstance(answer, Exception): raise answer
            return answer
        src._arbitrate_renewal_ties(slots, decide_fn=fn)
        return calls, before, __import__("modops_size").plan_slot_renewals(slots)["s"]["id"]
    def test_confident_allowlisted_choice_wins_every_tie_without_touching_gates(self):
        r = rng("w9b-ties")
        for it in range(25):
            with self.subTest(seed=SEED, it=it):
                ids = [f"c{word(r, 4, string.ascii_lowercase)}{n}" for n in range(r.randint(2, 6))]
                slots, win = self.slots(*(self.cand(i, cht_coverage=0.5) for i in r.sample(ids, len(ids)))), r.choice(ids)
                calls, before, pick = self.arbitrate(slots, {"ok": True, "answers": {"winner": {"choice": win, "confidence": 0.88}}})
                self.assertEqual((1, win), (len(calls), pick))
                self.assertEqual(set(ids), set(calls[0][1]["winner"]["criteria"]))
                self.assertLess(len(json.dumps(calls[0])), 1200)
                strip = lambda sl: [{k: v for k, v in c.items() if k != "cht_coverage"} for c in sl["s"]["candidates"]]
                self.assertEqual(strip(before), strip(slots))  # tier, pin, save_safe and plugins never change
                self.assertEqual(before["s"]["candidates"][1:], [self.cand(c["id"], cht_coverage=0.5) for c in before["s"]["candidates"][1:]])
    def test_hallucinated_low_confidence_offline_or_raising_answers_keep_deterministic_order(self):
        ok = lambda choice, conf=0.88: {"ok": True, "answers": {"winner": {"choice": choice, "confidence": conf}}}
        for ans in (ok("evil-unpinned"), ok("cur"), ok("low"), ok(["a"]), ok("b", 0.55), ok("b", True), ok("b", "0.9"), ok("b", float("nan")), ok("b", 7),
                    {"ok": False, "reason": "offline"}, {"ok": True}, None, TimeoutError("timeout")):
            with self.subTest(ans=repr(ans)):
                slots = self.slots(self.cand("b"), self.cand("a"), self.cand("low", quality_tier=1), self.cand("evil-unpinned", quality_tier=3, pin_verified=False))
                calls, before, pick = self.arbitrate(slots, ans)
                self.assertEqual((1, before, "a"), (len(calls), slots, pick))
                self.assertEqual({"a", "b"}, set(calls[0][1]["winner"]["criteria"]))
    def test_unpinned_or_save_unsafe_candidates_never_enter_the_tie(self):
        win = {"ok": True, "answers": {"winner": {"choice": "b", "confidence": 0.99}}}
        for slots in (self.slots(self.cand("a"), self.cand("b", pin_verified=False)), self.slots(self.cand("a"), self.cand("b", save_safe=False), locked=True),
                      self.slots(self.cand("a"), self.cand("b", known_defects=1)), self.slots(self.cand("a"))):
            with self.subTest(slots=slots):
                calls, before, _ = self.arbitrate(slots, win)
                self.assertEqual(([], before), (calls, slots))
        with mock.patch.dict(os.environ, {"MODOPS_NO_MODEL_CONFIG": "1"}), mock.patch.object(models, "decide") as dec:
            src._arbitrate_renewal_ties(slots := self.slots(self.cand("a"), self.cand("b")))
            dec.assert_not_called()
    def test_discover_renewal_spec_passes_decide_fn_to_the_arbiter(self):
        self.catalog([])
        fn = lambda st, q: {"ok": False}
        with mock.patch.object(src, "_arbitrate_renewal_ties") as arb:
            src.discover_renewal_spec(self.ctx, slots_path=ROOT / "config" / "renewal-slots.json", decide_fn=fn)
        self.assertIs(fn, arb.call_args.kwargs["decide_fn"])

    def holistic(self, d, gated=True, decide=None):
        env = {"MODOPS_NO_MODEL_CONFIG": "1" if gated else "0"}
        ctx = SimpleNamespace(profile_dir=Path(d) / "p", mo2=Path(d), game=None)
        with mock.patch.dict(os.environ, env), mock.patch.object(models, "decide", decide or mock.Mock(return_value={"ok": False, "reason": "offline"})), \
                mock.patch.object(models, "discover_all", return_value={"summary": "none"}):
            return audit.holistic_qa(ctx)["dimensions"]
    def test_trp_user_ini_overrides_base_sharpening_including_numeric_true(self):
        with tempfile.TemporaryDirectory() as d:
            trp, prof = Path(d) / "mods/Theo's Render Pipeline/SKSE/Plugins", Path(d) / "p"
            put(trp / "TRP.dll"), put(trp / "zh-TW.ini"), put(prof / "modlist.txt", "+Theo's Render Pipeline\n")
            for base, user, flagged in (("false", "Sharpening = 1", True), ("true", "Sharpening = false", False), ("true", "Other=1", True),
                                        ("1", None, True), ("false", None, False), ("false", "sharpening=TRUE", True), ("true", "Sharpening = 10", False)):
                with self.subTest(base=base, user=user):
                    put(trp / "TheosRenderPipeline.ini", f"[Main]\nNeuralRenderingEnabled=true\nSharpening = {base}\n")
                    (trp / "TheosRenderPipeline.User.ini").unlink(missing_ok=True)
                    if user: put(trp / "TheosRenderPipeline.User.ini", f"[Main]\n{user}\n")
                    self.assertEqual(flagged, "TRP_DOUBLE_SHARPENING" in self.holistic(d)["graphics"]["missing"])
    def test_worldqa_visual_fidelity_flags_reach_graphics_and_the_decision_state(self):
        vf = {"flags": ["SKY_WHITE_CLIPPED", "SKY_WHITE_CLIPPED", 3], "sky_clip_fraction": 0.42}
        for doc in ({"evidence": {"frame_metrics": {"visual_fidelity": vf}}}, {"frame_metrics": {"visual_fidelity": vf}}):
            with self.subTest(doc=doc), tempfile.TemporaryDirectory() as d:
                put(Path(d) / "p/modlist.txt", ""), put(Path(d) / "p/modops-worldqa.json", json.dumps(doc))
                dec = mock.Mock(return_value={"ok": True, "answers": {"priority_action": {"choice": "ready"}}})
                g = self.holistic(d, gated=False, decide=dec)["graphics"]
                self.assertEqual((["SKY_WHITE_CLIPPED"], vf, "WARN"), (g["missing"], g["visual_fidelity"], g["status"]))
                state = dec.call_args.args[0]
                self.assertEqual(("WARN", 0, "SKY_WHITE_CLIPPED", 0, 0), (state["graphics"], state["pbr_clobbered"], state["gfx_issues"], state["english_left"], state["retired_dups"]))
                self.assertLess(len(json.dumps(state)), 1200)
        real = {"warnings": ["SEVERE_HALO_RINGING"], "halo_overshoot_ratio": 0.5}  # live worldqa shape: screenshots[].image.visual_fidelity.warnings
        for doc in ({"screenshots": [{"label": "final", "image": {"visual_fidelity": real}}]}, {"evidence": {"screenshots": [{"label": "final", "image": {"visual_fidelity": real}}]}}):
            with self.subTest(doc=doc), tempfile.TemporaryDirectory() as d:
                put(Path(d) / "p/modlist.txt", ""), put(Path(d) / "p/modops-worldqa.json", json.dumps(doc))
                g = self.holistic(d)["graphics"]
                self.assertEqual(real, g["visual_fidelity"])
                self.assertIn("SEVERE_HALO_RINGING", g["missing"])
        with tempfile.TemporaryDirectory() as d:
            put(Path(d) / "p/modlist.txt", ""), put(Path(d) / "p/modops-worldqa.json", "[1, 2]")
            self.assertNotIn("visual_fidelity", self.holistic(d)["graphics"])  # a malformed report is ignored
    def test_weather_overhaul_match_is_anchored_to_the_plugin_name(self):
        with tempfile.TemporaryDirectory() as d:
            prof = Path(d) / "p"
            put(prof / "modlist.txt", "+Community Shaders\n")
            put(Path(d) / "mods/Community Shaders/SKSE/Plugins/CommunityShaders/SettingsUser.json", json.dumps({"Version": "2.0.6-0", "Disable at Boot": {"PhysicalSky": False}}))
            for plug, hit in (("alexander_wander.esp", False), ("Wander.esp", True), ("Azurite Weathers III.esp", True), ("NAT-ENB.esp", True), ("my vivid weathers patch.esp", False)):
                with self.subTest(plug=plug):
                    put(prof / "plugins.txt", f"*Skyrim.esm\n*{plug}\n")
                    self.assertEqual(hit, "CS_PHYSICAL_SKY_WEATHER_CONFLICT" in self.holistic(d)["graphics"]["missing"])


V141_CODES = ("SKIN_HEAD_BODY_MISMATCH", "ORPHAN_HPH_ASSET", "PLAYER_NPC_OVERRIDE", "FSMP_WIND_EXPLOSION", "RFR_LEGACY_BOS_TARGET")
def v141_stack(d, skin=(), tri=None, nif=None, hph_esm=False, npc=None, hair=False, smp_dll=False, wind=None, bos=False, rfr=None, worldqa=None, files=()):
    """One mod per asset (no overlaps, so each owner wins); returns (dimensions, sorted v141 codes from holistic_qa)."""
    root, owners, plugins = Path(d), [], ["*Skyrim.esm"] + (["*High Poly Head.esm"] if hph_esm else [])
    def add(mod, rel, data=b"x"): owners.append(mod), put(root / "mods" / mod / rel, data)
    for part, mod, n in skin: add(mod, f"textures/actors/character/male/male{part}.dds", b"x" * n)
    for rel, data in files: add("Extra", rel, data)
    ca = "meshes/actors/character/character assets/"
    if tri: add(tri[0], ca + "femalehead.tri", b"x" * tri[1])
    if nif: add("HPH Head Mesh", ca + "femalehead.nif", b"x" * nif)
    if npc:
        fid, master, active = npc
        add("Bad Plugin", "Bad.esp", plugin_bytes([group("NPC_", record("NPC_", fid, [sub("EDID", b"Player\0")]))], masters=(master,)))
        plugins.append(("*" if active else "") + "Bad.esp")
    if hair: add("Vanilla hair remake SMP", "meshes/hair/smp/hair.xml", "<mass>0.01</mass>")
    if smp_dll: add("Faster HDT-SMP", "SKSE/Plugins/hdtsmp64.dll")
    if wind: add("FSMP Config", "SKSE/Plugins/hdtSkinnedMeshConfigs/configs.json", json.dumps({"wind": {"enabled": wind[0], "windStrength": wind[1]}}))
    if bos: add("Base Object Swapper", "SKSE/Plugins/po3_BaseObjectSwapper.dll")
    if rfr:
        if len(rfr) > 2 and rfr[2]: add("RFR Rules", "RuntimeFileResolver/00_bad.json", "{")
        add("RFR Rules", "RuntimeFileResolver/rules.json", json.dumps([{"target": rfr[0]}] if rfr[1] else {"target": rfr[0]}))
    put(root / "p/modlist.txt", "".join(f"+{m}\n" for m in dict.fromkeys(owners))), put(root / "p/plugins.txt", "\n".join(plugins) + "\n")
    if worldqa is not None: put(root / "p/modops-worldqa.json", json.dumps(worldqa))
    with mock.patch.dict(os.environ, {"MODOPS_NO_MODEL_CONFIG": "1"}):
        dims = audit.holistic_qa(SimpleNamespace(profile_dir=root / "p", mo2=root, game=None))["dimensions"]
    return dims, sorted({c for k in ("characters", "animations", "patches") for c in dims[k].get("warnings") or () if c in V141_CODES})
class V141CharacterFsmpRfrGapRegressions(unittest.TestCase):
    def codes(self, **kw):
        with tempfile.TemporaryDirectory() as d: return v141_stack(d, **kw)[1]
    def test_clean_stack_stays_pass(self):
        with tempfile.TemporaryDirectory() as d:
            dims, codes = v141_stack(d)
            self.assertEqual(([], None, None, None), (codes, *(dims[k].get("warnings") for k in ("characters", "animations", "patches"))))
    def test_skin_family_and_sk_dummy(self):
        bnp, mos = "BnP Male Skin", "Males of Skyrim by zzjay"
        for skin, bad in (([("head", bnp + " 2.2 fix", 9), ("body_1", bnp + " 4K", 9)], False),
                          ([("head", "BnP Female Skin 2.1 Update", 9), ("body_1", "BnP Female Skin 4K CBBE", 9)], False), ([("head", mos, 9), ("body_1", bnp, 9)], True),
                          ([("head", mos, 9), ("body_1", mos + " Update", 9), ("head_sk", bnp + " SK", 152)], True),
                          ([("head", bnp, 9), ("body_1", bnp + " v2", 9), ("body_1_sk", "BnP SK fix", 152)], False),
                          ([("head", mos, 9), ("body_1", mos, 9), ("head_sk", "Real SK", 4096)], False), ([("head", mos, 9)], False)):
            with self.subTest(skin=skin): self.assertEqual(["SKIN_HEAD_BODY_MISMATCH"] if bad else [], self.codes(skin=skin))
    def test_orphan_high_poly_head_morphs(self):
        for kw, bad in ((dict(tri=("Female Head Morphs for HPH", 10)), True), (dict(tri=("Female Head Morphs for HPH", 10), hph_esm=True), False),
                        (dict(tri=("Morphs", 200_001)), True), (dict(tri=("Morphs", 200_001), nif=200_001), False), (dict(tri=("Morphs", 10)), False)):
            with self.subTest(kw=kw): self.assertEqual(["ORPHAN_HPH_ASSET"] if bad else [], self.codes(**kw))
    def test_player_npc_override(self):
        for npc, bad in (((0x7, "Skyrim.esm", True), True), ((0x7, "Skyrim.esm", False), False), ((0x01000007, "Skyrim.esm", True), False),
                         ((0x7, "Other.esm", True), False), ((0x14, "Skyrim.esm", True), False)):
            with self.subTest(npc=npc): self.assertEqual(["PLAYER_NPC_OVERRIDE"] if bad else [], self.codes(npc=npc))
    def test_fsmp_wind_on_low_mass_hair(self):
        for kw, bad in ((dict(hair=True, smp_dll=True, wind=(True, 1.0)), True), (dict(hair=True, smp_dll=True, wind=(True, 0.1)), False),
                        (dict(hair=True, smp_dll=True, wind=(False, 5)), False), (dict(smp_dll=True, wind=(True, 5)), False),
                        (dict(hair=True, smp_dll=True, wind=(True, "junk")), False), (dict(hair=True, smp_dll=True), False)):
            with self.subTest(kw=kw): self.assertEqual(["FSMP_WIND_EXPLOSION"] if bad else [], self.codes(**kw))
    def test_rfr_legacy_root_bos_target(self):
        for kw, bad in ((dict(bos=True, rfr=("Data\\foo_SWAP.ini", True, True)), True), (dict(bos=True, rfr=("foo_SWAP.ini", False)), True),
                        (dict(bos=True, rfr=("Data\\BaseObjectSwapper\\foo_SWAP.ini", True)), False), (dict(rfr=("foo_SWAP.ini", True)), False)):
            with self.subTest(kw=kw):
                with tempfile.TemporaryDirectory() as d: dims, codes = v141_stack(d, **kw)
                self.assertEqual((["RFR_LEGACY_BOS_TARGET"] if bad else [], bad), (codes, dims["patches"]["status"] == "WARN"))
    def test_live_character_flags_reach_characters_and_graphics(self):
        for doc in ({"advisor": {"summary": {"warnings": ["HAIR_FLOATING_EXPLODED", "BOGUS"]}}},
                    {"screenshots": [{"label": "final", "image": {"visual_fidelity": {"warnings": ["HAIR_FLOATING_EXPLODED"]}}}]}):
            with self.subTest(doc=doc), tempfile.TemporaryDirectory() as d:
                dims = v141_stack(d, worldqa=doc)[0]
                self.assertEqual((["HAIR_FLOATING_EXPLODED"], "WARN"), (dims["characters"]["warnings"], dims["characters"]["status"]))
                self.assertIn("HAIR_FLOATING_EXPLODED", dims["graphics"]["missing"])
                self.assertNotIn("BOGUS", dims["graphics"]["missing"])
    def test_frtri003_vertex_count_beats_file_size(self):
        for verts, bad in ((996, False), (2000, False), (2001, True), (4524, True)):
            with self.subTest(verts=verts): self.assertEqual(["ORPHAN_HPH_ASSET"] if bad else [], self.codes(files=[("meshes/actors/character/character assets/femalehead.tri", (b"FRTRI003" + struct.pack("<I", verts)).ljust(342_000, b"\0"))]))
    def test_female_skeleton_at_the_real_se_path(self):
        for folder, found in (("character assets female", True), ("character assets", True), ("character assets male", False)):
            with self.subTest(folder=folder), tempfile.TemporaryDirectory() as d: self.assertIs(found, v141_stack(d, files=[(f"meshes/actors/character/{folder}/skeleton_female.nif", b"x")])[0]["characters"]["skeleton_female"])
    def test_live_world_report_wins_over_stale_worldqa(self):
        with tempfile.TemporaryDirectory() as d:
            put(Path(d) / "p/modops-world.json", json.dumps({"screenshots": [{"image": {"visual_fidelity": {"warnings": ["SEVERE_HALO_RINGING"]}}}], "advisor": {"summary": {"warnings": ["HAIR_FLOATING_EXPLODED"]}}}))
            dims = v141_stack(d, worldqa={"frame_metrics": {"visual_fidelity": {"flags": ["SKY_WHITE_CLIPPED"]}}})[0]
            self.assertEqual((["SEVERE_HALO_RINGING", "HAIR_FLOATING_EXPLODED"], ["HAIR_FLOATING_EXPLODED"]), (dims["graphics"]["missing"], dims["characters"]["warnings"]))
    def test_post_lod_migrates_fresh_dyndolod_swap_before_launch_and_readback(self):
        import test_h1_e2e_hooks as h1
        with tempfile.TemporaryDirectory() as d:
            ctx, seen, out = h1.make_ctx(d), [], Path(d) / "mo2/mods/DynDOLOD Output"
            put(out / "DynDOLOD_SWAP.ini", "[Forms]\n"), put(ctx.mo2 / "mods/BOS/SKSE/Plugins/po3_BaseObjectSwapper.dll"), put(ctx.profile_dir / "modlist.txt", "+DynDOLOD Output\n+BOS\n")
            look = lambda ret: lambda *a: (seen.append(((out / "DynDOLOD_SWAP.ini").exists(), (out / "BaseObjectSwapper/DynDOLOD_SWAP.ini").is_file())), ret)[1]
            with h1.E1FinalVerify._verify_patches(None, stage=mock.patch.object(modops, "run_one_game_stage", look(0)), readback=mock.patch.object(modops, "go_readback_failed", look(False))): modops.post_lod_final_verify(ctx, SimpleNamespace(), [], lambda *a, **k: {})
            self.assertEqual([(False, True)] * 2, seen)
    def test_advisor_asks_character_questions_in_world_and_flags_at_065(self):
        class Client:
            def __init__(s, extra): s.extra, s.asked = extra, []
            def state(s): return "ready"
            def evaluate(s, state, questions, images=None):
                s.asked.append(set(questions))
                p = lambda key, c: {"choice": c, "probabilities": {k: float(k == c) for k in wq.ADVISOR_QUESTIONS[key]["criteria"]}}
                return {"screen": p("screen", "in_world"), "action": p("action", "none"), "render_defect": {"noul": 0.1}, "error_text": {"noul": 0.1},
                        **{k: {"noul": v} for k, v in s.extra.items() if k in questions}}
        neck, hair = "neck_seam_or_grey_face", "floating_or_exploded_hair"
        for signal, extra, want in (("walk_end", {neck: 0.7, hair: 0.64}, ["CHARACTER_NECK_SEAM_OR_GREY_FACE"]), ("idle_end", {neck: 0.2, hair: 0.65}, ["HAIR_FLOATING_EXPLODED"]),
                                    ("menu_settled", {neck: 0.9, hair: 0.9}, None), ("walk_end", {}, None)):
            with self.subTest(signal=signal, extra=extra):
                adv = wq.LiveAdvisor(client := Client(extra))
                adv.start()
                self.assertTrue(adv.submit("a.png", {"stage": "walk", "seconds_since_launch": 1.0, "controller_signal": signal}))
                end = time.monotonic() + 10
                while adv.completed < 1 and time.monotonic() < end: time.sleep(0.005)
                adv.stop(), adv.join(5)
                ev = adv.evidence()
                self.assertEqual((want, signal != "menu_settled"), (ev["summary"].get("warnings"), neck in client.asked[0]))
                self.assertNotIn("label", ev["calls"][0])  # old-schema answers in world parse cleanly


class HeadPartExtrasAndSpawnFlagTests(unittest.TestCase):
    def test_hnam_extra_parts_expand_transitively_cycle_safe_and_follow_the_winning_override(self):
        r = rng("hnam")
        for i in range(8):
            P, E1, E2, C1, C2, Q = r.sample(range(0x800, 0xFFFFFF), 6)
            hd = lambda fid, *h: record("HDPT", fid, [sub("PNAM", struct.pack("<I", r.randrange(5)))] + [sub("HNAM", struct.pack("<I", x)) for x in h])
            ref, row = (lambda f: f"base.esp:{f:06x}"), (lambda *f: {"face": tuple((b"PNAM", f"base.esp:{x:06x}".encode()) for x in f), "rnam": None, "female": False})
            with self.subTest(seed=SEED, i=i), tempfile.TemporaryDirectory() as d:
                (base := Path(d) / "base.esp").write_bytes(plugin_bytes([group("HDPT", hd(P, E1, 0) + hd(E1, E2) + hd(E2) + hd(C1, C2) + hd(C2, C1) + hd(Q))]))
                (over := Path(d) / "over.esp").write_bytes(plugin_bytes([group("HDPT", hd(P))], masters=("base.esp",)))
                t = vfs.HeadTables({"base.esp": base}, ["base.esp"])
                self.assertEqual(set(), vfs.face_diff(row(P), row(P, E1, E2), t))  # E3DemoTowerBandit: canonical PNAM without redundant HNAM children
                self.assertEqual({ref(C1), ref(C2)}, t.effective_parts(row(C1)))
                self.assertEqual({"PNAM"}, vfs.face_diff(row(P), row(P, Q), t))  # an unreachable part is still a real diff
                (add := Path(d) / "add.esp").write_bytes(plugin_bytes([group("HDPT", hd(P, 0x01000000 | Q))], masters=("base.esp",)))
                b_add = {"face": ((b"PNAM", f"base.esp:{P:06x}".encode()), (b"PNAM", f"add.esp:{Q:06x}".encode())), "rnam": None, "female": False}
                for x, y in ((row(P), b_add), (b_add, row(P))): self.assertEqual(set(), vfs.face_diff(x, y, vfs.HeadTables({"base.esp": base, "add.esp": add}, ["base.esp", "add.esp"])))
                t2 = vfs.HeadTables({"base.esp": base, "over.esp": over}, ["base.esp", "over.esp"])
                (t2._load("base.esp"), t2._load("over.esp"), self.assertEqual({ref(P)}, t2.effective_parts(row(P))))
    def test_executor_spawn_flags_are_accepted_by_create_process(self):
        argv, real, seen = (["cmd.exe", "/c", "exit", "0"] if os.name == "nt" else [sys.executable, "-B", "-c", ""]), models.subprocess.Popen, []
        spy = lambda *a, **k: seen.append((real(*a, **k), k.get("creationflags", 0))) or seen[-1][0]
        with mock.patch.object(models, "_launch_argv", return_value=argv), mock.patch.object(models.subprocess, "Popen", spy):
            self.assertFalse(models.ensure_executor_server("basalt", port_probe=lambda p: False, timeout=0.01, sleep=lambda s: None)["ok"])
        self.assertEqual(1, len(seen))  # DETACHED_PROCESS ignores CREATE_NO_WINDOW on Win32
        self.assertEqual((0, False), (seen[0][0].wait(timeout=5), seen[0][1] & 0x08000008 == 0x08000008))


class SheatheDrawReissueRaceTests(unittest.TestCase):
    def test_sheathe_first_person_waits_past_native_draw_reissue_window(self):
        import test_action_qa as _aq
        seen = []
        class ReissueBridge(_aq.PollingBridge):  # ModOpsQACoc drawUntil: every state poll inside 3 s restarts the 1.4 s draw
            draw_until = anim_ready_at = None
            last_state_at, draw_gap = 0.0, 0.0
            def request(self, command, **kw):
                now = self.clock.monotonic()
                if command == "draw": self.draw_gap, self.draw_until, self.anim_ready_at = now - self.last_state_at, now + 3.0, now + 1.4
                elif command == "state" and self.anim_ready_at is not None:
                    if now < self.draw_until: self.anim_ready_at = now + 1.4
                    elif now >= self.anim_ready_at: self.state["weapon_drawn"], self.anim_ready_at = True, None
                rep = super().request(command, **kw)
                if command == "state": self.last_state_at = self.clock.monotonic()
                if rep["casting_flames"]: self.state["weapon_drawn"] = False  # SBF_CastStopLeft
                return rep
        orig_key = _aq.Sender.key
        def key_hook(sender, name, ms=80, *, during=None):
            b = sender.bridge
            if name == "R" and b.anim_ready_at is not None:  # R mid-draw aborts the in-flight draw
                b.anim_ready_at, b.state["weapon_drawn"] = None, False
                return sender.action(name, ms, during)
            return orig_key(sender, name, ms, during=during)
        with mock.patch.object(_aq.Sender, "key", key_hook):
            res, _, _ = _aq.ActionQAOffline("run_actions").run_actions(bridge_factory=lambda *a, **k: (seen.append(ReissueBridge(*a, **k)), seen[-1])[1])
        sfp = next(g for g in res["groups"] if g["name"] == "sheathe_first_person")
        self.assertGreaterEqual(seen[0].draw_gap, 0.59)
        self.assertEqual(("PASS", "PASS", "sheathed", 1), (res["status"], sfp["status"], sfp.get("weapon_state_at_start"), sum(1 for i in sfp["input"] if i.get("key") == "R")))


class W15VersionAndUpdateHonesty(FakeMO2, unittest.TestCase):
    def test_version_newer_known_pairs(self):
        chain = ("0", "1.7.99", "1.7.104", "2.0-alpha", "2.0-beta.2", "2.0-beta9", "2.0-rc1", "2.0rc2", "2.0", "2.0.1", "2.1-rc1", "2.1", "4.1.5", "4.1.5f", "4.1.5g", "5.0.0-beta", "5.0.0")
        for (i, a), (j, b) in itertools.product(enumerate(chain), repeat=2):
            with self.subTest(a=a, b=b): self.assertIs(i > j, modops.version_newer(a, b))
        for a, b in (("2.0.0", "2.0"), ("2.0", "2"), ("v2.0", "2.0.0.0"), ("unknown", "1"), ("1", "unknown")): self.assertFalse(modops.version_newer(a, b) or "unknown" not in (a, b) and modops.version_newer(b, a), (a, b))
        self.assertTrue(modops.version_newer("2.0a", "2.0") and modops.version_newer("xedit-4.1.5g", "4.1.5f"))  # a bare letter is a later hotfix, never an alpha
    def test_tools_come_first_and_a_429_opens_the_breaker(self):
        r, tools = rng("W15U"), [{"id": f"t{i}", "label": f"T{i}", "source": "nexus", "ref": 10 + i, "version": "1.0"} for i in range(4)]
        self.ctx.profile_dir.mkdir(), self.enterContext(mock.patch.object(modops.tool_engine, "tool_registry_status", return_value=tools))
        for limit in (0, 1, 3, 4, *(r.randint(5, 30) for _ in range(4))):
            calls, rows = [], [self.entry(f"M{i}", kind="nexus", modid=1000 + i, fileid=4) for i in range(30)]
            def lookup(mid):
                calls.append(mid)
                if len(calls) > limit: raise modops.ModopsError("Nexus metadata API rate limited (Retry-After 3600s)")
                return [{"fileId": 9, "name": "f", "version": "2.0", "category": "MAIN"}]
            with self.subTest(seed=SEED, limit=limit), contextlib.redirect_stdout(io.StringIO()):
                res = modops.detect_updates(self.ctx, rows, nexus_lookup=lookup, github_lookup=lambda _r: "0")
                seen = {x["name"]: x for x in res if x["source"] == "tool"}
                self.assertEqual(([10, 11, 12, 13, *range(1000, 1030)][:limit + 1], max(0, limit - 4)), (calls, sum(x["source"] == "nexus" for x in res)))
                self.assertEqual([("2.0", True) if i < limit else ("unknown", None) for i in range(4)], [(seen[t["label"]]["available"], seen[t["label"]].get("update")) for t in tools])
class W15StopAndSort(unittest.TestCase):
    def test_a_surviving_pid_is_never_reported_as_stopped(self):
        for rc, term, survives in itertools.product((0, 1), (False, True), (False, True)):
            alive, terminate = {5}, lambda _pid: (survives or alive.clear(), term and not survives)[1]
            with self.subTest(rc=rc, term=term, survives=survives), mock.patch.object(st, "skyrim_pids", side_effect=lambda **_k: set(alive)), mock.patch.object(st, "terminate_tree", return_value=SimpleNamespace(returncode=rc)), \
                    mock.patch.object(st, "_win_terminate_pid", side_effect=terminate), mock.patch.object(st.os, "name", "nt"): self.assertEqual([] if survives else [5], st.stop_owned_skyrim(set()))
    def test_heap_topological_equals_the_reference_scan(self):
        r = rng("W15T")
        for i in range(250):
            nodes = r.sample(range(100), r.randint(1, 14))
            deps, rank = {n: r.sample(nodes[:k], r.randint(0, min(k, 3))) for k, n in enumerate(nodes)}, {n: r.randint(0, 2) for n in nodes if r.random() < .8}
            shown, want = r.sample(nodes, len(nodes)), []
            while len(want) < len(nodes): want.append(min((n for n in shown if n not in want and set(deps[n]) <= set(want)), key=lambda n: (rank.get(n, shown.index(n)), shown.index(n))))
            with self.subTest(seed=SEED, i=i): self.assertEqual(want, sort.topological(shown, deps, rank))
            if (kid := next((n for n in nodes if deps[n]), None)) is not None: self.assertRaisesRegex(ValueError, "cycle", sort.topological, shown, {**deps, deps[kid][0]: [kid]})
class W15HardwareTuning(FakeMO2, unittest.TestCase):
    HW = {"width": 2560, "height": 1440, "refresh_hz": 144, "vrr": None, "gpu": "NVIDIA GeForce RTX 4090"}
    def setUp(self):
        super().setUp(), self.profile_files(modlist=f"+{mcm.MOD_NAME}\n+Core\n")
        self.dlls, self.settings = self.mo2 / "mods/Core/SKSE/Plugins", self.base / "absent.json"
        put(self.dlls / "EngineFixes.toml", "[Patches]\n"), put(self.dlls / "SSEDisplayTweaks.ini", "[Render]\n")
    def tune(self, hw=None, **kw): return st.tune(self.ctx, hardware={**self.HW, **(hw or {})}, **kw)
    def test_unknown_vrr_caps_at_refresh_and_overrides_persist(self):
        modops.write_json(self.ctx.catalogue, {"entries": [], "scale": {"vrr": True}})  # the catalogue cannot know this monitor
        with mock.patch.object(hwm.ctypes, "CDLL", side_effect=OSError): self.assertIsNone(hwm.nvapi_vrr())
        for hz in (60, 100, 144, 240): self.assertEqual(hz, self.tune({"refresh_hz": hz}, dry_run=True)["framerate_limit"])
        modops.write_json(self.settings, {"mo2_root": "x"})
        self.tune({"vrr": True}, vrr="off", fps=90, dry_run=True)
        self.assertNotIn("tune", modops.load_json(self.settings))
        self.tune({"vrr": True}, vrr="off", fps=90), setattr(self.ctx, "command", "go")  # go passes the catalogue default, never an owner choice
        got = self.tune({"vrr": True}, fps="auto", dry_run=True)
        self.assertEqual((90, "local-settings", False), (got["framerate_limit"], got["policy"]["vrr_source"], got["policy"]["vrr"]))
        setattr(self.ctx, "command", "tune"), self.tune(vrr="auto", fps="auto")
        self.assertEqual({"mo2_root": "x"}, modops.load_json(self.settings))
    def test_vram_rounding_presets_and_fresh_cs_seed(self):
        for gib, card, name in ((5.8, 6, "medium"), (7.75, 8, "high"), (11.75, 12, "ultra-gi"), (15.75, 16, "ultra"), (31.43, 31, "ultra"), (31.84, 32, "ultra")):
            modops.write_json(self.ctx.profile_dir / "modops-hardware-report.json", {"gpu": {"vram_bytes": int(gib * 2**30)}})
            self.assertEqual((card, name), (hwm.vram_gib(gib * 2**30), st._hw_preset(self.ctx)["name"]))
        put(self.dlls / "CommunityShaders.dll")
        seed = self.mo2 / "mods" / mcm.MOD_NAME / "SKSE/Plugins/CommunityShaders/SettingsUser.json"
        self.assertFalse(self.tune(dry_run=True) and seed.exists())
        self.tune()
        self.assertEqual(("2-0-6-0", 3), ((cs := modops.load_json(seed))["Version"], cs["Upscaling"]["upscaleMethod"]))
        self.assertEqual([], st.readback(self.ctx, hardware=self.HW)["differences"])
    def test_cs_seed_needs_the_dll_and_never_replaces_an_owner_file(self):
        seed = self.mo2 / "mods" / mcm.MOD_NAME / "SKSE/Plugins/CommunityShaders/SettingsUser.json"
        self.tune(), self.assertFalse(seed.exists())  # no CommunityShaders.dll
        put(self.dlls / "CommunityShaders.dll"), put(own := self.dlls / "CommunityShaders/SettingsUser.json", '{"Version": "2-0-6-0", "Upscaling": {}, "Mine": 7}')
        self.tune(), self.assertEqual((False, 7), (seed.exists(), modops.load_json(own)["Mine"]))
        own.unlink(), self.tune(), self.assertEqual("2-0-6-0", modops.load_json(seed)["Version"])
    def test_gpu_tokens_battery_and_compile_threads(self):
        r, keys = rng("W15G"), ("AutoHDREnable", "SwapEffectUpgradeEnable", "AppStatus")
        for i in range(80):
            keep = [f"{k}={r.randint(0, 9)}" for k in r.sample(keys, r.randint(0, 3))]
            prev = [*keep, *(f"{r.choice(('GpuPreference', 'gpupreference', ' GPUPREFERENCE'))}={r.randint(0, 2)}" for _ in range(r.randint(0, 2)))]
            got = r.shuffle(prev) or hwm._merge_tokens(";".join(prev) + r.choice(("", ";")) if prev else None, {"GpuPreference": 2})
            with self.subTest(seed=SEED, i=i, prev=prev): self.assertEqual((sorted([*keep, "GpuPreference=2", ""]), got), (sorted(got.split(";")), hwm._merge_tokens(got, {"GpuPreference": 2})))
        for battery in (False, True):
            with mock.patch.object(hwm, "has_battery", return_value=battery): fake = _os.FakeOS(); res = hwm.apply_os_optimization(self.ctx, runner=fake.run, reg_reader=fake.read, cache_dirs=[])
            self.assertEqual(("ADVISORY" if battery else "CHANGE", not battery), (res["audit"]["checks"]["power_plan"]["status"], "power_plan" in [s["name"] for s in res["steps"]]))
        for total in (8, 16, 31.8, 64, 192):
            free = [SimpleNamespace(total_phys=int(total * 2**30), q0=r.randrange(2**33)) for _ in range(5)]  # free RAM moves between runs; installed RAM decides
            with mock.patch.object(hwm, "memory_status", side_effect=free), mock.patch.object(st, "_physical_cores", return_value=12):
                self.assertEqual([{"cpu_cores": 12, "total_ram_gb": round(total), "compiler_threads": min(10, round(total) // 2)}] * 5, [mcm._probe_hw(self.ctx, None, None, {}) for _ in free])
class W15PexAndQaEvidence(unittest.TestCase):
    def test_pex_shows_exactly_the_literals_that_reach_the_screen(self):
        r = rng("W15P")
        for i in range(80):
            names, funcs, want = [b"Debug", b"Notification", b"MessageBox", b"::nonevar", b"Trace", b"fn"], [], set()
            for n in range(r.randint(1, 5)):
                shown, leaked, plain = r.random() < .7, r.random() < .3, r.random() < .8
                text = f"You found relic {n}!" if plain else f"Relic{n}"
                names.append(text.encode())
                funcs += [(25, [(1, 0), (1, r.choice((1, 2)) if hit else 4), (1, 3), (3, 1), (2, len(names) - 1)]) for hit in [True] * shown + [False] * leaked]
                if shown and plain and not leaked: want.add(text)
            with self.subTest(seed=SEED, i=i): self.assertEqual(want, set(tr.pex_literals("W15Unlisted", _pex.make_pex(names, functions=[(5, funcs)]))))
    def test_visual_defects_need_two_distinct_captures(self):
        r = rng("W15V")
        for i in range(80):
            shots = [(r.choice(sorted(wq.HEALTH_DEFECTS)), f"s{n}", r.random() < .7) for n in range(r.randint(0, 5))]
            flags = [(r.choice(sorted(wq.CHARACTER_FLAGS)), f"a{r.randint(0, 2)}", r.choice((0.0, wq.ADVISOR_ACT_P - .01, wq.ADVISOR_ACT_P, 1.0))) for _ in range(r.randint(0, 5))]
            res, hits = {"mod_health": {s: {"choice": c, "status": "FAIL" if bad else "PASS"} for c, s, bad in shots}, "advisor": {"calls": [{"screenshot": s, "answers": {q: p}} for q, s, p in flags]}}, {}
            for code, s in [(wq.HEALTH_DEFECTS[c], s) for c, s, bad in shots if bad] + [(wq.CHARACTER_FLAGS[q], s) for q, s, p in flags if p >= wq.ADVISOR_ACT_P]: hits.setdefault(code, set()).add(s)
            for lang in (True, False):
                want = {c for c, seen in hits.items() if len(seen) > 1 and (lang or c != "ENGLISH_LEAK")}
                with self.subTest(seed=SEED, i=i, lang=lang): self.assertEqual(want, {b["code"] for b in wq.visual_blocking_defects(res, gate_language=lang)})
    def test_same_scene_pair_blocks_twice_and_marks_a_one_frame_defect_transient(self):
        states = ("PASS", "FAIL", "UNVERIFIED")
        for (first, second), a, b in itertools.product(wq.HEALTH_PAIRS.items(), states, states):
            health = {first: {"status": a, "choice": "visual_artifact"}, second: {"status": b, "choice": "visual_artifact"}}
            with self.subTest(pair=first, a=a, b=b), mock.patch("builtins.print"):
                wq.mark_transient(health)
                self.assertEqual(("TRANSIENT" if (a, b) == ("FAIL", "PASS") else a, b), (health[first]["status"], health[second]["status"]))
                self.assertEqual((a, b) == ("FAIL", "FAIL"), bool(wq.visual_blocking_defects({"mod_health": health})))
    def test_rule_triage_is_report_only_and_optional(self):
        ctx = SimpleNamespace(mo2=Path("M"), profile_dir=Path("P"), ini=Path("I"))
        def boom(*_a): raise ValueError("bad log")
        for fn, want in ((lambda *a: {"missing_plugin": 2, "args": a}, {"missing_plugin": 2, "args": (Path("M"), Path("P"), Path("I/SKSE"))}), (boom, "RULE_TRIAGE_ERROR"), (None, None)):
            res, finished = {"status": "PASS", "game_closed": True}, []
            with mock.patch.object(lg, "evaluate_run", return_value={"status": "PASS", "blockers": []}), mock.patch.object(lg, "evaluate_e4", return_value={}), mock.patch.object(lg, "merge_e4"), mock.patch.object(lg, "summary_lines", return_value=[]), mock.patch.object(lg, "triage_rule_logs", fn, create=True):
                wq._apply_log_gates(ctx, res, 1.0, finished.append)
            got = res["log_gates"].get("rule_triage")
            self.assertEqual((want, []), (got["reason"] if fn is boom else got, finished))
    def test_exit_code_classes(self):
        for code, kw, want in ((0xC0000005, {}, "crash"), (0xC0000409, {}, "crash"), (0x80000003, {}, "crash"), (3, {}, "crash"), (0, {"crash": {"log": "x"}}, "crash"), (0, {}, "external_close"), (1, {}, "external_close"), (0xC000013A, {}, "external_close"),
                               (None, {"hung": True}, "hang"), (None, {}, "unknown"), (77, {}, "unknown")):
            with self.subTest(code=code, kw=kw): self.assertEqual(want, wq.classify_exit(code, **kw))
    @unittest.skipUnless(os.name == "nt", "Win32 process API")
    def test_exit_watch_reads_the_real_code_after_the_process_ended(self):
        for code, want in ((0, "external_close"), (0xC0000005, "crash")):
            proc = subprocess.Popen([sys.executable, "-B", "-c", f"import sys, ctypes; sys.stdin.read(); ctypes.windll.kernel32.ExitProcess({code})"], stdin=subprocess.PIPE, creationflags=subprocess.CREATE_NO_WINDOW)
            watch = wq.ExitWatch(proc.pid)
            try:
                self.assertEqual((None, "hang"), (watch.report(None, lambda: False), watch.report(None, lambda: True)["classification"]))
                proc.stdin.close(), proc.wait(20)
                self.assertEqual({"exit_code": code, "exited": True, "classification": want}, watch.report(None, lambda: self.fail("no window left")))
            finally: watch.close(), proc.poll() is None and proc.kill()
            self.assertIsNone(watch.handle)
    def test_post_exit_log_blocks_only_on_the_last_session(self):
        head, bad, ok = "SKSE64 runtime: initialize (version = 1.7.104)\n", "plugin C:\\Data\\SKSE\\Plugins\\{}.dll (00000001 X 00000001) {}\n", "loaded correctly (handle 1)"
        rows = [bad.format("Disabled", reason) for reason in C01SkseLogKeyword.REJECT if "couldn't" not in reason] + ["couldn't load plugin C:\\Data\\SKSE\\Plugins\\X.dll (error 126)\n"]
        for row, stale in itertools.product(rows, (False, True)):
            with self.subTest(row=row, stale=stale): self.assertIs(not stale, lg.gate_skse_cosave(head + row + head * stale + bad.format("Incompatible", ok))["reason"] == "SKSE_PLUGIN_REJECTED")
class W15EasyNpcColdStart(FakeEasyNpc, unittest.TestCase):
    def test_missing_easynpc_downloads_or_stays_not_done(self):
        (self.mo2 / "tools/EasyNPC-0.9.6/EasyNPC.exe").unlink()
        self.ctx.seven_zip = self.base / "7z.exe"
        with mock.patch.object(modops, "ensure_registry_tool", side_effect=[modops.ModopsError("offline"), put(self.base / "download/EasyNPC.exe")]) as fetch: miss, done = self.run_easynpc(""), self.run_easynpc("Build complete\n")
        self.assertEqual(("TOOL_MISSING", True, "CURRENT", 2, 1), (miss["status"], "automatic download failed: offline" in miss["note"], done["status"], fetch.call_count, self.starts))
        docs = {done_mod.OWNERSHIP_REPORT: {"problems": []}, done_mod.AUTOGEN_REPORT: {"easynpc": miss}}
        for enabled, want in ((True, "NOT_DONE"), (False, "DONE")):
            with mock.patch.object(done_mod, "_fresh_read", side_effect=lambda _r, _i, _c, name, **_k: (docs[name], None)), mock.patch.object(done_mod, "_catalogue", return_value={"easynpc_generation": {"enabled": enabled}}):
                self.assertEqual(want, done_mod._check_generators(SimpleNamespace(ctx=self.ctx))["status"])
class W15BodySlideColdInstall(FakeBodySlide, unittest.TestCase):
    def test_cold_install_builds_every_enabled_group_once(self):
        r = rng("W15B")
        for i in range(12):
            extra = [(f"X{i}_{n}", r.choice(("Armor A", "Armor B", "Robes", "HIMBO Set")), r.random() < .7, r.random() < .8) for n in range(r.randint(0, 5))]  # name, group, enabled, has slider sets
            for name, grp, _on, sets in extra:
                put(self.slides(name) / "SliderGroups/g.xml", f'<SliderGroups><Group name="{grp}"/></SliderGroups>')
                if sets: put(self.slides(name) / "SliderSets/s.osp", "<SliderSet/>")
            self.profile_files(modlist="".join(f"{'+' if on else '-'}{n}\n" for n, _g, on, _s in extra) + "".join(f"+{m}\n" for m in (self.TOOL, *self.GROUPS)))
            used, got = [(n, g) for n, g, on, sets in extra if on and sets], bp._cold_config(self.ctx, self.config)
            with self.subTest(seed=SEED, i=i, extra=extra):
                self.assertEqual((sorted({"CBBE", "CBBE Bodies"} | {g for _n, g in used} - {"HIMBO Set"}), sorted([*self.GROUPS, *(n for n, _g in used)])), (got["groups"], sorted(got["source_mods"])))
                self.assertEqual(["Only"], bp._cold_config(self.ctx, {**self.config, "cold_install_groups": ["Only"]})["groups"])
class V141Audit3PairedProofs(FakeMO2, unittest.TestCase):
    @unittest.skipUnless(os.name == "nt", "Win32 process API")
    def test_real_terminate_stops_only_the_owned_pid(self):
        target, sibling = procs = [subprocess.Popen([sys.executable, "-B", "-c", "import time; time.sleep(60)"], creationflags=subprocess.CREATE_NO_WINDOW) for _ in range(2)]
        try:
            self.assertEqual((True, 1, None), (st._win_terminate_pid(target.pid), target.wait(5), sibling.poll()))
            self.assertEqual([False, False], [st._win_terminate_pid(pid) for pid in (0, 99999999)])
            with mock.patch.object(st, "skyrim_pids", side_effect=lambda **_k: {sibling.pid} if sibling.poll() is None else set()), mock.patch.object(st, "terminate_tree", return_value=SimpleNamespace(returncode=1)):
                self.assertEqual(([], None), (st.stop_owned_skyrim({sibling.pid}), sibling.poll()))  # it ran before the automation: never ours
                self.assertEqual(([sibling.pid], 1), (st.stop_owned_skyrim(set()), sibling.wait(5)))
        finally:
            for p in procs: p.kill(), p.wait(5)
    def test_script_run_shares_one_modops_error(self):
        code = """import modops, sys; print("SHARED", modops.ModopsError is ModopsError)\ndel sys.modules["modops"]; import modops as copy; print("COPY", copy.ModopsError is ModopsError)\n"""
        res = subprocess.run([sys.executable, "-B", "-i", str(ROOT / "tools/modops.py"), "--help"], input=code, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)  # -i keeps the real __main__ after --help exits
        self.assertEqual(["SHARED True", "COPY False"], re.findall(r"(?:SHARED|COPY) \w+", res.stdout), res.stderr[-400:])
    def test_unknown_fileid_prefers_the_enabled_mod_of_the_same_modid(self):
        reg = {"mods": [{"folder": "B", "modid": 1, "fileid": 3, "enabled": False}, {"folder": "A", "modid": 1, "fileid": 2, "enabled": True}]}
        got = [(rq.match_installed_mod(reg, modid=m, fileid=f) or {}).get("folder") for m, f in ((1, 99), (1, 3), (11, 3))]
        self.assertEqual(["A", "B", None], got)
    def test_data_folders_and_elevated_script_path(self):
        self.assertEqual((False, True), ("skypatcher" in modops.DATA_FOLDERS, "dyndolod" in modops.DATA_FOLDERS))
        self.assertEqual((ROOT / "tools" / "bootstrap-elevated.ps1", True), (el.PS1, el.PS1.is_file()))
    def test_official_masters_are_cleaned_when_conflicts_are_skipped(self):
        for extra, want in (({}, "clean"), ({"dirty_plugins": ["X.esp"]}, "conflicts")):
            go = _idem.GoIdempotenceTests("go")
            go.setUp(), self.addCleanup(go.doCleanups), self.addCleanup(go.tearDown)
            modops.write_json(go.ctx.catalogue, {**modops.load_json(go.ctx.catalogue), **extra})
            with self.subTest(want=want), mock.patch.object(modops, "clean_official_masters", side_effect=RuntimeError("clean")), mock.patch.object(modops, "run_conflicts", side_effect=RuntimeError("conflicts")), self.assertRaisesRegex(RuntimeError, f"^{want}$"): go.go()
    def test_e3_close_retries_only_while_skyrim_survives(self):
        self.profile_files(modlist="", plugins="")
        for blockers, tries in (([["skyrimse.exe"], []], 2), ([["modorganizer.exe"]], 1), ([[]], 1)):
            self.ctx._go_report, self.ctx._go_launch_budget, self.ctx.force_e3 = {"mode": "VERIFY"}, modops.GameLaunchBudget(), True
            with self.subTest(blockers=blockers), mock.patch.object(modops, "_esl_lookup", return_value=(lambda _n: False, {"alternateperspective.esp": (self.base / "ap.esp", "AP")})), mock.patch("modops_newgame.resolve_ap_refs", return_value={}), \
                    mock.patch.object(modops, "_wait_mo2_teardown", side_effect=blockers) as wait, mock.patch.object(st, "stop_owned_skyrim") as stop, contextlib.redirect_stdout(io.StringIO()):
                modops.go_ap_cycle(self.ctx, cycle=lambda _s, *, close, **_k: close(5) or {"status": "PASS"}, spec={"enabled": True})
                self.assertEqual((tries, tries), (stop.call_count, wait.call_count))
def pin_shape_ok(pins):  # config lint: the installer itself never checks shapes; a bare string pin would match letter by letter
    return isinstance(pins, dict) and all(isinstance(k, str) and re.fullmatch(r"[1-9]\d*:[1-9]\d*", k) and isinstance(v, list) and v
                                          and all(isinstance(p, str) and p.strip() and all(s.strip() for s in p.split(" / ")) for p in v) for k, v in pins.items())
def pinned_install(steps, pins):  # steps: [(step, group, options)]; -> (answers or the exception name, installed files)
    with tempfile.TemporaryDirectory() as d:
        (tgt := Path(d) / "out").mkdir()
        q, body = lambda s: html.escape(s, quote=True), ""
        for i, (step, grp, opts) in enumerate(steps):
            for j, _ in enumerate(opts): put(Path(d) / f"x/s{i}o{j}/{i}-{j}.txt")
            plugs = "".join(f'<plugin name="{q(o)}"><files><folder source="s{i}o{j}"/></files><typeDescriptor><type name="Optional"/></typeDescriptor></plugin>' for j, o in enumerate(opts))
            body += f'<installStep name="{q(step)}"><optionalFileGroups><group name="{q(grp)}" type="SelectExactlyOne"><plugins>{plugs}</plugins></group></optionalFileGroups></installStep>'
        put(Path(d) / "x/fomod/ModuleConfig.xml", f'<config><installSteps order="Explicit">{body}</installSteps></config>')
        try: got = modops.assemble_fomod(Path(d) / "x", tgt, {"fomod_choices": pins}, {"name": "Pinned", "modid": 1, "fileid": 2})
        except modops.FomodEscalation as exc: got = type(exc).__name__
        return got, sorted(p.name for p in tgt.rglob("*") if p.is_file())
class W18HistoricalBugProperties(FakeMO2, unittest.TestCase):
    def test_prop_204a020e_skse_loader_box_names_every_rejected_dll(self):
        r = rng("204a020e")
        put(log := self.ini / "SKSE/skse64.log")
        for i in range(80):
            rows = [(f"{word(r)}{r.choice(('', ' ', '_'))}{n}.{r.choice(('dll', 'DLL'))}", r.choice(("must be recompiled", "reported as incompatible", "disabled", None))) for n in range(r.randint(0, 6))]
            put(log, r.choice(("\n", "\r\n")).join(["SKSE64 runtime", *(f"plugin {n} (00000001 {word(r)} 00000001) {why + ' during load' if why else 'loaded correctly (handle 1)'}" for n, why in rows), ""]))
            with self.subTest(seed=SEED, i=i, rows=rows):
                self.assertEqual(sorted(n for n, why in rows if why), st._dialog_dlls(self.ctx, r.choice(("SKSE Plugin Loader (2.3.1)", "skse plugin loader"))))
                self.assertEqual(["Other.dll"], st._dialog_dlls(self.ctx, "Other.dll"))  # a box titled after its DLL never reads the log
    def test_prop_799d155e_curation_looks_past_a_full_esp_overflow(self):
        r = rng("799d155e")
        self.catalog([self.entry("Base", modid=10, fileid=100)])
        put(slots := self.base / "slots.json", json.dumps({"schema": "modops.renewal-slots.v1", "slots": [], "exclude_patterns": [], "tier_expansion_categories": []}))
        for i in range(8):
            target, ready, esps, asked = r.randint(1, 4), r.randint(0, 6), r.randint(125, 170), []  # the old cut kept only the first target + 120 rows
            row = lambda mid, ext, seen, rank: {"name": f"Nx {mid}", "summary": "SE", "version": "1", "category": "Core", "nexus_category": "Alpha", "rank": rank,
                                                **({"fileid": mid * 10, "file_name": f"f{mid}.7z", "has_contents": True, "plugins": [f"P{mid}.{ext}"], "dlls": False} if seen else {})}
            mods = {str(m): row(m, "esp", True, m) for m in range(5000, 5000 + esps)} | {str(m): row(m, "esl", m < 7000 + ready, m) for m in range(7000, 7008)}
            put(cache := self.base / f"cache{i}.json", json.dumps({"schema": src.CURATE_CACHE, "texture_tier": "4K", "mods": mods, "offsets": {}, "exhausted": []}))
            rep = src.curate_tier_batch(self.ctx, 2000, target_count=target, max_calls=40, global_first=False, slots_path=slots, cache_path=cache, texture_tier="4K", query_fn=lambda *_a, **_k: {},
                                        files_fn=lambda mid, **_k: asked.append(mid) or [{"fileId": mid * 10, "name": f"f{mid}.7z", "category": "MAIN", "version": "1", "date": 1700000000}], contents_fn=lambda mid, _f, **_k: [f"P{mid}.esl"])
            with self.subTest(seed=SEED, i=i, target=target, ready=ready, esps=esps):  # a full cache costs no call
                self.assertEqual(([7000 + n for n in range(target)], ready >= target, ready >= target), ([e["modid"] for e in rep["entries"]], not asked, rep["api_calls"] == 0))
    def test_prop_fbac9a7a_capacity_scans_records_of_flag_candidates_only(self):
        r, real = rng("fbac9a7a"), st.scan_formids
        for i in range(25):
            names, want, issues, odd = [], set(), set(), set()
            for p in [*(self.mo2 / "mods").rglob("*.es?"), *(self.game / "Data").glob("*.es?")]: p.unlink()
            for n in range(r.randint(1, 6)):
                name, mod, kind = f"P{n}{r.choice(('.esp', '.esm', '.esl'))}", r.random() < 0.6, r.choice(("ok", "odd", "bad"))
                data = b"JUNK" * 9 if kind == "bad" else plugin_bytes([record("NPC_", 0x05000800 if kind == "odd" else 0x800, [])])  # odd: no master 5, as a full scan of Skyrim.esm met
                put((self.mo2 / "mods/M" if mod else self.game / "Data") / name, data), names.append(name)
                if (cand := mod and name.endswith(".esp")): want.add(name)
                if kind == "bad": issues.add(name)
                elif kind == "odd" and cand: odd.add(name)
            self.profile_files(modlist="+M\n", plugins="".join(f"*{n}\n" for n in names))
            with self.subTest(seed=SEED, i=i, names=names), mock.patch.object(st, "scan_formids", side_effect=real) as scan:
                res = st.capacity(self.ctx)
                self.assertEqual((want, issues, len(names) - len(issues)), ({c.args[0].name for c in scan.call_args_list}, {x["plugin"] for x in res["issues"]}, sum(res["counts"].values())))
                self.assertEqual((odd, set()), ({c["plugin"] for c in res["candidates"] if c["reason"] == "FORMID_SCAN_FAILED"}, odd & set(res["merge_candidates"])))
    @unittest.skipUnless(Path(r"C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe").is_file(), "Framework64 C# 5 compiler unavailable")
    def test_prop_b8c68350_launcher_preview_is_never_clamped_to_the_desktop(self):
        r, app, png, log = rng("b8c68350"), self.base / "DragonBreak.exe", self.base / "p.png", self.base / "p.log"
        call = lambda *a: subprocess.run([str(x) for x in a], cwd=ROOT, capture_output=True, text=True, errors="replace", timeout=120)
        built = call("powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", ROOT / "tools/launcher/build.ps1", "-OutputFile", app, "-NoManifest")
        self.assertEqual(0, built.returncode, built.stdout + built.stderr)
        for i, dpi in enumerate((96, 144, r.choice((0, 95, 120, 192)))):
            put(log, "".join(f"[{r.choice(('plan', 'install', 'soak'))}] {word(r, 200)}\n" for _ in range(r.randint(0, 60)))), png.unlink(missing_ok=True)
            res = call(app, "--render", png, "--render-dpi", dpi, "--render-log", log)
            with self.subTest(seed=SEED, i=i, dpi=dpi):
                if dpi in (96, 144): self.assertEqual((0, (1100 * dpi // 96, 710 * dpi // 96)), (res.returncode, struct.unpack(">II", png.read_bytes()[16:24])), res.stderr)
                else: self.assertEqual((2, False), (res.returncode, png.exists()))
        code = re.search(r"class PreviewCapture.*", (ROOT / "tools/launcher/Runtime.cs").read_text(encoding="utf-8"), re.S)[0]  # a large desktop hides the clamp, so pin its cause too
        self.assertTrue(0 < code.find("form.TopLevel = false") < code.find("SetWindowPos(form.Handle"))
    def test_prop_a857a1c4_flames_cast_waits_for_a_late_sheathe(self):
        import test_action_qa as _aq
        r = rng("a857a1c4")
        for i in range(12):
            delay = r.uniform(0.02, 0.39)
            class LateSheathe(_aq.PollingBridge):
                at, dropped = None, False
                def request(self, command, **kw):
                    if command == "flames": self.at = self.clock.monotonic()
                    elif not self.dropped and self.at is not None and self.clock.monotonic() - self.at >= delay: self.dropped, self.state["weapon_drawn"] = True, False
                    return super().request(command, **kw)
            res, _, bridge = _aq.ActionQAOffline("run_actions").run_actions(bridge_factory=LateSheathe)
            with self.subTest(seed=SEED, i=i, delay=delay): self.assertEqual(("PASS", True, True), (res["status"], bridge.dropped, next(g for g in res["groups"] if g["name"] == "flames")["during"]["weapon_drawn"]))
    def test_prop_098a2876_tool_exit_needs_two_empty_polls_in_a_row(self):
        r = rng("098a2876")
        for i in range(200):
            seq = [x for _ in range(r.randint(0, 5)) for x in ([[]] * r.randint(0, 1) + [r.choice(([7], [7, 8], ValueError("unreadable"), subprocess.TimeoutExpired("tasklist", 1)))] * r.randint(1, 3))]
            clock, timeout, probe = [0.0], r.randint(0, 20), mock.Mock(side_effect=itertools.chain(seq, itertools.repeat([])))
            got = modops._wait_tool_exit("Pandora.exe", timeout=timeout, pids_fn=probe, sleep=lambda s: clock.__setitem__(0, clock[0] + s), monotonic=lambda: clock[0])
            with self.subTest(seed=SEED, i=i, seq=seq, timeout=timeout): self.assertEqual((timeout > len(seq), min(len(seq) + 1, timeout)), (got, clock[0]))
    def test_prop_4dd7cda7_mcm_splash_yields_to_the_next_page_only_on_screen_doubt(self):
        import test_t20_qa as _t20
        ui, r = _t20.ui, rng("4dd7cda7")
        for i in range(60):
            status, reason = r.choice((("UNVERIFIED", "VISION_LOW_CONFIDENCE"), ("UNVERIFIED", "VISION_NO_VERIFIED_BACKEND"), ("FAIL", "VISION_WRONG_CHOICE")))
            choice, lang, pane, deferred = r.choice(("other", "loading", "error")), r.random() < 0.7, r.choice(("blank", "list", "option", "still")), r.choice((None, []))
            page = [0.5 if pane == "blank" else 40.0] * 144
            (probe := list(page))[r.randint(1, 6) * 16 + (r.choice((2, 3)) if pane == "list" else r.randint(5, 12))] += 0 if pane == "still" else r.uniform(2, 50)
            (sender := _t20.FakeSender()).native = native = _t20.FakeNative()
            def judge(path, _prompt, _choices, want, **_k):
                if want == "mcm_selected": native.mcm_mode = True
                if "mcm_page" in path and "retry" not in path:
                    if want == "screen_ok": return {"status": status, "reason": reason, "backend": "fake", "answer": {"choice": choice, "confidence": .7}}
                    if want == "all_zh" and not lang: return {"status": "FAIL", "reason": "VISION_WRONG_CHOICE", "backend": "fake", "answer": {"choice": "some_english", "confidence": .9}}
                return {"status": "PASS", "backend": "fake", "answer": {"choice": want, "confidence": .97}}
            res = ui.run_ui_checks(sender, native, lambda l: {"path": f"fake/{l}.png", "image": {"grid": probe if l == "ui-mcm-page-probe" else page}}, judge=judge, health_check=lambda: False, sleep=lambda _s: None, phase="mcm", deferred_checks=deferred)
            for row, frame, extra, name, ro in deferred or (): ui.apply_ui_verdict(row, ui._recheck_verdict(frame, extra, lambda f: ui.ui_verdict(f, name, judge=judge), distinct_extra=True, next_page=row.get("next_page_screenshot"), report_only=ro))
            row, opened = next(c for c in res["checks"] if c["name"] == "mcm_page"), pane in ("blank", "list")
            doubt = reason == "VISION_LOW_CONFIDENCE" and choice != "error" or status == "FAIL" and choice != "error"
            with self.subTest(seed=SEED, i=i, reason=reason, choice=choice, lang=lang, pane=pane, deferred=deferred is not None):
                self.assertEqual(("PASS" if opened and doubt and lang else status if lang else "FAIL", opened, 2 + opened), (row["status"], "next_page_screenshot" in row, sender.keys.count("Enter")))
    def test_prop_e170ae02_dodge_retries_twice_and_rhaegal_pin_installs(self):
        import test_t8a_combat_qa as _t8
        r = rng("e170ae02")
        for i, refusals in enumerate([0, 1, 2, 3, *(r.randint(0, 6) for _ in range(6))]):
            class Refusing(_t8.World):
                left = refusals
                def request(self, command, **kw):
                    if command == "combat_dodge" and self.left: self.left, _ = self.left - 1, self.fail.add("dodge_refused_once")
                    return super().request(command, **kw)
            with mock.patch.object(_t8, "World", Refusing): res, world, _ = _t8.run()
            row = _t8.rows(res)["tk_dodge"]
            with self.subTest(seed=SEED, i=i, refusals=refusals):
                self.assertEqual((refusals < 3, refusals >= 3, min(refusals + 1, 3)), (row["status"] == "PASS", row["reason"] == "TK_DODGE_EVENT_REFUSED", world.calls.count("combat_dodge")))
        pins = json.loads((ROOT / "config/modops-rules.json").read_text(encoding="utf-8"))["fomod_choices"]["80285:338780"]
        steps = [("Choose Your Installation", "Install Base Textures?", opts := r.sample(["Yes", "No", "Later"], 3))]
        self.assertEqual([(["Install Base Textures? / Yes"], [f"0-{opts.index('Yes')}.txt"]), ("FomodEscalation", [])], [pinned_install(steps, p) for p in ({"1:2": pins}, {})])  # unpinned, the install stops
    def test_prop_inv46_a_kill_inside_archive_receipt_never_blocks_the_next_compact(self):
        import test_smoke_compact as _sc
        r, real = rng("inv46"), os.replace
        for i, kill_at in enumerate([0, 1, 2, *(r.randint(0, 2) for _ in range(5))]):
            t, moved = _sc.CompactSmoke("_run_one"), []
            t.setUp(), self.addCleanup(t.doCleanups)
            t.path.write_bytes(original := _sc.fixture(compressed=r.random() < 0.5))
            def killed(a, b):
                if Path(b).parent.name.startswith("restored-"):
                    if len(moved) == kill_at: raise KeyboardInterrupt
                    moved.append(Path(b).suffix)
                return real(a, b)
            self.assertEqual("COMPACTED", t._run_one()["status"])
            with mock.patch.object(vfs.os, "replace", killed), contextlib.suppress(KeyboardInterrupt): _sc.compact.restore_compacted(t.path)
            with self.subTest(seed=SEED, i=i, kill_at=kill_at):
                self.assertEqual(([".json", ".orig"][:kill_at], original, "COMPACTED", "RESTORED", original), (moved, t.path.read_bytes(), t._run_one()["status"], _sc.compact.restore_compacted(t.path)["status"], t.path.read_bytes()))
    def test_prop_fomod_pin_shapes_are_linted_and_only_real_pins_install(self):
        r, shipped = rng("pins"), json.loads((ROOT / "config/modops-rules.json").read_text(encoding="utf-8"))["fomod_choices"]
        self.assertTrue(pin_shape_ok(shipped))
        for i in range(40):
            key, good = r.choice(sorted(shipped)), r.choice(r.choice(list(shipped.values())))
            bad = r.choice(({key: good}, {key: None}, {key: []}, {key: {good: 1}}, {key: [good, r.choice((None, 7, "", "  ", [good]))]}, {key: [f"A /  / {word(r)}"]}, {key.replace(":", r.choice(("", "-", "::"))): [good]}, {f"0{key}": [good]}))
            steps = [(f"Step{n}", f"Group{n}", [f"{word(r)}-{n}{j}" for j in range(r.randint(2, 4))]) for n in range(r.randint(1, 3))]
            picks, k = [r.randrange(len(o)) for _s, _g, o in steps], r.randrange(len(steps))
            pins, want = [f"{s} / {g} / {o[p]}" for (s, g, o), p in zip(steps, picks)], [f"{g} / {o[p]}" for (_s, g, o), p in zip(steps, picks)]
            with self.subTest(seed=SEED, i=i, bad=bad, pins=pins):
                self.assertFalse(pin_shape_ok({**shipped, **bad}))
                self.assertEqual((True, want, [f"{n}-{p}.txt" for n, p in enumerate(picks)]), (pin_shape_ok({"1:2": pins}), *pinned_install(steps, {"1:2": pins})))
                self.assertTrue(all(audit._pin_matches(p, want) for p in pins))
                pins[k] = r.choice((f"Step{k} /  / {steps[k][2][picks[k]]}", f"Step{k} / Group{k} / absent", ""))
                self.assertEqual((False, ("FomodEscalation", [])), (audit._pin_matches(pins[k], want), pinned_install(steps, {"1:2": pins})))
if __name__ == "__main__":
    unittest.main()

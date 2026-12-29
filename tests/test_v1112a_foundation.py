"""v1112a foundation tests: v1107..v1109 regressions, modops_win32, LZ4, StatMemo, iter_tes4_headers."""
import ctypes, os, socket, struct, tempfile, threading, time, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from fixture import FakeMO2, ae, af, at, modops, pn, po, put
from _helpers import plugin_bytes, weaps
import modops_model_translate as mt
import modops_shared as sh
import modops_translate as tr
import modops_win32 as w32
import modops_worldqa as wq
import modops_worldqa_startup as wqs


def _lz4_raw_frame(blocks, *, content_size=None, indep=True):
    flg = 0x40 | (0x20 if indep else 0) | (0x08 if content_size is not None else 0)
    hdr = bytearray([flg, 0x40])
    if content_size is not None:
        hdr += struct.pack("<Q", content_size)
    out = bytearray(b"\x04\x22\x4d\x18") + hdr + b"\x00"
    for data, compressed in blocks:
        sz = len(data) | (0 if compressed else 0x80000000)
        out += struct.pack("<I", sz) + data
    return bytes(out + b"\x00\x00\x00\x00")


class V1107ToV1109RegressionTests(FakeMO2, unittest.TestCase):
    def test_v1107_startup_msgbox_recovery_and_persistent_block(self):
        base = {"ok": True, "ready": True, "protected": True, "menu_blocked": True, "messagebox_open": True, "open_menus": ["MessageBoxMenu"]}
        at(wqs._is_msgbox_block(base))
        af(wqs._is_msgbox_block({**base, "inventory_menu_open": True}))
        af(wqs._is_msgbox_block({**base, "open_menus": ["InventoryMenu"]}))
        t, cleared, calls = [0.0], [False], []
        def probe():
            return {"ok": True, "ready": True, "protected": True, "menu_blocked": False, "open_menus": []} if cleared[0] else dict(base)
        def rec(n):
            calls.append(n)
            cleared[0] = True
        res = wqs.await_action_startup_quiet(
            read_log_stamp=lambda: (1, 100), probe_state=probe,
            valid_state=lambda r: bool(r and r.get("menu_blocked") is False),
            guard=lambda: None, health_check=lambda: False,
            clock=lambda: t[0], sleep=lambda dt: t.__setitem__(0, t[0] + dt),
            min_settle_s=2.0, quiet_s=2.0, max_wait_s=20.0, fast_samples=2, sample_interval_s=0.5,
            recover_menu=rec, menu_recovery_cooldown_s=5.0, max_menu_recoveries=2,
        )
        ae(("PASS", [1], 1), (res["status"], calls, len(res.get("menu_recoveries", []))))
        t2, calls2 = [0.0], []
        res2 = wqs.await_action_startup_quiet(
            read_log_stamp=lambda: (1, 100), probe_state=lambda: dict(base),
            valid_state=lambda r: bool(r and r.get("menu_blocked") is False),
            guard=lambda: None, health_check=lambda: False,
            clock=lambda: t2[0], sleep=lambda dt: t2.__setitem__(0, t2[0] + dt),
            min_settle_s=1.0, quiet_s=1.0, max_wait_s=25.0, fast_samples=2, sample_interval_s=0.5,
            recover_menu=lambda n: calls2.append((n, round(t2[0], 1))),
            menu_recovery_cooldown_s=5.0, max_menu_recoveries=2,
        )
        ae(("UNVERIFIED", "MENU_QUIET_NOT_VERIFIED", 2), (res2["status"], res2["reason"], len(calls2)))
        at(calls2[1][1] - calls2[0][1] >= 5.0)
        t3, fg_once, fixed = [0.0], [True], [False]
        def rec_fg(_n):
            if fg_once[0]:
                fg_once[0] = False
                raise wq.ForegroundLost("lost", owner_input_at_loss=False)
            fixed[0] = True
        res3 = wqs.await_action_startup_quiet(
            read_log_stamp=lambda: (1, 100),
            probe_state=lambda: {"ok": True, "ready": True, "protected": True, "menu_blocked": not fixed[0], "messagebox_open": not fixed[0],
                                 "open_menus": [] if fixed[0] else ["MessageBoxMenu"]},
            valid_state=lambda r: bool(r and r.get("menu_blocked") is False),
            guard=lambda: None, health_check=lambda: False,
            clock=lambda: t3[0], sleep=lambda dt: t3.__setitem__(0, t3[0] + dt),
            min_settle_s=2.0, quiet_s=2.0, max_wait_s=25.0, fast_samples=2, sample_interval_s=0.5,
            passive_focus_return_s=2.0, recover_menu=rec_fg, menu_recovery_cooldown_s=1.0, max_menu_recoveries=3,
        )
        ae(("PASS", 1), (res3["status"], len(res3["focus_pauses"])))

    def test_v1107_translate_profile_partial_batch_reject_vs_fail_closed(self):
        scan = SimpleNamespace(
            gaps=[
                {"text": "Iron Blade", "class": "EN", "mod": "M", "parsed": 0, "record": "WEAP", "subrecord": "FULL", "origin": "M.esp", "object_id": 1},
                {"text": "Steel Axe", "class": "EN", "mod": "M", "parsed": 0, "record": "WEAP", "subrecord": "FULL", "origin": "M.esp", "object_id": 2},
            ],
            parsed=[{"record": {"localized": False}}], winners={}, harvested={},
        )
        def fake_tb(_batch, **_kw):
            return {"Iron Blade": "鐵刃", "Steel Axe": "鋼斧"}, {}, 1, None
        def partial_merge(_rows, acc, dst):
            dst["Iron Blade"] = acc["Iron Blade"]
            return {"problems": [{"en": "Steel Axe", "reason": "BAD_TERM"}], "added": 1}
        def global_fail(_rows, _acc, _dst):
            return {"problems": ["GLOBAL_FAILURE"], "added": 0}
        sel = {"available": [{"backend": "claude-cli", "model": "opus", "rank": 0}], "jobs": {"translate": [{"backend": "claude-cli", "model": "opus"}]}}
        with pn(mt, "_translate_batch", fake_tb), pn(mt, "_choices", lambda _s: [("claude-cli", "opus")]), \
             pn(mt, "_propose_recurring", lambda *_a: 0), pn(mt, "_queue_plan", lambda _c, _p, **_k: {
                 "learned": {}, "stale": set(), "completed": {}, "rules_id": "r1", "deferred": [], "skipped_large": [],
                 "batches": [[{"en": "Iron Blade", "class": "EN", "mod": "M", "where": "WEAP.FULL M.esp"},
                              {"en": "Steel Axe", "class": "EN", "mod": "M", "where": "WEAP.FULL M.esp"}]],
                 "todo": [{"en": "Iron Blade"}, {"en": "Steel Axe"}], "fixed": {}, "rejection_runs": {}, "ambiguous": set(),
                 "enforced_terms": {}, "enforced_forms": {}, "enforced_index": {}, "books": {}, "scan": scan,
                 "taiwan": {}, "s2t": set(), "lowercase_words": set(), "ambiguous_keys": set(),
                 "dictionary": {}, "hand": {}, "official_entries": {}, "overrides": {}, "target": self.base / "st_dict.json",
                 "state_path": self.base / "st_state.json", "state": {"completed": {}, "rejection_runs": {}},
             }), pn(mt, "_persist_plan", lambda *_a, **_k: None):
            with pn(tr, "merge_batch", partial_merge):
                r1 = mt.translate_profile(self.ctx, scan=scan, listing=sel, runner=lambda *_a, **_k: {"ok": True},
                                          state_dir=self.base / "st1", report=lambda *_: None)
            ae((1, 1), (r1["accepted_strings"], r1["rejected"]))
            with pn(tr, "merge_batch", global_fail):
                r2 = mt.translate_profile(self.ctx, scan=scan, listing=sel, runner=lambda *_a, **_k: {"ok": True},
                                          state_dir=self.base / "st2", report=lambda *_: None)
            ae((0, 2), (r2["accepted_strings"], r2["rejected"]))

    def test_v1108_raw_ambig_en_exact_dict_hit_and_non_en_reject(self):
        esp = self.mp("AmbigMod/Ambig.esp")
        put(esp, plugin_bytes([weaps((0x800, "W1", "Iron Blade"), (0x801, "W2", "奇怪乱码"))]))
        put(self.pf("modlist.txt"), "+AmbigMod\n")
        put(self.pf("plugins.txt"), "*Ambig.esp\n")
        sc = tr.scan_profile(self.ctx)
        for g in sc.gaps:
            g["corrupted_source"] = g["raw_ambig"] = True
        out = self.base / "fill.esp"
        with pn(tr, "_usable_fill_dictionary", lambda _s, _d: ({"Iron Blade": "鐵刃", "奇怪乱码": "誤用"}, {})):
            rep = tr.build_cht_fill(self.ctx, {"Iron Blade": "鐵刃", "奇怪乱码": "誤用"}, out, scan=sc)
        ae(1, len(rep["skipped"]["refill"]))
        ae("奇怪乱码", rep["skipped"]["refill"][0]["text"])
        ae(1, rep["strings"])

    def test_v1108_new_game_stage_dismisses_up_to_three_msgboxes(self):
        sent, t = [], [0.0]
        states = [
            {"ok": True, "ready": True, "protected": True, "menu_blocked": True, "messagebox_open": True, "open_menus": ["MessageBoxMenu"]},
            {"ok": True, "ready": True, "protected": True, "menu_blocked": True, "messagebox_open": True, "open_menus": ["MessageBoxMenu"]},
            {"ok": True, "ready": True, "protected": True, "menu_blocked": True, "messagebox_open": True, "open_menus": ["MessageBoxMenu"]},
            {"ok": True, "ready": True, "protected": True, "menu_blocked": False, "messagebox_open": False, "open_menus": []},
        ]
        idx = [0]
        class _Native:
            def request(self, _cmd, timeout=1.5):
                cur = states[min(idx[0], len(states) - 1)]
                idx[0] += 1
                return cur
        class _Sender:
            def send(self, _pid, key): sent.append(key)
        saves = self.base / "saves"
        saves.mkdir()
        import modops_newgame as ng
        with pn(ng, "drive_ap", lambda *_a, **_k: (_ for _ in ()).throw(RuntimeError("STOP_AFTER_DISMISS"))):
            ev = wq.run_new_game_stage(
                {"steps": [{"wait": 0}], "ap_start_wait": 0}, pid=1234, saves_dir=saves, active=[], refs={},
                sender=_Sender(), native=_Native(), sleep=lambda s: t.__setitem__(0, t[0] + max(float(s), 0.1)), now=lambda: t[0],
            )
        ae(["enter", "enter"], sent)
        ae("NEW_GAME_STAGE_ERROR", ev["reason"])

    def test_v1109_prune_pgpatcher_purple_and_unusable_raw(self):
        out = self.mp("PGPatcher_Output")
        put(out / "meshes/ok.nif", b"nif1")
        put(out / "meshes/bad.nif", b"nif2")
        put(out / "PGPatcher.esp", b"TES4")
        outside = self.base / "escape.nif"
        put(outside, b"out")
        rep = {"scanned_meshes": 20, "rows": [
            {"severity": "PURPLE", "mod": out.name, "mesh": "meshes/ok.nif"},
            {"severity": "PURPLE", "mod": out.name, "mesh": "meshes/bad.nif"},
            {"severity": "PURPLE", "mod": out.name, "mesh": "../escape.nif"},
        ]}
        vfs = modops.modops_vfs_engine
        with pn(vfs, "texture_qa", lambda *_a, **_k: rep), pn(vfs, "purple_gate", lambda _r: {"status": "FAIL"}), \
             pn(vfs, "named_models", lambda _p: {vfs._model_key("meshes/ok.nif")}):
            self.ctx.dry = True
            ae(0, modops._prune_pgpatcher_purple(self.ctx, out, []))
            self.ctx.dry = False
            ae(1, modops._prune_pgpatcher_purple(self.ctx, out, []))
        at((out / "meshes/ok.nif").is_file())
        af((out / "meshes/bad.nif").is_file())
        at(outside.is_file())
        big = {"scanned_meshes": 200, "rows": [{"severity": "PURPLE", "mod": out.name, "mesh": f"meshes/m{i}.nif"} for i in range(105)]}
        for i in range(105): put(out / f"meshes/m{i}.nif", b"x")
        with pn(vfs, "texture_qa", lambda *_a, **_k: big), pn(vfs, "purple_gate", lambda _r: {"status": "FAIL"}), \
             pn(vfs, "named_models", lambda _p: set()):
            ae(0, modops._prune_pgpatcher_purple(self.ctx, out, []))
        with pn(tr, "_raw_untrusted", lambda _r, _t: True), pn(tr, "_raw_q_only", lambda _r, _t: False):
            with pn(tr, "_ambig_cp950", lambda _r: False):
                af(tr._unusable_raw(b"Dragon Sword", "Dragon Sword", {"Dragon Sword": "龍劍"}))
                at(tr._unusable_raw(b"Dragon Sword", "Dragon Sword", {}))
            with pn(tr, "_ambig_cp950", lambda _r: True):
                at(tr._unusable_raw(b"\xa4\xa4", "Dragon Sword", {"Dragon Sword": "龍劍"}))
        at(tr._unusable_raw(b"\xe9\xbe\x8d\xe4\xb8", "龍\ufffd", {"龍\ufffd": "龍"}))


class Win32UnitTests(unittest.TestCase):
    def test_non_windows_fallbacks(self):
        with pn(w32, "os", SimpleNamespace(name="posix")):
            ae(None, w32.mft_change_time_ns(Path("a.txt")))
            ae(Path.home() / "Documents", w32.known_folder_documents())
            ae({}, w32.tcp_listening_pids())
            ae(None, w32.process_cmdline_and_times(123))
            ae(None, w32.process_memory_mib(123))
            ae(None, w32.global_memory_mib())
            ae(None, w32.pdh_gpu_vram_used_mib())
            ae({}, w32.pdh_pid_vram_mib([123]))
            ae(None, w32.dxgi_adapter_info())

    def test_mft_change_time_ns_and_close_handle(self):
        closed = []
        def make_k32(val):
            def cf_w(*_a): return 77
            def gfi(_h, _cls, ptr, _sz):
                ctypes.cast(ptr, ctypes.POINTER(w32.FILE_BASIC_INFO)).contents.ChangeTime = val
                return 1
            def ch(h): closed.append(h); return 1
            return SimpleNamespace(CreateFileW=cf_w, GetFileInformationByHandleEx=gfi, CloseHandle=ch)
        with pn(w32.os, "name", "nt"), pn(w32, "dll", lambda _n: make_k32(123456)):
            ae(12345600, w32.mft_change_time_ns("x.esp"))
            ae([77], closed)
        closed.clear()
        with pn(w32.os, "name", "nt"), pn(w32, "dll", lambda _n: make_k32(0)):
            ae(None, w32.mft_change_time_ns("x.esp"))
            ae([77], closed)

    def test_known_folder_documents_frees_cotaskmem(self):
        freed, buf = [], ctypes.create_unicode_buffer(r"D:\Docs")
        addr = ctypes.addressof(buf)
        def sh_get(_g, _f, _t, pp):
            ctypes.cast(pp, ctypes.POINTER(ctypes.c_void_p)).contents.value = addr
            return 0
        def co_free(ptr): freed.append(ptr.value if hasattr(ptr, "value") else ptr)
        libs = {"shell32": SimpleNamespace(SHGetKnownFolderPath=sh_get), "ole32": SimpleNamespace(CoTaskMemFree=co_free)}
        with pn(w32.os, "name", "nt"), pn(w32, "dll", lambda n: libs[n]):
            ae(Path(r"D:\Docs"), w32.known_folder_documents())
            ae([addr], freed)

    def test_tcp_listening_pids_dual_stack_retry_and_loopback(self):
        p4_lo, p4_ext = socket.htons(11434), socket.htons(8080)
        p6_lo, p6_ext = socket.htons(1234), socket.htons(9000)
        v4 = (struct.pack("<I", 2) + struct.pack("<6I", 2, int.from_bytes(bytes([127, 0, 0, 1]), "little"), p4_lo, 0, 0, 101)
              + struct.pack("<6I", 2, int.from_bytes(bytes([192, 168, 1, 2]), "little"), p4_ext, 0, 0, 102))
        v6 = (struct.pack("<I", 2) + struct.pack("<16sII16sIIII", b"\x00" * 15 + b"\x01", 0, p6_lo, b"\x00" * 16, 0, 0, 2, 201)
              + struct.pack("<16sII16sIIII", b"\x20\x01" + b"\x00" * 14, 0, p6_ext, b"\x00" * 16, 0, 0, 2, 202))
        calls = {}
        def get_tbl(buf, psz, _ord, fam, _cls, _res):
            blob = v4 if fam == int(socket.AF_INET) else v6
            szp = ctypes.cast(psz, ctypes.POINTER(w32._DW)).contents
            calls[fam] = calls.get(fam, 0) + 1
            if buf is None or calls[fam] == 2:
                szp.value = len(blob)
                return 122
            ctypes.memmove(buf, blob, len(blob))
            return 0
        ip_dll = SimpleNamespace(GetExtendedTcpTable=get_tbl)
        with pn(w32.os, "name", "nt"), pn(w32, "dll", lambda _n: ip_dll):
            ae({11434: {101}, 8080: {102}, 1234: {201}, 9000: {202}}, w32.tcp_listening_pids())
            calls.clear()
            ae({11434: {101}, 1234: {201}}, w32.tcp_listening_pids(loopback_only=True))

    def test_process_cmdline_memory_global_and_pdh(self):
        closed, freed, pdh_log = [], [], []
        cmd_buf = ctypes.create_unicode_buffer(r'"C:\AI\llama-server.exe" --port 8080')
        nt_calls, keep_arr = [0], []
        def op(*_a): return 88
        def ch(h): closed.append(h); return 1
        def gpt(_h, ct, *_rest):
            ft = ctypes.cast(ct, ctypes.POINTER(w32.w.FILETIME)).contents
            ft.dwHighDateTime, ft.dwLowDateTime = 2, 5
            return 1
        def gmi(_h, ptr, _cb):
            p = ctypes.cast(ptr, ctypes.POINTER(w32.PROCESS_MEMORY_COUNTERS_EX)).contents
            p.WorkingSetSize, p.PrivateUsage = 512 << 20, 768 << 20
            return 1
        def gms(ptr):
            m = ctypes.cast(ptr, ctypes.POINTER(w32.MEMORYSTATUSEX)).contents
            m.ullAvailPhys, m.ullAvailPageFile = 16384 << 20, 24576 << 20
            return 1
        def lf(ptr): freed.append(ptr); return None
        def ntq(_h, _cls, buf, sz, need):
            nt_calls[0] += 1
            if nt_calls[0] == 1:
                ctypes.cast(need, ctypes.POINTER(w32.w.ULONG)).contents.value = sz + 64
                return 0xC0000004
            us = w32.UNICODE_STRING(Length=len(cmd_buf.value) * 2, MaximumLength=len(cmd_buf.value) * 2, Buffer=ctypes.addressof(cmd_buf))
            ctypes.memmove(buf, ctypes.byref(us), ctypes.sizeof(us))
            return 0
        def c2a(_c, pn_arg):
            ctypes.cast(pn_arg, ctypes.POINTER(ctypes.c_int)).contents.value = 3
            arr = (w32.w.LPWSTR * 3)(r"C:\AI\llama-server.exe", "--port", "8080")
            keep_arr.append(arr)
            return arr
        libs = {
            "kernel32": SimpleNamespace(OpenProcess=op, CloseHandle=ch, GetProcessTimes=gpt, K32GetProcessMemoryInfo=gmi,
                                        GlobalMemoryStatusEx=gms, LocalFree=lf),
            "ntdll": SimpleNamespace(NtQueryInformationProcess=ntq),
            "shell32": SimpleNamespace(CommandLineToArgvW=c2a),
        }
        with pn(w32.os, "name", "nt"), pn(w32, "dll", lambda n: libs[n]):
            info = w32.process_cmdline_and_times(42)
            ae((42, (2 << 32) | 5, [r"C:\AI\llama-server.exe", "--port", "8080"]), (info["pid"], info["create_time_100ns"], info["argv"]))
            ae((512, 768), w32.process_memory_mib(42))
            ae((16384, 24576), w32.global_memory_mib())
        ae([88, 88], closed)
        ae(1, len(freed))
        added_paths = []
        items_ad = [(r"luid_0x00000001_0x00000002_phys_0", 4096 << 20), (r"luid_0x00000009_0x00000009_phys_0", 9999 << 20)]
        items_p_ded = [(r"pid_42_luid_0x00000001_0x00000002_phys_0", 1024 << 20), (r"pid_42_luid_0x00000009_0x00000009_phys_0", 2048 << 20)]
        items_p_shr = [(r"pid_42_luid_0x00000001_0x00000002_phys_0", 256 << 20)]
        def fake_pdh(ps):
            added_paths.extend(ps)
            return [items_ad] if len(ps) == 1 else [items_p_ded, items_p_shr]
        with pn(w32.os, "name", "nt"), pn(w32, "_pdh_collect", fake_pdh):
            ae(4096, w32.pdh_gpu_vram_used_mib((1, 2)))
            ae({42: (1024, 256)}, w32.pdh_pid_vram_mib([42, 99], (1, 2)))
        at(all(r"\GPU " in p for p in added_paths))
        def pq_open(_a, _b, pq): ctypes.cast(pq, ctypes.POINTER(w32._HD)).contents.value = 55; return 0
        def pq_add(_q, p, _u, _c): pdh_log.append(("add", p)); return 1
        def pq_close(q): pdh_log.append(("close", getattr(q, "value", q))); return 0
        pdh_dll = SimpleNamespace(PdhOpenQueryW=pq_open, PdhAddEnglishCounterW=pq_add, PdhCloseQuery=pq_close)
        with pn(w32.os, "name", "nt"), pn(w32, "dll", lambda _n: pdh_dll):
            ae(None, w32._pdh_collect((r"\GPU Adapter Memory(*)\Dedicated Usage",)))
        ae([("add", r"\GPU Adapter Memory(*)\Dedicated Usage"), ("close", 55)], pdh_log)
        dxgi_fail = SimpleNamespace(CreateDXGIFactory1=lambda *_a: -1)
        with pn(w32.os, "name", "nt"), pn(w32, "dll", lambda _n: dxgi_fail):
            ae(None, w32.dxgi_adapter_info())


class SharedPrimitivesUnitTests(unittest.TestCase):
    def test_lz4_block_and_frame_valid_and_corrupt(self):
        blk = bytes([0x16, ord("A"), 1, 0])
        ae(b"A" * 11, sh.lz4_decompress_block(blk, 11, exact=True))
        raw = b"0123456789ABCDEF" * 4
        comp = bytes([0xFF, 1]) + raw[:16] + struct.pack("<H", 16) + bytes([29])
        ae(raw, sh.lz4_decompress_block(comp, len(raw), exact=True))
        frame = _lz4_raw_frame([(b"Hello ", False), (blk, True)], content_size=17)
        ae(b"Hello " + b"A" * 11, sh.lz4_decompress_frame(frame))
        dep_blk = bytes([0x02, 4, 0])
        dep_frame = _lz4_raw_frame([(b"ABCD", False), (dep_blk, True)], indep=False)
        ae(b"ABCDABCDAB", sh.lz4_decompress_frame(dep_frame))
        for bad in (b"\x10", b"\x10A\x00\x00", b"\x10A\x05\x00", b"\x10AB"):
            with self.assertRaises(ValueError):
                sh.lz4_decompress_block(bad, 20)
        for bad_f in (b"\x00\x00\x00\x00", b"\x04\x22\x4d\x18\x00\x40\x00", _lz4_raw_frame([(b"AB", False)], content_size=99)):
            with self.assertRaises(ValueError):
                sh.lz4_decompress_frame(bad_f)

    def test_stat_memo_concurrency_reentry_epoch_racy_sha_and_copy(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "f.bin"
            p.write_bytes(b"hello")
            past = time.time_ns() - 5_000_000_000
            os.utime(p, ns=(past, past))
            memo = sh.StatMemo(max_entries=16, copy_on_return=True)
            calls = [0]
            def fac(path):
                calls[0] += 1
                return {"v": path.read_bytes().decode()}
            r1 = memo.get(p, fac)
            r1["v"] = "MUTATED"
            ae(({"v": "hello"}, 1), (memo.get(p, fac), calls[0]))
            p.write_bytes(b"world")
            os.utime(p, ns=(past, past))
            ae(({"v": "world"}, 2), (memo.get(p, fac), calls[0]))
            big = Path(d) / "big.bin"
            big.write_bytes(b"x" * 70000)
            os.utime(big, ns=(past, past))
            mft = [100]
            with pn(w32, "mft_change_time_ns", lambda _p: mft[0]):
                ae(70000, memo.get(big, lambda q: len(q.read_bytes())))
                mft[0] = 200
                cnt = [0]
                ae(70000, memo.get(big, lambda q: (cnt.__setitem__(0, cnt[0] + 1), len(q.read_bytes()))[1]))
                ae(1, cnt[0])
            p_re = Path(d) / "re.bin"
            p_re.write_bytes(b"re")
            os.utime(p_re, ns=(past, past))
            with self.assertRaises(RuntimeError):
                memo.get(p_re, lambda q: memo.get(q, fac))
            p2 = Path(d) / "c.bin"
            p2.write_bytes(b"abc")
            os.utime(p2, ns=(past, past))
            entered, release = threading.Event(), threading.Event()
            t_calls = [0]
            def slow_fac(_q):
                t_calls[0] += 1
                entered.set()
                release.wait(2.0)
                return {"n": t_calls[0]}
            out = []
            t1 = threading.Thread(target=lambda: out.append(memo.get(p2, slow_fac)))
            t2 = threading.Thread(target=lambda: (entered.wait(2.0), out.append(memo.get(p2, slow_fac))))
            t1.start()
            t2.start()
            at(entered.wait(2.0))
            release.set()
            t1.join(3.0)
            t2.join(3.0)
            ae((1, 2), (t_calls[0], len(out)))
            # Epoch bump while in-flight prevents stale result from being cached
            sh.clear_all_caches()
            entered2, release2 = threading.Event(), threading.Event()
            e_calls = [0]
            def epoch_fac(_q):
                e_calls[0] += 1
                entered2.set()
                release2.wait(2.0)
                return {"e": e_calls[0]}
            te = threading.Thread(target=lambda: memo.get(p2, epoch_fac))
            te.start()
            at(entered2.wait(2.0))
            sh.clear_all_caches()
            release2.set()
            te.join(3.0)
            ae({"e": 2}, memo.get(p2, lambda _q: (e_calls.__setitem__(0, e_calls[0] + 1), {"e": e_calls[0]})[1]))
            p3 = Path(d) / "err.bin"
            p3.write_bytes(b"e")
            os.utime(p3, ns=(past, past))
            with self.assertRaises(ValueError):
                memo.get(p3, lambda _q: (_ for _ in ()).throw(ValueError("boom")))
            ae("ok", memo.get(p3, lambda _q: "ok"))

    def test_iter_tes4_headers_streams_only_header_bytes(self):
        with tempfile.TemporaryDirectory() as d:
            esp = Path(d) / "Huge.esp"
            hdr_blob = plugin_bytes([], masters=["Skyrim.esm", "Update.esm"], localized=True, flags=0x201)
            esp.write_bytes(hdr_blob + b"\x00" * (2 << 20))
            bytes_read = [0]
            orig_open = Path.open
            class _SpyFile:
                def __init__(self, f): self._f = f
                def __enter__(self): return self
                def __exit__(self, *a): return self._f.__exit__(*a)
                def read(self, n=-1):
                    data = self._f.read(n)
                    bytes_read[0] += len(data)
                    return data
            with pn(Path, "open", lambda self_p, *a, **k: _SpyFile(orig_open(self_p, *a, **k))):
                res = list(sh.iter_tes4_headers([esp], strict=True))
            ae(1, len(res))
            info = res[0][1]
            ae((["Skyrim.esm", "Update.esm"], True, True, True), (info["masters"], info["esm"], info["esl"], info["localized"]))
            at(bytes_read[0] == info["header_bytes"] and bytes_read[0] < 4096)
            bad = Path(d) / "Bad.esp"
            bad.write_bytes(b"NOT4" + b"\x00" * 30)
            ae([None, None], [v for _, v in sh.iter_tes4_headers([bad, Path(d) / "missing.esp"])])
            with self.assertRaises(ValueError):
                list(sh.iter_tes4_headers([bad], strict=True))

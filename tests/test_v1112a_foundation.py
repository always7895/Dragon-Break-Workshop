"""v1112a foundation tests: v1107..v1109 regressions, modops_win32, LZ4, StatMemo, iter_tes4_headers."""
import ctypes, gc, os, socket, struct, tempfile, threading, time, unittest, weakref, zlib
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from fixture import FakeMO2, ae, af, at, modops, pn, put
from _helpers import plugin_bytes, sub, weaps
import modops_elevate as el
import modops_hardware as hw
import modops_model_translate as mt
import modops_shared as sh
import modops_translate as tr
import modops_win32 as w32
import modops_worldqa as wq
import modops_worldqa_startup as wqs


def _lz4_raw_frame(blocks, *, content_size=None, indep=True, b_cksum=False, c_cksum=False, raw_payload=None):
    flg = 0x40 | (0x20 if indep else 0) | (0x10 if b_cksum else 0) | (0x08 if content_size is not None else 0) | (0x04 if c_cksum else 0)
    bd = 0x70 if ((content_size or 0) > 65536 or len(raw_payload or b"") > 65536 or any(len(d) > 65536 for d, _ in blocks)) else 0x40
    hdr = bytearray([flg, bd])
    if content_size is not None:
        hdr += struct.pack("<Q", content_size)
    hc = (sh._xxh32(hdr, 0) >> 8) & 0xFF
    out = bytearray(b"\x04\x22\x4d\x18") + hdr + bytes([hc])
    for data, compressed in blocks:
        sz = len(data) | (0 if compressed else 0x80000000)
        out += struct.pack("<I", sz) + data
        if b_cksum:
            out += struct.pack("<I", sh._xxh32(data, 0))
    out += b"\x00\x00\x00\x00"
    if c_cksum:
        out += struct.pack("<I", sh._xxh32(raw_payload or b"", 0))
    return bytes(out)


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
        def fake_tb(_batch, **_kw): return {"Iron Blade": "鐵刃", "Steel Axe": "鋼斧"}, {}, 1, None
        def partial_merge(_rows, acc, dst):
            dst["Iron Blade"] = acc["Iron Blade"]
            return {"problems": [{"en": "Steel Axe", "reason": "BAD_TERM"}], "added": 1}
        def global_fail(_rows, _acc, _dst): return {"problems": ["GLOBAL_FAILURE"], "added": 0}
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
        msg = {"ok": True, "ready": True, "protected": True, "menu_blocked": True, "messagebox_open": True, "open_menus": ["MessageBoxMenu"]}
        clr = {"ok": True, "ready": True, "protected": True, "menu_blocked": False, "messagebox_open": False, "open_menus": []}
        saves = self.base / "saves"
        saves.mkdir()
        import modops_newgame as ng
        for states, want_sent in (([msg, msg, msg, msg, clr], ["enter", "enter", "enter"]), ([msg] * 10, ["enter", "enter", "enter"])):
            sent, t, idx, reached = [], [0.0], [0], [False]
            class _Native:
                def request(self, _cmd, timeout=1.5):
                    cur = states[min(idx[0], len(states) - 1)]
                    idx[0] += 1
                    return cur
            class _Sender:
                def send(self, _pid, key): sent.append(key)
            def fake_drive(*_a, **_k):
                reached[0] = True
                raise RuntimeError("STOP_AFTER_DISMISS")
            with pn(ng, "drive_ap", fake_drive):
                ev = wq.run_new_game_stage(
                    {"steps": [{"wait": 0}], "ap_start_wait": 0}, pid=1234, saves_dir=saves, active=[], refs={},
                    sender=_Sender(), native=_Native(), sleep=lambda s: t.__setitem__(0, t[0] + max(float(s), 0.1)), now=lambda: t[0],
                )
            ae((want_sent, True, "NEW_GAME_STAGE_ERROR"), (sent, reached[0], ev["reason"]))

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
    def test_guid_alignment_and_non_windows_fallbacks(self):
        ae((4, 16), (ctypes.alignment(w32.GUID), ctypes.sizeof(w32.GUID)))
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

    def test_mft_change_time_ns_invalid_handle_and_error_cleanup(self):
        closed = []
        def make_k32(handle, ok, val):
            def cf_w(*_a): return handle
            def gfi(_h, _cls, ptr, _sz):
                if ok: ctypes.cast(ptr, ctypes.POINTER(w32.FILE_BASIC_INFO)).contents.ChangeTime = val
                return ok
            def ch(h): closed.append(h); return 1
            return SimpleNamespace(CreateFileW=cf_w, GetFileInformationByHandleEx=gfi, CloseHandle=ch)
        with pn(w32.os, "name", "nt"), pn(w32, "dll", lambda _n: make_k32(77, 1, 123456)):
            ae((12345600, [77]), (w32.mft_change_time_ns("x.esp"), closed))
        closed.clear()
        with pn(w32.os, "name", "nt"), pn(w32, "dll", lambda _n: make_k32(77, 1, 0)):
            ae((None, [77]), (w32.mft_change_time_ns("x.esp"), closed))
        closed.clear()
        with pn(w32.os, "name", "nt"), pn(w32, "dll", lambda _n: make_k32(77, 0, 123)):
            ae((None, [77]), (w32.mft_change_time_ns("x.esp"), closed))
        closed.clear()
        with pn(w32.os, "name", "nt"), pn(w32, "dll", lambda _n: make_k32(w32._INVALID, 1, 123)):
            ae((None, []), (w32.mft_change_time_ns("x.esp"), closed))

    def test_known_folder_documents_frees_cotaskmem_on_success_and_error(self):
        freed, buf = [], ctypes.create_unicode_buffer(r"D:\Docs")
        addr = ctypes.addressof(buf)
        def co_free(ptr): freed.append(ptr.value if hasattr(ptr, "value") else ptr)
        def mk(hr):
            def sh_get(_g, _f, _t, pp):
                ctypes.cast(pp, ctypes.POINTER(ctypes.c_void_p)).contents.value = addr
                return hr
            return {"shell32": SimpleNamespace(SHGetKnownFolderPath=sh_get), "ole32": SimpleNamespace(CoTaskMemFree=co_free)}
        with pn(w32.os, "name", "nt"), pn(w32, "dll", lambda n: mk(0)[n]):
            ae((Path(r"D:\Docs"), [addr]), (w32.known_folder_documents(), freed))
        freed.clear()
        with pn(w32.os, "name", "nt"), pn(w32, "dll", lambda n: mk(-2147024894)[n]):
            ae((Path.home() / "Documents", [addr]), (w32.known_folder_documents(), freed))

    def test_tcp_listening_pids_dual_stack_dirty_port_state_and_retry(self):
        p4_lo = socket.htons(11434) | 0x80010000
        p4_lo2 = socket.htons(11435) | 0xBEEF0000
        p4_any, p4_ext = socket.htons(8080), socket.htons(8081)
        p6_lo = socket.htons(1234) | 0xDEAD0000
        p6_v4m = socket.htons(1235) | 0xCAFE0000
        p6_any, p6_ext = socket.htons(9000), socket.htons(9001)
        v4_rows = [
            struct.pack("<6I", 2, int.from_bytes(bytes([127, 0, 0, 1]), "little"), p4_lo, 0, 0, 101),
            struct.pack("<6I", 2, int.from_bytes(bytes([127, 0, 0, 2]), "little"), p4_lo2, 0, 0, 105),
            struct.pack("<6I", 2, 0, p4_any, 0, 0, 102),
            struct.pack("<6I", 2, int.from_bytes(bytes([192, 168, 1, 2]), "little"), p4_ext, 0, 0, 103),
            struct.pack("<6I", 6, int.from_bytes(bytes([127, 0, 0, 1]), "little"), socket.htons(7777), 0, 0, 104),  # non-LISTEN
            struct.pack("<6I", 2, int.from_bytes(bytes([127, 0, 0, 1]), "little"), socket.htons(7778), 0, 0, 0),    # pid == 0
        ]
        v6_rows = [
            struct.pack("<16sII16sIIII", b"\x00" * 15 + b"\x01", 0, p6_lo, b"\x00" * 16, 0, 0, 2, 201),
            struct.pack("<16sII16sIIII", b"\x00" * 10 + b"\xff\xff\x7f\x00\x00\x01", 0, p6_v4m, b"\x00" * 16, 0, 0, 2, 205),
            struct.pack("<16sII16sIIII", b"\x00" * 16, 0, p6_any, b"\x00" * 16, 0, 0, 2, 202),
            struct.pack("<16sII16sIIII", b"\x20\x01" + b"\x00" * 14, 0, p6_ext, b"\x00" * 16, 0, 0, 2, 203),
            struct.pack("<16sII16sIIII", b"\x00" * 15 + b"\x01", 0, socket.htons(7779), b"\x00" * 16, 0, 0, 6, 204),
            struct.pack("<16sII16sIIII", b"\x00" * 15 + b"\x01", 0, socket.htons(7780), b"\x00" * 16, 0, 0, 2, 0),
        ]
        v4 = struct.pack("<I", len(v4_rows)) + b"".join(v4_rows)
        v6 = struct.pack("<I", len(v6_rows)) + b"".join(v6_rows)
        calls = {}
        def get_tbl(buf, psz, _ord, fam, _cls, _res):
            blob = v4 if fam == int(socket.AF_INET) else v6
            szp = ctypes.cast(psz, ctypes.POINTER(w32._DW)).contents
            calls[fam] = calls.get(fam, 0) + 1
            if buf is None:
                szp.value = len(blob) - 24
                return 122
            if calls[fam] == 2 or szp.value < len(blob):
                szp.value = len(blob)
                return 122
            ctypes.memmove(buf, blob, len(blob))
            return 0
        ip_dll = SimpleNamespace(GetExtendedTcpTable=get_tbl)
        with pn(w32.os, "name", "nt"), pn(w32, "dll", lambda _n: ip_dll):
            ae({11434: {101}, 11435: {105}, 8080: {102}, 8081: {103}, 1234: {201}, 1235: {205}, 9000: {202}, 9001: {203}},
               w32.tcp_listening_pids())
            calls.clear()
            ae({11434: {101}, 11435: {105}, 1234: {201}, 1235: {205}}, w32.tcp_listening_pids(loopback_only=True))

    def test_split_cmdline_pdh_new_data_luid_elevate_and_hardware(self):
        # Wrapper processes must NOT be rejoined into target .exe
        ae(["cmd", "/c", r"C:\Tools\llama-server.exe", "--port", "8080"],
           w32._rejoin_unquoted_exe(r"cmd /c C:\Tools\llama-server.exe --port 8080", ["cmd", "/c", r"C:\Tools\llama-server.exe", "--port", "8080"]))
        ae(["python", "tool.py", r"C:\Tools\ollama.exe"],
           w32._rejoin_unquoted_exe(r"python tool.py C:\Tools\ollama.exe", ["python", "tool.py", r"C:\Tools\ollama.exe"]))
        ae([r"C:\Program Files\App\foo", "bar.exe"],
           w32._rejoin_unquoted_exe(r'"C:\Program Files\App\foo" bar.exe', [r"C:\Program Files\App\foo", "bar.exe"]))
        with pn(w32.os.path, "exists", lambda _p: True):
            ae([r"C:\Program Files\App\tool.exe", "--flag"],
               w32._rejoin_unquoted_exe(r"C:\Program Files\App\tool.exe --flag", [r"C:\Program", r"Files\App\tool.exe", "--flag"]))
        # Process cmdline, memory, global memory & PDH_CSTATUS_NEW_DATA (status=1) + LUID variants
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
        ae(([88, 88], 1), (closed, len(freed)))
        # _pdh_collect accepts CStatus == 0 (VALID_DATA) and CStatus == 1 (NEW_DATA)
        nm1, nm2 = ctypes.create_unicode_buffer("luid_0x00000001_0x00000002_phys_0"), ctypes.create_unicode_buffer("bad")
        items_arr = (w32._PdhItem * 2)(
            w32._PdhItem(name=ctypes.addressof(nm1), v=w32._PdhVal(status=1, val=4096 << 20)),
            w32._PdhItem(name=ctypes.addressof(nm2), v=w32._PdhVal(status=2, val=9999 << 20)),
        )
        def pq_open(_a, _b, pq): ctypes.cast(pq, ctypes.POINTER(w32._HD)).contents.value = 55; return 0
        def pq_add(_q, p, _u, _c): pdh_log.append(("add", p)); return 0
        def pq_col(_q): return 0
        def pq_arr(_c, _f, psz, pcnt, buf):
            ctypes.cast(psz, ctypes.POINTER(w32._DW)).contents.value = ctypes.sizeof(items_arr)
            ctypes.cast(pcnt, ctypes.POINTER(w32._DW)).contents.value = 2
            if buf is None: return 0x800007D2
            ctypes.memmove(buf, ctypes.byref(items_arr), ctypes.sizeof(items_arr))
            return 0
        def pq_close(q): pdh_log.append(("close", getattr(q, "value", q))); return 0
        pdh_dll = SimpleNamespace(PdhOpenQueryW=pq_open, PdhAddEnglishCounterW=pq_add, PdhCollectQueryData=pq_col,
                                  PdhGetFormattedCounterArrayW=pq_arr, PdhCloseQuery=pq_close)
        with pn(w32.os, "name", "nt"), pn(w32, "dll", lambda _n: pdh_dll):
            ae(4096, w32.pdh_gpu_vram_used_mib(w32.LUID(low=2, high=1)))
            ae(4096, w32.pdh_gpu_vram_used_mib({"high": 1, "low": 2}))
            ae(None, w32.pdh_gpu_vram_used_mib((1,)))
            ae(None, w32.pdh_gpu_vram_used_mib({"bad": 1}))
            ae(None, w32.dxgi_adapter_info(adapter_luid=(1,)))
        at(("close", 55) in pdh_log)
        # pdh_pid_vram_mib rejects bool True as PID 1 and fails closed on malformed adapter_luid
        items_p_ded = [(r"pid_42_luid_0x00000001_0x00000002_phys_0", 1024 << 20), (r"pid_1_luid_0x00000001_0x00000002_phys_0", 512 << 20)]
        items_p_shr = [(r"pid_42_luid_0x00000001_0x00000002_phys_0", 256 << 20)]
        with pn(w32.os, "name", "nt"), pn(w32, "_pdh_collect", lambda _ps: [items_p_ded, items_p_shr]):
            ae({42: (1024, 256)}, w32.pdh_pid_vram_mib([True, 42, 99], {"high": 1, "low": 2}))
            ae({}, w32.pdh_pid_vram_mib([42], {"bad": 1}))
        # modops_elevate _drive_root / drive_fixed / _vol_fs & modops_hardware error guards
        ae(("C:\\", "D:\\", "C:\\"), (el._drive_root("C:"), el._drive_root(Path(r"D:\Mods")), el._drive_root(r"\\?\C:\Skyrim")))
        with pn(w32, "dll", lambda _n: SimpleNamespace(GetDriveTypeW=lambda r: 3 if r == "C:\\" else 1)):
            at(el.NativeHost(SimpleNamespace(vcredist_ok=lambda: True)).drive_fixed("C:"))
        def fail_api(*_a): raise OSError("missing")
        with pn(hw, "_api", fail_api):
            ae((False, False, None), (hw.gamepad_used(), hw.screen_taken(), hw.session_of(1234)))
        with pn(hw, "_api", lambda *_a: (lambda *_x: 0)):
            ae(None, hw.session_of(1234))


class SharedPrimitivesUnitTests(unittest.TestCase):
    def test_lz4_xxh32_rle_checksums_concatenated_and_skippable(self):
        ae((0x02CC5D05, 0x82, 0xE2293B2F), (
            sh._xxh32(b"", 0), (sh._xxh32(b"\x60\x40", 0) >> 8) & 0xFF,
            sh._xxh32(b"Nobody inspects the spammish repetition", 0),
        ))
        # Large off==1 RLE zero-fill (1 MiB) runs fast via exponential doubling
        rle_1m = bytes([0x1F, 0]) + bytes([1, 0]) + b"\xff" * 4111 + bytes([250])
        big_out = sh.lz4_decompress_block(rle_1m, 1 << 20)
        ae((len(big_out), set(big_out)), (1 + 4 + 15 + 4111 * 255 + 250, {0}))
        # Standard frame with HC + block checksum + content checksum + concatenated + skippable frames
        blk = bytes([0x16, ord("A"), 1, 0])
        f1 = _lz4_raw_frame([(b"Hello ", False), (blk, True)], content_size=17, b_cksum=True, c_cksum=True, raw_payload=b"Hello " + b"A" * 11)
        skip = struct.pack("<II", 0x184D2A55, 4) + b"META"
        f2 = _lz4_raw_frame([(b"!", False)], content_size=1, c_cksum=True, raw_payload=b"!")
        ae(b"Hello " + b"A" * 11 + b"!", sh.lz4_decompress_frame(f1 + skip + f2))
        dep_frame = _lz4_raw_frame([(b"ABCD", False), (bytes([0x02, 4, 0]), True)], indep=False)
        ae(b"ABCDABCDAB", sh.lz4_decompress_frame(dep_frame))
        # Corrupt HC, block checksum, content checksum, truncated skippable frame -> ValueError
        bad_hc = bytearray(f1)
        bad_hc[14] ^= 0xFF
        bad_bc = bytearray(f1)
        bad_bc[15 + 4 + 6] ^= 0x01
        bad_cc = bytearray(f1)
        bad_cc[-1] ^= 0x01
        for bad_f in (bytes(bad_hc), bytes(bad_bc), bytes(bad_cc), struct.pack("<II", 0x184D2A50, 10) + b"short",
                      b"\x00\x00\x00\x00", _lz4_raw_frame([(b"AB", False)], content_size=99)):
            with self.assertRaises(ValueError):
                sh.lz4_decompress_frame(bad_f)

    def test_stat_memo_concurrency_uncopyable_large_racy_weakref_and_is_link(self):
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
            ae(({"v": "hello"}, 1, 1, True), (memo.get(p, fac), calls[0], len(memo), bool(memo)))
            p.write_bytes(b"world")
            os.utime(p, ns=(past, past))
            ae(({"v": "world"}, 2), (memo.get(p, fac), calls[0]))
            # Uncopyable return object must NOT deadlock waiters or wedge _inflight
            p_bad = Path(d) / "badcopy.bin"
            p_bad.write_bytes(b"lock")
            os.utime(p_bad, ns=(past, past))
            with self.assertRaises(TypeError):
                memo.get(p_bad, lambda _q: threading.Lock())
            ae("recovered", memo.get(p_bad, lambda _q: "recovered"))
            # Large racy file (>4 MiB) returns stat_key=None and bypasses memoization without reading file body
            big = Path(d) / "big.bin"
            big.write_bytes(b"x" * 16)
            fake_st = SimpleNamespace(st_dev=1, st_ino=99, st_size=5 << 20, st_mtime_ns=time.time_ns(), st_ctime_ns=past)
            with pn(sh.os, "stat", lambda _p: fake_st), pn(w32, "mft_change_time_ns", lambda _p: past):
                ae(None, memo.stat_key(big))
            # MFT change invalidation on >64KB file
            mid = Path(d) / "mid.bin"
            mid.write_bytes(b"x" * 70000)
            os.utime(mid, ns=(past, past))
            mft = [past]
            with pn(w32, "mft_change_time_ns", lambda _p: mft[0]):
                ae(70000, memo.get(mid, lambda q: len(q.read_bytes())))
                mft[0] = past + 1000
                cnt = [0]
                ae(70000, memo.get(mid, lambda q: (cnt.__setitem__(0, cnt[0] + 1), len(q.read_bytes()))[1]))
                ae(1, cnt[0])
            # Re-entry raises RuntimeError
            p_re = Path(d) / "re.bin"
            p_re.write_bytes(b"re")
            os.utime(p_re, ns=(past, past))
            with self.assertRaises(RuntimeError):
                memo.get(p_re, lambda q: memo.get(q, fac))
            # Weakref GC: temporary StatMemo is collected and pruned by clear_all_caches()
            tmp_m = sh.StatMemo()
            wref = weakref.ref(tmp_m)
            del tmp_m
            gc.collect()
            sh.clear_all_caches()
            ae(None, wref())
            # is_link pre-3.12 st_reparse_tag junction fallback
            with pn(Path, "is_symlink", lambda _s: False), mock.patch.object(Path, "is_junction", None, create=True), \
                 pn(sh.os, "lstat", lambda _p: SimpleNamespace(st_reparse_tag=0xA0000003)):
                at(sh.is_link(p))

    def test_iter_tes4_headers_streaming_cp1252_compressed_and_strict_rejections(self):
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
            info = res[0][1]
            ae((["Skyrim.esm", "Update.esm"], True, True, True), (info["masters"], info["esm"], info["esl"], info["localized"]))
            at(bytes_read[0] == info["header_bytes"] and bytes_read[0] < 4096)
            # CP1252 MAST + compressed TES4 header (0x00040000)
            cp_raw = sub("HEDR", struct.pack("<fII", 1.7, 1, 0x800)) + sub("MAST", "Café.esm".encode("cp1252") + b"\x00")
            comp_body = struct.pack("<I", len(cp_raw)) + zlib.compress(cp_raw)
            comp_esp = Path(d) / "Comp.esp"
            comp_esp.write_bytes(b"TES4" + struct.pack("<IIIIHH", len(comp_body), 0x00040000, 0, 0, 44, 0) + comp_body)
            ae(["Café.esm"], list(sh.iter_tes4_headers([comp_esp], strict=True))[0][1]["masters"])
            # Rejections under strict=True: zeroed 24B stub (no HEDR), trailing bytes, dangling XXXX, empty MAST
            cases = [
                b"TES4" + b"\x00" * 20,
                b"TES4" + struct.pack("<IIIIHH", len(cp_raw) + 2, 0, 0, 0, 44, 0) + cp_raw + b"\xAA\xBB",
                b"TES4" + struct.pack("<IIIIHH", len(cp_raw) + 10, 0, 0, 0, 44, 0) + cp_raw + sub("XXXX", struct.pack("<I", 4)),
                b"TES4" + struct.pack("<IIIIHH", 18 + 7, 0, 0, 0, 44, 0) + sub("HEDR", struct.pack("<fII", 1.7, 0, 0x800)) + sub("MAST", b"\x00"),
            ]
            for idx, blob in enumerate(cases):
                bp = Path(d) / f"bad_{idx}.esp"
                bp.write_bytes(blob)
                ae([None], [v for _, v in sh.iter_tes4_headers([bp])])
                with self.assertRaises(ValueError):
                    list(sh.iter_tes4_headers([bp], strict=True))

"""Wave v1112f (Track 5 + R4 Addendum): pure mocked fault-injection tests (zero live LLMs / GPU VRAM)."""
from __future__ import annotations

import contextlib, ctypes, json, os, struct, tempfile, time, unittest
from pathlib import Path
from types import SimpleNamespace as _NS
from unittest import mock

from fixture import ROOT, ae, at, md, pn, po, put, rjson, wjson
import modops_hostlock as hl, modops_model_translate as mt, modops_models as mm
import modops_systemone as s1, modops_vision as mv, modops_win32 as w32

_TD, _MPM, jl = tempfile.TemporaryDirectory, mock.patch.multiple, json.loads


@contextlib.contextmanager
def _ho_env(exe, *, fv=(10000, True), sv=None, tree=None, pp=None, cwd=(None, {}), tw="TERMINATED", cmd=None):
    fv_fn = (lambda _l=None, it=iter(fv): next(it)) if isinstance(fv, list) else (lambda _l=None: fv)
    tw_fn = (lambda *a, it=iter(tw): next(it)) if isinstance(tw, list) else (lambda *a: tw)
    with _MPM(hl, global_vram_free_mib=fv_fn, _subtree_vram_mib=lambda p, _l=None: sv if sv is not None else (6000, tree or {p: 100})), \
         _MPM(w32, process_memory_mib=lambda _p: (1500, 2500), _toolhelp_ppid_map=lambda: pp or {},
              process_tree_pids=lambda p: tree or {p: 100}, send_tree_wm_close=lambda _ps: 0, send_ctrl_break=lambda _p: False,
              process_cmdline_and_times=cmd or (lambda _p: {"argv": [exe], "cmdline": exe}),
              win32_proc_cwd_env=lambda _p, _a=(): cwd, parent_pid_verified=lambda _p: None, terminate_and_wait=tw_fn):
        yield


@contextlib.contextmanager
def _peb_ctx(cb, eb):
    u = lambda v: struct.pack("<Q", v)
    m = {0x1020: u(0x2000), 0x2038: u(len(cb)), 0x2040: u(0x3000 if cb else 0), 0x2080: u(0x4000), 0x23F0: u(len(eb)), 0x3000: cb, 0x4000: eb}
    def frpm(_h, a, buf, n, got):
        d = m.get(a, b"")[:n]
        buf[:len(d)], got._obj.value = d, len(d)
        return bool(d)
    with _MPM(w32, _with_proc=lambda p, a, fn, d=None: fn("k32", 99), _a1=lambda *_a: frpm,
              _ntq=lambda *_a: lambda _h, _c, b, _s, _r: (setattr(ctypes.cast(b, ctypes.POINTER(w32._PBI)).contents, "peb", 0x1000), 0)[1]):
        yield


class T51VramAndLifecycleTests(unittest.TestCase):
    def setUp(self):
        td = _TD(prefix="dbw-v1112f-")
        self.addCleanup(td.cleanup)
        self.base = Path(td.name)
        env = mock.patch.dict(os.environ, {hl.LOCK_ENV: str(self.base / "host.lock"), "MODOPS_NO_MODEL_CONFIG": "0"})
        env.start()
        self.addCleanup(env.stop)

    def test_t51_pdh_luid_uma_ws_commit_budget_and_retention(self):
        dg, um = jl('[{"dedicated_mib":32768,"shared_mib":16384,"local_budget_mib":30000,"local_usage_mib":12000,"nonlocal_budget_mib":16000,"nonlocal_usage_mib":0,"uma":false},'
                    '{"dedicated_mib":512,"shared_mib":32768,"local_budget_mib":20000,"local_usage_mib":4000,"nonlocal_budget_mib":12000,"nonlocal_usage_mib":2000,"uma":true}]')
        dg["luid"], um["luid"] = (0, 0x1111), (0, 0x2222)
        for dx, pdh, gm, want in ((dg, 10000, None, (18000, True)), (dg, 20000, None, (12768, True)),
                                  (um, 6000, (24000, 30000), (19904, True)), (dg, None, None, (18000, False))):
            with _MPM(w32, dxgi_adapter_memory_detail=lambda _l=None, _d=dx: _d, pdh_gpu_vram_used_mib=lambda _l=None, _p=pdh: _p, global_memory_mib=lambda _g=gm: _g):
                ae(want, hl.global_vram_free_mib(dx["luid"]))
        with po(w32, "dxgi_adapter_memory_detail", dg): ae((30000, 12000), w32.dxgi_adapter_info((0, 0x1111)))
        # zh-TW English PDH LUID isolation + PID scoping + fail-closed _cpu_only_llm_pids
        l1, l2, m = "luid_0x00000000_0x00001111_phys_0", "luid_0x00000000_0x00002222_phys_0", 1 << 20
        with pn(w32, "_nt", lambda: True), po(w32, "_pdh_collect", [[(l1, 12000 * m), (l2, 2000 * m)]]):
            ae((12000, 2000, None), tuple(map(w32.pdh_gpu_vram_used_mib, ((0, 0x1111), (0, 0x2222), "bad"))))
        with pn(w32, "_nt", lambda: True), po(w32, "_pdh_collect", [[(f"pid_101_{l1}", 8192 * m), (f"pid_101_{l2}", 512 * m)], [(f"pid_101_{l1}", 256 * m)]]):
            ae({101: (8192, 256)}, w32.pdh_pid_vram_mib({101}, (0, 0x1111)))
        with pn(hl.os, "name", "nt"), _MPM(w32, process_tree_pids=lambda _p: {77: 100}, pdh_pid_vram_mib=lambda *_a: {}, _LAST_PDH_OK=False):
            ae(set(), hl._cpu_only_llm_pids([77], cmds={77: "llama-server.exe -ngl 0 --port 9931"}))
        # R3-P0-MEM WS vs Commit + Entry-1 vs Secondary + pdh_ok=False + v2 7-day vs v1 6h
        eng = jl('{"pre_vram_mib":8000,"pre_ws_ram_mib":10000,"pre_commit_mib":12000}')
        for idx, fv, ok, ap, pf, w_ok, w_r in jl(
            '[[0,7500,true,9000,14048,true,"OK"],[0,7400,true,16000,20000,false,"INSUFFICIENT_VRAM"],'
            '[0,16000,true,9500,14000,false,"INSUFFICIENT_COMMIT"],[0,16000,true,8999,20000,false,"INSUFFICIENT_RAM"],'
            '[0,20000,false,32000,32000,true,"OK"],[1,20000,false,32000,32000,false,"SKIPPED_PDH_UNAVAILABLE"],'
            '[1,9024,true,18192,16096,true,"OK"],[1,9000,true,24000,24000,false,"INSUFFICIENT_VRAM"],'
            '[1,16000,true,24000,16000,false,"INSUFFICIENT_COMMIT"],[1,16000,true,18000,24000,false,"INSUFFICIENT_RAM"]]'):
            ae((w_ok, w_r), hl._restore_budget_ok(eng, idx, free_vram=fv, pdh_ok=ok, avail_phys=ap, avail_pf=pf))
        now = 1_800_000_000.0
        ae([True, False, False, True], [hl._marker_fresh({**({"schema": hl.V2_SCHEMA} if v2 else {}), "stopped_at": now - dt}, now, 21600)
                                        for v2, dt in ((1, 5 * 86400), (1, 8 * 86400), (0, 7 * 3600), (0, 7200))])

    def test_t51_fence_abandoned_mutex_auto_heal_and_lifecycle_control(self):
        marker, now, rels = hl.basalt_resume_path(), 1_800_000_000.0, []
        wjson(marker, {**jl('{"owner_pid":5555,"owner_create_time_100ns":999000,"engines":[{"id":"ollama","kind":"evict"}]}'),
                       "schema": hl.V2_SCHEMA, "launch_grace_until_utc": now + 30, "stopped_at": now})
        mux = lambda rc: (123, lambda h, ms: rc, rels.append, lambda h: True)
        with po(hl, "skyrim_live", False), pn(hl.os, "name", "nt"):
            for rc, ct, dt, want in jl('[[258,999000,0,true],[128,999000,0,true],[0,111111,0,false],[0,999000,60,false]]'):
                with po(hl, "_mutex_open", mux(rc)), po(w32, "process_create_time_100ns", ct):
                    ae(want, hl.vram_fence_active(marker_path=marker, now=now + dt))
        ae(3, len(rels))
        with po(hl, "vram_fence_active", True), po(hl, "resume_llm_servers") as res:
            ae("VRAM_FENCE_ACTIVE", hl.auto_heal_vram_manifest()["reason"])
            res.assert_not_called()
        with po(hl, "vram_fence_active", False), po(hl, "resume_llm_servers", {"ok": True}) as res:
            ae({"ok": True}, hl.auto_heal_vram_manifest(env={}))
            res.assert_called_once()
        with _MPM(hl, vram_fence_active=lambda **k: True), _MPM(mm, skyrim_live=lambda: False, _http_json=lambda *a, **k: {"models": []}):
            gpu_e = jl('{"id":"llama","protocol":"openai","base_url":"http://127.0.0.1:8080/v1","models":["m1"],"cpu_only":false}')
            with self.assertRaises(mm.ModelGuardError) as c1: mm.call_local_json("http://127.0.0.1:11434/api/ps")
            with self.assertRaises(mm.ModelGuardError) as c2: mm.call_provider(gpu_e, "hi", http_post=lambda *a, **k: {})
            ae(("GPU_RESERVED_SKYRIM_LIVE", "GPU_RESERVED_SKYRIM_LIVE", {"models": []}, {"ok": True}), (
                c1.exception.reason, c2.exception.reason, mm.call_local_json("http://127.0.0.1:11434/api/ps", _lifecycle_control=True),
                mm.call_provider({**gpu_e, "cpu_only": True}, "hi", http_post=lambda *a, **k: jl('{"choices":[{"message":{"content":"{\\"ok\\": true}"}}]}'))))

    def test_t51_three_stage_handoff_tree_peb_bat_rollback_barrier_and_cli(self):
        # Stage 1 Ollama WEIGHTS_EVICTED + reload; zero kill
        ps, posted = [[{"name": "qwen3:8b"}], [], [{"name": "qwen3:8b"}]], []
        def fcl(u, *, payload=None, method=None, timeout=3, _lifecycle_control=False):
            at(_lifecycle_control)
            return {"models": ps.pop(0) if ps else []} if u.endswith("/api/ps") else (posted.append(payload), {"done": True})[1]
        with po(mm, "call_local_json", se=fcl), po(hl, "global_vram_free_mib", se=[(10000, True), (18000, True)]), \
             po(hl, "_subtree_vram_mib", se=[(8000, {501: 10}), (0, {501: 10})]), po(w32, "process_memory_mib", (2000, 3000)), \
             po(w32, "_toolhelp_ppid_map", {}), po(w32, "terminate_and_wait") as tw:
            e0 = hl.handoff_all_gpu_engines(jl('[{"id":"ollama","engine":"ollama","pid":501,"port":11434}]'))["engines"][0]
            rr = hl._restore_evicted_engine(e0, timeout=5)
        tw.assert_not_called()
        ae(("WEIGHTS_EVICTED", ["qwen3:8b"], 8000, 2000, 3000, 0, True, ["qwen3:8b"]),
           (e0["stop_mode"], e0["loaded_models"], e0["pre_vram_mib"], e0["pre_ws_ram_mib"], e0["pre_commit_mib"], posted[0]["keep_alive"], rr["ok"], rr["reloaded"]))
        # Stage 2 zero-wait + allowlist/denylist + recycled child + rollback + barrier
        exe, sleeps, ar = str(put(self.base / "bin/llama-server.exe", b"MZ")), [], self.assertRaisesRegex
        with _ho_env(exe, fv=[(10000, True), (18000, True)], tree={601: 100, 602: 200}, pp={601: (1, "llama-server.exe"), 602: (601, "obs64.exe")},
                     cwd=(str(self.base), {"CUDA_VISIBLE_DEVICES": "0"}),
                     cmd=lambda p: {"argv": [exe, "--port", "8080"], "cmdline": f'"{exe}" --port 8080'} if p == 601 else {"argv": ["obs64.exe"]}):
            o2 = hl.handoff_all_gpu_engines(jl('[{"id":"llamacpp","engine":"llamacpp","pid":601,"port":8080}]'), sleep=sleeps.append)
        lc = hl._lifecycle_cfg()
        with po(w32, "_toolhelp_ppid_map", {100: (1, "r.exe"), 101: (100, "c.exe"), 102: (100, "old.exe")}), \
             po(w32, "process_create_time_100ns", se={100: 5000, 101: 6000, 102: 4000}.get):
            ptree = w32.process_tree_pids(100)
        ae(([601], [], "PROCESS_STOPPED", str(self.base), {"CUDA_VISIBLE_DEVICES": "0"}, {100: 5000, 101: 6000}, [True, False, False, False, False, False]), (
            o2["stopped_pids"], sleeps, o2["engines"][0]["stop_mode"], o2["engines"][0]["captured_cwd"], o2["engines"][0]["allowlisted_env"], ptree,
            [hl._is_allowed_runner(e, a, lc) for e, a in jl('[["ollama.exe",["ollama.exe","runner"]],["ollama.exe",["ollama.exe","serve"]],["ollama app.exe",[]],["LM Studio.exe",[]],["obs64.exe",[]],["chrome.exe",[]]]')]))
        with _ho_env(exe, tw=["TERMINATED", "ACCESS_DENIED"]), po(hl, "resume_llm_servers", {"ok": True}) as rb:
            with ar(hl.HostLockError, "ELEVATED_LLM_VRAM_LOCKED"):
                hl.handoff_all_gpu_engines(jl('[{"id":"a","engine":"llamacpp","pid":701},{"id":"b","engine":"llamacpp","pid":701}]'))
        rb.assert_called_once_with(force=True)
        clk = [0.0]
        with _ho_env(exe, fv=(10000, True)), ar(hl.HostLockError, "VRAM_HANDOFF_INCOMPLETE"):
            hl.handoff_all_gpu_engines(jl('[{"id":"a","engine":"llamacpp","pid":801}]'), timeout_s=1.0, clock=lambda: clk[0], sleep=lambda dt: clk.__setitem__(0, clk[0] + dt))
        # x64 PEB win32_proc_cwd_env secret strip + raw-str .bat + CLI handoff-gpu/restore-gpu
        cb, eb = "D:\\LLM\\Run".encode("utf-16-le"), "OLLAMA_HOST=127.0.0.1:11434\0OPENAI_API_KEY=dummy-secret\0CUDA_VISIBLE_DEVICES=0\0\0".encode("utf-16-le")
        with _peb_ctx(cb, eb): peb_r = w32.win32_proc_cwd_env(1234, ("OLLAMA_HOST", "CUDA_VISIBLE_DEVICES"))
        bat, sb = put(self.base / "Start-Engine.bat", "@echo off\n"), []
        cs_exp = str(Path(os.environ.get("SystemRoot") or r"C:\Windows", "System32/cmd.exe"))
        rb_ = hl._spawn_verified_bat(bat, env=jl('{"COMSPEC":"\\\\\\\\attacker\\\\share\\\\evil.exe","CUDA_VISIBLE_DEVICES":"0"}'), spawner=lambda a, **k: sb.append((a, k)) or _NS(pid=1))
        with po(hl, "stop_llm_servers", [11]), po(hl, "restore_gpu_engines", {"ok": True}):
            cli_r = (hl._main(["handoff-gpu"]), hl._main(["restore-gpu"]))
        ae((("D:\\LLM\\Run", jl('{"OLLAMA_HOST":"127.0.0.1:11434","CUDA_VISIBLE_DEVICES":"0"}')),
            True, f'"{cs_exp}" /d /s /c ""{bat.resolve()}""', cs_exp, {"CUDA_VISIBLE_DEVICES": "0"},
            "UNSAFE_BAT_LAUNCHER", "UNSAFE_BAT_LAUNCHER", "UNSAFE_BAT_LAUNCHER", (0, 0)), (
            peb_r, rb_["ok"], sb[0][0], sb[0][1]["executable"], sb[0][1]["env"],
            *(hl._spawn_verified_bat(x)["reason"] for x in (r"\\evil\share\x.bat", put(self.base / "x.exe", b"MZ"), put(self.base / "bad%VAR%.bat", "@echo off\n"))), cli_r))

    def test_r2_s1_s2_s3_win32_handoff_restore(self):
        # S1: terminate_and_wait le==5 rundown -> GONE vs unsignaled -> ACCESS_DENIED; aligned UTF-16LE CJK PEB scan
        with _MPM(w32, _bad_pid=lambda _p: False, _k32=lambda: "k", _open_proc=lambda *_a: 77, _close=lambda *_a: None, _ctime=lambda *_a: 100), \
             po(ctypes, "get_last_error", 5):
            with po(w32, "apis", (lambda _h, _c: 0, lambda _h, _ms: 0)): tw_g = w32.terminate_and_wait(12, 100, 500)
            with po(w32, "apis", (lambda _h, _c: 0, lambda _h, _ms: 258)): tw_d = w32.terminate_and_wait(12, 100, 500)
        with _peb_ctx(b"", "OLLAMA_HOST=A一\0CUDA_VISIBLE_DEVICES=0\0\0".encode("utf-16-le")):
            cjk_env = w32.win32_proc_cwd_env(1234, ("OLLAMA_HOST", "CUDA_VISIBLE_DEVICES"))[1]
        # S2: bat drive-relative, _resume_cmdline_engine allowlist/raw_cmdline/health_path, empty v2, pending budget, evicted fallback, _restore_budget_ok partial gm
        exe_o, spw = str(put(self.base / "bin/ollama.exe", b"MZ")), []
        w2 = lambda es, **kw: wjson(hl.basalt_resume_path(), {"schema": hl.V2_SCHEMA, "stopped_at": time.time(), "engines": es, **kw})
        with po(hl, "skyrim_live", False), po(hl, "_tasklist_csv", ""), \
             _MPM(mm, _port_open=lambda _p: True, probe_local_models=lambda *_a: [], call_local_json=lambda u, **k: {"models": []} if u.endswith("/api/tags") else None,
                  _spawn_detached=lambda a, **k: spw.append((a, k)) or _NS(pid=1)):
            r_ol = hl._resume_cmdline_engine({"id": "ollama", "argv": [exe_o, "serve"], "port": 11434, "raw_cmdline": f'"{exe_o}" --evil'}, timeout=2)
        r_obs = hl._resume_cmdline_engine({"id": "obs", "argv": [str(put(self.base / "bin/obs64.exe", b"MZ"))], "port": 9999}, timeout=2)
        with po(w32, "global_memory_mib", (24000, 10000)):
            b_pf = hl._restore_budget_ok(jl('{"pre_commit_mib":12000,"pre_ws_ram_mib":4000}'), 0, free_vram=20000, pdh_ok=True, avail_phys=24000, avail_pf=None)
        w2([])
        with po(hl, "skyrim_live", False), po(mm, "ensure_executor_server") as ees: r_emp = hl.resume_llm_servers()
        ees.assert_not_called()
        w2(jl('[{"id":"a","kind":"cmdline","pre_vram_mib":10000},{"id":"b","kind":"cmdline","pre_vram_mib":8000}]'))
        with po(hl, "skyrim_live", False), po(hl, "global_vram_free_mib", (16000, True)), po(w32, "global_memory_mib", (64000, 64000)), \
             po(hl, "_resume_cmdline_engine", jl('{"ok":true,"id":"a"}')):
            r_pend = hl.resume_llm_servers()
        w2(jl('[{"id":"ollama","kind":"cmdline","stop_mode":"WEIGHTS_EVICTED","loaded_models":["m1"]}]'))
        with po(hl, "skyrim_live", False), po(hl, "_restore_evicted_engine", se=jl('[{"ok":false,"id":"ollama","reason":"RELOAD_FAILED:OSError"},{"ok":true,"id":"ollama","reloaded":["m1"]}]')), \
             po(hl, "_resume_cmdline_engine", jl('{"ok":true,"id":"ollama","started":true}')):
            r_evfb = hl.resume_llm_servers()
        # S3: _subtree_vram_mib resets stale _LAST_PDH_OK, pre-Stage-2 PEB snapshot, post-Stage-3 fail-closed, 7d merge, guard_game_launch refusal, fence error 5
        def fake_pdh(tree, luid=None):
            w32._LAST_PDH_OK = True
            return {55: (4096, 0)}
        with pn(w32, "_LAST_PDH_OK", False), po(w32, "process_tree_pids", {55: 1}), po(w32, "pdh_pid_vram_mib", se=fake_pdh):
            sv_ok = hl._subtree_vram_mib(55)[0]
        exe_l, alive = str(put(self.base / "bin/llama-server.exe", b"MZ")), [100]
        with _ho_env(exe_l, fv=[(10000, True), (18000, True)], cwd=(str(self.base), {"CUDA_VISIBLE_DEVICES": "0"})), \
             po(w32, "send_tree_wm_close", se=lambda _ps: (alive.__setitem__(0, None), 1)[1]), po(w32, "process_create_time_100ns", se=lambda _p: alive[0]):
            o_pre = hl.handoff_all_gpu_engines(jl('[{"id":"llamacpp","engine":"llamacpp","pid":601,"port":8080}]'))
        with _ho_env(exe_l, tw="WAIT_TIMEOUT"), po(w32, "process_create_time_100ns", 100), self.assertRaisesRegex(hl.HostLockError, "VRAM_HANDOFF_INCOMPLETE"):
            hl.handoff_all_gpu_engines(jl('[{"id":"llamacpp","engine":"llamacpp","pid":601}]'))
        w2(jl('[{"id":"prior","port":8001}]'), vram_before_mib=11111)
        m_doc, comfy_st = hl._write_v2_manifest(jl('[{"id":"new","port":8080}]'), [2], 9999), []
        with _MPM(hl, stop_llm_servers=lambda: [9], launch_floor=lambda: (64 << 30, 24000), free_ram_bytes=lambda: 1 << 30, free_vram_mib=lambda: 1000,
                  stop_comfy=lambda: "stopped comfy", _stop_studio_service=lambda s, a="stop": comfy_st.append((s, a)) or "started", LLM_RECLAIM_WAIT_S=0, _wait=lambda *_a, **_k: False), \
             self.assertRaises(hl.HostLockError):
            hl.guard_game_launch()
        with po(hl, "skyrim_live", False), pn(hl.os, "name", "nt"), po(hl, "_mutex_open", se=hl.HostLockError("CreateMutexExW error 5")):
            f_e5 = hl.vram_fence_active(marker_path=self.base / "missing.json")
        ae(("GONE", "ACCESS_DENIED", jl('{"OLLAMA_HOST":"A一","CUDA_VISIBLE_DEVICES":"0"}'), "UNSAFE_BAT_LAUNCHER",
            (True, "UNSAFE_ENGINE_EXE"), (False, "INSUFFICIENT_COMMIT"), True, (False, "INSUFFICIENT_VRAM"), True,
            4096, (str(self.base), {"CUDA_VISIBLE_DEVICES": "0"}), (11111, ["new", "prior"]), ([("comfy", "start")], 0), True), (
            tw_g, tw_d, cjk_env, hl._spawn_verified_bat("C:rel.bat")["reason"],
            (r_ol["ok"], r_obs["reason"]), b_pf, r_emp["ok"], (r_pend["ok"], r_pend["engines"][1]["reason"]), r_evfb["ok"],
            sv_ok, (o_pre["engines"][0]["captured_cwd"], o_pre["engines"][0]["allowlisted_env"]),
            (m_doc["vram_before_mib"], [e["id"] for e in m_doc["engines"]]),
            (comfy_st, rjson(hl.basalt_resume_path())["launch_grace_until_utc"]), f_e5))


class T52ToT55UniversalModelsAndVisionTests(unittest.TestCase):
    def setUp(self):
        td = _TD(prefix="dbw-v1112f-m-")
        self.addCleanup(td.cleanup)
        self.base = Path(td.name)
        env = mock.patch.dict(os.environ, {hl.LOCK_ENV: str(self.base / "host.lock")})
        env.start()
        self.addCleanup(env.stop)

    def test_t52_t53_presets_cmd_think_circuit_deadline_fallback_and_zero_cloud(self):
        p, ar, ns = rjson(ROOT / "config/model-presets.json"), self.assertRaisesRegex, self.base / "none.json"
        at(set("ollama lm-studio llamacpp vllm basalt koboldcpp".split()) <= set(p["engine_lifecycle"])
           and "obs64.exe" in p["runner_denylist_cf"] and "ollama.exe" in p["runner_arg_markers"]
           and set("pi claude-cli codex-cli opencode aider generic-cli generic-http".split()) <= set(p["harness_descriptors"])
           and "PI_CODING_AGENT_DIR" not in mm._safe_environment())
        # .cmd stdin-only + clean cwd + PI_CODING_AGENT_DIR + BatBadBut metacharacter rejection
        pc = []
        fp = _NS(stdin=_NS(write=lambda b: pc.append(("in", b)), close=lambda: None),
                 stdout=_NS(read=lambda n: b""), stderr=_NS(read=lambda n: b""), poll=lambda: 0, returncode=0, _handle=0, kill=lambda: None, wait=lambda **k: 0)
        with pn(mm.os, "name", "nt"), po(mm, "_unwrap", None), \
             po(mm.subprocess, "Popen", se=lambda a, **k: pc.append(("p", a, k["cwd"], k["env"].get("PI_CODING_AGENT_DIR"))) or fp), \
             po(mm, "_WindowsKillJob", se=lambda _: _NS(child_process_count=lambda: 0, active_processes=lambda: 0, terminate=lambda: None, close=lambda: None)):
            mm._process(["C:/bin/tool.cmd", "--flag"], prompt="line1\nline2", directory=str(self.base))
            for bad_a in ('Fix "USSEP" & calc.exe', "%TEMP%", "line1\nline2"):
                with self.assertRaises(mm.ModelGuardError) as cb: mm._process(["C:/bin/tool.cmd", bad_a], prompt="", directory=str(self.base))
                ae("UNSAFE_CMD_ARGUMENT", cb.exception.reason)
        pe = next(x for x in pc if x[0] == "p")
        ae((["C:/bin/tool.cmd", "--flag"], pe[2], True), (pe[1], pe[3], ("in", b"line1\nline2") in pc))
        # Unclosed <think> / reasoning_content-only -> REASONING_TRUNCATED; max_tokens>=2048 + 400 retry+cache
        ent = jl('{"id":"vllm","protocol":"openai","base_url":"http://127.0.0.1:8000/v1","models":["qwen3-32b"],"cpu_only":true}')
        oai = lambda c, **m: {"choices": [{"message": {"content": c, **m}}]}
        for fn in (lambda: mm._lenient_json('<think>{"ok": true}'), lambda: mm.call_provider(ent, "hi", http_post=lambda *a, **k: oai("", reasoning_content="plan"))):
            with ar(ValueError, "REASONING_TRUNCATED"): fn()
        mm._NO_THINK_KW.clear()
        sp = []
        def h400(u, payload, timeout):
            sp.append(dict(payload))
            if "chat_template_kwargs" in payload: raise ValueError("HTTP model response status 400")
            return oai('{"ok": true}')
        r_h1, r_h2 = mm.call_provider(ent, "hi", http_post=h400), mm.call_provider(ent, "hi", http_post=h400)
        # PAID_API_BLOCKED + deadline + _CIRCUIT + _pick_agy_model + URL-identity fallback + T5-3 zero-cloud 8 keys
        with self.assertRaises(mm.ModelGuardError) as cp: mm._take_paid_call({"paid_calls_per_day": 0})
        r_dl = mm.run("triage", "hi", deadline_monotonic=time.monotonic() - 1.0)
        mm._CIRCUIT[("provider:vllm", "qwen3-32b")] = time.monotonic() + 60.0
        lst_c = jl('{"backends":[{"name":"provider:vllm","status":"AVAILABLE","billing":"local","models":["qwen3-32b"]}],"jobs":{"triage":[{"backend":"provider:vllm"}]}}')
        lst_c["backends"][0]["provider_config"] = ent
        r_ci = mm.run("triage", "hi", backend="provider:vllm", model="qwen3-32b", listing=lst_c, settings=ns)["error"]
        mm._CIRCUIT.clear()
        lst_pi = jl('{"backends":[{"name":"harness:pi","status":"AVAILABLE","billing":"local","models":["local-basalt/m1"]}],"jobs":{"triage":[{"backend":"harness:pi"}]}}')
        lst_pi["backends"][0]["harness_config"] = mm._PI_HARNESS
        with _MPM(mm, _pi_providers=lambda *_a: jl('{"local-basalt":{"baseUrl":"http://127.0.0.1:8001/v1","api":"openai-completions","models":[{"id":"m1"}]}}'),
                  skyrim_live=lambda: False, _resolve_cli_executable=lambda *_a: None), po(hl, "vram_fence_active", False):
            r_fb = mm.run("triage", "hi", backend="harness:pi", model="local-basalt/m1", listing=lst_pi, settings=ns, http_post=lambda *a, **k: oai('{"via": "http"}'))
        lst_z = jl('{"backends":[{"name":"claude-cli","status":"UNAVAILABLE","reason":"NOT_INSTALLED","models":[]},'
                   '{"name":"provider:ollama","status":"AVAILABLE","billing":"local","models":["qwen3:8b"],'
                   '"provider_config":{"id":"ollama","protocol":"ollama","base_url":"http://127.0.0.1:11434","models":["qwen3:8b"],"cpu_only":true}}],'
                   '"jobs":{"triage":[{"backend":"claude-cli"},{"backend":"provider:ollama","model":"qwen3:8b"}]}}')
        r_loc = mm.run("triage", "hi", listing=lst_z, settings=ns, http_post=lambda u, payload, timeout: jl('{"message":{"content":"{\\"ok\\": true}"}}'))
        r_non = mm.run("triage", "hi", listing=jl('{"backends":[],"jobs":{"triage":[]}}'), settings=ns)
        keys = set("ok status backend job model answer seconds error".split())
        ae(({"ok": True}, {"ok": True}, {"ok": True}, (3, True, True, False, False), "gemini-4-neon-medium", "PAID_API_BLOCKED",
            (False, "TIMEOUT"), "CIRCUIT_OPEN", (True, "provider:local-basalt", {"via": "http"}), (True, "provider:ollama", keys, False, keys)), (
            mm._lenient_json('<think>x</think>{"ok": true}'), r_h1, r_h2,
            (len(sp), sp[0]["max_tokens"] >= 2048, "chat_template_kwargs" in sp[0], "chat_template_kwargs" in sp[1], "chat_template_kwargs" in sp[2]),
            mm._pick_agy_model("gemini-5-neon-medium", ["gemini-4-neon-medium", "gemini-4-carbon-high"]),
            cp.exception.status, (r_dl["ok"], r_dl["error"]), r_ci, (r_fb["ok"], r_fb["backend"], r_fb["answer"]),
            (r_loc["ok"], r_loc["backend"], set(r_loc), r_non["ok"], set(r_non))))

    def test_t54_t55_polysemy_workers1_allow_gpu_and_3tier_vision_provenance(self):
        dec, asks, cache = rjson(ROOT / "config/decisions.json")["topics"], [], {}
        items30 = [{"en": f"测试{i}后字"} for i in range(30)]
        with po(s1, "ask", se=lambda t, st, *, choices=None, **k: (asks.append((t, st["char"], choices)), {"choice": "b"})[1]):
            r1 = mt.resolve_cht_polysemy_batch(items30, cache=cache)
            r2 = mt.resolve_cht_polysemy_batch(items30, cache=cache)
        # workers=1 default on single-slot local GPU translate
        prof, used_w, rtpe = self.base / "prof", [], mt.ThreadPoolExecutor
        md(prof)
        sc = _NS(gaps=jl('[{"text":"Iron Lantern","class":"EN","mod":"M","surface":"plugin_text","record":"MISC","subrecord":"FULL","plugin":"M.esp","parsed":0}]'),
                 parsed=jl('[{"record":{"localized":false}}]'), winners={}, harvested={})
        lst_l = jl('{"backends":[{"name":"provider:ollama","status":"AVAILABLE","billing":"local","models":["q"]}],"jobs":{"translate":[{"backend":"provider:ollama","model":"q"}]}}')
        with po(mt, "ThreadPoolExecutor", se=lambda mw=None, *a, **k: (used_w.append(mw), rtpe(mw, *a, **k))[1]):
            mt.translate_profile(_NS(profile_dir=prof, game=self.base, catalogue=self.base / "c.json"), scan=sc, listing=lst_l,
                                 runner=lambda *a, **k: {"ok": True, "status": "OK", "answer": {"Iron Lantern": "鐵燈籠"}},
                                 official_loader=lambda *a: jl('{"entries":{},"ambiguous":{},"sources":[]}'), report=lambda *_: None)
        # allow_gpu=False default vs allow_gpu=True + _port_pid fast-path vs mock netstat
        env, hc = {"MODOPS_SYSTEMONE_URLS": "http://127.0.0.1:7005"}, lambda u: jl('{"status":"ready","model":"gpu-s1","device":"cuda"}')
        gnode = lambda **k: next(n for n in s1.discover_systemone_nodes(env=env, port_probe=lambda p: p == 7005, http_get=hc, **k) if n["id"] == "systemone:7005")["ready"]
        n_def = gnode()
        with po(hl, "vram_fence_active", False): n_ok = gnode(allow_gpu=True)
        with po(hl, "vram_fence_active", True): n_blk = gnode(allow_gpu=True)
        with pn(s1.os, "name", "nt"), po(w32, "tcp_listening_pids", {9931: {4242}}), pn(w32, "_LAST_TCP_OK", True): pp1 = s1._port_pid(9931)
        with po(s1, "run_hidden", _NS(stdout="  TCP    127.0.0.1:9931    0.0.0.0:0    LISTENING    7777\n")): pp2 = s1._port_pid(9931)
        # T5-5 3-tier vision provenance + solo piccolo-vl zero-cloud authority vs post-failure downgrade
        img, ch = put(self.base / "shot.png", b"\x89PNG\r\n\x1a\n" + b"\0" * 120), {"ok": "OK", "broken": "BROKEN"}
        self.addCleanup(mv.reset_tripped_backends)
        jg = lambda lst, **kw: mv.judge(img, "Q?", ch, "ok", listing=lst, **kw)
        with po(mv, "_llm_result", jl('{"ok":true,"answer":{"choice":"ok","confidence":0.95,"reason":"good"}}')):
            vc = jg({"backends": [{"name": "agy", "status": "AVAILABLE", "models": [mv.VISION_AGY_MODEL]}], "jobs": {"vision": [{"backend": "agy"}]}})
        with po(mm, "skyrim_live", False), po(hl, "vram_fence_active", False):
            vl = jg(jl('{"backends":[{"name":"provider:ollama","status":"AVAILABLE","models":["qwen3-vl"],'
                       '"provider_config":{"id":"ollama","protocol":"ollama","base_url":"http://127.0.0.1:11434","models":["qwen3-vl"],"cpu_only":false}}],'
                       '"jobs":{"vision":[{"backend":"provider:ollama","model":"qwen3-vl"}]}}'),
                    http_post=lambda u, payload, timeout: jl('{"message":{"content":"{\\"choice\\":\\"ok\\",\\"confidence\\":0.95,\\"reason\\":\\"good\\"}"}}'))
        fs1 = _NS(state=lambda: "ready", evaluate=lambda *a, **k: jl('{"answer":{"choice":"broken","confidence":0.92,"probabilities":{"ok":0.08,"broken":0.92}}}'))
        with po(s1, "systemone_client", fs1):
            vs = jg(jl('{"backends":[{"name":"claude-cli","status":"UNAVAILABLE","reason":"NOT_INSTALLED"},{"name":"piccolo-vl","status":"AVAILABLE"}],'
                       '"jobs":{"vision":[{"backend":"claude-cli"},{"backend":"piccolo-vl"}]}}'))
        agy_p = {"backends": [{"name": "agy", "status": "AVAILABLE", "models": [mv.VISION_AGY_MODEL]}, {"name": "piccolo-vl", "status": "AVAILABLE"}],
                 "jobs": jl('{"vision":[{"backend":"agy"},{"backend":"piccolo-vl"}]}')}
        with po(mv, "_llm_result", se=ValueError("bad")), po(s1, "systemone_client", fs1): vp = jg(agy_p)
        vd = jg(jl('{"backends":[],"jobs":{"vision":[]}}'))
        ae(((True, 0.85, "default", False), (25, 25, "cht_polysemy", "后", True, r1), [1], (False, True, False), (4242, 7777),
            *jl('[["PASS","VLM_GPU","cloud_vlm"],["PASS","VLM_GPU","local_vlm"],["FAIL","VLM_SMALL_CPU","local_vlm"],["UNVERIFIED","VISION_SMALL_MODEL_ALONE","VLM_SMALL_CPU"],["UNVERIFIED","DETERMINISTIC_ONLY","deterministic_cv"]]')), (
            (dec["cht_polysemy"]["on"], dec["cht_polysemy"]["threshold"], dec["cht_polysemy"]["doubt"], dec["picture_ok"]["on"]),
            (len(asks), len(r1), asks[0][0], asks[0][1], set(asks[0][2]) <= set("abcd"), r2), used_w, (n_def, n_ok, n_blk), (pp1, pp2),
            *([x[k] for k in ks] for x, ks in ((vc, ("status", "provenance", "provenance_tier")), (vl, ("status", "provenance", "provenance_tier")),
              (vs, ("status", "provenance", "provenance_tier")), (vp, ("status", "reason", "provenance")), (vd, ("status", "provenance", "provenance_tier"))))))

    def test_r2_s4_s5_s6_models_s1_translate_vision(self):
        ar, ns = self.assertRaisesRegex, self.base / "none.json"
        # S4A: _WindowsKillJob fast-exit, _pick_agy_model ranking, _paid_limit fail-closed, _find drive-relative
        closed = []
        with pn(mm.os, "name", "nt"), po(mm, "_apis", (lambda *_: 99, lambda *_: 1, lambda *_: 0, lambda *_: 1, lambda *_: 1, lambda h: closed.append(h) or 1)):
            kj = mm._WindowsKillJob(_NS(_handle=1, poll=lambda: 0))
        # S4B: yaml_subset_guard, _harness_entries, _provider_entries, _lenient_json, Ollama reasoning truncation + non-poisoning 400
        mm.yaml_subset_guard(jl('["providers:","  p:","    models:","      - id: a","        name: x","      - id: b","        name: y"]'))
        for bad_y in jl('[["\\"a\\": 1","\'a\': 2"],["x: 1 # \\t"],["- id: a","  id: b"]]'):
            with self.assertRaises(mm.ModelGuardError): mm.yaml_subset_guard(bad_y)
        he = mm._harness_entries(jl('{"harnesses":[{"name":"a","argv":"bad"},{"name":"b","executable":"tool.exe","argv":["other.exe"]},{"name":"c","executable":"cmd.exe."}]}'))
        with po(hl, "vram_fence_active", True), po(mm, "skyrim_live", False):
            pe = mm._provider_entries(jl('{"providers":[{"id":"l","protocol":"openai","base_url":"http://127.0.0.1:8080/v1","models":["m"],"max_tokens":4096,"enable_thinking":true}]}'))[0]
        mm._NO_THINK_KW.clear()
        oll_e = jl('{"id":"ol","protocol":"ollama","base_url":"http://127.0.0.1:11434","models":["qwen3:8b"],"cpu_only":true}')
        with ar(ValueError, "REASONING_TRUNCATED"):
            mm.call_provider(oll_e, "hi", http_post=lambda *a, **k: jl('{"message":{"content":"{bad","thinking":"x"},"done_reason":"length"}'))
        with self.assertRaises(ValueError):
            mm.call_provider(oll_e, "hi", http_post=lambda *a, **k: (_ for _ in ()).throw(ValueError("HTTP model response status 400")))
        # S5A: _CIRCUIT skips tripped backend to local fallback; harness -flag injection + LOCAL_PORT_CLOSED on {root}
        mm._CIRCUIT[("claude-cli", "opus")] = time.monotonic() + 60.0
        lst_sk = jl('{"backends":[{"name":"claude-cli","status":"AVAILABLE","billing":"subscription","models":["opus"]},'
                    '{"name":"provider:ollama","status":"AVAILABLE","billing":"local","models":["q"],'
                    '"provider_config":{"id":"ollama","protocol":"ollama","base_url":"http://127.0.0.1:11434","models":["q"],"cpu_only":true}}],'
                    '"jobs":{"triage":[{"backend":"claude-cli","model":"opus"},{"backend":"provider:ollama","model":"q"}]}}')
        r_sk = mm.run("triage", "hi", listing=lst_sk, settings=ns, http_post=lambda *a, **k: jl('{"message":{"content":"{\\"ok\\": true}"}}'))
        mm._CIRCUIT.clear()
        lst_h = jl('{"backends":[{"name":"harness:h","status":"AVAILABLE","billing":"local","models":["ollama/m"],'
                   '"harness_config":{"executable":"tool.exe","argv":["tool.exe","{root}","{id}"],"tool_isolation":"documented_no_tools","context_disabled":true}}],"jobs":{"triage":[{"backend":"harness:h"}]}}')
        mm._LIVE_ENGINES.clear()
        r_inj = mm.run("triage", "hi", backend="harness:h", model="ollama/--evil", listing=lst_h, settings=ns, runner=lambda *a, **k: {})
        r_cls = mm.run("triage", "hi", backend="harness:h", model="ollama/m", listing=lst_h, settings=ns, runner=lambda *a, **k: {})
        # S6A: decide/ensure GPU block + stale timer + polysemy non-starvation/120-char slice + _is_local_be billing
        with po(hl, "vram_fence_active", False), po(s1, "run_hidden", _NS(stdout="")):
            e_gpu = s1.ensure_decision_server("nemotron-decision", port_probe=lambda _p: True, http_get=lambda _u: jl('{"status":"ready","device":"cpu","n_gpu_layers":32}'))
        tkill, t1, t2, sl_seen = [], _NS(cancel=lambda: None), _NS(cancel=lambda: None), []
        with s1._LOCK: s1._TIMERS["nemotron-decision"] = t2
        with po(s1, "terminate_tree", tkill.append): s1._stop("nemotron-decision", t1)
        with s1._LOCK: s1._TIMERS.pop("nemotron-decision", None)
        with po(s1, "ask", se=lambda t, st, **k: (sl_seen.append(st["text"]), {"choice": "a"})[1]):
            mt.resolve_cht_polysemy_batch([{"en": f"Iron Sword {i}"} for i in range(26)] + [{"en": ("甲" * 200) + "后" + ("乙" * 200)}])
        loc_paid = mt._is_local_be(jl('{"backends":[{"name":"provider:openai","billing":"paid"}]}'), "provider:openai")
        # S6B: _provenance + LATER_RESERVE_S continue + VISION_SMALL_MODEL_ALONE ignores self-retry + picture_ok exception
        img, ch = put(self.base / "shot2.png", b"\x89PNG\r\n\x1a\n" + b"\0" * 120), {"ok": "OK", "broken": "BROKEN"}
        self.addCleanup(mv.reset_tripped_backends)
        p_rem = mv._provenance("provider:ext", jl('{"billing":"http","provider_config":{"base_url":"https://api.example.com/v1"}}'))
        p_cpu = mv._provenance("provider:loc", jl('{"billing":"local","cpu_only":true}'))
        clk = iter([0.0, 42.0, 43.0])
        fs1_ok = _NS(state=lambda: "ready", evaluate=lambda *a, **k: jl('{"answer":{"choice":"ok","confidence":0.95,"probabilities":{"ok":0.95,"broken":0.05}}}'))
        with po(mv.time, "monotonic", se=lambda: next(clk, 43.0)), po(s1, "ask", se=RuntimeError("boom")), po(s1, "systemone_client", fs1_ok):
            v_cont = mv.judge(img, "Q?", ch, "ok", listing={"backends": [{"name": "agy", "status": "AVAILABLE", "models": [mv.VISION_AGY_MODEL]}, {"name": "piccolo-vl", "status": "AVAILABLE"}],
                                                            "jobs": jl('{"vision":[{"backend":"agy"},{"backend":"piccolo-vl"}]}')})
        seq_s1 = [ValueError("bad"), jl('{"answer":{"choice":"broken","confidence":0.93,"probabilities":{"ok":0.07,"broken":0.93}}}')]
        def ev_seq(*a, **k):
            if isinstance(v := seq_s1.pop(0), Exception): raise v
            return v
        with po(s1, "ask", None), po(s1, "systemone_client", _NS(state=lambda: "ready", evaluate=ev_seq)):
            v_self = mv.judge(img, "Q?", ch, "ok", listing=jl('{"backends":[{"name":"claude-cli","status":"UNAVAILABLE","reason":"NOT_INSTALLED"},{"name":"piccolo-vl","status":"AVAILABLE"}],"jobs":{"vision":[{"backend":"claude-cli"},{"backend":"piccolo-vl"}]}}'))
        ae(((None, [99]), "gemini-hydrogen-medium", [0, 0, 0, 0], None, ["UNSAFE_TOOLS"] * 3,
            ("UNAVAILABLE", "GPU_RESERVED_SKYRIM_LIVE", 4096, True), {"note": "<think>hi</think>"}, set(),
            (True, "provider:ollama"), ("INVALID_MODEL_SELECTOR", "LOCAL_PORT_CLOSED"), (False, "GPU_NOT_ALLOWED"), [], (1, True, True), False,
            (("VLM_GPU", "cloud_vlm"), ("VLM_SMALL_CPU", "local_vlm")), ("PASS", "piccolo-vl"), "FAIL"), (
            (kj.handle, closed), mm._pick_agy_model("gemini-5-neon-medium", ["gemini-4-carbon-low", "gemini-hydrogen-medium"]),
            [mm._paid_limit({"paid_calls_per_day": x}) for x in (None, -1, "5", True)], mm._find("C:tool.exe"),
            [x["status"] for x in he], (pe["status"], pe["reason"], pe["provider_config"]["max_tokens"], pe["provider_config"]["enable_thinking"]),
            mm._lenient_json('{"note": "<think>hi</think>"}'), mm._NO_THINK_KW,
            (r_sk["ok"], r_sk["backend"]), (r_inj["error"], r_cls["error"]),
            (e_gpu["ok"], e_gpu["reason"]), tkill, (len(sl_seen), "后" in sl_seen[0], len(sl_seen[0]) <= 120), loc_paid,
            (p_rem, p_cpu), (v_cont["status"], v_cont["backend"]), v_self["status"]))

    def test_r3_all_14_review_fixes(self):
        ns, m, k0 = self.base / "none.json", 1 << 20, lambda *_: None
        # S1: pdh_pid_vram_mib default adapter_luid=None, dxgi_adapter_memory_detail 1st GPU, probe_terminate_access
        def fcc(p, idx, *args):
            if idx == 12:
                if args[0] > 0: return -1
                args[1]._obj.value = 11
            elif idx == 10:
                d = args[0]._obj
                d.vendor, d.device, d.vram, d.shared, d.flags, d.luid.low, d.luid.high = 0x10DE, 1, 32768 * m, 16384 * m, 0, 1, 0x2222
            elif idx == 0: args[1]._obj.value = 22
            elif idx == 14: args[2]._obj[0], args[2]._obj[1] = 30000 * m, 4000 * m
            return 0
        term_hit = []
        with pn(w32, "_nt", lambda: True):
            with po(w32, "_pdh_collect", [[("pid_101_luid_0x0_0x1_phys_0", 4096 * m)], [("pid_101_luid_0x0_0x1_phys_0", 128 * m)]]): p_def = w32.pdh_pid_vram_mib({101})
            with _MPM(w32, _a1=lambda *_: lambda _i, out: (setattr(out._obj, "value", 1), 0)[1], _com=lambda p, s, *_t: (lambda _p, *a: fcc(_p, s, *a)), _com_release=k0): dx1 = w32.dxgi_adapter_memory_detail()
            with _MPM(w32, _k32=lambda: "k", _open_proc=lambda *_: 5, _ctime=lambda *_: 100, _close=k0, apis=lambda *_: (lambda *_: term_hit.append(1), lambda *_: 0)): pr_ok = w32.probe_terminate_access(12, 100)
            with _MPM(w32, _k32=lambda: "k", _open_proc=k0, process_create_time_100ns=lambda *_: 100), po(w32.ctypes, "get_last_error", 5): pr_ad = w32.probe_terminate_access(12, 100)
        # S2A: _extract_port(None) + UCRT raw_cmdline framing / embedded "" rejection
        exe, sp_args = str(put(self.base / "llama-server.exe", b"MZ")), []
        for rc in (f'x" serve " {self.base}\\evil.py', f'{exe} ""--port 9999'):
            with _MPM(hl, _tasklist_csv=lambda: "", skyrim_live=lambda: False), _MPM(mm, _port_open=lambda _p: False, _spawn_detached=lambda a, **k: sp_args.append(a) or _NS(pid=1)):
                hl._resume_cmdline_engine({"id": "llama", "executable": exe, "argv": [exe, "--port", "9999"], "raw_cmdline": rc}, timeout=1.0)
        # S2B: resume_llm_servers pend (started=False, decay, None probe, per-LUID) + mid-wait skyrim_live latch & orphan kill
        mk_e = lambda eid, v, luid=None: {**jl('{"kind":"cmdline","port":9100,"pre_ws_ram_mib":100,"pre_commit_mib":100}'), "id": eid, "pre_vram_mib": v, **({"adapter_luid": luid} if luid else {})}
        def run_res(engs, fvs, r_res):
            wjson(hl.basalt_resume_path(), {"schema": hl.V2_SCHEMA, "stopped_at": time.time(), "engines": engs})
            it_f, it_r = iter(fvs), iter(r_res)
            with _MPM(hl, skyrim_live=lambda: False, global_vram_free_mib=lambda _l=None: tuple(next(it_f)), _resume_cmdline_engine=lambda _e, _t=30: next(it_r), _dxgi_free_mib=lambda: 10000), po(w32, "global_memory_mib", (64000, 64000)):
                return hl.resume_llm_servers(timeout=2, env={"MODOPS_NO_MODEL_CONFIG": "0"})
        rs_ns = run_res([mk_e("a", 8000), mk_e("b", 8000)], [[10000, True]] * 4, jl('[{"ok":true,"id":"a","started":false},{"ok":true,"id":"b","started":true}]'))
        rs_dk = run_res([mk_e(k, 5000) for k in "abc"], jl('[[18000,true],[18000,true],[13000,true],[13000,true],[8000,true],[8000,true]]'), [{"ok": True, "id": k, "started": True} for k in "abc"])
        rs_nn = run_res([mk_e("a", 8000), mk_e("b", 8000)], jl('[[10000,true],[null,false],[10000,true]]'), jl('[{"ok":true,"id":"a","started":true}]'))
        rs_lu = run_res([mk_e("a", 8000, [0, 1]), mk_e("b", 8000, [0, 2])], [[10000, True]] * 4, jl('[{"ok":true,"id":"a","started":true},{"ok":true,"id":"b","started":true}]'))
        sl_it, killed_o = iter([False, True, False]), []
        with _MPM(hl, _tasklist_csv=lambda: "", skyrim_live=lambda: next(sl_it, False), terminate_tree=lambda p, timeout=10: killed_o.append(p)), \
             _MPM(mm, _port_open=lambda _p: False, _spawn_detached=lambda a, **k: _NS(pid=555, kill=lambda: killed_o.append(555))):
            r_lat = hl._resume_cmdline_engine({"id": "llama", "executable": exe, "argv": [exe, "--port", "9999"], "port": 9999}, timeout=2.0)
        # S3: disallowed process never signaled/killed; elevated child probe_terminate_access -> ELEVATED_LLM_VRAM_LOCKED + rollback; 3d v2 manifest merge
        sig_dis, term_dis, term_el, py_e = [], [], [], str(put(self.base / "python.exe", b"MZ"))
        with _ho_env(py_e, fv=(2000, True), sv=(5000, {701: 100}), tree={701: 100}, cmd=lambda _p: {"argv": [py_e, "-c", "evil"], "cmdline": f"{py_e} -c evil"}), \
             _MPM(w32, send_tree_wm_close=lambda ps: sig_dis.append(ps) or 0, send_ctrl_break=lambda p: sig_dis.append(p) or False,
                  terminate_and_wait=lambda p, *a: term_dis.append(p) or "TERMINATED", probe_terminate_access=lambda *a: "OK", process_create_time_100ns=lambda _p: 100):
            with self.assertRaisesRegex(hl.HostLockError, "VRAM_HANDOFF_INCOMPLETE"): hl.handoff_all_gpu_engines(jl('[{"id":"py","pid":701}]'), timeout_s=0.1)
        with _ho_env(exe, fv=(2000, True), sv=(5000, {801: 100, 802: 100}), tree={801: 100, 802: 100}, cmd=lambda p: {"argv": [exe] if p == 801 else [], "cmdline": exe if p == 801 else ""}), \
             _MPM(w32, terminate_and_wait=lambda p, *a: term_el.append(p) or "TERMINATED", probe_terminate_access=lambda p, *a: "ACCESS_DENIED" if p == 802 else "OK",
                  process_create_time_100ns=lambda _p: 100), po(hl, "resume_llm_servers", {"ok": True}):
            with self.assertRaisesRegex(hl.HostLockError, "ELEVATED_LLM_VRAM_LOCKED"): hl.handoff_all_gpu_engines(jl('[{"id":"llama","pid":801}]'), timeout_s=0.1)
        wjson(hl.basalt_resume_path(), {"schema": hl.V2_SCHEMA, "stopped_at": time.time() - 3 * 86400, "engines": jl('[{"id":"old","kind":"cmdline"}]')})
        hl._write_v2_manifest(jl('[{"id":"new","kind":"cmdline"}]'), [1], 8000)
        mrg_ids = [e["id"] for e in rjson(hl.basalt_resume_path())["engines"]]
        # S4B: _omp_provider_urls rejects odd indent, quoted/spaced key, duplicate provider, anchors
        omp_bad = [mm._omp_provider_urls(put(self.base / f"m{i}.yml", y)) for i, y in enumerate(jl(
            '["providers:\\n  p:\\n   nested:\\n    baseUrl: http://127.0.0.1:8001/v1\\n","providers:\\n  p:\\n    \\"baseUrl\\": http://127.0.0.1:8001/v1\\n",'
            '"providers:\\n  p:\\n    baseUrl: http://127.0.0.1:8001/v1\\n  p:\\n    baseUrl: http://127.0.0.1:8002/v1\\n","providers:\\n  p: &a\\n    baseUrl: http://127.0.0.1:8001/v1\\n"]'))]
        omp_ok = mm._omp_provider_urls(put(self.base / "mok.yml", "providers:\n  p:\n    baseUrl: http://127.0.0.1:8001/v1\n"))
        # S5A: all-resting zero recursion + harness fallback blocks + _CIRCUIT on _pi_providers + detect() custom-port Pi ranking
        det_c, http_fb = [], []
        lst_r = jl('{"backends":[{"name":"claude-cli","status":"AVAILABLE","billing":"subscription","models":["opus"]}],"jobs":{"triage":[{"backend":"claude-cli","model":"opus"}]}}')
        with _MPM(mm, _resting=lambda _k: "QUOTA_EXHAUSTED", detect=lambda **k: det_c.append(1) or lst_r): r_rec = mm.run("triage", "hi", listing=lst_r, settings=ns)
        lst_ch = jl('{"backends":[{"name":"harness:c","status":"AVAILABLE","billing":"local","models":["local-basalt/m1"],"harness_config":{"executable":"c.exe","argv":["c.exe","{model}"],"tool_isolation":"documented_no_tools","context_disabled":true}}],"jobs":{"triage":[{"backend":"harness:c"}]}}')
        pi_prov = jl('{"local-basalt":{"baseUrl":"http://127.0.0.1:8001/v1","api":"openai-completions","models":[{"id":"m1"}]}}')
        lst_pi = jl('{"backends":[{"name":"harness:pi","status":"AVAILABLE","billing":"local","models":["local-basalt/m1"]}],"jobs":{"triage":[{"backend":"harness:pi"}]}}')
        lst_pi["backends"][0]["harness_config"] = mm._PI_HARNESS
        hp = lambda *a, **k: http_fb.append(1) or {}
        run_h = lambda be, lst: mm.run("triage", "hi", backend=be, model="local-basalt/m1", listing=lst, settings=ns, http_post=hp)
        with _MPM(mm, _pi_providers=lambda *_a: pi_prov, skyrim_live=lambda: False, _resolve_cli_executable=k0):
            r_ch = run_h("harness:c", lst_ch)
            mm._CIRCUIT[("provider:local-basalt", "m1")] = time.monotonic() + 60.0
            r_pcr = run_h("harness:pi", lst_pi)
            mm._CIRCUIT.clear()
        with _MPM(mm, _pi_providers=lambda *_a: pi_prov, skyrim_live=lambda: False, _resolve_cli_executable=lambda *_a: "pi.exe",
                  _pi_isolate=lambda *a: (_ for _ in ()).throw(mm.ModelGuardError("UNAVAILABLE", "ISO_BLK"))):
            r_iso = run_h("harness:pi", lst_pi)
        with _MPM(mm, _pi_providers=lambda *_a: jl('{"cust":{"baseUrl":"http://127.0.0.1:9123/v1","models":[{"id":"m1","input":["text"]}]}}'),
                  _resolve_cli_executable=lambda b, e, c=None: "pi.exe" if e == "pi" else None, _find=k0, skyrim_live=lambda: False,
                  probe_local_models=lambda u, *a, **k: ["q"] if "11434" in u else []):
            det_pi = next(r for r in mm.detect(settings=ns, port_probe=lambda p: p in (9123, 11434), model_catalog=[])["backends"] if r["name"] == "pi")
        mm._LIVE_ENGINES.clear()
        # S6A1: _is_cpu_health unreadable cmdline, default 3-node decide GPU block, stop_decision_server timer+None pid, ensure NOT_LOCAL & pre_pid, decide preferred extra node
        q1, tk_s1, e_ord = jl('{"q":{"type":"noul","criteria":["yes","no"]}}'), [], []
        with pn(s1.os, "name", "nt"), _MPM(s1, _port_pid=lambda _p: 444, _pid_cmd=lambda _p: (hl, "")): cpu_unr = s1._is_cpu_health("http://127.0.0.1:7001", {"status": "ok"})
        with _MPM(s1, discover_systemone_nodes=lambda **k: jl('[{"id":"nemotron-decision","port":7001,"base_url":"http://127.0.0.1:7001","model":"n","cpu_only":false,"supports_vision":false,"reachable":true,"ready":false}]'),
                  _open_url=lambda _u: False), po(mm, "_port_open", lambda _p: _p == 7001): d_gpu = s1.decide({"x": 1}, q1, auto_start=False)
        with s1._LOCK: s1._TIMERS["nemotron-decision"], s1._OWNED["nemotron-decision"] = _NS(cancel=k0), ("http://127.0.0.1:7001", None)
        with _MPM(s1, _port_pid=lambda _p: 999, _is_s1_pid=lambda _p: False, terminate_tree=tk_s1.append): st_unx = s1.stop_decision_server("nemotron-decision")
        with po(s1, "_all_s1_nodes", [("rem", "http://10.0.0.5:7005", "m", False)]):
            e_nl = s1.ensure_decision_server("rem", starter=lambda *a: (_ for _ in ()).throw(AssertionError("ran")))
        with _MPM(s1, _port_pid=lambda _p: 888, _is_cpu_health=lambda *a: False, terminate_tree=tk_s1.append, _start=k0), \
             po(mm, "_port_open", True), po(mm, "_launch_argv", ["srv.exe"]), po(mm, "_http_json", se=[OSError("loading"), {"status": "ok"}]):
            e_pre = s1.ensure_decision_server("nemotron-decision")
        with _MPM(s1, discover_systemone_nodes=lambda **k: jl(
                '[{"id":"nemotron-decision","port":7001,"base_url":"http://127.0.0.1:7001","model":"n","cpu_only":true,"supports_vision":false,"reachable":true,"ready":true},'
                '{"id":"piccolo-vl","port":7002,"base_url":"http://127.0.0.1:7002","model":"p","cpu_only":true,"supports_vision":true,"reachable":false,"ready":false},'
                '{"id":"systemone","port":7003,"base_url":"http://127.0.0.1:7003","model":"s","cpu_only":true,"supports_vision":true,"reachable":false,"ready":false},'
                '{"id":"systemone:7009","port":7009,"base_url":"http://127.0.0.1:7009","model":"ex","cpu_only":true,"supports_vision":false,"reachable":false,"ready":false}]'),
                  ensure_decision_server=lambda tid, **k: jl('{"ok":true,"url":"http://127.0.0.1:7009","model":"ex","started":true}'), _keep=k0), \
             po(mm, "_http_json", se=lambda u, **k: e_ord.append(u) or jl('{"model":"ex","answers":{"q":{"type":"noul","noul":0.1}}}')):
            s1.decide({"x": 1}, q1, prefer="systemone:7009", env={"MODOPS_SYSTEMONE_URLS": "http://127.0.0.1:7009"}, http_post=mm._http_json)
        # S6A2: stale long-book segment never reassembled into completed book
        md(prof := self.base / "prof_bk")
        btxt = ("Alpha tale of Skyrim. " * 220) + "[pagebreak]" + ("Beta tale of Riften. " * 220)
        sg_b = mt._split_long_book(btxt)["segments"]
        wjson(prof / mt.STATE_FILE, {"schema": mt.SCHEMA, "learned": {sg_b[0]: "天際省的第一段故事。", sg_b[1]: "bad \u3042"}, "rejected": {}, "batches": []})
        sc_b = _NS(gaps=[{**jl('{"class":"EN","mod":"M","surface":"plugin_text","record":"BOOK","subrecord":"DESC","plugin":"M.esp","parsed":0}'), "text": btxt}],
                   parsed=jl('[{"record":{"localized":false}}]'), winners={}, harvested={})
        mt.translate_profile(_NS(profile_dir=prof, game=self.base, catalogue=self.base / "c.json"), scan=sc_b,
                             listing=jl('{"backends":[],"jobs":{"translate":[]}}'), official_loader=lambda *a: jl('{"entries":{},"ambiguous":{},"sources":[]}'), report=k0)
        st_b = rjson(prof / mt.STATE_FILE)["learned"]
        # S6B: non-AVAILABLE strong row QUOTA_EXHAUSTED / CIRCUIT_OPEN downgrades solo piccolo-vl FAIL to UNVERIFIED
        img, ch = put(self.base / "shot3.png", b"\x89PNG\r\n\x1a\n" + b"\0" * 120), jl('{"ok":"OK","broken":"BROKEN"}')
        self.addCleanup(mv.reset_tripped_backends)
        fs1_f = _NS(state=lambda: "ready", evaluate=lambda *a, **k: jl('{"answer":{"choice":"broken","confidence":0.94,"probabilities":{"ok":0.06,"broken":0.94}}}'))
        with po(s1, "ask", None), po(s1, "systemone_client", fs1_f):
            vq, vc = [mv.judge(img, "Q?", ch, "ok", listing=jl('{"backends":[{"name":"claude-cli","status":"UNAVAILABLE","reason":"' + r + '"},{"name":"piccolo-vl","status":"AVAILABLE"}],"jobs":{"vision":[{"backend":"claude-cli"},{"backend":"piccolo-vl"}]}}')) for r in ("QUOTA_EXHAUSTED", "CIRCUIT_OPEN")]
        ae(jl('[[4096,128],32768,["OK",[],"ACCESS_DENIED"],[null,[true,true]],[true,true,[false,"INSUFFICIENT_VRAM"],true,[false,"RESUME_GATED",[555]]],'
              '[[],[],[],["new","old"]],[[{},{},{},{}],{"p":"http://127.0.0.1:8001/v1"}],'
              '[[false,"QUOTA_EXHAUSTED",[]],[false,"NO_DIRECT_SAFE_EXECUTABLE"],[false,"ISO_BLK"],[false,"NO_DIRECT_SAFE_EXECUTABLE"],[],["cust/m1"]],'
              '[false,false,["UNEXPECTED_PROCESS",[]],[false,"NOT_LOCAL"],[false,"GPU_NOT_ALLOWED"],["http://127.0.0.1:7009/v1/systemone"]],'
              '[false,true],[["UNVERIFIED","VISION_SMALL_MODEL_ALONE"],["UNVERIFIED","VISION_SMALL_MODEL_ALONE"]]]'),
           [list(p_def[101]), dx1["dedicated_mib"], [pr_ok, term_hit, pr_ad], [hl._extract_port(None), [isinstance(a, list) for a in sp_args]],
            [rs_ns["ok"], rs_dk["ok"], [rs_nn["ok"], rs_nn["reason"]], rs_lu["ok"], [r_lat["ok"], r_lat["reason"], killed_o]],
            [sig_dis, term_dis, term_el, mrg_ids], [omp_bad, omp_ok],
            [[r_rec["ok"], r_rec["error"], det_c], [r_ch["ok"], r_ch["error"]], [r_iso["ok"], r_iso["error"]], [r_pcr["ok"], r_pcr["error"]], http_fb, det_pi["models"]],
            [cpu_unr, d_gpu["ok"], [st_unx["reason"], tk_s1], [e_nl["ok"], e_nl["reason"]], [e_pre["ok"], e_pre["reason"]], e_ord],
            [btxt in st_b, sg_b[0] in st_b], [[v["status"], v["reason"]] for v in (vq, vc)]])

    def test_r4_final_6_review_fixes(self):
        ns, k0, exe = self.base / "none.json", lambda *_: None, str(put(self.base / "llama-server.exe", b"MZ"))
        # S2B: no double-decay of pd/pv after failed admission + WEIGHTS_EVICTED rejects started=False no-op
        mk_e = lambda eid, v: {**jl('{"kind":"cmdline","port":9100,"pre_ws_ram_mib":100,"pre_commit_mib":100}'), "id": eid, "pre_vram_mib": v}
        wjson(hl.basalt_resume_path(), {"schema": hl.V2_SCHEMA, "stopped_at": time.time(), "engines": [mk_e("e1", 10000), mk_e("e2", 12000), mk_e("e3", 13000)]})
        f_it, r_it = iter(jl('[[20000,true],[19000,true],[14000,true],[14000,true]]')), iter(jl('[{"ok":true,"id":"e1","started":true}]'))
        with _MPM(hl, skyrim_live=lambda: False, global_vram_free_mib=lambda _l=None: tuple(next(f_it)), _resume_cmdline_engine=lambda _e, _t=30: next(r_it), _dxgi_free_mib=lambda: 20000), po(w32, "global_memory_mib", (64000, 64000)):
            r_dd = hl.resume_llm_servers(timeout=2, env={"MODOPS_NO_MODEL_CONFIG": "0"})
        wjson(hl.basalt_resume_path(), {"schema": hl.V2_SCHEMA, "stopped_at": time.time(), "engines": jl('[{"id":"ol","kind":"cmdline","port":11434,"stop_mode":"WEIGHTS_EVICTED"}]')})
        with _MPM(hl, skyrim_live=lambda: False, _restore_evicted_engine=lambda _e, _t=30: jl('{"ok":false,"id":"ol","reason":"RELOAD_FAILED:OSError"}'),
                  _resume_cmdline_engine=lambda _e, _t=30: jl('{"ok":true,"id":"ol","started":false}'), _dxgi_free_mib=lambda: 20000):
            r_ev = hl.resume_llm_servers(timeout=2, env={"MODOPS_NO_MODEL_CONFIG": "0"})
        ev_kept = hl.basalt_resume_path().is_file()
        # S3: PID-reuse TOCTOU never kills new_ct/victim + orphaned grandchild still terminated + tree[pid]=None preserves orig_ct
        seen_r, seen_o = [], []
        with _ho_env(exe, fv=[(2000, True), (9000, True)], sv=(5000, {901: None, 902: 200}), tree={901: 999, 904: 999},
                     cmd=lambda p: {"argv": [exe], "cmdline": exe, "create_time_100ns": 100 if p == 901 else 200}), \
             _MPM(w32, process_create_time_100ns=lambda _p: 999, terminate_and_wait=lambda p, ct, _t=10000: seen_r.append((p, ct)) or "TERMINATED"):
            hl.handoff_all_gpu_engines(jl('[{"id":"llama","pid":901}]'), timeout_s=0.1)
        with _ho_env(exe, fv=[(2000, True), (9000, True)], sv=(5000, {901: 100, 902: 200, 903: 300}), tree={901: 100},
                     cmd=lambda p: {"argv": [exe], "cmdline": exe, "create_time_100ns": 100}), \
             _MPM(w32, process_create_time_100ns=lambda _p: 100 if not seen_o else None, terminate_and_wait=lambda p, ct, _t=10000: seen_o.append((p, ct)) or "TERMINATED"):
            hl.handoff_all_gpu_engines(jl('[{"id":"llama","pid":901}]'), timeout_s=0.1)
        hl.basalt_resume_path().unlink(missing_ok=True)
        # S4B: nested model baseUrl, reverse-order taint, multiline continuation, escape + per-model _gpu_guard in _harness_row
        y_bad = [mm._omp_provider_urls(put(self.base / f"r4_{i}.yml", y)) for i, y in enumerate(jl(
            '["providers:\\n  s-local:\\n    baseUrl: http://127.0.0.1:8000/v1\\n    models:\\n      - id: m1\\n        baseUrl: https://api.openai.com/v1\\n",'
            '"providers:\\n  s-local:\\n    models:\\n      - id: m1\\n        baseUrl: https://api.openai.com/v1\\n    baseUrl: http://127.0.0.1:8000/v1\\n",'
            '"providers:\\n  s-local:\\n    baseUrl: http://127.0.0.1:8000\\n      x@evil.com/v1\\n",'
            '"providers:\\n  s-local:\\n    baseUrl: \\"http://127.0.0.1:8000\\\\x40evil\\"\\n",'
            '"providers:\\n  s-local:\\n    baseUrl: http://127.0.0.1:8000/v1\\n    models:\\n    - baseUrl: https://api.openai.com/v1\\n",'
            '"providers:\\n  s-local:\\n    baseUrl: http://127.0.0.1:8000/v1\\n    models:\\n      - - baseUrl: https://api.openai.com/v1\\n",'
            '"providers:\\n  s-local:\\n    baseUrl: http://127.0.0.1:8000/v1\\n    models:\\n      - \\"base\\\\x55rl\\": https://api.openai.com/v1\\n",'
            '"providers:\\n  s-local:\\n    baseUrl: http://127.0.0.1:8000/v1\\n  s-local:\\n    api: openai-completions\\n",'
            '"providers:\\n  s-local:\\n    baseUrl: http://127.0.0.1:8000/v1\\n    baseUrl: http://127.0.0.1:9000/v1\\n",'
            '"providers:\\n  s-local:\\n    baseUrl: http://127.0.0.1:8000/v1\\nproviders:\\n  s-local:\\n    api: openai-completions\\n",'
            '"providers:\\n  s-local:\\n    baseUrl: http://127.0.0.1:8000/v1 # note\\u2028other: 1\\n    models:\\n      - baseUrl: https://api.openai.com/v1\\n",'
            '"providers:\\n  s-local:\\n    baseUrl: http://127.0.0.1:8000\\u2028a@evil.com:80/v1\\n",'
            '"providers:\\n  s-local:\\n    baseUrl: http://127.0.0.1:8000/v1\\n    models:\\n      -   !!str baseUrl: https://api.openai.com/v1\\n",'
            '"providers:\\n  s-local:\\n    baseUrl: http://127.0.0.1:8000/v1\\n    models:\\n      -   &a baseUrl: https://api.openai.com/v1\\n",'
            '"providers:\\n  s-local:\\n    baseUrl: http://127.0.0.1:8000/v1\\n\\"prov\\\\x69ders\\":\\n  s-local:\\n    baseUrl: https://api.openai.com/v1\\n"]'))]
        y_ok = mm._omp_provider_urls(put(self.base / "r4_ok.yml", "providers:\n  s-local:\n    baseUrl: http://127.0.0.1:8000/v1\n    models:\n      - baseUrl: http://127.0.0.1:8000/v1\n        id: m1\n"))
        with _MPM(mm, _pi_providers=dict, _resolve_cli_executable=lambda *a: "pi.exe", skyrim_live=lambda: True):
            h_a = mm._harness_row("pi", {"cpu_only_models": ["sys/nem"]}, raw=[], local_ids=["sys/nem", "gpu/big"], ask=False, light=True, profile_dir=None, up=lambda _p: True)["models"]
            h_b = mm._harness_row("pi", {"cpu_only_models": ["sys/nem"]}, raw=[], local_ids=["gpu/big", "sys/nem"], ask=False, light=True, profile_dir=None, up=lambda _p: True)["models"]
        # S5A: PI_FALLBACK prepends over stale UNAVAILABLE provider row; _REST_S retry preserves req_thinking w/o redundant detect; custom runner never poisons _CIRCUIT
        pi_v = jl('{"vllm":{"baseUrl":"http://127.0.0.1:9199/v1","api":"openai-completions","models":[{"id":"m1"}]}}')
        lst_sh = jl('{"backends":[{"name":"provider:vllm","status":"UNAVAILABLE","reason":"LOCAL_PORT_CLOSED","billing":"http","models":[]},{"name":"harness:pi","status":"AVAILABLE","billing":"local","models":["vllm/m1"]}],"jobs":{"triage":[{"backend":"harness:pi"}]}}')
        lst_sh["backends"][1]["harness_config"] = mm._PI_HARNESS
        with _MPM(mm, _pi_providers=lambda: pi_v, skyrim_live=lambda: False, _resolve_cli_executable=k0):
            r_sh = mm.run("triage", "hi", backend="harness:pi", model="vllm/m1", listing=lst_sh, settings=ns,
                          http_post=lambda u, **k: jl('{"choices":[{"message":{"content":"{\\"ok\\":true}"}}]}'))
            mm._CIRCUIT.clear()
            mm.run("triage", "hi", backend="harness:pi", model="vllm/m1", listing=lst_sh, settings=ns,
                   runner=lambda *a, **k: jl('{"status":"ERROR","reason":"FAIL","stdout":"","stderr":""}'),
                   http_post=lambda u, **k: (_ for _ in ()).throw(mm.ModelGuardError("UNAVAILABLE", "RATE_LIMITED")))
            cir_clean = not mm._CIRCUIT
        lst_th = jl('{"backends":[{"name":"codex-cli","status":"AVAILABLE","billing":"subscription","models":["m"]},{"name":"claude-cli","status":"AVAILABLE","billing":"subscription","models":["opus"]}],"jobs":{"triage":[{"backend":"codex-cli","thinking":"minimal"},{"backend":"claude-cli"}]}}')
        det_h, seq_r = [], iter([{"status": "ERROR", "reason": "NONZERO_EXIT", "stdout": b"", "stderr": b"usage limit"}, {"status": "OK", "reason": "", "stdout": b'{"ok":true}', "stderr": b""}])
        with mock.patch.dict(os.environ, {"MODOPS_NO_MODEL_CONFIG": "0"}), _MPM(mm, _spr=lambda: self.base / "spr", _resolve_cli_executable=lambda b, e, c=None: e + ".exe",
                  _process=lambda *a, **k: next(seq_r), detect=lambda **k: det_h.append(1) or lst_th):
            r_th = mm.run("triage", "hi", listing=lst_th, settings=ns)
        # S6A2: _queue_plan marks stale long-book segment when left is not None + go_model_translation skips nothing_new when rejected > 0
        md(prof := self.base / "prof_r4")
        btxt = ("Alpha tale of Skyrim. " * 220) + "[pagebreak]" + ("Beta tale of Riften. " * 220)
        sg = mt._split_long_book(btxt)["segments"]
        mt.tr.save_dictionary(prof / mt.LEARNED_FILE, {sg[0]: "天際省的第一段故事。", sg[1]: "這是視頻說明。"})
        sc = _NS(gaps=[{**jl('{"class":"EN","mod":"M","surface":"plugin_text","record":"BOOK","subrecord":"DESC","plugin":"M.esp","parsed":0}'), "text": btxt}],
                 parsed=jl('[{"record":{"localized":false}}]'), winners={}, harvested={})
        qp = mt._queue_plan(_NS(profile_dir=prof, game=self.base, catalogue=self.base / "c.json"), prof, scan=sc, official_loader=lambda *a: jl('{"entries":{},"ambiguous":{},"sources":[]}'), live=True)
        md(prof / "modops-translate")
        wjson(prof / "modops-translate/modops-translate-todo.json", {"rejected": [{"text": "X", "class": "EN", "mod": "M", "context": {"surface": "plugin_text"}}], "mods": []})
        wjson(prof / "modops-translate/modops-translate-harvest.json", {"entries": {}})
        with po(mt, "translate_profile", jl('{"status":"PARTIAL","attempted_batches":0,"accepted_strings":0,"rejected":1,"remaining_strings":1,"breaker":null,"calls":0}')), \
             po(mt, "_queue_current_rules", "r1"):
            mt.go_model_translation(_NS(profile_dir=prof, game=self.base), state_dir=prof, refill=lambda: {})
        nn_absent = "nothing_new" not in mt._read_state(prof)
        ae(jl('[[true,false,false],[false,"RELOAD_FAILED:OSError",true],[[902,200],[901,100]],[true,true],[[{},{},{},{},{},{},{},{},{},{},{},{},{},{},{}],{"s-local":"http://127.0.0.1:8000/v1"}],'
              '[["sys/nem"],["sys/nem"]],[[true,"provider:vllm"],true,[true,"claude-cli",[]]],[true,true]]'),
           [[r["ok"] for r in r_dd["engines"]], [r_ev["ok"], r_ev["reason"], ev_kept], [list(x) for x in seen_r],
            [(903, 300) in seen_o, (904, 999) not in seen_r], [y_bad, y_ok], [h_a, h_b],
            [[r_sh["ok"], r_sh["backend"]], cir_clean, [r_th["ok"], r_th["backend"], det_h]], [sg[1] in qp["stale"], nn_absent]])

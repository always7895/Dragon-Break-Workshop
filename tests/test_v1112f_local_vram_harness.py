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
def _ho_env(exe, *, fv=(10000, True), sv=(6000, {601: 100}), tree=None, pp=None, cwd=(None, {}), tw="TERMINATED", cmd=None):
    fv_fn = (lambda _l=None, it=iter(fv): next(it)) if isinstance(fv, list) else (lambda _l=None: fv)
    tw_fn = (lambda *a, it=iter(tw): next(it)) if isinstance(tw, list) else (lambda *a: tw)
    with _MPM(hl, global_vram_free_mib=fv_fn, _subtree_vram_mib=lambda _p, _l=None: sv), \
         _MPM(w32, process_memory_mib=lambda _p: (1500, 2500), _toolhelp_ppid_map=lambda: pp or {},
              process_tree_pids=lambda p: tree or {p: 100}, send_tree_wm_close=lambda _ps: 0, send_ctrl_break=lambda _p: False,
              process_cmdline_and_times=cmd or (lambda _p: {"argv": [exe], "cmdline": exe}),
              win32_proc_cwd_env=lambda _p, _a=(): cwd, parent_pid_verified=lambda _p: None, terminate_and_wait=tw_fn):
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
                                  (um, 6000, (24000, 30000), (19904, True)), (dg, None, None, (30000, False))):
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
        u64 = lambda v: struct.pack("<Q", v)
        mem = {0x1020: u64(0x2000), 0x2038: u64(len(cb)), 0x2040: u64(0x3000), 0x2080: u64(0x4000), 0x23F0: u64(len(eb)), 0x3000: cb, 0x4000: eb}
        def frpm(_h, a, buf, n, got):
            d = mem.get(a, b"")[:n]
            buf[:len(d)], got._obj.value = d, len(d)
            return bool(d)
        with _MPM(w32, _with_proc=lambda p, a, fn, d=None: fn("k32", 99), _a1=lambda *_a: frpm,
                  _ntq=lambda *_a: lambda _h, _c, b, _s, _r: (setattr(ctypes.cast(b, ctypes.POINTER(w32._PBI)).contents, "peb", 0x1000), 0)[1]):
            peb_r = w32.win32_proc_cwd_env(1234, ("OLLAMA_HOST", "CUDA_VISIBLE_DEVICES"))
        bat, sb = put(self.base / "Start-Engine.bat", "@echo off\n"), []
        rb_ = hl._spawn_verified_bat(bat, env={"COMSPEC": r"C:\Windows\System32\cmd.exe"}, spawner=lambda a, **k: sb.append((a, k)) or _NS(pid=1))
        with po(hl, "stop_llm_servers", [11]), po(hl, "restore_gpu_engines", {"ok": True}):
            cli_r = (hl._main(["handoff-gpu"]), hl._main(["restore-gpu"]))
        ae((("D:\\LLM\\Run", {"OLLAMA_HOST": "127.0.0.1:11434", "CUDA_VISIBLE_DEVICES": "0"}),
            True, r'"C:\Windows\System32\cmd.exe" /d /s /c ""' + str(bat) + '""', r"C:\Windows\System32\cmd.exe",
            "UNSAFE_BAT_LAUNCHER", "UNSAFE_BAT_LAUNCHER", (0, 0)), (
            peb_r, rb_["ok"], sb[0][0], sb[0][1]["executable"],
            hl._spawn_verified_bat(r"\\evil\share\x.bat")["reason"], hl._spawn_verified_bat(put(self.base / "x.exe", b"MZ"))["reason"], cli_r))


class T52ToT55UniversalModelsAndVisionTests(unittest.TestCase):
    def setUp(self):
        td = _TD(prefix="dbw-v1112f-m-")
        self.addCleanup(td.cleanup)
        self.base = Path(td.name)

    def test_t52_t53_presets_cmd_think_circuit_deadline_fallback_and_zero_cloud(self):
        p, ar, ns = rjson(ROOT / "config/model-presets.json"), self.assertRaisesRegex, self.base / "none.json"
        at(set("ollama lm-studio llamacpp vllm basalt koboldcpp".split()) <= set(p["engine_lifecycle"])
           and "obs64.exe" in p["runner_denylist_cf"] and "ollama.exe" in p["runner_arg_markers"]
           and set("pi claude-cli codex-cli opencode aider generic-cli generic-http".split()) <= set(p["harness_descriptors"])
           and "PI_CODING_AGENT_DIR" not in mm._safe_environment())
        # .cmd stdin-only + clean cwd + PI_CODING_AGENT_DIR
        pc = []
        fp = _NS(stdin=_NS(write=lambda b: pc.append(("in", b)), close=lambda: None),
                 stdout=_NS(read=lambda n: b""), stderr=_NS(read=lambda n: b""), poll=lambda: 0, returncode=0, _handle=0, kill=lambda: None, wait=lambda **k: 0)
        with pn(mm.os, "name", "nt"), po(mm, "_unwrap", None), \
             po(mm.subprocess, "Popen", se=lambda a, **k: pc.append(("p", a, k["cwd"], k["env"].get("PI_CODING_AGENT_DIR"))) or fp), \
             po(mm, "_WindowsKillJob", se=lambda _: _NS(child_process_count=lambda: 0, active_processes=lambda: 0, terminate=lambda: None, close=lambda: None)):
            mm._process(["C:/bin/tool.cmd", "--flag", "line1\nline2"], prompt="", directory=str(self.base))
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
        with po(mv, "_llm_result", se=ValueError("bad")), po(s1, "systemone_client", fs1):
            vp = jg({"backends": [{"name": "agy", "status": "AVAILABLE", "models": [mv.VISION_AGY_MODEL]}, {"name": "piccolo-vl", "status": "AVAILABLE"}],
                     "jobs": {"vision": [{"backend": "agy"}, {"backend": "piccolo-vl"}]}})
        vd = jg(jl('{"backends":[],"jobs":{"vision":[]}}'))
        ae(((True, 0.85, "default", False), (25, 25, "cht_polysemy", "后", True, r1), [1], (False, True, False), (4242, 7777),
            *jl('[["PASS","VLM_GPU","cloud_vlm"],["PASS","VLM_GPU","local_vlm"],["FAIL","VLM_SMALL_CPU","local_vlm"],["UNVERIFIED","VISION_SMALL_MODEL_ALONE","VLM_SMALL_CPU"],["UNVERIFIED","DETERMINISTIC_ONLY","deterministic_cv"]]')), (
            (dec["cht_polysemy"]["on"], dec["cht_polysemy"]["threshold"], dec["cht_polysemy"]["doubt"], dec["picture_ok"]["on"]),
            (len(asks), len(r1), asks[0][0], asks[0][1], set(asks[0][2]) <= set("abcd"), r2), used_w, (n_def, n_ok, n_blk), (pp1, pp2),
            *([x[k] for k in ks] for x, ks in ((vc, ("status", "provenance", "provenance_tier")), (vl, ("status", "provenance", "provenance_tier")),
              (vs, ("status", "provenance", "provenance_tier")), (vp, ("status", "reason", "provenance")), (vd, ("status", "provenance", "provenance_tier"))))))

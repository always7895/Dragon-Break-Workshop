from __future__ import annotations

import ast
import json
import os
import re
import unittest
from unittest import mock

from fixture import ROOT

import fixture
import modops_hardware as hw
import modops_models as models
import modops_refocus as refocus
import modops_size as size

AGENTS_BUDGET_BYTES = 320
_COMP_NODES = (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)

def _read(rel):
    return (ROOT / rel).read_text("utf-8")

def _arg_names(args):
    names = {a.arg for a in (*args.posonlyargs, *args.args, *args.kwonlyargs)}
    if args.vararg:
        names.add(args.vararg.arg)
    if args.kwarg:
        names.add(args.kwarg.arg)
    return names

def _target_names(node):
    if isinstance(node, ast.Name):
        return [(node.id, node.lineno)]
    if isinstance(node, (ast.Tuple, ast.List)):
        return [item for elt in node.elts for item in _target_names(elt)]
    if isinstance(node, ast.Starred):
        return _target_names(node.value)
    return []

def _analyze_scope(body_nodes, bound_init, *, report_dead, fn_name=""):
    bound, assigned, loaded, nonlocal_or_global, dead = set(bound_init), {}, set(), set(), []

    def visit_target(tgt, *, record=True):
        if isinstance(tgt, ast.Name):
            bound.add(tgt.id)
            if record and not tgt.id.startswith("_"):
                assigned.setdefault(tgt.id, tgt.lineno)
        elif isinstance(tgt, (ast.Tuple, ast.List)):
            for elt in tgt.elts:
                visit_target(elt, record=record)
        elif isinstance(tgt, ast.Starred):
            visit_target(tgt.value, record=record)
        elif isinstance(tgt, ast.Subscript):
            visit(tgt.value)
            visit(tgt.slice)
        elif isinstance(tgt, ast.Attribute):
            visit(tgt.value)

    def visit(node):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            bound.add(node.name)
            for dec in node.decorator_list:
                visit(dec)
            for d in (*node.args.defaults, *(x for x in node.args.kw_defaults if x is not None)):
                visit(d)
            for ann in (node.returns, *(a.annotation for a in (*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs) if a.annotation)):
                if ann is not None:
                    visit(ann)
            child_free, child_dead = _analyze_scope(node.body, _arg_names(node.args), report_dead=True, fn_name=node.name)
            loaded.update(child_free)
            dead.extend(child_dead)
            return
        if isinstance(node, ast.ClassDef):
            bound.add(node.name)
            for expr in (*node.decorator_list, *node.bases, *(k.value for k in node.keywords)):
                visit(expr)
            child_free, child_dead = _analyze_scope(node.body, set(), report_dead=False)
            loaded.update(child_free)
            dead.extend(child_dead)
            return
        if isinstance(node, ast.Lambda):
            for d in (*node.args.defaults, *(x for x in node.args.kw_defaults if x is not None)):
                visit(d)
            child_free, child_dead = _analyze_scope([node.body], _arg_names(node.args), report_dead=False)
            loaded.update(child_free)
            dead.extend(child_dead)
            return
        if isinstance(node, _COMP_NODES):
            comp_bound = set()
            comp_loaded = set()
            for idx, gen in enumerate(node.generators):
                iter_free, iter_dead = _analyze_scope([gen.iter], comp_bound if idx else set(), report_dead=False)
                (comp_loaded if idx else loaded).update(iter_free)
                dead.extend(iter_dead)
                comp_bound.update(name for name, _ in _target_names(gen.target))
                for cond in gen.ifs:
                    c_free, c_dead = _analyze_scope([cond], comp_bound, report_dead=False)
                    comp_loaded.update(c_free)
                    dead.extend(c_dead)
            elts = [node.key, node.value] if isinstance(node, ast.DictComp) else [node.elt]
            e_free, e_dead = _analyze_scope(elts, comp_bound, report_dead=False)
            comp_loaded.update(e_free)
            dead.extend(e_dead)
            loaded.update(comp_loaded - comp_bound)
            return
        if isinstance(node, (ast.Global, ast.Nonlocal)):
            nonlocal_or_global.update(node.names)
            return
        if isinstance(node, ast.Assign):
            visit(node.value)
            for tgt in node.targets:
                visit_target(tgt)
            return
        if isinstance(node, ast.AugAssign):
            visit(node.value)
            if isinstance(node.target, ast.Name):
                loaded.add(node.target.id)
                bound.add(node.target.id)
            else:
                visit_target(node.target, record=False)
            return
        if isinstance(node, ast.AnnAssign):
            if node.annotation:
                visit(node.annotation)
            if node.value:
                visit(node.value)
                visit_target(node.target)
            return
        if isinstance(node, ast.NamedExpr):
            visit(node.value)
            visit_target(node.target, record=False)
            return
        if isinstance(node, ast.Name):
            if isinstance(node.ctx, ast.Load):
                loaded.add(node.id)
            elif isinstance(node.ctx, ast.Store):
                bound.add(node.id)
            return
        for child in ast.iter_child_nodes(node):
            visit(child)

    for stmt in body_nodes:
        visit(stmt)
    if report_dead:
        for name, line in sorted(assigned.items(), key=lambda kv: kv[1]):
            if name not in loaded and name not in nonlocal_or_global:
                dead.append((fn_name, name, line))
    return loaded - (bound - nonlocal_or_global), dead

def _unused_locals(tree):
    _, dead = _analyze_scope(getattr(tree, "body", [tree]), set(), report_dead=False)
    return dead

class DocEnforcementTests(unittest.TestCase):
    def test_runtime_hardware_smoke_and_focus_parity(self):
        readme = _read("README.md")
        runtime = fixture.modops.RUNTIME
        for rel in ("README.md", "docs/CHANGELOG.md", "tools/qa_coc/README.md"):
            self.assertIn(runtime, _read(rel), rel)
        self.assertEqual(runtime, json.loads(_read("config/first-run-policy.json"))["runtime"])
        rows = re.findall(r"(?m)^\| ([^|]+) \| (\d+) GB \| ([^|]+) \| (\d+) GB \|$", readme)
        self.assertEqual(len(hw.SIZE_LADDER), len(rows))
        for (tier, ram, vram, disk), (lbl, r_s, v_s, d_s) in zip(hw.SIZE_LADDER, rows):
            self.assertEqual((ram, disk), (int(r_s), int(d_s)), lbl)
            if tier:
                self.assertEqual((str(tier), f"{vram} GB"), (lbl.strip(), v_s.strip()))
            else:
                self.assertIn("base list", lbl.lower())
        cat = json.loads(_read("config/modlist-catalog.json"))
        smoke_n = len(size.smoke_names(cat))
        self.assertEqual(0, size.SMOKE)
        self.assertEqual(smoke_n, len(json.loads(_read("config/smoke-tier.json"))["entries"]))
        self.assertIn(f"{smoke_n}-entry base list", readme)
        self.assertIn(f"{smoke_n} 個基本清單", readme)
        self.assertEqual(3, refocus.MAX_TRIES)
        self.assertTrue("three times" in readme and "3 次" in readme)

    def test_models_doc_matches_presets_and_rank(self):
        doc = _read("docs/MODELS.md")
        presets = json.loads(_read("config/model-presets.json"))
        self.assertEqual(["subscription", "local", "http", "paid"], sorted(models._RANK, key=models._RANK.get))
        cap = presets["paid_calls_per_day"]
        self.assertTrue(f"at most {cap} calls a day" in doc and f"每日上限 {cap} 次" in doc)
        first_tr = models.DEFAULT_ORDERS["translate"][0]
        self.assertEqual("claude-cli", first_tr["backend"])
        self.assertIn("opus", first_tr["model"].lower())
        self.assertIn("Claude Opus", doc)
        engines = {row[2] for row in presets["local_engines"]}
        for name in ("Ollama", "LM Studio", "llama.cpp", "vLLM", "Jan"):
            self.assertIn(name, engines)
            self.assertIn(name, doc)
        self.assertTrue(all(isinstance(v, list) and len(v) == 3 and v[2] for v in presets["harnesses_out"].values()))

    def test_scale_guide_matches_tier_policy_and_safe_promote(self):
        doc = _read("docs/SCALE-4000-GUIDE.md")
        pol = json.loads(_read("config/tier-expansion.json"))
        self.assertIn(f"{max(pol['verified_tiers']):,}", doc)
        self.assertIn(str(pol["max_tier_step"]), doc)
        for t in pol["staged_targets"]:
            self.assertIn(str(t), doc)
        for rel in ("README.md", "docs/SCALE-4000-GUIDE.md", "docs/MODELS.md", "AGENTS.md"):
            for m in re.finditer(r"tier-expand[^\n`]*--promote[^\n`]*", _read(rel)):
                self.assertIn("--size", m.group(0), f"{rel}: {m.group(0)}")

    def test_launcher_service_local_settings_changelog_and_assets_parity(self):
        readme = _read("README.md")
        prog = _read("tools/launcher/Program.cs")
        svc = _read("tools/launcher/Service.cs")
        ex_doc = json.loads(_read("config/local-settings.example.json"))
        notes = ex_doc["_notes"]
        for flag in ("--install-service", "--service"):
            self.assertTrue(flag in readme and flag in prog, flag)
        for tok in ('"request"', '"stop"', '"runner.log"', '"run-"', '".exit"'):
            self.assertIn(tok, svc)
        self.assertEqual({"profile": "ModOps-Main", "wait_seconds": 900}, ex_doc["service"])
        self.assertTrue('Profile = "ModOps-Main"' in svc and "WaitSeconds = 900" in svc)
        self.assertTrue("DueSeconds = 300" in svc and "five minutes" in readme and "5 分鐘" in readme)
        su = _read("tools/modops_selfupdate.py")
        self.assertTrue("def defender_hit(" in su and "Windows Defender" in readme)
        self.assertTrue("def starts(" in su and "def undo(" in su and "trial-launch" in readme)
        self.assertIn("ModOps-Backups", notes["backup_dir"])
        self.assertIn("ModOps-Tools", notes["tools_dir"])
        self.assertIn("downloads", notes["downloads_dir"])
        self.assertIn(fixture.modops.DOWNLOAD_CACHE_NAME, notes["download_cache_dir"])
        self.assertIn("off", fixture.modops.CACHE_DISABLED)
        self.assertIn("Skyrim Special Edition", notes["ini_dir"])
        self.assertIn("DragonBreak\\runner", notes["service.queue"])
        self.assertIn("true (default)", notes["service_autostart"])
        cap = json.loads(_read("config/model-presets.json"))["paid_calls_per_day"]
        self.assertIn(f"Default {cap}", notes["models.paid_calls_per_day"])
        for job in models.DEFAULT_ORDERS:
            self.assertIn(job, notes["models.jobs"], job)
        self.assertTrue((ROOT / "uninstall.cmd").is_file() and "uninstall.cmd" in readme)
        changelog = _read("docs/CHANGELOG.md")
        self.assertRegex(changelog, r"(?m)^## \d+\.\d+\.\d+\b")
        ui = _read("tools/launcher/UI.cs")
        self.assertTrue("Add a mod" in changelog and '"Add a mod"' in ui)
        self.assertTrue((ROOT / "tools/qa_coc/build.ps1").is_file())
        for rel in ("README.md", "LICENSE-THIRD-PARTY.md", "docs/CHANGELOG.md", "docs/MODELS.md",
                    "docs/SCALE-4000-GUIDE.md", "tools/qa_coc/README.md"):
            text = _read(rel)
            targets = re.findall(r"(?:!?\[[^\]]*\]\(|src=\")([^)#\"]+)", text)
            for tgt in targets:
                if tgt.startswith(("http://", "https://", "mailto:")):
                    continue
                resolved = (ROOT / rel).parent.joinpath(tgt).resolve()
                self.assertTrue(resolved.is_file() and resolved.stat().st_size > 0, f"{rel} -> {tgt}")

    def test_ci_workflow_steps_agent_budget_and_ast_unused_locals(self):
        agents = _read("AGENTS.md")
        self.assertLessEqual((ROOT / "AGENTS.md").stat().st_size, AGENTS_BUDGET_BYTES)
        self.assertIn("hash-verified", agents)
        for forbidden in (".pi", "GEMINI.md", "SKILL.md", "RULES.md"):
            self.assertFalse((ROOT / forbidden).exists(), forbidden)
        ci = _read(".github/workflows/ci.yml")
        push_branches = re.search(r"(?m)^\s*branches:\s*\[([^\]]+)\]", ci)
        self.assertIsNotNone(push_branches)
        self.assertIn("develop/**", push_branches.group(1))
        self.assertIn("main", push_branches.group(1))
        for step in ("python -B -m py_compile", "PYTHONDONTWRITEBYTECODE='1'", "run_parallel.py", "Invoke-Expression"):
            self.assertIn(step, ci, step)
        # CE-LIVE-8 lexical scope & comprehension accuracy tests
        self.assertEqual([("outer", "x", 2)], _unused_locals(ast.parse("def outer():\n    x = 123\n    def inner(x): return x\n    return inner(1)\n")))
        self.assertEqual([], _unused_locals(ast.parse("def outer():\n    x = 123\n    def inner(): return x\n    return inner()\n")))
        self.assertEqual([], _unused_locals(ast.parse("def comp():\n    return [1 for item in range(3)]\n")))
        self.assertEqual([], _unused_locals(ast.parse("def aug():\n    x = 1\n    x += 2\n    return x\n")))
        self.assertEqual([], _unused_locals(ast.parse("def sub():\n    new = {}\n    new[(h := next((idx for idx in range(3))))] = h\n    return new\n")))
        self.assertEqual([("f", "extras", 2)], _unused_locals(ast.parse("def f():\n    extras = [1, 2]\n    return 1\n")))
        self_tree = ast.parse((ROOT / "tests/test_doc_enforcement.py").read_text("utf-8"))
        self.assertEqual([], _unused_locals(self_tree))
        tool_dead = {
            p.name: hits
            for p in sorted((ROOT / "tools").glob("*.py"))
            if (hits := _unused_locals(ast.parse(p.read_text("utf-8-sig"))))
        }
        self.assertEqual({}, tool_dead)

    def test_twelve_prose_to_code_ci_gates(self):
        import inspect, modops_bootstrap as boot, modops_hostlock as hl, modops_owner_click as oc
        readme = _read("README.md")
        changelog = _read("docs/CHANGELOG.md")
        scale_doc = _read("docs/SCALE-4000-GUIDE.md")
        third_party = _read("LICENSE-THIRD-PARTY.md")
        tool_files = sorted((ROOT / "tools").glob("*.py"))
        tool_texts = {p.name: p.read_text("utf-8-sig") for p in tool_files}
        tool_trees = {name: ast.parse(txt, name) for name, txt in tool_texts.items()}
        cs_texts = {p.name: p.read_text("utf-8-sig") for p in sorted((ROOT / "tools/launcher").glob("*.cs"))}
        # 1. Nexus ToS s.11 download-endpoint AST/URL ban (str + bytes + dict params + launcher C#)
        bad_nx = re.compile(r"nexusmods\.com/Core/Libs|/download/file\b|generate_download_url|nmm=1", re.I)
        for name, tree in tool_trees.items():
            for node in ast.walk(tree):
                if isinstance(node, ast.Constant) and isinstance(node.value, (str, bytes)):
                    val = node.value if isinstance(node.value, str) else node.value.decode("latin-1")
                    self.assertIsNone(bad_nx.search(val), f"Nexus ToS s.11 endpoint in {name}:{node.lineno}")
                    if "download_link.json" in val:
                        self.assertEqual("modops_nexus_api.py", name)
                elif isinstance(node, ast.Dict):
                    for dk, dv in zip(node.keys, node.values):
                        if (isinstance(dk, ast.Constant) and dk.value == "nmm"
                                and isinstance(dv, ast.Constant) and str(dv.value) == "1"):
                            self.fail(f"Nexus nmm=1 dict param in {name}:{node.lineno}")
        for cname, ctxt in cs_texts.items():
            self.assertIsNone(bad_nx.search(ctxt), f"Nexus ToS s.11 endpoint in launcher/{cname}")
            self.assertNotIn("download_link.json", ctxt, cname)
        # 2. No-force-kill refusing local AI VRAM doc parity (signature + guard_play spare_refusing=True)
        self.assertIn("force-killing", readme.lower())
        sr_param = inspect.signature(hl.stop_llm_servers).parameters.get("spare_refusing")
        self.assertIsNotNone(sr_param)
        self.assertEqual(inspect.Parameter.KEYWORD_ONLY, sr_param.kind)
        gp_fn = next(n for n in ast.walk(tool_trees["modops_hostlock.py"])
                     if isinstance(n, ast.FunctionDef) and n.name == "guard_play")
        self.assertTrue(any(
            isinstance(c, ast.Call) and isinstance(c.func, ast.Name) and c.func.id == "stop_llm_servers"
            and any(kw.arg == "spare_refusing" and isinstance(kw.value, ast.Constant) and kw.value.value is True for kw in c.keywords)
            for c in ast.walk(gp_fn)
        ), "guard_play must call stop_llm_servers(spare_refusing=True)")
        # 3. %LOCALAPPDATA%\Programs\DragonBreak install path parity
        svc = cs_texts["Service.cs"]
        self.assertIn(r"%LOCALAPPDATA%\Programs\DragonBreak", changelog)
        self.assertTrue("LocalApplicationData" in svc and '"Programs"' in svc and '"DragonBreak"' in svc)
        # 4. Windows 10 1809, ARM64 refusal (non-vacuous baseline), +20 GB game-size constant parity
        self.assertEqual(17763, hw.MIN_WINDOWS_BUILD)
        self.assertIn("1809", readme)
        ok_pc = {
            "arm64": False, "build": 26100, "ram_gib": 64, "on_battery": False,
            "gpu": {"vram_bytes": 16 * hw.GIB, "vendor_id": 0x10DE, "device_id": 0x2684, "description": "RTX"},
            "display": {"width": 2560, "height": 1440, "refresh_hz": 144},
            "drives": [{"drive": "D:", "free_gib": 500, "ssd": True}],
        }
        scale_cfg = json.loads(_read("config/modlist-catalog.json"))["scale"]
        self.assertIsNone(hw.plan_pc(ok_pc, scale_cfg=scale_cfg)["refuse"])
        arm_ref = hw.plan_pc({**ok_pc, "arm64": True}, scale_cfg=scale_cfg)["refuse"]
        self.assertTrue(arm_ref and "arm" in str(arm_ref).lower(), arm_ref)
        old_ref = hw.plan_pc({**ok_pc, "build": hw.MIN_WINDOWS_BUILD - 1}, scale_cfg=scale_cfg)["refuse"]
        self.assertTrue(old_ref and str(hw.MIN_WINDOWS_BUILD - 1) in str(old_ref), old_ref)
        self.assertIn("ARM", readme)
        self.assertEqual(20, boot.GAME_GIB)
        self.assertIn("20 GB", readme)
        # 5. VERIFY_PASS constant & --dry-run / restore leaves saves-* parity
        self.assertTrue("VERIFY_PASS" in readme and '"VERIFY_PASS"' in tool_texts["modops.py"])
        self.assertTrue("--dry-run" in readme and "def go_dry_run(" in tool_texts["modops.py"])
        self.assertTrue("saves-" in readme and "saves-" in tool_texts["modops.py"])
        # 6. model-presets.json CLI argv/env lock-flag lint (exact lock flags & real JSON env parse)
        presets = json.loads(_read("config/model-presets.json"))
        exact_locks = {"--no-tools", "--available-tools=", "--pure", "--tools="}
        builtin_cli = {"claude-cli", "codex-cli", "agy", "omp"}
        for hname, cfg in presets["harnesses"].items():
            argv = cfg.get("argv")
            if hname in builtin_cli and argv is None:
                continue
            self.assertTrue(isinstance(argv, list) and bool(argv), f"harness {hname} missing non-empty list argv")
            argv_locked = any(a in exact_locks for a in argv) or any(
                argv[i : i + 2] == ["--tools", ""] for i in range(len(argv) - 1)
            )
            env_locked = False
            for ev in (cfg.get("env") or {}).values():
                if isinstance(ev, str):
                    try:
                        parsed = json.loads(re.sub(r"\{[a-z_]+\}", "{}", ev))
                    except ValueError:
                        parsed = None
                else:
                    parsed = ev
                if isinstance(parsed, dict) and parsed.get("tools") == {"*": False}:
                    env_locked = True
            self.assertTrue(argv_locked or env_locked, f"harness {hname} missing tool-lock flag in argv/env")
            unlocked = any(argv[i] == "--tools" and (i + 1 >= len(argv) or argv[i + 1] != "") for i in range(len(argv))) or any(
                a.startswith(("--tools=", "--available-tools=")) and a.split("=", 1)[1] != "" for a in argv
            )
            self.assertFalse(unlocked, f"harness {hname} contains non-empty tool-enable flag in argv")
        m_src = tool_texts["modops_models.py"]
        for tok in ("_CLAUDE_LOCK", "read-only", "mcpServers: {}", "def agy_isolation_canary("):
            self.assertIn(tok, m_src, tok)
        # 7. Click-page filename parity
        self.assertEqual("modops-nexus-click.html", oc.OWNER_CLICK_PAGE)
        self.assertIn("modops-nexus-click", scale_doc)
        self.assertIn("modops-nexus-click.html", tool_texts["modops.py"])
        # 8. LICENSE-THIRD-PARTY.md <-> tools/qa_coc/vcpkg.json & CMakeLists.txt dependency parity
        vcpkg = json.loads(_read("tools/qa_coc/vcpkg.json"))
        tp_low = third_party.lower()
        for dep in vcpkg["dependencies"]:
            dep_name = dep if isinstance(dep, str) else dep["name"]
            self.assertIn(dep_name.lower(), tp_low, dep_name)
        cmake = _read("tools/qa_coc/CMakeLists.txt")
        cm_ver = re.search(r"CommonLibSSE-NG\s+v(\d+\.\d+\.\d+)", cmake)
        self.assertIsNotNone(cm_ver)
        self.assertTrue("CommonLibSSE-NG" in third_party and cm_ver.group(1) in third_party)
        # 9. tools/qa_coc/build.ps1 negative lint (never launches Skyrim)
        build_ps1 = _read("tools/qa_coc/build.ps1")
        self.assertNotRegex(build_ps1, r"(?i)SkyrimSE\.exe|skse64_loader\.exe")
        # 10. config/local-settings.example.json all-22 _notes key parity (co-located parent+leaf check)
        ex_doc = json.loads(_read("config/local-settings.example.json"))
        ex_notes = ex_doc["_notes"]
        self.assertEqual(22, len(ex_notes))
        for top_k in ex_doc:
            if top_k != "_notes":
                self.assertTrue(any(k == top_k or k.startswith(top_k + ".") for k in ex_notes), top_k)
        src_files = list(tool_texts.values()) + list(cs_texts.values())
        for key in ex_notes:
            if key == "about":
                continue
            if "." in key:
                parent, leaf = key.split(".", 1)
                found = any(
                    (f'"{key}"' in s or f"'{key}'" in s)
                    or ((f'"{parent}"' in s or f"'{parent}'" in s) and (f'"{leaf}"' in s or f"'{leaf}'" in s))
                    for s in src_files
                )
            else:
                found = any(f'"{key}"' in s or f"'{key}'" in s for s in src_files)
            self.assertTrue(found, f"_notes key {key!r} has no reader in tools/ or launcher/")
        # 11. Zero windll/oledll/cdll everywhere + WinDLL/OleDLL restricted strictly to modops_win32.py
        bad_global = {"windll", "oledll", "cdll"}
        win_only = {"WinDLL", "OleDLL"}
        abi_hits = []
        for name, tree in tool_trees.items():
            for node in ast.walk(tree):
                if isinstance(node, ast.Attribute) and (node.attr in bad_global or (name != "modops_win32.py" and node.attr in win_only)):
                    abi_hits.append((name, node.lineno, node.attr))
                elif isinstance(node, ast.Name) and (node.id in bad_global or (name != "modops_win32.py" and node.id in win_only)):
                    abi_hits.append((name, node.lineno, node.id))
                elif isinstance(node, ast.ImportFrom):
                    for al in node.names:
                        if al.name in bad_global or (name != "modops_win32.py" and al.name in win_only):
                            abi_hits.append((name, node.lineno, al.name))
                elif (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "getattr"
                      and len(node.args) >= 2 and isinstance(node.args[1], ast.Constant) and isinstance(node.args[1].value, str)):
                    av = node.args[1].value
                    if av in bad_global or (name != "modops_win32.py" and av in win_only):
                        abi_hits.append((name, node.lineno, f"getattr:{av}"))
        self.assertEqual([], abi_hits)
        # 12. Path.resolve() / realpath() ban on mo2_root + derived MO2 dirs (with per-fn taint tracking)
        mo2_attrs = {"mo2_root", "mods_dir", "profiles_dir", "profile_dir", "downloads_dir", "overwrite_dir"}
        def _has_mo2_ref(expr, tainted):
            for sub in ast.walk(expr):
                if isinstance(sub, ast.Name) and (sub.id in mo2_attrs or sub.id in tainted):
                    return True
                if isinstance(sub, ast.Attribute) and sub.attr in mo2_attrs:
                    return True
                if isinstance(sub, ast.Constant) and sub.value in mo2_attrs:
                    return True
            return False
        def _scan_block(stmts, inherited):
            tainted = set(inherited)
            def _walk_taint(body):
                for st in body:
                    if isinstance(st, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                        continue
                    if isinstance(st, ast.Assign) and _has_mo2_ref(st.value, tainted):
                        for tgt in st.targets:
                            for nm, _ in _target_names(tgt):
                                tainted.add(nm)
                    elif isinstance(st, ast.AnnAssign) and st.value is not None and _has_mo2_ref(st.value, tainted):
                        for nm, _ in _target_names(st.target):
                            tainted.add(nm)
                    for sub in ast.walk(st):
                        if isinstance(sub, ast.NamedExpr) and _has_mo2_ref(sub.value, tainted):
                            for nm, _ in _target_names(sub.target):
                                tainted.add(nm)
                    for child in ast.iter_child_nodes(st):
                        if isinstance(child, ast.stmt):
                            _walk_taint([child])
            for _ in range(2):
                _walk_taint(stmts)
            hits = []
            for st in stmts:
                if isinstance(st, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    hits.extend(_scan_block(st.body, tainted - _arg_names(st.args)))
                    continue
                if isinstance(st, ast.ClassDef):
                    hits.extend(_scan_block(st.body, tainted))
                    continue
                for node in ast.walk(st):
                    if isinstance(node, ast.Call):
                        fn = node.func
                        is_attr = isinstance(fn, ast.Attribute) and fn.attr in ("resolve", "realpath")
                        is_name = isinstance(fn, ast.Name) and fn.id == "realpath"
                        if is_attr or is_name:
                            exprs = [*node.args, *(kw.value for kw in node.keywords)]
                            if is_attr:
                                exprs.append(fn.value)
                            if any(_has_mo2_ref(e, tainted) for e in exprs):
                                hits.append(node.lineno)
            return hits
        resolve_hits = [(name, lno) for name, tree in tool_trees.items() for lno in _scan_block(tree.body, set())]
        self.assertEqual([], resolve_hits)

class NexusHashBehaviorTests(fixture.FakeMO2, unittest.TestCase):
    def test_resolve_nexus_rejects_unverified_archive_and_writes_click_page(self):
        row = self.entry("VerifyHashMod", kind="nexus", modid=9201, fileid=9202, archive="verify-hash.zip", plugins=["VH.esp"])
        (self.ctx.downloads / "verify-hash.zip").write_bytes(b"tampered-bytes")
        with mock.patch.dict(os.environ, {"DBW_NO_OPEN_PAGES": "1"}), \
             mock.patch.object(fixture.modops, "nexus_hash_batch", return_value={}):
            with self.assertRaises(fixture.modops.ModopsError):
                fixture.modops.resolve_nexus(self.ctx, [row], wait_seconds=0, write_page=True)
        self.assertEqual({}, self.ctx.verified_nexus_md5)
        self.assertTrue((self.ctx.downloads / "modops-nexus-click.html").is_file())

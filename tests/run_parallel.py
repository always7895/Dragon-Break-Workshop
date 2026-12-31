"""Parallel unittest runner executing test_*.py modules across worker processes."""
from __future__ import annotations

import argparse
import ast
import builtins
import contextlib
import ctypes
from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import uuid

RAN_RE = re.compile(r"^Ran (\d+) tests? in ", re.M)
SKIPPED_RE = re.compile(r"^(?:OK|FAILED)\b[^\n]*\bskipped=(\d+)", re.M)
DEFAULT_MODULE_TIMEOUT = 300
SHARD_FILE_BYTES = 120 * 1024
SHARD_SIZE = 8
SHARD_MAX_CHUNKS = 12
BATCH_GROUPS = 48
SERIAL_MODULES = frozenset()
UNSHARDABLE_MODULES = frozenset((
    "test_smoke_models", "test_p8_v1_vision_route", "test_smoke_xedit_go",
    "test_loot_timeout", "test_property_invariants",
))
SHARD_HEAVY = frozenset((
    "test_smoke_install", "test_smoke_worldqa", "test_smoke_model_translate",
    "test_smoke_translate", "test_cht_v140_engine", "test_formal_invariants_proofs",
    "test_u1_master_pipeline_gates", "test_w20_go", "test_property_bug_regressions",
    "test_counterexamples_invariants", "test_w20_boot", "test_rc20_lease_prune_guards",
    "test_smoke_grass", "test_property_history_classes", "test_w20_systemone",
    "test_w20_tour", "test_f6_kill_resume", "test_t21_qa",
    "test_smoke_compat", "test_w20_release", "test_a19_crash_points",
    "test_v190_minimal_oauth_agent", "test_v1101_click_filter",
    "test_e9_done_report", "test_w21_pairs_flow", "test_action_qa",
    "test_smoke_models_zero_dependency", "test_smoke_launcher", "test_f2_critical_gates",
    "test_w20_x10", "test_doc_enforcement", "test_smoke_cht_fill_go", "test_m2_bootstrap_hw",
    "test_p3_conflict_patch", "test_capstone_go_gates", "test_property_regressions",
    "test_smoke_tune", "test_w20_lod", "test_qa_coc_fork",
))
CRITICAL_MODULES = frozenset((
    "test_smoke_service", "test_smoke_models_zero_dependency", "test_smoke_models",
    "test_smoke_reference_index", "test_e9_done_report",
    "test_property_invariants", "test_f14_native_session_expiry",
))
# Measured >= 40% idle (sleeps, child-process waits): a small separate lane keeps them off the CPU slots.
WAIT_BOUND = frozenset((
    "test_smoke_service", "test_f14_native_session_expiry", "test_smoke_models_zero_dependency",
    "test_smoke_models", "test_action_qa", "test_qa_coc_fork",
    "test_smoke_grass", "test_rc20_lease_prune_guards",
    "test_smoke_launcher", "test_f6_kill_resume", "test_w20_release", "test_f10_clean_profile",
))
STANDALONE_STAGGER = {"test_m2_bootstrap_hw": 33_000_000, "test_release_pipeline": 25_000_000}
# measured standalone milliseconds; unlisted modules use max(250, size // 12)
BATCH_WEIGHT_OVERRIDES = json.loads((Path(__file__).resolve().parent / "fixtures" / "parallel_weights.json").read_text(encoding="utf-8"))

def _tree_lock(tests_dir):
    """One suite per worktree: a second one waits and says so. The mutex ends with this process."""
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateMutexW.restype, k32.WaitForSingleObject.argtypes = ctypes.c_void_p, (ctypes.c_void_p, ctypes.c_uint32)
    handle = k32.CreateMutexW(None, False, "Local\\dbw-suite-" + hashlib.sha256(str(tests_dir).casefold().encode()).hexdigest()[:16])
    if k32.WaitForSingleObject(handle, 0) not in (0, 0x80):  # 0x80: the last owner was killed
        print(f"[suite] another suite is running in {tests_dir.parent}; waiting for it", flush=True)
        k32.WaitForSingleObject(handle, 0xFFFFFFFF)

def _is_main_guard(node):
    return (
        isinstance(node, ast.If) and isinstance(node.test, ast.Compare)
        and isinstance(node.test.left, ast.Name) and node.test.left.id == "__name__"
        and len(node.test.comparators) == 1 and isinstance(node.test.comparators[0], ast.Constant)
        and node.test.comparators[0].value == "__main__"
    )

def _expected_count(tests_dir, modules, env):
    """Count tests independently of worker results via AST index + unittest loader for dynamic modules."""
    index = {}
    static_total = 0
    dynamic = []
    for mod in modules:
        parsed = _module_index(tests_dir, mod, index)
        if parsed is None:
            dynamic.append(mod)
            continue
        classes, aliases, tree = parsed
        is_dyn = any(
            (isinstance(n, ast.FunctionDef) and n.name == "load_tests")
            or (isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "load_tests" for t in n.targets))
            or (isinstance(n, (ast.For, ast.AsyncFor, ast.With, ast.AsyncWith, ast.Try, ast.If)) and not _is_main_guard(n))
            for n in tree.body
        ) or any(
            isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "setattr"
            for n in ast.walk(tree)
        )
        if not is_dyn:
            for name, (src_mod, attr) in aliases.items():
                if attr and src_mod != mod and (info := _chain(tests_dir, mod, name, index))[2] and (info[0] or info[3]):
                    is_dyn = True
                    break
        mod_count = 0
        if not is_dyn:
            for name in classes:
                tests, _hook, is_tc, opaque = _chain(tests_dir, mod, name, index)
                if opaque:
                    is_dyn = True
                    break
                if is_tc:
                    mod_count += len(tests)
        if is_dyn:
            dynamic.append(mod)
        else:
            static_total += mod_count
    code = (
        "import sys, unittest\n"
        "mods = sys.argv[2:]\n"
        "extra = unittest.defaultTestLoader.loadTestsFromNames(mods).countTestCases() if mods else 0\n"
        "print(int(sys.argv[1]) + extra)"
    )
    cmd = [sys.executable, "-B", "-c", code, str(static_total), *dynamic]
    try:
        proc = subprocess.run(
            cmd, cwd=tests_dir, env=env, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            text=True, encoding="utf-8", errors="replace", check=False, timeout=DEFAULT_MODULE_TIMEOUT,
        )
    except subprocess.TimeoutExpired:
        return None
    last = (proc.stdout.split() or [""])[-1]
    return int(last) if last.isdigit() else None

def _worker_env(tests_dir, temp_dir, pycache_dir, prebuilt_exe=None):
    tools_dir = str(tests_dir.parent / "tools")
    existing = os.environ.get("PYTHONPATH", "")
    py_path = f"{tools_dir}{os.pathsep}{existing}" if existing else tools_dir
    # Workers and their children read the prewarmed bytecode; only the prewarm writes it.
    env = dict(os.environ, TEMP=temp_dir, TMP=temp_dir, PYTHONPATH=py_path, PYTHONPYCACHEPREFIX=pycache_dir, PYTHONDONTWRITEBYTECODE="1")
    if prebuilt_exe:
        env["MODOPS_PREBUILT_EXE"] = str(prebuilt_exe)
    else:
        env.pop("MODOPS_PREBUILT_EXE", None)
    return env

_AST_CACHE: dict = {}
_AST_LOCK = threading.Lock()
def _module_index(tests_dir, module_name, cache):
    """(class defs, import aliases, tree) of one tests/ module, parsed once; None when absent or unreadable."""
    if module_name not in cache:
        cache[module_name] = None
        path = tests_dir / f"{module_name}.py"
        try:
            st = path.stat()
            ck = (str(path.resolve()), st.st_size, st.st_mtime_ns)
        except OSError:
            return None
        with _AST_LOCK:
            hit = _AST_CACHE.get(ck)
        if hit is not None:
            cache[module_name] = hit
            return hit
        try:
            tree = ast.parse(path.read_text(encoding="utf-8-sig"))
        except (OSError, SyntaxError, ValueError):
            return None
        aliases = {}
        for node in tree.body:
            if isinstance(node, ast.Import):
                aliases.update({a.asname or a.name: (a.name, None) for a in node.names})
            elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
                aliases.update({a.asname or a.name: (node.module, a.name) for a in node.names})
        res = ({n.name: n for n in tree.body if isinstance(n, ast.ClassDef)}, aliases, tree)
        with _AST_LOCK:
            if len(_AST_CACHE) > 2048: _AST_CACHE.clear()
            _AST_CACHE[ck] = res
        cache[module_name] = res
    return cache[module_name]

def _resolve_base(tests_dir, module_name, expr, cache):
    """(module, class) that a base-class expression names inside tests/, else None."""
    classes, aliases, _ = _module_index(tests_dir, module_name, cache) or ({}, {}, None)
    head, _, attr = expr.partition(".")
    if not attr and head in classes:
        return module_name, head
    mod, name = aliases.get(head, (None, None))
    target = (mod, name) if not attr and name else (mod, attr) if attr and "." not in attr and name is None else (None, None)
    return target if target[0] and _module_index(tests_dir, target[0], cache) else None

def _is_stdlib_non_unittest(expr, aliases):
    parts = expr.split(".")
    if not all(p.isidentifier() for p in parts):
        return False
    for i in range(len(parts), 0, -1):
        if (hit := aliases.get(".".join(parts[:i]))) is not None:
            root = hit[0].split(".")[0]
            return root in sys.stdlib_module_names and root not in {"unittest", "doctest", "test"}
    return False

def _chain_inner(tests_dir, module_name, expr, cache, seen=frozenset()):
    target = _resolve_base(tests_dir, module_name, expr, cache)
    node = cache[target[0]][0].get(target[1]) if target and target not in seen else None
    if node is None:
        aliases = (_module_index(tests_dir, module_name, cache) or ({}, {}, None))[1]
        head, _, attr = expr.partition(".")
        std = (
            (aliases.get(head) == ("unittest", "TestCase") and not attr)
            or (aliases.get(head) == ("unittest", None) and attr == "TestCase")
        )  # "from ext import TestCase" may carry tests
        builtin = target is None and not attr and head not in aliases and isinstance(getattr(builtins, head, None), type)
        if std or builtin:
            return {}, False, std, False, False
        if _is_stdlib_non_unittest(expr, aliases):
            return {}, False, False, False, True
        return {}, False, False, True, False
    tests, hook, is_tc, opaque, stdlib_op = {}, False, False, False, False
    for m in node.body:
        bound = isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef))
        names = [m.name] if bound else [t.id for t in (getattr(m, "targets", None) or [getattr(m, "target", None)]) if isinstance(t, ast.Name)]
        tests.update(dict.fromkeys(n for n in names if n.startswith("test")))
        opaque |= not bound and any(n.startswith("test") for n in names)
        hook |= any(n in ("setUpClass", "tearDownClass") for n in names)
    for base in node.bases:
        bt, bh, btc, bop, bso = _chain_inner(tests_dir, target[0], ast.unparse(base), cache, seen | {target})
        tests, hook, is_tc, opaque, stdlib_op = tests | bt, hook or bh, is_tc or btc, opaque or bop, stdlib_op or bso
    return tests, hook, is_tc, opaque, stdlib_op

def _chain(tests_dir, module_name, expr, cache, seen=frozenset()):
    """(test names, class hook, reaches TestCase, opaque) along a base-class chain, following bases into other tests/ modules.

    A base outside tests/ other than unittest's TestCase or a builtin class, a cycle or a test bound by assignment is opaque: its tests are unknown here.
    Non-TestCase stdlib helper subclasses (e.g. BaseHTTPRequestHandler) stay non-opaque so heavy HTTP mock suites still shard cleanly."""
    tests, hook, is_tc, opaque, stdlib_op = _chain_inner(tests_dir, module_name, expr, cache, seen)
    return tests, hook, is_tc, (opaque or (is_tc and stdlib_op))


def _discover_module_targets(tests_dir, module_name, _temp_dir=""):
    """Return dotted test-ID shards for huge shardable modules, else [[module_name]]."""
    path = tests_dir / f"{module_name}.py"
    if module_name in UNSHARDABLE_MODULES:
        return [[module_name]]
    try:
        is_heavy = module_name in SHARD_HEAVY or BATCH_WEIGHT_OVERRIDES.get(module_name, 0) >= 4500
        if not is_heavy and path.stat().st_size < SHARD_FILE_BYTES:
            return [[module_name]]
    except OSError:
        return [[module_name]]
    index: dict = {}
    if (parsed := _module_index(tests_dir, module_name, index)) is None:
        return [[module_name]]
    classes, aliases, tree = parsed

    mod_hooks = {"load_tests", "setUpModule", "tearDownModule"}
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name in mod_hooks:
            return [[module_name]]
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id in mod_hooks for t in node.targets):
            return [[module_name]]

    # A TestCase imported into the module also runs under its name; method IDs cannot express that, so unittest takes the module whole.
    for name, (mod, attr) in aliases.items():
        if attr and mod != module_name and (info := _chain(tests_dir, module_name, name, index))[2] and (info[0] or info[3]):
            return [[module_name]]
    shardable = []
    unshardable = []
    weights = {}
    for name in classes:
        tests, hook, is_tc, opaque = _chain(tests_dir, module_name, name, index)
        if opaque:
            # A base the AST cannot see may bring tests or be the TestCase: never drop them by method-sharding.
            return [[module_name]]
        if is_tc and tests:
            cls_w = {
                m.name: sum(1 for _ in ast.walk(m))
                for m in classes[name].body
                if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef)) and m.name.startswith("test")
            }
            for m in tests:
                tid = f"{module_name}.{name}.{m}"
                weights[tid] = cls_w.get(m, 10)
                (unshardable if hook else shardable).append(tid)
    if not shardable:
        return [[module_name]]
    chunks = min(SHARD_MAX_CHUNKS, max(2, BATCH_WEIGHT_OVERRIDES.get(module_name, 10000) // 1200))
    one_per = module_name in ("test_counterexamples_invariants", "test_u1_master_pipeline_gates")
    shard_lim = 1 if one_per else (max(2, (len(shardable) + chunks - 1) // chunks) if is_heavy else SHARD_SIZE)
    if len(shardable) <= shard_lim:
        return [[module_name]]
    if is_heavy and not one_per:
        n_b = max(2, (len(shardable) + shard_lim - 1) // shard_lim)
        buckets = [[0, []] for _ in range(n_b)]
        for tid in sorted(shardable, key=lambda t: (-weights.get(t, 10), t)):
            b = min(buckets, key=lambda item: item[0])
            b[0] += weights.get(tid, 10)
            b[1].append(tid)
        targets = [b[1] for b in buckets if b[1]]
    else:
        targets = [shardable[i:i + shard_lim] for i in range(0, len(shardable), shard_lim)]
    if unshardable:
        targets.append(unshardable)
    return targets


FULL_SUITE_FILES = frozenset(("tests/fixture.py", "tests/_helpers.py", "tools/modops.py", "tools/modops_shared.py"))
SELECTABLE = r"(?:tools|tests)/[^/]+\.py|config/[^/]+\.json"


def _local_refs(path, local, top_only):
    """Local module names imported by a file (tools: top-level only; tests: any import or dotted string)."""
    tree = ast.parse(path.read_text(encoding="utf-8-sig"))
    if top_only:
        nodes = [
            n for top in tree.body
            if not isinstance(top, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
            for n in ast.walk(top)
        ]
    else:
        nodes = list(ast.walk(tree))
    refs = set()
    for n in nodes:
        if isinstance(n, ast.Import):
            refs |= {a.name.split(".")[0] for a in n.names}
        elif isinstance(n, ast.ImportFrom) and n.module and not n.level:
            refs.add(n.module.split(".")[0])
        elif not top_only and isinstance(n, ast.Constant) and isinstance(n.value, str):
            refs.add(n.value.split(".")[0])
    return refs & local


def changed_modules(tests_dir, base="HEAD"):
    """(test modules impacted by files changed against base, reason); (None, reason) selects the full suite.

    shortcut: a tools module imported only inside a function does not pull in its importers' tests; CI still runs the full suite on every push."""
    root = tests_dir.parent
    def git(*a):
        proc = subprocess.run(
            ["git", "-c", "core.quotePath=false", *a], cwd=root,
            capture_output=True, encoding="utf-8", errors="replace", check=True, timeout=60,
        )
        return proc.stdout.splitlines()
    try:
        files = set(git("diff", "--name-only", "--no-renames", base, "--") + git("ls-files", "--others", "--exclude-standard"))
        # A deleted or renamed module, or a file outside the selectable layout, can hide its dependents: full suite.
        odd = sorted(
            f for f in files
            if (re.match(r"(?:tools|tests|config)/", f) and not re.fullmatch(SELECTABLE, f))
            or (f.endswith(".py") and not (root / f).is_file())
        )
        if odd:
            return None, f"{odd[0]} deleted, renamed or not selectable: full suite"
        files = {f for f in files if re.fullmatch(SELECTABLE, f)}
        if hit := sorted(files & FULL_SUITE_FILES):
            return None, f"{hit[0]} changed: full suite"
        srcs = {**{p.stem: (p, True) for p in (root / "tools").glob("*.py")}, **{p.stem: (p, False) for p in tests_dir.glob("*.py")}}
        deps = {name: _local_refs(p, set(srcs), top) for name, (p, top) in srcs.items()}
        dirty = {Path(f).stem for f in files if f.endswith(".py")}
        if cfgs := [Path(f).name for f in files if f.endswith(".json")]:
            texts = {name: p.read_text(encoding="utf-8-sig") for name, (p, _) in srcs.items()}
            for cfg in cfgs:
                users = {name for name, txt in texts.items() if cfg in txt}
                if not users:
                    return None, f"config/{cfg} has no direct reader: full suite"
                dirty |= users
    except (OSError, subprocess.SubprocessError, UnicodeDecodeError, SyntaxError) as exc:
        return None, f"impact scan against {base} failed ({type(exc).__name__}): full suite"
    while grown := {name for name, d in deps.items() if name not in dirty and d & dirty}:
        dirty |= grown
    mods = sorted(m for m in dirty if m.startswith("test_") and m in srcs and not srcs[m][1])
    return mods, f"{len(files)} changed file(s) against {base}: {len(mods)} impacted test module(s)"


_WORKER_CODE = (
    "import builtins, contextlib, importlib.machinery, io, json, os, pathlib, sys, tempfile, traceback, unittest\n"
    "from unittest import mock\n"
    "tdir, out_s = sys.argv[1], sys.stdout\n"
    "os.chdir(tdir)\n"
    "if tdir not in sys.path:\n"
    "    sys.path.insert(0, tdir)\n"
    "import fixture, modops_shared\n"
    "base_env, base_path, base_mods = os.environ.copy(), sys.path[:], set(sys.modules)\n"
    "_BASE_ENV = base_env.copy()\n"
    "stdlib_roots = frozenset(sys.stdlib_module_names)\n"
    "_SYS_CTRS = frozenset((id(builtins.__dict__), id(sys.modules), id(sys.path), id(sys.meta_path), id(sys.argv)))\n"
    "snaps = {}\n"
    "def _snap(mn):\n"
    "    if mn in snaps or (mod := sys.modules.get(mn)) is None:\n"
    "        return\n"
    "    md = mod.__dict__\n"
    "    ctrs = {k: (type(v), v.copy()) for k, v in md.items() if not k.startswith('__') and type(v) in (dict, list, set) and id(v) not in _SYS_CTRS and (type(v) is not dict or '__name__' not in v)}\n"
    "    vals = {k: v for k, v in md.items() if not k.startswith('__') and k not in ctrs}\n"
    "    snaps[mn] = (set(md), ctrs, vals)\n"
    "    base_mods.add(mn)\n"
    "for mn in list(sys.modules):\n"
    "    if mn == 'fixture' or mn.startswith('modops'):\n"
    "        _snap(mn)\n"
    "_orig_find = importlib.machinery.PathFinder.find_spec\n"
    "class _SnapLoader:\n"
    "    def __init__(self, inner, mn):\n"
    "        self._inner, self._mn = inner, mn\n"
    "    def create_module(self, spec):\n"
    "        return self._inner.create_module(spec) if hasattr(self._inner, 'create_module') else None\n"
    "    def exec_module(self, mod):\n"
    "        rc = getattr(modops_shared, '_REGISTERED_CACHES', None)\n"
    "        n0 = len(rc) if isinstance(rc, list) else -1\n"
    "        self._inner.exec_module(mod)\n"
    "        if not mock._patch._active_patches and os.environ == _BASE_ENV:\n"
    "            _snap(self._mn)\n"
    "            if n0 >= 0 and (ss := snaps.get('modops_shared')) is not None and '_REGISTERED_CACHES' in ss[1]:\n"
    "                rc_snap = ss[1]['_REGISTERED_CACHES'][1]\n"
    "                for cb in rc[n0:]:\n"
    "                    if cb not in rc_snap:\n"
    "                        rc_snap.append(cb)\n"
    "    def __getattr__(self, k):\n"
    "        return getattr(self._inner, k)\n"
    "class _SnapFinder:\n"
    "    @classmethod\n"
    "    def find_spec(cls, name, path=None, target=None):\n"
    "        if name not in snaps and (name == 'fixture' or name.startswith('modops')):\n"
    "            spec = _orig_find(name, path, target)\n"
    "            if spec is not None and spec.loader is not None and not isinstance(spec.loader, _SnapLoader):\n"
    "                spec.loader = _SnapLoader(spec.loader, name)\n"
    "            return spec\n"
    "        return None\n"
    "sys.meta_path.insert(0, _SnapFinder)\n"
    "_KEEP_LRU = frozenset(('_han_tables', '_decode_stats', '_tables', '_qa_tables'))\n"
    "def _reset():\n"
    "    mock.patch.stopall()\n"
    "    modops_shared.clear_all_caches()\n"
    "    for mn in list(sys.modules):\n"
    "        if mn.startswith('test_') or (mn not in base_mods and mn.split('.', 1)[0] not in stdlib_roots):\n"
    "            sys.modules.pop(mn, None)\n"
    "        elif mn not in base_mods and '.' in mn:\n"
    "            pn, ch = mn.rsplit('.', 1)\n"
    "            if (pm := sys.modules.get(pn)) is not None and not hasattr(pm, ch):\n"
    "                setattr(pm, ch, sys.modules[mn])\n"
    "    for mn, (keys, ctrs, vals) in snaps.items():\n"
    "        mod = sys.modules.get(mn)\n"
    "        if mod is None:\n"
    "            continue\n"
    "        md = mod.__dict__\n"
    "        for k in list(md):\n"
    "            if k not in keys and not k.startswith('__'):\n"
    "                md.pop(k, None)\n"
    "        for k, (typ, orig) in ctrs.items():\n"
    "            cur = md.get(k)\n"
    "            if type(cur) is typ:\n"
    "                cur.clear()\n"
    "                if typ is list:\n"
    "                    cur.extend(orig)\n"
    "                else:\n"
    "                    cur.update(orig)\n"
    "            else:\n"
    "                md[k] = orig.copy()\n"
    "        for k, val in vals.items():\n"
    "            if md.get(k) is not val:\n"
    "                md[k] = val\n"
    "            if k not in _KEEP_LRU and type(val).__name__ != '_LazyMod' and callable(cc := getattr(val, 'cache_clear', None)):\n"
    "                cc()\n"
    "    os.environ.clear()\n"
    "    os.environ.update(base_env)\n"
    "    sys.path[:] = base_path\n"
    "    tempfile.tempdir = None\n"
    "    os.chdir(tdir)\n"
    "    if os.path.normcase(os.getcwd()) != os.path.normcase(tdir):\n"
    "        raise RuntimeError('cwd invariance violated')\n"
    "for raw in sys.stdin:\n"
    "    req = json.loads(raw)\n"
    "    sub, tag = req['temp'], req['tag']\n"
    "    buf = io.StringIO()\n"
    "    ok, ran, skipped = False, None, 0\n"
    "    os.environ['TEMP'] = os.environ['TMP'] = sub\n"
    "    _BASE_ENV = os.environ.copy()\n"
    "    try:\n"
    "        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):\n"
    "            suite = unittest.defaultTestLoader.loadTestsFromNames(req['targets'])\n"
    "            res = unittest.TextTestRunner(stream=buf, verbosity=1).run(suite)\n"
    "        ok, ran, skipped = res.wasSuccessful(), res.testsRun, len(res.skipped)\n"
    "    except Exception:\n"
    "        traceback.print_exc(file=buf)\n"
    "    finally:\n"
    "        _reset()\n"
    "    (pathlib.Path(sub) / '.dbw-res.json').write_text(\n"
    "        json.dumps({'ok': ok, 'ran': ran, 'skipped': skipped, 'out': buf.getvalue()}), encoding='utf-8')\n"
    "    out_s.write(tag + '\\n')\n"
    "    out_s.flush()\n"
)
_WARM_TLS = threading.local()
_WARM_LOCK = threading.Lock()
_WARM_PROCS: list = []
_WARM_TESTS_DIR: str = ""
_WARM_COUNT = 0
_PREBUILT_EXE: str = ""
_REAL_SUBPROCESS_RUN = subprocess.run
_CSC_EXE = Path(r"C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe")
_LAUNCHER_USERS = frozenset(("test_smoke_launcher", "test_smoke_service", "test_property_bug_regressions"))


def _prebuilt_launcher(tests_dir, pycache_dir, modules):
    if subprocess.run is not _REAL_SUBPROCESS_RUN or not _CSC_EXE.is_file() or not (_LAUNCHER_USERS & set(modules)):
        return ""
    ldir = tests_dir.parent / "tools" / "launcher"
    build = ldir / "build.ps1"
    if not build.is_file():
        return ""
    h = hashlib.sha256()
    for p in sorted(ldir.iterdir()):
        if p.is_file() and p.suffix.lower() in (".cs", ".ps1", ".ico", ".png", ".jpg", ".manifest"):
            h.update(p.name.encode("utf-8"))
            h.update(p.read_bytes())
    target = Path(pycache_dir) / f"DragonBreak-{h.hexdigest()[:16]}.exe"
    if target.is_file() and target.stat().st_size > 0:
        return str(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(f"{target.stem}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp.exe")
    proc = None
    try:
        proc = subprocess.Popen(
            ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(build), "-OutputFile", str(tmp), "-NoManifest"],
            cwd=tests_dir.parent, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        proc.communicate(timeout=120)
        if proc.returncode == 0 and tmp.is_file():
            os.replace(tmp, target)
            return str(target)
    except subprocess.TimeoutExpired:
        if proc is not None:
            with contextlib.suppress(OSError, subprocess.SubprocessError):
                _REAL_SUBPROCESS_RUN(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True, timeout=10, check=False)
            with contextlib.suppress(OSError, subprocess.SubprocessError):
                proc.wait(timeout=5)
    except (OSError, subprocess.SubprocessError):
        pass
    finally:
        with contextlib.suppress(OSError):
            tmp.unlink(missing_ok=True)
    return ""


def _close_warm_workers():
    with _WARM_LOCK:
        procs, _WARM_PROCS[:] = list(_WARM_PROCS), []
    for p in procs:
        for fn in (lambda p=p: p.stdin and p.stdin.close(), p.kill, lambda p=p: p.wait(timeout=5)):
            try:
                fn()
            except (OSError, subprocess.SubprocessError):
                pass


def _get_warm_worker(tests_dir_str, temp_root, pycache_dir):
    proc = getattr(_WARM_TLS, "proc", None)
    if proc is not None and proc.poll() is None and getattr(_WARM_TLS, "tdir", None) == tests_dir_str:
        return proc, _WARM_TLS.wtemp
    wtemp = tempfile.mkdtemp(prefix="w-", dir=temp_root)
    proc = subprocess.Popen(
        [sys.executable, "-B", "-c", _WORKER_CODE, tests_dir_str], cwd=tests_dir_str,
        env=_worker_env(Path(tests_dir_str), wtemp, pycache_dir, _PREBUILT_EXE), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL, text=True, encoding="utf-8", errors="replace", bufsize=1,
    )
    _WARM_TLS.proc, _WARM_TLS.tdir, _WARM_TLS.wtemp = proc, tests_dir_str, wtemp
    with _WARM_LOCK:
        _WARM_PROCS.append(proc)
    return proc, wtemp


def _run_warm(tests_dir_str, label, targets, temp_root, timeout_s, pycache_dir):
    global _WARM_COUNT
    with _WARM_LOCK:
        _WARM_COUNT += 1
        tag = f"__DBW_DONE_{_WARM_COUNT}__"
    proc, wtemp = _get_warm_worker(tests_dir_str, temp_root, pycache_dir)
    sub, timed_out = tempfile.mkdtemp(prefix=f"{label}-", dir=wtemp), [False]
    def _kill():
        timed_out[0] = True
        try:
            proc.kill()
        except OSError:
            pass
    timer = threading.Timer(timeout_s, _kill)
    timer.daemon = True
    timer.start()
    try:
        proc.stdin.write(json.dumps({"targets": list(targets), "temp": sub, "tag": tag}) + "\n")
        proc.stdin.flush()
        for line in proc.stdout:
            if line.strip() == tag:
                if (res_file := Path(sub) / ".dbw-res.json").is_file():
                    d = json.loads(res_file.read_text(encoding="utf-8"))
                    return d["ok"], d["ran"], d["skipped"], d["out"], False
                break
    except (OSError, ValueError):
        pass
    finally:
        timer.cancel()
        shutil.rmtree(sub, ignore_errors=True)
    _WARM_TLS.proc = None
    try:
        proc.kill()
    except OSError:
        pass
    return False, None, 0, "", timed_out[0]


def _run_isolated(tests_dir_str, label, targets, sub, timeout_s, pycache_dir):
    tests_dir = Path(tests_dir_str)
    env = _worker_env(tests_dir, sub, pycache_dir, _PREBUILT_EXE)
    cmd = [sys.executable, "-B", "-m", "unittest", *targets]
    t0 = time.monotonic()
    try:
        proc = subprocess.run(
            cmd, cwd=tests_dir_str, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding="utf-8", errors="replace", timeout=timeout_s, check=False,
        )
        elapsed = time.monotonic() - t0
        out = proc.stdout or ""
        ran_matches, skip_matches = RAN_RE.findall(out), SKIPPED_RE.findall(out)
        ran = int(ran_matches[-1]) if ran_matches else None
        skipped = int(skip_matches[-1]) if skip_matches else 0
        return label, (proc.returncode == 0 and ran is not None), ran, skipped, elapsed, out
    except subprocess.TimeoutExpired as exc:
        elapsed = time.monotonic() - t0
        partial = exc.stdout or ""
        if isinstance(partial, bytes):
            partial = partial.decode("utf-8", errors="replace")
        return label, False, None, 0, elapsed, f"{partial}\nTIMEOUT after {timeout_s}s running {label}\n"


def _run_target(args):
    tests_dir_str, label, targets, temp_root, timeout_s, pycache_dir = args
    use_warm = (
        bool(_WARM_TESTS_DIR) and tests_dir_str == _WARM_TESTS_DIR
        and label.split("#", 1)[0] not in UNSHARDABLE_MODULES
        and not any(t.split(".", 1)[0] in UNSHARDABLE_MODULES for t in targets)
    )
    if use_warm:
        t0 = time.monotonic()
        ok, ran, skipped, out, timed_out = _run_warm(tests_dir_str, label, targets, temp_root, timeout_s, pycache_dir)
        elapsed = time.monotonic() - t0
        if timed_out:
            return label, False, None, 0, elapsed, f"{out}\nTIMEOUT after {timeout_s}s running {label}\n"
        if ok and ran is not None:
            return label, True, ran, skipped, elapsed, out
    sub = tempfile.mkdtemp(prefix=f"{label}-", dir=temp_root)
    try:
        return _run_isolated(tests_dir_str, label, targets, sub, timeout_s, pycache_dir)
    finally:
        shutil.rmtree(sub, ignore_errors=True)


def _prewarm_bytecode(tests_dir, workers, pycache_dir, env):
    stamp = Path(pycache_dir) / ".stamp"
    st = [(p.stat().st_mtime_ns, p.stat().st_size) for r in (tests_dir.parent / "tools", tests_dir) for p in r.glob("*.py")]
    want = f"{sys.version_info[:3]}:{len(st)}:{max((m for m, _ in st), default=0)}:{sum(s for _, s in st)}"
    if stamp.is_file() and stamp.read_text(encoding="utf-8", errors="ignore") == want:
        return subprocess.CompletedProcess([], 0, "", "")
    res = subprocess.run([sys.executable, "-m", "compileall", "-q", "-j", str(workers), str(tests_dir.parent / "tools"), str(tests_dir)],
                         env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", check=False)
    if res.returncode == 0:
        try:
            stamp.parent.mkdir(parents=True, exist_ok=True)
            stamp.write_text(want, encoding="utf-8")
        except OSError: pass
    return res


def main(argv=None):
    parser = argparse.ArgumentParser(description="Run tests/test_*.py in parallel.")
    default_workers = min(16, os.cpu_count() or 8)
    parser.add_argument("--workers", type=int, default=default_workers)
    parser.add_argument("--timeout", type=int, default=DEFAULT_MODULE_TIMEOUT)
    parser.add_argument(
        "--changed", nargs="?", const="HEAD", default=None, metavar="BASE_REF",
        help="run only test modules impacted by files changed against BASE_REF (default HEAD)",
    )
    parser.add_argument("--timing", action="store_true", help="print the 10 slowest tasks")
    ns = parser.parse_args(argv)
    if ns.workers < 1:
        parser.error("--workers must be >= 1")

    tests_dir = Path(__file__).resolve().parent
    modules = sorted(p.stem for p in tests_dir.glob("test_*.py"))
    if not modules:
        print("NO_TEST_MODULES_FOUND", file=sys.stderr)
        return 1
    if ns.changed is not None:
        picked, why = changed_modules(tests_dir, ns.changed)
        print(f"[changed] {why}")
        if picked is not None and not picked:
            print("OK (no impacted tests)")
            return 0
        modules = picked or modules

    _tree_lock(tests_dir)
    base_temp = Path(os.environ.get("TEMP") or tempfile.gettempdir())
    base_temp.mkdir(parents=True, exist_ok=True)
    run_temp = tempfile.mkdtemp(prefix="par-suite-", dir=str(base_temp))
    pycache_dir = str(base_temp / "dbw-pycache")  # kept between runs; Python mirrors each tree's full path below it
    prewarm_env = dict(os.environ, PYTHONPYCACHEPREFIX=pycache_dir)
    prewarm_env.pop("PYTHONDONTWRITEBYTECODE", None)
    t0 = time.monotonic()
    results = []
    wait_w = min(4, max(1, ns.workers // 2)) if ns.workers > 1 else 0  # --workers 1 stays one lane
    pool_w = max(1, min(ns.workers, (os.cpu_count() or ns.workers) - wait_w)) if wait_w else 1
    pool = ThreadPoolExecutor(max_workers=pool_w)  # CPU lanes plus the wait lane never exceed the CPU count
    wait_pool = ThreadPoolExecutor(max_workers=wait_w) if wait_w else pool
    global _WARM_TESTS_DIR, _PREBUILT_EXE
    try:
        _WARM_TESTS_DIR = str(tests_dir)
        _PREBUILT_EXE = _prebuilt_launcher(tests_dir, pycache_dir, modules)
        tasks = []
        batchable = []
        par_mods = [m for m in modules if m not in SERIAL_MODULES]
        warm = _prewarm_bytecode(tests_dir, ns.workers, pycache_dir, prewarm_env)
        count_box = [None]
        count_thread = threading.Thread(
            target=lambda: count_box.__setitem__(0, _expected_count(tests_dir, modules, _worker_env(tests_dir, run_temp, pycache_dir))),
            daemon=True,
        )
        count_thread.start()
        for mod, shards in zip(par_mods, pool.map(lambda m: _discover_module_targets(tests_dir, m, run_temp), par_mods)):
            cost = BATCH_WEIGHT_OVERRIDES.get(mod, max(250, (tests_dir / f"{mod}.py").stat().st_size // 12))
            if (len(shards) == 1 and cost < 2500 and mod not in CRITICAL_MODULES and mod not in SHARD_HEAVY
                    and mod not in UNSHARDABLE_MODULES and mod not in STANDALONE_STAGGER and mod not in WAIT_BOUND):
                batchable.append((cost, mod))
                continue
            for idx, targets in enumerate(shards):
                label = f"{mod}#{idx}" if len(shards) > 1 else mod
                # Keep heavy shards at the front of LPT queues so a single slow method never stalls the tail.
                est = max(cost // 2, cost // len(shards) + 300) if len(shards) > 1 else cost
                tasks.append((est, mod in WAIT_BOUND, (str(tests_dir), label, targets, run_temp, ns.timeout, pycache_dir)))
        if batchable:
            buckets = [[0, []] for _ in range(min(BATCH_GROUPS, len(batchable)))]
            for b_wt, mod in sorted(batchable, reverse=True):
                b = min(buckets, key=lambda item: item[0])
                b[0] += b_wt
                b[1].append(mod)
            for idx, (b_wt, mods_grp) in enumerate(buckets):
                if mods_grp:
                    tasks.append((b_wt + 300, False, (str(tests_dir), f"batch#{idx}", mods_grp, run_temp, ns.timeout, pycache_dir)))
        tasks.sort(key=lambda item: (not item[1], -item[0], item[2][1]))
        for mod in modules:
            if mod in SERIAL_MODULES:
                results.append(_run_target((str(tests_dir), mod, [mod], run_temp, ns.timeout, pycache_dir)))
        # Dynamic work-stealing queues: wait_pool drains wait-bound tasks first, then steals CPU tasks (and vice versa).
        wait_q = [task for _est, is_wait, task in tasks if is_wait]
        work_q = [task for _est, is_wait, task in tasks if not is_wait]
        q_lock = threading.Lock()
        def _drain(first_q, second_q):
            out = []
            while True:
                with q_lock:
                    task = first_q.pop(0) if first_q else (second_q.pop(0) if second_q else None)
                if task is None:
                    return out
                out.append(_run_target(task))
        futs = [pool.submit(_drain, work_q, wait_q) for _ in range(pool_w)]
        if wait_w:
            futs.extend(wait_pool.submit(_drain, wait_q, work_q) for _ in range(wait_w))
        for fut in as_completed(futs):
            results.extend(fut.result())
        if warm is not None and warm.returncode:
            results.append(("compileall", False, None, 0, 0.0, f"compileall exited {warm.returncode}\n{warm.stdout}"))
        count_thread.join()
        found = count_box[0]
    finally:
        _WARM_TESTS_DIR = ""
        _PREBUILT_EXE = ""
        _close_warm_workers()
        for executor in {pool, wait_pool}:
            executor.shutdown(wait=False, cancel_futures=True)  # Ctrl-C: queued targets never start
        shutil.rmtree(run_temp, ignore_errors=True)

    wall_s = time.monotonic() - t0
    results.sort(key=lambda row: row[0])
    total_ran = 0
    total_skipped = 0
    failed = []
    for label, ok, ran, skipped, _elapsed, out in results:
        if ran is not None:
            total_ran += ran
        total_skipped += skipped
        if not ok:
            failed.append((label, out))

    for label, out in failed:
        print(f"=== FAILED TASK: {label} ===")
        print(out.rstrip())

    if ns.timing:
        print("slowest tasks:")
        for label, _ok, ran, _skipped, elapsed, _out in sorted(results, key=lambda row: -row[4])[:10]:
            print(f"  {elapsed:7.2f}s  {label} ({ran} tests)")
    print("-" * 70)
    print(f"Ran {total_ran} tests in {wall_s:.3f}s (discovery finds {found})")
    if total_ran != found:
        failed.append(("discovery", ""))
        print(f"COUNT MISMATCH: {total_ran} tests ran, discovery finds {found}")
    print()
    if failed or total_ran == 0:
        suffix = f", skipped={total_skipped}" if total_skipped else ""
        print(f"FAILED (failed_tasks={len(failed)}{suffix})")
        return 1
    if total_skipped:
        print(f"OK (skipped={total_skipped})")
    else:
        print("OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

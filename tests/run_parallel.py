"""Parallel unittest runner executing test_*.py modules across worker processes."""
from __future__ import annotations

import argparse
import ast
import builtins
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
import time

RAN_RE = re.compile(r"^Ran (\d+) tests? in ", re.M)
SKIPPED_RE = re.compile(r"^(?:OK|FAILED)\b[^\n]*\bskipped=(\d+)", re.M)
DEFAULT_MODULE_TIMEOUT = 300
SHARD_FILE_BYTES = 120 * 1024
SHARD_SIZE = 8
SHARD_MAX_CHUNKS = 5
BATCH_GROUPS = 32
SERIAL_MODULES = frozenset()
UNSHARDABLE_MODULES = frozenset((
    "test_smoke_models", "test_p8_v1_vision_route", "test_smoke_xedit_go",
    "test_loot_timeout", "test_property_invariants",
))
SHARD_HEAVY = frozenset((
    "test_smoke_install", "test_smoke_worldqa", "test_smoke_model_translate",
    "test_smoke_translate", "test_cht_v140_engine", "test_formal_invariants_proofs",
    "test_u1_master_pipeline_gates", "test_w20_go", "test_property_bug_regressions",
    "test_counterexamples_invariants",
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

def _tree_lock(tests_dir: Path):
    """One suite per worktree: a second one waits and says so. The mutex ends with this process."""
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateMutexW.restype, k32.WaitForSingleObject.argtypes = ctypes.c_void_p, (ctypes.c_void_p, ctypes.c_uint32)
    handle = k32.CreateMutexW(None, False, "Local\\dbw-suite-" + hashlib.sha256(str(tests_dir).casefold().encode()).hexdigest()[:16])
    if k32.WaitForSingleObject(handle, 0) not in (0, 0x80):  # 0x80: the last owner was killed
        print(f"[suite] another suite is running in {tests_dir.parent}; waiting for it", flush=True)
        k32.WaitForSingleObject(handle, 0xFFFFFFFF)

def _discovered(tests_dir: Path, modules, env) -> int | None:
    """How many tests unittest itself finds; None when it cannot say."""
    code = "import sys, unittest; print(unittest.defaultTestLoader.loadTestsFromNames(sys.argv[1:]).countTestCases())"
    try: proc = subprocess.run([sys.executable, "-B", "-c", code, *modules], cwd=tests_dir, env=env, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding="utf-8", errors="replace", check=False, timeout=DEFAULT_MODULE_TIMEOUT)
    except subprocess.TimeoutExpired: return None
    last = (proc.stdout.split() or [""])[-1]
    return int(last) if last.isdigit() else None

def _worker_env(tests_dir: Path, temp_dir: str, pycache_dir: str) -> dict[str, str]:
    tools_dir = str(tests_dir.parent / "tools")
    existing = os.environ.get("PYTHONPATH", "")
    py_path = f"{tools_dir}{os.pathsep}{existing}" if existing else tools_dir
    # Workers and their children read the prewarmed bytecode; only the prewarm writes it.
    return dict(os.environ, TEMP=temp_dir, TMP=temp_dir, PYTHONPATH=py_path, PYTHONPYCACHEPREFIX=pycache_dir, PYTHONDONTWRITEBYTECODE="1")

def _module_index(tests_dir: Path, module_name: str, cache: dict):
    """(class defs, import aliases, tree) of one tests/ module, parsed once; None when absent or unreadable."""
    if module_name not in cache:
        cache[module_name] = None
        try:
            tree = ast.parse((tests_dir / f"{module_name}.py").read_text(encoding="utf-8-sig"))
        except (OSError, SyntaxError, ValueError):
            return None
        aliases = {}
        for node in tree.body:
            if isinstance(node, ast.Import):
                aliases.update({a.asname or a.name: (a.name, None) for a in node.names})
            elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
                aliases.update({a.asname or a.name: (node.module, a.name) for a in node.names})
        cache[module_name] = ({n.name: n for n in tree.body if isinstance(n, ast.ClassDef)}, aliases, tree)
    return cache[module_name]

def _resolve_base(tests_dir: Path, module_name: str, expr: str, cache: dict):
    """(module, class) that a base-class expression names inside tests/, else None."""
    classes, aliases, _ = _module_index(tests_dir, module_name, cache) or ({}, {}, None)
    head, _, attr = expr.partition(".")
    if not attr and head in classes:
        return module_name, head
    mod, name = aliases.get(head, (None, None))
    target = (mod, name) if not attr and name else (mod, attr) if attr and "." not in attr and name is None else (None, None)
    return target if target[0] and _module_index(tests_dir, target[0], cache) else None

def _chain(tests_dir: Path, module_name: str, expr: str, cache: dict, seen: frozenset = frozenset()):
    """(test names, class hook, reaches TestCase, opaque) along a base-class chain, following bases into other tests/ modules.

    A base outside tests/ other than unittest's TestCase or a builtin class, a cycle or a test bound by assignment is opaque: its tests are unknown here."""
    target = _resolve_base(tests_dir, module_name, expr, cache)
    node = cache[target[0]][0].get(target[1]) if target and target not in seen else None
    if node is None:
        aliases = (_module_index(tests_dir, module_name, cache) or ({}, {}, None))[1]
        head, _, attr = expr.partition(".")
        std = (aliases.get(head) == ("unittest", "TestCase") and not attr) or (aliases.get(head) == ("unittest", None) and attr == "TestCase")  # "from ext import TestCase" may carry tests
        builtin = target is None and not attr and head not in aliases and isinstance(getattr(builtins, head, None), type)
        return {}, False, std, not (std or builtin)
    tests, hook, is_tc, opaque = {}, False, False, False  # tests: an ordered set, own methods first
    for m in node.body:
        bound = isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef))
        names = [m.name] if bound else [t.id for t in (getattr(m, "targets", None) or [getattr(m, "target", None)]) if isinstance(t, ast.Name)]
        tests.update(dict.fromkeys(n for n in names if n.startswith("test")))
        opaque |= not bound and any(n.startswith("test") for n in names)
        hook |= any(n in ("setUpClass", "tearDownClass") for n in names)
    for base in node.bases:
        b_tests, b_hook, b_tc, b_opaque = _chain(tests_dir, target[0], ast.unparse(base), cache, seen | {target})
        tests, hook, is_tc, opaque = tests | b_tests, hook or b_hook, is_tc or b_tc, opaque or b_opaque
    return tests, hook, is_tc, opaque


def _discover_module_targets(tests_dir: Path, module_name: str, _temp_dir: str = "") -> list[list[str]]:
    """Return dotted test-ID shards for huge shardable modules, else [[module_name]]."""
    path = tests_dir / f"{module_name}.py"
    if module_name in UNSHARDABLE_MODULES:
        return [[module_name]]
    try:
        if module_name not in SHARD_HEAVY and path.stat().st_size < SHARD_FILE_BYTES:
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
    shardable, unshardable = [], []
    for name in classes:
        tests, hook, is_tc, opaque = _chain(tests_dir, module_name, name, index)
        if opaque:
            return [[module_name]]  # a base the AST cannot see may bring tests or be the TestCase (even under "class Kid(A): pass"): never drop them by method-sharding
        if is_tc and tests:
            (unshardable if hook else shardable).extend(f"{module_name}.{name}.{m}" for m in tests)
    if not shardable:
        return [[module_name]]
    chunks = min(SHARD_MAX_CHUNKS, max(2, BATCH_WEIGHT_OVERRIDES.get(module_name, 10000) // 5000))
    shard_lim = max(2, (len(shardable) + chunks - 1) // chunks) if module_name in SHARD_HEAVY else SHARD_SIZE
    if len(shardable) <= shard_lim:
        return [[module_name]]
    targets = [shardable[i:i + shard_lim] for i in range(0, len(shardable), shard_lim)]
    if unshardable:
        targets.append(unshardable)
    return targets


FULL_SUITE_FILES = frozenset(("tests/fixture.py", "tests/_helpers.py", "tools/modops.py", "tools/modops_shared.py"))
SELECTABLE = r"(?:tools|tests)/[^/]+\.py|config/[^/]+\.json"


def _local_refs(path: Path, local: set, top_only: bool) -> set:
    """Local module names a file imports (tools: module-level imports only, as Python runs them; tests: any import or dotted string, so mock.patch targets count)."""
    tree = ast.parse(path.read_text(encoding="utf-8-sig"))
    nodes = [n for top in tree.body if not isinstance(top, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) for n in ast.walk(top)] if top_only else list(ast.walk(tree))
    refs = set()
    for n in nodes:
        if isinstance(n, ast.Import):
            refs |= {a.name.split(".")[0] for a in n.names}
        elif isinstance(n, ast.ImportFrom) and n.module and not n.level:
            refs.add(n.module.split(".")[0])
        elif not top_only and isinstance(n, ast.Constant) and isinstance(n.value, str):
            refs.add(n.value.split(".")[0])
    return refs & local


def changed_modules(tests_dir: Path, base: str = "HEAD"):
    """(test modules impacted by files changed against base, reason); (None, reason) selects the full suite.

    shortcut: a tools module imported only inside a function does not pull in its importers' tests; CI still runs the full suite on every push."""
    root = tests_dir.parent
    git = lambda *a: subprocess.run(["git", "-c", "core.quotePath=false", *a], cwd=root, capture_output=True, encoding="utf-8", errors="replace", check=True, timeout=60).stdout.splitlines()
    try:
        files = set(git("diff", "--name-only", "--no-renames", base, "--") + git("ls-files", "--others", "--exclude-standard"))
        # a deleted or renamed module, or a file outside the selectable layout, can hide its dependents: full suite
        if odd := sorted(f for f in files if re.match(r"(?:tools|tests|config)/", f) and not re.fullmatch(SELECTABLE, f) or f.endswith(".py") and not (root / f).is_file()):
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


def _run_target(args):
    tests_dir_str, label, targets, temp_root, timeout_s, pycache_dir = args
    tests_dir = Path(tests_dir_str)
    sub = tempfile.mkdtemp(prefix=f"{label}-", dir=temp_root)
    env = _worker_env(tests_dir, sub, pycache_dir)
    cmd = [sys.executable, "-B", "-m", "unittest", *targets]
    t0 = time.monotonic()
    try:
        proc = subprocess.run(
            cmd,
            cwd=tests_dir_str,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_s,
            check=False,
        )
        elapsed = time.monotonic() - t0
        out = proc.stdout or ""
        ran_matches = RAN_RE.findall(out)
        skip_matches = SKIPPED_RE.findall(out)
        ran = int(ran_matches[-1]) if ran_matches else None
        skipped = int(skip_matches[-1]) if skip_matches else 0
        ok = (proc.returncode == 0 and ran is not None)
        return label, ok, ran, skipped, elapsed, out
    except subprocess.TimeoutExpired as exc:
        elapsed = time.monotonic() - t0
        partial = exc.stdout or ""
        if isinstance(partial, bytes):
            partial = partial.decode("utf-8", errors="replace")
        return label, False, None, 0, elapsed, f"{partial}\nTIMEOUT after {timeout_s}s running {label}\n"
    finally:
        shutil.rmtree(sub, ignore_errors=True)


def _prewarm_bytecode(tests_dir: Path, workers: int, pycache_dir: str, env: dict[str, str]):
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
    parser.add_argument("--changed", nargs="?", const="HEAD", default=None, metavar="BASE_REF", help="run only test modules impacted by files changed against BASE_REF (default HEAD)")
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
    try:
        tasks, batchable = [], []
        par_mods = [m for m in modules if m not in SERIAL_MODULES]
        prewarm = pool.submit(_prewarm_bytecode, tests_dir, ns.workers, pycache_dir, prewarm_env)
        for mod, shards in zip(par_mods, pool.map(lambda m: _discover_module_targets(tests_dir, m, run_temp), par_mods)):
            cost = BATCH_WEIGHT_OVERRIDES.get(mod, max(250, (tests_dir / f"{mod}.py").stat().st_size // 12))
            if len(shards) == 1 and mod not in CRITICAL_MODULES and mod not in SHARD_HEAVY and mod not in UNSHARDABLE_MODULES and mod not in STANDALONE_STAGGER and mod not in WAIT_BOUND:
                batchable.append((cost, mod))
                continue
            for idx, targets in enumerate(shards):
                label = f"{mod}#{idx}" if len(shards) > 1 else mod
                est = (cost // len(shards) + 600) if len(shards) > 1 else cost
                tasks.append((est, mod in WAIT_BOUND, (str(tests_dir), label, targets, run_temp, ns.timeout, pycache_dir)))
        warm = prewarm.result()
        found = pool.submit(_discovered, tests_dir, modules, _worker_env(tests_dir, run_temp, pycache_dir))
        if warm.returncode:
            results.append(("compileall", False, None, 0, 0.0, f"compileall exited {warm.returncode}\n{warm.stdout}"))
        if batchable:
            buckets = [[0, []] for _ in range(min(BATCH_GROUPS, len(batchable)))]
            for b_wt, mod in sorted(batchable, reverse=True):
                b = min(buckets, key=lambda item: item[0])
                b[0] += b_wt
                b[1].append(mod)
            for idx, (b_wt, mods_grp) in enumerate(buckets):
                if mods_grp:
                    tasks.append((b_wt + 600, False, (str(tests_dir), f"batch#{idx}", mods_grp, run_temp, ns.timeout, pycache_dir)))
        tasks.sort(key=lambda item: (not item[1], -item[0], item[2][1]))
        for mod in modules:
            if mod in SERIAL_MODULES:
                results.append(_run_target((str(tests_dir), mod, [mod], run_temp, ns.timeout, pycache_dir)))
        # Wait-bound modules always go to wait_pool first; remaining LPT tasks balance across both pools so wait_pool never idles.
        futs, p_load, w_load = [], 0.0, 0.0
        for est, is_wait, task in tasks:
            use_wait = bool(wait_w) and (is_wait or w_load < p_load)
            if use_wait: w_load += est / wait_w
            else: p_load += est / pool_w
            futs.append((wait_pool if use_wait else pool).submit(_run_target, task))
        for fut in as_completed(futs):
            results.append(fut.result())
        found = found.result()
    finally:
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

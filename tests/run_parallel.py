"""Parallel unittest runner executing test_*.py modules across worker processes."""
from __future__ import annotations

import argparse
import ast
from concurrent.futures import ThreadPoolExecutor, as_completed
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
SHARD_MAX_CHUNKS = 4
BATCH_GROUPS = 24
SERIAL_MODULES = frozenset(("test_f10_clean_profile",))
UNSHARDABLE_MODULES = frozenset((
    "test_smoke_models", "test_p8_v1_vision_route", "test_smoke_xedit_go",
    "test_loot_timeout", "test_property_invariants", "test_smoke_mo2",
))
SHARD_HEAVY = frozenset((
    "test_smoke_synthesis", "test_smoke_install", "test_smoke_worldqa",
    "test_smoke_model_translate", "test_smoke_grass", "test_static_audit",
    "test_smoke_translate",
))
CRITICAL_MODULES = frozenset((
    "test_smoke_service", "test_smoke_models_zero_dependency", "test_smoke_models",
    "test_smoke_reference_index", "test_e9_done_report",
    "test_property_invariants", "test_f14_native_session_expiry",
))
STANDALONE_STAGGER = {"test_qa_coc_fork": 35_000_000, "test_rc20_lease_prune_guards": 32_000_000, "test_release_pipeline": 25_000_000}
BATCH_WEIGHT_OVERRIDES = {
    "test_action_qa": 5000,
    "test_f6_kill_resume": 4300,
    "test_f2_critical_gates": 4100,
    "test_smoke_compat": 3200,
    "test_smoke_cht_fill_go": 3000,
    "test_smoke_synthesis_go": 3000,
    "test_smoke_launcher": 3000,
    "test_t21_round6": 2000,
    "test_counterexamples_invariants": 1400,
    "test_smoke_xedit": 2800,
    "test_smoke_requirements": 2500,
    "test_t20_fastpath": 2300,
    "test_universal_models": 2200,
    "test_t43_camera_los_texgen_complete": 2200,
    "test_smoke_tier": 2000,
    "test_smoke_tune": 2000,
    "test_smoke_grass_wire": 2000,
    "test_cht_dictionary_quality": 1900,
    "test_stale_cht_harvest": 1300,
    "test_smoke_translate_reject_fix": 1200,
    "test_precision_required_settings": 600,
}


def _worker_env(tests_dir: Path, temp_dir: str, pycache_dir: str | None = None) -> dict[str, str]:
    tools_dir = str(tests_dir.parent / "tools")
    existing = os.environ.get("PYTHONPATH", "")
    py_path = f"{tools_dir}{os.pathsep}{existing}" if existing else tools_dir
    env = dict(os.environ, TEMP=temp_dir, TMP=temp_dir, PYTHONPATH=py_path)
    if pycache_dir:
        env["PYTHONPYCACHEPREFIX"] = pycache_dir
        env.pop("PYTHONDONTWRITEBYTECODE", None)
    else:
        env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


def _discover_module_targets(tests_dir: Path, module_name: str, _temp_dir: str = "") -> list[list[str]]:
    """Return dotted test-ID shards for huge shardable modules, else [[module_name]]."""
    path = tests_dir / f"{module_name}.py"
    if module_name in UNSHARDABLE_MODULES:
        return [[module_name]]
    try:
        if module_name not in SHARD_HEAVY and path.stat().st_size < SHARD_FILE_BYTES:
            return [[module_name]]
        tree = ast.parse(path.read_text(encoding="utf-8-sig"))
    except (OSError, SyntaxError):
        return [[module_name]]

    mod_hooks = {"load_tests", "setUpModule", "tearDownModule"}
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name in mod_hooks:
            return [[module_name]]
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id in mod_hooks for t in node.targets):
            return [[module_name]]

    safe_external_bases = {"TestCase", "unittest.TestCase", "FakeMO2"}
    cls_defs = {n.name: n for n in tree.body if isinstance(n, ast.ClassDef)}
    tc_cache: dict[str, bool] = {}
    hook_cache: dict[str, bool] = {}

    def is_tc(name: str) -> bool:
        if name in tc_cache:
            return tc_cache[name]
        node = cls_defs.get(name)
        if node is None:
            return name in safe_external_bases
        tc_cache[name] = any(is_tc(ast.unparse(b)) for b in node.bases)
        return tc_cache[name]

    def has_hook(name: str) -> bool:
        if name in hook_cache:
            return hook_cache[name]
        node = cls_defs.get(name)
        if node is None:
            return name not in safe_external_bases and name != "object"
        own = any(isinstance(m, ast.FunctionDef) and m.name in ("setUpClass", "tearDownClass") for m in node.body)
        hook_cache[name] = own or any(has_hook(ast.unparse(b)) for b in node.bases)
        return hook_cache[name]

    shardable, unshardable = [], []
    for node in tree.body:
        if not isinstance(node, ast.ClassDef) or not is_tc(node.name):
            continue
        methods = [m.name for m in node.body if isinstance(m, ast.FunctionDef) and m.name.startswith("test")]
        if not methods:
            continue
        ids = [f"{module_name}.{node.name}.{m}" for m in methods]
        (unshardable if has_hook(node.name) else shardable).extend(ids)
    if not shardable:
        return [[module_name]]
    shard_lim = max(2, (len(shardable) + SHARD_MAX_CHUNKS - 1) // SHARD_MAX_CHUNKS) if module_name in SHARD_HEAVY else SHARD_SIZE
    if len(shardable) <= shard_lim:
        return [[module_name]]
    targets = [shardable[i:i + shard_lim] for i in range(0, len(shardable), shard_lim)]
    if unshardable:
        targets.append(unshardable)
    return targets


def _run_target(args):
    tests_dir_str, label, targets, temp_root, timeout_s = args
    tests_dir = Path(tests_dir_str)
    sub = tempfile.mkdtemp(prefix=f"{label}-", dir=temp_root)
    pycache_dir = str(Path(temp_root) / "__pycache__")
    env = _worker_env(tests_dir, sub, pycache_dir)
    cmd = [sys.executable, "-m", "unittest", *targets] if pycache_dir else [sys.executable, "-B", "-m", "unittest", *targets]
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


def main(argv=None):
    parser = argparse.ArgumentParser(description="Run tests/test_*.py in parallel.")
    default_workers = min(16, os.cpu_count() or 8)
    parser.add_argument("--workers", type=int, default=default_workers)
    parser.add_argument("--timeout", type=int, default=DEFAULT_MODULE_TIMEOUT)
    ns = parser.parse_args(argv)
    if ns.workers < 1:
        parser.error("--workers must be >= 1")

    tests_dir = Path(__file__).resolve().parent
    modules = sorted(p.stem for p in tests_dir.glob("test_*.py"))
    if not modules:
        print("NO_TEST_MODULES_FOUND", file=sys.stderr)
        return 1

    base_temp = Path(os.environ.get("TEMP") or tempfile.gettempdir())
    base_temp.mkdir(parents=True, exist_ok=True)
    run_temp = tempfile.mkdtemp(prefix="par-suite-", dir=str(base_temp))
    pycache_dir = str(Path(run_temp) / "__pycache__")
    Path(pycache_dir).mkdir(parents=True, exist_ok=True)
    prewarm_env = dict(os.environ, PYTHONPYCACHEPREFIX=pycache_dir)
    prewarm_env.pop("PYTHONDONTWRITEBYTECODE", None)
    t0 = time.monotonic()
    results = []
    try:
        tasks = []
        batchable = []
        par_mods = [m for m in modules if m not in SERIAL_MODULES]
        with ThreadPoolExecutor(max_workers=ns.workers) as pool:
            prewarm = pool.submit(
                subprocess.run,
                [sys.executable, "-m", "compileall", "-q", str(tests_dir.parent / "tools")],
                env=prewarm_env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
            )
            for mod, shards in zip(par_mods, pool.map(lambda m: _discover_module_targets(tests_dir, m, run_temp), par_mods)):
                size = (tests_dir / f"{mod}.py").stat().st_size
                if len(shards) == 1 and mod not in CRITICAL_MODULES and mod not in SHARD_HEAVY and mod not in UNSHARDABLE_MODULES and mod not in STANDALONE_STAGGER:
                    batchable.append((BATCH_WEIGHT_OVERRIDES.get(mod, max(250, size // 12)), mod))
                    continue
                for idx, targets in enumerate(shards):
                    label = f"{mod}#{idx}" if len(shards) > 1 else mod
                    # LPT scheduling: start critical and heavy/sharded modules first.
                    if mod in CRITICAL_MODULES:
                        weight = 50_000_000 + size
                    elif mod in SHARD_HEAVY or len(shards) > 1:
                        weight = 40_000_000 + size
                    elif mod in STANDALONE_STAGGER:
                        weight = STANDALONE_STAGGER[mod] + size
                    elif mod in UNSHARDABLE_MODULES:
                        weight = 20_000_000 + size
                    else:
                        weight = size
                    tasks.append((weight, (str(tests_dir), label, targets, run_temp, ns.timeout)))
            prewarm.result()
            if batchable:
                buckets = [[0, []] for _ in range(min(BATCH_GROUPS, len(batchable)))]
                for b_wt, mod in sorted(batchable, reverse=True):
                    b = min(buckets, key=lambda item: item[0])
                    b[0] += b_wt
                    b[1].append(mod)
                for idx, (b_wt, mods_grp) in enumerate(buckets):
                    if mods_grp:
                        tasks.append((30_000_000 + b_wt, (str(tests_dir), f"batch#{idx}", mods_grp, run_temp, ns.timeout)))
            tasks.sort(key=lambda item: (-item[0], item[1][1]))
            futs = [pool.submit(_run_target, task) for _, task in tasks]
            for fut in as_completed(futs):
                results.append(fut.result())
        for mod in modules:
            if mod in SERIAL_MODULES:
                results.append(_run_target((str(tests_dir), mod, [mod], run_temp, ns.timeout)))
    finally:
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

    print("-" * 70)
    print(f"Ran {total_ran} tests in {wall_s:.3f}s")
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

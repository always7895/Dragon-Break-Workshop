"""Parallel unittest runner executing test_*.py modules across worker processes."""
from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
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
SHARD_FILE_BYTES = 80 * 1024
SHARD_SIZE = 10
SERIAL_MODULES = frozenset(("test_f10_clean_profile",))


def _worker_env(tests_dir: Path, temp_dir: str) -> dict[str, str]:
    tools_dir = str(tests_dir.parent / "tools")
    existing = os.environ.get("PYTHONPATH", "")
    py_path = f"{tools_dir}{os.pathsep}{existing}" if existing else tools_dir
    return dict(
        os.environ,
        TEMP=temp_dir,
        TMP=temp_dir,
        PYTHONPATH=py_path,
        PYTHONDONTWRITEBYTECODE="1",
    )


def _discover_module_targets(tests_dir: Path, module_name: str, temp_dir: str) -> list[list[str]]:
    """Return dotted test-ID shards for huge shardable modules, else [[module_name]]."""
    path = tests_dir / f"{module_name}.py"
    try:
        if path.stat().st_size < SHARD_FILE_BYTES:
            return [[module_name]]
    except OSError:
        return [[module_name]]

    probe = (
        "import importlib, json, unittest;"
        f"mod = importlib.import_module({module_name!r});"
        "bad_mod = any(hasattr(mod, a) for a in ('load_tests', 'setUpModule', 'tearDownModule'));"
        "suite = unittest.defaultTestLoader.loadTestsFromModule(mod);"
        "rows = [];"
        "\ndef walk(s):\n"
        "  for x in s:\n"
        "    if isinstance(x, unittest.TestSuite): walk(x)\n"
        "    else: rows.append((x.id(), any('setUpClass' in c.__dict__ or 'tearDownClass' in c.__dict__ for c in type(x).__mro__ if c is not unittest.TestCase)))\n"
        "walk(suite);"
        "print(json.dumps({'bad_mod': bad_mod, 'rows': rows}))"
    )
    proc = subprocess.run(
        [sys.executable, "-B", "-c", probe],
        cwd=str(tests_dir),
        env=_worker_env(tests_dir, temp_dir),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
        check=False,
    )
    if proc.returncode != 0:
        return [[module_name]]
    try:
        info = json.loads(proc.stdout)
    except ValueError:
        return [[module_name]]
    if info.get("bad_mod") or not info.get("rows"):
        return [[module_name]]
    rows = info["rows"]
    shardable = [tid for tid, has_cls_hook in rows if not has_cls_hook]
    unshardable = [tid for tid, has_cls_hook in rows if has_cls_hook]
    if len(shardable) <= SHARD_SIZE:
        return [[module_name]]
    targets = [shardable[i:i + SHARD_SIZE] for i in range(0, len(shardable), SHARD_SIZE)]
    if unshardable:
        targets.append(unshardable)
    return targets


def _run_target(args):
    tests_dir_str, label, targets, temp_root, timeout_s = args
    tests_dir = Path(tests_dir_str)
    sub = tempfile.mkdtemp(prefix=f"{label}-", dir=temp_root)
    env = _worker_env(tests_dir, sub)
    t0 = time.monotonic()
    try:
        proc = subprocess.run(
            [sys.executable, "-B", "-m", "unittest", *targets],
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
    default_workers = min(12, os.cpu_count() or 4)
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
    t0 = time.monotonic()
    results = []
    try:
        tasks = []
        for mod in modules:
            if mod in SERIAL_MODULES:
                continue
            shards = _discover_module_targets(tests_dir, mod, run_temp)
            size = (tests_dir / f"{mod}.py").stat().st_size
            for idx, targets in enumerate(shards):
                label = f"{mod}#{idx}" if len(shards) > 1 else mod
                # LPT scheduling: start sharded and larger modules first.
                weight = (10_000_000 + size) if len(shards) > 1 else size
                tasks.append((weight, (str(tests_dir), label, targets, run_temp, ns.timeout)))
        tasks.sort(key=lambda item: (-item[0], item[1][1]))
        with ProcessPoolExecutor(max_workers=ns.workers) as pool:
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

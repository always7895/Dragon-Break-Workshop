"""Run the modlist tool tests in parallel worker processes; the result equals the serial command

    python -B -m unittest discover -s tests -p "test_modops*.py"

The parent never imports a test module. It first pins its inputs (the start directory, the shard declaration and the weights
file, each resolved against the invocation working directory and read at that moment) and snapshots the environment and the
working directory. One planner subprocess (--plan-only) then discovers exactly the tests that command runs (same start
directory, pattern, import path and load_tests protocol), runs every fallback check and returns the test ids, the module
and class of each, and the fallback verdict as JSON; the parent groups them into units and schedules from that data. A module is one indivisible unit by default: all its classes, in the original order, run in one
worker, so module globals, fixtures, cleanups and any order dependence between its classes behave as in a serial run. Only a
module listed in <start-dir>/test-shard-classes.json (schema modops.test-shard-classes.v1; a missing or malformed file lists
nothing) may be split into one unit per TestCase class, and only if it has no setUpModule/tearDownModule. Pending module
cleanups (unittest.addModuleCleanup) after discovery send the whole run to the unfiltered single-worker FALLBACK. Each fresh
worker (except the fallback worker, which just loads and runs the suite with the plain loader and enumerates nothing before
it runs; the parent checks its started ids after the run) repeats the same discovery, keeps only the discovered objects of its units (suite nesting and order kept) and runs
those; the ids it finds must equal the parent's ids for its assignment. The run fails closed: a discovery or import failure, a nonzero, crashed or
timed-out worker, a missing, duplicated or unexpected test id, or any failure, error or unexpected success fails it. A SkipTest
in setUpClass/setUpModule covers only the tests of that class or module that the reporting worker did not start.
Only a tree made by the default loader is sharded: a plain TestSuite tree, no module-level load_tests in any module imported
from the start directory, and the tests of every class and every module contiguous. Any other tree runs unfiltered in one
worker (FALLBACK), as the serial command does. Units are keyed by the discovery module whose suite contained the
test, never by the defining module of the class: if any discovery module contributes tests of classes defined in another
module (imported TestCase classes, shared bases), the whole run is the unfiltered single-worker FALLBACK, and each worker
re-checks that boundary before filtering.

Equivalence boundary. Within each discovery module the runner reproduces serial unittest semantics: test order, fixtures,
cleanups, load_tests (by fallback) and module state. Classes are split only for modules declared in
<start-dir>/test-shard-classes.json. State shared across modules through imported helper modules, and order dependence between
modules, are outside the guarantee, as for every process-level parallel runner. The local final checks keep the full serial run,
so such a dependence shows up there as a serial/parallel mismatch.

Threat model. The test modules are trusted, non-adversarial project code. Import-time side effects (environment, working
directory, sys.path, module state) stay inside the planner and the workers; the parent neither imports test code nor reads
any path after a test module could have changed the working directory. Outside the guarantee, as accepted residual: deliberate
import-time monkeypatching of unittest or of this runner's own internals, state shared between different discovery modules,
and order dependence between discovery modules. A planner crash, nonzero exit, timeout or malformed result fails the run.
Work folders: the planner and the workers log into temporary folders. After a kill, a process that has just exited (or a child of
it) can still hold its log for a moment (Windows: WinError 32 or 5), so removing a folder retries those two errors for at most
CLEANUP_WAIT seconds; a folder that stays held, or any other removal error, fails the run and is reported, never swallowed.
Standard library only.
"""
import argparse
import collections
import copy
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

DEFAULT_START = "tests"
DEFAULT_PATTERN = "test_modops*.py"
DEFAULT_TIMEOUT = 1200.0
KILL_WAIT = 30.0
CLEANUP_WAIT = 20.0
CLEANUP_STEP = 0.2
RESULT_KEYS = ("ran", "failures", "errors", "skipped", "expected_failures", "unexpected_successes", "wall")
FIXTURE_SKIP = re.compile(r"^(setUpClass|setUpModule) \((.+)\)$")
SHARD_SCHEMA = "modops.test-shard-classes.v1"
SHARD_FILE = "test-shard-classes.json"


def use_cwd_import_path():
    """Replace the runner script's directory on sys.path by the working directory, as `python -m unittest` has it."""
    here = os.path.normcase(os.path.dirname(os.path.abspath(__file__)))
    for i, entry in enumerate(sys.path):
        if entry and os.path.normcase(os.path.abspath(entry)) == here:
            sys.path[i] = os.getcwd()
            return


def iter_tests(suite):
    """The one TestCase enumerator: descends into every unittest.BaseTestSuite (TestSuite included), yields only TestCase instances."""
    for item in suite:
        if isinstance(item, unittest.BaseTestSuite):
            yield from iter_tests(item)
        elif isinstance(item, unittest.TestCase):
            yield item


def custom_nodes(suite):
    """Reasons why the discovered tree may not be sharded; empty when it is plain (the allowlist).

    Shardable only if every suite node has exactly type unittest.TestSuite with exactly the instance attributes of a fresh
    unittest.TestSuite() on this Python, and every leaf is a unittest.TestCase. Anything else (a subclass, a plain
    BaseTestSuite, an instance-level run, a non-TestCase callable) can execute logic that filtering would change or drop, so
    the tree is run unfiltered in one worker."""
    found = []
    default_attrs = set(vars(unittest.TestSuite()))
    def walk(node, path):
        if isinstance(node, unittest.BaseTestSuite):
            if type(node) is not unittest.TestSuite:
                found.append(f"{path}: {type(node).__module__}.{type(node).__qualname__}")
                return
            extra = sorted(set(vars(node)) ^ default_attrs)
            if extra:
                found.append(f"{path}: instance attributes differ from a fresh TestSuite ({', '.join(extra)})")
                return
            try:
                children = list(node._tests)
            except Exception as exc:  # noqa: BLE001
                found.append(f"{path}: cannot be enumerated ({exc!r})")
                return
            for i, item in enumerate(children):
                walk(item, f"{path}[{i}]")
        elif not isinstance(node, unittest.TestCase):
            found.append(f"{path}: {type(node).__module__}.{type(node).__qualname__}")
    walk(suite, "suite")
    return found


def class_key(test):
    cls = type(test)
    return f"{cls.__module__}.{cls.__qualname__}"


def reentry_reasons(suite):
    """Reasons why a class or module is not contiguous in the original execution order (fixture re-entry); empty when it is."""
    reasons = []
    try:
        tests = list(iter_tests(suite))
    except Exception as exc:  # noqa: BLE001
        return [f"suite cannot be enumerated ({exc!r})"]
    for label, key in (("class", class_key), ("module", lambda t: type(t).__module__)):
        seen, last = set(), None
        for test in tests:
            k = key(test)
            if k != last:
                if k in seen:
                    reasons.append(f"{label} {k} is not contiguous in the execution order (fixture re-entry)")
                    break
                seen.add(k)
                last = k
    return reasons


def load_tests_modules(start_dir):
    """Modules imported from under the start directory (test modules, packages and helpers) that define a module-level load_tests."""
    root = os.path.normcase(os.path.abspath(start_dir)).rstrip("\\/") + os.sep
    found = []
    for name, module in list(sys.modules.items()):
        try:
            path = getattr(module, "__file__", None)
            if not path or not os.path.normcase(os.path.abspath(path)).startswith(root):
                continue
            if "load_tests" in vars(module):
                found.append(name)
        except Exception as exc:  # noqa: BLE001 - a module that cannot be inspected is not trusted
            found.append(f"{name} (cannot be inspected: {exc!r})")
    return sorted(found)


def pending_module_cleanups():
    """Number of pending unittest module cleanups (addModuleCleanup), or None when the registry cannot be read (not trusted)."""
    try:
        return len(unittest.case._module_cleanups)
    except Exception:  # noqa: BLE001
        return None


def cleanup_reasons():
    pending = pending_module_cleanups()
    if pending is None:
        return ["the unittest module-cleanup registry cannot be read"]
    return [f"{pending} pending module cleanups (addModuleCleanup)"] if pending else []


class ProvenanceLoader(unittest.TestLoader):
    """The default loader, recording which discovery module's suite supplied each test (by test id)."""

    def __init__(self, provenance):
        super().__init__()
        self._provenance = provenance

    def loadTestsFromModule(self, module, *args, **kwargs):
        suite = super().loadTestsFromModule(module, *args, **kwargs)
        try:
            for test in iter_tests(suite):
                self._provenance.setdefault(test.id(), set()).add(module.__name__)
        except Exception:  # noqa: BLE001 - an unenumerable suite is rejected by custom_nodes
            pass
        return suite


def provenance_reasons(suite, provenance):
    """Reasons why a discovery module contributes tests whose classes are defined in another module; empty when it does not."""
    if provenance is None:
        return ["discovery module provenance was not recorded"]
    reasons = []
    try:
        tests = list(iter_tests(suite))
    except Exception as exc:  # noqa: BLE001
        return [f"suite cannot be enumerated ({exc!r})"]
    for test in tests:
        if isinstance(test, unittest.loader._FailedTest):
            continue
        origin = provenance.get(test.id())
        defined = type(test).__module__
        if origin is None:
            reasons.append(f"test {test.id()} has no recorded discovery module")
        elif origin != {defined}:
            reasons.append(f"discovery module {'/'.join(sorted(origin))} contributes test {test.id()} of a class defined in {defined}")
    return reasons[:50]


def fallback_reasons(suite, start_dir, provenance=None):
    """(kind, reasons): why the tree is not sharded; kind 'nodes' for custom suite nodes, else 'tree'. Empty reasons when shardable."""
    nodes = custom_nodes(suite)
    if nodes:
        return "nodes", nodes
    reasons = [f"module {m} defines load_tests" for m in load_tests_modules(start_dir)]
    reasons += provenance_reasons(suite, provenance)
    reasons += reentry_reasons(suite)
    reasons += cleanup_reasons()
    return "tree", reasons


def has_module_fixture(module_name):
    module = sys.modules.get(module_name)
    return module is not None and (hasattr(module, "setUpModule") or hasattr(module, "tearDownModule"))


def load_shard_classes(path):
    """Set of module names that may be split by class, from the committed file. Anything but a well-formed file means no splitting."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return set()
    if not isinstance(data, dict) or data.get("schema") != SHARD_SCHEMA:
        return set()
    modules, reason = data.get("modules"), data.get("reason")
    if not isinstance(reason, str) or not reason.strip():
        return set()
    if not isinstance(modules, list) or not all(isinstance(m, str) and m for m in modules):
        return set()
    return set(modules)


def effective_split(suite, listed):
    """The listed modules that are discovered and have no module fixture; only these are split by class."""
    present = {type(t).__module__ for t in iter_tests(suite)}
    return sorted(m for m in listed if m in present and not has_module_fixture(m))


def unit_of(test, split=()):
    """Scheduling unit: the module (all its classes stay together), or the class for a module in `split`."""
    module_name = type(test).__module__
    return class_key(test) if module_name in split else module_name


def discover_suite(start_dir, pattern, provenance=None):
    """Return (suite, ids in discovery order, problems). The same loader call as `unittest discover -s <dir> -p <pattern>`.

    A dict passed as `provenance` is filled with {test id: set of discovery module names that supplied it}."""
    problems = []
    if not os.path.isdir(os.path.abspath(start_dir)):
        return None, [], [f"start directory {start_dir!r} is not a directory"]
    try:
        suite = (unittest.TestLoader() if provenance is None else ProvenanceLoader(provenance)).discover(start_dir, pattern=pattern)  # inserts the start directory into sys.path, as discover does
    except Exception as exc:  # noqa: BLE001 - any failure to discover fails the run
        return None, [], [f"discovery failed: {exc!r}"]
    ids = []
    try:
        tests = list(iter_tests(suite))
    except Exception as exc:  # noqa: BLE001 - a custom suite whose iteration fails
        return suite, [], [f"discovered suite cannot be enumerated: {exc!r}"]
    for test in tests:
        if isinstance(test, unittest.loader._FailedTest):
            problems.append(f"discovery or import failure: {test.id()}")
        ids.append(test.id())
    if not ids:
        problems.append("no tests discovered")
    dup = sorted(i for i, n in collections.Counter(ids).items() if n > 1)
    if dup:
        problems.append(f"{len(dup)} duplicated discovered test ids, e.g. {dup[0]}")
    return suite, ids, problems


def discover(start_dir, pattern):
    """Return (test ids in discovery order, problems)."""
    _suite, ids, problems = discover_suite(start_dir, pattern)
    return ids, problems


def plan_units(suite, split=()):
    """Return (units {unit: ids}, unit_classes {unit: classes}, manifest {id: (module, class)}), all in discovery order."""
    units = collections.OrderedDict()
    unit_classes = collections.OrderedDict()
    manifest = {}
    for test in iter_tests(suite):
        unit = unit_of(test, split)
        units.setdefault(unit, []).append(test.id())
        classes = unit_classes.setdefault(unit, [])
        if class_key(test) not in classes:
            classes.append(class_key(test))
        manifest[test.id()] = (type(test).__module__, class_key(test))
    return units, unit_classes, manifest


def filter_suite(suite, wanted, split=()):
    """A copy of `suite` holding only the discovered tests whose unit is in `wanted`; nesting and order are kept."""
    out = copy.copy(suite)
    kept = []
    for item in suite:
        if isinstance(item, unittest.BaseTestSuite):
            sub = filter_suite(item, wanted, split)
            if any(True for _ in iter_tests(sub)):
                kept.append(sub)
        elif unit_of(item, split) in wanted:
            kept.append(item)
    out._tests = kept
    return out


def unit_weights(unit_classes, class_sizes, class_weights):
    """{unit: seconds}; empty when there is no weights file (partition then weighs every test one second)."""
    if not class_weights:
        return {}
    return {u: sum(class_weights.get(c, float(class_sizes[c])) for c in cs) for u, cs in unit_classes.items()}


def load_weights(path):
    """{class: seconds} from the optional weights file. A missing, unreadable or malformed file only costs balance."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {k: float(v) for k, v in data.items() if isinstance(k, str) and isinstance(v, (int, float)) and not isinstance(v, bool) and v >= 0}


def partition(group_sizes, weights, workers):
    """Longest-processing-time-first assignment of units to `workers` bins; deterministic.

    group_sizes: {unit: number of tests}. With no weights every test weighs one second; an unknown unit weighs one
    second per test."""
    if workers < 1:
        raise ValueError("workers must be at least 1")
    def weight(cls):
        return weights.get(cls, float(group_sizes[cls])) if weights else float(group_sizes[cls])
    bins = [[] for _ in range(min(workers, max(1, len(group_sizes))))]
    loads = [0.0] * len(bins)
    for cls in sorted(group_sizes, key=lambda c: (-weight(c), c)):
        k = min(range(len(bins)), key=lambda j: (loads[j], j))
        bins[k].append(cls)
        loads[k] += weight(cls)
    return [sorted(b) for b in bins if b]


def check_partition(group_sizes, bins):
    """Problems if the bins are not a partition of exactly the discovered units."""
    problems = []
    seen = collections.Counter(c for b in bins for c in b)
    missing = sorted(set(group_sizes) - set(seen))
    extra = sorted(set(seen) - set(group_sizes))
    dup = sorted(c for c, n in seen.items() if n > 1)
    if missing:
        problems.append(f"{len(missing)} classes are in no worker, e.g. {missing[0]}")
    if extra:
        problems.append(f"{len(extra)} classes are not discovered, e.g. {extra[0]}")
    if dup:
        problems.append(f"{len(dup)} classes are in several workers, e.g. {dup[0]}")
    return problems


def valid_result(res):
    if not isinstance(res, dict) or any(k not in res for k in RESULT_KEYS):
        return False
    if not isinstance(res["ran"], list) or not all(isinstance(i, str) for i in res["ran"]):
        return False
    skips = res.get("fixture_skips", [])
    if not isinstance(skips, list) or not all(isinstance(i, str) for i in skips):
        return False
    return all(isinstance(res[k], int) and not isinstance(res[k], bool) and res[k] >= 0
               for k in ("failures", "errors", "skipped", "expected_failures", "unexpected_successes"))


def fixture_skip_ids(description, manifest):
    """Ids a reported setUpClass/setUpModule skip may cover, or None when the description matches nothing in the manifest."""
    match = FIXTURE_SKIP.match(description)
    if not match or manifest is None:
        return None
    kind, key = match.groups()
    index = 1 if kind == "setUpClass" else 0
    ids = [i for i, entry in manifest.items() if entry[index] == key]
    return ids or None


def check_results(discovered, results, manifest=None, assigned=None):
    """Problems for the discovered test ids against the per-worker result dicts (None for a worker without a valid result).

    manifest {id: (module, class)} and assigned (a list of id lists, one per worker) let a reported setUpClass/setUpModule
    skip cover only the tests of that class or module that the reporting worker did not start, inside its assignment.
    Episodes of the same class or module do not double-count; started and covered ids never overlap."""
    problems = []
    got = []
    for n, res in enumerate(results):
        if not valid_result(res):
            problems.append(f"worker {n + 1} produced no valid result")
            continue
        got.extend(res["ran"])
        started = set(res["ran"])
        covered = set()
        for description in res.get("fixture_skips", []):
            ids = fixture_skip_ids(description, manifest)
            if ids is None:
                problems.append(f"worker {n + 1} reported a fixture skip that covers no discovered test: {description}")
            elif assigned is not None and not set(ids) <= set(assigned[n]):
                problems.append(f"worker {n + 1} reported a fixture skip outside its assignment: {description}")
            else:
                unstarted = [i for i in ids if i not in started]
                if not unstarted:
                    problems.append(f"worker {n + 1} reported a fixture skip whose tests all ran already (tests ran more than once): {description}")
                covered.update(unstarted)
        got.extend(sorted(covered))
    if not got:
        problems.append("no test started or was covered (zero tests is never OK)")
    want, have = collections.Counter(discovered), collections.Counter(got)
    missing = sorted((want - have).elements())
    extra = sorted(i for i in have if i not in want)
    dup = sorted(i for i, n in have.items() if n > 1 and i in want)
    if missing:
        problems.append(f"{len(missing)} discovered tests did not run, e.g. {missing[0]}")
    if extra:
        problems.append(f"{len(extra)} tests ran that were not discovered, e.g. {extra[0]}")
    if dup:
        problems.append(f"{len(dup)} tests ran more than once, e.g. {dup[0]}")
    return problems


def totals(results):
    out = collections.Counter()
    for res in results:
        if valid_result(res):
            for k in ("failures", "errors", "skipped", "expected_failures", "unexpected_successes"):
                out[k] += res[k]
    return out


def verdict(counts, problems):
    parts = []
    for key, label in (("failures", "failures"), ("errors", "errors"), ("unexpected_successes", "unexpected successes")):
        if counts[key]:
            parts.append(f"{label}={counts[key]}")
    if problems:
        parts.append(f"run problems={len(problems)}")
    ok = not parts
    for key, label in (("skipped", "skipped"), ("expected_failures", "expected failures")):
        if counts[key]:
            parts.append(f"{label}={counts[key]}")
    if ok:
        return True, "OK" + (f" ({', '.join(parts)})" if parts else "")
    return False, f"FAILED ({', '.join(parts)})"


class RecordingResult(unittest.TextTestResult):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.ran_ids = []
        self.fixture_skips = []

    def startTest(self, test):
        self.ran_ids.append(test.id())
        super().startTest(test)

    def addSkip(self, test, reason):
        if isinstance(test, unittest.suite._ErrorHolder) and FIXTURE_SKIP.match(test.description):
            self.fixture_skips.append(test.description)
        super().addSkip(test, reason)


def worker_main(args):
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="backslashreplace", line_buffering=True)
    plan = json.loads(Path(args.worker).read_text(encoding="utf-8"))
    started = time.monotonic()
    if plan.get("unfiltered"):
        # Literally the serial command: load and run, with nothing enumerating the suite before it runs (a lazy suite builds
        # its tests while it runs). Accounting happens in the parent after the run, against its manifest.
        if not os.path.isdir(os.path.abspath(args.start_dir)):
            print(f"WORKER DISCOVERY PROBLEM: start directory {args.start_dir!r} is not a directory")
            return 2
        try:
            mine = unittest.TestLoader().discover(args.start_dir, pattern=args.pattern)
        except Exception as exc:  # noqa: BLE001 - any failure to discover fails the run
            print(f"WORKER DISCOVERY PROBLEM: discovery failed: {exc!r}")
            return 2
    else:
        provenance = {}
        suite, _ids, problems = discover_suite(args.start_dir, args.pattern, provenance)
        if problems or suite is None:
            for p in problems:
                print(f"WORKER DISCOVERY PROBLEM: {p}")
            return 2
        reasons = cleanup_reasons() + provenance_reasons(suite, provenance)
        if reasons:
            print(f"WORKER DISCOVERY PROBLEM: {'; '.join(reasons)}, but the plan did not select the unfiltered fallback")
            return 2
        mine = filter_suite(suite, set(plan["units"]), plan.get("split", []))
        found = [t.id() for t in iter_tests(mine)]
        if sorted(found) != sorted(plan["ids"]):
            print(f"WORKER DISCOVERY PROBLEM: the worker discovered {len(found)} tests for its units, the parent expected {len(plan['ids'])}")
            return 2
    runner = unittest.TextTestRunner(stream=sys.stderr, verbosity=2, resultclass=RecordingResult)
    result = runner.run(mine)
    payload = {"ran": result.ran_ids, "failures": len(result.failures), "errors": len(result.errors), "skipped": len(result.skipped),
               "expected_failures": len(result.expectedFailures), "unexpected_successes": len(result.unexpectedSuccesses),
               "fixture_skips": result.fixture_skips, "wall": round(time.monotonic() - started, 3)}
    tmp = Path(args.result + ".tmp")
    tmp.write_text(json.dumps(payload), encoding="utf-8")
    os.replace(tmp, args.result)
    return 0 if result.wasSuccessful() else 1


PLAN_SCHEMA = "modops.test-plan.v1"
PLAN_KEYS = frozenset(("schema", "ids", "problems", "kind", "fallback", "split", "units", "unit_classes", "manifest"))


def planner_main(args):
    """The only place that imports test modules for the plan: discovery, provenance, every fallback check and the manifest.

    Reads the pinned absolute start directory, the pattern and the parent-parsed shard declaration from the input file and
    writes one JSON result. Nothing is resolved from the working directory after discovery."""
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="backslashreplace", line_buffering=True)
    spec = json.loads(Path(args.plan_only).read_text(encoding="utf-8"))
    start_dir, pattern, listed = spec["start_dir"], spec["pattern"], spec["shard_modules"]
    if not (isinstance(start_dir, str) and os.path.isabs(start_dir) and isinstance(pattern, str)
            and isinstance(listed, list) and all(isinstance(m, str) for m in listed)):
        print("PLANNER INPUT PROBLEM: malformed planner input")
        return 2
    provenance = {}
    suite, ids, problems = discover_suite(start_dir, pattern, provenance)
    kind, fallback = fallback_reasons(suite, start_dir, provenance) if suite is not None else ("nodes", [])
    split = [] if fallback or suite is None else effective_split(suite, set(listed))
    units, unit_classes, manifest = plan_units(suite, split) if suite is not None else ({}, {}, {})
    payload = {"schema": PLAN_SCHEMA, "ids": ids, "problems": problems, "kind": kind, "fallback": fallback, "split": split,
               "units": [[u, v] for u, v in units.items()], "unit_classes": [[u, v] for u, v in unit_classes.items()],
               "manifest": {i: list(entry) for i, entry in manifest.items()}}
    tmp = Path(args.result + ".tmp")
    tmp.write_text(json.dumps(payload), encoding="utf-8")
    os.replace(tmp, args.result)
    return 0


def _str_list(value):
    return isinstance(value, list) and all(isinstance(v, str) for v in value)


def _pairs(value):
    """{name: list of str} from a list of [name, list of str] pairs, or None when malformed or a name repeats."""
    if not isinstance(value, list):
        return None
    out = collections.OrderedDict()
    for item in value:
        if not (isinstance(item, list) and len(item) == 2 and isinstance(item[0], str) and _str_list(item[1])) or item[0] in out:
            return None
        out[item[0]] = item[1]
    return out


def validate_plan(plan):
    """(units, unit_classes, manifest, problems): the planner result checked strictly; any malformed part fails the run."""
    bad = lambda why: (None, None, None, [f"the planner result is malformed: {why}"])  # noqa: E731
    if not isinstance(plan, dict) or set(plan) != PLAN_KEYS or plan.get("schema") != PLAN_SCHEMA:
        return bad("schema or keys (the result must be a JSON object with exactly the expected keys)")
    if not (_str_list(plan.get("ids")) and _str_list(plan.get("problems")) and _str_list(plan.get("fallback")) and _str_list(plan.get("split"))):
        return bad("lists")
    if plan.get("kind") not in ("nodes", "tree"):
        return bad("kind")
    units, unit_classes, manifest = _pairs(plan.get("units")), _pairs(plan.get("unit_classes")), plan.get("manifest")
    if units is None or unit_classes is None or set(units) != set(unit_classes):
        return bad("units")
    if not isinstance(manifest, dict) or not all(isinstance(k, str) and isinstance(v, list) and len(v) == 2 and _str_list(v) for k, v in manifest.items()):
        return bad("manifest")
    flat = [i for v in units.values() for i in v]
    if sorted(flat) != sorted(plan["ids"]) or set(manifest) != set(flat):
        return bad("the units, the manifest and the ids disagree")
    return units, unit_classes, {k: tuple(v) for k, v in manifest.items()}, []


def run_planner(spec, workdir, timeout, env, cwd):
    """Run the planner subprocess. Returns (plan dict or None, problems); a crash, nonzero exit, timeout or bad result is a problem."""
    plan_in, plan_out = Path(workdir) / "planner.in.json", Path(workdir) / "planner.out.json"
    log_path = Path(workdir) / "planner.log"
    plan_in.write_text(json.dumps(spec), encoding="utf-8")
    cmd = [sys.executable, "-B", os.path.abspath(__file__), "--plan-only", str(plan_in), "--result", str(plan_out)]
    problems = []
    with open(log_path, "wb") as log:
        try:
            proc = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, env=dict(env, PYTHONIOENCODING="utf-8"), cwd=cwd)
        except OSError as exc:
            return None, [f"the planner could not be started: {exc!r}"]
        try:
            code = proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            problems += kill_tree(proc)
            problems.append(f"the planner timed out after {timeout:g} s")
            code = None
        except BaseException:
            for p in kill_tree(proc):
                print(f"CLEANUP PROBLEM: {p}", file=sys.stderr)
            raise
    text = log_path.read_bytes().decode("utf-8", errors="backslashreplace")
    plan = None
    if code == 0:
        try:
            plan = json.loads(plan_out.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            problems.append("the planner exited 0 without a readable result")
    elif code is not None:
        problems.append(f"the planner exited with code {code}")
    if problems:
        print("===== planner =====")
        print(text, end="" if text.endswith("\n") else "\n")
    return plan, problems


def tree_kill(proc):
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True, timeout=30)


def kill_tree(proc):
    """Stop a worker and its children; every step is bounded and independent. Returns the problems of the cleanup."""
    problems = []
    try:
        tree_kill(proc)
    except (OSError, subprocess.SubprocessError) as exc:
        problems.append(f"process tree kill of pid {proc.pid} failed: {exc!r}")
    try:
        proc.kill()
    except OSError as exc:
        problems.append(f"kill of pid {proc.pid} failed: {exc!r}")
    try:
        proc.wait(timeout=KILL_WAIT)
    except subprocess.TimeoutExpired:
        problems.append(f"pid {proc.pid} did not exit within {KILL_WAIT:g} s after the kill")
    return problems


def remove_work_folder(path, seconds=None, step=None):
    """Remove a work folder; returns None when it is gone, else the problem text (never raises for a removal error).

    A process that was just killed, or a child of it, can keep a file of the folder open for a moment after its parent has exited and
    the parent's own handles are closed (Windows: WinError 32 sharing violation, 5 access denied). Only those two errors are retried,
    every `step` seconds and for at most `seconds` (CLEANUP_WAIT, CLEANUP_STEP); any other error, and a folder still held after that,
    is returned at once so the run fails with it."""
    seconds = CLEANUP_WAIT if seconds is None else seconds
    step = CLEANUP_STEP if step is None else step
    deadline = time.monotonic() + seconds
    while True:
        try:
            shutil.rmtree(path)
            return None
        except OSError as exc:
            if not os.path.lexists(path):  # already gone (including a FileNotFoundError from a folder that vanished meanwhile)
                return None
            if getattr(exc, "winerror", None) not in (32, 5):
                return f"the work folder {path} could not be removed: {exc!r}"
            if time.monotonic() >= deadline:
                return f"the work folder {path} was still held after {seconds:g} s: {exc!r}"
            time.sleep(step)


def run_workers(bins, args, workdir, units, unfiltered=False, split=(), base_env=None, base_cwd=None):
    """Start one fresh process per bin and wait for all of them. Returns (results, logs, problems).

    Every worker starts from the invocation state: base_env (the environment) and base_cwd (the working directory) as the
    parent saw them before it imported any test module, never the state the parent's discovery left behind. When omitted they
    are read at call time (direct callers only; main always passes the snapshot)."""
    script = os.path.abspath(__file__)
    env = dict(os.environ if base_env is None else base_env, PYTHONIOENCODING="utf-8")
    cwd = os.getcwd() if base_cwd is None else base_cwd
    procs = []
    problems, results, logs = [], [], []
    try:
        for n, unit_names in enumerate(bins):
            plan_file = Path(workdir) / f"worker-{n + 1}.plan.json"
            plan_file.write_text(json.dumps({"units": unit_names, "ids": [i for u in unit_names for i in units[u]],
                                             "unfiltered": unfiltered, "split": list(split)}), encoding="utf-8")
            result_file = Path(workdir) / f"worker-{n + 1}.result.json"
            log_path = Path(workdir) / f"worker-{n + 1}.log"
            log = open(log_path, "wb")
            cmd = [sys.executable, "-B", script, "--worker", str(plan_file), "--result", str(result_file), "--start-dir", args.start_dir,
                   "--pattern", args.pattern]
            try:
                proc = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, env=env, cwd=cwd)
            except BaseException:
                log.close()
                raise
            procs.append((proc, log, log_path, result_file))
        deadline = time.monotonic() + args.timeout
        for n, (proc, log, log_path, result_file) in enumerate(procs):
            try:
                code = proc.wait(timeout=max(0.0, deadline - time.monotonic()))
            except subprocess.TimeoutExpired:
                problems += kill_tree(proc)
                problems.append(f"worker {n + 1} timed out after {args.timeout:g} s")
                code = None
            log.close()
            logs.append(log_path.read_bytes().decode("utf-8", errors="backslashreplace"))
            res = None
            if result_file.is_file():
                try:
                    res = json.loads(result_file.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    res = None
            if code is not None and code != 0:
                kind = "exited with code" if code == 1 else "crashed with exit code"
                problems.append(f"worker {n + 1} {kind} {code}")
            elif code is not None and res is None:
                problems.append(f"worker {n + 1} exited {code} without a result file")
            results.append(res)
    except BaseException:
        for proc, log, _path, _result in procs:
            if proc.poll() is None:
                for p in kill_tree(proc):
                    print(f"CLEANUP PROBLEM: {p}", file=sys.stderr)
            log.close()
        raise
    return results, logs, problems


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--workers", type=int, default=min(8, os.cpu_count() or 1))
    ap.add_argument("--start-dir", default=DEFAULT_START)
    ap.add_argument("--pattern", default=DEFAULT_PATTERN)
    ap.add_argument("--weights", help="class weights file; default <start-dir>/test-weights.json")
    ap.add_argument("--shard-classes", help="modules that may be split by class; default <start-dir>/test-shard-classes.json")
    ap.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT, help="seconds for the whole run of the workers")
    ap.add_argument("--serial-classes", nargs="*", default=[], metavar="MODULE.CLASS",
                    help="classes that run together in one extra dedicated worker (timing-sensitive classes)")
    ap.add_argument("--show-logs", action="store_true", help="print every worker log, not only the logs of failed workers")
    ap.add_argument("--worker", help=argparse.SUPPRESS)
    ap.add_argument("--plan-only", help=argparse.SUPPRESS)
    ap.add_argument("--result", help=argparse.SUPPRESS)
    args = ap.parse_args(argv)
    invocation_env, invocation_cwd = dict(os.environ), os.getcwd()  # before any test-module import can change them
    use_cwd_import_path()
    if args.worker or args.plan_only:
        if not args.result:
            ap.error("--worker and --plan-only need --result")
        return planner_main(args) if args.plan_only else worker_main(args)
    if args.workers < 1 or args.timeout <= 0:
        ap.error("--workers must be at least 1 and --timeout positive")
    # Pin every path-dependent input now, against the invocation cwd, and read the declarations at this moment. The parent
    # never imports a test module, so nothing it resolves later can depend on what a test module did at import.
    start_dir = os.path.normpath(os.path.join(invocation_cwd, args.start_dir))
    shard_path = os.path.normpath(os.path.join(invocation_cwd, args.shard_classes or os.path.join(start_dir, SHARD_FILE)))
    weights_path = os.path.normpath(os.path.join(invocation_cwd, args.weights or os.path.join(start_dir, "test-weights.json")))
    shard_modules, class_weights = sorted(load_shard_classes(shard_path)), load_weights(weights_path)
    args.start_dir = start_dir
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(errors="backslashreplace")
    started = time.monotonic()
    units, unit_classes, manifest, problems, ids, split, kind, fallback = {}, {}, {}, [], [], [], "nodes", []
    plan_dir, plan_cleanup = tempfile.mkdtemp(prefix="modops-plan-"), []
    try:
        plan, plan_problems = run_planner({"start_dir": start_dir, "pattern": args.pattern, "shard_modules": shard_modules},
                                          plan_dir, args.timeout, invocation_env, invocation_cwd)
    finally:  # bounded retry for a just-killed planner that still holds its log; a folder that stays held fails the run
        left = remove_work_folder(plan_dir)
        if left:
            plan_cleanup.append(left)
            print(f"CLEANUP PROBLEM: {left}", file=sys.stderr)
    problems += plan_problems + plan_cleanup
    if not plan_problems:  # every successful planner result is validated, JSON null and every other shape included
        units, unit_classes, manifest, bad = validate_plan(plan)
        problems += bad
        if not bad:
            problems += plan["problems"]
            ids, split, kind, fallback = plan["ids"], plan["split"], plan["kind"], plan["fallback"]
            if not manifest:  # the validated manifest equals the ids: no ids means nothing would run
                problems.append("the plan holds no tests (zero tests is never OK)")
    units, unit_classes, manifest = units or {}, unit_classes or {}, manifest or {}
    sizes = {u: len(v) for u, v in units.items()}
    class_to_unit = {c: u for u, cs in unit_classes.items() for c in cs}
    serial = set()
    for name in args.serial_classes:
        unit = name if name in units else class_to_unit.get(name)
        if unit is None:
            problems.append(f"--serial-classes names no discovered class: {name}")
        else:
            serial.add(unit)
    bins = []
    if fallback and not problems:
        bins = [sorted(units)]
        problems += check_partition(sizes, bins)
        what = "custom suite nodes found" if kind == "nodes" else "tree is not a default-loader tree"
        print(f"FALLBACK: {what} ({'; '.join(fallback[:5])}{' ...' if len(fallback) > 5 else ''}); "
              "running the original unfiltered discovered suite in one worker, as the serial command does")
    elif not problems:
        class_sizes = collections.Counter(c for _i, (_m, c) in manifest.items())
        weights = unit_weights(unit_classes, class_sizes, class_weights)
        serial = sorted(serial)
        rest = {u: n for u, n in sizes.items() if u not in serial}
        bins = partition(rest, weights, args.workers) if rest else []
        if serial:
            bins.append(serial)
        problems += check_partition(sizes, bins)
        print(f"PLAN: {len(units)} units, split modules: {', '.join(split) if split else 'none'}")
        for n, b in enumerate(bins):
            shown = ", ".join(b[:6]) + (" ..." if len(b) > 6 else "")
            print(f"PLAN: worker {n + 1}: {len(b)} units, {sum(sizes[u] for u in b)} tests: {shown}")
    results, logs = [], []
    if not problems:
        workdir, work_cleanup = tempfile.mkdtemp(prefix="modops-tests-"), []
        try:
            results, logs, run_problems = run_workers(bins, args, workdir, units, unfiltered=bool(fallback), split=split,
                                                       base_env=invocation_env, base_cwd=invocation_cwd)
        finally:  # run_workers has waited for each killed worker and closed every log; a child of it may still hold one (F-runner-2)
            left = remove_work_folder(workdir)
            if left:
                work_cleanup.append(left)
                print(f"CLEANUP PROBLEM: {left}", file=sys.stderr)
        assigned = [[i for u in b for i in units[u]] for b in bins]
        problems += run_problems + work_cleanup
        problems += check_results(ids, results, manifest, assigned)
    counts = totals(results)
    ok, line = verdict(counts, problems)
    failed_workers = {n for n, res in enumerate(results) if not valid_result(res) or res["failures"] or res["errors"] or res["unexpected_successes"]}
    for n, text in enumerate(logs):
        if args.show_logs or n in failed_workers or problems:
            print(f"===== worker {n + 1}/{len(logs)} ({len(bins[n])} units) =====")
            print(text, end="" if text.endswith("\n") else "\n")
    for p in problems:
        print(f"RUN PROBLEM: {p}", file=sys.stderr)
    ran = sum(len(r["ran"]) for r in results if valid_result(r))
    print("-" * 70)
    print(f"Ran {ran} tests in {time.monotonic() - started:.3f}s ({len(bins)} workers)")
    print()
    print(line)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

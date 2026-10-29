"""S4 uses synthetic evidence only; none of these claims qualify a real mod."""
import contextlib
import io
import tempfile
import copy
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from mo2fixture import modops, run
import test_modops_catalog as intake
import test_modops_supported_runtime as runtime_fixture
import test_modops_performance_target as performance

catalog = intake.catalog
H = catalog.digest("synthetic selection evidence")
VOLUME = catalog.digest("synthetic volume")
OTHER_VOLUME = catalog.digest("other synthetic volume")
GIB = 2**30


def resources(frame=0, ram=0, vram=0, page=0, disk=0):
    return {"frame_ms": frame, "ram_bytes": ram, "vram_bytes": vram, "pagefile_bytes": page,
            "volumes": {VOLUME: {k: disk for k in catalog.PEAK_KINDS}}}


def context(low=False):
    inv, facts, matrix = runtime_fixture.fixture()
    if low:
        gpu = performance._hw.FakeProbe().adapter_rows[0] | {"vram_bytes": 4 * GIB}
        inv = performance.machine(adapter_rows=[gpu], ram=8 * GIB)
    bound = runtime_fixture.runtime.supported_inventory(inv, facts, matrix)
    row = matrix["games"][0]
    baseline = {"status": "measured", "machine_sha256": inv["fingerprint"]["sha256"],
                "runtime_row_sha256": catalog.digest(row), "evidence_sha256": H,
                "resources": resources(frame=1, ram=GIB, vram=GIB, page=GIB, disk=100),
                "volumes": {VOLUME: {"free_bytes": 100 * GIB, "evidence_sha256": H}},
                "pagefile": {"configuration_sha256": catalog.digest(facts["pagefile"]),
                             "available_bytes": 4 * GIB, "evidence_sha256": H}}
    return {"schema": "modops.selection-request.v1", "inventory": inv, "supported": bound, "matrix": matrix,
            "baseline": baseline, "variants": [], "categories": ["texture"], "pins": {}, "search_limit": 10000}


def seal(value):
    value["sha256"] = catalog.digest({k: v for k, v in value.items() if k != "sha256"})
    return value


def variant(contexts, name="high", score=90, vram=5 * GIB, category="texture"):
    source = intake.candidate()
    source["source"]["retrieval"] = {"route": "https", "url": "https://example.org/mod/v1/" + name + ".zip"}
    source["file"].update(id=name, name=name + ".zip", sha256=catalog.digest(name))
    source["rights"]["files"] = [{"id": name, "sha256": source["file"]["sha256"]}]
    source["scan"]["sha256"] = source["file"]["sha256"]
    options = {"texture": 4096 if name == "high" else 1024, "language": "english", "animation": "none", "physics": "none",
               "configuration_sha256": catalog.digest(name + "-ini"), "content_sha256": catalog.digest(name + "-content")}
    value = {"source": source, "category": category, "family": category, "options": options,
             "compatibility": {"status": "qualified", "basis": "publisher", "runtime_row_sha256": catalog.digest(contexts[0]["matrix"]["games"][0]),
                               "evidence_sha256": H, "native_mappings": []},
             "rights": {"source_sha256": catalog.digest(source), "evidence": {"url": "https://example.org/mod/v1/license", "sha256": H},
                        "decisions": {k: "allowed" for k in catalog.SELECTION_RIGHTS}},
             "operations": ["retrieve", "install"], "safety": {"status": "qualified", "evidence_sha256": H, "cost": "free"},
             "ranking": {"scores": {k: score for k in catalog.POLICY_ORDER}, "reviewed_on": "2026-01-03", "evidence_sha256": H},
             "costs": [], "dependencies": [], "conflicts": []}
    for ctx in contexts:
        value["costs"].append({"machine_sha256": ctx["baseline"]["machine_sha256"], "runtime_row_sha256": ctx["baseline"]["runtime_row_sha256"],
                               "options_sha256": catalog.digest(options), "baseline_sha256": catalog.digest(ctx["baseline"]),
                               "evidence_sha256": H, "status": "measured", "resources": resources(frame=1, ram=GIB, vram=vram, page=GIB, disk=100)})
    return seal(value)


def fixture():
    high, low = context(), context(True)
    values = [variant([high, low]), variant([high, low], "low", 70, GIB)]
    high["variants"], low["variants"] = copy.deepcopy(values), copy.deepcopy(values)
    return high, low


def rebind_cost(value, request):
    value["rights"]["source_sha256"] = catalog.digest(value["source"])
    for cost in value["costs"]:
        if cost["machine_sha256"] == request["baseline"]["machine_sha256"]:
            cost["baseline_sha256"] = catalog.digest(request["baseline"])
            cost["options_sha256"] = catalog.digest(value["options"])
    return seal(value)


def change(value, path, replacement):
    for key in path[:-1]:
        value = value[key]
    value[path[-1]] = replacement


class SelectionTests(unittest.TestCase):
    def selected(self, request):
        result = catalog.select(modops, request)
        self.assertEqual(result["status"], "SELECTED_UNSEALED", result)
        return result

    def test_same_candidates_choose_per_hardware_plan(self):
        high, low = fixture()
        self.assertEqual(self.selected(high)["selected"], [high["variants"][0]["sha256"]])
        self.assertEqual(self.selected(low)["selected"], [low["variants"][1]["sha256"]])
        self.assertNotEqual(self.selected(high)["sha256"], self.selected(low)["sha256"])

    def test_reordered_inputs_keep_proposal_deterministic(self):
        request, _ = fixture()
        before = catalog.canonical(self.selected(request))
        request["variants"].reverse()
        request = json.loads(json.dumps(request, sort_keys=True))
        self.assertEqual(before, catalog.canonical(self.selected(request)))

    def test_unknown_cost_or_compatibility_is_not_zero(self):
        for path, value in [(('costs',), []), (('costs', 0, 'resources', 'ram_bytes'), None),
                            (('compatibility', 'status'), 'unknown'), (('safety', 'status'), 'unknown'),
                            (('rights', 'decisions', 'install'), 'unknown')]:
            with self.subTest(path=path):
                request, _ = fixture()
                change(request['variants'][0], path, value)
                seal(request['variants'][0])
                result = self.selected(request)
                self.assertEqual(result['selected'], [request['variants'][1]['sha256']])
                self.assertEqual(result['excluded'][0]['reason'], 'VARIANT_INELIGIBLE')

    def test_exact_tie_requires_owner_pin(self):
        request, _ = fixture()
        request['variants'][1]['ranking'] = copy.deepcopy(request['variants'][0]['ranking'])
        seal(request['variants'][1])
        result = catalog.select(modops, request)
        self.assertEqual(result['reasons'], ['EXACT_TIE_REQUIRES_PIN'])
        self.assertEqual(result['selected'], [])
        self.assertEqual({r['sha256'] for r in result['excluded']}, {v['sha256'] for v in request['variants']})
        request['pins'] = {'texture': request['variants'][1]['sha256']}
        self.assertEqual(self.selected(request)['selected'], [request['variants'][1]['sha256']])

    def test_ineligible_pin_is_refused(self):
        for kind in ('unknown', 'cost', 'rights', 'category'):
            request, low = fixture()
            if kind == 'cost':
                request = low
            if kind == 'rights':
                request['variants'][0]['rights']['decisions']['install'] = 'restricted'
                seal(request['variants'][0])
            if kind == 'category':
                request['variants'][0]['category'] = 'other'
                seal(request['variants'][0])
            request['pins'] = {'texture': H if kind == 'unknown' else request['variants'][0]['sha256']}
            self.assertEqual(catalog.select(modops, request)['reasons'], ['PIN_INELIGIBLE'])

    def test_dependency_cycle_or_unmatched_requirement_excludes(self):
        request = context()
        child = variant([request], 'child', 50, GIB, 'library')
        parent = variant([request], 'parent', 90, GIB)
        requirement = {'id': 'child', 'release': 'v1', 'version': '1.0',
                       'evidence': {'url': 'https://example.org/mod/v1/requirements', 'sha256': H}}
        parent['source']['dependencies']['requirements'] = [requirement]
        parent['dependencies'] = [{'requirement': requirement, 'variant_sha256': child['sha256']}]
        rebind_cost(parent, request)
        request.update(categories=['texture', 'library'], variants=[parent, child])
        self.assertEqual(set(self.selected(request)['selected']), {parent['sha256'], child['sha256']})
        omitted = copy.deepcopy(request)
        omitted['categories'] = ['texture']
        self.assertEqual(catalog.select(modops, omitted)['reasons'], ['NO_FEASIBLE_SELECTION'])
        for target in (H, parent['sha256']):
            broken = copy.deepcopy(request)
            broken['variants'][0]['dependencies'][0]['variant_sha256'] = target
            seal(broken['variants'][0])
            self.assertEqual(catalog.select(modops, broken)['selected'], [])
        broken = copy.deepcopy(request)
        broken['variants'][0]['dependencies'][0]['requirement']['version'] = '2.0'
        rebind_cost(broken['variants'][0], broken)
        self.assertEqual(catalog.select(modops, broken)['reasons'], ['NO_FEASIBLE_SELECTION'])

    def test_dependency_graph_rejects_cycle_before_recursing(self):
        request = context()
        value = variant([request])
        requirement = {'id': 'high', 'release': 'v1', 'version': '1.0',
                       'evidence': {'url': 'https://example.org/mod/v1/requirements', 'sha256': H}}
        # Graph algorithm consumes already-validated identities; isolate its cycle
        # invariant without trying to manufacture a SHA256 fixed point.
        value['dependencies'] = [{'requirement': requirement, 'variant_sha256': H}]
        try:
            catalog._selection_closure(H, {H: value}, {}, set())
            code = 'ADMITTED'
        except Exception as exc:
            code = str(exc) if isinstance(exc, catalog.CatalogError) else type(exc).__name__
        self.assertEqual(code, 'DEPENDENCY_CYCLE')

    def test_omitted_source_requirement_excludes_variant(self):
        request, _ = fixture()
        value = request['variants'][0]
        value['source']['dependencies']['requirements'] = [
            {'id': 'missing', 'release': 'v1', 'version': '1.0',
             'evidence': {'url': 'https://example.org/mod/v1/requirements', 'sha256': H}}]
        rebind_cost(value, request)
        self.assertEqual(self.selected(request)['selected'], [request['variants'][1]['sha256']])

    def test_performance_objective_bounds_candidate_set(self):
        request, _ = fixture()
        request['variants'][0]['costs'][0]['resources']['frame_ms'] = request['inventory']['objective']['effective_budget_ms']
        seal(request['variants'][0])
        self.assertEqual(self.selected(request)['selected'], [request['variants'][1]['sha256']])
        request['variants'][1]['costs'][0]['resources']['frame_ms'] = 100
        seal(request['variants'][1])
        self.assertEqual(catalog.select(modops, request)['reasons'], ['NO_FEASIBLE_SELECTION'])

    def test_plan_remains_unsealed_without_tool_hashes(self):
        request, _ = fixture()
        result = self.selected(request)
        self.assertEqual((result['authority'], result['tool_manifests_bound'], result['runtime_accepted']), ('NONE', False, False))
        self.assertEqual(result['sha256'], catalog.digest({k: v for k, v in result.items() if k != 'sha256'}))

    def test_texture_and_ini_variants_are_distinct_candidates(self):
        request, _ = fixture()
        first = self.selected(request)['sha256']
        for option, value in [('texture', 2048), ('configuration_sha256', H), ('language', 'zh-tw'), ('animation', 'example'), ('physics', 'example')]:
            changed = copy.deepcopy(request)
            changed['variants'][0]['options'][option] = value
            seal(changed['variants'][0])
            self.assertEqual(self.selected(changed)['selected'], [changed['variants'][1]['sha256']])
            rebind_cost(changed['variants'][0], changed)
            self.assertNotEqual(self.selected(changed)['sha256'], first)
        changed = copy.deepcopy(request)
        changed['matrix']['games'][0]['qualification_sha256'] = H
        self.assertEqual(catalog.select(modops, changed)['reasons'], ['MACHINE_BINDING_MISMATCH'])
        changed = copy.deepcopy(request)
        changed['inventory']['primary_gpu']['driver_version'] = '99'
        self.assertEqual(catalog.select(modops, changed)['reasons'], ['FINGERPRINT_MISMATCH'])

    def test_pagefile_and_per_volume_peak_cost_are_bound(self):
        request, _ = fixture()
        for field in ('ram_bytes', 'vram_bytes', 'pagefile_bytes'):
            bad = copy.deepcopy(request)
            bad['variants'][0]['costs'][0]['resources'][field] = 2**45
            seal(bad['variants'][0])
            self.assertEqual(self.selected(bad)['selected'], [bad['variants'][1]['sha256']])
        bad = copy.deepcopy(request)
        bad['variants'][0]['costs'][0]['resources']['volumes'][VOLUME]['rollback'] = 101 * GIB
        seal(bad['variants'][0])
        self.assertEqual(self.selected(bad)['selected'], [bad['variants'][1]['sha256']])
        result = self.selected(request)
        self.assertEqual(result['projection']['volumes'][VOLUME]['peak_bytes'], 1600)
        bad = copy.deepcopy(request)
        bad['baseline']['pagefile']['configuration_sha256'] = H
        self.assertEqual(catalog.select(modops, bad)['reasons'], ['PAGEFILE_UNKNOWN'])
        # Separate volume capacity cannot be pooled with another disk.
        bad = copy.deepcopy(request)
        bad['baseline']['volumes'][OTHER_VOLUME] = {'free_bytes': 10, 'evidence_sha256': H}
        bad['baseline']['resources']['volumes'][OTHER_VOLUME] = {k: 0 for k in catalog.PEAK_KINDS}
        for v in bad['variants']:
            v['costs'][0]['resources']['volumes'][OTHER_VOLUME] = {k: 2 for k in catalog.PEAK_KINDS}
            rebind_cost(v, bad)
        self.assertEqual(catalog.select(modops, bad)['reasons'], ['NO_FEASIBLE_SELECTION'])

    def test_stale_runtime_guide_is_not_compatibility_evidence(self):
        request, _ = fixture()
        request['variants'][0]['compatibility']['basis'] = 'guide'
        seal(request['variants'][0])
        self.assertEqual(self.selected(request)['selected'], [request['variants'][1]['sha256']])

    def test_popularity_and_endorsements_do_not_change_rank(self):
        request, _ = fixture()
        for field in ('endorsements', 'popularity'):
            bad = copy.deepcopy(request)
            bad['variants'][1][field] = 10**9
            seal(bad['variants'][1])
            with self.assertRaisesRegex(catalog.CatalogError, "^SHAPE_INVALID$"):
                catalog.select(modops, bad)

    def test_mirror_conflict_cannot_hide_in_ineligible_variant(self):
        request, _ = fixture()
        mirror = copy.deepcopy(request['variants'][0])
        mirror['source']['rights']['acquire'] = 'restricted'
        rebind_cost(mirror, request)
        request['variants'].append(mirror)
        result = self.selected(request)
        self.assertEqual(result['selected'], [request['variants'][1]['sha256']])
        self.assertIn('MIRROR_EVIDENCE_CONFLICT', [e['reason'] for e in result['excluded']])

    def test_conflicts_and_family_and_search_bound_refuse(self):
        request = context()
        a = variant([request], 'a', 80, GIB)
        b = variant([request], 'b', 80, GIB, 'lighting')
        request.update(categories=['texture', 'lighting'], variants=[a, b])
        self.selected(request)
        b['conflicts'] = [a['sha256']]
        seal(b)
        self.assertEqual(catalog.select(modops, request)['reasons'], ['NO_FEASIBLE_SELECTION'])
        b['conflicts'] = []
        b['family'] = a['family']
        seal(b)
        self.assertEqual(catalog.select(modops, request)['reasons'], ['NO_FEASIBLE_SELECTION'])
        b['family'] = 'lighting'
        seal(b)
        request['search_limit'] = 1
        self.assertEqual(catalog.select(modops, request)['reasons'], ['SEARCH_LIMIT_EXCEEDED'])

    def test_source_operation_rights_are_not_overridden(self):
        request, _ = fixture()
        v = request['variants'][0]
        v['source']['rights']['translate'] = 'restricted'
        v['operations'].append('translate')
        rebind_cost(v, request)
        self.assertEqual(self.selected(request)['selected'], [request['variants'][1]['sha256']])

    def test_refusal_codes_preserve_unknown_evidence_boundaries(self):
        # These contract diagnostics distinguish missing identity, unsafe permission,
        # and unavailable measured resources, so callers can collect the right evidence.
        checks = [
            (('schema',), 'other', 'SELECTION_SCHEMA_INVALID'),
            (('supported', 'status'), 'UNKNOWN', 'MACHINE_NOT_QUALIFIED'),
            (('inventory', 'objective', 'status'), 'UNKNOWN', 'MACHINE_BINDING_MISMATCH'),
            (('inventory', 'primary_gpu', 'vram_bytes'), 8 * GIB, 'FINGERPRINT_MISMATCH'),
            (('inventory', 'storage', 'free_bytes_min'), None, 'OBJECTIVE_MISMATCH'),
            (('baseline', 'status'), 'unknown', 'BASELINE_UNBOUND'),
            (('baseline', 'volumes'), {}, 'VOLUMES_UNKNOWN'),
            (('baseline', 'volumes', VOLUME, 'free_bytes'), None, 'VOLUME_FREE_UNKNOWN'),
            (('baseline', 'pagefile', 'available_bytes'), None, 'PAGEFILE_UNKNOWN'),
            (('baseline', 'resources', 'frame_ms'), None, 'RESOURCE_UNKNOWN'),
            (('baseline', 'resources', 'volumes'), {}, 'VOLUME_COST_UNKNOWN'),
            (('baseline', 'resources', 'volumes', VOLUME, 'rollback'), None, 'PEAK_COST_UNKNOWN'),
            (('categories',), [], 'CATEGORIES_INVALID'),
            (('pins',), {'texture': 'unknown'}, 'PINS_INVALID'),
            (('search_limit',), 0, 'SEARCH_LIMIT_INVALID'),
            (('variants',), None, 'VARIANTS_INVALID')]
        for path, replacement, code in checks:
            with self.subTest(path=path):
                request, _ = fixture()
                change(request, path, replacement)
                if code in {"SELECTION_SCHEMA_INVALID", "CATEGORIES_INVALID", "SEARCH_LIMIT_INVALID", "VARIANTS_INVALID"}:
                    with self.assertRaisesRegex(catalog.CatalogError, "^" + code + "$"):
                        catalog.select(modops, request)
                else:
                    result = catalog.select(modops, request)
                    self.assertEqual(result['reasons'], [code])
                    self.assertEqual(result['status'], 'UNKNOWN')
        request, _ = fixture()
        request['baseline']['volumes']['unknown'] = request['baseline']['volumes'].pop(VOLUME)
        with self.assertRaisesRegex(catalog.CatalogError, "^VOLUME_ID_INVALID$"):
            catalog.select(modops, request)

    def test_variant_refusals_distinguish_missing_or_unbound_claims(self):
        checks = [
            (('sha256',), H, 'VARIANT_HASH_MISMATCH'),
            (('source', 'rights', 'acquire'), 'unknown', 'SOURCE_NOT_ELIGIBLE'),
            (('category',), 'private/path', 'VARIANT_ID_INVALID'),
            (('options', 'configuration_sha256'), 'unknown', 'OPTIONS_UNKNOWN'),
            (('compatibility', 'status'), 'unknown', 'COMPATIBILITY_UNKNOWN'),
            (('compatibility', 'native_mappings'), None, 'NATIVE_MAPPING_UNKNOWN'),
            (('compatibility', 'native_mappings'), [H], 'NATIVE_MAPPING_UNQUALIFIED'),
            (('rights', 'source_sha256'), H, 'OPERATION_RIGHTS_UNBOUND'),
            (('rights', 'decisions', 'install'), 'unknown', 'OPERATION_RIGHT_NOT_ALLOWED'),
            (('safety', 'cost'), 'paid', 'INSTALLATION_UNSAFE'),
            (('ranking', 'scores', 'quality'), None, 'RANKING_UNKNOWN'),
            (('costs',), [], 'COST_UNKNOWN'),
            (('costs', 0, 'machine_sha256'), 'unknown', 'COST_IDENTITY_INVALID'),
            (('costs', 0, 'machine_sha256'), H, 'COST_UNKNOWN'),
            (('costs',), None, 'COST_UNKNOWN'),
            (('costs', 0, 'status'), 'unknown', 'COST_UNBOUND'),
            (('dependencies',), None, 'DEPENDENCY_UNKNOWN'),
            (('dependencies',), [{'requirement': {}, 'variant_sha256': H}], 'DEPENDENCY_UNBOUND'),
            (('conflicts',), None, 'CONFLICTS_UNKNOWN')]
        for path, replacement, code in checks:
            with self.subTest(path=path):
                request, _ = fixture()
                value = request['variants'][0]
                change(value, path, replacement)
                if path != ('sha256',):
                    seal(value)
                try:
                    catalog._selection_variant(value, request['matrix']['games'][0], request['baseline'])
                    observed = 'ADMITTED'
                except Exception as exc:
                    observed = str(exc) if isinstance(exc, catalog.CatalogError) else type(exc).__name__
                self.assertEqual(observed, code)

    def test_cli_stdout_proposal_and_report_refusal_preserve_files(self):
        request, _ = fixture()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, report = root / 'input.json', root / 'report.json'
            source.write_bytes(catalog.canonical(request))
            report.write_bytes(b'preserved')
            output, errors = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
                code = run(['select-candidates', '--input', str(source)])
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(output.getvalue()), self.selected(request))
            before = {p.name: p.read_bytes() for p in root.iterdir()}
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(errors):
                code = run(['--report', str(report), 'select-candidates', '--input', str(source)])
            self.assertEqual(code, 1)
            self.assertEqual({p.name: p.read_bytes() for p in root.iterdir()}, before)

    def test_cli_malformed_input_never_echoes_private_values(self):
        request, _ = fixture()
        oversized = catalog.canonical(request) + b' ' * (16 << 20)
        for body in (b'{"secret":"do-not-echo","secret":1}', b'{"value":NaN}', oversized):
            with tempfile.TemporaryDirectory() as directory:
                source = Path(directory) / 'private-input.json'
                source.write_bytes(body)
                output, errors = io.StringIO(), io.StringIO()
                with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
                    code = run(['select-candidates', '--input', str(source)])
                self.assertEqual(code, 1)
                self.assertEqual(output.getvalue(), '')
                self.assertNotIn('do-not-echo', errors.getvalue())
                self.assertNotIn(str(source), errors.getvalue())

    def test_unsupported_source_adapter_is_not_eligible(self):
        request, _ = fixture()
        value = request['variants'][0]
        value['source']['source']['retrieval'] = {'route': 'unreviewed-scraper'}
        rebind_cost(value, request)
        result = self.selected(request)
        self.assertEqual(result['selected'], [request['variants'][1]['sha256']])
        self.assertEqual(result['excluded'], [{'sha256': catalog.digest(value), 'reason': 'SOURCE_NOT_ELIGIBLE'}])

    def test_different_runtime_row_excludes_compatibility_claim(self):
        request, _ = fixture()
        value = request['variants'][0]
        value['compatibility']['runtime_row_sha256'] = H
        seal(value)
        result = self.selected(request)
        self.assertEqual(result['selected'], [request['variants'][1]['sha256']])
        self.assertEqual(result['excluded'], [{'sha256': catalog.digest(value), 'reason': 'VARIANT_INELIGIBLE'}])

    def test_public_selection_excludes_two_node_dependency_cycle(self):
        request = context()
        first = variant([request], 'first', 80, GIB, 'texture')
        second = variant([request], 'second', 80, GIB, 'lighting')
        keys = (catalog.digest('cycle-first'), catalog.digest('cycle-second'))
        for value, target, key, target_key in ((first, second, keys[0], keys[1]),
                                               (second, first, keys[1], keys[0])):
            requirement = {'id': target['source']['file']['id'], 'release': 'v1', 'version': '1.0',
                           'evidence': {'url': 'https://example.org/mod/v1/requirements', 'sha256': H}}
            value['source']['dependencies']['requirements'] = [requirement]
            value['dependencies'] = [{'requirement': requirement, 'variant_sha256': target_key}]
            value['rights']['source_sha256'] = catalog.digest(value['source'])
            value['sha256'] = key
        # Mutually hash-bound bodies require a SHA256 fixed point. Substitute only
        # these two body digests; all validation, S3 admission and graph traversal
        # run through select(), with actual first -> second -> first edges.
        bodies = {catalog.canonical({k: v for k, v in value.items() if k != 'sha256'}): key
                  for value, key in ((first, keys[0]), (second, keys[1]))}
        original_digest = catalog.digest
        def graph_digest(value):
            return bodies.get(catalog.canonical(value)) or original_digest(value)
        request.update(categories=['texture', 'lighting'], variants=[first, second])
        with patch.object(catalog, 'digest', side_effect=graph_digest):
            result = catalog.select(modops, request)
        self.assertEqual(result['status'], 'UNKNOWN')
        self.assertEqual(result['selected'], [])
        self.assertEqual(result['excluded'], [{'sha256': key, 'reason': 'DEPENDENCY_CYCLE_OR_UNMATCHED'}
                                               for key in sorted(keys)])

    def test_missing_evidence_ties_and_pins_are_unknown(self):
        for case in ('baseline', 'cost', 'tie', 'pin'):
            with self.subTest(case=case):
                request, _ = fixture()
                if case == 'baseline':
                    request['baseline']['status'] = 'unknown'
                elif case == 'cost':
                    request['variants'] = request['variants'][:1]
                    request['variants'][0]['costs'] = []
                    seal(request['variants'][0])
                elif case == 'tie':
                    request['variants'][1]['ranking'] = copy.deepcopy(request['variants'][0]['ranking'])
                    seal(request['variants'][1])
                else:
                    request['pins'] = {'texture': H}
                result = catalog.select(modops, request)
                self.assertEqual((result['status'], result['selected']), ('UNKNOWN', []))

    def test_only_matrix_failures_are_not_qualified(self):
        for part, field, value in (('os', 'build', '10.0.1'), ('game', 'runtime', '1.0.0')):
            request, _ = fixture()
            facts = copy.deepcopy(request['supported']['binding']['runtime'])
            facts[part][field] = value
            request['supported'] = runtime_fixture.runtime.supported_inventory(request['inventory'], facts, request['matrix'])
            result = catalog.select(modops, request)
            self.assertEqual((result['status'], result['reasons']), ('NOT_QUALIFIED', ['RUNTIME_NOT_QUALIFIED']))
            self.assertEqual(result['selected'], [])

    def test_inventory_shape_refuses_before_s1_helpers(self):
        for field in (None, 'objective', 'memory', 'storage', 'primary_gpu', 'primary_display', 'cpu', 'fingerprint', 'tier'):
            with self.subTest(field=field):
                request, _ = fixture()
                if field is None:
                    request['inventory'] = 'x'
                else:
                    request['inventory'][field] = 'x'
                with patch.object(runtime_fixture.runtime, 'supported_inventory', side_effect=AssertionError('S1 helper called')):
                    with self.assertRaisesRegex(catalog.CatalogError, '^INVENTORY_SHAPE_INVALID$'):
                        catalog.select(modops, request)

    def test_cli_structure_overflow_and_evidence_have_distinct_exits(self):
        request, _ = fixture()
        malformed = copy.deepcopy(request)
        malformed['inventory']['objective'] = 'x'
        evidence = copy.deepcopy(request)
        evidence['baseline']['status'] = 'unknown'
        variant_shape = copy.deepcopy(request)
        variant_shape['variants'][0]['options'] = 'x'
        seal(variant_shape['variants'][0])
        pin_shape = copy.deepcopy(request)
        pin_shape['pins'] = []
        operation_shape = copy.deepcopy(request)
        operation_shape['variants'][0]['operations'] = [{}]
        seal(operation_shape['variants'][0])
        cases = [(b'[]', 1), (b'{}', 1), (catalog.canonical(malformed), 1),
                 (catalog.canonical(variant_shape), 1), (catalog.canonical(pin_shape), 1),
                 (catalog.canonical(operation_shape), 1), (catalog.canonical(evidence), 3)]
        # A finite parse with this field would remain selectable. Overflow must
        # fail in the JSON reader even when the numeric field is not ranked.
        numeric = copy.deepcopy(request)
        numeric['inventory']['memory']['ram_gib'] = 1.25
        valid = catalog.canonical(numeric)
        cases.extend([(valid, 0), (valid.replace(b'\"ram_gib\":1.25', b'\"ram_gib\":1e999'), 1),
                      (valid.replace(b'\"ram_gib\":1.25', b'\"ram_gib\":-1e999'), 1)])
        for body, expected in cases:
            with self.subTest(expected=expected, bytes=len(body)):
                with tempfile.TemporaryDirectory() as directory:
                    source = Path(directory) / 'input.json'
                    source.write_bytes(body)
                    output, errors = io.StringIO(), io.StringIO()
                    with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
                        code = run(['select-candidates', '--input', str(source)])
                    self.assertEqual(code, expected)
                    self.assertEqual(source.read_bytes(), body)
                    self.assertNotIn('Traceback', errors.getvalue())
                    self.assertNotIn(str(source), errors.getvalue())
                    if expected == 1:
                        self.assertEqual(output.getvalue(), '')
                    elif expected == 3:
                        self.assertEqual(json.loads(output.getvalue())['status'], 'UNKNOWN')

    def selection_cli(self, request):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / 'input.json'
            original = catalog.canonical(request)
            source.write_bytes(original)
            output, errors = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
                code = run(['select-candidates', '--input', str(source)])
            self.assertEqual(source.read_bytes(), original)
            self.assertNotIn('Traceback', errors.getvalue())
            self.assertNotIn(str(source), errors.getvalue())
            return code, json.loads(output.getvalue()) if output.getvalue() else None

    def test_matrix_malformation_is_structural_before_qualification(self):
        for value in ('x', None, [], {}, {'schema': 'unknown'}):
            with self.subTest(matrix=value):
                request, _ = fixture()
                request['matrix'] = value
                with self.assertRaisesRegex(catalog.CatalogError, '^MATRIX_SHAPE_INVALID$'):
                    catalog.select(modops, request)
                self.assertEqual(self.selection_cli(request), (1, None))

    def test_unbound_valid_matrix_is_unknown_not_runtime_rejection(self):
        for change_row in ('windows', 'game'):
            with self.subTest(row=change_row):
                request, _ = fixture()
                if change_row == 'windows':
                    request['matrix']['windows'] = []
                else:
                    request['matrix']['games'][0]['status'] = 'NOT_QUALIFIED'
                runtime_fixture.runtime.validate_matrix(request['matrix'])
                result = catalog.select(modops, request)
                self.assertEqual((result['status'], result['reasons'], result['selected']),
                                 ('UNKNOWN', ['MACHINE_BINDING_MISMATCH'], []))
                code, cli = self.selection_cli(request)
                self.assertEqual(code, 3)
                self.assertEqual(cli, result)

    def test_supported_and_volume_shapes_are_structural(self):
        locations = [
            (('supported',), 'SUPPORTED_SHAPE_INVALID'),
            (('baseline', 'volumes'), 'BASELINE_VOLUMES_SHAPE_INVALID'),
            (('baseline', 'resources', 'volumes'), 'RESOURCE_VOLUMES_SHAPE_INVALID'),
            (('variants', 0, 'costs', 0, 'resources', 'volumes'), 'RESOURCE_VOLUMES_SHAPE_INVALID'),
        ]
        for path, error in locations:
            for value in ('x', None, [], 7):
                with self.subTest(path=path, value=value):
                    request, _ = fixture()
                    change(request, path, value)
                    if path[0] == 'variants':
                        seal(request['variants'][0])
                    with self.assertRaisesRegex(catalog.CatalogError, '^' + error + '$'):
                        catalog.select(modops, request)
                    self.assertEqual(self.selection_cli(request), (1, None))

    def test_well_formed_unqualified_containers_remain_unknown(self):
        for path, value, reason in [
            (('supported',), {}, 'MACHINE_NOT_QUALIFIED'),
            (('supported', 'status'), 'UNKNOWN', 'MACHINE_NOT_QUALIFIED'),
            (('baseline', 'volumes'), {}, 'VOLUMES_UNKNOWN'),
            (('baseline', 'resources', 'volumes'), {}, 'VOLUME_COST_UNKNOWN'),
        ]:
            with self.subTest(path=path):
                request, _ = fixture()
                change(request, path, value)
                result = catalog.select(modops, request)
                self.assertEqual((result['status'], result['reasons'], result['selected']), ('UNKNOWN', [reason], []))
                code, cli = self.selection_cli(request)
                self.assertEqual(code, 3)
                self.assertEqual(cli, result)


if __name__ == '__main__':
    unittest.main()

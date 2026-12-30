import json, os, tempfile, time, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from fixture import TOOLS, pm, pn, po, put, rjson, rtxt, wjson, md, ae, ain, at
import fixture
import modops_done, modops_loggates, modops_conflict_patch, modops_ready
from modops_shared import mk, plk, gv, sub2
_jl = json.loads

def _jt(s):
    return tuple(_jl(s))
PG_BODY = {'BodySlide.receipt': 'fp1'}
CS_FILE = 'C:/MO2/mods/CS/SKSE/Plugins/CommunityShaders/SettingsUser.json'
PRE_PIDS = [101]
FINAL_PIDS = [202]
PGPATCHER_RECEIPT, CONFLICT_RECEIPT = (Path('mods/PGPatcher Output/.modops-generate.json'), Path('mods/ModOps - Conflict Patch/.modops-generate.json'))
CS_OK = _jl('{"changes":[{"file":"C:/MO2/mods/Other/EngineFixes.toml","key":"x"}],"notes":[],"dry_run":true}')
BUDGET = SimpleNamespace(record=lambda: {}, backup=None)
ALLOWLISTS = _jl('{"config/log-gate-allowlists.json":{"papyrus_stack_allowlist":[{"pattern":"x","script":"y","reason":"benign probe"}]},"config/texture-qa-allowli'
    'st.json":{"schema":"s","entries":[{"mod":"m","reason":"runtime screenshot"}]}}')

def conflict_summary(**override):
    s = modops_conflict_patch.summarize(_jl('{"analysis":{"conflict_records":5,"classes":{"A":5},"classes_sum":5,"invariant_ok":true,"errors":[],"records":[]},"items":[],"leveled":0,"pa'
        'rts":[],"skipped":[],"group_notes":[]}'))
    return {**s, 'vmad_fix': _jl('{"configured":1,"skipped":0,"invariant":true}'), **override}

def e4_wrap(**statuses):
    return modops_loggates.merge_e4({'status': 'PASS'}, {'papyrus': _jl('{"status":"PASS","signatures":[],"blocking_stack_blocks":0}'),
        'skse_inactive': _jl('{"status":"PASS","inactive":[]}'), 'engine_fixes_preload': _jl('{"status":"PASS","reason":"D3DX9_PRELOAD_OK"}'),
        'community_shaders': _jl('{"status":"PASS","reason":"CS_CLEAN_ACTIVE"}'), 'skse_cosave': _jl('{"status":"PASS","reason":"SKSE_PLUGIN_LIST_CLEAN"}'),
        **statuses})
good_go_report = lambda: mk('schema mode result game_pids pagefile new_game_e3', 'modops.verify.v1', 'VERIFY', 'VERIFY_PASS', list(PRE_PIDS),
    _jl('{"status":"REPORTED","commit_limit_gb":96.0}'), 'PASS')

def good_reports():
    return mk('modops-lod-run.json modops-lod-gates.json modops-lod-auto.json modops-loot.json modops-world.json modops-textures.json modops-finalscan.json'
        ' modops-e5.json modops-mcm-verify.json modops-newgame-e3.json modops-refcount.json modops-generator-ownership.json modops-autogen.json modop'
        's-skse-scan.json modops-masters.json modops-grass-auto.json modops-deleted-records.json', _jl('{"status":"CURRENT","fingerprint":"lodfp","pending":[]}'), _jl('{"status":"PASS","fingerprint":"lodfp","problems":[]}'), _jl('{"status":"CURRENT","input_fingerprint":"lodfp"}'), {'status': 'PASS'}, mk('status combat_qa perf log_gates visits', 'PASS', {'status': 'PASS'}, {'status': 'PASS'}, e4_wrap(), _jl('{"whiterun":{"status":"PASS"},"dungeon":{"status":"PASS"}}')), {'purple_gate': 'PASS'}, _jl('{"schema":"modops.finalscan.v1","ok":true,"counts":{"english_left":0,"japanese_left":0,"raw_keys":0,"translation_file_problems":0,"allowlist_problems":0}}'), _jl('{"merge_status":"GENERATED","winners":{"status":"PASS","skeleton":[{"winner":"XPMSSE"}]}}'), {'status': 'PASS'}, _jl('{"status":"PASS","cosave":{"status":"PASS"},"reload_cosave":{"status":"PASS"},"cosave_log":{"status":"PASS"}}'), _jl('{"status":"REPORT","total":1234,"spec_count":99,"missing":[],"unreadable":[]}'), _jl('{"schema":"modops.generator-ownership.v1","problems":[]}'), {'easynpc': {'status': 'CURRENT'}}, _jl('{"dlls":[{"mod":"SKSE","dll":"a.dll","status":"LOADED","effective":true,"winner":"SKSE"}],"unreadable_mods":[]}'), _jl('{"schema":"modops.masters.v1","deactivated":[],"missing_masters":[]}'), _jl('{"status":"DONE","fingerprint":"grassfp"}'), _jl('{"status":"WARN","udr":{"winning":3},"navmesh":{"winning_deleted":[],"official_winning_deleted":[{}]}}'))

class DoneReportTests(unittest.TestCase):

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.profile, self.mo2, self.catalogue, self.allow_root = (self.root / 'profile', self.root / 'mo2', self.root / 'catalogue.json',
            self.root / 'repo')
        self.profile.mkdir()
        for d in ('PGPatcher Output', 'ModOps - Conflict Patch'):
            md(self.mo2 / 'mods' / d)
        put(self.catalogue, '{}')
        self.ctx = SimpleNamespace(profile_dir=self.profile, mo2=self.mo2, catalogue=self.catalogue, ini=self.root / 'ini', game=self.root / 'game')
        self.reports = good_reports()
        for rel, data in ALLOWLISTS.items():
            p = self.allow_root / rel
            wjson(p, data)
        wjson(self.mo2 / PGPATCHER_RECEIPT, {'body_inputs': PG_BODY})
        self.write_conflict_receipt(conflict_summary())

    def tearDown(self):
        self._tmp.cleanup()

    def write_conflict_receipt(self, summary):
        wjson(self.mo2 / CONFLICT_RECEIPT, {'schema': 'r', 'summary': summary})

    def write_profile(self, overrides=None):
        for name, data in {**self.reports, **(overrides or {})}.items():
            p = self.profile / name
            p.unlink(missing_ok=True) if data is None else p.write_text(json.dumps(data), 'utf-8')

    def run_report(self, overrides=None, *, lod_fp='lodfp', body=PG_BODY, write_reports=True, go_report='good', go_started=None, pipeline_started=None,
        from_go=False, cs=CS_OK, grass_fp='grassfp', grass_cache='ALREADY_DONE', write=False, pending=(), grass_off=False, gate=lambda ctx,
        **kw: _jl('{"ready":true,"blockers":[],"checks":[]}')):
        if write_reports:
            self.write_profile(overrides)
        if go_report == 'good':
            go_report = good_go_report()
        with po(modops_done, '_current_lod_fingerprint', lod_fp), po(modops_done, '_current_body_fingerprints', body), po(modops_done,
            '_current_grass_fingerprint', grass_fp), po(modops_done, '_grass_cache_status', grass_cache), po(modops_done, 'grass_off',
            grass_off), po(modops_done, '_cs_dry_run', cs), pn(modops_done, '_rules', lambda name, ctx: dict(pending) if name == 'pending'
            and pending is not None else None), po(modops_ready, 'inputs', {}), pn(modops_ready, 'gate', gate), pn(modops_done, 'REPO_ROOT',
            self.allow_root):
            return modops_done.done_report(self.ctx, go_report, go_started=go_started, pipeline_started=pipeline_started, from_go=from_go, write=write)

    def row(self, report, rid):
        matches = [r for r in report['rows'] if r['id'] == rid]
        ae(len(matches), 1, rid)
        return matches[0]

    def assert_row(self, report, rid, status):
        row = self.row(report, rid)
        ae(row['status'], status, f"{rid}: {row['reason']}")
        ae(report['status'], 'DONE' if all((r['status'] == 'DONE' for r in report['rows'])) else 'NOT_DONE')
        return row

    def test_all_criteria_done_json_write_summary_and_shown_fields(self):
        rep = self.run_report(write=True)
        ae(rep['status'], 'DONE', [r for r in rep['rows'] if r['status'] != 'DONE'])
        at(all((s in rep['summary_zh'] for s in _jt('["全部完成","關鍵項目","GB","可以從 MO2 直接玩"]')))
            and all((r['criterion'] not in rep['summary_zh'] for r in rep['rows'])))
        ae((rep['status'], 'modops.done.v1', 96.0), ((written := rjson(self.profile / 'modops-done.json'))['status'], written['schema'],
            sub2(rep, 'shown', 'pagefile')['commit_limit_gb']))
        with po(modops_done, '_catalogue', _jl('{"scale":{"tier_status":{"1500":"VERIFIED"}}}')):
            ae('VERIFIED', sub2(self.run_report(), 'shown', 'tier_status')['1500'])

    def test_verify_and_freshness_criteria(self):
        _t0 = self.assert_row
        self.ctx._go_report = dict(good_go_report(), result='VERIFY_UNVERIFIED')
        _t0((_0 := self.run_report)(go_report=None), 'verify', 'NOT_DONE')
        del self.ctx._go_report
        for go in (dict(good_go_report(), result='VERIFY_UNVERIFIED'), dict(good_go_report(), new_game_e3='FAIL', post_verify_failure='E3_FAIL'),
            dict(good_go_report(), mode='PLAY')):
            _t0(_0(go_report=go), 'verify', 'NOT_DONE')
        ain('沿用 2026-12-20', _t0(_0(go_report=dict(good_go_report(), reused_from='2026-12-20T10:00:00+00:00')), 'verify', 'DONE')['reason'])
        at('這次停在「建立遠景 LOD」' in (shown := _0(go_report=dict(good_go_report(), stopped_at='建立遠景 LOD',
            crash_relaunches=_jl('[{"switched_off":["Bad Mod"]}]')))['summary_zh']) and '已自動關閉「Bad Mod」' in shown)
        _t0(_0({'modops-verify.json': good_go_report()}, go_report=None), 'verify', 'DONE')
        (self.profile / 'modops-verify.json').unlink()
        _t0(_0(go_report=None, write_reports=False), 'verify', 'MISSING')
        ae('DONE', _0(go_started=time.time() - 60)['status'])
        self.write_profile()
        old = time.time() - 3600
        for name in _jl('["modops-loot.json","modops-newgame-e3.json","modops-e5.json","modops-mcm-verify.json","modops-world.json","modops-textures.json","modop'
            's-finalscan.json","modops-deleted-records.json"]'):
            os.utime(self.profile / name, (old, old))
        stale = _0(write_reports=False, go_started=time.time() - 60)
        for rid in _jl('["loot","newgame_e3","bodyslide","xpmsse","mcm","world","combat","performance","log_papyrus","purple","english_scan","visits","deleted_r'
            'ecords"]'):
            ain(modops_done.STALE, _t0(stale, rid, 'NOT_DONE')['reason'], rid)
        ain('舊報告', stale['summary_zh'])

    def test_lod_grass_loot_deleted_world_and_finalscan_rows(self):
        _0 = self.run_report
        _1 = self.assert_row
        for st in ('FAIL', 'UNVERIFIED'):
            _1(_0({'modops-deleted-records.json': {'status': st}}), 'deleted_records', 'NOT_DONE')
        _1(_0({'modops-deleted-records.json': None}), 'deleted_records', 'MISSING')
        for ov, kw, exp in _jl('[[{"modops-lod-run.json":{"status":"STALE","fingerprint":"lodfp"}},{},"NOT_DONE"],[null,{"lod_fp":"other"},"NOT_DONE"],[{"modops-lod-gat'
            'es.json":{"status":"FAIL","fingerprint":"lodfp","problems":["REFS_OVER_LIMIT"]}},{},"NOT_DONE"],[{"modops-lod-gates.json":{"status":"PAS'
            'S","fingerprint":"older","problems":[]}},{},"NOT_DONE"],[{"modops-lod-gates.json":null},{},"MISSING"],[{"modops-lod-auto.json":null},{},'
            '"MISSING"]]'):
            _1(_0(ov, **kw), 'lod', exp)
        for state in _jt('[{"status":"ROLLED_BACK","input_fingerprint":"lodfp"},{"status":"CURRENT","input_fingerprint":"older"}]'):
            ain('LOD 產生流程', _1(_0({'modops-lod-auto.json': state}), 'lod', 'NOT_DONE')['reason'])
        self.write_profile()
        put(self.profile / 'modops-autogen-fresh.json', '{}')
        ain('pending', _1(_0(write_reports=False), 'lod', 'NOT_DONE')['reason'])
        (self.profile / 'modops-autogen-fresh.json').unlink()
        for off, want in _jl('[[false,"NOT_DONE"],[true,"DONE"]]'):
            _1(_0(grass_fp='newer', grass_cache='NEEDS_PRECACHE', grass_off=off), 'grass', want)
        for st in ('NEEDS_PRECACHE', 'NEEDS_CONSUMER_CONFIG'):
            ain(st, _1(_0(grass_cache=st), 'grass', 'NOT_DONE')['reason'])
        for ov, gc, exp in _jl('[[null,null,"MISSING"],[null,"PASS","DONE"],[{"modops-grass-auto.json":{"status":"FAILED","fingerprint":"grassfp"}},"NEEDS_PRECACHE","NO'
            'T_DONE"],[{"modops-grass-auto.json":null},"PREGENERATED","DONE"]]'):
            _1(_0(ov, grass_cache=gc), 'grass', exp)
        ain('FALLBACK', _1(_0(_jl('{"modops-loot.json":{"status":"FALLBACK","reason":"TimeoutExpired"}}')), 'loot', 'NOT_DONE')['reason'])
        _1(_0({'modops-loot.json': None}), 'loot', 'MISSING')
        w = lambda **kw: {**good_reports()['modops-world.json'], **kw}
        w_no_v = {k: v for k, v in w().items() if k != 'visits'}
        for ov, rid, exp in (({'modops-world.json': w(log_gates=e4_wrap(papyrus=_jl('{"status":"PASS","signatures":["x"],"blocking_stack_blocks":0}')))},
            'log_papyrus', 'DONE'),
            ({'modops-world.json': w(log_gates=e4_wrap(papyrus=_jl('{"status":"FAIL","signatures":["x"],"blocking_stack_blocks":3}')))}, 'log_papyrus',
            'NOT_DONE'), ({'modops-world.json': w(log_gates=e4_wrap(engine_fixes_preload=_jl('{"status":"UNVERIFIED","reason":"D3DX9_42_NOT_FOUND"}')))},
            'log_d3dx9_preload', 'NOT_DONE'),
            ({'modops-world.json': w(log_gates=e4_wrap(community_shaders=_jl('{"status":"UNVERIFIED","reason":"CS_FORMAT_UNKNOWN"}')))},
            'log_community_shaders', 'NOT_DONE'), ({'modops-world.json': w(combat_qa={'status': 'FAIL'})}, 'combat', 'NOT_DONE'),
            ({'modops-world.json': w(perf={'status': 'UNVERIFIED'})}, 'performance', 'NOT_DONE'),
            _jt('[{"modops-textures.json":{"purple_gate":"FAIL"}},"purple","NOT_DONE"]'), ({'modops-world.json': w_no_v}, 'visits', 'MISSING'),
            ({'modops-world.json': w(visits=_jl('{"whiterun":{"status":"PASS"},"dungeon":{"status":"FAIL"}}'))}, 'visits', 'NOT_DONE')):
            _1(_0(ov), rid, exp)
        scan = lambda **c: {'schema': 'modops.finalscan.v1', 'ok': not any(c.values()),
            'counts': {'english_left': 0, 'japanese_left': 0, 'raw_keys': 0, 'translation_file_problems': 0, 'allowlist_problems': 0, **c}}
        for c in _jl('[{"english_left":2},{"japanese_left":1},{"raw_keys":1},{"translation_file_problems":1},{"allowlist_problems":1}]'):
            _1(_0({'modops-finalscan.json': scan(**c)}), 'english_scan', 'NOT_DONE')
        for inc in _jt('[{"english_left":0},{"english_left":0,"raw_keys":0,"translation_file_problems":0,"allowlist_problems":0}]'):
            _1(_0({'modops-finalscan.json': {'schema': 'modops.finalscan.v1', 'ok': True, 'counts': inc}}), 'english_scan', 'MISSING')
        _1(_0({'modops-finalscan.json': dict(scan(), ok=False)}), 'english_scan', 'NOT_DONE')
        _1(_0({'modops-finalscan.json': None}), 'english_scan', 'MISSING')

    def test_conflict_body_mcm_cs_newgame_second_go_allowlist_refcount_and_critical(self):
        _0 = self.run_report
        _1 = self.assert_row
        for s in (conflict_summary(invariant_ok=False), conflict_summary(errors=[{'record': 'x'}])):
            self.write_conflict_receipt(s)
            _1(_0(), 'conflict_patch', 'NOT_DONE')
        (self.mo2 / CONFLICT_RECEIPT).unlink()
        _1(_0(), 'conflict_patch', 'MISSING')
        self.write_conflict_receipt(conflict_summary())
        self.write_profile(_jl('{"modops-conflict-report.json":{"totals":{"invariant":true,"VMAD_FIX":{"invariant":false}},"classification":{"ok":true}}}'))
        os.utime(self.mo2 / CONFLICT_RECEIPT, ((old := (time.time() - 3600)), old))
        _1(_0(write_reports=False), 'conflict_patch', 'NOT_DONE')
        os.utime(self.profile / 'modops-conflict-report.json', (old - 60, old - 60))
        _1(_0(write_reports=False), 'conflict_patch', 'DONE')
        (self.profile / 'modops-conflict-report.json').unlink()
        _1(_0(body={'BodySlide.receipt': 'fp2'}), 'bodyslide', 'NOT_DONE')
        wjson(self.mo2 / PGPATCHER_RECEIPT, {'body_inputs': {}})
        _1(_0(body={}), 'bodyslide', 'NOT_DONE')
        wjson(self.mo2 / PGPATCHER_RECEIPT, {'body_inputs': PG_BODY})
        _1(_0(_jl('{"modops-e5.json":{"merge_status":"UNVERIFIED","winners":{"status":"PASS","skeleton":[{"winner":"XPMSSE"}]}}}')), 'bodyslide',
            'NOT_DONE')
        _1(_0(_jl('{"modops-e5.json":{"merge_status":"CURRENT","winners":{"status":"FAIL","skeleton":[{"winner":"Other"}]}}}')), 'xpmsse', 'NOT_DONE')
        _1(_0({'modops-mcm-verify.json': {'status': 'FAIL'}}), 'mcm', 'NOT_DONE')
        _1(_0(cs=_jl('{"changes":[],"notes":[],"dry_run":true}')), 'cs', 'DONE')
        for bad_cs in ({'changes': [{'file': CS_FILE, 'key': 'k'}], 'notes': []},
            _jl('{"changes":[],"notes":["Community Shaders SettingsUser.json not found; upscaling and frame generation skipped"]}'),
            'ValueError: foreign dxgi proxy'):
            _1(_0(cs=bad_cs), 'cs', 'NOT_DONE')
        _1(_0(_jl('{"modops-newgame-e3.json":{"status":"PASS","cosave":{"status":"PASS"},"reload_cosave":{"status":"FAIL"},"cosave_log":{"status":"PASS"}}}')),
            'newgame_e3', 'NOT_DONE')
        ain('LOD', _1(_0(pending={'LOD': '1 input(s) changed'}), 'second_go', 'NOT_DONE')['reason'])
        _1(_0(pending=None), 'second_go', 'MISSING')
        orig_al = rtxt((al_path := (self.allow_root / 'config/texture-qa-allowlist.json')))
        for bad_al in _jt('[[{"mod":"m","reason":""}],["just a string"]]'):
            wjson(al_path, {'schema': 's', 'entries': bad_al})
            _1(_0(), 'allowlists', 'NOT_DONE')
        put(al_path, orig_al)
        at(((tot_only := _0(_jl('{"modops-refcount.json":{"status":"REPORT","total":900000,"spec_count":99,"missing":[],"unreadable":[]}}')))['status'],
            sub2(tot_only, 'shown', 'tier_status')['1500']) == ('DONE', 'UNVERIFIED') and 'reference_count' not in tot_only['shown']
            and (not any((r['id'] == 'tier_status' for r in tot_only['rows']))))
        for spec, st in _jl('[[799999,"DONE"],[800000,"NOT_DONE"]]'):
            _1(_0({'modops-refcount.json': mk('status total spec_count missing unreadable', 'REPORT', spec, spec, [], [])}), 'refcount', st)
        _1(_0(_jl('{"modops-refcount.json":{"status":"REPORT","total":1,"spec_count":1,"missing":["Gone.esp"],"unreadable":[]}}')), 'refcount', 'NOT_DONE')
        for rid, cases in _jl('{"generators":[{"modops-autogen.json":{"easynpc":{"status":"FAILED","error":"FACE_COVERAGE_REGRESSION"}}},{"modops-autogen.json":{"easyn'
            'pc":{"status":"NEEDS_GENERATION"}}},{"modops-autogen.json":{"error":"OSError: boom"}},{"modops-generator-ownership.json":{"problems":["N'
            'PC.esp differs from its receipt hash"]}}],"skse_dlls":[{"modops-skse-scan.json":{"dlls":[{"mod":"M","dll":"m.dll","status":"HEADER_BAD",'
            '"effective":true,"winner":"M"}]}},{"modops-skse-scan.json":{"dlls":[{"mod":"M","dll":"m.dll","status":"UNKNOWN","effective":true,"winner'
            '":"M","header":{}}]}},{"modops-skse-scan.json":{"dlls":[{"mod":"M","dll":"m.dll","status":"UNKNOWN","effective":false,"winner":null}]}},'
            '{"modops-skse-scan.json":{"dlls":[],"unreadable_mods":[{"name":"Locked"}]}}],"masters":[{"modops-masters.json":{"deactivated":[],"missin'
            'g_masters":[{"plugin":"Fill.esp","missing":["Gone.esp"]}]}}],"loot":[{"modops-loot.json":{"status":"FALLBACK"}}],"purple":[{"modops-text'
            'ures.json":{"purple_gate":"FAIL"}}]}').items():
            for ov in cases:
                _1((rep := _0(ov)), rid, 'NOT_DONE')
                ae([rid], plk(modops_done.critical_open(rep), 'id'))
        harmless = _0(_jl('{"modops-autogen.json":{"himbo":{"status":"CURRENT"}},"modops-skse-scan.json":{"dlls":[{"mod":"C","dll":"msdia140.dll","status":"NON_PLU'
            'GIN","effective":true,"winner":"C"},{"mod":"C","dll":"c.dll","status":"LOADED","effective":true,"winner":"C"},{"mod":"H","dll":"h.dll","'
            'status":"UNKNOWN","effective":true,"winner":"H","header":{"skse_exports_absent":true}},{"mod":"Old","dll":"a.dll","status":"HEADER_BAD",'
            '"effective":false,"winner":"SKSE"}]}}'))
        for rid in modops_done.CRITICAL_ROWS:
            _1(harmless, rid, 'DONE')
        ae([], modops_done.critical_open(harmless))
        at(all((modops_done.critical_open(_0({fn: None})) for fn in _jt('["modops-generator-ownership.json","modops-autogen.json","modops-skse-scan.json","modops-refcount.json","modops-masters.json"]'))))

class TwoTimeBaseAndConflictBindingTests(DoneReportTests):

    def write_receipt(self, **extra):
        wjson(self.mo2 / CONFLICT_RECEIPT, {'schema': 'r', 'summary': conflict_summary(), 'plugins': ['Patch1.esp'], 'fingerprint': 'fp1', **extra})

    def write_plugins(self, lines):
        put(self.profile / 'plugins.txt', '\n'.join(lines) + '\n')

    def test_two_time_base_fastpath_and_stale_rules(self):
        _v0 = self.assert_row
        _v0((_0 := self.run_report)(from_go=True), 'freshness', 'NOT_DONE')
        at(_0(from_go=True, go_started=time.time() - 60)['status'] == 'DONE' and (not [r for r in _0()['rows'] if r['id'] == 'freshness']))
        self.write_profile()
        full_start = (now := time.time()) - 1000
        go2 = now - 100
        pipe = _jt('["modops-loot.json","modops-textures.json","modops-e5.json","modops-mcm-verify.json"]')
        for n in os.listdir(self.profile):
            os.utime(self.profile / n, ((s := (full_start + 50 if n in pipe else go2 + 20)), s))
        strict = _0(write_reports=False, go_started=go2, from_go=True)
        for rid in _jl('["loot","purple","bodyslide","xpmsse","mcm"]'):
            _v0(strict, rid, 'NOT_DONE')
        ae('DONE', _0(write_reports=False, go_started=go2, pipeline_started=full_start, from_go=True)['status'])
        self.write_profile()
        for n in os.listdir(self.profile):
            os.utime(self.profile / n, (now - 5000, now - 5000) if n == 'modops-loot.json' else (now, now))
        _v0(_0(write_reports=False, go_started=now - 100, pipeline_started=now - 1000), 'loot', 'NOT_DONE')
        self.write_conflict_receipt(conflict_summary(vmad_fix=_jl('{"configured":1,"skipped":1,"invariant":false}')))
        _v0(_0(), 'conflict_patch', 'NOT_DONE')
        self.write_conflict_receipt({k: v for k, v in conflict_summary().items() if k != 'vmad_fix'})
        _v0(_0(), 'conflict_patch', 'MISSING')
        self.write_conflict_receipt(conflict_summary())
        ain('OSError', _v0(_0(_jl('{"modops-finalscan.json":{"schema":"modops.finalscan.v1","ok":false,"error":"OSError: x"}}')), 'english_scan',
            'NOT_DONE')['reason'])

    def test_conflict_receipt_binding_and_go_hook(self):
        self.write_receipt()
        self.write_plugins(['*Skyrim.esm', 'Patch1.esp'])
        _v0 = self.assert_row
        _v1 = self.run_report
        _v0(_v1(), 'conflict_patch', 'NOT_DONE')
        self.write_plugins(['*Skyrim.esm', '*patch1.esp'])
        _v0(_v1(), 'conflict_patch', 'DONE')
        self.write_plugins(['*Patch1.esp'])
        ain('FAILED', _v0(_v1(go_report={**good_go_report(), 'conflict_patch': _jl('{"status":"FAILED","fingerprint":"fp1"}')}), 'conflict_patch',
            'NOT_DONE')['reason'])
        _v0(_v1(go_report={**good_go_report(), 'conflict_patch': _jl('{"status":"CURRENT","fingerprint":"other"}')}), 'conflict_patch', 'NOT_DONE')
        _v0(_v1(go_report={**good_go_report(), 'conflict_patch': _jl('{"status":"GENERATED","fingerprint":"fp1"}')}), 'conflict_patch', 'DONE')
        import modops, modops_conflict_patch as cp
        out = (mo2 := (self.root / 'mo2b')) / 'mods' / cp.MOD_NAME
        md(out)
        wjson(out / cp.RECEIPT_NAME, {'fingerprint': 'fpX'})
        ctx = SimpleNamespace(mo2=mo2, _go_report={'mode': 'VERIFY'})
        with po(modops, 'generate_conflict_patch', {'status': 'GENERATED'}):
            modops.go_conflict_patch(ctx)
        ae(_jl('{"status":"GENERATED","fingerprint":"fpX"}'), ctx._go_report['conflict_patch'])
        with po(modops, 'generate_conflict_patch', se=RuntimeError('x')):
            modops.go_conflict_patch(SimpleNamespace(mo2=mo2, profile_dir=self.profile, _go_report=ctx._go_report))
        ae('FAILED', sub2(ctx._go_report, 'conflict_patch', 'status'))

class GoHookAndContractTests(unittest.TestCase):

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.profile = Path(self._tmp.name)
        self.ctx = SimpleNamespace(profile_dir=self.profile, dry=False, _go_started=1000.0, _go_report={'mode': 'VERIFY'})
        import modops
        self.modops = modops

    def tearDown(self):
        self._tmp.cleanup()

    def test_go_hooks_markers_fastpath_and_wrapper(self):
        _t0 = self.ctx
        _t0._go_launch_budget = SimpleNamespace(record=lambda: _jl('{"launch_attempts":1,"game_pids":[202],"wer_clones":[]}'))
        _t0._go_report = _jl('{"mode":"VERIFY","game_pids":[101],"result":"VERIFY_PASS"}')
        _v0 = self.modops
        with po(modops_done, 'done_report', _jl('{"status":"DONE","rows":[]}')) as call:
            _v0.go_done_report(_t0)
        ae([202], sub2(call.call_args.args, 1, 'game_pids'))
        _v0.post_verify_failed(SimpleNamespace(_go_report=(rep := good_go_report())), 'CHT_FILL_RECEIPT')
        ae('POST_VERIFY_FAILED', rep['result'])
        import modops_fastpath
        fctx = SimpleNamespace(profile_dir=self.profile)
        with po(modops_fastpath, 'manifest', _jl('{"files":{"a":"1","b":"2"},"qa":{}}')):
            modops_fastpath.seal(fctx, [], pipeline_started=1234.5)
            ae(1234.5, modops_fastpath.stored_pipeline_started(fctx))
            modops_fastpath.seal(fctx, [])
            ae(1234.5, modops_fastpath.stored_pipeline_started(fctx))
        at(modops_fastpath.stored_pipeline_started(SimpleNamespace(profile_dir=self.profile / 'none')) is None)

        def boom(args, writable=True):
            args._go_receipt_context = SimpleNamespace(profile_dir=self.profile, dry=False, _go_started=1.0, _go_report_writable=writable,
                _go_launch_budget=BUDGET, _go_report=_jl('{"mode":"VERIFY","result":"PRELAUNCH"}'))
            raise RuntimeError('go failed')
        wrapped = _v0._record_go_verification(boom)
        with po(modops_done, 'done_report', _jl('{"status":"NOT_DONE","rows":[]}')) as c1, self.assertRaises(RuntimeError):
            wrapped(SimpleNamespace())
        ae((1, 'FAILED'), (c1.call_count, sub2(c1.call_args.args, 1, 'result')))
        with po(modops_done, 'done_report', se=OSError('done broke')), self.assertRaises(RuntimeError):
            wrapped(SimpleNamespace())
        with po(modops_done, 'done_report', _jl('{"status":"NOT_DONE","rows":[]}')), pm('builtins.print',
            se=OSError('stdout closed')), self.assertRaises(RuntimeError):
            wrapped(SimpleNamespace())
        with po(modops_done, 'done_report') as c_unowned, self.assertRaises(RuntimeError):
            _v0._record_go_verification(lambda a: boom(a, False))(SimpleNamespace())
        c_unowned.assert_not_called()

        def ok(args):
            ctx = SimpleNamespace(profile_dir=self.profile, dry=False, _go_started=1.0, _go_report_writable=True, _go_launch_budget=BUDGET,
                _go_report=_jl('{"mode":"VERIFY","result":"VERIFY_PASS"}'))
            args._go_receipt_context = ctx
            self.modops.go_done_report(ctx)
            return 0
        with po(modops_done, 'done_report', _jl('{"status":"DONE","rows":[]}')) as c_ok:
            ae(0, _v0._record_go_verification(ok)(SimpleNamespace()))
        c_ok.assert_called_once()
        with po(modops_done, 'done_report',
            (fake := _jl('{"status":"NOT_DONE","rows":[{"id":"loot","status":"MISSING"},{"id":"lod","status":"DONE"}]}'))) as c_tb:
            at(fake is _v0.go_done_report(_t0, pipeline_started=500.0))
        at(gv(c_tb.call_args.kwargs, 'go_started pipeline_started from_go') == (1000.0, 500.0, True) and c_tb.call_args.args[1] is _t0._go_report)
        with po(modops_done, 'done_report', se=RuntimeError('boom')):
            at(_v0.go_done_report(_t0) is None)
        _t0.dry = True
        with po(modops_done, 'done_report') as c_dry:
            at(_v0.go_done_report(_t0) is None)
        c_dry.assert_not_called()

    def test_writer_source_contracts(self):
        src = rtxt(TOOLS / 'modops.py')
        s = conflict_summary()
        world = e4_wrap()
        lg = rtxt(TOOLS / 'modops_loggates.py')
        at(all((k in s for k in _jt('["invariant_ok","errors","classes_sum","conflict_records"]')))
            and set(world['e4']) == {'skse_inactive', 'papyrus', 'engine_fixes_preload', 'community_shaders', 'skse_cosave'}
            and all((n in lg for n in (*world['e4'], 'signatures')))
            and all((n in src for n in _jt('["report[\\"new_game_e3\\"]","\\"game_pids\\": []","\\"modops.verify.v1\\"","post_verify_failure","modops-lod-run.json","modops-e5.json"'
            ',"modops-mcm-verify.json","modops-newgame-e3.json","modops-textures.json","modops-loot.json","purple_gate"]'))))
        cp_txt = rtxt(TOOLS / 'modops_conflict_patch.py')
        at('"merge_status"' in rtxt(TOOLS / 'modops_build_pipeline.py') and '"cosave_log"' in rtxt(TOOLS / 'modops_newgame.py')
            and ('GRASS_READY' in rtxt(TOOLS / 'modops_autogen.py')) and ('RECEIPT_NAME = ".modops-generate.json"' in cp_txt)
            and ('MOD_NAME = "ModOps - Conflict Patch"' in cp_txt))
        if (fs_path := (TOOLS / 'modops_finalscan.py')).is_file():
            fs_txt = rtxt(fs_path)
            at(all((n in fs_txt for n in _jt('["modops.finalscan.v1","english_left","raw_keys","translation_file_problems","allowlist_problems","\\"ok\\""]'))))

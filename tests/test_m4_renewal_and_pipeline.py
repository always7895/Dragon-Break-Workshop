from fixture import pm, put, rbytes, rjson, rtxt, wjson, md, ae, af, at
import json, os, re, shutil, tempfile, unittest, zipfile
from pathlib import Path
from _helpers import group, pex_bytes, plugin_bytes, record
import modops, modops_build_pipeline as bp, modops_size as R
_jl = json.loads
TC = unittest.TestCase
GIB = 1 << 30
SHA = 'ab' * 32

def _ar(exc, fn, *a, rx=None, **kw):
    try:
        fn(*a, **kw)
    except exc as e:
        if rx and not re.search(rx, str(e)):
            raise AssertionError(f'{rx!r} not in {e!r}')
        return e
    raise AssertionError(f'{exc} not raised')

class ImpactGraphTests(TC):

    def test_topo_order_and_validation(self):
        order = bp.topo_order()
        at((sorted(order), 16) == (sorted(bp.STAGES), len(order))
           and all(order.index(d) < order.index(s) for s, (deps, _) in bp.STAGES.items() for d in deps))
        for bad, msg in (({'a': (('b',), ()), 'b': (('a',), ())}, 'cycle'), ({'a': (('zz',), ())}, 'unknown')):
            _ar(ValueError, bp.topo_order, bad, rx=msg)

    def test_renewal_impact_answers_from_the_rule_table(self):
        def run(*ps):
            return set(bp.plan_incremental_tools(None, {'M': [{'path': p, 'hash': '1'} for p in ps]})['run'])
        ae(({'pgpatcher'}, set(), {'loot', 'new_game'}),
           (run('Textures\\Armor\\Iron\\cuirass.dds'), run('README.txt', 'meshes/actors/character/animations/OpenAnimationReplacer/x/a.hkx'),
            run('SKSE/Plugins/Other.dll')))
        at({'loot', 'easynpc', 'dyndolod', 'grass'} <= (unk := run('Unknown.esp')) and not ({'pandora', 'bodyslide'} & unk))

def cand(cid, **kw):
    return {'id': cid, 'pin_verified': True, 'quality_tier': 1, 'save_safe': True, **kw}

def decide(current, *cands, **slot):
    return R.plan_slot_renewals({'s': {'current': current, 'candidates': list(cands), **slot}})['s']

def pex(*strings):
    return pex_bytes(strings, enc='cp1252', meta=(b'', b'', b''), ver=(0, 0, 0, 0))

class RenewalScorerTests(TC):

    def test_gates_and_decisions(self):
        old = cand('old')
        def n3(**kw):
            return cand('new', quality_tier=3, **kw)
        def dc(*c, **k):
            return decide('old', *c, **k)
        unsafe = (old, n3(save_safe=False))
        d1 = dc(old, n3(dll=True, runtimes=['1.6.1170']))
        d2 = decide('NSF', cand('NSF', dll=True, runtimes=['1.5.97']), cand('Fork', quality_tier=3, pin_verified=False),
                    cand('CrashLoggerNG', supersedes=['NSF'], dll=True, runtimes=['1.7.104']))
        ae(_jl((
            '[["BLOCKED_RUNTIME_INCOMPAT","new"],["UPGRADE_REPLACE","CrashLoggerNG"],'
            '[["UPGRADE_REPLACE","OAR"],["UPGRADE_REPLACE","Pandora"],["UPGRADE_REPLACE","CrashLoggerNG"]],'
            '["UPGRADE_REPLACE","BLOCKED_UNVERIFIED_SOURCE","BLOCKED_UNVERIFIED_SOURCE","BLOCKED_SAVE_LOCK",'
            '"UPGRADE_REPLACE","UPGRADE_REPLACE","KEEP_CURRENT","KEEP_CURRENT","KEEP_CURRENT","BLOCKED_RUNTIME_INCOMPAT"]]'
        )), [[d1['decision'], d1['id']], [d2['decision'], d2['id']],
             [[d['decision'], d['id']] for a, b in _jl('[["DAR","OAR"],["Nemesis","Pandora"],["NSF","CrashLoggerNG"]]')
              for d in (decide(a, cand(a), cand(b, supersedes=[a])),)],
             [d['decision'] for d in (
                 dc(old, n3(dll=True, runtimes=['1.7.104']), save_locked=False), dc(old, n3(pin_verified=False)),
                 dc(old, n3(pin_verified='yes')), dc(*unsafe), dc(*unsafe, save_locked=False), decide(None, unsafe[1]),
                 dc(cand('old', quality_tier=2), cand('new', quality_tier=2)), dc(old),
                 dc(cand('old', quality_tier=2), n3(known_defects=2)), dc(cand('old', dll=True, runtimes=['1.5.97'])))]])

    def test_score_weights_ties_and_duplicates(self):
        ae(_jl('[5,54,80,["a","z"]]'),
           [R.score(cand('x', known_defects=1)), R.score(cand('a', quality_tier=2, cht_coverage=0.5, esl=True, full_slots=2)),
            R.score(cand('b', quality_tier=9, cht_coverage=4)), [r['id'] for r in R.score_slot_candidates({'candidates': [cand('z'), cand('a')]})]])
        _ar(ValueError, R.score_slot_candidates, {'candidates': [cand('a'), cand('a')]}, rx='duplicate')

    def test_soft_dependencies_orphans_new_game_and_invalidation(self):
        _ar(ValueError, R.soft_dependencies, {'a.pex': b'nope'})
        old = cand('old', plugins=['ModA.esp'])
        new = cand('new', quality_tier=3, plugins=['ModB.esp'])
        ok = decide('old', old, cand('new', quality_tier=3, plugins=['ModA.esp', 'ModB.esp']), save_locked=False)
        d_ng = decide('old', old, new)
        ae(_jl((
            '[{"moda.esp":["SKSE/Plugins/Tweaks_DISTR.ini","Scripts/PatchQuest.pex"],"modb.esm":["SKSE/Plugins/x.dll"]},'
            '"SUPERSESSION_ORPHANED_PATCHES",["UPGRADE_REPLACE",["pandora_output","oar_cache","community_shaders_cache"]],'
            '["RENEWAL_REQUIRES_NEW_GAME","RENEWAL_REQUIRES_NEW_GAME"],false]'
        )), [R.soft_dependencies({'Scripts/PatchQuest.pex': pex('GetFormFromFile', 'ModA.esp', 'Debug'), 'Scripts/Plain.pex': pex('ModA.esp', 'Trace'),
                                  'SKSE/Plugins/Tweaks_DISTR.ini': b'Spell = 0x800~ModA.esp|NONE\n', 'SKSE/Plugins/x.dll': b'\x00ModB.esm\x00',
                                  'meshes/m.nif': b'ModA.esp'}),
             R.plan_slot_renewals({'s': {'current': 'old', 'candidates': [old, new], 'save_locked': False}},
                                  soft_refs={'moda.esp': ['x.pex']})['s']['decision'],
             [ok['decision'], ok['invalidate_before_wave']],
             [d_ng['decision'], decide('old', cand('old'), cand('new', quality_tier=3, plugins=['N.esl']))['decision']],
             'invalidate_before_wave' in d_ng])

def unit(**over):
    return {**_jl((
        '{"unit_id":"visuals-w1","tier":2000,"wave_index":1,"replaces_mods":["Old Mod"],'
        '"adds_entries":[{"name":"New Mod"}],"save_safe":true,"rollback_snapshot_required":true}'
    )), 'schema': R.RENEWAL_SCHEMA, **over}

def make_stages(log, fails=None, crash_at=None):
    fails = dict(fails or {})
    def stage(name):
        def run():
            log.append(name)
            if name == crash_at:
                raise KeyboardInterrupt('killed')
            if fails.get(name, 0) > 0:
                fails[name] -= 1
                return False
            return True
        return run
    return {**{s: stage(s) for s in R.STAGES}, 'rollback': lambda rec: log.append(('rollback', rec['stage'], tuple(rec['done'])))}

def tes4(flags=0, ids=(2048,), grup=True):
    recs = b''.join(record('WEAP', fid, b'\x00' * 4) for fid in ids)
    return plugin_bytes([group('WEAP', recs) if grup else recs], flags=flags)

class Temp(TC):
    SAVE = ['Skyrim.esm', 'Old.esp']

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='m4-'))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def mkdir(self, name, payload):
        put(self.tmp / name / 'f.txt', payload)
        return self.tmp / name

    def run_unit(self, stages, u=None, masters=None, plugins=None, snapshot=None, invariance=None):
        return R.run_renewal_unit(u or unit(), stages, self.tmp / 'state', save_masters=masters or (lambda: list(self.SAVE)),
                                  new_plugins=plugins or ['Skyrim.esm', 'Old.esp', 'New.esp'], snapshot=snapshot or (lambda: 'snap-1'),
                                  invariance=invariance or (lambda: {'status': 'PASS'}))

    def quarantine(self):
        return rjson(self.tmp / 'state' / R.QUARANTINE_FILE)['units']

    def journals(self):
        return list((self.tmp / 'state').glob('*.journal.json'))

    def zip(self, members):
        with zipfile.ZipFile((path := self.tmp / f"a{len(list(self.tmp.glob('*.zip')))}.zip"), 'w') as zf:
            for name, data in members:
                zf.writestr(name, data)
        return path

class RenewalQuarantineTests(Temp):

    def ru(self, fails=None, **kw):
        log = []
        return self.run_unit(make_stages(log, fails), **kw), log

    def test_unit_and_wave_schema(self):
        waves = [unit(unit_id=f'u{i}', wave_index=i) for i in range(1, 7)]
        for key, value in _jl((
            '[["schema","v0"],["unit_id","../x"],["tier",2100],["tier",true],["wave_index",7],["wave_index",0],'
            '["replaces_mods",[""]],["adds_entries",{}],["save_safe",1],["rollback_snapshot_required",false]]'
        )):
            ae([f'SCHEMA_INVALID:{key}'], R.validate_unit(unit(**{key: value})))
        ae(_jl('[[],["SCHEMA_UNKNOWN_KEY:extra"],["SCHEMA_INVALID:unit"],[],["u7:SCHEMA_INVALID:wave_index"],["DUPLICATE_UNIT:u1","DUPLICATE_WAVE:2000:3"]]'),
           [R.validate_unit(unit()), R.validate_unit(unit(extra=1)), R.validate_unit([]), R.validate_waves(waves),
            R.validate_waves(waves + [unit(unit_id='u7', wave_index=7)]),
            R.validate_waves(waves + [unit(unit_id='u1', wave_index=2, tier=2500), unit(unit_id='z', wave_index=3)])])

    def test_tree_digest_refuses_links_and_hardlinks(self):
        put((src := self.mkdir('mod', 'mesh')) / 'sub/a.dds', b'DDS ')
        os.link(src / 'f.txt', (out := self.tmp / 'outside.txt'))
        _ar(ValueError, R.tree_digest, src, rx='STORE_HARDLINK_REFUSED')
        out.unlink()
        try:
            os.symlink(src / 'f.txt', src / 'link.txt')
        except OSError:
            return
        _ar(ValueError, R.tree_digest, src, rx='STORE_LINK_REFUSED')

    def test_safe_extract(self):
        t = self.tmp
        ae(_jl('{"files":3,"bytes":3}'), R.safe_extract(self.zip([('Data/a.esp', b'x'), ('Data/sub/', b''), ('b.txt', b'yy')]), t / 'out'))
        at(rbytes(t / 'out/b.txt') == b'yy' and (t / 'out/Data/sub').is_dir())
        (link := zipfile.ZipInfo('lnk')).external_attr = 41471 << 16
        for bad in (*_jl('["../evil.txt","/abs.txt","\\\\\\\\server\\\\x","C:/x.txt","a/../../x","a.txt:stream","a\\\\..\\\\..\\\\x","./"]'), link):
            _ar(ValueError, R.safe_extract, self.zip([('ok.txt', b'1'), (bad, b'x')]), t / 'bad', rx='ARCHIVE_MEMBER_REFUSED')
            af((t / 'bad').exists())
        z = self.zip([(f'f{i}.txt', b'x') for i in range(3)])
        for kw in _jl('[{"max_files":2},{"max_bytes":2}]'):
            _ar(ValueError, R.safe_extract, z, t / 'capped', rx='ARCHIVE_CAP_EXCEEDED', **kw)
            af((t / 'capped').exists())
        with pm('warnings.warn'):
            dup = self.zip([('a.txt', b'1'), ('A.txt', b'2')])
        _ar(FileExistsError, R.safe_extract, dup, t / 'dup')
        af((t / 'dup').exists())

    def test_save_lock_and_plugin_invariance(self):
        ae((('PASS', R.load_order_master_digest(self.SAVE)), _jl('["QUARANTINED_SAVE_LOCK","PASS","SAVE_PLUGIN_LIST_UNVERIFIED"]'),
            (True, frozenset((2048, 2049))), (False, frozenset((2048,)))),
           (((lk := R.save_lock_check(self.SAVE, ['skyrim.esm', 'old.ESP', 'New.esp']))['status'], lk['load_order_master_digest']),
            [R.save_lock_check(self.SAVE, ['Skyrim.esm'])['status'], R.save_lock_check(self.SAVE, ['Skyrim.esm'], allow_save_loss=True)['status'],
             R.save_lock_check(None, [])['status']], R.plugin_facts(tes4(512, (2048, 2049))), R.plugin_facts(tes4(grup=False))))
        for bad, code in ((tes4()[:-1], 'PLUGIN_TRUNCATED'), (tes4() + b'\x00', 'PLUGIN_TRUNCATED'),
                          (b'TES3' + tes4()[4:], 'PLUGIN_NOT_TES4'), (b'TES4', 'PLUGIN_TRUNCATED')):
            _ar(ValueError, R.plugin_facts, bad, rx=code)
        base = {'A.esp': tes4(ids=(2048,)), 'B.esp': tes4(ids=(2304,))}
        def gate(after, mode='active_save'):
            return R.plugin_invariance_gate(base, after, save_mode=mode)
        ae((_jl('{"status":"PASS","changed":[],"requires":null}'), ['SAVE_MODE_INVALID', 'PLUGIN_UNREADABLE']),
           (gate({'a.ESP': base['A.esp'], 'B.esp': base['B.esp'], 'New.esp': tes4()}),
            [gate(base, 'keep')['status'], gate({**base, 'A.esp': b'junk'})['status']]))
        want = _jl(('[{"status":"BLOCKED_ACTIVE_SAVE","changed":["a.esp"]},{"status":"PASS","changed":["a.esp"],"requires":"clean_save"},'
                    '{"status":"PASS","changed":["a.esp"],"requires":"new_game"}]'))
        for after in ({**base, 'A.esp': tes4(512, (2048,))}, {**base, 'A.esp': tes4(ids=(1,))}, {'B.esp': base['B.esp'], 'Merged.esp': tes4(ids=(2048, 2049))}):
            ae(want, [gate(after), gate(after, 'clean_save'), gate(after, 'new_game')])

    def test_run_promotes_retries_quarantines_and_rolls_back(self):
        r0, l0 = self.ru()
        r1, l1 = self.ru({'R4': 1})
        r2, l2 = self.ru({'R5': 2})
        ae(((_jl('{"status":"PROMOTED","unit_id":"visuals-w1","attempts":1}'), list(R.STAGES)),
            (2, _jl('["R0","R1","R2","R3","R4","R2","R3","R4","R5","R6","R7","R8"]')),
            ('QUARANTINED', 'R5_FAILED', ('rollback', 'R5', ('R0', 'R1', 'R2', 'R3', 'R4')), 1, [], False)),
           ((r0, l0), (r1['attempts'], l1), (r2['status'], r2['reason'], l2[-1], self.quarantine()[0]['attempt'], self.journals(), 'R7' in l2)))
        for st_ in ('R0', 'R1', 'R7', 'R8'):
            rs, ls = self.ru({st_: 1}, u=unit(unit_id=f'u-{st_}'))
            ae((f'{st_}_FAILED', 1), (rs['reason'], ls.count(st_)))
        ae(5, len(self.quarantine()))

    def test_save_lock_drift_snapshot_and_invariance_block_promotion(self):
        r0, l0 = self.ru(plugins=['Skyrim.esm', 'New.esp'])
        reads = iter([self.SAVE, self.SAVE + ['Played.esp']])
        r1, l1 = self.ru(masters=lambda: list(next(reads)), plugins=self.SAVE + ['Played.esp'])
        log = []
        rolled = []
        r2 = self.run_unit({**make_stages(log, {'R5': 2}), 'rollback': rolled.append}, snapshot=lambda: log.append('snapshot') or 'snap-9')
        r3, l3 = self.ru(snapshot=lambda: (_ for _ in ()).throw(OSError(28, 'disk full')))
        asked = []
        l4 = []
        r4 = self.run_unit(make_stages(l4), invariance=lambda: asked.append(l4[-1]) or _jl('{"status":"BLOCKED_ACTIVE_SAVE","changed":["a.esp"]}'))
        ae((_jl((
            '["QUARANTINED_SAVE_LOCK",[],"SAVE_PLUGIN_LIST_UNVERIFIED","SAVE_LOCK_DRIFT",false,'
            '"R5_FAILED","snapshot","snap-9","SNAPSHOT_FAILED:OSError",[],[]]'
        )),
            ('PLUGIN_INVARIANCE_BLOCKED_ACTIVE_SAVE', ['R6'], ('rollback', 'R7', ('R0', 'R1', 'R2', 'R3', 'R4', 'R5', 'R6')),
             'PLUGIN_INVARIANCE_None', 'PROMOTED')),
           ([r0['reason'], l0, self.ru(masters=lambda: None)[0]['reason'], r1['reason'], 'R7' in l1, r2['reason'], log[0], rolled[0]['snapshot'],
             r3['reason'], l3, self.journals()],
            (r4['reason'], asked, l4[-1], self.ru(u=unit(unit_id='v2'), invariance=lambda: None)[0]['reason'], self.ru(u=unit(unit_id='v3'))[0]['status'])))

    def test_schema_pending_journal_and_crash_reconcile(self):
        r0, log = self.ru(u=unit(wave_index=9))
        ae(('SCHEMA_INVALID', []), (r0['status'], log))
        _ar(KeyboardInterrupt, self.run_unit, make_stages(log, crash_at='R3'))
        _ar(RuntimeError, self.run_unit, make_stages(log), rx='RENEWAL_JOURNAL_PENDING')
        rolled = []
        st_d = self.tmp / 'state'
        ae(([('R3', ['R0', 'R1', 'R2'])], 'INTERRUPTED_AT_R3', []),
           (rolled, R.reconcile_renewal_journals(st_d, lambda rec: rolled.append((rec['stage'], rec['done'])))[0]['reason'], self.journals()))
        j = put(st_d / 'renewal-x.journal.json', '[]')
        _ar(RuntimeError, R.reconcile_renewal_journals, st_d, rolled.append, rx='RENEWAL_JOURNAL_CORRUPT')
        j.unlink()
        put(st_d / R.QUARANTINE_FILE, '[]')
        _ar(RuntimeError, self.run_unit, make_stages([]), plugins=['Skyrim.esm'], rx='QUARANTINE_FILE_CORRUPT')

    def test_profile_snapshot_roundtrip(self):
        t = self.tmp
        prof = t / 'profile'
        ow = t / 'overwrite'
        snaps = t / 'snaps'
        for n in ('modlist.txt', 'plugins.txt'):
            put(prof / n, n)
        put(ow / 'SKSE/gen.ini', 'gen')
        snap = R.snapshot_profile(prof, ow, snaps, 'u1')
        put(prof / 'modlist.txt', 'changed')
        put(prof / 'loadorder.txt', 'new')
        shutil.rmtree(ow)
        md(ow / 'x')
        R.restore_profile_snapshot(snap, prof, ow)
        ae(_jl('[["u1"],"modlist.txt",false,["SKSE","SKSE/gen.ini"]]'),
           [[p.name for p in snaps.iterdir()], rtxt(prof / 'modlist.txt'), (prof / 'loadorder.txt').exists(),
            sorted(p.relative_to(ow).as_posix() for p in ow.rglob('*'))])
        _ar(FileExistsError, R.snapshot_profile, prof, ow, snaps, 'u1', rx='SNAPSHOT_EXISTS')
        for victim in (Path(snap) / 'plugins.txt', Path(snap) / 'overwrite/SKSE/gen.ini'):
            good = rbytes(victim)
            put(victim, b'tampered')
            _ar(RuntimeError, R.restore_profile_snapshot, snap, prof, ow, rx='SNAPSHOT_CORRUPT')
            put(victim, good)

def receipts():
    return _jl((
        '{"modops-capacity.json":{"schema":"modops.capacity.v1","counts":{"full":244,"light":3800},"over_capacity":false,'
        '"budget_measurement":{"provisional_plugins":[]}},"modops-refcount.json":{"spec_count":700000,"spec_threshold":800000,"status":"REPORT"},'
        '"modops-plugincheck.json":{"schema":"modops.plugincheck.v1","status":"WATCH","watch":["THGF.esp"]},'
        '"modops-deleted-records.json":{"schema":"modops.deleted-records.v1","status":"WARN","unresolved_form_ids":{}},'
        '"modops-verify.json":{"schema":"modops.verify.v1","result":"VERIFY_PASS","launch_attempts":1,"game_closed":true,"profile_restored":true},'
        '"modops-done.json":{"schema":"modops.done.v1","status":"DONE","rows":[{"id":"verify","status":"DONE"}]},'
        '"modops-finalscan.json":{"schema":"modops.finalscan.v1","ok":true},'
        '"modops-c1.json":{"schema":"modops.c1.v1","fg_ab":{"worst":1.1},"vistas":{"whiterun":{"median_fps":72.0,"p1_low_fps":50.0},'
        '"riften":{"median_fps":72.0,"p1_low_fps":50.0},"windhelm":{"median_fps":72.0,"p1_low_fps":50.0}}},'
        '"modops-readback.json":{"status":"PASS","differences":[],"runtime_settings":{"status":"PASS"}},'
        '"modops-world.json":{"schema":"modops.worldqa.v5","status":"PASS","crashed":false,"save_check":{"status":"PASS"}},'
        '"modops-size.json":{"schema":"modops.size.v1","size":2000}}'
    ))

WORLD = _jl('{"schema":"modops.worldqa.v5","status":"PASS","crashed":false,"save_check":{"status":"PASS"}}')
GATED = [name for _, name, _ in R.RECEIPT_GATES]

class PromotionReceiptTests(Temp):

    def check(self, docs, target=2000, current=1500, sha=SHA, **stamp):
        shutil.rmtree((d := self.tmp / 'profile'), ignore_errors=True)
        d.mkdir()
        for name, doc in docs.items():
            if doc is not None:
                wjson(d / name, dict(doc, **stamp))
        return R.verify_tier_promotion_receipts(d, target, verified_max=current, catalogue_sha256=sha)

    def failed(self, change):
        change((docs := receipts()))
        return [x.split(':', 1)[1] for x in self.check(docs)['failed']]

    def test_receipts_gate_one_step(self):
        ae(_jl('{"status":"PASS","failed":[],"verified_max":2000}'), self.check(receipts()))
        for fg_ab, extra, status in _jl((
            '[[null,{},"PASS"],[{"worst":1.6},{"fg_rollback":true,"selected_fg":false},"PASS"],'
            '[{"worst":1.3},{},"FAIL"],[{"worst":1.6},{"fg_rollback":true,"selected_fg":true},"FAIL"]]'
        )):
            (docs := receipts())['modops-c1.json'].update(fg_ab=fg_ab, **extra)
            ae(status, self.check(docs)['status'])
        ae(_jl('[["TIER_STEP"],"CATALOGUE_SHA256",[[1500,7],[1500,7],[2000,0]]]'),
           [self.check(receipts(), current=1250)['failed'], self.check(receipts(), sha='AB' * 32)['failed'][0],
            [[r['verified_max'], len(r['failed'])] for kw in ({'size': 1500}, {'catalogue_sha256': 'cd' * 32}, {'size': 2000, 'catalogue_sha256': SHA})
             for r in (self.check(receipts(), **kw),)]])
        for name in GATED:
            res = self.check({**receipts(), name: None})
            at((res['status'], len(res['failed']), res['verified_max']) == ('FAIL', 1, 1500) and res['failed'][0].endswith(name))
        for name, hit in (('modops-size.json', GATED), *_jl((
            '[["modops-refcount.json",["modops-capacity.json"]],["modops-finalscan.json",["modops-done.json"]],'
            '["modops-deleted-records.json",["modops-plugincheck.json"]]]'
        ))):
            ae(hit, self.failed(lambda d, n=name: d.update({n: None})))

    def test_each_gate_rejects_its_own_breach(self):
        for gate, name, path, value in _jl((
            '[["capacity","modops-capacity.json","counts.full",245],["capacity","modops-capacity.json","counts.light",3801],'
            '["capacity","modops-capacity.json","budget_measurement.provisional_plugins",["x.esp"]],["capacity","modops-capacity.json","over_capacity",true],'
            '["capacity","modops-refcount.json","spec_count",800000],["plugincheck","modops-plugincheck.json","status","REVIEW"],'
            '["plugincheck","modops-deleted-records.json","status","FAIL"],["plugincheck","modops-deleted-records.json","unresolved_form_ids",{"a.esp":1}],'
            '["verify","modops-verify.json","launch_attempts",2],["verify","modops-verify.json","schema","modops.verify.v3"],'
            '["verify","modops-verify.json","result","POST_VERIFY_FAILED"],["done","modops-done.json","status","NOT_DONE"],'
            '["done","modops-done.json","rows",[{"id":"lod","status":"NOT_DONE"}]],["done","modops-finalscan.json","ok",false],'
            '["readback","modops-readback.json","differences",[{"key":"x"}]],["readback","modops-readback.json","status","FAIL"],'
            '["world","modops-world.json","save_check.status","FAIL"],["world","modops-world.json","crashed",true],'
            '["world","modops-world.json","status","UNVERIFIED"],["world","modops-world.json","save_check",{"status":"FAIL"}],'
            '["done","modops-done.json","rows",[{"id":"second_go","status":"NOT_DONE"}]],["c1","modops-c1.json","status","FAIL"],'
            '["c1","modops-c1.json","status","UNVERIFIED"],["c1","modops-c1.json","vistas.riften.p1_low_fps",29.9]]'
        )):
            def mut(docs, n=name, p=path, v=value):
                *ps, key = p.split('.')
                node = docs[n]
                for k in ps:
                    node = node[k]
                node[key] = v
            ae([f'modops-{gate}.json'], self.failed(mut))
        def done(**kw):
            return lambda d: d.update({'modops-done.json': {'schema': 'modops.done.v1', 'status': 'DONE', **kw}})
        ae(_jl('[[],["modops-done.json"],["modops-done.json"],[]]'),
           [self.failed(done(open_rows=[])), self.failed(done(open_rows=[{'id': 'lod'}])), self.failed(done()),
            self.failed(lambda d: d.update({**_jl((
                '{"modops-capacity.json":{"schema":"modops.capacity.v1","full":244,"light":3800,"provisional":0,"over_capacity":false,'
                '"reference_handles":700000},"modops-plugincheck.json":{"status":"PASS","unresolved_formids":0,"deleted_records":"GATE_OK"},'
                '"modops-verify.json":{"schema":"modops.verify.v2","result":"VERIFY_PASS","launch_attempts":1,"game_closed":true,"profile_restored":true},'
                '"modops-readback.json":{"status":"PASS","unexpected_overwrite":[]},"modops-refcount.json":null,"modops-deleted-records.json":null}'
            )), 'modops-world.json': WORLD}))])

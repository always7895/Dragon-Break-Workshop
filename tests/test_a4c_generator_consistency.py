import contextlib, hashlib, io, json, shutil, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
import fixture
from easynpc_fixture import facegeom, make_bsa
from fixture import FakeClock, FakeEasyNpc, make_hooks, put, quiet as _quiet, ae, af, at
from test_p3_order_faces_textures import HEAD_DEFAULT, HEAD_HAIR, NPC, OUT, RACE, Base, npc, race_record, tint, u32, write_plugin
from test_t38_easynpc_rollback import FAIL_LOG, MASTERS
import modops, modops_autogen as ag, modops_conflicts as conflicts, modops_vfs_engine as chk
from modops_shared import gv, mk, plk, sub2
_f0 = conflicts.generator_ownership_problems
_f1 = conflicts.ordered_mods
_jd = json.dumps
_jl = json.loads

def _jt(s):
    return tuple(_jl(s))

def _eq(*a):
    ae(a[:(n := (len(a) // 2))], a[n:])
ESP = 'NPC Appearances Merged.esp'
sha = lambda data: hashlib.sha256(data).hexdigest()

class GoFailureRestoreTests(unittest.TestCase):

    def setUp(self):
        base = Path(self.enterContext(tempfile.TemporaryDirectory(prefix='a4c-')))
        self.mo2, ini = (base / 'MO2', base / 'ini')
        profile_dir = self.mo2 / 'profiles/Main'
        (self.mo2 / 'modops/states').mkdir(parents=True)
        put(profile_dir / 'modlist.txt', '+EasyNPC Output\n')
        put(ini / 'Skyrim.ini', '[a]\n')
        self.ctx = SimpleNamespace(mo2=self.mo2, ini=ini, game=None, backup=base / 'backup', profile='Main', profile_dir=profile_dir, _extra_snapshots=[])
        self.ctx.backup.mkdir()
        self.out = self.mo2 / 'mods/EasyNPC Output'
        put(self.out / ESP, b'old build')
        self.pre_install = _quiet(modops.snapshot, self.ctx)
        self.ctx._extra_snapshots.append(str(_quiet(modops.snapshot, self.ctx, mod_files=[self.out / ESP])))
        (self.out / ESP).write_bytes(b'new build')
        (self.out / '.modops-autogen.json').write_text(_jd({'files': {ESP: sha(b'new build')}}), 'utf-8')

    def problems(self):
        return _f0(self.mo2, _f1(self.ctx.profile_dir))

    def test_failed_go_keeps_rewritten_and_catches_foreign_edit(self):
        _quiet(modops.restore_go_failure, self.ctx, None, self.pre_install)
        _eq(b'new build', [], (self.out / ESP).read_bytes(), self.problems())
        self.setUp()
        (self.out / ESP).write_bytes(b'edited by another tool')
        _quiet(modops.restore_go_failure, self.ctx, None, self.pre_install)
        _eq(b'old build', [f'{ESP} in EasyNPC Output differs from its receipt hash'], (self.out / ESP).read_bytes(), self.problems())

class StaleOutputTests(FakeEasyNpc, unittest.TestCase):
    MODLIST = '+EasyNPC Output\n+Lux\n'

    def setUp(self):
        super().setUp()
        self.output = self.mp('EasyNPC Output')

    def installed(self, esp_bytes, receipt_esp_bytes):
        put(self.output / ESP, esp_bytes)
        (self.output / '.modops-autogen.json').write_text(_jd(mk('assessment files input_fingerprint schema', {'complete': True},
            {ESP: sha(receipt_esp_bytes)}, 'older inputs', 'modops.easynpc-auto.v1')), 'utf-8')

    def test_stale_missing_dry_current_and_foreign_edit(self):
        for esp, rec, log, exp_st, exp_dis in ((b'older plugin', b'newer plugin', FAIL_LOG, 'FAILED', True),
            (b'plugin', b'plugin', FAIL_LOG, 'FAILED', False), (b'older plugin', b'newer plugin', '2026-11-27 [FTL] EasyNPC crashed\n', 'FAILED', True)):
            with self.subTest(log=log[:20], exp_dis=exp_dis):
                self.setUp()
                self.installed(esp, rec)
                ae((exp_st, exp_dis, '-EasyNPC Output\n+Lux\n' if exp_dis else '+EasyNPC Output\n+Lux\n'),
                    ((res := self.run_easynpc(log, masters=MASTERS, forms=(256,)))['status'], res['disabled'],
                    (self.profile / 'modlist.txt').read_text('utf-8')), res)
                if '[FTL]' in log:
                    af(res['error'].startswith('OUTPUT_INCOMPLETE'), res)
                if exp_dis and log == FAIL_LOG:
                    ae([], _f0(self.mo2, _f1(self.profile)))
        self.setUp()
        shutil.rmtree(self.mo2 / 'tools')
        self.installed(b'older plugin', b'newer plugin')
        ae(_jt('["TOOL_MISSING",true,"-EasyNPC Output\\n+Lux\\n",[]]'), ((r_miss := self.run_easynpc('', masters=MASTERS, forms=(256,)))['status'],
            r_miss['disabled'], (self.profile / 'modlist.txt').read_text('utf-8'), _f0(self.mo2, _f1(self.profile))))
        self.setUp()
        self.installed(b'plugin', b'plugin')
        ae(_jt('["NEEDS_GENERATION",false,"+EasyNPC Output\\n+Lux\\n"]'), ((run := (lambda: ag.autogen_easynpc(self.ctx, dict(self.SPEC),
            make_hooks(FakeClock()), snapshot=None, restore=None, execute=False)))()['status'], run()['disabled'],
            (self.profile / 'modlist.txt').read_text('utf-8')))
        (self.output / ESP).write_bytes(b'restored older plugin')
        _eq(True, '-EasyNPC Output\n+Lux\n', run()['disabled'], (self.profile / 'modlist.txt').read_text('utf-8'))
        self.setUp()
        ae('CURRENT', self.run_easynpc('2026-11-27 [INF] All tasks completed\n', masters=MASTERS, forms=(256,))['status'])
        put((rp := (self.output / '.modops-autogen.json')), _jd(dict(_jl(rp.read_text('utf-8')), input_fingerprint='older inputs')))
        _eq('CURRENT', 2, self.run_easynpc('2026-11-27 [INF] All tasks completed\n', masters=MASTERS, forms=(256,))['status'], self.starts)
        self.setUp()
        self.run_easynpc('2026-11-27 [INF] All tasks completed\n', masters=MASTERS, forms=(256,))
        (self.output / ESP).write_bytes(b'edited by another tool')
        _eq([f'{ESP} in EasyNPC Output differs from its receipt hash'], 'CURRENT', 2, [], _f0(self.mo2, _f1(self.profile)),
            self.run_easynpc('2026-11-27 [INF] All tasks completed\n', masters=MASTERS, forms=(256,))['status'], self.starts,
            _f0(self.mo2, _f1(self.profile)))

def layer(index, color, value, preset):
    return [(b'TINI', bytes([index, 0])), (b'TINC', bytes(color)), (b'TINV', value.to_bytes(4, 'little')),
        (b'TIAS', preset.to_bytes(2, 'little', signed=True))]

class FaceCheckTests(Base):

    def test_tint_mismatch_creation_club_and_dependent_patch(self):
        self.skyrim = {NPC: npc() + layer(16, _jt('[172,159,151,0]'), 100, 652)}
        self.write_game()
        self.output(npc() + layer(16, _jt('[172,159,151,0]'), 100, -1))
        self.names.append(OUT)
        ae({'match': 1}, sub2(self.assess(), 'face_coverage', 'on'))
        self.output(npc() + layer(16, _jt('[16,32,48,0]'), 100, 652))
        at(sub2(self.assess(), 'problems', 0).startswith('FACE_COVERAGE_REGRESSION'))
        self.setUp()
        self.output(npc(face_ftst=1911))
        v = self.assess(names=[OUT])
        at(sub2(v, 'problems', 0).startswith('FACE_COVERAGE_REGRESSION') and gv(v['face_coverage'], 'on off') == _jt('[{"mismatch":1},{"match":1}]'))
        self.setUp()
        vanilla = (2049, 2050)
        self.skyrim = {f: npc(edid=f'Vanilla{f:x}') for f in vanilla}
        write_plugin(self.game / 'Skyrim.esm', [], {b'RACE': {RACE: race_record()},
            b'HDPT': {HEAD_DEFAULT: [(b'PNAM', u32(0))], HEAD_HAIR: [(b'PNAM', u32(1))]}, b'NPC_': self.skyrim})
        make_bsa(self.game / 'Skyrim - Meshes0.bsa', [r for f in vanilla for r in (facegeom('skyrim.esm', f), tint('skyrim.esm', f))])
        write_plugin(self.mods / 'Faces/Faces.esp', ['Skyrim.esm'], {b'NPC_': {f: npc(face_ftst=1911, edid=f'Vanilla{f:x}') for f in vanilla}})
        write_plugin(self.mods / 'Lady/Lady.esp', ['Skyrim.esm'], {b'NPC_': {16779264: npc(edid='Lady')}})
        for rel in ('meshes/actors/character/facegendata/facegeom/lady.esp/00000800.nif',
            'textures/actors/character/facegendata/facetint/lady.esp/00000800.dds'):
            put(self.mods / 'Lady' / rel, b'x')
        rows = {f: npc(edid=f'Vanilla{f:x}') for f in vanilla}
        rows[33556480] = npc(parts=(530,), edid='Lady')
        write_plugin(self.out / OUT, _jl('["Skyrim.esm","Faces.esp","Lady.esp"]'), {b'NPC_': rows})
        self.order = ['Faces', 'Lady']
        v = self.assess(names=['Skyrim.esm', 'Faces.esp', 'Lady.esp', OUT])
        at((1, 2, True, [_jt('["Lady","lady.esp:00000800","match"]')]) == (sub2((cov := v['face_coverage']), 'on', 'mismatch'),
            sub2(cov, 'off', 'mismatch'), cov['regression'], [gv(m, 'edid form without') for m in cov['new_mismatches']])
            and ('PNAM' in sub2(cov, 'new_mismatches', 0)['fields'] and 'Lady lady.esp:00000800' in sub2(v, 'problems', 0)
            and sub2(v, 'problems', 0).startswith('FACE_COVERAGE_REGRESSION')))
        self.setUp()
        ((gr := self.game.parent) / 'Skyrim.ccc').write_text('ccTest.esm\n', 'utf-8')
        write_plugin(self.game / 'ccTest.esm', ['Skyrim.esm'], {b'NPC_': {16779264: npc(edid='Creation')}}, flags=1)
        make_bsa(self.game / 'ccTest.bsa', [facegeom('cctest.esm', NPC), tint('cctest.esm', NPC)])
        write_plugin(self.out / OUT, ['Skyrim.esm', 'ccTest.esm'], {b'NPC_': {16779264: npc(face_ftst=1911, edid='Creation')}})
        put((prof := (self.base / 'profile')) / 'modlist.txt', '')
        (prof / 'plugins.txt').write_text(f'*{OUT}\n', 'utf-8')
        context = ag._face_context(SimpleNamespace(profile_dir=prof, mo2=self.base, game=gr), 'EasyNPC Output')
        _eq(list(modops.BASE_MASTERS) + ['ccTest.esm'], _jt('[{"mismatch":1},{"match":1},["Creation"],{"source_unknown":1}]'), context['implicit_plugins'],
            (*gv((c2 := chk.assess_output(self.out, '', context=context)['face_coverage']), 'on off'), plk(c2['new_mismatches'], 'edid'),
            chk.face_coverage(self.out, OUT, context['mods_dir'], [], self.game, [OUT], None)['on']))
        for subs, exp_reg, exp_new, exp_lff in ((npc(parts=(2457,)), False, [], [('skyrim.esm:00000800', 'patch.esp')]),
            (npc(face_ftst=1911), True, ['skyrim.esm:00000800'], [])):
            self.setUp()
            self.output(npc())
            write_plugin(self.mods / 'Patch/Patch.esp', ['Skyrim.esm', OUT], {b'NPC_': {NPC: subs}})
            self.order.append('Patch')
            _eq(exp_reg, exp_new, exp_lff, (cp := chk.face_coverage(self.out, OUT, self.mods, self.order, self.game, ['Skyrim.esm', OUT, 'Patch.esp'],
                'EasyNPC Output'))['regression'], plk(cp['new_mismatches'], 'form'), [gv(m, 'form winner') for m in cp['left_to_face_forward']])

    def test_inherited_tint_only_is_not_a_regression(self):
        usmp = layer(16, _jt('[16,32,48,0]'), 100, 652)
        fake = layer(16, _jt('[64,80,96,0]'), 100, 652)
        for usmp_face, out_face, exp in ((npc() + usmp, npc() + usmp, _jt('[false,[],[["TINT"]]]')),
            (npc() + usmp, npc() + fake, _jt('[true,[["TINT"]],[]]')), (npc(parts=(530,)) + usmp, npc(parts=(530,)) + usmp,
            _jt('[true,[["PNAM","TINT"]],[]]'))):
            with self.subTest(exp=exp):
                self.setUp()
                self.mod('USMP', 'Unofficial Skyrim Modders Patch.esp', usmp_face)
                self.mod('IW', 'Immersive Weapons.esp', npc())
                self.output(out_face)
                self.names.append(OUT)
                ae(exp, ((cov := self.assess()['face_coverage'])['regression'], plk(cov['new_mismatches'], 'fields'), plk(cov['inherited_tint'], 'fields')),
                    cov)
                ae(['Tester skyrim.esm:00000800'], [f"{m['edid']} {m['form']}" for m in cov['new_mismatches'] + cov['inherited_tint']])

    def test_hybrid_appearance_pnam_and_usmp_tint_is_inherited(self):
        usmp = layer(16, _jt('[16,32,48,0]'), 100, 652)
        fake = layer(16, _jt('[64,80,96,0]'), 100, 652)
        for out_face, exp in (((look := npc(parts=(HEAD_HAIR, 530))) + usmp, _jt('[false,[],[["TINT"]]]')), (look + fake, _jt('[true,[["TINT"]],[]]'))):
            with self.subTest(exp=exp):
                self.setUp()
                self.mod('USMP', 'Unofficial Skyrim Modders Patch.esp', npc() + usmp)
                self.mod('Look', 'Look.esp', look, loose=('meshes/actors/character/facegendata/facegeom/skyrim.esm/00000800.nif',
                    'textures/actors/character/facegendata/facetint/skyrim.esm/00000800.dds'))
                self.output(out_face)
                self.names.append(OUT)
                ae(exp, ((cov := self.assess()['face_coverage'])['regression'], plk(cov['new_mismatches'], 'fields'), plk(cov['inherited_tint'], 'fields')),
                    cov)

class FaceForwardLeftoverTests(unittest.TestCase):

    def test_unrepaired_and_all_repaired(self):
        with tempfile.TemporaryDirectory(prefix='a4e-') as tmp:
            ((ctx := SimpleNamespace(profile_dir=Path(tmp))).profile_dir / 'modops-easynpc-auto.json').write_text(_jd(_jl('{"status":"CURRENT","assessment":{"face_coverage":{"left_to_face_forward":[{"form":"dawnguard.esm:00003360"},{"form":"dawnguard.esm:'
                '00003ba7"}]}}}')), 'utf-8')
            state = put(ctx.profile_dir / 'modops-face-forward.json', _jd({'npcs': ['dawnguard.esm:00003360']}))
            ae(_jt('[["dawnguard.esm:00003ba7"],["dawnguard.esm:00003ba7"],["dawnguard.esm:00003360","dawnguard.esm:00003ba7"]]'),
                (_quiet(modops._report_face_forward_leftovers, ctx, _jl('{"status":"GENERATED","npcs":["dawnguard.esm:00003360"]}')),
                _jl(state.read_text('utf-8'))['easynpc_face_regression'], _quiet(modops._report_face_forward_leftovers, ctx, None)))
            state.write_text(_jd({'easynpc_face_regression': ['dawnguard.esm:00003ba7']}), 'utf-8')
            _eq([], [], _quiet(modops._report_face_forward_leftovers, ctx, _jl('{"npcs":["dawnguard.esm:00003360","dawnguard.esm:00003ba7"]}')),
                _jl(state.read_text('utf-8'))['easynpc_face_regression'])

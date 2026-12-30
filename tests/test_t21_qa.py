import ast, ctypes, hashlib, inspect, json, os, pathlib, re, struct, subprocess, tempfile, unittest
from ctypes import wintypes
from pathlib import Path
from unittest import TestCase as TC, mock
from fixture import ROOT, pm, pn, po, put, rbytes, rtxt, wjson, md, ae, ain, at, af
_jl = json.loads
HERE = ROOT / 'tests'
import fixture
import modops, modops_actions_extra as extra, modops_ime as ime, modops_models as models
import modops_refocus as refocus_mod, modops_shared as shared, modops_stability as stability
import modops_translate as tr, modops_uiqa as ui, modops_vision as vision, modops_worldqa as wq
import test_action_qa as _aq, test_smoke_cht_fill_go as _x, test_t20_qa as _t20_qa
from modops_worldqa_startup import await_action_startup_quiet
FakeNative = _t20_qa.ActionsExtraFakeNative
_no = lambda *a, **k: None
_false = lambda *a, **k: False
def _err(e): raise e
_cap = lambda l: {'path': f'fake/{l}.png'}
_okj = lambda e, c=0.97: {'status': 'PASS', 'backend': 'fake', 'answer': {'choice': e, 'confidence': c}}

def _at(d, p):
    for k in p.split('.'):
        d = d[int(k)] if isinstance(d, (list, tuple)) else k[:-1] in d if k.endswith('!') else d.get(k[:-1]) if k.endswith('?') else d[k]
    return d

def _pk(d, ks):
    return [_at(d, k) for k in ks.split()]

def _ck(d, ks, exp):
    ae(_jl(exp) if isinstance(exp, str) else list(exp), _pk(d, ks))

class LateCastSender:

    def __init__(self, native, *, succeed_on=1):
        self.native, self.presses, self.succeed_on, self.first_ms, self.keys = native, 0, succeed_on, [], []
    guard = mouse = _no

    def key(self, name, ms=80, **kw):
        self.keys.append(name)
        if name == 'LCtrl':
            self.native.state['sneaking'] = not self.native.state['sneaking']
        if name == 'Escape':
            self.native.state.update(container_menu_open=False, menu_blocked=False)

    def button(self, name, ms=80, **kw):
        if name == 'right':
            self.presses += 1
            self.first_ms.append(kw.get('first_ms'))
            self.native.state['casting_healing'] = self.presses >= self.succeed_on
        elif name == 'left':
            self.native.state.update(attack_state=1, bow_fire_events=self.native.state.get('bow_fire_events', 0) + 1)
        if kw.get('during'):
            kw['during']()
        self.native.state.update(casting_healing=False, attack_state=0)

def run(sender_factory):
    native = FakeNative()
    sender = sender_factory(native)
    val = extra.run_extra(sender, native, lambda l: {'path': f'x/{l}.png'}, health_check=_false, window_state=lambda: {'hung': False}, sleep=_no)
    return (val, sender, {g['name']: g for g in val['groups']})

class HealingProof(TC):

    def test_healing_retry_and_exhaustion(self):
        native, reads = FakeNative(), []
        sender, orig = LateCastSender(native), native.request

        def req(cmd, **kw):
            rep = orig(cmd, **kw)
            if cmd == 'state' and sender.presses:
                reads.append(1)
                rep['casting_healing'] = len(reads) >= 3
            return rep
        native.request = req
        v1 = extra.run_extra(sender, native, lambda l: {'path': f'x/{l}'}, health_check=_false, window_state=lambda: {'hung': False}, sleep=_no)
        r1 = {g['name']: g for g in v1['groups']}['restoration_healing']
        at((r1['status'], r1['reason']) == ('PASS', 'HEALING_NATIVE_CAST') and 120 in sender.first_ms, r1)
        _, s2, g2 = run(lambda n: LateCastSender(n, succeed_on=2))
        ae(('PASS', 2, 2), (g2['restoration_healing']['status'], g2['restoration_healing']['attempts'], s2.presses))
        v3, s3, g3 = run(lambda n: LateCastSender(n, succeed_on=99))
        r3 = g3['restoration_healing']
        at((r3['status'], r3['reason'], s3.presses) == ('UNVERIFIED', 'HEALING_CAST_UNVERIFIED', extra.HEALING_ATTEMPTS) and v3['status'] != 'PASS')

class SteeringAndFinalMenu(TC):
    verdict = lambda self, s, r: {'status': s, 'reason': r, 'answer': {'choice': 'mcm_below', 'confidence': 0.93}}

    def test_steering_and_final_menu_and_navigation_scope(self):
        _ck(ui.steering(self.verdict('FAIL', 'VISION_WRONG_CHOICE')), 'status raw_status raw_reason', '["STEER","FAIL","VISION_WRONG_CHOICE"]')
        for st, rs in _jl('[["PASS","VISION_EXPECTED"],["UNVERIFIED","VISION_LOW_CONFIDENCE"],["UNVERIFIED","VISION_NO_VERIFIED_BACKEND"]]'):
            at((v := self.verdict(st, rs)) is ui.steering(v))
        at(ui.steering(None) is None)
        _ck(ui.ui_verdict({'path': 'x.png'}, 'skills', judge=lambda p, pr, ch, ex, profile_dir=None:
            _jl('{"status":"FAIL","reason":"VISION_WRONG_CHOICE","answer":{"choice":"english","confidence":0.95}}')),
            'status reason', '["FAIL","VISION_WRONG_CHOICE"]')
        body = (src := rtxt(Path(ui.__file__)))[src.index('def run_ui_checks'):]
        ae((1, 1, 0), (len(re.findall('steering\\(bounded_judge\\(path,.*?(?:_CHOICES|rows),', body, re.S)),
            body.count('steering(bounded_judge('), body.count('steering(judge(')))
        at(all(f'steering({f}' not in src for f in ('ui_verdict', 'camera_verdict', 'world_closed_verdict')) and 'row["status"] = steering' not in body)

TWEEN_SKILLS = '{\n\t"skseName":"StatsMenu",\n\t"menuName":"SKILLS",\n\t"icon":"skills",\n\t"priority":50,\n\t"category": "top"\n}'
CATEGORIES = '{\r\n\t"top":"character",\r\n\t"left":"inventory",\r\n\t"right":"journal",\r\n\t"bottom":"world"\r\n}'
CE_INI = (
    '\ufeff[Translations]\r\n\r\n# Text to display next to button hint\r\nbuttonCompareText = Compare\r\n'
    'damageLabelText = <font color="#D4D4D4" size="12">Damage:</font>\r\nnotApplicable = N/A\r\n'
    'normalWrapperEnd = </font>\r\nleftHand = Left Hand\r\n'
)

class TweenAndCompareIni(TC):
    entries = lambda self: tr.usable_dictionary(tr.load_dictionary(ROOT / 'config/cht-dictionary.json'))[0]

    def test_tween_menu_categories_and_provider_scan(self):
        usable = self.entries()
        for en, zh in _jl('{"ITEMS":"物品","MAGIC":"魔法","MAP":"地圖","QUESTS":"任務","SKILLS":"技能"}').items():
            ae(zh, usable.get(en), en)
        data, changed = tr.fill_tween_json(TWEEN_SKILLS.encode(), usable)
        doc = json.loads(data.decode('utf-8'))
        ae(({'SKILLS': '技能'}, '技能', _jl('{"skseName":"StatsMenu","icon":"skills","priority":50,"category":"top"}'), 'top'),
           (changed, doc['menuName'], {k: v for k, v in doc.items() if k != 'menuName'}, doc['category']))
        bom, _ = tr.fill_tween_json(b'\xef\xbb\xbf' + TWEEN_SKILLS.encode(), usable)
        at(bom.startswith(b'\xef\xbb\xbf') and tr.fill_tween_json(bom, usable) == (bom, {}))
        ae(((unk := TWEEN_SKILLS.replace('SKILLS', 'WHATEVER LABEL').encode()), {}), tr.fill_tween_json(unk, usable))
        src = rtxt(ROOT / 'tools/modops_translate.py')
        at(all(s in src for s in ('interface/tweenoptions/', 'surface = "tween_json"', 'interface/tweenoptions/categories/', '"categories/"')))
        d_cat, c_cat = tr.fill_tween_json(CATEGORIES.encode(), usable)
        doc_c = json.loads(d_cat.decode('utf-8'))
        at(set(c_cat) == {'character', 'inventory', 'journal', 'world'} and set(doc_c) == {'top', 'left', 'right', 'bottom'}
           and all(tr.classify(v) == 'CHT' for v in doc_c.values()))
        with tempfile.TemporaryDirectory() as tmp:
            mo2 = Path(tmp)
            put(mo2 / 'mods/Tween Menu Overhaul 1.2.1/interface/tweenoptions/skills.json', TWEEN_SKILLS)
            put(mo2 / 'mods/Tween Menu Overhaul 1.2.1/interface/tweenoptions/categories/categories.json', '{}')
            put(mo2 / 'mods/ModOps - CHT Fill/Interface/tweenoptions/skills.json', TWEEN_SKILLS.replace('SKILLS', '技能'))
            found = tr.resource_providers(mo2, ['Tween Menu Overhaul 1.2.1', 'ModOps - CHT Fill'])
        at(['Tween Menu Overhaul 1.2.1', 'ModOps - CHT Fill'] == [m for m, _ in found['interface/tweenoptions/skills.json']]
           and 'interface/tweenoptions/categories/categories.json' in found)

    def test_compare_equipment_ini(self):
        data, changed = tr.fill_compare_translation_ini(CE_INI.encode('utf-8'))
        text = data.decode('utf-8-sig')
        at(data.startswith(b'\xef\xbb\xbf') and all(s in text for s in (
            'buttonCompareText = 比較\r\n', 'damageLabelText = <font color="#D4D4D4" size="12">傷害:</font>\r\n',
            'leftHand = 左手', '# Text to display next to button hint', 'notApplicable = N/A', 'normalWrapperEnd = </font>')))
        ae(({'buttoncomparetext', 'damagelabeltext', 'lefthand'}, (data, {})), (set(changed), tr.fill_compare_translation_ini(data)))
        with tempfile.TemporaryDirectory() as tmp:
            mo2, bak = Path(tmp) / 'mo2', Path(tmp) / 'bak'
            tgt = put(mo2 / 'overwrite' / tr.CE_TRANSLATION_INI, CE_INI.encode('utf-8'))
            ae((3, CE_INI.encode('utf-8'), 0, []), (tr.localize_compare_equipment_ini(mo2, bak), rbytes(bak / (tgt.name + '.orig')),
                tr.localize_compare_equipment_ini(mo2, bak), list(tgt.parent.glob('*.modops-tmp'))))
            at('比較' in rtxt(tgt) and tr.localize_compare_equipment_ini(Path(tmp) / 'absent') == 0)
        ain('localize_compare_equipment(ctx)', rtxt(ROOT / 'tools/modops.py').split('def go_cht_fill(ctx, lstring=True):', 1)[1].split('def ', 1)[0])

class TabMenuAndCameraJudge(TC):

    def run_case(self, judge, *, tween_native=True):
        sender, native = _t20_qa.FakeSender(), _t20_qa.FakeNative()
        sender.native = native
        if not tween_native:
            orig = sender.key
            sender.key = lambda n, h=80: (orig(n, h), setattr(native, 'tween_open', False) if n == 'Tab' else None)
        return ui.run_ui_checks(sender, native, _cap, judge=judge, health_check=_false, sleep=_no)

    def test_tab_menu_and_camera_judge(self):
        seen = []
        r1 = self.run_case(lambda p, pr, ch, ex, **kw: (seen.append((ex, pr, ch)), _okj(ex))[1])
        e = next(x for x in seen if x[0] == 'all_zh')
        at(next(c for c in r1['checks'] if c['name'] == 'tween')['status'] == 'PASS' and 'some_english' in e[2] and 'ONE' in e[1])
        r2 = self.run_case(lambda p, pr, ch, ex, **kw: _jl(
            '{"status":"FAIL","reason":"VISION_WRONG_CHOICE","backend":"fake","answer":{"choice":"some_english","confidence":0.93}}'
        ) if ex == 'all_zh' and 'skills-nav' in str(p) else _okj(ex))
        at(next(c for c in r2['checks'] if c['name'] == 'tween')['status'] == 'FAIL' and r2['status'] != 'PASS')
        r3 = self.run_case(lambda p, pr, ch, ex, **kw: _okj(ex), tween_native=False)
        t3 = next(c for c in r3['checks'] if c['name'] == 'tween')
        at((t3['status'], t3['reason']) == ('UNVERIFIED', 'TWEEN_MENU_NOT_OPEN_NATIVE') and r3['status'] != 'PASS')
        for kind in 'inventory magic favorites map skills journal tween'.split():
            _, pr, ch, ex = ui.question_parts(kind)[1]
            at('EVERY visible UI label' in pr and 'some_english' in ch and 'english' in ch and ex == 'all_zh')
        for choice, exp_st, key, needle in _jl('[["below","FAIL","behind_level","below"],["no","FAIL","yes","no"],["whole_level","PASS",null,null]]'):
            sc = {}
            ae(exp_st, ui.camera_verdict({'path': 'x.png'}, judge=lambda p, pr, ch, ex, **kw: (sc.__setitem__(ex, dict(prompt=pr, choices=ch)),
                {'status': 'PASS' if (choice if choice in ch else ex) == ex else 'FAIL',
                 'answer': {'choice': choice if choice in ch else ex, 'confidence': 0.95}})[1])['status'])
            if key:
                ain(needle, sc[key]['choices'])
        ae(set('third_person jump_sprint draw_sword light_attacks power_attack block flames'.split()), set(wq.CAMERA_JUDGED_GROUPS))

    def test_deferred_checks_and_finalize_ui_result(self):
        sender, native = _t20_qa.FakeSender(), _t20_qa.FakeNative()
        sender.native = native
        deferred = []
        res = ui.run_ui_checks(sender, native, _cap, judge=lambda p, pr, ch, ex, **kw: _okj(ex), health_check=_false, sleep=_no,
                               phase='menus', deferred_checks=deferred)
        ae(('DEFERRED', 'UI_VISION_DEFERRED', 8), (res['status'], res['reason'], len(deferred)))
        _ck(ui.merge_ui_results(_jl('{"status":"DEFERRED","phase":"menus","checks":[],"navigation":[]}'),
            _jl('{"status":"UNVERIFIED","phase":"mcm","reason":"MCM_LIST_NOT_REACHED","checks":[],"navigation":[]}')),
            'status reason', '["UNVERIFIED","MCM_LIST_NOT_REACHED"]')
        pass_merge = ui.merge_ui_results(res, _jl('{"status":"PASS","phase":"mcm","checks":[],"navigation":[]}'))
        _ck(pass_merge, 'status phase', '["DEFERRED","all"]')
        ui.finalize_ui_result(pass_merge, mcm_gating=True)
        at(pass_merge['status'] == 'UNVERIFIED' and {'mcm_list', 'mcm_page'}.issubset(set(pass_merge['missing'])))
        for row, _frame, _extra, _name, _ro in deferred:
            ui.apply_ui_verdict(row, _jl('{"status":"PASS","backend":"fake","answer":{"choice":"screen_ok","confidence":0.97}}'))
        miss_skills = {**res, 'checks': [dict(r) for r in res['checks'] if r['name'] != 'skills']}
        ui.finalize_ui_result(miss_skills, mcm_gating=True)
        _ck(miss_skills, 'status missing', '["UNVERIFIED",["skills"]]')
        bad_close = {**res, 'checks': [dict(r, status='UNVERIFIED' if r['name'] == 'inventory_closed' else r['status']) for r in res['checks']]}
        ui.finalize_ui_result(bad_close, mcm_gating=True)
        _ck(bad_close, 'status missing', '["UNVERIFIED",[]]')
        ui.finalize_ui_result(res, mcm_gating=True)
        _ck(res, 'status reason', '["PASS","ALL_UI_AND_CLOSURES_JUDGED"]')

class Clock:
    t = 0.0
    now = lambda self: self.t
    sleep = lambda self, d: setattr(self, 't', self.t + d)

class StartupCombatRecovery(TC):

    def run_case(self, *, recover='ok', initially_protected=True, camera=True, max_wait_s=22):
        clock, calls, guards = Clock(), [], []
        state = {'ok': True, 'ready': True, 'protected': initially_protected, 'menu_blocked': False,
                 'in_combat': True, 'first_person': camera, 'third_person': False}

        def recover_combat():
            calls.append(clock.now())
            if recover == 'ok':
                state['in_combat'] = False
            return {'command': 'combat_quiet', 'ok': recover != 'refuse', 'ready': True, 'protected': True, 'in_combat': state['in_combat']}
        out = await_action_startup_quiet(read_log_stamp=lambda: 1, probe_state=lambda: (clock.sleep(0.1), dict(state))[1],
            valid_state=lambda x: x.get('ok') is True and x.get('ready') is True and x.get('protected') is True
                and x.get('in_combat') is False and x.get('first_person') != x.get('third_person'),
            recover_combat=recover_combat, guard=lambda: guards.append(clock.now()), health_check=_false, clock=clock.now, sleep=clock.sleep,
            min_settle_s=8, quiet_s=4, max_wait_s=max_wait_s, combat_recovery_after_s=5, combat_recovery_cooldown_s=3,
            max_combat_recoveries=2, sample_interval_s=1)
        return (out, calls, guards)

    def test_combat_recovery_variants_and_native_surface(self):
        out, calls, guards = self.run_case()
        ae(('PASS', 1, True, 4), (out['status'], len(calls), _at(out, 'combat_recoveries.0.accepted'), _at(out, 'samples.-1.consecutive_fast')), out)
        at(_at(out, 'samples.-1.quiet_s') >= 4 and len(guards) > 3)
        for kw, exp_st, exp_rs, exp_c in _jl((
            '[[{"recover":"stuck","max_wait_s":18},"UNVERIFIED","COMBAT_QUIET_NOT_VERIFIED",2],'
            '[{"recover":"refuse"},"UNVERIFIED","COMBAT_QUIET_REFUSED",1],'
            '[{"initially_protected":false,"max_wait_s":12},"UNVERIFIED","STARTUP_QUIET_DEADLINE",0],'
            '[{"camera":false,"max_wait_s":18},"UNVERIFIED","POST_COMBAT_NATIVE_STATE_UNVERIFIED",1]]'
        )):
            with self.subTest(**kw):
                o, c, _ = self.run_case(**kw)
                ae((exp_st, exp_rs, exp_c), (o['status'], o['reason'], len(c)))
        cpp = rtxt(ROOT / 'tools/qa_coc/ModOpsQACoc.cpp')
        for needle in _jl((
            '["command == \\"combat_quiet\\"","original.captured && !original.restoreRequested","player->StopCombat();",'
            '"actor->IsCombatTarget(player)","QA_COMBAT_TARGET_LIMIT","highActorHandles","middleHighActorHandles",'
            '"middleLowActorHandles","lowActorHandles","QA_COMBAT_CANDIDATE","\\"quiet_affected\\":{}",'
            '"quiet_player_still_in_combat","\\"restore_failed_terms\\":{}","QA_EQUIPMENT_RESTORE_FAILED_TERMS",'
            '"QA_COMBAT_MOUNT_REFUSED_STATE","IsWeaponDrawn() != original.drawn) player->DrawWeaponMagicHands(original.drawn)"]'
        )):
            ain(needle, cpp)
        quiet = cpp[cpp.index('command == "combat_quiet"'):cpp.index('QA_COMBAT_ALREADY_QUIET')]
        at('ToggleGlobalAI' not in cpp and '3000.0f' not in quiet and 'Is3DLoaded() &&' not in quiet
           and 3 == inspect.signature(await_action_startup_quiet).parameters['max_combat_recoveries'].default)

class McmCombatAndAtlasTests(TC):

    def test_mcm_mixed_language_and_combat_pending_and_atlas(self):
        _, prompt, choices, expected = ui.question_parts('mcm_page')[1]
        at(all(s in prompt for s in ('EVERY', 'even ONE', 'mixed Chinese-English')) and 'some_english' in choices and expected == 'all_zh')

        def mixed_judge(path, pr, ch, ex, profile_dir=None):
            if ex != 'all_zh':
                return {'status': 'PASS', 'backend': 'fixture', 'answer': {'choice': ex, 'confidence': 0.99}}
            at('even ONE' in pr and 'some_english' in ch)
            return _jl('{"status":"FAIL","reason":"VISION_WRONG_CHOICE","backend":"fixture","answer":{"choice":"some_english","confidence":0.99}}')
        _ck(ui.ui_verdict({'path': 'mixed-mcm.png'}, 'mcm_page', judge=mixed_judge), 'status answer.choice', '["FAIL","some_english"]')
        state = _jl((
            '{"ok":true,"ready":true,"protected":true,"tutorials_disabled":true,"bindings_standard":true,'
            '"menu_blocked":false,"sword_right":true,"left_empty":true,"in_combat":true}'
        ))
        nat = type('N', (), {'request': lambda s, cmd, **kw: dict(state) if cmd == 'prepare' else _err(AssertionError(cmd)),
                             'await_state': lambda s, rep, pred, **kw: rep if pred(rep) else _err(AssertionError(rep))})()
        with po(wq, '_save_check_world_frame', True):
            res = wq.protect_qa_player(type('S', (), {'guard': _no})(), {'path': 'arrival.png'}, None, native=nat)
        ae(('SENT', 'NATIVE_PROTECTION_VERIFIED_COMBAT_PENDING', False), (res['status'], res['reason'], wq.qa_native_ready(res['state'])))
        dictionary, _ = tr.usable_dictionary(tr.load_dictionary(ROOT / 'config/cht-dictionary.json'))
        ae(('阿特拉斯 地圖標記', '自動載入設定'), (dictionary['Atlas Map Markers'], dictionary['Autoload Settings']))
        src = '$ATLAS_AtlasMapMarkers\tAtlas Map Markers\r\n$AutoloadSettings_Header\tAutoload Settings\r\n'
        data, changed = tr.fill_translation_txt(bytes.fromhex('fffe') + src.encode('utf-16-le'), dictionary)
        rendered = data[2:].decode('utf-16-le')
        at(len(changed) == 2 and '$ATLAS_AtlasMapMarkers\t阿特拉斯 地圖標記\r\n' in rendered and '$AutoloadSettings_Header\t自動載入設定\r\n' in rendered)

locked_rename = lambda real: (lambda self, target: _err(PermissionError(13, 'access denied', None, 5))
                              if self.name == tr.FILL_MOD else real(self, target))

class LockedFillSwap(TC):

    def setUp(self):
        self.h = _x.ChtFillGoSmoke('test_real_pipeline_cache_and_exclusion')
        self.h.setUp()
        self.addCleanup(self.h.doCleanups)
        for n in 'ctx output set_dictionary receipt read_profile'.split():
            setattr(self, n, getattr(self.h, n))
        p = pn(modops, 'FILL_LOCK_DELAY', 0)
        p.start()
        self.addCleanup(p.stop)

    def files(self):
        return {p.relative_to(self.output): rbytes(p) for p in self.output.rglob('*') if p.is_file()}

    def test_locked_swap_inplace_sync_put_file_and_deactivation(self):
        old = set(modops.generate_cht_fill(self.ctx)['plugins'])
        self.set_dictionary({'Iron Sword': '鐵劍'})
        calls, fake = [], locked_rename(pathlib.Path.rename)
        with pn(pathlib.Path, 'rename', lambda s, t: (calls.append(1) if s.name == tr.FILL_MOD else None, fake(s, t))[1]):
            res = modops.go_cht_fill(self.ctx)
        new = set(res['plugins'])
        ae((modops.FILL_LOCK_RETRIES, False, 1, new, True),
           (len(calls), res['cached'], len(new), set(self.receipt()['plugins']), modops.generate_cht_fill(self.ctx)['cached']))
        at(all(not (self.output / n).exists() for n in old - new) and all((self.output / n).is_file() for n in new)
           and '+' + tr.FILL_MOD in rtxt(self.ctx.profile_dir / 'modlist.txt'))
        before, f_snap = self.read_profile(), self.files()
        self.set_dictionary({'Iron Sword': '鋼劍'})
        with pn(pathlib.Path, 'rename', locked_rename(pathlib.Path.rename)), po(modops, '_sync_fill_dir', se=[OSError('locked file'), None]), \
             pm('builtins.print') as printed:
            at(modops.go_cht_fill(self.ctx) is None)
        txt = ' '.join(str(c) for c in printed.call_args_list)
        at('CHT_FILL_STALE_LOCKED' in txt and 'deactivated' not in txt and self.read_profile() == before and self.files() == f_snap)
        folder = self.h.base / 'putfile'
        src, dst = put(folder / 'src.txt', b'new'), put(folder / 'dest.txt', b'old')
        real_rep, rc = modops.os.replace, []
        with pn(modops.os, 'replace', lambda a, b: rc.append(1) or (_err(PermissionError(13, 'denied', None, 5))
                if len(rc) < 3 else real_rep(a, b))):
            modops._put_file(src, dst)
        ae(b'new', rbytes(dst))
        put(dst, b'old')
        with po(modops.os, 'replace', se=PermissionError(13, 'denied', None, 5)):
            modops._put_file(src, dst)
        ae((b'new', ['src.txt', 'dest.txt']), (rbytes(dst), sorted((p.name for p in folder.iterdir()), reverse=True)))
        gen, b_deact = modops.generate_cht_fill(self.ctx), self.read_profile()
        self.set_dictionary({'Iron Sword': '鐵劍'})
        with po(modops, '_swap_fill_dir', se=OSError(2, 'gone')):
            at(modops.go_cht_fill(self.ctx) is None)
        self.h.assert_disabled(b_deact, gen['plugins'])

class SprintRetap(TC):

    class Bridge(_aq.Bridge):
        retapped = never = False

        def request(self, cmd, **kw):
            reply = super().request(cmd, **kw)
            if cmd == 'state' and not self.retapped:
                reply.update(sprinting=False, moving_forward=True, running=True)
            return reply
        await_state = _aq.PollingBridge.await_state

    class Sender(_aq.Sender):

        def retap(self, code):
            self.events.append(('retap', code))
            if not self.bridge.never:
                self.bridge.retapped = self.bridge.state['sprinting'] = True

    def test_sprint_retap_recovery_and_bounded_exhaustion(self):
        for never in (False, True):
            def factory(clock, never=never):
                b = self.Bridge(clock)
                b.never = never
                return b
            with pn(_aq, 'Sender', self.Sender):
                res, sender, _ = _aq.ActionQAOffline('run_actions').run_actions(bridge_factory=factory)
            row = res['groups'][1]
            if not never:
                ae(('PASS', 1, True, 1), (res['status'], row['sprint_retaps'], row['during']['sprinting'],
                    sum(1 for e in sender.events if isinstance(e, tuple) and e[0] == 'retap')))
                at('failing_criterion' not in row)
            else:
                ae(('UNVERIFIED', 'sprinting_true', wq.SPRINT_MAX_RETAPS), (res['status'], row['failing_criterion'], row['sprint_retaps']))

class LateStability(_t20_qa.FakeStability):

    def __init__(self, front_after_polls, **kw):
        super().__init__(**kw)
        self.polls, self.front_after = 0, front_after_polls

    def _foreground_hwnd(self):
        if self.front == 'other' and self.attempts:
            self.polls += 1
            if self.polls >= self.front_after:
                self.front = 'game'
        return super()._foreground_hwnd()

def real_sender(state):
    sent = []
    return (wq.InputSender(7, foreground_pid=lambda: 7 if state['front'] == 'game' else 99,
        foreground_hwnd=lambda: 1 if state['front'] == 'game' else 2, main_hwnd=lambda pid: 1, last_input=lambda: 1,
        send_scan=lambda code, up: sent.append((code, up)), sleep=_no), sent)

def wrapped(stab, state, tries=3):
    raw, sent, events = *real_sender(state), []

    class Link:
        __getattr__ = lambda self, name: getattr(stab, name)

        def _foreground_skyrim(self, pid, *, trace=None, allow_alt=False):
            ok, err = stab._foreground_skyrim(pid, trace=trace, allow_alt=allow_alt)
            state['front'] = stab.front
            return (ok, err)
    refocus = refocus_mod.make_refocus(7, Link(), sender=raw, events=events, tries=tries, sleep=_no)
    return (refocus_mod.RefocusSender(raw, refocus), raw, sent, events)

class SetupLoss(TC):

    def test_refocus_regain_failure_late_private_and_wiring(self):
        proxy, _, sent, events = wrapped(_t20_qa.FakeStability(accept_on=2,
            thief=_jl('{"hwnd":2,"pid":99,"exe":"windowsterminal.exe","class":"CASCADIA_HOSTING_WINDOW_CLASS","title":"Windows Terminal"}')),
            {'front': 'other'})
        proxy.key('Enter', 10)
        at(sent and _pk(events[0], 'thief_exe tries regained') == ['windowsterminal.exe', 2, True])
        proxy, _, sent, events = wrapped(_t20_qa.FakeStability(accept_on=None), {'front': 'other'})
        self.assertRaises(wq.ForegroundLost, lambda: proxy.key('Enter', 10))
        at(([], [3, False]) == (sent, _pk(events[0], 'tries regained'))
           and refocus_mod.make_refocus(1, LateStability(front_after_polls=4), events=[], sleep=_no)())
        proxy, raw, _, events = wrapped(_t20_qa.FakeStability(accept_on=1), {'front': 'other'})
        ae((99, []), (proxy._foreground_pid(), events))
        src = rtxt(ROOT / 'tools/modops_worldqa.py')
        at(raw._last_injected_tick is proxy._last_injected_tick and 'sender = ui_sender = modops_refocus.RefocusSender(' in src
           and ' sender = InputSender(state["pid"])' not in src)

class SaveCheckLoss(TC):

    def test_save_check_console_regain_and_refuse(self):
        proxy, _, _, events = wrapped(_t20_qa.FakeStability(accept_on=1), {'front': 'other'})
        out = wq.send_guarded_console_command(proxy, 'save ' + wq.QA_SAVE_NAME, sleep=_no)
        at('REFUSED_FOREGROUND' != out['status'] and len(events) == 1 and events[0]['regained'])
        proxy, _, sent, events = wrapped(_t20_qa.FakeStability(accept_on=None), {'front': 'other'})
        out = wq.send_guarded_console_command(proxy, 'save ' + wq.QA_SAVE_NAME, sleep=_no)
        ae(('REFUSED_FOREGROUND', 3, []), (out['status'], events[0]['tries'], sent))

class ImeTimeout(TC):

    class Backend:
        pid_of = staticmethod(lambda hwnd: 7)
        get_context = staticmethod(_no)
        default_ime_hwnd = staticmethod(lambda hwnd: 5)

        def message(self, hwnd, command, value=0, timeout_ms=300):
            raise TimeoutError('SendMessageTimeoutW failed or timed out')

    def test_ime_timeouts_and_verify_veto_comment(self):
        out = ime.close_window_ime(7, 1, backend=self.Backend(), main_hwnd=lambda pid: 1)
        at('IME_UNVERIFIED' == out['status'] and 'TimeoutError' in out['error'])
        guard = ime.GameImeGuard(7, backend=self.Backend(), main_hwnd=lambda pid: 1)
        for _ in range(4):
            out = guard.ensure(hwnd=1, retry=True)
        at('IME_UNVERIFIED' == out['status'] and 'IME_UNVERIFIED is visual QA evidence, not a VERIFY_PASS veto' in rtxt(ROOT / 'tools/modops.py'))

SPAWN = set('run Popen check_output check_call call'.split())
PRE_GAME_ONLY = {'modops_bootstrap.py', 'modops_build_pipeline.py'}
SUBPROCESS_KWARGS = set('capture_output text check stdout stderr stdin'.split())

def spawn_call(node):
    fn = node.func
    if isinstance(fn, ast.Attribute) and isinstance(fn.value, ast.Name) and fn.value.id == 'subprocess' and fn.attr in SPAWN:
        return True
    if isinstance(fn, ast.Name) and fn.id in ('runner', 'execute'):
        return bool(node.args) and isinstance(node.args[0], ast.List) or any(k.arg in SUBPROCESS_KWARGS for k in node.keywords)
    return isinstance(fn, ast.BoolOp) and any(isinstance(v, ast.Attribute) and ast.unparse(v) in {'subprocess.' + n for n in SPAWN} for v in fn.values)

class NoConsoleWindowScan(TC):

    def test_spawn_sites_terminate_tree_and_service_cs(self):
        missing, seen = [], 0
        for path in sorted((ROOT / 'tools').glob('modops*.py')):
            if path.name in PRE_GAME_ONLY:
                continue
            tree = ast.parse((src := rtxt(path)))
            owner = {id(inner): fn for fn in ast.walk(tree) if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)) for inner in ast.walk(fn)}
            for node in ast.walk(tree):
                if isinstance(node, ast.Call) and spawn_call(node):
                    seen += 1
                    if any((k.arg == 'cwd' and ast.unparse(k.value) == 'ctx.mo2') or k.arg == 'creationflags' for k in node.keywords):
                        continue
                    fn = owner.get(id(node))
                    if fn is not None and any(a.arg == getattr(node.func, 'id', '') and ast.unparse(d) == 'run_hidden'
                                              for a, d in zip(fn.args.kwonlyargs, fn.args.kw_defaults) if d):
                        continue
                    if any(k.arg is None for k in node.keywords) and fn is not None and 'creationflags' in ast.get_source_segment(src, fn):
                        continue
                    missing.append(f'{path.name}:{node.lineno}')
        at(seen > 20)
        ae([], missing)
        calls = []
        shared.terminate_tree(5, runner=lambda args, **kw: calls.append(kw))
        ae(getattr(shared.subprocess, 'CREATE_NO_WINDOW', 0), calls[0]['creationflags'])
        svc = rtxt(ROOT / 'tools/launcher/Service.cs')
        at(len((starts := [m.start() for m in re.finditer('new ProcessStartInfo\\(', svc)])) >= 3)
        for st in starts:
            txt = svc[st:st + 900]
            if not (txt.startswith('new ProcessStartInfo("explorer.exe"') or 'service-fake-child' in txt or 'go --profile' in txt[:200]):
                ain('CreateNoWindow', txt)
        ain('psi.UseShellExecute = false; psi.CreateNoWindow = true;', rtxt(ROOT / 'tools/launcher/Bootstrap.cs'))

class ThiefOwnerAndFocusRerun(TC):
    TABLE = {int(k): tuple(v) for k, v in _jl((
        '{"4":[0,"system"],"100":[4,"svchost.exe"],"200":[100,"windowsterminal.exe"],"201":[200,"openconsole.exe"],'
        '"202":[201,"python.exe"],"203":[202,"tasklist.exe"],"300":[4,"unrelated.exe"]}'
    )).items()}

    def test_thief_ancestry_and_refocus_events(self):
        with po(stability, '_process_cmdlines') as lines:
            info = stability.process_ancestry(200, table=self.TABLE)
        lines.assert_not_called()
        _ck(info, 'pid ppid exe parent_exe children.1.exe cmdline!', '[200,100,"windowsterminal.exe","svchost.exe","python.exe",false]')
        ae([201, 202, 203], [c['pid'] for c in info['children']])
        with po(stability, '_process_table', self.TABLE), po(stability, '_process_cmdlines', {200: 'wt.exe -d D:/x', 202: 'python.exe job.py'}) as clines:
            live = stability.process_ancestry(200)
        at(_pk(live, 'cmdline children.1.cmdline') == ['wt.exe -d D:/x', 'python.exe job.py']
           and clines.call_args[0][0] == [200, 201, 202, 203] and stability.process_ancestry(999, table=self.TABLE)['ppid'] is None)
        if os.name == 'nt':
            with fixture.real_host():
                me = stability.process_ancestry(os.getpid())
            at(me['pid'] == os.getpid() and isinstance(me['ppid'], int) and me['exe'].endswith('.exe'))

        class Stab(_t20_qa.FakeStability):
            process_ancestry = lambda self, pid: stability.process_ancestry(pid, table=ThiefOwnerAndFocusRerun.TABLE)
        events = []
        at(refocus_mod.make_refocus(1, Stab(
            thief=_jl('{"hwnd":7,"pid":200,"exe":"windowsterminal.exe","class":"CASCADIA_HOSTING_WINDOW_CLASS","title":"Windows PowerShell"}'),
            accept_on=1), events=events, sleep=_no)())
        _ck(events[0]['thief_owner'], 'pid ppid children.1.exe', '[200,100,"python.exe"]')

    def test_mid_hold_focus_rerun_and_key_release(self):
        def run_with(lost_calls, regain):
            cnt, orig = {'lost': 0, 'regain': 0}, _aq.Sender.button

            def btn(s, name, ms, *, during=None):
                if name == 'right' and ms == 1800 and cnt['lost'] < lost_calls:
                    cnt['lost'] += 1
                    s.sent += 1
                    raise wq.ForegroundLost('foreground is not the main HWND of Skyrim PID 1')
                return orig(s, name, ms, during=during)
            with pn(_aq.Sender, 'button', btn), mock.patch.object(_aq.Sender, 'regain_focus',
                lambda s: cnt.__setitem__('regain', cnt['regain'] + 1) or regain, create=True):
                return (_aq.ActionQAOffline('run_actions').run_actions()[0], cnt)
        r1, c1 = run_with(1, True)
        ae(('PASS', 1, 1, ['flames'], True), (r1['status'], c1['regain'], [g['name'] for g in r1['groups']].count('flames'),
            [n['group'] for n in r1['focus_reruns']], _at(r1, 'focus_reruns.0.regained')))
        r2, c2 = run_with(2, True)
        at(r2['status'] != 'PASS' and r2['failed_group'] == 'flames' and c2['regain'] == 1)
        _ck(run_with(1, False)[0], 'status failed_group focus_reruns.0.regained', '["UNVERIFIED","flames",false]')
        state, sent = {'front': 'game'}, []
        raw = wq.InputSender(7, foreground_pid=lambda: 7 if state['front'] == 'game' else 99,
            foreground_hwnd=lambda: 1 if state['front'] == 'game' else 2, main_hwnd=lambda pid: 1, last_input=lambda: 1,
            send_scan=lambda code, up: sent.append((code, up)), sleep=lambda _: state.update(front='other'))
        with self.assertRaises(wq.ForegroundLost):
            raw.key('W', 500)
        ae(([(wq.SCAN['W'], False), (wq.SCAN['W'], True)], (True, False)),
           (sent, (refocus_mod.RefocusSender(object(), lambda: True).regain_focus(), refocus_mod.RefocusSender(object(), None).regain_focus())))

def verdict(expected, choice, conf):
    status = 'UNVERIFIED' if conf < vision.THRESHOLD else 'PASS' if choice == expected else 'FAIL'
    reason = 'VISION_LOW_CONFIDENCE' if conf < vision.THRESHOLD else 'VISION_EXPECTED' if choice == expected else 'VISION_WRONG_CHOICE'
    return {'status': status, 'reason': reason, 'backend': 'fake', 'answer': {'choice': choice, 'confidence': conf}}

class CameraSplit(TC):

    def run_cam(self, answers):
        calls = []
        return (ui.camera_verdict({'path': 'a.png'}, judge=lambda p, pr, ch, ex, **kw: (calls.append((p, ex)), answers(p, ex))[1]), calls)

    def test_camera_verdict_and_extra_frame_recheck(self):
        out, calls = self.run_cam(lambda p, e: verdict(e, e, 0.9))
        ae((('PASS', {'yes', 'behind_level'}, {'visibility', 'position'}), 'FAIL', 'FAIL'),
           ((out['status'], {e for _, e in calls}, set(out['parts'])),
            self.run_cam(lambda p, e: verdict(e, 'partly' if e == 'yes' else e, 0.95))[0]['status'],
            self.run_cam(lambda p, e: verdict(e, 'below' if e == 'behind_level' else e, 0.95))[0]['status']))
        out, _ = self.run_cam(lambda p, e: verdict(e, e, 0.6 if e == 'yes' else 0.9))
        ae(('UNVERIFIED', 'VISION_LOW_CONFIDENCE', 0.8), (out['status'], out['reason'], vision.THRESHOLD))
        group = _jl('{"screenshot":{"path":"first.png"},"camera_extra_screenshot":{"path":"extra.png"}}')
        seen = []
        judge = lambda p, pr, ch, ex, **kw: (seen.append(p), verdict(ex, ex, 0.5 if p == 'first.png' else 0.9))[1]
        _ck(ui.camera_group_verdict(group, judge=judge), 'status recheck.first_screenshot', '["PASS","first.png"]')
        ae({'first.png', 'extra.png'}, set(seen))
        seen.clear()
        ae(('UNVERIFIED', {'first.png'}), (ui.camera_group_verdict(dict(group, camera_extra_screenshot=None), judge=judge)['status'], set(seen)))

class NoInlineJudging(TC):

    def test_no_inline_judging_order_and_timing(self):
        result = _aq.ActionQAOffline('run_actions').run_actions()[0]
        ae('PASS', result['status'], result.get('reason'))
        for name in wq.CAMERA_RECHECK_GROUPS:
            row = next(g for g in result['groups'] if g['name'] == name)
            extra_p = row['camera_extra_screenshot']['path']
            at((extra_p.endswith(name + '-recheck.png') or name + '-recheck' in extra_p) and 'camera_verdict' not in row)
        order = models.DEFAULT_ORDERS['vision']
        at('camera_judge' not in wq.run_action_qa.__code__.co_varnames
           and ('claude-cli', 'agy') == (order[0], order[1]['backend']) and 'systemone' not in order)
        listing = _jl('{"jobs":{"vision":[{"backend":"claude-cli"}]},"backends":[{"name":"claude-cli","status":"AVAILABLE"}]}')
        with tempfile.TemporaryDirectory() as d:
            img = put(Path(d) / 'x.png', b'\x89PNG\r\n\x1a\n' + b'0' * 200)
            out = vision.judge(img, 'q', {'a': 'A', 'b': 'B'}, 'a', listing=listing,
                               invoke=lambda *a: _jl('{"ok":true,"answer":{"choice":"a","confidence":0.9,"reason":"ok"}}'))
        at('claude-cli' == out['backend'] and 'elapsed_s' in out and 'elapsed_s' in out['attempts'][0])

class MenuSplit(_t20_qa.UIFlowOffline):

    def test_menu_split_and_rejudge(self):
        r = ui.ui_verdict({'path': 'm.png'}, 'inventory', judge=lambda p, pr, c, e, **kw: verdict(e, 'some_english' if e == 'all_zh' else e, 0.95))
        ae(('FAIL', {'screen', 'language'}), (r['status'], set(r['parts'])))
        seen = []

        def judge(path, prompt, choices, expected, **kw):
            if expected in ('screen_ok', 'all_zh'):
                seen.append(path)
                if path.endswith('mcm_page.png') or ('mcm_page' in path and 'recheck' not in path):
                    return verdict(expected, expected, 0.5)
            return self.judge(path, prompt, choices, expected)
        at([c for c in self.run_case(judge=judge)['checks'] if c['name'] == 'mcm_page'][-1].get('extra_screenshot')
           and any('recheck' in p for p in seen))

    def test_mcm_page_low_confidence_splash_steps_to_subpage(self):
        for reason, want_status in _jl('[["VISION_LOW_CONFIDENCE","PASS"],["VISION_NO_VERIFIED_BACKEND","UNVERIFIED"]]'):
            seen = []

            def judge(path, prompt, choices, expected, **kw):
                if expected == 'screen_ok' and 'mcm_page' in str(path):
                    seen.append(str(path))
                    if 'retry' not in str(path):
                        return {'status': 'UNVERIFIED', 'reason': reason, 'backend': 'fake', 'answer': {'choice': 'other', 'confidence': 0.7}}
                    return verdict(expected, expected, 0.95)
                return self.judge(path, prompt, choices, expected)
            self.capture = lambda lbl: {'path': f'fake/{lbl}.png',
                'image': {'grid': [50.0 if lbl == 'ui-mcm-page-probe' and i == 19 else 40.0 for i in range(144)]}}
            row = [c for c in self.run_case(judge=judge)['checks'] if c['name'] == 'mcm_page'][-1]
            ae((True, want_status), (any('retry' in p for p in seen), row['status']), reason)

def make_pex(strings):
    from _helpers import pex_bytes
    return pex_bytes(strings, tail=b'TAILBYTES')

class PexNotifications(TC):
    dic = _jl('{"PDGAXP Initialised!":"PDGAXP 已初始化！","MCM: Registered":"MCM：已註冊","new menu(s).":"個新選單。"}')

    def test_pex_replacement_allowlist_providers_and_dictionary(self):
        out, changed = tr.fill_pex_notifications(make_pex([b'Notification', b'PDGAXP Initialised!', b'OnInit']), 'PDGAXP_playerscript', self.dic)
        ae((({'PDGAXP Initialised!': 'PDGAXP 已初始化！'}, [b'Notification', 'PDGAXP 已初始化！'.encode(), b'OnInit'], True), (out, {}), {}),
           ((changed, tr._pex_string_table(out)[1], out.endswith(b'TAILBYTES')), tr.fill_pex_notifications(out, 'PDGAXP_playerscript', self.dic),
            tr.fill_pex_notifications(make_pex([b'MCM: Registered ', b' new menu(s).']), 'UnlistedModScript', self.dic)[1]))
        at('unlistedmodscript' not in tr.PEX_NOTIFICATIONS)
        _, ski = tr.fill_pex_notifications(make_pex([b'MCM: Registered ', b' new menu(s).']), 'SKI_ConfigManager', self.dic)
        ae({'MCM: Registered ', ' new menu(s).'}, set(ski))
        at(all(v.strip() and not any(c.isascii() and c.isalpha() for c in v.replace('MCM', '')) for v in ski.values()), ski)
        ae({}, tr.fill_pex_notifications(make_pex([b'PDGAXP Initialised!']), 'OtherScript', self.dic)[1])
        with self.assertRaises(ValueError):
            tr.fill_pex_notifications(b'not a pex at all', 'PDGAXP_playerscript', self.dic)
        with tempfile.TemporaryDirectory() as d:
            put(Path(d) / 'mods/ModA/Scripts/PDGAXP_playerscript.pex', make_pex([b'PDGAXP Initialised!']))
            put(Path(d) / 'mods/ModA/Scripts/Unlisted.pex', make_pex([b'x']))
            found = tr.resource_providers(Path(d), ['ModA'])
        at('scripts/pdgaxp_playerscript.pex' in found and 'scripts/unlisted.pex' not in found and '"pex_notifications"' in rtxt(Path(tr.__file__)))
        real = tr.load_dictionary(ROOT / 'config/cht-dictionary.json')
        at(all(k in real for k in ('PDGAXP Initialised!', 'MCM: Registered', 'new menu(s).')))

class HudAndZoomChecks(TC):

    def test_hud_wait_language_prompt_and_camera_zoom(self):
        frame = lambda c: {'path': 'x.png', 'image': {'qa_menu_regions': {'notification': [200] * c + [10] * (240 - c)}}}
        seq, s1, s2 = iter(_jl('[10,6,1,0,0]')), [], []
        q = ui.wait_hud_quiet(lambda l: frame(next(seq)), _no, sleep=s1.append, clock=lambda: len(s1))
        ae((['QUIET', 4], 'TIMEOUT', 'HUD_REGION_UNAVAILABLE', 'UNVERIFIED'), (_pk(q, 'status polls'),
            ui.wait_hud_quiet(lambda l: frame(20), _no, max_s=6, sleep=s2.append, clock=lambda: 2 * len(s2))['status'],
            ui.wait_hud_quiet(lambda l: {'path': 'x'}, _no, sleep=_no)['reason'],
            ui.wait_hud_quiet(lambda l: _err(OSError('gone')), _no, sleep=_no)['status']))
        prompt = ui.question_parts('inventory')[1][1]
        at(all(w in prompt for w in 'acronyms key numbers Completionist notification'.split()) and 0.8 == vision.THRESHOLD
           and {'third_person', 'jump_sprint'} <= set(wq.CAMERA_RECHECK_GROUPS))
        wheels = []
        _aq.Sender.wheel = lambda self_s, n: wheels.append(n)
        try:
            res = _aq.ActionQAOffline('run_actions').run_actions()[0]
        finally:
            del _aq.Sender.wheel
        by_name = {g['name']: g for g in res['groups']}
        ae(('PASS', [-6, -6, 6, 6], wq.THIRD_PERSON_ZOOM_DETENTS, wq.THIRD_PERSON_ZOOM_DETENTS),
           (res['status'], wheels, by_name['sheathe_first_person'].get('zoom_restored_detents'), by_name['third_person'].get('zoom_out_detents')))
        for n in ('third_person', 'jump_sprint'):
            ain('-recheck', by_name[n]['camera_extra_screenshot']['path'])

def make_fill(root, files, receipt_files=None):
    out = md(Path(root) / 'ModOps - CHT Fill')
    outputs = {rel: hashlib.sha256(data).hexdigest() for rel, data in files.items() if put(out / rel, data)}
    outputs.update(receipt_files or {})
    wjson(out / '.modops-cht-fill.json', {'schema': 'modops.cht-fill-receipt.v1', 'mod': 'ModOps - CHT Fill', 'outputs': outputs})
    return out

class Round10And11Tests(TC):

    def run_with(self, fail_flames, fail_resync=False):
        real, seen = _aq.Bridge.request, _jl('{"flames":0,"resync_pending":false,"resync_failed":0}')

        def request(bridge, cmd, *, guard=None, timeout=3):
            if cmd == 'flames':
                seen['flames'] += 1
                if seen['flames'] <= fail_flames:
                    seen['resync_pending'] = True
                    bridge.clock.sleep(timeout)
                    raise wq.NativeQAError('NATIVE_REPLY_TIMEOUT')
            elif seen['resync_pending'] and cmd == 'state':
                seen['resync_pending'] = False
                if fail_resync:
                    seen['resync_failed'] += 1
                    raise wq.NativeQAError('NATIVE_REPLY_TIMEOUT')
            return real(bridge, cmd, guard=guard, timeout=timeout)
        with pn(_aq.Bridge, 'request', request):
            return (_aq.ActionQAOffline('run_actions').run_actions()[0], seen)

    def test_timeout_reruns_and_language_exceptions(self):
        r0, _ = self.run_with(0)
        r1, s1 = self.run_with(1)
        fl1 = [g for g in r1['groups'] if g['name'] == 'flames']
        _ck(r0, 'status native_reruns', '["PASS",[]]')
        _ck(r1, 'status native_reruns.0.group native_reruns.0.reason native_reruns.0.resync.ok native_reruns.0.first_attempt.reason',
            '["PASS","flames","NATIVE_REPLY_TIMEOUT",true,"NATIVE_REPLY_TIMEOUT"]')
        ae((2, 1, 1, [2, 'PASS', True]), (s1['flames'], len(r1['native_reruns']), len(fl1), _pk(fl1[0], 'attempt status during.casting_flames')))
        r2, s2 = self.run_with(2)
        fl2 = [g for g in r2['groups'] if g['name'] == 'flames']
        r3, s3 = self.run_with(1, fail_resync=True)
        fl3 = [g for g in r3['groups'] if g['name'] == 'flames']
        at((r2['status'], r2['reason'], s2['flames'], len(r2['native_reruns']), fl2[0]['attempt'], fl2[0]['status'])
           == ('UNVERIFIED', 'NATIVE_REPLY_TIMEOUT', 2, 1, 2, 'UNVERIFIED') and _at(r2, 'native_reruns.0.first_attempt.reason'))
        ae((('UNVERIFIED', 1, False, False), 'Rainbows Remade initialized'),
           ((r3['status'], s3['flames'], _at(r3, 'native_reruns.0.resync.ok'), 'attempt' in fl3[0]), ui.LANGUAGE_EXCEPTION_LINE))
        for kind in ('inventory', 'map', 'main_menu'):
            prompt = ui.question_parts(kind)[1][1]
            at("'Rainbows Remade initialized'" in prompt and 'any other wording is English' in prompt and prompt.count('Rainbows') == 1)
        lang_p = lambda k: dict((x, p) for x, p, _, _ in ui.question_parts(k))['language']
        lang, menu = lang_p('mcm_list'), lang_p('main_menu')
        at(all(s in lang for s in ('MCM: Registered <N> new menu(s).', 'MOD NAMES', 'SkyUI logo'))
           and 'news panel' in menu and 'must still be Traditional Chinese' in menu and 'news panel' not in lang_p('inventory'))

    def test_fill_receipt_security_junctions_and_inplace_swap(self):
        def inv(out):
            with self.assertRaisesRegex(modops.ModopsError, 'CHT_FILL_RECEIPT_INVALID'):
                modops.check_cht_fill_receipt(out, 'before-launch')
        good = hashlib.sha256(b'x').hexdigest()
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            ae([], modops.cht_fill_receipt_mismatches(root / 'nothing'))
            with self.assertRaises(modops.ModopsError):
                modops.check_cht_fill_receipt(root / 'ModOps - CHT Fill', 'after-game', True)
            out = make_fill(root, {'Scripts/ski_configmanager.pex': b'translated', 'a.txt': b'x'})
            ae([], modops.cht_fill_receipt_mismatches(out))
            modops.check_cht_fill_receipt(out, 't')
            modops.check_cht_fill_receipt(out, 'after-game', True)
            put(out / 'Scripts/ski_configmanager.pex', b'original FastLean bytes')
            with self.assertRaises(modops.ModopsError) as c_rev:
                modops.check_cht_fill_receipt(out, 'after-game')
            at('CHT_FILL_RECEIPT_MISMATCH[after-game]' in str(c_rev.exception) and 'ski_configmanager.pex' in str(c_rev.exception))
            with self.assertRaises(modops.ModopsError):
                modops.check_cht_fill_receipt(make_fill(root / 'm', {'a.txt': b'x'}, {'Scripts/gone.pex': '0' * 64}), 'before-launch')
            o2 = make_fill(root / 'inv', {'a.txt': b'x'})
            (o2 / '.modops-cht-fill.json').unlink()
            inv(o2)
            put(o2 / '.modops-cht-fill.json', '{not json')
            inv(o2)
            inv(make_fill(root / 'empty', {}))
            wjson(o2 / '.modops-cht-fill.json', {'schema': 'other', 'mod': 'Someone Else', 'outputs': {'a.txt': good}})
            inv(o2)
            md(o2 / 'sub')
            bad_outs = [{'a.txt': v} for v in (None, good[:10], good.upper())] + [{'sub': '0' * 64}] + [{k: good} for k in _jl((
                '["../outside.txt","/abs.txt","C:/abs.txt","a/../b.txt","a\\\\b.txt","NUL","nul.txt","sub/COM1.log",'
                '"lpt9 .","a:stream","a\\u0000b.txt","a\\u001fb.txt","a\\nb.txt"]'
            ))]
            for outputs in bad_outs:
                wjson(o2 / '.modops-cht-fill.json', {'schema': 'modops.cht-fill-receipt.v1', 'mod': 'ModOps - CHT Fill', 'outputs': outputs})
                inv(o2)
            with po(modops, '_fill_output_unsafe', se=ValueError('embedded null')):
                inv(make_fill(root / 've', {'a.txt': b'x'}))
            put((o_van := make_fill(root / 'van', {'a.txt': b'x'})) / 'a.txt', b'tampered')
            real_load = modops.load_json
            with pn(modops, 'load_json', lambda p, *a, **k: ((res := real_load(p, *a, **k)), Path(p).unlink())[0]), \
                 self.assertRaisesRegex(modops.ModopsError, 'CHT_FILL_RECEIPT_MISMATCH'):
                modops.check_cht_fill_receipt(o_van, 'after-game')
            ml = md(root / 'ml')
            af(modops.cht_fill_enabled(ml))
            put(ml / 'modlist.txt', '+ModOps - CHT Fill\n')
            at(modops.cht_fill_enabled(ml))
            with po(Path, 'read_bytes', se=PermissionError('denied')), self.assertRaisesRegex(modops.ModopsError, 'CHT_FILL_RECEIPT_INVALID'):
                modops.cht_fill_enabled(ml)
            put(ml / 'modlist.txt', b'\xff\xfe\x00bad\x80')
            with self.assertRaises(modops.ModopsError):
                modops.cht_fill_enabled(ml)
            outside, out_j = root / 'outside', make_fill(root / 'j', {'a.txt': b'x'})
            put(outside / 'payload.txt', b'EXTERNAL')
            link = out_j / 'linked'
            made = subprocess.run(['cmd.exe', '/d', '/c', 'mklink', '/J', str(link), str(outside)], capture_output=True, text=True) if os.name == 'nt' else None
            ok = made is not None and made.returncode == 0
            if not ok:
                try:
                    os.symlink(str(outside), str(link), target_is_directory=True)
                    ok = True
                except (OSError, NotImplementedError):
                    pass
            if ok:
                try:
                    wjson(out_j / '.modops-cht-fill.json', {'schema': 'modops.cht-fill-receipt.v1', 'mod': 'ModOps - CHT Fill',
                        'outputs': {'linked/payload.txt': hashlib.sha256(b'EXTERNAL').hexdigest()}})
                    inv(out_j)
                finally:
                    try:
                        link.unlink()
                    except OSError:
                        link.rmdir()
            if os.name == 'nt':
                o_sw = make_fill(root / 'sw', {'a.txt': b'old', 'Scripts/ski_configmanager.pex': b'original'})
                pkg = make_fill(root / 'pkg', {'a.txt': b'new', 'Scripts/ski_configmanager.pex': b'translated', 'Scripts/PDGAXP_playerscript.pex': b't2'})
                kernel = ctypes.WinDLL('kernel32', use_last_error=True)
                kernel.CreateFileW.restype = wintypes.HANDLE
                handle = kernel.CreateFileW(str(o_sw / 'a.txt'), 3221225472, 3, None, 3, 128, None)
                try:
                    with pn(modops, 'FILL_LOCK_DELAY', 0), pm('builtins.print'):
                        ae('inplace', modops._swap_fill_dir(o_sw, pkg, root / 'previous'))
                    ae(([], b'translated'), (modops.cht_fill_receipt_mismatches(o_sw), rbytes(o_sw / 'Scripts/ski_configmanager.pex')))
                finally:
                    kernel.CloseHandle(handle)

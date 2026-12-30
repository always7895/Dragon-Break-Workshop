import ast, contextlib, inspect, json, tempfile, textwrap, unittest
from pathlib import Path
from unittest import mock
from fixture import ROOT, pn, po, rtxt, ae, af, ain, at
import modops, modops_combat_qa as cq, modops_stability as st, modops_worldqa as wq
_jl = json.loads

class Clock:

    def __init__(self):
        self.t = 0.0

    def monotonic(self):
        return self.t

    def sleep(self, s):
        self.t += s

class World:
    late_s = 2.1

    def __init__(self, clock, **fail):
        self.clock, self.fail, self.calls = (clock, set(fail), [])
        self.s = {**_jl((
            '{"ok":true,"ready":true,"protected":true,"menu_blocked":false,"staggered":false,"attack_s'
            'tate":0,"weapon_drawn":true,"ready_weapon_input_enabled":true,"third_person":true,"first_'
            'person":false,"stamina_current":100.0,"shout_equipped":false,"dummy_present":false,"dummy'
            '_loaded":false,"dummy_dead":false,"dummy_health":100.0,"dummy_distance":140.0,"dummy_stag'
            'gered":false,"dummy_ragdoll":false,"dummy_stagger_latched":false,"dummy_stagger_events":0'
            ',"dummy_ai_held":false,"dummy_ref":0,"horse_present":false,"horse_loaded":false,"mounted"'
            ':false,"tdm_lock_known":true,"tdm_target_lock":false,"tk_dodging":false,"tk_dodge_events"'
            ':0,"dodge_notify":-1,"last_graph_event":"","shout_recovery":0.0,"right_weapon_type":1,"ri'
            'ght_is_sword":true,"right_empty":false,"face_loaded":false,"face_distance":0.0,"face_came'
            'ra":false,"perf_frames":0}'
        )), 'pos_x': wq.QA_SPOT['x'], 'pos_y': wq.QA_SPOT['y'], 'pos_z': wq.QA_SPOT['z'], 'yaw': wq.QA_SPOT['yaw']}
        if 'rehold_cancels' in self.fail: self.fail.add('dies_on_release')
        self.misses = _jl('{"light_retry":4,"power_retry":3}')
        self.last_input, self.swing_distances, self.dead_at, self.aimed, self.mouses, self.keys, self.events = None, [], None, False, [], [], []
        for k, upd in (('combat', {'in_combat': True}), ('combat_sticky', {'in_combat': True}), ('lock_unknown', {'tdm_lock_known': False}),
                       ('sheathed', {'weapon_drawn': False}), ('shield', _jl('{"shield_worn":true,"weapon_drawn":false,"right_empty":true,"right_is_sword":false}'))):
            if k in self.fail: self.s.update(upd)
        self.r_drops = 2 if 'drop_draw_twice' in self.fail else 10 ** 6 if 'drop_draw_all' in self.fail else 0

    def request(self, command, guard=None, timeout=6.0):
        s = self.s
        ok = True
        self.calls.append(command)
        self.events.append(('cmd', command))
        self.clock.t += 0.05
        if getattr(self, 'auto_drawn_at', None) is not None and self.clock.t >= self.auto_drawn_at:
            s['weapon_drawn'], self.auto_drawn_at = (True, None)
        if getattr(self, 'dismount_at', None) is not None and self.clock.t >= self.dismount_at:
            (s.update(mounted=False), setattr(self, 'dismount_at', None)) if self.__dict__.pop('dismount_seen', False) else setattr(self,
                'dismount_seen', True)
        if getattr(self, 'sit_at', None) is not None and self.clock.t >= self.sit_at:
            (s.update(sitting=True), setattr(self, 'sit_at', None), self.events.append(('sit',)))
        if command == 'state' and getattr(self, '_dodge_ticks', 0) > 0:
            self._dodge_ticks -= 1
            if self._dodge_ticks == 0:
                s['tk_dodging'] = False
        if getattr(self, 'armed', False):
            if command == 'combat_spawn':
                self.armed = False
            elif command == 'state':
                s.update(dummy_dead=True, dummy_ragdoll=True)
                self.armed = False
        if self.dead_at is not None and self.clock.t >= self.dead_at:
            s['dummy_dead'] = True
            if 'killmove' in self.fail:
                s.update(attack_state=0, third_person=True)
        elif self.dead_at is not None and 'killmove' in self.fail:
            s.update(attack_state=1, third_person=False)
        if command == 'spot':
            ok = 'spot_refused' not in self.fail
            s.update(pos_x=wq.QA_SPOT['x'], pos_y=wq.QA_SPOT['y'], pos_z=wq.QA_SPOT['z'], yaw=wq.QA_SPOT['yaw'])
            if 'spot' in self.fail or ('spot_once' in self.fail and self.calls.count('spot') == 2):
                s['pos_x'] += 900
        elif command == 'combat_spawn':
            if 'spawn' in self.fail:
                ok = False
            elif not ('hold' in self.fail and s['dummy_present'] or ('late_dead' in self.fail and s['dummy_dead']) or ('killmove' in self.fail
                and self.dead_at is not None) or ('dies_on_release' in self.fail and s['dummy_dead'])):
                s.update(dummy_present=True, dummy_loaded=True, dummy_ai_held=True, dummy_dead=False, dummy_distance=140.0,
                    dummy_ref=0 if 'noref' in self.fail else s['dummy_ref'] or 1092370)
                self.aimed = True
        elif command == 'combat_quiet':
            self.quiets = getattr(self, 'quiets', 0) + 1
            if 'combat_stuck' not in self.fail and ('combat_sticky' not in self.fail or self.quiets > 1):
                s['in_combat'] = False
        elif command == 'draw':
            if (ok := (not s.get('in_combat') and 'draw_refused' not in self.fail)):
                s['weapon_drawn'] = True
        elif command == 'shout':
            if s.get('in_combat'):
                ok = False
            else:
                s['shout_equipped'] = ok = 'shout_arm' not in self.fail
        elif command == 'combat_engage':
            if getattr(self, 'pending_death', False):
                if 'rehold_cancels' in self.fail:
                    self.armed = True
                else:
                    s.update(dummy_dead=True, dummy_ragdoll=True)
            s['dummy_ai_held'] = self.aimed = False
        elif command == 'combat_heal':
            if s['dummy_dead'] and 'lingering_kill' in self.fail:
                ok = False
            else:
                s.update(dummy_health=20.0 if 'stuck' in self.fail else 100.0, dummy_stagger_latched=False, dummy_staggered=False)
        elif command == 'combat_hp1':
            if 'newref' in self.fail:
                s['dummy_ref'] += 1
            if 'drift' in self.fail:
                self.fail.discard('drift')
                s['dummy_distance'] = 232.0
            if 'hp1_never' in self.fail:
                s['dummy_health'] = 29.0
            elif 'hp1_once' in self.fail:
                self.fail.discard('hp1_once')
            else:
                s['dummy_health'] = 1.0
        elif command == 'combat_weapon_1h':
            s.update(right_weapon_type=1, right_is_sword=True, right_empty=False, in_combat=True if 'aggro' in self.fail else s.get('in_combat'))
            if 'late_auto_draw' in self.fail:
                s['weapon_drawn'], self.auto_drawn_at = (False, self.clock.t + 0.9)
        elif command == 'combat_weapon_2h':
            s.update(right_weapon_type=5 if '2h' not in self.fail else 1, right_is_sword=False, right_empty=False, shield_worn=False)
        elif command == 'combat_weapon_unarmed':
            s.update(right_weapon_type=-1, right_is_sword=False, right_empty=True)
        elif command == 'combat_dodge':
            if 'dodge_refused_once' in self.fail:
                self.fail.remove('dodge_refused_once')
                s['dodge_notify'], ok = (0, False)
            else:
                s['dodge_notify'] = 0 if 'dodge_refused' in self.fail else 1
                ok = s['dodge_notify'] == 1
                if 'dodge_noanim' not in self.fail:
                    s['tk_dodge_events'] += 1
                if 'dodge_stamina' not in self.fail:
                    s['stamina_current'] = 85.0
                if ok and 'dodge_drift' in self.fail:
                    s['pos_x'] -= 117.7
                    s['tk_dodging'] = True
                    self._dodge_ticks = 3
        elif command.startswith('face_') and command != 'face_end':
            ok = 'face' not in self.fail
            if 'face_slip' in self.fail and command == 'face_sigrid':
                self.slips = getattr(self, 'slips', 0) + 1
                ok = self.slips != 3
            self.held = getattr(self, 'held', s['weapon_drawn'])
            s.update(face_loaded=ok, face_camera=ok, first_person=ok, third_person=not ok, weapon_drawn=False,
                face_distance=43.0 if 'face_close' in self.fail else 90.0)
            if command == 'face_dummy':
                s['pos_x'] = wq.QA_SPOT['x'] + 90.0 if 'face_dummy_small_drift' in self.fail else s['pos_x'] + 300
        elif command == 'face_end':
            s.update(face_camera=False, first_person=False, third_person=True, weapon_drawn=self.__dict__.pop('held', s['weapon_drawn']))
            if not hasattr(self, 'face_dummy_end_x'):
                self.face_dummy_end_x = s['pos_x']
        elif command == 'combat_remove':
            if 'roadside' in self.fail and (not hasattr(self, 'sit_at')):
                (s.update(in_combat=True, sitting=False), setattr(self, 'sit_at', None))
            s.update(dummy_present=False, horse_present=False, dummy_ref=0)
            self.fresh = True
        elif command == 'combat_horse':
            if not s['horse_present']:
                self.horses = getattr(self, 'horses', 0) + 1
            s.update(horse_present=True, horse_loaded='horse' not in self.fail)
        elif command == 'combat_mount':
            s['mounted'] = 'mount' not in self.fail and (not ('mount_first_refused' in self.fail and getattr(self, 'horses',
                0) < 2)) and wq.qa_at_spot(s)
            if 'roadside' in self.fail:
                self.sit_at = self.clock.t + 1.0
        reply = dict(s, ok=ok, command=command)
        if guard:
            guard()
        return reply

    def guard(self):
        return None

    def mouse(self, dx, dy, steps=10):
        (self.mouses.append((dx, dy)), self.events.append(('mouse', dx, dy)))

    def key(self, name, ms=80, during=None):
        s = self.s
        self.keys.append((name, ms))
        self.events.append(('key', name, ms))
        if during:
            during()
        if name == 'Z':
            aimed, self.aimed = (self.aimed, False)
            if 'shout_cd' not in self.fail:
                s['shout_recovery'] = 15.0
            if 'shout_stagger' not in self.fail and aimed:
                s['dummy_stagger_latched'] = True
        elif name == 'E' and s['mounted'] and ('slow_dismount' in self.fail):
            self.dismount_at = self.clock.t + 3.5
        elif name == 'E' and s['mounted'] and ('dismount' not in self.fail) and (not ('roadside' in self.fail and s['pos_x'] < wq.QA_SPOT['x'] + 100)):
            s['mounted'] = False
        elif name == 'R' and getattr(self, 'auto_drawn_at', None) is not None:
            self.auto_drawn_at = None
        elif name == 'R' and self.r_drops > 0:
            self.r_drops -= 1
        elif name == 'R' and s.get('shield_worn'):
            pass
        elif name == 'R':
            s['weapon_drawn'] = not s['weapon_drawn']
        elif name == 'W':
            s['pos_x'] += ms * 0.25

    def button(self, name, ms, during=None, first_ms=600):
        s = self.s
        self.events.append(('button', name, ms))
        if name == 'middle':
            self.presses = getattr(self, 'presses', 0) + 1
            if 'lock' not in self.fail and (not ('lock_second' in self.fail and self.presses == 1)):
                s['tdm_target_lock'] = not s['tdm_target_lock']
            return
        aimed, self.aimed = (self.aimed, False)
        if (miss := ('power_retry' if ms >= 1000 else 'light_retry')) in self.fail and self.misses[miss] > 0:
            self.misses[miss], aimed = (self.misses[miss] - 1, False)
        if 'stuck' in self.fail and s['dummy_health'] <= 1.0 and (not getattr(self, 'fresh', False)):
            aimed = False
        self.swing_distances.append(s['dummy_distance'])
        if s['right_empty'] and ('drop_unarmed_once' in self.fail or 'drop_unarmed_all' in self.fail):
            self.fail.discard('drop_unarmed_once')
            s['attack_state'] = 0
            if during:
                during()
            return
        s['attack_state'] = 2 if 'no_attack_state' not in self.fail and 'events_only' not in self.fail else 0
        if 'no_attack_state' not in self.fail:
            s['attack_events'] = s.get('attack_events', 0) + 3
        if during:
            during()
        s['attack_state'] = 0
        if ms >= 1000:
            if 'power' not in self.fail and aimed:
                if 'stagger_only' in self.fail:
                    s['dummy_staggered'] = True
                else:
                    s['dummy_health'] -= 12.0
                    if 'lingering_kill' in self.fail:
                        s.update(dummy_health=-5.0, dummy_dead=True)
        elif 'light_once' in self.fail:
            self.fail.discard('light_once')
        elif 'light' not in self.fail and aimed:
            s['dummy_health'] = max(0.0, s['dummy_health'] - 8.0)
            if s['dummy_health'] <= 1.0 + (0.0 if 'kill' not in self.fail else -1) and s['dummy_health'] < 1.5 and ('kill' not in self.fail) and ('dies_on_release' not in self.fail):
                s['dummy_dead'] = True
            if s['dummy_health'] <= 0 and 'kill' not in self.fail and ('dies_on_release' not in self.fail):
                s['dummy_dead'] = True
        if aimed and s['dummy_health'] <= 1.0 and ('kill' not in self.fail):
            if 'dies_on_release' in self.fail:
                self.pending_death = True
            elif 'killmove' in self.fail:
                self.dead_at = self.clock.t + 4.0
            elif 'late_dead' in self.fail:
                self.dead_at = self.clock.t + self.late_s
            else:
                s['dummy_dead'] = True

def run(**fail):
    clock, shots = (Clock(), [])
    world = World(clock, **fail)
    return (cq.run_combat(world, world, capture=lambda l: shots.append(l) or {'path': l + '.png'}, health_check=lambda: None,
        window_state=lambda: {'hung': False}, clock=clock.monotonic, sleep=clock.sleep), world, shots)
rows = lambda result: {r['name']: r for r in result['groups']}

class CombatGroupTests(unittest.TestCase):

    def test_face_all_pass_and_failures(self):
        result, world, shots = run(face_slip=1)
        at((rows(result)['face_sigrid']['status'], shots.count('combat-face-sigrid'),
            len([x for x in shots if x.startswith('combat-face-sigrid')])) == ('PASS', 1,
            cq.FACE_SHOTS) and world.calls.count('face_sigrid') >= 6 + cq.FACE_SHOTS)
        seen = []

        def judge(p, *_a, **_k):
            return (seen.append(p), {'status': 'PASS' if p == 'b.png' else 'FAIL'})[1]
        ae(('PASS', ['a.png', 'b.png'], 'FAIL', 'PASS'), (cq.judge_face(['a.png', 'b.png', 'c.png'], judge)['status'], list(seen),
            cq.judge_face(['a.png', 'c.png'], judge)['status'], cq.judge_face('b.png', judge)['status']))
        res, w, _ = run()
        r = rows(res)
        ae('PASS', res['status'], [(x['name'], x['reason']) for x in res['groups']])
        at(all((r[n]['status'] == 'PASS' for n in ('spot', 'dummy_spawn', 'face_dummy', 'shout_arm', 'light_attack', 'power_attack', 'tdm_lock_on',
            'tk_dodge', 'shout_cast', 'two_handed', 'unarmed', 'kill', 'dummy_removed', 'mount_dismount', 'face_alvor', 'face_sigrid', 'face_khajiit'))) and ([f['subject'] for f in res['faces']], {f['label'] for f in res['frames'] if f['label'] in ('midswing', 'shout', 'mounted')}, [c for c in w.calls if c == 'combat_remove'][-1]) == (_jl('["dummy","alvor","sigrid","khajiit"]'), {'midswing', 'shout', 'mounted'}, 'combat_remove') and (not (w.s['dummy_present'] or w.s['horse_present'])) and w.s['third_person'] and r['tk_dodge']['stamina_dropped'])
        res_dr, w_dr, _ = run(dodge_refused_once=True)
        ae(('PASS', 2), (rows(res_dr)['tk_dodge']['status'], w_dr.calls.count('combat_dodge')))
        for flag, name, reason in _jl((
            '[["spot","spot","QA_SPOT_UNVERIFIED"],["light","light_attack","LIGHT_ATTACK_NO_HEALTH_DROP'
            '"],["power","power_attack","POWER_ATTACK_NO_STAGGER"],["lock","tdm_lock_on","TDM_LOCK_ON_N'
            'OT_OBSERVED"],["dodge_refused","tk_dodge","TK_DODGE_EVENT_REFUSED"],["dodge_noanim","tk_do'
            'dge","TK_DODGE_ANIMATION_NOT_OBSERVED"],["2h","two_handed",null],["no_attack_state","two_h'
            'anded","TWO_HANDED_NO_ATTACK_STATE"],["kill","kill","DUMMY_NOT_DEAD"],["mount","mount_dism'
            'ount","MOUNT_NOT_OBSERVED"],["dismount","mount_dismount","DISMOUNT_NOT_OBSERVED"],["face",'
            '"face_alvor","FACE_NOT_FRAMED"],["shout_arm","shout_arm","SHOUT_NOT_EQUIPPED"],["lock_unkn'
            'own","tdm_lock_on","TDM_GRAPH_VARIABLE_UNREADABLE"],["horse","mount_dismount","HORSE_NOT_L'
            'OADED"]]'
        )):
            res_f, w_f, _ = run(**{flag: True})
            at((row := rows(res_f)[name])['status'] != 'PASS' and (not reason or row['reason'] == reason)
                and (res_f['status'] == ('PASS' if name in cq.REPORT_ONLY_ROWS else 'UNVERIFIED')) and (not (w_f.s['dummy_present']
                or w_f.s['horse_present'])) and w_f.s['third_person'], row)

    def test_combat_behaviors_and_budget_losses(self):
        def _rr(row, **kw):
            r, w, _ = run(**kw)
            return rows(r)[row], r, w
        rk, res, world = _rr('kill', hp1_once=True)
        r_la = rows(res)['light_attack']
        at((res['status'], world.calls.count('combat_hp1'), wq.qa_at_spot(world.s), world.calls.count('spot'),
            (r_la['status'], r_la['dummy_distance']), (rk['status'], rk['reason'], rk['dummy_ref'], rk['fresh_dummy']))
           == ('PASS', 2, True, 6, ('PASS', 140.0), ('PASS', 'DUMMY_KILLED_SAME_ACTOR', 1092370, False))
           and 'combat_spawn' in world.calls[world.calls.index('combat_engage'):])
        res_hold = run(hold=True)[0]
        at(all(rows(res_hold)[n]['status'] == 'UNVERIFIED' and 'DUMMY_HOLD_UNVERIFIED' in rows(res_hold)[n]['reason']
               for n in 'light_attack power_attack kill'.split()))
        for kw, row_n, checks in _jl((
            '[[{"newref":true},"kill",{"status":"FAIL","reason":"DUMMY_ACTOR_CHANGED"}],'
            '[{"noref":true},"kill",{"status":"UNVERIFIED","reason":"DUMMY_REF_UNVERIFIED"}],'
            '[{"stagger_only":true},"power_attack",{"status":"FAIL","reason":"POWER_ATTACK_NO_STAGGER","dummy_staggered":true}],'
            '[{"power":true},"power_attack",{"status":"FAIL","reason":"POWER_ATTACK_NO_STAGGER","dummy_staggered":false}],'
            '[{},"shout_cast",{"status":"PASS"}],[{"shout_cd":true},"shout_cast",{"status":"PASS"}],'
            '[{"shout_stagger":true},"shout_cast",{"status":"PASS"}],'
            '[{"dodge_stamina":true},"tk_dodge",{"status":"PASS","stamina_dropped":false}],'
            '[{"killmove":true},"kill",{"status":"PASS","swings":1}],'
            '[{"dies_on_release":true},"kill",{"status":"PASS","dummy_dead":true}],'
            '[{"rehold_cancels":true},"kill",{"status":"PASS","swings":1}]]'
        )):
            got = _rr(row_n, **kw)[0]
            for ck, cv in checks.items(): ae(cv, got[ck], (kw, ck))
        rk_d, res_d, w_d = _rr('kill', drift=True)
        rk_fail = _rr('kill', kill=True)[0]
        rk_hp1, res_hp1, w_hp1 = _rr('kill', hp1_never=True)
        rp = _rr('power_attack')[0]
        at(rk_d['status'] == 'PASS' and sum(r['name'] == 'kill' for r in res_d['groups']) == 1 and w_d.swing_distances
           and max(w_d.swing_distances) <= cq.DUMMY_MELEE_REACH
           and (rk_fail['status'], rk_fail['reason'], rk_fail['swings'], rk_fail['attack_states']) == ('FAIL', 'DUMMY_NOT_DEAD', cq.KILL_SWINGS, [2])
           and (rk_hp1['status'], rk_hp1['reason'], w_hp1.calls.count('combat_hp1'), res_hp1['status'], rk_hp1['report_only'],
                res_hp1['rows']['kill'], len(res_hp1['rows'])) == ('UNVERIFIED', 'DUMMY_ONE_HEALTH_UNVERIFIED', 3, 'PASS', True, 'UNVERIFIED', 17)
           and rp['status'] == 'PASS' and not rp['dummy_staggered'] and rp['health_after'] < rp['health_before'])
        r_so, r_sr = run(spot_once=True)[0], run(spot_refused=True)[0]
        ae(('PASS', 1, wq.QA_SPOT['x'] + 900, 'FAIL', 'QA_SPOT_REFUSED', True, True), (r_so['status'], len(r_so['spot_misses']),
            r_so['spot_misses'][0]['pos_x'], rows(r_sr)['spot']['status'], rows(r_sr)['spot']['reason'], r_sr['spot_misses'][0]['refused'],
            'in_combat' in r_sr['spot_misses'][0]))
        r_sc = run(shout_cd=True, shout_stagger=True)[0]
        rc_sc = rows(r_sc)['shout_cast']
        ae(('SHOUT_NOT_CAST_NO_EVIDENCE', None, 'PASS', 'UNVERIFIED', 'FAIL'),
           (rc_sc['reason'], rc_sc.get('report_only'), rows(r_sc)['shout_arm']['status'], r_sc['status'], rc_sc['status']))
        for flag in ('combat', 'combat_sticky'):
            res_c, w_c, _ = run(**{flag: True})
            at((rows(res_c)['shout_arm']['status'], rows(res_c)['shout_cast']['status'], res_c['status']) == ('PASS', 'PASS', 'PASS')
               and w_c.calls.index('combat_quiet') < w_c.calls.index('shout'))
        r_lk, w_lk, _ = run(lingering_kill=True)
        at(r_lk['status'] == 'PASS' and rows(r_lk)['tdm_lock_on']['status'] == 'PASS' and w_lk.calls.count('combat_remove') >= 2)
        rl2, _, w_l2 = _rr('tdm_lock_on', lock_second=True)
        rmf, _, w_mf = _rr('mount_dismount', mount_first_refused=True)
        ae(('PASS', 2, 'PASS', 2), (rl2['status'], w_l2.presses - 1, rmf['status'], w_mf.horses))
        for late in (2.1, 3.55):
            World.late_s = late
            try: ae('PASS', _rr('kill', late_dead=True)[0]['status'])
            finally: World.late_s = 2.1
        rk_st, r_st, w_st = _rr('kill', stuck=True)
        at(rk_st['status'] == 'PASS' and rk_st['fresh_dummy'] and w_st.calls.count('combat_hp1') == 1 and r_st['status'] == 'PASS'
           and rk_st['swings'] < cq.KILL_SWINGS)
        r_ev = rows(run(events_only=True)[0])
        for name in ('two_handed', 'unarmed'):
            ae(('PASS', True, 0), (r_ev[name]['status'], r_ev[name]['attack_event_seen'], r_ev[name]['attack_states'][0]))
        r_sp = rows(run(spawn=True)[0])
        ae(('DUMMY_NOT_READY', 'SKIPPED_NO_DUMMY'), (r_sp['dummy_spawn']['reason'], r_sp['light_attack']['reason'].split(':')[-1]))
        def _rc(w, **kw):
            return cq.run_combat(w, w, capture=lambda l: {'path': l}, health_check=lambda: None, window_state=lambda: {'hung': False},
                                 clock=w.clock.monotonic, sleep=w.clock.sleep, **kw)
        res1 = _rc(World(Clock()), budget_s=0.2)
        w2, w3 = World(Clock()), World(Clock())
        w2.s['protected'] = False
        res2 = _rc(w2)
        orig = w3.request
        w3.request = lambda cmd, **kw: (w3.s.__setitem__('protected', False) if cmd == 'combat_hp1' else None, orig(cmd, **kw))[1]
        kill = rows(res3 := _rc(w3))['kill']
        at(res1['status'] == 'UNVERIFIED' and any(r['reason'] == 'COMBAT_ACTION_BUDGET' for r in res1['groups'])
           and 'QA_PROTECTION_LOST' in rows(res2)['spot']['reason'] and len(res2['groups']) == 1 and 'report_only' not in kill
           and 'QA_PROTECTION_LOST' in kill['reason'] and (res3['groups'][-1]['name'], res3['status']) == ('kill', 'UNVERIFIED'))
        for fail_n, exp_st in _jl('[[1,"PASS"],[2,"UNVERIFIED"]]'):
            w4, hits = World(Clock()), [0]
            o4 = w4.request
            def flaky(cmd, _o=o4, _h=hits, _fn=fail_n, **kw):
                if cmd == 'combat_weapon_1h' and _h[0] < _fn:
                    _h[0] += 1
                    raise wq.NativeQAError('NATIVE_REPLY_TIMEOUT')
                return _o(cmd, **kw)
            w4.request = flaky
            r4_la = rows(_rc(w4))['light_attack']
            ae((exp_st, fail_n == 1), (r4_la['status'], bool(r4_la.get('native_retry'))))

class PerfFaceAndWiringTests(unittest.TestCase):

    def monitor(self, base, peak):
        m = cq.VramMonitor(query=lambda: None)
        m.baseline_mib, m.peak_mib, m.samples = (base, peak, 3)
        return m

    def frames(self, **kw):
        return {**_jl('{"frames":9000,"seconds":95.0,"median_fps":120.0,"p1_low_fps":80.0,"avg_fps":118.0,"max_frame_ms":30.0}'), **kw}

    def test_perf_vista_vram_face_and_wiring(self):
        ae(100.0, cq.native_perf((reply := _jl((
            '{"ok":true,"perf_frames":10,"perf_seconds":1.0,"perf_median_fps":100.0,"perf_p1_low_fps":7'
            '0.0,"perf_avg_fps":99.0,"perf_max_frame_ms":20.0}'
        ))))['median_fps'])
        for bad in (dict(reply, perf_frames=None), dict(reply, ok=False), None):
            at(cq.native_perf(bad) is None)
        m = self.monitor(2000, 20000)
        ep = cq.evaluate_perf
        for fkw, mon, fg_v, k, exp in (
            ({}, m, None, 'status', 'PASS'), ({'median_fps': 29.9}, m, None, 'status', 'FAIL'),
            ({'median_fps': 29.9}, m, None, 'reason', 'PERF_MEDIAN_FPS_BELOW_30'),
            ({'p1_low_fps': 29.0, 'avg_fps': 29.0}, m, None, 'reason', 'PERF_P1_LOW_FPS_BELOW_30'),
            ({}, self.monitor(2000, 2000 + 27 * 1024), None, 'status', 'FAIL'),
            ({}, self.monitor(2000, 2000 + 27 * 1024), None, 'reason', 'PERF_VRAM_DELTA_ABOVE_27GB'),
            ({}, self.monitor(2000, 2000 + 27 * 1024 - 1), None, 'status', 'PASS'),
            ({'max_frame_ms': 100.0}, m, None, 'status', 'PASS'),
            ({'max_frame_ms': 100.1, 'avg_fps': 29.5}, m, None, 'status', 'FAIL'),
            ({'max_frame_ms': 120.0, 'avg_fps': 29.5}, m, None, 'reason', 'PERF_HITCH_ABOVE_100MS'),
            ({'median_fps': 25.0, 'p1_low_fps': 20.0}, m, False, 'reason', 'PERF_MEDIAN_FPS_BELOW_30'),
            ({'median_fps': 25.0, 'p1_low_fps': 20.0}, m, None, 'reason', 'PERF_MEDIAN_FPS_BELOW_30'),
            ({'median_fps': 29.9}, m, True, 'reason', 'PERF_MEDIAN_FPS_BELOW_30'),
            ({'p1_low_fps': 29.0, 'avg_fps': 29.0}, m, True, 'reason', 'PERF_P1_LOW_FPS_BELOW_30'),
            ({'frames': 0}, m, None, 'reason', 'PERF_SAMPLE_UNAVAILABLE'),
            ({'seconds': 20.0}, m, None, 'reason', 'PERF_SAMPLE_TOO_SHORT'),
            ({'avg_fps': 29.0}, m, None, 'reason', 'PERF_MEDIAN_FPS_BELOW_30'),
        ):
            kw_e = {} if fg_v is None else {'frame_generation': fg_v}
            ae(exp, ep(self.frames(**fkw), mon, **kw_e)[k], (fkw, k))
        rfg = ep(self.frames(median_fps=25.0, p1_low_fps=20.0), m, frame_generation=True)
        ra = ep(self.frames(median_fps=130.0), m, active=self.frames(median_fps=25.0, seconds=30.0))
        rb = ep(self.frames(median_fps=100.0), m, active=self.frames(median_fps=120.0))
        rv = ep(self.frames(), self.monitor(None, 3000))
        ae(('FAIL', (30.0, 30.0), 'FAIL', 'PERF_MEDIAN_FPS_BELOW_30', 25.0, 'PASS', 100.0, 'PASS', 'PERF_SAMPLE_UNAVAILABLE', 'UNVERIFIED',
            'PERF_VRAM_UNAVAILABLE'), (rfg['status'], (rfg['gates']['median_fps_min'], rfg['gates']['p1_low_fps_min']), ra['status'], ra['reason'],
            ra['median_fps_active'], rb['status'], rb['median_fps_gated'], ep(self.frames(), m, active=None)['status'], ep(None, m)['reason'],
            rv['status'], rv['reason']))
        r = cq.evaluate_vista_perf((frames := self.frames(seconds=24.0)),
            (locked := _jl('{"ok":true,"vista_locked":true,"vista_weather":1,"vista_hour":12.0}')), frame_generation=False)
        ae(('PASS', 'PERF_VISTA_GATES_MET', 12.0, 'PASS'), (r['status'], r['reason'], r['game_hour'], cq.evaluate_vista_perf(self.frames(seconds=24.0,
            median_fps=65.0), locked, True)['status']))
        for fkw, fg, exp in _jl((
            '[[{"seconds":24.0,"median_fps":25.0},false,"PERF_VISTA_MEDIAN_FPS_BELOW_30"],'
            '[{"seconds":24.0,"median_fps":25.0},true,"PERF_VISTA_MEDIAN_FPS_BELOW_30"],'
            '[{"seconds":24.0,"max_frame_ms":120.0,"avg_fps":29.5},false,"PERF_VISTA_HITCH_ABOVE_100MS"],'
            '[{"seconds":5.0},false,"PERF_VISTA_SAMPLE_TOO_SHORT"],[null,false,"PERF_VISTA_SAMPLE_UNAVAILABLE"]]'
        )):
            ae(exp, cq.evaluate_vista_perf(None if fkw is None else self.frames(**fkw), locked, fg)['reason'])
        for bad in (None, {'ok': True, 'vista_locked': False}, {'ok': False, 'vista_locked': True}):
            ae('PERF_VISTA_LOCK_UNCONFIRMED', cq.evaluate_vista_perf(frames, bad)['reason'])
        spiky = self.frames(avg_fps=89.3, median_fps=93.1, p1_low_fps=20.6, max_frame_ms=954.1)
        ae([('PASS', True), ('PASS', True), ('PASS', False)], [(r['status'], r.get('spike_exempted', False)) for r in (ep(spiky, m),
            cq.evaluate_vista_perf(dict(spiky, seconds=24.0), locked), ep(self.frames(), m))])
        p1 = {'status': 'PASS', 'reason': 'PERF_GATES_MET'}
        p2 = {'status': 'FAIL', 'reason': 'PERF_MEDIAN_FPS_BELOW_30'}
        p3 = {'status': 'PASS', 'reason': 'PERF_GATES_MET'}
        cq.merge_vista(p1, {'status': 'FAIL', 'reason': 'PERF_VISTA_HITCH_ABOVE_100MS'})
        cq.merge_vista(p2, {'status': 'UNVERIFIED', 'reason': 'PERF_VISTA_LOCK_UNCONFIRMED'})
        cq.merge_vista(p3, {'status': 'PASS', 'reason': 'PERF_VISTA_GATES_MET'})
        ae(('FAIL', 'PERF_VISTA_HITCH_ABOVE_100MS', 'PERF_MEDIAN_FPS_BELOW_30', 'PASS'), (p1['status'], p1['reason'], p2['reason'], p3['status']))
        sent = []
        waits = []
        sample = _jl((
            '{"ok":true,"perf_frames":2000,"perf_seconds":24.0,"perf_median_fps":100.0,"perf_p1_low_fps'
            '":70.0,"perf_avg_fps":99.0,"perf_max_frame_ms":20.0}'
        ))

        def req(c):
            return (sent.append(c),
                _jl('{"ok":true,"vista_locked":true,"vista_weather":7,"vista_hour":12.0}') if c == 'vista_lock' else sample if c == 'perf_stop' else {'ok': True})[1]
        for cmd_list, cond_fn, exp in ((_jl('["vista_lock","perf_reset","perf_start","perf_stop","vista_release"]'), lambda s: False, ('PASS',
            cq.PERF_VISTA_SETTLE_S)),):
            rv = wq.run_vista_perf(req, lambda s: waits.append(s) or cond_fn(s), None, False)
            ae((exp[0], cmd_list, [exp[1], cq.PERF_VISTA_SECONDS]), (rv['status'], sent, waits))
        for r_call, check_fn in ((lambda: wq.run_vista_perf(req, lambda s: True, None, False), lambda rv0: rv0 is None
            and sent[-1] == 'vista_release'), (lambda: wq.run_vista_perf(lambda c: sent.append(c) or None, lambda s: False, None, False),
            lambda rv0: (rv0['status'], rv0['reason'], sent) == ('UNVERIFIED', 'PERF_VISTA_LOCK_UNCONFIRMED', ['vista_lock',
            'vista_release'])), (lambda: wq.run_vista_perf(req, lambda s: False, wq.NativeSessionBudget(end=100.0, clock=lambda: 99.0), False),
            lambda rv0: (rv0['status'], rv0['reason'], sent) == ('UNVERIFIED', 'PERF_VISTA_NATIVE_SESSION_BUDGET', []))):
            sent.clear()
            at(check_fn(r_call()))
        src, values = (rtxt(ROOT / 'tools/qa_coc/ModOpsQACoc.cpp'), iter([1000, 5000, 3000]))
        for needle in _jl((
            '["sky->ForceWeather(weather, true)","ReleaseWeatherOverride()","float hour = 12.0f","calen'
            'dar->gameHour->value = hour","\\"vista_locked\\":{}","Vista(false);"]'
        )):
            ain(needle, src)
        ae((1000, 5000, 3000), ((vm := cq.VramMonitor(query=lambda: next(values))).take_baseline(), vm.sample(), vm.sample()))
        at((vm.baseline_mib, vm.peak_mib, cq.nvidia_smi_used_mib(run=lambda *a, **k: type('O', (), {'returncode': 0,
            'stdout': '1200\n31000\n'})())) == (1000, 5000, 31000) and cq.nvidia_smi_used_mib(run=lambda *a,
            **k: (_ for _ in ()).throw(OSError('no nvidia-smi'))) is None)

        def scan(dlls):
            return ((d := Path(tempfile.mkdtemp())), (d / 'modops-skse-scan.json').write_text(json.dumps({'dlls': dlls}), 'utf-8'), d)[2]

        def good():
            return _jl((
                '{"combat_qa":{"status":"PASS"},"perf":{"status":"PASS"},"face_discoloration_fix":{"status"'
                ':"PASS"},"combat_vision":{"face-dummy":{"status":"PASS"},"face-alvor":{"status":"PASS"},"f'
                'ace-sigrid":{"status":"PASS"},"tpose-mounted":{"status":"PASS"}}}'
            ))
        ae(('PASS', 'LOADED', 'FACE_FIX_DLL_NOT_EFFECTIVE', 'FACE_FIX_DLL_MISSING', 'SKSE_SCAN_MISSING', None), (cq.face_fix_check((ok := scan(_jl((
            '[{"dll":"FaceGenFixes.dll","effective":true,"mod":"Face Discoloration Fix SE 1.0.4","log_e'
            'vidence":{"status":"LOADED"}}]'
        )))))['status'], cq.face_fix_check(ok)['log_status'], cq.face_fix_check(scan(_jl('[{"dll":"FaceGenFixes.dll","effective":false}]')))['reason'], cq.face_fix_check(scan([{'dll': 'x.dll'}]))['reason'], cq.face_fix_check(Path(tempfile.mkdtemp()))['reason'], cq.world_gate(good())))
        r1 = good()
        r1['combat_qa'] = {'status': 'UNVERIFIED', 'reason': 'COMBAT_ROW_KILL_DUMMY_NOT_DEAD'}
        ae('COMBAT_QA_COMBAT_ROW_KILL_DUMMY_NOT_DEAD', cq.world_gate(r1))
        r1['perf'] = {'status': 'FAIL', 'reason': 'PERF_P1_LOW_FPS_BELOW_30'}
        ae('COMBAT_QA_COMBAT_ROW_KILL_DUMMY_NOT_DEAD;PERF_P1_LOW_FPS_BELOW_30', cq.world_gate(r1))
        for mut, exp in ((lambda r: r['perf'].update(status='FAIL', reason='PERF_MEDIAN_FPS_BELOW_30'), 'PERF_MEDIAN_FPS_BELOW_30'),
            (lambda r: r.pop('perf'), 'PERF_MISSING'), (lambda r: r['face_discoloration_fix'].update(status='FAIL', reason='FACE_FIX_DLL_MISSING'),
            'FACE_FIX_FACE_FIX_DLL_MISSING'), (lambda r: (r['combat_vision'].__setitem__('face-alvor', {'status': 'FAIL'}),
            r['combat_vision'].pop('face-sigrid')), None), (lambda r: r['combat_vision'].__setitem__('tpose-mounted', {'status': 'FAIL'}),
            'COMBAT_T_POSE_DETECTED_MOUNTED'), (lambda r: r['combat_vision'].__setitem__('tpose-mounted', {'status': 'UNVERIFIED'}), None)):
            r = good()
            mut(r)
            ae(exp, cq.world_gate(r))
        seen = []
        at((cq.judge_face('a.png', lambda p, q, c, e, profile_dir=None: (seen.append((p, q, e)), {'status': 'PASS'})[1])['status'], cq.judge_face(None,
            lambda *a, **k: {'status': 'PASS'})['status'], cq.judge_tpose('a.png', lambda *a, **k: 1 / 0)['status']) == ('PASS', 'UNVERIFIED',
            'UNVERIFIED') and 'match the neck' in seen[0][1] and (seen[0][2] == 'match'))
        new = {'combat_spawn', 'combat_engage', 'combat_heal', 'combat_hp1', 'combat_remove', 'combat_horse', 'combat_mount', 'combat_dodge',
            'combat_weapon_1h', 'combat_weapon_2h', 'combat_weapon_unarmed', 'face_dummy', 'face_alvor', 'face_sigrid', 'face_end', 'perf_start', 'perf_stop', 'perf_sample', 'perf_reset', 'vista_lock', 'vista_release'}
        at(new <= wq.NativeQAControl.COMMANDS and all((f'command != "{c}"' in src for c in new))
            and all((o in wq.NativeQAControl.COMMANDS for o in ('state', 'spot', 'camera_frame', 'yaw_step', 'prepare',
            'restore'))) and all((n in src for n in ('kBanditBase = 0x1BCD8', 'kAlvorRef = 0x13482', 'kSigridRef = 0x13483', 'TDM_TargetLock',
            'NotifyAnimationGraph(kTkDodgeEvent)', 'BSTimer::GetSingleton', '"dummy_ref":{}'))) and ('middle' in cq.COMBAT_KEYS['tdm_lock_on']['button']) and (wq.InputSender(1, foreground_pid=lambda: 1, send_scan=lambda *a: None, send_mouse=lambda *a: None, send_button=lambda n, u: None, sleep=lambda _s: None) is not None))

class M2PerfPauseMidswingTposeTests(unittest.TestCase):

    def combat(self, **fail):
        clock, paused, log, shots = (Clock(), [False], [], [])
        world = World(clock, **fail)
        orig = world.request
        world.request = lambda cmd, **kw: (log.append((cmd, paused[0])), orig(cmd, **kw))[1]

        @contextlib.contextmanager
        def pause():
            paused[0] = True
            try:
                yield
            finally:
                paused[0] = False

        def cap(l):
            return (shots.append((l, paused[0], wq.qa_at_spot(world.s))), {'path': l + '.png'})[1]
        res = cq.run_combat(world, world, capture=cap, health_check=lambda: None, window_state=lambda: {'hung': False}, clock=clock.monotonic,
            sleep=clock.sleep, perf_pause=pause)
        self._last_world = world
        return (res, log, shots)

    def test_perf_pause_scope_recenter_and_unique_midswing(self):
        res, log, shots = self.combat()
        mouses = list(self._last_world.mouses)
        cmds = [c for c, _ in log]
        ae('PASS', res['status'], [(x['name'], x['reason']) for x in res['groups']])
        cleanup = len(cmds) - 1 - cmds[::-1].index('combat_killmove_restore')
        self.assertTrue(all((p for c, p in log[:cleanup] if c.startswith('face_'))) and sum((c.startswith('face_') for c, _ in log[:cleanup])) >= 6
            and all((p for l, p, _ in shots if l.startswith('combat-face-'))))
        af(any((p for c, p in log if c in ('combat_engage', 'combat_hp1', 'combat_dodge', 'combat_mount'))) or any((p for l, p,
            _ in shots if not l.startswith(('combat-face-', 'combat-midswing', 'combat-shout')))))
        self.assertTrue(all((p for c, p in log if c == 'yaw_step')) and all((p for l, p, _ in shots if l.startswith(('combat-midswing',
            'combat-shout')))))
        equips = {c for c, p in log if c.startswith('combat_weapon_') or c == 'shout'}
        self.assertTrue(cq.COMBAT_BUDGET_S == 420 and equips == {'combat_weapon_1h', 'combat_weapon_2h', 'combat_weapon_unarmed', 'shout'}
            and all((p for c, p in log if c in equips)))
        setup = [p for c, p in log[:cleanup] if c in ('spot', 'combat_horse', 'combat_remove')] + [p for c,
            p in log[:cmds.index('combat_engage')] if c == 'combat_spawn']
        self.assertTrue(all(setup) and len(setup) >= 7 and ({'combat-midswing', 'combat-shout'} <= {l for l, p, _ in shots if p})
            and ('combat-mounted' in {l for l, p, _ in shots if not p}))
        cleanup_cmds = ('combat_killmove_restore', 'face_end', 'camera_unframe', 'combat_remove', 'combat_weapon_1h', 'spot')
        self.assertTrue([(c, True) for c in cleanup_cmds] == log[cleanup:] and all((p for c, p in log if c in ('spot', 'combat_horse', 'combat_remove',
            'face_end'))))
        self.assertTrue((recenter := cmds.index('spot', cmds.index('face_dummy'))) < cmds.index('camera_frame', recenter) < cmds.index('yaw_step')
            and cmds.count('spot') == 6)
        ae(([('combat-midswing', True), ('combat-midswing-2', True)], ['combat-midswing.png', 'combat-midswing-2.png']), ([(l, at) for l, _,
            at in shots if l.startswith('combat-midswing')], [f['path'] for f in res['frames'] if f['label'] == 'midswing']))
        res_p, log_p, _ = self.combat(power=True)
        cmds_p = [c for c, _ in log_p]
        ae(([f"combat-midswing{('' if i == 1 else f'-{i}')}.png" for i in range(1, 7)], False),
            ([f['path'] for f in res_p['frames'] if f['label'] == 'midswing'], any((c == 'yaw_step' for c, _ in log_p[:cmds_p.index('combat_dodge')]))))
        ae(_jl('{"midswing":["a","b"],"shout":"s","mounted":"m"}'), cq.tpose_frames(_jl((
            '[{"label":"midswing","path":"a"},{"label":"face-x","path":"f"},{"label":"shout","path":"s"'
            '},{"label":"midswing","path":"b"},{"label":"mounted","path":"m"},{"label":"killmove","path'
            '":"k"}]'
        ))))
        ae({}, cq.tpose_frames(None))
        mounted_paths = ['combat-mounted.png', 'combat-mounted-2.png', 'combat-mounted-3.png']
        ae((mounted_paths, mounted_paths), ([f['path'] for f in res['frames'] if f['label'] == 'mounted'], cq.tpose_frames(res['frames'])['mounted']))
        self.assertTrue({'combat-mounted', 'combat-mounted-2', 'combat-mounted-3'} <= {l for l, p, _ in shots if not p} and mouses == [(900, 0), (900,
            0)])
        res_m, _, _ = self.combat(mount=True)
        ae(([], []), ([f for f in res_m['frames'] if f['label'] == 'mounted'], self._last_world.mouses))
        v3 = _jl((
            '{"normal":{"status":"PASS","answer":{"choice":"normal"}},"unclear":{"status":"FAIL","reaso'
            'n":"VISION_WRONG_CHOICE","answer":{"choice":"unclear"}},"t_pose":{"status":"FAIL","reason"'
            ':"VISION_WRONG_CHOICE","answer":{"choice":"t_pose"}}}'
        ))
        ae(('PASS', 'FAIL', 'UNVERIFIED'), (cq.judge_tpose(['unclear', 'normal', 'unclear'], lambda p, *a, **k: v3[p])['status'],
            cq.judge_tpose(['unclear', 't_pose', 'normal'], lambda p, *a, **k: v3[p])['status'], cq.judge_tpose(['unclear', 'unclear', 'unclear'],
            lambda p, *a, **k: v3[p])['status']))

    def test_perf_pause_heal_respawn_horse_retry_and_cleanup_error_safety(self):
        cleanup_cmds = ('combat_killmove_restore', 'face_end', 'camera_unframe', 'combat_remove', 'combat_weapon_1h', 'spot')
        for flag in ('stuck', 'lingering_kill'):
            res, log, _ = self.combat(**{flag: True})
            cleanup = len((cmds := [c for c, _ in log])) - 1 - cmds[::-1].index('combat_killmove_restore')
            engage_idx = cmds.index('combat_engage')
            ae('PASS', res['status'], flag)
            at(all((p for c, p in log if c in ('combat_remove', 'spot', 'combat_horse', 'face_end'))) and all((p for i, (c,
                p) in enumerate(log) if c == 'combat_spawn' and (i < engage_idx
                or log[i - 1][0] == 'combat_remove'))) and any((cmds[i] == 'combat_remove' and cmds[i + 1] == 'combat_spawn' and log[i][1]
                and log[i + 1][1] for i in range(cleanup - 1))) and (any((c == 'combat_heal' and (not p) for c, p in log)) and (not any((p for c,
                p in log if c in ('combat_heal', 'combat_engage', 'combat_hp1', 'combat_dodge', 'combat_mount'))))))
            ae([(c, True) for c in cleanup_cmds], log[cleanup:])
        res_h, log_h, _ = self.combat(mount_first_refused=True)
        at((res_h['status'] == 'PASS' and sum((c == 'combat_horse' for c, _ in log_h)) >= 2 and all((p for c, p in log_h if c in ('combat_horse',
            'combat_remove')))) and (any((c == 'combat_mount' for c, _ in log_h)) and (not any((p for c, p in log_h if c == 'combat_mount')))))
        for when in ('enter', 'exit'):
            clock, paused, log = (Clock(), [False], [])
            box = _jl('{"last_row":false,"after_last":false,"tail_idx":null,"tripped":false}')
            orig = (world := World(clock)).request

            def req(cmd, _orig=orig, _box=box, _log=log, _paused=paused, **kw):
                _log.append((cmd, _paused[0]))
                if cmd == 'combat_remove' and any((c == 'combat_mount' for c, _ in _log)):
                    _box['last_row'] = True
                return _orig(cmd, **kw)
            world.request = req

            class CleanupErrPause:

                def __enter__(self, _box=box, _paused=paused, _when=when):
                    if _box['after_last'] and _when == 'enter' and (not _box['tripped']):
                        _box['tripped'] = True
                        raise RuntimeError('pause_enter_err')
                    _paused[0] = True

                def __exit__(self, *exc, _box=box, _paused=paused, _log=log, _when=when):
                    _paused[0] = False
                    if _box['after_last'] and _when == 'exit' and (not _box['tripped']):
                        _box['tripped'] = True
                        raise RuntimeError('pause_exit_err')
                    if _box['last_row'] and (not _box['after_last']):
                        _box['after_last'], _box['tail_idx'] = (True, len(_log))
            res_e = cq.run_combat(world, world, capture=lambda l: {'path': l + '.png'}, health_check=lambda: None,
                window_state=lambda: {'hung': False}, clock=clock.monotonic, sleep=clock.sleep, perf_pause=CleanupErrPause)
            at(box['tripped'] and res_e['status'] == 'PASS' and (list(res_e['cleanup']) == list(cleanup_cmds))
                and all((v is True for v in res_e['cleanup'].values())))
            ae([(c, when == 'exit') for c in cleanup_cmds], log[box['tail_idx']:])

    def test_judge_tpose_list_is_fail_closed(self):
        v = _jl((
            '{"normal":{"status":"PASS","answer":{"choice":"normal"}},"unclear":{"status":"FAIL","reaso'
            'n":"VISION_WRONG_CHOICE","answer":{"choice":"unclear"}},"t_pose":{"status":"FAIL","reason"'
            ':"VISION_WRONG_CHOICE","answer":{"choice":"t_pose"}},"low":{"status":"UNVERIFIED","reason"'
            ':"VISION_LOW_CONFIDENCE","answer":{"choice":"normal"}},"low_tpose":{"status":"UNVERIFIED",'
            '"reason":"VISION_LOW_CONFIDENCE","answer":{"choice":"t_pose"}}}'
        ))
        for paths, exp, judged in _jl((
            '[[["normal"],"PASS",["normal"]],[["unclear","normal"],"PASS",["unclear","normal"]],[["t_po'
            'se","normal"],"FAIL",["t_pose"]],[["unclear","unclear"],"UNVERIFIED",["unclear","unclear"]'
            '],[["low","normal"],"PASS",["low","normal"]],[["low_tpose","t_pose"],"FAIL",["low_tpose","'
            't_pose"]],[["low","unclear"],"UNVERIFIED",["low","unclear"]],[["unclear","low"],"UNVERIFIE'
            'D",["unclear","low"]],["normal","PASS",["normal"]],[[],"UNVERIFIED",[]]]'
        )):
            seen = []
            ae((exp, judged), (cq.judge_tpose(paths, lambda p, *a, **k: (seen.append(p), v[p])[1])['status'], seen), paths)
        ae('t_pose', cq.judge_tpose(['unclear', 't_pose', 'normal'], lambda p, *a, **k: v[p])['answer']['choice'])

    def test_mounted_player_never_gets_a_face_teleport(self):

        class Rider(World):

            def request(self, command, **kw):
                self.s['mounted'] = self.s['mounted'] or 'dummy_removed_seen' in self.__dict__
                if command == 'combat_remove':
                    self.dummy_removed_seen = True
                return super().request(command, **kw)
        world = Rider((clock := Clock()))
        res = cq.run_combat(world, world, capture=lambda l: {'path': l + '.png'}, health_check=lambda: None, window_state=lambda: {'hung': False},
            clock=clock.monotonic, sleep=clock.sleep)
        for who in ('alvor', 'sigrid'):
            ae(('UNVERIFIED', 'FACE_SKIPPED_MOUNTED', True), (rows(res)['face_' + who]['status'], rows(res)['face_' + who]['reason'],
                rows(res)['face_' + who]['elapsed_s'] < 1.0))
        at(not {'face_alvor', 'face_sigrid'} & set(world.calls) and res['groups'][-1]['name'] == 'mount_dismount')

    def test_native_dummy_and_face_contracts(self):
        cpp = rtxt(ROOT / 'tools/qa_coc/ModOpsQACoc.cpp')

        def cut(a, b):
            return cpp[cpp.index(a):cpp.index(b, cpp.index(a))]
        engage, face, end, quiet, spot = (cut('bool EngageDummy(', 'bool HealDummy('), cut('bool FrameFace(', 'void EndFaceCamera('),
            cut('void EndFaceCamera(', 'std::mutex perfMutex;'), cut('command == "combat_quiet"', 'QA_COMBAT_ALREADY_QUIET'), cut('command == "spot"',
            'command == "camera_frame"'))
        for needle in _jl((
            '["dummy->RemoveFromFaction(bandits);","dummy->AddToFaction(enemy, 0);","kBanditFaction = 0'
            'x1BCC0, kPlayerEnemyFaction = 0x1DD0F","aggressive ? 1.0f : 0.0f","kAssistance, 0.0f","kSp'
            'eedMult, 0.0f","dummy->VisitFactions("]'
        )):
            ain(needle, cpp)
        at('dummyAiHeld = false' not in engage and (face.count('subject->MoveTo(player);') == 1
            and face.index('faceMovedFor != subject->GetFormID()') < face.index('subject->MoveTo(player);') and (face.index('now <= kFaceKeepDistance') < face.index('SetPosition(')) and ('faceMovedFor = faceFramedFor = 0;' in end)) and ('CombatAllowed(ui) && !player->IsOnMount() &&\n                 FrameFace(' in cpp) and (quiet.index('if (!hostile) return;') < quiet.index('QA_COMBAT_CANDIDATE') and quiet.index('actor != ActorFromHandle(dummyHandle)') < quiet.index('kAggression, 0.0f') < quiet.index('actor->StopCombat();')) and (spot.index('QA_SPOT_KEPT') < spot.index('player->SetPosition(')))

    def test_face_detail_check_is_separate_and_report_only(self):
        seen = []
        out = cq.judge_face_detail(['a.png', 'b.png'], lambda p, q, c, e, profile_dir=None: (seen.append((p, sorted(c), e)),
            _jl('{"status":"FAIL","answer":{"choice":"hair"}}'))[1])
        ae((([('a.png', _jl('["eyes","hair","mouth","ok","unclear"]'), 'ok')], 'FAIL', True, ['match', 'dark', 'unclear']), []), ((seen, out['status'],
            out['report_only'], list(cq.FACE_CHOICES)), wq.visual_blocking_defects({'combat_vision': {'facedetail-alvor': out,
            'facedetail-sigrid': out}})))
        at((run_src := inspect.getsource(wq._run)).rindex('owned_game.close()') < run_src.rindex('_try_or(settle_vision')
            and '\n        settle_vision()\n' not in run_src)

    def test_run_wiring_pause_reentrant_and_ce2_order(self):
        stop_idx = (run_src := inspect.getsource(wq._run)).rindex('perf_request("perf_stop")')
        at(run_src.index('def pause_perf(') < stop_idx < run_src.index('run_vista_perf(', stop_idx) < run_src.index('vision_jobs["submit"]()',
            stop_idx) and all((n in run_src for n in ('capture=combat_cap', 'perf_pause=pause_perf', 'with pause_perf(): return ui_cap(label)',
            'combat_qa.tpose_frames(combat_res.get("frames"))', 'DesktopLeaseError, ForegroundLost'))))
        node = next((n for n in ast.walk(ast.parse(textwrap.dedent(run_src))) if isinstance(n, ast.FunctionDef) and n.name == 'pause_perf'))
        body = textwrap.indent(textwrap.dedent('\n'.join(textwrap.dedent(run_src).splitlines()[node.decorator_list[0].lineno - 1:node.end_lineno])),
            '    ')
        scope = {'contextlib': contextlib, 'PERF_RESUME_SETTLE_S': 0.12, 'time': mock.Mock(sleep=(drains := []).append)}
        exec('def make(perf_request, perf_running):\n' + body + '\n    return pause_perf, lambda: perf_running\n', scope)
        for running, exp in _jl('[[true,["perf_stop","perf_start"]],[false,[]]]'):
            pause, now = scope['make']((sent := []).append, running)
            with pause(), pause():
                af(now())
            ae((exp, running), (sent, now()))
        ae([], drains)
        at('kPerfResumeSettleMs = 400;' in (cpp := rtxt(ROOT / 'tools/qa_coc/ModOpsQACoc.cpp')) and 'SteadyMs() >= perfDiscardUntilMs.load()' in cpp
            and (cpp.index('perfDiscardUntilMs.store(') < cpp.index('perfActive.store(true);')))
        pause_stop_err, now_stop = scope['make'](lambda cmd: (_ for _ in ()).throw(RuntimeError('stop_err')), True)
        with self.assertRaisesRegex(RuntimeError, 'stop_err'), pause_stop_err():
            pass
        at(now_stop())
        pause_both, now_both = scope['make'](lambda cmd: (_ for _ in ()).throw(RuntimeError('start_err')) if cmd == 'perf_start' else None, True)
        with self.assertRaisesRegex(RuntimeError, 'body_fatal'), pause_both():
            raise RuntimeError('body_fatal')
        at(now_both())
        pause_start_err, now_start = scope['make'](lambda cmd: (_ for _ in ()).throw(RuntimeError('start_err')) if cmd == 'perf_start' else None, True)
        with self.assertRaisesRegex(RuntimeError, 'start_err'), pause_start_err():
            pass
        at(now_start())

    def test_hold_dummy_spawn_paused_and_unarmed_retry(self):
        for flag in ({}, {'drift': True}):
            res, log, _ = self.combat(**flag)
            engage_idx = [c for c, _ in log].index('combat_engage')
            ae('PASS', res['status'])
            at((any((c == 'combat_spawn' for c, _ in log[engage_idx:])) and all((p for c, p in log if c == 'combat_spawn'))) and (not any((p for c,
                p in log if c == 'combat_engage'))))
        res_once, _, _ = run(drop_unarmed_once=True)
        at(('PASS', 'PASS', [0, 2], True) == (res_once['status'], (u_once := rows(res_once)['unarmed'])['status'], u_once['attack_states'],
            u_once['attack_event_seen']) and u_once['attack_events'][1] > u_once['attack_events'][0])
        res_all, _, _ = run(drop_unarmed_all=True)
        ae(('UNVERIFIED', 'FAIL', 'UNARMED_NO_ATTACK_STATE', [0, 0, 0], False), (res_all['status'], (u_all := rows(res_all)['unarmed'])['status'],
            u_all['reason'], u_all['attack_states'], u_all['attack_event_seen']))

    def test_shout_waits_dodge_recenters_forced_and_captures_two_angles(self):
        clock, paused, trace = (Clock(), [False], [])
        orig = (world := World(clock, dodge_drift=True)).request

        def req(cmd, **kw):
            reply = orig(cmd, **kw)
            trace.append((cmd, paused[0], reply.get('pos_x'), reply.get('tk_dodging')))
            return reply
        world.request = req

        @contextlib.contextmanager
        def pause():
            paused[0] = True
            try:
                yield
            finally:
                paused[0] = False

        def cap(l):
            return (trace.append((l, paused[0], world.s['pos_x'], world.s['tk_dodging'])), {'path': l + '.png'})[1]
        ae('PASS', (res := cq.run_combat(world, world, capture=cap, health_check=lambda: None, window_state=lambda: {'hung': False},
            clock=clock.monotonic, sleep=clock.sleep, perf_pause=pause))['status'])
        tail = trace[next((i for i, e in enumerate(trace) if e[0] == 'combat_dodge')):]
        clear_idx = next((i for i, e in enumerate(tail) if e[0] == 'state' and e[3] is False))
        spot_idx = next((i for i, e in enumerate(tail) if e[0] == 'spot'))
        cam_idx = next((i for i, e in enumerate(tail) if e[0] == 'camera_frame'))
        s1_idx = next((i for i, e in enumerate(tail) if e[0] == 'combat-shout'))
        yaw_idx = next((i for i, e in enumerate(tail) if e[0] == 'yaw_step'))
        s2_idx = next((i for i, e in enumerate(tail) if e[0] == 'combat-shout-2'))
        at(tail[0][2] < wq.QA_SPOT['x'] and (tail[0][3] is True and clear_idx < spot_idx < cam_idx < s1_idx < yaw_idx < s2_idx)
            and (tail[spot_idx][1] is True and tail[cam_idx][1] is False and all((tail[i][1] is True for i in (s1_idx, yaw_idx,
            s2_idx)))) and (tail[s1_idx][1:] == (True, wq.QA_SPOT['x'], False) and tail[s2_idx][1:] == (True, wq.QA_SPOT['x'], False)))
        ae(['combat-shout.png', 'combat-shout-2.png'], cq.tpose_frames(res['frames'])['shout'])
        clock2, log2 = (Clock(), [])
        orig2 = (w2 := World(clock2)).request
        w2.request = lambda cmd, **kw: (log2.append(cmd), orig2(cmd, **kw))[1]
        at('shout' not in cq.tpose_frames(cq.run_combat(w2, w2, capture=lambda l: {} if l == 'combat-shout' else {'path': l + '.png'},
            health_check=lambda: None, window_state=lambda: {'hung': False}, clock=clock2.monotonic, sleep=clock2.sleep)['frames']) and 'yaw_step' not in log2[log2.index('combat_dodge'):])

    def test_light_attack_recenters_equips_before_engage_and_steps_on_retry(self):
        res, world, _ = run(face_dummy_small_drift=True, sheathed=True)
        at(('PASS', wq.QA_SPOT['x'] + 90.0) == (rows(res)['light_attack']['status'], world.face_dummy_end_x)
            and abs(world.face_dummy_end_x - wq.QA_SPOT['x']) < wq.QA_SPOT_XY_TOLERANCE)
        spot_i = world.events.index(('cmd', 'spot'), (after_face := world.events.index(('cmd', 'face_end'))))
        at(after_face < spot_i < world.events.index(('cmd', 'combat_weapon_1h'), after_face) < world.events.index(('key', 'R', 80),
            after_face) < world.events.index(('cmd', 'combat_engage'), after_face) and (not any((k == 'W' for k, _ in world.keys))))
        res_once, w_once, _ = run(light_once=True)
        r_once = rows(res_once)['light_attack']
        ae((('PASS', 'PASS', 2), [('W', 100)]), ((res_once['status'], r_once['status'], len(r_once['attack_states'])),
            [k for k in w_once.keys if k[0] == 'W']))
        w1 = w_once.events.index(('key', 'W', 100), (sw1 := w_once.events.index(('button', 'left', 300))))
        post_spot = w_once.events.index(('cmd', 'spot'), (sw2 := w_once.events.index(('button', 'left', 300), w1)))
        pa = w_once.events.index(('button', 'left', 1400), (post_cam := w_once.events.index(('cmd', 'camera_frame'), post_spot)))
        at(sw1 < w1 < sw2 < post_spot < post_cam < pa)
        res_fail, w_fail, _ = run(light=True)
        ae(('UNVERIFIED', 'FAIL', 'LIGHT_ATTACK_NO_HEALTH_DROP', 12), (res_fail['status'], (r_fail := rows(res_fail)['light_attack'])['status'],
            r_fail['reason'], len(r_fail['attack_states'])))
        ae(([('W', 100), ('W', 140), ('W', 180)] * 3, 'PASS'), ([k for k in w_fail.keys if k[0] == 'W'], rows(res_fail)['power_attack']['status']))
        last_sw = w_fail.events.index(('button', 'left', 300), (w3 := w_fail.events.index(('key', 'W', 180))))
        fail_cam = w_fail.events.index(('cmd', 'camera_frame'), (fail_spot := w_fail.events.index(('cmd', 'spot'), last_sw)))
        at(w3 < last_sw < fail_spot < fail_cam < w_fail.events.index(('button', 'left', 1400), fail_cam))

    def test_light_and_power_attack_pass_after_recentred_retry(self):
        for flag, name, swing, misses in (('light_retry', 'light_attack', ('button', 'left', 300), 4), ('power_retry', 'power_attack', ('button',
            'left', 1400), 3)):
            res, w, _ = run(**{flag: True})
            ae(('PASS', 'PASS'), (res['status'], rows(res)[name]['status']), flag)
            start = w.events.index(('cmd', 'combat_weapon_1h'))
            between = w.events[(hits := [i for i, e in enumerate(w.events) if e == swing and i > start])[misses - 1]:hits[misses]]
            at(all((c in between for c in (('cmd', 'spot'), ('cmd', 'combat_engage'), ('cmd', 'combat_spawn')))), flag)
        ae([f"combat-midswing{('' if i == 1 else f'-{i}')}.png" for i in range(1, 6)], [f['path'] for f in res['frames'] if f['label'] == 'midswing'])
        ain(('cmd', 'yaw_step'), w.events[hits[misses]:])

class C16DrawRetryAndDwmThrottleTests(unittest.TestCase):

    def light_taps(self, world):
        start = world.events.index(('cmd', 'combat_weapon_1h'), world.events.index(('cmd', 'face_end')))
        tail = world.events[start:]
        end = next((i for i, e in enumerate(tail) if e in (('cmd', 'combat_engage'), ('button', 'left', 1400))), len(tail))
        return tail[:end].count(('key', 'R', 80))

    def test_ensure_drawn_retries_dropped_r_and_fails_closed(self):
        for flags, taps in _jl('[[{},0],[{"sheathed":true},1],[{"sheathed":true,"drop_draw_twice":true},3]]'):
            res, world, _ = run(**flags)
            ae(('PASS', 'PASS', taps), (res['status'], rows(res)['light_attack']['status'], self.light_taps(world)), flags)
        res, world, _ = run(sheathed=True, drop_draw_all=True)
        at(('UNVERIFIED', 'UNVERIFIED', 3) == (res['status'], (row := rows(res)['light_attack'])['status'], self.light_taps(world))
            and 'WEAPON_NOT_DRAWN' in row['reason'])
        res, world, _ = run(late_auto_draw=True)
        ae(('PASS', 0), (rows(res)['light_attack']['status'], self.light_taps(world)))
        for flags in ({'combat': True}, {'combat_sticky': True}, {'aggro': True}):
            res, world, _ = run(sheathed=True, drop_draw_all=True, **flags)
            ae(('PASS', 3, True), (rows(res)['light_attack']['status'], self.light_taps(world), 'draw' in world.calls), flags)
        at(world.calls.index('combat_quiet', world.calls.index('combat_weapon_1h')) < world.calls.index('draw'))
        for flags in ({'combat': True, 'draw_refused': True}, {'combat': True, 'combat_stuck': True}):
            res, world, _ = run(sheathed=True, drop_draw_all=True, **flags)
            ain('WEAPON_NOT_DRAWN', rows(res)['light_attack']['reason'], flags)
            ae('combat_stuck' not in flags, 'draw' in world.calls, flags)

    def test_shield_flushes_through_2h_and_roadside_horse_walks_clear(self):
        res, log, _ = M2PerfPauseMidswingTposeTests.combat(self, shield=True)
        cmds = [c for c, _ in log]
        w = self._last_world
        ae(('PASS', 'PASS'), (res['status'], rows(res)['light_attack']['status']))
        two = cmds.index('combat_weapon_2h')
        one = cmds.index('combat_weapon_1h')
        at((two < one < cmds.index('combat_engage') and log[two][1] and log[one][1])
            and ['combat_weapon_2h'] == [c for c in cmds[:one] if c.startswith('combat_weapon_')] and ('WEAPON_EQUIP_UNVERIFIED' in rows(run(shield=True, **{'2h': True})[0])['light_attack']['reason']))
        res, w, _ = run(roadside=True)
        ev = w.events
        ae(('PASS', 'MOUNTED_TRUE_THEN_FALSE_HORSE_REMOVED', False), ((row := rows(res)['mount_dismount'])['status'], row['reason'],
            w.s['horse_present']))
        horse = ev.index(('cmd', 'combat_horse'))
        at(ev.index(('cmd', 'combat_quiet'), ev.index(('cmd', 'combat_remove'))) < ev.index(('key', 'R', 80), ev.index(('cmd',
            'combat_remove'))) < horse and ev.index(('cmd', 'combat_mount')) < ev.index(('sit',)) < ev.index(('mouse', 900, 0)))
        ae(([('E', 120), ('W', 750), ('E', 360)], [(900, 0), (900, 0)]), ([k for k in w.keys[w.keys.index(('E', 120)):] if k[0] in 'EWS'], w.mouses))
        res, w, _ = run(slow_dismount=True)
        ae(('PASS', [('E', 120)]), (rows(res)['mount_dismount']['status'], [k for k in w.keys[w.keys.index(('E', 120)):] if k[0] in 'EWS']))

    def test_unarmed_wedged_draw_recovers_via_1h_cycle_and_fails_closed(self):
        for permanent in (False, True):
            world = World((clock := Clock()))
            orig_req = world.request
            orig_key = world.key
            wedged = [False]

            def req(cmd, **kw):
                if cmd == 'combat_weapon_unarmed':
                    wedged[0] = permanent or world.calls.count('combat_weapon_unarmed') == 0
                    world.s['weapon_drawn'] = False if wedged[0] else True
                elif cmd == 'combat_weapon_1h':
                    wedged[0] = False
                out = orig_req(cmd, **kw)
                if wedged[0]:
                    out['weapon_drawn'] = world.s['weapon_drawn'] = False
                return out

            def key(*a, **kw):
                orig_key(*a, **kw)
                if wedged[0]:
                    world.s['weapon_drawn'] = False
            world.request, world.key = (req, key)
            res = cq.run_combat(world, world, lambda name: {'path': f'{name}.png'}, health_check=lambda: None, window_state=lambda: {'hung': False},
                clock=clock.monotonic, sleep=clock.sleep)
            u = rows(res)['unarmed']
            if not permanent:
                ae(('PASS', 'PASS', True, True, 2), (res['status'], u['status'], u['right_empty'], u['weapon_drawn'],
                    world.calls.count('combat_weapon_unarmed')))
            else:
                ae(('UNVERIFIED', 'UNVERIFIED', 'RuntimeError:WEAPON_NOT_DRAWN'), (res['status'], u['status'], u['reason']))
        res, w, _ = run(roadside=True, dismount=True)
        ae((('FAIL', 'DISMOUNT_NOT_OBSERVED'), [('E', 120), ('W', 750), ('E', 360), ('S', 750), ('E', 360), ('W', 850), ('E', 360), ('Space', 150),
            ('W', 750), ('E', 360), ('E', 360)]), ((rows(res)['mount_dismount']['status'], rows(res)['mount_dismount']['reason']),
            [k for k in w.keys if k[0] in ('E', 'W', 'S', 'Space')][-11:]))

    def test_dwm_flush_hz_discards_warmup_and_fails_to_none(self):

        def probe(steps, hresults=(), **kw):
            clock, left, codes = (Clock(), list(steps), list(hresults))

            def flush():
                clock.sleep(left.pop(0))
                return codes.pop(0) if codes else 0
            return wq.dwm_flush_hz(dwm=mock.Mock(DwmFlush=flush), clock=clock.monotonic, **kw)
        at(((240.0, 32.22) == (probe([0.001] + [1 / 240] * 5), probe([0.03] + [1 / 32.22] * 5)) and probe([0.001] * 6, [-2144980991]) is None)
            and (probe([0.001] * 6, _jl('[0,0,-2144980991]')) is None and probe([0.0] * 6) is None
            and (wq.dwm_flush_hz(dwm=mock.Mock(DwmFlush=mock.Mock(side_effect=OSError))) is None) and (wq.dwm_flush_hz(dwm=object()) is None)))
        flush = mock.Mock(return_value=0)
        for bad in (0, True, 1.5, '5'):
            ae((None, 0), (wq.dwm_flush_hz(samples=bad, dwm=mock.Mock(DwmFlush=flush)), flush.call_count))

    def prepare(self, *hz, refresh=240, combat=(32.22,), med=32.22, p1=31.5, max_ms=34.0, stop=False, budget_s=10 ** 6, mouse_error=None):
        self.cmds, self.waits, self.evidence, readings = ([], [], {}, list(hz))
        self.sender, self.budget = (mock.Mock(), wq.NativeSessionBudget(budget_s, clock=lambda: 0.0))
        self.sender.mouse.side_effect = mouse_error
        self.dwm = mock.Mock(side_effect=lambda: readings.pop(0) if len(readings) > 1 else readings[0])

        def request(cmd):
            self.cmds.append(cmd)
            return dict(ok=True, perf_frames=9000, perf_seconds=280.0, perf_median_fps=med, perf_p1_low_fps=p1, perf_avg_fps=med,
                perf_max_frame_ms=max_ms)
        out = wq.prepare_walk_perf(refresh, list(combat), perf_request=request, sender=self.sender, wait=lambda s: (self.waits.append(s), stop)[1],
            budget=self.budget, evidence=self.evidence, dwm_fn=self.dwm)
        ae([], self.budget.skipped)
        return out

    def test_prepare_walk_perf_wakes_dwm_and_resets_capped_frames(self):
        at(False is self.prepare(32.22, 32.22, 240.0))
        self.sender.mouse.assert_called_once_with(0, 0, steps=1)
        ae((([2.0, 2.0], ['perf_sample', 'perf_reset']), _jl('{"refresh_hz":240,"combat_hz":[32.22],"before_hz":32.22,"after_hz":240.0,"waited_s":4.0}'), _jl((
            '{"combat_median_fps":32.22,"combat_p1_low_fps":31.5,"combat_max_frame_ms":34.0,"dwm_hz":24'
            '0.0}'
        ))), ((self.waits, self.cmds), self.evidence['dwm_vblank_recovery'], self.evidence['perf_reset_after_dwm_throttle']))
        at(False is self.prepare(240.0))
        ae(([], 0, ['perf_sample', 'perf_reset']), (self.waits, self.sender.mouse.call_count, self.cmds))
        at(False is self.prepare(32.22, 240.0, mouse_error=wq.ForegroundLost('lost')) and 'perf_reset' in self.cmds)

    def test_prepare_walk_perf_never_masks_real_slowdowns(self):
        for refresh in (True, 60, None, float('nan'), '240'):
            at(False is self.prepare(32.22, refresh=refresh))
            ae((0, [], {}), (self.dwm.call_count, self.cmds, self.evidence), refresh)
        at(False is self.prepare(240.0, combat=(240.0,), med=38.0, p1=35.0, max_ms=42.0))
        ae(([], {}), (self.cmds, self.evidence))
        for flags in ({'max_ms': 120.0}, {'p1': 18.0}, {'med': 95.0, 'p1': 90.0}, {'med': 0.0, 'p1': 0.0}, {'p1': float('nan')}):
            at(False is self.prepare(240.0, **flags))
            ae((['perf_sample'], {}), (self.cmds, self.evidence), flags)
        at(True is self.prepare(32.22, 240.0, stop=True))
        ae(([2.0], []), (self.waits, self.cmds))
        at(False is self.prepare(32.22, budget_s=60.0))
        ae(([], []), (self.waits, self.cmds))
        at(False is self.prepare(32.22))
        ae((30.0, []), (sum(self.waits), self.cmds))
        at(False is self.prepare(32.22, None))
        ae(([2.0], []), (self.waits, self.cmds))

    def test_dwm_probe_wiring_order(self):
        walk = (src := inspect.getsource(wq._run)).index('mark("walk_start")')
        at(walk < src.index('if prepare_walk_perf(', walk) < src.index('perf_request("perf_start")', walk) < src.index('walk = walk_phase(', walk)
            and ((combat := src[src.index('mark("combat_start")'):src.index('evidence["world_run_s_at_combat_end"]')]).count((probe := 'if dwm_probe: combat_dwm_hz.append(dwm_flush_hz())')) == 2 and combat.index(probe) < combat.index('perf_request("perf_start")') and (combat.rindex('perf_request("perf_stop")') < combat.rindex(probe))))

    def test_go_holds_display_awake_only_when_live(self):
        for flags, held in _jl('[[[],true],[["--dry-run"],false]]'):
            log = []

            @contextlib.contextmanager
            def awake(_log=log):
                _log.append('awake')
                try:
                    yield True
                finally:
                    _log.append('released')
            with pn(st, 'display_awake', awake), po(modops, 'run_go', se=lambda args, _log=log: _log.append('go') or 7):
                ae(7, modops.main(['go', '--profile', 'Smoke', *flags]))
            ae(['awake', 'go', 'released'] if held else ['go'], log)

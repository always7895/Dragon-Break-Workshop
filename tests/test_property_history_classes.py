import collections, contextlib, json, os, subprocess, tempfile, unittest, zipfile
from pathlib import Path
from types import SimpleNamespace as NS
from fixture import FakeMO2, modops, put, pn, rbytes, rtxt, ae, af, at, wjson
from _helpers import U32, group, plugin_bytes, record, sub
import modops_autogen as ag, modops_combat_qa as cq, modops_conflict_patch as cp, modops_gui_run as gr, modops_leveled as lv
import modops_lod as lod, modops_loggates as lg, modops_shared as shared, modops_stability as st
import modops_translate as tr, modops_vfs_engine as vfs, modops_worldqa as wq
import test_action_qa as _aq
from test_property_bug_regressions import rng, word
_jl = json.loads
TC = unittest.TestCase

@contextlib.contextmanager
def _td():
    with tempfile.TemporaryDirectory() as d:
        yield Path(d)

def _rnd(k):
    r = rng(k)
    return r, r.choice, r.randint, r.random

def mix(r, s):
    return ''.join(c.upper() if r.random() < 0.5 else c.lower() for c in s)

class TransientFailureNeverLatches(TC):

    def test_only_a_run_that_spent_its_budget_blocks_the_next_try(self):
        r = rng('LATCH')
        for _ in range(24):
            with _td() as t:
                free = [False]
                why = r.choice(('gpu', 'lease', 'tool'))
                def lease(_l):
                    if why == 'lease' and not free[0]:
                        raise gr.AutogenError('LEASE_DENIED')
                def precache(_c, execute=False, timeout_seconds=None):
                    if not execute:
                        return {'status': 'NEEDS_PRECACHE'}
                    if why == 'tool':
                        raise ValueError('FasterNGIO exited 1')
                    return {'status': 'PASS'}
                hooks = ag.Hooks(now=lambda: 0.0, sleep=lambda _s: None, lease=lease,
                                 fetch_json=lambda _u: {'queue_running': [1] if why == 'gpu' and not free[0] else []})
                def go(b):
                    return ag.grass_after_verify(NS(profile_dir=t), {'grass_precache': True, 'grass_timeout_seconds': b, 'grass_idle_wait_seconds': 0},
                                                 hooks, grass_precache=precache, fingerprint='f')['status']
                ae('FAILED', go((budget := r.randint(60, 9999))))
                free[0] = True
                ae('ALREADY_TRIED' if why == 'tool' else 'DONE', go(budget))
                if why == 'tool':
                    ae(('ALREADY_TRIED', 'FAILED'), (go(budget - r.randint(0, 50)), go(budget + r.randint(1, 50))))

class LogGatesReadOnlyThisSession(TC):
    CS = '[00:00:01.000] [ 12] [I] '
    GOOD = {k: (fn, *v) for (k, v), fn in zip(_jl((
        '{"cs":["CommunityShaders v2.0.6",["[Frame Generation] Frame Generation enabled","[Streamline] DLSS is available"]],'
        '"cht":["CommunityShaders v2.0.6",["[I18n] Switched to locale \'zh_TW\'","Rebuilt font atlas with locale glyph support for \'zh_TW\'"]],'
        '"skse":["SKSE64 runtime: initialize (version = 2.3.1)",["Loading plugin list:","\\t(0 -> 0)\\tSkyrim.esm","\\t(1 -> 1)\\tUpdate.esm"]]}'
    )).items(), (lg.gate_community_shaders, lg.gate_cs_cht, lg.gate_skse_cosave))}
    BAD = _jl((
        '{"cs":"[00:00:02.000] [ 12] [E] Failed to compile shader",'
        '"cht":"[00:00:02.000] [ 12] [W] [I18n] No supplemental CJK font for \'zh_TW\'",'
        '"skse":"plugin C:\\\\x\\\\Bad.dll (00000001 Bad 1) disabled, incompatible with current version of the game"}'
    ))

    def test_an_older_session_never_changes_the_verdict_of_the_last_one(self):
        r, ch, ri, rr = _rnd('SESSION')
        expect = _jl('{"good":"PASS","bad":"FAIL","empty":"UNVERIFIED"}')
        kinds = ('good', 'bad', 'empty')
        for _ in range(150):
            gate, head, body = self.GOOD[(name := ch(sorted(self.GOOD)))]
            pre = '' if name == 'skse' else self.CS
            def session(kind):
                rows = [pre + b for b in body] if kind != 'empty' else []
                if pre and rr() < 0.3:
                    rows.append('[00:00:03.000] [12 ] [D] [I18n] zh_TW shader compile failed, retrying')
                if kind == 'bad' and name == 'skse' and rr() < 0.5:
                    rows.append(f'\t{(s := ch((255, 65535)))} -> {s}\tGone.esp'.replace(f'{s} -> {s}', f'({s} -> {s})'))
                elif kind == 'bad':
                    rows.insert(ri(0, len(rows)) if name != 'skse' else 0, self.BAD[name])
                return '\n'.join([pre + head, *rows]) + '\n'
            alone = gate((now := session((last := ch(kinds)))))
            after = gate((full := ''.join(session(ch(kinds)) for _ in range(ri(1, 3))) + now))
            ae((expect[last], (alone['status'], alone['reason']), 'UNVERIFIED'),
               (alone['status'], (after['status'], after['reason']), gate(f'noise\n{word(r)}\n')['status']))
            if name == 'cs':
                ae('PASS' if last == 'good' else alone['status'], gate(now.replace(body[0], 'x'), expect_fg=False)['status'])
                if last == 'good':
                    ae('UNVERIFIED', gate(now.replace(body[ri(0, 1)], 'x'))['status'])
                with _td() as d:
                    put(d / 'SKSE/CommunityShaders.log', full)
                    ae('Generation enabled' in now, lg.frame_generation_enabled(NS(ini=d), None))
            if name == 'cht' and last == 'good':
                ae(('PASS', 'UNVERIFIED'), tuple(gate(now + pre + f"[I18n] Switched to locale '{x}'\n")['status'] for x in ('zh_TW', 'en')))

    def test_a_log_older_than_the_launch_or_empty_is_never_evidence(self):
        r = rng('OLDLOG')
        with _td() as t:
            p = t / 'x.log'
            for _ in range(40):
                os.utime(put(p, (text := r.choice(('', ' \n', '[I] ok')))), ((ts := 1700000000 + r.randint(-3, 3)),) * 2)
                ae((None, 'STALE_LOG') if ts < 1700000000.0 else (text, None) if text.strip() else (None, 'EMPTY_LOG'),
                   lg.read_run_log(p, 1700000000.0))

class ToolCompletionIsNeverGuessed(TC):

    def test_log_wait_equals_the_event_oracle(self):
        r = rng('WAIT')
        for _ in range(300):
            clock = [0.0]
            at_ = {k: r.choice((None, r.randint(0, 40))) for k in ('ok', 'bad', 'exit')}
            limit = r.randint(1, 40)
            poll = r.randint(1, 7)
            def seen(k):
                return at_[k] is not None and clock[0] >= at_[k]
            t = 0
            while not (hit := next((n for k, n in (('bad', 'FAILURE'), ('ok', 'SUCCESS'), ('exit', 'EXITED')) if at_[k] is not None and t >= at_[k]),
                                   'TIMEOUT' if t >= limit else '')):
                t += poll
            ae(hit, gr.wait_for_log(
                gr.Hooks(now=lambda: clock[0], sleep=lambda s: clock.__setitem__(0, clock[0] + s), lease=lambda _l: None,
                         read_text=lambda _p: ('made it\n' if seen('ok') else '') + ('broke\n' if seen('bad') else '')),
                'log', 'made it', 'broke', limit, poll_seconds=poll, process=NS(poll=lambda: 0 if seen('exit') else None)))

    def test_only_the_completion_prompt_gets_a_click_and_never_an_unsafe_button(self):
        r = rng('DIALOG')
        reals, extras = _jl((
            '[{"texgen":"Exit TexGen, check log or restart?",'
            '"dyndolod":"Save DynDOLOD plugins, save plugins and zip output, exit DynDOLOD without saving, check the log?"},'
            '["Check log","Cancel","Ignore","Restart","Zip and Exit","Close"]]'
        ))
        for _ in range(300):
            spec = gr.COMPLETION_DIALOGS[(key := r.choice(sorted(gr.COMPLETION_DIALOGS)))]
            text = r.choice(((real := reals[key]), 'Unresolved FormID [FE%06X]' % r.randrange(1 << 24),
                             'Deleted large references found', 'Item not found: ' + word(r)))
            btns = r.sample([*spec['buttons'], 'Exit ' + key, *extras], r.randint(1, 5))
            got = gr.completion_button({'completion_dialog': spec}, f"{text} [buttons: {', '.join(btns)}]")
            at((not got or (got.casefold() in {b.casefold() for b in spec['buttons']} and got in btns and not gr._UNSAFE_BUTTON.search(got)))
               and (not got if text != real else (bool(got) or not (set(spec['buttons']) & set(btns)))))

class NamesAreCaseInsensitive(TC):

    def test_a_respelled_profile_gives_the_same_rows(self):
        r, ch, ri, rr = _rnd('CASE')
        def low(rows):
            return [x.casefold() for x in rows]
        pool = _jl('["DynDOLOD.esm","DynDOLOD.esp","Occlusion.esp","ModOps - Conflict Patch.esp"]')
        for _ in range(30):
            r.shuffle((names := [f"{word(r, 5).lower()}{n}{ch(('.esp', '.esm', '.esl'))}" for n in range(ri(2, 7))] + r.sample(pool, ri(0, 4))))
            active = {n for n in names if rr() < 0.7}
            tail = [n for n in names if rr() < 0.2]
            want = r.sample(names, 2)
            drop = r.sample(names, 1)
            def run(spell):
                with _td() as p:
                    put(p / 'plugins.txt', ''.join(('*' if n in active else '') + spell(n) + '\n' for n in names))
                    put(p / 'loadorder.txt', ''.join(spell(n) + '\n' for n in names))
                    out = [low(shared.enable_plugin_lines(p, [spell(n) for n in want], drop=[spell(n) for n in drop]))]
                    lod.lock_lod_order(p, lambda n: str(n).casefold().endswith(('.esm', '.esl')),
                                       lambda q, txt: q.write_text(txt, 'utf-8'), tail=[spell(n) for n in tail])
                    return out + [low(rtxt(p / f).splitlines()) for f in ('plugins.txt', 'loadorder.txt')] + [
                        low(vfs.effective_load_order([spell(n) for n in names], implicit=[spell(names[-1])]))]
            ae(run(str), run(lambda n: mix(r, n)))

class EngineLoadOrder(TC):

    def test_masters_and_what_they_need_load_first_and_nothing_else_moves(self):
        r, ch, ri, rr = _rnd('ENGINE')
        with _td() as t:
            for i in range(40):
                names = [f"p{n}{ch(('.esp', '.esp', '.esm', '.esl'))}" for n in range(ri(3, 8))]
                needs = {n: set(r.sample(names, ri(0, 2))) - {n} for n in names}
                flag = {n for n in names if not n.endswith('.esp') or rr() < 0.2}
                visible = {}
                for n in names:
                    (raw := bytearray(plugin_bytes([], masters=[mix(r, m) for m in needs[n]])))[8] |= n in flag
                    visible[n] = {'name': n, 'path': put(t / str(i) / n, bytes(raw)), 'provider': 'M'}
                early = set(flag)
                todo = list(flag)
                while todo:
                    todo += [m for m in needs[todo.pop()] if m not in early and not early.add(m)]
                pinned = r.sample(names, ri(0, 2))
                ae(pinned + [n for n in names if n in early and n not in pinned] + [n for n in names if n not in early and n not in pinned],
                   vfs.effective_load_order(names, visible, implicit=pinned))

class ProcessTreeStopsOnlyRealDescendants(TC):

    def test_a_reused_parent_pid_never_adopts_an_older_process(self):
        r = rng('PIDREUSE')
        for _ in range(200):
            start = {1: 100}
            parents = {1: 0}
            real = {1}
            for pid in range(2, r.randint(4, 14)):
                parents[pid] = r.choice([*start, 77])
                start[pid] = r.randint(1, 300)
                if parents[pid] in real and start[pid] >= start[parents[pid]]:
                    real.add(pid)
            with pn(st, '_windows_process_api', lambda: NS(OpenProcess=lambda _a, _i, pid: pid, CloseHandle=lambda _h: True)), \
                    pn(st, '_windows_process_parents', lambda: dict(parents)), pn(st, '_process_start_time', lambda _k, h: start[h]):
                ae(sorted(real - {1}), sorted(st._grass_windows_descendant_handles(1)[1]))

class FomodFileStates(TC):

    def test_every_file_is_in_exactly_one_state_and_groups_follow_boolean_logic(self):
        import xml.etree.ElementTree as ET
        _, ch, ri, rr = _rnd('FOMOD')
        state = _jl('{"p0.esp":"Active","p1.esp":"Inactive","p2.esp":"Missing"}')
        def build(depth):
            if depth == 0 or rr() < 0.3:
                if rr() < 0.3:
                    return (f'<flagDependency flag="{(f := ch("ab"))}" value="{(v := ch("01"))}"/>', {'a': '1'}.get(f, '') == v)
                return (f'<fileDependency file="{(f := ch(sorted(state)))}" state="{(w := ch(("Active", "Inactive", "Missing")))}"/>', state[f] == w)
            op = ch(('And', 'Or'))
            kids = [build(depth - 1) for _ in range(ri(1, 3))]
            tag = ch(('dependencies', 'compositeDependency'))
            return (f'<{tag} operator="{op}">{"".join(k for k, _ in kids)}</{tag}>', (any if op == 'Or' else all)(v for _, v in kids))
        for _ in range(300):
            xml, want = build(3)
            at(want is modops._fomod_deps(ET.fromstring(f'<dependencies>{xml}</dependencies>'), {'a': '1'},
                                          lambda f: state[f] == 'Active', lambda f: state[f] != 'Missing')
               and ('Inactive' in xml or 'Missing' in xml
                    or want is modops._fomod_deps(ET.fromstring(f'<moduleDependencies><dependencies>{xml}</dependencies></moduleDependencies>'),
                                                  {'a': '1'}, lambda f: state[f] == 'Active')))

    def test_any_declared_and_real_encoding_gives_the_same_text(self):
        r = rng('FOMODXML')
        reals, decls = _jl('[["utf-8","utf-8-sig","utf-16","utf-16-le","utf-16-be","cp1252"],["","utf-8","UTF-16","windows-1252","no-such-codec"]]')
        with _td() as d:
            p = d / 'ModuleConfig.xml'
            for _ in range(120):
                real = r.choice(reals)
                decl = r.choice(decls)
                if real == 'cp1252' and decl == 'UTF-16':
                    continue
                name = 'Café ' + ('' if real == 'cp1252' else r.choice(('', '中文'))) + word(r)
                xml = (f'<?xml version="1.0" encoding="{decl}"?>' if decl else '') + f'<config><moduleName>{name}</moduleName></config>'
                put(p, xml.encode(real))
                ae(name, modops.read_fomod_xml(p).findtext('moduleName'))
                put(p, r.choice((xml[:-r.randint(1, 9)], '<!DOCTYPE l [<!ENTITY a "x">]>' + xml.split('?>')[-1], '')).encode(
                    'utf-8' if real == 'cp1252' else real))
                self.assertRaises(modops.ModopsError, modops.read_fomod_xml, p)

class ArchiveFolderCase(TC):

    def test_folders_merge_across_case_and_colliding_files_are_refused(self):
        r, ch, ri, _ = _rnd('ARCHIVE')
        for _ in range(30):
            rows = {'/'.join(mix(r, ch(('meshes', 'textures', 'armor'))) for _ in range(ri(1, 3))) + f'/f{ri(0, 5)}.nif': str(n) for n in range(ri(1, 8))}
            with _td() as t:
                with zipfile.ZipFile((arc := t / 'a.zip'), 'w') as z:
                    for name, text in rows.items():
                        z.writestr(name, text)
                if len({k.casefold() for k in rows}) != len(rows):
                    self.assertRaises(modops.ModopsError, modops.extract, arc, t / 'out')
                else:
                    modops.extract(arc, t / 'out')
                    got = {p.relative_to(t / 'out').as_posix(): p for p in (t / 'out').rglob('*')}
                    want = {k.casefold(): v for k, v in rows.items()}
                    opts = [t / 'o0', t / 'o1']
                    for name, text in rows.items():
                        put(opts[ri(0, 1)] / name, text)
                    modops._copy_payloads([(o, t / 'in') for o in opts if o.is_dir()], t / 'in')
                    ae((want, len({k.casefold() for k in got}), want),
                       ({k.casefold(): rtxt(p) for k, p in got.items() if p.is_file()}, len(got),
                        {p.relative_to(t / 'in').as_posix().casefold(): rtxt(p) for p in (t / 'in').rglob('*') if p.is_file()}))

class WinnerIsIndependentOfReadOrder(TC):

    def test_race_and_head_parts_come_from_the_last_plugin_in_the_load_order(self):
        r, ch, ri, rr = _rnd('HEADS')
        with _td() as t:
            for i in range(40):
                order = [f'm{n}.esm' for n in range(ri(2, 4))]
                paths = {}
                want = {}
                for n, name in enumerate(order):
                    recs = []
                    races = []
                    for part in (1, 2, 3):
                        if n == 0 or rr() < 0.6:
                            recs.append(record('HDPT', part, [sub('PNAM', U32((kind := ri(1, 6)))), sub('HNAM', U32((extra := ch((1, 2, 3)))))]))
                            want[part] = (kind, [f'{extra:06x}'])
                    if n == 0 or rr() < 0.6:
                        races.append(record('RACE', 9, [sub('NAM0', b''), sub('MNAM', b''), sub('HEAD', U32((head := ch((1, 2, 3)))))]))
                        want['race'] = [f'{head:06x}']
                    paths[name] = put(t / str(i) / name, plugin_bytes([group('HDPT', b''.join(recs)), group('RACE', b''.join(races))],
                                      masters=order[:1] if n else ()))
                heads = vfs.HeadTables(paths, order)
                for name in r.sample(order, len(order)):
                    heads._load(name)
                ae((want['race'], [want[int(ref[-6:], 16)] for ref in heads.defined]),
                   ([x[-6:].casefold() for x in heads.race_defaults(next(iter(heads.races)), False)],
                    [(heads.head_type(ref), [x[-6:].casefold() for x in heads.extra_parts(ref)]) for ref in heads.defined]))

class MergesLoseNothing(TC):

    def test_three_way_list_merge_equals_the_set_oracle(self):
        r = rng('MERGE')
        def pick():
            return [(k, r.randint(0, 2)) for k in r.sample('abcdefg', r.randint(0, 6))]
        for _ in range(400):
            base = pick()
            win = pick()
            lose = pick()
            fl = {k: r.random() < 0.5 for k in ('add', 'remove', 'change', 'ordered')}
            got = cp.merge_items(win, base, lose, **fl)
            b, w, l = map(dict, (base, win, lose))
            want = {k: l[k] if fl['change'] and k in b and k in l and l[k] != b[k] and v == b[k] else v
                    for k, v in w.items() if not (fl['remove'] and k in b and k not in l)}
            want |= {k: v for k, v in l.items() if fl['add'] and k not in b and k not in want}
            ae(((want, len(got)), got), ((dict(got), len(dict(got))), cp.merge_items(got, base, lose, **fl)))

class PassNeedsEveryPieceOfEvidence(TC):

    def test_removing_or_failing_any_evidence_never_leaves_a_pass(self):
        r = rng('PROOF')
        hurts = _jl('[{"frames":0},{"seconds":0.5},{"median_fps":1.0},{"avg_fps":1.0,"p1_low_fps":1.0},{"avg_fps":1.0,"max_frame_ms":9999.0}]')
        def frames():
            return {'frames': 900, 'seconds': 60.0, 'median_fps': float(r.randint(40, 200)), 'p1_low_fps': float(r.randint(31, 39)),
                    'avg_fps': float(r.randint(40, 200)), 'max_frame_ms': float(r.randint(5, 90))}
        for _ in range(200):
            fg = r.choice((True, False, None))
            mon = NS(baseline_mib=1000, peak_mib=1000 + r.randint(0, 20000), samples=9)
            good = {'combat_qa': {'status': 'PASS'}, 'perf': cq.evaluate_perf(frames(), mon, None, fg), 'face_discoloration_fix': {'status': 'PASS'}}
            key = r.choice(sorted(good))
            f = frames()
            at(cq.world_gate(good) is None
               and all(cq.world_gate({**good, key: bad}) for bad in (None, {}, {'status': r.choice((None, 'UNVERIFIED', 'FAIL', 'pass', True))}))
               and cq.world_gate({k: v for k, v in good.items() if k != key})
               and cq.world_gate(good, combat_vision={'tpose-midswing': {'status': 'FAIL'}})
               and all(cq.evaluate_perf({**f, **h}, mon, None, fg)['status'] != 'PASS' for h in hurts)
               and cq.evaluate_perf(f, NS(baseline_mib=None, peak_mib=5, samples=0), None, fg)['status'] != 'PASS'
               and cq.merge_vista(cq.evaluate_perf(f, mon, None, fg), cq.evaluate_vista_perf(f, None, fg))['status'] != 'PASS')

class FingerprintsFollowOnlyMeaning(FakeMO2, TC):
    GRASS = _jl('{"backend":"fasterngio","version":"1.6","worlds":["all"]}')

    def test_random_edits_move_exactly_the_receipts_that_depend_on_them(self):
        r = rng('PRINT')
        mods = self.mo2 / 'mods'
        def plug(n, *ch_):
            return plugin_bytes([group('STAT', b''.join(record('STAT', f, [sub('EDID', b'Rock%03d\x00' % n)])
                                                        for f in (*ch_, 16779264)))], masters=('Skyrim.esm',))
        for rel, spec in _jl((
            '[["Land/Land.esp",[0,2304]],["Land/meshes/tree.nif","T99"],["Armour/Armour.esp",[1,2304]],'
            '["Armour/meshes/armor/x.nif","A99"],["ModOps - CHT Fill/ModOps - CHT Fill.esp",[2]],'
            '["PGPatcher Output/meshes/big.nif","B70000"],["Off/Off.esp",[3]],'
            '["ModOps - Conflict Patch/ModOps - Conflict Patch.esp",[4]],'
            '["ModOps - Cleaned Plugins/Clean.esm",[5]],["DynDOLOD Output/DynDOLOD.esp",[6]]]'
        )):
            put(mods / rel, plug(*spec) if isinstance(spec, list) else spec[0].encode() * int(spec[1:]))
        for name in ('Skyrim.esm', 'ccTest.esl'):
            put(self.game / 'Data' / name, plug(9))
        put(self.game / 'Skyrim.ccc', 'CCTEST.esl\nccGone.esl\n')
        plugins = _jl('["Land.esp","Armour.esp","Clean.esm","ModOps - Conflict Patch.esp","ModOps - CHT Fill.esp"]')
        base = [*modops.BASE_MASTERS, 'ccTest.esl']
        fade = [7000]
        gv = [2]
        clock = [1700000000]
        def wplug(ps=None, tail=''):
            self.profile_files(plugins=''.join(f'*{p}\n' for p in (base + plugins if ps is None else ps)) + tail)
        self.profile_files(modlist=('+DynDOLOD Output\n+ModOps - Conflict Patch\n+ModOps - Cleaned Plugins\n'
                                    '+PGPatcher Output\n+ModOps - CHT Fill\n+Armour\n+Land\n-Off\n'))
        wplug()
        def ini(note=''):
            put(self.ini / 'Skyrim.ini', f'[Grass]\n{note}iMaxGrassTypesPerTexure={gv[0]}\nfGrassStartFadeDistance={fade[0]}\n')
        ini()
        def stamp(p):
            clock[0] += 5
            os.utime(p, (clock[0], clock[0]))
        def flip(rel):
            (raw := bytearray(rbytes((p := mods / rel))))[-2] ^= 1
            stamp(put(p, raw))
        def swap():
            a, b = map(plugins.index, ('Land.esp', 'Armour.esp'))
            plugins[a], plugins[b] = plugins[b], plugins[a]
            wplug()
        def stranger():
            plugins.insert(2 * (plugins[0] == 'Clean.esm'), plugins.pop(plugins.index('Clean.esm')))
            wplug()
        def bump(box):
            box[0] += 1
            ini()
        ops = {k: (lambda rel=rel: flip(rel), mv) for k, rel, mv in _jl((
            '[["translation","ModOps - CHT Fill/ModOps - CHT Fill.esp",""],["land","Land/Land.esp","lod grass loot"],'
            '["patch","ModOps - Conflict Patch/ModOps - Conflict Patch.esp",""],["LOD output","DynDOLOD Output/DynDOLOD.esp",""],'
            '["cleaned","ModOps - Cleaned Plugins/Clean.esm","lod grass loot"],["tree","Land/meshes/tree.nif","grass"],'
            '["worn","Armour/meshes/armor/x.nif",""],["patched mesh","PGPatcher Output/meshes/big.nif",""],["disabled mod","Off/Off.esp",""]]'
        ))}
        ops.update({
            'touch': (lambda: [stamp(p) for p in mods.rglob('*') if p.is_file()], ''),
            'moved ground': (lambda: wjson(self.ctx.profile_dir / 'modops-conflict-patch.json', {'world': {'ground_moved': word(r, 9)}}), 'lod grass'),
            'order of two': (swap, 'lod grass loot'), 'order of strangers': (stranger, 'loot'),
            'fade': (lambda: bump(fade), ''), 'grass ini': (lambda: bump(gv), 'grass'),
            'ini comment': (lambda: ini('; ' + word(r) + '\n'), ''),
            'MO2 drops': (lambda: wplug(plugins, '# note\nGhost.esp\n'), ''),
        })
        prints = {'lod': lambda: ag.lod_fingerprint(self.ctx, {}), 'grass': lambda: st._grass_inputs(self.ctx, self.GRASS)[0],
                  'loot': lambda: st.loot_reuse(self.ctx)[1]['fingerprint']}
        before = {k: f() for k, f in prints.items()}
        for _ in range(45):
            ops[(name := r.choice(sorted(ops)))][0]()
            now = {k: f() for k, f in prints.items()}
            ae(ops[name][1].split(), [k for k in ('lod', 'grass', 'loot')[:2 if 'MO2' in name else 3] if now[k] != before[k]])
            if 'MO2' in name:
                wplug()
            else:
                before = now

class MergedLeveledListsKeepTheirWeights(TC):

    def test_every_new_entry_keeps_the_count_its_author_gave_it(self):
        r = rng('LEVELED')
        def count(rows):
            return collections.Counter(map(lv._entry_key, rows))
        for _ in range(200):
            names = [f'm{n}.esp' for n in range(r.randint(3, 5))]
            base = [[('m0.esp', 2304 + k), 1, 1, None, (0, 0, 0)] for k in range(2)]
            lists = {n: base + ([[(f'm{k}.esp', 2304 + r.randint(0, 2)), r.randint(1, 2), 1, None, (0, 0, 0)]
                                 for _ in range(r.randint(0, 5))] if k else []) for k, n in enumerate(names)}
            got = lv.analyse(names, {n: {'path': n, 'name': n} for n in names},
                             reader=lambda n: {'masters': ['m0.esp'], 'lists': {('m0.esp', 2048): {
                                 'type': b'LVLI', 'flags': 0, 'subs': [], 'entries': lists[n], 'lvlg': None, 'problems': []}}, 'errors': []})
            ae(sum((count(lists[n][2:]) for n in names[1:]), count(base)),
               count(got['plan'][0]['entries']) if got['plan'] else count(lists[names[-1]]))

class HungToolIsToldFromASlowOne(TC):

    def test_only_a_stretch_without_new_files_counts_as_a_stall(self):
        r = rng('STALL')
        for _ in range(60):
            clock = [0.0]
            files = [0]
            plan = [r.choice((0, 0, 1, 5)) for _ in range(80)]
            limit = r.randint(300, 2400)
            def comm(timeout):
                clock[0] += timeout
                files[0] += plan[min(int(clock[0] // 30), 79)]
                raise subprocess.TimeoutExpired('tool', timeout)
            with pn(st.time, 'monotonic', lambda: clock[0]), pn(st.os, 'walk', lambda _d: [('', [], range(files[0]))]):
                try:
                    st._grass_wait(NS(communicate=comm), 'out', limit)
                except st._GrassStall:
                    stalled = True
                except subprocess.TimeoutExpired:
                    stalled = False
                def hangs(k):
                    return k - max([j for j in range(1, k + 1) if plan[min(j, 79)]] or [1]) >= (4 if any(plan[1:k + 1]) else 10)
                ae((stalled, stalled, False), (clock[0] < limit, hangs((end := int(clock[0] // 30))), any(map(hangs, range(1, end)))))
        with self.assertRaises(subprocess.TimeoutExpired) as late:
            st._grass_wait(NS(communicate=lambda timeout: self.fail() if timeout < 500 else (_ for _ in ()).throw(subprocess.TimeoutExpired('tool', timeout))),
                           None, st.time.monotonic() + 600)
        at(late.exception.timeout > 500)
        ae('log', st._grass_wait(NS(communicate=lambda timeout: ('log', None)), 'out', st.time.monotonic() + 9))

class ActionPassMeansTheActionsHappened(TC):

    def test_random_lost_inputs_and_late_states_never_give_a_false_pass(self):
        r = rng('ACTIONS')
        for i in range(40):
            lost = r.randint(0, 3) if i % 2 else None
            drop = ({('R', 2 + k) for k in range(lost)} if lost is not None
                    else {(n, k) for n in ('R', 'F', 'left', 'right') for k in range(1, 6) if r.random() < 0.12})
            seen = collections.Counter()
            did = collections.Counter()
            off = [(a, a + r.uniform(0.5, 6)) for a in (r.uniform(2, 60) for _ in range(r.randint(0, 2)))] if lost is None else []
            class Outage(_aq.PollingBridge):
                on = True
                def request(s, command, **kw):
                    reply = super().request(command, **kw)
                    s.on = not any(a <= s.clock.monotonic() < b for a, b in off)
                    return reply if s.on else {**reply, **dict.fromkeys(('jump_input_enabled', 'ready_weapon_input_enabled', 'sprint_input_enabled'), False)}
            class Lossy(_aq.Sender):
                def _drop(s, name, ms, during):
                    seen[name] += 1
                    did['blind'] += not s.bridge.on
                    return (name, seen[name]) in drop and (s.action(name, ms, during) or True)
                def key(s, name, ms=80, *, during=None):
                    if s._drop(name, ms, during):
                        return
                    if name == 'R':
                        did['sheathe' if s.bridge.state['weapon_drawn'] else 'draw'] += 1
                    super().key(name, ms, during=during)
                def button(s, name, ms, *, during=None):
                    if s._drop(name, ms, during):
                        return
                    did[name if name == 'left' else 'cast' if s.bridge.state['flames_left'] else 'block'] += 1
                    super().button(name, ms, during=during)
            with pn(_aq, 'Sender', Lossy):
                res, _, br = _aq.ActionQAOffline().run_actions(bridge_factory=Outage)
            at(did['blind'] == 0 and (lost is None or res['status'] == ('PASS' if lost < 3 else 'UNVERIFIED'))
               and (all(did[k] for k in ('draw', 'sheathe', 'block', 'cast')) and did['left'] >= 2 and not br.state['weapon_drawn']
                    if res['status'] == 'PASS' else res['status'] == 'UNVERIFIED' and (drop or off) and res['failed_group'])
               and res['elapsed_s'] <= wq.ACTION_QA_BUDGET_S + 5)

    def test_a_state_left_over_from_before_the_click_is_not_evidence(self):
        r = rng('ATTACK')
        for _ in range(300):
            key = 'power_attack_events' if (power := r.random() < 0.5) else 'attack_events'
            base, now = ({key: r.choice((None, 0, 3, 9)), 'attack_state': r.choice((None, 0, 1, 2))} for _ in range(2))
            at(bool((type(now[key]) is int and now[key] > (base[key] or 0))
                    or (base['attack_state'] == 0 and (now['attack_state'] or 0) > 0)) is wq.qa_attack_evidence(power, base, now))

class HarvestedTranslationBelongsToItsRecord(TC):

    def test_only_a_clean_chinese_text_of_the_same_record_is_taken(self):
        r = rng('HARVEST')
        words = _jl('{"CHT":"鐵劍與盾牌","KANA":"鉄の剣と盾","EN":"Iron Sword"}')
        clean = 0
        field = ('a.esp', 2048, 'FULL', 0)
        bcopy = {**_jl('{"name":"A.esp","mod":"Base","priority":1,"cht":0,"en":9}'),
                 'texts': {field: ('EN', 'Iron Sword 5 %s')}, 'meta': {field: ('WEAP', 'Iron')}}
        for _ in range(300):
            kind = r.choice(sorted(words))
            same = r.random() < 0.7
            dig = r.choice(('5', '5', '6'))
            hold = r.choice(('%s', '%s', '%d'))
            txt = f'{words[kind]} {dig} {hold}'
            old = {**_jl('{"name":"A.esp","mod":"Old CHT","priority":2,"cht":9,"en":0}'),
                   'texts': {field: ('EN' if kind == 'EN' else 'CHT', txt)}, 'meta': {field: ('WEAP', 'Iron' if same else r.choice(('Steel', None)))}}
            good = kind == 'CHT' and same and dig == '5' and hold == '%s'
            clean += good
            ae({('a.esp', 'WEAP', *field): ('Iron Sword 5 %s', txt)} if good else {}, tr.harvest_positional(NS(cache={'copies': {'a.esp': [bcopy, old]}})))
        at(clean > 20)

class TemporaryProfileEditsAreAlwaysUndone(TC):

    def test_hidden_outputs_come_back_byte_for_byte_after_any_exit(self):
        r = rng('HIDE')
        pool = _jl('["DynDOLOD Output","dyndolod output - old","TexGen Output","Lux","SkyUI","DynDOLOD Output X"]')
        for _ in range(30):
            with _td() as p:
                nl = r.choice(('\n', '\r\n'))
                mods = [r.choice('+-') + n for n in r.sample(pool, r.randint(1, 6))]
                for name, rows in (('modlist.txt', mods), ('plugins.txt', [r.choice(('*', '')) + n for n in ('Lux.esp', 'Fill.esp')]),
                                   ('loadorder.txt', ['Lux.esp', 'Fill.esp'])):
                    put(p / name, (r.choice(('', '\ufeff')) + nl.join(rows) + nl).encode())
                dep = put(p / 'mods/Fill/Fill.esp', b'plugin')
                def snap():
                    return {q: rbytes(q) for q in p.rglob('*') if q.is_file()}
                before = snap()
                boom = r.choice((None, OSError, KeyboardInterrupt, gr.AutogenError))
                with contextlib.suppress(*((boom,) if boom else ())), ag.LodOutputsHidden(p, ['DynDOLOD Output', 'TexGen Output'], [dep]) as box:
                    ae([m[1:] for m in mods if m[0] == '+' and any(lod._matches(m[1:], b) for b in box.bases)], box.hidden)
                    rows = (p / 'modlist.txt').read_text('utf-8-sig').splitlines()
                    af(dep.exists() or any(x[0] == '+' and any(lod._matches(x[1:], b) for b in ('DynDOLOD Output', 'TexGen Output')) for x in rows)
                       or '*Fill.esp' in (p / 'plugins.txt').read_text('utf-8-sig'))
                    if boom:
                        raise boom('stop')
                ae(before, snap())

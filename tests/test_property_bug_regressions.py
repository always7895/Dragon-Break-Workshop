"""Pillar 3: every fixed bug class as a seeded property test (stdlib unittest + random.Random).

Set MODOPS_PROPERTY_SEED to replay a run; each failing subTest prints its seed and iteration.
"""
from __future__ import annotations
import ast, contextlib, html, inspect, io, itertools, json, os, random, re, shutil, string, struct, subprocess, sys, tempfile, time, unittest, zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase as TC, mock
from unittest.mock import Mock as M
from fixture import CHILD_LIMIT, ROOT, FakeBodySlide, FakeEasyNpc, FakeMO2, modops, pm, pn, po, put, rbytes, rjson, rtxt, wjson, md, ae, af, ain, at
from _helpers import bsa_file, group, plugin_bytes, record, sub
import modops_audit as audit, modops_elevate as el, modops_loggates as lg, modops_models as models, modops_systemone as systemone, modops_nexus_api as nx
import modops_owner_click as oc, modops_pandora as pd, modops_refocus as rf, modops_shared as shared, modops_sources as src
import modops_stability as st, modops_vfs_engine as vfs, modops_worldqa as wq, modops_autodebug as ad, modops_c1 as c1, modops_translate as tr
import modops_combat_qa as cq, modops_sort as sort, modops_add as add, modops_lstring as ls, test_smoke_tune as _tune
import modops_build_pipeline as bp, modops_done as done_mod, modops_hardware as hwm, modops_mcm as mcm, test_m5b_optimize_and_doctor as _os
import test_t32_pex_notifications as _pex, modops_requirements as rq, test_s1h_idempotence as _idem
_jl = json.loads
_td = tempfile.TemporaryDirectory
_ns = SimpleNamespace
_sp = struct.pack
_no = lambda *a, **k: None
_env = lambda d: mock.patch.dict(os.environ, d)
def _err(e): raise e
_qout = lambda: contextlib.redirect_stdout(io.StringIO())
_ctx = lambda d: _ns(profile_dir=Path(d) / 'p', mo2=Path(d), game=None)
SEED = int(os.environ.get('MODOPS_PROPERTY_SEED', '20261214'))
_st = lambda s, i, **k: s.subTest(seed=SEED, i=i, **k)

def _at(d, p):
    for k in p.split('.'):
        d = d[int(k)] if isinstance(d, (list, tuple)) else k[:-1] in d if k.endswith('!') else d.get(k[:-1]) if k.endswith('?') else d[k]
    return d

def _pk(d, ks):
    return [_at(d, k) for k in ks.split()]

def _ck(d, ks, exp):
    ae(_jl(exp) if isinstance(exp, str) else list(exp), _pk(d, ks))

def rng(tag):
    return random.Random(f'{SEED}:{tag}')

def word(r, n=6, alpha=string.ascii_letters + string.digits):
    return ''.join(r.choice(alpha) for _ in range(r.randint(1, n)))

class C01SkseLogKeyword(TC):
    KEYS = tuple('Disabled Incompatible FailedToLoad CouldNotLoad CrashedDuringLoad'.split())
    REJECT = tuple(_jl('["disabled, address library needs to be updated","is incompatible with this version","couldn\'t load plugin","failed to load"]'))

    def test_keyword_inside_dll_path_never_rejects_and_real_phrases_always_do(self):
        r = rng('C01')
        with _td() as d:
            ctx = _ns(ini=Path(d))
            for i in range(60):
                rows, lines = [], []
                for n in range(r.randint(1, 5)):
                    stem = r.choice(self.KEYS) + r.choice(('', '_', ' ', '-')) + word(r) + str(n)
                    path = r.choice(('Data\\SKSE\\Plugins\\', 'C:\\Games\\Incompatible Mods\\Data\\SKSE\\Plugins\\', '')) + stem + '.dll'
                    q, ok = r.choice(('', '"')), r.random() < 0.5
                    lines += [f'checking plugin {q}{path}{q}', f'plugin {q}{path}{q} (00000001 {stem} 00000001) '
                              + ('loaded correctly (handle 3)' if ok else r.choice(self.REJECT))]
                    rows.append('LOADED' if ok else 'REJECTED')
                nl = r.choice(('\n', '\r\n'))
                text = ('SKSE64 runtime: initialize (version = 1.7.104 01070680 1DA0)\nplugin Old.dll (1 Old 1) disabled, stale launch\n'
                        + nl.join(['SKSE64 runtime: initialize (version = 1.7.104 01070680 1DA0)', *lines]) + nl)
                put(Path(d) / 'SKSE/skse64.log', (b'\xef\xbb\xbf' if r.random() < 0.3 else b'') + text.encode())
                with _st(self, i):
                    ae(rows, [e['status'] for e in vfs._read_log(ctx, (1, 7, 104, 0), [])['events']])

class C02PandoraActiveMods(TC):

    def test_merge_is_casefold_total_and_priority_safe(self):
        r, names = rng('C02'), 'foo bar nemesis pandora x1 zed'.split()
        case = lambda s: ''.join(c.upper() if r.random() < 0.5 else c for c in s)
        for i in range(150):
            existing = [{'code': case(r.choice(names)), 'active': r.random() < 0.5,
                         'priority': r.choice(_jl('[1,7,"x",null,3.5,-2]'))} for _ in range(r.randint(0, 6))]
            existing += r.sample(_jl('[null,"junk",{"code":""},{"active":true},5]'), r.randint(0, 3))
            pick = r.sample(names, r.randint(0, len(names)))
            chosen, off = [case(c) for c in pick[:len(pick) // 2]], [case(c) for c in pick[len(pick) // 2:]]
            top = max([p for e in existing if isinstance(e, dict) and e.get('code') and isinstance((p := e.get('priority')), int)] + [0])
            with _st(self, i):
                act = set(pd.active_set((rows := pd.merge_active_mods(existing, chosen, off))))
                at({c.casefold() for c in chosen} <= act and not act & {c.casefold() for c in off})
                fresh = [row['priority'] for row in rows[len([e for e in existing if isinstance(e, dict) and e.get('code')]):]]
                at(len(fresh) == len(set(fresh)) and all(p > top for p in fresh))
        ain('- ENGINE_CODES', rtxt(Path(pd.__file__)))
        ae(1, next(r for r in pd.merge_active_mods(_jl('[{"code":"a","priority":true}]'), ['b']) if r['code'] == 'b')['priority'])

class C03PandoraAllowlist(TC):

    def test_allowlist_anchors_and_error_fatal_always_block(self):
        for item in (allow := rjson(ROOT / 'config/log-gate-allowlists.json'))['pandora_warn_allowlist']:
            at(item['pattern'].startswith('^WARN'), item['pattern'])
            re.compile(item['pattern'])
        r = rng('C03')
        for i in range(120):
            lines = [f"{r.choice(('WARN', 'INFO', 'ERROR', 'FATAL'))} {word(r, 8, string.ascii_lowercase)} {word(r, 8, string.ascii_lowercase)}"
                     for _ in range(r.randint(0, 8))] + [f'WARN {word(r)}'] * r.randint(0, 2)
            bad = any(l.startswith(('ERROR', 'FATAL')) for l in lines)
            shuffled = r.sample(lines, len(lines))
            with _st(self, i):
                ae((bad, bad), (lg.gate_pandora('\n'.join(lines), allow)['blocking'],
                                lg.gate_pandora('\n'.join(shuffled + lines[:1]), allow)['blocking']))

class C04ResultFileToctou(TC):

    def test_any_reparse_point_on_the_chain_is_refused(self):
        r = rng('C04')
        with _td() as d:
            for i in range(60):
                chain = [Path(d)]
                for _ in range(r.randint(0, 4)):
                    chain.append(chain[-1] / word(r, 6, string.ascii_lowercase))
                bad = set(r.sample([*chain, (res := chain[-1] / 'result.json')], r.randint(0, 2)))
                with _st(self, i):
                    ae(not bad, el.verify_safe_result_path(res, _ns(is_reparse=lambda p, bad=bad: Path(p) in bad)))

class C05UncBeforeResolve(TC):

    def test_every_unc_spelling_is_refused_without_resolve(self):
        r = rng('C05')
        with po(el.Path, 'resolve', se=AssertionError('resolve() probed a UNC path')):
            for i in range(150):
                val = (''.join(r.choice('\\/') for _ in range(2)) + word(r) + r.choice('\\/') + word(r)
                       + ''.join(r.choice('\\/') + word(r) for _ in range(r.randint(0, 3))))
                with _st(self, i, val=val), self.assertRaisesRegex(el.ElevationError, 'UNSAFE_PATH'):
                    el._clean(val)

class C11OwnerClickFilter(TC):

    def test_none_non_dict_and_disabled_rows_never_crash_or_leak(self):
        r = rng('C11')
        junk = _jl('[null,0,1,"x",[],3.5,true,{"enabled":false,"mod_name":"LEAK-DISABLED"},{"profile_disabled":true,"mod_name":"LEAK-PROFILE"}]') + [()]
        for i in range(100):
            rows = r.sample(junk, r.randint(0, len(junk)))
            with _st(self, i):
                at(not any(oc.compat_download_ok(x) for x in rows)
                   and 'LEAK-' not in json.dumps(oc.owner_click_plan(required=rows, optional_4k=rows, compat_candidates=rows), default=str))

class C12CorruptLocalSettings(TC):

    def test_any_corrupt_settings_file_is_a_modops_error(self):
        r, doc = rng('C12'), '{"mo2":"C:/MO2","profile":"P","downloads_dir":"C:/dl"}'
        with _td() as d:
            path = Path(d) / 'local-settings.json'
            for i in range(60):
                data = r.choice((doc[:r.randrange(len(doc))].encode(), b'\xef\xbb\xbf' + doc[:r.randrange(1, len(doc))].encode(),
                                 r.choice((b'[]', b'null', b'1', b'"s"', b'true', b'[{}]'))))
                put(path, data)
                with _st(self, i, data=data), _env({'MODOPS_LOCAL_SETTINGS': str(path)}), self.assertRaises(modops.ModopsError):
                    modops.Context(_ns())

class C13JsonStdoutPurity(TC):

    def test_json_stdout_parses_whatever_callees_print(self):
        r = rng('C13')
        for i in range(40):
            res = {'status': r.choice(('PASS', 'FAIL', 'DIAGNOSED')), 'hints': [], 'n': r.randint(0, 9), 'text': word(r, 20, string.printable)}
            out, err = io.StringIO(), io.StringIO()
            with po(modops, 'Context', _ns()), po(audit, 'run_doctor', se=lambda *_a, **_k: (print(word(r, 30, string.printable)), res)[1]), \
                 contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                modops.run_health_command(_ns(json=True, command='doctor'))
            with _st(self, i):
                ae(res, json.loads(out.getvalue()))

CFG = src._slots_cfg()
EXCL = [re.compile(p, re.I) for p in CFG['exclude_patterns']] + [re.compile(c['legacy'], re.I) for c in CFG['upgrade_chains']]

class C14C15RenewalPatterns(TC):

    def test_exclude_patterns_stay_linear_on_random_adversarial_text(self):
        r = rng('C14')
        alpha = sorted({c for p in CFG['exclude_patterns'] for c in p if c.isalnum() or c in ' -_()[].'})
        t = time.process_time()
        for _ in range(20):
            s = ''.join(r.choice(alpha) for _ in range(r.randint(40, 300))) * r.randint(20, 40)
            for p in EXCL:
                p.search(s)
        at(time.process_time() - t < 2.0)

    def test_dual_edition_titles_are_kept(self):
        r = rng('C15')
        for i in range(100):
            title = (f"{word(r, 8, string.ascii_letters)} {r.choice(('SE', 'AE', 'SE-AE', 'SSE'))} "
                     f"{r.choice(('', 'and VR', '- compatible with MCO', 'Patch'))}").strip()
            with _st(self, i, title=title):
                af(any(p.search(title) for p in EXCL))

class C18ReservedDeviceNames(TC):

    def test_every_reserved_spelling_is_refused_and_near_misses_pass(self):
        r = rng('C18')
        for i in range(150):
            stem = ''.join(c.lower() if r.random() < 0.5 else c for c in r.choice(sorted(modops._ARCHIVE_RESERVED_NAMES)))
            name = (stem + ' ' * r.randint(0, 2) + r.choice(('', '.7z', '.txt', '.a.b'))).rstrip(' ') or stem
            with _st(self, i, name=name):
                self.assertRaises(modops.ModopsError, modops.simple_name, name)
                self.assertRaises(modops.ModopsError, modops.archive_member, 'Data/' + name)
            near = stem + r.choice(('X', '0', '10', '_')) + r.choice(('', '.7z'))
            with _st(self, i, near=near):
                ae(near, modops.simple_name(near))

class C22IniRoundTrip(TC):

    def test_section_values_round_trip_is_idempotent_and_keeps_newlines(self):
        r, secs = rng('C22'), ['General', 'Display', 'OAR']
        for i in range(150):
            nl, lines, orig = r.choice(('\n', '\r\n')), [], {}
            for s in r.sample(secs, r.randint(0, 3)):
                lines.append(f'[{s}]' + r.choice(('', ' ; note')))
                for _ in range(r.randint(0, 4)):
                    k, v = 'k' + word(r, 3, string.ascii_lowercase) + r.choice(('', ' x')), word(r)
                    lines.append(f'{k} = {v}' + r.choice(('', ' ; c')))
                    orig.setdefault((s.casefold(), k), v)
            text = nl.join(lines) + (nl if lines and r.random() < 0.8 else '')
            want = {(r.choice(secs), r.choice(['k' + word(r, 3, string.ascii_lowercase) for _ in range(2)] + [k for _, k in orig] or ['kx'])): word(r)
                    for _ in range(r.randint(1, 4))}
            with _st(self, i):
                vals = st._tune_values((out := st._section_values(text, want)))
                at(all(vals.get((s.casefold(), k.casefold())) == [str(v)] for (s, k), v in want.items()))
                wanted = {(s.casefold(), k.casefold()) for s, k in want}
                at(all(vals.get(key, [None])[0] == v for key, v in orig.items() if key not in wanted) and out == st._section_values(out, want))
                if '\r\n' in text:
                    self.assertNotRegex(out, '(?<!\\r)\\n')
        ain('int(want) <= 65534', rtxt(Path(st.__file__).with_name('modops_mcm.py')))

class C24FullSlotsAndMd5(TC):

    def test_full_slots_follow_plugins_and_md5_passes_through(self):
        r = rng('C24')
        for i in range(150):
            plugs = [word(r) + r.choice(('.esp', '.esm', '.esl')) for _ in range(r.randint(0, 5))]
            e = {'name': 'M', 'plugins': plugs, 'light': r.random() < 0.2, 'md5': r.choice(('0' * 32, '', None, 5))}
            with _st(self, i):
                c = src._cand_from_entry(e, 'id')
                more = src._cand_from_entry({**e, 'plugins': plugs + ['x.esp']}, 'id')
                at((0 if c['esl'] else len(plugs)) == c['full_slots'] and more['full_slots'] >= (c['full_slots'] if not e['light'] else 0)
                   and (e['md5'] if isinstance(e['md5'], str) and e['md5'] else None) == c.get('md5'))

class C26ClickPageEscaping(TC):

    def test_every_href_is_https_and_every_text_is_escaped(self):
        r = rng('C26')
        evil = _jl('["<b data-x=\\"1\\">","\\"><b data-x=1>","javascript:alert(1)","http://plain.example/x","\'; alert(1)//","</script><b data-x>"]')
        with _td() as d:
            for i in range(40):
                rows = [{'modid': r.randint(1, 9999), 'fileid': r.randint(1, 9999), 'name': r.choice(evil) + word(r),
                         'url': r.choice(evil + ['https://ok.example/a']), 'reason': r.choice(evil), 'category': r.choice(evil)}
                        for _ in range(r.randint(1, 6))]
                oc.write_owner_page(Path(d) / 'p.html', required=rows[:2],
                    optional_4k=[{**x, 'purpose': r.choice(evil), 'replaces': r.choice(evil)} for x in rows])
                page = rtxt(Path(d) / 'p.html')
                with _st(self, i):
                    at(all(h.startswith('https://') for h in re.findall('href="([^"]*)"', page)) and '<b data-x' not in page
                       and html.escape(evil[0], quote=True) == oc._esc(evil[0]))

class C33AtomicTmpCleanup(TC):

    def test_failed_replace_keeps_target_and_leaves_no_temp(self):
        r = rng('C33')
        with _td() as d:
            target = Path(d) / 't.bin'
            for i in range(60):
                put(target, (old := os.urandom(r.randint(0, 64))))
                durable, boom = r.random() < 0.5, M(side_effect=OSError('disk full'))
                with _st(self, i, durable=durable), self.assertRaises(OSError):
                    if durable:
                        shared.atomic_replace_bytes(target, os.urandom(32), durable=True, replace=boom)
                    else:
                        with pn(shared.os, 'replace', boom):
                            shared.atomic_replace_bytes(target, os.urandom(32))
                ae((old, ['t.bin']), (rbytes(target), [p.name for p in Path(d).iterdir()]))

class C35ModalMessageBox(TC):

    def test_visible_modal_dialog_is_never_activated(self):
        r = rng('C35')
        for i in range(100):
            thief = {'hwnd': r.randint(1, 99), 'exe': r.choice(('SkyrimSE.exe', 'explorer.exe', 'LOOT.exe')), 'title': word(r), 'class': '#32770',
                     'pid': r.randint(10, 9999)}
            stab = _ns(_skyrim_hwnd=lambda pid: 1, _foreground_hwnd=lambda: 2, _foreground_window_info=lambda t=thief: t,
                process_ancestry=lambda pid: [], FOCUS_UNSAFE_EXES=(), _last_input_tick=lambda: 0, _tick_ms=lambda: 10 ** 6,
                _activate=M(side_effect=AssertionError('modal dialog activated')))
            events = []
            with _st(self, i):
                at(not rf.make_refocus(4242, stab, events=events, sleep=_no)() and 'unsafe_foreground' == events[-1]['reason'])

class C39CommunityShadersFg(TC):

    def test_fg_off_never_blocks_and_real_errors_always_do(self):
        r = rng('C39')
        line = lambda lv, msg: f'[20:0{r.randint(0, 9)}:00.000] [{r.randint(100, 99999)}] [{lv}] {msg}'
        for i in range(120):
            rows = [line('I', 'CommunityShaders v1.4'), line('I', '[Upscaling] DLSS enabled'),
                    *(line(r.choice('ID'), word(r, 12, string.ascii_lowercase + ' ')) for _ in range(r.randint(0, 5)))]
            fg, err, expect = r.random() < 0.5, r.random() < 0.3, r.random() < 0.5
            if fg:
                rows.append(line('I', '[Frame Generation] Frame Generation enabled'))
            if err:
                rows.insert(r.randint(1, len(rows)), line(r.choice('EC'), 'Shader compile failed'))
            with _st(self, i):
                ae('FAIL' if err else 'PASS' if fg or not expect else 'UNVERIFIED',
                   lg.gate_community_shaders('\n'.join(rows) + '\n', expect_fg=expect)['status'])

class PostloadConsoleRetry(TC):

    def test_transient_menu_blocked_retries_and_persistent_block_fails_closed(self):
        r, pid = rng('postload'), 4242
        good = {**_jl('{"pid":4242,"schema":"modops.qa-control.v1","command":"state","ok":true,"ready":true,"control_map_present":true,'
                      '"movement_controls_enabled":true,"menu_blocked":false,"first_person":true,"third_person":false}'), 'request_id': '0' * 32}
        for i in range(60):
            n = r.randint(0, 20)
            states, sleeps = iter([dict(good, menu_blocked=True)] * n + [good] * 5), []
            with po(wq, 'require_desktop_lease'), _st(self, i, n=n):
                proof = wq._postload_console_proof({}, pid, lambda: next(states), _no, sleeps.append)
                at((n < 16, min(n, 15)) == (proof['closed'], len(sleeps)) and sum(sleeps) <= 3.0)
        with po(wq, 'require_desktop_lease') as lease:
            states, guard = iter([dict(good, menu_blocked=True), good]), M()
            proof = wq._postload_console_proof({}, pid, lambda: next(states), guard, _no)
            ae((True, 'CLOSED_VERIFIED', 2, 2), (proof['closed'], proof['reason'], lease.call_count, guard.call_count))
            _ck(wq._postload_console_proof({}, pid, lambda: dict(good, menu_blocked=True), guard, _no),
                'closed reason', '[false,"POSTLOAD_NATIVE_STATE_UNVERIFIED"]')

class T15QualityFirst(TC):

    def test_higher_resolution_never_ranks_lower_above_the_fps_floor(self):
        r, pol = rng('T15'), CFG['policy']
        order = pol['prefer_resolution_order']
        for i in range(150):
            base, fps = r.randint(0, 5000), r.choice((None, 60, 75.5, 144))
            a, b = sorted(r.sample(range(len(order)), 2))
            tier = lambda k: src._peer_tier(base, f'Rocks {order[k]}', pol, fps)
            with _st(self, i):
                at(min(tier(a), tier(b)) >= 1 and tier(a) >= tier(b))

    def test_enabled_successors_only_add_exclusions(self):
        r = rng('T15s')
        succ = [{'name': n} for n in ('Open Animation Replacer', 'Lux', 'Kontrol', 'Community Shaders')]
        base = {p.pattern for p in src._excl(CFG, [])}
        for i in range(60):
            on = [dict(s, enabled=r.choice((True, False, None))) for s in r.sample(succ, r.randint(0, len(succ)))]
            with _st(self, i):
                at(base <= (pats := {p.pattern for p in src._excl(CFG, on)}))
                if all(s['enabled'] is False for s in on):
                    ae(base, pats)

def put_mods(root, mods):
    for mod, files in mods.items():
        for rel, text in files.items():
            put(Path(root, mod, rel), text if isinstance(text, str) else json.dumps(text))

OAR = 'meshes/actors/character/animations/OpenAnimationReplacer/Mal/'
SP = 'SKSE/Plugins/SkyPatcher/weapon/w.ini'
DLL = lambda *names: {f'SKSE/Plugins/{n}': '' for n in names}

class CeLiveRunCounterexamples(TC):
    CASES = _jl((
        '[["CE-L1",{"sc":{"SKSE/Plugins/SmoothCam.dll":""},"fb":{"SKSE/Plugins/SmoothCam_FollowBones_Default.txt":""}},["sc"],["sc","fb"]],'
        '["CE-L1",{"p":{"SKSE/Plugins/PrismaUI.dll":""},"lib":{"PrismaUI/libs/a.js":"x"}},["p"],["p","lib"]],'
        '["CE-L2",{"e":{"SKSE/Plugins/EVLaS.dll":""},"cs":{"SKSE/Plugins/CommunityShaders.dll":""}},["e","cs"],["cs"]],'
        '["CE-L3",{"w":{"SKSE/Plugins/SkyPatcher/weapon/w.ini":"filterByWeapons=Skyrim.esm|0x1:fullName=~Iron Sword~\\n"},'
        '"o":{"SKSE/Plugins/SkyPatcher/weapon/w.ini":"filterByWeapons=Skyrim.esm|0x1:damage=5\\n"},'
        '"zh":{"SKSE/Plugins/SkyPatcher/a/z.ini":"filterByWeapons=Skyrim.esm|0x2:fullName=~鐵劍~\\n"}},["zh","w"],["zh","w","o"]],'
        '["CE-L4",{"cond":{"meshes/actors/character/animations/OpenAnimationReplacer/Mal/config.json":{"conditionPresets":[{"name":"Base","conditions":[]}]},'
        '"meshes/actors/character/animations/OpenAnimationReplacer/Mal/sub/config.json":'
        '{"conditions":[{"condition":"OR","Conditions":[{"condition":"PRESET","Preset":"Base"}]}]}},'
        '"old":{"meshes/actors/character/animations/OpenAnimationReplacer/Mal/config.json":{"name":"Mal"}}},["cond","old"],["old","cond"]],'
        '["CE-L5",{"dep":{"Interface/Controls/PC/controlmap.txt":"Cancel\\t0x0f\\t0x1\\n"},'
        '"k":{"Interface/Controls/PC/controlmap.txt":"// Creations Menu\\nCancel\\t!0,Tween Menu,!0,Pause\\t0xff\\n"}},["k","dep"],["dep","k"]],'
        '["CE-L5",{"fh":{"SKSE/Plugins/ForHonorPowerAttack.dll":""},"sp":{"SKSE/Plugins/SimplePowerAttack.dll":""}},["fh","sp"],[]],'
        '["CE-L6",{"n":{"SKSE/Plugins/NPCsNamesDistributor.dll":""},"pk":{"SKSE/Plugins/NPCsNamesDistributor/names.json":"{}"}},["n"],["n","pk"]],'
        '["CE-L6",{"n":{"SKSE/Plugins/NPCsNamesDistributor.dll":""},'
        '"ini":{"SKSE/Plugins/NPCsNamesDistributor.ini":"[General]\\nbObscurity = false\\n"}},["n"],["n","ini"]],'
        '["CE-L7",{"pg":{"SKSE/Plugins/Paraglider.dll":""},"esp":{"Paragliding.esp":"x"}},["pg"],["pg","esp"]],'
        '["CE-L7",{"acc":{"SKSE/Plugins/Accuracy.dll":""},"cif":{"SKSE/Plugins/CoreImpactFramework.dll":""}},["acc"],["acc","cif"]],'
        '["CE-L7",{"nm":{"SKSE/Plugins/NavmeshInfoCrashFix.ini":"[VisualDebugger]\\nbEnabled = true\\n"},'
        '"off":{"SKSE/Plugins/NavmeshInfoCrashFix.ini":'
        '"[StartupScan]\\nbEnabled=true\\nbNotifyHud=false ; quiet\\n[VisualDebugger]\\nbEnabled=false\\n"}},["nm"],["nm","off"]]]'
    ))

    def test_each_live_class_is_caught_and_its_fix_clears_it(self):
        for i, (ce, mods, bad, good) in enumerate(self.CASES):
            with self.subTest(case=i, ce=ce), _td() as d:
                put_mods(d, mods)
                ids = lambda en: [r['id'] for r in vfs.audit_live_counterexamples(d, en)]
                at(ce in ids(bad) and ids(good) == [])

class StaleModAndSkyPatcherCht(TC):

    def test_is_stale_mod_counts_months_and_never_ages_out_dll_frameworks(self):
        now, month = 2000000000, 30.44 * 86400
        for age, extra, want in _jl('[[19,{},true],[17,{},false],[19,{"dlls":["x.dll"]},false],[null,{},false]]'):
            e = {'name': 'm', **({'file_date_epoch': int(now - age * month)} if age else {}), **extra}
            with self.subTest(age=age, extra=extra):
                at(src.is_stale_mod(e, now=now, months=18) is want)
        _ck(rjson(ROOT / 'config/renewal-slots.json')['policy'],
            'staleness_months auto_replace_stale_same_category hardware_ceiling_maximize', '[18,true,true]')

    def test_strip_keeps_every_other_directive_and_clears_ce_l3(self):
        src_ini = ('; head\nfilterByWeapons=Skyrim.esm|0x1:fullName=~Iron Sword~\n'
                   'filterByWeapons=Skyrim.esm|0x2:fullName=~Steel~:damage=7\nfilterByArmors=Skyrim.esm|0x3:fullName=~鐵甲~\n')
        with _td() as d:
            put_mods(d, {'waccf': {SP: src_ini}})
            ae(tr.strip_skypatcher_english_names(d, ['waccf', 'ovl'], Path(d, 'ovl')), [{'rel': SP.casefold(), 'lines': 2}])
            ae(rtxt(Path(d, 'ovl', SP)).split('\n'),
               _jl('["; head","filterByWeapons=Skyrim.esm|0x2:damage=7","filterByArmors=Skyrim.esm|0x3:fullName=~鐵甲~",""]'))
            ae(vfs.audit_live_counterexamples(d, ['waccf', 'ovl']), [])
            put_mods(d, {'waccf': {SP: 'filterByWeapons=Skyrim.esm|0x1:damage=5\n'}})
            at(tr.strip_skypatcher_english_names(d, ['waccf', 'ovl'], Path(d, 'ovl')) == [] and not Path(d, 'ovl', SP).exists())

    def test_comments_case_variant_overlay_and_disabled_source(self):
        body = '; filterByWeapons=Skyrim.esm|0x1:fullName=~Bandit~\n# fullName=~Iron~\nfilterByWeapons=Skyrim.esm|0x2:fullName=~Steel~:damage=7\n'
        with _td() as d:
            put_mods(d, {'waccf': {SP: body}, 'Ovl': {'SKSE/Plugins/SkyPatcher/weapon/old.ini': 'x\n'}})
            ae((vfs.audit_live_counterexamples(d, ['waccf']), tr.strip_skypatcher_english_names(d, ['waccf', 'ovl'], Path(d, 'Ovl'))),
               ([{'id': 'CE-L3', 'problem': f'{SP.casefold()}: 1 English fullName= token(s)'}], [{'rel': SP.casefold(), 'lines': 1}]))
            ae(rtxt(Path(d, 'Ovl', SP)).split('\n')[:2], body.split('\n')[:2])
            af(Path(d, 'Ovl', 'SKSE/Plugins/SkyPatcher/weapon/old.ini').exists())
            ae(tr.strip_skypatcher_english_names(d, ['ovl'], Path(d, 'Ovl')), [])
            af(Path(d, 'Ovl', SP).exists())

    def test_cht_stale_key_tracks_owned_top_mods(self):
        with _td() as d:
            ctx = _ns(mo2=Path(d), game=None)
            key = lambda owned: modops._cht_stale_key(ctx, ['A'], set(), [], owned)
            at(key((True, 'Fill', False, None)) == key((True, 'Fill', False, None)) and key((True, 'Fill', False, None)) != key((False, 'Fill', False, None)))

class C40PurpleAndCrashSelfHealSafety(TC):
    KINDS = tuple('baseline generated has_dependent has_add_on safe_addon safe_addon modops missing'.split())

    def world(self, d, r):
        mo2, mods, entries, base, prof = Path(d) / 'mo2', {}, [], [], md(Path(d) / 'prof')
        for i in range(r.randint(2, 6)):
            k = r.choice(self.KINDS)
            m = ('ModOps - ' if k == 'modops' else 'Addon') + f'{i}{word(r, 4, string.ascii_lowercase)}'
            mods[m] = (k, f'dll{i}.dll')
            if k != 'missing':
                put(mo2 / 'mods' / m / f'SKSE/Plugins/dll{i}.dll', b'MZ')
            if k == 'generated' and r.random() < 0.5:
                put(mo2 / 'mods' / m / '.modops-autogen.json', '{}')
            entries.append({'name': m, 'kind': 'generated' if k == 'generated' else 'mod'})
            if k == 'baseline':
                base.append(r.choice((m, {'name': m.upper()})))
            if k in ('has_dependent', 'has_add_on'):
                entries += [{'name': f'Dep{i}-{n}', r.choice(('requires', 'patch_for')): [m.casefold()]}
                            for n in range(6 if k == 'has_dependent' else r.randint(1, 5))]
            if k == 'safe_addon' and r.random() < 0.5:
                entries.append({'name': f'Off{i}', 'enabled': False, 'requires': [m]})
        put(prof / 'modlist.txt', '# h\n' + ''.join(f'+{m}\n' for m in mods))
        wjson((cat := Path(d) / 'cat.json'), {'stability_baseline': base})
        return (_ns(dry=False, catalogue=cat, mo2=mo2, profile_dir=prof), mods, entries)

    def test_purple_quarantine_only_safe_culprits_then_rescan(self):
        r = rng('C40p')
        for i in range(60):
            with _td() as d, _st(self, i):
                ctx, mods, entries = self.world(d, r)
                culprits = r.sample(sorted(mods), r.randint(1, min(3, len(mods))))
                gate = r.choice(('FAIL', 'FAIL', 'FAIL', 'PASS'))
                rep = {'purple_gate': gate, 'rows': [{'severity': 'PURPLE', 'mod': m} for m in culprits] + [{'severity': 'DEGRADED', 'mod': 'Other'}]}
                with po(modops, 'write_profile') as wp, po(modops, 'run_texture_qa', {'rescan': i}) as rq_m, _qout():
                    got = modops._auto_quarantine_purple(ctx, entries, rep, ['T'])
                safe_set = {m for m in culprits if mods[m][0] == 'safe_addon'}
                safe = gate == 'FAIL' and bool(safe_set)
                q = rjson(ctx.profile_dir / 'modops-quarantine.json') if safe else {}
                ae((got, wp.call_count, rq_m.call_count, getattr(ctx, '_go_disable', set()), set(q)),
                   ({'rescan': i}, 1, 1, safe_set, safe_set) if safe else (rep, 0, 0, set(), set()))

    def test_crash_dll_needs_two_fresh_strikes_on_a_safe_unique_culprit(self):
        r = rng('C40c')
        for i in range(40):
            with _td() as d:
                ctx, mods, entries = self.world(d, r)
                strikes = {}
                for j in range(8):
                    m, stale, sysdll = r.choice(sorted(mods)), r.random() < 0.3, r.random() < 0.15
                    dx = {'faulting': ('C:\\Windows\\System32\\ntdll.dll' if sysdll else f'D:\\mods\\{m}\\SKSE\\Plugins\\{mods[m][1].upper()}') + '+0x1A2B',
                          'stack_dlls': ['KERNELBASE.dll'], 'stale': stale}
                    with _qout():
                        got = ad.auto_quarantine_crash_dll(ctx, dx, entries)
                    counts = not stale and not sysdll and mods[m][0] in ('safe_addon', 'has_add_on')
                    if counts:
                        strikes[m] = strikes.get(m, 0) + 1
                    with _st(self, i, j=j, kind=mods[m][0]):
                        ae(m if counts and strikes[m] >= 2 else None, got)

class C41DisplayStandbyWakeAndC1RelaunchPolarity(TC):

    def test_wake_sends_one_input_only_below_throttle_and_never_raises(self):
        r = rng('C41w')
        for i in range(150):
            hz = r.choice((None, 0, -5.0, float('nan'), '60', r.uniform(0.5, 44.9), r.uniform(45, 240), 45.0, 30, RuntimeError('dwm')))
            boom, sent, slept = r.random() < 0.25, [], []
            hz_fn = lambda n, hz=hz: _err(hz) if isinstance(hz, Exception) else hz
            send = lambda boom=boom: (sent.append(1), _err(OSError('lease')) if boom else None)
            out = wq.wake_display_if_standby(hz_fn, send, sleep=slept.append)
            low = type(hz) in (int, float) and 0 < hz < wq.DWM_THROTTLE_HZ
            with _st(self, i, hz=hz, boom=boom):
                ae((len(sent), slept, out['woken'], 'error' in out), (int(low), [0.25] if low and not boom else [], low and not boom, low and boom))

    def test_already_running_relaunches_at_most_once_and_only_when_idle_is_truthy(self):
        r = rng('C41c')
        for i in range(150):
            first = {'status': r.choice(('FAIL', 'UNVERIFIED')),
                     'reason': r.choice(('SKYRIM_ALREADY_RUNNING', 'SKYRIM_ALREADY_RUNNING', 'WORLD_TIMEOUT', None))}
            second = {'status': 'FAIL', 'reason': 'SECOND_' + word(r)}
            idle_v = r.choice(_jl('[{},false,null,0,{"idle":true},true,{"waited":3}]'))
            idles, runs = [], [first, second, {'status': 'FAIL', 'reason': 'THIRD'}]
            got = c1._trial('P', 'fg-off', {'name': 'P'}, lambda: runs.pop(0), _no, 0, idle=lambda: idles.append(1) or idle_v)
            busy = first['reason'] == 'SKYRIM_ALREADY_RUNNING'
            retry = busy and bool(idle_v)
            with _st(self, i, first=first, idle=idle_v):
                ae((len(runs), len(idles), got['reason']), (2 - retry, 1 + busy, (second if retry else first)['reason'] or 'C1_NOT_RUN'))

class C42SkseJsonPlaceholderAndSupersededSourceExclusion(TC):
    REL = 'skse/plugins/swiftpotionng_translation.json'

    def test_swiftpotion_json_registered_and_placeholders_survive(self):
        ain(self.REL, rjson(ROOT / 'config/cht-skse-ui.json')['files'])
        entries = rjson(ROOT / 'config/cht-dictionary.json')['entries']
        en = {f'k{i}': f'You have no {{}} {w}' for i, w in enumerate(('potions', 'poisons', 'effect potions'))}
        data, changed = tr.fill_skse_ui(json.dumps(en).encode('utf-8'), self.REL, entries)
        out = json.loads(data.decode('utf-8-sig'))
        for k, s in en.items():
            with self.subTest(s=s):
                ae((entries[s], 1, None), (out[k], out[k].count('{}'), tr.batch_problems(s, out[k])))
        ae(3, len(changed))

    def test_stale_titles_rejected_and_mirrors_rank_before_click_rows(self):
        r = rng('C42')
        tags = _jl('["(Superseded)","( superceded )","OBSOLETE","Deprecated","","Supersede","deprecation","(superseded by v2"]')
        for i in range(120):
            tag = r.choice(tags)
            name = f'Mod{word(r, 8, string.digits)} {tag} {word(r, 4, string.digits)}'
            stale = tag in tags[:4]
            files = [{'name': name, 'category': 'MAIN', 'fileId': 9, 'version': '2'}, _jl('{"name":"Core","category":"MAIN","fileId":3,"version":"1"}')]
            with _st(self, i, name=name):
                ae((stale, stale), (bool(src._STALE.search(name)), src._pick_main(files)['fileId'] == 3))
        ranked = next(n for n in ast.walk(ast.parse(inspect.getsource(src.curate_tier_batch)))
                      if isinstance(n, ast.Assign) and getattr(n.targets[0], 'id', '') == 'ranked')
        ae("(m not in mir_ids and m not in dl_idx['by_mod'], pool[str(m)]['rank'], m)",
           ast.unparse(next(k.value for k in ranked.value.body.keywords if k.arg == 'key').body))

class Wave22GraphicsPerfTrpClickAndVfsGuardProperties(TC):

    def perf(self, avg, median, p1, max_ms, fg=None, delta=500):
        ft = {'frames': 5000, 'seconds': 60, 'avg_fps': avg, 'median_fps': median, 'p1_low_fps': p1, 'max_frame_ms': max_ms}
        mon = _ns(baseline_mib=2000, peak_mib=2000 + delta, samples=3)
        return (ft, cq.evaluate_perf(ft, mon, frame_generation=fg), cq.evaluate_vista_perf(ft, {'ok': True, 'vista_locked': True}, frame_generation=fg))

    def demote(self, ft, reason, fg=None, perf=None):
        cfg = c1.load_config()
        names = [p['name'] for p in cfg['presets']]
        with _td() as d:
            c1.write_json(Path(d) / 'modops-c1.json', {'winner': {'name': names[0]}, 'presets': []})
            got = c1.demote(d, {'reason': reason, 'perf': perf or {'frame_time': ft, 'frame_generation': fg}}, _no, cfg)
        return got and (got['from'], got['to']) == (names[0], names[1])

    def test_perf_spike_exemption_and_c1_demote_positive_and_counterexamples(self):
        r = random.Random(20261220)
        cases = [tuple(x) for x in _jl('[[89.33,93.12,20.66,954.11],[52.3,53.45,27.92,51.07]]')] + [
            ((a := r.uniform(30.5, 150)), max(30.0, a * r.uniform(0.95, 1.2)), r.uniform(5, 29.9), r.uniform(101, 1000)) for _ in range(40)]
        for i, case in enumerate(cases):
            ft, perf, vista = self.perf(*case)
            with self.subTest(i=i, case=case):
                at(('PASS', True, 'PASS', True) == (perf['status'], perf.get('spike_exempted'), vista['status'], vista.get('spike_exempted'))
                   and self.demote(ft, 'PERF_P1_LOW_FPS_BELOW_30') is None)
        fg_floor = cq.perf_floors(True)[0]
        for case, fg, reason in (((45.0, 0.0, 25.0, 40.0), None, 'PERF_MEDIAN_FPS_BELOW_30'),
                                 ((45.0, fg_floor - 5, 25.0, 40.0), True, f'PERF_MEDIAN_FPS_BELOW_{int(fg_floor)}'),
                                 ((30.0, 35.0, 19.0, 40.0), None, 'PERF_P1_LOW_FPS_BELOW_30'),
                                 ((28.5, 31.5, 24.0, 45.0), None, 'PERF_P1_LOW_FPS_BELOW_30')):
            ft, perf, vista = self.perf(*case, fg=fg)
            with self.subTest(case=case, fg=fg):
                at(('FAIL', reason, 'FAIL') == (perf['status'], perf['reason'], vista['status']) and self.demote(ft, reason, fg))
        ft, perf, _ = self.perf(fg_floor + 15, fg_floor + 15, fg_floor + 10, 40.0, fg=True)
        ae(('PASS', None), (perf['status'], self.demote(ft, 'PERF_P1_LOW_FPS_BELOW_30', True)))
        ft = _jl('{"frames":2000,"seconds":35.0,"avg_fps":65.0,"median_fps":70.0,"p1_low_fps":20.0,"max_frame_ms":60.0}')
        for act in _jl('[{"frames":300,"avg_fps":25.0,"median_fps":25.0},{"frames":300,"avg_fps":27.0,"median_fps":32.0}]'):
            perf = cq.evaluate_perf(ft, _ns(baseline_mib=2000, peak_mib=2500, samples=3), active=act)
            with self.subTest(active=act):
                at(('FAIL', act['avg_fps'], min(70.0, act['median_fps'])) == (perf['status'], perf.get('avg_fps_gated'), perf.get('median_fps_gated'))
                   and self.demote(ft, perf['reason'], perf=perf))
        _ck(self.perf(120, 120, 100, 20, delta=28000)[1], 'status reason', '["FAIL","PERF_VRAM_DELTA_ABOVE_27GB"]')

    def trp(self, gpu='NVIDIA GeForce RTX 5090', hz=240, lang=True, dry=True):
        (t := _tune.TuneSmoke('test_ngio_ied_oar_and_quickloot_files')).setUp()
        self.addCleanup(t.doCleanups)
        t.add_mod('TRP', {'TheosRenderPipeline.dll': b'fixture', 'TheosRenderPipeline.ini': '[FrameGeneration]\nEnabled=false\n',
            'TheosRenderPipeline.User.ini': '[Overlay]\nLanguage=en\n', **({'TheosRenderPipeline/Lang/zh-TW.ini': ''} if lang else {})})
        hw = dict(t.hardware, gpu=gpu, refresh_hz=hz)
        modops.write_json(t.ctx.profile_dir / 'modops-hardware-report.json', {'gpu': {'vram_bytes': 32607 << 20}})
        wjson(t.cs, {'Version': '2-0-6-0', **rjson(t.cs)})
        res = st.tune(t.ctx, dry_run=dry, hardware=hw)
        got = lambda sfx: {(s['section'], s['key']): s['new'] for f in res['files'] if f['path'].endswith(sfx) for s in f['settings']}
        return (t, hw, res, got('TheosRenderPipeline.ini'), got('TheosRenderPipeline.User.ini'), got('SettingsUser.json'))

    def test_trp_dlss5_neural_rendering_positive_and_counterexamples(self):
        t, hw, res, ini, user, _ = self.trp(dry=False)
        _ck(rjson(t.cs)['Upscaling'], 'frameGenerationMode reflexLowLatencyMode reflexLowLatencyBoost reflexUseMarkersToOptimize upscaleMethod qualityMode',
            '[0,false,false,false,3,0]')
        want = {tuple(k): v for k, v in _jl((
            '[[["FrameGeneration","Enabled"],"true"],[["SourceDLSSG","NeuralRenderingEnabled"],"true"],'
            '[["SourceDLSSG","ReflexMode"],"2"],[["Overlay","Language"],"zh-TW"],[["Hotkeys","ToggleOverlay"],"0x79"]]'
        ))}
        ae(want, {k: ini.get(k) for k in want})
        u_want = {k: v for k, v in want.items() if k[0] != 'FrameGeneration'}
        at(u_want == {k: user.get(k) for k in u_want} and ('FrameGeneration', 'Enabled') not in user
           and _pk(st.readback(t.ctx, hardware=hw), 'status differences') == ['PASS', []])
        _, _, res, ini, user, cs = self.trp(hz=100)
        ae(('false', 'true', '2', False), (ini['FrameGeneration', 'Enabled'], ini['SourceDLSSG', 'NeuralRenderingEnabled'],
            ini['SourceDLSSG', 'ReflexMode'], res['frame_generation']))
        ain(cs.get(('Upscaling', 'frameGenerationMode')), (0, '0', None))
        _, _, r144, i144, _, _ = self.trp(hz=144)
        at(('true', True) == (i144['FrameGeneration', 'Enabled'], r144['frame_generation']) and self.trp(hz=None)[2]['frame_generation'] is None)
        for gpu in ('AMD Radeon RX 7900 XTX', 'NVIDIA GeForce GTX 1080'):
            with self.subTest(gpu=gpu):
                g_ini, g_user = self.trp(gpu=gpu)[3:5]
                at(('false', False) == (g_ini.get(('FrameGeneration', 'Enabled')), ('SourceDLSSG', 'NeuralRenderingEnabled') in g_ini)
                   and ('FrameGeneration', 'Enabled') not in g_user)
        ae('en', self.trp(lang=False)[3]['Overlay', 'Language'])
        (t := _tune.TuneSmoke('test_ngio_ied_oar_and_quickloot_files')).setUp()
        self.addCleanup(t.doCleanups)
        st.tune(t.ctx, dry_run=False, hardware=dict(t.hardware, gpu='NVIDIA GeForce RTX 5090', refresh_hz=240))
        at(True is rjson(t.cs)['Upscaling']['reflexUseMarkersToOptimize'])

    def test_owner_click_html_positive_and_counterexamples(self):
        rows = lambda names: [{'name': n, 'kind': 'nexus', 'modid': 100 + i, 'fileid': 200 + i, 'archive': n + '.7z'} for i, n in enumerate(names)]
        with _td() as d:
            oc.write_owner_page((page := Path(d) / oc.OWNER_CLICK_PAGE), required=rows(['Alpha', 'Beta']))
            text = rtxt(page)
            for needle in ('.cards a:link,.cards a:visited{', 'dbw-owner-click-v2', 'Array.isArray', 'S[a.href]===1', 'S["#hide"]'):
                ain(needle, text)
            ae({(100, 200), (101, 201)}, {(e['modid'], e['fileid']) for e in add.pending_nexus_click_entries(page)})
            oc.write_owner_page(page, required=())
            at('<script' not in (empty := rtxt(page)).lower() and 'id="dbw-bar"' not in empty)
        evil = _jl('["<script>alert(1)</script>","\\"><a href=\\"javascript:x\\">","</script><script src=//e>","<img src=x onerror=alert(1)>"]')

        def render(names, caveats):
            plan = oc.owner_click_plan(required=rows(names))
            plan['needs_fomod_pin'], plan['url_only'] = ([{'name': c, 'modid': 1} for c in caveats] for _ in 'ab')
            return oc.render_owner_download_html(plan).lower()
        ok, bad = render([f'ok{i}' for i in range(len(evil))], ['ok'] * len(evil)), render(evil, evil)
        tags = lambda s: len(re.findall('<[^<>]*\\bhref="', s))
        ae(((1, tags(ok)), -1), ((bad.count('<script'), tags(bad)), oc._CLICK_JS.find('href="')))

    def test_archive_ext_magic_bytes_positive_and_counterexamples(self):
        z7, zip_ = b"7z\xbc\xaf'\x1crest", b'PK\x03\x04rest'
        cases = [('a1b2c3', z7, '.7z'), ('d4e5f6', zip_, '.zip'), ('0a9b8c', b'Rar!\x1a\x07rest', '.rar'), ('x.crdownload', zip_, ''),
                 ('.hidden', z7, ''), ('n.txt', zip_, ''), ('n.png', zip_, ''), ('img', b'\x89PNG\r\n\x1a\n', ''),
                 ('page', b'<!doctype html>', ''), ('empty', b'', '')]
        with _td() as d:
            for name, data, want in cases:
                with self.subTest(name=name):
                    ae(want, modops._archive_ext(put(Path(d) / name, data)))

    def test_progressive_size_defers_install_failures_and_fomod_locks_positive_and_counterexamples(self):
        single = [modops.ModopsError('a.zip: duplicate archive path'),
                  modops.FomodEscalation(_jl('{"step":"S1","group_name":"G","candidates":[]}')),
                  modops.FomodEscalation(_jl('{"step":"Color Mismatch","group_name":"G","candidates":[]}')),
                  modops.ModopsError('archive path case alias or file/directory collision'),
                  modops.ModopsError('Chooser: unrelated install failure'), zipfile.BadZipFile('bad magic')]
        hard = [modops.ModopsError(m) for m in ('a.zip: SHA256 mismatch', 'MD5 mismatch',
                '7-Zip: There is not enough space on the disk', 'Access is denied')] + [modops.DesktopLeaseError('lost')]
        for exc in single + hard:
            with self.subTest(exc=str(exc)):
                at((exc in single) is modops.deferrable_install_error(exc))
        rules = rjson(ROOT / 'config/modops-rules.json')['fomod_locks']
        for key in _jl((
            '["153681:731914","73348:533426","40257:159813","86990:369994","51346:544240","4752:9860",'
            '"23026:80502","38760:152629","87955:406311","42033:169701","68069:285646","132984:615039"]'
        )):
            for step, lock in rules[key].items():
                with self.subTest(key=key, step=step):
                    self.assertRegex(lock['candidates_sha256'], '^[0-9a-f]{64}$')
                    at(lock['choice'] and len(set(lock['choice'])) == len(lock['choice']))
        slots = rjson(ROOT / 'config/renewal-slots.json')
        at('\\bMantella\\b' in slots['exclude_patterns'] and {'98631', '113445'} <= set(slots['blocked_modids']))
        pat = re.compile('\\bMantella\\b', re.I)
        cat = rjson(ROOT / 'config/modlist-catalog.json')['entries']
        at([] == [e['name'] for e in cat if e.get('enabled', True) and pat.search(e['name'])]
           and pat.search('Mantella - Bring NPCs to Life') and not pat.search('Mantellan Crux') and not pat.search('Amantella'))

    def test_orphan_rdo_settings_loader_blocked_and_4k_fomod_locks(self):
        loader = 'Relationship Dialogue Overhaul - Update and MCM - Legacy Settings Loader'
        update = 'Relationship Dialogue Overhaul - Update and MCM'

        def guard(names):
            with _td() as d:
                for n in names:
                    put(Path(d) / 'mods' / n / 'Scripts/rdo_mcmconfig.pex', b'x')
                return sort.vfs_ui_map_guard(d, names)[1]
        at(({loader: 'ORPHAN_SETTINGS_LOADER'}, {}) == (guard([loader, 'RDO Final']), guard([loader, update, 'RDO Final']))
           and '57212' in rjson(ROOT / 'config/renewal-slots.json')['blocked_modids'])
        locks = rjson(ROOT / 'config/modops-rules.json')['fomod_locks']
        ae((['Dark'], ['INSTALL EVERYTHING'], 4), (locks['8429:21072']['Rock Color/Rock Color']['choice'],
            locks['58801:246028']['well?/WELL?']['choice'], len(locks['84607:714287'])))

    def test_vfs_guard_standalone_tools_and_obsolete_downscale_positive_and_counterexamples(self):
        tex = {'textures/x.dds': b'x'}

        def guard(mods):
            with _td() as d:
                for name, files in mods.items():
                    for rel, data in files.items():
                        put(Path(d) / 'mods' / name / rel, data)
                return sort.vfs_ui_map_guard(d, list(mods))[1]
        tools = {k: {v: b'x'} for k, v in _jl(
            '{"BethINI":"BethINI.exe","SSEEdit":"SSEEdit.exe","SSE NIF Optimizer":"SSE NIF Optimizer.exe","SSE CreationKit Fixes":"FaceFXWrapper.exe"}'
        ).items()}
        kept = {k: {f: b'x' for f in fs} for k, fs in _jl(
            '{"Tool Esp":["BethINI.exe","Helper.esp"],"Tool Dll":["BethINI.exe","SKSE/Plugins/foo.dll"],'
            '"Tool Bsa":["BethINI.exe","Pack.bsa"],"ModOps - Generated":["BethINI.exe"]}'
        ).items()}
        old = _jl((
            '["Skyrim 2019","Skyrim 202X Downscale","Skyrim HD SE","Tamriel Retextured - HD Texture Pack",'
            '"Iconic\'s Real Hay (Legacy)","Optimized SSE Textures -FPS BOOST-"]'
        ))
        for modern in ('Skyrim 202X by Pfuscher', "Tomato's Complex Parallax Material Landscapes AIO"):
            with self.subTest(modern=modern):
                off = guard({**tools, **kept, modern: tex, **{n: tex for n in old}})
                ae({**dict.fromkeys(tools, 'STANDALONE_TOOL_MOD'), **dict.fromkeys(old, 'OBSOLETE_DOWNSCALE_PACK')}, off)
        ae({}, guard({'Skyrim 2019': tex, 'Skyrim HD SE': tex}))
        legacy = {'PBR Landscapes (Legacy)': tex, 'Skyrim HD SE': tex}
        ae(({}, dict.fromkeys(legacy, 'OBSOLETE_DOWNSCALE_PACK')),
           (guard(legacy), guard({**legacy, "Tomato's Complex Parallax Material Landscapes AIO": tex})))

NIF = lambda *tex: b'BSShaderTextureSet\x00' + b''.join(len(t).to_bytes(4, 'little') + t.encode() for t in tex)
LANG = 'Please select a language.'
STEPS = (('日本語', 'English'), ('Default', 'No Low beams'))

def fomod_tree(d):
    root = Path(d) / 'x'
    for o in (o for opts in STEPS for o in opts):
        put(root / o / f'{o}.txt', o)
    opt = '<plugin name="{0}"><files><folder source="{0}"/></files><typeDescriptor><type name="Optional"/></typeDescriptor></plugin>'
    grp = lambda opts: f'<group name="{LANG}" type="SelectExactlyOne"><plugins>{"".join(opt.format(o) for o in opts)}</plugins></group>'
    steps = ''.join(f'<installStep name=""><optionalFileGroups>{grp(o)}</optionalFileGroups></installStep>' for o in STEPS)
    put(root / 'fomod/ModuleConfig.xml', f'<config><installSteps order="Explicit">{steps}</installSteps></config>')
    return root

def fomod_locks(picks):
    sha = modops.fomod_candidates_sha256
    return {f'{i}:/{LANG}': {'candidates_sha256': sha(o), 'choice': [c]} for i, (o, c) in enumerate(zip(STEPS, picks))}

def fomod_run(d, rules, decide=None, entry=None):
    md((tgt := Path(d) / f't{len(os.listdir(d))}'))
    return modops._assemble_decided(fomod_tree(tempfile.mkdtemp(dir=d)), tgt, rules,
                                    entry or _jl('{"name":"Lang","modid":1,"fileid":2,"tier":2000}'), decide)

def culprit_world(r, n):
    names = sorted({f'Mod{word(r, 5)}' for _ in range(n)})
    return (names, {f'd{i}.dll': m for i, m in enumerate(names)},
            {'faulting_module': 'd0.dll+0x1' if names else ''}, [f'd{i}.dll' for i in range(1, len(names))])

class Wave7AgiPropertyRegressions(FakeMO2, TC):

    def test_prop_texture_qa_disabled_modlist_exclusion_and_purple_quarantine(self):
        r, mods, prof = rng('W7tex'), self.mo2 / 'mods', md(self.ctx.profile_dir)
        for i in range(20):
            shutil.rmtree(mods)
            state = {f'M{j}{word(r, 3)}': r.choice('++-') for j in range(r.randint(2, 6))}
            for m in state:
                put(mods / m / 'meshes/shared.nif', NIF(f'textures\\x\\{m}.dds'))
                put(mods / m / f'meshes/{m}.nif', NIF(f'textures\\x\\{m}.dds'))
            put(prof / 'modlist.txt', ''.join(f'{s}{m}\n' for m, s in state.items()))
            rep = vfs.texture_qa(self.ctx, [self.entry(m) for m in state], cache_path=self.base / 'c.json')
            with _st(self, i, state=state):
                ae({m for m, s in state.items() if s == '+'}, {x['mod'] for x in rep['rows']})
        shutil.rmtree(mods)
        names = ['Good A', 'NOTWL Rock Replacer', 'Good B']
        for m in names:
            put(mods / m / f'meshes/{m}.nif', NIF(f'textures\\x\\{m}.dds'))
            if m != names[1]:
                put(mods / m / f'textures/x/{m}.dds', b'DDS ')
        self.catalog((entries := [self.entry(m) for m in names]))
        put(prof / 'modlist.txt', ''.join(f'+{m}\n' for m in names))
        with _qout(), po(modops, 'run_texture_qa', wraps=modops.run_texture_qa) as rq_m:
            got = modops._auto_quarantine_purple(self.ctx, entries, (first := modops.run_texture_qa(self.ctx, entries)), ['T'])
        ae(('FAIL', 'PASS', ['T', names[1]]), (first['purple_gate'], got['purple_gate'], rq_m.call_args.kwargs['changed_mods']))
        at(f'-{names[1]}' in rtxt(prof / 'modlist.txt').splitlines() and names[1] in rjson(prof / 'modops-quarantine.json'))

    def test_prop_requirements_memoized_index_and_scan_files_scandir_oracle(self):
        import modops_conflicts as cf, modops_size as sz
        r, gm = rng('W7req'), ('skyrim.esm', 'Update.esm', 'DAWNGUARD.ESM', 'x.esm')
        for i in range(25):
            with _td() as d, _st(self, i):
                ctx = _ns(profile_dir=Path(d), mo2=Path(d), game=Path(d), rules=_jl('{"keep_disabled":[{"mod_glob":"*off*"}]}'))
                md(Path(d) / 'Data')
                masters = {m.casefold() for m in gm[:3] if r.random() < 0.5 and put(Path(d) / 'Data' / m.casefold())}
                rows = [{'name': f"{r.choice(('Mod', 'Off'))}{j}", 'tier': r.choice((1000, 1500, 2000)), 'enabled': r.random() < 0.8,
                         'keep_disabled': r.random() < 0.1} for j in range(8)]
                rec = lambda e: Path(d) / 'mods' / e['name'] / '.modops-install.json'
                q = {e['name']: r.choice((shared.hash_file(put(rec(e), e['name'])), '0' * 64)) for e in rows if r.random() < 0.4}
                wjson(Path(d) / 'modops-quarantine.json', q)
                held = lambda e: q.get(e['name']) == (rec(e).is_file() and shared.hash_file(rec(e)))
                want = lambda e: ('keep_disabled' if e['keep_disabled'] else 'quarantined by startup isolation' if held(e)
                                  else 'above selected size' if e['tier'] > 1500 else 'disabled' if not e['enabled']
                                  else 'keep_disabled by policy' if 'Off' in e['name'] else None)
                memo = {}
                ae([want(e) for e in rows] * 2, [rq._eligible(e, 1500, ctx, _memo=m) for m in (memo, None) for e in rows])
                ae([m.casefold() in masters for m in gm] * 2, [rq._game_master_present(ctx, m, _memo=k) for k in (memo, None) for m in gm])
                mods, order, seen = Path(d) / 'tree', [f'T{j}' for j in range(r.randint(1, 5))], {}
                for m in order:
                    for _ in range(r.randint(0, 6)):
                        put(mods / m / r.choice(('', 'a/', 'A/b/')) / r.choice(('x.dds', 'y.NIF', 'z.esp', '.modops-install.json')))
                    for rel in sorted(p.relative_to(mods / m).as_posix() for p in (mods / m).rglob('*') if p.is_file()):
                        if rel != '.modops-install.json':
                            seen.setdefault(rel.casefold(), []).append((m, rel))
                oracle = [{'file': o[-1][1], 'winner': w[-1], 'losers': w[:-1], 'expected_winner': None, 'unexpected': False}
                          for _, o in sorted(seen.items()) if len((w := list(dict.fromkeys(n for n, _ in o)))) > 1]
                ae(oracle, cf.scan_files(mods, order))
        rq._MASTERS_CACHE.clear()
        try:
            with _td() as d:
                p, ns = Path(d) / 'p.esp', time.time_ns() - 10 ** 11
                for i, ms in enumerate(_jl('[["A.esm"],["A.esm","Bb.esm"],["Ab.esm","C.esm"],["Ac.esm","D.esm"]]')):
                    put(p, plugin_bytes([], masters=ms))
                    os.utime(p, ns=(ns + i * 1000, ns + i * 1000))
                    ae((ms, ms), (rq._verified_masters(p), rq._verified_masters(p)))
                put(p, b'TES3' + b'\x00' * 40)
                for _ in range(2):
                    self.assertRaises(ValueError, rq._verified_masters, p)
                ae(4, len(rq._MASTERS_CACHE))
        finally:
            rq._MASTERS_CACHE.clear()
        with _td() as d:
            p, fixed_ns = Path(d) / 'f.esp', 1700000000000000000
            for fid in (4095, 4096):
                put(p, plugin_bytes([group('WEAP', record('WEAP', fid, [sub('EDID', b'W\x00')]))]))
                os.utime(p, ns=(fixed_ns, fixed_ns))
                ae([fid], st.scan_formids(p)['new_ids'])
            saved = sz._tier_memo()
            try:
                ae([4096], st.scan_formids(p)['new_ids'])
            finally:
                sz._tier_memo(saved)

    def test_prop_step_indexed_duplicate_group_fomod_locks_and_decider_retry(self):
        locks = rjson(ROOT / 'config/modops-rules.json')['fomod_locks']
        for key in ('109619:467705', '17083:61173'):
            picks = [c for v in locks[key].values() for c in v['choice']]
            shas = [v['candidates_sha256'] for v in locks[key].values()]
            at(len(picks) == len(set(picks)) and all(re.fullmatch('[0-9a-f]{64}', h) for h in shas), key)
        ae({f'1:/{LANG}', f'2:/{LANG}'}, set(locks['109619:467705']))
        with _td() as d, _env({'MODOPS_NO_MODEL_CONFIG': '0'}), _qout():
            rules, cur = {'fomod_locks': {'1:2': fomod_locks(('English', 'Default'))}}, modops.install_rule_inputs_current
            ans = fomod_run(d, rules)
            exp = modops.install_rule_inputs(rules, _jl('{"name":"Lang","modid":1,"fileid":2}'))
            slash = {'fomod_locks': {'0:Patches (1/2)/Lighting': {'candidates_sha256': 'a' * 64, 'choice': ['Lux']}}}
            ae([f'{LANG} / English', f'{LANG} / Default'], ans)
            at(cur({'install_rule_inputs': {}, 'fomod': ans}, exp) and not cur({'install_rule_inputs': {}, 'fomod': ans[::-1]}, exp)
               and cur(_jl('{"install_rule_inputs":{},"fomod":["1: Textures / 4K"]}'),
                       {'fomod_locks': {'1: Textures': {'candidates_sha256': '0' * 64, 'choice': ['4K']}}})
               and cur(_jl('{"install_rule_inputs":{},"fomod":["Lighting / Lux"]}'), slash)
               and not cur(_jl('{"install_rule_inputs":{},"fomod":["Lighting / ELFX"]}'), slash))
            for k in range(2):
                af(cur({'install_rule_inputs': {}, 'fomod': [a if j != k else f'{LANG} / 日本語' for j, a in enumerate(ans)]}, exp))
            asked = []
            ae((ans, [0, 1]), (fomod_run(d, {}, lambda e, p: asked.append(p['step_idx']) or [STEPS[p['step_idx']][1 - p['step_idx']]]), asked))
            for bad in (lambda e, p: None, lambda e, p: ['Klingon'], lambda e, p: [c['name'] for c in p['candidates']], lambda e, p: 1 / 0):
                self.assertRaises(modops.FomodEscalation, fomod_run, d, {}, bad)
            verified = _jl('{"name":"Lang","modid":1,"fileid":2,"tier":1500}')
            self.assertRaises(modops.FomodEscalation, fomod_run, d, {}, lambda e, p: ['English'], verified)
            with mock.patch('modops_size.VERIFIED_MAX', 500):
                self.assertRaises(modops.FomodEscalation, fomod_run, d, {}, lambda e, p: ['English'], {**verified, 'tier': 0})

    def test_prop_female_horse_mount_oar_leak_and_quest_vmad_pex_audit(self):
        r = rng('W7anim')
        LEAK = _jl((
            '[{"horse/mt_ride.hkx":""},'
            '{"character/animations/OpenAnimationReplacer/S/config.json":"{\\"conditions\\":[]}",'
            '"character/animations/OpenAnimationReplacer/S/a.hkx":""},'
            '{"character/animations/OpenAnimationReplacer/S/config.json":'
            '"{\\"name\\":\\"Catwalk Preset\\",\\"conditions\\":[],\\"conditionPresets\\":[]}",'
            '"character/animations/OpenAnimationReplacer/S/a.hkx":""},'
            '{"character/animations/DynamicAnimationReplacer/_CustomConditions/8/_conditions.txt":"IsFemale()",'
            '"character/animations/DynamicAnimationReplacer/_CustomConditions/8/a.hkx":"",'
            '"character/animations/DynamicAnimationReplacer/_CustomConditions/9/_conditions.txt":"IsRidingMount()",'
            '"character/animations/DynamicAnimationReplacer/_CustomConditions/9/a.hkx":""}]'
        ))
        SAFE = _jl((
            '[{"character/animations/OpenAnimationReplacer/S/config.json":"{\\"conditions\\":[{\\"condition\\":\\"IsFemale\\"}]}",'
            '"character/animations/OpenAnimationReplacer/S/a.hkx":""},'
            '{"character/animations/OpenAnimationReplacer/S/config.json":"{\\"conditionPresets\\":[{\\"name\\":\\"Fem\\"}]}",'
            '"character/animations/OpenAnimationReplacer/S/a.hkx":""},'
            '{"character/animations/OpenAnimationReplacer/S/config.json":'
            '"{\\"conditions\\":[{\\"condition\\":\\"PRESET\\",\\"Preset\\":\\"Fem\\"}]}",'
            '"character/animations/OpenAnimationReplacer/S/a.hkx":""},'
            '{"character/animations/female/a.hkx":"","character/animations/male/a.hkx":""},'
            '{"character/animations/DynamicAnimationReplacer/_CustomConditions/9/_conditions.txt":"IsFemale()",'
            '"character/animations/DynamicAnimationReplacer/_CustomConditions/9/a.hkx":""}]'
        ))
        kinds = [('leak', f) for f in LEAK] + [('safe', f) for f in SAFE] + [('Unisex', LEAK[0]), ('Male', LEAK[1])]
        for i in range(20):
            with _td() as d:
                plan = {f"{r.choice(('Female', 'Girly', 'Princess Horse Riding'))} {k} {j}{word(r, 3)}": (k, f)
                        for j in range(r.randint(1, 6)) for k, f in [r.choice(kinds)]}
                for n, (_, files) in plan.items():
                    for rel, text in files.items():
                        put(Path(d) / 'mods' / n / 'meshes/actors' / rel, text)
                with _st(self, i, plan=list(plan)):
                    ae({n: 'FEMALE_ANIM_SHARED_LEAK' for n, (k, _) in plan.items() if k == 'leak'}, sort.vfs_ui_map_guard(d, list(plan))[1])
        vmad_b = lambda *ns: _sp('<hhH', 5, 2, len(ns)) + b''.join(_sp('<H', len(n)) + n.encode() + b'\x00\x00\x00' for n in ns)
        magic = {'loose': b'\xfaW\xc0\xde', 'loose_be': b'\xde\xc0W\xfa', 'corrupt': b'BAD!'}
        for i in range(12):
            with _td() as d, _st(self, i):
                ctx, mod = _ctx(d), Path(d) / 'mods/Q'
                scripts = [f'qf_{word(r, 5, string.ascii_lowercase)}_{k}' for k in range(r.randint(1, 4))]
                deleted = r.random() < 0.2
                ae(scripts, ad.vmad_script_names(vmad_b(*scripts)))
                fate = {s: r.choice(('loose', 'loose_be', 'bsa', 'missing', 'corrupt')) for s in scripts}
                for s, f in fate.items():
                    if f in magic:
                        put(mod / f'scripts/{s}.pex', magic[f] + b'\x00' * 8)
                put(mod / 'Q.bsa', bsa_file({f'scripts/{s}.pex': magic['loose'] for s, f in fate.items() if f == 'bsa'} or {'scripts/none.pex': b'x'}))
                put(mod / 'Q.esp', plugin_bytes([group('QUST', record('QUST', 2048, [sub('VMAD', vmad_b(*scripts))], 32 if deleted else 0))]))
                put(ctx.profile_dir / 'modlist.txt', '+Q\n')
                put(ctx.profile_dir / 'plugins.txt', '*Q.esp\n')
                rep = audit.quest_script_audit(ctx)
                missing = sorted(s for s, f in fate.items() if f == 'missing')
                want = 'FAIL' if deleted or 'corrupt' in fate.values() else 'WARN' if missing else 'PASS'
                _ck(rep, 'status quests_checked missing_pex', [want, 1, missing])
                if not i:
                    sk = 'meshes/actors/character/character assets/skeleton'
                    put(mod / 'S.bsa', bsa_file({f'{sk}.nif': b'n', f'{sk}_female.nif': b'n'}))
                    put(ctx.profile_dir / 'modops-vfs-guard.json', '{"ok": false}')
                    with _env({'MODOPS_NO_MODEL_CONFIG': '1'}):
                        dims = audit.holistic_qa(ctx)['dimensions']
                        empty = audit.holistic_qa(_ns(profile_dir=Path(d) / 'empty', mo2=Path(d), game=None))['dimensions']
                    ae((9, 'FAIL', 'PASS', 'UNKNOWN'), (len(dims), dims['patches']['status'], dims['characters']['status'], empty['characters']['status']))

    def test_prop_hostlock_llm_names_eviction_and_ambiguous_culprit_arbitration(self):
        import modops_hostlock as hl
        r, pool = rng('W7llm'), sorted(hl.LLM_NAMES) + ['SkyrimSE', 'ModOrganizer', 'explorer']
        for i in range(40):
            mixed = lambda n: ''.join(c.upper() if r.random() < 0.5 else c for c in n) + r.choice(('', '.exe', '.EXE'))
            rows = [(mixed(n), r.randint(1, 99999), n in hl.LLM_NAMES) for n in r.choices(pool, k=r.randint(0, 9))]
            text = ''.join(f'"{n}","{p}","Console","1","1,024 K"\n' for n, p, _ in rows)
            with _st(self, i):
                ae([p for _, p, llm in rows if llm], hl.llm_pids_from_tasklist(text))
        with po(ad, '_active_plugin_names', []):
            for i in range(40):
                names, prov, tri, dlg = culprit_world(r, r.randint(2, 5))
                k, conf, how = r.randrange(len(names)), r.choice((0.75, 0.9, 0.5, 0.74)), r.choice(('ok', 'none', 'other'))
                ans = None if how == 'none' or conf < 0.75 else {'choice': names[k] if how == 'ok' else 'Ambiguous or core engine fault',
                                                                 'confidence': conf, 'by': 'm'}
                with po(ad, '_providers', prov), po(systemone, 'ask', ans):
                    got = ad.select_evidence_culprit(None, tri, dialog_dlls=dlg)
                win = how == 'ok' and conf >= 0.75 and len(names) > 1
                with _st(self, i):
                    ae((names[k] if win else 'unknown', win), (got, 'decision_arbitrated' in tri))

class AblationFailureModeRegressions(TC):

    def test_scalar_requires_and_locked_launcher_root(self):
        lux = _jl('[{"name":"Lux"},{"name":"Lux Patch","requires":"Lux","patch_for":"Lux"}]')
        ae((lux, [lux[0]]), (rq.curated_only(_ns(lang='zh'), lux),
                             rq.curated_only(_ns(lang='zh'), [lux[0], {'name': 'Orphan', 'requires': 'Missing'}])))
        with po(Path, 'is_file', True), po(Path, 'is_symlink', se=PermissionError('locked')):
            ae([], models.discover_launchers(roots=[Path(tempfile.gettempdir()) / 'locked']))

    def test_resolve_nexus_rate_limit_failover_cache_keep_and_personal_archive_skip(self):
        self.addCleanup(shutil.rmtree, (tmp := Path(tempfile.mkdtemp())), True)
        dl, br = md(tmp / 'dl'), md(tmp / 'browser')
        ctx = _ns(downloads=dl, download_cache=None, mo2=tmp / 'mo2')
        row = lambda mid, fid, arc: {'name': f'M{mid}-{fid}', 'kind': 'nexus', 'modid': mid, 'fileid': fid, 'archive': arc}
        cache = lambda: rjson(dl / '.modops-nexus-cache.json')
        rn = lambda rs, **k: modops.resolve_nexus(ctx, rs, wait_seconds=k.pop('w', 0), write_page=False, **k)
        limited = po(modops, 'nexus_hash_batch', se=modops.ModopsError('Nexus metadata API rate limited after bounded retries'))
        env, z7 = _env({'MODOPS_BROWSER_DOWNLOADS': str(br)}), lambda s: b"7z\xbc\xaf'\x1c " + s
        a = put(br / 'a.7z', z7(b'alpha'))
        sec, digest = nx.SecretBuffer(bytearray(b'k' * 20)), modops.md5(a)
        with env, limited, po(nx, 'premium_files', []), po(nx, 'read_credential', sec), po(nx, 'md5_search', _jl('[{"modId":5,"fileId":6}]')) as ms:
            ae({'M5-6': dl / 'a.7z'}, rn([row(5, 6, 'a.7z')]))
        ae(((digest, bytes(20), False), _jl('[[{"modId":5,"fileId":6}]]')),
           ((ms.call_args.args[0], bytes(sec._buf), a.exists()), [v['matches'] for v in cache().values()]))
        with env, po(modops, 'nexus_hash_batch', se=AssertionError('API')), po(nx, 'md5_search', se=AssertionError('API')):
            ae({'M5-6': dl / 'a.7z'}, rn([row(5, 6, 'a.7z')]))
        b = put(dl / 'b.7z', z7(b'beta'))
        with env, limited, po(nx, 'read_credential', None):
            with self.assertRaisesRegex(modops.ModopsError, 'waiting for 1 manually clicked Nexus downloads'):
                rn([row(7, 8, 'b.7z')])
            ae((True, {'md5': modops.md5(b), 'matches': None}), (b.exists(), cache()[next(k for k in cache() if k.startswith(str(b)))]))
            with po(modops.time, 'sleep'), self.assertRaisesRegex(modops.ModopsError, 'waiting for 1 manually'):
                rn([row(7, 8, 'b.7z')], w=0.1)
        b.unlink()
        ext = put(br / 'ext.7z', z7(b'ext'))
        keep = f'{ext}|{(s := ext.stat()).st_size}|{s.st_mtime_ns}'
        gone = f"{br / 'gone.7z'}|5|1"
        modops.write_json(dl / '.modops-nexus-cache.json', {**cache(), keep: {'md5': modops.md5(ext), 'matches': []},
            gone: {'md5': '0' * 32, 'matches': []}})
        put(dl / 'c.7z', z7(b'gamma'))
        with env, po(modops, 'nexus_hash_batch', se=lambda ds: {d: [] for d in ds}):
            ae({}, rn([row(9, 9, 'z.7z')], inventory_only=True))
        ae((True, False, True), (keep in cache(), gone in cache(), any(k.startswith(str(dl / 'c.7z')) for k in cache())))
        for name, data in (('notes.zip', b'PK\x03\x04 personal'), ('CoolMod-777-1-0-1700000000.7z', z7(b'cool')), ('uuid-blob', z7(b'blob'))):
            put(br / name, data)
        hits, notes = ({modops.md5(br / 'CoolMod-777-1-0-1700000000.7z'): _jl('[{"modId":777,"fileId":1}]'),
                        modops.md5(br / 'uuid-blob'): _jl('[{"modId":777,"fileId":2}]')}, br / 'notes.zip')
        with _env({'MODOPS_BROWSER_DOWNLOADS': ''}), po(modops, '_browser_download_dirs', [br]), \
             po(modops, 'md5', wraps=modops.md5) as hashed, po(modops, 'nexus_hash_batch', se=lambda ds: {d: hits.get(d, []) for d in ds}) as q:
            got = rn([row(777, 1, 'CoolMod-777-1-0-1700000000.7z'), row(777, 2, 'x.7z')])
        ae(({'M777-1': dl / 'CoolMod-777-1-0-1700000000.7z', 'M777-2': dl / 'uuid-blob.7z'}, (True, False, False)),
           (got, (notes.exists(), any(c.args[0] == notes for c in hashed.call_args_list), any(modops.md5(notes) in c.args[0] for c in q.call_args_list))))

    def test_prop_caps_lock_shifted_digit_console_guard_and_balanced_keyup(self):
        import modops_newgame as ng
        shift = dict(zip('1234567890.', '!@#$%^&*()>'))
        device = lambda text, caps: ''.join(shift.get(c, c.upper()) if caps else c for c in text)
        r = rng('caps-lock-console')
        cmds = ['coc bleakfallsbarrow01', 'prid 8b466438', 'player.moveto 8b3271ca'] + [
            ' '.join(word(r, 8, string.ascii_lowercase + string.digits) for _ in range(r.randint(1, 3))) for _ in range(25)]
        ae(['COC BLEAKFALLSBARROW)!', 'PRID *B$^^$#*', 'PLAYER>MOVETO *B#@&!CA'], [device(c, True) for c in cmds[:3]])
        with po(wq, '_send_input') as send:
            (wq._send_caps_vk(False), wq._send_caps_vk(True))
        ae(_jl('[[1,20,58,0],[1,20,58,2]]'), [[inp.type, inp.ki.wVk, inp.ki.wScan, inp.ki.dwFlags] for (inp, _), _k in send.call_args_list])
        for i, cmd in enumerate(cmds):
            with _st(self, i, cmd=cmd):
                st_ = {'caps': True}
                vk = lambda up, st_=st_: st_.update(caps=not st_['caps']) if not up else None
                at(wq.clear_caps_lock(sleep=_no, lease=False, get_state=lambda st_=st_: int(st_['caps']), send_vk=vk)
                   and cmd == device(cmd, st_['caps']))
        for state in (0, 65534, -128):
            calls, sleeps = [], []
            with po(wq, 'require_desktop_lease') as lease:
                af(wq.clear_caps_lock(sleep=sleeps.append, get_state=lambda state=state: state, send_vk=calls.append))
            ae(([], [], 0), (calls, sleeps, lease.call_count), state)
        for state in (1, -127):
            for after, cleared in _jl('[[0,true],[1,false]]'):
                log, sleeps, reads = [], [], iter([state, after])
                with po(wq, 'require_desktop_lease', se=lambda name: log.append(('lease', name))):
                    ae(cleared, wq.clear_caps_lock(sleep=sleeps.append, get_state=lambda: next(reads), send_vk=log.append))
                ae((_jl('[["lease","worldqa_caps_lock"],false,true]'), _jl('[0.06,0.04]')), ([list(x) if isinstance(x, tuple) else x for x in log], sleeps))
        log = []
        with self.assertRaisesRegex(RuntimeError, 'boom'):
            wq.clear_caps_lock(sleep=lambda s: _err(RuntimeError('boom')) if s == 0.06 else None,
                               lease=False, get_state=lambda: 1, send_vk=log.append)
        ae([False, True], log)
        log = []
        with self.assertRaises(wq.InputNotSent):
            wq.clear_caps_lock(sleep=_no, lease=False, get_state=lambda: 1,
                               send_vk=lambda up: (log.append(up), _err(wq.InputNotSent('denied')) if not up else None))
        ae([False], log)

        class Raw:

            def __init__(self, scan):
                self._send_scan, self.sent, self.log = scan, 0, []
            guard = lambda self: self.log.append('guard')
            key = lambda self, code, *_: (self.log.append(code), setattr(self, 'sent', self.sent + 1))
            _mark_sent = lambda self: self.log.append('mark')
        real = wq.clear_caps_lock
        g4 = _jl('["guard",false,true,"mark","C"]')
        for scan, states, head in ((_no, (1, 0), ['C']), (wq._send_scan, (1, 0), g4),
                                   (wq._send_scan, (1, 1), g4), (wq._send_scan, (0,), ['guard', 'C'])):
            raw, reads = Raw(scan), iter(states)
            with po(wq, 'clear_caps_lock', se=lambda **k: real(**k, lease=False, get_state=lambda: next(reads), send_vk=raw.log.append)) as clr:
                wq._type_console_chars(raw, cmds[0], _no)
            ae(((head, len(cmds[0])), (0, None) if head == ['C'] else (1, raw._mark_sent)),
               ((raw.log[:len(head)], raw.sent), (clr.call_count, clr.call_args and clr.call_args.kwargs['on_emit'])))
        order, sent, tt, ks = [], [], ng.type_text, ng.KeySender
        with pn(ks, 'send', lambda self, pid, key: order.append(key)), \
             po(wq, 'clear_caps_lock', se=lambda **k: order.append(('caps', k['lease']))) as clr:
            tt(ks(_no), 1, 'prid 8b466438', sleep=_no, _ks=ks.send)
            ae(([('caps', False), *'prid', 'space', *'8b466438'], {'sleep': _no, 'lease': False}), (order, clr.call_args.kwargs))
            tt(ks(_no), 1, 'prid 8b466438', sleep=_no)
            inst = ks(_no)
            inst.send = lambda pid, key: sent.append(key)
            tt(inst, 1, 'prid 8b466438', sleep=_no, _ks=ks.send)
            tt(_ns(send=lambda pid, key: sent.append(key)), 1, 'prid 8b466438', sleep=_no)
            ae((1, 26, 27), (clr.call_count, len(sent), len(order)))

class QustAliasActorGuardRegressions(FakeMO2, TC):
    UNSAFE = (286, 287, 289, 568)
    GUARDS = (353, 69, 72)

    @staticmethod
    def ctda(func, op=0, comp=1.0, runon=0, short=False):
        raw = _sp('<BB2xfHHIIIII', op, 0, comp, func, 0, 0, 0, runon, 0, 4294967295)
        return raw[:28] if short else raw

    def holds(self, cv, actor, truth):
        op, _, comp, func = struct.unpack_from('<BB2xfH', cv)
        runon = struct.unpack_from('<I', cv, 20)[0]
        if not runon and not op & 16 and not actor and func in self.UNSAFE:
            raise RuntimeError('EXCEPTION_ACCESS_VIOLATION SkyrimSE.exe+0CE325F reading 0x88')
        if op & 20:
            return bool(truth[cv])
        value = float(actor) if func == 353 and not runon else 0.0 if func in (69, 72) and not runon and not actor else float(truth[cv])
        return (value == comp) == (not op >> 5)

    def evaluate(self, ctdas, actor, truth):
        clause = False
        for cv in ctdas:
            clause = clause or self.holds(cv, actor, truth)
            if not cv[0] & 1:
                if not clause:
                    return False
                clause = False
        return clause if ctdas and ctdas[-1][0] & 1 else True

    def segments(self, data):
        out = []
        for pos, kind, flags, _fid, end, _ in vfs.iter_records(io.BytesIO(data), len(data), vfs._tes4_end(data)):
            if kind == b'QUST':
                segs = [(cur := ['quest', []])]
                for t, p in vfs.iter_subrecords(vfs._body(data, pos, end, flags)):
                    if t in (b'ALST', b'ALLS', b'ALED'):
                        segs.append((cur := [t.decode(), []]))
                    cur[1].append((t, p))
                out.append((flags, segs))
        return out

    @staticmethod
    def valid(seg):
        return [p for t, p in seg if t == b'CTDA' and len(p) in (28, 32)]

    def rand_ctda(self, r):
        return self.ctda(r.choice(self.UNSAFE + self.GUARDS + (46, 560, 1)), op=r.choice(_jl('[0,0,0,1,1,32,33,16,4,17]')),
                         comp=r.choice((1.0, 1.0, 0.0)), runon=r.choice((0, 0, 0, 1, 2)), short=r.random() < 0.15)

    def rand_plugin(self, r):
        qusts = []
        for i in range(r.randint(1, 3)):
            subs = [sub('EDID', b'Q%d\x00' % i)] + [sub('CTDA', self.rand_ctda(r)) for _ in range(r.randint(0, 2))]
            for k in range(r.randint(0, 4)):
                subs += [sub(r.choice(('ALST', 'ALST', 'ALLS')), _sp('<I', k)), sub('ALID', b'A\x00'),
                         *(sub('CTDA', self.rand_ctda(r)) for _ in range(r.randint(0, 5))), sub('ALED', b'')]
            subs += [sub('CTDA', self.rand_ctda(r)) for _ in range(r.randint(0, 1))]
            qusts.append(record('QUST', 2048 + i, subs, flags=32 if r.random() < 0.08 else 0, compress=r.random() < 0.4))
        return plugin_bytes([group('NPC_', record('NPC_', 2304, [sub('EDID', b'N\x00')])), group('QUST', b''.join(qusts))])

    def alias_plugin(self, aliases, tag='ALST', quest=()):
        subs = [sub('EDID', b'Q\x00'), *(sub('CTDA', c) for c in quest)]
        for k, conds in enumerate(aliases):
            subs += [sub(tag, _sp('<I', k)), sub('ALID', b'A\x00'), *(sub('CTDA', c) for c in conds), sub('ALED', b'')]
        return plugin_bytes([group('QUST', record('QUST', 2048, subs))])

    def check(self, raw, r, tag):
        fixed, n = ls.guard_qust_alias_ctdas(raw)
        ae((fixed, 0), ls.guard_qust_alias_ctdas(fixed), tag)
        if not n:
            self.assertIs(raw, fixed, tag)
        before, after, inserted = self.segments(raw), self.segments(fixed), 0
        ae([f for f, _ in before], [f for f, _ in after], tag)
        for (flags, s0), (_, s1) in zip(before, after):
            for (kind, a), (_, b) in zip(s0, s1):
                ca, cb = self.valid(a), self.valid(b)
                if kind != 'ALST' or flags & 32 or a == b:
                    ae(a, b, tag)
                else:
                    ae(a[:(i := a.index((b'CTDA', ca[0])))] + [(b'CTDA', ls.IS_ACTOR_CTDA)] + a[i:], b, tag)
                    inserted += 1
                if kind != 'ALST' or flags & 32:
                    continue
                crashed = False
                for _ in range(4):
                    truth = {c: r.random() < 0.5 for c in ca + cb}
                    ae(self.evaluate(ca, True, truth), self.evaluate(cb, True, truth), tag)
                    try:
                        self.evaluate(ca, False, truth)
                    except RuntimeError:
                        crashed = True
                    self.evaluate(cb, False, truth)
                try:
                    self.evaluate(ca, False, dict.fromkeys(ca + cb, True))
                except RuntimeError:
                    crashed = True
                at(not crashed or a != b, tag)
        ae(n, inserted, tag)
        return (fixed, n)

    def test_prop_qust_alias_is_actor_guard_and_non_lod_crash_keep(self):
        r, c = rng('qust-alias-guard'), self.ctda
        smart = self.alias_plugin([[c(289), c(46, comp=0.0)]] * 3)
        horses = self.alias_plugin([[c(560, op=1), c(46), c(1), c(289, comp=0.0)]] * 20)
        for raw, want in ((smart, 3), (horses, 20)):
            ca = self.valid(self.segments(raw)[0][1][1][1])
            with self.assertRaises(RuntimeError):
                self.evaluate(ca, False, dict.fromkeys(ca, True))
            fixed, n = self.check(raw, r, 'counterexample')
            cb = self.valid(self.segments(fixed)[0][1][1][1])
            ae((want, False), (n, self.evaluate(cb, False, dict.fromkeys(cb, True))))
        safe = [self.alias_plugin([[c(289)]], tag='ALLS'), self.alias_plugin([[c(46)]], quest=[c(289)]),
                self.alias_plugin([[c(289, runon=1), c(568, runon=2)]]),
                *(self.alias_plugin([[c(g), c(286), c(289, op=1), c(568)]]) for g in self.GUARDS),
                self.alias_plugin([[c(353, short=True), c(287)]]), plugin_bytes([group('NPC_', record('NPC_', 2304, []))])]
        for raw in safe:
            ae((raw, 0), ls.guard_qust_alias_ctdas(raw))
        for seq in _jl((
            '[[[353,{"op":1}]],[[353,{"comp":0.0}]],[[353,{"op":32}]],[[46,{"op":1}],[353,{}]],'
            '[[353,{"runon":1}]],[[353,{"op":16}]],[[353,{"op":4}]],[[69,{"op":16}]]]'
        )):
            conds = [*(c(fn, **kw) for fn, kw in seq), c(289)]
            ae(1, self.check(self.alias_plugin([conds]), r, str(seq))[1])
        ae(0, self.check(self.alias_plugin([[c(289, op=16)]]), r, 'swapped 289')[1])
        seen = 0
        for i in range(160):
            with _st(self, i):
                seen += self.check(self.rand_plugin(r), r, f'plugin {i}')[1]
        at(seen > 20)
        with self.assertRaises(vfs.PluginError):
            ls.guard_qust_alias_ctdas(smart[:-5])
        mods, prof = self.mo2 / 'mods', md(self.ctx.profile_dir)
        for mod, fn, raw in (('Smart NPC Potions', 'Smart_NPC_Potions.esp', smart), ('Clean Mod', 'Clean.esp', safe[-1]),
                             ('DynDOLOD Output', 'DynDOLOD.esp', horses), ('Broken Mod', 'Broken.esp', smart[:-5])):
            put(mods / mod / fn, raw)
        modops.write_text(prof / 'modlist.txt', '+Smart NPC Potions\n+Clean Mod\n+DynDOLOD Output\n+Broken Mod\n')
        wjson(prof / 'modops-lod-auto.json', _jl(
            '{"status":"ROLLED_BACK","reason":"VERIFY_CRASH:NEW_CRASH_LOG","tools":{"dyndolod":{"mod":"DynDOLOD Output"},"texgen":{"mod":"TexGen Output"}}}'
        ))
        wjson(prof / 'modops-quarantine.json', _jl('{"DynDOLOD Output":"a","TexGen Output":"b","Other":"c"}'))
        with _qout():
            rep = modops.repair_lstring_defects(self.ctx)
        overlay = mods / ls.OVERLAY_MOD
        ae((_jl('[{"plugin":"Smart_NPC_Potions.esp","mod":"Smart NPC Potions","aliases_guarded":3}]'), ['Smart_NPC_Potions.esp'], 0, smart),
           (rep['qust_actor_guards'], sorted(p.name for p in overlay.glob('*.es*')),
            ls.guard_qust_alias_ctdas(rbytes(overlay / 'Smart_NPC_Potions.esp'))[1], rbytes(mods / 'Smart NPC Potions/Smart_NPC_Potions.esp')))
        ae(('RECHECK', {'Other'}), (rjson(prof / 'modops-lod-auto.json')['status'], set(rjson(prof / 'modops-quarantine.json'))))
        stamp = (overlay / 'Smart_NPC_Potions.esp').stat().st_mtime_ns
        with _qout():
            modops.repair_lstring_defects(self.ctx)
        ae(stamp, (overlay / 'Smart_NPC_Potions.esp').stat().st_mtime_ns)
        import modops_autogen
        fresh = _jl('[{"mod":"DynDOLOD Output","kind":"lod"},{"mod":"TexGen Output","kind":"lod"},{"mod":"EasyNPC Output","kind":"easynpc"}]')
        every = [row['mod'] for row in fresh]
        base_dx = _jl('{"status":"DIAGNOSED","stale":false,"module":"SkyrimSE.exe","plugins":["Skyrim.esm","Smart_NPC_Potions.esp"],"assets":[]}')
        for dx_kw, extra_rep, w_reason, keep_lod in _jl((
            '[[{},{},"NEW_CRASH_LOG",true],[{"module":"po3_Tweaks.dll","plugins":[]},{},"NEW_CRASH_LOG",true],'
            '[{"plugins":["DynDOLOD.esp"]},{},"NEW_CRASH_LOG",false],[{"assets":["textures/terrain/DynDOLOD/a.dds"]},{},"NEW_CRASH_LOG",false],'
            '[{"module":"Occlusion.esp"},{},"NEW_CRASH_LOG",false],[null,{},"NEW_CRASH_LOG",false],'
            '[{"stale":true},{},"NEW_CRASH_LOG",false],[{"plugins":[]},{},"NEW_CRASH_LOG",false],'
            '[{"module":"ntdll.dll","plugins":[]},{},"NEW_CRASH_LOG",false],[{"status":"ERROR"},{},"NEW_CRASH_LOG",false],'
            '[{},{"save_check":{"status":"FAIL","reason":"x"}},"NEW_CRASH_LOG",false],[{},{},"CTD",false],'
            '[{"plugins":["Skyrim.esm"]},{},"NEW_CRASH_LOG",false],'
            '[{"plugins":["Skyrim.esm","ccBGSSSE001-Fish.esm","ccKRTSSE001_Altar.esl","_ResourcePack.esl"]},{},"NEW_CRASH_LOG",false],'
            '[{"plugins":["Smart_NPC_Potions.esp"],"assets":["meshes\\\\terrain\\\\tamriel\\\\tamriel.4.0.0.btr"]},{},"NEW_CRASH_LOG",false],'
            '[{"plugins":["Smart_NPC_Potions.esp"],"assets":["meshes\\\\lod\\\\whiterun\\\\wr_lod.nif"]},{},"NEW_CRASH_LOG",false],'
            '[{"plugins":["Smart_NPC_Potions.esp"],"assets":["lod\\\\whiterun\\\\whiterun.dds"]},{},"NEW_CRASH_LOG",false],'
            '[{"assets":["meshes\\\\actors\\\\character\\\\blood\\\\spray.nif"]},{},"NEW_CRASH_LOG",true]]'
        )):
            report = {**extra_rep, **({'crash_diagnosis': {**base_dx, **dx_kw}} if dx_kw is not None else {})}
            world = {'status': 'CRASH', 'reason': w_reason}
            self.ctx._autogen_fresh = [dict(f) for f in fresh]
            with pn(modops_autogen, 'rollback_fresh_outputs',
                    lambda ctx, reason, keep: [dict(f, reason=reason) for f in fresh if f['mod'] not in keep]), _qout():
                ae(['EasyNPC Output'] if keep_lod else every, [row['mod'] for row in modops.rollback_fresh_autogen(self.ctx, report, world)], (report, world))
        gate = inspect.getsource(modops.name_crash)
        at(gate.index('verify_crash_diagnosis(ctx, report, since=since)') < gate.index('rollback_fresh_autogen(ctx, report, world)'))

class Wave9HolisticVisualAndPbrInvariants(TC):

    def qa(self, ctx):
        with _env({'MODOPS_NO_MODEL_CONFIG': '1'}):
            return audit.holistic_qa(ctx)['dimensions']

    def test_graphics_hdr_physical_sky_and_trp_sharpening_matrix(self):
        with _td() as d:
            ctx = _ctx(d)
            mods, prof = Path(d) / 'mods', ctx.profile_dir
            trp = mods / "Theo's Render Pipeline/SKSE/Plugins"
            put(trp / 'TRP.dll')
            put(trp / 'zh-TW.ini')
            put(prof / 'modlist.txt', "+Theo's Render Pipeline\n+Community Shaders\n")
            ini = lambda sharp: put(trp / 'TheosRenderPipeline.ini', f'[Main]\nNeuralRenderingEnabled=true\n Sharpening = {sharp}\n')
            cs = lambda hdr, sky, ver='2.0.6-0': wjson(mods / 'Community Shaders/SKSE/Plugins/CommunityShaders/SettingsUser.json',
                {'Version': ver, 'HDR Display': {'enableHDR': hdr}, 'Disable at Boot': {'PhysicalSky': sky}})
            hw = lambda on: wjson(prof / 'modops-hardware-report.json', {'display': {'hdr_active': on}})
            gfx = lambda: self.qa(ctx)['graphics']
            ini('true')
            put(prof / 'plugins.txt', '*Skyrim.esm\n*Azurite Weathers III.esp\n')
            _ck(gfx(), 'status missing', '["WARN",["TRP_DOUBLE_SHARPENING"]]')
            hw(True)
            cs(False, False, '1-1-1-0')
            ae(['TRP_DOUBLE_SHARPENING'], gfx()['missing'])
            cs(False, False)
            g = gfx()
            at(g['status'] == 'WARN' and {'CS_HDR_DISABLED_ON_HDR_DISPLAY', 'CS_PHYSICAL_SKY_WEATHER_CONFLICT', 'TRP_DOUBLE_SHARPENING'} <= set(g['missing']))
            cs(True, True)
            ini('false')
            _ck(gfx(), 'status missing', '["PASS",[]]')
            ov_trp = put(Path(d) / 'overwrite/SKSE/Plugins/TheosRenderPipeline.ini', 'NeuralRenderingEnabled=1\nsharpening=TRUE\n')
            ae(['TRP_DOUBLE_SHARPENING'], gfx()['missing'])
            ov_trp.unlink()
            hw(False)
            cs(False, True)
            put(prof / 'plugins.txt', '*Skyrim.esm\n*Lux - HDR.esp\n*Azurite Weathers III.esp\n')
            ae(['LUX_HDR_ON_SDR_DISPLAY'], gfx()['missing'])
            (prof / 'modops-hardware-report.json').unlink()
            ae([], gfx()['missing'])
            hw(False)
            put(prof / 'plugins.txt', '*Skyrim.esm\nLux - HDR.esp\n')
            _ck(gfx(), 'status missing', '["PASS",[]]')
            cs(True, False)
            ae(['CS_HDR_ENABLED_ON_SDR_DISPLAY'], gfx()['missing'])

    def test_oar_preloading_override_warns_animations(self):
        with _td() as d:
            ctx = _ctx(d)
            put(ctx.profile_dir / 'modlist.txt', '+OAR\n')
            anim = lambda: _pk(self.qa(ctx)['animations'], 'status warnings?')
            ae(['PASS', None], anim())
            for text, want in _jl((
                '[["[Experimental]\\nbDisablePreloading = false\\n",["WARN",["OAR_PRELOADING_ENABLED"]]],'
                '["[Experimental]\\nbDisablePreloading=0\\n",["WARN",["OAR_PRELOADING_ENABLED"]]],'
                '["[Experimental]\\nbDisablePreloading = true\\n",["PASS",null]],'
                '["[UI]\\nbShowWelcomeBanner = false\\n",["PASS",null]],'
                '["[General]\\nbDisablePreloading = false\\n",["PASS",null]],'
                '["[General]\\nbDisablePreloading = false\\n[Experimental]\\nbDisablePreloading = true\\n",["PASS",null]]]'
            )):
                put(Path(d) / 'mods/OAR/SKSE/Plugins/OpenAnimationReplacer.ini', text)
                ae(want, anim(), text)

    def test_smp_hair_without_hdtsmp_dll_warns_and_disabled_dll_reinstalls(self):
        with _td() as d:
            ctx, mods = _ctx(d), Path(d) / 'mods'
            anim = lambda: _pk(self.qa(ctx)['animations'], 'status warnings?')
            put(ctx.profile_dir / 'modlist.txt', '+Vanilla hair - Salt and Wind 1.0\n')
            put(mods / 'Vanilla hair - Salt and Wind 1.0/meshes/hair.nif')
            ae(['PASS', None], anim())
            put(ctx.profile_dir / 'modlist.txt', '+Vanilla hair remake SMP - NPCs\n+Faster HDT-SMP\n')
            put(mods / 'Vanilla hair remake SMP - NPCs/meshes/hair.nif')
            put(mods / 'Faster HDT-SMP/SKSE/Plugins/hdtsmp64.dll.disabled-1.6.1170')
            ae(['WARN', ['SMP_PHYSICS_DLL_MISSING']], anim())
            put(mods / 'Faster HDT-SMP/SKSE/Plugins/hdtsmp64.dll')
            ae(['PASS', None], anim())
        for files, want in _jl((
            '[[["SKSE/Plugins/hdtsmp64.dll.disabled-1.6.1170","Tools/helper.dll"],false],'
            '[["SKSE/Plugins/hdtsmp64.dll.disabled-1.6.1170","SKSE/Plugins/hdtsmp64.dll"],true],'
            '[["SKSE/Plugins/hdtsmp64.dll"],true]]'
        )):
            with self.subTest(files=files), _td() as d:
                for rel in (*files, 'Readme.txt'):
                    put(Path(d) / rel)
                at(want is modops.github_folder_intact(Path(d), {'sha256': 'a' * 64}))

    def test_vfs_pbr_clobbers_follow_priority_and_skip_generated_output(self):
        with _td() as d:
            ctx, mods = _ctx(d), Path(d) / 'mods'
            pbr, sky = mods / 'Illustrious Whiterun PBR', mods / 'Skyland Whiterun'
            for p, v in ((pbr / 'PBRNifPatcher/a.json', '{}'), (pbr / 'textures/whiterun/stone.dds', b'x'),
                         (pbr / 'textures/whiterun/stone_rmaos.dds', b'x'), (pbr / 'textures/terrain/tamriel/lod.dds', b'x'),
                         (sky / 'textures/terrain/tamriel/lod.dds', b'x'), (sky / 'textures/whiterun/stone.dds', b'x'),
                         (sky / 'textures/whiterun/roof.dds', b'x'), (mods / 'PGPatcher Output/textures/whiterun/stone.dds', b'x'),
                         (ctx.profile_dir / 'modops-textures.json', '{"purple_gate": "PASS"}')):
                put(p, v)
            for top, want, status in _jl((
                '[["Skyland Whiterun\\n+Illustrious Whiterun PBR",[1,["Skyland Whiterun"]],"WARN"],'
                '["Illustrious Whiterun PBR\\n+Skyland Whiterun",[0,[]],"PASS"]]'
            )):
                with self.subTest(top=top):
                    put(ctx.profile_dir / 'modlist.txt', f'+PGPatcher Output\n+{top}\n')
                    ae((want, [status, *want]), (_pk(audit.vfs_pbr_clobbers(ctx), 'clobbered_files top_clobberers'),
                        _pk(self.qa(ctx)['textures'], 'status pbr_clobbered pbr_clobberers')))
            put(sky / 'PBRNifPatcher/b.json', '{}')
            put(ctx.profile_dir / 'modlist.txt', '+Skyland Whiterun\n+Illustrious Whiterun PBR\n')
            ae(0, audit.vfs_pbr_clobbers(ctx)['clobbered_files'])

    def test_visual_fidelity_flags_clipped_sky_and_ringing_but_not_a_clean_frame(self):
        w, h = 64, 48
        frame = lambda f: bytes(c for y in range(h) for x in range(w) for c in f(x, y))
        ring = frame(lambda x, y: (255,) * 3 if y < h // 4 else (50, 200, 100, 0)[x % 4:x % 4 + 1] * 3)
        clean = frame(lambda x, y: (60 + y, 120 + y, 255) if y < h // 4 else (min(200, max(40, 40 + (x - 29) * 40)),) * 3)
        bad, good = wq.visual_fidelity_metrics(w, h, ring), wq.frame_metrics(w, h, clean)['visual_fidelity']
        at({'SKY_WHITE_CLIPPED', 'SEVERE_HALO_RINGING'} <= set(bad['warnings']) and good['dynamic_range_p95_p05'] >= 100.0)
        _ck(bad, 'sky_clip_fraction halo_overshoot_ratio', '[1.0,1.0]')
        _ck(good, 'warnings sky_clip_fraction halo_overshoot_ratio black_crush_fraction', '[[],0.0,0.0,0.0]')
        _ck(wq.visual_fidelity_metrics(w, h, bytes([128]) * (w * h * 3)), 'warnings dynamic_range_p95_p05', '[["FLAT_DYNAMIC_RANGE"],0.0]')
        _ck(wq.visual_fidelity_metrics(3840, 2160, bytes(3840 * 2160 * 3)), 'black_crush_fraction sky_clip_fraction', '[1.0,0.0]')

class TestWaveW9bHolisticAndRenewalArbitration(FakeMO2, TC):

    @staticmethod
    def cand(i, **kw):
        return {**_jl('{"quality_tier":2,"cht_coverage":0.0,"esl":true,"supersedes":[],"known_defects":0,"full_slots":0,'
                      '"plugins":[],"dll":false,"runtimes":[],"save_safe":true,"pin_verified":true}'), 'id': i, 'name': i.upper(), **kw}

    def slots(self, *cs, locked=False):
        return {'s': {'current': 'cur', 'save_locked': locked, 'candidates': [self.cand('cur', quality_tier=1), *cs]}}

    def arbitrate(self, slots, answer):
        calls, before = [], json.loads(json.dumps(slots))
        with po(systemone, 'ask', se=lambda topic, state, choices: calls.append((state, choices)) or answer):
            src._arbitrate_renewal_ties(slots)
        return (calls, before, __import__('modops_size').plan_slot_renewals(slots)['s']['id'])

    def test_confident_allowlisted_choice_wins_every_tie_without_touching_gates(self):
        r = rng('w9b-ties')
        for it in range(25):
            with self.subTest(seed=SEED, it=it):
                ids = [f'c{word(r, 4, string.ascii_lowercase)}{n}' for n in range(r.randint(2, 6))]
                slots = self.slots(*(self.cand(i, cht_coverage=0.5) for i in r.sample(ids, len(ids))))
                calls, before, pick = self.arbitrate(slots, {'choice': (win := r.choice(ids))})
                at(((1, win), set(ids)) == ((len(calls), pick), set(calls[0][1])) and len(json.dumps(calls[0])) < 1200)
                strip = lambda sl: [{k: v for k, v in c.items() if k != 'cht_coverage'} for c in sl['s']['candidates']]
                ae((strip(before), before['s']['candidates'][1:]),
                   (strip(slots), [self.cand(c['id'], cht_coverage=0.5) for c in before['s']['candidates'][1:]]))

    def test_no_answer_keeps_the_deterministic_order(self):
        for ans in (None,):
            with self.subTest(ans=repr(ans)):
                slots = self.slots(self.cand('b'), self.cand('a'), self.cand('low', quality_tier=1),
                                   self.cand('evil-unpinned', quality_tier=3, pin_verified=False))
                calls, before, pick = self.arbitrate(slots, ans)
                ae(((1, before, 'a'), {'a', 'b'}), ((len(calls), slots, pick), set(calls[0][1])))

    def test_unpinned_or_save_unsafe_candidates_never_enter_the_tie(self):
        win = {'choice': 'b'}
        for slots in (self.slots(self.cand('a'), self.cand('b', pin_verified=False)),
                      self.slots(self.cand('a'), self.cand('b', save_safe=False), locked=True),
                      self.slots(self.cand('a'), self.cand('b', known_defects=1)), self.slots(self.cand('a'))):
            with self.subTest(slots=slots):
                calls, before, _ = self.arbitrate(slots, win)
                ae(([], before), (calls, slots))

    def holistic(self, d, gated=True):
        with _env({'MODOPS_NO_MODEL_CONFIG': '1' if gated else '0'}), po(models, 'detect', _jl('{"backends":[],"jobs":{}}')):
            return audit.holistic_qa(_ctx(d))['dimensions']

    def test_trp_user_ini_overrides_base_sharpening_including_numeric_true(self):
        with _td() as d:
            trp = Path(d) / "mods/Theo's Render Pipeline/SKSE/Plugins"
            put(trp / 'TRP.dll')
            put(trp / 'zh-TW.ini')
            put(Path(d) / 'p/modlist.txt', "+Theo's Render Pipeline\n")
            for base, user, flagged in _jl((
                '[["false","Sharpening = 1",true],["true","Sharpening = false",false],["true","Other=1",true],'
                '["1",null,true],["false",null,false],["false","sharpening=TRUE",true],["true","Sharpening = 10",false]]'
            )):
                with self.subTest(base=base, user=user):
                    put(trp / 'TheosRenderPipeline.ini', f'[Main]\nNeuralRenderingEnabled=true\nSharpening = {base}\n')
                    (trp / 'TheosRenderPipeline.User.ini').unlink(missing_ok=True)
                    if user:
                        put(trp / 'TheosRenderPipeline.User.ini', f'[Main]\n{user}\n')
                    ae(flagged, 'TRP_DOUBLE_SHARPENING' in self.holistic(d)['graphics']['missing'])

    def test_worldqa_visual_fidelity_flags_reach_graphics(self):
        vf = _jl('{"flags":["SKY_WHITE_CLIPPED","SKY_WHITE_CLIPPED",3],"sky_clip_fraction":0.42}')
        for doc in ({'evidence': {'frame_metrics': {'visual_fidelity': vf}}}, {'frame_metrics': {'visual_fidelity': vf}}):
            with self.subTest(doc=doc), _td() as d:
                put(Path(d) / 'p/modlist.txt', '')
                wjson(Path(d) / 'p/modops-worldqa.json', doc)
                _ck(self.holistic(d, gated=False)['graphics'], 'missing visual_fidelity status', [['SKY_WHITE_CLIPPED'], vf, 'WARN'])
        real = _jl('{"warnings":["SEVERE_HALO_RINGING"],"halo_overshoot_ratio":0.5}')
        for doc in ({'screenshots': [{'label': 'final', 'image': {'visual_fidelity': real}}]},
                    {'evidence': {'screenshots': [{'label': 'final', 'image': {'visual_fidelity': real}}]}}):
            with self.subTest(doc=doc), _td() as d:
                put(Path(d) / 'p/modlist.txt', '')
                wjson(Path(d) / 'p/modops-worldqa.json', doc)
                g = self.holistic(d)['graphics']
                at(real == g['visual_fidelity'] and 'SEVERE_HALO_RINGING' in g['missing'])
        with _td() as d:
            put(Path(d) / 'p/modlist.txt', '')
            put(Path(d) / 'p/modops-worldqa.json', '[1, 2]')
            at('visual_fidelity' not in self.holistic(d)['graphics'])

    def test_weather_overhaul_match_is_anchored_to_the_plugin_name(self):
        with _td() as d:
            put((prof := Path(d) / 'p') / 'modlist.txt', '+Community Shaders\n')
            wjson(Path(d) / 'mods/Community Shaders/SKSE/Plugins/CommunityShaders/SettingsUser.json',
                  _jl('{"Version":"2.0.6-0","Disable at Boot":{"PhysicalSky":false}}'))
            for plug, hit in _jl((
                '[["alexander_wander.esp",false],["Wander.esp",true],["Azurite Weathers III.esp",true],'
                '["NAT-ENB.esp",true],["my vivid weathers patch.esp",false]]'
            )):
                with self.subTest(plug=plug):
                    put(prof / 'plugins.txt', f'*Skyrim.esm\n*{plug}\n')
                    ae(hit, 'CS_PHYSICAL_SKY_WEATHER_CONFLICT' in self.holistic(d)['graphics']['missing'])

V141_CODES = tuple('SKIN_HEAD_BODY_MISMATCH ORPHAN_HPH_ASSET PLAYER_NPC_OVERRIDE FSMP_WIND_EXPLOSION RFR_LEGACY_BOS_TARGET'.split())

def v141_stack(d, skin=(), tri=None, nif=None, hph_esm=False, npc=None, hair=False, smp_dll=False, wind=None, bos=False, rfr=None, worldqa=None, files=()):
    root, owners = Path(d), []
    plugins = ['*Skyrim.esm'] + (['*High Poly Head.esm'] if hph_esm else [])
    add = lambda mod, rel, data=b'x': (owners.append(mod), put(root / 'mods' / mod / rel, data))
    for part, mod, n in skin:
        add(mod, f'textures/actors/character/male/male{part}.dds', b'x' * n)
    for rel, data in files:
        add('Extra', rel, data)
    ca = 'meshes/actors/character/character assets/'
    if tri:
        add(tri[0], ca + 'femalehead.tri', b'x' * tri[1])
    if nif:
        add('HPH Head Mesh', ca + 'femalehead.nif', b'x' * nif)
    if npc:
        fid, master, active = npc
        add('Bad Plugin', 'Bad.esp', plugin_bytes([group('NPC_', record('NPC_', fid, [sub('EDID', b'Player\x00')]))], masters=(master,)))
        plugins.append(('*' if active else '') + 'Bad.esp')
    if hair:
        add('Vanilla hair remake SMP', 'meshes/hair/smp/hair.xml', '<mass>0.01</mass>')
    if smp_dll:
        add('Faster HDT-SMP', 'SKSE/Plugins/hdtsmp64.dll')
    if wind:
        add('FSMP Config', 'SKSE/Plugins/hdtSkinnedMeshConfigs/configs.json', json.dumps({'wind': {'enabled': wind[0], 'windStrength': wind[1]}}))
    if bos:
        add('Base Object Swapper', 'SKSE/Plugins/po3_BaseObjectSwapper.dll')
    if rfr:
        if len(rfr) > 2 and rfr[2]:
            add('RFR Rules', 'RuntimeFileResolver/00_bad.json', '{')
        add('RFR Rules', 'RuntimeFileResolver/rules.json', json.dumps([{'target': rfr[0]}] if rfr[1] else {'target': rfr[0]}))
    put(root / 'p/modlist.txt', ''.join(f'+{m}\n' for m in dict.fromkeys(owners)))
    put(root / 'p/plugins.txt', '\n'.join(plugins) + '\n')
    if worldqa is not None:
        wjson(root / 'p/modops-worldqa.json', worldqa)
    with _env({'MODOPS_NO_MODEL_CONFIG': '1'}):
        dims = audit.holistic_qa(_ctx(d))['dimensions']
    return (dims, sorted({c for k in ('characters', 'animations', 'patches') for c in dims[k].get('warnings') or () if c in V141_CODES}))

class V141CharacterFsmpRfrGapRegressions(TC):

    def codes(self, **kw):
        with _td() as d:
            return v141_stack(d, **kw)[1]

    def test_clean_stack_stays_pass(self):
        with _td() as d:
            dims, codes = v141_stack(d)
            ae(([], None, None, None), (codes, *(dims[k].get('warnings') for k in ('characters', 'animations', 'patches'))))

    def test_skin_family_and_sk_dummy(self):
        for skin, bad in _jl((
            '[[[["head","BnP Male Skin 2.2 fix",9],["body_1","BnP Male Skin 4K",9]],false],'
            '[[["head","BnP Female Skin 2.1 Update",9],["body_1","BnP Female Skin 4K CBBE",9]],false],'
            '[[["head","Males of Skyrim by zzjay",9],["body_1","BnP Male Skin",9]],true],'
            '[[["head","Males of Skyrim by zzjay",9],["body_1","Males of Skyrim by zzjay Update",9],["head_sk","BnP Male Skin SK",152]],true],'
            '[[["head","BnP Male Skin",9],["body_1","BnP Male Skin v2",9],["body_1_sk","BnP SK fix",152]],false],'
            '[[["head","Males of Skyrim by zzjay",9],["body_1","Males of Skyrim by zzjay",9],["head_sk","Real SK",4096]],false],'
            '[[["head","Males of Skyrim by zzjay",9]],false]]'
        )):
            with self.subTest(skin=skin):
                ae(['SKIN_HEAD_BODY_MISMATCH'] if bad else [], self.codes(skin=skin))

    def test_orphan_high_poly_head_morphs(self):
        for kw, bad in _jl((
            '[[{"tri":["Female Head Morphs for HPH",10]},true],[{"tri":["Female Head Morphs for HPH",10],"hph_esm":true},false],'
            '[{"tri":["Morphs",200001]},true],[{"tri":["Morphs",200001],"nif":200001},false],[{"tri":["Morphs",10]},false]]'
        )):
            with self.subTest(kw=kw):
                ae(['ORPHAN_HPH_ASSET'] if bad else [], self.codes(**kw))

    def test_player_npc_override(self):
        for npc, bad in _jl((
            '[[[7,"Skyrim.esm",true],true],[[7,"Skyrim.esm",false],false],[[16777223,"Skyrim.esm",true],false],'
            '[[7,"Other.esm",true],false],[[20,"Skyrim.esm",true],false]]'
        )):
            with self.subTest(npc=npc):
                ae(['PLAYER_NPC_OVERRIDE'] if bad else [], self.codes(npc=npc))

    def test_fsmp_wind_on_low_mass_hair(self):
        for kw, bad in _jl((
            '[[{"hair":true,"smp_dll":true,"wind":[true,1.0]},true],[{"hair":true,"smp_dll":true,"wind":[true,0.1]},false],'
            '[{"hair":true,"smp_dll":true,"wind":[false,5]},false],[{"smp_dll":true,"wind":[true,5]},false],'
            '[{"hair":true,"smp_dll":true,"wind":[true,"junk"]},false],[{"hair":true,"smp_dll":true},false]]'
        )):
            with self.subTest(kw=kw):
                ae(['FSMP_WIND_EXPLOSION'] if bad else [], self.codes(**kw))

    def test_rfr_legacy_root_bos_target(self):
        for kw, bad in _jl((
            '[[{"bos":true,"rfr":["Data\\\\foo_SWAP.ini",true,true]},true],[{"bos":true,"rfr":["foo_SWAP.ini",false]},true],'
            '[{"bos":true,"rfr":["Data\\\\BaseObjectSwapper\\\\foo_SWAP.ini",true]},false],[{"rfr":["foo_SWAP.ini",true]},false]]'
        )):
            with self.subTest(kw=kw):
                with _td() as d:
                    dims, codes = v141_stack(d, **kw)
                ae((['RFR_LEGACY_BOS_TARGET'] if bad else [], bad), (codes, dims['patches']['status'] == 'WARN'))

    def test_live_character_flags_reach_characters_and_graphics(self):
        for doc in _jl((
            '[{"advisor":{"summary":{"warnings":["HAIR_FLOATING_EXPLODED","BOGUS"]}}},'
            '{"screenshots":[{"label":"final","image":{"visual_fidelity":{"warnings":["HAIR_FLOATING_EXPLODED"]}}}]}]'
        )):
            with self.subTest(doc=doc), _td() as d:
                dims = v141_stack(d, worldqa=doc)[0]
                _ck(dims, 'characters.warnings characters.status', '[["HAIR_FLOATING_EXPLODED"],"WARN"]')
                at('HAIR_FLOATING_EXPLODED' in dims['graphics']['missing'] and 'BOGUS' not in dims['graphics']['missing'])

    def test_frtri003_vertex_count_beats_file_size(self):
        for verts, bad in _jl('[[996,false],[2000,false],[2001,true],[4524,true]]'):
            with self.subTest(verts=verts):
                ae(['ORPHAN_HPH_ASSET'] if bad else [], self.codes(files=[('meshes/actors/character/character assets/femalehead.tri',
                    (b'FRTRI003' + _sp('<I', verts)).ljust(342000, b'\x00'))]))

    def test_female_skeleton_at_the_real_se_path(self):
        for folder, found in _jl('[["character assets female",true],["character assets",true],["character assets male",false]]'):
            with self.subTest(folder=folder), _td() as d:
                at(found is v141_stack(d, files=[(f'meshes/actors/character/{folder}/skeleton_female.nif', b'x')])[0]['characters']['skeleton_female'])

    def test_live_world_report_wins_over_stale_worldqa(self):
        with _td() as d:
            wjson(Path(d) / 'p/modops-world.json', _jl((
                '{"screenshots":[{"image":{"visual_fidelity":{"warnings":["SEVERE_HALO_RINGING"]}}}],'
                '"advisor":{"summary":{"warnings":["HAIR_FLOATING_EXPLODED"]}}}'
            )))
            _ck(v141_stack(d, worldqa=_jl('{"frame_metrics":{"visual_fidelity":{"flags":["SKY_WHITE_CLIPPED"]}}}'))[0],
                'graphics.missing characters.warnings', '[["SEVERE_HALO_RINGING","HAIR_FLOATING_EXPLODED"],["HAIR_FLOATING_EXPLODED"]]')

    def test_a_fresh_dyndolod_swap_moves_before_the_launch(self):
        import test_h1_e2e_hooks as h1
        with _td() as d:
            ctx, seen, out = h1.make_ctx(d), [], Path(d) / 'mo2/mods/DynDOLOD Output'
            put(out / 'DynDOLOD_SWAP.ini', '[Forms]\n')
            put(ctx.mo2 / 'mods/BOS/SKSE/Plugins/po3_BaseObjectSwapper.dll')
            put(ctx.profile_dir / 'modlist.txt', '+DynDOLOD Output\n+BOS\n')
            look = lambda ret: (lambda *a: (seen.append((
                (out / 'DynDOLOD_SWAP.ini').exists(), (out / 'BaseObjectSwapper/DynDOLOD_SWAP.ini').is_file())), ret)[1])
            ctx._autogen_fresh = _jl('[{"mod":"DynDOLOD Output","kind":"lod"}]')
            with po(modops, 'run_lod_chain', {'status': 'CURRENT'}), po(modops, 'enable_lod_outputs', False), pn(modops, 'lock_lod_order', look(None)):
                modops.go_lod(_ns(ctx=ctx, entries=[], open=[], retexture=False, lod=False))
            ae([(False, True)], seen)

    def test_advisor_asks_character_questions_in_world_and_flags_at_065(self):

        class Client:

            def __init__(s, extra):
                s.extra, s.asked = extra, []
            state = lambda s: 'ready'

            def evaluate(s, state, questions, images=None):
                s.asked.append(set(questions))
                p = lambda key, c: {'choice': c, 'probabilities': {k: float(k == c) for k in wq.ADVISOR_QUESTIONS[key]['criteria']}}
                return {'screen': p('screen', 'in_world'), 'action': p('action', 'none'), 'render_defect': {'noul': 0.1}, 'error_text': {'noul': 0.1},
                        **{k: {'noul': v} for k, v in s.extra.items() if k in questions}}
        for signal, extra, want in _jl((
            '[["walk_end",{"neck_seam_or_grey_face":0.7,"floating_or_exploded_hair":0.64},["CHARACTER_NECK_SEAM_OR_GREY_FACE"]],'
            '["idle_end",{"neck_seam_or_grey_face":0.2,"floating_or_exploded_hair":0.65},["HAIR_FLOATING_EXPLODED"]],'
            '["menu_settled",{"neck_seam_or_grey_face":0.9,"floating_or_exploded_hair":0.9},null],["walk_end",{},null]]'
        )):
            with self.subTest(signal=signal, extra=extra):
                adv = wq.LiveAdvisor((client := Client(extra)))
                adv.start()
                at(adv.submit('a.png', {'stage': 'walk', 'seconds_since_launch': 1.0, 'controller_signal': signal}))
                end = time.monotonic() + CHILD_LIMIT
                while adv.completed < 1 and time.monotonic() < end:
                    time.sleep(0.005)
                (adv.stop(), adv.join(5))
                ev = adv.evidence()
                at((want, signal != 'menu_settled') == (ev['summary'].get('warnings'), 'neck_seam_or_grey_face' in client.asked[0])
                   and 'label' not in ev['calls'][0])

class HeadPartExtrasAndSpawnFlagTests(TC):

    def test_hnam_extra_parts_expand_transitively_cycle_safe_and_follow_the_winning_override(self):
        r = rng('hnam')
        for i in range(8):
            P, E1, E2, C1, C2, Q = r.sample(range(2048, 16777215), 6)
            hd = lambda fid, *h: record('HDPT', fid, [sub('EDID', b'P%06x\x00' % (fid & 16777215)), sub('MODL', b'part.nif\x00'),
                sub('PNAM', _sp('<I', r.randrange(5))), *(sub('HNAM', _sp('<I', x)) for x in h)])
            ref = lambda f: f'base.esp:{f:06x}'
            row = lambda *f: {'face': tuple((b'PNAM', f'base.esp:{x:06x}'.encode()) for x in f), 'rnam': None, 'female': False}
            with _st(self, i), _td() as d:
                base = put(Path(d) / 'base.esp', plugin_bytes([group('HDPT', hd(P, E1, 0) + hd(E1, E2) + hd(E2) + hd(C1, C2) + hd(C2, C1) + hd(Q))]))
                over = put(Path(d) / 'over.esp', plugin_bytes([group('HDPT', hd(P))], masters=('base.esp',)))
                t = vfs.HeadTables({'base.esp': base}, ['base.esp'])
                ae((set(), {ref(C1), ref(C2)}, {'PNAM'}), (vfs.face_diff(row(P), row(P, E1, E2), t), t.effective_parts(row(C1)),
                    vfs.face_diff(row(P), row(P, Q), t)))
                add_p = put(Path(d) / 'add.esp', plugin_bytes([group('HDPT', hd(P, 16777216 | Q))], masters=('base.esp',)))
                b_add = {'face': ((b'PNAM', f'base.esp:{P:06x}'.encode()), (b'PNAM', f'add.esp:{Q:06x}'.encode())), 'rnam': None, 'female': False}
                for x, y in ((row(P), b_add), (b_add, row(P))):
                    ae(set(), vfs.face_diff(x, y, vfs.HeadTables({'base.esp': base, 'add.esp': add_p}, ['base.esp', 'add.esp'])))
                t2 = vfs.HeadTables({'base.esp': base, 'over.esp': over}, ['base.esp', 'over.esp'])
                (t2._load('base.esp'), t2._load('over.esp'), ae({ref(P)}, t2.effective_parts(row(P))))

    def test_executor_spawn_flags_are_accepted_by_create_process(self):
        argv = _jl('["cmd.exe","/c","exit","0"]') if os.name == 'nt' else [sys.executable, '-B', '-c', '']
        real, seen = models.subprocess.Popen, []
        with po(models, '_launch_argv', argv), \
             pn(models.subprocess, 'Popen', lambda *a, **k: seen.append((real(*a, **k), k.get('creationflags', 0))) or seen[-1][0]):
            af(models.ensure_executor_server('basalt', port_probe=lambda p: False, timeout=0.01, sleep=_no)['ok'])
        ae((1, 0, False), (len(seen), seen[0][0].wait(timeout=5), seen[0][1] & 134217736 == 134217736))

class SheatheDrawReissueRaceTests(TC):

    def test_sheathe_first_person_waits_past_native_draw_reissue_window(self):
        import test_action_qa as _aq
        seen = []

        class ReissueBridge(_aq.PollingBridge):
            draw_until = anim_ready_at = None
            last_state_at = draw_gap = 0.0

            def request(self, command, **kw):
                now = self.clock.monotonic()
                if command == 'draw':
                    self.draw_gap, self.draw_until, self.anim_ready_at = now - self.last_state_at, now + 3.0, now + 1.4
                elif command == 'state' and self.anim_ready_at is not None:
                    if now < self.draw_until:
                        self.anim_ready_at = now + 1.4
                    elif now >= self.anim_ready_at:
                        self.state['weapon_drawn'], self.anim_ready_at = True, None
                rep = super().request(command, **kw)
                if command == 'state':
                    self.last_state_at = self.clock.monotonic()
                if rep['casting_flames']:
                    self.state['weapon_drawn'] = False
                return rep
        orig_key = _aq.Sender.key

        def key_hook(sender, name, ms=80, *, during=None):
            b = sender.bridge
            if name == 'R' and b.anim_ready_at is not None:
                b.anim_ready_at, b.state['weapon_drawn'] = None, False
                return sender.action(name, ms, during)
            return orig_key(sender, name, ms, during=during)
        with pn(_aq.Sender, 'key', key_hook):
            res, _, _ = _aq.ActionQAOffline('run_actions').run_actions(bridge_factory=lambda *a, **k: (seen.append(ReissueBridge(*a, **k)), seen[-1])[1])
        sfp = next(g for g in res['groups'] if g['name'] == 'sheathe_first_person')
        at(seen[0].draw_gap >= 0.59)
        ae(('PASS', 'PASS', 'sheathed', 1), (res['status'], sfp['status'], sfp.get('weapon_state_at_start'),
            sum(1 for i in sfp['input'] if i.get('key') == 'R')))

class W15VersionAndUpdateHonesty(FakeMO2, TC):

    def test_version_newer_known_pairs(self):
        vers = _jl((
            '["0","1.7.99","1.7.104","2.0-alpha","2.0-beta.2","2.0-beta9","2.0-rc1","2.0rc2",'
            '"2.0","2.0.1","2.1-rc1","2.1","4.1.5","4.1.5f","4.1.5g","5.0.0-beta","5.0.0"]'
        ))
        for (i, a), (j, b) in itertools.product(enumerate(vers), repeat=2):
            with self.subTest(a=a, b=b):
                at((i > j) is modops.version_newer(a, b))
        for a, b in _jl('[["2.0.0","2.0"],["2.0","2"],["v2.0","2.0.0.0"],["unknown","1"],["1","unknown"]]'):
            af(modops.version_newer(a, b) or ('unknown' not in (a, b) and modops.version_newer(b, a)), (a, b))
        at(modops.version_newer('2.0a', '2.0') and modops.version_newer('xedit-4.1.5g', '4.1.5f'))

    def test_tools_come_first_and_a_429_opens_the_breaker(self):
        r = rng('W15U')
        tools = [{'id': f't{i}', 'label': f'T{i}', 'source': 'nexus', 'ref': 10 + i, 'version': '1.0'} for i in range(4)]
        (self.ctx.profile_dir.mkdir(), self.enterContext(po(modops.tool_engine, 'tool_registry_status', tools)))
        for limit in (0, 1, 3, 4, *(r.randint(5, 30) for _ in range(4))):
            calls, rows = [], [self.entry(f'M{i}', kind='nexus', modid=1000 + i, fileid=4) for i in range(30)]

            def lookup(mid):
                calls.append(mid)
                if len(calls) > limit:
                    raise modops.ModopsError('Nexus metadata API rate limited (Retry-After 3600s)')
                return [_jl('{"fileId":9,"name":"f","version":"2.0","category":"MAIN"}')]
            with self.subTest(seed=SEED, limit=limit), _qout():
                res = modops.detect_updates(self.ctx, rows, nexus_lookup=lookup, github_lookup=lambda _r: '0')
                seen = {x['name']: x for x in res if x['source'] == 'tool'}
                ae((([10, 11, 12, 13, *range(1000, 1030)][:limit + 1], max(0, limit - 4)),
                    [('2.0', True) if i < limit else ('unknown', None) for i in range(4)]),
                   ((calls, sum(x['source'] == 'nexus' for x in res)),
                    [(seen[t['label']]['available'], seen[t['label']].get('update')) for t in tools]))

class W15StopAndSort(TC):

    def test_a_surviving_pid_is_never_reported_as_stopped(self):
        for rc, term, survives in itertools.product((0, 1), (False, True), (False, True)):
            alive = {5}
            terminate = lambda _pid: (survives or alive.clear(), term and not survives)[1]
            with self.subTest(rc=rc, term=term, survives=survives), po(st, 'skyrim_pids', se=lambda **_k: set(alive)), \
                 po(st, 'terminate_tree', _ns(returncode=rc)), po(st, '_win_terminate_pid', se=terminate), pn(st.os, 'name', 'nt'):
                ae([] if survives else [5], st.stop_owned_skyrim(set()))

    def test_heap_topological_equals_the_reference_scan(self):
        r = rng('W15T')
        for i in range(250):
            nodes = r.sample(range(100), r.randint(1, 14))
            deps = {n: r.sample(nodes[:k], r.randint(0, min(k, 3))) for k, n in enumerate(nodes)}
            rank = {n: r.randint(0, 2) for n in nodes if r.random() < 0.8}
            shown, want = r.sample(nodes, len(nodes)), []
            while len(want) < len(nodes):
                want.append(min((n for n in shown if n not in want and set(deps[n]) <= set(want)),
                                key=lambda n: (rank.get(n, shown.index(n)), shown.index(n))))
            with _st(self, i):
                ae(want, sort.topological(shown, deps, rank))
            if (kid := next((n for n in nodes if deps[n]), None)) is not None:
                self.assertRaisesRegex(ValueError, 'cycle', sort.topological, shown, {**deps, deps[kid][0]: [kid]})

class W15HardwareTuning(FakeMO2, TC):
    HW = _jl('{"width":2560,"height":1440,"refresh_hz":144,"vrr":null,"gpu":"NVIDIA GeForce RTX 4090"}')

    def setUp(self):
        super().setUp()
        self.profile_files(modlist=f'+{mcm.MOD_NAME}\n+Core\n')
        self.dlls, self.settings = self.mp('Core/SKSE/Plugins'), self.base / 'absent.json'
        put(self.dlls / 'EngineFixes.toml', '[Patches]\n')
        put(self.dlls / 'SSEDisplayTweaks.ini', '[Render]\n')

    def tune(self, hw=None, **kw):
        return st.tune(self.ctx, hardware={**self.HW, **(hw or {})}, **kw)

    def test_unknown_vrr_caps_at_refresh_and_overrides_persist(self):
        modops.write_json(self.ctx.catalogue, _jl('{"entries":[],"scale":{"vrr":true}}'))
        with po(hwm.ctypes, 'CDLL', se=OSError):
            at(hwm.nvapi_vrr() is None)
        for hz in (60, 100, 144, 240):
            ae(hz, self.tune({'refresh_hz': hz}, dry_run=True)['framerate_limit'])
        modops.write_json(self.settings, {'mo2_root': 'x'})
        self.tune({'vrr': True}, vrr='off', fps=90, dry_run=True)
        at('tune' not in modops.load_json(self.settings))
        self.tune({'vrr': True}, vrr='off', fps=90)
        self.ctx.command = 'go'
        _ck(self.tune({'vrr': True}, fps='auto', dry_run=True), 'framerate_limit policy.vrr_source policy.vrr', '[90,"local-settings",false]')
        self.ctx.command = 'tune'
        self.tune(vrr='auto', fps='auto')
        ae({'mo2_root': 'x'}, modops.load_json(self.settings))

    def test_vram_rounding_presets_and_fresh_cs_seed(self):
        for gib, card, name in _jl('[[5.8,6,"medium"],[7.75,8,"high"],[11.75,12,"ultra-gi"],[15.75,16,"ultra"],[31.43,31,"ultra"],[31.84,32,"ultra"]]'):
            modops.write_json(self.pf('modops-hardware-report.json'), {'gpu': {'vram_bytes': int(gib * 2 ** 30)}})
            ae((card, name), (hwm.vram_gib(gib * 2 ** 30), st._hw_preset(self.ctx)['name']))
        put(self.dlls / 'CommunityShaders.dll')
        seed = self.mp(mcm.MOD_NAME) / 'SKSE/Plugins/CommunityShaders/SettingsUser.json'
        af(self.tune(dry_run=True) and seed.exists())
        self.tune()
        _ck(modops.load_json(seed), 'Version Upscaling.upscaleMethod', '["2-0-6-0",3]')
        ae([], st.readback(self.ctx, hardware=self.HW)['differences'])

    def test_cs_seed_needs_the_dll_and_never_replaces_an_owner_file(self):
        seed = self.mp(mcm.MOD_NAME) / 'SKSE/Plugins/CommunityShaders/SettingsUser.json'
        self.tune()
        af(seed.exists())
        put(self.dlls / 'CommunityShaders.dll')
        own = put(self.dlls / 'CommunityShaders/SettingsUser.json', '{"Version": "2-0-6-0", "Upscaling": {}, "Mine": 7}')
        self.tune()
        ae((False, 7), (seed.exists(), modops.load_json(own)['Mine']))
        own.unlink()
        self.tune()
        ae('2-0-6-0', modops.load_json(seed)['Version'])

    def test_gpu_tokens_battery_and_compile_threads(self):
        r, keys = rng('W15G'), ('AutoHDREnable', 'SwapEffectUpgradeEnable', 'AppStatus')
        for i in range(80):
            keep = [f'{k}={r.randint(0, 9)}' for k in r.sample(keys, r.randint(0, 3))]
            prev = [*keep, *(f"{r.choice(('GpuPreference', 'gpupreference', ' GPUPREFERENCE'))}={r.randint(0, 2)}" for _ in range(r.randint(0, 2)))]
            r.shuffle(prev)
            got = hwm._merge_tokens(';'.join(prev) + r.choice(('', ';')) if prev else None, {'GpuPreference': 2})
            with _st(self, i, prev=prev):
                ae((sorted([*keep, 'GpuPreference=2', '']), got), (sorted(got.split(';')), hwm._merge_tokens(got, {'GpuPreference': 2})))
        for battery in (False, True):
            with po(hwm, 'has_battery', battery):
                res = hwm.apply_os_optimization(self.ctx, runner=(fake := _os.FakeOS()).run, reg_reader=fake.read, cache_dirs=[])
            ae(('ADVISORY' if battery else 'CHANGE', not battery),
               (_at(res, 'audit.checks.power_plan.status'), 'power_plan' in [s['name'] for s in res['steps']]))
        for total in (8, 16, 31.8, 64, 192):
            free = [_ns(total_phys=int(total * 2 ** 30), q0=r.randrange(2 ** 33)) for _ in range(5)]
            with po(hwm, 'memory_status', se=free), po(st, '_physical_cores', 12):
                ae([{'cpu_cores': 12, 'total_ram_gb': round(total), 'compiler_threads': min(10, round(total) // 2)}] * 5,
                   [mcm._probe_hw(self.ctx, None, None, {}) for _ in free])

class W15PexAndQaEvidence(TC):

    def test_pex_shows_exactly_the_literals_that_reach_the_screen(self):
        r = rng('W15P')
        for i in range(80):
            names, funcs, want = [b'Debug', b'Notification', b'MessageBox', b'::nonevar', b'Trace', b'fn'], [], set()
            for n in range(r.randint(1, 5)):
                shown, leaked, plain = r.random() < 0.7, r.random() < 0.3, r.random() < 0.8
                text = f'You found relic {n}!' if plain else f'Relic{n}'
                names.append(text.encode())
                funcs += [(25, [(1, 0), (1, r.choice((1, 2)) if hit else 4), (1, 3), (3, 1), (2, len(names) - 1)])
                          for hit in [True] * shown + [False] * leaked]
                if shown and plain and not leaked:
                    want.add(text)
            with _st(self, i):
                ae(want, set(tr.pex_literals('W15Unlisted', _pex.make_pex(names, functions=[(5, funcs)]))))

    def test_visual_defects_need_two_distinct_captures(self):
        r = rng('W15V')
        for i in range(80):
            shots = [(r.choice(sorted(wq.HEALTH_DEFECTS)), f's{n}', r.random() < 0.7) for n in range(r.randint(0, 5))]
            flags = [(r.choice(sorted(wq.CHARACTER_FLAGS)), f'a{r.randint(0, 2)}',
                      r.choice((0.0, wq.ADVISOR_ACT_P - 0.01, wq.ADVISOR_ACT_P, 1.0))) for _ in range(r.randint(0, 5))]
            res = {'mod_health': {s: {'choice': c, 'status': 'FAIL' if bad else 'PASS'} for c, s, bad in shots},
                   'advisor': {'calls': [{'screenshot': s, 'answers': {q: p}} for q, s, p in flags]}}
            hits = {}
            for code, s in [(wq.HEALTH_DEFECTS[c], s) for c, s, bad in shots if bad] + [
                            (wq.CHARACTER_FLAGS[q], s) for q, s, p in flags if p >= wq.ADVISOR_ACT_P]:
                hits.setdefault(code, set()).add(s)
            for lang in (True, False):
                want = {c for c, seen in hits.items() if len(seen) > 1 and (lang or c != 'ENGLISH_LEAK')}
                with _st(self, i, lang=lang):
                    ae(want, {b['code'] for b in wq.visual_blocking_defects(res, gate_language=lang)})

    def test_same_scene_pair_blocks_twice_and_marks_a_one_frame_defect_transient(self):
        states = ('PASS', 'FAIL', 'UNVERIFIED')
        for (first, second), a, b in itertools.product(wq.HEALTH_PAIRS.items(), states, states):
            health = {first: {'status': a, 'choice': 'visual_artifact'}, second: {'status': b, 'choice': 'visual_artifact'}}
            with self.subTest(pair=first, a=a, b=b), pm('builtins.print'):
                wq.mark_transient(health)
                ae((('TRANSIENT' if (a, b) == ('FAIL', 'PASS') else a, b), (a, b) == ('FAIL', 'FAIL')),
                   ((health[first]['status'], health[second]['status']), bool(wq.visual_blocking_defects({'mod_health': health}))))

    def test_rule_triage_is_report_only_and_optional(self):
        ctx = _ns(mo2=Path('M'), profile_dir=Path('P'), ini=Path('I'))
        boom = lambda *_a: _err(ValueError('bad log'))
        for fn, want in ((lambda *a: {'missing_plugin': 2, 'args': a}, {'missing_plugin': 2, 'args': (Path('M'), Path('P'), Path('I/SKSE'))}),
                         (boom, 'RULE_TRIAGE_ERROR'), (None, None)):
            res, finished = {'status': 'PASS', 'game_closed': True}, []
            with po(lg, 'evaluate_run', _jl('{"status":"PASS","blockers":[]}')), po(lg, 'evaluate_e4', {}), po(lg, 'merge_e4'), \
                 po(lg, 'summary_lines', []), mock.patch.object(lg, 'triage_rule_logs', fn, create=True):
                wq._apply_log_gates(ctx, res, 1.0, finished.append)
            got = res['log_gates'].get('rule_triage')
            ae((want, []), (got['reason'] if fn is boom else got, finished))

    def test_exit_code_classes(self):
        for code, kw, want in _jl((
            '[[3221225477,{},"crash"],[3221226505,{},"crash"],[2147483651,{},"crash"],[3,{},"crash"],[0,{"crash":{"log":"x"}},"crash"],'
            '[0,{},"external_close"],[1,{},"external_close"],[3221225786,{},"external_close"],'
            '[null,{"hung":true},"hang"],[null,{},"unknown"],[77,{},"unknown"]]'
        )):
            with self.subTest(code=code, kw=kw):
                ae(want, wq.classify_exit(code, **kw))

    @unittest.skipUnless(os.name == 'nt', 'Win32 process API')
    def test_exit_watch_reads_the_real_code_after_the_process_ended(self):
        for code, want in _jl('[[0,"external_close"],[3221225477,"crash"]]'):
            proc = subprocess.Popen([sys.executable, '-B', '-c', f'import sys, ctypes; sys.stdin.read(); ctypes.windll.kernel32.ExitProcess({code})'],
                                    stdin=subprocess.PIPE, creationflags=subprocess.CREATE_NO_WINDOW)
            watch = wq.ExitWatch(proc.pid)
            try:
                ae((None, 'hang'), (watch.report(None, lambda: False), watch.report(None, lambda: True)['classification']))
                (proc.stdin.close(), proc.wait(20))
                ae({'exit_code': code, 'exited': True, 'classification': want}, watch.report(None, lambda: self.fail('no window left')))
            finally:
                (watch.close(), proc.poll() is None and proc.kill())
            at(watch.handle is None)

    def test_post_exit_log_blocks_only_on_the_last_session(self):
        head = 'SKSE64 runtime: initialize (version = 1.7.104)\n'
        bad, ok = 'plugin C:\\Data\\SKSE\\Plugins\\{}.dll (00000001 X 00000001) {}\n', 'loaded correctly (handle 1)'
        rows = [bad.format('Disabled', reason) for reason in C01SkseLogKeyword.REJECT if "couldn't" not in reason] + [
            "couldn't load plugin C:\\Data\\SKSE\\Plugins\\X.dll (error 126)\n"]
        for row, stale in itertools.product(rows, (False, True)):
            with self.subTest(row=row, stale=stale):
                at((not stale) is (lg.gate_skse_cosave(head + row + head * stale + bad.format('Incompatible', ok))['reason'] == 'SKSE_PLUGIN_REJECTED'))

class W15EasyNpcColdStart(FakeEasyNpc, TC):

    def test_missing_easynpc_downloads_or_stays_not_done(self):
        (self.mo2 / 'tools/EasyNPC-0.9.6/EasyNPC.exe').unlink()
        self.ctx.seven_zip = self.base / '7z.exe'
        with po(modops, 'ensure_registry_tool', se=[modops.ModopsError('offline'), put(self.base / 'download/EasyNPC.exe')]) as fetch:
            miss, done = self.run_easynpc(''), self.run_easynpc('Build complete\n')
        ae(('TOOL_MISSING', True, 'CURRENT', 2, 1),
           (miss['status'], 'automatic download failed: offline' in miss['note'], done['status'], fetch.call_count, self.starts))
        docs = {done_mod.OWNERSHIP_REPORT: {'problems': []}, done_mod.AUTOGEN_REPORT: {'easynpc': miss}}
        for enabled, want in _jl('[[true,"NOT_DONE"],[false,"DONE"]]'):
            with po(done_mod, '_fresh_read', se=lambda _r, _i, _c, name, **_k: (docs[name], None)), \
                 po(done_mod, '_catalogue', {'easynpc_generation': {'enabled': enabled}}):
                ae(want, done_mod._check_generators(_ns(ctx=self.ctx))['status'])

class W15BodySlideColdInstall(FakeBodySlide, TC):

    def test_cold_install_builds_every_enabled_group_once(self):
        r = rng('W15B')
        for i in range(12):
            extra = [(f'X{i}_{n}', r.choice(('Armor A', 'Armor B', 'Robes', 'HIMBO Set')), r.random() < 0.7, r.random() < 0.8)
                     for n in range(r.randint(0, 5))]
            for name, grp, _on, sets in extra:
                put(self.slides(name) / 'SliderGroups/g.xml', f'<SliderGroups><Group name="{grp}"/></SliderGroups>')
                if sets:
                    put(self.slides(name) / 'SliderSets/s.osp', '<SliderSet/>')
            self.profile_files(modlist=''.join(f"{'+' if on else '-'}{n}\n" for n, _g, on, _s in extra)
                                       + ''.join(f'+{m}\n' for m in (self.TOOL, *self.GROUPS)))
            used = [(n, g) for n, g, on, sets in extra if on and sets]
            got = bp._cold_config(self.ctx, self.config)
            with _st(self, i, extra=extra):
                ae(((sorted({'CBBE', 'CBBE Bodies'} | {g for _n, g in used} - {'HIMBO Set'}), sorted([*self.GROUPS, *(n for n, _g in used)])), ['Only']),
                   ((got['groups'], sorted(got['source_mods'])), bp._cold_config(self.ctx, {**self.config, 'cold_install_groups': ['Only']})['groups']))

class V141Audit3PairedProofs(FakeMO2, TC):

    @unittest.skipUnless(os.name == 'nt', 'Win32 process API')
    def test_real_terminate_stops_only_the_owned_pid(self):
        target, sibling = procs = [subprocess.Popen([sys.executable, '-B', '-c', 'import time; time.sleep(60)'],
            creationflags=subprocess.CREATE_NO_WINDOW) for _ in range(2)]
        try:
            ae(((True, 1, None), [False, False]), ((st._win_terminate_pid(target.pid), target.wait(5), sibling.poll()),
                [st._win_terminate_pid(pid) for pid in (0, 99999999)]))
            with po(st, 'skyrim_pids', se=lambda **_k: {sibling.pid} if sibling.poll() is None else set()), po(st, 'terminate_tree', _ns(returncode=1)):
                ae(([], None), (st.stop_owned_skyrim({sibling.pid}), sibling.poll()))
                ae(([sibling.pid], 1), (st.stop_owned_skyrim(set()), sibling.wait(5)))
        finally:
            for p in procs:
                (p.kill(), p.wait(5))

    def test_script_run_shares_one_modops_error(self):
        res = subprocess.run([sys.executable, '-B', '-i', str(ROOT / 'tools/modops.py'), '--help'],
            input=('import modops, sys; print("SHARED", modops.ModopsError is ModopsError)\n'
                   'del sys.modules["modops"]; import modops as copy; print("COPY", copy.ModopsError is ModopsError)\n'),
            capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=CHILD_LIMIT)
        ae(['SHARED True', 'COPY False'], re.findall('(?:SHARED|COPY) \\w+', res.stdout), res.stderr[-400:])

    def test_unknown_fileid_prefers_the_enabled_mod_of_the_same_modid(self):
        reg = _jl('{"mods":[{"folder":"B","modid":1,"fileid":3,"enabled":false},{"folder":"A","modid":1,"fileid":2,"enabled":true}]}')
        ae(['A', 'B', None], [(rq.match_installed_mod(reg, modid=m, fileid=f) or {}).get('folder') for m, f in _jl('[[1,99],[1,3],[11,3]]')])

    def test_data_folders_and_elevated_script_path(self):
        ae(((False, True), (ROOT / 'tools/bootstrap-elevated.ps1', True)),
           (('skypatcher' in modops.DATA_FOLDERS, 'dyndolod' in modops.DATA_FOLDERS), (el.PS1, el.PS1.is_file())))

    def test_every_go_cleans_the_official_masters(self):
        for extra in ({}, {'dirty_plugins': ['X.esp']}):
            ((go := _idem.GoIdempotenceTests('go')).setUp(), self.addCleanup(go.doCleanups), self.addCleanup(go.tearDown))
            modops.write_json(go.ctx.catalogue, {**modops.load_json(go.ctx.catalogue), **extra})
            with self.subTest(extra=extra), po(modops, 'clean_official_masters', se=RuntimeError('clean')), self.assertRaisesRegex(RuntimeError, '^clean$'):
                go.go()

    def test_e3_close_retries_only_while_skyrim_survives(self):
        self.profile_files(modlist='', plugins='')
        for blockers, tries in _jl('[[[["skyrimse.exe"],[]],2],[[["modorganizer.exe"]],1],[[[]],1]]'):
            self.ctx._go_report, self.ctx._go_launch_budget, self.ctx.force_e3 = {'mode': 'VERIFY'}, modops.GameLaunchBudget(), True
            with self.subTest(blockers=blockers), \
                 po(modops, '_esl_lookup', (lambda _n: False, {'alternateperspective.esp': (self.base / 'ap.esp', 'AP')})), \
                 pm('modops_newgame.resolve_ap_refs', {}), po(modops, '_wait_mo2_teardown', se=blockers) as wait, \
                 po(st, 'stop_owned_skyrim') as stop, _qout():
                modops.go_ap_cycle(self.ctx, cycle=lambda _s, *, close, **_k: close(5) or {'status': 'PASS'}, spec={'enabled': True})
                ae((tries, tries), (stop.call_count, wait.call_count))

class FomodNames(TC):

    def test_stray_spaces_in_an_authors_names_never_lose_a_pin(self):
        steps = [('The Reach ', 'Grass  Color', ['Red', 'All Green ', 'Dead'])]
        for pin in ('The Reach / Grass Color / All Green', 'The Reach  / Grass  Color / All Green '):
            ae((['Grass  Color / All Green '], ['0-1.txt']), pinned_install(steps, {'1:2': [pin]}))

def pin_shape_ok(pins):
    return isinstance(pins, dict) and all(isinstance(k, str) and re.fullmatch('[1-9]\\d*:[1-9]\\d*', k) and isinstance(v, list) and v
        and all(isinstance(p, str) and p.strip() and all(s.strip() for s in p.split(' / ')) for p in v) for k, v in pins.items())

def pinned_install(steps, pins):
    with _td() as d:
        tgt, q, body = md(Path(d) / 'out'), lambda s: html.escape(s, quote=True), ''
        for i, (step, grp, opts) in enumerate(steps):
            for j, _ in enumerate(opts):
                put(Path(d) / f'x/s{i}o{j}/{i}-{j}.txt')
            plugs = ''.join(
                f'<plugin name="{q(o)}"><files><folder source="s{i}o{j}"/></files>'
                f'<typeDescriptor><type name="Optional"/></typeDescriptor></plugin>' for j, o in enumerate(opts))
            body += (f'<installStep name="{q(step)}"><optionalFileGroups><group name="{q(grp)}" type="SelectExactlyOne">'
                     f'<plugins>{plugs}</plugins></group></optionalFileGroups></installStep>')
        put(Path(d) / 'x/fomod/ModuleConfig.xml', f'<config><installSteps order="Explicit">{body}</installSteps></config>')
        try:
            got = modops.assemble_fomod(Path(d) / 'x', tgt, {'fomod_choices': pins}, _jl('{"name":"Pinned","modid":1,"fileid":2}'))
        except modops.FomodEscalation as exc:
            got = type(exc).__name__
        return (got, sorted(p.name for p in tgt.rglob('*') if p.is_file()))

class W18HistoricalBugProperties(FakeMO2, TC):

    def test_prop_204a020e_skse_loader_box_names_every_rejected_dll(self):
        r, log = rng('204a020e'), put(self.ini / 'SKSE/skse64.log')
        for i in range(80):
            rows = [(f"{word(r)}{r.choice(('', ' ', '_'))}{n}.{r.choice(('dll', 'DLL'))}",
                     r.choice(('must be recompiled', 'reported as incompatible', 'disabled', None))) for n in range(r.randint(0, 6))]
            put(log, r.choice(('\n', '\r\n')).join(['SKSE64 runtime',
                *(f"plugin {n} (00000001 {word(r)} 00000001) {why + ' during load' if why else 'loaded correctly (handle 1)'}" for n, why in rows), '']))
            with _st(self, i, rows=rows):
                ae((sorted(n for n, why in rows if why), ['Other.dll']),
                   (st._dialog_dlls(self.ctx, r.choice(('SKSE Plugin Loader (2.3.1)', 'skse plugin loader'))), st._dialog_dlls(self.ctx, 'Other.dll')))

    def test_prop_799d155e_curation_looks_past_a_full_esp_overflow(self):
        r = rng('799d155e')
        self.catalog([self.entry('Base', modid=10, fileid=100)])
        slots = wjson(self.base / 'slots.json', _jl('{"schema":"modops.renewal-slots.v1","slots":[],"exclude_patterns":[],"tier_expansion_categories":[]}'))
        for i in range(8):
            target, ready, esps, asked = r.randint(1, 4), r.randint(0, 6), r.randint(125, 170), []
            row = lambda mid, ext, seen, rank: {'name': f'Nx {mid}', 'summary': 'SE', 'version': '1', 'category': 'Core',
                'nexus_category': 'Alpha', 'rank': rank, **({'fileid': mid * 10, 'file_name': f'f{mid}.7z', 'has_contents': True,
                'plugins': [f'P{mid}.{ext}'], 'dlls': False} if seen else {})}
            cache = wjson(self.base / f'cache{i}.json', {'schema': src.CURATE_CACHE, 'texture_tier': '4K',
                'mods': {str(m): row(m, 'esp', True, m) for m in range(5000, 5000 + esps)} |
                        {str(m): row(m, 'esl', m < 7000 + ready, m) for m in range(7000, 7008)}, 'offsets': {}, 'exhausted': []})
            rep = src.curate_tier_batch(self.ctx, 2000, target_count=target, max_calls=40, global_first=False, slots_path=slots, cache_path=cache,
                texture_tier='4K', query_fn=lambda *_a, **_k: {}, files_fn=lambda mid, **_k: asked.append(mid) or [{'fileId': mid * 10,
                'name': f'f{mid}.7z', 'category': 'MAIN', 'version': '1', 'date': 1700000000}], contents_fn=lambda mid, _f, **_k: [f'P{mid}.esl'])
            with _st(self, i, target=target, ready=ready, esps=esps):
                ae(([7000 + n for n in range(target)], ready >= target, ready >= target),
                   ([e['modid'] for e in rep['entries']], not asked, rep['api_calls'] == 0))

    def test_prop_fbac9a7a_capacity_scans_records_of_flag_candidates_only(self):
        r, real = rng('fbac9a7a'), st.scan_formids
        for i in range(25):
            names, want, issues, odd = [], set(), set(), set()
            for p in [*(self.mo2 / 'mods').rglob('*.es?'), *(self.game / 'Data').glob('*.es?')]:
                p.unlink()
            for n in range(r.randint(1, 6)):
                name, mod, kind = f"P{n}{r.choice(('.esp', '.esm', '.esl'))}", r.random() < 0.6, r.choice(('ok', 'odd', 'bad'))
                data = b'JUNK' * 9 if kind == 'bad' else plugin_bytes([record('NPC_', 83888128 if kind == 'odd' else 2048, [])])
                put((self.mp('M') if mod else self.game / 'Data') / name, data)
                names.append(name)
                cand = mod and name.endswith('.esp')
                if cand and kind != 'bad':
                    want.add(name)
                if kind == 'bad':
                    issues.add(name)
                elif kind == 'odd' and cand:
                    odd.add(name)
            self.profile_files(modlist='+M\n', plugins=''.join(f'*{n}\n' for n in names))
            with _st(self, i, names=names), po(st, 'scan_formids', se=real) as scan:
                res = st.capacity(self.ctx)
                ae(((want, issues, len(names) - len(issues)), (odd, set())),
                   (({c.args[0].name for c in scan.call_args_list}, {x['plugin'] for x in res['issues']}, sum(res['counts'].values())),
                    ({c['plugin'] for c in res['candidates'] if c['reason'] == 'FORMID_SCAN_FAILED'}, odd & set(res['merge_candidates']))))

    @unittest.skipUnless(Path('C:\\Windows\\Microsoft.NET\\Framework64\\v4.0.30319\\csc.exe').is_file(), 'Framework64 C# 5 compiler unavailable')
    def test_prop_b8c68350_launcher_preview_is_never_clamped_to_the_desktop(self):
        app, out = self.base / 'DragonBreak.exe', self.base / 'pictures'
        call = lambda *a: subprocess.run([str(x) for x in a], cwd=ROOT, capture_output=True, text=True, errors='replace', timeout=CHILD_LIMIT)
        if (pre := os.environ.get('MODOPS_PREBUILT_EXE')) and Path(pre).is_file():
            shutil.copy2(pre, app)
            built = subprocess.CompletedProcess([], 0, '', '')
        else:
            built = call('powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass',
                         '-File', ROOT / 'tools/launcher/build.ps1', '-OutputFile', app, '-NoManifest')
        ae(0, built.returncode, built.stdout + built.stderr)
        res = call(app, '--render', out, '192', 'run')
        ae((0, (2360, 1440)), (res.returncode, struct.unpack('>II', rbytes(out / 'run-zh-192.png')[16:24])), res.stderr)
        code = re.search('class PreviewCapture.*', rtxt(ROOT / 'tools/launcher/Runtime.cs'), re.S)[0]
        at(0 < code.find('TopLevel = false') < code.find('SetWindowPos(form.Handle'))

    def test_prop_a857a1c4_flames_cast_waits_for_a_late_sheathe(self):
        import test_action_qa as _aq
        r = rng('a857a1c4')
        for i in range(12):
            delay = r.uniform(0.02, 0.39)

            class LateSheathe(_aq.PollingBridge):
                at = None
                dropped = False

                def request(self, command, **kw):
                    if command == 'flames':
                        self.at = self.clock.monotonic()
                    elif not self.dropped and self.at is not None and self.clock.monotonic() - self.at >= delay:
                        self.dropped, self.state['weapon_drawn'] = True, False
                    return super().request(command, **kw)
            res, _, bridge = _aq.ActionQAOffline('run_actions').run_actions(bridge_factory=LateSheathe)
            with _st(self, i, delay=delay):
                ae(('PASS', True, True), (res['status'], bridge.dropped,
                    next(g for g in res['groups'] if g['name'] == 'flames')['during']['weapon_drawn']))

    def test_prop_098a2876_tool_exit_needs_two_empty_polls_in_a_row(self):
        r = rng('098a2876')
        for i in range(200):
            seq = [x for _ in range(r.randint(0, 5)) for x in [[]] * r.randint(0, 1) + [r.choice(([7], [7, 8], ValueError('unreadable'),
                subprocess.TimeoutExpired('tasklist', 1)))] * r.randint(1, 3)]
            clock, timeout = [0.0], r.randint(0, 20)
            got = modops._wait_tool_exit('Pandora.exe', timeout=timeout,
                pids_fn=M(side_effect=itertools.chain(seq, itertools.repeat([]))),
                sleep=lambda s: clock.__setitem__(0, clock[0] + s), monotonic=lambda: clock[0])
            with _st(self, i, seq=seq, timeout=timeout):
                ae((timeout > len(seq), min(len(seq) + 1, timeout)), (got, clock[0]))

    def test_prop_4dd7cda7_mcm_splash_yields_to_the_next_page_only_on_screen_doubt(self):
        import test_t20_qa as _t20
        ui, r = _t20.ui, rng('4dd7cda7')
        for i in range(60):
            status, reason = r.choice(_jl(
                '[["UNVERIFIED","VISION_LOW_CONFIDENCE"],["UNVERIFIED","VISION_NO_VERIFIED_BACKEND"],["FAIL","VISION_WRONG_CHOICE"]]'))
            choice, lang = r.choice(('other', 'loading', 'error')), r.random() < 0.7
            pane, deferred = r.choice(('blank', 'list', 'option', 'still')), r.choice((None, []))
            page = [0.5 if pane == 'blank' else 40.0] * 144
            probe = list(page)
            probe[r.randint(1, 6) * 16 + (r.choice((2, 3)) if pane == 'list' else r.randint(5, 12))] += 0 if pane == 'still' else r.uniform(2, 50)
            (sender := _t20.FakeSender()).native = native = _t20.FakeNative()

            def judge(path, _prompt, _choices, want, **_k):
                if want == 'mcm_selected':
                    native.mcm_mode = True
                if 'mcm_page' in path and 'retry' not in path:
                    if want == 'screen_ok':
                        return {'status': status, 'reason': reason, 'backend': 'fake', 'answer': {'choice': choice, 'confidence': 0.7}}
                    if want == 'all_zh' and not lang:
                        return _jl('{"status":"FAIL","reason":"VISION_WRONG_CHOICE","backend":"fake","answer":{"choice":"some_english","confidence":0.9}}')
                return {'status': 'PASS', 'backend': 'fake', 'answer': {'choice': want, 'confidence': 0.97}}
            res = ui.run_ui_checks(sender, native, lambda l: {'path': f'fake/{l}.png', 'image': {'grid': probe if l == 'ui-mcm-page-probe' else page}},
                judge=judge, health_check=lambda: False, sleep=_no, phase='mcm', deferred_checks=deferred)
            for row, frame, extra, name, ro in deferred or ():
                ui.apply_ui_verdict(row, ui._recheck_verdict(frame, extra, lambda f: ui.ui_verdict(f, name, judge=judge),
                    distinct_extra=True, next_page=row.get('next_page_screenshot'), report_only=ro))
            row = next(c for c in res['checks'] if c['name'] == 'mcm_page')
            opened = pane in ('blank', 'list')
            doubt = (reason == 'VISION_LOW_CONFIDENCE' or status == 'FAIL') and choice != 'error'
            with _st(self, i, reason=reason, choice=choice, lang=lang, pane=pane, deferred=deferred is not None):
                ae(('PASS' if opened and doubt and lang else status if lang else 'FAIL', opened, 2 + opened),
                   (row['status'], 'next_page_screenshot' in row, sender.keys.count('Enter')))

    def test_prop_e170ae02_dodge_retries_twice_and_rhaegal_pin_installs(self):
        import test_t8a_combat_qa as _t8
        r = rng('e170ae02')
        for i, refusals in enumerate([0, 1, 2, 3, *(r.randint(0, 6) for _ in range(6))]):

            class Refusing(_t8.World):
                left = refusals

                def request(self, command, **kw):
                    if command == 'combat_dodge' and self.left:
                        self.left -= 1
                        self.fail.add('dodge_refused_once')
                    return super().request(command, **kw)
            with pn(_t8, 'World', Refusing):
                res, world, _ = _t8.run()
            row = _t8.rows(res)['tk_dodge']
            with _st(self, i, refusals=refusals):
                ae((refusals < 3, refusals >= 3, min(refusals + 1, 3)),
                   (row['status'] == 'PASS', row['reason'] == 'TK_DODGE_EVENT_REFUSED', world.calls.count('combat_dodge')))
        pins = rjson(ROOT / 'config/modops-rules.json')['fomod_choices']['80285:338780']
        steps = [('Choose Your Installation', 'Install Base Textures?', (opts := r.sample(['Yes', 'No', 'Later'], 3)))]
        ae([(['Install Base Textures? / Yes'], [f"0-{opts.index('Yes')}.txt"]), ('FomodEscalation', [])],
           [pinned_install(steps, p) for p in ({'1:2': pins}, {})])

    def test_prop_inv46_a_kill_inside_archive_receipt_never_blocks_the_next_compact(self):
        import test_smoke_compact as _sc
        r, real = rng('inv46'), os.replace
        for i, kill_at in enumerate([0, 1, 2, *(r.randint(0, 2) for _ in range(5))]):
            t, moved = _sc.CompactSmoke('_run_one'), []
            (t.setUp(), self.addCleanup(t.doCleanups))
            put(t.path, (original := _sc.fixture(compressed=r.random() < 0.5)))

            def killed(a, b):
                if Path(b).parent.name.startswith('restored-'):
                    if len(moved) == kill_at:
                        raise KeyboardInterrupt
                    moved.append(Path(b).suffix)
                return real(a, b)
            ae('COMPACTED', t._run_one()['status'])
            with pn(vfs.os, 'replace', killed), contextlib.suppress(KeyboardInterrupt):
                _sc.compact.restore_compacted(t.path)
            with _st(self, i, kill_at=kill_at):
                ae((['.json', '.orig'][:kill_at], original, 'COMPACTED', 'RESTORED', original),
                   (moved, rbytes(t.path), t._run_one()['status'], _sc.compact.restore_compacted(t.path)['status'], rbytes(t.path)))

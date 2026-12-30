import inspect, json, struct, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from fixture import FakeMO2, modops, put, pn, rbytes, rjson, rtxt, wjson, md, ae, ain, at, af
_jl = json.loads
_w = lambda path, data: put(path, data, '')
from _helpers import U32, bsa_file, group, plugin_bytes, record, sub, z
import modops_add as add, modops_finalscan as fs, modops_model_translate as mt, modops_size as R, modops_sources as src
import modops_stability as st, modops_translate as tr, modops_vfs_engine as vfs, modops_worldqa as wq
import test_m4_renewal_and_pipeline as _m4, test_smoke_translate as _t
DESC_EN = '0x800~A.esp|An expensive golden bowl\n0x801~A.esp|一個昂貴的金碗\n; 0x802~A.esp|A commented row\n0x803~A.esp|\n'

class DescIniGateTests(FakeMO2, unittest.TestCase):
    mod = _t.GapSmoke.mod
    profile = _t.GapSmoke.profile

    def weapon_plugin(self, text):
        return plugin_bytes([group('WEAP', record('WEAP', 2048, [sub('EDID', z('Id800')), sub('FULL', z(text))]))])

    def test_finalscan_counts_and_fails_on_english_desc_rows(self):
        self.mod('Base', {'A.esp': self.weapon_plugin('鐵劍'), 'Bowl_DESC.ini': DESC_EN})
        self.profile(['Base'], ['A.esp'])
        rep = fs.verify_final_winners(self.ctx)
        ae((False, 1, 0, 1), (rep['ok'], rep['counts']['desc_ini_english_left'], rep['counts']['english_left'], rep['desc_ini']['english_left']))
        self.mod('Base', {'Bowl_DESC.ini': DESC_EN.replace('An expensive golden bowl', '一個昂貴的碗')})
        rep = fs.verify_final_winners(self.ctx)
        at((True, 0) == (rep['ok'], rep['counts']['desc_ini_english_left']) and 'desc_ini_english_left' in modops.FINALSCAN_ZERO)

    def test_model_todo_queues_each_english_desc_row_once(self):
        _w((p := (self.base / 'M/Bowl_DESC.ini')), DESC_EN + '0x804~A.esp|An expensive golden bowl\n')
        ae((2, 1), (len(tr.desc_ini_report((winners := {'bowl_desc.ini': ('Desc Mod', p), 'sub/deep_desc.ini': ('Desc Mod', p)}),
            limit=None)['samples']), len(tr.desc_ini_report(winners, limit=1)['samples'])))
        todo = mt._mod_todo(SimpleNamespace(gaps=[], parsed=[], winners=winners), known={}, index=None)
        ae(([('An expensive golden bowl', 'Desc Mod')], [], []), ([(r['en'], r['mod']) for r in todo], mt._mod_todo(SimpleNamespace(gaps=[], parsed=[],
            winners=winners), known={'An expensive golden bowl': '金碗'}, index=None), mt._mod_todo(SimpleNamespace(gaps=[], parsed=[]), known={},
            index=None)))
MCMU = '[General]\r\nbOverwriteInvalidScripts = 1\r\n\r\n[Language]\r\n# Format for the rename menu title.\r\n' + ''.join((f'{k}_English = {v}\r\n{k}_Chinese = 中文\r\n{k}_French = Fr {k}\r\n' for k, v in (('RenameMenu', 'Rename: %s'), ('AutoSort', '+ Auto sort'), ('DisableMenu', '+ Disable menu'), ('EnableMenu', '+ Enable menu'), ('PlaceFirst', '> Place first'), ('PlaceAfter', '> Place after: %s'), ('ResetWarning', 'Choose whether to fully reset.'), ('ResetWarningAll', 'Full reset'), ('ResetWarningMarkers', 'Rebuild indexing'))))
HW = {'width': 1920, 'height': 1080, 'refresh_hz': 60, 'vrr': None, 'gpu': 'AMD', 'vram_mib': 8192, 'cpu_cores': 8, 'ram_bytes': 32 * 2 ** 30}

class McmUnlockedLanguageTests(FakeMO2, unittest.TestCase):

    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir()
        for rel, text in {'Engine/SKSE/Plugins/EngineFixes.toml': '[Patches]\n', 'Display/SKSE/Plugins/SSEDisplayTweaks.ini': '[Render]\n'}.items():
            _w(self.mp(rel), text)

    def test_tune_writes_cht_english_keys_and_keeps_other_languages(self):
        _w(self.mp('MCMU/SKSE/Plugins/MCM-Unlocked.dll'), b'x')
        _w((ini := self.mp('MCMU/SKSE/Plugins/MCM-Unlocked.ini')), MCMU)
        modops.write_text(self.pf('modlist.txt'), '+MCMU\n+Engine\n+Display\n')
        st.tune(self.ctx, hardware=HW)
        text = rbytes(ini).decode('utf-8')
        ae(9, len((cht := json.loads((Path(st._modops().ROOT) / 'config/cht-skse-ui.json').read_text('utf-8'))['mcm_unlocked'])))
        for k, v in cht.items():
            ain(f'{k} = {v}\r\n', text)
            ae(v.count('%s'), MCMU.split(f'{k} = ', 1)[1].split('\r\n', 1)[0].count('%s'), k)
        ae([l for l in MCMU.splitlines() if '_English' not in l and 'bOverwrite' not in l], [l for l in text.splitlines() if '_English' not in l
            and 'bOverwrite' not in l])
        ain('bOverwriteInvalidScripts = 0', text)
        first = rbytes(ini)
        res = st.tune(self.ctx, hardware=HW)
        at(first == rbytes(ini) and (not any((f['changed'] for f in res['files'] if f['path'] == str(ini)))))

    def test_no_mcm_unlocked_writes_nothing(self):
        modops.write_text(self.pf('modlist.txt'), '+Engine\n+Display\n')
        st.tune(self.ctx, hardware=HW)
        ae([], list(self.mo2.rglob('MCM-Unlocked.ini')))

def _modal_plugin(edid='XQ_MsgIntro', modal=1, sge=1, script=b'XQ_Script'):
    vmad = struct.pack('<HHH', 5, 2, 1) + struct.pack('<H', len(script)) + script + b'\x01\x00\x00'
    return plugin_bytes([group('MESG', record('MESG', 2048, [sub('EDID', z(edid)), sub('DNAM', U32(modal))])), group('QUST', record('QUST', 2049,
        [sub('EDID', z('XQ_Quest')), sub('VMAD', vmad), sub('DNAM', struct.pack('<HBB', sge | 256, 0, 0) + b'\x00' * 8)]))])

def _funcs(depth=2, prop='XQ_MsgIntro', root='OnInit'):
    chain = [root] + [f'Hop{i}' for i in range(1, depth + 1)]
    rows = [(a, [(23, [b, 'self', '::NoneVar'])], [], []) for a, b in zip(chain, chain[1:])]
    return ([*rows, (chain[-1], [(23, ['Show', f'::{prop}_var', '::temp0'])], [], [])], [])

class StartupModalGateTests(FakeMO2, unittest.TestCase):

    def run_gate(self, files, funcs=None, mods=('Modal',)):
        for rel, data in files.items():
            _w(self.mp('Modal') / rel, data)
        with pn(tr, '_pex_parse', lambda data: funcs or _funcs()):
            return [r['problem'] for r in vfs.audit_live_counterexamples(self.mo2 / 'mods', list(mods)) if r['id'] == 'CE-L9']

    def test_intro_modal_reached_from_startup_event_fires_loose_and_bsa(self):
        ae(['Modal.esp: XQ_Script shows a modal intro MESG at startup'], self.run_gate({'Modal.esp': _modal_plugin(), 'scripts/XQ_Script.pex': b'PEX'}))
        self.mp('Modal/scripts/XQ_Script.pex').unlink()
        ae(1, len(self.run_gate({'Modal.bsa': bsa_file({'scripts/xq_script.pex': b'PEX'})}, funcs=_funcs(0, root='OnUpdate'))))

    def test_counterexamples_stay_silent(self):
        pex = {'scripts/XQ_Script.pex': b'PEX'}
        for name, plugin, funcs in (('notification MESG', _modal_plugin(modal=0), None), ('quest not start-game-enabled', _modal_plugin(sge=0), None),
            ('three hops', _modal_plugin(), _funcs(3)), ('not an intro', _modal_plugin(edid='XQ_MsgHire'), _funcs(prop='XQ_MsgHire')), ('menu event',
            _modal_plugin(), _funcs(root='OnActivate')), ('script not on the quest', _modal_plugin(script=b'XQ_Other'), None)):
            with self.subTest(name):
                ae([], self.run_gate({'Modal.esp': plugin, **pex}, funcs))
        ae([], self.run_gate({'Modal.esp': _modal_plugin(), **pex}, mods=()))
        self.mp('Modal/Modal.esp').rename(self.mp('Modal/ModOps - CHT Fill - Modal.esp'))
        ae([], self.run_gate(pex))
        real = vfs.read_json_or

        def allow(p, d=None):
            return _jl('{"startup_modal_allowlist":[{"plugin":"Modal.esp","script":"xq_script","reason":"t"}]}') if Path(p).name == 'log-gate-allowlists.json' else real(p, d)
        self.mp('Modal/ModOps - CHT Fill - Modal.esp').rename(self.mp('Modal/Modal.esp'))
        with pn(vfs, 'read_json_or', allow):
            ae([], self.run_gate(pex))

    def test_live_allowlist_entries_carry_reasons(self):
        rows = json.loads((Path(st._modops().ROOT) / 'config/log-gate-allowlists.json').read_text('utf-8'))['startup_modal_allowlist']
        at(rows and all((r.get('plugin') and r.get('script') and r.get('reason') for r in rows)))
OAR = 'meshes/actors/character/animations/OpenAnimationReplacer/Pack/{}/config.json'

class OarRequiredPluginTests(FakeMO2, unittest.TestCase):

    def gate(self, enabled):
        return [r['problem'] for r in vfs.audit_live_counterexamples(self.mo2 / 'mods', enabled) if r['id'] == 'CE-L10']

    def test_required_plugin_needs_a_winning_dll_literal(self):
        _w(self.mp('OAR/SKSE/Plugins/OpenAnimationReplacer-Math.dll'), b'MZ..OpenAnimationReplacer-Math\x00..')
        _w(self.mp('Math/') / OAR.format('a'),
            json.dumps(_jl('{"conditions":[{"condition":"Compare","requiredPlugin":"OpenAnimationReplacer-Math"}]}')))
        _w(self.mp('Ray/') / OAR.format('b'), json.dumps(_jl('{"conditions":[{"requiredPlugin":"Open Animation Replacer - RaySense"}]}')))
        _w(self.mp('User/') / OAR.format('c').replace('config.json', 'user.json'), '{"requiredPlugin": "Missing Plugin"}')
        ae(([], ['Open Animation Replacer - RaySense'], ['Missing Plugin'], 1), (self.gate(['OAR', 'Math']),
            [p.split("'")[1] for p in self.gate(['OAR', 'Math', 'Ray'])], [p.split("'")[1] for p in self.gate(['OAR',
            'User'])], len(self.gate(['Math']))))

class RuntimeBlocklistTests(FakeMO2, unittest.TestCase):

    def test_gog_only_file_names_are_bad_runtime(self):
        for txt, bad in _jl((
            '[["EAE 3.0.4 - GOG",true],["GOG version",true],["Steam and GOG",false],["1.7.104 (also GOG'
            ')",false],["GOGGLES",false],["GOG and Steam",false],["Not for GOG",false],["For personal u'
            'se only",false],["SE only",true]]'
        )):
            with self.subTest(txt):
                ae(bad, src._bad_rt(txt))

    def test_blocked_modids_and_names_never_curate_or_enable(self):
        at({'166751', '97221', '175514', '71123', '63725', '145164', '152794', '52963', '44010', '86467', '21703', '34148', '39412', '34620', '47377',
            '135771'} <= set((cfg := rjson(src.RENEWAL_SLOTS_FILE))['blocked_modids']) and all(cfg['blocked_modids'].values()))
        blocked = src.blocked_fn()
        for e, want in _jl((
            '[[{"modid":166751},true],[{"modid":12604},false],[{"name":"steel oath","modid":null},true]'
            ',[{"repo":"Exit-9B/MapMarkerFramework"},true],[{"name":"Steel Oath Patch"},false],[{},fals'
            'e]]'
        )):
            with self.subTest(e):
                ae(want, blocked(e))
        for n in ('dMenu NG', 'Keep Me'):
            md(self.mp(n))
        modops.write_profile(self.ctx, [self.entry('dMenu NG', modid=166751), self.entry('Keep Me', modid=12604)])
        at('-dMenu NG' in (rows := rtxt(self.pf('modlist.txt')).splitlines()) and '+Keep Me' in rows, rows)

    def test_run29c_input_hijack_orphan_and_superseded_mods_are_excluded(self):
        at({'60878', '168593', '86467'} <= set((cfg := rjson(src.RENEWAL_SLOTS_FILE))['blocked_modids'])
            and 'One Click Power Attack NG active' not in cfg['blocked_modids']['86467'])
        pats = src._excl(cfg, _jl('[{"name":"BFCO - Attack Behavior Framework 3.100.11","enabled":true}]'))
        for name, bad in _jl((
            '[["One Click Power Attack NG",true],["One Click Power Attack",true],["(Superseded) Leviath'
            'an Animations - Sprint",true],["First Person Combat Animations Overhaul (superceded)",true'
            '],["BFCO - Attack Behavior Framework 3.100.11",false],["Witcher-Style Power Attack Animati'
            'on",false],["Leviathan Animations II - Sprint 2.4",false]]'
        )):
            with self.subTest(name):
                ae(bad, any((p.search(name) for p in pats)))
SP = 'SKSE/Plugins/SkyPatcher/weapons/WACCF.ini'

class SkyPatcherWiringTests(FakeMO2, unittest.TestCase):

    def test_go_writes_enables_and_retires_the_overlay(self):
        md(self.ctx.profile_dir)
        _w(self.mo2 / 'mods/WACCF' / SP,
            'filterByWeapons=Skyrim.esm|0x12EB7:fullName=~Iron Sword~\n; filterByWeapons=x:fullName=~Comment~\nfilterByWeapons=Skyrim.esm|0x1:fullName=~鐵劍~\n')
        modops.write_text((ml := self.pf('modlist.txt')), '# header\n+WACCF\n')
        ae(((['CE-L3'], 1), ['# header', '+' + modops.SP_NAMES_MOD, '+WACCF']), (([r['id'] for r in vfs.live_counterexamples(self.ctx)],
            len(modops.go_skypatcher_names(self.ctx))), rtxt(ml).splitlines()))
        ae(('; filterByWeapons=x:fullName=~Comment~\nfilterByWeapons=Skyrim.esm|0x1:fullName=~鐵劍~\n', []), (rtxt(self.mp(modops.SP_NAMES_MOD) / SP),
            vfs.live_counterexamples(self.ctx)))
        modops.go_skypatcher_names(self.ctx)
        ae(2, rtxt(ml).count('+'))
        modops.write_text(ml, '# header\n+' + modops.SP_NAMES_MOD + '\n-WACCF\n')
        ae(([], ['# header', '-WACCF'], []), (modops.go_skypatcher_names(self.ctx), rtxt(ml).splitlines(),
            list(self.mp(modops.SP_NAMES_MOD).rglob('*.ini'))))
        ain('go_skypatcher_names(ctx)', inspect.getsource(modops.go_cht_fill))
HEAD = "plugin OpenAnimationReplacer.dll (00000001 OpenAnimationReplacer 03020010) loaded correctly (handle 2)\nplugin Ahzaab's Plugin.dll (00000001 x 01) loaded correctly (handle 1)\n"
OPEN8 = HEAD + 'dispatch message (5) to plugin listeners\nsending message type 5 to plugin 1\ndispatched message.\ndispatch message (8) to plugin listeners\nsending message type 8 to plugin 1\nsending message type 8 to plugin 2\n'

class DataLoadedTests(FakeMO2, unittest.TestCase):

    def test_frame_close_and_stall_attribution(self):
        at({'plugin': 'OpenAnimationReplacer.dll', 'handle': 2} == st._data_loaded_stall(OPEN8)
            and st._data_loaded_stall(OPEN8 + 'dispatched message.\n') is None)
        ae((False, '2'),
            st._dispatch8((nested := (OPEN8 + 'dispatch message (77) to plugin listeners\nsending message type 77 to plugin 1\ndispatched message.\n'))))
        ae((True, '2'), st._dispatch8(nested + 'dispatched message.\n'))
        ae((True, '2'), st._dispatch8(OPEN8.replace('sending message type 8 to plugin 2\n',
            'dispatch message (0) to plugin listeners\nsending message type 8 to plugin 2\n') + 'dispatched message.\n'))
        ae(((False, None), "Ahzaab's Plugin.dll"), (st._dispatch8(HEAD + 'dispatch message (5) to plugin listeners\n'),
            st._data_loaded_stall(OPEN8.replace('plugin 2\n', 'plugin 1\n').rsplit('sending', 1)[0])['plugin']))
        _w((log := (Path(self.ctx.ini) / 'SKSE/skse64.log')), OPEN8)
        af(st._data_loaded(self.ctx, 0))
        _w(log, OPEN8 + 'dispatched message.\n')
        at((st._data_loaded(self.ctx, 0) and (not st._data_loaded(self.ctx, log.stat().st_mtime + 60)))
            and (run := inspect.getsource(wq._run)).index('stop_run("KDATALOADED_STALL"') < run.index('stop_run("MAIN_MENU_TIMEOUT"'))

class G7GateFixTests(FakeMO2, unittest.TestCase):

    def test_multi_runtime_gog_lines_are_not_gog_only(self):
        for txt, bad in _jl((
            '[["Compatible with SE, AE, and GOG",false],["NG (SE/AE/GOG/VR)",false],["AE / SE / GOG",fa'
            'lse],["1.5.97 / 1.6.640 / 1.6.1170 / GOG",false],["Works on SE and GOG",false],["EAE 3.0.4'
            ' - GOG",true],["MyMod SE - GOG",true],["GOG version",true]]'
        )):
            with self.subTest(txt):
                ae(bad, bool(add.BAD_RUNTIME.search(txt)))

    def test_dispatch8_depth2_early_return_and_custom_type8(self):
        ae((True, '1'),
            st._dispatch8(OPEN8 + 'dispatch message (100) to plugin listeners\nsending message type 100 to plugin 1\ndispatch message (3) to plugin listeners\ndispatched message.\nsending message type 8 to plugin 1\n' + 'dispatched message.\n'))
        ae((False, '2'),
            st._dispatch8((custom := (OPEN8 + 'dispatch message (8) to plugin listeners\nsending message type 8 to plugin 1\ndispatched message.\n'))))
        ae((True, '2'), st._dispatch8(custom + 'dispatched message.\n'))

    def test_dispatch8_same_type_early_return_and_init_complete(self):
        e = 'dispatched message.\n'
        ic, hd, rt = 'init complete\n', 'hooked dinput\n', 'Reading translations from Interface\\Translations\\foo.txt\n'
        def d(t): return f'dispatch message ({t}) to plugin listeners\n'
        def s(t, *hs): return ''.join(f'sending message type {t} to plugin {h}\n' for h in hs)
        toks = {'H': HEAD, 'O': OPEN8, 'I': ic, 'D': hd, 'R': rt, 'e': e,
                'U': 'SKSE64 runtime: initialize (version = 2.3.1)\n', 'u': 'SKSE64 runtime: initialize\n'}
        def ev(spec):
            out = []
            for tk in spec.split():
                if tk in toks: out.append(toks[tk])
                elif tk.startswith('e*'): out.append(e * int(tk[2:]))
                elif tk.startswith('d'): out.append(d(int(tk[1:])))
                elif tk.startswith('s'):
                    t, hs = tk[1:].split(':')
                    out.append(s(int(t), *(int(x) for x in hs.split(','))))
            return ''.join(out)
        for spec, exp in _jl((
            '[["H d0 s0:1,2 d0 d0 s0:3 e d8 s8:1,3 e",[true,"3"]],["H d0 s0:1,2 d0 d0 s0:3 e d8 s8:1,3",[false,"3"]],'
            '["U H d0 s0:1,2 d0 d0 s0:3 e d8 s8:1,3 e",[false,null]],["U H d0 s0:1,2 d0 d0 s0:3 e I D d8 s8:1,3 e",[true,"3"]],'
            '["H d0 s0:1,2 d0 s0:99 e d77 s77:1 d999 s77:2 e e d8 s8:1 e",[true,"1"]],'
            '["H d0 s0:1,2 d0 s0:99 e d77 s77:1 d999 s77:2 e d8 s8:1 e s0:3",[false,null]],'
            '["O d8 s8:3 e",[false,"2"]],["O d8 s8:3 e e",[true,"2"]],["O d8 s8:3 e d5 s5:1 e",[true,"3"]],'
            '["O d8 s8:3 e d5 s5:1 e s8:4",[false,"4"]],["u H d0 s0:1 d8 s8:1 e e",[false,null]],'
            '["u H d0 s0:1 d8 s8:1 e e I D d8 s8:1,2 e",[true,"2"]],'
            '["d0 s0:1 d0 s0:2 d0 s0:3 e d8 s8:1,2 e",[true,"2"]],[ "I d8 s8:1 d8 s8:2 d8 s8:3 e d5 s5:1 e",[true,"3"]],'
            '["I d8 s8:1,2 d8 s8:99,1 e d5 s5:1 e",[false,"2"]],["I d8 s8:1 d8 s8:2 d8 s8:99,1 e d5 s5:1 e",[false,"1"]],'
            '["I d8 s8:1,2 d8 s8:3 e R",[true,"3"]],["d99 s99:1 d0 s0:1 d0 s0:2 d0 s0:3 e e d8 s8:1 e",[true,"1"]],'
            '["d99 s99:1 d0 s0:1 d0 s0:2 d0 s0:3 e e d8 s8:1 e e",[false,null]],["I d8 s8:1 d99 e R",[true,"1"]],'
            '["I d0 s0:1 d0 e d8 s8:1 e R",[true,"1"]],["I d0 s0:1 d0 e d8 s8:1 e",[false,null]],'
            '["I d8 s8:3,1 d8 s8:3 d99 e s8:2 e R",[true,"2"]],["I d8 s8:3,1 d8 s8:3 d8 s8:4 e s8:2 e R",[true,"2"]],'
            '["I d0 s0:3,1 d0 s0:3 d99 e s0:2 e d8 s8:1 e R",[true,"1"]],["I d1 s1:6 d99 e d8 s8:1 e",[false,null]],'
            '["I d1 s1:6 d99 e d8 s8:1 e R",[true,"1"]],["I d8 s8:1 d99 s99:1,2 d8 s8:1 d5 e d99 s99:2 e e R",[true,"1"]],'
            '["I d8 s8:1 d8085 s8085:2 d5 s5:5 d5 s5:1 e d5 s5:3 e e d0",[false,"1"]],'
            '["I d8 s8:4 d8 s8:4 d5 e s8:3 e R",[true,"3"]],["I d8 s8:5 d8 s8:4 d8 s8:3 d8 e*3 d4",[true,"5"]],'
            '["O d100 s100:1 d3 e e",[false,"2"]],["O d1 s1:1 d0 s0:6 d0 s0:1 d99 e s0:3 e*3",[false,"2"]],'
            '["I d8 s8:3 d8 s8:5,3 d8 s8:1 e s8:5,4 e d5 s5:4 e",[true,"4"]],["O d0 e d8085 s8085:58 e",[false,"2"]],'
            '["I d2 s2:4 d100 e d8 s8:1,58 d0 e e R",[true,"58"]],[ "I d8 s8:3 d99 s8:4 d5 s5:5 d5 s5:1 e e",[false,"4"]],'
            '["H d8 s8:1 d100 s8:2 d1 s1:1 d0 s0:6 d0 s0:1 d99 e s0:3 e*3",[false,"2"]],'
            '["I d8 s8:1 d5 s5:2 d5 s5:3 d0 e s5:3 e e",[false,"1"]],[ "I d8 s8:1 d5 s5:2 d5 s5:3 d5 s5:4 e s5:3 e e",[false,"1"]],'
            '["I d0 s0:3 d0 s0:3 d1 e d8 s8:1 e R",[true,"1"]],[ "I d0 s0:1 d8 s8:1 e e D d8 s8:1 d5 s5:2 d5 s5:3 d0 e s5:3 e e",[false,"1"]],'
            '["I d8 s8:1 d8 s8:1 e d5 s5:2 d5 s5:3 d0 e s5:3 e e",[false,"1"]],[ "I d6 s6:1 d6 s6:1 e d8 s8:58 e R",[true,"58"]],'
            '["I d8 s8:4 d2 s2:1 d2 s2:1 e s8:6 e",[true,"6"]],[ "I d8 s8:1 d8 s8:1 s8:2 d99 s99:1 e e R",[true,"2"]],'
            '["I d8 s8:1 d8 e d5 s5:2 d5 s5:3 d5 s5:4 e s5:3 e e",[false,"1"]],[ "I d77 s77:1 d5 s5:2 d8 e d5 s5:6 d1 e*3 d8 e",[false,null]],'
            '["I D d1 s1:99 d1 s1:3 d8 s1:3 e d8 e",[false,null]],["I d0 s0:53 d0 s0:99,53 e d8 s8:1 e",[false,null]],'
            '["I d6 s6:1 d1 s6:4 d8085 e d8 e R",[false,null]],["I d6 s6:1 d1 s6:4 d8085 e d8 e R d8 s8:58",[false,"58"]],'
            '["I d6 s6:2 d8 e d8 s8:5 d99 e e R d1 e d8 s8:1 d-1",[false,"1"]],'
            '["I d6 s6:58 d6 s6:58 d8 e d8 s8:1 d5 e d99 e R",[true,"1"]],[ "I d8 s8:2 d1 e d8 s8:58 d0 e e R",[true,"58"]],'
            '["I d8 s8:4 d8 s8:3 e d99 e R",[true,"3"]],[ "I d6 s6:1 d1 s6:4 d8085 e d8 e D d0 d1 e",[false,null]],'
            '["I d1 s1:4 d6 e d8 s8:2 d0 e e R",[true,"2"]],[ "I d1 s1:4 d6 e d8 s8:2 d0 e e R d8",[true,"2"]],'
            '["I d1 s1:4 d6 e d8 s8:2 d0 e e R d8 s8:99 e",[true,"2"]],[ "I d77 s77:1 d5 s5:2 d8 e d5 s5:6 d1 e*3 d8 e R",[false,null]],'
            '["I d6 s6:1 d8 s8:9 e s6:4 d5 e d8 s8:2 e d1 e R d99 s99:1 d1 e d8 s8:58",[false,"58"]],'
            '["I d6 s6:1 d8 s8:9 e s6:4 d5 e d8 s8:2 e d1 e R d99 s99:1 d1 e d8 s8:58 e R",[true,"58"]],'
            '["I D d0 R d8 s8:1 d99 s99:9 d8 e d8 s8:37 d99 s99:6,11,16 e d6",[false,"37"]],'
            '["I D d8 s8:2 d1 s1:15 d8 s8:5 d8 s8:4 e*3 d5 s5:1",[false,"2"]],'
            '["I D d8 s8:2 d1 s1:15 d8 s8:5 d8 s8:4 e*3 d5 s5:1 e",[false,"2"]],'
            '["I D d8 s8:1 d99 s8:2 d8 s8:5 d8 s8:4 e e d5 s5:1 e",[false,"2"]],'
            '["I d1 s1:4 d6 e d8 s8:2 d0 e e R d8 s8:58 d1 s1:1 d2 s2:1",[false,"58"]],'
            '["I d1 s1:4 d6 e d8 s8:2 d0 e e R d8 s8:58 d1 s1:1 d2 s2:1 e*3",[true,"2"]],'
            '["I d2 s2:1 d2 s2:2 s2:3,3 e d8 s8:1 e",[false,null]],'
            '["I d2 s2:1 d2 s2:2 d77 s77:1 d2 s2:1 e e d98 s98:1 e s2:3,3 e d8 s8:1 e",[false,null]]]'
        )):
            ae(tuple(exp), st._dispatch8(ev(spec)), spec)
        def ds(t, k): return d(t) + s(t, k)
        def rep(fn, n): return ''.join(fn(i) for i in range(n))
        def wrap(body, base, n, fn):
            for i in reversed(range(n)):
                body = ds(base + i, 1) + ds(base + i, 2) + body + fn(i)
            return body
        def asc(b, n): return rep(lambda i: ds(b + i, 1) + ds(b + i, 2), n) + e * n
        def unw(b, m): return ''.join(s(b + i, 99) + e for i in range(m, -1, -1))
        def keep(b, n): return rep(lambda i: ds(b + i, 77) + e, n)
        br = asc(100, 9) + e * 9
        for text, exp in (
            (ic + rep(lambda k: ds(0, k + 1), 100) + e * 2 + ds(8, 1) + e, (True, '1')),
            (ic + rep(lambda k: ds(8, k + 1), 100) + e * 2 + rt, (True, '1')),
            (ic + rep(lambda k: ds(0, k + 1), 26) + e + ds(8, 1) + (d(99) + e) * 30 + e, (True, '1')),
            (ic + rep(lambda k: ds(0, k % 3 + 1), 30) + e + ds(8, 1) + (d(99) + e) * 30 + e, (False, None)),
            (ic + d(8) + ''.join(s(8, k % 3 + 1) + d(8) for k in range(1, 20)) + s(8, 99) + e + (d(99) + e) * 30, (False, '2')),
            (ic + rep(lambda k: ds(8, k % 3), 30) + e * 15, (False, '0')),
            (ic + rep(lambda k: ds(0, k + 1), 6) + s(0, 1, 2, 3, 4) + e + s(0, 5, 6) + e + ds(8, 99) + e, (True, '99')),
            (ic + rep(lambda i: ds(70 + i, 1), 8) + rep(lambda k: ds(0, k + 1), 50) + s(0, *range(1, 41)) + e + s(0, *range(41, 51)) + e + e * 8 + ds(8, 99) + e, (True, '99')),
            (ic + ds(8, 1) + rep(lambda i: ds(i + 10, 1) + d(99) + e, 40) + d(500) * 0 + (d(500) + e) * 50, (False, '1')),
            (ic + hd + d(0) + rep(lambda i: s(0, i % 250 + 1), 2500) + e + d(8) + rep(lambda i: s(8, i % 250 + 1), 2500) + e, (True, '250')),
            (ic + hd + ds(8, 1) + ds(0, 1) + ds(0, 2) + e + s(8, 2) + br + s(8, 99), (False, '99')),
            (ic + ds(1, 1) + d(999) + br + ds(8, 7) + e + s(1, 99) + e + rt + ds(8, 58), (False, '58')),
            (ic + rep(lambda k: ds(0, k % 5 + 1), 1600) + e * 1600 + ds(8, 1) + e, (True, '1')),
            (ic + rep(lambda k: ds(0, k + 1), 120) + d(55) * 18 + s(0, 999) + e * 18 + ds(8, 99) + e + (d(99) + e) * 100 + rt, (True, '99')),
            (ic + hd + asc(100, 30) + unw(100, 10) + keep(100, 30) + ds(8, 58) + e + rt, (True, '58')),
            (ic + hd + (ds(70, 1) + d(999) + s(70, 2) + e) + asc(200, 28) + asc(300, 48) + unw(300, 12) + unw(200, 2) + keep(200, 28) + keep(300, 48) + ds(8, 58) + e + rt, (True, '58')),
        ):
            ae(exp, st._dispatch8(text))
        inner = wrap('', 100, 16, lambda i: (e if i % 2 == 0 else '') + s(100 + i, 99) + e)
        ae(((True, '58'), (False, '1')), (st._dispatch8(ic + hd + ds(8, 1) + inner + s(8, 58) + e), st._dispatch8(ic + hd + ds(8, 1) + inner)))
        ib = wrap(rep(lambda j: d(500 + j), 40) + rep(lambda j: ds(100 + j, 1) + e, 16), 200, 30, lambda i: e * (2 if i < 15 else 1))
        ae((True, '99'), st._dispatch8(ic + ds(8, 1) + d(999) + ib + s(8, 99) + e))
        pat = _jl('[2,1,2,1,1,1,1,1,2,2,2,1,2,2,1,2]')
        sub2 = (ds(99, 1) + d(88) + e) * 2
        in_a = wrap(rep(lambda i: d(100 + i), 16) + (ds(99, 1) + d(88) + e) * 24, 100, 16, lambda i: (e if pat[i] == 2 else '') + s(100 + i, 99) + e)
        in_b = wrap((d(99) + e) * 32, 100, 16, lambda i: (e if pat[i] == 2 else '') + sub2 + s(100 + i, 99) + e)
        ae(((False, '58'), (True, '58'), (True, '58')), (st._dispatch8(ic + hd + ds(8, 1) + in_a + s(8, 58)),
            st._dispatch8(ic + hd + ds(8, 1) + in_a + s(8, 58) + e), st._dispatch8(ic + hd + ds(8, 1) + in_b + s(8, 58) + e)))
        m11 = wrap(ds(400, 1) + rep(lambda k: ds(300, k + 1), 37) + e + s(400, 2) + e, 200, 36, lambda i: e * (2 if i < 16 else 1))
        ae((True, '99'), st._dispatch8(ic + ds(8, 1) + m11 + rep(lambda i: ds(200 + i, 99) + e, 36) + s(8, 99) + e))
        pt = _jl('[1,1,2,1,1,1,2,1,1,1,1,1]') * 2
        for n, tail in ((12, ''), (20, ''), (18, rep(lambda i: d(100 + i) + s(100 + i, 1, 2, 50) + e, 18))):
            body = wrap(rep(lambda i: ds(100 + i, 50) + d(88) + e, n), 100, n, lambda i: (e if pt[i] == 2 else '') + s(100 + i, 99) + e)
            ae(((True, '58'), (False, '58')), (st._dispatch8(ic + hd + ds(8, 1) + body + tail + s(8, 58) + e),
                st._dispatch8(ic + hd + ds(8, 1) + body + tail + s(8, 58))))
        pad18 = rep(lambda k: ds(900 + k, 1), 18)
        for pad, n, tgts, live in (('', 11, (1, 2, 7, 11), False), (pad18, 16, (1, 2, 7, 11), False),
                                   ('', 14, (1, 2, 10), True), ('', 25, (1, 2, 10), True), (pad18, 16, (1, 2, 10), True)):
            body = ''.join(ds(0, i) + ds(0, 500 + i) + e for i in range(1, n + 1))
            tl = (d(0) + s(0, *range(1, n + 1)) + e) if live else ''
            for tgt in tgts:
                rest = s(0, 999) + d(0) + s(0, *(j for j in range(1, n + 1) if j != tgt)) + e + e * (18 if pad else 0) + tl
                ae((True, '58'), st._dispatch8(ic + hd + pad + body + rest + ds(8, 58) + e))
        for nz in ('', 'plugin Noise.dll (00000001 Noise 01) loaded correctly (handle 7)\n'):
            fr = rep(lambda i: d(100 + i) + nz + s(100 + i, 1), 15)
            ae(([(True, '58'), (False, '2')], (True, '58')), ([st._dispatch8(ic + hd + ds(8, 58) + e + fr), st._dispatch8(OPEN8 + fr)],
                st._dispatch8(ic + hd + ds(8, 58) + e + ds(100, 1) + (d(999) + nz + e) * 25 + s(100, 2) + e)))

    def test_vfs_and_blocklist_edges(self):
        ae([False, True, False], [vfs._mcmu_overwrite_off(f'[General]\nbOverwriteInvalidScripts={v}\n') for v in ('off', 'false', '')])
        rows, extra = _funcs()
        empty = group('MESG', record('MESG', 2047, [sub('EDID', z('XQ_Blank')), sub('DNAM', b'')]))
        _w(self.mp('Modal/Modal.esp'), plugin_bytes([empty, _modal_plugin()[_modal_plugin().index(b'GRUP'):]]))
        _w(self.mp('Modal/scripts/XQ_Script.pex'), b'PEX')
        with pn(tr, '_pex_parse', lambda data: ([(a, [(o, [b, 'Self', c]) if b != 'Show' else (o, [b, x, c]) for o, (b, x, c) in ops], *r) for a, ops,
            *r in rows], extra)):
            ae(1, len([r for r in vfs.audit_live_counterexamples(self.mo2 / 'mods', ['Modal']) if r['id'] == 'CE-L9']))
        _w(self.mp('OAR/SKSE/Plugins/OpenAnimationReplacer-Math.dll'), b'MZ..OpenAnimationReplacer-Math\x00..')
        _w(self.mp('Math/') / OAR.format('a'), json.dumps(_jl('{"conditions":[{"requiredPlugin":"openanimationreplacer-MATH"}]}')))
        ae([], [r for r in vfs.audit_live_counterexamples(self.mo2 / 'mods', ['OAR', 'Math']) if r['id'] == 'CE-L10'])
        blocked = src.blocked_fn(_jl('{"blocked_modids":[12345,0],"blocked_names":["","Bad"]}'))
        ae(_jl('[true,false,true,false]'), [blocked(e) for e in ({'modid': 12345}, {'modid': 0}, {'name': 'bad'}, {'modid': 7})])
        rows = list(src._author_rows(_jl('{"trusted_github_authors":["abcdefskse"],"github_topics":{"skse":"2 UI, HUD, QoL"}}'), {}, [], [0], 10,
            lambda a: [{'full_name': 'abcdefskse/Thing'}] if a == 'abcdefskse' else []))
        ae(['1 Fixes, engine and SKSE frameworks'], [r['category'] for r in rows])

def _budget(base):
    (b := modops.GameLaunchBudget()).backup = base
    put(base / 'manifest.json', '{}')
    return b

class LaunchRetryTests(FakeMO2, unittest.TestCase):

    def test_budget_allows_exactly_one_retry_for_the_reason_the_qa_names(self):
        (b := _budget(self.base)).claim()
        with self.assertRaises(modops.ModopsError):
            b.claim()
        b.game_pids = {11}
        b.allow_retry('KDATALOADED_STALL', {'plugin': 'OpenAnimationReplacer.dll', 'handle': 167})
        b.claim()
        b.observe([22])
        ae((2, [22], 'KDATALOADED_STALL', [11]), (b.record()['launch_attempts'], b.record()['game_pids'], b.record()['retry']['reason'],
            b.record()['retry']['first_pids']))
        for call in (b.claim, lambda: b.allow_retry('KDATALOADED_STALL')):
            with self.assertRaises(modops.ModopsError):
                call()
        with self.assertRaises(modops.ModopsError):
            modops.GameLaunchBudget().allow_retry('KDATALOADED_STALL')

    def world(self, *results):
        md(self.ctx.profile_dir)
        self.ctx._go_launch_budget, it = (_budget(self.base), iter(results))

        def probe(ctx, holder=None, **_kw):
            ctx._go_launch_budget.claim()
            return {'status': 'UNVERIFIED', 'evidence': {}, 'game_closed': True, 'crash': None, 'keys_sent': 0, **next(it)}
        with pn(wq, 'live_world_probe', probe), pn(modops, 'game_save_backup', lambda ctx: None), pn(wq, 'prune_runs', lambda *a: None):
            out = wq.world_qa(self.ctx)
        return ([a['reason'] for a in out['attempts']], self.ctx._go_launch_budget.launch_attempts)

    def test_world_qa_relaunches_once_only_for_a_clean_stall(self):
        ae(((['KDATALOADED_STALL', 'WORLD_PASS'], 2), (['KDATALOADED_STALL', 'KDATALOADED_STALL'], 2)),
            (self.world((stall := _jl('{"reason":"KDATALOADED_STALL","stall":{"plugin":"OpenAnimationReplacer.dll","handle":167}}')),
            {'status': 'PASS', 'reason': 'WORLD_PASS'}), self.world(stall, stall)))
        for bad in ({'keys_sent': 3}, {'crash': {'log': 'c.log'}}, {'game_closed': False}, {'reason': 'MAIN_MENU_STALL'}):
            with self.subTest(bad):
                ae(1, len(self.world({**stall, **bad})[0]))

    def test_receipts_accept_two_launches_only_with_a_stall_retry(self):

        def ok(**v):
            return R.RECEIPT_GATES[2][2]({'schema': 'modops.verify.v1', 'result': 'VERIFY_PASS', 'game_closed': True, 'profile_restored': True, **v},
                lambda n: {})
        ae(_jl('[true,true,false,false,false]'), [ok(launch_attempts=1), ok(launch_attempts=2, retry={'reason': 'KDATALOADED_STALL'}),
            ok(launch_attempts=2), ok(launch_attempts=2, retry={'reason': 'X'}), ok(launch_attempts=3, retry={'reason': 'KDATALOADED_STALL'})])
        ain('budget.launch_attempts == 1 + (getattr(budget, "retry", None) is not None)', inspect.getsource(modops.run_one_game_stage))

class TierPromotionTests(_m4.Temp):

    def check(self, size, target, current):
        (d := (self.tmp / f'p{size}-{target}-{current}')).mkdir()
        for name, doc in _m4.receipts().items():
            wjson(d / name, {**doc, **({'size': size} if name == 'modops-size.json' else {})})
        return R.verify_tier_promotion_receipts(d, target, verified_max=current, catalogue_sha256=_m4.SHA)

    def test_receipts_at_the_target_size_promote_in_whole_steps(self):
        ae([('PASS', 4000), ('PASS', 2000)], [(r['status'], r['verified_max']) for r in (self.check(4000, 4000, 1500), self.check(2000, 2000, 1500))])
        for size, target, current in _jl('[[3500,4000,1500],[4000,4000,1250],[1500,1500,1500],[1000,1000,1500]]'):
            with self.subTest((size, target, current)):
                ae(('FAIL', current), ((r := self.check(size, target, current))['status'], r['verified_max']))

class GrassFingerprintStabilityTests(FakeMO2, unittest.TestCase):

    def setUp(self):
        super().setUp()
        self.ctx.catalogue = self.base / 'catalog.json'
        modops.write_json(self.ctx.catalogue, {'schema': 'modops.catalog.v1', 'entries': [], 'grass_generator': {'backend': 'fasterngio',
            'version': '1.6', 'url': 'https://github.com/panthuncia/FasterNGIO/releases/download/1.6/FasterNGIO-Windows.zip', 'sha256': 'a' * 64, 'exe_sha256': 'b' * 64, 'output_mod': 'Grass Cache', 'reject': 'cpu', 'placement': 'vanilla', 'empty_cells': 'write', 'seasons': 'auto', 'worlds': ['all']}})
        _w(self.mp('ModA/ModA.esp'), b'x')
        _w(self.ini / 'Skyrim.ini', '[General]\nsLanguage=ENGLISH\n')
        self.order(['ModA'], ['ModA.esp'])

    def order(self, mods, plugins):
        _w(self.pf('modlist.txt'), ''.join((f'+{m}\n' for m in reversed(mods))))
        _w(self.pf('plugins.txt'), '*Skyrim.esm\n' + ''.join((f'*{p}\n' for p in plugins)))

    def fp(self):
        return st._grass_inputs(self.ctx, st._grass_config(self.ctx))[0]

    def test_text_and_lod_outputs_never_churn_the_fingerprint(self):
        before = self.fp()
        for mod, plugin in _jl((
            '[["ModOps - CHT Fill","ModOps - CHT Fill.esp"],["ModOps - CHT SkyPatcher Name Preserve",nu'
            'll],["DynDOLOD Output - E115","DynDOLOD.esp"],["xLODGen Terrain Output - E113",null]]'
        )):
            _w(self.mp(mod) / (plugin or 'meshes/a.nif'), b'x')
        self.order(_jl((
            '["ModA","ModOps - CHT Fill","ModOps - CHT SkyPatcher Name Preserve","DynDOLOD Output - E11'
            '5","xLODGen Terrain Output - E113"]'
        )), ['ModA.esp', 'ModOps - CHT Fill.esp', 'DynDOLOD.esp'])
        ae(before, self.fp())
        _w(self.mp('ModOps - CHT Fill/ModOps - CHT Fill.esp'), b'changed')
        ae(before, self.fp())
        _w(self.mp('GrassMod/GrassMod.esp'), b'g')
        self.order(['ModA', 'GrassMod', 'ModOps - CHT Fill'], ['ModA.esp', 'GrassMod.esp', 'ModOps - CHT Fill.esp'])
        at(before != self.fp())
        self.order(['ModA'], ['ModA.esp'])
        _w(self.ini / 'Skyrim.ini', '[General]\nuGridsToLoad=7\n')
        at(before != self.fp())

class DoneVisitsTextTests(unittest.TestCase):

    def test_visits_missing_text_names_its_writer(self):
        import modops_done
        at('not written by any module' not in inspect.getsource(modops_done))

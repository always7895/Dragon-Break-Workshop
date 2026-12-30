import json
from fixture import pm, po, put, rtxt, md, ae, af, at, ain
import ast, contextlib, hashlib, io, re, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
import fixture
import modops, modops_autodebug as cb, modops_c1 as c1
import modops_contracts_leaf as contracts, modops_decision_engine as pr, modops_finalscan as fs
import modops_loggates as lg, modops_size as size, modops_translate as tr
from test_smoke_install import fake_pe_skse_dll
from modops_shared import gv, mk, plk
_f0 = modops.ModopsError
_f1 = c1.fg_eval
_f2 = cb.section_header
_f3 = contracts.script_class
_f4 = size.resize_save_lock
_f5 = fs.script_leak_gate
_jl = json.loads

def _jt(s):
    return tuple(_jl(s))

def _eq(*a):
    ae(a[:(n := (len(a) // 2))], a[n:])

class L3AndFgTests(unittest.TestCase):

    def test_fg_ratio_with_interop_credit(self):
        fail = _f1((on := _jl('{"a":60,"b":60,"c":60}')), (off := _jl('{"a":80,"b":70,"c":65}')), interop_ms=1.0)
        ae(gv(fail, 'status recommend worst'), ('FAIL', 'fg-off', 1.253))
        _eq((ok := _f1(on, off, interop_ms=2.0))['status'], ok['recommend'], 'PASS', 'fg-on')

    def test_high_base_fps_falls_back_to_fg_off(self):
        ae(((out := _f1(_jl('{"a":150,"b":160,"c":170}'), _jl('{"a":130,"b":140,"c":150}')))['status'], *gv(out, 'reason recommend')),
            _jt('["PASS","FG_OFF_HIGH_BASE_FPS","fg-off"]'))
        _eq(_f1((slow := _jl('{"a":70,"b":75,"c":80}')), slow, refresh_hz=60)['ceiling_fps'], _f1(slow, slow, refresh_hz=60)['recommend'],
            _f1(slow, slow)['recommend'], 60, 'fg-off', 'fg-on')

    def test_missing_or_bogus_samples_unverified(self):
        for on in _jt('[{"a":60,"b":60},{"a":60,"b":true,"c":60},{"a":60,"b":0,"c":Infinity}]'):
            _eq((out := _f1(on, _jl('{"a":60,"b":60,"c":60}')))['status'], out['recommend'], 'UNVERIFIED', 'fg-off')

    def test_fg_ab_is_fg_eval_on_c1_trials(self):
        trial = lambda fg, fps: {'fg': fg, 'vistas': [{'key': k, 'frame_time': {'median_fps': v}} for k, v in fps.items()]}
        on = _jl('{"a":60,"b":60,"c":60}')
        off = _jl('{"a":80,"b":70,"c":65}')
        ae(((plain := c1.fg_ab(trial(True, on), trial(False, off), 1.25))['status'], *gv(plain, 'worst ceiling_fps')), ('FAIL', 1.333, None))
        credited = c1.fg_ab(trial(True, on), trial(False, off), 1.25, interop_ms=1.0)
        _eq({k: credited[k] for k in ('status', 'worst')}, c1.fg_ab(trial(False, on), trial(False, off), 1.25)['reason'],
            {k: _f1(on, off)[k] for k in ('status', 'worst')}, 'FG_STATE_NOT_PROVEN')
DEEP = 'Unhandled exception "EXCEPTION_ACCESS_VIOLATION" at 0x7FFB00001234 ntdll.dll+0001234\n\nPROBABLE CALL STACK:\n\t[ 0] 0x7FFB00001234 ntdll.dll+0001234\n\t[ 1] 0x7FFB00002234 KERNELBASE.dll+0002234\n\t[ 2] 0x7FF71E0A1234 SkyrimSE.exe+0A1234\n\t[ 3] 0x7FFB00003234 EngineFixes.dll+0003234\n\t[ 4] 0x7FFB00004234 ucrtbase.dll+0004234\n\t[ 5] 0x7FFB1C2D3E4F po3_Tweaks.dll+0012345\n\t[ 8] 0x7FFB1C2D3E4F Late.dll+0012345\n\nPOSSIBLE RELEVANT OBJECTS:\nRAX:\n\t[  12]\tTESObjectREFR(Name: `Chest`, FormID: 0x0A001234, File: `E.esp`)\n\nREGISTERS:\n\tRAX 0x0\n'

class AnchoredBisectTests(unittest.TestCase):

    def test_c1_frames_0_to_7_skip_engine_and_register_labels(self):
        _eq((_f2('RAX:'), _f2('R8:'), _f2('\tSTACK:')), (_f2('RFLAGS:'), _f2('EFLAGS:'), _f2('FLAGS:')), _f2('POSSIBLE RELEVANT OBJECTS:'),
            _jt('[null,null,null]'), _jt('[null,null,null]'), 'POSSIBLE RELEVANT OBJECTS')
        ae(((parsed := lg.parse_crashlogger_log(DEEP))['files'], parsed['formids'], len(parsed['frames'])), _jt('[["E.esp"],["0A001234"],7]'))

def plugin(name, kind='Optional', files=None, flags=''):
    files = files if files is not None else f"<file source='{name}/{name}.esp' destination='{name}.esp'/>"
    return f"<plugin name='{name}'><files>{files}</files>{flags}<typeDescriptor><type name='{kind}'/></typeDescriptor></plugin>"

def group(kind, *plugins, name='G'):
    return f"<group name='{name}' type='{kind}'><plugins order='Explicit'>{''.join(plugins)}</plugins></group>"

def step(*groups, name='S', visible=''):
    return f"<installStep name='{name}'>{visible}<optionalFileGroups>{''.join(groups)}</optionalFileGroups></installStep>"

def module(*steps, extra=''):
    return f"<config><moduleName>T</moduleName><installSteps order='Explicit'>{''.join(steps)}</installSteps><requiredInstallFiles><file source='core.esm' destination='core.esm'/></requiredInstallFiles>{extra}</config>"

class FomodSolverTests(unittest.TestCase):

    def run_fomod(self, xml, rules=None, blobs=None, entry=None, encoding='utf-8', **kw):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp, 'src')
            tgt = Path(tmp, 'out')
            md(src / 'fomod')
            tgt.mkdir()
            for rel in blobs or set(re.findall("source='([^']+)'", xml if isinstance(xml, str) else '')):
                put(src / rel, (blobs or {}).get(rel, rel.encode()))
            put(src / 'fomod/ModuleConfig.xml', xml if isinstance(xml, bytes) else xml.encode(encoding))
            answers = modops.assemble_fomod(src, tgt, rules or {}, entry or mk('name modid fileid sha256', 'Mod', 1, 2, 'c' * 64), **kw)
            return (answers, sorted((p.relative_to(tgt).as_posix() for p in tgt.rglob('*') if p.is_file() and p.name != 'core.esm')))

    def escalation(self, xml, **kw):
        with self.assertRaises(modops.FomodEscalation) as cm:
            self.run_fomod(xml, **kw)
        return cm.exception.payload

    def test_dtd_entities_and_size_refused(self):
        for doc in _jl('["<!DOCTYPE c [<!ENTITY x SYSTEM \'file:///c:/windows/win.ini\'>]><config>&x;</config>","<!doctype c><config/>","<!ENTITY a \'b\'><confi'
            'g/>"]'):
            for enc in _jl('["utf-8","utf-8-sig","utf-16"]'):
                with self.assertRaisesRegex(_f0, 'DTD_FORBIDDEN'):
                    self.run_fomod(doc, encoding=enc)
        with self.assertRaisesRegex(_f0, 'XML_TOO_LARGE'):
            self.run_fomod(b'<config>' + b' ' * (4 << 20) + b'</config>')

    def test_select_exactly_one_forced_or_escalated(self):
        _t0 = self.run_fomod
        ae(_jt('[["G / B"],["G / B"],["G / A"]]'), (_t0(module(step(group('SelectExactlyOne', plugin('A'), plugin('B', 'Recommended')))))[0],
            _t0(module(step(group('SelectExactlyOne', plugin('A', 'NotUsable'), plugin('B')))))[0],
            _t0(module(step(group('SelectExactlyOne', plugin('A'), plugin('B', 'CouldBeUsable')))))[0]))
        with self.assertRaisesRegex(_f0, 'CONTRADICTORY_REQUIRED'):
            _t0(module(step(group('SelectExactlyOne', plugin('A', 'Required'), plugin('B', 'Required')))))
        with self.assertRaisesRegex(_f0, 'NO_USABLE_OPTION'):
            _t0(module(step(group('SelectExactlyOne', plugin('A', 'NotUsable')))))

    def test_escalation_payload_is_keyed_over_the_full_group(self):
        esc = self.escalation(module(step(group('SelectAll', plugin('Core')), name='A'),
            step(group('SelectExactlyOne', plugin('CBBE'), plugin('UNP'), plugin('X', 'CouldBeUsable'), name='Body'), name='B')))
        ae(({k: esc[k] for k in contracts.FOMOD_KEY_FIELDS}, *gv(esc, 'phase kind group_type'), plk(esc['candidates'], 'name')),
            (mk('archive_sha256 step_idx group_name candidates_sha256', 'c' * 64, 1, 'Body', hashlib.sha256(b'CBBE\nUNP\nX').hexdigest()), 'S',
            'fomod_choice', 'SelectExactlyOne', ['CBBE', 'UNP']))

    def test_phase_r_lock_binds_full_group_and_may_pick_optional(self):
        ae(_jt('[["G / B"],["B.esp"]]'), self.run_fomod((xml := module(step(group('SelectExactlyOne', plugin('A', 'Recommended'), plugin('B')), name='S'))),
            (locked := (lambda lock: {'fomod_locks': {'1:2': {'S/G': lock}}}))({'candidates_sha256': (sha := modops.fomod_candidates_sha256(['A', 'B'])),
            'choice': ['B']})))
        with self.assertRaisesRegex(_f0, 'PRESET_STALE'):
            self.run_fomod(xml, locked({'candidates_sha256': 'd' * 64, 'choice': ['B']}))
        for bad in _jl('[["A","B"],["Z"],[]]'):
            with self.assertRaisesRegex(_f0, 'PRESET_INVALID'):
                self.run_fomod(xml, locked({'candidates_sha256': sha, 'choice': bad}))

    def test_at_most_at_least_all_any(self):
        _eq([], ['G / A', 'G / B'], self.run_fomod(module(step(group('SelectAtMostOne', plugin('A'), plugin('B')))))[0],
            self.run_fomod(module(step(group('SelectAtLeastOne', plugin('A', 'Recommended'), plugin('B', 'Recommended'), plugin('C')))))[0])
        self.escalation(module(step(group('SelectAtLeastOne', plugin('A'), plugin('B')))))
        self.escalation(module(step(group('SelectAtMostOne', plugin('A', 'Recommended'), plugin('B', 'Recommended')))))
        _eq(['A.esp', 'B.esp'], ['G / B', 'G / C'], self.run_fomod(module(step(group('SelectAll', plugin('A'), plugin('B')))))[1],
            self.run_fomod(module(step(group('SelectAny', plugin('A'), plugin('B', 'Required'), plugin('C', 'Recommended')))))[0])

    def test_runtime_compatible_dll_picks_1_7_104_instead_of_escalating(self):
        old = fake_pe_skse_dll('CBPC', runtime=1 << 24 | 6 << 16 | 1179 << 4)
        new = fake_pe_skse_dll('CBPC')
        answers, files = self.run_fomod(module(step(group('SelectExactlyOne', plugin('Skyrim 1.6.1170',
            files="<folder source='Old' destination='SKSE/Plugins'/>"), plugin('Skyrim 1.7', files="<folder source='New' destination='SKSE/Plugins'/>"),
            name='Version'))), blobs={'Old/cbp.dll': old, 'New/cbp.dll': new, 'core.esm': b'x'})
        _eq(['Version / Skyrim 1.7'], ['SKSE/Plugins/cbp.dll'], answers, files)

    def test_at_most_one_lock_may_choose_nothing(self):
        _t0 = self.run_fomod
        xml = module(step(group('SelectAtMostOne', plugin('A', 'Recommended'), plugin('B')), name='S'))
        sha = modops.fomod_candidates_sha256(['A', 'B'])
        _eq(_jt('[[],[]]'), _jt('[["G / B"],["B.esp"]]'), _t0(xml, (locked := (lambda choice: {'fomod_locks': {'1:2': {'S/G': {'candidates_sha256': sha,
            'choice': choice}}}}))([])), _t0(xml, locked(['B'])))
        for bad in _jl('[["A","B"],["B","B"],"B",[1]]'):
            with self.assertRaisesRegex(_f0, 'PRESET_INVALID'):
                _t0(xml, locked(bad))
        req = module(step(group('SelectAny', plugin('A', 'Required'), plugin('B')), name='S'))
        with self.assertRaisesRegex(_f0, 'PRESET_INVALID'):
            _t0(req, locked(['B']))
        ae(['G / A'], _t0(req, locked([]) | {'fomod_locks': {'1:2': {'S/G': {'candidates_sha256': sha, 'choice': ['A']}}}})[0])

    def test_runtime_compatible_dlls_escalate_or_skip(self):
        old = fake_pe_skse_dll('X', runtime=1 << 24 | 6 << 16 | 1179 << 4)
        new = fake_pe_skse_dll('X')
        esc = self.escalation((xml := module(step(group('SelectExactlyOne', plugin('Old',
            files=(dll := (lambda d: f"<folder source='{d}' destination='SKSE/Plugins'/>"))('Old')), plugin('New 1', files=dll('N1')),
            plugin('New 2', files=dll('N2')), name='Version')))), blobs=(blobs := mk('Old/x.dll N1/x.dll N2/x.dll core.esm', old, new, new, b'x')),
            archive_sha256='e' * 64)
        _eq((['New 1', 'New 2'], modops.fomod_candidates_sha256(_jl('["Old","New 1","New 2"]')), 'e' * 64, 'c' * 64), _jt('[[],[]]'),
            (plk(esc['candidates'], 'name'), *gv(esc, 'candidates_sha256 archive_sha256'), self.escalation(xml, blobs=blobs)['archive_sha256']),
            self.run_fomod(module(step(group('SelectAtMostOne', plugin('Old', files=dll('Old')), plugin('New 1', files=dll('N1')), name='Version'))),
            blobs={k: v for k, v in blobs.items() if not k.startswith('N2')}))

    def test_locks_resolve_through_choice_fileid_and_name(self):
        xml = module(step(group('SelectExactlyOne', plugin('A'), plugin('B')), name='S'))
        lock = {'S/G': {'candidates_sha256': modops.fomod_candidates_sha256(['A', 'B']), 'choice': ['B']}}
        for key, entry in _jl('[["1:7",{"name":"Mod","modid":1,"fileid":2,"fomod_choice_fileid":7}],["Mod",{"name":"Mod","modid":1,"fileid":2}]]'):
            _eq({'fomod_locks': lock}, ['G / B'], modops.install_rule_inputs({'fomod_locks': {key: lock}}, entry),
                self.run_fomod(xml, {'fomod_locks': {key: lock}}, entry=entry)[0])
        ae({}, modops.install_rule_inputs({'fomod_locks': {'1:9': lock}}, _jl('{"name":"Mod","modid":1,"fileid":2}')))

    def test_pre_lock_receipt_stays_current_only_when_answers_match(self):
        expected = {'fomod_plugins': ['p.esp'], 'fomod_locks': (lock := {'S/G': {'candidates_sha256': 'a' * 64, 'choice': ['B']},
            'T/G': {'candidates_sha256': 'b' * 64, 'choice': ['B']}, 'A/B/Sheath/Type': {'candidates_sha256': 'd' * 64, 'choice': ['X']},
            'Pick a/b': {'candidates_sha256': 'f' * 64, 'choice': ['Y']}})}
        at((current := modops.install_rule_inputs_current)((good := _jl('{"install_rule_inputs":{"fomod_plugins":["p.esp"]},"fomod":["G / B","Other / Z","G / B","B/Sheath/Type / X","Pick a/b / Y"]}')),
            expected) and current({'install_rule_inputs': expected}, expected))
        for bad in ({**good, 'fomod': _jl('["G / B","B/Sheath/Type / X","Pick a/b / Y"]')}, {**good, 'fomod': good['fomod'] + ['G / B']},
            {**good, 'fomod': good['fomod'] + ['G / D']}, {**good, 'fomod': None}, {**good, 'fomod': [123]}, {**good, 'install_rule_inputs': {}},
            {**good, 'install_rule_inputs': {**expected, 'fomod_locks': {}}}, {**good, 'install_rule_inputs': None}):
            af(current(bad, expected))
        af(current(_jl('{"install_rule_inputs":{},"fomod":["G / B","G / C"]}'),
            {'fomod_locks': {'S/G': {'candidates_sha256': 'a' * 64, 'choice': ['B']}, 'T/G': {'candidates_sha256': 'b' * 64, 'choice': ['C']}}}))
        for bad_lock in (None, {}, {'choice': ['B']}, {'candidates_sha256': 'Z' * 64, 'choice': ['B']}, {'candidates_sha256': 'a' * 64, 'choice': None},
            {'candidates_sha256': 'a' * 64, 'choice': {}}, {'candidates_sha256': 'a' * 64, 'choice': [1]},
            {'candidates_sha256': 'a' * 64, 'choice': ['A', 'A']}):
            af(current(_jl('{"install_rule_inputs":{},"fomod":[]}'), {'fomod_locks': {'S/G': bad_lock}}))
        af(current(_jl('{"install_rule_inputs":{},"fomod":["Options / Wrong"]}'),
            {'fomod_locks': {'Buffs/Debuffs/Options': {'candidates_sha256': 'a' * 64, 'choice': []}}}))
        at(current(_jl('{"install_rule_inputs":{},"fomod":[]}'), {'fomod_locks': {'S/G': {'candidates_sha256': 'a' * 64, 'choice': []}}})
            and (not current(_jl('{"install_rule_inputs":{},"fomod":["G / X"]}'), {'fomod_locks': {'S/G': {'candidates_sha256': 'a' * 64, 'choice': []}}}))
            and (not current(_jl('{"install_rule_inputs":{},"fomod":[]}'), {'fomod_locks': []}))
            and (not current(good, {**expected, 'fomod_locks': {**lock, 'S/G': {'candidates_sha256': 'a' * 64, 'choice': ['Q']}}}))
            and (not current(_jl('{"install_rule_inputs":{},"fomod":[]}'), {'fomod_choices': ['G / B']})))

    def test_preferences_and_wanted_plugins_resolve_before_escalation(self):
        self.escalation((xml := module(step(group('SelectExactlyOne', plugin('CBBE'), plugin('UNP'), name='Body')))))
        ae(_jt('[["Body / UNP"],["Body / CBBE"],["Body / UNP"]]'), (self.run_fomod(xml,
            _jl('{"fomod_preferences":[{"mod_glob":"Mod","group":"Body","option_substring":"UNP"}]}'))[0],
            self.run_fomod(xml, _jl('{"fomod_plugins":{"Mod":["CBBE.esp"]}}'))[0], self.run_fomod(xml,
            _jl('{"fomod_choices":{"1:2":["S / Body / UNP"]}}'))[0]))

    def test_invisible_step_never_queues_always_install(self):
        hidden = plugin('H',
            files="<file source='H/always.txt' destination='always.txt' alwaysInstall='true'/><file source='H/usable.txt' destination='usable.txt' installIfUsable='true'/>")
        _eq(_jl('["Base.esp","always.txt","usable.txt"]'), ['Base.esp'], self.run_fomod((xml := module(step(group('SelectExactlyOne',
            plugin('Base', 'Required', flags="<conditionFlags><flag name='hd'>On</flag></conditionFlags>")), name='One'),
            step(group('SelectAtMostOne', hidden, name='Hd'), name='Two', visible="<visible><flagDependency flag='hd' value='On'/></visible>"))))[1],
            self.run_fomod(xml.replace("value='On'/></visible>", "value='Off'/></visible>"))[1])
MODEL_MODULES = ('modops_models', 'modops_model_translate')

def imported(path):
    tree = ast.parse(rtxt(Path(path)))
    return {a.name.split('.')[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names} | {(n.module
        or '').split('.')[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}

class RunAndReplayTests(unittest.TestCase):

    def test_decision_engine_has_no_model_or_network_imports(self):
        tree = ast.parse(rtxt(Path(pr.__file__)))
        at(not [n for n in ast.walk(tree) if isinstance(n, ast.Name) and n.id in {'eval', 'exec', '__import__'}]
            and {'struct', 'modops_conflicts', 'modops_lstring'} == imported(pr.__file__)
            and (not imported(pr.__file__) & {*MODEL_MODULES, 'urllib', 'http', 'modops_translate'}))

    def test_leaf_imports_only_re_and_hosts_share_it(self):
        ae({'re'}, imported(contracts.__file__))
        at(fs.cc is contracts and tr._TAG is contracts.TAG and (tr._KANA is contracts.KANA)
            and (fs.load_order_master_digest is size.load_order_master_digest))

class KoreanAndSaveLockTests(unittest.TestCase):

    def test_hangul_is_kr_not_other(self):
        for text in _jl('["檔案 저장","ᄀ","ㄱ","ꥠ","ힰ"]'):
            at('KR' == _f3(text) and contracts.has_hangul(text))
        at(_f3("<font face='가'>龍裔 %s") is None)
        _eq(_jt('["JA","CHS",null]'), _jl('{"korean_left":2,"japanese_left":1,"simplified_left":1}'), (_f3('ドラゴン'), _f3('龙', frozenset('龙')), _f3('龍')),
            (counts := contracts.leak_counts(_jl('["龍","용","ア","龙","가나"]'), frozenset('龙'))))
        with self.assertRaisesRegex(RuntimeError, 'KOREAN_LEFT: 2'):
            _f5(counts)

    def test_ce5_translate_classify_keeps_hangul_other(self):
        _eq('OTHER', 'KR', tr.classify('한국어'), _f3('한국어'))

    def test_save_lock_on_any_plugin_removal_direction(self):
        tier1000 = _jl('[{"name":"Keep","plugins":["Keep.esp"]},{"name":"Old Patch","plugins":["OldPatch.esp"]}]')
        upward = [{'name': 'Keep'}] + [{'name': f'New {i}'} for i in range(500)]
        save = ['keep.esp', 'oldpatch.esp']
        for label, new in (('upward', upward), _jt('["same-tier",[{"name":"Keep"},{"name":"New Patch","plugins":["NewPatch.esp"]}]]'),
            ('downward', (downward := [{'name': 'Keep'}]))):
            with self.subTest(label):
                ae('QUARANTINED_SAVE_LOCK: oldpatch.esp', _f4(tier1000, new, save))
                at(_f4(tier1000, new, save, allow_save_loss=True) is None and _f4(tier1000, new, save, has_saves=False) is None)
        at(_f4(tier1000, tier1000 + [{'name': 'Extra'}], save) is None and _f4(tier1000, downward, ['keep.esp']) is None)
        ae('SAVE_PLUGIN_LIST_UNVERIFIED', _f4(tier1000, downward, ['keep.esp'], uncertain=['x.ess']))

    def test_c5_upward_resize_that_drops_a_save_plugin_is_refused(self):
        old = _jl('[{"name":"Keep","plugins":["Keep.esp"]},{"name":"Old Patch","plugins":["OldPatch.esp"]}]')
        new = _jl('[{"name":"Keep","plugins":["Keep.esp"]},{"name":"New Patch","plugins":["NewPatch.esp"]}]')
        ctx = SimpleNamespace(size=1500, profile_dir=None, _playthrough={'plugins': {'oldpatch.esp'}})

        def resize(saves, after=1500, **kw):
            with po(size, 'profile_size', 1000), po(size, 'selected_size', after), pm('modops.read_catalogue',
                old), pm('modops_vfs_engine.newest_save_plugin_sets', saves), contextlib.redirect_stdout(io.StringIO()) as out:
                return (size.describe_go_resize(ctx, {}, new, **kw), out.getvalue())
        with self.assertRaisesRegex(_f0, 'size 1500 would disable save plugins: oldpatch.esp; use go --size 1500'):
            resize(({'oldpatch.esp'}, []))
        with self.assertRaisesRegex(_f0, 'would disable save plugins: unverified save headers'):
            resize((set(), ['a.ess']))
        got, out = resize(({'oldpatch.esp'}, []), allow_save_loss=True)
        at(_jt('[["New Patch"],["Old Patch"]]') == gv(got, 'enabled disabled') and 'UNVERIFIED' not in out)
        out = resize((set(), []), after=2000)[1]
        ain(f'(UNVERIFIED: above the audited {size.VERIFIED_MAX} tier)', out)

    def test_load_order_master_digest_casefold(self):
        ae(size.load_order_master_digest(['A.esp']), size.load_order_master_digest(['a.ESP']))

class GateTests(unittest.TestCase):

    def test_kana_chs_and_glyph_gates(self):
        counts = contracts.leak_counts(_jl('["龍","ア","龙"]'), frozenset('龙'))
        with self.assertRaisesRegex(RuntimeError, 'KANA_LEFT: 1'):
            _f5(counts)
        with self.assertRaisesRegex(RuntimeError, 'SIMPLIFIED_LEFT: 1'):
            _f5(dict(counts, japanese_left=0))
        with self.assertRaisesRegex(RuntimeError, 'KOREAN_LEFT: 1'):
            _f5(dict(counts, korean_left=1))
        at(_f5(_jl('{"korean_left":0,"japanese_left":0,"simplified_left":0}')) is None)
        ae(['劍'], contracts.missing_glyphs('<b>劍</b> %s', frozenset('龍裔造成點傷害的')))

    def test_default_simplified_set_excludes_tw_valid_characters(self):
        at({'点', '伤', '龙'} <= tr.SIMPLIFIED_ONLY and (not {'龍', '點', '傷', '的'} & tr.SIMPLIFIED_ONLY))

    def test_final_scan_reports_leaks_and_missing_glyphs(self):
        sc = SimpleNamespace(gaps=[], parsed=[mk('name mod path record', 'X.esp', 'X', 'X.esp',
            {'texts': (texts := [('Skyrim.esm', i, 'WEAP', 'FULL', 0, t.encode()) for i, t in enumerate(_jt('["龍裔","검","点"]'))]),
            'records': [t[:2] for t in texts]})], fill_record_winners={}, winners={}, providers={}, strings=None)
        got = (scan := (lambda sc, **kw: fs.verify_final_winners(SimpleNamespace(profile='P'), scan=sc, allowlist_path='missing.json', **kw)))(sc,
            glyphs=frozenset('龍'))
        at((1, 1) == gv(got['counts'], 'korean_left simplified_left') and (not got['ok']))
        ae(_jt('[["KOREAN_LEFT: 1 winning strings leak","CHT_GLYPH_MISSING: 3 glyphs: 点裔검"],["KOREAN_LEFT: 1 winning strings leak"],[]]'),
            (got['gate_problems'], scan(sc)['gate_problems'], scan(SimpleNamespace(**{**vars(sc), 'parsed': []}))['gate_problems']))

import argparse, base64, contextlib, copy, datetime as dt, hashlib, json, os, struct, subprocess, tempfile, threading, time, types, unittest, zlib
from pathlib import Path
from unittest import TestCase as TC, mock
from unittest.mock import Mock as M
from fixture import FakeMO2, modops, put, pm, pn, po, rbytes, rjson, rtxt, md, ae, af, ain, at
import modops_stability as stability, modops_worldqa as wq
_jl = json.loads
_no = lambda *a, **k: None
_evc = wq.evaluate_world_calibration
def _err(e): raise e

def _at(d, p):
    for k in p.split('.'):
        d = d[int(k)] if isinstance(d, (list, tuple)) else k[:-1] in d if k.endswith('!') else d.get(k[:-1]) if k.endswith('?') else d[k]
    return d

def _pk(d, ks):
    return [_at(d, k) for k in ks.split()]

def _ck(d, ks, exp):
    ae(_jl(exp) if isinstance(exp, str) else list(exp), _pk(d, ks))

def frames(rows, tagged=True):
    w = max(len(n) for _, n, _ in rows)
    idx = len(str(len(rows) - 1))
    return '\n'.join(f'\t[{i:>{idx}}]' + (f'[{t}]' if tagged else '') + f' 0x{140694538682368 + i * 4369:012X} {n:>{w}}{off}'
                     for i, (t, n, off) in enumerate(rows))

PLUGINS = (
    'PLUGINS:\n\tLight: 1\tRegular: 3\tTotal: 4\n\t[ 0]     Skyrim.esm\n\t[ A]     Patch.esp\n'
    '\t[ B]     Quest Mod.esp\n\t[FE:  1] Light.esl\n'
)
REGISTERS = (
    'REGISTERS:\n\tRAX 0x7FF612345678     (TESObjectREFR*) "Guard" [0x0A001234] ("Patch.esp")\n'
    '\t\tFormType: Reference (61)\n\tRCX 0x0000000000001ABC (FormID 0x1ABC -> TESForm* 0x7FF600001ABC)\n'
    '\tRDX 0x00007FF600002222 (TESObjectREFR*) "Nested"\n\t\t\tFile: "Quest Mod.esp"\n\t\t\tFormID: 0xFE001ABC\n'
)

def crash_log(call_stack, plugins=PLUGINS, registers=REGISTERS):
    return (
        'CrashLoggerSSE v1.27.0\nUnhandled exception "EXCEPTION_ACCESS_VIOLATION" at 0x7FF6A1B2C3D4 SkyrimSE.exe+0D2B8D8\n\n'
        f'SYSTEM SPECS:\n\tOS: Microsoft Windows 11\n\tCPU: Example\n\tDriver: Nvidia.dll+0000AA\n\n{call_stack}\n\n{registers}\n'
        f'STACK:\n\t[RSP+0] 0x1 Plain\n\nMODULES:\n\tSkyrimSE.exe 0x7FF600000000\n\tCool.dll     0x7FFB33330000\n\n{plugins}'
    )

HYBRID = 'CALL STACK ([P]robable / [S]tack scan):\n' + frames(_jl(
    '[["P","SkyrimSE.exe","+0D2B8D8"],["P","kernel32.dll","+0012345"],["S","Cool.dll","+0001234"],'
    '["P","Third.dll","+000AAAA"],["S","Other.dll","+0000010"]]'
))
CRASH_LOG = crash_log(HYBRID)
_TWO_FRAMES = frames(_jl('[[null,"SkyrimSE.exe","+0D2B8D8"],[null,"Cool.dll","+0001234"]]'), tagged=False)
TIB_FALLBACK = 'CALL STACK (HYBRID):\n\tFAILED TO READ TIB\nPROBABLE CALL STACK:\n' + _TWO_FRAMES
SCAN_ONLY = 'RECONSTRUCTED CALL STACK (STACK SCAN):\n' + _TWO_FRAMES
DLL_BYTES = b'MZ fake CocOnLoad.dll'
HEADER_OK = _jl((
    '{"status":"HEADER_OK","compatible":true,"reason":"valid runtime independence declaration",'
    '"address_library_independent":true,"signature_independent":false,"exact_runtime_match":false,'
    '"runtime_versions":["0x01000000","0x01000000"]}'
))
COMMIT = '7b27b1c44659d5e67e94e733d0800eda02b6ac49'
REAL_MO2_RUNNING = wq.mo2_running

class WorldQaSmoke(FakeMO2, TC):

    def setUp(self):
        super().setUp()
        md(self.ctx.profile_dir)

    def make_mods(self):
        for mod, files in _jl((
            '{"ModA":["SKSE/Plugins/Cool.dll"],"ModB":["SKSE/Plugins/cool.dll","Patch.esp"],"ModC":["SK'
            'SE/Plugins/Other.dll"],"ModD":["Light.esl"],"ModF":["optional/Third.dll"],"ModE":["SKSE/Pl'
            'ugins/Third.dll","Quest Mod.esp","Tool.exe"]}'
        )).items():
            for rel in files:
                put(self.mp(mod) / rel, b'x')
        modops.write_text(self.pf('modlist.txt'), '# header\n+ModA\n-ModC\n+ModB\n+ModD\n+ModF\n+ModE\n')

class ProfileIniSmoke(WorldQaSmoke):

    def test_override_lifecycle_and_recovery(self):
        ini, prefs = self.pf('Skyrim.ini'), self.pf('SkyrimPrefs.ini')
        sidecars = lambda: [p.name for p in ini.parent.glob('*.modops-worldqa*')]
        with wq.ProfileIni(ini, wq.ini_overrides()['Skyrim.ini']):
            at(ini.is_file())
        ae((False, []), (ini.exists(), sidecars()))
        put(ini, (original := b'[General]\r\nsLanguage=ENGLISH\r\n\r\n[Papyrus]\r\nbEnableLogging=0\r\n'))
        with self.assertRaises(RuntimeError), wq.ProfileIni(ini, wq.ini_overrides()['Skyrim.ini']):
            at('sStartingConsoleCommand' not in (text := rtxt(ini)) and 'bEnableLogging = 1' in text and 'sLanguage=ENGLISH' in text)
            raise RuntimeError('probe crashed')
        ae((original, []), (rbytes(ini), sidecars()))
        put(ini, (raw := b'[Papyrus]\nbEnableLogging=0\n'))
        for name, settings in wq.ini_overrides().items():
            wq.ProfileIni(self.pf(name), settings).__enter__()
        at('bEnableLogging = 1' in rtxt(ini) and prefs.is_file())
        ae((['Skyrim.ini', 'SkyrimPrefs.ini'], (raw, False, [])), (wq.restore_stale_overrides(self.ctx.profile_dir),
            (rbytes(ini), prefs.exists(), wq.restore_stale_overrides(self.ctx.profile_dir))))
        wq.ProfileIni(ini, {('Papyrus', 'bEnableLogging'): '1'}).__enter__()
        with wq.ProfileIni(ini, {('General', 'sLanguage'): 'FRENCH'}):
            ain('bEnableLogging=0', rtxt(ini))
        ae(raw, rbytes(ini))

    def test_write_and_rollback_failures(self):
        ini, real, failed = self.pf('Skyrim.ini'), Path.write_bytes, []
        put(ini, (raw := b'[Papyrus]\nbEnableLogging=0\n'))

        def truncating(path, data):
            if path.name == 'Skyrim.ini' and not failed:
                failed.append(path)
                real(path, data[:5])
                raise OSError('disk full')
            return real(path, data)
        with pn(Path, 'write_bytes', truncating), self.assertRaises(OSError) as raised:
            wq.ProfileIni(ini, wq.ini_overrides()['Skyrim.ini']).__enter__()
        self.assertNotIsInstance(raised.exception, wq.RestoreFailed)
        ae((raw, []), (rbytes(ini), [p.name for p in ini.parent.glob('*.modops-worldqa*')]))
        with pn(Path, 'write_bytes', lambda p, d: _err(OSError('locked')) if p.name == 'Skyrim.ini' else real(p, d)), \
             self.assertRaises(wq.RestoreFailed):
            wq.ProfileIni(ini, wq.ini_overrides()['Skyrim.ini']).__enter__()
        ae((['Skyrim.ini'], raw), (wq.restore_stale_overrides(self.ctx.profile_dir), rbytes(ini)))

class ScenarioSmoke(TC):

    def test_qa_ini_overrides(self):
        ae({('Papyrus', 'bEnableLogging'): '1', ('Interface', 'bShowTutorials'): '0'}, (overrides := wq.ini_overrides())['Skyrim.ini'])
        prefs = overrides['SkyrimPrefs.ini']
        at(('0', '0') == (prefs['MAIN', 'bSaveOnTravel'], prefs['MAIN', 'bSaveOnRest']) and float(prefs['SaveGame', 'fAutosaveEveryXMins']) > 1000
           and not any(k[1].casefold() == 'slocalsavepath' for s in overrides.values() for k in s))

class QaModSmoke(WorldQaSmoke):

    def setUp(self):
        super().setUp()
        self.source, self.built = self.base / 'ModOpsQACoc.cpp', self.base / 'ModOpsQACoc.dll'
        put(self.source, b'synthetic pinned plugin source')
        put(self.built, DLL_BYTES)
        self.pin()
        for p in (pn(wq, 'QA_COC_SOURCE', self.source), pn(wq, 'QA_COC_BUILT_DLL', self.built), po(stability, 'parse_skse_version', dict(HEADER_OK))):
            p.start()
            self.addCleanup(p.stop)

    pin = lambda self, **changes: modops.write_json(self.base / 'catalog.json', {'schema': 'modops.modlist-catalog.v1', 'entries': [],
        'qa_tools': {wq.COC_TOOL: {'upstream_commit': wq.QA_COC_UPSTREAM_COMMIT, 'commonlib_commit': wq.QA_COC_COMMONLIB_COMMIT,
        'dll_sha256': hashlib.sha256(DLL_BYTES).hexdigest(), 'source_sha256': hashlib.sha256(rbytes(self.source)).hexdigest(), **changes}}})
    mod = property(lambda self: self.mp(wq.COC_MOD))

    def test_install_repair_offline_and_extra_file_guard(self):
        with po(modops, 'download_verified', se=AssertionError('network prohibited')):
            info = wq.ensure_qa_mod(self.ctx)
        ae((DLL_BYTES, [wq.COC_DLL], [wq.COC_MOD, COMMIT, 'HEADER_OK', True]),
           (rbytes(self.mod / wq.COC_DLL), [x.relative_to(self.mod).as_posix() for x in self.mod.rglob('*') if x.is_file()],
            _pk(info, 'mod commit header.status header.address_library_independent')))
        put(self.mod / wq.COC_DLL, b'tampered')
        wq.ensure_qa_mod(self.ctx)
        ae(DLL_BYTES, rbytes(self.mod / wq.COC_DLL))
        put(self.mod / 'SKSE/Plugins/extra.dll', b'rogue')
        with self.assertRaisesRegex(wq.QaToolError, 'unexpected file'):
            wq.ensure_qa_mod(self.ctx)

    def test_refusals_before_installing(self):
        _cx = self.ctx
        for path in (self.source, self.built):
            with self.subTest(path=path.name):
                genuine = rbytes(path)
                put(path, b'not what the catalogue pins')
                with self.assertRaisesRegex(wq.QaToolError, 'SHA256 mismatch'):
                    wq.ensure_qa_mod(_cx)
                af(self.mod.exists())
                put(path, genuine)
        for label, changes in _jl((
            '[["wrong source commit",{"upstream_commit":"7b27b1c4"}],["wrong CommonLib",{"commonlib_commit":"wrong"}],'
            '["bad DLL hash",{"dll_sha256":"abc"}],["bad source hash",{"source_sha256":null}]]'
        )):
            with self.subTest(label=label):
                self.pin(**changes)
                with self.assertRaises(wq.QaToolError):
                    wq.ensure_qa_mod(_cx)
        modops.write_json(self.base / 'catalog.json', _jl('{"schema":"modops.modlist-catalog.v1","entries":[]}'))
        with self.assertRaises(wq.QaToolError):
            wq.ensure_qa_mod(_cx)
        self.pin()
        with po(stability, 'parse_skse_version', _jl('{"status":"HEADER_BAD","compatible":false,"reason":"bad"}')), \
             self.assertRaisesRegex(wq.QaToolError, 'HEADER_BAD'):
            wq.ensure_qa_mod(_cx)
        self.built.unlink()
        with self.assertRaisesRegex(wq.QaToolError, 'missing'):
            wq.ensure_qa_mod(_cx)
        af(self.mod.exists())

    def test_modlist_profile_files_write_profile_and_prune(self):
        profile, modlist, qa = (_cx := self.ctx).profile_dir, self.pf('modlist.txt'), wq.COC_MOD
        with self.assertRaises(FileNotFoundError):
            wq.QaModList(modlist).__enter__()
        af(modlist.exists() or list(profile.glob('*.modops-worldqa*')))
        for orig, exp in ((f'# header\r\n+ModA\r\n-ModC\r\n', f'# header\r\n+{qa}\r\n+ModA\r\n-ModC\r\n'),
                          (f'+ModA\n-{qa}\n+ModB\n', f'+{qa}\n+ModA\n+ModB\n'),
                          ('# header', f'# header\n+{qa}\n'), (f'# header\n+{qa}\n+ModA\n', f'# header\n+{qa}\n+ModA\n')):
            with self.subTest(orig=orig):
                put(modlist, orig.encode())
                with wq.QaModList(modlist):
                    ae(exp, rbytes(modlist).decode())
                ae(orig.encode(), rbytes(modlist))
        for name, data in (originals := {'modlist.txt': b'# h\n+ModA\n', 'plugins.txt': b'*A.esp\n'}).items():
            put(profile / name, data)
        with self.assertRaises(RuntimeError), wq.ProfileFile(profile / 'plugins.txt'), wq.QaModList(modlist):
            for name in originals:
                put(profile / name, b'MO2 rewrote this')
            raise RuntimeError('probe crashed')
        ae((originals, []), ({n: rbytes(profile / n) for n in originals}, [p.name for p in profile.glob('*.modops-worldqa*')]))
        wq.ProfileFile(profile / 'plugins.txt').__enter__()
        wq.QaModList(modlist).__enter__()
        at(qa in rtxt(modlist) and wq.restore_stale_overrides(profile) == ['modlist.txt', 'plugins.txt']
           and (originals, []) == ({n: rbytes(profile / n) for n in originals}, wq.restore_stale_overrides(profile)))
        wq.ensure_qa_mod(_cx)
        for name in 'Base Keep Stray'.split():
            put(self.mp(name) / '.modops-install.json', b'{}')
        available, _ = modops.write_profile(_cx, [self.entry('Base')])
        at(available == ['Base'] and wq.QA_MOD_PREFIX not in rtxt(modlist))
        with pm('builtins.print'):
            report = modops.prune(_cx, [self.entry('Base'), self.entry('Keep')], archives=False)
        ae((['Stray'], True), (report['mods'], (self.mod / wq.COC_DLL).is_file()))

    def test_skse_log_evidence(self):
        _cx = self.ctx
        loaded = 'plugin ModOpsQACoc.dll (00000001 ModOpsQACoc 01000010) loaded correctly (handle 7)'
        init = 'SKSE64 runtime: initialize (version = 2.3.1 01070680 01DC0000)\n'
        other = 'plugin Other.dll (00000001 Other 00000001) loaded correctly (handle 1)\n'
        rejected = 'plugin ModOpsQACoc.dll (00000001 ModOpsQACoc 01000010) reported as incompatible during load 0 (handle 0)'
        log, since = self.ini / 'SKSE/skse64.log', time.time() - 100
        for label, text, exp in (('loaded', init + 'checking plugin C:\\Data\\SKSE\\Plugins\\ModOpsQACoc.dll\n' + loaded + '\n', True),
                                 ('absent', init + other, False), ('rejected', init + rejected + '\n', False),
                                 ('prev_only', init + loaded + '\n' + init + other, False)):
            with self.subTest(label):
                put(log, text)
                ae([exp, loaded if exp else None], _pk(wq.coc_plugin_evidence(_cx, since), 'loaded line'))
        put(log, init + rejected + '\n')
        ae([rejected], wq.coc_plugin_evidence(_cx, since)['rejected_lines'])
        put(log, init + loaded + '\n')
        os.utime(log, (since - 50, since - 50))
        af(wq.coc_plugin_evidence(_cx, since)['loaded'])
        log.unlink()
        af(wq.coc_plugin_evidence(_cx, since)['loaded'])

class GuardSmoke(TC):

    def sender(self, foreground):
        events, sleeps = [], []
        s = wq.InputSender(4242, foreground_pid=lambda: foreground, send_scan=lambda c, up: events.append(('key', c, up)),
            send_mouse=lambda dx, dy: events.append(('mouse', dx, dy)), sleep=sleeps.append)
        s.sleeps = sleeps
        return (s, events)

    def popup_sender(self, popups):
        state, events = {'reads': 0, 'popups': list(popups)}, []

        def foreground():
            state['reads'] += 1
            if state['popups'] and state['reads'] % 40 == 0:
                state['popup_left'], state['popup_pid'] = 3, state['popups'].pop(0)
            if state.get('popup_left'):
                state['popup_left'] -= 1
                return state['popup_pid']
            return 4242
        return (wq.InputSender(4242, foreground_pid=foreground, send_scan=lambda c, up: events.append(('key', c, up, state.get('popup_left'))),
            send_mouse=lambda dx, dy: events.append(('mouse', dx, dy, state.get('popup_left'))), sleep=lambda _: None), events)

    def test_foreground_guards_and_walk_popups(self):
        sender, events = self.sender(999)
        for fn in (lambda: sender.key('W'), lambda: sender.mouse(100, 0), lambda: sender.chord(['W', 'LShift'], 100)):
            with self.assertRaises(wq.ForegroundLost):
                fn()
        ae(([], 0), (events, sender.sent))
        s_none, ev_none = self.sender(None)
        with self.assertRaises(wq.ForegroundLost):
            s_none.key('W')
        ae(([], [True, 0], []), (ev_none, _pk(wq.walk_phase(sender, 30, lambda: False), 'refused actions'), events))
        s_pop, ev_pop = self.popup_sender([555])
        res = wq.walk_phase(s_pop, wq.WALK_SECONDS, lambda: False)
        at(_pk(res, 'status refused interruptions.0.thief_pid') == ['DONE', False, 555] and len(res['interruptions']) == 1
           and not [e for e in ev_pop if e[0] == 'key' and e[2] is False and e[3]])
        s_many, _ = self.popup_sender([555] * (wq.WALK_MAX_INTERRUPTIONS + 1))
        res = wq.walk_phase(s_many, max(20.0, wq.WALK_SECONDS), lambda: False)
        ae(('NOT_FOREGROUND', wq.WALK_MAX_INTERRUPTIONS), (res['status'], len(res['interruptions'])))
        s_fail, _ = self.popup_sender([555])
        _ck(wq.walk_phase(s_fail, wq.WALK_SECONDS, lambda: 'PROCESS_EXIT' if s_fail.refused else False),
            'status failure interruptions', '["FAILED","PROCESS_EXIT",[]]')
        s_ok, ev_ok = self.sender(4242)
        res = wq.walk_phase(s_ok, wq.WALK_SECONDS, lambda: False)
        ae(('DONE', {17}, False), (res['status'], {e[1] for e in ev_ok if e[0] == 'key'}, 'sprint' in [a['action'] for a in res['log']]))

    def test_key_release_on_slice_loss_and_interrupts(self):
        sender, events = self.sender(4242)
        sender.key('W')
        ae([('key', 17, False), ('key', 17, True)], events)
        sender, events = self.sender(4242)
        sender._foreground_pid = iter(_jl('[4242,4242,4242,999]')).__next__
        with self.assertRaises(wq.ForegroundLost):
            sender.chord(['W', 'LShift'], 2500)
        at(_jl('[["key",17,false],["key",42,false],["key",42,true],["key",17,true]]') == [list(x) for x in events]
           and len(sender.sleeps) == 2 and all(s <= wq.HOLD_SLICE_MS / 1000 for s in sender.sleeps))
        w2 = [('key', 17, False), ('key', 17, True)]
        for label, exc, setup, act, exp in (
            ('sleep_ki', KeyboardInterrupt, lambda s, ev: setattr(s, '_sleep', M(side_effect=KeyboardInterrupt)),
             lambda s: s.key('W', 2500), w2),
            ('mid_chord', wq.ForegroundLost, lambda s, ev: setattr(s, '_foreground_pid', iter([4242, 999]).__next__),
             lambda s: s.chord(['W', 'LShift'], 100), w2),
            ('rel_ki', KeyboardInterrupt, lambda s, ev: setattr(s, '_send_scan', lambda c, up: _err(KeyboardInterrupt)
             if up and c == 42 else ev.append(('key', c, up))), lambda s: s.chord(['W', 'LShift'], 100),
             [('key', 17, False), ('key', 42, False), ('key', 17, True)]),
            ('down_ki', KeyboardInterrupt, lambda s, ev: setattr(s, '_send_scan', lambda c, up: (ev.append(('key', c, up)),
             _err(KeyboardInterrupt) if not up else None)), lambda s: s.key('W'), w2)):
            with self.subTest(label=label):
                s, ev = self.sender(4242)
                setup(s, ev)
                with self.assertRaises(exc):
                    act(s)
                ae(exp, ev)

class CrashMappingSmoke(WorldQaSmoke):

    def test_parse_crash_log_and_map_to_mods(self):
        parsed = wq.parse_crash_log(CRASH_LOG)
        _ck(parsed, 'stack_modules stack_sources', (
            '[["SkyrimSE.exe","kernel32.dll","Third.dll","Cool.dll","Other.dll"],'
            '{"SkyrimSE.exe":"P","kernel32.dll":"P","Cool.dll":"S","Third.dll":"P","Other.dll":"S"}]'
        ))
        for exp in _jl('[{"formid":"0A001234","plugin":"Patch.esp"},{"formid":"FE001ABC","plugin":"Light.esl"},{"formid":"00001ABC","plugin":"Skyrim.esm"}]'):
            ain(exp, parsed['formids'])
        at({'Quest Mod.esp', 'Patch.esp'} <= set(parsed['plugins']) and not {'Nvidia.dll', 'Plain'} & set(parsed['stack_modules'])
           and {'formid': '0A001234', 'plugin': 'Patch.esp'} in wq.parse_crash_log(crash_log(HYBRID, plugins=''))['formids'])
        for log, src in ((crash_log(TIB_FALLBACK), 'P'), (crash_log(SCAN_ONLY), 'S')):
            p = wq.parse_crash_log(log)
            ae((['SkyrimSE.exe', 'Cool.dll'], src), (p['stack_modules'], p['stack_sources']['Cool.dll']))
        self.make_mods()
        m = wq.map_crash_to_mods(self.ctx, CRASH_LOG)
        ae(_jl('["ModE","dll:Third.dll","P","ModA",null,null,"ModB","ModD"]'),
           [m['probable_mod'], m['via'], m['stack_source'], m['modules']['Cool.dll'], m['modules']['SkyrimSE.exe'],
            m['modules']['Other.dll'], m['plugins']['Patch.esp'], m['plugins']['Light.esl']])
        _ck(wq.map_crash_to_mods(self.ctx, crash_log(SCAN_ONLY)), 'probable_mod stack_source', '["ModA","S"]')
        idx = wq.ModIndex(self.ctx)
        ae(['ModE'] * 3, [idx.winner(n) for n in ('Third.dll', 'Tool.exe', 'quest mod.ESP')])
        _ck(wq.map_crash_to_mods(self.ctx, CRASH_LOG.replace('Cool.dll', 'ntdll.dll').replace('Third.dll', 'ucrtbase.dll').replace('Other.dll',
            'msvcp140.dll')), 'probable_mod via', '["ModB","formid:0A001234:Patch.esp"]')
        cut = lambda module: wq.map_crash_to_mods(self.ctx, (
            f'CrashLoggerSSE v1-29-3-0\nUnhandled exception "EXCEPTION_ACCESS_VIOLATION" at 0x7FFE2C264C60 {module}+00B4C60'
            '\tcmp qword ptr [rdx+0x18], 0x0F\nException Flags: 0'
        ))
        ae(_jl('[["ModA","fault:Cool.dll","P"],[null,null,null],[null,null,null]]'),
           [_pk(cut(x), 'probable_mod via stack_source') for x in ('Cool.dll', 'SkyrimSE.exe', 'ntdll.dll')])
        put(self.mo2 / 'overwrite/SKSE/Plugins/Third.dll', b'x')
        ae('overwrite', wq.map_crash_to_mods(self.ctx, CRASH_LOG)['probable_mod'])

class WorldSignalSmoke(WorldQaSmoke):
    STAMP = '[11/09/2026 - 01:00:00PM] '

    def append(self, text):
        md((log := self.ini / 'Logs/Script/Papyrus.0.log').parent)
        with log.open('ab') as f:
            f.write(text.encode('utf-8'))
        return log

    def test_message_box_and_papyrus_signal_watch(self):
        _cx = self.ctx
        for lines in _jl('[[],["event=QA_MENU_OPEN_EVENT"],["menu_blocked=true"],["event=QA_MESSAGE_BOX_OPEN_EVENT_OTHER"]]'):
            with self.subTest(lines=lines), po(wq, '_coc_log_lines', lines):
                at(wq.message_box_menu_evidence(_cx, 1) is None)
        op, cl = 'event=QA_MESSAGE_BOX_OPEN_EVENT tid=4', 'event=QA_MESSAGE_BOX_CLOSE_EVENT tid=4'
        for lines, exp in (([op], True), ([op, cl], False), ([cl, op], True)):
            with self.subTest(lines=lines), po(wq, '_coc_log_lines', lines):
                ae((exp, op if exp else None), (bool((val := wq.message_box_menu_evidence(_cx, 1))), val['line'] if val else None))
        log = self.ini / 'Logs/Script/Papyrus.0.log'
        new_watch = lambda: (log.unlink(missing_ok=True), wq.SignalWatch(_cx, 0))[1]
        watch = wq.SignalWatch(_cx, 0)
        for chunk, exp in ((None, False), (self.STAMP + 'Papyrus log opened (PC)\n', False),
                           (self.STAMP + 'VM is freezing...\n', False), (self.STAMP + 'VM is thawing...\n', True)):
            if chunk:
                self.append(chunk)
            ae(exp, watch.poll())
        watch = new_watch()
        self.append(self.STAMP + 'VM is thawing...\n' + self.STAMP + 'VM is freezing...\n')
        af(watch.poll())
        self.append(self.STAMP + 'VM is thawing...\n')
        at(watch.poll())
        watch = new_watch()
        self.append(self.STAMP + 'VM is freezing...\n' + self.STAMP + 'VM is thaw')
        ae((False, log.stat().st_size), (watch.poll(), watch.offset))
        self.append('ing...\n')
        at(watch.poll() and watch.poll() and (log.stat().st_size, ['freezing', 'thawing']) == (watch.offset, [e['marker'] for e in watch.events]))
        watch = new_watch()
        self.append((self.STAMP + 'VM is freezing...\n' + self.STAMP + 'VM is thawing...\n') * 2)
        watch.poll()
        ev = watch.evidence()
        ae((True, 4, self.STAMP.strip() + ' VM is freezing...', True),
           (ev['done'], len(ev['events']), ev['events'][0]['line'], 't' in ev['events'][0]))
        watch = new_watch()
        self.append(self.STAMP + 'VM is freezing...\n')
        af(watch.poll())
        put(log, 'x\n')
        af(watch.poll())
        self.append(self.STAMP + 'VM is thawing...\n')
        af(watch.poll())
        put(log, 'VM is freezing...\nVM is thawing...\n')
        os.utime(log, (1000, 1000))
        ae((False, True), (wq.SignalWatch(_cx, 2000).poll(), wq.SignalWatch(_cx, 500).poll()))
        launched = dt.datetime(2026, 11, 9, 13, 0, 0).timestamp() - 5
        put(log, '[11/09/2026 - 01:00:00PM] VM is freezing...\n[11/09/2026 - 01:00:42PM] VM is thawing...\nVM is freezing...\n')
        os.utime(log, (launched + 100, launched + 100))
        ae((True, [5.0, 47.0, None]), ((watch := wq.SignalWatch(_cx, launched)).poll(), [e['line_t'] for e in watch.events]))

def dist(options, choice, p):
    rest = (1 - p) / (len(options) - 1)
    return {o: p if o == choice else rest for o in options}

def wait_for(condition, timeout=10):
    end = time.monotonic() + timeout
    while not condition():
        if time.monotonic() > end:
            raise AssertionError('timed out waiting for the advisor worker')
        threading.Event().wait(0.005)

class FakeSystemOne:
    SCREENS = tuple(wq.ADVISOR_QUESTIONS['screen']['criteria'])
    ACTIONS = tuple(wq.ADVISOR_QUESTIONS['action']['criteria'])

    def __init__(self, *, status='ready', script=None, gate=None, outcome='answers', **answer):
        self.status, self.gate, self.outcome = status, gate, outcome
        self.defaults = {**_jl('{"screen":"in_world","screen_p":0.9,"action":"none","action_p":0.9,"render_defect":0.1,"error_text":0.1}'), **answer}
        self.script, self.calls, self.started = list(script or []), [], threading.Event()

    def state(self):
        return self.status

    def evaluate(self, state, questions, images=None):
        self.calls.append({'state': state, 'questions': questions, 'images': images})
        self.started.set()
        if self.gate:
            self.gate.wait(10)
        if self.outcome == 'none':
            return None
        if self.outcome == 'raise':
            raise RuntimeError('boom')
        a = {**self.defaults, **(self.script.pop(0) if self.script else {})}
        return {'screen': {'type': 'choice', 'choice': a['screen'], 'probabilities': dist(self.SCREENS, a['screen'], a['screen_p'])},
                'render_defect': {'type': 'noul', 'noul': a['render_defect']}, 'error_text': {'type': 'noul', 'noul': a['error_text']},
                'action': {'type': 'choice', 'choice': a['action'], 'probabilities': dist(self.ACTIONS, a['action'], a['action_p'])}}

class LiveAdvisorSmoke(TC):

    def advisor(self, client, **kw):
        (adv := wq.LiveAdvisor(client, **kw)).start()
        self.addCleanup(adv.join, 5)
        self.addCleanup(adv.stop)
        return adv

    def judge(self, adv, n=1, path='a.png', **state):
        at(adv.submit(path, {'stage': 'walk', 'seconds_since_launch': 1.0, 'controller_signal': 'menu_settled', 'walk_action': None, **state}))
        wait_for(lambda: adv.completed >= n)

    def test_recording_schema_dropping_scratch_and_cap(self):
        adv = self.advisor((client := FakeSystemOne(script=_jl('[{"screen":"loading_screen","render_defect":0.25},{}]'))),
            clock=iter(_jl('[0.0,0.5,1.0,3.0]')).__next__)
        self.judge(adv, 1, 'one.png', stage='main_menu_wait', seconds_since_launch=7.5)
        self.judge(adv, 2, 'two.png')
        adv.stop()
        adv.join(5)
        ev = adv.evidence()
        _ck(ev, ('calls.0.t calls.0.stage calls.0.controller_signal calls.0.screenshot calls.0.latency_s '
                 'calls.0.answers.screen.choice calls.0.answers.render_defect calls.0.answers.action.choice calls.0.action_taken '
                 'summary.calls summary.unverified summary.median_latency_s summary.max_latency_s summary.actions_taken'),
            '[7.5,"main_menu_wait","menu_settled","one.png",0.5,"loading_screen",0.25,"none",null,2,0,1.25,2.0,0]')
        asked = client.calls[0]
        ae(['one.png'], asked['images'])
        self.assertAlmostEqual(0.9, _at(ev, 'calls.0.answers.screen.probabilities.loading_screen'), 4)
        ae((_jl('{"screen":"choice","render_defect":"noul","error_text":"noul","action":"choice"}'),
            set('main_menu loading_screen in_world message_box console_open black_or_frozen other_window'.split()),
            {'none', 'wait', wq.ENTER_ACTION}), ({k: v['type'] for k, v in asked['questions'].items()},
            set(asked['questions']['screen']['criteria']), set(asked['questions']['action']['criteria'])))
        c_drop = FakeSystemOne(gate=(gate := threading.Event()))
        adv = self.advisor(c_drop)
        with tempfile.TemporaryDirectory() as tmp:
            files = {n: put(Path(tmp) / n, b'png') for n in 'f1.png f2.png f3.png report.png s_late.png r_late.png'.split()}
            adv.submit(files['f1.png'], {'stage': 'walk'}, scratch=True)
            wait_for(c_drop.started.is_set)
            at(adv.wants_frame())
            adv.submit(files['f2.png'], {'stage': 'walk'}, scratch=True)
            af(adv.wants_frame())
            adv.submit(files['f3.png'], {'stage': 'walk'}, scratch=True)
            adv.submit(files['report.png'], {'stage': 'walk'})
            gate.set()
            wait_for(lambda: adv.completed >= 2)
            ae(([str(files['f1.png']), str(files['report.png'])], _jl('[false,false,true,true]'), 2),
               ([c['images'][0] for c in c_drop.calls], [files[k].exists() for k in 'f2.png f3.png report.png f1.png'.split()],
                _at(adv.evidence(), 'summary.frames_dropped')))
            adv.stop()
            at(not (adv.submit(files['s_late.png'], {'stage': 'walk'}, scratch=True) or adv.submit(files['r_late.png'], {'stage': 'walk'}))
               and (False, True) == (files['s_late.png'].exists(), files['r_late.png'].exists()))
        c_cap = FakeSystemOne()
        with pn(wq, 'ADVISOR_MAX_CALLS', 4):
            adv, accepted = self.advisor(c_cap), 0
            for i in range(10):
                if adv.submit(f'{i}.png', {'stage': 'walk'}):
                    accepted += 1
                    wait_for(lambda: adv.completed >= accepted)
            af(adv.accepting())
        ae((4, 4, 4), (accepted, len(c_cap.calls), _at(adv.evidence(), 'summary.calls')))

    def test_studio_client_ready_or_systemone_fallback(self):
        for state in 'ready down raise missing'.split():
            with self.subTest(state=state), tempfile.TemporaryDirectory() as tmp, mock.patch.dict(wq.sys.modules), \
                 pn(wq.sys, 'path', list(wq.sys.path)), po(wq, 'studio_root', Path(tmp)), \
                 pm('modops_systemone.systemone_client', 'fallback') as fallback:
                [wq.sys.modules.pop(name, None) for name in ('studio', 'studio.systemone')]
                if state != 'missing':
                    put(Path(tmp, 'studio/__init__.py'), '')
                    put(Path(tmp, 'studio/systemone.py'), 'class SystemOneClient:\n    def state(self):\n        '
                        + ("raise RuntimeError('boom')" if state == 'raise' else f'return {state!r}') + '\n')
                client = wq._studio_client()
                if state == 'ready':
                    ae(('SystemOneClient', 0), (type(client).__name__, fallback.call_count))
                else:
                    ae('fallback', client)
                    fallback.assert_called_once_with(require_vision=True, auto_start=True)

    def test_unavailable_unverified_and_flagged_summaries(self):
        _ck(wq.LiveAdvisor(FakeSystemOne()).evidence(), 'summary.available summary.calls', '[false,0]')
        for status in ('down', 'busy'):
            with self.subTest(status=status):
                adv = self.advisor((client := FakeSystemOne(status=status)))
                adv.join(5)
                af(adv.submit('a.png', {'stage': 'walk'}) or adv.running)
                ae(([{'label': 'SYSTEMONE_UNVERIFIED', 'reason': f'System One is {status}'}], [False, 0, 0, []], []),
                   ((ev := adv.evidence())['calls'], _pk(ev, 'summary.available summary.calls summary.unverified summary.flagged'), client.calls))
        with po(wq, '_studio_client', se=ImportError('no studio')):
            (adv := self.advisor(None)).join(5)
        ae('ImportError: no studio', _at(adv.evidence(), 'calls.0.reason'))
        for outcome in 'none raise malformed'.split():
            with self.subTest(outcome=outcome):
                client = FakeSystemOne(outcome='answers' if outcome == 'malformed' else outcome)
                if outcome == 'malformed':
                    client.evaluate = lambda *a, **k: {'screen': {'choice': 'in_world'}}
                self.judge((adv := self.advisor(client)))
                at(adv.claim_enter() is None)
                _ck(adv.evidence(), 'calls.0.label calls.0.answers summary.calls summary.unverified', '["SYSTEMONE_UNVERIFIED",null,1,1]')
        adv = self.advisor(FakeSystemOne(script=_jl((
            '[{"render_defect":0.6},{"error_text":0.59},{"screen":"message_box"},{"screen":"black_or_frozen"},'
            '{"screen":"other_window"},{"screen":"console_open"},{"error_text":0.7}]'
        ))))
        for n, sig in enumerate('menu_settled world_signal menu_settled world_signal walk_start walk_end data_loaded'.split(), 1):
            self.judge(adv, n, f'{n}.png', controller_signal=sig)
        adv.frame_failed('SCREENSHOT_TOO_LARGE')
        adv.frame_failed('SCREENSHOT_TOO_LARGE')
        ev = adv.evidence()['summary']
        ae(({'SCREENSHOT_TOO_LARGE': 2}, {0: ['render_defect'], 3: ['screen:black_or_frozen'], 4: ['screen:other_window'], 6: ['error_text']}),
           (ev['frame_failures'], {f['index']: f['reasons'] for f in ev['flagged']}))

    def test_enter_offers_caps_staleness_and_stop(self):
        enter = {'screen': 'message_box', 'screen_p': 0.9, 'action': wq.ENTER_ACTION, 'action_p': 0.9}
        for label, change, offered in _jl((
            '[["all",{},true],["threshold",{"screen_p":0.8,"action_p":0.8},true],["low_act",{"action_p":0.79},false],'
            '["low_scr",{"screen_p":0.79},false],["wait",{"action":"wait"},false],["none",{"action":"none"},false],'
            '["in_world",{"screen":"in_world"},false],["console",{"screen":"console_open"},false]]'
        )):
            with self.subTest(label):
                self.judge((adv := self.advisor(FakeSystemOne(**{**enter, **change}))))
                ae(offered, adv.claim_enter() is not None)
        for confirm in ('ENTER_SENT', 'ENTER_INTERRUPTED'):
            with self.subTest(confirm=confirm):
                adv = self.advisor(FakeSystemOne(**enter))
                for n in range(1, 6):
                    self.judge(adv, n)
                    ae(n <= 3, (rec := adv.claim_enter()) is not None)
                    if rec:
                        adv.confirm_action(rec, confirm)
                ae(3, _at(adv.evidence(), 'summary.actions_taken'))
        self.judge((adv := self.advisor(FakeSystemOne(**enter))))
        rec = adv.claim_enter()
        at(adv.claim_enter() is None)
        adv.confirm_action(rec, 'REFUSED_NOT_FOREGROUND')
        _ck(adv.evidence(), 'summary.actions_taken calls.0.action_taken', '[0,"REFUSED_NOT_FOREGROUND"]')
        self.judge((adv := self.advisor(FakeSystemOne(script=[enter, {}]))), 1)
        self.judge(adv, 2)
        at(adv.claim_enter() is None)
        self.judge((adv := self.advisor(FakeSystemOne(**enter))), stage='world_wait')
        ae((None, 'message_box'), (adv.claim_enter(), _at(adv.evidence(), 'calls.0.answers.screen.choice')))
        self.judge((adv := self.advisor(FakeSystemOne(**enter))))
        with pn(wq, 'ADVISOR_ACT_MAX_AGE', -1):
            at(adv.claim_enter() is None)
        ae('STALE_NOT_SENT', _at(adv.evidence(), 'calls.0.action_taken'))
        c_slow = FakeSystemOne(gate=(gate := threading.Event()), **enter)
        with pn(wq, 'ADVISOR_ACT_MAX_AGE', 0.05):
            (adv := self.advisor(c_slow)).submit('slow.png', {'stage': 'walk'})
            wait_for(c_slow.started.is_set)
            time.sleep(0.1)
            gate.set()
            wait_for(lambda: adv.completed >= 1)
            at(adv.claim_enter() is None)
        ae('STALE_NOT_SENT', _at(adv.evidence(), 'calls.0.action_taken'))
        self.judge((adv := self.advisor(FakeSystemOne(**enter))))
        adv.stop()
        af(adv.claim_enter() or adv.submit('late.png', {'stage': 'idle'}))
        adv.join(5)
        adv.evidence()
        af(adv.accepting() or adv.running)
        for hung in (False, True):
            c_stop = FakeSystemOne(gate=(gate := threading.Event()), **enter)
            adv = wq.LiveAdvisor(c_stop) if hung else self.advisor(c_stop)
            if hung:
                adv.start()
            adv.submit('hung.png' if hung else 'a.png', {'stage': 'walk', 'seconds_since_launch': 4.0})
            wait_for(c_stop.started.is_set)
            adv.stop()
            if hung:
                adv.join(0.05)
                ev = adv.evidence()
                gate.set()
                adv.join(5)
                ae(1, adv.completed)
                _ck(ev, 'calls.0.label calls.0.reason calls.0.screenshot calls.0.t summary.calls summary.unverified summary.worker_still_running',
                    '["SYSTEMONE_UNVERIFIED","no answer before the join timeout","hung.png",4.0,1,1,true]')
                at(_at(ev, 'calls.0.latency_s') > 0)
            else:
                gate.set()
                adv.join(5)
                ae((1, None), (adv.completed, adv.claim_enter()))

class CaptureFramesSmoke(TC):

    def capture(self, rgb, width, height, **kw):
        self.addCleanup((tmp := tempfile.TemporaryDirectory()).cleanup)
        path = Path(tmp.name) / 'frame.png'
        with pn(wq.os, 'name', 'nt'), po(wq, '_thread_dpi_aware'), po(wq, '_skyrim_hwnd', 1), po(wq, '_print_window', (width, height, rgb)):
            return (wq.capture_window(4242, path, **kw), path)

    def test_decimation_limits_and_blank(self):
        rgb = bytes(v for y in range(2) for x in range(4) for v in (x, y, 9))
        ae((2, 1, bytes((1, 1, 9, 3, 1, 9))), wq._decimate(4, 2, rgb, 2))
        ae((2, 2, 12), (lambda w, h, d: (w, h, len(d)))(*wq._decimate(5, 4, bytes(60), 2)))
        out, path = self.capture(rgb, 4, 2, max_width=2)
        raw = rbytes(path)
        ae(([str(path), [2, 1], [16, 9], 2304], (2, 1), True), (_pk(out, 'path size image.grid_size image.sample_count'),
            (int.from_bytes(raw[16:20], 'big'), int.from_bytes(raw[20:24], 'big')), out['image']['spread_luma'] > 0))
        out_big, p_big = self.capture(rgb, 4, 2, max_bytes=10)
        out_bl, p_bl = self.capture(bytes([7]) * 12, 2, 2)
        ae((('SCREENSHOT_TOO_LARGE', False), ({'error': 'SCREENSHOT_BLANK'}, False)), ((out_big['error'], p_big.exists()), (out_bl, p_bl.exists())))

class AdvisorWiringSmoke(WorldQaSmoke):

    def test_advisor_flags_and_cli(self):
        for block, flags, exp in _jl((
            '[[{"world_qa":{"advisor":true}},{},true],[{"world_qa":{"advisor":true}},{"no_world_review":true},false],'
            '[{"world_qa":{"advisor":true}},{"world_review":true,"no_world_review":true},false],[{"world_qa":{"advisor":false}},{},false],'
            '[{"world_qa":{"advisor":false}},{"world_review":true},true],[{},{},false],[{},{"world_review":true},true]]'
        )):
            with self.subTest(block=block, flags=flags):
                modops.write_json(self.base / 'catalog.json', {'schema': 'modops.modlist-catalog.v1', 'entries': [], **block})
                ae(exp, wq.advisor_wanted(self.ctx, argparse.Namespace(**{'world_review': False, 'no_world_review': False, **flags})))
        for bad in ({'advisor': 'yes'}, ['advisor']):
            modops.write_json(self.base / 'catalog.json', {'schema': 'modops.modlist-catalog.v1', 'entries': [], 'world_qa': bad})
            with self.assertRaises(modops.ModopsError):
                wq.advisor_wanted(self.ctx, argparse.Namespace(world_review=False, no_world_review=False))
        seen = []
        for argv, exp in _jl('[[["go"],[false,false]],[["go","--no-world-review"],[false,true]],[["go","--world-review"],[true,false]]]'):
            with pn(modops, 'run_go', lambda args: seen.append(args) or 0):
                modops.main([*argv, '--profile', 'Smoke'])
            ae(exp, [seen[-1].world_review, seen[-1].no_world_review])

    def test_advisor_auto_on_ready_vision_node_and_arrival_settle(self):
        modops.write_json(self.base / 'catalog.json', _jl('{"schema":"modops.modlist-catalog.v1","entries":[]}'))
        node = lambda vis, ready: (lambda: [{'id': 'n', 'supports_vision': vis, 'ready': ready}])
        for env, flags, nodes, exp in (('0', {}, node(True, True), True), ('0', {'no_world_review': True}, node(True, True), False),
                                       ('0', {}, node(False, True), False), ('0', {}, node(True, False), False),
                                       ('1', {}, node(True, True), False), ('0', {}, M(side_effect=OSError), False)):
            with self.subTest(env=env, flags=flags), mock.patch.dict(os.environ, {'MODOPS_NO_MODEL_CONFIG': env}):
                at(exp is wq.advisor_wanted(self.ctx, argparse.Namespace(**{'world_review': False, 'no_world_review': False, **flags}), nodes_fn=nodes))
        frame = lambda m, s: {'path': f'{m}.png', 'image': {'mean_luma': m, 'spread_luma': s, 'grid_size': [16, 9], 'grid': [m] * 144}}
        black, lit = frame(0.44, 3.45), frame(42.0, 26.0)
        cap, waits = M(), M(return_value=False)
        ae(((lit, False), 0, 0), (wq._await_arrival_world_frame(lit, cap, waits), cap.call_count, waits.call_count))
        cap.side_effect = [black, None, lit]
        ae(((lit, False), 3), (wq._await_arrival_world_frame(black, cap, waits), waits.call_count))
        cap.side_effect = [black, None, (last := frame(0.5, 3.4))]
        ae(((last, False), 'NATIVE_SETUP_UNAVAILABLE'),
           (wq._await_arrival_world_frame(black, cap, waits, polls=3), wq.protect_qa_player(None, last, cap, native=object())['reason']))
        cap.reset_mock()
        ae(((black, True), 0), (wq._await_arrival_world_frame(black, cap, M(return_value=True)), cap.call_count))

class ProbeFlowSmoke(WorldQaSmoke):

    def run_probe(self, *, pids=None, foreground=4242, signal=True, crash=None, dialog=None, calibrated=False, loaded=True, forbid_win32=False,
        dump_files=None, stop=None, walk_hook=None, coc=None, qa_error=None, stale=False, mo2_busy=False, coc_failure=None, advisor_client=None,
        settle=0, idle=0, flip_foreground_on_enter=False, report=False, ime_guard_factory=None, responsive=None, screenshots_override=None,
        protection_result=None, protection_hook=None, action_result=None, action_hook=None, restore_result=None, restore_hook=None,
        before_walk_hook=None, probe_kwargs=None, ctx_settings=None, budget=None, native_setup=None):
        pids = pids or (lambda: {4242})
        calls, launched, flip = {'scan': [], 'mouse': []}, {'yes': False}, {'lost': False}
        self.ctx.local_settings, self.ctx._go_launch_budget = {} if ctx_settings is None else ctx_settings, budget
        profile = self.ctx.profile_dir
        for name, data in (('modlist.txt', b'# header\n+ModA\n-ModC\n'), ('plugins.txt', b'*A.esp\n')):
            if not (profile / name).exists():
                put(profile / name, data)
        self.original_lists = {name: rbytes(profile / name) for name in wq.PROFILE_LISTS}
        if stale:
            wq.ProfileFile(profile / 'plugins.txt').__enter__()
            wq.QaModList(profile / 'modlist.txt').__enter__()
        self.launch_lists, self.launches, self.watches, self.polls_at_data_loaded, self.protection_calls, self.startup_gate_calls = ({}, [], [], [], [], [])
        self.minidump = M(return_value={'path': 'skyrim.dmp'})
        popen = M(return_value=M(poll=M(return_value=0)))
        fg_pid = lambda: 9999 if flip['lost'] else foreground

        def make_watch(_c, _s):
            w = types.SimpleNamespace(done=False, polls=0)
            w.poll = lambda: (setattr(w, 'polls', w.polls + 1), setattr(w, 'done', signal), w.done)[-1]
            w.evidence = lambda: {'done': w.done, 'events': []}
            return (self.watches.append(w), w)[-1]

        def start(*_a, **_k):
            launched['yes'] = True
            self.launches.append(1)
            self.launch_lists = {n: rbytes(profile / n) for n in wq.PROFILE_LISTS}
            return popen.return_value

        def send_scan(*a):
            calls['scan'].append(a)
            if flip_foreground_on_enter and a == (wq.SCAN['Enter'], False):
                flip['lost'] = True

        def make_focus(pid):
            evs = []
            ev = lambda: {'lost_t': 0, 'back_t': None, 'thief_pid': fg_pid(), 'thief_exe': 'synthetic.exe',
                          'owner_input': True, 'action': 'refused', 'reason': 'owner_input'}
            return types.SimpleNamespace(pid=pid, events=evs, is_front=lambda: fg_pid() == pid,
                wait=lambda **_kw: (evs.append((e := ev())), {'back': False, 'failure': None, 'event': e})[-1])

        def make_ime(pid):
            last = {'status': 'IME_UNVERIFIED', 'pid': pid, 'hwnd': None, 'error': 'FAKE_TEST_ONLY'}
            return types.SimpleNamespace(last=last, ensure=lambda **_kw: dict(last))

        def protect(*a, **_kw):
            return (self.protection_calls.append(a), protection_hook() if protection_hook else None,
                    protection_result or {'status': 'SENT', 'command': 'prepare'})[-1]
        native_mock = M(reply_timeouts=0, cleanup=M(return_value=[]),
            restore=M(side_effect=lambda **_kw: (restore_hook() if restore_hook else None) or restore_result or {'status': 'VERIFIED'}))
        if native_setup:
            native_setup(native_mock)
        real_sleep, vclk = time.sleep, [time.monotonic()]
        step_s = lambda s: 0.002 if abs(float(s or 0) - 0.25) < 1e-06 else max(float(s or 0), 0.005)
        fake_sleep = (lambda s: vclk.__setitem__(0, vclk[0] + step_s(s))) if advisor_client is None else (
            lambda s: (real_sleep(0.003), vclk.__setitem__(0, vclk[0] + min(step_s(s) if abs(float(s or 0) - 0.25) < 1e-06 else max(float(s or 0), 0.02), 0.15))))
        fg_win = lambda: {'hwnd': 100 if fg_pid() == 4242 else 200, 'pid': fg_pid(),
                          'exe': 'skyrimse.exe' if fg_pid() == 4242 else 'other.exe',
                          'class': 'Skyrim' if fg_pid() == 4242 else 'Other',
                          'title': 'Skyrim Special Edition' if fg_pid() == 4242 else 'Other'}
        st_rv = {**_jl('{"_skyrim_hwnd":100,"_last_input_tick":1000,"_process_cpu_seconds":1.5,"_dialog_dlls":["Bad.dll"],'
                       '"desktop_isolation_status":{"thread_desktop":null,"input_desktop":null,"isolated":false}}'),
                 'skyrim_dll_dialog': dialog}
        st_new = {'FocusRecovery': make_focus, 'skyrim_pids': lambda **_k: pids() if launched['yes'] else set(),
                  'latest_crash': lambda _c, after=None: crash if after is not None else None,
                  'MENU_TIMEOUT': 0.05, 'MENU_SETTLE': 0, '_write_minidump': self.minidump, 'stop_owned_skyrim': stop or M()}
        st_se = {'display_awake': lambda: contextlib.nullcontext(False), '_foreground_window_info': fg_win,
                 '_data_loaded': lambda *a, **k: self.polls_at_data_loaded.append(self.watches[0].polls if self.watches else None) or loaded,
                 '_foreground_skyrim': AssertionError('Skyrim must never be activated')}
        wq_rv = {'NativeQAControl': native_mock, '_skyrim_hwnd': 100, 'coc_log_tail': ['tail line'],
                 'mo2_running': mo2_busy, 'coc_command_failure': coc_failure, 'empty_terminals': set(),
                 'coc_plugin_evidence': coc or _jl(
                     '{"loaded":true,"line":"plugin CocOnLoad.dll (00000001 CocOnLoad 01000010) loaded correctly (handle 7)",'
                     '"rejected_lines":[],"log":"skse64.log"}'
                 )}
        wq_new = {'focus_qa': getattr(self, 'focus', M(return_value={'status': 'PASS'})),
                  'WORLD_SETTLE': settle, 'WORLD_TIMEOUT': 0.05, 'DUMP_WAIT': 0.05, 'WORLD_SIGNAL_CALIBRATED': calibrated,
                  'SignalWatch': make_watch, '_send_scan': send_scan, '_send_mouse': lambda *a: calls['mouse'].append(a)}
        wq_se = {'run_action_qa': lambda *a, **kw: (action_hook() if action_hook else None) or action_result or {'status': 'PASS'},
                 'protect_qa_player': protect, '_foreground_hwnd': lambda: 100 if fg_pid() == 4242 else 200, '_foreground_pid': fg_pid}
        patches = [
            pm('modops_worldqa_startup.await_action_startup_quiet',
               se=lambda **kw: self.startup_gate_calls.append(len(self.protection_calls)) or {'status': 'PASS'}),
            mock.patch('modops_ime.GameImeGuard', ime_guard_factory or make_ime),
            pn(modops, 'skyrim_running', lambda: launched['yes']),
            *(po(stability, k, v) for k, v in st_rv.items()), *(pn(stability, k, v) for k, v in st_new.items()),
            *(po(stability, k, se=v) for k, v in st_se.items()),
            po(stability, '_thread_dump_files', set(), se=dump_files),
            *(po(wq, k, v) for k, v in wq_rv.items()), *(pn(wq, k, v) for k, v in wq_new.items()),
            *(po(wq, k, se=v) for k, v in wq_se.items()),
            po(wq, 'ensure_qa_mod', {'mod': wq.COC_MOD, 'commit': COMMIT, 'header': dict(HEADER_OK)}, se=qa_error),
            po(wq.time, 'sleep', se=fake_sleep), po(wq.time, 'monotonic', se=lambda: vclk[0]), po(wq.subprocess, 'Popen', se=start),
        ]
        if responsive is not None:
            patches.append(po(wq, 'owned_skyrim_window_hung', responsive))
        if forbid_win32:
            patches.append(po(wq.ctypes, 'WinDLL', se=AssertionError('no Win32 call on this path'), create=True))
        if walk_hook or before_walk_hook:
            real_walk = wq.walk_phase
            patches.append(pn(wq, 'walk_phase', lambda *a, **k: (before_walk_hook() if before_walk_hook else None,
                (out := real_walk(*a, **k)), walk_hook() if walk_hook else None, out)[-1]))
        with contextlib.ExitStack() as stack:
            for p in patches:
                stack.enter_context(p)
            result = (wq.world_qa if report else wq.live_world_probe)(self.ctx, walk_seconds=7, idle_seconds=idle,
                screenshots=advisor_client is not None if screenshots_override is None else screenshots_override,
                review=advisor_client is not None, advisor_client=advisor_client, **(probe_kwargs or {}))
        return (result, calls)

    def assert_inis_restored(self):
        af(any(self.pf(n).exists() for n in wq.PROFILE_INIS))
        ae(([], self.original_lists), ([p.name for p in self.ctx.profile_dir.glob('*.modops-worldqa*')],
            {n: rbytes(self.pf(n)) for n in wq.PROFILE_LISTS}))

    def check_probe(self, exp=None, **kw):
        res, calls = self.run_probe(**kw)
        if exp:
            ae(exp, (res['status'], res['reason']))
        self.assert_inis_restored()
        return (res, calls)

    def test_in_game_message_box_paths(self):
        ev = _jl('{"open":true,"source":"MessageBoxMenu_open_close_event","line":"opened"}')
        with po(wq, 'message_box_menu_evidence', ev), po(wq, 'capture_window', {'path': 'message.png'}) as cap:
            res, calls = self.check_probe(('UNVERIFIED', 'IN_GAME_MESSAGE_BOX'), forbid_win32=True)
        ae(('message.png', 1, {'scan': [], 'mouse': []}), (_at(res, 'evidence.in_game_message_box.screenshot.path'), cap.call_count, calls))
        active = {'open': False}
        with po(wq, 'message_box_menu_evidence', se=lambda *_: ev if active['open'] else None), po(wq, 'capture_window', {'path': 'walk-message.png'}):
            res, _ = self.check_probe(('UNVERIFIED', 'IN_GAME_MESSAGE_BOX'), before_walk_hook=lambda: active.update(open=True))
        ae('walk-message.png', _at(res, 'evidence.in_game_message_box.screenshot.path'))
        with po(wq, 'message_box_menu_evidence', {'open': True}), po(wq, 'capture_window', se=OSError('capture denied')):
            res, calls = self.check_probe(('UNVERIFIED', 'IN_GAME_MESSAGE_BOX'))
        ae(([], True), (calls['scan'], 'capture denied' in _at(res, 'evidence.in_game_message_box.screenshot.error')))
        active['open'] = False
        with po(wq, 'message_box_menu_evidence', se=lambda *_: {'open': True} if active['open'] else None), \
             po(wq, 'capture_window', {'path': 'action-message.png'}):
            res, _ = self.check_probe(('UNVERIFIED', 'IN_GAME_MESSAGE_BOX'), calibrated=True,
                action_result={'status': 'FAIL', 'reason': 'GAME_HEALTH_FAILED'}, action_hook=lambda: active.update(open=True),
                restore_result={'status': 'UNVERIFIED'})
        ae('UNVERIFIED', _at(res, 'qa_player_restore.status'))

    def test_protection_actions_restore_and_oar_baseline(self):
        put((oar := self.ini / 'SKSE/OpenAnimationReplacer.log'), 'old FATAL\n')
        os.utime(oar, (1, 1))
        rb = Path.read_bytes
        with pn(Path, 'read_bytes', lambda p: _err(PermissionError('stale absent OAR log denied')) if p == oar else rb(p)):
            res, _ = self.check_probe(calibrated=True)
        err = res['evidence']['action_log_baseline_errors'][oar.name]
        ae((True, 'PASS', ['PermissionError', 'stale absent OAR log denied', str(oar)]),
           (bool(res['walk']['actions']), res['actions']['status'], _pk(err, 'type error path')))
        oar.unlink()
        order = []
        res, _ = self.check_probe(calibrated=True, protection_hook=lambda: order.append('prepare'),
            action_hook=lambda: order.append('actions'),
            before_walk_hook=lambda: (ae(1, len(self.protection_calls)), order.append('walk')),
            restore_hook=lambda: order.append('restore'))
        ae((_jl('["prepare","actions","walk","restore"]'), 1, [1], ['prepare', 'VERIFIED'], True),
           (order, len(self.protection_calls), self.startup_gate_calls,
            _pk(res, 'qa_player_protection.command qa_player_restore.status'), bool(res['walk']['actions'])))
        alive = {'v': True}
        drop = lambda: alive.update(v=False)
        apids = lambda: {4242} if alive['v'] else set()
        for label, kw, exp in (
            ('prot_refused', dict(protection_result={'status': 'REFUSED'}), ['UNVERIFIED', 'QA_PLAYER_PROTECTION_UNVERIFIED', False]),
            ('prot_exit', dict(pids=apids, protection_result={'status': 'REFUSED'}, protection_hook=drop), ['CRASH', 'PROCESS_EXIT', False]),
            ('act_hung', dict(calibrated=True, action_result={'status': 'FAIL', 'reason': 'ACTION_WINDOW_HUNG'}),
             ['UNVERIFIED', 'ACTION_QA_ACTION_WINDOW_HUNG', False]),
            ('act_exit', dict(pids=apids, calibrated=True, action_result={'status': 'FAIL', 'reason': 'GAME_HEALTH_FAILED'}, action_hook=drop),
             ['CRASH', 'PROCESS_EXIT', False]),
            ('rest_unv', dict(calibrated=True, restore_result={'status': 'UNVERIFIED'}), ['UNVERIFIED', 'QA_PLAYER_RESTORE_UNVERIFIED', True])):
            with self.subTest(label=label):
                alive['v'] = True
                res, _ = self.check_probe(**kw)
                _ck(res, 'status reason walk!', exp)
                if label == 'act_hung':
                    at('idle_end' not in [r['event'] for r in res['evidence']['timeline']])
        res, _ = self.run_probe(calibrated=True, action_result={'status': 'FAIL', 'reason': 'ACTION_WINDOW_HUNG'},
            restore_result={'status': 'UNVERIFIED', 'error': 'NATIVE_REPLY_TIMEOUT'})
        _ck(res, 'status reason qa_player_restore.status secondary_reasons',
            '["UNVERIFIED","ACTION_QA_ACTION_WINDOW_HUNG","UNVERIFIED",["QA_PLAYER_RESTORE_UNVERIFIED"]]')

    def test_ime_retry_at_responsive_menu_settle(self):
        import modops_ime as ime

        class FakeBackend:

            def __init__(self):
                self.reads, self.open, self.messages = 0, True, []
            pid_of = lambda self, h: 4242 if h in (100, 200) else None
            get_context = lambda self, h: None
            default_ime_hwnd = lambda self, h: 200

            def message(self, hwnd, command, value=0, timeout_ms=300):
                self.messages.append((hwnd, command, timeout_ms))
                if command == 5:
                    self.reads += 1
                    if self.reads == 1:
                        raise TimeoutError('loading thread is busy')
                    return int(self.open)
                self.open = False
                return 1
        backend, real_guard = FakeBackend(), ime.GameImeGuard
        res, _ = self.run_probe(ime_guard_factory=lambda pid: real_guard(pid, backend=backend, main_hwnd=lambda _p: 100),
            responsive=_jl('{"source":"IsHungAppWindow","window_found":true,"hung":false}'))
        _ck(res, 'ime.status ime.attempt_count ime.after evidence.ime_responsiveness.0.phase', '["IME_CLOSED",2,false,"menu_settled"]')
        ae((['first_seen', 'menu_settled'], ['IME_UNVERIFIED', 'IME_CLOSED']),
           ([e['phase'] for e in res['ime']['attempts']], [e['status'] for e in res['ime']['attempts']]))
        at(all(h == 200 and t <= 300 for h, _, t in backend.messages))

    def test_probe_core_outcomes_occlusion_and_crashes(self):
        empty_c = {'scan': [], 'mouse': []}
        res, calls = self.check_probe(('UNVERIFIED', 'WORLD_UNCALIBRATED'))
        _ck(res, ('verified crashed process_alive stage cell walk.status walk.log.0.action '
                  'evidence.data_loaded evidence.coc_on_load.loaded evidence.coc_on_load.log_tail evidence.papyrus'),
            '[false,false,true,"world","riverwood","DONE","forward",true,true,["tail line"],{"done":true,"events":[]}]')
        at(res['walk']['actions'] > 0 and res['walk']['seconds'] >= 7 and calls['scan'] and calls['mouse'])
        ae(([True], 1, [1]), ([f['skyrim'] for f in res['evidence']['foreground']], len(self.watches), self.polls_at_data_loaded))
        at({'menu', 'signal', 'final'} <= {s['label'] for s in res['evidence']['calibration']['samples']})
        ae(_jl('["skyrim_started","data_loaded","coc_plugin_loaded","menu_settled","world_signal","actions_start","actions_end","walk_start","walk_end","idle_start","idle_end"]'),
           [e['event'] for e in res['evidence']['timeline']])
        self.assertRegex(res['evidence']['launched_at_local'], '[+-]\\d\\d:\\d\\d$')
        ae((f'# header\n+{wq.COC_MOD}\n+ModA\n-ModC\n'.encode(), self.original_lists['plugins.txt']),
           (self.launch_lists['modlist.txt'], self.launch_lists['plugins.txt']))
        self.check_probe(('PASS', 'ALIVE'), calibrated=True)
        bright = WorldCalibrationSmoke.synthetic_image(reverse=True)
        dim = {**copy.deepcopy(bright), 'mean_luma': 5.98, 'spread_luma': 3.01}
        imgs = {'after-walk': dim, 'after-walk-recovery-1': dim, 'after-walk-recovery-2': bright}

        def fake_cap(pid, path, **kw):
            put(path, b'synthetic screenshot')
            return {'path': str(path), 'image': copy.deepcopy(imgs.get(path.stem, bright)), 'size': [64, 36]}
        with po(wq, 'capture_window', se=fake_cap):
            res, calls = self.check_probe(calibrated=True, screenshots_override=True)
        _ck(res, 'walk.occlusion_recovery.triggered walk.occlusion_recovery.attempts walk.occlusion_recovery.recovered', '[true,2,true]')
        ae((_jl('["arrival","after-walk-occluded-1","after-walk-occluded-2","after-walk","final"]'), bright, 2, True),
           ([r['label'] for r in res['screenshots']], next(r['image'] for r in res['screenshots'] if r['label'] == 'after-walk'),
            sum((s, up) == (wq.SCAN['S'], False) for s, up in calls['scan']), all(Path(r['path']).is_file() for r in res['screenshots'])))
        with po(wq, 'recover_after_walk_occlusion', se=AssertionError('disabled')) as rec_mock:
            res, calls = self.run_probe(calibrated=True, screenshots_override=False)
        rec_mock.assert_not_called()
        at('occlusion_recovery' not in res['walk'] and res['screenshots'] == [] and wq.SCAN['S'] not in [c for c, _ in calls['scan']])
        res, calls = self.check_probe(('UNVERIFIED', 'WORLD_TIMEOUT'), signal=False, calibrated=True)
        ae((False, empty_c), (res['crashed'], calls))
        res, calls = self.check_probe(('UNVERIFIED', 'NOT_FOREGROUND'), foreground=999, calibrated=True)
        _ck(res, 'crashed verified process_alive walk.status walk.refused walk.actions evidence.world_signal!',
            '[false,false,true,"NOT_FOREGROUND",true,0,true]')
        ae((empty_c, [False]), (calls, [f['skyrim'] for f in res['evidence']['foreground']]))
        res, calls = self.run_probe(foreground=999, signal=False, calibrated=True)
        ae(('UNVERIFIED', 'WORLD_TIMEOUT', empty_c), (res['status'], res['reason'], calls))
        alive = {'yes': True}
        res, calls = self.check_probe(('CRASH', 'PROCESS_EXIT'), pids=lambda: {4242} if alive['yes'] else set(), foreground=999,
            walk_hook=lambda: alive.update(yes=False))
        ae(empty_c, calls)
        self.make_mods()
        put((log := self.ini / 'SKSE/crash-2026-11-09.log'), CRASH_LOG)
        seen = iter([{4242}])
        _ck(self.check_probe(('CRASH', 'PROCESS_EXIT'), pids=lambda: next(seen, set()),
            crash={'log': str(log), 'mtime': 1.0, 'suspects': {}})[0], 'crashed crash.mapping.probable_mod', '[true,"ModE"]')
        _ck(self.run_probe(dialog='Skyrim - missing DLL')[0], 'status reason dlls', '["CRASH","DLL_DIALOG",["Bad.dll"]]')
        gen = ({4242} if i == 0 else _err(subprocess.TimeoutExpired('tasklist', 15)) for i in range(2))
        af(self.check_probe(('UNVERIFIED', 'QA_DRIVER_UNVERIFIED'), pids=lambda: next(gen))[0]['crashed'])

    def test_stalls_setup_errors_and_coc_failures(self):
        _cx, empty_c = self.ctx, {'scan': [], 'mouse': []}
        for fg in (999, None):
            with self.subTest(fg=fg):
                res, calls = self.check_probe(('UNVERIFIED', 'MAIN_MENU_TIMEOUT'), loaded=False, foreground=fg, forbid_win32=True)
                _ck(res, 'stall.thread_dump_sent stall.cpu_seconds_in_10s stall.minidump', '[false,{"4242":0.0},{"path":"skyrim.dmp"}]')
                ae((empty_c, True), (calls, 'thread dump hotkey skipped' in _at(res, 'stall.thread_dump_skipped')))
                self.minidump.assert_called_once_with(_cx, 4242)
        res, calls = self.run_probe(loaded=False, forbid_win32=True)
        ae(_jl('[true,[[29,false],[42,false],[88,false],[88,true],[42,true],[29,true]],true]'),
           [_at(res, 'stall.thread_dump_sent'), [list(x) for x in calls['scan']], 'no new Crash Logger thread dump' in _at(res, 'stall.errors.0')])
        self.minidump.assert_called_once()
        dump, seen = self.base / 'threaddump-1.log', []

        def files(_ctx):
            seen.append(1)
            if len(seen) == 1:
                return set()
            put(dump, 'dump')
            os.utime(dump, (9000000000.0, 9000000000.0))
            return {dump}
        res, _ = self.run_probe(loaded=False, dump_files=files)
        ae(([str(dump)], None, 0), (_at(res, 'stall.thread_dumps'), _at(res, 'stall.minidump'), self.minidump.call_count))
        put((ini := self.pf('Skyrim.ini')), (orig := b'[Papyrus]\nbEnableLogging=0\n'))
        with po(wq.ProfileIni, '__enter__', se=OSError('disk full')):
            res, _ = self.run_probe()
        _ck(res, 'status reason stage', '["UNVERIFIED","QA_DRIVER_UNVERIFIED","setup"]')
        ae(([], orig, True), (self.launches, rbytes(ini), 'disk full' in res['error']))
        ini.unlink()
        with po(wq.ProfileIni, '__enter__', se=wq.RestoreFailed('locked')), self.assertRaises(wq.RestoreFailed):
            self.run_probe()
        ae([], self.launches)
        res, _ = self.check_probe(('UNVERIFIED', 'WORLD_UNCALIBRATED'), stop=M(side_effect=subprocess.TimeoutExpired('taskkill', 20)))
        ain('TimeoutExpired', _at(res, 'evidence.cleanup_error'))
        with self.assertRaises(RuntimeError):
            self.run_probe(walk_hook=lambda: _err(RuntimeError('probe bug')))
        self.assert_inis_restored()
        self.check_probe(stale=True)
        ae(f'# header\n+{wq.COC_MOD}\n+ModA\n-ModC\n'.encode(), self.launch_lists['modlist.txt'])
        rejected = 'plugin CocOnLoad.dll (00000001 CocOnLoad 01000010) reported as incompatible during load 0 (handle 0)'
        res, calls = self.check_probe(('UNVERIFIED', 'COC_PLUGIN_NOT_LOADED'),
            coc={'loaded': False, 'line': None, 'rejected_lines': [rejected], 'log': 'skse64.log'})
        _ck(res, 'crashed process_alive stage evidence.coc_on_load.rejected_lines evidence.world_signal!', [False, True, 'loading', [rejected], False])
        ae((empty_c, ['skyrim_started', 'data_loaded']), (calls, [e['event'] for e in res['evidence']['timeline']]))
        res, _ = self.check_probe(('UNVERIFIED', 'QA_TOOL_REFUSED'), qa_error=wq.QaToolError('SKSE/Plugins/CocOnLoad.dll: SHA256 mismatch'))
        ae(('setup', [], True), (res['stage'], self.launches, 'SHA256 mismatch' in res['error']))
        clog = self.ini / 'SKSE/crash-qa.log'
        put(self.mp(wq.COC_MOD) / wq.COC_DLL, b'x')
        put(clog, crash_log('CALL STACK ([P]robable / [S]tack scan):\n' + frames(_jl('[["P","SkyrimSE.exe","+0D2B8D8"],["P","ModOpsQACoc.dll","+0001234"]]'))))
        seen = iter([{4242}])
        res, _ = self.check_probe(('CRASH', 'PROCESS_EXIT'), pids=lambda: next(seen, set()), crash={'log': str(clog), 'mtime': 1.0, 'suspects': {}})
        ae(wq.COC_MOD, _at(res, 'crash.mapping.probable_mod'))
        res, calls = self.run_probe(stale=True, mo2_busy=True)
        _ck(res, 'status reason stage verified crashed', '["UNVERIFIED","MO2_ALREADY_RUNNING","setup",false,false]')
        ae(([], empty_c, True, ['modlist.txt.modops-worldqa', 'plugins.txt.modops-worldqa']),
           (self.launches, calls, f'+{wq.COC_MOD}\n'.encode() in rbytes(self.pf('modlist.txt')),
            sorted(p.name for p in _cx.profile_dir.glob('*.modops-worldqa*'))))
        wq.restore_stale_overrides(_cx.profile_dir)
        with po(stability, '_toolhelp_processes', se=OSError('toolhelp')) as th, pn(wq.os, 'name', 'nt'), self.assertRaises(OSError):
            REAL_MO2_RUNNING()
        th.assert_called_once_with(strict=True)
        with po(wq, 'mo2_running', se=OSError('toolhelp')):
            res = wq.live_world_probe(_cx, screenshots=False)
        _ck(res, 'status reason stage', '["UNVERIFIED","QA_DRIVER_UNVERIFIED","setup"]')
        ae([], list(_cx.profile_dir.glob('*.modops-worldqa*')))
        for tbl, exp in (({4242: (1, 'ModOrganizer.exe')}, True), ({100: (1, 'explorer.exe')}, False)):
            with po(stability, '_toolhelp_processes', tbl) as th2, pn(wq.os, 'name', 'nt'):
                ae(exp, REAL_MO2_RUNNING())
                th2.assert_called_once_with(strict=True)
        line = '[2026-11-09 10:00:00] [error] console menu not found'
        res, calls = self.check_probe(('UNVERIFIED', 'COC_COMMAND_NOT_DELIVERED'), signal=False, coc_failure=line)
        _ck(res, 'stage process_alive evidence.coc_on_load.failure_line evidence.coc_on_load.log_tail evidence.world_signal!',
            ['world', True, line, ['tail line'], False])
        ae(empty_c, calls)
        ae('WORLD_UNCALIBRATED', self.run_probe(signal=True, coc_failure='empty command')[0]['reason'])
        put((coc_log := self.ini / 'SKSE' / wq.COC_LOG), '[info] started\n[error] event=QA_CONSOLE_NOT_READY\n')
        ae(('[error] event=QA_CONSOLE_NOT_READY', None),
           (wq.coc_command_failure(_cx, (mt := coc_log.stat().st_mtime) - 1), wq.coc_command_failure(_cx, mt + 5)))
        put(coc_log, '[info] command sent\n')
        at(wq.coc_command_failure(_cx, 0) is None)
        coc_log.unlink()
        at(wq.coc_command_failure(_cx, 0) is None)

    def advisor_probe(self, client, **kw):
        shots, real_submit = iter(range(1, 100000)), wq.LiveAdvisor.submit

        def submit(adv, *a, **k):
            if (sent := real_submit(adv, *a, **k)):
                wait_for(lambda: not adv.running or (client.started.is_set() and adv._slot is None and not adv.in_flight))
            return sent
        with pn(wq.LiveAdvisor, 'submit', submit), pn(wq, 'ADVISOR_EVERY', 0), \
             pn(wq, 'capture_window', lambda pid, path, **_k: {'path': str(path), 'size': [1, 1], 'n': next(shots)}):
            return self.run_probe(advisor_client=client, **kw)

    enter_taps = staticmethod(lambda calls, up=False: [a for a in calls['scan'] if a == (wq.SCAN['Enter'], up)])

    def test_advisor_in_probe(self):
        with po(wq, 'LiveAdvisor', se=AssertionError('no advisor')):
            at('advisor' not in self.run_probe()[0])
        mb = lambda **k: FakeSystemOne(screen='message_box', action=wq.ENTER_ACTION, **k)
        res, calls = self.advisor_probe(mb(), settle=1.5)
        ae((3, 3, 3, 3, [3, 'UNVERIFIED', 'WORLD_UNCALIBRATED']), (len(self.enter_taps(calls)), len(self.enter_taps(calls, up=True)),
            sum(1 for c in res['advisor']['calls'] if c['action_taken'] == 'ENTER_SENT'), len(res['evidence']['advisor_input']),
            _pk(res, 'advisor.summary.actions_taken status reason')))
        self.assert_inis_restored()
        res, calls = self.advisor_probe(mb(), settle=1.5, flip_foreground_on_enter=True)
        ae((1, 1, 1, [True]), (len(self.enter_taps(calls)),
            [c['action_taken'] for c in res['advisor']['calls'] if c['action_taken']].count('ENTER_INTERRUPTED'),
            _at(res, 'advisor.summary.actions_taken'), [e.get('interrupted') for e in res['evidence']['advisor_input']]))
        res, calls = self.advisor_probe(mb(), foreground=9999, idle=1.0)
        ae(([], [0, 'NOT_FOREGROUND'], True), (calls['scan'], _pk(res, 'advisor.summary.actions_taken reason'),
            'REFUSED_NOT_FOREGROUND' in [c['action_taken'] for c in res['advisor']['calls']]))
        res, _ = self.advisor_probe(FakeSystemOne(), foreground=9999, idle=0.3)
        at((taken := [Path(c['screenshot']).name for c in res['advisor']['calls']]) and not [n for n in taken if n.startswith('advisor-')])
        res, _ = self.advisor_probe((client := FakeSystemOne()), settle=0.5)
        at(any(Path(c['screenshot']).name.startswith('advisor-') for c in res['advisor']['calls'])
           and {c['stage'] for c in res['advisor']['calls']} <= set('main_menu_wait menu_settle world_wait world_settle walk idle'.split()))
        ae(set('stage seconds_since_launch controller_signal walk_action'.split()), set(client.calls[0]['state']))
        hostile = _jl('{"screen":"black_or_frozen","render_defect":0.99,"error_text":0.99,"action":"wait"}')
        for cal, exp in _jl('[[false,["UNVERIFIED","WORLD_UNCALIBRATED"]],[true,["PASS","ALIVE"]]]'):
            client = FakeSystemOne(**hostile)
            res, _ = self.advisor_probe(client, calibrated=cal, idle=0.3, walk_hook=lambda c=client: c.started.wait(10))
            ae((exp, True), (_pk(res, 'status reason'), bool(_at(res, 'advisor.summary.flagged'))))
        _ck(self.advisor_probe(FakeSystemOne(), crash=_jl('{"log":"x.log","mtime":1.0,"suspects":{}}'), settle=0.3)[0],
            'status reason', '["CRASH","NEW_CRASH_LOG"]')
        res, calls = self.advisor_probe((down := FakeSystemOne(status='down')), settle=0.3)
        _ck(res, 'status reason advisor.calls advisor.summary.available',
            '["UNVERIFIED","WORLD_UNCALIBRATED",[{"label":"SYSTEMONE_UNVERIFIED","reason":"System One is down"}],false]')
        ae(([], [], True), (down.calls, self.enter_taps(calls), res['walk']['actions'] > 0))
        self.assert_inis_restored()
        order, real_stop = [], wq.LiveAdvisor.stop
        with pn(wq.LiveAdvisor, 'stop', lambda adv: order.append('advisor.stop') or real_stop(adv)):
            res, calls = self.advisor_probe(mb(), settle=0.3, stop=M(side_effect=lambda *_a: order.append('game.stop')))
        ae((['advisor.stop', 'game.stop'], len(self.enter_taps(calls))), (order, _at(res, 'advisor.summary.actions_taken')))
        with po(modops, 'backup_saves'), self.assertRaises(KeyboardInterrupt):
            self.advisor_probe(FakeSystemOne(), report=True, walk_hook=lambda: _err(KeyboardInterrupt('walk interrupted')))
        _ck(rjson(self.pf('modops-world.json')), 'aborted advisor.summary.available', '["KeyboardInterrupt: walk interrupted",true]')

    def skse_log(self, *lines):
        put(self.ini / 'SKSE/skse64.log', 'SKSE64 runtime: initialize\n' + '\n'.join(lines) + '\n')

    def test_a_plugin_counts_as_loaded_only_when_the_log_never_rejects_it(self):
        loaded = 'plugin SKSE\\Plugins\\ModOpsQACoc.dll (01000000 ModOpsQACoc 01000000) loaded correctly (handle 9)'
        self.skse_log(loaded)
        ae((True, False), (wq.coc_plugin_evidence(self.ctx, 0)['loaded'], wq.skse_plugin_loaded(self.ctx, 0, 'coconload.dll')['loaded']))
        self.skse_log(loaded, 'ModOpsQACoc.dll failed to load (error 126)')
        af(wq.coc_plugin_evidence(self.ctx, 0)['loaded'])

    def _visual_run(self, *, camera_verdict=None, native_setup=None, deadline_s=None, ui_hook=None, session_s=None, save_effect=None,
        probe_kwargs=None, ui_phases=False, extra_patches=(), run_kwargs=None):
        self.pf(wq.PROVEN).unlink(missing_ok=True)
        import modops_actions_extra, modops_models, modops_uiqa
        self.fake_clock = {'now': 1000.0}
        camera_verdict = camera_verdict or (lambda g, **kw: {'status': 'PASS'})
        patches = [
            po(modops_uiqa, 'run_ui_checks', se=lambda *a, **kw: (ui_hook(kw) if ui_hook else None,
               {'status': 'PASS', 'phase': kw['phase'] if ui_phases else 'menus'})[-1]),
            po(modops_models, 'detect', {}), po(modops_uiqa, 'camera_group_verdict', se=camera_verdict),
            po(modops_uiqa, 'ui_verdict', {'status': 'PASS'}), po(modops_actions_extra, 'run_extra', {'status': 'PASS'}),
            po(wq, 'run_save_load_check', se=save_effect or (lambda *a, **kw: _jl('{"status":"PASS","reason":"OK","timings":{},"commands":{}}'))),
            po(wq, '_qa_history_snapshot', {}), po(wq, '_restore_qa_history', {'status': 'OK'}),
            pn(wq, 'MAIN_MENU_SIGNAL_WAIT_S', 0.0), pn(wq, 'PERF_EXTENSION_MAX_S', 0),
        ]
        if session_s is not None:
            patches += [po(wq, 'native_now', se=lambda: self.fake_clock['now']),
                        po(wq, 'native_session_end', se=lambda *_a: self.fake_clock['now'] + session_s)]
        if deadline_s is not None:
            patches.append(po(wq, 'native_session_deadline', se=lambda *_a: time.time() + deadline_s))
        with contextlib.ExitStack() as stack:
            for p in patches + list(extra_patches):
                stack.enter_context(p)
            return self.run_probe(calibrated=True, native_setup=native_setup,
                probe_kwargs={'save_check': True, 'visual_checks': True, **(probe_kwargs or {})}, **(run_kwargs or {}))[0]

    def _budget_run(self, *, left_after_menus, save_spends=0.0):
        events, ui = [], []
        setup = lambda n: (setattr(n.request, 'side_effect', lambda cmd, **kw: events.append(cmd) or 'req'),
                           setattr(n.restore, 'side_effect', lambda **kw: events.append('restore') or {'status': 'VERIFIED'}))
        ui_hook = lambda kw: (ui.append((kw['phase'], kw['deadline_s'])),
            self.fake_clock.__setitem__('now', self.fake_clock['now'] + 900.0 - left_after_menus) if kw['phase'] == 'menus' else None)
        save = lambda *a, **kw: (events.append('save_check'), self.fake_clock.__setitem__('now', self.fake_clock['now'] + save_spends),
            _jl('{"status":"PASS","reason":"OK","timings":{},"commands":{}}'))[-1]
        return (self._visual_run(native_setup=setup, ui_hook=ui_hook, session_s=900.0, save_effect=save), events, ui)

    def _visits_run(self, *, left_after_menus, console_spends=(25.0, 25.0), mcm_spends=100.0, save_spends=45.0, restore_result=None,
        walk_spends=0.0, capture_spends=0.0, idle_pause=0.0, occluded=False, probe_kwargs=None):
        import modops_combat_qa, test_visits_e18 as visits_tests
        real_stage, events, world, mono, spends = wq.run_visits_stage, [], {'current': 'riverwood', 'queue': []}, {'t': 0.0}, iter(console_spends)
        adv = lambda dt_s: self.fake_clock.__setitem__('now', self.fake_clock['now'] + dt_s)
        world_state = lambda _n: (world.__setitem__('current', world['queue'].pop(0)) if world['queue'] else None,
                                  visits_tests.Driver.CELLS[world['current']])[-1]
        console = lambda sender, command, *, capture, visit_world_closed: (
            events.append(('console', command)), adv(next(spends, 25.0)),
            world.__setitem__('queue', ['loading', 'whiterun' if 'whiterun' in command else 'dungeon']),
            _jl('{"status":"SENT","reason":"COMMAND_SUBMITTED","keys":20}'))[-1]
        stage = lambda *a, **kw: real_stage(*a, **{**kw, 'wait': lambda s: (adv(s), mono.__setitem__('t', mono['t'] + s), False)[-1],
                                                   'clock': lambda: mono['t']})
        setup = lambda n: (setattr(n.request, 'side_effect', lambda cmd, **kw: events.append(('native', cmd)) or 'req'),
                           setattr(n.restore, 'side_effect', lambda **kw: events.append(('restore', self.fake_clock['now'])) or restore_result or {'status': 'VERIFIED'}))
        save = lambda *a, **kw: (events.append(('save_check', self.fake_clock['now'])), adv(save_spends),
                                 _jl('{"status":"PASS","reason":"OK","timings":{},"commands":{}}'))[-1]
        capture = lambda pid, path, **kw: (adv(capture_spends + (idle_pause if Path(path).stem == 'final' else 0.0)),
                                           {'path': str(path), 'size': [64, 64], 'image': {}})[-1]
        patches = [po(wq, 'native_world_sample', se=world_state), po(wq, 'send_guarded_console_command', se=console),
                   po(wq, 'run_visits_stage', se=stage), po(modops_combat_qa, 'world_gate', None),
                   po(wq, 'capture_window', se=capture), po(wq, 'after_walk_occluded', occluded)]
        if walk_spends:
            patches.append(po(wq, 'walk_phase', se=lambda s, sec, chk, **kw: (adv(walk_spends),
                _jl('{"seconds":6.0,"actions":3,"refused":false,"failure":null,"status":"DONE","log":[],"interruptions":[]}'))[-1]))
        return (self._visual_run(native_setup=setup, ui_hook=lambda kw: adv(900.0 - left_after_menus if kw['phase'] == 'menus' else mcm_spends),
            session_s=900.0, deadline_s=3600.0, save_effect=save, ui_phases=True, extra_patches=patches,
            probe_kwargs=probe_kwargs, run_kwargs={'screenshots_override': True}), events)

    def test_main_menu_capture_retries_until_a_path_arrives(self):
        for frames_in, want in ((_jl('[{"error":"capture timed out"},{"error":"capture timed out"},{"path":"menu.png"}]'),
                                 ('RENDERED_MENU_EVENT_THEN_SETTLE', 2, 1)),
                                ([{'path': 'menu.png'}], ('RENDERED_MENU_EVENT_THEN_SETTLE', None, 1))):
            settles, seq = [], iter(frames_in)
            res = self._visual_run(extra_patches=(po(wq, 'main_menu_frame_when_rendered',
                se=lambda lines, cap, *, settle_s: (settles.append(settle_s), next(seq))[1]),))
            ae((want, [wq.MAIN_MENU_SETTLE_S] + [0.0] * (len(frames_in) - 1)),
               ((*_pk(res, 'main_menu_signal.status main_menu_signal.attempts?'), sum(s.get('path') == 'menu.png' for s in res['screenshots'])), settles))

    def test_s7_wer_cycles_and_skip_ui(self):
        put((backup := self.ctx.backup / 's7-budget') / 'manifest.json', '{}')
        budget, flag = modops.GameLaunchBudget(), {'clone': False}
        budget.backup = backup
        budget.details_fn = lambda pids: [{'ProcessId': p, 'ParentProcessId': 4242 if p == 5555 else 1, 'CreationDate': None,
            'ExecutablePath': None if p == 5555 else 'C:/s.exe', 'CommandLine': None if p == 5555 else 's'} for p in pids]
        res, _ = self.run_probe(pids=lambda: {4242, 5555} if flag['clone'] else {4242}, calibrated=True, budget=budget,
            before_walk_hook=lambda: flag.update(clone=True))
        _ck(res, 'status reason wer_clone.0.pid wer_clone.0.parent verified', '["CRASH","GAME_CRASH_WER_CLONE",5555,4242,false]')
        for settings, exp_len in _jl('[[{"save_check_cycles":3},3],[{},1]]'):
            seen = []

            def fake_check(ctx, sender, pid, **kw):
                n = len(seen) + 1
                if kw['history_checkpoint'] is not None:
                    kw['history_checkpoint'].clear()
                    kw['history_checkpoint']['cycle'] = n
                seen.append(kw)
                return {'status': 'FAIL' if n == 3 else 'PASS', 'reason': f'R{n}', 'timings': {}, 'commands': {'save': {'n': n}}}
            with po(wq, 'run_save_load_check', se=fake_check), po(wq, '_qa_history_snapshot', {}), po(wq, '_restore_qa_history', {'status': 'OK'}):
                res, _ = self.run_probe(calibrated=True, ctx_settings=settings, probe_kwargs={'save_check': True})
            ae(exp_len, len(seen))
            if exp_len == 3:
                _ck(res, 'save_check.reason save_check_history_command reason diagnostic.save_check_cycles', '["R3",{"n":3},"SAVE_CHECK_R3",3]')
                ae((3, 'world_qa_final'), (len(res['save_check_cycles']), seen[1]['closed_world_reference']['source']))
                at(seen[1]['history_checkpoint'] is not seen[2]['history_checkpoint']
                   and seen[1]['closed_world_reference'] is not seen[0]['closed_world_reference'])
            else:
                at('save_check_cycles' not in res and 'diagnostic' not in res)
        import modops_uiqa
        with pn(modops_uiqa, 'run_ui_checks', (ui := M(return_value={'status': 'PASS', 'phase': 'menus'}))):
            res = self._visual_run(run_kwargs={'ctx_settings': {'skip_ui_menus': True}})
        ui.assert_not_called()
        at(res['ui_qa'] == {'status': 'SKIPPED_DIAGNOSTIC'} and res['status'] != 'PASS')

    def test_session_budget_visits_and_vision_ordering(self):
        _, _, ui = self._budget_run(left_after_menus=800.0)
        with pn(wq, 'PERF_EXTENSION_MAX_S', 0):
            later = sum(wq.native_step_cost_s(s) for s in wq.MENUS_LATER_STEPS) + wq.NATIVE_TAIL_S
        self.assertAlmostEqual(900.0 - later, ui[0][1], places=3)
        res, ev, _ = self._budget_run(left_after_menus=60.0)
        _ck(res, 'status reason walk! evidence.native_session_budget.0.step', '["UNVERIFIED","NATIVE_SESSION_BUDGET",false,"walk_perf"]')
        ae((False, True), ('save_check' in ev, 'restore' in ev))
        res, ev, _ = self._budget_run(left_after_menus=150.0)
        _ck(res, 'walk! status reason save_check.status save_check.reason', '[true,"UNVERIFIED","NATIVE_SESSION_BUDGET","UNVERIFIED","NATIVE_SESSION_BUDGET"]')
        ae((False, 'restore'), ('save_check' in ev, ev[-1]))
        res, ev, ui = self._budget_run(left_after_menus=500.0, save_spends=300.0)
        _ck(res, 'status reason evidence.native_session_budget.0.step', '["UNVERIFIED","NATIVE_SESSION_BUDGET","mcm_min"]')
        ae((True, ['menus'], 'restore'), ('save_check' in ev, [p for p, _ in ui], ev[-1]))
        res, ev, ui = self._budget_run(left_after_menus=600.0, save_spends=45.0)
        at('save_check' in ev and [p for p, _ in ui] == ['menus', 'mcm'] and res['reason'] != 'NATIVE_SESSION_BUDGET'
           and 'native_session_budget' not in res['evidence'])
        self.assertAlmostEqual(555.0 - wq.native_step_cost_s('visits') - wq.native_step_cost_s('menu_close') - wq.NATIVE_TAIL_S, ui[1][1], places=3)
        res, ev = self._visits_run(left_after_menus=551.0)
        _ck(res, 'status reason visits.whiterun.status visits.dungeon.status save_check.status evidence.native_session_budget!',
            '["PASS","ALIVE","PASS","PASS","PASS",false]')
        ae(([('console', 'coc whiterunorigin'), ('console', 'coc bleakfallsbarrow01')], 'restore'),
           ([e for e in ev if e[0] == 'console'], ev[-1][0]))
        res, ev = self._visits_run(left_after_menus=551.0, console_spends=(260.0, 25.0))
        _ck(res, 'status reason visits.whiterun.status visits.dungeon.status visits.dungeon.reason evidence.native_session_budget.0.step',
            '["UNVERIFIED","NATIVE_SESSION_BUDGET","PASS","NOT_RUN","NATIVE_SESSION_BUDGET","visit"]')
        ae(([('console', 'coc whiterunorigin')], 'restore'), ([e for e in ev if e[0] == 'console'], ev[-1][0]))
        res, ev = self._visits_run(left_after_menus=551.0, mcm_spends=340.0)
        _ck(res, 'status reason visits.whiterun.status visits.whiterun.reason visits.dungeon.status visits.dungeon.reason',
            '["UNVERIFIED","NATIVE_SESSION_BUDGET","NOT_RUN","NATIVE_SESSION_BUDGET","NOT_RUN","NATIVE_SESSION_BUDGET"]')
        ae(([], 'restore'), ([e for e in ev if e[0] == 'console'], ev[-1][0]))
        for name, kw in _jl((
            '[["walk",{"left_after_menus":60.0}],["save_check",{"left_after_menus":190.0}],'
            '["mcm",{"left_after_menus":551.0,"save_spends":300.0}],["visit",{"left_after_menus":551.0,"mcm_spends":340.0}]]'
        )):
            with self.subTest(skip=name):
                res, ev = self._visits_run(restore_result={'status': 'UNVERIFIED', 'error': 'X'}, **kw)
                _ck(res, 'status reason qa_player_restore.status', '["UNVERIFIED","QA_PLAYER_RESTORE_UNVERIFIED","UNVERIFIED"]')
                ae((1, True), (len([e for e in ev if e[0] == 'restore']), bool(res['evidence']['native_session_budget'])))
        with pn(wq, 'PERF_EXTENSION_MAX_S', 0):
            cost = wq.native_step_cost_s('walk_perf') + wq.native_step_cost_s('idle') + wq.NATIVE_TAIL_S
        res, ev = self._visits_run(left_after_menus=cost + 0.001, walk_spends=wq.WALK_SECONDS + 30.0, capture_spends=wq.CAPTURE_TIMEOUT_S,
            idle_pause=wq.WALK_FOREGROUND_RETURN_S, occluded=True, probe_kwargs={'save_check': False})
        restore_at = next(e[1] for e in ev if e[0] == 'restore')
        at(_at(res, 'walk.occlusion_recovery.attempts') == 4
           and 1000.0 + 900.0 - cost + wq.NATIVE_TAIL_S < restore_at <= 1000.0 + 900.0 - wq.NATIVE_RESTORE_S - wq.NATIVE_RESERVE_S)
        with pn(wq, 'WALK_MAX_INTERRUPTIONS', 0), pn(wq, 'PERF_EXTENSION_MAX_S', 0):
            at(wq.native_step_cost_s('walk_perf') + wq.native_step_cost_s('idle') + wq.NATIVE_TAIL_S < cost - 29.0)
        import modops_uiqa
        release, events = threading.Event(), []
        try:
            begin = time.monotonic()
            with pn(wq, 'VISION_RESULT_TIMEOUT_S', 0):
                res = self._visual_run(camera_verdict=lambda g, **kw: release.wait(30) or {'status': 'PASS'},
                    native_setup=lambda n: (setattr(n.request, 'side_effect', lambda c, **kw: events.append(c) or 'req'),
                    setattr(n.restore, 'side_effect', lambda **kw: events.append('restore') or {'status': 'VERIFIED'})), deadline_s=0.5)
        finally:
            release.set()
        at(time.monotonic() - begin < 10)
        gating = res['camera_qa'][modops_uiqa.CAMERA_GATING_GROUP]
        _ck(res, 'qa_equipment_restore.status status reason', '["VERIFIED","UNVERIFIED","VISUAL_OR_ACTION_QA_UNVERIFIED"]')
        ae((['equipment_restore', 'restore'], 'UNVERIFIED', True),
           ([e for e in events if e in ('equipment_restore', 'restore')], gating['status'], gating['reason'].startswith('JUDGE_NATIVE_SESSION_DEADLINE:')))
        events = []
        res = self._visual_run(camera_verdict=lambda g, **kw: (at(callable(kw.get('time_left'))), events.append('camera'), {'status': 'PASS'})[-1],
            native_setup=lambda n: setattr(n.request, 'side_effect', lambda c, **kw: events.append(c) or 'req'),
            ui_hook=lambda kw: events.append('ui:' + kw['phase']))
        fc = events.index('camera')
        at(events.index('ui:menus') < fc and events.index('equipment_restore') < fc and res['evidence']['vision_jobs_submitted'] >= 2)
        for exp_proof, exp_reason in ((['...QA_EQUIPMENT_RESTORED_VERIFIED', '...QA_NATIVE_STATE_RESTORED_VERIFIED', '...QA_NATIVE_SESSION_EXPIRED'],
                                       'QA_NATIVE_SESSION_EXPIRED'), (None, 'QA_PLAYER_RESTORE_UNVERIFIED')):
            res = self._visual_run(native_setup=lambda n, ep=exp_proof: (setattr(n.await_state, 'side_effect', wq.NativeQAError('NATIVE_REPLY_TIMEOUT')),
                setattr(n, 'session_expiry_restore', M(return_value=ep))))
            _ck(res, 'status reason walk! qa_equipment_restore.native_session_expired?', ['UNVERIFIED', exp_reason, False, exp_proof])

    def test_a_game_that_stops_answering_is_a_freeze_and_keeps_the_report_of_its_threads(self):
        dead = wq.NativeQAError('NATIVE_REPLY_TIMEOUT')
        for ans1, reason in ((dead, 'GAME_FROZEN'), ('req', 'QA_PLAYER_RESTORE_UNVERIFIED')):
            def setup(n, a1=ans1):
                n.reply_timeouts, n.restore.side_effect = 1, dead
                n.request.side_effect = lambda c, **kw: (_ for _ in ()).throw(a1) if kw.get('timeout') == 10.0 and a1 is dead else 'req'
            with po(wq, 'stall_evidence', {'thread_dumps': ['t.log']}) as stall:
                res = self._visual_run(native_setup=setup)
            frozen = reason == 'GAME_FROZEN'
            ae(('UNVERIFIED', frozen, {'thread_dumps': ['t.log']} if frozen else None, frozen),
               (res['status'], 'GAME_FROZEN' in (res['reason'], *res.get('secondary_reasons', ())), res['evidence'].get('freeze'), stall.called))

    def test_another_window_takes_the_focus_for_a_moment(self):
        native, st = M(), M(_foreground_skyrim=lambda pid, allow_alt: (True, None))
        look = lambda **more: wq.focus_qa(native, 7, st, check=more.pop('check', lambda: None), sleep=lambda s: None,
                                          steal=more.pop('steal', lambda st, pid: True), **more)
        ae(({'status': 'PASS', 'reason': 'FOCUS_LOSS_SURVIVED', 'cycles': 6, 'took_and_back': _jl('[[true,true,null]]') * 6},
            'FOCUS_NOT_MOVED', ['GAME_HEALTH', 'hung']), (look(), look(steal=lambda st, pid: False)['reason'],
            _pk(look(check=lambda: 'hung'), 'reason failure')))
        native.request.side_effect = [{}, wq.NativeQAError('NATIVE_REPLY_TIMEOUT')]
        _ck(look(), 'status cycle', '["FAIL",2]')
        self.focus = M(return_value={'status': 'FAIL', 'reason': 'FOCUS_LOSS_FREEZES_THE_GAME'})
        _ck(self._visits_run(left_after_menus=551.0)[0], 'status reason', '["UNVERIFIED","FOCUS_LOSS_FREEZES_THE_GAME"]')

    def test_the_plugin_whose_log_ends_with_an_error_froze_the_game(self):
        for mod, dll in _jl('[["ModA","Render.dll"],["ModA","Quiet.dll"],["ModC","Off.dll"]]'):
            put(self.mp(mod) / 'SKSE/Plugins' / dll, b'x')
        put(self.pf('modlist.txt'), '+ModA\n-ModC\n')
        log = lambda name, line: {'name': name + '.log', 'last_line': line}
        bad = log('Render', '[13:20:22.385] [24672] [E] [Host] Present failed')
        ok, off = log('Quiet', '[I] fine, 0 errors'), log('Off', '[error] x')
        ae(('render.dll', 'ModA'), wq.freeze_culprit(self.ctx, {'recent_logs': [bad, ok, off]}))
        for rows in ([ok], [off], [bad, log('Quiet', '[critical] y')], []):
            self.assertIsNone(wq.freeze_culprit(self.ctx, {'recent_logs': rows}), rows)

        def setup(n):
            n.reply_timeouts, n.restore.side_effect = 1, wq.NativeQAError('NATIVE_REPLY_TIMEOUT')
            n.request.side_effect = lambda c, **kw: _err(wq.NativeQAError('NATIVE_REPLY_TIMEOUT')) if kw.get('timeout') == 10.0 else 'req'
        with po(wq, 'stall_evidence', {'recent_logs': [bad]}):
            _ck(self._visual_run(native_setup=setup), 'status probable_mod dlls', '["CRASH","ModA",["render.dll"]]')

    def test_a_start_up_to_the_main_menu_tests_nothing_else(self):
        _ck(self._visual_run(camera_verdict=lambda g, **kw: self.fail('no camera'), ui_hook=lambda kw: self.fail('no menus'),
            probe_kwargs={'menu_only': True}), 'status reason evidence.data_loaded profile_restored', '["UNVERIFIED","MENU_REACHED",true,true]')

    def test_combat_dll_dialog_skips_ui_qa(self):
        import modops_autodebug, modops_combat_qa
        for combat, crashed in (
            (lambda *a, **kw: (setattr(stability.skyrim_dll_dialog, 'return_value', {'hwnd': 7}), kw['health_check'](),
             _jl('{"status":"UNVERIFIED","reason":"GAME_HEALTH","groups":[]}'))[-1], True),
            (lambda *a, **kw: _jl('{"status":"UNVERIFIED","reason":"LIGHT_ATTACK_MISS","groups":[]}'), False)):
            ui, collect = [], M(return_value={'probable_mod': 'Bad Mod'})
            with po(modops_combat_qa, 'run_combat', se=combat), pn(modops_autodebug, 'collect', collect):
                res = self._visual_run(ui_hook=ui.append)
            if crashed:
                _ck(res, 'status reason ui_qa!', '["CRASH","DLL_DIALOG",false]')
                ae(([], ['Bad.dll']), (ui, collect.call_args.kwargs['dialog_dlls']))
            else:
                at(ui and 'ui_qa' in res and 'LIGHT_ATTACK_MISS' in res['reason'] and not collect.called, res.get('reason'))

class StallEvidenceSmoke(WorldQaSmoke):

    def test_chord_interrupted_vs_refused(self):
        for fg, exp_scans, intr, skip_msg, has_err in _jl((
            '[[[4242,4242,999],[[29,false],[29,true]],true,"thread dump hotkey interrupted",true],'
            '[[999],[],false,"thread dump hotkey skipped",false]]'
        )):
            scans, ans, minidump = [], list(fg), M(return_value={'path': 'skyrim.dmp'})
            sender = wq.InputSender(4242, foreground_pid=lambda a=ans: a.pop(0) if len(a) > 1 else a[0],
                send_scan=lambda c, up, s=scans: s.append([c, up]), send_mouse=_no, sleep=_no)
            with pn(wq.time, 'sleep', _no), pn(wq, 'DUMP_WAIT', 0.05), po(stability, '_process_cpu_seconds', 1.0), \
                 po(stability, '_thread_dump_files', set()), pn(stability, '_write_minidump', minidump), po(stability, '_recent_skse_logs', []):
                stall = wq.stall_evidence(self.ctx, stability, 4242, 0, sender=sender)
            ae((exp_scans, [False, intr], has_err, True, 1),
               (scans, _pk(stall, 'thread_dump_sent thread_dump_interrupted'), bool(stall['errors']),
                skip_msg in stall['thread_dump_skipped'], minidump.call_count))

class QaModListSmoke(WorldQaSmoke):

    def test_the_list_is_switched_and_restored_byte_for_byte(self):
        put((path := self.pf('modlist.txt')), (crlf := b'# Mod list\r\n+Alpha\r\n-Beta\r\n+ModOps QA - COC On Load\r\n+Gamma\r\n'))
        with wq.QaModList(path, [wq.COC_MOD], disable=(wq.LEGACY_COC_MOD,)):
            ae(f'# Mod list\r\n+{wq.COC_MOD}\r\n+Alpha\r\n-Beta\r\n-{wq.LEGACY_COC_MOD}\r\n+Gamma\r\n'.encode(), rbytes(path))
        ae(crlf, rbytes(path))

class WorldQaSmokeRun(WorldQaSmoke):

    def test_world_qa_wrapper_reports_retention_and_aborts(self):
        _pf, _cx, events = self.pf, self.ctx, []
        with pn(wq, 'live_world_probe', lambda _c, **_k: events.append('launch') or _jl('{"reason":"WORLD_UNCALIBRATED","status":"UNVERIFIED","evidence":{"x":1}}')), \
             po(modops, 'backup_saves', se=lambda _c: events.append('backup')):
            res = wq.world_qa(_cx, review=False)
        saved = rjson(_pf('modops-world.json'))
        ae((['backup', 'launch'], 'modops_qa_coc: WORLD_UNCALIBRATED', ['WORLD_UNCALIBRATED', {'x': 1}], ['modops-world.json']),
           (events, wq.attempt_chain(res), _pk(saved, 'reason attempts.0.evidence'), [p.name for p in _cx.profile_dir.glob('modops-world*.json')]))
        for reason, status in _jl('[["WORLD_TIMEOUT","UNVERIFIED"],["COC_PLUGIN_NOT_LOADED","UNVERIFIED"],["NOT_FOREGROUND","UNVERIFIED"],["NEW_CRASH_LOG","CRASH"]]'):
            launches = []
            with pn(wq, 'live_world_probe', lambda _c, r=reason, s=status, **_k: launches.append(1) or {'reason': r, 'status': s, 'evidence': {}}), \
                 po(modops, 'backup_saves'):
                out = wq.world_qa(_cx)
            ae(([1], status), (launches, out['status']))
        tail = '; see modops-world.json and modops-worldqa/'
        ae('in-world QA crashed (DLL_DIALOG); error dialog names A.dll, B.dll; probable mod: unknown' + tail,
           wq.crash_message(_jl('{"reason":"DLL_DIALOG","dlls":["A.dll","B.dll"],"crash":null}')))
        for src, suffix in _jl('[["S"," (stack-scan frame)"],["P",""]]'):
            ae('in-world QA crashed (NEW_CRASH_LOG); probable mod: Dynamic String Distributor' + suffix + tail,
               wq.crash_message({'reason': 'NEW_CRASH_LOG', 'crash': {'mapping': {'probable_mod': 'Dynamic String Distributor', 'stack_source': src}}}))
        for n in (names := [f'20261101-00000{i}' for i in range(6)]):
            put(_pf('modops-worldqa') / n / 'arrival.png', b'x')
        md(_pf('modops-worldqa/notes'))
        with po(wq, 'live_world_probe', _jl('{"reason":"WORLD_UNCALIBRATED","status":"UNVERIFIED","evidence":{}}')), po(modops, 'backup_saves'):
            wq.world_qa(_cx)
        ae(sorted(names[-modops.KEEP_BACKUPS:] + ['notes']), sorted(p.name for p in _pf('modops-worldqa').iterdir()))
        for patch_ctx, exc, exp_aborted, exp_extra in (
            ([po(modops, 'backup_saves'), po(wq, 'mo2_running', False), po(wq, 'ensure_qa_mod', se=RuntimeError('probe boom'))],
             RuntimeError, 'RuntimeError: probe boom', ('dir', str(_cx.profile_dir / 'modops-worldqa'))),
            ([po(wq, 'live_world_probe', se=wq.RestoreFailed('locked ini')), po(modops, 'backup_saves')],
             wq.RestoreFailed, 'RestoreFailed: locked ini', ('att', [])),
            ([pn(wq, 'live_world_probe', lambda _c, *, holder, **_k: (holder.__setitem__('res', _jl('{"status":"PASS","reason":"ALIVE","evidence":{}}')),
              _err(wq.RestoreFailed('locked ini')))), po(modops, 'backup_saves')],
             wq.RestoreFailed, None, ('run', ['UNVERIFIED', 'PASS'])),
            ([po(wq, 'live_world_probe', se=AssertionError('no probe')), po(modops, 'backup_saves', se=OSError('disk full'))],
             OSError, 'OSError: disk full', ('att', []))):
            with contextlib.ExitStack() as st_c:
                for p in patch_ctx:
                    st_c.enter_context(p)
                with self.assertRaises(exc):
                    wq.world_qa(_cx, review=False)
            saved = rjson(_pf('modops-world.json'))
            if exp_aborted:
                ae(exp_aborted, saved['aborted'])
            ae(exp_extra[1], str(Path(saved['evidence_dir']).parent) if exp_extra[0] == 'dir'
               else saved['attempts'] if exp_extra[0] == 'att' else _pk(saved, 'status run_status'))

    def test_scale_commands_and_snapshot_sidecar_cleanup(self):
        ini, modlist = self.pf('Skyrim.ini'), self.pf('modlist.txt')
        modops.write_json(self.pf('.modops-minimal-profile.json'), {'schema': 'modops.minimal-profile.v1', 'profile': self.ctx.profile})
        orig, mod_orig, seen = b'[Papyrus]\nbEnableLogging=0\n', b'# h\n+ModA\n', []
        for cmd, dry, restored in _jl('[["tune",true,false],["tune",false,true],["capacity",false,true],["skse-scan",false,true],["loot",false,true]]'):
            put(ini, orig)
            put(modlist, mod_orig)
            wq.ProfileIni(ini, {('Papyrus', 'bEnableLogging'): '1'}).__enter__()
            wq.QaModList(modlist).__enter__()
            args = argparse.Namespace(**{**vars(self.args), 'command': cmd, 'fps': None, 'vrr': None, 'fix': True, 'no_provision': True, 'dry_run': dry})
            seen.clear()
            with pn(stability, {'loot': 'loot_sort'}.get(cmd, cmd.replace('-', '_')),
                    lambda *_a, **_k: seen.append((rbytes(ini), rbytes(modlist))) or {'status': 'PASS'}), pm('builtins.print'):
                modops.run_scale_command(args)
            ae((1, restored, restored), (len(seen), seen[0][0] == orig, seen[0][1] == mod_orig))
            wq.restore_stale_overrides(self.ctx.profile_dir)
        put((s_ini := self.ini / 'Skyrim.ini'), b'[General]\nsLanguage=ENGLISH\n')
        snap = modops.snapshot(self.ctx, include_profile=False)
        put(s_ini, b'[Papyrus]\nbEnableLogging=1\n')
        for sfx in (wq.BACKUP_SUFFIX, wq.ABSENT_SUFFIX, wq.BACKUP_SUFFIX + '.tmp'):
            put(self.ini / f'Skyrim.ini{sfx}', b'[Papyrus]\nbEnableLogging=0\n')
        modops.restore(snap)
        ae((b'[General]\nsLanguage=ENGLISH\n', [], []), (rbytes(s_ini), [p.name for p in self.ini.glob('*.modops-worldqa*')],
            wq.restore_stale_overrides(self.ini)))

_REAL_RUN1_LUMA = _jl((
    '{"arrival":[35.88,41.18,"eJwBIAHf/h/QM1IzfToIJCITggdZFIgLAxHSFWMTiBVEEt8K6gu+DqAjmC9qPEcjVAxaHNUETAZTCvYR8g+HE6cRSQ7kD7MDUiJBGEQ6xBdXPzUkFgWXBKQL1w48DHQMWgvECg8M2ARMDmgHvQw1DwohkhJcBRQEUgbKBdwEIAHOBZECvAj8C7INZwoVCLcFcgnXCU0FCAYIBl8GygchBrcFcgaeCrgDkARyBMkHFBB7ChwGiwP7AwEFkQg6DS8KpQqMCPYFMwT7BGUEOQTJFCoMSAmxB7EHmANMBOgOkw8jDHQQmg5oBVIE6AQ5AaMEyQpHCsoH6Qm4CRUKpQ6sECMToRCtDmgGkQZZBAcDIAdyEewMZwy+DbINVBBCDXoOWxEEEKARlL87TcY="],'
    '"after-walk":[42.19,26.48,"eJwBIAHf/geLB1kICAlgC58O9w42DYANTg82C7IL5Ai3B8QHGwTWBvUJDwwDDBwK/AsDDMUNYQyTCvYLhgs1C8sOgAv9C4wKVA3SDRwLQRHGDKwLjA2GDZMN2AyACUcMhgymC1oMxQzLDhAO0g5oCowNrA0pEkkKNAsPCyIMjAxtDeQOQg4vC58LQQg6C6wMrBHsEFwLcwoCDfEKNAuGCeMM5As7DEII6QqyD2IREQo0DYAT7A9bFDcOsg/xECMNrAz3EsAP/gqfEaAdBxN1FB4UKhpYFeAXcBVdEkMUbw9CFK4TQxbHCkEPoBhkHQEdBx7oGqkfQBUYF0QZ+hi1G+IX2hJ1FjgObhjOGeEXRBw5HEYdJhy2HFIjnyF5Hn4h9iCeIygfcl11UBA="],'
    '"final":[66.5,38.92,"eJwBIAHf/gqlCsoRsxAQEfIVXRWuFscRzBL4EjARoA2ADNgJ3QUgDBATNxAqESoQhxKIFq4VuhfnFFwU4BNvFFYWnBacEz0UKhnnFj4XMhUkFu0bMhPyFq4ahBSCE64YzhIqEh4V+RcyEboZtRNWFZsRsxPNE/8VRBcAFkQU2hMwEwUXiRgMEPgUUBddF5YY+hCHEsASaBbaEboQ/hUFE+AYfRRvGecW+RVEGUUlNRAQHaocvBlRHgEXyBgGFFwQbheoGWQY1BjCHSAsPSE6IJggmChuIfYiNB1AHSYbthWoHhoPgSBTFMch1iTkLAUk/S26J24x5yC3J40lkyFmLP8j5BywH4sYJR5sKMYk9iO+KioodCr+IHIy9DLuKTYykC/UNJYy9E9XXAY="]}'
))

def _real_run1_image(label):
    mean, spread, compressed = _REAL_RUN1_LUMA[label]
    unpacked = zlib.decompress(base64.b64decode(compressed))
    assert len(unpacked) == 288
    return {'mean_luma': mean, 'spread_luma': spread, 'grid_size': [16, 9],
            'grid': [v / 100 for v in struct.unpack('>144H', unpacked)], 'sample_count': 2304}

class WorldCalibrationSmoke(WorldQaSmoke):

    @staticmethod
    def synthetic_image(reverse=False):
        return wq.frame_metrics(64, 36, bytes(v for y in range(36) for x in range(64)
            for s in (20 + (x * 9 + y * 7) % 150,) for v in (230 - s if reverse else s,) * 3))

    def world_fixture(self):
        epoch = 1700000000.0
        arrival, after = self.synthetic_image(), self.synthetic_image(reverse=True)
        final = {**copy.deepcopy(after), 'grid': [round(v + 0.25, 2) for v in after['grid']], 'mean_luma': round(after['mean_luma'] + 0.25, 2)}
        base = _jl((
            '{"crashed":false,"crash":null,"process_alive":true,"walk":{"status":"DONE","refused":false,"actions":32,"seconds":40.0},'
            '"evidence":{"data_loaded":true,"coc_on_load":{"loaded":true,"command_at":1700000017.0},"world_signal":"papyrus_activity",'
            '"papyrus_activity":{"signal":"papyrus_activity","coc_at":1700000017.0,"burst_at":1700000018.0,"burst_lines":80,"followup_at":1700000040.0,"followup_delay":22.0},'
            '"timeline":[{"t":12,"event":"data_loaded"},{"t":42,"event":"world_signal"},{"t":60,"event":"walk_start"},{"t":100,"event":"walk_end"},{"t":140,"event":"idle_end"}],'
            '"foreground":[{"t":11,"skyrim":true}],'
            '"calibration":{"samples":[{"t":102,"cpu_s":150},{"t":120,"cpu_s":165},{"t":140,"cpu_s":195}],'
            '"window":{"source":"IsHungAppWindow","window_found":true,"hung":false}}}}'
        ))
        base['evidence']['launched_at'] = dt.datetime.fromtimestamp(epoch, dt.timezone.utc).isoformat()
        base['screenshots'] = [{'label': l, 'path': f'synthetic-{p}.png', 'size': [64, 36], 'image': img}
                               for l, p, img in (('arrival', 'arrival', arrival), ('after-walk', 'after', after), ('final', 'final', final))]
        return base

    _quiet_smoke_native_state = staticmethod(lambda: {**_jl(
        '{"pid":4321,"schema":"modops.qa-control.v1","command":"state","ok":true,"ready":true,"control_map_present":true,'
        '"movement_controls_enabled":true,"menu_blocked":false,"first_person":false,"third_person":true}'
    ), 'request_id': 'a' * 32})
    _quiet_smoke_coc = staticmethod(lambda at_t: {'at': at_t,
        'line': f'[{dt.datetime.fromtimestamp(at_t):%Y-%m-%d %H:%M:%S}] [info] event=COC_SUBMITTED command[coc riverwood] execute[true]'})

    def _same_second_smoke_world(self, with_followup=True):
        data = self.world_fixture()
        data['startup'], data['evidence']['profile_size'] = {'pid': 4321}, 0
        act = data['evidence']['papyrus_activity']
        act['burst_at'] = act['coc_at']
        if with_followup:
            act.update(followup_source='native_state', native_followup_state=self._quiet_smoke_native_state(),
                native_followup_started_at=act['burst_at'] + 20, native_coc_commands_at_idle=[self._quiet_smoke_coc(act['coc_at'])])
        return data

    def eval_cal(self, mut=None, **kw):
        d = self.world_fixture()
        if mut:
            mut(d)
        return _evc(d, **kw)

    def test_window_hung_and_unattended_idle_recheck(self):
        if os.name == 'nt':
            user32 = M(IsHungAppWindow=M(return_value=True))
            with po(wq, '_skyrim_hwnd', 1234), po(wq.ctypes, 'WinDLL', user32):
                ae(_jl('{"source":"IsHungAppWindow","window_found":true,"hung":true}'), wq.owned_skyrim_window_hung(4321))
            user32.IsHungAppWindow.assert_called_once_with(1234)
            with po(wq, '_skyrim_hwnd', None):
                _ck(wq.owned_skyrim_window_hung(4321), 'hung window_found error', '[null,false,"SKYRIM_HWND_NOT_FOUND"]')

        def simulate(*, last_crash=None, last_pid=None, visual=False):
            clk, counts = [0.0], {'crash': 0, 'pid': 0}
            fake_time = types.SimpleNamespace(monotonic=lambda: (clk.__setitem__(0, clk[0] + 0.1), clk[0])[-1],
                time=lambda: 1762000000 + clk[0], sleep=lambda s: clk.__setitem__(0, clk[0] + s))
            st = M(skyrim_dll_dialog=M(return_value=None), _data_loaded=M(return_value=True),
                _process_cpu_seconds=M(side_effect=[1.0, 2.5]),
                _foreground_skyrim=M(return_value=(False, 'owner retained focus')), MENU_TIMEOUT=3, MENU_SETTLE=1,
                FocusRecovery=M(return_value=M(is_front=M(return_value=False), events=[],
                    wait=M(return_value=_jl('{"back":false,"failure":null,"event":{"action":"refused","reason":"owner_input"}}')))))
            st.skyrim_pids.side_effect = lambda: (counts.__setitem__('pid', counts['pid'] + 1), set() if counts['pid'] in (1, last_pid) else {4321})[-1]
            st.latest_crash.side_effect = lambda *a, **k: (counts.__setitem__('crash', counts['crash'] + 1),
                {'log': 'new-crash.log'} if counts['crash'] == last_crash else None)[-1]
            res = wq._base_result()
            watch = M(done=False, poll=M(return_value=False), evidence=M(return_value={'mock': True}))
            sig = _jl('{"signal":"papyrus_activity","verified":false,"burst_lines":26,"followup_delay":30}')
            with contextlib.ExitStack() as stack:
                for attr, val in (('time', fake_time), ('CHECK_EVERY', 0.1), ('WORLD_TIMEOUT', 4), ('WORLD_SETTLE', 1), ('SAMPLE_EVERY', 9999)):
                    stack.enter_context(pn(wq, attr, val))
                for attr, val in (('SignalWatch', watch), ('InputSender', M()), ('coc_plugin_evidence', {'loaded': True}),
                                  ('coc_command_failure', None), ('coc_log_tail', []), ('papyrus_activity_signal', sig),
                                  ('_foreground_pid', 0), ('calibration_sample', {})):
                    stack.enter_context(po(wq, attr, val))
                stack.enter_context(po(wq.subprocess, 'Popen', M(poll=M(return_value=0))))
                stack.enter_context(po(modops, 'skyrim_running', True))
                wq._run(self.ctx, st, res, walk_seconds=0, idle_seconds=1, screenshots=False, run_dir=self.base, visual_checks=visual)
            return (res, counts)
        normal, counts = simulate()
        full, _ = simulate(visual=True)
        ae(('PASS_UNATTENDED', ['UNVERIFIED', 'FULL_QA_NOT_RUN_FOREGROUND_DENIED', False], True, ['CRASH', 'NEW_CRASH_LOG'], ['CRASH', 'PROCESS_EXIT']),
           (normal['status'], _pk(full, 'status reason verified'), counts['crash'] > 2 and counts['pid'] > 2,
            _pk(simulate(last_crash=counts['crash'])[0], 'status reason'), _pk(simulate(last_pid=counts['pid'])[0], 'status reason')))

    def test_visual_grid_and_luma_gates(self):
        data = self.world_fixture()
        at(wq.grid_luminance_difference(data['screenshots'][0]['image'], data['screenshots'][1]['image']) > wq.WORLD_MIN_GRID_CHANGE)
        res = _evc(data)
        ae(('PASS', 'WORLD_PASS', True, 16, [16, 9], 2304), (res['status'], res['reason'],
            all(r['passed'] for r in res['checks'].values()), len(res['checks']), *_pk(data, 'screenshots.0.image.grid_size screenshots.0.image.sample_count')))
        data['advisor'] = _jl('{"calls":[{"answers":{"screen":{"choice":"black_or_frozen"}},"error":"disagrees"}],"status":"ERROR","recommendation":"BLOCK"}')
        ae(res, _evc(data))
        for row in (r1 := self.world_fixture())['screenshots']:
            row['image'] = _real_run1_image(row['label'])
        before, walk, final = [row['image'] for row in r1['screenshots']]
        self.assertAlmostEqual(-0.20731, wq.grid_shape_correlation(before, walk), delta=0.001)
        self.assertAlmostEqual(0.921438, wq.grid_shape_correlation(walk, final), delta=0.001)
        _ck(_evc(r1), 'status reason', '["PASS","WORLD_PASS"]')
        r1['screenshots'][0]['image'], r1['screenshots'][1]['image'], r1['screenshots'][2]['image'] = walk, final, before
        _ck(_evc(r1), 'checks.walk_grid_changed.passed checks.walk_shape_changed.passed status', '[true,false,"UNVERIFIED"]')
        b0 = (sc := self.world_fixture())['screenshots'][0]['image']
        sc['screenshots'][1]['image'] = {**copy.deepcopy(b0), 'grid': [round(v * 1.15 + 33, 2) for v in b0['grid']],
            'mean_luma': round(b0['mean_luma'] * 1.15 + 33, 2), 'spread_luma': round(b0['spread_luma'] * 1.15, 2)}
        dec = _evc(sc)
        _ck(dec, 'checks.walk_grid_changed.passed checks.walk_shape_changed.passed status', '[true,false,"UNVERIFIED"]')
        at(_at(dec, 'checks.walk_shape_changed.actual.normalized_grid_correlation') > 0.99)
        dim = self.world_fixture()
        for idx in (1, 2):
            f = dim['screenshots'][idx]['image']
            f['grid'], f['mean_luma'], f['spread_luma'] = ([round(v * 0.12 + 0.5 * (idx - 1), 2) for v in f['grid']],
                round(f['mean_luma'] * 0.12 + 0.5 * (idx - 1), 2), round(f['spread_luma'] * 0.12, 2))
        _ck(_evc(dim), 'checks.after_walk_visible.passed checks.final_visible.passed status', '[true,true,"PASS"]')
        dim['screenshots'][2]['image'].update(mean_luma=0.0, spread_luma=0.0)
        af(_at(_evc(dim), 'checks.final_visible.passed'))
        for val in (0, 6, 100):
            r = self.eval_cal(lambda d, v=val: d['screenshots'][0].__setitem__('image', wq.frame_metrics(64, 36, bytes([v, v, v]) * 2304)))
            ae(('UNVERIFIED', False, True), (r['status'], _at(r, 'checks.arrival_visible.passed'), 'ARRIVAL_VISIBLE' in r['reason']))
        for delta in (0.0, 0.5):
            r = self.eval_cal(lambda d, dl=delta: d['screenshots'][1]['image'].__setitem__('grid', [v + dl for v in d['screenshots'][0]['image']['grid']]))
            _ck(r, 'status checks.walk_grid_changed.passed', '["UNVERIFIED",false]')

    def test_idle_foreground_crash_and_coc_provenance_gates(self):
        body = (src := rtxt(Path(wq.__file__)))[src.index('walk = walk_phase(sender, walk_seconds'):src.index('res["walk"] = {k: walk[k]')]
        at(body.index('mark("walk_end")') < body.index('perf_request("perf_sample")') and src.count('mark("walk_end")') == 1
           and '"FULL_QA_ROWS_NOT_RUN"' in src)
        for variant, failed in _jl('[["identical","idle_frame_changed"],["hung","idle_window_responsive"],["missing_hung","idle_window_responsive"]]'):
            d = self.world_fixture()
            if variant == 'identical':
                d['screenshots'][2]['image'] = copy.deepcopy(d['screenshots'][1]['image'])
            elif variant == 'hung':
                d['evidence']['calibration']['window']['hung'] = True
            else:
                del d['evidence']['calibration']['window']
            dec = _evc(d)
            ae(('UNVERIFIED', False, True), (dec['status'], dec['checks'][failed]['passed'], failed.upper() in dec['reason']))
            if variant == 'missing_hung':
                arch = _evc(d, archival_replay=True)
                ae(('PASS', True), (arch['status'], arch['checks'][failed]['actual']['historical_replay_exception']))
        for mut_fn in (
            lambda d: (d['evidence']['timeline'][-1].__setitem__('t', 160),
                       d['evidence']['calibration'].__setitem__('samples', _jl('[{"t":102,"cpu_s":100},{"t":130,"cpu_s":102},{"t":160,"cpu_s":104}]'))),
            lambda d: (d['evidence']['timeline'].insert(-1, {'event': 'idle_start', 't': 150}), d['evidence']['timeline'][-1].__setitem__('t', 210),
                       d['evidence']['calibration'].__setitem__('samples',
                           _jl('[{"t":100,"cpu_s":0},{"t":140,"cpu_s":1000},{"t":150,"cpu_s":1000},{"t":210,"cpu_s":1004}]')))):
            chk = self.eval_cal(mut_fn)['checks']['idle_cpu_advanced']
            _ck(chk, 'passed actual.wall_s actual.cpu_delta_s', '[false,60.0,4.0]')
            if chk['actual']['cpu_per_wall_s'] and abs(chk['actual']['cpu_per_wall_s'] - 0.0667) < 0.01:
                self.assertAlmostEqual(0.0667, chk['actual']['cpu_per_wall_s'], delta=0.0001)
        for vals in _jl('[[100,100,100],[100,105,108]]'):
            r = self.eval_cal(lambda d, vs=vals: ([s.__setitem__('cpu_s', v) for s, v in zip(d['evidence']['calibration']['samples'], vs)],
                d['evidence']['calibration']['samples'][-1].__setitem__('t', 130) if vs[-1] != vs[0] else None))
            _ck(r, 'status checks.idle_cpu_advanced.passed', '["UNVERIFIED",false]')
        r = self.eval_cal(lambda d: d['walk'].__setitem__('refused', True))
        ae(('PASS_UNATTENDED', False, True), (r['status'], _at(r, 'checks.walk_completed.passed'), 'WALK_COMPLETED' in r['reason']))
        _ck(self.eval_cal(lambda d: d['evidence']['foreground'].extend(_jl('[{"t":83,"skyrim":false},{"t":88,"skyrim":true}]'))),
            'status checks.foreground_entire_walk.passed checks.foreground_entire_walk.actual.lost_t', '["PASS_UNATTENDED",false,[83.0]]')
        fg_pair = lambda d: d['evidence']['foreground'].extend(_jl('[{"t":83,"skyrim":false},{"t":86,"skyrim":true}]'))
        _ck(self.eval_cal(lambda d: (fg_pair(d), d['walk'].__setitem__('interruptions',
            [_jl('{"lost_t":82.6,"back_t":85.9,"action":"natural","walk_action":"forward","thief_pid":555}')]))),
            'status checks.foreground_entire_walk.passed', '["PASS",true]')
        for pauses in (_jl('[{"lost_t":60.0,"back_t":62.0}]'), [{'lost_t': 82.0, 'back_t': 82.0 + wq.WALK_FOREGROUND_RETURN_S + 5}],
                       _jl('[{"lost_t":82.6,"back_t":85.9}]') * (wq.WALK_MAX_INTERRUPTIONS + 1),
                       _jl('[{"lost_t":"x","back_t":85.9},{"lost_t":82.6,"back_t":85.9}]')):
            r = self.eval_cal(lambda d, p=pauses: (fg_pair(d), d['walk'].__setitem__('interruptions', p)))
            at(not _at(r, 'checks.foreground_entire_walk.passed') and r['status'] != 'PASS')
        af(_at(self.eval_cal(lambda d: (d['evidence']['foreground'].append({'t': 83, 'skyrim': False}),
            d['walk'].__setitem__('interruptions', _jl('[{"lost_t":82.6,"back_t":85.9}]')))), 'checks.foreground_entire_walk.passed'))
        for mut, check in ((lambda x: x.__setitem__('crash', {'log': 'new-crash.log'}), 'no_new_crash_or_dialog'),
                           (lambda x: x.__setitem__('dialog', {'text': 'missing DLL'}), 'no_new_crash_or_dialog'),
                           (lambda x: x.__setitem__('screenshots', []), 'arrival_visible'),
                           (lambda x: x.__setitem__('process_alive', False), 'process_alive_at_idle_end')):
            r = self.eval_cal(mut)
            ae(('UNVERIFIED', False), (r['status'], r['checks'][check]['passed']))
        d = self.world_fixture()
        epoch = dt.datetime.fromisoformat(d['evidence']['launched_at']).timestamp()
        d['evidence']['coc_on_load']['command_at'] = epoch + 5
        d['evidence']['papyrus_activity'].update(coc_at=epoch + 5, burst_at=epoch + 6, followup_at=epoch + 38)
        _ck(_evc(d), 'status checks.coc_after_data_loaded.passed', '["UNVERIFIED",false]')
        put((log := self.ctx.ini / 'SKSE' / wq.COC_LOG),
            f'[{dt.datetime.fromtimestamp(epoch - 110):%Y-%m-%d %H:%M:%S}.0] [tid=99] event=COC_SUBMITTED command[coc riverwood] execute[true]\n')
        put(log.with_name('skse64.log'), f'[{dt.datetime.fromtimestamp(epoch + 17):%Y-%m-%d %H:%M:%S}.0] event=COC_SUBMITTED command[coc riverwood]\n')
        ae(epoch - 110, (cmd_t := wq.coc_command_time(self.ctx, epoch)))
        d['evidence']['coc_on_load']['command_at'] = cmd_t
        d['evidence']['papyrus_activity'].update(coc_at=cmd_t, burst_at=cmd_t + 1, followup_at=cmd_t + 30)
        _ck(_evc(d), 'status checks.coc_current_launch.passed', '["UNVERIFIED",false]')

    def test_papyrus_smoke_and_same_second_calibration(self):
        _cx = self.ctx
        _ck(self.eval_cal(lambda d: d['evidence'].__setitem__('papyrus_activity', {})),
            'status checks.papyrus_burst_followup.passed', '["UNVERIFIED",false]')
        pap = _cx.ini / 'Logs/Script/Papyrus.0.log'
        since = time.time() - 5
        put(pap, f'[{dt.datetime.fromtimestamp(since - 30):%m/%d/%Y - %I:%M:%S%p}] main menu script initialized\n')
        at(wq.papyrus_activity_signal(_cx, since, coc_at=since + 1) is None)
        since = float(int(time.time()) - 100)
        cmd_at, burst_at = since + 17, since + 21
        put(pap, f'[{dt.datetime.fromtimestamp(burst_at):%m/%d/%Y - %I:%M:%S%p}] a script initialized\n' * 25)
        at(wq.papyrus_activity_signal(_cx, since, coc_at=cmd_at) is None)
        reply, command, read, guard = self._quiet_smoke_native_state(), self._quiet_smoke_coc(cmd_at), M(), M()
        read.return_value = reply
        with po(wq, 'coc_command_rows', [command]), po(wq, 'require_desktop_lease', None):
            with po(wq.time, 'time', burst_at + 19.9):
                at(wq._smoke_papyrus_followup(_cx, since, read, guard, 4321) is None)
            read.assert_not_called()
            with po(wq.time, 'time', se=[burst_at + 20, burst_at + 20.5]):
                proof = wq._smoke_papyrus_followup(_cx, since, read, guard, 4321)
        read.assert_called_once_with()
        _ck(proof, 'followup_source followup_at burst_lines native_followup_state', ['native_state', burst_at + 20.5, 25, reply])
        refused_read = M()
        with po(wq, 'coc_command_rows', [command]), po(wq, 'require_desktop_lease', se=wq.DesktopLeaseError('lost lease')), \
             po(wq.time, 'time', burst_at + 20), self.assertRaisesRegex(wq.DesktopLeaseError, 'lost lease'):
            wq._smoke_papyrus_followup(_cx, since, refused_read, guard, 4321)
        refused_read.assert_not_called()
        with po(wq, 'coc_command_rows', [command, command]):
            at(wq._smoke_papyrus_followup(_cx, since, M(side_effect=AssertionError('dup')), M(), 4321) is None)
        for field, val in (*_jl((
            '[[null,null],["pid",4322],["menu_blocked",true],["request_id","unbound"],["movement_controls_enabled",false],'
            '["native_followup_started_at",1700000037],["native_coc_commands_at_idle",[]],["native_event","COC_SUBMITTED_FAILED"],'
            '["native_log_timestamp",1700000016],["profile_size",1000],["profile_size",null],["profile_size",false]]'
        )), ('native_recorded_timestamp', 10 ** 400)):
            with self.subTest(field=field):
                data = self.world_fixture()
                data['startup'], data['evidence']['profile_size'] = {'pid': 4321}, 0
                act, rep = data['evidence']['papyrus_activity'], self._quiet_smoke_native_state()
                cmd = self._quiet_smoke_coc(act['coc_at'])
                act.update(followup_source='native_state', native_followup_state=rep,
                           native_followup_started_at=act['burst_at'] + 20, native_coc_commands_at_idle=[cmd])
                if field == 'native_event':
                    cmd['line'] = cmd['line'].replace('COC_SUBMITTED', val)
                elif field == 'native_log_timestamp':
                    cmd['line'] = self._quiet_smoke_coc(val)['line']
                elif field == 'native_recorded_timestamp':
                    cmd['at'] = val
                elif field == 'profile_size':
                    data['evidence'][field] = val
                elif field in ('native_followup_started_at', 'native_coc_commands_at_idle'):
                    act[field] = val
                elif field is not None:
                    rep[field] = val
                _ck(_evc(data), 'checks.papyrus_burst_followup.passed status',
                    [field is None, 'PASS' if field is None else 'UNVERIFIED'])
        ae(('PASS', False), (_evc(self._same_second_smoke_world())['status'],
            _at(_evc(self._same_second_smoke_world(with_followup=False)), 'checks.papyrus_burst_followup.passed')))
        for mut in (lambda x: x['evidence']['papyrus_activity']['native_followup_state'].__setitem__('pid', 4322),
                    lambda x: x['evidence'].__setitem__('profile_size', 1000),
                    lambda x: x['evidence']['papyrus_activity'].__setitem__('burst_at', x['evidence']['papyrus_activity']['burst_at'] - 1)):
            mut((d_bad := self._same_second_smoke_world()))
            af(_at(_evc(d_bad), 'checks.papyrus_burst_followup.passed'))
        for source in (None, 'papyrus'):
            data = self.world_fixture()
            data['startup'], data['evidence']['profile_size'] = {'pid': 4321}, 1000
            act = data['evidence']['papyrus_activity']
            act.update(native_followup_state=self._quiet_smoke_native_state(), native_followup_started_at=act['burst_at'] + 20,
                       native_coc_commands_at_idle=[])
            if source is not None:
                act['followup_source'] = source
            _ck(_evc(data), 'status checks.papyrus_burst_followup.passed', '["UNVERIFIED",false]')
        data = self.world_fixture()
        data['startup'] = {'pid': 4321}
        act, rep = data['evidence']['papyrus_activity'], self._quiet_smoke_native_state()
        act['burst_at'] = act['coc_at']
        for chg in _jl('[null,{"pid":4322},{"ready":false},{"menu_blocked":true},{"movement_controls_enabled":false},{"third_person":1}]'):
            act['native_state'] = None if chg is None else rep | chg
            _ck(_evc(data), 'status checks.papyrus_burst_followup.passed', '["UNVERIFIED",false]')
        act['native_state'] = rep
        _ck(_evc(data), 'status checks.papyrus_burst_followup.passed', '["PASS",true]')

class FocusRecoverySmoke(TC):
    _GAME = _jl('{"hwnd":100,"pid":4242,"exe":"skyrimse.exe","class":"Skyrim"}')
    _TERM = _jl('{"hwnd":200,"pid":555,"exe":"windowsterminal.exe","class":"terminal"}')

    def fixture(self):
        state = _jl('{"front":{"hwnd":200,"pid":555,"exe":"windowsterminal.exe","class":"CASCADIA_HOSTING_WINDOW_CLASS"},"last":100,"uptime":10000,"alive":true,"attempts":0}')
        clock = types.SimpleNamespace(t=0.0, callback=None)
        clock.monotonic = lambda: clock.t
        clock.sleep = lambda s: (setattr(clock, 't', clock.t + s), clock.callback(clock.t) if clock.callback else None)

        def activate(pid):
            ae(4242, pid)
            state['attempts'] += 1
            state['front'] = dict(self._GAME)
            return (True, None)
        return (stability.FocusRecovery(4242, main_hwnd=lambda _p: 100, foreground=lambda: dict(state['front']),
            last_input=lambda: state['last'], tick_ms=lambda: state['uptime'], activate=activate,
            alive=lambda _p: state['alive'], clock=clock.monotonic, sleep=clock.sleep), state, clock)

    def test_verify_recovery_refusals_and_limits(self):
        rec, state, clock = self.fixture()
        clock.callback = lambda t: state.update(front=dict(self._GAME)) if t >= 0.5 else None
        _ck(rec.wait(limit_s=3, phase='walk'), 'back event.action event.thief_exe', '[true,"natural","windowsterminal.exe"]')
        ae(0, state['attempts'])
        rec, state, clock = self.fixture()
        out = rec.wait(limit_s=3)
        _ck(out, 'back event.action event.thief_pid event.owner_input event.activation_input', '[true,"recaptured",555,false,"none"]')
        ae((1, True), (state['attempts'], clock.t >= 1))
        clock.t += 0.3
        state['front'] = dict(self._TERM)
        sec = rec.wait(limit_s=1)
        ae((False, True, 'rapid_reloss', 1), (sec['back'], rec.disabled, sec['event']['reason'], state['attempts']))
        rec, state, clock = self.fixture()
        clock.callback = lambda t: state.update(last=110) if t >= 0.5 else None
        _ck(rec.wait(limit_s=2), 'event.action event.reason', '["refused","owner_input"]')
        ae(0, state['attempts'])
        rec, state, _ = self.fixture()
        ae(('owner_input', 0), (rec.wait(limit_s=1.5, owner_input_at_loss=True)['event']['reason'], state['attempts']))
        for exe, cls in _jl((
            '[["consent.exe","#32770"],["explorer.exe","CabinetWClass"],["credentialuibroker.exe","CredentialUI"],'
            '["applicationframehost.exe","ApplicationFrameWindow"],[null,"some_class"],["windowsterminal.exe",null]]'
        )):
            rec, state, _ = self.fixture()
            state['front'].update(exe=exe, **{'class': cls})
            ae(('refused', 0), (rec.wait(limit_s=2)['event']['action'], state['attempts']))
        rec, state, _ = self.fixture()
        state['front'] = _jl('{"hwnd":200,"pid":4242,"exe":"skyrimse.exe","class":"#32770"}')
        ae(('unsafe_foreground', 0), (rec.wait(limit_s=2)['event']['reason'], state['attempts']))
        for t, ok in _jl('[["通知中心",false],["新通知",true],["New notification",true]]'):
            rec, st, _ = self.fixture()
            st['front'].update(exe='shellexperiencehost.exe', title=t, **{'class': 'Windows.UI.Core.CoreWindow'})
            ae(ok, rec.wait(limit_s=3)['back'])
        rec, state, clock = self.fixture()
        for _ in range(3):
            base = clock.t
            clock.callback = lambda t, b=base: state.update(front=dict(self._GAME)) if t >= b + 0.5 else None
            at(rec.wait(limit_s=1)['back'])
            state['front'] = dict(self._TERM)
            clock.t += 3
        clock.callback = None
        ae(('verify_incident_limit', 0), (rec.wait(limit_s=2)['event']['reason'], state['attempts']))
        for alt in (False, True):
            rec, state, _ = self.fixture()
            rec._activate = lambda _p, u=alt, st=state: (st.__setitem__('attempts', st['attempts'] + 1),
                (st.__setitem__('last', 105), (False, 'WINDOWS_REFUSED', 'alt_tap'))[-1] if u else (False, 'WINDOWS_REFUSED'))[-1]
            out = rec.wait(limit_s=3)
            _ck(out, 'back event.reason event.owner_input', '[false,"WINDOWS_REFUSED",false]')
            ae(1, state['attempts'])
            if alt:
                ae('alt_tap', out['event']['activation_input'])
        for sit in 'owner credential appframe dialog unknown disabled rapid limit'.split():
            rec, state, _ = self.fixture()
            if sit in ('credential', 'appframe', 'unknown'):
                state['front']['exe'] = _jl('{"credential":"credentialuibroker.exe","appframe":"applicationframehost.exe","unknown":null}')[sit]
            elif sit == 'dialog':
                state['front'].update(pid=4242, **{'class': '#32770'})
            elif sit == 'disabled':
                rec.disabled = True
            elif sit == 'rapid':
                rec._recovered_at = 0.0
            elif sit == 'limit':
                rec.events = [{}, {}, {}]
            rec._activate = M(side_effect=AssertionError('activator must never run'))
            _ck(rec.wait(limit_s=1.5, owner_input_at_loss=sit == 'owner'), 'back event.activation_input', '[false,"none"]')
        rec, state, clock = self.fixture()
        clock.callback = lambda t: state.update(alive=False) if t >= 0.5 else None
        ae(('PROCESS_EXIT', 0), (rec.wait(limit_s=5)['failure'], state['attempts']))

    def test_low_level_activation_and_hwnd_guard(self):
        def simulate(*, direct=False, retry=False, interference=None, authorized=True):
            st, user32, trace = _jl('{"hwnd":200,"tick":100,"calls":0}'), M(), {}

            def set_front(hwnd):
                ae(100, hwnd)
                st['calls'] += 1
                if direct or (retry and st['calls'] == 2):
                    st['hwnd'] = hwnd
                if interference == 'foreign_window':
                    st['hwnd'] = 300
                elif interference == 'physical_input':
                    st['tick'] = 101
            user32.SetForegroundWindow.side_effect = set_front
            user32.keybd_event.side_effect = lambda vk, sc, fl, ex: (ae(18, vk), st.update(tick=105))
            with po(stability, '_skyrim_hwnd', 100), po(stability, '_window_pid', se=lambda h: 4242 if h == 100 else 555), \
                 po(stability, '_foreground_hwnd', se=lambda: st['hwnd']), po(stability, '_last_input_tick', se=lambda: st['tick']):
                return (stability._foreground_skyrim(4242, trace=trace, user32=user32, allow_alt=authorized), trace, st, user32)
        for kw, exp in _jl((
            '[[{"direct":true},[[true,null],"none",1,0]],[{"authorized":false},[false,"none",1,0]],'
            '[{"retry":true},[[true,null],"alt_tap",2,[0,2]]],[{},[false,"alt_tap",2,2]],'
            '[{"interference":"foreign_window"},[false,"none",1,0]],[{"interference":"physical_input"},[false,"none",1,0]]]'
        )):
            out, tr, st, u32 = simulate(**kw)
            ae(exp, [list(out) if kw.get('direct') or kw.get('retry') else out[0], tr['activation_input'], st['calls'],
                     [a.args[2] for a in u32.keybd_event.call_args_list] if kw.get('retry') else u32.keybd_event.call_count])
        rec, state, clock = self.fixture()
        state['front'] = dict(self._GAME)
        for idx in range(65):
            clock.t = float(idx)
            at(rec.wait(limit_s=0)['back'])
        ae((50, 15, 64), (len(rec.events), rec.events[0]['lost_t'], rec.events[-1]['lost_t']))
        for fg_pid, hwnd in _jl('[[4242,200],[9999,100]]'):
            ev = []
            s = wq.InputSender(4242, foreground_pid=lambda p=fg_pid: p, foreground_hwnd=lambda h=hwnd: h, main_hwnd=lambda _p: 100,
                last_input=lambda: 101, send_scan=lambda c, up, e=ev: e.append(('key', c, up)),
                send_mouse=lambda dx, dy, e=ev: e.append(('mouse', dx, dy)), sleep=_no)
            for fn in (lambda: s.key('W'), lambda: s.mouse(10, 0)):
                with self.assertRaises(wq.ForegroundLost):
                    fn()
            ae([], ev)
        ev, hstate = [], {'hwnd': 100}
        s = wq.InputSender(4242, foreground_pid=lambda: 4242, foreground_hwnd=lambda: hstate['hwnd'], main_hwnd=lambda _p: 100,
            last_input=lambda: 101, send_scan=lambda c, up: ev.append((c, up)), send_mouse=_no, sleep=lambda _: hstate.update(hwnd=200))
        with self.assertRaises(wq.ForegroundLost):
            s.key('W', hold_ms=300)
        ae([(17, False), (17, True)], ev)

class PerProcessDpiAndForegroundOwnerTests(WorldQaSmoke):

    def test_dpi_env_and_foreground_owner_recording(self):
        _cx = self.ctx
        import modops_shared
        for env, exp in _jl('[[{},["HighDpiAware",false]],[{"__COMPAT_LAYER":"RunAsInvoker HIGHDPIAWARE"},["RunAsInvoker HIGHDPIAWARE",false]]]'):
            with mock.patch.dict(os.environ, env, clear=True):
                ae(exp, [modops_shared.game_launch_env()['__COMPAT_LAYER'], '__COMPAT_LAYER' in os.environ if not env else False])
        ae({'__COMPAT_LAYER': 'Win8RTM HighDpiAware', 'KEEP': '1'}, modops_shared.game_launch_env({'__COMPAT_LAYER': 'Win8RTM', 'KEEP': '1'}))
        _cx._go_launch_budget = M(launch_attempts=0, game_pids=set())
        with mock.patch.dict(os.environ, {}, clear=True):
            st = M(skyrim_pids=M(return_value=set()), latest_crash=M(return_value=None),
                stop_owned_skyrim=M(return_value=[]))
            mo2, clock = M(poll=M(return_value=0)), [0.0]
            with po(modops, 'skyrim_running', False), po(wq.subprocess, 'Popen', mo2) as popen_wq, \
                 po(wq.time, 'monotonic', se=lambda: (clock.__setitem__(0, clock[0] + 100.0), clock[0])[-1]), po(wq.time, 'sleep', None):
                wq._run(_cx, st, wq._base_result(), walk_seconds=0, idle_seconds=0, screenshots=False, run_dir=self.base)
            ae('HighDpiAware', popen_wq.call_args.kwargs['env']['__COMPAT_LAYER'])
            pids, t = iter((set(), {99}, {99}, set())), [0.0]
            with contextlib.ExitStack() as stack:
                for tgt, attr, val in ((modops, 'skyrim_running', False), (wq, 'prepare_plain_launch_qa', {}),
                                       (stability, 'skyrim_dll_dialog', None), (modops.time, 'sleep', None)):
                    stack.enter_context(po(tgt, attr, val))
                for tgt, attr in ((modops, 'game_save_backup'), (modops, 'game_launch_claim'), (modops, 'game_pid_observed'),
                                  (wq, 'restore_stale_overrides'), (stability, 'stop_owned_skyrim')):
                    stack.enter_context(po(tgt, attr))
                stack.enter_context(po(stability, 'skyrim_pids', se=lambda: next(pids, set())))
                popen_launch = stack.enter_context(po(modops.subprocess, 'Popen', mo2))
                stack.enter_context(po(modops.time, 'monotonic', se=lambda: (t.__setitem__(0, t[0] + 31.0), t[0])[-1]))
                at(modops.launch(_cx, keep_open=False))
            ae('HighDpiAware', popen_launch.call_args.kwargs['env']['__COMPAT_LAYER'])
        ain('title', stability._foreground_window_info() if os.name == 'nt' else {'title': None})
        state = _jl('{"front":true,"launched":false,"sleeps":0}')
        owner = _jl('{"hwnd":777,"pid":8888,"exe":"powershell.exe","class":"ConsoleWindowClass","title":"Windows PowerShell"}')
        st = M(skyrim_dll_dialog=M(return_value=None), latest_crash=M(return_value=None),
            _process_cpu_seconds=M(return_value=5.0), MENU_TIMEOUT=5, MENU_SETTLE=0)
        st.skyrim_pids.side_effect, st._data_loaded.side_effect, st._foreground_window_info.return_value = (
            lambda: {4242} if state['launched'] else set(), [False, True], owner)
        st.FocusRecovery.return_value = M(events=[], is_front=M(return_value=False),
            wait=M(return_value=_jl('{"back":false,"failure":null,"event":{}}')))
        res, clk = wq._base_result(), [1000.0]
        with contextlib.ExitStack() as stack:
            for attr in ('game_launch_claim', 'game_pid_observed'):
                stack.enter_context(po(modops, attr))
            for tgt, attr, val in (
                (modops, 'skyrim_running', lambda: state['launched']),
                (wq.subprocess, 'Popen', lambda *_a, **_k: state.update(launched=True) or M(poll=M(return_value=0))),
                (wq, '_foreground_pid', lambda: 4242 if state['front'] else 8888),
                (wq, '_foreground_hwnd', lambda: 100 if state['front'] else 777),
                (wq.time, 'monotonic', lambda: clk[0]),
                (wq.time, 'sleep', lambda _s: (clk.__setitem__(0, clk[0] + max(float(_s or 0), 0.005)),
                 state.__setitem__('sleeps', state['sleeps'] + 1), state.__setitem__('front', False) if state['sleeps'] >= 2 else None))):
                stack.enter_context(po(tgt, attr, se=val))
            stack.enter_context(pm('modops_ime.GameImeGuard', M(last={'status': 'IME_CLOSED'},
                ensure=M(return_value={'status': 'IME_CLOSED'}))))
            for attr, val in (('SignalWatch', M(poll=M(return_value=False),
                              evidence=M(return_value=_jl('{"done":false,"events":[]}')))), ('InputSender', M()),
                              ('_skyrim_hwnd', 100), ('coc_plugin_evidence', {'loaded': True}), ('coc_command_failure', None),
                              ('_papyrus_marker', None), ('_coc_log_lines', []), ('papyrus_activity_signal', None)):
                stack.enter_context(po(wq, attr, val))
            stack.enter_context(pn(wq, 'WORLD_TIMEOUT', 0.01))
            wq._run(_cx, st, res, walk_seconds=0, idle_seconds=0, screenshots=False, run_dir=self.base)
        ae(([True, False], owner), ([r['skyrim'] for r in res['evidence']['foreground']], _at(res, 'evidence.foreground.1.owner')))

class LaneT2LiveQaContractsSmoke(TC):

    def test_vision_budget_downscaling_perf_order_and_killmove(self):
        import inspect, modops_combat_qa as cqa, modops_models as models, modops_uiqa as uiqa, modops_vision as vision
        ae(_jl('[[35.0,50.0,3.0,10.0],[4,8.0,45,35.0,12.0,2.0,9.0,1280,2500000,0.8,4.0]]'),
           [[vision.MODEL_TIMEOUT, vision.VERDICT_BUDGET, vision.MIN_ATTEMPT_S, vision.LATER_RESERVE_S],
            [wq.WORLD_SETTLE, wq.SAVE_CHECK_POST_SECONDS, cqa.PERF_SECONDS_TARGET, cqa.PERF_MIN_SECONDS, cqa.PERF_VISTA_SECONDS,
             cqa.PERF_VISTA_SETTLE_S, cqa.PERF_VISTA_MIN_SECONDS, wq.VISION_MAX_W, wq.VISION_MAX_B, uiqa.MCM_PAGE_FIRST_SETTLE_S, uiqa.HUD_QUIET_MAX_S]])
        at(min(vision.MODEL_TIMEOUT, vision.VERDICT_BUDGET - vision.LATER_RESERVE_S) >= 35.0)
        vision.reset_tripped_backends()
        self.addCleanup(vision.reset_tripped_backends)
        status_by_name = {'agy': _jl('{"name":"agy","status":"AVAILABLE","models":[]}')}
        with po(models, '_pick_agy_model', 'gemini-4-hydrogen-medium'):
            at(vision._later_runnable(['agy'], status_by_name))
            with vision._TRIPPED_LOCK:
                vision._TRIPPED_BACKENDS['agy:gemini-4-hydrogen-medium'] = 'QUOTA_EXHAUSTED'
            af(vision._later_runnable(['agy'], status_by_name))
        noisy = os.urandom(960 * 540 * 3)
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'noisy.png'
            with pn(wq.os, 'name', 'nt'), po(wq, '_thread_dpi_aware'), po(wq, '_skyrim_hwnd', 1), po(wq, '_print_window', (960, 540, noisy)):
                capped = wq.capture_window(4242, p, max_width=960, max_bytes=450000)
            at('path' in capped and capped['size'][0] < 960 and p.stat().st_size <= 450000, capped)
        run_src, vista_src = inspect.getsource(wq._run), inspect.getsource(wq.run_vista_perf)
        at(vista_src.index('"vista_lock"') < vista_src.index('"perf_start"') < vista_src.index('"perf_stop"') < vista_src.index('"vista_release"'))
        perf_stop_idx = run_src.rindex('perf_request("perf_stop")')
        at(perf_stop_idx < run_src.index('run_vista_perf(', perf_stop_idx) < run_src.index('vision_jobs["submit"]()', perf_stop_idx))
        from test_t8a_combat_qa import Clock, World
        clock, caps, sleeps = Clock(), [], []
        orig_req = (world := World(clock)).request

        def km_req(cmd, **kw):
            out = orig_req(cmd, **kw)
            if 'combat_hp1' in world.calls and world.s.get('dummy_dead'):
                seen = sum(1 for c in world.calls[world.calls.index('combat_hp1'):] if c == 'state')
                out.update(player_in_killmove=seen == 1, killmove_events=1, killmove_age_ms=150 if seen == 1 else 700)
            return out
        world.request = km_req
        run_c = lambda w, cap, slp, clk: cqa.run_combat(w, w, capture=cap, health_check=_no, window_state=lambda: {'hung': False},
            sleep=slp, clock=clk.monotonic)
        res = run_c(world, lambda lbl: (caps.append(lbl), {'path': lbl + '.png'})[-1],
            lambda dt_s: (sleeps.append(round(float(dt_s), 3)), clock.sleep(dt_s))[-1], clock)
        ae('PASS', res['status'], res)
        at('combat-killmove' in caps and 0.3 in sleeps
           and world.calls.index('combat_killmove_prep') < world.calls.index('combat_hp1') < world.calls.index('combat_killmove_restore'))
        world2 = World((clock2 := Clock()))
        orig_req2 = world2.request
        world2.request = lambda cmd, **kw: _err(RuntimeError('hp1_boom')) if cmd == 'combat_hp1' else orig_req2(cmd, **kw)
        res2 = run_c(world2, lambda lbl: {'path': lbl + '.png'}, clock2.sleep, clock2)
        at('RuntimeError:hp1_boom' == next(g['reason'] for g in res2['groups'] if g['name'] == 'kill')
           and {'combat_killmove_prep', 'combat_killmove_restore'} <= set(world2.calls))

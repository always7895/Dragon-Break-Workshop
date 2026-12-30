import contextlib, functools, io, json, os, struct, sys, tempfile, time, unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import mock
from fixture import FakeMO2, ROOT, modops, pm, po, put, rbytes, rjson, wjson, md, ae, ain, at, af
import modops_audit, modops_hardware as hw, modops_loggates as lg, modops_sources as src, modops_stability as st, modops_translate as tr
_jl = json.loads
TC = unittest.TestCase
BAL = '381b4222-f694-41f0-9685-ff5bb260df2e'
GPU_KEY = hw.OS_REGISTRY['hags'][1]
MPO_KEY = hw.OS_REGISTRY['mpo'][1]

def _g(d, ks):
    return [functools.reduce(lambda o, k: o[int(k) if k.isdigit() else k], p.split('.'), d) for p in ks.split()]

def wave_blob(rate):
    return b'A\x00\x00\x00\x01\x00\x00\x00' + struct.pack('<HHIIHH', 65534, 2, rate, rate * 4, 4, 16)

class FakeOS:

    def __init__(self, admin=True):
        self.admin = admin
        self.la = 2
        self.d83 = 0
        self.active = BAL
        self.schemes = {BAL, hw.HIGH_PLAN}
        self.calls = []
        dev = f'{hw.MMDEV}\\{{dev1}}'
        self.reg = {
            ('HKLM', GPU_KEY, 'HwSchMode'): 2, ('HKCU', hw.OS_REGISTRY['game_mode'][1], 'AutoGameModeEnabled'): 0,
            ('HKCU', hw.OS_REGISTRY['game_dvr'][1], 'AppCaptureEnabled'): 1, ('HKLM', dev, 'DeviceState'): 1,
            ('HKLM', dev + '\\Properties', hw.PKEY_FORMAT): wave_blob(96000), ('HKLM', dev + '\\Properties', hw.PKEY_NAME): 'Speakers',
        }

    def state(self):
        return (self.la, self.d83, self.active, sorted(self.schemes), dict(self.reg))

    def run(self, cmd):
        self.calls.append(list(cmd))
        out = ''
        rc = 0
        c0, c1 = cmd[0], cmd[1] if len(cmd) > 1 else ''
        if c0 == 'fsutil':
            if (cmd[2] == 'set' or c1 == '8dot3name') and not self.admin:
                return NS(returncode=1, stdout=b'', stderr=b'Error 5: Access is denied.')
            if cmd[2] == 'set':
                setattr(self, 'la' if c1 == 'behavior' else 'd83', int(cmd[4]))
            else:
                out = (f'DisableLastAccess = {self.la}  (System Managed, Last Access Time Updates ENABLED)' if c1 == 'behavior'
                       else f'The volume state is: {self.d83} (8dot3 name creation is enabled).\nThe registry state is: 2 (Per volume setting - the default).')
        elif c1 == '/getactivescheme':
            out = f'Power Scheme GUID: {self.active}  (Balanced)'
        elif c1 == '/list':
            out = '\n'.join(f'Power Scheme GUID: {g}' for g in sorted(self.schemes))
        elif c1 == '/duplicatescheme':
            self.schemes.add(cmd[3])
        elif c1 == '/setactive':
            rc = int(cmd[2] not in self.schemes)
            if not rc:
                self.active = cmd[2]
        elif c1 == '/delete':
            self.schemes.discard(cmd[2])
        elif c0 == 'nvidia-smi':
            out = 'NVIDIA GeForce RTX 5090, 621.14, P8, 600.00, 32607, 2005\n'
        return NS(returncode=rc, stdout=out.encode(), stderr=b'')

    def read(self, hive, key, name):
        return (['{dev1}'] if key == hw.MMDEV else None) if name is None else self.reg.get((hive, key, name))

    def write(self, hive, key, name, value):
        if hive == 'HKLM' and not self.admin:
            raise PermissionError(5, 'Access is denied')
        if value is None:
            self.reg.pop((hive, key, name), None)
        else:
            self.reg[hive, key, name] = value

class OsOptimizer(TC):

    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        cache = self.tmp / 'DXCache'
        put(cache / 'a.bin', b'x' * 1234)
        self.cache = [cache]
        self.ctx = NS(mo2=Path('X:/Games/MO2'), profile_dir=self.tmp)

    def kw(self, fake):
        return {'runner': fake.run, 'reg_reader': fake.read, 'cache_dirs': self.cache}

    def audit(self, fake, **kw):
        return hw.audit_os_optimization(self.ctx, **{**self.kw(fake), **kw})

    def apply(self, fake, **kw):
        return hw.apply_os_optimization(self.ctx, **{**self.kw(fake), 'reg_writer': fake.write, **kw})

    def restore(self, fake, path):
        return hw.restore_os_optimization(path, runner=fake.run, reg_writer=fake.write)

    def test_audit_is_read_only_and_flags_each_setting(self):
        before = (fake := FakeOS()).state()
        c = self.audit(fake)['checks']
        at(before == fake.state() and not [cmd for cmd in fake.calls if 'set' in cmd or '/setactive' in cmd or '/duplicatescheme' in cmd])
        exp = _jl((
            '{"ntfs_last_access":"CHANGE","ntfs_8dot3":"CHANGE","power_plan":"CHANGE","hags":"OPTIMAL",'
            '"game_mode":"CHANGE","game_dvr":"CHANGE","mpo":"ADVISORY","nvidia":"ADVISORY","audio":"CHANGE"}'
        ))
        fake.active = hw.HIGH_PLAN
        ae((exp, _jl('["X:","P8",1234,96000]'), ['OPTIMAL', True]),
           ({n: c[n]['status'] for n in exp}, _g(c, 'ntfs_8dot3.drive nvidia.pstate nvidia.shader_cache_bytes audio.devices.0.sample_rate_hz'),
            _g(self.audit(fake)['checks']['power_plan'], 'status ultimate_upgrade_available')))

    def test_dry_run_plans_without_touching_the_os(self):
        before = (fake := FakeOS()).state()
        ae((before, _jl('["ntfs_last_access","ntfs_8dot3","power_plan","game_mode","game_dvr"]'), []),
           (fake.state(), [s['name'] for s in self.apply(fake, dry_run=True)['steps']], list(self.tmp.glob('os-optimize-backup-*.json'))))

    def test_apply_snapshots_first_is_idempotent_and_restores_exactly(self):
        fake = FakeOS()
        seen = []
        before = fake.state()
        def guarded(cmd):
            if 'set' in cmd or '/duplicatescheme' in cmd:
                seen.append(bool(list(self.tmp.glob('os-optimize-backup-*.json'))))
            return fake.run(cmd)
        res = self.apply(fake, dry_run=False, include_mpo=True, backup_dir=self.tmp, runner=guarded)
        at(seen and all(seen))
        ae(({'APPLIED'}, (1, 1, hw.MODOPS_ULTIMATE, hw.MPO_OFF), [], 'APPLIED'),
           ({s['result']['status'] for s in res['steps']}, (fake.la, fake.d83, fake.active, fake.reg['HKLM', MPO_KEY, 'OverlayTestMode']),
            self.apply(fake, dry_run=True, include_mpo=True)['steps'], rjson(res['backup'])['steps'][0]['result']['status']))
        ae(({'RESTORED'}, before), ({s['status'] for s in self.restore(fake, res['backup'])['steps']}, fake.state()))

    def test_non_admin_steps_are_needs_elevation_not_a_crash(self):
        fake = FakeOS(admin=False)
        res = self.apply(fake, dry_run=False, include_mpo=True, backup_dir=self.tmp)
        ae((_jl('{"ntfs_last_access":"NEEDS_ELEVATION","power_plan":"APPLIED","game_mode":"APPLIED","game_dvr":"APPLIED","mpo":"NEEDS_ELEVATION"}'),
            'UNKNOWN'), ({s['name']: s['result']['status'] for s in res['steps']}, res['audit']['checks']['ntfs_8dot3']['status']))
        at(2 == fake.la and ('HKLM', MPO_KEY, 'OverlayTestMode') not in fake.reg)
        self.assertRaises(ValueError, self.restore, fake, put(self.tmp / 'bad.json', '{}'))

    def test_crafted_backup_is_refused_before_any_change(self):
        gm = hw.OS_REGISTRY['game_mode']
        good = {'name': 'game_mode', 'kind': 'reg', 'hive': gm[0], 'key': gm[1], 'value': gm[2], 'previous': 0}
        bad_cases = [
            *({**good, k: v} for k, v in (('key', 'SYSTEM\\CurrentControlSet\\Services\\X'), ('hive', 'HKCR'),
                                          ('previous', 2 ** 32), ('previous', '1'), ('previous', True))),
            *_jl((
                '[{"name":"evil","kind":"cmd","revert":[["cmd","/c","calc"]]},{"name":"ntfs_last_access","previous":"1 & calc"},'
                '{"name":"ntfs_last_access","previous":7},{"name":"ntfs_8dot3","previous":0,"drive":"C: & x"},'
                '{"name":"power_plan","previous":"not-a-guid","made":true}]'
            )),
            {'name': 'power_plan', 'previous': BAL, 'made': 'yes'},
        ]
        for steps in ([], {'steps': []}, *([b] for b in bad_cases), [good, {'name': 'mpo', 'previous': 1}]):
            fake = FakeOS()
            before = fake.state()
            doc = steps if isinstance(steps, dict) else {'schema': 'modops.os-optimize-backup.v1', 'steps': steps} if steps else []
            self.assertRaises(ValueError, self.restore, fake, wjson(self.tmp / 'crafted.json', doc))
            ae((before, []), (fake.state(), [c for c in fake.calls if c[1] != '/getactivescheme']))
        for args in (('HKLM', 'SOFTWARE\\Evil', 'X', 1), ('HKCR', gm[1], gm[2], 1), (*gm[:3], -1), (*gm[:3], '1')):
            self.assertRaises(ValueError, hw._reg_write, *args)
        ae({v[:3] for k, v in hw.OS_REGISTRY.items() if k != 'hags'}, hw.OS_REG_WRITABLE)

    def test_snapshot_commands_never_run_and_owner_power_plan_stays(self):
        fake = FakeOS()
        res = self.apply(fake, dry_run=False, backup_dir=self.tmp)
        snap = rjson(res['backup'])
        for s in snap['steps']:
            s['revert'] = [['cmd', '/c', 'calc']]
        wjson(res['backup'], snap)
        fake.active = hw.HIGH_PLAN
        fake.calls = []
        out = self.restore(fake, res['backup'])
        at({'RESTORED'} == {s['status'] for s in out['steps']} and not [c for c in fake.calls if c[0] == 'cmd' or c[1] == '/setactive']
           and (hw.HIGH_PLAN, {BAL, hw.HIGH_PLAN}, 2, 0) == (fake.active, fake.schemes, fake.la, fake.d83))
        fake.active = hw.HIGH_PLAN
        at('power_plan' not in [s['name'] for s in self.apply(fake, dry_run=True)['steps']]
           and res['backup'] != self.apply(fake, dry_run=False, backup_dir=self.tmp)['backup']
           and 2 == len(list(self.tmp.glob('os-optimize-backup-*.json'))))

    def test_failed_is_not_needs_elevation(self):
        fake = FakeOS()
        res = self.apply(fake, dry_run=False, backup_dir=self.tmp)
        snap = rjson(res['backup'])
        snap['steps'] = [dict(s, previous='00000000-0000-0000-0000-000000000000') for s in snap['steps'] if s['name'] == 'power_plan']
        wjson(res['backup'], snap)
        def missing(cmd):
            if cmd[1] == '/setactive':
                raise FileNotFoundError(2, 'The system cannot find the file specified')
            return fake.run(cmd)
        ae(['FAILED', 'FAILED'], [self.restore(fake, res['backup'])['steps'][0]['status'],
            hw._os_step({'kind': 'cmd', 'apply': [['powercfg', '/setactive', BAL]]}, missing, fake.write)['status']])

    def test_8dot3_reads_line_one_in_any_language(self):
        for text, rc, want in _jl((
            '[["The volume state for Disable8dot3 is 0 (8dot3 name creation is enabled).\\n'
            'The registry state is: 1 (Disable 8dot3 name creation on all volumes).",0,[0,"CHANGE"]],'
            '["磁碟區狀態為：1 （已停用 8dot3 名稱建立）。\\n登錄狀態為：2 （每個磁碟區設定 - 預設值）。",0,[1,"OPTIMAL"]],'
            '["Volume state unknown\\nThe registry state is: 1 (x)",0,[null,"UNKNOWN"]],'
            '["Error:  Access is denied.",5,[null,"UNKNOWN"]]]'
        )):
            fake = FakeOS()
            row = self.audit(fake, runner=lambda cmd, t=text, c=rc, f=fake: NS(returncode=c, stdout=t, stderr='')
                             if cmd[:3] == ['fsutil', '8dot3name', 'query'] else f.run(cmd))['checks']['ntfs_8dot3']
            ae((want, rc != 0 and row['status'] == 'UNKNOWN'), (_g(row, 'current status'), row.get('detail', '').startswith('NEEDS_ELEVATION')))

    def test_unreadable_or_non_dword_registry_is_unknown_and_never_planned(self):
        fake = FakeOS()
        def read(hive, key, name):
            if name == 'AutoGameModeEnabled':
                raise PermissionError(5, 'Access is denied')
            return b'\x01\x00\x00\x00' if name == 'AppCaptureEnabled' else '5' if name == 'OverlayTestMode' else fake.read(hive, key, name)
        res = self.apply(fake, dry_run=True, include_mpo=True, reg_reader=read)
        at(['UNKNOWN'] * 3 == _g(res['audit']['checks'], 'game_mode.status game_dvr.status mpo.status')
           and not ({'game_mode', 'game_dvr', 'mpo'} & {s['name'] for s in res['steps']}))
        json.dumps(res)
        winreg = __import__('winreg')
        with po(winreg, 'OpenKey', mock.MagicMock()) as ok, po(winreg, 'QueryValueEx') as q:
            for got, want in (((5, winreg.REG_DWORD), 5), (('5', winreg.REG_SZ), '5'), ((5, winreg.REG_QWORD), {'regtype': winreg.REG_QWORD})):
                q.return_value = got
                ae(want, hw._reg_read('HKCU', 'k', 'v'))
            at(ok.call_args.args[3] & winreg.KEY_WOW64_64KEY)
            ok.side_effect = FileNotFoundError(2, 'absent')
            at(hw._reg_read('HKCU', 'k', 'v') is None)
            ok.side_effect = PermissionError(5, 'denied')
            self.assertRaises(PermissionError, hw._reg_read, 'HKCU', 'k', 'v')

    def test_audio_over_48k_and_mpo_preview_in_summary(self):
        lines = modops._optimize_lines({'os': self.audit(FakeOS(), include_mpo=True), 'game': _jl('{"status":"OPTIMAL","pending":[]}')})
        at('[optimize] change audio: 96000 Hz -> <= 48000 Hz' in lines and f'[optimize] change mpo: None -> {hw.MPO_OFF}' in lines
           and 'ADVISORY' == self.audit(FakeOS())['checks']['mpo']['status'])

class InGameTune(FakeMO2, TC):
    HW = _jl('{"width":3840,"height":2160,"refresh_hz":240,"vrr":null,"gpu":"NVIDIA GeForce RTX 5090"}')

    def setUp(self):
        super().setUp()
        plug = self.mp('Core/SKSE/Plugins')
        for rel, body in _jl((
            '[["EngineFixes.toml","[Patches]\\nbMaxStdIO = false\\niMaxStdIO = 2048\\n"],'
            '["SSEDisplayTweaks.ini","[Render]\\nFramerateLimit=60\\n"],'
            '["PapyrusTweaks.ini","[Experimental]\\nbSpeedUpNativeCalls = false\\nbIgnoreMemoryLimit = false\\n"],'
            '["ScrambledBugs.json","{broken"]]'
        )):
            put(plug / rel, body)
        self.cs = put(plug / 'CommunityShaders/SettingsUser.json', '{"Version":"2-0-6-0","Upscaling":{},"Disable at Boot":{"Effects11":true}}')
        self.profile_files(modlist='+Core\n')
        self.preset = next(p for p in rjson(ROOT / 'config/c1-presets.json')['presets'] if p['name'] == 'low')

    def changes(self, **kw):
        return {(c['section'], c['key']): c['new'] for c in st.tune(self.ctx, dry_run=True, hardware=self.HW, **kw)['changes']}

    def test_cs2_and_engine_keys_but_papyrus_experimental_untouched(self):
        got = self.changes(preset=self.preset)
        at('true' == got['Patches', 'bMaxStdIO'] and ('Patches', 'iMaxStdIO') not in got and not [k for k in got if k[0] == 'Experimental'])
        ae(_jl('[0,2,0.5,true,32.0]'), [got[tuple(k)] for k in _jl((
            '[["Volumetric Lighting","ExteriorQuality"],["Screen Space GI","NumSlices"],["Cloud Shadows","Opacity"],'
            '["Disable at Boot","VolumetricLighting"],["Grass Optimizations","FullDetailPixelSize"]]'
        ))])

    def test_cs1_settings_ignore_cs2_block(self):
        have = {**st.CS_FEATURE_SETTINGS, **{(s, k): v for s, keys in self.preset['cs'].items() if s != 'Upscaling' for k, v in keys.items()}}
        doc = _jl('{"Upscaling":{},"Disable at Boot":{"Effects11":true}}')
        for s, k in have:
            doc.setdefault(s, {})[k] = 0
        wjson(self.cs, doc)
        got = {(c['section'], c['key']) for c in st.tune(self.ctx, dry_run=True, hardware=self.HW, preset=self.preset)['changes'] if c['file'] == str(self.cs)}
        at(({(s, k) for s, keys in self.preset['cs2'].items() for k in keys} - set(have)) and got and got <= set(have)
           and ('Screen Space GI', 'ResolutionMode') in got)

    def test_old_c1_winner_gains_cs2_and_audit_reports_without_writing(self):
        wjson(self.pf('modops-c1.json'), {'winner': {'name': 'low', 'preset': {k: v for k, v in self.preset.items() if k != 'cs2'}}})
        ae(self.preset['cs2'], st.c1_winner_preset(self.ctx)['cs2'])
        before = rbytes(self.cs)
        with po(st, '_tune_hardware', self.HW):
            audit = st.optimize_game_audit(self.ctx)
        at((before, ['CHANGE', False]) == (rbytes(self.cs), _g(audit, 'status scrambled_bugs.valid_json'))
           and ('Cloud Shadows', 'Opacity', 0.5) in {(p['section'], p['key'], p['new']) for p in audit['pending']})

DESC = (
    "# header comment\r\n\r\n0xF~Skyrim.esm|A septim, the standard currency of the Empire.|99\r\n"
    "0x12~Update.esm|<font color='#FFD700'>Rare</font> coin worth 5 gold.\r\n"
    "MQ105Horn|Untranslated relic text.\r\n0x13~Update.esm|Tag lost here <b>x</b>.|-1\r\n0x14~Update.esm|カタカナ text.\r\n"
)
DICT = _jl((
    '{"A septim, the standard currency of the Empire.":"一枚賽普金幣，帝國的標準貨幣。",'
    '"<font color=\'#FFD700\'>Rare</font> coin worth 5 gold.":"<font color=\'#FFD700\'>稀有</font>硬幣，值 5 枚金幣。",'
    '"Tag lost here <b>x</b>.":"這裡的標籤遺失了。"}'
))

class DescIni(TC):

    def test_parse_keeps_prefix_priority_comments_and_eol(self):
        all_r = tr.parse_desc_ini(DESC)
        rows = [r for r in all_r if 'text' in r]
        ae((_jl('["0xF~Skyrim.esm","99","\\r\\n","MQ105Horn",null,"-1"]'), DESC),
           (_g(rows, '0.key 0.priority 0.eol 2.key 2.priority 3.priority'), ''.join(r['raw'] for r in all_r)))

    def test_translate_uses_dictionary_and_guards_tags(self):
        out, changed = tr.translate_desc_ini(DESC, DICT)
        lines = out.split('\r\n')
        data, _ = tr.fill_desc_ini(b'\xef\xbb\xbf' + DESC.encode(), DICT)
        at('0xF~Skyrim.esm|' + tr.taiwan_unify(DICT['A septim, the standard currency of the Empire.'], surface='plugin') + '|99' == lines[2]
           and lines[3].startswith("0x12~Update.esm|<font color='#FFD700'>") and '稀有' in lines[3]
           and data.startswith(b'\xef\xbb\xbf') and not data.startswith(b'\xef\xbb\xbf' * 2) and '稀有' in data.decode('utf-8-sig'))
        ae((_jl('["# header comment","","MQ105Horn|Untranslated relic text.","0x13~Update.esm|Tag lost here <b>x</b>.|-1"]'), 2, (DESC, {})),
           ([lines[0], lines[1], lines[4], lines[5]], len(changed), tr.translate_desc_ini(DESC, {})))

    def test_multiline_or_priority_shaped_translation_is_refused(self):
        text = '0x20~A.esp|A plain gold ring.\r\n0x21~A.esp|Rank 7 ring.|5\r\n0x22~A.esp|Rank 7 ring.\r\n'
        odd = '0x1~A.esp|<font>Gem.|1 \n0x2~A.esp|Gem.|<font>|1\n'
        ae(((text, {}), _jl('[["<font>Gem.","1","|1 "],["Gem.",null,"|<font>|1"]]'), '0x1~A.esp|<font>寶石。|1 \n0x2~A.esp|寶石。|<font>|1\n'),
           (tr.translate_desc_ini(text, _jl('{"A plain gold ring.":"一枚普通\\r金戒指。","Rank 7 ring.":"七級戒指。|7"}')),
            [_g(r, 'text priority tail') for r in tr.parse_desc_ini(odd) if 'text' in r],
            tr.translate_desc_ini(odd, _jl('{"<font>Gem.":"<font>寶石。","Gem.":"寶石。"}'))[0]))

    def test_report_and_providers_take_root_files_only(self):
        mo2 = Path(self.enterContext(tempfile.TemporaryDirectory()))
        mod = mo2 / 'mods/M'
        md(mod / 'Dir_DESC.ini')
        for rel in ('sub/Deep_DESC.ini', 'Root_DESC.ini'):
            put(mod / rel, '0x1~A.esp|English text here.\n')
        rep = tr.desc_ini_report({'root_desc.ini': ('M', mod / 'Root_DESC.ini'), 'sub/deep_desc.ini': ('M', mod / 'sub/Deep_DESC.ini'),
                                  'dir_desc.ini': ('M', mod / 'Dir_DESC.ini')})
        ae((['root_desc.ini'], [1, 1]), ([k for k in tr.resource_providers(mo2, ['M']) if k.endswith('_desc.ini')], _g(rep, 'files english_left')))

class DescIniProfile(FakeMO2, TC):

    def test_cht_fill_writes_desc_overlay_and_report_counts_english(self):
        put(self.mp('Coins/Coins_DESC.ini'), DESC.encode())
        self.profile_files(modlist='+Coins\n', plugins='')
        row = next(r for r in tr.build_cht_fill(self.ctx, DICT, self.base / 'out' / tr.FILL_NAME)['resource_files'] if r['surface'] == 'desc_ini')
        put(self.mp(tr.FILL_MOD) / 'Coins_DESC.ini', rbytes(row['path']))
        self.profile_files(modlist=f'+{tr.FILL_MOD}\n+Coins\n')
        md(self.mp('Coins/Folder_DESC.ini'))
        fin = __import__('modops_finalscan').verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / 'none.json', glyphs=None)
        ae(_jl('[["Coins_DESC.ini",2],[false,2,2]]'), [_g(row, 'relative strings'), _g(fin, 'ok desc_ini.english_left counts.desc_ini_english_left')])

CRASH_DLL = (
    'Unhandled exception "EXCEPTION_ACCESS_VIOLATION" at 0x7FF8AB12 hdtSMP64.dll+0012A40\nPROBABLE CALL STACK:\n'
    '\t[0] 0x7FF8AB12 hdtSMP64.dll+0012A40\n\t[1] 0x7FF6A000 SkyrimSE.exe+0100000\n\t[2] 0x7FF8C000 SomeMod.dll+0000400\n'
    'POSSIBLE RELEVANT OBJECTS:\n\tRSP+48: (Character*) "Lydia" [0x000A2C94] ("Skyrim.esm")\n'
    'MODULES:\n\tnvwgf2umx.dll 0x7FF800000\nPLUGINS:\n\t[ 0] "Skyrim.esm"\n'
)
CRASH_NIF = (
    'Unhandled exception "EXCEPTION_ACCESS_VIOLATION" at 0x7FF6A123 SkyrimSE.exe+0D6DDDA\nPOSSIBLE RELEVANT OBJECTS:\n'
    '\tRSP+60: (BSFadeNode*) "meshes\\armor\\broken\\cuirass.nif"\n\tRSP+80: (TESObjectARMO*) "Broken Cuirass" [0x2A000801] ("BrokenArmor.esp")\n'
)
CRASH_MASTER = (
    'Unhandled exception "EXCEPTION_ACCESS_VIOLATION" at 0x7FF6A123 SkyrimSE.exe+0198090\nPOSSIBLE RELEVANT OBJECTS:\n'
    '\tRSP+60: (TESForm*) [0x05001234] ("Orphan Patch.esp") missing master Dawnguard.esm\n'
)

class CrashDiagnosis(TC):

    def setUp(self):
        self.dir = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def diag(self, name, text):
        return lg.diagnose_crash_log(put(self.dir / name, text))

    def test_dll_nif_and_master_signatures(self):
        dll = self.diag('crash-1.log', CRASH_DLL)
        nif = self.diag('crash-2.log', CRASH_NIF)
        master = self.diag('crash-3.log', CRASH_MASTER)
        os.utime(master['log'], (2000000000.0,) * 2)
        ae((_jl((
            '[["skse_plugin","12A40","000A2C94",["hdtsmp64.dll+12A40","somemod.dll+400"]],["SKSE_PLUGIN_DLL","SKELETON_PHYSICS"],'
            '["game",["meshes\\\\armor\\\\broken\\\\cuirass.nif"],["BrokenArmor.esp"]],["MESH_NIF","PLUGIN_RECORD"],'
            '["MISSING_MASTER","PLUGIN_RECORD"]]'
        )), master['log']),
           ([_g(dll, 'faulting rva formids.0 top_frames'), [h['code'] for h in dll['hints']],
             _g(nif, 'faulting assets plugins'), [h['code'] for h in nif['hints']], [h['code'] for h in master['hints']]],
            lg.diagnose_crash_log(self.dir)['log']))

    def test_absent_log(self):
        ae(['ABSENT', 'ABSENT'], [lg.diagnose_crash_log(self.dir)['status'], lg.diagnose_crash_log(None)['status']])

    def test_apostrophes_non_utf8_and_non_files(self):
        log = put(self.dir / 'crash-1.log', CRASH_NIF.replace('"meshes\\armor\\broken\\cuirass.nif"', '"meshes\\lydia\'s\\body.nif"').replace(
            '("BrokenArmor.esp")', '("Lydia\'s Armor.esp")').encode() + b'\tRSP+90: (TESNPC*) "Caf\xe9" [0x00000014] ("Skyrim.esm")\n')
        (self.dir / 'crash-9.log').mkdir()
        with contextlib.suppress(OSError):
            os.symlink(self.dir / 'gone.log', self.dir / 'crash-8.log')
        rep = lg.diagnose_crash_log(self.dir)
        at([str(log), ["meshes\\lydia's\\body.nif"], ["Lydia's Armor.esp", 'Skyrim.esm']] == _g(rep, 'log assets plugins')
           and 'PLUGIN_RECORD' in [h['code'] for h in rep['hints']])

class RuleLogsAndSaves(FakeMO2, TC):

    def setUp(self):
        super().setUp()
        self.ctx.ini = self.base / 'ini'
        self.skse = md(self.ctx.ini / 'SKSE')

    def test_rule_log_triage_buckets(self):
        self.profile_files(plugins='*Active.esp\nOff.esp\n')
        for k, rows in _jl((
            '{"kid":["[1] [2] [I] fine","[1] [2] [W] \\t[ANY][0xD62~Gone Mod.esp] SKIP - (form not found)",'
            '"[1] [2] [W] \\t[ANY][0x1~Active.esp] SKIP - (form not found)","[1] [2] [W] \\t[ANY][0X826Active.esp] SKIP - (mod not found)",'
            '"[1] [2] [E] \\tInvalid/missing filters, skipping distribution"],'
            '"bos":["[1] [E] \\tfail : [0x2D847~Skyrim.esm|0x800~Off.esp] (SWAP formID not found)",'
            '"[1] [E] \\tfail : [0x1~Skyrim.esm|SomeEditorId] (SWAP formID not found)"],'
            '"skypatcher":["[1][info] Gone.esp not found or is not a valid plugin file, skipping config file .\\\\Data\\\\SKSE\\\\Gone.esp.ini.",'
            '"[1][error] Failed to dispatch message to MergeMapper"]}'
        )).items():
            put(self.skse / lg.E4X_LOGS[k], '\n'.join(rows) + '\n')
        out = lg.triage_rule_logs(self.mo2, self.ctx.profile_dir, self.skse)
        self.profile_files(plugins='')
        ae(_jl('[[3,2,2,"LOG_MISSING",1],[0,0,7]]'),
           [_g(out, 'missing_plugin active_plugin_error unattributed logs.spid.status logs.bos.missing_plugin'),
            _g(lg.triage_rule_logs(self.mo2, self.ctx.profile_dir, self.skse), 'missing_plugin active_plugin_error unattributed')])

    def test_jbo_warning_is_benign_only_with_all_paths_in_every_hkx(self):
        warn = 'WARN : FNIS Parser > Scan FNIS Animations > JBO in defaultmale > FAILED\n'
        char = self.base / 'out/meshes/actors/character'
        ae(11, len(lg._JBO_ANIMS))
        for rel in lg._JBO_HKX:
            af(lg.jbo_verified(self.base / 'out'))
            put(char / rel, b'\x00'.join(lg._JBO_ANIMS).upper())
        def got(text):
            return lg.gate_pandora(text, {}, output=self.base / 'out')['unlisted_count']
        a = got(warn)
        b = got(warn.replace('JBO', 'Other'))
        put(char / lg._JBO_HKX[1], b'\x00'.join(lg._JBO_ANIMS[1:]))
        ae((0, 1, 1), (a, b, got(warn)))

    def test_uncovered_jewelry_with_built_meshes_is_info(self):
        for mod in ('HDT Necklaces', 'Stringy Body'):
            put(self.mp(mod) / 'meshes/a/x.NIF', b'n')
        ae(['INFO', 'WARN', 'WARN'], [r['status'] for r in lg.bodyslide_uncovered_rows(self.mo2, ['HDT Necklaces', 'Stringy Body', 'Unbuilt Amulet'])])

    def test_hardware_report_reads_auto_hdr_for_the_game_exe(self):
        exe = self.game / 'SkyrimSE.exe'
        seen = []
        values = {'directxuserglobalsettings': 'AutoHDREnable=1;', str(exe).casefold(): 'AutoHDREnable=0;'}
        be = NS(autohdr_enabled=lambda e: seen.append(e) or hw.read_autohdr(e, values=values), system_memory_bytes=lambda: 1)
        for cs, want in _jl('[[false,"HDR_PASSTHROUGH"],[true,"CS_HDR"]]'):
            ctx = NS(game=self.game, profile_dir=self.base, catalogue=self.base / 'hw.json', cs_hdr=cs)
            wjson(ctx.catalogue, {'scale': {}})
            with po(hw, 'probe_dxgi_adapters', []), po(hw, 'select_primary_gpu', _jl('{"luid":null,"driver_version":"1","vendor":"nvidia"}')), \
                    po(hw, 'probe_hdr_display', {'hdr_active': True}), po(hw, 'recommend_tiers', {}):
                ae(want, hw.build_hardware_report(ctx, backend=be, write=False)['auto_hdr']['status'])
        ae([exe, exe], seen)

    def test_basalt_resume_marker_rules_and_breakaway_fallback(self):
        import modops_hostlock as hl, modops_models as models
        marker = self.base / 'resume-basalt.json'
        now = time.time()
        start = mock.Mock()
        with mock.patch.dict('os.environ', {hl.LOCK_ENV: str(self.base / 'host.lock')}), po(hl, 'skyrim_live', False):
            for bad in ('{broken', '[]', '{}', *(json.dumps({'stopped_at': v})
                        for v in (True, '1', None, [], float('nan'), float('inf'), 10 ** 400, now - 7 * 3600, now + 600))):
                put(marker, bad)
                ae(('NO_MARKER', False), (hl.resume_llm_servers(env={}, starter=start)['reason'], marker.exists()))
            start.assert_not_called()
            for result, kept in _jl((
                '[[{"ok":false,"reason":"NOT_HEALTHY_AFTER_START"},true],'
                '[{"ok":false,"reason":"LAUNCHER_NOT_FOUND"},false],[{"ok":true},false]]'
            )):
                wjson(marker, {'stopped_at': now})
                ae((result, kept), (hl.resume_llm_servers(env={}, starter=lambda r=result: at(marker.exists()) or r), marker.exists()))
            wjson(marker, {'stopped_at': now})
            with mock.patch.dict(sys.modules), po(hl, 'resume_llm_servers', _jl('{"ok":false,"reason":"NOT_HEALTHY_AFTER_START"}')) as resume, \
                    contextlib.redirect_stderr(io.StringIO()) as err:
                sys.modules.pop('unittest', None)
                with hl.held('t'):
                    pass
            resume.assert_called_once_with(timeout=45)
            ain('NOT_HEALTHY_AFTER_START', err.getvalue())
        with po(models, '_launch_argv', ['x']), po(models.subprocess, 'Popen', se=[PermissionError(5, 'job'), None]) as popen:
            models.ensure_executor_server(env={}, port_probe=lambda p: False, timeout=0)
        first, second = (c.kwargs['creationflags'] for c in popen.call_args_list)
        ae(getattr(models.subprocess, 'CREATE_BREAKAWAY_FROM_JOB', 0), first ^ second)

class DoctorAndCli(FakeMO2, TC):

    def setUp(self):
        super().setUp()
        self.ctx.ini = self.base / 'ini'
        self.profile_files(modlist='')
        for name, data in _jl((
            '[["capacity",{"counts":{"full":136,"light":953},"limit_full":254,"limit_light":4096,"over_capacity":false}],'
            '["refcount",{"spec_count":319446,"spec_threshold":800000,"status":"REPORT"}],'
            '["done",{"status":"DONE","generated_at":"t"}],["finalscan",{"ok":true,"counts":{"english_left":0}}]]'
        )):
            wjson(self.pf(f'modops-{name}.json'), data)

    def test_doctor_shows_the_gate_the_done_report_and_the_static_findings(self):
        wjson(self.pf('modops-done.json'), _jl('{"status":"NOT_DONE","summary_zh":"第一行\\n第二行\\n"}'))
        hq = _jl('{"dimensions":{"patches":{"status":"WARN","warnings":["KNOWN_CTD_DLL_WHEREABOUTS"]},"quests":{"status":"PASS"}}}')
        with po(modops_audit, 'holistic_qa', hq), pm('modops_vfs_engine.live_counterexamples', _jl('[{"id":"CE-L3","problem":"x.ini"}]')), \
                pm('modops_ready.gate', _jl('{"ready":true,"blockers":[],"checks":[]}')):
            rep = modops_audit.run_doctor(self.ctx)
            lines = modops_audit.doctor_lines(rep)
        ae(_jl((
            '[[false,["KNOWN_CTD_DLL_WHEREABOUTS"]],"[doctor] ready to play: NO [\'KNOWN_CTD_DLL_WHEREABOUTS\']",'
            '["第一行","第二行","patches WARN: KNOWN_CTD_DLL_WHEREABOUTS","CE-L3 x.ini"]]'
        )), [_g(rep, 'ready_to_play.ready ready_to_play.blockers'), lines[0], [l.removeprefix('[doctor] ') for l in lines[-4:]]])
        with po(modops_audit, 'holistic_qa', se=OSError('disk')), pm('modops_vfs_engine.live_counterexamples', se=OSError('disk')):
            ain('[doctor] static checks: OSError: disk', modops_audit.doctor_lines(modops_audit.run_doctor(self.ctx)))

    def cli(self, *argv):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = modops.main([*argv, '--mo2', str(self.mo2), '--profile', self.ctx.profile])
        return (rc, buf.getvalue())

    def test_cli_routes_each_health_command(self):
        with po(hw, 'audit_os_optimization', _jl('{"checks":{"game_mode":{"status":"CHANGE","current":0,"recommended":1}},"summary":{"CHANGE":1}}')), \
                po(st, 'optimize_game_audit', _jl('{"status":"OPTIMAL","pending":[]}')):
            rc1, out1 = self.cli('optimize')
        with po(modops_audit, 'run_doctor', {'schema': 'modops.doctor.v1'}):
            rc2, out2 = self.cli('doctor', '--json')
        with po(hw, 'restore_os_optimization', _jl('{"steps":[{"name":"power_plan","status":"RESTORED"}]}')) as ro:
            rc3, out3 = self.cli('optimize', '--restore-os', str(self.base / 'b.json'))
        at((0, 0, 'modops.doctor.v1', 0, True) == (rc1, rc2, _jl(out2)['schema'], rc3, ro.called)
           and '[optimize] change game_mode: 0 -> 1' in out1 and '[optimize] restore power_plan: RESTORED' in out3)

    def test_cli_flag_conflicts_json_only_and_failure_exit_codes(self):
        for argv in _jl((
            '[["--audit","--apply"],["--apply","--restore-os","b.json"],'
            '["--audit","--restore-os","b.json"],["--restore-os","b.json","--include-mpo"]]'
        )):
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertRaises(SystemExit, self.cli, 'optimize', *argv)
        with po(hw, 'audit_os_optimization', _jl('{"checks":{},"summary":{}}')) as au, po(st, 'optimize_game_audit', _jl('{"status":"OPTIMAL","pending":[]}')):
            rc, out = self.cli('optimize', '--include-mpo', '--json')
        ae((0, {}, True), (rc, _jl(out)['os']['checks'], au.call_args.kwargs['include_mpo']))
        for status, want in _jl('[["RESTORED",0],["NEEDS_ELEVATION",1],["FAILED",1]]'):
            with po(hw, 'restore_os_optimization', {'steps': [{'name': 'mpo', 'status': status}]}):
                ae(want, self.cli('optimize', '--restore-os', str(self.base / 'b.json'))[0])
        applied = _jl('{"os":{"steps":[{"name":"mpo","result":{"status":"NEEDS_ELEVATION"}}],"audit":{"checks":{},"summary":{}}},"game":{"changes":[]}}')
        with po(hw, 'apply_os_optimization', applied['os']), po(modops, '_tune_with_runtime', applied['game']), po(modops, 'require_owned_profile'):
            rc, out = self.cli('optimize', '--apply')
        ae((1, True), (rc, '[optimize] mpo: NEEDS_ELEVATION' in out))

class NeonP3PinnedDirect(FakeMO2, TC):

    def test_pre_pinned_direct_candidate_without_repo_or_tag(self):
        md(self.mo2 / 'profiles/Smoke/saves')
        self.profile_files(modlist='+Crash Logger\n')
        self.catalog([self.entry('Crash Logger', kind='nexus', category='Core', modid=59596, fileid=1, plugins=[], priority=1)])
        pref = {'source_policy': src.PREFERRED, 'kind': 'direct', 'url': 'https://example.invalid/CrashLogger.7z',
                'archive': 'CrashLogger.7z', 'sha256': 'ab' * 32, 'repo': None}
        with po(src, 'resolve_preferred_source', pref):
            spec = src.discover_renewal_spec(self.ctx, discover=True, save_mode='clean_save', slots_path=ROOT / 'config/renewal-slots.json',
                                             query_fn=lambda *_a, **_k: _jl('{"mods":{"nodes":[]}}'), files_fn=lambda *_a, **_k: [], contents_fn=lambda *_a: [])
        cand = next(c for c in spec['slots']['crash-logger']['candidates'] if c['id'] == 'crashlogger-59818')
        at([pref['url'], pref['sha256'], src.PREFERRED] == _g(cand, 'url sha256 preferred_source') and 'repo' not in cand)

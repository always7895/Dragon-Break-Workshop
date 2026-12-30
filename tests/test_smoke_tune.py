import contextlib, io, json, unittest
from pathlib import Path
from unittest import mock
from fixture import FakeMO2, modops, pm, pn, po, put, rbytes, rjson, rtxt, wjson, md, ae, af, ain, at
import modops_stability
from modops_stability import tune
from modops_shared import gg, gv, mk, plk, sub2
_f0 = modops_stability.readback
_f1 = modops.restore
_f2 = modops_stability.dxgi_proxy_report
_f3 = modops.write_json
_jl = json.loads

def _jt(s):
    return tuple(_jl(s))

def _eq(*a):
    ae(a[:(n := (len(a) // 2))], a[n:])

class _TuneSmokeMix(FakeMO2):

    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir()
        self.engine = self.mp('Engine/SKSE/Plugins/EngineFixes.toml')
        self.base_display = self.mp('Display/SKSE/Plugins/SSEDisplayTweaks.ini')
        self.custom = self.mp('High/SKSE/Plugins/SSEDisplayTweaks_Custom.ini')
        self.lower_custom = self.mp('Low/SKSE/Plugins/SSEDisplayTweaks_Custom.ini')
        self.cs = self.mp('Shaders/SKSE/Plugins/CommunityShaders/SettingsUser.json')
        for p in (self.engine, self.base_display, self.custom, self.lower_custom, self.cs):
            md(p.parent)
        put(self.engine, '[Patches]\nbMaxStdIO = false\n')
        put(self.base_display, '[Render]\nFramerateLimit=60\n')
        put(self.custom, '[Render]\nFramerateLimit=237\nEnableVSync=false\n')
        put(self.lower_custom, '[Render]\nFramerateLimit=55\n')
        self.cs.write_text(json.dumps(_jl('{"Upscaling":{"upscaleMethod":2,"qualityMode":1,"frameGenerationMode":0,"frameLimitMode":1,"reflexLowLatencyMode":true,"frameGenerationA'
            'llowInMenus":true,"frameGenerationForceEnable":0,"reflexLowLatencyBoost":false,"reflexUseMarkersToOptimize":false,"reflexUseFPSLimit":fa'
            'lse,"presetDLSS":0,"sharpnessEnabledDLSS":false},"Image Based Lighting":{"EnableIBL":1},"Extended Materials":{"EnableTerrain":1},"Screen'
            ' Space Shadows":{"SampleCount":3},"other":{"untouched":true}}'), indent=2), 'utf-8')
        modops.write_text(self.pf('modlist.txt'), '+High\n+Low\n+Engine\n+Display\n+Shaders\n')
        _f3(self.pf('modops-c1.json'), _jl('{"winner":{"preset":{"cs":{"Upscaling":{"frameGenerationMode":1}}}}}'))
        self.hardware = mk('width height refresh_hz vrr gpu vram_mib cpu_cores ram_bytes', 3840, 2160, 240, None, 'NVIDIA GeForce RTX 5090', 32607, 8,
            192 * 2 ** 30)

    def add_mod(self, name, files=None, *, skse=True):
        md((base := (self.mp(name) / ('SKSE/Plugins' if skse else ''))))
        for rel, data in (files or {}).items():
            put(base / rel, data if isinstance(data, bytes) else data.encode())
        ml = self.pf('modlist.txt')
        put(ml, f'+{name}\n' + rtxt(ml))
        return base

    def add_ngio(self):
        return self.add_mod('NGIO', {'NGIO-NG.dll': b'fixture NGIO'}) / 'GrassControl.ini'

class TuneSmoke(_TuneSmokeMix, unittest.TestCase):

    def th(self, hw, **kw):
        return tune(self.ctx, hardware=hw, **kw)

    def test_c1_fg_off_winner_caps_vrr_at_refresh_minus_5_with_nvidia_reflex(self):
        up = lambda r: {e['key']: e['new'] for f in r['files'] if f['path'] == str(self.cs) for e in f['settings'] if e['section'] == 'Upscaling'}
        off = self.th(dict(self.hardware, vrr=True), dry_run=True, preset=_jl('{"cs":{"Upscaling":{"frameGenerationMode":0}}}'))
        on = self.th(dict(self.hardware, vrr=True), dry_run=True)
        amd = self.th(dict(self.hardware, vrr=True, gpu='AMD Radeon RX 7900 XTX'), dry_run=True)
        _eq((_jt('[false,235,0]'), _jt('[true,117,1]')), [_jt('[true,true,true,false]')] * 2 + [_jt('[false,false,false,false]')],
            tuple(((*gv(r, 'frame_generation framerate_limit'), up(r)['frameGenerationMode']) for r in (off, on))),
            [tuple((up(r)[k] for k in _jt('["reflexLowLatencyMode","reflexLowLatencyBoost","reflexUseMarkersToOptimize","reflexUseFPSLimit"]'))) for r in (off,
            on, amd)])

    def test_hybrid_laptop_renders_on_dgpu_but_keeps_display_mode(self):

        def settings(_name, _index, ref):
            ref._obj.width, ref._obj.height, ref._obj.frequency = _jt('[2560,1600,240]')
            return 1
        dev = mock.Mock(description='Intel(R) UHD Graphics')
        gpus = [mk('description vendor_id device_id vram_bytes', d, v, i, gib << 30) for d, v, i,
            gib in ((dev.description, 32902, 39520, 1), _jt('["NVIDIA GeForce RTX 4070 Laptop GPU",4318,10272,8]'))]
        import modops_win32
        (u32 := mock.Mock()).EnumDisplaySettingsW.side_effect = settings
        with po(modops_stability, '_primary_display_device', dev), po(modops_win32, 'dll', u32), po(modops_stability, '_nvsmi_lines',
            []), pm('modops_hardware.probe_dxgi_adapters', se=[gpus, OSError('no DXGI')]):
            hw = modops_stability._tune_hardware()
            fallback = modops_stability._tune_hardware()
        ae(('NVIDIA GeForce RTX 4070 Laptop GPU', 8192, 2560, 1600, 240, dev.description),
            (*(hw[k] for k in _jt('["gpu","vram_mib","width","height","refresh_hz"]')), fallback['gpu']))
        _eq(3, True,
            (up := {e['key']: e['new'] for f in self.th(hw, dry_run=True)['files'] if f['path'] == str(self.cs) for e in f['settings']})['upscaleMethod'],
            up['reflexLowLatencyMode'])

    def test_detected_non_vrr_display_beats_catalogue_default(self):
        _f3(self.ctx.catalogue, {'scale': {'vrr': True}})
        ae(_jt('[false,"probe",60]'), (sub2((r := self.th(dict(self.hardware, refresh_hz=60, vrr=False), dry_run=True)), 'policy', 'vrr'),
            sub2(r, 'policy', 'vrr_source'), r['framerate_limit']))

    def test_older_cs_without_markers_and_144hz_preset_fg(self):
        up = lambda r: {e['key']: e['new'] for f in r['files'] if f['path'] == str(self.cs) for e in f['settings'] if e['section'] == 'Upscaling'}
        data = rjson(self.cs)
        del data['Upscaling']['reflexUseMarkersToOptimize']
        wjson(self.cs, data)
        for gpu in ('NVIDIA GeForce RTX 5090', 'AMD Radeon RX 7900 XTX'):
            r = up(self.th(dict(self.hardware, gpu=gpu), dry_run=True))
            ae((False, 'NVIDIA' in gpu), ('reflexUseMarkersToOptimize' in r, r['reflexLowLatencyMode']), gpu)
        _eq(_jt('[false,97,0]'), _jt('[true,69,1]'), ((r100 := self.th(dict(self.hardware, refresh_hz=100, vrr=True), dry_run=True,
            preset=_jl('{"cs":{"Upscaling":{"frameGenerationMode":1}}}')))['frame_generation'], r100['framerate_limit'], up(r100)['frameGenerationMode']),
            ((r144 := self.th(dict(self.hardware, refresh_hz=144, vrr=True), dry_run=True,
            preset=_jl('{"cs":{"Upscaling":{"frameGenerationMode":1}}}')))['frame_generation'], r144['framerate_limit'], up(r144)['frameGenerationMode']))

    def test_ngio_ied_oar_and_quickloot_files(self):
        _0 = self.th
        _0(self.hardware)
        af((self.mo2 / 'overwrite/SKSE/Plugins/GrassControl.ini').exists())
        self.add_ngio()
        self.assertRaisesRegex(OSError, 'snapshot denied', lambda: _0(self.hardware, snapshot_fn=mock.Mock(side_effect=OSError('snapshot denied'))))
        af((ow := (self.mo2 / 'overwrite/SKSE/Plugins/GrassControl.ini')).exists())
        res = _0(self.hardware)
        at(b'Asked-Enable-Raycast-Warning = true' in rbytes(ow) and b'Ray-cast-error-message' not in rbytes(ow))
        manifest = _jl(Path(res['snapshot'], 'manifest.json').read_text())
        at(any((r['rel'] == 'overwrite/SKSE/Plugins/GrassControl.ini' and r['exists'] is False for r in manifest['records'])))
        before = rbytes(ow)
        at(_0(self.hardware)['snapshot'] is None and before == rbytes(ow))
        _f1(Path(res['snapshot']))
        af(ow.exists())
        target = self.mp('NGIO/SKSE/Plugins/GrassControl.ini')
        for asked, warn in _jl('[["true","false"],["false","true"]]'):
            with self.subTest(asked=asked):
                put(target,
                    (raw := f'[Debug]\r\nAsked-Enable-Raycast-Warning = {asked} ; owner\r\n[RayCastConfig]\r\nRay-cast-error-message = {warn}\r\n'.encode()))
                r2 = _0(self.hardware)
                upd = rbytes(target)
                at(b'Asked-Enable-Raycast-Warning = true ; owner\r\n' in upd and f'Ray-cast-error-message = {warn}'.encode() in upd
                    and (upd.count(b'\n') == upd.count(b'\r\n')))
                if asked == 'false':
                    at(raw != upd)
                    _f1(Path(r2['snapshot']))
                    ae(raw, rbytes(target))
        put(target, (raw_bom := b'\xef\xbb\xbf[Debug]\r\n; owner comment\r\n[RayCastConfig]\r\nRay-cast-error-message = false\r\n'))
        r3 = _0(self.hardware)
        at((upd3 := rbytes(target)).startswith(b'\xef\xbb\xbf') and b'; owner comment\r\n' in upd3 and (b'Ray-cast-error-message = false\r\n' in upd3)
            and (b'Asked-Enable-Raycast-Warning = true\r\n' in upd3))
        _f1(Path(r3['snapshot']))
        ae(raw_bom, rbytes(target))
        put(target, '[Debug]\n')
        md(ow.parent)
        put(ow, (raw_ow := b'[Debug]\nAsked-Enable-Raycast-Warning=false\n'))
        r4 = _0(self.hardware)
        _eq('[Debug]\n', True, rtxt(target), b'Asked-Enable-Raycast-Warning = true\n' in rbytes(ow))
        _f1(Path(r4['snapshot']))
        ae(raw_ow, rbytes(ow))
        self.setUp()
        orig = b'\xef\xbb\xbf[GUI]\r\nDisableIntroBanner=false ; owner\r\nOther=kept\r\n'
        ied = self.add_mod('IED', {'ImmersiveEquipmentDisplays.dll': b'fixture', 'ImmersiveEquipmentDisplays.ini': orig})
        res = _0(self.hardware)
        upd = rbytes(ied / 'ImmersiveEquipmentDisplays.ini')
        at(upd.startswith(b'\xef\xbb\xbf') and b'DisableIntroBanner = true ; owner\r\n' in upd and (b'Other=kept\r\n' in upd))
        _f1(Path(res['snapshot']))
        ae(orig, rbytes(ied / 'ImmersiveEquipmentDisplays.ini'))
        (ied / 'ImmersiveEquipmentDisplays.ini').unlink()
        res2 = _0(self.hardware)
        ain(b'DisableIntroBanner = true', rbytes((ow_ied := (self.mo2 / 'overwrite/SKSE/Plugins/ImmersiveEquipmentDisplays.ini'))))
        _f1(Path(res2['snapshot']))
        af(ow_ied.exists())
        oar = self.add_mod('OAR', {'OpenAnimationReplacer.dll': b'fixture', 'OpenAnimationReplacer.ini': '[UI]\nbShowWelcomeBanner=true\n'})
        _0(self.hardware)
        ain('bShowWelcomeBanner = false', rtxt(oar / 'OpenAnimationReplacer.ini'))
        self.setUp()
        raw_ql = b'{\n\t// comment\n\t"logLevel": "trace",\n\t"logFlush": "trace",\n\t"logEvents": false\n}\n'
        src = self.add_mod('QuickLoot', {'QuickLootIE.json': raw_ql}) / 'QuickLootIE.json'
        res_ql = _0(self.hardware)
        at((raw_ql, raw_ql.replace(b'"trace"', b'"info"')) == (rbytes(src), rbytes((tgt_ql := (self.mo2 / 'overwrite/SKSE/Plugins/QuickLootIE.json'))))
            and _0(self.hardware)['snapshot'] is None)
        _f1(Path(res_ql['snapshot']))
        af(tgt_ql.exists())
        put(src, raw_ql.replace(b'"logFlush": "trace"', b'"logFlush": "warn"'))
        _0(self.hardware)
        at(b'"logFlush": "warn"' in rbytes(tgt_ql) and b'"logLevel": "info"' in rbytes(tgt_ql))

    def test_ultra_ini_readback_plugin_quality_and_vrr(self):
        (_0 := self.th)(self.hardware)
        ptxt = rtxt((prefs := self.pf('SkyrimPrefs.ini')))
        for key in _jl('["bUsePrecipitationOcclusion","bEnableImprovedSnow","bEnableProjecteUVDiffuseNormals","bToggleSparkles"]'):
            ain(key + ' = 1', ptxt)
        _eq('PASS', True, _f0(self.ctx, hardware=self.hardware)['status'], 'LogLevel = message' in rtxt(self.base_display))
        md((shadow := (self.mo2 / 'overwrite/SKSE/Plugins/SSEDisplayTweaks_Custom.ini')).parent)
        put(shadow, '[Render]\nFramerateLimit=60\n')
        res = _f0(self.ctx, hardware=self.hardware)
        at(res['status'] == 'FAIL' and any((str(shadow) in d and 'FramerateLimit' in d and ("'60'" in d) for d in res['differences'])), res['differences'])
        shadow.unlink()
        put(prefs, ptxt.replace('bToggleSparkles = 1', 'bToggleSparkles = 0'))
        at(any(('bToggleSparkles' in d and "expected '1'" in d for d in _f0(self.ctx, hardware=self.hardware)['differences'])))
        put(prefs, ptxt.replace('bToggleSparkles = 1', 'BTOGGLESPARKLES = true').replace('fShadowDistance = 10000', 'fShadowDistance = 10000.000000'))
        ae([], _f0(self.ctx, hardware=self.hardware)['differences'])
        self.setUp()
        plugins = self.add_mod('Plugins',
            _jl('{"CBPCSystem.ini":"SkipFrames = 0 #keep\\nSkipFramesPelvis = 1       #decrease for smoother\\nActorBounceDistance = 2048 #I suggest 4096'
            '\\n","ImmersiveEquipmentDisplays.ini":"[General]\\nLogLevel=debug\\n","AnimationMotionRevolution.ini":"[Debug]\\nuLogLevel=1\\n"}'))
        _0(self.hardware)
        at(('SkipFramesPelvis = 0       #decrease' in (txt := rtxt(plugins / 'CBPCSystem.ini')) and 'ActorBounceDistance = 4096 #I suggest' in txt
            and ('[]' not in txt)) and ('LogLevel = message' in (plugins / 'ImmersiveEquipmentDisplays.ini').read_text('utf-8')
            and 'uLogLevel = 2' in (plugins / 'AnimationMotionRevolution.ini').read_text('utf-8')) and (_0(self.hardware)['snapshot'] is None))
        put(plugins / 'CBPCSystem.ini', 'SkipFrames = 0\n')
        _0(self.hardware)
        ae('SkipFrames = 0\n', rtxt(plugins / 'CBPCSystem.ini'))
        self.setUp()
        for vrr in _jl('[true,false,null]'):
            with self.subTest(vrr=vrr):
                res = _0(dict(self.hardware, vrr=vrr), dry_run=True)
                exp = 117 if vrr is True else 120
                ae((exp, True), gv(res, 'framerate_limit frame_generation'))
                tgt = next((x for x in res['changes'] if x['key'] == 'FramerateLimit'))
                ae((str(self.custom), ['237'], str(exp), str(self.base_display), 'true'),
                    (*gv(tgt, 'file old new'), next((x for x in res['changes'] if x['key'] == 'Resolution'))['file'],
                    next((x for x in res['changes'] if x['key'] == 'EnableVSync'))['new']))
        at('FramerateLimit=237' in rtxt(self.custom) and 'FramerateLimit=55' in rtxt(self.lower_custom))
        self.catalog([])
        (cat := modops.load_json(self.ctx.catalogue))['scale'] = _jl('{"frame_limit":"auto","vrr":true}')
        _f3(self.ctx.catalogue, cat)
        for cli, exp, src, cap in _jl('[[null,null,"probe",120],["off",false,"cli",120],["unknown",null,"cli",120],["on",true,"cli",117]]'):
            _eq(exp, src, cap, sub2((rep := _0(self.hardware, vrr=cli, dry_run=True)), 'policy', 'vrr'), sub2(rep, 'policy', 'vrr_source'),
                rep['framerate_limit'])
        del cat['scale']['vrr']
        _f3(self.ctx.catalogue, cat)
        at(('probe', 117) == (lambda r: (sub2(r, 'policy', 'vrr_source'), r['framerate_limit']))(_0(dict(self.hardware, vrr=True), dry_run=True))
            and (True, 90) == (lambda r: gv(r, 'frame_generation framerate_limit'))(_0(self.hardware, fps=90, vrr='on', dry_run=True)))
        cat['scale'] = {'vrr': True}
        _f3(self.ctx.catalogue, cat)
        _f3(self.pf('.modops-minimal-profile.json'), _jl('{"schema":"modops.minimal-profile.v1","profile":"Smoke"}'))
        out = io.StringIO()
        with po(modops_stability, '_tune_hardware', self.hardware), contextlib.redirect_stdout(out):
            status = modops.main(['tune', '--profile', 'Smoke', '--mo2', str(self.mo2), '--ini-dir', str(self.ini), '--catalog', str(self.ctx.catalogue),
                '--vrr', 'off', '--dry-run'])
        ae(_jt('[0,false,"cli",120]'), (status, sub2((rep3 := _jl(out.getvalue())), 'policy', 'vrr'), sub2(rep3, 'policy', 'vrr_source'),
            rep3['framerate_limit']))

    def test_cs_edge_cases_bom_rollback_and_go_failure(self):
        _t0 = self.pf
        _0 = self.th
        data = rjson(self.cs)
        data['Disable at Boot'] = _jl('{"Upscaling":false,"Other":"繁體"}')
        wjson(self.cs, data, indent=1, ensure_ascii=False)
        _0(self.hardware)
        at(_jt('[{"Upscaling":false,"Other":"繁體","Effects11":true},3,0,1]') == ((upd := rjson(self.cs))['Disable at Boot'],
            *gv(upd['Upscaling'], 'upscaleMethod qualityMode frameGenerationMode')) and '繁體' in rtxt(self.cs))
        self.setUp()
        (d2 := rjson(self.cs))['Disable at Boot'] = _jl('{"UnifiedWater":true,"Effects11":false}')
        wjson(self.cs, d2, indent=1)
        res = _0(self.hardware)
        at(_jl('{"UnifiedWater":true,"Effects11":true}') == _jl(self.cs.read_text())['Disable at Boot']
            and _jt('["Disable at Boot","Effects11",false,true]') in [gv(c, 'section key old new') for c in res['changes'] if c['key'] == 'Effects11']
            and ([] == [c for c in _0(self.hardware)['changes'] if c['key'] == 'Effects11']))
        self.setUp()
        af('Disable at Boot' in rjson(self.cs))
        _0(self.hardware)
        ae({'Effects11': True}, rjson(self.cs)['Disable at Boot'])
        (d3 := rjson(self.cs))['Disable at Boot'] = _jl('["not","an","object"]')
        wjson(self.cs, d3)
        before = rbytes(self.cs)
        self.assertRaisesRegex(ValueError, "Disable at Boot' is not an object", lambda: _0(self.hardware))
        ae(before, rbytes(self.cs))
        self.setUp()
        orig = rjson(self.cs)
        for data in ({'Disable at Boot': {'Upscaling': False},
            **(feats := {k: orig[k] for k in _jt('["Image Based Lighting","Extended Materials","Screen Space Shadows"]')})}, {'Upscaling': {}, **feats}):
            with self.subTest(data=data):
                wjson(self.cs, data)
                old = rbytes(self.cs)
                rep = _0(self.hardware, dry_run=True)
                at(any(('missing or empty' in n for n in rep['notes'])) and (not rep['frame_generation']) and (old == rbytes(self.cs)))
        wjson(self.cs, orig)
        at((gv((rep_unk := _0(dict(self.hardware, refresh_hz=None), fps=90)), 'framerate_limit frame_generation') == (None, None)
            and any(('refresh unknown' in n for n in rep_unk['notes']))) and ((after := rjson(self.cs))['Upscaling'] == orig['Upscaling']
            and sub2(after, 'Disable at Boot', 'Effects11') is True and (b'FramerateLimit=237' in self.custom.read_bytes())))
        (d60 := rjson(self.cs))['Upscaling']['frameGenerationMode'] = 1
        wjson(self.cs, d60)
        _eq(60, 0, _0(dict(self.hardware, refresh_hz=60))['framerate_limit'], sub2(rjson(self.cs), 'Upscaling', 'frameGenerationMode'))
        self.cs.unlink()
        for refresh, vrr, exp in _jl('[[60,false,60],[144,true,141],[240,true,235],[240,false,240],[240,null,240]]'):
            with self.subTest(refresh=refresh, vrr=vrr):
                at(not (r := _0(dict(self.hardware, refresh_hz=refresh, vrr=vrr), dry_run=True, fps='auto'))['frame_generation']
                    and r['framerate_limit'] == exp and any(('not found' in n for n in r['notes'])))
        self.setUp()
        prefs = _t0('SkyrimPrefs.ini')
        ini = _t0('Skyrim.ini')
        put(prefs, b'\xef\xbb\xbf[Display]\r\n; comment\r\nbFull Screen=1 ; keep\r\nbFull Screen=1\r\nOther=42\r\n')
        put(ini, b'[Papyrus]\r\nfExtraTaskletBudgetMS=3\r\nfExtraTaskletBudgetMS=4\r\n')
        res = _0(self.hardware)
        data = rbytes(prefs)
        at(data.startswith(b'\xef\xbb\xbf') and data.count(b'\n') == data.count(b'\r\n') and (data.count(b'bFull Screen') == 1)
            and (b'; comment\r\n' in data) and (b'; keep' in data) and (b'Other=42' in data) and (ini.read_bytes().count(b'fExtraTaskletBudgetMS') == 1)
            and Path(res['snapshot']).is_dir())
        tracked = (prefs, ini, self.custom, self.base_display, self.cs, _t0('modops-tune.json'))
        before = {p: rbytes(p) for p in tracked}
        _eq([], None, before, (again := _0(self.hardware))['changes'], again['snapshot'], {p: rbytes(p) for p in tracked})
        s = rjson(self.cs)['Upscaling']
        ae(_jt('[3,0,1,0,true,true,true,false]'),
            gv(s, 'upscaleMethod qualityMode frameGenerationMode frameLimitMode reflexLowLatencyMode reflexLowLatencyBoost reflexUseMarkersToOptimize refle'
            'xUseFPSLimit'))
        (receipt := _t0('modops-tune.json')).unlink()
        _eq([], True, self.hardware, _0(self.hardware)['changes'], receipt.is_file(), rjson(receipt)['hardware'])
        self.setUp()
        md((ow := (self.mo2 / 'overwrite/SKSE/Plugins/SSEDisplayTweaks_Custom.ini')).parent)
        put(ow, (orig_ow := b'[Render]\nFramerateLimit=90\n'))
        r_ow = _0(self.hardware)
        at(b'FramerateLimit = 120' in rbytes(ow) and 'FramerateLimit=237' in rtxt(self.custom))
        _f1(Path(r_ow['snapshot']))
        ae(orig_ow, rbytes(ow))
        ow.unlink()
        paths = (self.engine, self.custom, self.base_display, self.cs)
        snap_before = {p: rbytes(p) for p in paths}
        orig_replace = modops_stability.os.replace
        with po(modops_stability.os, 'replace', se=lambda s,
            d: (_ for _ in ()).throw(OSError('injected replace failure')) if Path(d) == self.custom else orig_replace(s,
            d)), self.assertRaisesRegex(OSError, 'injected replace failure'):
            _0(self.hardware)
        _eq(snap_before, False, {p: rbytes(p) for p in paths}, self.custom.with_name(self.custom.name + '.modops-tmp').exists())
        self.setUp()
        self.catalog([self.entry(n) for n in _jt('["High","Low","Engine","Display","Shaders"]')])
        _f3(_t0('.modops-minimal-profile.json'), _jl('{"schema":"modops.minimal-profile.v1","profile":"Smoke"}'))
        paths = (self.engine, self.custom, self.base_display, self.cs, _t0('modlist.txt'))
        before = {p: rbytes(p) for p in paths}
        with po(modops, 'ensure_7zip', self.base / '7za.exe'), po(modops, 'ensure_skse'), po(modops, 'ensure_engine_part2'), po(modops,
            'repair_mod_acls'), po(modops, 'write_profile'), po(modops, 'acquire', {}), po(modops_stability, 'hardware_report', {}), po(modops_stability,
            'disk_preflight', {'warnings': []}), po(modops_stability, 'capacity', {'over_capacity': False}), po(modops_stability, '_tune_hardware',
            self.hardware), mock.patch('modops_mcm.apply', return_value={'blockers': []}), po(modops_stability, 'skse_scan',
            se=ValueError('after tune')), self.assertRaisesRegex(ValueError, 'after tune'):
            modops.run_go(self.args)
        ae(before, {p: rbytes(p) for p in paths})

    def test_cs_features_mcm_dlaa_dxgi_proxies_and_c1_preset(self):
        _0 = self.th
        import modops_mcm
        data = rjson(self.cs)
        data.update(_jl('{"Image Based Lighting":{"EnableIBL":0},"Extended Materials":{"EnableTerrain":0},"Screen Space Shadows":{"SampleCount":1},"HDR Display":'
            '{"enableHDR":false},"Disable at Boot":{"UnifiedWater":true},"Exponential Height Fog":{"enabled":0}}'))
        wjson(self.cs, data, indent=1)
        put((prefs := (_1 := self.pf)('SkyrimPrefs.ini')),
            '[Display]\nbFXAAEnabled=1\nfShadowDistance=8000\n[Particles]\niMaxDesired=750\n[Decals]\nuMaxDecals=1000\n')
        put(_1('Skyrim.ini'), '[General]\nuGridsToLoad=5\n[Decals]\nuMaxSkinDecalPerActor=60\n')
        _0(self.hardware)
        cs = rjson(self.cs)
        ae(_jt('[1,1,3,false,true,0,false,1]'), (sub2(cs, 'Image Based Lighting', 'EnableIBL'), sub2(cs, 'Extended Materials', 'EnableTerrain'),
            sub2(cs, 'Screen Space Shadows', 'SampleCount'), sub2(cs, 'HDR Display', 'enableHDR'), sub2(cs, 'Disable at Boot', 'UnifiedWater'),
            sub2(cs, 'Exponential Height Fog', 'enabled'), *gv(cs['Upscaling'], 'frameGenerationAllowInMenus frameGenerationMode')))
        ini = modops_stability._tune_values(rtxt(prefs))
        game = modops_stability._tune_values(rtxt(_1('Skyrim.ini')))
        for k, v in {('display', 'fshadowdistance'): '10000', ('display', 'bdrawlandshadows'): '1', ('display', 'ireflectionresolutiondivider'): '1',
            ('particles', 'imaxdesired'): '2000', ('decals', 'umaxdecals'): '2000', ('display', 'bfxaaenabled'): '0', ('display', 'busetaa'): '0',
            ('display', 'bsaoenable'): '0', ('display', 'bscreenspacereflectionenabled'): '0'}.items():
            ae([v], ini[k], k)
        for k, v in {('decals', 'umaxskindecalperactor'): '100', ('general', 'ugridstoload'): '5'}.items():
            ae([v], game[k], k)
        at(not any(('tk-dodge' in c['file'] for c in _0(self.hardware, dry_run=True)['changes'])) and [] == _0(self.hardware)['changes'])
        modops_mcm._validate((presets := modops.load_json(modops.ROOT / 'config/mcm-presets.json')))
        at('uTargetLockKey' not in sub2(presets, 'TrueDirectionalMovement', 'Keys') and sub2(presets, 'Precision', 'Hitstop')['bEnableHitstop'] == 1)
        (d2 := rjson(self.cs)).update(_jl('{"Image Based Lighting":{"EnableIBL":false},"Extended Materials":{"EnableTerrain":false}}'))
        wjson(self.cs, d2, indent=1)
        snapped = []
        _0(self.hardware, snapshot_fn=lambda ps: snapped.extend(ps) or self.base)
        at(sub2((cs2 := rjson(self.cs)), 'Image Based Lighting', 'EnableIBL') is True and sub2(cs2, 'Extended Materials', 'EnableTerrain') is True
            and (self.cs in snapped))
        for path, msg in ((('Screen Space Shadows', 'SampleCount'), 'Screen Space Shadows/SampleCount missing'),
            (('Upscaling', 'frameLimitMode'), 'Upscaling keys missing.*frameLimitMode')):
            with self.subTest(key=path):
                self.setUp()
                data = rjson(self.cs)
                del data[path[0]][path[1]]
                wjson(self.cs, data, indent=1)
                before = {p: rbytes(p) for p in (self.cs, self.custom, self.base_display, self.engine)}
                self.assertRaisesRegex(ValueError, msg, lambda: _0(self.hardware))
                at(before == {p: rbytes(p) for p in before} and (not _1('modops-tune.json').exists()))
        self.setUp()
        _0(self.hardware)
        _eq(3, 0, (s := rjson(self.cs)['Upscaling'])['upscaleMethod'], s['qualityMode'])
        (d := rjson(self.cs))['Upscaling'].update(upscaleMethod=2, qualityMode=1)
        wjson(self.cs, d, indent=1)
        _0(dict(self.hardware, gpu='AMD Radeon RX 7900 XTX'))
        _eq(2, 1, (s2 := rjson(self.cs)['Upscaling'])['upscaleMethod'], s2['qualityMode'])
        self.setUp()
        ae(_jt('["PASS",[],[]]'), ((rep := _f2(self.ctx))['status'], *gv(rep, 'found unknown')))
        _0(self.hardware)
        put(self.game / 'dxgi.dll', b'fake proxy')
        _eq('FAIL', [_jt('["dxgi.dll","game_root",null]')], (rep_bad := _f2(self.ctx))['status'],
            [gv(r, 'proxy location owner') for r in rep_bad['unknown']])
        self.assertRaisesRegex(ValueError, 'game-root DXGI/D3D proxy .*dxgi.dll .*PROXY_ALLOWLIST', lambda: _0(self.hardware))
        (self.game / 'dxgi.dll').unlink()
        for root, owner in ((self.mp('ReShade'), 'ReShade'), (self.mo2 / 'overwrite', 'overwrite')):
            with self.subTest(owner=owner):
                md(root)
                put(root / 'd3d11.dll', b'fake proxy')
                if owner == 'ReShade':
                    put((ml := _1('modlist.txt')), '+ReShade\n' + rtxt(ml))
                _eq('PASS', [owner], (r_ok := _f2(self.ctx))['status'], plk(r_ok['found'], 'owner'))
                _0(self.hardware)
                (root / 'd3d11.dll').unlink()
        self.add_mod('ReShade', {'dxgi.dll': b'fake proxy'}, skse=False)
        with mock.patch.dict(modops_stability.PROXY_ALLOWLIST, {'reshade': 'test allowlist'}, clear=True):
            put(self.game / 'dxgi.dll', b'fake proxy')
            _eq('PASS', [('ReShade', True)], (r_al := _f2(self.ctx))['status'],
                [gv(r, 'owner allowed') for r in r_al['found'] if r['location'] == 'game_root'])
            _0(self.hardware)
            put(self.game / 'dxgi.dll', b'other proxy')
            self.assertRaisesRegex(ValueError, 'game-root DXGI/D3D proxy', lambda: _0(self.hardware))
        self.setUp()
        put(self.game / 'dxgi.dll', b'deployed by modops')
        at(('PASS',
            'root-receipt') == (_f2(self.ctx, root_receipt={'dxgi.dll': (dig := modops_stability._modops().sha256(self.game / 'dxgi.dll'))})['status'],
            sub2(_f2(self.ctx, root_receipt={'dxgi.dll': dig}), 'found', 0)['owner'])
            and 'FAIL' == _f2(self.ctx, root_receipt={'dxgi.dll': '0' * 64})['status'])
        (self.game / 'dxgi.dll').unlink()
        md((cs_dir := self.mp('CommunityShaders')))
        for name in _jl('["nvngx_dlss.dll","sl.dlss.dll","sl.interposer.dll","sl.common.dll","sl.reflex.dll","sl.pcl.dll","nvngx_dlssg.dll"]'):
            put(self.game / name, b'streamline or dlss')
            put(cs_dir / name, b'streamline or dlss')
        ae(_jt('["PASS",[],[]]'), ((r_sl := _f2(self.ctx))['status'], *gv(r_sl, 'found unknown')))
        _0(self.hardware,
            preset=(preset := _jl('{"name":"t","ini":{"SkyrimPrefs.ini":{"Display":{"iShadowMapResolution":2048}}},"cs":{"Screen Space Shadows":{"SampleCount":1},"Upscalin'
            'g":{"qualityMode":2,"frameGenerationMode":0}}}')))
        ain('iShadowMapResolution = 2048', rtxt(_1('SkyrimPrefs.ini')))
        cs = rjson(self.cs)
        ae(_jt('[1,2,0,"FAIL"]'), (sub2(cs, 'Screen Space Shadows', 'SampleCount'), *gv(cs['Upscaling'], 'qualityMode frameGenerationMode'),
            _f0(self.ctx, hardware=self.hardware)['status']))
        wjson(_1('modops-c1.json'), {'winner': {'name': 't', 'preset': preset}})
        ae('PASS', _f0(self.ctx, hardware=self.hardware)['status'])
        wjson(_1('modops-c1.json'), {'winner': None})
        _0(self.hardware, preset={})
        at('iShadowMapResolution = 4096' in (self.ctx.profile_dir / 'SkyrimPrefs.ini').read_text('utf-8')
            and sub2(_jl(self.cs.read_text('utf-8')), 'Upscaling', 'frameGenerationMode') == 1)

    def cs206(self, display, plugins='*Skyrim.esm\n*Azurite Weathers III.esp\n', trp=True):
        (data := rjson(self.cs))['Version'] = '2-0-6-0'
        wjson(self.cs, data, indent=1)
        wjson(self.pf('modops-hardware-report.json'), {'display': display})
        modops.write_text(self.pf('plugins.txt'), plugins)
        if trp:
            self.add_mod('TRP', {'TheosRenderPipeline.dll': b'fixture', 'TheosRenderPipeline.ini': '[FrameGeneration]\nEnabled=false\n'})

    def test_cs206_native_hdr10_weather_and_trp_deconflict(self):
        self.cs206(_jl('{"hdr_active":true,"peak_nits":1037.5,"sdr_white_nits":480.0}'))
        with pm('modops_hardware.read_autohdr', False), pm('modops_hardware.apply_os_optimization') as heal:
            self.th(self.hardware)
            cs = rjson(self.cs)
            _eq(_jl('{"dontShowHDRWarning":true,"enableHDR":true,"hdrAutoDetected":true,"hdrPaperWhite":480,"hdrPeakNits":1038,"hdrUIBrightness":1.0}'),
                _jt('[true,true,true]'), cs['HDR Display'], tuple((sub2(cs, 'Disable at Boot',
                k) for k in _jt('["Effects11","PhysicalSky","PostProcessing"]'))))
            ae(_jl('{"activePackId":"","baselinePackIds":["Theos Render Pipeline"],"defaultPacksSeen":["Default Physical Sky","Default Post Processing"]}'),
                cs['Presets'])
            ain('bUse64bitsHDRRenderTarget = 1', rtxt(self.pf('SkyrimPrefs.ini')))
            at(_jl('{"status":"PASS","differences":[]}') == _f0(self.ctx, hardware=self.hardware) and self.th(self.hardware)['snapshot'] is None)
            heal.assert_not_called()

    def test_cs206_sdr_monitor_without_weather_or_trp(self):
        self.cs206(_jl('{"hdr_active":false,"peak_nits":80.0}'), plugins='*Skyrim.esm\nAzurite Weathers III.esp\n', trp=False)
        self.th(self.hardware)
        at(_jt('[{"enableHDR":false},false,true]') == ((cs := rjson(self.cs))['HDR Display'], 'Presets' in cs, sub2(cs, 'Disable at Boot', 'Effects11'))
            and (not {'PhysicalSky', 'PostProcessing'} & set(cs['Disable at Boot'])) and ('PASS' == _f0(self.ctx, hardware=self.hardware)['status']))
        wjson(self.cs, dict(cs, Presets={'baselinePackIds': ['My Pack']}))
        self.add_mod('TRP', {'TheosRenderPipeline.dll': b'fixture'})
        ae(_jl('[["My Pack","Theos Render Pipeline"]]'), [c['new'] for c in self.th(self.hardware,
            dry_run=True)['changes'] if c['key'] == 'baselinePackIds'])
        wjson(self.cs, dict(cs, Version='1-9-1-0'))
        af([c for c in self.th(self.hardware, dry_run=True)['changes'] if c['section'] == 'HDR Display'])

    def test_cs206_autohdr_self_heal_only_on_apply(self):
        import modops_hardware as hw
        key = hw.AUTOHDR_KEY
        reg = {(exe := str(self.game / 'SkyrimSE.exe')).casefold(): 'SwapEffectUpgradeEnable=1;AutoHDREnable=1;'}
        read = lambda hive, k, n: reg.get(n.casefold()) if (hive, k) == ('HKCU', key) else None
        write = lambda hive, k, n, v: reg.__setitem__(n.casefold(), v) if (hive, k) == ('HKCU', key) else self.fail(f'host write {k}')
        self.cs206(_jl('{"hdr_active":true,"peak_nits":1000.0}'), trp=False)
        with pn(hw, '_reg_read', read), pn(hw, '_reg_write', write), po(hw, '_run') as run, po(hw, 'audit_os_optimization') as audit:
            self.th(self.hardware, dry_run=True)
            _f0(self.ctx, hardware=self.hardware)
            ain('AutoHDREnable=1', reg[exe.casefold()])
            self.th(self.hardware)
            ae('SwapEffectUpgradeEnable=1;AutoHDREnable=2096;', reg[exe.casefold()])
            run.assert_not_called()
            audit.assert_not_called()
            ae(_jt('[["auto_hdr"],["RESTORED"],"SwapEffectUpgradeEnable=1;AutoHDREnable=1;",[]]'),
                (plk(_jl((backups := list(self.ctx.profile_dir.glob('os-optimize-backup-*.json')))[0].read_text('utf-8'))['steps'], 'name'),
                plk(hw.restore_os_optimization(backups[0], reg_writer=write)['steps'], 'status'), reg[exe.casefold()],
                sub2(rjson(self.cs), 'Presets', 'baselinePackIds')))
        for disp, drop_cs in _jl('[[{"hdr_active":false},false],[{"hdr_active":true},true]]'):
            self.cs206(disp, trp=False)
            if drop_cs:
                self.cs.unlink()
            with po(hw, 'disable_skyrim_autohdr') as heal, po(hw, 'apply_os_optimization') as host:
                self.th(self.hardware)
                heal.assert_not_called()
                host.assert_not_called()

    def test_cs206_readback_passes_after_runtime_pack_append(self):
        self.cs206(_jl('{"hdr_active":true,"peak_nits":1000.0}'))
        with pm('modops_hardware.disable_skyrim_autohdr'):
            self.th(self.hardware)
        sub2((data := rjson(self.cs)), 'Presets', 'defaultPacksSeen').append('Theos Render Pipeline')
        wjson(self.cs, data, indent=1)
        ae(_jl('{"status":"PASS","differences":[]}'), _f0(self.ctx, hardware=self.hardware))
        data['Presets']['baselinePackIds'] = _jl('["My Pack","Default Physical Sky","Theos Render Pipeline"]')
        wjson(self.cs, data, indent=1)
        ae(_jl('[["My Pack","Theos Render Pipeline"]]'), [c['new'] for c in self.th(self.hardware,
            dry_run=True)['changes'] if c['key'] == 'baselinePackIds'])

    def test_hw_preset_vram_sets_shader_ceiling_on_any_display(self):
        rep = self.pf('modops-hardware-report.json')
        ae(('medium', True), (fallback := (lambda: (lambda p: gg(p, 'name fallback'))(modops_stability._hw_preset(self.ctx))))())
        for gib, want in _jl('[[24,"ultra"],[16,"ultra"],[12,"ultra-gi"],[8,"high"],[6,"medium"],[4,"low"]]'):
            wjson(rep, {'display': _jl('{"width":1920,"height":1080}'), 'gpu': {'vram_bytes': gib * 2 ** 30}, 'recommendations': {'texture_tier': '1K'}})
            ae(want, modops_stability._hw_preset(self.ctx).get('name'), gib)
        for tex, want in _jl('[["4K","ultra"],["2K","high"],["1K","low"]]'):
            wjson(rep, {'gpu': {'vram_bytes': None}, 'recommendations': {'texture_tier': tex}})
            ae(want, modops_stability._hw_preset(self.ctx).get('name'), tex)
        wjson(rep, _jl('{"gpu":{"vram_bytes":true},"recommendations":{}}'))
        ae(('medium', True), fallback())

    def test_weather_overhaul_match_is_anchored(self):
        for plugin, hit in _jl('[["alexander_wander.esp",false],["my_gnat.esp",false],["Azurite Weathers III.esp",true],["NAT-ENB.esp",true]]'):
            self.cs206({'hdr_active': False}, plugins=f'*Skyrim.esm\n*{plugin}\n', trp=False)
            ae(hit, 'PhysicalSky' in {r['key'] for f in self.th(self.hardware,
                dry_run=True)['files'] for r in f['settings'] if r['section'] == 'Disable at Boot'}, plugin)

    def test_bootstrap_first_run_optimizes_host_outside_test_runner(self):
        import modops_bootstrap as boot, modops_elevate as el, modops_hardware as hw
        from types import SimpleNamespace
        b = SimpleNamespace(project=modops.ROOT, profile='Fresh', settings={'mo2_root': str(self.base / 'FreshMO2'), 'game_root': str(self.game)})
        with po(hw, 'build_hardware_report', _jl('{"display":{"hdr_active":true},"recommendations":{"texture_tier":"2K"}}')) as build, po(hw,
            'apply_os_optimization', _jl('{"steps":[{},{}],"audit":{"summary":"2 CHANGE"}}')) as apply:
            ae(_jl('{"hardware":{"texture_tier":"2K"},"os_optimization":{"steps":2,"summary":"2 CHANGE"}}'), boot.NativeOps().optimize_host(b))
            _eq(Path(b.settings['mo2_root'], 'profiles/Fresh'), self.game, None, Path((hctx := build.call_args.args[0]).profile_dir), hctx.game,
                hctx.proxy_report)
            apply.assert_called_once_with(hctx, dry_run=False, fix_autohdr=True)
            build.side_effect = OSError('no DXGI')
            ae({'os_optimization': {'error': 'OSError: no DXGI'}}, boot.NativeOps().optimize_host(b))
        ops = boot.NativeOps()
        b = SimpleNamespace(project=modops.ROOT, settings=_jl('{"mo2_root":"m","game_root":"g","backup_dir":"b"}'), context=None, download=None,
            steam_dir=lambda: 's', wait=lambda status: None)
        with po(el, 'run', {'state': {}}), po(boot, 'ensure_dotnet'), po(ops, 'optimize_host', {'hardware': 1}) as opt:
            af('hardware' in ops.provision_host(b))
            with po(el, 'under_test_runner', False):
                ae(1, ops.provision_host(b)['hardware'])
            opt.assert_called_once_with(b)

    def test_c1_winner_refreshes_presets_but_keeps_measured_fg(self):
        stale = _jl('{"name":"ultra","cs":{"Upscaling":{"qualityMode":0,"frameGenerationMode":1}},"cs2":{"Grass Optimizations":{"FullDetailPixelSize":16.0}},'
            '"extra":7}')
        c1 = self.pf('modops-c1.json')
        for fgm, want in _jl('[[0,0],[1,1],[2,0]]'):
            wjson(c1, {'winner': {'preset': dict(stale, cs={'Upscaling': {'frameGenerationMode': fgm}})}})
            ae((4.0, 1, want, 7), (sub2((got := modops_stability.c1_winner_preset(self.ctx)), 'cs2', 'Grass Optimizations')['FullDetailPixelSize'],
                sub2(got, 'cs2', 'Hair Specular')['EnableSelfShadow'], sub2(got, 'cs', 'Upscaling')['frameGenerationMode'], got['extra']), fgm)
        wjson(c1, {'winner': {'preset': dict(stale, name='gone')}})
        ae(dict(stale, name='gone'), modops_stability.c1_winner_preset(self.ctx))

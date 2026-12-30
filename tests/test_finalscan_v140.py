import contextlib, io, json, lzma, struct, tempfile, types, unittest, zlib
from pathlib import Path
from unittest import TestCase as TC, mock
from fixture import FakeMO2, ROOT, modops, pm, pn, po, put, rjson, wjson, md, ae, af, at, ain
import modops_closure as closure, modops_finalscan as fs, modops_model_translate as mt, modops_translate as tr, test_smoke_translate as _t
_jl, _sp, _NS, _td = json.loads, struct.pack, types.SimpleNamespace, tempfile.TemporaryDirectory
_P = _NS(profile='P')

def _at(d, p):
    for k in p.split('.'):
        d = d[int(k)] if isinstance(d, (list, tuple)) else k[:-1] in d if k.endswith('!') else d.get(k[:-1]) if k.endswith('?') else d[k]
    return d

def _pk(d, ks):
    return [_at(d, k) for k in ks.split()]

def _ck(d, ks, exp):
    ae(_jl(exp) if isinstance(exp, str) else list(exp), _pk(d, ks))

def tag(code, body, long=False):
    return _sp('<HI', code << 6 | 63, len(body)) + body if long or len(body) >= 63 else _sp('<H', code << 6 | len(body)) + body

def define_font(codes, code=75, wide_offsets=False, name='F'):
    n, w = len(codes), 4 if wide_offsets else 2
    flags = (4 if code == 75 else 0) | (8 if wide_offsets else 0)
    table = _sp(f"<{n + 1}{('I' if wide_offsets else 'H')}", *[0] * n + [w * (n + 1)])
    return tag(code, _sp('<HBBB', 1, flags, 0, len(name)) + name.encode() + _sp('<H', n) + table
        + _sp(f"<{n}{('H' if code == 75 else 'B')}", *map(ord, codes)), long=True)

def swf(sig, *tags):
    rest = bytes([15 << 3]) + bytes(8) + _sp('<HH', 6144, 1) + b''.join(tags) + tag(0, b'')
    head = sig + bytes([10]) + _sp('<I', 8 + len(rest))
    if sig == b'CWS':
        return head + zlib.compress(rest)
    if sig == b'ZWS':
        alone = lzma.compress(rest, format=lzma.FORMAT_ALONE)
        return head + _sp('<I', len(alone) - 13) + alone[:5] + alone[13:]
    return head + rest

def ttf(pid=3, eid=1, include_f12=True, starts=(65, 65535), ends=(67, 65535), base=0):
    f4 = _sp('>7H', 4, 32, 0, 4, 4, 1, 0) + _sp('>2H', *ends) + b'\x00\x00' + _sp('>2H', *starts) + _sp('>2h2H', -64, 1, 0, 0)
    if include_f12:
        f12 = _sp('>HHIII', 12, 0, 28, 0, 1) + _sp('>3I', 131072, 131073, 5)
        cmap = _sp('>HH', 0, 2) + _sp('>HHI', pid, eid, 20) + _sp('>HHI', 3, 10, 20 + len(f4)) + f4 + f12
    else:
        cmap = _sp('>HH', 0, 1) + _sp('>HHI', pid, eid, 12) + f4
    return _sp('>IHHHH', 65536, 1, 16, 0, 0) + b'cmap' + _sp('>III', 0, base + 28, len(cmap)) + cmap

_swf = lambda chars, sig=b'FWS': swf(sig, define_font(chars))
_ttc = lambda s, e, n=1: b'ttcf' + _sp('>HHI', 1, 0, n) + _sp('>I', 16) + ttf(include_f12=False, starts=s, ends=e, base=16)
_u16 = lambda s: b'\xff\xfe' + s.encode('utf-16-le')
_pb = lambda *gs: _t.plugin_bytes([_t.group(k, r) for k, r in gs])
_off = lambda entries, amb=None: {'entries': entries, 'ambiguous': amb or {}, 'lowercase_words': [], 'case_counts': {}}
_sc = lambda parsed=(), winners=None: _NS(gaps=[], parsed=list(parsed), fill_record_winners={}, winners=winners or {}, providers={}, strings=None)
_p1 = lambda name, texts, mod=None: [{'name': name, 'mod': mod or name.split('.')[0], 'path': name,
    'record': {'texts': texts, 'records': sorted({t[:2] for t in texts})}}]
_ctx_p = lambda p: _NS(mo2=p / 'mo2', game=p / 'game', profile='P', profile_dir=p / 'mo2/profiles/P')
unify = lambda t, surface='plugin', include_owner=True: t.replace('台', '臺').replace('点', '點')

def patched():
    stack, calls = contextlib.ExitStack(), []
    stack.enter_context(mock.patch.object(tr, 'is_mojibake_text', lambda t: 'Ã' in t, create=True))
    stack.enter_context(mock.patch.object(tr, 'taiwan_unify',
        lambda t, surface='plugin', include_owner=True, **_: calls.append((t, surface, include_owner)) or unify(t), create=True))
    return (stack, calls)

def _vp(ctx, *a, **k):
    stack, calls = patched()
    with stack:
        return (fs.verify_final_winners(ctx, *a, **k), calls)

class FontExtractTests(TC):

    def test_swf_fws_cws_zws_and_ttf_cmap(self):
        tags = (define_font('龍劍'), define_font('書', wide_offsets=True), define_font('AB', code=48))
        for sig in (b'FWS', b'CWS', b'ZWS'):
            ae(set('龍劍書AB'), fs._swf_glyphs(swf(sig, *tags)), sig)
        self.assertRaises(ValueError, fs._swf_glyphs, b'GIF89a')
        two = (define_font('龍劍'), tag(1, b'\x00' * 16), define_font('書'))
        for sig in (b'FWS', b'CWS', b'ZWS'):
            for k in range(1, len((blob := swf(sig, *two)))):
                try:
                    got = fs._swf_glyphs(blob[:k])
                except (ValueError, struct.error, zlib.error, lzma.LZMAError):
                    continue
                ae((b'ZWS', set('龍劍書')), (sig, got), (sig, k))
        hdr = _sp('<HBBB', 1, 4, 0, 1) + b'F'
        self.assertRaises(ValueError, fs._swf_glyphs, swf(b'FWS', tag(75, hdr + _sp('<HHH', 1, 0, 6)), tag(1, _sp('<H', ord('龍')))))
        self.assertRaises(ValueError, fs._swf_glyphs, swf(b'FWS', tag(75, hdr + _sp('<HHH', 1, 0, 0) + b'\x00\x00')))
        ae(({'A', 'B', 'C', chr(131072), chr(131073)}, {'A', 'B', 'C'}, set(), {'龍'}),
           (fs._ttf_glyphs(ttf()), fs._ttf_glyphs(ttf(pid=0, eid=3, include_f12=False)),
            fs._ttf_glyphs(ttf(pid=3, eid=4, include_f12=False, starts=(42048, 65535), ends=(42049, 65535))),
            fs._ttf_glyphs(_ttc((40845, 65535), (40845, 65535)))))

class FinalScanGateTests(FakeMO2, TC):
    mod = _t.GapSmoke.mod
    profile = _t.GapSmoke.profile
    rec = staticmethod(lambda kind, fid, **t: _t.record(kind, fid, [_t.sub('EDID', _t.z('Id' + format(fid, 'X')))]
        + [_t.sub(k, _t.z(v)) for k, v in t.items()]))

    def test_profile_fonts_route_book_text_and_fail_on_missing_glyphs(self):
        self.mod('Base', {'A.esp': _pb(('WEAP', self.rec('WEAP', 2048, FULL='龍劍')), ('BOOK', self.rec('BOOK', 2049, DESC='書'))),
            'Interface/Translations/Foo_english.txt': _u16('$A\t台\r\n')})
        self.profile(['Base'], ['A.esp'])
        at(fs.extract_profile_font_glyphs(tr.scan_profile(self.ctx)) is None)
        self.mod('Fonts', {'Interface/fontconfig.txt': 'fontlib "Interface\\fonts_en.swf"\nfontlib "Interface\\CJK.swf"\nfontlib "Interface\\X_SkyrimBooks_Y.swf"\n',
            'Interface/CJK.swf': _swf('龍臺台', b'CWS'), 'Interface/X_SkyrimBooks_Y.swf': _swf('書')})
        self.profile(['Fonts', 'Base'], ['A.esp'])
        ae([set('龍臺台'), {'書'}, set(), set('龍臺台書')],
           _pk(fs.extract_profile_font_glyphs(tr.scan_profile(self.ctx)), 'ui book handwritten all'))
        rep, calls = _vp(self.ctx)
        _ck(rep, 'ok counts.missing_glyphs counts.mojibake_left counts.taiwan_unify_left missing_glyph_samples',
            '[false,1,0,1,[{"where":"A.esp a.esp:000800 WEAP.FULL","missing":"劍"}]]')
        at('CHT_GLYPH_MISSING: 1 glyphs: 劍' in rep['gate_problems'] and ('台', 'vmad', True) in calls and ('書', 'plugin', True) in calls)

    def test_handwritten_book_uses_handwritten_font_not_book_union(self):
        self.mod('Base', {'A.esp': _pb(('BOOK', self.rec('BOOK', 2049, DESC='<font face="$HandwrittenFont">龍</font>')),
            ('BOOK', self.rec('BOOK', 2050, DESC='<font face="$HandwrittenFont">劍</font>')))})
        self.mod('Fonts', {'Interface/fontconfig.txt': 'fontlib "Interface\\UI.swf"\nfontlib "Interface\\SkyrimBooks.swf"\nfontlib "Interface\\Handwritten_Font.swf"\n',
            'Interface/UI.swf': _swf('劍'), 'Interface/SkyrimBooks.swf': _swf('龍劍'), 'Interface/Handwritten_Font.swf': _swf('龍')})
        self.profile(['Fonts', 'Base'], ['A.esp'])
        _ck(_vp(self.ctx)[0], 'counts.missing_glyphs gate_problems missing_glyph_samples',
            '[1,["CHT_GLYPH_MISSING: 1 glyphs: 劍"],[{"where":"A.esp a.esp:000802 BOOK.DESC","missing":"劍"}]]')

    def test_unified_fontlib_falls_back_book_to_ui_and_declared_missing_fails_closed(self):
        self.mod('Base', {'A.esp': _pb(('BOOK', self.rec('BOOK', 2049, FULL='書名', DESC='書本內容')))})
        self.mod('Unified', {'Interface/fontconfig.txt': 'fontlib "Interface\\fonts_cht.swf"\nmap "$SkyrimBooks" = "CHTFont" Normal\n',
            'Interface/fonts_cht.swf': _swf('書名內容本')})
        self.profile(['Unified', 'Base'], ['A.esp'])
        ae(set('書名內容本'), fs.extract_profile_font_glyphs(tr.scan_profile(self.ctx))['book'])
        _ck(_vp(self.ctx)[0], 'ok counts.missing_glyphs', '[true,0]')
        self.mod('Base', {'A.esp': _pb(('BOOK', self.rec('BOOK', 2050, FULL='書名', DESC='龍')))})
        _ck(_vp(self.ctx)[0], 'ok counts.missing_glyphs', '[false,1]')
        self.mod('Unified', {'Interface/fontconfig.txt': 'fontlib "Interface\\fonts_cht.swf"\nfontlib "Interface\\SkyrimBooks_Missing.swf"\n'})
        ae(set(), fs.extract_profile_font_glyphs(tr.scan_profile(self.ctx))['book'])
        _ck(_vp(self.ctx)[0], 'ok counts.missing_glyphs gate_problems', '[false,1,["CHT_GLYPH_MISSING: 1 glyphs: 龍"]]')
        self.mod('Base', {'A.esp': _pb(('BOOK', self.rec('BOOK', 2051, FULL='書名', DESC='<font face="$HandwrittenFont">龍</font>')))})
        self.mod('Unified', {'Interface/fontconfig.txt': 'fontlib "Interface\\fonts_cht.swf"\nfontlib "Interface\\SkyrimBooks_Ok.swf"\nfontlib "Interface\\Handwritten_Missing.swf"\n',
            'Interface/SkyrimBooks_Ok.swf': _swf('龍')})
        _ck(_vp(self.ctx)[0], 'ok counts.missing_glyphs gate_problems', '[false,1,["CHT_GLYPH_MISSING: 1 glyphs: 龍"]]')
        with self.assertRaisesRegex(ValueError, 'Interface\\\\Handwritten_Missing\\.swf: unreadable font SWF \\(ValueError\\)'):
            self.mod('Unified', {'Interface/Handwritten_Missing.swf': b'FWSbad'})
            fs.extract_profile_font_glyphs(tr.scan_profile(self.ctx))

    def test_mojibake_and_taiwan_drift_fail_closed_with_allowlist(self):
        sc = _sc(_p1('X.esp', [('Skyrim.esm', i, 'WEAP', 'FULL', 0, t.encode('utf-8')) for i, t in enumerate(('鐵劍', 'Ã©x', '台灣', '点'))]))
        with _td() as tmp:
            allow = wjson(Path(tmp) / 'allow.json', _jl('{"entries":[{"plugin":"X.esp","text":"台灣","reason":"place name"}]}'))
            stack, _ = patched()
            with stack:
                got = fs.verify_final_winners(_P, scan=sc, allowlist_path=Path(tmp) / 'missing.json')
                allowed = fs.verify_final_winners(_P, scan=sc, allowlist_path=allow)
        _ck(got, 'counts.mojibake_left counts.taiwan_unify_left counts.missing_glyphs gate_problems',
            '[1,1,0,["SIMPLIFIED_LEFT: 1 winning strings leak","MOJIBAKE_LEFT: 1 corrupted/mojibake strings left","TAIWAN_TERM_DRIFT: 1 non-unified strings left"]]')
        ae([('X.esp Skyrim.esm:000002 WEAP.FULL', '台灣')], got['taiwan_unify_samples'])
        _ck(allowed, 'counts.taiwan_unify_left gate_problems',
            '[0,["SIMPLIFIED_LEFT: 1 winning strings leak","MOJIBAKE_LEFT: 1 corrupted/mojibake strings left"]]')

    def test_real_allowlist_matches_vigilant_fill_winner_without_plugin_pin(self):
        entries, problems = fs.load_allowlist()
        ae([], problems)
        at(fs._allowed(_jl((
            '{"plugin":"ModOps - CHT Fill - Vigilant.esp","formid":"vigilant.esm:51C040","record":"MESG","subrecord":"ITXT","text":"????"}'
        )), entries) is not None)
        sc = _sc(_p1('ModOps - CHT Fill - Vigilant.esp', [('vigilant.esm', 5357632, 'MESG', 'ITXT', 0, b'????')], 'ModOps - CHT Fill'))
        _ck(fs.verify_final_winners(_P, scan=sc), 'ok counts.mojibake_left counts.allowlist_problems', '[true,0,0]')

    def test_vmad_allowlist_book_cnam_and_mixed_handwritten_segments(self):
        b_ok = _pb(('BOOK', self.rec('BOOK', 2049, CNAM='劍', DESC='<font face="$HandwrittenFont"><font size="18">龍</font>虎</font>劍')))
        b_bad = _pb(('BOOK', self.rec('BOOK', 2050, CNAM='虎', DESC='龍<font face="$HandwrittenFont">虎</font>劍')),
            ('QUST', _t.record('QUST', 2051, [_t.sub('EDID', _t.z('Q1')), _t.sub('VMAD', b'xx')])))
        self.mod('Base', {'B.esp': b_ok})
        self.mod('Fonts', {'Interface/fontconfig.txt': 'fontlib "Interface\\UI.swf"\nfontlib "Interface\\SkyrimBooks.swf"\nfontlib "Interface\\Handwritten.swf"\n',
            'Interface/UI.swf': _swf('劍'), 'Interface/SkyrimBooks.swf': _swf('劍'), 'Interface/Handwritten.swf': _swf('龍虎')})
        self.profile(['Fonts', 'Base'], ['B.esp'])
        _ck(_vp(self.ctx)[0], 'ok counts.missing_glyphs', '[true,0]')
        sc = _sc(_p1('Q.esp', [('Q.esp', 2051, 'QUST', 'VMAD', 0, b'\xe5\x8f\xb0\xe7\x81\xa3'),
            ('Q.esp', 2050, 'BOOK', 'CNAM', 0, '虎'.encode('utf-8')),
            ('Q.esp', 2050, 'BOOK', 'DESC', 0, '龍<font face="$HandwrittenFont">虎</font>劍'.encode('utf-8'))]))
        with _td() as tmp:
            allow = wjson(Path(tmp) / 'allow.json',
                _jl('{"entries":[{"surface":"vmad","record":"QUST","subrecord":"VMAD","text":"台灣","reason":"ok"}]}'))
            with mock.patch.object(tr, 'taiwan_unify', lambda t, surface='plugin', include_owner=True, **_: unify(t), create=True), \
                 mock.patch.object(tr, 'is_mojibake_text', lambda t: False, create=True):
                rep = fs.verify_final_winners(_P, scan=sc, allowlist_path=allow, glyphs=None)
        self.mod('Bad', {'B.esp': b_bad})
        self.profile(['Fonts', 'Bad'], ['B.esp'])
        _ck(rep, 'counts.taiwan_unify_left counts.allowlist_problems', '[0,0]')
        _ck(_vp(self.ctx)[0], 'counts.missing_glyphs missing_glyph_samples',
            '[2,[{"where":"B.esp b.esp:000802 BOOK.CNAM","missing":"虎"},{"where":"B.esp b.esp:000802 BOOK.DESC","missing":"龍"}]]')

    def test_boundary_cascade_and_compound_protections_pass_final_scan_without_mocks(self):
        self.mod('Demo', {'Interface/Translations/Demo_english.txt': _u16('$A\t計算魔力消耗\r\n$B\t酸黃油\r\n$C\t三文魚幹\r\n$D\t計算法術傷害\r\n')})
        self.profile(['Demo'], [])
        res = tr.build_cht_fill(self.ctx, {}, self.base / 'demo_fill' / tr.FILL_NAME)
        self.mod(tr.FILL_MOD, {r['relative']: Path(r['path']).read_bytes() for r in res['resource_files']})
        self.profile([tr.FILL_MOD, 'Demo'], [])
        ae(_jl('{"$a":"計算法力消耗","$b":"酸奶油","$c":"鮭魚乾","$d":"計算法術傷害"}'), tr.parse_translation_txt(Path(res['resource_files'][0]['path'])))
        _ck(fs.verify_final_winners(self.ctx, glyphs=None), 'ok counts.taiwan_unify_left gate_problems', '[true,0,[]]')

    def test_fill_mod_overwritten_txt_and_mcm_attribute_to_source_mod_for_allowlist(self):
        self.mod('DemoMod', {'Demo.esp': _pb(('ACTI', self.rec('ACTI', 2048, FULL='???', RNAM='Activate'))),
            'Interface/Translations/Demo_english.txt': _u16('$A\tOne\r\n$B\t???\r\n'),
            'MCM/Config/Demo/config.json': '{"pages":[{"content":[{"text":"One"},{"text":"???"}]}]}'.encode('utf-8')})
        self.profile(['DemoMod'], ['Demo.esp'])
        wjson(self.pf('modops-translate-dictionary.json'), _jl('{"entries":{"One":"一","Activate":"啟動"}}'), ensure_ascii=False)
        res = tr.build_cht_fill(self.ctx, {'One': '一', 'Activate': '啟動'}, self.base / 'src_attr_fill' / tr.FILL_NAME)
        self.mod(tr.FILL_MOD, {Path(f['path']).name: Path(f['path']).read_bytes() for f in res['files']}
            | {r['relative']: Path(r['path']).read_bytes() for r in res['resource_files']})
        self.profile([tr.FILL_MOD, 'DemoMod'], ['Demo.esp', *(Path(f['path']).name for f in res['files'])])
        allow = wjson(self.base / 'allow_src_mod.json', _jl((
            '{"entries":[{"mod":"DemoMod","text":"???","reason":"intentional placeholder"},'
            '{"mod":"DemoMod","plugin":"Demo.esp","record":"ACTI","subrecord":"FULL","text":"???","reason":"mystery"}]}'
        )))
        _ck(fs.verify_final_winners(self.ctx, allowlist_path=self.base / 'missing_allow.json', glyphs=None), 'ok counts.mojibake_left', '[false,3]')
        _ck(fs.verify_final_winners(self.ctx, allowlist_path=allow, glyphs=None),
            'ok counts.mojibake_left counts.english_left counts.allowlist_problems', '[true,0,0,0]')

class ClosureAndReportTests(TC):

    def test_closure_rejects_mojibake_and_unification_drift(self):
        r = closure.Rules.__new__(closure.Rules)
        r.owner, r.exact, r.index, r.whole_text_only, r.taiwan, r.ambiguous, r.lowercase, r.ambiguous_keys = (
            (), {'Taiwan': '台'}, {}, set(), (), {}, (), set())
        r.terms, r.names, r._by_word, r._ordinary, r._phrases = {}, {}, {}, set(), {}
        r.mt = _NS(check_answer=lambda *a, **k: None)
        stack, calls = patched()
        with stack:
            ae(('mojibake or corrupted characters', 'non-unified Taiwan terminology or glyph'),
               (r.problem({'en': 'Iron'}, 'Ã©'), r.problem({'en': 'Isle', 'surface': 'mcm_config'}, '台島島')))
            at(r.problem({'en': 'Taiwan', 'class': 'EN'}, '台') is None)
        ae(([('台島島', 'vmad', False)], ('裂谷',)), (calls, closure.ALT_FORMS['The Rift']))
        ae('高麗菜', next(o['choose'] for o in rjson(ROOT / 'config/cht-glossary-overrides.json')['overrides'] if o['english'] == 'Cabbage'))

    def test_closure_accepts_unified_protected_compounds_and_rejects_mainland_terms(self):
        cl_rules = closure.Rules()
        for en, surf, zh, exp in _jl((
            '[["Map Marker","plugin_text","地圖標記",null],["Fuzzy Algorithm","mcm_config","模糊演算法",null],'
            '["Calculate Magicka Cost","mcm_config","計算法力消耗",null],["Sour Cream","plugin_text","酸奶油",null],'
            '["Map Icon","plugin_text","地圖圖標","mainland vocabulary: 圖標"],'
            '["Fresh Yogurt","plugin_text","新鮮酸奶","mainland vocabulary: 酸奶"],'
            '["Map Marker","plugin_text","地圖示記","non-unified Taiwan terminology or glyph"],'
            '["Greater Ward","plugin_text","高級結界術",null],["Greater Fear","plugin_text","高級威懼術","mainland vocabulary: 高級"]]'
        )):
            ae(exp, cl_rules.problem({'en': en, 'class': 'EN', 'surface': surf}, zh), (en, zh))
        ae({'map marker': ('Map Marker', '地圖標記'), 'sour cream': ('Sour Cream', '酸奶油')},
           dict(tr.glossary_index(_jl('{"Map Marker":"地圖標記","Sour Cream":"酸奶油","Map Icon":"地圖圖標"}'), mainland_terms=cl_rules.taiwan)))
        with _td() as tmp:
            cp = wjson(Path(tmp) / 'official.json', _off(_jl((
                '{"Map Marker":"地圖標記","Add Map Marker":"新增地圖標記","Show Map Marker":"顯示地圖標記","Hide Map Marker":"隱藏地圖標記",'
                '"Sour Cream":"酸奶油","Fresh Sour Cream":"新鮮酸奶油","Add Sour Cream":"加入酸奶油","Eat Sour Cream":"食用酸奶油"}'
            ))), ensure_ascii=False)
            at('map marker' in (cl_off := closure.Rules(official_cache=cp)).index and 'sour cream' in cl_off.index)
            find_mm = _jl('{"en":"Find Map Marker","class":"EN","surface":"plugin_text"}')
            ae(('glossary term not preserved: Map Marker', None), (cl_off.problem(find_mm, '尋找地圖位置'), cl_off.problem(find_mm, '尋找地圖標記')))
            base_dig = mt._rules_digest({}, {}, {}, {}, (), ())
            (doc := rjson(tr.TAIWAN_UNIFY_PATH))['protect'].append('臨時測試詞')
            with pn(tr, 'TAIWAN_UNIFY_PATH', wjson(Path(tmp) / 'unify.json', doc, ensure_ascii=False)):
                at(base_dig != mt._rules_digest({}, {}, {}, {}, (), ()))
        ae({'greater ward': ('Greater Ward', '高級結界術'), 'greater healing': ('Greater Healing', '高級治癒術'),
            'greater soul gem': ('Greater Soul Gem', '高級靈魂石')}, dict(tr.glossary_index(_jl((
            '{"Greater Ward":"高級結界術","Greater Healing":"高級治癒術","Greater Soul Gem":"高級靈魂石","Greater Fear":"高級威懼術"}'
        )), mainland_terms=cl_rules.taiwan)))
        at(mt.check_answer(_jl('{"en":"Greater Ward","terms":[]}'), '高級結界術', taiwan=mt._taiwan_terms(), exact='高級結界術') is None)
        ae(['mojibake or corrupted characters'] * 2, [mt.check_answer({'en': en, 'terms': []}, zh)
            for en, zh in _jl('[["Iron Sword","鐵劍\\ufffd"],["Boethiah\'s Pillow Book","Boethiah抯 Pillow Book"]]')])
        with _td() as tmp2:
            off_cab = _jl('{"Cabbage":"捲心菜","Cabbage Soup":"捲心菜湯","Hot Cabbage Soup":"熱捲心菜湯","Eat Cabbage Soup":"吃捲心菜湯","Buy Cabbage Soup":"買捲心菜湯"}')
            cp_cab = wjson(Path(tmp2) / 'off_cab.json', _off(off_cab), ensure_ascii=False)
            auth = mt._authority_tables(off_cab, {}, {'Cabbage': '高麗菜'}, {})
            ae(('高麗菜', '高麗菜湯'), (auth['Cabbage'], auth['Cabbage Soup']))
            cab_i = _jl('{"en":"Cabbage","terms":[]}')
            ae((None, 'authoritative official/hand term differs'),
               (mt.check_answer(cab_i, '高麗菜', exact='高麗菜'), mt.check_answer(cab_i, '捲心菜', exact='高麗菜')))
            cl_cab = closure.Rules(official_cache=cp_cab)
            ae((None, 'authoritative official/hand term differs: use 高麗菜', 'glossary term not preserved: Cabbage Soup', '魔族'),
               (cl_cab.problem(_jl('{"en":"Eat Cabbage Soup.","class":"EN","surface":"plugin_text"}'), '喝高麗菜湯。'),
                cl_cab.problem(_jl('{"en":"Cabbage","class":"EN","surface":"plugin_text"}'), '捲心菜'),
                cl_cab.problem(_jl('{"en":"Order Cabbage Soup.","class":"EN","surface":"plugin_text"}'), '點一碗蔬菜湯。'),
                mt._authority_tables({'Daedra': '魔族'}, {}, {}, {'Plain': '魔族'})['Plain']))
        for en, zh in _jl('[["Iron Sword","鐵劍\\ufffd"],["Iron Sword","鉄の剣"],["以后","從此"],["鼠标","鼠標"]]'):
            at((r := mt.check_answer({'en': en, 'terms': []}, zh)) is not None and mt._is_validation_rejection(r), r)
        for zh in ('鐵劍\ufffd', '鉄の剣'):
            at((r := tr.batch_problems('Iron Sword', zh)) is not None and mt._is_validation_rejection(r), r)
        with _td() as tmp3:
            gp3 = Path(tmp3)
            cp3 = wjson(gp3 / 'amb.json', _jl((
                '{"entries":{"Whiterun Bread":"白漫麵包","Bake Whiterun Bread":"烤白漫麵包","Eat Whiterun Bread":"吃白漫麵包",'
                '"Sell Whiterun Bread":"賣白漫麵包"},"ambiguous":{"Whiterun":{"雪漫":2,"白漫":3},"Snowdrift City":{"雪漫城":2,"冰城":3},'
                '"Frost Hold":{"雪漫堡":2,"白漫堡":3}},"lowercase_words":[],"case_counts":{}}'
            )), ensure_ascii=False)
            at((rc3 := closure.Rules(official_cache=cp3)).exact['Whiterun'] == '白漫' and 'whiterun' not in rc3.ambiguous_keys and 'whiterun' in rc3.index)
            ctx3 = _NS(mo2=gp3, game=gp3, profile='P', profile_dir=gp3)
            with po(mt, '_overrides', {}), po(tr, 'load_dictionary', {'Snowdrift City': '雪漫城'}), po(tr, 'harvest_dictionary', {'entries': {}}):
                pl3 = mt._queue_plan(ctx3, gp3, scan=_NS(gaps=[], refill_gaps=[], japanese_gaps=[], heal_gaps=[], parsed=[], cache={}),
                    official_loader=lambda *_: rjson(cp3))
            ae(('白漫城', '白漫堡'), (pl3['fixed']['Snowdrift City'], pl3['fixed'].get('Frost Hold')))
            at('snowdrift city' not in pl3['ambiguous_keys'] and 'frost hold' not in pl3['ambiguous_keys']
                and 'Frost Hold' not in {r['en'] for r in pl3['todo']} and 'Whiterun' not in pl3['ambiguous']
                and 'Frost Hold' not in pl3['ambiguous'] and 'Snowdrift City' in pl3['ambiguous']
                and not (set(pl3['official_entries']) & set(pl3['ambiguous'])))
            with _td() as tmp4:
                p4 = Path(tmp4)
                txt4 = put(p4 / 'M_english.txt', _u16('$KR\t한글 테스트\r\n'))
                cfg4 = put(p4 / 'config.json', '{"pages":[{"content":[{"text":"한국어"}]}]}')
                sc4 = _sc(winners={'interface/translations/m_english.txt': ('M', txt4), 'mcm/config/demo/config.json': ('M', cfg4)})
                _ck(fs.verify_final_winners(_P, scan=sc4, allowlist_path=p4 / 'none.json', glyphs=None),
                    'ok counts.korean_left gate_problems', '[false,2,["KOREAN_LEFT: 2 winning strings leak"]]')

    def test_ui_surface_glossary_terms_align_with_ui_taiwan_unify(self):
        with _td() as tmp:
            cp = wjson(Path(tmp) / 'off.json', _off(_jl((
                '{"Auto Save":"自動保存","Enable Auto Save":"啟用自動保存","Disable Auto Save":"停用自動保存","Toggle Auto Save":"切換自動保存"}'
            ))), ensure_ascii=False)
            tr._T6A.clear()
            try:
                ctx = _NS(profile_dir=Path(tmp), official_cache=cp)
                vmad_exact = _jl('{"text":"Auto Save","class":"EN","surface":"vmad","record":"QUST","subrecord":"VMAD","plugin":"M.esp"}')
                vmad_comp = {**vmad_exact, 'text': 'Auto Save Options'}
                plug_comp = {**vmad_comp, 'surface': 'plugin_text', 'record': 'MESG', 'subrecord': 'FULL'}
                at(tr._t6a_problem(ctx, vmad_exact, tr.taiwan_unify('自動保存', surface='vmad')) is None
                   and tr._t6a_problem(ctx, vmad_comp, '自動儲存選項') is None
                   and tr._t6a_problem(ctx, vmad_comp, '自動保存選項') is not None
                   and tr._t6a_problem(ctx, plug_comp, '自動保存選項') is None)
            finally:
                tr._T6A.clear()

    def _chk_chs(self, cl_rules, tw, amb, rows, expect_ok):
        for en, cht, surf in rows:
            where = 'QUST.VMAD M.esp' if surf == 'vmad' else 'WEAP.FULL M.esp'
            got1 = mt.check_answer({'en': en, 'terms': [], 'where': where, 'surface': surf}, cht, taiwan=tw, ambiguous=amb, surface=surf)
            got2 = cl_rules.problem({'en': en, 'class': 'CHS', 'surface': surf}, cht)
            (self.assertIsNone if expect_ok else self.assertIsNotNone)(got1, (en, cht, surf))
            (self.assertIsNone if expect_ok else self.assertIsNotNone)(got2, (en, cht, surf))
            if expect_ok:
                af(mt._learned_answer_is_stale(en, cht, [], book_sources=(), taiwan=tw, ambiguous=amb, lowercase_words=(), ambiguous_keys=()), (en, cht))

    def test_round15_chs_s2twp_taiwan_unify_alignment(self):
        cl_rules, tw, amb = closure.Rules(), mt._taiwan_terms(), mt._ambiguous_examples()
        self._chk_chs(cl_rules, tw, amb, _jl((
            '[["耐力药水","精力藥水","plugin_text"],["黄油面包","奶油麵包","plugin_text"],["指南针图标","羅盤圖示","plugin_text"],'
            '["界面布局","介面排版","vmad"],["界面布局","介面排版","plugin_text"],["重置默认配置","重設預設設定","vmad"],'
            '["高级配置","高階設定","vmad"],["高级配置","高階配置","plugin_text"],["魔族剑","魔族劍","plugin_text"],'
            '["魔族剑","魔神劍","plugin_text"],["压缩包","壓縮檔","plugin_text"]]'
        )), True)
        self._chk_chs(cl_rules, tw, amb, _jl((
            '[["耐力药水","耐力藥水","plugin_text"],["黄油面包","黃油麵包","plugin_text"],["指南针图标","指南針圖示","plugin_text"],'
            '["界面布局","介面佈局","vmad"],["高级配置","高階配置","vmad"],["压缩包","壓縮包","plugin_text"],'
            '["发型","發型","plugin_text"],["头发","頭發","plugin_text"]]'
        )), False)
        at(mt._learned_answer_is_stale('耐力药水', '耐力藥水', [], book_sources=(), taiwan=tw, ambiguous=amb, lowercase_words=(), ambiguous_keys=()))
        prompt = _jl(mt._batch_prompt(_jl((
            '[{"en":"耐力药水","class":"CHS","where":"ALCH.FULL M.esp"},{"en":"界面布局","class":"CHS","where":"QUST.VMAD M.esp"},'
            '{"en":"压缩包","class":"CHS","where":"MISC.FULL M.esp"}]'
        )), taiwan=tw))
        ae(['精力藥水', '介面排版', None], [it.get('s2twp_baseline') for it in prompt['items']])

    def test_round16_chs_blocked_bases_ui_terms_bsa_fonts_skse_tween_gmst_and_long_book(self):
        cl_rules, tw, amb = closure.Rules(), mt._taiwan_terms(), mt._ambiguous_examples()
        self._chk_chs(cl_rules, tw, amb, _jl('[["游戏佈局","遊戲排版","plugin_text"],["游戏中的闲置动作","遊戲中的待機動作","plugin_text"]]'), True)
        ae('ambiguous Simplified conversion differs: 游戏',
           mt.check_answer(_jl('{"en":"游戏中的闲置动作","terms":[],"where":"WEAP.FULL M.esp"}'), '玩耍中的待機動作', taiwan=tw, ambiguous=amb))
        ui_item = _jl('{"en":"Choose Button Scheme","where":"QUST.VMAD M.esp","surface":"vmad","terms":[["Button Scheme","按鈕配置"]]}')
        at(mt.check_answer(ui_item, '選擇按鈕設定', taiwan=tw, surface='vmad') is None
           and mt.check_answer(_jl('{"en":"Auto Save","where":"QUST.VMAD M.esp","surface":"vmad","terms":[]}'),
               '自動儲存', taiwan=tw, exact='自動保存', surface='vmad') is None
           and not mt._learned_answer_is_stale('Choose Button Scheme', '選擇按鈕設定', _jl('[["Button Scheme","按鈕配置"]]'),
               book_sources=(), taiwan=tw, ambiguous=amb, lowercase_words=(), ambiguous_keys=()))
        ae(_jl('[["Button Scheme","按鈕設定"]]'), _jl(mt._batch_prompt([{**ui_item, 'class': 'EN'}], taiwan=tw))['items'][0]['terms'])
        ae({'A ' * 2000}, mt._verified_long_book_sources(_NS(gaps=[], refill_gaps=[], heal_gaps=[{'record': 'BOOK', 'text': 'A ' * 2000}])))

    def test_round16_bsa_font_skse_tween_and_gmst_gates(self):
        with _td() as tmp:
            ctx = _ctx_p((p := Path(tmp)))
            m = lambda r, d: put(ctx.mo2 / 'mods' / r, d)
            m('BsaFont/BsaFont.bsa', _t.bsa_file({'interface/fontconfig.txt': b'fontlib "Interface\\bsa_ui.swf"\n', 'interface/bsa_ui.swf': _swf('龍劍', b'CWS')}))
            m('SkseBad/SKSE/Plugins/CommunityShaders/Translations/zh-tw.json', '{"k": "这是简体"}')
            m('SkseBad/Interface/tweenoptions/menu.json', '{"menuName": "設置"}')
            m('SkseBad/LocGMST.esp', _t.plugin_bytes([_t.group('GMST',
                _t.record('GMST', 2304, [_t.sub('EDID', _t.z('sLocalizedIcon')), _t.sub('DATA', _t.U32(1))]))], localized=True))
            m('SkseBad/Strings/LocGMST_english.strings', _t.strings_file([(1, '$asset.dds')]))
            put(ctx.profile_dir / 'modlist.txt', '+SkseBad\n+BsaFont\n')
            put(ctx.profile_dir / 'plugins.txt', '*LocGMST.esp\n')
            md(ctx.game / 'Data')
            ae(set('龍劍'), fs.extract_profile_font_glyphs((sc := tr.scan_profile(ctx)))['ui'])
            _ck(fs.verify_final_winners(ctx, scan=sc, allowlist_path=p / 'none.json'),
                'ok counts.simplified_left counts.taiwan_unify_left counts.raw_keys', '[false,1,1,0]')

    def test_round18_smf_and_community_shaders_font_gates_and_corrupt_fontconfig(self):
        with _td() as tmp:
            ctx = _ctx_p((p := Path(tmp)))
            m = lambda r, d: put(ctx.mo2 / 'mods' / r, d)
            vf = lambda: fs.verify_final_winners(ctx, allowlist_path=p / 'none.json')
            smf_ini, cs_cfg = 'SMF/SKSE/Plugins/SKSEMenuFramework.ini', 'CS/SKSE/Plugins/CommunityShaders/SettingsUser.json'
            cs_tr = 'CS/SKSE/Plugins/CommunityShaders/Translations/'
            m('UIFonts/Interface/fontconfig.txt', 'fontlib "Interface\\ui.swf"\n')
            m('UIFonts/Interface/ui.swf', _swf('龍啓用中文字型模組'))
            put(ctx.game / 'Data/Skyrim - Interface.bsa', _t.bsa_file({'interface/fonts_en.swf': _swf('AB'), 'interface/fonts_cn.swf': _swf('模組控制面板')}))
            m('SMF/SKSE/Plugins/fonts/fa.ttf', ttf(include_f12=False, starts=(61655, 65535), ends=(61655, 65535)))
            m(smf_ini, '[Fonts]\nPrimaryFont = Futura Condensed (EN)\nEnableChinese = false\n')
            m('SMF/SKSE/Plugins/SKSEMenuFrameworkStrings.json', '{"k": "模組 \uf0d7"}')
            m('CS/Interface/CommunityShaders/Fonts/latin.ttf', ttf(include_f12=False))
            m(cs_tr + 'en.json', '{"a": "漢字"}')
            m(cs_cfg, '{"General": {"Language": "en"}}')
            put(ctx.profile_dir / 'modlist.txt', '+SMF\n+CS\n+UIFonts\n')
            put(ctx.profile_dir / 'plugins.txt', '')
            _ck(vf(), 'ok counts.missing_glyphs', '[false,4]')
            m(cs_tr + 'en.json', '{"_meta": {"language": "English", "locale": "en"}, "a": "Active"}')
            m(cs_tr + 'zh_TW.json', '{"_meta": {"language": "繁體中文", "locale": "zh_TW"}, "a": "啟用"}')
            _ck(vf(), 'ok counts.missing_glyphs', '[false,4]')
            m(smf_ini, '[Fonts]\nPrimaryFont = Futura Condensed (CN) ; cn\nEnableChinese = true ; yes\n')
            m(cs_cfg, '{"General": {"Language": "zh_TW"}}')
            put((wf := p / 'win') / 'Fonts/msjh.ttc', _ttc((ord('啟'), ord('用')), (ord('啟'), ord('用'))))
            with mock.patch.dict('os.environ', {'WINDIR': str(wf)}):
                _ck(vf(), 'ok counts.missing_glyphs', '[false,2]')
                m(smf_ini, '[Fonts]\nPrimaryFont = Futura Condensed (CN)\nEnableChinese = true\n')
                m(cs_cfg, '{"General": {"Language": "zh_CN"}}')
                _ck(vf(), 'ok counts.missing_glyphs', '[false,2]')
                m(cs_cfg, '{"General": {"Language": "zh_TW"}}')
                fec = m('SMF/SKSE/Plugins/FollowerEquipControl/Localization/en.ini', '[S]\nk = 模組\n')
                _ck(vf(), 'ok counts.missing_glyphs counts.english_left', '[true,0,0]')
                put(fec, '[S]\nk = 龍\n')
                _ck(vf(), 'ok counts.missing_glyphs', '[false,1]')
            at(fs._cached_ttf(put(p / 'bad.ttc', b'ttcf' + _sp('>HHI', 1, 0, 4294967295) + _sp('>I', 16))) is None)
            tw = mt._taiwan_terms()
            ae((True, True), (mt._is_ui_item({'where': 'skse.value a.json'}), mt._is_ui_item({'where': 'tween.value b.json'})))
            ae(_jl('[[["Button Scheme","按鈕設定"]]]'), [it['terms'] for it in _jl(mt._batch_prompt(_jl((
                '[{"en":"Choose Button Scheme","where":"skse.value a.json","class":"EN","terms":[["Button Scheme","按鈕配置"]]}]'
            )), taiwan=tw))['items']])
            at(mt.check_answer(_jl('{"en":"Auto Save","where":"tween.value b.json","terms":[]}'), '自動儲存', taiwan=tw, exact='自動保存') is None)
            (ctx.mo2 / 'mods/UIFonts/Interface/fontconfig.txt').unlink()
            m('UIFonts/Bad.bsa', _t.bsa_file({'interface/fontconfig.txt': b'A' * 64}, compressed=True, version=104)[:-16] + b'\x00' * 16)
            with self.assertRaisesRegex(ValueError, 'interface/fontconfig.txt: unreadable'):
                fs.extract_profile_font_glyphs(tr.scan_profile(ctx))

    def test_final_english_report_prints_new_counts(self):
        with _td() as root, io.StringIO() as out:
            r = Path(root)
            ctx = _NS(profile_dir=r, mo2=r, ini=r, game=r, dry=False, profile='P', _go_report={})
            with pm('modops_finalscan.verify_final_winners', {'ok': False, 'counts': _jl((
                '{"english_left":0,"japanese_left":0,"raw_keys":0,"translation_file_problems":0,'
                '"mojibake_left":1,"taiwan_unify_left":2,"missing_glyphs":3}'
            ))}), contextlib.redirect_stdout(out):
                modops.final_english_report(ctx)
            ain('FAIL; english_left=0 japanese_left=0 raw_keys=0 translation_file_problems=0 mojibake_left=1 taiwan_unify_left=2 missing_glyphs=3',
                out.getvalue())

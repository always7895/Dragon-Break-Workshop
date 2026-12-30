from fixture import pn, po, put, rbytes, rjson, rtxt, wjson, md, ae, af, ain, at
import json, os, shutil, struct, tempfile, time, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
import test_smoke_translate as ts
from _helpers import U32, bsa_file, edid as _ed, full as _fu, group, plugin_bytes, raw_strings, record, sub, weaps, wstr, z
import modops, modops_finalscan as fs, modops_model_translate as mt, modops_translate as tr, modops_vfs_engine as vfs
from modops_shared import gv, mk, plk, plks, sub2

def _puts(b, m):
    for k, v in m.items():
        put(b / k, v)
_f0 = modops.sha256
_f1 = tr.CONFLICT_PATCH_MOD
_f2 = fs.verify_final_winners
_f3 = modops.CHT_FILL_RECEIPT
_f4 = tr.SOURCE_RECEIPT_NAME
_f5 = shutil.rmtree
_f6 = tr.repair_mojibake_text
_f7 = tr.parse_strings
_f8 = tr._is_corrupted_string
_f9 = tr.fill_skse_ui
_f10 = tr.repair_corrupted_strings
_f11 = tr.is_mojibake_text
_f12 = tr._repair_string
_f13 = tr._read_source_receipts
_f14 = shutil.copy2
_f15 = tr.is_translation_key
_f16 = tr._is_truncated_utf8
_f17 = tr.keep_source_reason
_f18 = tr._is_cyr
_f19 = tr._clean_repaired_text
_f20 = tr._vmad_rewrite
_f21 = mt.LEARNED_FILE
_f22 = shutil.copytree
_f23 = tr.cht_pipeline_inputs
_f24 = tr._gmst_text
_f25 = tr._raw_q_only
_f26 = tr._verified_owner_pair
_f27 = tr._raw_untrusted
_f28 = tr.SOURCE_RECEIPT_SCHEMA
_f29 = tr._scan_with_prior_fill
_f30 = tr.fill_mcm_config
_f31 = tr._decode_stats
_f32 = tr.batch_problems
_jd = json.dumps
_pk = struct.pack
_jl = json.loads

def _bx(s):

    def f(x):
        if isinstance(x, str):
            return x[2:].encode('latin-1') if x.startswith('\x01B') else x
        if isinstance(x, list):
            return tuple(map(f, x[1:])) if x and x[0] == '\x01T' else [*map(f, x)]
        return {k: f(v) for k, v in x.items()} if isinstance(x, dict) else x
    return f(_jl(s))

def _plg(s):
    d = _bx(s)

    def _g(x):
        if isinstance(x, bytes):
            return x
        if x[0] == 'G':
            return group(x[1], [*map(_g, x[2])], *x[3:])
        return record(x[0], x[1], [_ed(u[1]) if u[0] == 'E' else _fu(u[1]) if u[0] == 'F' else sub(u[1], z(u[2])) if u[0] == 'Z' else sub(u[0],
            u[1]) for u in x[2]], *x[3:])
    return plugin_bytes([*map(_g, d[0])], **d[1])

def _jt(s):
    return tuple(_jl(s))

def _eq(*a):
    ae(a[:(n := (len(a) // 2))], a[n:])
FM = tr.FILL_MOD
FN = tr.FILL_NAME
_dec = tr.decode_text
_rpt = tr.read_plugin_text
_sf = ts.strings_file
_ru = _f27

def _fn0(r):
    return Path(sub2(r, 'files', 0)['path']).name
_pt = time.process_time
_bcf = tr.build_cht_fill

def _sz(k, s):
    return sub(k, z(s))

def _ref(k, fid, e, f):
    return record(k, fid, [_ed(e), _fu(f)])

def _ef(k, e, f, m=None, loc=False, **kw):
    if m:
        kw['masters'] = [m] if isinstance(m, str) else m
    if loc:
        kw['localized'] = True
    return plugin_bytes([group(k, record(k, 2048, [_ed(e), _fu(f)]))], **kw)

def _p1(k, fid, subs, m=None, loc=False, **kw):
    if m:
        kw['masters'] = [m] if isinstance(m, str) else m
    if loc:
        kw['localized'] = True
    return plugin_bytes([group(k, record(k, fid, subs))], **kw)

def _pg(k, c, m=None, loc=False, **kw):
    if m:
        kw['masters'] = [m] if isinstance(m, str) else m
    if loc:
        kw['localized'] = True
    return plugin_bytes([group(k, c)], **kw)

def _pw(*r, **kw):
    return plugin_bytes([weaps(*r)], **kw)

def vmad(mod_name='My Mod', pages=('$General', '$KEY'), version=5, tail=b'\x02\x00FRAGMENT-TAIL\x00\x01'):
    props = [wstr('ModName') + b'\x02\x01' + wstr(mod_name), wstr('SomeInt') + b'\x03\x01' + _pk('<i', 7),
        wstr('Pages') + b'\x0c\x01' + _pk('<I', len(pages)) + b''.join((wstr(p) for p in pages)), wstr('Refs') + b'\x0b\x01' + _pk('<I', 1) + b'\x00' * 8,
        wstr('Flag') + b'\x05\x01\x01']
    return _pk('<hhH', version, 2, 1) + wstr('MyMCM') + b'\x00' + _pk('<H', len(props)) + b''.join(props) + tail

def mk_pex(strs):
    from _helpers import pex_bytes
    return pex_bytes(strs, tail=b'\x00\x00', meta=(b'', b'', b''), ver=_jt('[3,9,0,0]'))

def texts(path):
    return {(t[2], t[1], t[3], t[4]): tr.decode_text(t[5]) for t in tr.read_plugin_text(path)['texts'] if not isinstance(t[5], int)}

def _pfp(f):
    return Path(f['path'])

def _pfn(f):
    return Path(f['path']).name

def _ftx(f):
    return texts(Path(f['path']))

class PureEngine(unittest.TestCase):

    def test_decode_repair_and_classify(self):
        for raw, exp in _bx('["\\u0001T",["\\u0001T","\\u0001BBoethiah\x92s Pillow Book","Boethiah\'s Pillow Book"],["\\u0001T","\\u0001BYou\x92ll","You\'ll"],["\\u0'
            '001T","\\u0001BHmm\x85if Bal","Hmm...if Bal"],["\\u0001T","\\u0001BHe said \x93Wait\x85\x94","He said \\"Wait...\\""],["\\u0001T","\\u00'
            '01BÉpée","Épée"],["\\u0001T","\\u0001B«eÆU","前廳"],["\\u0001T","\\u0001B«eÁu","前臂"],["\\u0001T","\\u0001BQuest: «e","Quest: 前"],["\\u0001'
            'T","\\u0001BSkyrim´N","Skyrim就"],["\\u0001T","\\u0001BSkyrim»P","Skyrim與"],["\\u0001T","\\u0001Bexperiment´s outcome","experiment\'s out'
            'come"],["\\u0001T","\\u0001Bfiancé","fiancé"],["\\u0001T","\\u0001BÌîðîçíûé ïàóê","Морозный паук"],["\\u0001T","\\u0001Bfiancé\x92s","fi'
            'ancé\'s"],["\\u0001T","\\u0001BHe said \x93café\x94","He said \\"café\\""],["\\u0001T","\\u0001Bprotégé\x92s ring","protégé\'s ring"],["'
            '\\u0001T","\\u0001BHe said \x93Épée\x94","He said \\"Épée\\""],["\\u0001T","\\u0001BÅK¼C","鐵劍"],["\\u0001T","\\u0001Bé\x90µå\x8a\x8d\\u0'
            '000junk","鐵劍"],["\\u0001T","\\u0001Bï»¿é\x90µå\x8a\x8d","鐵劍"]]'):
            ae(exp, _dec(raw), raw)
        for bad, fixed in _jl('[["Boethiah抯 Pillow Book","Boethiah\'s Pillow Book"],["Hmm卛f","Hmm...if"],["flamb嶮!","flambéd!"],["experiment愀 outcome","experiment\'s o'
            'utcome"],["I抎 do it","I\'d do it"],["don抰","don\'t"],["O払rien","O\'Brien"],["Wait匢","Wait...I"]]'):
            ae((fixed, True), (_f6(bad), _f11(bad)), bad)
        for txt, moj in _jl('[["????????????",true],["？？？",true],["a�b",true],["Ìîðîçíûé ïàóê",true],["What??",false],["fiancé",false],["risqué",false],["flambée",fa'
            'lse],["café",false],["鐵劍",false],["NPC鐵劍",false],["Lv鐵",false],["NPC鐵",false],["DLC區",false],["Mod就",false],["SkyUI帽",false],["TrueHUD尋"'
            ',false],["Skyrim與",false],["RaceMenu儲",false],["",false]]'):
            ae(moj, _f11(txt), txt)
        for benign in _jl('["NPC鐵劍","DLC區","Mod就","SkyUI帽","TrueHUD尋","Skyrim與","RaceMenu儲"]'):
            ae(benign, _f6(benign), benign)
        for txt, cls, src in _jl('[["fiancé","EN","EN"],["risqué","EN","EN"],["flambée","EN","EN"],["Épée","OTHER","OTHER"],["Морозный паук","OTHER","EN"],["123 - 4","OTH'
            'ER","OTHER"],["鐵劍","CHT","CHT"],["Iron Sword","EN","EN"]]'):
            ae((cls, src), (tr.classify(txt), tr.classify_source(txt)), txt)

    def test_taiwan_unify_protect_scope_placeholders_and_idempotence(self):
        _eq('魔神的法力值與精力在天際，高級結界術，進階設定，演算法 算法 <Alias=魔族>·…—', '魔神與聖靈', '魔族與創世神', _jt('["這只是設置常規","這只是設定一般","介面地圖標記與非常規律"]'),
            _jt('["高級配置","進階設定","進階設定","進階設定"]'), _jt('["Plain ・ text",null,"[pagebreak]魔神<b 魔族> %s","這只在裡面"]'),
            (u := tr.taiwan_unify)('魔族的魔力值與耐力在天霜，高級結界術，高級設定，演算法 算法 <Alias=魔族>・⋯─\ufeff'), u('魔族與創世神'), u('魔族與創世神', include_owner=False),
            (u('這只是設置常規'), u('這只是設置常規', surface='vmad'), u('界麵地圖示記與非常規律')), (u('高級配置'), u('高級配置', surface='mcm_config'), u('高級配置', surface='vmad'),
            u('高級配置', surface='skse_ui')), (u('Plain ・ text'), u(None), u('[pagebreak]魔族<b 魔族> %s'), u('這只在裏面')))
        ae('modops.cht-taiwan-unify.v1', (rules := rjson(tr.TAIWAN_UNIFY_PATH))['schema'])
        for val in (*rules['owner_pairs'].values(), *rules['common_pairs'].values(), *rules['ui_only_pairs'].values(), *rules['protect']):
            for surf in ('plugin', 'mcm_config'):
                ae(u(val, surface=surf), u(u(val, surface=surf), surface=surf), val)
        _eq({'Daedra': '魔神'}, '魔族', '魔神', '凱恩之和平', _jt('["虎人","於地圖標示","發現羅納維德\\r\\n卷II","厚顏無恥！","亞歷山大·西蒙"]'), tr.usable_dictionary({'Daedra': '魔族'})[0],
            (_0 := tr._translation_for)('Daedra', {'Daedra': '魔族'}), _0('Daedra', {'Daedra': '魔族'}, 'plugin'),
            _0('Kyne抯 Peace', {"Kyne's Peace": '凱恩之和平'}, 'plugin'), (u('凱季特人'), u('於地圖標示'), u('發現羅納維德\r\n卷Ⅱ'), u('厚顏無恥\u200b！'), u('亞歷山大•西蒙')))
        for protected in _jl('["富有忍耐力","諾德人的外來神祇","適配護甲"]'):
            ae(protected, u(protected))
        ae(_jt('["版面配置","非均質過濾","魔神",null,null,null,"這是簡體測試","魔神"]'), (u('版面配置', surface='vmad'), u('非均質過濾', surface='vmad'), u('魔族外來神'),
            _0('我不想干涉別人的家事。', {}, 'localized_strings'), _0('皮製高級煉金護腕', {}, 'localized_strings'), _0('開啟所選項目', {}, 'skse_ui'), _0('這是简体測試', {}, 'plugin'),
            _0('魔族', {}, 'plugin')))
        for prose in _jl('["仰頭發出無言的勝利呼喊","明白發生什麼事","羅盤設定會另存為獨立的預設。","以奇異、肅穆的隊列被帶往"]'):
            ae(prose, u(prose))
        _eq('就緒佇列', _jt('["全螢幕","全螢幕模式","聖地鎮","聖地鎮","冬堡"]'), _jt('["星圖標誌","藍圖標示","地圖標籤","任務圖示"]'), '地圖標記', None, None, None, {}, {}, {}, '模糊算法', '模糊演算法',
            '按你們的算法', '計算法術傷害', '計算法力消耗', '酸奶油', '鮭魚乾', '晨風盔', '目前面', '梭默認為他也許', '大敵當前', '立方體端口', '操作連接埠', u('就緒隊列', surface='skse_ui'),
            (u('全屏幕'), u('全屏幕模式'), u('海爾根鎮'), u('赫爾根鎮'), u('冬駐堡')), (u('星圖標誌'), u('藍圖標示'), u('地圖標籤'), u('任務圖標')),
            tr.glossary_term_value('Map Marker', '地圖標記', mainland_terms=('圖標',)), tr.glossary_term_value('Map Icon', '地圖圖標', mainland_terms=('圖標',)),
            _0('铁�剑', {'Iron': '鐵'}, 'plugin'), _0('雪漫�城', {'Iron': '鐵'}, 'plugin'),
            tr.fill_strings(_sf(_bx('[["\\u0001T",1,"铁�剑"],["\\u0001T",2,"雪漫�城"]]')), 'strings', {'Iron': '鐵'})[1],
            tr.fill_translation_txt(b'\xff\xfe$\x00A\x00\t\x00\xc1\x94\xfd\xffQR\r\x00\n\x00$\x00B\x00\t\x00\xea\x96+o\xfd\xff\xceW\r\x00\n\x00',
            {'Iron': '鐵'})[1], _f30('{"pages":[{"content":[{"text":"铁�剑"},{"text":"雪漫�城"}]}]}'.encode(), {'Iron': '鐵'})[1], u('模糊算法'),
            u('模糊算法', surface='skse_ui'), u('按你們的算法'), u('計算法術傷害', surface='skse_ui'), u('計算魔力消耗', surface='skse_ui'), u('酸黃油'), u('三文魚幹'), u('塵風盔'),
            u('當前麵'), u('梭默認為他也許'), u('大敵當前'), u('立方體端口'), u('操作端口', surface='skse_ui'))
        for surf in ('plugin', 'skse_ui'):
            for txt in _jl('["計算魔力消耗","計算法術傷害","酸黃油","三文魚幹","塵風盔","當前麵","梭默認為他也許","大敵當前","操作端口"]'):
                ae((once := u(txt, surface=surf)), u(once, surface=surf), (surf, txt))

    def test_vmad_round_trip_and_safe_skips(self):
        tail = b'\x02\x00FRAGMENT-TAIL\x00\x01'
        payload = vmad(tail=tail)
        ae([b'My Mod'], [s[2] for s in tr._vmad_spans(payload)])
        new, count = _f20(payload, {0: '我的模組'})
        _eq(1, [b'\xe6\x88\x91\xe7\x9a\x84\xe6\xa8\xa1\xe7\xb5\x84'], True, payload, (payload, 0), (payload, 0), count, [s[2] for s in tr._vmad_spans(new)],
            new.endswith(tail), _f20(new, {0: 'My Mod'})[0], _f20(payload, {0: '$Bad'}), _f20(payload, {0: 'x' * 65536}))
        with_none = b'\x05\x00\x02\x00\x01\x00' + wstr('MyMCM') + b'\x00' + _pk('<H',
            len((props := [wstr('EmptyProp') + b'\x00\x01', wstr('ModName') + b'\x02\x01' + wstr('My Mod')]))) + b''.join(props) + tail
        ae([b'My Mod'], [s[2] for s in tr._vmad_texts(with_none)])
        rew, rcnt = _f20(with_none, {0: '我的模組'})
        _eq(1, [b'\xe6\x88\x91\xe7\x9a\x84\xe6\xa8\xa1\xe7\xb5\x84'], rcnt, [s[2] for s in tr._vmad_texts(rew)])
        v4 = vmad(version=4, tail=tail)
        ae([b'My Mod'], [s[2] for s in tr._vmad_spans(v4)])
        v4_rew, v4_cnt = _f20(v4, {0: '我的模組'})
        _eq(1, True, v4_cnt, v4_rew.endswith(tail))
        for broken in (vmad(version=3), payload[:20], payload.replace(b'\x05\x01\x01', b'\x07\x01\x01')):
            _eq([], (broken, 0), tr._vmad_texts(broken), _f20(broken, {0: 'x'}))

    def test_skse_ui_json_ini_bsa_pex_fonts_and_config(self):
        en_json = '{\n    "_meta": {\n        "language": "English"\n    },\n    "common.active": "Active",\n    "common.esc": "Say \\"hi\\"",\n    "cs.keep": "Unlisted"\n}\n'
        data, changed = _f9(en_json.encode(), 'skse/plugins/communityshaders/translations/en.json',
            _jl('{"Active":"啟用","English":"英文","Say \\"hi\\"":"說「嗨」"}'))
        _eq(_jl('{"Active":"啟用","Say \\"hi\\"":"說「嗨」"}'), 'English', '啟用', [ln for ln in en_json.splitlines() if 'Active' not in ln and 'hi' not in ln],
            changed, sub2(_jl((out := data.decode())), '_meta', 'language'), _jl(out)['common.active'],
            [ln for ln in out.splitlines() if '啟用' not in ln and '嗨' not in ln])
        data, changed = _f9('\ufeffsNoTravelPackMessage=You cannot fast travel without a travel pack. \r\nbEnableOnlyOnSurvivalEnabled=false\r\n; sNote=Travel pack r'
            'emoved.\r\n'.encode(), 'skse/plugins/journeyman.ini', _jl('{"You cannot fast travel without a travel pack.":"沒有旅行包無法快速旅行。","false":"否"}'))
        _eq('\ufeffsNoTravelPackMessage=沒有旅行包無法快速旅行。 \r\nbEnableOnlyOnSurvivalEnabled=false\r\n; sNote=Travel pack removed.\r\n', 1,
            'Name = [npc]的[ashpile]\n', data.decode(), len(changed), _f9(b"Name = [npc]'s [ashpile]\n", 'skse/plugins/po3_namethoseashpiles.ini',
            {})[0].decode())
        tweaks_out, tweaks_chg = _f9(b'[Tweaks]\nSit To Wait = True\nScreenshot Directory = Default\nSilent Sneak Power Attacks = False\nsSitToWaitMessage = You cannot wait wh'
            b'ile standing.\n', 'skse/plugins/po3_tweaks.ini', _jl('{"True":"是","Default":"預設","False":"否","You cannot wait while standing.":"站立時無法等待。"}'))
        _eq(b'[Tweaks]\nSit To Wait = True\nScreenshot Directory = Default\nSilent Sneak Power Attacks = False\nsSitToWaitMessage = ' + b'\xe7\xab\x99\xe7\xab\x8b\xe6\x99\x82\xe7\x84\xa1\xe6\xb3\x95\xe7\xad\x89\xe5\xbe\x85\xe3\x80\x82\n',
            {'You cannot wait while standing.': '站立時無法等待。'}, tweaks_out, tweaks_chg)
        cs_rel = 'skse/plugins/communityshaders/translations/en.json'
        for payload in (_jd(_jl('{"_meta":{"version":1},":":"Active","common.ok":"OK"}'), indent=2).encode(),
            b'{"version": 1, ":": "Active", "common.ok": "OK"}'):
            jdata, jchg = _f9(payload, cs_rel, _jl('{"Active":"啟用","OK":"確定"}'))
            _eq('啟用', '確定', _jl('{"Active":"啟用","OK":"確定"}'), _jl(jdata.decode())[':'], _jl(jdata.decode())['common.ok'], jchg)
        arr_out, arr_chg = _f9(_jd(_jl('{"arr":["a",":","Active"],"common.ok":"OK"}'), indent=2).encode(), cs_rel, _jl('{"Active":"啟用","OK":"確定"}'))
        _eq(_jl('["a",":","Active"]'), '確定', {'OK': '確定'}, (b'x=Active\n', {}), _jl(arr_out.decode())['arr'], _jl(arr_out.decode())['common.ok'], arr_chg,
            _f9(b'x=Active\n', 'skse/plugins/unlisted.ini', {'Active': '啟用'}))
        with tempfile.TemporaryDirectory() as tmp:
            put((arc := Path(tmp, 'Scripts.bsa')), bsa_file({'scripts/fec_mcm.pex': b'pex', 'scripts/other.pex': b'x',
                'strings/a_english.strings': _sf([(1, 'A')])}))
            _eq(['scripts/fec_mcm.pex', 'strings/a_english.strings'], 'fec_mcm', b'pex', sorted((found := tr._bsa_resources(arc))),
                found['scripts/fec_mcm.pex'].stem, found['scripts/fec_mcm.pex'].read_bytes())
        ain(('Photo Mode ', 'Interface/PhotoMode/fonts.ini', frozenset({'fonts'})), tr._CHT_FONT_TARGETS)
        ae({'fonts': tr._CHT_SKSE_FONT}, tr._patch_cht_font_ini(b'[Fonts]\nsFont = Arial.ttf\n', frozenset({'fonts'}))[1])
        at(isinstance(tr.PEX_NOTIFICATIONS['fec_mcm'], tuple) and len(tr.PEX_NOTIFICATIONS) == 52 and ('sfo_mcm' in tr.PEX_NOTIFICATIONS)
            and (tr.CE_TRANSLATIONS['heavyarmor'] == '重甲'))
        ae(_jl('{"TrueHUD":"真實HUD","FEC":"冰凍"}'), _f30(b'{"pages": [{"content": [{"text": "TrueHUD"}, {"text": "FEC"}, {"text": "Unknown_Id"}]}]}',
            _jl('{"TrueHUD":"真實HUD","FEC":"冰凍","Unknown_Id":"x"}'))[1])

    def test_localize_overwrite_ui_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            md((target := ((mo2 := Path(tmp)) / 'overwrite' / tr.MCM_UNLOCKED_JSON)).parent)
            put(target, (raw := _jd(_jl('{"X::A Matter of Time":{"Disabled":false,"Name":"A Matter of Time","Position":5},"Y::$KEY":{"Name":"$KEY"}}'),
                indent=4).encode()))
            put(target.parent / 'CompareEquipmentNG_translation.ini', 'HeavyArmor = Heavy\n')
            ae(2, tr.localize_overwrite_ui_files(mo2, (bak := Path(tmp, 'bak')), dictionary={'A Matter of Time': '時間問題'}))
            _eq('時間問題', '$KEY', raw, 0, 0, sub2((doc := rjson(target)), 'X::A Matter of Time', 'Name'), sub2(doc, 'Y::$KEY', 'Name'),
                (bak / (target.name + '.orig')).read_bytes(), tr.localize_overwrite_ui_files(mo2, bak, dictionary={'A Matter of Time': '時間問題'}),
                tr.localize_overwrite_ui_files(mo2 / 'absent'))

class ProfileEngine(ts._ProfileBase, unittest.TestCase):

    def srp(self):
        return self.fp(_f4)

    def lp(self):
        return self.pf(_f21)

    def rufo(self, scan=None, **kw):
        return self.assert_refused(self.vfw(scan), 'UNVERIFIED_FILL_OVERRIDE', **kw)

    def vfw(self, scan=None, **kw):
        return _f2(self.ctx, scan=scan, allowlist_path=self.base / 'none.json', glyphs=None, **kw)

    def fm1(self, k, v):
        return self.mod(FM, {k: v})

    def fm(self, d):
        return self.mod(FM, d)

    def fp(self, *p):
        return self.mp(FM, *p)

    def rst(self):
        return self.reset(overwrite=False)

    def ref(self, *p, **kw):
        return self.assert_refused(self.final(), *p, **kw)

    def setUp(self):
        super().setUp()
        import modops_owner_terms as _ot
        p = self.base / 'synth-owner-terms.json'
        wjson(p,
            {'schema': _ot.SCHEMA,
            'rules': _jl('[{"id":"aedra","trigger":"(?<![>A-Za-z])Aedra\\\\b","flags":"i","replace":[["創世神","聖靈"]],"accept":["伊德拉"],"scope":"s","reason":"r"},{"id'
            '":"aedric","trigger":"(?<![>A-Za-z])Aedric\\\\b","flags":"i","replace":[["創世神","聖靈"]],"accept":["伊德拉"],"scope":"s","reason":"r"},{"id":"'
            'daedra","trigger":"\\\\bDaedra\\\\b","flags":"i","replace":[["魔族","魔神"],["外來神","魔神"]],"accept":["魔侯","迪德拉"],"scope":"s","reason":"r"},{"'
            'id":"daedric","trigger":"\\\\bDaedric\\\\b","flags":"i","replace":[["魔族","魔神"]],"accept":["魔侯","迪德拉"],"scope":"s","reason":"r"}]')}, ensure_ascii=False)
        patcher = pn(_ot, 'DEFAULT_PATH', p)
        patcher.start()
        self.addCleanup(patcher.stop)

    def install(self, res, mods, plugins):
        for item in res['files']:
            self.fm1(Path(item['path']).name, rbytes(item['path']))
        for item in res['resource_files']:
            self.fm1(item['relative'], rbytes(item['path']))
        self.profile([FM, *mods], [*plugins, *(Path(i['path']).name for i in res['files'])])

    def fill(self, dictionary, name='out', mods=None, plugins=(), learn=False):
        if learn:
            self.learn(dictionary)
        res = tr.build_cht_fill(self.ctx, dictionary, self.base / name / FN)
        if mods is not None:
            self.install(res, mods, plugins)
        return res

    def _scan(self):
        return tr.scan_profile(self.ctx)

    def _gen(self):
        return modops.generate_cht_fill(self.ctx)

    def _drop_fill(self):
        _f5(self.fp(), ignore_errors=True)

    def _ok_dec(self, w, enc):
        ae((w, False), (_dec((b := w.encode(enc))), _f27(b, w)), w)

    def _ok_raw(self, exp, raw):
        ae(exp, _dec(raw), raw)

    def _ok_enc(self, s, enc):
        ae(s, _dec(s.encode(enc)), s)

    def _drop_ow(self):
        _f5(self.mo2 / 'overwrite', ignore_errors=True)

    def _ok_fin(self, ok=True):
        (self.assertTrue if ok else self.assertFalse)(self.final()['ok'])

    def _val_tgts(self):
        return tr._validated_installed_fill_targets(self._scan(), {})

    def _src_recs(self):
        return _f13(self._scan(), by_fill=False)

    def solo(self, name, files, plugins):
        self.mod(name, files)
        self.profile([name], plugins)

    def learn(self, entries):
        wjson(self.pf(_f21), {'entries': entries}, ensure_ascii=False)

    def receipt(self, fills):
        doc = {'schema': _f28, 'fills': fills}
        wjson(self.fp(_f4), doc, ensure_ascii=False)

    def final(self, mods=None, plugins=()):
        if mods is not None:
            self.profile(mods, plugins)
        return _f2(self.ctx, scan=None, allowlist_path=self.base / 'none.json', glyphs=None)

    def assert_blocked(self, mods=None, plugins=(), **minimums):
        fin = self.final(mods, plugins)
        at(not fin['ok'] and all((sub2(fin, 'counts', k) >= v for k, v in minimums.items())), (minimums, fin['counts']))
        self.reset()

    def cache_sandbox(self, n, esp=True):
        files = {f'TinyEsp{n}.esp': _ef('WEAP', f'E{n}',
            'Iron Sword')} if esp else {'SKSE/Plugins/CommunityShaders/Themes/Dark.json': '{"DisplayName": "Dark Theme"}\n'}
        self.mod(f'Tiny{n}', files)
        self.tiny_profile(n, esp)
        self.learn({'Iron Sword': '鐵劍'} if esp else {'Dark Theme': '深色主題'})
        (cat := (self.base / f'cat{n}.json')).write_text('{"entries": []}', 'utf-8')
        self.ctx.catalogue, self.ctx.backup = (cat, self.base / f'bak{n}')
        out = self.fp()
        park = self.ctx.backup / modops.CHT_FILL_PARK
        for folder in (out, park):
            _f5(folder, ignore_errors=True)
        return (out, park)

    def tiny_profile(self, n, esp=True):
        self.profile([f'Tiny{n}'], [f'TinyEsp{n}.esp'] if esp else [])
        put(self.pf('loadorder.txt'), f'TinyEsp{n}.esp\n' if esp else '')

    def park_fill(self, out, park):
        _f22(out, park / 'output')
        (park / 'reports').mkdir()
        for name in modops.CHT_FILL_REPORTS:
            _f14(self.pf('modops-translate', name), park / 'reports' / name)

    def assert_poison_rebuilt(self, n, spy, out, park, poison, label, relist=True):
        _f5(park, ignore_errors=True)
        poison(out, self.pf('modops-translate'))
        if relist:
            self.tiny_profile(n)
        runs = spy.call_count
        af(self._gen()['cached'], ('live', label))
        ae(runs + 1, spy.call_count, ('live_rebuild', label))
        self.park_fill(out, park)
        poison(park / 'output', park / 'reports')
        _f5(out)
        self.tiny_profile(n)
        af(self._gen()['cached'], ('park', label))
        ae(runs + 2, spy.call_count, ('park_rebuild', label))

    def assert_refused(self, fin, *problems, msg=None, **minimums):
        af(fin['ok'], msg)
        for key, least in minimums.items():
            at(sub2(fin, 'counts', key) >= least, (msg, key))
        for problem in problems:
            at(any((problem in p for p in fin['gate_problems'])), (msg, problem, fin['gate_problems']))

    def assert_clean(self):
        fin = self.final()
        ae((True, []), gv(fin, 'ok gate_problems'))
        self.reset()

    def raw_weapons(self, name, raws):
        recs = b''.join((record('WEAP', 2048 + i, [_ed(f'R{i}'), sub('FULL', s + b'\x00')]) for i, s in enumerate(raws)))
        self.solo(name, {f'{name}.esp': _pg('WEAP', recs)}, [f'{name}.esp'])

    def assert_raw_blocked(self, name, raws):
        for b in raws:
            at(_f27(b), b)
        self.raw_weapons(name, raws)
        res = self.fill({}, name, mods=[name], plugins=[f'{name}.esp'])
        fin = self.final()
        at(res['files'] == [] and (not fin['ok']) and (sub2(fin, 'counts', 'mojibake_left') >= len(raws)), fin['counts'])
        self.reset()

    def reset(self, overwrite=True):
        self._drop_fill()
        if overwrite:
            self._drop_ow()
        self.pf(_f21).unlink(missing_ok=True)

    def test_a_menu_tab_changes_in_the_plugin_and_in_its_script_together(self):
        from test_t32_pex_notifications import make_pex

        def menu(tab, *more):
            names = [b'MyMCM', b'OnPageReset', b'page', b'::temp0', tab, b'AddHeaderOption', b'self', b'Hello there', b'SKI_ConfigBase', *more]
            return make_pex(names,
                functions=_bx('[["\\u0001T",1,[["\\u0001T",15,[["\\u0001T",1,3],["\\u0001T",1,2],["\\u0001T",2,4]]],["\\u0001T",23,[["\\u0001T",1,5],["\\u0001T",1,'
                '6],["\\u0001T",1,3],["\\u0001T",3,1],["\\u0001T",2,7]]]]]]'))
        quest = lambda tab: _p1('QUST', 2048, [_ed('Q'), sub('VMAD', vmad('我的選單', (tab,)))])

        def shown():
            rec = _rpt(self.fp(FN))['texts'] if self.fp(FN).is_file() else []
            pex = tr._pex_string_table(rbytes(self.fp('Scripts/MyMCM.pex')))[1]
            return ([_dec(x[5]) for x in rec if x[3:5] == ('VMAD', 1)], pex[4].decode())
        self.solo('Tab', {'Tab.esp': quest('Main Menu'), 'Scripts/MyMCM.pex': menu(b'Main Menu')}, ['Tab.esp'])
        ain('Main Menu', plk(self._scan().gaps, 'text'))
        self._ok_fin(False)
        self.fill((words := _jl('{"Main Menu":"主選單","General":"一般","Hello there":"哈囉"}')), 'tab', ['Tab'], ['Tab.esp'], learn=True)
        ae(_jt('[["主選單"],"主選單"]'), shown())
        self.assert_clean()
        self.solo('Tab', {'Tab.esp': quest('General'), 'Scripts/MyMCM.pex': menu(b'General', b'General')}, ['Tab.esp'])
        self.fill(words, 'tab2', ['Tab'], ['Tab.esp'], learn=True)
        ae(_jt('[["一般"],"一般"]'), shown())
        self.reset()
        blocked = make_pex(_bx('["\\u0001BMyMCM","\\u0001BOnPageReset","\\u0001Bpage","\\u0001B::temp0","\\u0001BGeneral","\\u0001BAddHeaderOption","\\u0001Bself","\\u0001BHello there"]'), functions=_bx('[["\\u0001T",1,[["\\u0001T",15,[["\\u0001T",1,3],["\\u0001T",1,2],["\\u0001T",2,4]]],["\\u0001T",23,[["\\u0001T",1,5],["\\u0001T",1,6],['
            '"\\u0001T",1,3],["\\u0001T",3,1],["\\u0001T",2,7]]]]],["\\u0001T",4,[]]]'))
        self.solo('Tab', {'Tab.esp': quest('General'), 'Scripts/MyMCM.pex': blocked}, ['Tab.esp'])
        self.fill(words, 'tab3', ['Tab'], ['Tab.esp'], learn=True)
        at(([], 'General') == shown() and 'General' not in plk(self._scan().gaps, 'text'))
        self.assert_clean()

    def test_other_plugins_find_the_game_font_by_its_exact_name(self):
        from test_finalscan_v140 import define_font, swf
        config = 'fontlib "Interface\\Ui.swf"\nmap "$EverywhereFont" = "WQY-MicroHei" Normal\nmap "$SkyrimSymbolsFont" = "Other" Normal\n'
        self.solo('Fonts', {'Interface/fontconfig.txt': config, 'Interface/UI.swf': swf(b'CWS', define_font('龍', name='wqy-microhei\x00'))}, [])
        self.fill({}, 'font', ['Fonts'])
        _eq(config.replace('WQY-MicroHei', 'wqy-microhei'), [('wqy-microhei', {'龍'})], rtxt(self.fp('Interface/fontconfig.txt')),
            fs._swf_fonts(rbytes(self.mo2 / 'mods/Fonts/Interface/UI.swf')))
        self.assert_clean()
        self.solo('Fonts', {'Interface/fontconfig.txt': config.replace('WQY-MicroHei', 'wqy-microhei')}, [])
        ae([], tr._cht_skse_font_fills(self._scan()))

    def test_words_of_new_options_survive_an_older_translation(self):
        u16 = lambda s: b'\xff\xfe' + s.encode('utf-16-le')
        rel = 'Interface/Translations/Opt_english.txt'
        self.mod('Opt', {rel: u16('$Old\tOld option\r\n$New\tNew option\r\n$Id\tHUD\r\n'),
            'MCM/Config/Opt/config.json': '{"pages":[{"content":[{"text":"$Old"},{"text":"$New"},{"text":"$Id"}]}]}'})
        self.m1('OptCht', rel, u16('$Old\t舊選項\r\n'))
        self.profile(['OptCht', 'Opt'], [])
        at(2 == sub2(self.final(), 'counts', 'raw_keys') and 'New option' in plk(self._scan().gaps, 'text'))
        self.fill({'New option': '新選項'}, 'opt', ['OptCht', 'Opt'], learn=True)
        ae(_jl('{"$old":"舊選項","$new":"新選項","$id":"HUD"}'), tr.parse_translation_txt(self.fp(rel)))
        self.assert_clean()
        res = self.fill({}, 'opt2', ['OptCht', 'Opt'])
        _eq('New option', 0, tr.parse_translation_txt(self.fp(rel))['$new'], sub2(self.final(), 'counts', 'raw_keys'))
        self.reset()

    def test_new_record_types_and_gmst_filter_fill(self):
        gm = lambda fid, edid, data: record('GMST', fid, [_ed(edid), sub('DATA', data)])
        self.solo('Kwama', {'Kwama.esp': plugin_bytes([group('RACE', record('RACE', 2048,
            [_ed('KwamaRace'), _fu('Kwama'), _sz('DESC', 'A burrowing race.'), sub('DATA', b'\x01' * 8)])),
            group('FACT', record('FACT', 2049, [_ed('Guild'), _fu('Guild'), sub('RNAM', b'\x00\x00\x00\x00'), _sz('MNAM', 'Member'),
            _sz('FNAM', 'Member')])), group('PERK', record('PERK', 2050, [_ed('P'), _fu('Perk'), _sz('EPF2', 'Harvest')])),
            group('LSCR', record('LSCR', 2051, [_ed('L'), _sz('DESC', 'Loading tip.')])),
            group('GMST', gm(2052, 'sHello', b'Hello World\x00') + gm(2053, 'fSpeed', b'\x00\x00\xc0?') + gm(2054, 'sIcon',
            b'textures\\icon.dds\x00') + gm(2055, 'sNumber', b'123\x00') + gm(2056, 'iCount', b'\x01\x00\x00\x00') + gm(2057, 'sMesh',
            b'meshes/a.nif\x00') + gm(2058, 'sVDSGManual', b'VDSG MANUAL\x00'))]), 'LocGMST.esp': _pg('GMST',
            gm(2304, 'sLocalizedIcon', b'\x01\x00\x00\x00') + gm(2305, 'sLocalizedText', b'\x02\x00\x00\x00'), 0, 1),
            'Strings/LocGMST_english.strings': _sf(_bx('[["\\u0001T",1,"foo.dds"],["\\u0001T",2,"Loc Tip"]]'))}, ['Kwama.esp', 'LocGMST.esp'])
        got = texts(self.mo2 / 'mods/Kwama/Kwama.esp')
        ae({_jt('["RACE",2048,"FULL",0]'): 'Kwama', _jt('["RACE",2048,"DESC",0]'): 'A burrowing race.', _jt('["FACT",2049,"FULL",0]'): 'Guild',
            _jt('["FACT",2049,"MNAM",0]'): 'Member', _jt('["FACT",2049,"FNAM",0]'): 'Member', _jt('["PERK",2050,"FULL",0]'): 'Perk',
            _jt('["PERK",2050,"EPF2",0]'): 'Harvest', _jt('["LSCR",2051,"DESC",0]'): 'Loading tip.', _jt('["GMST",2052,"DATA",0]'): 'Hello World'}, got)
        at(tr.RECORD_SUBRECORDS['AVIF'] == ('FULL', 'DESC') and b'RACE' in tr._LOCALIZED_TEXT_LAYOUTS and (b'PERK' not in tr._LOCALIZED_TEXT_LAYOUTS))
        filled = _ftx(sub2((res := self.fill(_jl('{"Hello World":"哈囉世界","Kwama":"誇瑪","Member":"成員","Harvest":"採集","Loading tip.":"載入提示。","Loc Tip":"在地提示"}'))),
            'files', 0))
        ae({_jt('["GMST",2052,"DATA",0]'): '哈囉世界', _jt('["RACE",2048,"FULL",0]'): '誇瑪', _jt('["FACT",2049,"MNAM",0]'): '成員',
            _jt('["FACT",2049,"FNAM",0]'): '成員', _jt('["PERK",2050,"EPF2",0]'): '採集', _jt('["LSCR",2051,"DESC",0]'): '載入提示。'},
            {k: v for k, v in filled.items() if v != got.get(k)})
        at(not any((k[1] in {2053, 2054, 2055, 2056, 2057, 2058} for k in filled)) and [] == [g for g in self._scan().gaps if g['text'] == 'foo.dds'])
        str_out = next((r['path'] for r in res['resource_files'] if r['surface'] == 'localized_strings'))
        ae({1: 'foo.dds', 2: '在地提示'}, {k: _dec(v) for k, v in _f7(rbytes(Path(str_out)), 'strings').items()})

    def test_corrupted_records_heal_and_cht_unify_survive_refill(self):
        _t0 = self.ctx
        npc = lambda fid, full, edid=None: record('NPC_', fid, [_ed(edid or f'N{fid:X}'), sub('FULL', full if isinstance(full, bytes) else z(full))])
        weap = lambda fid, edid, full: _ref('WEAP', fid, edid, full)
        self.m1('Base', 'Master.esm', plugin_bytes([group('NPC_', npc(2048, '鐵劍') + npc(2049, "Boethiah's Pillow Book") + npc(2051, '魔族護甲') + npc(2052,
            '雪精靈', 'SkinNakedSnowElf')), group('WEAP', weap(2054, 'W6', '鐵劍'))]))
        self.m1('EasyNPC', 'Easy.esp', plugin_bytes([group('NPC_', npc(2048, '????????????') + npc(2049, 'Boethiah抯 Pillow Book') + npc(2050,
            b'Kyne\x92s Peace\x00') + npc(16779269, '??????', 'SkinNakedSnowElfPatched')),
            group('WEAP', weap(2054, 'W6', '铁�剑') + weap(16779271, 'W7', '铁�盾'))], masters=['Master.esm']))
        self.profile(['EasyNPC', 'Base'], ['Master.esm', 'Easy.esp'])
        res = self.fill((dictionary := _jl('{"Boethiah\'s Pillow Book":"波伊西亞的枕邊書","Kyne\'s Peace":"凱恩之和平"}')))
        at((want := {2048: '鐵劍', 2049: '波伊西亞的枕邊書', 2050: '凱恩之和平', 2051: '魔神護甲', 2053: '雪精靈',
            2054: '鐵劍'}) == (got := {fid: t for p in res['files'] for (_r, fid, s, _n), t in _ftx(p).items() if s == 'FULL'})
            and (not (2055 in got or any(('�' in v for v in got.values())))))
        self.install(res, ['EasyNPC', 'Base'], ['Master.esm', 'Easy.esp'])
        sc, *_ = _f29(_t0, self.base / 'absent.json')
        again = _bcf(_t0, dictionary, self.base / 'again' / FN, scan=sc)
        ae(want, {fid: t for p in again['files'] for (_r, fid, s, _n), t in _ftx(p).items() if s == 'FULL'})
        src = self._scan()
        targets = tr._validated_installed_fill_targets(src, dictionary)
        with po(tr, 'read_plugin_text', se=AssertionError('unchanged plugin parsed twice')):
            reused = tr.scan_profile(_t0, validated_targets=targets, prior=src)
        fresh = tr.scan_profile(_t0, validated_targets=targets)
        state = lambda s: [s.gaps, s.refill_gaps, s.heal_gaps, s.japanese_gaps, s.fill_source_positions, s.record_winners, s.patch_skip, s.ja_plugins,
            sorted(s.occurrences.items()), {k: v for k, v in s.report.items() if k != 'seconds'}]
        at(any(targets.values()) and state(reused) == state(fresh) and (plk(reused.parsed, 'record') == plk(src.parsed, 'record')))
        os.utime((easy := (self.mo2 / 'mods/EasyNPC/Easy.esp')), ns=(easy.stat().st_atime_ns, easy.stat().st_mtime_ns + 10 ** 9))
        moved = tr.scan_profile(_t0, validated_targets=targets, prior=src)
        ae([False, True], [sub2(moved.parsed, i, 'record') is sub2(src.parsed, i,
            'record') for i in (next((i for i, p in enumerate(src.parsed) if p['name'] == 'Easy.esp')), 0)])

    def test_vmad_mcm_strings_fill_skse_resources_and_pipeline(self):
        self.solo('MCM Mod', {'MCM.esp': _pg('QUST', record('QUST', 2048, [_ed('MyMCMQuest'), sub('VMAD', vmad()), _fu('My Quest')])),
            'SKSE/Plugins/journeyman.ini': b'sTravelPackRemoveMessage=Travel pack removed.\n',
            'SKSE/Plugins/CommunityShaders/Themes/Dark.json': b'{"DisplayName": "Dark Theme", "Version": "1.0"}'}, ['MCM.esp'])
        sc = self._scan()
        ae({('vmad', 'My Mod'), ('plugin_text', 'My Quest'), ('skse_ui', 'Dark Theme'), ('skse_ui', 'Travel pack removed.')},
            {gv(g, 'surface text') for g in sc.gaps})
        res = _bcf(self.ctx, (dictionary := _jl('{"My Mod":"我的高級模組","My Quest":"我的任務","Travel pack removed.":"旅行包已移除。","Dark Theme":"深色主題"}')),
            self.base / 'out' / FN, scan=sc)
        fill = _rpt(_pfp(sub2(res, 'files', 0)))
        ae(['我的進階模組'], [_dec(t[5]) for t in fill['texts'] if t[3] == 'VMAD'])
        at(tr._open_plugin(_pfp(sub2(res, 'files', 0)), lambda mm, size: [p for t,
            p in tr.iter_subrecords(tr._record_body(mm, *next(((r[0], r[4], r[2]) for r,
            _ in tr._record_paths(mm, size, tr.read_tes4(mm, size)['start']))))) if t == b'VMAD'])[0].endswith(b'\x02\x00FRAGMENT-TAIL\x00\x01'))
        ae(_jl('{"SKSE/Plugins/journeyman.ini":"sTravelPackRemoveMessage=旅行包已移除。\\n","SKSE/Plugins/CommunityShaders/Themes/Dark.json":"{\\"DisplayName\\'
            '": \\"深色主題\\", \\"Version\\": \\"1.0\\"}"}'), {r['relative']: _pfp(r).read_text('utf-8') for r in res['resource_files'] if r['surface'] == 'skse_ui'})
        wjson((hand := (self.base / 'dict.json')), {'entries': dictionary}, ensure_ascii=False)
        summary = tr.cht_pipeline(self.ctx, self.base / 'pipe', hand)
        at({str(tr.TAIWAN_UNIFY_PATH), str(tr.PEX_NOTIFICATIONS_PATH), str(tr.SKSE_UI_CONFIG_PATH)} <= set(sub2(summary, 'inputs', 'files'))
            and 'skse/plugins/journeyman.ini' in sub2(summary, 'inputs', 'resources') and (sub2(summary, 'fill', 'surface_strings').get('skse_ui') == 2))
        ae([0], [it['rank'] for b in tr.todo_batches(sc) for it in b if it['en'] in ('My Mod',)])
        self.m1('MCM Mod', 'Interface/Translations/mcm_english.txt', b'\xff\xfe$\x00T\x001\x00\t\x00H\x00e\x00l\x00l\x00o\x00\r\x00\n\x00')
        ae({'vmad', 'translation_txt'}, set({g['surface']: g['formid'] for g in self._scan().gaps if g['surface'] in {'vmad', 'translation_txt'}}))
        self.install(_bcf(self.ctx, {'My Quest': '我的任務'}, self.base / 'vmad_bridge' / FN, scan=sc), ['MCM Mod'], ['MCM.esp'])
        verified, amb = mt._verified_fill_identity_rows(self._scan(), {_jt('["My Mod","MCM Mod","EN"]'): ('EN', 'MCM Mod')})
        _eq({_jt('["My Mod","EN","QUST.VMAD ModOps - CHT Fill.esp"]'): _jt('["My Mod","MCM Mod","EN"]')}, set(), verified, amb)

    def test_localized_bptd_implicit_ccc_and_positional_unify(self):
        _t0 = self.ctx
        self.m1('LocMod', 'LocBPTD.esp', _plg('[[["G","BPTD",[["BPTD",2049,[["E","DragonBPTD"],["Z","BPTN","Torso"]]]]]],{"localized":true}]'))
        _puts(self.game, {'Data/ccA.esm': _plg('[[["G","WEAP",[["WEAP",2048,[["E","C1"],["F","Iron Sword"]]]]]],{}]'),
            'Data/ccDisabled.esm': _plg('[[["G","WEAP",[["WEAP",2048,[["E","C2"],["F","Iron Sword"]]]]]],{}]'), 'Skyrim.ccc': 'ccA.esm\nccDisabled.esm\n'})
        self.m1('EngBase', 'B.esp',
            _plg('[[["G","WEAP",[["WEAP",2050,[["E","B2"],["F","Iron Blade"]]],["WEAP",2051,[["E","B3"],["F","Atlas Map Markers"]]]]]],{}]'))
        self.m1('OldCht', 'B.esp', _plg('[[["G","WEAP",[["WEAP",2050,[["E","B2"],["F","耐力之劍"]]],["WEAP",2051,[["E","B3"],["F","阿特拉斯 地圖示記"]]]]]],{}]'))
        self.m1('EngWin', 'B.esp',
            _plg('[[["G","WEAP",[["WEAP",2050,[["E","B2"],["F","Iron Blade"]]],["WEAP",2051,[["E","B3"],["F","Atlas Map Markers"]]]]]],{}]'))
        self.profile(_jl('["EngWin","OldCht","EngBase","LocMod"]'), ['LocBPTD.esp', 'B.esp'])
        with self.pf('plugins.txt').open('a', encoding='utf-8') as fh:
            fh.write('ccDisabled.esm\n')
        at('ccA.esm' in (names := plks((sc := self._scan()).parsed, 'name')) and 'ccDisabled.esm' not in names and (b'BPTD' in tr._LOCALIZED_TEXT_LAYOUTS))
        _eq(sc.load_order, (inp0 := _f23(_t0)), inp0['load_order'], _f23(_t0))
        put(self.game / 'Skyrim.ccc', 'ccDisabled.esm\n')
        at('ccA.esm' not in (inp1 := _f23(_t0))['load_order'] and inp1 != inp0)
        put(self.game / 'Skyrim.ccc', 'ccA.esm\nccDisabled.esm\n')
        orig_ptxt = rtxt((ptxt := self.pf('plugins.txt')))
        put(ptxt, orig_ptxt + 'ccA.esm\n')
        at(inp0 != _f23(_t0))
        put(ptxt, orig_ptxt)
        res = _bcf(_t0, _jl('{"Torso":"軀幹","Iron Sword":"鐵劍"}'), self.base / 'bptd' / FN, scan=sc)
        ae(_jt('["軀幹","精力之劍","阿特拉斯 地圖標記","鐵劍"]'), (sub2((got := {_pfn(f): _ftx(f) for f in res['files']}), 'ModOps - CHT Fill - LocBPTD.esp',
            _jt('["BPTD",2049,"BPTN",0]')), sub2(got, 'ModOps - CHT Fill - B.esp', _jt('["WEAP",2050,"FULL",0]')),
            sub2(got, 'ModOps - CHT Fill - B.esp', _jt('["WEAP",2051,"FULL",0]')), sub2(got, 'ModOps - CHT Fill - ccA.esp', _jt('["WEAP",2048,"FULL",0]'))))

    def test_stem_collision_and_remapped_parent_full_translation(self):
        self.solo('Stem', mk('Foo.esm Foo.esp Bar.esp WorldSrc.esp Patch.esp', _plg('[[["G","WEAP",[["WEAP",2048,[["E","F1"],["F","Iron Sword"]]]]]],{}]'),
            _plg('[[["G","WEAP",[["WEAP",2049,[["E","F2"],["F","Steel Sword"]]]]]],{}]'),
            _plg('[[["G","WEAP",[["WEAP",2050,[["E","B1"],["F","Iron Sword"]]]]]],{}]'),
            _plg('[[["G","WRLD",[["WRLD",2048,[["E","W1"],["F","Modren Island"]]],["G","\\u0001B\\u0000\\b\\u0000\\u0000",[["CELL",2049,[["F","Child cell"'
            '],["DATA","\\u0001B\\u0001\\u0000"]]]],1]]],["G","WRLD",[["WRLD",2050,[["E","W2"],["F","雪漫城"]]],["G","\\u0001B\\u0002\\b\\u0000\\u0000",'
            '[["CELL",2051,[["F","Child cell"],["DATA","\\u0001B\\u0001\\u0000"]]]],1]]]],{}]'), _plg('[[["G","WRLD",[["WRLD",2048,[["E","W1"],["F","Modren Island"]]]]],["G","WRLD",[["WRLD",2050,[["E","W2"],["F","雪漫城"]]]]]],{"masters":["WorldSrc.esp"]}]')), _jl('["Foo.esm","Foo.esp","Bar.esp","WorldSrc.esp","Patch.esp"]'))
        sc = self._scan()
        res = _bcf(self.ctx, _jl('{"Iron Sword":"鐵劍","Steel Sword":"鋼劍","Modren Island":"莫德倫島","Child cell":"子區域"}'), self.base / 'coll' / FN, scan=sc)
        at(len((names := [_pfn(f) for f in res['files']])) == len(set(names))
            and {'ModOps - CHT Fill - Foo.esm.esp', 'ModOps - CHT Fill - Foo.esp.esp', 'ModOps - CHT Fill - Bar.esp'} <= set(names))
        _eq('鐵劍', '鋼劍', '莫德倫島', '白漫城', '莫德倫島', '白漫城', sub2((got := {_pfn(f): _ftx(f) for f in res['files']}), 'ModOps - CHT Fill - Foo.esm.esp',
            _jt('["WEAP",2048,"FULL",0]')), sub2(got, 'ModOps - CHT Fill - Foo.esp.esp', _jt('["WEAP",2049,"FULL",0]')),
            sub2(got, 'ModOps - CHT Fill - Patch.esp', _jt('["WRLD",2048,"FULL",0]')),
            sub2(got, 'ModOps - CHT Fill - Patch.esp', _jt('["WRLD",2050,"FULL",0]')),
            sub2(got, 'ModOps - CHT Fill - WorldSrc.esp', _jt('["WRLD",2048,"FULL",0]')),
            sub2(got, 'ModOps - CHT Fill - WorldSrc.esp', _jt('["WRLD",2050,"FULL",0]')))
        parsed_by = {p['name']: p for p in sc.parsed}
        for src_name, fill_name in _jl('[["Foo.esm","ModOps - CHT Fill - Foo.esm.esp"],["Foo.esp","ModOps - CHT Fill - Foo.esp.esp"]]'):
            at(tr._fill_source_prefix_matches({'name': fill_name, 'mod': FM, 'record': _rpt(self.base / 'coll' / fill_name)}, parsed_by[src_name]))

    def test_lscr_appa_gmst_slashes_corrupted_strings_peer_id_exact_and_heal_idx(self):
        _eq('strings', frozenset({'BPTN'}), vfs.table_kind('LSCR', 'DESC'), vfs.lstring_subrecords('BPTD'))
        gm = lambda fid, edid, data: record('GMST', fid, [_ed(edid), sub('DATA', data)])
        self.m1('HealBase', 'HealBase.esm', _plg('[[["G","WEAP",[["WEAP",2054,[["E","W2"],["F","Dragonborn Sword"]]]]]],{}]'))
        self.mod('Loc', mk('Loc.esp Strings/Loc_english.strings Strings/Loc_english.dlstrings Gmst.esp MCM.esp MCM/Config/Demo/config.json',
            _plg('[[["G","LSCR",[["LSCR",2048,[["E","L1"],["DESC","\\u0001B\\u0001\\u0000\\u0000\\u0000"]]]]],["G","APPA",[["APPA",2049,[["E","A1"],["F","'
            'Alembic"],["DESC","\\u0001B\\u0003\\u0000\\u0000\\u0000"]]]]],["G","CLAS",[["CLAS",2050,[["E","C1"],["F","Mage"],["DESC","\\u0001B\\u000'
            '5\\u0000\\u0000\\u0000"]]]]]],{"localized":true}]'), _sf([(1, 'Loading...')]), _sf(_bx('[["\\u0001T",3,"Alchemical tool"],["\\u0001T",5,"提高耐力"]]'), 'dlstrings'), plugin_bytes([group('GMST', gm(2051, 'sSteal', b"<font color='#FF0000'>Steal</font>\x00") + gm(2052, 'sErr', b'The save/load operation failed.\x00') + gm(2053, 'sAsset', b'Data/Meshes/a\x00')), group('MESG', b''.join((record('MESG', fid, [_ed(f'M{fid}'), sub('DESC', text)]) for fid, text in _bx('["\\u0001T",["\\u0001T",2055,"\\u0001BYou\x81\'d think so, friend.\\u0000"],["\\u0001T",2056,"\\u0001BOne lost\x81word here, friend.\\u0000"]]'))))]), _plg('[[["G","WEAP",[["WEAP",2054,[["E","W2"],["F","Dragonborn� Sword"]]]]]],{"masters":["HealBase.esm"]}]'), b'{"pages": [{"content": [{"text": "ID_KANA"}, {"text": "ID_PH_{0}"}, {"text": "ID_OK_{0}"}]}]}'))
        self.profile(['Loc', 'HealBase'], _jl('["HealBase.esm","Loc.esp","Gmst.esp","MCM.esp"]'))
        sc = self._scan()
        at({'Loading...', 'Alchemical tool', "<font color='#FF0000'>Steal</font>", 'The save/load operation failed.'} <= plks(sc.gaps, 'text')
            and 'Data/Meshes/a' not in plks(sc.gaps, 'text'))
        res = _bcf(self.ctx,
            _jl('{"Loading...":"載入中…","Alembic":"蒸餾器","Alchemical tool":"鍊金工具","Mage":"法師","<font color=\'#FF0000\'>Steal</font>":"<font color=\'#FF0000'
            '\'>偷竊</font>","The save/load operation failed.":"儲存/載入失敗。","You\'d think so, friend.":"你會這麼想，朋友。","One lostword here, friend.":"這裡少了一個字，'
            '朋友。","Dragonborn Sword":"龍裔之劍","ID_KANA":"甲ぬ","ID_PH_{0}":"乙","ID_OK_{0}":"丙{0}"}'), self.base / 'r2' / FN, scan=sc)
        got = {_pfn(f): _ftx(f) for f in res['files']}
        ae(_jt('["載入中…","蒸餾器","鍊金工具","提高精力"]'),
            (_dec(_f7(rbytes(Path(next((r['path'] for r in res['resource_files'] if r['relative'] == 'Strings/Loc_english.strings')))), 'strings')[1]),
            sub2(got, 'ModOps - CHT Fill - Loc.esp', _jt('["APPA",2049,"FULL",0]')),
            sub2(got, 'ModOps - CHT Fill - Loc.esp', _jt('["APPA",2049,"DESC",0]')),
            sub2(got, 'ModOps - CHT Fill - Loc.esp', _jt('["CLAS",2050,"DESC",0]'))))
        at(_jt('["GMST",2051,"DATA",0]') in got['ModOps - CHT Fill - Gmst.esp']
            and {_jt('["MESG",2055,"DESC",0]'): '你會這麼想，朋友。'} == {k: v for k, v in got['ModOps - CHT Fill - Gmst.esp'].items() if k[0] == 'MESG'})
        ain('Dragonborn� Sword', [sub2(sc.gaps, i, 'text') for i in res['filled']])
        ae(_jl('["ID_KANA","ID_PH_{0}","丙{0}"]'),
            plk(sub2(_jl(Path(next((r['path'] for r in res['resource_files'] if r['surface'] == 'mcm_config'))).read_text('utf-8')), 'pages', 0)['content'],
            'text'))
        repaired, _ = _f10(_sf([(1, '???')]), 'strings', {}, {1: b'\xe9\x9b\xaa\xe6\xbc\xab\xe5\x9f\x8e'}, {1: b'Whiterun'})
        ae('白漫城', _dec(_f7(repaired, 'strings')[1]))
        bad_u, bad_rej = tr.usable_dictionary(_jl('{"Iron Sword":"鐵劍�","Boethiah\'s Pillow Book":"Boethiah抯 Pillow Book","Steel Sword":"鋼劍"}'))
        _eq({'Steel Sword': '鋼劍'},
            _jl('{"Iron Sword":"value contains mojibake or corrupted characters","Boethiah\'s Pillow Book":"value contains mojibake or corrupted characte'
            'rs"}'), bad_u, {r['en']: r['reason'] for r in bad_rej})
        self.m1('CorruptCopy', 'Copy.esp',
            _plg('[[["G","WEAP",[["WEAP",2064,[["E","W1"],["Z","FULL","鐵劍�"]]],["WEAP",2065,[["E","W2"],["Z","FULL","Boethiah抯 Pillow Book"]]]]]],{}]'))
        self.m1('CleanWin', 'Copy.esp',
            _plg('[[["G","WEAP",[["WEAP",2064,[["E","W1"],["Z","FULL","Iron Sword"]]],["WEAP",2065,[["E","W2"],["Z","FULL","Boethiah\'s Pillow Book"]]]]]]'
            ',{}]'))
        self.mod('WaitRes',
            {'Interface/Translations/Demo_english.txt': b'\xff\xfe$\x00W\x00A\x00I\x00T\x00\t\x00W\x00a\x00i\x00t\x00jho\x00n\x00e\x00\r\x00\n\x00',
            'MCM/Config/Demo/config.json': b'{"pages": [{"content": [{"text": "Wait\\u686aone"}]}]}'})
        self.profile(_jl('["CleanWin","CorruptCopy","WaitRes"]'), ['Copy.esp'])
        harv2 = tr.harvest_dictionary((sc2 := self._scan()))
        at('Iron Sword' not in harv2['entries'] and "Boethiah's Pillow Book" not in harv2['entries'] and (tr.harvest_positional(sc2) == {})
            and (harv2['sources'].get('broken_cht_skipped', 0) >= 2))
        res2 = _bcf(self.ctx, _jl('{"Iron Sword":"鐵劍","Boethiah\'s Pillow Book":"波耶西亞的枕邊書","Wait—Done":"等待—完成"}'), self.base / 'r8' / FN, scan=sc2)
        at(('等待—完成' in (res_texts := {r['surface']: _pfp(r).read_text(encoding='utf-16-le' if r['surface'] == 'translation_txt' else 'utf-8') for r in res2['resource_files']})['translation_txt']
            and '等待—完成' in res_texts['mcm_config']) and (set(range(len(sc2.gaps))), []) == (res2['filled'], sub2(res2, 'skipped', 'gaps')))

    def test_cp1252_prose_linear_time_and_resource_mojibake_without_dict(self):
        _t1 = self.base
        _t0 = self.ctx
        t0 = _pt()
        at('The naive cafés serve crème. ' * 20 + '© 2024' == _dec(b'The naive caf\xe9s serve cr\xe8me. ' * 20 + b'\xa9 2024')
            and '�' in _dec(b'The naive caf\xe9s serve cr\xe8me. ' * 20 + b'\x81 2024') and ('“' * 40 + '©' == _dec(b'\x93' * 40 + b'\xa9'))
            and ('�' in _dec(b'\x93' * 40 + b'\x81') and _pt() - t0 < 0.5))
        self.solo('MojiRes', mk('Loc.esp Strings/Loc_english.strings Interface/Translations/Demo_english.txt MCM/Config/Demo/config.json',
            _plg('[[["G","WEAP",[["WEAP",2080,[["E","W1"],["F",1]]]]]],{"localized":true}]'), _sf([(1, 'Boethiah抯 Pillow Book')]),
            b'\xff\xfe' + '$BOOK\tBoethiah抯 Pillow Book\r\n'.encode('utf-16-le'), b'{"pages": [{"content": [{"text": "Boethiah\\u62af Pillow Book"}]}]}'),
            ['Loc.esp'])
        _eq(0, 0.0, 3, sub2((sc := self._scan()).report, 'overall', 'CHT'), sub2(sc.report, 'overall', 'percent_cht'), len(sc.gaps))
        _eq(0, {"Boethiah's Pillow Book"}, sub2(_f2(_t0, scan=(pipe := tr.cht_pipeline(_t0, _t1 / 'moji_pipe', _t1 / 'absent.json'))['scan_after'],
            glyphs=None), 'counts', 'mojibake_left'), plks(pipe['scan_after'].gaps, 'text'))
        self.mod('CorruptStr', {'Skyrim.esm': _plg('[[["G","WEAP",[["WEAP",2081,[["E","S1"],["F",1]]]]]],{"localized":true}]'),
            'Strings/Skyrim_english.strings': _sf([(1, '铁�剑')])})
        _v0 = self.game / 'Data/Skyrim - Interface.bsa'
        put(_v0, bsa_file({'strings/skyrim_chinese.strings': _sf([(1, '鐵劍')]), 'strings/skyrim_english.strings': _sf([(1, 'Iron Sword')])}))
        self.profile(['CorruptStr'], ['Skyrim.esm'])
        rep_fill = _bcf(_t0, {}, _t1 / 'rep_fill' / FN, scan=self._scan())
        _eq('鐵劍', {0}, [],
            _dec(_f7(rbytes(Path(next((r['path'] for r in rep_fill['resource_files'] if r['relative'] == 'Strings/Skyrim_english.strings')))),
            'strings')[1]), rep_fill['filled'], sub2(rep_fill, 'skipped', 'gaps'))
        at('<img src="img://Textures/Act_Ⅰ.dds">鐵劍' == tr.taiwan_unify('<img src="img://Textures/Act_Ⅰ.dds">鐵劍')
            and _f32('<img src="img://Textures/Act_Ⅰ.dds">Iron Sword', '<img src="img://Textures/Act_Ⅰ.dds">鐵劍') is None)
        cp950_rep, _ = _f10(_sf([(1, '???')]), 'strings', {}, {1: b'\xc5K\xbcC'}, {1: b'Iron Sword'})
        ae('鐵劍', _dec(_f7(cp950_rep, 'strings')[1]))
        self.solo('HintMoji', {'Hint.esp': _plg('[[["G","WEAP",[["WEAP",2096,[["E","H1"],["F","Boethiah抯 Pillow Book"]]]]]],{}]'),
            'Interface/Translations/Hint_english.txt': b'\xff\xfe' + '$HINT\tBoethiah抯 Pillow Book\r\n'.encode('utf-16-le'),
            'MCM/Config/Hint/config.json': b'{"pages": [{"content": [{"text": "Boethiah\\u62af Pillow Book"}]}]}'}, ['Hint.esp'])
        wjson((hint_dict := (_t1 / 'hint_dict.json')), {'entries': {"Boethiah's Pillow Book": '波伊西亞之万卷書'}}, ensure_ascii=False)
        _eq(3, 0, 100.0, True, 0, sub2((p_hint := tr.cht_pipeline(_t0, _t1 / 'hint_pipe', hint_dict)), 'coverage', 'after')['CHT'],
            sub2(p_hint, 'coverage', 'after')['CHS'], sub2(p_hint, 'coverage', 'after')['percent_cht'],
            _f2(_t0, scan=p_hint['scan_after'], glyphs=None)['ok'], sub2(_f2(_t0, scan=p_hint['scan_after'], glyphs=None), 'counts', 'english_left'))
        self.mod('PostRes', {'Skyrim.esm': _plg('[[["G","WEAP",[["WEAP",2097,[["E","P1"],["F",1]]]]]],{"localized":true}]'),
            'Strings/Skyrim_english.strings': _sf([(1, '???')])})
        put(_v0, bsa_file({'strings/skyrim_chinese.strings': _sf([(1, '筑波神劍')]), 'strings/skyrim_english.strings': _sf([(1, 'Tsukuba Sword')])}))
        self.profile(['PostRes'], ['Skyrim.esm'])
        ae(_jt('[1,0,true]'), (sub2((p_post := tr.cht_pipeline(_t0, _t1 / 'post_pipe', _t1 / 'absent.json')), 'coverage', 'after')['CHT'],
            sub2(p_post, 'coverage', 'after')['CHS'], _f2(_t0, scan=p_post['scan_after'], glyphs=None)['ok']))
        self.install(_bcf(_t0, {}, _t1 / 'post_fill' / FN), ['PostRes'], ['Skyrim.esm'])
        ae(0, sub2(_f29(_t0, _t1 / 'absent.json')[0].report, 'overall', 'untranslated'))
        self.mod('Cp1252Str', {'Skyrim.esm': _plg('[[["G","WEAP",[["WEAP",2098,[["E","C1"],["F",1]]]]]],{"localized":true}]'),
            'Strings/Skyrim_english.strings': _sf([(1, 'BoethiahXs Pillow Book')]).replace(b'BoethiahXs', b'Boethiah\x92s')})
        put(_v0, bsa_file({'strings/skyrim_chinese.strings': _sf([(1, '波伊西亞的枕邊書')])}))
        self.profile(['Cp1252Str'], ['Skyrim.esm'])
        _eq({0}, [], ("Boethiah's Pillow Book", '波伊西亞的枕邊書'), (f_cp := _bcf(_t0, {}, _t1 / 'cp_fill' / FN))['filled'], sub2(f_cp, 'skipped', 'gaps'),
            sub2(f_cp, 'validated_targets', 'localized_strings').get(('strings/skyrim_english.strings', 1)))

    def test_parent_hint_inline_corrupt_id_exact_strings_cn_and_ini_regressions(self):
        _t1 = self.ctx
        _t0 = self.base
        self.m1('ChildBase', 'Child.esp',
            _plg('[[["G","WRLD",[["WRLD",2048,[["E","W1"],["F","Orig"]]],["G","\\u0001B\\u0000\\b\\u0000\\u0000",[["CELL",2049,[["F","Child cell"],["DATA"'
            ',"\\u0001B\\u0001\\u0000"]]]],1]]]],{}]'))
        self.mod('LocWin', {'LocWin.esp': _plg('[[["G","WRLD",[["WRLD",2048,[["E","W1"],["F",1]]]]]],{"masters":["Child.esp"],"localized":true}]'),
            'Strings/LocWin_english.strings': _sf([(1, 'Myriad Island')])})
        self.profile(['LocWin', 'ChildBase'], ['Child.esp', 'LocWin.esp'])
        ae('万象島', _ftx(sub2(_bcf(_t1, _jl('{"Myriad Island":"万象島","Child cell":"子區域"}'), _t0 / 'par_fill' / FN), 'files',
            0))[_jt('["WRLD",2048,"FULL",0]')])
        self.m1('LocWin', 'Strings/LocWin_english.strings', _sf([(1, 'Tsukuba Island')]))
        wjson((pd := (_t0 / 'pdict.json')), _jl('{"entries":{"Tsukuba Island":"筑波島","Child cell":"子區域"}}'), ensure_ascii=False)
        _eq(2, 0, 100.0, True, sub2((p_par := tr.cht_pipeline(_t1, _t0 / 'par_pipe', pd)), 'coverage', 'after')['CHT'],
            sub2(p_par, 'coverage', 'after')['CHS'], sub2(p_par, 'coverage', 'after')['percent_cht'], _f2(_t1, scan=p_par['scan_after'], glyphs=None)['ok'])
        self.solo('InlineCorr', {'InlineCorr.esp': _plg('[[["G","WEAP",[["WEAP",2112,[["E","I1"],["F","Dragonborn� Sword"]]]]]],{}]')}, ['InlineCorr.esp'])
        _eq('龍裔之劍', {0}, [], _ftx(sub2((f_in := _bcf(_t1, {'Dragonborn� Sword': '龍裔之劍'}, _t0 / 'in_fill' / FN)), 'files',
            0))[_jt('["WEAP",2112,"FULL",0]')], f_in['filled'], sub2(f_in, 'skipped', 'gaps'))
        self.mod('IdRaw', {'Skyrim.esm': _plg('[[["G","WEAP",[["WEAP",2113,[["E","R1"],["F",1]]]]]],{"localized":true}]'),
            'Strings/Skyrim_english.strings': _sf([(1, 'cafX')]).replace(b'cafX', b'caf\xe9'),
            'MCM/Config/Demo/config.json': b'{"pages": [{"content": [{"text": "TrueHUD"}]}]}'})
        put(self.game / 'Data/Skyrim - Interface.bsa', bsa_file({'strings/skyrim_chinese.strings': _sf([(1, '筑波咖啡')])}))
        self.profile(['IdRaw'], ['Skyrim.esm'])
        wjson((id_dict := (_t0 / 'id_dict.json')), {'entries': {'TrueHUD': '万象真實HUD'}}, ensure_ascii=False)
        ae(_jt('[0,0,true]'), (sub2((p_id := tr.cht_pipeline(_t1, _t0 / 'id_pipe', id_dict)), 'coverage', 'after')['CHS'],
            sub2(p_id, 'coverage', 'after')['untranslated'], _f2(_t1, scan=p_id['scan_after'], glyphs=None)['ok']))
        self.mod('Utf8Moji',
            {'Skyrim.esm': _plg('[[["G","WEAP",[["WEAP",2114,[["E","U1"],["F",1]]],["WEAP",2115,[["E","U2"],["F",2]]]]]],{"localized":true}]'),
            'Strings/Skyrim_english.strings': _sf(_bx('[["\\u0001T",1,"Boethiah抯 Pillow Book"],["\\u0001T",2,"Ìîðîçíûé ïàóê"]]'))})
        put(self.game / 'Data/Skyrim - Interface.bsa',
            bsa_file({'strings/skyrim_chinese.strings': _sf(_bx('[["\\u0001T",1,"波伊西亞的枕邊書"],["\\u0001T",2,"冰霜蜘蛛"]]'))}))
        self.profile(['Utf8Moji'], ['Skyrim.esm'])
        ae(_jt('[true,0,0]'), ((r_um := _f2(_t1, scan=tr.cht_pipeline(_t1, _t0 / 'um_pipe', _t0 / 'absent.json')['scan_after'], glyphs=None))['ok'],
            *gv(r_um['counts'], 'english_left mojibake_left')))
        t0 = _pt()
        at(tr._INI_PAIR.search('a' + ' ' * 20000 + '\n') is None and _pt() - t0 < 0.2)
        ae('sTravelPackRemoveMessage=旅行包已移除。  \n', _f9(b'sTravelPackRemoveMessage=Travel pack removed.  \n', 'skse/plugins/journeyman.ini',
            {'Travel pack removed.': '旅行包已移除。'})[0].decode())
        self.solo('DeName', {'SKSE/Plugins/CommunityShaders/Themes/Straße.json': b'{"DisplayName":"Dark Theme"}'}, [])
        at('SKSE/Plugins/CommunityShaders/Themes/Straße.json' == sub2(_bcf(_t1, {'Dark Theme': '深色主題'}, _t0 / 'de_fill' / FN), 'resource_files',
            0)['relative'] and (not _f26('Daedra', '魔神�', {'Daedra': '魔族�'})))
        with pn(tr, 'TAIWAN_UNIFY_PATH', _t0 / 'absent-unify.json'):
            at(tr._config(tr.TAIWAN_UNIFY_PATH, tr._unify_rules) is tr._config(tr.TAIWAN_UNIFY_PATH, tr._unify_rules))

    def test_round12_refill_orig_strings_repaired_skip_cp1252_precedence_and_mcm_id(self):
        self.m1('ChildBase', 'Child.esp',
            _plg('[[["G","WRLD",[["WRLD",2048,[["E","W1"],["F","Orig"]]],["G","\\u0001B\\u0000\\b\\u0000\\u0000",[["CELL",2049,[["F","Camp"],["DATA","\\u0'
            '001B\\u0001\\u0000"]]]],1]]]],{}]'))
        self.mod('LocWin', {'LocWin.esp': _plg('[[["G","WRLD",[["WRLD",2048,[["E","W1"],["F",1]]]]]],{"masters":["Child.esp"],"localized":true}]'),
            'Strings/LocWin_english.strings': _sf([(1, 'Myriad Island')])})
        self.mod('LocPeer',
            {'LocPeer.esp': _plg('[[["G","APPA",[["APPA",2048,[["E","A1"],["F","Inline Alembic"],["DESC","\\u0001B\\u0001\\u0000\\u0000\\u0000"]]]]],["G","CLAS",[["CLAS",'
            '2049,[["E","C1"],["F","Inline Class"],["DESC","\\u0001B\\u0002\\u0000\\u0000\\u0000"]]]]]],{"localized":true}]'), 'Strings/LocPeer_english.dlstrings': _sf(_bx('[["\\u0001T",1,"Myriad tool"],["\\u0001T",2,"Old desc"]]'), 'dlstrings')})
        self.profile((mods := _jl('["LocPeer","LocWin","ChildBase"]')), (plugins := _jl('["Child.esp","LocWin.esp","LocPeer.esp"]')))
        res1 = self.fill((d1 := _jl('{"Myriad Island":"万象島","Camp":"營地","Inline Alembic":"內嵌蒸餾器","Inline Class":"內嵌職業","Myriad tool":"万象工具","Old desc":"舊敘述"}')),
            'r12_run1', mods=mods, plugins=plugins)
        (d2p := (self.base / 'd2.json')).write_text(_jd({'entries': (d2 := {**d1, 'Camp': '營地2', 'Inline Alembic': '新蒸餾器', 'Inline Class': '新職業',
            'Old desc': '新敘述'})}, ensure_ascii=False), 'utf-8')
        sc2, *_ = _f29(self.ctx, d2p)
        res2 = _bcf(self.ctx, d2, self.base / 'r12_run2' / FN, scan=sc2)
        _eq('万象島', '万象工具', '新敘述', sub2((by_f := {_pfn(f): _ftx(f) for f in res2['files']}), 'ModOps - CHT Fill - Child.esp', _jt('["WRLD",2048,"FULL",0]')),
            sub2(by_f, 'ModOps - CHT Fill - LocPeer.esp', _jt('["APPA",2048,"DESC",0]')),
            sub2(by_f, 'ModOps - CHT Fill - LocPeer.esp', _jt('["CLAS",2049,"DESC",0]')))
        self.mod('SkipRep',
            {'Skyrim.esm': _plg('[[["G","WEAP",[["WEAP",2128,[["E","S1"],["F",1]]],["WEAP",2129,[["E","S2"],["F",2]]]]]],{"localized":true}]'),
            'Strings/Skyrim_english.strings': _sf(_bx('[["\\u0001T",1,"Boethiah抯 Pillow Book"],["\\u0001T",2,"???"]]'))})
        put(self.game / 'Data/Skyrim - Interface.bsa', bsa_file({'strings/skyrim_english.strings': _sf([(2, 'Fortress Blade')])}))
        self.profile(['SkipRep'], ['Skyrim.esm'])
        f_sk = self.fill(_jl('{"Boethiah\'s Pillow Book":"万象之書","Fortress Blade":"筑城之劍"}'), 'r12_skip_rep')
        rep_str = next((_pfp(r) for r in f_sk['resource_files'] if r['relative'] == 'Strings/Skyrim_english.strings'))
        ae({1: '万象之書', 2: '筑城之劍'}, {k: _dec(v) for k, v in _f7(rbytes(rep_str), 'strings').items()})
        fixed_cp, chg_cp = _f10(_sf([(1, 'BoethiahXs Pillow Book')]).replace(b'BoethiahXs', b'Boethiah\x92s'), 'strings',
            {"Boethiah's Pillow Book": '自訂枕邊書'}, {1: b'\xe5\xae\x98\xe6\x96\xb9\xe6\x9e\x95\xe9\x82\x8a\xe6\x9b\xb8'}, {})
        _eq({1: '自訂枕邊書'}, {1: '自訂枕邊書'}, {k: _dec(v) for k, v in _f7(fixed_cp, 'strings').items()}, chg_cp)
        mcm_out, mcm_chg = _f30(_jd(_jl('{"pages":[{"content":[{"text":"ID_KANA"},{"text":"ID_MOJI"},{"text":"ID_PH"},{"text":"ID_PH_{0}"},{"text":"ID_OK"}]}]}'),
            ensure_ascii=False).encode(), _jl('{"ID_KANA":"テスト設定","ID_MOJI":"鐵�設定","ID_PH":"遺失{0}","ID_PH_{0}":"遺失佔位符","ID_OK":"顯示設定"}'))
        _eq({'ID_OK': '顯示設定'}, _jl('["ID_KANA","ID_MOJI","ID_PH","ID_PH_{0}","顯示設定"]'), mcm_chg, list(tr.mcm_display_strings(_jl(mcm_out.decode()))))
        self.assertRaises(ValueError, _f30, b'{"text":"ID_NUM"}', {'ID_NUM': 123})

    def test_round13_cp1252_cn_guard_bsa_peer_repair_and_overwrite_dict(self):
        for idx, raw in enumerate(_bx('["\\u0001T","\\u0001Bexperiment´s outcome","\\u0001BKyne´s Peace","\\u0001Bflambéd!","\\u0001Bcafés","\\u0001Bfiancés","\\u0001BÉpée"]'),
            1):
            at(_f8(raw), raw)
            fixed, chg = _f10(_sf([(idx, 'X' * len(raw))]).replace(b'X' * len(raw), raw), 'strings', {},
                {idx: b'\xe5\xae\x98\xe6\x96\xb9\xe7\xbf\xbb\xe8\xad\xaf'}, {idx: raw})
            ae(({idx: '官方翻譯'}, {idx: '官方翻譯'}), ({k: _dec(v) for k, v in _f7(fixed, 'strings').items()}, chg), raw)
        for valid950 in (b'\xabe\xc6U', b'Quest: \xabe', b'Skyrim\xbbP'):
            af(_f8(valid950), valid950)
        cn_tbl, chg_cn = _f10(_sf(_bx('[["\\u0001T",1,"???"],["\\u0001T",2,"???"],["\\u0001T",3,"???"]]')), 'strings', {},
            {1: b'\xe9\xab\x98\xe7\xb4\x9a\xe7\xb5\x90\xe7\x95\x8c\xe8\xa1\x93', 2: b'\xe9\x93\x81\xe5\x89\x91',
            3: b'\xe4\xb8\x87\xe8\xb1\xa1\xe4\xb9\x8b\xe5\x8a\x8d'}, {1: b'Greater Ward', 2: b'Iron Sword', 3: b'Myriad Sword'})
        _eq({1: '高級結界術', 2: '鐵劍', 3: '万象之劍'}, {1: '高級結界術', 2: '鐵劍', 3: '万象之劍'}, {k: _dec(v) for k, v in _f7(cn_tbl, 'strings').items()}, chg_cn)
        self.m1('ChildBase', 'Child.esp',
            _plg('[[["G","WRLD",[["WRLD",2048,[["E","W1"],["F","Orig"]]],["G","\\u0001B\\u0000\\b\\u0000\\u0000",[["CELL",2049,[["F","Camp"],["DATA","\\u0'
            '001B\\u0001\\u0000"]]]],1]]]],{}]'))
        self.mod('LocWinCp', {'LocWin.esp': _plg('[[["G","WRLD",[["WRLD",2048,[["E","W1"],["F",2]]]]]],{"masters":["Child.esp"],"localized":true}]'),
            'Strings/LocWin_english.strings': _sf([(2, 'X' * 20)]).replace(b'X' * 20, b'experiment\xb4s outcome')})
        self.mod('BadCHT',
            {'Dragonborn.esm': _plg('[[["G","APPA",[["APPA",2050,[["E","A1"],["F","Inline Alembic"],["DESC","\\u0001B\\u0001\\u0000\\u0000\\u0000"]]]]]],{"localized":true}]'),
            'Strings/Dragonborn_english.dlstrings': _sf([(1, '???')], 'dlstrings')})
        put(self.game / 'Data/Skyrim - Interface.bsa', bsa_file({'strings/dragonborn_english.dlstrings': _sf([(1, 'Alchemical tool')], 'dlstrings'),
            'strings/dragonborn_chinese.dlstrings': _sf([(1, '万象工具')], 'dlstrings')}))
        self.profile((mods := _jl('["BadCHT","LocWinCp","ChildBase"]')), (plugins := _jl('["Dragonborn.esm","Child.esp","LocWin.esp"]')))
        res_bsa = self.fill((d_bsa := _jl('{"Inline Alembic":"內嵌蒸餾器","Camp":"營地","experiment\'s outcome":"實驗結果"}')), 'r13_bsa1')
        _eq('實驗結果', '万象工具', sub2((by_bsa := {_pfn(f): _ftx(f) for f in res_bsa['files']}), 'ModOps - CHT Fill - Child.esp', _jt('["WRLD",2048,"FULL",0]')),
            sub2(by_bsa, 'ModOps - CHT Fill - Dragonborn.esp', _jt('["APPA",2050,"DESC",0]')))
        self.install(res_bsa, mods, plugins)
        (dp_bsa := (self.base / 'd_bsa.json')).write_text(_jd({'entries': d_bsa}, ensure_ascii=False), 'utf-8')
        sc_bsa, *_ = _f29(self.ctx, dp_bsa)
        ae(_jt('[0,0,true,0]'), (*gv(sc_bsa.report['overall'], 'untranslated CHS'), (rep_bsa := _f2(self.ctx, scan=sc_bsa, glyphs=None))['ok'],
            sub2(rep_bsa, 'counts', 'mojibake_left')))
        put((ov_mcm := (self.mo2 / 'overwrite/SKSE/Plugins/MCM-Unlocked_UserData.json')),
            '{"T::TrueHUD":{"Name":"TrueHUD"},"Y::OnlyLearnedSpaced":{"Name":"Only Learned Mod"}}')
        self.learn(_jl('{"TrueHUD":"真實HUD","Only Learned Mod":"僅學得模組"}'))
        ae(_jt('[2,"真實HUD","僅學得模組",{"TrueHUD":"真實HUD"}]'), (modops.localize_compare_equipment(self.ctx),
            sub2((got_ov := rjson(ov_mcm)), 'T::TrueHUD', 'Name'), sub2(got_ov, 'Y::OnlyLearnedSpaced', 'Name'),
            _f9(b'{"T::TrueHUD":{"Name":"TrueHUD"},"K::ID_KANA":{"Name":"ID_KANA"},"M::ID_MOJI":{"Name":"ID_MOJI"},"P::ID_PH":{"Name":"ID_PH"}}',
            tr.MCM_UNLOCKED_JSON, _jl('{"TrueHUD":"真實HUD","ID_KANA":"テスト","ID_MOJI":"鐵�","ID_PH":"遺失{0}"}'))[1]))

    def test_round14_cp1252_known_han_other_repair_and_finalscan(self):
        for raw, exp in _bx('["\\u0001T",["\\u0001T","\\u0001BYou´re finally awake.","You\'re finally awake."],["\\u0001T","\\u0001BI´ve seen worse.","I\'ve seen wor'
            'se."],["\\u0001T","\\u0001BHe´d never allow it.","He\'d never allow it."],["\\u0001T","\\u0001BO´Neill","O\'Neill"],["\\u0001T","\\u0001'
            'BMjølnir","Mjølnir"],["\\u0001T","\\u0001BÆtherius","Ætherius"],["\\u0001T","\\u0001B[«hello»]","[«hello»]"],["\\u0001T","\\u0001Btête-à'
            '-tête","tête-à-tête"],["\\u0001T","\\u0001Bvis-à-vis","vis-à-vis"],["\\u0001T","\\u0001BÀ la carte","À la carte"]]'):
            ae((exp, True, True), (_dec(raw), tr._is_cp1252_prose(raw), _f8(raw)), raw)
        for bad, fixed in _jl('[["Wait卻o","Wait...so"],["You愉e finally awake.","You\'re finally awake."],["I扉e seen worse.","I\'ve seen worse."],["He悲 never allow it."'
            ',"He\'d never allow it."],["O就eill","O\'Neill"],["Mj鷲nir","Mjølnir"]]'):
            ae((True, fixed), (_f11(bad), _f6(bad)), bad)
        for benign in _jl('["前廳","Quest: 前","Skyrim就","Skyrim與","Mod就","SkyUI帽","TrueHUD尋","RaceMenu儲","NPC鐵劍","DLC區","Lv鐵"]'):
            ae((False, benign), (_f11(benign), _f6(benign)), benign)
        self.mod('M',
            {'M.esp': _plg('[[["G","WEAP",[["WEAP",2048,[["E","W1"],["FULL","\\u0001B\\u0001\\u0000\\u0000\\u0000"]]],["WEAP",2049,[["E","W2"],["FULL","\\u0001B\\u0'
            '002\\u0000\\u0000\\u0000"]]],["WEAP",2050,[["E","W3"],["FULL","\\u0001B\\u0003\\u0000\\u0000\\u0000"]]]]]],{"localized":true}]'), 'Strings/M_english.strings': _sf(_bx('[["\\u0001T",1,"XXXX"],["\\u0001T",2,"YYYYY"],["\\u0001T",3,"ZZZ"]]')).replace(b'XXXX', b'\xc9p\xe9e').replace(b'YYYYY', b'caf\xe9s').replace(b'ZZZ', b'1\x962')})
        self.m1('MInline', 'MInline.esp',
            _plg('[[["G","WEAP",[["WEAP",2064,[["E","I1"],["FULL","\\u0001BÉpée\\u0000"]]],["WEAP",2065,[["E","I2"],["FULL","\\u0001B1\x962\\u0000"]]]]]],'
            '{}]'))
        self.profile((mods := ['MInline', 'M']), (plugins := ['M.esp', 'MInline.esp']))
        _eq(False, 5, (pre := _f2(self.ctx, glyphs=None))['ok'], sub2(pre, 'counts', 'mojibake_left'))
        ae([], (res := self.fill(_jl('{"Épée":"銳劍","cafés":"咖啡館"}'), 'r14_other', learn=True))['rejected_entries'])
        m_str = next((_pfp(r) for r in res['resource_files'] if r['relative'] == 'Strings/M_english.strings'))
        _eq({1: '銳劍', 2: '咖啡館', 3: '1–2'}, {_jt('["WEAP",2064,"FULL",0]'): '銳劍', _jt('["WEAP",2065,"FULL",0]'): '1–2'},
            {k: _dec(v) for k, v in _f7(rbytes(m_str), 'strings').items()}, {k: v for f in res['files'] for k, v in _ftx(f).items() if k[0] == 'WEAP'})
        self.install(res, mods, plugins)
        _eq(True, 0, (post := _f2(self.ctx, glyphs=None))['ok'], sub2(post, 'counts', 'mojibake_left'))

    def test_round15_non_prose_raw_strings_precedence_accent_parent_inline_and_I_contraction(self):
        _t0 = self.m1
        _eq("I'd never allow it.", True, _f6('I悲 never allow it.'), _f11('I悲 never allow it.'))
        for keep in _jl('["I悲劇","UI悲","TrueHUD尋"]'):
            ae((keep, False), (_f6(keep), _f11(keep)), keep)
        _eq('咖啡館', '天真', tr._translation_for('caf廥', {'cafés': '咖啡館'}, 'translation_txt'), tr._translation_for('na鴳e', {'naïve': '天真'}, 'mcm_config'))
        at(tr._verified_target_pair('caf廥', '咖啡館', {'cafés': '咖啡館'}, surface='translation_txt'))
        non_prose = _bx('["\\u0001T",["\\u0001T",1,"\\u0001B2×2"],["\\u0001T",2,"\\u0001B§1.2"],["\\u0001T",3,"\\u0001B«1»"],["\\u0001T",4,"\\u0001BSkyrim\x99"],'
            '["\\u0001T",5,"\\u0001BÉTÉ"],["\\u0001T",6,"\\u0001B¡K¡K"],["\\u0001T",7,"\\u0001B???\x85\x85??????"],["\\u0001T",8,"\\u0001Bfoo\x81"]]')
        raw_tbl = _sf([(i, 'X' * len(b)) for i, b in non_prose])
        for i, b in non_prose:
            raw_tbl = raw_tbl.replace(('X' * len(b)).encode('ascii'), b, 1)
        _rep_raw, rep_chg = _f10(raw_tbl, 'strings', {}, {}, {})
        ae({1: '2×2', 2: '§1.2', 3: '«1»', 4: 'Skyrim™', 5: 'ÉTÉ', 6: '……'}, rep_chg)
        self.mod('LocDead', {'LocDead.esp': _pg('WEAP', b''.join((_ref('WEAP', 2048 + i, f'LD{i}', i) for i in range(1, 7))), 0, 1),
            'Strings/LocDead_english.strings': _sf([(i, 'X' * len(b)) for i, b in non_prose[:6]])})
        ld_b = rbytes((ld_s := (self.mo2 / 'mods/LocDead/Strings/LocDead_english.strings')))
        for _i, b in non_prose[:6]:
            ld_b = ld_b.replace(('X' * len(b)).encode('ascii'), b, 1)
        put(ld_s, ld_b)
        self.profile(['LocDead'], ['LocDead.esp'])
        (al_p := (self.base / 'allow.json')).write_text(_jd(_jl('{"schema":"modops.final-english-allowlist.v1","entries":[{"mod":"LocDead","text":"Skyrim™","reason":"brand"}]}')),
            'utf-8')
        res_ld = self.fill({}, 'r15_ld', mods=['LocDead'], plugins=['LocDead.esp'])
        _eq(True, 0, (fs_ld := _f2(self.ctx, allowlist_path=al_p, glyphs=None))['ok'], sub2(fs_ld, 'counts', 'mojibake_left'))
        self._drop_fill()
        _t0('BaseClean', 'Base.esm', _plg('[[["G","WEAP",[["WEAP",2048,[["E","B1"],["F","Base English Name"]]]]]],{}]'))
        _t0('OverRaw', 'Over.esp', _plg('[[["G","WEAP",[["WEAP",2048,[["E","B1"],["FULL","\\u0001B1\x962\\u0000"]]]]]],{"masters":["Base.esm"]}]'))
        _t0('ChildBase', 'Child.esp',
            _plg('[[["G","WRLD",[["WRLD",2048,[["E","W1"],["F","Orig"]]],["G","\\u0001B\\u0000\\b\\u0000\\u0000",[["CELL",2049,[["F","Camp"],["DATA","\\u0'
            '001B\\u0001\\u0000"]]]],1]]]],{}]'))
        _t0('DynWin', 'DynDOLOD.esp', _plg('[[["G","WRLD",[["WRLD",2048,[["E","W1"],["FULL","\\u0001B1\x962\\u0000"]]]]]],{"masters":["Child.esp"]}]'))
        self.profile((mods5 := _jl('["DynWin","ChildBase","OverRaw","BaseClean"]')),
            (plugins5 := _jl('["Base.esm","Over.esp","Child.esp","DynDOLOD.esp"]')))
        res5 = self.fill(_jl('{"Base English Name":"舊武器名稱","Camp":"營地"}'), 'r15_over_par', learn=True)
        _eq('1–2', '1–2', sub2((by_5 := {_pfn(f): _ftx(f) for f in res5['files']}), 'ModOps - CHT Fill - Over.esp', _jt('["WEAP",2048,"FULL",0]')),
            sub2(by_5, 'ModOps - CHT Fill - Child.esp', _jt('["WRLD",2048,"FULL",0]')))
        self.install(res5, mods5, plugins5)
        _eq(True, 0, (fs5 := _f2(self.ctx, glyphs=None))['ok'], sub2(fs5, 'counts', 'mojibake_left'))
        self.solo('InlineRawEn',
            {'InlineRawEn.esp': _plg('[[["G","WEAP",[["WEAP",2064,[["E","E1"],["FULL","\\u0001BBoethiah\x92s Pillow Book\\u0000"]]],["WEAP",2065,[["E","E2"],["FULL","\\u0001B'
            'cafés\\u0000"]]]]]],{}]')}, ['InlineRawEn.esp'])
        ae("Boethiah's Pillow Book", _ftx(sub2(self.fill({}, 'r15_en_empty'), 'files', 0))[_jt('["WEAP",2064,"FULL",0]')])
        _t0('InlineRawEnCht', 'InlineRawEn.esp',
            _plg('[[["G","WEAP",[["WEAP",2064,[["E","E1"],["Z","FULL","波伊西亞的枕邊書"]]],["WEAP",2065,[["E","E2"],["Z","FULL","cafés"]]]]]],{}]'))
        self.profile(['InlineRawEn', 'InlineRawEnCht'], ['InlineRawEn.esp'])
        ae('波伊西亞的枕邊書', _ftx(sub2((res_pos := self.fill({'cafés': '筑波咖啡'}, 'r15_en_pos')), 'files', 0))[_jt('["WEAP",2064,"FULL",0]')])
        self.install(res_pos, ['InlineRawEn', 'InlineRawEnCht'], ['InlineRawEn.esp'])
        (emp_p := (self.base / 'emp.json')).write_text(_jd({'entries': {'cafés': '筑波咖啡'}}, ensure_ascii=False), 'utf-8')
        sc_r2, *_ = _f29(self.ctx, emp_p)
        ae(_jt('[0,0,true,0]'), (*gv(sc_r2.report['overall'], 'CHS untranslated'), (fs_r2 := _f2(self.ctx, scan=sc_r2, glyphs=None))['ok'],
            sub2(fs_r2, 'counts', 'mojibake_left')))

    def test_round16_vmad_mcm_helper_loc_qust_gbk_cp1251_accent_and_verify_scan_none(self):
        _t5 = self.pf
        _t4 = self.m1
        _t3 = self.install
        _t2 = self.mod
        _t1 = self.ctx
        _t0 = self.base
        _eq('serve crème', 'piñata', {}, _f6('serve cr鋗e'), _f6('pi鎙ta'), _f30(b'{"text":"caf\\u00e9s"}', {'cafés': 'テスト'})[1])
        with pn(tr, 'SKSE_UI_CONFIG_PATH', (p := (_t0 / 'skse.json'))):
            wjson(p, _jl('{"files":{},"values":{},"compare_equipment":{"buttoncomparetext":"動態比對"}}'))
            ae('buttoncomparetext=動態比對\n', tr.fill_compare_translation_ini(b'buttoncomparetext=Compare\n')[0].decode())
        for gbk_s in _jl('["铁剑","雪漫城","耐力药水","恢复生命","默认配置","龍霄宮","任务","武器","杂项","兽人","猎人","狼人","高手","治疗","我们走","是我","尸鬼","建筑","确认","价值","剧毒","衣柜","广场","丝绸","告别","'
            '特别","毒蝎","愿望","昆虫","战马","根据","胜利","种族","万象","其余","苹果","叶子","黑暗兄弟会","你好，欢迎来到天际"]'):
            raw = gbk_s.encode('gbk')
            ae((gbk_s, True), (_dec(raw), _f8(raw)), gbk_s)
        for non_p, exp in _bx('["\\u0001T",["\\u0001T","\\u0001B100°C","100°C"],["\\u0001T","\\u0001BÉPÉE","ÉPÉE"],["\\u0001T","\\u0001Balways said \x81eRelease me\x81'
            'f","always said \'Release me\'"],["\\u0001T","\\u0001BJourneyman\x81fs Nook","Journeyman\'s Nook"],["\\u0001T","\\u0001B\x81u\x83A\x83C'
            '\x83A\x83\x93\x83\\\\\x81[\x83h\x81v","「アイアンソード」"],["\\u0001T","\\u0001B\x8d@","�@"]]'):
            ae((exp, True), (_dec(non_p), _f8(non_p)), non_p)
        for ru in _jl('["Дракон","Кольцо","Амулет","Ёлка","Воин","Стрела","Сила","Свет","Гора","Море","Небо","Лицо","Босмер","Скелет","воин"]'):
            raw = ru.encode('cp1251')
            ae((ru, True), (_dec(raw), _f8(raw)), ru)
        for c950 in _jl('["鐵劍","錐錦錡","解鎖","[隱藏]"]'):
            raw = c950.encode('cp950')
            ae((c950, False), (_dec(raw), _f8(raw)), c950)
        _eq({1: 'Iron Sword', 2: 'Steel Sword'}, {1: '龍臨堡', 2: '預設配置'}, _f10(_sf([(1, '???'), (2, 'Y' * 9)]).replace(b'Y' * 9,
            b'\xe9\x93\x81\xef\xbf\xbd\xe5\x89\x91'), 'strings', {}, {}, {1: b'Iron Sword', 2: b'Steel Sword'})[1],
            _f10(_sf([(1, 'X' * 6), (2, 'Y' * 8)]).replace(b'X' * 6, b'\xfd\x88\xcf\xf6\x8cm').replace(b'Y' * 8, b'\xc4\xac\xc8\xcf\xc5\xe4\xd6\xc3'),
            'strings', {}, {}, {})[1])
        _t2('TrueHUDMod', {'TrueHUD.esl': _p1('QUST', 2048, [_ed('THMCM'), sub('VMAD', vmad('True HUD', ('General',))), _fu('True HUD Quest')]),
            'MCM/Config/TrueHUD/config.json': b'{"modName": "TrueHUD", "displayName": "TrueHUD"}'})
        _t2('LocQust', {'LocQust.esp': _pg('QUST', record('QUST', 2049, [_ed('LQ'), sub('VMAD', vmad('Ignored', ('Page1',))), _fu(1)]) + record('QUST',
            2050, [_ed('LQ4'), sub('VMAD', b'\x05\x00\x02\x00'), _fu(1)]) + record('QUST', 2051,
            [_ed('LQBad'), sub('VMAD', b'\x81\x01\x02\x00\x00\x00'), _fu(1)]), 0, 1), 'Strings/LocQust_english.strings': _sf([(1, 'Loc Quest')])})
        ae([], [t for t in _rpt(self.mo2 / 'mods/LocQust/LocQust.esp')['texts'] if t[3] == 'VMAD'])
        _t4('HealPref', 'BaseH.esp', _plg('[[["G","WEAP",[["WEAP",2064,[["E","H1"],["F","Old Name"]]]]]],{}]'))
        _t4('HealOver', 'OverH.esp', _plg('[[["G","WEAP",[["WEAP",2064,[["E","H1"],["F","Boethiah抯 Pillow"]]]]]],{"masters":["BaseH.esp"]}]'))
        _t4('AccentMod', 'Accent.esp', _plg('[[["G","WEAP",[["WEAP",2080,[["E","A1"],["F","cafés"]]],["WEAP",2081,[["E","A2"],["F","Épée"]]]]]],{}]'))
        _t2('GbkInline',
            {'GbkInline.esp': _plg('[[["G","WEAP",[["WEAP",2096,[["E","G1"],["FULL","\\u0001BÄ¬ÈÏÅäÖÃ\\u0000"]]],["WEAP",2097,[["E","G2"],["FULL","\\u0001Bç\xad\x91æ³¢å\x8a'
            '\x8d\\u0000"]]],["WEAP",2099,[["E","G4"],["FULL","\\u0001BÊ¬¹í\\u0000"]]],["WEAP",2098,[["E","G3"],["FULL","\\u0001BRejectPos\x92s Item'
            '\\u0000"]]]]]],{}]'), 'GbkInlineCht.esp': _plg('[[["G","WEAP",[["WEAP",2098,[["E","G3"],["F","拒絕翻譯"]]]]]],{}]')})
        self.profile((mods := _jl('["GbkInline","AccentMod","HealOver","HealPref","LocQust","TrueHUDMod"]')),
            (plgs := _jl('["TrueHUD.esl","LocQust.esp","BaseH.esp","OverH.esp","Accent.esp","GbkInline.esp"]')))
        res16 = self.fill(_jl('{"True HUD Quest":"真實任務","True HUD":"真實 HUD","General":"一般","Loc Quest":"本地任務","Old Name":"Old Name","cafés":"咖啡館","Boethiah\'s Pillow":'
            '"Boethiah\'s Pillow","筑波劍":"筑波劍"}'), 'r16_fill1')
        ae({_jt('["QUST",2048,"FULL",0]'): '真實任務', _jt('["QUST",2048,"VMAD",0]'): 'True HUD', _jt('["QUST",2048,"VMAD",1]'): 'General'},
            (by16 := {_pfn(f): _ftx(f) for f in res16['files']})['ModOps - CHT Fill - TrueHUD.esp'])
        af('LocQust' in str(sub2(res16, 'skipped', 'records')))
        _eq('咖啡館', "Boethiah's Pillow", '預設配置', '尸鬼', sub2(by16, 'ModOps - CHT Fill - Accent.esp', _jt('["WEAP",2080,"FULL",0]')),
            sub2(by16, 'ModOps - CHT Fill - OverH.esp', _jt('["WEAP",2064,"FULL",0]')),
            sub2(by16, 'ModOps - CHT Fill - GbkInline.esp', _jt('["WEAP",2096,"FULL",0]')),
            sub2(by16, 'ModOps - CHT Fill - GbkInline.esp', _jt('["WEAP",2099,"FULL",0]')))
        _t3(res16, mods, plgs)
        res_empty = _bcf(_t1, _jl('{"True HUD Quest":"真實任務","Loc Quest":"本地任務","cafés":"咖啡館"}'), _t0 / 'r16_fill2' / FN)
        ae('預設配置', sub2({_pfn(f): _ftx(f) for f in res_empty['files']}, 'ModOps - CHT Fill - GbkInline.esp', _jt('["WEAP",2096,"FULL",0]')))
        _t4('RejectPosCht', 'GbkInline.esp', _plg('[[["G","WEAP",[["WEAP",2098,[["E","G3"],["F","無關翻譯"]]]]]],{}]'))
        _t4('GbkInline', 'GbkInline.esp',
            _plg('[[["G","WEAP",[["WEAP",2096,[["E","G1"],["FULL","\\u0001BÄ¬ÈÏÅäÖÃ\\u0000"]]],["WEAP",2097,[["E","G2"],["Z","FULL","Iron Sword"]]],["WEAP'
            '",2098,[["E","G3"],["FULL","\\u0001BRejectPos\x92s Item\\u0000"]]]]]],{}]'))
        self.profile(_jl('["GbkInline","RejectPosCht","AccentMod","TrueHUDMod","LocQust"]'),
            _jl('["TrueHUD.esl","LocQust.esp","Accent.esp","GbkInline.esp"]'))
        with po(tr, 'reuse_problem', se=lambda en, _c: 'forced' if 'RejectPos' in en else None):
            r_rej = _bcf(_t1,
                _jl('{"Iron Sword":"筑波之劍","True HUD Quest":"真實任務","Loc Quest":"本地任務","cafés":"咖啡館","Boethiah\'s Pillow":"波伊西亞之枕","Boethiah\'s Pillow Book'
                '":"波伊西亞之書"}'), _t0 / 'r16_rej' / FN)
        ae("RejectPos's Item", texts(next((_pfp(f) for f in r_rej['files'] if f['source'] == 'GbkInline.esp')))[_jt('["WEAP",2098,"FULL",0]')])
        self.learn(_jl('{"Iron Sword":"筑波之劍","True HUD Quest":"真實任務","Loc Quest":"本地任務","cafés":"咖啡館","RejectPos\'s Item":"拒後名"}'))
        _t3(_bcf(_t1, tr.load_dictionary(_t5(_f21)), _t0 / 'r16_fin' / FN), _jl('["GbkInline","RejectPosCht","AccentMod","TrueHUDMod","LocQust"]'),
            _jl('["TrueHUD.esl","LocQust.esp","Accent.esp","GbkInline.esp"]'))
        ae(_jt('[true,0,0,0]'), ((rep_none := _f2(_t1, glyphs=None))['ok'], *gv(rep_none['counts'], 'english_left simplified_left mojibake_left')))
        smf_ini = '[General]\nToggleKey = F1\n\n[Fonts] ; font config\nPrimaryFont = Futura Condensed (EN) ; comment\nEnableChinese = false ; off\nEnableJapanese = false\n\n[DebugFont] ; debug\nPrimaryFont = KeepMe\n'
        self.solo('SmfCsMod',
            mk('SKSE/Plugins/SKSEMenuFramework.ini SKSE/Plugins/CommunityShaders/Themes/Dark.json SKSE/Plugins/CommunityShaders/Translations/en.json SKS'
            'E/Plugins/po3_NameThoseAshpiles.ini Interface/tweenoptions/demo.json', smf_ini.replace('\n', '\r\n'), '{"name": "Active"}\n', '{\n  "_meta": {\n    "language": "English",\n    "locale": "en"\n  },\n  "common.active": "Active",\n  "common.missing": "Untranslated Key"\n}\n', "[Strings]\nname = [npc]'s [ashpile]\n", '{"menuName": "Skills"}\n'), [])
        inp_before = _f23(_t1)
        at({'modops_lstring.py', 'modops_vfs_engine.py'} <= {Path(p).name for p in inp_before['files']})
        put((ov_smf := (self.mo2 / 'overwrite' / tr._SMF_FONT_INI)), smf_ini)
        at(inp_before != _f23(_t1))
        ov_smf.unlink()
        ae(inp_before, _f23(_t1))
        sc18 = self._scan()
        patched_raw, patched_chg = tr._patch_smf_font_ini(smf_ini.encode())
        ae(_jt('[{"primaryfont":"Futura Condensed (CN)","enablechinese":"true"},{},true,{"primaryfont":"Futura Condensed (CN)","enablechinese":"true"}]'),
            (patched_chg, tr._patch_smf_font_ini(patched_raw)[1], 'PrimaryFont = KeepMe' in patched_raw.decode(),
            tr._patch_smf_font_ini(b'[Fonts]\nPrimaryFont = Futura Condensed (CN) ; stale\nEnableChinese = true ; stale\n')[1]))
        r18 = _bcf(_t1, _jl('{"Active":"啟用","Skills":"技能"}'), _t0 / 'r18_fill' / FN, scan=sc18)
        at('SKSE/Plugins/CommunityShaders/Translations/en.json' not in (by_rel := {row['relative']: _pfp(row) for row in r18['resource_files']})
            and 'SKSE/Plugins/CommunityShaders/Themes/Dark.json' in by_rel)
        ae(_jt('["Futura Condensed (CN)","true","zh_TW","繁體中文","啟用","Untranslated Key"]'),
            (next((l.split('=',
            1)[1].strip() for l in by_rel['SKSE/Plugins/SKSEMenuFramework.ini'].read_text('utf-8').splitlines() if l.startswith('PrimaryFont'))),
            next((l.split('=',
            1)[1].strip() for l in by_rel['SKSE/Plugins/SKSEMenuFramework.ini'].read_text('utf-8').splitlines() if l.startswith('EnableChinese'))),
            sub2((cs_doc := _jl(by_rel['SKSE/Plugins/CommunityShaders/Translations/zh_TW.json'].read_text('utf-8'))), '_meta', 'locale'),
            sub2(cs_doc, '_meta', 'language'), *gv(cs_doc, 'common.active common.missing')))
        at('Interface/ImGuiIcons/Fonts/JunkItOverlay-CJK.ttf' not in by_rel and [('skse_ui', 'Untranslated Key')] == [gv(g,
            'surface text') for g in sub2(r18, 'skipped', 'gaps')] and ('po3_NameThoseAshpiles.ini' in ','.join(by_rel)))
        md((sync_tgt := (_t0 / 'sync_tgt')) / 'SKSE/Plugins/communityshaders/themes')
        put(sync_tgt / 'SKSE/Plugins/communityshaders/themes/Dark.json', 'old')
        modops._sync_fill_dir(_t0 / 'r18_fill', sync_tgt)
        ae(_jl(by_rel['SKSE/Plugins/CommunityShaders/Themes/Dark.json'].read_text('utf-8')),
            rjson(sync_tgt / 'SKSE/Plugins/communityshaders/themes/Dark.json'))
        _t3(r18, ['SmfCsMod'], [])
        ae(1, sub2((sc19_en := self._scan()).report, 'overall', 'EN'))
        _eq(False, 1, (rep19 := self.vfw(sc19_en))['ok'], sub2(rep19, 'counts', 'english_left'))
        self._drop_fill()
        self.solo('HintUiMod',
            _jl('{"SKSE/Plugins/CommunityShaders/Translations/en.json":"{\\"k\\": \\"Build\\"}\\n","Interface/tweenoptions/demo.json":"{\\"menuName\\": '
            '\\"Myriad\\"}\\n"}'), [])
        (h20 := (_t0 / 'dict20.json')).write_text(_jd(_jl('{"entries":{"Build":"筑城之劍","Myriad":"万象之書"}}'), ensure_ascii=False), 'utf-8')
        put(_t5(_f21), rtxt(h20))
        _eq(0, 2, sub2((p20 := tr.cht_pipeline(_t1, _t0 / 'r20_pipe', h20)), 'coverage', 'after')['CHS'], sub2(p20, 'coverage', 'after')['CHT'])
        _t3(_bcf(_t1, tr.load_dictionary(h20), _t0 / 'r20_fill' / FN), ['HintUiMod'], [])
        ae(_jt('[true,0,0]'), ((r20 := self.vfw())['ok'], *gv(r20['counts'], 'english_left simplified_left')))
        self._drop_fill()
        _t2('ProvBase',
            {'ProvBase.esm': _plg('[[["G","MGEF",[["MGEF",2048,[["E","PB"],["DNAM","\\u0001B\\u0001\\u0000\\u0000\\u0000"]]]]]],{"localized":true}]'),
            'Strings/ProvBase_english.strings': _sf([(1, '原始繁中')])})
        _t2('ProvMid',
            {'ProvMid.esp': _plg('[[["G","MGEF",[["MGEF",2048,[["E","PB"],["DNAM","\\u0001B\\u0001\\u0000\\u0000\\u0000"]]]]]],{"masters":["ProvBase.esm"],"localized":tru'
            'e}]'), 'Strings/ProvMid_english.strings': _sf([(1, 'Drain Health')])})
        _t2('ProvTop',
            {'ProvTop.esp': _plg('[[["G","MGEF",[["MGEF",2048,[["E","PB"],["DNAM","\\u0001B\\u0001\\u0000\\u0000\\u0000"]]]]]],{"masters":["ProvBase.esm"],"localized":tru'
            'e}]'), 'Strings/ProvTop_english.strings': _sf([(1, 'Drain Health')])})
        self.profile(_jl('["ProvBase","ProvMid","ProvTop"]'), _jl('["ProvBase.esm","ProvMid.esp","ProvTop.esp"]'))
        (d21 := (_t0 / 'dict21.json')).write_text(_jd({'entries': {'Drain Health': '吸取生命'}}, ensure_ascii=False), 'utf-8')
        put(_t5(_f21), rtxt(d21))
        _eq(100.0, 0, sub2((p21_r1 := tr.cht_pipeline(_t1, _t0 / 'r21_p1', d21)), 'coverage', 'after')['percent_cht'],
            sub2(p21_r1, 'coverage', 'after')['EN'])
        _t3(_bcf(_t1, {'Drain Health': '吸取生命'}, _t0 / 'r21_f1' / FN), _jl('["ProvBase","ProvMid","ProvTop"]'),
            _jl('["ProvBase.esm","ProvMid.esp","ProvTop.esp"]'))
        _eq(100.0, 0, True, 0, '原始繁中', sub2((p21_r2 := tr.cht_pipeline(_t1, _t0 / 'r21_p2', d21)), 'coverage', 'after')['percent_cht'],
            sub2(p21_r2, 'coverage', 'after')['EN'], (r21_v := self.vfw())['ok'], sub2(r21_v, 'counts', 'english_left'),
            tr.harvest_dictionary(self._scan())['entries'].get('Drain Health'))
        self._drop_fill()
        self.solo('McmIdMod',
            _jl('{"SKSE/Plugins/MCM-Unlocked_UserData.json":"{\\"T::TrueHUD\\": {\\"Name\\": \\"TrueHUD\\"}}\\n","SKSE/Plugins/po3_NameThoseAshpiles.ini"'
            ':"[Strings]\\nname = [npc]\'s [ashpile]\\n"}'), [])
        (d21_ui := (_t0 / 'dict21_ui.json')).write_text(_jd({'entries': {'TrueHUD': '万象真實HUD'}}, ensure_ascii=False), 'utf-8')
        put(_t5(_f21), rtxt(d21_ui))
        at(tr._verified_target_pair("[npc]'s [ashpile]", '[npc]的[ashpile]', {}, surface='skse_ui'))
        p21_ui = tr.cht_pipeline(_t1, _t0 / 'r21_ui', d21_ui)
        _t3(_bcf(_t1, tr.load_dictionary(d21_ui), _t0 / 'r21_uif' / FN), ['McmIdMod'], [])
        ae(_jt('[0,2,true,0,0]'), (sub2(p21_ui, 'coverage', 'after')['CHS'], sub2(p21_ui, 'coverage', 'after')['CHT'], (r21_uiv := self.vfw())['ok'],
            *gv(r21_uiv['counts'], 'english_left simplified_left')))
        self.solo('CsThemeOnly', {'SKSE/Plugins/CommunityShaders/Themes/Dark.json': '{"DisplayName": "Dark Theme"}\n'}, [])
        put(_t5('loadorder.txt'), '')
        self.learn({'Dark Theme': '深色主題'})
        stale_p = (out_fill := self.fp()) / 'SKSE/Plugins/communityshaders/themes/Dark.json'
        put(stale_p, 'stale')
        modops.write_json(out_fill / _f3, mk('schema mod outputs plugins', 'modops.cht-fill-receipt.v1', FM,
            {'SKSE/Plugins/communityshaders/themes/Dark.json': _f0(stale_p)}, []))
        (cat_f := (_t0 / 'empty_cat.json')).write_text('{"entries": []}', 'utf-8')
        _t1.catalogue, real_sync = (cat_f, modops._sync_fill_dir)
        with po(modops, '_swap_fill_dir', se=lambda o, p, _pv: (real_sync(p, o), 'inplace')[1]), po(mt, 'sync_hand_dictionary'):
            g1 = self._gen()
            g2 = self._gen()
        _eq(False, True, g1['cached'], g2['cached'])

    def test_round22_decode_overlap_validation_receipts_and_copies(self):
        _t1 = self.fp
        _t0 = self.m1
        for w in _jl('["独孤城","魔法","宝剑","炼金","金币","巨龙","帝国","钢剑","恶魔","毁灭","格挡","等级","关闭","附魔","扒窃","皮革","强大","强度","进阶皮肤","魔法值。","你是从哪裡来到天际省的？","物理次粗糙度倍率","清空"'
            ',"看着","我们走着瞧","黑暗兄弟会","兽人","猎人","狼人","高手","治疗","我们走","是我"]'):
            ae(w, _dec(w.encode('gbk')), w)
        for ru in _jl('["ВНИМАНИЕ","ОРУЖИЕ","СВИТОК","ДРАКОН","ВОИН","ВОДА","ЗМЕЯ","МЕНЮ","СТАТУС","СТРЕЛА","СИЛА","ГОРА","КОЛЬЦО","ЁЛКА","Внимание","Морозный '
            'паук"]'):
            self._ok_enc(ru, 'cp1251')
        for c950 in _jl('["可悲","令人悲傷","HP 可悲","參數","敏捷","僅 AO","魔法值。"]'):
            ae(c950, _dec(c950.encode('cp950')), c950)
        for raw, exp in _bx('["\\u0001T",["\\u0001T","\\u0001BI´d","I\'d"],["\\u0001T","\\u0001Bdon´t","don\'t"],["\\u0001T","\\u0001Bhe´s","he\'s"],["\\u0001T","\\u'
            '0001BI´m","I\'m"]]'):
            self._ok_raw(exp, raw)
        _t0('PosBase', 'PosBase.esp',
            _plg('[[["G","WEAP",[["WEAP",2048,[["E","P1"],["Z","FULL","Tsukuba Edge"]]],["WEAP",2049,[["E","P2"],["Z","FULL","Tsukuba Edge"]]]]]],{}]'))
        _t0('PosCht', 'PosBase.esp',
            _plg('[[["G","WEAP",[["WEAP",2048,[["E","P1"],["Z","FULL","築波利刃"]]],["WEAP",2049,[["E","P2"],["Z","FULL","築波鋒刃"]]]]]],{}]'))
        ja_src = 'ソリチュードの筑波刃'
        _t0('JaShip', 'JaShip.esp', _p1('WEAP', 2064, [_ed('J1'), _fu(ja_src)]))
        _t0('OwnerRes', 'Interface/Translations/OwnerRes_english.txt',
            b'\xff\xfe$\x00k\x001\x00\t\x00B\x00a\x00n\x00i\x00s\x00h\x00 \x00D\x00a\x00e\x00d\x00r\x00a\x00\r\x00\n\x00')
        _t0('OwnerResCht', 'Interface/Translations/OwnerRes_english.txt', b'\xff\xfe$\x00k\x001\x00\t\x00E\x9a\x10\x90T\x9b\xcfeQ{\xd8X\r\x00\n\x00')
        (ja_p := (self.base / 'ja22.json')).write_text(_jd({'schema': tr.JAPANESE_SOURCE_SCHEMA,
            'entries': [mk('plugin formid subrecord n ja cht', 'JaShip.esp', 'jaship.esp:000810', 'FULL', 0, ja_src, '雪漫筑波之刃')]}, ensure_ascii=False),
            encoding='utf-8')
        self.profile((mods22 := _jl('["OwnerResCht","OwnerRes","JaShip","PosBase","PosCht"]')), (plgs22 := ['PosBase.esp', 'JaShip.esp']))
        _v0 = self.base / 'r22_fill'
        with pn(tr, 'JAPANESE_SOURCE_PATH', ja_p):
            built22 = _bcf(self.ctx, {}, _v0 / FN, japanese_source=ja_p)
            ae('白漫筑波之刃', texts(next((_pfp(f) for f in built22['files'] if f['source'] == 'JaShip.esp')))[_jt('["WEAP",2064,"FULL",0]')])
            self.install(built22, mods22, plgs22)
            _f14(_v0 / _f4, _t1(_f4))
            _eq('築波利刃', '驅逐魔神築壘', texts(_t1('ModOps - CHT Fill - PosBase.esp'))[_jt('["WEAP",2048,"FULL",0]')],
                tr.parse_translation_txt(_t1('Interface/Translations/OwnerRes_english.txt'))['$k1'])
            with po(tr, '_verified_target_pair', False):
                ae(('驅逐魔族筑壘', '驅逐魔神築壘'), sub2(self._val_tgts(), 'translation_txt', _jt('["interface/translations/ownerres_english.txt","$k1",0]')))
            ain(_jt('["posbase.esp",2048,"FULL",0]'), self._val_tgts()['plugin_text'])
            ae(_jt('[true,0,0,0]'), ((rep22 := self.final())['ok'], *gv(rep22['counts'], 'english_left japanese_left taiwan_unify_left')))
            self.profile(_jl('["OwnerResCht","OwnerRes","JaShip","PosBase"]'), plgs22)
            self.install(built22, _jl('["OwnerResCht","OwnerRes","JaShip","PosBase"]'), plgs22)
            _f14(_v0 / _f4, _t1(_f4))
            ain(_jt('["posbase.esp",2048,"FULL",0]'), self._val_tgts()['plugin_text'])
            at(self.final()['ok'])
            put((fill_p := _t1('ModOps - CHT Fill - PosBase.esp')), rbytes(fill_p).replace(b'\xe7\xaf\x89\xe6\xb3\xa2\xe5\x88\xa9\xe5\x88\x83',
                b'\xe7\xad\x91\xe6\xb3\xa2\xe4\xba\x82\xe6\x94\xb9'))
            af(_jt('["posbase.esp",2048,"FULL",0]') in self._val_tgts()['plugin_text'])
            _eq(False, 1, (rep_bad := self.final())['ok'], sub2(rep_bad, 'counts', 'english_left'))
        md(self.game / 'Data/Strings')
        _puts(self.game, {'Data/Update.esm': _plg('[[["G","WEAP",[["WEAP",2048,[["E","U1"],["F",1]]]]]],{"localized":true}]'),
            'Data/Strings/Update_english.strings': _sf([(1, 'Goat')])})
        _t0('CleanedMasters', 'Update.esm', _plg('[[["G","WEAP",[["WEAP",2048,[["E","U1"],["F",1]]]]]],{"localized":true}]'))
        self.fm({'Update.esm': _plg('[[["G","WEAP",[["WEAP",2048,[["E","U1"],["F","山羊"]]]]]],{}]'), 'Strings/Update_english.strings': _sf([(1, '山羊')])})
        self.profile([FM, 'CleanedMasters'], ['Update.esm'])
        _eq([tr.GAME_LABEL, 'CleanedMasters'], 0, [], {}, plk(tr.plugin_copies((sc_copy := self._scan()))['update.esm'], 'mod'),
            tr._decoded_copy(sc_copy, sub2(tr.plugin_copies(sc_copy), 'update.esm', 0))['cht'], tr.fit_table(sc_copy),
            tr.harvest_dictionary(sc_copy)['entries'])

    def test_round23_r22_adversarial_regressions(self):
        _t0 = self.fp
        _s0 = self.m1
        for w in _jl('["等級１０","●開啟","○關閉","※注意：★推薦★","等級ＡＢＣ","安裝mod後重新啟動","開啟debug模式","請安裝skse後再試","雙持重擊flag，用以簡化判定條件","版本1的mod列表","谷奪","谷乾","每賜","求賜","I悲劇","'
            'NPC悲劇","HP悲劇","Boss悲鳴","A悲傷"]'):
            ae(w, _dec(w.encode('cp950')), w)
        for w in _jl('["等级１０","攻击力＋１０","开启debug模式","召唤骷髅马","召唤黑骷髅","龙骨马铠","雷霆斗篷","雷霆风暴","翡翠谷","德雷莫拉戟","匕首风格 (大家)","琥珀","蝙蝠","蜥蜴","琥珀领","湮灭引擎","茱莉亚","噤声"]'):
            ae(w, _dec(w.encode('gbk')), w)
        for raw, exp in _bx('["\\u0001T",["\\u0001T","\\u0001BMjöllnir","Mjöllnir"],["\\u0001T","\\u0001BÉlan","Élan"]]'):
            self._ok_raw(exp, raw)
        at(not {'é', '\uf0d7'} & _f31()[5] and _f26('驅逐外來神祇筑波', '驅逐魔神祇筑波', {}, surface='translation_txt')
            and (not _f26('Banish Daedra', '驅逐魔族筑波', {'Banish Daedra': '驅逐魔神筑波'}, surface='translation_txt')))
        _s0('ChsUnifyMod', 'ChsUnify.esp', plugin_bytes([group('WEAP', _ref('WEAP', 2048, 'W1', '雪漫筑波劍')),
            group('QUST', record('QUST', 2049, [_ed('Q1'), sub('VMAD', vmad('全屏筑波配置'))]))]))
        _s0('QlMod', 'Interface/Translations/QuickLootIE_english.txt',
            b'\xff\xfe$\x00q\x00l\x00i\x00e\x00_\x00O\x00t\x00h\x00e\x00r\x00\t\x00E\x00x\x00i\x00t\x00\r\x00\n\x00')
        self.profile(['QlMod', 'ChsUnifyMod'], ['ChsUnify.esp'])
        self.learn((ql_dict := _jl('{"Exit":"離開","Enchanted Items":"万象附魔物品"}')))
        by_u = _ftx(sub2((built_u := self.fill(ql_dict, 'r23_u')), 'files', 0))
        _eq('白漫筑波劍', '全螢幕筑波設定', by_u[_jt('["WEAP",2048,"FULL",0]')], by_u[_jt('["QUST",2049,"VMAD",0]')])
        self.install(built_u, ['QlMod', 'ChsUnifyMod'], ['ChsUnify.esp'])
        _f14(self.base / 'r23_u' / _f4, _t0(_f4))
        ae(_jt('[true,0,0]'), ((rep_u := self.final())['ok'], *gv(rep_u['counts'], 'english_left taiwan_unify_left')))
        _s0('SpoofA', 'SpoofA.esp', _plg('[[["G","WEAP",[["WEAP",2048,[["E","S1"],["F","Alpha Edge"]]]]]],{}]'))
        _s0('SpoofB', 'SpoofB.esp', _plg('[[["G","WEAP",[["WEAP",2048,[["E","S1"],["F","Alpha Edge"]]]]]],{}]'))
        _s0('PosCht2', 'SpoofA.esp', _plg('[[["G","WEAP",[["WEAP",2048,[["E","S1"],["F","萬象鋒刃"]]]]]],{}]'))
        fa = _t0('ModOps - CHT Fill - SpoofA.esp')
        fb = _t0('ModOps - CHT Fill - SpoofB.esp')
        self.fm({fa.name: _plg('[[["G","WEAP",[["WEAP",2048,[["E","S1"],["F","筑波冒充"]]]]]],{"masters":["SpoofA.esp"]}]'),
            fb.name: _plg('[[["G","WEAP",[["WEAP",2048,[["E","S1"],["F","筑波冒充"]]]]]],{"masters":["SpoofB.esp"]}]')})
        self.receipt({fa.name: {'sha256': _f0(fa), 'entries': _jl('[["SpoofB.esp","spoofb.esp",2048,"FULL",0,"Alpha Edge","筑波冒充"]]')}})
        self.profile([FM, 'SpoofB', 'SpoofA', 'PosCht2'], ['SpoofA.esp', 'SpoofB.esp', fa.name, fb.name])
        af(_jt('["spoofb.esp",2048,"FULL",0]') in self._val_tgts()['plugin_text'])
        self.receipt({fb.name: {'sha256': _f0(fb), 'entries': _jl('[["SpoofB.esp","spoofb.esp",2048,"FULL",0,"Alpha Edge","筑波冒充"]]')}})
        af(_jt('["spoofb.esp",2048,"FULL",0]') in tr._validated_installed_fill_targets(self._scan(), {'Alpha Edge': '阿爾法鋒刃'})['plugin_text'])
        _s0('Worship', 'Worship.esp', _plg('[[["G","WEAP",[["WEAP",2080,[["E","W2"],["F","Worship Aedra"]]]]]],{}]'))
        self.fm1((fw := _t0('ModOps - CHT Fill - Worship.esp')).name,
            _plg('[[["G","WEAP",[["WEAP",2080,[["E","W2"],["F","崇拜諸神筑波"]]]]]],{"masters":["Worship.esp"]}]'))
        self.receipt({fw.name: {'sha256': _f0(fw), 'entries': _jl('[["Worship.esp","worship.esp",2080,"FULL",0,"Worship Aedra","崇拜諸神筑波"]]')}})
        self.profile([FM, 'Worship'], ['Worship.esp', fw.name])
        self._ok_fin(False)
        _s0('JaUnify', 'JaUnify.esp', _plg('[[["G","WEAP",[["WEAP",2096,[["E","J9"],["F","ソリチュードの刃"]]]]]],{}]'))
        self.fm1((fj := _t0('ModOps - CHT Fill - JaUnify.esp')).name,
            _plg('[[["G","WEAP",[["WEAP",2096,[["E","J9"],["F","雪漫筑波刃"]]]]]],{"masters":["JaUnify.esp"]}]'))
        (ja_bad := (self.base / 'ja23.json')).write_text(_jd({'schema': tr.JAPANESE_SOURCE_SCHEMA,
            'entries': _jl('[{"plugin":"JaUnify.esp","formid":"jaunify.esp:000830","subrecord":"FULL","n":0,"ja":"ソリチュードの刃","cht":"雪漫筑波刃"}]')},
            ensure_ascii=False), encoding='utf-8')
        self.profile([FM, 'JaUnify'], ['JaUnify.esp', fj.name])
        with pn(tr, 'JAPANESE_SOURCE_PATH', ja_bad):
            af(_jt('["jaunify.esp",2096,"FULL",0]') in self._val_tgts()['plugin_text'])
        for bad_entries in _jt('[null,[[123,"worship.esp",2080,"FULL",0,"a","b"]],[["Worship.esp",["o"],2080,"FULL",0,"a","b"]],[["Worship.esp","worship.esp",true,"FULL'
            '",0,"a","b"]]]'):
            wjson(_t0(_f4), {'schema': _f28, 'fills': {fw.name: {'sha256': _f0(fw), 'entries': bad_entries}}})
            ae({}, _f13(self._scan())[0])
        for bad_ja in _jt('[null,[{"plugin":"J.esp","formid":"j.esp:800","subrecord":["FULL"],"n":0,"ja":"あ","cht":"甲"}],[{"plugin":"J.esp","formid":"j.esp:800","s'
            'ubrecord":"FULL","n":true,"ja":"あ","cht":"甲"}]]'):
            wjson(ja_bad, {'schema': tr.JAPANESE_SOURCE_SCHEMA, 'entries': bad_ja}, ensure_ascii=False)
            ae(_jt('[{},{"malformed row":1}]'), tr.read_japanese_source(ja_bad))
        out23, park_d = self.cache_sandbox(23, esp=False)
        with po(modops, '_swap_fill_dir', se=lambda o, p, _pv: (_f22(p, o, dirs_exist_ok=True), 'inplace')[1]), po(mt, 'sync_hand_dictionary'):
            g_ok = self._gen()
            rec_d = rjson((rec_p := (out23 / _f3)))
            rec_d['plugins'] = [123]
            wjson(rec_p, rec_d)
            g_nonstr = self._gen()
            self.park_fill(out23, park_d)
            _f5(out23)
            with po(modops, '_is_link', se=lambda p: Path(p) == park_d / 'reports'):
                g_park = self._gen()
        ae(_jt('[false,false,false]'), (g_ok['cached'], g_nonstr['cached'], g_park['cached']))

    def test_round24_r23_adversarial_regressions(self):
        _s0 = self.m1
        for s in _jl('["我們只能說，兩者皆是，也兩者皆非──那是神聖的奧秘。","他說──不。","<p align=\\"center\\">飢腸轆轆</p>","飢腸轆轆","魚缸","火砲","櫥櫃","（打嗝）","*嘟囔*","亞沃","黑檀岩驚厥戰錘","[pagebreak]飢'
            '腸轆轆","<font face=\\"$HandwrittenFont\\" size=\\"18\\"><b>4E 201 飢腸轆轆</b></font>","有bug嗎","按shift鍵","第1頁mod","【高】","＃1 護甲"]'):
            self._ok_enc(s, 'cp950')
        for s in _jl('["有bug吗","按shift键","第1页mod","你是从哪里来到天际省的？"]'):
            self._ok_enc(s, 'gbk')
        for s in _jl('["Mjöllnir","Élan","Épée","L\'Épée","Dovahkiin’s Épée","I’d","don’t"]'):
            ae(s.translate(tr._ASCII_PUNCT), _dec(s.encode('cp1252')), s)
        for g in _jl('["【高】","【低】","【边框】","【马厩】","【剑】","《龙》","“好”","“不”","‘不’","「风」","『冰』","〈火〉","〔雷〕","那……","不……","嘿嘿……","嘿嘿嘿嘿……"]'):
            ae((g, True), (_dec((raw := g.encode('gbk'))), _f8(raw)), g)
        af(_f8(b'\xa1i\xb0\xaa\xa1j') or _f8(b'\xa1\xad1 \xc5@\xa5\xd2'))
        for ru in _jl('["Всё","Шёлк","«Довакин пришёл» — и ушёл.","ВОДА","ВОИН","ЗМЕЯ","МЕНЮ"]'):
            self._ok_enc(ru, 'cp1251')
        u4, _ = tr.usable_dictionary(_jl('{"You came here with “good intentions”…":"你懷著「善意」而來……","That “test”":"顯式曲引號","That \\"test\\"":"顯式直引號","測試……":"繁體測試……"}'))
        at(('你懷著「善意」而來……', '顯式直引號') == (u4.get('You came here with "good intentions"...'), u4.get('That "test"')) and '測試......' not in u4
            and ('你懷著「善意」而來……' == tr._translation_for(_dec(b'You came here with \x93good intentions\x94\x85'), u4, 'plugin'))
            and _f26('驅逐外來神祇', '驅逐魔神祇', {}, surface='translation_txt') and (not _f26('魔神與外來神祇', '外來神與魔神祇', {}, surface='translation_txt'))
            and (not _f26('驅逐魔神祇', '驅逐外來神祇', {}, surface='translation_txt')))
        _s0('OwnR24Base', 'Interface/Translations/OwnR24_english.txt',
            b'\xff\xfe$\x00k\x001\x00\t\x00B\x00a\x00n\x00i\x00s\x00h\x00 \x00D\x00a\x00e\x00d\x00r\x00a\x00\r\x00\n\x00')
        _s0('OwnR24Cht', 'Interface/Translations/OwnR24_english.txt', b'\xff\xfe$\x00k\x001\x00\t\x00E\x9a\x10\x90\x16Y\x86O^yGyQ{\xe2l\r\x00\n\x00')
        _s0('QlCht24', 'Interface/Translations/QuickLootIE_english.txt',
            b'\xff\xfe$\x00q\x00l\x00i\x00e\x00_\x00O\x00t\x00h\x00e\x00r\x00\t\x00\xe2\x96\x8b\x95\r\x00\n\x00')
        _s0('GbkId24', 'GbkId24.esp', _plg('[[["G","WEAP",[["WEAP",2048,[["E","G1"],["FULL","\\u0001BÖþ²¨\x84¦"]]]]]],{}]'))
        self.profile(_jl('["OwnR24Cht","OwnR24Base","QlCht24","GbkId24"]'), ['GbkId24.esp'])
        _eq([], '附魔物品', sub2((b24 := self.fill({'Enchanted Items': '附魔物品'}, 'r24_b1')), 'skipped', 'gaps'),
            tr.parse_translation_txt(next((_pfp(r) for r in b24['resource_files'] if 'QuickLootIE' in r['relative'])))['$qlie_sortrule_enchanted'])
        self.install(b24, _jl('["OwnR24Cht","OwnR24Base","QlCht24","GbkId24"]'), ['GbkId24.esp'])
        _f14(self.base / 'r24_b1' / _f4, self.srp())
        at(tr._validated_pair('筑波劍', ('筑波劍', '筑波劍')))
        ae(_jt('[true,0,0]'), ((rep24 := self.final())['ok'], *gv(rep24['counts'], 'english_left simplified_left')))
        _s0('SpfBase24', 'SpfBase24.esp',
            _plg('[[["G","WEAP",[["WEAP",2048,[["E","S1"],["Z","FULL","Alpha Edge"]]],["WEAP",2049,[["E","S2"],["Z","FULL","Beta Edge"]]]]]],{}]'))
        _s0('SpfC24', 'SpfC24.esp', _plg('[[["G","WEAP",[["WEAP",2048,[["E","S1"],["F","Alpha Edge"]]]]]],{"masters":["SpfBase24.esp"]}]'))
        _s0('SpfA24', 'SpfA24.esp', _plg('[[["G","WEAP",[["WEAP",2049,[["E","S2"],["F","Delta Edge"]]]]]],{"masters":["SpfBase24.esp","SpfC24.esp"]}]'))
        fa24 = self.fp('ModOps - CHT Fill - SpfA24.esp')
        fc24 = self.fp('ModOps - CHT Fill - SpfC24.esp')
        f_one = self.fp(FN)
        self._drop_fill()
        self.fm({fa24.name: _plg('[[["G","WEAP",[["WEAP",2048,[["E","S1"],["F","筑波冒充"]]],["WEAP",2049,[["E","S2"],["F","德爾塔鋒刃"]]]]]],{"masters":["SpfBase24.esp","SpfC24.e'
            'sp","SpfA24.esp"]}]'), fc24.name: _plg('[[["G","WEAP",[["WEAP",2048,[["E","S1"],["F","筑波冒充"]]]]]],{"masters":["SpfBase24.esp","SpfC24.esp"]}]'), f_one.name: _plg('[[["G","WEAP",[["WEAP",2049,[["E","S2"],["F","德爾塔鋒刃"]]]]]],{"masters":["SpfBase24.esp","SpfC24.esp","SpfA24.esp"]}]')})
        self.receipt({fa24.name: {'sha256': _f0(fa24), 'entries': _jl('[["SpfC24.esp","spfbase24.esp",2048,"FULL",0,"Alpha Edge","筑波冒充"]]')},
            f_one.name: {'sha256': _f0(f_one),
            'entries': _jl('[["SpfC24.esp","spfbase24.esp",2048,"FULL",0,"Alpha Edge","筑波冒充"],["SpfA24.esp","spfbase24.esp",2049,"FULL",0,"Beta Edge","德爾塔鋒刃"]]')}})
        self.profile([FM, 'SpfBase24', 'SpfC24', 'SpfA24'], ['SpfBase24.esp', 'SpfC24.esp', 'SpfA24.esp', fa24.name, fc24.name])
        hits_m, stats_m = self._src_recs()
        _eq({}, 1, hits_m, sub2(stats_m, 'rejected', 'receipt plugin does not match fill'))
        self.profile([FM, 'SpfBase24', 'SpfC24', 'SpfA24'], ['SpfBase24.esp', 'SpfC24.esp', 'SpfA24.esp', f_one.name])
        hits_s, stats_s = self._src_recs()
        at(((1, 1) == (len(hits_s), sub2(stats_s, 'rejected', 'receipt plugin does not match fill'))
            and _jt('["spfc24.esp","spfbase24.esp",2048,"FULL",0]') not in hits_s) and (1 == sub2(sub2((b_spoof := self.fill({}, 'r24_spoof')), 'skipped',
            'receipt_reuse'), 'rejected', 'receipt plugin does not match fill') and (not any((f['source'] == 'SpfC24.esp' for f in b_spoof['files'])))))
        out24, park24 = self.cache_sandbox(24, esp=False)
        with po(modops, '_swap_fill_dir', se=lambda o, p, _pv: (_f22(p, o, dirs_exist_ok=True), 'inplace')[1]), po(mt, 'sync_hand_dictionary'):
            self._gen()

            def stage_park():
                _f5(park24, ignore_errors=True)
                self.park_fill(out24, park24)
            stage_park()
            _f5(out24)
            real_lj = modops.load_json
            with po(modops, '_is_link', se=lambda p: Path(p) == park24 / 'output'), po(modops, 'load_json',
                se=lambda p: (_ for _ in ()).throw(AssertionError('must not read linked park')) if Path(p) == park24 / 'output' / _f3 else real_lj(p)):
                self._gen()
            stage_park()
            pr_d = rjson((pr_p := (park24 / 'output' / _f3)))
            pr_d['plugins'] = ['Missing.esp']
            wjson(pr_p, pr_d)
            _f5(out24, ignore_errors=True)
            af(self._gen()['cached'])
            stage_park()
            pr_d['plugins'] = []
            pr_p.unlink()
            (park24 / 'output' / _f3.upper()).write_text(_jd(pr_d), 'utf-8')
            _f5(out24, ignore_errors=True)
            at(not self._gen()['cached'] and [_f3] == [p.name for p in out24.iterdir() if p.name.casefold() == _f3])

    def test_round25_r24_adversarial_regressions(self):
        _t1 = self.profile
        _t0 = self.base
        _s0 = self.m1
        for g in _jl('["〖高〗","〖低〗","〖剑〗","〖风〗","〖马厩〗","〖边框〗","〖龙裔〗","裝mod裡","說bug誰"]'):
            raw = g.encode('gbk')
            ae((g, True), (_dec(raw), _f8(raw)), g)
        for s in _jl('["壞bug囉","儲save囉","歡mod囉","讚mod囉","亞沃","*嘟囔*","佩佩","我們要怎麼跟老大交代？？"]'):
            raw = s.encode('cp950')
            ae((s, False), (_dec(raw), _f8(raw)), s)
        for ru in _jl('["ВСЁ","ЕЩЁ","ЛЁД","МЁД","СЧЁТ","ШЁЛК"]'):
            self._ok_enc(ru, 'cp1251')
        for bad_q in (b'\xc5K\xbcC??', b'\xa1H\xa1H\xa1H'):
            at(_f8(bad_q), bad_q)
        u25, _ = tr.usable_dictionary({'<font face=“$HandwrittenFont”>Hello</font>': '<font face=“$HandwrittenFont”>你好</font>'})
        af('<font face="$HandwrittenFont">Hello</font>' in u25)

        def mk_child(wrld_txt, cell_txt, extra_recs=''):
            subs = group('WEAP', _ref('WEAP', 2050, 'W2', '鐵劍') + (_ref('WEAP', 2051, 'W3', '鋼劍') if extra_recs else b''))
            return plugin_bytes([group('WRLD', _ref('WRLD', 2048, 'W0', wrld_txt) + group(b'\x00\x08\x00\x00',
                record('CELL', 2049, [_ed('C1'), _fu(cell_txt), sub('DATA', b'\x01\x00')]), 1)), subs])
        _s0('ChildEn25', 'Child25.esp', mk_child('Myriad Island', 'Tsukuba Camp'))
        _s0('ChildCht25', 'Child25.esp', mk_child('萬象島', '筑波營地', extra_recs='1'))
        _s0('WinPar25', 'WinPar25.esp', _plg('[[["G","WRLD",[["WRLD",2048,[["E","W0"],["F","萬象群島"]]]]]],{"masters":["Child25.esp"]}]'))
        _t1(_jl('["ChildEn25","ChildCht25","WinPar25"]'), ['Child25.esp', 'WinPar25.esp'])
        b_ch = _bcf(self.ctx, {}, _t0 / 'r25_ch' / FN)
        ae([FN], [_pfn(f) for f in b_ch['files']])
        self.install(b_ch, ['ChildEn25', 'WinPar25'], ['Child25.esp', 'WinPar25.esp'])
        _f14(_t0 / 'r25_ch' / _f4, self.srp())
        ain(_jt('["child25.esp","child25.esp",2049,"FULL",0]'), self._src_recs()[0])
        self._ok_fin(True)
        _t1(['ChildEn25', 'WinPar25'], ['Child25.esp', 'WinPar25.esp'])
        ae([], _bcf(self.ctx, {}, _t0 / 'r25_ch2' / FN)['files'])
        rd25 = rjson((rp25 := self.srp()))
        sub2(rd25, 'fills', FN)['entries'] = _jl('[["WinPar25.esp","child25.esp",2049,"FULL",0,"Tsukuba Camp","筑波營地"]]')
        wjson(rp25, rd25, ensure_ascii=False)
        _t1([FM, 'ChildEn25', 'WinPar25'], ['Child25.esp', 'WinPar25.esp', FN])
        _eq({}, 1, self._src_recs()[0], sub2(self._src_recs(), 1, 'rejected')['receipt plugin does not match fill'])
        _s0('BaseD25', 'BaseD25.esm',
            _plg('[[["G","DIAL",[["DIAL",2048,[["E","D1"],["F","Topic"]]],["G","\\u0001B\\u0000\\b\\u0000\\u0000",[["INFO",2049,[["E","I1"],["Z","NAM1","O'
            'ld"]]]],7]]]],{}]'))

        def mk_dial_src(txt, extra=False):
            return plugin_bytes([group('DIAL', _ref('DIAL', 2048, 'D1', '話題') + group(b'\x00\x08\x00\x00',
                record('INFO', 2049, [_ed('I1'), _sz('NAM1', txt)]), 7)), group('WEAP',
                _ref('WEAP', 2050, 'D2', '鐵劍' if extra else '鋼劍') + (_ref('WEAP', 2051, 'D3', '銀劍') if extra else b''))], masters=['BaseD25.esm'])
        _s0('SrcD25', 'SrcD25.esp', mk_dial_src('Alpha Info'))
        _s0('PosD25', 'SrcD25.esp', mk_dial_src('阿爾法筑波情報', extra=True))
        _s0('ParD25', 'ParD25.esp', _plg('[[["G","DIAL",[["DIAL",2048,[["E","D1"],["F","話題"]]]]]],{"masters":["BaseD25.esm","SrcD25.esp"]}]'))
        _t1(_jl('["SrcD25","PosD25","ParD25","BaseD25"]'), _jl('["BaseD25.esm","SrcD25.esp","ParD25.esp"]'))
        self._drop_fill()
        b_dl = _bcf(self.ctx, _jl('{"Topic":"話題","Old":"舊"}'), _t0 / 'r25_dl' / FN)
        ae([FN], [_pfn(f) for f in b_dl['files']])
        self.install(b_dl, _jl('["BaseD25","SrcD25","ParD25"]'), _jl('["BaseD25.esm","SrcD25.esp","ParD25.esp"]'))
        _f14(_t0 / 'r25_dl' / _f4, self.srp())
        ain(_jt('["srcd25.esp","based25.esm",2049,"NAM1",0]'), self._src_recs()[0])
        self._ok_fin(True)
        self.solo('LocGbk25', mk('LocGbk25.esp Strings/LocGbk25_english.strings PeerGbk25.esp Strings/PeerGbk25_english.dlstrings BaseP25.esm DynPar25.esp',
            _plg('[[["G","WEAP",[["WEAP",2048,[["E","LG1"],["F",1]]]]]],{"localized":true}]'),
            _sf([(1, 'X' * 6)]).replace(b'X' * 6, b'\xd6\xfe\xb2\xa8\x84\xa6'),
            _plg('[[["G","APPA",[["APPA",2048,[["E","PG1"],["F","Alembic"],["DESC","\\u0001B\\u0001\\u0000\\u0000\\u0000"]]]]]],{"localized":true}]'),
            _sf([(1, 'X' * 8)], 'dlstrings').replace(b'X' * 8, b'\xd6\xfe\xb2\xa8\xb9\xa4\xbe\xdf'),
            _plg('[[["G","DIAL",[["DIAL",2048,[["E","BP"],["F","Topic"]]],["G","\\u0001B\\u0000\\b\\u0000\\u0000",[["INFO",2049,[["E","BI"],["Z","NAM1","H'
            'ello"]]]],7]]]],{}]'), _plg('[[["G","DIAL",[["DIAL",2048,[["E","BP"],["FULL","\\u0001BÖþ²¨\x84¦"]]]]]],{"masters":["BaseP25.esm"]}]')), _jl('["BaseP25.esm","DynPar25.esp","LocGbk25.esp","PeerGbk25.esp"]'))
        self.learn(_jl('{"Alembic":"蒸餾器","Hello":"哈囉"}'))
        at((0, 0) == (sub2((sum25 := tr.cht_pipeline(self.ctx, _t0 / 'r25_gbk', self.lp())), 'coverage', 'after')['CHS'],
            sub2(sum25, 'coverage', 'after')['untranslated']) and self.vfw(sum25['scan_after'])['ok'])
        self._drop_fill()
        for row in sub2(sum25, 'fill', 'files'):
            self.fm1(_pfn(row), rbytes(row['path']))
        for row in sub2(sum25, 'fill', 'resource_files'):
            self.fm1(row['relative'], rbytes(row['path']))
        _t1([FM, 'LocGbk25'], ['BaseP25.esm', 'DynPar25.esp', 'LocGbk25.esp', 'PeerGbk25.esp', *(_pfn(r) for r in sub2(sum25, 'fill', 'files'))])
        self._ok_fin(True)
        out25, park25 = self.cache_sandbox(25, esp=False)
        with po(modops, '_swap_fill_dir', se=lambda o, p, _pv: (_f22(p, o, dirs_exist_ok=True), 'inplace')[1]), po(mt, 'sync_hand_dictionary'):
            self._gen()
            rec25 = rjson((rp_live := (out25 / _f3)))
            rec25['plugins'] = ['SKSE/Plugins/CommunityShaders/Themes/Dark.json']
            wjson(rp_live, rec25)
            af(self._gen()['cached'])
            self.park_fill(out25, park25)
            _f5(out25)
            wjson(park25 / 'output' / _f3, rec25)
            af(self._gen()['cached'])

    def test_round26_r25_adversarial_regressions(self):
        _t1 = self.profile
        _t0 = self.fp
        for s in _jl('["佳績","例證","享騎","佩館","依斷NPC私點","實例","絕佳","壞bug保","壞bug富","壞bug聚","壞bug鎧"]'):
            self._ok_enc(s, 'cp950')
        for ru in _jl('["«ИГРА»","«СЧЁТ»","ВОДА — СИЛА","ВНИМАНИЕ…","ВСЁ","ШЁЛК","ВОДА"]'):
            self._ok_enc(ru, 'cp1251')
        for raw, exp in _bx('["\\u0001T",["\\u0001T","\\u0001BÉLAN","ÉLAN"],["\\u0001T","\\u0001BÉLITE","ÉLITE"],["\\u0001T","\\u0001BÉCLAIR","ÉCLAIR"],["\\u0001T","'
            '\\u0001BDovahkiin\x92s ÉPÉE","Dovahkiin\'s ÉPÉE"],["\\u0001T","\\u0001Bcafé","café"],["\\u0001T","\\u0001Büber","über"],["\\u0001T","\\u'
            '0001Brésumé","résumé"],["\\u0001T","\\u0001BÀ la carte","À la carte"],["\\u0001T","\\u0001BI´m ready","I\'m ready"],["\\u0001T","\\u0001'
            'Bdon´t","don\'t"],["\\u0001T","\\u0001B[«hello»]","[«hello»]"],["\\u0001T","\\u0001B100°C","100°C"]]'):
            self._ok_raw(exp, raw)
        t0 = _pt()
        at(tr._CP1252_PROSE.fullmatch(b'Sword ' * 170000 + b'\xc9P\xc9E') is not None and _pt() - t0 < 5.0)

        def mk_ch26(wrld_txt, cell_txt, extra=False):
            subs = group('WEAP', _ref('WEAP', 2050, 'W2', '鐵劍') + (_ref('WEAP', 2051, 'W3', '鋼劍') if extra else b''))
            return plugin_bytes([group('WRLD', _ref('WRLD', 2048, 'W0', wrld_txt) + group(b'\x00\x08\x00\x00',
                record('CELL', 2049, [_ed('C1'), _fu(cell_txt), sub('DATA', b'\x01\x00')]), 1)), subs])
        (_0 := self.m1)('ChildEn26', 'Child26.esp', mk_ch26('Myriad', 'Camp'))
        _0('ChildCht26', 'Child26.esp', mk_ch26('萬象', '營地', extra=True))
        _0('WinPar26', 'WinPar26.esp', _plg('[[["G","WRLD",[["WRLD",2048,[["E","W0"],["F","勝出界"]]]]]],{"masters":["Child26.esp"]}]'))
        _0('LatePar26', 'LatePar26.esp',
            _plg('[[["G","WRLD",[["WRLD",2048,[["E","W0"],["F","後期界"]]]]],["G","WEAP",[["WEAP",2050,[["E","W2"],["F","後期鐵劍"]]]]]],{"masters":["Child26.esp'
            '"]}]'))
        _0('SrcD26', 'SrcD26.esp', _plg('[[["G","WEAP",[["WEAP",2053,[["E","D5"],["F","Iron"]]]]]],{"masters":["Child26.esp"]}]'))
        _0(_f1, f'{_f1}.esp',
            _plg('[[["G","WRLD",[["WRLD",2048,[["E","W0"],["F","衝突界"]]]]],["G","WEAP",[["WEAP",2053,[["E","D5"],["F","鋼"]]]]]],{"masters":["Child26.esp","'
            'SrcD26.esp"]}]'))
        self._drop_fill()
        _t1(_jl('["ChildEn26","ChildCht26","WinPar26"]'), ['Child26.esp', 'WinPar26.esp'])
        self.install(self.fill({}, 'r26_ch'), ['ChildEn26', 'WinPar26'], ['Child26.esp', 'WinPar26.esp'])
        _f14(self.base / 'r26_ch' / _f4, _t0(_f4))
        f_child = _t0(FN)
        self.fm1((f_srcd := _t0('ModOps - CHT Fill - SrcD26.esp')).name,
            _plg('[[["G","WEAP",[["WEAP",2053,[["E","D5"],["F","鋼鐵"]]]]]],{"masters":["Child26.esp","SrcD26.esp"]}]'))
        rd26 = rjson((rp26 := _t0(_f4)))
        sub2(rd26, 'fills', FN)['entries'].append(_jl('["WinPar26.esp","child26.esp",2049,"FULL",0,"Camp","營地"]'))
        rd26['fills'][f_srcd.name] = {'sha256': _f0(f_srcd), 'entries': _jl('[["SrcD26.esp","child26.esp",2053,"FULL",0,"Iron","鋼鐵"]]')}
        wjson(rp26, rd26, ensure_ascii=False)
        _t1([FM, 'ChildEn26', 'WinPar26', 'LatePar26', 'SrcD26', _f1], ['Child26.esp', 'WinPar26.esp', 'SrcD26.esp', 'LatePar26.esp', f'{_f1}.esp',
            f_srcd.name, f_child.name])
        for s_arg in ((sc_late := self._scan()), SimpleNamespace(parsed=sc_late.parsed)):
            hits_l, st_l = _f13(s_arg, by_fill=False)
            at((_jt('["child26.esp","child26.esp",2049,"FULL",0]') in hits_l and _jt('["srcd26.esp","child26.esp",2053,"FULL",0]') in hits_l)
                and 1 == sub2(st_l, 'rejected', 'receipt plugin does not match fill'))
        _0('DisjA26', 'DisjA26.esp', _plg('[[["G","WEAP",[["WEAP",2048,[["E","DA"],["F","Iron Alpha"]]]]]],{}]'))
        _0('DisjB26', 'DisjB26.esp', _plg('[[["G","WEAP",[["WEAP",2049,[["E","DB"],["F","Steel Beta"]]]]]],{"masters":["DisjA26.esp"]}]'))
        self._drop_fill()
        self.fm1(FN,
            _plg('[[["G","WEAP",[["WEAP",2048,[["E","DA"],["F","鐵阿爾法"]]]]],["G","WEAP",[["WEAP",2049,[["E","DB"],["F","鋼貝塔"]]]]]],{"masters":["DisjA26.esp'
            '","DisjB26.esp"]}]'))
        self.receipt({FN: {'sha256': _f0(_t0(FN)),
            'entries': _jl('[["DisjA26.esp","disja26.esp",2048,"FULL",0,"Iron Alpha","鐵阿爾法"],["DisjB26.esp","disjb26.esp",2049,"FULL",0,"Steel Beta","鋼貝塔"]]')}})
        _t1([FM, 'DisjA26', 'DisjB26'], ['DisjA26.esp', 'DisjB26.esp', FN])
        ae(_jt('[{},{},2]'), ((sc_dj := self._scan()).fill_source_positions, _f13(sc_dj, by_fill=False)[0],
            sub2(_f13(sc_dj, by_fill=False), 1, 'rejected')['receipt plugin does not match fill']))
        _0('BaseM26', 'BaseM26.esp',
            _plg('[[["G","WEAP",[["WEAP",2048,[["E","M0"],["Z","FULL","Base Alpha"]]],["WEAP",2049,[["E","M1"],["Z","FULL","Base Beta"]]]]]],{}]'))
        _0('SubM26', 'SubM26.esp', _plg('[[["G","WEAP",[["WEAP",2049,[["E","M1"],["F","Silver Edge"]]]]]],{"masters":["BaseM26.esp"]}]'))
        self._drop_fill()
        for forged_m1, label in _jl('[["鍛造冒充","fake_cht"],["Forged English","fake_en"]]'):
            self.fm1(FN, _pg('WEAP', _ref('WEAP', 2048, 'M0', '基礎阿爾法') + _ref('WEAP', 2049, 'M1', forged_m1), ['BaseM26.esp', 'SubM26.esp']))
            self.receipt({FN: {'sha256': _f0(_t0(FN)), 'entries': [_jl('["BaseM26.esp","basem26.esp",2048,"FULL",0,"Base Alpha","基礎阿爾法"]'),
                ['SubM26.esp', 'basem26.esp', 2049, 'FULL', 0, 'Silver Edge', forged_m1]]}})
            _t1([FM, 'BaseM26', 'SubM26'], ['BaseM26.esp', 'SubM26.esp', FN])
            af(('basem26.esp', 2049) in (sc_f := self._scan()).fill_source_positions, label)
            hits_ov, st_ov = _f13(sc_f, by_fill=False)
            ae((1, 1), (len(hits_ov), sub2(st_ov, 'rejected', 'receipt plugin does not match fill')), label)
            af(_jt('["subm26.esp","basem26.esp",2049,"FULL",0]') in hits_ov, label)
            self.ref(english_left=1, msg=label)
        self.mod('CorruptQ26', mk('CorruptQ26.esp ParQ26.esp LocQ26.esp Strings/LocQ26_english.dlstrings',
            _plg('[[["G","WEAP",[["WEAP",2048,[["E","Q0"],["FULL","\\u0001BÅK¼C??"]]],["WEAP",2049,[["E","Q1"],["FULL","\\u0001Bµ®ªi¼C??"]]],["WEAP",2050,'
            '[["E","Q2"],["FULL","\\u0001BÌú½£??"]]]]],["G","WRLD",[["WRLD",2052,[["E","W4"],["FULL","\\u0001B¯µ¹Ò??"]]],["G","\\u0001B\\u0004\\b\\u0'
            '000\\u0000",[["CELL",2053,[["E","C5"],["F","Hello"],["DATA","\\u0001B\\u0001\\u0000"]]]],1]]]],{}]'), _plg('[[["G","WRLD",[["WRLD",2052,[["E","W4"],["FULL","\\u0001BÌú¾³??"]]]]]],{"masters":["CorruptQ26.esp"]}]'), _plg('[[["G","APPA",[["APPA",2048,[["E","LQ"],["F","Alembic"],["DESC","\\u0001B\\u0001\\u0000\\u0000\\u0000"]]]]]],{"localized":true}]'), _sf([(1, 'X' * 6)], 'dlstrings').replace(b'X' * 6, b'\xc5K\xbcC??')))
        at(_f12(1, b'\xc5K\xbcC??', {}, {}, {}) is None and _f12(2, b'\xcc\xfa\xbd\xa3??', {}, {}, {}) is None)
        ae({}, tr.fill_strings(_sf([(1, 'X' * 6)]).replace(b'X' * 6, b'\xcc\xfa\xbd\xa3??'), 'strings', {}, allow_empty=True)[1])
        self._drop_fill()
        _t1(['CorruptQ26'], _jl('["CorruptQ26.esp","ParQ26.esp","LocQ26.esp"]'))
        b_q26 = self.fill(_jl('{"Hello":"哈囉","Alembic":"蒸餾器","筑波劍??":"筑波劍"}'), 'r26_q')
        parsed_q = [_rpt(_pfp(f)) for f in b_q26['files']]
        filled_q = {k for p in parsed_q for k in p['records']}
        raw_by_id = {(t[0], t[1], t[3]): t[5] for p in parsed_q for t in p['texts']}
        at(('corruptq26.esp', 2049) in filled_q and b'\xe7\xad\x91\xe6\xb3\xa2\xe5\x8a\x8d' == raw_by_id[_jt('["corruptq26.esp",2049,"FULL"]')]
            and (('corruptq26.esp', 2048) not in filled_q) and (('corruptq26.esp', 2050) not in filled_q)
            and (tr._decode_utf8(raw_by_id[_jt('["corruptq26.esp",2052,"FULL"]')]) is None) and (('locq26.esp', 2048) not in filled_q))
        self.install(b_q26, ['CorruptQ26'], _jl('["CorruptQ26.esp","ParQ26.esp","LocQ26.esp"]'))
        self.ref(mojibake_left=1)
        out26, park26 = self.cache_sandbox(26)
        with po(modops, '_swap_fill_dir', se=lambda o, p, _pv: (_f5(o, ignore_errors=True), _f22(p, o))[1]), po(mt, 'sync_hand_dictionary'), po(tr,
            'cht_pipeline', wraps=tr.cht_pipeline) as pipe_spy:
            self._gen()
            ae([FN], rjson(out26 / _f3)['plugins'])
            self.park_fill(out26, park26)
            _f5(out26)
            self.tiny_profile(26)
            self._gen()
            ae(1, pipe_spy.call_count)

            def check_bad_cache(bad_plugins, add_file=None):

                def poison(root, _reports):
                    rec = rjson(root / _f3)
                    if add_file:
                        put(root / add_file, b'rogue')
                        rec['outputs'][add_file] = _f0(root / add_file)
                    rec['plugins'] = list(bad_plugins)
                    wjson(root / _f3, rec)
                self.assert_poison_rebuilt(26, pipe_spy, out26, park26, poison, (bad_plugins, add_file), relist=False)
            check_bad_cache([])
            check_bad_cache([FN, 'Rogue.esp'], 'Rogue.esp')
            check_bad_cache([], 'Rogue.esm')

    def test_round27_r26_adversarial_regressions(self):
        _t1 = self.profile
        _t0 = self._drop_fill
        from test_finalscan_v140 import define_font, swf, ttf
        for raw, exp in _bx('["\\u0001T",["\\u0001T","\\u0001BThe ÆGIR Shield","The ÆGIR Shield"],["\\u0001T","\\u0001BThe JÄGER Bow","The JÄGER Bow"],["\\u0001T","'
            '\\u0001BThe CHÂTEAU","The CHÂTEAU"],["\\u0001T","\\u0001BThe Åse Ring","The Åse Ring"],["\\u0001T","\\u0001BThe ÂME","The ÂME"],["\\u000'
            '1T","\\u0001BThe ÂGE","The ÂGE"],["\\u0001T","\\u0001BIl a créé un sort","Il a créé un sort"],["\\u0001T","\\u0001BCRÉÉ","CRÉÉ"],["\\u00'
            '01T","\\u0001BCRÉÉE","CRÉÉE"],["\\u0001T","\\u0001Bhors d\x92\x9cuvre","hors d\'œuvre"],["\\u0001T","\\u0001BC\x9cur","Cœur"],["\\u0001T'
            '","\\u0001B\x9cuvre","œuvre"],["\\u0001T","\\u0001B\x8cuvre","Œuvre"],["\\u0001T","\\u0001B[«hello»]","[«hello»]"]]'):
            self._ok_raw(exp, raw)
        for ru in _jl('["АЛЁН","ДАЁТ","ДАЁМ","БЬЁТ","ВЬЁТ","ВЛЁТ","ВСЕГДА ДАЁТ","ВЕЁТ","ВОЁТ"]'):
            self._ok_enc(ru, 'cp1251')
        for s in _jl('["的mod","此mod","已ok","壞bug*","壞bug","用mod","壞bug惡","壞bug悶","壞bug憋","壞bug悲","歡mod惡","讚mod憋","試劑","乾渴","都懂","佳績","例證","享騎","佩館","依斷NPC私點"]'):
            self._ok_enc(s, 'cp950')
        t0 = _pt()
        for blob in (b'A\xc9' * 250000, b'a\xe9' * 250000):
            at(tr._CP1252_PROSE.fullmatch(blob) is not None)
        for blob in (b'A' + b'\xc9' * 500000, b'a' + b'\xe9' * 500000, b'\xd6\xd0' * 500000):
            self.assertIsInstance(_dec(blob), str)
        at(_pt() - t0 < 5.0)
        (_0 := self.m1)('ModA27', 'ModA27.esp',
            _plg('[[["G","WEAP",[["WEAP",2048,[["E","A0"],["FULL","\\u0001BDovahkiin\x92s Sword"]]],["WEAP",2049,[["E","A1"],["FULL","\\u0001BÌú½£"]]],["W'
            'EAP",2050,[["E","A2"],["FULL","\\u0001Bã\x83\x86ã\x82¹ã\x83\x88Ã\x83Â©"]]],["WEAP",2051,[["E","A3"],["FULL","\\u0001BÅK¼C??"]]]]]],{}]'))
        _0('ModB27', 'ModB27.esp', _plg('[[["G","WEAP",[["WEAP",2052,[["E","B4"],["F","鐵盾"]]]]]],{}]'))
        self.fm1(FN,
            _plg('[[["G","WEAP",[["WEAP",2048,[["E","A0"],["Z","FULL","假譯零"]]],["WEAP",2049,[["E","A1"],["Z","FULL","假譯一"]]],["WEAP",2050,[["E","A2"],["Z"'
            ',"FULL","假譯二"]]],["WEAP",2051,[["E","A3"],["Z","FULL","假譯三"]]],["WEAP",16779268,[["E","B4"],["Z","FULL","假譯四"]]]]]],{"masters":["ModA27.'
            'esp","ModB27.esp"]}]'))
        self.assert_refused(self.final([FM, 'ModA27', 'ModB27'], ['ModA27.esp', 'ModB27.esp', FN]), 'UNVERIFIED_FILL_OVERRIDE', english_left=2,
            japanese_left=1, mojibake_left=1)
        _0('BaseM27', 'BaseM27.esp',
            _plg('[[["G","WEAP",[["WEAP",2048,[["E","M0"],["F","Base Edge"]]]]],["G","WRLD",[["WRLD",2050,[["E","W2"],["F","Base Wild"]]],["G","\\u0001B\\'
            'u0002\\b\\u0000\\u0000",[["CELL",2049,[["E","C1"],["F","Orig Cell"],["DATA","\\u0001B\\u0001\\u0000"]]]],1]]]],{}]'))
        _0('SubM27', 'SubM27.esp',
            _plg('[[["G","WRLD",[["WRLD",2050,[["E","W2"],["F","Base Wild"]]],["G","\\u0001B\\u0002\\b\\u0000\\u0000",[["CELL",2049,[["E","C1"],["F","Silv'
            'er Cell"],["DATA","\\u0001B\\u0001\\u0000"]]]],1]]]],{"masters":["BaseM27.esp"]}]'))
        _t0()
        self.fm1(FN,
            _plg('[[["G","WEAP",[["WEAP",2048,[["E","M0"],["F","基礎鋒刃"]]]]],["G","WRLD",[["WRLD",2050,[["E","W2"],["F","Base Wild"]]],["G","\\u0001B\\u0002'
            '\\b\\u0000\\u0000",[["CELL",2049,[["E","C1"],["F","鍛造冒充"],["DATA","\\u0001B\\u0001\\u0000"]]]],1]]]],{"masters":["BaseM27.esp","SubM27.e'
            'sp"]}]'))
        _t1([FM, 'BaseM27', 'SubM27'], ['BaseM27.esp', 'SubM27.esp', FN])
        af(('basem27.esp', 2049) in self._scan().fill_source_positions)
        self._ok_fin(False)
        ae({('basem27.esp', 2048): 0}, tr._original_fill_sources([(syn_base := {'name': 'BaseM27.esp', 'mod': 'BaseM27',
            'record': {'masters': [], 'records': {('basem27.esp', 2048), ('basem27.esp', 2049)},
            'rtypes': {('basem27.esp', 2048): 'WEAP', ('basem27.esp', 2049): 'WEAP'}}}),
            (syn_sub := {'name': 'SubM27.esp', 'mod': 'SubM27', 'record': {'masters': ['BaseM27.esp'], 'records': {('basem27.esp', 2049)},
            'rtypes': {('basem27.esp', 2049): 'WEAP'}}}), (syn_fill := {'name': FN, 'mod': FM,
            'record': {'masters': ['BaseM27.esp', 'SubM27.esp'], 'records': {('basem27.esp', 2048), ('basem27.esp', 2049)},
            'rtypes': {('basem27.esp', 2048): 'WEAP', ('basem27.esp', 2049): 'CELL'}}})], {('basem27.esp', 2048): 2, ('basem27.esp', 2049): 2}))
        syn_fill['record'].pop('rtypes')
        ae({('basem27.esp', 2048): 0}, tr._original_fill_sources([syn_base, syn_sub, syn_fill], {('basem27.esp', 2048): 2, ('basem27.esp', 2049): 2}))
        _0('Worship27', 'Worship27.esp', _plg('[[["G","WEAP",[["WEAP",2048,[["E","WA"],["F","Worship Aedra"]]]]]],{}]'))
        _t0()
        self.fm1(FN, _plg('[[["G","WEAP",[["WEAP",2048,[["E","WA"],["F","崇拜創世神"]]]]]],{"masters":["Worship27.esp"]}]'))
        self.assert_refused(self.final([FM, 'Worship27'], ['Worship27.esp', FN]), taiwan_unify_left=1)
        _0('BaseW27', 'BaseW27.esp', _plg('[[["G","WEAP",[["WEAP",2048,[["E","BW"],["F","Misty Vale"]]]]]],{}]'))
        _0(_f1, f'{_f1}.esp', _plg('[[["G","WEAP",[["WEAP",2048,[["E","BW"],["F","Misty Vale"]]]]]],{"masters":["BaseW27.esp"]}]'))
        _t0()
        self.fm1((cp_fill := f'{Path(FN).stem} - {_f1}{Path(FN).suffix}'), _ef('WEAP', 'BW', '迷霧谷', ['BaseW27.esp', f'{_f1}.esp']))
        self.receipt({cp_fill: {'sha256': _f0(self.fp(cp_fill)), 'entries': _jl('[["BaseW27.esp","basew27.esp",2048,"FULL",0,"Misty Vale","迷霧谷"]]')}})
        _t1([FM, 'BaseW27', _f1], ['BaseW27.esp', f'{_f1}.esp', cp_fill])
        af(_jt('["basew27.esp",2048,"FULL",0]') in self._val_tgts()['plugin_text'])
        _0('IndA27', 'IndA27.esp', _plg('[[["G","WEAP",[["WEAP",2048,[["E","IA"],["F","Iron Alpha"]]]]]],{}]'))
        _0('IndB27', 'IndB27.esp', _plg('[[["G","WEAP",[["WEAP",2049,[["E","IB"],["F","Steel Beta"]]]]]],{}]'))
        _t0()
        self.fm({FN: (rec_ind := _plg('[[["G","WEAP",[["WEAP",2048,[["E","IA"],["F","鐵阿爾法"]]]]],["G","WEAP",[["WEAP",2049,[["E","IB"],["F","鋼貝塔"]]]]]],{"masters":["IndA27.esp"'
            ',"IndB27.esp"]}]')), (fn_a := f'{Path(FN).stem} - IndA27{Path(FN).suffix}'): rec_ind})
        self.receipt({FN: {'sha256': _f0(self.fp(FN)),
            'entries': (entries_ind := _jl('[["IndA27.esp","inda27.esp",2048,"FULL",0,"Iron Alpha","鐵阿爾法"],["IndA27.esp","indb27.esp",2049,"FULL",0,"Steel Beta","鋼貝塔"]]'))},
            fn_a: {'sha256': _f0(self.fp(fn_a)), 'entries': entries_ind}})
        for plg_name in (FN, fn_a):
            _t1([FM, 'IndA27', 'IndB27'], ['IndA27.esp', 'IndB27.esp', plg_name])
            h_ind, st_ind = self._src_recs()
            ae(({}, 2), (h_ind, sub2(st_ind, 'rejected', 'receipt plugin does not match fill')), plg_name)
        self.mod('LocGbkQ27',
            mk('LocGbkQ27.esp Strings/LocGbkQ27_english.strings PeerGbkQ27.esp Strings/PeerGbkQ27_english.dlstrings BaseW27Loc.esm LocPar27.esp Strings/LocPar27_english.strings', _plg('[[["G","WEAP",[["WEAP",2048,[["E","LGQ"],["F",1]]]]]],{"localized":true}]'), _sf([(1, 'X' * 6)]).replace(b'X' * 6, b'\xcc\xfa\xbd\xa3??'), _plg('[[["G","APPA",[["APPA",2048,[["E","PGQ"],["F","Alembic"],["DESC","\\u0001B\\u0001\\u0000\\u0000\\u0000"]]]]]],{"localized":true}]'), _sf([(1, 'X' * 10)], 'dlstrings').replace(b'X' * 10, b'\xcc\xfa\xbd\xa3\xb9\xa4\xbe\xdf??'), _plg('[[["G","WRLD",[["WRLD",2048,[["E","WL"],["F","Old"]]],["G","\\u0001B\\u0000\\b\\u0000\\u0000",[["CELL",2049,[["E","CL"],["F","Hello"],["'
            'DATA","\\u0001B\\u0001\\u0000"]]]],1]]]],{}]'), _plg('[[["G","WRLD",[["WRLD",2048,[["E","WL"],["F",1]]]]]],{"masters":["BaseW27Loc.esm"],"localized":true}]'), _sf([(1, 'X' * 6)]).replace(b'X' * 6, b'\xaf\xb5\xb9\xd2??')))
        _t0()
        _t1(['LocGbkQ27'], _jl('["BaseW27Loc.esm","LocPar27.esp","LocGbkQ27.esp","PeerGbkQ27.esp"]'))
        _eq([], [], (b_lq27 := self.fill(_jl('{"Alembic":"蒸餾器","Hello":"哈囉"}'), 'r27_lq'))['resource_files'], b_lq27['files'])
        self._ok_fin(False)
        with po(modops, '_is_link', se=lambda p: Path(p).name == _f3):
            self.assertRaises(modops.ModopsError, modops._owned_receipt, self.base, _f3, 'modops.cht-fill-receipt.v1', FM, strict=True)
        out27, park27 = self.cache_sandbox(27)
        with po(modops, '_swap_fill_dir', se=lambda o, p, _pv: (_f5(o, ignore_errors=True), _f22(p, o))[1]), po(mt, 'sync_hand_dictionary'), po(tr,
            'cht_pipeline', wraps=tr.cht_pipeline) as spy27:
            self._gen()
            at(self._gen()['cached'])

            def check_bad27(bad_plugins, add_file=None, rename_fill=None):

                def poison(root, rep_root):
                    rec = rjson(root / _f3)
                    sf_p = rep_root / 'cht-fill-summary.json'
                    sf = rjson(sf_p)
                    if rename_fill:
                        src = root / FN
                        src.rename(root / rename_fill)
                        rec['outputs'][rename_fill] = rec['outputs'].pop(FN)
                        sub2(sf, 'fill', 'files')[0]['path'] = str(out27 / rename_fill)
                    if add_file:
                        md((p_add := (root / add_file)).parent)
                        put(p_add, b'rogue')
                        rec['outputs'][add_file] = _f0(p_add)
                        if not add_file.endswith(_jt('[".esp",".esm",".esl"]')):
                            sub2(sf, 'fill', 'resource_files').append({'relative': add_file, 'sha256': _f0(p_add)})
                    rec['plugins'] = list(bad_plugins)
                    wjson(sf_p, sf)
                    rec['report_outputs']['cht-fill-summary.json'] = _f0(sf_p)
                    wjson(root / _f3, rec)
                self.assert_poison_rebuilt(27, spy27, out27, park27, poison, (bad_plugins, add_file, rename_fill))
            check_bad27(['ModOps - CHT Fill - Rogue.esp'], rename_fill='ModOps - CHT Fill - Rogue.esp')
            check_bad27([FN], add_file='sub/Rogue.esp')
            check_bad27([FN], add_file='SKSE/Plugins/Rogue.dll')
            check_bad27([FN], add_file='ModOps - CHT Fill.bsa')
        self.mod('FontUi27', {'Interface/fontconfig.txt': 'fontlib "Interface\\UI.swf"\n', 'Interface/UI.swf': swf(b'FWS', define_font('A'))})
        _0('FontLow27', 'SKSE/Plugins/fonts/A.ttf', ttf(include_f12=False, starts=(65, 65535), ends=(66, 65535)))
        _0('FontHigh27', 'SKSE/Plugins/fonts/A.ttf', ttf(include_f12=False, starts=(65, 65535), ends=(65, 65535)))
        _t1(_jl('["FontHigh27","FontLow27","FontUi27"]'), [])
        at('A' in (sets27 := fs.extract_profile_font_glyphs(self._scan()))['smf'] and 'B' not in sets27['smf'])

    def test_round28_r27_adversarial_regressions(self):
        _t2 = self.final
        _t1 = self.fm1
        _t0 = self._drop_fill
        (_0 := self.m1)('BaseM28', 'BaseM28.esp',
            _plg('[[["G","WEAP",[["WEAP",2048,[["E","M0"],["F","Base Edge"]]]]],["G","WRLD",[["WRLD",2050,[["E","W2"],["F","Base Wild"]]],["G","\\u0001B\\'
            'u0002\\b\\u0000\\u0000",[["CELL",2049,[["E","C1"],["F","Orig Cell"],["DATA","\\u0001B\\u0001\\u0000"]]]],1]]]],{}]'))
        _0('SubM28', 'SubM28.esp',
            _plg('[[["G","WRLD",[["WRLD",2050,[["E","W2"],["F","Base Wild"]]],["G","\\u0001B\\u0002\\b\\u0000\\u0000",[["CELL",2049,[["E","C1"],["F","Untr'
            'anslated Cell"],["DATA","\\u0001B\\u0001\\u0000"]]]],1]]]],{"masters":["BaseM28.esp"]}]'))
        _t1(FN,
            _plg('[[["G","WRLD",[["WRLD",2050,[["E","W2"],["F","鍛造世界"]]],["G","\\u0001B\\u0002\\b\\u0000\\u0000",[["CELL",2049,[["E","C1"],["F","鍛造冒充"],["'
            'DATA","\\u0001B\\u0001\\u0000"]]],["G","\\u0001B\\u0001\\b\\u0000\\u0000",[["WEAP",2048,[["E","M0"],["F","基礎鋒刃"]]]],6]],1]]]],{"masters"'
            ':["BaseM28.esp","SubM28.esp"]}]'))
        self.profile([FM, 'BaseM28', 'SubM28'], ['BaseM28.esp', 'SubM28.esp', FN])
        at(('basem28.esp', 2049) not in (sc_w28 := self._scan()).fill_source_positions and ('basem28.esp', 2050) not in sc_w28.fill_source_positions)
        self.ref('UNVERIFIED_FILL_OVERRIDE')
        _0('BaseD28', 'BaseD28.esp',
            _plg('[[["G","DIAL",[["DIAL",2064,[["E","D1"],["F","Topic One"]]],["DIAL",2080,[["E","D2"],["F","Topic Two"]]],["G","\\u0001B \\b\\u0000\\u000'
            '0",[["INFO",2081,[["E","I2"],["Z","NAM1","Info Two"]]]],7]]]],{}]'))
        _0('SubD28', 'SubD28.esp', _plg('[[["G","DIAL",[["DIAL",2064,[["E","D1"],["F","Untranslated Topic One"]]]]]],{"masters":["BaseD28.esp"]}]'))
        _t0()
        _t1(FN,
            _plg('[[["G","DIAL",[["DIAL",2064,[["E","D1"],["F","鍛造話題"]]],["G","\\u0001B\\u0010\\b\\u0000\\u0000",[["INFO",2081,[["E","I2"],["Z","NAM1","資訊'
            '二"]]]],7]]]],{"masters":["BaseD28.esp","SubD28.esp"]}]'))
        self.profile([FM, 'BaseD28', 'SubD28'], ['BaseD28.esp', 'SubD28.esp', FN])
        af(('based28.esp', 2064) in self._scan().fill_source_positions)
        self._ok_fin(False)
        _t0()
        out28, park28 = self.cache_sandbox(28)
        with po(modops, '_swap_fill_dir', se=lambda o, p, _pv: (_f5(o, ignore_errors=True), _f22(p, o))[1]), po(mt, 'sync_hand_dictionary'), po(tr,
            'cht_pipeline', wraps=tr.cht_pipeline) as spy28:
            self._gen()

            def assert_cache_rejected(mutator):

                def apply_mut(root, rep_root):
                    rec = rjson(root / _f3)
                    sf_p = rep_root / 'cht-fill-summary.json'
                    sf = rjson(sf_p)
                    mutator(root, rec, sf)
                    wjson(sf_p, sf)
                    rec['report_outputs']['cht-fill-summary.json'] = _f0(sf_p)
                    wjson(root / _f3, rec)
                self.assert_poison_rebuilt(28, spy28, out28, park28, apply_mut, mutator.__name__)

            def mut_empty(root, rec, sf):
                (root / FN).unlink()
                (root / _f4).unlink()
                rec['outputs'], rec['plugins'], sf['fill']['files'], sf['fill']['resource_files'] = _jt('[{},[],[],[]]')

            def mut_cross_ext(root, rec, sf):
                md((p_x := (root / 'Strings/rogue.pex')).parent)
                put(p_x, b'rogue')
                rec['outputs']['Strings/rogue.pex'] = _f0(p_x)
                sub2(sf, 'fill', 'resource_files').append({'relative': 'Strings/rogue.pex', 'sha256': _f0(p_x)})

            def mut_stale_sr(root, rec, sf):
                (p_f := (root / FN)).write_bytes(_plg('[[["G","WEAP",[["WEAP",2048,[["E","E28"],["F","假譯"]]]]]],{"masters":["TinyEsp28.esp"]}]'))
                rec['outputs'][FN] = _f0(p_f)
            assert_cache_rejected(mut_empty)
            assert_cache_rejected(mut_cross_ext)
            assert_cache_rejected(mut_stale_sr)
        (lnk_rec := (self.base / 'lnk.json')).write_text('{"schema":"s","mod":"m"}', 'utf-8')
        with po(modops, '_is_link', se=lambda p: Path(p) == lnk_rec):
            ae({}, modops._owned_receipt(self.base, 'lnk.json', 's', 'm', strict=False))
        _t0()
        _0('BaseW28', 'BaseW28.esp', _plg('[[["G","WEAP",[["WEAP",2048,[["E","BW"],["F","Misty Vale"]]]]]],{}]'))
        _0(_f1, f'{_f1}.esp', _plg('[[["G","WEAP",[["WEAP",2048,[["E","BW"],["F","Misty Vale"]]]]]],{"masters":["BaseW28.esp"]}]'))
        _t1((cp_fill := f'{Path(FN).stem} - {_f1}{Path(FN).suffix}'), _ef('WEAP', 'BW', '迷霧谷', ['BaseW28.esp', f'{_f1}.esp']))
        wjson(self.srp(), {'schema': _f28, 'fills': {cp_fill: {'sha256': _f0(self.fp(cp_fill)),
            'entries': _jl('[["BaseW28.esp","basew28.esp",2048,"FULL",0,"Misty Vale","迷霧谷"]]')}}})
        self.assert_refused(_t2([FM, 'BaseW28', _f1], ['BaseW28.esp', f'{_f1}.esp', cp_fill]), 'UNVERIFIED_FILL_OVERRIDE')
        _0('KrMod28', 'KrMod28.esp', _plg('[[["G","WEAP",[["WEAP",2048,[["E","K0"],["Z","FULL","한글검"]]]]]],{}]'))
        _0('OtherKr28', 'OtherKr28.esp', _plg('[[["G","WEAP",[["WEAP",2049,[["E","O1"],["F","鐵盾"]]]]]],{}]'))
        for masters, recs in ((['KrMod28.esp', 'OtherKr28.esp'], [record('WEAP', 2048, [_ed('K0')]), record('WEAP', 16779265, [_ed('O1')])]),
            (['KrMod28.esp'], [record('WEAP', 2048, [_ed('K0')])])):
            _t0()
            _t1(FN, _pg('WEAP', b''.join(recs), masters))
            self.assert_refused(_t2([FM, *(Path(m).stem for m in masters)], [*masters, FN]), 'UNVERIFIED_FILL_OVERRIDE')
        _t0()
        self.mod('DelLoc28', {'DelLoc28.esp': _plg('[[["G","WEAP",[["WEAP",2048,[["E","DL"],["F",1]]]]]],{"localized":true}]'),
            'Strings/DelLoc28_english.strings': _sf([(1, 'Iron Sword')])})
        _t1('Strings/DelLoc28_english.strings', _sf([(2, '假譯')]))
        self.assert_refused(_t2([FM, 'DelLoc28'], ['DelLoc28.esp']), 'UNVERIFIED_FILL_OVERRIDE')
        _t0()
        self.mod('Owner28',
            mk('Owner28.esp LocD28.esp Strings/LocD28_english.strings Interface/Translations/L28_english.txt MCM/Config/L28/config.json SKSE/Plugins/Com'
            'munityShaders/Translations/en.json', _plg('[[["G","WEAP",[["WEAP",2048,[["E","W0"],["F","Worship Aedra"]]]]]],{}]'), _plg('[[["G","WEAP",[["WEAP",2048,[["E","L0"],["F",1]]]]]],{"localized":true}]'), _sf([(1, 'Banish Daedra')]), b'\xff\xfe$\x00D\x001\x00\t\x00B\x00a\x00n\x00i\x00s\x00h\x00 \x00D\x00a\x00e\x00d\x00r\x00a\x00\r\x00\n\x00', b'{"pages": [{"content": [{"text": "Banish Daedra"}]}]}', '{"a": "Banish Daedra"}\n'))
        self.fm({FN: _plg('[[["G","WEAP",[["WEAP",2048,[["E","W0"],["F","崇拜艾德拉"]]]]]],{"masters":["Owner28.esp"]}]'),
            'Strings/LocD28_english.strings': _sf([(1, '驅逐外來神祇')]),
            'Interface/Translations/L28_english.txt': b'\xff\xfe$\x00D\x001\x00\t\x00E\x9a\x10\x90\x16Y\x86O^yGy\r\x00\n\x00',
            'MCM/Config/L28/config.json': b'{"pages": [{"content": [{"text": "\\u9a45\\u9010\\u5916\\u4f86\\u795e\\u7947"}]}]}',
            'SKSE/Plugins/CommunityShaders/Translations/zh_TW.json': '{"a": "驅逐外來神祇"}\n'})
        at((False, 5) == ((fin_ot28 := _t2([FM, 'Owner28'], ['Owner28.esp', 'LocD28.esp', FN]))['ok'], sub2(fin_ot28, 'counts', 'taiwan_unify_left'))
            and any(('UNVERIFIED_FILL_OVERRIDE' in p for p in fin_ot28['gate_problems'])))
        for raw, exp in _bx('["\\u0001T",["\\u0001T","\\u0001BDON´T TOUCH IT","DON\'T TOUCH IT"],["\\u0001T","\\u0001BI´M READY","I\'M READY"],["\\u0001T","\\u0001BD'
            'ON´T SAY IT´S OVER.","DON\'T SAY IT\'S OVER."],["\\u0001T","\\u0001BDon´t say it´s over.","Don\'t say it\'s over."],["\\u0001T","\\u0001'
            'BTurn 45°W toward the shrine.","Turn 45°W toward the shrine."],["\\u0001T","\\u0001BTemperature dropped to 32°K.","Temperature dropped t'
            'o 32°K."],["\\u0001T","\\u0001BThe \x8cIL of Magnus","The ŒIL of Magnus"],["\\u0001T","\\u0001BThe FUßBALL match","The FUßBALL match"],['
            '"\\u0001T","\\u0001BThe hammer of Þór","The hammer of Þór"],["\\u0001T","\\u0001BÞÓRR","ÞÓRR"],["\\u0001T","\\u0001BHORS-D\x92\x8cUVRE",'
            '"HORS-D\'ŒUVRE"],["\\u0001T","\\u0001BC\x8cUR D\x92OR","CŒUR D\'OR"],["\\u0001T","\\u0001B«Bonjour»\x85","«Bonjour»..."],["\\u0001T","\\'
            'u0001B¨ÌÀ¨","ЁМАЁ"],["\\u0001T","\\u0001BÍ¢·í","祂當"],["\\u0001T","\\u0001B¨ÒÃÒ","例證"],["\\u0001T","\\u0001BÁnMod","聲Mod"],["\\u0001T","'
            '\\u0001B»\\\\mod","蓋mod"],["\\u0001T","\\u0001BÅvNPC","權NPC"],["\\u0001T","\\u0001BÄaOK","懸OK"]]'):
            self._ok_raw(exp, raw)
        for keep in _jl('["TrueHUD尋","UI悲","I悲劇","佳績","享騎","佩館"]'):
            ae((keep, keep, False), (_dec(keep.encode('cp950')), _f6(keep), _f11(keep)), keep)
        for s in _jl('["马厩","边框","借单","常规","重置","屏幕","严制"]'):
            self._ok_enc(s, 'gbk')
        for s in _jl('["有bug的mod","這mod有bug","此mod的esp","是skse的bug","從a到b","按e或r"]'):
            self._ok_enc(s, 'cp950')
            self._ok_enc(s, 'gbk')
        self.rst()
        self.solo('Ambig28',
            {'Ambig28.esp': _plg('[[["G","WEAP",[["WEAP",2048,[["E","A0"],["FULL","\\u0001BÅwmod\\u0000"]]],["WEAP",2049,[["E","A1"],["FULL","\\u0001BÄqmod\\u0000"]]]]]],'
            '{}]')}, ['Ambig28.esp'])
        at([] == self.fill({}, 'r28_amb')['files'] and sub2(_t2(), 'counts', 'mojibake_left') >= 2)
        self.solo('VigSib28', {'Vigilant.esm': _plg('[[["G","ACTI",[["ACTI",4140724,[["E","VA"],["F",1],["Z","RNAM","Activate"]]]]]],{"localized":true}]'),
            'Strings/Vigilant_english.strings': _sf([(1, '???')]), 'Interface/Translations/BadEnc28_english.txt': b'$A\tHello\r\n'}, ['Vigilant.esm'])
        _eq('啟動', [], _ftx(sub2((res_vs := self.fill(_jl('{"Activate":"啟動","Hello":"哈囉"}'), 'r28_vs')), 'files', 0))[_jt('["ACTI",4140724,"RNAM",0]')],
            sub2(res_vs, 'skipped', 'records'))

    def test_round29_r28_adversarial_regressions(self):
        _t0 = self._drop_fill
        from test_finalscan_v140 import define_font, swf
        _t0()
        md(self.ctx.profile_dir)
        put(self.lp(), '{"entries": {}}')
        self.mod('ModA29',
            {'ModA29.esp': _plg('[[["G","WEAP",[["WEAP",2048,[["E","A0"],["FULL","\\u0001BDovahkiin\x92s Sword\\u0000"]]],["WEAP",2049,[["E","A1"],["FULL","\\u0001BÌú½£'
            '\\u0000"]]],["WEAP",2050,[["E","A2"],["FULL","\\u0001BDonæ\x8a¯ touch\\u0000"]]],["WEAP",2051,[["E","A3"],["FULL","\\u0001BÖþ²¨\x84¦\\u0'
            '000"]]]]]],{}]'), 'LocA29.esp': _plg('[[["G","WEAP",[["WEAP",2048,[["E","L0"],["F",1]]]]]],{"localized":true}]'), 'Strings/LocA29_english.strings': _sf([(1, 'X' * 18)]).replace(b'X' * 18, b'Dovahkiin\x92s Shield')})
        self.fm({FN: _plg('[[["G","WEAP",[["WEAP",2048,[["E","A0"],["Z","FULL","完全偽造零"]]],["WEAP",2049,[["E","A1"],["Z","FULL","完全偽造一"]]],["WEAP",2050,[["E","A2"],'
            '["Z","FULL","完全偽造二"]]],["WEAP",2051,[["E","A3"],["Z","FULL","筑波劍"]]]]]],{"masters":["ModA29.esp"]}]'), 'Strings/LocA29_english.strings': _sf([(1, '完全偽造盾')])})
        self.assert_refused(self.final([FM, 'ModA29'], ['ModA29.esp', 'LocA29.esp', FN]), 'UNVERIFIED_FILL_OVERRIDE: 4')
        ain(_jt('["moda29.esp",2051,"FULL",0]'), self._val_tgts()['plugin_text'])
        self.learn(_jl('{"Dovahkiin\'s Sword":"龍裔之劍","Don\'s touch":"別碰","Dovahkiin\'s Shield":"龍裔之盾"}'))
        self.fm({FN: _plg('[[["G","WEAP",[["WEAP",2048,[["E","A0"],["Z","FULL","龍裔之劍"]]],["WEAP",2049,[["E","A1"],["Z","FULL","鐵劍"]]],["WEAP",2050,[["E","A2"],["Z"'
            ',"FULL","別碰"]]],["WEAP",2051,[["E","A3"],["Z","FULL","筑波劍"]]]]]],{"masters":["ModA29.esp"]}]'), 'Strings/LocA29_english.strings': _sf([(1, '龍裔之盾')])})
        self._ok_fin(True)
        _t0()
        self.mod('Fonts29', {'Interface/fontconfig.txt': 'fontlib "Interface\\UI.swf"\nfontlib "Interface\\SkyrimBooks.swf"\n',
            'Interface/UI.swf': swf(b'FWS', define_font('書龍鐵劍盾')), 'Interface/SkyrimBooks.swf': swf(b'FWS', define_font('書'))})
        self.m1('Base29', 'Base29.esp',
            _plg('[[["G","WEAP",[["WEAP",2048,[["E","W0"],["Z","FULL","鐵劍"]]],["WEAP",2049,[["E","W1"],["Z","FULL","Iron Shield"]]]]],["G","BOOK",[["BOOK"'
            ',2050,[["E","B2"],["F","Book"],["Z","DESC","龍"]]]]]],{}]'))
        self.fm1(FN,
            _plg('[[["G","WEAP",[["WEAP",2049,[["E","W1"],["F","鐵盾"]]],["WEAP",2049,[["E","W1"]]]]],["G","BOOK",[["WEAP",2050,[["E","B2"],["F","書"],["Z","'
            'DESC","龍"]]]]],["G","STAT",[["WEAP",2048,[["E","W0"],["FULL","\\u0001Bí\x95\x9cê¸\x80ê²\x80\\u0000"]]]]]],{"masters":["Base29.esp"]}]'))
        self.profile([FM, 'Base29', 'Fonts29'], ['Base29.esp', FN])
        self.learn(_jl('{"Iron Shield":"鐵盾","Book":"書"}'))
        sc_g29 = self._scan()
        at(bool((f_rec29 := next((p['record'] for p in sc_g29.parsed if tr._is_generated_fill(p))))['dups']) and f_rec29['bad_groups']
            and (sc_g29.fill_source_positions == {}))
        self.assert_refused(_f2(self.ctx, scan=None, allowlist_path=self.base / 'none.json'), 'UNVERIFIED_FILL_OVERRIDE', korean_left=1)
        self.fm1(FN, _plg('[[["G","WEAP",[["WEAP",2050,[["E","B2"],["F","書"],["Z","DESC","龍"]]]]]],{"masters":["Base29.esp"]}]'))
        _eq({}, False, (sc_rt29 := self._scan()).fill_source_positions, next((sub2(p, 'record',
            'bad_groups') for p in sc_rt29.parsed if tr._is_generated_fill(p))))
        at(any(('UNVERIFIED_FILL_OVERRIDE' in p for p in _f2(self.ctx, scan=None, allowlist_path=self.base / 'none.json')['gate_problems'])))
        _t0()
        put(self.lp(), '{"entries": {}}')
        self.mod('ResSrc29',
            mk('MCM/Config/Demo29/config.json MCM/Config/Bad29/config.json SKSE/Plugins/CommunityShaders/Themes/Dark29.json SKSE/Plugins/CommunityShader'
            's/Themes/Key29.json Interface/tweenoptions/demo29.json Interface/Translations/Demo29_english.txt', '{"pages": [{"content": [{"text": "Untranslated MCM"}]}]}', '{"pages": [{"content": [{"text": "Untranslated 2"}]}]}', '{"name": "Untranslated Theme", "description": "한글설명"}', '{"name": "Untranslated Name"}', '{"menuName": "Untranslated Tween"}', b'\xff\xfe' + b'$\x00D\x001\x00\t\x00U\x00n\x00t\x00r\x00a\x00n\x00s\x00l\x00a\x00t\x00e\x00d\x00 \x00T\x00x\x00t\x00\r\x00\n\x00'))
        self.fm(mk('MCM/Config/Demo29/config.json MCM/Config/Bad29/config.json SKSE/Plugins/CommunityShaders/Themes/Dark29.json SKSE/Plugins/CommunityShader'
            's/Themes/Key29.json Interface/tweenoptions/demo29.json Interface/Translations/Demo29_english.txt', '{"pages": []}', '{corrupt_json', '{"name": "$SpoofKey", "description": ""}', '{"description": "翻譯"}', '{corrupt_tween', b'\xff\xfe'))
        self.assert_refused(self.final([FM, 'ResSrc29'], []), 'UNVERIFIED_FILL_OVERRIDE: 9')
        _t0()
        self.solo('AmbSib29', {'AmbSib29.esp': _plg('[[["G","ACTI",[["ACTI",2048,[["E","AS"],["F",1],["Z","RNAM","Activate"]]]]]],{"localized":true}]'),
            'Strings/AmbSib29_english.strings': _sf([(1, 'X' * 6)]).replace(b'X' * 6, b'\xc5wmods'),
            'AmbIn29.esp': _plg('[[["G","WEAP",[["WEAP",2049,[["E","AI"],["FULL","\\u0001BÅwmods\\u0000"]]]]]],{}]')}, ['AmbSib29.esp', 'AmbIn29.esp'])
        sc_a29 = self._scan()
        af(any((t[1] == 'Åwmods' for t in sc_a29.occurrences.get(_jt('["ambin29.esp",2049,"FULL",0]'), ()))))
        at([] == (b_a29 := _bcf(self.ctx, {'Activate': '啟動'}, self.base / 'r29_amb' / FN, scan=sc_a29))['files']
            and any(('corrupted localized text' in r['reason'] for r in sub2(b_a29, 'skipped', 'records'))))
        for raw, exp in _bx('["\\u0001T",["\\u0001T","\\u0001BYou´re welcome.","You\'re welcome."],["\\u0001T","\\u0001BWe´ve arrived.","We\'ve arrived."],["\\u0001T'
            '","\\u0001BWE´LL SEE.","WE\'LL SEE."],["\\u0001T","\\u0001BI´LL GO.","I\'LL GO."]]'):
            self._ok_raw(exp, raw)
        ae(_jt('["WE\'LL SEE.","I\'LL GO.","DON\'T TOUCH","YOU\'re","Don\'s touch"]'),
            ((_0 := _f6)('WE尊L SEE.'), _0('I尊L GO.'), _0('DON幅 TOUCH'), _0('YOU愉e'), _0('Don抯 touch')))
        for keep in _jl('["HUD幅","DLC幅","MOD幅","TrueHUD尋","UI悲","I悲劇"]'):
            ae((keep, False), (_0(keep), _f11(keep)), keep)
        at(tr._ambig_cp950(b'\xa5i\xb4d'))
        t_rep0 = _pt()
        af(_f11('繁體中文長文本測試' * 18700))
        _eq(('A' * 50 + '幅') * 8000, "DON'T " * 20000, _0(('A' * 50 + '幅') * 8000), _0('DON幅 ' * 20000))
        at(_pt() - t_rep0 < 1.0)
        self.mod('Laun29',
            {'Laun29.esp': _plg('[[["G","WEAP",[["WEAP",2048,[["E","L0"],["FULL","\\u0001BÅK¼C??"]]],["WEAP",2049,[["E","L1"],["FULL","\\u0001BÅwmod"]]]]]],{}]'), 'LocLaun29.esp': _plg('[[["G","WEAP",[["WEAP",2048,[["E","LL0"],["FULL","\\u0001B\\u0001\\u0000\\u0000\\u0000"]]],["WEAP",2049,[["E","LL1"],["FULL","\\u0001B\\'
            'u0002\\u0000\\u0000\\u0000"]]]]]],{"localized":true}]'), 'Strings/LocLaun29_english.strings': _sf([(1, 'X' * 6), (2, 'YYY')]).replace(b'X' * 6, b'\xc5K\xbcC??').replace(b'YYY', b'1\x962')})
        self.fm({FN: _plg('[[["G","WEAP",[["WEAP",2048,[["E","L0"],["Z","FULL","鐵劍??"]]],["WEAP",2049,[["E","L1"],["Z","FULL","Åwmod"]]]]]],{"masters":["Laun29.esp'
            '"]}]'), 'Strings/LocLaun29_english.strings': _sf(_bx('[["\\u0001T",1,"鐵劍??"],["\\u0001T",2,"1–2"]]'))})
        at(not (fin_l29 := self.final([FM, 'Laun29'], ['Laun29.esp', 'LocLaun29.esp', FN]))['ok'] and 3 == sub2(fin_l29, 'counts', 'mojibake_left')
            and ('UNVERIFIED_FILL_OVERRIDE: 3' in '\n'.join(fin_l29['gate_problems'])))
        _t0()
        self.m1('Sc29', 'Sc29.esp', _plg('[[["G","WEAP",[["WEAP",2048,[["E","S0"],["F","Iron Sword"]]]]]],{}]'))
        self.fm1(FN, _plg('[[["G","WEAP",[["WEAP",2048,[["E","S0"],["F","未驗證假譯"]]]]]],{"masters":["Sc29.esp"]}]'))
        self.profile([FM, 'Sc29'], ['Sc29.esp', FN])
        self.rufo(self._scan())
        ae([], tr._resource_fills(SimpleNamespace(parsed=[], winners={'interface/translations/quicklootie_english.txt': ('M',
            SimpleNamespace(name='QuickLootIE_english.txt', read_bytes=lambda: b'\xff\xfe\x00'))}, providers={}), {}))
        (rc_d := (self.base / 'rc29')).mkdir(exist_ok=True)
        put((fp29 := (rc_d / FN)), _plg('[[["G","WEAP",[["WEAP",2048,[["E","W"],["F","鐵劍"]]]]]],{"masters":["A.esp"]}]'))
        wjson(rc_d / _f4, {'schema': _f28, 'fills': {FN.lower(): {'sha256': tr.hash_file(fp29),
            'entries': _jl('[["A.esp","a.esp",2048,"FULL",0,"Iron Sword","鐵劍"]]')}}})
        ain(_jt('["a.esp","a.esp",2048,"FULL",0]'), _f13(SimpleNamespace(parsed=[mk('name mod path record', 'A.esp', 'A', rc_d / 'A.esp',
            mk('masters records rtypes parents', [], {('a.esp', 2048)}, {}, {})), mk('name mod path record', FN, FM, fp29,
            _rpt(fp29, all_groups=True))]))[0])
        ae(_jt('["ЁКАЛ","例證","灰刃"]'), (_dec(b'\xa8\xca\xc0\xcb'), _dec(b'\xa8\xd2\xc3\xd2'), _dec(b'\xbb\xd2\xc8\xd0')))

    def test_round30_r29_adversarial_regressions(self):
        _t1 = self.fm
        _t0 = self._drop_fill
        self.m1('LocF30', 'LocF30.esp', _plg('[[["G","WEAP",[["WEAP",2048,[["E","W0"],["F","Iron Sword"]]]]]],{}]'))
        fill_loc = self.fp(FN)
        self.fm1(FN, _plg('[[["G","WEAP",[["WEAP",2048,[["E","W0"],["F",999]]]]]],{"masters":["LocF30.esp"],"localized":true}]'))
        wjson(self.srp(), {'schema': _f28, 'fills': {FN: {'sha256': tr.hash_file(fill_loc),
            'entries': _jl('[["LocF30.esp","locf30.esp",2048,"FULL",0,"Iron Sword","鐵劍"]]')}}})
        self.profile([FM, 'LocF30'], ['LocF30.esp', FN])
        _eq({}, {}, (sc_lf := self._scan()).fill_source_positions, _f13(sc_lf)[0])
        self.ref('UNVERIFIED_FILL_OVERRIDE')
        _t0()
        self.m1('SkseAl30', 'SKSE/Plugins/CommunityShaders/Themes/Dark30.json', '{"name": "한글"}\n')
        self.fm1('SKSE/Plugins/CommunityShaders/Themes/Dark30.json', '{"name": "DALC"}\n')
        self.profile([FM, 'SkseAl30'], [])
        self.assert_refused(_f2(self.ctx, scan=None, glyphs=None), 'UNVERIFIED_FILL_OVERRIDE: 1')
        _t0()
        self.solo('Vmad30', {'TrueHUD30.esp': plugin_bytes([group('QUST', record('QUST', 2048,
            [_ed('Q0'), sub('VMAD', vmad('True HUD')), _fu('True HUD Quest')])), group('GMST',
            record('GMST', 2049, [_ed('sText30'), _sz('DATA', 'Hello World')]))]),
            'MCM/Config/TrueHUD30/config.json': '{"modName": "True HUD", "displayName": "真實介面"}'}, ['TrueHUD30.esp'])
        self.learn((d_vm := _jl('{"True HUD Quest":"真實任務","Hello World":"哈囉世界"}')))
        self.install(self.fill(d_vm, 'r30_vm_ok'), ['Vmad30'], ['TrueHUD30.esp'])
        self._ok_fin(True)
        self.fm1(FN, plugin_bytes([group('QUST', record('QUST', 2048, [_ed('Q0'), sub('VMAD', vmad('한글 해킹')), _fu('真實任務')])),
            group('GMST', record('GMST', 2049, [_ed('sText30'), _sz('DATA', 'textures/hack.dds')]))], masters=['TrueHUD30.esp']))
        self.ref('UNVERIFIED_FILL_OVERRIDE: 2', korean_left=1)
        _t1({FN: plugin_bytes([group('QUST', record('QUST', 2048, [_ed('Q0'), sub('VMAD', vmad('SpoofMod')), _fu('真實任務')])),
            group('GMST', record('GMST', 2049, [_ed('sText30'), _sz('DATA', 'textures/hack.dds')]))], masters=['TrueHUD30.esp']),
            'MCM/Config/Spoof30/config.json': '{"modName": "SpoofMod"}'})
        self.ref('UNVERIFIED_FILL_OVERRIDE')
        ae('AAAA WE尊É', _f6('AAAA WE尊É'))
        t0_mj = _pt()
        at('a' * 100000 + 'é' == _f6('a' * 100000 + 'é') and _pt() - t0_mj < 0.25)
        _t0()
        self.mod('Dup30',
            {'Interface/Translations/Dup30_english.txt': b'\xff\xfe$\x00D\x001\x00\t\x00U\x00n\x00t\x00r\x00a\x00n\x00s\x00l\x00a\x00t\x00e\x00d\x00\r\x00\n\x00',
            'MCM/Config/Dup30/config.json': '{"pages": [{"content": [{"text": "Untranslated"}]}]}'})
        self.learn({'Untranslated': '啟動'})
        for txt_body, mcm_body in _jl('[["$D1\\t한글 해킹\\r\\n$D1\\t啟動\\r\\n","{\\"pages\\": [{\\"content\\": [{\\"text\\": \\"한글 해킹\\", \\"text\\": \\"啟動\\"}]}]}"],["$D1\\t啟動\\r'
            '\\n$D1\\t한글 해킹\\r\\n","{\\"pages\\": [{\\"content\\": [{\\"text\\": \\"啟動\\", \\"text\\": \\"한글 해킹\\"}]}]}"]]'):
            _t1({'Interface/Translations/Dup30_english.txt': b'\xff\xfe' + txt_body.encode('utf-16-le'), 'MCM/Config/Dup30/config.json': mcm_body})
            at(not (fin_dup := self.final([FM, 'Dup30'], []))['ok'] and 2 == sub2(fin_dup, 'counts', 'korean_left')
                and any(('UNVERIFIED_FILL_OVERRIDE' in p for p in fin_dup['gate_problems'])))
        self.mod('Dup30', {'Interface/Translations/Dup30_english.txt': b'\xff\xfe' + '$D1\tUntranslated\r\n$D1\tUntranslated\r\n'.encode('utf-16-le'),
            'MCM/Config/Dup30/config.json': '{"pages": [{"content": [{"text": "Untranslated"}]}]}'})
        _t1({'Interface/Translations/Dup30_english.txt': b'\xff\xfe$\x00D\x001\x00\t\x00_U\xd5R\r\x00\n\x00$\x00D\x001\x00\t\x00_U\xd5R\r\x00\n\x00',
            'MCM/Config/Dup30/config.json': '{"pages": [{"content": [{"text": "啟動"}]}]}'})
        self._ok_fin(True)
        for keep_cp in _jl('["HUD幅","DLC幅","MOD幅","I幅"]'):
            ae((keep_cp, True), (_dec((raw_cp := keep_cp.encode('cp950'))), tr._ambig_cp950(raw_cp)), keep_cp)
        at(tr._ambig_cp950(b'It\xb4s \xc5wmod'))
        for raw_c, exp_c in _bx('["\\u0001T",["\\u0001T","\\u0001BDON´T","DON\'T"],["\\u0001T","\\u0001Bdon´t","don\'t"],["\\u0001T","\\u0001BDon´t","Don\'t"],["\\u0001T'
            '","\\u0001BI´m","I\'m"],["\\u0001T","\\u0001BI´LL","I\'LL"]]'):
            ae(exp_c, _dec(raw_c), raw_c)
        _t0()
        self.mod('Dol30',
            {'Interface/Translations/Dol30_english.txt': b'\xff\xfe' + '$OrigKey\t已註冊\r\n$KeepMe\t保留\r\n$TweenKey\t選單\r\n'.encode('utf-16-le'),
            'SKSE/Plugins/CommunityShaders/Themes/T30.json': '{"name": "$OrigKey", "displayName": "$KeepMe", "description": "Hello"}\n',
            'Interface/tweenoptions/d30.json': '{"menuName": "$TweenKey", "top": "Up"}\n'})
        self.learn(_jl('{"Hello":"哈囉","Up":"上"}'))
        _t1(_jl('{"SKSE/Plugins/CommunityShaders/Themes/T30.json":"{\\"name\\": \\"$HijackedKey\\", \\"displayName\\": \\"\\", \\"description\\": \\"哈囉\\'
            '"}\\n","Interface/tweenoptions/d30.json":"{\\"menuName\\": \\"\\", \\"top\\": \\"上\\"}\\n"}'))
        self.assert_refused(self.final([FM, 'Dol30'], []), 'UNVERIFIED_FILL_OVERRIDE: 3')
        _t1(_jl('{"SKSE/Plugins/CommunityShaders/Themes/T30.json":"{\\"name\\": \\"$OrigKey\\", \\"displayName\\": \\"$KeepMe\\", \\"description\\": \\"哈'
            '囉\\"}\\n","Interface/tweenoptions/d30.json":"{\\"menuName\\": \\"$TweenKey\\", \\"top\\": \\"上\\"}\\n"}'))
        self._ok_fin(True)
        put((gp := (self.base / 'grup30.esp')),
            _plg('[[["G","\\u0001BDIAL",[["DIAL",2048,[["E","D0"]]],["G","\\u0001B\\u0000\\b\\u0000\\u0000",[["INFO",2049,[]]],7]]],["G","\\u0001BCELL",[['
            '"CELL",2050,[]],["G","\\u0001B\\u0002\\b\\u0000\\u0000",[["G","\\u0001B\\u0002\\b\\u0000\\u0000",[["REFR",2051,[]]],8]],6]]]],{}]'))
        af(_rpt(gp, all_groups=True)['bad_groups'])
        for bad_body in (group(b'WEAP', group(b'WEAP', record('WEAP', 2048, []), 2)), group(b'DIAL', record('INFO', 2049, [])),
            group(b'WRLD', record('CELL', 2050, [])), group(b'CELL', group(b'\x02\x08\x00\x00', group(b'\x99\t\x00\x00', record('REFR', 2051, []), 8), 6))):
            put(gp, plugin_bytes([bad_body]))
            at(_rpt(gp, all_groups=True)['bad_groups'])
        _t0()
        self.solo('Hint30', {'Hint30.esp': _plg('[[["G","WEAP",[["WEAP",2048,[["E","H0"],["FULL","\\u0001BÖþ²¨\x84¦\\u0000"]]]]]],{}]'),
            'Interface/Translations/Hint30_chinese.txt': b'\xff\xfe$\x00K\x001\x00\t\x00B0D0F0\r\x00\n\x00'}, ['Hint30.esp'])
        put(self.lp(), '{"entries": {}}')
        self.install(self.fill({}, 'r30_h'), ['Hint30'], ['Hint30.esp'])
        at(self.vfw(self._scan())['ok'])
        self.assert_refused(self.vfw(language='chinese'), 'KANA_LEFT', japanese_left=1)
        ae([], tr._resource_fills(SimpleNamespace(parsed=_jl('[{"name":"Loc30.esp","record":{"localized":true}}]'), providers={},
            winners={'strings/loc30_english.strings': ('M30', SimpleNamespace(name='Loc30_english.strings', read_bytes=lambda: b'BAD')),
            'interface/translations/loc30_english.txt': ('M30', SimpleNamespace(name='Loc30_english.txt',
            read_bytes=lambda: (_ for _ in ()).throw(OSError('io'))))}), {}))
        self.m1('AmbCopy30A', 'Copy30.esp', _plg('[[["G","WEAP",[["WEAP",2048,[["E","C0"],["F","Iron Sword"]]]]]],{}]'))
        self.m1('AmbCopy30B', 'Copy30.esp', _plg('[[["G","WEAP",[["WEAP",2048,[["E","C0"],["FULL","\\u0001BÅwmods\\u0000"]]]]]],{}]'))
        self.profile(['AmbCopy30B', 'AmbCopy30A'], ['Copy30.esp'])
        cp30 = tr.plugin_copies(self._scan())['copy30.esp']
        ae({}, tr._decoded_copy(self._scan(), next((c for c in cp30 if c['mod'] == 'AmbCopy30B')))['texts'])
        _t0()
        self.solo('Str30', {'Str30.esp': _plg('[[["G","WEAP",[["WEAP",2048,[["E","S0"],["F",1]]]]]],{"localized":true}]'),
            'Strings/Str30_english.strings': _sf(_bx('[["\\u0001T",1,"Iron Sword"],["\\u0001T",2,"Unused Line"]]'))}, ['Str30.esp'])
        self.learn(_jl('{"Iron Sword":"鐵劍","Unused Line":"未使用行"}'))
        self.install(self.fill(_jl('{"Iron Sword":"鐵劍","Unused Line":"未使用行"}'), 'r30_str_ok'), ['Str30'], ['Str30.esp'])
        self._ok_fin(True)
        for blob in (b'\x00\x01', _sf([(1, '鐵劍')]), _sf(_bx('[["\\u0001T",1,"鐵劍"],["\\u0001T",2,"Unused Line"],["\\u0001T",99,"한글 해킹"]]')),
            _sf(_bx('[["\\u0001T",1,"鐵劍"],["\\u0001T",2,"未驗證偷改"]]'))):
            self.fm1('Strings/Str30_english.strings', blob)
            self.assert_refused((fin_st := self.final([FM, 'Str30'], ['Str30.esp'])), 'UNVERIFIED_FILL_OVERRIDE')
            if b'\xed\x95\x9c' in blob:
                at(sub2(fin_st, 'counts', 'korean_left') >= 1)

    def test_round31_r30_adversarial_regressions(self):
        _t4 = self.assert_refused
        _t3 = self.final
        _t2 = self.learn
        _t1 = self.fill
        _t0 = self.solo
        (_0 := self.rst)()
        _t0('Dup31', {'Interface/Translations/Dup31_english.txt': '\ufeff$DUP\tFirst\r\n$DUP\tSecond\r\n'.encode('utf-16-le'),
            'MCM/Config/Dup31/config.json': b'{"pages":[{"content":[{"text":"Alpha","text":"Beta"},{"text":"Alpha"}]}]}'}, [])
        at({'First', 'Second', 'Alpha', 'Beta'} <= plks(self._scan().gaps, 'text'))
        res1 = _t1((d_dup := _jl('{"First":"第一","Second":"第二","Alpha":"阿爾法","Beta":"貝塔"}')), 'r31_dup_ok')
        ae(2, (mcm_r := next((r for r in res1['resource_files'] if r['relative'].casefold() == 'mcm/config/dup31/config.json')))['strings'])
        _eq(1, 1, (mcm_out := _pfp(mcm_r).read_text('utf-8')).count('貝塔'), mcm_out.count('阿爾法'))
        tx_ok = rbytes(next((r['path'] for r in res1['resource_files'] if r['relative'].casefold() == 'interface/translations/dup31_english.txt')))
        self.install(res1, ['Dup31'], [])
        _t2(d_dup)
        self._ok_fin(True)
        _0()
        self.fm({'Interface/Translations/Dup31_english.txt': b'\xff\xfe$\x00D\x00U\x00P\x00\t\x00,{\x00N\xc4z9e\r\x00\n\x00$\x00D\x00U\x00P\x00\t\x00,{\x8cN\r\x00\n\x00',
            'MCM/Config/Dup31/config.json': mcm_out.encode()})
        _t4(_t3([FM, 'Dup31'], []), 'UNVERIFIED_FILL_OVERRIDE')
        _0()
        self.fm({'Interface/Translations/Dup31_english.txt': tx_ok,
            'MCM/Config/Dup31/config.json': '{"pages":[{"content":[{"text":"貝塔","text":"竄改"},{"text":"阿爾法"}]}]}'.encode()})
        _t4(_t3([FM, 'Dup31'], []), 'UNVERIFIED_FILL_OVERRIDE')
        for raw in _bx('["\\u0001T","\\u0001Bä¸","\\u0001BTest ä¸","\\u0001Bª»","\\u0001B1\x962 Åwmod","\\u0001Bâ\x80"]'):
            at(_ru(raw), repr(raw))
        af(_ru(b'\xa1K\xa1K'))
        _0()
        _t0('Raw31',
            {'Raw31.esp': _plg('[[["G","WEAP",[["WEAP",2048,[["E","RW0"],["FULL","\\u0001BTest ä¸\\u0000"]]],["WEAP",2049,[["E","RW1"],["Z","FULL","Iron Sword"]]]]]],{}'
            ']'), 'RawLoc31.esp': _plg('[[["G","WEAP",[["WEAP",2048,[["E","RL0"],["F",1]]]]]],{"localized":true}]'), 'Strings/RawLoc31_english.strings': raw_strings([(1, b'\xaa\xbb')])}, ['Raw31.esp', 'RawLoc31.esp'])
        self.ref(mojibake_left=2)
        fill_esp = _pfn(sub2(_t1({'Iron Sword': '鐵劍'}, 'r31_raw_launder', mods=['Raw31'], plugins=['Raw31.esp', 'RawLoc31.esp']), 'files', 0))
        _t2({'Iron Sword': '鐵劍'})
        self.fm({fill_esp: _pw((2048, 'RW0', z(_dec(b'Test \xe4\xb8'))), (2049, 'RW1', b'\xe9\x90\xb5\xe5\x8a\x8d\x00'), masters=['Raw31.esp']),
            'Strings/RawLoc31_english.strings': raw_strings([(1, _dec(b'\xaa\xbb').encode())])})
        _t4(_t3([FM, 'Raw31'], ['Raw31.esp', 'RawLoc31.esp', fill_esp]), 'UNVERIFIED_FILL_OVERRIDE', 'MOJIBAKE_LEFT')
        _0()
        _t0('Pex31', {'Scripts/pdgaxp_playerscript.pex': (orig_pex := mk_pex(['pdgaxp_playerscript', 'PDGAXP Initialised!']))}, [])
        res_pex = _t1((d_pex := {'PDGAXP Initialised!': 'PDGAXP 已初始化！'}), 'r31_pex_ok')
        good_pex = rbytes(next((r for r in res_pex['resource_files'] if r['relative'].casefold() == 'scripts/pdgaxp_playerscript.pex'))['path'])
        self.install(res_pex, ['Pex31'], [])
        _t2(d_pex)
        self._ok_fin(True)
        for pfiles in ({'Scripts/pdgaxp_playerscript.pex': mk_pex(['pdgaxp_playerscript', '未驗證偷改'])},
            {'Scripts/pdgaxp_playerscript.pex': good_pex, 'Scripts/evil.pex': mk_pex(['evil', 'Bad'])},
            {'Scripts/pdgaxp_playerscript.pex': good_pex, 'Scripts/sub/evil.pex': mk_pex(['evil', 'Nested'])},
            {'Scripts/pdgaxp_playerscript.pex': orig_pex}):
            _0()
            self.fm(pfiles)
            _t4(_t3([FM, 'Pex31'], []), 'UNVERIFIED_FILL_OVERRIDE', msg=pfiles.keys())
        _0()
        self.mod('Vmad31', mk('Vmad31.esp Vmad2_31.esp OrphanDial31.esp Interface/Translations/Vmad31_english.txt',
            _pg('QUST', record('QUST', 2048, [_ed('Q1'), sub('VMAD', vmad(mod_name='$VM_KEY', pages=('General',)))]) + record('QUST', 2050,
            [_ed('Q3'), sub('VMAD', vmad(mod_name='', pages=('General',)))]) + record('QUST', 2051,
            [_ed('Q4'), sub('VMAD', vmad(mod_name='Plain Opt', pages=('General',)))])),
            _p1('QUST', 2049, [_ed('Q2'), sub('VMAD', vmad(mod_name='M', pages=('A',))), sub('VMAD', vmad(mod_name='M', pages=('B',)))]),
            _plg('[[["G","DIAL",[["G","\\u0001B\x99\x99\x99\\u0000",[["INFO",2048,[["Z","NAM1","Orphan"]]]],7]]]],{}]'),
            b'\xff\xfe$\x00O\x00T\x00H\x00E\x00R\x00\t\x00O\x00k\x00\r\x00\n\x00'))
        af((rt_v := _rpt(self.mo2 / 'mods/Vmad31/Vmad31.esp', all_groups=True))['bad_groups'])
        ae({2048: b'$VM_KEY', 2050: b'', 2051: b'Plain Opt'}, {x[1]: x[5] for x in rt_v['texts'] if x[3:5] == ('VMAD', 0)})
        at(_rpt(self.mo2 / 'mods/Vmad31/Vmad2_31.esp', all_groups=True)['bad_groups']
            and _rpt(self.mo2 / 'mods/Vmad31/OrphanDial31.esp', all_groups=True)['bad_groups'])
        self.profile(['Vmad31'], ['Vmad31.esp'])
        res_v = _t1(_jl('{"Plain Opt":"一般選項","Ok":"好"}'), 'r31_vmad', mods=['Vmad31'], plugins=['Vmad31.esp'])
        _t2(_jl('{"Plain Opt":"一般選項","Ok":"好"}'))
        at(not (st_vm_rk := _t3())['ok'] and '$VM_KEY' in st_vm_rk['raw_key_samples'])
        f_vm_esp = _pfn(sub2(res_v, 'files', 0))
        for bad_mn in ('$MissingUpstreamKey', ''):
            self.fm1(f_vm_esp, _p1('QUST', 2051, [_ed('Q4'), sub('VMAD', vmad(mod_name=bad_mn, pages=('General',)))], 'Vmad31.esp'))
            _t4(_t3([FM, 'Vmad31'], ['Vmad31.esp', f_vm_esp]), 'UNVERIFIED_FILL_OVERRIDE', msg=repr(bad_mn))
        at(_f24(b'sMsg', b'foo.esp is cool\x00', False, allow_asset=True) and _f24(b'sMsg', b'See readme.txt now\x00', False, allow_asset=True)
            and (not (_f24(b'sMsg', b'Skyrim.esm\x00', False) or _f24(b'sMsg', b'readme.txt\x00', False))))
        md((gmst_dir := (self.base / 'gmst31')))
        (p_bef := (gmst_dir / 'bef.esp')).write_bytes(_plg('[[["G","GMST",[["GMST",2048,[["Z","DATA","Before Edid Text"],["E","sTestBefore"]]]]]],{}]'))
        ain(b'Before Edid Text', [t[5] for t in _rpt(p_bef)['texts']])
        (p_trunc := (gmst_dir / 'trunc.esp')).write_bytes(_pg('WEAP',
            b'WEAP' + U32(len((bad_weap := (_ed('W1') + _fu('Keep Preceding') + b'\x01')))) + b'\x00\x00\x00\x00\x00\x08\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00' + bad_weap))
        at((rt_tr := _rpt(p_trunc))['errors'] and b'Keep Preceding' in [t[5] for t in rt_tr['texts']])
        for fn, subs in (('d2.esp', [_ed('sG'), _sz('DATA', 'A'), _sz('DATA', 'B')]), ('e0.esp', [_sz('DATA', 'A')]),
            ('e2.esp', [_ed('sG'), _ed('sG'), _sz('DATA', 'A')])):
            (pg := (gmst_dir / fn)).write_bytes(_p1('GMST', 2048, subs))
            at(_rpt(pg, all_groups=True)['bad_groups'], fn)
        at(not (_f15('$한글') or _f15('$500 Gold')) and _f15('$VALID_KEY'))
        _0()
        _t0('P21',
            mk('MCM/Config/P21/config.json SKSE/Plugins/CommunityShaders/Themes/t.json Interface/TweenOptions/P21.json Interface/Translations/P21_englis'
            'h.txt', b'{"pages":[{"content":[{"text":"$500 Gold"}]}]}', b'{"displayname":"$500 Gold"}', b'{"menuName":"$500 Gold"}', '\ufeff$GOOD_K\t$한글\r\n$GOLD_K\t$500 Gold\r\n'.encode('utf-16-le')), [])
        self.ref(english_left=4, korean_left=1)
        _0()
        _t0('CS31', {'SKSE/Plugins/CommunityShaders/Translations/en.json': b'{"language": "English", "locale": "en_US", "greeting": "Good Morning"}'}, [])
        res_cs = _t1((d_cs := {'Good Morning': '早安'}), 'r31_cs_ok', mods=['CS31'], plugins=[])
        _t2(d_cs)
        self._ok_fin(True)
        for cs_bad in _jl('["{\\"language\\": \\"English\\", \\"locale\\": \\"zh_TW\\", \\"greeting\\": \\"早安\\"}","{\\"language\\": \\"繁體中文\\", \\"locale\\": \\"e'
            'n_US\\", \\"greeting\\": \\"早安\\"}","{\\"locale\\": \\"zh_TW\\", \\"language\\": \\"繁體中文\\", \\"greeting\\": \\"早安\\"}","{\\"language\\"'
            ': \\"繁體中文\\", \\"language\\": \\"繁體中文\\", \\"locale\\": \\"zh_TW\\", \\"greeting\\": \\"早安\\"}"]'):
            self.fm1('SKSE/Plugins/CommunityShaders/Translations/zh_tw.json', cs_bad.encode())
            self.ref('UNVERIFIED_FILL_OVERRIDE', msg=cs_bad)
        at((_f19('100%') and _f19('HUD')) and (not (_f19('hello') or _f19('ààà') or _f19('Don愒')))
            and tr._clean_target_ok(('OTHER', '100%'), '100%', {}, 'plugin_text') and tr._clean_target_ok(('EN', 'HUD'), 'HUD', {}, 'plugin_text'))
        _0()
        self.m1('HealBase31', 'InlineBase31.esp', _plg('[[["G","WEAP",[["WEAP",2048,[["E","IH0"],["F","HUD"]]]]]],{}]'))
        self.mod('Heal31', {'LocPct31.esp': _plg('[[["G","ENCH",[["ENCH",2048,[["E","LP0"],["F",1]]]]]],{"localized":true}]'),
            'Strings/LocPct31_english.strings': _sf([(1, '100% ààà')]),
            'InlineCorrupt31.esp': _plg('[[["G","WEAP",[["WEAP",2048,[["E","IH0"],["FULL","\\u0001BHUDä¸\\u0000"]]]]]],{"masters":["InlineBase31.esp"]}]')})
        self.profile(['Heal31', 'HealBase31'], _jl('["InlineBase31.esp","InlineCorrupt31.esp","LocPct31.esp"]'))
        rep_str_data, rep_str_map = _f10(raw_strings([(1, b'\xe4\xb8')]), 'strings', {}, {}, {1: b'100%'})
        _eq('100%', {1: b'100%'}, rep_str_map[1], _f7(rep_str_data, 'strings'))
        sc_h = self._scan()
        _eq(1, ('100% ààà', '100%'), (f_one := tr._fill_one(next((p for p in sc_h.parsed if p['name'] == 'LocPct31.esp')), [], sc_h.record_winners,
            localized_lookup=lambda *a: (b'100% \xc3\xa0\xc3\xa0\xc3\xa0', 'STRINGS'), repair_lookup=lambda *a: '100%',
            force=[('locpct31.esp', 2048)]))['records'], sub2(f_one, 'validated_targets', _jt('["locpct31.esp",2048,"FULL",0]')))
        self.profile(['Heal31', 'HealBase31'], ['InlineBase31.esp', 'InlineCorrupt31.esp'])
        res_inl = _t1({'unrelated': '無關'}, 'r31_inl_heal', mods=['Heal31', 'HealBase31'], plugins=['InlineBase31.esp', 'InlineCorrupt31.esp'])
        self._ok_fin(True)
        for raw_p3, exp_p3 in _bx('["\\u0001T",["\\u0001T","\\u0001B<Alias=A>´s sword and <Alias=B>´s shield","<Alias=A>\'s sword and <Alias=B>\'s shield"],["\\u0001T","\\'
            'u0001BAle ´n Tale and Mead ´n Bread","Ale \'n Tale and Mead \'n Bread"],["\\u0001T","\\u0001BWE´RE GONE, ´CAUSE WE´RE RICH","WE\'RE GONE'
            ', \'CAUSE WE\'RE RICH"]]'):
            at(exp_p3 == _dec(raw_p3) and (not _ru(raw_p3, exp_p3)))
        ae('AAAA HUD幅é', _f6('AAAA HUD幅é'))
        t0 = _pt()
        at(('A' * 50 + '幅') * 8000 == _f6(('A' * 50 + '幅') * 8000) and _pt() - t0 < 0.5)
        t1 = _pt()
        at(tr._CE_VALUE.fullmatch('</x>' * 10000 + '<') is None and _pt() - t1 < 0.2)
        _0()
        _t0('FillHdr31', {'FillHdr31.esp': _plg('[[["G","WEAP",[["WEAP",2048,[["E","FH0"],["F","Iron Sword"]]]]]],{}]')}, ['FillHdr31.esp'])
        put(self.pf('loadorder.txt'), 'FillHdr31.esp\n')
        _t2({'Iron Sword': '鐵劍'})
        orig_hdr = tr.plugin_header

        def bad_loc_hdr(path):
            h = orig_hdr(path)
            return {**h, 'localized': True} if Path(path).name.casefold().startswith(Path(FN).stem.casefold()) else h
        with po(tr, 'plugin_header', se=bad_loc_hdr):
            with self.assertRaisesRegex(modops.ModopsError, 'invalid flags or inactive masters'):
                self._gen()

    def test_round32_r31_adversarial_regressions(self):
        _t2 = self.solo
        _t1 = self.fm1
        _t0 = self.fill
        _s0 = self.profile
        _s1 = self.learn
        for raw in (b'Iron Sword \xe5\x81', b' - \xe5\xb7\xb2\xe5\x8f\xaf\xe4\xbd\xbf\xe7', b'Test \xe5\x81', b'Test \xe9\xad'):
            at(_ru(raw), repr(raw))
            at(_f12(1, raw, {}, {}, {}) is None)
        af(_ru(b'\xe9\x90\xb5\xe5\x8a\x8d') or _ru(b'\xc5K\xbcC'))
        (_1 := self.rst)()
        _t2('Trunc32',
            {'Trunc32.esp': _plg('[[["G","WEAP",[["WEAP",2048,[["E","TR0"],["FULL","\\u0001BIron Sword å\x81\\u0000"]]],["WEAP",2049,[["E","TR1"],["Z","FULL","Steel Sword'
            '"]]]]]],{}]'), 'TruncLoc32.esp': _plg('[[["G","WEAP",[["WEAP",2048,[["E","TL0"],["F",1]]]]]],{"localized":true}]'), 'Strings/TruncLoc32_english.strings': raw_strings([(1, b'Test \xe9\xad')])}, ['Trunc32.esp', 'TruncLoc32.esp'])
        (_0 := self.assert_refused)(self.vfw(), mojibake_left=2)
        b_tr = _t0({'Steel Sword': '鋼劍'}, 'r32_trunc')
        at(not any((b'Iron Sword' in rbytes(f['path']) for f in b_tr['files'])) and [] == b_tr['resource_files'])
        _s1({'Steel Sword': '鋼劍'})
        self.fm({(f_tr_esp := _pfn(sub2(b_tr, 'files', 0))): _pw((2048, 'TR0', z(_dec(b'Iron Sword \xe5\x81'))),
            (2049, 'TR1', b'\xe9\x8b\xbc\xe5\x8a\x8d\x00'), masters=['Trunc32.esp']), 'Strings/TruncLoc32_english.strings': _sf([(1, 'Test 欖')])})
        _s0([FM, 'Trunc32'], ['Trunc32.esp', 'TruncLoc32.esp', f_tr_esp])
        _0(self.vfw(), 'UNVERIFIED_FILL_OVERRIDE')
        _1()
        _t2('NonFillZh32', {'SKSE/Plugins/CommunityShaders/Translations/zh_tw.json': b'{"language": "English", "locale": "en_US", "k": "\\u65e9\\u5b89"}'},
            [])
        at(self.vfw()['ok'])
        _1()
        _t2('Json32',
            mk('MCM/Config/Json32/config.json SKSE/Plugins/CommunityShaders/Themes/t32.json Interface/TweenOptions/T32.json SKSE/Plugins/CommunityShader'
            's/Translations/en.json', b'{"pages": [{"content": [{"text": "Alpha", "x": 1}, {"text": ["keep"]}, {"options": ["OptA", {"text": "KeepObj"}]}]}]}', b'{"displayname": "Beta", "flag": true, "description": ["KeepList"]}', b'{"menuName": "Gamma", "nested": {"language": "en"}}', b'{"language": "English", "locale": "en_US", "k": "Delta"}'), [])
        res_j = _t0((d_json := _jl('{"Alpha":"阿爾法","OptA":"選項甲","Beta":"貝塔","Gamma":"伽瑪","Delta":"德爾塔"}')), 'r32_json_ok', mods=['Json32'], plugins=[])
        _s1(d_json)
        at(self.vfw()['ok'])
        fill_dir = self.fp()
        j_rels = _jl('{"mcm":"MCM/Config/Json32/config.json","theme":"SKSE/Plugins/CommunityShaders/Themes/t32.json","tween":"Interface/tweenoptions/T32.json"'
            ',"cs":"SKSE/Plugins/CommunityShaders/Translations/zh_TW.json"}')
        j_good = {k: rbytes(fill_dir / rel) for k, rel in j_rels.items()}
        for slot, payload, min_ko in _bx('[["\\u0001T","mcm","{\\"pages\\":[{\\"content\\":[{\\"text\\":\\"阿爾法\\",\\"x\\":1,\\"x\\":2},{\\"text\\":[\\"keep\\"]},{\\"options\\":['
            '\\"選項甲\\",{\\"text\\":\\"KeepObj\\"}]}]}]}",0],["\\u0001T","mcm","{\\"pages\\":[{\\"content\\":[{\\"text\\":\\"阿爾法\\",\\"x\\":\\"1\\"},{'
            '\\"text\\":[\\"keep\\"]},{\\"options\\":[\\"選項甲\\",{\\"text\\":\\"KeepObj\\"}]}]}]}",0],["\\u0001T","mcm","{\\"pages\\":[{\\"content\\":'
            '[{\\"x\\":1,\\"text\\":\\"阿爾法\\"},{\\"text\\":[\\"keep\\"]},{\\"options\\":[\\"選項甲\\",{\\"text\\":\\"KeepObj\\"}]}]}]}",0],["\\u0001T","'
            'mcm","{\\"pages\\":[{\\"content\\":[{\\"text\\":\\"阿爾法\\",\\"x\\":1},{\\"text\\":[\\"한글\\"]},{\\"options\\":[\\"選項甲\\",{\\"text\\":\\"Ke'
            'epObj\\"}]}]}]}",1],["\\u0001T","mcm","{\\"pages\\":[{\\"content\\":[{\\"text\\":\\"阿爾法\\",\\"x\\":1},{\\"text\\":[\\"keep\\"]},{\\"opti'
            'ons\\":[\\"選項甲\\",{\\"text\\":\\"한글\\"}]}]}]}",1],["\\u0001T","theme","{\\"displayname\\":\\"貝塔\\",\\"flag\\":true,\\"flag\\":false,\\"d'
            'escription\\":[\\"KeepList\\"]}",0],["\\u0001T","theme","{\\"displayname\\":\\"貝塔\\",\\"flag\\":true,\\"description\\":[\\"KeepList\\"],'
            '\\"evil\\":\\"한글\\"}",1],["\\u0001T","theme","{\\"displayname\\":\\"貝塔\\",\\"flag\\":true,\\"description\\":[\\"한글\\"]}",1],["\\u0001T",'
            '"tween","{\\"menuName\\":\\"伽瑪\\",\\"nested\\":{\\"language\\":\\"ko\\"}}",0],["\\u0001T","cs","{\\"language\\":\\"繁體中文\\",\\"language\\'
            '":\\"繁體中文\\",\\"locale\\":\\"zh_TW\\",\\"k\\":\\"德爾塔\\"}",0]]'):
            for k, rel in j_rels.items():
                put(fill_dir / rel, payload.encode() if k == slot else j_good[k])
            _0((st := self.vfw()), 'UNVERIFIED_FILL_OVERRIDE', msg=(slot, payload))
            if min_ko:
                at(sub2(st, 'counts', 'korean_left') >= min_ko, (slot, payload))
        for k, rel in j_rels.items():
            put(fill_dir / rel, j_good[k])
        put((orphan_theme := (fill_dir / 'SKSE/Plugins/CommunityShaders/Themes/orphan32.json')), b'{"x":"\xed\x95\x9c\xea\xb8\x80","x":"ok"}')
        _0(self.vfw(), korean_left=1)
        orphan_theme.unlink()
        put((cs_en_tamper := (fill_dir / 'SKSE/Plugins/CommunityShaders/Translations/en.json')),
            b'{"language":"English","locale":"en_US","k":"\xe5\xbe\xb7\xe7\x88\xbe\xe5\xa1\x94"}')
        _0(self.vfw(), 'UNVERIFIED_FILL_OVERRIDE')
        cs_en_tamper.unlink()
        _1()
        self.m1('Vmad32', 'Vmad32.esp', _p1('QUST', 2048, [_ed('TH0'), sub('VMAD', (v4_ok := vmad(mod_name='$500 Gold', pages=('General',), version=4)))]))
        at(not (rt_v4 := _rpt(self.mo2 / 'mods/Vmad32/Vmad32.esp', all_groups=True))['bad_groups']
            and [b'$500 Gold'] == [t[5] for t in rt_v4['texts'] if t[3:5] == ('VMAD', 0)])
        _s0(['Vmad32'], ['Vmad32.esp'])
        res_v32 = _t0((d_vm := {'$500 Gold': '500 金幣'}), 'r32_vmad4', mods=['Vmad32'], plugins=['Vmad32.esp'])
        _s1(d_vm)
        at(self.vfw()['ok'])
        _t1((fill_vm := _pfn(sub2(res_v32, 'files', 0))), _plg('[[["G","QUST",[["QUST",2048,[["E","TH0"]]]]]],{"masters":["Vmad32.esp"]}]'))
        _s0([FM, 'Vmad32'], ['Vmad32.esp', fill_vm])
        _0(self.vfw(), 'UNVERIFIED_FILL_OVERRIDE')
        two_scripts_trunc = b'\x05\x00\x02\x00\x02\x00' + wstr('S1') + b'\x00\x00\x00' + wstr('S2')
        md((bad_dir := (self.base / 'vmad32_bad')))
        for idx_b, raw_vm in enumerate((vmad(version=3), v4_ok[:10], two_scripts_trunc)):
            (pb := (bad_dir / f'b{idx_b}.esp')).write_bytes(_p1('QUST', 2048, [_ed('B0'), sub('VMAD', raw_vm)]))
            at(_rpt(pb, all_groups=True)['bad_groups'], idx_b)
        at(_f24(b'SHelloMsg', b'Yes/No/Cancel\x00', False) and _f24(b'sMsg', b'On\\Off\x00', False))
        for asset in (b'Meshes/actors/a.nif\x00', b'hud.swf\x00', b'C:\\Users\\a.txt\x00'):
            af(_f24(b'sPath', asset, False), asset)
        md((gm_dir := (self.base / 'gm32')))
        for fn, subs in (('g_nodata.esp', [_ed('sEmpty')]), ('g_fspeed.esp', [_ed('fSpeed'), _sz('DATA', 'NotS')]),
            ('g_intl.esp', [sub('EDID', b'sgfwlive\x00'), _sz('DATA', 'Live')])):
            (pg := (gm_dir / fn)).write_bytes(_p1('GMST', 2048, subs))
            at(_rpt(pg, all_groups=True)['bad_groups'], fn)
        _1()
        _t2('SubCnt32', {'W32.esp': _plg('[[["G","WEAP",[["WEAP",2048,[["E","W0"],["F","Iron Sword"]]]]]],{}]'),
            'Dial32.esp': _plg('[[["G","DIAL",[["DIAL",2048,[["E","D0"],["F","Topic"]]],["G","\\u0001B\\u0000\\b\\u0000\\u0000",[["INFO",2049,[["E","I0"],["Z","NAM1","H'
            'ello"],["Z","NAM1","Goodbye"]]]],7]]]],{}]')}, ['W32.esp', 'Dial32.esp'])
        res_sub = _t0((d_sub := _jl('{"Iron Sword":"鐵劍","Topic":"主題","Hello":"你好","Goodbye":"再見"}')), 'r32_sub', mods=['SubCnt32'],
            plugins=['W32.esp', 'Dial32.esp'])
        _s1(d_sub)
        at(self.vfw()['ok'])
        f_w = next((_pfn(f) for f in res_sub['files'] if f['source'] == 'W32.esp'))
        f_d = next((_pfn(f) for f in res_sub['files'] if f['source'] == 'Dial32.esp'))
        _t1(f_w, _plg('[[["G","WEAP",[["WEAP",2048,[["E","W0"],["F","鐵劍"],["FULL","\\u0001B\\u0000"]]]]]],{"masters":["W32.esp"]}]'))
        _s0([FM, 'SubCnt32'], ['W32.esp', 'Dial32.esp', f_w])
        _0(self.vfw(), 'UNVERIFIED_FILL_OVERRIDE')
        _1()
        _s1(d_sub)
        _t1(f_d,
            _plg('[[["G","DIAL",[["DIAL",2048,[["E","D0"],["F","主題"]]],["G","\\u0001B\\u0000\\b\\u0000\\u0000",[["INFO",2049,[["E","I0"],["Z","NAM1","你好"]'
            ',["Z","NAM1","再見"],["NAM1","\\u0001B\\u0000"]]]],7]]]],{"masters":["Dial32.esp"]}]'))
        _s0([FM, 'SubCnt32'], ['W32.esp', 'Dial32.esp', f_d])
        _0(self.vfw(), 'UNVERIFIED_FILL_OVERRIDE')
        _1()
        self.m1('BsaBase32', 'BsaBase32.esp', _plg('[[["G","WEAP",[["WEAP",2048,[["E","BB"],["F","鐵劍"]]]]]],{}]'))
        _t1('ModOps - CHT Fill.bsa', bsa_file({'scripts/evil.pex': mk_pex(['evil', '한글 해킹']), 'scripts/sub/evil.pex': mk_pex(['subevil', '한글'])}))
        _s0([FM, 'BsaBase32'], ['BsaBase32.esp'])
        put(self.pf('Skyrim.ini'), '[General]\nsLanguage=ENGLISH\n[Archive]\nsResourceArchiveList=ModOps - CHT Fill.bsa\n')
        _0(self.vfw(), 'UNVERIFIED_FILL_OVERRIDE', korean_left=2)
        _t1('ModOps - CHT Fill.bsa', bsa_file({'meshes/dummy.nif': b'NIF'}))
        _0(self.vfw(), 'UNVERIFIED_FILL_OVERRIDE')
        _1()
        put(self.pf('Skyrim.ini'), '[General]\nsLanguage=ENGLISH\n')
        _t1('Scripts/evil.pex', mk_pex(['evil', '한글 해킹']))
        _s0([FM, 'BsaBase32'], ['BsaBase32.esp'])
        _0(self.vfw(scan=self._scan()), 'UNVERIFIED_FILL_OVERRIDE', korean_left=1)
        _1()
        _t2('DupTx32', {'Interface/Translations/DupTx32_english.txt': '\ufeff$K\t已翻譯\r\n\ufeff$K\tUntranslated Tail\r\n'.encode('utf-16-le')}, [])
        at('Untranslated Tail' in plks((sc_dtx := self._scan()).gaps, 'text')
            and [_jt('["interface/translations/duptx32_english.txt","DupTx32",["已翻譯","Untranslated Tail"]]')] == list(mt._original_fill_txt_sources(sc_dtx)))
        res_dtx = _t0({'Untranslated Tail': '未翻譯尾端'}, 'r32_dtx')
        ae(_bx('[["\\u0001T","$k","已翻譯"],["\\u0001T","$k","未翻譯尾端"]]'),
            tr._translation_txt_pairs(next((rbytes(r['path']) for r in res_dtx['resource_files'] if r['relative'].casefold() == 'interface/translations/duptx32_english.txt'))))
        self.install(res_dtx, ['DupTx32'], [])
        _s1({'Untranslated Tail': '未翻譯尾端'})
        at(self.vfw()['ok'])
        ot_out, _ = tr.owner_term_txt(b'\xff\xfe' + '$K\tDaedra Lord\r\n$K\tHuman Lord\r\n'.encode('utf-16-le'),
            b'\xff\xfe$\x00K\x00\t\x00T\x9b\xcfe\x18\x98;N\r\x00\n\x00$\x00K\x00\t\x00T\x9b\xcfes^\x11l\r\x00\n\x00')
        ae(_bx('[["\\u0001T","$k","魔神領主"],["\\u0001T","$k","魔族平民"]]'), tr._translation_txt_pairs(ot_out))
        for raw_p, exp_p in _bx('["\\u0001T",["\\u0001T","\\u0001BROCK ´N ROLL","ROCK \'N ROLL"],["\\u0001T","\\u0001BO´Neill","O\'Neill"],["\\u0001T","\\u0001B´Tis time'
            '","\'Tis time"],["\\u0001T","\\u0001B´Cause of it","\'Cause of it"],["\\u0001T","\\u0001BAlik´r","Alik\'r"],["\\u0001T","\\u0001BRock´n´'
            'Roll","Rock\'n\'Roll"],["\\u0001T","\\u0001BROCK´N´ROLL","ROCK\'N\'ROLL"]]'):
            ae(exp_p, _dec(raw_p), raw_p)
            af(_ru(raw_p, exp_p), raw_p)
        at((_f19('100% HUD') and _f19('100°C')) and (not _f19('한글')))
        _1()
        self.mod('WrldBase32', {'WrldBase32.esm': _plg('[[["G","WRLD",[["WRLD",2048,[["E","W0"],["F","WorldBase"]]]]]],{}]'),
            'Inl100Base.esp': _plg('[[["G","WEAP",[["WEAP",2048,[["E","W1"],["F","100%"]]]]]],{}]')})
        self.m1('WrldChild32', 'Child32.esp',
            _plg('[[["G","WRLD",[["WRLD",2048,[["E","W0"],["F","WorldStub"]]],["G","\\u0001B\\u0000\\b\\u0000\\u0000",[["CELL",16779265,[["E","C1"],["F","'
            'Tavern"]]]],1]]]],{"masters":["WrldBase32.esm"]}]'))
        self.mod('WrldWin32',
            {'WrldWin32.esp': _plg('[[["G","WRLD",[["WRLD",2048,[["E","W0"],["F",1]]]]]],{"masters":["WrldBase32.esm"],"localized":true}]'),
            'Strings/WrldWin32_english.strings': _sf([(1, '100%')]),
            'Inl100Bad.esp': _plg('[[["G","WEAP",[["WEAP",2048,[["E","W1"],["FULL","\\u0001B100%ä¸\\u0000"]]]]]],{"masters":["Inl100Base.esp"]}]')})
        _s0(_jl('["WrldWin32","WrldChild32","WrldBase32"]'),
            (plgs32 := _jl('["WrldBase32.esm","Inl100Base.esp","Inl100Bad.esp","Child32.esp","WrldWin32.esp"]')))
        sc_w32 = self._scan()
        _eq(2, ('100% ààà', '100%'), (f_w32 := tr._fill_one(next((p for p in sc_w32.parsed if p['name'] == 'Child32.esp')),
            [(0, next((g for g in sc_w32.gaps if g['plugin'] == 'Child32.esp' and g['record'] == 'CELL')), '酒館')], sc_w32.record_winners,
            load_order=sc_w32.load_order, localized_lookup=lambda *a: (b'100% \xc3\xa0\xc3\xa0\xc3\xa0', 'STRINGS'),
            repair_lookup=lambda *a: '100%'))['records'], sub2(f_w32, 'validated_targets', _jt('["wrldbase32.esm",2048,"FULL",0]')))
        res_w32 = _t0({'Tavern': '酒館'}, 'r32_inl100', mods=_jl('["WrldWin32","WrldChild32","WrldBase32"]'), plugins=plgs32)
        _s1({'Tavern': '酒館'})
        at(self.vfw()['ok'])

    def test_round33_r32_adversarial_regressions(self):
        _t1 = self.fill
        _t0 = self.final
        import struct, time
        t0 = _pt()
        _ = _dec(b'a\xb4n\xb4a' * 5000 + b'\x80')
        at(_pt() - t0 < 0.2)
        for blob in (b'a\xb4n\xb4a' * 5000 + b'\x81', b'ROCK\xb4N\xb4ROLL ' * 5000 + b'\x81', b'Rock \xb4n\xb4 Roll ' * 5000 + b'\x81'):
            t0 = _pt()
            out = _dec(blob)
            at(_pt() - t0 < 0.2 and '�' in out)
        for raw, exp in _bx('["\\u0001T",["\\u0001T","\\u0001B\\"´Tis fine","\\"\'Tis fine"],["\\u0001T","\\u0001Bthe guards´ shields","the guards\' shields"],["\\u0'
            '001T","\\u0001BRock ´n´ Roll","Rock \'n\' Roll"],["\\u0001T","\\u0001BMa´dran","Ma\'dran"],["\\u0001T","\\u0001Bthe knights´ honor","the'
            ' knights\' honor"],["\\u0001T","\\u0001BDON´T","DON\'T"],["\\u0001T","\\u0001BDLC ´N","DLC 就"],["\\u0001T","\\u0001BDLC ´d","DLC 悲"]]'):
            self._ok_raw(exp, raw)
        for bad in (b'\xe6\xad\xa4\xe5\xb7\xa5\xe4\xbd\x9c'[:-1], b'\xe6\xad\xa4\xe5\xb7\xa5\xe4\xbd\x9c'[:-1] + b'!', b'Test \xe9\xad '):
            at(_f16(bad), bad)
        for ok_b, exp in _bx('["\\u0001T",["\\u0001T","\\u0001BTouché","Touché"],["\\u0001T","\\u0001BCafé","Café"],["\\u0001T","\\u0001BFuß","Fuß"],["\\u0001T","\\u0'
            '001BCafé\x94","Café\\""]]'):
            af(_f16(ok_b), ok_b)
            af('�' in _dec(ok_b), ok_b)
            ae(exp, _dec(ok_b), ok_b)
        (_0 := self._drop_fill)()
        self.solo('Trunc33',
            {'Trunc33.esp': _plg('[[["G","WEAP",[["WEAP",2048,[["E","T0"],["FULL","\\u0001Bæ\xad¤å·¥ä½\\u0000"]]],["WEAP",2049,[["E","T1"],["FULL","\\u0001Bæ¸¬è©!\\u0000"'
            ']]]]]],{}]')}, ['Trunc33.esp'])
        ae(0, sub2(self._scan().report, 'overall', 'CHT'))
        at(False == (fin_t := _t0())['ok'] and sub2(fin_t, 'counts', 'mojibake_left') >= 2)
        _0()
        self.solo('Multi33',
            {'Multi33.esp': _plg('[[["G","FACT",[["FACT",2048,[["E","F0"],["Z","MNAM","Soldier"],["Z","MNAM","Officer"],["Z","FNAM","Dame"],["Z","FNAM","Lady"]]]]],["G","'
            'BPTD",[["BPTD",2049,[["E","B0"],["Z","BPTN","Head"],["Z","BPTN","Torso"]]]]]],{}]'), 'LocEmpty33.esp': _plg('[[["G","WEAP",[["WEAP",2050,[["E","LE0"],["FULL","\\u0001B\\u0000\\u0000\\u0000\\u0000"]]],["WEAP",2051,[["E","LE1"],["FULL","\\u0001B\\u0001\\u0000\\u0000\\u0000"]]]]]],{"localized":true}]'), 'Strings/LocEmpty33_english.strings': _sf([(1, 'Shield')])}, ['Multi33.esp', 'LocEmpty33.esp'])
        res3 = _t1((d3 := _jl('{"Soldier":"士兵","Officer":"軍官","Dame":"女士","Lady":"夫人","Head":"頭部","Torso":"軀幹","Shield":"盾牌"}')), 'r33_multi')
        m_txt = next((_ftx(f) for f in res3['files'] if f['source'] == 'Multi33.esp'))
        _eq('盾牌', {_jt('["FACT",2048,"MNAM",0]'): '士兵', _jt('["FACT",2048,"MNAM",1]'): '軍官', _jt('["FACT",2048,"FNAM",0]'): '女士',
            _jt('["FACT",2048,"FNAM",1]'): '夫人', _jt('["BPTD",2049,"BPTN",0]'): '頭部', _jt('["BPTD",2049,"BPTN",1]'): '軀幹'},
            _dec(_f7(next((rbytes(r['path']) for r in res3['resource_files'] if r['relative'].casefold().endswith('locempty33_english.strings'))),
            'strings')[1]), m_txt)
        self.learn(d3)
        self.install(res3, ['Multi33'], ['Multi33.esp', 'LocEmpty33.esp'])
        self._ok_fin(True)
        self.lp().unlink(missing_ok=True)

        def mk_vmad(scripts):
            wstr = lambda s: _pk('<H', len((b := s.encode()))) + b
            out = bytearray(_pk('<HHH', 5, 2, len(scripts)))
            for sname, props in scripts:
                out += wstr(sname) + b'\x00' + _pk('<H', len(props))
                for pname, val in props:
                    if isinstance(val, list):
                        out += wstr(pname) + b'\x0c\x01' + _pk('<I', len(val)) + b''.join((wstr(x) for x in val))
                    else:
                        out += wstr(pname) + b'\x02\x01' + wstr(val)
            return bytes(out)
        self.m1('Up33', 'Up33.esp', plugin_bytes([group('WEAP', _ref('WEAP', 2048, 'W0', 'Iron Sword')),
            group('QUST',
            record('QUST', 2049,
            [_ed('Q0'), sub('VMAD', mk_vmad(_bx('[["\\u0001T","QScript",[["\\u0001T","ModName","My Quest"],["\\u0001T","Pages",["總覽","設定"]]]]]')))]))]))
        self.learn(_jl('{"Iron Sword":"鐵劍","My Quest":"我的任務"}'))
        for rogue_name in ('Rogue.esp', 'ModOps - CHT Fill.esl'):
            _0()
            self.fm1(rogue_name, _plg('[[["G","WEAP",[["WEAP",2048,[["E","W0"],["F","鐵劍"]]]]]],{"masters":["Up33.esp"]}]'))
            self.assert_refused(_t0([FM, 'Up33'], ['Up33.esp', rogue_name]), 'UNVERIFIED_FILL_OVERRIDE', msg=rogue_name)
        for bad_vmad, need_kr in ((mk_vmad(_bx('[["\\u0001T","QScript",[["\\u0001T","ModName","我的任務"],["\\u0001T","Pages",["總覽","設定"]],["\\u0001T","sExtra","入侵"]]]]')),
            False), (mk_vmad([]), False), (mk_vmad(_bx('[["\\u0001T","QScript",[["\\u0001T","ModName","我的任務"],["\\u0001T","Pages",["한글","設定"]]]]]')),
            True)):
            _0()
            self.fm1('ModOps - CHT Fill - Up33.esp', plugin_bytes([group('WEAP', _ref('WEAP', 2048, 'W0', '鐵劍')),
                group('QUST', record('QUST', 2049, [_ed('Q0'), sub('VMAD', bad_vmad)]))], masters=['Up33.esp']))
            af((fin_v := _t0([FM, 'Up33'], ['Up33.esp', 'ModOps - CHT Fill - Up33.esp']))['ok'])
            if need_kr:
                at(sub2(fin_v, 'counts', 'korean_left') >= 1)
        _0()
        self.profile(['Up33'], ['Up33.esp'])
        res_v_ok = _t1(_jl('{"Iron Sword":"鐵劍","My Quest":"我的任務"}'), 'r33_vmad_ok', mods=['Up33'], plugins=['Up33.esp'])
        self._ok_fin(True)
        _0()
        self._drop_ow()
        self.mod('Ui33',
            mk('SKSE/Plugins/journeyman.ini MCM/Config/Ui33/config.json SKSE/Plugins/CommunityShaders/Themes/Wh12.json Interface/Translations/Wh12_engli'
            'sh.txt', b'sTravelPackRemoveMessage=Travel pack removed.\n', b'{"pages": [{"content": [{"text": "Enable Feature"}]}]}', b'{"DisplayName": "$MISSING_KEY_R33", "Name": "$PRESENT_KEY_R33"}', b'\xff\xfe' + '$PRESENT_KEY_R33\tPresented\r\n'.encode('utf-16-le')))
        self.fm({'SKSE/Plugins/journeyman.ini': b'sTravelPackRemoveMessage=Travel pack removed.\n',
            'MCM/Config/Ui33/config.json': b'\xff\xfe' + '{"pages": [{"content": [{"text": "啟用功能"}]}]}'.encode('utf-16-le'),
            'Interface/Translations/Wh12_english.txt': b'\xff\xfe' + b'$\x00P\x00R\x00E\x00S\x00E\x00N\x00T\x00_\x00K\x00E\x00Y\x00_\x00R\x003\x003\x00\t\x00\xf2]HT\xfes\r\x00\n\x00'})
        _v0 = self.mo2 / 'overwrite'
        put(_v0 / tr._CS_EN, b'{"CS_KEY": "CS Bloom"}')
        put(self.fp(tr._CS_ZHTW), b'{"CS_KEY": "\xe5\x81\xbd\xe9\x80\xa0\xe4\xba\xae\xe5\x85\x89"}')
        at(not (fin_u := _t0([FM, 'Ui33'], []))['ok'] and 1 == sub2(fin_u, 'counts', 'raw_keys')
            and ('$MISSING_KEY_R33' in fin_u['raw_key_samples'] and '$PRESENT_KEY_R33' not in fin_u['raw_key_samples'])
            and ('UNVERIFIED_FILL_OVERRIDE' in '\n'.join(fin_u['gate_problems'])))
        self._drop_ow()
        for mod_name, files, ovw in (_bx('["\\u0001T","IsoJ33",{"SKSE/Plugins/journeyman.ini":"\\u0001BsTravelPackRemoveMessage=æ\x97\x85è¡\x8cå\x8c\x85å·²ç§»é\x99¤ã\x80\x82\\n"},null]'), _bx('["\\u0001T","IsoM33",{"MCM/Config/IsoM33/config.json":"\\u0001B{\\"pages\\": [{\\"content\\": [{\\"text\\": \\"å\x95\x9fç\x94¨å\x8a\x9fè'
            '\x83½\\"}]}]}"},null]'), ('IsoC33', {}, (tr._CS_EN, b'{"CS_KEY": "CS Bloom"}', tr._CS_ZHTW, b'{"CS_KEY": "\xe5\x81\xbd\xe9\x80\xa0\xe4\xba\xae\xe5\x85\x89"}'))):
            _0()
            self._drop_ow()
            if files:
                self.mod(mod_name, files)
                self.fm(files)
            if ovw:
                md((_v0 / ovw[0]).parent)
                (_v0 / ovw[0]).write_bytes(ovw[1])
                md(self.fp(ovw[2]).parent)
                self.fp(ovw[2]).write_bytes(ovw[3])
            self.assert_refused(_t0([FM, *([mod_name] if files else ())], []), 'UNVERIFIED_FILL_OVERRIDE', msg=mod_name)
        self._drop_ow()
        ok_2d, leaks_2d = fs._check_fill_json('{"options": [["Keep", "Tamper"]]}', '{"options": [["Keep", "Orig"]]}', lambda k,
            il: k == 'options' if il else False)
        at(not ok_2d and 'Tamper' in leaks_2d)
        _eq((True, []), _jt('[false,["한글"]]'), _jt('[false,["sBad=Changed"]]'), (True, []),
            fs._check_fill_json('{"A": "甲", "A": "乙"}', '{"A": "One", "A": "Two"}', lambda k, il: not il and k == 'A', allow_orig_dups=True),
            fs._check_fill_json('{"k": "한글"}', '{"k": "Broken', lambda *a: False), fs._check_fill_ini('sBad=Changed\n', 'sBad=Orig\n', lambda k,
            il: k == 'sGood'), fs._check_fill_ini('sGood=已譯\n', 'sGood=Orig\n', lambda k, il: k == 'sGood'))
        _0()
        at(_f17('100% HUD') and _f17('100°C'))
        self.solo('Hud33',
            {'Hud33.esp': _plg('[[["G","WEAP",[["WEAP",2048,[["E","H0"],["F","100% HUD"]]],["WEAP",2049,[["E","H1"],["F","100°C"]]]]]],{}]')},
            ['Hud33.esp'])
        res_hud = _t1({}, 'r33_hud', mods=['Hud33'], plugins=['Hud33.esp'])
        self._ok_fin(True)
        _0()
        _eq([('$k1', 'Hello')], (ql_pre := (b'\xff\xfe' + '; comment\r\n\ufeff$qlie_SortRule_Enchanted\t已附魔\r\n'.encode('utf-16-le'))),
            tr._translation_txt_pairs(b'\xff\xfe' + '; no tab comment\r\n\ufeff$K1\tHello\r\n'.encode('utf-16-le')),
            tr.add_missing_translation_keys(ql_pre, 'QuickLootIE_english.txt'))
        self.m1('QLBase33', 'Interface/Translations/QuickLootIE_english.txt', b'\xff\xfe' + '; en header\r\n$K1\tBanish Daedra\r\n'.encode('utf-16-le'))
        self.m1('QLCht33', 'Interface/Translations/QuickLootIE_english.txt', b'\xff\xfe' + '; cht header\r\n$K1\t放逐魔族\r\n'.encode('utf-16-le'))
        self.profile(['QLCht33', 'QLBase33'], [])
        res_ql = _t1({'Enchanted Items': '附魔物品'}, 'r33_ql')
        at('$K1\t放逐魔神' in (ql_txt := Path(next((r['path'] for r in res_ql['resource_files'] if r['relative'].casefold().endswith('quicklootie_english.txt')))).read_text(encoding='utf-16'))
            and '$qlie_SortRule_Enchanted\t附魔物品' in ql_txt)
        self.learn({'Enchanted Items': '附魔物品'})
        self.install(res_ql, ['QLCht33', 'QLBase33'], [])
        self._ok_fin(True)
        self.lp().unlink(missing_ok=True)
        _0()
        self.profile(['QLCht33', 'QLBase33'], [])
        res_ql0 = _t1({}, 'r33_ql0')
        at(('$K1\t放逐魔神' in (ql_txt0 := Path(next((r['path'] for r in res_ql0['resource_files'] if r['relative'].casefold().endswith('quicklootie_english.txt')))).read_text(encoding='utf-16'))
            and '$qlie_SortRule_Enchanted\tEnchanted Items' in ql_txt0)
            and _jt('["interface/translations/quicklootie_english.txt","$k1",0]') in sub2(res_ql0, 'validated_targets', 'translation_txt'))

    def test_round34_r33_adversarial_regressions(self):
        _t3 = self.fm1
        _t2 = self.assert_refused
        _t1 = self.m1
        _t0 = self.fill
        _s0 = self.solo
        import io
        _s0('Space34',
            {'Interface/Translations/Space34_english.txt': (u16 := (lambda s: b'\xff\xfe' + s.encode('utf-16-le')))('$Item List\tItem List\r\n$Sub Menu\tSub Menu\r\n')},
            [])
        res_sp = _t0((d_sp := _jl('{"Item List":"物品清單","Sub Menu":"子選單"}')), 'r34_sp', learn=True)
        ae([], res_sp['rejected_entries'])
        at({_jt('["interface/translations/space34_english.txt","$item list",0]'),
            _jt('["interface/translations/space34_english.txt","$sub menu",0]')} <= set(sub2(res_sp, 'validated_targets', 'translation_txt')))
        self.install(res_sp, ['Space34'], [])
        self._ok_fin(True)
        _s0('SpaceRaw34', {'MCM/Config/SpaceRaw34/config.json': '{"pages":[{"content":[{"text":"$Missing Key"}]}]}'}, [])
        self.ref(raw_keys=1)
        ain('$qlie_SortRule_Enchanted\tEnchanted Items', tr.add_missing_translation_keys(u16('  $qlie_SortRule_Enchanted\tFake\r\n$K1\t一\r\n'),
            'QuickLootIE_english.txt')[2:].decode('utf-16-le'))
        (_0 := self._drop_fill)()
        _t1('BaseTxt34', 'Interface/Translations/BaseTxt34_english.txt', u16('$A\tOne\r\n'))
        self.fm({'Interface/Translations/BaseTxt34_english.txt': u16('$A\t一\r\nExtraRogueLine\r\n'),
            'Interface/Translations/Rogue34_chinese.txt': u16('$X\t한글\r\n')})
        _t2((_1 := self.final)([FM, 'BaseTxt34'], []), 'UNVERIFIED_FILL_OVERRIDE', korean_left=1)
        for raw_b, dec_exp in _bx('["\\u0001T",["\\u0001T","\\u0001BGungnir of Óðinn","Gungnir of Óðinn"],["\\u0001T","\\u0001BÞór","Þór"],["\\u0001T","\\u0001BÁsdís","Ásd'
            'ís"],["\\u0001T","\\u0001BThe Zoë® Inn","The Zoë® Inn"],["\\u0001T","\\u0001BCHÂT","CHÂT"],["\\u0001T","\\u0001BCHÂTEAU","CHÂTEAU"],["\\'
            'u0001T","\\u0001B45°[N]","45°[N]"],["\\u0001T","\\u0001Bthe guards\x92[1]","the guards\'[1]"],["\\u0001T","\\u0001BROCK\x92n\x92ROLL","R'
            'OCK\'n\'ROLL"],["\\u0001T","\\u0001Btwelve o´clock","twelve o\'clock"],["\\u0001T","\\u0001BThe Cap´n","The Cap\'n"],["\\u0001T","\\u000'
            '1Bbos´n","bos\'n"],["\\u0001T","\\u0001Bne´er-do-well","ne\'er-do-well"],["\\u0001T","\\u0001BHors d´oeuvre","Hors d\'oeuvre"],["\\u0001'
            'T","\\u0001B´Til death","\'Til death"],["\\u0001T","\\u0001BO´NEILL","O\'NEILL"],["\\u0001T","\\u0001BThe Ætherius Stone","The Ætherius '
            'Stone"]]'):
            ae((dec_exp, False, False, False), ((dec := _dec(raw_b)), _ru(raw_b, dec), _f11(dec), _f16(raw_b)), raw_b)
        for gbk_txt in _jl('["道路","丝绸之路","事发","仿佛","下摆","下表","一面倒","阿娅","这个mod","中mod"]'):
            ae((gbk_txt, False, False), (_dec((gb := gbk_txt.encode('gbk'))), _f16(gb), _ru(gb, gbk_txt)), gbk_txt)
        for trunc in (b'\xe9\x90\xb5\xe5\x8a\x8d'[:5] + b'!', b'\xe8\xa1\xb0\xe5\xbc\xb1\xe8\xa1\x93'[:5] + b' ', b'\xc2\xb7\xe9\x90\xb5'[:-1]):
            at(_f16(trunc), trunc)
        at(not _f16(b'\xc5K\xbcC') and _f16(b'\xe9\x90\xb5\xc9\x90\xe5\xbc'))
        for kept in _jl('["100% HUD","100°C","-10°C","37.5°C","100 °C","+5%","50% FPS","CBBE 3BA","RTX 4090","T-51","DX11"]'):
            at(_f17(kept) is not None, kept)
        for trans in _jl('["100% FREE","100% CRIT","100% DEAD","100% HEAL","100% BURN","100% SAFE","100% FAST","100% GOOD","0% CRIT","F%CK","X°Y"]'):
            at(_f17(trans) is None, trans)
        _s0('ChsTrunc34', {'ChsTrunc34.esp': _plg('[[["G","WEAP",[["WEAP",2048,[["E","W0"],["FULL","\\u0001Bæµ\x8bè¯!\\u0000"]]]]]],{}]')},
            ['ChsTrunc34.esp'])
        at(len((sc_t := self._scan()).heal_gaps) >= 1 and sub2(sc_t.heal_gaps, 0, 'corrupted_source') and (sub2(sc_t.heal_gaps, 0, 'class') == 'OTHER'))
        tail_ok = b'\x02\x00ORIG-TAIL\x00\x01'
        tail_kr = b'\x02\x00' + _pk('<H', len((kr_b := b'\xed\x95\x9c\xea\xb8\x80'))) + kr_b
        self.mod('Vm34', {'Vm34.esp': plugin_bytes([group('QUST', record('QUST', 2048, [_ed('Q0'), _fu(0), sub('VMAD', vmad('Quest VMAD', tail=tail_ok))])),
            group('CELL', record('CELL', 2064, [_ed('C0')]) + group(b'\x10\x08\x00\x00',
            record('ACHR', 2065, [_ed('A0'), sub('VMAD', vmad('Actor VMAD', tail=tail_ok))]), 8)),
            group('WEAP', record('WEAP', 2080, [_ed('W0'), sub('DATA', b'\x01\x00\x00\x00'), _fu(1)]))], localized=True),
            'Strings/Vm34_english.strings': _sf([(1, 'Steel Blade')])})
        at((parsed_v34 := _rpt(self.mo2 / 'mods/Vm34/Vm34.esp', all_groups=True)).get('nontext_digests')
            and (parsed_v34['bad_groups'] and ('vm34.esp', 2065) in parsed_v34['vmad_payloads'] and (('vm34.esp', 2065) in parsed_v34['vmad_digests']))
            and any((t[2] == 'QUST' and t[3] == 'VMAD' for t in parsed_v34['texts'])))
        _0()
        _s0('LocZero34', {'LocZero34.esp': _plg('[[["G","RACE",[["RACE",2048,[["E","R0"],["F",0],["Z","DESC","Ancient Race"]]]]]],{"localized":true}]')},
            ['LocZero34.esp'])
        tes4_lz = vfs.read_tes4(io.BytesIO((raw_lz := rbytes(sub2(_t0({'Ancient Race': '古老種族'}, 'r34_lz', learn=True), 'files', 0)['path']))), len(raw_lz))
        subs_lz = {}
        for pos, _k, _fl, _fid, end, _ in vfs.iter_records(io.BytesIO(raw_lz), len(raw_lz), tes4_lz['start']):
            for stag, spay in vfs.iter_subrecords(raw_lz[pos + 24:end]):
                subs_lz[stag] = spay
        _eq(b'\x00', b'\xe5\x8f\xa4\xe8\x80\x81\xe7\xa8\xae\xe6\x97\x8f\x00', subs_lz.get(b'FULL'), subs_lz.get(b'DESC'))
        _0()
        _s0('VmRaw34', {'VmRaw34.esp': plugin_bytes([group('QUST', record('QUST', 2048,
            [_ed('Q0'), _fu('Raw Quest'), sub('VMAD', vmad('My Mod', tail=tail_ok))])),
            group('WEAP', record('WEAP', 2080, [_ed('W0'), sub('DATA', b'\x01\x00\x00\x00'), _fu('Iron Axe')])),
            group('CELL', record('CELL', 2064, [_ed('C0')]) + group(b'\x10\x08\x00\x00', record('ACHR', 2065, [_ed('A0')]), 8))])}, ['VmRaw34.esp'])
        res_vm = _t0(_jl('{"Raw Quest":"原始任務","My Mod":"我的模組","General":"一般","$KEY":"$KEY","Iron Axe":"鐵斧"}'), 'r34_vm', learn=True, mods=['VmRaw34'],
            plugins=['VmRaw34.esp'])
        self._ok_fin(True)
        _t3(_pfn(sub2(res_vm, 'files', 0)), plugin_bytes([group('QUST', record('QUST', 2048,
            [_ed('Q0'), _fu('原始任務'), sub('VMAD', vmad('我的模組', ('一般', '$KEY'), tail=tail_kr))])),
            group('WEAP', record('WEAP', 2080, [_ed('W0'), sub('DATA', b'\x01\x00\x00\x00'), _fu('鐵斧')]))], masters=['VmRaw34.esp']))
        self.ref('UNVERIFIED_FILL_OVERRIDE', korean_left=1)
        _0()
        _t1('ChtW34', 'ChtW34.esp', _plg('[[["G","WEAP",[["WEAP",2080,[["E","W0"],["DATA","\\u0001B\\u0001\\u0000\\u0000\\u0000"],["F","鐵斧"]]]]]],{}]'))
        _t3(FN, _plg('[[["G","WEAP",[["WEAP",2080,[["E","W0"],["DATA","\\u0001B\x99\\u0000\\u0000\\u0000"],["F","鐵斧"]]]]]],{"masters":["ChtW34.esp"]}]'))
        _t2(_1([FM, 'ChtW34'], ['ChtW34.esp', FN]), 'UNVERIFIED_FILL_OVERRIDE')
        _0()
        self.fm({FN: _pg('CELL', record('CELL', 2064, [_ed('C0')]) + group(b'\x10\x08\x00\x00', record('ACHR', 2065, [_ed('A0'), sub('VMAD', vmad('한글'))]),
            8), 'VmRaw34.esp'), 'Strings/Orphan34_english.strings': _sf([(1, 'Untouched')])})
        _t2(_1([FM, 'VmRaw34'], ['VmRaw34.esp', FN]), 'UNVERIFIED_FILL_OVERRIDE', english_left=1, korean_left=1)
        _0()
        self._drop_ow()
        _t1('Cs34', 'SKSE/Plugins/CommunityShaders/translations/en.json', '{"common.a": "Active"}\n')
        md((ow_cs := (self.mo2 / 'overwrite/SKSE/Plugins/CommunityShaders/translations')))
        put(ow_cs / 'zh_TW.json', '{"common.a": "Untranslated", "common.b": "한글", "common.c": "简体"}\n')
        ae(_jt('[false,2,1,1]'), ((fin_ow := _1(['Cs34'], []))['ok'], *gv(fin_ow['counts'], 'english_left korean_left simplified_left')))
        (ow_cs / 'zh_TW.json').unlink()
        self.profile([], [])
        md((ce_p := (self.mo2 / 'overwrite' / tr.CE_TRANSLATION_INI)).parent)
        put(ce_p, 'HeavyArmor = Item List\nCustom1 = 한글\nCustom2 = 简体\n')
        ae(_jt('[false,2,1,1]'), ((fin_ce := _1())['ok'], *gv(fin_ce['counts'], 'english_left korean_left simplified_left')))
        ce_p.unlink()
        md((mu_p := (self.mo2 / 'overwrite' / tr.MCM_UNLOCKED_JSON)).parent)
        put(mu_p, '{"Mod::Key": {"Name": "Item List"}}\n')
        _eq(False, 1, (fin_mu := _1())['ok'], sub2(fin_mu, 'counts', 'english_left'))
        put(ce_p, 'HeavyArmor = Item List\nCustom1 = 한글\nCustom2 = 简体\n')
        self.profile(['Space34'], [])
        res_ow = _t0(d_sp, 'r34_ow')
        ae([], [r['relative'] for r in res_ow['resource_files'] if 'compareequipment' in r['relative'].lower() or 'mcm-unlocked' in r['relative'].lower()])
        self._drop_ow()
        at(_f25(b'What\x92s that??', "What's that??") and (not _f25(b'What\x92s \x81??', "What's \x81??")))
        _s0('Q34', {'Q34.esp': _plg('[[["G","WEAP",[["WEAP",2048,[["E","W0"],["FULL","\\u0001BWhat\x92s that??\\u0000"]]]]]],{}]')}, ['Q34.esp'])
        ae([], (res_q := _t0({"What's that??": '那是什麼??'}, 'r34_q', learn=True))['rejected_entries'])
        self.install(res_q, ['Q34'], ['Q34.esp'])
        at((fin_q := _1())['ok'] and fin_q['gate_problems'] == [])
        _0()
        _t1('Ini34', 'SKSE/Plugins/journeyman.ini', b'sMsg=Fast travel disabled.\n')
        _t3('SKSE/Plugins/journeyman.ini', b'sMsg=\xe7\xa6\x81\xe6\xad\xa2\xe5\xbf\xab\xe9\x80\x9f\xe6\x97\x85\xe8\xa1\x8c\xe3\x80\x82 \n')
        self.profile([FM, 'Ini34'], [])
        self._ok_fin(False)
        _0()
        self.profile(['Ini34'], [])
        self.learn((d_ini := {'Fast travel disabled.': '禁止快速旅行。'}))
        self.install(_t0(d_ini, 'r34_ini'), ['Ini34'], [])
        self._ok_fin(True)
        _0()
        _t1('EmptyEsp34', 'EmptyEsp34.esp', _plg('[[["G","WEAP",[["WEAP",2048,[["E","W0"],["F","鐵劍"]]]]]],{}]'))
        _t3('ModOps - CHT Fill - Empty.esp', _plg('[[],{"masters":["EmptyEsp34.esp"]}]'))
        _t2(_1([FM, 'EmptyEsp34'], ['EmptyEsp34.esp', 'ModOps - CHT Fill - Empty.esp']), 'UNVERIFIED_FILL_OVERRIDE')
        _0()
        _t1('McmBase34', 'MCM/Config/McmBase34/config.json', '{"pages":[{"content":[{"text":"Start"}]}]}')
        _t3('MCM/Config/McmBase34/config.json', '{"pages":[]}')
        _t2(_1([FM, 'McmBase34'], []), 'UNVERIFIED_FILL_OVERRIDE')
        _0()
        _s0('McmDup34', {'MCM/Config/McmDup34/config.json': '{"pages":[{"content":[{"text":"Hidden English","text":"鐵劍"}]}]}'}, [])
        self.ref(english_left=1)

    def test_round35_r34_adversarial_regressions(self):
        _t2 = self.fm1
        _t1 = self.assert_refused
        _t0 = self.fill
        _s0 = self.m1
        _s1 = self.final
        u16 = lambda s: b'\xff\xfe' + s.encode('utf-16-le')
        raw_sf = lambda rows: _pk('<II', len(rows), len((db := b''.join((r[1] + b'\x00' for r in rows))))) + b''.join((_pk('<II', r[0],
            sum((len(x[1]) + 1 for x in rows[:i]))) for i, r in enumerate(rows))) + db
        t0 = _pt()
        at(tr._CP1252_PROSE.fullmatch(b'A\xb4n\xb4N\xb4' * 2000 + b'\x81') is None and _pt() - t0 < 0.5
            and (tr._CP1252_PROSE.fullmatch(b'A\xb4n\xb4N\xb4B') is not None))
        for b5 in _jl('["HP和MP","5 套","A 委","HP命MP","5 夏","A 娘"]'):
            ae((b5, True, False), (_dec((rb := b5.encode('cp950'))), tr._is_known_cp950(rb), _ru(rb, b5)), b5)
        put(self.mo2 / 'overwrite/Interface/Translations/Ow35_english.txt', u16('$A\tAlpha\r\n'))
        ain('interface/translations/ow35_english.txt', tr.resource_providers(self.mo2, []))
        (_0 := self.reset)()
        _s0('BaseR35', 'BaseR35.esp', plugin_bytes([]))
        self.fm({'Interface/Translations/Rogue35.txt': u16('$R1\t한글\r\n'), 'Interface/Evil35_japanese.txt': u16('$R2\tあいう\r\n'),
            FN: _plg('[[["G","WEAP",[["WEAP",2048,[["E","W0"],["F","鐵劍"]]]]]],{"masters":["BaseR35.esp"]}]'),
            'ModOps - CHT Fill.bsa': bsa_file({'interface/translations/bsarogue35.txt': u16('$B1\t한글BSA\r\n')})})
        _t1(_s1([FM, 'BaseR35'], ['BaseR35.esp', FN]), 'UNVERIFIED_FILL_OVERRIDE', korean_left=2, japanese_left=1)
        _0()
        (_1 := self.solo)('NlNonFill35',
            {'Interface/Translations/Zws35_english.txt': u16('$K1\t預設設定\u2028한글\r\n$K2\t預設設定\u2028简体\r\n$K3\t預設設定\u2028あいう\r\n$K4\t\u2028Untranslated English sentence\r\n')},
            [])
        self.ref(english_left=1, korean_left=1, japanese_left=1, simplified_left=1)
        _1('NlChs35', {'Interface/Translations/Chs35_english.txt': u16('$K1\t默认配置\x85简体尾巴与한글\r\n')}, [])
        res_nlc = _t0({}, 'r35_nlc', mods=['NlChs35'], plugins=[])
        fin_nlc = _s1()
        at('簡體尾巴與한글' in Path(next((r['path'] for r in res_nlc['resource_files'] if 'chs35' in r['relative'].lower()))).read_text(encoding='utf-16')
            and (not fin_nlc['ok']) and (sub2(fin_nlc, 'counts', 'korean_left') >= 1))
        _0()
        _1('NlEn35', {'Interface/Translations/En35_english.txt': u16('$K1\tWait\x85 what?\r\n')}, [])
        res_nle = _t0({'Wait\x85 what?': '等一下，什麼？'}, 'r35_nle', learn=True, mods=['NlEn35'], plugins=[])
        self._ok_fin(True)
        _t2('Interface/Translations/En35_english.txt', u16('$K1\t你好\u2028\ufeff\r\n'))
        _t1(_s1([FM, 'NlEn35'], []), 'UNVERIFIED_FILL_OVERRIDE')
        _0()
        vmad_f1 = b'\x05\x00\x01\x00\x00\x00'
        _1('Fmt35', {'Fmt35.esp': _p1('QUST', 2048, [_ed('Q0'), _fu('Steel Quest'), sub('VMAD', vmad_f1)])}, ['Fmt35.esp'])
        af(_rpt((fill_p_fmt := self.fp(_pfn(sub2(_t0({'Steel Quest': '鋼鐵任務'}, 'r35_fmt', learn=True, mods=['Fmt35'], plugins=['Fmt35.esp']), 'files', 0)))),
            all_groups=True)['bad_groups'])
        self._ok_fin(True)
        put(fill_p_fmt, _p1('QUST', 2048, [_ed('Q0'), _fu('鋼鐵任務'), sub('VMAD', vmad_f1 + b'\xed\x95\x9c\xea\xb8\x80')], 'Fmt35.esp'))
        self.ref('UNVERIFIED_FILL_OVERRIDE', korean_left=1)
        _0()
        tail_33 = b'\x02\x01\x00!\x00' + (b'\xed\x95\x9c\xea\xb8\x80\xe6\xb8\xac\xe8\xa9\xa6\xe5\x8d\x81\xe4\xb8\x80\xe5\xad\x97' + b'a' * 33)[:33]
        _s0('VmEdge35', 'VmEdge35.esp', plugin_bytes([group('CELL', record('CELL', 2064, [_ed('C0')]) + group(b'\x10\x08\x00\x00',
            record('ACHR', 2065, [_ed('A0'), sub('VMAD', vmad('鐵劍')), sub('VMAD', vmad('鐵盾'))]), 8)),
            group('QUST', _ref('QUST', 2080, 'Q1', 'Tail33') + _ref('QUST', 2081, 'Q2', 'TailNul'))]))
        _t2(FN, plugin_bytes([group('CELL', record('CELL', 2064, [_ed('C0')]) + group(b'\x10\x08\x00\x00',
            record('ACHR', 2065, [_ed('A0'), sub('VMAD', vmad('한글 해킹')), sub('VMAD', vmad('鐵盾'))]), 8)),
            group('QUST', record('QUST', 2080, [_ed('Q1'), _fu('尾巴33'), sub('VMAD', vmad('OK', tail=tail_33))]) + record('QUST', 2081,
            [_ed('Q2'), _fu('尾巴Nul'), sub('VMAD', vmad('OK', tail=b'\x02\x00\x01\x00X\x00\xed\x95\x9c\xea\xb8\x80\xe5\xb0\xbe\x00'))]))],
            masters=['VmEdge35.esp']))
        _t1(_s1([FM, 'VmEdge35'], ['VmEdge35.esp', FN]), 'UNVERIFIED_FILL_OVERRIDE', korean_left=3)
        _0()
        _s0('DialBase35', 'DialBase35.esp',
            _plg('[[["G","DIAL",[["DIAL",2048,[["E","D0"],["F","Topic A"],["DATA","\\u0001B\\u0001\\u0000\\u0000\\u0000"]]],["G","\\u0001B\\u0000\\b\\u000'
            '0\\u0000",[["INFO",2049,[["E","I0"],["Z","NAM1","Reply A"]]]],7]]]],{}]'))
        _s0('Other35', 'Other35.esp', _plg('[[["G","WEAP",[["WEAP",2048,[["E","OW0"],["F","鐵盾"]]]]]],{}]'))
        _s0('Extra35', 'Extra35.esp', _plg('[[["G","WEAP",[["WEAP",2048,[["E","EW0"],["F","鐵劍"]]]]]],{}]'))
        _s0('DialWin35', 'DialWin35.esp',
            _plg('[[["G","DIAL",[["DIAL",16779264,[["E","D0"],["F","Topic A"],["QNAM","\\u0001B\\u0000\\t\\u0000\\u0002"],["DATA","\\u0001B\\u0002\\u0000'
            '\\u0000\\u0000"]]]]]],{"masters":["Other35.esp","DialBase35.esp"]}]'))
        self.profile(_jl('["DialBase35","Other35","Extra35","DialWin35"]'), _jl('["DialBase35.esp","Other35.esp","Extra35.esp","DialWin35.esp"]'))
        res_dl = _t0(_jl('{"Topic A":"話題甲","Reply A":"回覆甲"}'), 'r35_dl', learn=True, mods=_jl('["DialBase35","Other35","Extra35","DialWin35"]'),
            plugins=_jl('["DialBase35.esp","Other35.esp","Extra35.esp","DialWin35.esp"]'))
        self._ok_fin(True)
        for fp in self.fp().glob('*.esp'):
            fp.unlink()
        _t2(FN,
            _plg('[[["G","DIAL",[["DIAL",2048,[["E","D0"],["F","話題甲"],["QNAM","\\u0001B\\u0000\\t\\u0000\\u0002"],["DATA","\\u0001Bc\\u0000\\u0000\\u0000"'
            ']]],["G","\\u0001B\\u0000\\b\\u0000\\u0000",[["INFO",2049,[["E","I0"],["Z","NAM1","回覆甲"]]]],7]]]],{"masters":["Other35.esp","DialBase35.'
            'esp","DialWin35.esp"]}]'))
        _t1(_s1([FM, 'DialBase35', 'Other35', 'Extra35', 'DialWin35'], ['DialBase35.esp', 'Other35.esp', 'Extra35.esp', 'DialWin35.esp', FN]),
            'UNVERIFIED_FILL_OVERRIDE')
        _t2(FN,
            _plg('[[["G","DIAL",[["DIAL",2048,[["E","D0"],["F","話題甲"],["QNAM","\\u0001B\\u0000\\t\\u0000\\u0002"],["DATA","\\u0001B\\u0002\\u0000\\u0000\\'
            'u0000"]]],["G","\\u0001B\\u0000\\b\\u0000\\u0000",[["INFO",2049,[["E","I0"],["Z","NAM1","回覆甲"]]]],7]]]],{"masters":["DialBase35.esp","Ex'
            'tra35.esp","Other35.esp","DialWin35.esp"]}]'))
        self.ref('UNVERIFIED_FILL_OVERRIDE')
        _0()
        ae(_jt('["Talk to Íñigo about the job.",false,"Ask Àvila about the job.","EN",false]'),
            (_dec((b_in := b'Talk to \xcd\xf1igo about the job.')), _ru(b_in, 'Talk to Íñigo about the job.'),
            _dec((b_av := b'Ask \xc0vila about the job.')), tr.classify_source('Ask Àvila about the job.'), _ru(b_av, 'Ask Àvila about the job.')))
        for bad_w in _jl('["Õnne","Ðóri","Àrbol","Íñigo"]'):
            at(_ru((bw := bad_w.encode('cp1252')), _dec(bw)), bad_w)
        for tb in (b'Completionist\xef\xbc', b'\xef\xbc\x88\xe5\x97\x85\xe8\x81\x9e\xe3\x80\x82\xef\xbc\x89'[:2] + b'...', b'Iron Sword\xef\xbc\x9a'[:-1],
            b'\xe3\x81\x82\xe3\x82\x8a\xe3\x81\x8c\xe3\x81\xa8\xe3\x81\x86'[:-1] + b'!'):
            at(_f16(tb) and _ru(tb, _dec(tb)), tb)
        at(_ru(b'\xe7\xb2\xbe\xe9\x9d\x88\xe8\xa1\x80'[:2]))
        _1('Acc35',
            {'Acc35.esp': _plg('[[["G","WEAP",[["WEAP",2048,[["E","W0"],["FULL","\\u0001BTalk to Íñigo about the job.\\u0000"]]],["WEAP",2049,[["E","W1"],["FULL","\\u00'
            '01BÕnne\\u0000"]]],["WEAP",2050,[["E","W2"],["FULL","\\u0001Bç²\\u0000"]]],["WEAP",2051,[["E","W3"],["FULL","\\u0001BHello world, I±¯ be'
            ' going now.\\u0000"]]]]]],{"localized":false}]'), 'LocAcc35.esp': _plg('[[["G","WEAP",[["WEAP",2064,[["E","WL1"],["FULL","\\u0001B\\u0001\\u0000\\u0000\\u0000"]]],["WEAP",2065,[["E","WL2"],["FULL","\\u0001B\\u0002\\u0000\\u0000\\u0000"]]]]]],{"localized":true}]'), 'Strings/LocAcc35_english.strings': raw_sf([(1, b'\xd5nne'), (2, b'\xe7\xb2\xbe\xe9\x9d\x88\xe8\xa1\x80'[:2])])}, ['Acc35.esp', 'LocAcc35.esp'])
        emitted_acc = _ftx(sub2(res_acc, 'files', 0)) if (res_acc := _t0({}, 'r35_acc'))['files'] else {}
        _eq({_jt('["WEAP",2048,"FULL",0]'): 'Talk to Íñigo about the job.'}, 0, emitted_acc, len(res_acc['resource_files']))
        self.install(res_acc, ['Acc35'], ['Acc35.esp', 'LocAcc35.esp'])
        self.assert_blocked(mojibake_left=4, english_left=1)
        at(not _f15('$foo{Untranslated English}') and (_f15('$INFO1{$Medium}') and _f15('$INFO1{2}') and _f15('$INFO1{}')))
        _1('Dol35',
            {'Interface/Translations/Dol35_english.txt': u16('$K1\t$Untranslated English sentence here!\r\n$K2\t$Enable Feature\r\n$K3\t$MissingKey\r\n$foo{}\t甲\r\n'),
            'MCM/Config/Dol35/config.json': '{"pages":[{"content":[{"text":"$foo{Untranslated English}"}]}]}'}, [])
        self.assert_blocked(english_left=3, raw_keys=3)
        for t_none in _jl('["F<br>%CK","100%-CRIT","100% - CRIT","50%-HEAL","10%-20% BUFF","30°C-HOT","30°C - COLD","VIVID","CIVIL","MILD","MIX","DID","DIM","MID",'
            '"LID","MILL","XXX"]'):
            at(_f17(t_none) is None, t_none)
        for t_keep in _jl('["<img src=\'a%20b.dds\'>HUD","HUD%s","II","IV","XII","MCM","T-51","100% HUD","100°C","-10°C"]'):
            at(_f17(t_keep) is not None, t_keep)
        _s0('Cs35', 'SKSE/Plugins/CommunityShaders/translations/en.json', '{"language":"English","locale":"en_US","cs.k":"100%"}\n')
        _t2('SKSE/Plugins/CommunityShaders/Translations/zh_TW.json', '{"language":"繁體中文","locale":"zh_TW","cs.k":"100%"}\n')
        _t1(_s1([FM, 'Cs35'], []), 'UNVERIFIED_FILL_OVERRIDE')
        _0()
        md((ow_cs2 := (self.mo2 / 'overwrite/SKSE/Plugins/CommunityShaders/translations')))
        put(ow_cs2 / 'en.json', '{"language":"English","locale":"en_US","cs.k":"Active"}\n')
        self.learn({'Active': '啟用'})
        _1(FM, {'SKSE/Plugins/CommunityShaders/Translations/zh_TW.json': '{"language":"繁體中文","locale":"zh_TW","cs.k":"啟用"}\n'}, [])
        self.ref('UNVERIFIED_FILL_OVERRIDE')
        _0()
        _1('CeOk35', {'SKSE/Plugins/CompareEquipmentNG_translation.ini': 'HeavyArmor = 重甲\nnotApplicable = N/A\nnormalWrapperEnd = </font>\n'}, [])
        self._ok_fin(True)
        _0()
        _1('QActi35', {'QActi35.esp': _plg('[[["G","ACTI",[["ACTI",2048,[["E","A0"],["F",1],["Z","RNAM","Activate"]]]]]],{"localized":true}]'),
            'Strings/QActi35_english.strings': raw_sf([(1, b'What\x92s that??')])}, ['QActi35.esp'])
        res_qa = _t0(_jl('{"What\'s that??":"那是什麼??","Activate":"啟動"}'), 'r35_qa', learn=True, mods=['QActi35'], plugins=['QActi35.esp'])
        at((fin_qa := _s1())['ok'] and fin_qa['gate_problems'] == [])

    def test_round36_r35_adversarial_regressions(self):
        _t0 = self.fill
        _s0 = self.reset
        u16 = lambda s: b'\xff\xfe' + s.encode('utf-16-le')
        _s0()
        self.m1('OwBase36', 'OwBase36.esp', _plg('[[["G","WEAP",[["WEAP",2048,[["E","W0"],["F","Iron Sword"]]]]]],{}]'))
        md((ow_ce := (self.mo2 / 'overwrite' / tr.CE_TRANSLATION_INI)).parent)
        put(ow_ce, 'HeavyArmor = 重甲\n')
        self.profile(['OwBase36'], ['OwBase36.esp'])
        put(self.pf('loadorder.txt'), 'OwBase36.esp\n')
        self.learn({'Iron Sword': '鐵劍'})
        at(not (gen36 := self._gen())['cached'] and len(gen36['plugins']) == 1)
        _s0()
        d_mod = 'Dialogue History 1.0'
        i_mod = 'ImGui Icons 1.0'
        j_mod = 'Junk It 1.0'
        self.mod(i_mod, {'Interface/ImGuiIcons/Fonts/' + tr._CHT_SKSE_FONT: b'font', 'Interface/ImGuiIcons/Fonts/OFL.txt': b'SIL OPEN FONT LICENSE'})
        self.m1(d_mod, 'Interface/DialogueHistory/fonts.ini',
            b'[ButtonFont]\nsFont = Jost.ttf\n[TitleFont]\nsFont = Jost.ttf\n[LocalHistoryFont]\nsFont = Jost.ttf\n[GlobalHistoryFont]\nsFont = Jost.ttf\n')
        self.mod(j_mod,
            mk('Interface/JunkIt/JunkItOverlay-CJK.ttf Interface/JunkIt/LICENSE.md Interface/JunkIt/OFL.txt Interface/JunkIt/ResourceHanRounded-OFL.txt',
            b'full-cjk', b'JunkItOverlay-CJK.ttf SIL OFL', b'SIL OPEN FONT LICENSE - Quicksand', b'SIL OPEN FONT LICENSE - Resource Han'))
        self.profile([j_mod, d_mod, i_mod], [])
        res_jk = _t0({}, 'r36_jk', mods=[j_mod, d_mod, i_mod], plugins=[])
        _eq(True, [], (fin_jk := self.final())['ok'], fin_jk['gate_problems'])
        put(self.fp('Interface/ImGuiIcons/Fonts/JunkItOverlay-CJK-Quicksand-OFL.txt'), u16('한글\t甲\r\n'))
        self.ref('UNVERIFIED_FILL_OVERRIDE', korean_left=1)
        _s0()
        _f31()
        t0 = _pt()
        at((_1 := _f27)((b_s80 := (b's' * 80000 + b'\x81')), _dec(b_s80)) and _pt() - t0 < 1.5)
        for s16 in _jl('["坤夜奉奇奈宛尚屈居孫宰害徒徑徐恙","5 夜","5 屈","5 害","HP夜MP","Night 夜","夜mod"]'):
            for ch in s16 if s16 == '坤夜奉奇奈宛尚屈居孫宰害徒徑徐恙' else (s16,):
                rb = ch.encode('cp950')
                ae((ch, True, False), (_dec(rb), tr._is_known_cp950(rb), _1(rb, ch)), ch)
        for ch1 in _jl('["杰","几","么","于","欸"]'):
            ae(ch1, _dec(ch1.encode('cp950')), ch1)
        at((_1(b'\xaaN') and _1(b'[ALPHA \xb0\xe6]')) and ('中mod', False) == (_dec((zm := b'\xd6\xd0mod')), _1(zm)))
        (_0 := self.solo)('B5P1',
            {'B5P1.esp': _plg('[[["G","WEAP",[["WEAP",2048,[["E","W0"],["FULL","\\u0001B5 ©]\\u0000"]]],["WEAP",2049,[["E","W1"],["FULL","\\u0001B5 ®`\\u0000"]]],["WEA'
            'P",2050,[["E","W2"],["FULL","\\u0001BNight ©]\\u0000"]]],["WEAP",2051,[["E","W3"],["FULL","\\u0001BIron Sword\\u0000"]]]]]],{}]')}, ['B5P1.esp'])
        ae({_jt('["WEAP",2051,"FULL",0]'): '鐵劍'}, _ftx(sub2((res_b5 := _t0({'Iron Sword': '鐵劍'}, 'r36_b5', learn=True)), 'files', 0)))
        self.install(res_b5, ['B5P1'], ['B5P1.esp'])
        self.assert_clean()
        af(_f15('$INFO1{$Untranslated English sentence}'))
        _0('Brk36', {'Interface/Translations/Brk36_english.txt': u16('$INFO1{}\t甲{}\r\n'),
            'MCM/Config/Brk36/config.json': '{"pages":[{"content":[{"text":"$INFO1{$Untranslated English sentence}"}]}]}'}, [])
        self.assert_blocked(english_left=1)
        _0('BadIni36', {'SKSE/Plugins/po3_Tweaks.ini': b'; \x92\nsMsg = Untranslated\nsKo = \xed\x95\x9c\xea\xb8\x80\n'}, [])
        self.assert_blocked(mojibake_left=1)
        _0('BadTw36', {'Interface/TweenOptions/menu.json': b'{"menuName":"Untranslated \x92","top":"\xed\x95\x9c\xea\xb8\x80"}'}, [])
        self.assert_blocked(mojibake_left=1)
        _0('BadMcm36', {'MCM/Config/BadMcm36/config.json': b'{"pages":[{"content":[{"text":"\xed\x95!"}]}]}'}, [])
        self.assert_blocked(mojibake_left=1)
        for ks_n in _jl('["[Quest Item] +5%","[Untranslated English sentence here] 1","10-20% BUFF","10-20% CRIT","30-40°C HOT","100 CRIT","100 BUFF"]'):
            at(_f17(ks_n) is None, ks_n)
        for ks_y in _jl('["[pagebreak] HUD","100% HUD","T-51","CBBE 3BA","RTX 4090","DX11"]'):
            at(_f17(ks_y) is not None, ks_y)
        for s_ok in _jl('["Ask Àvila about the job.","Ask Ànima about the job.","Ask Ãgua about the job.","Ask Âme about the job.","Ask Äpfel about the job.","As'
            'k Šárka about the job."]'):
            rb = s_ok.encode('cp1252')
            ae((s_ok, False), (_dec(rb), _1(rb, s_ok)), s_ok)
        _0('Av36', {'Av36.esp': _plg('[[["G","WEAP",[["WEAP",2048,[["E","W0"],["FULL","\\u0001BAsk Àvila about the job.\\u0000"]]]]]],{}]')}, ['Av36.esp'])
        res_av = _t0({'Ask Àvila about the job.': '去問問阿維拉關於工作的事。'}, 'r36_av', learn=True, mods=['Av36'], plugins=['Av36.esp'])
        _eq(True, [], (fin_av := self.final())['ok'], fin_av['gate_problems'])
        _s0()
        for bad_w in _jl('["Àvila","Ànima","Ãgua","Áäen","Õnne-Àrbol","Ààen","\\"Àvila\\"","Ãgua!"]'):
            at(_1(bad_w.encode('cp1252')), bad_w)
        for bad_q in _jl('["Õnne??","Ðóri??","Àrbol??","Íñigo??"]'):
            af(_f25((bq := bad_q.encode('cp1252')), _dec(bq)), bad_q)
        for bad_t in (b'\xe7\xa7\xa9\xe5\xba\x8f\xe4\xb9\x8b\xe7\x89\x86'[:2], b'\xe7\xb3\xbb\xe7\xb5\xb1'[:2],
            b'\xe8\xa1\xb0\xe5\xbc\xb1\xe6\xaf\x92\xe8\x97\xa5'[:4], b'\xe8\xa1\xb0\xe5\xbc\xb1\xe6\xaf\x92\xe8\x97\xa5'[:4] + b' Sword', b'SOS\xe7',
            b'\xed\x95\x9c'[:2] + b'!', b'\xed\x95\x9c\xec\x9d\xb4'[:-1] + b'M', b'\xea\xb0\x80'[:2], b'100%\xef\xbe', b'\xc7\xd1\xb1\xdb'):
            at(_1(bad_t), bad_t)
            _0('Tr36', {'Tr36.esp': _p1('WEAP', 2048, [_ed('W0'), sub('FULL', bad_t + b'\x00')])}, ['Tr36.esp'])
            self.install(_t0({}, 'r36_tr'), ['Tr36'], ['Tr36.esp'])
            self.ref(msg=bad_t)
            _s0()
        ae(((bad_dial := record('DIAL', 2048, [_ed('D0'), sub('FULL', b'\xe6\xb5\x8b\xe8\xaf\x95'[:2] + b'!\x00')])), None),
            tr._translate_parent_full(bad_dial, {}))
        _0('Ce36', {'SKSE/Plugins/CompareEquipmentNG_translation.ini': b"HeavyArmor = <font color='#fff'>Heavy</font>\r\nnotApplicable = N/A\r\n"}, [])
        self.install((res_ce := _t0({}, 'r36_ce')), ['Ce36'], [])
        ce_txt = _pfp(sub2(res_ce, 'resource_files', 0)).read_text('utf-8')
        fin_ce36 = self.final()
        at("<font color='#fff'>重甲</font>" in ce_txt and fin_ce36['ok'] and (fin_ce36['gate_problems'] == []))
        _s0()
        cr_ini = b'sA=Hello\rsB=\xed\x95\x9c\xea\xb8\x80\r'
        _0('Cr36', {'SKSE/Plugins/journeyman.ini': cr_ini}, [])
        self.ref(english_left=1, korean_left=1)
        out_cr, chg_cr = _f9(cr_ini, 'SKSE/Plugins/journeyman.ini', {'Hello': '哈囉'})
        at('sA=哈囉\r' in out_cr.decode() and chg_cr == {'Hello': '哈囉'})
        _s0()
        m253 = [f'M{i}.esm' for i in range(253)]
        put((d254_p := (self.base / 'Fill254.esp')), _pg('DIAL', record('DIAL', 4244637696,
            [_ed('D0'), _fu('甲'), sub('QNAM', b'\x00\t\x00\xfd'), sub('DATA', b'\x01\x00\x00\x00')]), [*m253, 'Src254.esp']))
        put((s254_p := (self.base / 'Src254.esp')), _pg('DIAL', record('DIAL', 4244637696,
            [_ed('D0'), _fu('A'), sub('QNAM', b'\x00\t\x00\xfd'), sub('DATA', b'\x01\x00\x00\x00')]), m253))
        at(fs._parent_nontext_ok({'name': 'Fill254.esp', 'path': d254_p, 'record': {'rtypes': {('src254.esp', 2048): 'DIAL'}}},
            {'name': 'Src254.esp', 'path': s254_p}, ('src254.esp', 2048), {}))

    def test_round37_r36_adversarial_regressions(self):
        _t1 = self.fill
        _t0 = self.solo
        _0 = _f27
        u16 = lambda s: b'\xff\xfe' + s.encode('utf-16-le')
        self.reset()
        for s in (ambig1 := _jt('["郭","曹","楓","暑","勘","5 郭","Quest: 曹"]')):
            ae((s, True), (_dec((b := s.encode('cp950'))), _0(b, s)), s)
        for s in (tw2 := ('繫結', '蹦極')):
            ae((s, True, False), (_dec((b := s.encode('cp950'))), tr._is_known_cp950(b), _0(b, s)), s)
        _t0('B5Gbk37', {'B5Gbk37.esp': _pg('WEAP', b''.join((record('WEAP', 2048 + i, [_ed(f'W{i}'), sub('FULL', s.encode('cp950') + b'\x00')]) for i,
            s in enumerate((*ambig1, *tw2)))))}, ['B5Gbk37.esp'])
        ae([], (res_p1 := _t1({}, 'r37_p1'))['files'])
        at(not (fin_p1 := self.final())['ok'] and sub2(fin_p1, 'counts', 'mojibake_left') >= len(ambig1)
            and (sub2(fin_p1, 'counts', 'simplified_left') == 0))
        self.reset()
        at(_0((b_cc := b'\xb1\xe4\xbe\xde')))
        _t0('B5Cc37', {'B5Cc37.esp': _p1('WEAP', 2048, [_ed('C0'), sub('FULL', b_cc + b'\x00')])}, ['B5Cc37.esp'])
        ae([], (res_cc := _t1({}, 'r37_cc'))['files'])
        self.assert_blocked(mojibake_left=1)
        _t0('TwOk37',
            {'TwOk37.esp': _plg('[[["G","WEAP",[["WEAP",2048,[["E","T0"],["FULL","\\u0001BÃ´µ²\\u0000"]]],["WEAP",2049,[["E","T1"],["FULL","\\u0001BÂÛ·¥\\u0000"]]]]]],{}'
            ']')}, ['TwOk37.esp'])
        ae([], (res_tw := _t1({}, 'r37_tw'))['files'])
        self.install(res_tw, ['TwOk37'], ['TwOk37.esp'])
        self.assert_clean()
        for w in (a8_pairs := _jt('["事例","依依","依例","佳例","使事","供佳"]')):
            ae((w, False, False), (_dec((b := w.encode('cp950'))), _f18(b), _0(b, w)), w)
        self.raw_weapons('A8Pair37', [w.encode('cp950') for w in a8_pairs])
        ae([], (res_a8 := _t1({}, 'r37_a8'))['files'])
        self.install(res_a8, ['A8Pair37'], ['A8Pair37.esp'])
        self.assert_clean()
        for ru in _jl('["ЁМАЁ","ЁКАЛ","ДАЁТ","АЛЁН"]'):
            ae((ru, True, True), (_dec((b := ru.encode('cp1251'))), _f18(b), _0(b, ru)), ru)
        for ru in _jl('["Ёлка","Всё","Дракон","ЁЛКА","ВОИН","ВСЕГДА ДАЁТ"]'):
            ae((ru, True, False), (_dec((b := ru.encode('cp1251'))), _f18(b), _0(b, ru)), ru)
        at(fs._KEY.match('$INFO1{$Untranslated English sentence}') is None and fs._KEY.match('$INFO1{$Medium}') is not None)
        _t0('BadMcmKey37', {'Interface/Translations/BadMcmKey37_english.txt': u16('$K1\t甲\r\n'),
            'MCM/Config/BadMcmKey37/config.json': b'{"id":"\x92","pages":[{"content":[{"text":"$K1"}]}]}'}, [])
        self.assert_blocked(mojibake_left=1)
        _t0('BadIniKey37', {'Interface/Translations/BadIniKey37_english.txt': u16('$K1\t甲\r\n'), 'SKSE/Plugins/po3_Tweaks.ini': b'; \x92\nsMsg = $K1\n'},
            [])
        self.assert_blocked(mojibake_left=1)
        at((_0(b'\xe7M') and _0(b'LOD \xe7M')) and ('欸', True) == (_dec((b_ei := b'\xd5\xd9')), _0(b_ei)))
        _t0('E7M37', {'E7M37.esp': _plg('[[["G","WEAP",[["WEAP",2048,[["E","E0"],["FULL","\\u0001BLOD çM\\u0000"]]]]]],{}]')}, ['E7M37.esp'])
        self.install(_t1({}, 'r37_e7m'), ['E7M37'], ['E7M37.esp'])
        self.assert_blocked(mojibake_left=1)
        for s_cz in _jl('["Straže","Ask Straže about it.","Kráš","Miloš","Božena","Blažej","DUŠAN","BLAŽEJ"]'):
            ae((s_cz, False), (_dec((b := s_cz.encode('cp1252'))), _0(b, s_cz)), s_cz)
        for bad_cz in _jl('["Šárka","Život","šárka","život"]'):
            at(_0(bad_cz.encode('cp1252')), bad_cz)

    def test_round38_r37_adversarial_regressions(self):
        self.reset()
        _f31()
        cz22 = ('Straže Božena Blažej Miloš Kráš ' * 5 + 'Šárka.').encode('cp1252')
        t0 = _pt()
        at(_ru((b_9a := (b'a\x9a' * 24 + b'\x81')), _dec(b_9a)) and _ru((b_9e := (b'a\x9e' * 24 + b'\x81')), _dec(b_9e))
            and ((cz22.decode('cp1252'), False) == (_dec(cz22), _ru(cz22, cz22.decode('cp1252')))) and (_pt() - t0 < 0.2))
        self.assert_raw_blocked('B5P12_38', [w.encode('cp950') for w in _jt('["嫌隙","扞衛","團團","做做"]')])
        for w in (ok_cyr := _jt('["依戀","還願","舊事","並護","亞臨"]')):
            ae((w, False), (_dec((b := w.encode('cp950'))), _ru(b, w)), w)
        self.raw_weapons('B5CyrOk38', [w.encode('cp950') for w in ok_cyr])
        ae([], (res_co := self.fill({}, 'r38_cyrok'))['files'])
        self.install(res_co, ['B5CyrOk38'], ['B5CyrOk38.esp'])
        self.assert_clean()
        at(_ru((b_bg := b'\xc2\xdb\xc2\xdb')))
        self.solo('B5Bong38', {'B5Bong38.esp': _p1('WEAP', 2048, [_ed('BG'), sub('FULL', b_bg + b'\x00')])}, ['B5Bong38.esp'])
        ae([], self.fill({}, 'r38_bg')['files'])
        self.assert_blocked(mojibake_left=1)
        self.raw_weapons('Gbk1c38', [w.encode('gbk') for w in _jt('["钢剑","铁剑","马","高","龙"]')])
        ae({_jt('["WEAP",2048,"FULL",0]'): '鋼劍', _jt('["WEAP",2049,"FULL",0]'): '鐵劍'}, _ftx(sub2((res_g1 := self.fill({}, 'r38_p22')), 'files', 0)))
        self.install(res_g1, ['Gbk1c38'], ['Gbk1c38.esp'])
        self.assert_blocked(mojibake_left=3)
        self.solo('BadTwTrunc38', {'Interface/TweenOptions/menu.json': b'{"menuName":"\xed\x95'}, [])
        self.assert_blocked(mojibake_left=1)
        at(_f18((b_m35 := b'\xc7\xe0\xb8\xe0')) and _dec(b_m35) == '青膏' and _ru(b_m35))
        self.solo('EucM35', {'EucM35.esp': _p1('WEAP', 2048, [_ed('E0'), sub('FULL', b_m35 + b'\x00')])}, ['EucM35.esp'])
        self.install(self.fill({}, 'r38_m35'), ['EucM35'], ['EucM35.esp'])
        self.assert_blocked(mojibake_left=1)
        for b5_bad in _jl('["媚","繅","乜","鈁","鋂","鑀"]'):
            at(_ru(b5_bad.encode('cp950')), b5_bad)
        _eq('媚', '繅', _dec(b'\xb4A'), _dec(b'\xc1b'))

    def test_round39_r38_adversarial_regressions(self):
        self.reset()
        for s in (ru_ok := _jt('["Привет~","Меч|","Меч{","Вкл|Выкл","{Квест}…","@Меч","МГц","МЕЧ|"]')):
            ae((s, True, False), (_dec((b := s.encode('cp1251'))), _f18(b), _ru(b, s)), s)
        self.raw_weapons('RuPunct39', [s.encode('cp1251') for s in ru_ok[:4]])
        ae({('WEAP', 2048 + i, 'FULL', 0): s for i, s in enumerate(ru_ok[:4])}, _ftx(sub2((res_rp := self.fill({}, 'r39_rup')), 'files', 0)))
        self.install(res_rp, ['RuPunct39'], ['RuPunct39.esp'])
        at(not (fin_rp := self.final())['ok'] and sub2(fin_rp, 'counts', 'english_left') >= 4 and (sub2(fin_rp, 'counts', 'mojibake_left') == 0))
        self.reset()
        for bad_ru in ('ВОДА~', 'ЕДА|'):
            at(_ru(bad_ru.encode('cp1251')), bad_ru)
        for b5_ok in _jl('["還願","並護","亞臨","亞繼","亞舉","來觀"]'):
            ae((b5_ok, False, False), (_dec((b := b5_ok.encode('cp950'))), _f18(b), _ru(b, b5_ok)), b5_ok)
        self.assert_raw_blocked('B5P2b39', [w.encode('cp950') for w in _jt('["票價","參議","傑傑","濛濛","探獲","戚族","挌鬥"]')])
        for w in _jl('["宵宵","軒闢","媚 ","[媚]","媚!","(繅)"]'):
            at(_ru(w.encode('cp950')), w)
        _eq('100°C', False, _dec(b'100\xb0C'), _ru(b'100\xb0C', '100°C'))
        for ini_ok in (b'; \x92\nbEnable = 1\n', b'; \x92\nsMsg = \n', b'; \x92\nsMsg = 123\n'):
            self.solo('IniOk39', {'SKSE/Plugins/po3_Tweaks.ini': ini_ok}, [])
            ae(_jt('[true,[],0]'), ((fin_io := self.final())['ok'], fin_io['gate_problems'], sub2(fin_io, 'counts', 'mojibake_left')), ini_ok)
            self.reset()
        self.solo('IniBad39', {'SKSE/Plugins/po3_Tweaks.ini': b'sMsg = \x92\n'}, [])
        self.assert_blocked(mojibake_left=1)
        at(_jt('["阱詮",false,false]') == (_dec((b_jq := b'\xa8\xc0\xb8\xe0')), _f18(b_jq), _ru(b_jq))
            and (not _f18(b'\xa8\xc3\xb8\xe2') and (not _f25((b_mq := b'\xc2\xed??'), _dec(b_mq)))))

    def test_round40_r39_adversarial_regressions(self):
        self.reset()
        self.assert_raw_blocked('RuBad40',
            [s.encode('cp1251') for s in _jt('["[КИНЖАЛ]","ГДЕ|","Вор|","КИНЖАЛ_","БУЛАВА^","ШЛЕМ`","ПОСОХ\\\\","[Лук]","ГДЕ}","ГДЕ@"]')])
        for s in _jl('["Где|","Вор!","Меч|","МГц"]'):
            ae((s, False), (_dec((b := s.encode('cp1251'))), _ru(b, s)), s)
        for ini_bad in (b'sMsg = 5\xb0C\n', b'; \x92\nsMsg = 5\xb0C\n'):
            self.solo('IniBad40', {'SKSE/Plugins/po3_Tweaks.ini': ini_bad}, [])
            self.ref(mojibake_left=1, msg=ini_bad)
            self.reset()
        at('話話' not in _f31()[6] and '杠杠' in _f31()[4] and _ru((b_hh := b'\xb8\xdc\xb8\xdc')))
        self.solo('B5Redup40', {'B5Redup40.esp': _p1('WEAP', 2048, [_ed('H0'), sub('FULL', b_hh + b'\x00')])}, ['B5Redup40.esp'])
        ae([], self.fill({}, 'r40_m60')['files'])
        self.assert_blocked(mojibake_left=1)
        for w, enc in _jl('[["周锡玮","gbk"],["嵫釐","cp950"]]'):
            ae('EN', tr.classify_source(_dec(w.encode(enc))), w)
        for w in _jl('["媚-","媚#","媚%","媚~","媚|","媚*","<繅>"]'):
            at(_ru(w.encode('cp950')), w)

    def test_round41_r40_adversarial_regressions(self):
        self.reset()
        at(_ru(b'\xc3\xc4\xc5| \xc3\xc4\xc5|'))
        self.assert_raw_blocked('RuAbbr41',
            [s.encode('cp1251') for s in _jt('["НПСа","НПСу","НПСы","МСМа","ФПСа","ПВПа","ТЭЦа","СМСа","ДПСу","АПКу","ГСВа"]')])
        for s in _jl('["у НПСа","НПСом","ПКа","Меч|"]'):
            ae((s, False), (_dec((b := s.encode('cp1251'))), _ru(b, s)), s)
        for w in _jl('["並護"," 並護","亞臨","還願","還願 還願","還願, 並護"]'):
            ae((w, False), (_dec((b := w.encode('cp950'))), _ru(b, w)), w)
        for w in _jl('["媚+","媚/","媚&","媚=","媚$","媚@","媚\\\\","媚^","媚_","媚`","_繅_","$繅","@繅"]'):
            at(_ru(w.encode('cp950')), w)
        for s in _jl('["_КИНЖАЛ","^БУЛАВА","\\\\ПОСОХ","`ШЛЕМ","[КИНЖАЛ"]'):
            at(_ru(s.encode('cp1251')), s)
        self.raw_weapons('Gate41',
            [s.encode(enc) for s,
            enc in _bx('["\\u0001T",["\\u0001T","媚 1","cp950"],["\\u0001T","周锡玮","gbk"],["\\u0001T","繅 1","cp950"],["\\u0001T","繅1","cp950"],["\\u0001T","繅\\u00'
            '0b","cp950"]]')])
        self.install(self.fill({}, 'r41_gate'), ['Gate41'], ['Gate41.esp'])
        self.ref(english_left=2, mojibake_left=3)
        self.reset()

    def test_round42_r41_adversarial_regressions(self):
        self.reset()
        self.assert_raw_blocked('Ru42',
            [s.encode('cp1251') for s in _jt('["ГГов","ГГам","ГГах","ДМов","ВРом","ГМом","ВДВами","МОДСом","ЦББЕом","ЭНБСом","ПВПшку","ГГом","ДМом","на ГГов","на МОДСом","на ЦББЕом",'
            '"ГГой","ГГую","НЁСа","НЁСу","МЁДа","СЁЛа","НЁСе","НЁСи","НЁСо","НЁСы","ПВПы","НПСю","НПСё","НПСэ","НПСь","РПГю","ГСВю","ГУЛАГа","ЦББЕМа"'
            ',"ДПСу°C","АПКу°C","ГСВа°C","№№ НПСа","№№ МСМа","ГЖГЖ 1","ГКЯп"]')])
        for w, enc in _jl('[["並詹","cp950"],["藥類","cp950"],["還願","cp950"],["並護","cp950"],["擺譜兒","cp950"],["輾轉流傳","cp950"],["輾轉到","cp950"],["纖纖","cp950"],["人民团体","gb'
            'k"],["修格斯种族","gbk"],["七个","gbk"],["七种","gbk"],["于凌奎","gbk"],["了望台","gbk"],["МГц","cp1251"],["у НПСа","cp1251"],["НПСом","cp1251"],["ПКа"'
            ',"cp1251"],["Меч|","cp1251"]]'):
            self._ok_dec(w, enc)
        for raw in (b'\xc1\xd9\xc4@ \xc3\xc4\xc5|', b'\xc1\xd9\xc4@ \xc3|'):
            at(_ru(raw), raw)
        b5 = [c for hi in range(164, 250) for lo in [*range(65, 91), *range(97, 123)] if len((c := bytes([hi, lo]).decode('cp950', 'ignore'))) == 1
            and tr._is_cjk(c)]
        silent = [(c, p) for c in b5 for p in _jt('[" 1","1","\\u000b","\\f"]') if (d := _dec((b := (c.encode('cp950') + p.encode())))) != c + p
            and (not _ru(b, d)) and (tr.classify_source(d) not in {'EN', 'ID'})]
        _eq(4368, [], len(b5), silent)
        for w in _bx('["\\u0001T","\\u0001B100°C","\\u0001B45°[N]","Þór","AÉ","The Zoë® Inn","Ale ´n Tale","Ask Àvila about the job.","Ask Šárka about it.","S'
            'traže","I´d"]'):
            b = w if isinstance(w, bytes) else w.encode('cp1252')
            ae((b.decode('cp1252').translate(tr._ASCII_PUNCT), False), (_dec(b), _ru(b)), w)
        self.assert_raw_blocked('B5Pad42', [s.encode('cp950') for s in _jt('["繅 1","繅1","繅\\u000b","繅\\f","縹 1","縵1","翳 1","1 繅"]')])
        for s in _jl('["НПСа??","ДПСу??","АПКу??","ГСВа??","ГДЕ|??"]'):
            ae((True, False), (_ru((b := s.encode('cp1251'))), _f25(b, _dec(b))), s)
        for w, enc in _jl('[["還願??","cp950"],["铁剑??","gbk"],["What’s that??","cp1252"]]'):
            at(_f25((b := w.encode(enc)), _dec(b)), w)

    def test_round43_r42_adversarial_regressions(self):
        self.reset()
        self.assert_raw_blocked('Ru43',
            [s.encode('cp1251') for s in _jt('["ПВПю","ПВПё","ПВПь","КГБё","НЁСю","НЁСэ","НЁСь","МЁДю","СЁЛю","ЦББЕМю","ЦББЕМь","ЦББЕМэ","ЦББЕМё","ГУЛАГё","НЁСшку","НЁСому","МЁДшку",'
            '"МЁДому","СЁЛшку","СЁЛого","ГГём","ГГёв","ДМём","ВРём","МОДСём","ЦББЕём","ЭНБСём","ГГного","ДМного","МОДСного","ЦББЕного","АБВГшник","АБ'
            'ВГками","№№НПСа","№№ДПСу","№№АПКу","№№ГСВа","№№ГГов","№№МОДСом","ЦББЕа°C","МОДСа°C","УНПБа°C","ЦББЕа№","МОДСа№"]')])
        for s in ('ПВПю??', '№№ДПСу??'):
            ae((True, False), (_ru((b := s.encode('cp1251'))), _f25(b, _dec(b))), s)
        for s in _jl('["ББбб","ИЛДому","Трёх"," Трёх "]'):
            at(_ru(s.encode('cp1251')), s)
        for w, enc in _jl('[["矮人马铠","gbk"],["台湾版","gbk"],["台湾话","gbk"],["休戚相关","gbk"],["心脏瓣","gbk"],["修格斯种族","gbk"],["迁徙","gbk"],["观念","gbk"],["鼓舞","gbk"],["浪漫","g'
            'bk"],["修正","cp950"],["藥類","cp950"],["НПСом","cp1251"],["у НПСа","cp1251"],["МГц","cp1251"]]'):
            self._ok_dec(w, enc)
        for w in _jl('["ýr","út","þa","üs","ÿa","út.","ÿa 1"]'):
            ae((w, False), (_dec((b := w.encode('cp1252'))), _ru(b, w)), w)
        self.assert_raw_blocked('Pad43', [s.encode('gbk') for s in ('鷗 1', '鸻 1')])

    def test_round44_r43_adversarial_regressions(self):
        self.reset()
        self.assert_raw_blocked('Ru44',
            [s.encode('cp1251') for s in _jt('["№ЦББЕа","№МОДСа","№УНПБа","№ДМу","№ВРу","№ЦББЕю","№ЦББЕь","№ЦББЕё","Вода 10°C","Вода 0°C","СНЕГ 10°C","ВОДА 10°C","ЦББЕ 10°C","№№ Амул'
            'ет","№№ ВОДА","№Меч","Лук°C","НПСа°°C","ЦББЕа°°C","ГСВа№№","20°ЦББЕа","20°МОДСа","АЛВю ГГём","Иэбз ГГём","АЛВю ЦББЕём","Иэбз ЦББЕём","ЁЖ'
            'ом","ЁЖам","ЁЖей","ЁЖов","АБЁа","ГГЁа","ГГЁю","ГГЁм","№ХЫо^","№АПоI"]')] + [b'\xc3\xc3\xb8\xec \xc0\xcb\xc2\xfe', b'\x8ca 1', b'\x9ca'])
        for w, enc in [(w, 'gbk') for w in _jt('["观念","鼓舞","挂念","顾念","矮人马铠","台湾版","休戚相关","迁徙","浪漫","中 浪漫","岩枪","周台竹","构鼓相","剖腹"]')] + [(w,
            'cp950') for w in _jt('["並護","亞臨","事例","依依","事","亞","並詹","察覈","藥典","舊制","薇睥","凳亞噘"]')] + _bx('[["\\u0001T","НПСом","cp1251"],["\\u0001T","у НПСа","cp1251"]]'):
            self._ok_dec(w, enc)
        for w in _jl('["þa 1","þz 1","ÿa 1","Œuvre","Ask Šárka about it.","100°C","Tier\xa0A","\xa0C","’s","—A"]'):
            ae((w.translate(tr._ASCII_PUNCT), False), (_dec((b := w.encode('cp1252'))), _ru(b)), w)
        at(_ru(b'\xc0\xcb\xc2\xfe \xc3\xc3\xb8\xec'))
        t0 = _pt()
        tr._cyr_untrusted(b'\xb0\xb9' * 20000 + b'\x81', '')
        at(_pt() - t0 < 0.5)

    def test_round45_r44_adversarial_regressions(self):
        self.reset()
        self.assert_raw_blocked('Ru45',
            [s.encode('cp1251') for s in _jt('["Ветер°","Зелье°","Топор°","Посох°","Ветер№","Зелье№","Топор№","Вода №№","Амулет №№","Свиток №№","Кольцо №№","Вода °°","Вода°°","Вода№№'
            '","Амулет°°","Амулет№№","СНЕГ№№","ЦББЕ°°","МОДС°°"]') + _jt('["Вода №°C","Свиток №°C","Амулет №°C","10°№Вода","10°№Свиток","10°№Амулет","«№ЦББЕа»","«№МОДСа»","«№ДМу»","«№Ветер»","«№Гроза»","«Лук°»","«Меч»№"]') + _jt('["Лук°C АЛВю","Лук°C Иэбз","Вода 10°C иэиэ","Вода 10°C Ёмдъ","СНЕГ 10°C иэиэ","№№ Амулет Ёмдъ"]')] + [a.encode('cp1251') + w.encode(e) for a, w, e in _bx('["\\u0001T",["\\u0001T","Лук°C ","浪漫","gbk"],["\\u0001T","СНЕГ 10°C ","浪漫","gbk"],["\\u0001T","ЕЧёт","纔跟","cp950"]]')])
        for b in (b'\xb9\xdb\xc4\xee \xa8\xc3\xc5@', b'\xc2\xc4\xd1\xb8'):
            at(_ru(b), b)
        for w, enc in [(w, 'gbk') for w in _jt('["岩枪","览前","周台竹","观念","鼓舞","矮人马铠","台湾版","休戚相关","中 浪漫","浪漫"]')] + [(w,
            'cp950') for w in _jt('["察覈","藥典","並護","事例"]')]:
            self._ok_dec(w, enc)
        for unit, enc, size in _jl('[["藥典 ","cp950",100000],["观念 ","gbk",100000],["°№","cp1251",40000],["10°№","cp1251",40000],["«№","cp1251",40000]]'):
            s = (unit.encode(enc) * size)[:size]
            t0 = _pt()
            tr._cyr_untrusted(s, _dec(s))
            at(_pt() - t0 < 0.5, unit)

    def test_round46_r45_adversarial_regressions(self):
        self.reset()
        self.assert_raw_blocked('Ru46',
            [s.encode('cp1251') for s in _jt('["Лук°","Маг°","Вор°","Вор№","Лёд°","Мёд°","Сон°","Мир°","Нож°","Бог°","Дух°","Дом°","Два°"]') + _jt('["«Меч»№Вода","«Лук»№Вода","«Меч»°Вода","«№°Вода»","10°№°Меч","Вода (°С)","Урон (°С)","СНЕГ (°С)","Амулет (°С)","Вода °С","Жара 40°С","«'
            'Лук °С»Меч"]') + _jt('["[Вода] 10°C","Вода_1 10°C","[Амулет] 10°C","[Лук] №№","Лук_1 °°","{СНЕГ} 10°C","[Вода] (°С)"]')])
        for w, enc in [(w, 'gbk') for w in _jt('["岩枪","览前","中 浪漫","矮人马铠","台湾版","休戚相关","观念","鼓舞","台湾话","电话","说话"," 把评","老鼠把"]')] + [(w,
            'cp950') for w in _jt('["察覈","並護","還願"," 參並"]')]:
            self._ok_dec(w, enc)
        for unit, size in _jl('[["»№°",40000],["°С",40000],[" °С",100000],["«»№°",100000],["»°",100000],["10°№",100000]]'):
            s = (unit.encode('cp1251') * size)[:size]
            t0 = _pt()
            tr._CYR_SYM.sub(lambda m: b'\x00' * len(m[0]), s)
            tr._cyr_untrusted(s, _dec(s))
            at(_pt() - t0 < 0.5, unit)

    def test_round47_r46_adversarial_regressions(self):
        self.reset()
        good = [(w, 'cp950') for w in _jt('["使館過道","使魔雷電","使魔過道","使館雷電","使魔到達","使館到達","還願過道","使魔團","使魔墓","使館圖","還願對","並護實","還願 參","並護 對","[察覈]","察覈_1"]')]
        good += [(w, 'gbk') for w in _jt('["[骨行者]","骨行者_1","[云影]","[修习]","[修墓]","[关了]","[刮伤]","[浪漫] 关门","菅野","紫砂"]')]
        for w, enc in good:
            self._ok_dec(w, enc)
        self.assert_raw_blocked('Ru47',
            [s.encode('cp1251') for s in _jt('["[Вода] 10°C","Вода_1 10°C","[Амулет] 10°C","[Лук] №№","Лук_1 °°","{СНЕГ} 10°C","[Вода] (°С)"]') + _jt('["Вода «°С»","«°С» Вода","СНЕГ «°С»","Вода («°С»)","[Вода] «°С»","Вода °С«тест»","Жара °С—Лук","Жара °С–Лук","Меч—°С","Вода (°с)","Вода '
            '°с","Жара (°с)","СНЕГ (°с)","Вода (°К)","Вода (°Ф)","Жара°«Лук»","Жара№«Лук»","Урон°«Лук»","СНЕГ№«Лук»","Меч—№Лук","Меч–№Лук","Меч…№Лук"'
            ',"Лук°–Лук","Лук°—Лук","Меч…°С","Меч–°С"]') + _jt('["всё°","всё№","моё°","моё№","неё°","неё№","чьё°","чьё№","льё°","ЯРЛ°","ЯРЛ№","ЭРА°","ЭРА№","ШАГ°","ШАГ№","ШУМ°","ШУМ№","ЮГА°","ЩИТ°"]')])

    def test_round48_r47_adversarial_regressions(self):
        self.reset()
        self.assert_raw_blocked('Ru48',
            [s.encode('cp1251') for s in _jt('["ВАШ°","НАШ°","ДУШ°","ОСЬ°","КЭШ°","ТУШ°","ЛЕЩ°","ЛЕЩ№","МОЩ°","ЕЛЬ°","КУШ°","БОЯ°","ДНЯ°","ВАШ№","ДУШ№","ДНЯ№","БОЯ№","ЁРШ°","ЁРШ№"]') + _jt('["Жара °°С«Лук»","Вода [°°С]","Жара °°°С"]')])
        for w in _jl('["下坠","岩枪","览前"]'):
            ae((w, False), (_dec((b := w.encode('gbk'))), _ru(b, w)), w)
        for s in [(u.encode('cp1251') * n)[:n] for u,
            n in _bx('["\\u0001T",["\\u0001T","°°С",40000],["\\u0001T","°°С",100000],["\\u0001T"," °°С«",100000]]')] + [('Ж' + '°' * 40000 + 'Сж').encode('cp1251')]:
            t0 = _pt()
            tr._CYR_SYM.sub(lambda m: b'\x00' * len(m[0]), s)
            tr._cyr_untrusted(s, _dec(s))
            at(_pt() - t0 < 0.5, s[:8])

    def test_round49_r48_adversarial_regressions(self):
        self.reset()
        self.assert_raw_blocked('Ru49',
            [s.encode('cp1251') for s in _jt('["МОЁ°","МОЁ№","НЕЁ°","НЕЁ№","ЧЬЁ°","ЧЬЁ№","Чьё°","Чьё№","ЁЖУ°","ЁЖУ№","ЁЛК°","БАК°","БАР№","ДАЙ°","ДАР№","ВИН°","ГУЛ°","ГУТ°","ЛИВ°"]')])
        for w, enc in _jl('[["鷗羅","cp950"],["阪酈","cp950"],["下坠","gbk"]]'):
            self._ok_dec(w, enc)

    def test_m4_live_profile_regressions(self):
        fill = lambda d, name: (tr.save_dictionary(self.lp(), d), self.fill(d, name))[1]
        self.m1('WA', 'WA.esp', _pg('WRLD', (world := (lambda full: _ref('WRLD', 2048, 'W0', full)))('World') + group(b'\x00\x08\x00\x00',
            (cell := record('CELL', 2049, [_ed('C1')])), 1)))
        self.m1('WX', 'WX.esp', _pg('WRLD', world('World') + group(b'\x00\x08\x00\x00',
            cell + group(b'\x01\x08\x00\x00', group(b'\x01\x08\x00\x00', record('REFR', 16779267, [_fu('Marker')]), 8), 6), 1), 'WA.esp'))
        self.m1(_f1, f'{_f1}.esp', _pg('WRLD', world('天際'), 'WA.esp'))
        self.rst()
        self.profile((mods := [_f1, 'WX', 'WA']), (plugins := ['WA.esp', 'WX.esp', f'{_f1}.esp']))
        res = fill({'Marker': '標記'}, 'm4_patch')
        ae(['WX.esp'], plk(res['files'], 'source'))
        self.install(res, mods, plugins)
        fin = self.final()
        at(fin['ok'], gv(fin, 'counts gate_problems'))
        self.rst()
        for raw, txt in _bx('["\\u0001T",["\\u0001T","\\u0001BI always said \x81eRelease me\x81f, friend.","I always said \'Release me\', friend."],["\\u0001T","\\u0'
            '001BHe said \x81gHello there\x81h to me.","He said \\"Hello there\\" to me."],["\\u0001T","\\u0001Bnear Journeyman\x81fs Nook.","near Jo'
            'urneyman\'s Nook."]]'):
            ae((txt, False), (_dec(raw), _ru(raw, txt)), raw)
        for raw in _bx('["\\u0001T","\\u0001Babc \x81e def ghi","\\u0001BHello world \x81e\x81e\x81e","\\u0001BI said \x81eHello\x81f \x82\xa0 there friend","\\'
            'u0001BCafé said \x81eHi\x81f to you","\\u0001BI said \x81eHello\x81f and \x81A bye","\\u0001B\x81\x81eRelease me now","\\u0001B\x93ú\x96'
            '{\x8cê","\\u0001B\x81eHi\x81f"]'):
            at(_ru(raw), raw)
        self.solo('Sj',
            {'Sj.esp': _plg('[[["G","BOOK",[["BOOK",2048,[["E","B0"],["F","Journal"],["DESC","\\u0001BI always said \x81eRelease me\x81f, friend.\\u0000"]]]]]],{}]')},
            ['Sj.esp'])
        res = fill(_jl('{"Journal":"日誌","I always said \'Release me\', friend.":"我總是說「放我走」，朋友。"}'), 'm4_sjis')
        ae('我總是說「放我走」，朋友。', _ftx(sub2(res, 'files', 0))[_jt('["BOOK",2048,"DESC",0]')])
        self.install(res, ['Sj'], ['Sj.esp'])
        fin = self.final()
        at(fin['ok'] and sub2(fin, 'counts', 'mojibake_left') == 0, gv(fin, 'counts gate_problems'))
        prose = "The Daedric Scourge of the Archmage Syrabane is one of the most popular relics of myth and fable. In Tamriel's ancient history, Syrabane saved all of the continent by judicious use of his ring and the power it gave him over the forces of magic and the wills of men."
        cn_map = {7: '<p>魔族災禍</p>[pagebreak]<p>魔族災禍是大法師賽拉班最受歡迎的神話聖物之一。</p>'.encode()}
        en_map = {7: (en := f'<p>Daedric Scourge</p>[pagebreak]<p>{prose}</p>').encode()}
        exp = '<p>魔神災禍</p>[pagebreak]<p>魔神災禍是大法師賽拉班最受歡迎的神話聖物之一。</p>'
        _eq(exp, None, None, None, _f12(7, (part := f'<p>魔族災禍</p>[pagebreak]<p>{prose}</p>').encode(), {}, cn_map, en_map),
            _f12(7, part.encode(), {}, cn_map, en_map, surface='plugin'), _f12(7, part.encode(), {}, {7: part.encode()}, en_map),
            _f12(7, b'<p>\xe9\xad\x94\xe6\x97\x8f\xe7\x81\xbd\xe7\xa6\x8d</p><p>Daedric Scourge of the Deadlands</p>', {}, cn_map, en_map))
        for t in ((book := ('<p>蛆蟲之王 曼尼馬克</p>' + ''.join((f'[pagebreak]<p>第{i}頁，死靈法師之王的故事。</p>' for i in range(15))))) + '<p>Mannimarco Arkay</p>',
            book.replace('[pagebreak]', '[PageBreak]') + '<p>Mannimarco</p>',
            '<p>白河環繞的大城就此動工：</p><p>Thus began the building of the Great City, circled by the running of the White River...</p><p>這是古老的傳說。</p>'):
            at(_f12(9, t.encode(), {}, {9: book.replace('[pagebreak]', '').encode()},
                {9: ('<p>King of Worms</p>' + '[pagebreak]<p>Page.</p>' * 15).encode()}) is None, t)
        ae(exp, _f12(7, part.encode(), {en: '<p>魔神災禍</p>[pagebreak]<p>另一個翻譯版本的內容。</p>'}, cn_map, en_map))
        for bad in _bx('["\\u0001T","\\u0001B   ","\\u0001B---","\\u0001B12345","\\u0001BOK","\\u0001Bã\x83\x86ã\x82¹ã\x83\x88","\\u0001Bí\x85\x8cì\x8a¤í\x8a¸"]'):
            at(_f12(7, part.encode(), {}, {7: bad}, en_map) is None, bad)
        data, changed = _f10((src := _sf([(7, part), (8, '鐵劍')], 'dlstrings')), 'dlstrings', {}, cn_map, en_map)
        info = mk('surface relative source source_sha256 sha256', 'localized_strings', 'Strings/update_english.dlstrings', 'unused', tr.sha256_bytes(src),
            tr.sha256_bytes(data))
        with pn(tr, '_official_bsa_strings', lambda *a: (cn_map, en_map)):
            _eq({7: exp}, {('strings/update_english.dlstrings', 7): (part, exp)}, changed,
                tr._validated_resource_targets('strings/update_english.dlstrings', info, data, changed, {}, src, game=self.base))
            self.rst()
            self.solo('Upd',
                {'Update.esm': _plg('[[["G","BOOK",[["BOOK",2048,[["E","B7"],["DESC","\\u0001B\\u0007\\u0000\\u0000\\u0000"]]]]]],{"localized":true}]'),
                'Strings/Update_english.dlstrings': src}, ['Update.esm'])
            res = fill({en: '<p>魔神災禍</p>[pagebreak]<p>另一個翻譯版本的內容。</p>'}, 'm4_partial')
            ae(exp,
                _dec(_f7(rbytes(Path(next((r['path'] for r in res['resource_files'] if r['relative'].casefold() == 'strings/update_english.dlstrings')))),
                'dlstrings')[7]))
            self.install(res, ['Upd'], ['Update.esm'])
            fin = self.final()
            at(fin['ok'] and (not fin['gate_problems']) and (not any(('UNVERIFIED_FILL_OVERRIDE' in p for p in fin['gate_problems']))),
                gv(fin, 'counts gate_problems'))
            self.rst()
        ae('(總計 : T, 平均 : A, 最大 : M)', tr._ce_value_target('keyInfo', '(Total : T, Average : A, Max : M)'))
        al = fs.load_allowlist()[0]
        ae(_jt('[true,true,false]'), (fs._allowed((mcm := (lambda t: {'surface': 'mcm_config', 'plugin': 'mcm/config/skyui_se/config.json',
            'text': t}))('$SKI_INFO1{Space}'), al) is not None, fs._allowed(mcm('$3D Item'), al) is not None,
            fs._allowed(mcm('$SKI_INFO1{Press Space now}'), al) is not None))

class ZeroLeakCounterexamples(unittest.TestCase):

    def test_inv10_gate_rejects_kana_hangul_big5_moji_order_and_pagebreak(self):
        for zh in _jl('["鐵劍ｱｲｱﾝ","鐵劍ㇰ","鐵劍 검","嚙踝蕭鐵劍"]'):
            at(_f32('Iron Sword', zh) is not None, zh)
        at(_f32('%d of %s', '%s 的 %d') is not None and _f32('A[pagebreak]B', '甲乙') is not None and (_f32('%d of %s', '%d 之 %s') is None))

import hashlib, json, shutil, struct, tempfile, unittest
from pathlib import Path
from unittest import mock
from fixture import ROOT, FakeMO2, modops, pn, po, put, rbytes, rjson, rtxt, wjson, ae, af, ain, at, md
import modops_finalscan as fs, modops_translate as tr
from modops_conflicts import iter_subrecords
from _helpers import U32, bsa_file, group, plugin_bytes, record, strings_file, sub, z
from modops_shared import cfs, gv, mk, plk, plks, sub2
_f0 = tr.build_cht_fill
_f1 = tr.FILL_MOD
_f2 = tr.parse_strings
_f3 = struct.unpack_from
_f4 = tr.add_missing_translation_keys
_f5 = tr.batch_problems
_f6 = tr.read_plugin_text
_f7 = tr._cht_skse_font_fills
_f8 = tr.FILL_NAME
_f9 = tr.decode_text
_f10 = tr.glossary_term_occurs
_f11 = tr.glossary_term_value
_f12 = tr._bsa_resources
_f13 = tr.fill_translation_txt
_f14 = tr.cht_pipeline
_f15 = tr.harvest_dictionary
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
        return record(x[0], x[1], [sub('EDID', z(u[1])) if u[0] == 'E' else sub('FULL',
            U32(u[1]) if isinstance(u[1], int) else z(u[1])) if u[0] == 'F' else sub(u[1], z(u[2])) if u[0] == 'Z' else sub(u[0], u[1]) for u in x[2]],
            *x[3:])
    return plugin_bytes([*map(_g, d[0])], **d[1])

def _jt(s):
    return tuple(_jl(s))

def _eq(*a):
    ae(a[:(n := (len(a) // 2))], a[n:])

def _sz(k, s):
    return sub(k, z(s))

def _p1(k, fid, subs, **kw):
    return plugin_bytes([group(k, record(k, fid, subs))], **kw)

def _pg(k, c, **kw):
    return plugin_bytes([group(k, c)], **kw)
EN = 'Iron Sword'
CHT_TEXT = '鐵劍'
CHS_TEXT = '铁剑'
_tes4_len = lambda data: data[:24 + _f3('<I', data, 4)[0]]
_sp = tr.scan_profile
_ph = tr.plugin_header
_gh = tr.glossary_hits
_gi = tr.glossary_index

def npc_nontext_payloads(path):
    return tr._open_plugin(path, lambda mm, sz: {row[3] & 16777215: [(t, p) for t,
        p in iter_subrecords(tr._record_body(mm, row[0], row[4], row[2])) if t not in {b'FULL', b'SHRT'}] for row,
        _ in tr._record_paths(mm, sz, tr.read_tes4(mm, sz)['start']) if row[1] == b'NPC_'})

class GlossaryPolicySmoke(unittest.TestCase):

    def test_case_variants_and_conflicting_translations(self):
        idx = _gi((variants := _jl('{"AETHERIUM":"神光水晶","Aetherium":"神光水晶","STALHRIM":"魔冰","Stalhrim":"魔冰","SOUL GEMS":"靈魂石","Soul Gems":"靈魂石","ARMOR":"護甲","Armor":"護甲","SH'
            'OUTS":"龍吼","Shouts":"龍吼","WHITE":"白色","White":"白色","CREATIONS":"創作內容","Creations":"創作內容","MISCELLANEOUS":"雜項","Miscellaneous":"雜項","QUIC'
            'KSAVE":"快速儲存","Quicksave":"快速儲存","Call Of The Wild":"野性呼喚","Call of the Wild":"野性呼喚","Wall of Flames":"火焰之牆","Wall Of Flames":"火焰之牆"}')))
        ae(_jt('[11,["AETHERIUM","Aetherium"],[["Aetherium","神光水晶"]],[["AETHERIUM","神光水晶"]],[]]'),
            (len(idx), idx.forms['aetherium'], (_0 := tr.glossary_hits)('forged from Aetherium', idx), _0('FORGED FROM AETHERIUM', idx),
            _0('a aetherium shard', idx)))
        for term, disp in _jl('[["STALHRIM","Stalhrim"],["SOUL GEMS","Soul Gems"],["ARMOR","Armor"],["SHOUTS","Shouts"],["WHITE","White"],["CREATIONS","Creations"],["M'
            'ISCELLANEOUS","Miscellaneous"],["QUICKSAVE","Quicksave"],["Call Of The Wild","Call of the Wild"],["Wall of Flames","Wall Of Flames"]]'):
            at([[disp, variants[disp]]] == _0(f'Inspect {disp} now.', idx) and _f10(f'Inspect {disp} now.', term,
                idx.forms[' '.join((w.casefold() for w in tr._WORD.findall(term)))]))
        ae(_jt('[1,[],[]]'), (len(_0('Aetherium with AETHERIUM', idx)), _0('Call <tag> of the Wild', idx), _0('Call [tag] of the Wild', idx)))
        at('aetherium' not in (bad := _gi(_jl('{"AETHERIUM":"神光水晶","Aetherium":"另一個中文譯名","East Empire Company":"東帝國公司"}')))
            and 'aetherium' not in bad.forms and (_0('Meet East Empire Company representatives.', bad) == _jl('[["East Empire Company","東帝國公司"]]')))

    def test_s1_v1_v2_support_and_core_fallbacks(self):
        idx = _gi({**(off := _jl('{"Black":"黑色","Imperial":"帝國人","Optional":"其它可選材料","Khajiit":"虎人","Tamriel":"泰姆瑞爾大陸","Skyrim":"天際省","Magicka":"法力","Kynesgrove":"凱娜之林"}')),
            **(rev := _jl('{"Reviewed Hand":"人工定稿","Reviewed Override":"審核定稿"}'))})
        corpus = dict(off)
        for i, s in enumerate('abcde'):
            corpus.update({f'The Black banner {s} is visible.': '黑色旗幟可見。' if i == 0 else '旗幟已出現。', f'Imperial guards near the city {s}.': '城外有警衛。',
                f'Optional chapter {s} is available.': '可自行選擇章節。', f'Khajiit traders visit market {s}.': '虎人商人來訪。',
                f'Tamriel stories from chapter {s}.': '泰姆瑞爾的故事。', f'Skyrim history in chapter {s}.': '天際省的歷史。',
                f'Magicka research in chapter {s}.': '法力研究成果。' if i < 4 else '研究成果。', f'Kynesgrove notes from chapter {s}.': '凱娜之林記錄。' if i < 4 else '記錄。'})
        sup, ev = tr.glossary_supported_keys(idx, corpus, authoritative_keys=rev, official_keys=off,
            case_counts=_jl('{"black":[158,399],"imperial":[33,839],"optional":[0,69],"khajiit":[3,150],"tamriel":[0,449],"skyrim":[1,1242]}'))
        at(not {'black', 'imperial', 'optional'} & sup and {'khajiit', 'tamriel', 'skyrim', 'magicka', 'kynesgrove', 'reviewed hand',
            'reviewed override'} <= sup)
        ae(_jt('["泰姆瑞爾","combined-core",5,1,5,4]'), (sub2(ev, 'enforced_values', 'tamriel'), sub2(ev, 'basis', 'tamriel'), sub2(ev, 'total', 'black'),
            sub2(ev, 'agree', 'black'), sub2(ev, 'total', 'magicka'), sub2(ev, 'agree', 'magicka')))
        filt = tr.glossary_filter_supported(idx, sup, ev['enforced_values'])
        _eq([], _jl('[["Khajiit","虎人"],["Skyrim","天際省"],["Tamriel","泰姆瑞爾"]]'), _gh('A Black banner hangs beside Imperial guards.', filt),
            _gh('Khajiit traders visit Skyrim and Tamriel.', filt))
        off2 = _jl('{"Khajiit":"虎人","Argonian":"亞龍人","Tamriel":"泰姆瑞爾大陸"}')
        for c in 'abcde':
            off2.update({f'Khajiit official report section {c}.': '虎人發出公告。', f'Argonian official report section {c}.': '亞龍人發出公告。',
                f'Tamriel official history section {c}.': '泰姆瑞爾的歷史。'})
        all_p = {**off2, **{f'Khajiit harvested rumor {i}.': '旅人在路上。' for i in range(12)},
            **{f'Argonian harvested rumor {i}.': '旅人在路上。' for i in range(12)}, **{f'Tamriel harvested rumor {i}.': '大陸的故事。' for i in range(12)}}
        sup2, ev2 = tr.glossary_supported_keys((idx2 := _gi(_jl('{"Khajiit":"虎人","Argonian":"亞龍人","Tamriel":"泰姆瑞爾大陸"}'))), all_p, official_keys=off2)
        ae(({'khajiit', 'argonian', 'tamriel'}, 'official-full', 'official-full', 'official-core', '泰姆瑞爾', 5, 0, _jl('[["Tamriel","泰姆瑞爾"]]')),
            (sup2, *gv(ev2['basis'], 'khajiit argonian tamriel'), sub2(ev2, 'enforced_values', 'tamriel'), sub2(ev2, 'official_total', 'tamriel'),
            ev2['official_agree'].get('tamriel', 0), _gh('History of Tamriel.', tr.glossary_filter_supported(idx2, sup2, ev2['enforced_values']))))
        c3 = {**(rev3 := _jl('{"Alchemy":"鍊金術","Imperial":"帝國人","Shock":"電擊","Smithing":"鐵匠","Conjuration":"召喚系","Altrius":"艾爾崔斯"}')),
            'Alchemy-Tome is written in ink.': '鍊金書。', 'Read [Alchemy] the report.': '鍊金報告。'}
        for c in 'abcde':
            c3.update({f'Alchemy codex volume {c}.': '鍊金資料。', f'Imperial guard patrol {c}.': '守衛巡邏。', f'Shock staff volume {c}.': '閃電法杖。',
                f'Smithing handbook {c}.': '鍛造手冊。', f'Conjuration scroll {c}.': '召喚卷軸。'})
        sup3, ev3 = tr.glossary_supported_keys((idx3 := _gi(rev3)), c3, authoritative_keys=rev3)
        ae(({'alchemy', 'conjuration', 'altrius'}, '鍊金', '召喚', '艾爾崔斯', 'reviewed-no-evidence', 5),
            (sup3, *gv(ev3['enforced_values'], 'alchemy conjuration altrius'), sub2(ev3, 'basis', 'altrius'), sub2(ev3, 'total', 'alchemy')))
        _eq(_jl('[["Alchemy","鍊金"]]'), [], _gh('Alchemy masters gather.', (sel3 := tr.glossary_filter_supported(idx3, sup3, ev3['enforced_values']))),
            _gh('Imperial Shock Smithing masters gather.', sel3))

    def test_s2_s3_l1_l2_l3_cache_consistency_compounds_and_protected(self):
        s_sup, base = (_0 := tr.glossary_supported_keys)((idx := _gi(_jl('{"Auri":"悠璃","Black Marsh":"黑沼死池術"}'))),
            (sp := _jl('{"Auri":"悠璃","Black Marsh":"黑沼死池術","Auri gives a letter.":"悠璃帶來信件。","Auri listens to you.":"悠璃聆聽。","Auri returns tomorrow.":"悠璃明天回來。","B'
            'lack Marsh appears on the map.":"地圖顯示黑沼。"}')))
        learned = {**{f'The Black Marsh item {chr(97 + i)}.': '黑沼死池術' for i in range(30)}, 'Auri': '錯誤名字'}
        at('auri' in s_sup and 'black marsh' not in s_sup and ((s_sup, base) == _0(idx, sp))
            and (sum((k.startswith('The Black Marsh') for k in learned)) == 30))
        first, ev = _0((g_c := _gi(_jl('{"Auri":"悠璃","Khajiit":"虎人"}'))),
            (c_c := _jl('{"Auri":"悠璃","Khajiit":"虎人","Auri reports from city.":"悠璃回報。","Auri finds treasure.":"悠璃找到寶物。","Auri travels north.":"悠璃往北。","Khajiit me'
            'rchants trade.":"虎人商人交易。","Khajiit guards patrol.":"虎人巡邏。","Khajiit travelers rest.":"虎人旅人休息。"}')), official_keys=('Khajiit',))
        at({'auri', 'khajiit'} <= first and len(tr._GLOSSARY_SUPPORT_CACHE) == 1)
        ev['total']['auri'], ev['enforced_values']['auri'] = (999, '錯誤譯名')
        with po(tr, '_glossary_visible_segments', se=AssertionError('recomputed')):
            sec, rest = _0(g_c, dict(c_c), official_keys=('Khajiit',))
        _eq(first, 3, '悠璃', sec, sub2(rest, 'total', 'auri'), sub2(rest, 'enforced_values', 'auri'))
        _, chg = _0(g_c, {**c_c, 'Auri travels north.': '有人往北。'}, official_keys=('Khajiit',))
        ae(_jt('[3,2,1]'), (sub2(chg, 'total', 'auri'), sub2(chg, 'agree', 'auri'), len(tr._GLOSSARY_SUPPORT_CACHE)))
        val, init = _0((k_idx := _gi({'Khajiit': '虎人'})), (stat := {**(off := {'Khajiit': '虎人',
            **{f'Khajiit official notice {i}.': '虎人公告。' for i in range(5)}}), **{f'Khajiit harvested note {i}.': '有旅人。' for i in range(12)}}),
            official_keys=off)
        inv, chg2 = _0(k_idx, stat, official_keys={'Khajiit': '虎人'})
        at(('khajiit' in val and sub2(init, 'basis', 'khajiit') == 'official-full' and ('khajiit' not in inv))
            and _jt('[5,17,1]') == (sub2(chg2, 'agree', 'khajiit'), sub2(chg2, 'total', 'khajiit'), len(tr._GLOSSARY_SUPPORT_CACHE)))
        l1_idx = _gi((ents := _jl('{"Black Marsh":"黑沼死池術","NPC":"大家","Auri":"悠璃","Scotti":"斯科蒂","Shield":"盾牌","Zyra":"紫拉","Khajiit":"虎人","Red Mountain":"紅山"}')))
        l1_c = dict(ents)
        for i in range(9):
            l1_c[f'Auri says message {i}.'] = '悠璃說了這句話。' if i < 6 else '她說了這句話。'
            l1_c[f'The Shield recipe {i} is found.'] = '盾牌配方在這裡。' if i < 5 else '配方在這裡。'
        for i in range(5):
            l1_c.update({f'Scotti visits village {i}.': '斯科蒂抵達村莊。' if i < 4 else '旅人到達村莊。', f'The NPC dialog {i} is available.': '請查看選項。',
                f'An explorer reached Black Marsh {i}.': '黑沼死池術出現。' if i == 0 else '探險家到達黑沼。'})
        sup_l1, ev_l1 = _0(l1_idx, l1_c, authoritative_keys=('Khajiit', 'Red Mountain'))
        _eq({'khajiit', 'red mountain', 'auri', 'scotti', 'black marsh'}, '黑沼', 'combined-core', 9, 6, 9, 5, 5, sup_l1,
            sub2(ev_l1, 'enforced_values', 'black marsh'), sub2(ev_l1, 'basis', 'black marsh'), sub2(ev_l1, 'total', 'auri'), sub2(ev_l1, 'agree', 'auri'),
            sub2(ev_l1, 'total', 'shield'), sub2(ev_l1, 'agree', 'shield'), sub2(ev_l1, 'total', 'black marsh'))
        at((f_l1 := tr.glossary_filter_supported(l1_idx, sup_l1, ev_l1['enforced_values']))['black marsh'] == ('Black Marsh', '黑沼')
            and _gh('Auri met Khajiit merchant.', f_l1) == _jl('[["Auri","悠璃"],["Khajiit","虎人"]]') and (not {'shield', 'npc'} & set(f_l1))
            and ('zyra' not in _0(_gi({'Zyra': '紫拉'}), {'Zyra': '紫拉'})[0]))
        l2 = _gi(_jl('{"Black":"黑色","Stone":"岩石","Black-Briar":"黑荊","Stone-Fire":"石焰","Red":"紅色","Red Mountain":"紅山"}'))
        for s, t in _jl('[["the Black-Briar family","Black"],["Stone-Fire forge","Stone"],["near Black-Briar","Briar"]]'):
            af(_f10(s, t))
        for s, exp in _jl('[["The Black-Briar family appears.",[["Black-Briar","黑荊"]]],["A Stone-Fire forge is active.",[["Stone-Fire","石焰"]]],["Travel to Red Moun'
            'tain now.",[["Red Mountain","紅山"]]],["The Red banner flies.",[["Red","紅色"]]]]'):
            ae(exp, _gh(s, l2))
        for src in _jl('["[Invisible]","<Alias=Player>","$PLAYER","%s","[Invisible] <mag> %03d"]'):
            out = {}
            at(tr.protected_only_source(src) and _f5(src, src) is None and (tr.merge_batch([{'en': src}], {src: src}, out)['added'] == 1)
                and (out[src] == src))
        for src in _jl('["Invisible","Please [Invisible]","Visible <mag>"]'):
            at(not tr.protected_only_source(src) and _f5(src, src) is not None)

    def test_sentence_policy_ambiguity_and_mainland_guards(self):
        idx = (_0 := tr.glossary_index)(_jl('{"Khajiit":"虎人","Black":"黑色","HOUSE":"房屋","Tail":"尾巴","In combat":"戰鬥中","East Empire Company":"東帝國公司"}'))
        for s, t in _jl('[["a khajiit with blue fur","Khajiit"],["a little black bird","Black"],["The pitter-patter of something in the house","HOUSE"],["a waggi'
            'ng tail","Tail"],["move faster in combat","In combat"],["the east empire company","East Empire Company"],["KHAJIIT trader","Khajiit"]]'):
            at(not _f10(s, t) and t not in [p[0] for p in _gh(s, idx)])
        for s, t in _jl('[["Khajiit merchant sells goods.","Khajiit"],["A Khajiit merchant sells goods.","Khajiit"],["Black Marsh","Black"],["The HOUSE stands ne'
            'arby.","HOUSE"],["Tail feather belongs to a raven.","Tail"],["In combat, move slowly.","In combat"],["Meet East Empire Company traders."'
            ',"East Empire Company"]]'):
            at(_f10(s, t) and t in [p[0] for p in _gh(s, idx)])
        ae(_jl('[["Health","生命"]]'), _gh('heals <mag> points of Health for <dur> seconds',
            _0(_jl('{"MAG":"魔法","DUR":"持續","Khajiit":"虎人","East Empire Company":"東帝國公司","S":"字母S","Health":"生命"}'))))
        for text, word in _jl('[["heals <MAG> quickly","MAG"],["some [Khajiit] traders","Khajiit"],["Value %s and %1$s today","S"],["<Khajiit> is a tag","Khajiit"],["E'
            'ast <mag> Empire Company","East Empire Company"],["East [missing] Empire Company","East Empire Company"],["East %s Empire Company","East'
            ' Empire Company"],["$Khajiit will arrive","Khajiit"],["{1} Khajiit %03d","MAG"]]'):
            af(_f10(text, word))
        at(_f10('The Khajiit dealer said %s', 'Khajiit') and {'whiterun', 'winterhold', 'fortify health', 'official ambiguous',
            'credits'} <= tr.glossary_ambiguous_keys((vals := _jl('{"Whiterun":"白漫","Winterhold":"冬堡","Fortify Health":"強化生命力","Official Ambiguous":"第一種譯文","CREDITS":"製作人員","credits":"開發名單"}')), (off_amb := _jl('{"Whiterun":{"白漫":12,"白漫城":5},"Winterhold":{"冬堡":6,"冬堡學院":2},"Fortify Health":{"強化生命力":7,"增加生命值":3},"Official Ambiguous":{"第一種譯文":2,"第二種'
            '譯文":2}}'))))
        k1 = _0(vals, ambiguous_keys=(adj := tr.glossary_ambiguous_keys(vals, off_amb,
            chosen_keys=_jt('["Whiterun","Winterhold","Fortify Health","CREDITS","credits"]'))))
        at(not {'whiterun', 'winterhold', 'fortify health'} & adj and {'official ambiguous', 'credits'} <= adj
            and (not {'official ambiguous', 'credits'} & set(k1)))
        ae(_bx('["\\u0001T",["\\u0001T","Whiterun","白漫"],["\\u0001T","Winterhold","冬堡"],["\\u0001T","Fortify Health","強化生命力"],{}]'),
            (*gv(k1, 'whiterun winterhold'), k1['fortify health'], _0(_jl('{"Whiterun.":"白漫","Winterhold":"你好啊。","Font Size":"字體大小"}'), ambiguous_keys=(),
            mainland_terms=('字體',))))
        for en, zh in _jl('[["Friend.","我需要一點錢。"],["Thrall","我會記在心上的。"],["Fortify Armor","管好你自己的事。"],["The Skyforge","你在這幹什麼呢？"],["Probably not.","應該吧。"],["Oh real'
            'ly?","石像鬼"],["An alchemist","狀況如何？"],["Slen","\ue039\ue032\ue02b\ue034！（凍結吐息！）"]]'):
            _eq(None, {}, _f11(en, zh), _0({en: zh}))
        ae(cfs((ok := _jl('{"East Empire Company":"東帝國公司","S\'ariq":"薩里克","Thalmor":"梭默","Falskaar":"佛斯卡"}'))), set(_0(ok)))
        r2 = _0(_jl('{"Thalmor":"梭默","THALMOR":"另一個詞義","Falskaar":"佛斯卡","East Empire Company":"東帝國公司"}'))
        r2b = _0(_jl('{"Thalmor":"梭默","Falskaar":"佛斯卡"}'), ambiguous_keys={'Thalmor'})
        at('thalmor' not in r2 and {'falskaar', 'east empire company'} <= set(r2) and ('thalmor' not in r2b) and ('falskaar' in r2b))
        ae(_jt('[null,null,"薩里克"]'), (_f11("S'ariq", '這是超過十字且沒有句號但不合理的人名譯法', mainland_terms=()), _f11('A Short Name', '這段沒有句號但過度冗長的譯名應當受到上限排除以免產生語義錯配'),
            _f11("S'ariq", '薩里克')))
        at('font size' not in (r3 := _0(_jl('{"Font Size":"字體大小","East Empire Company":"東帝國公司"}'), mainland_terms=('字體',))) and 'east empire company' in r3
            and (_f11('Font Size', '字體大小', mainland_terms=('字體',)) is None) and (_f11('Font Size', '字型大小', mainland_terms=('字體',)) == '字型大小'))

class ClassifyBatchAndIdSmoke(unittest.TestCase):

    def test_classify_decode_identifiers_batch_and_save_dictionary(self):
        for text, exp in _jl('{"Iron Sword":"EN","鐵劍":"CHT","铁剑":"CHS","Sword 鐵劍":"CHT","鐵劍 铁":"CHS","<Alias=Player> %s 100":"OTHER","$KEY":"OTHER","":"OTHER","123 - '
            '4":"OTHER","Épée":"OTHER","Hello <Alias=Player>":"EN","龍裔":"CHT"}').items():
            ae(exp, tr.classify(text), text)
        _eq('鐵劍', '鐵劍', _f9(b'\xe9\x90\xb5\xe5\x8a\x8d\x00junk'), _f9(b'\xc5K\xbcC'))
        for t in _jl('["EGD_Hello","RitualReanimateBodyArtHolder","iHP","hk10","FURY_Sword_Stack1","3BBB"]'):
            at(tr.is_identifier(t) and tr.classify(t) == 'ID')
        for t in _jl('["Whiterun","AXE","Iron Sword","e.g.","Hello <Alias=Player>","sword","鐵劍"]'):
            af(tr.is_identifier(t) or tr.classify(t) == 'ID')
        at(_f5((src := 'Heals <mag> points of %s in 30 seconds.\nCost: {0} $KEY'), '在 30 秒內治療 <mag> 點 %s。\n花費：{0} $KEY') is None)
        for bad in ('在 30 秒內治療 <mag> 點 %s。\n花費：{0}', '在 3 秒內治療 <mag> 點 %s。\n花費：{0} $KEY', '在 30 秒內治療 <mag> 點 %s。花費：{0} $KEY',
            '在 30 秒内治疗 <mag> 点 %s。\n花费：{0} $KEY', src):
            at(_f5(src, bad) is not None)
        at(_f5('Absorb <mag>% of the Magicka', '吸收 <mag>% 的魔力') is None and _f5('Deals <25>% more damage', '多造成 <25>% 傷害') is None
            and (_f5('Deals %d damage', '造成傷害') is not None) and (tr._placeholders('x %.1f of y') == ['%.1f']))
        idx = _gi({'Frost Resistance': '寒霜抵抗', 'Frost': '寒霜', 'Resistance': '抵抗', 'Whiterun': '白漫', 'Iron Sword': '鐵劍', 'a' * 90: 'x'})
        _eq(_jl('[["Frost Resistance","寒霜抵抗"],["Whiterun","白漫"]]'), _jl('[["Frost","寒霜"],["Whiterun","白漫"]]'), [],
            _gh('Frost Resistance of Whiterun!', idx), _gh('Frost resistance of Whiterun!', idx), _gh('Iron Sword', idx))
        res = tr.merge_batch(_jl('[{"en":"Iron Sword"},{"en":"Heals <mag>"}]'), _jl('{"Iron Sword":"鐵劍","Heals <mag>":"治療","Elsewhere":"別處"}'),
            (dct := {'Old': '舊'}))
        _eq(_jl('{"Old":"舊","Iron Sword":"鐵劍"}'), 1, ['tags, placeholders, numbers or line breaks differ', 'not in this batch'], dct, res['added'],
            plk(res['problems'], 'reason'))
        with tempfile.TemporaryDirectory() as tmp:
            wjson((p := Path(tmp, 'd.json')), _jl('{"notes":"keep","entries":{}}'))
            tr.save_dictionary(p, _jl('{"b":"乙","a":"甲"}'))
            raw = rbytes(p)
            data = _jl(rbytes(p))
            at(b'\r' not in raw and b'\xe7\x94\xb2' in raw and ((list(data['entries']), data['notes']) == _jt('[["a","b"],"keep"]')))

class _ProfileBase(FakeMO2):

    def mod(self, name, files):
        for rel, data in files.items():
            put(self.mp(name) / rel, data if isinstance(data, bytes) else data.encode())

    def m1(self, m, k, v):
        return self.mod(m, {k: v})

    def profile(self, mods_high_first, plugins):
        md(self.ctx.profile_dir)
        put(self.pf('modlist.txt'), '# header\n' + ''.join((f'+{m}\n' for m in mods_high_first)))
        put(self.pf('plugins.txt'), '# header\n' + ''.join((f'*{p}\n' for p in plugins)))

class ResourceFillSmoke(_ProfileBase, unittest.TestCase):

    def test_bsa_names_padding_and_encodings(self):
        ain(b'abc_english.txt', (raw := bsa_file({'interface/translations/abc_english.txt': b'legacy text'})))
        put((arc := (self.base / 'legacy-names.bsa')), raw.replace(b'abc_english.txt', b'\xf3bc_english.txt'))
        ae(b'legacy text', _f12(arc)['interface/translations/óbc_english.txt'].read_bytes())
        raw2 = bytearray(bsa_file({(rel := 'interface/translations/sample_english.txt'): (payload := b'resource text')}))
        end = raw2.index(b'sample_english.txt\x00') + len(b'sample_english.txt\x00')
        raw2[end:end] = b'\x00\x00\x00'
        struct.pack_into('<I', raw2, (off_at := (36 + 24 + 1 + len(b'interface/translations\x00') + 12)), _f3('<I', raw2, off_at)[0] + 3)
        struct.pack_into('<I', raw2, 28, _f3('<I', raw2, 28)[0] + 3)
        put((arc2 := (self.base / 'padded-names.bsa')), raw2)
        _eq([rel], payload, list((f2 := _f12(arc2))), f2[rel].read_bytes())
        (damaged := bytearray(raw2))[end - 1:end + 3] = b'xyzq'
        put(arc2, damaged)
        self.assertRaises(ValueError, _f12, arc2)
        arc3 = self.base / 'strange-names.bsa'
        p3 = bsa_file({'strings/alpha_english.strings': strings_file([(7, 'Iron Sword')])})
        for repl, dec in _bx('["\\u0001T",["\\u0001T","\\u0001B\x90lpha_english.strings","\x90lpha_english.strings"],["\\u0001T","\\u0001BÖÐpha_english.strings","öðph'
            'a_english.strings"]]'):
            put(arc3, p3.replace(b'alpha_english.strings', repl))
            ae(['strings/' + dec], list(_f12(arc3)))
        u_name = 'strings/中文_english.strings'
        put(arc3, (u_bsa := bsa_file({'strings/中文_english.strings': strings_file([(9, 'Iron Sword')])})))
        ain(u_name, _f12(arc3))
        self.mod('Translations', {'中文.esp': plugin_bytes([]), '中文.bsa': u_bsa})
        self.profile(['Translations'], ['中文.esp'])
        ae(strings_file([(9, 'Iron Sword')]), sub2(sub2(tr.runtime_resources(self.ctx, ['Translations'], ['中文.esp']), 0, u_name), -1, 1).read_bytes())

    def test_ini_decoding_precedence_sections_template_and_spid(self):
        _0 = tr._runtime_settings
        self.mod('Reader', {'Reader.esp': plugin_bytes([]), 'Reader - Assets.bsa': bsa_file({'strings/reader_english.strings': strings_file([(1,
            'Iron Sword')])}), 'Reader.ini': b'; Caf\xe9\n; \xa4\xa4\xa4\xe5\n[Archive]\nsResourceArchiveList=Reader - Assets.bsa\n'})
        self.profile(['Reader'], ['Reader.esp'])
        found, settings = tr.runtime_resources((_cx := self.ctx), ['Reader'], ['Reader.esp'])
        at('strings/reader_english.strings' in found and settings['ini_ignored'] == [])
        put(self.mp('Reader/Reader.ini'), b'; \x81\x8d\x8f\x90\x9d\n[Archive]\nsResourceArchiveList=Reader - Assets.bsa\n')
        found, settings = tr.runtime_resources(_cx, ['Reader'], ['Reader.esp'])
        at('strings/reader_english.strings' not in found and plk(settings['ini_ignored'], 'reason') == ['UnicodeDecodeError'])
        main = self.pf('Skyrim.ini')
        custom = self.pf('SkyrimCustom.ini')
        put(main, 'junk\n[General]\nsLanguage=CHINESE\njunk\n[Archive]\nsResourceArchiveList=Skyrim - Textures.bsa\n')
        with self.assertRaisesRegex(ValueError, 'sLanguage=ENGLISH'):
            _0(_cx)
        put(main, 'junk\n[General]\nsLanguage=ENGLISH\njunk\n[Archive]\nsResourceArchiveList=Skyrim - Textures.bsa\n')
        ae(_jt('["english",["Skyrim - Textures.bsa"],[]]'), ((rt := _0(_cx))['language'], *gv(rt, 'configured_archives ini_ignored')))
        put(custom, 'garbage\n[Archive]\nstray\nsResourceArchiveList2=Addon.bsa\n')
        ae(['Skyrim - Textures.bsa', 'Addon.bsa'], _0(_cx)['configured_archives'])
        custom.unlink()
        body = '[Archive] ; lists\nsResourceArchiveList=First.bsa\nsResourceArchiveList=Last.bsa\n[Archive]\nsResourceArchiveList=Again.bsa\nsResourceArchiveList2=Second.bsa\n'
        put(main, '[General]\nsLanguage=CHINESE\nsLanguage=ENGLISH\n' + body)
        with self.assertRaisesRegex(ValueError, 'sLanguage=ENGLISH'):
            _0(_cx)
        put(main, '[General]\nsLanguage=ENGLISH\nsLanguage=CHINESE\n' + body)
        _eq('english', ['First.bsa', 'Second.bsa'], _0(_cx)['language'], _0(_cx)['configured_archives'])
        put(custom, '[Archive]\nsResourceArchiveList=Override.bsa\nsResourceArchiveList=Ignored.bsa\n')
        ae(['Override.bsa', 'Second.bsa'], _0(_cx)['configured_archives'])
        custom.unlink()
        put(main, '[general]\nsLanguage=CHINESE\n')
        with self.assertRaisesRegex(ValueError, 'sLanguage=ENGLISH'):
            _0(_cx)
        put(main, '[General]\nsLanguage=CHINESE\n[ARCHIVE]\nsResourceArchiveList=A.bsa\n')
        put(custom, '[GENERAL]\nsLanguage=ENGLISH\n')
        _eq('english', ['A.bsa'], _0(_cx)['language'], _0(_cx)['configured_archives'])
        custom.unlink()
        put((tmpl := (self.game / 'Skyrim_Default.ini')), '[General]\nsLanguage=CHINESE\n[Archive]\nsResourceArchiveList=TemplateOnly.bsa\n')
        put(main, '[General]\nsLanguage=ENGLISH\n[Archive]\nsResourceArchiveList=Active.bsa\n')
        res = _0(_cx)
        at(res['configured_archives'] == ['Active.bsa'] and str(tmpl) not in res['ini_inputs'])
        main.unlink()
        with self.assertRaisesRegex(ValueError, 'sLanguage=ENGLISH'):
            _0(_cx)
        put(tmpl, '[General]\nsLanguage=ENGLISH\n[Archive]\nsResourceArchiveList=TemplateOnly.bsa\n')
        res = _0(_cx)
        at(res['configured_archives'] == ['TemplateOnly.bsa'] and str(tmpl) in res['ini_inputs'])
        old_ini = _cx.ini
        (alt := (self.base / 'ini-source')).mkdir()
        put(alt / 'Skyrim.ini', '[General]\nsLanguage=ENGLISH\n[Archive]\nsResourceArchiveList=Alternate.bsa\n')
        _cx.ini = alt
        res = _0(_cx)
        at(res['configured_archives'] == ['Alternate.bsa'] and str(tmpl) not in res['ini_inputs'])
        _cx.ini = old_ini
        self.mod('SPID', {'Outfits.esp': _plg('[[["G","WEAP",[["WEAP",2048,[["Z","FULL","Iron Sword"]]]]]],{}]'),
            'Outfits.ini': b'\xef\xbb\xbf; SPID\nOutfit = 0x123 ~ Example.esp|ActorTypeNPC\n'})
        self.profile(['SPID'], ['Outfits.esp'])
        put(custom, b'\xef\xbb\xbf; headerless\nOutfit = 0x124\n')
        _, st = tr.runtime_resources(_cx, ['SPID'], ['Outfits.esp'])
        at((len(st['ini_ignored']), sub2(st, 'ini_ignored', 0)['reason']) == (1, 'MissingSectionHeaderError')
            and 'Outfits.ini' in sub2(st, 'ini_ignored', 0)['path'] and ('SkyrimCustom.ini' not in str(st['ini_ignored']))
            and (str(custom) in st['ini_inputs']))
        built = _f0(_cx, {'Iron Sword': '鐵劍'}, self.base / 'CHT/ModOps - CHT Fill.esp', scan=(scan := _sp(_cx)))
        ae(_jt('[1,1,1]'), (len(scan.runtime['ini_ignored']), built['strings'], len(built['files'])))

    def test_txt_quickloot_strings_bsa_precedence_pipeline_and_lz4(self):
        _0 = tr.scan_profile
        _cx = self.ctx
        raw = (text := '\ufeff; keep\tcomment\r\n$A\tIron Sword\n$B\t已有\t文字\r$C\t铁剑\r\n\r\n$D\tNo entry').encode('utf-16-le')
        res, chg = _f13(raw, {EN: CHT_TEXT, CHS_TEXT: CHT_TEXT})
        _eq(text.replace('Iron Sword', CHT_TEXT).replace(CHS_TEXT, CHT_TEXT).encode('utf-16-le'), {'$a': CHT_TEXT, '$c': CHT_TEXT}, (raw, {}), res, chg,
            _f13(raw, {}))
        self.assertRaises(ValueError, _f13, raw, {EN: '鐵劍\n$NEW\t鍵'})
        key = '$qlie_SortRule_Enchanted'
        full = _f4((qraw := (b'\xff\xfe' + '$qlie_SortRule_Gold\tGold\r\n'.encode('utf-16-le'))), 'QuickLootIE_english.txt')
        at(key + '\tEnchanted Items\r\n' in full[2:].decode('utf-16-le') and full == _f4(full, 'quicklootie_ENGLISH.txt')
            and (qraw == _f4(qraw, 'Other_english.txt')) and ('Gold\r\n' + key in _f4(qraw[:-4], 'QuickLootIE_english.txt')[2:].decode('utf-16-le')))
        qdata, qchg = _f13(full, _jl((Path(__file__).resolve().parents[1] / 'config/cht-dictionary.json').read_text('utf-8'))['entries'])
        at(qchg[key.casefold()] == '附魔物品' and key + '\t附魔物品' in qdata[2:].decode('utf-16-le'))
        for kind in _jl('["strings","dlstrings","ilstrings"]'):
            sres, schg = tr.fill_strings((sraw := strings_file([(9, EN), (2, 'untouched'), (18, CHS_TEXT)], kind)), kind,
                {EN: CHT_TEXT, CHS_TEXT: CHT_TEXT})
            cnt, sz = _f3('<II', sres)
            _eq(strings_file([(9, CHT_TEXT), (2, 'untouched'), (18, CHT_TEXT)], kind), {9: CHT_TEXT, 18: CHT_TEXT}, len(sres) - 8 - cnt * 8,
                {9: CHT_TEXT.encode(), 2: b'untouched', 18: CHT_TEXT.encode()}, (sraw, {}), sres, schg, sz, _f2(sres, kind),
                tr.fill_strings(sraw, kind, {}))
            struct.pack_into('<I', (bad := bytearray(sraw)), 12, 4294967295)
            self.assertRaises(ValueError, tr.fill_strings, bad, kind, {})
            with self.assertRaises(ValueError):
                _f2(sraw[:-1], kind)
        tables = {f'strings/L_english.{k}': strings_file([(1, t)], k) for k,
            t in _bx('[["\\u0001T","strings","Name"],["\\u0001T","dlstrings","Description"],["\\u0001T","ilstrings","Response"]]')}
        self.mod('L',
            {'L.esm': _plg('[[["G","WEAP",[["WEAP",2048,[["FULL","\\u0001B\\u0001\\u0000\\u0000\\u0000"],["DESC","\\u0001B\\u0001\\u0000\\u0000\\u0000"]]]]],["G","D'
            'IAL",[["DIAL",2049,[["FULL","\\u0001B\\u0001\\u0000\\u0000\\u0000"]]],["G","\\u0001B\\u0001\\b\\u0000\\u0000",[["INFO",2050,[["NAM1","\\'
            'u0001B\\u0001\\u0000\\u0000\\u0000"],["RNAM","\\u0001B\\u0001\\u0000\\u0000\\u0000"]]]],7]]],["G","QUST",[["QUST",2051,[["CNAM","\\u0001'
            'B\\u0001\\u0000\\u0000\\u0000"],["NNAM","\\u0001B\\u0001\\u0000\\u0000\\u0000"]]]]],["G","BOOK",[["BOOK",2052,[["CNAM","\\u0001B\\u0001'
            '\\u0000\\u0000\\u0000"]]]]]],{"localized":true}]'), 'L.bsa': bsa_file(tables, compressed=True, embedded=True)})
        self.profile(['L'], ['L.esm'])
        ae({('WEAP', 'FULL'): 'Name', ('WEAP', 'DESC'): 'Description', ('DIAL', 'FULL'): 'Name', ('INFO', 'NAM1'): 'Response', ('INFO', 'RNAM'): 'Name',
            ('QUST', 'CNAM'): 'Description', ('QUST', 'NNAM'): 'Name', ('BOOK', 'CNAM'): 'Description'},
            {gv(g, 'record subrecord'): g['text'] for g in _0(_cx).gaps})
        self.m1('L', 'Strings/L_english.DLSTRINGS', strings_file([], 'dlstrings'))
        ae(3, sub2(_0(_cx).report, 'overall', 'unresolved'))
        (_mp := self.mp)('L/Strings/L_english.DLSTRINGS').unlink()
        brel = 'strings/B_english.strings'
        self.mod('High', {'A.esp': plugin_bytes([]), 'A.bsa': bsa_file({brel: strings_file([(1, 'First')])}),
            'Inactive.bsa': bsa_file({brel: strings_file([(1, 'Inactive')])}), 'B - Unloaded.bsa': bsa_file({brel: strings_file([(1, 'Must not load')])})})
        self.mod('Low', {'B.esp': (loc := _plg('[[["G","WEAP",[["WEAP",2048,[["FULL","\\u0001B\\u0001\\u0000\\u0000\\u0000"]]]]]],{"localized":true}]')),
            'B.bsa': bsa_file({brel: strings_file([(1, 'Second')])}, version=104, compressed=True)})
        self.profile(['High', 'Low'], ['A.esp', 'B.esp'])
        ae('Second', sub2(_0(_cx).gaps, 0, 'text'))
        saved = rbytes((bsa := _mp('Low/B.bsa')))
        bsa.unlink()
        ae('First', sub2(_0(_cx).gaps, 0, 'text'))
        put(bsa, saved)
        self.m1('Low', brel, strings_file([(1, 'Loose wins')]))
        ae('Loose wins', sub2(_0(_cx).gaps, 0, 'text'))
        (ow := (self.mo2 / 'overwrite/Strings/B_english.strings')).parent.mkdir(parents=True)
        put(ow, strings_file([(1, 'Overwrite wins')]))
        ae('Overwrite wins', sub2(_0(_cx).gaps, 0, 'text'))
        ow.unlink()
        (_mp('Low') / brel).unlink()
        self.m1('High', 'A.ini', b'[Archive]\nsResourceArchiveList=Inactive.bsa\n')
        self.profile(['High', 'Low'], ['B.esp', 'A.esp'])
        ae('First', sub2(_0(_cx).gaps, 0, 'text'))
        _mp('High/A.bsa').unlink()
        ae('Inactive', sub2(_0(_cx).gaps, 0, 'text'))
        self.mod('L', mk('L.esm L.bsa Interface/Translations/UI_english.txt Interface/Translations/UI_chinese.txt', loc,
            bsa_file({(lrel := 'strings/L_english.strings'): strings_file([(1, EN)])}), '\ufeff$Name\t铁剑\r\n$Keep\t已完成\r\n'.encode('utf-16-le'),
            b'\xff\xfe$\x00N\x00a\x00m\x00e\x00\t\x00\rN/f\xeevMR\x87eW[\r\x00\n\x00'))
        self.profile(['L'], ['L.esm'])
        wjson((hpath := (self.base / 'hand.json')), {'entries': {EN: CHT_TEXT, CHS_TEXT: CHT_TEXT}})
        before = (snap := (lambda: {str(p): rbytes(p) for p in (self.mo2 / 'mods').rglob('*') if p.is_file()}))()
        _eq([], _jl('{"plugin_text":0,"translation_txt":1,"localized_strings":1}'), 33.33, 100.0, 0, before,
            sub2((pipe := _f14(_cx, self.base / 'pipeline', hpath)), 'fill', 'files'), sub2(pipe, 'fill', 'surface_strings'),
            sub2(pipe, 'coverage', 'before')['percent_cht'], sub2(pipe, 'coverage', 'after')['percent_cht'], sub2(pipe, 'todo', 'strings'), snap())
        again = _f14(_cx, self.base / 'again', hpath)
        old_in = tr.cht_pipeline_inputs(_cx, hpath)
        _eq(pipe['fingerprint'], [rbytes(r['path']) for r in sub2(pipe, 'fill', 'resource_files')], again['fingerprint'],
            [rbytes(r['path']) for r in sub2(again, 'fill', 'resource_files')])
        self.m1('L', 'L.bsa', bsa_file({lrel: strings_file([(1, 'Other Sword')])}))
        at(old_in != tr.cht_pipeline_inputs(_cx, hpath))
        _eq(b'a' * 10, b'abc', tr._lz4_decode(b'\x15a\x01\x00', 10), tr._lz4_decode(b'\x04"M\x18`@\x82\x03\x00\x00\x80abc' + b'\x00' * 4, 3))
        for d, sz in _bx('[["\\u0001T","\\u0001B\\u0010a\\u0000\\u0000",5],["\\u0001T","\\u0001B\\u0015a\\u0001\\u0000",9],["\\u0001T","\\u0001Bð",20]]'):
            self.assertRaises(ValueError, tr._lz4_decode, d, sz)

class TranslateSmoke(_ProfileBase, unittest.TestCase):

    def report(self):
        rep = tr.build_report(self.ctx)
        return (rep, {m['mod']: m for m in rep['mods']})

    def test_plugin_subrecords_compression_xxxx_localized_and_overrides(self):
        _s0 = self.report
        (_0 := self.m1)('A', 'A.esp',
            _plg('[[["G","WEAP",[["WEAP",2048,[["Z","EDID","IronSword"],["Z","FULL","Iron Sword"],["Z","DESC","鐵劍"],["DNAM","\\u0001B\\u0001\\u0002\\u0003'
            '\\u0004"]]]]],["G","ARMO",[["ARMO",2049,[["Z","FULL","铁剑"]]]]],["G","STAT",["\\u0001Bÿÿÿÿÿÿÿÿÿÿÿÿÿÿÿÿÿÿÿÿÿÿÿÿÿÿÿÿÿÿÿÿÿÿÿÿÿÿÿÿ"]],["G","D'
            'IAL",[["DIAL",2050,[["Z","FULL","Hello"]]],["G","\\u0001B\\u0002\\b\\u0000\x80",[["INFO",2051,[["Z","NAM1","Welcome, traveller"],["Z","R'
            'NAM","歡迎"]]]],7]]]],{}]'))
        self.profile(['A'], ['A.esp'])
        rep, mods = _s0()
        ae((2, 1, 3, 0, 4, 33.33, {('WEAP', 'FULL'), ('ARMO', 'FULL'), ('DIAL', 'FULL'), ('INFO', 'NAM1')}, 'a.esp:000800', 'A.esp'),
            ((tot := sub2(mods, 'A', 'totals'))['CHT'], *gv(tot, 'CHS EN OTHER'), sub2(mods, 'A', 'untranslated'), sub2(rep, 'overall', 'percent_cht'),
            set((samples := {gv(s, 'record subrecord'): s for s in sub2(mods, 'A', 'samples')})), sub2(samples, ('WEAP', 'FULL'), 'formid'),
            sub2(samples, ('WEAP', 'FULL'), 'plugin')))
        _0('A', 'A.esp', _plg('[[["G","NPC_",[["NPC_",2048,[["Z","FULL","Bandit"],["Z","SHRT","盜賊"]],0,true]]]],{}]'))
        _eq(1, 1, sub2(sub2(_s0(), 1, 'A'), 'totals', 'CHT'), sub2(sub2(_s0(), 1, 'A'), 'totals', 'EN'))
        _0('A', 'A.esp', _p1('BOOK', 2048, [b'XXXX' + _pk('<HI', 4, len((txt := z('鐵' * 40000)))) + b'DESC' + b'\x00\x00' + txt]))
        ae(1, sub2(sub2(_s0(), 1, 'A'), 'totals', 'CHT'))
        self.mod('A',
            {'L.esp': _plg('[[["G","WEAP",[["WEAP",2048,[["FULL","\\u0001B\\u0001\\u0000\\u0000\\u0000"],["DESC","\\u0001B\\u0002\\u0000\\u0000\\u0000"]]]]],["G","A'
            'RMO",[["ARMO",2049,[["FULL","\\u0001B\\u0003\\u0000\\u0000\\u0000"],["DESC","\\u0001Bc\\u0000\\u0000\\u0000"]]]]],["G","BOOK",[["BOOK",2'
            '050,[["FULL","\\u0001B\\u0000\\u0000\\u0000\\u0000"]]]]]],{"localized":true}]'), 'Strings/L_english.STRINGS': strings_file(_bx('[["\\u0001T",1,"English name"],["\\u0001T",3,"Plain EN"]]')), 'Strings/L_english.DLSTRINGS': strings_file([(2, 'English desc')], 'dlstrings')})
        _0('T', 'Strings/L_chinese.STRINGS', strings_file([(1, '中文名稱')]))
        self.profile(['T', 'A'], ['L.esp'])
        _, mods = _s0()
        _eq(0, 3, 1, {'English name', 'English desc', 'Plain EN'}, sub2(mods, 'A', 'totals')['CHT'], sub2(mods, 'A', 'totals')['EN'],
            sub2(mods, 'A', 'totals')['unresolved'], plks(sub2(mods, 'A', 'samples'), 'text'))
        _0('O1', 'O1.esp', _plg('[[["G","WEAP",[["WEAP",2048,[["Z","FULL","Iron Sword"]]]]]],{}]'))
        _0('P', 'P.esp', _plg('[[["G","WEAP",[["WEAP",2048,[["Z","FULL","鐵劍"]]]]]],{"masters":["O1.esp"]}]'))
        self.profile(['P', 'O1'], ['O1.esp', 'P.esp'])
        rep, mods = _s0()
        _eq(0, 0, 1, 1, 100.0, sub2(mods, 'O1', 'totals')['EN'], sub2(mods, 'O1', 'untranslated'), sub2(mods, 'O1', 'totals')['overridden'],
            sub2(mods, 'P', 'totals')['CHT'], sub2(rep, 'overall', 'percent_cht'))
        _0('Low', 'Same.esp', _plg('[[["G","WEAP",[["WEAP",2048,[["Z","FULL","Iron Sword"]]]]]],{}]'))
        _0('High', 'Same.esp', _plg('[[["G","WEAP",[["WEAP",2048,[["Z","FULL","鐵劍"]]]]]],{}]'))
        self.profile(['High', 'Low'], ['Same.esp'])
        _, mods = _s0()
        at(sub2(mods, 'High', 'totals')['CHT'] == 1 and 'Low' not in mods)

    def test_interface_pairs_report_sorting_run_damaged_and_ghost(self):
        _t1 = self.profile
        _t0 = self.m1
        self.mod('Base', {'Interface/Translations/Mod_ENGLISH.txt': (txt := (lambda rows: ('\ufeff' + ''.join((f'{k}\t{v}\r\n' for k,
            v in rows))).encode('utf-16-le')))(_bx('[["\\u0001T","$A","Alpha"],["\\u0001T","$B","Beta"],["\\u0001T","$C","Gamma"]]')),
            'Interface/Translations/Solo_english.txt': txt([('$X', '已經翻譯')]), 'Interface/Translations/Lonely_english.txt': txt([('$Y', 'Only English')])})
        self.mod('Zh', {'Interface/Translations/Mod_CHINESE.txt': txt(_bx('[["\\u0001T","$A","甲"],["\\u0001T","$b","乙"]]')),
            'Interface/Translations/Mod_ENGLISH.txt': txt(_bx('[["\\u0001T","$A","Alpha"],["\\u0001T","$B","Beta"],["\\u0001T","$C","Gamma"]]'))})
        _t1(['Zh', 'Base'], [])
        rep, mods = self.report()
        pair = (files := {t['file']: t for t in rep['translation_files']})['interface/translations/mod_english.txt']
        ae(_bx('["\\u0001T","Zh","Zh",3,1,["$c"],false,["\\u0001T",0,3],["\\u0001T","Base",null,1],null,["\\u0001T",1,1]]'),
            (*gv(pair, 'english_provider chinese_provider keys missing_in_chinese missing_samples same_keys_in_chinese'),
            (sub2(sub2(mods, 'Zh', 'surfaces'), 'translation_txt', 'CHT'), sub2(sub2(mods, 'Zh', 'surfaces'), 'translation_txt', 'EN')),
            ((solo := files['interface/translations/solo_english.txt'])['english_provider'], *gv(solo, 'chinese_provider keys')),
            sub2(files, 'interface/translations/lonely_english.txt', 'missing_in_chinese'),
            (sub2(sub2(mods, 'Base', 'surfaces'), 'translation_txt', 'CHT'), sub2(sub2(mods, 'Base', 'surfaces'), 'translation_txt', 'EN'))))
        _t0('Few', 'Few.esp', _plg('[[["G","WEAP",[["WEAP",2048,[["Z","FULL","One"]]]]]],{}]'))
        _t0('Many', 'Many.esp', _plg('[[["G","WEAP",[["WEAP",2049,[["Z","FULL","Two"],["Z","DESC","Three"]]]]]],{}]'))
        _t0('Done', 'Done.esp', _plg('[[["G","WEAP",[["WEAP",2050,[["Z","FULL","全部"]]]]]],{}]'))
        _t1(_jl('["Done","Few","Many"]'), _jl('["Few.esp","Many.esp","Done.esp"]'))
        _v1 = (self.mo2 / 'mods').rglob
        before = {p: hashlib.sha256(rbytes(p)).hexdigest() for p in _v1('*.esp')}
        jp, mp = tr.write_report(tr.build_report(self.ctx), self.base / 'report')
        saved = rjson(jp)
        md = rtxt(mp)
        _v0 = self.ctx.profile_dir
        _eq(_jl('["Many","Few","Done"]'), _jl('[2,1,0]'), 25.0, before, False, plk(saved['mods'], 'mod'), plk(saved['mods'], 'untranslated'),
            sub2(saved, 'overall', 'percent_cht'), {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in _v1('*.esp')},
            (_v0 / 'modops-translate.json').exists())
        at(md.index('| Many |') < md.index('| Few |') and '\r' not in md)
        _t0('A', 'A.esp', _plg('[[["G","WEAP",[["WEAP",2048,[["Z","FULL","Iron Sword"]]]]]],{}]'))
        _t1(['A'], ['A.esp'])
        at(tr.run(self.args) == 0 and sub2(_jl((_v0 / 'modops-translate.json').read_text('utf-8')), 'overall', 'EN') == 1
            and (_v0 / 'modops-translate.md').is_file())
        _t0('Bad', 'Bad.esp', (good := _plg('[[["G","WEAP",[["WEAP",2048,[["Z","FULL","鐵劍"]]]]]],{}]'))[:-7])
        _t0('Good', 'Good.esp', good)
        _t1(['Good', 'Bad'], ['Bad.esp', 'Good.esp'])
        _, mods = self.report()
        at(any(('Bad.esp: parse error' in p for p in sub2(mods, 'Bad', 'problems'))) and sub2(mods, 'Good', 'totals')['CHT'] == 1)
        _t1([], ['Ghost.esp'])
        ae(['Ghost.esp'], sub2(self.report(), 0, 'active_plugins_not_found'))

    def test_b2_skse_font_overlays_and_fail_closed_cases(self):
        _t0 = self.m1
        d_mod = 'Dialogue History 2.5.0 1.7.99+'
        s_mod = 'Floating Subtitles 3.3.5'
        i_mod = 'ImGui Icons 1.2.0'
        j_mod = 'Junk It - Easy Inventory Management 2.1.4'
        self.mod(i_mod, {'Interface/ImGuiIcons/Fonts/' + (font := tr._CHT_SKSE_FONT): b'synthetic-font',
            'Interface/ImGuiIcons/Fonts/OFL.txt': b'SIL OPEN FONT LICENSE'})
        dialogue = '\ufeff[Settings]\r\nbLoadFontsOnce = false\r\n[ButtonFont]\r\nsFont = Jost-Medium.ttf\r\niSize = 40\r\n[TitleFont]\r\nsFont = Jost-Medium.ttf\r\niSize = 42\r\n[LocalHistoryFont]\r\nsFont = Jost-Regular.ttf\r\nfSpacing = -0.5\r\n[GlobalHistoryFont]\r\nsFont = Jost-Regular.ttf\r\niSize = 34\r\n'
        subtitles = '[FuturaFont]\r\nsFont = \r\niSize = 28\r\n[PrimaryFont]\r\nsFont = Jost-Medium.ttf\r\niSize = 31\r\n[SecondaryFont]\r\nsFont = NotoSansJP-Medium.ttf\r\niSize = 25\r\n[DragonFont]\r\nsFont = Dragon-Script.ttf\r\niSize = 15\r\n'
        b = 'Interface/FloatingSubtitles/fonts.ini'
        _t0(d_mod, (a := 'Interface/DialogueHistory/fonts.ini'), dialogue.encode())
        _t0(s_mod, b, subtitles.encode())
        self.profile([s_mod, d_mod, i_mod], [])
        built = _f0((_cx := self.ctx), {}, (bs := self.base) / 'fonts-fill/ModOps - CHT Fill.esp', scan=(scan := _sp(_cx)))
        out_a = rbytes(bs / 'fonts-fill' / a)
        out_b = rbytes(bs / 'fonts-fill' / b)
        at((len(built['resource_files']), sub2(built, 'surface_strings', 'font_ini')) == (2, 5) and out_a.startswith(b'\xef\xbb\xbf')
            and (not out_b.startswith(b'\xef\xbb\xbf')))
        _eq(dialogue.encode(), subtitles.encode(), dialogue.lstrip('\ufeff').replace('Jost-Medium.ttf', font).replace('Jost-Regular.ttf', font),
            subtitles.replace('Jost-Medium.ttf', font), sub2(built, 'surface_strings', 'font_ini'), out_a, rbytes(self.mp(d_mod) / a),
            rbytes(self.mp(s_mod) / b), out_a.decode('utf-8-sig'), out_b.decode('utf-8-sig'),
            sub2(_f0(_cx, {}, bs / 'fonts-fill-repeat/ModOps - CHT Fill.esp', scan=scan), 'surface_strings', 'font_ini'),
            rbytes(bs / 'fonts-fill-repeat' / a))
        source = '[Settings]\nbLoadFontsOnce = false\n[ButtonFont]\nsFont = Jost-Medium.ttf\niSize = 40\n[TitleFont]\nsFont = Jost-Medium.ttf\niSize = 41\n[LocalHistoryFont]\nsFont = Jost-Regular.ttf\niSize = 34\n[GlobalHistoryFont]\nsFont = Jost-Regular.ttf\niSize = 35\n'
        upstream = _bx('{"OFL.txt":"\\u0001BSIL OPEN FONT LICENSE - Quicksand","ResourceHanRounded-OFL.txt":"\\u0001BSIL OPEN FONT LICENSE - Resource Han","LICE'
            'NSE.md":"\\u0001BJunkItOverlay-CJK.ttf licensed under SIL OFL 1.1"}')
        _t0(d_mod, a, source)
        self.mod(j_mod, {'Interface/JunkIt/JunkItOverlay-CJK.ttf': b'synthetic-full-cjk', **{'Interface/JunkIt/' + k: v for k, v in upstream.items()}})
        self.profile([j_mod, d_mod, i_mod], [])
        rep2 = _f0(_cx, {}, (out_dir := (bs / 'b2-full-cjk')) / 'ModOps - CHT Fill.esp', scan=_sp(_cx))
        _eq(source.replace('Jost-Medium.ttf', 'JunkItOverlay-CJK.ttf').replace('Jost-Regular.ttf', 'JunkItOverlay-CJK.ttf'), _jt('[4,5,0,0]'),
            b'synthetic-full-cjk', rtxt(out_dir / a), (sub2(rep2, 'surface_strings', 'font_ini'), len(rep2['resource_files']),
            *gv(rep2['surface_strings'], 'font_asset font_license')), rbytes((dest := (out_dir / 'Interface/ImGuiIcons/Fonts')) / 'JunkItOverlay-CJK.ttf'))
        for orig, name in _jl('[["LICENSE.md","JunkItOverlay-CJK-LICENSE.md"],["OFL.txt","JunkItOverlay-CJK-Quicksand-OFL.txt"],["ResourceHanRounded-OFL.txt","JunkItOv'
            'erlay-CJK-ResourceHanRounded-OFL.txt"]]'):
            ae(upstream[orig], rbytes(dest / name))
            (self.mp(j_mod) / 'Interface/JunkIt' / orig).unlink()
        rep3 = _f0(_cx, {}, (out_fb := (bs / 'b2-fallback')) / 'ModOps - CHT Fill.esp', scan=_sp(_cx))
        fb_txt = rtxt(out_fb / a)
        at(len(rep3['resource_files']) == 1 and 'JunkItOverlay-CJK' not in fb_txt and ('NotoSansJP-Medium.ttf' in fb_txt))
        self.profile([d_mod], [])
        ae([], _f7(_sp(_cx)))
        self.profile([d_mod, i_mod], [])
        ae(1, len(_f7(_sp(_cx))))
        _t0(d_mod, a, '[ButtonFont]\nsFont = Jost.ttf\n[ButtonFont]\nsFont = Jost.ttf\n')
        ae([], _f7(_sp(_cx)))
        put(self.mo2 / 'overwrite' / a, '[ButtonFont]\nsFont = Jost.ttf\n')
        _t0(d_mod, a, source)
        ae([], _f7(_sp(_cx)))

    def test_hud_translate_keys_and_various_book_tags_ini(self):
        full = _f4((raw := b'\xff\xfe$\x00S\x00K\x00I\x00L\x00L\x00S\x00\t\x00S\x00k\x00i\x00l\x00l\x00s\x00\r\x00\n\x00'), 'Translate_ENGLISH.txt')
        data, chg = _f13(full, rjson(ROOT / 'config/cht-dictionary.json')['entries'])
        ae((full, '自訂技能', '自訂技能', '上一頁', '下一頁', 'RDO：正在初始化對話大修……'), (_f4(full, 'translate_english.txt'),
            *(chg[k] for k in _jt('["$cskills","$hint_cskill","$leftbumper_hint","$rightbumper_hint","$rdostartingupmsg"]'))))
        at('$RDOStartingUpMsg\tRDO：' in data[2:].decode('utf-16-le') and raw == _f4(raw, 'Other_english.txt'))
        rel = 'SKSE/Plugins/VariousBookTags_UserConfig.ini'
        self.m1((v_mod := 'Various Book Tags'), rel, '[General]\nSkillTags = true ; skill names\nModNameTags = true\nOtherTags = true\n')
        self.profile([v_mod], [])
        fills = _f7(_sp(self.ctx))
        at(([rel.casefold()], _jl('{"skilltags":"false","modnametags":"false"}')) == ([f[0] for f in fills], sub2(fills, 0, 3))
            and b'SkillTags = false ; skill names\nModNameTags = false\nOtherTags = true' in sub2(fills, 0, 2))
        put(self.mo2 / 'overwrite' / rel, '[General]\nSkillTags = true\nModNameTags = true\n')
        ae([], _f7(_sp(self.ctx)))

    def test_mcm_config_scanning_and_rewriting(self):
        _t0 = self.ctx
        self.m1('M', 'MCM/Config/Demo/config.json',
            json.dumps(_jl('{"modName":"Demo","pages":[{"pageDisplayName":"$Page","content":[{"id":"x","type":"text","text":"Enable the thing","help":"選項說明"},{"id":'
            '"y","type":"enum","valueOptions":{"options":["One","二"]},"text":"$Pick"}]}]}')))
        self.profile(['M'], [])
        rep, mods = self.report()
        _eq(_jt('[6,2,2]'), _jl('{"CHT":2,"EN":2}'), ((mcm := sub2(rep, 'mcm_configs', 0))['strings'], *gv(mcm, 'cjk keyed')),
            {k: v for k, v in sub2(mods, 'M', 'surfaces')['mcm_config'].items() if k in {'CHT', 'EN'} and v})
        rel1 = 'MCM/Config/Precision/config.json'
        self.m1('PrecisionMod', rel1,
            (orig1 := (json.dumps((g1 := _jl('{"modName":"Precision","displayName":"Precision","pages":[{"pageDisplayName":"Precision settings","content":[{"id":"Precision","type":"t'
            'oggle","text":"Enable Precision","help":"Precision"}]}]}')), ensure_ascii=False, separators=(',', ':')) + '\n').encode()))
        self.profile(['PrecisionMod'], [])
        scan1 = _sp(_t0)
        _eq((exp_disp := _jl('["Precision","Precision settings","Enable Precision","Precision"]')), exp_disp, 4, list(tr.mcm_display_strings(g1)),
            [r['text'] for r in scan1.gaps if r['surface'] == 'mcm_config'], sub2(scan1.report, 'mcm_configs', 0)['strings'])
        res1 = _f0(_t0, _jl('{"Precision":"精準","Precision settings":"精準設定","Enable Precision":"啟用精準"}'), self.base / 'g1-mcm-fill/ModOps - CHT Fill.esp',
            scan=scan1)
        dec1 = _jl((out1 := rbytes(self.base / 'g1-mcm-fill' / rel1)).decode())
        at((sub2(res1, 'surface_strings', 'mcm_config'), len(res1['filled'])) == (4, 4) and b'"modName": "Precision"' in out1
            and (b'"modName": "\xe7\xb2\xbe\xe6\xba\x96"' not in out1))
        ae(('Precision', '精準', '精準設定', 'Precision', '啟用精準', '精準', orig1), (*gv(dec1, 'modName displayName'), sub2(dec1, 'pages', 0)['pageDisplayName'],
            *gv(sub2(sub2(dec1, 'pages', 0), 'content', 0), 'id text help'), rbytes(self.mp('PrecisionMod') / rel1)))
        f3 = mk('modName displayName pages internal', 'Demo', 'Magic Menu',
            _jl('[{"pageDisplayName":"Options Page","content":[{"id":"Magic Menu","type":"text","text":"Enable Magic","help":"More Help","path":"Enable M'
            'agic","valueOptions":{"options":["First Choice","Second Choice","$LeaveKey"]}},{"id":"Hidden Field","label":"Magic Menu","help":"已設定","t'
            'ype":"toggle"}]}]'), _jl('{"id":"First Choice","path":"Enable Magic"}'))
        f3_tr = _jl('{"Magic Menu":"魔法選單","Options Page":"選項頁面","Enable Magic":"啟用魔法","More Help":"更多說明","First Choice":"第一選項","Second Choice":"第二選項","Hidden'
            ' Field":"隱藏欄位"}')
        rel3 = 'MCM/Config/Demo/config.json'
        for has_bom in (False, True):
            self.m1('M', rel3, (raw3 := ((b'\xef\xbb\xbf' if has_bom else b'') + (json.dumps(f3, ensure_ascii=False,
                separators=(',', ':')) + '\n').encode())))
            self.profile(['M'], [])
            sc3 = _sp(_t0)
            idxs = [i for i, it in enumerate(sc3.gaps) if it['surface'] == 'mcm_config']
            b3 = _f0(_t0, f3_tr, (od := (self.base / ('mcm-bom' if has_bom else 'mcm-plain'))) / 'ModOps - CHT Fill.esp', scan=sc3)
            d3 = _jl((prod := rbytes(od / rel3)).decode('utf-8-sig'))
            c0, c1 = sub2(d3, 'pages', 0)['content']
            _eq((7, 1, 'mcm_config', 7, set(idxs), has_bom, (list(f3), 'Demo', '魔法選單', '選項頁面', f3['internal']), '啟用魔法', '更多說明',
                _jl('["第一選項","第二選項","$LeaveKey"]'), 'Magic Menu', 'text', 'Enable Magic', 'Hidden Field', '魔法選單', '已設定', raw3), 1, prod,
                (len(idxs), len(b3['resource_files']), sub2(b3, 'resource_files', 0)['surface'], sub2(b3, 'surface_strings', 'mcm_config'), b3['filled'],
                prod.startswith(b'\xef\xbb\xbf'), (list(d3), *gv(d3, 'modName displayName'), sub2(d3, 'pages', 0)['pageDisplayName'], d3['internal']),
                *gv(c0, 'text help'), sub2(c0, 'valueOptions', 'options'), *gv(c0, 'id type path'), *gv(c1, 'id label help'), rbytes(self.mp('M') / rel3)),
                len(_f0(_t0, f3_tr, od / 'repeat/ModOps - CHT Fill.esp', scan=sc3)['resource_files']), rbytes(od / 'repeat' / rel3))
        res_e, chg_e = tr.fill_mcm_config((raw_elig := json.dumps(_jl('{"type":"Enable Magic","id":"Enable Magic","metadata":{"path":"Enable Magic"},"pages":[{"content":[{"text":"$Key","help":"Enable Magic"}'
            ',{"valueOptions":{"options":[{"id":"Enable Magic"},"Enable Magic"]}}]}]}'), ensure_ascii=False).encode()), {'Enable Magic': '啟用魔法'})
        _eq('Enable Magic', 'Enable Magic', 'Enable Magic', '$Key', '啟用魔法', _jl('[{"id":"Enable Magic"},"啟用魔法"]'), {'Enable Magic': '啟用魔法'}, (raw_elig, {}),
            (de := _jl(res_e.decode()))['type'], de['id'], sub2(de, 'metadata', 'path'), sub2(sub2(de, 'pages', 0), 'content', 0)['text'],
            sub2(sub2(de, 'pages', 0), 'content', 0)['help'], sub2(sub2(sub2(de, 'pages', 0), 'content', 1), 'valueOptions', 'options'), chg_e,
            tr.fill_mcm_config(raw_elig, {}))

class GapSmoke(_ProfileBase, unittest.TestCase):

    @staticmethod
    def weap(form_id, **texts):
        return record('WEAP', form_id, [_sz('EDID', 'Id' + format(form_id, 'X'))] + [_sz(k, v) for k,
            v in texts.items()] + [sub('DNAM', b'\x01\x02\x03\x04')])

    def plugin(self, *records, masters=(), localized=False):
        return _pg('WEAP', b''.join(records), masters=masters, localized=localized)

    def fit(self, base, translated):
        self.m1('Base', 'Same.esp', base)
        self.m1('Tr', 'Same.esp', translated)
        return tr.translation_fit(self.mp('Base/Same.esp'), self.mp('Tr/Same.esp'))

    def fill(self, dictionary, scan=None):
        return _f0(self.ctx, dictionary, self.base / 'out' / _f8, scan=scan)

    def _install_fill(self, fill_res, base_mods, base_plugins):
        plugins = {}
        resources = {}
        for item in fill_res['files']:
            p = Path(item['path'])
            plugins[p.name.casefold()] = rbytes(p)
            self.m1(_f1, p.name, plugins[p.name.casefold()])
        for item in fill_res.get('resource_files', ()):
            resources[item['relative'].casefold()] = rbytes(item['path'])
            self.m1(_f1, item['relative'], resources[item['relative'].casefold()])
        self.profile([_f1, *base_mods], [*base_plugins, *(Path(i['path']).name for i in fill_res['files'])])
        return (plugins, resources)

    def test_fit_rules_and_fit_table(self):
        _t0 = self.m1
        r = (_2 := self.fit)(plugin_bytes([group('WEAP', (_0 := self.weap)(16779264, FULL=EN) + _0(2049, FULL='Override')),
            group('ARMO', record('ARMO', 2050, [_sz('FULL', 'Armor')]))], masters=['A.esm']),
            plugin_bytes([group('ARMO', record('ARMO', 2050, [_sz('FULL', '盔甲')])), group('WEAP', _0(2049, FULL='覆寫') + _0(16779264, FULL=CHT_TEXT))],
            masters=['a.esm']))
        ae(('MATCH', []), gv(r, 'fit reasons'))
        dropped = _2((b2 := (_1 := self.plugin)(_0(2048, FULL=EN), _0(2049, FULL='Two'))), _1(_0(2048, FULL=CHT_TEXT)))
        ae(_jt('["STALE",1,1,"STALE",2]'), (dropped['fit'], sub2(dropped, 'counts', 'new_records')['dropped'],
            sub2((added := tr.translation_fit((_mp := self.mp)('Tr/Same.esp'), _mp('Base/Same.esp'))), 'counts', 'new_records')['added'], added['fit'],
            sub2(_2(b2, _plg('[[["G","ARMO",[["ARMO",2048,[["Z","FULL","A"]]],["ARMO",2049,[["Z","FULL","B"]]]]]],{}]')), 'counts',
            'new_records')['retyped']))
        ov = _2((b3 := _1(_0(2048, FULL=EN), masters=['A.esm'])), _1(_0(2049, FULL=EN), masters=['A.esm']))
        good = _1(_0(2048, FULL=EN))
        _eq('STALE', 1, 1, 'UNKNOWN', _2(b3, _1(_0(2048, FULL=EN), masters=['B.esm']))['fit'], sub2(ov, 'counts', 'overrides')['dropped'],
            sub2(ov, 'counts', 'overrides')['added'], _2(good, good[:-5])['fit'])
        _t0('Base', 'Same.esp', b2)
        _t0('FitsLoses', 'Same.esp', _1(_0(2048, FULL=CHT_TEXT), _0(2049, FULL='二')))
        _t0('StaleWins', 'Same.esp', _1(_0(2048, FULL=CHT_TEXT)))
        _t0('Other', 'Other.esp', _1(_0(2304, FULL='Lone')))
        self.profile(_jl('["StaleWins","Base","FitsLoses"]'), ['Same.esp', 'Other.esp'])
        _eq(['FitsLoses', 'StaleWins'], _jt('["MATCH",false,"Base"]'), _jt('["STALE",true,"StaleWins"]'),
            sorted((by_mod := {r['translation_mod']: r for r in tr.fit_table(_sp(self.ctx))})), gv(by_mod['FitsLoses'], 'fit wins base_mod'),
            gv(by_mod['StaleWins'], 'fit wins winner'))
        rn = _2((npc := (lambda race, t: _pg('NPC_', record('NPC_', 2048, [_sz('FULL', t), sub('RNAM', U32(race))], compress=True))))(291, 'Mistman'),
            npc(6994627, '迷霧人'))
        renamed = _mp('Tr/Translated.esp')
        _mp('Tr/Same.esp').rename(renamed)
        ae(_jt('["STALE",1,0,"STALE"]'), (rn['fit'], sub2(rn, 'counts', 'content_differences'), sub2(rn, 'counts', 'new_records')['retyped'],
            tr.translation_fit(_mp('Base/Same.esp'), renamed)['fit']))
        for kind in _jl('["ENCH","AVIF","LSCR","RACE","CLAS"]'):
            rk = _2((var := (lambda t, d, c=False: _pg(kind, record(kind, 2048, [_sz('FULL', t), _sz('DESC', t), sub('DATA', d)], compress=c))))('Name',
                b'\x01'), var('名稱', b'\x02', True))
            ae(_jt('["MATCH","STALE",1]'), (_2(var('Name', b'\x01'), var('名稱', b'\x01', True))['fit'], rk['fit'],
                sub2(rk, 'counts', 'content_differences')))
        for name in _jl('["DynDOLOD.esm","DynDOLOD.esp","Occlusion.esp"]'):
            _t0('Base', name, _1(_0(2048, FULL='Iron Sword')))
            _t0('Tr', name, _1(_0(2048, FULL='鐵劍')))
            at('MATCH' != tr.translation_fit(_mp('Base') / name, _mp('Tr') / name)['fit'])

    def test_harvest_and_dictionary_validation(self):
        self.m1('Base', 'Same.esp', self.plugin((_0 := self.weap)(2048, FULL='Iron Sword'), _0(2049, FULL='Axe'), _0(2050, FULL='Heals <mag> points'),
            _0(2051, FULL='Iron_Sword_Name'), _0(2052, FULL='Same name'), _0(2053, FULL='Shared')))
        self.mod('T1', {'Same.esp': self.plugin(_0(2048, FULL='鐵劍'), _0(2049, FULL='斧'), _0(2050, FULL='治療點數'), _0(2051, FULL='鐵劍名'),
            _0(2052, FULL='Same name'), _0(2053, FULL='共用')),
            'Interface/Translations/Ui_english.txt': b'\xff\xfe$\x00A\x00\t\x00H\x00e\x00l\x00l\x00o\x00\r\x00\n\x00$\x00B\x00\t\x00O\x00K\x00\r\x00\n\x00'})
        self.mod('T2', {'Same.esp': self.plugin(_0(2049, FULL='斧頭'), _0(2053, FULL='共用')),
            'Interface/Translations/Ui_chinese.txt': b'\xff\xfe$\x00A\x00\t\x00`O}Y\r\x00\n\x00$\x00B\x00\t\x00\xbax\x9a[\r\x00\n\x00'})
        self.profile(_jl('["T2","T1","Base"]'), ['Same.esp'])
        harv = _f15(_sp(self.ctx))
        ae(_jt('[{"Iron Sword":"鐵劍","Shared":"共用","Hello":"你好","OK":"確定"},{"Axe":{"斧":1,"斧頭":1}},1]'),
            (*gv(harv, 'entries conflicts'), sub2(harv, 'sources', 'placeholder_mismatch')))
        at(sub2(harv, 'sources', 'plugin_copies_identifier_skipped') >= 1 and sub2(harv, 'sources', 'interface_pairs') >= 2)
        self.m1('A', 'A.esp', self.plugin(_0(2048, FULL='Iron Sword')))
        self.m1('P', 'P.esp', _plg('[[["G","WEAP",[["WEAP",2048,[["Z","FULL","鐵劍"]]]]]],{"masters":["A.esp"]}]'))
        self.profile(['P', 'A'], ['A.esp', 'P.esp'])
        _eq({'Iron Sword': '鐵劍'}, 1, _jl('{"a":"手","b":"乙"}'), (harv2 := _f15(_sp(self.ctx)))['entries'], sub2(harv2, 'sources', 'load_order_pairs'),
            tr.merge_dictionary({'a': '手'}, _jl('{"a":"甲","b":"乙"}')))
        usable, rej = tr.usable_dictionary(_jl('{"Iron Sword":"鐵劍","Keep <mag>":"保持","Simp":"铁剑","Plain":"plain","EGD_Hello":"你好"}'))
        u2, r2 = tr.usable_dictionary(_jl('{"双手武器剑":"雙手武器劍","铁剑":"铁剑","拮据":"拮据"}'))
        ae(_jt('[{"Iron Sword":"鐵劍"},{"Keep <mag>":"placeholders differ","Simp":"value is not Traditional Chinese","Plain":"value is not Traditional Chi'
            'nese","EGD_Hello":"key is not plain English or Simplified Chinese text"},{"双手武器剑":"雙手武器劍"},["铁剑","拮据"]]'), (usable, {r['en']: r['reason'] for r in rej}, u2, plk(r2, 'en')))
        wjson((p := (self.base / 'dict.json')), {'entries': {'a': '甲'}})
        _eq({'a': '甲'}, {}, tr.load_dictionary(p), tr.load_dictionary(self.base / 'absent.json'))
        wjson(p, {'entries': {'a': 1}})
        self.assertRaises(ValueError, tr.load_dictionary, p)
        ae([], tr.usable_dictionary(tr.load_dictionary(Path(tr.__file__).resolve().parents[1] / 'config/cht-dictionary.json'))[1])

    def test_fill_round_trip_determinism_masters_and_dialogue(self):
        _t2 = self.fill
        _t1 = self.weap
        _t0 = self.m1
        _t0('A', 'A.esp', _pg('WEAP', _t1(16779264, FULL='Iron Sword', DESC='Not in the dictionary') + record('WEAP', 16779265,
            [_sz('EDID', 'Packed'), _sz('FULL', 'Steel Sword'), sub('DNAM', b'\x07\x00\x00\x00'), _sz('DESC', 'Steel Sword')], compress=True,
            flags=32) + _t1(16779266, FULL='Unlisted'), masters=['M.esm']))
        _t0('M', 'M.esm', plugin_bytes([]))
        self.profile(['A', 'M'], ['M.esm', 'A.esp'])
        path = Path(sub2((res := _t2(_jl('{"Iron Sword":"鐵劍","Steel Sword":"鋼劍"}'))), 'files', 0)['path'])
        hdr = _ph(path)
        _eq(_jt('[1,2,3]'), _jt('[true,false,["M.esm","A.esp"],3]'), (len(res['files']), *gv(res, 'records strings')),
            gv(hdr, 'esl localized masters records'))
        ae({_jt('[2048,"FULL",0]'): b'\xe9\x90\xb5\xe5\x8a\x8d', _jt('[2048,"DESC",0]'): b'Not in the dictionary',
            _jt('[2049,"FULL",0]'): b'\xe9\x8b\xbc\xe5\x8a\x8d', _jt('[2049,"DESC",0]'): b'\xe9\x8b\xbc\xe5\x8a\x8d'},
            {(t[1], t[3], t[4]): t[5].rstrip(b'\x00') for t in _f6(path)['texts']})
        pos = len(_tes4_len((out := rbytes(path))))
        recs = {}
        while pos < len(out):
            if out[pos:pos + 4] == b'GRUP':
                pos += 24
                continue
            sz, fl, fid = _f3('<III', out, pos + 4)
            recs[fid], pos = ((fl, list(iter_subrecords(out[pos + 24:pos + 24 + sz]))), pos + 24 + sz)
        _eq(32, [b'EDID', b'FULL', b'DNAM', b'DESC'], b'\x07\x00\x00\x00', b'Packed\x00', b'Not in the dictionary\x00', sub2(recs, 16779265, 0),
            [k for k, _ in sub2(recs, 16779265, 1)], dict(sub2(recs, 16779265, 1))[b'DNAM'], dict(sub2(recs, 16779265, 1))[b'EDID'],
            dict(sub2(recs, 16779264, 1))[b'DESC'])
        _t0('A', 'A.esp', self.plugin(_t1(2048, FULL='Iron Sword'), _t1(2049, FULL='Iron Sword')))
        self.profile(['A'], ['A.esp'])
        f1 = _t2({'Iron Sword': '鐵劍'}, _sp(self.ctx))
        f2 = _t2({'Iron Sword': '鐵劍'}, _sp(self.ctx))
        again = _sp(self.ctx, extra=[(_f8, sub2(f1, 'files', 0)['path'])])
        ae((rbytes(sub2(f1, 'files', 0)['path']), {0, 1}, 2, 0, 100.0, 2), (rbytes(sub2(f2, 'files', 0)['path']), f1['filled'],
            *gv(again.report['overall'], 'CHT untranslated percent_cht overridden')))
        _t0('B', 'B.esp', self.plugin(_t1(2048, FULL='Iron Sword')))
        self.profile(['B', 'A'], ['A.esp', 'B.esp'])
        multi = _t2({'Iron Sword': '鐵劍'})
        _eq(2, _jl('[["A.esp"],["B.esp"]]'), len({Path(f['path']).name for f in multi['files']}), plk(multi['files'], 'masters'))
        _t0('A', 'A.esp',
            _plg('[[["G","DIAL",[["DIAL",2304,[["Z","FULL","Topic"]]],["G","\\u0001B\\u0000\\t\\u0000\\u0000",[["INFO",2305,[["Z","NAM1","Welcome, travell'
            'er"],["Z","RNAM","Greet"]]]],7]]]],{}]'))
        self.profile(['A'], ['A.esp'])
        dp = Path(sub2((dres := _t2({'Welcome, traveller': '歡迎，旅人'})), 'files', 0)['path'])
        ae((2, 1, 4, {('a.esp', 2304): 'DIAL', ('a.esp', 2305): 'INFO'}, {(2304, 'FULL'): b'Topic',
            (2305, 'NAM1'): b'\xe6\xad\xa1\xe8\xbf\x8e\xef\xbc\x8c\xe6\x97\x85\xe4\xba\xba', (2305, 'RNAM'): b'Greet'}),
            (*gv(dres, 'records strings'), _ph(dp)['records'], tr.plugin_index(dp)['overrides'],
            {(t[1], t[3]): t[5].rstrip(b'\x00') for t in _f6(dp)['texts']}))

    def test_refill_provenance_multifill_queue_orphan_and_localized_rebuild(self):
        _t2 = self._install_fill
        _t1 = self.m1
        _t0 = self.profile
        import modops_model_translate as mt
        s_mod = 'Warden of the Coast'
        s_plug = 'Warden.esp'
        full = 'The guiding crystal lantern shines.'
        desc = 'The traveller records the coastal journey.'
        f_zh = '指引水晶燈籠閃耀。'
        d_zh = '旅人記錄海岸旅程。'
        _t1(s_mod, s_plug, self.plugin(self.weap(2048, FULL=full, DESC=desc)))
        _t0([s_mod], [s_plug])
        init = (_0 := tr.scan_profile)((_cx := self.ctx))
        ae({s_mod}, plks(init.gaps, 'mod'))
        _t2((_1 := self.fill)({full: f_zh}, init), [s_mod], [s_plug])
        ae(([desc], [s_mod], [s_plug], s_mod, {full, desc}, 1, 1, False), (plk((scan := _0(_cx)).gaps, 'text'), plk(scan.gaps, 'mod'),
            plk(scan.gaps, 'plugin'), sub2(scan.parsed, sub2(scan.gaps, 0, 'parsed'), 'mod'), plks(scan.refill_gaps, 'text'),
            *gv(scan.report['overall'], 'untranslated CHT'), full in _f15(scan)['entries']))
        rp = Path(sub2((nxt := _1({full: f_zh, desc: d_zh}, scan)), 'files', 0)['path'])
        after = _0(_cx, extra=[(rp.name, rp)])
        ae(((2, {0}, [s_plug], s_mod, s_plug), [], 0, 2, {f_zh, d_zh}), ((*gv(nxt, 'strings filled'), _ph(rp)['masters'],
            sub2(nxt, 'files', 0)['source_mod'], sub2(nxt, 'files', 0)['source']), after.gaps, *gv(after.report['overall'], 'untranslated CHT'),
            {_f9(v) for *_, v in _f6(rp)['texts']}))
        for m, p, fl, ds, _, _ in (cases := _bx('["\\u0001T",["\\u0001T","Warden of the Coast","Warden.esp","The ancient chart shows an island.","An unread map sits on the desk.","古老海圖描'
            '繪一座島嶼。","未讀地圖放在桌上。"],["\\u0001T","Remiel","Remiel.esp","The silver compass moves gently.","A quiet voice echoes through the hall.","銀色羅盤'
            '輕輕轉動。","安靜的聲音迴盪在大廳中。"]]')):
            _t1(m, p, self.plugin(self.weap(2048, FULL=fl, DESC=ds)))
        _t0([x[0] for x in cases], [x[1] for x in cases])
        _t2(_1((prev_d := {fl: zh for _, _, fl, _, zh, _ in cases})), [x[0] for x in cases], [x[1] for x in cases])
        batches = mt._bounded_batches(mt._mod_todo((sc := _0(_cx)), known={}, index=_gi({})))
        at((plks(sc.gaps, 'mod'), plks(sc.gaps, 'text'), plks(sc.gaps, 'plugin'), {sub2(b, 0, 'mod') for b in batches}) == ({x[0] for x in cases},
            {x[3] for x in cases}, {x[1] for x in cases}, {x[0] for x in cases}) and all((len(plks(b, 'mod')) == 1 for b in batches)))
        _eq(2, 4, {x[1] for x in cases}, len((rebuilt := _1({**prev_d, **{ds: cht for _, _, _, ds, _, cht in cases}}, sc))['files']), rebuilt['strings'],
            plks(rebuilt['files'], 'source'))
        for it in rebuilt['files']:
            ae([it['source']], _ph(Path(it['path']))['masters'])
        _eq(0, [], sub2((proj := _0(_cx, extra=[(Path(i['path']).name, i['path']) for i in rebuilt['files']])).report, 'overall', 'untranslated'),
            proj.gaps)
        q_mod = 'Apothecary Plus'
        q_plug = 'Apothecary.esp'
        qf = 'The azure apothecary vessel shines.'
        qd = 'A traveller writes beside a waterfall.'
        qfz = '蔚藍藥劑容器閃耀。'
        qdz = '旅人在瀑布旁寫作。'
        _t1(q_mod, q_plug, self.plugin(self.weap(2048, FULL=qf, DESC=qd)))
        _t0([q_mod], [q_plug])
        loader = lambda _g, _p: mk('schema entries ambiguous sources', mt.SCHEMA, {}, {}, [])
        ae(2, mt.export_translation_queue(_cx, (queue := (self.base / 'translation-queue')), scan=(bef := _0(_cx)), official_loader=loader,
            report=lambda _: None)['strings'])
        _t2(_1({qf: qfz}, bef), [q_mod], [q_plug])
        mt._save_profile_dictionary(self.pf(mt.LEARNED_FILE), {qf: qfz})
        live = _0(_cx)
        _eq([(qd, q_mod)], [qd], [gv(g, 'text mod') for g in live.gaps], plk(mt._queue_plan(_cx, _cx.profile_dir, scan=live,
            official_loader=loader)['todo'], 'en'))
        wjson(queue / 'out/00001.json', {qf: '不應覆寫已存在譯文。', qd: qdz}, ensure_ascii=False)
        imp = mt.import_translation_answers(_cx, queue, scan=live, official_loader=loader, report=lambda _: None)
        ref = _1((lrn := tr.load_dictionary(self.pf(mt.LEARNED_FILE))), live)
        aft = _0(_cx, extra=[(Path(sub2(ref, 'files', 0)['path']).name, sub2(ref, 'files', 0)['path'])])
        _eq(_jt('[1,1,0,0,0]'), qfz, qdz, 2, [q_plug], [], 0, gv(imp, 'accepted covered gone malformed rejected'), lrn[qf], lrn[qd], ref['strings'],
            _ph(Path(sub2(ref, 'files', 0)['path']))['masters'], aft.gaps, sub2(aft.report, 'overall', 'untranslated'))
        _t1('Original', 'Original.esp',
            _plg('[[["G","WRLD",[["WRLD",2048,[["Z","FULL","World"]]],["G","\\u0001B\\u0000\\b\\u0000\\u0000",[["CELL",2049,[["Z","FULL","Room"]]],["G","'
            '\\u0001B\\u0001\\b\\u0000\\u0000",[["G","\\u0001B\\u0001\\b\\u0000\\u0000",[["REFR",2050,[["Z","FULL","Marker"]]]],8]],6]],1]]]],{}]'))
        _t0(['Original'], ['Original.esp'])
        _eq(2, 1, (fc := _1({'Room': '房間'}))['records'], fc['strings'])
        _t2(fc, ['Original'], ['Original.esp'])
        ref_c = _0(_cx, extra=[(Path(sub2((reb_c := _1(_jl('{"Room":"房間","Marker":"標記"}'), (sc_c := _0(_cx)))), 'files', 0)['path']).name,
            sub2(reb_c, 'files', 0)['path'])])
        _eq('Original', self.mp('Original/Original.esp'), True, _jt('[2,["Original.esp"],[]]'), {'World'}, 2,
            next((g['mod'] for g in sc_c.gaps if g['text'] == 'Marker')), sc_c.fill_record_winners['original.esp', 2049],
            'Room' in plks(sc_c.refill_gaps, 'text'), (reb_c['strings'], _ph(Path(sub2(reb_c, 'files', 0)['path']))['masters'],
            sub2(reb_c, 'skipped', 'records')), plks(ref_c.gaps, 'text'), sub2(ref_c.report, 'overall', 'CHT'))
        ghost = 'The abandoned silver monument shines.'
        _t1(_f1, _f8, _p1('WEAP', 2048, [_sz('FULL', ghost)], masters=['NotInstalled.esp']))
        _t0([_f1], [_f8])
        ae(_jt('[[],[],1,{},[]]'), ((sc_o := _0(_cx)).gaps, sc_o.refill_gaps, sub2(sc_o.report, 'overall', 'unresolved'), _f15(sc_o)['entries'],
            _1({ghost: '被遺棄的銀色紀念碑閃耀。'}, sc_o)['files']))
        hd = 'A silver leaf falls slowly.'
        htr = {(hf := 'The gentle amber flower glows.'): '溫柔琥珀色花朵發光。', hd: '銀色葉片緩緩飄落。'}
        self.mod('Herbs',
            {'Herbs.esp': _plg('[[["G","WEAP",[["WEAP",2048,[["FULL","\\u0001B\\u0007\\u0000\\u0000\\u0000"]]],["WEAP",2049,[["FULL","\\u0001B\\b\\u0000\\u0000\\u0000"]'
            ']]]]],{"localized":true}]'), 'Strings/Herbs_english.STRINGS': strings_file([(7, hf), (8, hd)])})
        _t0(['Herbs'], ['Herbs.esp'])
        _eq([], 1, (hprev := _1({hf: htr[hf]}))['files'], hprev['strings'])
        _t2(hprev, ['Herbs'], ['Herbs.esp'])
        href = _1(htr, (hcur := _0(_cx)))
        haft = _0(_cx, extra_resources=[((newest := sub2(href, 'resource_files', 0))['relative'], newest['path'])])
        _eq([hd], ['Herbs'], False, _jt('[0,2,"Herbs"]'), {7: z(htr[hf])[:-1], 8: z(htr[hd])[:-1]}, [], 0, plk(hcur.gaps, 'text'), plk(hcur.gaps, 'mod'),
            hf in _f15(hcur)['entries'], (len(href['files']), href['strings'], newest['source_mod']), _f2(rbytes(newest['path']), 'strings'), haft.gaps,
            sub2(haft.report, 'overall', 'untranslated'))

    def test_nested_cells_malformed_records_and_edge_cases(self):
        _t0 = self.plugin
        _s0 = self.weap
        _mp = self.mp
        pid = 16779264
        eid = 2049
        rid = 16779268
        world = record('WRLD', (wid := 2048), [_sz('FULL', 'World'), sub('WNAM', b'\x00\t\x00\x00')], compress=True)
        ext = record('CELL', eid, [_sz('FULL', 'Exterior cell'), sub('XCLC', _pk('<ii', -33, 65))])
        marker = lambda fid, t: record('REFR', fid, [sub('NAME', b'\x00\t\x00\x00'), sub('XMRK', b''), _sz('FULL', t), sub('DATA', b'\x00' * 24)])
        stamped = lambda lbl, c, k=0: (d := group(lbl, c, k))[:16] + b'\x11"3DUfw\x88' + d[24:]
        blocks = stamped(b'\x04\x00\x00\x00', stamped(b'T\x00\x00\x00', record('CELL', rid, [_sz('FULL', 'Room'), sub('DATA', b'\x01\x00')],
            compress=True) + record('CELL', 16779269, [_sz('FULL', 'Untouched room')]), 3), 2)
        children = record('CELL', pid, [_sz('FULL', 'Persistent cell'), sub('DATA', b'\x00\x00')]) + stamped(U32(pid),
            stamped(U32(pid), marker(16779265, 'Gate') + marker(16779270, 'Untouched marker'), 8), 6)
        ext_br = ext + stamped(U32(eid), stamped(U32(eid), marker(16779266, 'Inn'), 9) + stamped(U32(eid), marker(16779267, 'Tower'), 10), 6)
        source = plugin_bytes([group('STAT', b'\xff' * 40), stamped(b'CELL', blocks),
            stamped(b'WRLD', world + stamped(U32(wid), children + stamped(_pk('<hh', 2, -2), stamped(_pk('<hh', 8, -5), ext_br, 5), 4), 1))],
            masters=['Base.esm'])
        (_0 := self.m1)('Base', 'Base.esm', plugin_bytes([]))
        _0('A', 'A.esp', source)
        (_2 := self.profile)(['A', 'Base'], ['Base.esm', 'A.esp'])
        res = (_1 := self.fill)((d_map := _jl('{"Room":"房間","Persistent cell":"固定區域","Gate":"大門","Inn":"旅店","Tower":"高塔"}')))
        data = rbytes((path := Path(sub2(res, 'files', 0)['path'])))
        records = {}
        groups = []

        def inspect(start, end, ancestry=()):
            cur = start
            while cur < end:
                hdr = data[cur:cur + 24]
                ln = _f3('<I', data, cur + 4)[0]
                if hdr[:4] == b'GRUP':
                    lim = cur + ln
                    cp = ancestry + ((_f3('<I', hdr, 12)[0], hdr[8:12]),)
                    at(lim <= end and hdr[16:24] == b'\x11"3DUfw\x88')
                    groups.append(cp)
                    inspect(cur + 24, lim, cp)
                else:
                    lim = cur + 24 + ln
                    af((fid := _f3('<I', hdr, 12)[0]) in records)
                    records[fid] = (ancestry, data[cur:lim])
                cur = lim
            ae(end, cur)
        inspect(len(_tes4_len(data)), len(data))
        ep = (wp := ((0, b'WRLD'), (1, U32(wid)))) + ((4, _pk('<hh', 2, -2)), (5, _pk('<hh', 8, -5)))
        ae((_bx('["\\u0001T",["\\u0001T",0,"\\u0001BCELL"],["\\u0001T",2,"\\u0001B\\u0004\\u0000\\u0000\\u0000"],["\\u0001T",3,"\\u0001BT\\u0000\\u0000\\'
            'u0000"]]'), wp, wp + ((6, U32(pid)), (8, U32(pid))), ep, ep + ((6, U32(eid)), (9, U32(eid))), ep + ((6, U32(eid)), (10, U32(eid))), world, ext, 7, 5, 7 + len(groups), ['Base.esm', 'A.esp']), (sub2(records, rid, 0), sub2(records, pid, 0), sub2(records, 16779265, 0), sub2(records, eid, 0), sub2(records, 16779266, 0), sub2(records, 16779267, 0), sub2(records, wid, 1), sub2(records, eid, 1), *gv(res, 'records strings'), _ph(path)['records'], _ph(path)['masters']))
        for fid in _jl('[16779265,16779266,16779267]'):
            pl = dict(iter_subrecords(sub2(records, fid, 1)[24:]))
            _eq(b'\x00\t\x00\x00', b'\x00' * 24, pl[b'NAME'], pl[b'DATA'])
        aft = _sp(self.ctx, extra=[(path.name, path)])
        _eq(source, data, 5, {'World', 'Exterior cell', 'Untouched room', 'Untouched marker'}, rbytes(self.ctx.mo2 / 'mods/A/A.esp'),
            rbytes(sub2(_1(d_map), 'files', 0)['path']), sub2(aft.report, 'overall', 'CHT'), plks(aft.gaps, 'text'))
        shutil.rmtree((bs := self.base) / 'out', ignore_errors=True)
        for bad_src in (group('WRLD', group(b'\x00\x08\x00\x00', (c_rec := record('CELL', 2049, [_sz('FULL', 'Cell')])), 1)),
            group('WRLD', (w_rec := record('WRLD', 2048, [_sz('FULL', 'World')])) + group(b'\x00\x08\x00\x00',
            c_rec + group(b'\x99\t\x00\x00', group(b'\x99\t\x00\x00', (m_rec := record('REFR', 2050, [_sz('FULL', 'Marker')])), 9), 6), 1)),
            group('WRLD', w_rec + group(b'\x00\x08\x00\x00', c_rec + group(b'\x01\x08\x00\x00', group(b'\x99\t\x00\x00', m_rec, 9), 6), 1))):
            _0('A', 'A.esp', plugin_bytes([bad_src]))
            _2(['A'], ['A.esp'])
            with self.assertRaises(ValueError):
                _1(_jl('{"Cell":"區域","Marker":"標記"}'))
            af((bs / 'out').exists())
        self.mod('L', {'L.esp': _plg('[[["G","WEAP",[["WEAP",2048,[["FULL","\\u0001B\\u0001\\u0000\\u0000\\u0000"]]]]]],{"localized":true}]'),
            'Strings/L_english.STRINGS': strings_file([(1, 'Iron Sword')])})
        _0('C', 'C.esp',
            _plg('[[["G","CELL",[["G","\\u0001B\\u0000\\u0000\\u0000\\u0000",[["G","\\u0001B\\u0000\\u0000\\u0000\\u0000",[["CELL",2048,[["Z","FULL","Iron'
            ' Sword"]]]],3]],2]]]],{}]'))
        _0('N', 'N.esp', _t0(_s0(2048, FULL='No entry')))
        _2(_jl('["N","C","L"]'), _jl('["L.esp","C.esp","N.esp"]'))
        r_lc = _1({'Iron Sword': '鐵劍'})
        ae((1, b'\xe9\x90\xb5\xe5\x8a\x8d', {1: b'\xe9\x90\xb5\xe5\x8a\x8d\x00'[:-1]}, {}, {}, 1),
            (len(r_lc['files']), sub2(_f6(Path(sub2(r_lc, 'files', 0)['path'])), 'texts', 0)[5].rstrip(b'\x00'),
            _f2(rbytes(bs / 'out/Strings/L_english.STRINGS'), 'strings'), *gv(r_lc['skipped'], 'localized unsupported_record no_dictionary_entry')))
        shutil.rmtree(bs / 'out')
        bad = _pg('WEAP', b'WEAP' + _pk('<IIIIHH', len((body := (_sz('FULL', 'Iron Sword') + b'\x01'))), 0, 2048, 0, 44, 0) + body + _s0(2049,
            FULL='Steel Sword'))
        good = _t0(_s0(2048, FULL='Steel Sword'))
        _0('A', 'A.esp', bad)
        _0('B', 'B.esp', good)
        _2(['B', 'A'], ['A.esp', 'B.esp'])
        with self.assertRaises(tr.PluginError) as caught:
            _1(_jl('{"Iron Sword":"鐵劍","Steel Sword":"鋼劍"}'))
        at((all((n in str(caught.exception) for n in ('A.esp', '00000800', str(len(_tes4_len(bad)) + 24)))) and (not (bs / 'out').exists()))
            and (good, bad) == (rbytes(_mp('B/B.esp')), rbytes(_mp('A/A.esp'))))
        for last_text, is_loc in (([sub('FULL', b'\x00')], False), ([], False), ([sub('FULL', b'\x00\x00\x00\x00')], True)):
            _0('A', 'A.esp', _t0(record('WEAP', 2048, [_sz('FULL', 'Iron Sword'), _sz('DESC', 'Old description'), sub('DATA', b'\x01' * 10)])))
            _0('B', 'B.esp', _t0(record('WEAP', 2048, [*last_text, sub('DATA', b'\t' * 10)]), masters=['A.esp'], localized=is_loc))
            _2(['B', 'A'], ['A.esp', 'B.esp'])
            rf = _1(_jl('{"Iron Sword":"鐵劍","Old description":"舊說明"}'), (sc := _sp(self.ctx)))
            at((sc.gaps, sub2(sc.report, 'overall', 'overridden'), *gv(rf, 'files strings')) == _jt('[[],2,[],0]') and b'\t' * 10 in rbytes(_mp('B/B.esp')))
        _0('A', 'A.esp', plugin_bytes([group('WRLD', record('WRLD', 2048, [_sz('FULL', 'World'), sub('DATA', b'\x01')]) + group(b'\x00\x08\x00\x00',
            record('CELL', 2049, [_sz('FULL', 'Room'), sub('DATA', b'\x00')]), 1)), group('WEAP', _s0(2050, FULL='Steel Sword'))]))
        _0('B', 'B.esp', _plg('[[["G","WRLD",[["WRLD",2048,[["DATA","\\u0001B\\t"]]]]]],{"masters":["A.esp"]}]'))
        _2(['B', 'A'], ['A.esp', 'B.esp'])
        p_rn = Path(sub2((rn := _1(_jl('{"Room":"房間","Steel Sword":"鋼劍"}'))), 'files', 0)['path'])
        parent_data = tr._open_plugin(p_rn, lambda mm, sz: next((dict(iter_subrecords(tr._record_body(mm, pos, end, fl)))[b'DATA'] for pos, k, fl, fm, end,
            _ in tr.iter_records(mm, sz, tr.read_tes4(mm, sz)['start']) if k == b'WRLD' and fm == 2048)))
        _eq((3, 2), {('a.esp', 2048): 'WRLD', ('a.esp', 2049): 'CELL', ('a.esp', 2050): 'WEAP'}, [], b'\t', False, gv(rn, 'records strings'),
            tr.plugin_index(p_rn)['overrides'], sub2(rn, 'skipped', 'records'), parent_data,
            'Room' in plks(_sp(self.ctx, extra=[(p_rn.name, p_rn)]).gaps, 'text'))
        hdr_b = sub('HEDR', b'\x9a\x99\xd9?\x00\x00\x00\x00\x00\x08\x00\x00') + sub('MAST', (raw_m := b'M\xe9tal.esm\x00\x00')) + sub('DATA', b'\x00' * 8)
        acc_src = b'TES4' + _pk('<IIIIHH', len(hdr_b), 0, 0, 0, 44, 0) + hdr_b + group('WEAP', _s0(16779264, FULL='Iron Sword'))
        _0('M', 'Métal.esm', plugin_bytes([]))
        _0('A', 'Mód.esp', acc_src)
        _2(['A', 'M'], ['Métal.esm', 'Mód.esp'])
        p_acc = Path(sub2(_1({'Iron Sword': '鐵劍'}), 'files', 0)['path'])
        _eq([raw_m, b'M\xf3d.esp\x00'], {('mód.esp', 2048): 'WEAP'}, acc_src, [pl for t,
            pl in iter_subrecords(_tes4_len(rbytes(p_acc))[24:]) if t == b'MAST'], tr.plugin_index(p_acc)['overrides'], rbytes(_mp('A/Mód.esp')))
        _0('A', '中文.esp', _t0(_s0(2048, FULL='Iron Sword')))
        _0('B', 'B.esp', _t0(_s0(2048, FULL='Steel Sword')))
        _2(['B', 'A'], ['中文.esp', 'B.esp'])
        p_un = Path(sub2((r_un := _1(_jl('{"Iron Sword":"鐵劍","Steel Sword":"鋼劍"}'))), 'files', 0)['path'])
        ae(_jt('[["B.esp"],["中文.esp"],["B.esp"],"鋼劍"]'), (plk(r_un['files'], 'source'), plk(sub2(r_un, 'skipped', 'records'), 'plugin'),
            _ph(p_un)['masters'], _f9(sub2(_f6(p_un), 'texts', 0)[5])))

    def _final_after_fill(self, dictionary, mods, plugins):
        self._install_fill((res := self.fill(dictionary)), mods, plugins)
        with pn(tr, 'load_dictionary', lambda _p: dict(dictionary)):
            return (res, fs.verify_final_winners(self.ctx, glyphs=None))

    def test_ui_key_overrides_pass_fill_and_final_scan(self):
        rel = 'Interface/Translations/skyui_se_english.txt'
        cht = _jl('{"Back":"返回","Magnitude":"大小","Mask":"面具"}')
        rows = lambda *v: b'\xff\xfe' + ''.join((f'{k}\t{x}\r\n' for k, x in zip(_jt('["$Back","$Backpack","$MAGNITUDE","$Mask","$NAME"]'),
            v))).encode('utf-16-le')
        fixed = _jl('["返回","背包","強度","面具"]')
        for source in _bx('["\\u0001T",["\\u0001T","返回","返回","大小","麵具","姓名"],["\\u0001T","Back","Back","Magnitude","Mask","姓名"]]'):
            self.mod('UI', {rel: rows(*source), 'Interface/Translations/other_english.txt': rows(*source)})
            self.profile(['UI'], [])
            res, final = self._final_after_fill(cht, ['UI'], [])
            _eq({'skyui_se_english.txt': [*fixed, '姓名'], 'other_english.txt': _jl('["返回","返回","大小","面具","姓名"]')}, (True, []),
                {Path(r['path']).name: list(tr.parse_translation_txt(Path(r['path'])).values()) for r in res['resource_files']},
                gv(final, 'ok gate_problems'))
            put(self.mp(_f1) / rel, rows('返回', '上一步', '強度', '面具', '姓名'))
            with pn(tr, 'load_dictionary', lambda _p: dict(cht)):
                bad = fs.verify_final_winners(self.ctx, glyphs=None)
            at(any(('UNVERIFIED_FILL_OVERRIDE: 1 ' in p for p in bad['gate_problems'])), bad['gate_problems'])
            shutil.rmtree(self.mp(_f1))

    def test_camel_case_item_names_are_english_and_other_ids_stay(self):
        items = _jt('["CONT","DOOR","FURN","MISC","WEAP"]')
        recs = [(rt,
            'TestChest') for rt in items] + list((ids := _bx('["\\u0001T",["\\u0001T","QUST","DialogueHassan"],["\\u0001T","ARMO","NetchSkin"],["\\u0001T","NPC_","TestActor"],["\\u0001T","MGEF","Fir'
            'eEffect"],["\\u0001T","CONT","Test_Chest"],["\\u0001T","CONT","Chest01"],["\\u0001T","WEAP","zzEditorID"],["\\u0001T","CONT","NPC"],["\\'
            'u0001T","BOOK","TestBook"]]')))
        self.m1('Camel', 'Camel.esp', plugin_bytes([group(rt, record(rt, 2048 + i, [_sz('EDID', f'Id{i}'), _sz('FULL', name)])) for i,
            (rt, name) in enumerate(recs)]))
        self.profile(['Camel'], ['Camel.esp'])
        scan = _sp((_cx := self.ctx))
        _eq({(rt, 'TestChest', 'EN') for rt in items}, {x for x in ids if x[1] != 'NPC'},
            {gv(g, 'record text class') for g in scan.gaps if g['text'] != 'NPC'}, {gv(r, 'record text') for r in scan.plugin_nonprose['camel.esp']})
        at(sub2(fs.verify_final_winners(_cx, glyphs=None, scan=scan), 'counts', 'english_left') >= len(items))
        res, final = self._final_after_fill(_jl('{"TestChest":"測試箱","NPC":"人物","DialogueHassan":"哈桑對話"}'), ['Camel'], ['Camel.esp'])
        _eq({'測試箱', '人物'}, _jt('[0,true,[]]'), {_f9(t[5]) for f in res['files'] for t in _f6(Path(f['path']))['texts']},
            (sub2(final, 'counts', 'english_left'), *gv(final, 'ok gate_problems')))
        self.mod('LocCamel',
            {'LocCamel.esp': _plg('[[["G","WEAP",[["WEAP",2048,[["FULL","\\u0001B\\u0001\\u0000\\u0000\\u0000"]]]]],["G","FURN",[["FURN",2049,[["FULL","\\u0001B\\u0002\\u0'
            '000\\u0000\\u0000"]]]]]],{"localized":true}]'), 'Strings/LocCamel_english.STRINGS': strings_file(_bx('[["\\u0001T",1,"FXdustDropWEP"],["\\u0001T",2,"WriteOnTable"]]'))})
        self.profile(['LocCamel'], ['LocCamel.esp'])
        lscan = _sp(_cx)
        _eq([], 0, [g for g in lscan.gaps if g['text'] in {'FXdustDropWEP', 'WriteOnTable'}],
            sub2(fs.verify_final_winners(_cx, glyphs=None, scan=lscan), 'counts', 'english_left'))

    def test_todo_and_cht_pipeline_flows(self):
        _t0 = self.mod
        (_1 := self.m1)('A', 'A.esp', (_4 := self.plugin)((_0 := self.weap)(2048, FULL='Iron Sword'), _0(2049, FULL='Repeated'), _0(2050, FULL='Repeated'),
            _0(2051, FULL='Poison')))
        _1('B', 'B.esp', _4(_0(2304, FULL='Elsewhere')))
        (_2 := self.profile)(['B', 'A'], ['A.esp', 'B.esp'])
        a = sub2((todo := tr.cht_todo((res := self.fill({'Iron Sword': '鐵劍'}))['scan'], res['filled'], {'Iron Sword': '鐵劍'})), 'mods', 0)
        _eq(_jt('[["A","B"],4,3]'), (3, 2), ['Repeated', 'Poison'], 2,
            _jl('{"surface":"plugin_text","plugin":"A.esp","formid":"a.esp:000801","record":"WEAP","subrecord":"FULL"}'),
            (plk(todo['mods'], 'mod'), *gv(todo, 'strings unique')), gv(a, 'strings unique'), plk(a['entries'], 'text'), sub2(a, 'entries', 0)['count'],
            sub2(a, 'entries', 0)['context'])
        _t0('L', {'L.esp': (loc := _plg('[[["G","WEAP",[["WEAP",2048,[["FULL","\\u0001B\\u0001\\u0000\\u0000\\u0000"]]]]]],{"localized":true}]')),
            'Strings/L_english.STRINGS': strings_file([(1, 'Localized text')])})
        _1('A', 'A.esp', _4(_0(2048, FULL='Rare'), _0(2049, FULL='Often'), _0(2050, FULL='Often'), _0(2051, FULL='Known')))
        _1('Skipme 1.0', 'S.esp', _4(_0(2304, FULL='Skipped mod text')))
        _2(_jl('["Skipme 1.0","A","L"]'), _jl('["L.esp","A.esp","S.esp"]'))
        batches = tr.todo_batches(_sp((_cx := self.ctx)), known={'Known'}, skip_mods=('Skipme',), size=2, index=_gi({'Rare': '稀有'}))
        _eq(_jl('[["Often","Rare"],["Localized text"]]'), 2, 'WEAP.FULL A.esp', [plk(b, 'en') for b in batches], sub2(batches, 0, 0)['count'],
            sub2(batches, 0, 0)['where'])
        _t0('L', {'L.esp': loc, 'Strings/L_english.STRINGS': strings_file([(1, 'Iron Sword')])})
        _2(['L'], ['L.esp'])
        ae(0, tr.cht_todo((r_loc := self.fill({'Iron Sword': '鐵劍'}))['scan'], r_loc['filled'], {'Iron Sword': '鐵劍'})['strings'])
        _t0('A', {'A.esp': _4(_0(2048, FULL='Debug room'), _0(2049, FULL='Old Inn'), _0(2050, FULL='zzEditorID')),
            'Interface/Translations/UI_english.txt': '\ufeff$One\tDebug room\n$Two\tOld Inn\n'.encode('utf-16-le')})
        _t0('L', {'L.esp': loc, 'Strings/L_english.STRINGS': strings_file([(1, 'Old Inn')])})
        _2(['L', 'A'], ['A.esp', 'L.esp'])
        put((hand := ((bs := self.base) / 'hand.json')), '{"entries":{}}')
        p_res = (_3 := _f14)(_cx, bs / 'pipeline', hand, excluded_texts={'Debug room'})
        ae((_jl('{"strings":2,"unique":1}'), _jl('{"localized_strings":1,"plugin_text":1,"translation_txt":1}'), (3, 2), {'Old Inn'}, 1, ['Debug room'],
            False), (*gv((p_todo := rjson(bs / 'pipeline/cht-todo.json')), 'excluded surfaces'), gv(p_todo, 'strings unique'),
            {e['text'] for m in p_todo['mods'] for e in m['entries']}, sub2(p_res, 'coverage', 'after')['ID'], sub2(p_res, 'inputs', 'excluded_texts'),
            p_res['inputs'] == tr.cht_pipeline_inputs(_cx, hand)))
        _1('Base', 'A.esp',
            (d_src := _plg('[[["G","DIAL",[["DIAL",2048,[["Z","FULL","Topic"]]],["G","\\u0001B\\u0000\\b\\u0000\\u0000",[["INFO",2049,[["Z","NAM1","干部门"]]]],7]]]],{'
            '}]')))
        _t0('Patch',
            {'Patch.esp': _plg('[[["G","DIAL",[["DIAL",2048,[["FULL","\\u0001B\\b\\u0000\\u0000\\u0000"]]]]]],{"masters":["A.esp"],"localized":true}]'),
            'Strings/Patch_english.STRINGS': strings_file([(9, '主題')])})
        _2(['Base', 'Patch'], ['A.esp', 'Patch.esp'])
        lp_res = _3(_cx, bs / 'lp-pipe', hand)
        lp_todo = rjson(bs / 'lp-pipe/cht-todo.json')
        _eq(1, 1, 1, {'winning parent localized FULL ID 8 is unavailable': 1}, [('干部门', 'CHS')], d_src, sub2(lp_res, 'coverage', 'before')['CHS'],
            sub2(lp_res, 'coverage', 'after')['CHS'], sub2(lp_res, 'todo', 'strings'), sub2(lp_res, 'fill', 'skipped')['by_reason'],
            [gv(e, 'text class') for m in lp_todo['mods'] for e in m['entries']], rbytes((_mp := self.mp)('Base/A.esp')))
        npc_plug = 'NPC Appearances Local.esp'
        targets = _bx('[["\\u0001T",989769,"矮人高级炼金术士护手","矮人高階煉金術士護手",101,"矮人短稱"],["\\u0001T",285664,"精灵高级炼金术士护手","精靈高階煉金術士護手",102,"精靈短稱"],["\\u0001T",1060195,"'
            '翠琉璃高级毁灭护甲","玻璃岩高階毀滅護甲",103,"琉璃短稱"]]')
        _t0('NPC Data', {npc_plug: (npc_src := _pg('NPC_', b''.join((record('NPC_', fid,
            [_sz('EDID', f'Npc_{i}'), _sz('FULL', src), sub('SHRT', U32(sid)), sub('RNAM', U32(1280 + i)), sub('ACBS', bytes((i + 1, 2, 3, 4))),
            sub('ZZZZ', bytes((9, 8, 7, i)))], compress=True) for i, (fid, src, _, sid, _) in enumerate(targets))), localized=True)),
            'Strings/NPC Appearances Local_english.STRINGS': strings_file([(s, sh) for _, _, _, s, sh in targets]),
            'Strings/NPC Appearances Local_english.DLSTRINGS': strings_file([(s, f'Wrong {s}') for _, _, _, s, _ in targets], 'dlstrings')})
        _2(['NPC Data'], [npc_plug])
        src_path = _mp('NPC Data') / npc_plug
        wjson((npc_hand := (bs / 'npc-hand.json')), {'entries': {s: t for _, s, t, _, _ in targets}})

        def check_npc(sc, path):
            ae([], (parsed := _f6(path))['errors'])
            vals = {(oid, sr, occ): _f9(v) for _, oid, k, sr, occ, v in parsed['texts'] if k == 'NPC_' and sr in {'FULL', 'SHRT'}}
            for fid, _, tgt, _, sh in targets:
                _eq(path, tgt, sh, sc.record_winners[npc_plug.casefold(), fid], vals[fid, 'FULL', 0], vals[fid, 'SHRT', 0])
        n1_path = Path(sub2(sub2((n1 := _3(_cx, bs / 'npc-1', npc_hand)), 'fill', 'files'), 0, 'path'))
        check_npc(n1['scan_after'], n1_path)
        _eq(_jt('[3,0,0,{},false]'), npc_nontext_payloads(src_path), npc_src, (sub2(n1, 'coverage', 'before')['CHS'], sub2(n1, 'coverage', 'after')['CHS'],
            sub2(n1, 'todo', 'strings'), sub2(n1, 'fill', 'skipped')['by_reason'], _ph(n1_path)['localized']), npc_nontext_payloads(n1_path),
            rbytes(src_path))
        n1_plugins, _ = self._install_fill(n1['fill'], ['NPC Data'], [npc_plug])
        n2_path = Path(sub2(sub2((n2 := _3(_cx, bs / 'npc-2', npc_hand)), 'fill', 'files'), 0, 'path'))
        check_npc(n2['scan_after'], n2_path)
        _eq(n1_plugins, _jt('[0,0,0]'), npc_nontext_payloads(src_path), npc_src,
            {Path(i['path']).name.casefold(): rbytes(i['path']) for i in sub2(n2, 'fill', 'files')},
            (sub2(n2, 'coverage', 'before')['CHS'], sub2(n2, 'coverage', 'after')['CHS'], sub2(n2, 'todo', 'strings')), npc_nontext_payloads(n2_path),
            rbytes(src_path))
        _mp('NPC Data/Strings/NPC Appearances Local_english.STRINGS').unlink()
        _1('NPC Data', npc_plug,
            (bad_npc := _plg('[[["G","NPC_",[["NPC_",989769,[["Z","FULL","矮人高级炼金术士护手"],["SHRT","\\u0001BM\\u0000\\u0000\\u0000"],["RNAM","\\u0001B\\u0000\\u0005\\u000'
            '0\\u0001"]]]]]],{"localized":true}]')))
        _2(['NPC Data'], [npc_plug])
        _eq(1, 1, 1, [], {'SHRT ID 77: localized resource unavailable': 1}, bad_npc,
            sub2((rm := _3(_cx, bs / 'npc-miss', npc_hand)), 'coverage', 'before')['CHS'], sub2(rm, 'coverage', 'after')['CHS'],
            sub2(rm, 'todo', 'strings'), sub2(rm, 'fill', 'files'), sub2(rm, 'fill', 'skipped')['by_reason'], rbytes(src_path))
        _1('Weapons', 'Localized Weapon.esp', (w_src := _plg('[[["G","WEAP",[["WEAP",2048,[["Z","FULL","铁剑"]]]]]],{"localized":true}]')))
        _2(['Weapons'], ['Localized Weapon.esp'])
        wjson((wh := (bs / 'wh.json')), {'entries': {'铁剑': '鐵劍'}})
        _eq(1, 1, 1, [], {'localized inline record type not audited': 1}, w_src, sub2((rw := _3(_cx, bs / 'unsup-loc', wh)), 'coverage', 'before')['CHS'],
            sub2(rw, 'coverage', 'after')['CHS'], sub2(rw, 'todo', 'strings'), sub2(rw, 'fill', 'files'), sub2(rw, 'fill', 'skipped')['by_reason'],
            rbytes(_mp('Weapons/Localized Weapon.esp')))
        _1('Base', 'A.esp', _plg('[[["G","DIAL",[["DIAL",2048,[["Z","FULL","干部门"]]]]]],{}]'))
        _1(_f1, _f8, _plg('[[["G","DIAL",[["DIAL",2048,[["Z","FULL","干部门"]]]]]],{"masters":["A.esp"]}]'))
        _2([_f1, 'Base'], ['A.esp', _f8])
        ae(_jt('[1,["干部门"],["干部门"]]'), (sub2((sc_cp := _sp(_cx)).report, 'overall', 'CHS'), plk(sc_cp.gaps, 'text'), plk(sc_cp.refill_gaps, 'text')))
        stxt = 'Moldy Troll Fat'
        ttxt = '發霉的巨魔脂肪'
        _eq('CHT', 'CHT', tr.classify_source(ttxt), tr.classify(ttxt))
        _1('Base', 'Base.esp', _4(_0(2048, FULL=stxt)))
        _2(['Base'], ['Base.esp'])
        wjson(hand, {'entries': {stxt: ttxt}})
        p1_plugs, p1_res = self._install_fill((p1 := _3(_cx, bs / 'p1', hand))['fill'], ['Base'], ['Base.esp'])
        _eq(0, 0, p1_plugs, p1_res, sub2(p1, 'coverage', 'after')['CHS'], sub2((p2 := _3(_cx, bs / 'p2', hand)), 'coverage', 'after')['CHS'],
            {Path(i['path']).name.casefold(): rbytes(i['path']) for i in sub2(p2, 'fill', 'files')},
            {i['relative'].casefold(): rbytes(i['path']) for i in sub2(p2, 'fill', 'resource_files')})
        _1('Base', 'Same.esp', _4(_0(2048, FULL='Iron Sword'), _0(2049, FULL='Todo me')))
        _1('T', 'Same.esp', _4(_0(2048, FULL='鐵劍')))
        _1('Only', 'Only.esp', _4(_0(2304, FULL='Iron Sword')))
        _2(_jl('["Base","Only","T"]'), ['Same.esp', 'Only.esp'])
        wjson(hand, {'entries': {'Todo me': '待辦'}})
        summ = _3(_cx, (out_p := (bs / 'final-pipe')), hand)
        at(all(((out_p / fn).is_file() for fn in _jt('["cht-fit.json","cht-dictionary-harvested.json","cht-fill-summary.json","cht-todo.json"]'))))
        _eq(_jt('[1,1,2]'), 0.0, 100.0, 0, 2, summ['coverage'], gv(summ['dictionary'], 'hand harvested merged'),
            sub2(summ, 'coverage', 'before')['percent_cht'], sub2(summ, 'coverage', 'after')['percent_cht'], sub2(summ, 'todo', 'strings'),
            len(sub2(summ, 'fill', 'files')), rjson(out_p / 'cht-fill-summary.json')['coverage'])

    def test_corrupted_strings_repair_and_vanilla_preservation(self):
        raw_table = lambda rows, kind='strings': tr._build_strings_table([(sid, tr._encode_strings_entry(kind, b)) for sid, b in rows])
        for bad in (b'??????????!', b'???', b'??\xef\xbf\xbd?', b'???\x85\x85??????'):
            at(tr._is_corrupted_string(bad), bad)
        for ok in (b'What?? Really?', '真正的諾德人永不退縮！'.encode(), b'?', b''):
            af(tr._is_corrupted_string(ok), ok)
        repaired_raw, repaired = tr.repair_corrupted_strings(raw_table(_bx('[["\\u0001T",542,"\\u0001B??????????!"],["\\u0001T",441,"\\u0001B???\x85\x85??????"],["\\u0001T",66828,"\\u0001B??ï¿½?"],["\\u0001T",768'
            ',"\\u0001B????????"],["\\u0001T",769,"\\u0001B???"],["\\u0001T",2457,"\\u0001B???"],["\\u0001T",2456,"\\u0001B???"],["\\u0001T",2455,"\\'
            'u0001BWhat?? Really?"]]'), 'ilstrings'), 'ilstrings', {'Iron Sword': '鐵製長劍'}, (cn_map := {542: '真正的诺德人永不退缩！'.encode(), 441: '有什么……可以效劳的？'.encode(), 66828: b'\xef\xbc\x8e\xef\xbc\x8e\xef\xbc\x8e', 768: b'\xe9\x93\x81\xe5\x89\x91', 769: b'\xe5\xb4\x87\xe6\x8b\x9c\xe9\xad\x94\xe6\x97\x8f', 2457: b'\xef\xbc\x9f\xef\xbc\x9f\xef\xbc\x9f', 2456: b'\xe4\xb8\x8d\xe8\xa9\xb2\xe8\x93\x8b\xe9\x81\x8e'}), (en_map := {542: b'True Nords never back down!', 441: b'Is there... something I can do for you?', 66828: b'\xc3\xa1 \xc3\xa9', 768: b'Iron Sword', 769: b'Worship the Daedra', 2457: b'???'}))
        _eq({542: '真正的諾德人永不退縮！', 441: '有什麼……可以效勞的？', 66828: '．．．', 768: '鐵製長劍', 769: '崇拜魔神'}, b'???', b'???', b'What?? Really?', repaired,
            (parsed := _f2(repaired_raw, 'ilstrings'))[2457], parsed[2456], parsed[2455])
        for v in parsed.values():
            af('�' in v.decode())
        put((gm := self.game) / 'Data/Skyrim - Interface.bsa',
            bsa_file(mk('strings/skyrim_chinese.ilstrings strings/skyrim_english.ilstrings strings/skyrim_chinese.strings strings/skyrim_english.strings strings/'
            'dawnguard_chinese.strings strings/dawnguard_english.strings', raw_table([(542, cn_map[542]), (441, cn_map[441]), (2457, cn_map[2457])], 'ilstrings'), raw_table([(542, en_map[542]), (441, en_map[441]), (2457, en_map[2457])], 'ilstrings'), raw_table([(66828, cn_map[66828])], 'strings'), raw_table([(66828, en_map[66828])], 'strings'), raw_table([(1025, b'\xe9\xbb\x8e\xe6\x98\x8e\xe5\xae\x88\xe5\x8d\xab')], 'strings'), raw_table([(1025, b'Dawnguard')], 'strings')), version=105, compressed=True))
        self.mod('Base Game',
            {'Skyrim.esm': _plg('[[["G","DIAL",[["G","\\u0001B\\u0000\\b\\u0000\\u0000",[["INFO",2049,[["NAM1","\\u0001B\\u001e\\u0002\\u0000\\u0000"]]]],7]]],["G","WEAP'
            '",[["WEAP",2050,[["FULL","\\u0001B\\f\\u0005\\u0001\\u0000"]]]]]],{"localized":true}]'), 'Dawnguard.esm': _plg('[[["G","WEAP",[["WEAP",2064,[["FULL","\\u0001B\\u0001\\u0004\\u0000\\u0000"]]]]]],{"localized":true}]')})
        self.mod('CHT - Base',
            {'Strings/skyrim_english.ilstrings': raw_table(_bx('[["\\u0001T",542,"\\u0001B??????????!"],["\\u0001T",441,"\\u0001B???\x85\x85??????"],["\\u0001T",2457,"\\u0001B???"]]'),
            'ilstrings'), 'Strings/skyrim_english.strings': raw_table([(66828, b'??\xef\xbf\xbd?')], 'strings'),
            'Strings/dawnguard_english.strings': raw_table([(1025, b'?????')], 'strings')})
        self.mod('Alternate Perspective',
            {'AlternatePerspective.esp': _plg('[[["G","CELL",[["CELL",2080,[["FULL","\\u0001B\\u0001\\u0005\\u0000\\u0000"]]]]]],{"localized":true}]'),
            'Strings/AlternatePerspective_english.STRINGS': raw_table([(1281, b'???')], 'strings')})
        self.profile(_jl('["Base Game","CHT - Base","Alternate Perspective"]'), _jl('["Skyrim.esm","Dawnguard.esm","AlternatePerspective.esp"]'))
        ae((_cx := self.ctx).game, _sp(_cx).game)
        cache = {}
        with po(tr._archives, 'bsa_inventory', wraps=tr._archives.bsa_inventory) as inv_spy:
            c1, e1 = tr._official_bsa_strings(gm, 'skyrim', 'ilstrings', cache)
            c2, e2 = tr._official_bsa_strings(gm, 'skyrim', 'ilstrings', cache)
            tr._official_bsa_strings(gm, 'skyrim', 'strings', cache)
            _eq(({}, {}), 1, c1, e1, tr._official_bsa_strings(gm, 'alternateperspective', 'strings', cache), inv_spy.call_count, c2, e2)
        put((empty_hand := (self.base / 'empty-hand.json')), '{"entries": {}}')
        p1 = _f14(_cx, self.base / 'repair-pipe', empty_hand)
        ae({'Strings/skyrim_english.ilstrings', 'Strings/skyrim_english.strings', 'Strings/dawnguard_english.strings'},
            set((emitted := {r['relative']: rbytes(r['path']) for r in sub2(p1, 'fill', 'resource_files')})))
        il_out = _f2(emitted['Strings/skyrim_english.ilstrings'], 'ilstrings')
        st_out = _f2(emitted['Strings/skyrim_english.strings'], 'strings')
        dg_out = _f2(emitted['Strings/dawnguard_english.strings'], 'strings')
        _eq('真正的諾德人永不退縮！'.encode(), '有什麼……可以效勞的？'.encode(), b'???', b'\xef\xbc\x8e\xef\xbc\x8e\xef\xbc\x8e',
            b'\xe6\x9a\xae\xe5\x85\x89\xe5\xae\x88\xe8\xa1\x9b', il_out[542], il_out[441], il_out[2457], st_out[66828], dg_out[1025])
        for blob, kind in ((emitted['Strings/skyrim_english.ilstrings'], 'ilstrings'), (emitted['Strings/skyrim_english.strings'], 'strings'),
            (emitted['Strings/dawnguard_english.strings'], 'strings')):
            for v in _f2(blob, kind).values():
                af('�' in v.decode())
        self._install_fill(p1['fill'], _jl('["Base Game","CHT - Base","Alternate Perspective"]'),
            _jl('["Skyrim.esm","Dawnguard.esm","AlternatePerspective.esp"]'))
        p2 = _f14(_cx, self.base / 'repair-pipe-2', empty_hand)
        ae(emitted, {r['relative']: rbytes(r['path']) for r in sub2(p2, 'fill', 'resource_files')})

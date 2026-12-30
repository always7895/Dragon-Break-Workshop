import json, os, random, struct, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from fixture import FakeMO2, modops, put, write_png, pm, pn, po, rjson, rtxt, md, wjson, ae, af, ain, at
from _helpers import bsa_file, group, plugin_bytes, record, strings_file, sub
import modops_conflict_patch as cp
import modops_finalscan as fs
import modops_lod as lod
import modops_rules as rules
import modops_sort as ms
import modops_stability as st
import modops_translate as tr
from modops_shared import mk, plks, sub2, gv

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

def _puts(b, m):
    for k, v in m.items():
        put(b / k, v)
_f0 = rules.inputs
_f1 = ms.REPAIR_MOD
_f2 = ms.SOURCES
_f3 = st.loot_reuse
_pk = struct.pack
_jl = json.loads

def _jt(s):
    return tuple(_jl(s))

def _eq(*a):
    ae(a[:(n := (len(a) // 2))], a[n:])

def _p1(k, fid, subs, **kw):
    return plugin_bytes([group(k, record(k, fid, subs))], **kw)

def _mk_dds(w, h):
    buf = bytearray(20)
    buf[:4] = b'DDS '
    struct.pack_into('<2I', buf, 12, h, w)
    return bytes(buf)

def _edid(name):
    return sub('EDID', name.encode('latin-1') + b'\x00')

class RandomizedWithinCategoryOrderTests(unittest.TestCase):

    def test_randomized_within_category_overwrite_invariants(self):
        rng = random.Random(20261226)
        with tempfile.TemporaryDirectory(prefix='ord-perm-') as td:
            mods = (mo2 := Path(td, 'mo2')) / 'mods'
            specs = [_jt('["Tomato\'s Whiterun PBR","3 Textures",4096,["textures/pbr/whiterun/wall.dds","textures/pbr/whiterun/wall_msn.dds"]]'),
                _jt('["Praedy\'s Tel Mithryn PBR","3 Textures",2048,["textures/pbr/tel/tower.dds"]]'),
                _jt('["Solitude_PBR_4K","3 Textures",4096,["textures/pbr/solitude/stone.dds"]]')]
            pbr_aios = [_jt('["Skurkbro\'s Retexture Project AIO","3 Textures",4096,["textures/pbr/whiterun/wall.dds","textures/pbr/tel/tower.dds"]]'),
                _jt('["Vanaheimr - Landscapes - AIO - PBR - 4K","3 Textures",4096,["textures/pbr/solitude/stone.dds"]]')]
            pbr_bases = [_jt('["Static Mesh Improvement Mod - SMIM PBR 2.1","3 Textures",2048,["textures/pbr/whiterun/wall.dds","textures/pbr/solitude/stone.dds"]'
                ']'), _jt('["Vanilla PBR AIO 1.33.1","3 Textures",2048,["textures/pbr/whiterun/wall.dds","textures/pbr/tel/tower.dds"]]')]
            gen_outputs = _jl('["ModOps - Face Forward","ModOps - CHT Fill","ModOps - Conflict Patch","DynDOLOD Output - E115","TexGen Output - E114","xLODGen Terr'
                'ain Output - E113","EasyNPC Output","PGPatcher Output","Pandora Output","BodySlide Output"]')
            for name in [x[0] for x in specs + pbr_aios + pbr_bases] + [(standalone_4k := _jt('["Nordic Ruins Standalone 4K","3 Textures",["textures/ruins/floor.dds"]]'))[0],
                (broad_202x := _jt('["Skyrim 202X 10.7 - Architecture 4K","3 Textures",["textures/ruins/floor.dds","textures/whiterun/wall.dds"]]'))[0],
                (plain_base := _jt('["Depths of Skyrim - An Underwater Overhaul SSE","4 Lighting",["meshes/water/kelp.nif"]]'))[0],
                (plain_fix := _jt('["Depths of Skyrim - Mesh Fixes","4 Lighting",["meshes/water/kelp.nif"]]'))[0],
                (armor_base := _jt('["Aegis Anuad","11 Armour",["meshes/armor/aegis.nif"]]'))[0],
                (armor_refit := _jt('["Aegis Anuad - HIMBO Refit","11 Armour",["meshes/armor/aegis.nif"]]'))[0],
                (esl_base := _jt('["Quick Light SE","2 UI",["QuickLight.esp"]]'))[0],
                (esl_up := _jt('["Quick Light SE - ESL Flagged","2 UI",["QuickLight.esp"]]'))[0],
                (non_pbr_other_theme := _jt('["Skyland Whiterun Complex Parallax","4 Lighting",["textures/whiterun/wall_msn.dds"]]'))[0]] + gen_outputs + ['Grass Cache',
                _f1, _f2]:
                md(mods / name)
            for name, _, sz, files in specs + pbr_aios + pbr_bases:
                md(mods / name / 'PBRNifPatcher')
                for rel in files:
                    put(mods / name / rel, _mk_dds(sz, sz))
            for name, _, files in (standalone_4k, broad_202x, plain_base, plain_fix, armor_base, armor_refit, esl_base, esl_up, non_pbr_other_theme):
                for rel in files:
                    put(mods / name / rel, f'{name}:{rel}'.encode())
            base_entries = [{'name': plain_base[0], 'category': '4 Lighting, weather, water, sky'},
                mk('name category patch_for requires', plain_fix[0], '4 Lighting, weather, water, sky', [plain_base[0]], [plain_base[0]]),
                {'name': armor_base[0], 'category': '11 Armour, weapons, items (distributed by SPID/KID)'},
                mk('name category patch_for requires', armor_refit[0], '11 Armour, weapons, items (distributed by SPID/KID)', [armor_base[0]],
                [armor_base[0]]), {'name': esl_base[0], 'category': '2 UI, HUD, QoL'},
                mk('name category patch_for requires', esl_up[0], '2 UI, HUD, QoL', [esl_base[0]], [esl_base[0]]),
                {'name': standalone_4k[0], 'category': '3 Textures: landscape, architecture, clutter'},
                {'name': broad_202x[0], 'category': '3 Textures: landscape, architecture, clutter'},
                {'name': non_pbr_other_theme[0], 'category': '4 Lighting, weather, water, sky'},
                *({'name': n, 'category': '3 Textures: landscape, architecture, clutter'} for n, _, _, _ in specs + pbr_aios + pbr_bases),
                *({'name': n, 'kind': 'generated'} for n in gen_outputs), _jl('{"name":"Grass Cache","kind":"generated"}'), {'name': _f1, 'kind': 'local'},
                {'name': _f2, 'kind': 'local'}]
            for trial in range(40):
                by_cat = {}
                for e in base_entries:
                    by_cat.setdefault(ms.entry_category(e), []).append(dict(e))
                rng.shuffle((cats := list(by_cat)))
                shuffled = []
                for c in cats:
                    rng.shuffle(by_cat[c])
                    shuffled.extend(by_cat[c])
                hi = modops.sort_mods(shuffled, mo2)
                hi = ms.repair_lowest_priority([*gen_outputs, *(non_gen := [n for n in hi if n not in gen_outputs
                    and n not in ('Grass Cache', _f1, _f2)])[:3], 'Grass Cache', *non_gen[3:], _f1, _f2])
                made_idx = len(ms.LABELS['themes']) - 1
                places = {n: (made_idx, '') if n in gen_outputs or n == 'Grass Cache' else (rng.randint(1, made_idx - 2), '') for n in hi}
                rules_list = [(e['name'], d) for e in shuffled for k in _jt('["after","before","requires","patch_for","dependencies"]') for d in e.get(k)
                    or ()]
                grouped_low = [m for _, blk in ms.group_mods(mods, hi, set(), places, rules_list) for m in blk]
                gpos = {m: i for i, m in enumerate(grouped_low)}
                for sp, _, _, _ in specs:
                    for aio, _, _, _ in pbr_aios:
                        at(gpos[sp] > gpos[aio], (trial, sp, aio))
                    for base, _, _, _ in pbr_bases:
                        at(gpos[sp] > gpos[base], (trial, sp, base))
                for aio, _, _, _ in pbr_aios:
                    for base, _, _, _ in pbr_bases:
                        at(gpos[aio] > gpos[base], (trial, aio, base))
                at(gpos[standalone_4k[0]] > gpos[broad_202x[0]], trial)
                for child, parent in ((plain_fix[0], plain_base[0]), (armor_refit[0], armor_base[0]), (esl_up[0], esl_base[0])):
                    at(gpos[child] > gpos[parent], (trial, child, parent))
                at(gpos["Tomato's Whiterun PBR"] > gpos["Skurkbro's Retexture Project AIO"], trial)
                at(gpos["Skurkbro's Retexture Project AIO"] > gpos['Static Mesh Improvement Mod - SMIM PBR 2.1'], trial)
                at(gpos['Static Mesh Improvement Mod - SMIM PBR 2.1'] > gpos['Skyland Whiterun Complex Parallax'], trial)
                at(gpos['Vanilla PBR AIO 1.33.1'] > gpos['Skyland Whiterun Complex Parallax'], trial)
                at(gpos['Skyland Whiterun Complex Parallax'] > gpos['Skyrim 202X 10.7 - Architecture 4K'], trial)
                for a, b in zip(gen_outputs, gen_outputs[1:]):
                    at(gpos[a] > gpos[b], (trial, a, b))
                for higher in non_gen[:3]:
                    at(gpos[higher] > gpos['Grass Cache'], (trial, higher))
                at(gpos[_f1] > gpos[_f2], trial)
                for reg in non_gen:
                    at(gpos[reg] > gpos[_f1], (trial, reg))

class RightPaneLodAndChtSafetyTests(FakeMO2, unittest.TestCase):

    def ppf(self, k, d):
        return put(self.pf(k), d)

    def pm(self, k, d):
        return put(self.mp(k), d)

    def test_place_lod_plugins_transitive_masters_and_parity(self):
        is_m = lambda n: n.lower().endswith(('.esm', '.esl'))
        masters = _jl('{"dyndolod.esm":["Skyrim.esm","HoistedBase.esp"],"patcha.esm":["DynDOLOD.esm"],"patchb.esm":["PatchA.esm"],"taila.esp":["Occlusion.esp"]'
            ',"tailb.esp":["TailA.esp"]}')
        m_fn = lambda n: masters.get(n.casefold(), [])
        at((placed := lod.place_lod_plugins((raw := _jl('["Skyrim.esm","PatchB.esm","PatchA.esm","Regular.esp","HoistedBase.esp","TailB.esp","DynDOLOD.esm","Occlusion.esp","DynDOLOD.esp","TailA'
            '.esp","ModOps - Conflict Patch.esp","ModOps - CHT Fill.esp","ModOps - Face Forward.esp"]')), is_m, masters_of=m_fn)).index('HoistedBase.esp') < placed.index('DynDOLOD.esm') and placed.index('DynDOLOD.esm') < placed.index('PatchA.esm') and (placed.index('PatchA.esm') < placed.index('PatchB.esm')) and (placed.index('PatchB.esm') < placed.index('Regular.esp')) and (placed.index('DynDOLOD.esp') < placed.index('Occlusion.esp')) and (placed.index('Occlusion.esp') < placed.index('TailA.esp')) and (placed.index('TailA.esp') < placed.index('TailB.esp')))
        ae([], lod.placement_problems(placed, is_m, masters_of=m_fn))
        md(self.ctx.profile_dir)
        self.ppf('plugins.txt', ''.join((f'*{n}\n' for n in raw)))
        self.ppf('loadorder.txt', ''.join((f'{n}\n' for n in raw)))
        lod.lock_lod_order(self.ctx.profile_dir, is_m, lambda p, t: Path(p).write_text(t, 'utf-8'), masters_of=m_fn)
        _eq((plugs := [l.lstrip('*') for l in rtxt(self.pf('plugins.txt')).splitlines() if l.strip()]), placed,
            [l.strip() for l in rtxt(self.pf('loadorder.txt')).splitlines() if l.strip()], plugs)

    def test_cht_damage_localized_gmst_and_partial_facegen_and_repair_lowest(self):
        _t1 = self.pm
        _t0 = self.base
        gmst_s = [group('GMST', record('GMST', 2048, [_edid('sTest'), sub('DATA', b'Hello\x00')]))]
        gmst_s_cht = [group('GMST', record('GMST', 2048, [_edid('sTest'), sub('DATA', b'\xe4\xbd\xa0\xe5\xa5\xbd\x00')]))]
        base_p = put(_t0 / 'base_s.esp', plugin_bytes(gmst_s, localized=False))
        good_cht = put(_t0 / 'good_s.esp', plugin_bytes(gmst_s_cht, localized=False))
        loc_flip = put(_t0 / 'loc_flip.esp', plugin_bytes(gmst_s_cht, localized=True))
        at('' == ms._damage(base_p, good_cht) and 'masters or header differ' in ms._damage(base_p, loc_flip))
        gmst_f1 = [group('GMST', record('GMST', 2049, [_edid('fJumpHeightMin'), sub('DATA', b'\x00\x00\x98B')]))]
        gmst_f2 = [group('GMST', record('GMST', 2049, [_edid('fJumpHeightMin'), sub('DATA', b'\x00\x00\xc6B')]))]
        ain('DATA is no text and was changed', ms._damage(put(_t0 / 'f1.esp', plugin_bytes(gmst_f1)), put(_t0 / 'f2.esp', plugin_bytes(gmst_f2))))
        g_info_a = [group('DIAL', record('DIAL', 2048, [_edid('D1')]) + group(b'\x00\x08\x00\x00',
            (info_rec := record('INFO', 2304, [sub('NAM1', b'Hello\x00')])), 7) + record('DIAL', 2049, [_edid('D2')]))]
        g_info_b = [group('DIAL', record('DIAL', 2048, [_edid('D1')]) + record('DIAL', 2049, [_edid('D2')]) + group(b'\x01\x08\x00\x00', info_rec, 7))]
        ain('has other fields', ms._damage(put(_t0 / 'ia.esp', plugin_bytes(g_info_a)), put(_t0 / 'ib.esp', plugin_bytes(g_info_b))))
        ae(16779673, struct.unpack_from('<I', tr._clamp_record_formids(sub('CNAM', b'\x99\t\x00\x02'), b'WEAP', own=1), 6)[0])
        _eq(16779127, 16779400, struct.unpack_from('<I', (clamped_n := tr._clamp_record_formids(sub('SNAM', b'w\x07\x00\x02\x00\x00\x00\x00') + sub('COED',
            b'\x88\x08\x00\x02\x00\x00\x00\x00\x00\x00\x00\x00'), b'NPC_', own=1)), 6)[0], struct.unpack_from('<I', clamped_n, 20)[0])
        for lbl in _jl('["Mod zh-TW","Mod Taiwan Localization","Mod - CHT"]'):
            at(ms.TRANSLATION.search(lbl) is not None, lbl)
        _t1('WholeB/meshes/actors/character/facegendata/facegeom/skyrim.esm/00000002.nif', b'meshB')
        _t1('WholeB/textures/actors/character/facegendata/facetint/skyrim.esm/00000002.dds', b'tintB')
        _t1('PartialPack/meshes/actors/character/facegendata/facegeom/skyrim.esm/00000001.nif', b'meshA')
        _t1('PartialPack/textures/actors/character/facegendata/facetint/skyrim.esm/00000001.dds', b'tintA')
        _t1('PartialPack/textures/actors/character/facegendata/facetint/skyrim.esm/00000002.dds', b'oldTintB')
        _t1('TintOnlyB/textures/actors/character/facegendata/facetint/skyrim.esm/00000002.dds', b'oldTintB')
        at('TintOnlyB' in (edges := ms.patch_edges(self.mo2, _jl('["WholeB","PartialPack","TintOnlyB"]'))).get('WholeB', ())
            and 'PartialPack' not in edges.get('WholeB', ()))
        out = ms.repair_lowest_priority([_f2.lower(), _f1.lower(), 'Alpha', 'Beta'])
        ae(['Alpha', 'Beta', _f1.lower(), _f2.lower()], out)

class ConflictPatchAndExactTriggerTests(FakeMO2, unittest.TestCase):

    def wpf(self, k, t):
        return put(self.pf(k), t)

    def ppf(self, k, d):
        return put(self.pf(k), d)

    def pm(self, k, d):
        return put(self.mp(k), d)

    def test_conflict_patch_ce14_ce16_partition_and_code_digest(self):
        _t0 = self.pm
        d1 = cp.rules_digest()
        with po(rules, 'code_files', {'~tools/modops_conflict_patch.py': 'deadbeef'}):
            d2 = cp.rules_digest()
        at(d1 != d2)
        item1 = ('rec', {**(base_item := mk('header flags applied notes winner', bytes(24), 0, [], [], 'w')), 'rk': ('a.esp', 2048, b'ARMO'),
            'type': 'ARMO', 'subs': [('EDID', [b'x\x00'])]})
        p_fwd, _ = cp.partition([item1, (item2 := ('rec', {**base_item, 'rk': ('a.esp', 2048, b'WEAP'), 'type': 'WEAP', 'subs': [('EDID', [b'y\x00'])]}))],
            ['A.esp'], (vis := {'a.esp': {'name': 'A.esp', 'path': Path('a.esp')}}))
        p_rev, _ = cp.partition([item2, item1], ['A.esp'], vis)
        ae([sub2(e, 1, 'type') for e in p_fwd[0]], [sub2(e, 1, 'type') for e in p_rev[0]])

        def kw_rec(kws):
            subs = [_edid('Arm')]
            if kws:
                subs.append(sub('KSIZ', _pk('<I', len(kws))))
                subs.append(sub('KWDA', b''.join((_pk('<I', k) for k in kws))))
            return [group('ARMO', record('ARMO', 2048, subs))]
        put(self.game / 'Data/Skyrim.esm', plugin_bytes(kw_rec([2304])))
        _t0('AddMod/AddMod.esp', plugin_bytes(kw_rec([2304, 2305]), masters=['Skyrim.esm']))
        _t0('ReplMod/ReplMod.esp', plugin_bytes(kw_rec([2304, 2306]), masters=['Skyrim.esm']))
        _t0('WinMod/WinMod.esp', plugin_bytes(kw_rec([2304, 2307]), masters=['Skyrim.esm']))
        md(self.ctx.profile_dir)
        self.ppf('modlist.txt', '+WinMod\n+ReplMod\n+AddMod\n')
        meta = (analysis := cp.analyse(_jl('["Skyrim.esm","AddMod.esp","ReplMod.esp","WinMod.esp"]'),
            modops.plugin_paths(self.mo2, self.game, _jl('["AddMod","ReplMod","WinMod"]')), set(), lambda _p: set()))['meta']
        positions = analysis['positions']
        for it in meta.values():
            it['masters_set'] = frozenset((m.casefold() for m in it['masters']))
        plan = mk('rk winner later_gen forwards', ('skyrim.esm', 2048, b'ARMO'), 'winmod.esp', [],
            [mk('sub loser base class reason tags', 'KWDA', 'addmod.esp', 'skyrim.esm', cp.R.FORWARD_A, 'B_PURE_ADDITION', []),
            mk('sub loser base class reason tags', 'KWDA', 'replmod.esp', 'skyrim.esm', cp.R.FORWARD_A, 'ONE_SIDED', [])])
        with cp.Reader(meta) as reader:
            built = cp.build_record(plan, reader, meta, cp.type_lookup(meta), positions)
        ae({2304, 2305, 2306}, set([f.key[1] for t, parts in built['subs'] if t == 'KWDA' for f in parts]))

        def lvli_rec(entries):
            subs = [_edid('List1'), sub('LVLD', b'\x00'), sub('LVLF', b'\x00'), sub('LLCT', bytes([len(entries)]))]
            for lvl, form, cnt in entries:
                subs.append(sub('LVLO', _pk('<H2xIH2x', lvl, form, cnt)))
            return [group('LVLI', record('LVLI', 2064, subs))]
        put(self.game / 'Data/Skyrim.esm', plugin_bytes(lvli_rec([_jt('[1,2304,1]'), _jt('[5,2304,2]')])))
        _t0('RelevA/RelevA.esp', plugin_bytes(lvli_rec([_jt('[1,2304,1]'), _jt('[10,2304,3]')]), masters=['Skyrim.esm']))
        _t0('WinB/WinB.esp', plugin_bytes(lvli_rec([_jt('[1,2304,1]'), _jt('[5,2304,2]')]), masters=['Skyrim.esm']))
        res_l = cp.run(_jl('["Skyrim.esm","RelevA.esp","WinB.esp"]'), modops.plugin_paths(self.mo2, self.game, ['RelevA', 'WinB']), set(),
            lambda p: {'Relev', 'Delev'} if p == 'releva.esp' else set())
        ae([_jt('[2304,1,1]'), _jt('[2304,10,3]')], [(sub2(e, 0, 1), e[1], e[2]) for e in sub2(sub2(res_l, 'items', 0), 1, 'entries')])

    def test_exact_tool_triggers_loot_grass_c1_and_bsa_precedence(self):
        _t1 = self.wpf
        _t0 = self.ctx
        md(_t0.profile_dir)
        put(self.game / 'Data/Skyrim.esm', plugin_bytes([]))
        (_0 := self.pm)('M1/ActiveA.esp', _plg('[[],{"masters":["Skyrim.esm"]}]'))
        _0('M2/ActiveB.esp', _plg('[[],{"masters":["Skyrim.esm"]}]'))
        _0('M3/Inactive.esp', _plg('[[],{"masters":["Skyrim.esm"]}]'))
        _t1('modlist.txt', '+M3\n+M2\n+M1\n')
        _t1('plugins.txt', '*Skyrim.esm\n*ActiveB.esp\n*ActiveA.esp\nInactive.esp\n')
        _t1('loadorder.txt', 'Skyrim.esm\nActiveB.esp\nActiveA.esp\nInactive.esp\n')
        reused0, state0 = _f3(_t0)
        at(reused0 is None)
        _t1('plugins.txt', '# Generated by Dragon Break Workshop\n*Skyrim.esm\n*ActiveA.esp\n*ActiveB.esp\nInactive.esp\n')
        _t1('loadorder.txt', 'Skyrim.esm\nActiveA.esp\nActiveB.esp\nInactive.esp\n')
        st.loot_remember(_t0, state0, _jl('{"status":"PASS","completion_evidence":"loadorder_sha256_changed"}'))
        reused_post, _ = _f3(_t0)
        at(reused_post is not None and 'PASS' == reused_post['status'])
        _0('M3/Inactive.esp', _p1('MISC', 2048, [_edid('X')], masters=['Skyrim.esm']))
        reused_mut, _ = _f3(_t0)
        at(reused_mut is None)
        wjson(_t0.catalogue,
            _jl('{"entries":[],"grass_generator":{"backend":"fasterngio","worlds":["all"],"reject":"cpu","placement":"vanilla","seasons":"auto","empty_ce'
            'lls":"write","output_mod":"Grass Cache"}}'))
        with pm('modops_worldqa.restore_stale_overrides', se=AssertionError('read-only check mutated disk')):
            res_ro = st.grass_precache(_t0, execute=False)
        ae('NEEDS_PRECACHE', res_ro['status'])
        cfg = st._grass_config(_t0)
        _0('M1/ActiveA.ini', b'[Grass]\niMinGrassSize=40\n')
        fp1, _, _ = st._grass_inputs(_t0, cfg, start=None)
        _0('M1/ActiveA.ini', b'[Grass]\niMinGrassSize=60\n')
        fp2, _, _ = st._grass_inputs(_t0, cfg, start=None)
        at(fp1 != fp2
            and ((pub_lines := st._grass_insert_modlist('+ModOps - CHT Lstring Repair\n# Generated by Dragon Break Workshop\n-13 Generated_separator\n+ModOps - Face Forward\n+ModOps - CHT Fill'
            '\n+DynDOLOD Output - E115\n+Pandora Output\n+BodySlide Output\n+OrdinaryMod\n'.encode()).splitlines()).index('+BodySlide Output') + 1 == pub_lines.index('+Grass Cache') and pub_lines.index('+Grass Cache') < pub_lines.index('+OrdinaryMod') and ('+Grass Cache\n# Owner order\n' == st._grass_insert_modlist(b'# Owner order\n'))))
        ultra = next((p for p in rjson(modops.ROOT / 'config/c1-presets.json')['presets'] if p['name'] == 'ultra'))
        dll = _0('M1/SKSE/Plugins/CommunityShaders.dll', b'cs-v1')
        hw_path = wjson(self.pf('modops-hardware-report.json'),
            _jl('{"gpu":{"vendor_id":1,"device_id":2,"vram_bytes":32},"display":{"width":3840,"height":2160,"refresh_hz":120}}'))
        c1_doc = mk('status card display render_dlls winner', 'PASS', _jl('[1,2,32]'), _jl('[3840,2160,120]'), st._render_dll_hashes(_t0),
            {'preset': ultra})
        c1 = wjson(self.pf('modops-c1.json'), c1_doc)
        ae('', st.c1_stale(_t0))
        wjson(hw_path, _jl('{"gpu":{"vendor_id":1,"device_id":2,"vram_bytes":32},"display":{"width":2560,"height":1440,"refresh_hz":120}}'))
        ain('display resolution', st.c1_stale(_t0))
        wjson(hw_path, _jl('{"gpu":{"vendor_id":1,"device_id":2,"vram_bytes":32},"display":{"width":3840,"height":2160,"refresh_hz":120}}'))
        dll.unlink()
        ain('CommunityShaders.dll changed', st.c1_stale(_t0))
        put(dll, b'cs-v1')
        wjson(c1, {'status': 'PASS', 'winner': {'preset': ultra}})
        os.utime(dll, (1000, 1000))
        os.utime(c1, (2000, 2000))
        _eq('', 4, st.c1_stale(_t0), len(tr._parser_version()))
        self.ppf('Skyrim.ini', b'[General]\nsLanguage=ENGLISH\n[Archive]\nsResourceArchiveList=Shared.bsa, Middle.bsa\n')
        _0('M1/Shared.bsa', bsa_file({'strings/test_english.strings': strings_file([(1, 'FromShared')])}))
        _0('M1/Middle.bsa', bsa_file({'strings/test_english.strings': strings_file([(1, 'FromMiddle')])}))
        _0('M2/Late.ini', b'[Archive]\nsResourceArchiveList=Shared.bsa\n')
        found, settings = tr.runtime_resources(_t0, ['M1', 'M2'], ['Late.esp'])
        _eq(['Middle.bsa', 'Shared.bsa'], strings_file([(1, 'FromShared')]), [Path(a['path']).name for a in settings['loaded_archives']],
            sub2(found, 'strings/test_english.strings', -1)[1].read_bytes())
        ae(strings_file([(1, 'FromShared')]), fs._vfs_bytes(SimpleNamespace(ctx=_t0, enabled=['M1', 'M2'], winners={}, runtime=settings),
            'strings/test_english.strings'))
        _0('LowBsa/Same.bsa', bsa_file({'interface/only_low.txt': b'stale'}))
        _0('HighBsa/Same.bsa', bsa_file({'interface/other.txt': b'high'}))
        at(fs._vfs_bytes((sc_fb := SimpleNamespace(ctx=_t0, enabled=['LowBsa', 'HighBsa'], winners={}, runtime={})), 'interface/only_low.txt',
            include_game_bsa=False) is None and b'high' == fs._vfs_bytes(sc_fb, 'interface/other.txt', include_game_bsa=False))
        _0('M1/Orphan.bsa', bsa_file({'meshes/orphan.nif': b'1'}))
        af('orphan.bsa' in (pg_before := _f0(_t0, 'pgpatcher')))
        _0('M1/Orphan.bsa', bsa_file({'meshes/orphan.nif': b'2'}))
        ae(pg_before, _f0(_t0, 'pgpatcher'))
        _0('M1/Orphan.esp', _plg('[[],{"masters":["Skyrim.esm"]}]'))
        self.ppf('plugins.txt', '*Skyrim.esm\n*ActiveA.esp\n*ActiveB.esp\n*Orphan.esp\n')
        ain('orphan.bsa', _f0(_t0, 'pgpatcher'))
        scan_fp, _ = rules.decide(_t0, 'final_scan', None, lang='zh')
        wjson(self.pf('modops-finalscan.json'), {'ok': True, 'input_fingerprint': scan_fp})
        rules.mark(_t0)
        af('final_scan' in rules.pending(_t0))
        if (ti_file := (_t0.mo2 / 'modops/tool-inputs/final-scan.json')).is_file():
            ti_file.unlink()
        af('final_scan' in rules.pending(_t0))
        _t0.lang = 'en'
        ain('final_scan', rules.pending(_t0))
        _t0.lang = 'zh'

    def test_audit_installed_masters_never_cascades_generated_output(self):
        _t0 = self.pm
        import modops_requirements as req
        wjson(self.ctx.catalogue,
            {'schema': 'modops.catalogue.v1',
            'entries': (entries := _jl('[{"name":"Waterfalls","kind":"nexus","enabled":true,"tier":1000,"plugins":["Waterfalls.esp","Waterfalls - SLaWF.esp"]},{"name":"DynDOLOD'
            ' Output - E115","kind":"generated","enabled":true,"tier":1000,"plugins":["DynDOLOD.esm","DynDOLOD.esp"]},{"name":"Sky Sync","kind":"nexu'
            's","enabled":true,"tier":1000,"requires":["DynDOLOD Output - E115"]}]'))})
        _t0('Waterfalls/Waterfalls.esp', _plg('[[],{"masters":["Skyrim.esm"]}]'))
        _t0('Waterfalls/Waterfalls - SLaWF.esp', _plg('[[],{"masters":["Skyrim.esm","Landscape and Water Fixes.esp"]}]'))
        _t0('DynDOLOD Output - E115/DynDOLOD.esm', _plg('[[],{"masters":["Skyrim.esm"]}]'))
        _t0('DynDOLOD Output - E115/DynDOLOD.esp', _plg('[[],{"masters":["Skyrim.esm","DynDOLOD.esm","Waterfalls.esp"]}]'))
        _t0('Sky Sync/SKSE/Plugins/SkySync.ini', b'[Main]\n')
        kept = req.audit_installed_masters(self.ctx, entries, (report := {'schema': req.SCHEMA, 'parents': [],
            'summary': _jl('{"satisfied":0,"blocked":0,"warned":0}')}))
        at('Waterfalls' not in (kept_names := plks(kept, 'name')) and 'DynDOLOD Output - E115' in kept_names and ('Sky Sync' in kept_names))
        _eq('REVIEW', 'WARN', (e115_row := next((r for r in report['parents'] if r['name'] == 'DynDOLOD Output - E115')))['state'], e115_row['action'])

    def test_write_profile_preserves_present_lod_and_keeps_cht_fill_active(self):
        _t0 = self.pm
        wjson(self.ctx.catalogue,
            {'schema': 'modops.catalogue.v1',
            'entries': (entries := _jl('[{"name":"Auri","kind":"nexus","enabled":true,"tier":1000,"plugins":["018Auri.esp"]}]'))})
        put(self.ctx.game / 'Data/Skyrim.esm', plugin_bytes([]))
        _t0('Auri/018Auri.esp', _plg('[[],{"masters":["Skyrim.esm"]}]'))
        _t0('DynDOLOD Output - E115/DynDOLOD.esm', _plg('[[],{"masters":["Skyrim.esm"]}]'))
        _t0('DynDOLOD Output - E115/DynDOLOD.esp', _plg('[[],{"masters":["Skyrim.esm","DynDOLOD.esm","018Auri.esp"]}]'))
        _t0('DynDOLOD Output - E115/Occlusion.esp', _plg('[[],{"masters":["Skyrim.esm","DynDOLOD.esm"]}]'))
        wjson(self.mp('DynDOLOD Output - E115/.modops-autogen.json'), _jl('{"schema":"modops.lod-auto.v1","tool":"dyndolod"}'))
        _t0('ModOps - CHT Fill/ModOps - CHT Fill - 018Auri.esp', _plg('[[],{"masters":["Skyrim.esm","018Auri.esp","DynDOLOD.esp"]}]'))
        wjson(self.mp('ModOps - CHT Fill/.modops-cht-fill.json'),
            _jl('{"schema":"modops.cht-fill-receipt.v1","mod":"ModOps - CHT Fill","plugins":["ModOps - CHT Fill - 018Auri.esp"]}'))
        _t0('ModOps - Face Forward/ModOps - Face Forward.esp',
            _plg('[[],{"masters":["Skyrim.esm","018Auri.esp","DynDOLOD.esp","ModOps - CHT Fill - 018Auri.esp"]}]'))
        wjson(self.mp('ModOps - Face Forward/.modops-generate.json'),
            _jl('{"schema":"modops.face-forward-receipt.v1","mod":"ModOps - Face Forward","plugins":["ModOps - Face Forward.esp"]}'))
        self.wpf('modlist.txt', '+ModOps - CHT Fill\n+DynDOLOD Output - E115\n+Auri\n')
        self.wpf('plugins.txt', '*Skyrim.esm\n*DynDOLOD.esm\n*018Auri.esp\n*DynDOLOD.esp\n*Occlusion.esp\n*ModOps - CHT Fill - 018Auri.esp\n')
        modops.write_profile(self.ctx, entries, keep_plugin_order=True)
        _eq([], [], (masters_rep := rjson(self.pf('modops-masters.json')))['deactivated'], masters_rep['missing_masters'])
        at('DynDOLOD.esp' in (active := modops.active_plugins_list(self.ctx.profile_dir)) and 'ModOps - CHT Fill - 018Auri.esp' in active
            and ('ModOps - Face Forward.esp' in active) and (active.index('DynDOLOD.esp') < active.index('ModOps - CHT Fill - 018Auri.esp'))
            and (active.index('ModOps - CHT Fill - 018Auri.esp') < active.index('ModOps - Face Forward.esp')))

    def test_terrain_dark_custom_realm_and_orphan_underside_nif_pruning(self):
        import modops_gui_run as gr

        def _run_terrain(world, tile_rgb):
            with tempfile.TemporaryDirectory() as tmp:
                for lvl in _jl('[4,8,16,32]'):
                    put(Path(tmp) / f'textures/terrain/{world}/{world}.{lvl}.0.0.dds', b'd')
                    put(Path(tmp) / f'textures/terrain/{world}/{world}.{lvl}.0.0_n.dds', b'n')
                    put(Path(tmp) / f'meshes/terrain/{world}/{world}.{lvl}.0.0.btr', b'b')
                colours = lambda files, _tc, **_: [(tile_rgb, 40) for _ in files]
                with pn(gr, 'tile_colours', colours):
                    return gr.check_terrain(tmp, [world], 't')
        ae({'zrevnamirarealm': 4}, _run_terrain('zrevnamirarealm', _jt('[0,0,0]')))
        with self.assertRaisesRegex(gr.AutogenError, 'TERRAIN_BAD_COLOUR'):
            _run_terrain('zrevnamirarealm', _jt('[250,0,250]'))
        with self.assertRaisesRegex(gr.AutogenError, 'TERRAIN_BAD_COLOUR'):
            _run_terrain('Tamriel', _jt('[0,0,0]'))
        with self.assertRaisesRegex(gr.AutogenError, 'TERRAIN_BAD_COLOUR'):
            _run_terrain('DLC2SolstheimWorld', _jt('[0,0,0]'))
        ok_nif = put((out_dir := self.mp('DynDOLOD Output - E115')) / 'meshes/terrain/tamriel/tamriel_underside.nif',
            b'NIF\x00Textures\\Terrain\\Tamriel\\Tamriel.32.0.0.dds\x00')
        bsa_nif = put(out_dir / 'meshes/terrain/bsaworld/bsaworld_underside.nif', b'NIF\x00Textures\\Terrain\\BsaWorld\\BsaWorld.32.0.0.dds\x00')
        bad_nif = put(out_dir / 'meshes/terrain/zghfelixrealm/zghfelixrealm_underside.nif',
            b'NIF\x00Textures\\Terrain\\zGHFelixRealm\\zGHFelixRealm.32.-3.-3.dds\x00')
        self.pm('xLODGen Terrain Output - E113/textures/terrain/tamriel/tamriel.32.0.0.dds', b'dds')
        put(self.ctx.game / 'Data/BsaWorld.bsa', bsa_file({'textures/terrain/bsaworld/bsaworld.32.0.0.dds': b'dds'}))
        at(['meshes/terrain/zghfelixrealm/zghfelixrealm_underside.nif'] == lod.prune_orphan_underside_nifs(out_dir, self.ctx)
            and ((ok_nif.is_file() and bsa_nif.is_file()) and (not bad_nif.is_file())))

    def test_non_utf16_translation_txt_recovery_and_allowlists(self):
        rel = 'interface/translations/audio overhaul skyrim_english.txt'
        sc = SimpleNamespace(parsed=[], game=None, providers={rel: [('AOS', self.pm('AOS/Interface/Translations/audio overhaul skyrim_english.txt',
            b'\xff\xfe' + '$AOS_Ambience\tAmbience\r\n$AOS_Magic\tMagic Sounds\r\n'.encode('utf-16-le'))),
            ('FastLean', self.pm('FastLean/Interface/Translations/audio overhaul skyrim_english.txt',
            b'\xff\xfe' + '$AOS_Ambience\t環境音效\r\n$AOS_Magic\t魔法音效\r\n'.encode('utf-16-le'))),
            ('BadCHT', (bad_p := self.pm('BadCHT/Interface/Translations/audio overhaul skyrim_english.txt',
            b'\xef\xbb\xbf' + '$AOS_Ambience\t?å\x95£?\r\n$AOS_Magic\tî\x9d\x83??\r\n'.encode('utf-8', 'ignore'))))]}, winners={rel: ('BadCHT', bad_p)})
        at((got := tr.translation_source(sc, rel, bad_p)).startswith(b'\xff\xfe')
            and _jl('{"$aos_ambience":"環境音效","$aos_magic":"魔法音效"}') == tr._parse_translation_txt_data(got))
        fills = tr._resource_fills(sc, {})
        at(any((r[0] == rel and r[2].startswith(b'\xff\xfe') for r in fills)))
        rel2 = 'interface/translations/solo_english.txt'
        sc2 = SimpleNamespace(parsed=[], game=None, providers={rel2: [('Solo',
            (solo_p := self.pm('Solo/Interface/Translations/solo_english.txt', b'\xef\xbb\xbf$Solo_Key\tIron Sword\r\n')))]},
            winners={rel2: ('Solo', solo_p)})
        at((got2 := tr.translation_source(sc2, rel2, solo_p)).startswith(b'\xff\xfe')
            and {'$solo_key': 'Iron Sword'} == tr._parse_translation_txt_data(got2))
        tq = rjson(modops.ROOT / 'config/texture-qa-allowlist.json')
        ae(8, len([e for e in tq['entries'] if e.get('mod') == 'Warden of the Coast 1.7.5']))
        fe = rjson(modops.ROOT / 'config/final-english-allowlist.json')
        ae(22, len([e for e in fe['entries'] if str(e.get('formid', '')).startswith('glenmoril.esm:')]))

    def test_carbon_r1_dialog_stall_lod_triggers_pbr_rank_and_patch_layouts(self):
        _t0 = self.ctx
        skse_log = 'plugin BakedGoods.dll (00000001 BakedGoods 01090030) loaded correctly (handle 25)\nplugin LingeringSubtitleEngineFix.dll (00000001 Lingering 00010000) loaded correctly (handle 26)\ndispatch message (0) to plugin listeners\nsending message type 0 to plugin 25\n'
        put(_t0.ini / 'SKSE/skse64.log', skse_log)
        _eq(['LingeringSubtitleEngineFix.dll'], ['BakedGoods.dll'], _jl('{"plugin":"BakedGoods.dll","handle":25,"message_type":0}'),
            st._dialog_dlls(_t0, 'Baked Goods', 'LingeringSubtitleEngineFix.dll is already part of Baked Goods, please disable it.'),
            st._dialog_dlls(_t0, 'Baked Goods'), st._data_loaded_stall(skse_log))
        at(st._data_loaded_stall((closed_post := (skse_log + 'dispatched message.\n'))) is None)
        ae(_jl('{"plugin":"BakedGoods.dll","handle":null,"source":"SkyLine.log"}'),
            st._data_loaded_stall(closed_post, '[warn] main thread busy in: BakedGoods.dll\n'))
        put(_t0.game / 'Data/Skyrim.esm', plugin_bytes([]))
        (_0 := self.pm)('M1/ArmorA.esl',
            _plg('[[["G","WRLD",[["WRLD",60,[["EDID","\\u0001BTamriel\\u0000"],["MHDT","\\u0001B\\u0001\\u0001\\u0001\\u0001\\u0001\\u0001\\u0001\\u0001\\'
            'u0001\\u0001\\u0001\\u0001\\u0001\\u0001\\u0001\\u0001"]]]]]],{"masters":["Skyrim.esm"]}]'))
        _0('M2/ArmorB.esl', _plg('[[["G","WRLD",[["WRLD",60,[["EDID","\\u0001BTamriel\\u0000"]]]]]],{"masters":["Skyrim.esm"]}]'))
        _0('LOD/DynDOLOD.esm', _plg('[[],{"masters":["Skyrim.esm"]}]'))
        _0('LOD/DynDOLOD.esp', _plg('[[],{"masters":["Skyrim.esm","DynDOLOD.esm"]}]'))
        _0('LOD/Occlusion.esp', _plg('[[],{"masters":["Skyrim.esm","DynDOLOD.esm"]}]'))
        self.wpf('modlist.txt', '+LOD\n+M2\n+M1\n')
        self.wpf('plugins.txt', '*Skyrim.esm\n*DynDOLOD.esm\n*ArmorA.esl\n*ArmorB.esl\n*DynDOLOD.esp\n*Occlusion.esp\n')
        self.wpf('loadorder.txt', 'Skyrim.esm\nDynDOLOD.esm\nArmorA.esl\nArmorB.esl\nDynDOLOD.esp\nOcclusion.esp\n')
        _, _, _, seeded = st._loot_seed(_t0)
        ae(['ArmorA.esl', 'ArmorB.esl'], seeded)
        xl1 = _f0(_t0, 'xlodgen')
        self.wpf('plugins.txt', '*Skyrim.esm\n*DynDOLOD.esm\n*ArmorB.esl\n*ArmorA.esl\n*DynDOLOD.esp\n*Occlusion.esp\n')
        ae(xl1['~plugin order'], _f0(_t0, 'xlodgen')['~plugin order'])
        _puts(self.mo2, {'overwrite/seasons/serialization.ini': b'[Saves]\nuLoadOrderHash=1\n',
            'overwrite/seasons/mainformswap_win.ini': b'[Forms]\n0x1~Skyrim.esm\n'})
        _0('M1/seasons/rules_win.ini', b'[Forms]\n0x2~Skyrim.esm\n')
        at('seasons/serialization.ini' not in (dyn_in := _f0(_t0, 'dyndolod')) and 'seasons/mainformswap_win.ini' not in dyn_in
            and ('seasons/rules_win.ini' in dyn_in))
        put((bsa_pbr := self.mp('BSA Pack - PBR')) / 'BSAPack.bsa', bsa_file({'textures/pbr/a.dds': b'x'}))
        at(ms.quality_vfs_rank('BSA Pack - PBR', root=bsa_pbr) > 0.45 and (0.675, 0) == (ms.quality_vfs_rank('Clutter - PBR 2K'),
            ms.quality_vfs_rank('TruePBR')))
        _0('BaseMod/Base.esp', _plg('[[],{"masters":["Skyrim.esm"]}]'))
        _0('BaseMod/PBRNifPatcher/rock.json', b'{}')
        _0('PatchMod/Patch.esp', _plg('[[],{"masters":["Skyrim.esm","Base.esp"]}]'))
        _0('PatchMod/PBRNifPatcher/rock.json', b'{"pbr":true}')
        ain('BaseMod', ms.patch_edges(self.mo2, ['PatchMod', 'BaseMod']).get('PatchMod', []))
        for rtype in _jl('["FLST","ENCH","MISC"]'):
            at(rtype in cp.LAYOUT and rtype in cp.ORDER)
        at('formlist' == cp.family_of('FLST', 'LNAM') and cp.family_of('CELL', 'LNAM') is None)

    def test_carbon_r1_shrink_inv_ce_live_1_2_3_grass_faststat_and_cht_cache(self):
        _t2 = self.mo2
        _t1 = self.base
        _t0 = self.ctx
        mflags = _jl('{"Skyrim.esm":true,"Normal.esp":false,"LateMaster.esl":true,"DynDOLOD.esm":true,"DynDOLOD.esp":false,"AfterDyn.esl":true}')
        masters = _jl('{"Skyrim.esm":[],"Normal.esp":["Skyrim.esm"],"LateMaster.esl":["Skyrim.esm"],"DynDOLOD.esm":["Skyrim.esm"],"DynDOLOD.esp":["Skyrim.esm",'
            '"DynDOLOD.esm"],"AfterDyn.esl":["Skyrim.esm","DynDOLOD.esp"]}')
        at((placed := lod.place_lod_plugins(_jl('["Skyrim.esm","Normal.esp","LateMaster.esl","DynDOLOD.esm","DynDOLOD.esp","AfterDyn.esl"]'),
            lambda n: mflags[n], masters_of=lambda n: masters[n])).index('DynDOLOD.esm') < placed.index('Normal.esp')
            and placed.index('LateMaster.esl') < placed.index('Normal.esp') and (placed.index('DynDOLOD.esp') < placed.index('AfterDyn.esl')))
        ae(placed, lod.place_lod_plugins(placed, lambda n: mflags[n], masters_of=lambda n: masters[n]))
        (prof := (_t1 / 'ce1b-prof')).mkdir()
        _puts(prof, {'plugins.txt': '*Skyrim.esm\n*A.esp\n*DynDOLOD.esm\n*DynDOLOD.esp\n',
            'loadorder.txt': 'Skyrim.esm\nGhostOrphan.esp\nA.esp\nDynDOLOD.esp\nDynDOLOD.esm\n'})
        lod.lock_lod_order(prof, lambda n: n.lower().endswith('.esm'), lambda p, t: Path(p).write_text(t, 'utf-8'))
        at([l.lstrip('*') for l in rtxt(prof / 'plugins.txt').splitlines() if l.strip()] == (lo := [l.strip() for l in rtxt(prof / 'loadorder.txt').splitlines() if l.strip()])
            and 'GhostOrphan.esp' not in lo)

        def _grup(label, body, gtype=0):
            lbl = label if isinstance(label, bytes) else _pk('<I', label)
            return _pk('<4sI4sIII', b'GRUP', 24 + len(body), lbl, gtype, 0, 0) + body

        def _ext_esl(cell_fid, child_rec, ofst=b''):
            wb = sub('EDID', b'Tamriel\x00') + (sub('OFST', ofst) if ofst else b'')
            wrld = record('WRLD', 60, [wb])
            cell = record('CELL', cell_fid, [sub('EDID', b'Ext\x00')])
            return plugin_bytes([_grup(b'WRLD', wrld + _grup(60, cell + _grup(cell_fid, child_rec, 6), 1), 0)], masters=['Skyrim.esm'])
        put(_t0.game / 'Data/Skyrim.esm', _plg('[[["G","WRLD",[["WRLD",60,[["EDID","\\u0001BTamriel\\u0000"]]]]]],{}]'))
        (_1 := self.pm)('M/ArmorA.esl', _ext_esl(36865, record('REFR', 16779264, [sub('NAME', b'\x01\x00\x00\x00')]), b'\x01\x02\x03\x04'))
        _1('M/ArmorB.esl', _ext_esl(36866, record('REFR', 16779265, [sub('NAME', b'\x02\x00\x00\x00')])))
        (_0 := self.wpf)('modlist.txt', '+M\n')
        _0('plugins.txt', '*Skyrim.esm\n*ArmorA.esl\n*ArmorB.esl\n')
        d1 = rules.digest(_f0(_t0, 'xlodgen'))
        _0('plugins.txt', '*Skyrim.esm\n*ArmorB.esl\n*ArmorA.esl\n')
        ae(d1, rules.digest(_f0(_t0, 'xlodgen')))
        _1('M/LandA.esp', _ext_esl(36865, record('LAND', 36880, [sub('VHGT', b'\x01' * 12)])))
        _1('M/LandB.esp', _ext_esl(36865, record('LAND', 36880, [sub('VHGT', b'\x02' * 12)])))
        _0('plugins.txt', '*Skyrim.esm\n*LandA.esp\n*LandB.esp\n')
        dl1 = rules.digest(_f0(_t0, 'xlodgen'))
        _0('plugins.txt', '*Skyrim.esm\n*LandB.esp\n*LandA.esp\n')
        at(dl1 != rules.digest(_f0(_t0, 'xlodgen')))
        _0('plugins.txt', '*Skyrim.esm\n*ArmorA.esl\n*ArmorB.esl\n')
        _0('loadorder.txt', 'Skyrim.esm\nArmorA.esl\nArmorB.esl\n')
        r0, s0 = _f3(_t0)
        at(r0 is None)
        st.loot_remember(_t0, s0, _jl('{"status":"PASS","completion_evidence":"loadorder_sha256_changed"}'))
        _1('ModOps - CHT Fill/ModOps - CHT Fill - ArmorA.esp', _plg('[[],{"masters":["Skyrim.esm","ArmorA.esl"]}]'))
        _0('modlist.txt', '+ModOps - CHT Fill\n+M\n')
        _0('plugins.txt', '*Skyrim.esm\n*ArmorA.esl\n*ArmorB.esl\n*ModOps - CHT Fill - ArmorA.esp\n')
        _0('loadorder.txt', 'Skyrim.esm\nArmorA.esl\nArmorB.esl\nModOps - CHT Fill - ArmorA.esp\n')
        r1, _ = _f3(_t0)
        at((r1 is not None and 'PASS' == r1['status']) and '*ModOps - CHT Fill - ArmorA.esp' in rtxt(self.pf('plugins.txt')))
        put((gc_root := self.mp('Grass Cache')) / 'Grass/Tamrielx0000y0000.cgid', b'\x01\x00\x00\x00A')
        put(gc_root / 'Grass/Tamrielx0001y0000.cgid', b'\x01\x00\x00\x00B')
        glog = '1 worldspace(s) with LAND records\nworld Tamriel (0000003C): 2 cell(s) -> out\nwrote 2 file(s), skipped 0, empty 0, failed 0, blades=0\n'
        put(gc_root / '.modops-grass.log', glog)
        wjson(_t0.catalogue,
            {'entries': [],
            'grass_generator': (gcfg := _jl('{"backend":"fasterngio","output_mod":"Grass Cache","reject":"cpu","placement":"vanilla","empty_cells":"write","seasons":"auto","worlds":'
            '["all"]}'))})
        put(_t2 / 'overwrite/SKSE/Plugins/GrassControl.ini', '[GrassConfig]\nUse-grass-cache = true\n')
        _0('modlist.txt', '+Grass Cache\n+M\n')
        fp, _, _ = st._grass_inputs(_t0, gcfg, None, 'DUE')
        wjson(gc_root / '.modops-grass.json', mk('schema status input_fingerprint completeness', 'modops.grass-cache.v1', 'COMPLETE', fp,
            st._grass_completion(gc_root / 'Grass', glog, gcfg)))
        md(_t2 / 'modops')
        with pn(st, '_GRASS_FAST_MIN', 2):
            ae('ALREADY_DONE', st.grass_precache(_t0, execute=False)['status'])
            future_ns = (gc_root / 'Grass').stat().st_mtime_ns + 120000000000
            fail_gf = po(st, '_grass_files', se=AssertionError('fast-stat should skip _grass_files'))
            with po(st.time, 'time_ns', future_ns), fail_gf:
                _eq('ALREADY_DONE', 2, (res_fast := st.grass_precache(_t0, execute=False))['status'], res_fast['cgid_count'])
            put(_t2 / 'overwrite/Grass/Extra.cgid', b'\x01\x00\x00\x00C')
            with po(st.time, 'time_ns', future_ns):
                ae('NEEDS_PRECACHE', st.grass_precache(_t0, execute=False)['status'])
            (_t2 / 'overwrite/Grass/Extra.cgid').unlink()
        self.ppf('Skyrim.ini', b'[General]\nsLanguage=ENGLISH\n[Archive]\nsResourceArchiveList=\n')
        _1('ModA/ModA.esp',
            _plg('[[["G","WEAP",[["WEAP",16779264,[["EDID","\\u0001BSwA\\u0000"],["FULL","\\u0001BIron Blade\\u0000"]]]]]],{"masters":["Skyrim.esm"]}]'))
        _1('ModB/ModB.esp',
            _plg('[[["G","WEAP",[["WEAP",16779265,[["EDID","\\u0001BSwB\\u0000"],["FULL","\\u0001BSteel Axe\\u0000"]]]]]],{"masters":["Skyrim.esm"]}]'))
        _0('modlist.txt', '+ModB\n+ModA\n')
        _0('plugins.txt', '*Skyrim.esm\n*ModA.esp\n*ModB.esp\n')
        _0('loadorder.txt', 'Skyrim.esm\nModA.esp\nModB.esp\n')
        ae(2, len((out1 := tr.build_cht_fill(_t0, _jl('{"Iron Blade":"鐵刃","Steel Axe":"鋼斧"}'), _t1 / 'fill1/ModOps - CHT Fill.esp'))['files']))
        with po(tr, '_fill_one', se=AssertionError('per-plugin cache missed')):
            out2 = tr.build_cht_fill(_t0, _jl('{"Iron Blade":"鐵刃","Steel Axe":"鋼斧","Unrelated Bow":"無關弓"}'), _t1 / 'fill2/ModOps - CHT Fill.esp')
        _eq(2, out1['strings'], len(out2['files']), out2['strings'])
        seen_calls = []
        real_fill_one = tr._fill_one

        def spy_fill_one(plugin, *a, **kw):
            seen_calls.append(plugin['name'])
            return real_fill_one(plugin, *a, **kw)
        with po(tr, '_fill_one', se=spy_fill_one):
            out3 = tr.build_cht_fill(_t0, _jl('{"Iron Blade":"精鐵長刃","Steel Axe":"鋼斧"}'), _t1 / 'fill3/ModOps - CHT Fill.esp')
        _eq(['ModA.esp'], 2, seen_calls, len(out3['files']))
        _1('EarlyMod/Early.esl', _plg('[[],{"masters":["Skyrim.esm"]}]'))
        _0('modlist.txt', '+ModB\n+ModA\n+EarlyMod\n')
        _0('plugins.txt', '*Skyrim.esm\n*Early.esl\n*ModA.esp\n*ModB.esp\n')
        _0('loadorder.txt', 'Skyrim.esm\nEarly.esl\nModA.esp\nModB.esp\n')
        with po(tr, '_fill_one', se=AssertionError('early insert busted cht-fill-cache')):
            out4 = tr.build_cht_fill(_t0, _jl('{"Iron Blade":"精鐵長刃","Steel Axe":"鋼斧"}'), _t1 / 'fill4/ModOps - CHT Fill.esp')
        ae(2, len(out4['files']))
        hoist_probs = lod.placement_problems(placed, lambda n: mflags[n], masters_of=lambda n: masters[n])
        at(any((p.startswith('LOD_MASTER_HOIST:') for p in hoist_probs)), hoist_probs)
        (prof2 := (_t1 / 'ce2b-prof')).mkdir()
        _puts(prof2, {'plugins.txt': '*Skyrim.esm\n*A.esp\n*DynDOLOD.esm\n*DynDOLOD.esp\n',
            'loadorder.txt': 'Skyrim.esm\nUpdate.esm\nccBGSSSE001-Fish.esm\nGhostOrphan.esl\nGhostOrphan.esm\nA.esp\nDynDOLOD.esp\nDynDOLOD.esm\n'})
        lod.lock_lod_order(prof2, lambda n: n.lower().endswith(('.esm', '.esl')), lambda p, t: Path(p).write_text(t, 'utf-8'))
        at('GhostOrphan.esl' not in (lo2 := [l.strip() for l in rtxt(prof2 / 'loadorder.txt').splitlines() if l.strip()]) and 'GhostOrphan.esm' not in lo2
            and ('Update.esm' in lo2) and ('ccBGSSSE001-Fish.esm' in lo2))
        put((ml_path := (_t2 / 'modops/loot-data/Skyrim Special Edition/masterlist.yaml')),
            "plugins:\n  - name: 'Skyrim.esm'\n    req:\n      - 'skse/plugins/Referenced.dll'\n")
        _1('ModA/SKSE/Plugins/Unreferenced.dll', b'v1')
        _1('ModA/SKSE/Plugins/Referenced.dll', b'r1')
        at('skse/plugins/unreferenced.dll' not in (l_in1 := _f0(_t0, 'loot')) and 'skse/plugins/referenced.dll' in l_in1)
        _1('ModA/SKSE/Plugins/Unreferenced.dll', b'v2')
        ae(l_in1, _f0(_t0, 'loot'))
        ml_path.unlink()
        at(('RACE' in cp.LAYOUT and 'RACE' in cp.ORDER) and ('spells', 'keywords') == (cp.family_of('RACE', 'SPLO'), cp.family_of('RACE', 'KWDA')))
        _1('Eng/SKSE/Plugins/EngineFixes.toml', '[Memory]\n')
        _1('Eng/SKSE/Plugins/SSEDisplayTweaks.ini', '[Render]\nFramerateLimit=60\n')
        cs_p = wjson(self.mp('CS/SKSE/Plugins/CommunityShaders/SettingsUser.json'),
            _jl('{"Version":"2-1-2-0","Upscaling":{},"Disable at Boot":{"UnifiedWater":false}}'))
        _0('modlist.txt', '+CS\n+Eng\n')
        _0('plugins.txt', '*Skyrim.esm\n*Vigilant.esm\n')
        st.tune(_t0, hardware=_jl('{"gpu":"NVIDIA GeForce RTX 5090","vram_mib":32768,"refresh_hz":240,"vrr":true}'))
        at(True is sub2(rjson(cs_p), 'Disable at Boot', 'UnifiedWater'))
        t2 = st.tune(_t0, hardware=_jl('{"gpu":"NVIDIA GeForce RTX 5090","vram_mib":32768,"refresh_hz":240,"vrr":true}'))
        cs_row = next((f for f in t2['files'] if f['path'] == str(cs_p)))
        uw_rows = [e for e in cs_row['settings'] if e['section'] == 'Disable at Boot' and e['key'] == 'UnifiedWater']
        at(_jl('[{"section":"Disable at Boot","key":"UnifiedWater","old":true,"new":true}]') == uw_rows and (not cs_row['changed'])
            and ([] == [c for c in t2['changes'] if c.get('key') == 'UnifiedWater']))

    def test_w36_9_owner_terms_unarmed_retry_and_inventory_toast_retry(self):
        import modops_combat_qa as cq
        import modops_owner_terms as ot
        import modops_uiqa as uiqa
        from test_t20_qa import FakeNative, FakeSender
        from test_t8a_combat_qa import Clock, World, rows
        _eq([], [], ot.missing_forms('those who call themselves Aedra', '那群自稱艾德拉之輩', (rules_ot := ot.load_rules())),
            ot.missing_forms('Aedric artifacts', '艾德拉神器', rules_ot))
        clock = Clock()
        shots = []
        world = World(clock)
        real_req = world.request
        unarmed_n = [0]
        lag_until = [None]

        def flaky_req(cmd, guard=None, timeout=6.0):
            if cmd == 'combat_weapon_unarmed':
                unarmed_n[0] += 1
                if unarmed_n[0] == 1:
                    world.calls.append(cmd)
                    return dict(world.s, ok=True, command=cmd)
            r = real_req(cmd, guard=guard, timeout=timeout)
            if cmd == 'combat_weapon_1h' and lag_until[0] is None:
                lag_until[0] = clock.t + 6.5
            if lag_until[0] is not None and clock.t < lag_until[0]:
                r = dict(r, attack_state=1)
            return r
        world.request = flaky_req
        ae(_jt('["PASS","PASS",2]'), (sub2(rows((res_c := cq.run_combat(world, world, capture=lambda l: shots.append(l) or {'path': l + '.png'},
            health_check=lambda: None, window_state=lambda: {'hung': False}, clock=clock.monotonic, sleep=clock.sleep))), 'unarmed', 'status'),
            sub2(rows(res_c), 'power_attack', 'status'), unarmed_n[0]))
        s1 = FakeSender()
        s1.native = (n1 := FakeNative())
        uiqa.run_ui_checks(s1, n1, lambda l: {'path': f'x/{l}.png'}, judge=lambda *a,
            **k: _jl('{"status":"PASS","answer":{"choice":"x","confidence":0.99}}'), health_check=lambda: False, sleep=(sleeps1 := []).append,
            phase='menus', deferred_checks=[])
        at(6.0 in sleeps1 and s1.keys.count('I') >= 2)
        s2 = FakeSender()
        n2 = FakeNative()
        inv_shots = [0]
        s2.native = n2

        def cap2(l):
            if l == 'ui-inventory':
                inv_shots[0] += 1
            return {'path': f'x/{l}-{inv_shots[0]}.png'}

        def judge2(path, prompt, choices, expected, **kw):
            return _jl('{"status":"FAIL","reason":"VISION_WRONG_CHOICE","answer":{"choice":"text_overlap","confidence":0.95}}') if expected == 'screen_ok' and 'ui-inventory' in path and path.endswith('-1.png') else {'status': 'PASS',
                'answer': {'choice': expected, 'confidence': 0.98}}
        at(('PASS', 2) == (uiqa.run_ui_checks(s2, n2, cap2, judge=judge2, health_check=lambda: False, sleep=(sleeps2 := []).append,
            phase='menus')['status'], inv_shots[0]) and sleeps2.count(6.0) >= 3)

    def test_w36_21_dialogue_letterbox_clip_hud_repair_and_rtx5090_lux_lighting(self):
        _t2 = self.base
        _t1 = self.wpf
        _t0 = self.ctx
        import modops_mcm as mcm
        import modops_uiqa as uiqa
        (_0 := self.pm)('ACC/SKSE/Plugins/AlternateConversationCamera.ini', '[Settings]\nbLetterBox=1\nuLetterBoxThickness=175\n')
        _0('DMNI/SKSE/Plugins/DialogueMoreNPCInfo.ini',
            '[General]\niToggleButton = 34\n[Window]\niPosX = 405\niPosY = 320\niScaleX = 100\niScaleY = 100\n[Mods]\nbHandToHand = false\n')
        _0('H2H/HandtoHand.esp', _plg('[[],{"masters":["Skyrim.esm"]}]'))
        _0('BadHUD/MCM/Settings/TrueHUD.ini', '[PlayerWidget]\nfPlayerWidgetX = 1.5\n')
        md(self.mp('ModOps - MCM Presets'))
        _t1('modlist.txt', '+ModOps - MCM Presets\n+ACC\n+DMNI\n+H2H\n+BadHUD\n')
        _t1('plugins.txt', '*Skyrim.esm\n*HandtoHand.esp\n')
        audit = mcm.apply_runtime_settings(_t0, cpu_cores=8, ram_gb=32)
        at('iPosY=430' in (dmni_out := rtxt(self.mp('ModOps - MCM Presets/SKSE/Plugins/DialogueMoreNPCInfo.ini'))).replace(' ', '')
            and 'bHandToHand=true' in dmni_out.replace(' ', ''))
        at(any(('TrueHUD.ini' in w for w in audit['hud_coord_warnings'])), audit['hud_coord_warnings'])
        af(any(('DialogueMoreNPCInfo.ini' in w for w in audit['hud_coord_warnings'])))
        clipped = write_png(_t2 / 'dlg-clipped.png', 320, 200, lambda x, y: _jt('[0,0,0]') if y < 20 or y >= 180 else _jt('[190,190,190]') if 20 <= y < 75
            and (200 <= x <= 235 or 245 <= x <= 300) else _jt('[45,50,45]'))
        two_posts = write_png(_t2 / 'dlg-posts.png', 320, 200, lambda x, y: _jt('[0,0,0]') if y < 20
            or y >= 180 else _jt('[120,110,100]') if 130 <= y < 180 and 150 <= x <= 210 else _jt('[45,50,45]'))
        clean = write_png(_t2 / 'dlg-clean.png', 320, 200, lambda x, y: _jt('[0,0,0]') if y < 20 or y >= 180 else _jt('[190,190,190]') if 35 <= y < 90
            and (200 <= x <= 235 or 245 <= x <= 300) else _jt('[45,50,45]'))
        at(('FAIL', 'WIDGET_CLIPPED_BY_LETTERBOX') == ((v_clip := uiqa.ui_verdict({'path': str(clipped)}, 'dialogue', judge=lambda *a,
            **k: {'status': 'PASS'}))['status'], v_clip['reason']) and (not (uiqa._letterbox_widget_clip({'path': str(two_posts)})
            or uiqa._letterbox_widget_clip({'path': str(clean)}))))
        dark_int = write_png(_t2 / 'int-dark.png', 320, 200, lambda x, y: _jt('[4,4,4]'))
        lit_int = write_png(_t2 / 'int-lit.png', 320, 200, lambda x, y: _jt('[70,65,60]'))
        at(('FAIL', 'INTERIOR_TOO_DARK') == ((mh_dark := uiqa.mod_health_verdict({'path': str(dark_int)}, context='dungeon', judge=lambda *a,
            **k: {'status': 'PASS'}))['status'], mh_dark['reason']) and uiqa.interior_shadow_crush({'path': str(lit_int)}) is None)
        _0('Eng/SKSE/Plugins/EngineFixes.toml', '[Memory]\n')
        _0('Eng/SKSE/Plugins/SSEDisplayTweaks.ini', '[Render]\nFramerateLimit=60\n')
        cs_p = wjson(self.mp('CS/SKSE/Plugins/CommunityShaders/SettingsUser.json'), _jl('{"Version":"2-1-2-0","Upscaling":{},"Disable at Boot":{}}'))
        _0('Lux/Lux.esp', _plg('[[],{"masters":["Skyrim.esm"]}]'))
        _t1('modlist.txt', '+CS\n+Eng\n+Lux\n')
        _t1('plugins.txt', '*Skyrim.esm\n*Lux.esp\n')
        wjson(self.pf('modops-hardware-report.json'), {'gpu': {'vram_bytes': 32 << 30}})
        st.tune(_t0, hardware=(hw5090 := _jl('{"gpu":"NVIDIA GeForce RTX 5090","vram_mib":32768,"refresh_hz":240,"vrr":true}')))
        at(True is sub2((cs_d := rjson(cs_p)), 'Light Limit Fix', 'EnableLocalShadows'))
        _eq(4, _jt('[8,10,0]'), 0, 1.35, 1.25, sub2(cs_d, 'Screen Space Shadows', 'SampleCount'),
            gv(cs_d['Screen Space GI'], 'NumSlices NumSteps ResolutionMode'), sub2(cs_d, 'Image Based Lighting', 'DisableInInteriors'),
            sub2(cs_d, 'Screen Space GI', 'GIStrength'), sub2(cs_d, 'Linear Lighting', 'ambientMult'))
        t2 = st.tune(_t0, hardware=hw5090)
        af(next((f for f in t2['files'] if f['path'] == str(cs_p)))['changed'])
        import modops_fastpath as fp
        sdt = _0('Eng/SKSE/Plugins/SSEDisplayTweaks.ini', b'[Render]\nFramerateLimit=235\n')
        sdt_c = _0('Eng/SKSE/Plugins/SSEDisplayTweaks_Custom.ini', b'[HAVOK]\nEnabled=true\n')
        in1_loot = _f0(_t0, 'loot')
        in1_fp = fp.install_digests(_t0)
        put(sdt, b'\xef\xbb\xbf[Render]\nFramerateLimit=235\n')
        put(sdt_c, b'\xef\xbb\xbf[HAVOK]\nEnabled=true\n')
        _eq(in1_loot, in1_fp, _f0(_t0, 'loot'), fp.install_digests(_t0))
        put(sdt, b'\xef\xbb\xbf[Render]\nFramerateLimit=120\n')
        at(in1_loot != _f0(_t0, 'loot') and in1_fp != fp.install_digests(_t0))
        _0('ConvRead/Convenient Reading.ini', '[Interface]\nfBookDistance=87.0000\nfNoteDistance=77.0000\n[ConvenientReading]\nbHideBookBG=true\n')
        _t1('modlist.txt', '+ModOps - MCM Presets\n+ConvRead\n')
        mcm.apply_runtime_settings(_t0, cpu_cores=8, ram_gb=32)
        at((cr_out := self.mp('ModOps - MCM Presets/Convenient Reading.ini')).is_file()
            and (('fBookDistance=110.0000' in (cr_txt := rtxt(cr_out).replace(' ', '')) and 'fNoteDistance=77.0000' in cr_txt
            and ('bHideBookBG=true' in cr_txt)) and 'PASS' == mcm.verify_runtime_settings(_t0, cpu_cores=8, ram_gb=32)['status']))
        _t1('modlist.txt', '+ModOps - MCM Presets\n')
        mcm.apply_runtime_settings(_t0, cpu_cores=8, ram_gb=32)
        af(cr_out.is_file())

    def test_v1102_screen_candidate_quality_hardening_traps_and_positives(self):
        _t0 = self.subTest
        import modops_sources as src
        cat3 = '3 Textures: landscape, architecture, clutter'
        existing = [{'name': 'Vanilla PBR AIO 1.33.1', 'enabled': True, 'category': cat3},
            {'name': "Tomato's Whiterun PBR", 'enabled': True, 'category': cat3},
            _jl('{"name":"NORDIC UI - Interface Overhaul","enabled":true,"category":"2 UI, HUD, QoL"}'),
            _jl('{"name":"BFCO - Attack Behavior Framework 3.100.11","enabled":true,"category":"7 Animation, combat, movement (OAR/BFCO-compatible)"}'),
            _jl('{"name":"Open Animation Replacer","enabled":true,"category":"7 Animation, combat, movement (OAR/BFCO-compatible)"}'),
            _jl('{"name":"Wyrmstooth 1.20.3","enabled":true,"category":"9 Quests, new lands, dungeons, followers"}'),
            _jl('{"name":"Unslaad SE","enabled":true,"category":"9 Quests, new lands, dungeons, followers"}'),
            _jl('{"name":"Project ja-Kha\'jay- Khajiit NPC Diversity Overhaul 4.08.1","enabled":true,"category":"6 NPC and creature appearance, AI, behav'
            'iour"}')]
        for nm in _jl('["The FPS Mod","Insignificant Object Remover","Shadow Remover","No Grass","Skyrim Ultra Performance Downscale"]'):
            with _t0(trap='VISUAL_DOWNGRADE', name=nm):
                ae(_jt('["VISUAL_DOWNGRADE","VISUAL_DOWNGRADE","VISUAL_DOWNGRADE"]'),
                    (src.screen_candidate_quality({'name': nm}, existing, texture_tier='4K'),
                    src.screen_candidate_quality({'name': nm}, [], texture_tier='4K', has_pbr_stack=False),
                    src.screen_candidate_quality({'name': nm}, [], texture_tier='2K', has_pbr_stack=True)))
                at(src.screen_candidate_quality({'name': nm}, [], texture_tier='1K', has_pbr_stack=False) is None)
        for ok_nm in _jl('["No Grass In Objects NG 2.0.3","Skyrim Priority SE AE - CPU Performance FPS Optimizer","Vampires Cast No Shadow"]'):
            at(src.screen_candidate_quality({'name': ok_nm}, existing, texture_tier='4K') is None, ok_nm)
        for nm in _jl('["Legacy of the Dragonborn Cleaned Textures","LOTD PBR Odds and Ends","SkyTEST - Better sheep","The Men of Winter - Salt and Wind","Proj'
            'ect ja-Kha\'jay - RDO Addon","Beyond Skyrim - Bruma Cleaned Textures","Beyond Skyrim - Bruma PBR","Bijin Family - Salt and Wind Textures'
            ' SE","RS Children - Salt and Wind"]'):
            with _t0(trap='ORPHAN_PATCH', name=nm):
                ae('ORPHAN_PATCH', src.screen_candidate_quality({'name': nm}, existing, texture_tier='4K'))
        for ok_nm in ('Wyrmstooth - PBR', 'Unslaad - NPC Overhaul'):
            at(src.screen_candidate_quality({'name': ok_nm}, existing, texture_tier='4K') is None, ok_nm)
        at(src.screen_candidate_quality({'name': "Project ja-Kha'jay - RDO Addon"},
            [*existing, _jl('{"name":"Relationship Dialogue Overhaul - RDO SE Final","enabled":true}')], texture_tier='4K') is None)
        for nm in _jl('["Pfuscher\'s mods - AIO","Riton Solitude","Ancient AF Windhelm","Tomato\'s Wood 4k","Custom Solitude Architecture Overhaul 4K"]'):
            with _t0(trap='SHADOWED_BY_PBR', name=nm):
                ae('SHADOWED_BY_PBR', src.screen_candidate_quality({'name': nm, 'category': cat3}, existing, texture_tier='4K'))
        for ok_nm in _jl('["Riton\'s PBR fort dawnguard","Ancient AF Windhelm Complex Material and PBR","Tomato\'s Solitude Remastered - PBR-CPM 4K"]'):
            at(src.screen_candidate_quality({'name': ok_nm, 'category': cat3}, existing, texture_tier='4K') is None, ok_nm)
        for nm in _jl('["Dark\'s Menu Replacers","Dear Diary","Dear Diary Dark Mode","Untarnished UI"]'):
            with _t0(trap='UI_CONFLICT', name=nm):
                at('UI_CONFLICT' == src.screen_candidate_quality({'name': nm, 'category': '2 UI, HUD, QoL'}, existing, texture_tier='4K')
                    and src.screen_candidate_quality({'name': nm, 'category': '2 UI, HUD, QoL'}, [], texture_tier='4K') is None)
        for ok_nm in _jl('["Dear Diary - Nordic UI Patch","Custom Skills Menu NORDIC UI Patch","SkyUI Weapons Pack SE_Dear Diary Keywords"]'):
            at(src.screen_candidate_quality({'name': ok_nm, 'category': '2 UI, HUD, QoL'}, existing, texture_tier='4K') is None, ok_nm)
        for cand in _jt('[{"name":"Elden Sword Definitive (MCO | BFCO)","file_name":"Elden Sword Definitive (MCO - SCAR)"},{"name":"MCO | BFCO ER LightGreatsword'
            's Complete","file_name":"MCO LightGreatswords Complete"},{"name":"Nioh Spear (MCO | BFCO)","file_name":"ADXP Nioh Spear"},{"name":"For H'
            'onor Sword (MCO | BFCO)","file_name":"For Honor (SkySA)"}]'):
            with _t0(trap='INCOMPATIBLE_ANIMATION', file_name=cand['file_name']):
                ae('INCOMPATIBLE_ANIMATION', src.screen_candidate_quality(cand, existing, texture_tier='4K'))
        for cand in _jt('[{"name":"Elden Sword Definitive (MCO | BFCO)","file_name":"Elden Sword Definitive - BFCO Version"},{"name":"BFCO - elden rim moveset co'
            'llection","file_name":"BFCO elden rim (MCO Annotations)"},{"name":"Katana Moveset (MCO | BFCO)","file_name":"Katana Moveset OAR MCO"},{"'
            'name":"Elden Sword Definitive (MCO | BFCO)","file_name":""}]'):
            at(src.screen_candidate_quality(cand, existing, texture_tier='4K') is None, cand)
        ae('ORPHAN_PATCH', src.screen_candidate_quality({'name': 'Botox of Skyrim - Patch Hub - NPC Overhaul'},
            (ex_wild := [*existing, _jl('{"name":"Skyrim - A Mountainous Experience","enabled":true}')]), texture_tier='4K'))
        for ok_cand in ({'name': 'Rigmor of Bruma'}, {'name': 'Remove Default Outfit - RDO'}, {'name': 'Realistic Water Two SE (RWT)'},
            {'name': "Edmond's SkyTEST - Realistic Animals and Predators - Lite"},
            _jl('{"name":"Better Wine Labels - Vanilla and Legacy of the Dragonborn","file_name":"Vanilla Version"}'),
            _jl('{"name":"Wiseman303\'s Flora Fixes for Bruma and Wyrmstooth SE","file_name":"Wiseman303\'s Flora Fixes for Wyrmstooth"}'),
            {'name': 'EEKs Mountain Flowers SSE', 'category': cat3}, {'name': 'My Road Signs are Beautiful', 'category': cat3},
            {'name': 'Glorious Solitude Door Replacer SE', 'category': cat3}, {'name': "Tomato's Whiterun", 'nexus_category': 'PBR', 'category': cat3},
            _jl('{"name":"Phoenix Legacy - Epic Music-UI Overhaul -","category":"10 Audio, music, immersion","nexus_category":"Audio"}'),
            _jl('{"name":"Footprints - The Soul Cairn","file_name":"Footprints - The Soul Cairn - No Grass"}')):
            at(src.screen_candidate_quality(ok_cand, ex_wild, texture_tier='4K') is None, ok_cand)

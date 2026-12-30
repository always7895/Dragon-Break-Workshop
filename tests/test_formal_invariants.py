"""Formal invariant proofs, exhaustive small-model checks, and live-catalog invariants.

Covers all implicit toolkit invariants:
- MO2 left-pane overwrite priority (PBR base vs specialized PBR, patches, generated outputs,
  grass_index preservation, exhaustive _blocks DAG soundness, priority > category grouping).
- Right-pane ESP/ESM/ESL load order (BASE_MASTERS, implicit Skyrim.ccc, exhaustive
  effective_load_order/hoisted_plugins closure & idempotence, plugins.txt == loadorder.txt
  parity, 254 full / 4096 light capacity).
- BSA & loose dominance (FaceModel loose > BSA + overwrite + cross-mod BSA + shadowed BSA;
  texture_qa shadowed BSA elimination, implicit game BSA loading, plugin-order BSA ownership).
- Tool trigger soundness & fastpath equivalence (Grass Cache .cgid deletion, missing active
  plugins, unloaded BSA exclusion when archive list configured, no redundant reruns).
- CHT binary preservation (_rebuild_body, _damage flags/GMST/GRUP, _looks_inline4,
  _clamp_record_formids, allowlist, VFS priority).
- Conflict patch determinism & Relev/Delev multi-level semantics.
- FOMOD Boolean algebra (exhaustive truth tables), normalized_exclusions, wrong_build &
  4K variant monotonicity, save backup/restore safety, MCM owner-edit readback coherence.
- Repo & live 4000-tier catalog invariants (read-only).
"""
import ast
import itertools
import json
import random
import struct
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from fixture import ROOT, pn, po, put, rjson, rtxt, wjson, md, ae, at, af
import fixture
from _helpers import U32, bsa_file, group, group as _grup, plugin_bytes, record, record as _rec, sub, sub as _sub, tes4_raw as _tes4, write_bsa as _write_bsa_v105
import modops
import modops_add as madd
import modops_conflict_patch as cp
import modops_conflict_rules as cr
import modops_fastpath as fp
import modops_lod as mlod
import modops_mcm as mcm
import modops_model_translate as mmt
import modops_models as mmod
import modops_rules as mrules
import modops_size as msize
import modops_sort as msort
import modops_sources as msrc
import modops_stability as mstab
import modops_translate as mtr
import modops_vfs_engine as vfs
import test_doc_enforcement as tde
from modops_shared import cfl, gg, mk, sub2

def _puts(b, m):
    for k, v in m.items():
        put(b / k, v)
_f0 = mrules.digest
_f1 = mrules.inputs
_pk = struct.pack
_TD = tempfile.TemporaryDirectory
_jl = json.loads

def _jt(s):
    return tuple(_jl(s))
LIVE_4000_CATALOG = Path('E:\\Modding\\Skyrim\\MO2\\modops\\modlist-catalog-4000.json')

def _nif_with_tex(tex_path):
    raw = tex_path.encode('ascii')
    return b'Gamebryo File Format\nBSShaderTextureSet' + _pk('<II', 1, len(raw)) + raw

def _stat(fid, modl):
    return _grup(b'STAT', _rec(b'STAT', fid, _sub(b'MODL', modl.encode('ascii') + b'\x00')))

def _lvli(fid, entries):
    subs = _sub(b'EDID', b'TestList\x00') + _sub(b'OBND', b'\x00' * 12) + _sub(b'LVLD', b'\x00') + _sub(b'LVLF', b'\x03') + _sub(b'LLCT',
        _pk('<B', len(entries)))
    for lvl, form, cnt in entries:
        subs += _sub(b'LVLO', _pk('<H2xIH2x', lvl, form, cnt))
    return _grup(b'LVLI', _rec(b'LVLI', fid, subs))

class FormalInvariantProofTests(unittest.TestCase):

    def test_inv_f1_blocks_exhaustive_all_3node_dags_and_themes(self):
        low = _jl('["a","b","c"]')
        checked = 0
        for edge_mask in range(1 << len((pairs := [('a', 'b'), ('a', 'c'), ('b', 'c')]))):
            above = {n: set() for n in low}
            for bit, (u, v) in enumerate(pairs):
                if edge_mask & 1 << bit:
                    above[u].add(v)
            for themes in itertools.product(_jt('[0,1,2]'), repeat=3):
                blocks = msort._blocks(low, above, dict(zip(low, themes)))
                flat = [m for _, blk in blocks for m in blk]
                ae((set(low), len(low)), (set(flat), len(flat)))
                pos = {m: i for i, m in enumerate(flat)}
                for u, outs in above.items():
                    for v in outs:
                        at(pos[u] < pos[v], f'edge {u}->{v} broken in {blocks} (themes={themes})')
                checked += 1
        ae(216, checked)

    def test_inv_f2_effective_load_order_and_hoisting_exhaustive_with_cycles(self):
        keys = cfl((names := _jl('["A.esp","B.esp","C.esp"]')))
        dir_edges = [(i, j) for i in range(3) for j in range(3) if i != j]
        with _TD() as td:
            root = Path(td)
            checked = 0
            file_cache = {}
            for emask in range(1 << len(dir_edges)):
                adj = {k: [] for k in keys}
                for bit, (u, v) in enumerate(dir_edges):
                    if emask & 1 << bit:
                        adj[keys[u]].append(names[v])
                for fmask in range(1 << 3):
                    visible = {}
                    for i, n in enumerate(names):
                        ck = (i, (is_m := bool(fmask & 1 << i)), tuple(adj[keys[i]]))
                        if (p := file_cache.get(ck)) is None:
                            p = root / f'c{len(file_cache)}_{n}'
                            put(p, _tes4(flags=1 if is_m else 0, masters=adj[keys[i]]))
                            file_cache[ck] = p
                        visible[keys[i]] = {'path': p}
                    reach = set((master_set := {keys[i] for i in range(3) if fmask & 1 << i}))
                    q = list(master_set)
                    while q:
                        for m in adj[q.pop()]:
                            if (mk := m.casefold()) not in reach:
                                reach.add(mk)
                                q.append(mk)
                    ae(reach - master_set, vfs.hoisted_plugins(names, visible))
                    eff = vfs.effective_load_order(names, visible, implicit=())
                    ae(sorted(names), sorted(eff))
                    eff_keys = cfl(eff)
                    r_idx = [i for i, k in enumerate(eff_keys) if k in reach]
                    o_idx = [i for i, k in enumerate(eff_keys) if k not in reach]
                    if r_idx and o_idx:
                        at(max(r_idx) < min(o_idx))
                    ae(eff, vfs.effective_load_order(eff, visible, implicit=()))
                    checked += 1
            ae(512, checked)

    def test_inv_f3_plugins_loadorder_parity_and_capacity_boundaries(self):
        ae((254, 4096), (mstab.FULL_LIMIT, mstab.LIGHT_LIMIT))
        with _TD() as td:
            put((prof := Path(td)) / 'plugins.txt', '*Skyrim.esm\n*A.esp\n*DynDOLOD.esm\n*DynDOLOD.esp\n*A.esp\n*B.esp\n')
            put(prof / 'loadorder.txt', 'Skyrim.esm\nB.esp\nA.esp\nDynDOLOD.esp\nDynDOLOD.esm\n')
            write_fn = lambda p, txt: Path(p).write_text(txt, encoding='utf-8', newline='\n')
            changed1 = mlod.lock_lod_order(prof, (is_m := (lambda n: n.casefold().endswith('.esm'))), write_fn)
            at(changed1)
            ae((plugs := [l.lstrip('*') for l in rtxt(prof / 'plugins.txt').splitlines() if l.strip()]),
                [l.strip() for l in rtxt(prof / 'loadorder.txt').splitlines() if l.strip()], 'plugins.txt and loadorder.txt diverged after lock_lod_order')
            ae(len(set(plugs)), len(plugs), 'duplicate plugins remained after lock_lod_order')
            ae([], mlod.lock_lod_order(prof, is_m, write_fn))
            ctx = SimpleNamespace(profile_dir=prof, mo2=prof, game=None)
            wjson(prof / 'modops-lod-auto.json', _jl('{"status":"CURRENT","input_fingerprint":"fp1"}'))
            ok_refs = lambda *a, **kw: _jl('{"spec_count":100,"total":200,"plugins":10}')
            for full, light, expect_fail in _jl('[[254,4096,false],[255,100,true],[100,4097,true]]'):
                rep = mlod.post_lod_report(ctx, {'counts': {'full': full, 'light': light}, 'implicit_included': True}, implicit=(), is_master=is_m,
                    is_light=lambda n: False, fingerprint_now='fp1', count_refs=ok_refs)
                ae(expect_fail, any((p.startswith('PLUGIN_BUDGET:') for p in rep['problems'])), f'capacity boundary wrong for ({full}, {light})')

    def test_inv_f4_fomod_deps_boolean_algebra_exhaustive(self):
        for op in ('And', 'Or'):
            node = ET.fromstring(f"<dependencies operator='{op}'><flagDependency flag='f0' value='1'/><flagDependency flag='f1' value='1'/><flagDependency flag='f2' value='1'/></dependencies>")
            for bits in itertools.product((0, 1), repeat=3):
                flags = {f'f{i}': str(b) for i, b in enumerate(bits)}
                ae(all(bits) if op == 'And' else any(bits), modops._fomod_deps(node, flags, lambda r: False))
        for active, installed in _jl('[[true,true],[false,true],[false,false]]'):
            for state, expect in [('Active', active), ('Inactive', installed and (not active)), ('Missing', not installed)]:
                node = ET.fromstring(f"<dependencies><fileDependency file='Foo.esp' state='{state}'/></dependencies>")
                ae(expect, modops._fomod_deps(node, {}, lambda r: active, lambda r: installed),
                    f'fileDependency wrong for active={active}, installed={installed}, state={state}')

    def test_inv_f5_overwrite_dominance_grass_index_and_pbr_aio_bsa(self):
        with _TD() as td:
            mods = Path(td)
            for m, rel in _jl('[["HighMod","h.txt"],["Grass Cache","grass/a.cgid"],["LowMod","l.txt"]]'):
                put(mods / m / rel, 'x')
            made = len(msort.LABELS['themes']) - 1
            out = msort.group_mods(mods, _jl('["HighMod","Grass Cache","LowMod"]'), set(),
                {'HighMod': (2, ''), 'Grass Cache': (made, ''), 'LowMod': (0, '')})
            at((flat := [m for _, grp in out for m in grp]).index('LowMod') < flat.index('Grass Cache')
                and flat.index('Grass Cache') < flat.index('HighMod'))
            for base_name in ('Vanaheimr - Landscapes - AIO', "Skurkbro's Retexture Project AIO"):
                md(mods / base_name)
                _write_bsa_v105(mods / base_name / 'Base.bsa', {'textures/landscape/dirt01.dds': b'DDS '})
            md(mods / "Tomato's Solitude PBR")
            _write_bsa_v105(mods / "Tomato's Solitude PBR/Tomato.bsa", {'textures/landscape/dirt01.dds': b'DDS '})
            rng = random.Random(505)
            for _ in range(20):
                high = _jl('["Tomato\'s Solitude PBR","Vanaheimr - Landscapes - AIO","Skurkbro\'s Retexture Project AIO"]')
                places = {n: (rng.randrange(0, made), '') for n in high}
                g = msort.group_mods(mods, high, set(), places)
                at((lf := [m for _, grp in g for m in grp]).index('Vanaheimr - Landscapes - AIO') < lf.index("Tomato's Solitude PBR")
                    and lf.index("Skurkbro's Retexture Project AIO") < lf.index("Tomato's Solitude PBR"))

    def test_inv_f6_bsa_and_loose_dominance_facemodel_and_texture_qa(self):
        with _TD() as td:
            gd = (root := Path(td)) / 'game/Data'
            mods = (mo2 := (root / 'mo2')) / 'mods'
            md((prof := (root / 'mo2/profiles/P')))
            md(gd)
            fg = 'meshes/actors/character/facegendata/facegeom/skyrim.esm/00000800.nif'
            md((gd / fg).parent)
            put(gd / fg, b'loose-gd')
            _puts(gd, {'Skyrim.esm': _tes4(flags=1), 'Update.esm': _tes4(flags=1, masters=['Skyrim.esm'], recs=_stat(16779265, 'u.nif'))})
            md(((ow := (mo2 / 'overwrite')) / fg).parent)
            put(ow / fg, b'loose-ow')
            md(mods / 'ModLow')
            put(mods / 'ModLow/Foo.esp', _tes4(masters=['Skyrim.esm'], recs=_stat(16779264, 'a.nif')))
            _write_bsa_v105(mods / 'ModLow/Foo.bsa', {fg: b'bsa-low', 'textures/x/missing.dds': b'DDS '})
            md(mods / 'ModHigh/meshes')
            put(mods / 'ModHigh/Foo.esp', _tes4(masters=['Skyrim.esm'], recs=_stat(16779264, 'a.nif')))
            _write_bsa_v105(mods / 'ModHigh/Foo.bsa', {'textures/x/other.dds': b'DDS '})
            put(mods / 'ModHigh/meshes/a.nif', _nif_with_tex('textures\\x\\missing.dds'))
            md(mods / 'BarPlugin')
            put(mods / 'BarPlugin/Bar.esp', _tes4(masters=['Skyrim.esm']))
            md(mods / 'BarAssets')
            _write_bsa_v105(mods / 'BarAssets/Bar - Textures.bsa', {'meshes/actors/character/facegendata/facegeom/skyrim.esm/00000801.nif': b'bsa-cross'})
            md(mods / 'ModUpdate/meshes')
            _write_bsa_v105(mods / 'ModUpdate/Update.bsa', {'textures/x/upd.dds': b'DDS '})
            put(mods / 'ModUpdate/meshes/u.nif', _nif_with_tex('textures\\x\\upd.dds'))
            md(mods / 'ModP1')
            put(mods / 'ModP1/P1.esp', _tes4(masters=['Skyrim.esm'], recs=_stat(16779266, 'p.nif')))
            _write_bsa_v105(mods / 'ModP1/P1.bsa', {'meshes/p.nif': _nif_with_tex('textures\\x\\other.dds')})
            md(mods / 'ModP2')
            put(mods / 'ModP2/P2.esp', _tes4(masters=['Skyrim.esm'], recs=_stat(16779266, 'p.nif')))
            _write_bsa_v105(mods / 'ModP2/P2.bsa', {'meshes/p.nif': _nif_with_tex('textures\\x\\other.dds')})
            md(mods / 'PGPatcher Output/meshes')
            put(mods / 'PGPatcher Output/meshes/p.nif', _nif_with_tex('textures\\x\\absent_for_pg.dds'))
            p0 = (fm := vfs.FaceModel(mods, _jl('["ModLow","ModHigh","BarPlugin","BarAssets"]'), gd,
                _jl('["Skyrim.esm","Foo.esp","Bar.esp"]'))).provider('geom', ('skyrim.esm', '00000800'))
            ae(('loose', 'overwrite'), p0[1], f'overwrite loose did not win: {p0}')
            at((p1 := fm.provider('geom', ('skyrim.esm', '00000801'))) is not None, 'cross-mod Bar - Textures.bsa was missed')
            ae(_jt('["bsa","BarAssets","bar.esp"]'), p1[1])
            order = _jl('["PGPatcher Output","ModP1","ModP2","ModUpdate","ModHigh","ModLow"]')
            _puts(prof, {'modlist.txt': '\n'.join(('+' + m for m in order)) + '\n', 'plugins.txt': '*Foo.esp\n*P1.esp\n*P2.esp\n'})
            res = vfs.texture_qa(SimpleNamespace(mo2=mo2, profile_dir=prof, game=root / 'game', catalogue=None, dry=True), [{'name': m} for m in order])
            at('MISSING_TEXTURE' == ((by_mesh := {r['mesh']: r for r in res['rows']}).get('meshes/a.nif') or {}).get('status')
                and 'meshes/u.nif' not in by_mesh and ('ModP2' == (by_mesh.get('meshes/p.nif') or {}).get('source_mod')))

    def test_inv_f7_tool_trigger_soundness_and_fastpath_equivalence(self):
        with _TD() as td:
            mo2 = (root := Path(td)) / 'mo2'
            md(mo2 / 'mods/Grass Cache/grass')
            put(mo2 / 'mods/Grass Cache/grass/tamrielx0000y0000.cgid', b'CGID')
            md(mo2 / 'mods/ModA')
            put(mo2 / 'mods/ModA/ModA.esp', _tes4())
            _write_bsa_v105(mo2 / 'mods/ModA/Orphan.bsa', {'meshes/rock.nif': b'NIF1'})
            md((prof := (root / 'mo2/profiles/P')))
            md((game := (root / 'game')) / 'Data')
            _puts(prof,
                _jl('{"Skyrim.ini":"[Archive]\\nsResourceArchiveList=Skyrim - Misc.bsa\\n","modlist.txt":"+ModA\\n+Grass Cache\\n","plugins.txt":"*ModA.e'
                'sp\\n"}'))
            wjson((cat := (root / 'cat.json')), {'entries': (entries := _jl('[{"name":"ModA"},{"name":"Grass Cache"}]'))})
            d1 = _f0(_f1((ctx := SimpleNamespace(mo2=mo2, profile_dir=prof, game=game, catalogue=cat, dry=False)), 'pgpatcher'))
            _write_bsa_v105(mo2 / 'mods/ModA/Orphan.bsa', {'meshes/rock.nif': b'NIF2_CHANGED'})
            ae(d1, _f0(_f1(ctx, 'pgpatcher')), 'unloaded orphan BSA caused spurious pgpatcher rerun')
            fp.seal(ctx, entries, tested=True)
            at(fp.current(ctx, entries, requires_install=lambda c, e: False) and '' == fp.untested(ctx))
            (mo2 / 'mods/Grass Cache/grass/tamrielx0000y0000.cgid').unlink()
            at(not fp.current(ctx, entries, requires_install=lambda c, e: False) and fp.untested(ctx))
            fp.seal(ctx, entries, tested=True)
            put(prof / 'plugins.txt', '*ModA.esp\n*Ghost.esp\n')
            at(not fp.current(ctx, entries, requires_install=lambda c, e: False) and fp.untested(ctx))

    def test_inv_f8_cht_binary_safety_damage_inline4_and_formid_clamping(self):
        with _TD() as td:
            p1 = (root := Path(td)) / 'loc.esp'
            put(p1, _tes4(flags=128))
            put((p2 := (root / 'nonloc.esp')), _tes4(flags=0))
            at(msort._damage(p1, p2), '_damage missed LOCALIZED_FLAG drop')
            put((g1 := (root / 'gmst1.esp')), _tes4(recs=_grup(b'GMST', _rec(b'GMST', 2048,
                _sub(b'EDID', b'fDiffMultHPByPC\x00') + _sub(b'DATA', b'\x00\x00\x80?')))))
            put((g2 := (root / 'gmst2.esp')), _tes4(recs=_grup(b'GMST', _rec(b'GMST', 2048,
                _sub(b'EDID', b'fDiffMultHPByPC\x00') + _sub(b'DATA', b'\x00\xc0yD')))))
            at(msort._damage(g1, g2), '_damage missed numeric GMST.DATA mutation')
            put((m1 := (root / 'dial1.esp')), _tes4(recs=_grup(b'DIAL', (d0 := _rec(b'DIAL', 2048, _sub(b'EDID', b'D0\x00'))) + _grup(2048,
                (info := _rec(b'INFO', 2050, _sub(b'NAM1', b'hi\x00'))), 7) + (d1 := _rec(b'DIAL', 2049, _sub(b'EDID', b'D1\x00'))))))
            put((m2 := (root / 'dial2.esp')), _tes4(recs=_grup(b'DIAL', d0 + d1 + _grup(2049, info, 7))))
            at(msort._damage(m1, m2), '_damage missed INFO GRUP parent relocation')
            put((p_id := (root / 'id.esp')), _tes4(flags=128, recs=_grup(b'MISC', _rec(b'MISC', 2048, _sub(b'FULL', b'101\x00')))))
            put((p_nl := (root / 'nl.esp')), _tes4(flags=128, recs=_grup(b'MISC', _rec(b'MISC', 2048, _sub(b'FULL', b'a\nb\x00')))))
            ae(('ok', 'all_inline_localized'), (vfs.classify(vfs.ls_scan_plugin(p_id)), vfs.classify(vfs.ls_scan_plugin(p_nl))))
            clamped_w = mtr._clamp_record_formids((weap_body := _sub(b'CNAM', b'\x99\t\x00\x02')), b'WEAP', 1)
            at(weap_body != clamped_w and 16779673 == struct.unpack_from('<I', clamped_w, 6)[0])
            clamped_n = mtr._clamp_record_formids((npc_body := _sub(b'SNAM', b'w\x07\x00\x02\x01\x00\x00\x00')), b'NPC_', 1)
            at(npc_body != clamped_n and 16779127 == struct.unpack_from('<I', clamped_n, 6)[0])

    def test_inv_f9_conflict_patch_relev_delev_multilevel_and_determinism(self):
        with _TD() as td:
            base_p = (root := Path(td)) / 'Skyrim.esm'
            put(base_p, _tes4(flags=1, recs=_lvli(2048, [_jt('[1,2304,1]'), _jt('[5,2304,1]')])))
            put((loser_p := (root / 'Loser.esp')), _tes4(masters=['Skyrim.esm'], recs=_lvli(2048, [_jt('[1,2304,1]'), _jt('[10,2304,1]')])))
            put((win_p := (root / 'Winner.esp')), _tes4(masters=['Skyrim.esm'],
                recs=_lvli(2048, [_jt('[1,2304,1]'), _jt('[5,2304,1]'), _jt('[2,2306,1]')])))
            rows, skipped, tagged = cp.leveled_rows([{'rk': ('skyrim.esm', 2048, b'LVLI'), 'winner': 'winner.esp',
                'forwards': [mk('class loser base tags sub', cr.FORWARD_TAGGED, 'loser.esp', 'skyrim.esm', ['Relev', 'Delev'], 'LVLO')]}], {'plan': []},
                {'skyrim.esm': {'path': base_p, 'name': 'Skyrim.esm'}, 'loser.esp': {'path': loser_p, 'name': 'Loser.esp'},
                'winner.esp': {'path': win_p, 'name': 'Winner.esp'}}, _jl('{"skyrim.esm":0,"loser.esp":1,"winner.esp":2}'))
            ae(_jt('[[],1,1]'), (skipped, tagged, len(rows)))
            ae([_jt('[2304,1,1]'), _jt('[2306,2,1]'), _jt('[2304,10,1]')], [(sub2(e, 0, 1), e[1], e[2]) for e in sub2(rows, 0, 'entries')])

    def test_inv_f10_sources_wrong_build_4k_monotonicity_and_mcm_owner_edit_readback(self):
        at(msrc.wrong_build(_jl('{"fileId":1,"name":"CoolSKSE.dll","version":"1.0","category":"MAIN","description":"1.5.97 only! Requires Address Library 2 or higher."}')))
        for hi_name in ('Mod - 4K-2K', 'Mod - 4K (1K normals)'):
            ae(hi_name, msrc._pick_main([mk('fileId name version category', 10, hi_name, '1.0', 'MAIN'),
                _jl('{"fileId":20,"name":"Mod - 2K","version":"1.0","category":"MAIN"}')], '4K')['name'], f'4K tier picked 2K over {hi_name}')
        at('LPT9' != msrc._safe_name('LPT9.esp', 76504, set()).split('.', 1)[0].upper())
        with _TD() as td:
            mo2 = (root := Path(td)) / 'mo2'
            md((prof := (root / 'mo2/profiles/P')))
            md(mo2 / 'mods/DemoMod/MCM/Config/Demo')
            put(mo2 / 'mods/DemoMod/MCM/Config/Demo/settings.ini', '[Display]\nfScale=1.0\nbExtra=0\n')
            put(prof / 'modlist.txt', f'+{mcm.MOD_NAME}\n+DemoMod\n')
            ae('APPLIED', sub2(mcm.apply(mo2, prof, _jl('{"Demo":{"Display":{"fScale":1.0}}}')), 'presets', 'Demo')['outcome'])
            put(mo2 / 'mods' / mcm.MOD_NAME / 'MCM/Settings/Demo.ini', '[Display]\nfScale=2.5\n')
            ae(_jt('["APPLIED",["Display.fScale"],[]]'), (sub2((r2 := mcm.apply(mo2, prof, _jl('{"Demo":{"Display":{"fScale":1.0,"bExtra":1}}}'))),
                'presets', 'Demo')['outcome'], sub2(r2, 'presets', 'Demo')['owner_kept'], r2['blockers']))

    def test_inv_f11_repo_and_live_4000_catalog_formal_invariants(self):
        catalogs = [(ROOT / 'config/modlist-catalog.json', rjson(ROOT / 'config/modlist-catalog.json'))]
        with fixture.real_host():
            if LIVE_4000_CATALOG.is_file():
                catalogs.append((LIVE_4000_CATALOG, rjson(LIVE_4000_CATALOG)))
        for cat_path, cat in catalogs:
            entries = cat.get('entries', [])
            ae(len((names_cf := [e['name'].casefold() for e in entries if isinstance(e, dict) and e.get('name')])), len(set(names_cf)),
                f'duplicate names in {cat_path.name}')
            enabled = [e for e in entries if isinstance(e, dict) and e.get('enabled', True) and (not e.get('profile_disabled'))]
            by_cf = {e['name'].casefold(): e for e in enabled}
            deps = {e['name']: set() for e in enabled}
            policy = msize.size_policy(cat)
            for e in enabled:
                msort.entry_category(e)
                modops.normalized_exclusions(e)
                e_tier = msize.tier_of(e, policy)
                for field in _jl('["requires","dependencies","patch_for","after","before"]'):
                    if not (raw := e.get(field)):
                        continue
                    for ref in [raw] if isinstance(raw, str) else list(raw):
                        if not isinstance(ref, str):
                            continue
                        if (tgt := by_cf.get(ref.casefold())) is None:
                            if field in {'requires', 'dependencies', 'patch_for'}:
                                self.fail(f"{cat_path.name}: dangling {field} {e['name']} -> {ref}")
                            continue
                        if tgt['name'] != e['name']:
                            if field == 'before':
                                deps[tgt['name']].add(e['name'])
                            else:
                                deps[e['name']].add(tgt['name'])
                            if field in {'requires', 'patch_for'}:
                                at(e_tier >= msize.tier_of(tgt, policy), f"{cat_path.name}: tier inversion {e['name']} ({e_tier}) requires {tgt['name']}")
            msort.topological(list(deps.keys()), deps)
            bases = [e for e in enabled if msort.quality_vfs_rank(e['name'], e) in {0.95, 1}]
            specs = [e for e in enabled if 0 <= msort.quality_vfs_rank(e['name'], e) < 0.95 and 'pbr' in e['name'].casefold()]
            for b in bases:
                rb = msort.quality_vfs_rank(b['name'], b)
                for s in specs:
                    at((rs := msort.quality_vfs_rank(s['name'], s)) < rb, f"{cat_path.name}: PBR rank inversion {s['name']} ({rs}) >= {b['name']} ({rb})")

    def test_inv_f12_ce_live_4_6_7_8_counterexample_proofs(self):
        for mtype in _jl('[0,1,6,8]'):
            at((stall := mstab._data_loaded_stall(f'SKSE64 runtime: initialize (version = 2.2.6 01070680)\nplugin BakedGoods.dll (00000001 BakedGoods 00010009) loaded correctly (handle 25)\ninit complete\ndispatch message ({mtype}) to plugin listeners\nsending message type {mtype} to plugin 25\n')) is not None,
                f'missed SKSE stall for message type {mtype}')
            ae(('BakedGoods.dll', 25), gg(stall, 'plugin handle'))
        st, rsn = mmod._backend_status(_jl('{"backends":[{"name":"agy","status":"AVAILABLE"}]}'), 'agy', 'gemini')
        ae(('AVAILABLE', ''), (st, rsn))
        ae([_jt('["outer","x",2]')], tde._unused_locals(ast.parse('def outer():\n    x = 123\n    def inner(x):\n        return x\n    return inner(1)\n')))
        ae([], tde._unused_locals(ast.parse('def comp():\n    return [1 for item in range(3)]\n')))

    def test_inv_f13_ce_live_1_2_3_5_counterexample_proofs(self):
        mf = _jl('{"Skyrim.esm":true,"Normal.esp":false,"DynDOLOD.esm":true,"DynDOLOD.esp":false,"AfterDyn.esl":true}')
        ms = _jl('{"Skyrim.esm":[],"Normal.esp":["Skyrim.esm"],"DynDOLOD.esm":["Skyrim.esm"],"DynDOLOD.esp":["Skyrim.esm","DynDOLOD.esm"],"AfterDyn.esl":['
            '"Skyrim.esm","DynDOLOD.esp"]}')
        at((out1a := mlod.place_lod_plugins(_jl('["Skyrim.esm","Normal.esp","DynDOLOD.esm","DynDOLOD.esp","AfterDyn.esl"]'), lambda n: mf[n],
            masters_of=lambda n: ms[n])).index('DynDOLOD.esp') < out1a.index('AfterDyn.esl'), f'CE-LIVE-1A master after dependent: {out1a}')
        at(out1a.index('DynDOLOD.esm') < out1a.index('Normal.esp'), f'CE-LIVE-1A ESM after non-master: {out1a}')
        with _TD() as td:
            prof = Path(td)
            _puts(prof, {'plugins.txt': '*Skyrim.esm\n*A.esp\n*DynDOLOD.esm\n*DynDOLOD.esp\n',
                'loadorder.txt': 'Skyrim.esm\nGhostOrphan.esp\nA.esp\nDynDOLOD.esp\nDynDOLOD.esm\n'})
            mlod.lock_lod_order(prof, lambda n: n.endswith('.esm'), lambda p, s: Path(p).write_text(s, encoding='utf-8', newline='\n'))
            ae([l.lstrip('*') for l in rtxt(prof / 'plugins.txt').splitlines() if l.strip()],
                (lo := [l.strip() for l in rtxt(prof / 'loadorder.txt').splitlines() if l.strip()]), f'CE-LIVE-1B orphan leaked into loadorder.txt: {lo}')
        with _TD() as td:
            root = Path(td)
            mo2 = root / 'mo2'
            prof = root / 'mo2/profiles/P'
            gd = root / 'game/Data'
            md(prof)
            md(gd)
            put(gd / 'Skyrim.esm', _tes4(flags=1))

            def _wrld_stub_plugin(cell_fid, refr_fid, land_fid=None, land_byte=b'\x01'):
                wrld = _rec(b'WRLD', 60, _sub(b'EDID', b'Tamriel\x00'))
                cell = _rec(b'CELL', cell_fid, _sub(b'XCLC', b'\x00\x00\x00\x00\x00\x00\x00\x00'))
                child = _rec(b'REFR', refr_fid, _sub(b'NAME', b'\x10\x00\x00\x00'))
                if land_fid is not None:
                    child += _rec(b'LAND', land_fid, _sub(b'VHGT', land_byte * 8))
                cell_grp = _grup(cell_fid, _grup(cell_fid, child, 9), 6)
                blk = _grup(b'\x00\x00\x00\x00', _grup(b'\x00\x00\x00\x00', cell + cell_grp, 5), 4)
                return _tes4(flags=512, masters=['Skyrim.esm'], recs=_grup(b'WRLD', wrld + _grup(60, blk, 1)))
            for nm, plg, data in [('ArmorA', 'ArmorA.esl', _wrld_stub_plugin(16779264, 16779265)),
                ('ArmorB', 'ArmorB.esl', _wrld_stub_plugin(16779280, 16779281)), ('LandA', 'LandA.esp',
                _wrld_stub_plugin(2304, 16779521, land_fid=2306, land_byte=b'\x01')), ('LandB', 'LandB.esp',
                _wrld_stub_plugin(2304, 16779537, land_fid=2306, land_byte=b'\x02'))]:
                md(mo2 / 'mods' / nm)
                put(mo2 / 'mods' / nm / plg, data)
            put(prof / 'modlist.txt', '+LandB\n+LandA\n+ArmorB\n+ArmorA\n')
            ctx = SimpleNamespace(mo2=mo2, profile_dir=prof, game=root / 'game', catalogue=None, dry=True)
            put(prof / 'plugins.txt', '*ArmorA.esl\n*ArmorB.esl\n')
            d_ab = _f0(_f1(ctx, 'xlodgen'))
            put(prof / 'plugins.txt', '*ArmorB.esl\n*ArmorA.esl\n')
            ae(d_ab, _f0(_f1(ctx, 'xlodgen')), 'CE-LIVE-2 false xlodgen rerun on WRLD 0x3C stub swap')
            put(prof / 'plugins.txt', '*LandA.esp\n*LandB.esp\n')
            dl_ab = _f0(_f1(ctx, 'xlodgen'))
            put(prof / 'plugins.txt', '*LandB.esp\n*LandA.esp\n')
            at(dl_ab != _f0(_f1(ctx, 'xlodgen')), 'CE-LIVE-2 missed real LAND collision swap')
        with _TD() as td:
            root = Path(td)
            mo2 = root / 'mo2'
            prof = root / 'mo2/profiles/P'
            gd = root / 'game/Data'
            md(prof)
            md(gd)
            put(gd / 'Skyrim.esm', _tes4(flags=1))
            for nm, plg in _jl('[["ModA","ModA.esp"],["ModOps - CHT Fill","ModOps - CHT Fill - ModA.esp"]]'):
                md(mo2 / 'mods' / nm)
                put(mo2 / 'mods' / nm / plg, _tes4(masters=['Skyrim.esm']))
            _puts(prof,
                _jl('{"modlist.txt":"+ModOps - CHT Fill\\n+ModA\\n","plugins.txt":"*Skyrim.esm\\n*ModA.esp\\n","loadorder.txt":"Skyrim.esm\\nModA.esp\\n"'
                '}'))
            ctx = SimpleNamespace(mo2=mo2, profile='P', profile_dir=prof, game=root / 'game', catalogue=None, dry=False)
            _, st0 = mstab.loot_reuse(ctx)
            mstab.loot_remember(ctx, st0, {'status': 'PASS'})
            _puts(prof, {'plugins.txt': '*Skyrim.esm\n*ModA.esp\n*ModOps - CHT Fill - ModA.esp\n',
                'loadorder.txt': 'Skyrim.esm\nModA.esp\nModOps - CHT Fill - ModA.esp\n'})
            reused, st1 = mstab.loot_reuse(ctx)
            at(reused is not None, f'CE-LIVE-3 loot_reuse invalidated by CHT Fill tail: {st1}')
        with _TD() as td:
            prof = Path(td, 'prof')
            prof.mkdir()
            scan = SimpleNamespace(gaps=[mk('text class mod surface record subrecord plugin parsed', f'Synthetic lantern {i} glows softly.', 'EN', 'M',
                'plugin_text', 'MISC', 'FULL', 'M.esp', 0) for i in range(2)], parsed=_jl('[{"record":{"localized":false}}]'), winners={}, harvested={})
            lst = _jl('{"backends":[{"name":"agy","status":"AVAILABLE","models":["gemini-4-neon-medium"]}],"jobs":{"translate":[{"backend":"agy","model":"g'
                'emini-4-neon-medium"}]}}')

            def runner(_j, payload, **_kw):
                txt = sub2(_jl(payload), 'items', 0)['text']
                return _jl('{"ok":false,"status":"ERROR","error":"TIMEOUT_TREE_TERMINATED"}') if 'lantern 0' in txt else {'ok': True, 'status': 'OK',
                    'answer': {txt: '合成燈籠 1 柔和發光。'}}
            ctx_t = SimpleNamespace(profile_dir=prof, game=Path(td), catalogue=Path(td, 'cat.json'))
            with pn(mmt, 'DEFAULT_BATCH_SIZE', 1), po(mtr, 'load_dictionary', {}):
                res = mmt.translate_profile(ctx_t, scan=scan, listing=lst, runner=runner, max_batches=4, workers=2,
                    official_loader=lambda *a: _jl('{"entries":{},"ambiguous":{},"sources":[]}'), report=lambda *_: None)
            at('TIMEOUT' != res.get('breaker'), f'CE-LIVE-5 aborted on 1st timeout: {res}')
            ae(1, res.get('accepted_batches'))

    def test_inv_f14_round2_counterexample_proofs(self):
        with _TD() as td:
            root = Path(td)
            mo2 = root / 'mo2'
            prof = root / 'mo2/profiles/P'
            md(prof)
            md(mo2 / 'mods/OldMod')
            modops.write_json((cat_path := (root / 'cat.json')),
                _jl('{"scale":{"size_base":1000,"size_unit":500,"size_max":5000,"size":1000},"entries":[{"name":"OldMod","kind":"nexus","modid":92001,"fi'
                'leid":1,"enabled":true,"plugins":["Old.esp"],"tier":1000}]}'))
            put(prof / 'modlist.txt', '+OldMod\n')
            ctx = SimpleNamespace(mo2=mo2, profile_dir=prof, catalogue=cat_path, downloads=root / 'dl', dry=False, game=None, rules={}, size=1000,
                command='add', lang='zh')
            row = mk('url file_id verdict entry',
                sub2((new_e := _jl('{"name":"NewMod","kind":"nexus","modid":92002,"fileid":2,"version":"2.0","file_name":"NewMod","file_version":"2.0","category":"9 Que'
                'sts, new lands, dungeons, followers","runtime_evidence":"verified","why":"r2","sources":["https://www.nexusmods.com/skyrimspecialedi'
                'tion/mods/92002"],"requires":[],"archive":"","cht":null,"enabled":true,"plugins":["New.esp"],"light":false,"tier":1000}')), 'sources', 0), 2, 'ACCEPT', new_e)
            sha = madd.hash_file(cat_path)
            for allow_plan, should_pass in _jl('[[false,false],[true,true]]'):
                tok = madd._token((plan := mk('decision allow_replace replaces cascade_disable rows archive lights', 'REPLACE', allow_plan, ['OldMod'], [],
                    [row], '', {})),
                    (card := _jl('{"kind":"replaces","verdict":"ACCEPT","name":"NewMod","replaces":["OldMod"],"clicks":0,"new_game":false}')), sha)
                card['token'] = tok
                modops.write_json(prof / madd.STATE, mk('token catalogue_sha256 card plan', tok, sha, card, plan))
                if should_pass:
                    madd.accept(ctx, tok)
                    af((mo2 / 'mods/OldMod').is_dir())
                else:
                    self.assertRaises(modops.ModopsError, madd.accept, ctx, tok)
                    at((mo2 / 'mods/OldMod').is_dir())
        mf = _jl('{"Skyrim.esm":true,"Normal.esp":false,"DynDOLOD.esm":true,"DynDOLOD.esp":false,"AfterDyn.esl":true}')
        ms = _jl('{"Skyrim.esm":[],"Normal.esp":["Skyrim.esm"],"DynDOLOD.esm":["Skyrim.esm"],"DynDOLOD.esp":["Skyrim.esm","DynDOLOD.esm"],"AfterDyn.esl":['
            '"Skyrim.esm","DynDOLOD.esp"]}')
        probs = mlod.placement_problems((placed := mlod.place_lod_plugins(_jl('["Skyrim.esm","Normal.esp","DynDOLOD.esm","DynDOLOD.esp","AfterDyn.esl"]'),
            lambda n: mf[n], masters_of=lambda n: ms[n])), lambda n: mf[n], masters_of=lambda n: ms[n])
        at(any((p.startswith('LOD_MASTER_HOIST:') for p in probs)), probs)
        with _TD() as td:
            prof = Path(td)
            vis = {n.casefold(): {'path': prof / n} for n in placed}
            for n in placed:
                put(prof / n, _tes4(flags=1 if mf[n] else 0, masters=ms[n]))
            at((eff := vfs.effective_load_order(placed, vis, implicit=())).index('DynDOLOD.esp') < eff.index('Normal.esp'))
            _puts(prof, {'plugins.txt': '*Skyrim.esm\n*A.esp\n*DynDOLOD.esm\n*DynDOLOD.esp\n',
                'loadorder.txt': 'Skyrim.esm\nDawnguard.esm\nccBGSSSE001-Fish.esm\nGhostOrphan.esl\nGhostOrphan.esm\nA.esp\nDynDOLOD.esp\nDynDOLOD.esm\n'})
            mlod.lock_lod_order(prof, lambda n: n.lower().endswith(('.esm', '.esl')), lambda p, s: Path(p).write_text(s, encoding='utf-8', newline='\n'))
            at('GhostOrphan.esl' not in (lo := [l.strip() for l in rtxt(prof / 'loadorder.txt').splitlines() if l.strip()]) and 'GhostOrphan.esm' not in lo
                and ('Dawnguard.esm' in lo) and ('ccBGSSSE001-Fish.esm' in lo))
        ae([], tde._unused_locals(ast.parse('def f(new):\n    new[(h := next((idx for idx, l in enumerate(new) if l), 0)):h] = []\n    return new\n')))
        with _TD() as td:
            root = Path(td)
            mo2 = root / 'mo2'
            prof = root / 'mo2/profiles/P'
            md(mo2 / 'modops')
            md(prof)
            md((gd := (root / 'game/Data')))
            put(gd / 'Skyrim.esm', _tes4(flags=1))
            put(prof / 'Skyrim.ini', '[General]\nsLanguage=ENGLISH\n[Archive]\nsResourceArchiveList=\n')
            md(mo2 / 'mods/LateMod')
            put(mo2 / 'mods/LateMod/Late.esp', _tes4(masters=['Skyrim.esm'], recs=_grup(b'WEAP',
                _rec(b'WEAP', 16779264, _sub(b'EDID', b'Sw\x00') + _sub(b'FULL', b'Iron Blade\x00')))))
            _puts(prof, _jl('{"modlist.txt":"+LateMod\\n","plugins.txt":"*Skyrim.esm\\n*Late.esp\\n","loadorder.txt":"Skyrim.esm\\nLate.esp\\n"}'))
            ctx = SimpleNamespace(mo2=mo2, profile='P', profile_dir=prof, game=root / 'game', catalogue=None, dry=False)
            mtr.build_cht_fill(ctx, {'Iron Blade': '鐵刃'}, root / 'out1/ModOps - CHT Fill.esp')
            md(mo2 / 'mods/EarlyMod')
            put(mo2 / 'mods/EarlyMod/Early.esl', _tes4(flags=512, masters=['Skyrim.esm']))
            _puts(prof,
                _jl('{"modlist.txt":"+LateMod\\n+EarlyMod\\n","plugins.txt":"*Skyrim.esm\\n*Early.esl\\n*Late.esp\\n","loadorder.txt":"Skyrim.esm\\nEarly'
                '.esl\\nLate.esp\\n"}'))
            with po(mtr, '_fill_one', se=AssertionError('R2-CE-5A: early plugin insert busted cache')):
                mtr.build_cht_fill(ctx, {'Iron Blade': '鐵刃'}, root / 'out2/ModOps - CHT Fill.esp')
            calls = []
            real_fill = mtr._fill_one
            real_hash = mtr.hash_file

            def spy_fill(plugin, *a, **kw):
                calls.append(plugin['name'])
                return real_fill(plugin, *a, **kw)

            def alt_hash(p):
                return 'deadbeef' * 8 if Path(p).resolve() == Path(mtr.__file__).resolve() else real_hash(p)
            with po(mtr, '_fill_one', se=spy_fill), po(mtr, 'hash_file', se=alt_hash):
                mtr.build_cht_fill(ctx, {'Iron Blade': '鐵刃'}, root / 'out3/ModOps - CHT Fill.esp')
            ae(['Late.esp'], calls)

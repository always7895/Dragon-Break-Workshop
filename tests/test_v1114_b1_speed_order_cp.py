import json, os, struct, subprocess, sys, time, unittest
from pathlib import Path
from fixture import FakeMO2, ROOT, ae, af, ain, at, md, pn, po, put, rjson, rtxt, wjson
import modops_autogen as ag
import modops_conflict_patch as cp
import modops_conflicts as conflicts
import modops_gui_run as gr
import modops_leveled as lv
import modops_lod as lod
import modops_rules as rules
import modops_shared as shared
import modops_sort as ms
import modops_stability as st
from modops_tool_engine import manifest
from _helpers import group, plugin_bytes, record, sub, z

_sp = struct.pack


def _txst(fid, paths, *, edid='TexSet'):
    subs = [sub('EDID', z(edid))] + [sub(f'TX0{i}', z(p)) for i, p in enumerate(paths)]
    return record('TXST', fid, subs)


def _ltex(fid, tnam_fid, *, edid='LandTex'):
    return record('LTEX', fid, [sub('EDID', z(edid)), sub('TNAM', _sp('<I', tnam_fid))])


def _stat(fid, model, *, edid='StatRec'):
    return record('STAT', fid, [sub('EDID', z(edid)), sub('MODL', z(model))])


def _lvlo(level, form_id, count=1):
    return sub('LVLO', _sp('<HHIHBB', level, 0, form_id, count, 0, 0))


def _lvli(fid, entries, *, lvlf=1, edid='SplitList', rtype='LVLI'):
    subs = [sub('EDID', z(edid)), sub('LVLD', b'\x00'), sub('LVLF', bytes([lvlf])), sub('LLCT', bytes([len(entries)]))]
    for e in entries:
        subs.append(_lvlo(*e[:3]))
        if len(e) > 3 and e[3] is not None:
            owner_fid, glob_fid, cond = e[3]
            subs.append(sub('COED', _sp('<IIf', owner_fid, glob_fid, cond)))
    return record(rtype, fid, subs)


def _wrld_group(worlds):
    body = []
    for item in worlds:
        wfid, edid, cells = item[:3]
        extra = item[3] if len(item) > 3 else []
        body.append(record('WRLD', wfid, [sub('EDID', z(edid)), *extra]))
        ch = []
        for cfid, lfid, ldata in cells:
            ch.append(record('CELL', cfid, [sub('DATA', b'\x00\x00')]))
            if ldata is not None:
                cbody = group(cfid, record('LAND', lfid, [sub('DATA', ldata)]), group_type=9)
                ch.append(group(cfid, cbody, group_type=6))
        body.append(group(wfid, b''.join(ch), group_type=1))
    return group('WRLD', b''.join(body))


def _pick_ticks(names, worlds, *, only=None):
    ticks = {0}
    sent = []
    sel = [0]
    exe = Path('X:/Tools/xLODGenx64.exe').resolve()
    kids = {10: ('TCheckListBox', ''), 11: ('TButton', 'Cancel'), 12: ('TButton', 'Generate')}

    class User:
        FindWindowW = IsWindowVisible = IsWindowEnabled = GetWindowThreadProcessId = lambda self, *_: 1

        def EnumChildWindows(self, _, add, __):
            return all(add(h, 0) for h in kids)

        def GetClassNameW(self, h, buf, _):
            buf.value = kids[h][0]

        def SendMessageW(self, h, msg, w, l):
            if msg == 0x18B:
                return len(names)
            if msg in (0x189, 0xD):
                l.value = names[w] if msg == 0x189 else kids[h][1]
            if msg == 0x186:
                sel[0] = w
            if msg == 0x102:
                ticks.symmetric_difference_update({sel[0]})

        def PostMessageW(self, h, msg, *_):
            sent.append((h, msg))

    with pn(gr, 'wapi', lambda dll, name, *_: getattr(dll, name)):
        gr.pick_worldspaces(exe, worlds, 0, only=only, u=User(), image=lambda _: exe)
    return sorted(ticks), sent


class SliceB1SpeedOrderCpTests(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        shared.clear_all_caches()
        rules._PARSED.clear()
        rules._SUMS.clear()
        rules._DISK_LOADED.clear()
        rules._DISK_DIRTY.clear()

    def _setup_profile(self, mods_low_first, plugins):
        put(self.pf('modlist.txt'), ''.join(f'+{m}\n' for m in reversed(mods_low_first)))
        put(self.pf('plugins.txt'), ''.join(f'*{p}\n' for p in plugins))
        put(self.pf('loadorder.txt'), ''.join(f'{p}\n' for p in plugins))

    def test_s1_1_txst_actor_world_land_pg_jitter_and_plugin_order(self):
        cfg = rjson(ROOT / 'config/tool-rules.json')['tools']
        at('TXST_LAND' in cfg['xlodgen']['types'] and 'TXST' not in cfg['xlodgen']['types'])
        at('TXST_WORLD' in cfg['texgen']['types'] and 'TXST' not in cfg['texgen']['types'])
        at('TXST_WORLD' in cfg['dyndolod']['types'] and 'TXST' not in cfg['dyndolod']['types'])
        at('TXST' in cfg['pgpatcher']['types'] and 'TXST' in cfg['easynpc']['types'])

        self._setup_profile(['Base', 'ActorMod', 'PGPatcher Output', 'Unrelated'],
                            ['Skyrim.esm', 'ActorMod.esp', 'PGPatcher.esp', 'Unrelated.esp'])
        put(self.mp('Base') / 'Skyrim.esm', plugin_bytes([group('STAT', _stat(0x800, 'base.nif'))]))
        put(self.mp('Unrelated') / 'Unrelated.esp',
            plugin_bytes([group('MISC', record('MISC', 0x800, [sub('EDID', z('Cup'))]))], masters=['Skyrim.esm']))
        actor_p = self.mp('ActorMod') / 'ActorMod.esp'
        pg_p = self.mp('PGPatcher Output') / 'PGPatcher.esp'

        put(actor_p, plugin_bytes([group('TXST', _txst(0x801, [r'textures\actors\character\female\head_a.dds',
                                                               r'Actors/Character/FaceGenData/tint.dds']))], masters=['Skyrim.esm']))
        s1, s2 = _stat(0x801, 'a.nif'), _stat(0x802, 'b.nif')
        t1, t2 = _txst(0x810, [r'textures\architecture\whiterun\wall_a.dds']), _txst(0x811, [r'textures\landscape\dirt01.dds'])
        put(pg_p, plugin_bytes([group('STAT', s1 + s2), group('TXST', t1 + t2)], masters=['Skyrim.esm']))

        d0 = {k: rules.digest(rules.inputs(self.ctx, k)) for k in ('xlodgen', 'texgen', 'dyndolod', 'pgpatcher', 'easynpc')}

        # 1. Actor-only TXST change must NOT invalidate xlodgen/texgen/dyndolod, MUST invalidate pgpatcher/easynpc
        put(actor_p, plugin_bytes([group('TXST', _txst(0x801, [r'textures\actors\character\female\head_b.dds']))], masters=['Skyrim.esm']))
        d1 = {k: rules.digest(rules.inputs(self.ctx, k)) for k in ('xlodgen', 'texgen', 'dyndolod', 'pgpatcher', 'easynpc')}
        ae((d0['xlodgen'], d0['texgen'], d0['dyndolod']), (d1['xlodgen'], d1['texgen'], d1['dyndolod']))
        at(d1['pgpatcher'] != d0['pgpatcher'] and d1['easynpc'] != d0['easynpc'])

        # 2. Reversing multithreaded PGPatcher STAT + TXST record order must NOT invalidate LOD tools
        put(pg_p, plugin_bytes([group('STAT', s2 + s1), group('TXST', t2 + t1)], masters=['Skyrim.esm']))
        d2 = {k: rules.digest(rules.inputs(self.ctx, k)) for k in ('xlodgen', 'texgen', 'dyndolod')}
        ae((d1['xlodgen'], d1['texgen'], d1['dyndolod']), (d2['xlodgen'], d2['texgen'], d2['dyndolod']))

        # 3. Reordering unrelated MISC-only plugin must NOT change ~plugin order for LOD tools
        self._setup_profile(['Base', 'Unrelated', 'ActorMod', 'PGPatcher Output'],
                            ['Skyrim.esm', 'Unrelated.esp', 'ActorMod.esp', 'PGPatcher.esp'])
        d3 = {k: rules.digest(rules.inputs(self.ctx, k)) for k in ('xlodgen', 'texgen', 'dyndolod')}
        ae((d2['xlodgen'], d2['texgen'], d2['dyndolod']), (d3['xlodgen'], d3['texgen'], d3['dyndolod']))

        # 4. Own world TXST triggers texgen/dyndolod (not xlodgen); LTEX TNAM-linked TXST & master-override TXST trigger xlodgen; EDID-only TXST triggers all
        put(actor_p, plugin_bytes([group('TXST', _txst(0x01000801, [r'textures\clutter\crate01.dds']))], masters=['Skyrim.esm']))
        d4 = {k: rules.digest(rules.inputs(self.ctx, k)) for k in ('xlodgen', 'texgen', 'dyndolod')}
        ae(d3['xlodgen'], d4['xlodgen'])
        at(d4['texgen'] != d3['texgen'] and d4['dyndolod'] != d3['dyndolod'])

        put(actor_p, plugin_bytes([group('TXST', _txst(0x01000801, [r'textures\clutter\crate01.dds'])),
                                   group('LTEX', _ltex(0x01000802, 0x01000801))], masters=['Skyrim.esm']))
        d5 = rules.digest(rules.inputs(self.ctx, 'xlodgen'))
        at(d5 != d4['xlodgen'])

        # Cross-plugin master-override non-actor TXST (0x00000801 -> Skyrim.esm) MUST also invalidate xlodgen (MED-3)
        put(actor_p, plugin_bytes([group('TXST', _txst(0x801, [r'textures\custom\ground_x.dds']))], masters=['Skyrim.esm']))
        d5_ov = rules.digest(rules.inputs(self.ctx, 'xlodgen'))
        at(d5_ov != d4['xlodgen'])

        # Malformed PGPatcher STAT GRUP must keep raw GRUP hash, not truncated partial digest (L2)
        put(pg_p, plugin_bytes([group('STAT', s1)], masters=['Skyrim.esm']))
        _, sums_good, *_ = rules._groups(pg_p)
        put(pg_p, plugin_bytes([group('STAT', s1 + record('MISC', 0x01000999, []))], masters=['Skyrim.esm']))
        _, sums_bad, *_ = rules._groups(pg_p)
        at(sums_bad['STAT'] != sums_good['STAT'])

        put(actor_p, plugin_bytes([group('TXST', _txst(0x801, []))], masters=['Skyrim.esm']))
        _, sums_edid, *_ = rules._groups(actor_p)
        at('TXST_WORLD' in sums_edid and 'TXST_LAND' in sums_edid)

    def test_s1_3_lazy_mft_and_targeted_invalidate_scan_mods(self):
        old_t = time.time() - 300
        mroot = self.mp('ModA')
        dds_old = put(mroot / 'textures/a.dds', b'DDS-old')
        os.utime(dds_old, (old_t, old_t))
        esp_old = put(mroot / 'ModA.esp', plugin_bytes([]))
        os.utime(esp_old, (old_t, old_t))
        put(mroot / 'textures/fresh.dds', b'DDS-new')
        seen_mft = []
        with po(rules, 'mft_change_time_ns', se=lambda p: (seen_mft.append(Path(p).name.casefold()), 12345)[1]):
            rules._tree(mroot, False)
        at('moda.esp' in seen_mft and 'fresh.dds' in seen_mft and 'a.dds' not in seen_mft)

        put(self.mp('PGPatcher Output') / 'meshes/x.nif', b'nif1')
        self._setup_profile(['ModA', 'PGPatcher Output'], ['ModA.esp'])
        scanned = []
        real_tree = rules._tree
        with rules.shared_scan(self.ctx), po(rules, '_tree', se=lambda r, ow: (scanned.append((Path(r).name, ow)), real_tree(r, ow))[1]):
            rules.scan(self.ctx)
            scanned.clear()
            rules.invalidate_scan_mods(self.ctx, ['PGPatcher Output'])
            rules.scan(self.ctx)
        ae(['PGPatcher Output', 'overwrite'], sorted(n for n, _ in scanned))

    def test_s1_2_and_s1_4_xlodgen_options_pick_worldspaces_incremental_and_dyndolod_cache(self):
        opts = {k: v for blk in manifest('xlodgen')['options'] for k, v in blk['values'].items()}
        ae(('0', '1', '1', '1', '512', '256', '256'),
           tuple(opts[k] for k in ('OptimizeUnseenLOD4', 'OptimizeUnseenLOD8', 'OptimizeUnseenLOD16', 'OptimizeUnseenLOD32',
                                   'TerrainNormalSizeLOD8', 'TerrainNormalSizeLOD16', 'TerrainNormalSizeLOD32')))

        wlist = ['Tamriel "Skyrim" [WRLD:0000003C]', 'AnkarithWorld [WRLD:FE000800]', 'DLC2SolstheimWorld "Solstheim" [WRLD:02000800]']
        ae(([0, 1, 2], [(12, 0xF5)]), _pick_ticks(wlist, ['Tamriel']))
        ae(([0], [(12, 0xF5)]), _pick_ticks(wlist, ['Tamriel'], only={'tamriel'}))
        ae(([2], [(12, 0xF5)]), _pick_ticks(wlist, ['Tamriel', 'DLC2SolstheimWorld'], only={'dlc2solstheimworld'}))

        self._setup_profile(['Base'], ['Skyrim.esm'])
        sky = self.mp('Base') / 'Skyrim.esm'
        put(sky, plugin_bytes([_wrld_group([(0x3C, 'Tamriel', [(0x100, 0x101, b'\x01\x02')]),
                                            (0x800, 'DLC2SolstheimWorld', [(0x200, 0x201, b'\x03\x04')])])]))
        fp1 = lod.terrain_world_fingerprints(self.ctx, exe_sha256='abc', options=manifest('xlodgen')['options'])
        put(sky, plugin_bytes([_wrld_group([(0x3C, 'Tamriel', [(0x100, 0x101, b'\x01\x02')]),
                                            (0x800, 'DLC2SolstheimWorld', [(0x200, 0x201, b'\x09\x09')])])]))
        fp2 = lod.terrain_world_fingerprints(self.ctx, exe_sha256='abc', options=manifest('xlodgen')['options'])
        ae(fp1['global_terrain_fp'], fp2['global_terrain_fp'])
        ae(fp1['world_fps']['tamriel'], fp2['world_fps']['tamriel'])
        at(fp1['world_fps']['dlc2solstheimworld'] != fp2['world_fps']['dlc2solstheimworld'])

        prev_out = self.base / 'prev_xlod'
        work_out = self.base / 'work_xlod'
        t_mesh = put(prev_out / 'meshes/terrain/tamriel/tamriel.4.0.0.btr', b'btr-clean')
        t_tex = put(prev_out / 'textures/terrain/tamriel/tamriel.4.0.0.dds', b'dds-clean')
        put(prev_out / 'meshes/terrain/dlc2solstheimworld/dlc2.4.0.0.btr', b'btr-dirty')
        lod.reuse_clean_terrain_worlds(prev_out, work_out, {'tamriel'})
        ae(os.lstat(t_mesh).st_ino, os.lstat(work_out / 'meshes/terrain/tamriel/tamriel.4.0.0.btr').st_ino)
        ae(os.lstat(t_tex).st_ino, os.lstat(work_out / 'textures/terrain/tamriel/tamriel.4.0.0.dds').st_ino)
        af((work_out / 'meshes/terrain/dlc2solstheimworld').exists())

        # _tree_hashes + stat-hashes.marshal (use a settled >64KB file so hash_cache persists)
        big_f = put(prev_out / 'textures/terrain/tamriel/big.dds', b'X' * 70000)
        old_ts = time.time() - 30
        os.utime(big_f, (old_ts, old_ts))
        hashes = gr._tree_hashes(prev_out, ctx=self.ctx)
        ae(4, len(hashes))
        at((self.mo2 / 'modops/tool-inputs/stat-hashes.marshal').is_file())

        # DynDOLOD cache retention vs invalidation on exe_sha256 / prior FAILED
        tdir = self.base / 'tools_stage'
        dyn_exe = put(tdir / 'DynDOLODx64.exe', b'dyn-v1')
        tex_exe = put(tdir / 'TexGenx64.exe', b'tex-v1')
        xlod_exe = put(tdir / 'xLODGenx64.exe', b'xlod-v1')
        cache_file = put(tdir / 'Edit Scripts/DynDOLOD/Cache/keep.bin', b'cached')
        wjson(self.mp('DynDOLOD Output') / '.modops-autogen.json',
              {'schema': 'modops.lod-auto.v1', 'exe_sha256': shared.hash_file(dyn_exe), 'files': {}})
        wjson(self.pf('modops-lod-auto.json'), {'status': 'CURRENT', 'input_fingerprint': 'old', 'tools': {'dyndolod': {'status': 'CURRENT'}}})
        put(self.mp('TexGen Output') / '.modops-autogen.json', '{"schema":"modops.lod-auto.v1","input_fingerprint":"f","files":{}}')
        put(self.mp('xLODGen Terrain Output') / '.modops-autogen.json', '{"schema":"modops.lod-auto.v1","input_fingerprint":"f","files":{}}')
        self._setup_profile(['Base', 'TexGen Output', 'xLODGen Terrain Output', 'DynDOLOD Output'], ['Skyrim.esm'])
        snap = lambda *_a, **_k: self.base / 'snap'

        def fake_run(_hooks, tool, **_k):
            put(Path(tool['output_dir']) / 'DynDOLOD.esm', plugin_bytes([]))
            return {'status': 'SUCCESS'}

        due_map = {'texgen': ('o', ''), 'xlodgen': ('o', ''), 'dyndolod': ('o', 'forced')}
        with po(ag, 'find_tool', se=lambda _m, cands, **_: tex_exe if 'tex' in str(cands).lower() else dyn_exe), \
             po(ag, 'ensure_xlodgen', se=lambda _c: xlod_exe), \
             po(ag, 'stage_standalone_tool', se=lambda _c, p: p), \
             po(ag.toolpins, 'require', se=lambda _k, p, **_: p), \
             po(ag, '_tool_due', se=lambda _c, k, *a, **kw: due_map[k]), \
             po(ag, 'run_gui_tool', se=fake_run), \
             po(ag, 'write_grass_options', se=lambda *_a: None), \
             po(ag, 'lod_chain_state', se=lambda *_a: {'complete': True, 'missing': [], 'present': []}):
            ag.autogen_lod(self.ctx, {'automation': {'enabled': True}}, ag.Hooks(launch=lambda *_a: None, uia=object()), snapshot=snap, restore=lambda _s: None)
            at(cache_file.is_file())
            # Now change exe bytes -> exe_sha256 differs -> cache MUST be cleared
            put(dyn_exe, b'dyn-v2')
            ag.autogen_lod(self.ctx, {'automation': {'enabled': True}}, ag.Hooks(launch=lambda *_a: None, uia=object()), snapshot=snap, restore=lambda _s: None)
            af(cache_file.is_file())

    def test_s2_1_group_mods_linear_chain_and_persistent_caches(self):
        mods = [f'Mod{i:03d}' for i in range(210)]
        for i, m in enumerate(mods):
            put(self.mp(m) / 'textures/shared/wall.dds', b'd')
            if i % 5 == 0:
                put(self.mp(m) / f'textures/sub/g{i // 10}.dds', b'd')
        places = {m: (i % 4, '') for i, m in enumerate(mods)}
        high_first = list(reversed(mods))

        rows = ms.group_mods(self.mo2 / 'mods', high_first, (), places)
        flat = [n for _, ns in rows for n in ns]
        ae(set(mods), set(flat))
        ae(len(mods), len(flat))
        # Winning asset order must match O(K^2) all-pairs reference identically
        low = list(reversed(high_first))
        above_ref = {n: set() for n in low}
        for i, a in enumerate(low):
            for b in low[i + 1:]:
                above_ref[a].add(b)
        ref_rows = ms._blocks(low, above_ref, {n: places[n][0] for n in low})
        ref_flat = [n for _, b in ref_rows for n in b]
        ae(ref_flat, flat)
        at((self.mo2 / 'modops/cache/asset-keys.marshal').is_file())

        # Second call hits asset-keys.marshal without re-walking files in _asset_keys (only dir-only _mod_stamp runs)
        seen_scandir = []
        real_scandir = os.scandir

        def _count_scandir(p):
            seen_scandir.append(Path(p).name.casefold())
            return real_scandir(p)
        with po(ms.os, 'scandir', se=_count_scandir):
            rows2 = ms.group_mods(self.mo2 / 'mods', high_first, (), places)
        ae(rows, rows2)
        ae(len(mods), seen_scandir.count('textures'))

        # patch_edges persistence + invalidation on plugin update
        put(self.mp('BaseA') / 'BaseA.esp', plugin_bytes([]))
        put(self.mp('BaseA') / 'meshes/x.nif', b'1')
        put(self.mp('PatchA') / 'PatchA.esp', plugin_bytes([], masters=['BaseA.esp']))
        put(self.mp('PatchA') / 'meshes/x.nif', b'2')
        edges1 = ms.patch_edges(self.mo2, ['BaseA', 'PatchA'])
        ae({'PatchA': ['BaseA']}, edges1)
        at((self.mo2 / 'modops/cache/patch-edges.marshal').is_file())
        with po(ms, '_mod_patch_facts', se=AssertionError('should hit patch-edges cache')):
            ae(edges1, ms.patch_edges(self.mo2, ['BaseA', 'PatchA']))

    def test_s2_2_and_s2_3_loot_cache_incremental_view_and_sync_plugin_lists(self):
        # Persistent loot-cache.json survives profile rollback to an older valid snapshot
        self._setup_profile(['ModA'], ['Skyrim.esm', 'ModA.esp'])
        put(self.mp('ModA') / 'ModA.esp', plugin_bytes([], masters=['Skyrim.esm']))
        put(self.game / 'Data/Skyrim.esm', plugin_bytes([], flags=1))
        state = {'fingerprint': 'fp-keep', 'names': {'moda.esp'}}
        st.loot_remember(self.ctx, state, {'status': 'PASS'})
        at((self.mo2 / 'modops/cache/loot-cache.json').is_file())

        # Simulate profile rollback overwriting modops-loot-receipt.json with older empty valid receipt
        wjson(self.pf(st.LOOT_RECEIPT), {'schema': st.LOOT_RECEIPT_SCHEMA, 'entries': {}})
        ain('fp-keep', st._loot_receipt_entries(self.ctx))

        # Corrupting profile receipt MUST still fail closed (return {})
        put(self.pf(st.LOOT_RECEIPT), '{not-valid-json')
        ae({}, st._loot_receipt_entries(self.ctx))
        self.pf(st.LOOT_RECEIPT).unlink()
        ae({}, st._loot_receipt_entries(self.ctx))

        # Incremental _sync_link_dir preserves inode on unchanged files and deletes stale files
        src_d = self.base / 'src_links'
        dst_d = self.base / 'dst_links'
        f_a = put(src_d / 'A.esp', b'alpha')
        f_b = put(src_d / 'B.esp', b'beta')
        put(dst_d / 'Stale.esp', b'old')
        ae(0, st._sync_link_dir(dst_d, {'A.esp': f_a, 'B.esp': f_b}))
        af((dst_d / 'Stale.esp').exists())
        ino_a = os.lstat(dst_d / 'A.esp').st_ino
        with po(st, '_loot_link', se=AssertionError('unchanged hardlink should not be recreated')):
            ae(0, st._sync_link_dir(dst_d, {'A.esp': f_a, 'B.esp': f_b}))
        ae(ino_a, os.lstat(dst_d / 'A.esp').st_ino)

        # sync_plugin_lists keeps plugins.txt active sequence an exact order-preserving subsequence of loadorder.txt
        prof = md(self.base / 'sync_prof')
        put(prof / 'plugins.txt', '# keep comment\n*B.esp\n*Skyrim.esm\nC.esp\n*A.esp\n')
        put(prof / 'loadorder.txt', 'A.esp\nSkyrim.esm\nUpdate.esm\nB.esp\nC.esp\n')
        at(st.sync_plugin_lists(prof, append_new=['D.esp'], remove=['C.esp']))
        lo = [l.strip() for l in rtxt(prof / 'loadorder.txt').splitlines() if l.strip()]
        pl_lines = rtxt(prof / 'plugins.txt').splitlines()
        ae('# keep comment', pl_lines[0])
        ae(['Skyrim.esm', 'Update.esm', 'A.esp', 'B.esp', 'D.esp'], lo)
        active = [l[1:] for l in pl_lines[1:] if l.startswith('*')]
        ae(['Skyrim.esm', 'A.esp', 'B.esp', 'D.esp'], active)
        ae([x for x in lo if x in set(active)], active)
        af(st.sync_plugin_lists(prof))

    def test_s3_1_cp_scan_cache_and_310_master_lvli_esl_splitting(self):
        # Build Skyrim.esm + 310 master plugins each adding 1 unique item to LVLI 0x800 + Winner.esp
        put(self.game / 'Data/Skyrim.esm', plugin_bytes([group('LVLI', _lvli(0x800, [], lvlf=3))], flags=1))
        n_masters = 310
        mods = []
        plugs = ['Skyrim.esm']
        expected_items = set()
        for i in range(1, n_masters + 1):
            mname = f'M{i:03d}.esp'
            mod_dir = f'Mod{i:03d}'
            mods.append(mod_dir)
            plugs.append(mname)
            item_fid = 0x800 + i
            expected_items.add((mname.casefold(), item_fid))
            put(self.mp(mod_dir) / mname, plugin_bytes([
                group('MISC', record('MISC', item_fid, [sub('EDID', z(f'Item{i}'))])),
                group('LVLI', _lvli(0x800, [(1 + (i % 5), (1 << 24) | item_fid, 1)], lvlf=3)),
            ], masters=['Skyrim.esm']))
        mods.append('WinnerMod')
        plugs.append('Winner.esp')
        put(self.mp('WinnerMod') / 'Winner.esp', plugin_bytes([group('LVLI', _lvli(0x800, [], lvlf=3))], masters=['Skyrim.esm']))
        self._setup_profile(mods, plugs)

        visible = conflicts.plugin_paths(self.mo2, self.game, conflicts.ordered_mods(self.ctx.profile_dir))
        order = conflicts.effective_load_order(plugs, visible)
        cdir = self.mo2 / 'modops/cache'
        meta = cp.scan_order(order, visible, cache_dir=cdir)
        at((cdir / 'cp-scan.marshal').is_file())
        with po(cp, 'read_tes4', se=AssertionError('cp-scan cache should serve second scan_order')):
            meta2 = cp.scan_order(order, visible, cache_dir=cdir)
        ae(set(meta), set(meta2))

        res = cp.run(order, visible, set(), cp.Tagger(order, visible).tags, meta=meta)
        af([s for s in res['skipped'] if 'MORE_THAN' in s.get('reason', '')])
        at(len(res['parts']) >= 3)

        out_dir = md(self.base / 'cp_out')
        read_back = {}
        for idx, part in enumerate(res['parts'], 1):
            data, info = cp.build_plugin(part, order, visible, idx)
            at(len(info['masters']) <= 250)
            p_esp = put(out_dir / info['name'], data)
            cp.validate_plugin(p_esp, info, order, visible, res['owner_type'])
            read_back[info['name'].casefold()] = lv.read_lists(p_esp)['lists']

        # Locate root LVLI in a downstream partition and verify every sub-list + full 310-item expansion
        root_key = ('skyrim.esm', 0x800)
        root_parts = [pn_ for pn_, ls in read_back.items() if root_key in ls]
        ae(1, len(root_parts))
        root_rec = read_back[root_parts[0]][root_key]
        at(2 <= len(root_rec['entries']) <= 255)
        expanded = set()
        seen_subs = set()
        for ref, lvl, cnt, _coed, _pad in root_rec['entries']:
            ae(1, cnt)
            part_k, local_fid = ref
            at(part_k != root_parts[0] and part_k in read_back and local_fid >= 0x800)
            sub_rec = read_back[part_k][(part_k, local_fid)]
            ae(min(e[1] for e in sub_rec['entries']), lvl)
            ae(b'\x00', dict(sub_rec['subs'])[b'LVLD'])
            ae(b'\x03', dict(sub_rec['subs'])[b'LVLF'])
            at(len(sub_rec['entries']) <= 255)
            seen_subs.add(ref)
            for sref, _sl, _sc, _scoed, _spad in sub_rec['entries']:
                expanded.add(sref)
        at(len(seen_subs) >= 2)
        ae(expected_items, expanded)

    def test_r2_xlodgen_non_terrain_wrld_zero_match_corrupt_symlink_and_rollback(self):
        # Non-terrain sub-worldspace (WNAM + PNAM&1) skipped; lodsettings/*.lod filters non-LOD worldspaces
        self._setup_profile(['Base'], ['Skyrim.esm'])
        sky = self.mp('Base') / 'Skyrim.esm'
        parent_subs = [sub('WNAM', _sp('<I', 0x3C)), sub('PNAM', _sp('<H', 1))]
        put(sky, plugin_bytes([_wrld_group([
            (0x3C, 'Tamriel', [(0x100, 0x101, b'\x01\x02')]),
            (0x800, 'WhiterunWorld', [(0x200, 0x201, b'\x03\x04')], parent_subs),
            (0x900, 'ExtraNoLodWorld', [(0x300, 0x301, b'\x05\x06')]),
        ])]))
        fp_all = lod.terrain_world_fingerprints(self.ctx, exe_sha256='abc', options=manifest('xlodgen')['options'])
        at('tamriel' in fp_all['world_fps'] and 'whiterunworld' not in fp_all['world_fps'] and 'extranolodworld' in fp_all['world_fps'])
        put(self.mp('Base') / 'lodsettings/Tamriel.lod', b'lod')
        fp_lod = lod.terrain_world_fingerprints(self.ctx, exe_sha256='abc', options=manifest('xlodgen')['options'])
        ae(['tamriel'], sorted(fp_lod['world_fps']))

        # Out-of-range FormID master index (cp.Skip) in third-party WRLD/CELL must NOT crash _parse_world_terrain
        bad_idx = put(self.mp('Base') / 'OrphanIdx.esp', plugin_bytes([_wrld_group([(0x02000800, 'OrphanW', [(0x02000801, 0x02000802, b'\x09')])])], masters=['Skyrim.esm']))
        at(isinstance(lod._parse_world_terrain(bad_idx), list))

        # pick_worldspaces with only matching 0 TCheckListBox items MUST close form via WM_CLOSE and NOT click Generate
        wlist = ['Tamriel "Skyrim" [WRLD:0000003C]', 'DLC2SolstheimWorld "Solstheim" [WRLD:02000800]']
        ticks, sent = _pick_ticks(wlist, ['Tamriel'], only={'whiterunworld'})
        ae([0], ticks)
        at((1, 16) in sent and (12, 0xF5) not in sent)

        # Incremental autogen_lod when only non-required worldspace is dirty MUST NOT call check_terrain or raise TERRAIN_INCOMPLETE
        tdir = self.base / 'r2_tools'
        dyn_exe = put(tdir / 'DynDOLODx64.exe', b'dyn-r2')
        tex_exe = put(tdir / 'TexGenx64.exe', b'tex-r2')
        xlod_exe = put(tdir / 'xLODGenx64.exe', b'xlod-r2')
        cache_file = put(tdir / 'Edit Scripts/DynDOLOD/Cache/stale.bin', b'x')
        xout = self.mp('xLODGen Terrain Output')
        put(xout / 'meshes/terrain/tamriel/tamriel.4.0.0.btr', b'btr')
        put(xout / 'textures/terrain/tamriel/tamriel.4.0.0.dds', b'dds')
        wjson(xout / '.modops-autogen.json', {
            'schema': 'modops.lod-auto.v1', 'input_fingerprint': 'old', 'global_terrain_fp': 'gfp-same',
            'world_fps': {'tamriel': 'fp-t', 'whiterunworld': 'fp-w-old'},
            'files': {'meshes/terrain/tamriel/tamriel.4.0.0.btr': 'h1', 'textures/terrain/tamriel/tamriel.4.0.0.dds': 'h2'},
        })
        wjson(self.mp('DynDOLOD Output') / '.modops-autogen.json',
              {'schema': 'modops.lod-auto.v1', 'exe_sha256': shared.hash_file(dyn_exe), 'files': {}})
        wjson(self.pf('modops-lod-auto.json'), {'status': 'ROLLED_BACK', 'input_fingerprint': 'old', 'tools': {}})
        put(self.mp('TexGen Output') / '.modops-autogen.json', '{"schema":"modops.lod-auto.v1","input_fingerprint":"f","files":{}}')
        self._setup_profile(['Base', 'TexGen Output', 'xLODGen Terrain Output', 'DynDOLOD Output'], ['Skyrim.esm'])
        seen_only = []

        def fake_run_r2(_hooks, tool, **_k):
            if tool['key'] == 'xlodgen':
                seen_only.append(set(tool.get('only_worlds') or ()))
                return {'status': 'SUCCESS', 'skipped_worlds': True}
            put(Path(tool['output_dir']) / 'DynDOLOD.esm', plugin_bytes([]))
            return {'status': 'SUCCESS'}

        with po(ag, 'find_tool', se=lambda _m, cands, **_: tex_exe if 'tex' in str(cands).lower() else dyn_exe), \
             po(ag, 'ensure_xlodgen', se=lambda _c: xlod_exe), \
             po(ag, 'stage_standalone_tool', se=lambda _c, p: p), \
             po(ag.toolpins, 'require', se=lambda _k, p, **_: p), \
             po(ag, '_tool_due', se=lambda _c, k, *a, **kw: ('o', '' if k == 'texgen' else 'forced')), \
             po(lod, 'terrain_world_fingerprints', se=lambda *_a, **_k: {'global_terrain_fp': 'gfp-same', 'world_fps': {'tamriel': 'fp-t', 'whiterunworld': 'fp-w-new'}}), \
             po(ag, 'check_terrain', se=AssertionError('check_terrain must NOT run for non-required sub-worldspace')), \
             po(ag, 'run_gui_tool', se=fake_run_r2), \
             po(ag, 'write_grass_options', se=lambda *_a: None), \
             po(ag, 'lod_chain_state', se=lambda *_a: {'complete': True, 'missing': [], 'present': []}):
            res = ag.autogen_lod(self.ctx, {'automation': {'enabled': True, 'worldspaces': ['Tamriel']}},
                                 ag.Hooks(launch=lambda *_a: None, uia=object()), snapshot=lambda *_a, **_k: self.base / 'sn', restore=lambda _s: None)
        ae('CURRENT', res['status'])
        ae([{'whiterunworld'}], seen_only)
        at((xout / 'meshes/terrain/tamriel/tamriel.4.0.0.btr').is_file())
        af(cache_file.is_file())

        # Corrupt plugin must propagate out of terrain_world_fingerprints (not silently swallowed)
        put(sky, b'CORRUPT-NOT-TES4')
        with self.assertRaises(Exception):
            lod.terrain_world_fingerprints(self.ctx, exe_sha256='abc', options=manifest('xlodgen')['options'])

        # Symlink guard in reuse_clean_terrain_worlds skips symlinked dirs/files
        prev_s, work_s = self.base / 'sym_prev', self.base / 'sym_work'
        f_ok = put(prev_s / 'meshes/terrain/tamriel/good.btr', b'ok')
        f_sym = put(prev_s / 'meshes/terrain/tamriel/link.btr', b'sym')
        with po(lod, 'nsym', se=lambda p: Path(p) != f_sym):
            lod.reuse_clean_terrain_worlds(prev_s, work_s, {'tamriel'})
        at((work_s / 'meshes/terrain/tamriel/good.btr').is_file() and f_ok.is_file())
        af((work_s / 'meshes/terrain/tamriel/link.btr').exists())

        # rollback_lod_chain invalidates scan cache for rolled-back mods
        inv_calls = []
        with po(rules, 'invalidate_scan_mods', se=lambda _c, ms: inv_calls.append(list(ms))):
            ag.rollback_lod_chain(self.ctx, lambda _s: None, [('TexGen Output', str(self.base / 'sn'))])
        ae([['TexGen Output']], inv_calls)

    def test_r2_loot_view_case_collision_and_st_dev_ino_guard(self):
        self._setup_profile(['LowMod', 'HighMod'], ['Skyrim.esm'])
        put(self.game / 'Data/Skyrim.esm', plugin_bytes([], flags=1))
        put(self.mp('LowMod') / 'SKSE/Plugins/Foo.dll', b'low-dll')
        put(self.mp('HighMod') / 'SKSE/Plugins/foo.dll', b'high-dll')
        view = st._loot_build_view(self.ctx, self.base / 'loot_view_ci')
        dlls = list((view['root'] / 'game/Data/SKSE/Plugins').iterdir())
        ae(1, len(dlls))
        ae(b'high-dll', dlls[0].read_bytes())

        # _sync_link_dir must require st_ino != 0 and matching st_dev before treating as unchanged hardlink
        src_d, dst_d = self.base / 'dev_src', self.base / 'dev_dst'
        f_a = put(src_d / 'A.esp', b'alpha')
        st._sync_link_dir(dst_d, {'A.esp': f_a})
        real_lstat = os.lstat

        def fake_diff_dev(p):
            r = real_lstat(p)
            dev = 1 if Path(p).parent == src_d else 2
            return os.stat_result((r.st_mode, r.st_ino, dev, r.st_nlink, r.st_uid, r.st_gid, r.st_size, r.st_atime, r.st_mtime, r.st_ctime))
        relinked = []
        with po(st.os, 'lstat', se=fake_diff_dev), po(st, '_loot_link', se=lambda s, d: (relinked.append(d.name), st._loot_link.__wrapped__(s, d) if hasattr(st._loot_link, '__wrapped__') else 0)[1]):
            st._sync_link_dir(dst_d, {'A.esp': f_a})
        ae(['A.esp'], relinked)

        # st_ino == 0 must NOT raise UnboundLocalError on short-circuited walrus
        def fake_zero_ino(p):
            r = real_lstat(p)
            return os.stat_result((r.st_mode, 0, r.st_dev, r.st_nlink, r.st_uid, r.st_gid, r.st_size, r.st_atime, r.st_mtime, r.st_ctime))
        relinked0 = []
        with po(st.os, 'lstat', se=fake_zero_ino), po(st, '_loot_link', se=lambda s, d: (relinked0.append(d.name), 0)[1]):
            st._sync_link_dir(dst_d, {'A.esp': f_a})
        ae(['A.esp'], relinked0)

    def test_r2_lvli_high_level_chunk_proportional_weights_tier0_and_coed_global(self):
        # Case A: non-UseAll (lvlf=1) 260 entries: 240 at level=1 + 20 at level=25 -> high-level chunk gets level=25 & proportional weights
        put(self.game / 'Data/Skyrim.esm', plugin_bytes([group('LVLI', _lvli(0x800, [], lvlf=1))], flags=1))
        mods, plugs = [], ['Skyrim.esm']
        for i in range(1, 261):
            mname, mod_dir, item_fid = f'H{i:03d}.esp', f'HMod{i:03d}', 0x800 + i
            mods.append(mod_dir)
            plugs.append(mname)
            lv_i = 1 if i <= 240 else 25
            recs = [
                group('MISC', record('MISC', item_fid, [sub('EDID', z(f'HI{i}'))])),
                group('LVLI', _lvli(0x800, [(lv_i, (1 << 24) | item_fid, 1)], lvlf=1)),
            ]
            put(self.mp(mod_dir) / mname, plugin_bytes(recs, masters=['Skyrim.esm']))
        mods.append('HWin')
        plugs.append('HWin.esp')
        put(self.mp('HWin') / 'HWin.esp', plugin_bytes([group('LVLI', _lvli(0x800, [], lvlf=1))], masters=['Skyrim.esm']))
        self._setup_profile(mods, plugs)
        vis = conflicts.plugin_paths(self.mo2, self.game, conflicts.ordered_mods(self.ctx.profile_dir))
        order = conflicts.effective_load_order(plugs, vis)
        res = cp.run(order, vis, set(), cp.Tagger(order, vis).tags)
        af([s for s in res['skipped'] if 'MORE_THAN' in s.get('reason', '')])
        out_dir = md(self.base / 'cp_r2_out')
        rb = {}
        for idx, part in enumerate(res['parts'], 1):
            data, info = cp.build_plugin(part, order, vis, idx)
            at(len(info['masters']) <= 250)
            p_esp = put(out_dir / info['name'], data)
            cp.validate_plugin(p_esp, info, order, vis, res['owner_type'])
            rb[info['name'].casefold()] = lv.read_lists(p_esp)['lists']
        rk = ('skyrim.esm', 0x800)
        rp_name = [k for k, v in rb.items() if rk in v][0]
        r_ents = rb[rp_name][rk]['entries']
        at(len(r_ents) <= 255)
        counts_by_lv = {}
        for ref, lvl, cnt, *_ in r_ents:
            ae(1, cnt)
            sub_r = rb[ref[0]][ref]
            ae(min(e[1] for e in sub_r['entries']), lvl)
            counts_by_lv[lvl] = counts_by_lv.get(lvl, 0) + 1
        at(25 in counts_by_lv and 1 in counts_by_lv)
        at(counts_by_lv[1] > 10 * counts_by_lv[25])

        # Case B: lvlf=0 (closest-level tiered): distinct tiers split cleanly; single >250-master tier drops cleanly
        item_ok = {'type': 'LVLI', 'key': ('skyrim.esm', 0x810), 'entries': [
            ((f'h{i:03d}.esp', 0x800 + i), 1 if i <= 150 else 10, 1, None, (0, 0, 0)) for i in range(1, 261)
        ], 'record': {'header': b'LVLI' + _sp('<QIIHH', 0, 0x810, 0, 44, 0), 'lvlg': None,
                      'subs': [(b'EDID', b'TierOk\x00'), (b'LVLD', b'\x00'), (b'LVLF', b'\x00')]}}
        bins_ok, drop_ok = cp.partition([('lvl', item_ok)], order, vis)
        ae([], drop_ok)
        at(len(bins_ok) >= 3)

        item_bad = {**item_ok, 'key': ('skyrim.esm', 0x811), 'entries': [
            ((f'h{i:03d}.esp', 0x800 + i), 5, 1, None, (0, 0, 0)) for i in range(1, 261)
        ]}
        _, drop_bad = cp.partition([('lvl', item_bad)], order, vis, max_masters=250)
        at(any('MORE_THAN_250_MASTERS' in d['reason'] for d in drop_bad))

        # Case C: COED global FormID tuple origin ent[3][1][0] accounted in chunk master cap
        item_coed = {**item_ok, 'key': ('skyrim.esm', 0x812), 'entries': [
            (('h001.esp', 0x801), 1, 1, (('h002.esp', 0x802), ('h003.esp', 0x803), 1.0), (0, 0, 0)),
            (('h004.esp', 0x804), 1, 1, None, (0, 0, 0)),
            (('h005.esp', 0x805), 1, 1, None, (0, 0, 0)),
            (('h006.esp', 0x806), 1, 1, None, (0, 0, 0)),
        ], 'record': {**item_ok['record'], 'subs': [(b'EDID', b'CoedG\x00'), (b'LVLD', b'\x00'), (b'LVLF', b'\x01')]}}
        bins_c, drop_c = cp.partition([('lvl', item_coed)], order, vis, max_masters=4)
        at(any('MORE_THAN_4_MASTERS' in d['reason'] for d in drop_c) or all(len(b) <= 4 for b in bins_c))
        # With max_masters=5 (cap=3), entry 0 uses 3 masters (h001, h002, h003) -> MUST sit alone in its chunk!
        bins_c5, drop_c5 = cp.partition([('lvl', item_coed)], order, vis, max_masters=5)
        ae([], drop_c5)
        synth_chunks = [it['entries'] for b in bins_c5 for k, it in b if k == 'lvl' and it.get('synthetic')]
        at(any(len(ch) == 1 and ch[0][0] == ('h001.esp', 0x801) for ch in synth_chunks))

    def test_r2_mod_stamp_nested_depth3_and_inplace_asset_disk_persist(self):
        mroot = self.mp('ModDeep')
        put(mroot / 'textures/a/b/leaf1.dds', b'1')
        places = {'ModDeep': (0, '')}
        ms.group_mods(self.mo2 / 'mods', ['ModDeep'], (), places)
        st1 = ms._mod_stamp(mroot)
        k1 = ms._asset_keys(mroot)
        at('loose:textures/a/b/leaf1.dds' in k1)
        # Add depth-3 file and advance leaf directory mtime -> stamp changes, in-place overwrite persists to disk
        put(mroot / 'textures/a/b/leaf2.dds', b'2')
        bump = time.time() + 10
        os.utime(mroot / 'textures/a/b', (bump, bump))
        st2 = ms._mod_stamp(mroot)
        at(st2 != st1)
        prev_len = len(ms._ASSET_DISK)
        ms.group_mods(self.mo2 / 'mods', ['ModDeep'], (), places)
        ae(prev_len, len(ms._ASSET_DISK))
        # Reload from asset-keys.marshal from scratch -> MUST see leaf2.dds
        ms._ASSET_DISK.clear()
        ms._SORT_LOADED.clear()
        k2 = ms._asset_keys(mroot)
        at('loose:textures/a/b/leaf2.dds' in k2)
        # Delete leaf2.dds and advance mtime -> stamp changes and leaf2.dds disappears
        (mroot / 'textures/a/b/leaf2.dds').unlink()
        os.utime(mroot / 'textures/a/b', (bump + 10, bump + 10))
        at(ms._mod_stamp(mroot) != st2)
        af('loose:textures/a/b/leaf2.dds' in ms._asset_keys(mroot))

    def test_r2_quick_polish_qoc_aux_pi_names_and_run_parallel_env_guard(self):
        import modops_sources as src_m
        af(src_m._QOC_AUX_RX.search('Vigilant Voiced'))
        af(src_m._QOC_AUX_RX.search('Quest Overhaul Voiced'))
        at(src_m._QOC_AUX_RX.search('ElevenLabs Voiced'))
        at(src_m._QOC_AUX_RX.search('Voiced Addon'))
        at(src_m._QOC_AUX_RX.search('Voiced Patch'))
        at(src_m._QOC_AUX_RX.search('Voiced Narration'))
        rp_txt = rtxt(ROOT / 'tests/run_parallel.py')
        at('mock._patch._active_patches' in rp_txt and '_BASE_ENV' in rp_txt)
        mt_txt = rtxt(ROOT / 'tools/modops_model_translate.py')
        at('models._PI_NAMES' in mt_txt)

    def test_s5_3_run_parallel_lpt_sharding_and_lazy_worker(self):
        sys.path.insert(0, str(ROOT / 'tests'))
        import run_parallel as rp
        try:
            targets = rp._discover_module_targets(ROOT / 'tests', 'test_counterexamples_invariants')
            at(len(targets) >= 2 and all(isinstance(s, list) and s and all(t.startswith('test_counterexamples_invariants.') for t in s) for s in targets))
            # Verify warm _WORKER_CODE executes multiple targets lazily without dying on _reset
            wsub1, wsub2 = md(self.base / 'wsub1'), md(self.base / 'wsub2')
            env = {**os.environ, 'PYTHONDONTWRITEBYTECODE': '1', 'PYTHONPYCACHEPREFIX': str(self.base / 'pyc')}
            with subprocess.Popen(
                [sys.executable, '-B', '-c', rp._WORKER_CODE, str(ROOT / 'tests')],
                cwd=str(ROOT / 'tests'), env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.PIPE, text=True, encoding='utf-8',
            ) as proc:
                try:
                    for sub, tag, tgt in ((wsub1, '__B1_DONE_1__', 'test_w20_lod.Options.test_options_file_and_pins'),
                                          (wsub2, '__B1_DONE_2__', 'test_w20_lod.Options.test_options_file_and_pins')):
                        proc.stdin.write(json.dumps({'targets': [tgt], 'temp': str(sub), 'tag': tag}) + '\n')
                        proc.stdin.flush()
                        seen_done = False
                        for ln in proc.stdout:
                            if ln.strip() == tag:
                                seen_done = True
                                break
                        at(seen_done)
                    ae(None, proc.poll())
                finally:
                    try:
                        proc.stdin.close()
                    except OSError:
                        pass
                    err = proc.stderr.read()
                    proc.wait(timeout=30)
            ae('', err.strip())
            for sub in (wsub1, wsub2):
                res_f = sub / '.dbw-res.json'
                at(res_f.is_file())
                msg = rjson(res_f)
                ae((True, 1), (msg['ok'], msg['ran']))
        finally:
            if str(ROOT / 'tests') in sys.path:
                sys.path.remove(str(ROOT / 'tests'))


if __name__ == '__main__':
    unittest.main()

from pathlib import Path
from types import SimpleNamespace
from unittest import mock
import json, os, re, tempfile, time, unittest
from fixture import FakeMO2, ROOT, put, rbytes, rtxt, wjson, md, ae, af, ain, at
import modops_sort as sort
import modops_sources as src
from modops_shared import cfs, gv, plk, plks, sub2
_f0 = sort.quality_vfs_rank
_jl = json.loads

def _jt(s):
    return tuple(_jl(s))

def _eq(*a):
    ae(a[:(n := (len(a) // 2))], a[n:])
CFG = src._slots_cfg()
EXCL = [re.compile(p, re.I) for p in CFG['exclude_patterns']]
LEGACY = [re.compile(c['legacy'], re.I) for c in CFG['upgrade_chains']]
hit = lambda s: any((p.search(s) for p in EXCL))
KNOWN_TRUE = {'Daedric Enigma -Daedric Princes Voice Rework- SSE  (Old Version) 2.5'}

class Policy(unittest.TestCase):

    def test_policy_and_chains_are_well_formed(self):
        af(b'\r\n' in rbytes(ROOT / 'config/renewal-slots.json'))
        _eq(_jl('{"quality_first":true,"min_fps_floor":30,"prefer_resolution_order":["8K","4K","PBR","2K","1K"],"require_runtime_compat":"1.7.104","stale'
            'ness_months":18,"hardware_ceiling_maximize":true,"auto_replace_stale_same_category":true}'), len((ids := plk(CFG['upgrade_chains'], 'id'))), CFG['policy'], len(set(ids)))
        at(all((c['legacy'].startswith('^') for c in CFG['upgrade_chains'])) and {'dar-to-oar', 'fnis-nemesis-to-pandora', 'mco-skysa-to-bfco',
            'enb-evlas-to-community-shaders', 'controlmap-to-kontrol', 'legacy-textures-to-pbr-parallax', 'legacy-lighting-to-lux'} <= set(ids))

class Excludes(unittest.TestCase):

    def test_blocks_outdated_gog_conflicts_and_english_renamers(self):
        for s in _jl('["OUTDATED Realistic Greatsword Combat Animation Overhaul","Brutal Flora Harvest Fix (Obsolete)","ReProccer Reborn (OBSOLETE)","Iconic\''
            's Real Hay (Legacy)","Tomato\'s PBR Whiterun (OLD)","Some Voice Rework SSE (Old Version) 2.5","Enigma (Redundant)","Auri - Dismount AI f'
            'ix\\nDEPRECATED AS OF AURI 2.0.","Some Fix\\nThis mod is no longer supported.","Cool Mod - GOG version","Cool Mod [GOG]","Cool Mod\\nPat'
            'ch for the GOG release only","Cool Mod\\n1.6.1170 only build","For Honor Power Attack","Simple Power Attacks","Power Attack Key NG","Tam'
            'rielic Names\\nA name pack for NPCs Names Distributor.","Improvement Names Customized","Unique Region Names","Book Names SkyPatcher","So'
            'ul Gem Universal Sorting - SkyPatcher","EVLaS - Enhanced Volumetric Lighting and Shadows","Pretty Clouds\\nRequires EVLaS.","Paraglider '
            '- no ESP version","Controlmap.txt Fixed","hank\'s gamepad and controller fixes\\nAn edited controlmap.txt file"]'):
            at(hit(s), s)

    def test_zero_false_positives_on_curated_catalogue_and_active_stack(self):
        names = plk(src.load_global_sources()['curated_entries'], 'name')
        names += [e['name'] for e in _jl(rbytes(ROOT / 'config/modlist-catalog.json').decode('utf-8-sig'))['entries'] if e.get('enabled', True)]
        at({n for n in names if hit(n)} <= KNOWN_TRUE and [] == [n for n in names if any((p.search(n) for p in LEGACY))])
        ae([],
            [s for s in _jt('["Faster Decompression\\nImproves loading times by replacing the game\'s outdated decompression libraries.","DrJacopo\'s - 3D Thistle\\n'
            'A 3D replacer for the outdated thistle plant.","Bow Before The Dead - Draugr Sounds Legacy Edition - SSE PORT","Immersive Interactions -'
            ' Animated Actions - Legacy Settings Loader","Environs - Abandoned Abodes 1.0.4","Kontrol","Inventory Renamer SKSE","Lux - SkyPatcher","P'
            'andora Behaviour Engine v5.0.0-beta","NORDIC UI - Interface Overhaul - CHT Translation","Open Animation Replacer\\nModern replacement fo'
            'r Dynamic Animation Replacer.","BFCO - elden rim moveset collection (SCAR)","Community Shaders","Paraglider","Cool Mod\\nSupports the St'
            'eam and GOG versions.","Cool Mod\\nWorks on GOG and Steam.","House of Horrors Divine Intervention","Better Jumping SE\\nSupports SE and '
            'AE; no controlmap edit needed for AE.","NND CHT Translation\\nTraditional Chinese names for NPCs Names Distributor.","Precision\\nCompat'
            'ible with Simple Power Attacks? No.","Sky Sync - Community Shaders 1.1.0","Vivid Landscapes - Complex Parallax Occlusion Snow","NPCs Nam'
            'es Distributor"]') if hit(s) or any((p.search(s) for p in LEGACY))])

    def test_linear_time_on_40kb_adversarial_inputs(self):
        k = 40000
        evil = ['OUTDATED ' * (k // 9), 'a ' * (k // 2) + 'GOG', 'GOG ' * (k // 4), 'for ' * (k // 4) + 'NND', 'NPCs ' * (k // 5), 'control ' * (k // 8),
            'Paraglider ' + 'x ' * (k // 2), '(' * k, 'requires ' * (k // 9) + 'EVLaS', 'x' * k + ' controlmap', 'a\n' * (k // 2) + 'GOG version',
            'Dynamic Animation Replacer ' * (k // 27), 'Skyrim HD ' * (k // 10), 'no longer ' * (k // 10), '[' * k + 'legacy']
        at(all((len(s) >= 39000 for s in evil)))
        t = time.process_time()
        for s in evil:
            for p in EXCL + LEGACY:
                p.search(s)
        at(time.process_time() - t < 1.5)

class Supersession(unittest.TestCase):

    def test_installed_successor_blocks_its_legacy_mods(self):
        pats = src._excl(CFG, _jl('[{"name":"Open Animation Replacer"},{"name":"Lux"},{"name":"Kontrol"},{"name":"Community Shaders"}]'))
        at(all(map((blocked := (lambda s: any((p.search(s) for p in pats)))),
            _jt('["Dynamic Animation Replacer","ELFX - Enhanced Lights and FX","Relighting Skyrim SSE","Controlmap.txt Fixed","EVLaS","ENB Light"]'))))
        af(any(map(blocked, _jt('["Lux Orbis","Open Animation Replacer - IED Conditions","Lanterns of Skyrim II"]'))))
        off = src._excl(CFG, _jl('[{"name":"Lux","enabled":false}]'))
        af(any((p.search('Relighting Skyrim SSE') for p in off)))
        _eq(len(EXCL), len(EXCL), len(src._excl(CFG, [])),
            len(src._excl(CFG, _jl('[{"name":"Lux - Translation"},{"name":"Open Animation Replacer - Patch"}]'))))

    def test_curated_slot_prefers_the_stronger_successor(self):
        slot = next((s for s in CFG['slots'] if s['slot_id'] == 'animation-replacer'))
        _eq(['dar-33746'], True, (oar := next((c for c in slot['known_candidates'] if c['id'] == 'oar-92109')))['supersedes'], '1.7.104' in oar['runtimes'])
        at(oar['quality_tier'] > next((c for c in slot['known_candidates'] if c['id'] == 'dar-33746'))['quality_tier'])

class QualityFirst(FakeMO2, unittest.TestCase):
    POL = CFG['policy']

    def test_hi_res_pbr_outranks_1k_2k_above_floor_and_falls_back_below(self):
        tier = lambda name, fps: src._peer_tier(3000, name, self.POL, fps)
        for fps in _jl('[null,60,83.5]'):
            at(tier('Rocks 4K PBR', fps) > tier('Rocks 1K', fps) and tier('Rocks 8K', fps) > tier('Rocks 2K', fps))
        at(tier('Rocks 4K PBR', 29.3) < tier('Rocks 1K', 29.3))
        _eq(tier('Rocks 1K', 29.3), 0, 1, tier('Rocks 1K', 90), src._qf_bump('Rocks 4K PBR', {'quality_first': False}, 90),
            src._peer_tier(0, 'Rocks 4K', self.POL, 10))

    def test_measured_fps_is_the_c1_winner_worst_vista(self):
        _t0 = self.ctx
        md(_t0.profile_dir)
        at(src._c1_fps(_t0) is None)
        vis = lambda *f: [{'frame_time': {'median_fps': x}} for x in f] + [{'key': 'no telemetry'}]
        wjson(self.pf('modops-c1.json'), {'winner': {'name': 'high'}, 'presets': [{'name': 'ultra', 'status': 'FAIL', 'vistas': vis(29.3, 60.8)},
            {'name': 'high', 'status': 'PASS', 'vistas': vis(83.5, 86.7)}, {'name': 'high', 'status': 'PASS', 'vistas': vis(95.5)}]})
        ae(83.5, src._c1_fps(_t0))
        put(self.pf('modops-c1.json'), '[1]')
        at(src._c1_fps(_t0) is None)
        for body in ({'winner': {}, 'presets': [{'status': 'PASS', 'vistas': vis(70.0)}]},
            {'winner': {'name': 'high'}, 'presets': [{'name': 'high', 'status': 'PASS', 'vistas': vis(True)}]}):
            wjson(self.pf('modops-c1.json'), body)
            at(src._c1_fps(_t0) is None)

class AllCategoryRenewal(FakeMO2, unittest.TestCase):
    TEX, GP, Q, AU = (sort.CATEGORIES[i] for i in _jt('[3,8,9,10]'))

    def test_every_category_has_renewal_coverage(self):
        for c in sort.CATEGORIES[:12]:
            at(any((sl['category'] == c and any((k.get('supersedes') for k in sl['known_candidates'])) for sl in CFG['slots'])), c)

    def test_round_robin_stale_discovery_never_starves_a_category(self):
        ents = [self.entry(f'Tex {i}', kind='nexus', modid=500 + i, category=self.TEX, file_date_epoch=1 + i) for i in range(8)]
        ents += [self.entry(n, kind='nexus', modid=m, category=c, file_date_epoch=100) for n, m,
            c in (('Gp', 601, self.GP), ('Qs', 602, self.Q), ('Au', 603, self.AU))]
        self.catalog(ents)
        self.enterContext(mock.patch('modops_size.STALE_PER_RUN', 6))
        spec = src.discover_renewal_spec(self.ctx, discover=True, save_mode='clean_save', slots_path=ROOT / 'config/renewal-slots.json',
            query_fn=lambda *_a, **_k: {}, files_fn=lambda *_a, **_k: [], contents_fn=lambda *_a, **_k: [])
        ae({'stale-500', 'stale-501', 'stale-502', 'stale-601', 'stale-602', 'stale-603'}, {k for k in spec['slots'] if k.startswith('stale-')})

    def test_mirrored_nexus_and_direct_entries_get_mirror_updates(self):
        rel = lambda tag, *names: {'tag_name': tag, 'assets': [{'name': n, 'digest': 'sha256:' + 'ef' * 32,
            'browser_download_url': f'https://github.com/o/gh/releases/download/{tag}/{n}'} for n in names]}
        obs = src.check_mirror_updates([(e := _jl('{"name":"Gh Mod","kind":"nexus","modid":7,"version":"1.0"}')), {**e, 'kind': 'direct'}],
            mirrors=(mir := _jl('[{"name":"Gh Mod","modid":7,"kind":"github","repo":"o/gh"}]')), github_fn=lambda _r: rel('v1.4', 'gh-1.4.7z'))
        _eq([('github', '1.0', 'v1.4', 'ef' * 32)] * 2, [], [], [], [(*gv(o, 'source installed available'), sub2(o, 'mirror', 'sha256')) for o in obs],
            src.check_mirror_updates([e], mirrors=mir, github_fn=lambda _r: rel('v1.0', 'gh-1.0.7z')),
            src.check_mirror_updates([{**e, 'modid': 8}], mirrors=mir, github_fn=lambda _r: rel('v9', 'gh-9.7z')),
            src.check_mirror_updates(_jl('[{"name":"Gh Mod","kind":"github","repo":"o/gh","version":"1.0"}]'), mirrors=[],
            github_fn=lambda _r: rel('v1.4', 'gh-1.4.7z')))

class VfsSupersession(unittest.TestCase):
    PAIRS = (_jt('["Cool Mod (Old Version)","Cool Mod","SUPERSEDED_MOD"]'), _jt('["Fancy Hair [Deprecated]","Fancy Hair SE","SUPERSEDED_MOD"]'),
        _jt('["Rocks (Outdated)","Rocks Remastered","SUPERSEDED_MOD"]'),
        _jt('["Dynamic Animation Replacer","Open Animation Replacer","SUPERSEDED_BY_UPGRADE_CHAIN"]'),
        _jt('["Enhanced Lights and FX","Lux","SUPERSEDED_BY_UPGRADE_CHAIN"]'),
        _jt('["Skyrim Flora Overhaul SE","Happy Little Trees","SUPERSEDED_BY_UPGRADE_CHAIN"]'),
        _jt('["Amazing Follower Tweaks SE","Nether\'s Follower Framework","SUPERSEDED_BY_UPGRADE_CHAIN"]'),
        _jt('["Auto Unequip Shield to Back for Skyrim SE - Backshields SE","Immersive Equipment Displays 1.7.4","SUPERSEDED_BY_UPGRADE_CHAIN"]'))

    def guard(self, names):
        with tempfile.TemporaryDirectory() as d:
            for n in names:
                md(Path(d, 'mods') / n)
            return sort.vfs_ui_map_guard(d, list(names))[1]

    def test_legacy_mods_retire_only_when_a_successor_is_active(self):
        _eq({old: why for old, _new, why in self.PAIRS}, {}, {}, self.guard([n for p in self.PAIRS for n in p[:2]]),
            self.guard([old for old, _new, _why in self.PAIRS]), self.guard(['Immersive Citizens - AI Overhaul SE']))
        elfx = 'Enhanced Lights and FX'
        alla = 'Automated Leveled List Addition'
        chain = 'SUPERSEDED_BY_UPGRADE_CHAIN'
        for names, want in (_jt('[["Immersive Citizens - AI Overhaul SE","CHT - Immersive Citizens - AI Overhaul SE"],{}]'), ([elfx, 'Lux Via'], {}),
            ([elfx, "JK's Skyrim - Lux Patch"], {}), ([elfx, 'Lux'], {elfx: chain}), ([alla, 'SkyPatcher - NARC Remade'], {}),
            ([alla, 'SkyPatcher 8.0.1'], {alla: chain}), _jt('[["Dynamic Animation Replacer","[CHT] Open Animation Replacer"],{}]')):
            with self.subTest(names=names):
                ae(want, self.guard(names))

class QualityVfsRank(FakeMO2, unittest.TestCase):

    def test_tiers_and_sort_mods_order_with_explicit_edges_winning(self):
        import modops
        ae((tiers := _jl('{"Illustrious Whiterun 8K PBR":0,"Kanjs - Nests and Eggs PBRed":0,"Vanilla PBR AIO":1,"SMIM PBR":1,"Rocks Complex Parallax":2,"Rocks 4K"'
            ':3,"Rocks High Poly":3,"Skyrim 202X Downscale 4K":4,"Wet and Cold SE 2.4.0":4,"Skyland Whiterun":5,"Rocks 2K":5,"Rocks 1K":6,"Iconic Hay'
            ' (Legecy)":6,"Osmodius Pack":6,"Rocks 2016":6,"Rock4Kids":4,"UI Overhaul":4}')), {n: _f0(n) for n in tiers})
        md(self.mp('Plain Rocks/PBRNifPatcher'))
        _eq(0, 4, 4, _f0('Plain Rocks', root=self.mp('Plain Rocks')), _f0('Plain Rocks'), _f0('Plain Rocks', root=self.mp('missing')))
        e = lambda n, **k: self.entry(n, **k)
        low = _jl('["Rocks 1K","Skyland Whiterun","Skyking Alchemy Ingredients","Wet and Cold SE 2.4.0","Rocks 4K","Rocks Complex Parallax","Vanilla PBR AI'
            'O","Kanjs - Nests and Eggs PBRed","Wet and Cold - Cleaned and Upscaled PBR","Illustrious Whiterun 8K PBR"]')
        _eq(_jl('["Kanjs - Nests and Eggs PBRed","Wet and Cold - Cleaned and Upscaled PBR","Illustrious Whiterun 8K PBR","Vanilla PBR AIO","Rocks Complex'
            ' Parallax","Rocks 4K","Skyking Alchemy Ingredients","Wet and Cold SE 2.4.0","Skyland Whiterun","Rocks 1K"]'), ['Plain Rocks', 'Rocks 4K'], modops.sort_mods([e(n, priority=i) for i, n in enumerate(low)]), modops.sort_mods([e('Rocks 4K'), e('Plain Rocks')], self.mo2))
        for k in _jl('["requires","dependencies","after"]'):
            ae(['Skyland Whiterun', 'Illustrious Whiterun 8K PBR'], modops.sort_mods([e('Illustrious Whiterun 8K PBR'),
                e('Skyland Whiterun', **{k: ['Illustrious Whiterun 8K PBR']})]), k)
        _eq(['Skyland Whiterun', 'Illustrious Whiterun 8K PBR'], ['B 4K', 'A 1K'],
            modops.sort_mods([e('Illustrious Whiterun 8K PBR', before=['Skyland Whiterun']), e('Skyland Whiterun')]),
            modops.sort_mods([e('A 1K', after=['B 4K']), e('B 4K', after=['A 1K'], requires=['A 1K'])]))

    def test_null_edges_and_a_soft_cycle_keep_every_other_soft_edge(self):
        import modops
        ae(['Rocks 4K', 'Rocks 1K'], modops.sort_mods([(e := (lambda n, **k: self.entry(n, **k)))('Rocks 1K', after=None, before=None, requires=None),
            e('Rocks 4K', dependencies=None)]))
        at((out := modops.sort_mods([e('A 2K', after=['B 2K']), e('B 2K', after=['A 2K']), e('C 8K'), e('D 1K', after=['C 8K']),
            e('E 1K', before=['C 8K'])])).index('D 1K') < out.index('C 8K') < out.index('E 1K'), out)
        ae(sorted(['X 4K', 'Y 1K']), sorted(modops.sort_mods([e('X 4K', requires=['Y 1K']), e('Y 1K', requires=['X 4K'])])))

    def test_translation_overlays_outrank_english_4k_bases(self):
        import modops
        e = self.entry
        fl = 'zz - FastLean V8 Unified Taiwan CHT Overlay'
        cht = 'CHT - Final Translation Patch'
        lsc = 'Lore-Friendly Load Screen Compendium 2.1 - 16-9 4K'
        _eq(0, 0, 4, 4, 3, 5, (r := _f0)(fl, {'name': fl, 'kind': 'translation'}), r('Some Mod', {'category': 'Translation'}),
            r('UI - Traditional Chinese', _jl('{"category":"Translation","requires":["UI"]}')), r('Some Mod', {'name': 'Some Mod'}), r('Some 4K Mod'),
            r('Some 2K Mod'))
        tr = lambda n: e(n, kind='translation')
        got = modops.sort_mods([e(lsc), tr(fl), tr(cht)])
        ae([fl, cht, lsc], got)
        got = modops.sort_mods([e('Some 2K Mod'), e('Some 4K Mod')])
        ae(['Some 4K Mod', 'Some 2K Mod'], got)

    def test_detect_updates_covers_every_pinned_core_tool(self):
        import modops
        nx = lambda m: _jl('[{"version":"999.0","category":"MAIN"}]')
        rows = [r for r in modops.detect_updates(self.ctx, [], github_lookup=lambda r: 'v999', nexus_lookup=nx) if r['source'] == 'tool']
        core = {'7-Zip', 'Pandora Behaviour Engine+', 'Mod Organizer 2', 'SKSE64', 'LOOT', 'xEdit (SSEEdit64)', 'PGPatcher', 'FasterNGIO', 'BodySlide',
            'EasyNPC'}
        at((core <= plks(rows, 'name') and all((r['update'] for r in rows if r['name'] in core)))
            and {'unknown'} == plks(modops.detect_updates(self.ctx, [], github_lookup=lambda r: {}[r], nexus_lookup=lambda m: {}[m]), 'available'))

class LowerResAndOrphans(unittest.TestCase):

    def guard(self, mods):
        with tempfile.TemporaryDirectory() as d:
            for n, tops in mods.items():
                for t in tops:
                    md(Path(d, 'mods') / n / t)
                md(Path(d, 'mods') / n)
            return sort.vfs_ui_map_guard(d, list(mods))[1]

    def test_lower_res_duplicates_retire_without_mesh_or_plugin_loss(self):
        _t0 = self.guard
        T = ('textures',)
        _eq(dict.fromkeys((pairs := _jl('{"ElSopa - HD Keys Redone 1K":"ElSopa - HD Keys Redone SE","ElSopa HD - Dirt Blast SE 2K":"ElSopa HD - Dirt Blast SE","ElSopa HD - Remad'
            'e Better Dust Piles 2K":"ElSopa HD - Remade Better Dust Piles SE","Rally\'s Lava":"Rally\'s Lava 4K","ElSopa HD - Unique Hand Made Signs'
            ' Overhaul SE 2K":"ElSopa HD - Unique Hand Made Signs Overhaul SE","Rally\'s Water Foam":"Rally\'s Water Foam HQ - 4K","Rally\'s Werewolf'
            ' Totems":"Rally\'s Werewolf Totems 4K-2K","Quality CubeMaps - HD Cube Maps Optimized 1.02":"Quality CubeMaps - HD Cube Maps 1.02","Glowi'
            'ng Ore Veins 300 SSE - Optimized 1.0":"Glowing Ore Veins 300 SSE"}')), 'LOWER_RES_DUPLICATE'), {}, _t0({n: T for p in pairs.items() for n in p}), _t0({'Embers XD': ('embers xd.esp', 'textures'), 'Embers XD 4K': T, 'Wet and Cold SE 2.4.0': ('wetandcold.esp',), 'Wet and Cold SE 4K': T, 'GDOS SE 1.1': ('gdos.bsa',), 'GDOS SE 4K': T, 'Pilgrim 1.3.1': ('skse',), 'Pilgrim 4K': T, "Rally's Rocks": ('textures', 'meshes'), "Rally's Rocks 4K": T, "Tomato's Rocks": T, "Tomato's Rocks PBR": T, 'Lamps 1K': ('pbrnifpatcher',), 'Lamps 4K': T, 'Abc 1K': T, 'Abc 4K': T}))
        T = ('textures',)
        ae(_jt('[{"Skyrim 202X Downscale 4K":"OBSOLETE_DOWNSCALE_PACK"},{},"skyrim 202x - part 1","skyrim 202x - part 2",0,1,3]'),
            (_t0(dict.fromkeys(_jl('["Skyrim 202X","Skyrim 202X Downscale 4K","Vanilla PBR AIO"]'), T)),
            _t0(dict.fromkeys(['Skyrim 202X - Part 1 - 4K', 'Skyrim 202X - Part 2 - 2K'], T)), sort._dup_stem('Skyrim 202X - Part 1 - 4K'),
            sort._dup_stem('Skyrim 202X - Part 2 - 2K'), sort._dup_score('Skyrim 202X Downscale 4K'), sort._dup_score('Skyrim 202X'),
            sort._dup_score('Mod 4K-2K')))
        for mods, want in (({'Nordic Armor SE': ('nordic.esp', 'meshes'), 'Nordic Armor SE 2K': T}, {}),
            ({'Wet and Cold SE 2.4.0': ('wet.esp', 'textures'), 'Wet and Cold SE 2K': T}, {}),
            ({'Wet and Cold SE 4K': ('wet.esp', 'textures'), 'Wet and Cold SE 2K': T}, {'Wet and Cold SE 2K': 'LOWER_RES_DUPLICATE'}),
            ({'FX Overhaul 2K': ('textures', 'sound'), 'FX Overhaul 4K': T}, {}), ({'FX Overhaul 2K': ('textures', 'docs'), 'FX Overhaul 4K': T},
            {'FX Overhaul 2K': 'LOWER_RES_DUPLICATE'})):
            with self.subTest(mods=mods):
                ae(want, _t0(mods))

    def test_dup_stem_is_linear_on_adversarial_suffixes(self):
        start = time.process_time()
        _eq('mod' + ' - 4k-2k' * 200 + ' (pbr)', 'mod', sort._dup_stem('Mod' + ' - 4K-2K' * 200 + ' (PBR)'), sort._dup_stem('Mod' + ' - 4K-2K' * 200))
        at(time.process_time() - start < 0.5)

    def test_orphan_hair_patch_retires_only_without_its_base(self):
        patch = 'Faithful Faces - Vanilla Hair Remake SMP - Consistency Patches'
        ae({patch: 'ORPHAN_HAIR_PATCH'}, self.guard({patch: (), 'Faithful Faces': ()}))
        for base in ('Vanilla hair remake', 'Vanilla hair remake SMP'):
            ae({}, self.guard({patch: (), base: ()}), base)
        at(sort._OBSOLETE_TEX.search("Iconic's Real Hay (Legecy)") is not None)

class LuxHdrGate(FakeMO2, unittest.TestCase):

    def test_lux_hdr_plugin_follows_the_measured_display(self):
        import modops
        md(self.mp('Lux'))
        for p in ('Lux.esp', 'Lux - HDR.esp'):
            put(self.mp('Lux') / p, b'TES4' + bytes(20))
        self.catalog((ents := [self.entry('Lux', plugins=['Lux.esp', 'Lux - HDR.esp'])]))
        md(self.ctx.profile_dir)
        rows = lambda: rtxt(self.pf('plugins.txt')).splitlines()
        for hdr, want in _jl('[[false,"Lux - HDR.esp"],[true,"*Lux - HDR.esp"],[null,"*Lux - HDR.esp"]]'):
            wjson(self.pf('modops-hardware-report.json'), {'display': {'hdr_active': hdr}} if hdr is not None else {})
            modops.write_profile(self.ctx, ents)
            ain(want, rows(), hdr)
            ain('*Lux.esp', rows())

class PotatoStrippers(unittest.TestCase):

    def test_quality_strippers_and_lighting_conflicts_are_blocked(self):
        for s in _jl('["Remove Landscape Vertex Color","Remove Clouds","Remove Dust Fog Smoke Mist Glow","Remove Small Rocks","Remove Blurry Snowflakes","Remo'
            've All Ugly Dead Shrubs and Thickets","Skyrim Performance - More FPS","Interior Floating Fog Remover","Ugly Wind-and-Snow Effect Remover'
            '","Pebbles and Underwater Grass Remover","Faster HDT-SMP - Ultra Performance Config","Skyrim is Luminous - SkyPatcher","DALC Fix KreatE '
            'Preset","Interior DALC Fix"]'):
            at(hit(s), s)
        for s in _jl('["Remove Ugly Torch Glow Special Edition 1.0","Faster HDT-SMP","Clouds Remastered","Lux","DALC","How to Remove Clouds","Interior Lightin'
            'g Fix"]'):
            af(hit(s), s)
        at(27 == len((ids := {i: r for i,
            r in CFG['blocked_modids'].items() if r.startswith(_jt('["QUALITY_FIRST_","LIGHTING_CONFLICT","REDUNDANT_INI","OBSOLETE_PRE_PBR","SUPERSEDED_AUDIO"]'))}))
            and {'64132', '5679', '112540', '89992', '2477', '151035', '83757', '144637', '1782', '21034', '23419', '23420'} <= set(ids))
        cat = {str(e.get('modid')) for e in _jl(rbytes(ROOT / 'config/modlist-catalog.json').decode('utf-8-sig'))['entries'] if e.get('enabled', True)}
        cur = {str(r.get('modid')) for r in src.load_global_sources()['curated_entries']}
        at(set() == set(ids) & (cat | cur) and (not {'26687', '30029', '11222'} & set(CFG['blocked_modids'])))
        slot = next((s for s in CFG['slots'] if s['slot_id'] == 'vanilla-hair-replacer'))
        ae(['salt-wind-45147'], next((c for c in slot['known_candidates'] if c['modid'] == 63979))['supersedes'])

class CharacterSeams(unittest.TestCase):

    def guard(self, mods, order=None):
        with tempfile.TemporaryDirectory() as d:
            for n, files in mods.items():
                for rel, size in files.items():
                    md((p := (Path(d, 'mods') / n / rel)).parent)
                    put(p, b'\x00' * size)
                md(Path(d, 'mods') / n)
            return sort.vfs_ui_map_guard(d, list(order or mods))

    def test_blocked_modids_and_chains_retire_legacy_skins(self):
        at((new := {'37485', '49327', '20517', '160357', '70691', '82271', '133392'}) <= set(CFG['blocked_modids'])
            and (not {'45147', '57701'} & set(CFG['blocked_modids'])))
        cat = _jl(rbytes(ROOT / 'config/modlist-catalog.json').decode('utf-8-sig'))['entries']
        ae(set(), new & {str(e.get('modid')) for e in cat if e.get('enabled', True)})
        chains = {c['id']: c for c in CFG['upgrade_chains']}
        live = [e['name'] for e in cat if e.get('enabled', True)]
        for i in _jl('["male-skin-zzjay-to-bnp","unp-vanilla-to-cbbe-3ba","vanilla-hair-efm-fix-to-vhr","helmet-toggle-smp-cfg-to-fsmp","skip-opening-to-ap"]'):
            ae([], [n for n in live if re.search(sub2(chains, i, 'legacy'), n, re.I)], i)
        chain = 'SUPERSEDED_BY_UPGRADE_CHAIN'
        for old, new_, want in (('Males Of Skyrim by zzjay', 'BnP Male Skin 4K', chain), _jt('["Males Of Skyrim by zzjay","BnP Male Skin 2.2 Fix",null]'),
            ('Vanilla Body with UNP Textures', 'CBBE 3BA', chain), ('Vanilla Hairs Fixes (EFM Compatibility)', 'Vanilla hair remake', chain),
            _jt('["Vanilla Hairs Fixes (EFM Compatibility)","Vanilla hair remake SMP - NPCs",null]'),
            ('Helmet Toggle 2 - SMP Hair Fix', 'Faster HDT-SMP', chain), ('Skip The Opening Video', 'Alternate Perspective', chain),
            _jt('["Skip The Opening Video","Alternate Perspective - Alternate Start",null]')):
            with self.subTest(old=old, new=new_):
                ae({old: want} if want else {}, self.guard({old: {}, new_: {}})[1])

    def test_orphan_hph_mods_retire_only_without_high_poly_head(self):
        meep = 'LDD - MEEP for HPH'
        waifu = 'Waifu Expression Redux (With High Poly Head Support)'
        _eq({meep: 'ORPHAN_HPH_MOD', waifu: 'ORPHAN_HPH_MOD'}, {}, {}, self.guard((mods := {meep: {'meshes/actors/character/character assets/eyes.nif': 1},
            waifu: {'meshes/actors/character/character assets/femalehead.tri': 1}, 'Argonian Textures for HPH': {'textures/a.dds': 1},
            'Vanilla Head': {'meshes/actors/character/character assets/femalehead.nif': 83000}}))[1],
            self.guard({**mods, 'High Poly Head': {'High Poly Head.esm': 1}})[1], self.guard({**mods,
            'HPH Meshes': {'meshes/actors/character/character assets/FemaleHead.nif': 300000}})[1])

    def test_skin_update_and_fix_move_above_their_base(self):
        names = _jl('["Modops - Output","BnP Female Skin 4K CBBE","BnP Male Skin 4K","Other Mod"]') + ['BnP Female Skin 2.1 Update',
            'BnP Male Skin 2.2 Fix']
        order, off, moves = self.guard({n: {'textures/a.dds': 1} for n in names}, names)
        ae(_jt('[{},["Modops - Output","BnP Female Skin 2.1 Update","BnP Female Skin 4K CBBE","BnP Male Skin 2.2 Fix","BnP Male Skin 4K","Other Mod"],[{'
            '"mod":"BnP Female Skin 2.1 Update","action":"above BnP Female Skin 4K CBBE"},{"mod":"BnP Male Skin 2.2 Fix","action":"above BnP Male Ski'
            'n 4K"}],[]]'), (off, order, moves, self.guard({n: {'textures/a.dds': 1} for n in names[4:] + names[:4]}, names[4:] + names[:4])[2]))

    def test_face_forward_repairs_post_facegen_clobbers_but_never_the_player(self):
        import modops_faceforward as ff
        ok = lambda: {'face': [(b'PNAM', b'skyrim.esm:000800')], 'templated': False}
        keys = (('skyrim.esm', '00000800'), ('skyrim.esm', '00000007'), ('skyrim.esm', '00000900'))

        class Model:
            owner = {'npc appearances merged.esp': 'EasyNPC Output'}
            records = {'immersive weapons.esp': {k: ok() for k in keys}}
            tables = type('T', (), {'exists': staticmethod(lambda p: True)})
            winner = lambda self, key: 'immersive weapons.esp'
            assess = lambda self, key: ('match' if key[1] == '00000900' else 'mismatch', None, None, Model.src, ok(), Model.geom, {'PNAM'})
        for src_, geom, want in (('npc appearances merged.esp', ('loose', 'EasyNPC Output'),
            [(keys[0], 'immersive weapons.esp', 'npc appearances merged.esp')]), ('immersive weapons.esp', ('loose', 'Mod'), []),
            ('skyrim.esm', ('game',), [])):
            Model.src, Model.geom = (src_, geom)
            with self.subTest(src=src_):
                ae(want, [r[:3] for r in ff.detect(Model())])

class KnownCtdDll(unittest.TestCase):

    def test_holistic_qa_flags_only_an_active_whereabouts_dll(self):
        import modops_audit as audit
        mod = 'Whereabouts NPC Tracker'
        for row, dll, bad in ((f'+{mod}', 'Whereabouts.dll', True), (f'-{mod}', 'Whereabouts.dll', False), (f'+{mod}', 'Other.dll', False)):
            with self.subTest(row=row, dll=dll), tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {'MODOPS_NO_MODEL_CONFIG': '1'}):
                (p := (Path(d, 'mods') / mod / 'SKSE/Plugins' / dll)).parent.mkdir(parents=True)
                put(p, b'MZ')
                (prof := Path(d, 'p')).mkdir()
                put(prof / 'modlist.txt', row + '\n')
                _eq(['KNOWN_CTD_DLL_WHEREABOUTS'] if bad else [], 'WARN' if bad else 'UNKNOWN',
                    (patches := sub2(audit.holistic_qa(SimpleNamespace(profile_dir=prof, mo2=Path(d), game=None)), 'dimensions', 'patches')).get('warnings',
                    []), patches['status'])

    def test_whereabouts_block_hits_no_other_enabled_entry(self):
        at((keys := {'whereabouts npc tracker', 'soulslyly/whereabouts'}) <= cfs(CFG['blocked_names']))
        only = src.blocked_fn({'blocked_names': keys})
        at(only(_jl('{"name":"Whereabouts NPC Tracker","modid":0}')) and only({'repo': 'Soulslyly/Whereabouts'}))
        cat = _jl(rbytes(ROOT / 'config/modlist-catalog.json').decode('utf-8-sig'))['entries']
        ae([], [e['name'] for e in cat if e.get('enabled', True) and only(e)])
        rows = src.load_global_sources()['curated_entries']
        ae([], [r['name'] for r in rows if only(r) and r.get('repo') != 'Soulslyly/Whereabouts'])

import json
import re
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parent))
from fixture import FakeMO2, ROOT
import modops_size as size
import modops_sources as src
SHA = 'cd' * 32
CFG = ROOT / 'config'
def rel(repo, tag='v1.2.0', name=None, digest='sha256:' + SHA):
    name = name or f"{repo.split('/')[1]}-1.2.zip"
    return {'tag_name': tag, 'assets': [{'name': name, 'digest': digest, 'browser_download_url': f'https://github.com/{repo}/releases/download/{tag}/{name}'}]}
class ShippedConfigs(unittest.TestCase):

    def test_tier_expansion_stages_every_500_up_to_10000(self):
        raw = (CFG / 'tier-expansion.json').read_bytes()
        doc = json.loads(raw)
        self.assertNotIn(b'\r', raw)
        self.assertEqual(list(range(2000, 10001, 500)), doc['staged_targets'])
        self.assertEqual(([1000, 1500], 500, 800000, 244, 3800, 90.0, 6), (doc['verified_tiers'], doc['max_tier_step'], doc['max_ref_handles'], doc['max_full_plugins'], doc['max_light_plugins'], doc['esl_bias_min_pct'], len(doc['required_live_gates'])))
        self.assertEqual(1500, size.VERIFIED_MAX)

    def test_global_sources_clean_pinned_kinds_and_no_catalogue_duplicates(self):
        raw = (CFG / 'global-sources.json').read_bytes()
        self.assertNotIn(b'\r', raw)
        doc = src.load_global_sources()
        pats = [re.compile(p, re.I) for p in doc['non_mod_exclude_patterns']]
        cat = [e for e in json.loads((CFG / 'modlist-catalog.json').read_text(encoding='utf-8-sig'))['entries'] if isinstance(e, dict)]
        taken = {str(e['repo']).casefold() for e in cat if e.get('repo')} | {m['repo'].casefold() for m in src.load_direct_mirrors()}
        names = {src._nk(e.get('name')) for e in cat}
        rows = doc['curated_entries']
        self.assertGreaterEqual(len(rows), 25)
        self.assertEqual(len(rows), len({r['repo'].casefold() for r in rows}))
        for r in rows:
            self.assertEqual(('github', 'github'), (r['kind'], r['platform']), r)
            self.assertTrue(src._valid_gh_repo(r['repo']) and src._rx(r.get('asset_regex')) is not None, r)
            self.assertNotIn(r['repo'].casefold(), taken, r)
            self.assertNotIn(src._nk(r['name']), names, r)
            self.assertFalse(any((p.search(f"{r['name']} {r['repo']}") for p in pats)), r)
            self.assertNotIn('nexusmods', json.dumps(r).casefold())
        self.assertTrue(all((re.fullmatch('[A-Za-z0-9-]{1,39}', a) for a in doc['trusted_github_authors'])))
        by = {r['name']: r for r in rows}
        self.assertEqual((['SmoothCam.esl'], True), (by['SmoothCam']['plugins'], by['SmoothCam']['plugins_verified']))
        self.assertEqual(([], True), (by['Wash That Blood Off 2']['plugins'], by['Wash That Blood Off 2']['plugins_verified']))
        self.assertIn('plugins_unscanned', doc['plugins_note'])
        for bad in ('SexLab Utility', 'OStim Addon', 'Starfield Tweaks', 'SkyrimVR Fix', 'F4SE plugin'): self.assertTrue(any((p.search(bad) for p in pats)), bad)

    def test_direct_mirrors_all_match_catalogue_and_stay_off_nexus(self):
        raw = (CFG / 'direct-mirrors.json').read_bytes()
        self.assertNotIn(b'\r', raw)
        mirrors = src.load_direct_mirrors()
        self.assertEqual(len(json.loads(raw)['mirrors']), len(mirrors))
        cat = [e for e in json.loads((CFG / 'modlist-catalog.json').read_text(encoding='utf-8-sig'))['entries'] if isinstance(e, dict)]
        for m in mirrors:
            self.assertNotIn('nexusmods', json.dumps(m).casefold())
            self.assertTrue(any((src._mirror_for(e, [m]) for e in cat)), m)
class PreferredSource(unittest.TestCase):
    def rps(self, entry, **kw): return src.resolve_preferred_source(entry, mirrors=kw.pop('mirrors', []), **kw)

    def test_github_latest_release_pinned_and_uppercase_digest(self):
        got = self.rps({'name': 'R', 'kind': 'github', 'repo': 'o/r'}, github_fn=lambda r: rel(r, digest='sha256:' + SHA.upper()))
        self.assertEqual(('github', 'v1.2.0', SHA), (got['kind'], got['tag'], got['sha256']))
        self.assertTrue(src._pin_ok(got))
        bad_rx = self.rps({'name': 'R', 'kind': 'github', 'repo': 'o/r', 'asset_regex': '(['}, github_fn=self.fail)
        self.assertEqual('BAD_ASSET_REGEX', bad_rx['reason'])
        trav = self.rps({'name': 'R', 'kind': 'github', 'repo': 'o/r'}, github_fn=lambda r: rel(r, name='..\\x.zip'))
        self.assertEqual('nexus_fallback', trav['source_policy'])
        self.assertEqual('nexus_fallback', self.rps({'name': 'R', 'kind': 'github', 'repo': 'o/../r'}, github_fn=self.fail)['source_policy'])

    def test_huggingface_needs_immutable_commit_and_safe_path(self):
        info = lambda rf, sha='a' * 40: lambda u: {'sha': sha, 'siblings': [{'rfilename': rf, 'lfs': {'oid': SHA}}]}
        ok = self.rps({'name': 'H', 'kind': 'huggingface', 'repo': 'org/model'}, http_json=info('pkg/Mod-1.0.zip'))
        self.assertEqual(('direct', 'huggingface', SHA), (ok['kind'], ok['platform'], ok['sha256']))
        self.assertIn('/resolve/' + 'a' * 40 + '/pkg/Mod-1.0.zip', ok['url'])
        for bad in (info('../evil.zip'), info('/abs.zip'), info('Mod.zip', sha='main'), lambda u: ['not', 'a', 'dict']): self.assertEqual('nexus_fallback', self.rps({'name': 'H', 'kind': 'huggingface', 'repo': 'org/model'}, http_json=bad)['source_policy'])

    def test_forge_and_global_direct_pins(self):
        for kind, url in (('gitlab', 'https://gitlab.com/g/p/-/releases/v1/downloads/Mod.zip'), ('codeberg', 'https://codeberg.org/o/p/releases/download/v1/Mod.7z'), ('direct', 'https://www.moddb.com/downloads/mirror/1/Mod.zip'), ('direct', 'https://downloads.sourceforge.net/project/p/Mod.7z')):
            got = self.rps({'name': 'F', 'kind': kind, 'url': url, 'sha256': SHA.upper(), 'tag': '1.0'}, github_fn=self.fail)
            self.assertEqual(('non_nexus_preferred', 'direct', SHA), (got['source_policy'], got['kind'], got['sha256']), url)
            self.assertTrue(src._pin_ok(got), url)
        wrong_host = self.rps({'name': 'F', 'kind': 'gitlab', 'url': 'https://codeberg.org/o/p/Mod.zip', 'sha256': SHA}, github_fn=self.fail)
        unpinned = self.rps({'name': 'F', 'kind': 'codeberg', 'repo': 'o/p', 'url': 'https://codeberg.org/o/p/Mod.zip'}, github_fn=self.fail)
        self.assertEqual([('nexus_fallback', 'UNPINNED_DIRECT_MIRROR')] * 2, [(g['source_policy'], g['reason']) for g in (wrong_host, unpinned)])
        mir = [{'name': 'M', 'modid': 7, 'kind': 'codeberg', 'url': 'https://codeberg.org/o/m/Mod.7z', 'sha256': SHA, 'tag': '2.0'}]
        got = self.rps({'name': 'M', 'kind': 'nexus', 'modid': 7, 'fileid': 70}, mirrors=mir, github_fn=self.fail)
        self.assertEqual(('direct', 'codeberg', 7, 70), (got['kind'], got['platform'], got['modid'], got['fileid']))
        trav = self.rps({'name': 'F', 'kind': 'direct', 'url': 'https://gitlab.com/g/p/x.zip', 'sha256': SHA, 'archive': '../x.zip'}, github_fn=lambda r: {})
        self.assertEqual('nexus_fallback', trav['source_policy'])

    def test_prefer_fresh_asks_upstream_and_only_release_urls_pin(self):
        pinned = {'name': 'R', 'kind': 'github', 'repo': 'o/r', 'tag': 'v1.0.0', 'sha256': SHA, 'url': 'https://github.com/o/r/releases/download/v1.0.0/r-1.0.zip'}
        self.assertEqual('v1.0.0', self.rps(pinned, github_fn=self.fail)['tag'])
        self.assertEqual('v1.2.0', self.rps(pinned, github_fn=lambda r: rel(r), prefer_fresh=True)['tag'])
        for url in ('https://github.com/o/r/archive/refs/heads/main.zip', 'https://codeload.github.com/o/r/zip/main', 'https://raw.githubusercontent.com/o/r/main/r.zip'):
            got = self.rps({**pinned, 'url': url}, github_fn=lambda r: {})
            self.assertEqual(('nexus_fallback', 'NO_SINGLE_RELEASE_ARCHIVE'), (got['source_policy'], got['reason']), url)

    def test_huggingface_regex_checked_first_and_json_accept(self):
        import modops
        bad = self.rps({'name': 'H', 'kind': 'huggingface', 'repo': 'org/m', 'asset_regex': '(['}, http_json=self.fail)
        self.assertEqual('BAD_ASSET_REGEX', bad['reason'])
        with mock.patch.object(modops, 'request_json', return_value={}) as rj: src._hf_latest('org/m')
        self.assertEqual(({'Accept': 'application/json'}, ('huggingface.co',)), (rj.call_args.kwargs['headers'], rj.call_args.kwargs['hosts']))

    def test_nexus_urls_and_unpinned_sources_never_auto(self):
        nexus = {'name': 'N', 'kind': 'direct', 'url': 'https://www.nexusmods.com/skyrimspecialedition/mods/1', 'sha256': SHA}
        self.assertEqual('nexus_fallback', self.rps(nexus, github_fn=self.fail)['source_policy'])
        self.assertEqual('nexus_fallback', self.rps({'name': 'U', 'kind': 'direct', 'url': 'https://gitlab.com/x.zip'}, github_fn=self.fail)['source_policy'])
        self.assertFalse(src._pin_ok({'tag': '1', 'archive': 'a.zip', 'url': 'https://www.nexusmods.com/a.zip', 'sha256': SHA, 'kind': 'direct'}))
        self.assertFalse(src._pin_ok({'tag': '1', 'archive': 'C:a.zip', 'url': 'https://gitlab.com/a.zip', 'sha256': SHA, 'kind': 'direct'}))
class GlobalFirstCurate(FakeMO2, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.ctx.profile_dir.mkdir(parents=True)
        self.catalog([self.entry('BaseMod', modid=10, fileid=100), self.entry('Existing Thing', kind='github', repo='auth/ExistingThing')])
        self.slots = self.base / 'slots.json'
        self.slots.write_text(json.dumps({'schema': 'modops.renewal-slots.v1', 'slots': [], 'exclude_patterns': [], 'tier_expansion_categories': [{'nexus_category': 'Alpha', 'category': 'Core', 'quota': 1}]}), encoding='utf-8')
        self.gsrc = self.base / 'global.json'
        self.write_global(['auth/CuratedOne', 'auth/CuratedTwo'], authors=['auth'])
        self.nexus, self.gh, self.listed = ([], [], [])
    def write_global(self, repos, authors=()): self.gsrc.write_text(json.dumps({'schema': 'modops.global-sources.v1', 'non_mod_exclude_patterns': ['\\bsexlab\\b', '\\bstarfield\\b'], 'trusted_github_authors': list(authors), 'curated_entries': [{'name': r.split('/')[1], 'kind': 'github', 'platform': 'github', 'repo': r, 'category': 'Core', 'plugins': []} for r in repos]}), encoding='utf-8')
    def query(self, q, _v=None):
        self.nexus.append(q)
        return {'mods': {'nodes': [{'modId': 5000 + i, 'name': f'Nx {i}', 'summary': 'SE', 'version': '1.0'} for i in range(4)]}}
    def github(self, repo):
        self.gh.append(repo)
        return {} if repo.endswith('NoRelease') else rel(repo)
    def authors(self, author):
        self.listed.append(author)
        mk = lambda n, **kw: {'full_name': f'{author}/{n}', 'description': kw.pop('d', 'Skyrim SE SKSE plugin'), **kw}
        return [mk('CuratedOne'), mk('ExistingThing'), mk('Spell-Perk-Item-Distributor'), mk('Bad Name'), mk('FoundA'), mk('ForkMod', fork=True), mk('OldMod', archived=True), mk('Lewd', d='SexLab addon'), mk('SFTweaks', d='Starfield fix'), {'full_name': 'other/Stolen', 'description': 'x'}, 'junk', mk('NoRelease'), mk('FoundB')]
    def run_curate(self, tier=2000, **kw):
        args = {'target_count': 3, 'max_calls': 40, 'query_fn': self.query, 'files_fn': lambda m: [], 'contents_fn': lambda m, f: [], 'slots_path': self.slots, 'github_fn': self.github, 'global_sources_path': self.gsrc, 'author_repos_fn': self.authors, **kw}
        return src.curate_tier_batch(self.ctx, tier, **args)

    def test_global_first_fills_target_with_zero_nexus_calls(self):
        rep = self.run_curate(target_count=2)
        self.assertEqual(([], ['CuratedOne', 'CuratedTwo'], []), (self.nexus, [e['name'] for e in rep['entries']], self.listed))
        self.assertEqual({'global_auto_direct': 2, 'nexus_mirror_auto_direct': 0, 'nexus_fallback_click': 0}, rep['source_breakdown'])
        self.assertTrue(all((e['auto_download'] and e['sha256'] == SHA and (e['kind'] == 'github') for e in rep['entries'])))

    def test_trusted_author_discovery_is_filtered_and_cached(self):
        cache = self.base / 'cur.cache.json'
        first = self.run_curate(target_count=3, cache_path=cache)
        self.assertEqual(['CuratedOne', 'CuratedTwo', 'FoundA'], [e['name'] for e in first['entries']])
        self.assertEqual((['auth'], [], ['auth/CuratedOne', 'auth/CuratedTwo', 'auth/FoundA']), (self.listed, self.nexus, self.gh))
        gm = json.loads(cache.read_text(encoding='utf-8'))['global_mods']
        self.assertEqual(['auth/CuratedOne', 'auth/ExistingThing', 'auth/Spell-Perk-Item-Distributor', 'auth/FoundA', 'auth/NoRelease', 'auth/FoundB'], gm['author:auth' + time.strftime(':%G-%V')])
        self.gh.clear()
        again = self.run_curate(target_count=3, cache_path=cache)
        self.assertEqual((0, [], ['auth']), (again['api_calls'], self.gh, self.listed))
        self.assertEqual([e['name'] for e in first['entries']], [e['name'] for e in again['entries']])
        more = self.run_curate(target_count=4, cache_path=cache)
        self.assertEqual((['FoundB'], ['auth/NoRelease', 'auth/FoundB']), ([e['name'] for e in more['entries']][3:], self.gh))
        self.gh.clear()
        self.assertEqual((4, 0, []), (lambda r: (r['count'], r['api_calls'], self.gh))(self.run_curate(target_count=4, cache_path=cache)))

    def test_poisoned_global_cache_pin_is_resolved_again(self):
        cache = self.base / 'cur.cache.json'
        evil = {**src.resolve_preferred_source({'name': 'x', 'kind': 'github', 'repo': 'evil/x'}, mirrors=[], github_fn=lambda r: rel(r))}
        cache.write_text(json.dumps({'schema': src.CURATE_CACHE, 'mods': {}, 'offsets': {}, 'exhausted': [], 'global_mods': {'repo:auth/curatedone': evil, 'repo:auth/curatedtwo': {'url': 'https://www.nexusmods.com/x'}}}), encoding='utf-8')
        rep = self.run_curate(target_count=2, cache_path=cache)
        self.assertEqual(['auth/CuratedOne', 'auth/CuratedTwo'], [e['repo'] for e in rep['entries']])
        self.assertEqual(['auth/CuratedOne', 'auth/CuratedTwo'], self.gh)

    def test_global_plugins_collide_budget_and_unscanned(self):
        rows = [{'name': n, 'kind': 'github', 'platform': 'github', 'repo': f'auth/{n}', 'category': 'Core', 'plugins': p, **kw} for n, p, kw in (('Dup', ['BaseMod.esp'], {}), ('FullA', ['A.esp'], {'plugins_verified': True}), ('FullB', ['B.esp'], {}), ('Lite', ['L.esl'], {}), ('Dll', [], {}))]
        self.gsrc.write_text(json.dumps({'schema': 'modops.global-sources.v1', 'curated_entries': rows}), encoding='utf-8')
        self.catalog([self.entry('BaseMod', modid=10, fileid=100, plugins=['BaseMod.esp'])])
        rep = self.run_curate(target_count=10, discover=False)
        got = {e['name']: e for e in rep['entries']}
        self.assertEqual(['FullA', 'Lite', 'Dll'], list(got))
        self.assertEqual((False, True, None), tuple((got[n]['light'] for n in got)))
        self.assertEqual([False, True, True], [got[n].get('plugins_unscanned', False) for n in got])
        seen = []
        rep = self.run_curate(target_count=10, discover=False, inspect_plugins_fn=lambda row, pref: seen.append(pref['repo']) or ['X.esl'] if row['name'] == 'Dll' else None)
        dll = {e['name']: e for e in rep['entries']}['Dll']
        self.assertEqual((['X.esl'], True, None), (dll['plugins'], dll['light'], dll.get('plugins_unscanned')))
        self.assertIn('auth/Dll', seen)

    def test_transient_author_listing_error_is_retried(self):
        import modops
        cache = self.base / 'cur.cache.json'
        with mock.patch.object(modops, 'request_json', side_effect=modops.ModopsError('403')):
            self.assertIsNone(src._gh_author_repos('auth'))
            self.run_curate(target_count=3, cache_path=cache, author_repos_fn=None)
        self.assertNotIn('author:auth' + time.strftime(':%G-%V'), json.loads(cache.read_text(encoding='utf-8'))['global_mods'])
        self.run_curate(target_count=3, cache_path=cache)
        self.assertEqual(['auth'], self.listed)
        self.assertIn('author:auth' + time.strftime(':%G-%V'), json.loads(cache.read_text(encoding='utf-8'))['global_mods'])

    def test_any_500_tier_up_to_size_max(self):
        for tier in (2000, 3500, 10000): self.assertEqual(tier, self.run_curate(tier=tier, target_count=1)['target_tier'])
        for tier in (1500, 2250, 10500, '3000', True):
            with self.assertRaisesRegex(ValueError, 'target_tier'): self.run_curate(tier=tier)
        self.assertEqual([], self.nexus)
    def test_locally_cached_nexus_archive_ranks_before_click_candidates(self):
        self.write_global([])
        dl = Path(self.ctx.downloads)
        (dl / 'Nx3.7z').write_bytes(b'7z')
        (dl / 'Nx3.7z.meta').write_text('modID=5003\nfileID=50030\n', encoding='utf-8')
        rep = self.run_curate(target_count=1, files_fn=lambda m: [{'fileId': m * 10, 'name': f'Nx{m}.7z', 'category': 'MAIN', 'version': '1.0'}])
        self.assertEqual([(5003, 'Nx3.7z')], [(e['modid'], e['archive']) for e in rep['entries']])
        self.assertEqual(0, rep['click_count'])

    def test_deficit_over_unit_runs_more_waves_until_tier_is_full(self):
        self.catalog([self.entry(f'Old{i}', modid=100 + i, fileid=1, tier=1000) for i in range(3100)] + [self.entry(f'Retired{i}', modid=9000 + i, fileid=1, tier=4000, enabled=False) for i in range(900)])
        seen = []
        def fake_batch(ctx, tier, *, target_count, output_path, click_output, **_kw):
            n = min(target_count, 300)  # a short pool: each wave yields at most 300
            seen.append((tier, target_count, n))
            doc = json.loads(Path(ctx.catalogue).read_text(encoding='utf-8'))
            base = len(doc['entries'])
            doc['entries'] += [self.entry(f'New{base + i}', modid=20000 + base + i, fileid=1, tier=tier) for i in range(n)]
            Path(ctx.catalogue).write_text(json.dumps(doc), encoding='utf-8')
            Path(output_path).write_text('{}', encoding='utf-8')
            src.write_click_list_html(click_output, 'w', [])
            return {'count': n, 'auto_direct': n, 'click_count': 0, 'grow_ok': True, 'grow_error': None, 'api_calls': 0, 'call_budget': 'OK', 'source_breakdown': {'global_auto_direct': n}}
        with mock.patch.object(src, 'curate_tier_batch', fake_batch):
            rep = src.curate_to_tier(self.ctx, 4000, apply=True)
        self.assertEqual([(3500, 400, 300), (3500, 100, 100), (4000, 500, 300), (4000, 200, 200)], seen)
        self.assertEqual(({'1000': 3100, '3500': 400, '4000': 500}, 900, True), (size.counts(json.loads(self.ctx.catalogue.read_text(encoding='utf-8'))), rep['total_curated'], rep['applied']))
        self.assertTrue((self.ctx.mo2 / 'modops' / 'tier-4000-w2-batch.json').is_file())
        seen.clear()
        self.catalog([self.entry(f'Old{i}', modid=100 + i, fileid=1, tier=1000) for i in range(3100)])
        with mock.patch.object(src, 'curate_tier_batch', fake_batch):
            src.curate_to_tier(self.ctx, 4000, step_budget=500)
        self.assertEqual([(3500, 400, 300), (4000, 500, 300)], seen)  # an explicit step_budget keeps one wave a tier
class MirrorUpdates(unittest.TestCase):
    MIR = [{'name': 'Mirrored', 'modid': 5, 'kind': 'github', 'repo': 'o/mirrored'}]

    def test_newer_pinned_mirror_release_becomes_update_observation(self):
        e = {'name': 'Mirrored', 'kind': 'nexus', 'modid': 5, 'fileid': 50, 'version': '1.0.0'}
        obs = src.check_mirror_updates([e, {'name': 'Plain', 'kind': 'nexus', 'modid': 6, 'version': '1.0'}, {'name': 'Mirrored', 'kind': 'github', 'repo': 'o/mirrored', 'version': '0.1'}], mirrors=self.MIR, github_fn=lambda r: rel(r, tag='v1.2.0'))
        self.assertEqual(1, len(obs))
        o = obs[0]
        self.assertEqual(('github', '1.0.0', 'v1.2.0', 'v1.2.0', e), (o['source'], o['installed'], o['available'], o['tag'], o['entry']))
        self.assertEqual(('github', 'non_nexus_preferred', 5, 50, SHA), tuple((o['mirror'][k] for k in ('kind', 'source_policy', 'modid', 'fileid', 'sha256'))))

    def test_installed_mirror_pin_still_checks_upstream(self):
        url = 'https://github.com/o/mirrored/releases/download/v1.0.0/m.zip'
        e = {'name': 'Mirrored', 'kind': 'direct', 'modid': 5, 'version': 'v1.0.0', 'url': url, 'sha256': SHA, 'repo': 'o/mirrored'}
        obs = src.check_mirror_updates([e], mirrors=self.MIR, github_fn=lambda r: rel(r, tag='v1.3.0'))
        self.assertEqual([('github', 'v1.3.0')], [(o['source'], o['available']) for o in obs])
        info = lambda u: {'sha': 'b' * 40, 'siblings': [{'rfilename': 'Mod.zip', 'lfs': {'oid': SHA}}]}
        hf = {'name': 'H', 'kind': 'direct', 'platform': 'huggingface', 'repo': 'org/m', 'version': 'a' * 12, 'sha256': SHA, 'url': 'https://huggingface.co/org/m/resolve/' + 'a' * 40 + '/Mod.zip'}
        obs = src.check_mirror_updates([hf], mirrors=[], github_fn=self.fail, http_json=info)
        self.assertEqual([('direct', 'b' * 12)], [(o['source'], o['available']) for o in obs])
        self.assertEqual([], src.check_mirror_updates([{**hf, 'version': 'b' * 12}], mirrors=[], github_fn=self.fail, http_json=info))

    def test_never_downgrades_or_takes_unpinned(self):
        e = {'name': 'Mirrored', 'kind': 'nexus', 'modid': 5, 'version': '1.2.0'}
        for fn in (lambda r: rel(r, tag='v1.2.0'), lambda r: rel(r, tag='v1.1.9'), lambda r: rel(r, tag='v9.0', digest=''), lambda r: {}): self.assertEqual([], src.check_mirror_updates([e], mirrors=self.MIR, github_fn=fn))
        self.assertEqual([], src.check_mirror_updates([{**e, 'modid': 99}], mirrors=self.MIR, github_fn=self.fail))
class ScaleCeiling(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.prof = Path(self.tmp.name)
        self.ctx = SimpleNamespace(profile_dir=self.prof)
        self.cat = {'scale': {'size': 1000}, 'entries': []}
    def report(self, entries=1000, full=0, light=0, cat=None, **kw):
        row = [{'size': 1000, 'entries': entries, 'full': full, 'light': light, 'over': False}]
        with mock.patch.object(size, 'tier_budget_table', return_value=row): return size.scale_ceiling_report(self.ctx, cat or self.cat, **kw)
    def write(self, name, doc): (self.prof / name).write_text(json.dumps(doc), encoding='utf-8')

    def test_abundant_headroom_reaches_size_max_and_never_beyond(self):
        rep = self.report()
        self.assertEqual(('modops.scale-ceiling.v1', 1000, 1500, 1500, 3000, 'full_plugins'), tuple((rep[k] for k in ('schema', 'current_tier', 'next_tier', 'effective_verified_max', 'safe_auto_max_tier', 'binding_limit'))))
        self.assertEqual((244, 3800, None), (rep['full_headroom'], rep['light_headroom'], rep['ref_handles']))
        self.assertEqual(4, rep['steps_left']['full_plugins'])
        pol = self.prof / 'policy.json'
        pol.write_text(json.dumps({'esl_bias_min_pct': 100.0}), encoding='utf-8')
        self.assertEqual((10000, 'size_max'), (lambda r: (r['safe_auto_max_tier'], r['binding_limit']))(self.report(policy_path=pol)))
        small = self.report(cat={'scale': {'size': 1000, 'size_max': 3000}, 'entries': []}, policy_path=pol)
        self.assertEqual(3000, small['safe_auto_max_tier'])

    def test_tight_ref_handles(self):
        self.write('modops-refcount.json', {'spec_count': 700000})
        rep = self.report()
        self.assertEqual((700.0, 1142, 100000, 1000, 'ref_handles'), tuple((rep[k] for k in ('refs_per_mod', 'ref_handle_max_mods', 'ref_handles_headroom', 'safe_auto_max_tier', 'binding_limit'))))
        self.write('modops-refcount.json', {'spec_count': 300000})
        self.assertEqual(2500, self.report()['safe_auto_max_tier'])

    def test_tight_full_slots_and_compactable_relief(self):
        rep = self.report(full=240, light=100)
        self.assertEqual((4, 1000, 'full_plugins'), (rep['full_headroom'], rep['safe_auto_max_tier'], rep['binding_limit']))
        rep = self.report(full=240, light=100, compact_audit={'potential_slots_freed': 100})
        self.assertEqual((100, 2000, 'full_plugins'), (rep['compactable_full_slots_freed'], rep['safe_auto_max_tier'], rep['binding_limit']))
        over = self.report(full=300)
        self.assertEqual((1000, -1, 'full_plugins'), (over['safe_auto_max_tier'], over['steps_left']['full_plugins'], over['binding_limit']))
        self.assertEqual(-1, self.report(light=3900)['steps_left']['light_plugins'])
        heavy = self.report(entries=1000, full=200, light=0)
        self.assertEqual((0, 3800 // 50), (heavy['steps_left']['full_plugins'], heavy['steps_left']['light_plugins']))

    def test_tight_light_slots(self):
        rep = self.report(light=3500)
        self.assertEqual((300, 1000, 'light_plugins'), (rep['light_headroom'], rep['safe_auto_max_tier'], rep['binding_limit']))

    def test_ref_steps_from_the_larger_of_tier_and_entries(self):
        self.write('modops-size.json', {'schema': 'modops.size.v1', 'size': 1500})
        self.write('modops-refcount.json', {'spec_count': 300000})
        rep = self.report(cat={'scale': {'size': 1000}, 'entries': []})
        self.assertEqual((2, 2500), (rep['steps_left']['ref_handles'], rep['safe_auto_max_tier']))

    def test_hardware_cap_below_base_still_binds(self):
        self.write('modops-hardware-report.json', {'recommendations': {'recommended_max_tier': 500}})
        rep = self.report()
        self.assertEqual((500, 500, 'hardware'), (rep['hardware_recommended_max_tier'], rep['safe_auto_max_tier'], rep['binding_limit']))

    def test_live_capacity_wins_over_smaller_static_counts(self):
        self.write('modops-capacity.json', {'counts': {'full': 240, 'light': 10}, 'full': 244, 'light': 3800})
        rep = self.report(full=5)
        self.assertEqual((240, 10, 1000, 'full_plugins'), (rep['full'], rep['light'], rep['safe_auto_max_tier'], rep['binding_limit']))
        rep = self.report(full=5, live_capacity={'full': 1, 'light': 3700, 'ref_handles': 700000})
        self.assertEqual((5, 3700, 700000, 1000), (rep['full'], rep['light'], rep['ref_handles'], rep['safe_auto_max_tier']))

    def test_hardware_cap_and_profile_size(self):
        self.write('modops-size.json', {'schema': 'modops.size.v1', 'size': 1500})
        self.write('modops-hardware-report.json', {'recommendations': {'recommended_max_tier': 2000}})
        rep = self.report(cat={'scale': {'size': 1000}, 'entries': []})
        self.assertEqual((1500, 2000, 2000, 'hardware'), tuple((rep[k] for k in ('current_tier', 'next_tier', 'safe_auto_max_tier', 'binding_limit'))))

    def test_direct_mirror_keeps_asset_regex_and_repo_type_on_prefer_fresh(self):
        import modops_sources as src
        sha = 'a' * 64
        rev = 'b' * 40
        entry = {'name': 'HF Pack', 'kind': 'direct', 'platform': 'huggingface', 'modid': 77777, 'repo': 'old/repo', 'version': 'oldtag123456', 'url': f"https://huggingface.co/datasets/old/repo/resolve/{'0' * 40}/Pack-AE.7z", 'sha256': '1' * 64}
        mirrors = [{'modid': 77777, 'kind': 'huggingface', 'repo': 'new/repo', 'repo_type': 'datasets', 'asset_regex': 'Pack-AE\\.7z'}]
        seen = []
        def fake_hf(url, **_kw):
            seen.append(url)
            return {'sha': rev, 'siblings': [{'rfilename': 'Pack-SE.7z', 'lfs': {'oid': sha}}, {'rfilename': 'Pack-AE.7z', 'lfs': {'oid': sha}}]}
        ups = src.check_mirror_updates([entry], mirrors=mirrors, http_json=fake_hf)
        self.assertEqual(1, len(ups))
        self.assertIn('/api/datasets/new/repo', seen[0])
        self.assertEqual(('direct', rev[:12], 'Pack-AE.7z'), (ups[0]['source'], ups[0]['available'], ups[0]['mirror']['archive']))

    def test_global_first_entries_include_grow_plan_file_fields(self):
        import modops, modops_sources as src
        sha = 'c' * 64
        gcfg = self.prof / 'global.json'
        gcfg.write_text(json.dumps({'schema': 'modops.global-sources.v1', 'curated_entries': [{'name': 'Global Tool', 'kind': 'github', 'platform': 'github', 'repo': 'author/tool', 'category': '1 Fixes, engine and SKSE frameworks', 'plugins': [], 'plugins_verified': True}]}), encoding='utf-8')
        rel = {'tag_name': 'v2.0.0', 'assets': [{'name': 'Tool-2.0.7z', 'browser_download_url': 'https://github.com/author/tool/releases/download/v2.0.0/Tool-2.0.7z', 'digest': f'sha256:{sha}'}]}
        cat = {'scale': {'size': 1000, 'size_unit': 500, 'size_min': 1000, 'size_max': 10000}, 'entries': []}
        (self.prof / 'cat.json').write_text(json.dumps(cat), encoding='utf-8')
        (self.prof / 'rules.json').write_text('{}', encoding='utf-8')
        ctx = SimpleNamespace(catalogue=self.prof / 'cat.json', profile_dir=self.prof, mo2=self.prof, game=None, rules={}, downloads=self.prof)
        rep = src.curate_tier_batch(ctx, 2000, target_count=1, max_calls=5, global_first=True, global_sources_path=gcfg, github_fn=lambda _r: rel, query_fn=lambda *a, **kw: {})
        self.assertTrue(rep['grow_ok'], rep.get('grow_error'))
        row = rep['entries'][0]
        self.assertEqual(('Tool-2.0.7z', 'v2.0.0'), (row['file_name'], row['file_version']))
if __name__ == '__main__': unittest.main()

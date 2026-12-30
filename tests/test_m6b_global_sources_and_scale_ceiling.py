import json
import re
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from fixture import FakeMO2, ROOT, pn, po, put, rbytes, rjson, wjson, md, ae, at, af, ain
import modops_size as size
import modops_sources as src
from modops_shared import gv, mk, plk, sub2
_jl = json.loads

def _jt(s):
    return tuple(_jl(s))

def _eq(*a):
    ae(a[:(n := (len(a) // 2))], a[n:])
SHA = 'cd' * 32
CFG = ROOT / 'config'

def rel(repo, tag='v1.2.0', name=None, digest='sha256:' + SHA):
    name = name or f"{repo.split('/')[1]}-1.2.zip"
    return {'tag_name': tag,
        'assets': [{'name': name, 'digest': digest, 'browser_download_url': f'https://github.com/{repo}/releases/download/{tag}/{name}'}]}

class ShippedConfigs(unittest.TestCase):

    def test_tier_expansion_stages_every_500_up_to_5000(self):
        doc = _jl((raw := rbytes(CFG / 'tier-expansion.json')))
        af(b'\r' in raw)
        ae((list(range(2000, 10001, 500)), [1000, 1500], 500, 800000, 244, 3800, 90.0, 6, 1500),
            (*gv(doc, 'staged_targets verified_tiers max_tier_step max_ref_handles max_full_plugins max_light_plugins esl_bias_min_pct'),
            len(doc['required_live_gates']), size.VERIFIED_MAX))

    def test_global_sources_clean_pinned_kinds_and_no_catalogue_duplicates(self):
        af(b'\r' in rbytes(CFG / 'global-sources.json'))
        doc = src.load_global_sources()
        pats = [re.compile(p, re.I) for p in doc['non_mod_exclude_patterns']]
        cat = [e for e in _jl((CFG / 'modlist-catalog.json').read_text(encoding='utf-8-sig'))['entries'] if isinstance(e, dict)]
        taken = {m['repo'].casefold() for m in src.load_direct_mirrors()}
        at(len((rows := doc['curated_entries'])) >= 25 and len(rows) == len({r['repo'].casefold() for r in rows}))
        for r in rows:
            ae(('github', 'github'), gv(r, 'kind platform'), r)
            at(src._valid_gh_repo(r['repo']) and src._rx(r.get('asset_regex')) is not None, r)
            af(r['repo'].casefold() in taken, r)
            af(any((p.search(f"{r['name']} {r['repo']}") for p in pats)), r)
            af('nexusmods' in json.dumps(r).casefold())
        at(all((re.fullmatch('[A-Za-z0-9-]{1,39}', a) for a in doc['trusted_github_authors'])))
        ae(_jt('[["SmoothCam.esl"],true,[],true]'), (sub2((by := {r['name']: r for r in rows}), 'SmoothCam', 'plugins'),
            sub2(by, 'SmoothCam', 'plugins_verified'), *gv(by['Wash That Blood Off 2'], 'plugins plugins_verified')))
        ain('plugins_unscanned', doc['plugins_note'])
        for bad in _jl('["SexLab Utility","OStim Addon","Starfield Tweaks","SkyrimVR Fix","F4SE plugin"]'):
            at(any((p.search(bad) for p in pats)), bad)

    def test_direct_mirrors_all_match_catalogue_and_stay_off_nexus(self):
        af(b'\r' in (raw := rbytes(CFG / 'direct-mirrors.json')))
        mirrors = src.load_direct_mirrors()
        ae(len(_jl(raw)['mirrors']), len(mirrors))
        cat = [e for e in _jl((CFG / 'modlist-catalog.json').read_text(encoding='utf-8-sig'))['entries'] if isinstance(e, dict)]
        for m in mirrors:
            af('nexusmods' in json.dumps(m).casefold())
            at(any((src._mirror_for(e, [m]) for e in cat)), m)

class PreferredSource(unittest.TestCase):

    def rps(self, entry, **kw):
        return src.resolve_preferred_source(entry, mirrors=kw.pop('mirrors', []), **kw)

    def test_github_latest_release_pinned_and_uppercase_digest(self):
        at(('github', 'v1.2.0', SHA) == ((got := self.rps(_jl('{"name":"R","kind":"github","repo":"o/r"}'),
            github_fn=lambda r: rel(r, digest='sha256:' + SHA.upper())))['kind'], *gv(got, 'tag sha256')) and src._pin_ok(got))
        _eq('BAD_ASSET_REGEX', 'nexus_fallback', 'nexus_fallback', self.rps(_jl('{"name":"R","kind":"github","repo":"o/r","asset_regex":"(["}'),
            github_fn=self.fail)['reason'], self.rps(_jl('{"name":"R","kind":"github","repo":"o/r"}'),
            github_fn=lambda r: rel(r, name='..\\x.zip'))['source_policy'], self.rps(_jl('{"name":"R","kind":"github","repo":"o/../r"}'),
            github_fn=self.fail)['source_policy'])

    def test_forge_and_global_direct_pins(self):
        _t0 = self.rps
        for kind, url in _jl('[["gitlab","https://gitlab.com/g/p/-/releases/v1/downloads/Mod.zip"],["codeberg","https://codeberg.org/o/p/releases/download/v1/Mod.7z"]'
            ',["direct","https://www.moddb.com/downloads/mirror/1/Mod.zip"],["direct","https://downloads.sourceforge.net/project/p/Mod.7z"]]'):
            got = _t0(mk('name kind url sha256 tag', 'F', kind, url, SHA.upper(), '1.0'), github_fn=self.fail)
            ae(('non_nexus_preferred', 'direct', SHA), gv(got, 'source_policy kind sha256'), url)
            at(src._pin_ok(got), url)
        wrong_host = _t0(mk('name kind url sha256', 'F', 'gitlab', 'https://codeberg.org/o/p/Mod.zip', SHA), github_fn=self.fail)
        unpinned = _t0(_jl('{"name":"F","kind":"codeberg","repo":"o/p","url":"https://codeberg.org/o/p/Mod.zip"}'), github_fn=self.fail)
        ae([('nexus_fallback', 'UNPINNED_DIRECT_MIRROR')] * 2, [gv(g, 'source_policy reason') for g in (wrong_host, unpinned)])
        got = _t0(_jl('{"name":"M","kind":"nexus","modid":7,"fileid":70}'), mirrors=[mk('name modid kind url sha256 tag', 'M', 7, 'codeberg',
            'https://codeberg.org/o/m/Mod.7z', SHA, '2.0')], github_fn=self.fail)
        _eq(_jt('["direct","codeberg",7,70]'), 'nexus_fallback', gv(got, 'kind platform modid fileid'),
            _t0(mk('name kind url sha256 archive', 'F', 'direct', 'https://gitlab.com/g/p/x.zip', SHA, '../x.zip'),
            github_fn=lambda r: {})['source_policy'])

    def test_prefer_fresh_asks_upstream_and_only_release_urls_pin(self):
        _eq('v1.0.0', 'v1.2.0', self.rps((pinned := mk('name kind repo tag sha256 url', 'R', 'github', 'o/r', 'v1.0.0', SHA,
            'https://github.com/o/r/releases/download/v1.0.0/r-1.0.zip')), github_fn=self.fail)['tag'],
            self.rps(pinned, github_fn=lambda r: rel(r), prefer_fresh=True)['tag'])
        for url in _jl('["https://github.com/o/r/archive/refs/heads/main.zip","https://codeload.github.com/o/r/zip/main","https://raw.githubusercontent.com/o/r/'
            'main/r.zip"]'):
            ae(('nexus_fallback', 'NO_SINGLE_RELEASE_ARCHIVE'), ((got := self.rps({**pinned, 'url': url}, github_fn=lambda r: {}))['source_policy'],
                got['reason']), url)

    def test_nexus_urls_and_unpinned_sources_never_auto(self):
        _eq('nexus_fallback', 'nexus_fallback', self.rps(mk('name kind url sha256', 'N', 'direct', 'https://www.nexusmods.com/skyrimspecialedition/mods/1',
            SHA), github_fn=self.fail)['source_policy'], self.rps(_jl('{"name":"U","kind":"direct","url":"https://gitlab.com/x.zip"}'),
            github_fn=self.fail)['source_policy'])
        at(not src._pin_ok(mk('tag archive url sha256 kind', '1', 'a.zip', 'https://www.nexusmods.com/a.zip', SHA, 'direct'))
            and (not src._pin_ok(mk('tag archive url sha256 kind', '1', 'C:a.zip', 'https://gitlab.com/a.zip', SHA, 'direct'))))

class GlobalFirstCurate(FakeMO2, unittest.TestCase):

    def setUp(self):
        super().setUp()
        md(self.ctx.profile_dir)
        self.catalog([self.entry('BaseMod', modid=10, fileid=100), self.entry('Existing Thing', kind='github', repo='auth/ExistingThing')])
        self.slots = self.base / 'slots.json'
        wjson(self.slots,
            _jl('{"schema":"modops.renewal-slots.v1","slots":[],"exclude_patterns":[],"tier_expansion_categories":[{"nexus_category":"Alpha","category":"'
            'Core","quota":1}]}'))
        self.gsrc = self.base / 'global.json'
        self.write_global(['auth/CuratedOne', 'auth/CuratedTwo'], authors=['auth'])
        self.nexus, self.gh, self.listed = _jt('[[],[],[]]')

    def write_global(self, repos, authors=()):
        wjson(self.gsrc, mk('schema non_mod_exclude_patterns trusted_github_authors curated_entries', 'modops.global-sources.v1',
            ['\\bsexlab\\b', '\\bstarfield\\b'], list(authors), [mk('name kind platform repo category plugins', r.split('/')[1], 'github', 'github', r,
            'Core', []) for r in repos]))

    def query(self, q, _v=None):
        self.nexus.append(q)
        return {'mods': {'nodes': [mk('modId name summary version', 5000 + i, f'Nx {i}', 'SE', '1.0') for i in range(4)]}}

    def github(self, repo):
        self.gh.append(repo)
        return {} if repo.endswith('NoRelease') else rel(repo)

    def authors(self, author):
        self.listed.append(author)
        mk = lambda n, **kw: {'full_name': f'{author}/{n}', 'description': kw.pop('d', 'Skyrim SE SKSE plugin'), **kw}
        return [mk('CuratedOne'), mk('ExistingThing'), mk('Spell-Perk-Item-Distributor'), mk('Bad Name'), mk('FoundA'), mk('ForkMod', fork=True),
            mk('OldMod', archived=True), mk('Lewd', d='SexLab addon'), mk('SFTweaks', d='Starfield fix'),
            _jl('{"full_name":"other/Stolen","description":"x"}'), 'junk', mk('NoRelease'), mk('FoundB')]

    def run_curate(self, tier=2000, **kw):
        args = {'target_count': 3, 'max_calls': 40, 'query_fn': self.query, 'files_fn': lambda m: [], 'contents_fn': lambda m, f: [],
            'slots_path': self.slots, 'github_fn': self.github, 'global_sources_path': self.gsrc, 'author_repos_fn': self.authors, **kw}
        return src.curate_tier_batch(self.ctx, tier, **args)

    def test_global_first_fills_target_with_zero_nexus_calls(self):
        _eq(_jt('[[],["CuratedOne","CuratedTwo"],[]]'), _jl('{"global_auto_direct":2,"nexus_mirror_auto_direct":0,"nexus_fallback_click":0}'),
            (self.nexus, plk((rep := self.run_curate(target_count=2))['entries'], 'name'), self.listed), rep['source_breakdown'])
        at(all((e['auto_download'] and e['sha256'] == SHA and (e['kind'] == 'github') for e in rep['entries'])))

    def test_trusted_author_discovery_is_filtered_and_cached(self):
        first = self.run_curate(target_count=3, cache_path=(cache := (self.base / 'cur.cache.json')))
        _v0 = self.gh
        ae(_jt('[["CuratedOne","CuratedTwo","FoundA"],["auth"],[],["auth/CuratedOne","auth/CuratedTwo","auth/FoundA"]]'),
            (plk(first['entries'], 'name'), self.listed, self.nexus, _v0))
        gm = rjson(cache)['global_mods']
        ae(_jl('["auth/CuratedOne","auth/ExistingThing","auth/Spell-Perk-Item-Distributor","auth/FoundA","auth/NoRelease","auth/FoundB"]'),
            gm['author:auth' + time.strftime(':%G-%V')])
        _v0.clear()
        again = self.run_curate(target_count=3, cache_path=cache)
        _eq(_jt('[0,[],["auth"]]'), plk(first['entries'], 'name'), ['FoundB'], ['auth/NoRelease', 'auth/FoundB'],
            (again['api_calls'], list(_v0), self.listed), plk(again['entries'], 'name'),
            plk(self.run_curate(target_count=4, cache_path=cache)['entries'], 'name')[3:], _v0)
        _v0.clear()
        ae(_jt('[4,0,[]]'), (lambda r: (*gv(r, 'count api_calls'), _v0))(self.run_curate(target_count=4, cache_path=cache)))

    def test_poisoned_global_cache_pin_is_resolved_again(self):
        wjson((cache := (self.base / 'cur.cache.json')), mk('schema mods offsets exhausted global_mods', src.CURATE_CACHE, {}, {}, [],
            {'repo:auth/curatedone': {**src.resolve_preferred_source(_jl('{"name":"x","kind":"github","repo":"evil/x"}'), mirrors=[],
            github_fn=lambda r: rel(r))}, 'repo:auth/curatedtwo': {'url': 'https://www.nexusmods.com/x'}}))
        _eq(['auth/CuratedOne', 'auth/CuratedTwo'], ['auth/CuratedOne', 'auth/CuratedTwo'],
            plk(self.run_curate(target_count=2, cache_path=cache)['entries'], 'repo'), self.gh)

    def test_global_plugins_collide_budget_and_unscanned(self):
        wjson(self.gsrc, {'schema': 'modops.global-sources.v1', 'curated_entries': [{'name': n, 'kind': 'github', 'platform': 'github', 'repo': f'auth/{n}',
            'category': 'Core', 'plugins': p, **kw} for n, p, kw in (_jt('["Dup",["BaseMod.esp"],{}]'),
            _jt('["FullA",["A.esp"],{"plugins_verified":true}]'), _jt('["FullB",["B.esp"],{}]'), _jt('["Lite",["L.esl"],{}]'), _jt('["Dll",[],{}]'))]})
        self.catalog([self.entry('BaseMod', modid=10, fileid=100, plugins=['BaseMod.esp'])])
        rep = self.run_curate(target_count=10, discover=False)
        got = {e['name']: e for e in rep['entries']}
        _eq(_jl('["FullA","Lite","Dll"]'), _jt('[false,true,null]'), _jl('[false,true,true]'), list(got), tuple((sub2(got, n, 'light') for n in got)),
            [got[n].get('plugins_unscanned', False) for n in got])
        seen = []
        rep = self.run_curate(target_count=10, discover=False, inspect_plugins_fn=lambda row, pref: seen.append(pref['repo'])
            or ['X.esl'] if row['name'] == 'Dll' else None)
        at(_jt('[["X.esl"],true,null]') == ((dll := {e['name']: e for e in rep['entries']}['Dll'])['plugins'], dll['light'], dll.get('plugins_unscanned'))
            and 'auth/Dll' in seen)

    def test_transient_author_listing_error_is_retried(self):
        import modops
        cache = self.base / 'cur.cache.json'
        with po(modops, 'request_json', se=modops.ModopsError('403')):
            at(src._gh_author_repos('auth') is None)
            self.run_curate(target_count=3, cache_path=cache, author_repos_fn=None)
        af('author:auth' + time.strftime(':%G-%V') in rjson(cache)['global_mods'])
        self.run_curate(target_count=3, cache_path=cache)
        at(['auth'] == self.listed and 'author:auth' + time.strftime(':%G-%V') in rjson(cache)['global_mods'])

    def test_any_500_tier_up_to_size_max(self):
        for tier in _jl('[2000,3500,5000,8000,10000]'):
            ae(tier, self.run_curate(tier=tier, target_count=1)['target_tier'])
        for tier in _jl('[1500,2250,10500,"3000",true]'):
            with self.assertRaisesRegex(ValueError, 'target_tier'):
                self.run_curate(tier=tier)
        ae([], self.nexus)

    def test_locally_cached_nexus_archive_ranks_before_click_candidates(self):
        self.write_global([])
        put((dl := Path(self.ctx.downloads)) / 'Nx3.7z', b'7z')
        put(dl / 'Nx3.7z.meta', 'modID=5003\nfileID=50030\n')
        rep = self.run_curate(target_count=1, files_fn=lambda m: [mk('fileId name category version', m * 10, f'Nx{m}.7z', 'MAIN', '1.0')])
        _eq([(5003, 'Nx3.7z')], 0, [gv(e, 'modid archive') for e in rep['entries']], rep['click_count'])

    def test_deficit_over_unit_runs_more_waves_until_tier_is_full(self):
        self.catalog([self.entry(f'Old{i}', modid=100 + i, fileid=1, tier=1000) for i in range(3100)] + [self.entry(f'Retired{i}', modid=9000 + i, fileid=1,
            tier=4000, enabled=False) for i in range(900)])
        seen = []

        def fake_batch(ctx, tier, *, target_count, output_path, click_output, **_kw):
            n = min(target_count, 300)
            seen.append((tier, target_count, n))
            doc = rjson(Path(ctx.catalogue))
            base = len(doc['entries'])
            doc['entries'] += [self.entry(f'New{base + i}', modid=20000 + base + i, fileid=1, tier=tier) for i in range(n)]
            wjson(Path(ctx.catalogue), doc)
            put(Path(output_path), '{}')
            return mk('count auto_direct click_count click_rows grow_ok grow_error api_calls call_budget source_breakdown', n, n, 0, [], True, None, 0,
                'OK', {'global_auto_direct': n})
        with pn(src, 'curate_tier_batch', fake_batch):
            rep = src.curate_to_tier(self.ctx, 4000, apply=True)
        _eq([_jt('[3500,400,300]'), _jt('[3500,100,100]'), _jt('[4000,500,300]'), _jt('[4000,200,200]')],
            _jt('[{"1000":3100,"3500":400,"4000":500},900,true]'), seen, (size.counts(rjson(self.ctx.catalogue)), *gv(rep, 'total_curated applied')))
        at((self.ctx.mo2 / 'modops/tier-4000-w2-batch.json').is_file())
        seen.clear()
        self.catalog([self.entry(f'Old{i}', modid=100 + i, fileid=1, tier=1000) for i in range(3100)])
        with pn(src, 'curate_tier_batch', fake_batch):
            src.curate_to_tier(self.ctx, 4000, step_budget=500)
        ae([_jt('[3500,400,300]'), _jt('[4000,500,300]')], seen)

class MirrorUpdates(unittest.TestCase):
    MIR = _jl('[{"name":"Mirrored","modid":5,"kind":"github","repo":"o/mirrored"}]')

    def test_newer_pinned_mirror_release_becomes_update_observation(self):
        obs = src.check_mirror_updates([(e := _jl('{"name":"Mirrored","kind":"nexus","modid":5,"fileid":50,"version":"1.0.0"}')),
            _jl('{"name":"Plain","kind":"nexus","modid":6,"version":"1.0"}'),
            _jl('{"name":"Mirrored","kind":"github","repo":"o/mirrored","version":"0.1"}')], mirrors=self.MIR, github_fn=lambda r: rel(r, tag='v1.2.0'))
        ae(1, len(obs))
        o = obs[0]
        _eq(('github', '1.0.0', 'v1.2.0', 'v1.2.0', e), ('github', 'non_nexus_preferred', 5, 50, SHA), gv(o, 'source installed available tag entry'),
            tuple((sub2(o, 'mirror', k) for k in _jt('["kind","source_policy","modid","fileid","sha256"]'))))

    def test_installed_mirror_pin_still_checks_upstream(self):
        obs = src.check_mirror_updates([mk('name kind modid version url sha256 repo', 'Mirrored', 'direct', 5, 'v1.0.0',
            'https://github.com/o/mirrored/releases/download/v1.0.0/m.zip', SHA, 'o/mirrored')], mirrors=self.MIR, github_fn=lambda r: rel(r, tag='v1.3.0'))
        ae([('github', 'v1.3.0')], [gv(o, 'source available') for o in obs])

    def test_never_downgrades_or_takes_unpinned(self):
        e = _jl('{"name":"Mirrored","kind":"nexus","modid":5,"version":"1.2.0"}')
        for fn in (lambda r: rel(r, tag='v1.2.0'), lambda r: rel(r, tag='v1.1.9'), lambda r: rel(r, tag='v9.0', digest=''), lambda r: {}):
            ae([], src.check_mirror_updates([e], mirrors=self.MIR, github_fn=fn))
        ae([], src.check_mirror_updates([{**e, 'modid': 99}], mirrors=self.MIR, github_fn=self.fail))

class ScaleCeiling(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.prof = Path(self.tmp.name)
        self.ctx = SimpleNamespace(profile_dir=self.prof)
        self.cat = _jl('{"scale":{"size":1000},"entries":[]}')

    def report(self, entries=1000, full=0, light=0, cat=None, **kw):
        row = [mk('size entries full light over', 1000, entries, full, light, False)]
        with po(size, 'tier_budget_table', row):
            return size.scale_ceiling_report(self.ctx, cat or self.cat, **kw)

    def write(self, name, doc):
        wjson(self.prof / name, doc)

    def test_abundant_headroom_reaches_size_max_and_never_beyond(self):
        rep = self.report()
        _eq(_jt('["modops.scale-ceiling.v1",1000,1500,1500,3000,"full_plugins"]'), _jt('[244,3800,null]'), 4,
            tuple((rep[k] for k in _jt('["schema","current_tier","next_tier","effective_verified_max","safe_auto_max_tier","binding_limit"]'))),
            gv(rep, 'full_headroom light_headroom ref_handles'), sub2(rep, 'steps_left', 'full_plugins'))
        wjson((pol := (self.prof / 'policy.json')), {'esl_bias_min_pct': 100.0})
        _eq((10000, 'size_max'), 3000, (lambda r: gv(r, 'safe_auto_max_tier binding_limit'))(self.report(policy_path=pol)),
            self.report(cat=_jl('{"scale":{"size":1000,"size_max":3000},"entries":[]}'), policy_path=pol)['safe_auto_max_tier'])

    def test_tight_ref_handles(self):
        self.write('modops-refcount.json', {'spec_count': 700000})
        rep = self.report()
        ae(_jt('[700.0,1142,100000,1000,"ref_handles"]'),
            tuple((rep[k] for k in _jt('["refs_per_mod","ref_handle_max_mods","ref_handles_headroom","safe_auto_max_tier","binding_limit"]'))))
        self.write('modops-refcount.json', {'spec_count': 300000})
        ae(2500, self.report()['safe_auto_max_tier'])

    def test_tight_full_slots_and_compactable_relief(self):
        _t0 = self.report
        rep = _t0(full=240, light=100)
        ae(_jt('[4,1000,"full_plugins"]'), gv(rep, 'full_headroom safe_auto_max_tier binding_limit'))
        rep = _t0(full=240, light=100, compact_audit={'potential_slots_freed': 100})
        ae(_jt('[100,2000,"full_plugins"]'), gv(rep, 'compactable_full_slots_freed safe_auto_max_tier binding_limit'))
        _eq(_jt('[1000,-1,"full_plugins"]'), -1, ((over := _t0(full=300))['safe_auto_max_tier'], sub2(over, 'steps_left', 'full_plugins'),
            over['binding_limit']), sub2(_t0(light=3900), 'steps_left', 'light_plugins'))
        _eq(0, 3800 // 50, sub2((heavy := _t0(entries=1000, full=200, light=0)), 'steps_left', 'full_plugins'), sub2(heavy, 'steps_left', 'light_plugins'))

    def test_tight_light_slots(self):
        ae(_jt('[300,1000,"light_plugins"]'), ((rep := self.report(light=3500))['light_headroom'], *gv(rep, 'safe_auto_max_tier binding_limit')))

    def test_ref_steps_from_the_larger_of_tier_and_entries(self):
        self.write('modops-size.json', _jl('{"schema":"modops.size.v1","size":1500}'))
        self.write('modops-refcount.json', {'spec_count': 300000})
        _eq(2, 2500, sub2((rep := self.report(cat=_jl('{"scale":{"size":1000},"entries":[]}'))), 'steps_left', 'ref_handles'), rep['safe_auto_max_tier'])

    def test_hardware_cap_below_base_still_binds(self):
        self.write('modops-hardware-report.json', {'recommendations': {'recommended_max_tier': 500}})
        ae(_jt('[500,500,"hardware"]'), ((rep := self.report())['hardware_recommended_max_tier'], *gv(rep, 'safe_auto_max_tier binding_limit')))

    def test_live_capacity_wins_over_smaller_static_counts(self):
        self.write('modops-capacity.json', _jl('{"counts":{"full":240,"light":10},"full":244,"light":3800}'))
        rep = self.report(full=5)
        ae(_jt('[240,10,1000,"full_plugins"]'), gv(rep, 'full light safe_auto_max_tier binding_limit'))
        rep = self.report(full=5, live_capacity=_jl('{"full":1,"light":3700,"ref_handles":700000}'))
        ae(_jt('[5,3700,700000,1000]'), gv(rep, 'full light ref_handles safe_auto_max_tier'))

    def test_hardware_cap_and_profile_size(self):
        self.write('modops-size.json', _jl('{"schema":"modops.size.v1","size":1500}'))
        self.write('modops-hardware-report.json', {'recommendations': {'recommended_max_tier': 2000}})
        rep = self.report(cat=_jl('{"scale":{"size":1000},"entries":[]}'))
        ae(_jt('[1500,2000,2000,"hardware"]'), tuple((rep[k] for k in _jt('["current_tier","next_tier","safe_auto_max_tier","binding_limit"]'))))

    def test_global_first_entries_include_grow_plan_file_fields(self):
        import modops, modops_sources as src
        _v0 = self.prof
        wjson((gcfg := (_v0 / 'global.json')),
            _jl('{"schema":"modops.global-sources.v1","curated_entries":[{"name":"Global Tool","kind":"github","platform":"github","repo":"author/tool","'
            'category":"1 Fixes, engine and SKSE frameworks","plugins":[],"plugins_verified":true}]}'))
        rel = {'tag_name': 'v2.0.0',
            'assets': [{'name': 'Tool-2.0.7z', 'browser_download_url': 'https://github.com/author/tool/releases/download/v2.0.0/Tool-2.0.7z',
            'digest': f"sha256:{'c' * 64}"}]}
        wjson(_v0 / 'cat.json', _jl('{"scale":{"size":1000,"size_unit":500,"size_min":1000,"size_max":5000},"entries":[]}'))
        put(_v0 / 'rules.json', '{}')
        at((rep := src.curate_tier_batch(SimpleNamespace(catalogue=_v0 / 'cat.json', profile_dir=_v0, mo2=_v0, game=None, rules={}, downloads=_v0), 2000,
            target_count=1, max_calls=5, global_first=True, global_sources_path=gcfg, github_fn=lambda _r: rel, query_fn=lambda *a, **kw: {}))['grow_ok'],
            rep.get('grow_error'))
        _eq('Tool-2.0.7z', 'v2.0.0', (row := sub2(rep, 'entries', 0))['file_name'], row['file_version'])

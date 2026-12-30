import contextlib, copy, datetime as dt, http.client, json, re, struct, time, unittest, urllib.error
from pathlib import Path
from unittest import mock
from fixture import FakeMO2, click_page, modops, pm, pn, po, put, rbytes, rtxt, md, ae, ain, at
import modops_requirements as requirements
from modops_sources import NexusGithubAdapter
import modops_stability as stability
from fixture import af
from modops_shared import gv, mk, plk, plks, sub2
_f0 = modops.ModopsError
_f1 = modops.load_json
_f2 = modops.write_json
_f3 = modops.run_go
_f4 = dt.timedelta
_f5 = contextlib.ExitStack
_f6 = modops.read_catalogue
_jd = json.dumps
_jl = json.loads

def _jt(s):
    return tuple(_jl(s))

def _eq(*a):
    ae(a[:(n := (len(a) // 2))], a[n:])

class RequirementsSmoke(FakeMO2, unittest.TestCase):

    def ra(self, r):
        return self.rsum(r, 'auto_added')

    def rb(self, r):
        return self.rsum(r, 'blocked')

    def aud(self, ad, **kw):
        return requirements.audit(self.ctx, adapter=ad, **kw)

    def cp(self):
        return self.catalog([self.parent()])

    def rp(self):
        return self.reset([self.parent()])

    def rsum(self, r, k):
        return sub2(r, 'summary', k)

    def ne(self, n, m, f, **kw):
        return self.entry(n, kind='nexus', modid=m, fileid=f, **kw)

    def setUp(self):
        super().setUp()
        md(self.ctx.profile_dir)
        self.ctx.command = 'go'

    def parent(self, **extra):
        return {**self.ne('Parent', 888, 990, version='1.0', plugins=[], tier=1000), **extra}

    def info(self, modid, *, deps=(), contents=('Textures/known.dds',), name=None, fileid=None, **extra):
        fid = (990 if modid == 888 else modid + 100) if fileid is None else fileid
        return {'name': name or ('Parent' if modid == 888 else f'Requirement {modid}'), 'author': 'Synthetic', 'version': '1.0', 'metadata_complete': True,
            'adult': False, 'requirements': list(deps), 'translations': [], 'files': [mk('fileId category name version', fid, 'MAIN', 'Main AE 1.7.104',
            '1.0')], 'contents': list(contents) if contents is not None else None, **extra}

    def node(self, modid=889, name='Framework', url='', ext=False):
        return mk('modId modName url externalRequirement', str(modid), name, url, ext)

    def adapter(self, mapping, github=None, contents=None):

        def fetch(modid):
            if isinstance((val := mapping[modid]), Exception):
                raise val
            return copy.deepcopy(val)
        return NexusGithubAdapter(nexus=fetch, github=github or (lambda *_: None), contents=contents or (lambda *_: ['Textures/known.dds']))

    def audit(self, mapping=None, entries=None, **kwargs):
        if entries is not None or mapping is not None:
            self.catalog([self.parent()] if entries is None else entries)
        return requirements.audit(self.ctx, adapter=self.adapter(mapping or {}), **kwargs)

    def aud_cat(self, entries, mapping=None, **kwargs):
        self.catalog(entries)
        return requirements.audit(self.ctx, adapter=self.adapter(mapping or {}), **kwargs)

    def aim(self, rows, rep):
        return requirements.audit_installed_masters(self.ctx, rows, rep)

    def dwp(self, rows, **kw):
        return requirements.deactivate_waiting_parents(self.ctx, rows, **kw)

    def entries(self):
        return _f1(self.ctx.catalogue)['entries']

    def cache(self):
        return _f1(self.pf('modops-requirements-cache.json'))

    def reset(self, entries=None):
        self.setUp()
        if entries is not None:
            self.catalog(entries)

    def cb(self):
        return rbytes(self.ctx.catalogue)

    def mk(self, *names):
        for n in names:
            md(self.mp(n))

    def write_plugin(self, owner, plugin, masters=()):
        md((folder := self.mp(owner)))
        data = b''.join((b'MAST' + struct.pack('<H', len(m.encode('ascii')) + 1) + m.encode('ascii') + b'\x00' for m in masters))
        put((path := (folder / plugin)), b'TES4' + struct.pack('<I', len(data)) + bytes(16) + data)
        return path

    def set_profile(self, modlist_lines, plugin_lines=()):
        ml = self.pf('modlist.txt')
        pl = self.pf('plugins.txt')
        put(ml, '\n'.join(modlist_lines) + '\n')
        if plugin_lines:
            put(pl, '\n'.join(plugin_lines) + '\n')
        return (ml, pl)

    def nexus_rows(self, n, start=100000):
        return [self.ne(f'P{i}', start + i, 200000 + i) for i in range(n)]

    def gql_aliases(self, query):
        return [(int(a), int(m)) for a, m in re.findall('r(\\d+):mod\\(modId:"(\\d+)"', query)]

    def gql_ok(self, query):
        return {f'r{i}': _jl('{"modRequirements":{"nexusRequirements":{"nodes":[]},"dlcRequirements":[]}}') for i, _ in self.gql_aliases(query)}

    def gql_audit(self, side_effect, **kw):
        with po(modops, 'nexus_query', se=side_effect), pn(modops, '_nexus_next_call', 0.0):
            return requirements.audit(self.ctx, adapter=NexusGithubAdapter(), **kw)

    def go_stack(self, stack, **overrides):
        defaults = {(modops.Context, 'validate_live'): {}, (modops, 'require_owned_profile'): {}, (modops, 'require_job_breakaway'): {},
            (modops, 'file_version'): {'return_value': modops.RUNTIME}, (modops, 'ensure_7zip'): {'return_value': self.base / '7za.exe'},
            (modops, 'ensure_skse'): {}, (modops, 'ensure_engine_part2'): {}, (modops, 'check_skse_sources'): {'return_value': []},
            (modops, 'repair_mod_acls'): {}, (modops, 'snapshot'): {'return_value': self.base / 'snapshot'}, (modops, 'restore_go_failure'): {},
            (stability, 'hardware_report'): {'return_value': {}}, (stability, 'disk_preflight'): _jl('{"return_value":{"warnings":[]}}')}
        for k, kw in defaults.items():
            if k[1] not in overrides:
                stack.enter_context(mock.patch.object(k[0], k[1], **kw))
        for p in overrides.values():
            stack.enter_context(p)

    def test_satisfied_auto_added_chain_and_cycles(self):
        _t0 = self.rsum
        rows, report = self.audit({888: (_0 := self.info)(888, deps=[{'modId': 889}])},
            [self.entry('Framework', kind='local', modid=889, tier=1000), self.parent()])
        at({'Framework', 'Parent'} == plks(rows, 'name') and 'requires' not in next((r for r in rows if r['name'] == 'Parent'))
            and ('CATALOGUE_MODID' in _jd(report)) and (_t0(report, 'blocked') == 0) and (_t0(report, 'satisfied') >= 1))
        self.setUp()
        rows, report = self.audit({888: _0(888, deps=[{'modId': 889}]), 889: _0(889)})
        ae((1, 1), (_t0(report, 'auto_added'), _t0(report, 'waiting_for_download')), report)
        parent = next((r for r in rows if r['name'] == 'Parent'))
        at(([(dep := next((r for r in rows if r.get('modid') == 889)))['name']], 'auto-added requirement of Parent', ['Parent'],
            {888, 889}) == (parent['requires'], *gv(dep, 'why auto_requirement_of'), plks(self.entries(), 'modid'))
            and (report.get('catalogue_backup') and Path(report['catalogue_backup']).is_file()))
        page = self.ctx.downloads / 'modops-nexus-click.html'
        with po(modops, 'resolve_nexus', se=lambda _c, reqs, **_k: (ae([889], plk(reqs, 'modid')), click_page(reqs, page), {})[2]):
            modops.acquire(self.ctx, [dep], wait_seconds=0)
        ain('mods/889?tab=files', rtxt(page))
        self.setUp()
        rows, report = self.audit({888: _0(888, deps=[{'modId': 889}]), 889: _0(889, deps=[{'modId': 890}]), 890: _0(890)})
        by_id = {r['modid']: r for r in rows}
        _eq(2, 3, [sub2(by_id, 889, 'name')], [sub2(by_id, 890, 'name')], _t0(report, 'auto_added'), len(rows), sub2(by_id, 888, 'requires'),
            sub2(by_id, 889, 'requires'))
        self.setUp()
        rows, report = self.audit({888: _0(888, deps=[self.node(889, 'Requirement 889')]), 889: _0(889, deps=[self.node(888, 'Parent')])})
        by_id = {e['modid']: e for e in rows}
        saved = self.entries()
        at((1, 0, 0, {888, 889}) == (_t0(report, 'auto_added'), _t0(report, 'blocked'), _t0(report, 'warned'), set(by_id))
            and ('Parent' not in by_id[889].get('requires', []) and next((e for e in saved if e['modid'] == 888))['enabled']
            and ('requirement_blocked' not in saved[0])))

    def test_external_disabled_tier_and_owner_rules(self):
        _t0 = self.rsum
        for deps, reason, blocks, warns in _jl('[[[{"externalRequirement":true,"url":"https://modpub.net/mod/1"}],"no approved source adapter",0,1],[[{"externalRequirement":true,"name"'
            ':"Dawnguard"}],"missing required DLC master",1,0]]'):
            with self.subTest(deps=deps):
                self.pf('modops-requirements-cache.json').unlink(missing_ok=True)
                rows, report = self.audit({888: self.info(888, deps=deps)})
                at((['Parent'] if not blocks else [], blocks, warns) == (plk(rows, 'name'), _t0(report, 'blocked'), _t0(report, 'warned'))
                    and reason in _jd(report))
        self.setUp()
        for variant in _jt('[{"enabled":false,"keep_disabled":true},{"enabled":true,"tier":1500}]'):
            with self.subTest(variant=variant):
                _, report = self.audit({888: self.info(888, deps=[{'modId': 889}])},
                    [self.entry('Framework', kind='local', modid=889, **variant), self.parent()])
                _eq(0, 1, _t0(report, 'blocked'), _t0(report, 'warned'))
                at(next((r for r in self.entries() if r['modid'] == 888))['enabled'], 'a soft requirement must never disable an owner')
        self.setUp()
        rows, report = self.audit({888: self.info(888, deps=[self.node(889, 'Framework')])},
            [self.entry('Framework', kind='local', modid=889, enabled=False), self.parent()])
        at(_jt('[0,1,["Parent"]]') == (_t0(report, 'reenabled'), _t0(report, 'warned'), plk(rows, 'name'))
            and (not next((r for r in self.entries() if r['modid'] == 889))['enabled']))
        self.setUp()
        self.ctx.rules = _jl('{"exclusive_groups":[{"group":"weather","modids":[900,889]}]}')
        rows, report = self.audit({888: self.info(888, deps=[self.node(889, 'Weather')])},
            [self.entry('Weather Present', kind='local', modid=900, enabled=True), self.entry('Weather Missing', kind='local', modid=889, enabled=False),
            self.parent()])
        _eq(0, 0, 0, {'Weather Present', 'Parent'}, _t0(report, 'blocked'), _t0(report, 'warned'), _t0(report, 'reenabled'), plks(rows, 'name'))

    def test_tes4_masters_cache_fallback_and_github_adapter(self):
        _t1 = self.rsum
        _t0 = self.info
        self.write_plugin('Parent', 'Parent.esp', ['UnknownMissing.esm'])
        rows, report = self.aud_cat([self.parent(plugins=['Parent.esp'])], {888: _t0(888)})
        at(rows == [] and 'missing master with no enabled eligible provider' in _jd(report))
        self.setUp()
        ae(1, sub2(self.aud_cat([self.parent()], {888: _t0(888)}), 1, 'fetched'))
        at((0, self.cb()) == (sub2((second := self.aud(NexusGithubAdapter(nexus=lambda _: (_ for _ in ()).throw(AssertionError('network not allowed')),
            contents=lambda *_: (_ for _ in ()).throw(AssertionError('contents'))))), 1, 'fetched'), self.cb()) and sub2(second, 1, 'cached') >= 1)
        self.setUp()
        blocked, report = self.audit((broken := {888: OSError('synthetic unreachable')}))
        at(blocked == [] and 'requirements metadata unavailable' in _jd(report))
        rows, fallback = self.audit(broken, [self.entry('Curated', kind='local'), self.parent(requires=['Curated'])])
        at((2, 0) == (len(rows), _t1(fallback, 'blocked')) and 'curated requires fallback' in _jd(fallback))
        for info in (_t0(889, contents=None), _t0(889, contents=('Data/Shared.esp',))):
            with self.subTest(contents=info['contents']):
                self.pf('modops-requirements-cache.json').unlink(missing_ok=True)
                self.catalog([self.parent()] + ([self.entry('Other', plugins=['Shared.esp'])] if info['contents'] else []))
                _, report = self.aud(self.adapter({888: _t0(888, deps=[{'modId': 889}]), 889: info}, contents=lambda *_: None))
                at(_jt('[0,0,1]') == (_t1(report, 'auto_added'), _t1(report, 'blocked'), _t1(report, 'warned'))
                    and 889 not in [r.get('modid') for r in self.entries()])
        self.setUp()
        url = 'https://github.com/acme/resource/releases/tag/v2'
        gh = mk('name version metadata_complete files contents', 'Resource', 'v2', True,
            [{'name': 'resource.zip', 'digest': 'sha256:' + 'b' * 64,
            'browser_download_url': 'https://github.com/acme/resource/releases/download/v2/resource.zip'}], ['Textures/resource.dds'])
        ae('github', (adapter := self.adapter({888: _t0(888, deps=[{'externalRequirement': True, 'url': url, 'name': 'Resource'}])}, github=lambda repo,
            tag: gh)).resolve({'externalRequirement': True, 'url': url})['kind'])
        self.cp()
        rows, report = self.aud(adapter)
        _eq(1, 'b' * 64, None, _t1(report, 'auto_added'), next((r for r in rows if r.get('kind') == 'github'))['sha256'],
            adapter.resolve(_jl('{"externalRequirement":true,"url":"https://modpub.net/p/123"}')))

    def test_post_download_masters_and_cache_expiry(self):
        rows, report = self.aud_cat([self.parent(plugins=['Parent.esp']), self.entry('Child', requires=['Parent'], plugins=[])], {888: self.info(888)})
        ae(2, len(rows))
        self.write_plugin('Parent', 'Parent.esp', ['Unprovided.esm'])
        at(self.aim(rows, report) == [] and all((r['enabled'] for r in self.entries())) and (self.rb(report) >= 2)
            and ('missing master with no enabled provider' in _jd(report)) and self.pf('modops-requirements.json').is_file())
        self.setUp()
        rows, report = self.aud_cat([self.entry('Provider', kind='local', plugins=['Shared.esm']), self.parent(plugins=['Parent.esp'])],
            {888: self.info(888)})
        self.write_plugin('Parent', 'Parent.esp', ['Shared.esm'])
        self.write_plugin('Provider', 'Shared.esm')
        at((2, 0) == (len(self.aim(rows, report)), self.rb(report)) and 'Shared.esm' in _jd(report))
        self.rp()
        start = dt.datetime(2026, 11, 11, tzinfo=dt.timezone.utc)
        calls = []
        adapter = NexusGithubAdapter(nexus=lambda mid: (calls.append(mid), self.info(mid))[1], contents=lambda *_: ['Textures/known.dds'])
        for days, expected in _jl('[[0,[888]],[6,[888]],[8,[888,888]]]'):
            self.aud(adapter, now=start + _f4(days=days))
            ae(expected, calls)
        sub2((cat := _f1(self.ctx.catalogue)), 'entries', 0)['fileid'] = 991
        modops.write_catalogue(self.ctx.catalogue, cat)
        self.aud(adapter, now=start + _f4(days=8))
        ae(_jl('[888,888,888]'), calls)

    def test_go_requirement_gate_and_dependency_ordering(self):

        class StopAudit(Exception):
            pass

        class FallbackReached(Exception):
            pass
        self.cp()
        with _f5() as stack:
            self.go_stack(stack, ensure_7zip=po(modops, 'ensure_7zip', se=FallbackReached), audit=po(requirements, 'audit', se=StopAudit))
            auditor = requirements.audit
            with pm('builtins.print') as logger, self.assertRaises(FallbackReached):
                _f3(self.args)
        auditor.assert_called_once()
        at(any(('[requirements] audit unavailable: StopAudit' in str(c) for c in logger.call_args_list)))
        self.setUp()

        class StopAfterInstall(Exception):
            pass
        self.catalog([self.parent(requires=['Requirement'], plugins=[]), self.ne('Requirement', 889, 991, tier=1000)])
        entries = _f6(self.ctx)
        events = []

        def fake_acquire(ctx, items, *, on_ready=None, **kwargs):
            on_ready(next((e for e in items if e['name'] == 'Parent')), self.base / 'parent.zip')
            ae([], events)
            on_ready(next((e for e in items if e['name'] == 'Requirement')), self.base / 'dependency.zip')
            ae(['Requirement', 'Parent'], events)
            return {'Parent': self.base / 'parent.zip', 'Requirement': self.base / 'dependency.zip'}
        report = _jl('{"summary":{"satisfied":0,"auto_added":0,"waiting_for_download":0,"blocked":0}}')
        with _f5() as stack:
            self.go_stack(stack, install_one=po(modops, 'install_one', se=lambda c, e, a,
                replace=False: (events.append(e['name']), md(c.mo2 / 'mods' / e['name']))), acquire=po(modops, 'acquire', se=fake_acquire),
                audit=po(requirements, 'audit', (entries, report)), masters=po(requirements, 'audit_installed_masters', entries),
                write_profile=po(modops, 'write_profile', se=StopAfterInstall))
            self.assertRaises(StopAfterInstall, lambda: _f3(self.args))
        ae(['Requirement', 'Parent'], events)

    def test_soft_unknown_quarantine_cascade_malformed_and_offline(self):
        _t0 = self.rsum
        rows, report = self.audit({888: self.info(888, deps=[self.node(889, 'Requirement 889'),
            _jl('{"externalRequirement":true,"url":"https://modpub.net/mod/2"}')]), 889: self.info(889)})
        cat = self.entries()
        p = next((e for e in cat if e['modid'] == 888))
        q = next((e for e in cat if e['modid'] == 889))
        at((plks(rows, 'modid'), _t0(report, 'auto_added'), _t0(report, 'warned'), _t0(report, 'blocked')) == ({888, 889}, 1, 1, 0)
            and p['requires'] == [q['name']] and p['enabled'] and ('no approved source adapter' in _jd(report)))
        self.setUp()
        rows, report = self.audit({888: self.info(888, deps=[self.node(889, 'Framework'),
            _jl('{"externalRequirement":true,"url":"https://modpub.net/mod/2"}')])},
            [self.entry('Framework', modid=889, kind='local', enabled=False), self.parent()])
        at((plk(rows, 'name'), _t0(report, 'blocked'), _t0(report, 'warned'), _t0(report, 'reenabled')) == _jt('[["Parent"],0,1,0]')
            and (not next((e for e in self.entries() if e['name'] == 'Framework'))['enabled']))
        self.setUp()
        md((receipt := self.mp('Framework/.modops-install.json')).parent)
        _f2(receipt, _jl('{"schema":"fixture","status":"COMPLETE"}'))
        _f2(self.pf('modops-quarantine.json'), {'Framework': modops.sha256(receipt)})
        rows, report = self.aud_cat([self.entry('Framework', kind='local', modid=889), self.parent()], {888: self.info(888, deps=[{'modId': 889}])})
        at((plks(rows, 'name'), _t0(report, 'blocked'), _t0(report, 'warned')) == ({'Framework', 'Parent'}, 0, 1)
            and next((e for e in self.entries() if e['name'] == 'Parent'))['enabled'] and ('quarantined by startup isolation' in _jd(report)))
        self.setUp()
        rows, report = self.aud_cat([self.entry('Source', kind='local', plugins=['Source.esp']),
            self.entry('Dependent', kind='local', plugins=['Dependent.esp'])])
        self.write_plugin('Source', 'Source.esp', ['Missing.esm'])
        self.write_plugin('Dependent', 'Dependent.esp', ['Source.esp'])
        at((len(rows), self.aim(rows, report), _t0(report, 'blocked')) == _jt('[2,[],2]')
            and 'dependency was blocked after archive inspection' in _jd(report) and all((i['enabled'] for i in self.entries())))
        self.setUp()
        selected, report = self.aud_cat([self.entry('Broken', kind='local', plugins=['Broken.esp'])])
        md((path := self.mp('Broken/Broken.esp')).parent)
        put(path, b'TES4' + struct.pack('<I', len((payload := b'MAST\x0c\x00xx'))) + bytes(16) + payload)
        at((self.aim(selected, report) == [] and 'unverified master header' in _jd(report))
            and ((provider := NexusGithubAdapter()).resolve(_jl('{"url":"https://unsupported.invalid/resource","modId":889,"externalRequirement":false}')) is None
            and provider.resolve({'modId': 889})['kind'] == 'nexus'))
        self.rp()
        before = self.cb()
        rows, result = self.aud(self.adapter({}), offline=True, persist=False)
        at((rows, result['fetched'], self.cb()) == ([], 0, before) and (not self.pf('modops-requirements.json').exists()))

    def test_graphql_batch_validation_poison_and_quota(self):
        _t0 = self.cache
        calls = []
        payload = _jl('{"r0":{"modRequirements":{"nexusRequirements":{"nodes":[{"modId":889,"modName":"Dependency"}]},"dlcRequirements":[]}},"r1":{"modRequirem'
            'ents":{"nexusRequirements":{"nodes":[]},"dlcRequirements":[{"gameExpansion":{"name":"Dawnguard"}}]}}}')
        with po(modops, 'nexus_query', se=lambda q, v: (calls.append((q, v)), payload)[1]):
            result = NexusGithubAdapter().requirements_batch([888, 900])
        at(len(calls) == 1
            and all((t in sub2(calls, 0,
            0) for t in _jt('["r0:mod(modId:\\"888\\"","r1:mod(modId:\\"900\\"","modRequirements","dlcRequirements{gameExpansion{name}}"]')))
            and all((t not in sub2(calls, 0, 0) for t in _jt('["dlcName","modFiles","translations","modFileContents"]')))
            and ((sub2(sub2(result, 888, 'requirements'), 0, 'modId'), sub2(sub2(result, 900, 'requirements'), 0, 'name')) == (889, 'Dawnguard')))
        self.catalog(self.nexus_rows(30))
        before = self.cb()
        calls = []
        chosen, report = self.gql_audit(lambda q,
            _v: (calls.append(q), _jl('{"errors":[{"message":"Cannot query field dlcName","extensions":{"code":"undefinedField"}}]}'))[1])
        _eq([], 1, 0, before, requirements.CACHE_SCHEMA, {}, chosen, len(calls), self.rb(report), self.cb(), _t0()['schema'], _t0()['items'])
        self.rp()
        _f2(self.pf('modops-requirements-cache.json'), {'schema': 'modops.requirements-cache.v1', 'cursor': 17,
            'items': {(key := requirements._cache_key(888, 990,
            '1.0')): _jl('{"checked_utc":"2026-11-11T14:00:00+00:00","data":{"requirements_unverified":true,"requirements":[],"failure":"ModopsError"}}')}})
        calls = []
        selected, result = self.gql_audit(lambda q, _v: (calls.append(q), self.gql_ok(q))[1])
        at((len(calls), plk(selected, 'name'), result['cached'], self.rsum(result, 'unverified_this_run')) == _jt('[1,["Parent"],0,0]')
            and _t0()['schema'] == requirements.CACHE_SCHEMA and (not sub2(_t0(), 'items', key)['data'].get('requirements_unverified')))
        self.rp()
        _, report = self.gql_audit(_f0('Nexus GraphQL metadata error; never downloading from website'))
        ae(_jt('[1,1,{}]'), (*gv(report, 'fetched metadata_failures'), _t0()['items']))
        self.rp()
        original = self.cb()
        with pn(modops, '_nexus_next_call', time.monotonic() + 120), po(modops, 'nexus_query', se=AssertionError('must not make live call')):
            selected, report = self.aud(NexusGithubAdapter())
        ae(([], True, 0, 0, original), (selected, *gv(report, 'budget_exhausted fetched'), self.rb(report), self.cb()))

    def test_outage_recovery_budget_cursor_and_negative_cache(self):
        _t0 = self.rsum
        self.catalog([self.ne('Stable', 888, 990), self.ne('Other', 889, 991), self.entry('Dependent', kind='local', requires=['Stable'])])
        self.mk('Stable', 'Other')
        baseline = (_0 := self.cb)()
        first, rec = (_1 := requirements.audit)(self.ctx, adapter=NexusGithubAdapter(nexus=lambda _: (_ for _ in ()).throw(http.client.IncompleteRead(b'',
            12))))
        at((plks(first, 'name'), _t0(rec, 'blocked'), _0()) == ({'Stable', 'Other', 'Dependent'}, 0, baseline) and rec['metadata_failures'] > 0)
        second, report = _1(self.ctx, adapter=NexusGithubAdapter(nexus=lambda m: self.info(m, name='Stable' if m == 888 else 'Other')))
        at((len(second), _t0(report, 'unverified_this_run'), _0()) == (3, 0, baseline) and all((r.get('enabled', True) for r in self.entries())))
        self.rp()
        original = _0()
        rows, report = _1(self.ctx, adapter=NexusGithubAdapter(nexus=lambda _: (_ for _ in ()).throw(RuntimeError('outage'))))
        _eq([], 0, 1, 'REQUIREMENTS_UNVERIFIED_THIS_RUN', original, rows, _t0(report, 'blocked'), _t0(report, 'unverified_this_run'),
            sub2(report, 'parents', 0)['state'], _0())
        returned, recovered = _1(self.ctx, adapter=self.adapter({888: self.info(888)}))
        _eq(['Parent'], 0, original, plk(returned, 'name'), _t0(recovered, 'unverified_this_run'), _0())
        self.reset(self.nexus_rows(1000))
        self.ctx.requirements_call_budget, original, calls = (35, _0(), [])
        adapter = NexusGithubAdapter(nexus=lambda mid: (calls.append(mid), {'requirements': []})[1])
        selected, first = _1(self.ctx, adapter=adapter)
        _eq(35, 35, 0, 965, True, original, len(calls), len(selected), _t0(first, 'blocked'), _t0(first, 'unverified_this_run'), first['budget_exhausted'],
            _0())
        selected2, second = _1(self.ctx, adapter=adapter)
        _eq(70, 70, 70, 0, original, len(calls), len(set(calls)), len(selected2), _t0(second, 'blocked'), _0())
        self.rp()
        started = dt.datetime(2026, 11, 11, tzinfo=dt.timezone.utc)
        calls = []
        adapter = NexusGithubAdapter(nexus=lambda mid: (calls.append(mid), _jl('{"requirements_unverified":true,"requirements":[]}'))[1])
        for delta, expected in ((_f4(0), [888]), (_f4(hours=20), [888]), (_f4(days=2), [888, 888])):
            _1(self.ctx, adapter=adapter, now=started + delta)
            ae(expected, calls)
        self.cp()
        _1(self.ctx, adapter=(healthy := self.adapter({888: self.info(888)})), now=started + _f4(days=4))
        self.mk('Parent')
        with po(healthy, 'requirements_batch', se=RuntimeError('synthetic outage')):
            selected, report = _1(self.ctx, adapter=healthy, now=started + _f4(days=13))
        _eq(['Parent'], 0, plk(selected, 'name'), _t0(report, 'blocked'))

    def test_exceptions_corrupt_cache_write_failure_legacy_and_backups(self):
        _t1 = self.aud
        _t0 = self.info
        _0 = self.cb
        for error in (http.client.IncompleteRead(b'x', 2), RuntimeError('fake service down'), TypeError('wrong metadata')):
            with self.subTest(error=type(error).__name__):
                self.cp()
                md(self.ctx.profile_dir)
                put(self.pf('modops-requirements-cache.json'), '{invalid')
                before = _0()
                current, info = _t1(NexusGithubAdapter(nexus=lambda _: (_ for _ in ()).throw(error)))
                _eq([], 0, before, current, self.rb(info), _0())
        self.rp()
        before = _0()
        with po(modops, 'write_catalogue', se=OSError('synthetic disk failure')), self.assertRaisesRegex(OSError, 'synthetic disk failure'):
            _t1(self.adapter({888: _t0(888, deps=[{'modId': 889}]), 889: _t0(889)}))
        ae(before, _0())
        self.reset([self.parent(enabled=False, requirement_blocked=['old dependency']), self.entry('Owner', kind='local', enabled=False)])
        before = _0()
        selected, report = _t1(self.adapter({888: _t0(888)}))
        saved = self.entries()
        at((plk(selected, 'name'), report['legacy_restored']) == _jt('[["Parent"],["Parent"]]') and sub2(saved, 0, 'enabled')
            and ('requirement_blocked' not in saved[0]) and (not sub2(saved, 1, 'enabled')) and (before != _0()))
        retained = _0()
        _t1(self.adapter({888: _t0(888)}))
        ae(retained, _0())
        self.reset([self.entry(f'P{i}', kind='nexus', modid=1000 + i) for i in range(10)])
        mapping = {1000 + i: _t0(1000 + i, deps=[{'modId': 889}]) for i in range(10)}
        mapping[889] = _t0(889)
        selected, report = _t1(self.adapter(mapping))
        at(self.ra(report) == 1 and {f'P{i}' for i in range(10)} == set(next((r for r in selected if r.get('modid') == 889))['auto_requirement_of'])
            and Path(report['catalogue_backup']).is_relative_to(self.ctx.backup)
            and (list(self.ctx.catalogue.parent.glob('*.backup-requirements-*')) == []))
        for i in range(8):
            (changed := _f1(self.ctx.catalogue))['requirements_synthetic_revision'] = i
            requirements._backup_catalogue(self.ctx, changed)
        at(len(list((self.ctx.backup / 'requirements').glob('modlist-catalog-*.json'))) <= 5)

    def test_pending_providers_and_deactivation_guards(self):
        _t1 = self.mk
        _t0 = self.dwp
        self.catalog([(parent := self.entry('Parent', kind='local', plugins=['Parent.esp'], requires=['Pending'])),
            (pending := self.entry('Pending', kind='local'))])
        _t1('Parent')
        ml, _ = self.set_profile(['+Parent', '-Pending'])
        at(_t0([parent, pending], pending_providers={'Pending'}) == [] and rtxt(ml).startswith('+Parent')
            and (_t0([parent, pending], pending_providers={'Other'}, dry_run=True) == ['Parent']))
        md((cache := (self.mo2.parent / 'dl-cache')))
        put((archive := (cache / 'prov.7z')), b'provider')
        row = mk('kind modid fileid size sha256 md5', 'nexus', 5, 6, 8, modops.sha256(archive), modops.md5(archive))
        self.ctx.download_cache = cache
        provider = self.ne('Prov', 5, 6, archive='prov.7z')
        with po(modops, 'cache_index', {'prov.7z': row}):
            ae({'prov'}, modops.scheduled_provider_names(self.ctx, [provider]))
            row['md5'] = '0' * 32
            ae(set(), modops.scheduled_provider_names(self.ctx, [provider]))
        self.reset([parent, pending])
        _t1('Parent')
        ml, pl = self.set_profile(['+Parent', '-Pending'], ['*Parent.esp'])
        before = self.cb()
        at(_t0([parent, pending]) == ['Parent'] and rtxt(ml).startswith('-Parent') and (rtxt(pl) == 'Parent.esp\n') and (before == self.cb()))
        _t1('Pending')
        with po(modops, 'requires_install', False):
            ae([], _t0([parent, pending]))
        self.write_plugin('Parent', 'Parent.esp')
        modops.write_profile(self.ctx, [parent, pending])
        at('+Parent' in rtxt(ml) and '*Parent.esp' in rtxt(pl))
        self.setUp()
        self.catalog([(updated := self.entry('Requirement 2.0', kind='local')),
            (fw := self.entry('Framework', kind='local', plugins=['Framework.esm'], requires=['Requirement 2.0'])),
            (child := self.entry('Child', kind='local', plugins=['Child.esp'], requires=['Framework']))])
        _t1('Requirement 1.0', 'Framework', 'Child')
        ml, pl = self.set_profile(_jl('["+Requirement 1.0","+Framework","+Child"]'), ['*Framework.esm', '*Child.esp'])
        before = (rbytes(ml), rbytes(pl))
        _eq([], before, _t0([updated, fw, child]), (rbytes(ml), rbytes(pl)))
        self.setUp()
        self.catalog([(req := self.ne('Address Library', 32444, 2))] + (parents := [self.entry(f'User{i}', kind='local',
            requires=['Address Library']) for i in range(5)]))
        _t1(*(r['name'] for r in [req] + parents))
        ml, _ = self.set_profile(['+' + r['name'] for r in [req] + parents])
        before = rbytes(ml)
        with po(modops, 'requires_install', se=AssertionError('readiness must be read-only')), po(modops, 'installed_meta', {'fileid': 1}):
            _eq([], before, _t0([req] + parents), rbytes(ml))

    def test_master_cascade_protected_blast_bisection_and_capacity(self):
        _t1 = self.set_profile
        _t0 = self.rsum
        missing = self.entry('Missing dependency')
        self.catalog([missing, (fw := self.entry('Framework', kind='local', plugins=['Framework.esm'], requires=['Missing dependency'])),
            (spare := self.entry('Spare', kind='local', plugins=['Framework.esm'], disabled_plugins=['Framework.esm'])),
            (child := self.entry('Child', kind='local', plugins=['Child.esp']))])
        for n in ('Framework', 'Spare'):
            self.write_plugin(n, 'Framework.esm')
        self.write_plugin('Child', 'Child.esp', ['Framework.esm'])
        ml, _ = _t1(_jl('["-Missing dependency","+Framework","+Spare","+Child"]'), ['*Framework.esm', '*Child.esp'])
        at('Child' in self.dwp([missing, fw, spare, child]) and '-Child' in rtxt(ml))
        self.reset([missing, fw, child])
        self.write_plugin('Framework', 'Framework.esm')
        self.write_plugin('Child', 'Child.esp', ['Framework.esm'])
        ml, pl = _t1(_jl('["-Missing dependency","+Framework","+Child"]'), ['*Framework.esm', '*Child.esp'])
        at(self.dwp([missing, fw, child]) == ['Child', 'Framework'] and '-Framework' in rtxt(ml) and ('-Child' in rtxt(ml))
            and (rtxt(pl) == 'Framework.esm\nChild.esp\n'))
        _t1(_jl('["-Missing dependency","+Framework","+Child"]'), ['*Framework.esm', '*Child.esp'])
        at(self.dwp([missing, fw, child]) == ['Child', 'Framework'] and '-Child' in rtxt(ml) and ('*Child.esp' not in rtxt(pl)))
        self.setUp()
        self.catalog([missing, (protected := self.entry('Framework', protected_framework=True, requires=['Missing dependency']))])
        self.mk('Framework')
        ml, _ = _t1(['+Framework', '-Missing dependency'])
        baseline = rbytes(ml)
        self.assertRaisesRegex(_f0, 'protected framework/master', lambda: self.dwp([missing, protected]))
        ae(baseline, rbytes(ml))
        self.catalog([missing] + (parents := [self.entry(f'User{i}', kind='local', requires=['Missing dependency']) for i in range(26)]))
        self.mk(*(r['name'] for r in parents))
        ml, _ = _t1(['+' + r['name'] for r in parents] + ['-Missing dependency'])
        baseline = rbytes(ml)
        self.assertRaisesRegex(_f0, 'more than 25', lambda: self.dwp([missing] + parents))
        ae(baseline, rbytes(ml))
        self.reset(self.nexus_rows(120))
        original = self.cb()
        calls = []

        def fake_gql(query, _):
            calls.append(query)
            if any((m == 100030 for _, m in self.gql_aliases(query))):
                raise _f0('Nexus GraphQL metadata error')
            return self.gql_ok(query)
        with po(modops, 'nexus_query', se=fake_gql), pn(modops, '_nexus_next_call', 0.0):
            selected, first = self.aud(NexusGithubAdapter())
            at((len(selected), _t0(first, 'unverified_this_run'), _t0(first, 'blocked'), self.cb()) == (119, 1, 0, original) and len(calls) < 35)
            before = len(calls)
            second, report = self.aud(NexusGithubAdapter())
        _eq(119, before, 0, 1, len(second), len(calls), _t0(report, 'blocked'), _t0(report, 'unverified_this_run'))
        self.reset(self.nexus_rows(30))
        original = self.cb()
        calls = []
        selected, report = self.gql_audit(lambda q, _: (calls.append(q), (_ for _ in ()).throw(urllib.error.URLError('synthetic network outage')))[1])
        at((0, 1, 0, original) == (len(selected), len(calls), _t0(report, 'blocked'), self.cb())
            and 30 == len(self.gql_audit(lambda q, _: self.gql_ok(q))[0]))
        self.reset(self.nexus_rows(40))
        self.ctx.requirements_call_budget, calls = (3, [])
        _, report = self.gql_audit(lambda q, _: (calls.append(q), (_ for _ in ()).throw(_f0('Nexus GraphQL metadata error')))[1])
        at(len(calls) <= 3 and report['fetched'] <= 3 and report['budget_exhausted'] and (_t0(report, 'blocked') == 0))
        for audit_patch, msg in ((po(requirements, 'audit',
            ([self.parent()], _jl('{"summary":{"satisfied":0,"auto_added":0,"waiting_for_download":0,"blocked":0}}'))), 'capacity overflow'),
            (po(requirements, 'audit', se=RuntimeError('synthetic bad audit')), 'fallback capacity overflow')):
            with self.subTest(msg=msg):
                self.cp()
                cap = _f0(f'synthetic {msg}')
                with po(modops.Context, 'validate_live'), po(modops, 'require_owned_profile'), po(modops, 'require_job_breakaway'), po(modops,
                    'file_version', modops.RUNTIME), audit_patch, po(modops, 'enforce_install_budget', se=[None, cap]) as budget, po(modops, 'ensure_7zip',
                    se=AssertionError('must stop before tools')), self.assertRaisesRegex(_f0, msg):
                    _f3(self.args)
                ae(2, budget.call_count)

    def test_f1_modid_match_restore_cursor_and_overlay_groups(self):
        _t0 = self.dwp
        _s0 = self.set_profile
        newest = self.ne('Modern Framework', 12345, 20)
        parent = (_0 := self.entry)('Parent', kind='local', requires=['Modern Framework'])
        self.catalog([newest, parent])
        md((legacy := self.mp('Old Unrelated Title')))
        _f2(legacy / '.modops-install.json', _jl('{"modid":12345,"fileid":19,"name":"Old Unrelated Title"}'))
        self.mk('Parent')
        ml, _ = _s0(['+Parent', '+Old Unrelated Title'])
        at(_t0([newest, parent]) == [] and '+Parent' in rtxt(ml))
        self.setUp()

        class StopAfterInstall(Exception):
            pass
        self.catalog([_0('Pending', kind='local'), _0('Parent', kind='local', plugins=['Parent.esp'], requires=['Pending'])])
        entries = _f6(self.ctx)
        self.mk('Parent')
        ml, pl = _s0(['+Parent', '-Pending'], ['*Parent.esp'])
        restored = []
        report = _jl('{"summary":{"satisfied":0,"auto_added":0,"waiting_for_download":0,"blocked":0}}')
        with _f5() as stack:
            self.go_stack(stack, restore=po(modops, 'restore_go_failure', se=lambda *_: (restored.append(True),
                _s0(['+Parent', '-Pending'], ['*Parent.esp']))), acquire=po(modops, 'acquire', {}), audit=po(requirements, 'audit', (entries, report)),
                masters=po(requirements, 'audit_installed_masters', entries), write_profile=po(modops, 'write_profile', se=StopAfterInstall))
            self.assertRaises(StopAfterInstall, lambda: _f3(self.args))
        at(restored == [True] and '-Parent' in rtxt(ml) and ('*Parent.esp' not in rtxt(pl)) and sub2(self.entries(), 1, 'enabled'))
        self.reset(self.nexus_rows(60))
        starts = []

        def fail(query, _):
            starts.append(int(re.search('r0:mod\\(modId:"(\\d+)"', query).group(1)))
            raise urllib.error.URLError('synthetic network outage')
        with po(modops, 'nexus_query', se=fail), pn(modops, '_nexus_next_call', 0.0):
            self.aud(NexusGithubAdapter())
            self.aud(NexusGithubAdapter())
        ae(_jt('[[100000,100000],0,{}]'), (starts, self.cache()['cursor'], self.cache()['items']))
        self.setUp()
        self.catalog([(base := _0('USSEP Framework', kind='local', plugins=['SharedUSSEP.esm'])),
            (cht := _0('CHT USSEP Overlay', kind='translation', plugins=['SharedUSSEP.esm'])),
            (leaf := _0('EVG Conditional Idles', kind='local', plugins=['Leaf.esp'], requires=['Brand New Requirement 1.0'])),
            (unrelated := _0('Unrelated', kind='local', plugins=['Unrelated.esp']))])
        for e in (base, cht, leaf, unrelated):
            for p in e['plugins']:
                self.write_plugin(e['name'], p, ['SharedUSSEP.esm'] if e is leaf else ())
        ml, pl = _s0(_jl('["+USSEP Framework","+CHT USSEP Overlay","+EVG Conditional Idles","+Unrelated"]'),
            _jl('["*SharedUSSEP.esm","*Leaf.esp","*Unrelated.esp"]'))
        ae(['EVG Conditional Idles'], _t0([base, cht, leaf, unrelated]))
        ml_txt = rtxt(ml)
        pl_txt = rtxt(pl)
        at(all((s in ml_txt for s in _jt('["+USSEP Framework","+CHT USSEP Overlay","+Unrelated","-EVG Conditional Idles"]')))
            and '*SharedUSSEP.esm' in pl_txt and ('*Leaf.esp' not in pl_txt))
        self.setUp()
        fw = _0('USSEP Framework', kind='local', plugins=['SharedUSSEP.esm'], requires=['Brand New Requirement 1.0'])
        ov = _0('CHT USSEP Overlay', kind='translation', plugins=['SharedUSSEP.esm'])
        self.catalog([fw, ov])
        for r in (fw, ov):
            self.write_plugin(r['name'], 'SharedUSSEP.esm')
        ml, pl = _s0(['+USSEP Framework', '+CHT USSEP Overlay'], ['*SharedUSSEP.esm'])
        before = (rbytes(ml), rbytes(pl))
        at(_t0([fw, ov]) == ['USSEP Framework'] and before[0] != ml.read_bytes() and ('-USSEP Framework' in ml.read_text('utf-8'))
            and ('+CHT USSEP Overlay' in ml.read_text('utf-8')) and (before[1] == pl.read_bytes()))
        self.setUp()
        fw = _0('Framework', kind='local', plugins=['Shared.esm'], requires=['New Requirement'])
        ov = _0('CHT Overlay', kind='translation', plugins=['Shared.esm'], requires=['New Requirement'])
        self.catalog([fw, ov])
        for r in (fw, ov):
            self.write_plugin(r['name'], 'Shared.esm')
        ml, pl = _s0(['+Framework', '+CHT Overlay'], ['*Shared.esm'])
        at(_t0([fw, ov]) == ['CHT Overlay', 'Framework'] and '+Framework' not in rtxt(ml) and ('+CHT Overlay' not in rtxt(ml))
            and ('*Shared.esm' not in rtxt(pl)))
        self.setUp()
        expected = _0('Engine Fixes Part 2', kind='local')
        parent = _0('Parent', kind='local', requires=['Engine Fixes Part 2'])
        self.catalog([expected, parent])
        self.mk('Engine Fixes Part 1', 'Parent')
        ml, _ = _s0(['+Engine Fixes Part 1', '+Parent'])
        at(_t0([expected, parent]) == ['Parent'] and '-Parent' in rtxt(ml))

    def test_k1_protected_refusal_and_three_run_install(self):
        self.catalog([(parent := self.entry('Protected Framework', kind='local', plugins=['Framework.esm'], requires=['Requirement 889'],
            protected_framework=True)), (missing := self.ne('Requirement 889', 889, 991, tier=1000, auto_requirement_of=['Protected Framework'])),
            self.ne('Other Outstanding', 890, 992, tier=1000)])
        self.mk(parent['name'])
        ml, pl = self.set_profile(['+Protected Framework', '-Requirement 889'], ['*Framework.esm'])
        before = (rbytes(ml), rbytes(pl))
        entries = _f6(self.ctx)
        report = _jl('{"summary":{"satisfied":0,"auto_added":1,"waiting_for_download":1,"blocked":0}}')
        captured = []
        page = self.ctx.downloads / 'modops-nexus-click.html'
        real_resolve = modops.resolve_nexus
        with _f5() as stack:
            self.go_stack(stack, write_profile=po(modops, 'write_profile', se=RuntimeError('profile')),
                install_one=po(modops, 'install_one', se=AssertionError('must not install')),
                resolve=po(modops, 'resolve_nexus', se=lambda c, o, **kw: (captured.append((o, kw)), real_resolve(c, o, **kw))[1]),
                watch=po(modops, '_nexus_watch_files', se=lambda c: list(c.downloads.iterdir())), audit=po(requirements, 'audit', (entries, report)))
            with pm('builtins.print') as printed, self.assertRaisesRegex(_f0, 'waiting for 2 manually clicked'):
                _f3(self.args)
        html = rtxt(page)
        at((len(captured), sorted((e['modid'] for e in sub2(captured, 0, 0))), sub2(captured, 0, 1)['wait_seconds']) == _jt('[1,[889,890],0]')
            and callable(sub2(captured, 0, 1).get('on_ready')) and ('mods/889?tab=files' in html) and ('mods/890?tab=files' in html)
            and ('waiting for 1 new requirement(s)' not in str(printed.call_args_list)) and ('unsafe deactivation skipped' in str(printed.call_args_list))
            and (before == (ml.read_bytes(), pl.read_bytes())) and sub2(self.entries(), 0, 'enabled'))
        self.setUp()

        class ProfileReached(Exception):
            pass
        self.catalog([parent, missing])
        self.mk(parent['name'])
        ml, pl = self.set_profile(['+Protected Framework', '-Requirement 889'], ['*Framework.esm'])
        original = (rbytes(ml), rbytes(pl))
        entries = _f6(self.ctx)
        record = _jl('{"summary":{"satisfied":0,"auto_added":1,"waiting_for_download":1,"blocked":0}}')
        installs = []
        reports = []

        def fake_install(ctx, entry, archive, replace=False):
            installs.append((entry['name'], archive.name))
            md((folder := (ctx.mo2 / 'mods' / entry['name'])))
            _f2(folder / '.modops-install.json', {'modid': entry['modid'], 'fileid': entry['fileid']})

        def once():
            with _f5() as stack:
                self.go_stack(stack, install_one=po(modops, 'install_one', se=fake_install),
                    write_profile=po(modops, 'write_profile', se=lambda c, o: (reports.append(plk(o, 'name')), (_ for _ in ()).throw(ProfileReached()))),
                    payload=po(modops, 'payload_report', []), watch=po(modops, '_nexus_watch_files', se=lambda c: list(c.downloads.iterdir())),
                    hashes=po(modops, 'nexus_hash_batch', se=lambda ds: {d: _jl('[{"modId":889,"fileId":991}]') for d in ds}),
                    audit=po(requirements, 'audit', (entries, record)), masters=po(requirements, 'audit_installed_masters', entries))
                with pm('builtins.print') as logs, self.assertRaises(ProfileReached):
                    _f3(self.args)
            return str(logs.call_args_list)
        page = self.ctx.downloads / 'modops-nexus-click.html'
        at(installs == [] and 'waiting for 1 new requirement(s)' in once() and ('mods/889?tab=files' in rtxt(page))
            and (original == (rbytes(ml), rbytes(pl))))
        md(self.ctx.downloads)
        put(self.ctx.downloads / 'requirement-889.zip', b'fake Nexus archive')
        run2 = once()
        page_txt = rtxt(page)
        at([n for n, _ in installs] == ['Requirement 889'] and self.mp(missing['name']).is_dir() and (original == (ml.read_bytes(), pl.read_bytes()))
            and ('Protected Framework' in reports[-1]) and ('mods/889?tab=files' not in page_txt) and ('目前沒有需要你下載的檔案。' in page_txt)
            and ('waiting for 0 new requirement(s)' in run2))
        once()
        at(self.mp(missing['name']).is_dir() and len(reports) >= 3)

    def test_dry_run_protection_flags_and_shared_master_providers(self):
        self.catalog([self.parent(requires=[])])
        original = self.cb()
        original_files = set(self.ctx.profile_dir.iterdir())
        adapter = self.adapter({888: self.info(888, deps=[{'modId': 889}]), 889: self.info(889)})
        args = copy.copy(self.args)
        args.command, args.dry_run = ('requirements', True)
        orig_write = modops.write_text
        cache_path = self.pf('modops-requirements-cache.json')
        with po(modops, 'write_catalogue', se=AssertionError('catalogue write forbidden')), po(modops, 'write_text', se=lambda p,
            c: (ae(cache_path, Path(p)), orig_write(p, c))[1]), pm('builtins.print') as log:
            ae(0, modops.run_requirements_dry_run(args, adapter=adapter))
        at('DRY-RUN' in (out := str(log.call_args_list)) and 'would add' in out and (original == self.cb())
            and (set(self.ctx.profile_dir.iterdir()) - original_files == {cache_path}) and (not self.pf('modops-requirements.json').exists()))
        with self.assertRaisesRegex(_f0, 'requires --dry-run'):
            args.dry_run = False
            modops.run_requirements_dry_run(args, adapter=adapter)
        with po(modops, 'run_requirements_dry_run', 0) as runner:
            ae(0, modops.main(['requirements', '--dry-run', '--profile', self.ctx.profile, '--mo2', str(self.ctx.mo2), '--catalog',
                str(self.ctx.catalogue)]))
        runner.assert_called_once()
        names = {e['name']: e for e in _f1(modops.ROOT / 'config/modlist-catalog.json')['entries']}
        at(all((names[n].get('protected_framework') is True for n in _jt('["Community Shaders 2.0.6","PGPatcher 2.4.0","Sound Record Distributor 1.5.4","Base Object Swapper 3.5.0 1.7.99+","SkyPatcher 8.0.1","Ke'
            'yword Item Distributor 4.1.0 1.7.99+","FormList Manipulator 1.7.0.1","Description Framework 3.0.0","XP32 Maximum Skeleton Special Extend'
            'ed - XPMSSE","SKSE Menu Framework 3.23 1.7.104","Pandora Behaviour Engine v5.0.0-beta"]'))))
        self.setUp()
        overlay = (_0 := self.entry)('CHT - USSEP and Core Fixes', kind='translation', plugins=[(master := 'SharedUSSEP.esp')])
        base = _0('USSEP', kind='local', plugins=[master])
        child = _0('Dependent', kind='local', plugins=['Dependent.esp'])
        self.catalog([overlay, base, child])
        ae(['USSEP', 'CHT - USSEP and Core Fixes'], plk(requirements._master_providers([overlay, base, child], master, 1000, self.ctx,
            consumer='Dependent'), 'name'))
        for row in (overlay, base, child):
            for p in row['plugins']:
                self.write_plugin(row['name'], p, [master] if row is child else ())
        selected, report = self.audit()
        rec = next((r for r in report['parents'] if r['name'] == 'Dependent'))
        at({'USSEP', 'CHT - USSEP and Core Fixes', 'Dependent'} == plks(selected, 'name') and rec['state'] == 'SATISFIED'
            and ('USSEP' in [r['name'] for r in rec['requirements'] if r['evidence'] == 'TES4_HEADER'])
            and ((3, 0) == (len(self.aim(selected, report)), self.rb(report))))
        self.setUp()
        plugin = 'Shared.esp'
        for row in (rows_in := [_0('CHT Overlay', kind='translation', plugins=[plugin]), _0('Base A', kind='local', plugins=[plugin]),
            _0('Base B', kind='local', plugins=[plugin]), _0('Dependent', kind='local', plugins=['Dependent.esp'])]):
            for item in row['plugins']:
                self.write_plugin(row['name'], item, [plugin] if row['name'] == 'Dependent' else ())
        entries, report = self.aud_cat(rows_in)
        ain('Base A',
            [r['name'] for r in next((r for r in report['parents'] if r['name'] == 'Dependent'))['requirements'] if r['evidence'] == 'TES4_HEADER'])
        put(self.mp('Base A') / plugin, b'corrupt')
        at('Base A' not in (after := plk(self.aim(entries, report), 'name')) and 'Base B' in after and ('Dependent' in after)
            and (next((r for r in report['parents'] if r['name'] == 'Dependent'))['state'] != 'BLOCKED'))
        self.setUp()
        base = _0('Base Framework', kind='local', plugins=['Shared.esp'])
        overlay = _0('CHT Overlay', kind='translation', plugins=['Shared.esp'], requires=['Not Installed New Asset'])
        child = _0('Consumer', kind='local', plugins=['Child.esp'])
        for row in (base, overlay, child):
            for p in row['plugins']:
                self.write_plugin(row['name'], p, ['Shared.esp'] if row is child else ())
        ml, pl = self.set_profile(_jl('["+Base Framework","+CHT Overlay","+Consumer"]'), ['*Shared.esp', '*Child.esp'])
        at('+Base Framework' in (ml_txt := (ae(['CHT Overlay'], self.dwp([base, overlay, child])), rtxt(ml))[1]) and '-CHT Overlay' in ml_txt
            and ('+Consumer' in ml_txt) and (rtxt(pl) == '*Shared.esp\n*Child.esp\n'))

    def test_l4_m2_m3_dry_run_full_and_arrival(self):
        args = copy.copy(self.args)
        args.dry_run, args.full = (True, False)
        with po(requirements, 'audit',
            _jt('[[],{"summary":{"satisfied":0,"auto_added":0,"waiting_for_download":0,"blocked":1,"unverified_this_run":1,"keep_last_good":1},"auto_adde'
            'd":[],"parents":[{"name":"Installed Stable","state":"METADATA_FAILURE","action":"KEEP_LAST_GOOD","requirements":[]},{"name":"Unverified '
            'New","state":"REQUIREMENTS_UNVERIFIED_THIS_RUN","action":"SKIP_THIS_RUN","requirements":[]},{"name":"Proven Missing","state":"BLOCKED","'
            'action":"SKIP_THIS_RUN","blocking":["required DLC missing"],"requirements":[]}]}]')), po(requirements, 'deactivate_waiting_parents', []), pm('builtins.print') as out:
            ae(0, modops.run_requirements_dry_run(args))
        lines = [str(c.args[0]) for c in out.call_args_list]
        at(all((sum((pat in s
            or s.startswith(pat) for s in lines)) == 1 for pat in _jt('["would keep (metadata unavailable)","[requirements] would hold ","would skip (blocked: required DLC missing)"]')))
            and 'would keep 1, would hold 1, would skip 1' in '\n'.join(lines) and (not any(('would hold Installed Stable' in s for s in lines))))
        self.reset(self.nexus_rows(40))
        self.ctx.requirements_call_budget, cache_path, calls = (3, self.pf('modops-requirements-cache.json'), [])
        _f2(cache_path, mk('schema cursor full_cursor items', requirements.CACHE_SCHEMA, 37, 0, {}))
        chosen, report = self.aud(NexusGithubAdapter(nexus=lambda m: (calls.append(m), {'requirements': []})[1]), full=True, persist=False, cache_only=True)
        saved = self.cache()
        at((len(chosen), len(calls), *gv(report, 'fetched full_audit')) == _jt('[40,40,40,true]') and report['call_budget'] > 3 and (saved['cursor'] == 37)
            and (saved['full_cursor'] > 0))
        with po(modops, 'run_requirements_dry_run', 0) as runner:
            ae(0, modops.main(['requirements', '--dry-run', '--full', '--mo2', str(self.ctx.mo2), '--catalog', str(self.ctx.catalogue)]))
        at(runner.call_args.args[0].full)
        self.reset(self.nexus_rows(30))
        calls = []
        _, report = self.gql_audit(lambda q, _: (calls.append(q), (_ for _ in ()).throw(_f0('Nexus daily API quota exhausted')))[1], full=True)
        ae(_jt('[1,1,{}]'), (len(calls), report['metadata_failures'], self.cache()['items']))
        self.setUp()
        self.catalog([(parent := self.entry('Protected Framework', kind='local', plugins=['Framework.esm'], requires=['Requirement 889', 'Requirement 890'],
            protected_framework=True)), self.ne('Requirement 889', 889, 991, auto_requirement_of=['Protected Framework']),
            self.ne('Requirement 890', 890, 992, auto_requirement_of=['Protected Framework'])])
        self.mk(parent['name'])
        self.set_profile(_jl('["+Protected Framework","-Requirement 889","-Requirement 890"]'), ['*Framework.esm'])
        md(self.ctx.downloads)
        put(self.ctx.downloads / 'verified-889.zip', b'synthetic 889')
        entries = _f6(self.ctx)
        installs = []
        labels = []
        report = _jl('{"summary":{"satisfied":0,"auto_added":2,"waiting_for_download":2,"blocked":0}}')

        def install(ctx, item, archive, replace=False):
            installs.append(item['name'])
            md((f := (ctx.mo2 / 'mods' / item['name'])))
            _f2(f / '.modops-install.json', {'modid': item['modid'], 'fileid': item['fileid']})
        with _f5() as stack:
            self.go_stack(stack, install_one=po(modops, 'install_one', se=install),
                payload=po(modops, 'payload_report', se=lambda c, o, installed=(): (labels.extend(installed), [])[1]),
                write_profile=po(modops, 'write_profile', se=RuntimeError('reached')),
                watch=po(modops, '_nexus_watch_files', se=lambda c: list(c.downloads.iterdir())),
                hashes=po(modops, 'nexus_hash_batch', se=lambda hs: {k: _jl('[{"modId":889,"fileId":991}]') for k in hs}),
                audit=po(requirements, 'audit', (entries, report)), masters=po(requirements, 'audit_installed_masters', entries))
            with pm('builtins.print') as logger, self.assertRaises(RuntimeError):
                _f3(self.args)
        page = rtxt(self.ctx.downloads / 'modops-nexus-click.html')
        at((installs, labels) == _jt('[["Requirement 889"],["Requirement 889"]]')
            and 'waiting for 1 new requirement(s): Requirement 890' in str(logger.call_args_list) and ('mods/889?tab=files' not in page)
            and ('還要下載 <b>1</b> 個檔案' in page) and ('mods/890?tab=files' in page))

    def test_p1_to_p4_resolution_cycles_aliases_and_dry_run(self):
        _t0 = self.rsum
        _s0 = self.info
        _0 = self.node
        node = _0(889, 'Framework')
        adapter = NexusGithubAdapter()
        at(adapter.resolve(node)['modid'] == 889 and all((adapter.resolve(dict(node,
            modId=b)) is None for b in _jt('["0","-1","3.4",""," 889 ","１２３",false]'))))
        rows, report = self.audit({888: _s0(888, deps=[node])}, [self.entry('Framework', kind='local', modid=889), self.parent()])
        at((plks(rows, 'name'), _t0(report, 'blocked'), _t0(report, 'warned')) == ({'Framework', 'Parent'}, 0, 0) and 'CATALOGUE_MODID' in _jd(report)
            and ('requires' not in next((r for r in rows if r['name'] == 'Parent'))))
        self.setUp()
        address = self.ne('Address Library for SKSE Plugins', 32444, 990, requires=['Existing 0'])
        chain = [self.entry(f'Existing {i}', kind='local',
            requires=[f'Existing {i + 1}' if i < 4 else 'Address Library for SKSE Plugins']) for i in range(5)]
        rows, report = self.audit({888: _s0(888), 32444: _s0(32444, name='Address Library for SKSE Plugins')},
            [self.parent(requires=['Existing 0'])] + chain + [address])
        at((len(rows), _t0(report, 'blocked')) == (7, 0) and (not any(('requirement recursion beyond 3 levels' in str(i)
            or 'requirement cycle' in str(i) for i in report['parents'])))
            and (next((r for r in report['parents'] if r['name'] == 'Address Library for SKSE Plugins'))['state'] == 'SATISFIED'))
        self.setUp()
        self.mk('Parent')
        self.cp()
        before = self.cb()
        rows, report = self.audit({888: _s0(888, deps=[_0(998877, 'Unverified Optional')])})
        at((plk(rows, 'name'), _t0(report, 'blocked'), _t0(report, 'warned'), sub2(report, 'parents', 0)['state'], self.cb()) == (['Parent'], 0, 1,
            'REVIEW', before) and 'suggested Unverified Optional (Nexus 998877)' in _jd(report))
        self.setUp()
        aliases = [(266, 'Unofficial Skyrim Special Edition Patch - USSEP'), (120946, 'PGPatcher 2.4.0'), (43158, 'Lux'), (56095, 'Lux Orbis 4.5'),
            (37085, 'Embers XD')]
        catalogue = [self.entry(n, kind='local', modid=0) for _, n in aliases] + [self.entry('Open Animation Replacer 3.2.1', kind='local', modid=92109),
            self.entry('Pandora Behaviour Engine v5.0.0-beta', kind='github', modid=0),
            self.entry('Address Library for SKSE Plugins', kind='local', modid=32444), self.parent()]
        nodes = [_0(m, n.split(' 2.4.0')[0]) for m, n in aliases] + [_0(33746, 'Dynamic Animation Replacer'),
            _0(60033, 'Nemesis Unlimited Behavior Engine'), _0(987654, 'VR Address Library'), _0(30379, 'SKSE64')]
        md(self.ctx.game)
        put(self.ctx.game / 'skse64_loader.exe', b'offline fixture')
        rows, report = self.audit({888: _s0(888, deps=nodes)}, catalogue)
        txt = _jd((parent := next((r for r in report['parents'] if r['name'] == 'Parent'))))
        at((_t0(report, 'blocked'), _t0(report, 'warned'), len(rows)) == (0, 0, len(catalogue))
            and plk(parent['requirements'], 'state') == ['SATISFIED'] * len(nodes) and ('CATALOGUE_ALIAS' in txt) and ('ACTIVE_ALTERNATIVE' in txt)
            and ('GAME_ROOT_SKSE' in txt))
        self.setUp()
        self.mk('Parent')
        rows, report = self.aud_cat([self.parent(requires=['Missing Curated'])], {888: _s0(888, deps=[_0(998877, 'Optional Nexus')])})
        at((rows, _t0(report, 'blocked'), sub2(report, 'parents', 0)['state']) == _jt('[[],1,"BLOCKED"]') and 'CURATED' in _jd(report)
            and ('named catalogue requirement missing' in _jd(report)))
        self.rp()
        args = copy.copy(self.args)
        args.dry_run, args.full = (True, False)
        with po(requirements, 'deactivate_waiting_parents', []), pm('builtins.print') as log:
            ae(0, modops.run_requirements_dry_run(args, adapter=self.adapter({888: _s0(888, deps=[_0(998877, 'Unavailable Nexus')])})))
        lines = [str(c.args[0]) for c in log.call_args_list]
        at(len((counts := [s for s in lines if 'dry-run classes:' in s])) == 1
            and 'would keep 0, would hold 0, would skip 0, would warn 1, would add 0' in counts[0]
            and (sum((s.startswith('[requirements] would warn Parent') for s in lines)) == 1) and ('METADATA_FAILURE' in '\n'.join(lines)))

    def test_q1_to_q4_installed_masters_and_cli_drift(self):
        _t2 = self.aim
        _t1 = self.aud_cat
        _t0 = self.rsum
        (_0 := self.write_plugin)('Katana', 'KatanaPatch.esp', ['Katana.esp'])
        _0('Katana', 'Katana.esp')
        rows, report = _t1([(_1 := self.entry)('Katana', kind='local', plugins=['KatanaPatch.esp'])])
        mrows = next((x for x in report['parents'] if x['name'] == 'Katana'))['requirements']
        at((plk(rows, 'name'), _t0(report, 'blocked')) == _jt('[["Katana"],0]')
            and _jt('["TES4_HEADER","INSTALLED_SELF","Katana.esp"]') in [gv(x, 'evidence action name') for x in mrows] and ('requires' not in rows[0])
            and ((plk(_t2(rows, report), 'name'), _t0(report, 'blocked')) == _jt('[["Katana"],0]')))
        self.setUp()
        overlay = _1('CHT - Lux Overlay', kind='translation', plugins=[(master := 'Lux - Nebarra Follower.esp')])
        source = _1('Lux - Patch Hub', kind='local', plugins=[])
        consumer = _1('Nebarra Patch', kind='local', plugins=['NebarraPatch.esp'])
        _0(overlay['name'], master)
        _0(source['name'], master)
        _0(consumer['name'], 'NebarraPatch.esp', [master])
        rows, report = _t1([overlay, source, consumer])
        owners = [r['name'] for r in next((x for x in report['parents'] if x['name'] == 'Nebarra Patch'))['requirements'] if r['action'] == 'INSTALLED_OWNER']
        at((len(rows), _t0(report, 'blocked')) == (3, 0) and source['name'] in owners and (overlay['name'] not in owners)
            and ((len(_t2(rows, report)), _t0(report, 'blocked')) == (3, 0)))
        self.setUp()
        item = _1('Game Dependent', kind='local', plugins=['Mod.esp'])
        md(self.ctx.game / 'Data')
        put(self.ctx.game / 'Data/RareGameMaster.esm', b'fixture')
        _0(item['name'], 'Mod.esp', ['RareGameMaster.esm'])
        rows, report = _t1([item])
        at((len(rows), _t0(report, 'blocked')) == (1, 0) and 'GAME_DATA' in _jd(report) and (len(_t2(rows, report)) == 1))
        self.setUp()
        a = _1('Khajiit Will Follow', kind='local', plugins=['A.esp'])
        b = _1('Forgotten City Patch', kind='local', plugins=['B.esp'])
        _0(a['name'], 'A.esp', ['B.esp'])
        _0(b['name'], 'B.esp', ['A.esp'])
        rows, report = _t1([a, b])
        at((plks(rows, 'name'), _t0(report, 'blocked')) == ({'Khajiit Will Follow', 'Forgotten City Patch'}, 0)
            and 'dependency unavailable or cyclic' not in _jd(report) and all((p['state'] == 'SATISFIED'
            and any((r['action'] == 'INSTALLED_OWNER' for r in p['requirements'])) for p in report['parents']))
            and ((len(_t2(rows, report)), _t0(report, 'blocked')) == (2, 0)))
        self.setUp()
        path = _0((gen := _1('PGPatcher Output', kind='generated', plugins=['PGPatcher.esp']))['name'], 'PGPatcher.esp', ['NotBuiltYet.esp'])
        rows, report = _t1([_1('Sky Sync', kind='local', requires=['PGPatcher Output']), gen])
        gen_rep = next((r for r in report['parents'] if r['name'] == 'PGPatcher Output'))
        at((plks(rows, 'name'), _t0(report, 'blocked'), _t0(report, 'warned')) == ({'PGPatcher Output', 'Sky Sync'}, 0, 1) and gen_rep['state'] == 'REVIEW'
            and any((r['action'] == 'REGENERATE' for r in gen_rep['requirements']))
            and ((len(_t2(rows, report)), _t0(report, 'blocked'), _t0(report, 'warned')) == _jt('[2,0,1]')))
        path.unlink()
        self.pf('modops-requirements-cache.json').unlink(missing_ok=True)
        rows2, report2 = self.audit()
        at((len(rows2), _t0(report2, 'blocked'), len(_t2(rows2, report2))) == _jt('[2,0,2]')
            and any(('regenerate' in str(r.get('reason')) for r in sub2(report2, 'parents', 0)['requirements'] + sub2(report2, 'parents',
            1)['requirements'])))
        self.setUp()
        _0('Disabled Provider', 'Required.esm')
        _0('Consumer', 'Consumer.esp', ['Required.esm'])
        rows, report = _t1([_1('Disabled Provider', kind='local', enabled=False, plugins=[]), _1('Consumer', kind='local', plugins=['Consumer.esp'])])
        at((rows, _t0(report, 'blocked')) == ([], 1) and 'missing master with no enabled eligible provider' in _jd(report))
        self.setUp()
        report = _jl('{"parents":[{"name":"Installed","state":"METADATA_FAILURE","action":"KEEP_LAST_GOOD"},{"name":"Deferred","state":"REQUIREMENTS_UNVERIFIE'
            'D_THIS_RUN","action":"SKIP_THIS_RUN"},{"name":"Blocked","state":"BLOCKED","action":"SKIP_THIS_RUN","blocking":["missing hard master"]},{'
            '"name":"Generated","state":"REVIEW","action":"WARN","requirements":[{"state":"REVIEW","reason":"regenerate: missing master"}]}],"summary'
            '":{"satisfied":0,"auto_added":1,"waiting_for_download":1,"blocked":1,"unverified_this_run":1,"warned":1,"keep_last_good":1,"reenabled":0'
            '},"auto_added":[{"name":"New","required_by":"Parent"}]}')
        args = copy.copy(self.args)
        args.dry_run, args.full = (True, False)
        with po(requirements, 'audit', ([], report)), po(requirements, 'deactivate_waiting_parents', []), pm('builtins.print') as logs:
            ae(0, modops.run_requirements_dry_run(args))
        lines = [str(c.args[0]) for c in logs.call_args_list]
        at([s for s in lines if 'dry-run classes:' in s] == ['[requirements] dry-run classes: would keep 1, would hold 1, would skip 1, would warn 1, would add 1'] and all((sum((phrase in line for line in lines)) == 1 for phrase in _jt('["would add New","would keep (metadata unavailable) Installed","would hold Deferred","would skip (blocked: missing hard master)","would '
            'warn Generated"]'))))
        (invalid := copy.deepcopy(report))['summary']['warned'] = 0
        with po(requirements, 'audit', ([], invalid)), pm('builtins.print'), self.assertRaisesRegex(_f0, 'dry-run class/summary mismatch: warned'):
            modops.run_requirements_dry_run(args)

    def test_r1_n1_r2_and_fix9_aliases_fomod_and_disabled_plugins(self):
        _t1 = self.parent
        _t0 = self.rsum
        _0 = self.info
        _1 = self.entry
        _4 = self.node
        self.cp()
        self.mk('Parent')
        before = (_5 := self.cb)()
        fetched = []
        responses = {888: _0(888, deps=[_4(889, 'Requirement 889')]), 889: _0(889)}
        rows, report = self.aud(NexusGithubAdapter(nexus=lambda m: (fetched.append(m), copy.deepcopy(responses[m]))[1],
            contents=lambda *_: ['Textures/synthetic.dds']))
        at((fetched, plk(rows, 'name'), _t0(report, 'auto_added'), _t0(report, 'blocked'), _t0(report, 'warned'), _5()) == ([888], ['Parent'], 0, 0, 1,
            before) and 'suggested Requirement 889 (Nexus 889)' in _jd(report) and ('catalogue_backup' not in report)
            and (889 not in [e.get('modid') for e in self.entries()]))
        (_3 := self.setUp)()
        rows, report = self.audit({888: _0(888, deps=[_4(889, 'Requirement 889')]), 889: _0(889)})
        _eq(1, 0, {888, 889}, [next((r for r in rows if r['modid'] == 889))['name']], ['Parent'], _t0(report, 'auto_added'), _t0(report, 'warned'),
            plks(rows, 'modid'), next((r for r in rows if r['modid'] == 888))['requires'],
            next((r for r in rows if r['modid'] == 889))['auto_requirement_of'])
        self.reset([_1('Base Target', kind='local', plugins=[]), _t1(name='New Patch', patch_for=['Base Target'])])
        before = _5()
        fetched = []
        rows, report = self.aud(NexusGithubAdapter(nexus=lambda m: (fetched.append(m), _0(m, deps=[_4(889, 'Requirement 889')] if m == 888 else []))[1]))
        at((fetched, _t0(report, 'auto_added'), _t0(report, 'warned'), plks(rows, 'name'), _5()) == ([888], 0, 1, {'Base Target', 'New Patch'}, before)
            and 'patch hub, REVIEW only' in _jd(report))
        for patch_name, deps in (('New Mod', [_4(m, f'Optional {m}') for m in range(889, 895)]), ('Named Patch Hub', [_4(889, 'Optional 889')])):
            with self.subTest(patch_name=patch_name):
                self.pf('modops-requirements-cache.json').unlink(missing_ok=True)
                self.catalog([_t1(name=patch_name)])
                before = _5()
                attempted = []
                rows, report = self.aud(NexusGithubAdapter(nexus=lambda m: (attempted.append(m), _0(m, deps=deps if m == 888 else []))[1]))
                at((attempted, _t0(report, 'auto_added'), _t0(report, 'warned'), plk(rows, 'name'), _5()) == ([888], 0, 1, [patch_name], before)
                    and 'catalogue_backup' not in report and all((req['state'] == 'REVIEW' for req in sub2(report, 'parents', 0)['requirements'])))
        _3()
        at(3038 in (behavior := next((g for g in _f1(modops.ROOT / 'config/modops-rules.json')['exclusive_groups'] if g['group'] == 'behaviour-engine')))['modids']
            and 'Pandora Behaviour Engine' in behavior['mod_names'] and (set(sub2(requirements._KNOWN_ALTERNATIVES, 1, 'modids')) == {3038, 60033}))
        rows, report = self.audit({888: _0(888, deps=[_4(3038, 'FNIS SE')])}, [_1('Pandora Behaviour Engine v5.0.0-beta', kind='local', modid=0), _t1()])
        _eq(0, 0, {'Pandora Behaviour Engine v5.0.0-beta', 'Parent'}, 'ACTIVE_ALTERNATIVE', _t0(report, 'auto_added'), _t0(report, 'warned'),
            plks(rows, 'name'), sub2(next((r for r in report['parents'] if r['name'] == 'Parent')), 'requirements', 0)['action'])
        for name in _jl('["powerofthree\'s Tweaks VR","Base Object Swapper VR","VR","Skyrim VR","Standalone VR Plugin","VR-only combat fix"]'):
            with self.subTest(name=name):
                at(requirements._different_runtime(name), name)
        for name in _jl('["vray renderer","VROverhaul","overdrive","NVram Fix","vroom","PowerObjectSaver"]'):
            with self.subTest(name=name):
                af(requirements._different_runtime(name), name)
        _3()
        rows, report = self.audit({888: _0(888, deps=[_4(889, 'Base Object Swapper VR')]), 889: _0(889)})
        at((plk(rows, 'name'), _t0(report, 'auto_added'), _t0(report, 'warned')) == _jt('[["Parent"],0,1]') and 'other-runtime (VR/LE)' in _jd(report))
        _3()
        (_2 := self.write_plugin)('FOMOD Parent', 'Declared.esp')
        _2('FOMOD Parent', 'FOMOD-Choice.esp', ['ActuallyMissing.esm'])
        selected, report = self.aud_cat([_1('FOMOD Parent', kind='local', plugins=['Declared.esp'])])
        at((plk(selected, 'name'), _t0(report, 'blocked'), self.aim(selected, report)) == _jt('[["FOMOD Parent"],0,[]]')
            and (_t0(report, 'blocked'), sub2(report, 'parents', 0)['state']) == (1, 'BLOCKED')
            and any((r['name'] == 'ActuallyMissing.esm' and r['evidence'] == 'INSTALLED_TES4'
            and (r['state'] == 'UNRESOLVABLE') for r in sub2(report, 'parents', 0)['requirements'])) and sub2(self.entries(), 0, 'enabled'))
        _3()
        _2('Source', 'HiddenMaster.esm')
        _2('FOMOD Parent', 'FOMOD-Choice.esp', ['HiddenMaster.esm'])
        selected, report = self.aud_cat([_1('Source', kind='local', plugins=[]), _1('FOMOD Parent', kind='local', plugins=[])])
        at((_t0(report, 'blocked'), plks(self.aim(selected, report), 'name')) == (0, {'Source', 'FOMOD Parent'})
            and any((r['name'] == 'HiddenMaster.esm'
            and r['action'] == 'ENABLED_MOD' for r in next((r for r in report['parents'] if r['name'] == 'FOMOD Parent'))['requirements'])))
        _3()
        self.mk('Parent')
        self.catalog([_1('Framework', kind='local', modid=889, auto_requirement_of=['Another Parent']), _t1()])
        before = _5()
        rows, report = self.aud(self.adapter({888: _0(888, deps=[_4(889, 'Framework')])}))
        _eq({'Framework', 'Parent'}, 0, 0, before, plks(rows, 'name'), _t0(report, 'warned'), _t0(report, 'auto_added'), _5())
        _3()
        owner = _1('Owner', kind='local', plugins=['OwnerMain.esp', 'OwnerOptional.esp'], disabled_plugins=['owneroptional.esp'])
        _2('Owner', 'OwnerMain.esp')
        _2('Owner', 'OwnerOptional.esp', ['AbsentMaster.esp'])
        installed = requirements._installed_master_index(self.ctx, [owner], 1000)
        entries, report = self.aud_cat([owner])
        at('ownermain.esp' in installed and 'owneroptional.esp' not in installed
            and ((plk(entries, 'name'), _t0(report, 'blocked'), plk(self.aim(entries, report), 'name'),
            _t0(report, 'blocked')) == _jt('[["Owner"],0,["Owner"],0]')) and ('AbsentMaster.esp' not in _jd(report)) and sub2(self.entries(), 0, 'enabled'))
        _3()
        owner = _1('Owner', kind='local', plugins=['OwnerMain.esp', 'HiddenMaster.esm'], disabled_plugins=['HiddenMaster.esm'])
        consumer = _1('Consumer', kind='local', plugins=[])
        _2('Owner', 'OwnerMain.esp')
        _2('Owner', 'HiddenMaster.esm')
        _2('Consumer', 'FomodSelected.esp', ['HiddenMaster.esm'])
        entries, report = self.aud_cat([owner, consumer])
        at('hiddenmaster.esm' not in requirements._installed_master_index(self.ctx, [owner, consumer], 1000)
            and requirements._master_providers([owner, consumer], 'HiddenMaster.esm', 1000, self.ctx) == []
            and ((len(entries), plk(self.aim(entries, report), 'name'), _t0(report, 'blocked')) == _jt('[2,["Owner"],1]'))
            and any((r['name'] == 'HiddenMaster.esm'
            and r['state'] == 'UNRESOLVABLE' for r in next((r for r in report['parents'] if r['name'] == 'Consumer'))['requirements'])))
        catalogue = _f1(modops.ROOT / 'config/modlist-catalog.json')['entries']
        for name, (alias, repo) in {'Keyword Item Distributor 4.1.0 1.7.99+': (55728, 'powerof3/Keyword-Item-Distributor'),
            'Frozen Electrocuted Combustion 6.1.3 1.7.99+': (3532, 'powerof3/FEC'), 'Pandora Behaviour Engine v5.0.0-beta': (133232,
            'Monitor221hz/Pandora-Behaviour-Engine-Plus'), 'Faster HDT-SMP': (57339, 'alandtse/hdtSMP64')}.items():
            with self.subTest(name=name):
                _eq([alias], 0, 'github' if repo is not None else 'local', repo,
                    (entry := next((e for e in catalogue if e['name'] == name)))['nexus_alias_modids'], entry.get('modid', 0), entry['kind'],
                    entry.get('repo'))
        ae(4, sum((bool(e.get('nexus_alias_modids')) for e in catalogue)))
        _3()
        aliases = [(55728, 'Keyword Item Distributor (KID)'), (3532, 'Frozen Electrocuted Combustion'), (133232, 'Pandora Behaviour Engine Plus'),
            (57339, 'FSMP - Faster HDT-SMP')]
        rows, report = self.audit({888: _0(888, deps=[_4(m, lbl) for m, lbl in aliases])},
            [_1(f'Existing {mid}', kind='local', modid=0, nexus_alias_modids=[mid]) for mid, _ in aliases] + [_t1()])
        parent = next((r for r in report['parents'] if r['name'] == 'Parent'))
        at((len(rows), _t0(report, 'blocked'), _t0(report, 'auto_added'), _t0(report, 'warned')) == _jt('[5,0,0,0]')
            and (plk(parent['requirements'], 'action'), plks(parent['requirements'], 'modid')) == (['CATALOGUE_ALIAS'] * len(aliases),
            {m for m, _ in aliases}) and ('requires' not in next((r for r in rows if r['name'] == 'Parent'))))

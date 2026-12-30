import json, os, struct, tempfile, unittest, zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase as TC, mock
from fixture import FakeMO2, modops, pm, po, put, rbytes, rjson, wjson, md, ae, at
import modops_vfs_engine as tx
from modops_vfs_engine import texture_summary as summary, texture_qa, texture_slots
_jl, _sp = json.loads, struct.pack
def _err(e): raise e

def _at(d, p):
    for k in p.split('.'):
        d = d[int(k)] if isinstance(d, (list, tuple)) else k[:-1] in d if k.endswith('!') else d.get(k[:-1]) if k.endswith('?') else d[k]
    return d

def _pk(d, ks):
    return [_at(d, k) for k in ks.split()]

def _ck(d, ks, exp):
    ae(_jl(exp) if isinstance(exp, str) else list(exp), _pk(d, ks))

def fake_bsa(folder, members):
    names = b''.join(m.encode('utf-8') + b'\x00' for m in members)
    cursor = 36 + 24 + 1 + len((directory := folder.replace('/', '\\').encode('utf-8') + b'\x00')) + 16 * len(members) + len(names)
    records = []
    for blob in (payload := [b'file-content'] * len(members)):
        records.append(_sp('<QII', 0, len(blob), cursor))
        cursor += len(blob)
    return _sp('<4s8I', b'BSA\x00', 105, 36, 3, 1, len(members), 0, len(names), 0) + _sp('<QIIQ', 0, len(members), 0, 0) + bytes(
        [len(directory)]) + directory + b''.join(records) + names + b''.join(payload)

length_prefixed = lambda value: _sp('<I', len((b := value.encode('cp1252') if isinstance(value, str) else value))) + b
_tbl = lambda *ps: _sp('<I', len(ps)) + b''.join(map(length_prefixed, ps))
_nif = lambda *ps: b'BSShaderTextureSet\x00' + _tbl(*ps)

def proper_nif_fixture(raw):
    if b'BSShaderTextureSet\x00' in raw:
        rem = raw.partition(b'BSShaderTextureSet\x00')[2]
        if len(rem) >= 4 and 1 <= int.from_bytes(rem[:4], 'little') <= 16:
            return raw
    return b''.join(length_prefixed(p) if p.lower().endswith(b'.dds') else p + b'\x00' for p in raw.replace(b'\\0', b'\x00').split(b'\x00') if p)

class TextureSmoke(FakeMO2, TC):

    def setUp(self):
        super().setUp()
        md(self.ctx.profile_dir)

    def add(self, mod, mesh='meshes/clutter/bucket02b.nif', raw=None):
        put(self.mp(mod) / mesh, proper_nif_fixture(raw if raw is not None else b'BSShaderTextureSet\x00textures\\clutter\\Bucket02.dds\x00'))
        return self.entry(mod)

    def _qa(self, *a, **k):
        return texture_qa(self.ctx, *a, **k)

    def _put(self, mod, rel, data=b'x'):
        return put(self.mp(mod) / rel, data)

    def test_allowlists_and_exact_mod_mesh_matching(self):
        qa, ad, mesh, allowed = self._qa, self.add, 'meshes/photomode/fullscreen01.nif', b'textures\\screenshots\\screenshot_0.dds'
        r1 = qa([ad('Photo Mode 3.0.4 1.7.99+', mesh=mesh, raw=allowed)])
        _ck(r1, 'missing_count purple_count allowed_count rows.0.status rows.0.textures', '[0,0,1,"ALLOWED",["textures/screenshots/screenshot_0.dds"]]')
        at('runtime-generated screenshot' in r1['rows'][0]['reason'])
        _ck(qa([ad('Wrong Photo Mod', mesh=mesh, raw=allowed)]), 'missing_count allowed_count', '[1,0]')
        (self.mp('Wrong Photo Mod') / mesh).unlink()
        rep = qa([ad('Photo Mode 3.0.4 1.7.99+', mesh=mesh, raw=allowed + b'\x00textures\\screenshots\\unrelated_missing.dds')])
        ae((1, 1, ['textures/screenshots/unrelated_missing.dds']),
           (rep['allowed_count'], rep['missing_count'], next(r['textures'] for r in rep['rows'] if r['status'] == 'MISSING_TEXTURE')))
        r6 = qa([ad('Emissive Gemstones 1.0 - Subtle', mesh='meshes/emissivegemstonesnothing.nif',
            raw=b'BSShaderTextureSet\x00' + b'\x00'.join(('textures\\clutter\\skyking\\' + p).encode('ascii')
                for p in 'potionliquid_g.dds potionliquid_n.dds potionliquidpink.dds skooma.dds skooma_em.dds skooma_n.dds'.split()) + b'\x00')])
        _ck(r6, 'missing_count purple_count allowed_count', '[0,0,6]')
        ae((6, {'ALLOWED'}), (len(r6['rows']), {r['status'] for r in r6['rows']}))

    def test_ascii_pbr_priority_archive_ba2_and_elsopa(self):
        qa = self._qa
        row = self.add('Sopa',
            raw=b'BSShaderTextureSet\x00textures\\clutter\\Have.dds\x00BSEffectShaderProperty\x00textures\\clutter\\Gone_n.dds\x00textures\\pbr\\Normal.dds\x00')
        self._put('Sopa', 'textures/clutter/have.DDS')
        self._put('Sopa', 'textures/pbr/normal.dds')
        _ck(qa([row]), 'missing_count unverified_count rows.0.textures', '[1,0,["textures/clutter/gone_n.dds"]]')
        ae(['textures/clutter/gone_n.dds'], sorted({s['path'] for s in texture_slots(length_prefixed(b'textures\\clutter\\Gone_n.dds'))}))
        hi = self.add('Higher', raw=b'textures\\clutter\\Source.dds\x00')
        self._put('Lower', 'textures/clutter/SOURCE.dds', b'texture')
        put(self.pf('modlist.txt'), '+Higher\n+Lower\n')
        ae(0, qa([hi, self.entry('Lower')])['missing_count'])
        put(self.game / 'Data/Skyrim - Textures.bsa', fake_bsa('textures/clutter', ['bucket02.dds']))
        _ck(qa([self.add('Shader', raw=b'textures\\clutter\\bucket02.dds\x00')]), 'missing_count archive_unverified', '[0,[]]')
        (r_act := self.add('Shader2', raw=b'textures\\clutter\\shiny.dds\\0'))['plugins'] = ['Shader.esp']
        put(self.mp('Shader2/Shader.bsa'), fake_bsa('textures/clutter', ['shiny.dds']))
        for ptxt, exp in _jl('[["Shader.esp\\n",1],["*Shader.esp\\n",0]]'):
            put(self.pf('plugins.txt'), ptxt)
            ae(exp, qa([r_act])['missing_count'])
        row2 = self.add('Shader3', raw=b'textures\\clutter\\unknown.dds\x00')
        alien = put(self.mp('Shader3/Alien.ba2'), b'BTDX' + bytes(50))
        _ck(qa([row2]), 'missing_count unverified_count archive_unverified.0.reason', '[0,1,"BA2_UNVERIFIED"]')
        alien.unlink()
        put(self.game / 'Data/Broken.bsa', b'bad')
        _ck(qa([row2]), 'unverified_count rows.0.status', '[1,"UNVERIFIED"]')
        self.setUp()
        el = self.add('ElSopa - High Quality Buckets SE 1.1', raw=b'textures\\clutter\\Bucket02.dds\x00textures\\clutter\\Bucket02_n.dds\x00')
        put(self.game / 'Data/Skyrim - Meshes.bsa', fake_bsa('meshes/clutter', ['bucket02b.nif']))
        rep2 = qa([el])
        _ck(rep2, 'missing_count rows.0.textures rows.0.vanilla_mesh rows.0.severity',
            '[1,["textures/clutter/bucket02.dds","textures/clutter/bucket02_n.dds"],"meshes/clutter/bucket02b.nif","PURPLE"]')
        at('exclude_files' in rep2['rows'][0]['suggestion'] and '[textures] purple 1' in summary(rep2))

    def test_time_budget_winner_overwrite_and_slot_detection(self):
        qa, ad = self._qa, self.add
        high = ad('High', raw=b'textures\\clutter\\missing.dds')
        mid = ad('Mid', mesh='meshes/clutter/mid.nif', raw=b'textures\\clutter\\fine.dds')
        low = ad('Low', mesh='meshes/clutter/low.nif', raw=b'textures\\clutter\\other.dds')
        put(self.pf('modlist.txt'), '+High\n+Mid\n+Low\n')
        clock, orig = {'value': 0.0}, tx.texture_slots
        with po(tx, 'texture_slots', se=lambda raw: ((res := orig(raw)), clock.__setitem__('value', 11.0), res)[0]), pm('builtins.print') as pr:
            rep = qa([high, mid, low], budget_seconds=10, clock=lambda: clock['value'], progress_every=1)
        _ck(rep, 'status scanned_meshes rows.0.mod mods_not_reached', '["PARTIAL_TIME_LIMIT",1,"High",["Low","Mid"]]')
        at(pr.call_count >= 1 and (early := qa([high], budget_seconds=0))['status'] == 'PARTIAL_TIME_LIMIT' and 'High' in early['mods_not_reached'])
        self.setUp()
        lower, upper = ad('Low', raw=b'textures\\clutter\\low_missing.dds\x00'), ad('High', raw=b'textures\\clutter\\high_missing.dds\x00')
        put(self.pf('modlist.txt'), '+High\n+Low\n')
        r = qa([lower, upper])
        _ck(r, 'winner_count loser_count scanned_meshes rows.0.textures', '[1,1,1,["textures/clutter/high_missing.dds"]]')
        ae(['High'], [x['mod'] for x in r['rows']])
        put(self.mo2 / 'overwrite/meshes/clutter/bucket02b.nif', length_prefixed(b'textures\\clutter\\overwrite_n.dds'))
        _ck(qa([lower, upper]), 'rows.0.mod rows.0.severity rows.0.suggestion!', '["OVERWRITE","DEGRADED",false]')
        self.setUp()
        slots = texture_slots((dn := _nif(b'textures\\clutter\\bucket_n.dds', b'textures\\clutter\\missing_normal.dds')))
        at([r['slot'] for r in slots] == [0, 1] and all(r['method'] == 'NISTRING' for r in slots))
        ae('PURPLE', qa([(entry := ad('Slots', raw=dn))])['rows'][0]['severity'])
        put(self.mp('Slots/meshes/clutter/bucket02b.nif'), _nif(b'', b'textures\\clutter\\only_n.dds'))
        sec = qa([entry])
        ae(('DEGRADED', [1]), (sec['rows'][0]['severity'], [s['slot'] for s in sec['rows'][0]['texture_details']]))
        fuzzy = texture_slots(length_prefixed(b"textures\\KS Hairdo's\\Hair&curl_n.dds"))
        ae((["textures/ks hairdo's/hair&curl_n.dds"], 'LENGTH_PREFIXED'), ([r['path'] for r in fuzzy], fuzzy[0]['method']))
        for i, (mesh, reason) in enumerate(_jl((
            '[["meshes/dyndolod/lod/templ.nif","LOD_RESOURCE"],["meshes/enderal/lod/build.nif","LOD_RESOURCE"],'
            '["meshes/lod/rocks/a.nif","LOD_RESOURCE"],["meshes/calientetools/bodyslide/shapedata/shape.nif","BODYSLIDE_SHAPE_DATA"],'
            '["meshes/creationclub/Asvsse001/refit.nif","CREATION_CLUB_NOT_ACTIVE"],["meshes/shadertests/debug.nif","SHADER_TEST"],'
            '["meshes/_pgpatcher_dups/original.nif","PGPATCHER_DUPLICATE"]]'
        ))):
            with self.subTest(mesh=mesh):
                _ck(qa([ad(f'Resource{i}', mesh=mesh, raw=b'textures\\clutter\\missing.dds')]),
                    'rows.0.severity rows.0.unreachable_reason rows.0.suggestion!', ['UNREACHABLE', reason, False])
        cc = ad('ActiveCC', mesh='meshes/creationclub/Asvsse001/refit.nif', raw=b'textures\\clutter\\missing.dds')
        put(self.pf('plugins.txt'), '*ccAsvsse001.esm\n')
        ae('PURPLE', qa([cc])['rows'][0]['severity'])

    def test_pgpatcher_source_provenance_and_allowlist(self):
        qa, pf, ad = self._qa, self.pf, self.add
        base, gen = ad('Original', raw=b'textures\\clutter\\one.dds'), ad('PGPatcher Output', raw=b'textures\\clutter\\two.dds')
        put(pf('modlist.txt'), '+PGPatcher Output\n+Original\n')
        _ck(qa([base, gen]), 'rows.0.mod rows.0.source_mod rows.0.suggestion!', '["PGPatcher Output","Original",false]')
        self.setUp()
        photo, mesh, raw = 'Photo Mode 3.0.4 1.7.99+', 'meshes/photomode/fullscreen01.nif', b'textures\\screenshots\\screenshot_0.dds'
        gen2, src = ad('PGPatcher Output', mesh=mesh, raw=raw), self.entry(photo, plugins=['PhotoMode.esp'])
        put(pf('modlist.txt'), f'+PGPatcher Output\n+{photo}\n')
        self._put(photo, 'PhotoMode.bsa', fake_bsa('meshes/photomode', ['fullscreen01.nif']))
        put(pf('plugins.txt'), '*PhotoMode.esp\n')
        _ck(qa([gen2, src]), 'allowed_count purple_count rows.0.source_mod', [1, 0, photo])
        (self.mp(photo) / 'PhotoMode.bsa').unlink()
        ad(photo, mesh=mesh, raw=raw)
        _ck(qa([gen2, src]), 'allowed_count purple_count', '[1,0]')
        ad(photo, mesh=mesh, raw=b'textures\\screenshots\\fixed.dds')
        _ck(qa([gen2, src]), 'allowed_count purple_count', '[0,1]')
        ad(photo, mesh=mesh, raw=raw)
        ad('PGPatcher Output', mesh=mesh, raw=b'textures\\screenshots\\unlisted.dds')
        ae(1, qa([gen2, src])['purple_count'])
        self.setUp()
        gen3 = ad('PGPatcher Output', mesh='meshes/zz/one.nif', raw=b'textures\\clutter\\missing.dds')
        for n in ('Alpha', 'Zed'):
            self._put(n, f'{n}.bsa', fake_bsa('meshes/zz', ['one.nif']))
        put(pf('modlist.txt'), '+PGPatcher Output\n+Zed\n+Alpha\n')
        put(pf('plugins.txt'), '*Alpha.esp\n*Zed.esp\n')
        ae('Zed', qa([gen3, self.entry('Alpha', plugins=['Alpha.esp']), self.entry('Zed', plugins=['Zed.esp'])])['rows'][0]['source_mod'])
        self.setUp()
        row = next(r for r in rjson(Path(__file__).resolve().parents[1] / 'config/texture-qa-allowlist.json')['entries'] if r['mod'].startswith('Shirley'))
        raw_s = row['texture'].replace('/', '\\').encode()
        put(pf('modlist.txt'), '+PGPatcher Output\n+Unrelated Mod\n')
        _ck(qa([ad('PGPatcher Output', mesh=row['mesh'], raw=raw_s), ad('Unrelated Mod', mesh=row['mesh'], raw=raw_s)]),
            'allowed_count purple_count', '[0,1]')

    def test_go_advisory_and_exclusions_lifecycle(self):
        base = self.add('Broken')
        for label, prep, etype in (('game-none', lambda: setattr(self.ctx, 'game', None), 'ValueError'),
                                   ('bsa-throws', lambda: put(self.game / 'Data/Broken.bsa', b'header'), 'RuntimeError'),
                                   ('non-utf8-plugins', lambda: put(self.pf('plugins.txt'), b'\x81\x8d\x8f\x90\x9d'), 'ValueError')):
            with self.subTest(label=label):
                self.ctx.game = self.game
                (self.game / 'Data/Broken.bsa').unlink(missing_ok=True)
                self.pf('plugins.txt').unlink(missing_ok=True)
                prep()
                with po(tx, 'bsa_inventory', **({'side_effect': RuntimeError('synthetic BSA failure')} if label == 'bsa-throws' else {})), \
                     pm('builtins.print') as pr:
                    rep = modops.run_texture_qa(self.ctx, [base])
                ae(('ERROR', etype, 'ERROR'), (rep['status'], rep['error_type'], rjson(self.pf('modops-textures.json'))['status']))
                at(any('[textures] QA skipped:' in str(c) for c in pr.call_args_list))
        self.ctx.game = self.game
        (self.game / 'Data/Broken.bsa').unlink(missing_ok=True)
        self.pf('plugins.txt').unlink(missing_ok=True)
        with po(modops, 'write_json', se=OSError('profile is read only')):
            ae('ERROR', modops.run_texture_qa(self.ctx, [base])['status'])
        self.setUp()
        entry = self.entry('Assets', kind='direct', plugins=['Main.esp'], required_files=['meshes/mandatory.nif'])
        for forbidden in _jl('["main.ESP","meshes/mandatory.nif","archive.bsa","container.BA2","Data/Engine.dll","scripts/foo.pex","anything.esm","extra.esl"]'):
            with self.subTest(path=forbidden):
                entry['exclude_files'] = [forbidden]
                with self.assertRaisesRegex(modops.ModopsError, 'INVALID_EXCLUDE_FILES'):
                    modops.normalized_exclusions(entry)
        entry['exclude_files'] = ['meshes/optional.nif', 'optional.esp']
        ae(entry['exclude_files'], modops.normalized_exclusions(entry))
        with po(Path, 'rglob', se=AssertionError('unexpected scan')):
            ae([], modops._remove_excluded_files(self.base, {'exclude_files': []}))
        with zipfile.ZipFile((arch := self.base / 'assets.zip'), 'w') as z:
            z.writestr('Data/meshes/clutter/bucket02b.nif', b'bad')
            z.writestr('Data/meshes/clutter/bucket01.nif', b'good')
        row = self.entry('Buckets', kind='direct', archive=arch.name)
        inst = lambda replace=True: modops.install_one(self.ctx, row, arch, replace=replace)
        req = lambda: modops.requires_install(self.ctx, row)
        at(inst(False) and not req())
        row['exclude_files'] = ['MESHES/clutter/bucket02b.nif']
        at(req())
        inst()
        folder = self.mp('Buckets')
        at(not (folder / 'meshes/clutter/bucket02b.nif').exists() and (folder / 'meshes/clutter/bucket01.nif').exists()
           and not req() and modops.installed_meta(self.ctx, row)['excluded'] == row['exclude_files'])
        put(folder / 'meshes/clutter/Bucket02B.NIF', b'returned by owner')
        with pm('builtins.print') as pr:
            at(req())
        at(any('excluded loose asset returned' in str(c) for c in pr.call_args_list))
        (folder / 'meshes/clutter/Bucket02B.NIF').unlink()
        row['required_files'] = ['meshes/clutter/bucket02b.nif']
        with self.assertRaisesRegex(modops.ModopsError, 'INVALID_EXCLUDE_FILES'):
            modops.missing_payload(folder, row)
        row['required_files'], row['exclude_files'] = [], []
        at(req())
        for val in _jl('[["../bad.nif"],["/rooted.nif"],["C:/bad.nif"],["sub\\\\bad.nif"]]'):
            with self.subTest(value=val):
                row['exclude_files'] = val
                with self.assertRaises(modops.ModopsError):
                    inst()
                at((folder / 'meshes/clutter/bucket01.nif').is_file())
        row['exclude_files'] = ['meshes/clutter/absent.nif']
        with pm('builtins.print') as logger:
            inst()
        at(any('EXCLUDE_FILE_NOT_IN_ARCHIVE' in str(c) for c in logger.call_args_list) and not req()
           and (folder / 'meshes/clutter/bucket01.nif').is_file() and modops.installed_meta(self.ctx, row)['excluded'] == row['exclude_files'])
        row['exclude_files'] = ['meshes/clutter/Bucket01.nif', 'meshes/C LUTTER/bucket01.nif']
        inst()
        at(not (folder / 'meshes/clutter/bucket01.nif').exists() and not req())
        row['exclude_files'] = ['meshes/clutter/bucket02b.nif']
        at(req())

    def test_a_model_that_no_plugin_places_is_unused_and_a_placed_one_is_purple(self):
        from _helpers import group, plugin_bytes, record, sub, z
        st_m = lambda n, c=False: [group('STAT', record('STAT', 2048, [sub('EDID', z('G')), sub('MODL', z(n))], compress=c))]
        grass = lambda sown: [group('GRAS', record('GRAS', 2048, [sub('MODL', z('lib\\fern_1.nif'))])),
            group('LTEX', record('LTEX', 2049, [sub('GNAM', _sp('<I', 2048 + sown))]))]
        cases = {'placed': (st_m('Lib\\Fern_1.NIF'), None, 'PURPLE'), 'packed': (st_m('lib\\fern_1.nif', True), None, 'PURPLE'),
            'with folder': ([group('STAT', record('STAT', 2048, [sub('MODL', z('meshes\\lib\\fern_0.nif'))]))], None, 'PURPLE'),
            'setting': (st_m('other.nif'), b'{"model": "lib\\\\fern_1.nif"}', 'PURPLE'), 'unused': (st_m('other.nif'), b'{}', 'UNREACHABLE'),
            'unreadable plugin': (None, None, 'PURPLE'), 'grass on some ground': (grass(0), None, 'PURPLE'),
            'grass that no ground carries': (grass(9), None, 'UNREACHABLE')}
        for name, (groups, setting, want) in cases.items():
            with self.subTest(name=name):
                self.setUp()
                row = {**self.add('Library', mesh='meshes/lib/fern_1.nif', raw=b'textures\\lib\\fern.dds'), 'plugins': ['Grass.esp']}
                self._put('Library', 'Grass.esp', b'TES4' if groups is None else plugin_bytes(groups))
                if setting is not None:
                    self._put('Library', 'SKSE/Plugins/x.json', setting)
                self.profile_files(modlist='+Library\n', plugins='*Grass.esp\n')
                ae(want, self._qa([row])['rows'][0]['severity'])

    def test_a_misplaced_texture_is_copied_and_a_rest_of_two_models_turns_plain(self):
        rows = [self.add('Tiger', mesh=f'meshes/cats/m{n}.nif', raw=b'textures\\cats\\fur.dds' if n > 2 else (
            b'textures\\actors\\Tiger\\tail.dds', b'textures\\lost\\gem.dds\x00textures\\lost\\gem_n.dds', b'textures\\cats\\fur.dds')[n])
            for n in range(12)][:1]
        for rel, data in (('textures/cats/fur.dds', b'fur'), ('textures/Stock/Tiger/Tail.dds', b'tiger'),
                          ('textures/Stock/White/Tail.dds', b'white'), ('textures/ACTORS/eye.dds', b'eye'), ('.modops-install.json', b'{}')):
            self._put('Tiger', rel, data)
        self.profile_files(modlist='+Tiger\n', plugins='')
        before, txd = self._qa(rows), self.mp('Tiger/textures')
        with pm('builtins.print'):
            ae(['Tiger'], modops.repair_textures(self.ctx, before))
        ae((2, 0, b'tiger', b'DDS '),
           (before['purple_count'], self._qa(rows)['purple_count'], rbytes(txd / 'actors/Tiger/tail.dds'), rbytes(txd / 'lost/gem.dds')[:4]))
        ae([], modops.repair_textures(self.ctx, before))
        ae([], modops.repair_textures(self.ctx, {'rows': [{'severity': 'PURPLE', 'mod': m, 'mesh': f'meshes/x{n}.nif',
            'textures': [f'textures/gone/{n}.dds']} for n in range(3) for m in ('Tiger', 'By hand')]}))

    def test_bsa_packed_refit_is_an_orphan_only_when_its_archive_is_generated(self):
        for packer, want in (('BodySlide Output', ('UNREACHABLE', 'GENERATED_REFIT_ORPHAN')), ('Real Armour', ('PURPLE', None))):
            with self.subTest(packer=packer):
                self.setUp()
                rows = [self.add('BodySlide Output', mesh='meshes/armor/kon/refit.nif', raw=b'textures\\armor\\kon\\missing.dds'),
                    {**self.entry(packer), 'plugins': ['Pack.esp']}]
                for rel, data in (('Pack.bsa', fake_bsa('meshes/armor/kon', ['refit.nif'])), ('Pack.esp', b'TES4')):
                    self._put(packer, rel, data)
                self.profile_files(modlist=''.join(f'+{n}\n' for n in sorted({r['name'] for r in rows})), plugins='*Pack.esp\n')
                row, = self._qa(rows[packer == 'BodySlide Output':])['rows']
                ae(want, (row['severity'], row.get('unreachable_reason')))

    def test_n1_unreadable_shader_cache_and_generated_manifest(self):
        qa, p_ = self._qa, self._put
        entry = self.entry('ACL', kind='nexus', exclude_files=['meshes/optional.nif'])
        folder = md(self.mp('ACL'))
        modops.write_json(folder / '.modops-install.json', {'excluded': entry['exclude_files'], 'fileid': entry.get('fileid')})
        orig = Path.iterdir
        with po(Path, 'iterdir', new=lambda p: _err(PermissionError('synthetic file lock')) if p == folder else orig(p)), pm('builtins.print') as log:
            at(modops.requires_install(self.ctx, entry) and modops.requires_install(self.ctx, entry))
        details = [str(c) for c in log.call_args_list]
        at(any('PermissionError: synthetic file lock' in d for d in details) and sum('excluded loose asset returned' in d for d in details) == 1)
        self.setUp()
        r_two = self.add('MultiShape', mesh='meshes/armor/two-shapes.nif',
            raw=_nif('textures/clutter/existing.dds', 'textures/clutter/existing_n.dds') + b'NiTriShape\x00'
            + _tbl('textures/armor/missing_second.dds', 'textures/armor/existing_n.dds'))
        for rel in ('textures/clutter/existing.dds', 'textures/clutter/existing_n.dds', 'textures/armor/existing_n.dds'):
            p_('MultiShape', rel, b'fixture')
        rep1 = qa([r_two])
        _ck(rep1, 'missing_count rows.0.textures rows.0.severity rows.0.texture_details.0.slot rows.0.method',
            '[1,["textures/armor/missing_second.dds"],"PURPLE",0,"NISTRING"]')
        at(_at(rep1, 'rows.0.texture_details.0.texture_set') > 0)
        r_eff = self.add('Effect', mesh='meshes/effects/special.nif',
            raw=b'BSEffectShaderProperty\x00textures\\effects\\shimmer.dds\x00textures\\effects\\shimmer_n.dds\x00')
        p_('Effect', 'textures/effects/shimmer.dds', b'fixture')
        _ck(qa([r_eff]), 'missing_count rows.0.severity rows.0.textures rows.0.method',
            '[1,"DEGRADED",["textures/effects/shimmer_n.dds"],"LENGTH_PREFIXED"]')
        first = 'c:/program files (x86)/steam/steamapps/common/skyrim special edition/data/textures/armor/existing.dds'
        second = 'textures/d:/game launchers/bethesda/data/textures/armor/second_existing.dds'
        r_abs = self.add('Absolute', raw=b'BSEffectShaderProperty\x00' + first.encode() + b'\x00' + second.encode() + b'\x00')
        for rel in ('textures/armor/existing.dds', 'textures/armor/second_existing.dds'):
            p_('Absolute', rel, b'file')
        ae(0, qa([r_abs])['missing_count'])
        put(self.mp('Absolute/meshes/clutter/bucket02b.nif'), proper_nif_fixture(
            b'BSEffectShaderProperty\x00' + first.encode() + b'\x00' + b'd:/game launchers/bethesda/data/textures/armor/still_missing.dds\x00'))
        rep3 = qa([r_abs])
        _ck(rep3, 'missing_count rows.0.textures', '[1,["textures/armor/still_missing.dds"]]')
        at('PATH_ABSOLUTE' in rep3['rows'][0]['note'] and any(i.get('absolute') for i in rep3['rows'][0]['texture_details']))
        ae(([], [], ['textures/effects/valid.dds']), (texture_slots(b'garbage.dds\x00'), texture_slots(b'textures/d9\x91\xb6b\xf7.dds\x00'),
            [i['path'] for i in texture_slots(length_prefixed(b'textures\\effects\\valid.dds'))]))
        nif_r = _nif((full := b'textures\\!_rudy_misc\\candle02.dds'))
        p_('Rudy', 'textures/!_rudy_misc/candle02.dds', b'present')
        _ck(qa([self.add('Rudy', mesh='meshes/clutter/luxlantern.nif', raw=nif_r)]), 'missing_count rows', '[0,[]]')
        slots_r = texture_slots(nif_r + b'BSEffectShaderProperty\x00' + length_prefixed(full))
        ae((['textures/!_rudy_misc/candle02.dds'], 'NISTRING'), ([i['path'] for i in slots_r], slots_r[0]['method']))
        eff = b'BSEffectShaderProperty\x00' + length_prefixed(b'textures\\effects\\!#spark.dds')
        ae((['textures/effects/!#spark.dds'], 'LENGTH_PREFIXED'), ([i['path'] for i in texture_slots(eff)], texture_slots(eff)[0]['method']))
        raw_h = b'NiNode\x00' + length_prefixed(b'foo.dds') + _nif(b'textures\\x\\foo.dds')
        ae((['textures/x/foo.dds'], ['NISTRING'], []),
           ([i['path'] for i in texture_slots(raw_h)], [i['method'] for i in texture_slots(raw_h)], texture_slots(length_prefixed(b'foo.dds'))))
        p_('Books', 'textures/x/foo.dds', b'present')
        ae('COMPLETE', qa([self.add('Books', mesh='meshes/clutter/apobookstack.nif', raw=raw_h)])['status'])
        raw_m = b'NiNode\x00' + length_prefixed(b'mountainslab01.dds') + _nif(b'textures\\pbr\\landscape\\mountains\\mountainslab02.dds')
        ae(['textures/pbr/landscape/mountains/mountainslab02.dds'], [i['path'] for i in texture_slots(raw_m)])
        p_('PGPatcher Output', 'textures/pbr/landscape/mountains/mountainslab02.dds', b'real NISTRING slot')
        ae(0, qa([self.add('PGPatcher Output', raw=raw_m)])['purple_count'])
        self.setUp()
        row, mesh = self.add('Cached', mesh='meshes/props/sample.nif', raw=b'textures\\objects\\missing.dds'), self.mp('Cached/meshes/props/sample.nif')
        with tempfile.TemporaryDirectory(prefix='tex-cache-') as d:
            cache = Path(d) / 'modops-textures-cache.json'
            with po(tx, 'texture_slots', wraps=tx.texture_slots) as wrapped:
                first = qa([row], cache_path=cache)
                saved = rjson(cache)
                ae((0, 1, 1, tx.TEXTURE_CACHE_SCHEMA, tx.PARSER_VERSION, 1),
                   (first['cache_hits'], first['cache_misses'], wrapped.call_count, saved['schema'], saved['parser_version'], len(saved['items'])))
                second = qa([row], cache_path=cache)
                ae((1, 0, 1, first['rows']), (second['cache_hits'], second['cache_misses'], wrapped.call_count, second['rows']))
                old = mesh.stat()
                put(mesh, length_prefixed(b'textures\\objects\\changed.dds'))
                os.utime(mesh, ns=(old.st_atime_ns, old.st_mtime_ns + 2000000000))
                third = qa([row], cache_path=cache)
                ae((1, 2, ['textures/objects/changed.dds']), (third['cache_misses'], wrapped.call_count, third['rows'][0]['textures']))
                put(cache, '{broken json')
                ae((1, 3), (qa([row], cache_path=cache)['cache_misses'], wrapped.call_count))
                saved['parser_version'] = -1
                wjson(cache, saved)
                ae((1, 4), (qa([row], cache_path=cache)['cache_misses'], wrapped.call_count))
        ro = self.add('ReadOnlyProbe')
        (target := self.pf('modops-textures-cache.json')).unlink(missing_ok=True)
        with po(modops, 'write_json', se=AssertionError('unexpected cache write')):
            rep_ro = texture_qa(SimpleNamespace(mo2=self.ctx.mo2, game=self.ctx.game, profile_dir=self.ctx.profile_dir, profile=self.ctx.profile), [ro])
        ae(('COMPLETE', 'READ_ONLY', False), (rep_ro['status'], rep_ro['cache_status'], target.exists()))
        m_van = 'meshes/armor/vanilla/refit.nif'
        put(self.game / 'Data/Skyrim - Meshes.bsa', fake_bsa('meshes/armor/vanilla', ['refit.nif']))
        put(self.game / 'Data/Skyrim - Textures.bsa', fake_bsa('textures/armor/vanilla', ['present.dds']))
        rep_v = qa([self.add('BodySlide Output', mesh=m_van, raw=b'textures\\armor\\vanilla\\missing.dds')])
        _ck(rep_v, 'missing_count rows.0.severity rows.0.vanilla_mesh rows.0.unreachable_reason!', [1, 'PURPLE', m_van, False])
        at('exclude_files' in rep_v['rows'][0]['suggestion'])
        self.setUp()
        m_ref = 'meshes/armor/knightsofthenine/refit.nif'
        r_bs = self.add('BodySlide Output', mesh=m_ref, raw=b'textures\\armor\\knightsofthenine\\missing.dds')
        _ck(qa([r_bs]), 'rows.0.severity rows.0.unreachable_reason rows.0.suggestion!', '["UNREACHABLE","GENERATED_REFIT_ORPHAN",false]')
        parent = self.add('Installed Armour', mesh=m_ref, raw=b'textures\\armor\\knightsofthenine\\provided.dds')
        p_('Installed Armour', 'textures/armor/knightsofthenine/provided.dds', b'installed parent texture')
        put(self.pf('modlist.txt'), '+BodySlide Output\n+Installed Armour\n')
        ae('PURPLE', qa([r_bs, parent])['rows'][0]['severity'])
        r_src = self.add('A Source Mod With Refits', mesh=m_ref, raw=b'textures\\armor\\missing.dds')
        for val, exp in _jl('[[false,"PURPLE"],[true,"UNREACHABLE"]]'):
            r_src['generated_output'] = val
            ae(exp, qa([r_src])['rows'][0]['severity'])
        r_src.pop('generated_output')
        ae('GENERATED_REFIT_ORPHAN', qa([r_src])['rows'][0]['unreachable_reason'])
        expected = set(_jl((
            '["BodySlide Output","HIMBO Creation Club Refits","HIMBO BG-DG-DB Refits","PGPatcher Output","DynDOLOD Output - E115",'
            '"EasyNPC Output","TexGen Output - E114","xLODGen Terrain Output - E113","Pandora Output","ModOps - MCM Presets","ModOps - CHT Fill"]'
        )))
        flagged = {row['name'] for row in modops.load_json(modops.ROOT / 'config/modlist-catalog.json')['entries'] if row.get('generated_output') is True}
        at(expected <= flagged, sorted(expected - flagged))

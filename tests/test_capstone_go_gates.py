import contextlib, errno, functools, io, json, os, struct, time, unittest, zipfile, xml.etree.ElementTree as ET
from unittest import mock
from fixture import FakeClock, FakeMO2, easynpc_launch, make_hooks, modops, put, quiet, pn, po, rjson, rtxt, md, wjson, ain, at, ae, af
import test_smoke_install as _smoke
import modops_autogen as _ag
import modops_compat_patches, modops_vfs_engine as vfs_dr, modops_fastpath, modops_size, modops_stability
_jl = json.loads

def _g(d, ks):
    return [functools.reduce(lambda o, k: o[int(k) if k.isdigit() else k], p.split('.'), d) for p in ks.split()]

class Stop(Exception):
    pass

class CapstoneGoGates(FakeMO2, unittest.TestCase):

    def setUp(self):
        super().setUp()
        self.calls = []

    def own_profile(self):
        wjson(self.pf('.modops-minimal-profile.json'), {'schema': 'modops.minimal-profile.v1', 'profile': self.ctx.profile})

    def nexus(self, name, **kw):
        return self.entry(name, kind='nexus', modid=100 + len(name), fileid=200 + len(name), archive=f'{name}.7z', **kw)

    def go(self, rows, *, progressive=True, acquire=None, texture=None, deleted=None, extra=()):
        self.catalog(rows)
        for r in rows:
            if r['kind'] == 'local':
                self.mp(r['name']).mkdir(exist_ok=True)
        def tex(ctx, entries, changed_mods=()):
            self.calls.append('texture')
            return texture or {'status': 'COMPLETE', 'purple_gate': 'PASS'}
        def gate(ctx):
            self.calls.append('deleted')
            if deleted:
                raise modops.ModopsError(deleted)
        def stop(go):
            self.calls.append('generate')
            self.size_doc = rjson(go.ctx.profile_dir / 'modops-size.json')
            raise Stop()
        build = (*(s for s in modops.GO_BUILD if s[0] in ('profile', 'texture_qa')), ('generate', stop))
        patches = [
            *(po(modops, k, v) for k, v in (('ensure_7zip', self.base / '7z.exe'), ('ensure_skse', None),
              ('ensure_engine_part2', None), ('check_skse_sources', []), ('repair_mod_acls', None))),
            *(po(modops, k, se=v) for k, v in (('acquire', acquire or (lambda *a, **k: {})), ('run_texture_qa', tex),
              ('go_deleted_records_gate', gate))),
            po(modops_stability, 'disk_preflight', {'warnings': []}), pn(modops, 'GO_BUILD', build),
            pn(modops_size, 'VERIFIED_MAX', 0 if progressive else 10 ** 6), *extra,
            mock.patch('modops_requirements.audit', lambda ctx: (modops.read_catalogue(ctx),
                       {'summary': dict.fromkeys('satisfied auto_added waiting_for_download blocked'.split(), 0), 'parents': [], 'fallback': True})),
        ]
        with contextlib.ExitStack() as st, contextlib.redirect_stdout(io.StringIO()) as out:
            for p in patches:
                st.enter_context(p)
            try:
                modops.run_go(self.args)
            except BaseException as exc:
                return (exc, out.getvalue())
        return (None, out.getvalue())

    def wp(self, entries):
        quiet(modops.write_profile, self.ctx, entries)
        return rtxt(self.pf('modlist.txt')).splitlines()

    def test_fomod_dot_destination_maps_to_data_root_and_dotdot_still_refused(self):
        ae(['', 'meshes', 'a/../b'], [modops._fomod_path(x) for x in ('.', './meshes', 'a/../b')])
        root = self.base / 'fomod'
        target = md(self.base / 'target')
        put(root / 'core/meshes/x.nif', b'nif')
        def xml(d):
            return ET.fromstring(f'<files><folder source="core" destination="{d}"/></files>')
        for dest, want in (('.', target), ('./meshes', target / 'meshes')):
            ae([(root / 'core', want)], modops._source_mappings(xml(dest), root, target))
        modops.install_sources(xml('.'), root, target)
        at((target / 'meshes/x.nif').is_file())
        for dest in ('..', '../x', 'a/../../x'):
            self.assertRaisesRegex(modops.ModopsError, 'unsafe archive entry', modops._source_mappings, xml(dest), root, target)

    def test_winning_deleted_navmesh_fails_before_texture_qa(self):
        exc = self.go([self.entry('A')], progressive=False,
                      deleted='winning deleted navmesh: ELAF POI.esl 0001A2B3 (see modops-deleted-records.json)')[0]
        at(isinstance(exc, modops.ModopsError) and 'ELAF POI.esl' in str(exc) and ['deleted'] == self.calls)

    def test_udr_warn_only_does_not_stop_go(self):
        warn = {'schema': vfs_dr.DR_SCHEMA, 'status': 'WARN', 'navmesh': {'winning_deleted': []}}
        self.catalog([self.entry('A')])
        self.own_profile()
        with po(vfs_dr, 'dr_run', warn), po(vfs_dr, 'dr_summary', '[deleted] WARN'):
            at(warn is quiet(modops.go_deleted_records_gate, self.ctx))
        at(isinstance(self.go([self.entry('A')], progressive=False)[0], Stop) and ['deleted', 'texture', 'generate'] == self.calls)

    def test_purple_gate_fail_stops_before_the_generators(self):
        exc = self.go([self.entry('A')], progressive=False,
                      texture=_jl('{"status":"COMPLETE","purple_gate":"FAIL","purple_outside_allowlist":7}'))[0]
        at(isinstance(exc, modops.ModopsError) and 'purple texture gate FAIL (7 winning meshes' in str(exc) and 'generate' not in self.calls)

    def test_purple_gate_pass_continues(self):
        exc = self.go([self.entry('A')], progressive=False, texture={'status': 'COMPLETE', 'purple_gate': 'PASS'})[0]
        at(isinstance(exc, Stop) and ['deleted', 'texture', 'generate'] == self.calls)

    def test_purple_gate_defers_pgpatcher_only_until_generate(self):
        pgo = self.entry('PGPatcher Output', kind='generated')
        def run(rows, outside, pg, found):
            self.calls = []
            tex = {'status': 'COMPLETE', 'purple_gate': 'FAIL', 'purple_outside_allowlist': outside, 'purple_pgpatcher': pg}
            return self.go(rows, progressive=False, texture=tex, extra=(po(modops, 'find_pgpatcher', self.base / 'PGPatcher.exe' if found else None),))[0]
        at(isinstance(run([self.entry('A'), pgo], 7, 7, True), Stop) and ['deleted', 'texture', 'generate'] == self.calls)
        for rows, outside, found in (([self.entry('A'), pgo], 51, True), ([self.entry('A'), pgo], 7, False),
                                     ([self.entry('A')], 7, True), ([self.entry('A'), dict(pgo, enabled=False)], 7, True)):
            at(isinstance(run(rows, outside, 7, found), modops.ModopsError) and 'generate' not in self.calls)

    def compat(self, rows):
        md(self.ctx.profile_dir)
        def stage(ctx, entries):
            wjson(ctx.profile_dir / modops_compat_patches.REPORT_NAME, {'rows': rows})
            return {'status': 'OK'}
        with pn(modops_compat_patches, 'go_stage', stage), pn(modops_compat_patches, 'summary_line', lambda s: 'OK'), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            modops.go_compat_patches(self.ctx, [])
        return out.getvalue()

    def test_obsolete_error_mod_is_forced_off(self):
        out = self.compat(_jl('[{"plugin":"Old.esp","mod":"Old Mod","class":"OBSOLETE","kind":"error","state":"TRUE","text":"obsolete"}]'))
        at('auto-disabled obsolete error mod: Old Mod (Old.esp)' in out and {'Old Mod'} == self.ctx._go_disable)
        for n in ('Old Mod', 'Keep', 'Orphan'):
            self.mp(n).mkdir()
        lines = self.wp([self.entry('Old Mod'), self.entry('Keep', priority=1)])
        self.ctx._go_disable.add('Orphan')
        at('-Old Mod' in lines and '+Keep' in lines and '-Orphan' in self.wp([self.entry('Keep', priority=1)]))

    def test_case_mismatched_report_mod_still_disables_the_entry(self):
        self.compat(_jl('[{"plugin":"Old.esp","mod":"vAnIlLa sCrIpT fIx","class":"OBSOLETE","kind":"error","state":"TRUE"}]'))
        self.mp('Vanilla Script Fix').mkdir()
        ain('-Vanilla Script Fix', self.wp([self.entry('Vanilla Script Fix')]))

    def test_warn_or_false_obsolete_rows_disable_nothing(self):
        self.compat(_jl((
            '[{"plugin":"Old.esp","mod":"Old Mod","class":"OBSOLETE","kind":"warn","state":"TRUE"},'
            '{"plugin":"Old.esp","mod":"Old Mod","class":"OBSOLETE","kind":"error","state":"FALSE"},'
            '{"plugin":"Old.esp","mod":"Old Mod","class":"INCOMPATIBLE","kind":"warn","state":"TRUE"}]'
        )))
        af(getattr(self.ctx, '_go_disable', None))

    def test_incompatible_error_raises(self):
        self.assertRaisesRegex(modops.ModopsError, 'incompatible error on Bad.esp: Bad is incompatible', self.compat,
                               _jl('[{"plugin":"Bad.esp","mod":"Bad","class":"INCOMPATIBLE","kind":"error","state":"TRUE","text":"Bad is incompatible"}]'))

    def test_stale_report_from_an_earlier_go_is_ignored(self):
        wjson(self.pf(modops_compat_patches.REPORT_NAME),
              _jl('{"rows":[{"plugin":"Bad.esp","class":"INCOMPATIBLE","kind":"error","state":"TRUE"}]}'))
        self.ctx._go_started = time.time() + 60
        with pn(modops_compat_patches, 'go_stage', lambda c, e: {'status': 'DISABLED'}), pn(modops_compat_patches, 'summary_line', lambda s: 'x'):
            quiet(modops.go_compat_patches, self.ctx, [])

    def progressive_rows(self):
        return [self.entry('A'), self.nexus('Unclicked'), self.entry('Dependent', requires=['Unclicked']),
                self.nexus('Chooser'), self.entry('Late', requires=['Dependent'])]

    def acquire_with(self, error):
        def acquire(ctx, entries, *, wait_seconds=None, on_ready=None, **_):
            self.calls.append(('wait', wait_seconds))
            arc = put(self.mo2 / 'downloads/Chooser.7z', b'7z')
            ctx.verified_nexus_md5 = {'Chooser': 'x'}
            on_ready(next(e for e in entries if e['name'] == 'Chooser'), arc)
            raise modops.ModopsError('waiting for 1 manually clicked Nexus downloads; open page and rerun')
        return (acquire, po(modops, 'install_one', se=error))

    def _run_err(self, error, progressive=True):
        self.setUp()
        acq, inst = self.acquire_with(error)
        return self.go(self.progressive_rows(), progressive=progressive, acquire=acq, extra=(inst,))

    def test_progressive_defers_unready_rows_and_records_them(self):
        for err, tag in (
            (modops.FomodEscalation(_jl('{"step":"S","group_name":"G","candidates":[{"name":"a"},{"name":"b"}]}')), 'DEFERRED FOMOD'),
            (modops.ModopsError('Chooser: FOMOD yielded no files'), 'DEFERRED FOMOD'),
            (modops.ModopsError('Chooser: unrelated install failure'), 'DEFERRED'),
            (zipfile.BadZipFile('Chooser: not a zip'), 'DEFERRED'),
        ):
            exc, out = self._run_err(err)
            at(isinstance(exc, Stop) and ('wait', 0) in self.calls and f'[install] {tag} Chooser' in out
               and '[acquire] DEFERRED 4 entry(s) pending download/FOMOD' in out)
            ae([4, _jl('["Chooser","Dependent","Late","Unclicked"]'), {'Chooser': f'{type(err).__name__}: {err}'}],
               _g(self.size_doc, 'deferred deferred_names deferred_reasons'))

    def test_progressive_still_aborts_on_hash_disk_and_access_errors(self):
        for err in (modops.ModopsError('Chooser: SHA256 mismatch'), modops.ModopsError('Chooser: MD5 changed'),
                    OSError(errno.ENOSPC, 'disk full'), PermissionError(errno.EACCES, 'locked')):
            exc, out = self._run_err(err)
            ae((err, False), (exc, 'DEFERRED' in out))

    def test_verified_size_still_aborts_on_unclicked_nexus_fomod_escalation_and_install_failure(self):
        msg = 'waiting for 1 manually clicked Nexus downloads; open page and rerun'
        exc = self.go(self.progressive_rows(), progressive=False, acquire=lambda *a, **k: (_ for _ in ()).throw(modops.ModopsError(msg)))[0]
        self.assertRegex(str(exc), '^waiting for 1 manually clicked')
        e1 = self._run_err(modops.FomodEscalation(_jl('{"step":"S","group_name":"G","candidates":[{"name":"a"}]}')), False)[0]
        e2 = self._run_err(modops.ModopsError('Chooser: unrelated install failure'), False)[0]
        at(isinstance(e1, modops.FomodEscalation) and 'Chooser: unrelated install failure' == str(e2))

    def fastpath_seen(self, *, new_archive, started=False, size_doc=None, touch=None, expect=Stop):
        self.args.no_world_qa = False
        self.own_profile()
        rows = [r for r in self.progressive_rows() if r['name'] != 'Chooser']
        self.catalog(rows)
        since = time.time() + 1000
        os.utime(wjson(self.pf(modops_fastpath.RECEIPT), {'schema': modops_fastpath.SCHEMA, 'prelaunch_complete': True,
                 'manifest': {'files': {'a': 'b'}}, 'pipeline_started': since}), ((since + 1000,) if started else (since,)) * 2)
        wjson(self.pf('modops-size.json'), size_doc if size_doc is not None else {
            'schema': 'modops.size.v1', 'size': modops_size.selected_size(self.ctx, modops.load_json(self.ctx.catalogue)),
            'deferred': 3, 'deferred_names': ['Unclicked', 'Dependent', 'Late']})
        os.utime(put(self.mo2 / 'downloads/Old.7z', b'7z'), (since - 100,) * 2)
        if new_archive:
            os.utime(put(self.mo2 / 'downloads/Unclicked.7z', b'7z'), (since + 100,) * 2)
        seen = {}
        def current(ctx, entries, *, requires_install):
            seen['fastpath'] = sorted(e['name'] for e in entries)
            return False
        def pandora(entries):
            seen['pipeline'] = sorted(e['name'] for e in entries)
            raise Stop()
        real_cat = self.catalog
        def catalog(r):
            real_cat(r)
            os.utime(self.ctx.catalogue, (since + (50 if touch == 'catalogue' else -50),) * 2)
        with pn(self, 'catalog', catalog):
            exc, out = self.go(rows, extra=(pn(modops_fastpath, 'current', current), pn(modops, 'needs_pandora', pandora)))
        at(isinstance(exc, expect), out)
        return {**seen, 'exc': exc}

    def test_second_go_fastpath_skips_last_deferred_rows_when_nothing_arrived(self):
        ae(_jl('[["A"],["A","Dependent","Late","Unclicked"]]'), _g(self.fastpath_seen(new_archive=False), 'fastpath pipeline'))

    def test_new_archive_invalidates_the_fastpath_prefilter(self):
        ae(_jl('["A","Dependent","Late","Unclicked"]'), self.fastpath_seen(new_archive=True)['fastpath'])

    def test_archive_arriving_during_the_previous_go_invalidates_the_prefilter(self):
        ae(_jl('[["A"],["A","Dependent","Late","Unclicked"]]'),
           [self.fastpath_seen(new_archive=False, started=True)['fastpath'], self.fastpath_seen(new_archive=True, started=True)['fastpath']])

    def test_non_dict_size_doc_skips_the_prefilter_without_crashing(self):
        seen = self.fastpath_seen(new_archive=False, size_doc=['Unclicked'], expect=modops.ModopsError)
        at('fastpath' not in seen and 'invalid profile size state' in str(seen['exc']))

    def test_a_list_the_go_wrote_itself_keeps_the_prefilter(self):
        ae(['A'], self.fastpath_seen(new_archive=False, touch='catalogue')['fastpath'])

    def _prov(self, n):
        return self.base / 'prov.json', [], [{'kind': 'local', 'name': f'M{i}', 'sha256': f'{i:064x}'} for i in range(n)], modops.atomic_replace_bytes

    def test_batch_provenance_writes_once_even_on_error(self):
        path, writes, rows, real = self._prov(3)
        with pn(modops, 'atomic_replace_bytes', lambda p, *a, **k: writes.append(p) or real(p, *a, **k)):
            with self.assertRaises(RuntimeError), modops.batch_provenance():
                for r in rows:
                    modops.record_provenance(path, 'installed', r)
                ae([], writes)
                raise RuntimeError('mid-batch')
            ae((1, {('M0', 'installed'), ('M1', 'installed'), ('M2', 'installed')}),
               (len(writes), {(r['name'], r['status']) for r in modops.provenance_rows(path)}))
            modops.record_provenance(path, 'evicted', rows[0])
            ae((2, []), (len(writes), modops._PROV_BATCH))

    def test_flush_provenance_writes_now_and_keeps_the_batch_open(self):
        path, writes, rows, real = self._prov(2)
        with pn(modops, 'atomic_replace_bytes', lambda p, *a, **k: writes.append(p) or real(p, *a, **k)):
            with modops.batch_provenance():
                modops.record_provenance(path, 'installed', rows[0])
                modops.flush_provenance()
                ae(_jl('[1,["M0"],[{}]]'), [len(writes), [r['name'] for r in modops.provenance_rows(path)], modops._PROV_BATCH])
                modops.flush_provenance()
                modops.record_provenance(path, 'installed', rows[1])
                ae(1, len(writes))
            ae(_jl('[2,["M0","M1"],[]]'), [len(writes), sorted(r['name'] for r in modops.provenance_rows(path)), modops._PROV_BATCH])
        modops.flush_provenance()

    def test_failed_flush_keeps_rows_for_the_next_flush(self):
        path, _, rows, _ = self._prov(1)
        with modops.batch_provenance():
            modops.record_provenance(path, 'installed', rows[0])
            with po(modops, '_write_provenance', se=OSError('disk full')):
                self.assertRaises(OSError, modops.flush_provenance)
            ae([str(path)], list(modops._PROV_BATCH[-1]))
        ae(['M0'], [r['name'] for r in modops.provenance_rows(path)])

    def test_pre17_commonlib_setne_runtime_check_is_header_bad_on_1_7(self):
        def dll(code):
            data = bytearray(_smoke.fake_pe_skse_dll('Costume', independent=True))
            struct.pack_into('<I', data, 136, 1794285244)
            struct.pack_into('<II', data, 1796, 3, 5)
            blob = b'Data/SKSE/Plugins/versionlib-{}.bin\x00' + code
            data[5632:5632 + len(blob)] = blob
            return put(self.base / f'{code.hex()}.dll', bytes(data))
        se = dll(b'f\x83\xf8\x06\x0f\x95\xc0\xfe\xc0')
        ae_ = dll(b'f\x83\xf8\x06\x0f\x92\xc0\xfe\xc0')
        rex = dll(b'fA\x83\xf8\x06A\x0f\x95\xc0A\xfe\xc0')
        cross = dll(b'f\x83\xf8\x06\x0f\x95\xc0\xfe\xc1')
        r17 = (1, 7, 104, 0)
        for path, rt, st_ in ((se, r17, 'HEADER_BAD'), (se, (1, 6, 1170, 0), 'HEADER_OK'), (ae_, r17, 'HEADER_OK'),
                              (rex, r17, 'HEADER_BAD'), (cross, r17, 'HEADER_OK')):
            ae([st_, st_ == 'HEADER_OK'], _g(modops_stability.parse_skse_version(path, runtime=rt), 'status compatible'))

    def test_fresh_easynpc_install_lifts_its_own_quarantine_only(self):
        mods = self.mo2 / 'mods'
        prof = self.ctx.profile_dir
        appdata = md(self.base / 'localappdata/EasyNPC')
        clock = FakeClock()
        put(mods / 'Lux/Lux.esp', b'x')
        put(self.mo2 / 'tools/EasyNPC/EasyNPC.exe', b'x')
        for run in range(2):
            put(prof / 'modlist.txt', f"+Lux\n{'-' if run else '+'}EasyNPC Output\n")
            if run:
                _ag.quarantine_outputs(self.ctx, ['EasyNPC Output'])
                wjson(prof / 'modops-quarantine.json', {**rjson(prof / 'modops-quarantine.json'), 'Other Quarantined Mod': 'abc'})
                (prof / 'modops-easynpc-auto.json').unlink()
            hooks = make_hooks(clock)
            hooks.launch = easynpc_launch(mods, appdata, hooks, clock, '2026-12-15 [INF] All tasks completed\n', forms=(256,))
            ae('CURRENT', _ag.autogen_easynpc(self.ctx, {'enabled': True, 'idle_wait_seconds': 0, 'local_appdata': str(appdata)}, hooks,
                                              snapshot=lambda ctx, mods=(): self.base / 'snap', restore=lambda s: None)['status'])
        ae({'Other Quarantined Mod': 'abc'}, rjson(prof / 'modops-quarantine.json'))

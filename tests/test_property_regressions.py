"""Deterministic randomized property-based regression tests mined from git log (W13..W36.5)."""
from fixture import pn, po, put, rbytes, rtxt, wjson, md, ae, at
import contextlib, itertools, json, os, random, re, struct, tempfile, threading, unittest, zlib
from pathlib import Path
from types import SimpleNamespace as NS
from _helpers import U32, group as _grup, record as _rec, sub as _sub, tes4_raw as _tes4, write_bsa as _write_bsa_v105
import modops, modops_add as madd, modops_autodebug as mad, modops_compat_patches as mcp, modops_conflict_patch as cp, modops_conflict_rules as cr
import modops_fastpath as fp, modops_finalscan as fscan, modops_gui_run as mgr, modops_lod as mlod, modops_model_translate as mmt
import modops_owner_click as moc, modops_rules as mrules, modops_s2twp as s2t, modops_saves as msaves, modops_shared as mshared, modops_size as msize
import modops_sort as msort, modops_sources as msrc, modops_stability as mstab, modops_translate as mtr, modops_vfs_engine as vfs, modops_worldqa as mwq
_jl = json.loads
ME = modops.ModopsError
pk = struct.pack

@contextlib.contextmanager
def _td():
    with tempfile.TemporaryDirectory() as d:
        yield Path(d)

def _ar(exc, fn, *a, rx=None, **kw):
    try:
        fn(*a, **kw)
    except exc as e:
        if rx and not re.search(rx, str(e)):
            raise AssertionError(f'{rx!r} not in {e!r}')
        return e
    raise AssertionError(f'{exc} not raised')

def _wf(root, files):
    for k, v in files.items():
        put(root / k, v)

def _p4(ms=(), fl=0, r=b''):
    return _tes4(flags=fl, masters=ms, recs=r)

def _pos(xs):
    return {x: i for i, x in enumerate(xs)}

def _scan_meta(files, *, own_master=False):
    meta = {}
    for p, raw in files:
        if raw is not None:
            put(p, raw)
        recs = {}
        with p.open('rb') as fh:
            hdr = vfs.read_tes4(fh, (sz := p.stat().st_size))
            ms = [x.casefold() for x in hdr['masters']] + [(pk_ := p.name.casefold())]
            for off, kind, flags, fid, end, _ in vfs.iter_records(fh, sz, hdr['start']):
                recs[ms[fid >> 24] if own_master else 'skyrim.esm', fid & 16777215, kind] = (off, end, flags)
        meta[pk_] = {'path': p, 'name': p.name, 'masters': hdr['masters'], 'masters_set': {m.casefold() for m in hdr['masters']}, 'recs': recs}
    return meta

def _shrink_list(items):
    if (n := len(items)) > 1:
        yield items[:n // 2]
        yield items[n // 2:]
    for i in range(n):
        yield items[:i] + items[i + 1:]

class PropertyRegressionTests(unittest.TestCase):

    def _fa(self, seed, trials, gen, prop, shrink=None):
        rng = random.Random(seed)
        def run(s):
            try:
                return (True, '') if (r := prop(s)) is None else r
            except AssertionError as e:
                return (False, str(e))
        for trial in range(trials):
            ok, detail = run((best := gen(rng)))
            if ok:
                continue
            if shrink:
                for _ in range(32):
                    for cand in shrink(best):
                        try:
                            c_ok, c_det = run(cand)
                        except Exception:
                            continue
                        if not c_ok:
                            best = cand
                            detail = c_det
                            break
                    else:
                        break
            self.fail(f'seed={seed} trial={trial}: {detail} | {best!r}')

    def test_w35_group_mods_case_insensitive_rules_and_pbr_base_dominance(self):
        with _td() as mods_dir:
            base, spec, rest, rules = _jl((
                '[["Vanilla PBR AIO 1.33.1","Static Mesh Improvement Mod - SMIM PBR 2.1"],'
                '["Tomato Solitude True PBR","Cathedral PBR Plants","Nordic Ruins PBR"],'
                '["Alpha Mod","Beta Patch","Gamma Fix","Delta Mesh"],'
                '[["beta patch","ALPHA MOD"],["GAMMA FIX","delta mesh"]]]'
            ))
            for i, m in enumerate(base + spec + rest):
                put(mods_dir / m / f'unique_{i}.txt', m)
            nt = len(msort.LABELS['themes']) - 1
            def gen(r):
                high = r.sample(spec, len(spec)) + ['Beta Patch', 'Gamma Fix'] + r.sample(base, len(base)) + ['Alpha Mod', 'Delta Mesh']
                return (high, {n: (r.randrange(nt), '') for n in high}, [tuple(x) for x in rules])
            def prop(sample):
                high, places, rls = sample
                pos = _pos((low := [m for _, g in msort.group_mods(mods_dir, high, set(), places, rules=rls) for m in g]))
                at(set(low) == set(high) and len(low) == len(high) and all(pos[b] <= pos[s] for b in base for s in spec)
                   and pos['Alpha Mod'] <= pos['Beta Patch'] and pos['Delta Mesh'] <= pos['Gamma Fix'])
            self._fa(3501, 40, gen, prop)

    def test_w35_lod_placement_idempotence_and_master_block_closure(self):
        def gen(r):
            rr = r.random
            ms = ['Skyrim.esm'] + [f'M{i}.esm' for i in range(r.randint(1, 3))]
            es = [f'E{i}.esp' for i in range(r.randint(1, 3))]
            dep = rr() < 0.7
            hoist = rr() < 0.7
            names = [*ms, *(['HoistedWorld.esp'] if hoist else []), 'DynDOLOD.esm', *(['DynDep.esl'] if dep else []), *es, 'DynDOLOD.esp', 'Occlusion.esp']
            masters = {'Skyrim.esm': [], 'DynDOLOD.esm': ['Skyrim.esm', *(['HoistedWorld.esp'] if hoist else [])],
                       'DynDOLOD.esp': ['Skyrim.esm', 'DynDOLOD.esm'], 'Occlusion.esp': ['Skyrim.esm', 'DynDOLOD.esm', 'DynDOLOD.esp'],
                       **{m: ['Skyrim.esm'] + [x for x in ms[1:i] if rr() < 0.4] for i, m in enumerate(ms[1:], 1)},
                       **{e: ['Skyrim.esm', *([ms[1]] if rr() < 0.5 else [])] for e in es},
                       **({'HoistedWorld.esp': ['Skyrim.esm']} if hoist else {}),
                       **({'DynDep.esl': ['Skyrim.esm', 'DynDOLOD.esm']} if dep else {})}
            if rr() < 0.5:
                names.append('ModOps - CHT Fill.esp')
                masters['ModOps - CHT Fill.esp'] = ['Skyrim.esm', 'DynDOLOD.esp']
            mf = {n: n.endswith(('.esm', '.esl')) for n in names}
            if rr() < 0.5 and 'DynDep.esl' in names:
                names.remove('DynDep.esl')
                names.append('DynDep.esl')
            return (names, mf, masters)
        def prop(sample):
            names, mf, masters = sample
            pos = _pos((out := mlod.place_lod_plugins(names, mf.__getitem__, masters_of=masters.__getitem__)))
            at(sorted(out) == sorted(names) and all(pos[m] <= pos[p] for p in out for m in masters[p])
               and ('DynDep.esl' not in pos or all(pos['DynDep.esl'] <= pos[e] for e in out if not mf[e] and e != 'HoistedWorld.esp'))
               and mlod.place_lod_plugins(out, mf.__getitem__, masters_of=masters.__getitem__) == out)
        self._fa(3502, 120, gen, prop)

    def test_w35_safe_name_reserved_windows_names_and_uniqueness(self):
        reserved = {'CON', 'PRN', 'AUX', 'NUL', *(f'COM{i}' for i in range(1, 10)), *(f'LPT{i}' for i in range(1, 10))}
        tricky = _jl('["CON","prn.txt","NUL","COM1","LPT9.esp","a/b:c*d?e\\"f<g>h|i","   ...  ","","Normal Mod"]')
        def prop(pairs):
            seen = set()
            outs = []
            for raw, mid in pairs:
                name = msrc._safe_name(raw, mid, seen)
                at(name.split('.', 1)[0].upper() not in reserved and not any(c in name for c in '\\/:*?"<>|')
                   and not any(ord(c) < 32 for c in name) and name and name == name.strip(' .'))
                outs.append(name.casefold())
            ae(len(set(outs)), len(outs))
        self._fa(3503, 100, lambda r: [(r.choice(tricky), r.randint(1, 99999)) for _ in range(r.randint(2, 12))], prop, _shrink_list)

    def test_w34_w31_cht_rebuild_body_and_s2twp_and_allowlist_invariants(self):
        tags = (b'EDID', b'OBND', b'DATA', b'KWDA', b'MODL', b'YNAM')
        def gen_body(r):
            return [(b'FULL', f'Item {r.randint(0, 99)}'.encode() + b'\x00') if r.random() < 0.4
                    else (r.choice(tags), bytes(r.randrange(256) for _ in range(r.randint(1, 16)))) for _ in range(r.randint(1, 6))]
        def prop_body(subs):
            reps = {('FULL', idx): f'繁體中文項目{idx}' for idx in range(sum(t == b'FULL' for t, _ in subs))}
            at((res := mtr._rebuild_body(b''.join(_sub(t, p) for t, p in subs), frozenset((b'FULL',)), reps)) is not None
               and (len(reps), len(subs)) == (res[1], len((parsed := list(mtr.iter_subrecords(res[0])))))
               and all(ot == nt and (ot == b'FULL' or op == np) for (ot, op), (nt, np) in zip(subs, parsed)))
        self._fa(3401, 100, gen_body, prop_body, _shrink_list)
        at(all((once := s2t.convert(s)) == s2t.convert(once)
               for s in _jl('["铁剑","龙裔的冒险","游戏设定与视频选项","软件更新检查","自动保存失败","魔法抗性藥水"]')))
        for kr, jp, cn in itertools.product((0, 1, 5), (0, 1, 3), (0, 1, 2)):
            counts = {'korean_left': kr, 'japanese_left': jp, 'simplified_left': cn}
            _ar(RuntimeError, fscan.script_leak_gate, counts) if (kr or jp or cn) else fscan.script_leak_gate(counts)

    def test_w30_folder_digest_casefold_sort_and_permutation_invariance(self):
        ch = 'a A b B z Z'.split()
        pr = _jl('["","Sub/","sub_A/","SUB_b/"]')
        def gen(r):
            pairs = []
            used = set()
            for i in range(r.randint(1, 8)):
                if (rel := f'{r.choice(pr)}File_{i}_{r.choice(ch)}.txt').casefold() not in used:
                    used.add(rel.casefold())
                    pairs.append((rel, f'payload-{r.randint(0, 9999)}'.encode()))
            return pairs
        def prop(pairs):
            with _td() as p1, _td() as p2:
                _wf(p1, dict(pairs))
                _wf(p2, dict(reversed(pairs)))
                ae(mshared.folder_digest(p1, ('.txt',)), mshared.folder_digest(p2, ('.txt',)))
        self._fa(3001, 25, gen, prop, _shrink_list)

    def test_w29_w28_conflict_patch_forward_a_plus_tagged_and_absent_acbs(self):
        with _td() as root:
            acbs = _sub(b'ACBS', b'\x00' * 24)
            def cnto(fid):
                return _sub(b'CNTO', pk('<II', fid, 1))
            def guard(name, *xs):
                return _rec(b'NPC_', 2048, _sub(b'EDID', b'Guard\x00') + acbs + b''.join(xs) + _sub(b'FULL', name))
            with_acbs = _rec(b'NPC_', 2049, _sub(b'EDID', b'NoAcbs\x00') + acbs + _sub(b'FULL', b'WinNoAcbs\x00'))
            files = [
                (root / 'Skyrim.esm', _p4(fl=1, r=_grup(b'NPC_', guard(b'Guard\x00', cnto(2304)) + with_acbs))),
                (root / 'Loser1.esp', _p4(['Skyrim.esm'], r=_grup(b'NPC_', guard(b'Guard\x00', cnto(2304), cnto(2305))
                                                                  + _rec(b'NPC_', 2049, _sub(b'EDID', b'NoAcbs\x00') + _sub(b'FULL', b'NoAcbs\x00'))))),
                (root / 'Loser2.esp', _p4(['Skyrim.esm'], r=_grup(b'NPC_', guard(b'Guard\x00', cnto(2304), cnto(2306))))),
                (root / 'Winner.esp', _p4(['Skyrim.esm'], r=_grup(b'NPC_', guard(b'Elite Guard\x00', cnto(2304)) + with_acbs))),
            ]
            meta = _scan_meta(files)
            pos = _pos(p.name.casefold() for p, _ in files)
            with cp.Reader(meta) as reader:
                b1 = cp.build_record({'rk': ('skyrim.esm', 2048, b'NPC_'), 'winner': 'winner.esp', 'later_gen': [], 'forwards': [
                    {**_jl('{"sub":"CNTO","loser":"loser1.esp","base":"skyrim.esm","tags":["Invent.Add"],"reason":"TAG"}'), 'class': cr.FORWARD_TAGGED},
                    {**_jl('{"sub":"CNTO","loser":"loser2.esp","base":"skyrim.esm","tags":[],"reason":"A_ONLY"}'), 'class': cr.FORWARD_A}]},
                    reader, meta, lambda _p, _o: b'MISC', pos)
                b2 = cp.build_record({'rk': ('skyrim.esm', 2049, b'NPC_'), 'winner': 'winner.esp', 'later_gen': [], 'forwards': [
                    {**_jl('{"sub":"ACBS","loser":"loser1.esp","base":"skyrim.esm","tags":[],"reason":"A_ONLY"}'), 'class': cr.FORWARD_A}]},
                    reader, meta, lambda _p, _o: b'MISC', pos)
                ae(({2304, 2305, 2306}, True), ({ps[0].key[1] for tag, ps in b1['subs'] if tag == 'CNTO'},
                    any(n['reason'] == 'TEMPLATE_FLAGS_DIFFER' for n in b2['notes'])))

    def test_w28_rules_archive_order_detects_named_bsa_flips(self):
        for suffix in _jl('[" - Meshes.bsa"," - Main.bsa"," - Textures.bsa"," - Animations.bsa"]'):
            with _td() as root:
                md(root / 'game/Data')
                _wf((mo2 := root / 'mo2'), {'mods/ModA/A.esp': _p4(), 'mods/ModB/B.esp': _p4(), 'profiles/P/modlist.txt': '+ModB\n+ModA\n'})
                _write_bsa_v105(mo2 / 'mods/ModA' / ('A' + suffix), {'meshes/shared.nif': b'NIF_A'})
                _write_bsa_v105(mo2 / 'mods/ModB' / ('B' + suffix), {'meshes/shared.nif': b'NIF_B'})
                ctx = NS(mo2=mo2, profile_dir=(prof := mo2 / 'profiles/P'), game=root / 'game', catalogue=None, dry=True)
                put(prof / 'plugins.txt', '*A.esp\n*B.esp\n')
                d1 = mrules.digest(mrules.inputs(ctx, 'pgpatcher'))
                put(prof / 'plugins.txt', '*B.esp\n*A.esp\n')
                at(d1 != mrules.digest(mrules.inputs(ctx, 'pgpatcher')))

    def test_w26_w25_repair_active_masters_hoisting_and_skyrim_ccc_implicit(self):
        with _td() as root:
            _wf(root, {
                'game/Skyrim.ccc': 'ccFish.esm\n', 'game/Data/Skyrim.esm': _p4(fl=1),
                'game/Data/ccFish.esm': _p4(['Skyrim.esm'], 1), 'mo2/mods/Pack/Hoisted.esp': _p4(['Skyrim.esm']),
                'mo2/mods/Pack/Later.esm': _p4(['Skyrim.esm', 'Hoisted.esp'], 1),
                'mo2/mods/Pack/UserA.esp': _p4(['Skyrim.esm', 'Hoisted.esp']),
                'mo2/mods/Pack/UserFish.esp': _p4(['Skyrim.esm', 'ccFish.esm']),
                'mo2/profiles/P/modlist.txt': '+Pack\n',
                'mo2/profiles/P/plugins.txt': '*Skyrim.esm\nccFish.esm\n*UserA.esp\n*Hoisted.esp\n*Later.esm\n*UserFish.esp\n',
            })
            ae([], modops.repair_active_masters(NS(mo2=root / 'mo2', profile_dir=root / 'mo2/profiles/P', game=root / 'game', dry=False)))

    def test_w25_fastpath_install_digests_permutation_and_final_blockers(self):
        def gen(r):
            keys = [f'meshes/dir{i % 3}/sub{i % 2}/f{i}.nif' for i in range(r.randint(2, 12))]
            return ({k: f'{r.randint(1, 999)}:{r.randint(1, 999)}' for k in keys}, r.sample(keys, len(keys)))
        def prop(sample):
            vals, perm = sample
            with _td() as prof:
                put(prof / 'modlist.txt', '+ModA\n')
                ctx = NS(profile_dir=prof)
                with pn(mrules, 'inputs', lambda c, t: dict(vals)):
                    d1 = fp.install_digests(ctx)
                with pn(mrules, 'inputs', lambda c, t: {k: vals[k] for k in perm}):
                    ae(d1, fp.install_digests(ctx))
        self._fa(2501, 40, gen, prop)
        with _td() as prof:
            ctx = NS(profile_dir=prof)
            from modops_done import CRITICAL_ROWS
            all_ids = tuple(dict.fromkeys((*CRITICAL_ROWS, *fp.OFFLINE_ROWS)))
            done_ok = {'rows': [{'id': r, 'status': 'DONE'} for r in all_ids]}
            at(fp.final_blockers(ctx, done_ok))
            wjson(prof / fp.DELETED_RECORDS_REPORT, {'status': 'PASS'})
            at(not fp.final_blockers(ctx, done_ok)
               and all(fp.final_blockers(ctx, {'rows': [{'id': r, 'status': 'FAILED' if r == b else 'DONE'} for r in all_ids]}) for b in all_ids))

    def test_w23_quality_vfs_rank_monotonic_hierarchy(self):
        tiers = _jl((
            '[["Tomato Solitude True PBR","Nordic Ruins PBR","PBR Things"],'
            '["Skurkbro\'s Retexture Project AIO","Vanaheimr - Landscapes - AIO"],'
            '["Vanilla PBR AIO 1.33.1","Static Mesh Improvement Mod - SMIM PBR 2.1"],'
            '["Complex Material Roads","Complex Parallax Snow"],["Nordic Stone 4K","High-Poly Bread"],'
            '["Generic Clutter Pack"],["Skyland Architecture","Ruins 2K"],'
            '["Old Pack 1K","Noble Skyrim","Mod (Legacy)"]]'
        ))
        at(all(msort.quality_vfs_rank(hi) < msort.quality_vfs_rank(lo) for a, b in zip(tiers, tiers[1:]) for hi in a for lo in b))

    def test_w22_w17_normalized_exclusions_and_runtime_incompatible_dlls(self):
        for entry in _jl((
            '[{"exclude_files":["textures\\\\a.dds"]},{"exclude_files":["../escape.dds"]},'
            '{"exclude_files":["meshes/a.nif","MESHES/A.NIF"]},{"exclude_files":["Foo.esp"],"plugins":["Foo.esp"]},'
            '{"exclude_files":["Foo.bsa"]},{"exclude_files":["scripts/foo.pex"]},'
            '{"exclude_files":["skse/plugins/bad.dll"]},{"exclude_files":["skse/plugins/ok.dll"],'
            '"required_files":["skse/plugins/ok.dll"],"runtime_incompatible_dlls":["skse/plugins/ok.dll"]}]'
        )):
            _ar(ME, modops.normalized_exclusions, entry)
        ae(['meshes/bad.nif', 'skse/plugins/old1597.dll', 'OptionalPatch.esp'], modops.normalized_exclusions(_jl((
            '{"exclude_files":["meshes/bad.nif","skse/plugins/old1597.dll","OptionalPatch.esp"],'
            '"runtime_incompatible_dlls":["skse/plugins/old1597.dll"]}'
        ))))

    def test_w20_w19_fomod_assembly_priority_dtd_and_lock_stale_guards(self):
        with _td() as root:
            _ar(ME, modops.read_fomod_xml, put(root / 'dtd.xml', "<!DOCTYPE config [<!ENTITY x 'y'>]><config/>"))
            for pa, pb in _jl('[[0,10],[10,0],[-5,5],[5,-5]]'):
                _wf((src := root / f'src_{pa}_{pb}'), {'a/shared.txt': 'FROM_A', 'b/shared.txt': 'FROM_B', 'fomod/ModuleConfig.xml': (
                    f"<config><requiredInstallFiles><file source='a/shared.txt' destination='shared.txt' priority='{pa}'/>"
                    f"<file source='b/shared.txt' destination='shared.txt' priority='{pb}'/></requiredInstallFiles></config>"
                )})
                modops.assemble_fomod(src, (dst := md(root / f'dst_{pa}_{pb}')), {}, {'name': 'TestMod'})
                ae('FROM_B' if pb >= pa else 'FROM_A', rtxt(dst / 'shared.txt'))
            _wf((src2 := root / 'src_lock'), {'opt1/a.txt': '1', 'opt2/a.txt': '2', 'fomod/ModuleConfig.xml': (
                "<config><installSteps order='Explicit'><installStep name='Step1'><optionalFileGroups order='Explicit'>"
                "<group name='Grp1' type='SelectExactlyOne'><plugins order='Explicit'>"
                "<plugin name='Opt1'><files><file source='opt1/a.txt' destination='a.txt'/></files>"
                "<typeDescriptor><type name='Optional'/></typeDescriptor></plugin>"
                "<plugin name='Opt2'><files><file source='opt2/a.txt' destination='a.txt'/></files>"
                "<typeDescriptor><type name='Optional'/></typeDescriptor></plugin>"
                "</plugins></group></optionalFileGroups></installStep></installSteps></config>"
            )})
            _ar(ME, modops.assemble_fomod, src2, md(root / 'dst_lock'),
                {'fomod_locks': {'1:2': {'0:Step1/Grp1': {'candidates_sha256': '0' * 64, 'choice': ['Opt1']}}}},
                _jl('{"name":"LockMod","modid":1,"fileid":2}'), rx='PRESET_STALE')

    def test_w19_w17_size_tier_assignment_monotonicity_and_cycle_rejection(self):
        policy = msize.size_policy({'scale': _jl('{"size_base":1000,"size_unit":500,"size_max":5000,"size":1000}')})
        ts = _jl('[1000,1500,2000,2500]')
        def gen(r):
            existing = [{'name': f'Base{i}', 'tier': r.choice(ts), 'enabled': True} for i in range(3)]
            rows = []
            for i in range(r.randint(2, 8)):
                reqs = ([r.choice(existing)['name']] if r.random() < 0.5 else []) + ([f'New{r.randrange(i)}'] if i and r.random() < 0.5 else [])
                rows.append({'name': f'New{i}', 'requires': list(dict.fromkeys(reqs)), **({'tier': r.choice(ts)} if r.random() < 0.3 else {})})
            r.shuffle(rows)
            return (existing, rows)
        def prop(sample):
            existing, rows = sample
            assigned = msize.assign_batch_tiers(existing, {'entries': rows}, policy, reporter=None)
            tm = {**{e['name'].casefold(): e['tier'] for e in existing}, **{r['name'].casefold(): assigned[i] for i, r in enumerate(rows)}}
            at(all(tm[r['name'].casefold()] >= tm[q.casefold()] for r in rows for q in r.get('requires', ())))
        self._fa(1901, 60, gen, prop)
        _ar(ME, msize.assign_batch_tiers, [], {'entries': _jl('[{"name":"A","requires":["B"]},{"name":"B","requires":["A"]}]')}, policy, reporter=None)

    def test_w26_save_safety_resize_lock_and_unsafe_plugin_preservation(self):
        def gen(r):
            n = r.randint(2, 7)
            return ([{'name': f'Mod{i}', 'plugins': [f'P{i}.esp']} for i in range(n)],
                    [r.random() < 0.6 for _ in range(n)], [f'P{i}.esp' for i in range(n) if r.random() < 0.5])
        def prop(sample):
            mods, kept, plugs = sample
            lock = msize.resize_save_lock(mods, [m for m, k in zip(mods, kept) if k], plugs, allow_save_loss=False, has_saves=True)
            at((bool(lock) and lock.startswith('QUARANTINED_SAVE_LOCK:'))
               if ({m['plugins'][0].casefold() for m, k in zip(mods, kept) if not k} & {p.casefold() for p in plugs}) else lock is None)
        self._fa(2601, 80, gen, prop)
        with _td() as root:
            r1, r2, r3 = (_rec(b'MISC', 16779264 + k, _sub(b'EDID', f'R{k + 1}\x00'.encode())) for k in range(3))
            _wf(root, {f'{k}/Test.esp': _p4(['Skyrim.esm'], r=_grup(b'MISC', body))
                       for k, body in (('old', r1 + r2), ('drop', r1), ('add', r1 + r2 + r3))})
            save = {'path': root / 'dummy.ess', 'key': ['dummy.ess', 1], 'plugins': {'test.esp'}}
            active = msaves.Files([(old_d := root / 'old')])
            ae((['test.esp'], []), (msaves.unsafe(save, [old_d], [root / 'drop'], active), msaves.unsafe(save, [old_d], [root / 'add'], active)))

    def test_w17_w35_owner_click_and_url_security_invariants(self):
        at(all('verdict' in madd.parse_url(u) for u in _jl((
            '["http://www.nexusmods.com/skyrimspecialedition/mods/123","javascript:alert(1)",'
            '"https://www.nexusmods.com/skyrim/mods/123","https://www.nexusmods.com/skyrimspecialedition/mods/0",'
            '"https://www.nexusmods.com/skyrimspecialedition/mods/123?file_id=1&file_id=2",'
            '"https://github.com/../evil/repo","https://user:pass@github.com/a/b","https://github.com/a/b#frag","-flag-injection"]'
        ))))
        keys = [(r.get('modid'), r.get('fileid')) for r in moc.owner_click_plan(required=_jl((
            '[{"name":"ModA","modid":100,"fileid":200,"url":"https://www.nexusmods.com/skyrimspecialedition/mods/100?tab=files&file_id=200"},'
            '{"name":"ModA dup","modid":100,"fileid":200,"url":"https://www.nexusmods.com/skyrimspecialedition/mods/100?tab=files&file_id=200"},'
            '{"name":"ModB","modid":101,"fileid":201,"url":"https://www.nexusmods.com/skyrimspecialedition/mods/101?tab=files&file_id=201"}]'
        )))['groups']['required']]
        ae(len(set(keys)), len(keys))

    def test_w22_topological_and_sort_mod_priority_random_dags_and_cycles(self):
        def gen_dag(r):
            n = r.randint(2, 10)
            order = r.sample([f'M{i}' for i in range(n)], n)
            return (r.sample(order, n), {order[j]: [order[i] for i in range(j) if r.random() < 0.35] for j in range(n)})
        def prop_dag(sample):
            nodes, deps = sample
            pos = _pos((out := msort.topological(nodes, deps)))
            hpos = _pos(msort.sort_mod_priority(nodes, deps))
            at(set(out) == set(nodes) and len(out) == len(nodes)
               and all(pos[p] < pos[n] and hpos[n] < hpos[p] for n, ps in deps.items() for p in ps))
        self._fa(2201, 100, gen_dag, prop_dag)
        r = random.Random(2202)
        for _ in range(30):
            k = r.randint(2, 6)
            nodes = [f'C{i}' for i in range(k)]
            _ar(ValueError, msort.topological, nodes, {nodes[i]: [nodes[(i + 1) % k]] for i in range(k)})

    def test_w25_pgpatcher_and_repair_lowest_priority_hierarchy(self):
        r = random.Random(2505)
        pool, tops, under, regs = _jl((
            '[["ModOps - CHT Fill","ModOps - Conflict Patch","ModOps - Face Forward","DynDOLOD Output",'
            '"TexGen Output","EasyNPC Output","PGPatcher Output","BodySlide Output","Pandora Output","Normal Mod A","Normal Mod B"],'
            '["ModOps - CHT Fill","ModOps - Conflict Patch","DynDOLOD Output","EasyNPC Output"],'
            '["BodySlide Output","Pandora Output","Normal Mod A"],["Normal Mod A","Normal Mod B"]]'
        ))
        pool += [msort.REPAIR_MOD, msort.SOURCES]
        for _ in range(40):
            pos = _pos(msort.pgpatcher_priority((shuf := r.sample(pool, len(pool)))))
            at(all(pos[t] < pos['PGPatcher Output'] for t in tops) and all(pos['PGPatcher Output'] < pos[u] for u in under)
               and all(pos['BodySlide Output'] < pos[x] and pos['Pandora Output'] < pos[x] for x in regs)
               and [msort.REPAIR_MOD, msort.SOURCES] == msort.repair_lowest_priority(shuf)[-2:])

    def test_w36_4_grow_plan_measured_precedence(self):
        cat, add, meas = _jl((
            '[{"scale":{"size_base":1000,"size_unit":500,"size_max":5000,"size":1000},'
            '"entries":[{"name":"BaseMod","tier":1000,"enabled":true,"plugins":["Base.esp"],"light":false}]},'
            '{"entries":[{"name":"NewMod","tier":1000,"plugins":["New.esp"],"light":false,"kind":"nexus","modid":12345,'
            '"fileid":67890,"category":"Core","version":"1.0","file_name":"NewMod 1.0","file_version":"1.0",'
            '"runtime_evidence":"verified","why":"test grow_plan","sources":["https://www.nexusmods.com/skyrimspecialedition/mods/12345"],'
            '"requires":[],"archive":"","cht":null}]},{"measured":1,"assumed":0,"unreadable":0,"safe_esl_candidates":0}]'
        ))
        def prop(sample):
            f, l = sample
            got = modops.grow_plan(cat, add, measured={**meas, 'full': f, 'light': l, 'projected_full': f, 'projected_light': l})[3]
            ae((f, l), (got.get('full'), got.get('light')))
        self._fa(3604, 30, lambda r: (r.randint(5, 240), r.randint(10, 3500)), prop)

    def test_w36_3_utf16_translation_recovery_property(self):
        def gen(r):
            return (r.choice(('utf-8', 'utf-8-sig', 'cp1252')),
                    [(f'$KEY_{i}', f'Label {i} val {r.randint(1, 99)}') for i in range(r.randint(1, 6))], r.random() < 0.4)
        def prop(sample):
            enc, pairs, pua = sample
            lines = [f'{k}\t{v}' for k, v in pairs] + (['$BAD_PUA\t\ue001broken'] if pua and enc != 'cp1252' else [])
            with _td() as root:
                p_top = put(root / 'mod_english.txt', ('\r\n'.join(lines) + '\r\n').encode(enc))
                rec = mtr.translation_source(NS(providers={'interface/translations/mod_english.txt': [
                    ('Base', put(root / 'base_english.txt', b'\xff\xfe' + '$BASE\tBaseVal\r\n'.encode('utf-16-le'))), ('Top', p_top)]}),
                    'interface/translations/mod_english.txt', p_top)
                parsed = dict(mtr._translation_txt_pairs(rec))
                at(rec.startswith(b'\xff\xfe') and parsed.get('$base') == 'BaseVal'
                   and all(parsed.get(k.casefold()) == v for k, v in pairs) and (not (pua and enc != 'cp1252') or '$bad_pua' not in parsed))
        self._fa(3603, 45, gen, prop)

    def test_w36_3_autodebug_can_quarantine_random_master_dags(self):
        def prop(sample):
            has_reg, has_mo = sample
            with _td() as root:
                put((mo2 := root / 'mo2') / 'mods/TargetMod/Target.esp', _p4(['Skyrim.esm']))
                mods = ['TargetMod']
                plugs = ['*Target.esp']
                entries = [_jl('{"name":"TargetMod","plugins":["Target.esp"],"enabled":true}')]
                for on, mn, pn_ in ((has_mo, 'ModOps - CHT Fill', 'ModOps - CHT Fill - Target.esp'), (has_reg, 'ConsumerMod', 'Consumer.esp')):
                    if on:
                        put(mo2 / 'mods' / mn / pn_, _p4(['Skyrim.esm', 'Target.esp']))
                        mods.insert(0, mn)
                        plugs.append('*' + pn_)
                        entries.append({'name': mn, 'plugins': [pn_], 'enabled': True})
                _wf((prof := mo2 / 'profiles/P'), {'modlist.txt': '\n'.join('+' + m for m in mods) + '\n', 'plugins.txt': '\n'.join(plugs) + '\n'})
                ok, reason = mad.can_quarantine(NS(mo2=mo2, profile_dir=prof, game=None, catalogue=None), 'TargetMod', entries)
                at((not ok and 'MASTER_OF_ACTIVE_PLUGIN' in reason) if has_reg else ok)
        self._fa(36031, 24, lambda r: (r.random() < 0.5, r.random() < 0.7), prop)

    def test_w36_2_check_terrain_colour_and_worldspace_classification(self):
        worlds, rgbs = _jl((
            '[["Tamriel","DLC2SolstheimWorld","DLC01FalmerValley","GlenmorilDreamWorld","Coldharbour"],'
            '{"good":[80,90,70],"purple":[220,10,220],"black":[0,1,2]}]'
        ))
        def prop(sample):
            world, mode = sample
            with _td() as out:
                for lvl in (4, 8, 16, 32):
                    for sd, ext in ((f'textures/terrain/{world}', '.dds'), (f'textures/terrain/{world}', '_n.dds'), (f'meshes/terrain/{world}', '.btr')):
                        put(out / sd / f'{world}.{lvl}.0.0{ext}', b'X')
                with po(mgr, 'tile_colours', se=lambda fs, *a, **kw: [(tuple(rgbs[mode]), 15) for _ in fs]):
                    try:
                        mgr.check_terrain(out, [world], 'texconv.exe')
                        failed = False
                    except mgr.AutogenError as exc:
                        failed = 'TERRAIN_BAD_COLOUR' in str(exc)
                ae(mode == 'purple' or (mode == 'black' and mgr._is_core_terrain_world(world)), failed)
        self._fa(3602, 40, lambda r: (r.choice(worlds), r.choice(('good', 'purple', 'black'))), prop)

    def test_w36_1_compat_cache_state_machine_no_transient_poisoning(self):
        states, base = _jl((
            '[["MATCH","NO_MATCH","API_UNAVAILABLE","NAME_ONLY"],'
            '{"id":"c1","nexus_modid":999,"trigger_plugin":"A.esp","patch_plugins":["A_B.esp"],"patch_files":[],"status":"NEEDS_FILE"}]'
        ))
        def prop(seq):
            cache = {}
            key = mcp._cache_key(base)
            last = None
            for step, st in enumerate(seq):
                mcp._cache_store({'candidates': [{**base, 'file_check': st, 'file_id': 500 + step if st == 'MATCH' else None, 'file_name': 'Patch.7z'}]},
                                 cache, 1000.0 + step * 10.0, {'c1'})
                if st not in mcp._TRANSIENT:
                    last = st
                at((key not in cache or cache[key].get('check') not in mcp._TRANSIENT)
                   and (last != 'MATCH' or (key in cache and cache[key].get('check') == 'MATCH')))
        self._fa(3601, 60, lambda r: [r.choice(states) for _ in range(r.randint(2, 8))], prop, _shrink_list)

    def test_w28_w23_spel_remapping_and_graphql_complexity_bound(self):
        for n in (1, 15, 20, 45, 100):
            qs = []
            msrc._batch_mod_contents([(1000 + i, 5000 + i) for i in range(n)], query_fn=lambda q, _v: qs.append(q) or {}, contents_fn=None, calls=[0], cap=100)
            at(all(q.count(':modFileContents(') <= 40 for q in qs))
        bases = ['BaseA.esm', 'BaseB.esm', 'BaseC.esm']
        efit = pk('<fII', 25.0, 0, 10)
        spit = pk('<IIIIIIfIf', 10, 0, 0, 0, 0, 0, 0.5, 0, 0.0)
        enit = pk('<IIIIIIIII', 10, 0, 0, 0, 0, 0, 0, 0, 0)
        def pack(fb, fe, title, lnams):
            ef = _sub(b'EFID', U32(fe)) + _sub(b'EFIT', efit)
            return (_grup(b'SPEL', _rec(b'SPEL', fb, _sub(b'EDID', b'Fire\x00') + _sub(b'FULL', title) + _sub(b'SPIT', spit) + ef))
                    + _grup(b'ENCH', _rec(b'ENCH', fb + 1, _sub(b'EDID', b'Ench\x00') + _sub(b'FULL', title) + _sub(b'ENIT', enit) + ef))
                    + _grup(b'FLST', _rec(b'FLST', fb + 2, _sub(b'EDID', b'List\x00') + b''.join(_sub(b'LNAM', U32(x)) for x in lnams))))
        def prop(sample):
            ml, mw, pick, flip = sample
            ba_l = ml.index('BaseA.esm') << 24
            ba_w = mw.index('BaseA.esm') << 24
            pk_l = ml.index(pick) << 24
            with _td() as root:
                files = [
                    (root / 'Skyrim.esm', _p4(fl=1)),
                    (root / 'BaseA.esm', _p4(['Skyrim.esm'], 1, pack(16779264, 16779520, b'Base\x00', [16779520]))),
                    (root / 'BaseB.esm', _p4(['Skyrim.esm'], 1)), (root / 'BaseC.esm', _p4(['Skyrim.esm'], 1)),
                    (root / 'Loser.esp', _p4(ml, r=pack(ba_l | 2048, pk_l | 2305, b'Base\x00', [ba_l | 2304, pk_l | 2306]))),
                    (root / 'Winner.esp', _p4(mw, r=pack(ba_w | 2048, ba_w | 2304, b'Win\x00', [ba_w | 2304]))),
                ]
                meta = _scan_meta(files, own_master=True)
                pos = _pos(p.name.casefold() for p, _ in files)
                fwd = {**_jl('{"loser":"loser.esp","base":"basea.esm","tags":[],"reason":"A_ONLY"}'), 'class': cr.FORWARD_A}
                with cp.Reader(meta) as reader:
                    built = []
                    for rt, oid, sk, want in ((b'SPEL', 2048, 'EFID', [(pick.casefold(), 2305)]), (b'ENCH', 2049, 'EFID', [(pick.casefold(), 2305)]),
                                              (b'FLST', 2050, 'LNAM', [('basea.esm', 2304), (pick.casefold(), 2306)])):
                        rb = cp.build_record({'rk': ('basea.esm', oid, rt), 'winner': 'winner.esp', 'later_gen': [], 'forwards': [{**fwd, 'sub': sk}]},
                                             reader, meta, lambda _p, _o: b'MGEF', pos)
                        ae(want, [ps[0].key for tag, ps in rb['subs'] if tag == sk])
                        built.append(('rec', rb))
                names = [p.name for p, _ in files]
                ae(cp.build_plugin(built, names, meta)[0], cp.build_plugin(list(reversed(built)) if flip else built, names, meta)[0])
        self._fa(2823, 14, lambda r: (['Skyrim.esm', *r.sample(bases, 3)], ['Skyrim.esm', *r.sample(bases, 3)], r.choice(bases), r.choice((0, 1))), prop)

    def test_w24_cjk_digit_preservation_session_saves_and_vmad_mtime_guard(self):
        at(mtr.batch_problems('HotKey: CombAttack(3rd)', '連段攻擊（第3人稱）') is None
           and mtr.batch_problems('HotKey: CombAttack(3rd)', '連段攻擊（第三人稱）') is not None)
        with _td() as root:
            own = put((prof := root / 'prof') / 'saves/Autosave1_Owner.ess', b'OWNER_DATA_V1')
            os.utime(put(root / 'bak/saves-20260101/profile/Autosave1_Owner.ess', b'OWNER_DATA_V1'),
                     ns=((st := own.stat()).st_atime_ns, st.st_mtime_ns))
            note = {}
            with po(mstab, 'skyrim_pids', []), mwq.SessionSaves(NS(profile_dir=prof, ini=md(root / 'ini/Saves').parent, backup=root / 'bak'), note):
                own.unlink()
                put(prof / 'saves/ModOps_QA_Temp.ess', b'QA_TEMP')
            at(own.is_file() and b'OWNER_DATA_V1' == rbytes(own) and not (prof / 'saves/ModOps_QA_Temp.ess').exists())
            ae(_jl('[["Autosave1_Owner.ess"],["ModOps_QA_Temp.ess"],[]]'), [note['session_saves'][k] for k in ('restored', 'removed', 'lost')])
        with _td() as root:
            s1 = vfs.vmad_scan_plugin((p := put(root / 'Fresh.esp', _p4(fl=1))))['status']
            put(p, b'NOT_A_PLUGIN' + b'\x00' * 20)
            ae(('PASS', 'MALFORMED'), (s1, vfs.vmad_scan_plugin(p)['status']))

    def test_w36_4_add_replace_cascade_case_insensitive_and_settle_rollback(self):
        new_e, scale, pl0, cd0 = _jl((
            '[{"name":"NewQuest 2.0","kind":"nexus","modid":91999,"fileid":2,"version":"2.0","file_name":"NewQuest 2.0",'
            '"file_version":"2.0","category":"9 Quests, new lands, dungeons, followers","runtime_evidence":"verified",'
            '"why":"replace test","sources":["https://www.nexusmods.com/skyrimspecialedition/mods/91999"],'
            '"requires":[],"archive":"","cht":null,"enabled":true,"plugins":["NewQuest.esp"],"light":false,"tier":1000},'
            '{"size_base":1000,"size_unit":500,"size_max":5000,"size":1000},'
            '{"decision":"REPLACE","allow_replace":true,"replaces":["OldQuest 1.0"],"archive":"","lights":{}},'
            '{"kind":"replaces","verdict":"ACCEPT","name":"NewQuest 2.0","replaces":["OldQuest 1.0"],"clicks":0,"new_game":false}]'
        ))
        def prop(sample):
            n_sole, n_hub, cf = sample
            with _td() as root:
                mo2 = root / 'mo2'
                prof = md(root / 'mo2/profiles/P')
                cat_p = root / 'cat.json'
                old = 'OldQuest 1.0'
                def ent(nm, mid, **kw):
                    md(mo2 / 'mods' / nm)
                    return {'name': nm, 'kind': 'nexus', 'modid': mid, 'fileid': 1, 'enabled': True, 'tier': 1000, **kw}
                entries = [ent(old, 91001, plugins=['OldQuest.esp']), ent('OtherBase', 91002, plugins=[]),
                           *(ent(f'SoleDep{i}', 91100 + i, requires=[cf(old)]) for i in range(n_sole)),
                           *(ent(f'MultiHub{i}', 91200 + i, requires=[cf(old), 'OtherBase'], patch_for=[cf(old), 'OtherBase']) for i in range(n_hub))]
                orig_ml = '\n'.join([f'+{cf(old)}', '+OtherBase', *(f'+{cf(f"SoleDep{i}")}' for i in range(n_sole)),
                                     *(f'+MultiHub{i}' for i in range(n_hub))]) + '\n'
                wjson(cat_p, {'scale': scale, 'entries': entries})
                ml = put(prof / 'modlist.txt', orig_ml)
                ctx = NS(mo2=mo2, profile_dir=prof, catalogue=cat_p, downloads=root / 'dl', dry=False, game=None, rules={}, size=1000, command='add', lang='zh')
                plan = {**pl0, 'cascade_disable': [f'SoleDep{i}' for i in range(n_sole)],
                        'rows': [{'url': 'https://www.nexusmods.com/skyrimspecialedition/mods/91999', 'file_id': 2, 'verdict': 'ACCEPT', 'entry': new_e}]}
                sha = madd.hash_file(cat_p)
                def stage(pl):
                    tk = madd._token(pl, (cd := dict(cd0)), sha)
                    wjson(prof / madd.STATE, {'token': tk, 'catalogue_sha256': sha, 'card': {**cd, 'token': tk}, 'plan': pl})
                    return tk
                for pl, kw in (({**plan, 'allow_replace': False}, {}), (plan, {'allow_replace': False})):
                    _ar(ME, madd.accept, ctx, stage(pl), **kw)
                    at((mo2 / 'mods' / old).is_dir() and rtxt(ml) == orig_ml)
                madd.accept(ctx, stage(plan), allow_replace=None if n_sole % 2 else True)
                cur = modops.load_json(cat_p)['entries']
                on = {e['name'].casefold() for e in cur if e.get('enabled', True) and not e.get('profile_disabled')}
                at(old.casefold() not in {ln[1:].strip().casefold() for ln in rtxt(ml).splitlines() if ln.startswith('+')}
                   and all(ref.casefold() in on for e in cur if e['name'].casefold() in on for f in ('requires', 'patch_for') for ref in (e.get(f) or ())))
                madd.settle(ctx, 1, 'NewQuest.esp crashed')
                def norm(es):
                    return {e['name']: {k: v for k, v in e.items() if k != 'priority'} for e in es}
                at((mo2 / 'mods' / old).is_dir() and rtxt(ml) == orig_ml and norm(modops.load_json(cat_p)['entries']) == norm(entries))
        self._fa(36041, 20, lambda r: (r.randint(1, 3), r.randint(1, 2), r.choice((str.lower, str.upper, str.title))), prop)

    def test_w36_5_translate_profile_concurrent_timeout_tolerance(self):
        lst, gap0 = _jl((
            '[{"backends":[{"name":"agy","status":"AVAILABLE","models":["gemini-4-neon-medium"]}],'
            '"jobs":{"translate":[{"backend":"agy","model":"gemini-4-neon-medium"}]}},'
            '{"class":"EN","mod":"M","surface":"plugin_text","record":"MISC","subrecord":"FULL","plugin":"M.esp","parsed":0}]'
        ))
        def run_case(workers, total, fail_idx, gate=None):
            with _td() as root:
                scan = NS(gaps=[{**gap0, 'text': f'Synthetic lantern {i} glows softly.'} for i in range(total)],
                          parsed=_jl('[{"record":{"localized":false}}]'), winners={}, harvested={})
                fails = {f'Synthetic lantern {i} glows softly.' for i in fail_idx}
                seen = [0]
                lock = threading.Lock()
                def runner(_j, payload, **_kw):
                    if (txt := _jl(payload)['items'][0]['text']) in fails:
                        if gate:
                            with lock:
                                seen[0] += 1
                                if seen[0] >= len(fails):
                                    gate.set()
                        return _jl('{"ok":false,"status":"ERROR","error":"TIMEOUT_TREE_TERMINATED"}')
                    if gate:
                        gate.wait(2.0)
                    return {'ok': True, 'status': 'OK', 'answer': {txt: f'合成燈籠 {txt.split()[2]} 柔和發光。'}}
                with pn(mmt, 'DEFAULT_BATCH_SIZE', 1), po(mtr, 'load_dictionary', {}):
                    return mmt.translate_profile(NS(profile_dir=md(root / 'prof'), game=root, catalogue=root / 'cat.json'),
                                                 scan=scan, listing=lst, runner=runner, max_batches=total + 2, workers=workers,
                                                 official_loader=lambda *a: _jl('{"entries":{},"ambiguous":{},"sources":[]}'), report=lambda *_: None)
        self._fa(3605, 8, lambda r: (r.choice((1, 2, 4)), r.choice((1, 2)), r.randint(1, 2)),
                 lambda s: at((res := run_case(s[0], s[1] + s[2], range(s[1]))).get('breaker') != 'TIMEOUT' and res.get('accepted_batches') == s[2]))
        r_ok = run_case(None, 3, (0, 1))
        r_wave = run_case(10, 14, (0, 1, 2), gate=threading.Event())
        ae(_jl('[[null,1],"TIMEOUT",[null,11]]'),
           [[r_ok.get('breaker'), r_ok.get('accepted_batches')], run_case(None, 4, (0, 1, 2)).get('breaker'),
            [r_wave.get('breaker'), r_wave.get('accepted_batches')]])

    def test_w36_6_lod_effective_load_order_and_xlodgen_permutations(self):
        with _td() as root:
            cache = {}
            def plug(name, flags, ms):
                if (key := (name, flags, tuple(ms))) not in cache:
                    cache[key] = put(root / f'p{len(cache)}_{name}', _p4(list(ms), flags))
                return cache[key]
            def gen_lod(r):
                content = [f'Mod{i}.esp' for i in range(r.randint(2, 3))]
                esls = [f'Patch{i}.esl' for i in range(r.randint(1, 2))]
                occ = r.choice((False, True))
                names = ['Skyrim.esm', *content, *esls, 'DynDOLOD.esm', 'DynDOLOD.esp', *(['Occlusion.esp'] if occ else [])]
                ms = {**_jl('{"Skyrim.esm":[],"DynDOLOD.esm":["Skyrim.esm"],"DynDOLOD.esp":["Skyrim.esm","DynDOLOD.esm"]}'),
                      **({'Occlusion.esp': ['Skyrim.esm', 'DynDOLOD.esm']} if occ else {}), **{c: ['Skyrim.esm'] for c in content}}
                for e in esls:
                    pool = ['Skyrim.esm', 'DynDOLOD.esm'] + ([r.choice(['DynDOLOD.esp', *(['Occlusion.esp'] if occ else [])])] if r.random() < 0.45 else [])
                    ms[e] = list(dict.fromkeys(['Skyrim.esm', r.choice(pool)]))
                return (['Skyrim.esm', *r.sample(names[1:], len(names) - 1)], {n: n.endswith(('.esm', '.esl')) for n in names}, ms)
            def prop_lod(sample):
                names, mf, ms = sample
                placed = mlod.place_lod_plugins(names, mf.__getitem__, masters_of=ms.__getitem__)
                probs = mlod.placement_problems(placed, mf.__getitem__, masters_of=ms.__getitem__)
                idx = _pos(n.casefold() for n in vfs.effective_load_order(
                    placed, {n.casefold(): {'path': plug(n, int(mf[n]), ms[n])} for n in placed}, implicit=()))
                at(all(idx[m.casefold()] < idx[n.casefold()] for n in placed for m in ms[n])
                   and any(p.startswith('LOD_MASTER_HOIST:') for p in probs) == any(
                       idx[l.casefold()] < idx[c.casefold()] for l in ('DynDOLOD.esp', 'Occlusion.esp') if l in mf and not mf[l]
                       for c in placed if not mf[c] and c not in ('DynDOLOD.esp', 'Occlusion.esp')))
            self._fa(36061, 24, gen_lod, prop_lod)
        with _td() as root:
            put(root / 'game/Data/Skyrim.esm', _p4(fl=1))
            def make_esl(wb, wf, cf, rf, lf=None, lb=b'\x01'):
                ch = _rec(b'REFR', rf, _sub(b'NAME', U32(16))) + (_rec(b'LAND', lf, _sub(b'VHGT', lb * 8)) if lf is not None else b'')
                return _p4(['Skyrim.esm'], 512, _grup(b'WRLD', _rec(b'WRLD', 60, wb, flags=wf) + _grup(60, _grup(b'\x00' * 4,
                    _grup(b'\x00' * 4, _rec(b'CELL', cf, _sub(b'XCLC', pk('<ii', 0, 0))) + _grup(cf, _grup(cf, ch, 9), 6), 5), 4), 1)))
            edid = _sub(b'EDID', b'Tamriel\x00')
            esls = (
                ('Plain', 'Plain.esl', make_esl(edid, 0, 16779264, 16779265)),
                ('Mhdt', 'Mhdt.esl', make_esl(edid + _sub(b'MHDT', b'\x02' * 16), 0, 16779280, 16779281)),
                ('Xxxx', 'Xxxx.esl', make_esl(edid + b'XXXX' + pk('<HI', 4, 70000) + b'OFST' + pk('<H', 0) + b'U' * 70000, 0, 16779296, 16779297)),
                ('Comp', 'Comp.esl', make_esl(U32(len((raw_c := edid + _sub(b'OFST', b'\x01\x02\x03\x04'))))
                                              + zlib.compress(raw_c), 262144, 16779312, 16779313)),
            )
            for nm, plg, data in (*esls, ('Land1', 'Land1.esp', make_esl(edid, 0, 2304, 16779521, 2306, b'\x01')),
                                  ('Land2', 'Land2.esp', make_esl(edid, 0, 2304, 16779521, 2306, b'\x02'))):
                put(root / 'mo2/mods' / nm / plg, data)
            put((prof := root / 'mo2/profiles/P') / 'modlist.txt', '\n'.join('+' + m for m in 'Land2 Land1 Comp Xxxx Mhdt Plain'.split()) + '\n')
            ctx = NS(mo2=root / 'mo2', profile_dir=prof, game=root / 'game', catalogue=None, dry=True)
            def dig(ps):
                put(prof / 'plugins.txt', '\n'.join('*' + n for n in ps) + '\n')
                return mrules.digest(mrules.inputs(ctx, 'xlodgen'))
            ref = dig((base_names := [p for _, p, _ in esls]))
            r = random.Random(36062)
            at(all(ref == dig(r.sample(base_names, len(base_names))) for _ in range(10)) and dig(['Land1.esp', 'Land2.esp']) != dig(['Land2.esp', 'Land1.esp']))

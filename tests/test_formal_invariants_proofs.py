from __future__ import annotations
import ast, contextlib, datetime, functools, hashlib, io, itertools, json, os, random, re, shutil, struct
import subprocess, sys, tempfile, threading, time, tracemalloc, unittest, zipfile, zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import mock
from fixture import CHILD_LIMIT, ROOT, FakeClock, FakeMO2, FakeRenewal, modops, put, quiet, zip_file, TOOLS, pn, po, rbytes, rjson, rtxt, wjson, ae, af, ain, at
import modops_audit as audit, modops_autodebug as ad, modops_bashtags as bt, modops_hostlock as hl, modops_lod as lod, modops_nexus_api as nx
import modops_size as size, modops_sort as sort, modops_stability as st, modops_translate as tr, modops_vfs_engine as vfs, modops_build_pipeline as bp
import modops_conflict_patch as cp, modops_faceforward as ff, modops_requirements as rq, modops_sources as src, modops_tool_engine as te
import modops_autogen as ag, modops_models as models, modops_net as net, modops_shared, modops_systemone as systemone, modops_uiqa as uiqa
import test_capstone_go_gates as cap, test_m5b_optimize_and_doctor as _os, test_p3_conflict_patch as cpt, test_smoke_compact as sc
import test_p3_order_faces_textures as pf, test_property_bug_regressions as _p, test_smoke_translate as ts
from test_smoke_autodebug import minidump
from _helpers import group, plugin_bytes, record, sub, z
_jl = json.loads
SEED = _p.SEED
TC = unittest.TestCase
pk = struct.pack
prod = itertools.product

def _r(k):
    return random.Random(f'{SEED}:{k}')

def _rnd(k):
    r = _r(k)
    return r, r.choice, r.randint, r.random

@contextlib.contextmanager
def _td():
    with tempfile.TemporaryDirectory() as d:
        yield Path(d)

def _q():
    return contextlib.redirect_stdout(io.StringIO())

def _w(d, files):
    for k, v in files.items():
        put(d / k, v)

def _sha(b):
    return hashlib.sha256(b).hexdigest()

def _ep(**kw):
    return mock.patch.dict(os.environ, kw)

def _g(d, ks):
    return [functools.reduce(lambda o, k: o[int(k) if k.isdigit() else k], p.split('.'), d) for p in ks.split()]

def _ar(exc, fn, *a, rx=None, **kw):
    try:
        fn(*a, **kw)
    except exc as e:
        if rx and not re.search(rx, str(e)):
            raise AssertionError(f'{rx!r} not in {e!r}')
        return e
    raise AssertionError(f'{exc} not raised')

@functools.lru_cache(maxsize=None)
def tree(name):
    return ast.parse(rtxt(TOOLS / name))

def all_trees():
    return [(p.name, tree(p.name)) for p in sorted(TOOLS.glob('*.py'))]

def func(name, fn):
    return next(n for n in ast.walk(tree(name)) if isinstance(n, ast.FunctionDef) and n.name == fn)

@functools.lru_cache(maxsize=None)
def call_nodes(node):
    return [(getattr(c.func, 'id', getattr(c.func, 'attr', None)), c) for c in ast.walk(node) if isinstance(c, ast.Call)]

def calls(node, *names):
    return [c for n, c in call_nodes(node) if n in names]

def first_line(node, *names):
    return min((c.lineno for c in calls(node, *names)), default=None)

class INV1SaveBackupBeforeLaunch(TC):

    def test_every_launch_site_is_enumerated_and_guarded(self):
        def has(nd):
            return any(isinstance(c, ast.Constant) and c.value == 'moshortcut://:SKSE' for c in ast.walk(nd))
        def named(f):
            return min((n.lineno for n in ast.walk(f) if 'live_world_probe' in (getattr(n, 'id', ''), getattr(n, 'attr', ''))), default=None)
        launch = func('modops.py', 'launch')
        users = {(name, f.name): f for name, t in all_trees() for f in ast.walk(t) if isinstance(f, ast.FunctionDef) and named(f)}
        ae(({('modops.py', 'launch'), ('modops_worldqa.py', '_run')}, ['live_world_probe'],
            {('modops_worldqa.py', 'world_qa'), ('modops_tour.py', 'run')}),
           ({(name, fn.name) for name, t in all_trees() if 'moshortcut://:SKSE' in rtxt(TOOLS / name)
             for fn in ast.walk(t) if isinstance(fn, ast.FunctionDef) and has(fn)
             and not any(has(g) for g in ast.walk(fn) if isinstance(g, ast.FunctionDef) and g is not fn)},
            sorted({f.name for f in ast.walk(tree('modops_worldqa.py')) if isinstance(f, ast.FunctionDef) and f.name != '_run' and calls(f, '_run')}),
            set(users)))
        at(first_line(launch, 'game_save_backup') < next(c.lineno for c in ast.walk(launch)
           if isinstance(c, ast.Constant) and c.value == 'moshortcut://:SKSE')
           and all(first_line(f, 'game_save_backup') < named(f) for f in users.values()))

    def test_launch_budget_refuses_without_a_backup_manifest(self):
        with _td() as d, po(modops, 'backup_saves', str(d)):
            ctx = NS(_go_launch_budget=modops.GameLaunchBudget())
            _ar(modops.ModopsError, modops.game_save_backup, ctx, rx='manifest missing')
            put(d / 'manifest.json', '{}')
            ae(d, modops.game_save_backup(ctx))

class INV2AtomicGameRoot(TC):

    def test_root_copies_are_durable_and_atomic(self):
        at(any(k.arg == 'durable' and getattr(k.value, 'value', None) is True
               for c in calls(func('modops.py', '_root_copy'), 'atomic_replace_bytes') for k in c.keywords)
           and all(not calls((nd := func('modops.py', fn)), *'copy copy2 copyfile copyfileobj write_bytes'.split())
                   and calls(nd, '_root_copy') for fn in ('ensure_skse', 'ensure_engine_part2')))
        with _td() as d:
            s = put(d / 's.dll', b'MZ' + os.urandom(64))
            dst = put(d / 'd.dll', b'MZ')
            with po(modops.shutil, 'copy2', se=AssertionError('non-atomic copy')):
                modops._root_copy(s, dst)
            ae(rbytes(s), rbytes(dst))

class INV3HashBeforeInstall(TC):

    def test_renew_install_refuses_every_archive_without_a_matching_pin(self):
        ae(1, len(calls(tree('modops_size.py'), '_unpack_candidate')))
        with _td() as d:
            arc = zip_file(d / 'm.zip', {'a.esp': b'TES4'})
            raw = rbytes(arc)
            sha = _sha(raw)
            md5 = hashlib.md5(raw).hexdigest()
            with po(size, '_locate_archive', arc):
                for n, (s, m) in enumerate(prod((None, '', '0' * 64, sha, sha.upper()), (None, '', '0' * 32, md5))):
                    cand = {k: v for k, v in (('id', 'x'), ('sha256', s), ('md5', m)) if v is not None}
                    dest = d / f'out{n}'
                    if bool(s or m) and (not s or s.lower() == sha) and (not m or m == md5):
                        size._unpack_candidate(cand, dest, NS())
                        at((dest / 'a.esp').is_file())
                    else:
                        _ar(ValueError, size._unpack_candidate, cand, dest, NS(), rx='UNVERIFIED_ARCHIVE_REFUSED')
                        af(dest.exists())

class INV4NoAutomatedNexusDownload(TC):

    def test_no_tool_downloads_from_the_nexus_website(self):
        texts = {p.name: rtxt(p) for p in TOOLS.glob('*.py')}
        ae((['modops_nexus_api.py'], []),
           ([n for n, s in texts.items() if 'download_link' in s], [n for n, s in texts.items() if 'Core/Libs/Common/' in s]))

class INV5CapacityOrderIdempotency(TC):

    def test_limits_and_esl_hedr_ranges(self):
        ae((254, 4096), (st.FULL_LIMIT, st.LIGHT_LIMIT))
        r = _r('INV5e')
        for _ in range(200):
            hedr = r.choice((1.7, 1.71, None, 0.94, 1.705))
            ids = [r.randrange(4352) for _ in range(r.randint(0, 6))]
            ae(all((1 if (hedr or 0) >= 1.705 else 2048) <= x <= 4095 for x in ids),
               st.eligibility({'flags': 0, 'new_records': len(ids), 'new_ids': ids, 'hedr_version': hedr})[0])

    def test_topological_sort_respects_edges_and_is_idempotent_on_200_dags(self):
        r, ch, ri, rr = _rnd('INV5s')
        for _ in range(200):
            nodes = [f'p{n}.esp' for n in range(ri(1, 25))]
            r.shuffle(nodes)
            pos = {n: k for k, n in enumerate(sorted(nodes))}
            pred = {n: {m for m in nodes if pos[m] < pos[n] and rr() < 0.15} for n in nodes}
            rank = ch((None, {n: ri(0, 5) for n in nodes}))
            out = sort.topological(nodes, pred, rank)
            idx = {n: k for k, n in enumerate(out)}
            at(sorted(nodes) == sorted(out) and all(idx[m] < idx[n] for n in nodes for m in pred[n])
               and out == sort.topological(out, pred, rank))
        _ar(ValueError, sort.topological, ['a', 'b'], {'a': {'b'}, 'b': {'a'}}, rx='cycle')

    def test_dyndolod_esm_precedes_every_plugin_that_masters_it(self):
        r, _, ri, rr = _rnd('INV5l')
        def ism(n):
            return n.casefold().endswith('.esm')
        for _ in range(200):
            names = [f'm{n}.esm' for n in range(ri(0, 4))] + [f'p{n}.esp' for n in range(ri(0, 8))] + ['DynDOLOD.esm', 'DynDOLOD.esp'][:ri(1, 2)]
            r.shuffle(names)
            needs = {n for n in names if not n.casefold().startswith('dyndolod') and rr() < 0.3}
            def mof(n):
                return ['DynDOLOD.esm'] if n in needs else []
            out = lod.place_lod_plugins(names, ism, masters_of=mof)
            at(sorted(names) == sorted(out) and all(out.index('DynDOLOD.esm') < out.index(n) for n in needs)
               and out == lod.place_lod_plugins(out, ism, masters_of=mof))

class INV8HostLock(TC):

    def setUp(self):
        self.lock = self.enterContext(_td()) / 'host.lock'
        self.enterContext(_ep(**{hl.LOCK_ENV: str(self.lock)}))
        os.environ.pop(hl.TOKEN_ENV, None)

    def test_bootstrap_go_holds_the_lock(self):
        main = next(n for n in tree('modops_bootstrap.py').body if isinstance(n, ast.If) and '__main__' in ast.unparse(n.test))
        at((ws := [w for w in ast.walk(main) if isinstance(w, ast.With) and 'modops_hostlock.held' in ast.unparse(w.items[0].context_expr)])
           and calls(ws[0], 'main'))

    def test_empty_and_dead_locks_recover_fast_live_locks_refuse(self):
        for body in (b'', b'{', json.dumps({'pid': 2 ** 31 - 7, 'start': 'gone', 'token': 'x'}).encode()):
            os.utime(put(self.lock, body), (time.time() - 60,) * 2)
            t = time.monotonic()
            with hl.held('proof', timeout=2, poll=0.01) as token:
                ae(token, rjson(self.lock)['token'])
            at(time.monotonic() - t < 2 and not list(self.lock.parent.glob('*.stale')))
        wjson(self.lock, {**hl.owner_record(), 'token': 'live'})
        with self.assertRaises(hl.HostLockError), hl.held('proof', timeout=0.05, poll=0.01):
            pass
        ae('live', rjson(self.lock)['token'])

    def test_takeover_renames_before_it_deletes(self):
        held = func('modops_hostlock.py', 'held')
        at(first_line(held, 'replace') < first_line(held, 'unlink')
           and ['grave.unlink', 'path.unlink'] == sorted(ast.unparse(c.func) for c in calls(held, 'unlink'))
           and '== token' in ast.unparse(next(n for n in ast.walk(held) if isinstance(n, ast.If)
                                              and any(ast.unparse(c.func) == 'path.unlink' for c in calls(n, 'unlink'))).test))

_REGEX_KEY = '(?i)(pattern|patterns|regex|_re|allowlist|legacy|successor|_words|trigger|log_errors)$'
_CHILD = (
    '\nimport json, re, sys, time\nfrom pathlib import Path\nkey, found = re.compile(sys.argv[2]), set()\n'
    'def walk(o, k):\n    if isinstance(o, dict): [walk(v, str(x)) for x, v in o.items()]\n'
    '    elif isinstance(o, list): [walk(v, k) for v in o]\n'
    '    elif isinstance(o, str) and key.search(k): found.add(o)\n'
    'for p in Path(sys.argv[1]).rglob("*.json"):\n'
    '    if p.stat().st_size < 4_000_000: walk(json.loads(p.read_text("utf-8-sig")), "")\n'
    'rx = []\nfor s in sorted(found):\n    try: rx.append(re.compile(s, re.I))\n    except re.error: pass\n'
    'worst = 0.0\nfor r in rx:\n    alpha = "".join(c for c in r.pattern if c.isalnum() or c in " -_.") or "a"\n'
    '    for s in ("a" * 5000, " " * 5000, "(" * 5000, "\\\\" * 5000, "aA1 " * 1250, (alpha * 5000)[:5000], '
    '(alpha * 5000)[:4999] + "!", ("x " + alpha) * (5000 // (len(alpha) + 2))):\n'
    '        t = time.process_time()\n        r.search(s)\n        worst = max(worst, time.process_time() - t)\n'
    'print(json.dumps({"regexes": len(rx), "worst_s": worst}))\n'
)

class INV9ConfigRegexLinear(TC):

    def test_every_config_regex_is_fast_on_adversarial_5000_char_inputs(self):
        out = subprocess.run([sys.executable, '-I', '-c', _CHILD, str(ROOT / 'config'), _REGEX_KEY],
                             capture_output=True, text=True, timeout=CHILD_LIMIT)
        ae(0, out.returncode)
        at((res := _jl(out.stdout))['regexes'] >= 100 and res['worst_s'] < 0.25)

class INV10ChtZeroLeak(TC):

    def test_gate_rejects_kana_hangul_reordered_specifiers_dropped_pagebreaks_and_big5_mojibake(self):
        at(all(bool(b) is (tr.batch_problems(en, zh) is not None) for b, en, zh in _jl((
            '[[1,"Iron Sword","鐵劍ｱｲｱﾝ"],[1,"Iron Sword","鐵劍ㇰ"],[1,"Iron Sword","鐵劍 검"],'
            '[1,"Iron Sword","嚙踝蕭鐵劍"],[1,"%d of %s","%s 的 %d"],[1,"Page one[pagebreak]Page two","第一頁第二頁"],'
            '[1,"Iron Sword","铁剑"],[0,"Iron Sword","鐵劍"],[0,"%d of %s","%d 的 %s"],'
            '[0,"Page one[pagebreak]Page two","第一頁[pagebreak]第二頁"]]'
        ))))

class Inv11SafeInstalledArchivePruning(FakeMO2, TC):
    ROW = _jl('{"name":"ModA","kind":"nexus","modid":10,"fileid":20}')
    SHA = _sha(b'abc')

    def case(self, *, arc='ModA.7z', age=100, known=True, receipt=True, files=('a.esp',), needs=False, extra=()):
        self.setUp()
        path = put(self.mo2 / 'downloads' / arc, b'abc')
        os.utime(path, (time.time() - age,) * 2)
        for f in files:
            put(self.mp('ModA') / f)
        wjson(self.mp('ModA/.modops-install.json'), {**self.ROW, 'archive': arc, 'sha256': self.SHA} if receipt else {})
        modops.record_provenance(modops.prov_path(self.ctx), 'installed',
                                 {**self.ROW, 'archive': arc, 'sha256': self.SHA if known else '0' * 64, 'size_bytes': 3})
        with po(modops, 'requires_install', se=lambda ctx, e: needs or e['name'] != 'ModA'):
            return [a for a, _ in modops.archive_victims(self.ctx, [self.ROW, *extra])[0]] == [path]

    def test_only_an_installed_archive_goes(self):
        at(all(self.case(arc=a) for a in ('ModA.7z', 'renamed (1).7z', 'SKSE64 2.2.6.7z'))
           and not any(self.case(**kw) for kw in _jl((
               '[{"arc":"ModA.7z.crdownload"},{"age":5},{"known":false},{"needs":true},{"files":[]},'
               '{"receipt":false},{"extra":[{"name":"ModB","kind":"nexus","modid":10,"fileid":20}]}]'
           ))))

def _vmad_obj(fid):
    def w(s):
        return pk('<H', len(s)) + s
    return pk('<hhH', 5, 2, 1) + w(b'S') + b'\x00' + pk('<H', 1) + w(b'Obj') + b'\x01\x01' + pk('<HhI', 0, -1, fid)

class INV12TesFileMasterClampPreservation(ts._ProfileBase, TC):
    FIDS = {k.encode(): tuple(v.encode() for v in vs.split()) for k, vs in _jl(
        '{"CONT":"CNTO SNAM QNAM SCRI","SPEL":"EFID ETYP MDOB","ARMO":"EITM ETYP YNAM ZNAM RNAM","NPC_":"RNAM PKID SCRI INAM"}'
    ).items()}

    def test_clamp_pins_only_out_of_range_master_bytes_and_is_idempotent(self):
        r, ch, ri, rr = _rnd('INV12')
        kinds = tuple(self.FIDS)
        for _ in range(500):
            kind = ch(kinds)
            own = ch((0, 1, 2, 5))
            def fid():
                return 0 if rr() < 0.1 else ch((*range(own + 1), own + 1, own + 3, 253, 254, 255)) << 24 | r.randrange(1 << 24)
            body = want = b''
            vm_bad = False
            for _ in range(ri(1, 7)):
                tag = ch((*self.FIDS[kind], b'EDID', b'DATA', b'ACBS', b'VMAD'))
                f = None
                if tag == b'VMAD':
                    v = fid()
                    p = _vmad_obj(v)
                    vm_bad = vm_bad or own < v >> 24 < 254
                elif tag == b'CNTO':
                    f = fid()
                    p = pk('<II', f, r.randrange(1, 99)) + b'\x00' * ch((0, 4))
                elif tag in self.FIDS[kind]:
                    f = fid()
                    p = pk('<I', f)
                else:
                    p = bytes(r.randrange(256) for _ in range(ch((3, 4, 8, 24))))
                body += sub(tag.decode(), p)
                want += sub(tag.decode(), pk('<I', own << 24 | f & 16777215) + p[4:] if f is not None and own < f >> 24 < 254 else p)
            out = tr._clamp_record_formids(body, kind, own)
            ae(None if vm_bad else want, out)
            if out is not None:
                ae(out, tr._clamp_record_formids(out, kind, own))

    def test_cht_fill_skips_out_of_range_vmad_record_instead_of_dangling_override(self):
        self.mod('B', {'B.esp': plugin_bytes([group('WEAP', b''.join(
            record('WEAP', 2048 + n, [sub('EDID', z(f'W{n}')), sub('VMAD', _vmad_obj(v)), sub('FULL', z(en))])
            for n, (v, en) in enumerate(((83888129, 'Iron Sword'), (2048, 'Steel Sword')))))])})
        self.profile(['B'], ['B.esp'])
        res = tr.build_cht_fill(self.ctx, _jl('{"Iron Sword":"鐵劍","Steel Sword":"鋼劍"}'), self.base / 'out' / tr.FILL_NAME)
        ae((_jl('[{"formid":"b.esp:000800","record":"WEAP","reason":"corrupted out-of-range VMAD FormID"}]'), 1),
           ([{k: s.get(k) for k in ('formid', 'record', 'reason')} for s in res['skipped']['records']], res['records']))

    def test_clamped_fill_passes_final_verify_and_unclamped_tamper_fails(self):
        import modops_finalscan as fs
        self.mod('Skyrim', {'Skyrim.esm': plugin_bytes([])})
        self.mod('A', {'A.esp': plugin_bytes([group('ARMO', record('ARMO', 16779264, [
            sub('EDID', z('AR')), sub('FULL', z('Iron Helmet')), sub('MODL', pk('<I', 33557037))]))], masters=['Skyrim.esm'])})
        self.profile(['Skyrim', 'A'], ['Skyrim.esm', 'A.esp'])
        d = {'Iron Helmet': '鐵頭盔'}
        wjson(self.pf('modops-translate-dictionary.json'), {'entries': d}, ensure_ascii=False)
        fill = Path(tr.build_cht_fill(self.ctx, d, self.base / 'out' / tr.FILL_NAME)['files'][0]['path'])
        self.mod(tr.FILL_MOD, {tr.SOURCE_RECEIPT_NAME: rbytes(fill.parent / tr.SOURCE_RECEIPT_NAME)})
        data = rbytes(fill)
        ae(1, data.count(pk('<I', 16779821)))
        for raw in (data, data.replace(pk('<I', 16779821), pk('<I', 33557037))):
            self.mod(tr.FILL_MOD, {fill.name: raw})
            self.profile([tr.FILL_MOD, 'Skyrim', 'A'], ['Skyrim.esm', 'A.esp', fill.name])
            fin = fs.verify_final_winners(self.ctx, scan=None, allowlist_path=self.base / 'none.json', glyphs=None)
            at((fin['ok'], fin['gate_problems']) == (True, []) if raw is data
               else not fin['ok'] and any('UNVERIFIED_FILL_OVERRIDE' in p for p in fin['gate_problems']))

class INV13VfsGenderSupersessionAndDedupSoundness(TC):
    LEAK = _jl((
        '{"YY Anim Replacer - Princess Horse Riding":{"horse/mt_ride.hkx":""},'
        '"Pretty Combat Animations":{"1hm_attack.hkx":""},"Pretty Jump Animations":{"jump/jumpstart.hkx":""},'
        '"2B Dodge":{"DynamicAnimationReplacer/_CustomConditions/900/_conditions.txt":"IsActorBase(\\"Skyrim.esm\\" | 0x7)",'
        '"DynamicAnimationReplacer/_CustomConditions/900/dodge.hkx":""}}'
    ))
    SAFE = _jl((
        '{"Girly Animation":{"female/mt_idle.hkx":""},'
        '"Feminize - Crafting":{"DynamicAnimationReplacer/_CustomConditions/50/_conditions.txt":"IsFemale() AND\\nIsInFaction(x)",'
        '"DynamicAnimationReplacer/_CustomConditions/50/craft.hkx":""},'
        '"Girly DAR Walk":{"DynamicAnimationReplacer/_CustomConditions/60/_conditions.txt":"ISFEMALE()",'
        '"DynamicAnimationReplacer/_CustomConditions/60/walk.hkx":""},'
        '"Female Combat OAR":{"OpenAnimationReplacer/F/config.json":"{\\"conditions\\":[{\\"condition\\":\\"IsFemale\\"}]}",'
        '"OpenAnimationReplacer/F/a.hkx":""},'
        '"Female Preset OAR":{"OpenAnimationReplacer/P/config.json":"{\\"conditionPresets\\":[{\\"name\\":\\"Fem\\"}]}",'
        '"OpenAnimationReplacer/P/b.hkx":""},'
        '"Pretty Sit Idles Oar":{"Female/sit.hkx":"","Male/sit.hkx":""},'
        '"Unisex Pretty Combat Animations":{"1hm_idle.hkx":""}}'
    ))
    DROP = 'Animals Report No Crime - SkyPatcher'
    KEEP = 'SkyPatcher - NARC Remade - No Animals Report Crimes'

    def test_guard_disables_exactly_the_leaking_superseded_and_duplicate_mods_idempotently(self):
        r, ch, ri, _ = _rnd('INV13')
        pools = _jl('[["dodge","sprint","parry"],["swim","climb","roll"],["torch","bow","cloak"]]')
        both = {**self.LEAK, **self.SAFE}
        for _ in range(30):
            with _td() as d:
                files = {}
                state = {}
                want = {}
                for n in r.sample(sorted(both), ri(2, 8)):
                    files[n] = both[n]
                    state[n] = ch(('on', 'on', 'off'))
                for g, pool in enumerate(pools):
                    subj = ' '.join(r.sample(pool, ri(0, 2))).title() or 'Animations'
                    old = f"{subj} {ch(('(Superseded)', '(superceded)', '( SUPERSEDED )'))}"
                    s = ch(('on', 'off', 'absent', 'other'))
                    state[old] = 'on'
                    if s != 'absent':
                        state[f"{subj} {ch(('Remastered', 'SE', 'NG'))}" if s != 'other' else f'Zz{g} Remastered'] = 'on' if s == 'other' else s
                    if s == 'on' and subj != 'Animations':
                        want[old] = 'SUPERSEDED_MOD'
                state[self.DROP] = ch(('on', 'off'))
                state[self.KEEP] = ch(('on', 'off', 'absent'))
                want.update({n: 'FEMALE_ANIM_SHARED_LEAK' for n in self.LEAK if state.get(n) == 'on'})
                if state[self.DROP] == state[self.KEEP] == 'on':
                    want[self.DROP] = 'DUPLICATE_EXCLUSIVE_MOD'
                for n, rels in files.items():
                    _w(d / 'mods' / n / 'meshes/actors/character/animations', rels)
                avail = [n for n, s in state.items() if s != 'absent']
                off_list = [n for n, s in state.items() if s == 'off']
                r.shuffle(avail)
                order, off, moves = sort.vfs_ui_map_guard(str(d), avail, off_list)
                ae(((want, avail, []), (order, {}, [])), ((off, order, moves), sort.vfs_ui_map_guard(str(d), order, [*off_list, *off])))

class INV14ScandirWalkOracleAndHeaderCacheCoherence(TC):

    @staticmethod
    def oracle(root, deadline):
        events = []
        paths = []
        for cur, ds, fs in os.walk(root):
            ds.sort(key=str.casefold)
            rel = Path(cur).relative_to(root).as_posix()
            pre = '' if rel == '.' else rel.casefold() + '/'
            events += [None, *((pre + f.casefold(), Path(cur) / f) for f in sorted(fs, key=str.casefold))]
        for t, e in enumerate(events):
            if t >= deadline:
                return (paths, True)
            if e:
                paths.append(e)
        return (paths, False)

    def test_walk_files_equals_os_walk_oracle_under_any_deadline(self):
        r, ch, ri, rr = _rnd('INV14')
        for _ in range(40):
            with _td() as d:
                (root := d / 'm').mkdir()
                dirs = [root]
                for _ in range(ri(0, 30)):
                    parent = ch(dirs)
                    name = ch('Ff') + _p.word(r, 5) + ch(('', '.DDS', '.nif', '.Hkx'))
                    if name.casefold() in {c.name.casefold() for c in parent.iterdir()}:
                        continue
                    if rr() < 0.35:
                        (sd := parent / name).mkdir()
                        dirs.append(sd)
                    else:
                        put(parent / name, b'x')
                dl = ch((float('inf'), r.randrange(40)))
                got = vfs._walk_files(root, clock=itertools.count().__next__, deadline=dl)
                ae((*self.oracle(root, dl), []), (got[0], got[2], got[1]))

    def test_read_header_follows_every_flag_or_size_change(self):
        r = _r('INV14h')
        ns = time.time_ns() - 60000000000
        with _td() as d, mock.patch.dict(st._HEADER_CACHE, clear=True):
            p = d / 'x.esp'
            n = 1
            for _ in range(60):
                if r.random() < 0.5:
                    n += 1
                else:
                    ns += 1000
                flags = r.choice((0, 1, st.LIGHT_FLAG, st.LIGHT_FLAG | 1, 128, 640))
                hdr = sub('HEDR', pk('<fII', 1.71, 0, 2048)) + sub('CNAM', b'a' * n + b'\x00')
                os.utime(put(p, b'TES4' + pk('<IIIIHH', len(hdr), flags, 0, 0, 44, 0) + hdr), ns=(ns, ns))
                ae(((len(hdr), flags),) * 2, (st._read_header(p), st._read_header(p)))
            at(st._HEADER_CACHE)

class INV15VfsDisabledModlistExclusionSoundness(TC):

    def test_texture_qa_owners_equal_the_active_vfs_projection_for_all_27_states(self):
        mods = ('Alpha', 'Beta', 'Gamma')
        for states in prod(('on', 'off', 'absent'), repeat=3):
            with _td() as d:
                (d / 'Data').mkdir()
                ctx = NS(game=d, mo2=d, profile_dir=d / 'p')
                for m in mods:
                    _w(d / 'mods' / m, {f'meshes/{m}.nif': _p.NIF(f'textures\\x\\{m}.dds'),
                                        'meshes/shared.nif': _p.NIF(f'textures\\x\\{m}.dds'), 'textures/x/shared.dds': b'DDS '})
                put(ctx.profile_dir / 'modlist.txt', ''.join(f"{'+' if s == 'on' else '-'}{m}\n" for m, s in zip(mods, states) if s != 'absent'))
                rows = vfs.texture_qa(ctx, [{'name': m, 'enabled': True} for m in mods], cache_path=d / 'c.json')['rows']
                active = [m for m, s in zip(mods, states) if s == 'on'] + [m for m, s in zip(mods, states) if s == 'absent']
                ae((set(active), active[:1]), ({r['mod'] for r in rows}, [r['mod'] for r in rows if r['mesh'] == 'meshes/shared.nif']))

class INV16StepIndexedFomodLockBijection(TC):

    def test_four_lock_pairs_map_one_to_one_and_receipts_match_only_their_own_multiset(self):
        pairs = list(prod(('日本語', 'English'), ('Default', 'No Low beams')))
        with _td() as d, _q():
            got = {pair: _p.fomod_run(str(d), {'fomod_locks': {'1:2': _p.fomod_locks(pair)}}) for pair in pairs}
        row = _jl('{"name":"Lang","modid":1,"fileid":2}')
        ae({pair: [f'{_p.LANG} / {c}' for c in pair] for pair in pairs}, got)
        at(all((w == s) is modops.install_rule_inputs_current({'install_rule_inputs': {}, 'fomod': got[s]},
               modops.install_rule_inputs({'fomod_locks': {'1:2': _p.fomod_locks(w)}}, row)) for w, s in prod(pairs, pairs))
           and not modops.install_rule_inputs_current(
               {'install_rule_inputs': {}, 'fomod': [f'{_p.LANG} / Default', f'{_p.LANG} / English']},
               modops.install_rule_inputs({'fomod_locks': {'1:2': _p.fomod_locks(('English', 'Default'))}}, row)))

class INV17DecisionArbitrationSafetyEnvelope(TC):
    OUTCOMES = _jl((
        '{"valid_high_conf":["c0",0.9],"valid_low_conf":["c0",0.6],"none_choice":[null,0.99],'
        '"out_of_domain_choice":["Evil.esp",0.99],"exception":null,"bool_conf":["c0",true],"over_unit_conf":["c0",1.5]}'
    ))

    def test_model_never_invents_overrides_or_escapes_the_candidate_set(self):
        r = _r('INV17')
        for det, (outcome, ans) in prod(range(4), self.OUTCOMES.items()):
            names, prov, tri, dlg = _p.culprit_world(r, det)
            def run(*a, **k):
                return {'ok': True, 'backend': 'm', 'answer': {'choice': ans[0] or f'c{len(names)}', 'confidence': ans[1]}} if ans else {'ok': False}
            with po(ad, '_providers', prov), po(ad, '_active_plugin_names', []), pn(systemone, '_memo', lambda key, make: make()), \
                    pn(systemone, '_listing', dict), pn(models, 'run', run), _ep(MODOPS_NO_MODEL_CONFIG='0'):
                got = ad.select_evidence_culprit(None, tri, dialog_dlls=dlg)
            if len(names) < 2:
                ae(names[0] if names else 'unknown', got)
            else:
                at(got in {*names, 'unknown'} and (got != 'unknown') == (outcome == 'valid_high_conf'))

class INV21VisualFidelityAndQualityRankBounds(TC):

    def test_visual_metrics_bounds_for_every_synthetic_frame(self):
        import math, modops_worldqa as worldqa
        bounds = [*_jl('[["sky_clip_fraction",0.0,1.0],["black_crush_fraction",0.0,1.0],["dynamic_range_p95_p05",0.0,255.0]]'),
                  ('halo_overshoot_ratio', 0.0, float('inf'))]
        for w, h in _jl('[[1,1],[1,3],[3,1],[2,2],[5,7],[64,64]]'):
            for pat in range(5):
                rgb = bytearray(w * h * 3)
                for y in range(h):
                    for x in range(w):
                        v = (0, 255, 255 * ((x + y) % 2), (x * 255 // max(1, w - 1) + y * 255 // max(1, h - 1)) // 2, 255 if x >= w // 2 else 0)[pat]
                        rgb[(p := 3 * (y * w + x)):p + 3] = bytes((v, 255 - v, v // 2))
                m = worldqa.visual_fidelity_metrics(w, h, bytes(rgb))
                at(all(type(m[k]) is float and math.isfinite(m[k]) and lo <= m[k] <= hi for k, lo, hi in bounds)
                   and isinstance(m.get('flags', m.get('warnings')), list))

    def test_quality_rank_bounds_and_strict_material_monotonicity(self):
        tpl = _jl('["TruePBR","Vanilla PBR AIO","Complex Material","4K Pack","Plain Pack","2K Pack","1K Legacy"]')
        ae((list(range(7)), [(int, i % 7) for i in range(100)]),
           ([sort.quality_vfs_rank(n) for n in tpl],
            [(type(rk), rk) for i in range(100) if (rk := sort.quality_vfs_rank((nm := f'{tpl[i % 7]} {i}'), {'name': nm, 'kind': 'nexus'})) or True]))

class INV22VfsMaterialRankTopologicalSoundness(TC):

    def test_seeded_dags_preserve_edges_and_cross_component_vfs_rank(self):
        r = random.Random(20261221)
        tpl = _jl('["TruePBR","Vanilla PBR AIO","Complex Parallax","4K","Plain","2K","1K"]')
        flds = ('requires', 'patch_for', 'after')
        for _ in range(120):
            entries = [{'name': f'{tpl[i % 7]} {i:02d}', 'requires': [], 'patch_for': [], 'after': []} for i in range(r.randint(12, 20))]
            by = {e['name']: e for e in entries}
            ranks = {e['name']: sort.quality_vfs_rank(e['name']) for e in entries}
            comp = {e['name']: i % 3 for i, e in enumerate(entries)}
            load = []
            for rank in range(6, -1, -1):
                r.shuffle((grp := [nm for nm in by if ranks[nm] == rank]))
                load.extend(grp)
            for j in range(1, len(entries)):
                if (cands := [load[k] for k in range(j) if comp[load[k]] == comp[load[j]]]):
                    for _ in range(r.randint(0, 2)):
                        if (par := r.choice(cands)) not in (lst := by[load[j]][r.choice(flds)]):
                            lst.append(par)
            ordered = modops.sort_mods([by[nm] for nm in load[::-1]])[::-1]
            ae((len(entries), set(by)), (len(ordered), set(ordered)))
            at(all(ordered.index(p) < ordered.index(e['name']) for e in entries for f in flds for p in e[f])
               and all(ordered.index(a if ranks[a] < ranks[b] else b) > ordered.index(b if ranks[a] < ranks[b] else a)
                       for a in by for b in by if comp[a] != comp[b] and ranks[a] != ranks[b]))

class INV23HeadPartExtraClosureTerminationAndMonotonicity(TC):

    def test_seeded_directed_graph_extra_part_closure(self):
        r = random.Random(20261222)
        sep = red = 0
        for case in range(400):
            n = 6 + case % 4
            V = list(range(n))
            kind = case % 4
            E = {(u, v) for u in V for v in V if r.random() < 0.22 and (kind != 3 or u // 3 == v // 3)} | (
                {(u, (u + 1) % n) for u in V} if kind == 0 else {(0, 0), (1, 1)} if kind == 1
                else {(0, 1), (0, 2), (1, 3), (2, 3)} if kind == 2 else {(0, 1), (3, 4), (6, 7)})
            S = {case % n}
            def cl(seed):
                T = set(seed)
                for _ in range(n + 1):
                    if (N := T | {v for u, v in E if u in T}) == T:
                        return T
                    T = N
                raise AssertionError('closure failed to terminate')
            T = cl(S)
            closed = [U for mask in range(1 << n)
                      if S <= (U := {v for i, v in enumerate(V) if mask >> i & 1}) and all(u not in U or v in U for u, v in E)]
            at(T in closed and all(T <= U for U in closed) and T == cl(T))
            for u, e in E:
                if u in S:
                    ae(T, cl(S | {e}))
                    red += 1
            for w in set(V) - T:
                at(T < cl(S | {w}))
                sep += 1
        at(red > 0 and sep > 0)

class INV24DisabledDllSelfHealAndBosBatchPayloadConservation(TC):

    def test_disabled_dll_self_heal_and_bos_batch_payload_conservation(self):
        import modops_mcm as mcm, test_smoke_mcm as sm
        r, ch, ri, rr = _rnd('INV24')
        entry = {'sha256': _sha(b'x')}
        for i in range(25):
            with _td() as f:
                disabled = set()
                active = set()
                for j in range(ri(1, 4)):
                    mode = (i + j) % 4
                    if mode != 2:
                        disabled.add(f's{j}')
                        put(f / f"s{j}.dll.disabled{ch(('', '.1'))}", b'x')
                    if mode == 1 or (mode == 0 and j > 0) or (mode == 3 and rr() < 0.5):
                        active.add(f's{j}')
                        put(f / f's{j}.dll', b'x')
                put(f / 'helper.dll', b'x')
                if (receipt := 'invalid' if i % 5 == 4 else ch(('absent', 'valid'))) != 'absent':
                    put(f / '.modops-install.json', json.dumps([] if receipt == 'invalid' else entry))
                ae(receipt != 'invalid' and all(s in active for s in disabled), modops.github_folder_intact(f, entry))
        base_rels, extra_rels = _jl((
            '[["overwrite/ov_SWAP.ini","mods/Swaps/a_SWAP.ini","mods/Swaps/a__root_SWAP.ini","mods/Swaps/BaseObjectSwapper/a_SWAP.ini"],'
            '["mods/Swaps/b_SWAP.ini","mods/Swaps/b__root_SWAP.ini","mods/Swaps/BaseObjectSwapper/b_SWAP.ini","overwrite/extra_SWAP.ini"]]'
        ))
        for i in range(25):
            c = sm.RuntimeSettingsAuditSmoke('test_bos4_root_swap_ini_migration_is_snapshot_backed')
            c.setUp()
            self.addCleanup(c.doCleanups)
            c._seed_stack()
            put(c.ctx.profile_dir / 'modlist.txt', rtxt(c.ctx.profile_dir / 'modlist.txt') + '+Swaps\n+BOS\n')
            put(c.mo2 / 'mods/BOS/SKSE/Plugins/po3_BaseObjectSwapper.dll', b'dll')
            roots = [c.mo2 / 'overwrite', c.mo2 / 'mods/Swaps']
            rels = base_rels + [ch(extra_rels) for _ in range(ri(0, 4))]
            pays = [r.randbytes(16) for _ in rels]
            if i % 2:
                pays[3] = pays[1]
            for rel, pay in zip(rels, pays):
                put(c.mo2 / rel, pay)
            def snap(rt):
                return {p.relative_to(rt): rbytes(p) for p in rt.rglob('*') if p.is_file()}
            before = {rt: snap(rt) for rt in roots}
            rep = quiet(mcm.apply_runtime_settings, c.ctx, cpu_cores=10, ram_gb=12)
            ae(({rt: set(before[rt].values()) for rt in roots}, [], 'PASS'),
               ({rt: set(snap(rt).values()) for rt in roots}, [p for rt in roots for p in rt.glob('*_SWAP.ini')],
                quiet(mcm.verify_runtime_settings, c.ctx, cpu_cores=10, ram_gb=12)['status']))
            quiet(modops.restore, Path(rep['snapshot']))
            ae(before, {rt: snap(rt) for rt in roots})

class INV25CharacterSkinFsmpAndRfrBosCoherence(TC):

    def test_codes_fire_iff_an_invariant_is_violated(self):
        r, ch, _, rr = _rnd('INV25')
        bnp = 'BnP Male Skin'
        fams, sfx, rfr_opts, cmap = _jl((
            '[["Males of Skyrim by zzjay","Tempered Skins for Males"],[""," 4K"," 2.2 fix"," Update"," v1.3"],'
            '["foo_SWAP.ini","Data\\\\foo_SWAP.ini","Data/BaseObjectSwapper/foo_SWAP.ini","BaseObjectSwapper\\\\foo_SWAP.ini"],'
            '{"skin_family_match":"SKIN_HEAD_BODY_MISMATCH","sk_dummy_match":"SKIN_HEAD_BODY_MISMATCH",'
            '"hph_mesh_morph_match":"ORPHAN_HPH_ASSET","no_player_000007_override":"PLAYER_NPC_OVERRIDE",'
            '"fsmp_wind_safe_for_low_mass":"FSMP_WIND_EXPLOSION","rfr_bos4_subdir_target":"RFR_LEGACY_BOS_TARGET"}]'
        ))
        for _ in range(60):
            kw = {}
            broken = set()
            if (mode := r.randrange(5)):
                fam = ch(fams) if mode in (2, 4) else bnp
                kw['skin'] = [('head', fam + ch(sfx), 9), ('body_1', (bnp if mode == 2 else fam) + ch(sfx), 9)] + (
                    [(ch(('head_sk', 'body_1_sk')), 'BnP SK fix', ch((152, 256)))] if mode > 2 else [])
                broken |= {'skin_family_match'} if mode == 2 else {'sk_dummy_match'} if mode == 4 else set()
            if (hph := r.randrange(4)):
                kw.update(tri=('Female Head Morphs for HPH', 10) if hph == 1 else ('Head Morphs', 200001) if hph == 2 else ('Head Morphs', 10),
                          hph_esm=rr() < 0.3, nif=ch((None, 10, 200001)))
                if hph < 3 and not kw['hph_esm'] and kw['nif'] != 200001:
                    broken.add('hph_mesh_morph_match')
            if rr() < 0.5:
                kw['npc'] = (npc := (ch((7, 7, 16777223, 20)), ch(('Skyrim.esm', 'Skyrim.esm', 'Dawnguard.esm')), rr() < 0.8))
                if npc == (7, 'Skyrim.esm', True):
                    broken.add('no_player_000007_override')
            kw.update(hair=rr() < 0.6, smp_dll=rr() < 0.7, wind=(rr() < 0.7, ch((0, 0.1, 0.5, 2.0))) if rr() < 0.8 else None,
                      bos=rr() < 0.6, rfr=(ch(rfr_opts), rr() < 0.5) if rr() < 0.8 else None)
            if kw['hair'] and kw['smp_dll'] and kw['wind'] and kw['wind'][0] and kw['wind'][1] > 0.1:
                broken.add('fsmp_wind_safe_for_low_mass')
            if kw['bos'] and kw['rfr'] and 'BaseObjectSwapper' not in kw['rfr'][0]:
                broken.add('rfr_bos4_subdir_target')
            with _td() as d:
                ae(sorted(cmap[k] for k in broken), _p.v141_stack(str(d), **kw)[1])

class INV26Npc7ScandirEquivalenceAndTriHeaderSoundness(TC):

    def test_scandir_verdict_matches_winning_file_and_tri_threshold(self):
        r, ch, ri, rr = _rnd('INV26')
        names = 'A.esp B.esm C.esl Skyrim.esm Dawnguard.esm'.split()
        bad, ok = (plugin_bytes([group('NPC_', record('NPC_', fid, [sub('EDID', b'P\x00')]))], masters=('Skyrim.esm',)) for fid in (7, 20))
        for i in range(25):
            with _td() as root, _ep(MODOPS_NO_MODEL_CONFIG='1'):
                verts = (2000, 2001)[i] if i < 2 else ri(100, 6000)
                active = r.sample(names[:3], ri(1, 3))
                roots = [f'mods/M{j}' for j in range(ri(2, 5))] + ['overwrite']
                for m in roots:
                    link = put(root / m / 'readme.txt', bad)
                    for p in (root / m / ch((n, n.upper())) for n in r.sample(names, ri(0, 3))):
                        kind = r.randrange(6)
                        data = ch((bad, ok, ok))
                        with contextlib.suppress(OSError):
                            p.mkdir() if kind == 0 else p.symlink_to(link) if kind == 1 else put(p, data)
                _w(root, {'mods/M0/meshes/actors/character/character assets/femalehead.tri':
                          (b'FRTRI003' + pk('<I', verts)).ljust(ch((64, 342000)), b'\x00'),
                          'p/modlist.txt': ''.join(f"{'+' if m == 'mods/M0' or rr() < 0.8 else '-'}{m[5:]}\n" for m in roots[:-1]),
                          'p/plugins.txt': ''.join(f'*{n}\n' for n in (*names[3:], *active))})
                ctx = NS(profile_dir=root / 'p', mo2=root, game=None)
                got = audit.holistic_qa(ctx)['dimensions']['characters'].get('warnings') or ()
                ae((any((w := audit.winning_file(ctx, vfs.ordered_mods(ctx.profile_dir), n)) and rbytes(w[1]) == bad for n in active), verts > 2000),
                   ('PLAYER_NPC_OVERRIDE' in got, 'ORPHAN_HPH_ASSET' in got))

class INV27ToolRegistryDAGPinAndHostBoundarySoundness(TC):

    def test_dag_merge_pins_and_host_boundaries(self):
        r, _, ri, rr = _rnd('INV27')
        at(all(te._pin(e)[1] and all(len(s) == 64 for s in te._pin(e)[1]) for e in te.load_tool_registry().values() if e['enabled']))
        for _ in range(120):
            new = {n: {'enabled': rr() < 0.8, 'dag': {'tags': ['plugin'], 'after': r.sample(['loot', 'texgen'], ri(0, 2)),
                   'before': r.sample(['bsa_pack', 'shader_prewarm'], ri(0, 2))}} for n in (f'x{k}' for k in range(ri(1, 6)))}
            on = [n for n in new if new[n]['enabled']]
            for a, b in zip(on, on[1:]):
                new[b]['dag']['after'].append(a)
            out = bp.merge_registry_stages(bp.STAGES, new)
            pos = dict(zip(out, itertools.count()))
            ae((set(bp.STAGES) | set(on), [out] * 2), (set(out), [bp.merge_registry_stages(out, {}), bp.merge_registry_stages(bp.STAGES, new)]))
            at(all(pos[d] < pos[s] for s, (deps, _t) in out.items() for d in deps)
               and all(pos[n] < pos[b] for n in on for b in new[n]['dag']['before']))
            if on:
                _ar(ValueError, bp.merge_registry_stages, out, new)
            if len(on) > 1:
                _ar(ValueError, bp.merge_registry_stages, bp.STAGES,
                    {**new, on[0]: {'enabled': True, 'dag': {'tags': ['plugin'], 'after': [on[-1]]}}}, rx='cycle')
        def ok(**e):
            try:
                return bool(te.validate_tool_entry('t', {'label': 'T', 'enabled': False, 'source': {'kind': 'nexus', 'modid': 1}, **e}))
            except ValueError:
                return False
        def direct(h, sha='0' * 64):
            return ok(source={'kind': 'direct', 'url': f'https://{h}/a.zip', 'sha256': sha})
        pin = _jl('{"label":"x","version":"1","source":"s","sha256":{}}')
        at(all((v in good) is check(v) for check, good, bad in zip(
            (direct, lambda m: ok(exe='t.exe', pin=pin, run={'argv': ['-x'], 'output_mod': m}), lambda n: ok(source={'kind': 'github', 'repo': n})),
            *_jl(('[[["example.com","nexus-cdn.com.evil.org"],["Tool Output","Console","COM10"],["a/b.c","a/.github"]],'
                  '[["nexus-cdn.com","cf-files.nexus-cdn.com","a.nexus-cdn.com.","www.nexusmods.com"],'
                  '["NUL","con","Aux.txt","COM1","lpt9 .x","..","a/b"],["a/..","a/.","../b","a/../b"]]]')))
            for v in good + bad) and not (direct('example.com', '0' * 63) or ok(enabled=True)))

class INV28InstalledModRegistryFileIdDisambiguation(TC):

    def test_modid_and_fileid_pick_one_folder_in_any_order(self):
        r, ch, ri, rr = _rnd('INV28')
        for _ in range(200):
            rows = [{'folder': f'F{m}_{f}', 'modid': m, 'fileid': f, 'enabled': rr() < 0.5}
                    for m in r.sample(range(1, 50), 3) for f in r.sample(range(1, 90), ri(1, 4))]
            want = ch(rows)
            ae({want['folder']}, {rq.match_installed_mod({'mods': m}, modid=want['modid'], fileid=f)['folder']
                                  for m in (rows, r.sample(rows, len(rows))) for f in (want['fileid'], str(want['fileid']))})

class _RenewalProof(FakeRenewal):
    CAND = _jl((
        '{"id":"nx-9","name":"NewMod","modid":9,"fileid":90,"quality_tier":3,"pin_verified":true,'
        '"save_safe":true,"plugins":["NewMod.esp"],"archive":"NewMod-1.0.zip"}'
    ))

    def spec(self):
        return {'slots': {'s': {'current': 'old', 'candidates': [_jl((
            '{"id":"old","name":"OldMod","catalogue_name":"OldMod","modid":1111,"fileid":2222,'
            '"quality_tier":1,"pin_verified":true,"plugins":["OldMod.esp"]}'
        )), {**self.CAND, 'sha256': self.sha}]}}}

    def run_renewal(self, **kw):
        return quiet(self.renew, self.spec(), stage_hooks=kw)['results'][0]

    def world(self):
        roots = [self.mo2 / 'mods', self.mo2 / 'overwrite', *(self.prof / n for n in size.SNAPSHOT_FILES), self.ctx.catalogue]
        return {str(p): rbytes(p) for root in roots for p in (root.rglob('*') if root.is_dir() else [root]) if p.is_file()}

class INV29RenewalConservationCrossSlotUniquenessAndForeignDirGuard(_RenewalProof, TC):

    def test_random_slots_never_share_a_mod(self):
        r, ch, ri, rr = _rnd('INV29')
        ups = 0
        def ident(c):
            return {('id', c['id']), ('m', c['modid']), *([('r', c['repo'].casefold())] if c.get('repo') else [])}
        for _ in range(300):
            pool = [{'id': f'c{k}', 'modid': ch((k, 100 + k % 4)), 'quality_tier': ri(1, 4), 'pin_verified': rr() < 0.9,
                     'save_safe': True, **({'repo': ch(('O/R', 'o/r', 'A/B'))} if rr() < 0.3 else {})} for k in range(12)]
            slots = {f's{k}': {'current': f'c{k}', 'candidates': [pool[k], *r.sample(pool[4:] + [pool[(k + 1) % 4]], 4)]} for k in range(4)}
            by = {c['id']: c for c in pool}
            plan = size.plan_slot_renewals(slots)
            for name, row in ((n, w) for n, w in plan.items() if w['decision'] == 'UPGRADE_REPLACE'):
                ups += 1
                ae(set(), ident(by[row['id']]) & set().union(*(
                    ident(by[s['current']]) | (ident(by[plan[n]['id']]) if plan[n]['decision'] == 'UPGRADE_REPLACE' else set())
                    for n, s in slots.items() if n != name)))
        at(ups > 100)

    def test_enabled_count_is_conserved_and_a_foreign_folder_is_refused(self):
        def enabled():
            return (rtxt(self.prof / 'modlist.txt').count('+'), sum(e['enabled'] for e in modops.load_json(self.ctx.catalogue)['entries']))
        foreign = put(self.mp('NewMod/mine.txt'), b'owner')
        before = enabled()
        world = self.world()
        res = self.run_renewal()
        ae(('QUARANTINED', True, world), (res['status'], 'FOREIGN_MOD_DIR_COLLISION' in res['reason'], self.world()))
        foreign.unlink()
        foreign.parent.rmdir()
        ae((('PROMOTED', before), {'+NewMod', '-OldMod'}),
           ((self.run_renewal()['status'], enabled()), set(rtxt(self.prof / 'modlist.txt').split())))

class INV30HardwareResolutionMonotonicityAndSeparatorInvariance(TC):

    def test_every_separator_ceiling_and_incumbent(self):
        def name(k, a, b):
            return f'Rocks{a}{k}K{b}Parallax' if k else 'Rocks Parallax'
        at(all(((not new or new <= c) and not (old <= c and 0 < new < old)) is size.res_fits(t, name(old, b, a), name(new, a, b))
               for (t, c), new, old, a, b in prod((('1K', 1), ('2K', 2), ('4K', 8)), (0, 1, 2, 4, 8), (0, 1, 2, 4, 8), '_- (', '_- )'))
           and all(4 == src._pick_main(rows, t)['fileId'] for a, b, t in prod('_- ', '_- ', ('1K', '2K'))
                   for rows in itertools.permutations({'fileId': k, 'name': name(k, a, b), 'version': '1', 'category': 'MAIN'} for k in (4, 8))))

class INV31RenewalRollbackExactStateAndUniqueSnapshotIds(_RenewalProof, TC):

    def test_every_failing_stage_restores_the_exact_bytes(self):
        put(self.mo2 / 'overwrite/keep/a.bin', b'\x00\xff')
        put(self.prof / 'plugins.txt', b'\xef\xbb\xbf*Skyrim.esm\r\n*OldMod.esp\r\n')
        before = self.world()
        def boom():
            raise OSError('disk full')
        def dirty():
            put(self.prof / 'modlist.txt', '+Broken\n')
            put(self.mo2 / 'overwrite/new.bin', b'n')
            (self.mo2 / 'overwrite/keep/a.bin').unlink()
            return False
        for i, (stage, hook) in enumerate(prod([s for s in size.STAGES if s != 'R0'], (boom, dirty)), 1):
            res = self.run_renewal(**{stage: hook})
            ae(('QUARANTINED', False, before, i),
               (res['status'], 'SNAPSHOT' in res['reason'], self.world(),
                len([p for p in (self.base / 'snaps').iterdir() if not p.name.startswith('.')])))
        ae('PROMOTED', self.run_renewal()['status'])

class INV32SnapshotIntegrityTamperRefusal(FakeMO2, TC):

    def test_one_changed_or_injected_file_restores_nothing(self):
        r = _r('INV32')
        self.profile_files(modlist='+A\n', plugins='*A.esp\n')
        put(self.pf('saves/s.ess'), b'save')
        put(self.mp('A/a/x.bin'), b'good')
        put(self.ini / 'Skyrim.ini', '[General]\n')
        def live():
            return {str(p): rbytes(p) for rt in (self.ctx.profile_dir, self.mo2 / 'mods', self.ini) for p in rt.rglob('*') if p.is_file()}
        with _q():
            snap = modops.snapshot(self.ctx, mods=['A'])
            good = live()
            for p in good:
                put(Path(p), b'live')
            changed = live()
            files = [p for p in (snap / 'payload').rglob('*') if p.is_file()]
            for v in files:
                raw = rbytes(v)
                pos = r.randrange(len(raw))
                put(v, raw[:pos] + bytes([raw[pos] ^ 1 << r.randrange(8)]) + raw[pos + 1:])
                _ar(modops.ModopsError, modops.restore, snap)
                ae(changed, live())
                put(v, raw)
            for extra in (put(p / 'injected.esp') for p in {p.parent for p in files} - {snap / 'payload'}):
                _ar(modops.ModopsError, modops.restore, snap)
                ae(changed, live())
                extra.unlink()
            modops.restore(snap)
        ae({**good, str(self.pf('saves/s.ess')): b'live'}, live())

class INV33ZeroGeneratorPlayer0x7NonMutation(ts._ProfileBase, TC):
    PEER = ('skyrim.esm', 2048, b'NPC_')

    def test_cht_fill_and_conflict_patch_emit_the_peer_never_the_player(self):
        def plug(nm, *ex, masters=('Skyrim.esm',)):
            return plugin_bytes([group('NPC_', b''.join(
                record('NPC_', f, [sub('EDID', z(f'N{f}')), sub('VMAD', _vmad_obj(20)), sub('FULL', z(nm)), *ex]) for f in (7, 2048)))], masters=masters)
        for name, data in (('Skyrim.esm', plug('Prisoner', masters=())), ('A.esp', plug('Iron Man', sub('SNAM', pk('<II', 2304, 1)))),
                           ('B.esp', plug('Prisoner'))):
            self.mod(name[:-4], {name: data})
        visible = {n.casefold(): {'name': n, 'path': self.mo2 / 'mods' / n[:-4] / n} for n in ('Skyrim.esm', 'A.esp', 'B.esp')}
        def fix(fid):
            return {**_jl((
                '{"plugin":"Skyrim.esm","type":"NPC_","script":"S",'
                '"properties":[{"name":"P","target":{"plugin":"Skyrim.esm","object_id":2048,"type":"NPC_","edid":"N2048"}}]}'
            )), 'id': f'f{fid}', 'object_id': fid}
        order = [v['name'] for v in visible.values()]
        got = cp.run(order, visible, set(), lambda _k: frozenset({'Names', 'Actors.Factions.Add'}), vmad_fixes=[fix(7), fix(2048)])
        self.profile(['B', 'A', 'Skyrim'], order)
        ae(([self.PEER], [self.PEER], True, {self.PEER}),
           ([p['rk'] for p in got['analysis']['plans']], [i['rk'] for k, i in got['items'] if k == 'rec'],
            'VMAD_FIX VMAD_FIX_PLAYER_REFUSED' in {s['reason'] for s in got['skipped']},
            set().union(*(cp.scan_plugin(f['path'], Path(f['path']).name)['recs']
                          for f in tr.build_cht_fill(self.ctx, _jl('{"Prisoner":"囚犯","Iron Man":"鐵人"}'),
                                                     self.base / 'out' / tr.FILL_NAME)['files']))))

    def test_face_forward_repairs_the_peer_never_the_player(self):
        t = _face(self)
        broken = t.subs([16779264])
        key = ('skyrim.esm', '00000800')
        for name in ('Patch', 'Fill'):
            pf.write_plugin(t.mods / name / f'{name}.esp', ['Skyrim.esm', 'Gone.esp'], {b'NPC_': {7: broken, pf.NPC: broken}})
        ae(([key], ['skyrim.esm:00000800'], {key}),
           ([row[0] for row in ff.detect(ff._load_order(t.load_order()))], ff.run(t.load_order(), t.base, t.state)['npcs'],
            set(ff.chk.npc_records(t.mods / ff.MOD / ff.PLUGIN))))

def _face(case):
    t = pf.FaceForwardTests('load_order')
    t.setUp()
    case.addCleanup(t.doCleanups)
    return t

class INV34FaceForwardBijectiveRemap253CapAndUnicodeMasters(TC):

    def test_remap_is_a_bijection_and_masters_encode(self):
        r = _r('INV34')
        pool = [f'm{k}.esp' for k in range(300)]
        for _ in range(100):
            used = set(r.sample(pool, r.randint(1, 253)))
            pos = {n: k for k, n in enumerate(r.sample(pool, 300))}
            masters, fid = ff.compact_masters(used, pos)
            keys = {(r.choice(masters), r.randrange(1, 1 << 24)) for _ in range(60)}
            ae((sorted(used, key=pos.get), keys), (masters, {(masters[v >> 24], v & 16777215) for v in map(fid, keys)}))
        ae([r + b'\x00' for r in ('中文臉.esp'.encode(), b'\xe9.esp', b'A.esp')], [cp.encode_master(n) for n in ('中文臉.esp', 'é.esp', 'A.esp')])

    def test_build_stops_at_253_masters_and_keeps_every_reference(self):
        t = _face(self)
        npcs = (2048, 2049, 2050)
        t.skyrim = {n: pf.npc() for n in npcs}
        t.write_game()
        pf.make_bsa(t.game / 'Skyrim - Meshes0.bsa', [f('skyrim.esm', n) for n in npcs for f in (pf.facegeom, pf.tint)])
        t.order = ['P0', 'P1', 'P2']
        t.names = _jl('["Skyrim.esm","P0.esp","P1.esp","P2.esp"]')
        ghosts = {}
        for k, (n, count) in enumerate(zip(npcs, (150, 150, 60))):
            ghosts[n] = [f'g{k}.esp', '中文臉.esp', *(f'g{k}_{j}.esp' for j in range(count - 2))]
            pf.write_plugin(t.mods / f'P{k}/P{k}.esp', ['Skyrim.esm', *(g.encode().decode('latin-1') for g in ghosts[n])],
                            {b'NPC_': {n: t.subs([16779673], [(b'SPLO', pf.u32(j + 1 << 24 | 2560 + j)) for j in range(count)])}})
        res = ff.run(t.load_order(), t.base, t.state)
        raw = rbytes((out := t.mods / ff.MOD / ff.PLUGIN))
        masters = ff.read_tes4(io.BytesIO(raw), len(raw))['masters']
        ae(('GENERATED', ['skyrim.esm:00000800', 'skyrim.esm:00000802'], [('skyrim.esm:00000801', 'MORE_THAN_253_MASTERS')]),
           (res['status'], res['npcs'], [tuple(u) for u in res['unfixed']]))
        at(len(masters) == len(set(masters)) <= 253 and '中文臉.esp'.encode() + b'\x00' in raw)
        for n in (2048, 2050):
            _, subs, names = ff._raw_npcs(out, {(key := ('skyrim.esm', f'{n:08x}'))})[key]
            ae([(g, 2560 + j) for j, g in enumerate(ghosts[n])],
               [(names[v >> 24], v & 16777215) for tag, p in subs if tag == b'SPLO' for v in struct.unpack('<I', p)])

class INV35UniversalTuneBoundsAndOSRestoreIdempotence(FakeMO2, TC):

    def test_framerates_stay_ordered_and_below_refresh(self):
        self.profile_files(modlist='+Core\n')
        _w(self.mp('Core/SKSE/Plugins'), _jl('{"EngineFixes.toml":"[Patches]\\n","SSEDisplayTweaks.ini":"[Render]\\n","CommunityShaders.dll":"x"}'))
        r = _r('INV35')
        gpus, vrams, hzs0 = _jl((
            '[[null,"NVIDIA GeForce RTX 5090","AMD Radeon RX 7900 XTX","Intel(R) UHD Graphics"],'
            '[null,6,8,12,24,32],[24,30,48,60,144,199,200,240,360]]'
        ))
        for hz, vrr in prod(sorted({*hzs0, *r.sample(range(24, 361), 12)}), (True, False, None)):
            gpu = r.choice(gpus)
            vram = r.choice(vrams)
            wjson(self.pf('modops-hardware-report.json'), {'gpu': {'vram_bytes': vram and vram << 30}})
            res = st.tune(self.ctx, fps=r.choice((None, 30, 90, 500)), dry_run=True,
                          hardware={'width': 1920, 'height': 1080, 'refresh_hz': hz, 'vrr': vrr, 'gpu': gpu})
            val = {s['key']: s['new'] for f in res['files'] for s in f['settings']}
            lo, hi, cap_ = (int(val[k]) for k in ('MinimumFramerate', 'MaximumFramerate', 'FramerateLimit'))
            at(0 < lo <= cap_ <= hz and lo <= hi <= hz and (gpu is not None and hz >= 200 or not res['frame_generation']))
            if vram is None:
                ae(['medium', True, False], [*_g(st._hw_preset(self.ctx), 'name fallback'), res['frame_generation']])

    def test_os_apply_then_restore_is_the_identity(self):
        r, ch, _, rr = _rnd('INV35os')
        exe = 'C:\\Games\\Skyrim Special Edition\\SkyrimSE.exe'
        ctx = NS(mo2=Path('E:/M'), profile_dir=self.base, game_exe=exe)
        wjson(self.base / 'modops-hardware-report.json', _jl('{"system":{"hardware_gpus":2}}'))
        hdrs = _jl('["AutoHDREnable=1;","AppStatus=1;gpupreference=1;","GpuPreference=2;",""]')
        for _ in range(40):
            fake = _os.FakeOS()
            fake.la = r.randrange(4)
            fake.d83 = r.randrange(2)
            fake.active = ch(sorted(fake.schemes))
            for hive, key, value, _ in _os.hw.OS_REGISTRY.values():
                fake.reg.pop((hive, key, value), None)
                if rr() < 0.7:
                    fake.reg[hive, key, value] = r.randrange(6)
            if rr() < 0.7:
                fake.reg['HKCU', _os.hw.AUTOHDR_KEY, exe] = ch(hdrs)
            before = fake.state()
            kw = {'include_mpo': rr() < 0.5, 'fix_autohdr': rr() < 0.5, 'reg_reader': fake.read, 'cache_dirs': []}
            with po(_os.hw, 'has_battery', rr() < 0.5):
                res = _os.hw.apply_os_optimization(ctx, dry_run=False, backup_dir=self.base, runner=fake.run, reg_writer=fake.write, **kw)
                ae([], _os.hw.apply_os_optimization(ctx, runner=fake.run, **kw)['steps'])
                for _ in range(2):
                    _os.hw.restore_os_optimization(res['backup'], runner=fake.run, reg_writer=fake.write)
                    ae(before, fake.state())

class INV36VersionWeakOrderAndUpdateEpistemicHonesty(FakeMO2, TC):

    def test_strict_weak_order_and_zero_padding(self):
        r, ch, ri, _ = _rnd('INV36')
        newer = modops.version_newer
        def core():
            return '.'.join(str(r.randrange(3)) for _ in range(ri(1, 4)))
        def same(x, y):
            return not newer(x, y) and not newer(y, x)
        sfx = _jl('["","","a","g","-rc1","rc2","-beta","-beta.2","-alpha"]')
        vs = [ch(('', 'v')) + core() + ch(sfx) for _ in range(60)]
        for a, b, c in (r.choices(vs, k=3) for _ in range(6000)):
            if (newer(a, a) or (newer(a, b) and newer(b, a)) or (newer(a, b) and newer(b, c) and not newer(a, c))
                    or (same(a, b) and same(b, c) and not same(a, c))):
                self.fail(f'not a strict weak order: {a} {b} {c}')
        at(all(v.count('.') == 3 or (same(v, v + '.0') and newer(v, v + '-rc1') and newer(v + 'g', v + 'f') and newer(v + 'f', v))
               for v in (core() for _ in range(100))))

    def test_an_unknown_check_is_never_up_to_date_and_never_wipes(self):
        self.catalog([])
        self.args.include_tools = True
        path = self.mo2 / 'modops/tool-updates.json'
        for states in prod(('unknown', 'same', 'newer'), repeat=3):
            wjson(path, {'updates': [{'name': f'T{i}'} for i in range(3)]})
            rows = [{'name': f'T{i}', 'source': 'tool', 'repo': f'o/t{i}', 'installed': '1',
                     'available': {'same': '1', 'newer': '2'}.get(s, s), 'update': s == 'newer'} for i, s in enumerate(states)]
            with po(modops, 'detect_updates', rows), _q() as out:
                modops.run_update(self.args)
            text = out.getvalue()
            ae(('unknown' in states, set(states) == {'same'}, {f'T{i}' for i, s in enumerate(states) if s != 'same'}),
               ('UNVERIFIED (unknown)' in text, 'up to date' in text, {u['name'] for u in modops.load_json(path)['updates']}))

def _env(case, base):
    t = type('Env', (base, TC), {'runTest': lambda self: None})()
    t.setUp()
    case.addCleanup(t.doCleanups)
    return t

class INV37PersistentWorldCellIsNeverPlacedInAnExteriorBlock(TC):

    def test_persistent_cell_is_skipped_and_its_exterior_twin_is_forwarded(self):
        t = _env(self, cpt.T12ConflictPatchEnv)
        wrld = record('WRLD', 60, [sub('EDID', z('Tamriel')), sub('DATA', b'\x00')])
        def world(image, persistent=1024):
            def cell(fid, g, fl):
                return record('CELL', fid, [sub('EDID', z(f'C{fid}')), sub('DATA', bytes(2)),
                                            sub('XCLC', pk('<iiI', *g, 0)), sub('XCIM', pk('<I', image))], fl)
            return [group('WRLD', wrld + group(pk('<I', 60), cell(2067, (0, 0), persistent)
                                               + group(pk('<hh', 1, -1), group(pk('<hh', 4, -1), cell(2066, (-5, 39), 0), 5), 4), 1))]
        for flags, fwd, sk in ((1024, {2066}, {('CELL skyrim.esm:000813', 'PERSISTENT_WORLD_CELL')}), (0, {2066, 2067}, set())):
            res, order, vis = t.three(world(2305, flags), world(2321, flags), world(2305, flags), {'a.esp': {'C.ImageSpace'}})
            got = t.read_back(t.written(res, order, vis)[0])
            ae((fwd, sk, {t.sky_key(2321)}),
               ({k[1] for k in got if k[2] == b'CELL'}, {(s['record'], s['reason']) for s in res['skipped']},
                {t.keys(got['skyrim.esm', n, b'CELL'], 'XCIM')[0] for n in fwd}))

class INV38Utf8MasterRoundTripsEndToEnd(TC):

    def test_chinese_master_survives_read_patch_and_validate(self):
        def armo(*kw):
            return cpt.ag(cpt.armo(2048, 'Base', kw))
        for name, raw in (('中文模組.esp', '中文模組.esp'.encode()), ('é模.esp', 'é模.esp'.encode()), ('é.esp', b'\xe9.esp')):
            t = _env(self, cpt.T12ConflictPatchEnv)
            t.game_plugin(cpt.SKY, plugin_bytes(armo(2304)))
            t.mod('Han', {name: plugin_bytes([], masters=(cpt.SKY,))})
            t.mod('ModB', {'B.esp': plugin_bytes(armo(2304), masters=(cpt.SKY,))})
            t.mod('ModA', {'A.esp': plugin_bytes(armo(2304, 16779776), masters=(cpt.SKY, '@@')).replace(
                sub('MAST', b'@@\x00'), sub('MAST', raw + b'\x00'))})
            data = bytearray(rbytes((path := t.mo2 / 'mods/ModA/A.esp')))
            struct.pack_into('<I', data, 4, data.index(b'GRUP') - 24)
            put(path, data)
            ae([cpt.SKY, name], vfs._tes4(path)['masters'])
            res, order, vis = t.execute(['ModB', 'ModA', 'Han'], [name, 'A.esp', 'B.esp'], {'a.esp': {'Keywords'}})
            out, info, built = t.written(res, order, vis)
            at(([cpt.SKY, name], info['masters'], True) == (info['masters'], vfs._tes4(out)['masters'], sub('MAST', raw + b'\x00') in built)
               and (name.casefold(), 2560) in t.keys(t.read_back(out)['skyrim.esm', 2048, b'ARMO'], 'KWDA'))
            put(out, built.replace(raw, b'x' * len(raw)))
            _ar(ValueError, cp.validate_plugin, out, info, order, vis, rx='masters not in the load order')

class INV39LootLiteralNamesAreNotRegexes(TC):

    def test_literal_metacharacters_and_real_regexes(self):
        def active(txt, *on):
            return bt.evaluate(f'active("{txt}")', bt.ConditionContext(active=on))
        lit, rx = _jl((
            '[[["Foo+Bar.esp","FoooBar.esp"],["Mod (SE).esp","Mod SE.esp"],["Patch [1].esp","Patch 1.esp"]],'
            '[["Patch \\\\[\\\\d\\\\]\\\\.esp","Patch [1].esp",true],["Foo.*\\\\.esp","Foo+Bar.esp",true],'
            '["(A|B)\\\\.esp","B.esp",true],["Foo.*\\\\.esp","Bar.esp",false]]]'
        ))
        ae(([[True, True, False, False]] * 3, [w for _, _, w in rx]),
           ([[active(n, n), active(n, n.upper()), active(n, tw), active(n)] for n, tw in lit], [active(t, o) for t, o, _ in rx]))

class INV40KilledCompactAndFaceForwardRetryAndCellGuard(TC):

    def compact(self):
        t = sc.CompactSmoke('_run_one')
        t.setUp()
        self.addCleanup(t.doCleanups)
        return (t, t.folder / '.modops-compact/Pack.esp.orig')

    def test_a_killed_compact_retries_and_a_foreign_backup_is_kept(self):
        t, orig = self.compact()
        put(orig, t.original)
        put(t.folder / '.modops-compact-Pack.esp.tmp', b'half')
        ae(('COMPACTED', t.original, 'RESTORED', t.original),
           (t._run_one()['status'], rbytes(orig), sc.compact.restore_compacted(t.path)['status'], rbytes(t.path)))
        t, orig = self.compact()
        real = os.replace
        with pn(sc.compact.os, 'replace', lambda s, d: None if Path(d) == t.path else real(s, d)):
            t._run_one()
        ae((t.original, True, 'COMPACTED'), (rbytes(t.path), orig.with_name('Pack.esp.json').is_file(), t._run_one()['status']))
        t, orig = self.compact()
        put(orig, b'another version')
        ae(('RECEIPT_CONFLICT', b'another version', t.original), (t._run_one()['reason'], rbytes(orig), rbytes(t.path)))

    def test_a_remapped_interior_cell_is_refused(self):
        t = self.compact()[0]
        def nest(rec):
            return sc.group(int.from_bytes(b'CELL', 'little'), sc.group(5, sc.group(6, rec, 3), 2), 0)
        put(t.path, (data := sc.plugin(nest(sc.record(b'CELL', 74565, sc.sr(b'EDID', b'Room\x00') + sc.sr(b'DATA', b'\x01\x00'))))))
        res = t._run_one()
        ae(('UNSUPPORTED_RECORD', True, data), (res['reason'], 'CELL block labels' in res['detail'], rbytes(t.path)))
        put(t.path, sc.plugin(nest(sc.record(b'MISC', 74565, sc.sr(b'EDID', b'Room\x00')))))
        ae('COMPACTED', t._run_one()['status'])

    def test_a_killed_face_forward_is_not_foreign(self):
        for left, foreign in prod(((), (ff.PLUGIN + '.tmp',), (ff.PLUGIN + '.tmp', ff.RECEIPT + '.modops-tmp')), ((), ('owner.txt',), (ff.PLUGIN,))):
            t = _face(self)
            (folder := t.mods / ff.MOD).mkdir()
            for n in left + foreign:
                put(folder / n, b'mine')
            ae(('FOREIGN_FOLDER' if foreign else 'GENERATED', [b'mine'] * len(foreign)),
               (ff.run(t.load_order(), t.base, t.state)['status'], [rbytes(folder / n) for n in foreign]))

class INV41LargeDumpAndUniqueOsBackups(FakeMO2, TC):

    def test_a_bad_or_oversized_dump_is_reported_and_never_read_into_memory(self):
        dump = self.base / 'dumps/SkyrimSE.exe.1.dmp'
        def collect():
            with _q(), po(Path, 'read_bytes', se=AssertionError('dump read into memory')):
                return ad.collect(self.ctx, 0, dump_root=dump.parent, papyrus_reader=lambda *_a: [],
                                  event_reader=lambda *_a, **_k: None, skse_reader=lambda *_a: [])
        put(dump, minidump())
        ae((str(dump), False), ((res := collect())['dump'], 'dump_error' in res))
        with po(ad.mmap, 'mmap', se=OSError(12, 'Not enough memory')):
            ain('Not enough memory', collect()['dump_error'])
        with pn(ad, 'MAX_DUMP_BYTES', 1 << 20):
            with dump.open('r+b') as f:
                f.truncate((1 << 20) + 1)
            ae((None, True), ((res := collect())['dump'], 'invalid minidump header' in res['dump_error']))
        put(dump, b'')
        ain('dump_error', collect())

    def test_two_backups_in_one_clock_tick_never_collide(self):
        fake = _os.FakeOS()
        ctx = NS(mo2=Path('E:/M'), profile_dir=self.base, game_exe=None)
        before = fake.state()
        kw = {'dry_run': False, 'backup_dir': self.base / 'b', 'runner': fake.run, 'reg_writer': fake.write, 'reg_reader': fake.read, 'cache_dirs': []}
        with po(_os.hw.time, 'time_ns', 10 ** 18), po(_os.hw.time, 'strftime', '20260101-000000'):
            first, second = (_os.hw.apply_os_optimization(ctx, **kw)['backup'] for _ in range(2))
        at({Path(first), Path(second)} == set((self.base / 'b').glob('os-optimize-backup-*.json')) and first != second and fake.state() != before)
        _os.hw.restore_os_optimization(first, runner=fake.run, reg_writer=fake.write)
        ae(before, fake.state())

class INV42ReceiptStateHashHairMassAndHolisticPrecision(TC):

    def test_wind_warns_only_on_the_winning_low_mass(self):
        for mass, bad in _jl('[["0.01",true],["50",false],["<!-- x -->50",false]]'):
            with _td() as d:
                ae(['FSMP_WIND_EXPLOSION'] if bad else [],
                   _p.v141_stack(str(d), hair=True, smp_dll=True, wind=(True, 1.0),
                                 files=[('meshes/hair/smp/hair.xml', ('<!-- <mass>0.01</mass> -->' if mass == '50' else '') + f'<mass>{mass}</mass>')])[1])

    def test_known_upstream_gaps_are_info_and_new_ones_warn(self):
        cases, udrs = _jl((
            '[[["Journeyman.esp","MAG_JourneymanDistribution_Script","INFO"],'
            '["Journeyman.esp","qf_new","WARN"],["Other.esp","MAG_JourneymanDistribution_Script","WARN"]],'
            '[[{"Dawnguard.esm":2},"INFO"],[{"Dawnguard.esm":2,"Mod.esp":1},"WARN"]]]'
        ))
        for (plugin, script, want), (udr, conf) in prod(cases, udrs):
            with _td() as d, _ep(MODOPS_NO_MODEL_CONFIG='1'):
                put(d / 'mods/Q' / plugin, plugin_bytes([group('QUST', record('QUST', 2048, [
                    sub('VMAD', pk('<hhHH', 5, 2, 1, len(script)) + script.encode() + b'\x00\x00\x00')]))]))
                _w(d / 'p', {'modlist.txt': '+Q\n', 'plugins.txt': f'*{plugin}\n'})
                wjson(d / 'p/modops-deleted-records.json', {'status': 'WARN', 'udr': {'by_plugin': udr}})
                ae([want, conf], _g(audit.holistic_qa(NS(profile_dir=d / 'p', mo2=d, game=None)), 'dimensions.quests.status dimensions.conflicts.status'))

class INV43ProgressiveGoDefersOnlyBadArchives(TC):

    def install(self, error):
        t = _env(self, cap.CapstoneGoGates)
        acq, inst = t.acquire_with(error)
        return (*t.go(t.progressive_rows(), acquire=acq, extra=(inst,)), t)

    def test_real_corrupt_and_encrypted_zips_and_bad_priority_defer(self):
        with _td() as d:
            raw = bytearray(rbytes(zip_file(d / 'ok.zip', {'a.txt': b'x' * 99})))
            with zipfile.ZipFile((buf := io.BytesIO()), 'w', zipfile.ZIP_DEFLATED) as zf:
                zf.writestr('a.txt', b'x' * 99)
            broken = bytearray(buf.getvalue())
            broken[35] = 255
            for pos in (6, raw.index(b'PK\x01\x02') + 8):
                raw[pos] |= 1
            errors = [_ar(kind, modops.extract, put(d / f'{nm}.zip', bytes(dt)), d / nm)
                      for nm, dt, kind in (('bad', b'not a zip', zipfile.BadZipFile), ('deflate', broken, zlib.error), ('secret', raw, RuntimeError))]
            _w(d / 'x', {'a.esp': b'x', 'fomod/ModuleConfig.xml': (
                '<config><moduleName>M</moduleName><requiredInstallFiles><file source="a.esp" priority="high"/></requiredInstallFiles></config>'
            )})
            errors.append(_ar(modops.ModopsError, modops.assemble_fomod, d / 'x', d / 'out', {}, {'name': 'Chooser'},
                              rx="priority 'high' is not a number"))
        for err in errors:
            exc, _, t = self.install(err)
            ae((True, {'Chooser': f'{type(err).__name__}: {err}'}), (isinstance(exc, cap.Stop), t.size_doc['deferred_reasons']))

    def test_a_lost_lease_or_unknown_runtime_error_is_never_swallowed(self):
        at(issubclass(modops.DesktopLeaseError, RuntimeError))
        for err in (modops.DesktopLeaseError('lease lost'), modops.DesktopLeaseError('encrypted password'), RuntimeError('engine bug')):
            exc, out, _ = self.install(err)
            ae((err, False), (exc, 'DEFERRED' in out))

class INV44ToolExitNeedsTwoConsecutiveAbsentPolls(TC):

    def test_restart_gap_and_unreadable_list_are_not_an_exit(self):
        bad = ValueError('bad list')
        for seq, want, polls in (([{1}, set(), {1}, set(), set()], True, 5), ([bad, set(), bad, set(), set()], True, 5),
                                 ([set(), {1}] * 9, False, 11), ([bad] * 18, False, 11)):
            clock = FakeClock()
            probe = mock.Mock(side_effect=seq)
            ae((want, polls), (modops._wait_tool_exit('x.exe', timeout=10, pids_fn=probe, sleep=clock.sleep, monotonic=clock.now), probe.call_count))

class INV46ArchivedReceiptMovesJsonFirst(TC):

    def test_a_failure_between_the_moves_heals_itself(self):
        real = os.replace
        for fails, stuck in _jl('[[".orig","COMPACTED"],[".json","COMPACTED"],["reversed","RECEIPT_CONFLICT"]]'):
            t, orig = INV40KilledCompactAndFaceForwardRetryAndCellGuard.compact(self)
            ae('COMPACTED', t._run_one()['status'])
            if fails == 'reversed':
                put(t.path, t.original)
                orig.unlink()
            else:
                def move(s, d):
                    if str(s).endswith('Pack.esp' + fails):
                        raise PermissionError('locked')
                    return real(s, d)
                with pn(os, 'replace', move):
                    _ar(PermissionError, sc.compact.restore_compacted, t.path)
                ae((t.original, True, fails == '.json'), (rbytes(t.path), orig.is_file(), orig.with_name('Pack.esp.json').is_file()))
            ae(stuck, (res := t._run_one()).get('reason', res['status']))

class INV47RestoreIsStagedAndHandlesReadOnly(FakeMO2, TC):

    def live(self):
        return [self.mp('M/sub/a.txt'), self.ini / 'Skyrim.ini']

    def test_read_only_targets_restore_and_a_failed_copy_keeps_the_target(self):
        for p in self.live():
            put(p, b'old')
        snap = quiet(modops.snapshot, self.ctx, mods=['M'])
        for p in self.live():
            put(p, b'new')
        put(self.mp('M/extra.txt'))
        for name, only in _jl('[["copytree","mods"],["copy2","ini"]]'):
            with po(modops.shutil, name, se=OSError(28, 'disk full')):
                _ar(OSError, quiet, modops.restore, snap, keep=lambda rec, *_: rec['root'] != only)
            ae([b'new'] * 2, [rbytes(p) for p in self.live()])
        for p in self.live():
            p.chmod(292)
        self.mp('M/sub').chmod(365)
        quiet(modops.restore, snap)
        ae(([b'old'] * 2, []), ([rbytes(p) for p in self.live()],
            [p for p in self.base.rglob('*') if p.name == 'extra.txt' or p.name.endswith(('.modops-new', '.modops-old'))]))

class INV48AtomicReplaceTempNamesAreUnique(TC):

    def test_interleaved_writers_never_share_a_temp(self):
        with _td() as d:
            path = d / ff.RECEIPT
            real = os.replace
            temps = []
            def interleave(s, dst):
                temps.append(Path(s).name)
                if len(temps) == 1:
                    modops.atomic_replace_bytes(path, b'second')
                return real(s, dst)
            with pn(os, 'replace', interleave):
                modops.atomic_replace_bytes(path, b'first')
            ae((b'first', 2, [path]), (rbytes(path), len(set(temps)), list(d.iterdir())))
        for left, want in ((temps, 'GENERATED'), (['owner' + temps[0]], 'FOREIGN_FOLDER'), ([temps[0] + '.txt'], 'FOREIGN_FOLDER')):
            t = _face(self)
            for n in left:
                put(t.mods / ff.MOD / n, b'mine')
            ae(want, ff.run(t.load_order(), t.base, t.state)['status'])

class INV49LockedLedgerIsKeptAndCorruptOneMovesAside(TC):

    def test_provenance_and_cache_index(self):
        def prov(path, n):
            modops.record_provenance(path, 'seen', {'uid': f'local:{n}', 'name': n})
        def cache(path, n):
            modops._write_cache_index(path.parent, {**modops.cache_index(path.parent, write=True), n: {'size': 1}})
        for write, names in ((prov, lambda p: {r['name'] for r in modops.provenance_rows(p)}), (cache, lambda p: set(modops.cache_index(p.parent)))):
            with _td() as d, _q():
                path = d / modops.CACHE_INDEX
                write(path, 'a')
                write(path, 'b')
                ae({'a', 'b'}, names(path))
                before = rbytes(path)
                with po(modops, 'read_json', se=PermissionError('locked')):
                    _ar(PermissionError, write, path, 'c')
                ae((before, [path]), (rbytes(path), list(d.iterdir())))
                for bad in (b'{"rows": [', b'[]'):
                    put(path, bad)
                    write(path, 'c')
                    at({'c'} == names(path) and bad in [rbytes(p) for p in d.glob(path.name + '.corrupt*')])
                ae(2, len(list(d.glob(path.name + '.corrupt*'))))

class INV50LockedArchiveIsNeverQuarantined(FakeMO2, TC):

    def test_only_a_real_mismatch_quarantines(self):
        sha = _sha(b'good')
        row = self.entry('A', kind='direct', archive='A.7z', url='https://example.com/A.7z', sha256=sha)
        for where, err in prod(('downloads', 'cache'), (PermissionError('locked'), OSError(5, 'I/O'), None)):
            path = put((self.mo2 / 'downloads' if where == 'downloads' else self.base / 'cache') / 'A.7z', b'wrong')
            self.ctx.download_cache = self.base / 'cache' if where == 'cache' else None
            if where == 'cache':
                modops._write_cache_index(path.parent, {'A.7z': {'sha256': sha, 'size': 5}})
            with _q(), po(modops, 'sha256', se=err, wraps=None if err else modops.sha256):
                if where == 'cache':
                    at(modops._verified_cache_archive(self.ctx, 'A.7z', sha) is None)
                else:
                    with po(modops, 'download_verified', se=modops.ModopsError('offline')):
                        _ar(modops.ModopsError, modops.acquire, self.ctx, [row], force=True, rx='locked or unreadable' if err else 'offline')
            ae((err is not None, err is None), (path.is_file(), (path.parent / modops.QUARANTINE_DIR).is_dir()))

class INV51BreakerWaitsForTheLongestLimit(TC):

    def test_retry_after_and_reset_both_bind(self):
        now = 1800000000
        for retry, reset, want in _jl('[[7200,3600,7200],[30,3600,3600],[30,null,null],[null,3600,3600],[null,null,null]]'):
            b = nx.Breaker(clock=lambda: now)
            b.record(429, {'X-RL-Hourly-Remaining': '0', **({'Retry-After': str(retry)} if retry else {}),
                           **({'X-RL-Hourly-Reset': datetime.datetime.fromtimestamp(now + reset, datetime.timezone.utc).isoformat()} if reset else {})})
            ae(('OPEN_QUOTA', now + (float('inf') if want is None else want), False), (b.state, b.until, b.allow()))
        (b := nx.Breaker(clock=lambda: now)).record(429, {'Retry-After': '30'})
        ae(now + 30, b.until)

class INV52InflateNeverPassesItsCap(TC):

    def test_cap_is_exact_and_a_bomb_stays_small(self):
        packed = zlib.compress((data := _r('INV52').randbytes(5000)))
        def rec(n, body):
            return pk('<I', n) + body
        ae((data, None, None, None, data),
           (vfs._inflate(packed, 5000), vfs._inflate(packed, 4999), vfs._inflate(packed[:-1], 5000),
            vfs._inflate(packed + b'x', 5000), vfs.decompress_record(rec(5000, packed), 5000)))
        for body, cap_ in ((rec(5000, packed), 4999), (rec(4999, packed), 5000), (rec(5001, packed), 9999), (rec(5000, packed + b'x'), 5000)):
            _ar(vfs.PluginError, vfs.decompress_record, body, cap_)
        bomb = zlib.compress(bytes(32 << 20))
        tracemalloc.start()
        self.addCleanup(tracemalloc.stop)
        at(vfs._inflate(bomb, 1000) is None)
        _ar(vfs.PluginError, vfs.decompress_record, rec(1000, bomb))
        at(tracemalloc.get_traced_memory()[1] < 1 << 20)

class _ProfileSnapshot(TC):

    def setUp(self):
        self.d = self.enterContext(_td())
        self.prof = self.d / 'prof'
        self.ow = self.d / 'overwrite'

    def fill(self, tag, names=size.SNAPSHOT_FILES):
        for n in names:
            put(self.prof / n, f'{tag}\r\n中文 {n}\n'.encode())
        put(self.ow / 'SKSE' / f'{tag}.bin', tag.encode())

    def state(self):
        return {p.relative_to(self.d).as_posix(): modops.sha256(p) for rt in (self.prof, self.ow) for p in rt.rglob('*') if p.is_file()}

    def snap(self, unit):
        return Path(size.snapshot_profile(self.prof, self.ow, self.d / 'snaps', unit))

    def restore(self, snap):
        size.restore_profile_snapshot(snap, self.prof, self.ow)

class INV53SnapshotManifestMustBeComplete(_ProfileSnapshot):

    def test_a_wrong_key_set_touches_nothing(self):
        self.fill('old')
        old = self.state()
        snap = self.snap('u')
        doc = rjson((manifest := snap / 'manifest.json'))
        shutil.rmtree(self.ow)
        self.fill('new')
        new = self.state()
        files = doc['files']
        for bad in ({}, *({k: v for k, v in files.items() if k != g} for g in files), {**files, 'extra.txt': None},
                    {**files, 'plugins.txt': '0' * 64}, {**files, 'overwrite': None}, None, []):
            wjson(manifest, {**doc, 'files': bad})
            _ar(RuntimeError, self.restore, snap, rx='SNAPSHOT_CORRUPT')
            ae(new, self.state())
        wjson(manifest, doc)
        self.restore(snap)
        ae(old, self.state())

class INV54OverwriteIsStagedPastReadOnlyRemnants(_ProfileSnapshot):

    def test_read_only_remnants_and_a_failed_stage(self):
        self.fill('old')
        old = self.state()
        snap = self.snap('u')
        shutil.rmtree(self.ow)
        self.fill('new')
        new = self.state()
        stale = put(self.d / 'overwrite.restore/stale.bin')
        for p in (stale, self.ow / 'SKSE/new.bin', self.prof / 'plugins.txt'):
            p.chmod(292)
        with po(size.shutil, 'copytree', se=OSError(28, 'disk full')):
            _ar(OSError, self.restore, snap)
        ae(new, self.state())
        put(stale).chmod(292)
        self.restore(snap)
        ae((old, False), (self.state(), stale.parent.exists()))

class INV55SkseDialogNamesEveryDll(TC):

    def test_spaces_and_uppercase(self):
        with _td() as d:
            put(d / 'SKSE/skse64.log', ''.join(f'plugin {a} (00000001 Name 00000001) {b} (handle 0)\n' for a, b in _jl((
                '[["My Cool Mod.DLL","disabled, incompatible"],["plain.dll","reported as incompatible"],'
                '["Old One.Dll","must be recompiled"],["Good Mod.dll","loaded correctly"],["notes.txt","disabled"]]'
            ))))
            ae((['My Cool Mod.DLL', 'Old One.Dll', 'plain.dll'], ['Other Title.dll']),
               (st._dialog_dlls(NS(ini=d), 'SKSE Plugin Loader (2.3.1)'), st._dialog_dlls(NS(ini=d), 'Other Title.dll')))

class INV56PrereleaseRanksBelowRelease(TC):

    def test_total_order_chain(self):
        key = ag._version_key
        at(all(key(lo) < key(hi) and not (key(hi) < key(lo)) for chain in _jl((
            '[["3.0-alpha-60","3.0-Alpha-177","3.0-beta-1","3.0-rc1","3.0","3.0.1","3.1-alpha-1","3.1"],'
            '["1.0-rc1","1.0"],["5.3.2","5.3.2a","5.3.2b","5.3.3"],["Alpha-60","Alpha-100"]]'
        )) for lo, hi in itertools.combinations(chain, 2)))
        ae((key('3.0-ALPHA-1'), key('1.0'), ()), (key('3.0_alpha.1'), key('', 'Tool 1.0'), key('')))

class INV57MetaCacheAcceptsOnlyLiveAges(TC):

    def test_age_bounds(self):
        now = [1000.0]
        (cache := nx.MetaCache(None, clock=lambda: now[0])).put('k', 60, 'v')
        for age, want in _jl('[[-1000000.0,null],[-0.5,null],[0,"v"],[59.5,"v"],[60,null],[1000000.0,null]]'):
            now[0] = 1000.0 + age
            ae(want, cache.get('k'))

class INV59ReportOnlyNeverPassesAndPluginLinesDedupe(TC):

    def test_all_report_only_is_unverified(self):
        parts = [(k, '?', {'ok': 'ok'}, 'ok') for k in ('screen', 'language')]
        ae(['PASS', 'PASS', 'UNVERIFIED'],
           [uiqa.two_part_verdict('x.png', parts, judge=lambda *a, **k: _jl('{"status":"PASS","reason":"VISION_EXPECTED"}'),
                                  report_only=tuple(only))['status'] for only in _jl('[[],["language"],["screen","language"]]')])

    def test_plugin_lines_are_unique_ignoring_case(self):
        with _td() as d:
            _w(d, {'plugins.txt': '# note\n*A.esp\na.ESP\nB.esp\n', 'loadorder.txt': 'A.esp\nb.esp\nB.ESP\n'})
            ae((['b.ESP', 'New.esp'], (_jl('["# note","*A.esp","*B.esp","*New.esp"]'), ['A.esp', 'b.esp', 'New.esp']), []),
               (modops_shared.enable_plugin_lines(d, _jl('["b.ESP","New.esp","NEW.esp","a.esp"]')),
                tuple(rtxt(d / n).splitlines() for n in ('plugins.txt', 'loadorder.txt')),
                modops_shared.enable_plugin_lines(d, ['NEW.ESP'])))

class INV60NoLaunchWithoutASaveBackup(FakeMO2, TC):

    def test_a_failed_backup_never_starts_mo2(self):
        class Started(Exception):
            pass
        def launch(backup, budget=False):
            self.ctx._go_launch_budget = modops.GameLaunchBudget() if budget else None
            with contextlib.ExitStack() as s:
                for p in (po(modops, 'skyrim_running', False), po(st, 'skyrim_pids', set()),
                          po(modops.modops_worldqa, 'prepare_plain_launch_qa', {}), po(modops, 'backup_saves', **backup), _q()):
                    s.enter_context(p)
                popen = s.enter_context(po(modops.subprocess, 'Popen', se=Started))
                try:
                    modops.launch(self.ctx)
                except (Started, OSError, modops.ModopsError) as exc:
                    return (type(exc), popen.call_count)
        put(self.ini / 'Saves/a.ess', b'save')
        for budget in (False, True):
            ae(((OSError, 0), (Started, 1)),
               (launch({'side_effect': OSError(28, 'disk full')}, budget), launch({'side_effect': modops.backup_saves}, budget)))
        ae(((modops.ModopsError, 0), {b'save'}),
           (launch({'return_value': self.base}, True), {rbytes(p) for p in self.ctx.backup.glob('saves-*/formal/a.ess')}))

class INV62NoWriteEscapesItsRoot(TC):

    def test_archive_members_and_links(self):
        with _td() as d:
            base = d / 'a/b'
            for i, name in enumerate(_jl('["../evil.txt","x/../../evil.txt","/evil.txt","C:/evil.txt","..\\\\evil.txt"]')):
                _ar(modops.ModopsError, modops.extract, zip_file(d / f'{i}.zip', {'ok.txt': b'1', name: b'x'}), base / str(i))
            (link := zipfile.ZipInfo('link')).external_attr = 41471 << 16
            _ar(modops.ModopsError, modops.extract, zip_file(d / 'l.zip', {link: b'../evil.txt'}), base / 'l', rx='link')
            (outside := d / 'outside').mkdir()
            base.mkdir(parents=True)
            if os.name == 'nt':
                __import__('_winapi').CreateJunction(str(outside), str(base / 'sub'))
            else:
                (base / 'sub').symlink_to(outside, target_is_directory=True)
            nested = zip_file(d / 'n.zip', {'sub/evil.txt': b'x'})
            for out in (base, base / 'sub'):
                _ar(modops.ModopsError, modops.extract, nested, out)
            ae(([], []), (list(outside.iterdir()), list(d.rglob('evil.txt'))))
            modops.extract(nested, base / 'plain')
            ae(b'x', rbytes(base / 'plain/sub/evil.txt'))

    def test_atomic_replace_swaps_the_link_and_never_writes_through_it(self):
        with _td() as d:
            for i, make in enumerate((os.link, os.symlink)):
                target = put(d / f't{i}', b'outside')
                link = d / f'l{i}'
                try:
                    make(target, link)
                except OSError:
                    continue
                modops_shared.atomic_replace_bytes(link, b'inside')
                ae((b'outside', b'inside', False), (rbytes(target), rbytes(link), link.is_symlink()))

class INV63HostLockIsExclusive(TC):

    def test_one_of_six_racing_threads_wins_and_a_second_process_waits(self):
        with _td() as d, _ep(**{hl.LOCK_ENV: str(d / 'host.lock')}):
            os.environ.pop(hl.TOKEN_ENV, None)
            start = threading.Barrier(6)
            tried = threading.Barrier(6)
            def go(_):
                start.wait(30)
                try:
                    with hl.held('go', timeout=0):
                        return tried.wait(30) >= 0
                except hl.HostLockError:
                    return tried.wait(30) < 0
            for _ in range(10):
                with ThreadPoolExecutor(6) as pool:
                    ae([False] * 5 + [True], sorted(pool.map(go, range(6))))
            child = ("import sys; sys.path.insert(0, sys.argv[1]); import modops_hostlock as hl\n"
                     "try:\n with hl.held('ci', timeout=0): print('IN')\nexcept hl.HostLockError: print('BUSY')")
            def run(**env):
                return subprocess.run([sys.executable, '-B', '-c', child, str(TOOLS)], capture_output=True, text=True,
                                      timeout=CHILD_LIMIT, env={**os.environ, **env}).stdout.strip()
            with hl.held('go', timeout=5) as token:
                ae(('BUSY', 'BUSY', 'IN'), (run(), run(**{hl.TOKEN_ENV: 'forged'}), run(**{hl.TOKEN_ENV: token})))
            ae(('IN', False), (run(), hl.lock_path().exists()))

class INV64PromotedMastersPrecedePlugins(TC):

    def test_masters_stay_before_the_first_esp(self):
        r, ch, ri, _ = _rnd('INV64')
        for _ in range(60):
            old = [f"m{k}{ch(('.esm', '.esl', '.ESM'))}" for k in range(ri(1, 4))] + [f'p{k}.esp' for k in range(ri(1, 4))]
            r.shuffle((new := [f"n{k}{ch(('.esm', '.ESL', '.esp'))}" for k in range(ri(1, 6))]))
            with _td() as d:
                _w(d, {'modlist.txt': '+Old\n+Keep\n', 'plugins.txt': ''.join(f'*{p}\n' for p in old), 'loadorder.txt': ''.join(f'{p}\n' for p in old)})
                size._promote_profile_files(d, ['Old'], ['New'], [], new)
                ae('+New\n-Old\n+Keep\n', rtxt(d / 'modlist.txt'))
                for name in ('plugins.txt', 'loadorder.txt'):
                    rows = [ln.lstrip('*') for ln in rtxt(d / name).splitlines()]
                    esp = [p.casefold().endswith('.esp') for p in rows]
                    ae((sorted(esp), old, set(old + new)), (esp, [p for p in rows if p in old], set(rows)))
        with _td() as d:
            put(d / 'loadorder.txt', 'a.esm\nb.esp\n')
            modops_shared.enable_plugin_lines(d, ['n.esm'])
            ae('a.esm\nb.esp\nn.esm\n', rtxt(d / 'loadorder.txt'))

class INV65NetworkIsClosedByDefault(TC):

    def test_gateway_redirects_and_providers(self):
        good = 'https://api.nexusmods.com/v1'
        hosts = ('api.nexusmods.com',)
        def hop(u):
            return net.Redirects(hosts).redirect_request(net.urllib.request.Request(good), None, 302, 'Found', {}, u)
        ae(('api.nexusmods.com', good + '/x', 'http://127.0.0.1:8080/v1'),
           (net.check_url(good, hosts).hostname, hop(good + '/x').full_url, models.local_url('http://127.0.0.1:8080/v1/')))
        for url, code in _jl((
            '[["http://api.nexusmods.com/v1","HTTPS_REQUIRED"],["https://evil.com","HOST_NOT_ALLOWED"],'
            '["https://api.nexusmods.com.evil.com","HOST_NOT_ALLOWED"],["https://u@api.nexusmods.com","USERINFO_REFUSED"],'
            '["https://8.8.8.8","RAW_IP_REFUSED"],["https://api.nexusmods.com:444","PORT_REFUSED"],["file:///C:/x","HTTPS_REQUIRED"]]'
        )):
            ae((code, code), (_ar(net.NetRefused, net.check_url, url, hosts).code, _ar(net.NetRefused, hop, url).code))
        for url in _jl((
            '["https://8.8.8.8/v1","http://8.8.8.8/v1","https://10.0.0.1/v1","https://api.openai.com/v1",'
            '"https://127.0.0.1:1/v1","http://127.0.0.1/v1","http://k@127.0.0.1:1/v1"]'
        )):
            _ar(ValueError, models.local_url, url)

class INV66SnapshotRoundTripIsByteExact(_ProfileSnapshot):

    def test_every_subset_of_files_round_trips(self):
        for i, names in enumerate(s for n in range(4) for s in itertools.combinations(size.SNAPSHOT_FILES, n)):
            shutil.rmtree(self.prof, ignore_errors=True)
            shutil.rmtree(self.ow, ignore_errors=True)
            self.prof.mkdir()
            self.fill(f'old{i}', names)
            if i % 2:
                shutil.rmtree(self.ow)
            old = self.state()
            snap = self.snap(f'u{i}')
            self.fill('new')
            at(old != self.state())
            self.restore(snap)
            ae((old, bool(i % 2)), (self.state(), not self.ow.exists()))
        put(snap / 'plugins.txt', b'tampered')
        _ar(RuntimeError, self.restore, snap, rx='SNAPSHOT_CORRUPT')
        ae(old, self.state())

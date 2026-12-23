"""INV67-INV70: a process stopped before any file-system write leaves a state the next run completes.
Copy into tests/. On df66c1a3 all four classes fail; each passes with its fix from A19.md."""
import collections, contextlib, io, itertools, json, os, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fixture import FakeMO2, modops, put, zip_file
import modops_hostlock as hl, modops_size as size
from test_formal_invariants_proofs import _RenewalProof, _env

class Killed(BaseException): pass
class Crash:
    """Stops the run before mutation number `at`; every later one fails too, so `finally` blocks cannot tidy up."""
    MUTATIONS, armed = {"os.rename", "os.remove", "os.rmdir", "os.mkdir", "os.chmod", "os.link"}, None
    @classmethod
    def hook(cls, event, args):
        if (me := cls.armed) is None: return
        writes = event == "open" and not isinstance(args[0], int) and (any(c in (args[1] or "") for c in "wax+") if args[1] else bool((args[2] or 0) & (os.O_WRONLY | os.O_RDWR | os.O_CREAT)))
        if writes or event in cls.MUTATIONS:
            me.count += 1
            if me.count > me.at: raise Killed
    def __init__(self, at): self.at, self.count = at, 0
    def finishes(self, fn):
        Crash.armed = self
        try:
            with contextlib.redirect_stdout(io.StringIO()): fn()
        except Killed: return False
        finally: Crash.armed = None
        return True
sys.addaudithook(Crash.hook)
def quiet(fn, *a, **k):
    with contextlib.redirect_stdout(io.StringIO()): return fn(*a, **k)
def files(root): return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}

class INV67KilledRestoreNeverLeavesATornMod(unittest.TestCase):
    def test_every_crash_point_recovers_to_one_whole_version(self):
        for at in itertools.count():
            t = _env(self, FakeMO2)
            mod = t.mo2 / "mods/M"
            def tree(tag): [put(mod / n, tag) for n in (".modops-install.json", "meshes/a.nif", "textures/b.dds")]
            tree(b"old"), (old := files(mod))
            snap = quiet(modops.snapshot, t.ctx, mods=["M"], include_profile=False)
            tree(b"new"), (new := files(mod))
            done = Crash(at).finishes(lambda: modops.restore(snap))
            quiet(modops.recover_interrupted_go, t.ctx)
            with self.subTest(at=at): self.assertIn(files(mod), (old, new))
            if done: break
        self.assertGreater(at, 15)

class INV68ALiveHolderSurvivesAClockStep(unittest.TestCase):
    def test_only_a_dead_or_foreign_owner_is_pre_boot(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {hl.LOCK_ENV: str(Path(d) / "host.lock")}):
            os.environ.pop(hl.TOKEN_ENV, None)
            with hl.held("go", timeout=1):
                (lock := hl.lock_path()), os.utime(lock, (1e9, 1e9))  # the wall clock was stepped past the uptime at creation
                with self.assertRaises(hl.HostLockError), hl.held("ci", timeout=0): pass
            lock.write_text(json.dumps({**hl.owner_record(), "start": 1}), encoding="utf-8")  # counterexample: the PID was reused
            with hl.held("ci", timeout=1): pass

class INV69GoSettlesAKilledRenewalFirst(unittest.TestCase):
    def test_a_later_renewal_never_rolls_back_newer_work(self):
        kills = 0
        for at in range(0, 96, 5):
            t = _env(self, _RenewalProof)
            t.state = t.mo2 / "modops/renewal-state"
            if Crash(at).finishes(t.run_renewal): break
            kills += bool(list(t.state.glob("renewal-*.journal.json")))
            quiet(modops.recover_interrupted_go, t.ctx)
            put(t.prof / "modlist.txt", "+Later\n+OldMod\n"), (mine := put(t.mo2 / "overwrite/SKSE/me.jslot", b"mine"))
            quiet(t.renew, {"slots": {}})
            with self.subTest(at=at): self.assertEqual((True, True), (mine.is_file(), "+Later" in (t.prof / "modlist.txt").read_text(encoding="utf-8")))
        self.assertGreater(kills, 5)

class INV70KilledUpdateRollsForward(unittest.TestCase):
    def test_the_next_go_never_asks_for_the_replaced_archive(self):
        for at in itertools.count(0, 3):
            t = _env(self, FakeMO2)
            rows = lambda v: [t.entry(n, kind="nexus", modid=m, fileid=m * 10 + v, version=str(v), archive=f"{n}-{v}.zip", plugins=[f"{n}.esp"], **extra) for n, m, extra in (("Base", 1, {}), ("Patch", 2, {"patch_for": ["Base"]}))]
            arc = {(e["name"], v): zip_file(t.mo2 / "downloads" / e["archive"], {e["name"] + ".esp": b"TES4" + bytes([v])}) for v in (1, 2) for e in rows(v)}
            pin = lambda v: setattr(t.ctx, "verified_nexus_md5", {n: modops.md5(p) for (n, w), p in arc.items() if w == v})
            pin(1), [quiet(modops.install_one, t.ctx, e, arc[e["name"], 1]) for e in rows(1)]
            t.catalog(rows(1)), (snap := quiet(modops.snapshot, t.ctx, mods=["Base", "Patch"])), pin(2)
            commit = modops._update_committer(t.ctx, rows(2), snap, {}, {})
            done = Crash(at).finishes(lambda: [commit(e, arc[e["name"], 2]) for e in rows(2)])
            with mock.patch.object(modops, "owner_gone", return_value=True): quiet(modops.recover_interrupted_go, t.ctx)
            wanted = [e["archive"] for e in modops.load_json(t.ctx.catalogue)["entries"] if quiet(modops.requires_install, t.ctx, e)]
            with self.subTest(at=at): self.assertEqual([], [a for a in wanted if a.endswith("-1.zip")])
            if done: break
        self.assertGreater(at, 30)

if __name__ == "__main__": unittest.main()

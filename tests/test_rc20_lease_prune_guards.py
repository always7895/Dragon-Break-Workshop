"""Offline tests for RC20 in-process desktop lease and pre-prune preservation guards."""
from __future__ import annotations
import hashlib, hmac, json, os, socket, subprocess, sys, tempfile, threading, time, unittest
from contextlib import ExitStack, contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

TOOLS_DIR = Path(__file__).resolve().parents[1] / "tools"
if str(TOOLS_DIR) not in sys.path: sys.path.insert(0, str(TOOLS_DIR))
import modops, modops_shared, modops_stability, modops_synthesis, modops_worldqa
from fixture import FakeMO2

class _LiveLoopbackLease:
    """In-process TCP HMAC responder matching desktop_lease.DesktopLease wire protocol."""
    def __init__(self, root: Path, *, run_id="run-rc20", attempt_id="att-rc20"):
        self.root, self.run_id, self.attempt_id, self._native_process_info = root, run_id, attempt_id, modops_shared._lease_process_info
        native_session, self.start_filetime, self.user, alive = self._native_process_info(os.getpid())
        assert alive, "Current process must be alive"
        self.session_id, self.key = native_session or 1, os.urandom(32).hex()
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(8)
        self.sock.settimeout(0.05)
        self.port, now = self.sock.getsockname()[1], time.time()
        self.state = {"run_id": run_id, "attempt_id": attempt_id, "user": self.user, "session_id": self.session_id, "pid": os.getpid(),
                      "start_filetime": self.start_filetime, "issued_at": now - 1.0, "expires_at": now + 300.0, "ttl_seconds": 301.0, "port": self.port, "key": self.key}
        self.state_path, self.fence_path = root / "lease-state.json", root / "lease-fence.json"
        self.write_state(self.state, self.state)
        self._stop, self._revoked, self.bad_mac = threading.Event(), threading.Event(), False
        self._thread = threading.Thread(target=self._serve, daemon=True)

    def write_state(self, state: dict, fence: dict) -> None:
        self.state = state
        for p, d in ((self.state_path, state), (self.fence_path, fence)): p.write_text(json.dumps(d), encoding="utf-8")

    env = lambda self: {"DBW_LEASE_STATE_PATH": str(self.state_path), "DBW_LEASE_RUN_ID": self.run_id, "DBW_LEASE_ATTEMPT_ID": self.attempt_id,
                        "DBW_LEASE_SESSION_ID": str(self.session_id), "DBW_LEASE_FENCE_PATH": str(self.fence_path),
                        "DBW_LEASE_HOLDER_PID": str(os.getpid()), "DBW_LEASE_START_FILETIME": str(self.start_filetime)}
    revoke = lambda self: self._revoked.set()

    def _serve(self) -> None:
        while not self._stop.is_set():
            try: conn, _ = self.sock.accept()
            except TimeoutError: continue
            except OSError: break
            with conn:
                if self._revoked.is_set(): continue
                try:
                    data = bytearray()
                    while len(data) < 64:
                        chunk = conn.recv(64 - len(data))
                        if not chunk: break
                        data.extend(chunk)
                    if len(data) != 64: continue
                    if self.bad_mac: conn.sendall(b"0" * 64)
                    else:
                        enc = json.dumps([bytes(data).decode("ascii"), {k: v for k, v in self.state.items() if k != "key"}], sort_keys=True, separators=(",", ":")).encode("ascii")
                        conn.sendall(hmac.new(bytes.fromhex(self.key), enc, hashlib.sha256).hexdigest().encode("ascii"))
                except OSError: continue

    def _process_info(self, pid):
        session, created, user, alive = self._native_process_info(pid)
        return (self.session_id if session == 0 and pid == os.getpid() else session), created, user, alive

    def __enter__(self):
        self._overrides = ExitStack()
        self._overrides.enter_context(mock.patch.object(modops_shared, "_desktop_fence_path", return_value=self.fence_path))
        self._overrides.enter_context(mock.patch.object(modops_shared, "_lease_process_info", side_effect=self._process_info))
        self._thread.start()
        return self

    def __exit__(self, *_):
        self._stop.set()
        try: self.sock.close()
        except OSError: pass
        self._thread.join(2.0)
        self._overrides.close()

_clear_dbw_env = lambda: {k: v for k, v in os.environ.items() if not k.startswith("DBW_")}

def _patch_many(stack, pairs):
    for mod, attr, kw in pairs: stack.enter_context(mock.patch.object(mod, attr, **kw) if isinstance(kw, dict) else mock.patch.object(mod, attr, kw))

class LeaseGuardTests(unittest.TestCase):
    @unittest.skipUnless(os.name == "nt", "Windows account folders")
    def test_rehearsal_profile_redirection_preserves_the_physical_session_fence(self):
        code = "import json, sys; sys.path.insert(0, sys.argv[1]); from modops_shared import _desktop_fence_path; print(json.dumps(str(_desktop_fence_path(1))))"
        fence = lambda env: Path(json.loads(subprocess.check_output([sys.executable, "-B", "-I", "-c", code, str(TOOLS_DIR)], env=env, encoding="utf-8", timeout=10)))
        original = fence(os.environ)
        with tempfile.TemporaryDirectory() as directory:
            local = Path(directory) / "sandbox-user" / "AppData" / "Local"
            local.mkdir(parents=True)
            redirected = {**os.environ, "USERPROFILE": str(local.parents[1]), "LOCALAPPDATA": str(local), "APPDATA": str(local.parent / "Roaming")}
            self.assertTrue(fence(redirected) == original and original.parents[2] != local)

    def test_inert_partial_and_blank_lease_env(self):
        with mock.patch.dict(os.environ, _clear_dbw_env(), clear=True): self.assertIsNone(modops_shared.require_desktop_lease("noop"))
        for key, val, pat in (("partial", "only-one", "DESKTOP_LEASE_LOST:partial"), ("blank", " ", "incomplete")):
            with self.subTest(key=key), mock.patch.dict(os.environ, _clear_dbw_env() | {"DBW_LEASE_RUN_ID": val}, clear=True), self.assertRaisesRegex(modops_shared.DesktopLeaseError, pat):
                modops_shared.require_desktop_lease(key)

    def test_live_loopback_lease_and_revocation_failures(self):
        with tempfile.TemporaryDirectory() as tmp, _LiveLoopbackLease(Path(tmp)) as lease, mock.patch.dict(os.environ, _clear_dbw_env() | lease.env(), clear=True):
            self.assertEqual(modops_shared.require_desktop_lease("live_ok")["run_id"], "run-rc20")
            with mock.patch.dict(os.environ, {"DBW_LEASE_SESSION_ID": "0"}), self.assertRaisesRegex(modops_shared.DesktopLeaseError, "Invalid DBW_LEASE_SESSION_ID"): modops_shared.require_desktop_lease("service_session_refused")
            lease.bad_mac = True
            with self.assertRaises(modops_shared.DesktopLeaseError): modops_shared.require_desktop_lease("bad_mac")
            lease.bad_mac = False
            lease.fence_path.write_text(json.dumps(dict(lease.state, attempt_id="other")), encoding="utf-8")
            with self.assertRaises(modops_shared.DesktopLeaseError): modops_shared.require_desktop_lease("fence_mismatch")
            lease.fence_path.write_text(json.dumps(lease.state), encoding="utf-8")
            false_fence = Path(tmp) / "other-fence.json"
            false_fence.write_bytes(lease.fence_path.read_bytes())
            for env_over, ctx_name, pat in (({"DBW_LEASE_FENCE_PATH": str(false_fence)}, "foreign_fence", "authoritative session fence"), ({"DBW_LEASE_START_FILETIME": "1"}, "wrong_generation", "env identity mismatch")):
                with mock.patch.dict(os.environ, env_over), self.assertRaisesRegex(modops_shared.DesktopLeaseError, pat): modops_shared.require_desktop_lease(ctx_name)
            good = dict(lease.state)
            expired = dict(good, issued_at=good["issued_at"] - 1000.0)
            expired["expires_at"] = expired["issued_at"] + expired["ttl_seconds"]
            lease.write_state(expired, expired)
            with self.assertRaisesRegex(modops_shared.DesktopLeaseError, "stale, future-dated or expired"): modops_shared.require_desktop_lease("expired")
            lease.write_state(good, good)
            modops_shared.require_desktop_lease("still_live")
            lease.revoke()
            with self.assertRaises(modops_shared.DesktopLeaseError) as failure: modops_shared.require_desktop_lease("revoked")
            self.assertNotIn("expired", str(failure.exception))

    def test_isolated_lease_uses_the_authenticated_desktop_and_active_session(self):
        desktop, wrong = "DBWPrivate-" + "a" * 32, "DBWPrivate-" + "b" * 32
        with tempfile.TemporaryDirectory() as tmp, _LiveLoopbackLease(Path(tmp)) as lease:
            env, state = _clear_dbw_env() | lease.env(), dict(lease.state, input_desktop=desktop)
            lease.write_state(state, state)
            for names, connected, override, refusal in ((("WinSta0", desktop, desktop), True, None, None), (("WinSta0", desktop, "Default"), True, None, "no longer active"),
                                                      (("WinSta0", "Default", desktop), True, None, "no longer active"), (("OtherStation", desktop, desktop), True, None, "no longer active"),
                                                      (("WinSta0", wrong, wrong), True, None, "no longer active"), (("WinSta0", wrong, wrong), True, wrong, "no longer active"),
                                                      (("WinSta0", desktop, desktop), False, None, "session is disconnected")):
                sup = env if override is None else env | {"DBW_LEASE_INPUT_DESKTOP": override}
                with self.subTest(names=names, override=override, connected=connected), mock.patch.dict(os.environ, sup, clear=True), mock.patch.object(modops_shared, "_lease_desktop_names", return_value=names), mock.patch.object(modops_shared, "_lease_session_active", return_value=connected):
                    if refusal is None: self.assertEqual(modops_shared.require_desktop_lease("isolated")["input_desktop"], desktop)
                    else:
                        with self.assertRaisesRegex(modops_shared.DesktopLeaseError, refusal): modops_shared.require_desktop_lease("isolated")

class PrePruneBarrierTests(unittest.TestCase):
    def setUp(self):  # these trees prove barrier mechanics on two snapshot victims, not the retention count (INV11 covers that)
        import modops_vfs_engine
        self.enterContext(mock.patch.object(modops_vfs_engine, "KEEP_SNAPSHOTS", 3))
    def _build_prune_tree(self, root: Path):
        mo2 = root / "mo2"
        profile_dir, mods, states, downloads, backup = mo2 / "profiles" / "ModOps-Main", mo2 / "mods", mo2 / "modops" / "states", mo2 / "downloads", root / "backups"
        for d in (profile_dir, mods, states, downloads, backup, mods / "KeepMod", mods / "ExtraMod"): d.mkdir(parents=True, exist_ok=True)
        (states / "keep.json").write_text(json.dumps({"name": "KeepMod"}), encoding="utf-8")
        (states / "extra.json").write_text(json.dumps({"name": "ExtraMod"}), encoding="utf-8")
        (downloads / "extra.zip").write_bytes(b"zipdata")
        (downloads / "extra.zip.meta").write_text("meta", encoding="utf-8")
        for i in range(1, 6):
            for prefix in ("snapshot-", "saves-"):
                d = backup / f"{prefix}2026111{i}T000000Z-a{i}"
                d.mkdir()
                (d / "payload.bin").write_bytes(f"{prefix}-{i}".encode("utf-8"))
                (d / "manifest.json").write_text(json.dumps({"root": d.name, "seq": i}), encoding="utf-8")
        ctx = SimpleNamespace(mo2=mo2, profile_dir=profile_dir, downloads=downloads, backup=backup, catalogue=root / "catalogue.json", download_cache=None, tools=root / "tools", game=root / "game", ini=root / "ini")
        entries = [{"name": "KeepMod", "kind": "github"}]
        ctx.catalogue.write_text(json.dumps({"entries": entries}), encoding="utf-8")
        (profile_dir / "modops-size.json").write_text(json.dumps({"schema": "modops.size.v1", "size": 1000}), encoding="utf-8")
        return ctx, entries

    def _barrier_script(self, path: Path, body: str) -> str:
        path.write_text(body, encoding="utf-8", newline="\n")
        return hashlib.sha256(path.read_bytes()).hexdigest()

    def _assert_nothing_deleted(self, ctx):
        self.assertTrue((ctx.mo2 / "mods" / "ExtraMod").is_dir() and (ctx.mo2 / "modops" / "states" / "extra.json").is_file()
                        and (ctx.downloads / "extra.zip").is_file() and (ctx.downloads / "extra.zip.meta").is_file()
                        and len([p for p in ctx.backup.iterdir() if p.name.startswith("snapshot-")]) == 5 and len([p for p in ctx.backup.iterdir() if p.name.startswith("saves-")]) == 5)

    def test_managed_backup_completion_and_preserved_prune(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            ctx, _ = self._build_prune_tree(root)
            ctx.profile = ctx.profile_dir.name
            with _LiveLoopbackLease(root) as lease:
                env = _clear_dbw_env() | lease.env()
                with mock.patch.dict(os.environ, env, clear=True): targets = (modops.snapshot(ctx), modops.backup_saves(ctx))
            self.assertEqual(set(ctx._backup_completions), {t.name for t in targets})
            for t in targets: self.assertEqual(ctx._backup_completions[t.name], {**modops_shared.backup_completion_identity(t), "run_id": env["DBW_LEASE_RUN_ID"], "attempt_id": env["DBW_LEASE_ATTEMPT_ID"], "product_sha256": modops_shared.hash_file(Path(modops.__file__))})
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ctx, entries = self._build_prune_tree(root)
            preserved = root / "preserved"
            preserved.mkdir()
            script = root / "barrier_ok.py"
            sha = self._barrier_script(script,
                "import hashlib, json, os, sys\nfrom pathlib import Path\nreq = json.loads(Path(sys.argv[1]).read_text(encoding='utf-8'))\n"
                "assert len(req['direct_backups']) == 10 and sorted(req['victims']['backups']) == ['snapshot-20261111T000000Z-a1', 'snapshot-20261112T000000Z-a2']\n"
                f"dest, src_root = Path(sys.argv[1]).parent.parent / {str(preserved)!r}, Path(req['backup_root'])\n"
                "for name in req['direct_backups']:\n    s, t = src_root / name, dest / name\n    t.mkdir(parents=True)\n    for f in s.iterdir():\n        os.link(f, t / f.name)\n"
                "Path(sys.argv[2]).write_text(json.dumps({'status': 'PRESERVED_AND_VERIFIED', 'request_sha256': hashlib.sha256(Path(sys.argv[1]).read_bytes()).hexdigest()}), encoding='utf-8')\n")
            with _LiveLoopbackLease(root) as lease, mock.patch.dict(os.environ, _clear_dbw_env() | lease.env() | {"DBW_PRUNE_BARRIER_SCRIPT": str(script), "DBW_PRUNE_BARRIER_SHA256": sha, "DBW_PRUNE_BARRIER_REQUIRED": "1"}, clear=True):
                report = modops.prune(ctx, entries, archives=True)
            self.assertEqual((["ExtraMod"], ["extra.json"], ["extra.zip"], 2, 10), (report["mods"], report["states"], report["archives"], len(report["backups"]), len(list(preserved.iterdir()))))
            for name in report["backups"]: self.assertTrue(not (ctx.backup / name).exists() and (preserved / name / "payload.bin").is_file())

    def test_barrier_failure_and_drift_leave_zero_deletions(self):
        hdr = "import hashlib, json, sys\nfrom pathlib import Path\nreq = json.loads(Path(sys.argv[1]).read_text(encoding='utf-8'))\n"
        ftr = "Path(sys.argv[2]).write_text(json.dumps({'status': 'PRESERVED_AND_VERIFIED', 'request_sha256': hashlib.sha256(Path(sys.argv[1]).read_bytes()).hexdigest()}), encoding='utf-8')\n"
        for kind in ("fail_exit", "mutate_backup", "revoke_lease", "wrong_sha", "missing_script", "changed_state", "replaced_archive", "changed_catalogue", "nested_victim_changed"):
            with self.subTest(kind=kind), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                ctx, entries = self._build_prune_tree(root)
                if kind == "nested_victim_changed":
                    (ctx.mo2 / "mods" / "ExtraMod" / "nested").mkdir()
                    (ctx.mo2 / "mods" / "ExtraMod" / "nested" / "owner.txt").write_bytes(b"original")
                if kind == "changed_catalogue": ctx.catalogue.write_text(json.dumps({"entries": entries + [{"name": "ExtraMod", "kind": "nexus", "enabled": 0}]}), encoding="utf-8")
                with _LiveLoopbackLease(root) as lease:
                    script, env = root / f"barrier_{kind}.py", {"DBW_PRUNE_BARRIER_REQUIRED": "1"}
                    mutations = {
                        "mutate_backup": "(Path(req['backup_root']) / 'snapshot-20261111T000000Z-a1' / 'manifest.json').write_bytes(b'{}')\n",
                        "changed_state": "Path(req['prune_context']['states_dir'], 'extra.json').write_text(json.dumps({'name': 'KeepMod'}), encoding='utf-8')\n",
                        "replaced_archive": "a = Path(req['prune_context']['downloads_dir']) / 'extra.zip'\na.rename(a.with_suffix('.old'))\na.write_bytes(b'new zip')\n",
                        "nested_victim_changed": "import os\nt = Path(req['prune_context']['mods_dir']) / 'ExtraMod/nested/owner.txt'\ns = t.stat()\nt.write_bytes(b'revised!')\nos.utime(t, ns=(s.st_atime_ns, s.st_mtime_ns))\n",
                        "changed_catalogue": f"import os\nc = Path({str(ctx.catalogue)!r})\ns = c.stat()\nr = c.read_bytes()\nch = r.replace(b'\"enabled\": 0', b'\"enabled\": 1')\nassert ch != r and len(ch) == len(r)\nc.write_bytes(ch)\nos.utime(c, ns=(s.st_atime_ns, s.st_mtime_ns))\n",
                        "revoke_lease": "import os\nPath(os.environ['DBW_LEASE_FENCE_PATH']).write_text('{\"revoked\":true}', encoding='utf-8')\n",
                    }
                    if kind == "fail_exit": env |= {"DBW_PRUNE_BARRIER_SCRIPT": str(script), "DBW_PRUNE_BARRIER_SHA256": self._barrier_script(script, "import sys\nprint('blocked', file=sys.stderr)\nsys.exit(1)\n")}
                    elif kind in mutations: env |= {"DBW_PRUNE_BARRIER_SCRIPT": str(script), "DBW_PRUNE_BARRIER_SHA256": self._barrier_script(script, hdr + mutations[kind] + ftr)}
                    elif kind == "wrong_sha":
                        self._barrier_script(script, "import sys\nsys.exit(0)\n")
                        env |= {"DBW_PRUNE_BARRIER_SCRIPT": str(script), "DBW_PRUNE_BARRIER_SHA256": "0" * 64}
                    with mock.patch.dict(os.environ, _clear_dbw_env() | lease.env() | env, clear=True), self.assertRaises((RuntimeError, modops_shared.DesktopLeaseError)): modops.prune(ctx, entries, archives=True)
                    self._assert_nothing_deleted(ctx)

    def test_pinned_victim_handshake_and_replacement_guards(self):
        with tempfile.TemporaryDirectory() as tmp:
            ctx, entries = self._build_prune_tree(Path(tmp))
            victim, pin, revoked = ctx.mo2 / "mods" / "ExtraMod", modops._pinned_prune_targets, False
            @contextmanager
            def pin_and_revoke(path, expected):
                nonlocal revoked
                with pin(path, expected) as targets:
                    if path == victim: revoked = True
                    yield targets
            with mock.patch.object(modops, "_pinned_prune_targets", side_effect=pin_and_revoke), mock.patch.object(modops, "require_desktop_lease", side_effect=lambda w: (_ for _ in ()).throw(modops_shared.DesktopLeaseError(f"{w}: revoked")) if revoked else {}), mock.patch.object(modops, "run_pre_prune_barrier", return_value={}), mock.patch.object(modops, "pre_prune_barrier_script", return_value=b"test"), self.assertRaisesRegex(modops_shared.DesktopLeaseError, "prune_pinned_delete: revoked"):
                modops.prune(ctx, entries)
            self._assert_nothing_deleted(ctx)
        for context in ("prune_delete", "prune_pinned_delete"):
            with self.subTest(context=context), tempfile.TemporaryDirectory() as tmp:
                ctx, entries = self._build_prune_tree(Path(tmp))
                victim = ctx.mo2 / "mods" / "ExtraMod"
                with mock.patch.object(modops, "require_desktop_lease", side_effect=lambda w, t=context, v=victim: ((v / "added-during-handshake.txt").write_bytes(b"owner data") if w == t else None, {})[1]), mock.patch.object(modops, "run_pre_prune_barrier", return_value={}), mock.patch.object(modops, "pre_prune_barrier_script", return_value=b"test"), self.assertRaisesRegex(RuntimeError, "Pinned prune path changed|Unpreserved file"):
                    modops.prune(ctx, entries)
                self._assert_nothing_deleted(ctx)
                self.assertEqual(b"owner data", (victim / "added-during-handshake.txt").read_bytes())
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ctx, entries = self._build_prune_tree(root)
            victim = ctx.mo2 / "mods" / "ExtraMod"
            (victim / "nested").mkdir()
            (victim / "nested" / "owner.txt").write_bytes(b"preserved contents")
            source, preserved, replacement, attempts = victim / "nested" / "fixture.exe", root / "preserved-copy.exe", root / "replacement.txt", []
            source.write_bytes(b"disposable executable-named file")
            os.link(source, preserved)
            os.link(source, victim / "nested" / "another-approved-link.exe")
            source.chmod(0o400)
            replacement.write_bytes(b"owner replacement")
            def req_rep(where):
                if where == "prune_pinned_delete" and not attempts:
                    with self.assertRaises(PermissionError): replacement.replace(victim / "nested" / "owner.txt")
                    attempts.append(where)
                return {}
            with mock.patch.object(modops, "require_desktop_lease", side_effect=req_rep), mock.patch.object(modops, "run_pre_prune_barrier", return_value={}), mock.patch.object(modops, "pre_prune_barrier_script", return_value=b"test"): report = modops.prune(ctx, entries)
            self.assertTrue((attempts, report["mods"], replacement.read_bytes(), preserved.read_bytes(), victim.exists()) == (["prune_pinned_delete"], ["ExtraMod"], b"owner replacement", b"disposable executable-named file", False) and (preserved.stat().st_file_attributes & 1))

    def test_preserved_prune_controls_and_crt_slots_and_partial_barrier(self):
        for name in ("catalogue.json", "modops-size.json"):
            with self.subTest(name=name), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                ctx, entries = self._build_prune_tree(root)
                (ctx.catalogue if name == "catalogue.json" else ctx.profile_dir / name).unlink()
                with mock.patch.object(modops, "pre_prune_barrier_script", return_value=root / "barrier.py"), mock.patch.object(modops, "run_pre_prune_barrier") as barrier, mock.patch.dict(os.environ, _clear_dbw_env(), clear=True), self.assertRaisesRegex(RuntimeError, "Cannot pin missing preserved-prune control"): modops.prune(ctx, entries)
                barrier.assert_not_called()
                self._assert_nothing_deleted(ctx)
        with tempfile.TemporaryDirectory() as tmp:
            ctx, entries = self._build_prune_tree(Path(tmp))
            victim = ctx.mo2 / "mods" / "ExtraMod"
            for n in range(550): (victim / f"{n}.txt").write_bytes(b"disposable payload")
            with mock.patch.object(modops, "require_desktop_lease", return_value={}), mock.patch.object(modops, "run_pre_prune_barrier", return_value={}), mock.patch.object(modops, "pre_prune_barrier_script", return_value=b"test"):
                self.assertEqual(["ExtraMod"], modops.prune(ctx, entries)["mods"])
            self.assertFalse(victim.exists())
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ctx, entries = self._build_prune_tree(root)
            script = root / "barrier.py"
            sha = self._barrier_script(script, "raise AssertionError('must not run')")
            keys = {"DBW_PRUNE_BARRIER_REQUIRED": "1", "DBW_PRUNE_BARRIER_SCRIPT": str(script), "DBW_PRUNE_BARRIER_SHA256": sha}
            for values in ([{k: v for k, v in keys.items() if k != m} for m in keys] + [dict(keys, DBW_PRUNE_BARRIER_REQUIRED="0"), {"DBW_PRUNE_BARRIER_SCRIPT": " "}]):
                with self.subTest(keys=sorted(values)), mock.patch.dict(os.environ, _clear_dbw_env() | values, clear=True), mock.patch.object(modops, "run_pre_prune_barrier") as run:
                    with self.assertRaisesRegex(RuntimeError, "invalid DBW_PRUNE_BARRIER"): modops.prune(ctx, entries)
                    run.assert_not_called()
                    self._assert_nothing_deleted(ctx)
        with tempfile.TemporaryDirectory() as tmp:
            ctx, entries = self._build_prune_tree(Path(tmp))
            with mock.patch.dict(os.environ, _clear_dbw_env(), clear=True), mock.patch.object(modops, "direct_backup_manifests", side_effect=PermissionError) as manifests:
                self.assertEqual(2, len(modops.prune(ctx, entries)["backups"]))
                manifests.assert_not_called()

    @unittest.skipUnless(os.name == "nt", "Windows junction")
    def test_preserved_prune_refuses_control_through_junction(self):
        import _winapi
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ctx, entries = self._build_prune_tree(root)
            pj = root / "profile-junction"
            _winapi.CreateJunction(str(ctx.profile_dir), str(pj))
            ctx.profile_dir = pj
            with mock.patch.object(modops, "pre_prune_barrier_script", return_value=root / "barrier.py"), mock.patch.object(modops, "run_pre_prune_barrier"), mock.patch.object(modops, "require_desktop_lease") as lease, mock.patch.dict(os.environ, _clear_dbw_env(), clear=True), self.assertRaisesRegex(RuntimeError, "Invalid prune control directory"):
                modops.prune(ctx, entries)
            self.assertNotIn(mock.call("prune_disposition"), lease.call_args_list)
            self._assert_nothing_deleted(ctx)

    def test_revocation_during_pinned_control_hash_refuses_deletion(self):
        with tempfile.TemporaryDirectory() as tmp:
            ctx, entries = self._build_prune_tree(Path(tmp))
            ctx.catalogue.write_text('{"entries":[]}', encoding="utf-8")
            pin, identity, controls_pinned, revoked = modops._pin_prune_controls, modops._prune_optional_identity, False, False
            @contextmanager
            def pin_controls(inputs):
                nonlocal controls_pinned
                with pin(inputs):
                    controls_pinned = True
                    yield
            def hash_control(path):
                nonlocal revoked
                value = identity(path)
                if controls_pinned and path == ctx.catalogue:
                    with self.assertRaises(PermissionError): path.write_text("owner edit", encoding="utf-8")
                    revoked = True
                return value
            with mock.patch.object(modops, "_pin_prune_controls", side_effect=pin_controls), mock.patch.object(modops, "_prune_optional_identity", side_effect=hash_control), mock.patch.object(modops, "require_desktop_lease", side_effect=lambda w: (_ for _ in ()).throw(modops_shared.DesktopLeaseError(f"{w}: revoked")) if revoked else {}), mock.patch.object(modops, "run_pre_prune_barrier", return_value={}), mock.patch.object(modops, "pre_prune_barrier_script", return_value=b"test"), self.assertRaisesRegex(modops_shared.DesktopLeaseError, "prune_pinned_delete: revoked"):
                modops.prune(ctx, entries)
            self._assert_nothing_deleted(ctx)
            self.assertEqual('{"entries":[]}', ctx.catalogue.read_text(encoding="utf-8"))

class LaunchInputAndFocusLeaseTests(unittest.TestCase):
    _revoked_env = lambda self: _clear_dbw_env() | {"DBW_LEASE_RUN_ID": "revoked"}
    def _ctx(self, root: Path):
        ctx = SimpleNamespace(mo2=root / "mo2", profile="ModOps-Main", profile_dir=root / "profile", ini=root / "ini", backup=root / "backup", game=root / "game", downloads=root / "downloads", catalogue=root / "cat.json", download_cache=None, _last_game_launch={})
        for d in (ctx.mo2, ctx.profile_dir, ctx.ini, ctx.backup, ctx.game, ctx.downloads): d.mkdir(parents=True, exist_ok=True)
        return ctx

    def test_launch_and_input_lease_refusals(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ctx = self._ctx(root)
            with mock.patch.dict(os.environ, self._revoked_env(), clear=True):
                with mock.patch.object(modops, "game_save_backup"), mock.patch.object(modops, "game_launch_claim") as claim, mock.patch.object(modops_worldqa, "restore_stale_overrides"), mock.patch.object(modops_worldqa, "prepare_plain_launch_qa", return_value={}), mock.patch.object(modops_stability, "skyrim_pids", return_value=set()), mock.patch.object(modops, "skyrim_running", return_value=False), mock.patch("subprocess.Popen") as popen:
                    with self.assertRaises(modops_shared.DesktopLeaseError): modops.launch(ctx)
                    self.assertFalse(claim.called or popen.called)
                with mock.patch.object(modops, "game_launch_claim") as claim2, mock.patch.object(modops_stability, "skyrim_pids", side_effect=[set(), set(), {98}]), mock.patch.object(modops_stability, "stop_owned_skyrim") as stop, mock.patch.object(modops_worldqa, "await_go_skyrim_close") as close, mock.patch.object(modops_stability, "latest_crash", return_value=None), mock.patch("subprocess.Popen") as popen2:
                    ctx._go_launch_budget = mock.Mock()
                    self.assertEqual("DESKTOP_LEASE_LOST", modops_stability.live_soak_probe(ctx)["reason"])
                    with self.assertRaises(modops_shared.DesktopLeaseError): modops_stability._grass_run(ctx, root / "grass.exe", [], 10, root)
                    res = modops_worldqa._base_result()
                    modops_worldqa._run(ctx, modops_stability, res, walk_seconds=1, idle_seconds=1, screenshots=False, run_dir=root)
                    self.assertTrue(res["reason"] == "DESKTOP_LEASE_LOST" and not any(m.called for m in (claim2, popen2, stop, close)))
        sender = modops_worldqa.InputSender(99, foreground_pid=lambda: 99, send_scan=mock.Mock(), send_button=mock.Mock(), send_mouse=mock.Mock())
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, self._revoked_env(), clear=True):
            client = modops_worldqa.NativeQAControl(SimpleNamespace(ini=Path(tmp)), pid=99)
            for attempt in (lambda: sender.key("W"), lambda: sender.mouse(5, 0), lambda: sender.button("left")):
                with self.assertRaises(modops_shared.DesktopLeaseError): attempt()
            self.assertFalse(any(m.called for m in (sender._send_scan, sender._send_mouse, sender._send_button)))
            with mock.patch.object(modops_worldqa, "atomic_replace_bytes") as arb, self.assertRaises(modops_shared.DesktopLeaseError): client.request("state")
            arb.assert_not_called()
        front, sent = [99], []
        s2 = modops_worldqa.InputSender(99, foreground_pid=lambda: front[0], sleep=lambda _: None, send_scan=lambda code, up: sent.append((code, up)))
        with mock.patch.object(modops_worldqa, "require_desktop_lease", side_effect=lambda _: front.__setitem__(0, 98)), self.assertRaises(modops_worldqa.ForegroundLost): s2.key("W")
        self.assertEqual([], sent)
        front[0] = 99
        with mock.patch.object(modops_worldqa, "require_desktop_lease", side_effect=[{}, modops_shared.DesktopLeaseError("lost")]), self.assertRaises(modops_shared.DesktopLeaseError): s2.chord(["W", "A"], 100)
        self.assertEqual([(modops_worldqa.SCAN["W"], False), (modops_worldqa.SCAN["W"], True)], sent)

    def test_loot_synthesis_stall_and_focus_recovery_lease_refusals(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "modops").mkdir()
            ctx, runner = SimpleNamespace(mo2=root, profile_dir=root, profile="Smoke", game=root, tools=root / "tools"), mock.Mock()
            with mock.patch.dict(os.environ, self._revoked_env(), clear=True):
                with mock.patch.object(modops_stability, "ensure_loot_data", return_value=root), self.assertRaisesRegex(modops_shared.DesktopLeaseError, "loot_launch"):
                    modops.go_loot(ctx, lambda c: modops_stability.loot_sort(c, exe=root / "LOOT.exe", runner=runner, order_digest=lambda p: ""))
                runner.assert_not_called()
                with mock.patch.object(modops_synthesis.subprocess, "Popen") as launch, self.assertRaisesRegex(modops_shared.DesktopLeaseError, "synthesis_mo2_launch"):
                    modops_synthesis._execute(ctx, root / "Synthesis.exe", [], {}, 1, root / "test.log")
                launch.assert_not_called()
        fake_user32 = mock.Mock(GetForegroundWindow=mock.Mock(return_value=199), GetWindowThreadProcessId=mock.Mock(side_effect=lambda hwnd, out: setattr(out._obj, "value", 99) or 1))
        with mock.patch("ctypes.WinDLL", return_value=fake_user32), mock.patch.object(modops_stability, "require_desktop_lease", side_effect=[{}, modops_shared.DesktopLeaseError("revoked")]), mock.patch("time.sleep"):
            self.assertEqual((False, "desktop_lease_lost"), modops_stability._send_thread_dump_hotkey(99))
        self.assertEqual([mock.call(0x11, 0, 0, 0), mock.call(0x11, 0, 2, 0)], fake_user32.keybd_event.call_args_list)
        with tempfile.TemporaryDirectory() as tmp:
            ctx, owned = SimpleNamespace(ini=Path(tmp), backup=Path(tmp), mo2=Path(tmp)), mock.Mock()
            owned.diagnostic_identity.side_effect = lambda pids: (303, 1000) if pids == {303} else (_ for _ in ()).throw(modops_stability.SkyrimOwnershipError("foreign process"))
            with ExitStack() as stack:
                lease, pids, dump, hotkey = (stack.enter_context(mock.patch.object(modops_stability, n)) for n in ("require_desktop_lease", "skyrim_pids", "_write_minidump", "_send_thread_dump_hotkey"))
                _patch_many(stack, [(modops_stability, attr, {"return_value": val}) for attr, val in (("_process_cpu_seconds", 1), ("_skyrim_hwnd", 44), ("_foreground_hwnd", 44), ("_window_pid", 303))])
                stack.enter_context(mock.patch("time.sleep"))
                pids.side_effect = [{303}, {101, 303}]
                with self.assertRaisesRegex(modops_stability.SkyrimOwnershipError, "foreign process"): modops_stability._stall_evidence(ctx, 0, owned=owned)
                self.assertFalse(dump.called or hotkey.called)
                pids.side_effect, pids.return_value, hotkey.return_value = None, {303}, (False, "desktop_lease_lost")
                with self.assertRaisesRegex(modops_shared.DesktopLeaseError, "during stall diagnostics"): modops_stability._stall_evidence(ctx, 0, owned=owned)
                hotkey.assert_called_once_with(303)
                dump.assert_not_called()
                hotkey.reset_mock()
                lease.side_effect = [{}, modops_shared.DesktopLeaseError("revoked during CPU sample")]
                with self.assertRaisesRegex(modops_shared.DesktopLeaseError, "revoked during CPU sample"): modops_stability._stall_evidence(ctx, 0, owned=owned)
                self.assertFalse(hotkey.called or dump.called)
        st = mock.Mock()
        st.skyrim_pids.return_value = {99}
        with mock.patch.object(modops, "game_pid_observed"): r = modops_worldqa.await_go_skyrim_close(SimpleNamespace(), st, set(), launched_pid=98, timeout_s=0, managed=True)
        self.assertTrue((False, [99]) == (r["game_closed"], r["remaining_pids"]) and not st.stop_owned_skyrim.called)
        u32 = SimpleNamespace(ShowWindow=mock.Mock(), SetForegroundWindow=mock.Mock(), keybd_event=mock.Mock(), GetForegroundWindow=mock.Mock(return_value=123), GetWindowThreadProcessId=mock.Mock(side_effect=lambda h, out: setattr(out._obj, "value", 99) or 1))
        with mock.patch.dict(os.environ, self._revoked_env(), clear=True):
            with ExitStack() as stack:
                _patch_many(stack, [(modops_stability, k, {"return_value": v}) for k, v in (("_skyrim_hwnd", 123), ("_window_pid", 99), ("_foreground_hwnd", 456), ("_last_input_tick", 10))])
                stack.enter_context(mock.patch("ctypes.WinDLL", return_value=u32))
                self.assertTrue(modops_stability._foreground_skyrim(99, allow_alt=True) == (False, "desktop_lease_lost") and not any(m.called for m in (u32.ShowWindow, u32.SetForegroundWindow, u32.keybd_event)))
            rec = modops_stability.FocusRecovery(99, main_hwnd=lambda p: 123, foreground=lambda: {"hwnd": 456, "pid": 88, "title": "other"}, last_input=lambda: 10, tick_ms=lambda: 100,
                                                activate=mock.Mock(side_effect=AssertionError("activate must not run")), alive=lambda p: True, clock=lambda: 1.0, sleep=lambda s: None)
            self.assertFalse(rec.wait(check=lambda: True)["back"])
            fake_rec = SimpleNamespace(is_front=mock.Mock(return_value=False), events=[], wait=mock.Mock())
            guardian = modops_stability.PlayFocusGuardian(99, recovery=fake_rec, pids=lambda: {99}, poll_s=0.01)
            guardian.run()
            self.assertTrue(guardian._status == "STOPPED_LEASE_LOST" and not fake_rec.wait.called)
            with mock.patch("ctypes.WinDLL", return_value=u32):
                self.assertTrue(modops_stability._send_thread_dump_hotkey(99) == (False, "desktop_lease_lost") and not u32.keybd_event.called)

    def test_worldqa_finally_cleans_up_when_native_restore_hits_lease_loss(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ctx, res, fake_mo2, fake_native = self._ctx(root), modops_worldqa._base_result(), mock.Mock(), mock.Mock()
            fake_mo2.poll.return_value, fake_native.receipts, fake_native.cleanup.return_value = None, [], []
            fake_native.restore.side_effect = modops_shared.DesktopLeaseError("DESKTOP_LEASE_LOST:restore")
            pids_seq, fake_watch = iter([set(), {99}, {99}, {99}, {99}, {99}, {99}, {99}]), SimpleNamespace(done=True, poll=mock.Mock(return_value=True), evidence=mock.Mock(return_value={}))
            with ExitStack() as stack:
                stop_game = stack.enter_context(mock.patch.object(modops_stability, "stop_owned_skyrim"))
                _patch_many(stack, (
                    (modops_stability, "skyrim_pids", {"side_effect": lambda: next(pids_seq, {99})}), (modops, "skyrim_running", {"return_value": True}), (modops, "game_launch_claim", {}), (modops, "game_pid_observed", {}),
                    (modops_stability, "latest_crash", {"return_value": None}), (modops_stability, "skyrim_dll_dialog", {"return_value": None}), (modops_stability, "_data_loaded", {"return_value": True}),
                    (modops_stability, "MENU_SETTLE", 0), (modops_worldqa, "WORLD_SETTLE", 0), (modops_worldqa, "SignalWatch", {"return_value": fake_watch}), (modops_worldqa, "coc_plugin_evidence", {"return_value": {"loaded": True, "line": "ok"}}),
                    (modops_worldqa, "skylink_enabled", {"return_value": False}), (modops_worldqa, "capture_window", {"return_value": {"path": str(root / "shot.png")}}), (modops_worldqa, "NativeQAControl", {"return_value": fake_native}),
                    (modops_worldqa, "protect_qa_player", {"side_effect": modops_shared.DesktopLeaseError("DESKTOP_LEASE_LOST:prepare")}), (modops_worldqa, "await_go_skyrim_close", {"return_value": {"game_closed": True, "polls": 1, "wait_seconds": 0.0, "late_game_pids": []}}),
                ))
                for p in (mock.patch("modops_ime.GameImeGuard", return_value=mock.Mock(last={"status": "IME_CLOSED"})), mock.patch("subprocess.Popen", return_value=fake_mo2), mock.patch("time.sleep", return_value=None)): stack.enter_context(p)
                modops_worldqa._run(ctx, modops_stability, res, walk_seconds=1, idle_seconds=1, screenshots=False, run_dir=root)
            self.assertTrue((res["reason"], res["qa_player_restore"]["status"]) == ("DESKTOP_LEASE_LOST", "UNVERIFIED") and stop_game.called and fake_native.cleanup.called and fake_mo2.terminate.called)

class ManagedSkyrimProcessTests(unittest.TestCase):
    def _run_lineage(self, lifetimes, game_dir, has_image):
        live, kernel = {10: 1, 20: 10}, mock.Mock()
        kernel.OpenProcess.side_effect = lambda access, _, pid: pid * 10 + (access & 1) if pid in live else None
        kernel.WaitForSingleObject.side_effect = lambda h, _: 0 if h == 200 and 20 not in live else 0x102
        with mock.patch.object(modops_stability, "_windows_process_api", return_value=kernel), mock.patch.object(modops_stability.threading, "Thread"), mock.patch.object(modops_stability, "_windows_process_parents", side_effect=lambda: dict(live)), mock.patch.object(modops_stability, "_process_lifetime", side_effect=lambda _, h: lifetimes[h]), mock.patch.object(modops_stability, "_process_image_path") as img:
            game = modops_stability.ManagedSkyrimProcess(SimpleNamespace(pid=10, _handle=100), game_dir)
            try:
                game._capture_lineage()
                if has_image: self.assertEqual({20: 200}, game._descendants)
                live.pop(20)
                live[30], lifetimes[200] = 20, (2, 4)
                if has_image:
                    img.return_value = game_dir.with_name("other") / "SkyrimSE.exe"
                    game.observe({30})
                    self.assertIsNone(game.pid)
                    img.return_value = (game_dir / "SkyrimSE.exe").resolve()
                    game.observe({30})
                    self.assertEqual((30, {"pid": 30, "start_filetime": 3}, True), (game.pid, game.launch_identities()["game"], game._watch_stop.is_set()))
                else:
                    game.observe({30})
                    self.assertTrue(game.pid is None and mock.call(0x101001, False, 30) not in kernel.OpenProcess.call_args_list)
            finally: game.close()
        return kernel

    def test_lineage_ownership_and_exited_parent_rejection(self):
        k1 = self._run_lineage({100: (1, 1), 200: (2, 0), 300: (3, 0), 301: (3, 0)}, Path.cwd() / "game", True)
        self.assertCountEqual(k1.CloseHandle.call_args_list, [mock.call(200), mock.call(300), mock.call(301), mock.call(301)])
        k2 = self._run_lineage({100: (1, 0), 200: (2, 0), 300: (5, 0)}, Path.cwd(), False)
        self.assertCountEqual(k2.CloseHandle.call_args_list, [mock.call(300), mock.call(200)])

class ManagedSessionResultTests(FakeMO2, unittest.TestCase):
    def test_play_lease_loss_receipts_track_pending_boot_and_delivered_game(self):
        for phase in ("waiting_for_pid", "guardian_in_boot", "after_handoff", "guardian_during_detach"):
            with self.subTest(phase=phase): self._check_play_lease_loss(phase)

    def _check_play_lease_loss(self, phase):
        self.ctx._go_report, self.ctx._go_launch_budget = {"mode": "PLAY", "result": None, "ime": {}, "prune": {}}, modops.GameLaunchBudget()
        self.ctx._go_launch_budget.backup = modops.backup_saves(self.ctx)
        guardian = mock.Mock(lease_lost=(phase == "guardian_in_boot"))
        guardian.start.return_value, guardian.evidence.return_value = guardian, {"status": "STOPPED_LEASE_LOST"}
        owned, identities = mock.Mock(pid=99), {"mo2": {"pid": 201, "start_filetime": 1201}, "game": (None if phase == "waiting_for_pid" else {"pid": 99, "start_filetime": 1202})}
        owned.launch_identities.side_effect = lambda: (self.assertFalse(owned.close.called, "capture recovery identity before releasing process handle"), identities)[1]
        ime, frames, t, post_boot, errors = mock.Mock(last={"status": "IME_CLOSED"}), iter((set(), {99}, {99}, {99})), iter(range(0, 800, 31)), False, 0
        def require_lease(where):
            nonlocal post_boot
            if phase == "waiting_for_pid" and where == "modops_wait_for_game": raise modops_shared.DesktopLeaseError("expired after MO2 dispatch")
            if where == "play_observe":
                post_boot = True
                if phase == "after_handoff": guardian.lease_lost = True
            return {}
        def game_pids():
            nonlocal errors
            if phase == "guardian_during_detach" and post_boot:
                errors += 1
                if errors == 5: guardian.lease_lost = True
                raise OSError("synthetic process enumeration failure")
            return next(frames, {99})
        with ExitStack() as stack:
            _patch_many(stack, (
                (modops, "require_desktop_lease", {"side_effect": require_lease}), (modops, "game_save_backup", {}), (modops, "skyrim_running", {"return_value": False}),
                (modops_stability, "skyrim_pids", {"side_effect": game_pids}), (modops_stability, "skyrim_dll_dialog", {"return_value": None}), (modops_stability, "latest_crash", {"return_value": None}),
                (modops_stability, "ManagedSkyrimProcess", {"return_value": owned}), (modops_stability, "PlayFocusGuardian", {"return_value": guardian}),
                (modops_worldqa, "restore_stale_overrides", {}), (modops_worldqa, "prepare_plain_launch_qa", {"return_value": {}}), (time, "monotonic", {"side_effect": lambda: next(t)}), (time, "sleep", {}),
            ))
            popen = stack.enter_context(mock.patch("subprocess.Popen"))
            stack.enter_context(mock.patch("modops_ime.GameImeGuard", return_value=ime))
            code = modops.run_one_game_stage(self.ctx, SimpleNamespace(launch_timeout=180), [])
        report, handed_off = self.ctx._go_report, phase in ("after_handoff", "guardian_during_detach")
        self.assertTrue((1, "PLAY_UNVERIFIED", "DETACHED_LEASE_LOST", {"handoff_delivered": handed_off, "requires_drain": True, **identities}, "PASS" if handed_off else "UNVERIFIED", handed_off) ==
                        (code, report["result"], report["play_supervision"]["status"], report["play_supervision"]["recovery"], report["plain_profile_boot"], ime.ensure.called)
                        and not owned.stop.called and not popen.return_value.terminate.called)

    def test_soak_exited_and_last_good_unchanged_on_lease_loss(self):
        self.ctx.profile_dir.mkdir(exist_ok=True)
        sampled, final, game = False, False, mock.Mock(pid=99)
        def require_lease(where):
            nonlocal final
            if where == "soak_result": final = True
            return {}
        def pids():
            nonlocal sampled
            if not sampled:
                sampled = True
                return set()
            return set() if final else {99}
        game.diagnostic_identity.side_effect = lambda cur: (99, 1202) if cur == {99} else (_ for _ in ()).throw(modops_stability.SkyrimOwnershipError("Fixture game exited"))
        with ExitStack() as stack:
            _patch_many(stack, ((modops_stability, "skyrim_pids", {"side_effect": pids}), (modops_stability, "require_desktop_lease", {"side_effect": require_lease}),
                                (modops_stability, "ManagedSkyrimProcess", {"return_value": game}), (modops_stability, "latest_crash", {"return_value": None}),
                                (modops_stability, "skyrim_dll_dialog", {"return_value": None}), (modops_stability, "_data_loaded", {"return_value": True}),
                                (modops_stability, "MENU_SETTLE", 0), (subprocess, "Popen", {}), (time, "sleep", {})))
            res = modops_stability.live_soak_probe(self.ctx, minutes=0)
        game.diagnostic_identity.assert_called_once_with(set())
        self.assertEqual(("SKYRIM_OWNERSHIP_UNVERIFIED", False), (res["reason"], res.get("verified", False)))
        profile = self.ctx.profile_dir
        modops.write_text(profile / "settings.ini", "LocalSaves=true\n")
        (self.mo2 / "mods" / "TestMod").mkdir()
        modops.write_text(profile / "modlist.txt", "+TestMod\n")
        last_good = profile / "modops-soak-good.json"
        last_good.write_bytes(b'{"enabled_mods":[]}')
        launcher = mock.Mock(return_value={"crashed": False, "process_alive": True, "verified": True})
        with mock.patch.object(modops_stability, "require_desktop_lease", side_effect=modops_shared.DesktopLeaseError("revoked")), mock.patch.object(modops_stability, "triage_missing_crashlog") as triage:
            r2 = modops_stability.soak(self.ctx, minutes=1, launcher=launcher)
        self.assertTrue(("UNRESOLVED", "DESKTOP_LEASE_LOST", r2, b'{"enabled_mods":[]}') == (r2["status"], r2["result"]["reason"], modops.load_json(profile / "modops-soak.json"), last_good.read_bytes()) and launcher.called and not triage.called)

class LauncherBuildSmokeTests(unittest.TestCase):
    def test_launcher_compiles_with_csharp5_and_reports_commit_sha(self):
        build_ps1, sha = TOOLS_DIR / "launcher" / "build.ps1", "86aaca5ca6d69cfab7a0a9fa7b41a0bb331d46ce"
        ps = lambda f, *a, env=None: subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(f), *a], env=env, capture_output=True, text=True, check=False, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            exe = tmp_dir / "DragonBreak.exe"
            build = ps(build_ps1, "-CommitSha", sha, "-OutputFile", str(exe))
            self.assertEqual(build.returncode, 0, msg=build.stderr + "\n" + build.stdout)
            ver = subprocess.run([str(exe), "--version"], capture_output=True, text=True, check=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            self.assertEqual(ver.stdout.strip(), sha)
            queue, ps_script = tmp_dir / "queue", tmp_dir / "check_service.ps1"
            queue.mkdir()
            req = queue / "request"
            req.write_text("probe", encoding="utf-8")
            ps_script.write_text(
                "param([string]$Exe, [string]$Queue, [string]$Repo)\n$ErrorActionPreference = 'Stop'\n$asm = [Reflection.Assembly]::LoadFrom($Exe)\n"
                "$flags = [Reflection.BindingFlags]'Instance,NonPublic,Public'\n$opt = [Activator]::CreateInstance($asm.GetType('DragonBreak.ServiceOptions', $true), $true)\n"
                "$opt.GetType().GetField('Queue', $flags).SetValue($opt, $Queue)\n$opt.GetType().GetField('Worktree', $flags).SetValue($opt, $Repo)\n"
                "$gate = [Activator]::CreateInstance($asm.GetType('DragonBreak.GoGate', $true), $true)\n$rType = $asm.GetType('DragonBreak.VerificationRunner', $true)\n"
                "$runner = $rType.GetConstructors($flags)[0].Invoke(@($opt, $gate, $null))\n$rType.GetMethod('Enable', $flags).Invoke($runner, @())\n"
                "$rType.GetMethod('Poll', $flags).Invoke($runner, @($true))\n"
                "if ($rType.GetProperty('Enabled', $flags).GetValue($runner, $null)) { throw 'Runner stayed Enabled on revoked lease' }\n"
                "if (-not $rType.GetProperty('StoppedByFile', $flags).GetValue($runner, $null)) { throw 'Runner did not set StoppedByFile' }\n"
                "if ($null -ne $asm.GetType('DragonBreak.GoGate', $true).GetProperty('Holder', $flags).GetValue($gate, $null)) { throw 'Gate holder leaked' }\n",
                encoding="utf-8", newline="\n")
            svc = ps(ps_script, "-Exe", str(exe), "-Queue", str(queue), "-Repo", str(TOOLS_DIR.parent), env=_clear_dbw_env() | {"DBW_LEASE_RUN_ID": "revoked"})
            self.assertTrue(svc.returncode == 0 and req.is_file(), msg=svc.stderr + "\n" + svc.stdout)
            log_text = (queue / "runner.log").read_text(encoding="utf-8-sig")
            self.assertTrue("[runner] stopped" in log_text and "[runner] run " not in log_text)

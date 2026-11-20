"""Offline tests for RC20 in-process desktop lease and pre-prune preservation guards."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from contextlib import ExitStack, contextmanager

TOOLS_DIR = Path(__file__).resolve().parents[1] / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import modops
import modops_shared
import modops_stability
import modops_synthesis
import modops_worldqa
from fixture import FakeMO2


class _LiveLoopbackLease:
    """In-process TCP HMAC responder matching desktop_lease.DesktopLease wire protocol."""

    def __init__(self, root: Path, *, run_id="run-rc20", attempt_id="att-rc20"):
        self.root = root
        self.run_id = run_id
        self.attempt_id = attempt_id
        self._native_process_info = modops_shared._lease_process_info
        native_session, self.start_filetime, self.user, alive = self._native_process_info(os.getpid())
        if not alive:
            raise AssertionError("Current process must be alive")
        # The CI service runs in session 0. Model one interactive session for
        # this fixture while retaining actual PID, birth, token and TCP checks.
        self.session_id = native_session or 1
        self.key = os.urandom(32).hex()
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(8)
        self.sock.settimeout(0.05)
        self.port = self.sock.getsockname()[1]
        now = time.time()
        self.state = {
            "run_id": self.run_id,
            "attempt_id": self.attempt_id,
            "user": self.user,
            "session_id": self.session_id,
            "pid": os.getpid(),
            "start_filetime": self.start_filetime,
            "issued_at": now - 1.0,
            "expires_at": now + 300.0,
            "ttl_seconds": 301.0,
            "port": self.port,
            "key": self.key,
        }
        self.state_path = self.root / "lease-state.json"
        self.fence_path = self.root / "lease-fence.json"
        self.write_state(self.state, self.state)
        self._stop = threading.Event()
        self._revoked = threading.Event()
        self.bad_mac = False
        self._thread = threading.Thread(target=self._serve, daemon=True)

    def write_state(self, state: dict, fence: dict) -> None:
        self.state = state
        self.state_path.write_text(json.dumps(state), encoding="utf-8")
        self.fence_path.write_text(json.dumps(fence), encoding="utf-8")

    def env(self) -> dict[str, str]:
        return {
            "DBW_LEASE_STATE_PATH": str(self.state_path),
            "DBW_LEASE_RUN_ID": self.run_id,
            "DBW_LEASE_ATTEMPT_ID": self.attempt_id,
            "DBW_LEASE_SESSION_ID": str(self.session_id),
            "DBW_LEASE_FENCE_PATH": str(self.fence_path),
            "DBW_LEASE_HOLDER_PID": str(os.getpid()),
            "DBW_LEASE_START_FILETIME": str(self.start_filetime),
        }

    def revoke(self) -> None:
        self._revoked.set()

    def _serve(self) -> None:
        while not self._stop.is_set():
            try:
                conn, _ = self.sock.accept()
            except TimeoutError:
                continue
            except OSError:
                break
            with conn:
                if self._revoked.is_set():
                    continue
                try:
                    data = bytearray()
                    while len(data) < 64:
                        chunk = conn.recv(64 - len(data))
                        if not chunk:
                            break
                        data.extend(chunk)
                    if len(data) != 64:
                        continue
                    nonce = bytes(data).decode("ascii")
                    if self.bad_mac:
                        conn.sendall(b"0" * 64)
                        continue
                    body = {k: v for k, v in self.state.items() if k != "key"}
                    encoded = json.dumps([nonce, body], sort_keys=True, separators=(",", ":")).encode("ascii")
                    mac = hmac.new(bytes.fromhex(self.key), encoded, hashlib.sha256).hexdigest().encode("ascii")
                    conn.sendall(mac)
                except OSError:
                    continue

    def _process_info(self, pid):
        session, created, user, alive = self._native_process_info(pid)
        if session == 0 and pid == os.getpid():
            session = self.session_id
        return session, created, user, alive

    def __enter__(self):
        # Keep native PID/listener checks, but isolate the fence from the live
        # coordinator's Local AppData namespace.
        self._overrides = ExitStack()
        self._overrides.enter_context(mock.patch.object(
            modops_shared, "_desktop_fence_path", return_value=self.fence_path))
        self._overrides.enter_context(mock.patch.object(
            modops_shared, "_lease_process_info", side_effect=self._process_info))
        self._thread.start()
        return self

    def __exit__(self, *_):
        self._stop.set()
        try:
            self.sock.close()
        except OSError:
            pass
        self._thread.join(2.0)
        self._overrides.close()


def _clear_dbw_env() -> dict[str, str]:
    return {k: v for k, v in os.environ.items() if not k.startswith("DBW_")}


class LeaseGuardTests(unittest.TestCase):
    @unittest.skipUnless(os.name == "nt", "Windows account folders")
    def test_rehearsal_profile_redirection_preserves_the_physical_session_fence(self):
        code = (
            "import json, sys; sys.path.insert(0, sys.argv[1]); "
            "from modops_shared import _desktop_fence_path; "
            "print(json.dumps(str(_desktop_fence_path(1))))"
        )

        def fence(env):
            output = subprocess.check_output(
                [sys.executable, "-B", "-I", "-c", code, str(TOOLS_DIR)],
                env=env, encoding="utf-8", timeout=10,
            )
            return Path(json.loads(output))

        original = fence(os.environ)
        with tempfile.TemporaryDirectory() as directory:
            profile = Path(directory) / "sandbox-user"
            local = profile / "AppData" / "Local"
            local.mkdir(parents=True)
            redirected = {**os.environ, "USERPROFILE": str(profile), "LOCALAPPDATA": str(local),
                          "APPDATA": str(local.parent / "Roaming")}
            self.assertEqual(fence(redirected), original)
            self.assertNotEqual(original.parents[2], local)

    def test_inert_when_lease_env_unset(self):
        with mock.patch.dict(os.environ, _clear_dbw_env(), clear=True):
            self.assertIsNone(modops_shared.require_desktop_lease("noop"))

    def test_partial_lease_env_fails_closed(self):
        env = _clear_dbw_env() | {"DBW_LEASE_RUN_ID": "only-one"}
        with mock.patch.dict(os.environ, env, clear=True):
            with self.assertRaisesRegex(modops_shared.DesktopLeaseError, "DESKTOP_LEASE_LOST:partial"):
                modops_shared.require_desktop_lease("partial")

    def test_live_loopback_lease_and_revocation_failures(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with _LiveLoopbackLease(root) as lease:
                env = _clear_dbw_env() | lease.env()
                with mock.patch.dict(os.environ, env, clear=True):
                    verified = modops_shared.require_desktop_lease("live_ok")
                    self.assertEqual(verified["run_id"], "run-rc20")

                    with mock.patch.dict(os.environ, {"DBW_LEASE_SESSION_ID": "0"}):
                        with self.assertRaisesRegex(modops_shared.DesktopLeaseError, "Invalid DBW_LEASE_SESSION_ID"):
                            modops_shared.require_desktop_lease("service_session_refused")

                    lease.bad_mac = True
                    with self.assertRaises(modops_shared.DesktopLeaseError):
                        modops_shared.require_desktop_lease("bad_mac")
                    lease.bad_mac = False

                    bad_fence = dict(lease.state, attempt_id="other")
                    lease.fence_path.write_text(json.dumps(bad_fence), encoding="utf-8")
                    with self.assertRaises(modops_shared.DesktopLeaseError):
                        modops_shared.require_desktop_lease("fence_mismatch")
                    lease.fence_path.write_text(json.dumps(lease.state), encoding="utf-8")

                    false_fence = root / "other-fence.json"
                    false_fence.write_bytes(lease.fence_path.read_bytes())
                    with mock.patch.dict(os.environ, {"DBW_LEASE_FENCE_PATH": str(false_fence)}):
                        with self.assertRaisesRegex(modops_shared.DesktopLeaseError, "authoritative session fence"):
                            modops_shared.require_desktop_lease("foreign_fence")
                    with mock.patch.dict(os.environ, {"DBW_LEASE_START_FILETIME": "1"}):
                        with self.assertRaisesRegex(modops_shared.DesktopLeaseError, "env identity mismatch"):
                            modops_shared.require_desktop_lease("wrong_generation")

                    good = dict(lease.state)
                    expired = dict(good, issued_at=good["issued_at"] - 1000.0)
                    expired["expires_at"] = expired["issued_at"] + expired["ttl_seconds"]
                    lease.write_state(expired, expired)
                    with self.assertRaisesRegex(modops_shared.DesktopLeaseError, "stale, future-dated or expired"):
                        modops_shared.require_desktop_lease("expired")
                    lease.write_state(good, good)
                    modops_shared.require_desktop_lease("still_live")
                    lease.revoke()
                    with self.assertRaises(modops_shared.DesktopLeaseError) as failure:
                        modops_shared.require_desktop_lease("revoked")
                    self.assertNotIn("expired", str(failure.exception))

    def test_isolated_lease_uses_the_authenticated_desktop_and_active_session(self):
        desktop = "DBWPrivate-" + "a" * 32
        wrong = "DBWPrivate-" + "b" * 32
        with tempfile.TemporaryDirectory() as tmp, _LiveLoopbackLease(Path(tmp)) as lease:
            env = _clear_dbw_env() | lease.env()
            state = dict(lease.state, input_desktop=desktop)
            lease.write_state(state, state)
            cases = [
                (("WinSta0", desktop, desktop), True, None, None),
                (("WinSta0", desktop, "Default"), True, None, "no longer active"),
                (("WinSta0", "Default", desktop), True, None, "no longer active"),
                (("OtherStation", desktop, desktop), True, None, "no longer active"),
                (("WinSta0", wrong, wrong), True, None, "no longer active"),
                (("WinSta0", wrong, wrong), True, wrong, "no longer active"),
                (("WinSta0", desktop, desktop), False, None, "session is disconnected"),
            ]
            for names, connected, override, refusal in cases:
                supplied_env = env if override is None else env | {"DBW_LEASE_INPUT_DESKTOP": override}
                with (self.subTest(names=names, override=override, connected=connected),
                      mock.patch.dict(os.environ, supplied_env, clear=True),
                      mock.patch.object(modops_shared, "_lease_desktop_names", return_value=names),
                      mock.patch.object(modops_shared, "_lease_session_active", return_value=connected)):
                    if refusal is None:
                        result = modops_shared.require_desktop_lease("isolated")
                        self.assertEqual(result["input_desktop"], desktop)
                    else:
                        with self.assertRaisesRegex(modops_shared.DesktopLeaseError, refusal):
                            modops_shared.require_desktop_lease("isolated")

    def test_blank_lease_key_is_not_default_mode(self):
        with mock.patch.dict(os.environ, _clear_dbw_env() | {"DBW_LEASE_RUN_ID": " "}, clear=True):
            with self.assertRaisesRegex(modops_shared.DesktopLeaseError, "incomplete"):
                modops_shared.require_desktop_lease("blank")


class PrePruneBarrierTests(unittest.TestCase):
    def test_managed_backup_completion_binds_created_directory_and_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            ctx, _ = self._build_prune_tree(root)
            ctx.profile = ctx.profile_dir.name
            with _LiveLoopbackLease(root) as lease:
                env = _clear_dbw_env() | lease.env()
                with mock.patch.dict(os.environ, env, clear=True):
                    targets = (modops.snapshot(ctx), modops.backup_saves(ctx))
            self.assertEqual(set(ctx._backup_completions), {target.name for target in targets})
            for target in targets:
                self.assertEqual(ctx._backup_completions[target.name], {
                    **modops_shared.backup_completion_identity(target),
                    "run_id": env["DBW_LEASE_RUN_ID"],
                    "attempt_id": env["DBW_LEASE_ATTEMPT_ID"],
                    "product_sha256": modops_shared.hash_file(Path(modops.__file__)),
                })

    def _build_prune_tree(self, root: Path):
        mo2 = root / "mo2"
        profile_dir = mo2 / "profiles" / "ModOps-Main"
        mods = mo2 / "mods"
        states = mo2 / "modops" / "states"
        downloads = mo2 / "downloads"
        backup = root / "backups"
        for d in (profile_dir, mods, states, downloads, backup):
            d.mkdir(parents=True, exist_ok=True)
        (mods / "KeepMod").mkdir()
        (mods / "ExtraMod").mkdir()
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
        ctx = SimpleNamespace(
            mo2=mo2,
            profile_dir=profile_dir,
            downloads=downloads,
            backup=backup,
            catalogue=root / "catalogue.json",
            download_cache=None,
            tools=root / "tools",
            game=root / "game",
            ini=root / "ini",
        )
        entries = [{"name": "KeepMod", "kind": "github"}]
        ctx.catalogue.write_text(json.dumps({"entries": entries}), encoding="utf-8")
        (profile_dir / "modops-size.json").write_text(
            json.dumps({"schema": "modops.size.v1", "size": 1000}), encoding="utf-8"
        )
        return ctx, entries

    def _barrier_script(self, path: Path, body: str) -> str:
        path.write_text(body, encoding="utf-8", newline="\n")
        return hashlib.sha256(path.read_bytes()).hexdigest()

    def _assert_nothing_deleted(self, ctx):
        self.assertTrue((ctx.mo2 / "mods" / "ExtraMod").is_dir())
        self.assertTrue((ctx.mo2 / "modops" / "states" / "extra.json").is_file())
        self.assertTrue((ctx.downloads / "extra.zip").is_file())
        self.assertTrue((ctx.downloads / "extra.zip.meta").is_file())
        self.assertEqual(len([p for p in ctx.backup.iterdir() if p.name.startswith("snapshot-")]), 5)
        self.assertEqual(len([p for p in ctx.backup.iterdir() if p.name.startswith("saves-")]), 5)

    def test_five_new_roots_preserved_before_prune(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ctx, entries = self._build_prune_tree(root)
            preserved = root / "preserved"
            preserved.mkdir()
            script = root / "barrier_ok.py"
            sha = self._barrier_script(
                script,
                "import hashlib, json, os, sys\n"
                "from pathlib import Path\n"
                "req = json.loads(Path(sys.argv[1]).read_text(encoding='utf-8'))\n"
                "assert len(req['direct_backups']) == 10\n"
                "assert sorted(req['victims']['backups']) == [\n"
                "    'saves-20261111T000000Z-a1', 'saves-20261112T000000Z-a2',\n"
                "    'snapshot-20261111T000000Z-a1', 'snapshot-20261112T000000Z-a2',\n"
                "]\n"
                "dest = Path(sys.argv[1]).parent.parent / "
                f"{str(preserved)!r}\n"
                "src_root = Path(req['backup_root'])\n"
                "for name in req['direct_backups']:\n"
                "    s = src_root / name\n"
                "    t = dest / name\n"
                "    t.mkdir(parents=True)\n"
                "    for f in s.iterdir():\n"
                "        os.link(f, t / f.name)\n"
                "Path(sys.argv[2]).write_text(json.dumps({\n"
                "    'status': 'PRESERVED_AND_VERIFIED',\n"
                "    'request_sha256': hashlib.sha256(Path(sys.argv[1]).read_bytes()).hexdigest(),\n"
                "}), encoding='utf-8')\n",
            )
            with _LiveLoopbackLease(root) as lease:
                env = _clear_dbw_env() | lease.env() | {
                    "DBW_PRUNE_BARRIER_SCRIPT": str(script),
                    "DBW_PRUNE_BARRIER_SHA256": sha,
                    "DBW_PRUNE_BARRIER_REQUIRED": "1",
                }
                with mock.patch.dict(os.environ, env, clear=True):
                    report = modops.prune(ctx, entries, archives=True)
            self.assertEqual(report["mods"], ["ExtraMod"])
            self.assertEqual(report["states"], ["extra.json"])
            self.assertEqual(report["archives"], ["extra.zip"])
            self.assertEqual(len(report["backups"]), 4)
            self.assertEqual(len([p for p in preserved.iterdir()]), 10)
            for name in report["backups"]:
                self.assertFalse((ctx.backup / name).exists())
                self.assertTrue((preserved / name / "payload.bin").is_file())

    def test_barrier_failure_and_drift_leave_zero_deletions(self):
        for kind in ("fail_exit", "mutate_backup", "revoke_lease", "wrong_sha", "missing_script",
                     "changed_state", "replaced_archive", "changed_catalogue", "nested_victim_changed"):
            with self.subTest(kind=kind), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                ctx, entries = self._build_prune_tree(root)
                if kind == "nested_victim_changed":
                    nested = ctx.mo2 / "mods" / "ExtraMod" / "nested"
                    nested.mkdir()
                    (nested / "owner.txt").write_bytes(b"original")
                if kind == "changed_catalogue":
                    # Move an existing current-tier victim into the selected catalogue, not a future tier.
                    disabled = {"name": "ExtraMod", "kind": "nexus", "enabled": 0}
                    ctx.catalogue.write_text(json.dumps({"entries": entries + [disabled]}), encoding="utf-8")
                with _LiveLoopbackLease(root) as lease:
                    script = root / f"barrier_{kind}.py"
                    if kind == "fail_exit":
                        sha = self._barrier_script(script, "import sys\nprint('blocked', file=sys.stderr)\nsys.exit(1)\n")
                        env = {"DBW_PRUNE_BARRIER_SCRIPT": str(script), "DBW_PRUNE_BARRIER_SHA256": sha, "DBW_PRUNE_BARRIER_REQUIRED": "1"}
                    elif kind == "mutate_backup":
                        sha = self._barrier_script(
                            script,
                            "import hashlib, json, sys\nfrom pathlib import Path\n"
                            "req = json.loads(Path(sys.argv[1]).read_text(encoding='utf-8'))\n"
                            "(Path(req['backup_root']) / 'snapshot-20261111T000000Z-a1' / 'manifest.json').write_bytes(b'{}')\n"
                            "Path(sys.argv[2]).write_text(json.dumps({'status': 'PRESERVED_AND_VERIFIED', 'request_sha256': hashlib.sha256(Path(sys.argv[1]).read_bytes()).hexdigest()}), encoding='utf-8')\n",
                        )
                        env = {"DBW_PRUNE_BARRIER_SCRIPT": str(script), "DBW_PRUNE_BARRIER_SHA256": sha, "DBW_PRUNE_BARRIER_REQUIRED": "1"}
                    elif kind in ("changed_state", "replaced_archive", "changed_catalogue", "nested_victim_changed"):
                        mutation = {
                            "changed_state": """
state = Path(req['prune_context']['states_dir']) / 'extra.json'
state.write_text(json.dumps({'name': 'KeepMod'}), encoding='utf-8')
""",
                            "replaced_archive": """
archive = Path(req['prune_context']['downloads_dir']) / 'extra.zip'
archive.rename(archive.with_suffix('.old'))
archive.write_bytes(b'new zip')
""",
                            "nested_victim_changed": """
import os
target = Path(req['prune_context']['mods_dir']) / 'ExtraMod/nested/owner.txt'
stamp = target.stat()
target.write_bytes(b'revised!')
os.utime(target, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
""",
                            "changed_catalogue": f"""
import os
catalogue = Path({str(ctx.catalogue)!r})
stamp = catalogue.stat()
raw = catalogue.read_bytes()
changed = raw.replace(b'"enabled": 0', b'"enabled": 1')
assert changed != raw and len(changed) == len(raw)
catalogue.write_bytes(changed)
os.utime(catalogue, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
""",
                        }[kind]
                        sha = self._barrier_script(
                            script,
                            "import hashlib, json, sys\nfrom pathlib import Path\n"
                            "req = json.loads(Path(sys.argv[1]).read_text(encoding='utf-8'))\n"
                            + mutation
                            + "Path(sys.argv[2]).write_text(json.dumps({'status': 'PRESERVED_AND_VERIFIED', "
                              "'request_sha256': hashlib.sha256(Path(sys.argv[1]).read_bytes()).hexdigest()}), encoding='utf-8')\n",
                        )
                        env = {"DBW_PRUNE_BARRIER_SCRIPT": str(script), "DBW_PRUNE_BARRIER_SHA256": sha,
                               "DBW_PRUNE_BARRIER_REQUIRED": "1"}
                    elif kind == "revoke_lease":
                        sha = self._barrier_script(
                            script,
                            "import hashlib, json, os, sys\nfrom pathlib import Path\n"
                            "Path(os.environ['DBW_LEASE_FENCE_PATH']).write_text('{\"revoked\":true}', encoding='utf-8')\n"
                            "Path(sys.argv[2]).write_text(json.dumps({'status': 'PRESERVED_AND_VERIFIED', 'request_sha256': hashlib.sha256(Path(sys.argv[1]).read_bytes()).hexdigest()}), encoding='utf-8')\n",
                        )
                        env = {"DBW_PRUNE_BARRIER_SCRIPT": str(script), "DBW_PRUNE_BARRIER_SHA256": sha, "DBW_PRUNE_BARRIER_REQUIRED": "1"}
                    elif kind == "wrong_sha":
                        self._barrier_script(script, "import sys\nsys.exit(0)\n")
                        env = {"DBW_PRUNE_BARRIER_SCRIPT": str(script), "DBW_PRUNE_BARRIER_SHA256": "0" * 64, "DBW_PRUNE_BARRIER_REQUIRED": "1"}
                    else:
                        env = {"DBW_PRUNE_BARRIER_REQUIRED": "1"}
                    with mock.patch.dict(os.environ, _clear_dbw_env() | lease.env() | env, clear=True):
                        with self.assertRaises((RuntimeError, modops_shared.DesktopLeaseError)):
                            modops.prune(ctx, entries, archives=True)
                    self._assert_nothing_deleted(ctx)


    def test_lease_revoked_while_victim_is_pinned_refuses_first_delete(self):
        with tempfile.TemporaryDirectory() as tmp:
            ctx, entries = self._build_prune_tree(Path(tmp))
            victim = ctx.mo2 / "mods" / "ExtraMod"
            pin = modops._pinned_prune_targets
            revoked = False

            @contextmanager
            def pin_and_revoke(path, expected):
                nonlocal revoked
                with pin(path, expected) as targets:
                    if path == victim:
                        revoked = True
                    yield targets

            def require_lease(where):
                if revoked:
                    raise modops_shared.DesktopLeaseError(f"{where}: revoked")
                return {}

            with (mock.patch.object(modops, "_pinned_prune_targets", side_effect=pin_and_revoke),
                  mock.patch.object(modops, "require_desktop_lease", side_effect=require_lease),
                  mock.patch.object(modops, "run_pre_prune_barrier", return_value={}),
                  mock.patch.object(modops, "pre_prune_barrier_script", return_value=b"test")):
                with self.assertRaisesRegex(modops_shared.DesktopLeaseError, "prune_pinned_delete: revoked"):
                    modops.prune(ctx, entries)
            self._assert_nothing_deleted(ctx)

    def test_successful_handshakes_cannot_delete_unpreserved_files(self):
        for context in ("prune_delete", "prune_pinned_delete"):
            with self.subTest(context=context), tempfile.TemporaryDirectory() as tmp:
                ctx, entries = self._build_prune_tree(Path(tmp))
                victim = ctx.mo2 / "mods" / "ExtraMod"

                def require_lease(where):
                    if where == context:
                        (victim / "added-during-handshake.txt").write_bytes(b"owner data")
                    return {}

                with (mock.patch.object(modops, "require_desktop_lease", side_effect=require_lease),
                      mock.patch.object(modops, "run_pre_prune_barrier", return_value={}),
                      mock.patch.object(modops, "pre_prune_barrier_script", return_value=b"test")):
                    with self.assertRaisesRegex(RuntimeError, "Pinned prune path changed|Unpreserved file"):
                        modops.prune(ctx, entries)

                self._assert_nothing_deleted(ctx)
                self.assertEqual(b"owner data", (victim / "added-during-handshake.txt").read_bytes())

    def test_pinned_victim_refuses_same_name_replacement_after_verification(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ctx, entries = self._build_prune_tree(root)
            victim = ctx.mo2 / "mods" / "ExtraMod"
            (victim / "nested").mkdir()
            (victim / "nested" / "owner.txt").write_bytes(b"preserved contents")
            (victim / "nested" / "fixture.exe").write_bytes(b"disposable executable-named file")
            preserved = root / "preserved-copy.exe"
            source = victim / "nested" / "fixture.exe"
            os.link(source, preserved)
            os.link(source, victim / "nested" / "another-approved-link.exe")
            source.chmod(0o400)
            replacement = root / "replacement.txt"
            replacement.write_bytes(b"owner replacement")
            attempts = []

            def require_lease(where):
                if where == "prune_pinned_delete" and not attempts:
                    with self.assertRaises(PermissionError):
                        replacement.replace(victim / "nested" / "owner.txt")
                    attempts.append(where)
                return {}

            with (mock.patch.object(modops, "require_desktop_lease", side_effect=require_lease),
                  mock.patch.object(modops, "run_pre_prune_barrier", return_value={}),
                  mock.patch.object(modops, "pre_prune_barrier_script", return_value=b"test")):
                report = modops.prune(ctx, entries)

            self.assertEqual(["prune_pinned_delete"], attempts)
            self.assertEqual(["ExtraMod"], report["mods"])
            self.assertEqual(b"owner replacement", replacement.read_bytes())
            self.assertEqual(b"disposable executable-named file", preserved.read_bytes())
            self.assertTrue(preserved.stat().st_file_attributes & 1)  # Read-only remains on the hard link.
            self.assertFalse(victim.exists())

    def test_preserved_prune_refuses_missing_controls_before_the_barrier(self):
        for name in ("catalogue.json", "modops-size.json"):
            with self.subTest(name=name), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                ctx, entries = self._build_prune_tree(root)
                path = ctx.catalogue if name == "catalogue.json" else ctx.profile_dir / name
                path.unlink()
                with (mock.patch.object(modops, "pre_prune_barrier_script", return_value=root / "barrier.py"),
                      mock.patch.object(modops, "run_pre_prune_barrier") as barrier,
                      mock.patch.dict(os.environ, _clear_dbw_env(), clear=True)):
                    with self.assertRaisesRegex(RuntimeError, "Cannot pin missing preserved-prune control"):
                        modops.prune(ctx, entries)
                barrier.assert_not_called()
                self._assert_nothing_deleted(ctx)

    @unittest.skipUnless(os.name == "nt", "Windows junction")
    def test_preserved_prune_refuses_control_through_junction(self):
        import _winapi

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ctx, entries = self._build_prune_tree(root)
            profile_junction = root / "profile-junction"
            _winapi.CreateJunction(str(ctx.profile_dir), str(profile_junction))
            ctx.profile_dir = profile_junction
            disposition = "prune_disposition"
            with (mock.patch.object(modops, "pre_prune_barrier_script", return_value=root / "barrier.py"),
                  mock.patch.object(modops, "run_pre_prune_barrier"),
                  mock.patch.object(modops, "require_desktop_lease") as lease,
                  mock.patch.dict(os.environ, _clear_dbw_env(), clear=True)):
                with self.assertRaisesRegex(RuntimeError, "Invalid prune control directory"):
                    modops.prune(ctx, entries)
                self.assertNotIn(mock.call(disposition), lease.call_args_list)
            self._assert_nothing_deleted(ctx)

    def test_revocation_during_pinned_control_hash_refuses_deletion(self):
        with tempfile.TemporaryDirectory() as tmp:
            ctx, entries = self._build_prune_tree(Path(tmp))
            ctx.catalogue.write_text('{"entries":[]}', encoding="utf-8")
            pin = modops._pin_prune_controls
            identity = modops._prune_optional_identity
            controls_pinned = revoked = False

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
                    with self.assertRaises(PermissionError):
                        path.write_text("owner edit", encoding="utf-8")
                    revoked = True
                return value

            def require_lease(where):
                if revoked:
                    raise modops_shared.DesktopLeaseError(f"{where}: revoked")
                return {}

            with (mock.patch.object(modops, "_pin_prune_controls", side_effect=pin_controls),
                  mock.patch.object(modops, "_prune_optional_identity", side_effect=hash_control),
                  mock.patch.object(modops, "require_desktop_lease", side_effect=require_lease),
                  mock.patch.object(modops, "run_pre_prune_barrier", return_value={}),
                  mock.patch.object(modops, "pre_prune_barrier_script", return_value=b"test")):
                with self.assertRaisesRegex(modops_shared.DesktopLeaseError, "prune_pinned_delete: revoked"):
                    modops.prune(ctx, entries)

            self._assert_nothing_deleted(ctx)
            self.assertEqual('{"entries":[]}', ctx.catalogue.read_text(encoding="utf-8"))

    def test_preserved_prune_handles_more_files_than_crt_slots(self):
        with tempfile.TemporaryDirectory() as tmp:
            ctx, entries = self._build_prune_tree(Path(tmp))
            victim = ctx.mo2 / "mods" / "ExtraMod"
            for number in range(550):
                (victim / f"{number}.txt").write_bytes(b"disposable payload")

            with (mock.patch.object(modops, "require_desktop_lease", return_value={}),
                  mock.patch.object(modops, "run_pre_prune_barrier", return_value={}),
                  mock.patch.object(modops, "pre_prune_barrier_script", return_value=b"test")):
                report = modops.prune(ctx, entries)

            self.assertEqual(["ExtraMod"], report["mods"])
            self.assertFalse(victim.exists())

    def test_partial_barrier_never_runs_a_script_or_deletes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ctx, entries = self._build_prune_tree(root)
            script = root / "barrier.py"
            sha = self._barrier_script(script, "raise AssertionError('must not run')")
            keys = {"DBW_PRUNE_BARRIER_REQUIRED": "1",
                    "DBW_PRUNE_BARRIER_SCRIPT": str(script), "DBW_PRUNE_BARRIER_SHA256": sha}
            invalid_configs = [
                {k: v for k, v in keys.items() if k != missing} for missing in keys
            ] + [dict(keys, DBW_PRUNE_BARRIER_REQUIRED="0"), {"DBW_PRUNE_BARRIER_SCRIPT": " "}]
            for values in invalid_configs:
                with self.subTest(keys=sorted(values)), mock.patch.dict(
                        os.environ, _clear_dbw_env() | values, clear=True):
                    with mock.patch.object(modops, "run_pre_prune_barrier") as run:
                        with self.assertRaisesRegex(RuntimeError, "invalid DBW_PRUNE_BARRIER"):
                            modops.prune(ctx, entries)
                    run.assert_not_called()
                    self._assert_nothing_deleted(ctx)

    def test_unmanaged_prune_needs_no_backup_manifest_access(self):
        with tempfile.TemporaryDirectory() as tmp:
            ctx, entries = self._build_prune_tree(Path(tmp))
            with mock.patch.dict(os.environ, _clear_dbw_env(), clear=True), mock.patch.object(
                    modops, "direct_backup_manifests", side_effect=PermissionError) as manifests:
                self.assertEqual(4, len(modops.prune(ctx, entries)["backups"]))
                manifests.assert_not_called()


class LaunchInputAndFocusLeaseTests(unittest.TestCase):
    def _revoked_env(self) -> dict[str, str]:
        return _clear_dbw_env() | {"DBW_LEASE_RUN_ID": "revoked"}

    def test_launch_functions_refuse_before_popen(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ctx = SimpleNamespace(
                mo2=root / "mo2", profile="ModOps-Main", profile_dir=root / "profile",
                ini=root / "ini", backup=root / "backup", game=root / "game",
                downloads=root / "downloads", catalogue=root / "cat.json",
                download_cache=None, _last_game_launch={},
            )
            for d in (ctx.mo2, ctx.profile_dir, ctx.ini, ctx.backup, ctx.game, ctx.downloads):
                d.mkdir(parents=True, exist_ok=True)
            with mock.patch.dict(os.environ, self._revoked_env(), clear=True):
                with mock.patch.object(modops, "game_save_backup"), \
                     mock.patch.object(modops, "game_launch_claim") as claim, \
                     mock.patch.object(modops_worldqa, "restore_stale_overrides"), \
                     mock.patch.object(modops_worldqa, "prepare_plain_launch_qa", return_value={}), \
                     mock.patch.object(modops_stability, "skyrim_pids", return_value=set()), \
                     mock.patch.object(modops, "skyrim_running", return_value=False), \
                     mock.patch("subprocess.Popen") as popen:
                    with self.assertRaises(modops_shared.DesktopLeaseError):
                        modops.launch(ctx)
                    claim.assert_not_called()
                    popen.assert_not_called()

                with mock.patch.object(modops, "game_launch_claim") as claim2, \
                     mock.patch.object(modops_stability, "skyrim_pids", side_effect=[set(), set(), {98}]), \
                     mock.patch.object(modops_stability, "stop_owned_skyrim") as stop, \
                     mock.patch.object(modops_worldqa, "await_go_skyrim_close") as close, \
                     mock.patch.object(modops_stability, "latest_crash", return_value=None), \
                     mock.patch("subprocess.Popen") as popen2:
                    ctx._go_launch_budget = mock.Mock()
                    self.assertEqual("DESKTOP_LEASE_LOST", modops_stability.live_soak_probe(ctx)["reason"])
                    with self.assertRaises(modops_shared.DesktopLeaseError):
                        modops_stability._grass_run(ctx, root / "grass.exe", [], 10, root)
                    result = modops_worldqa._base_result()
                    modops_worldqa._run(ctx, modops_stability, result, walk_seconds=1,
                                        idle_seconds=1, screenshots=False, run_dir=root)
                    self.assertEqual("DESKTOP_LEASE_LOST", result["reason"])
                    claim2.assert_not_called()
                    popen2.assert_not_called()
                    stop.assert_not_called()
                    close.assert_not_called()

    def test_input_and_native_request_refuse_without_release_of_unpressed_keys(self):
        sender = modops_worldqa.InputSender(
            99, foreground_pid=lambda: 99, send_scan=mock.Mock(),
            send_button=mock.Mock(), send_mouse=mock.Mock())
        with tempfile.TemporaryDirectory() as tmp:
            ctx = SimpleNamespace(ini=Path(tmp))
            client = modops_worldqa.NativeQAControl(ctx, pid=99)
            with mock.patch.dict(os.environ, self._revoked_env(), clear=True):
                for attempt in (lambda: sender.key("W"), lambda: sender.mouse(5, 0),
                                lambda: sender.button("left")):
                    with self.assertRaises(modops_shared.DesktopLeaseError):
                        attempt()
                sender._send_scan.assert_not_called()
                sender._send_mouse.assert_not_called()
                sender._send_button.assert_not_called()

                with mock.patch.object(modops_worldqa, "atomic_replace_bytes") as arb:
                    with self.assertRaises(modops_shared.DesktopLeaseError):
                        client.request("state")
                    arb.assert_not_called()

    def test_input_rechecks_foreground_after_handshake_and_releases_only_sent_keys(self):
        front = [99]
        sent = []
        sender = modops_worldqa.InputSender(
            99, foreground_pid=lambda: front[0], sleep=lambda _: None,
            send_scan=lambda code, up: sent.append((code, up)))
        with mock.patch.object(modops_worldqa, "require_desktop_lease",
                               side_effect=lambda _: front.__setitem__(0, 98)):
            with self.assertRaises(modops_worldqa.ForegroundLost):
                sender.key("W")
        self.assertEqual([], sent)
        front[0] = 99
        with mock.patch.object(modops_worldqa, "require_desktop_lease",
                               side_effect=[{}, modops_shared.DesktopLeaseError("lost")]):
            with self.assertRaises(modops_shared.DesktopLeaseError):
                sender.chord(["W", "A"], 100)
        self.assertEqual([(modops_worldqa.SCAN["W"], False),
                          (modops_worldqa.SCAN["W"], True)], sent)

    def test_loot_refusal_is_not_a_sort_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ctx = SimpleNamespace(mo2=root, profile_dir=root, profile="Smoke", game=root)
            runner = mock.Mock()
            with mock.patch.dict(os.environ, self._revoked_env(), clear=True), mock.patch.object(
                    modops_stability, "ensure_loot_data", return_value=root):
                with self.assertRaisesRegex(modops_shared.DesktopLeaseError, "loot_launch"):
                    modops.go_loot(ctx, lambda ctx: modops_stability.loot_sort(
                        ctx, exe=root / "LOOT.exe", runner=runner, order_digest=lambda path: ""))
            runner.assert_not_called()

    def test_synthesis_revocation_refuses_mo2_dispatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "modops").mkdir()
            ctx = SimpleNamespace(mo2=root, profile="Smoke")
            with mock.patch.dict(os.environ, self._revoked_env(), clear=True), mock.patch.object(
                    modops_synthesis.subprocess, "Popen") as launch:
                with self.assertRaisesRegex(modops_shared.DesktopLeaseError, "synthesis_mo2_launch"):
                    modops_synthesis._execute(ctx, root / "Synthesis.exe", [], {}, 1, root / "test.log")
            launch.assert_not_called()

    def test_revocation_during_dump_chord_releases_only_sent_keys(self):
        fake_user32 = mock.Mock()
        fake_user32.GetForegroundWindow.return_value = 199
        fake_user32.GetWindowThreadProcessId.side_effect = (
            lambda hwnd, out: setattr(out._obj, "value", 99) or 1)
        with mock.patch("ctypes.WinDLL", return_value=fake_user32), mock.patch.object(
                modops_stability, "require_desktop_lease", side_effect=[
                    {}, modops_shared.DesktopLeaseError("revoked")]), mock.patch("time.sleep"):
            self.assertEqual((False, "desktop_lease_lost"), modops_stability._send_thread_dump_hotkey(99))
        self.assertEqual([mock.call(0x11, 0, 0, 0), mock.call(0x11, 0, 2, 0)],
                         fake_user32.keybd_event.call_args_list)

    def test_soak_diagnostics_refuse_foreign_or_revoked_process(self):
        with tempfile.TemporaryDirectory() as tmp:
            ctx = SimpleNamespace(ini=Path(tmp), backup=Path(tmp), mo2=Path(tmp))
            owned = mock.Mock()
            owned.diagnostic_identity.side_effect = lambda pids: (
                (303, 1000) if pids == {303} else reject_foreign())
            def reject_foreign():
                raise modops_stability.SkyrimOwnershipError("foreign process")

            with ExitStack() as stack:
                lease = stack.enter_context(mock.patch.object(modops_stability, "require_desktop_lease"))
                pids = stack.enter_context(mock.patch.object(modops_stability, "skyrim_pids"))
                dump = stack.enter_context(mock.patch.object(modops_stability, "_write_minidump"))
                hotkey = stack.enter_context(mock.patch.object(modops_stability, "_send_thread_dump_hotkey"))
                stack.enter_context(mock.patch.object(modops_stability, "_process_cpu_seconds", return_value=1))
                stack.enter_context(mock.patch.object(modops_stability, "_skyrim_hwnd", return_value=44))
                stack.enter_context(mock.patch.object(modops_stability, "_foreground_hwnd", return_value=44))
                stack.enter_context(mock.patch.object(modops_stability, "_window_pid", return_value=303))
                stack.enter_context(mock.patch("time.sleep"))
                pids.side_effect = [{303}, {101, 303}]
                with self.assertRaisesRegex(modops_stability.SkyrimOwnershipError, "foreign process"):
                    modops_stability._stall_evidence(ctx, 0, owned=owned)
                dump.assert_not_called()
                hotkey.assert_not_called()

                pids.side_effect = None
                pids.return_value = {303}
                hotkey.return_value = (False, "desktop_lease_lost")
                with self.assertRaisesRegex(modops_shared.DesktopLeaseError, "during stall diagnostics"):
                    modops_stability._stall_evidence(ctx, 0, owned=owned)
                hotkey.assert_called_once_with(303)
                dump.assert_not_called()

                hotkey.reset_mock()
                lease.side_effect = [{}, modops_shared.DesktopLeaseError("revoked during CPU sample")]
                with self.assertRaisesRegex(modops_shared.DesktopLeaseError, "revoked during CPU sample"):
                    modops_stability._stall_evidence(ctx, 0, owned=owned)
                hotkey.assert_not_called()
                dump.assert_not_called()

    def test_managed_closure_never_kills_late_unattributed_pid(self):
        st = mock.Mock()
        st.skyrim_pids.return_value = {99}
        with mock.patch.object(modops, "game_pid_observed"):
            result = modops_worldqa.await_go_skyrim_close(
                SimpleNamespace(), st, set(), launched_pid=98, timeout_s=0, managed=True)
        self.assertFalse(result["game_closed"])
        self.assertEqual([99], result["remaining_pids"])
        st.stop_owned_skyrim.assert_not_called()

    def test_focus_recovery_play_guardian_and_hotkey_refuse_on_lease_loss(self):
        fake_user32 = SimpleNamespace(
            ShowWindow=mock.Mock(),
            SetForegroundWindow=mock.Mock(),
            keybd_event=mock.Mock(),
            GetForegroundWindow=mock.Mock(return_value=123),
            GetWindowThreadProcessId=mock.Mock(side_effect=lambda hwnd, out: setattr(out._obj, "value", 99) or 1),
        )
        with mock.patch.dict(os.environ, self._revoked_env(), clear=True):
            with mock.patch.object(modops_stability, "_skyrim_hwnd", return_value=123), \
                 mock.patch.object(modops_stability, "_window_pid", return_value=99), \
                 mock.patch.object(modops_stability, "_foreground_hwnd", return_value=456), \
                 mock.patch.object(modops_stability, "_last_input_tick", return_value=10), \
                 mock.patch("ctypes.WinDLL", return_value=fake_user32):
                ok, reason = modops_stability._foreground_skyrim(99, allow_alt=True)
                self.assertEqual((ok, reason), (False, "desktop_lease_lost"))
                fake_user32.ShowWindow.assert_not_called()
                fake_user32.SetForegroundWindow.assert_not_called()
                fake_user32.keybd_event.assert_not_called()

            rec = modops_stability.FocusRecovery(
                99,
                main_hwnd=lambda pid: 123,
                foreground=lambda: {"hwnd": 456, "pid": 88, "title": "other"},
                last_input=lambda: 10,
                tick_ms=lambda: 100,
                activate=mock.Mock(side_effect=AssertionError("activate must not run")),
                alive=lambda pid: True,
                clock=lambda: 1.0,
                sleep=lambda s: None,
            )
            res = rec.wait(check=lambda: True)
            self.assertFalse(res["back"])

            fake_rec = SimpleNamespace(is_front=mock.Mock(return_value=False), events=[], wait=mock.Mock())
            guardian = modops_stability.PlayFocusGuardian(99, recovery=fake_rec, pids=lambda: {99}, poll_s=0.01)
            guardian.run()
            self.assertEqual(guardian._status, "STOPPED_LEASE_LOST")
            fake_rec.wait.assert_not_called()

            with mock.patch("ctypes.WinDLL", return_value=fake_user32):
                hk_ok, hk_reason = modops_stability._send_thread_dump_hotkey(99)
                self.assertEqual((hk_ok, hk_reason), (False, "desktop_lease_lost"))
                fake_user32.keybd_event.assert_not_called()

    def test_worldqa_finally_cleans_up_when_native_restore_hits_lease_loss(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ctx = SimpleNamespace(
                mo2=root / "mo2", profile="ModOps-Main", profile_dir=root / "profile",
                ini=root / "ini", backup=root / "backup", game=root / "game",
                downloads=root / "downloads", catalogue=root / "cat.json",
                download_cache=None, _last_game_launch={},
            )
            for d in (ctx.mo2, ctx.profile_dir, ctx.ini, ctx.backup, ctx.game, ctx.downloads):
                d.mkdir(parents=True, exist_ok=True)
            res = modops_worldqa._base_result()
            fake_mo2 = mock.Mock()
            fake_mo2.poll.return_value = None
            fake_native = mock.Mock()
            fake_native.receipts = []
            fake_native.cleanup.return_value = []
            fake_native.restore.side_effect = modops_shared.DesktopLeaseError("DESKTOP_LEASE_LOST:restore")
            pids_seq = iter([set(), {99}, {99}, {99}, {99}, {99}, {99}, {99}])
            fake_watch = SimpleNamespace(done=True, poll=mock.Mock(return_value=True), evidence=mock.Mock(return_value={}))
            fake_ime = mock.Mock(last={"status": "IME_CLOSED"})
            with ExitStack() as stack:
                stop_game = stack.enter_context(mock.patch.object(modops_stability, "stop_owned_skyrim"))
                for mod, attr, kw in (
                    (modops_stability, "skyrim_pids", {"side_effect": lambda: next(pids_seq, {99})}),
                    (modops, "skyrim_running", {"return_value": True}),
                    (modops, "game_launch_claim", {}),
                    (modops, "game_pid_observed", {}),
                    (modops_stability, "latest_crash", {"return_value": None}),
                    (modops_stability, "skyrim_dll_dialog", {"return_value": None}),
                    (modops_stability, "_data_loaded", {"return_value": True}),
                    (modops_stability, "MENU_SETTLE", 0),
                    (modops_worldqa, "WORLD_SETTLE", 0),
                    (modops_worldqa, "SignalWatch", {"return_value": fake_watch}),
                    (modops_worldqa, "coc_plugin_evidence", {"return_value": {"loaded": True, "line": "ok"}}),
                    (modops_worldqa, "skylink_enabled", {"return_value": False}),
                    (modops_worldqa, "capture_window", {"return_value": {"path": str(root / "shot.png")}}),
                    (modops_worldqa, "NativeQAControl", {"return_value": fake_native}),
                    (modops_worldqa, "protect_qa_player", {"side_effect": modops_shared.DesktopLeaseError("DESKTOP_LEASE_LOST:prepare")}),
                    (modops_worldqa, "await_go_skyrim_close", {"return_value": {"game_closed": True, "polls": 1, "wait_seconds": 0.0, "late_game_pids": []}}),
                ):
                    if isinstance(kw, dict):
                        stack.enter_context(mock.patch.object(mod, attr, **kw))
                    else:
                        stack.enter_context(mock.patch.object(mod, attr, kw))
                stack.enter_context(mock.patch("modops_ime.GameImeGuard", return_value=fake_ime))
                stack.enter_context(mock.patch("subprocess.Popen", return_value=fake_mo2))
                stack.enter_context(mock.patch("time.sleep", return_value=None))
                modops_worldqa._run(
                    ctx, modops_stability, res,
                    walk_seconds=1, idle_seconds=1, screenshots=False, run_dir=root,
                )
            self.assertEqual("DESKTOP_LEASE_LOST", res["reason"])
            self.assertEqual(res["qa_player_restore"]["status"], "UNVERIFIED")
            stop_game.assert_called_once()
            fake_native.cleanup.assert_called_once()
            fake_mo2.terminate.assert_called_once()


class ManagedSkyrimProcessTests(unittest.TestCase):
    def test_retains_exited_loader_until_skyrim_can_be_owned(self):
        live = {10: 1, 20: 10}
        lifetimes = {100: (1, 1), 200: (2, 0), 300: (3, 0), 301: (3, 0)}
        game_dir = Path.cwd() / "game"
        kernel = mock.Mock()
        kernel.OpenProcess.side_effect = lambda access, _, pid: pid * 10 + (access & 1) if pid in live else None
        kernel.WaitForSingleObject.side_effect = lambda handle, _: 0 if handle == 200 and 20 not in live else 0x102
        with (mock.patch.object(modops_stability, "_windows_process_api", return_value=kernel),
              mock.patch.object(modops_stability.threading, "Thread"),
              mock.patch.object(modops_stability, "_windows_process_parents", side_effect=lambda: dict(live)),
              mock.patch.object(modops_stability, "_process_lifetime", side_effect=lambda _, handle: lifetimes[handle]),
              mock.patch.object(modops_stability, "_process_image_path") as image_path):
            game = modops_stability.ManagedSkyrimProcess(SimpleNamespace(pid=10, _handle=100), game_dir)
            try:
                game._capture_lineage()
                self.assertEqual({20: 200}, game._descendants)
                live.pop(20)
                live[30] = 20
                lifetimes[200] = (2, 4)
                image_path.return_value = game_dir.with_name("other") / "SkyrimSE.exe"
                game.observe({30})
                self.assertIsNone(game.pid)
                image_path.return_value = (game_dir / "SkyrimSE.exe").resolve()
                game.observe({30})
                self.assertEqual(30, game.pid)
                self.assertEqual({"pid": 30, "start_filetime": 3}, game.launch_identities()["game"])
                self.assertTrue(game._watch_stop.is_set())
            finally:
                game.close()
        self.assertCountEqual(kernel.CloseHandle.call_args_list,
                              [mock.call(200), mock.call(300), mock.call(301), mock.call(301)])

    def test_rejects_game_created_after_the_observed_parent_exited(self):
        live = {10: 1, 20: 10}
        lifetimes = {100: (1, 0), 200: (2, 0), 300: (5, 0)}
        kernel = mock.Mock()
        kernel.OpenProcess.side_effect = lambda access, _, pid: pid * 10 + (access & 1) if pid in live else None
        kernel.WaitForSingleObject.side_effect = lambda handle, _: 0 if handle == 200 and 20 not in live else 0x102
        with (mock.patch.object(modops_stability, "_windows_process_api", return_value=kernel),
              mock.patch.object(modops_stability.threading, "Thread"),
              mock.patch.object(modops_stability, "_windows_process_parents", side_effect=lambda: dict(live)),
              mock.patch.object(modops_stability, "_process_lifetime", side_effect=lambda _, handle: lifetimes[handle])):
            game = modops_stability.ManagedSkyrimProcess(SimpleNamespace(pid=10, _handle=100), Path.cwd())
            try:
                game._capture_lineage()
                live.pop(20)
                live[30] = 20
                lifetimes[200] = (2, 4)
                game.observe({30})
                self.assertIsNone(game.pid)
                self.assertNotIn(mock.call(0x101001, False, 30), kernel.OpenProcess.call_args_list)
            finally:
                game.close()
        self.assertCountEqual(kernel.CloseHandle.call_args_list, [mock.call(300), mock.call(200)])


class ManagedSessionResultTests(FakeMO2, unittest.TestCase):
    def test_play_lease_loss_receipts_track_pending_boot_and_delivered_game(self):
        for phase in ("waiting_for_pid", "guardian_in_boot", "after_handoff", "guardian_during_detach"):
            with self.subTest(phase=phase):
                self._check_play_lease_loss(phase)

    def _check_play_lease_loss(self, phase):
        self.ctx._go_report = {
            "mode": "PLAY", "result": None, "ime": {}, "prune": {},
        }
        self.ctx._go_launch_budget = modops.GameLaunchBudget()
        self.ctx._go_launch_budget.backup = modops.backup_saves(self.ctx)
        guardian = mock.Mock()
        guardian.start.return_value = guardian
        guardian.lease_lost = phase == "guardian_in_boot"
        guardian.evidence.return_value = {"status": "STOPPED_LEASE_LOST"}
        owned = mock.Mock(pid=99)
        identities = {
            "mo2": {"pid": 201, "start_filetime": 1201},
            "game": (None if phase == "waiting_for_pid" else {"pid": 99, "start_filetime": 1202}),
        }
        def read_identities():
            self.assertFalse(owned.close.called, "capture recovery identity before releasing process handle")
            return identities

        owned.launch_identities.side_effect = read_identities
        ime = mock.Mock(last={"status": "IME_CLOSED"})
        frames = iter((set(), {99}, {99}, {99}))
        t = iter(range(0, 800, 31))

        post_boot = False
        errors = 0

        def require_lease(where):
            nonlocal post_boot
            if phase == "waiting_for_pid" and where == "modops_wait_for_game":
                raise modops_shared.DesktopLeaseError("expired after MO2 dispatch")
            if where == "play_observe":
                post_boot = True
                if phase == "after_handoff":
                    guardian.lease_lost = True
            return {}

        def game_pids():
            nonlocal errors
            if phase == "guardian_during_detach" and post_boot:
                errors += 1
                if errors == 5:
                    guardian.lease_lost = True
                raise OSError("synthetic process enumeration failure")
            return next(frames, {99})

        with ExitStack() as stack:
            for module, attr, options in (
                (modops, "require_desktop_lease", {"side_effect": require_lease}),
                (modops, "game_save_backup", {}),
                (modops, "skyrim_running", {"return_value": False}),
                (modops_stability, "skyrim_pids", {"side_effect": game_pids}),
                (modops_stability, "skyrim_dll_dialog", {"return_value": None}),
                (modops_stability, "latest_crash", {"return_value": None}),
                (modops_stability, "ManagedSkyrimProcess", {"return_value": owned}),
                (modops_stability, "PlayFocusGuardian", {"return_value": guardian}),
                (modops_worldqa, "restore_stale_overrides", {}),
                (modops_worldqa, "prepare_plain_launch_qa", {"return_value": {}}),
                (time, "monotonic", {"side_effect": lambda: next(t)}),
                (time, "sleep", {}),
            ):
                stack.enter_context(mock.patch.object(module, attr, **options))
            popen = stack.enter_context(mock.patch("subprocess.Popen"))
            stack.enter_context(mock.patch("modops_ime.GameImeGuard", return_value=ime))
            code = modops.run_one_game_stage(self.ctx, SimpleNamespace(launch_timeout=180), [])
        report = self.ctx._go_report
        handed_off = phase in ("after_handoff", "guardian_during_detach")
        self.assertEqual(1, code)
        self.assertEqual("PLAY_UNVERIFIED", report["result"])
        self.assertEqual("DETACHED_LEASE_LOST", report["play_supervision"]["status"])
        self.assertEqual({"handoff_delivered": handed_off, "requires_drain": True, **identities},
                         report["play_supervision"]["recovery"])
        self.assertEqual("PASS" if handed_off else "UNVERIFIED", report["plain_profile_boot"])
        self.assertEqual(handed_off, ime.ensure.called)
        owned.stop.assert_not_called()
        popen.return_value.terminate.assert_not_called()

    def test_soak_cannot_verify_a_game_that_exits_before_final_sample(self):
        self.ctx.profile_dir.mkdir(exist_ok=True)
        sampled = False
        final = False
        game = mock.Mock(pid=99)

        def require_lease(where):
            nonlocal final
            if where == "soak_result":
                final = True
            return {}

        def pids():
            nonlocal sampled
            if not sampled:
                sampled = True
                return set()
            return set() if final else {99}

        def prove_identity(current):
            if current != {99}:
                raise modops_stability.SkyrimOwnershipError("Fixture game exited")
            return 99, 1202

        game.diagnostic_identity.side_effect = prove_identity
        with (mock.patch.object(modops_stability, "skyrim_pids", side_effect=pids),
              mock.patch.object(modops_stability, "require_desktop_lease", side_effect=require_lease),
              mock.patch.object(modops_stability, "ManagedSkyrimProcess", return_value=game),
              mock.patch.object(modops_stability, "latest_crash", return_value=None),
              mock.patch.object(modops_stability, "skyrim_dll_dialog", return_value=None),
              mock.patch.object(modops_stability, "_data_loaded", return_value=True),
              mock.patch.object(modops_stability, "MENU_SETTLE", 0),
              mock.patch.object(subprocess, "Popen"), mock.patch.object(time, "sleep")):
            result = modops_stability.live_soak_probe(self.ctx, minutes=0)

        game.diagnostic_identity.assert_called_once_with(set())
        self.assertEqual("SKYRIM_OWNERSHIP_UNVERIFIED", result["reason"])
        self.assertFalse(result.get("verified", False))

    def test_soak_last_good_is_unchanged_after_lease_loss(self):
        profile = self.ctx.profile_dir
        profile.mkdir(exist_ok=True)
        modops.write_text(profile / "settings.ini", "LocalSaves=true\n")
        (self.mo2 / "mods" / "TestMod").mkdir()
        modops.write_text(profile / "modlist.txt", "+TestMod\n")
        last_good = profile / "modops-soak-good.json"
        last_good.write_bytes(b'{"enabled_mods":[]}')
        launcher = mock.Mock(return_value={"crashed": False, "process_alive": True, "verified": True})
        with mock.patch.object(modops_stability, "require_desktop_lease", side_effect=
                               modops_shared.DesktopLeaseError("revoked")), mock.patch.object(
                                   modops_stability, "triage_missing_crashlog") as triage:
            result = modops_stability.soak(self.ctx, minutes=1, launcher=launcher)
        self.assertEqual("UNRESOLVED", result["status"])
        self.assertEqual("DESKTOP_LEASE_LOST", result["result"]["reason"])
        self.assertEqual(result, modops.load_json(profile / "modops-soak.json"))
        self.assertEqual(b'{"enabled_mods":[]}', last_good.read_bytes())
        launcher.assert_called_once()
        triage.assert_not_called()


class LauncherBuildSmokeTests(unittest.TestCase):
    def test_launcher_compiles_with_csharp5_and_reports_commit_sha(self):
        build_ps1 = TOOLS_DIR / "launcher" / "build.ps1"
        sha = "86aaca5ca6d69cfab7a0a9fa7b41a0bb331d46ce"
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            exe = tmp_dir / "DragonBreak.exe"
            build = subprocess.run(
                ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(build_ps1),
                 "-CommitSha", sha, "-OutputFile", str(exe)],
                capture_output=True, text=True, check=False,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            self.assertEqual(build.returncode, 0, msg=build.stderr + "\n" + build.stdout)
            ver = subprocess.run(
                [str(exe), "--version"], capture_output=True, text=True, check=True,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            self.assertEqual(ver.stdout.strip(), sha)

            queue = tmp_dir / "queue"
            queue.mkdir()
            req = queue / "request"
            req.write_text("probe", encoding="utf-8")
            ps_script = tmp_dir / "check_service.ps1"
            ps_script.write_text(
                "param([string]$Exe, [string]$Queue, [string]$Repo)\n"
                "$ErrorActionPreference = 'Stop'\n"
                "$asm = [Reflection.Assembly]::LoadFrom($Exe)\n"
                "$flags = [Reflection.BindingFlags]'Instance,NonPublic,Public'\n"
                "$opt = [Activator]::CreateInstance($asm.GetType('DragonBreak.ServiceOptions', $true), $true)\n"
                "$opt.GetType().GetField('Queue', $flags).SetValue($opt, $Queue)\n"
                "$opt.GetType().GetField('Worktree', $flags).SetValue($opt, $Repo)\n"
                "$gate = [Activator]::CreateInstance($asm.GetType('DragonBreak.GoGate', $true), $true)\n"
                "$rType = $asm.GetType('DragonBreak.VerificationRunner', $true)\n"
                "$ctor = $rType.GetConstructors($flags)[0]\n"
                "$runner = $ctor.Invoke(@($opt, $gate, $null))\n"
                "$rType.GetMethod('Enable', $flags).Invoke($runner, @())\n"
                "$rType.GetMethod('Poll', $flags).Invoke($runner, @($true))\n"
                "$enabled = $rType.GetProperty('Enabled', $flags).GetValue($runner, $null)\n"
                "$stopped = $rType.GetProperty('StoppedByFile', $flags).GetValue($runner, $null)\n"
                "$holder = $asm.GetType('DragonBreak.GoGate', $true).GetProperty('Holder', $flags).GetValue($gate, $null)\n"
                "if ($enabled) { throw 'Runner stayed Enabled on revoked lease' }\n"
                "if (-not $stopped) { throw 'Runner did not set StoppedByFile' }\n"
                "if ($null -ne $holder) { throw \"Gate holder leaked: $holder\" }\n",
                encoding="utf-8",
                newline="\n",
            )
            env = _clear_dbw_env() | {"DBW_LEASE_RUN_ID": "revoked"}
            svc = subprocess.run(
                ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ps_script),
                 "-Exe", str(exe), "-Queue", str(queue), "-Repo", str(TOOLS_DIR.parent)],
                env=env, capture_output=True, text=True, check=False,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            self.assertEqual(svc.returncode, 0, msg=svc.stderr + "\n" + svc.stdout)
            self.assertTrue(req.is_file())
            log_text = (queue / "runner.log").read_text(encoding="utf-8-sig")
            self.assertIn("[runner] stopped", log_text)
            self.assertNotIn("[runner] run ", log_text)


if __name__ == "__main__":
    unittest.main()

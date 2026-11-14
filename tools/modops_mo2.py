#!/usr/bin/env python3
"""Inactive, independently authored stdlib client for MO2-ApI-Bridge 2.3.6.

Protocol provenance: https://github.com/Vhodnoylogin/MO2-ApI-Bridge,
runtime commit bf69132b9122f5d8a12de0396244525d4fc82580; inspected routes.py,
operations.py, base.py, services.py, reading.py, mods.py, loadorder.py, and
launch.py from the verified v2.3.6 archive. Upstream is MIT-licensed. This
module implements the public wire protocol independently; it does not port,
import, or execute upstream implementation code. Installation retains every
shipped file, including upstream's LICENSE and both README files.

MO2Bridge requires an expected instance/profile and a local plain 32-hex token
file. session/mods/plugins/profiles/operations return checked server dictionaries.
The six write methods require a caller-supplied operation_id. priority/run also
require allow_destructive=True. Verified writes add a readback dictionary whose
mods/plugins/procs entries are the corresponding complete GET responses.

There is deliberately no automatic POST retry. BridgeUncertain and BridgeFailed
carry operation_id, identifier, caller_run_id, and the last correlated record for
explicit recovery. Failed includes terminal/partial outcomes and readback mismatch;
uncertain includes unreadable replies or lost identity. Never log record blindly:
it is untrusted server data. Reuse the original body, operation_id, caller_run_id,
and expected_boot_id; a missing record never authorizes a fresh launch.
GETs use timeout; POSTs use the remaining operation deadline (150 s by default,
past upstream's 120 s wait). run(wait=True) reserves process_timeout plus 30 s.
Pending operation polling does not queue profile reads on MO2's busy main thread;
identity is checked before submission and after completion.
The release version/hash below are the single provisioning pin, not catalogue settings.

Identity bracketing detects, but cannot atomically prevent, mid-flight profile
switches in upstream toggle/priority/refresh: those native operations do not call
ctx.expected(body). Other listed writes do. No native/live-MO2 qualification is
implied by this client or by its offline tests. Nothing imports this module into
the live go/write_profile path; local installation is an explicit separate API.
"""
from __future__ import annotations

import contextlib
import ctypes
import hashlib
import http.client
import ipaddress
import json
import math
import os
import re
import shutil
import stat
import sys
import tempfile
import threading
import time
import urllib.parse
import uuid
import zipfile
from pathlib import Path

import modops
from modops_shared import inherited_temp_dir

BRIDGE_SHA256 = "2b963bfee092db0c8e745932043e74b574070cd8d67a5ac7275d3e91d0abe35e"
BRIDGE_VERSION = "2.3.6"
_OPERATION_MARGIN = 30.0
MAX_JSON = 8 * 1024 * 1024
_DANGER = "yes-I-read-the-docs-and-accept-irreversible-changes"
_WRITE_ROUTES = frozenset({"/toggle", "/plugins/state", "/plugins/order",
                           "/mods/priority", "/refresh", "/run"})


class BridgeError(modops.ModopsError):
    """Invalid request, unavailable response, or failed verification; no raw replies."""


class _MutationOutcome(BridgeError):
    def __init__(self, operation_id, *, identifier=None, caller_run_id=None, record=None):
        self.operation_id = operation_id
        self.identifier = identifier
        self.caller_run_id = caller_run_id
        self.record = record
        super().__init__(self._message + "; recover using the original operation_id, "
                         "caller_run_id, body, and pinned boot")


class BridgeUncertain(_MutationOutcome):
    """A sent mutation may have executed; do not automatically replay."""

    _message = "Bridge outcome uncertain"


class BridgeFailed(_MutationOutcome):
    """Correlated terminal failure/partial outcome or failed state verification."""

    _message = "Bridge mutation failed or requires reconciliation"


class _ResponseFailure(BridgeError):
    pass


class _TransportFailure(BridgeError):
    pass


class _IdentityFailure(BridgeError):
    pass


class _Deadline(BridgeError):
    pass


def _text(value, label, *, maximum=None, empty=False):
    if (not isinstance(value, str) or (not value and not empty) or "\x00" in value
            or (maximum is not None and len(value) > maximum)):
        raise BridgeError("Invalid " + label)
    return value


def _positive(value, label):
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        raise BridgeError("Invalid " + label) from None
    if isinstance(value, bool) or not math.isfinite(number) or number <= 0:
        raise BridgeError("Invalid " + label)
    return number


def _integer(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _unique_json(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def _invalid_constant(_):
    raise ValueError("non-finite JSON number")


class MO2Bridge:
    """Authenticated numeric-loopback protocol client; serialized per client instance."""

    def __init__(self, token_file, *, expected_instance, expected_profile,
                 expected_boot_id=None, base_url="http://127.0.0.1:8930", timeout=5.0,
                 operation_timeout=150.0, poll_interval=0.05, caller_run_id=None):
        self.expected_instance = _text(expected_instance, "expected instance", maximum=200)
        self.expected_profile = _text(expected_profile, "expected profile", maximum=200)
        self.expected_boot_id = (None if expected_boot_id is None else
                                 _text(expected_boot_id, "expected boot", maximum=200))
        self.caller_run_id = (_text(caller_run_id, "caller run ID", maximum=200)
                              if caller_run_id is not None else uuid.uuid4().hex)
        self.timeout = _positive(timeout, "HTTP timeout")
        self.operation_timeout = _positive(operation_timeout, "operation timeout")
        self.poll_interval = _positive(poll_interval, "poll interval")
        self._host, self._port = self._endpoint(base_url)
        try:
            with Path(token_file).open("rb") as stream:
                raw = stream.read(257)
            if len(raw) > 256:
                raise ValueError
            token = raw.strip().decode("ascii")
            if re.fullmatch(r"[0-9a-fA-F]{32}", token) is None:
                raise ValueError
        except (OSError, ValueError, TypeError, UnicodeError):
            raise BridgeError("Cannot read a valid bridge token file") from None
        self._token = token
        self._lock = threading.RLock()
        self._requests = {}

    @staticmethod
    def _endpoint(base_url):
        try:
            if (not isinstance(base_url, str) or any(c.isspace() for c in base_url)
                    or any(c in base_url for c in "?#\\")):
                raise ValueError
            url = urllib.parse.urlsplit(base_url)
            if (url.scheme != "http" or not url.netloc or url.username is not None
                    or url.password is not None or url.path not in ("", "/")
                    or url.query or url.fragment or not url.hostname or "%" in url.hostname):
                raise ValueError
            address = ipaddress.ip_address(url.hostname)
            port = url.port if url.port is not None else 80
            if not address.is_loopback or not 1 <= port <= 65535:
                raise ValueError
            return str(address), port
        except (ValueError, TypeError):
            raise BridgeError("Bridge URL must be HTTP on numeric loopback with a root path") from None

    @staticmethod
    def _remaining(deadline):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise _Deadline("Bridge deadline expired")
        return remaining

    def _http(self, method, route, body=None, *, deadline=None):
        # HTTPConnection does not consult proxy environment variables or follow redirects.
        end = (deadline if method == "POST" and deadline is not None
               else time.monotonic() + self.timeout)
        if deadline is not None:
            end = min(end, deadline)
        connection = http.client.HTTPConnection(self._host, self._port,
                                                timeout=self._remaining(end))
        response = None
        try:
            headers = {"X-Token": self._token, "Accept": "application/json",
                       "Connection": "close"}
            if body is not None:
                headers["Content-Type"] = "application/json; charset=utf-8"
            connection.request(method, route, body=body, headers=headers)
            sock = connection.sock
            if sock is not None:
                sock.settimeout(self._remaining(end))
            response = connection.getresponse()
            if method != "POST" and response.status != 200:
                # A GET 202/job is not a usable read. Never surface untrusted text.
                raise _ResponseFailure("Bridge read unavailable (status %d)" % response.status)
            length = response.getheader("Content-Length")
            if length is not None:
                try:
                    if not length.isascii() or not length.isdecimal() or int(length) > MAX_JSON:
                        raise ValueError
                except ValueError:
                    raise _ResponseFailure("Invalid or oversized bridge response") from None
            chunks, size = [], 0
            while not response.isclosed():
                if sock is not None:
                    sock.settimeout(self._remaining(end))
                chunk = response.read1(min(65536, MAX_JSON + 1 - size))
                if not chunk:
                    break
                chunks.append(chunk)
                size += len(chunk)
                if size > MAX_JSON:
                    raise _ResponseFailure("Oversized bridge response")
            self._remaining(end)
            if length is not None and size != int(length):
                raise _ResponseFailure("Truncated bridge response")
            try:
                data = json.loads(b"".join(chunks).decode("utf-8"),
                                  object_pairs_hook=_unique_json,
                                  parse_constant=_invalid_constant)
            except (ValueError, UnicodeError, RecursionError):
                raise _ResponseFailure("Malformed bridge JSON response") from None
            if not isinstance(data, dict):
                raise _ResponseFailure("Bridge response is not an object")
            return response.status, data
        except (OSError, http.client.HTTPException):
            raise _TransportFailure("Bridge transport failed") from None
        finally:
            try:
                if response is not None:
                    response.close()
            finally:
                connection.close()

    def _boot(self, result, *, required=False):
        if "serverBootId" not in result and not required:
            return
        value = result.get("serverBootId")
        if not isinstance(value, str) or not value or value != self.expected_boot_id:
            raise _IdentityFailure("Bridge server boot changed or is invalid")

    def _identity(self, *, deadline=None):
        _, session = self._http("GET", "/session", deadline=deadline)
        boot = session.get("serverBootId")
        if (not isinstance(boot, str) or not boot or len(boot) > 200
                or session.get("instanceId") != self.expected_instance
                or session.get("bridgeVersion") != BRIDGE_VERSION):
            raise _IdentityFailure("Bridge instance, boot, or protocol version mismatch")
        if self.expected_boot_id is not None and boot != self.expected_boot_id:
            raise _IdentityFailure("Bridge server boot changed")
        _, profiles = self._http("GET", "/profiles", deadline=deadline)
        self._profile(profiles)
        # Do not pin a boot until both instance and selected profile are verified.
        if self.expected_boot_id is None:
            self.expected_boot_id = boot
        self._boot(session, required=True)
        self._boot(profiles)

    def _profile(self, result):
        names = result.get("profiles")
        if (result.get("current") != self.expected_profile or not isinstance(names, list)
                or any(not isinstance(name, str) for name in names)
                or self.expected_profile not in names):
            raise _IdentityFailure("Bridge selected profile mismatch or invalid profile list")

    def _read(self, route, *, deadline=None):
        with self._lock:
            self._identity(deadline=deadline)
            _, result = self._http("GET", route, deadline=deadline)
            self._boot(result)
            if route == "/session":
                if (result.get("instanceId") != self.expected_instance
                        or result.get("bridgeVersion") != BRIDGE_VERSION):
                    raise _IdentityFailure("Bridge session mismatch")
                self._boot(result, required=True)
            elif route == "/profiles":
                self._profile(result)
            elif route == "/mods":
                self._rows(result, "mods", "mod")
            elif route == "/plugins":
                self._rows(result, "plugins", "plugin")
            self._identity(deadline=deadline)
            return result

    @staticmethod
    def _rows(result, collection, name_key):
        rows = result.get(collection)
        count = result.get("count")
        if (not isinstance(rows, list) or not _integer(count) or count != len(rows)):
            raise BridgeError("Malformed bridge state list")
        names, priorities = set(), []
        for row in rows:
            if not isinstance(row, dict):
                raise BridgeError("Malformed bridge state row")
            name, priority = row.get(name_key), row.get("priority")
            if (not isinstance(name, str) or not name or "\x00" in name
                    or name.casefold() in names or not _integer(priority)
                    or not isinstance(row.get("active"), bool)):
                raise BridgeError("Invalid or ambiguous bridge state row")
            names.add(name.casefold())
            priorities.append(priority)
        if collection == "mods" and [r["priority"] for r in rows] != sorted(priorities):
            raise BridgeError("Bridge mods are not in priority order")
        return rows

    def session(self):
        """Read /session with selected-profile and pinned-boot bracketing."""
        return self._read("/session")

    def mods(self):
        """Read /mods; the returned array is low-to-high mod priority."""
        return self._read("/mods")

    def plugins(self):
        """Read /plugins; its array is NOT necessarily full priority order."""
        return self._read("/plugins")

    def profiles(self):
        """Read /profiles, requiring the caller's selected profile."""
        return self._read("/profiles")

    def operations(self, identifier):
        """Inspect this run's boot-scoped record without blocking pending jobs on profiles."""
        _text(identifier, "operation record identifier", maximum=500)
        with self._lock:
            if self.expected_boot_id is None:
                self._identity()
            result = self._operation(identifier)
            if result["terminal"]:
                self._identity()
            return result

    def _operation(self, identifier, *, deadline=None, route=None, operation_id=None):
        _, result = self._http("GET", "/operations?" + urllib.parse.urlencode({"id": identifier}),
                               deadline=deadline)
        self._boot(result, required=True)
        self._record(result, route=route, operation_id=operation_id, identifier=identifier)
        return result

    def _record(self, record, *, route=None, operation_id=None, identifier=None):
        if not isinstance(record, dict):
            raise BridgeError("Missing bridge operation record")
        key = record.get("id")
        prefix = self.expected_boot_id + ":"
        if (not isinstance(key, str) or not key.startswith(prefix) or len(key) <= len(prefix)
                or (identifier is not None and key != identifier)
                or record.get("route") not in _WRITE_ROUTES
                or (route is not None and record.get("route") != route)
                or record.get("callerRunId") != self.caller_run_id
                or not isinstance(record.get("operationId"), str)
                or not record["operationId"]
                or (operation_id is not None and record["operationId"] != operation_id)
                or not isinstance(record.get("terminal"), bool)
                or not isinstance(record.get("state"), str)):
            raise BridgeError("Bridge operation correlation mismatch")
        self._boot(record)
        if record["terminal"]:
            if not _integer(record.get("httpStatus")) or not isinstance(record.get("result"), dict):
                raise BridgeError("Malformed terminal bridge operation")
        elif record["state"] in ("succeeded", "refused", "failed"):
            raise BridgeError("Inconsistent pending bridge operation")
        return key

    @staticmethod
    def _successful(result):
        if (result.get("applied") is not True or result.get("failed")
                or result.get("partial") or result.get("reconciliationRequired")
                or result.get("refused") or result.get("error")):
            raise BridgeError("Bridge mutation refused, failed, or requires reconciliation")

    def _terminal(self, record, *, response=None):
        if record["state"] != "succeeded" or record["httpStatus"] != 200:
            raise BridgeError("Bridge operation did not succeed")
        original = record["result"]
        self._boot(original)
        self._successful(original)
        if response is not None:
            if any(key not in response or response[key] != value for key, value in original.items()):
                raise BridgeError("Bridge result and operation record disagree")
            self._successful(response)
            return dict(response)
        return dict(original, operation=record, serverBootId=self.expected_boot_id)

    def _mutate(self, route, values, operation_id, verify, *, operation_timeout=None):
        operation_id = _text(operation_id, "operation ID", maximum=200)
        deadline = time.monotonic() + (self.operation_timeout if operation_timeout is None
                                      else operation_timeout)
        self._identity(deadline=deadline)
        body = dict(values, expectedServerBootId=self.expected_boot_id,
                    expectedInstance=self.expected_instance, expectedProfile=self.expected_profile,
                    callerRunId=self.caller_run_id, operationId=operation_id)
        try:
            encoded = json.dumps(body, ensure_ascii=False, allow_nan=False,
                                 sort_keys=True, separators=(",", ":")).encode("utf-8")
        except (ValueError, TypeError, UnicodeError):
            raise BridgeError("Invalid bridge request body") from None
        if len(encoded) > MAX_JSON:
            raise BridgeError("Oversized bridge request body")
        retry_key = (route, operation_id)
        previous = self._requests.get(retry_key)
        if previous is not None and previous != encoded:
            raise BridgeError("Operation ID already belongs to a different request body")
        self._requests[retry_key] = encoded
        identifier, record = None, None
        try:
            # Exactly one POST per explicit public method call, even after a dropped reply.
            status, response = self._http("POST", route, encoded, deadline=deadline)
            self._boot(response, required=True)
            candidate = response.get("operation")
            identifier = self._record(candidate, route=route, operation_id=operation_id)
            record = candidate
            if status == 202:
                if response.get("pending") is not True or record["terminal"]:
                    raise BridgeError("Malformed pending bridge response")
                while True:
                    time.sleep(min(self.poll_interval, self._remaining(deadline)))
                    record = self._operation(identifier, deadline=deadline, route=route,
                                             operation_id=operation_id)
                    if record["terminal"]:
                        result = self._terminal(record)
                        break
            else:
                if not record["terminal"] or response.get("pending"):
                    raise BridgeError("Nonterminal bridge response is not success")
                if record["httpStatus"] != status:
                    raise BridgeError("Bridge HTTP status and operation record disagree")
                result = self._terminal(record, response=response)
            self._identity(deadline=deadline)
            result["readback"] = verify(result, deadline)
            self._identity(deadline=deadline)
            return result
        except (_TransportFailure, _Deadline, _IdentityFailure, _ResponseFailure):
            raise BridgeUncertain(operation_id, identifier=identifier, record=record,
                                  caller_run_id=self.caller_run_id) from None
        except BridgeError:
            outcome = BridgeFailed if record is not None and record["terminal"] else BridgeUncertain
            raise outcome(operation_id, identifier=identifier, record=record,
                          caller_run_id=self.caller_run_id) from None

    @staticmethod
    def _snapshot(result, collection, name_key):
        rows = result[collection]
        return ([row[name_key] for row in sorted(rows, key=lambda row: row["priority"])],
                {row[name_key]: row["active"] for row in rows},
                {row[name_key]: row["priority"] for row in rows})

    def toggle(self, mod, active, *, operation_id):
        """Set one mod's activation, verifying all other activations and mod order."""
        _text(mod, "mod name")
        if not isinstance(active, bool):
            raise BridgeError("Mod activation must be boolean")
        with self._lock:
            before = self._snapshot(self.mods(), "mods", "mod")
            if mod not in before[1]:
                raise BridgeError("Requested mod is not present")
            expected = dict(before[1], **{mod: active})

            def verify(_, deadline):
                data = self._read("/mods", deadline=deadline)
                after = self._snapshot(data, "mods", "mod")
                if after[0] != before[0] or after[1] != expected:
                    raise BridgeError("Mod activation readback mismatch")
                return {"mods": data}

            return self._mutate("/toggle", {"mod": mod, "active": active}, operation_id, verify)

    def plugin_state(self, states, *, operation_id):
        """Apply {filename: bool}, preserving other flags and full priority order."""
        if not isinstance(states, dict) or not states:
            raise BridgeError("Plugin states must be a nonempty dictionary")
        states = dict(states)
        for name, active in states.items():
            _text(name, "plugin name")
            if not isinstance(active, bool):
                raise BridgeError("Plugin activation must be boolean")
        with self._lock:
            before = self._snapshot(self.plugins(), "plugins", "plugin")
            if not states.keys() <= before[1].keys():
                raise BridgeError("Requested plugin is not present")
            expected = dict(before[1], **states)

            def verify(_, deadline):
                data = self._read("/plugins", deadline=deadline)
                after = self._snapshot(data, "plugins", "plugin")
                if after[0] != before[0] or after[1] != expected:
                    raise BridgeError("Plugin activation readback mismatch")
                return {"plugins": data}

            return self._mutate("/plugins/state", {"set": states, "apply": True},
                                operation_id, verify)

    def plugin_order(self, order, *, operation_id):
        """Apply a complete order including inactive plugins, preserving every flag."""
        if not isinstance(order, (list, tuple)) or not order:
            raise BridgeError("Plugin order must be a nonempty sequence")
        order = list(order)
        for name in order:
            _text(name, "plugin name")
        if len({name.casefold() for name in order}) != len(order):
            raise BridgeError("Plugin order contains duplicates")
        with self._lock:
            before = self._snapshot(self.plugins(), "plugins", "plugin")
            if set(order) != set(before[0]):
                raise BridgeError("Plugin order must include all known plugins, including inactive ones")

            def verify(_, deadline):
                data = self._read("/plugins", deadline=deadline)
                after = self._snapshot(data, "plugins", "plugin")
                if after[0] != order or after[1] != before[1]:
                    raise BridgeError("Plugin order readback mismatch")
                return {"plugins": data}

            return self._mutate("/plugins/order", {"order": order, "apply": True},
                                operation_id, verify)

    def mod_priority(self, mod, priority, *, operation_id, allow_destructive=False):
        """Move one mod, preserving all activations and other mods' relative order."""
        if allow_destructive is not True:
            raise BridgeError("Mod priority requires explicit destructive-operation consent")
        _text(mod, "mod name")
        if not _integer(priority) or priority < 0:
            raise BridgeError("Mod priority must be a nonnegative integer")
        with self._lock:
            before = self._snapshot(self.mods(), "mods", "mod")
            if mod not in before[1]:
                raise BridgeError("Requested mod is not present")

            def verify(_, deadline):
                data = self._read("/mods", deadline=deadline)
                after = self._snapshot(data, "mods", "mod")
                if (after[1] != before[1] or after[2].get(mod) != priority
                        or [name for name in after[0] if name != mod]
                        != [name for name in before[0] if name != mod]):
                    raise BridgeError("Mod priority readback mismatch")
                return {"mods": data}

            return self._mutate("/mods/priority", {"mod": mod, "priority": priority,
                                                 "iUnderstandTheRisk": _DANGER},
                                operation_id, verify)

    def refresh(self, *, operation_id):
        """Refresh MO2 and read both new lists; membership may legitimately change."""
        with self._lock:
            def verify(result, deadline):
                if result.get("refreshed") is not True:
                    raise BridgeError("Bridge did not confirm refresh")
                return {"mods": self._read("/mods", deadline=deadline),
                        "plugins": self._read("/plugins", deadline=deadline)}

            return self._mutate("/refresh", {}, operation_id, verify)

    def run(self, binary, argv=(), *, operation_id, cwd="", wait=False,
            process_timeout=60.0, allow_destructive=False):
        """Launch a registered MO2 name once and verify its boot-scoped process record.

        A successful bridge launch is not successful tool output. For wait=True,
        a null exit remains null and readback.completed is False (not completion).
        Waiting derives an operation budget of at least process_timeout + 30 s.
        """
        if allow_destructive is not True:
            raise BridgeError("Process launch requires explicit destructive-operation consent")
        _text(binary, "registered binary name")
        if any(character in binary for character in "/\\") or re.match(r"^[A-Za-z]:", binary):
            raise BridgeError("Binary must be a registered MO2 name, not a path")
        if not isinstance(argv, (list, tuple)):
            raise BridgeError("argv must be a sequence of raw argument strings")
        argv = list(argv)
        for value in argv:
            _text(value, "raw process argument", empty=True)
        _text(cwd, "process working directory", empty=True)
        if not isinstance(wait, bool):
            raise BridgeError("Process wait must be boolean")
        process_timeout = _positive(process_timeout, "process timeout")
        if process_timeout > ((1 << 32) - 2) / 1000:
            raise BridgeError("Process timeout exceeds the upstream limit")
        with self._lock:
            def verify(result, deadline):
                key, pid = result.get("key"), result.get("pid")
                prefix = self.expected_boot_id + ":"
                if (result.get("started") is not True or not _integer(pid) or pid <= 0
                        or not isinstance(key, str) or not key.startswith(prefix)
                        or len(key) <= len(prefix)):
                    raise BridgeError("Bridge did not verify a started process")
                if wait and "exit" not in result:
                    raise BridgeError("Bridge omitted the requested wait outcome")
                exit_code = result.get("exit")
                if exit_code is not None and not _integer(exit_code):
                    raise BridgeError("Invalid process exit outcome")
                data = self._read("/procs", deadline=deadline)
                self._boot(data, required=True)
                rows = data.get("procs")
                if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
                    raise BridgeError("Malformed bridge process list")
                matches = [row for row in rows if row.get("key") == key]
                if (len(matches) != 1 or not _integer(matches[0].get("pid"))
                        or matches[0]["pid"] != pid
                        or (exit_code is not None and matches[0].get("exit") != exit_code)):
                    raise BridgeError("Bridge process identity readback mismatch")
                return {"procs": data, "waitRequested": wait,
                        "completed": wait and exit_code is not None}

            return self._mutate("/run", {"binary": binary, "argv": argv, "cwd": cwd,
                                         "wait": wait, "timeout": process_timeout,
                                         "iUnderstandTheRisk": _DANGER}, operation_id, verify,
                                operation_timeout=max(self.operation_timeout,
                                                      process_timeout + _OPERATION_MARGIN)
                                if wait else None)




# Installation is explicit, local-only, hash-pinned, and never starts MO2 or Python.
_MAX_MEMBERS = 4096
_MAX_UNPACKED = 64 * 1024 * 1024
_REPARSE = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
_RESERVED = re.compile(r"(?:CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|COM[1-9¹²³]|LPT[1-9¹²³])(?:\..*)?",
                       re.IGNORECASE)


def _absolute_path(value):
    try:
        raw = os.fspath(value)
        if not isinstance(raw, str) or raw.startswith(("\\\\", "//")):
            raise BridgeError("Installation paths must be local, not UNC/network paths")
        return Path(os.path.abspath(raw))
    except (TypeError, ValueError, OSError):
        raise BridgeError("Invalid local installation path") from None


def _no_links(path):
    # lstat, not resolve: resolving first would hide a junction in the target chain.
    for candidate in reversed((path, *path.parents)):
        try:
            info = candidate.lstat()
        except FileNotFoundError:
            continue
        except OSError:
            raise BridgeError("Cannot inspect local installation path") from None
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & _REPARSE:
            raise BridgeError("Symlink or junction in local installation path")


def _destination(mo2_root):
    root = _absolute_path(mo2_root)
    _no_links(root)
    if not root.is_dir():
        raise BridgeError("MO2 root must be an existing directory")
    plugins = root / "plugins"
    target = plugins / "mo2aibridge"
    _no_links(target)
    if os.path.lexists(target):
        raise BridgeError("Bridge plugin destination already exists; refusing overwrite")
    if plugins.exists() and not plugins.is_dir():
        raise BridgeError("MO2 plugins path is not a directory")
    return plugins, target


def _members(package):
    entries = package.infolist()
    if not entries or len(entries) > _MAX_MEMBERS:
        raise BridgeError("Invalid bridge archive member count")
    seen, files, directories, unpacked = set(), set(), set(), 0
    output = []
    for member in entries:
        name = member.filename
        if (member.orig_filename != name or not name or "\\" in name
                or any(ord(character) < 32 for character in name)):
            raise BridgeError("Unsafe bridge archive member")
        is_dir = member.is_dir()
        parts = (name[:-1] if is_dir else name).split("/")
        if not parts or parts[0] != "mo2aibridge":
            raise BridgeError("Bridge archive has an unexpected package root")
        for part in parts:
            if (not part or part in (".", "..") or part[-1:] in (" ", ".")
                    or any(character in part for character in ':*?"<>|')
                    or _RESERVED.fullmatch(part)):
                raise BridgeError("Unsafe bridge archive member path")
        key = "/".join(parts).casefold()
        if key in seen:
            raise BridgeError("Duplicate bridge archive member")
        seen.add(key)
        mode = member.external_attr >> 16
        kind = stat.S_IFMT(mode)
        if (kind not in (0, stat.S_IFDIR if is_dir else stat.S_IFREG)
                or member.external_attr & _REPARSE or member.flag_bits & 1):
            raise BridgeError("Link, special, or encrypted bridge archive member")
        if is_dir:
            if member.file_size:
                raise BridgeError("Invalid bridge archive directory")
            directories.add(key)
        else:
            if len(parts) < 2 or member.file_size < 0:
                raise BridgeError("Invalid bridge archive file")
            files.add(key)
            unpacked += member.file_size
            if unpacked > _MAX_UNPACKED:
                raise BridgeError("Bridge archive exceeds extraction limit")
            output.append((member, parts))
        directories.update("/".join(parts[:index]).casefold() for index in range(1, len(parts)))
    if not output or files & directories:
        raise BridgeError("Bridge archive contains conflicting paths or no files")
    return sorted(output, key=lambda item: item[0].filename)


@contextlib.contextmanager
def _verified_archive(archive):
    source = _absolute_path(archive)
    _no_links(source)
    with contextlib.ExitStack() as resources:
        try:
            stream = resources.enter_context(source.open("rb"))
            if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                raise BridgeError("Bridge archive must be a local regular file")
            digest = hashlib.sha256()
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
            if digest.hexdigest() != BRIDGE_SHA256:
                raise BridgeError("Bridge archive SHA256 does not match the pinned release")
            stream.seek(0)
            package = resources.enter_context(zipfile.ZipFile(stream))
            members = _members(package)
        except (OSError, ValueError, zipfile.BadZipFile, zipfile.LargeZipFile, NotImplementedError,
                RuntimeError, EOFError):
            raise BridgeError("Cannot read the verified local bridge archive") from None
        # Caller-side installation errors are not archive-open/verification errors.
        yield package, members


def bridge_install_plan(archive, mo2_root):
    """Verify a local pinned ZIP and return absolute target FILE paths; write nothing."""
    with _verified_archive(archive) as (_, members):
        plugins, _ = _destination(mo2_root)
        return [str(plugins.joinpath(*parts)) for _, parts in members]


def _publish_new(source, target):
    # Windows rename refuses an existing destination atomically. POSIX plain rename
    # can replace an empty directory, so use its explicit no-replace primitive.
    if os.name == "nt":
        os.rename(source, target)
        return
    libc = ctypes.CDLL(None, use_errno=True)
    if sys.platform.startswith("linux"):
        rename = getattr(libc, "renameat2", None)
        if rename is None:
            raise BridgeError("Atomic no-overwrite installation is unavailable")
        rename.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p,
                           ctypes.c_uint]
        rename.restype = ctypes.c_int
        result = rename(-100, os.fsencode(source), -100, os.fsencode(target), 1)
    elif sys.platform == "darwin":
        rename = getattr(libc, "renamex_np", None)
        if rename is None:
            raise BridgeError("Atomic no-overwrite installation is unavailable")
        rename.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint]
        rename.restype = ctypes.c_int
        result = rename(os.fsencode(source), os.fsencode(target), 4)
    else:
        raise BridgeError("Atomic no-overwrite installation is unavailable")
    if result != 0:
        raise BridgeError("Cannot publish bridge package without overwriting a destination")


def install_bridge(archive, mo2_root):
    """Stage a pinned local package, then atomically publish a new plugin directory.

    No downloads, code execution, overwrite, launch, or live-caller integration.
    Shipped LICENSE/readmes/locales and all other regular files retain exact bytes.
    """
    with _verified_archive(archive) as (package, members):
        plugins, target = _destination(mo2_root)
        paths = [str(plugins.joinpath(*parts)) for _, parts in members]
        stages = contextlib.ExitStack()
        try:
            plugins.mkdir(exist_ok=True)
            _no_links(target)
            staging = stages.enter_context(inherited_temp_dir(plugins, ".mo2aibridge-"))
            for member, parts in members:
                output = staging.joinpath(*parts)
                output.parent.mkdir(parents=True, exist_ok=True)
                with package.open(member, "r") as source, output.open("xb") as destination:
                    copied = 0
                    while True:
                        chunk = source.read(min(65536, member.file_size + 1 - copied))
                        if not chunk:
                            break
                        copied += len(chunk)
                        if copied > member.file_size:
                            raise BridgeError("Bridge archive member exceeds its declared size")
                        destination.write(chunk)
                    if copied != member.file_size:
                        raise BridgeError("Truncated bridge archive member")
                    destination.flush()
                    os.fsync(destination.fileno())
            _destination(mo2_root)
            _publish_new(staging / "mo2aibridge", target)
            return paths
        except (OSError, zipfile.BadZipFile, NotImplementedError, RuntimeError, EOFError):
            raise BridgeError("Cannot safely install local bridge package") from None
        finally:
            stages.close()

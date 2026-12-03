#!/usr/bin/env python3
"""Inactive, independently authored stdlib client for MO2-ApI-Bridge 2.3.6."""
from __future__ import annotations
import contextlib, http.client, ipaddress, json, math, os, re, stat, threading, time, urllib.parse, uuid, zipfile
from pathlib import Path
import modops
from modops_shared import hash_file, inherited_temp_dir
BRIDGE_SHA256 = "2b963bfee092db0c8e745932043e74b574070cd8d67a5ac7275d3e91d0abe35e"
BRIDGE_VERSION, _OPERATION_MARGIN, MAX_JSON = "2.3.6", 30.0, 8 * 1024 * 1024
_DANGER = "yes-I-read-the-docs-and-accept-irreversible-changes"
_WRITE_ROUTES = frozenset({"/toggle", "/plugins/state", "/plugins/order", "/mods/priority", "/refresh", "/run"})
class BridgeError(modops.ModopsError):
    """Invalid request, unavailable response, or failed verification; no raw replies."""
def _need(cond, msg, exc=BridgeError):
    if not cond: raise exc(msg)
class _MutationOutcome(BridgeError):
    def __init__(self, operation_id, *, identifier=None, caller_run_id=None, record=None):
        self.operation_id, self.identifier, self.caller_run_id, self.record = operation_id, identifier, caller_run_id, record
        super().__init__(self._message + "; recover using the original operation_id, caller_run_id, body, and pinned boot")
class BridgeUncertain(_MutationOutcome):
    _message = "Bridge outcome uncertain"
class BridgeFailed(_MutationOutcome):
    _message = "Bridge mutation failed or requires reconciliation"
class _ResponseFailure(BridgeError): pass
class _TransportFailure(BridgeError): pass
class _IdentityFailure(BridgeError): pass
class _Deadline(BridgeError): pass
def _text(value, label, *, maximum=None, empty=False):
    _need(isinstance(value, str) and (value or empty) and "\x00" not in value and (maximum is None or len(value) <= maximum), "Invalid " + label)
    return value
def _positive(value, label):
    try: number = float(value)
    except (TypeError, ValueError, OverflowError): raise BridgeError("Invalid " + label) from None
    _need(not isinstance(value, bool) and math.isfinite(number) and number > 0, "Invalid " + label)
    return number
def _integer(value): return isinstance(value, int) and not isinstance(value, bool)
def _unique_json(pairs):
    result = {}
    for k, v in pairs:
        _need(k not in result, "duplicate JSON key", ValueError)
        result[k] = v
    return result
def _invalid_constant(_): raise ValueError("non-finite JSON number")
class MO2Bridge:
    """Authenticated numeric-loopback protocol client; serialized per client instance."""
    def __init__(self, token_file, *, expected_instance, expected_profile, expected_boot_id=None, base_url="http://127.0.0.1:8930", timeout=5.0, operation_timeout=150.0, poll_interval=0.05, caller_run_id=None):
        self.expected_instance = _text(expected_instance, "expected instance", maximum=200)
        self.expected_profile = _text(expected_profile, "expected profile", maximum=200)
        self.expected_boot_id = None if expected_boot_id is None else _text(expected_boot_id, "expected boot", maximum=200)
        self.caller_run_id = _text(caller_run_id, "caller run ID", maximum=200) if caller_run_id is not None else uuid.uuid4().hex
        self.timeout, self.operation_timeout, self.poll_interval = _positive(timeout, "HTTP timeout"), _positive(operation_timeout, "operation timeout"), _positive(poll_interval, "poll interval")
        self._host, self._port = self._endpoint(base_url)
        try:
            with Path(token_file).open("rb") as stream: raw = stream.read(257)
            _need(len(raw) <= 256 and re.fullmatch(r"[0-9a-fA-F]{32}", token := raw.strip().decode("ascii")) is not None, "token", ValueError)
        except (OSError, ValueError, TypeError, UnicodeError): raise BridgeError("Cannot read a valid bridge token file") from None
        self._token, self._lock, self._requests = token, threading.RLock(), {}
    @staticmethod
    def _endpoint(base_url):
        try:
            _need(isinstance(base_url, str) and not any(c.isspace() for c in base_url) and not any(c in base_url for c in "?#\\"), "url", ValueError)
            url = urllib.parse.urlsplit(base_url)
            _need(url.scheme == "http" and url.netloc and url.username is None and url.password is None and url.path in ("", "/") and not url.query and not url.fragment and url.hostname and "%" not in url.hostname, "url", ValueError)
            address, port = ipaddress.ip_address(url.hostname), url.port if url.port is not None else 80
            _need(address.is_loopback and 1 <= port <= 65535, "url", ValueError)
            return str(address), port
        except (ValueError, TypeError): raise BridgeError("Bridge URL must be HTTP on numeric loopback with a root path") from None
    @staticmethod
    def _remaining(deadline):
        _need((rem := deadline - time.monotonic()) > 0, "Bridge deadline expired", _Deadline)
        return rem
    def _http(self, method, route, body=None, *, deadline=None):
        end = deadline if method == "POST" and deadline is not None else time.monotonic() + self.timeout
        if deadline is not None: end = min(end, deadline)
        conn, resp = http.client.HTTPConnection(self._host, self._port, timeout=self._remaining(end)), None
        try:
            headers = {"X-Token": self._token, "Accept": "application/json", "Connection": "close"}
            if body is not None: headers["Content-Type"] = "application/json; charset=utf-8"
            conn.request(method, route, body=body, headers=headers)
            if (sock := conn.sock) is not None: sock.settimeout(self._remaining(end))
            resp = conn.getresponse()
            if method != "POST" and resp.status != 200: raise _ResponseFailure("Bridge read unavailable (status %d)" % resp.status)
            if (length := resp.getheader("Content-Length")) is not None: _need(length.isascii() and length.isdecimal() and int(length) <= MAX_JSON, "Invalid or oversized bridge response", _ResponseFailure)
            chunks, size = [], 0
            while not resp.isclosed():
                if sock is not None: sock.settimeout(self._remaining(end))
                if not (chunk := resp.read1(min(65536, MAX_JSON + 1 - size))): break
                chunks.append(chunk)
                _need((size := size + len(chunk)) <= MAX_JSON, "Oversized bridge response", _ResponseFailure)
            self._remaining(end)
            _need(length is None or size == int(length), "Truncated bridge response", _ResponseFailure)
            try: data = json.loads(b"".join(chunks).decode("utf-8"), object_pairs_hook=_unique_json, parse_constant=_invalid_constant)
            except (ValueError, UnicodeError, RecursionError): raise _ResponseFailure("Malformed bridge JSON response") from None
            _need(isinstance(data, dict), "Bridge response is not an object", _ResponseFailure)
            return resp.status, data
        except (OSError, http.client.HTTPException): raise _TransportFailure("Bridge transport failed") from None
        finally:
            try:
                if resp is not None: resp.close()
            finally: conn.close()
    def _boot(self, result, *, required=False):
        if "serverBootId" not in result and not required: return
        val = result.get("serverBootId")
        _need(isinstance(val, str) and bool(val) and val == self.expected_boot_id, "Bridge server boot changed or is invalid", _IdentityFailure)
    def _identity(self, *, deadline=None):
        _, session = self._http("GET", "/session", deadline=deadline)
        boot = session.get("serverBootId")
        _need(isinstance(boot, str) and boot and len(boot) <= 200 and session.get("instanceId") == self.expected_instance and session.get("bridgeVersion") == BRIDGE_VERSION, "Bridge instance, boot, or protocol version mismatch", _IdentityFailure)
        _need(self.expected_boot_id is None or boot == self.expected_boot_id, "Bridge server boot changed", _IdentityFailure)
        _, profiles = self._http("GET", "/profiles", deadline=deadline)
        self._profile(profiles)
        if self.expected_boot_id is None: self.expected_boot_id = boot
        self._boot(session, required=True)
        self._boot(profiles)
    def _profile(self, result):
        names = result.get("profiles")
        _need(result.get("current") == self.expected_profile and isinstance(names, list) and not any(not isinstance(n, str) for n in names) and self.expected_profile in names, "Bridge selected profile mismatch or invalid profile list", _IdentityFailure)
    def _read(self, route, *, deadline=None):
        with self._lock:
            self._identity(deadline=deadline)
            _, result = self._http("GET", route, deadline=deadline)
            self._boot(result)
            if route == "/session":
                _need(result.get("instanceId") == self.expected_instance and result.get("bridgeVersion") == BRIDGE_VERSION, "Bridge session mismatch", _IdentityFailure)
                self._boot(result, required=True)
            elif route == "/profiles": self._profile(result)
            elif route in ("/mods", "/plugins"): self._rows(result, route[1:], route[1:-1])
            self._identity(deadline=deadline)
            return result
    @staticmethod
    def _rows(result, collection, name_key):
        rows, count = result.get(collection), result.get("count")
        _need(isinstance(rows, list) and _integer(count) and count == len(rows), "Malformed bridge state list")
        names, priorities = set(), []
        for row in rows:
            _need(isinstance(row, dict), "Malformed bridge state row")
            name, prio = row.get(name_key), row.get("priority")
            _need(isinstance(name, str) and name and "\x00" not in name and name.casefold() not in names and _integer(prio) and isinstance(row.get("active"), bool), "Invalid or ambiguous bridge state row")
            names.add(name.casefold())
            priorities.append(prio)
        _need(collection != "mods" or [r["priority"] for r in rows] == sorted(priorities), "Bridge mods are not in priority order")
        return rows
    def session(self): return self._read("/session")
    def mods(self): return self._read("/mods")
    def plugins(self): return self._read("/plugins")
    def profiles(self): return self._read("/profiles")
    def operations(self, identifier):
        _text(identifier, "operation record identifier", maximum=500)
        with self._lock:
            if self.expected_boot_id is None: self._identity()
            result = self._operation(identifier)
            if result["terminal"]: self._identity()
            return result
    def _operation(self, identifier, *, deadline=None, route=None, operation_id=None):
        _, result = self._http("GET", "/operations?" + urllib.parse.urlencode({"id": identifier}), deadline=deadline)
        self._boot(result, required=True)
        self._record(result, route=route, operation_id=operation_id, identifier=identifier)
        return result
    def _record(self, record, *, route=None, operation_id=None, identifier=None):
        _need(isinstance(record, dict), "Missing bridge operation record")
        key, prefix = record.get("id"), self.expected_boot_id + ":"
        _need(isinstance(key, str) and key.startswith(prefix) and len(key) > len(prefix) and (identifier is None or key == identifier) and record.get("route") in _WRITE_ROUTES and (route is None or record.get("route") == route) and record.get("callerRunId") == self.caller_run_id and isinstance(record.get("operationId"), str) and bool(record["operationId"]) and (operation_id is None or record["operationId"] == operation_id) and isinstance(record.get("terminal"), bool) and isinstance(record.get("state"), str), "Bridge operation correlation mismatch")
        self._boot(record)
        if record["terminal"]: _need(_integer(record.get("httpStatus")) and isinstance(record.get("result"), dict), "Malformed terminal bridge operation")
        else: _need(record["state"] not in ("succeeded", "refused", "failed"), "Inconsistent pending bridge operation")
        return key
    @staticmethod
    def _successful(result):
        _need(result.get("applied") is True and not any(result.get(k) for k in ("failed", "partial", "reconciliationRequired", "refused", "error")), "Bridge mutation refused, failed, or requires reconciliation")
    def _terminal(self, record, *, response=None):
        _need(record["state"] == "succeeded" and record["httpStatus"] == 200, "Bridge operation did not succeed")
        original = record["result"]
        self._boot(original)
        self._successful(original)
        if response is not None:
            _need(not any(k not in response or response[k] != v for k, v in original.items()), "Bridge result and operation record disagree")
            self._successful(response)
            return dict(response)
        return dict(original, operation=record, serverBootId=self.expected_boot_id)
    def _mutate(self, route, values, operation_id, verify, *, operation_timeout=None):
        operation_id, deadline = _text(operation_id, "operation ID", maximum=200), time.monotonic() + (self.operation_timeout if operation_timeout is None else operation_timeout)
        self._identity(deadline=deadline)
        body = dict(values, expectedServerBootId=self.expected_boot_id, expectedInstance=self.expected_instance, expectedProfile=self.expected_profile, callerRunId=self.caller_run_id, operationId=operation_id)
        try: encoded = json.dumps(body, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
        except (ValueError, TypeError, UnicodeError): raise BridgeError("Invalid bridge request body") from None
        _need(len(encoded) <= MAX_JSON and self._requests.get(retry_key := (route, operation_id)) in (None, encoded), "Oversized bridge request body or conflicting Operation ID")
        self._requests[retry_key], identifier, record = encoded, None, None
        try:
            status, response = self._http("POST", route, encoded, deadline=deadline)
            self._boot(response, required=True)
            identifier = self._record(record := response.get("operation"), route=route, operation_id=operation_id)
            if status == 202:
                _need(response.get("pending") is True and not record["terminal"], "Malformed pending bridge response")
                while not (record := self._operation(identifier, deadline=deadline, route=route, operation_id=operation_id))["terminal"]: time.sleep(min(self.poll_interval, self._remaining(deadline)))
                result = self._terminal(record)
            else:
                _need(record["terminal"] and not response.get("pending") and record["httpStatus"] == status, "Invalid nonterminal bridge response or status mismatch")
                result = self._terminal(record, response=response)
            self._identity(deadline=deadline)
            result["readback"] = verify(result, deadline)
            self._identity(deadline=deadline)
            return result
        except (_TransportFailure, _Deadline, _IdentityFailure, _ResponseFailure): raise BridgeUncertain(operation_id, identifier=identifier, record=record, caller_run_id=self.caller_run_id) from None
        except BridgeError: raise (BridgeFailed if record is not None and record["terminal"] else BridgeUncertain)(operation_id, identifier=identifier, record=record, caller_run_id=self.caller_run_id) from None
    @staticmethod
    def _snapshot(result, collection, name_key):
        rows = result[collection]
        return [r[name_key] for r in sorted(rows, key=lambda r: r["priority"])], {r[name_key]: r["active"] for r in rows}, {r[name_key]: r["priority"] for r in rows}
    def _mutate_list(self, col, key, route, payload, operation_id, prepare, check):
        with self._lock:
            before = self._snapshot(self._read(f"/{col}"), col, key)
            prepare(before)
            return self._mutate(route, payload, operation_id, lambda _, d: (check(before, self._snapshot(data := self._read(f"/{col}", deadline=d), col, key)), {col: data})[1])
    def toggle(self, mod, active, *, operation_id):
        _text(mod, "mod name")
        _need(isinstance(active, bool), "Mod activation must be boolean")
        return self._mutate_list("mods", "mod", "/toggle", {"mod": mod, "active": active}, operation_id, lambda b: _need(mod in b[1], "Requested mod is not present"), lambda b, a: _need(a[0] == b[0] and a[1] == dict(b[1], **{mod: active}), "Mod activation readback mismatch"))
    def plugin_state(self, states, *, operation_id):
        _need(isinstance(states, dict) and states, "Plugin states must be a nonempty dictionary")
        states = dict(states)
        for name, active in states.items(): _need(isinstance(_text(name, "plugin name"), str) and isinstance(active, bool), "Plugin activation must be boolean")
        return self._mutate_list("plugins", "plugin", "/plugins/state", {"set": states, "apply": True}, operation_id, lambda b: _need(states.keys() <= b[1].keys(), "Requested plugin is not present"), lambda b, a: _need(a[0] == b[0] and a[1] == dict(b[1], **states), "Plugin activation readback mismatch"))
    def plugin_order(self, order, *, operation_id):
        _need(isinstance(order, (list, tuple)) and order, "Plugin order must be a nonempty sequence")
        order = list(order)
        for name in order: _text(name, "plugin name")
        _need(len({n.casefold() for n in order}) == len(order), "Plugin order contains duplicates")
        return self._mutate_list("plugins", "plugin", "/plugins/order", {"order": order, "apply": True}, operation_id, lambda b: _need(set(order) == set(b[0]), "Plugin order must include all known plugins, including inactive ones"), lambda b, a: _need(a[0] == order and a[1] == b[1], "Plugin order readback mismatch"))
    def mod_priority(self, mod, priority, *, operation_id, allow_destructive=False):
        _need(allow_destructive is True, "Mod priority requires explicit destructive-operation consent")
        _text(mod, "mod name")
        _need(_integer(priority) and priority >= 0, "Mod priority must be a nonnegative integer")
        return self._mutate_list("mods", "mod", "/mods/priority", {"mod": mod, "priority": priority, "iUnderstandTheRisk": _DANGER}, operation_id, lambda b: _need(mod in b[1], "Requested mod is not present"), lambda b, a: _need(a[1] == b[1] and a[2].get(mod) == priority and [n for n in a[0] if n != mod] == [n for n in b[0] if n != mod], "Mod priority readback mismatch"))
    def refresh(self, *, operation_id):
        with self._lock:
            def verify(result, deadline):
                _need(result.get("refreshed") is True, "Bridge did not confirm refresh")
                return {"mods": self._read("/mods", deadline=deadline), "plugins": self._read("/plugins", deadline=deadline)}
            return self._mutate("/refresh", {}, operation_id, verify)
    def run(self, binary, argv=(), *, operation_id, cwd="", wait=False, process_timeout=60.0, allow_destructive=False):
        _need(allow_destructive is True, "Process launch requires explicit destructive-operation consent")
        _need(not any(c in _text(binary, "registered binary name") for c in "/\\") and not re.match(r"^[A-Za-z]:", binary), "Binary must be a registered MO2 name, not a path")
        _need(isinstance(argv, (list, tuple)), "argv must be a sequence of raw argument strings")
        argv = [_text(v, "raw process argument", empty=True) for v in argv]
        _text(cwd, "process working directory", empty=True)
        _need(isinstance(wait, bool) and (process_timeout := _positive(process_timeout, "process timeout")) <= ((1 << 32) - 2) / 1000, "Invalid process wait or timeout")
        with self._lock:
            def verify(result, deadline):
                key, pid, prefix = result.get("key"), result.get("pid"), self.expected_boot_id + ":"
                _need(result.get("started") is True and _integer(pid) and pid > 0 and isinstance(key, str) and key.startswith(prefix) and len(key) > len(prefix) and (not wait or "exit" in result) and ((exit_code := result.get("exit")) is None or _integer(exit_code)), "Bridge process start/exit validation failed")
                self._boot(data := self._read("/procs", deadline=deadline), required=True)
                _need(isinstance(rows := data.get("procs"), list) and not any(not isinstance(r, dict) for r in rows), "Malformed bridge process list")
                _need(len(matches := [r for r in rows if r.get("key") == key]) == 1 and _integer(matches[0].get("pid")) and matches[0]["pid"] == pid and (exit_code is None or matches[0].get("exit") == exit_code), "Bridge process identity readback mismatch")
                return {"procs": data, "waitRequested": wait, "completed": wait and exit_code is not None}
            return self._mutate("/run", {"binary": binary, "argv": argv, "cwd": cwd, "wait": wait, "timeout": process_timeout, "iUnderstandTheRisk": _DANGER}, operation_id, verify, operation_timeout=max(self.operation_timeout, process_timeout + _OPERATION_MARGIN) if wait else None)
_MAX_MEMBERS, _MAX_UNPACKED, _REPARSE = 4096, 64 * 1024 * 1024, getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
_RESERVED = re.compile(r"(?:CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|COM[1-9¹²³]|LPT[1-9¹²³])(?:\..*)?", re.IGNORECASE)
def _absolute_path(value):
    try:
        raw = os.fspath(value)
        _need(isinstance(raw, str) and not raw.startswith(("\\\\", "//")), "Installation paths must be local, not UNC/network paths")
        return Path(os.path.abspath(raw))
    except (TypeError, ValueError, OSError): raise BridgeError("Invalid local installation path") from None
def _no_links(path):
    for cand in reversed((path, *path.parents)):
        try: info = cand.lstat()
        except FileNotFoundError: continue
        except OSError: raise BridgeError("Cannot inspect local installation path") from None
        _need(not (stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & _REPARSE), "Symlink or junction in local installation path")
def _destination(mo2_root):
    root = _absolute_path(mo2_root)
    _no_links(root)
    _need(root.is_dir(), "MO2 root must be an existing directory")
    plugins, target = root / "plugins", root / "plugins" / "mo2aibridge"
    _no_links(target)
    _need(not os.path.lexists(target), "Bridge plugin destination already exists; refusing overwrite")
    _need(not plugins.exists() or plugins.is_dir(), "MO2 plugins path is not a directory")
    return plugins, target
def _members(package):
    entries = package.infolist()
    _need(bool(entries) and len(entries) <= _MAX_MEMBERS, "Invalid bridge archive member count")
    seen, files, directories, unpacked, output = set(), set(), set(), 0, []
    for member in entries:
        name = member.filename
        _need(member.orig_filename == name and name and "\\" not in name and not any(ord(c) < 32 for c in name), "Unsafe bridge archive member")
        is_dir = member.is_dir()
        parts = (name[:-1] if is_dir else name).split("/")
        _need(bool(parts) and parts[0] == "mo2aibridge", "Bridge archive has an unexpected package root")
        _need(not any(not p or p in (".", "..") or p[-1:] in (" ", ".") or any(c in p for c in ':*?"<>|') or _RESERVED.fullmatch(p) for p in parts), "Unsafe bridge archive member path")
        _need((key := "/".join(parts).casefold()) not in seen, "Duplicate bridge archive member")
        seen.add(key)
        kind = stat.S_IFMT(member.external_attr >> 16)
        _need(kind in (0, stat.S_IFDIR if is_dir else stat.S_IFREG) and not (member.external_attr & _REPARSE) and not (member.flag_bits & 1), "Link, special, or encrypted bridge archive member")
        if is_dir:
            _need(not member.file_size, "Invalid bridge archive directory")
            directories.add(key)
        else:
            _need(len(parts) >= 2 and member.file_size >= 0 and (unpacked := unpacked + member.file_size) <= _MAX_UNPACKED, "Invalid or oversized bridge archive file")
            files.add(key)
            output.append((member, parts))
        directories.update("/".join(parts[:i]).casefold() for i in range(1, len(parts)))
    _need(bool(output) and not (files & directories), "Bridge archive contains conflicting paths or no files")
    return sorted(output, key=lambda item: item[0].filename)
@contextlib.contextmanager
def _verified_archive(archive):
    source = _absolute_path(archive)
    _no_links(source)
    with contextlib.ExitStack() as res:
        try:
            stream = res.enter_context(source.open("rb"))
            _need(stat.S_ISREG(os.fstat(stream.fileno()).st_mode), "Bridge archive must be a local regular file")
            _need(hash_file(source) == BRIDGE_SHA256, "Bridge archive SHA256 does not match the pinned release")
            stream.seek(0)
            package = res.enter_context(zipfile.ZipFile(stream))
            members = _members(package)
        except (OSError, ValueError, zipfile.BadZipFile, zipfile.LargeZipFile, NotImplementedError, RuntimeError, EOFError): raise BridgeError("Cannot read the verified local bridge archive") from None
        yield package, members
def bridge_install_plan(archive, mo2_root):
    with _verified_archive(archive) as (_, members): return [str(_destination(mo2_root)[0].joinpath(*parts)) for _, parts in members]
def _publish_new(source, target):
    from modops_synthesis_install import _publish
    try: _publish(source, target)
    except OSError: raise BridgeError("Cannot publish bridge package without overwriting a destination") from None
def install_bridge(archive, mo2_root):
    with _verified_archive(archive) as (package, members):
        plugins, target = _destination(mo2_root)
        paths = [str(plugins.joinpath(*parts)) for _, parts in members]
        with contextlib.ExitStack() as stages:
            try:
                plugins.mkdir(exist_ok=True)
                _no_links(target)
                staging = stages.enter_context(inherited_temp_dir(plugins, ".mo2aibridge-"))
                for member, parts in members:
                    (output := staging.joinpath(*parts)).parent.mkdir(parents=True, exist_ok=True)
                    with package.open(member, "r") as src, output.open("xb") as dst:
                        copied = 0
                        while (chunk := src.read(min(65536, member.file_size + 1 - copied))):
                            _need((copied := copied + len(chunk)) <= member.file_size, "Bridge archive member exceeds its declared size")
                            dst.write(chunk)
                        _need(copied == member.file_size, "Truncated bridge archive member")
                        dst.flush()
                        os.fsync(dst.fileno())
                _destination(mo2_root)
                _publish_new(staging / "mo2aibridge", target)
                return paths
            except (OSError, zipfile.BadZipFile, NotImplementedError, RuntimeError, EOFError): raise BridgeError("Cannot safely install local bridge package") from None

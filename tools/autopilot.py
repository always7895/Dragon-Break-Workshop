"""Downloads-mode building blocks; no CLI or live coordinator entry point yet.

The eventual coordinator supplies preflight, exclusive ownership, durable checkpoint
and stop/protection callbacks. These primitives never enable autonomy. Trial-stage
helpers require explicit mutation guards; there is still no production coordinator.
All evidence reads use the caller's bound file list; quarantine/work are disposable.
"""
from __future__ import annotations

import contextlib
import copy
import hashlib
import io
import json
import os
from pathlib import Path
import re
import stat
import tempfile
import time

api = _modops_api
CATEGORY = "autopilot.downloads"
MAX_ARCHIVES = 200
MAX_ANSWER = 1 << 20
# Closed expected S2 exclusions for this primitive, not classifier EXCLUDABLE.
GATE_EXCLUSIONS = frozenset({"NOT_PERFORMED", "THREAT", "CODE_CONTENT", "CODE_REVIEW_REQUIRED", "FOMOD_SCRIPT",
                            "NESTED_ARCHIVE", "BA2_UNINSPECTABLE", "XML_LOCATION", "EXTENSION_NOT_ALLOWED",
                            "BSA_UNINSPECTABLE", "FOMOD_AMBIGUOUS", "FOMOD_DESTINATION", "DISGUISED_ARCHIVE",
                            "ARCHIVE_TYPE", "INSTALL_ARCHIVE_INVALID", "INSTALL_ARCHIVE_UNSAFE", "INSTALL_ARCHIVE_LIMIT",
                            "INSTALL_FOMOD_INVALID"})


def canonical(value):
    return api.toolkit_sibling("autonomy")._canonical(value)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


class Stop(Exception):
    def __init__(self, code, terminal="HARD_STOP", exit_code=1, *, details=None):
        super().__init__(code)
        self.code, self.terminal, self.exit_code = code, terminal, exit_code
        self.details = details


def plain_chain(path):
    for parent in reversed((path, *path.parents)):
        if not api.ni_plain_dir(parent, "autopilot owned directory", "AUTOPILOT_PATH_UNSAFE"):
            raise Stop("AUTOPILOT_PATH_UNSAFE")


def plain_file(path):
    plain_chain(path.parent)
    st = path.lstat()
    if api._acq_is_link(st) or not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
        raise Stop("AUTOPILOT_FILE_UNSAFE")
    return st


class Artifacts:
    """Immutable artifacts and conservative disk accounting, bound by a future run.json.

    root must already be owned/preflighted. checkpoint persists counters and files
    atomically in the coordinator; it is REQUIRED, never silently a no-op in a run.
    Disk accounting is cumulative full-copy bytes (including temporary work), which
    conservatively bounds the peak even after disposable files have been removed.
    """
    def __init__(self, root, files, counters, caps, *, checkpoint, check):
        supplied = Path(os.path.abspath(root))
        plain_chain(supplied)  # Do not resolve away a reparse point.
        self.root = supplied.resolve()  # Expand ordinary 8.3 TMP ancestry, not member names.
        api.ni_named_roots([("run", self.root)])
        self.files, self.counters, self.caps = files, counters, caps
        self.checkpoint, self.check = checkpoint, check
        keys = [api.ni_key(api.ni_member(r["path"], "artifact")) for r in files]
        if len(set(keys)) != len(keys):
            raise Stop("AUTOPILOT_FILE_CHANGED")

    def path(self, rel, *, mkdir=False):
        parts = api.ni_member(rel, "run artifact")
        if "/".join(parts) != rel:
            raise Stop("AUTOPILOT_PATH_UNSAFE")
        plain_chain(self.root)
        parent = self.root
        for part in parts[:-1]:
            parent /= part
            if mkdir and api.ni_lookup(parent) == "absent":
                parent.mkdir()
            if not api.ni_plain_dir(parent, "artifact ancestry", "AUTOPILOT_PATH_UNSAFE"):
                raise Stop("AUTOPILOT_PATH_UNSAFE")
        return parent / parts[-1]

    def record(self, rel):
        key = api.ni_key(api.ni_member(rel, "artifact"))
        found = [r for r in self.files if api.ni_key(api.ni_member(r["path"], "artifact")) == key]
        if found and found[0]["path"] != rel:
            raise Stop("AUTOPILOT_FILE_CHANGED")
        return found[0] if found else None

    def charge(self, size):
        if type(size) is not int or size < 0:
            raise Stop("AUTOPILOT_ACCOUNTING_INVALID")
        if self.counters.get("disk_bytes", 0) + size > self.caps["disk_bytes"]:
            raise Stop("CAP_REACHED", "CAP_REACHED", 3)
        self.counters["disk_bytes"] = self.counters.get("disk_bytes", 0) + size
        self.checkpoint()  # Reserve before creating/copying bytes; never refund an ambiguous write.

    def attempt(self):
        self.check()
        count = self.counters.get("attempts", 0)
        if type(count) is not int or count < 0:
            raise Stop("AUTOPILOT_ACCOUNTING_INVALID")
        if count >= self.caps["attempts"]:
            raise Stop("CAP_REACHED", "CAP_REACHED", 3)
        self.counters["attempts"] = count + 1
        self.checkpoint()
        return count + 1

    def read(self, rel):
        rec = self.record(rel)
        if rec is None:
            raise Stop("AUTOPILOT_UNLISTED_FILE")
        path = self.path(rel)
        try:
            if plain_file(path).st_size != rec["bytes"]:
                raise Stop("AUTOPILOT_FILE_CHANGED")
            raw = path.read_bytes()
        except OSError:
            raise Stop("AUTOPILOT_FILE_CHANGED") from None
        if len(raw) != rec["bytes"] or digest(raw) != rec["sha256"]:
            raise Stop("AUTOPILOT_FILE_CHANGED")
        return raw

    def put(self, rel, raw, stage):
        self.check()
        if self.record(rel) is not None:
            if self.read(rel) != raw:
                raise Stop("AUTOPILOT_FILE_CHANGED")
            return self.path(rel)
        path = self.path(rel, mkdir=True)
        if api.ni_lookup(path) != "absent":
            raise Stop("AUTOPILOT_UNLISTED_FILE")
        self.charge(len(raw))
        temp = None
        try:
            with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".write-", delete=False) as stream:
                temp = Path(stream.name)
                stream.write(raw)
                stream.flush()
                os.fsync(stream.fileno())
            self.check()
            plain_chain(path.parent)
            if api.ni_lookup(path) != "absent":
                raise Stop("AUTOPILOT_UNLISTED_FILE")
            os.replace(temp, path)
        finally:
            if temp is not None:
                temp.unlink(missing_ok=True)
        self.files.append({"path": rel, "sha256": digest(raw), "bytes": len(raw), "stage": stage})
        self.checkpoint()
        return path

    def json(self, rel, value, stage):
        return self.put(rel, canonical(value), stage)


class NexusAdapter:
    """Only this adapter spends Nexus/network budgets, including gate lookups.

    A failed attempt is counted before transport. Successful raw envelopes alone
    are cached. Interrupted accounting requires the future active-stage guard;
    an in-memory object or a test callback is not a durable run on its own.
    """
    def __init__(self, artifacts, *, query_once=None, wait=None):
        self.artifacts = artifacts
        self.query_once = query_once or api.nexus_query_once
        self.wait = wait or time.sleep
        self.mcp = api.toolkit_sibling("nexus_mcp")
        self.pending_stop = None  # S2 catches Exception; restore a budget/STOP refusal after its call.

    def query(self, query, variables=None):
        try:
            return self._query(query, variables)
        except Stop as exc:
            self.pending_stop = exc
            raise

    def _query(self, query, variables):
        a = self.artifacts
        a.check()
        rel = "net/" + digest(canonical({"query": query, "variables": variables or {}})) + ".json"
        if a.record(rel) is not None:
            value = api.toolkit_sibling("autonomy")._decode(a.read(rel))
            if not isinstance(value, dict) or value.get("errors") or not isinstance(value.get("data"), dict):
                raise Stop("AUTOPILOT_FILE_CHANGED")
            return copy.deepcopy(value["data"])
        for attempt in range(3):
            a.check()
            c, caps = a.counters, a.caps
            left = caps["network_bytes"] - c.get("network_bytes", 0)
            if left <= 0 or any(c.get(k, 0) >= caps[k] for k in ("network_requests", "nexus_requests")):
                raise Stop("CAP_REACHED", "CAP_REACHED", 3)
            if attempt:
                a.attempt()
            for k in ("network_requests", "nexus_requests"):
                c[k] = c.get(k, 0) + 1
            a.checkpoint()
            limit = min(left, MAX_ANSWER)
            try:
                raw, value = self.query_once(query, variables, timeout=60, max_bytes=limit)
            except api.ModopsError as exc:
                size = getattr(exc, "response_bytes", None)
                if type(size) is not int or not 0 <= size <= limit:
                    raise Stop("AUTOPILOT_ACCOUNTING_INVALID") from None
                c["network_bytes"] = c.get("network_bytes", 0) + size
                a.checkpoint()
                if exc.code == "NEXUS_RESPONSE_LIMIT" and limit == left:
                    raise Stop("CAP_REACHED", "CAP_REACHED", 3) from None
                if exc.code == "NEXUS_TRANSPORT" and getattr(exc, "retryable", False) and attempt < 2:
                    # Fixed total waits, interruptible once a second.
                    for _ in range((5, 15)[attempt]):
                        a.check()
                        self.wait(1)
                    continue
                raise Stop("LOOKUP_FAILED", "DEFER", 4) from None
            if not isinstance(raw, bytes) or len(raw) > limit:
                raise Stop("AUTOPILOT_ACCOUNTING_INVALID")
            c["network_bytes"] = c.get("network_bytes", 0) + len(raw)
            a.checkpoint()
            decoded = api.toolkit_sibling("autonomy")._decode(raw)
            if (decoded != value or not isinstance(value, dict) or value.get("errors")
                    or not isinstance(value.get("data"), dict)):
                raise Stop("AUTOPILOT_NETWORK_INVALID")
            a.put(rel, raw, "network")
            return copy.deepcopy(value["data"])
        raise Stop("AUTOPILOT_NETWORK_INVALID")

    def identify(self, *, md5):
        return self.mcp.identify_archive({"md5": md5}, query_fn=self.query)

    def capture(self, mod_id):
        # mod_info intentionally flattens requirements and pops its raw field.
        # Preserve raw presence/shape BEFORE that lossy projection, including a
        # missing payload (which is unknown, never an empty requirements claim).
        observed = {}
        def query(query, variables):
            data = self.query(query, variables)
            observed.update(copy.deepcopy(data))
            if isinstance(data.get("mod"), dict):
                if project_requirements(observed.get("mod"), mod_id) == "unknown":
                    data["mod"]["modRequirements"] = None
            return data
        mod = self.mcp.mod_info({"mod_id": mod_id}, query_fn=query)
        files = self.mcp.mod_files({"mod_id": mod_id, "include_old": True}, query_fn=self.query)
        return {"mod": mod, "files": files, "requirements": project_requirements(observed.get("mod"), mod_id)}


def canonical_id(value):
    if type(value) is int:
        value = str(value)
    return int(value) if isinstance(value, str) and re.fullmatch(r"[1-9][0-9]{0,9}", value) else None


def project_requirements(mod, mod_id):
    if not isinstance(mod, dict):
        return "unknown"
    payload = mod.get("modRequirements")
    if not isinstance(payload, dict) or not isinstance(payload.get("nexusRequirements"), dict):
        return "unknown"
    page = payload["nexusRequirements"]
    nodes, info = page.get("nodes"), page.get("pageInfo", {})
    if (not isinstance(nodes, list) or len(nodes) > 5000 or any(not isinstance(n, dict) for n in nodes)
            or not isinstance(info, dict) or page.get("truncated") or info.get("hasNextPage")
            or ("totalCount" in page and page["totalCount"] != len(nodes))):
        return "unknown"
    ids, external = set(), False
    for node in nodes:
        mid = canonical_id(node.get("modId"))
        if mid is None or mid > 2**31 - 1:
            external = True
        elif mid != mod_id:
            ids.add(mid)
        if node.get("externalRequirement") not in (None, False):
            external = True
    return {"mod_id": mod_id, "required_mod_ids": sorted(ids), "external": external}


def owner_pins(pins):
    files, conflicts = {}, set()
    for key, value in pins.items():
        if not key.startswith("autopilot."):
            continue
        match = re.fullmatch(r"autopilot\.file\.([1-9][0-9]{0,9})", key)
        if match and canonical_id(value) is not None and isinstance(value, str):
            files[int(match[1])] = int(value)
            continue
        match = re.fullmatch(r"autopilot\.conflict\.(nexus\.[1-9][0-9]{0,9}\.[1-9][0-9]{0,9})", key)
        if match and value == "keep":
            conflicts.add(match[1])
            continue
        raise Stop("PIN_INVALID", "PIN_INVALID", 3)
    return files, conflicts


def hash_download(path, cap, check):
    """One stream for both identity hashes, with bounded reads and in-loop STOP checks."""
    sha, md5, size = hashlib.sha256(), hashlib.md5(usedforsecurity=False), 0
    with path.open("rb") as stream:
        if os.fstat(stream.fileno()).st_size > cap:
            raise Stop("CAP_REACHED", "CAP_REACHED", 3)
        while True:
            check()
            block = stream.read(min(1 << 20, cap - size + 1))
            if not block:
                break
            size += len(block)
            if size > cap:
                raise Stop("CAP_REACHED", "CAP_REACHED", 3)
            sha.update(block)
            md5.update(block)
    return {"sha256": sha.hexdigest(), "md5": md5.hexdigest(), "size": size}


def identify_downloads(downloads, adapter, artifacts, prefix):
    root = Path(os.path.abspath(downloads))
    plain_chain(root)
    archives = sorted((p for p in root.iterdir() if p.suffix.lower() in (".zip", ".7z", ".rar")),
                      key=lambda p: (p.name.casefold(), p.name))
    if len(archives) > MAX_ARCHIVES:
        raise Stop("CAP_REACHED", "CAP_REACHED", 3)
    rows, seen = [], set()
    supply = api.toolkit_sibling("autonomy_supply")
    for path in archives:
        artifacts.check()
        plain_file(path)
        hashes = hash_download(path, min(supply.MAX_ARCHIVE, artifacts.caps["download_bytes"]), artifacts.check)
        row = {"file": path.name, "path": str(path), **hashes}
        if hashes["sha256"] in seen:
            row["status"] = "DUPLICATE_ARCHIVE"
        else:
            seen.add(hashes["sha256"])
            answer = adapter.identify(md5=hashes["md5"])
            hits = answer.get("matches")
            if not isinstance(hits, list) or any(not isinstance(h, dict) for h in hits):
                raise Stop("AUTOPILOT_IDENTITY_INVALID")
            if not hits:
                row["status"] = "NOT_FOUND"
            elif len(hits) != 1 or any(canonical_id(hits[0].get(k)) is None for k in ("mod_id", "file_id")):
                row["status"] = "AMBIGUOUS"
            else:
                row.update(status="IDENTIFIED", mod_id=canonical_id(hits[0]["mod_id"]), file_id=canonical_id(hits[0]["file_id"]))
        rows.append(row)
    artifacts.json(prefix + "/identify.json", rows, "identify")
    return rows


def intake_downloads(identified, adapter, artifacts, prefix, captured_on, pins):
    """All-members ambiguity/collision rules, before any quarantine copy."""
    file_pins, conflict_pins = owner_pins(pins)
    rows, captures = copy.deepcopy(identified), {}
    for mid in sorted({r["mod_id"] for r in rows if r["status"] == "IDENTIFIED"}):
        artifacts.check()
        cap = adapter.capture(mid)
        artifacts.json(f"{prefix}/captures/{mid}.json", cap, "capture")
        captures[mid] = cap
    for row in rows:
        if row["status"] != "IDENTIFIED":
            continue
        cap = captures[row["mod_id"]]
        matches = [f for f in cap["files"]["files"] if f["fileId"] == row["file_id"]]
        if len(matches) != 1 or matches[0].get("category") != "MAIN":
            row["status"] = "FILE_NOT_MAIN"
    for mid, fid in file_pins.items():
        if not any(r["status"] == "IDENTIFIED" and (r["mod_id"], r["file_id"]) == (mid, fid) for r in rows):
            raise Stop("PIN_INVALID", "PIN_INVALID", 3)
    for mid in captures:
        group = [r for r in rows if r["status"] == "IDENTIFIED" and r["mod_id"] == mid]
        # Different bytes claiming the same file are ambiguous too; never pick by name.
        if len(group) > 1:
            chosen = [r for r in group if r["file_id"] == file_pins.get(mid)]
            for row in group:
                if len(chosen) != 1 or row is not chosen[0]:
                    row["status"] = "MOD_FILES_AMBIGUOUS"
    for row in rows:
        artifacts.check()
        if row["status"] != "IDENTIFIED":
            continue
        mid, fid = row["mod_id"], row["file_id"]
        cap = captures[mid]
        obs = {"schema": api.NEW_CANDIDATE_OBSERVATIONS, "id": f"autopilot.{mid}.{fid}", "observed_on": captured_on,
               "entries": [{"mod": cap["mod"], "files": cap["files"], "file_id": fid,
                            "family": f"nexus.{mid}", "categories": [CATEGORY]}]}
        artifacts.json(f"{prefix}/intake/{mid}.{fid}.input.json", obs, "intake")
        try:
            cat = api.candidate_intake(obs, {"sha256": digest(canonical(obs))})
        except api.ModopsError as exc:
            row["status"] = exc.code
            continue
        artifacts.json(f"{prefix}/intake/{mid}.{fid}.json", cat, "intake")
        intake = {k: cat["candidates"][0][k] for k in api.toolkit_sibling("autonomy_synth").IDENTITY}
        if intake["source"]["file_name"] == "unknown":
            row["status"] = "ARCHIVE_NAME_UNKNOWN"
        else:
            row.update(intake=intake, requirements=cap["requirements"])
    groups = {}
    for row in rows:
        if row["status"] == "IDENTIFIED":
            groups.setdefault(api.name_key(row["intake"]["name"]), []).append(row)
    for group in groups.values():
        if len(group) > 1:
            for row in group:
                row["status"] = "NAME_COLLISION"
    # A pin to a gate/eligibility-excluded candidate will later be void. A pin to
    # an archive that never became a candidate is invalid, not silently ignored.
    present = {r["intake"]["id"] for r in rows if r["status"] == "IDENTIFIED"}
    if conflict_pins - present:
        raise Stop("PIN_INVALID", "PIN_INVALID", 3)
    artifacts.json(prefix + "/intake.json", rows, "intake")
    return rows


@contextlib.contextmanager
def offline_seven_zip():
    """Single-controller scope: pin EVERY installer/supply ensure call, never bootstrap.

    ensure_seven_zip normally prefers an unpinned configured executable and can
    bootstrap after a preflight race. Scope it to the managed verified payload;
    reverify on every use and restore the original adapter even on failure.
    """
    root = api._seven_zip_plain_root(api.seven_zip_root())
    def pinned(*args, **kwargs):
        api._seven_zip_plain_root(root)
        exe = api._seven_zip_managed_valid(root)
        if exe is None:
            raise Stop("TOOL_MISSING", "TOOL_MISSING", 3)
        return exe
    pinned()
    previous = api.ensure_seven_zip
    api.ensure_seven_zip = pinned
    try:
        yield
    finally:
        api.ensure_seven_zip = previous


def quarantine_copy(row, artifacts, *, before_mutation):
    before_mutation()
    supply = api.toolkit_sibling("autonomy_supply")
    source = Path(row["path"])
    plain_file(source)
    rel = f"q/{row['sha256']}/{row['intake']['source']['file_name']}"
    dest = artifacts.path(rel, mkdir=True)
    artifacts.put(f"q/{row['sha256']}/{supply.MARKER}", b"modops autopilot quarantine\n", "quarantine")
    if api.ni_lookup(dest) != "absent":
        if supply.hash_archive(supply.quarantine(dest)) != {k: row[k] for k in ("sha256", "md5", "size")}:
            raise Stop("AUTOPILOT_FILE_CHANGED")
        return dest
    artifacts.charge(row["size"])
    temp, copied, sha = None, 0, hashlib.sha256()
    try:
        with source.open("rb") as src, tempfile.NamedTemporaryFile(dir=dest.parent, prefix=".copy-", delete=False) as out:
            temp = Path(out.name)
            while block := src.read(min(1 << 20, row["size"] - copied + 1)):
                artifacts.check()
                copied += len(block)
                if copied > row["size"]:
                    raise Stop("ARCHIVE_CHANGED")
                sha.update(block)
                out.write(block)
            out.flush()
            os.fsync(out.fileno())
        if copied != row["size"] or sha.hexdigest() != row["sha256"]:
            raise Stop("ARCHIVE_CHANGED")
        before_mutation()
        plain_chain(dest.parent)
        if api.ni_lookup(dest) != "absent":
            raise Stop("AUTOPILOT_FILE_CHANGED")
        os.replace(temp, dest)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)
    if supply.hash_archive(supply.quarantine(dest)) != {k: row[k] for k in ("sha256", "md5", "size")}:
        raise Stop("ARCHIVE_CHANGED")
    return dest


def unknown_archive():
    supply = api.toolkit_sibling("autonomy_supply")
    return {"schema": "modops.autonomy-archive-facts.v1", "sha256": "unknown", "size": "unknown",
            "facts_code_sha256": digest(Path(supply.__file__).read_bytes()), "seven_zip_version": "unknown",
            "inspection": "unknown", "fomod": {"present": "unknown", "required_only": "unknown", "answers": None},
            "reasons": [], **dict.fromkeys(supply.FACT_FIELDS, "unknown")}


def gate_and_facts(row, adapter, artifacts, prefix, policy, runtime, *, before_mutation, runner=None):
    """Real two-pass gate. Threat deletion is confined to its marked disposable copy."""
    supply = api.toolkit_sibling("autonomy_supply")
    cid = row["intake"]["id"]
    work = artifacts.path(f"work/{prefix}/{cid}/anchor", mkdir=True).parent
    with offline_seven_zip():
        qpath = quarantine_copy(row, artifacts, before_mutation=before_mutation)
        limits = api.ni_default_limits()
        left = artifacts.caps["disk_bytes"] - artifacts.counters.get("disk_bytes", 0)
        # Inspection writes only listed BSA/FOMOD members; facts extracts the
        # archive once. Decoded BSA headers are in memory, not another disk tree.
        # Charge four listing-sized full copies BEFORE the first extraction.
        limits.max_bytes = min(limits.max_bytes, left // 4)
        failures = []
        def lister(path, lim, workdir):
            try:
                artifacts.check()
                listing_limits = copy.copy(lim)
                listing_limits.max_bytes = api.ni_default_limits().max_bytes
                kind, entries = supply.list_archive(path, listing_limits, workdir)
                total = sum(size or 0 for _, size in entries)
                if total > lim.max_bytes:
                    raise Stop("CAP_REACHED", "CAP_REACHED", 3)
                artifacts.charge(total * 4)
                return kind, entries
            except Stop as exc:
                failures.append(exc)  # S2 catches Exception; never turn a cap/STOP into an exclusion.
                raise
        deps = {"identify": adapter.identify, "work": work, "limits": limits, "runner": runner, "lister": lister}
        intake = row["intake"]
        for pass_no in (1, 2):
            artifacts.check()
            adapter.pending_stop = None
            record = supply.gate(intake, qpath, None, policy, deps=deps, acquisition_route="nexus_present")
            artifacts.json(f"{prefix}/gates/{cid}.{pass_no}.json", record, "gate")
            if adapter.pending_stop is not None:
                raise adapter.pending_stop
            if failures:
                raise failures[0]
            if "INTERNAL_ERROR" in record["reasons"]:
                raise Stop("AUTOPILOT_GATE_INVALID")
            if "LOOKUP_FAILED" in record["reasons"]:
                raise Stop("LOOKUP_FAILED", "DEFER", 4)
            if "ARCHIVE_CHANGED" in record["reasons"] and not record["facts"].get("scan", {}).get("deleted"):
                raise Stop("ARCHIVE_CHANGED")
            if record["verdict"] == "EXCLUDE":
                codes = set(record["reasons"])
                deleted = record["facts"].get("scan", {}).get("deleted") is True
                if (not codes or codes - GATE_EXCLUSIONS - ({"ARCHIVE_CHANGED"} if deleted else set())
                        or ("THREAT" in codes and not deleted)):
                    raise Stop("AUTOPILOT_GATE_INVALID")
                return {"id": cid, "intake": row["intake"], "gate": record, "archive_facts": unknown_archive()}
            if pass_no == 1:
                if record["verdict"] != "IDENTIFIED_AWAITING_REBIND" or record["facts"]["sha256"] != row["sha256"]:
                    raise Stop("AUTOPILOT_REBIND_INVALID")
                intake = copy.deepcopy(intake)
                intake["source"].update(sha256=row["sha256"], hash_trust="nexus-identity")
            elif record["verdict"] != "PASS":
                raise Stop("AUTOPILOT_GATE_INVALID")
        artifacts.check()
        kind = "zip" if qpath.suffix.lower() == ".zip" else ("7z" if qpath.suffix.lower() == ".7z" else "rar")
        facts = supply.archive_facts(qpath, kind, policy, work=work, limits=limits, row=intake, runtime=runtime)
        artifacts.json(f"{prefix}/archive-facts/{cid}.json", facts, "facts")
        if ("ARCHIVE_CHANGED" in facts["reasons"] or facts["sha256"] not in ("unknown", row["sha256"])
                or facts["size"] not in ("unknown", row["size"])):
            raise Stop("ARCHIVE_CHANGED")
        if "INTERNAL_ERROR" in facts["reasons"]:
            raise Stop("AUTOPILOT_FACTS_INVALID")
        return {"id": cid, "intake": row["intake"], "gate": record, "archive_facts": facts}


def synthesize_attempt(artifacts, attempt, request, candidates, requirements, policy, captured_on):
    """Request first; immutable sources/facts/catalogue per attempt. Does not plan."""
    syn = api.toolkit_sibling("autonomy_synth")
    prefix = f"a{attempt}"
    rbytes = canonical(request)
    syn.request_input(request)
    artifacts.put(prefix + "/request.json", rbytes, "request")
    sources, refs, rows = {}, [], []
    for candidate in candidates:
        artifacts.check()
        src = {"schema": syn.SOURCE_SCHEMA, "intake": candidate["intake"],
               "nexus_requirements": requirements[candidate["id"]], "github_license": None}
        raw = canonical(src)
        sha = digest(raw)
        artifacts.put(f"{prefix}/sources/{sha}.json", raw, "facts")
        sources[sha] = raw
        refs.append({"file": sha + ".json", "sha256": sha})
        rows.append(dict(candidate, source_ref=sha))
    facts = {"schema": syn.FACTS_SCHEMA, "captured_on": captured_on, "policy_sha256": digest(syn.bound(policy)[0]),
             "request_sha256": digest(rbytes), "sources": refs, "candidates": rows}
    fbytes = canonical(facts)
    artifacts.put(prefix + "/facts.json", fbytes, "facts")
    catalogue = syn.synthesize(fbytes, sources, policy, rbytes)
    artifacts.put(prefix + "/catalogue.json", catalogue, "synthesize")
    return syn.decode(catalogue)


# planning_command remains read-only. TrialStages constructs the other commands
# from listed inputs, with mandatory mutation/protection callbacks.
PLANNING_COMMANDS = {
    "hardware": ("hardware", "--json", "modops.hardware.v1"),
    "plan": ("plan-new-modlist", "--out", api.NEW_PLAN_SCHEMA),
}
COMMANDS = dict(PLANNING_COMMANDS, acquire=("acquire-new-modlist", "--manifest", api.ACQ_SCHEMA),
                install=("install-new-modlist", None, api.NI_RECEIPT),
                **{"install-probe": ("install-new-modlist", None, api.NI_RECEIPT),
                   "audit": ("audit-new-trial", None, api.AUDIT_SCHEMA)})
AUDIT_INCOMPLETE_CODES = frozenset({"AUDIT_RECORD_SEMANTICS_NOT_ANALYSED", "AUDIT_RECORD_ORDER_UNQUALIFIED",
    "AUDIT_RECORD_ORIGIN_GAPS", "AUDIT_RECORDS_NOT_ANALYSED", "AUDIT_CONTAINERS_NOT_PARSED",
    "AUDIT_CONTAINER_ORDER_UNQUALIFIED", "AUDIT_CONTAINER_PRECEDENCE_UNQUALIFIED"})
FINAL_FAILURES = frozenset({"FAIL", "HARD_STOP", "ROLLBACK_FAILED"})
COMMAND_SCHEMA = "modops.autopilot-command.v1"
COMMAND_LIMIT = 16 << 20
REPORT_LIMIT = 1 << 20


class _BoundedText(io.StringIO):
    def write(self, text):
        if self.tell() + len(text) > 65536:
            raise Stop("AUTOPILOT_COMMAND_OUTPUT_LIMIT")
        return super().write(text)


def _read_created(path, limit):
    """First read of a fresh command output, NOT a resume read of unlisted data."""
    if plain_file(path).st_size > limit:
        raise Stop("AUTOPILOT_COMMAND_OUTPUT_LIMIT")
    with path.open("rb") as stream:
        raw = stream.read(limit + 1)
    if len(raw) > limit:
        raise Stop("AUTOPILOT_COMMAND_OUTPUT_LIMIT")
    return raw


def _decode(raw):
    try:
        return api.toolkit_sibling("autonomy")._decode(raw)
    except (ValueError, RecursionError, UnicodeError):
        raise Stop("AUTOPILOT_EVIDENCE_INVALID") from None


def _stage_report(raw, command):
    rep = _decode(raw)
    required = {"schema", "stage", "status", "started", "finished", "inputs", "outputs", "findings", "human_actions", "rollback"}
    allowed = required | ({"audit"} if command == "audit-new-trial" else set())
    if (not isinstance(rep, dict) or not required <= set(rep) <= allowed or rep["schema"] != "modops.stage-report.v1"
            or rep["stage"] != command or not isinstance(rep["findings"], list) or not isinstance(rep["human_actions"], list)
            or not all(isinstance(rep[k], dict) for k in ("inputs", "outputs", "rollback"))
            or not all(isinstance(rep[k], str) and rep[k] for k in ("started", "finished"))):
        raise Stop("AUTOPILOT_EVIDENCE_INVALID")
    derived = api.StageReport(command)
    for row in rep["findings"]:
        if (not isinstance(row, dict) or set(row) - {"code", "severity", "subject", "detail", "rule", "escalate"}
                or not {"code", "severity", "subject", "detail", "rule"} <= set(row)
                or not isinstance(row["code"], str) or not re.fullmatch(r"[A-Z][A-Z0-9_]{0,63}", row["code"])
                or not all(isinstance(row[k], str) for k in ("subject", "detail"))
                or not (row["rule"] is None or isinstance(row["rule"], str))):
            raise Stop("AUTOPILOT_EVIDENCE_INVALID")
        try:
            derived.add(**row)
        except (TypeError, ValueError):
            raise Stop("AUTOPILOT_EVIDENCE_INVALID") from None
    for row in rep["human_actions"]:
        if (not isinstance(row, dict) or set(row) - {"code", "text", "url"} or not {"code", "text"} <= set(row)
                or not isinstance(row["code"], str) or not re.fullmatch(r"[A-Z][A-Z0-9_]{0,63}", row["code"])
                or not isinstance(row["text"], str) or ("url" in row and not isinstance(row["url"], str))):
            raise Stop("AUTOPILOT_EVIDENCE_INVALID")
        derived.human(**row)
    derived.skipped = rep["status"] == "SKIPPED"
    if derived.status != rep["status"]:
        raise Stop("AUTOPILOT_EVIDENCE_INVALID")
    return rep


def planning_command(artifacts, stage, args, prefix, artifact_rel, *, main=None):
    if stage not in PLANNING_COMMANDS:
        raise Stop("AUTOPILOT_COMMAND_INVALID")
    return _command(artifacts, stage, args, prefix, artifact_rel, main=main)


def _command(artifacts, stage, args, prefix, artifact_rel, *, main=None, receipt_path=None, dispatch_check=None):
    """Bounded in-process main(argv), fresh scratch outputs -> atomic listed bytes.

    The caller supplies a preflighted target and check callback. Scratch is never
    replayed/read on resume. No output/report listed in files is overwritten.
    Wall time is checked at return (in-process Python cannot safely be killed).
    """
    artifacts.check()
    if stage not in COMMANDS:
        raise Stop("AUTOPILOT_COMMAND_INVALID")
    command, flag, _ = COMMANDS[stage]
    if any(str(a).split("=", 1)[0] in ("--report", flag) for a in args):
        raise Stop("AUTOPILOT_COMMAND_INVALID")
    report_rel, result_rel = prefix + "/report.json", prefix + "/command.json"
    paths = (artifact_rel, report_rel, result_rel)
    if len({api.ni_key(api.ni_member(p, "command output")) for p in paths}) != 3:
        raise Stop("AUTOPILOT_COMMAND_INVALID")
    for rel in paths:
        if artifacts.record(rel) is not None or api.ni_lookup(artifacts.path(rel, mkdir=True)) != "absent":
            raise Stop("AUTOPILOT_UNLISTED_FILE")
    scratch = artifacts.path("work/" + prefix + "/command/anchor", mkdir=True).parent
    if any(scratch.iterdir()):
        raise Stop("AUTOPILOT_UNLISTED_FILE")
    output, report_path = scratch / "output.json", scratch / "report.json"
    if stage in ("install", "install-probe"):
        if receipt_path is None or dispatch_check is None:
            raise Stop("AUTOPILOT_COMMAND_INVALID")
        output = Path(receipt_path)  # derived from the bound plan, never a report-supplied path
    elif stage == "audit":
        output = report_path  # audit evidence is a section of the exact stage report
    if stage == "acquire" and dispatch_check is None:
        raise Stop("AUTOPILOT_COMMAND_INVALID")
    # Reserve scratch output plus atomic writer temporary copies before dispatch.
    # Final immutable copies below are charged separately by Artifacts.put.
    report_limit = COMMAND_LIMIT if stage == "audit" else REPORT_LIMIT
    artifacts.charge(2 * (COMMAND_LIMIT + report_limit))
    artifacts.check()
    if dispatch_check is not None:
        dispatch_check()
    stack = list(api._REPORTS)
    # main removes its stage before plan_write emits the report. That final
    # output() would otherwise leak into the outer autopilot report.
    sink = api.StageReport("autopilot-command")
    api._REPORTS.append(sink)
    started = time.monotonic()
    stdout, stderr = _BoundedText(), _BoundedText()
    code = None
    try:
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            try:
                # --mo2 is global, not a hardware subparser option.
                argv = ([*map(str, args), command] if stage == "hardware" else [command, *map(str, args)])
                tail = [flag, str(output)] if flag is not None else []
                code = (main or api.main)(["--report", str(report_path), *argv, *tail])
            except SystemExit as exc:
                code = exc.code
                if isinstance(code, str):  # local_setting's malformed-config exit has normal process status 1
                    stderr.write(code[:65536])
                    code = 1
    finally:
        expected = stack + [sink]
        intact = len(api._REPORTS) == len(expected) and all(a is b for a, b in zip(api._REPORTS, expected))
        api._REPORTS[:] = stack
        if not intact:
            raise Stop("AUTOPILOT_REPORT_STACK_CHANGED")
    code = 0 if code is None else code
    if type(code) is not int or code not in (0, 1, 2, 3, 4, 5):
        raise Stop("AUTOPILOT_COMMAND_EXIT_INVALID")
    artifacts.check()
    if time.monotonic() - started > artifacts.caps["stage_wall_seconds"]:
        raise Stop("CAP_REACHED", "CAP_REACHED", 3)
    # local_setting/argparse can exit before a report exists. Preserve the exit,
    # but never invent a PASS report or let an absent report authorize progress.
    result = {"schema": COMMAND_SCHEMA, "stage": stage, "exit": code, "report": None, "artifact": None,
              "output_key": str(output), "stdout": stdout.getvalue(), "stderr": stderr.getvalue()}
    for path, rel, key, limit in ((report_path, report_rel, "report", report_limit),
                                   (output, artifact_rel, "artifact", COMMAND_LIMIT)):
        if key == "artifact" and stage in ("install", "install-probe"):
            # A refusal must not cause a speculative read of a pre-existing target
            # receipt. Read it only when this invocation explicitly binds it.
            if result["report"] is None:
                continue
            rep = _stage_report(artifacts.read(result["report"]), command)
            if str(path) not in rep["outputs"]:
                continue
        if api.ni_lookup(path) != "absent":
            artifacts.put(rel, _read_created(path, limit), stage)
            result[key] = rel
    artifacts.json(result_rel, result, stage)
    return result_rel


def planning_outcome(artifacts, result_rel):
    result = _decode(artifacts.read(result_rel))
    if not isinstance(result, dict) or result.get("stage") not in PLANNING_COMMANDS:
        raise Stop("AUTOPILOT_EVIDENCE_INVALID")
    return autopilot_outcome(artifacts, result_rel)["document"]


def autopilot_outcome(artifacts, result_rel, *, facts=frozenset(), owner_active=None, expected_install=None):
    """Closed command table. A classifier label alone never admits a table row.

    Exit 1/FAIL is normally unlisted/HARD_STOP; only the exact TOOLS_RUNNING and
    activity-qualified stale-input rows override that classification. Safety facts
    always win. Audit exit 3 is a terminal observation, never an exclusion or PASS.
    """
    result = _decode(artifacts.read(result_rel))
    if (not isinstance(result, dict) or set(result) != {"schema", "stage", "exit", "report", "artifact", "output_key", "stdout", "stderr"}
            or result["schema"] != COMMAND_SCHEMA or not isinstance(result["stage"], str) or result["stage"] not in COMMANDS
            or not (result["artifact"] is None or isinstance(result["artifact"], str))
            or type(result["exit"]) is not int or result["exit"] not in (0, 1, 2, 3, 4, 5)
            or not all(isinstance(result[k], str) for k in ("output_key", "stdout", "stderr"))):
        raise Stop("AUTOPILOT_EVIDENCE_INVALID")
    stage, exit_code = result["stage"], result["exit"]
    command, _, schema = COMMANDS[stage]
    if not isinstance(result["report"], str):
        raise Stop("AUTOPILOT_REPORT_MISSING", details={"stage": stage, "exit": exit_code})
    report_raw = artifacts.read(result["report"])
    rep = _stage_report(report_raw, command)
    codes = [f["code"] for f in rep["findings"]] + [h["code"] for h in rep["human_actions"]]
    causal = {f["code"] for f in rep["findings"] if f["severity"] == "error" or f.get("escalate")}
    causal.update(h["code"] for h in rep["human_actions"])
    autonomy = api.toolkit_sibling("autonomy")
    verdict = autonomy.classify(autonomy.Outcome(stage, exit_code, sorted(causal)[0] if causal else codes[0] if codes else None, (), facts))
    detail = {"stage": stage, "exit": exit_code, "status": rep["status"], "codes": codes,
              "classification": {"kind": verdict.kind, "reason": verdict.reason}, "report_sha256": digest(report_raw)}
    if facts or verdict.reason in ("TYPE_VIOLATION", "UNKNOWN_FACT"):
        raise Stop("AUTOPILOT_SAFETY_FACT", details=detail)

    # If an artifact is present, even a refusal must bind valid evidence. Missing
    # artifacts are allowed ONLY for listed refusal rows that can precede a writer.
    doc = None
    if result["artifact"] is not None:
        raw = artifacts.read(result["artifact"])
        value = _decode(raw)
        if stage == "audit":
            if raw != report_raw:
                raise Stop("AUTOPILOT_EVIDENCE_INVALID")
            doc = value.get("audit")
        else:
            doc = value
            if rep["outputs"].get(result["output_key"]) != digest(raw):
                raise Stop("AUTOPILOT_EVIDENCE_INVALID")
        if not isinstance(doc, dict) or doc.get("schema") != schema:
            raise Stop("AUTOPILOT_EVIDENCE_INVALID")

    if stage in ("acquire", "install"):
        if (exit_code, rep["status"]) == (4, "DEFER"):
            raise Stop("STAGE_DEFER", "DEFER", 4, details=detail)
        if (exit_code, rep["status"]) == (1, "FAIL") and causal == {"TOOLS_RUNNING"}:
            raise Stop("TOOLS_RUNNING", "DEFER", 4, details=detail)
        if (stage == "install" and (exit_code, rep["status"]) == (1, "FAIL")
                and len(causal) == 1 and causal <= {"INSTALL_PLAN_STALE", "INSTALL_TARGET_CHANGED"}
                and owner_active is not None and owner_active() is True):
            raise Stop(next(iter(causal)), "DEFER", 4, details=detail)
        if stage == "install" and (exit_code, rep["status"]) == (5, "ROLLBACK_FAILED"):
            raise Stop("ROLLBACK_FAILED", "ROLLBACK_FAILED", 5, details=detail)

    ordinary = exit_code == 0 and rep["status"] == "PASS" and verdict.kind == "PASS"
    probe = stage == "install-probe" and (exit_code, rep["status"]) == (0, "SKIPPED") and "INSTALL_ALREADY_COMPLETE" in codes
    audit_human = stage == "audit" and (exit_code, rep["status"]) == (3, "NEEDS_HUMAN")
    if not (ordinary and stage != "install-probe" or probe or audit_human):
        raise Stop("AUTOPILOT_OUTCOME_UNLISTED", details=detail)
    if doc is None:
        raise Stop("AUTOPILOT_ARTIFACT_MISSING")
    terminal = None
    if stage == "hardware":
        try:
            api.plan_hardware(doc)
        except api.ModopsError:
            raise Stop("AUTOPILOT_EVIDENCE_INVALID") from None
    elif stage == "plan":
        if doc.get("status") != "SELECTED" or doc.get("blocked") != [] or "PLAN_SELECTED" not in codes:
            raise Stop("AUTOPILOT_OUTCOME_UNLISTED", details=detail)
    elif stage == "acquire":
        items = doc.get("items")
        if (doc.get("status") != "COMPLETE" or not isinstance(items, list) or not items or "ACQUIRED" not in codes
                or any(not isinstance(i, dict) or i.get("state") != "ACQUIRED" or i.get("status") != "PASS"
                       or i.get("code") != "ACQUIRED" or i.get("origin") not in ("local", "cache") for i in items)):
            raise Stop("AUTOPILOT_OUTCOME_UNLISTED", details=detail)
    elif stage in ("install", "install-probe"):
        wanted = {"INSTALL_COMPLETE", "INSTALL_ALREADY_COMPLETE"} if stage == "install" else {"INSTALL_ALREADY_COMPLETE"}
        if (doc.get("status") != "COMPLETE" or doc.get("stage") != "install" or not wanted.intersection(codes)
                or "INSTALL_CHECK_ONLY" in codes or "INSTALL_RECOVERY_PENDING" in codes
                or doc.get("runtime_ready") is not False or doc.get("accepted") is not False
                or not isinstance(expected_install, dict) or set(expected_install) != {"path", "install_id"}
                or result["output_key"] != str(expected_install["path"]) or doc.get("install_id") != expected_install["install_id"]):
            raise Stop("AUTOPILOT_OUTCOME_UNLISTED", details=detail)
        # R4: neither a report path nor a copied receipt is proof of the receipt
        # still at the independently plan-derived target location.
        try:
            current = _read_created(Path(expected_install["path"]), COMMAND_LIMIT)
        except OSError:
            raise Stop("AUTOPILOT_FILE_CHANGED") from None
        if current != artifacts.read(result["artifact"]):
            raise Stop("AUTOPILOT_FILE_CHANGED")
    elif stage == "audit":
        if (doc.get("result") != rep["status"] or any(doc.get(k) is not False for k in ("runtime_ready", "accepted", "authorizes_write"))):
            raise Stop("AUTOPILOT_EVIDENCE_INVALID")
        human = {h["code"] for h in rep["human_actions"]}
        terminal = ("TRIAL_INSTALLED_AUDITED" if ordinary else
                    "TRIAL_INSTALLED_AUDIT_INCOMPLETE" if human and human <= AUDIT_INCOMPLETE_CODES else "AUDIT_FINDINGS")
    code = terminal or ("INSTALL_ALREADY_COMPLETE" if stage in ("install", "install-probe") and "INSTALL_ALREADY_COMPLETE" in codes
                        else {"hardware": "HARDWARE_COMPLETE", "plan": "PLAN_SELECTED", "acquire": "ACQUIRED", "install": "INSTALL_COMPLETE"}[stage])
    return dict(detail, code=code, document=doc, terminal=terminal)


def detect_hardware(artifacts, target, *, main=None):
    result = planning_command(artifacts, "hardware", ["--mo2", str(target)], "hardware-command", "hardware.json", main=main)
    return planning_outcome(artifacts, result)


def default_plugin_slots(game_data, check):
    """Base masters + present Skyrim.ccc entries, matching plugin_load_list's implicit set.

    No active owner profile is read. Headers use ni_plugin (ESL flag OR suffix);
    absent/malformed/unsafe base files or CCC observations cannot imply zero.
    """
    try:
        root = Path(os.path.abspath(game_data))
        plain_chain(root)
        api.ni_named_roots([("game Data", root.resolve())])
        names = {}
        for index, path in enumerate(root.iterdir()):
            check()
            if index >= 20000:
                raise Stop("AUTOPILOT_BASE_PLUGINS_UNKNOWN")
            if path.suffix.lower() in (".esm", ".esp", ".esl"):
                api.ni_member(path.name, "game plugin")
                key = api.name_key(path.name)
                if key in names:
                    raise Stop("AUTOPILOT_BASE_PLUGINS_UNKNOWN")
                names[key] = path
        wanted = {api.name_key(n) for n in api.BASE_MASTERS}
        if not wanted <= set(names):
            raise Stop("AUTOPILOT_BASE_PLUGINS_UNKNOWN")
        ccc = root.parent / "Skyrim.ccc"
        if api.ni_lookup(ccc) != "absent":
            body = _read_created(ccc, 1 << 20).decode("utf-8-sig")
            for line in body.splitlines():
                check()
                name = line.strip()
                if not name:
                    continue
                if len(api.ni_member(name, "Skyrim.ccc plugin")) != 1 or Path(name).suffix.lower() not in (".esm", ".esp", ".esl"):
                    raise Stop("AUTOPILOT_BASE_PLUGINS_UNKNOWN")
                if api.name_key(name) in names:
                    wanted.add(api.name_key(name))
        counts = {"full_plugins": 0, "light_plugins": 0}
        plugins = []
        for key in sorted(wanted):
            check()
            path = names[key]
            before = plain_file(path)
            with path.open("rb") as stream:
                head = stream.read(8)
            # ni_plugin delegates to plugin_masters, which reads the TES4 body.
            # Bound that read before entering it; do not allocate an arbitrary header.
            if len(head) != 8 or head[:4] != b"TES4" or int.from_bytes(head[4:], "little") > 16 << 20:
                raise Stop("AUTOPILOT_BASE_PLUGINS_UNKNOWN")
            info = api.ni_plugin(path)
            after = plain_file(path)
            if any(getattr(before, k) != getattr(after, k) for k in ("st_dev", "st_ino", "st_size", "st_mtime_ns")):
                raise Stop("AUTOPILOT_BASE_PLUGINS_UNKNOWN")
            counts["light_plugins" if info["light"] else "full_plugins"] += 1
            plugins.append({"name": path.name, "light": info["light"]})
        if any(counts[k] > api.NEW_PLAN_ENGINE[k] for k in counts):
            raise Stop("AUTOPILOT_BASE_PLUGINS_UNKNOWN")
        return {"counts": counts, "plugins": plugins}
    except (OSError, ValueError, api.ModopsError):
        raise Stop("AUTOPILOT_BASE_PLUGINS_UNKNOWN") from None


def planning_request(hardware, policy, counters, default_plugins, runtime, ids):
    policy = api.toolkit_sibling("autonomy_synth").bound(policy)[1]
    hw = api.plan_hardware(hardware)
    budgets = {"disk_mib": min(hw["disk_free_mib"], max(0, policy["caps"]["disk_bytes"] - counters.get("disk_bytes", 0)) >> 20),
               "vram_mib": hw["vram_mib"], "ram_mib": hw["ram_mib"],
               **{k: api.NEW_PLAN_ENGINE[k] - default_plugins["counts"][k] for k in api.NEW_PLAN_ENGINE}}
    req = {"schema": api.NEW_PLAN_REQUEST, "game_runtime": runtime,
           "target_resolution": {k: hw["display"][k] for k in ("width", "height")},
           "required_categories": [], "optional_categories": [CATEGORY], "optional_dependencies": [], "pins": [], "exclude": [],
           "budgets": budgets, "search_limit": 100000, "exact_selection": sorted(ids)}
    return api.plan_request(req, automated=True)


def resolve_candidates(artifacts, catalogue, request, pins, prefix):
    """Monotonic eligibility/conflict fixpoint using the existing single-category ledger.

    Scratch ledger is NEW, never recovered here. Each update gets an immutable
    listed snapshot for the future coordinator to bind/recover; no shared/v1
    ledger semantics change. Synthesized dependencies are single required edges.
    """
    syn, autonomy = api.toolkit_sibling("autonomy_synth"), api.toolkit_sibling("autonomy")
    doc = syn.validate_structure(catalogue)
    rows = {c["id"]: c for c in doc["candidates"]}
    identities = doc["candidates"] + doc["catalogue"]["excluded_rows"]
    ids = {c["id"] for c in identities}
    if (len(ids) > MAX_ARCHIVES or any(c["categories"] != [CATEGORY] for c in identities)
            or set(request["exact_selection"]) != ids):
        raise Stop("AUTOPILOT_RESOLUTION_INVALID")
    _, pinned = owner_pins(pins)
    if pinned - ids:
        raise Stop("PIN_INVALID", "PIN_INVALID", 3)
    dependents = {cid: set() for cid in ids}
    for cid, row in rows.items():
        for dep in row["dependencies"] if row["dependencies"] != "unknown" else []:
            if dep["kind"] != "required" or len(dep["any_of"]) != 1:
                raise Stop("AUTOPILOT_RESOLUTION_INVALID")
            dependents[dep["any_of"][0]["id"]].add(cid)
    path = artifacts.path(f"work/{prefix}/ledger.json", mkdir=True)
    if api.ni_lookup(path) != "absent":
        raise Stop("AUTOPILOT_UNLISTED_FILE")
    previous_exclusions = artifacts.counters.get("exclusions", 0)
    if type(previous_exclusions) is not int or not 0 <= previous_exclusions <= artifacts.caps["exclusions"]:
        raise Stop("AUTOPILOT_ACCOUNTING_INVALID")
    exclusion_cap = artifacts.caps["exclusions"] - previous_exclusions
    ledger = autonomy.ExclusionLedger(path, dependents={k: frozenset(v) for k, v in dependents.items()},
                                     category_of=dict.fromkeys(ids, CATEGORY), required_categories=frozenset(),
                                     cap=max(1, exclusion_cap))
    remaining, snapshots = set(ids), []

    def exclude(cid, reason):
        if cid not in remaining:
            return
        artifacts.check()
        if not exclusion_cap:
            raise Stop("CAP_REACHED", "CAP_REACHED", 3)
        # Conservative scratch bound: at most 200 rows, IDs <= 128 chars,
        # reason <= 500, plus JSON escaping/metadata. Immutable copy charged too.
        bound = 2048 * (len(ids) + 1)
        artifacts.charge(bound)
        try:
            added = ledger.exclude(cid, reason)
        except autonomy.CapReached:
            raise Stop("CAP_REACHED", "CAP_REACHED", 3) from None
        remaining.difference_update(added)
        raw = _read_created(path, bound)
        rel = f"{prefix}/ledger-{len(snapshots) + 1}.json"
        artifacts.put(rel, raw, "resolve")
        snapshots.append(rel)
        artifacts.counters["exclusions"] = previous_exclusions + ledger.ledger_digest()[1]
        artifacts.checkpoint()

    while remaining:
        artifacts.check()
        live_request = dict(request, exact_selection=sorted(remaining))
        reasons = api.plan_eligibility(doc["catalogue"], rows, live_request)
        bad = [cid for cid in sorted(remaining) if reasons[cid]]
        if bad:
            for cid in bad:
                exclude(cid, reasons[cid][0])
            continue  # void pins BEFORE constructing the conflict graph
        graph = {cid: {c["candidate"] for c in rows[cid]["conflicts"]} & remaining for cid in remaining}
        keep = remaining & pinned
        if any(graph[cid] & keep for cid in keep):
            raise Stop("PINS_CONTRADICT", "PINS_CONTRADICT", 3)
        neighbours = set().union(*(graph[cid] for cid in keep)) if keep else set()
        if neighbours:
            for cid in sorted(neighbours):
                exclude(cid, "CONFLICT_WITH_OWNER_PIN")
            continue  # cascades can void another pin or split a component
        seen, tied = set(), set()
        for cid in sorted(remaining):
            if cid in seen:
                continue
            component, todo = set(), [cid]
            while todo:
                artifacts.check()
                current = todo.pop()
                if current not in component:
                    component.add(current)
                    todo.extend(graph[current] - component)
            seen.update(component)
            if len(component) > 1:
                if component & keep:
                    raise Stop("AUTOPILOT_RESOLUTION_INVALID")  # every pinned neighbour was already removed
                tied.update(component)
        if not tied:
            break
        for cid in sorted(tied):
            exclude(cid, "TIE_UNPINNED")
    totals = {k: sum(rows[cid]["resources"][k] for cid in remaining) for k in api.NEW_PLAN_BUDGETS}
    over = [{"key": k, "total": totals[k], "budget": request["budgets"][k]} for k in api.NEW_PLAN_BUDGETS
            if totals[k] > request["budgets"][k]]
    result = {"selected": sorted(remaining), "void_pins": sorted(pinned - remaining), "resource_totals": totals,
              "over_budget": over, "ledger": {"sha256": ledger.ledger_digest()[0], "inputs_sha256": ledger.inputs_sha256,
                                             "snapshots": snapshots, "entries": copy.deepcopy(ledger._entries)}}
    artifacts.json(prefix + "/resolution.json", result, "resolve")
    if not remaining:
        raise Stop("NOTHING_ELIGIBLE", "NOTHING_ELIGIBLE", 3, details=result)
    if over:
        raise Stop("OVER_BUDGET", "OVER_BUDGET", 3, details=result)
    return result


def plan_downloads(artifacts, candidates, requirements, policy, captured_on, runtime, hardware_rel, game_data, target, *, main=None):
    """Two synthesis attempts, one exact plan; no acquire/install or production preflight.

    Hardware must already be a listed artifact. Caller owns preflight/protection
    callbacks. Attempt numbers share the central counter with network retries.
    """
    artifacts.check()
    policy = api.toolkit_sibling("autonomy_synth").bound(policy)  # retain exact load_policy bytes, not a re-encoding
    config = policy[1]
    if config["caps"] != artifacts.caps:
        raise Stop("AUTOPILOT_POLICY_MISMATCH")
    if config["caps"]["attempts"] < 2:
        raise Stop("POLICY_ATTEMPTS_TOO_LOW", "CAP_REACHED", 3)
    owner_pins(config["owner_pins"])
    ids = [c["id"] for c in candidates]
    if not ids:
        raise Stop("NOTHING_ELIGIBLE", "NOTHING_ELIGIBLE", 3)
    if len(ids) != len(set(ids)) or len(ids) > MAX_ARCHIVES:
        raise Stop("AUTOPILOT_RESOLUTION_INVALID")
    hardware = _decode(artifacts.read(hardware_rel))
    defaults = default_plugin_slots(game_data, artifacts.check)
    req = planning_request(hardware, policy, artifacts.counters, defaults, runtime, ids)
    first = artifacts.attempt()
    artifacts.json(f"a{first}/default-plugins.json", defaults, "request")
    bootstrap = synthesize_attempt(artifacts, first, req, candidates, requirements, policy, captured_on)
    resolution = resolve_candidates(artifacts, bootstrap, req, config["owner_pins"], f"a{first}")
    final_request = dict(req, exact_selection=resolution["selected"])
    second = artifacts.attempt()
    rebound = synthesize_attempt(artifacts, second, final_request, candidates, requirements, policy, captured_on)
    def stable(doc):
        value = copy.deepcopy(doc)
        for key in ("id", "facts_sha256"):
            value["catalogue"].pop(key)
        return canonical(value)
    if stable(bootstrap) != stable(rebound):
        raise Stop("AUTOPILOT_SYNTHESIS_CHANGED")
    prefix = f"a{second}"
    args = ["--candidates", str(artifacts.path(prefix + "/catalogue.json")),
            "--request", str(artifacts.path(prefix + "/request.json")), "--hardware", str(artifacts.path(hardware_rel)),
            "--facts", str(artifacts.path(prefix + "/facts.json")), "--sources", str(artifacts.path(prefix + "/sources/anchor").parent),
            "--target-mo2", str(target)]
    # Recheck every bound planning input immediately before dispatch.
    for record in artifacts.files:
        if record["path"].startswith(prefix + "/") or record["path"] == hardware_rel:
            artifacts.read(record["path"])
    outcome = planning_command(artifacts, "plan", args, prefix + "/plan-command", prefix + "/plan.json", main=main)
    plan = planning_outcome(artifacts, outcome)
    order, selected = plan.get("install_order"), plan.get("selected")
    if (not isinstance(order, list) or len(order) != len(set(order)) or set(order) != set(resolution["selected"])
            or not isinstance(selected, list) or [r.get("id") for r in selected] != order):
        raise Stop("AUTOPILOT_SELECTION_CHANGED")
    return {"bootstrap_attempt": first, "plan_attempt": second, "resolution": resolution,
            "plan": plan, "plan_path": prefix + "/plan.json", "outcome": outcome}


class TrialStages:
    """Offline trial composition, NOT a run/resume controller or an authorization.

    The caller must already own the run and target and supply formal-save/activity
    guards. Each method takes a NEW attempt-scoped prefix; no listed output is
    overwritten. The installer alone owns its transaction, lock and rollback.
    """
    def __init__(self, artifacts, plan_rel, hardware_rel, target, trial, policy, *, before_mutation, owner_active):
        if not callable(before_mutation) or not callable(owner_active):
            raise Stop("AUTOPILOT_GUARD_MISSING")
        self.a, self.before_mutation, self.owner_active = artifacts, before_mutation, owner_active
        self.policy = api.toolkit_sibling("autonomy_synth").bound(policy)
        self.target = Path(os.path.abspath(target))
        plain_chain(self.target)
        self.target = self.target.resolve()
        api.ni_named_roots([("target", self.target)])
        if (api._acq_within(self.target, artifacts.root) or api._acq_within(artifacts.root, self.target)
                or not isinstance(trial, str) or not api.NI_LABEL.fullmatch(trial) or api.NEW_PLAN_RESERVED.fullmatch(trial)):
            raise Stop("AUTOPILOT_INPUT_INVALID")
        parent = artifacts.path(plan_rel).parent.relative_to(artifacts.root).as_posix()
        self.paths = {"plan": plan_rel, "hardware": hardware_rel,
                      **{k: f"{parent}/{k}.json" for k in ("candidates", "request", "facts")}}
        self.paths["candidates"] = f"{parent}/catalogue.json"
        self.sources = f"{parent}/sources"
        self.trial = trial
        self.plan, self.catalogue, self.rows = self.recheck()
        plan_sha = digest(artifacts.read(plan_rel))
        # Exact existing ni_verify_inputs identity algorithm, without invoking a
        # mutating check or trusting a report-supplied receipt path.
        iid = digest(json.dumps([api.NI_RECEIPT, plan_sha, trial, os.path.normcase(str(self.target))]).encode("utf-8"))[:12]
        self.install = {"install_id": iid, "path": self.target / "modops/new-installs" / iid / "receipt.json"}

    def recheck(self):
        a = self.a
        a.check()
        if self.policy[1]["caps"] != a.caps:
            raise Stop("AUTOPILOT_POLICY_MISMATCH")
        routes = self.policy[1]["acquisition"]["routes"]
        if "nexus_premium" in routes or "nexus_present" not in routes:
            raise Stop("ROUTE_WOULD_FETCH", "ROUTE_WOULD_FETCH", 3)
        raw = {key: a.read(rel) for key, rel in self.paths.items()}
        plan, cat, facts = (_decode(raw[k]) for k in ("plan", "candidates", "facts"))
        if (plan.get("schema") != api.NEW_PLAN_SCHEMA or plan.get("status") != "SELECTED" or plan.get("blocked") != []
                or plan.get("review", {}).get("policy_sha256") != digest(self.policy[0])
                or cat.get("catalogue", {}).get("qualification") != "automated-policy"):
            raise Stop("AUTOPILOT_EVIDENCE_INVALID")
        for key in ("candidates", "request", "hardware", "facts"):
            binding = plan.get("inputs", {}).get(key, {})
            if binding.get("sha256") != digest(raw[key]) or binding.get("bytes") != len(raw[key]):
                raise Stop("AUTOPILOT_EVIDENCE_INVALID")
        for source in facts["sources"]:
            body = a.read(self.sources + "/" + source["file"])
            if digest(body) != source["sha256"]:
                raise Stop("AUTOPILOT_EVIDENCE_INVALID")
        rows = {c["id"]: c for c in facts["candidates"]}
        items = plan.get("acquisition")
        if (not isinstance(items, list) or not items or [i.get("id") for i in items] != plan.get("install_order")
                or len({i["id"] for i in items}) != len(items)):
            raise Stop("AUTOPILOT_EVIDENCE_INVALID")
        for item in items:
            gate = rows.get(item["id"], {}).get("gate", {})
            if (item.get("retrieval", {}).get("route") != "nexus" or item.get("hash_trust") != "nexus-identity"
                    or gate.get("verdict") != "PASS" or gate.get("facts", {}).get("sha256") != item["sha256"]
                    or gate.get("facts", {}).get("route", {}).get("acquisition_route") != "nexus_present"):
                raise Stop("ROUTE_WOULD_FETCH", "ROUTE_WOULD_FETCH", 3)
        return plan, cat, rows

    def args(self, *, audit=False):
        self.recheck()
        pairs = [("--" + k, str(self.a.path(v))) for k, v in self.paths.items() if not (audit and k == "hardware")]
        return [v for pair in pairs for v in pair] + ["--sources", str(self.a.path(self.sources + "/anchor").parent),
                                                       "--target-mo2", str(self.target)]

    def mutation_check(self):
        self.a.check()
        self.before_mutation()
        self.recheck()

    def finish(self, result, prefix, *, installed=False, validate=None):
        """Immutable outcome record before advancing; active intent belongs to run.json."""
        desc = _decode(self.a.read(result))
        try:
            out = autopilot_outcome(self.a, result, owner_active=self.owner_active,
                                    expected_install=self.install if installed else None)
            if validate is not None:
                try:
                    validate(out)
                except (api.ModopsError, OSError, ValueError, KeyError, TypeError) as exc:
                    raise Stop("AUTOPILOT_EVIDENCE_INVALID", details={"cause": getattr(exc, "code", type(exc).__name__)}) from None
        except Stop as exc:
            self.a.json(prefix + "/outcome.json", {"stage": desc["stage"], "attempt": self.a.counters.get("attempts", 0),
                        "exit": desc["exit"], "code": exc.code, "terminal": exc.terminal, "details": exc.details,
                        "command": result, "report_sha256": digest(self.a.read(desc["report"])) if desc["report"] else None}, desc["stage"])
            raise
        self.a.json(prefix + "/outcome.json", {k: v for k, v in out.items() if k != "document"}
                    | {"command": result, "attempt": self.a.counters.get("attempts", 0)}, desc["stage"])
        return out

    @contextlib.contextmanager
    def scope(self, prefix, *, installing=False):
        with offline_seven_zip():
            if not installing:
                yield
                return
            # Existing automated install facts use tempfile.gettempdir(). Keep
            # that scratch inside the owned run, not the user's default temp.
            work = self.a.path(f"work/{prefix}/facts/anchor", mkdir=True).parent
            old_temp, old_prestate = tempfile.tempdir, api.ni_prestate
            def bounded_prestate(*args, **kwargs):
                self.a.check()
                value = old_prestate(*args, **kwargs)
                if len(api.plan_json_bytes(value)) > COMMAND_LIMIT:
                    raise Stop("CAP_REACHED", "CAP_REACHED", 3)
                return value
            tempfile.tempdir, api.ni_prestate = str(work), bounded_prestate
            try:
                yield
            finally:
                tempfile.tempdir, api.ni_prestate = old_temp, old_prestate

    def acquire(self, prefix, *, main=None):
        self.mutation_check()
        a = self.a
        local, total, largest = [], 0, 0
        supply = api.toolkit_sibling("autonomy_supply")
        for item in self.plan["acquisition"]:
            a.check()
            rel = f"q/{item['sha256']}/{item['file_name']}"
            a.read(f"q/{item['sha256']}/{supply.MARKER}")
            path = supply.quarantine(a.path(rel))
            observed = hash_download(path, min(supply.MAX_ARCHIVE, a.caps["download_bytes"]), a.check)
            expected = self.rows[item["id"]]["gate"]["facts"]
            if any(observed[k] != expected[k] for k in ("md5", "sha256", "size")):
                raise Stop("ARCHIVE_CHANGED")
            total += observed["size"]
            largest = max(largest, observed["size"])
            local.append(str(path.parent))
        # One copy, atomic rename (not a second copy), plus cache marker. Charge
        # conservatively again on replay, even when an identical cache hit wins.
        a.charge(total + len(api.ACQ_CACHE_ID))
        cache = a.path("cache")
        args = self.args() + ["--cache", str(cache), "--execute", "--max-mib", str(max(1, (largest + (1 << 20) - 1) >> 20)),
                              "--deadline-s", str(min(86400, a.caps["stage_wall_seconds"])), "--local", *local]
        with self.scope(prefix):
            result = _command(a, "acquire", args, prefix, prefix + "/manifest.json", main=main, dispatch_check=self.mutation_check)
        out = self.finish(result, prefix, validate=lambda out: self.verify_manifest(prefix + "/manifest.json"))
        return dict(out, manifest_path=prefix + "/manifest.json", outcome=result)

    def verify_manifest(self, manifest_rel):
        self.recheck()
        man = _decode(self.a.read(manifest_rel))
        _, binding = api.plan_input(self.a.path(self.paths["plan"]), "plan", allow_null=True, data=self.a.read(self.paths["plan"]))
        cands = {c["id"]: c for c in self.catalogue["candidates"]}
        cache = api.ni_manifest(man, self.plan, binding, self.plan["inputs"], cands)
        if cache != self.a.path("cache") or any(i["origin"] not in ("local", "cache") for i in man["items"]):
            raise Stop("AUTOPILOT_EVIDENCE_INVALID")
        archives = []
        for item in man["items"]:
            self.a.check()
            archives.append(api.ni_archive(cache, item))
        return man, archives

    def install_trial(self, manifest_rel, prefix, *, probe=False, main=None):
        self.mutation_check()  # a probe still writes disposable facts scratch
        with self.scope(prefix, installing=True):
            man, archives = self.verify_manifest(manifest_rel)
            supply = api.toolkit_sibling("autonomy_supply")
            lim = api.ni_default_limits()
            work = self.a.path(f"work/{prefix}/listing/anchor", mkdir=True).parent
            sizes, entries = [], 0
            for path in archives:
                self.a.check()
                _, listing = supply.list_archive(path, lim, work)
                sizes.append(sum(size or 0 for _, size in listing))
                entries += len(listing)
            placed = [self.rows[cid]["archive_facts"] for cid in self.plan["install_order"]]
            limit_mib = max(1, (max([*sizes, *(r["unpacked_bytes"] for r in placed)]) + (1 << 20) - 1) >> 20)
            max_files = max(1, entries + sum(len(r["installed_paths"]) + 1 for r in placed))
            if max_files > 200000 or limit_mib > 65536:
                raise Stop("CAP_REACHED", "CAP_REACHED", 3)
            # Archive-facts quarantine copy + extraction, installer extraction +
            # staged mapping. All three are bounded by the same CLI byte limit.
            # Include generous per-entry inventory/journal/receipt overhead and
            # a bounded prestate (plus atomic copies); reserve BEFORE dispatch.
            reserve = sum(i["bytes"] for i in man["items"]) + 3 * len(archives) * (limit_mib << 20)
            reserve += max_files * 16384 + len(archives) * (1 << 20) + 4 * COMMAND_LIMIT
            self.a.charge(reserve)
            args = self.args() + ["--manifest", str(self.a.path(manifest_rel)), "--trial", self.trial,
                                  "--max-extract-mib", str(limit_mib), "--max-files", str(max_files),
                                  "--deadline-s", str(min(86400, self.a.caps["stage_wall_seconds"]))]
            if not probe:
                args.append("--execute")
            stage = "install-probe" if probe else "install"
            result = _command(self.a, stage, args, prefix, prefix + "/receipt.json", main=main,
                              receipt_path=self.install["path"], dispatch_check=self.mutation_check)
        def validate(out):
            receipt = out["document"]
            if (receipt.get("plan", {}).get("sha256") != digest(self.a.read(self.paths["plan"]))
                    or receipt.get("manifest", {}).get("sha256") != digest(self.a.read(manifest_rel))
                    or receipt.get("inputs") != self.plan["inputs"] or receipt.get("review") != self.plan["review"]):
                raise Stop("AUTOPILOT_EVIDENCE_INVALID")
        out = self.finish(result, prefix, installed=True, validate=validate)
        return dict(out, receipt_path=prefix + "/receipt.json", outcome=result)

    def audit(self, receipt_rel, prefix, *, main=None):
        args = self.args(audit=True) + ["--receipt", str(self.install["path"]), "--record-overrides", "--container-layer"]
        expected = self.a.read(receipt_rel)
        if _read_created(self.install["path"], COMMAND_LIMIT) != expected:
            raise Stop("AUTOPILOT_FILE_CHANGED")
        with self.scope(prefix):
            result = _command(self.a, "audit", args, prefix, prefix + "/audit.json", main=main)
        def validate(out):
            desc = _decode(self.a.read(result))
            rep = _stage_report(self.a.read(desc["report"]), "audit-new-trial")
            binding = out["document"].get("receipt", {})
            if (rep["inputs"].get(str(self.install["path"])) != digest(expected) or binding.get("sha256") != digest(expected)
                    or binding.get("install_id") != self.install["install_id"] or binding.get("path") != str(self.install["path"])
                    or _read_created(self.install["path"], COMMAND_LIMIT) != expected):
                raise Stop("AUTOPILOT_EVIDENCE_INVALID")
        out = self.finish(result, prefix, validate=validate)
        return dict(out, audit_path=prefix + "/audit.json", outcome=result)

"""Pillar-4 decision engine: plugin writer helpers and Phase R, the deterministic verifier and
decision_lock.json replay for Phase S Action IR (M3, WC-26, WN-22).

Phase R must never import modops_models, modops_model_translate, urllib or http (X-01): Phase S output
reaches it only as untrusted JSON, through an injected propose_fn.
"""
import json, os, re, struct
from pathlib import Path
from modops_conflicts import COMPRESSED, decompress_record
import modops_contracts_leaf as contracts  # stateless leaf: no model, network or process imports
from modops_lstring import _sub_bytes
from modops_shared import atomic_replace_bytes, sha256_bytes
def tes4_bytes(raw_masters, record_count, description=b"ModOps CHT dictionary fill\0", *, grup_count=0):
    body = (_sub_bytes(b"HEDR", struct.pack("<fII", 1.71, record_count + grup_count, 0x800)) + _sub_bytes(b"CNAM", b"ModOps\0")
            + _sub_bytes(b"SNAM", description) + b"".join(_sub_bytes(b"MAST", r) + _sub_bytes(b"DATA", b"\0" * 8) for r in raw_masters))
    return b"TES4" + struct.pack("<II", len(body), 0x200) + struct.pack("<IIHH", 0, 0, 44, 0) + body
def compact_masters(used, pos):
    index = {k: i for i, k in enumerate(sorted(used, key=lambda k: pos.get(k, 0)))}
    return list(index), lambda k: (index[k[0]] << 24) | k[1] if k else 0
def read_record(f, pos, end, flags):
    f.seek(pos)
    head, body = f.read(24), f.read(end - pos - 24)
    return head, decompress_record(body) if flags & COMPRESSED else body
PHASE_SR_KINDS = contracts.PHASE_SR_KINDS
PROPOSAL_SCHEMA, LOCK_SCHEMA = "modops.phase-sr-proposal.v1", "modops.decision-lock.v1"
MAX_CANDIDATES, MAX_CONTEXT_BYTES, MAX_FULL, MAX_LIGHT, MAX_CHT_BYTES = 32, 16000, 244, 3800, 4096
_ENVELOPE_KEYS = frozenset(("schema", "kind", "input_state_sha256", "context_sha256", "proposals", "backend", "model",
                            "raw_sha256", "elapsed_s"))
_REQUIRED = ("schema", "kind", "input_state_sha256", "context_sha256", "proposals")
_PROPOSAL_KEYS = frozenset(("candidate_id", "rank", "directives"))
# Only keys whose every value the domain check re-verifies may be overridden by an untrusted proposal.
_DIRECTIVES = {"sort_order": {"order"}, "conflict_tiebreak": set(), "compat_patch_select": set(),
               "crash_hypothesis": set(), "cht_term_disambig": {"target"}, "fomod_choice": set()}
_ANCHOR_KINDS = frozenset(a[0] for a in contracts.CRASH_PARSE_ANCHORS)
_HEX64, _MD5 = re.compile(r"[0-9a-f]{64}\Z"), re.compile(r"[0-9a-f]{32}\Z")
_FOMOD_SIZE = {"SelectExactlyOne": (1, 1), "SelectAtMostOne": (0, 1), "SelectAtLeastOne": (1, 99)}
_FROZEN_KEYS = ("kind", "input_state_sha256", "rules_digest", "candidates")
def _canon(obj): return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
def _sha(obj): return sha256_bytes(_canon(obj))
def compute_input_state_sha256(state):
    keys = ("plugins_txt_rows", "loadorder_txt_rows", "winning_plugin_sha256_map", "loot_masterlist_sha256", "rules_sha256")
    return _sha({k: state[k] for k in keys})
def freeze_decision_context(kind, candidates, *, input_state_sha256, rules_digest, max_items=MAX_CANDIDATES):
    """Canonical, size-bounded context; the deep copy keeps later caller edits out of the hash."""
    if kind not in PHASE_SR_KINDS: raise ValueError("PHASE_SR_KIND_UNKNOWN")
    if not 0 < len(candidates) <= min(max_items, MAX_CANDIDATES): raise ValueError("PHASE_SR_CONTEXT_TOO_MANY")
    ids = [c.get("id") for c in candidates]
    if not all(isinstance(i, str) and i for i in ids) or len(set(ids)) != len(ids): raise ValueError("PHASE_SR_CANDIDATE_IDS")
    body = {"kind": kind, "input_state_sha256": input_state_sha256, "rules_digest": rules_digest,
            "candidates": sorted(json.loads(_canon(candidates)), key=lambda c: c["id"])}
    if len(_canon(body)) > MAX_CONTEXT_BYTES: raise ValueError("PHASE_SR_CONTEXT_TOO_LARGE")
    return {**body, "allowed_ids": sorted(ids), "context_sha256": _sha(body)}
def _envelope_problems(fc, env):
    if not isinstance(env, dict): return ["ENVELOPE_NOT_OBJECT"]
    out = [f"UNKNOWN_KEY:{k}" for k in sorted(set(env) - _ENVELOPE_KEYS, key=str)]
    out += [f"MISSING_KEY:{k}" for k in _REQUIRED if k not in env]
    if _sha({k: fc.get(k) for k in _FROZEN_KEYS}) != fc.get("context_sha256"): out.append("FROZEN_CONTEXT_TAMPERED")
    if out: return out
    if env["schema"] != PROPOSAL_SCHEMA: out.append("SCHEMA")
    out += [f"{k.upper()}_MISMATCH" for k in ("kind", "input_state_sha256", "context_sha256") if env[k] != fc[k]]
    props = env["proposals"]
    if not isinstance(props, list) or not 1 <= len(props) <= 3: return out + ["PROPOSAL_COUNT"]
    for p in props:
        if (not isinstance(p, dict) or set(p) - _PROPOSAL_KEYS or type(p.get("rank")) is not int
                or not isinstance(p.get("directives", {}), dict)):
            out.append("PROPOSAL_SHAPE")
        elif p.get("candidate_id") not in fc["allowed_ids"]: out.append("CANDIDATE_NOT_ALLOWED")
    return out
def _sort_order(c, r):
    order, bad = c["order"], []
    pos = {p.casefold(): i for i, p in enumerate(order)}
    if len(pos) != len(order): bad.append("DUPLICATE_PLUGIN")
    # I-2: a sort may only reorder, so an untrusted proposal can never add or silently drop an active plugin
    if set(pos) != {p.casefold() for p in r["active"]}: bad.append("ACTIVE_SET_MISMATCH")
    masters = {k.casefold(): v for k, v in r.get("masters", {}).items()}
    for p in order:
        for m in masters.get(p.casefold(), []):
            if m.casefold() not in pos: bad.append(f"MISSING_MASTER:{m}")
            elif pos[m.casefold()] >= pos[p.casefold()]: bad.append(f"MASTER_INVERSION_OR_CYCLE:{p}")
    present = [t.casefold() for t in r.get("lod_tail", []) if t.casefold() in pos]
    if [p.casefold() for p in order[len(order) - len(present):]] != present: bad.append("LOD_TAIL_ORDER")
    light = {p.casefold() for p in r.get("light", [])}
    full = sum(p.casefold() not in light for p in order)
    if full > MAX_FULL or len(order) - full > MAX_LIGHT: bad.append("PLUGIN_BUDGET")
    if {s.casefold() for s in r.get("save_plugins", [])} - set(pos): bad.append("SAVE_PLUGIN_REMOVED")
    return bad
def _conflict_tiebreak(c, r):
    active = {p.casefold() for p in r["active"]}
    bad = [f"MISSING_MASTER:{m}" for m in c.get("masters", []) if m.casefold() not in active]
    if c["winner"].casefold() not in active: bad.append("WINNER_INACTIVE")
    if c.get("deleted_navmesh", True) or c.get("deleted_persistent_refs", 1): bad.append("DELETED_RECORD_WINS")
    if c.get("protected_subrecords_lost", 1): bad.append("PROTECTED_SUBRECORD_LOST")
    if c.get("xedit_errors", 1): bad.append("XEDIT_ERRORS")
    return bad
def _compat_patch_select(c, r):
    e = r["catalog"].get(c["entry"])
    if e is None: return ["NOT_IN_CATALOGUE"]
    nexus = e.get("modid") and e.get("fileid") and _MD5.match(str(e.get("md5", "")))
    bad = [] if _HEX64.match(str(e.get("sha256", ""))) or nexus else ["UNPINNED"]
    active = {p.casefold() for p in r["active"]}
    bad += [f"MISSING_MASTER:{m}" for m in e.get("requires", []) + e.get("patch_for", []) if m.casefold() not in active]
    light = bool(e.get("light"))
    if r["full_count"] + (not light) > MAX_FULL or r["light_count"] + light > MAX_LIGHT: bad.append("PLUGIN_BUDGET")
    return bad
def _crash_hypothesis(c, r):
    anchors = r.get("parsed_crash", {}).get("anchors", [])
    bad = [] if any(a.get("mod") == c["mod"] and a.get("kind") in _ANCHOR_KINDS for a in anchors) else ["UNCORROBORATED"]
    return bad + ([] if c["mod"] in r.get("quarantinable", ()) else ["NOT_QUARANTINABLE"])
def _cht_term_disambig(c, r):
    dst = c["target"]
    bad = [] if contracts.placeholder_tokens(c["source"]) == contracts.placeholder_tokens(dst) else ["PLACEHOLDER_MISMATCH"]
    if len(dst.encode("utf-8")) > MAX_CHT_BYTES: bad.append("TOO_LONG")
    if (leak := contracts.script_class(contracts.body(dst), frozenset(r.get("simplified_only", ())))): bad.append(f"SCRIPT_LEAK:{leak}")
    if contracts.missing_glyphs(dst, r.get("glyphs", frozenset())): bad.append("GLYPH_MISSING")
    return bad
def _fomod_choice(c, r):  # r["fomod_escalation"] is the deterministic solver's own payload, never the model's
    esc, pick = r["fomod_escalation"], c["choice"]
    bad = [] if all(c["key"][k] == esc[k] for k in contracts.FOMOD_KEY_FIELDS) else ["FOMOD_KEY_MISMATCH"]
    if not isinstance(pick, list) or len(set(pick)) != len(pick) or set(pick) - {x["name"] for x in esc["candidates"]}:
        return bad + ["FOMOD_CHOICE_UNKNOWN"]
    low, high = _FOMOD_SIZE.get(esc["group_type"], (1, 1))
    return bad + ([] if low <= len(pick) <= high else ["FOMOD_GROUP_SIZE"])
_CHECKS = {"sort_order": _sort_order, "conflict_tiebreak": _conflict_tiebreak, "compat_patch_select": _compat_patch_select,
           "crash_hypothesis": _crash_hypothesis, "cht_term_disambig": _cht_term_disambig, "fomod_choice": _fomod_choice}
def verify_proposal(frozen_ctx, envelope, *, rules_ctx):
    """Pure and in memory (0 disk writes); the first ranked candidate passing every domain check wins."""
    reasons = _envelope_problems(frozen_ctx, envelope)
    if reasons: return {"status": "PHASE_R_REJECTED", "reasons": reasons, "selected_id": None}
    by_id, kind = {c["id"]: c for c in frozen_ctx["candidates"]}, frozen_ctx["kind"]
    for p in sorted(envelope["proposals"], key=lambda p: p["rank"]):
        directives = p.get("directives", {})
        try:
            bad = (["UNKNOWN_DIRECTIVE_KEY"] if set(directives) - _DIRECTIVES[kind] else
                   _CHECKS[kind]({**by_id[p["candidate_id"]], **directives}, rules_ctx))
        except (AttributeError, KeyError, TypeError, ValueError) as exc:
            bad = [f"MALFORMED:{type(exc).__name__}"]
        if not bad: return {"status": "PHASE_R_ACCEPTED", "reasons": [], "selected_id": p["candidate_id"], "directives": directives}
        reasons += [f"{p['candidate_id']}:{b}" for b in bad]
    return {"status": "PHASE_R_REJECTED", "reasons": reasons, "selected_id": None}
def compile_decision_lock(frozen_ctx, verdict):
    """Deterministic lock bytes: sorted keys, no timestamps, LF."""
    if verdict["status"] != "PHASE_R_ACCEPTED": raise ValueError("PHASE_R_NOT_ACCEPTED")
    lock = {"schema": LOCK_SCHEMA, "selected_id": verdict["selected_id"], "directives": verdict["directives"],
            **{k: frozen_ctx[k] for k in ("kind", "input_state_sha256", "context_sha256")}}
    return json.dumps(lock, sort_keys=True, indent=1, ensure_ascii=False).encode("utf-8") + b"\n"
def verify_replay_determinism(compile_fn, frozen_ctx, verdict):
    one, two = compile_fn(frozen_ctx, verdict), compile_fn(frozen_ctx, verdict)
    return {"replay_byte_identical": one == two, "sha256": sha256_bytes(one), "bytes": one}
def replay_decision_lock(frozen_ctx, lock_bytes, *, rules_ctx):
    """Re-verify a sealed decision with zero model calls; any drift in state, context or bytes rejects."""
    try:
        lock = json.loads(lock_bytes)
        env = {"schema": PROPOSAL_SCHEMA, **{k: lock[k] for k in ("kind", "input_state_sha256", "context_sha256")},
               "proposals": [{"candidate_id": lock["selected_id"], "rank": 1, "directives": lock["directives"]}]}
    except (ValueError, KeyError, TypeError):
        return {"status": "PHASE_R_REJECTED", "reasons": ["LOCK_UNREADABLE"], "selected_id": None}
    verdict = verify_proposal(frozen_ctx, env, rules_ctx=rules_ctx)
    if verdict["status"] == "PHASE_R_ACCEPTED" and (lock.get("schema") != LOCK_SCHEMA
                                                    or compile_decision_lock(frozen_ctx, verdict) != lock_bytes):
        verdict = {"status": "PHASE_R_REJECTED", "reasons": ["LOCK_BYTES_DRIFT"], "selected_id": None}
    return verdict
def run_phase_sr(frozen_ctx, *, baseline_fn, rules_ctx, propose_fn=None, lock_path=None, compile_fn=compile_decision_lock):
    """Replay a valid lock (0 Phase S calls), else verify one Phase S proposal, else the deterministic baseline."""
    lock = Path(lock_path) if lock_path else None
    if lock and lock.is_file():
        verdict = replay_decision_lock(frozen_ctx, lock.read_bytes(), rules_ctx=rules_ctx)
        if verdict["status"] == "PHASE_R_ACCEPTED": return {**verdict, "outcome": "REPLAYED_LOCK", "phase_s_calls": 0}
    if propose_fn is None: return _fallback(frozen_ctx, baseline_fn, ["PHASE_S_DISABLED"], 0)
    try:
        envelope = propose_fn(frozen_ctx)
    except Exception as exc:  # Phase S is untrusted and optional: any failure means the baseline
        return _fallback(frozen_ctx, baseline_fn, [f"PHASE_S_FAILED:{type(exc).__name__}"], 1)
    verdict = verify_proposal(frozen_ctx, envelope, rules_ctx=rules_ctx)
    if verdict["status"] != "PHASE_R_ACCEPTED": return _fallback(frozen_ctx, baseline_fn, verdict["reasons"], 1)
    replay = verify_replay_determinism(compile_fn, frozen_ctx, verdict)
    if not replay["replay_byte_identical"]: return _fallback(frozen_ctx, baseline_fn, ["REPLAY_NOT_BYTE_IDENTICAL"], 1)
    # PID-suffixed temp: concurrent sealers of one lock never share a temp file
    if lock: atomic_replace_bytes(lock, compile_decision_lock(frozen_ctx, verdict), suffix=f".{os.getpid()}.tmp")
    return {**verdict, "outcome": "PHASE_R_ACCEPTED", "phase_s_calls": 1, "replay_sha256": replay["sha256"]}
def _fallback(frozen_ctx, baseline_fn, reasons, calls):
    return {"status": "PHASE_R_REJECTED", "outcome": "FALLBACK_DETERMINISTIC", "reasons": reasons, "selected_id": None,
            "phase_s_calls": calls, "result": baseline_fn(frozen_ctx)}

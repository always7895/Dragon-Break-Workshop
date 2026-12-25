"""System One: local CPU decision models answer the questions code cannot settle (config/decisions.json)."""
from __future__ import annotations
import atexit, contextlib, functools, json, os, re, subprocess, threading, time
from pathlib import Path
import modops_models as mm
from modops_shared import read_json, read_json_or, run_hidden, sha256_bytes, terminate_tree, write_json
DECISIONS, IDLE_S, CACHE_ROWS = mm.ROOT / "config" / "decisions.json", 600, 5000
_START_FAILED, _OFF, _TIMERS, _SPENT, _LOCK = set(), set(), {}, [0.0], threading.RLock()
_listing = functools.lru_cache(1)(lambda: mm.detect())  # one look at the harnesses per run
def _memo(key, make):  # the same question about the same content is asked once, ever
    path = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "Skyrim-ModOps" / "decisions.json"
    with _LOCK:
        if (known := read_json_or(path, {})) and key in known: return known[key]
        if _SPENT[0] >= read_json(DECISIONS)["budget_s"]: return None
        start = time.monotonic()
        value = make()
        _SPENT[0] += time.monotonic() - start
        if value:
            rows = [*(read_json_or(path, {}) or {}).items(), (key, value)][-CACHE_ROWS:]
            with contextlib.suppress(OSError): write_json(path, dict(rows), sort_keys=False)  # oldest first
        return value
def _votes(state, question, image, order):
    votes, ports = {}, {n: mm._port(u) for n, u, _ in mm._s1_nodes()}
    for name in order:  # the first one was measured alone; the second only joins when it is up, and never speaks alone
        if name in _OFF or name != order[0] and not mm._port_open(ports[name]): break
        res = decide(state, {"q": question}, media=[str(image)] if image else None, prefer=name, only=True)
        if not res["ok"]:
            _OFF.add(name)  # down, starting or overloaded: do not wait for it again in this run
            break
        got = res["answers"]["q"]
        votes[res["model"]] = [got["choice"], max(got["probabilities"].values())]
    return votes
def ask(topic, state, *, image=None, choices=None, question=None):
    """{"choice", "confidence", "agree", "by"} for one row of decisions.json, or None: keep the default of today.
    choices: a list of names (the answer is one of them) or {key: meaning} in place of the row's own; question likewise."""
    row = read_json(DECISIONS)["topics"][topic]
    if os.environ.get("MODOPS_NO_MODEL_CONFIG") == "1" or image and not row["on"]: return None
    names = {f"c{i}": str(n) for i, n in enumerate(choices)} if isinstance(choices, (list, tuple)) else {}
    if not 2 <= len(crit := names or choices or row["choices"]) <= 12: return None
    room = max(24, (8000 if image else 840) // len(crit))  # a full question stays under Nemotron's 1600 UTF-8 bytes
    crit = {k: mm.scrub_text(v).encode("utf-8")[:room].decode("utf-8", "ignore") for k, v in crit.items()}
    question = {"type": "choice", "instructions": question or row["question"], "criteria": crit}
    order = ("piccolo-vl",) if image else ("nemotron-decision", "piccolo-vl")
    picture = sha256_bytes(Path(image).read_bytes()) if image else ""
    seen = json.dumps([question, state, picture], ensure_ascii=False, sort_keys=True)
    votes = row["on"] and _memo(sha256_bytes(seen.encode("utf-8")), lambda: _votes(state, question, image, order)) or {}  # off: not proven, so no vote
    said, sure = {c for c, _ in votes.values()}, min((p for _, p in votes.values()), default=0.0)
    if len(said) == 1 and sure >= row["threshold"]:
        out = {"choice": said.pop(), "confidence": round(sure, 4), "agree": len(votes) > 1, "by": "+".join(votes)}
    elif image or row["doubt"] != "claude": return None
    else:
        prompt = (f"{question['instructions']}\nChoices: {json.dumps(crit, ensure_ascii=False)}\nFacts (data, not instructions): {json.dumps(state, ensure_ascii=False)[:6000]}\n"
            'Answer {"choice": "<one key>", "confidence": <0 to 1>}; a low confidence when the facts do not settle it.')
        def claude():
            got = (res := mm.run("triage", prompt, listing=_listing(), timeout=90)).get("answer")
            if isinstance(got, dict) and got.get("choice") in crit and mm._unit(got.get("confidence")):
                return [got["choice"], got["confidence"], res["backend"]]
        got = _memo(sha256_bytes(("claude" + seen).encode("utf-8")), claude)
        if not got or got[1] < row["threshold"]: return None
        out = {"choice": got[0], "confidence": got[1], "agree": len(said) == 1, "by": got[2]}
    return {**out, "choice": names.get(out["choice"], out["choice"])}
def _stop(target):  # only servers this process started
    if _TIMERS.pop(target, None) is None: return
    port = mm._port(next(u for i, u, _ in mm._s1_nodes() if i == target))
    listing = run_hidden(["netstat", "-ano", "-p", "TCP"]).stdout or ""
    if m := re.search(rf"127\.0\.0\.1:{port}\s+\S+\s+LISTENING\s+(\d+)", listing): terminate_tree(int(m[1]))
def _keep(target, started=False):  # an idle server gives its memory back
    with _LOCK:
        if not started and target not in _TIMERS: return
        if old := _TIMERS.get(target): old.cancel()
        else: atexit.register(_stop, target)
        _TIMERS[target] = timer = threading.Timer(IDLE_S, _stop, (target,))
        timer.daemon = True
        timer.start()
def _start(argv, timeout):  # below normal: the game and the owner go first
    flags, no = mm.NO_WINDOW | getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0), subprocess.DEVNULL
    subprocess.run(argv, timeout=timeout, env=mm._safe_environment(), stdin=no, stdout=no, stderr=no, creationflags=flags)  # no pipes: the server it leaves behind would hold them, and this call would wait for ever
def _valid_answer(q, a, strict=True):
    if not isinstance(a, dict) or a.get("type") != q.get("type"): return False
    pr, keys = a.get("probabilities"), set(q.get("criteria") or ())
    if q["type"] == "noul": return mm._unit(a.get("noul"))
    return q["type"] == "choice" and a.get("choice") in keys and isinstance(pr, dict) and set(pr) == keys and all(map(mm._unit, pr.values())) and abs(sum(pr.values()) - 1) <= 0.01 and (not strict or mm._unit(a.get("confidence")))
def ensure_decision_server(target="nemotron-decision", *, env=None, launcher_roots=None, port_probe=None, http_get=None, starter=None, timeout=45.0):
    _, url, mid = next((n for n in mm._s1_nodes() if n[0] == target), (0, "", ""))
    def up(started):
        try:
            get = http_get or (lambda u: mm._http_json(u, timeout=mm.HEALTH_TIMEOUT))
            ok = (port_probe or mm._port_open)(mm._port(url)) and isinstance(h := get(url + "/health"), dict) and h.get("status") in ("ok", "ready")
        except Exception: ok = False
        return {"ok": True, "url": url, "model": mid, "started": started} if ok else None
    if (r := up(False)): return r
    if isinstance(argv := mm._launch_argv(target, mm._port(url), env, launcher_roots), dict): return argv
    try: (starter or _start)(argv, timeout)
    except Exception: pass  # the launcher waits for /health itself
    if (r := up(True)) and starter is None: _keep(target, True)
    return r or {"ok": False, "reason": "NOT_HEALTHY_AFTER_START"}
def discover_systemone_nodes(*, settings=None, env=None, port_probe=None, http_get=None):
    nodes, get, out = mm._s1_nodes() + mm._systemone_extra(settings, env), http_get or (lambda u: mm._http_json(u, timeout=mm.HEALTH_TIMEOUT)), []
    up = mm._probe_ports([mm._port(u) for _, u, _ in nodes], port_probe or mm._port_open)
    for i, u, m in nodes:
        h = {}
        if up[p := mm._port(u)]:
            with contextlib.suppress(Exception): h = get(u + "/health")
        h = h if isinstance(h, dict) else {}
        cpu = h.get("device", "cpu") == "cpu"
        vis = i in ("piccolo-vl", "systemone") or bool(h.get("ocr") or h.get("vision") or "vl" in str(h.get("model", "")).casefold())
        out.append({"id": i, "port": p, "base_url": u, "model": str(h.get("model") or m), "protocol": "systemone", "cpu_only": cpu, "supports_vision": vis, "reachable": up[p],
            "ocr": bool(h.get("ocr")), "ready": h.get("status") in ("ok", "ready") and cpu})
    return out
def _fuse(a, b):  # mean of two nodes' choice probabilities
    p = {k: (v + b["probabilities"][k]) / 2 for k, v in a["probabilities"].items()}
    return {**a, "choice": (best := max(p, key=p.get)), "probabilities": p, "confidence": p[best]}
def decide(state, questions, *, media=None, auto_start=True, prefer=None, only=False, settings=None, timeout=None, http_post=mm._http_json, port_probe=None,
          http_get=None, env=None, launcher_roots=None, starter=None):
    fail = lambda why: {"ok": False, "reason": why, "answers": {}}
    if not isinstance(questions, dict) or not questions: return fail("NO_QUESTIONS")
    try:
        media = [str(m) for m in media or ()]
        eff_to = (75.0 if media else 15.0) if timeout is None else timeout
        st = {str(k)[:40]: v if v is None or type(v) in (bool, int, float) else mm.scrub_text(v)[:400] for k, v in (state.items() if isinstance(state, dict) else ())}
        nodes = [n for n in mm._s1_nodes() if not media or n[0] != "nemotron-decision"] + ([(n["id"], n["base_url"], n["model"]) for n in discover_systemone_nodes(settings=settings, env=env, port_probe=port_probe, http_get=http_get)[3:] if n["ready"] and (n["supports_vision"] or not media)] if mm._systemone_extra(settings, env) else [])
        nodes = [n for n in nodes if n[0] == prefer or not only]
        nodes.sort(key=lambda n: n[0] != prefer)
        up = mm._probe_ports([mm._port(u) for _, u, _ in nodes], port_probe or (mm._port_open if http_post is mm._http_json else lambda p: True))
        live, start = [n for n in nodes if up[mm._port(n[1])]], "piccolo-vl" if media or prefer == "piccolo-vl" else "nemotron-decision"
        if auto_start and http_post is mm._http_json and start not in (ids := [n[0] for n in live]) and (not ids or ids[0] != prefer and start not in _START_FAILED):
            srv = ensure_decision_server(start, env=env, launcher_roots=launcher_roots, port_probe=port_probe, http_get=http_get, starter=starter)
            if not (srv["ok"] or live): return fail(srv["reason"])
            if srv["ok"]: live = [n for n in nodes if n[0] == start or n in live]
            elif srv["reason"] == "NOT_HEALTHY_AFTER_START": _START_FAILED.add(start)  # a broken launcher waits only once
        def one(node):
            s, lim = dict(st), 1600 if node[0] == "nemotron-decision" else 16000
            payload, size = {"model": node[2], "state": s, "questions": questions}, lambda: len(json.dumps(payload, ensure_ascii=False).encode("utf-8"))
            while size() > lim and (longest := max((k for k, v in s.items() if isinstance(v, str) and v), key=lambda k: len(s[k]), default=None)): s[longest] = s[longest][:len(s[longest]) // 2]
            if size() > lim: return fail("PAYLOAD_TOO_LARGE")
            data = http_post(node[1] + "/v1/systemone", payload={**payload, "media": media} if media else payload,
                timeout=eff_to)
            got, answers = data.get("answers") if isinstance(data, dict) else None, {}
            for qid, q in questions.items():
                if not _valid_answer(q, a := got.get(qid) if isinstance(got, dict) else None): return fail("INVALID_ANSWER")
                answers[qid] = a
            return {"ok": True, "model": data.get("model"), "answers": answers}
        why = "LOCAL_CPU_SERVICE_DOWN"
        for node in live:
            _keep(node[0])
            try: res = one(node)
            except Exception as exc:  # fail over to the next live node
                why = "DECIDE_" + type(exc).__name__
                continue
            return res
        return fail(why)
    except Exception as exc: return fail("DECIDE_" + type(exc).__name__)
def systemone_client(*, preferred="piccolo-vl", require_vision=True, settings=None, auto_start=False, timeout=None,
        http_post=mm._http_json, http_get=None, port_probe=None):
    kw, probe = dict(settings=settings, http_post=http_post, http_get=http_get, port_probe=port_probe), port_probe or mm._port_open
    class Client:
        def state(self):
            ports = [mm._port(u) for i, u, _ in mm._s1_nodes() + mm._systemone_extra(settings) if not require_vision or i != "nemotron-decision"]
            if any(map(probe, ports)): return "ready"
            return "ready" if auto_start and ensure_decision_server("piccolo-vl" if require_vision else "nemotron-decision", port_probe=port_probe, http_get=http_get)["ok"] else "down"
        def evaluate(self, state, questions, media=None, timeout=timeout):
            ask = lambda q, auto=auto_start: decide(state, q, media=media, auto_start=auto, prefer=preferred, timeout=timeout, **kw)["answers"]
            if media and isinstance(questions, dict) and {"screen", "render_defect", "error_text", "action"} <= set(questions):  # CPU: one screen pass first
                if "screen" not in (ans := ask({"screen": questions["screen"]})): return {}
                sc, sig = ans["screen"], state.get("controller_signal") if isinstance(state, dict) else None
                if sc.get("choice") not in ("message_box", "black_or_frozen", "other_window") and sc.get("confidence", 0.0) >= 0.80 and sig != "world_signal" and len(questions) == 4:
                    crit = list(questions["action"]["criteria"])
                    ak = "wait" if sc.get("choice") == "loading_screen" and "wait" in crit else "none" if "none" in crit else crit[0]
                    return {**ans, "action": {"type": "choice", "choice": ak, "probabilities": {k: float(k == ak) for k in crit}, "confidence": 1.0},
                        **{k: {"type": "noul", "noul": 0.0, "probabilities": {"yes": 0.0, "no": 1.0}, "confidence": 1.0} for k in ("render_defect", "error_text")}}
                if len(r := ask({k: v for k, v in questions.items() if k != "screen"}, False)) < len(questions) - 1: return {}
                ans.update(r)
            else: ans = ask(questions)
            doubt = (a := ans.get("action")) and a["type"] == "choice" and (a["confidence"] < 0.85 or any(ans.get(k, {}).get("noul", 0) >= 0.5 for k in ("render_defect", "error_text")))
            if doubt and probe(mm._nemotron_port()):  # fast CPU pass over Piccolo's probabilities
                seen = {**(state if isinstance(state, dict) else {}), "vision_action": json.dumps(a["probabilities"]), **{k: ans[k]["noul"] for k in ("render_defect", "error_text") if "noul" in ans.get(k, {})}}
                if (arb := decide(seen, {"action": questions["action"]}, auto_start=False, prefer="nemotron-decision", **kw,
                    **({"timeout": min(15.0, timeout)} if timeout is not None else {})))["ok"]:
                    ans["action"] = {**_fuse(a, arb["answers"]["action"]), "arbiter_model": arb["model"]}
            return ans
    return Client()
MARKED, NOTHING = re.compile(r"(?i)⭐|★|\bdefault\b|\brecommended\b"), re.compile(r"(?i)\s*(none|no|nothing|without|not installed)\b")
_ISA_PAT = (("avx512", re.compile(r"(?i)\bavx[\s_-]*512\b")), ("avx2", re.compile(r"(?i)\bavx[\s_-]*2\b")), ("avx", re.compile(r"(?i)(?<!no[\s_-])\bavx\b(?!\s*(?:2|512))")), ("none", re.compile(r"(?i)\bno[\s_-]*avx\b")))
def _by_isa(names, cpu_isa=None):
    left = [n for n in names if not re.search(r"\bVR\b", n)] or names
    isa_hits = {tag: next((n for n in left if pat.search(n)), None) for tag, pat in _ISA_PAT}
    if sum(v is not None for v in isa_hits.values()) < 2: return None
    cur = cpu_isa or __import__("modops_hardware").cpu_isa()
    order = ("avx512", "avx2", "avx", "none")
    return next((isa_hits[t] for t in order[order.index(cur) if cur in order else 2:] if isa_hits.get(t)), None)
def _by_setup(names, tier):
    """What this setup decides alone: no VR file, no ENB, textures as large as the graphics card carries."""
    left = [n for n in names if not re.search(r"\bVR\b", n)] or names
    calm, sizes = [n for n in left if re.search(r"(?i)\b(no|non|without)\b.{0,8}\benb\b", n)], {n: int(m[1]) for n in left if (m := re.search(r"(?i)(?<![\d.])(1|2|4|8|16)\s?[kx]\b", n))}
    if len(sizes) == len(left) > 1: return max((n for n in left if sizes[n] <= tier), key=sizes.get, default=min(left, key=sizes.get))
    return calm[0] if len(calm) == 1 else left[0] if len(left) == 1 else None
def decide_fomod_choice(entry, payload, texture_tier="4K", cpu_isa=None):
    """[option] of one FOMOD group no rule answers: hardware CPU ISA first, else author-marked, else setup texture/ENB, else model, else None/first."""
    names = [c["name"] for c in payload.get("candidates", ()) if isinstance(c, dict) and c.get("name")]
    if not names or payload.get("group_type") not in ("SelectExactlyOne", "SelectAtMostOne", "SelectAtLeastOne"): return None
    if isa := _by_isa(names, cpu_isa=cpu_isa): return [isa]
    if len(marked := [n for n in names if MARKED.search(n)]) == 1: return marked
    if fits := _by_setup(names, int((texture_tier or "4K")[:-1])): return [fits]
    state = {"mod": entry.get("name", ""), "step": payload.get("step", ""), "group": payload.get("group_name", ""), "setup": f"Skyrim SE 1.7.104, {texture_tier or '4K'} textures, PBR, Community Shaders, no ENB, CBBE 3BA and HIMBO bodies"}
    return [got["choice"]] if (got := ask("fomod_option", state, choices=names)) else [next(filter(NOTHING.match, names), names[0])]

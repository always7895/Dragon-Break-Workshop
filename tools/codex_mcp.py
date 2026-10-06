"""ChatGPT code review over MCP for Skyrim-ModOps (stdio, standard library only).

The Codex app's CLI (codex.exe) has no `mcp-server` command, so this small wrapper runs `codex exec` read-only on the
exact bytes of a diff file and returns the review. Register it as {"command": "python", "args": ["-B", "tools/codex_mcp.py"]}
with the checkout as working directory.

Model: GPT-6 Astra at reasoning effort xhigh (極高), the owner's reviewer since 2026-09-27. ChatGPT's "Pro" is a chat model
Codex does not serve (HTTP 400 for gpt-6-pro, 2026-09-26); tools/chatgpt_review.py reaches it in the browser instead.
CODEX_REVIEW_CHAIN sets another order, e.g. "gpt-6-astra@max,gpt-6-sol@xhigh"; the next model runs only when Codex's own
error events say the previous one is out of quota or not available to this login, and any other failure ends the job.
A model the login rejected is skipped for SKIP_DAYS unless codex.exe changes.

A review can outlast an MCP client's wait (Pi gives up after 60 s), so codex_review_start returns a job at once and
codex_review_result waits at most 50 s per call. Prompt, events, stderr and review stay in private-evidence/reviews/codex/<job>/.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "private-evidence" / "reviews" / "codex"
SERVER = {"name": "skyrim-modops-codex", "version": "1"}
PROTOCOLS = ("2025-06-18", "2025-03-26", "2024-11-05")
DEFAULT_CHAIN = "gpt-6-astra@xhigh"
EFFORTS = ("none", "minimal", "low", "medium", "high", "xhigh", "max", "ultra")
MAX_DIFF = 1_000_000
MAX_WAIT = 50
SKIP_DAYS = 7
OUT_OF_QUOTA = re.compile(r"usage limit|usage_limit|rate limit|rate_limit|quota|\b429\b|too many requests", re.I)
NO_MODEL = re.compile(r"model_not_found|not supported|unsupported model|unknown model|invalid model|does not exist", re.I)
VERDICT = re.compile(r"REVIEW_VERDICT=(NO_ACTIONABLE_FINDINGS|FINDINGS)\b")
JOB_ID = re.compile(r"\d{8}T\d{9}Z-[0-9a-f]{8}")
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
PUBLIC = ("job", "state", "verdict", "model", "effort", "diff", "diff_sha256", "evidence", "started", "finished", "attempts",
          "usage", "error", "review")
PROMPT = """You are the independent code reviewer for Skyrim-ModOps. The repository is your working directory and its AGENTS.md is the \
project contract. Review only this diff: {path} (SHA256 {sha}). Read other files for context, but change nothing and run \
neither the game, MO2 nor network tools.

Report actionable findings only: bugs, regressions, broken AGENTS.md rules or safety boundaries, and changed behaviour without \
a test. For each finding give file and line, what goes wrong, and a concrete reproduction or failing input. Leave out style, \
naming and preferences.{focus}

Finish with exactly one line: REVIEW_VERDICT=NO_ACTIONABLE_FINDINGS, or REVIEW_VERDICT=FINDINGS followed by the count.

--- diff ---
{diff}"""

LOCK = threading.Lock()
JOBS: dict[str, dict] = {}


class ToolError(Exception):
    """A refusal the caller can act on; returned as an isError tool result, never as a protocol error."""


def now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def review_chain() -> list[tuple[str, str | None]]:
    chain = []
    for item in os.environ.get("CODEX_REVIEW_CHAIN", DEFAULT_CHAIN).split(","):
        m = re.fullmatch(r"\s*([A-Za-z0-9][A-Za-z0-9._-]*)(?:@([a-z]+))?\s*", item)
        if not m or (m.group(2) and m.group(2) not in EFFORTS):
            raise ToolError(f"CODEX_REVIEW_CHAIN entry {item!r} is not model or model@effort ({', '.join(EFFORTS)})")
        chain.append((m.group(1), m.group(2)))
    if len(chain) > 4:
        raise ToolError("CODEX_REVIEW_CHAIN takes at most 4 models")
    return chain


def codex_command() -> list[str]:
    exe = os.environ.get("CODEX_EXE")
    if not exe:
        local = os.environ.get("LOCALAPPDATA")
        found = sorted(Path(local, "OpenAI", "Codex", "bin").glob("*/codex.exe"), key=lambda p: p.stat().st_mtime) if local else []
        exe = str(found[-1]) if found else shutil.which("codex")
    if not exe or not Path(exe).is_file():
        raise ToolError("codex CLI not found: install the Codex app or set CODEX_EXE")
    return [exe]


def rejected_models() -> dict:
    try:
        data = json.loads((EVIDENCE / "models-unavailable.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def known_rejected(model: str, exe: list[str]) -> bool:
    seen = rejected_models().get(model)
    try:
        age = datetime.datetime.now(datetime.timezone.utc) - datetime.datetime.fromisoformat(seen["at"])
        return seen.get("codex") == exe[0] and datetime.timedelta(0) <= age < datetime.timedelta(days=SKIP_DAYS)
    except (AttributeError, KeyError, TypeError, ValueError):  # a damaged record only costs one more try
        return False


def remember_rejected(model: str, exe: list[str], error: str) -> None:
    data = rejected_models() | {model: {"codex": exe[0], "at": now(), "error": error[:300]}}
    (EVIDENCE / "models-unavailable.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def save(job: dict) -> None:
    with LOCK:
        data = {k: job.get(k) for k in PUBLIC}
    (Path(job["evidence"]) / "job.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def update(job: dict, **fields) -> None:
    with LOCK:
        job.update(fields)
    save(job)


def kill_tree(proc: subprocess.Popen) -> None:
    if proc.poll() is None and os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True, creationflags=NO_WINDOW)
    if proc.poll() is None:
        proc.kill()


def read_events(path: Path) -> tuple[list[str], bool, dict | None, str | None]:
    """Codex's error messages, whether the turn failed, token usage and final agent message from its --json event stream."""
    errors, failed, usage, message = [], False, None, None
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(ev, dict):
            continue
        if ev.get("type") == "error":
            errors.append(str(ev.get("message")))
        elif ev.get("type") == "turn.failed":
            failed = True
            errors.append(str((ev.get("error") or {}).get("message")))
        elif ev.get("type") == "turn.completed":
            usage = ev.get("usage")
        elif ev.get("type") == "item.completed" and (ev.get("item") or {}).get("type") == "agent_message":
            message = ev["item"].get("text")
    return errors, failed, usage, message


def run_attempt(job: dict, exe: list[str], model: str, effort: str | None, prompt: bytes, deadline: float) -> dict:
    n, d = len(job["attempts"]) + 1, Path(job["evidence"])
    events, errs, last = d / f"events-{n}.jsonl", d / f"stderr-{n}.txt", d / f"review-{n}.md"
    argv = exe + ["exec", "--json", "--ephemeral", "--ignore-user-config", "-c", 'windows.sandbox="elevated"', "-s", "read-only",
                  "-C", str(ROOT), "-m", model, "-o", str(last)]
    argv += ["-c", f'model_reasoning_effort="{effort}"'] if effort else []
    record = {"model": model, "effort": effort, "argv": argv[1:] + ["-"], "started": now()}
    start = time.monotonic()
    with events.open("wb") as out, errs.open("wb") as err:
        proc = subprocess.Popen(argv + ["-"], stdin=subprocess.PIPE, stdout=out, stderr=err, cwd=ROOT, creationflags=NO_WINDOW)
        with LOCK:
            job["proc"] = proc
        try:
            proc.stdin.write(prompt)
            proc.stdin.close()
        except OSError:
            pass
        try:
            code = proc.wait(timeout=max(1.0, deadline - time.monotonic()))
        except subprocess.TimeoutExpired:
            kill_tree(proc)
            proc.wait()
            code = None
    errors, failed, usage, message = read_events(events)
    review = last.read_text(encoding="utf-8", errors="replace").strip() if last.is_file() else (message or "").strip()
    error = " | ".join(errors) or errs.read_text(encoding="utf-8", errors="replace")[-1000:].strip()
    if code is None:
        outcome = "timeout"
    elif code == 0 and review and not failed:  # error events alone can be retries that later succeeded
        outcome = "ok"
    elif any(OUT_OF_QUOTA.search(e) for e in errors):
        outcome = "out_of_quota"
    elif any(NO_MODEL.search(e) for e in errors):
        outcome = "model_unavailable"
    else:
        outcome = "failed"
    return record | {"exit_code": code, "outcome": outcome, "seconds": round(time.monotonic() - start, 1), "usage": usage,
                     "error": None if outcome == "ok" else error[:1000], "review": review if outcome == "ok" else None}


def run_job(job: dict, exe: list[str], prompt: bytes, deadline: float) -> None:
    try:
        last = ""
        for model, effort in job["chain"]:
            if known_rejected(model, exe):
                with LOCK:
                    job["attempts"].append({"model": model, "effort": effort, "outcome": "skipped",
                                            "error": f"this login rejected the model in the last {SKIP_DAYS} days"})
                continue
            attempt = run_attempt(job, exe, model, effort, prompt, deadline)
            review = attempt.pop("review")
            with LOCK:
                job["attempts"].append(attempt)
            save(job)
            last = f"{model}: {attempt['error']}"
            if attempt["outcome"] == "model_unavailable":
                remember_rejected(model, exe, attempt["error"] or "")
            if attempt["outcome"] == "ok":
                found = VERDICT.findall(review)
                (Path(job["evidence"]) / "review.md").write_text(review + "\n", encoding="utf-8")
                update(job, state="done", model=model, effort=effort, review=review, usage=attempt["usage"],
                       verdict=found[-1] if found else "UNPARSED")
                return
            if attempt["outcome"] not in ("out_of_quota", "model_unavailable"):
                update(job, state="failed", error=f"{model}: {attempt['outcome']}: {attempt['error']}")
                return
        update(job, state="failed", error=f"every model in the chain is out of quota or not available to this login; last {last[:500]}")
    except Exception as exc:  # a crash here must still end the job
        update(job, state="failed", error=f"{type(exc).__name__}: {str(exc)[:300]}")
    finally:
        with LOCK:
            job.pop("proc", None)
            job["finished"] = now()
        save(job)
        job["done"].set()


def int_arg(args: dict, name: str, default: int, low: int, high: int) -> int:
    value = args.get(name, default)
    if type(value) is not int or not low <= value <= high:
        raise ToolError(f"{name} must be an integer from {low} to {high}")
    return value


def review_start(args: dict) -> dict:
    raw = args.get("diff_path")
    if not isinstance(raw, str) or not raw.strip():
        raise ToolError("diff_path must name the diff file to review")
    path = Path(raw) if Path(raw).is_absolute() else ROOT / raw
    if not path.is_file():
        raise ToolError(f"not a file: {path}")
    data = path.read_bytes()
    if not 0 < len(data) <= MAX_DIFF:
        raise ToolError(f"the diff must hold 1 to {MAX_DIFF} bytes")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise ToolError("the diff must be UTF-8") from None
    focus = args.get("focus", "")
    if not isinstance(focus, str) or len(focus) > 2000:
        raise ToolError("focus must be text of at most 2000 characters")
    minutes = int_arg(args, "timeout_minutes", 90, 5, 240)
    chain, exe = review_chain(), codex_command()
    sha = hashlib.sha256(data).hexdigest()
    with LOCK:
        busy = [j["job"] for j in JOBS.values() if j["state"] == "running"]
    if busy:
        raise ToolError(f"review {busy[0]} is still running; one review at a time")
    stamp = datetime.datetime.now(datetime.timezone.utc)
    jid = f"{stamp:%Y%m%dT%H%M%S}{stamp.microsecond // 1000:03d}Z-{sha[:8]}"
    d = EVIDENCE / jid
    try:
        d.mkdir(parents=True)
    except FileExistsError:
        raise ToolError(f"review {jid} already exists; start again in a second") from None
    prompt = PROMPT.format(path=path, sha=sha, diff=text, focus=f"\n\nAlso check: {focus.strip()}" if focus.strip() else "")
    (d / "prompt.md").write_bytes(prompt.encode("utf-8"))  # the exact bytes Codex reads on stdin
    job = {"job": jid, "state": "running", "diff": str(path), "diff_sha256": sha, "evidence": str(d), "started": now(),
           "chain": chain, "attempts": [], "done": threading.Event()}
    with LOCK:
        JOBS[jid] = job
    save(job)
    threading.Thread(target=run_job, args=(job, exe, prompt.encode("utf-8"), time.monotonic() + minutes * 60), daemon=True).start()
    return view(job) | {"chain": [m + (f"@{e}" if e else "") for m, e in chain],
                        "next": "call codex_review_result with this job until state is done or failed"}


def view(job: dict) -> dict:
    with LOCK:
        return {k: job.get(k) for k in PUBLIC if job.get(k) is not None}


def review_result(args: dict) -> dict:
    jid = args.get("job")
    if not isinstance(jid, str) or not JOB_ID.fullmatch(jid):
        raise ToolError("job must be an id returned by codex_review_start")
    wait = int_arg(args, "wait_seconds", 45, 0, MAX_WAIT)
    job = JOBS.get(jid)
    if job:
        job["done"].wait(wait)
        return view(job)
    path = EVIDENCE / jid / "job.json"
    if not path.is_file():
        raise ToolError(f"unknown review {jid}")
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("state") == "running":
        data |= {"state": "lost", "error": "the server running this review stopped before it finished"}
    return {k: v for k, v in data.items() if v is not None}


TOOLS = {
    "codex_review_start": (review_start, "Start a review by Codex on the owner's ChatGPT plan (read-only) of the exact bytes of a diff "
                           "file; returns a job at once. Model gpt-6-astra at xhigh unless CODEX_REVIEW_CHAIN says otherwise. "
                           "One review at a time.", {
        "diff_path": {"type": "string", "description": "Diff file, absolute or relative to the checkout"},
        "focus": {"type": "string", "maxLength": 2000, "description": "Extra points the reviewer must check"},
        "timeout_minutes": {"type": "integer", "minimum": 5, "maximum": 240, "default": 90}}, ["diff_path"], False),
    "codex_review_result": (review_result, "State of a review job; waits up to wait_seconds for it to finish. Done jobs carry the review, "
                            "REVIEW_VERDICT, the model and effort that ran, every attempt and token usage.", {
        "job": {"type": "string"}, "wait_seconds": {"type": "integer", "minimum": 0, "maximum": MAX_WAIT, "default": 45}}, ["job"], True),
}


def tool_list() -> list[dict]:
    return [{"name": name, "description": desc, "annotations": {"readOnlyHint": ro, "openWorldHint": True},
             "inputSchema": {"type": "object", "properties": props, "required": req, "additionalProperties": False}}
            for name, (_, desc, props, req, ro) in TOOLS.items()]


def call_tool(name: str, args) -> dict:
    if name not in TOOLS:
        return {"content": [{"type": "text", "text": f"unknown tool {name!r}"}], "isError": True}
    func, _, props, _, _ = TOOLS[name]
    try:
        if not isinstance(args, dict) or set(args) - set(props):
            raise ToolError(f"arguments must be an object with only: {', '.join(props)}")
        result = func(args)
    except ToolError as exc:
        return {"content": [{"type": "text", "text": str(exc)}], "isError": True}
    except Exception as exc:  # unreadable files, a CLI that cannot start
        return {"content": [{"type": "text", "text": f"{type(exc).__name__}: {str(exc)[:300]}"}], "isError": True}
    return {"content": [{"type": "text", "text": json.dumps(result, ensure_ascii=False)}]}


def handle(msg) -> dict | None:
    """The JSON-RPC answer to one message, or None for notifications and stray responses."""
    if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0":
        return {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "invalid request"}}
    if "method" not in msg or "id" not in msg:
        return None
    mid, method, params = msg["id"], msg["method"], msg.get("params") if isinstance(msg.get("params"), dict) else {}
    if method == "initialize":
        asked = params.get("protocolVersion")
        result = {"protocolVersion": asked if asked in PROTOCOLS else PROTOCOLS[0], "capabilities": {"tools": {"listChanged": False}},
                  "serverInfo": SERVER, "instructions": "Codex review of a Skyrim-ModOps diff: codex_review_start, then "
                  "codex_review_result until done. Independent review and safety/CI requirements remain mandatory under AGENTS.md; JEV is advisory only, and final acceptance belongs to the owner."}
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": tool_list()}
    elif method == "tools/call":
        result = call_tool(params.get("name"), params.get("arguments", {}))
    else:
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"method not found: {method}"}}
    return {"jsonrpc": "2.0", "id": mid, "result": result}


def shutdown() -> None:
    """No Codex process outlives this server or the shell command."""
    with LOCK:
        procs = [j["proc"] for j in JOBS.values() if j.get("proc")]
    for proc in procs:
        kill_tree(proc)


def review_cli(path: str, out=None) -> int:
    """`python tools/codex_mcp.py review <diff>`: the same review from a shell, waiting until it ends."""
    out = out or sys.stdout.buffer
    try:
        job = review_start({"diff_path": path})
        sys.stderr.write(f"review {job['job']}: {', '.join(job['chain'])}\n")
        result = review_result({"job": job["job"], "wait_seconds": 0})
        while result["state"] == "running":
            result = review_result({"job": job["job"], "wait_seconds": MAX_WAIT})
    except ToolError as exc:
        sys.stderr.write(f"{exc}\n")
        return 2
    finally:
        shutdown()
    out.write(json.dumps(result, ensure_ascii=False, indent=1).encode("utf-8") + b"\n")
    out.flush()
    return 0 if result["state"] == "done" else 1


def main() -> int:
    out = sys.stdout.buffer
    try:
        for raw in sys.stdin.buffer:
            if not raw.strip():
                continue
            try:
                msg = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                answer = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}}
            else:
                answer = handle(msg)
            if answer is not None:
                out.write(json.dumps(answer, ensure_ascii=False).encode("utf-8") + b"\n")
                out.flush()
    finally:  # the client went away
        shutdown()
    return 0


if __name__ == "__main__":
    sys.exit(review_cli(sys.argv[2]) if len(sys.argv) == 3 and sys.argv[1] == "review" else main())

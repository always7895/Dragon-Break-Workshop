"""ChatGPT code review in the browser through the owner's chatgpt-web-mcp server (standard library only).

    python -B tools/chatgpt_review.py review <diff file> [--focus TEXT]

Owner decision (2026-09-26): reviews go to ChatGPT through the local MCP server D:\\chatgpt-web-mcp\\src\\index.js
(CHATGPT_WEB_MCP overrides the path), answer tier Pro first and 极高 (extra high) only when Pro is out of quota, and no
pointless requests. The driver starts that server over stdio and selects the Pro tier on the page (a UI action: nothing is
sent). Only when the page itself refuses Pro (its tier slider reaches its end without a Pro tier) does it select 极高; any
other failure stops the review with nothing sent. It then sends one review prompt holding the exact diff bytes and a token
unique to this attempt, in a new chat, and ends the server. It sends no second prompt and can call no other tool.

The answer is read directly from the review browser over the Chrome DevTools protocol, read-only: on 2026-09-27 ChatGPT's
page no longer carried the message markers chatgpt-web-mcp looks for, so the server read every chat as empty. Accepted
only when the page shows this attempt's token in its user message, no stop button, and an answer whose last block is a
plain paragraph holding a well-formed REVIEW_VERDICT, unchanged since the previous read.

The browser runs on its own Chrome profile and state (CHATGPT_REVIEW_HOME, default ~/.chatgpt-web-mcp-skyrim; the owner's
signed-in profile was copied there on 2026-09-27), so another project using chatgpt-web-mcp never drives the same page.
Only the rate-limit circuit breaker stays shared: both profiles are the same ChatGPT account. The driver starts that
browser itself when no Chrome of that profile listens: from an elevated shell Chrome relaunches itself de-elevated and
the first process exits, which chatgpt-web-mcp takes for a failed start; the server then attaches to the recorded port.
Evidence: private-evidence/reviews/chatgpt/<job>/.
"""
from __future__ import annotations

import argparse
import base64
import datetime
import hashlib
import json
import math
import os
import queue
import re
import secrets
import shutil
import socket
import struct
import subprocess
import sys
import threading
import time
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "private-evidence" / "reviews" / "chatgpt"
ENTRY = os.environ.get("CHATGPT_WEB_MCP", r"D:\chatgpt-web-mcp\src\index.js")
HOME = Path(os.environ.get("CHATGPT_REVIEW_HOME") or Path.home() / ".chatgpt-web-mcp-skyrim").expanduser().resolve()
PRO, XHIGH = "Pro", "极高"
ALLOWED = ("chatgpt_select_answer_tier", "chatgpt_send_message")
MAX_DIFF = 200_000
POLL_S = 20
MAX_FRAME = 4_000_000  # bytes of one server message line, and of one DevTools message
MAX_PENDING = 2_000  # server lines waiting to be read
SUBMIT_GRACE_S = 180  # a sent prompt must show up as this attempt's chat within this time
FINAL = re.compile(r"REVIEW_VERDICT=(NO_ACTIONABLE_FINDINGS|FINDINGS [1-9]\d*)")
NO_PRO = "没有切换到 Pro"  # chatgpt-web-mcp's refusal when the tier slider holds no Pro option
PROMPT = """You are the independent code reviewer for Skyrim-ModOps, a private Python and PowerShell toolkit that updates and \
tests a Skyrim Special Edition modlist through Mod Organizer 2. Review token {token}. Review only the diff below: {name} (SHA256 \
{sha}). You cannot open the repository, so judge from the diff and say where context is missing instead of guessing. Do not \
ask me questions; answer in one message.

Report actionable findings only: bugs, regressions, unsafe file or process handling, broken fail-closed behaviour and changed \
behaviour without a test. For each finding give file and line, what goes wrong, and a concrete reproduction or failing input. \
Leave out style, naming and preferences.{focus}

End the answer with the verdict alone as its own final paragraph, after a blank line, in plain text and not in code: REVIEW_VERDICT=NO_ACTIONABLE_FINDINGS, or REVIEW_VERDICT=FINDINGS followed by the count.

--- diff ---
{diff}"""
# Read-only view of the review page, called with this attempt's token. Written against ChatGPT's layout of 2026-09-27.
# The answer is the first assistant turn after the user turn that shows the token, with no other user turn between; its
# verdict is the last line of its last block when that block is a paragraph without code, links or other quoted content.
PAGE_JS = r"""((token) => {
  const text = (e) => (e ? (e.innerText || '').trim() : '');
  const turns = [...document.querySelectorAll(
      "[data-chatgpt-search-unit-key$=':user'], [data-message-author-role='user'], [data-markdown-text-style='assistant-message']")]
    .filter((e, i, all) => !all.some((o) => o !== e && o.contains(e)));
  const isUser = (e) => !e.matches("[data-markdown-text-style='assistant-message']");
  const mine = turns.map((e, i) => (isUser(e) && text(e).slice(0, 4000).includes(token) ? i : -1)).filter((i) => i >= 0).at(-1);
  const next = mine === undefined ? null : turns[mine + 1];
  const answer = next && !isUser(next) ? next : null;
  let block = answer ? answer.lastElementChild : null;
  while (block && !text(block)) block = block.previousElementSibling;
  const plain = !!block && block.tagName === 'P' && !block.querySelector('code, pre, kbd, samp, a, img, input, button, svg');
  const shown = (b) => { const st = getComputedStyle(b); return b.getClientRects().length > 0 && st.visibility !== 'hidden' && st.display !== 'none'; };
  const stop = [...document.querySelectorAll('button')].some((b) =>
    shown(b) && /stop|停止/i.test((b.getAttribute('data-testid') || '') + ' ' + (b.getAttribute('aria-label') || '')));
  const lines = plain ? block.innerText.split('\n').map((l) => l.trim()).filter(Boolean) : [];
  return JSON.stringify({url: location.href, mine: mine !== undefined, answer: text(answer), stop,
                         verdict_line: lines.length ? lines.at(-1) : null});
})"""


class ReviewError(Exception):
    pass


def server_command() -> list[str]:
    entry = Path(ENTRY).resolve()
    node = shutil.which("node")
    if not node or not entry.is_file():
        raise ReviewError(f"node or the chatgpt-web-mcp entry is missing: {entry}")
    return [node, str(entry)]


def isolated_env(home: Path | None = None) -> dict:
    """chatgpt-web-mcp settings that give this driver its own browser, page, lock and state (absolute paths)."""
    home = Path(home or HOME).expanduser().resolve()
    return {"CHATGPT_WEB_PROFILE": str(home / "chrome-profile"), "CHATGPT_WEB_BROWSER_STATE": str(home / "browser-state.json"),
            "CHATGPT_WEB_RUNTIME_STATE": str(home / "runtime-state.json"), "CHATGPT_WEB_OPERATION_LOCK": str(home / "browser-operation.lock"),
            "CHATGPT_WEB_NETWORK_LOG": str(home / "network-diagnostics.jsonl"),
            "CHATGPT_WEB_CONTEXT_ARCHIVE_DIR": str(home / "conversation-context"), "CHATGPT_WEB_LANE": ""}


# ---------------------------------------------------------------- the review browser

def http_get(port: int, path: str, timeout_s: float = 3.0) -> bytes | None:
    """GET a loopback DevTools endpoint within an absolute deadline and a size cap; None on any failure."""
    deadline = time.monotonic() + timeout_s
    try:
        with socket.create_connection(("127.0.0.1", int(port)), timeout=timeout_s) as s:
            s.sendall(f"GET {path} HTTP/1.1\r\nHost: 127.0.0.1:{int(port)}\r\nConnection: close\r\n\r\n".encode("ascii"))
            data = b""
            while len(data) <= MAX_FRAME:
                head, sep, body = data.partition(b"\r\n\r\n")
                m = re.search(rb"(?im)^content-length:\s*(\d+)\s*$", head) if sep else None
                if m and len(body) >= int(m.group(1)):
                    break  # Chrome keeps the connection open after a complete response
                left = deadline - time.monotonic()
                if left <= 0:
                    return None
                s.settimeout(left)
                chunk = s.recv(65536)
                if not chunk:
                    break
                data += chunk
    except (OSError, ValueError, TypeError):
        return None
    head, _, body = data.partition(b"\r\n\r\n")
    m = re.search(rb"(?im)^content-length:\s*(\d+)\s*$", head)
    if len(data) > MAX_FRAME or not head.startswith((b"HTTP/1.1 200", b"HTTP/1.0 200")) or not m or len(body) < int(m.group(1)):
        return None  # Chrome always sends Content-Length; chunked or unbounded replies are refused
    return body[:int(m.group(1))]


def split_command_line(line: str) -> list[str]:
    """Windows argument splitting (CommandLineToArgvW), so a quoted whole argument is read the way Chrome reads it."""
    if not line.strip():
        return []
    import ctypes
    from ctypes import wintypes
    shell32, kernel32 = ctypes.WinDLL("shell32"), ctypes.WinDLL("kernel32")
    shell32.CommandLineToArgvW.restype = ctypes.POINTER(wintypes.LPWSTR)
    shell32.CommandLineToArgvW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_int)]
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    n = ctypes.c_int()
    argv = shell32.CommandLineToArgvW(line, ctypes.byref(n))
    if not argv:
        return []
    try:
        return [argv[i] for i in range(n.value)]
    finally:
        kernel32.LocalFree(ctypes.cast(argv, ctypes.c_void_p))


def arg_value(line: str, name: str) -> str | None:
    vals = [a.split("=", 1)[1] for a in split_command_line(line) if a.startswith(name + "=")]
    return vals[-1] if vals else None


def same_path(a: str | None, b: Path) -> bool:
    return bool(a) and os.path.normcase(str(Path(a).resolve())) == os.path.normcase(str(Path(b).resolve()))


def listening_pid(port: int) -> int | None:
    try:
        out = subprocess.run(["netstat", "-ano", "-p", "TCP"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=15,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    for line in out.splitlines():
        parts = line.split()
        if len(parts) >= 5 and parts[1] == f"127.0.0.1:{int(port)}" and parts[3].upper() == "LISTENING":
            return int(parts[4]) if parts[4].isdigit() else None
    return None


def process_command_line(pid: int) -> str:
    try:
        return subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command",
                               f"[Console]::OutputEncoding = [Text.Encoding]::UTF8; (Get-CimInstance Win32_Process -Filter 'ProcessId={int(pid)}').CommandLine"],
                              capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def owns_profile(port, profile: Path) -> bool:
    """The port belongs to a Chrome DevTools endpoint whose listening process runs exactly this --user-data-dir."""
    body = http_get(port, "/json/version")
    try:
        info = json.loads(body) if body else {}
    except ValueError:
        return False
    if not isinstance(info, dict) or not str(info.get("Browser", "")).startswith("Chrome/") \
            or not str(info.get("webSocketDebuggerUrl", "")).startswith(f"ws://127.0.0.1:{int(port)}/devtools/browser/"):
        return False
    pid = listening_pid(port)
    return same_path(arg_value(process_command_line(pid) if pid else "", "--user-data-dir"), profile)


def running_profile_ports(profile: Path) -> list[int | None]:
    """One entry per Chrome browser process already running on this profile: its DevTools port, or None when it runs
    without one. Chrome lets one process own a profile: a second start only opens a window there, so a new port never opens."""
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command",
                              "[Console]::OutputEncoding = [Text.Encoding]::UTF8; Get-CimInstance Win32_Process -Filter \"Name='chrome.exe'\" | ForEach-Object { $_.CommandLine }"],
                             capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    owners = []
    for line in out.splitlines():
        if "--type=" in line or not same_path(arg_value(line, "--user-data-dir"), profile):
            continue
        port = arg_value(line, "--remote-debugging-port")
        owners.append(int(port) if port and port.isdigit() else None)
    return owners


def chrome_path() -> Path:
    env = os.environ
    for c in [env.get("CHATGPT_WEB_CHROME"), env.get("LOCALAPPDATA") and Path(env["LOCALAPPDATA"], r"Google\Chrome\Application\chrome.exe"),
              env.get("PROGRAMFILES") and Path(env["PROGRAMFILES"], r"Google\Chrome\Application\chrome.exe"),
              env.get("PROGRAMFILES(X86)") and Path(env["PROGRAMFILES(X86)"], r"Google\Chrome\Application\chrome.exe")]:
        if c and Path(c).is_file():
            return Path(c)
    raise ReviewError("Chrome not found; set CHATGPT_WEB_CHROME")


def ensure_browser(home: Path | None = None, wait_s: float = 45, launch=None, owns=None, running=None) -> int:
    """The DevTools port of the review browser: the recorded one when this profile's Chrome answers there, else a Chrome
    started here. A port answered by anything else is left alone."""
    home = Path(home or HOME).expanduser().resolve()
    owns = owns or owns_profile
    profile, state_file = home / "chrome-profile", home / "browser-state.json"
    deadline = time.monotonic() + wait_s
    try:
        state = json.loads(state_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        state = {}
    port = state.get("port") if isinstance(state, dict) else None
    owners = (running or running_profile_ports)(profile)
    for candidate in ([port] if isinstance(port, int) else []) + [p for p in owners if p]:
        if owns(candidate, profile):
            if candidate != port:
                state_file.write_text(json.dumps({"port": candidate, "startedAt": int(time.time() * 1000), "profile": str(profile)}),
                                      encoding="utf-8")
            return candidate
    if owners:  # ours is running, but with no usable DevTools port (or none at all): a second start would only open a window
        raise ReviewError("a Chrome on the review profile is running without a usable DevTools port; close it and retry")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    argv = [str(chrome_path()), f"--user-data-dir={profile}", "--profile-directory=Default",
            f"--remote-debugging-port={port}", "--remote-debugging-address=127.0.0.1", "--no-first-run",
            "--no-default-browser-check", "--disable-background-mode", "--new-window", "https://chatgpt.com/"]
    (launch or (lambda a: subprocess.Popen(a, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                           close_fds=True)))(argv)
    while time.monotonic() < deadline:
        if owns(port, profile):
            state_file.write_text(json.dumps({"port": port, "startedAt": int(time.time() * 1000), "profile": str(profile)}),
                                  encoding="utf-8")
            return port
        time.sleep(0.5)
    raise ReviewError(f"the review browser did not open its DevTools port {port} within {int(wait_s)} s")


class DevTools:
    """A minimal DevTools protocol client over one WebSocket (RFC 6455, client side), every read bounded in time and size."""

    def __init__(self, ws_url: str, timeout_s: float):
        u = urllib.parse.urlsplit(ws_url)
        if u.scheme != "ws" or u.hostname != "127.0.0.1":
            raise ReviewError(f"not a loopback DevTools socket: {ws_url}")
        self.deadline = time.monotonic() + timeout_s
        try:
            self.sock = socket.create_connection((u.hostname, u.port), timeout=timeout_s)
        except OSError as exc:
            raise ReviewError(f"DevTools is not reachable: {exc}") from None
        key = base64.b64encode(os.urandom(16)).decode("ascii")
        self._send_raw((f"GET {u.path} HTTP/1.1\r\nHost: {u.hostname}:{u.port}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                           f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode("ascii"))
        head = b""
        while b"\r\n\r\n" not in head:
            head += self._recv(1)
            if len(head) > 16384:
                raise ReviewError("DevTools handshake too long")
        accept = base64.b64encode(hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()).decode()
        if not head.startswith(b"HTTP/1.1 101") or accept.encode() not in head:
            raise ReviewError("DevTools refused the WebSocket handshake")
        self.next_id = 0

    def _send_raw(self, data: bytes):
        try:
            self.sock.sendall(data)
        except OSError as exc:
            self.close()
            raise ReviewError(f"DevTools did not take the handshake: {exc}") from None

    def _recv(self, n: int) -> bytes:
        out = b""
        while len(out) < n:
            left = self.deadline - time.monotonic()
            if left <= 0:
                raise ReviewError("DevTools did not answer in time")
            try:
                self.sock.settimeout(left)
                chunk = self.sock.recv(n - len(out))
            except OSError as exc:  # a timeout included: every socket failure is a review failure
                raise ReviewError(f"DevTools did not answer in time: {exc}") from None
            if not chunk:
                raise ReviewError("DevTools closed the socket")
            out += chunk
        return out

    def _send(self, payload: bytes, opcode: int = 1):
        mask = os.urandom(4)
        n = len(payload)
        head = bytes([0x80 | opcode]) + (bytes([0x80 | n]) if n < 126 else bytes([0x80 | 126]) + struct.pack(">H", n)
                                         if n < 65536 else bytes([0x80 | 127]) + struct.pack(">Q", n))
        try:
            self.sock.settimeout(max(0.001, self.deadline - time.monotonic()))
            self.sock.sendall(head + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(payload)))
        except OSError as exc:
            raise ReviewError(f"DevTools did not take the request: {exc}") from None

    def _message(self) -> bytes:
        data = b""
        while True:
            b0, b1 = self._recv(2)
            n = b1 & 0x7F
            n = struct.unpack(">H", self._recv(2))[0] if n == 126 else struct.unpack(">Q", self._recv(8))[0] if n == 127 else n
            if len(data) + n > MAX_FRAME:
                raise ReviewError("DevTools message too large")
            body = self._recv(n)
            opcode = b0 & 0x0F
            if opcode == 8:
                raise ReviewError("DevTools closed the socket")
            if opcode == 9:
                self._send(body, 10)  # pong
                continue
            if opcode in (0, 1, 2):
                data += body
                if b0 & 0x80:
                    return data

    def evaluate(self, expression: str):
        self.next_id += 1
        mid = self.next_id
        self._send(json.dumps({"id": mid, "method": "Runtime.evaluate",
                               "params": {"expression": expression, "returnByValue": True}}).encode("utf-8"))
        while True:
            msg = json.loads(self._message().decode("utf-8"))
            if isinstance(msg, dict) and msg.get("id") == mid:
                result = (msg.get("result") or {}).get("result") or {}
                if "exceptionDetails" in (msg.get("result") or {}):
                    raise ReviewError("the page script failed")
                return result.get("value")

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass


def read_page(port: int, timeout_s: float, token: str) -> dict:
    """What the review browser's ChatGPT tab shows now for this attempt's token (read-only), within one deadline."""
    deadline = time.monotonic() + timeout_s
    body = http_get(port, "/json/list", min(timeout_s, 5))
    try:
        pages = [p for p in json.loads(body or b"[]") if isinstance(p, dict) and p.get("type") == "page"
                 and str(p.get("url", "")).startswith("https://chatgpt.com/")]
    except ValueError:
        pages = []
    if len(pages) != 1:
        raise ReviewError(f"the review browser must show exactly one ChatGPT tab; it shows {len(pages)}")
    left = deadline - time.monotonic()
    if left <= 0:
        raise ReviewError("reading the review page ran out of time")
    dt = DevTools(pages[0]["webSocketDebuggerUrl"], left)
    try:
        value = dt.evaluate(f"({PAGE_JS})({json.dumps(token)})")
    finally:
        dt.close()
    data = json.loads(value) if isinstance(value, str) else None
    if not isinstance(data, dict):
        raise ReviewError("the page script returned nothing")
    return data


def page_verdict(page: dict) -> str | None:
    """The verdict of this attempt's answer: no stop button shows, and the answer's last block is a plain-text paragraph
    whose last line is a whole, well-formed verdict (PAGE_JS rejects code, links or any other markup in that block)."""
    if page.get("stop") or not page.get("mine"):
        return None
    m = FINAL.fullmatch(str(page.get("verdict_line") or ""))
    return m.group(1) if m else None


# ---------------------------------------------------------------- the MCP server (select and send only)

def read_diff(path: Path) -> bytes:
    if not path.is_file():
        raise ReviewError(f"not a regular file: {path}")
    with path.open("rb") as fh:
        data = fh.read(MAX_DIFF + 1)
    if not 0 < len(data) <= MAX_DIFF:
        raise ReviewError(f"the diff must hold 1 to {MAX_DIFF} bytes")
    return data


class McpClient:
    """Newline-delimited JSON-RPC over the server's stdio; every request, write included, ends at its deadline."""

    def __init__(self, argv: list[str], errlog: Path):
        env = dict(os.environ, CHATGPT_WEB_PROBE_ENABLED="false")  # never a probe prompt, whatever the owner's .env says
        env.update(isolated_env())
        self.err = errlog.open("wb")
        self.proc = None
        try:
            self.proc = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.err, env=env,
                                         cwd=Path(argv[-1]).parents[1], creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            self.lines: queue.Queue = queue.Queue()
            self.overflow = False
            threading.Thread(target=self._read, daemon=True).start()
        except BaseException:
            self.kill()  # no helper threads here: starting one may be what failed
            self.err.close()
            raise
        self.next_id = 0

    def _read(self):
        """Queue the server's lines; an over-long line or a flood the driver does not consume ends the server."""
        while True:
            raw = self.proc.stdout.readline(MAX_FRAME + 1)
            if not raw:
                break
            if len(raw) > MAX_FRAME or self.lines.qsize() >= MAX_PENDING:
                self.overflow = True
                self.kill()
                break
            self.lines.put(raw)
        self.lines.put(None)

    def _write(self, line: bytes, deadline: float):
        """Write on a helper thread, so a server that stops reading cannot block past the deadline."""
        failed = []

        def run():
            try:
                self.proc.stdin.write(line)
                self.proc.stdin.flush()
            except OSError as exc:
                failed.append(exc)

        t = threading.Thread(target=run, daemon=True)
        t.start()
        t.join(max(0.0, deadline - time.monotonic()))
        if t.is_alive():
            self.kill()
            raise ReviewError("the chatgpt-web-mcp server stopped reading its input")
        if failed:
            raise ReviewError(f"the chatgpt-web-mcp server input is closed: {failed[0]}")

    def request(self, method: str, params: dict, timeout_s: float) -> dict:
        deadline = time.monotonic() + timeout_s
        self.next_id += 1
        mid = self.next_id
        self._write((json.dumps({"jsonrpc": "2.0", "id": mid, "method": method, "params": params}) + "\n").encode("utf-8"), deadline)
        while True:
            left = deadline - time.monotonic()
            if left <= 0:
                raise ReviewError(f"{method}: no answer within {int(timeout_s)} s")
            try:
                raw = self.lines.get(timeout=left)
            except queue.Empty:
                continue  # the deadline check above ends the loop
            if raw is None:
                if self.overflow:
                    raise ReviewError(f"{method}: the chatgpt-web-mcp server sent more output than allowed; it was ended")
                raise ReviewError(f"{method}: the chatgpt-web-mcp server exited")
            try:
                msg = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                continue  # not a JSON-RPC line
            if isinstance(msg, dict) and msg.get("id") == mid:
                if time.monotonic() > deadline:
                    raise ReviewError(f"{method}: no answer within {int(timeout_s)} s")
                if "error" in msg:
                    raise ReviewError(f"{method}: {msg['error']}")
                return msg.get("result") or {}

    def notify(self, method: str, timeout_s: float = 30):
        self._write((json.dumps({"jsonrpc": "2.0", "method": method}) + "\n").encode("utf-8"), time.monotonic() + timeout_s)

    def call(self, name: str, args: dict, timeout_s: float) -> tuple[bool, dict]:
        if name not in ALLOWED:
            raise ReviewError(f"refusing to call {name}: only {', '.join(ALLOWED)} are allowed")
        result = self.request("tools/call", {"name": name, "arguments": args}, timeout_s)
        text = "".join(c.get("text", "") for c in result.get("content") or [] if isinstance(c, dict))
        try:
            data = json.loads(text) if text else {}
        except json.JSONDecodeError:
            data = {"text": text}
        return bool(result.get("isError")), data if isinstance(data, dict) else {"value": data}

    def kill(self):
        if self.proc and self.proc.poll() is None:
            self.proc.kill()  # only the server: its dedicated browser stays, by the server's own design
        try:
            self.proc and self.proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            pass

    def close(self):
        """End the server within bounded time. The reader is a daemon thread and its pipe is never closed from here: a
        descendant that inherited stdout could hold it open, and closing a stream a reader waits on can block."""
        try:
            if self.proc and self.proc.poll() is None:
                closer = threading.Thread(target=lambda: self.proc.stdin.close(), daemon=True)
                closer.start()
                closer.join(5)
                self.proc.wait(timeout=5)
        except (RuntimeError, subprocess.TimeoutExpired):
            pass
        finally:
            self.kill()
            self.err.close()


def select_tier(client: McpClient, d: Path) -> str:
    failed, picked = client.call("chatgpt_select_answer_tier", {"answerTier": PRO}, 180)
    (d / "select-pro.json").write_text(json.dumps(picked, ensure_ascii=False, indent=1), encoding="utf-8")
    if not failed:
        return PRO
    # The one quota signal the page gives: its own refusal (the error text itself, not diagnostics that quote it) with the
    # tier slider pushed to its end and still no Pro tier on it.
    details = picked.get("details") if isinstance(picked.get("details"), dict) else {}
    observed = details.get("observed") if isinstance(details.get("observed"), dict) else {}
    at_end = isinstance(observed.get("now"), (int, float)) and observed.get("now") == observed.get("max")
    refused = isinstance(picked.get("error"), str) and picked["error"].startswith("能力档位" + NO_PRO)
    if not (refused and at_end and "pro" not in str(observed.get("current") or "").lower()):
        raise ReviewError(f"Pro could not be selected and the page does not show why; nothing was sent: {json.dumps(picked, ensure_ascii=False)[:300]}")
    failed, picked = client.call("chatgpt_select_answer_tier", {"answerTier": XHIGH}, 180)
    (d / "select-xhigh.json").write_text(json.dumps(picked, ensure_ascii=False, indent=1), encoding="utf-8")
    if failed:
        raise ReviewError(f"neither Pro nor {XHIGH} could be selected; nothing was sent")
    return XHIGH


def chat_of(url: str) -> str | None:
    m = re.match(r"https://chatgpt\.com/c/([0-9a-f-]{8,})", str(url or ""))
    return m.group(1) if m else None


def review(diff: Path, focus: str = "", timeout_min: float = 120, out=None, poll_s: float = POLL_S, reader=None) -> dict:
    if not (isinstance(timeout_min, (int, float)) and math.isfinite(timeout_min) and timeout_min > 0):
        raise ReviewError(f"timeout_min must be a positive finite number of minutes, not {timeout_min!r}")
    data = read_diff(diff)
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise ReviewError("the diff must be UTF-8") from None
    sha = hashlib.sha256(data).hexdigest()
    token = secrets.token_hex(8)
    stamp = datetime.datetime.now(datetime.timezone.utc)
    job = f"{stamp:%Y%m%dT%H%M%S}{stamp.microsecond // 1000:03d}Z-{sha[:8]}"
    d = EVIDENCE / job
    d.mkdir(parents=True)
    prompt = PROMPT.format(token=token, name=diff.name, sha=sha, diff=text, focus=f"\n\nAlso check: {focus.strip()}" if focus.strip() else "")
    (d / "prompt.md").write_bytes(prompt.encode("utf-8"))
    summary = {"job": job, "diff": str(diff), "diff_sha256": sha, "token": token, "evidence": str(d), "tier": None, "verdict": None}
    client = None
    try:
        if not (HOME / "chrome-profile" / "Default").is_dir():
            raise ReviewError(f"the review browser profile is missing: {HOME / 'chrome-profile'}")
        port = summary["browser_port"] = ensure_browser()
        read = reader or (lambda left: read_page(port, left, token))
        client = McpClient(server_command(), d / "server-stderr.txt")
        client.request("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                      "clientInfo": {"name": "skyrim-modops-review", "version": "1"}}, 120)
        client.notify("notifications/initialized")
        summary["tier"] = select_tier(client, d)
        failed, sent = client.call("chatgpt_send_message", {"prompt": prompt, "newChat": True, "answerTier": summary["tier"],
                                                            "wait": False}, 300)
        (d / "send.json").write_text(json.dumps(sent, ensure_ascii=False, indent=1), encoding="utf-8")
        client.close()
        client = None  # nothing more goes through the server: the answer is read from the page
        if failed or not sent.get("sent"):
            raise ReviewError(f"the prompt was not confirmed as sent: {json.dumps(sent, ensure_ascii=False)[:300]}")
        started = time.monotonic()
        deadline, submit_by = started + timeout_min * 60, started + SUBMIT_GRACE_S
        chat, last = None, None
        while True:
            # Until this attempt's chat is on the page, every wait is bounded by the submission deadline as well.
            limit = deadline if chat else min(deadline, submit_by)
            time.sleep(max(0.0, min(poll_s, limit - time.monotonic())))
            left = limit - time.monotonic()
            if left <= 0:
                raise ReviewError("no final verdict in time" if chat else
                                  "the prompt never showed up as this attempt's chat; it may still sit in the composer as a draft")
            page = read(min(60.0, left))
            if time.monotonic() > limit:
                continue  # read after the deadline: not used; the check above ends the loop
            here = chat_of(page.get("url"))
            if chat is None:
                if here and page.get("mine"):
                    chat = summary["conversation"] = here  # a user turn on this chat carries this attempt's token
                continue
            if here != chat or not page.get("mine"):
                raise ReviewError(f"the review page no longer shows this attempt's chat {chat} (now {page.get('url')})")
            answer = str(page.get("answer") or "")
            if page_verdict(page) and answer == last:
                break  # no stop button, a final verdict paragraph, and the same answer as the previous read
            last = answer
        (d / "page.json").write_text(json.dumps(page, ensure_ascii=False, indent=1), encoding="utf-8")
        (d / "review.md").write_text(answer + "\n", encoding="utf-8")
        summary.update(verdict=page_verdict(page), review=answer, seconds=round(time.monotonic() - started))
    except ReviewError as exc:
        summary["error"] = str(exc)
    finally:
        if client:
            client.close()
        (d / "job.json").write_text(json.dumps({k: v for k, v in summary.items() if k != "review"}, ensure_ascii=False, indent=1),
                                    encoding="utf-8")
    (out or sys.stdout.buffer).write(json.dumps(summary, ensure_ascii=False, indent=1).encode("utf-8") + b"\n")
    return summary


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("review")
    p.add_argument("diff")
    p.add_argument("--focus", default="")
    p.add_argument("--timeout-min", type=float, default=120)
    args = ap.parse_args(argv)
    try:
        summary = review(Path(args.diff), args.focus, args.timeout_min)
    except (ReviewError, OSError) as exc:
        sys.stderr.write(f"{exc}\n")
        return 2
    return 0 if summary.get("verdict") else 1


if __name__ == "__main__":
    sys.exit(main())

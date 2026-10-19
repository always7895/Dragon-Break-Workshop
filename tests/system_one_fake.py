"""A fake llama-server for the System-One tests: loopback only, a free port, a thread, standard library only.

It speaks the few endpoints tools/system_one_client.py uses (/health, /props, /tokenize, /completion) in the shapes the owner's
server.py documents (build b11632): `top_logprobs[{token, logprob}]`, `tokens_evaluated`, `timings.prompt_n`, a media marker and
`prompt = {prompt_string, multimodal_data}`. Tests never contact a real server, 127.0.0.1:30001 or anything under the System-One folder.
"""
import http.server
import json
import math
import re
import socket
import threading

LETTER_LINE = re.compile(r"^([A-H]): (.*)$", re.M)


def closed_port_url():
    """A loopback URL on which nothing listens (a port that was free a moment ago)."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return f"http://127.0.0.1:{probe.getsockname()[1]}"


class FakeLlama:
    def __init__(self, model_path="xor-fake.gguf", build_info="b11632-fake", n_ctx=8192, marker="<__media_fake1__>", vision=True, image_tokens=300):
        self.requests = []          # (method, path, payload)
        self.completions = []       # (payload, {letter: option}) of every /completion
        self.marker = marker
        self.model_path, self.build_info, self.n_ctx, self.vision = model_path, build_info, n_ctx, vision
        self.image_tokens = image_tokens
        self.health = (200, {"status": "ok"})
        self.props_override = {}    # keys replacing or (None) removing /props keys
        self.queue = []             # per /completion: a {letter: mass} dict or callable(payload, mapping) -> {letter: mass}, consumed in order
        self.belief = {}            # option -> probability for the default model (used when the queue is empty)
        self.hook = None            # callable(method, path, payload) -> None or (status, body) that replaces the reply
        self.token_style = "plain"  # "plain" tokens "A", or "space" tokens " A"
        self.omit_evaluated = False
        self.always_tokenize_error = False
        self.count = lambda text: max(1, len(text) // 4)
        self.header_log = []        # (path, lower-cased request headers) of every request
        self.chat_requests = []     # the payload of every POST /v1/chat/completions (G4a: the free local translator)
        self.chat = None            # callable(payload, rows) -> (status, body) replacing the default translating reply
        self.server = None

    # -- life cycle

    def start(self):
        fake = self

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args):
                pass

            def send(self, status, body, extra=()):
                raw = body if isinstance(body, bytes) else json.dumps(body).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                for name, value in extra:
                    self.send_header(name, value)
                self.end_headers()
                try:
                    self.wfile.write(raw)
                except OSError:
                    pass   # the client gave up (a timeout or an oversize reply the test provoked on purpose)

            def do_GET(self):
                self.route("GET", None)

            def do_POST(self):
                length = int(self.headers.get("Content-Length", 0))
                self.route("POST", json.loads(self.rfile.read(length).decode("utf-8")))

            def route(self, method, payload):
                fake.requests.append((method, self.path, payload))
                fake.header_log.append((self.path, {k.lower(): v for k, v in self.headers.items()}))
                if fake.hook is not None:
                    replaced = fake.hook(method, self.path, payload)
                    if replaced is not None:
                        status, body = replaced[:2]
                        self.send(status, body, replaced[2] if len(replaced) > 2 else ())
                        return
                if (method, self.path) == ("GET", "/health"):
                    self.send(*fake.health)
                elif (method, self.path) == ("GET", "/props"):
                    self.send(200, fake.props())
                elif (method, self.path) == ("POST", "/tokenize"):
                    self.send(200, {"tokens": list(range(fake.count(payload["content"])))})
                elif (method, self.path) == ("POST", "/completion"):
                    self.send(*fake.complete(payload))
                elif (method, self.path) == ("POST", "/v1/chat/completions"):
                    self.send(*fake.chat_reply(payload))
                else:
                    self.send(404, {"error": {"code": 404, "message": "not found"}})

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        return self

    def stop(self):
        if self.server is not None:
            self.server.shutdown()
            self.server.server_close()
            self.server = None

    def __enter__(self):
        return self.start()

    def __exit__(self, *exc):
        self.stop()

    @property
    def url(self):
        return f"http://127.0.0.1:{self.server.server_address[1]}"

    # -- replies

    def props(self):
        props = {"model_path": self.model_path, "build_info": self.build_info, "media_marker": self.marker,
                 "modalities": {"vision": self.vision, "audio": False},
                 "default_generation_settings": {"id": 0, "n_ctx": self.n_ctx}, "chat_template": "{{ x }}"}
        for key, value in self.props_override.items():
            if value is None:
                props.pop(key, None)
            else:
                props[key] = value
        return props

    def complete(self, payload):
        prompt = payload["prompt"]
        text, images = (prompt["prompt_string"], prompt.get("multimodal_data", [])) if isinstance(prompt, dict) else (prompt, [])
        if self.always_tokenize_error or text.count(self.marker) != len(images):
            return 400, {"error": {"code": 400, "message": "Failed to tokenize prompt: media marker mismatch", "type": "invalid_request_error"}}
        mapping = dict(LETTER_LINE.findall(text))
        self.completions.append((payload, mapping))
        if self.queue:
            item = self.queue.pop(0)
            masses = item(payload, mapping) if callable(item) else item
        else:
            masses = {letter: self.belief.get(option, 0.0) * 0.97 for letter, option in mapping.items()}
        prefix = " " if self.token_style == "space" else ""
        top = [{"id": index, "token": prefix + letter, "logprob": math.log(mass)} for index, (letter, mass) in enumerate(masses.items()) if mass > 0]
        remainder = 1.0 - sum(masses.values())
        if remainder > 1e-9:
            top.append({"id": 99, "token": "The", "logprob": math.log(remainder)})
        plain = text.replace(self.marker, "")
        evaluated = self.count(plain) + self.image_tokens * len(images)
        best = max(top, key=lambda entry: entry["logprob"])
        reply = {"content": best["token"], "tokens_cached": 0, "timings": {"prompt_n": evaluated if not payload.get("cache_prompt") else self.count(plain)},
                 "completion_probabilities": [{"id": best["id"], "token": best["token"], "logprob": best["logprob"], "top_logprobs": top}]}
        if not self.omit_evaluated:
            reply["tokens_evaluated"] = evaluated
        return 200, reply

    def chat_reply(self, payload):
        """The default translator: every {id, source} row answers {id, target: <zh-TW marker> + source}; `self.chat` replaces the whole reply."""
        self.chat_requests.append(payload)
        try:
            rows = json.loads(payload["messages"][-1]["content"])
        except (ValueError, KeyError, IndexError, TypeError):
            rows = []
        if self.chat is not None:
            return self.chat(payload, rows)
        content = json.dumps([{"id": row["id"], "target": "測試" + row["source"]} for row in rows], ensure_ascii=False)
        return 200, {"choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": content}}],
                     "usage": {"prompt_tokens": 10 * len(rows), "completion_tokens": 5 * len(rows)}}

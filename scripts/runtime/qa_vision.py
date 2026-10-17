"""Visual QA verdicts for Skyrim screenshots with the System-One sidecar xor 1.2. Standard library only.

    python scripts/runtime/qa_vision.py shot1.png ... --json out.json

The sidecar is the owner's loopback llama-server (Qwen3.6-35B-A3B with its vision projector); tools/system_one_client.py is the only
code that talks to it. Each screenshot gets the lettered multiple-choice questions below; every answer is the mean of a forward and a
reversed-option request, and an answer below the client's confidence floor is UNSURE, which the runtime QA procedure treats as a
failure (fail closed). The model only answers these bounded visual questions; it never decides saves, DLL changes, pushes or acceptance.

--json writes the System-One answers document (schema modops.system-one-answers.v1, read by tools/system_one.py) and, because that
schema is closed, `<json>.meta.json` with the server, the image tokens and the seconds per frame. A frame with any client error has no
row in the answers document (its error is in the meta file) and the exit code is 1; a sidecar that cannot be bound exits 2. The weights
must be bound: without a configured System-One folder (or with a folder that has no models folder) the run asks nothing, writes no
answers document (the meta file only, with the error NO_FOLDER and `weights_bound` false) and exits 2, so no answers document ever
carries an unbound or placeholder weights hash.

This file also holds the standard-library image helpers shared with qa_pilot.py: PNG size, a PNG encoder and a small RGB frame.
"""
import argparse
import hashlib
import importlib.util
import json
import operator
import struct
import sys
import time
import zlib
from pathlib import Path

# Concrete yes/no questions calibrate far better than one "what screen is this" question: in calibration the model
# confused the main menu with a loading screen, while HUD elements and white surfaces were answered reliably.
QUESTIONS = {
    "health_bar": ("Is a red health bar visible near the bottom-left corner of the screen?", ["no", "yes"]),
    "compass": ("Is a thin horizontal compass bar visible at the top center of the screen?", ["no", "yes"]),
    "menu_list": ("Is a vertical list of menu text options visible on the right side of the screen?", ["no", "yes"]),
    "white_textures": ("Are any large surfaces (ground, walls, rocks, armor) rendered plain bright white, as if their "
                       "textures are missing?", ["no", "yes"]),
}
CONTEXT = "This is a screenshot from the video game The Elder Scrolls V: Skyrim Special Edition, taken during testing."
# The text actually asked (the context first) is what the answers document records as the question.
ASKED = {key: CONTEXT + "\n\n" + text for key, (text, _options) in QUESTIONS.items()}
SCHEMA = "modops.system-one-answers.v1"
META_SCHEMA = "modops.system-one-vision-meta.v1"
IMAGE_LIMIT = 32 << 20
SERVER_ERRORS = ("UNREACHABLE", "SERVER_CHANGED")  # the next frame would fail the same way: stop asking


class ImageError(Exception):
    """An input image that cannot be used; `code` and `detail` mirror the client's SystemOneError."""

    def __init__(self, code, detail):
        self.code, self.detail = code, detail
        super().__init__(f"{code}: {detail}")


def load_client():
    """tools/system_one_client.py, loaded by path (and registered as `system_one_client`) so no tools folder joins sys.path."""
    module = sys.modules.get("system_one_client")
    if module is None:
        spec = importlib.util.spec_from_file_location("system_one_client", Path(__file__).resolve().parents[2] / "tools" / "system_one_client.py")
        module = importlib.util.module_from_spec(spec)
        sys.modules["system_one_client"] = module
        try:
            spec.loader.exec_module(module)
        except BaseException:
            sys.modules.pop("system_one_client", None)
            raise
    return module


# ---- image helpers (standard library only)

def png_size(data):
    """(width, height) from the IHDR chunk of PNG bytes; ValueError for anything else (a JPEG, a truncated file, a bad checksum)."""
    if len(data) < 33 or data[:8] != b"\x89PNG\r\n\x1a\n" or data[8:16] != b"\x00\x00\x00\x0dIHDR":
        raise ValueError("not a PNG file (no IHDR chunk)")
    if zlib.crc32(data[12:29]) & 0xFFFFFFFF != struct.unpack(">I", data[29:33])[0]:
        raise ValueError("the PNG header checksum is wrong")
    width, height = struct.unpack(">II", data[16:24])
    if not (1 <= width <= 65535 and 1 <= height <= 65535):
        raise ValueError(f"the PNG size {width}x{height} is out of range")
    return width, height


def encode_png(width, height, rgb):
    """A PNG (8-bit RGB, no filter) of `rgb`, width * height * 3 bytes."""
    stride = width * 3
    raw = b"".join(b"\x00" + rgb[y * stride:(y + 1) * stride] for y in range(height))

    def chunk(kind, body):
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)) +
            chunk(b"IDAT", zlib.compress(raw, 3)) + chunk(b"IEND", b""))


def _box(rgb, width, height, kx, ky):
    """Average every kx x ky block (a remainder at the right and bottom edge is dropped)."""
    out_w, out_h, stride, samples = width // kx, height // ky, width * 3, kx * ky
    out = bytearray(out_w * out_h * 3)
    for oy in range(out_h):
        rows = [rgb[(oy * ky + dy) * stride:(oy * ky + dy + 1) * stride] for dy in range(ky)]
        for c in range(3):
            planes = [row[dx * 3 + c::kx * 3][:out_w] for row in rows for dx in range(kx)]
            start = oy * out_w * 3 + c
            out[start:start + 3 * out_w:3] = bytes(sum(t) // samples for t in zip(*planes))
    return bytes(out), out_w, out_h


def _nearest(rgb, width, height, out_w, out_h):
    columns = [min(width - 1, int((x + 0.5) * width / out_w)) for x in range(out_w)]
    pick = operator.itemgetter(*[3 * x + c for x in columns for c in range(3)])
    out, last_y, last_row = bytearray(), None, b""
    for y in range(out_h):
        source_y = min(height - 1, int((y + 0.5) * height / out_h))
        if source_y != last_y:
            last_row, last_y = bytes(pick(rgb[source_y * width * 3:(source_y + 1) * width * 3])), source_y
        out += last_row
    return bytes(out)


class Frame:
    """An RGB frame (row-major, 3 bytes per pixel) with the little of Pillow's Image the pilot used: size, info, resize, save."""

    def __init__(self, width, height, rgb, info=None):
        if not (isinstance(width, int) and isinstance(height, int) and width >= 1 and height >= 1 and len(rgb) == width * height * 3):
            raise ValueError("the frame size does not match its pixels")
        self.width, self.height, self.rgb, self.info = width, height, bytes(rgb), dict(info or {})

    @classmethod
    def from_bgrx(cls, width, height, bgrx, info=None):
        """The frame of top-down BGRX rows (4 bytes per pixel, the memory DIB of a window capture)."""
        if len(bgrx) != width * height * 4:
            raise ValueError("the frame size does not match its pixels")
        rgb = bytearray(width * height * 3)
        rgb[0::3], rgb[1::3], rgb[2::3] = bgrx[2::4], bgrx[1::4], bgrx[0::4]
        return cls(width, height, rgb, info)

    def is_uniform(self):
        """True when every colour channel is constant: a blank renderer frame."""
        for c in range(3):
            channel = self.rgb[c::3]
            if channel.count(channel[:1]) != len(channel):
                return False
        return True

    def resize(self, size):
        """The frame at `size` = (width, height): whole-block averaging down to the nearest integer factor, then nearest-neighbour to the exact size."""
        width, height = size
        if (width, height) == (self.width, self.height):
            return self
        rgb, w, h = self.rgb, self.width, self.height
        kx, ky = max(1, w // width), max(1, h // height)
        if kx > 1 or ky > 1:
            rgb, w, h = _box(rgb, w, h, kx, ky)
        if (w, h) != (width, height):
            rgb = _nearest(rgb, w, h, width, height)
        return Frame(width, height, rgb, self.info)

    def to_png(self):
        return encode_png(self.width, self.height, self.rgb)

    def save(self, path):
        Path(path).write_bytes(self.to_png())


# ---- the command line

def read_image(path):
    """The bytes and (width, height) of a PNG file of at most 32 MiB; ImageError otherwise."""
    try:
        with open(path, "rb") as stream:
            raw = stream.read(IMAGE_LIMIT + 1)
    except OSError as exc:
        raise ImageError("INPUT_UNREADABLE", f"{Path(path).name} cannot be read: {exc.__class__.__name__}") from None
    if len(raw) > IMAGE_LIMIT:
        raise ImageError("BAD_INPUT", f"{Path(path).name} is larger than 32 MiB")
    try:
        return raw, png_size(raw)
    except ValueError as exc:
        raise ImageError("PNG_INVALID", f"{Path(path).name}: {exc}") from None


def _write(path, document):
    Path(path).write_text(json.dumps(document, ensure_ascii=False, indent=1), encoding="utf-8")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("images", nargs="+")
    ap.add_argument("--json")
    args = ap.parse_args(argv)
    meta_path = args.json + ".meta.json" if args.json else None
    try:
        module = load_client()
    except (OSError, ImportError, SyntaxError) as exc:
        print(f"SYSTEM_ONE_CLIENT_MISSING: {exc}", file=sys.stderr)
        return 2
    try:
        client = module.SystemOneClient()
        client.require_folder()  # no folder, no bound weights: nothing is asked and no answers document exists
        identity = client.identity()
        producer = client.producer()
    except module.SystemOneError as exc:
        print(f"{exc.code}: {exc.detail}", file=sys.stderr)
        if meta_path:
            _write(meta_path, {"schema": META_SCHEMA, "weights_bound": False, "error": {"code": exc.code, "detail": exc.detail}, "frames": []})
        return 2
    print(f"xor 1.2 System-One at {identity['url']}")
    rows, frames, done, stopped = [], [], {}, None
    for path in args.images:
        frame = {"image": Path(path).name}
        frames.append(frame)
        if stopped:
            frame["error"] = {"code": "SKIPPED", "detail": f"not asked after {stopped}"}
            continue
        began = time.monotonic()
        try:
            raw, (width, height) = read_image(path)
            frame.update(sha256=hashlib.sha256(raw).hexdigest(), size=[width, height])
            if frame["sha256"] in done:  # the same pixels again: the answers are already known, nothing is sent
                answers, shown, tokens = done[frame["sha256"]]
            else:
                answers, shown, tokens = {}, [], None
                for key, (_text, options) in QUESTIONS.items():
                    result = client.ask(raw, ASKED[key], options)
                    answers[key] = {"answer": result["answer"], "probabilities": result["probabilities"]}
                    shown.append(f"{key}={result['answer']} ({round(result['confidence'], 3)})")
                    tokens = result["image_tokens"]
                done[frame["sha256"]] = (answers, shown, tokens)
        except (ImageError, module.SystemOneError) as exc:
            frame["error"] = {"code": exc.code, "detail": exc.detail}
            print(f"{frame['image']}: ERROR {exc.code}: {exc.detail}", file=sys.stderr)
            if exc.code in SERVER_ERRORS:
                stopped = exc.code
            continue
        frame.update(image_tokens=tokens, seconds=round(time.monotonic() - began, 1), answers={k: v["answer"] for k, v in answers.items()})
        if not any(row["sha256"] == frame["sha256"] for row in rows):  # the schema holds one row per frame hash; the meta file names every image
            rows.append({"sha256": frame["sha256"], "size": frame["size"], "answers": answers})
        print(frame["image"] + ": " + ", ".join(shown))
    failed = sum(1 for frame in frames if "error" in frame)
    if args.json:
        _write(args.json, {"schema": SCHEMA, "producer": producer, "weights_sha256": identity["weights_sha256"],
                           "questions": {key: {"text": ASKED[key], "options": options} for key, (_text, options) in QUESTIONS.items()},
                           "results": rows})
        _write(meta_path, {"schema": META_SCHEMA, "url": identity["url"], "model_path": identity["model_path"], "build_info": identity["build_info"],
                           "n_ctx": identity["n_ctx"], "weights_bound": True, "producer": producer, "frames": frames, "failed_frames": failed})
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

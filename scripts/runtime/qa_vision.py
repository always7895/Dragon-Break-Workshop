"""Visual QA verdicts for Skyrim screenshots with the System-One sidecar Mapika/decider-2b-vision.

Run with the decider's own environment (torch, transformers):
    <decider_dir>/.venv/Scripts/python.exe scripts/runtime/qa_vision.py shot1.png ... --json out.json

Each screenshot gets lettered multiple-choice questions; the model returns calibrated probabilities in one forward pass.
An answer below --min-confidence is reported as UNSURE, which the runtime QA procedure treats as a failure (fail closed).
The model only answers these bounded visual questions; it never decides saves, DLL changes, pushes or acceptance.
"""
import argparse
import json
import os
import sys
from pathlib import Path

SETTINGS = Path(os.environ.get("MODOPS_LOCAL_SETTINGS") or Path(__file__).resolve().parents[2] / "config" / "local-settings.json")


def local_setting(env, key):
    """The environment variable, else the key in config/local-settings.json (untracked), else None. The file must be a
    JSON object of strings, as tools/modops.py and SkyrimQa.ps1 require."""
    if os.environ.get(env):
        return os.environ[env]
    if SETTINGS.is_file():
        try:
            data = json.loads(SETTINGS.read_bytes().decode("utf-8-sig"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            sys.exit(f"{SETTINGS}: not valid JSON: {exc}")
        if not isinstance(data, dict) or not all(isinstance(v, str) for v in data.values()):
            sys.exit(f"{SETTINGS}: must be a JSON object of strings")
        return data.get(key) or None
    return None


def decider_model():
    """MODOPS_DECIDER_VISION, else <decider_dir>/model; exits when neither is configured."""
    model = os.environ.get("MODOPS_DECIDER_VISION")
    root = local_setting("MODOPS_DECIDER_DIR", "decider_dir")
    if model or root:
        return model or str(Path(root) / "model")
    sys.exit(f"decider model not set: MODOPS_DECIDER_VISION or decider_dir in {SETTINGS}")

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


def configure_cpu_kernels(device):
    """Select upstream Torch fallbacks before model imports in a one-shot CPU sidecar.

    Transformers may prefer installed FLA/causal-conv1d functions even for CPU tensors. Their GPU-only kernels then fail
    in Triton. Python's None import sentinel makes these optional extensions unavailable in this process only; no
    packages are edited. Configure before importing decider/model code, and use a fresh process for another device.
    """
    if str(device).split(":", 1)[0] != "cpu":
        return
    optional = ("fla", "causal_conv1d")
    loaded = [name for name, module in list(sys.modules.items()) if module is not None and
              any(name == package or name.startswith(package + ".") for package in optional)]
    if loaded:
        raise RuntimeError("CPU reference kernels must be configured before GPU extension imports; start a fresh sidecar")
    for package in optional:
        sys.modules[package] = None


def speed_up(model):
    """Replace patch-embedding Conv3d layers whose kernel equals their stride with the equivalent matrix multiply.

    On this PyTorch/GPU combination the bf16 Conv3d falls back to aten::slow_conv_dilated3d, which took ~7 s per frame;
    for non-overlapping patches the convolution is exactly one linear layer over the flattened patch.
    """
    import torch.nn as nn
    import torch.nn.functional as F
    for conv in model.modules():
        if isinstance(conv, nn.Conv3d) and conv.kernel_size == conv.stride and conv.padding == (0, 0, 0) and conv.groups == 1:
            original = conv.forward

            def forward(x, conv=conv, original=original):
                if tuple(x.shape[2:]) != conv.kernel_size:
                    return original(x)
                w = conv.weight.reshape(conv.out_channels, -1)
                return F.linear(x.reshape(x.shape[0], -1), w, conv.bias).reshape(x.shape[0], -1, 1, 1, 1)
            conv.forward = forward
    return model


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("images", nargs="+")
    ap.add_argument("--model", help="model folder (default MODOPS_DECIDER_VISION or <decider_dir>/model)")
    ap.add_argument("--min-confidence", type=float, default=0.75)
    ap.add_argument("--width", type=int, default=640, help="downscale screenshots to this width before inference")
    ap.add_argument("--device", default="auto", help="cuda, cpu, or auto (cuda when 5 GB of VRAM is free)")
    ap.add_argument("--json")
    args = ap.parse_args()
    args.model = args.model or decider_model()

    import torch
    from PIL import Image
    device = args.device
    if device == "auto":  # the 4.4 GB model must not evict the game or the owner's other GPU work
        device = "cuda" if torch.cuda.is_available() and torch.cuda.mem_get_info()[0] > 5 * 2**30 else "cpu"
    configure_cpu_kernels(device)
    sys.path.insert(0, args.model)
    from decider.infer import Example, Q
    from decider.vision import VisionDecisionModel

    model = speed_up(VisionDecisionModel(args.model, grad_ckpt=False).to(device).eval())
    print(f"decider-2b-vision on {device}")
    keys = list(QUESTIONS)
    example = Example(CONTEXT, [Q(QUESTIONS[k][0], QUESTIONS[k][1], 0) for k in keys])
    results = []
    for path in args.images:
        img = Image.open(path).convert("RGB")
        if img.width > args.width:
            img = img.resize((args.width, round(img.height * args.width / img.width)))
        with torch.no_grad():
            logits = model.slot_logits(model.prepare([(img, example)]))
        row = {"image": str(Path(path).name)}
        for key, lg in zip(keys, logits):
            options = QUESTIONS[key][1]
            probs = torch.softmax(lg, -1)[:len(options)].tolist()
            best = max(range(len(options)), key=probs.__getitem__)
            row[key] = {"answer": options[best] if probs[best] >= args.min_confidence else "UNSURE",
                        "confidence": round(probs[best], 3),
                        "probs": {o: round(p, 3) for o, p in zip(options, probs)}}
        results.append(row)
        print(row["image"] + ": " + ", ".join(f"{k}={row[k]['answer']} ({row[k]['confidence']})" for k in keys))
    if args.json:
        Path(args.json).write_text(json.dumps({"model": "Mapika/decider-2b-vision", "device": device, "min_confidence": args.min_confidence,
                                               "results": results}, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()

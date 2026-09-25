"""Visual QA verdicts for Skyrim screenshots with the System-One sidecar Mapika/decider-2b-vision.

Run with the decider's own environment (torch, transformers):
    D:\\AI\\system-one\\decider-2b-vision\\.venv\\Scripts\\python.exe scripts/runtime/qa_vision.py shot1.png ... --json out.json

Each screenshot gets lettered multiple-choice questions; the model returns calibrated probabilities in one forward pass.
An answer below --min-confidence is reported as UNSURE, which the runtime QA procedure treats as a failure (fail closed).
The model only answers these bounded visual questions; it never decides saves, DLL changes, pushes or acceptance.
"""
import argparse
import json
import os
import sys
from pathlib import Path

MODEL = os.environ.get("MODOPS_DECIDER_VISION", r"D:\AI\system-one\decider-2b-vision\model")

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


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("images", nargs="+")
    ap.add_argument("--model", default=MODEL)
    ap.add_argument("--min-confidence", type=float, default=0.75)
    ap.add_argument("--width", type=int, default=640, help="downscale screenshots to this width before inference")
    ap.add_argument("--device", default="auto", help="cuda, cpu, or auto (cuda when 5 GB of VRAM is free)")
    ap.add_argument("--json")
    args = ap.parse_args()

    import torch
    from PIL import Image
    sys.path.insert(0, args.model)
    from decider.infer import Example, Q
    from decider.vision import VisionDecisionModel

    device = args.device
    if device == "auto":  # the 4.4 GB model must not evict the game or the owner's other GPU work
        device = "cuda" if torch.cuda.is_available() and torch.cuda.mem_get_info()[0] > 5 * 2**30 else "cpu"
    model = VisionDecisionModel(args.model, grad_ckpt=False).to(device).eval()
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
        Path(args.json).write_text(json.dumps({"model": "Mapika/decider-2b-vision", "min_confidence": args.min_confidence,
                                               "results": results}, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()

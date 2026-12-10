"""Synthetic stand-ins for model output, so the pipeline runs without any API."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

W, H = 960, 600


def _band(base: int, amp: float, seed: int, color) -> Image.Image:
    rng = np.random.default_rng(seed)
    xs = np.arange(W)
    ys = base + sum(amp / f * np.sin(xs / W * np.pi * 2 * f + rng.uniform(0, 6)) for f in (1, 3, 6))
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(im).polygon([(0, H)] + [(x, ys[x]) for x in range(W)] + [(W - 1, H)], fill=color)
    return im.filter(ImageFilter.GaussianBlur(1))


def scene_layers() -> list[Image.Image]:
    t = np.linspace(0, 1, H)[:, None, None]
    sky = (np.array([30, 44, 96]) * (1 - t) + np.array([240, 170, 120]) * t).astype(np.uint8)
    plate = Image.fromarray(np.repeat(sky, W, axis=1), "RGB").convert("RGBA")
    ImageDraw.Draw(plate).ellipse([620, 220, 740, 340], fill=(255, 226, 160, 255))
    far = _band(330, 60, 1, (92, 84, 140, 255))
    mid = _band(420, 50, 2, (52, 58, 96, 255))
    ImageDraw.Draw(mid).ellipse([200, 230, 300, 330], fill=(40, 90, 80, 255))
    near = _band(520, 25, 3, (18, 22, 36, 255))
    return [plate, far, mid, near]


def flat(layers: list[Image.Image]) -> Image.Image:
    out = Image.new("RGBA", (W, H))
    for lay in layers:
        out = Image.alpha_composite(out, lay)
    return out.convert("RGB")


PLAN = {
    "kind": "scene", "name": "test-hero", "aspect_ratio": "16:9", "image_size": "2K", "depth": False,
    "source": "original_clean.png",
    "layers": [
        {"id": "L1", "name": "sky", "role": "plate", "z": 2400, "describe": "the dusk sky and sun"},
        {"id": "L2", "name": "far hills", "z": 1600, "describe": "the far purple hills"},
        {"id": "L3", "name": "mid hills", "z": 1000, "describe": "the midground hills and the round tree",
         "motion": {"float": 0.004, "period": 7}},
        {"id": "L4", "name": "foreground", "z": 620, "describe": "the dark foreground ridge"},
    ],
}


def write_plan(task_dir: Path, plan: dict = PLAN) -> None:
    (task_dir / "plan.json").write_text(json.dumps(plan), encoding="utf-8")


def fake_model_outputs(task_dir: Path) -> None:
    """What a decent model returns: a regenerated plate with slight drift everywhere, one layer on a
    flat magenta background instead of alpha, others clean."""
    layers = scene_layers()
    rng = np.random.default_rng(0)
    # A regenerated plate drifts in tone (and grain) everywhere.
    plate = np.asarray(layers[0].convert("RGB"), np.int16) + np.array([14, 4, -10]) + rng.integers(-6, 7, (H, W, 3))
    Image.fromarray(np.clip(plate, 0, 255).astype(np.uint8)).save(task_dir / "layers" / "L1.png")
    layers[1].save(task_dir / "layers" / "L2.png")
    magenta = Image.new("RGBA", (W, H), (255, 0, 255, 255))
    Image.alpha_composite(magenta, layers[2]).convert("RGB").save(task_dir / "layers" / "L3.png")
    layers[3].resize((W * 2, H * 2)).save(task_dir / "layers" / "L4.png")  # 2x size, same aspect

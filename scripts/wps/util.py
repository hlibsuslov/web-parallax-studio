"""Shared helpers: JSON IO, aspect ratios, image loading."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

# Aspect ratios accepted by gemini-nano-banana-3 (response_format.aspect_ratio).
ASPECT_RATIOS = {
    "1:1": 1.0, "4:5": 4 / 5, "5:4": 5 / 4, "3:4": 3 / 4, "4:3": 4 / 3, "2:3": 2 / 3, "3:2": 3 / 2,
    "9:16": 9 / 16, "16:9": 16 / 9, "21:9": 21 / 9, "1:4": 1 / 4, "4:1": 4.0, "1:8": 1 / 8, "8:1": 8.0,
}
IMAGE_SIZES = ("1K", "2K", "4K", "8K")
ALPHA_EMPTY = 16  # alpha below this counts as empty (model leaves faint trace pixels)


def nearest_aspect_ratio(w: int, h: int) -> str:
    r = w / h
    return min(ASPECT_RATIOS, key=lambda k: abs(ASPECT_RATIOS[k] - r))


def emit(obj: Any) -> None:
    """Print a JSON result for the calling agent."""
    sys.stdout.write(json.dumps(obj, ensure_ascii=False, indent=2) + "\n")


def read_json(path: Path) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write_json(path: Path, obj: Any) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def load_rgba(path: Path) -> np.ndarray:
    """Load an image as float32 RGBA in 0..1."""
    with Image.open(path) as im:
        return np.asarray(im.convert("RGBA"), dtype=np.float32) / 255.0


def save_rgba(arr: np.ndarray, path: Path) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(np.clip(arr * 255.0 + 0.5, 0, 255).astype(np.uint8), "RGBA").save(path)


def has_real_alpha(path: Path) -> bool:
    with Image.open(path) as im:
        if im.mode not in ("RGBA", "LA", "PA") and "transparency" not in im.info:
            return False
        a = np.asarray(im.convert("RGBA"))[..., 3]
    return bool((a < 255).any())


def composite(layers: list[np.ndarray]) -> np.ndarray:
    """Straight-alpha 'over' composite, back to front."""
    out = np.zeros_like(layers[0])
    for lay in layers:
        a = lay[..., 3:4]
        out_a = a + out[..., 3:4] * (1 - a)
        rgb = lay[..., :3] * a + out[..., :3] * out[..., 3:4] * (1 - a)
        out[..., :3] = np.where(out_a > 1e-6, rgb / np.maximum(out_a, 1e-6), 0)
        out[..., 3:4] = out_a
    return out

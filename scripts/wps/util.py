"""Shared helpers: JSON IO, aspect ratios, image loading."""

from __future__ import annotations

import json
import re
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
MAX_REF_BYTES = 20 * 1024 * 1024
CMD_META = set('&|<>^%"!()\n\r')
SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
MAX_PIXELS = 100_000_000

# 8K output is ~67 MP; anything far larger is a decompression bomb, not an image we asked for.
Image.MAX_IMAGE_PIXELS = 100_000_000


class UnsafeInput(ValueError):
    """A path or value from plan.json / jobs.json / a response that would escape its sandbox."""


def inside(root: Path, rel: str | Path) -> Path:
    """Resolve rel under root; refuse absolute paths, '..' escapes and symlinked files."""
    rel_path = Path(rel)
    if rel_path.is_absolute() or rel_path.drive:
        raise UnsafeInput(f"absolute path not allowed: {rel}")
    target = (root / rel_path).resolve()
    if root.resolve() not in target.parents:
        raise UnsafeInput(f"path escapes the task folder: {rel}")
    if (root / rel_path).is_symlink():
        raise UnsafeInput(f"symlinked file not allowed: {rel}")
    return target


def ref_file(task_dir: Path, rel: str) -> Path:
    """A reference image that may be sent to a provider: inside the task folder, a real file, bounded size."""
    path = inside(task_dir, rel)
    if not path.is_file():
        raise UnsafeInput(f"reference image not found: {rel}")
    if path.stat().st_size > MAX_REF_BYTES:
        raise UnsafeInput(f"reference image larger than 20 MB: {rel}")
    return path


def safe_argv(argv: list[str]) -> list[str]:
    """Windows runs .cmd/.bat shims through cmd.exe even without shell=True: refuse metacharacters there."""
    if argv and argv[0].lower().endswith((".cmd", ".bat")):
        for arg in argv[1:]:
            if CMD_META & set(arg):
                raise UnsafeInput(f"refusing to pass {arg[:60]!r} to a .cmd shim")
    return argv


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

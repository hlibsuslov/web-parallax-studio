"""Raster -> SVG when the asset is flat enough, with a measured fidelity check."""

from __future__ import annotations

import io
import shutil
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image


def available() -> bool:
    try:
        import resvg_py  # noqa: F401
        import vtracer  # noqa: F401
    except ImportError:
        return False
    return True


def palette_size(arr: np.ndarray, coverage: float = 0.97) -> int:
    """Number of quantised colours needed to cover `coverage` of the opaque pixels."""
    opaque = arr[..., 3] > 0.5
    if not opaque.any():
        return 0
    px = (arr[..., :3][opaque] * 255).astype(np.uint8)
    q = (px // 16).astype(np.int32)
    keys = q[:, 0] * 256 + q[:, 1] * 16 + q[:, 2]
    counts = np.sort(np.bincount(keys))[::-1]
    return int(np.searchsorted(np.cumsum(counts) / counts.sum(), coverage) + 1)


def is_flat(arr: np.ndarray, max_colors: int = 24) -> bool:
    return 0 < palette_size(arr) <= max_colors


def trace(arr: np.ndarray) -> str:
    import vtracer

    h, w = arr.shape[:2]
    cfg = vtracer.Config()
    cfg.mode = "spline"
    cfg.hierarchical = "stacked"
    cfg.filter_speckle = 4
    cfg.color_precision = 7
    cfg.layer_difference = 12
    cfg.path_precision = 2
    rgba = (np.clip(arr, 0, 1) * 255).round().astype(np.uint8)
    return cfg.convert_pixels(rgba.tobytes(), w, h)


def render(svg: str, width: int) -> np.ndarray:
    import resvg_py

    png = resvg_py.svg_to_bytes(svg_string=svg, width=width)
    with Image.open(io.BytesIO(bytes(png))) as im:
        return np.asarray(im.convert("RGBA"), dtype=np.float32) / 255.0


def fidelity(original: np.ndarray, svg: str) -> dict:
    """Alpha IoU and colour error (0..255 scale) of the rendered SVG against the raster."""
    h, w = original.shape[:2]
    out = render(svg, w)
    if out.shape[:2] != (h, w):
        out = np.asarray(Image.fromarray((out * 255).astype(np.uint8)).resize((w, h)), dtype=np.float32) / 255.0
    a0, a1 = original[..., 3] > 0.5, out[..., 3] > 0.5
    union = (a0 | a1).sum()
    iou = float((a0 & a1).sum() / union) if union else 1.0
    both = a0 & a1
    err = float(np.abs(original[..., :3][both] - out[..., :3][both]).mean() * 255) if both.any() else 0.0
    return {"alpha_iou": round(iou, 4), "color_mae": round(err, 2)}


def minify(svg_path: Path) -> bool:
    """svgo when Node is around; the SVG is already compact without it."""
    npx = shutil.which("npx") or shutil.which("npx.cmd")
    if not npx:
        return False
    r = subprocess.run([npx, "--yes", "svgo@4", "--multipass", "-i", str(svg_path), "-o", str(svg_path)],
                       capture_output=True, text=True, timeout=180)
    return r.returncode == 0


def try_vector(arr: np.ndarray, out_svg: Path, *, force: bool = False,
               min_iou: float = 0.985, max_mae: float = 6.0) -> dict:
    """Trace, measure, keep the SVG only if it is faithful. Returns a decision record."""
    if not available():
        return {"vector": False, "reason": "vtracer/resvg-py not installed"}
    colors = palette_size(arr)
    if not force and colors > 24:
        return {"vector": False, "reason": f"not flat ({colors} colours)", "colors": colors}
    svg = trace(arr)
    fid = fidelity(arr, svg)
    ok = fid["alpha_iou"] >= min_iou and fid["color_mae"] <= max_mae
    if ok or force:
        out_svg.parent.mkdir(parents=True, exist_ok=True)
        out_svg.write_text(svg, encoding="utf-8")
        minified = minify(out_svg)
        return {"vector": ok, "forced": force and not ok, "svg": str(out_svg), "bytes": out_svg.stat().st_size,
                "svgo": minified, "colors": colors, **fid}
    return {"vector": False, "reason": "trace not faithful enough", "colors": colors, **fid}

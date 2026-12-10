"""Raster -> SVG when the asset is flat enough, with a measured fidelity check."""

from __future__ import annotations

import io
import shutil
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

from .util import UnsafeInput, safe_argv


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


def posterize(arr: np.ndarray, coverage: float = 0.995, smooth: int = 5, min_share: float = 0.002,
              merge_dist: float = 24.0) -> np.ndarray:
    """Snap every opaque pixel to the element's own flat colours and harden the alpha edge.

    Generated flat art is anti-aliased and slightly noisy; traced as is, every blend pixel becomes a sliver
    and edges wobble. Flat colours first, then the tracer only sees clean regions. Colour centres are the
    median of the pixels in each dominant bin, so brand colours survive exactly.
    """
    opaque = arr[..., 3] > 0.5
    px = (arr[..., :3] * 255).astype(np.int32)
    q = px // 16
    keys = q[..., 0] * 256 + q[..., 1] * 16 + q[..., 2]
    counts = np.bincount(keys[opaque], minlength=4096)
    total = max(int(counts.sum()), 1)
    centres: list[np.ndarray] = []
    covered = 0
    # Dominant colours first; a bin close to an accepted colour is its anti-aliased or noisy variant.
    for k in np.argsort(counts)[::-1]:
        if counts[k] / total < min_share or covered / total >= coverage:
            break
        covered += counts[k]
        c = np.median(px[opaque & (keys == k)], axis=0).astype(np.float32)
        if all(np.linalg.norm(c - a) >= merge_dist for a in centres):
            centres.append(c)
    centres = np.array(centres, np.float32)
    # Nearest centre per 16-level bin (4096 entries), then one lookup per pixel: memory stays O(pixels).
    bins = np.stack(np.meshgrid(np.arange(16), np.arange(16), np.arange(16), indexing="ij"), -1).reshape(-1, 3)
    bin_rgb = bins.astype(np.float32) * 16 + 8
    lut = np.argmin(((bin_rgb[:, None, :] - centres[None]) ** 2).sum(axis=2), axis=1).astype(np.int32)
    labels = np.full(arr.shape[:2], len(centres), np.int32)
    labels[opaque] = lut[keys[opaque]]
    # Mode filter on the label map removes speckles and staircase noise along boundaries.
    lab = Image.fromarray(labels.astype(np.uint8), "L").filter(ImageFilter.ModeFilter(smooth))
    labels = np.asarray(lab, np.int32)
    palette = np.vstack([centres, np.zeros((1, 3), np.float32)]) / 255.0
    out = np.zeros_like(arr)
    out[..., :3] = palette[labels]
    out[..., 3] = (labels < len(centres)).astype(np.float32)
    return out


def trace(arr: np.ndarray) -> str:
    import vtracer

    h, w = arr.shape[:2]
    cfg = vtracer.Config()
    cfg.mode = "spline"
    cfg.hierarchical = "stacked"
    cfg.filter_speckle = 8
    cfg.color_precision = 8
    cfg.layer_difference = 1
    cfg.corner_threshold = 60
    cfg.path_precision = 2
    rgba = (np.clip(posterize(arr), 0, 1) * 255).round().astype(np.uint8)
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
    """svgo when it is already installed (never downloaded on the fly); the SVG is compact without it."""
    svgo = shutil.which("svgo") or shutil.which("svgo.cmd")
    if not svgo:
        return False
    try:
        argv = safe_argv([svgo, "--multipass", "-i", str(svg_path), "-o", str(svg_path)])
    except UnsafeInput:
        return False
    r = subprocess.run(argv,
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

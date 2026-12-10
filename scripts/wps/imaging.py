"""Pixel operations: normalisation of model output, keying, bleed, trim, stabilisation."""

from __future__ import annotations

import numpy as np
from PIL import Image, ImageFilter

from .util import ALPHA_EMPTY


def to_rgba_array(im: Image.Image) -> np.ndarray:
    return np.asarray(im.convert("RGBA"), dtype=np.float32) / 255.0


def looks_like_fake_checkerboard(rgb: np.ndarray) -> bool:
    """A model that 'draws' transparency paints a light grey checkerboard instead of alpha."""
    h, w = rgb.shape[:2]
    patch = (rgb[: max(8, h // 12), : max(8, w // 12)] * 255).round().astype(np.int32)
    colors, counts = np.unique(patch.reshape(-1, 3), axis=0, return_counts=True)
    top = colors[np.argsort(counts)[::-1][:2]]
    if len(top) < 2 or counts.max() / counts.sum() > 0.8 or counts[np.argsort(counts)[::-1][:2]].sum() / counts.sum() < 0.9:
        return False
    grey = all(abs(int(c[0]) - int(c[1])) < 6 and abs(int(c[1]) - int(c[2])) < 6 and c[0] > 150 for c in top)
    return grey and abs(int(top[0][0]) - int(top[1][0])) > 8


def border_color(rgb: np.ndarray, min_share: float = 0.3) -> np.ndarray | None:
    """The flat background colour: the dominant border colour, if it holds `min_share` of the border.
    Elements may touch an edge (a full-width foreground ridge), so the border need not be uniform."""
    edge = np.concatenate([rgb[0], rgb[-1], rgb[:, 0], rgb[:, -1]])
    q = (edge * 255).round().astype(np.int32) // 8
    keys = q[:, 0] * 1024 + q[:, 1] * 32 + q[:, 2]
    values, counts = np.unique(keys, return_counts=True)
    top = values[counts.argmax()]
    if counts.max() / len(keys) < min_share:
        return None
    return np.median(edge[keys == top], axis=0)


def key_out(rgb: np.ndarray, key: np.ndarray, tol: float = 0.10, soft: float = 0.18) -> np.ndarray:
    """Chroma-key a flat background into alpha, with soft edges and colour despill."""
    dist = np.sqrt(((rgb - key) ** 2).sum(axis=2))
    alpha = np.clip((dist - tol) / max(soft - tol, 1e-3), 0, 1)
    # Remove the key colour that bleeds into semi-transparent edge pixels (un-mix from the key).
    a = alpha[..., None]
    fg = np.where(a > 1e-3, (rgb - key * (1 - a)) / np.maximum(a, 1e-3), 0)
    return np.dstack([np.clip(fg, 0, 1), alpha]).astype(np.float32)


def resize_to(arr: np.ndarray, size: tuple[int, int]) -> np.ndarray:
    if (arr.shape[1], arr.shape[0]) == size:
        return arr
    # Resize premultiplied so transparent pixels do not bleed dark fringes into edges.
    a = arr[..., 3:4]
    pm = np.dstack([arr[..., :3] * a, a])
    im = Image.fromarray((pm * 255).round().astype(np.uint8), "RGBA").resize(size, Image.LANCZOS)
    out = np.asarray(im, dtype=np.float32) / 255.0
    a2 = out[..., 3:4]
    out[..., :3] = np.where(a2 > 1e-3, out[..., :3] / np.maximum(a2, 1e-3), 0)
    return np.clip(out, 0, 1)


def alpha_bleed(arr: np.ndarray, iterations: int = 24) -> np.ndarray:
    """Extend edge colours into fully transparent pixels so resampling and lossy codecs never pull in
    black or white from the empty area (the classic halo around cut-outs)."""
    out = arr.copy()
    known = out[..., 3] > ALPHA_EMPTY / 255.0
    rgb = np.where(known[..., None], out[..., :3], 0)
    weight = known.astype(np.float32)
    for _ in range(iterations):
        if known.all():
            break
        k_rgb = np.zeros_like(rgb)
        k_w = np.zeros_like(weight)
        for dy, dx in ((-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (1, 1), (-1, 1), (1, -1)):
            k_rgb += np.roll(rgb * weight[..., None], (dy, dx), axis=(0, 1))
            k_w += np.roll(weight, (dy, dx), axis=(0, 1))
        grow = (~known) & (k_w > 0)
        rgb[grow] = k_rgb[grow] / k_w[grow][:, None]
        weight[grow] = 1.0
        known = known | grow
    # Remaining far-away pixels get the mean edge colour.
    if not known.all() and known.any():
        rgb[~known] = rgb[known].mean(axis=0)
    out[..., :3] = np.where((out[..., 3] > ALPHA_EMPTY / 255.0)[..., None], out[..., :3], rgb)
    return out


def alpha_bbox(arr: np.ndarray, pad: int = 8) -> tuple[int, int, int, int] | None:
    mask = arr[..., 3] >= ALPHA_EMPTY / 255.0
    ys, xs = np.where(mask.any(axis=1))[0], np.where(mask.any(axis=0))[0]
    if len(ys) == 0:
        return None
    h, w = mask.shape
    return (max(0, int(xs[0]) - pad), max(0, int(ys[0]) - pad), min(w, int(xs[-1]) + 1 + pad), min(h, int(ys[-1]) + 1 + pad))


def clean_trace_alpha(arr: np.ndarray) -> np.ndarray:
    out = arr.copy()
    out[..., 3] = np.where(out[..., 3] < ALPHA_EMPTY / 255.0, 0, out[..., 3])
    return out


def dilate(mask: np.ndarray, radius: int) -> np.ndarray:
    if radius <= 0:
        return mask
    im = Image.fromarray((mask * 255).astype(np.uint8), "L").filter(ImageFilter.MaxFilter(radius * 2 + 1))
    return np.asarray(im) > 127


def touches_edge(arr: np.ndarray, margin: int = 2) -> bool:
    a = arr[..., 3] >= 0.5
    return bool(a[:margin].any() or a[-margin:].any() or a[:, :margin].any() or a[:, -margin:].any())

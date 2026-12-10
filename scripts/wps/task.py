"""Task workspace: a YYYYMMDD_HHMMSS folder per run, from a source image or from a brief."""

from __future__ import annotations

import re
import shutil
from datetime import datetime
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

from .util import nearest_aspect_ratio, write_json

SUBDIRS = ("layers", "elements", "views", "depth", "refs", "qa", "web")


def crop_solid_border(im: Image.Image) -> tuple[Image.Image, bool, tuple[int, int, int, int]]:
    """Detect a uniform outer frame (e.g. a grey mat around the artwork) and crop it."""
    rgb = im.convert("RGB")
    arr = np.asarray(rgb, dtype=np.int16)
    h, w, _ = arr.shape
    full = (0, 0, w, h)

    corners = np.array([arr[3, 3], arr[3, w - 4], arr[h - 4, 3], arr[h - 4, w - 4]])
    if np.abs(corners - corners[0]).max() > 14:
        return rgb, False, full

    bg = corners.mean(axis=0)
    edges = (arr[:2], arr[-2:], arr[:, :2], arr[:, -2:])
    if min((np.abs(e - bg).max(axis=2) <= 16).mean() for e in edges) < 0.94:
        return rgb, False, full

    mask = np.abs(arr - bg).max(axis=2) > 18
    ys, xs = np.where(mask.any(axis=1))[0], np.where(mask.any(axis=0))[0]
    if len(ys) == 0 or len(xs) == 0:
        return rgb, False, full

    x0, x1 = max(0, int(xs[0]) + 2), min(w, int(xs[-1]) - 1)
    y0, y1 = max(0, int(ys[0]) + 2), min(h, int(ys[-1]) - 1)
    if (x1 - x0) < w * 0.6 or (y1 - y0) < h * 0.6:
        return rgb, False, full
    if x0 < w * 0.015 and (w - x1) < w * 0.015 and y0 < h * 0.015 and (h - y1) < h * 0.015:
        return rgb, False, full
    return rgb.crop((x0, y0, x1, y1)), True, (x0, y0, x1, y1)


def init_task(base_dir: Path, image: Path | None, name: str | None, stamp: str | None) -> dict:
    if name and not re.match(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$", name):
        raise SystemExit("--name must be kebab-case: letters, digits, '-' or '_'")
    stamp = stamp or datetime.now().strftime("%Y%m%d_%H%M%S")
    if not re.fullmatch(r"\d{8}_\d{6}", stamp):
        raise SystemExit("--timestamp must look like YYYYMMDD_HHMMSS")
    folder = f"{stamp}_{name}" if name else stamp
    base = Path(base_dir).expanduser().resolve()
    task_dir = (base / folder).resolve()
    if task_dir.parent != base:
        raise SystemExit("task folder must sit directly in --base-dir")
    for sub in SUBDIRS:
        (task_dir / sub).mkdir(parents=True, exist_ok=True)

    meta: dict = {"task_dir": str(task_dir), "timestamp": stamp, "name": name, "source": None}
    if image is not None:
        src = Path(image).expanduser().resolve()
        if not src.is_file():
            raise SystemExit(f"Source image not found: {src}")
        raw = task_dir / f"original_raw{src.suffix.lower() or '.png'}"
        shutil.copy2(src, raw)
        with Image.open(src) as im:
            im = ImageOps.exif_transpose(im)
            original_size = list(im.size)
            clean, cropped, box = crop_solid_border(im)
        clean.save(task_dir / "original_clean.png")
        meta.update({
            "source": str(task_dir / "original_clean.png"),
            "raw_image": str(raw),
            "original_size": original_size,
            "size": list(clean.size),
            "border_cropped": cropped,
            "crop_box": list(box),
            "aspect_ratio": nearest_aspect_ratio(*clean.size),
        })
    write_json(task_dir / "task_meta.json", meta)
    return meta

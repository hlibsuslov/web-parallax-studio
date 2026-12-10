"""QA for generated assets: numbers the agent can act on plus contact sheets it can look at."""

from __future__ import annotations

import shutil
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from . import imaging
from .util import composite, load_rgba, read_json, save_rgba, write_json

# Thresholds on a 0..255 scale. Above them the layer is visibly off when layers move apart.
PLATE_DRIFT_MAX = 10.0
LAYER_DRIFT_MAX = 14.0
RECOMPOSITE_MAX = 9.0


def _checker(w: int, h: int, cell: int = 12) -> Image.Image:
    y, x = np.indices((h, w))
    b = ((x // cell) + (y // cell)) % 2
    arr = np.where(b[..., None] == 0, np.array([20, 24, 36], np.uint8), np.array([34, 40, 56], np.uint8))
    return Image.fromarray(arr.astype(np.uint8), "RGB").convert("RGBA")


def contact_sheet(items: list[tuple[str, np.ndarray]], path: Path, height: int = 420) -> str:
    h0, w0 = items[0][1].shape[:2]
    cw = max(160, int(round(height * w0 / h0)))
    pad, hdr = 16, 36
    sheet = Image.new("RGB", (pad + len(items) * (cw + pad), pad + hdr + height + pad), (12, 15, 24))
    draw = ImageDraw.Draw(sheet)
    for i, (title, arr) in enumerate(items):
        im = Image.fromarray((np.clip(arr, 0, 1) * 255).astype(np.uint8), "RGBA").resize((cw, height), Image.LANCZOS)
        shown = Image.alpha_composite(_checker(cw, height), im).convert("RGB")
        x = pad + i * (cw + pad)
        sheet.paste(shown, (x, pad + hdr))
        draw.text((x + 4, pad + 10), title, fill=(235, 242, 255))
    path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(path)
    return str(path)


def topmost_regions(layers: list[np.ndarray]) -> list[np.ndarray]:
    """Per layer, the pixels where it is the visible, opaque surface in the flat original."""
    regions = []
    for i, lay in enumerate(layers):
        nearer = np.zeros(lay.shape[:2], bool)
        for other in layers[i + 1:]:
            nearer |= other[..., 3] > 0.1
        regions.append((lay[..., 3] > 0.9) & ~nearer)
    return regions


def _mae(a: np.ndarray, b: np.ndarray, mask: np.ndarray) -> float | None:
    if mask.sum() < 50:
        return None
    return round(float(np.abs(a[..., :3][mask] - b[..., :3][mask]).mean() * 255), 2)


def job_warnings(task_dir: Path) -> list[str]:
    """Recoveries recorded while normalising model output: they passed, but deserve a look."""
    path = task_dir / "jobs.json"
    if not path.is_file():
        return []
    out = []
    for job in read_json(path)["jobs"]:
        if job.get("status") != "done":
            continue
        for note in job.get("notes") or []:
            if note.startswith("recovered") or note.startswith("aspect drift"):
                out.append(f"{job['id']}: {note}")
    return out


def scene_report(task_dir: Path) -> dict:
    plan = read_json(task_dir / "plan.json")
    src = load_rgba(task_dir / "original_clean.png")
    files = [task_dir / "layers" / f"{l['id']}.png" for l in plan["layers"]]
    missing = [str(f) for f in files if not f.is_file()]
    if missing:
        return {"ok": False, "missing": missing}
    layers = [load_rgba(f) for f in files]
    issues, per_layer = [], []
    regions = topmost_regions(layers)
    for i, (lay, region, meta) in enumerate(zip(layers, regions, plan["layers"])):
        a = lay[..., 3]
        rec = {"id": meta["id"], "transparent_pct": round(float((a < 16 / 255).mean() * 100), 2),
               "drift_mae": _mae(lay, src, region)}
        if i == 0 and a.min() < 0.98:
            issues.append(f"{meta['id']}: the plate must be fully opaque")
        if i > 0 and rec["transparent_pct"] < 1.0:
            issues.append(f"{meta['id']}: no transparency; re-extract it as a true RGBA layer")
        # Small elements (birds, sparks) are legitimately tiny; only a near-empty layer is a miss.
        if i > 0 and (a > 0.5).sum() < 0.0002 * a.size:
            issues.append(f"{meta['id']}: almost empty; the model dropped this element")
        limit = PLATE_DRIFT_MAX if i == 0 else LAYER_DRIFT_MAX
        if rec["drift_mae"] is not None and rec["drift_mae"] > limit:
            issues.append(f"{meta['id']}: drifts from the original (MAE {rec['drift_mae']} > {limit}); "
                          "run `stabilize`, then regenerate this layer if it stays high")
        per_layer.append(rec)
    comp = composite(layers)
    recomposite = round(float(np.abs(comp[..., :3] - src[..., :3]).mean() * 255), 2)
    if recomposite > RECOMPOSITE_MAX:
        issues.append(f"re-composite differs from the original (MAE {recomposite} > {RECOMPOSITE_MAX})")
    diff = np.abs(comp[..., :3] - src[..., :3]).mean(axis=2, keepdims=True) * 4
    heat = np.dstack([np.clip(diff, 0, 1), np.clip(diff * 0.4, 0, 1), np.zeros_like(diff), np.ones_like(diff)])
    sheet = contact_sheet([(m["id"], l) for m, l in zip(plan["layers"], layers)]
                          + [("re-composite", comp), ("diff x4", heat)], task_dir / "qa" / "qa_layers.png")
    return {"ok": not issues, "issues": issues, "warnings": job_warnings(task_dir), "layers": per_layer,
            "recomposite_mae": recomposite, "qa_sheet": sheet}


def stabilize(task_dir: Path, margin: int = 6) -> dict:
    """Lock layers to the original where the original is the truth.

    The plate is regenerated as a whole, so areas no foreground covers can shift slightly: copy them
    back from the source (Google's recommended fix: use the plate only inside a dilated foreground
    mask). Layer pixels that are the visible top surface are re-coloured from the source when they
    are already well aligned, removing colour drift without moving edges.
    """
    plan = read_json(task_dir / "plan.json")
    src = load_rgba(task_dir / "original_clean.png")
    files = [task_dir / "layers" / f"{l['id']}.png" for l in plan["layers"]]
    backup = task_dir / "layers" / "_raw"
    backup.mkdir(exist_ok=True)
    layers = []
    for f in files:
        if not (backup / f.name).exists():
            shutil.copy2(f, backup / f.name)
        layers.append(load_rgba(backup / f.name))
    actions = []

    cover = np.zeros(src.shape[:2], bool)
    for lay in layers[1:]:
        cover |= lay[..., 3] > 0.02
    keep_plate = imaging.dilate(cover, margin)
    # Feather the seam so a slight colour shift of the regenerated plate never shows as a hard edge.
    weight = np.asarray(Image.fromarray((keep_plate * 255).astype(np.uint8), "L")
                        .filter(ImageFilter.GaussianBlur(max(1, margin // 2))), dtype=np.float32)[..., None] / 255.0
    plate = layers[0].copy()
    plate[..., :3] = plate[..., :3] * weight + src[..., :3] * (1 - weight)
    plate[..., 3] = 1.0
    layers[0] = plate
    actions.append(f"plate: {round(float((~keep_plate).mean() * 100), 1)}% restored from the source")

    for i, region in enumerate(topmost_regions(layers)):
        if i == 0:
            continue
        mae = _mae(layers[i], src, region)
        if mae is not None and mae <= LAYER_DRIFT_MAX:
            layers[i][..., :3] = np.where(region[..., None], src[..., :3], layers[i][..., :3])
            actions.append(f"{plan['layers'][i]['id']}: visible surface locked to source (MAE was {mae})")
        elif mae is not None:
            actions.append(f"{plan['layers'][i]['id']}: misaligned (MAE {mae}), left as is: regenerate it")
    for f, lay in zip(files, layers):
        save_rgba(lay, f)
    return {"ok": True, "actions": actions, "backup": str(backup)}


def elements_report(task_dir: Path, folder: str) -> dict:
    files = sorted((task_dir / folder).glob("*.png"))
    if not files:
        return {"ok": False, "issues": [f"no PNGs in {folder}/"]}
    issues, recs, items = [], [], []
    for f in files:
        arr = load_rgba(f)
        a = arr[..., 3]
        bbox = imaging.alpha_bbox(arr, pad=0)
        rec = {"file": f.name, "size": [arr.shape[1], arr.shape[0]], "coverage_pct": round(float((a > 0.5).mean() * 100), 2),
               "bbox": list(bbox) if bbox else None}
        if a.min() > 0.99:
            issues.append(f"{f.name}: opaque, no cut-out")
        elif imaging.touches_edge(arr):
            issues.append(f"{f.name}: object touches the image edge (cropped?)")
        recs.append(rec)
        items.append((f.stem, arr))
    sheet = contact_sheet(items, task_dir / "qa" / f"qa_{folder}.png", height=300)
    return {"ok": not issues, "issues": issues, "warnings": job_warnings(task_dir), "items": recs, "qa_sheet": sheet}


def report(task_dir: Path) -> dict:
    from .plan import kind_of

    kind = kind_of(read_json(task_dir / "plan.json"))
    if kind == "scene":
        res = scene_report(task_dir)
    elif kind == "elements":
        res = elements_report(task_dir, "elements")
    else:
        res = {"ok": (task_dir / "depth" / "depth_model.png").is_file()}
    write_json(task_dir / "qa" / "verify.json", res)
    return res

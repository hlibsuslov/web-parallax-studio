"""Web export: responsive AVIF/WebP (or SVG), trimmed layers with boxes, poster, depth map, scene.json."""

from __future__ import annotations

import base64
import io
import shutil
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

from . import imaging, structure, vectorize
from .util import composite, load_rgba, read_json, write_json

SCENE_VERSION = 1
CANVAS_WIDTHS = (640, 1280, 1920, 2560, 3840)
QUALITY = {"avif": {"quality": 72, "speed": 4, "subsampling": "4:4:4"},
           "webp": {"quality": 90, "method": 6, "alpha_quality": 100}}
RUNTIME_DIR = Path(__file__).resolve().parents[2] / "runtime"


def to_image(arr: np.ndarray) -> Image.Image:
    return Image.fromarray((np.clip(arr, 0, 1) * 255 + 0.5).astype(np.uint8), "RGBA")


def encode(arr: np.ndarray, out_dir: Path, stem: str, widths: list[int], opaque: bool = False) -> dict:
    """Write stem-<w>.avif/.webp for each width; return {format: [{w, url}]} with URLs relative to out_dir."""
    im = to_image(arr)
    if opaque:
        im = im.convert("RGB")
    native = im.width
    widths = sorted({min(w, native) for w in widths} | ({native} if native < min(widths, default=native) else set()))
    srcset: dict = {"avif": [], "webp": []}
    for w in widths:
        h = max(1, round(im.height * w / native))
        sized = im if w == native else im.resize((w, h), Image.LANCZOS)
        for fmt, opts in QUALITY.items():
            name = f"{stem}-{w}.{fmt}"
            sized.save(out_dir / name, fmt.upper(), **opts)
            srcset[fmt].append({"w": w, "url": name, "bytes": (out_dir / name).stat().st_size})
    return srcset


def lqip(arr: np.ndarray, width: int = 24) -> str:
    im = to_image(arr).convert("RGB")
    im = im.resize((width, max(1, round(im.height * width / im.width))), Image.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, "WEBP", quality=50)
    return "data:image/webp;base64," + base64.b64encode(buf.getvalue()).decode()


def canvas_widths(canvas_w: int) -> list[int]:
    """Standard breakpoints below the native width, plus the native width itself."""
    return [w for w in CANVAS_WIDTHS if w < canvas_w] + [canvas_w]


def layer_widths(canvas_w: int, box_w: float) -> list[int]:
    return sorted({max(64, round(w * box_w)) for w in canvas_widths(canvas_w)})


def depth_from_layers(layers: list[np.ndarray], zs: list[float]) -> np.ndarray:
    """Stepped depth (white = near) built from layer coverage, aligned with the layers by construction."""
    zmin, zmax = min(zs), max(zs)
    depth = np.zeros(layers[0].shape[:2], np.float32)
    for lay, z in zip(layers, zs):
        near = 1.0 - (z - zmin) / max(zmax - zmin, 1e-6)
        a = lay[..., 3]
        depth = depth * (1 - a) + near * a
    return depth


def save_depth(depth: np.ndarray, path: Path, max_w: int = 1024) -> None:
    im = Image.fromarray((np.clip(depth, 0, 1) * 255).astype(np.uint8), "L")
    if im.width > max_w:
        im = im.resize((max_w, round(im.height * max_w / im.width)), Image.LANCZOS)
    # Grow near regions by a few pixels: the shader then samples foreground colour at silhouettes
    # instead of smearing the background into them.
    im = im.filter(ImageFilter.MaxFilter(5)).filter(ImageFilter.GaussianBlur(1.2))
    im.save(path, optimize=True)


def _poster(arr: np.ndarray, out: Path, canvas_w: int) -> dict:
    widths = canvas_widths(canvas_w)
    return {"srcset": encode(arr, out, "poster", widths, opaque=True), "lqip": lqip(arr)}


def _layer_entry(meta: dict, arr: np.ndarray, out: Path, W: int, H: int, plate: bool) -> tuple[dict, int]:
    if plate:
        box_px, piece = (0, 0, W, H), arr
    else:
        arr = imaging.clean_trace_alpha(arr)
        box_px = imaging.alpha_bbox(arr) or (0, 0, W, H)
        piece = imaging.alpha_bleed(arr[box_px[1]:box_px[3], box_px[0]:box_px[2]])
    bx = [box_px[0] / W, box_px[1] / H, (box_px[2] - box_px[0]) / W, (box_px[3] - box_px[1]) / H]
    srcset = encode(piece, out, meta["id"], layer_widths(W, bx[2]), opaque=plate)
    entry = {"id": meta["id"], "name": meta.get("name", meta["id"]), "z": meta["z"],
             "box": [round(v, 5) for v in bx], "srcset": srcset}
    for key in ("motion", "blur"):
        if meta.get(key):
            entry[key] = meta[key]
    return entry, max(s["bytes"] for s in srcset["avif"])


def export_scene(task_dir: Path, plan: dict, out: Path, depth_source: str) -> dict:
    files = [task_dir / "layers" / f"{l['id']}.png" for l in plan["layers"]]
    layers = [load_rgba(f) for f in files]
    H, W = layers[0].shape[:2]
    zs = [float(l["z"]) for l in plan["layers"]]
    roles = structure.classify(layers, plan["layers"])

    model_depth = task_dir / "depth" / "depth_model.png"
    has_model = depth_source == "model" and model_depth.is_file()
    depth = load_rgba(model_depth)[..., 0] if has_model else depth_from_layers(layers, zs)
    save_depth(depth, out / "depth.png")
    mode, why = structure.recommend_mode(roles, has_model)

    # Layers mode: every layer as a card, extended under nearer layers so shifts reveal no seams.
    filled = structure.occlusion_fill(layers)
    entries, total = [], 0
    for i, (meta, arr) in enumerate(zip(plan["layers"], filled)):
        entry, size = _layer_entry(meta, arr, out, W, H, plate=i == 0)
        entries.append(entry)
        total += size

    scene = {
        "version": SCENE_VERSION, "mode": mode, "width": W, "height": H,
        "focusZ": float(plan["focus_z"]) if plan.get("focus_z") is not None else float(plan["layers"][len(plan["layers"]) // 2]["z"]),
        "poster": _poster(composite(layers), out, W),
        "layers": entries,
        "depth": {"map": "depth.png", "convention": "white-near", "source": "model" if has_model else "layers"},
        "structure": {"roles": roles, "why": why},
    }
    if has_model:
        # Hybrid: connected layers flatten into one base rendered through the depth map; detached
        # layers ride above it as cards, moved by the same law as the depth surface around them.
        attached = {r["id"] for r in roles if r["attached"]}
        keep = [lay for meta, lay in zip(plan["layers"], layers) if meta.get("role") == "plate" or meta["id"] in attached]
        base = composite(keep)
        pairs = structure.measured_pairs(layers, zs, depth, roles)
        overlays = []
        for meta, lay, entry in zip(plan["layers"][1:], layers[1:], entries[1:]):
            if meta["id"] in attached:
                continue
            overlays.append({**entry, "near": round(structure.nearness_for(meta, lay, depth, pairs), 4)})
        scene["hybrid"] = {"base": {"srcset": encode(base, out, "base", canvas_widths(W), opaque=True)},
                           "overlays": overlays}
        scene["depth"]["focus"] = round(float(np.median([d for _, d in pairs])) if pairs else 0.35, 4)
    write_json(out / "scene.json", scene)
    return {"scene": str(out / "scene.json"), "mode": mode, "why": why, "roles": roles, "layers": len(entries),
            "largest_avif_total_kb": round(total / 1024)}


def _element_asset(arr: np.ndarray, out: Path, stem: str, vector_pref: str) -> dict:
    arr = imaging.clean_trace_alpha(arr)
    bbox = imaging.alpha_bbox(arr) or (0, 0, arr.shape[1], arr.shape[0])
    piece = arr[bbox[1]:bbox[3], bbox[0]:bbox[2]]
    asset = {"width": piece.shape[1], "height": piece.shape[0]}
    if vector_pref != "raster":
        decision = vectorize.try_vector(piece, out / f"{stem}.svg", force=vector_pref == "svg")
        asset["vector"] = decision
        if decision.get("vector") or decision.get("forced"):
            asset["svg"] = f"{stem}.svg"
    piece = imaging.alpha_bleed(piece)
    widths = [w for w in (256, 512, 1024, 2048) if w < piece.shape[1]] + [piece.shape[1]]
    asset["srcset"] = encode(piece, out, stem, widths)
    return asset


def export_elements(task_dir: Path, plan: dict, out: Path) -> dict:
    entries, report = [], []
    for el in plan["elements"]:
        arr = load_rgba(task_dir / "elements" / f"{el['id']}.png")
        asset = _element_asset(arr, out, el["id"], el.get("vector", "auto"))
        entry = {"id": el["id"], "name": el.get("name", el["id"]), "z": el.get("z", 1000), **asset}
        if el.get("place"):  # {x, y, w} as fractions of the scene box
            p = el["place"]
            entry["box"] = [p["x"], p["y"], p["w"], p["w"] * asset["height"] / asset["width"] * plan.get("canvas_ratio", 16 / 9)]
        for key in ("motion", "alt"):
            if el.get(key):
                entry[key] = el[key]
        entries.append(entry)
        report.append({"id": el["id"], "svg": asset.get("svg"), "vector": asset.get("vector")})
    scene = {"version": SCENE_VERSION, "mode": "layers", "overlay": True,
             "width": round(1000 * plan.get("canvas_ratio", 16 / 9)), "height": 1000,
             "focusZ": plan.get("focus_z", 1000),
             "layers": sorted([e for e in entries if "box" in e], key=lambda e: -e["z"]),
             "assets": entries}
    write_json(out / "scene.json", scene)
    return {"scene": str(out / "scene.json"), "elements": report}


def normalise_views(views: list[np.ndarray]) -> list[np.ndarray]:
    """Same object height and centre in every frame, so swapping frames never jumps."""
    boxes = [imaging.alpha_bbox(v, pad=0) for v in views]
    if any(b is None for b in boxes):
        raise SystemExit("a turntable view is empty; regenerate it before export")
    heights = [b[3] - b[1] for b in boxes]
    target_h = float(np.median(heights))
    side = max(views[0].shape[:2])
    out = []
    for v, b in zip(views, boxes):
        crop = v[b[1]:b[3], b[0]:b[2]]
        # Same height everywhere, but never larger than the frame (a wide view would overflow it).
        s = min(target_h / (b[3] - b[1]), side / (b[2] - b[0]), side / (b[3] - b[1]))
        size = (max(1, round(crop.shape[1] * s)), max(1, round(crop.shape[0] * s)))
        crop = imaging.resize_to(crop, size)
        canvas = np.zeros((side, side, 4), np.float32)
        y0, x0 = (side - size[1]) // 2, (side - size[0]) // 2
        canvas[y0:y0 + size[1], x0:x0 + size[0]] = crop[: side - y0, : side - x0]
        out.append(canvas)
    return out


def export_turntable(task_dir: Path, plan: dict, out: Path) -> dict:
    jobs = read_json(task_dir / "jobs.json")["jobs"]
    frames = sorted(((j["yaw"], task_dir / j["outputs"][0]) for j in jobs if "yaw" in j), key=lambda t: t[0])
    views = normalise_views([load_rgba(p) for _, p in frames])
    entries = []
    for k, ((yaw, _), arr) in enumerate(zip(frames, views)):
        side = arr.shape[1]
        entries.append({"yaw": yaw, "srcset": encode(imaging.alpha_bleed(arr), out, f"view-{k}",
                                                     [w for w in (512, 1024) if w < side] + [side])})
    scene = {"version": SCENE_VERSION, "mode": "frames", "width": views[0].shape[1], "height": views[0].shape[0],
             "frames": entries}
    write_json(out / "scene.json", scene)
    return {"scene": str(out / "scene.json"), "frames": len(entries)}


def export_depth_photo(task_dir: Path, out: Path) -> dict:
    src = load_rgba(task_dir / "original_clean.png")
    depth = load_rgba(task_dir / "depth" / "depth_model.png")[..., 0]
    save_depth(depth, out / "depth.png")
    H, W = src.shape[:2]
    scene = {"version": SCENE_VERSION, "mode": "depth", "width": W, "height": H, "poster": _poster(src, out, W),
             "depth": {"map": "depth.png", "convention": "white-near", "source": "model"}}
    write_json(out / "scene.json", scene)
    return {"scene": str(out / "scene.json")}


def _referenced_files(node) -> set[str]:
    if isinstance(node, dict):
        return set().union(*(_referenced_files(v) for v in node.values())) if node else set()
    if isinstance(node, list):
        return set().union(*(_referenced_files(v) for v in node)) if node else set()
    if isinstance(node, str) and "/" not in node and "\\" not in node and "." in node:
        return {node}
    return set()


def clear_previous_export(out: Path) -> None:
    """Remove only files a previous export listed in its scene.json. A non-empty folder without one is
    not ours (for example the project's public/ root): refuse rather than delete anything in it."""
    if not out.exists():
        return
    scene_file = out / "scene.json"
    if not scene_file.is_file():
        if any(out.iterdir()):
            raise SystemExit(f"--dest {out} is not empty and holds no scene.json; give the scene its own folder")
        return
    for name in _referenced_files(read_json(scene_file)):
        f = out / name
        if f.is_file() and f.suffix in (".avif", ".webp", ".svg", ".png"):
            f.unlink()
    scene_file.unlink()


def copy_runtime(dest: Path, react: bool) -> list[str]:
    dest.mkdir(parents=True, exist_ok=True)
    names = ["parallax-scene.js", "parallax-scene.d.ts"] + (["ParallaxScene.tsx"] if react else [])
    for n in names:
        shutil.copy2(RUNTIME_DIR / n, dest / n)
    return [str(dest / n) for n in names]


def export(task_dir: Path, dest: Path | None, depth_source: str = "model", runtime_dest: Path | None = None,
           react: bool = False) -> dict:
    plan = read_json(task_dir / "plan.json")
    out = Path(dest) if dest else task_dir / "web" / plan.get("name", "scene")
    clear_previous_export(out)
    out.mkdir(parents=True, exist_ok=True)
    kind = plan["kind"]
    if kind == "scene":
        res = export_scene(task_dir, plan, out, depth_source)
    elif kind == "elements":
        res = export_elements(task_dir, plan, out)
    elif kind == "turntable":
        res = export_turntable(task_dir, plan, out)
    else:
        res = export_depth_photo(task_dir, out)
    res["out_dir"] = str(out)
    write_json(task_dir / "web" / "last_export.json", {"out_dir": str(out.resolve())})
    res["total_kb"] = round(sum(f.stat().st_size for f in out.iterdir() if f.is_file()) / 1024)
    if runtime_dest:
        res["runtime"] = copy_runtime(Path(runtime_dest), react)
    from . import snippets

    res["integration"] = snippets.write(task_dir, out, Path(runtime_dest) if runtime_dest else None)
    return res

"""plan.json (written by the agent) -> jobs.json + prompts.md (archived, provider-neutral).

The agent decides *what* to make; this module adds the invariants every prompt needs, so they
are never forgotten or reworded between runs.
"""

from __future__ import annotations

from pathlib import Path

from .util import ASPECT_RATIOS, IMAGE_SIZES, read_json, write_json

PIXEL_LOCK = ("Keep the exact original canvas, framing, perspective, lighting, rendering style and pixel "
              "positions. Do not crop, zoom, pan, re-center, rescale, add borders, or shift any element.")
TRANSPARENT = ("Output a PNG with a 100% true transparent alpha background (no solid color fill, no white "
               "background, no black background, no checkerboard pattern).")
NO_TEXT = "No text, letters, logos, UI or watermarks."
COMPLETE_HIDDEN = ("Complete the parts of each element that are hidden behind nearer elements, so every layer "
                   "is whole when layers later move apart.")

KINDS = ("scene", "elements", "turntable", "depth-photo")


class PlanError(ValueError):
    pass


def style_block(plan: dict) -> str:
    style = plan.get("style") or {}
    bits = []
    if style.get("brief"):
        bits.append(f"Style: {style['brief']}")
    if style.get("palette"):
        bits.append("Use this exact palette: " + ", ".join(style["palette"]) + ".")
    if style.get("palette_ref"):
        bits.append("The attached palette swatch shows the exact brand colors.")
    if style.get("avoid"):
        bits.append("Avoid: " + ", ".join(style["avoid"]) + ".")
    return " ".join(bits)


def _style_refs(plan: dict) -> list[str]:
    style = plan.get("style") or {}
    refs = list(style.get("refs", []))
    if style.get("palette_ref"):
        refs.append(style["palette_ref"])
    return refs[:13]  # leave one slot of the 14-image limit for the source


def validate(plan: dict, task_dir: Path) -> None:
    kind = plan.get("kind")
    if kind not in KINDS:
        raise PlanError(f"kind must be one of {KINDS}")
    if plan.get("aspect_ratio", "16:9") not in ASPECT_RATIOS:
        raise PlanError(f"aspect_ratio must be one of {list(ASPECT_RATIOS)}")
    if plan.get("image_size", "2K") not in IMAGE_SIZES:
        raise PlanError(f"image_size must be one of {IMAGE_SIZES}")
    if kind == "scene":
        layers = plan.get("layers") or []
        if not 2 <= len(layers) <= 7:
            raise PlanError("a scene needs 2..7 layers (plate + 1..6 transparent layers)")
        if layers[0].get("role") != "plate":
            raise PlanError("layers[0] must have role 'plate' (the opaque, inpainted background)")
        zs = [float(l["z"]) for l in layers]
        if zs != sorted(zs, reverse=True):
            raise PlanError("layers must be ordered far to near (z strictly decreasing)")
        if not plan.get("source") and not plan.get("brief"):
            raise PlanError("a scene needs a source image or a brief to generate one")
    if kind == "elements" and not plan.get("elements"):
        raise PlanError("kind 'elements' needs an elements list")
    if kind == "turntable" and not (plan.get("views") or {}).get("subject"):
        raise PlanError("kind 'turntable' needs views.subject")
    if kind == "depth-photo" and not plan.get("source"):
        raise PlanError("kind 'depth-photo' needs a source image")
    for ref in _style_refs(plan):
        if not (task_dir / ref).is_file():
            raise PlanError(f"style ref not found in task dir: {ref}")


def _base_job(plan: dict, **kw) -> dict:
    job = {"aspect_ratio": plan.get("aspect_ratio", "16:9"), "image_size": plan.get("image_size", "2K"),
           "background": "auto", "status": "pending", "refs": []}
    job.update(kw)
    return job


def scene_image_job(plan: dict) -> dict:
    copy_space = plan.get("copy_space")
    prompt = " ".join(filter(None, [
        plan["brief"],
        "Compose it for a 2.5D parallax web hero: clear, separated depth bands (distant background, "
        "midground, main subject, near foreground framing), nothing important touching the frame edges.",
        f"Leave calm negative space {copy_space} for headline text." if copy_space else "",
        style_block(plan), NO_TEXT,
    ]))
    return _base_job(plan, id="source", kind="image", prompt=prompt, refs=_style_refs(plan),
                     background="opaque", outputs=["original_clean.png"])


def decompose_prompt(layers: list[dict]) -> str:
    lines = [f"Decompose the attached image into {len(layers)} separate full-canvas registered layers, "
             "ordered back to front:"]
    for i, lay in enumerate(layers):
        if i == 0:
            removed = ", ".join(lay.get("remove", [])) or "every element of the later layers"
            lines.append(f"Layer 0 - {lay['name']}: opaque background plate showing {lay['describe']}. "
                         f"Remove {removed} and seamlessly inpaint {lay.get('inpaint', 'the hidden areas with continuous surrounding texture')}.")
        else:
            lines.append(f"Layer {i} - {lay['name']}: only {lay['describe']}, on a transparent background.")
    lines += [f"Layers 1..{len(layers) - 1} are transparent RGBA PNGs of the full canvas, each holding only its "
              "elements at their original position and scale.", COMPLETE_HIDDEN, PIXEL_LOCK, NO_TEXT.replace(
                  "No text", "Do not add text"), "Return the layers in exactly this order."]
    return "\n".join(lines)


def layer_prompt(layers: list[dict], i: int) -> str:
    lay = layers[i]
    if i == 0:
        removed = ", ".join(lay.get("remove", [])) or ", ".join(l["describe"] for l in layers[1:])
        return " ".join([f"Recreate the attached image as an opaque background plate showing {lay['describe']}.",
                         f"Remove {removed} completely and seamlessly inpaint "
                         f"{lay.get('inpaint', 'the hidden areas with continuous surrounding texture')}.",
                         "No trace, shadow or reflection of the removed elements may remain.", PIXEL_LOCK])
    others = ", ".join(l["describe"] for j, l in enumerate(layers) if j not in (0, i))
    return " ".join([f"From the attached image, extract only {lay['describe']} as a full-canvas layer.",
                     f"Remove everything else (the background{', ' + others if others else ''}).",
                     "Complete any part of it that is hidden behind nearer elements.", TRANSPARENT, PIXEL_LOCK])


def scene_jobs(plan: dict, has_source: bool) -> list[dict]:
    layers = plan["layers"]
    jobs = [] if has_source else [scene_image_job(plan)]
    outs = [f"layers/{l['id']}.png" for l in layers]
    after = [] if has_source else ["source"]
    jobs.append(_base_job(plan, id="decompose", kind="decompose", route="api", prompt=decompose_prompt(layers),
                          refs=["original_clean.png"], outputs=outs, depends_on=after))
    for i, lay in enumerate(layers):
        jobs.append(_base_job(plan, id=f"layer-{lay['id']}", kind="layer", route="per-layer",
                              prompt=layer_prompt(layers, i), refs=["original_clean.png"],
                              background="opaque" if i == 0 else "transparent",
                              outputs=[outs[i]], depends_on=after))
    if plan.get("depth"):
        jobs.append(depth_job(plan, after))
    return jobs


def depth_job(plan: dict, after: list[str]) -> dict:
    prompt = ("Produce a relative depth map of the attached image: a grayscale PNG of exactly the same size "
              "and framing, white = nearest to the camera, black = farthest. Smooth gradients across surfaces, "
              "crisp steps at object boundaries, no colors, no text, no shading from the original lighting.")
    return _base_job(plan, id="depth", kind="depth", prompt=prompt, refs=["original_clean.png"],
                     background="opaque", outputs=["depth/depth_model.png"], depends_on=after)


def element_prompt(plan: dict, el: dict) -> str:
    return " ".join(filter(None, [
        el["describe"] + ".",
        "One isolated object, fully visible with a comfortable margin, not touching the image edges.",
        f"Lighting: {el.get('light', plan.get('light', 'soft key light from the upper left'))}.",
        "Shading is baked into the object; no ground shadow." if not el.get("shadow") else "",
        style_block(plan), TRANSPARENT, NO_TEXT,
    ]))


def element_jobs(plan: dict) -> list[dict]:
    return [_base_job(plan, id=f"el-{el['id']}", kind="element", prompt=element_prompt(plan, el),
                      refs=_style_refs(plan), background="transparent",
                      aspect_ratio=el.get("aspect_ratio", "1:1"), image_size=el.get("image_size", plan.get("image_size", "2K")),
                      outputs=[f"elements/{el['id']}.png"]) for el in plan["elements"]]


def turntable_jobs(plan: dict) -> list[dict]:
    v = plan["views"]
    count = int(v.get("count", 7))
    lo, hi = v.get("yaw_range", [-30, 30])
    angles = [round(lo + (hi - lo) * i / (count - 1)) for i in range(count)] if count > 1 else [0]
    center = min(range(count), key=lambda i: abs(angles[i]))
    base = {"id": "subject", "describe": v["subject"]}
    jobs = [_base_job(plan, id=f"view-{center}", kind="element", prompt=element_prompt(plan, base) +
                      " Front view, camera at eye level.", refs=_style_refs(plan), background="transparent",
                      aspect_ratio=v.get("aspect_ratio", "1:1"), outputs=[f"views/v{center}.png"], yaw=angles[center])]
    for i, deg in enumerate(angles):
        if i == center:
            continue
        side = "to its left" if deg < 0 else "to its right"
        prompt = " ".join([
            f"The same object as in the attached image: identical design, materials, colors and proportions,",
            f"rotated {abs(deg)} degrees around its vertical axis {side}.",
            "Same camera distance, height, framing, lighting and scale; the object stays centered.",
            TRANSPARENT, NO_TEXT])
        jobs.append(_base_job(plan, id=f"view-{i}", kind="element", prompt=prompt, refs=[f"views/v{center}.png"],
                              background="transparent", aspect_ratio=v.get("aspect_ratio", "1:1"),
                              outputs=[f"views/v{i}.png"], depends_on=[f"view-{center}"], yaw=deg))
    return jobs


def build(task_dir: Path) -> dict:
    plan = read_json(task_dir / "plan.json")
    validate(plan, task_dir)
    has_source = (task_dir / "original_clean.png").is_file()
    kind = plan["kind"]
    if kind == "scene":
        jobs = scene_jobs(plan, has_source)
    elif kind == "elements":
        jobs = element_jobs(plan)
    elif kind == "turntable":
        jobs = turntable_jobs(plan)
    else:
        jobs = [depth_job(plan, [])]
    write_json(task_dir / "jobs.json", {"kind": kind, "jobs": jobs})
    (task_dir / "prompts.md").write_text(render_prompts_md(plan, jobs), encoding="utf-8")
    return {"jobs": [{"id": j["id"], "kind": j["kind"], "route": j.get("route"), "outputs": j["outputs"]} for j in jobs],
            "prompts_md": str(task_dir / "prompts.md")}


def render_prompts_md(plan: dict, jobs: list[dict]) -> str:
    out = [f"# Prompts: {plan.get('name', plan['kind'])}", "",
           "Copy-paste ready for Antigravity, the Gemini app or AI Studio. Attach the listed reference files, "
           "save each result under the listed output path, then run `wps.py collect`.", ""]
    if plan["kind"] == "scene":
        out += ["| Layer | Role | z | Content |", "|---|---|---|---|"]
        out += [f"| {l['id']} | {l.get('role', 'layer')} | {l['z']} | {l['describe']} |" for l in plan["layers"]]
        out += ["", "Route **api** (one call, Gemini API / Vertex) or route **per-layer** (one call per layer, "
                "Antigravity / web). Run one route, not both.", ""]
    for j in jobs:
        out += [f"## {j['id']} ({j['kind']}{', route ' + j['route'] if j.get('route') else ''})", "",
                f"- Attach: {', '.join(j['refs']) or 'nothing'}",
                f"- Aspect ratio {j['aspect_ratio']}, size {j['image_size']}, background {j['background']}",
                f"- Save as: {', '.join(j['outputs'])}", "", "```text", j["prompt"], "```", ""]
    return "\n".join(out)

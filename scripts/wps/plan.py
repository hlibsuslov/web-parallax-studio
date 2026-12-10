"""plan.json (written by the agent) -> jobs.json + prompts.md (archived, provider-neutral).

The agent decides *what* to make; this module adds the invariants every prompt needs, so they
are never forgotten or reworded between runs.
"""

from __future__ import annotations

import re
from pathlib import Path

from PIL import Image

from .providers import GEMINI_MODEL, MODEL_NAME
from .util import ASPECT_RATIOS, IMAGE_SIZES, nearest_aspect_ratio, read_json, write_json

MODEL_KEYS = {"model", "provider", "generator", "image_model"}

PIXEL_LOCK = ("Keep the exact original canvas, framing, perspective, lighting, rendering style and pixel "
              "positions. Do not crop, zoom, pan, re-center, rescale, add borders, or shift any element.")
TRANSPARENT = ("Output a PNG with a 100% true transparent alpha background (no solid color fill, no white "
               "background, no black background, no checkerboard pattern).")
NO_TEXT = "No text, letters, logos, UI or watermarks."
COMPLETE_HIDDEN = ("Complete the parts of each element that are hidden behind nearer elements, so every layer "
                   "is whole when layers later move apart.")
KEEP_WHOLE = ("Shadows and reflections stay on the layer of the object that casts them. Thin parts (hair, "
              "antennas, branches, railings, grass blades) stay whole and on their own layer. An element cut by "
              "the image edge stays cut at the same place. Do not add, duplicate, restyle or recolor anything.")
MOTION_LIMITS = {"float": 0.03, "drift": 0.03, "rotate": 8.0}

KINDS = ("scene", "elements", "depth-photo")
REMOVED_KINDS = {
    "turntable": ("kind 'turntable' was removed: an object turning towards the cursor is not layered parallax. "
                  "Keep the object at one stable view and let the planes around it move: make it a layer of a "
                  "'scene' (from a product photo or a brief), or the focus-depth element of an 'elements' "
                  "composition with props in front of and behind it. See references/plan-schema.md, "
                  "'Migrating from turntable'."),
}


from .util import SAFE_ID  # noqa: E402  (shared with providers)


class PlanError(ValueError):
    pass


def _check_ids(ids: list, what: str) -> None:
    """Ids become file names: keep them to a safe alphabet and unique."""
    for i in ids:
        if not isinstance(i, str) or not SAFE_ID.match(i):
            raise PlanError(f"{what} id {i!r} must match {SAFE_ID.pattern}")
    if len(set(ids)) != len(ids):
        raise PlanError(f"{what} ids must be unique")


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


def kind_of(plan: dict) -> str:
    """The plan's kind, with a migration message for kinds that no longer exist."""
    kind = plan.get("kind")
    if kind in REMOVED_KINDS or "views" in plan:
        raise PlanError(REMOVED_KINDS["turntable"])
    if kind not in KINDS:
        raise PlanError(f"kind must be one of {KINDS}")
    return kind


def validate(plan: dict, task_dir: Path) -> None:
    chosen = sorted(MODEL_KEYS & set(plan))
    if chosen:
        raise PlanError(f"{', '.join(chosen)}: the image model is fixed to {MODEL_NAME}; pick an access route with "
                        "`run --provider` or `collect --route`, not a model")
    kind = kind_of(plan)
    if plan.get("aspect_ratio", "16:9") not in ASPECT_RATIOS:
        raise PlanError(f"aspect_ratio must be one of {list(ASPECT_RATIOS)}")
    if plan.get("image_size", "2K") not in IMAGE_SIZES:
        raise PlanError(f"image_size must be one of {IMAGE_SIZES}")
    if kind == "scene" and not plan.get("source") and not plan.get("brief"):
        raise PlanError("a scene needs a source image or a brief to generate one")
    if kind == "scene" and (plan.get("layers") or (task_dir / "original_clean.png").is_file()):
        layers = plan.get("layers") or []
        if not 2 <= len(layers) <= 7:
            raise PlanError("a scene needs 2..7 layers (plate + 1..6 transparent layers)")
        if layers[0].get("role") != "plate":
            raise PlanError("layers[0] must have role 'plate' (the opaque, inpainted background)")
        try:
            zs = [float(l["z"]) for l in layers]
        except (KeyError, TypeError, ValueError):
            raise PlanError("every layer needs a numeric z") from None
        if any(z <= 0 for z in zs) or any(a <= b for a, b in zip(zs, zs[1:])):
            raise PlanError("layers must be ordered far to near with z > 0 strictly decreasing")
        _check_ids([l.get("id") for l in layers], "layer")
        if not all(isinstance(l.get("describe"), str) and l["describe"].strip() for l in layers):
            raise PlanError("every layer needs a describe: what exactly it holds")
        for lay in layers:
            _check_motion(lay)
    if kind == "elements":
        if not plan.get("elements"):
            raise PlanError("kind 'elements' needs an elements list")
        _check_ids([e.get("id") for e in plan["elements"]], "element")
        for e in plan["elements"]:
            _check_element(e)
            _check_motion(e)
    _check_safe_area(plan.get("safe_area"))
    if "focus_z" in plan and not (isinstance(plan["focus_z"], (int, float)) and plan["focus_z"] > 0):
        raise PlanError("focus_z must be > 0")
    if not SAFE_ID.match(str(plan.get("name", "scene"))):
        raise PlanError("name must be kebab-case: letters, digits, '-' or '_' (it becomes a folder name)")
    if kind == "depth-photo" and not plan.get("source") and not plan.get("brief"):
        raise PlanError("kind 'depth-photo' needs a source image or a brief to generate one")
    root = task_dir.resolve()
    for ref in _style_refs(plan):
        path = (task_dir / ref).resolve()
        if root not in path.parents or not path.is_file():
            raise PlanError(f"style ref must be a file inside the task folder: {ref}")


def _check_motion(item: dict) -> None:
    """Idle motion is for living things (birds, lanterns, leaves) and stays subtle; blur is depth of field."""
    motion = item.get("motion") or {}
    if not isinstance(motion, dict):
        raise PlanError(f"{item.get('id')}: motion must be an object")
    for key, limit in MOTION_LIMITS.items():
        v = motion.get(key, 0)
        if not isinstance(v, (int, float)) or abs(v) > limit:
            raise PlanError(f"{item.get('id')}: motion.{key} must be a number within +-{limit}: larger idle motion "
                            "reads as floating stickers, not depth")
    if "period" in motion and not (isinstance(motion["period"], (int, float)) and motion["period"] >= 2):
        raise PlanError(f"{item.get('id')}: motion.period must be at least 2 seconds")
    blur = item.get("blur", 0)
    if not isinstance(blur, (int, float)) or not 0 <= blur <= 6:
        raise PlanError(f"{item.get('id')}: blur must be 0..6 px")


def _check_safe_area(area) -> None:
    if area is None:
        return
    ok = isinstance(area, list) and len(area) == 4 and all(isinstance(v, (int, float)) for v in area)
    if not ok or not (0 <= area[0] < 1 and 0 <= area[1] < 1 and 0 < area[2] <= 1 - area[0] and 0 < area[3] <= 1 - area[1]):
        raise PlanError("safe_area must be [x, y, w, h] as fractions of the canvas, inside it")


def _check_element(e: dict) -> None:
    """An element is one plane of a layered composition: it needs a depth and a place in the scene."""
    if not (isinstance(e.get("z"), (int, float)) and not isinstance(e["z"], bool) and e["z"] > 0):
        raise PlanError(f"element {e['id']}: needs a numeric z > 0 (its depth plane)")
    place = e.get("place")
    if not isinstance(place, dict) or not all(isinstance(place.get(k), (int, float)) for k in ("x", "y", "w")):
        raise PlanError(f"element {e['id']}: needs place {{x, y, w}} (fractions of the scene box). Elements are "
                        "planes of one composition; loose icons or stickers are outside this skill")
    if not 0 < place["w"] <= 1 or not -0.5 <= place["x"] <= 1 or not -0.5 <= place["y"] <= 1:
        raise PlanError(f"element {e['id']}: place.w must be in (0, 1] and x, y within the scene")


def _base_job(plan: dict, **kw) -> dict:
    job = {"aspect_ratio": plan.get("aspect_ratio", "16:9"), "image_size": plan.get("image_size", "2K"),
           "background": "auto", "status": "pending", "refs": []}
    job.update(kw)
    return job


def scene_image_job(plan: dict) -> dict:
    copy_space = plan.get("copy_space")
    composition = ("Compose it with a clear recession from the near foreground to the far background, one continuous "
                   "space, nothing important touching the frame edges." if plan["kind"] == "depth-photo" else
                   "Compose it for a 2.5D parallax web hero: clear, separated depth bands (distant background, "
                   "midground, main subject, near foreground framing), nothing important touching the frame edges.")
    prompt = " ".join(filter(None, [
        plan["brief"],
        composition,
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
            lines.append(f"Layer 0 - {lay.get('name', lay['id'])}: opaque background plate showing {lay['describe']}. "
                         f"Remove {removed} and seamlessly inpaint {lay.get('inpaint', 'the hidden areas with continuous surrounding texture')}.")
        else:
            lines.append(f"Layer {i} - {lay.get('name', lay['id'])}: only {lay['describe']}, on a transparent background.")
    lines += [f"Layers 1..{len(layers) - 1} are transparent RGBA PNGs of the full canvas, each holding only its "
              "elements at their original position and scale.", COMPLETE_HIDDEN, KEEP_WHOLE, PIXEL_LOCK, NO_TEXT.replace(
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
                     "Complete any part of it that is hidden behind nearer elements.", KEEP_WHOLE, TRANSPARENT,
                     PIXEL_LOCK])


LOOK_FIRST = ("Look at original_clean.png before planning layers: a generated image never matches its brief "
              "exactly. Write plan.json `layers` for the planes this image actually has (and `safe_area` around "
              "its subject), then run `plan` again and `run` the decomposition.")


def scene_jobs(plan: dict, has_source: bool) -> list[dict]:
    if not has_source:
        # Decomposition waits until the agent has looked at the generated image and planned its real planes.
        return [scene_image_job(plan)]
    layers = plan["layers"]
    jobs = []
    outs = [f"layers/{l['id']}.png" for l in layers]
    after: list[str] = []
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


def build(task_dir: Path) -> dict:
    plan = read_json(task_dir / "plan.json")
    validate(plan, task_dir)
    has_source = (task_dir / "original_clean.png").is_file()
    if has_source and plan["kind"] in ("scene", "depth-photo"):
        # Layers and depth must come back at the source's proportions, never the plan's default.
        with Image.open(task_dir / "original_clean.png") as im:
            plan["aspect_ratio"] = nearest_aspect_ratio(*im.size)
    kind = plan["kind"]
    if kind == "scene":
        jobs = scene_jobs(plan, has_source)
    elif kind == "elements":
        jobs = element_jobs(plan)
    elif has_source:
        jobs = [depth_job(plan, [])]
    else:  # a depth photo from a brief: the image first, then its depth map
        jobs = [scene_image_job(plan), depth_job(plan, ["source"])]
    data = {"kind": kind, "jobs": jobs}
    if kind == "scene" and not has_source:
        data["next"] = LOOK_FIRST
    write_json(task_dir / "jobs.json", data)
    (task_dir / "prompts.md").write_text(render_prompts_md(plan, jobs), encoding="utf-8")
    res = {"jobs": [{"id": j["id"], "kind": j["kind"], "route": j.get("route"), "outputs": j["outputs"]} for j in jobs],
           "prompts_md": str(task_dir / "prompts.md")}
    if data.get("next"):
        res["next"] = data["next"]
    return res


def render_prompts_md(plan: dict, jobs: list[dict]) -> str:
    out = [f"# Prompts: {plan.get('name', plan['kind'])}", "",
           f"Every image must come from **{MODEL_NAME}** (`{GEMINI_MODEL}`) and nothing else. In AI Studio select "
           f"`{GEMINI_MODEL}`; in Antigravity or the Gemini app use them only when they show that {MODEL_NAME} "
           "answers. Attach the listed reference files, save each result under the listed output path, then run "
           "`wps.py collect --route manual` (or `--route antigravity-host`).", ""]
    if plan["kind"] == "scene" and any(j["kind"] == "decompose" for j in jobs):
        out += ["| Layer | Role | z | Content |", "|---|---|---|---|"]
        out += [f"| {l['id']} | {l.get('role', 'layer')} | {l['z']} | {l['describe']} |" for l in plan["layers"]]
        out += ["", "Either the **api** job (one call returns every layer) or the **per-layer** jobs (one call per "
                "layer, same image attached each time). Run one of the two, not both.", ""]
    for j in jobs:
        out += [f"## {j['id']} ({j['kind']}{', route ' + j['route'] if j.get('route') else ''})", "",
                f"- Attach: {', '.join(j['refs']) or 'nothing'}",
                f"- Aspect ratio {j['aspect_ratio']}, size {j['image_size']}, background {j['background']}",
                f"- Save as: {', '.join(j['outputs'])}", "", "```text", j["prompt"], "```", ""]
    return "\n".join(out)

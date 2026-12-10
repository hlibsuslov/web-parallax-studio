"""A self-contained preview page next to the export, for browser QA before wiring it into the project."""

from __future__ import annotations

import html
import os
import shutil
from pathlib import Path

from .export import RUNTIME_DIR
from .export import _referenced_files
from .plan import SAFE_ID
from .util import read_json

PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="icon" href="data:,">
<title>Preview: {name}</title>
<style>
  body {{ margin: 0; font: 14px/1.5 system-ui, sans-serif; background: #111318; color: #e9eaee; }}
  main {{ max-width: 1200px; margin: 0 auto; padding: 24px 16px 100vh; display: grid; gap: 40px; }}
  h2 {{ font-size: 14px; font-weight: 600; margin: 0 0 8px; color: #aab; }}
  parallax-scene {{ border-radius: 12px; background: #1b1e26; }}
  .card {{ max-width: 420px; }}
  .tall {{ height: 70vh; }}
</style>
</head>
<body>
<main>
{sections}
</main>
<script type="module">
  import "./parallax-scene.js";
  const scenes = [...document.querySelectorAll("parallax-scene")];
  let ready = 0;
  for (const s of scenes) s.addEventListener("parallax-ready", () => {{
    if (++ready === scenes.length) document.body.dataset.ready = "1";
  }});
</script>
</body>
</html>
"""


def sections_for(scene: dict, rel: str) -> list[str]:
    def sec(title: str, attrs: str, cls: str = "") -> str:
        c = f' class="{cls}"' if cls else ""
        return (f'<section><h2>{html.escape(title)}</h2><parallax-scene{c} src="{html.escape(rel, quote=True)}" '
                f'{attrs}></parallax-scene></section>')

    mode = scene["mode"]
    if mode == "depth" and not scene.get("layers"):
        return [sec("Depth photo: pointer", 'inputs="pointer" priority'), sec("Scroll", 'inputs="scroll" strength="0.03"')]
    if mode == "frames":
        return [sec("Turntable: the object turns towards the pointer", 'inputs="pointer drag" pointer-scope="element"', "card")]
    if scene.get("overlay"):
        return [sec("Floating elements: pointer + tilt", 'inputs="pointer tilt"'),
                sec("Card: 3D tilt with pop-out", 'inputs="pointer" pointer-scope="element" tilt3d="8"', "card")]
    why = scene.get("structure", {}).get("why", "")
    out = [sec(f"Recommended: {mode} ({why})", 'inputs="pointer tilt" priority')]
    for m, title in (("hybrid", "Hybrid: depth-map surface + detached cards"), ("depth", "Depth map only"),
                     ("layers", "Layers only (flat cards)")):
        if m != mode and (m != "hybrid" or scene.get("hybrid")):
            out.append(sec(title, f'mode="{m}" inputs="pointer"'))
    out += [sec("Scroll", 'inputs="scroll" dolly="0.1" strength="0.04"'),
            sec("Cover fit (full-bleed hero)", 'inputs="pointer" fit="cover"', "tall")]
    return out


def write(task_dir: Path) -> dict:
    plan = read_json(task_dir / "plan.json")
    name = str(plan.get("name", "scene"))
    if not SAFE_ID.match(name):
        raise SystemExit(f"plan name {name!r} is not a safe folder name")
    web = (task_dir / "web").resolve()
    scene_dir = web / name
    last = web / "last_export.json"
    if last.is_file():
        exported = Path(read_json(last)["out_dir"]).resolve()
        if exported != scene_dir:
            if not (exported / "scene.json").is_file():
                raise SystemExit(f"last export {exported} holds no scene.json")
            # Exported into the project (--dest): mirror it here so one folder serves the preview.
            # Only a previous mirror of ours (a folder with scene.json directly in web/) is replaced.
            if scene_dir in exported.parents or exported in scene_dir.parents:
                raise SystemExit("export folder and preview folder must not contain each other")
            if scene_dir.exists():
                if scene_dir.parent != web or scene_dir.is_symlink() or not (scene_dir / "scene.json").is_file():
                    raise SystemExit(f"refusing to replace {scene_dir}")
                shutil.rmtree(scene_dir)
            scene_dir.mkdir()
            listed = _referenced_files(read_json(exported / "scene.json")) | {"scene.json"}
            for name in sorted(listed):
                src = exported / name
                if src.is_file() and not src.is_symlink() and src.parent == exported:
                    shutil.copyfile(src, scene_dir / name)
    scene = read_json(scene_dir / "scene.json")
    shutil.copy2(RUNTIME_DIR / "parallax-scene.js", web / "parallax-scene.js")
    rel = os.path.relpath(scene_dir / "scene.json", web).replace("\\", "/")
    sections = sections_for(scene, rel)
    page = web / "preview.html"
    page.write_text(PAGE.format(name=html.escape(name), sections="\n".join(sections)), encoding="utf-8")
    return {"preview": str(page), "serve": f'python -m http.server 8765 --bind 127.0.0.1 --directory "{web}"',
            "url": "http://127.0.0.1:8765/preview.html", "ready_signal": 'document.body.dataset.ready === "1"'}

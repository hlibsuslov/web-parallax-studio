"""A self-contained preview page next to the export, for browser QA before wiring it into the project."""

from __future__ import annotations

import os
import shutil
from pathlib import Path

from .export import RUNTIME_DIR
from .util import read_json

PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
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


def sections_for(mode: str, rel: str) -> list[str]:
    def sec(title: str, attrs: str, cls: str = "") -> str:
        c = f' class="{cls}"' if cls else ""
        return f'<section><h2>{title}</h2><parallax-scene{c} src="{rel}" {attrs}></parallax-scene></section>'

    if mode == "frames":
        return [sec("Turntable: pointer picks the view", 'inputs="pointer drag" pointer-scope="element"', "card")]
    out = [
        sec("Layers: pointer + tilt", 'inputs="pointer tilt" priority'),
        sec("Depth map (WebGL): pointer", 'mode="depth" inputs="pointer"'),
        sec("Layers: scroll + dolly", 'inputs="scroll" dolly="0.12" strength="0.05"'),
        sec("Card: 3D tilt", 'inputs="pointer" pointer-scope="element" tilt3d="6"', "card"),
        sec("Cover fit (full-bleed hero)", 'inputs="pointer" fit="cover"', "tall"),
    ]
    return out if mode == "layers" else [out[1]]


def write(task_dir: Path) -> dict:
    plan = read_json(task_dir / "plan.json")
    web = task_dir / "web"
    scene_dir = web / plan.get("name", "scene")
    scene = read_json(scene_dir / "scene.json")
    shutil.copy2(RUNTIME_DIR / "parallax-scene.js", web / "parallax-scene.js")
    rel = os.path.relpath(scene_dir / "scene.json", web).replace("\\", "/")
    mode = scene["mode"] if not scene.get("overlay") else "overlay"
    sections = sections_for("layers" if mode == "overlay" else mode, rel)
    if mode == "overlay":
        sections = sections[:1] + sections[3:4]
    page = web / "preview.html"
    page.write_text(PAGE.format(name=plan.get("name", "scene"), sections="\n".join(sections)), encoding="utf-8")
    return {"preview": str(page), "serve": f'python -m http.server 8765 --bind 127.0.0.1 --directory "{web}"',
            "url": "http://127.0.0.1:8765/preview.html", "ready_signal": 'document.body.dataset.ready === "1"'}

"""INTEGRATION.md next to the export: ready code for the project's framework, with real paths."""

from __future__ import annotations

import os
from pathlib import Path

from .util import read_json


def scene_url(out_dir: Path, ctx: dict | None) -> str:
    """Public URL of scene.json: the export path below the project's public folder."""
    if ctx:
        public = Path(ctx["project"]) / ctx["profile"]["public_dir"]
        try:
            rel = out_dir.resolve().relative_to(public.resolve())
            return "/" + str(rel).replace("\\", "/") + "/scene.json"
        except ValueError:
            pass
    return f"/parallax/{out_dir.name}/scene.json"


def runtime_import(ctx: dict | None, runtime_dir: Path | None, tsx: bool) -> str:
    if not runtime_dir or not ctx:
        return "./parallax/ParallaxScene" if tsx else "/parallax-scene.js"
    rel = os.path.relpath(runtime_dir, Path(ctx["project"])).replace("\\", "/")
    if tsx and rel.startswith("src/"):
        return "@/" + rel[4:] + "/ParallaxScene"
    return "/" + rel + ("/ParallaxScene" if tsx else "/parallax-scene.js")


def attrs_for(scene: dict) -> str:
    if scene["mode"] == "frames":
        return 'inputs="pointer drag" pointer-scope="element"'
    if scene.get("overlay"):
        return 'inputs="pointer tilt" strength="0.04"'
    return 'inputs="pointer tilt" priority'


def poster_img(scene: dict, url_dir: str, jsx: bool) -> str:
    """The poster as a plain child <img>: server-rendered, so it is the LCP element and the no-JS view."""
    if not scene.get("poster"):
        return "{/* no poster: overlay scenes start empty */}" if jsx else "<!-- no poster -->"
    webp = scene["poster"]["srcset"]["webp"]
    srcset = ", ".join(f"{url_dir}/{s['url']} {s['w']}w" for s in webp)
    pri = 'fetchPriority="high"' if jsx else 'fetchpriority="high"'
    close = " />" if jsx else ">"
    return (f'<img src="{url_dir}/{webp[-1]["url"]}" srcSet="{srcset}" sizes="100vw" alt="" {pri}'
            f' width="{scene["width"]}" height="{scene["height"]}"{close}').replace("srcSet", "srcSet" if jsx else "srcset")


def floating_snippet(scene: dict, url_dir: str) -> str:
    """The popular `Floating` / `FloatingElement depth` pattern, for projects that already use it."""
    focus = scene.get("focusZ", 1000)
    rows = []
    for el in scene.get("assets", []):
        box = el.get("box")
        if not box:
            continue
        depth = round(max(0.2, focus / el["z"]) * 1.5, 2)
        src = el.get("svg") or el["srcset"]["webp"][-1]["url"]
        rows.append(f'  <FloatingElement depth={{{depth}}} className="top-[{box[1] * 100:.1f}%] left-[{box[0] * 100:.1f}%] '
                    f'w-[{box[2] * 100:.1f}%]">\n    <img src="{url_dir}/{src}" alt="" className="w-full h-auto" '
                    f'draggable={{false}} />\n  </FloatingElement>')
    return "<Floating sensitivity={1} easingFactor={0.05}>\n" + "\n".join(rows) + "\n</Floating>"


def write(task_dir: Path, out_dir: Path, runtime_dir: Path | None) -> str:
    scene = read_json(out_dir / "scene.json")
    ctx_path = task_dir / "design_context.json"
    ctx = read_json(ctx_path) if ctx_path.is_file() else None
    profile = (ctx or {}).get("profile", {})
    url = scene_url(out_dir, ctx)
    url_dir = url.rsplit("/", 1)[0]
    attrs = attrs_for(scene)
    react = profile.get("react") or profile.get("framework") in ("Next.js", "React", "Remix")
    parts = [f"# Integrating `{out_dir.name}`", "",
             f"- Scene: `{url}` ({scene['mode']}{', overlay' if scene.get('overlay') else ''}, "
             f"{scene['width']}x{scene['height']})",
             "- Text and buttons stay HTML on top of the scene; give the scene `alt` only if it carries meaning.",
             "- iOS asks permission for tilt from a tap. A scene behind content rarely gets that tap, so add a small "
             "control: `import { requestTiltPermission } from \"<runtime>/parallax-scene.js\"` and call it on click.", ""]
    if react:
        imp = runtime_import(ctx, runtime_dir, True)
        parts += ["## React / Next.js", "", "```tsx", f'import {{ ParallaxScene }} from "{imp}";', "",
                  "export function Hero() {", "  return (",
                  '    <section className="relative isolate min-h-[80svh] overflow-hidden">',
                  f'      <ParallaxScene src="{url}" {attrs} fit="cover" className="absolute inset-0 -z-10">',
                  f"        {poster_img(scene, url_dir, jsx=True)}",
                  "      </ParallaxScene>",
                  '      <div className="relative mx-auto max-w-5xl px-6 py-32">{/* headline, CTA */}</div>',
                  "    </section>", "  );", "}", "```", ""]
    else:
        imp = runtime_import(ctx, runtime_dir, False)
        parts += ["## HTML / any framework", "", "```html", f'<script type="module" src="{imp}"></script>',
                  '<section class="hero" style="position:relative;min-height:80svh;overflow:hidden">',
                  f'  <parallax-scene src="{url}" {attrs} fit="cover" style="position:absolute;inset:0;z-index:-1">',
                  f"    {poster_img(scene, url_dir, jsx=False)}", "  </parallax-scene>", "  <!-- headline, CTA -->",
                  "</section>", "```", "",
                  "Vue/Nuxt: mark the tag as custom (`compilerOptions.isCustomElement = t => t === 'parallax-scene'`) "
                  "and import the runtime in `onMounted`. Svelte/Astro: use the tag as is and import the runtime in a "
                  "client script.", ""]
    if scene.get("overlay"):
        parts += ["## Same elements with the `Floating` pattern", "",
                  "For projects that already use the Fancy Components `parallax-floating` (Motion) component:", "",
                  "```tsx", floating_snippet(scene, url_dir), "```", ""]
        loose = [a for a in scene.get("assets", []) if not a.get("box")]
        if loose:
            parts += ["## Unplaced assets", ""]
            for a in loose:
                webp = a["srcset"]["webp"]
                srcset = ", ".join(f"{url_dir}/{s['url']} {s['w']}w" for s in webp)
                main = a.get("svg") or webp[-1]["url"]
                parts.append(f"- `{a['id']}` ({a['width']}x{a['height']}): `<img src=\"{url_dir}/{main}\" "
                             f"srcset=\"{srcset}\" sizes=\"(min-width: 768px) 20vw, 40vw\" alt=\"\" "
                             f"width=\"{a['width']}\" height=\"{a['height']}\">`")
            parts.append("")
    path = task_dir / "web" / "INTEGRATION.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(parts), encoding="utf-8")
    return str(path)

"""Read a web project's existing design: tokens, palette, fonts, framework, imagery for style refs."""

from __future__ import annotations

import json
import math
import re
import shutil
from pathlib import Path

from PIL import Image, ImageDraw

from .util import write_json

SKIP_DIRS = {"node_modules", ".git", ".next", "dist", "build", "out", ".nuxt", ".svelte-kit", ".turbo",
             ".vercel", "coverage", ".venv", "venv", "__pycache__", ".cache", "storybook-static"}
STYLE_EXT = {".css", ".scss", ".sass", ".less", ".pcss"}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".avif", ".svg"}
MAX_FILE = 2_000_000
FRAMEWORKS = [("next", "Next.js"), ("nuxt", "Nuxt"), ("@sveltejs/kit", "SvelteKit"), ("astro", "Astro"),
              ("@remix-run/react", "Remix"), ("@angular/core", "Angular"), ("vue", "Vue"), ("svelte", "Svelte"),
              ("solid-js", "Solid"), ("react", "React")]
MOTION_LIBS = ["motion", "framer-motion", "gsap", "three", "@react-three/fiber", "lenis", "@studio-freight/lenis",
               "locomotive-scroll", "lottie-web", "@rive-app/canvas"]


def walk(root: Path, exts: set[str], limit: int = 4000):
    count = 0
    root_resolved = root.resolve()
    stack = [root]
    while stack:
        d = stack.pop()
        try:
            entries = sorted(d.iterdir())
        except OSError:
            continue
        for p in entries:
            if p.is_dir():
                if p.name not in SKIP_DIRS and not p.name.startswith(".") and not p.is_symlink():
                    stack.append(p)
            elif p.suffix.lower() in exts and not p.is_symlink() and root_resolved in p.resolve().parents:
                yield p
                count += 1
                if count >= limit:
                    return


# ---------- colour parsing ----------

def _clamp01(v: float) -> float:
    return max(0.0, min(1.0, v))


def _gamma(c: float) -> float:
    return 12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055


def oklch_to_rgb(L: float, C: float, H: float) -> tuple[float, float, float]:
    a, b = C * math.cos(math.radians(H)), C * math.sin(math.radians(H))
    l_ = (L + 0.3963377774 * a + 0.2158037573 * b) ** 3
    m_ = (L - 0.1055613458 * a - 0.0638541728 * b) ** 3
    s_ = (L - 0.0894841775 * a - 1.2914855480 * b) ** 3
    r = 4.0767416621 * l_ - 3.3077115913 * m_ + 0.2309699292 * s_
    g = -1.2684380046 * l_ + 2.6097574011 * m_ - 0.3413193965 * s_
    bl = -0.0041960863 * l_ - 0.7034186147 * m_ + 1.7076147010 * s_
    return tuple(_clamp01(_gamma(v)) for v in (r, g, bl))


def hsl_to_rgb(h: float, s: float, l: float) -> tuple[float, float, float]:
    h = (h % 360) / 360

    def f(n: float) -> float:
        k = (n + h * 12) % 12
        return l - s * min(l, 1 - l) * max(-1, min(k - 3, 9 - k, 1))

    return (f(0), f(8), f(4))


def _num(tok: str, pct_scale: float = 100.0) -> float:
    tok = tok.strip()
    if tok.endswith("%"):
        return float(tok[:-1]) / pct_scale
    if tok.endswith("deg"):
        return float(tok[:-3])
    return float(tok)


def to_hex(rgb: tuple[float, float, float]) -> str:
    return "#" + "".join(f"{round(_clamp01(c) * 255):02x}" for c in rgb)


def parse_color(value: str) -> str | None:
    v = value.strip().lower()
    if m := re.fullmatch(r"#([0-9a-f]{3,8})", v):
        h = m.group(1)
        if len(h) in (3, 4):
            h = "".join(c * 2 for c in h[:3])
        return "#" + h[:6]
    m = re.fullmatch(r"(rgba?|hsla?|oklch)\(\s*([^)]*)\)", v)
    if m:
        fn, args = m.group(1), [a for a in re.split(r"[\s,/]+", m.group(2)) if a]
        try:
            if fn.startswith("rgb"):
                return to_hex(tuple(_num(a, 100) if a.endswith("%") else float(a) / 255 for a in args[:3]))
            if fn.startswith("hsl"):
                return to_hex(hsl_to_rgb(_num(args[0]), _num(args[1]), _num(args[2])))
            L = _num(args[0]) if args[0].endswith("%") else float(args[0])
            return to_hex(oklch_to_rgb(L, _num(args[1], 250), _num(args[2]) if args[2] != "none" else 0))
        except (ValueError, IndexError):
            return None
    # shadcn v3 style bare HSL channels: "222.2 47.4% 11.2%"
    if m := re.fullmatch(r"(-?[\d.]+)(?:deg)?\s+([\d.]+)%\s+([\d.]+)%", v):
        return to_hex(hsl_to_rgb(float(m.group(1)), float(m.group(2)) / 100, float(m.group(3)) / 100))
    return None


# ---------- CSS tokens ----------

def css_blocks(text: str):
    """Yield (selector, body) for flat and one-level nested blocks; enough for :root/.dark/@theme."""
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    stack: list[tuple[str, int]] = []
    start = 0
    for i, ch in enumerate(text):
        if ch == "{":
            selector = text[start:i].strip().split(";")[-1].strip()
            stack.append((selector, i + 1))
            start = i + 1
        elif ch == "}":
            if stack:
                selector, body_start = stack.pop()
                yield " ".join(s for s, _ in stack + [(selector, 0)]), text[body_start:i]
            start = i + 1
        elif ch == ";":
            start = i + 1


def scheme_of(selector: str) -> str:
    s = selector.lower()
    if ".dark" in s or "dark" in s and "prefers-color-scheme" in s or '[data-theme="dark"]' in s:
        return "dark"
    return "light"


def collect_tokens(css_files: list[Path]) -> tuple[dict, dict]:
    tokens: dict[str, dict[str, str]] = {}
    fonts: set[str] = set()
    for f in css_files:
        try:
            if f.stat().st_size > MAX_FILE:
                continue
            text = f.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for selector, body in css_blocks(text):
            scheme = scheme_of(selector)
            for name, value in re.findall(r"(--[\w-]+)\s*:\s*([^;{}]+)", body):
                tokens.setdefault(name, {})[scheme] = value.strip()
            for fam in re.findall(r"font-family\s*:\s*([^;}]+)", body):
                fonts.add(fam.split(",")[0].strip().strip("'\""))
    return tokens, {"css_font_families": sorted(fonts)}


def resolve(value: str, tokens: dict, scheme: str, depth: int = 0) -> str:
    m = re.fullmatch(r"var\(\s*(--[\w-]+)\s*(?:,\s*([^)]+))?\)", value.strip())
    if not m or depth > 5:
        return value
    ref = tokens.get(m.group(1), {})
    nxt = ref.get(scheme) or ref.get("light") or m.group(2) or value
    return resolve(nxt, tokens, scheme, depth + 1)


COLOR_HINT = re.compile(r"color|background|foreground|primary|secondary|accent|muted|brand|surface|border|ring|"
                        r"destructive|card|popover|chart|sidebar|ink|paper|neutral|gray|grey|slate|zinc|stone|"
                        r"red|orange|amber|yellow|lime|green|emerald|teal|cyan|sky|blue|indigo|violet|purple|"
                        r"fuchsia|pink|rose", re.I)


def palette_from_tokens(tokens: dict) -> list[dict]:
    out = []
    for name, schemes in tokens.items():
        if not COLOR_HINT.search(name):
            continue
        entry = {"token": name}
        for scheme, raw in schemes.items():
            hexv = parse_color(resolve(raw, tokens, scheme))
            if hexv:
                entry[scheme] = hexv
        if len(entry) > 1:
            out.append(entry)
    return out


def tailwind_config_colors(root: Path) -> list[dict]:
    out = []
    for name in ("tailwind.config.ts", "tailwind.config.js", "tailwind.config.mjs", "tailwind.config.cjs"):
        f = root / name
        if f.is_file():
            text = f.read_text(encoding="utf-8", errors="replace")
            for key, val in re.findall(r"['\"]?([\w-]+)['\"]?\s*:\s*['\"](#[0-9a-fA-F]{3,8})['\"]", text):
                out.append({"token": f"tailwind.{key}", "light": parse_color(val)})
    return out


def font_imports(root: Path) -> list[str]:
    fonts = set()
    for f in walk(root, {".tsx", ".ts", ".jsx", ".js", ".astro", ".vue", ".svelte", ".html"}, limit=1500):
        try:
            text = f.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for names in re.findall(r"import\s*\{([^}]+)\}\s*from\s*['\"]next/font/google['\"]", text):
            fonts.update(n.strip().split(" as ")[0].replace("_", " ") for n in names.split(",") if n.strip())
        for fam in re.findall(r"fonts\.googleapis\.com/css2?\?family=([^&\"':]+)", text):
            fonts.add(fam.replace("+", " "))
        for pkg in re.findall(r"['\"]@fontsource(?:-variable)?/([\w-]+)['\"]", text):
            fonts.add(pkg.replace("-", " ").title())
    return sorted(fonts)


def shadcn_summary(path: Path) -> dict | None:
    """Style facts only; registries can carry auth headers and must not be copied."""
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    tw = data.get("tailwind") or {}
    return {"style": data.get("style"), "baseColor": tw.get("baseColor"), "cssVariables": tw.get("cssVariables"),
            "css": tw.get("css"), "iconLibrary": data.get("iconLibrary")}


def project_profile(root: Path) -> dict:
    pkg_path = root / "package.json"
    deps: dict = {}
    if pkg_path.is_file():
        pkg = json.loads(pkg_path.read_text(encoding="utf-8"))
        deps = {**pkg.get("dependencies", {}), **pkg.get("devDependencies", {})}
    framework = next((label for key, label in FRAMEWORKS if key in deps), "static" if (root / "index.html").is_file() else "unknown")
    tw = deps.get("tailwindcss")
    tw_major = int(m.group(1)) if tw and (m := re.search(r"(\d+)", tw)) else None
    public = next((d for d in ("public", "static", "src/assets", "assets") if (root / d).is_dir()), "public")
    if framework == "SvelteKit":
        public = "static"
    components = root / "components.json"
    return {
        "framework": framework,
        "typescript": (root / "tsconfig.json").is_file(),
        "react": "react" in deps,
        "tailwind": tw_major,
        "shadcn": shadcn_summary(components),
        "motion_libs": [m for m in MOTION_LIBS if m in deps],
        "public_dir": public,
        "suggested_asset_dir": f"{public}/parallax",
        "suggested_runtime_dir": "src/components/parallax" if (root / "src").is_dir() else "components/parallax",
    }


def image_inventory(root: Path, limit: int = 300) -> list[dict]:
    items = []
    for f in walk(root, IMAGE_EXT, limit=limit):
        rec = {"path": str(f.relative_to(root)).replace("\\", "/"), "bytes": f.stat().st_size}
        if f.suffix.lower() != ".svg":
            try:
                with Image.open(f) as im:
                    rec["size"] = list(im.size)
                    rec["alpha"] = im.mode in ("RGBA", "LA", "PA")
            except Exception:
                continue
        items.append(rec)
    return items


def pick_style_refs(images: list[dict], n: int = 4) -> list[dict]:
    """Largest illustrative images: not icons, favicons, OG cards or logos."""
    skip = re.compile(r"favicon|apple-touch|icon|logo|og[-_]|opengraph|twitter|manifest|sprite|avatar", re.I)
    raster = [i for i in images if i.get("size") and min(i["size"]) >= 256 and not skip.search(i["path"])]
    svgs = [i for i in images if i["path"].endswith(".svg") and i["bytes"] > 3000 and not skip.search(i["path"])]
    ranked = sorted(raster, key=lambda i: -i["size"][0] * i["size"][1]) + sorted(svgs, key=lambda i: -i["bytes"])
    return ranked[:n]


def palette_swatch(colors: list[tuple[str, str]], path: Path) -> str:
    """A labelled swatch image to attach as the model's colour reference."""
    cols = min(6, max(1, len(colors)))
    rows = math.ceil(len(colors) / cols)
    cw, ch = 220, 180
    im = Image.new("RGB", (cols * cw, rows * ch), "#ffffff")
    d = ImageDraw.Draw(im)
    for k, (label, hexv) in enumerate(colors):
        x, y = (k % cols) * cw, (k // cols) * ch
        d.rectangle([x + 8, y + 8, x + cw - 8, y + ch - 44], fill=hexv)
        d.text((x + 10, y + ch - 38), f"{label}\n{hexv}", fill="#111111")
    path.parent.mkdir(parents=True, exist_ok=True)
    im.save(path)
    return str(path)


def key_colors(palette: list[dict], limit: int = 12) -> list[tuple[str, str]]:
    priority = ["primary", "accent", "secondary", "brand", "background", "foreground", "muted", "card", "chart"]

    def rank(e: dict) -> int:
        n = e["token"].lower()
        return next((i for i, p in enumerate(priority) if p in n), len(priority))

    seen, out = set(), []
    for e in sorted(palette, key=rank):
        for scheme in ("light", "dark"):
            hexv = e.get(scheme)
            if hexv and hexv not in seen:
                seen.add(hexv)
                out.append((e["token"].lstrip("-") + ("" if scheme == "light" else " (dark)"), hexv))
        if len(out) >= limit:
            break
    return out[:limit]


def copy_refs(root: Path, refs: list[dict], dest: Path) -> list[str]:
    dest.mkdir(parents=True, exist_ok=True)
    out = []
    for k, ref in enumerate(refs):
        src = root / ref["path"]
        target = dest / f"style_{k}{'.png' if src.suffix.lower() in ('.svg', '.avif') else src.suffix.lower()}"
        try:
            if src.suffix.lower() == ".svg":
                import io

                import resvg_py

                png = resvg_py.svg_to_bytes(svg_path=str(src), width=1024)
                Image.open(io.BytesIO(bytes(png))).save(target)
            elif src.suffix.lower() == ".avif":
                with Image.open(src) as im:
                    im.save(target)
            else:
                shutil.copy2(src, target)
        except Exception:
            continue
        out.append(str(target))
    return out


def analyze(root: Path, task_dir: Path | None = None, refs: int = 4) -> dict:
    root = Path(root).resolve()
    css = list(walk(root, STYLE_EXT, limit=400))
    tokens, css_fonts = collect_tokens(css)
    palette = palette_from_tokens(tokens) + tailwind_config_colors(root)
    images = image_inventory(root)
    design_docs = [str(p.relative_to(root)).replace("\\", "/") for p in walk(root, {".md"}, limit=800)
                   if re.search(r"design|brand|style|tokens", p.stem, re.I)]
    ctx = {
        "project": str(root),
        "profile": project_profile(root),
        "palette": palette[:80],
        "key_colors": [{"label": l, "hex": h} for l, h in key_colors(palette)],
        "radius": tokens.get("--radius", {}).get("light"),
        "fonts": {"imports": font_imports(root), **css_fonts,
                  "tokens": {k: v.get("light") for k, v in tokens.items() if k.startswith("--font")}},
        "dark_mode": any("dark" in s for v in tokens.values() for s in v),
        "design_docs": design_docs[:20],
        "images": {"count": len(images), "style_ref_candidates": pick_style_refs(images)},
    }
    if task_dir:
        task_dir = Path(task_dir)
        if ctx["key_colors"]:
            ctx["palette_ref"] = "refs/palette.png"
            palette_swatch([(c["label"], c["hex"]) for c in ctx["key_colors"]], task_dir / "refs" / "palette.png")
        copied = copy_refs(root, ctx["images"]["style_ref_candidates"][:refs], task_dir / "refs")
        ctx["style_refs"] = [str(Path(c).relative_to(task_dir)).replace("\\", "/") for c in copied]
        write_json(task_dir / "design_context.json", ctx)
    return ctx

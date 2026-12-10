# web-parallax-studio

An Agent Skill that turns a brief or an image into depth assets a website can ship: parallax hero scenes
split into pixel-aligned RGBA layers, floating 3D-look elements, turntable objects that turn with the
pointer, and depth-map photos. Generated with Google's Nano Banana 3, matched to the project's existing
design, optimised to AVIF/WebP/SVG, and wired in with a dependency-free `<parallax-scene>` web component
that reacts to the pointer, scroll and device tilt.

Works with Claude Code, Codex CLI, Google Antigravity and any runner of `SKILL.md` skills.

## What it does

- **Picks the image route you already have.** Inside Antigravity it uses the built-in generator (your plan
  quota). Elsewhere: Gemini API, OpenRouter or Vertex AI (highest quality, native one-call layer
  decomposition, up to 8K), the Antigravity CLI, Codex's image generation, or a manual hand-off with copy-paste prompts. When a
  free and a paid route compete, it asks.
- **Reads your design.** CSS variables, Tailwind v3/v4 themes, shadcn, oklch/hsl colours converted to hex,
  fonts, dark mode, and your existing illustrations as style references; a palette swatch goes to the model.
- **Plans depth like a compositor.** One layer per real depth plane, an inpainted background plate,
  hidden parts completed so layers can move apart, invariant prompt text added by code.
- **Checks its own output.** Real alpha (keys out flat backgrounds, rejects painted checkerboards),
  alignment drift against the original, re-composite error, contact sheets for a visual check, and a
  `stabilize` pass that locks layers back to the source pixels.
- **Exports for the web.** Trimmed layers with recorded boxes, halo-free edge bleed, AVIF 4:4:4 + WebP at
  responsive widths, a poster with a blurred placeholder for LCP, a depth map, faithful SVG for flat
  elements, and an `INTEGRATION.md` with code for your framework.
- **Runs in any frontend.** `<parallax-scene>`: layers (CSS transforms), depth (WebGL steep parallax),
  frames (turntable); pointer, tilt, scroll, dolly zoom, 3D card tilt with pop-out, idle float; respects
  `prefers-reduced-motion`, pauses off-screen, SSR-safe, React wrapper included.

## Install

```bash
# Claude Code
git clone https://github.com/hlibsuslov/web-parallax-studio ~/.claude/skills/web-parallax-studio
# Codex CLI
git clone https://github.com/hlibsuslov/web-parallax-studio ~/.codex/skills/web-parallax-studio
# Antigravity (global; or <workspace>/.agents/skills/)
git clone https://github.com/hlibsuslov/web-parallax-studio ~/.gemini/config/skills/web-parallax-studio

pip install -r <skill folder>/requirements.txt
```

Python 3.10+. Optional: `GEMINI_API_KEY` (paid tier) or `OPENROUTER_API_KEY` for the API routes, Node for `svgo`, `opencv-python`
and `ffmpeg` for MP4 output.

## Use

Ask your agent, for example:

- "Make a parallax hero for our landing page: a lighthouse at dawn in our brand style."
- "Split this illustration into depth layers and make it follow the mouse."
- "Generate five floating 3D props for the pricing section that match our palette."
- "Make our mascot turn as the cursor moves."

The agent runs `scripts/wps.py` step by step (`doctor`, `init`, `analyze`, `plan`, `run`/`collect`,
`verify`, `stabilize`, `export`, `preview`) and checks the result in a browser.

## Runtime only

```html
<script type="module" src="/parallax-scene.js"></script>
<parallax-scene src="/parallax/home-hero/scene.json" inputs="pointer tilt" fit="cover" priority></parallax-scene>
```

Attributes are typed in `runtime/parallax-scene.d.ts`.

## Development

```bash
py -3 -m venv .venv && .venv/Scripts/python -m pip install -r requirements.txt
.venv/Scripts/python -m unittest discover -s tests
```

## Credits

Forked from [banana3-25d-parallax](https://github.com/maobao-ai/banana3-25d-parallax) by
[@maobao_ai](https://x.com/maobao_ai) (MIT): the original depth-layering workflow, border crop, layer QA
and the 60 fps MP4 renderer, which lives on as `wps.py video`. MIT licensed, see [LICENSE](LICENSE).

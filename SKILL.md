---
name: web-parallax-studio
description: >-
  Generates web-ready depth assets with Nano Banana 3 and ships them into a frontend project:
  parallax hero scenes split into pixel-aligned RGBA layers, floating 3D-look elements, turntable
  objects that turn with the pointer, depth-map photos, exported as responsive AVIF/WebP or traced
  SVG, plus a dependency-free <parallax-scene> runtime driven by pointer, scroll and device tilt.
  Matches the project's existing design (tokens, palette, fonts, imagery) and picks the image route
  the user has: Antigravity, Gemini API, OpenRouter, Vertex, Codex or a manual hand-off. Use when someone wants
  parallax, 2.5D, layered or mouse-reactive visuals, 3D-style decorative elements or illustrations
  for a site, to split an image into depth layers, or a 2.5D parallax video from one image.
---

# Web Parallax Studio

Turn a brief or an image into depth assets a frontend can ship: layers, cut-outs, views or a depth
map, optimised and wired into the page with the bundled runtime. Every image goes through one
**route** (the generator), every scene through a **plan** the agent writes, and every result through
**QA** before it reaches the project.

`<SKILL>` below is the folder holding this file. Run scripts with the project's Python 3.10+
(`py -3` on Windows). Every command prints one JSON object; read it before the next step.
First run in a session: `pip install -r <SKILL>/requirements.txt` if `doctor` reports missing modules.

## 1. Pick the route

```bash
python <SKILL>/scripts/wps.py doctor
```

- `ask_user` not null: ask the user exactly that question and wait. It is their call when a free
  plan route (Antigravity) competes with a paid API, or when no route is configured.
- `ask_user` null: use `recommended`.
- Keys stay in the environment. Ask the user to set `GEMINI_API_KEY` or `OPENROUTER_API_KEY`
  themselves; never ask them to paste a key into the chat, and never print one.

Routes, their limits and how each one is driven: [references/providers.md](references/providers.md).
Done when: one route is chosen and, if the user was asked, they answered.

## 2. Decide what to make

| Kind | Use for | Result |
|---|---|---|
| `scene` | Hero or section backdrop with real depth; from the user's image or a brief | Plate + 1-6 RGBA layers + depth map; export picks `layers`, `hybrid` or `depth` from the scene's structure |
| `elements` | Floating objects, 3D-look icons, stickers, decorative props, product cut-outs | Trimmed cut-outs (SVG when flat), optional placed overlay scene |
| `turntable` | A product or mascot that turns as the pointer moves | 5-9 views at set yaw angles, `frames` mode |
| `depth-photo` | A photo that must stay untouched, with a subtle 3D shift | Depth map + photo, WebGL `depth` mode |
| video | A 2.5D MP4 for social or a hero fallback | See [references/video.md](references/video.md) |

Pin down with the user only what you cannot infer: where it sits (full-bleed hero, card, section),
what drives motion (pointer, scroll, tilt), and whether headline text overlays it.
Done when: kind, kebab-case `name`, placement and inputs are fixed.

## 3. Read the project's design

```bash
python <SKILL>/scripts/wps.py init --name <name> [--image <user image>] --base-dir ./parallax-tasks
python <SKILL>/scripts/wps.py analyze --project . --task <task_dir>
```

`analyze` writes `design_context.json` (framework, Tailwind/shadcn, palette with light/dark hexes,
fonts, radius, motion libraries, asset folders), `refs/palette.png` and up to four existing
illustrations as `refs/style_*.png`. Open every file in `design_docs` and look at the style refs.
Then write the style block of the plan as
[references/design-analysis.md](references/design-analysis.md) describes.
Outside a web project, skip `analyze` and take the style from the user.
Done when: `style.brief` names medium, rendering, lighting, mood and palette hexes, and every
chosen ref is one you looked at.

## 4. Plan

Write `<task_dir>/plan.json` ([references/plan-schema.md](references/plan-schema.md)), then:

```bash
python <SKILL>/scripts/wps.py plan --task <task_dir>
```

The plan is where quality is decided; [references/prompting.md](references/prompting.md) holds
the depth rules. In short: one layer per real depth plane (3-6, never padded), ordered far to near
with `z`; name what each layer holds and what the plate must inpaint; `image_size` 4K for full-bleed
heroes, 2K for sections, cards and elements; `depth: true` for scenes. Decide what is one continuous
surface (ground, cliff, floor, a room) and what floats free (birds, clouds, props): continuous surfaces
cannot be cut into flat cards without seams, so they render through the depth map. Code appends the invariant
prompt text (pixel lock, true alpha, completion of hidden parts), so write content, not boilerplate.
Done when: `plan` returns the job list and `prompts.md` exists.

## 5. Generate

- Scripted routes (`gemini`, `vertex`, `openrouter`, `codex`, `agy`):
  `python <SKILL>/scripts/wps.py run --task <task_dir> --provider <route>`. `agy` also needs
  `--allow-agent-cli`, given only once the user accepted that route (it runs an unsandboxed agent).
  A scene decomposes in one call; if the layer count comes back wrong, `run` falls back to one call
  per layer by itself.
- `antigravity-host`: you are inside Antigravity. For each pending job in `jobs.json` (scenes: the
  `per-layer` route), ask the built-in image generator with the job's `prompt`, its `refs` attached
  and its `aspect_ratio`, at most 3 calls at a time, and save each result to the job's `outputs`
  path. Then run `collect`.
- `manual`: hand the user `<task_dir>/prompts.md`; it says what to attach and where to save. When
  they are back, run `collect`.

```bash
python <SKILL>/scripts/wps.py collect --task <task_dir>
```

`collect` and `run` normalise every file (PNG, RGBA, canvas size), key out a flat background when a
generator ignored transparency, and reject a painted checkerboard.
On a quota or capacity error, stop: keep what succeeded, tell the user which jobs remain and that
`prompts.md` lets them finish on the web.
Done when: the command returns `"ok": true`.

## 6. QA

```bash
python <SKILL>/scripts/wps.py verify --task <task_dir>
```

Open the `qa_sheet` image and look at it: missing parts, halos, elements on the wrong layer, a plate
still showing a removed subject. For scenes, `drift_mae` measures how far each layer strayed from
the original; the plate always drifts a little because the model repaints it whole, so run
`stabilize` (copies the original back wherever no layer covers it), then `verify` again. Regenerate a
layer that stays misaligned (`run --task <task_dir> --provider <route> --only layer-L3 --force`), at most
two rounds, then report what remains.
Done when: `verify` returns `"ok": true` and you looked at the sheet yourself.

## 7. Export and integrate

```bash
python <SKILL>/scripts/wps.py export --task <task_dir> \
  --dest <public_dir>/parallax/<name> --runtime-dest <suggested_runtime_dir> [--react]
```

Use `profile.public_dir` and `profile.suggested_runtime_dir` from `design_context.json`; add
`--react` for React/Next. Export trims every layer to its content box, bleeds edge colour into
transparent pixels (no halos), writes AVIF + WebP at responsive widths, a poster with a blurred
placeholder for the first paint, a depth map, and SVG where a flat element traces faithfully
([references/asset-formats.md](references/asset-formats.md)).
The export measures which layers touch each other or the bottom edge (one connected surface) and which
float free, and picks the renderer: `layers` when everything floats, `hybrid` (connected surface through
the depth map, free layers as cards above it) for landscapes and interiors, `depth` when nothing floats.
Read its `why`; override per layer with `"detached": true|false` in the plan when it misjudges.
Export also writes `<task_dir>/web/INTEGRATION.md`: code for the project's framework with real URLs,
the poster as a server-rendered child (the LCP image) and, for element sets, the `Floating` pattern.
Choose the pattern for the slot and wire it in the way the project builds components:
[references/web-integration.md](references/web-integration.md). Keep headlines and buttons as HTML
over the scene, never baked into images.
Done when: the component is in the page and the export's `total_kb` is reported.

## 8. See it working

Run `preview --task <task_dir>` and serve the printed folder, or open the project's dev server.
In a browser tool: wait for `parallax-ready`, screenshot with the pointer at the far left and far
right, at 360 px width, and with reduced motion emulated; read the console.
Done when: the two pointer screenshots differ by depth (near layers move most), no layer edge or
empty strip shows at any position, reduced motion holds still, and the console has no errors.

## Gotchas

- The plate must stay opaque: transparency on a decomposition makes layer 0 transparent too. The
  scripts never send it; keep it out of hand-written prompts as well.
- Ask Nano Banana for true alpha. A green-screen or solid fallback colour in the prompt makes it
  paint that colour instead. Only the Codex route asks for a magenta key, by design.
- A layer missing from the sheet usually means two depth planes were merged in one description;
  split it in the plan rather than retrying the same prompt.
- Strength above 0.05 tears thin foreground layers apart; 0.02-0.04 reads as depth, not motion.
- iOS asks permission for tilt from a tap. The runtime asks on a tap on the scene; a scene behind
  content needs a small control calling `requestTiltPermission()` (see `INTEGRATION.md`).
- The above-the-fold scene gets `priority` and its poster child; everything else `loading="lazy"`.
- Idle float stops 5 s after the last interaction (WCAG 2.2.2); `idle="loop"` needs a visible pause
  control calling `pause()`.

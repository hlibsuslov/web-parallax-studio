---
name: web-parallax-studio
description: >-
  Turns a single image or a visual brief into a spatially coherent, multilayered 2.5D composition for the
  web, powered by Nano Banana 3: an opaque reconstructed plate plus pixel-registered RGBA depth planes and a
  depth map, checked, optimised to AVIF/WebP and wired into the page with a dependency-free
  <parallax-scene> runtime that moves the planes at different rates with the pointer, scroll or device
  tilt. Picks layered, hybrid or depth-map rendering from the scene's real structure and matches the
  project's design. Use for parallax heroes, layered section backgrounds, scroll-driven scenes, interactive
  editorial illustrations, product compositions with depth, layered feature cards, or to split an existing
  image into depth layers. Every image comes from Nano Banana 3; the agent never generates images itself.
---

# Web Parallax Studio

Turn an image or a brief into real depth planes that move against each other on a web page. The agent
plans, prompts, checks and integrates; **every image is made by Nano Banana 3** through one access route.
Never generate an image with your own image tool or any other model, and never fall back to one: if no
route works, hand the user `prompts.md` for AI Studio instead.

`<SKILL>` below is the folder holding this file. Run scripts with the project's Python 3.10+ (`py -3` on
Windows). Every command prints one JSON object; read it before the next step (`ok: false` carries `error`).
First run in a session: `pip install -r <SKILL>/requirements.txt` if `doctor` reports missing modules.

## 1. Decide whether depth helps, and pick the route

Depth earns its place in a hero, a product moment, a scroll story or one illustration with real distance
in it. A diagram, a dense grid, flat art or copy that must stay still is better static: say so and stop.

```bash
python <SKILL>/scripts/wps.py doctor
```

- `ask_user` not null: ask exactly that and wait. It covers a free plan route against a paid API, a route
  whose model the scripts cannot see (the user must confirm it is Nano Banana 3), and no route at all.
- `ask_user` null: use `recommended`.
- Keys stay in the environment: ask the user to set `GEMINI_API_KEY` or `OPENROUTER_API_KEY` themselves;
  never ask for a key in the chat and never print one.

Routes and their limits: [references/providers.md](references/providers.md).
Done when: depth is justified, and one route is chosen (confirmed by the user if `doctor` asked).

## 2. Fix the slot and the inputs

| Kind | Use for | Result |
|---|---|---|
| `scene` | heroes, section backgrounds, scroll stories, editorial illustrations, product scenes; from the user's image or a brief | plate + 1-6 RGBA planes + depth map; export picks `layers`, `hybrid` or `depth` |
| `elements` | separate objects on depth planes: props around a headline, a product with things in front and behind, layered cards | placed cut-outs at set depths (SVG when flat) |
| `depth-photo` | a photo or continuous surface that must stay untouched | image + depth map, `depth` mode |

Pin down only what you cannot infer: where it sits, what drives motion (pointer, scroll, tilt), and what
HTML content sits over it. Video is a secondary output of a finished scene ([references/video.md](references/video.md)).
Done when: kind, kebab-case `name`, slot and inputs are fixed.

## 3. Read the project's design

```bash
python <SKILL>/scripts/wps.py init --name <name> [--image <user image>] --base-dir ./parallax-tasks
python <SKILL>/scripts/wps.py analyze --project . --task <task_dir>
```

`analyze` writes `design_context.json` (framework, palette, fonts, motion libraries, asset folders),
`refs/palette.png` and up to four existing illustrations as `refs/style_*.png`. Open every design doc and
look at the refs, then write the style block ([references/design-analysis.md](references/design-analysis.md)).
Outside a web project skip `analyze` and take the style from the user.
Done when: `style.brief` names medium, rendering, lighting, mood and palette hexes, and you looked at every ref you use.

## 4. Look, then plan the planes

Write `<task_dir>/plan.json` ([references/plan-schema.md](references/plan-schema.md)) and run
`python <SKILL>/scripts/wps.py plan --task <task_dir>`.

- **From a brief:** write the brief far to near and leave `layers` out. `plan` + `run` make only the
  source image and answer `next`: open `original_clean.png`, then plan the planes it really has.
- **From an image** (or once the source exists): look at it and name its structure first, things in air,
  continuous ground with free elements, or one continuous surface; then one layer per real plane (three to
  five typical, fewer for simple images, never padded), far to near with `z`, `focus_z` on the subject,
  `safe_area` around it, and what the plate must inpaint. Rules: [references/prompting.md](references/prompting.md).

Code appends the invariant prompt text (pixel lock, native alpha, completion of hidden parts, shadows with
their casters); write content, not boilerplate.
Done when: `plan` returns the decomposition jobs and `prompts.md` exists.

## 5. Generate with Nano Banana 3

- Scripted routes (`gemini`, `openrouter`, `vertex`, `agy`):
  `python <SKILL>/scripts/wps.py run --task <task_dir> --provider <route>`. `agy` also needs
  `--allow-agent-cli`, given only after the user accepted that route and confirmed its model. A scene
  decomposes in one call; a wrong layer count falls back to one call per layer by itself.
- `antigravity-host` (you are inside Antigravity, user confirmed the model): for each pending job in
  `jobs.json` (scenes: the `per-layer` jobs) ask the image generator with the job's `prompt`, its `refs`
  attached and its `aspect_ratio`, at most 3 at a time; save each result to the job's `outputs` path; then
  `python <SKILL>/scripts/wps.py collect --task <task_dir> --route antigravity-host`.
- `manual`: hand the user `<task_dir>/prompts.md` (AI Studio, `gemini-nano-banana-3`); when they are back,
  `collect --task <task_dir> --route manual`.

On a quota or credit error, stop: keep what succeeded, report the remaining jobs and `prompts.md`.
Run one task at a time per route.
Done when: the command returns `"ok": true` (and you followed its `next`, if any).

## 6. QA

```bash
python <SKILL>/scripts/wps.py verify --task <task_dir>
python <SKILL>/scripts/wps.py stabilize --task <task_dir>   # then verify again
```

Open the `qa_sheet` and look: a missing or merged plane, a halo, a broken thin part, the plate still showing
a removed subject or its shadow. Read `warnings` (an opaque layer that was keyed out is a recovery: check its
edges). `stabilize` locks visible surfaces to the source and leaves a plate alone where the model rightly
removed shadows. Regenerate a layer that stays wrong (`run ... --only layer-L3 --force`), at most two rounds,
then report what remains. Do not add planes just to get more movement.
Done when: `verify` returns `"ok": true` and you looked at the sheet yourself.

## 7. Export and integrate

```bash
python <SKILL>/scripts/wps.py export --task <task_dir> \
  --dest <public_dir>/parallax/<name> --runtime-dest <suggested_runtime_dir> [--react]
```

Export trims planes, bleeds edges (no halos), writes AVIF + WebP at responsive widths, a poster with a
blurred placeholder, the depth map, and picks the renderer from measured structure: `layers` when
everything floats, `hybrid` when part of the scene is one connected surface, `depth` when all of it is. Read
`why`, `roles` and `warnings` (seams in layers mode); override a layer with `"detached": true|false` in the
plan only when `why` is wrong. `<task_dir>/web/INTEGRATION.md` holds code for the project's framework with
real URLs. Wire it in the way the project builds components
([references/web-integration.md](references/web-integration.md)): headlines, buttons and navigation stay HTML
above the scene, the above-the-fold scene gets `priority` and its poster child, others `loading="lazy"`.
Done when: the component is in the page and `total_kb` is reported.

## 8. See it working

Run `preview --task <task_dir>` and serve the printed folder, or open the project's dev server. In a browser
tool: wait for `parallax-ready`, screenshot with the pointer at opposite corners, at 360 px width and with
reduced motion emulated; read the console.
Done when: near planes visibly move more than far ones, the subject holds still, no blank strip, seam, edge
or duplicated subject shows at any position, reduced motion holds still, and the console is clean.

## Gotchas

- The plate stays opaque: transparency on a decomposition would make layer 0 transparent too.
- Ask for native alpha only. A chroma-key or solid fallback colour in the prompt makes the model paint it.
- A plane missing from the sheet usually means two depth planes were merged in one `describe`; split it.
- Strength 0.02-0.04 reads as depth; above 0.05 thin foreground planes tear. Keep idle `motion` small and
  only on living things; no whole-card rotation.
- iOS asks permission for tilt from a tap; a scene behind content needs a small control calling
  `requestTiltPermission()` (see `INTEGRATION.md`).
- Old `turntable` plans and `frames` scenes are no longer supported: see "Migrating from turntable" in
  [references/plan-schema.md](references/plan-schema.md).

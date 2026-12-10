# web-parallax-studio

**Transform a single image or visual brief into a spatially coherent, multilayered 2.5D composition for the
web, powered by Nano Banana 3.**

An Agent Skill for Claude Code, Codex, Google Antigravity and any runner of `SKILL.md` skills. Your agent
looks at the image, plans its real depth planes, has Nano Banana 3 split it into an opaque background and
pixel-registered transparent planes plus a depth map, checks the result, and ships it with a dependency-free
`<parallax-scene>` web component that moves the planes at different rates with the pointer, scroll or tilt.

![Paper-craft floating islands: near clouds, balloons and islands move at different rates as the pointer circles](docs/media/hero.webp)

**Live showcase: [web-parallax-studio.hlixli.com](https://web-parallax-studio.hlixli.com)**

<sub>Every scene in this README and on the showcase was generated with Nano Banana 3 and processed by the skill
(OpenRouter route, December 2026): source image, decomposition, depth map. The props and the mascot come from
earlier runs of the same pipeline.</sub>

## What you can build

| Landscape heroes | Framing through the foreground |
|---|---|
| ![A dusk valley with sky lanterns and a cherry branch](docs/media/valley.webp) | ![A temple seen through jungle leaves](docs/media/jungle.webp) |
| The valley, river and ridges stay one surface (depth map); lanterns and the branch float above it. | Near leaves move most, the temple holds still at the focal plane, birds drift far behind. |
| **Abstract depth for product pages** | **Products that hold still** |
| ![Glass and chrome shapes floating at different depths](docs/media/abstract.webp) | ![Headphones on a pedestal with stones floating around](docs/media/product.webp) |
| Shapes separated by air: each is its own plane, so CSS transforms are exact. Copy goes on top as HTML. | The product sits on the focal plane and keeps its look and angle; the space around it moves. |
| **Elements on depth planes** | **Photos stay untouched** |
| ![A mascot among floating props on white](docs/media/props.webp) | ![A sunlit cafe corner with a subtle depth shift](docs/media/photo.webp) |
| Separate objects placed at set depths around your content, on any background. | Only a depth map is added; the photograph itself is never repainted. |

Also: layered section backgrounds, scroll-driven story sections (`inputs="scroll"`), interactive editorial
illustrations from an article's own image, and layered feature cards (`pointer-scope="element"`).

**When a static image is better:** flat art, diagrams, dense grids of cards, or copy that must stay perfectly
still. One interactive scene per viewport; depth everywhere reads as noise.

## From one image to depth planes

![The valley scene's planes fanned out along the depth axis: sky, ridges, valley, lanterns, branch](docs/media/planes.webp)

The agent names the image's structure before planning planes, and the export picks the renderer from what it
measures:

| Renderer | How it draws | Picked when |
|---|---|---|
| `layers` | trimmed RGBA planes moved with CSS transforms | everything is separated by air (islands, props, glass shapes) |
| `hybrid` | the connected surface through a WebGL depth map, free planes as cards above it | part of the scene is one surface (terrain, a canopy, an interior) |
| `depth` | one image and its depth map | the whole image is one surface (photos) |

A connected surface cut into flat cards opens seams as soon as the layers move; that is what `hybrid` avoids:

![Side by side: flat layers open a seam between cliff and grass; the hybrid renderer stays continuous](docs/media/compare.webp)

## How it works

![One generated image, its depth map, and five pixel-aligned RGBA layers](docs/media/pipeline.webp)

1. **Route.** `doctor` lists the Nano Banana 3 routes you have and asks you when the choice is yours.
2. **Design.** `analyze` reads your project's CSS variables, Tailwind themes, fonts and existing imagery.
3. **Look and plan.** From a brief, the source image is generated first and the agent looks at it; from your
   image, it looks right away. It plans one layer per real plane, far to near, the focal plane on the
   subject, and what the background must fill in. Code adds the invariant prompt text.
4. **Generate.** One call decomposes the scene into an opaque plate and transparent planes, plus a depth map;
   a failed decomposition falls back to one call per layer with the same constraints.
5. **QA.** Native alpha (an opaque result is keyed only as a flagged recovery), alignment versus tone drift,
   re-composite error, a contact sheet the agent looks at; `stabilize` locks planes back to the source.
6. **Export.** Trimmed planes with recorded boxes, halo-free edges, AVIF + WebP at responsive widths, a
   poster for the first paint, the depth map, the measured renderer and `INTEGRATION.md` for your framework.
7. **Verify.** A browser check at opposite pointer corners, 360 px and reduced motion.

## Nano Banana 3, and nothing else

The skill uses one image model. The routes reach it in different ways; none of them is a different model,
and nothing falls back to another generator or to the agent's own image tool.

| Route | Reached through | Model check |
|---|---|---|
| `gemini` | Gemini API (`gemini-nano-banana-3`), `GEMINI_API_KEY` | pinned id; a response naming another model is rejected |
| `openrouter` | OpenRouter (`google/gemini-nano-banana-3`), `OPENROUTER_API_KEY` | every response must report Nano Banana 3; verified end to end |
| `vertex` | Vertex AI, gcloud + `GOOGLE_CLOUD_PROJECT` | pinned id, as `gemini` |
| `antigravity-host` | Antigravity's built-in generator, when the agent runs inside it | you confirm it is Nano Banana 3 |
| `agy` | Antigravity CLI from another agent (experimental) | you confirm; needs `--allow-agent-cli` |
| `manual` | `prompts.md` in AI Studio with `gemini-nano-banana-3` selected | you confirm |

Plans cannot name a model, `run` refuses any other provider, and every file records the route and check
that produced it. A 2K scene costs about $0.45-0.75 through OpenRouter (source, five planes, depth map).
Details: [references/providers.md](references/providers.md).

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

Python 3.10+ with Pillow 11.2+ (AVIF), numpy, vtracer and resvg-py. Set `GEMINI_API_KEY` or
`OPENROUTER_API_KEY` in your environment for the API routes; the skill never asks for a key in chat and
never prints one. Optional: `svgo` for smaller SVGs, `opencv-python` and `ffmpeg` for the MP4 output.

## Use

Ask your agent, for example:

- *"Make a parallax hero for our landing page: a valley at dusk with sky lanterns, in our brand style."*
- *"Split this illustration into depth layers and make it react to scroll."*
- *"Put our headphones in a product section where things float in front of and behind them."*
- *"Add a subtle depth effect to the team photo on the about page."*

| Command | Does |
|---|---|
| `doctor` | the agent, the Nano Banana 3 routes, missing tools, the question to ask you |
| `init --name N [--image F]` | a task folder, from your image or empty for a brief |
| `analyze --project . --task T` | design tokens, palette swatch, style references |
| `plan --task T` | `plan.json` to `jobs.json` and a copy-paste `prompts.md` |
| `run --task T --provider P` | generate through a scripted route |
| `collect --task T --route antigravity-host\|manual` | adopt files made in Antigravity or by hand |
| `verify` / `stabilize --task T` | QA numbers and sheets; lock planes to the source |
| `export --task T --dest D --runtime-dest R [--react]` | web assets, `scene.json`, runtime, `INTEGRATION.md` |
| `preview --task T` | a local page with every renderer side by side |
| `video --task T` | an MP4 of the same planes (secondary output) |

## The runtime

```html
<script type="module" src="/parallax-scene.js"></script>
<parallax-scene src="/parallax/home-hero/scene.json" inputs="pointer tilt" fit="cover" priority>
  <img src="/parallax/home-hero/poster-1920.webp" alt="" fetchpriority="high">  <!-- LCP + no-JS view -->
</parallax-scene>
```

```tsx
import { ParallaxScene } from "@/components/parallax/ParallaxScene";

<ParallaxScene src="/parallax/home-hero/scene.json" inputs="pointer tilt" fit="cover" priority />
```

| Attribute | Meaning |
|---|---|
| `mode` | `layers`, `hybrid`, `depth`; defaults to what export measured |
| `inputs` | any of `pointer tilt scroll drag` |
| `strength` | parallax amount, default `0.03` |
| `dolly` | scroll-driven zoom of near planes |
| `fit="cover"` | fill a box of any shape, keeping the scene's safe area in view |
| `pointer-scope="element"` | measure the pointer inside the element instead of the viewport |
| `loading="lazy"` | fetch nothing until the scene nears the viewport |
| `idle="loop"` | keep idle float running (then render a pause control) |
| `alt` | makes the scene meaningful; without it the scene is decorative |

It respects `prefers-reduced-motion`, stops idle motion after 5 seconds (WCAG 2.2.2), pauses off-screen,
moves only compositor properties, never takes pointer events from content above it, keeps the poster child
in the layout (no shift), asks for iOS tilt permission on a tap, survives WebGL context loss, and is safe to
import during server rendering. About 7 KB gzipped. Typings: [`runtime/parallax-scene.d.ts`](runtime/parallax-scene.d.ts).

**Migrating from turntable:** the `turntable` plan kind and the `frames` renderer were removed; an object
turning towards the cursor is a different effect from layered depth. Old plans fail with a pointer to the
migration, old `frames` scenes show their fallback. Keep the object at one view on the focal plane and let
planes move around it: see "Migrating from turntable" in [references/plan-schema.md](references/plan-schema.md).

## Repository

```text
SKILL.md              the skill: eight steps with completion criteria
references/           routes, plan schema, prompting, design analysis, formats, integration, video
scripts/wps.py        CLI entry point; scripts/wps/ holds the pipeline
runtime/              <parallax-scene> web component, typings, React wrapper
tests/                unittest suite (no network) and browser tests (Playwright, optional)
evals/                prompts for evaluating the skill
```

## Development

```bash
py -3 -m venv .venv && .venv/Scripts/python -m pip install -r requirements-dev.txt
.venv/Scripts/python -m unittest discover -s tests
```

`requirements-dev.txt` adds Playwright for `tests/test_browser.py`; without it those tests are skipped.

## Credits

Forked from [banana3-25d-parallax](https://github.com/maobao-ai/banana3-25d-parallax) by
[@maobao_ai](https://x.com/maobao_ai): the original depth-layering workflow, border crop, layer QA and the
60 fps MP4 renderer, which lives on as `wps.py video`. Both projects are MIT licensed; see [LICENSE](LICENSE).

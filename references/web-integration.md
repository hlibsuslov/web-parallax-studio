# Integrating scenes into a site

`export` writes `<task>/web/INTEGRATION.md` with code for the detected framework and real URLs. This file is
the reasoning behind it: which pattern fits which slot, and the rules every integration keeps.

## Pick the pattern

| Slot on the page | Plan + renderer | Inputs and values | Assets |
|---|---|---|---|
| Immersive full-width hero, landscape or interior | `scene`, `hybrid` (export picks it), `fit="cover"`, `priority`, `safe_area` | pointer + tilt, strength 0.02-0.04 | plate + 3-5 layers + depth map, 4K |
| Hero of things in air (islands, clouds, props) | `scene`, `layers`, `fit="cover"`, `priority` | pointer + tilt, strength 0.03-0.05 | plate + 2-5 layers, 4K |
| Section background behind copy | `scene` with calm `copy_space`, `loading="lazy"` | pointer, strength 0.02 | plate + 2-3 layers, 2K |
| Scroll-driven story section | `scene`, `layers`, `loading="lazy"` | `inputs="scroll"`, `dolly` 0.05-0.12 | plate + 2-4 layers, 2K |
| Interactive editorial illustration | `scene` from the article's image (`init --image`) | pointer, `pointer-scope="element"` | plate + 2-4 layers, 2K |
| Product showcase | `scene` with the product at `focus_z`, or `elements` around it | pointer inside the block (`pointer-scope="element"`) | product stays still; planes in front and behind |
| Layered feature card or portfolio preview | `elements` or a small `scene`, `pointer-scope="element"` | strength 0.03-0.05 inside the card | 2-4 planes, 2K |
| Floating decorative elements around a headline | `elements`, every element placed at a depth | pointer, strength 0.03-0.05, `motion` on 1-3 | 3-6 cut-outs, 2K; SVG for flat ones |
| Photograph or continuous surface | `depth-photo`, `depth` | pointer, strength 0.015-0.025 | image + depth map |

Depth belongs where it earns attention. A page with depth in every section reads as noise and costs battery;
see "Does this need depth?" in [prompting.md](prompting.md).

## Rules every integration keeps

- **Content is HTML.** Headlines, buttons, navigation, prices and product details sit above the scene in the
  DOM; nothing readable is baked into images. The scene is decorative (`aria-hidden`) unless it carries
  meaning; then give it `alt`. Layers ignore pointer events, so content above stays clickable.
- **First paint.** For the hero, pass the poster `<img>` as the child of `<parallax-scene>` with
  `fetchpriority="high"`: it is server-rendered, it is the LCP element and the no-JavaScript view. Never fade
  the hero in from opacity 0.
- **No layout shift.** With `fit="cover"` the container sizes the scene (give it a height). Without `fit`,
  keep the poster child with its `width` and `height`: it holds the aspect ratio before the runtime runs.
- **Responsive crops.** Cover-fit keeps the plan's `safe_area` in view on narrow screens; the poster child
  gets the matching `object-position` in `INTEGRATION.md`. Put copy where the safe area is not.
- **Below the fold:** `loading="lazy"` and no `priority`; nothing is fetched until the scene nears the
  viewport.
- **Reduced motion** is handled by the runtime (static composition, no float, no dolly). Do not override it.
- **Idle float** stops 5 s after the last interaction (WCAG 2.2.2). With `idle="loop"`, render a visible
  pause button that calls `element.pause()` / `element.play()`.
- **Touch.** Phones get tilt (iOS asks permission from a tap; the runtime asks on the first tap on the
  scene, never on load). `inputs="... drag"` lets a finger move the scene; leave it out where the scene sits
  behind scrollable content. Scroll input works everywhere.
- **Subtle by default.** Strength 0.02-0.04; the subject holds still at `focus_z`; no whole-card rotation and
  no hover effects unrelated to depth.
- **Performance.** Only `transform` and `opacity` animate; the loop runs while the scene is visible and
  moving; listeners are passive. At most ~6 moving planes per scene and one interactive scene per viewport.

## Framework notes

- **React / Next.js:** use `ParallaxScene.tsx` (copied with `--react`). It is a client component that imports
  the runtime in `useEffect`; server rendering emits the tag and its poster child. React 19 passes attributes
  to custom elements directly; on React 18 numeric props still work because the runtime reads attributes.
- **Vue / Nuxt:** `compilerOptions.isCustomElement = (tag) => tag === "parallax-scene"`; import the runtime in
  `onMounted` (or a `.client` plugin in Nuxt).
- **Svelte / SvelteKit, Astro, plain HTML:** use the tag; load the runtime in a client script
  (`<script type="module">`, Astro: a `<script>` in the component).
- **Tailwind:** size the host with utilities (`absolute inset-0`, `aspect-[21/9]`).
- **CSS hooks:** the host exposes `--ps-x` / `--ps-y` (-1..1, smoothed) while running, e.g. for a light
  gradient that follows the pointer. Fallback children are hidden once the host gets `data-live`.
- **Events:** `parallax-ready` fires when every layer is decoded and the poster has handed over.

## Working with the project's motion

Follow the project's animation conventions; the runtime only moves this skill's planes.

- **GSAP / ScrollTrigger:** for pinned scroll stories, pin the section and let `inputs="scroll"` drive the
  depth, or drive the container with ScrollTrigger and keep `inputs="pointer"` on the scene.
- **Motion (framer-motion):** projects that already use the Fancy Components `parallax-floating` pattern get
  an equivalent `<Floating>` snippet for element compositions in `INTEGRATION.md`; depth there is
  `1.5 * focusZ / z`.
- **Native scroll-driven CSS** (`animation-timeline: view()`) suits entrance reveals around the scene.
- **Real 3D (three.js / R3F, Spline):** when the brief needs a free camera, rotating objects or physics,
  those tools fit better; this skill's planes can still serve as backdrops.

## What the runtime does not do

No object rotation, no free camera orbit, no physics, no video layers, no per-layer click handling, no
glare built in (use the CSS hooks).

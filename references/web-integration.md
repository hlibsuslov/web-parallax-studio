# Integrating scenes into a site

`export` writes `<task>/web/INTEGRATION.md` with code for the detected framework and real URLs. This file is
the reasoning behind it: which pattern fits which slot, and the rules every integration keeps.

## Pick the pattern

| Slot on the page | Kind + mode | Inputs and values | Assets |
|---|---|---|---|
| Full-bleed hero, landscape or interior | `scene`, `hybrid` (export picks it), `fit="cover"`, `priority` | pointer + tilt, strength 0.02-0.04 | plate + 3-5 layers + depth map, 4K |
| Full-bleed hero of floating things | `scene`, `layers`, `fit="cover"`, `priority` | pointer + tilt, strength 0.03-0.05 | plate + 2-5 layers, 4K |
| Section backdrop with scrolling story | `scene`, `layers` | `inputs="scroll"`, `dolly` 0.05-0.15 | plate + 2-4 layers, 2K, lazy |
| Floating props around a headline | `elements` with `place` (overlay scene) | pointer, strength 0.03-0.05, `motion` on 1-3 props | 3-8 cut-outs, 2K; SVG for flat ones |
| Feature or pricing card | `scene` or `elements`, `tilt3d` 6-10, `popout` 40-80, `pointer-scope="element"` | pointer inside the card | card plate + 1-3 pop-out cut-outs |
| Product / mascot showcase | `turntable`, `frames`, `pointer-scope="element"` | pointer + drag | 7-9 views within +-35 degrees |
| Photo that must stay untouched | `depth-photo`, `depth` | pointer, strength 0.02 | photo + depth map |
| Buttons, badges, list icons | `elements` without `place` (loose assets) | CSS hover only | 64-256 px cut-outs or SVG |

Interactive depth belongs where it earns attention: the hero, a product moment, one showcase card. A page
with depth in every section reads as noise and costs battery.

## Rules every integration keeps

- **Text is HTML.** Headlines, prices and buttons sit above the scene in the DOM; the scene is decorative
  (`aria-hidden`) unless it carries meaning, then give it `alt`.
- **First paint.** For the hero, pass the poster `<img>` as the child of `<parallax-scene>` with
  `fetchpriority="high"`: it is server-rendered, it is the LCP element, and it stays the view without
  JavaScript. Never fade the hero in from opacity 0; that delays LCP.
- **Below the fold** use `loading="lazy"` and no `priority`.
- **Reduced motion** is handled by the runtime (static composition, no float, no dolly). Do not override it.
- **Idle float** stops 5 s after the last interaction (WCAG 2.2.2). With `idle="loop"`, render a visible
  pause button that calls `element.pause()` / `element.play()`.
- **Tilt on iOS** needs a permission prompt from a user gesture; the runtime asks on the first tap on the
  scene. Do not ask on page load.
- **Performance.** Only `transform` and `opacity` animate; the loop runs while the scene is visible and
  moving, writes styles once per frame, and listeners are passive. Keep at most ~6 moving planes per scene
  and one interactive scene per viewport.

## Framework notes

- **React / Next.js:** use `ParallaxScene.tsx` (copied with `--react`). It is a client component that
  imports the runtime in `useEffect`; server rendering emits the tag and its poster child. React 19 passes
  attributes to custom elements directly; on React 18 numeric props still work because the runtime reads
  attributes.
- **Vue / Nuxt:** `compilerOptions.isCustomElement = (tag) => tag === "parallax-scene"`; import the runtime
  in `onMounted` (or a `.client` plugin in Nuxt).
- **Svelte / SvelteKit, Astro, plain HTML:** use the tag; load the runtime in a client script
  (`<script type="module">`, Astro: a `<script>` in the component).
- **Tailwind:** size the host with utilities (`absolute inset-0`, `aspect-[21/9]`); the runtime sets the
  aspect ratio only when no `fit` is given.
- **CSS hooks:** the host exposes `--ps-x` / `--ps-y` (-1..1, smoothed) while running, for glare, shadow
  or gradient effects in plain CSS, e.g.
  `background: radial-gradient(at calc(50% + var(--ps-x) * 30%) 30%, #fff3, transparent 60%)`.
  Fallback children are hidden once the host gets `data-live`.
- **Events:** `parallax-ready` fires when every layer is decoded and the poster has handed over.

## Working with other motion tools

The runtime moves the assets this skill makes; it is not a general animation library.

- **GSAP / ScrollTrigger:** for pinned scroll stories, drive the scene's container with ScrollTrigger and
  keep `inputs="pointer"` on the scene; or pin the section and let `inputs="scroll"` do the depth. The
  official GSAP skills (`greensock/gsap-skills`) cover the timeline side.
- **Motion (framer-motion):** projects with the Fancy Components `parallax-floating` pattern get an
  equivalent `<Floating>` snippet for element sets in `INTEGRATION.md`; depth there is `1.5 * focusZ / z`.
- **Native scroll-driven CSS** (`animation-timeline: view()`, Baseline in 2026) suits entrance reveals of
  loose elements; no runtime needed.
- **Magnetic buttons:** use the project's existing approach (GSAP `quickTo`, Motion springs) with icons
  from an `elements` set; strength 0.2-0.4 of the pointer offset, `pointer: fine` devices only.
- **Real 3D (three.js / R3F, Spline, Rive):** when the brief needs free camera movement, physics or
  vector-animated characters, those tools fit better; this skill's assets can still serve as textures or
  backdrops.

## What the runtime does not do

No physics, no free camera orbit, no video layers, no per-layer click handling (layers ignore pointer
events; put interactive HTML above the scene), no glare built in (use the CSS hooks).

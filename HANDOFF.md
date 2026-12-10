# HANDOFF — web-parallax-studio

Work log for agents picking the project up. Newest entry first.

---

## 2026-12-10 23:10 — refocus on layered depth, Nano Banana 3 only, real-scene QA, showcase site

**Done** (branch `refine-layered-depth`)
- Nano Banana 3 is the only image model: pinned ids, no env/job/plan overrides, OpenRouter responses must
  report the model, Codex image route and the dead upscale/svg tasks removed, route preflight, per-file
  provenance, `collect --route antigravity-host|manual`.
- Removed `turntable`/`frames`, loose elements (elements need `place` + `z`) and `tilt3d`/`popout`; old plans
  and scenes get a migration message. Every CLI error is one JSON object.
- Runtime: lazy loading, no layout shift with a poster child, cover crops keep `scene.safe`, stage takes no
  pointer events. Browser tests (Playwright, optional) for edges, 360 px, reduced motion, lazy, CLS.
- Six real scenes through OpenRouter (~$4 incl. retries). Fixes found on them: brief scenes stop after the
  source so the agent plans the planes it sees; depth-step classification measured on real scenes
  (connected 0.08-0.11, free 0.22-0.67); `motion` keeps living layers free; `stabilize` leaves clean plates
  alone and never restores removed shadows; tonal drift vs misalignment by edge correlation; occlusion fill
  only for connected surfaces; readable QA grid; keep-alive-only responses retried; `depth-photo` from a brief;
  `video --task` renders the scene's own planes.
- Docs rewritten (SKILL, README, references, evals); new demos in `docs/media/`.
- Showcase: private repo `hlibsuslov/web-parallax-studio-site` (`C:\Projects\web-parallax-studio-site`), live at
  https://web-parallax-studio.hlixli.com (hetzner-8gb, 127.0.0.1:8084 behind Caddy, engine manifest
  `~/deploy/registry/web-parallax-studio-site.yml`, `web-parallax-studio-site-autodeploy.timer`).

**Next**
- PR #1 merged into `main` on 2026-12-11 at the owner's request; branch `refine-layered-depth` deleted.
- README demos are recorded in virtual time with a drawn cursor (tooling kept locally in `.e2e/lab/`).
- The Codex `-Cyber` review could not run (its sandbox refused read commands); re-run it once Codex works.
  A Claude security audit ran instead: one Important issue (unchecked `scene_config.json` paths) fixed.
- Known gaps: faint plate traces under moved lanterns; contact shadows can leave with the plate; reflections
  of free elements stay on the surface layer.

**Open questions**
- None.

**Who and when**
- Claude Code, 2026-12-10 23:10.

---

## 2026-12-10 19:30 — real generations, hybrid renderer, reviews, publishing

**Done**
- OpenRouter route (`google/gemini-nano-banana-3`) verified with real generations: lighthouse scene
  (5 layers + depth map, $0.44 at 2K), four floating elements, a 5-view turntable, a flat icon traced to SVG.
- The model's grey depth map (white = near) is pixel-aligned and usable; the hybrid renderer relies on it.
- Scene structure analysis (connected surface vs free layers) and the `hybrid` renderer; occlusion fill,
  linear-time dilation and push-pull bleed.
- SVG tracing posterizes to exact flat colours first.
- Claude code review (11 important) and Codex Cyber review (1 critical, 7 important, then 5 more in round 2)
  fixed; 46 tests.
- Demo animations and the pipeline figure in `docs/media/`; README rewritten.

**Next**
- Try the `agy` route on a machine with Antigravity installed.
- Optional: publish the runtime as an npm package.

**Open questions**
- None.

**Who and when**
- Claude Code, 2026-12-10 19:30.

---

## 2026-12-10 17:10 — fork and first version

**Done**
- Cloned `maobao-ai/banana3-25d-parallax` (remote `upstream`) and reworked it into `web-parallax-studio`.
- CLI `scripts/wps.py`: doctor, init, analyze, plan, run, collect, verify, stabilize, export, preview, video.
- Routes: Gemini API (Interactions, urllib), Vertex, Antigravity (in-host and `agy -p`), Codex, manual.
- Project design analysis, AVIF/WebP/SVG export, INTEGRATION.md, `<parallax-scene>` runtime.

**Who and when**
- Claude Code, 2026-12-10 17:10.

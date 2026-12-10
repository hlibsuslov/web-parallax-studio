# HANDOFF — web-parallax-studio

Work log for agents picking the project up. Newest entry first.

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

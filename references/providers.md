# Image routes

One model family does the work: Google's **Nano Banana 3** (`gemini-nano-banana-3`, Dec 2026). The routes
differ in how the agent reaches it, what it costs, and how much control survives the trip.

| Route | Reached through | Layers in one call | Max size | Cost | Choose when |
|---|---|---|---|---|---|
| `gemini` | Gemini API Interactions, `GEMINI_API_KEY` | yes | 8K | ~$0.034 (1K), $0.05 (2K), $0.11 (4K), $0.34 (8K) per image; batch half | quality first, key exists |
| `openrouter` | OpenRouter chat completions, `OPENROUTER_API_KEY` | yes (verified) | 2K tested | Google price plus fee; a 2K scene of 5 layers + source + depth cost $0.44 | one key for many models, existing credits |
| `vertex` | Vertex AI `generateContent`, gcloud ADC + `GOOGLE_CLOUD_PROJECT` | yes | 8K | Cloud billing | the team runs on Google Cloud |
| `antigravity-host` | the host's built-in image generator, when the agent *is* Antigravity | no, one layer per call | ~1K reported | plan quota | user wants their subscription, not an API bill |
| `agy` | Antigravity CLI `agy -p` from another agent | no | ~1K reported | plan quota | Antigravity installed, agent is Claude Code / Codex |
| `codex` | Codex CLI built-in image generation | no, and not pixel-locked | model default | ChatGPT plan quota | single images and cut-outs only |
| `manual` | `prompts.md` pasted into Antigravity, the Gemini app or AI Studio | app-dependent | Gemini app 2K | free tiers | nothing else is configured |

Each route's own limits as of December 2026; re-check pricing before quoting it to a user.

## gemini (scripted, best)

- `POST https://generativelanguage.googleapis.com/v1beta/interactions`, header `x-goog-api-key`,
  `Api-Revision: 2026-05-20`. Implemented in `scripts/wps/providers/gemini.py` with urllib; no SDK.
- `response_format`: `type: "image"`, `mime_type: "image/png"`, `aspect_ratio` (14 values, see
  `util.ASPECT_RATIOS`), `image_size` `1K|2K|4K|8K` (uppercase K), `background` `auto|opaque|transparent`.
- Input images are parts `{"type":"image","mime_type":...,"data":<base64>}`; up to 14 per request
  (10 object, 4 character refs).
- `generation_config.thinking_level`: `high` for decomposition and cut-outs (crisper edges).
- Layer decomposition is prompt-driven; the response holds several image blocks in z-order, layer 0 the
  opaque inpainted plate. `background: "transparent"` would make layer 0 transparent too, so the code
  leaves it unset for decompositions.
- Thought images arrive in `thought` steps; only `model_output` images are kept.
- Upscale: `generation_config.image_config.task: "upscale"`, images only, no text, no aspect ratio.
- `svg_layering` returns an editable SVG with text and raster groups: useful for a banner with real
  copy, not for parallax layers.
- Long calls: decomposition, 4K/8K and SVG can take minutes; the client timeout is 900 s and 5xx /
  network errors retry twice. HTTP 429 stops the whole run (fail fast, report remaining jobs).
- Override the model id with `WPS_GEMINI_MODEL` when Google ships a successor.

## openrouter (scripted, verified 2026-12-10)

`POST https://openrouter.ai/api/v1/chat/completions`, model `google/gemini-nano-banana-3`,
`modalities: ["image","text"]`, `image_config: {image_size, aspect_ratio, background, output_format}`,
input images as `image_url` data-URL parts, `reasoning.effort: "high"`. Images come back in
`choices[0].message.images[].image_url.url`. Verified in a real run: `background: "transparent"` yields
native RGBA, a decomposition returns every layer in order in one response, the grey depth-map prompt returns
an aligned map, and `usage.cost` reports the real price (stored per job as `cost_usd`). Not available here:
`svg_layering`. Override the model id with `WPS_OPENROUTER_MODEL`.

## vertex

Same model through `https://aiplatform.googleapis.com/v1/projects/{project}/locations/global/publishers/google/models/gemini-nano-banana-3:generateContent`.
Global location only. `generationConfig.imageConfig` uses `imageSize`, `aspectRatio`, `background:
TRANSPARENT|OPAQUE|AUTO`, `imageOutputOptions.mimeType`, `task: UPSCALE|SVG_LAYERING`. Layers may come
back as `fileData.fileUri` (GCS); the client reads them with `gcloud storage cat`.

## antigravity-host

The agent runs inside Antigravity (`ANTIGRAVITY_AGENT` is set). Its built-in image generator takes a
natural-language request; there is no documented parameter schema, so state everything in the request:
the job's prompt verbatim, "attach these reference files", the aspect ratio, and the output path. It
writes results into the conversation's artifacts: copy each file to the job's `outputs` path, then run
`collect`. Run at most 3 generations at once and wait for a batch before starting the next; on a quota
or capacity error stop and report. Install the skill for Antigravity in `~/.gemini/config/skills/` or
the workspace's `.agents/skills/`.

## agy (experimental)

`agy -p "<request>" --output-format json --print-timeout 900`, run in the task folder, asking it to copy
the generated file into `_agy_out/`. Caveats: the image subagent writes its own prompt from the request
(pixel-lock wording can soften), results are ~1K, and headless `agy -p` has hung without a TTY on some
versions. `run` times out cleanly and reports; fall back to `manual`. The skill never adds
`--dangerously-skip-permissions`; if `agy` blocks on a permission prompt, tell the user and let them
decide. Because `agy` is a full agent without a sandbox switch, `run --provider agy` refuses to start
without `--allow-agent-cli`: pass it only after the user agreed to this route.

## codex

`codex exec --json -s read-only -i <ref>... -` with the brief on stdin; the file is taken from
`$CODEX_HOME/generated_images/<thread_id>/`, never from what the model claims. Transparency is requested;
when the output is opaque the brief's magenta fallback is keyed out locally (`imaging.key_out`, with
despill). Use it for `image` and `element` jobs; it cannot keep layers pixel-aligned with a source.

## manual

`prompts.md` lists every job with what to attach, aspect ratio, size and where to save the result.
Point the user at the Gemini app (2K on paid plans, 1K free) or AI Studio. Either route of a scene
works: the one-shot decomposition prompt, or one prompt per layer. `collect` validates whatever lands
in the task folder.

## Security model

- Keys are read from the environment only, sent in request headers, and never printed, logged or written.
- Paths from `plan.json` and `jobs.json` (ids, refs, outputs) must stay inside the task folder; ids are
  restricted to `[A-Za-z0-9_-]`; reference files are size-capped and must not be symlinks.
- Model responses: base64 is decoded strictly, responses and downloads are size-capped, images over
  100 megapixels are refused before decoding, and result URLs are fetched only from OpenRouter's storage
  hosts over https without redirects.
- Subprocesses get argument lists, never a shell; Windows `.cmd`/`.bat` shims refuse cmd metacharacters.
- `export` deletes only files its own previous `scene.json` listed; `preview` mirrors only listed files.
- Residual risk, accepted: someone who can already write into the task folder can swap a reference file
  for a symlink between the check and the read. That attacker controls the task anyway.

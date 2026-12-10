# Image routes: ways to reach Nano Banana 3

Every image this skill uses comes from Google's **Nano Banana 3** (`gemini-nano-banana-3`). The routes below
are ways to reach that one model; they differ in transport, price, limits and how much control survives the
trip, never in the model. The agent running the skill (Claude Code, Codex, Antigravity or another) plans,
writes prompts, runs the scripts, checks results and integrates them; it never draws images with its own
image tools, and the scripts never fall back to another generator.

| Route | Reached through | Layers in one call | Model check | Status (2026-12-10) |
|---|---|---|---|---|
| `gemini` | Gemini API Interactions, `GEMINI_API_KEY` | yes | request: pinned id addressed at Google; a response naming another model is rejected | parameters from Google's developer guide; not run end to end here |
| `openrouter` | OpenRouter chat completions, `OPENROUTER_API_KEY` | yes | response: OpenRouter must report `google/gemini-nano-banana-3` (or its dated slug) | verified end to end: decomposition, native alpha, depth maps |
| `vertex` | Vertex AI `generateContent`, gcloud ADC + `GOOGLE_CLOUD_PROJECT` | yes | request, as `gemini` (`modelVersion` checked when present) | same model id, global location; not run end to end here |
| `antigravity-host` | the host's built-in image generator, when the agent *is* Antigravity | no, one image per call | attested: the user confirms the generator is Nano Banana 3 | `collect --route antigravity-host` |
| `agy` | Antigravity CLI `agy -p` from another agent | no | attested; `agy` is told to refuse rather than use another model | experimental; needs `--allow-agent-cli` |
| `manual` | `prompts.md` pasted into AI Studio (or another interface that shows Nano Banana 3) | interface-dependent | attested | `collect --route manual` |

`run` refuses any other provider name, and refuses a route that is not set up before any job starts.
`plan` refuses `model`, `provider`, `generator` or `image_model` fields: the model is not a plan choice.
Each finished job records `provenance` (model, route, check); `run` and `collect` report it as
`generated_with`. Re-check prices before quoting them to a user.

## Choosing

`doctor` lists the routes and their state and recommends one. Its `ask_user` is set when the choice is the
user's: a free plan route (Antigravity) against a paid API, a route whose model the scripts cannot see
(the user must confirm it generates with Nano Banana 3 before anything is made), or no route at all. With no
route, hand over `prompts.md` and ask the user to run it in AI Studio with `gemini-nano-banana-3` selected.
Never substitute another image model, including the agent's own.

## gemini

- `POST https://generativelanguage.googleapis.com/v1beta/interactions`, header `x-goog-api-key`,
  `Api-Revision: 2026-05-20`; `scripts/wps/providers/gemini.py`, urllib only.
- `response_format`: `type: "image"`, `mime_type: "image/png"`, `aspect_ratio` (14 values, `util.ASPECT_RATIOS`),
  `image_size` `1K|2K|4K|8K`, `background` `auto|opaque|transparent` (native alpha; PNG only).
- Reference images are `{"type": "image", "mime_type", "data"}` parts before the text.
- `generation_config.thinking_level: "high"` for every job: crisper edges and better registration.
- Layer decomposition has no parameter: the prompt asks for it and the response holds several `image`
  blocks in `model_output` steps, back to front, layer 0 the opaque inpainted plate. `background:
  "transparent"` would strip the plate too, so decompositions leave it unset. Thought images are skipped.
- Depth maps are prompt-driven too (grey, white = near); the `openrouter` run confirmed they come back
  aligned. Google documents no depth parameter.
- Long calls: decomposition and 4K/8K can take minutes; timeout 900 s, 5xx and network errors retry twice,
  HTTP 429 waits once and then stops the run (the remaining jobs are reported).

## openrouter

`POST https://openrouter.ai/api/v1/chat/completions`, `model: "google/gemini-nano-banana-3"`, no `models`
fallback list, `modalities: ["image","text"]`, `image_config: {image_size, aspect_ratio, background,
output_format}`, references as `image_url` data URLs, `reasoning.effort: "high"`. Images come back in
`choices[0].message.images[].image_url.url`; result URLs are fetched only from OpenRouter's storage hosts.
OpenRouter routes to many models, so every response must name Nano Banana 3 or it is rejected and nothing is
written. `usage.cost` is stored per job as `cost_usd`. A 2K scene (source, five layers, depth map) cost
$0.44-0.73 in real runs (the higher figure when the one-call decomposition fell back to per-layer calls).
OpenRouter refuses a request (HTTP 402) when the balance does not cover its worst-case cost together with
the requests in flight: run one task at a time, and top up before a scene's decomposition.

## vertex

`https://aiplatform.googleapis.com/v1/projects/{project}/locations/global/publishers/google/models/gemini-nano-banana-3:generateContent`.
`generationConfig.imageConfig`: `imageSize`, `aspectRatio`, `background: TRANSPARENT|OPAQUE|AUTO`,
`imageOutputOptions.mimeType`. Layers may come back as `fileData.fileUri` (GCS), read with `gcloud storage cat`.

## antigravity-host

The agent runs inside Antigravity (`ANTIGRAVITY_AGENT` is set). Before generating, the user confirms that
Antigravity's image generator is Nano Banana 3 (`doctor` asks). For each pending job in `jobs.json` (scenes:
the `per-layer` jobs), ask the generator with the job's `prompt` verbatim, its `refs` attached and its
`aspect_ratio`; at most 3 calls at a time; save each result to the job's `outputs` path. Then
`collect --route antigravity-host`. On a quota or capacity error, stop and report what remains.
Install the skill in `~/.gemini/config/skills/` or the workspace's `.agents/skills/`.

## agy (experimental)

`agy -p "<request>" --output-format json --print-timeout 900` in the task folder; the request names Nano
Banana 3, tells `agy` to answer `NANO_BANANA_3_UNAVAILABLE` instead of using another model, and to copy the
file into `_agy_out/<job>/`. Results are about 1K; the image subagent may soften pixel-lock wording;
headless `agy -p` has hung without a TTY on some versions (`run` times out cleanly). `agy` is a full agent
without a sandbox switch, so `run --provider agy` needs `--allow-agent-cli`, passed only after the user
agreed to the route and confirmed the model. The skill never adds `--dangerously-skip-permissions`.

## manual

`prompts.md` lists every job: what to attach, aspect ratio, size, background and where to save the result.
AI Studio lets the user pick `gemini-nano-banana-3` explicitly; use the Gemini app only if it shows that
Nano Banana 3 answers. Either scene route works: the one-call decomposition prompt, or one prompt per
layer. `collect --route manual` validates whatever lands in the task folder.

## What the pipeline does with any result

- Normalises to PNG RGBA at the source canvas size (premultiplied resize).
- Native alpha is expected for every transparent layer. If a result comes back opaque on a flat
  background, it is keyed out as a **recovery** (recorded in the job's notes and in `verify` warnings) so
  the run can continue; look at its edges. Prompts never ask for a chroma-key colour. A painted checkerboard
  is rejected.
- A one-call decomposition that returns the wrong number of layers falls back to one call per layer through
  the same route, with the same source image and constraints.

## Security model

- Keys are read from the environment only, sent in request headers, and never printed, logged or written.
- Paths from `plan.json` and `jobs.json` (ids, refs, outputs) must stay inside the task folder; ids are
  restricted to `[A-Za-z0-9_-]`; reference files are size-capped and must not be symlinks.
- Responses: base64 is decoded strictly, responses and downloads are size-capped, images over 100 megapixels
  are refused before decoding, result URLs are fetched only from allow-listed https hosts without redirects.
- Subprocesses get argument lists, never a shell; Windows `.cmd`/`.bat` shims refuse cmd metacharacters.
- `export` deletes only files its own previous `scene.json` listed; `preview` mirrors only listed files.
- Residual risk, accepted: someone who can already write into the task folder can swap a reference file for
  a symlink between the check and the read. That attacker controls the task anyway.

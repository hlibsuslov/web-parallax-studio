# plan.json

Written by the agent into the task folder; `wps.py plan` validates it and turns it into `jobs.json` and
`prompts.md`. Paths are relative to the task folder. There is no model field: every image comes from Nano
Banana 3, and a plan naming `model`, `provider`, `generator` or `image_model` is refused.

## Common fields

| Field | Type | Notes |
|---|---|---|
| `kind` | `scene` \| `elements` \| `depth-photo` | see below |
| `name` | kebab-case | export folder name; match `init --name` |
| `aspect_ratio` | `16:9`, `21:9`, `4:3`, `1:1`, `9:16`, ... | match the slot on the page; a source image's own ratio always wins |
| `image_size` | `1K` \| `2K` \| `4K` \| `8K` | 4K full-bleed hero, 2K sections and cards |
| `style` | object | see below; omit for a user image that already carries the style |
| `focus_z` | number | the plane that stays still; default the middle layer. Put it on the subject |
| `safe_area` | `[x, y, w, h]` fractions | where the subject (and copy space) lives; cover-fit crops keep it in view |

`style`: `brief` (one paragraph), `palette` (hex list), `palette_ref` (`refs/palette.png`), `refs`
(style images in `refs/`, up to 13), `avoid` (list).

## scene

A composition of real depth planes: from the user's image (`source`) or from a `brief` (the image is generated
first, then decomposed).

```json
{
  "kind": "scene", "name": "home-hero", "aspect_ratio": "21:9", "image_size": "4K", "depth": true,
  "source": "original_clean.png",
  "brief": "only when there is no source image: what the scene shows, far to near",
  "copy_space": "on the left third",
  "safe_area": [0.45, 0.1, 0.5, 0.8],
  "style": {"brief": "...", "palette": ["#0f766e", "#fafaf7"], "palette_ref": "refs/palette.png", "refs": ["refs/style_0.png"]},
  "layers": [
    {"id": "L1", "name": "sky", "role": "plate", "z": 2400, "describe": "the dawn sky and distant sea",
     "remove": ["the lighthouse", "the gulls", "the rocks"], "inpaint": "continuous sky and calm sea to the horizon"},
    {"id": "L2", "name": "lighthouse", "z": 1500, "describe": "the lighthouse on its cliff, including the cliff base down to the waterline"},
    {"id": "L3", "name": "gulls", "z": 1100, "describe": "the three gulls", "motion": {"float": 0.012, "drift": 0.006, "period": 7}},
    {"id": "L4", "name": "rocks", "z": 640, "describe": "the dark foreground rocks and grass at the bottom edge"}
  ]
}
```

- `layers[0]` is the opaque plate (`role: "plate"`); 1-6 transparent layers follow, far to near, `z` strictly
  decreasing. Use as many as the image has real planes: three to five is typical, a simple composition may
  need only one or two. Bands: far 2200-2600, mid 1200-1600, subject 800-1100, near frame 520-700.
- `describe` names exactly what the layer holds; the per-layer prompts use the other layers' descriptions as
  the removal list, so keep them concrete and non-overlapping. Name hidden extents the layer must complete.
- `depth: true` adds a depth map. Export needs it for `hybrid` (connected ground with free elements) and to
  judge structure from depth continuity; leave it on for scenes.
- `motion` (optional, living elements only: birds, lanterns, leaves): `float` and `drift` are fractions of
  the scene height/width (at most 0.03; 0.004-0.015 reads well), `rotate` degrees (at most 8), `period`
  seconds (at least 2). It stops 5 s after the last interaction.
- `blur` (px, 0-6, optional): a soft near or far plane reads as depth of field.
- `detached` (optional): `true` keeps a layer a separate card, `false` folds it into the depth-map surface.
  Export decides by itself from contact, ground contact and depth continuity; override only when its `why`
  is wrong.

## elements

Separate objects arranged on depth planes of one composition (floating props around a headline, a product
with things in front of and behind it, a layered feature card). Every element is one plane: it needs `z`
and `place`. Loose icons or stickers without a place in a composition are outside this skill.

```json
{
  "kind": "elements", "name": "pricing-depth", "canvas_ratio": 2.14, "image_size": "2K", "focus_z": 1000,
  "style": {"brief": "soft clay 3D, rounded, matte, pastel brand palette", "palette": ["#7c3aed", "#f5f3ff"]},
  "light": "soft key light from the upper left",
  "elements": [
    {"id": "coin", "describe": "a chunky gold coin with an embossed star", "z": 700,
     "place": {"x": 0.08, "y": 0.58, "w": 0.12}, "motion": {"float": 0.012, "rotate": 3, "period": 6}},
    {"id": "badge", "describe": "a flat two-colour star badge", "z": 1600, "place": {"x": 0.8, "y": 0.1, "w": 0.08},
     "vector": "auto"}
  ]
}
```

- `place`: `x`, `y` top-left and `w` width as fractions of the scene box; height follows the cut-out.
- `canvas_ratio`: width/height of the overlay area on the page. Match the real slot (a 1200x560 band is
  2.14), or give the scene `fit="cover"`; otherwise elements near the edges are cropped.
- `vector`: `auto` (trace when flat and faithful), `svg` (always), `raster`.
- `aspect_ratio` and `image_size` per element override the plan's.

## depth-photo

A photograph or continuous image that must stay untouched, with a subtle depth shift. From the user's image,
or from a `brief` (the image is generated first, then its depth map).

```json
{"kind": "depth-photo", "name": "team-photo", "source": "original_clean.png", "aspect_ratio": "3:2", "image_size": "2K"}
```

Only the depth map is generated for a source image; the image itself is never repainted.

## Migrating from turntable

`kind: "turntable"` and `mode: "frames"` were removed: an object that turns towards the cursor is a
different effect from layered depth. `plan`, `verify` and `export` refuse such plans with this pointer, and
the runtime shows the poster (or the slotted fallback) for an old `frames` scene.json.

Keep the object at one stable view and let the space around it move:

- **Product or mascot in a scene:** a `scene` whose subject layer holds the object (from a product photo
  with `source`, or a brief), with `focus_z` on that layer and planes in front of and behind it.
- **Product among floating props:** an `elements` plan with the object at `focus_z` and props at larger and
  smaller `z`.

An old `views.subject` becomes the subject layer's `describe` or the element's `describe`; the
best existing view (usually the front one, `views/v<centre>.png`) can be reused as the element file.

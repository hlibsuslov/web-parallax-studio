# plan.json

Written by the agent into the task folder; `wps.py plan` validates it and turns it into `jobs.json` and
`prompts.md`. Paths are relative to the task folder.

## Common fields

| Field | Type | Notes |
|---|---|---|
| `kind` | `scene` \| `elements` \| `turntable` \| `depth-photo` | |
| `name` | kebab-case | export folder name; match `init --name` |
| `aspect_ratio` | `16:9`, `21:9`, `4:3`, `1:1`, `9:16`, ... | match the slot on the page; for a source image use `task_meta.json` |
| `image_size` | `1K` \| `2K` \| `4K` \| `8K` | 4K full-bleed hero, 2K sections and elements |
| `style` | object | see below; omit for a user image that already carries the style |
| `focus_z` | number | plane that stays still; default the middle layer |

`style`: `brief` (one paragraph), `palette` (hex list), `palette_ref` (`refs/palette.png`), `refs`
(style images in `refs/`, up to 13), `avoid` (list).

## scene

```json
{
  "kind": "scene", "name": "home-hero", "aspect_ratio": "21:9", "image_size": "4K", "depth": true,
  "source": "original_clean.png",
  "brief": "only when there is no source image: what the scene shows",
  "copy_space": "on the left third",
  "style": {"brief": "...", "palette": ["#0f766e", "#fafaf7"], "palette_ref": "refs/palette.png", "refs": ["refs/style_0.png"]},
  "layers": [
    {"id": "L1", "name": "sky", "role": "plate", "z": 2400, "describe": "the dawn sky and distant sea",
     "remove": ["the lighthouse", "the gulls", "the rocks"], "inpaint": "continuous sky and calm sea to the horizon"},
    {"id": "L2", "name": "lighthouse", "z": 1500, "describe": "the lighthouse on its cliff"},
    {"id": "L3", "name": "gulls", "z": 1100, "describe": "the three gulls", "motion": {"float": 0.012, "drift": 0.006, "period": 7}},
    {"id": "L4", "name": "rocks", "z": 640, "describe": "the dark foreground rocks and grass at the bottom edge"}
  ]
}
```

- `layers[0]` is the opaque plate (`role: "plate"`); 1-6 transparent layers follow, far to near, `z`
  strictly decreasing. Bands: far 2200-2600, mid 1200-1600, hero 800-1000, near frame 540-700.
- `describe` names exactly what the layer holds; the per-layer prompts use the other layers'
  descriptions as the removal list, so keep them concrete and non-overlapping.
- `motion` (runtime, optional): `float` and `drift` are fractions of the scene height/width, `rotate`
  degrees, `period` seconds. Use it on living elements only (birds, lanterns, leaves): 0.004-0.015.
- `blur` (px, optional): a soft far plane reads as depth of field. 1-3.
- `detached` (optional): `true` forces a layer to stay a separate card, `false` folds it into the
  depth-map surface. Export decides by itself from contact with other layers and the bottom edge.
- Without `source`, a `brief` makes the scene image first, then decomposes it.

## elements

```json
{
  "kind": "elements", "name": "hero-props", "canvas_ratio": 1.7778, "image_size": "2K",
  "style": {"brief": "soft clay 3D, rounded, matte, pastel brand palette", "palette": ["#7c3aed", "#f5f3ff"]},
  "light": "soft key light from the upper left",
  "elements": [
    {"id": "coin", "describe": "a chunky gold coin with an embossed star", "z": 900,
     "place": {"x": 0.72, "y": 0.18, "w": 0.12}, "motion": {"float": 0.015, "rotate": 4, "period": 6}},
    {"id": "badge", "describe": "a flat two-colour badge icon", "vector": "svg"}
  ]
}
```

- `place` (fractions of the scene box, top-left anchored) makes the element a layer of an overlay scene;
  without it the element is a loose asset (icons, cards, buttons).
- `vector`: `auto` (trace when flat and faithful), `svg` (always trace), `raster`.
- `aspect_ratio` and `image_size` per element override the plan's.
- `canvas_ratio`: width/height of the overlay area on the page. Match the real slot (a 1200x560 band is
  2.14), or give the scene `fit="cover"`; otherwise placed elements near the edges are cropped.

## turntable

```json
{"kind": "turntable", "name": "mascot-turn", "image_size": "2K",
 "style": {"brief": "glossy vinyl toy, studio light"},
 "views": {"subject": "a round robot mascot with one antenna", "count": 7, "yaw_range": [-35, 35]}}
```

The view nearest 0 is generated first; every other view references it so identity holds.

## depth-photo

```json
{"kind": "depth-photo", "name": "team-photo", "source": "original_clean.png", "aspect_ratio": "3:2", "image_size": "2K"}
```

Only the depth map is generated; the photo itself is never repainted.

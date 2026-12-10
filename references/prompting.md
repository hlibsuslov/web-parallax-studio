# Depth planning and prompting

The scripts add the fixed prompt text (pixel lock, true alpha, completion of hidden parts, no text).
This file is about what the agent decides: the planes, their content, and the style.

## Pick the scenario before the layers

| Scene | What it is made of | Renderer | Example |
|---|---|---|---|
| Things in air | separate objects with sky or empty space between them | `layers` | clouds and balloons, floating product props, a mascot in front of a backdrop |
| Continuous ground with free elements | one surface receding into depth, plus birds, clouds, lanterns | `hybrid` | landscape hero, lighthouse on a cliff, a street with flying leaves |
| One continuous surface | everything touches everything | `depth` | interiors, portraits, macro photos, aerial views |
| A single object | one subject, turning | `frames` (turntable) | product, mascot, device |

Plan the layers for the renderer you expect. For `hybrid`, the free elements need their own layers; the
connected parts may share layers, since they are merged into one surface again. For `layers`, every plane
needs generous completion behind its neighbours. Do not force a connected scene into `layers` for the sake
of CSS-only rendering: the seams show as soon as the pointer moves.

## Reading a scene into planes

1. List the physical depth planes the image actually has: far sky/horizon, distant structures, midground
   environment, hero subject, near framing (foliage, railing, rocks). 3-6 transparent layers; never split
   one flat surface to pad the count, never merge two elements at clearly different distances.
2. Give independent living elements (birds, lanterns, fireflies, floating props) their own layer: they get
   `motion` and bring the scene alive with zero morphing.
3. The plate removes everything that sits on a later layer, plus watermarks and logos, and names the
   texture that fills the gap ("continuous rippling turquoise water to the bottom edge").
4. Reflections and shadows travel with their caster: remove a character's puddle reflection from the
   plate and replace it with ambient ripples, or the reflection slides against the feet.
5. Painted rain or snow freezes in mid-air once layers move: remove it and add motion in CSS instead.
6. Cut-out notches: if a framing element has a notch carved around the hero, place that element behind the
   hero in the plan so movement never exposes the notch.

## Layer order and z

Larger `z` = farther = moves less. Typical: plate 2400, distant 1600, mid 1200, hero 900, near 620. The
runtime moves each plane by `(focusZ / z - 1) * strength`: planes behind the focus drift against the
pointer, planes in front follow it. Put the focus on the hero so it stays steady and readable.

## Style that matches the site

Write `style.brief` as the medium and rendering (flat vector, soft clay 3D, watercolour, photographic,
isometric), lighting (direction, softness), mood, and texture. Hand the model exact palette hexes and the
swatch image; models follow an attached swatch far better than colour names. State what the brand avoids
(neon gradients, glossy plastic, lens flares). Generate a scene and its elements in one plan or with the
same style block, so they belong together.

## Elements

- One object per image, centred, whole, with margin; shading baked in, no ground shadow (CSS can add a
  `drop-shadow` that follows the movement).
- Consistent light direction across a set; say it in `light`.
- Icons meant for SVG: ask for flat colour fields, no gradients, no texture, 2-6 colours.
- Objects meant to float near text: medium contrast, so they decorate rather than compete.

## Turntable

Describe identity hard: shape, materials, colours, distinguishing marks. Keep yaw within +-40 degrees for
reliable identity; beyond that the model invents the hidden side. 5 views read as stepped, 7-9 as smooth.

## Completing hidden parts

The model completes hidden parts well for large objects, less so where a near layer overlaps a far one
at the bottom of the frame: the far layer may end where the near one began, and at full strength a thin strip
of the plate shows between them. In `describe`, name the hidden extent ("the cliff including its base down to
the waterline behind the foreground grass"), or keep `strength` at 0.03 or below for that scene.

## Refusals and drift

If the model refuses or keeps missing an element, simplify the description, not the invariants. If a layer
drifts after `stabilize`, regenerate only that layer with the per-layer prompt; a full re-decomposition
changes the other layers too.

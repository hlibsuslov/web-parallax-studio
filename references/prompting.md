# Depth planning and prompting

The scripts add the fixed prompt text (pixel lock, true alpha, completion of hidden parts, shadows with
their casters, thin parts whole, no text). This file is about what the agent decides: whether depth helps at
all, which planes the image has, and the style.

## Does this need depth?

Layered depth earns its place where the eye lingers and the composition has real distance in it: a hero, a
product moment, a section that tells a story while scrolling, one illustration in an article. Prefer a static
image when:

- the picture is flat by nature (a diagram, a pattern, a single object on a plain ground, a screenshot);
- it sits in a dense grid or list where many moving tiles would compete;
- the copy over it must stay perfectly still to be read (long text, forms);
- the page already has strong motion nearby, or performance is tight (low-end mobile, many scenes in view).

One interactive scene per viewport; the rest can be posters.

## Pick the scenario before the layers

Look at the image (or picture the brief) and name its structure first:

| Structure | What it is made of | Renderer | Examples |
|---|---|---|---|
| Things in air | separate objects with sky or empty space between them | `layers` | floating islands, clouds and balloons, props around a headline, a product with floating objects |
| Continuous ground with free elements | one surface receding into depth, plus birds, lanterns, a hanging branch | `hybrid` | landscape hero, valley with lanterns, a street with leaves, an interior with a lamp in front |
| One continuous surface | everything touches everything | `depth` | photographs, interiors, portraits, aerial views |

Plan the layers for that renderer. For `hybrid`, the free elements need their own layers; the connected parts
may share layers, since they merge into one surface again. For `layers`, every plane needs generous
completion behind its neighbours. Do not force a connected scene into `layers` for the sake of CSS-only
rendering: the seams show as soon as the pointer moves (export measures them and warns).

## Reading a scene into planes

1. List the physical depth planes the image actually has: far sky or horizon, distant structures, midground,
   subject, near framing (foliage, railing, rocks, clouds). Never split one flat surface to pad the count,
   and never merge two elements at clearly different distances. Fewer, cleaner planes beat many thin ones.
2. Give independent living elements (birds, lanterns, balloons, floating props) their own layer: they get
   `motion` and bring the scene alive without morphing anything.
3. The plate removes everything that sits on a later layer, plus watermarks and logos, and names the texture
   that fills the gap ("continuous rippling turquoise water to the bottom edge").
4. Shadows and reflections travel with their caster. A contact shadow belongs to the object's layer; a
   reflection in a puddle is removed from the plate and replaced by ambient ripples, or it slides against
   the feet.
5. Thin parts (hair, antennas, branches, railings, grass) get their own layer only with the object they
   belong to; say "including the antenna" in `describe` when it matters.
6. A foreground element cut by the frame edge stays cut; the runtime enlarges edge-touching planes so the
   edge never shows.
7. Painted rain or snow freezes in mid-air once layers move: remove it.
8. Notches: if a framing element was carved around the subject, put that element behind the subject in the
   plan so movement never exposes the notch.
9. A surface that runs both behind and in front of the subject (a jungle canopy around a temple, a crowd
   around a speaker, terrain around a building) is split at the subject: one layer behind it, one in front.
   In one layer behind the subject, the subject's completed base covers what stood in front of it.
10. Name hidden extents the far layer must complete: "the cliff including its base down to the waterline
   behind the foreground grass". Seams open exactly where this was missing.

## Layer order, z and the focal plane

Larger `z` = farther = moves less. Typical: plate 2400, distant 1700, mid 1200, subject 1000, near 600. The
runtime moves each plane by `(focusZ / z - 1) * strength`: planes behind the focus drift against the pointer,
planes in front follow it. Put `focus_z` on the subject (the product, the building, the character): it holds
still and keeps its exact look and viewing angle while the space moves around it.

## Briefs that decompose well

When generating the source from a brief, describe it far to near with clear separation: "Far away: ... In
the middle: ... Close to the camera: ...". Ask for air between things that should float, for a clear subject,
for near framing that only touches the edges, and for nothing important cut by the frame. Avoid scenes that
are one flat wall of detail.

## Style that matches the site

Write `style.brief` as medium and rendering (cut-paper diorama, flat vector, soft clay 3D, watercolour,
photographic), lighting (direction, softness), mood and texture. Hand the model exact palette hexes and the
swatch image; models follow an attached swatch far better than colour names. State what the brand avoids.
Generate a scene and its elements with the same style block so they belong together.

## Elements

- One object per image, centred, whole, with margin; shading baked in, no ground shadow (CSS can add a
  `drop-shadow`).
- Consistent light direction across a set; say it in `light`.
- Elements meant for SVG: flat colour fields, no gradients, no texture, 2-6 colours.
- Objects near text: medium contrast, so they decorate rather than compete.

## Refusals, drift and recoveries

If the model refuses or keeps missing an element, simplify the description, not the invariants. `verify`
tells tonal drift (edges aligned, the model cleared haze or relit the object; `stabilize` re-colours it)
from misalignment (edges off; regenerate). If a layer stays misaligned after `stabilize`, regenerate only
that layer with the per-layer prompt; a full re-decomposition changes the other layers too. Give living
elements `motion`: it also keeps them separate planes, because depth maps read small flying things as the
background behind them. A layer that came back opaque and was keyed out is a recovery: look at its
edges, and regenerate it if a halo or a missing thin part shows.

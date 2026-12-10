"""How a scene's layers relate, and which renderer suits it.

Layered parallax treats every layer as a flat card at one depth. That holds for things separated by air
(birds, clouds, floating props, a product in front of a backdrop). It breaks for one continuous surface cut
into pieces (a cliff running into foreground grass, a floor, a room): the pieces slide apart and the plate
shows through the seams. Those parts belong to a depth map; only detached things stay separate cards.
"""

from __future__ import annotations

import numpy as np

from . import imaging

CONTACT_ATTACHED = 0.05   # share of a layer's outline touching another layer
BOTTOM_ATTACHED = 0.15    # share of the frame's bottom edge a layer covers (it is ground)
# Depth jumps (0..1) across borders in the flat image, measured on real Nano Banana 3 scenes (lighthouse,
# sky islands, lantern valley, studio product): connected pairs 0.08-0.11, free objects 0.22-0.67.
CONNECTED_STEP = 0.15     # at most this to another layer: one surface
DETACH_STEP = 0.25        # at least this to the plate, with no other neighbour: floating
MIN_BORDER_PX = 24        # shorter shared borders are too small to judge


def outline(mask: np.ndarray) -> np.ndarray:
    return mask & imaging.dilate(~mask, 1)


def _depth_steps(visible: list[np.ndarray], i: int, depth: np.ndarray, ring: int) -> dict[int, float]:
    """Depth jump between layer i's visible surface and each neighbour's (plate = 0) along the border they
    share in the flat image. Soft edges leave a band of half-transparent pixels between visible regions,
    so the border is looked for within half a ring."""
    steps = {}
    gap = ring // 2 + 1
    for j in range(len(visible)):
        if j == i:
            continue
        border = visible[i] & imaging.dilate(visible[j], gap)
        if border.sum() < MIN_BORDER_PX:
            continue
        band = imaging.dilate(border, ring)
        here, there = visible[i] & band, visible[j] & band
        if here.sum() >= MIN_BORDER_PX and there.sum() >= MIN_BORDER_PX:
            steps[j] = abs(float(np.median(depth[here])) - float(np.median(depth[there])))
    return steps


def classify(layers: list[np.ndarray], plan_layers: list[dict], depth: np.ndarray | None = None) -> list[dict]:
    """Per transparent layer: attached (part of one connected surface) or detached (separated by air).

    With a depth map: a layer that borders another transparent layer is attached when the depth runs on
    across that border (a cliff into its foreground grass) and detached when every such border jumps (a bird
    before the cliff, clouds before the islands). A layer bordering only the plate falls back to outlines,
    unless the jump to the plate is clear; the plate alone never attaches anything, because models read small
    flying things as background. Without a depth map: outline contact with another layer, or covering the
    bottom edge (ground). `detached` in the plan overrides the measurement; a layer with idle `motion` is
    detached unless the plan says otherwise."""
    from .verify import topmost_regions

    h, w = layers[0].shape[:2]
    reach = max(2, round(w * 0.006))
    solids = [lay[..., 3] > 0.5 for lay in layers]
    visible = topmost_regions(layers) if depth is not None else None
    out = []
    for i in range(1, len(layers)):
        meta = plan_layers[i]
        edge = outline(solids[i])
        others = np.zeros_like(solids[i])
        for j in range(1, len(layers)):
            if j != i:
                others |= solids[j]
        contact = float((edge & imaging.dilate(others, reach)).sum() / max(edge.sum(), 1))
        ground = float(solids[i][-2:].any(axis=0).mean())
        attached, basis, step = contact >= CONTACT_ATTACHED or ground >= BOTTOM_ATTACHED, "outline", None
        if visible is not None:
            steps = _depth_steps(visible, i, depth, reach)
            to_layers = [v for j, v in steps.items() if j > 0]
            if to_layers:
                step = min(to_layers)
                attached, basis = step <= CONNECTED_STEP, "depth"
            elif attached and steps.get(0, 0.0) >= DETACH_STEP:
                step = steps[0]
                attached, basis = False, "depth"
        if "detached" in meta:
            attached, basis = not meta["detached"], "plan"
        elif meta.get("motion"):
            # Idle motion is planned for living, free things (birds, lanterns); depth maps read small flying
            # things as the background behind them, so the plan's intent wins.
            attached, basis = False, "plan-motion"
        out.append({"id": meta["id"], "contact": round(contact, 3), "ground": round(ground, 3),
                    "depth_step": None if step is None else round(step, 3), "attached": bool(attached),
                    "basis": basis, "override": "detached" in meta})
    return out


def _shift(mask: np.ndarray, dx: int, dy: int) -> np.ndarray:
    out = np.zeros_like(mask)
    h, w = mask.shape
    ys, yd = (slice(0, h - dy), slice(dy, h)) if dy >= 0 else (slice(-dy, h), slice(0, h + dy))
    xs, xd = (slice(0, w - dx), slice(dx, w)) if dx >= 0 else (slice(-dx, w), slice(0, w + dx))
    out[yd, xd] = mask[ys, xs]
    return out


def seam_check(filled: list[np.ndarray], layers: list[np.ndarray], zs: list[float], focus_z: float,
               roles: list[dict], strength: float = 0.03) -> dict:
    """Layers mode only: move every plane as the runtime does at the four extreme pointer positions and
    measure how much of the inside of the connected surface opens up (the plate showing through between
    two attached layers). Edges of the surface against the sky legitimately reveal what is behind them,
    so only pixels deeper inside the surface, and inside the frame, than the largest shift count."""
    h, w = layers[0].shape[:2]
    attached = [i for i, r in enumerate(roles, start=1) if r["attached"]]
    if len(attached) < 2:
        return {"strength": strength, "seam_pct": 0.0, "note": "fewer than two attached layers: nothing to tear"}
    shifts = {i: ((focus_z / zs[i] - 1) * strength * w, 0.7 * (focus_z / zs[i] - 1) * strength * h) for i in attached}
    reach = int(np.ceil(max(max(abs(dx), abs(dy)) for dx, dy in shifts.values()))) + 2
    surface = np.zeros((h, w), bool)
    for i in attached:
        surface |= layers[i][..., 3] > 0.5
    # Close hairline cracks along soft borders (grass, foliage): they would hide exactly the seam zone.
    crack = max(2, round(w * 0.003))
    surface = ~imaging.dilate(~imaging.dilate(surface, crack), crack)
    inside = ~imaging.dilate(~surface, reach)
    # The frame edges are the runtime's job (it scales edge-touching planes to cover the shift).
    inside[:reach], inside[-reach:], inside[:, :reach], inside[:, -reach:] = False, False, False, False
    if inside.sum() < 100:
        return {"strength": strength, "seam_pct": 0.0, "note": "connected surface too thin to measure"}
    def covered(sx: int, sy: int) -> np.ndarray:
        out = np.zeros((h, w), bool)
        for i in attached:
            dx, dy = shifts[i]
            out |= _shift(filled[i][..., 3] > 0.5, round(sx * dx), round(sy * dy))
        return out

    at_rest = inside & covered(0, 0)
    worst = max(float((at_rest & ~covered(sx, sy)).sum() / at_rest.sum())
                for sx, sy in ((1, 1), (1, -1), (-1, 1), (-1, -1)))
    return {"strength": strength, "seam_pct": round(worst * 100, 3), "max_shift_px": reach - 2}


def recommend_mode(roles: list[dict], has_model_depth: bool) -> tuple[str, str]:
    attached = [r["id"] for r in roles if r["attached"]]
    if not attached:
        return "layers", "every layer is separated by air: flat cards are exact"
    if has_model_depth:
        if len(attached) == len(roles):
            return "depth", "the whole scene is one connected surface: the depth map renders it continuously"
        return "hybrid", (f"{', '.join(attached)} form one connected surface (depth map); "
                          "the detached layers float above it as cards")
    return "layers", (f"{', '.join(attached)} are connected but no model depth map exists: re-run with "
                      "`depth: true` for a hybrid scene; layers mode uses occlusion fill meanwhile")


def occlusion_fill(layers: list[np.ndarray], roles: list[dict] | None = None,
                   reach_frac: float = 0.05) -> list[np.ndarray]:
    """Extend each attached layer under the nearer layers that cover it, so a parallax shift reveals more of
    the same surface instead of a strip of the plate. The extension stays hidden at rest. Detached layers
    are left as they are: behind a floating island the plate's inpainted sky is right, and a smeared
    extension of the island would show as a dark patch as soon as the cloud in front moves."""
    h, w = layers[0].shape[:2]
    reach = max(2, round(w * reach_frac))
    out = [layers[0]]
    for i in range(1, len(layers)):
        if roles is not None and not roles[i - 1]["attached"]:
            out.append(layers[i])
            continue
        lay = layers[i].copy()
        solid = lay[..., 3] > 0.5
        nearer = np.zeros_like(solid)
        for j in range(i + 1, len(layers)):
            nearer |= layers[j][..., 3] > 0.98
        band = imaging.dilate(solid, reach) & nearer & ~solid
        if band.any():
            grown = imaging.alpha_bleed(np.dstack([lay[..., :3], solid.astype(np.float32)]))
            lay[..., :3] = np.where(band[..., None], grown[..., :3], lay[..., :3])
            lay[..., 3] = np.where(band, 1.0, lay[..., 3])
        out.append(lay)
    return out


def nearness_for(detached: dict, layer: np.ndarray, depth: np.ndarray, pairs: list[tuple[float, float]]) -> float:
    """Depth-map nearness (0 far .. 1 near) for a detached card, so it moves with the surface behind it.
    Interpolated from the attached layers' (z, measured nearness); the model's own reading of a small
    element is unreliable (birds read as sky)."""
    if len(pairs) >= 2:
        zs = np.array([1.0 / z for z, _ in pairs])
        ds = np.array([d for _, d in pairs])
        order = np.argsort(zs)
        return float(np.clip(np.interp(1.0 / detached["z"], zs[order], ds[order]), 0, 1))
    mask = layer[..., 3] > 0.5
    return float(np.median(depth[mask])) if mask.any() else 0.5


def measured_pairs(layers: list[np.ndarray], zs: list[float], depth: np.ndarray, roles: list[dict]) -> list[tuple[float, float]]:
    """(z, median model nearness) for the plate's visible area and every attached layer's visible area."""
    from .verify import topmost_regions

    regions = topmost_regions(layers)
    attached = {r["id"] for r in roles if r["attached"]}
    pairs = []
    for i, region in enumerate(regions):
        if (i == 0 or roles[i - 1]["id"] in attached) and region.sum() > 100:
            pairs.append((zs[i], float(np.median(depth[region]))))
    return pairs

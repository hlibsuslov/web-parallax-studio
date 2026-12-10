"""How a scene's layers relate, and which renderer suits it.

Layered parallax treats every layer as a flat card at one depth. That holds for things separated by air
(birds, clouds, floating props, a product in front of a backdrop). It breaks for one continuous surface cut
into pieces (a cliff running into foreground grass, a floor, a room): the pieces slide apart and the plate
shows through the seams. Those parts belong to a depth map; only detached things stay separate cards.
"""

from __future__ import annotations

import numpy as np

from . import imaging

CONTACT_ATTACHED = 0.05  # share of a layer's outline touching another layer
BOTTOM_ATTACHED = 0.15   # share of the frame's bottom edge a layer covers (it is ground)


def outline(mask: np.ndarray) -> np.ndarray:
    return mask & imaging.dilate(~mask, 1)


def classify(layers: list[np.ndarray], plan_layers: list[dict]) -> list[dict]:
    """Per transparent layer: contact with other layers, ground contact, attached or detached."""
    h, w = layers[0].shape[:2]
    reach = max(2, round(w * 0.006))
    solids = [lay[..., 3] > 0.5 for lay in layers]
    out = []
    for i in range(1, len(layers)):
        meta = plan_layers[i]
        edge = outline(solids[i])
        others = np.zeros_like(solids[i])
        for j in range(1, len(layers)):
            if j != i:
                others |= solids[j]
        near_others = imaging.dilate(others, reach)
        contact = float((edge & near_others).sum() / max(edge.sum(), 1))
        ground = float(solids[i][-2:].any(axis=0).mean())
        attached = contact >= CONTACT_ATTACHED or ground >= BOTTOM_ATTACHED
        if "detached" in meta:
            attached = not meta["detached"]
        out.append({"id": meta["id"], "contact": round(contact, 3), "ground": round(ground, 3),
                    "attached": bool(attached), "override": "detached" in meta})
    return out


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


def occlusion_fill(layers: list[np.ndarray], reach_frac: float = 0.05) -> list[np.ndarray]:
    """Extend each layer under the nearer layers that cover it, so a parallax shift reveals more of the
    same layer instead of a strip of the plate. The extension stays hidden at rest."""
    h, w = layers[0].shape[:2]
    reach = max(2, round(w * reach_frac))
    out = [layers[0]]
    for i in range(1, len(layers)):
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

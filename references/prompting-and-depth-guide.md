# VFX Layering, Prompting & Pitfall Reference

## 1. What Makes a Great 2.5D Parallax Scene
1. **3–5 clear physical depth bands**: far horizon (`Z = 2200–2600`) → midground structure/water (`Z = 1200–1600`) → hero subject (`Z = 800–1000`) → extreme framing foreground (`Z = 540–680`, e.g., close flowers, balcony, railing, foliage).
2. **Independent living micro-elements**: fairies, seagulls, soot sprites, butterflies, lanterns, sky-fish. Isolating them onto their own RGBA layer creates magical life with zero AI morphing.
3. **Avoid "sliding foot/reflection" glitches**:
   - When a character stands next to a reflective puddle or casts a sharp ground reflection, instruct `L1`/`L2` to remove the character's reflection and replace it with clean ambient puddle light/ripples; keep horizontal `amp_x` modest (`20–32`) and rely more on `dolly_z`.
4. **Remove baked-in static rain/snow & watermarks**:
   - Static painted rain streaks look frozen in mid-air when the camera moves. Remove them across all layers in prompts, then enable `"fx": {"type": "rain", "count": 110}` in `scene_config.json`.
   - Always instruct `L1` to remove corner watermarks/logos cleanly during background inpainting.
5. **Painter's Order vs. Cutout Notches**:
   - Inspect `qa_layers_composite.png` carefully! If a framing element (e.g., hanging flowers in the top-left) has a cutout notch carved around the hero subject (e.g., an umbrella), place it **behind** the hero in `scene_config.json`'s `layers` array so camera parallax never exposes a hard notch.

## 2. Native RGBA Prompt Rules for Nano Banana 3 (`image-generator`)
- **NEVER include a green screen (`#00FF00`) or solid-color fallback!** When a prompt requests `100% true transparent alpha background (RGBA PNG, no solid fill, no white background, no black background, no checkerboard pattern)` with NO fallback color, Antigravity's built-in `gemini-nano-banana-3` saves a native 4-channel **RGBA `.png`** with soft semi-transparent hair/glow edges.
- **Pixel-Lock Invariants**: Every layer prompt MUST specify:
  - Exact `AspectRatio` matching `original_clean.png`.
  - `"Preserve the exact original framing, perspective, lighting, brushwork, and exact pixel coordinates—do not crop, zoom, pan, add borders, or shift any element."`
- **Inpainting Invariants (`L1`, `L2`, `L3`)**: Explicitly name EVERY removed object AND describe what continuous texture fills the hidden region behind it (e.g., `"seamlessly inpainting continuous rippling turquoise creek water all the way to the bottom edge"`).

## 3. 3D Depth Intensity Presets (`low` / `medium` / `high`, Default: `high`)

| Tier | Python 2.5D Renderer (`scene_config.json`) | CSS/HyperFrames 3D Poster (`DEPTH_PRESETS`) | Optical & Shadow Polish |
| :--- | :--- | :--- | :--- |
| **`low`（低）** | `amp_x: 24`, `amp_y: 8`, `dolly_z: 36`, `yaw_deg: -0.9`, `base_zoom: 1.10` | `L1: ±22px`, `L2: ±16px`, `sideRy: -16°`, `explodeZ: ±45px` | `L1 blur: 0.6px`, `shadowShift: ±10px` |
| **`medium`（中）** | `amp_x: 44`, `amp_y: 14`, `dolly_z: 68`, `yaw_deg: -1.55`, `base_zoom: 1.14` | `L1: ±38px`, `L2: ±26px`, `sideRy: -24°`, `explodeZ: ±76px` | `L1 blur: 1.0px`, `shadowShift: ±19px` |
| **`high`（高 · 默认）** | `amp_x: 68`, `amp_y: 22`, `dolly_z: 105`, `yaw_deg: -2.2`, `base_zoom: 1.22` | `L1: ±54px`, `L2: ±38px`, `sideRy: -32°`, `explodeZ: ±105px` + Reverse Dolly-Zoom (`L1: 1.28→1.20`, `L2: 1.14→1.26`) | `L1 blur: 1.5px`, `shadowShift: ±28px`, true 3D Z-plate explosion |

## 4. Standard `scene_config.json` Template

```json
{
  "width": 1080,
  "height": 1920,
  "fps": 60,
  "duration": 8.0,
  "focal_length": 1400.0,
  "base_zoom": 1.13,
  "vignette": 0.15,
  "output_name": "parallax_25d_60fps.mp4",
  "camera": {
    "amp_x": 44.0,
    "amp_y": 14.0,
    "dolly_z": 68.0,
    "yaw_deg": -1.55,
    "pitch_deg": 0.55
  },
  "fx": {
    "type": "embers",
    "count": 32,
    "seed": 42
  },
  "layers": [
    { "file": "L1.png", "z": 2400, "blur_sigma": 0.8 },
    { "file": "L2.png", "z": 1500, "motion": { "bob_y": 8.0, "bob_y_freq": 2.0, "alpha_pulse": 0.12 } },
    { "file": "L3.png", "z": 960,  "motion": { "bob_y": 5.0, "rot_deg": 0.7, "rot_pivot": [0.5, 0.7] } },
    { "file": "L4.png", "z": 620 }
  ]
}
```

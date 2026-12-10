# 2.5D parallax video (MP4), a secondary output

The upstream renderer (banana3-25d-parallax by @maobao_ai) turns a finished scene's own planes into a 60 fps
seamless loop with a true-perspective camera, for social posts or as a `<video>` fallback where scripts are
not allowed. It renders the same layers the web export uses; it never generates new imagery. Needs
`opencv-python` and `ffmpeg` on PATH.

`wps.py video --task <task_dir>` writes `<task_dir>/scene_config.json` from `plan.json` when it is missing
(medium camera, the scene's aspect ratio, no particles), then renders. Tune the file and run again; layers
resolve against `<task_dir>/layers/`:

```json
{
  "width": 1080, "height": 1920, "fps": 60, "duration": 8.0, "focal_length": 1400.0,
  "base_zoom": 1.22, "vignette": 0.15, "output_name": "parallax_25d_60fps.mp4",
  "camera": {"amp_x": 68.0, "amp_y": 22.0, "dolly_z": 105.0, "yaw_deg": -2.2, "pitch_deg": 0.75},
  "fx": {"type": "embers", "count": 32, "seed": 42},
  "layers": [
    {"file": "L1.png", "z": 2400, "blur_sigma": 1.5},
    {"file": "L2.png", "z": 1500, "motion": {"bob_y": 8.0, "bob_y_freq": 2.0, "alpha_pulse": 0.12}},
    {"file": "L3.png", "z": 960, "motion": {"bob_y": 5.0, "rot_deg": 0.7, "rot_pivot": [0.5, 0.7]}},
    {"file": "L4.png", "z": 620}
  ]
}
```

Depth presets: `low` (amp_x 24, amp_y 8, dolly_z 36, yaw -0.9, base_zoom 1.10, plate blur 0.6), `medium`
(44, 14, 68, -1.55, 1.14, 1.0), `high` (68, 22, 105, -2.2, 1.22, 1.5). Keep `base_zoom` high enough that
no black edge enters the frame. FX (`none` by default; use sparingly, they are not part of the scene): `embers`, `fairy_motes`, `stars`, `rain`.

```bash
python <SKILL>/scripts/wps.py video --task <task_dir>
```

Check `qa/qa_video_keyframes.png` (0, 25, 50, 75% of the loop) for edges and depth separation, then
deliver `output/<output_name>`.

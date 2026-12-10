import json
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

from helpers import fake_model_outputs, flat, scene_layers, write_plan

from wps import export, jobs, plan, preview, task, verify


class ScenePipeline(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        src = Path(self.tmp.name) / "art.png"
        flat(scene_layers()).save(src)
        meta = task.init_task(Path(self.tmp.name) / "tasks", src, "test-hero", "20261210_000000")
        self.task = Path(meta["task_dir"])
        write_plan(self.task)

    def tearDown(self):
        self.tmp.cleanup()

    def test_end_to_end(self):
        built = plan.build(self.task)
        ids = [j["id"] for j in built["jobs"]]
        self.assertEqual(ids[0], "decompose")
        self.assertIn("layer-L4", ids)
        self.assertTrue((self.task / "prompts.md").is_file())

        fake_model_outputs(self.task)
        col = jobs.collect(self.task, "manual")
        self.assertTrue(col["ok"], col)
        l3 = np.asarray(Image.open(self.task / "layers" / "L3.png"))
        self.assertEqual(l3.shape, (600, 960, 4))
        self.assertGreater((l3[..., 3] == 0).mean(), 0.3, "magenta background must be keyed out")
        self.assertEqual(Image.open(self.task / "layers" / "L4.png").size, (960, 600))

        before = verify.report(self.task)
        self.assertTrue(any("recovered layers/L3.png" in w for w in before["warnings"]),
                        "a keyed background is reported as a recovery, not passed silently")
        drift_before = before["layers"][0]["drift_mae"]
        self.assertTrue(Path(before["qa_sheet"]).is_file())
        verify.stabilize(self.task)
        after = verify.report(self.task)
        self.assertLess(after["layers"][0]["drift_mae"], drift_before)
        self.assertLess(after["recomposite_mae"], before["recomposite_mae"])

        res = export.export(self.task, None, "layers")
        scene = json.loads(Path(res["scene"]).read_text())
        self.assertEqual(scene["mode"], "layers")
        self.assertEqual(len(scene["layers"]), 4)
        self.assertEqual(scene["layers"][0]["box"], [0.0, 0.0, 1.0, 1.0])
        near = scene["layers"][3]
        self.assertGreater(near["box"][1], 0.5, "foreground is trimmed to its bounding box")
        self.assertEqual(near.get("motion"), None)
        self.assertEqual(scene["layers"][2]["motion"]["period"], 7)
        out = Path(res["out_dir"])
        for entry in scene["layers"]:
            for fmt in ("avif", "webp"):
                for s in entry["srcset"][fmt]:
                    self.assertTrue((out / s["url"]).is_file(), s)
        self.assertTrue(scene["poster"]["lqip"].startswith("data:image/webp;base64,"))
        depth = np.asarray(Image.open(out / "depth.png"))
        self.assertGreater(depth[-5].mean(), depth[5].mean(), "the foreground is nearer (whiter) than the sky")

        pv = preview.write(self.task)
        html = Path(pv["preview"]).read_text()
        self.assertIn('src="test-hero/scene.json"', html)
        self.assertTrue((Path(pv["preview"]).parent / "parallax-scene.js").is_file())

    def test_video_config_comes_from_the_scene_layers(self):
        from wps import video
        plan.build(self.task)
        with self.assertRaises(SystemExit):
            video.config_from_plan(self.task)  # no layers yet
        fake_model_outputs(self.task)
        jobs.collect(self.task, "manual")
        cfg = video.config_from_plan(self.task)
        self.assertEqual([l["file"] for l in cfg["layers"]], ["L1.png", "L2.png", "L3.png", "L4.png"])
        self.assertEqual([l["z"] for l in cfg["layers"]], [2400, 1600, 1000, 620])
        self.assertEqual((cfg["width"], cfg["height"]), (1920, 1200), "the source's aspect ratio")
        self.assertEqual(cfg["fx"], {"type": "none"}, "no added effects by default")

    def test_checkerboard_is_rejected(self):
        plan.build(self.task)
        fake_model_outputs(self.task)
        y, x = np.indices((600, 960))
        board = np.where((((x // 16) + (y // 16)) % 2)[..., None] == 0, 204, 255).astype(np.uint8)
        Image.fromarray(np.repeat(board, 3, axis=2)).save(self.task / "layers" / "L2.png")
        col = jobs.collect(self.task, "manual")
        l2 = next(j for j in col["jobs"] if j["id"] == "layer-L2")
        self.assertEqual(l2["status"], "failed")
        self.assertIn("checkerboard", l2["error"])


if __name__ == "__main__":
    unittest.main()

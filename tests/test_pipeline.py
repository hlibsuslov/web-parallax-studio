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

    def test_tonal_drift_is_recoloured_but_misalignment_is_not(self):
        import numpy as np
        from wps.util import load_rgba, save_rgba
        rng = np.random.default_rng(3)
        h, w = 240, 320
        plate = np.dstack([np.full((h, w, 3), 0.5, np.float32), np.ones((h, w), np.float32)])
        obj = np.zeros((h, w, 4), np.float32)
        obj[60:180, 80:240, :3] = rng.random((120, 160, 3)) * 0.6 + 0.2   # textured, so edges exist
        obj[60:180, 80:240, 3] = 1
        src = plate.copy(); src[obj[..., 3] > 0] = obj[obj[..., 3] > 0]
        t = self.task
        save_rgba(src, t / "original_clean.png")
        (t / "plan.json").write_text(json.dumps({"kind": "scene", "name": "s", "source": "original_clean.png", "layers": [
            {"id": "L1", "role": "plate", "z": 2000, "describe": "a"}, {"id": "L2", "z": 900, "describe": "b"}]}))
        save_rgba(plate, t / "layers" / "L1.png")
        hazeless = obj.copy(); hazeless[..., :3] = np.clip(obj[..., :3] * 0.7, 0, 1)  # same edges, darker
        save_rgba(hazeless, t / "layers" / "L2.png")
        self.assertIn("edges are aligned", " ".join(verify.report(t)["issues"]))
        res = verify.stabilize(t)
        self.assertIn("re-coloured", res["actions"][1])
        self.assertTrue(verify.report(t)["ok"])
        shifted = np.roll(obj, 9, axis=1)
        save_rgba(shifted, t / "layers" / "L2.png")
        (t / "layers" / "_raw" / "L2.png").unlink()
        self.assertIn("drifts from the original", " ".join(verify.report(t)["issues"]))
        self.assertIn("misaligned", verify.stabilize(t)["actions"][1])

    def test_video_config_comes_from_the_scene_layers(self):
        from wps import video
        from wps.util import UnsafeInput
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
        video.check_config(cfg, self.task)
        bad = [{"output_name": "../../authorized_keys.mp4"}, {"output_name": "C:/x/y.mp4"},
               {"layers": [{"file": str((self.task / "original_clean.png").resolve())}]},
               {"layers": [{"file": "../original_clean.png"}]}, {"width": 100000}, {"duration": 1e6},
               {"preset": "-i /etc/passwd"}, {"fx": {"count": 10 ** 7}}]
        for change in bad:
            with self.assertRaises((SystemExit, UnsafeInput), msg=str(change)):
                video.check_config({**cfg, **change}, self.task)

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

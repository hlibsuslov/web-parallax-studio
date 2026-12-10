import json
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

import helpers  # noqa: F401
from wps import export, jobs, plan, task, verify


def orb(size: int, scale: float = 1.0, color=(240, 120, 40)) -> Image.Image:
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    r = size * 0.3 * scale
    c = size / 2
    ImageDraw.Draw(im).ellipse([c - r, c - r, c + r, c + r], fill=(*color, 255))
    return im


class Kinds(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.task = Path(task.init_task(Path(self.tmp.name), None, "kit", "20261210_000001")["task_dir"])

    def tearDown(self):
        self.tmp.cleanup()

    def _plan(self, p: dict) -> None:
        (self.task / "plan.json").write_text(json.dumps(p))
        plan.build(self.task)

    def test_elements_with_placement_and_vector(self):
        self._plan({"kind": "elements", "name": "kit", "canvas_ratio": 16 / 9, "elements": [
            {"id": "sun", "describe": "a flat orange sun disc", "vector": "auto", "z": 1800,
             "place": {"x": 0.7, "y": 0.1, "w": 0.15}, "motion": {"float": 0.01}},
            {"id": "rock", "describe": "a mossy rock", "vector": "raster", "z": 700}]})
        orb(512).save(self.task / "elements" / "sun.png")
        noisy = (np.random.default_rng(0).random((400, 400, 4)) * 255).astype(np.uint8)
        noisy[..., 3] = 0
        noisy[100:300, 100:300, 3] = 255
        Image.fromarray(noisy, "RGBA").save(self.task / "elements" / "rock.png")
        self.assertTrue(jobs.collect(self.task, "manual")["ok"])
        self.assertTrue(verify.report(self.task)["ok"])
        res = export.export(self.task, None)
        scene = json.loads(Path(res["scene"]).read_text())
        self.assertTrue(scene["overlay"])
        self.assertEqual([l["id"] for l in scene["layers"]], ["sun"], "only placed elements become layers")
        sun = scene["layers"][0]
        self.assertEqual(sun["svg"], "sun.svg")
        self.assertAlmostEqual(sun["box"][3], 0.15 * 16 / 9, places=2)
        rock = next(a for a in scene["assets"] if a["id"] == "rock")
        self.assertNotIn("svg", rock)
        self.assertEqual((rock["width"], rock["height"]), (216, 216), "trimmed to content + padding")
        guide = Path(res["integration"]).read_text()
        self.assertIn("<FloatingElement depth=", guide)
        self.assertIn("/parallax/kit/scene.json", guide)
        self.assertIn("`rock` (216x216)", guide)

    def test_turntable_frames_are_normalised(self):
        self._plan({"kind": "turntable", "name": "mug", "views": {"subject": "a mug", "count": 3, "yaw_range": [-20, 20]}})
        for i, s in enumerate((0.8, 1.0, 1.2)):
            orb(400, s).save(self.task / "views" / f"v{i}.png")
        self.assertTrue(jobs.collect(self.task, "manual")["ok"])
        self.assertIn("scale", " ".join(verify.report(self.task)["issues"]))
        res = export.export(self.task, None)
        scene = json.loads(Path(res["scene"]).read_text())
        self.assertEqual(scene["mode"], "frames")
        self.assertEqual([f["yaw"] for f in scene["frames"]], [-20, 0, 20])
        out = Path(res["out_dir"])
        heights = []
        for f in scene["frames"]:
            a = np.asarray(Image.open(out / f["srcset"]["webp"][-1]["url"]).convert("RGBA"))[..., 3] > 128
            ys = np.where(a.any(axis=1))[0]
            heights.append(ys[-1] - ys[0])
        self.assertLessEqual(max(heights) - min(heights), 3)


if __name__ == "__main__":
    unittest.main()

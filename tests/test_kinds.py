import json
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

import helpers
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
            {"id": "rock", "describe": "a mossy rock", "vector": "raster", "z": 700,
             "place": {"x": 0.1, "y": 0.6, "w": 0.2}}]})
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
        self.assertEqual([l["id"] for l in scene["layers"]], ["sun", "rock"], "far to near")
        self.assertNotIn("assets", scene)
        sun, rock = scene["layers"]
        self.assertEqual(sun["svg"], "sun.svg")
        self.assertAlmostEqual(sun["box"][3], 0.15 * 16 / 9, places=2)
        self.assertNotIn("svg", rock)
        self.assertEqual((rock["width"], rock["height"]), (216, 216), "trimmed to content + padding")
        guide = Path(res["integration"]).read_text()
        self.assertIn("<FloatingElement depth=", guide)
        self.assertIn("/parallax/kit/scene.json", guide)

    def test_elements_are_planes_of_one_composition(self):
        loose = {"kind": "elements", "name": "kit", "elements": [{"id": "icon", "describe": "a flat badge", "z": 900}]}
        with self.assertRaisesRegex(plan.PlanError, "needs place"):
            plan.validate(loose, self.task)
        unplaced_depth = {"kind": "elements", "name": "kit", "elements": [
            {"id": "icon", "describe": "a flat badge", "place": {"x": 0.1, "y": 0.1, "w": 0.1}}]}
        with self.assertRaisesRegex(plan.PlanError, "z > 0"):
            plan.validate(unplaced_depth, self.task)


class Turntable(unittest.TestCase):
    """The removed turntable kind: every entry point explains the migration instead of failing obscurely."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.task = Path(task.init_task(Path(self.tmp.name), None, "mug", "20261210_000004")["task_dir"])
        (self.task / "plan.json").write_text(json.dumps(
            {"kind": "turntable", "name": "mug", "views": {"subject": "a mug", "count": 5}}))

    def tearDown(self):
        self.tmp.cleanup()

    def test_plan_export_and_verify_explain_the_migration(self):
        for step in (lambda: plan.build(self.task), lambda: verify.report(self.task),
                     lambda: export.export(self.task, None)):
            with self.assertRaisesRegex(plan.PlanError, "Migrating from turntable"):
                step()

    def test_cli_answers_with_json(self):
        import contextlib
        import importlib.util
        import io

        spec = importlib.util.spec_from_file_location("wps_cli", helpers.ROOT / "scripts" / "wps.py")
        cli = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cli)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cli.main(["plan", "--task", str(self.task)])
        self.assertEqual(code, 2)
        res = json.loads(out.getvalue())
        self.assertFalse(res["ok"])
        self.assertIn("turntable", res["error"])


if __name__ == "__main__":
    unittest.main()

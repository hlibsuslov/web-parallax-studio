import json
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

import helpers  # noqa: F401
from wps import export, plan, structure, task, vectorize

W, H = 400, 240


def rgba(draw) -> np.ndarray:
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw(ImageDraw.Draw(im))
    return np.asarray(im, np.float32) / 255


PLATE = np.dstack([np.full((H, W, 3), 0.7, np.float32), np.ones((H, W), np.float32)])
BIRD = rgba(lambda d: d.ellipse([60, 30, 90, 50], fill=(255, 255, 255, 255)))
CLIFF = rgba(lambda d: d.polygon([(220, 80), (400, 60), (400, 200), (240, 200)], fill=(90, 80, 60, 255)))
GROUND = rgba(lambda d: d.rectangle([150, 190, 400, 240], fill=(40, 60, 30, 255)))
META = [{"id": "L1", "role": "plate", "z": 2400}, {"id": "L2", "z": 1200}, {"id": "L3", "z": 900}, {"id": "L4", "z": 600}]


class Structure(unittest.TestCase):
    def test_classify_connected_vs_free(self):
        roles = structure.classify([PLATE, BIRD, CLIFF, GROUND], META)
        self.assertEqual([r["attached"] for r in roles], [False, True, True])
        self.assertEqual(structure.recommend_mode(roles, True)[0], "hybrid")
        self.assertEqual(structure.recommend_mode(roles, False)[0], "layers")
        free = structure.classify([PLATE, BIRD], META[:2])
        self.assertEqual(structure.recommend_mode(free, True)[0], "layers")
        forced = structure.classify([PLATE, BIRD, CLIFF], [META[0], {**META[1], "detached": False}, META[2]])
        self.assertTrue(forced[0]["attached"] and forced[0]["override"])
        living = structure.classify([PLATE, BIRD, CLIFF], [META[0], META[1], {**META[2], "motion": {"float": 0.01}}])
        self.assertEqual((living[1]["attached"], living[1]["basis"]), (False, "plan-motion"))

    def test_depth_jump_detaches_an_object_painted_over_a_surface(self):
        # The cliff is completed under the bird, so their outlines touch: outline contact alone says attached.
        bird = rgba(lambda d: d.ellipse([280, 100, 320, 125], fill=(255, 255, 255, 255)))
        meta = META[:4]
        layers = [PLATE, CLIFF, bird, GROUND]
        self.assertTrue(structure.classify(layers, meta)[1]["attached"])
        depth = np.full((H, W), 0.1, np.float32)
        depth[CLIFF[..., 3] > 0.5] = 0.6
        depth[GROUND[..., 3] > 0.5] = 0.68
        depth[bird[..., 3] > 0.5] = 0.15  # models often read small flying things as sky
        roles = structure.classify(layers, meta, depth)
        self.assertEqual([(r["attached"], r["basis"]) for r in roles], [(True, "depth"), (False, "depth"), (True, "depth")])
        self.assertGreater(roles[1]["depth_step"], structure.CONNECTED_STEP)
        self.assertEqual(structure.recommend_mode(roles, True)[0], "hybrid")

    def test_seams_open_where_a_surface_is_cut_without_completion(self):
        far = rgba(lambda d: d.rectangle([0, 80, 400, 170], fill=(120, 100, 70, 255)))  # ends where the near one starts
        near = rgba(lambda d: d.rectangle([0, 170, 400, 240], fill=(40, 60, 30, 255)))
        completed = rgba(lambda d: d.rectangle([0, 80, 400, 230], fill=(120, 100, 70, 255)))
        meta = [META[0], META[2], META[3]]
        roles = structure.classify([PLATE, far, near], meta)
        self.assertTrue(all(r["attached"] for r in roles))
        zs = [m["z"] for m in meta]
        cut = structure.seam_check([PLATE, far, near], [PLATE, far, near], zs, 900, roles, strength=0.05)
        whole = structure.seam_check([PLATE, completed, near], [PLATE, completed, near], zs, 900, roles, strength=0.05)
        self.assertGreater(cut["seam_pct"], 1.0)
        self.assertEqual(whole["seam_pct"], 0.0)
        filled = structure.occlusion_fill([PLATE, far, near])
        self.assertEqual(structure.seam_check(filled, [PLATE, far, near], zs, 900, roles, strength=0.05)["seam_pct"], 0.0,
                         "occlusion fill extends the far plane under the near one")

    def test_occlusion_fill_leaves_floating_layers_alone(self):
        island = rgba(lambda d: d.rectangle([100, 60, 220, 160], fill=(60, 50, 40, 255)))
        cloud = rgba(lambda d: d.ellipse([150, 120, 320, 240], fill=(250, 245, 240, 255)))
        meta = [META[0], META[2], META[3]]
        roles = structure.classify([PLATE, island, cloud], meta)
        roles = [{**r, "attached": False} for r in roles]
        filled = structure.occlusion_fill([PLATE, island, cloud], roles)
        np.testing.assert_array_equal(filled[1], island, "no smeared extension under the cloud")

    def test_occlusion_fill_hides_extension_at_rest(self):
        far = rgba(lambda d: d.rectangle([100, 100, 220, 180], fill=(200, 0, 0, 255)))
        near = rgba(lambda d: d.rectangle([200, 120, 300, 200], fill=(0, 0, 200, 255)))
        filled = structure.occlusion_fill([PLATE, far, near])
        grown = (filled[1][..., 3] > 0.5) & ~(far[..., 3] > 0.5)
        self.assertTrue(grown.any(), "the far layer extends under the near one")
        self.assertTrue((near[..., 3][grown] > 0.98).all(), "only where the near layer hides it")
        np.testing.assert_allclose(filled[1][150, 210, :3], [200 / 255, 0, 0], atol=0.02)

    def test_hybrid_export(self):
        with tempfile.TemporaryDirectory() as d:
            t = Path(task.init_task(Path(d), None, "hy", "20261210_000002")["task_dir"])
            layers = [PLATE, BIRD, CLIFF, GROUND]
            for m, lay in zip(META, layers):
                Image.fromarray((lay * 255).astype(np.uint8), "RGBA").save(t / "layers" / f"{m['id']}.png")
            depth = np.full((H, W), 40, np.uint8)
            depth[CLIFF[..., 3] > 0.5] = 160
            depth[GROUND[..., 3] > 0.5] = 190  # the ground meets the cliff base at about the cliff's depth
            Image.fromarray(depth, "L").save(t / "depth" / "depth_model.png")
            (t / "plan.json").write_text(json.dumps({"kind": "scene", "name": "hy", "source": "x", "layers": [
                {**m, "describe": m["id"]} for m in META]}))
            res = export.export(t, None)
            self.assertEqual(res["mode"], "hybrid")
            scene = json.loads(Path(res["scene"]).read_text())
            overlays = scene["hybrid"]["overlays"]
            self.assertEqual([o["id"] for o in overlays], ["L2"])
            self.assertTrue(0 <= overlays[0]["near"] <= 1)
            base = np.asarray(Image.open(Path(res["out_dir"]) / scene["hybrid"]["base"]["srcset"]["webp"][-1]["url"]))
            self.assertLess(abs(int(base[40, 75, 0]) - int(0.7 * 255)), 12, "the detached bird is not in the base")
            self.assertEqual(len(scene["layers"]), 4, "layers mode stays available")


class Posterize(unittest.TestCase):
    def test_exact_colours_survive(self):
        im = Image.new("RGBA", (200, 200), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.ellipse([10, 10, 190, 190], fill=(15, 118, 110, 255))
        d.ellipse([60, 60, 140, 140], fill=(245, 158, 11, 255))
        big = im.resize((800, 800), Image.LANCZOS).resize((200, 200), Image.LANCZOS)  # anti-aliased edges
        out = vectorize.posterize(np.asarray(big, np.float32) / 255)
        colours = {tuple(np.round(c * 255).astype(int)) for c in out[..., :3][out[..., 3] > 0.5]}
        self.assertEqual(colours, {(15, 118, 110), (245, 158, 11)})
        self.assertTrue(set(np.unique(out[..., 3])) <= {0.0, 1.0})


if __name__ == "__main__":
    unittest.main()

import json
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

import helpers  # noqa: F401
from wps import export, jobs, plan, task, vectorize


def job(id, kind, route=None, status="pending"):
    return {"id": id, "kind": kind, "route": route, "status": status}


class Selection(unittest.TestCase):
    def test_done_jobs_keep_their_status(self):
        js = [job("layer-L1", "layer", "per-layer", "done"), job("depth", "depth", status="done")]
        jobs.select(js, "codex", None)
        self.assertEqual([j["status"] for j in js], ["done", "done"])

    def test_explicit_only_crosses_routes(self):
        js = [job("decompose", "decompose", "api"), job("layer-L2", "layer", "per-layer")]
        self.assertEqual([j["id"] for j in jobs.select(js, "gemini", {"layer-L2"})], ["layer-L2"])


class Validation(unittest.TestCase):
    def _plan(self, **kw):
        base = {"kind": "scene", "name": "x", "source": "s", "layers": [
            {"id": "L1", "role": "plate", "z": 2000, "describe": "a"}, {"id": "L2", "z": 900, "describe": "b"}]}
        base.update(kw)
        return base

    def test_rejects_unsafe_values(self):
        with tempfile.TemporaryDirectory() as d:
            t = Path(d)
            bad = [
                self._plan(layers=[{"id": "L1", "role": "plate", "z": 2000, "describe": "a"},
                                   {"id": "../../x", "z": 900, "describe": "b"}]),
                self._plan(layers=[{"id": "L1", "role": "plate", "z": 900, "describe": "a"},
                                   {"id": "L2", "z": 900, "describe": "b"}]),
                self._plan(layers=[{"id": "L1", "role": "plate", "describe": "a"}, {"id": "L2", "z": 9, "describe": "b"}]),
                self._plan(name="a b&c"),
                self._plan(style={"refs": ["C:/Windows/win.ini"]}),
                {"kind": "turntable", "views": {"subject": "x", "count": 0}},
            ]
            for p in bad:
                with self.assertRaises(plan.PlanError, msg=str(p)[:80]):
                    plan.validate(p, t)

    def test_source_aspect_wins(self):
        with tempfile.TemporaryDirectory() as d:
            src = Path(d) / "a.png"
            Image.new("RGB", (800, 600)).save(src)
            t = Path(task.init_task(Path(d), src, "x", "20261210_000003")["task_dir"])
            (t / "plan.json").write_text(json.dumps(self._plan(aspect_ratio="16:9")))
            plan.build(t)
            ratios = {j["aspect_ratio"] for j in json.loads((t / "jobs.json").read_text())["jobs"]}
            self.assertEqual(ratios, {"4:3"})


class ExportSafety(unittest.TestCase):
    def test_refuses_foreign_folder(self):
        with tempfile.TemporaryDirectory() as d:
            public = Path(d) / "public"
            public.mkdir()
            (public / "favicon.png").write_bytes(b"x")
            with self.assertRaises(SystemExit):
                export.clear_previous_export(public)
            self.assertTrue((public / "favicon.png").exists())

    def test_only_listed_files_removed(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d)
            (out / "L1-640.webp").write_bytes(b"x")
            (out / "keep.webp").write_bytes(b"x")
            (out / "scene.json").write_text(json.dumps({"layers": [{"srcset": {"webp": [{"url": "L1-640.webp"}]}}]}))
            export.clear_previous_export(out)
            self.assertEqual(sorted(p.name for p in out.iterdir()), ["keep.webp"])


class PosterizeMemory(unittest.TestCase):
    def test_large_element_stays_cheap(self):
        arr = np.zeros((1600, 1600, 4), np.float32)
        arr[100:1500, 100:1500] = [0.1, 0.5, 0.4, 1]
        arr[600:1000, 600:1000] = [0.9, 0.6, 0.1, 1]
        out = vectorize.posterize(arr)
        self.assertEqual(len({tuple(c) for c in np.round(out[..., :3][out[..., 3] > 0] * 255)}), 2)


if __name__ == "__main__":
    unittest.main()

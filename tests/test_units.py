import base64
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
from PIL import Image, ImageDraw

import helpers  # noqa: F401  (puts scripts/ on sys.path)
from wps import design, doctor, imaging, jobs, plan, vectorize
from wps.providers import gemini, openrouter


class Prompts(unittest.TestCase):
    def test_every_layer_prompt_carries_the_invariants(self):
        layers = helpers.PLAN["layers"]
        dec = plan.decompose_prompt(layers)
        self.assertIn("Layer 0 - sky", dec)
        self.assertIn(plan.PIXEL_LOCK, dec)
        self.assertIn(plan.COMPLETE_HIDDEN, dec)
        self.assertIn(plan.KEEP_WHOLE, dec)
        self.assertNotIn("green", dec.lower(), "no chroma-key background is ever requested")
        for i in range(1, len(layers)):
            p = plan.layer_prompt(layers, i)
            self.assertIn(plan.TRANSPARENT, p)
            self.assertIn(plan.KEEP_WHOLE, p)
            self.assertNotIn("magenta", p.lower())
            self.assertIn(plan.PIXEL_LOCK, p)
        self.assertNotIn(plan.TRANSPARENT, plan.layer_prompt(layers, 0))

    def test_validation(self):
        with tempfile.TemporaryDirectory() as d:
            bad = {**helpers.PLAN, "layers": list(reversed(helpers.PLAN["layers"]))}
            with self.assertRaises(plan.PlanError):
                plan.validate(bad, Path(d))
            with self.assertRaises(plan.PlanError):
                plan.validate({**helpers.PLAN, "aspect_ratio": "7:5"}, Path(d))
            wild = [dict(l) for l in helpers.PLAN["layers"]]
            wild[2]["motion"] = {"float": 0.2}
            with self.assertRaisesRegex(plan.PlanError, "floating stickers"):
                plan.validate({**helpers.PLAN, "layers": wild}, Path(d))
            for area in ([0.5, 0.2, 0.6, 0.5], [0, 0, 0, 1], "left"):
                with self.assertRaisesRegex(plan.PlanError, "safe_area"):
                    plan.validate({**helpers.PLAN, "safe_area": area}, Path(d))
            plan.validate({**helpers.PLAN, "safe_area": [0.5, 0.1, 0.45, 0.8]}, Path(d))

    def test_scene_from_a_brief_stops_after_the_source(self):
        with tempfile.TemporaryDirectory() as d:
            t = Path(d)
            p = {"kind": "scene", "name": "x", "aspect_ratio": "16:9", "brief": "floating islands, far to near"}
            (t / "plan.json").write_text(json.dumps(p))
            built = plan.build(t)
            self.assertEqual([j["id"] for j in built["jobs"]], ["source"])
            self.assertIn("Look at original_clean.png", built["next"])
            Image.new("RGB", (64, 36)).save(t / "original_clean.png")
            with self.assertRaisesRegex(plan.PlanError, "2..7 layers"):
                plan.build(t)  # with the image in place, layers are required
            (t / "plan.json").write_text(json.dumps({**p, "layers": helpers.PLAN["layers"]}))
            ids = [j["id"] for j in plan.build(t)["jobs"]]
            self.assertEqual(ids[0], "decompose")
            self.assertNotIn("source", ids)

    def test_depth_photo_from_a_brief(self):
        with tempfile.TemporaryDirectory() as d:
            p = {"kind": "depth-photo", "name": "cafe", "aspect_ratio": "3:2", "brief": "a sunlit cafe corner"}
            plan.validate(p, Path(d))
            (Path(d) / "plan.json").write_text(json.dumps(p))
            built = plan.build(Path(d))
            self.assertEqual([j["id"] for j in built["jobs"]], ["source", "depth"])
            jobs_ = json.loads((Path(d) / "jobs.json").read_text())["jobs"]
            self.assertEqual(jobs_[1]["depends_on"], ["source"])
            self.assertIn("recession", jobs_[0]["prompt"])
            with self.assertRaises(plan.PlanError):
                plan.validate({"kind": "depth-photo", "name": "x"}, Path(d))

    def test_style_block_uses_palette(self):
        s = plan.style_block({"style": {"brief": "soft clay 3D", "palette": ["#112233"], "palette_ref": "refs/palette.png"}})
        self.assertIn("#112233", s)
        self.assertIn("palette swatch", s)


class GeminiRequests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = Path(self.tmp.name)
        Image.new("RGB", (8, 8)).save(self.d / "src.png")

    def tearDown(self):
        self.tmp.cleanup()

    def test_decompose_keeps_plate_opaque(self):
        body = gemini.build_request({"kind": "decompose", "prompt": "x", "refs": ["src.png"], "aspect_ratio": "16:9",
                                     "image_size": "4K", "background": "transparent"}, self.d)
        self.assertNotIn("background", body["response_format"])
        self.assertEqual(body["generation_config"], {"thinking_level": "high"})
        self.assertEqual(body["input"][0]["type"], "image")
        self.assertEqual(body["input"][-1], {"type": "text", "text": "x"})

    def test_element_requests_transparency_as_png(self):
        body = gemini.build_request({"kind": "element", "prompt": "orb", "refs": [], "background": "transparent"}, self.d)
        self.assertEqual(body["input"], "orb")
        self.assertEqual(body["response_format"]["background"], "transparent")
        self.assertEqual(body["response_format"]["mime_type"], "image/png")

    def test_parse_skips_thought_images(self):
        img = base64.b64encode(b"PNGDATA").decode()
        resp = {"steps": [{"type": "thought", "content": [{"type": "image", "data": img}]},
                          {"type": "model_output", "content": [{"type": "text", "text": "ok"},
                                                               {"type": "image", "data": img, "mime_type": "image/png"}]}]}
        self.assertEqual(gemini.parse_images(resp), [("image/png", b"PNGDATA")])

    def test_vertex_shape(self):
        body = gemini.build_vertex_request({"kind": "element", "prompt": "orb", "refs": ["src.png"],
                                            "background": "transparent", "aspect_ratio": "1:1"}, self.d)
        cfg = body["generationConfig"]
        self.assertEqual(cfg["imageConfig"]["background"], "TRANSPARENT")
        self.assertIn("inlineData", body["contents"][0]["parts"][0])
        resp = {"candidates": [{"content": {"parts": [{"thought": True, "inlineData": {"data": "AA=="}},
                                                      {"inlineData": {"mimeType": "image/png", "data": "AQI="}}]}}]}
        self.assertEqual(gemini.parse_vertex_images(resp), [("image/png", b"\x01\x02")])


class OpenRouterRequests(unittest.TestCase):
    def test_request_and_parse(self):
        with tempfile.TemporaryDirectory() as d:
            Image.new("RGB", (8, 8)).save(Path(d) / "src.png")
            el = openrouter.build_request({"kind": "element", "prompt": "orb", "refs": ["src.png"],
                                           "background": "transparent", "aspect_ratio": "1:1", "image_size": "2K"}, Path(d))
            self.assertEqual(el["modalities"], ["image", "text"])
            self.assertEqual(el["image_config"], {"image_size": "2K", "aspect_ratio": "1:1", "background": "transparent",
                                                  "output_format": "png"})
            parts = el["messages"][0]["content"]
            self.assertTrue(parts[0]["image_url"]["url"].startswith("data:image/png;base64,"))
            dec = openrouter.build_request({"kind": "decompose", "prompt": "x", "refs": ["src.png"],
                                            "background": "transparent"}, Path(d))
            self.assertNotIn("background", dec["image_config"])
        png = base64.b64encode(b"IMG").decode()
        resp = {"choices": [{"message": {"images": [{"type": "image_url", "image_url": {"url": f"data:image/png;base64,{png}"}}]}}]}
        self.assertEqual(openrouter.parse_images(resp), [("image/png", b"IMG")])


class Colors(unittest.TestCase):
    def test_conversions(self):
        self.assertEqual(design.parse_color("#abc"), "#aabbcc")
        self.assertEqual(design.parse_color("oklch(1 0 0)"), "#ffffff")
        self.assertEqual(design.parse_color("oklch(62.8% 0.2577 29.23)"), "#ff0000")
        self.assertEqual(design.parse_color("222.2 84% 4.9%"), "#020817")
        self.assertEqual(design.parse_color("222.2 47.4% 11.2%"), "#0f172a")
        self.assertEqual(design.parse_color("rgb(255 0 0 / 50%)"), "#ff0000")
        self.assertEqual(design.parse_color("hsl(120, 100%, 25%)"), "#008000")
        self.assertIsNone(design.parse_color("1rem"))

    def test_analyze_fixture_project(self):
        with tempfile.TemporaryDirectory() as d:
            root, t = Path(d) / "proj", Path(d) / "task"
            (root / "src" / "app").mkdir(parents=True)
            (root / "public" / "img").mkdir(parents=True)
            (root / "package.json").write_text(json.dumps({"dependencies": {"next": "16", "react": "19", "motion": "12"},
                                                           "devDependencies": {"tailwindcss": "^4.1.0"}}))
            (root / "src" / "app" / "globals.css").write_text(
                "@theme { --color-brand: oklch(62.8% 0.2577 29.23); --font-display: 'Fraunces', serif; }\n"
                ":root { --primary: #0f766e; --background: var(--paper); --paper: #fafaf7; --radius: 0.75rem; }\n"
                ".dark { --primary: #2dd4bf; }\n")
            (root / "src" / "app" / "layout.tsx").write_text('import { Inter, Fraunces } from "next/font/google";')
            Image.new("RGB", (800, 600), "#0f766e").save(root / "public" / "img" / "hero-art.png")
            Image.new("RGB", (32, 32)).save(root / "public" / "favicon.png")
            ctx = design.analyze(root, t)
            self.assertEqual(ctx["profile"]["framework"], "Next.js")
            self.assertEqual(ctx["profile"]["tailwind"], 4)
            self.assertEqual(ctx["profile"]["suggested_asset_dir"], "public/parallax")
            self.assertIn("motion", ctx["profile"]["motion_libs"])
            prim = next(p for p in ctx["palette"] if p["token"] == "--primary")
            self.assertEqual((prim["light"], prim["dark"]), ("#0f766e", "#2dd4bf"))
            bg = next(p for p in ctx["palette"] if p["token"] == "--background")
            self.assertEqual(bg["light"], "#fafaf7", "var() references resolve")
            self.assertIn("Fraunces", ctx["fonts"]["imports"])
            self.assertTrue(ctx["dark_mode"])
            self.assertEqual([r["path"] for r in ctx["images"]["style_ref_candidates"]], ["public/img/hero-art.png"])
            self.assertTrue((t / "refs" / "palette.png").is_file())
            self.assertEqual(ctx["style_refs"], ["refs/style_0.png"])


class Imaging(unittest.TestCase):
    def test_key_out_recovers_shape(self):
        rgb = np.ones((50, 50, 3), np.float32) * np.array([1.0, 0, 1.0])
        rgb[10:40, 10:40] = [0.2, 0.6, 0.3]
        out = imaging.key_out(rgb, imaging.border_color(rgb))
        self.assertTrue((out[0, 0, 3] == 0) and (out[25, 25, 3] == 1))
        np.testing.assert_allclose(out[25, 25, :3], [0.2, 0.6, 0.3], atol=1e-5)

    def test_bleed_fills_transparent_pixels_with_edge_colour(self):
        arr = np.zeros((20, 20, 4), np.float32)
        arr[5:15, 5:15] = [1, 0, 0, 1]
        out = imaging.alpha_bleed(arr)
        np.testing.assert_allclose(out[0, 0, :3], [1, 0, 0], atol=1e-5)
        self.assertEqual(out[0, 0, 3], 0)

    def test_premultiplied_resize_has_no_dark_fringe(self):
        arr = np.zeros((64, 64, 4), np.float32)
        arr[16:48, 16:48] = [1, 1, 1, 1]
        small = imaging.resize_to(arr, (16, 16))
        edge = small[small[..., 3] > 0.05]
        self.assertGreater(edge[:, :3].min(), 0.95)


class Vector(unittest.TestCase):
    def test_flat_art_traces_faithfully_and_photo_is_refused(self):
        im = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.ellipse([20, 20, 236, 236], fill=(250, 120, 20, 255))
        d.rectangle([100, 100, 156, 156], fill=(20, 40, 200, 255))
        arr = np.asarray(im, np.float32) / 255
        with tempfile.TemporaryDirectory() as tmp:
            res = vectorize.try_vector(arr, Path(tmp) / "a.svg")
            self.assertTrue(res["vector"], res)
            self.assertGreater(res["alpha_iou"], 0.985)
            noise = np.random.default_rng(1).random((256, 256, 4)).astype(np.float32)
            noise[..., 3] = 1
            self.assertFalse(vectorize.try_vector(noise, Path(tmp) / "b.svg")["vector"])


class Routing(unittest.TestCase):
    def _provs(self, *ids):
        return [{"id": i, "available": i in ids}
                for i in ("antigravity-host", "gemini", "openrouter", "vertex", "agy", "manual")]

    def test_recommendations(self):
        best, q = doctor.recommend("antigravity", self._provs("antigravity-host", "manual"))
        self.assertEqual(best, "antigravity-host")
        self.assertIn("confirm", q, "the in-host generator cannot be model-checked: the user confirms")
        best, q = doctor.recommend("claude-code", self._provs("gemini", "agy", "manual"))
        self.assertEqual(best, "gemini")
        self.assertIn("Antigravity", q)
        self.assertEqual(doctor.recommend("claude-code", self._provs("gemini", "manual")), ("gemini", None))
        self.assertEqual(doctor.recommend("codex", self._provs("manual"))[0], "manual")
        self.assertEqual(doctor.recommend("claude-code", self._provs("openrouter", "manual")), ("openrouter", None))
        self.assertEqual(doctor.recommend("unknown", self._provs("manual"))[0], "manual")

    def test_host_detection_never_needs_values(self):
        with mock.patch.dict(os.environ, {"ANTIGRAVITY_AGENT": "1"}, clear=True):
            self.assertEqual(doctor.detect_host(), "antigravity")
        with mock.patch.dict(os.environ, {"CLAUDECODE": "1"}, clear=True):
            self.assertEqual(doctor.detect_host(), "claude-code")

    def test_job_selection_by_provider(self):
        js = [{"id": "decompose", "kind": "decompose", "route": "api", "status": "pending"},
              {"id": "layer-L1", "kind": "layer", "route": "per-layer", "status": "pending"},
              {"id": "el-x", "kind": "element", "status": "pending"}]
        self.assertEqual([j["id"] for j in jobs.select([dict(j) for j in js], "gemini", None)], ["decompose", "el-x"])
        self.assertEqual([j["id"] for j in jobs.select([dict(j) for j in js], "agy", None)], ["layer-L1", "el-x"])


if __name__ == "__main__":
    unittest.main()

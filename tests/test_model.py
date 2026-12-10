"""Nano Banana 3 is the only image model: pinned ids, model-checked responses, no other generator.

All provider traffic here is mocked; no request leaves the machine.
"""

import base64
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
from PIL import Image

import helpers
from helpers import flat, scene_layers, write_plan
from wps import doctor, jobs, plan, task
from wps.providers import GEMINI_MODEL, OPENROUTER_MODEL, agy, gemini, is_nano_banana_3, openrouter
from wps.providers.gemini import ProviderError


def png_b64(im: Image.Image) -> str:
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return base64.b64encode(buf.getvalue()).decode()


class FakeResponse:
    def __init__(self, payload: dict):
        self.raw = json.dumps(payload).encode()

    def read(self, n=-1):
        return self.raw

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class PinnedModel(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = Path(self.tmp.name)
        Image.new("RGB", (8, 8)).save(self.d / "src.png")

    def tearDown(self):
        self.tmp.cleanup()

    def test_requests_ignore_overrides(self):
        job = {"kind": "element", "prompt": "orb", "refs": ["src.png"], "model": "some-other-model",
               "background": "transparent"}
        with mock.patch.dict(os.environ, {"WPS_GEMINI_MODEL": "x", "WPS_OPENROUTER_MODEL": "openai/gpt-image-2"}):
            self.assertEqual(gemini.build_request(job, self.d)["model"], GEMINI_MODEL)
            self.assertEqual(openrouter.build_request(job, self.d)["model"], OPENROUTER_MODEL)
            self.assertNotIn("models", openrouter.build_request(job, self.d), "no fallback model list")
        with mock.patch.dict(os.environ, {"GOOGLE_CLOUD_PROJECT": "p"}):
            self.assertIn(GEMINI_MODEL, gemini.VERTEX_URL.format(project="p", model=GEMINI_MODEL))

    def test_model_id_matching(self):
        for ok in ("gemini-nano-banana-3", "models/gemini-nano-banana-3", "publishers/google/models/gemini-nano-banana-3-001"):
            self.assertTrue(is_nano_banana_3(ok, GEMINI_MODEL), ok)
        for ok in ("google/gemini-nano-banana-3", "google/gemini-nano-banana-3-20261208"):
            self.assertTrue(is_nano_banana_3(ok, OPENROUTER_MODEL), ok)
        for bad in (None, "", "google/gemini-nano-banana-2.1", "gemini-3-pro-image", "openai/gpt-image-2",
                    "google/gemini-nano-banana-3-flash", "gemini-nano-banana-30"):
            self.assertFalse(is_nano_banana_3(bad, OPENROUTER_MODEL), bad)
            self.assertFalse(is_nano_banana_3(bad, GEMINI_MODEL), bad)

    def test_responses_from_other_models_are_rejected(self):
        openrouter.check_model({"model": "google/gemini-nano-banana-3-20261208"})
        for resp in ({"model": "google/gemini-nano-banana-2.1"}, {}):
            with self.assertRaisesRegex(ProviderError, "not Nano Banana 3"):
                openrouter.check_model(resp)
        gemini.check_model(None)  # the endpoint addressed the pinned id and the response names none
        gemini.check_model("models/gemini-nano-banana-3")
        with self.assertRaisesRegex(ProviderError, "not Nano Banana 3"):
            gemini.check_model("gemini-3-pro-image")

    def test_keep_alive_without_an_answer_is_retried(self):
        with self.assertRaises(ProviderError) as cm:
            gemini.parse_json(b"\n" * 66 + b"   ")
        self.assertTrue(cm.exception.retryable)
        calls = []

        def flaky():
            calls.append(1)
            if len(calls) == 1:
                return gemini.parse_json(b"\n\n")
            return {"ok": 1}

        with mock.patch.object(gemini.time, "sleep"):
            self.assertEqual(gemini._with_retries(flaky), {"ok": 1})
        self.assertEqual(len(calls), 2)

    def test_plan_cannot_choose_a_model(self):
        for key in ("model", "provider", "generator"):
            with self.assertRaisesRegex(plan.PlanError, "fixed to Nano Banana 3"):
                plan.validate({**helpers.PLAN, key: "dall-e-3"}, self.d)

    def test_agy_brief_demands_the_model_and_no_chroma_key(self):
        text = agy.brief({"prompt": "p", "background": "transparent", "aspect_ratio": "1:1"}, "a.png")
        self.assertIn("Nano Banana 3", text)
        self.assertIn(agy.UNAVAILABLE, text)
        self.assertNotIn("magenta", text.lower())
        self.assertNotIn("#ff00ff", text.lower())


class Routes(unittest.TestCase):
    def test_other_generators_are_refused(self):
        with tempfile.TemporaryDirectory() as d:
            for route in ("codex", "dall-e", "midjourney", "openai"):
                with self.assertRaisesRegex(ProviderError, "No other image model"):
                    jobs.run(Path(d), route)
            with self.assertRaisesRegex(ProviderError, "collect --route"):
                jobs.run(Path(d), "manual")
            for route in ("codex", "openrouter"):
                with self.assertRaises(ProviderError):
                    jobs.collect(Path(d), route)

    def test_no_route_configured_points_to_manual(self):
        keyless = {k: v for k, v in os.environ.items()
                   if k not in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "OPENROUTER_API_KEY", "GOOGLE_CLOUD_PROJECT")}
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, keyless, clear=True), \
                mock.patch.object(agy, "find_agy", return_value=None):
            with self.assertRaisesRegex(ProviderError, "manual route"):
                jobs.run(Path(d), "gemini")
            provs = doctor.providers("claude-code")
            self.assertNotIn("codex", [p["id"] for p in provs])
            self.assertTrue(all("Nano Banana 3" in p["model"] for p in provs))
            best, q = doctor.recommend("codex", provs)
            self.assertEqual(best, "manual")
            self.assertIn("AI Studio", q)


class Decomposition(unittest.TestCase):
    """One-call decomposition and its per-layer fallback, through a mocked OpenRouter."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        src = Path(self.tmp.name) / "art.png"
        flat(scene_layers()).save(src)
        self.task = Path(task.init_task(Path(self.tmp.name), src, "test-hero", "20261210_000009")["task_dir"])
        write_plan(self.task)
        plan.build(self.task)
        self.layers = scene_layers()
        self.calls = []

    def tearDown(self):
        self.tmp.cleanup()

    def fake_urlopen(self, model: str, one_call_count: int | None = None):
        describes = [l["describe"] for l in helpers.PLAN["layers"]]

        def urlopen(req, timeout=None):
            prompt = json.loads(req.data)["messages"][0]["content"][-1]["text"]
            self.calls.append(prompt[:40])
            if prompt.startswith("Decompose"):
                images = self.layers[:one_call_count or len(self.layers)]
            elif prompt.startswith("Recreate"):
                images = [self.layers[0]]
            else:
                images = [next(lay for d, lay in zip(describes, self.layers) if f"extract only {d} " in prompt)]
            urls = [{"type": "image_url", "image_url": {"url": "data:image/png;base64," + png_b64(im)}} for im in images]
            return FakeResponse({"model": model, "choices": [{"message": {"images": urls}}], "usage": {"cost": 0.01}})

        return urlopen

    def run_route(self, urlopen):
        with mock.patch.dict(os.environ, {"OPENROUTER_API_KEY": "test-key"}), \
                mock.patch.object(openrouter.urllib.request, "urlopen", urlopen):
            return jobs.run(self.task, "openrouter")

    def test_one_call_decomposition(self):
        res = self.run_route(self.fake_urlopen("google/gemini-nano-banana-3-20261208"))
        self.assertTrue(res["ok"], res)
        self.assertEqual(len(self.calls), 1, "one call returns every layer")
        self.assertEqual(res["generated_with"], ["Nano Banana 3 via openrouter (model check: response)"])
        l3 = np.asarray(Image.open(self.task / "layers" / "L3.png"))
        self.assertEqual(l3.shape, (600, 960, 4))
        self.assertGreater((l3[..., 3] == 0).mean(), 0.3, "native alpha kept")
        dec = next(j for j in res["jobs"] if j["id"] == "decompose")
        self.assertFalse(any("recovered" in n for n in dec.get("notes", [])), "native alpha needs no keying")

    def test_wrong_layer_count_falls_back_to_per_layer(self):
        res = self.run_route(self.fake_urlopen("google/gemini-nano-banana-3", one_call_count=3))
        self.assertTrue(res["ok"], res)
        self.assertEqual(len(self.calls), 1 + 4, "decompose once, then one call per layer")
        status = {j["id"]: j["status"] for j in res["jobs"]}
        self.assertEqual(status["decompose"], "failed")
        self.assertTrue(all(status[f"layer-L{i}"] == "done" for i in range(1, 5)))
        for i, lay in enumerate(self.layers):
            got = np.asarray(Image.open(self.task / "layers" / f"L{i + 1}.png").convert("RGBA"), np.int16)
            self.assertLess(np.abs(got - np.asarray(lay, np.int16)).mean(), 1.0, "layers stay pixel-registered")

    def test_answer_from_another_model_is_not_kept(self):
        res = self.run_route(self.fake_urlopen("google/gemini-nano-banana-2.1"))
        self.assertFalse(res["ok"])
        self.assertTrue(all("not Nano Banana 3" in j.get("error", "") for j in res["jobs"]), res["jobs"])
        self.assertFalse((self.task / "layers" / "L1.png").exists(), "nothing from another model is written")

    def test_collect_records_the_route(self):
        for i, lay in enumerate(self.layers):
            lay.save(self.task / "layers" / f"L{i + 1}.png")
        res = jobs.collect(self.task, "antigravity-host")
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["generated_with"], ["Nano Banana 3 via antigravity-host (model check: attested)"])
        self.assertIn("Nano Banana 3", (self.task / "prompts.md").read_text())


if __name__ == "__main__":
    unittest.main()

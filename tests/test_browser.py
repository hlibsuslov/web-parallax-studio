"""The runtime in a real browser (headless Chromium through Python Playwright, from requirements-dev.txt).

Skipped when Playwright is not installed. Scenes are synthetic fixtures exported by the real pipeline.
"""

import functools
import http.server
import json
import shutil
import tempfile
import threading
import time
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

import helpers
from helpers import fake_model_outputs, flat, scene_layers, write_plan
from wps import export, jobs, plan, task, verify

try:
    from playwright.sync_api import sync_playwright
except ImportError:  # pragma: no cover
    sync_playwright = None

MAGENTA = (255, 0, 255)
PAGE = """<!DOCTYPE html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<style>body {{ margin: 0; background: rgb(255 0 255); }} .box {{ position: relative; width: 100vw; height: {h}; }}
parallax-scene {{ position: absolute; inset: 0; }} .spacer {{ height: 3000px; }}</style></head><body>
{body}
<script type="module">
  import "./parallax-scene.js";
  window.readyCount = 0;
  document.addEventListener("parallax-ready", () => window.readyCount++);
</script></body></html>"""


def _export_layers_scene(root: Path) -> Path:
    src = root / "art.png"
    flat(scene_layers()).save(src)
    t = Path(task.init_task(root / "tasks", src, "test-hero", "20261210_000000")["task_dir"])
    write_plan(t, {**helpers.PLAN, "safe_area": [0.15, 0.3, 0.2, 0.3]})
    plan.build(t)
    fake_model_outputs(t)
    jobs.collect(t, "manual")
    verify.stabilize(t)
    web = root / "web"
    export.export(t, web / "hero", "layers", runtime_dest=web)
    return web


@unittest.skipIf(sync_playwright is None, "playwright not installed (pip install -r requirements-dev.txt)")
class Runtime(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.web = _export_layers_scene(Path(cls.tmp.name))
        shutil.copytree(cls.web / "hero", cls.web / "slow")  # served with a delay: the page before the scene
        (cls.web / "old").mkdir()
        (cls.web / "old" / "scene.json").write_text(json.dumps(
            {"version": 1, "mode": "frames", "width": 100, "height": 100, "frames": []}))
        handler = functools.partial(_QuietHandler, directory=str(cls.web))
        cls.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.server.server_address[1]}"
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch()

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()
        cls.server.shutdown()
        cls.tmp.cleanup()

    def page(self, name: str, body: str, height: str = "100vh", **ctx):
        (self.web / f"{name}.html").write_text(PAGE.format(body=body, h=height), encoding="utf-8")
        context = self.browser.new_context(**ctx)
        page = context.new_page()
        self.addCleanup(context.close)
        self.requests = []
        page.on("request", lambda r: self.requests.append(r.url))
        self.console = []
        page.on("console", lambda m: self.console.append(m.text))
        page.goto(f"{self.base}/{name}.html")
        return page

    def settle(self, page, x: float, y: float):
        page.mouse.move(x, y)
        page.wait_for_timeout(1600)  # the runtime eases towards the pointer

    def shot(self, page, selector: str = "parallax-scene") -> np.ndarray:
        path = Path(self.tmp.name) / "shot.png"
        page.locator(selector).first.screenshot(path=str(path))
        return np.asarray(Image.open(path).convert("RGB"), np.int16)

    def blank_share(self, arr: np.ndarray) -> float:
        return float((np.abs(arr - MAGENTA).sum(axis=2) < 40).mean())

    def test_extreme_pointer_positions_show_no_blank_edges(self):
        for viewport in ({"width": 1280, "height": 720}, {"width": 360, "height": 740}):
            page = self.page("cover", '<div class="box"><parallax-scene src="hero/scene.json" inputs="pointer" '
                                      'fit="cover"></parallax-scene></div>', viewport=viewport)
            page.wait_for_function("window.readyCount === 1")
            w, h = viewport["width"], viewport["height"]
            shots = []
            for x, y in ((0, 0), (w - 1, h - 1), (0, h - 1), (w - 1, 0)):
                self.settle(page, x, y)
                arr = self.shot(page)
                self.assertEqual(self.blank_share(arr), 0.0, f"blank pixels at {viewport} pointer {x},{y}")
                shots.append(arr)
            self.assertGreater(np.abs(shots[0] - shots[1]).mean(), 1.0, "the planes move against each other")
            self.assertEqual([c for c in self.console if "parallax-scene" in c], [])

    def test_cover_crop_keeps_the_safe_area(self):
        page = self.page("safe", '<div class="box"><parallax-scene src="hero/scene.json" inputs="pointer" '
                                 'fit="cover"></parallax-scene></div>', viewport={"width": 360, "height": 740})
        page.wait_for_function("window.readyCount === 1")
        left = page.evaluate("""() => {
            const host = document.querySelector('parallax-scene');
            return host.shadowRoot.querySelector('.stage').getBoundingClientRect().left;
        }""")
        stage_w = 740 * 960 / 600
        centred = (360 - stage_w) / 2
        self.assertGreater(left, centred + 100, "the safe area on the left third pulls the crop to the left")
        self.assertLessEqual(left, 0)

    def test_reduced_motion_holds_still(self):
        page = self.page("still", '<div class="box"><parallax-scene src="hero/scene.json" inputs="pointer" '
                                  'fit="cover"></parallax-scene></div>', viewport={"width": 1000, "height": 600},
                         reduced_motion="reduce")
        page.wait_for_function("window.readyCount === 1")
        self.settle(page, 0, 0)
        a = self.shot(page)
        self.settle(page, 999, 599)
        b = self.shot(page)
        self.assertLess(np.abs(a - b).mean(), 0.5)

    def test_lazy_scene_fetches_nothing_until_near(self):
        page = self.page("lazy", '<div class="spacer"></div><div class="box"><parallax-scene src="hero/scene.json" '
                                 'loading="lazy" inputs="scroll"></parallax-scene></div>', height="500px",
                         viewport={"width": 1000, "height": 600})
        page.wait_for_timeout(800)
        self.assertFalse(any("scene.json" in u for u in self.requests), "nothing before it nears the viewport")
        page.mouse.wheel(0, 2600)
        page.wait_for_function("window.readyCount === 1")
        self.assertTrue(any(u.endswith("hero/scene.json") for u in self.requests))

    def test_poster_child_holds_the_layout(self):
        scene = json.loads((self.web / "hero" / "scene.json").read_text())
        poster = scene["poster"]["srcset"]["webp"][-1]["url"]
        body = (f'<parallax-scene src="slow/scene.json" inputs="pointer" style="position:static;display:block;width:800px">'
                f'<img src="slow/{poster}" width="{scene["width"]}" height="{scene["height"]}" alt=""></parallax-scene>'
                '<p id="after">after</p>')
        page = self.page("cls", body, viewport={"width": 1000, "height": 800})
        page.wait_for_function("!!customElements.get('parallax-scene')")
        self.assertEqual(page.evaluate("document.querySelector('parallax-scene').hasAttribute('data-live')"), False)
        before = page.evaluate("document.getElementById('after').getBoundingClientRect().top")
        page.wait_for_function("window.readyCount === 1")
        after = page.evaluate("document.getElementById('after').getBoundingClientRect().top")
        self.assertAlmostEqual(before, 800 * scene["height"] / scene["width"] + 16, delta=2)  # + the <p> margin
        self.assertAlmostEqual(before, after, delta=1, msg="no layout shift when the scene goes live")

    def test_removed_turntable_scene_falls_back_quietly(self):
        page = self.page("old", '<parallax-scene src="old/scene.json"></parallax-scene>')
        page.wait_for_timeout(800)
        self.assertTrue(any("no longer supported" in c for c in self.console), self.console)
        self.assertIsNone(page.evaluate("document.querySelector('parallax-scene').getAttribute('data-live')"))


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith("/slow/scene.json"):
            time.sleep(1.5)
        super().do_GET()

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    unittest.main()

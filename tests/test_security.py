import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image

import helpers  # noqa: F401
from wps import preview, task
from wps.providers import gemini, openrouter
from wps.providers.gemini import ProviderError
from wps.util import UnsafeInput, inside, ref_file, safe_argv


class Paths(unittest.TestCase):
    def test_refs_stay_in_the_task_folder(self):
        with tempfile.TemporaryDirectory() as d:
            t = Path(d) / "task"
            t.mkdir()
            Image.new("RGB", (4, 4)).save(t / "ok.png")
            (Path(d) / "secret.txt").write_text("key")
            self.assertEqual(ref_file(t, "ok.png").name, "ok.png")
            for bad in ("../secret.txt", str(Path(d) / "secret.txt"), "C:/Windows/win.ini", "missing.png"):
                with self.assertRaises(UnsafeInput, msg=bad):
                    ref_file(t, bad)
            job = {"kind": "element", "prompt": "x", "refs": ["../secret.txt"]}
            with self.assertRaises(UnsafeInput):
                gemini.build_request(job, t)
            with self.assertRaises(UnsafeInput):
                openrouter.build_request(job, t)

    def test_inside_rejects_escape(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(UnsafeInput):
                inside(Path(d), "a/../../b")

    def test_timestamp_and_name(self):
        with tempfile.TemporaryDirectory() as d:
            for name, stamp in (("ok", "../../x"), ("../x", "20261210_000000"), ("ok", "C:/abs")):
                with self.assertRaises(SystemExit):
                    task.init_task(Path(d), None, name, stamp)


class Commands(unittest.TestCase):
    def test_cmd_shims_refuse_metacharacters(self):
        self.assertEqual(safe_argv(["svgo.exe", "a&b"]), ["svgo.exe", "a&b"])
        with self.assertRaises(UnsafeInput):
            safe_argv(["C:/npm/svgo.cmd", "-i", "x & calc.exe"])

    def test_gcs_uri_is_validated(self):
        with self.assertRaises(ProviderError):
            gemini._gcs_download("gs://bucket/x & calc")


class Fetch(unittest.TestCase):
    def test_only_allowlisted_https_hosts(self):
        for url in ("http://storage.googleapis.com/a", "https://169.254.169.254/latest", "https://evil.example/x",
                    "https://storage.googleapis.com.evil.example/x"):
            with self.assertRaises(ProviderError, msg=url):
                openrouter._fetch_result(url)


class Gates(unittest.TestCase):
    def test_agy_needs_consent_in_the_library_too(self):
        from wps import jobs
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ProviderError):
                jobs.run(Path(d), "agy")

    def test_parentheses_are_cmd_metacharacters(self):
        with self.assertRaises(UnsafeInput):
            safe_argv(["x.bat", "a(b)"])

    def test_unsafe_job_id_for_agy(self):
        from wps.providers import cli_agents
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaisesRegex(ProviderError, "unsafe job id"):
                cli_agents.run_agy({"id": "../../x", "kind": "element", "prompt": "p", "outputs": ["a.png"]}, Path(d))


class Preview(unittest.TestCase):
    def test_titles_are_escaped(self):
        html_out = preview.sections_for({"mode": "layers", "layers": [1], "structure": {"why": "<img src=x onerror=alert(1)>"}},
                                        "a/scene.json")
        self.assertNotIn("<img src=x", "".join(html_out))

    def test_mirror_copies_only_listed_files(self):
        with tempfile.TemporaryDirectory() as d:
            t = Path(d) / "task"
            (t / "web").mkdir(parents=True)
            exp = Path(d) / "public" / "parallax" / "ok"
            exp.mkdir(parents=True)
            (exp / "L1-640.webp").write_bytes(b"x")
            (exp / "secret.env").write_text("KEY=1")
            (exp / "scene.json").write_text(json.dumps({"mode": "layers", "layers": [{"srcset": {"webp": [{"url": "L1-640.webp"}]}}]}))
            (t / "plan.json").write_text(json.dumps({"kind": "scene", "name": "ok"}))
            (t / "web" / "last_export.json").write_text(json.dumps({"out_dir": str(exp)}))
            preview.write(t)
            self.assertEqual(sorted(p.name for p in (t / "web" / "ok").iterdir()), ["L1-640.webp", "scene.json"])

    def test_tampered_name_and_export_are_refused(self):
        with tempfile.TemporaryDirectory() as d:
            t = Path(d) / "task"
            (t / "web").mkdir(parents=True)
            victim = Path(d) / "victim"
            victim.mkdir()
            (victim / "keep.txt").write_text("x")
            (t / "plan.json").write_text(json.dumps({"kind": "scene", "name": "../../victim"}))
            with self.assertRaises(SystemExit):
                preview.write(t)
            (t / "plan.json").write_text(json.dumps({"kind": "scene", "name": "ok"}))
            (t / "web" / "last_export.json").write_text(json.dumps({"out_dir": str(victim)}))
            with self.assertRaises(SystemExit):
                preview.write(t)
            self.assertTrue((victim / "keep.txt").exists())


if __name__ == "__main__":
    unittest.main()

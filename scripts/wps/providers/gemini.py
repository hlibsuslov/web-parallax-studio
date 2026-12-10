"""Nano Banana 3 over the Gemini API Interactions endpoint (AI Studio key) or Vertex AI.

Dependency-free (urllib). The key is read from the environment and never printed. The model id is pinned
(`providers.GEMINI_MODEL`); a response that names any other model is rejected.
"""

from __future__ import annotations

import base64
import json
import os
import re
import shutil
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

from ..util import ref_file, safe_argv
from . import GEMINI_MODEL, MODEL_NAME, is_nano_banana_3

INTERACTIONS_URL = "https://generativelanguage.googleapis.com/v1beta/interactions"
API_REVISION = "2026-05-20"
VERTEX_URL = ("https://aiplatform.googleapis.com/v1/projects/{project}/locations/global/"
              "publishers/google/models/{model}:generateContent")
TIMEOUT_S = 900
MAX_RESPONSE_BYTES = 256 * 1024 * 1024
MAX_IMAGE_BYTES = 64 * 1024 * 1024
KEY_VARS = ("GEMINI_API_KEY", "GOOGLE_API_KEY")


class ProviderError(RuntimeError):
    def __init__(self, message: str, *, status: int | None = None, retryable: bool = False, quota: bool = False):
        super().__init__(message)
        self.status, self.retryable, self.quota = status, retryable, quota


def api_key() -> str | None:
    for name in KEY_VARS:
        if os.environ.get(name):
            return os.environ[name]
    return None


def _mime(path: Path) -> str:
    return {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp",
            ".heic": "image/heic", ".heif": "image/heif"}.get(path.suffix.lower(), "image/png")


def image_part(path: Path) -> dict:
    return {"type": "image", "mime_type": _mime(path), "data": base64.b64encode(Path(path).read_bytes()).decode()}


def _refs(job: dict, task_dir: Path) -> list[Path]:
    return [ref_file(task_dir, r) for r in job.get("refs", [])]


def build_request(job: dict, task_dir: Path) -> dict:
    """Interactions API body for one job. Pure function, unit-tested."""
    parts = [image_part(p) for p in _refs(job, task_dir)]
    parts.append({"type": "text", "text": job["prompt"]})
    fmt: dict = {"type": "image", "mime_type": "image/png", "image_size": job.get("image_size", "2K")}
    if job.get("aspect_ratio"):
        fmt["aspect_ratio"] = job["aspect_ratio"]
    background = job.get("background", "auto")
    # A decomposition must keep layer 0 opaque: "transparent" would strip the plate too.
    if job["kind"] != "decompose" and background != "auto":
        fmt["background"] = background
    return {"model": GEMINI_MODEL, "input": parts if len(parts) > 1 else job["prompt"], "response_format": fmt,
            "generation_config": {"thinking_level": "high"}}


def parse_images(resp: dict) -> list[tuple[str, bytes]]:
    """(mime_type, bytes) of every final image, in returned (z) order. Thought images are skipped."""
    out = []
    for step in resp.get("steps", []):
        if step.get("type") != "model_output":
            continue
        for block in step.get("content", []):
            if block.get("type") == "image" and block.get("data"):
                out.append((block.get("mime_type", "image/png"), base64.b64decode(block["data"], validate=True)))
    return out


def parse_text(resp: dict) -> str:
    return "\n".join(b.get("text", "") for s in resp.get("steps", []) if s.get("type") == "model_output"
                     for b in s.get("content", []) if b.get("type") == "text").strip()


def parse_json(raw: bytes) -> dict:
    """Long requests are kept alive with blank lines; a connection that closes after them carries no answer.
    That is a transient failure worth one retry, not a reason to give up on the job."""
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        raise ProviderError(f"no JSON answer ({len(raw)} bytes, keep-alive only or cut off)", retryable=True) from None


def check_model(reported: str | None) -> None:
    """Google addresses the pinned id directly; if the response still names a model, it must be that one."""
    if reported is not None and not is_nano_banana_3(str(reported), GEMINI_MODEL):
        raise ProviderError(f"the response came from {str(reported)[:80]!r}, not {MODEL_NAME}; nothing was kept")


def _post(url: str, body: dict, headers: dict) -> dict:
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", **headers})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as r:
            raw = r.read(MAX_RESPONSE_BYTES + 1)
        if len(raw) > MAX_RESPONSE_BYTES:
            raise ProviderError("response larger than 256 MB")
        return parse_json(raw)
    except urllib.error.HTTPError as e:
        detail = e.read(4096).decode("utf-8", "replace")[:800]
        raise ProviderError(f"HTTP {e.code}: {detail}", status=e.code,
                            retryable=e.code in (500, 502, 503, 504), quota=e.code == 429) from None
    except TimeoutError:
        # The request may still complete and bill server-side: do not repeat it automatically.
        raise ProviderError(f"timed out after {TIMEOUT_S} s; rerun this job if it did not appear") from None
    except urllib.error.URLError as e:
        raise ProviderError(f"network: {e}", retryable=True) from None


def _with_retries(call, attempts: int = 3):
    rate_waited = False
    for i in range(attempts):
        try:
            return call()
        except ProviderError as e:
            if e.quota and not rate_waited:
                rate_waited = True  # a per-minute limit clears; a daily quota fails again and stops the run
                time.sleep(60)
                continue
            if not e.retryable or i == attempts - 1:
                raise
            time.sleep(10 * (i + 1))
    return call()


def run_interactions(job: dict, task_dir: Path) -> dict:
    key = api_key()
    if not key:
        raise ProviderError("No GEMINI_API_KEY / GOOGLE_API_KEY in the environment.")
    body = build_request(job, task_dir)
    return _with_retries(lambda: _post(INTERACTIONS_URL, body, {"x-goog-api-key": key, "Api-Revision": API_REVISION}))


# --- Vertex AI (generateContent) -------------------------------------------------------------

def build_vertex_request(job: dict, task_dir: Path) -> dict:
    parts = [{"inlineData": {"mimeType": p["mime_type"], "data": p["data"]}}
             for p in (image_part(r) for r in _refs(job, task_dir))]
    parts.append({"text": job["prompt"]})
    image_config: dict = {"imageSize": job.get("image_size", "2K"),
                          "imageOutputOptions": {"mimeType": "image/png"}}
    if job.get("aspect_ratio"):
        image_config["aspectRatio"] = job["aspect_ratio"]
    if job["kind"] != "decompose" and job.get("background", "auto") != "auto":
        image_config["background"] = job["background"].upper()
    cfg = {"responseModalities": ["TEXT", "IMAGE"], "imageConfig": image_config,
           "thinkingConfig": {"thinkingLevel": "HIGH", "includeThoughts": False}}
    return {"contents": [{"role": "user", "parts": parts}], "generationConfig": cfg}


def parse_vertex_images(resp: dict) -> list[tuple[str, bytes]]:
    out = []
    for cand in resp.get("candidates", [])[:1]:
        for part in cand.get("content", {}).get("parts", []):
            if part.get("thought"):
                continue
            if "inlineData" in part:
                out.append((part["inlineData"].get("mimeType", "image/png"), base64.b64decode(part["inlineData"]["data"], validate=True)))
            elif "fileData" in part:
                out.append((part["fileData"].get("mimeType", "image/png"), _gcs_download(part["fileData"]["fileUri"])))
    return out


def _gcloud() -> str:
    exe = shutil.which("gcloud") or shutil.which("gcloud.cmd")
    if not exe:
        raise ProviderError("gcloud CLI not found; Vertex needs `gcloud auth application-default login`.")
    return exe


def _gcs_download(uri: str) -> bytes:
    if not re.fullmatch(r"gs://[A-Za-z0-9._-]+/[A-Za-z0-9._/-]+", uri):
        raise ProviderError(f"refusing unexpected file URI from the response: {uri[:120]}")
    proc = subprocess.Popen(safe_argv([_gcloud(), "storage", "cat", uri]), stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL)
    data = b""
    try:
        data = proc.stdout.read(MAX_IMAGE_BYTES + 1)
    finally:
        if proc.poll() is None:
            proc.kill()
        proc.wait(timeout=300)
    if proc.returncode != 0 or len(data) > MAX_IMAGE_BYTES:
        raise ProviderError(f"cannot read {uri} (exit {proc.returncode}, or larger than 64 MB)")
    return data


def run_vertex(job: dict, task_dir: Path) -> dict:
    project = os.environ.get("GOOGLE_CLOUD_PROJECT")
    if not project:
        raise ProviderError("Set GOOGLE_CLOUD_PROJECT for Vertex AI.")
    tok = subprocess.run(safe_argv([_gcloud(), "auth", "application-default", "print-access-token"]),
                         capture_output=True, text=True, timeout=60)
    if tok.returncode != 0:
        raise ProviderError("No Vertex credentials: run `gcloud auth application-default login`.")
    url = VERTEX_URL.format(project=project, model=GEMINI_MODEL)
    body = build_vertex_request(job, task_dir)
    return _with_retries(lambda: _post(url, body, {"Authorization": f"Bearer {tok.stdout.strip()}"}))


def run(job: dict, task_dir: Path, backend: str = "gemini") -> list[tuple[str, bytes]]:
    if backend == "vertex":
        resp = run_vertex(job, task_dir)
        check_model(resp.get("modelVersion"))
        images = parse_vertex_images(resp)
    else:
        resp = run_interactions(job, task_dir)
        check_model(resp.get("model"))
        images = parse_images(resp)
    if not images:
        note = parse_text(resp) if backend != "vertex" else ""
        raise ProviderError(f"The model returned no image. {note[:400]}".strip())
    return images

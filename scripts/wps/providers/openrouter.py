"""Nano Banana 3 through OpenRouter's chat completions (one key for many models).

`image_config` is passed through to the provider; which keys Google honours there is checked by the
pipeline (alpha, size, layer count), not assumed.
"""

from __future__ import annotations

import base64
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from ..util import ref_file
from .gemini import MAX_RESPONSE_BYTES, ProviderError, _mime, _with_retries

# Signed result URLs OpenRouter may return instead of inline data; nothing else is fetched.
ALLOWED_HOSTS = ("storage.googleapis.com", "openrouter.ai")


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def _fetch_result(url: str) -> tuple[str, bytes]:
    host = urllib.parse.urlsplit(url).hostname or ""
    if urllib.parse.urlsplit(url).scheme != "https" or not any(host == h or host.endswith("." + h) for h in ALLOWED_HOSTS):
        raise ProviderError(f"refusing to fetch image from unexpected host: {host}")
    opener = urllib.request.build_opener(_NoRedirect)
    with opener.open(url, timeout=120) as r:
        data = r.read(MAX_IMAGE_BYTES + 1)
        kind = r.headers.get_content_type()
    if len(data) > MAX_IMAGE_BYTES:
        raise ProviderError("image download exceeds 64 MB")
    return kind, data

URL = "https://openrouter.ai/api/v1/chat/completions"
MODEL = os.environ.get("WPS_OPENROUTER_MODEL", "google/gemini-nano-banana-3")
TIMEOUT_S = 900
MAX_IMAGE_BYTES = 64 * 1024 * 1024


def api_key() -> str | None:
    return os.environ.get("OPENROUTER_API_KEY")


def _data_url(path: Path) -> str:
    return f"data:{_mime(path)};base64," + base64.b64encode(Path(path).read_bytes()).decode()


def build_request(job: dict, task_dir: Path) -> dict:
    content: list[dict] = [{"type": "image_url", "image_url": {"url": _data_url(ref_file(task_dir, r))}}
                           for r in job.get("refs", [])]
    if job["kind"] != "upscale":
        content.append({"type": "text", "text": job["prompt"]})
    cfg: dict = {"image_size": job.get("image_size", "2K")}
    if job["kind"] != "upscale" and job.get("aspect_ratio"):
        cfg["aspect_ratio"] = job["aspect_ratio"]
    if job["kind"] not in ("decompose", "upscale", "svg") and job.get("background", "auto") != "auto":
        cfg["background"] = job["background"]
        cfg["output_format"] = "png"
    body = {"model": job.get("model", MODEL), "messages": [{"role": "user", "content": content}],
            "modalities": ["image", "text"], "image_config": cfg}
    if job["kind"] in ("decompose", "layer", "element", "depth"):
        body["reasoning"] = {"effort": "high"}
    return body


def parse_images(resp: dict) -> list[tuple[str, bytes]]:
    out = []
    for choice in resp.get("choices", [])[:1]:
        for img in choice.get("message", {}).get("images", []) or []:
            url = (img.get("image_url") or {}).get("url", "")
            if url.startswith("data:"):
                head, data = url.split(",", 1)
                out.append((head[5:].split(";")[0], base64.b64decode(data, validate=True)))
            elif url:
                out.append(_fetch_result(url))
    return out


def run(job: dict, task_dir: Path) -> tuple[list[tuple[str, bytes]], dict]:
    key = api_key()
    if not key:
        raise ProviderError("No OPENROUTER_API_KEY in the environment.")
    body = build_request(job, task_dir)

    def call() -> dict:
        req = urllib.request.Request(URL, data=json.dumps(body).encode(), method="POST", headers={
            "Authorization": f"Bearer {key}", "Content-Type": "application/json",
            "X-Title": "web-parallax-studio"})
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT_S) as r:
                raw = r.read(MAX_RESPONSE_BYTES + 1)
            if len(raw) > MAX_RESPONSE_BYTES:
                raise ProviderError("response larger than 512 MB")
            return json.loads(raw)
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "replace")[:800]
            raise ProviderError(f"HTTP {e.code}: {detail}", status=e.code, retryable=e.code in (500, 502, 503, 504),
                                quota=e.code in (402, 429)) from None
        except TimeoutError:
            raise ProviderError(f"timed out after {TIMEOUT_S} s; rerun this job if it did not appear") from None
        except urllib.error.URLError as e:
            raise ProviderError(f"network: {e}", retryable=True) from None

    resp = _with_retries(call)
    if "error" in resp:
        raise ProviderError(f"OpenRouter: {json.dumps(resp['error'])[:500]}")
    images = parse_images(resp)
    if not images:
        text = (resp.get("choices") or [{}])[0].get("message", {}).get("content") or ""
        raise ProviderError(f"The model returned no image. {str(text)[:400]}".strip())
    return images, resp.get("usage", {})

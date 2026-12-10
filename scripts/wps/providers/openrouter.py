"""Nano Banana 3 through OpenRouter's chat completions.

OpenRouter routes to many models, so the model is pinned (`providers.OPENROUTER_MODEL`) and every response
must report it: an answer from any other model is rejected, never kept. `image_config` is passed through to
Google; which keys it honours is checked by the pipeline (alpha, size, layer count), not assumed.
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
from . import MODEL_NAME, OPENROUTER_MODEL, is_nano_banana_3
from .gemini import MAX_IMAGE_BYTES, MAX_RESPONSE_BYTES, ProviderError, _mime, _with_retries, parse_json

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
TIMEOUT_S = 900


def api_key() -> str | None:
    return os.environ.get("OPENROUTER_API_KEY")


def _data_url(path: Path) -> str:
    return f"data:{_mime(path)};base64," + base64.b64encode(Path(path).read_bytes()).decode()


def build_request(job: dict, task_dir: Path) -> dict:
    content: list[dict] = [{"type": "image_url", "image_url": {"url": _data_url(ref_file(task_dir, r))}}
                           for r in job.get("refs", [])]
    content.append({"type": "text", "text": job["prompt"]})
    cfg: dict = {"image_size": job.get("image_size", "2K")}
    if job.get("aspect_ratio"):
        cfg["aspect_ratio"] = job["aspect_ratio"]
    if job["kind"] != "decompose" and job.get("background", "auto") != "auto":
        cfg["background"] = job["background"]
        cfg["output_format"] = "png"
    # No `models` fallback list and no auto router: one pinned model or an error.
    return {"model": OPENROUTER_MODEL, "messages": [{"role": "user", "content": content}],
            "modalities": ["image", "text"], "image_config": cfg, "reasoning": {"effort": "high"}}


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


def check_model(resp: dict) -> None:
    reported = resp.get("model")
    if not is_nano_banana_3(str(reported) if reported else None, OPENROUTER_MODEL):
        raise ProviderError(f"OpenRouter answered with {str(reported)[:80]!r}, not {MODEL_NAME}; nothing was kept")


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
                raise ProviderError("response larger than 256 MB")
            return parse_json(raw)
        except urllib.error.HTTPError as e:
            detail = e.read(4096).decode("utf-8", "replace")[:800]
            hint = (" OpenRouter credits do not cover this request: add credits or use another Nano Banana 3 "
                    "route; prompts.md lets the user finish the remaining jobs by hand." if e.code == 402 else "")
            raise ProviderError(f"HTTP {e.code}: {detail}{hint}", status=e.code, retryable=e.code in (500, 502, 503, 504),
                                quota=e.code in (402, 429)) from None
        except TimeoutError:
            raise ProviderError(f"timed out after {TIMEOUT_S} s; rerun this job if it did not appear") from None
        except urllib.error.URLError as e:
            raise ProviderError(f"network: {e}", retryable=True) from None

    resp = _with_retries(call)
    if "error" in resp:
        raise ProviderError(f"OpenRouter: {json.dumps(resp['error'])[:500]}")
    check_model(resp)
    images = parse_images(resp)
    if not images:
        text = (resp.get("choices") or [{}])[0].get("message", {}).get("content") or ""
        raise ProviderError(f"The model returned no image. {str(text)[:400]}".strip())
    return images, resp.get("usage", {})

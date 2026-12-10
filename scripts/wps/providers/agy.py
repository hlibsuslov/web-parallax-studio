"""Nano Banana 3 through the Antigravity CLI (`agy -p`), driven from another agent.

`agy` is a full agent that calls its own image tool, so the scripts cannot see which model answered.
The route therefore runs only after the user confirmed that their Antigravity image generator is Nano
Banana 3 (`run --allow-agent-cli`), and the request tells `agy` to refuse rather than use anything else.
A result counts only when a real image file appears on disk; what the agent claims in text is ignored.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import time
from pathlib import Path

from ..util import SAFE_ID, ref_file, safe_argv
from . import GEMINI_MODEL, MODEL_NAME
from .gemini import ProviderError

IMAGE_EXTS = {".png", ".webp", ".jpg", ".jpeg"}
TIMEOUT_S = 900
UNAVAILABLE = "NANO_BANANA_3_UNAVAILABLE"


def find_agy() -> str | None:
    found = shutil.which("agy") or shutil.which("agy.exe")
    if found:
        return found
    for cand in (Path(os.environ.get("LOCALAPPDATA", "")) / "agy" / "bin" / "agy.exe", Path.home() / ".local" / "bin" / "agy"):
        if cand.is_file():
            return str(cand)
    return None


def brief(job: dict, out_name: str) -> str:
    lines = [
        f"Generate exactly one image with your built-in {MODEL_NAME} image generator ({GEMINI_MODEL}).",
        f"If {MODEL_NAME} is not available to you, generate nothing and reply only: {UNAVAILABLE}",
        "Never use another image model. Do not write code, SVG, HTML or canvas drawings, and never substitute "
        "a placeholder.",
        "",
        job["prompt"],
        "",
        f"Aspect ratio: {job.get('aspect_ratio', '1:1')}. Highest resolution available.",
    ]
    if job.get("background") == "transparent":
        lines.append("Background: a real transparent PNG alpha channel.")
    if job.get("refs"):
        lines.append("Attach the reference images listed below and follow them exactly.")
    lines.append(f"Save the result as {out_name} if you can choose the file name.")
    return "\n".join(lines)


def _new_images(folder: Path, since: float) -> list[Path]:
    if not folder.is_dir():
        return []
    files = [p for p in folder.rglob("*") if p.suffix.lower() in IMAGE_EXTS and p.stat().st_mtime >= since - 2]
    return sorted(files, key=lambda p: p.stat().st_mtime)


def run(job: dict, task_dir: Path) -> list[Path]:
    if not SAFE_ID.match(str(job.get("id", ""))):
        raise ProviderError(f"unsafe job id: {job.get('id')!r}")
    exe = find_agy()
    if not exe:
        raise ProviderError("Antigravity CLI `agy` not found.")
    out_dir = task_dir / "_agy_out" / job["id"]  # per job: parallel jobs never see each other's files
    out_dir.mkdir(parents=True, exist_ok=True)
    out_name = Path(job["outputs"][0]).name
    prompt = brief(job, out_name) + (
        f"\nAfter generating, copy the image file into this folder: {out_dir}"
        + ("\nReference images: " + ", ".join(str(ref_file(task_dir, r)) for r in job["refs"]) if job.get("refs") else "")
    )
    start = time.time()
    try:
        r = subprocess.run(safe_argv([exe, "-p", prompt, "--output-format", "json", "--print-timeout", str(TIMEOUT_S)]),
                           cwd=task_dir, capture_output=True, text=True, encoding="utf-8",
                           timeout=TIMEOUT_S + 60, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        raise ProviderError("agy -p timed out (known headless hang); use the in-Antigravity or manual route.") from None
    if UNAVAILABLE in (r.stdout or ""):
        raise ProviderError(f"Antigravity reports that {MODEL_NAME} is not available; nothing was generated. "
                            "Use the gemini, vertex or openrouter route, or the manual route.")
    images = _new_images(out_dir, start)
    if not images:
        raise ProviderError(f"agy produced no image file in {out_dir} (exit {r.returncode}). {r.stderr[-300:]}".strip())
    return images

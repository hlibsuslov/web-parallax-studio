"""Image generation through another locally logged-in agent CLI: Codex (`codex exec`) or Antigravity (`agy -p`).

Both bill the user's subscription instead of an API key. Neither offers pixel-locked layer
decomposition, so they serve `image` / `element` / `views` jobs. A result counts only when a real
image file appears on disk; what the agent claims in text is ignored.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from pathlib import Path

from ..util import SAFE_ID, ref_file, safe_argv
from .gemini import ProviderError

IMAGE_EXTS = {".png", ".webp", ".jpg", ".jpeg"}
TIMEOUT_S = 900


def find_codex() -> str | None:
    return shutil.which("codex") or shutil.which("codex.exe") or shutil.which("codex.cmd")


def find_agy() -> str | None:
    found = shutil.which("agy") or shutil.which("agy.exe")
    if found:
        return found
    for cand in (Path(os.environ.get("LOCALAPPDATA", "")) / "agy" / "bin" / "agy.exe", Path.home() / ".local" / "bin" / "agy"):
        if cand.is_file():
            return str(cand)
    return None


def brief(job: dict, out_name: str) -> str:
    transparent = job.get("background") == "transparent"
    lines = [
        "Generate exactly one image with your built-in image generation tool.",
        "Do not write code, SVG, HTML or canvas drawings, and never substitute a placeholder.",
        "",
        job["prompt"],
        "",
        f"Aspect ratio: {job.get('aspect_ratio', '1:1')}. Highest resolution available.",
    ]
    if transparent:
        lines.append("Background: real transparent PNG alpha. If transparency is impossible, use one flat pure "
                     "#FF00FF magenta background with no shadow on it, so it can be keyed out.")
    if job.get("refs"):
        lines.append("The attached images are style and identity references: match them.")
    lines.append(f"Save the result as {out_name} if you can choose the file name.")
    return "\n".join(lines)


def _new_images(folder: Path, since: float) -> list[Path]:
    if not folder.is_dir():
        return []
    files = [p for p in folder.rglob("*") if p.suffix.lower() in IMAGE_EXTS and p.stat().st_mtime >= since - 2]
    return sorted(files, key=lambda p: p.stat().st_mtime)


def run_codex(job: dict, task_dir: Path) -> list[Path]:
    exe = find_codex()
    if not exe:
        raise ProviderError("codex CLI not found.")
    out_name = Path(job["outputs"][0]).name
    cmd = [exe, "exec", "--json", "--skip-git-repo-check", "-s", "read-only", "-C", str(task_dir)]
    for ref in job.get("refs", []):
        cmd += ["-i", str(ref_file(task_dir, ref))]
    cmd.append("-")
    start = time.time()
    r = subprocess.run(safe_argv(cmd), input=brief(job, out_name), capture_output=True, text=True, encoding="utf-8",
                       timeout=TIMEOUT_S)
    thread_id = None
    for line in r.stdout.splitlines():
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        if ev.get("type") == "thread.started":
            thread_id = ev.get("thread_id")
    codex_home = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex"))
    folder = codex_home / "generated_images" / (thread_id or "")
    images = _new_images(folder, start) if thread_id else []
    if not images:
        raise ProviderError(f"Codex produced no image file (exit {r.returncode}). {r.stderr[-300:]}".strip())
    return images


def run_agy(job: dict, task_dir: Path) -> list[Path]:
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
    images = _new_images(out_dir, start)
    if not images:
        raise ProviderError(f"agy produced no image file in {out_dir} (exit {r.returncode}). {r.stderr[-300:]}".strip())
    return images

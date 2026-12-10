"""Which host agent runs this skill, which image routes exist, which tools are missing.

Prints names of environment variables only, never their values.
"""

from __future__ import annotations

import importlib.util
import os
import shutil
import subprocess

from .providers import cli_agents, gemini


def detect_host() -> str:
    env = os.environ
    if env.get("ANTIGRAVITY_AGENT") or env.get("ANTIGRAVITY_TRAJECTORY_ID"):
        return "antigravity"
    if env.get("CLAUDECODE") == "1" or env.get("CLAUDE_CODE_ENTRYPOINT"):
        return "claude-code"
    if any(k.startswith("CODEX_") and k != "CODEX_HOME" for k in env):
        return "codex"
    if env.get("CURSOR_TRACE_ID") or env.get("CURSOR_AGENT"):
        return "cursor"
    return "unknown"


def _codex_logged_in(exe: str) -> bool:
    try:
        return subprocess.run([exe, "login", "status"], capture_output=True, timeout=20).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def providers(host: str) -> list[dict]:
    key_var = next((v for v in gemini.KEY_VARS if os.environ.get(v)), None)
    gcloud = shutil.which("gcloud") or shutil.which("gcloud.cmd")
    agy = cli_agents.find_agy()
    codex = cli_agents.find_codex()
    full = ["image", "decompose", "layer", "element", "depth", "upscale", "svg"]
    return [
        {"id": "antigravity-host", "available": host == "antigravity", "how": "the host's built-in image generator",
         "can": ["image", "layer", "element", "depth"], "cost": "Antigravity plan quota",
         "quality": "high; reported 1K max, one image per call"},
        {"id": "gemini", "available": bool(key_var), "how": f"Gemini API, key in {key_var}" if key_var else
         "needs GEMINI_API_KEY (paid tier)", "can": full, "cost": "about $0.05 (2K) / $0.11 (4K) per image",
         "quality": "highest: native layer decomposition, up to 8K, depth maps"},
        {"id": "openrouter", "available": bool(os.environ.get("OPENROUTER_API_KEY")),
         "how": "OpenRouter chat completions, key in OPENROUTER_API_KEY" if os.environ.get("OPENROUTER_API_KEY")
         else "needs OPENROUTER_API_KEY", "can": ["image", "decompose", "layer", "element", "depth", "upscale"],
         "cost": "OpenRouter credits, Google price plus fee", "quality": "same model as gemini; no svg_layering"},
        {"id": "vertex", "available": bool(os.environ.get("GOOGLE_CLOUD_PROJECT") and gcloud),
         "how": "Vertex AI generateContent via gcloud ADC", "can": full, "cost": "Google Cloud billing",
         "quality": "same model as gemini"},
        {"id": "agy", "available": bool(agy), "how": "Antigravity CLI headless `agy -p` (experimental)",
         "can": ["image", "layer", "element", "depth"], "cost": "Antigravity plan quota",
         "quality": "as antigravity-host, but the subagent may rewrite prompts and headless runs can hang"},
        {"id": "codex", "available": bool(codex) and _codex_logged_in(codex),
         "how": "Codex CLI built-in image generation", "can": ["image", "element"], "cost": "ChatGPT plan quota",
         "quality": "good single images; no pixel-locked layers; transparency may need keying"},
        {"id": "manual", "available": True, "how": "prompts.md for Antigravity / Gemini app / AI Studio, then `collect`",
         "can": full, "cost": "free tiers of those apps", "quality": "depends on the app; Gemini app is 2K max"},
    ]


def recommend(host: str, provs: list[dict]) -> tuple[str, str | None]:
    avail = {p["id"] for p in provs if p["available"]}
    paid = next((p for p in ("gemini", "vertex", "openrouter") if p in avail), None)
    if host == "antigravity":
        if paid:
            return "antigravity-host", ("Generate inside Antigravity (plan quota, about 1K) or through the "
                                        f"{paid} API (paid, 2K-4K, native one-call layer decomposition)?")
        return "antigravity-host", None
    if paid and "agy" in avail:
        return paid, ("Antigravity is installed. Route images through it (plan quota, experimental headless, "
                      f"about 1K) or through the {paid} API (paid, 2K-4K, native layers)?")
    if paid:
        return paid, None
    if "agy" in avail:
        return "agy", ("Only the experimental Antigravity CLI route is set up. Use it, or open this task in "
                       "Antigravity / add a GEMINI_API_KEY for the highest quality?")
    if "codex" in avail:
        return "codex", ("Codex can make single images and cut-outs but not pixel-locked parallax layers. "
                         "Use Codex for elements, and the manual route (prompts.md) or a GEMINI_API_KEY for scenes?")
    return "manual", ("No image route is configured. Add a GEMINI_API_KEY (best quality), open the task in "
                      "Antigravity, or use the manual route with prompts.md?")


def tools() -> dict:
    def has(mod: str) -> bool:
        return importlib.util.find_spec(mod) is not None

    from PIL import features

    return {
        "python": {"pillow_avif": features.check("avif"), "pillow_webp": features.check("webp"),
                   "numpy": has("numpy"), "vtracer": has("vtracer"), "resvg_py": has("resvg_py"),
                   "opencv": has("cv2")},
        "ffmpeg": bool(shutil.which("ffmpeg")),
        "npx": bool(shutil.which("npx") or shutil.which("npx.cmd")),
    }


def run() -> dict:
    host = detect_host()
    provs = providers(host)
    best, question = recommend(host, provs)
    t = tools()
    missing = [k for k in ("vtracer", "resvg_py") if not t["python"][k]]
    return {
        "host": host,
        "providers": provs,
        "recommended": best,
        "ask_user": question,
        "tools": t,
        "notes": [f"pip install {' '.join('resvg-py' if m == 'resvg_py' else m for m in missing)} enables SVG output"] if missing else [],
    }

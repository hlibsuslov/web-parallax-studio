"""Which agent runs this skill, which Nano Banana 3 routes exist, which tools are missing.

The agent (Claude Code, Codex, Antigravity, ...) plans, prompts, runs scripts and integrates; it never
generates images. Every image comes from Nano Banana 3 through one of the routes below.
Prints names of environment variables only, never their values.
"""

from __future__ import annotations

import importlib.util
import os
import shutil

from .providers import GEMINI_MODEL, MODEL_CHECK, MODEL_NAME, OPENROUTER_MODEL, agy, gemini

FULL = ["image", "decompose", "layer", "element", "depth"]
PER_CALL = ["image", "layer", "element", "depth"]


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


def _gcloud() -> str | None:
    return shutil.which("gcloud") or shutil.which("gcloud.cmd")


def route_problem(route: str) -> str | None:
    """Why a scripted route cannot run here, or None when it is set up."""
    if route == "gemini":
        return None if gemini.api_key() else "no GEMINI_API_KEY (or GOOGLE_API_KEY) in the environment"
    if route == "openrouter":
        return None if os.environ.get("OPENROUTER_API_KEY") else "no OPENROUTER_API_KEY in the environment"
    if route == "vertex":
        if not os.environ.get("GOOGLE_CLOUD_PROJECT"):
            return "GOOGLE_CLOUD_PROJECT is not set"
        return None if _gcloud() else "gcloud CLI not found"
    if route == "agy":
        return None if agy.find_agy() else "Antigravity CLI `agy` not found"
    return f"unknown route {route}"


def providers(host: str) -> list[dict]:
    key_var = next((v for v in gemini.KEY_VARS if os.environ.get(v)), None)

    def route(id_: str, available: bool, how: str, can: list[str], cost: str, notes: str) -> dict:
        model_id = OPENROUTER_MODEL if id_ == "openrouter" else GEMINI_MODEL
        return {"id": id_, "available": available, "how": how, "model": f"{MODEL_NAME} ({model_id})",
                "model_check": MODEL_CHECK[id_], "can": can, "cost": cost, "notes": notes}

    return [
        route("antigravity-host", host == "antigravity", "the host's built-in image generator, then `collect`",
              PER_CALL, "Antigravity plan quota",
              "one image per call, about 1K; the user confirms the generator is Nano Banana 3"),
        route("gemini", not route_problem("gemini"), f"Gemini API, key in {key_var}" if key_var else
              "needs GEMINI_API_KEY (paid tier)", FULL, "about $0.05 (2K) / $0.11 (4K) per image",
              "highest control: one-call layer decomposition, native alpha, up to 8K"),
        route("openrouter", not route_problem("openrouter"), "OpenRouter chat completions, key in OPENROUTER_API_KEY"
              if not route_problem("openrouter") else "needs OPENROUTER_API_KEY", FULL,
              "OpenRouter credits, Google price plus fee",
              "verified end to end: one-call decomposition, native alpha, depth map; every response is model-checked"),
        route("vertex", not route_problem("vertex"), "Vertex AI generateContent via gcloud ADC (global location)",
              FULL, "Google Cloud billing", "same model and parameters as gemini; not yet run end to end here"),
        route("agy", not route_problem("agy"), "Antigravity CLI headless `agy -p` (experimental)", PER_CALL,
              "Antigravity plan quota",
              "the scripts cannot see the model; needs the user's confirmation and --allow-agent-cli"),
        route("manual", True, "prompts.md in AI Studio (model gemini-nano-banana-3 selected) or another interface "
              "that shows Nano Banana 3, then `collect`", FULL, "free tiers of those interfaces",
              "the user confirms the interface used Nano Banana 3"),
    ]


ATTEST = (f"The scripts cannot see which model the {{where}} uses. This skill works only with {MODEL_NAME}: "
          f"confirm that it generates with {MODEL_NAME} ({GEMINI_MODEL}) before any image is made.")


def recommend(host: str, provs: list[dict]) -> tuple[str, str | None]:
    avail = {p["id"] for p in provs if p["available"]}
    paid = next((p for p in ("gemini", "openrouter", "vertex") if p in avail), None)
    if host == "antigravity":
        attest = ATTEST.format(where="Antigravity image generator")
        if paid:
            return "antigravity-host", (f"Generate inside Antigravity (plan quota, about 1K) or through the {paid} API "
                                        f"(paid, 2K-4K, one-call layer decomposition, model checked by the scripts)? "
                                        f"For Antigravity: {attest}")
        return "antigravity-host", attest
    if paid and "agy" in avail:
        return paid, ("Antigravity is installed. Route images through it (plan quota, experimental headless, about "
                      f"1K, {ATTEST.format(where='Antigravity CLI')}) or through the {paid} API "
                      "(paid, 2K-4K, model checked by the scripts)?")
    if paid:
        return paid, None
    if "agy" in avail:
        return "agy", ("Only the experimental Antigravity CLI route is set up. "
                       + ATTEST.format(where="Antigravity CLI")
                       + " Or add GEMINI_API_KEY / OPENROUTER_API_KEY for a route the scripts verify.")
    return "manual", (f"No {MODEL_NAME} route is configured. Add GEMINI_API_KEY or OPENROUTER_API_KEY to your "
                      f"environment (best quality, model checked by the scripts), or use the manual route: paste "
                      f"prompts.md into AI Studio with {GEMINI_MODEL} selected. Which one?")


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
        "image_model": f"{MODEL_NAME} ({GEMINI_MODEL}); the only image model this skill uses",
        "providers": provs,
        "recommended": best,
        "ask_user": question,
        "tools": t,
        "notes": [f"pip install {' '.join('resvg-py' if m == 'resvg_py' else m for m in missing)} enables SVG output"] if missing else [],
    }

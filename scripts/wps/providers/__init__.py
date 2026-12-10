"""Access routes to one image model: Google's Nano Banana 3.

Routes differ in transport, price and limits, never in the model. The model ids are pinned here; no
environment variable, plan field or job field can change them, and nothing falls back to another
generator. The agent that runs the skill (Claude Code, Codex, Antigravity, ...) never makes images itself.
"""

from __future__ import annotations

import re

MODEL_NAME = "Nano Banana 3"
GEMINI_MODEL = "gemini-nano-banana-3"             # Gemini API (Interactions) and Vertex AI
OPENROUTER_MODEL = "google/gemini-nano-banana-3"  # OpenRouter; its canonical slug adds a date suffix

# Routes the scripts drive (`run --provider`), and routes where a person or the host agent generates
# and `collect` adopts the files.
SCRIPTED_ROUTES = ("gemini", "vertex", "openrouter", "agy")
COLLECT_ROUTES = ("antigravity-host", "manual")

# How each route ties a result to the model.
#   response  - the API reports which model answered, and it must be Nano Banana 3
#   request   - the pinned model id is addressed directly at Google; checked against the response
#               whenever it names a model
#   attested  - another tool generates; the user confirmed it uses Nano Banana 3 before the run
MODEL_CHECK = {"gemini": "request", "vertex": "request", "openrouter": "response",
               "agy": "attested", "antigravity-host": "attested", "manual": "attested"}


def is_nano_banana_3(reported: str | None, expected: str) -> bool:
    """True when a model id reported by an API is the pinned one, optionally with a version suffix
    (`-20261208`, `-001`) or a resource prefix (`models/`, `publishers/google/models/`)."""
    if not reported:
        return False
    name = reported.rsplit("/models/", 1)[-1].removeprefix("models/")
    base = expected.rsplit("/", 1)[-1] if "/" not in name else expected
    return re.fullmatch(re.escape(base) + r"(-\d{3}|-\d{8})?", name) is not None


def provenance(route: str, model_id: str | None = None) -> dict:
    return {"model": MODEL_NAME, "model_id": model_id or (OPENROUTER_MODEL if route == "openrouter" else GEMINI_MODEL),
            "route": route, "check": MODEL_CHECK[route]}

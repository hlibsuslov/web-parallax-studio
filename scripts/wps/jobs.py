"""Run jobs through a scripted provider, or collect files produced in Antigravity / by hand."""

from __future__ import annotations

import io
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image

from . import imaging
from .providers import cli_agents, gemini, openrouter
from .providers.gemini import ProviderError
from .util import MAX_PIXELS, read_json, save_rgba, write_json

# What each scripted provider can do with quality. The rest goes through another route.
CAPABILITIES = {
    "gemini": {"image", "decompose", "layer", "element", "depth", "upscale", "svg"},
    "vertex": {"image", "decompose", "layer", "element", "depth", "upscale", "svg"},
    "openrouter": {"image", "decompose", "layer", "element", "depth", "upscale"},
    "agy": {"image", "layer", "element", "depth"},
    "codex": {"image", "element"},
}
MAX_PARALLEL = 3


class QuotaStop(Exception):
    pass


def canvas_size(task_dir: Path) -> tuple[int, int] | None:
    src = task_dir / "original_clean.png"
    if not src.is_file():
        return None
    with Image.open(src) as im:
        return im.size


def normalize(job: dict, img: Image.Image, task_dir: Path, out_rel: str) -> dict:
    """Make one produced file usable: PNG, RGBA, canvas size, real transparency where expected."""
    arr = imaging.to_rgba_array(img)
    notes = []
    transparent_wanted = job.get("background") == "transparent" or (
        job["kind"] == "decompose" and out_rel != job["outputs"][0])
    if transparent_wanted and arr[..., 3].min() > 0.99:
        if imaging.looks_like_fake_checkerboard(arr[..., :3]):
            return {"ok": False, "error": "model painted a checkerboard instead of transparency; regenerate"}
        key = imaging.border_color(arr[..., :3])
        if key is None:
            return {"ok": False, "error": "expected transparency but got an opaque image with no flat background"}
        arr = imaging.key_out(arr[..., :3], key)
        notes.append(f"keyed out flat background {np.round(key * 255).astype(int).tolist()}")
    if job["kind"] in ("decompose", "layer", "depth") and (size := canvas_size(task_dir)):
        src_ratio, got_ratio = size[0] / size[1], arr.shape[1] / arr.shape[0]
        if abs(src_ratio - got_ratio) / src_ratio > 0.01:
            notes.append(f"aspect drift {got_ratio:.3f} vs {src_ratio:.3f}: check alignment in verify")
        arr = imaging.resize_to(arr, size)
    if job["kind"] == "depth":
        grey = arr[..., :3].mean(axis=2, keepdims=True)
        arr = np.dstack([grey, grey, grey, np.ones_like(grey)])
    arr = imaging.clean_trace_alpha(arr)
    target = (task_dir / out_rel).resolve()
    if task_dir.resolve() not in target.parents:
        return {"ok": False, "error": f"output path escapes the task folder: {out_rel}"}
    save_rgba(arr, target)
    (target.parent / "_raw" / target.name).unlink(missing_ok=True)  # a new layer replaces the stabilize backup
    return {"ok": True, "notes": notes}


def _open(data: bytes | Path) -> Image.Image:
    im = Image.open(io.BytesIO(data) if isinstance(data, bytes) else data)
    if im.size[0] * im.size[1] > MAX_PIXELS:  # checked from the header, before any pixels are decoded
        raise ProviderError(f"image of {im.size[0]}x{im.size[1]} exceeds the pixel budget")
    return im


def store(job: dict, produced: list, task_dir: Path) -> None:
    outs = job["outputs"]
    if job["kind"] == "decompose":
        if len(produced) != len(outs):
            for k, item in enumerate(produced):
                _open(item).save(task_dir / "layers" / f"_returned_{k}.png")
            raise ProviderError(f"expected {len(outs)} layers, got {len(produced)} (saved as layers/_returned_*.png); "
                                "falling back to the per-layer route")
        pairs = list(zip(outs, produced))
    else:
        pairs = [(outs[0], produced[-1])]  # the last image is the final one
    results = []
    for rel, item in pairs:
        res = normalize(job, _open(item), task_dir, rel)
        if not res["ok"]:
            raise ProviderError(f"{rel}: {res['error']}")
        results.extend(res["notes"])
    job["notes"] = results


def execute(job: dict, task_dir: Path, provider: str) -> None:
    if provider in ("gemini", "vertex"):
        images = gemini.run(job, task_dir, backend=provider)
        store(job, [data for _, data in images], task_dir)
    elif provider == "openrouter":
        images, usage = openrouter.run(job, task_dir)
        store(job, [data for _, data in images], task_dir)
        if usage.get("cost") is not None:
            job["cost_usd"] = usage["cost"]
    elif provider == "codex":
        store(job, cli_agents.run_codex(job, task_dir), task_dir)
    elif provider == "agy":
        store(job, cli_agents.run_agy(job, task_dir), task_dir)
    else:
        raise ProviderError(f"unknown provider {provider}")


def select(jobs: list[dict], provider: str, only: set[str] | None) -> list[dict]:
    caps = CAPABILITIES[provider]
    chosen = []
    api_route = "decompose" in caps
    for j in jobs:
        explicit = bool(only) and j["id"] in only
        if only and not explicit:
            continue
        if not explicit and j.get("route") == ("per-layer" if api_route else "api"):
            continue
        if j["kind"] not in caps:
            if j["status"] != "done":
                j["status"], j["error"] = "skipped", f"{provider} cannot do '{j['kind']}' with quality; use another route"
            continue
        chosen.append(j)
    return chosen


def run(task_dir: Path, provider: str, only: set[str] | None = None, force: bool = False,
        allow_agent_cli: bool = False) -> dict:
    if provider == "agy" and not allow_agent_cli:
        raise ProviderError("the agy route starts an unsandboxed Antigravity agent; it needs explicit consent "
                            "(--allow-agent-cli)")
    data = read_json(task_dir / "jobs.json")
    jobs = data["jobs"]
    by_id = {j["id"]: j for j in jobs}
    todo = [j for j in select(jobs, provider, only) if force or j["status"] != "done"]
    stop: list[str] = []

    def one(job: dict) -> None:
        if stop:
            return
        try:
            execute(job, task_dir, provider)
            job["status"] = "done"
            job.pop("error", None)
        except ProviderError as e:
            job["status"], job["error"] = "failed", str(e)
            if e.quota:
                stop.append(job["id"])
        except Exception as e:  # keep other jobs' results; report this one
            job["status"], job["error"] = "failed", f"{type(e).__name__}: {e}"

    pending = list(todo)
    with ThreadPoolExecutor(MAX_PARALLEL) as pool:
        while pending and not stop:
            ready = [j for j in pending if all(by_id.get(d, {}).get("status") == "done" for d in j.get("depends_on", []))]
            if not ready:
                for j in pending:
                    j["status"], j["error"] = "blocked", "a dependency failed"
                break
            batch = ready[:MAX_PARALLEL]
            list(pool.map(one, batch))
            pending = [j for j in pending if j not in batch]
            write_json(task_dir / "jobs.json", data)

    # A failed one-call decomposition falls back to the per-layer route of the same provider.
    dec = by_id.get("decompose")
    if dec and dec in todo and dec["status"] == "failed" and not stop:
        for j in jobs:
            if j.get("route") == "per-layer":
                j["status"] = "pending"
                one(j)
    write_json(task_dir / "jobs.json", data)
    return summary(data, stopped_on_quota=bool(stop))


def collect(task_dir: Path) -> dict:
    """Validate and normalise files that Antigravity or a person saved into the task folder."""
    data = read_json(task_dir / "jobs.json")
    for job in data["jobs"]:
        if job["status"] == "done":
            continue
        present = [o for o in job["outputs"] if (task_dir / o).is_file()]
        if len(present) != len(job["outputs"]):
            continue
        try:
            notes = []
            for rel in job["outputs"]:
                with _open(task_dir / rel) as im:
                    im.load()
                    res = normalize(job, im.copy(), task_dir, rel)
                if not res["ok"]:
                    raise ProviderError(f"{rel}: {res['error']}")
                notes += res["notes"]
            job["status"], job["notes"] = "done", notes
            job.pop("error", None)
        except ProviderError as e:
            job["status"], job["error"] = "failed", str(e)
    write_json(task_dir / "jobs.json", data)
    return summary(data)


def complete(jobs: list[dict]) -> bool:
    """Every plain job done, and the scene layers made by either route."""
    plain = [j for j in jobs if not j.get("route")]
    api = [j for j in jobs if j.get("route") == "api"]
    per_layer = [j for j in jobs if j.get("route") == "per-layer"]
    layers_ok = not api or any(j["status"] == "done" for j in api) or all(j["status"] == "done" for j in per_layer)
    return all(j["status"] == "done" for j in plain) and layers_ok


def summary(data: dict, stopped_on_quota: bool = False) -> dict:
    jobs = data["jobs"]
    return {
        "ok": complete(jobs),
        "stopped_on_quota": stopped_on_quota,
        "jobs": [{k: j[k] for k in ("id", "kind", "status", "error", "notes", "outputs") if j.get(k)} for j in jobs],
    }

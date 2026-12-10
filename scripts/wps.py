#!/usr/bin/env python3
"""web-parallax-studio CLI. Every command prints one JSON object.

  doctor                         host agent, image routes, missing tools
  init      --name N [--image F] create a task folder (from an image, or empty for a brief)
  analyze   --project P --task T read the project's design into design_context.json + refs/
  plan      --task T             plan.json -> jobs.json + prompts.md
  run       --task T --provider gemini|vertex|openrouter|agy [--only id,..] [--force]
  collect   --task T --route antigravity-host|manual   adopt files made in Antigravity or by hand

Every image comes from Nano Banana 3; the routes are ways to reach it, never other models.
  verify    --task T             QA numbers + contact sheets
  stabilize --task T             lock layers to the source where they drifted
  export    --task T [--dest D] [--runtime-dest R] [--react] [--depth-source model|layers]
  preview   --task T             preview.html next to the export
  video     --config C           MP4 render (upstream renderer)
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from wps.util import emit  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="wps.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("doctor")
    p = sub.add_parser("init")
    p.add_argument("--name", required=True, help="kebab-case scene name; also the export folder name")
    p.add_argument("--image")
    p.add_argument("--base-dir", default="./parallax-tasks")
    p.add_argument("--timestamp")
    p = sub.add_parser("analyze")
    p.add_argument("--project", default=".")
    p.add_argument("--task")
    p.add_argument("--refs", type=int, default=4)
    for name in ("plan", "verify", "stabilize", "preview"):
        sub.add_parser(name).add_argument("--task", required=True)
    p = sub.add_parser("collect")
    p.add_argument("--task", required=True)
    p.add_argument("--route", required=True, help="where the files were made: antigravity-host or manual")
    p = sub.add_parser("run")
    p.add_argument("--task", required=True)
    p.add_argument("--provider", required=True, help="a Nano Banana 3 route: gemini, vertex, openrouter or agy")
    p.add_argument("--only", help="comma-separated job ids")
    p.add_argument("--force", action="store_true")
    p.add_argument("--allow-agent-cli", action="store_true",
                   help="required for --provider agy: it starts a full agent without a sandbox flag, and the "
                        "user has confirmed it generates with Nano Banana 3")
    p = sub.add_parser("export")
    p.add_argument("--task", required=True)
    p.add_argument("--dest")
    p.add_argument("--runtime-dest")
    p.add_argument("--react", action="store_true")
    p.add_argument("--depth-source", choices=["model", "layers"], default="model")
    sub.add_parser("video").add_argument("--config", required=True)
    a = ap.parse_args(argv)
    from wps.plan import PlanError
    from wps.providers.gemini import ProviderError
    from wps.util import UnsafeInput

    try:
        res = dispatch(a)
    except (PlanError, ProviderError, UnsafeInput) as e:
        emit({"ok": False, "error": str(e)})
        return 2
    except SystemExit as e:  # refusals raised deep in the pipeline carry their reason as text
        if isinstance(e.code, int) or e.code is None:
            raise
        emit({"ok": False, "error": str(e.code)})
        return 2
    if res is None:
        return 0
    emit(res)
    return 0 if res.get("ok", True) else 1


def dispatch(a: argparse.Namespace) -> dict | None:
    task = Path(a.task).resolve() if getattr(a, "task", None) else None
    if a.cmd == "doctor":
        from wps import doctor
        return doctor.run()
    if a.cmd == "init":
        from wps import task as t
        return t.init_task(Path(a.base_dir), Path(a.image) if a.image else None, a.name, a.timestamp)
    if a.cmd == "analyze":
        from wps import design
        return design.analyze(Path(a.project), task, a.refs)
    if a.cmd == "plan":
        from wps import plan
        return plan.build(task)
    if a.cmd == "run":
        from wps import jobs
        return jobs.run(task, a.provider, set(a.only.split(",")) if a.only else None, a.force, a.allow_agent_cli)
    if a.cmd == "collect":
        from wps import jobs
        return jobs.collect(task, a.route)
    if a.cmd == "verify":
        from wps import verify
        return verify.report(task)
    if a.cmd == "stabilize":
        from wps import verify
        return verify.stabilize(task)
    if a.cmd == "export":
        from wps import export
        return export.export(task, Path(a.dest) if a.dest else None, a.depth_source,
                             Path(a.runtime_dest) if a.runtime_dest else None, a.react)
    if a.cmd == "preview":
        from wps import preview
        return preview.write(task)
    from wps import video
    video.render_from_config(Path(a.config).resolve())
    return None


if __name__ == "__main__":
    sys.exit(main())

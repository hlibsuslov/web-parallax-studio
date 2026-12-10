# web-parallax-studio

Notes for coding agents working on this repository.

## What this is
A distributable Agent Skill (the repo root is the skill folder: `SKILL.md`, `scripts/`, `references/`,
`runtime/`). Fork of `maobao-ai/banana3-25d-parallax` (remote `upstream`), MIT.

## Stack
Python 3.10+ CLI (`scripts/wps.py`, package `scripts/wps/`): Pillow, numpy, vtracer, resvg-py; providers use
urllib only. Runtime: one dependency-free ES module web component plus a React wrapper.

## Commands
- Dev setup: `py -3 -m venv .venv && .venv/Scripts/python -m pip install -r requirements.txt`
- Tests: `.venv/Scripts/python -W ignore -m unittest discover -s tests`
- Browser check: build a demo with `tests/helpers.py`, `wps.py preview`, serve `<task>/web`, open `preview.html`.
- After each finished step: commit, and add a HANDOFF.md entry on top (Done / Next / Open questions / Who and when).

## Conventions
- Everything shipped is English only.
- Every CLI command prints one JSON object; non-zero exit when `ok` is false.
- Keys come from the environment and are never printed; `doctor` reports variable names only.
- `SKILL.md` stays short (steps with completion criteria); details go to `references/`.
- Keep upstream attribution in `LICENSE` and `README.md`.

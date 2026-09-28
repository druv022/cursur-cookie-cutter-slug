#!/usr/bin/env python3
"""Render the committed Archify diagram into README.md and docs/ARCHITECTURE.md.

The Cursor skill writes docs/diagrams/runtime.architecture.json. This script
runs the vendored Archify CLI, which needs Node.js and no model API key.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import tempfile
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

MARKER_START = "<!-- archify:runtime:start -->"
MARKER_END = "<!-- archify:runtime:end -->"
SKIP_CI_TOKEN = "[skip ci]"
SKIP_EXIT = 10
DIAGRAM_JSON = Path("docs/diagrams/runtime.architecture.json")
DIAGRAM_HTML = Path("docs/diagrams/runtime.html")
DIAGRAM_PNG = Path("docs/diagrams/runtime.png")
README_PATH = Path("README.md")
ARCHITECTURE_PATH = Path("docs/ARCHITECTURE.md")
ARCHIFY_CLI = Path(".cursor/skills/archify/bin/archify.mjs")
_ID_PATTERN = re.compile(r"^[A-Za-z][A-Za-z0-9_-]*$")
_PR_URL = re.compile(r"https://github.com/([^/]+)/([^/]+)/pull/(\d+)/?")

Fetch = Callable[[str], str]
Runner = Callable[..., subprocess.CompletedProcess[str]]


class DiagramError(RuntimeError):
    """The diagram could not be rendered or written."""


def marker_block(html_href: str, png_href: str | None) -> str:
    """Return the markdown section that sits between the diagram markers."""
    lines = [MARKER_START, ""]
    if png_href:
        lines.append(f"![Runtime architecture]({png_href})")
        lines.append("")
    lines.append(f"[Open the interactive diagram]({html_href}).")
    lines.append("")
    lines.append(MARKER_END)
    return "\n".join(lines)


def splice_markers(text: str, block: str) -> str:
    """Replace the marker region, including both markers, with block."""
    start = text.find(MARKER_START)
    end = text.find(MARKER_END)
    if start < 0 or end < 0 or end < start:
        raise DiagramError("Architecture diagram markers are missing or out of order.")
    suffix = text[end + len(MARKER_END) :]
    if suffix.startswith("\n"):
        suffix = suffix[1:]
    return text[:start] + block + "\n" + suffix


def docker_enabled(value: bool | str | None) -> bool:
    """Return whether the generated project includes Docker."""
    if isinstance(value, bool):
        return value
    return str(value or "").strip().lower() in {"y", "yes", "true", "1"}


def _component_id(raw: str, fallback: str) -> str:
    candidate = raw.strip() or fallback
    if _ID_PATTERN.fullmatch(candidate):
        return candidate
    return fallback


def starter_diagram(project_name: str, project_slug: str, use_docker: bool | str | None) -> dict:
    """Describe the cookiecutter skeleton as an Archify architecture document."""
    name = " ".join((project_name or "").split()) or "Application"
    slug = _component_id(project_slug, "app")
    components = [
        {
            "id": "tests",
            "type": "external",
            "label": "Tests",
            "sublabel": "tests/",
            "pos": [40, 180],
            "size": [150, 64],
        },
        {
            "id": "app",
            "type": "backend",
            "label": name[:48],
            "sublabel": f"src/{slug}/main.py",
            "pos": [280, 180],
            "size": [180, 64],
        },
    ]
    connections = [
        {
            "id": "tests-to-app",
            "from": "tests",
            "to": "app",
            "label": "exercises",
            "route": "auto",
        }
    ]
    if docker_enabled(use_docker):
        components.append(
            {
                "id": "docker",
                "type": "cloud",
                "label": "Docker",
                "sublabel": "Dockerfile",
                "pos": [540, 180],
                "size": [150, 64],
            }
        )
        connections.append(
            {
                "id": "docker-to-app",
                "from": "docker",
                "to": "app",
                "label": "runs",
                "route": "auto",
            }
        )
    return {
        "schema_version": 1,
        "diagram_type": "architecture",
        "meta": {
            "title": f"{name} runtime",
            "output": DIAGRAM_HTML.as_posix(),
            "quality_profile": "standard",
        },
        "components": components,
        "connections": connections,
    }


def write_starter_if_missing(
    path: Path,
    project_name: str,
    project_slug: str,
    use_docker: bool | str | None,
) -> bool:
    """Write the starter diagram when path is absent. Return True if written."""
    if path.exists():
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    document = starter_diagram(project_name, project_slug, use_docker)
    path.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
    return True


def relative_href(from_markdown: Path, target: Path) -> str:
    """Return a POSIX relative link from a markdown file to target."""
    return Path(os.path.relpath(target, start=from_markdown.parent)).as_posix()


def default_fetch(url: str) -> str:
    """GET url and return the response body as text."""
    request = urllib.request.Request(url)
    token = os.environ.get("DIAGRAM_PUSH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if token and "api.github.com" in url:
        request.add_header("Authorization", f"Bearer {token}")
        request.add_header("Accept", "application/vnd.github+json")
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read().decode("utf-8")


def github_pr_base(pull_url: str, fetch: Fetch) -> str | None:
    """Return the base branch of a GitHub pull request URL."""
    match = _PR_URL.fullmatch(pull_url.strip())
    if match is None:
        return None
    org, repo, number = match.groups()
    payload = json.loads(fetch(f"https://api.github.com/repos/{org}/{repo}/pulls/{number}"))
    base = payload.get("base") or {}
    ref = base.get("ref")
    if not isinstance(ref, str) or not ref:
        return None
    return ref


def _commit_message(env: Mapping[str, str]) -> str:
    return env.get("ARCHIFY_COMMIT_MESSAGE", "") or env.get("CI_COMMIT_MESSAGE", "")


def ci_should_refresh(env: Mapping[str, str], fetch: Fetch = default_fetch) -> bool:
    """Return whether this process is a main push, an MR into main, or a local run."""
    if SKIP_CI_TOKEN in _commit_message(env):
        return False
    if env.get("GITHUB_EVENT_NAME") == "pull_request":
        return env.get("GITHUB_BASE_REF") == "main"
    if env.get("GITHUB_EVENT_NAME") == "push":
        return env.get("GITHUB_REF") == "refs/heads/main"
    if env.get("GITLAB_CI"):
        if env.get("CI_PIPELINE_SOURCE") == "merge_request_event":
            return env.get("CI_MERGE_REQUEST_TARGET_BRANCH_NAME") == "main"
        if env.get("CI_PIPELINE_SOURCE") == "push":
            return env.get("CI_COMMIT_BRANCH") == "main"
        return False
    if env.get("CIRCLECI") == "true":
        pull = env.get("CIRCLE_PULL_REQUEST", "").strip()
        if pull:
            return github_pr_base(pull, fetch) == "main"
        return env.get("CIRCLE_BRANCH") == "main"
    return True


def node_binary() -> str:
    """Return the Node.js executable used to run Archify."""
    found = shutil.which("node")
    if not found:
        raise DiagramError("Node.js 18 or newer is required to render the architecture diagram.")
    return found


def archify_cli(root: Path) -> Path:
    """Return the vendored Archify CLI, or raise if the skill is missing."""
    cli = root / ARCHIFY_CLI
    if not cli.is_file():
        raise DiagramError(f"Vendored Archify CLI is missing at {ARCHIFY_CLI.as_posix()}.")
    return cli


def _run(
    runner: Runner,
    args: Sequence[str],
    *,
    cwd: Path,
) -> subprocess.CompletedProcess[str]:
    completed = runner(list(args), cwd=cwd, capture_output=True, text=True, check=False)
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "").strip()
        raise DiagramError(detail or f"Command failed: {args[0]}")
    return completed


def render_html(root: Path, source: Path, dest: Path, runner: Runner) -> None:
    """Render source to dest with the vendored Archify CLI."""
    _run(
        runner,
        [
            node_binary(),
            str(archify_cli(root)),
            "render",
            "architecture",
            str(source),
            str(dest),
            "--quality",
            "standard",
        ],
        cwd=root,
    )


def render_stable_html(root: Path, source: Path, runner: Runner) -> bytes:
    """Render twice and return the HTML only when both results match."""
    with tempfile.TemporaryDirectory() as tmp:
        first = Path(tmp) / "first.html"
        second = Path(tmp) / "second.html"
        render_html(root, source, first, runner)
        render_html(root, source, second, runner)
        first_bytes = first.read_bytes()
        if first_bytes != second.read_bytes():
            raise DiagramError("Archify render was not stable across two runs. The diagram was not updated.")
        return first_bytes


def find_dark_png(directory: Path) -> Path | None:
    """Prefer the 1440x900 dark capture under directory."""
    pngs = [path for path in directory.rglob("*.png") if "dark" in path.name]
    preferred = [path for path in pngs if "1440x900" in path.name]
    if preferred:
        return sorted(preferred)[0]
    if pngs:
        return sorted(pngs)[0]
    return None


def capture_png(root: Path, html: Path, dest: Path, runner: Runner) -> None:
    """Capture one dark viewport PNG next to dest."""
    with tempfile.TemporaryDirectory() as tmp:
        out_dir = Path(tmp)
        _run(
            runner,
            [
                node_binary(),
                str(archify_cli(root)),
                "visual-check",
                str(html),
                "--summary",
                "--out-dir",
                str(out_dir),
            ],
            cwd=root,
        )
        found = find_dark_png(out_dir)
        if found is None:
            raise DiagramError("Archify visual-check finished without a dark PNG.")
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(found, dest)


def _block_for(markdown: Path, root: Path, include_png: bool) -> str:
    html = root / DIAGRAM_HTML
    png = root / DIAGRAM_PNG
    png_href = relative_href(markdown, png) if include_png else None
    return marker_block(relative_href(markdown, html), png_href)


def update_markdown(path: Path, root: Path, include_png: bool) -> bool:
    """Splice the diagram block into path. Return True when bytes change."""
    current = path.read_text(encoding="utf-8")
    updated = splice_markers(current, _block_for(path, root, include_png))
    if updated == current:
        return False
    path.write_text(updated, encoding="utf-8")
    return True


def refresh_project(root: Path, *, require_png: bool, runner: Runner | None = None) -> None:
    """Render the committed JSON and update README.md and docs/ARCHITECTURE.md."""
    command_runner = runner or subprocess.run
    source = root / DIAGRAM_JSON
    if not source.is_file():
        raise DiagramError(f"Diagram source is missing at {DIAGRAM_JSON.as_posix()}.")
    html_bytes = render_stable_html(root, source, command_runner)
    html_path = root / DIAGRAM_HTML
    png_path = root / DIAGRAM_PNG
    html_changed = (not html_path.is_file()) or html_path.read_bytes() != html_bytes
    if html_changed:
        html_path.parent.mkdir(parents=True, exist_ok=True)
        html_path.write_bytes(html_bytes)
    need_png = require_png and (html_changed or not png_path.is_file())
    if need_png:
        capture_png(root, html_path, png_path, command_runner)
    if require_png and not png_path.is_file():
        raise DiagramError(f"Diagram PNG is missing at {DIAGRAM_PNG.as_posix()}.")
    include_png = png_path.is_file()
    for relative in (README_PATH, ARCHITECTURE_PATH):
        markdown = root / relative
        if not markdown.is_file():
            raise DiagramError(f"Documentation file is missing at {relative.as_posix()}.")
        update_markdown(markdown, root, include_png)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", type=Path, default=Path.cwd())
    parser.add_argument("--init-only", action="store_true")
    parser.add_argument("--check-trigger", action="store_true")
    parser.add_argument("--require-png", action="store_true")
    parser.add_argument("--project-name", default=os.environ.get("ARCHIFY_PROJECT_NAME", "Application"))
    parser.add_argument("--project-slug", default=os.environ.get("ARCHIFY_PROJECT_SLUG", "app"))
    parser.add_argument("--use-docker", default=os.environ.get("ARCHIFY_USE_DOCKER", "n"))
    return parser


def main(argv: Sequence[str] | None = None, env: Mapping[str, str] | None = None) -> int:
    """CLI entry point. Return 0 on success and 10 when this pipeline should skip."""
    args = _parser().parse_args(list(argv) if argv is not None else None)
    root = args.project_root.resolve()
    process_env = os.environ if env is None else env
    if args.check_trigger:
        return 0 if ci_should_refresh(process_env) else SKIP_EXIT
    if args.init_only:
        created = write_starter_if_missing(
            root / DIAGRAM_JSON,
            args.project_name,
            args.project_slug,
            args.use_docker,
        )
        print("Wrote starter diagram." if created else "Starter diagram already exists.")
        return 0
    if not ci_should_refresh(process_env):
        print("Diagram refresh does not apply to this branch.")
        return SKIP_EXIT
    try:
        refresh_project(root, require_png=args.require_png)
    except DiagramError as exc:
        print(str(exc))
        return 1
    print("Architecture diagram is current.")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())

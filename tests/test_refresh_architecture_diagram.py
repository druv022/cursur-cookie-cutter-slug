"""Unit tests for the generated-project architecture diagram refresh script."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path
import pytest

from conftest import TEMPLATE_ROOT

SCRIPT_PATH = (
    TEMPLATE_ROOT
    / "{{cookiecutter.project_slug}}"
    / "scripts"
    / "refresh_architecture_diagram.py"
)


def _load():
    """Load the template script as the refresh_architecture_diagram module."""
    spec = importlib.util.spec_from_file_location("refresh_architecture_diagram", SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["refresh_architecture_diagram"] = module
    spec.loader.exec_module(module)
    return module


diag = _load()


class _Runner:
    """Record Archify CLI calls and write the files those calls would create."""

    def __init__(
        self,
        html: bytes = b"<html>diagram</html>",
        second_html: bytes | None = None,
        returncode: int = 0,
        write_png: bool = True,
        png_name: str = ".visual-check.1440x900.dark.png",
    ) -> None:
        self.html = html
        self.second_html = second_html
        self.returncode = returncode
        self.write_png = write_png
        self.png_name = png_name
        self.renders = 0
        self.calls: list[list[str]] = []

    def __call__(self, args: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        """Pretend to execute node archify.mjs."""
        self.calls.append(args)
        if self.returncode != 0:
            return subprocess.CompletedProcess(args, self.returncode, "", "render failed")
        command = args[2]
        if command == "render":
            self.renders += 1
            body = self.second_html if self.renders == 2 and self.second_html is not None else self.html
            Path(args[5]).write_bytes(body)
        elif command == "visual-check" and self.write_png:
            destination = Path(args[6])
            destination.mkdir(parents=True, exist_ok=True)
            (destination / self.png_name).write_bytes(b"png-bytes")
        return subprocess.CompletedProcess(args, 0, "", "")


@pytest.fixture
def archify_cli(monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point tests at a CLI path the sandbox allows outside .cursor."""
    relative = Path("tools/archify.mjs")
    monkeypatch.setattr(diag, "ARCHIFY_CLI", relative)
    return relative


def _project(tmp_path: Path, cli: Path, *, png: bool = False) -> Path:
    """Create the files the refresh script expects around the markers."""
    root = tmp_path / "app"
    (root / cli).parent.mkdir(parents=True)
    (root / cli).write_text("// cli\n", encoding="utf-8")
    (root / "docs").mkdir()
    readme = (
        "# App\n\n"
        f"{diag.MARKER_START}\n\nplaceholder\n\n{diag.MARKER_END}\n\n## Next\n"
    )
    (root / "README.md").write_text(readme, encoding="utf-8")
    (root / "docs/ARCHITECTURE.md").write_text(readme, encoding="utf-8")
    source = root / diag.DIAGRAM_JSON
    source.parent.mkdir(parents=True)
    source.write_text("{}\n", encoding="utf-8")
    if png:
        (root / diag.DIAGRAM_PNG).write_bytes(b"png-bytes")
    return root


def test_marker_block_includes_png_when_present() -> None:
    """The README block includes the image and the interactive link."""
    block = diag.marker_block("docs/diagrams/runtime.html", "docs/diagrams/runtime.png")
    assert "![Runtime architecture](docs/diagrams/runtime.png)" in block
    assert "[Open the interactive diagram](docs/diagrams/runtime.html)." in block
    assert block.startswith(diag.MARKER_START)
    assert block.endswith(diag.MARKER_END)


def test_marker_block_omits_png_when_absent() -> None:
    """A missing capture keeps the HTML link and skips the image."""
    block = diag.marker_block("diagrams/runtime.html", None)
    assert "![" not in block
    assert "diagrams/runtime.html" in block


def test_splice_markers_replaces_region_and_keeps_neighbors() -> None:
    """Text before and after the markers survives a refresh."""
    original = f"before\n{diag.MARKER_START}\nold\n{diag.MARKER_END}\nafter\n"
    updated = diag.splice_markers(original, f"{diag.MARKER_START}\nnew\n{diag.MARKER_END}")
    assert updated.startswith("before\n")
    assert "new" in updated
    assert updated.endswith("after\n")
    assert "old" not in updated


@pytest.mark.parametrize(
    "text",
    ["no markers", f"{diag.MARKER_END}\n{diag.MARKER_START}", f"{diag.MARKER_START} only"],
)
def test_splice_markers_rejects_bad_marker_layout(text: str) -> None:
    """Missing or reversed markers are an error instead of a partial edit."""
    with pytest.raises(diag.DiagramError, match="markers"):
        diag.splice_markers(text, "replacement")


@pytest.mark.parametrize(
    ("value", "expected"),
    [(True, True), (False, False), ("y", True), ("YES", True), ("n", False), (None, False), ("", False)],
)
def test_docker_enabled(value: bool | str | None, expected: bool) -> None:
    """Docker is included only for affirmative template answers."""
    assert diag.docker_enabled(value) is expected


def test_starter_diagram_without_docker_uses_tests_and_app() -> None:
    """A non-Docker skeleton has the test runner and the main module."""
    document = diag.starter_diagram("  My   App  ", "my_app", "n")
    ids = [item["id"] for item in document["components"]]
    assert ids == ["tests", "app"]
    assert document["components"][1]["label"] == "My App"
    assert document["components"][1]["sublabel"] == "src/my_app/main.py"
    assert document["meta"]["output"] == "docs/diagrams/runtime.html"
    assert document["diagram_type"] == "architecture"


def test_starter_diagram_adds_docker_and_repairs_blank_names() -> None:
    """Blank names fall back, and Docker adds a node plus a run edge."""
    document = diag.starter_diagram("", "9bad", True)
    ids = [item["id"] for item in document["components"]]
    assert document["components"][1]["label"] == "Application"
    assert document["components"][1]["sublabel"] == "src/app/main.py"
    assert ids == ["tests", "app", "docker"]
    assert document["connections"][-1]["label"] == "runs"


def test_starter_diagram_truncates_long_names() -> None:
    """Component labels stay within a short display width."""
    document = diag.starter_diagram("N" * 80, "app", False)
    assert len(document["components"][1]["label"]) == 48


def test_write_starter_if_missing_writes_once(tmp_path: Path) -> None:
    """The second init leaves an authored diagram in place."""
    path = tmp_path / "docs/diagrams/runtime.architecture.json"
    assert diag.write_starter_if_missing(path, "Demo", "demo", "y") is True
    first = path.read_text(encoding="utf-8")
    assert json.loads(first)["meta"]["title"] == "Demo runtime"
    path.write_text('{"schema_version": 1}\n', encoding="utf-8")
    assert diag.write_starter_if_missing(path, "Other", "other", "n") is False
    assert path.read_text(encoding="utf-8") == '{"schema_version": 1}\n'


def test_relative_href_from_readme_and_architecture(tmp_path: Path) -> None:
    """Links are relative to the markdown file that contains them."""
    root = tmp_path / "proj"
    html = root / "docs/diagrams/runtime.html"
    assert diag.relative_href(root / "README.md", html) == "docs/diagrams/runtime.html"
    assert diag.relative_href(root / "docs/ARCHITECTURE.md", html) == "diagrams/runtime.html"


def test_default_fetch_reads_the_response_body(monkeypatch: pytest.MonkeyPatch) -> None:
    """The GitHub lookup reads the HTTP body without sending a token."""
    monkeypatch.delenv("DIAGRAM_PUSH_TOKEN", raising=False)
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)

    class _Response:
        def read(self) -> bytes:
            return b'{"base":{"ref":"main"}}'

        def __enter__(self) -> _Response:
            return self

        def __exit__(self, *_args: object) -> None:
            return None

    calls: list[object] = []

    def _open(request: object, timeout: int = 30) -> _Response:
        calls.append(request)
        assert timeout == 30
        return _Response()

    monkeypatch.setattr("refresh_architecture_diagram.urllib.request.urlopen", _open)
    assert diag.default_fetch("https://api.github.com/repos/acme/app/pulls/3") == '{"base":{"ref":"main"}}'
    assert len(calls) == 1


def test_default_fetch_sends_a_token_when_present(monkeypatch: pytest.MonkeyPatch) -> None:
    """Private pull requests can be read with a bearer token."""
    monkeypatch.setenv("DIAGRAM_PUSH_TOKEN", "secret")
    seen: dict[str, str] = {}

    class _Response:
        def read(self) -> bytes:
            return b"{}"

        def __enter__(self) -> _Response:
            return self

        def __exit__(self, *_args: object) -> None:
            return None

    def _open(request: object, timeout: int = 30) -> _Response:
        seen["auth"] = request.get_header("Authorization")  # type: ignore[attr-defined]
        seen["timeout"] = str(timeout)
        return _Response()

    monkeypatch.setattr("refresh_architecture_diagram.urllib.request.urlopen", _open)
    assert diag.default_fetch("https://api.github.com/repos/acme/app/pulls/3") == "{}"
    assert seen["auth"] == "Bearer secret"
    monkeypatch.delenv("DIAGRAM_PUSH_TOKEN", raising=False)
    monkeypatch.setenv("GITHUB_TOKEN", "github-secret")
    assert diag.default_fetch("https://example.com/file") == "{}"
    assert seen["auth"] is None


def test_github_pr_base_parses_a_pull_url() -> None:
    """A pull request URL becomes the GitHub API base ref."""
    seen: list[str] = []

    def _fetch(url: str) -> str:
        seen.append(url)
        return '{"base": {"ref": "main"}}'

    assert diag.github_pr_base("https://github.com/acme/app/pull/9", _fetch) == "main"
    assert seen == ["https://api.github.com/repos/acme/app/pulls/9"]


@pytest.mark.parametrize(
    ("url", "body"),
    [
        ("https://example.com/not-a-pr", "{}"),
        ("https://github.com/acme/app/pull/4", "{}"),
        ("https://github.com/acme/app/pull/4/", '{"base": {"ref": ""}}'),
        ("https://github.com/acme/app/pull/4", '{"base": {"ref": 1}}'),
    ],
)
def test_github_pr_base_returns_none_without_a_ref(url: str, body: str) -> None:
    """Malformed URLs and empty bases do not count as targeting main."""
    assert diag.github_pr_base(url, lambda _url: body) is None


@pytest.mark.parametrize(
    ("env", "expected"),
    [
        ({}, True),
        ({"ARCHIFY_COMMIT_MESSAGE": "docs [skip ci]"}, False),
        ({"CI_COMMIT_MESSAGE": "docs [skip ci]"}, False),
        ({"GITHUB_EVENT_NAME": "pull_request", "GITHUB_BASE_REF": "main"}, True),
        ({"GITHUB_EVENT_NAME": "pull_request", "GITHUB_BASE_REF": "develop"}, False),
        ({"GITHUB_EVENT_NAME": "push", "GITHUB_REF": "refs/heads/main"}, True),
        ({"GITHUB_EVENT_NAME": "push", "GITHUB_REF": "refs/heads/develop"}, False),
        (
            {
                "GITLAB_CI": "true",
                "CI_PIPELINE_SOURCE": "merge_request_event",
                "CI_MERGE_REQUEST_TARGET_BRANCH_NAME": "main",
            },
            True,
        ),
        (
            {
                "GITLAB_CI": "true",
                "CI_PIPELINE_SOURCE": "merge_request_event",
                "CI_MERGE_REQUEST_TARGET_BRANCH_NAME": "develop",
            },
            False,
        ),
        (
            {
                "GITLAB_CI": "true",
                "CI_PIPELINE_SOURCE": "push",
                "CI_COMMIT_BRANCH": "main",
            },
            True,
        ),
        ({"GITLAB_CI": "true", "CI_PIPELINE_SOURCE": "push", "CI_COMMIT_BRANCH": "topic"}, False),
        ({"GITLAB_CI": "true", "CI_PIPELINE_SOURCE": "schedule"}, False),
        ({"CIRCLECI": "true", "CIRCLE_BRANCH": "main"}, True),
        ({"CIRCLECI": "true", "CIRCLE_BRANCH": "topic"}, False),
        ({"CIRCLECI": "true", "CIRCLE_BRANCH": "main", "CIRCLE_PULL_REQUEST": "   "}, True),
    ],
)
def test_ci_should_refresh(env: dict[str, str], expected: bool) -> None:
    """Local runs and main-targeted pipelines refresh. Other branches do not."""
    assert diag.ci_should_refresh(env, fetch=lambda _url: "{}") is expected


def test_ci_should_refresh_circle_pull_request_uses_github_base() -> None:
    """CircleCI pull requests refresh only when GitHub says the base is main."""
    env = {
        "CIRCLECI": "true",
        "CIRCLE_BRANCH": "feature",
        "CIRCLE_PULL_REQUEST": "https://github.com/acme/app/pull/3",
    }
    assert diag.ci_should_refresh(env, fetch=lambda _url: '{"base": {"ref": "main"}}') is True
    assert diag.ci_should_refresh(env, fetch=lambda _url: '{"base": {"ref": "develop"}}') is False


def test_node_binary_reports_a_missing_runtime(monkeypatch: pytest.MonkeyPatch) -> None:
    """Rendering fails with a local install hint when node is absent."""
    monkeypatch.setattr(diag.shutil, "which", lambda _name: None)
    with pytest.raises(diag.DiagramError, match="Node.js"):
        diag.node_binary()


def test_node_binary_returns_the_executable(monkeypatch: pytest.MonkeyPatch) -> None:
    """An installed node binary is passed through to the CLI."""
    monkeypatch.setattr(diag.shutil, "which", lambda _name: "/usr/bin/node")
    assert diag.node_binary() == "/usr/bin/node"


def test_archify_cli_requires_the_vendored_file(tmp_path: Path) -> None:
    """The refresh refuses to guess an Archify install path."""
    with pytest.raises(diag.DiagramError, match="missing"):
        diag.archify_cli(tmp_path)


def test_find_dark_png_prefers_the_readme_size(tmp_path: Path) -> None:
    """The 1440 dark capture is the README image when several exist."""
    (tmp_path / "wide.dark.png").write_bytes(b"a")
    preferred = tmp_path / "shot.1440x900.dark.png"
    preferred.write_bytes(b"b")
    assert diag.find_dark_png(tmp_path) == preferred


def test_find_dark_png_falls_back_and_returns_none(tmp_path: Path) -> None:
    """Any dark PNG is usable, and no PNG is reported as missing."""
    only = tmp_path / "other.dark.png"
    only.write_bytes(b"a")
    (tmp_path / "light.png").write_bytes(b"b")
    assert diag.find_dark_png(tmp_path) == only
    empty = tmp_path / "empty"
    empty.mkdir()
    assert diag.find_dark_png(empty) is None


def test_refresh_project_writes_html_png_and_both_docs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, archify_cli: Path
) -> None:
    """A stable render updates the HTML, PNG, README, and architecture doc."""
    monkeypatch.setattr(diag, "node_binary", lambda: "node")
    root = _project(tmp_path, archify_cli)
    runner = _Runner()
    diag.refresh_project(root, require_png=True, runner=runner)
    assert (root / diag.DIAGRAM_HTML).read_bytes() == b"<html>diagram</html>"
    assert (root / diag.DIAGRAM_PNG).read_bytes() == b"png-bytes"
    readme = (root / "README.md").read_text(encoding="utf-8")
    architecture = (root / "docs/ARCHITECTURE.md").read_text(encoding="utf-8")
    assert "docs/diagrams/runtime.png" in readme
    assert "diagrams/runtime.png" in architecture
    assert "placeholder" not in readme
    assert diag.update_markdown(root / "README.md", root, True) is False
    assert any(call[2] == "visual-check" for call in runner.calls)
    diag.refresh_project(root, require_png=True, runner=runner)
    assert sum(1 for call in runner.calls if call[2] == "visual-check") == 1


def test_refresh_project_skips_png_when_not_required(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, archify_cli: Path
) -> None:
    """HTML and a link are enough when PNG capture was not requested."""
    monkeypatch.setattr(diag, "node_binary", lambda: "node")
    root = _project(tmp_path, archify_cli)
    runner = _Runner()
    diag.refresh_project(root, require_png=False, runner=runner)
    readme = (root / "README.md").read_text(encoding="utf-8")
    assert "runtime.html" in readme
    assert "![" not in readme
    assert all(call[2] != "visual-check" for call in runner.calls)


def test_refresh_project_rejects_unstable_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, archify_cli: Path
) -> None:
    """Differing back-to-back renders do not replace the published HTML."""
    monkeypatch.setattr(diag, "node_binary", lambda: "node")
    root = _project(tmp_path, archify_cli)
    runner = _Runner(second_html=b"<html>other</html>")
    with pytest.raises(diag.DiagramError, match="not stable"):
        diag.refresh_project(root, require_png=True, runner=runner)
    assert not (root / diag.DIAGRAM_HTML).exists()


def test_refresh_project_requires_source_and_docs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, archify_cli: Path
) -> None:
    """A missing JSON source or markdown file stops the refresh."""
    monkeypatch.setattr(diag, "node_binary", lambda: "node")
    root = _project(tmp_path, archify_cli)
    (root / diag.DIAGRAM_JSON).unlink()
    with pytest.raises(diag.DiagramError, match="Diagram source"):
        diag.refresh_project(root, require_png=False, runner=_Runner())
    root = _project(tmp_path / "second", archify_cli)
    (root / "README.md").unlink()
    with pytest.raises(diag.DiagramError, match="README.md"):
        diag.refresh_project(root, require_png=False, runner=_Runner())


def test_refresh_project_reports_command_and_png_failures(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, archify_cli: Path
) -> None:
    """CLI failures and a capture without a dark PNG are errors."""
    monkeypatch.setattr(diag, "node_binary", lambda: "node")
    root = _project(tmp_path, archify_cli)
    with pytest.raises(diag.DiagramError, match="render failed"):
        diag.refresh_project(root, require_png=True, runner=_Runner(returncode=1))
    root = _project(tmp_path / "nopng", archify_cli)
    with pytest.raises(diag.DiagramError, match="dark PNG"):
        diag.refresh_project(root, require_png=True, runner=_Runner(write_png=False))


def test_capture_png_uses_a_non_1440_dark_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, archify_cli: Path
) -> None:
    """A dark PNG of any viewport can fill the README slot."""
    monkeypatch.setattr(diag, "node_binary", lambda: "node")
    root = _project(tmp_path, archify_cli)
    dest = root / diag.DIAGRAM_PNG
    diag.capture_png(root, root / diag.DIAGRAM_HTML, dest, _Runner(png_name="fallback.dark.png"))
    assert dest.read_bytes() == b"png-bytes"


def test_main_init_only_creates_then_skips(tmp_path: Path) -> None:
    """Init writes the starter once and prints that it already exists after that."""
    code = diag.main(
        ["--init-only", "--project-root", str(tmp_path), "--project-name", "Demo", "--project-slug", "demo", "--use-docker", "n"],
        env={},
    )
    assert code == 0
    assert (tmp_path / diag.DIAGRAM_JSON).is_file()
    again = diag.main(["--init-only", "--project-root", str(tmp_path)], env={})
    assert again == 0


def test_main_check_trigger_and_skip(tmp_path: Path) -> None:
    """Check-trigger and a normal run both skip branches that are not main."""
    env = {"GITHUB_EVENT_NAME": "push", "GITHUB_REF": "refs/heads/develop"}
    assert diag.main(["--check-trigger", "--project-root", str(tmp_path)], env=env) == diag.SKIP_EXIT
    assert diag.main(["--project-root", str(tmp_path)], env=env) == diag.SKIP_EXIT


def test_main_refresh_success_and_failure(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The CLI returns 0 when refresh works and 1 when it raises."""
    monkeypatch.setattr(diag, "refresh_project", lambda *_args, **_kwargs: None)
    assert diag.main(["--project-root", str(tmp_path), "--require-png"], env={}) == 0

    def _fail(*_args: object, **_kwargs: object) -> None:
        raise diag.DiagramError("nope")

    monkeypatch.setattr(diag, "refresh_project", _fail)
    assert diag.main(["--project-root", str(tmp_path)], env={}) == 1


def test_module_main_guard_exits() -> None:
    """Running the script as a program uses the same exit code as main()."""
    completed = subprocess.run(
        [sys.executable, str(SCRIPT_PATH), "--check-trigger"],
        check=False,
        capture_output=True,
        text=True,
        env={
            "GITHUB_EVENT_NAME": "push",
            "GITHUB_REF": "refs/heads/develop",
            "PATH": "/usr/bin:/bin",
        },
    )
    assert completed.returncode == diag.SKIP_EXIT


def test_run_uses_stdout_or_a_generic_message() -> None:
    """A failed command reports stdout, or the command name when both streams are empty."""
    stdout_failure = subprocess.CompletedProcess(["archify"], 1, "stdout-fail", "")
    empty_failure = subprocess.CompletedProcess(["archify"], 1, "", "")

    def _runner(args: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        return stdout_failure if args == ["render"] else empty_failure

    with pytest.raises(diag.DiagramError, match="stdout-fail"):
        diag._run(_runner, ["render"], cwd=Path("."))
    with pytest.raises(diag.DiagramError, match="Command failed"):
        diag._run(_runner, ["other"], cwd=Path("."))


def test_refresh_project_requires_architecture_doc(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, archify_cli: Path
) -> None:
    """The architecture document is updated along with the README."""
    monkeypatch.setattr(diag, "node_binary", lambda: "node")
    root = _project(tmp_path, archify_cli)
    (root / "docs/ARCHITECTURE.md").unlink()
    with pytest.raises(diag.DiagramError, match="ARCHITECTURE.md"):
        diag.refresh_project(root, require_png=False, runner=_Runner())


def test_refresh_project_reports_a_missing_png_after_capture(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, archify_cli: Path
) -> None:
    """A capture that does not write the README image fails the required PNG path."""
    monkeypatch.setattr(diag, "node_binary", lambda: "node")
    monkeypatch.setattr(diag, "capture_png", lambda *_args, **_kwargs: None)
    root = _project(tmp_path, archify_cli)
    with pytest.raises(diag.DiagramError, match="Diagram PNG is missing"):
        diag.refresh_project(root, require_png=True, runner=_Runner())


def test_hook_writes_starter_before_the_initial_commit() -> None:
    """The cookiecutter hook creates the diagram JSON before git add."""
    hook = (TEMPLATE_ROOT / "hooks" / "post_gen_project.sh").read_text(encoding="utf-8")
    init_at = hook.index("refresh_architecture_diagram.py --init-only")
    commit_at = hook.index("git commit -m")
    assert init_at < commit_at

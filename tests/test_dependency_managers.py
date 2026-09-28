"""Integration tests for dependency-manager template variants."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from cookiecutter.main import cookiecutter

try:
    import tomllib
except ModuleNotFoundError:  # pragma: no cover - Python >=3.11 has tomllib
    tomllib = None

from conftest import TEMPLATE_ROOT


@pytest.mark.parametrize(
    ("manager", "config_heading", "requirements_expected", "command"),
    [
        ("poetry", "[tool.poetry]", False, "poetry install"),
        ("uv", "[dependency-groups]", False, "uv sync"),
        ("pip", "[project.optional-dependencies]", True, "pip install -r requirements-dev.txt"),
        (
            "pip-tools",
            "[project.optional-dependencies]",
            True,
            "pip install -r requirements-dev.txt",
        ),
    ],
)
def test_dependency_manager_variant(
    tmp_path: Path,
    cookiecutter_config: Path,
    manager: str,
    config_heading: str,
    requirements_expected: bool,
    command: str,
) -> None:
    """Render each manager and verify its config, files, and commands."""
    project_slug = f"test_{manager.replace('-', '_')}"
    output_path = Path(
        cookiecutter(
            str(TEMPLATE_ROOT),
            no_input=True,
            output_dir=str(tmp_path),
            extra_context={
                "project_name": project_slug,
                "project_slug": project_slug,
                "dependency_manager": manager,
                "ci_cd": "github-actions",
                "use_docker": "y",
                "use_makefile": "y",
            },
            config_file=str(cookiecutter_config),
        )
    )

    pyproject_text = (output_path / "pyproject.toml").read_text(encoding="utf-8")
    readme = (output_path / "README.md").read_text(encoding="utf-8")

    if tomllib is not None:
        assert tomllib.loads(pyproject_text)
    assert config_heading in pyproject_text
    assert (output_path / "requirements.txt").exists() is requirements_expected
    assert (output_path / "requirements-dev.txt").exists() is requirements_expected
    assert command in readme
    assert "{{ cookiecutter.dependency_manager }}" not in pyproject_text
    assert "<!-- archify:runtime:start -->" in readme
    assert "<!-- archify:runtime:start -->" in (output_path / "docs/ARCHITECTURE.md").read_text(
        encoding="utf-8"
    )
    diagram = json.loads(
        (output_path / "docs/diagrams/runtime.architecture.json").read_text(encoding="utf-8")
    )
    assert any(item["id"] == "docker" for item in diagram["components"])
    assert (output_path / "scripts/refresh_architecture_diagram.py").is_file()


def test_uv_variant_uses_uv_across_development_surfaces(
    tmp_path: Path, cookiecutter_config: Path
) -> None:
    """Verify uv commands are rendered in local, Docker, and CI workflows."""
    output_path = Path(
        cookiecutter(
            str(TEMPLATE_ROOT),
            no_input=True,
            output_dir=str(tmp_path),
            extra_context={
                "project_name": "UV Project",
                "project_slug": "uv_project",
                "dependency_manager": "uv",
                "ci_cd": "github-actions",
                "use_docker": "y",
                "use_makefile": "y",
            },
            config_file=str(cookiecutter_config),
        )
    )

    makefile = (output_path / "Makefile").read_text(encoding="utf-8")
    dockerfile = (output_path / "Dockerfile").read_text(encoding="utf-8")
    workflow = (output_path / ".github/workflows/ci.yml").read_text(
        encoding="utf-8"
    )
    gitignore = (output_path / ".gitignore").read_text(encoding="utf-8")

    assert "RUNNER := uv run" in makefile
    assert "uv sync --no-dev" in makefile
    assert "pip install --no-cache-dir uv" in dockerfile
    assert "uv sync --no-dev" in dockerfile
    assert "uv sync" in workflow
    assert "uv run pytest" in workflow
    assert "uv export --no-dev" in workflow
    assert "uv.lock" not in gitignore


@pytest.mark.parametrize(
    ("ci_cd", "config_path", "expected_bandit_install"),
    [
        ("github-actions", ".github/workflows/ci.yml", "pip install bandit safety"),
        ("gitlab-ci", ".gitlab-ci.yml", "pip install uv safety bandit"),
        ("circleci", ".circleci/config.yml", "pip install uv safety bandit"),
    ],
)
def test_uv_variant_renders_selected_ci_pipeline(
    tmp_path: Path,
    cookiecutter_config: Path,
    ci_cd: str,
    config_path: str,
    expected_bandit_install: str,
) -> None:
    """Verify every supported CI provider uses the uv environment."""
    project_slug = f"uv_{ci_cd.replace('-', '_')}"
    output_path = Path(
        cookiecutter(
            str(TEMPLATE_ROOT),
            no_input=True,
            output_dir=str(tmp_path),
            extra_context={
                "project_name": project_slug,
                "project_slug": project_slug,
                "dependency_manager": "uv",
                "ci_cd": ci_cd,
                "use_docker": "n",
                "use_makefile": "n",
            },
            config_file=str(cookiecutter_config),
        )
    )

    pipeline = (output_path / config_path).read_text(encoding="utf-8")

    assert "uv sync" in pipeline
    assert "uv run" in pipeline
    assert "uv export --no-dev" in pipeline
    assert expected_bandit_install in pipeline
    assert "bandit -r . -ll" in pipeline
    assert "poetry run bandit" not in pipeline
    assert "refresh_architecture_diagram.py" in pipeline
    diagram_gate = {
        "github-actions": "github.base_ref == 'main'",
        "gitlab-ci": 'CI_MERGE_REQUEST_TARGET_BRANCH_NAME == "main"',
        "circleci": "--check-trigger",
    }
    assert diagram_gate[ci_cd] in pipeline
    diagram = json.loads(
        (output_path / "docs/diagrams/runtime.architecture.json").read_text(encoding="utf-8")
    )
    assert all(item["id"] != "docker" for item in diagram["components"])
    assert "uv run --with bandit" not in pipeline

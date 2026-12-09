"""Unit tests for Elephant-Goldfish vendoring in scripts/sync_skills.py."""

from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent

_SPEC = importlib.util.spec_from_file_location(
    "sync_skills",
    REPO_ROOT / "scripts" / "sync_skills.py",
)
assert _SPEC is not None and _SPEC.loader is not None
sync_skills = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(sync_skills)

ASCEND_RULE = """---
description: Cursor runtime routing for EGM workflows only.
alwaysApply: true
---

Apply these instructions only to an EGM workflow.
Before execution, identify the absolute path of the selected EGM SKILL.md.
For EGM_ROOT/skills/<skill>/SKILL.md, ascend three directories to EGM_ROOT.
Confirm that EGM_ROOT/.cursor-plugin/plugin.json,
EGM_ROOT/agents/, EGM_ROOT/resources/, and EGM_ROOT/docs/cursor.md exist.
If the skill path is unavailable, ask for the installed package's absolute path.
Read EGM_ROOT/docs/cursor.md before following the canonical skill.
"""


def _syncer(tmp_path: Path, manifest: dict | None = None) -> object:
    body = manifest or {"preserve_local": [], "sources": [], "retired_skills": []}
    manifest_path = tmp_path / "skills-manifest.json"
    manifest_path.write_text(json.dumps(body), encoding="utf-8")
    project = tmp_path / "project"
    project.mkdir()
    return sync_skills.SkillsSyncer(project, manifest_path)


def _git_commit(repo: Path) -> None:
    subprocess.run(["git", "init"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "add", "."], cwd=repo, check=True, capture_output=True)
    subprocess.run(
        [
            "git",
            "-c",
            "user.email=test@example.com",
            "-c",
            "user.name=Test",
            "commit",
            "-m",
            "init",
        ],
        cwd=repo,
        check=True,
        capture_output=True,
    )


def _write_egm_repo(
    root: Path,
    *,
    with_cursor_md: bool = True,
    with_plugin_agents: bool = True,
    with_agent_file: bool = True,
    with_skill: bool = True,
) -> None:
    plugin = root / ".cursor-plugin"
    plugin.mkdir(parents=True)
    (plugin / "plugin.json").write_text("{}\n", encoding="utf-8")
    (plugin / "rules").mkdir()
    (plugin / "rules" / "egm.mdc").write_text(ASCEND_RULE, encoding="utf-8")
    if with_plugin_agents:
        agents = plugin / "agents"
        agents.mkdir()
        if with_agent_file:
            (agents / "design_critic.md").write_text(
                "---\nname: egm-design\n---\nReview.\n",
                encoding="utf-8",
            )
    (root / "agents").mkdir()
    (root / "agents" / "design_critic.md").write_text("persona\n", encoding="utf-8")
    (root / "resources").mkdir()
    (root / "resources" / "standard.md").write_text("standard\n", encoding="utf-8")
    (root / "docs").mkdir()
    if with_cursor_md:
        (root / "docs" / "cursor.md").write_text("cursor\n", encoding="utf-8")
    if with_skill:
        skill = root / "skills" / "egm-brainstorm"
        skill.mkdir(parents=True)
        (skill / "SKILL.md").write_text(
            "---\nname: egm-brainstorm\n---\nDo the thing.\n",
            encoding="utf-8",
        )
    else:
        (root / "skills").mkdir()
    (root / "LICENSE").write_text("Apache\n", encoding="utf-8")


def _egm_source(skills: list[str] | None = None) -> dict:
    return {
        "id": "elephant-goldfish-model",
        "install": {"type": "egm", "package_dir": ".cursor/egm"},
        "skills": ["egm-brainstorm"] if skills is None else skills,
    }


def test_adapt_egm_cursor_rule_rewrites_ascend_instructions() -> None:
    updated = sync_skills.adapt_egm_cursor_rule(ASCEND_RULE)
    assert ".cursor/egm" in updated
    assert "ascend three directories" not in updated
    assert "alwaysApply: true" in updated


def test_adapt_egm_cursor_rule_inserts_override_after_frontmatter() -> None:
    text = "---\ndescription: other\n---\n\nBody without the ascend paragraph.\n"
    updated = sync_skills.adapt_egm_cursor_rule(text)
    assert updated.startswith("---\ndescription: other\n---\n")
    assert "Vendored layout:" in updated
    assert sync_skills.adapt_egm_cursor_rule(updated) == updated


def test_adapt_egm_cursor_rule_prepends_when_frontmatter_is_unclosed() -> None:
    text = "---\ndescription: other\nNo closer.\n"
    updated = sync_skills.adapt_egm_cursor_rule(text)
    assert updated.startswith("Vendored layout:")
    assert text in updated


def test_adapt_egm_cursor_rule_prepends_when_text_has_no_frontmatter() -> None:
    text = "Plain rule body.\n"
    updated = sync_skills.adapt_egm_cursor_rule(text)
    assert updated.startswith("Vendored layout:")
    assert text in updated


def test_replace_skill_names_replaces_whole_names_only() -> None:
    text = "use idea-refine and idea-refines"
    updated = sync_skills.replace_skill_names(text, {"idea-refine": "egm-brainstorm"})
    assert updated == "use egm-brainstorm and idea-refines"


def test_replace_skill_names_replaces_phrases_literally() -> None:
    text = "superpowers:brainstorming and `idea-refine` generates variations from an idea"
    updated = sync_skills.replace_skill_names(
        text,
        {
            "`idea-refine` generates variations from an idea": "`egm-brainstorm` tests an idea and writes a concept brief",
            "superpowers:brainstorming": "egm-brainstorm",
        },
    )
    assert updated == "egm-brainstorm and `egm-brainstorm` tests an idea and writes a concept brief"


def test_copy_package_entry_copies_file_and_directory(tmp_path: Path) -> None:
    src_file = tmp_path / "LICENSE"
    src_file.write_text("Apache\n", encoding="utf-8")
    dst_file = tmp_path / "out" / "LICENSE"
    sync_skills.copy_package_entry(src_file, dst_file)
    assert dst_file.read_text(encoding="utf-8") == "Apache\n"

    src_dir = tmp_path / "skills"
    src_dir.mkdir()
    (src_dir / "SKILL.md").write_text("skill\n", encoding="utf-8")
    dst_dir = tmp_path / "out" / "skills"
    sync_skills.copy_package_entry(src_dir, dst_dir)
    assert (dst_dir / "SKILL.md").read_text(encoding="utf-8") == "skill\n"


def test_copy_package_entry_missing_source_raises(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        sync_skills.copy_package_entry(tmp_path / "missing", tmp_path / "dest")


def test_sync_egm_installs_package_skill_agent_and_rule(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    _write_egm_repo(repo)
    _git_commit(repo)
    syncer = _syncer(tmp_path)
    try:
        synced = syncer.sync_egm(_egm_source(), repo)
        package = syncer.project_root / ".cursor" / "egm"
        assert synced == ["egm-brainstorm"]
        assert (package / "docs" / "cursor.md").is_file()
        assert (package / ".egm-source-sha").read_text(encoding="utf-8").strip()
        skill = syncer.project_root / ".cursor" / "skills" / "egm-brainstorm" / "SKILL.md"
        assert skill.is_file()
        assert (syncer.project_root / ".cursor" / "agents" / "design_critic.md").is_file()
        rule = (syncer.project_root / ".cursor" / "rules" / "egm.mdc").read_text(encoding="utf-8")
        assert "ascend three directories" not in rule
    finally:
        syncer.cleanup()


def test_sync_egm_requires_a_skills_list(tmp_path: Path) -> None:
    syncer = _syncer(tmp_path)
    try:
        with pytest.raises(ValueError, match="requires a skills list"):
            syncer.sync_egm(_egm_source(skills=[]), tmp_path / "repo")
    finally:
        syncer.cleanup()


def test_sync_egm_missing_cursor_guide_raises(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    _write_egm_repo(repo, with_cursor_md=False)
    syncer = _syncer(tmp_path)
    try:
        with pytest.raises(FileNotFoundError, match="EGM package is missing"):
            syncer.sync_egm(_egm_source(), repo)
    finally:
        syncer.cleanup()


def test_sync_egm_missing_skill_directory_raises(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    _write_egm_repo(repo, with_skill=False)
    _git_commit(repo)
    syncer = _syncer(tmp_path)
    try:
        with pytest.raises(FileNotFoundError, match="Skill not found"):
            syncer.sync_egm(_egm_source(), repo)
    finally:
        syncer.cleanup()


def test_sync_egm_duplicate_skill_raises(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    _write_egm_repo(repo)
    _git_commit(repo)
    syncer = _syncer(tmp_path)
    try:
        syncer.installed_skills.add("egm-brainstorm")
        with pytest.raises(RuntimeError, match="Duplicate skill target name"):
            syncer.sync_egm(_egm_source(), repo)
    finally:
        syncer.cleanup()


def test_sync_egm_missing_plugin_agents_raises(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    _write_egm_repo(repo, with_plugin_agents=False)
    _git_commit(repo)
    syncer = _syncer(tmp_path)
    try:
        with pytest.raises(FileNotFoundError):
            syncer.sync_egm(_egm_source(), repo)
    finally:
        syncer.cleanup()


def test_sync_egm_empty_plugin_agents_raises(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    _write_egm_repo(repo, with_agent_file=False)
    _git_commit(repo)
    syncer = _syncer(tmp_path)
    try:
        with pytest.raises(FileNotFoundError, match="No Cursor reviewer agents"):
            syncer.sync_egm(_egm_source(), repo)
    finally:
        syncer.cleanup()


def test_sync_source_dispatches_egm(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    repo = tmp_path / "repo"
    _write_egm_repo(repo)
    _git_commit(repo)

    def fake_clone(url: str, ref: str, dest: Path) -> tuple[str, str, str]:
        shutil.copytree(repo, dest)
        return ("v0.1.1", "abc123", "v0.1.1")

    monkeypatch.setattr(sync_skills, "clone_repo", fake_clone)
    syncer = _syncer(tmp_path)
    try:
        syncer.sync_source(_egm_source() | {"repo": "https://example.com/egm.git", "ref": "v0.1.1"})
        assert syncer.lock["sources"]["elephant-goldfish-model"]["skills"] == ["egm-brainstorm"]
    finally:
        syncer.cleanup()


def test_sync_source_unknown_install_type_raises(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sync_skills, "clone_repo", lambda repo, ref, dest: ("main", "abc", "abc"))
    syncer = _syncer(tmp_path)
    try:
        source = {
            "id": "x",
            "repo": "https://example.com/x.git",
            "ref": "main",
            "install": {"type": "nope"},
        }
        with pytest.raises(ValueError, match="Unknown install type"):
            syncer.sync_source(source)
    finally:
        syncer.cleanup()


def test_full_tree_skips_retired_skills(tmp_path: Path) -> None:
    repo = tmp_path / "addy"
    for name in ("idea-refine", "keep-me"):
        skill = repo / "skills" / name
        skill.mkdir(parents=True)
        (skill / "SKILL.md").write_text(name, encoding="utf-8")
    syncer = _syncer(tmp_path, {"preserve_local": [], "retired_skills": ["idea-refine"], "sources": []})
    try:
        synced = syncer.sync_addyosmani({"install": {"skills_path": "skills"}}, repo)
        assert synced == ["keep-me"]
        assert not (syncer.project_root / ".cursor" / "skills" / "idea-refine").exists()
    finally:
        syncer.cleanup()


def test_allowlist_skips_retired_and_existing_skills(tmp_path: Path) -> None:
    repo = tmp_path / "powers"
    for name in ("brainstorming", "writing-plans", "kept"):
        skill = repo / "skills" / name
        skill.mkdir(parents=True)
        (skill / "SKILL.md").write_text(name, encoding="utf-8")
    syncer = _syncer(tmp_path, {"preserve_local": [], "retired_skills": ["brainstorming"], "sources": []})
    try:
        existing = syncer.project_root / ".cursor" / "skills" / "kept"
        existing.mkdir(parents=True)
        (existing / "SKILL.md").write_text("local\n", encoding="utf-8")
        source = {
            "install": {"skills_path": "skills"},
            "skills": ["brainstorming", "writing-plans", "kept"],
            "skip_if_exists": ["kept"],
        }
        synced = syncer.sync_allowlist(source, repo)
        assert synced == ["writing-plans"]
        assert (existing / "SKILL.md").read_text(encoding="utf-8") == "local\n"
    finally:
        syncer.cleanup()


def test_apply_retirement_removes_replaced_skills(tmp_path: Path) -> None:
    syncer = _syncer(
        tmp_path,
        {
            "preserve_local": [],
            "retired_skills": ["brainstorming"],
            "sources": [{"id": "egm", "replaces": ["to-spec"], "install": {"type": "egm"}}],
        },
    )
    try:
        skills = syncer.project_root / ".cursor" / "skills"
        for name in ("brainstorming", "to-spec", "keep-me"):
            skill = skills / name
            skill.mkdir(parents=True)
            (skill / "SKILL.md").write_text(name, encoding="utf-8")
        syncer.apply_retirement()
        assert not (skills / "brainstorming").exists()
        assert not (skills / "to-spec").exists()
        assert (skills / "keep-me").is_dir()
        syncer.apply_retirement()
        assert (skills / "keep-me").is_dir()
    finally:
        syncer.cleanup()


def test_apply_egm_routing_patches_router_commands_and_plan(tmp_path: Path) -> None:
    syncer = _syncer(tmp_path)
    try:
        router = syncer.project_root / ".cursor" / "skills" / "using-agent-skills"
        router.mkdir(parents=True)
        (router / "SKILL.md").write_text(
            "---\nname: using-agent-skills\n---\n\nUse idea-refine then spec-driven-development.\n",
            encoding="utf-8",
        )
        interview = syncer.project_root / ".cursor" / "skills" / "interview-me"
        interview.mkdir(parents=True)
        (interview / "SKILL.md").write_text("hand off to idea-refine\n", encoding="utf-8")
        superpowers = syncer.project_root / ".cursor" / "skills" / "using-superpowers"
        superpowers.mkdir(parents=True)
        (superpowers / "SKILL.md").write_text("invoke the brainstorming skill\n", encoding="utf-8")
        patterns = syncer.project_root / ".cursor" / "skills" / "awesome-agentic-patterns"
        patterns.mkdir(parents=True)
        (patterns / "SKILL.md").write_text("use spec-driven-development\n", encoding="utf-8")
        commands = syncer.project_root / ".cursor" / "commands"
        commands.mkdir(parents=True)
        (commands / "plan.md").write_text(
            "Read the existing spec (SPEC.md or equivalent) and continue.\n",
            encoding="utf-8",
        )
        syncer.apply_egm_routing()
        router_text = (router / "SKILL.md").read_text(encoding="utf-8")
        assert "egm-brainstorm" in router_text
        assert "egm-draft" in router_text
        assert "idea-refine" not in router_text
        assert sync_skills.EGM_ROUTER_MARKER in router_text
        assert "egm-brainstorm" in (interview / "SKILL.md").read_text(encoding="utf-8")
        assert "egm-brainstorm" in (superpowers / "SKILL.md").read_text(encoding="utf-8")
        assert "egm-draft" in (patterns / "SKILL.md").read_text(encoding="utf-8")
        spec = (commands / "spec.md").read_text(encoding="utf-8")
        assert "egm-draft" in spec
        assert "design_draft.md" in (commands / "plan.md").read_text(encoding="utf-8")
        syncer.apply_egm_routing()
        assert (router / "SKILL.md").read_text(encoding="utf-8").count(sync_skills.EGM_ROUTER_MARKER) == 1
    finally:
        syncer.cleanup()


def test_apply_egm_routing_handles_missing_and_odd_router_files(tmp_path: Path) -> None:
    syncer = _syncer(tmp_path)
    try:
        syncer.apply_egm_routing()
        assert (syncer.project_root / ".cursor" / "commands" / "spec.md").is_file()

        router = syncer.project_root / ".cursor" / "skills" / "using-agent-skills"
        router.mkdir(parents=True)
        (router / "SKILL.md").write_text("No frontmatter. idea-refine\n", encoding="utf-8")
        syncer.apply_egm_routing()
        text = (router / "SKILL.md").read_text(encoding="utf-8")
        assert text.startswith(sync_skills.EGM_ROUTER_MARKER)
        assert "egm-brainstorm" in text

        (router / "SKILL.md").write_text("---\nname: using-agent-skills\nNo closer.\n", encoding="utf-8")
        syncer.apply_egm_routing()
        unclosed = (router / "SKILL.md").read_text(encoding="utf-8")
        assert unclosed.startswith(sync_skills.EGM_ROUTER_MARKER)
    finally:
        syncer.cleanup()


def test_write_template_commands_adds_egm_hint_and_skips_scripts(tmp_path: Path) -> None:
    syncer = _syncer(
        tmp_path,
        {
            "preserve_local": [],
            "sources": [],
            "template_commands": [
                {"name": "egm-draft", "description": "Draft a design", "skill": "egm-draft"},
                {"name": "plan", "description": "Plan the work", "skill": "planning-and-task-breakdown"},
                {"name": "update-skills", "description": "Refresh", "script": "scripts/update-skills.sh"},
        {"name": "constraints", "description": "Keep the long command", "skill": "constraint-driven-development", "preserve_existing": True},
            ],
        },
    )
    try:
        syncer.ensure_dirs()
        syncer.write_template_commands()
        commands = syncer.project_root / ".cursor" / "commands"
        draft = (commands / "egm-draft.md").read_text(encoding="utf-8")
        assert ".cursor/egm" in draft
        plan = (commands / "plan.md").read_text(encoding="utf-8")
        assert ".cursor/egm" not in plan
        assert not (commands / "update-skills.md").exists()
        kept = commands / "constraints.md"
        kept.write_text("custom constraints body\n", encoding="utf-8")
        syncer.write_template_commands()
        assert kept.read_text(encoding="utf-8") == "custom constraints body\n"
    finally:
        syncer.cleanup()


def test_write_lock_merges_filtered_sync_and_strips_retired_skills(tmp_path: Path) -> None:
    syncer = _syncer(tmp_path, {"preserve_local": [], "retired_skills": ["brainstorming"], "sources": []})
    try:
        lock_path = syncer.project_root / "SKILLS_LOCK.json"
        lock_path.write_text(
            json.dumps(
                {
                    "synced_at": "old",
                    "sources": {
                        "superpowers": {
                            "ref": "main",
                            "sha": "abc",
                            "repo": "https://example.com/superpowers.git",
                            "skills": ["brainstorming", "writing-plans"],
                            "skill_count": 2,
                            "note": "keep",
                        }
                    },
                }
            ),
            encoding="utf-8",
        )
        syncer.source_filter = "elephant-goldfish-model"
        syncer.lock = {
            "sources": {
                "elephant-goldfish-model": {
                    "ref": "v0.1.1",
                    "sha": "def",
                    "repo": "https://example.com/egm.git",
                    "skills": ["egm-brainstorm"],
                    "skill_count": 1,
                }
            }
        }
        syncer.write_lock_and_legacy_versions()
        written = json.loads(lock_path.read_text(encoding="utf-8"))
        assert written["sources"]["superpowers"]["skills"] == ["writing-plans"]
        assert written["sources"]["superpowers"]["skill_count"] == 1
        assert written["sources"]["superpowers"]["note"] == "keep"
        assert written["sources"]["elephant-goldfish-model"]["sha"] == "def"
    finally:
        syncer.cleanup()


def test_write_lock_without_existing_file_strips_retired_names(tmp_path: Path) -> None:
    syncer = _syncer(tmp_path, {"preserve_local": [], "retired_skills": ["to-spec"], "sources": []})
    try:
        syncer.lock = {
            "sources": {
                "mattpocock-skills": {"skills": ["to-spec", "triage"], "skill_count": 2},
                "note-only": {"ref": "main"},
            }
        }
        syncer.write_lock_and_legacy_versions()
        written = json.loads((syncer.project_root / "SKILLS_LOCK.json").read_text(encoding="utf-8"))
        assert written["sources"]["mattpocock-skills"]["skills"] == ["triage"]
        assert written["sources"]["mattpocock-skills"]["skill_count"] == 1
        assert written["sources"]["note-only"] == {"ref": "main"}
    finally:
        syncer.cleanup()


def test_copy_sync_script_copies_when_dest_differs_and_skips_same_file(tmp_path: Path) -> None:
    syncer = _syncer(tmp_path)
    try:
        syncer.copy_sync_script()
        copied = syncer.project_root / "scripts" / "sync_skills.py"
        assert copied.read_bytes() == (REPO_ROOT / "scripts" / "sync_skills.py").read_bytes()
    finally:
        syncer.cleanup()

    manifest = tmp_path / "same.json"
    manifest.write_text(json.dumps({"preserve_local": [], "sources": []}), encoding="utf-8")
    same = sync_skills.SkillsSyncer(REPO_ROOT, manifest)
    try:
        before = (REPO_ROOT / "scripts" / "sync_skills.py").read_bytes()
        same.copy_sync_script()
        assert (REPO_ROOT / "scripts" / "sync_skills.py").read_bytes() == before
    finally:
        same.cleanup()

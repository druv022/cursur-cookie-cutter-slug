# Prompts Log

## 2026-10-30 19:46:00 UTC-4

- **Prompt**: Is ASD-STE100 used in any skills today? If not, add it to the document skill as the standard approach with 60% emphasis. Clarified: apply this in the cookiecutter slug, not Claude-only.
- **Context**: Added ASD-STE100 as the default documentation writing standard (~60% emphasis) under `{{cookiecutter.project_slug}}/.cursor/rules/documentation.mdc` plus `references/asd-ste100.md`; wired through agent-skills and documentation-and-adrs.

## 2026-07-19 13:10:00 UTC-5

- **Prompt**: update cookiecutter to support `uv` as package/env manager in addition to poetry.
- **Context**: Added uv as a generated-project dependency and environment manager across packaging, development, Docker, CI, documentation, and template tests.

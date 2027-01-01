# Contributor instructions

Hybrid Deep Research is agent-agnostic. Codex is the primary documented integration; Hermes remains an optional Agent Skill adapter.

## Before changing code

- Read `README.md`, `SKILL.md`, and `ROADMAP.md`.
- Keep deterministic verification independent of the orchestration agent.
- Add or update tests for every runtime behavior change.
- Do not claim `validated` without the bound evidence artifacts described in `SKILL.md`.

## Local checks

```bash
python -m pip install -e '.[test]'
python -m pytest
hdr --help
```

The `hdr` command routes deterministic checks. It does not invoke a model or perform research by itself. Use `SKILL.md` as the orchestration contract for Codex or another agent.

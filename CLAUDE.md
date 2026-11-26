# Agentic Delivery Copilot

Portfolio project: a multi-agent delivery copilot on the Claude Agent SDK (Python). All data is synthetic; the repository is public.

- Follow @docs/engineering-guidelines.md for every code change. A change is done only when ruff, mypy --strict and pytest pass.
- Requirements: the PRD in `_bmad-output/planning-artifacts/prds/`. Use its glossary terms in code.
- Numbers, formulas and checks are computed by code, never by an LLM (PRD G-8).
- The owner does not read code: after each change, explain in plain language what changed and how to see it working.
- Never commit secrets, real names, real client data or the owner's real career figures.

Commands (once the project is scaffolded): `uv run ruff format`, `uv run ruff check`, `uv run mypy`, `uv run pytest`.

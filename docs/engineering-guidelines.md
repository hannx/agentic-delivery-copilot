# Engineering Guidelines

How code in this repository is designed, written, tested and accepted. The author specifies, reviews and decides; code is written by Claude Code. Because the owner does not review code line by line, **quality is enforced by tools and tests, not by eyeballing**: a change that fails a check below is not done, whatever it looks like.

The PRD is the source of requirements (`_bmad-output/planning-artifacts/prds/`). The architecture document, once written, overrides the provisional layout in §3.

## 1. Sources

| Topic | Source |
|---|---|
| Agent design: workflows vs agents, simplest pattern first | Anthropic, [Building effective agents](https://www.anthropic.com/engineering/building-effective-agents) |
| Working with Claude Code: verification, CLAUDE.md, test-first | Anthropic, [Claude Code best practices](https://code.claude.com/docs/en/best-practices) |
| Architecture: ports and adapters, dependency inversion, repository pattern | Percival & Gregory, *Architecture Patterns with Python* ([cosmicpython.com](https://www.cosmicpython.com/), [code](https://github.com/cosmicpython/code)) |
| Code style | [PEP 8](https://peps.python.org/pep-0008/), [Google Python Style Guide](https://google.github.io/styleguide/pyguide.html) (docstrings) |
| Lint and format | [Ruff](https://docs.astral.sh/ruff/) |
| Agent SDK | [Claude Agent SDK docs](https://code.claude.com/docs/en/agent-sdk/overview), [hooks](https://code.claude.com/docs/en/agent-sdk/hooks) |

## 2. Architecture principles

1. **Workflow first, agent only where judgment is needed.** The Weekly Run is a code-controlled pipeline. An LLM is called only for what code cannot do: reading unstructured text, judgments, prose. Analysts follow the orchestrator-workers pattern.
2. **Numbers come from code, never from the LLM (PRD G-8).** All arithmetic, thresholds, scoring, matching and checks are pure Python functions in the domain layer. An agent gets numbers only by calling a tool that returns them, and every number in an output must trace to a tool result.
3. **Ports and adapters.** The domain core (models, calculations, rules) has no I/O and imports nothing from adapters. The outside world sits behind ports (interfaces):
   - `SourcePort`: Program data (synthetic MCP server now; Jira, GitHub later). PRD NFR-1, NFR-2.
   - `MessagingPort`: notifications (Slack now; Teams later). NFR-8.
   - `ArtifactPort`: Run Report HTML, SteerCo .pptx.
   - `LLMPort`: model calls, so agents can be faked in tests.
   - `TracePort`: Langfuse.
   Adapters implement ports; wiring happens in one composition root.
4. **Validate at the boundary.** Every input from outside (source data, config, LLM structured output, Slack payloads) is parsed into Pydantic models before use. Invalid records are quarantined and counted, never silently dropped (NFR-5).
5. **Structured output for every LLM result.** Agents return Pydantic-validated objects (e.g. `Signal`), never free text that code then parses.
6. **Configuration, not code.** Thresholds, Workstreams, recipients and sources live in per-Program config files (NFR-3). Secrets come only from environment variables; `.env.example` lists them without values (NFR-6).
7. **Degrade, don't crash.** A failing source produces a data-gap notice in the output, not a stack trace (NFR-4).
8. **Untrusted text is data.** Source text is delimited and marked before it reaches a prompt (FR-46).

## 3. Provisional layout

```
src/delivery_copilot/
  domain/        # models, calculations (EVM, margin, risk scoring), rules; pure, no I/O
  ports/         # interfaces (Protocol classes)
  application/   # Weekly Run pipeline, Follow-up Run, review flow; uses ports only
  agents/        # agent definitions, prompts (in .md files), output schemas
  hooks/         # guardrail hooks (citation, client-safe, write guard, ...)
  adapters/      # mcp source, pptx, html, slack, langfuse, llm
  cli/           # command-line entry points
  config/        # config loading and validation
src/mcp_delivery_data/   # MCP server over synthetic data (read-only)
tests/           # mirrors src/; unit, integration
evals/           # golden set, rubrics, eval runner
```

## 4. Code style

- **Python 3.12+**, managed with **uv** (`pyproject.toml`, lockfile committed).
- **Ruff** for lint and format, line length 100. Enabled rule sets: `E, F, W, I, N, UP, B, SIM, RUF, D (Google convention), S (security), PL`.
- **mypy `--strict`** with the Pydantic plugin. No `Any` without a comment explaining why. No `# type: ignore` without an error code and a reason.
- **Type hints on everything**; public functions and classes have Google-style docstrings saying what, not how.
- **Money is `Decimal`**, never `float`. Rounding is explicit and done once, at presentation.
- **Time is injected.** No `datetime.now()` in domain or application code; a `Clock` is passed in, so runs are reproducible and demo mode can simulate time (FR-67).
- **No magic numbers.** Thresholds come from config; true constants are named.
- **Small units.** Functions do one thing; a function longer than ~40 lines or a module longer than ~400 lines is a signal to split.
- **Errors:** specific exception classes; no bare `except`; never swallow an exception without logging it.
- **Logging:** standard `logging`, structured fields, no `print`. No personal data or secrets in logs (FR-43).
- **Names follow the PRD glossary** (Work Item, Signal, Override, ...). No synonyms in code either.
- **Prompts live in files** under `agents/`, versioned like code, never as long inline strings.

## 5. Testing

- **pytest.** Tests mirror the `src/` tree.
- **TDD for all production code (red, green, refactor).** For each behaviour: write a failing test from the acceptance criterion or the expected value (hand-checked examples, the answer key), run it and see it fail for the right reason, write the least code that makes it pass, then refactor with the tests green. No production code without a failing test that asked for it. Exceptions: pure configuration, generated fixtures and prompt text, which are covered by tests of the code that uses them and by evals.
- **Test first for calculations and rules** in particular: expected values come from hand-checked examples and the answer key, never from running the code.
- **Unit tests never call the network or a real LLM.** LLM calls go through `LLMPort` and are faked. Real model calls happen only in evals.
- **Coverage:** domain ≥ 95%, overall ≥ 85%, measured in CI.
- **Every bug fix starts with a failing test** that reproduces it.
- **Deterministic tests:** fixed seeds and an injected clock; no test depends on run order or wall time.

## 6. How a change is made (Claude Code workflow)

1. **One story at a time**, with acceptance criteria taken from the PRD FRs it implements.
2. **Plan before code** for anything touching more than one module; the plan names the files and the tests.
3. **TDD:** for each acceptance criterion, a failing test first (commit or show the red run), then the code that makes it pass, then refactor (§5).
4. **Run the checks** before saying "done": `uv run ruff format --check`, `uv run ruff check`, `uv run mypy`, `uv run pytest`. All must pass.
5. **Small commits** with Conventional Commit messages (`feat:`, `fix:`, `test:`, `docs:`, `refactor:`).
6. **Independent review** of the change (`/code-review` or `bmad-code-review`) before it is accepted.
7. **Plain-language walkthrough for the owner** (`bmad-walkthrough`): what changed, why, how to see it working. The owner must be able to explain every component in an interview.
8. **Docs move with code:** a change that alters a decision updates its ADR; a change in behaviour updates the README or operating-model note.

## 7. Definition of Done

- [ ] Acceptance criteria of the story met and demonstrated.
- [ ] Built test-first: every acceptance criterion has a test that was seen failing before the code existed.
- [ ] Ruff, mypy strict and pytest pass locally and in CI.
- [ ] Coverage thresholds hold.
- [ ] No number produced by an LLM; every computed value comes from domain code (G-8).
- [ ] No secrets, real names or real figures in code, tests, fixtures or traces.
- [ ] Review findings fixed or consciously deferred with a reason.
- [ ] Owner walkthrough done.

## 8. Enforcement

- **pre-commit:** ruff format, ruff check, mypy, a secret scanner (gitleaks).
- **CI (GitHub Actions) on every push:** the same checks plus pytest with coverage and the deterministic eval layer (PRD FR-53). A red CI blocks merging.

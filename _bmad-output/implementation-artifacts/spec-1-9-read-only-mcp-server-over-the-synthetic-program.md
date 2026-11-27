---
title: 'Story 1.9: Read-only MCP server over the synthetic Program'
type: 'feature'
created: '2026-11-27'
status: 'done'
baseline_revision: '31149ba4686936d167feea9c7264245ba375843e'
review_loop_iteration: 0
followup_review_recommended: false
context:
  - '{project-root}/docs/engineering-guidelines.md'
warnings: []
deferred:
  - summary: >-
      The generator's planned_value file holds entries for week 11 in a 10-week Program.
    evidence: |-
      src/mcp_delivery_data/data/42/week-10/planned_value.json has weeks 1-11. Pre-existing
      finance generation (Story 1.4), served faithfully here; may be an off-by-one or an
      intended end-of-Program entry.
    location: >-
      src/mcp_delivery_data/finance.py
    severity: low
---

<intent-contract>

## Intent

**Problem:** The generator writes weekly snapshots, but nothing serves them. Epics 2–7 must read the Program only through one read-only source interface (FR-8, NFR-1, AD-3), and the answer key under `evals/` must stay out of reach (FR-7). The default output folder is also not git-ignored (deferred from Story 1.3).

**Approach:** Add `mcp_delivery_data.server`: an MCP SDK 2.x `MCPServer` over stdio that serves one seed's committed snapshots through read-only tools keyed by Program ID and week. Define the source interface (operations and their datasets) in `delivery_contracts.source`, and prove it with an implementation-agnostic contract suite. Commit the development seed (42) output and git-ignore every other generator output.

## Boundaries & Constraints

**Always:**
- Pin `mcp==2.3.0` exactly (latest 2.x on PyPI, released 2026-10-02).
- Tools only, each annotated read-only, non-destructive, idempotent and closed-world. No resources, resource templates or prompts.
- No caller string ever becomes a path. Program ID is matched against the one served Program; week is an int checked against the generated range; file names come from server constants. Every opened file is checked to resolve inside the seed folder.
- The server refuses a data root that sits inside, or contains, an `evals` folder or any `answer_key.json`.
- Errors are clear `ToolError` messages; an out-of-range week names the range (`1-10`), never returns empty data.
- Committed data: `src/mcp_delivery_data/data/42/` and `evals/answer_keys/42/`, byte-identical to a fresh generator run (a test enforces this).
- Shared files (`pyproject.toml`, `.gitignore`, `__init__`) change only additively.

**Never:**
- No write, update or delete operation; no file writes from the server.
- No held-out seed, Program or answer key committed (D4). No import of `evals`.
- No new package (the skeleton test fixes the package set); the server is one module.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Read a week | `get_work_items("PRG-ERP", 3)` | `{"work_items": [...]}` equal to generator `snapshot(program, 3)` | No error expected |
| List Programs | `list_programs()` | `{"programs": [{program_id, name, start_date, weeks}]}` | No error expected |
| Week out of range | week 0, 11, -1 | tool error naming `1-10` | `ToolError` |
| Unknown Program | `"PRG-X"` | tool error naming the served Program | `ToolError` |
| Traversal | `"../evals"`, `"42/../../evals/answer_keys/42"`, absolute path | tool error; no answer-key content in any reply | `ToolError` |
| Symlink escape | data file symlinked outside the seed folder | tool error | `ToolError` |
| Bad data root | root inside `evals/`, containing `evals/` or an `answer_key.json`, or missing seed/weeks | server is not created | `SourceDataError` |

</intent-contract>

## Code Map

- `src/mcp_delivery_data/generator.py` -- `SNAPSHOT_FILES`, `DEFAULT_OUT` (`.../mcp_delivery_data/data`), `DEFAULT_ANSWER_KEY_OUT` (`evals/answer_keys`), `main()`; output `<out>/<seed>/week-NN/<name>.json`.
- `src/mcp_delivery_data/snapshots.py` -- `build_program`, `snapshot(program, week)`: reference for fidelity tests.
- `src/mcp_delivery_data/finance.py:92` `FINANCE_FILES`; `context_data.py:50` `CONTEXT_FILES`.
- `src/delivery_contracts/{program,work_items,finance,context,transcripts}.py` -- record models for `DATASET_MODELS`; `boundary.validate_records` for the contract's validation check.
- `program.json` holds `program_id` `PRG-ERP` for every seed, so one server process serves one seed.
- `tests/test_skeleton.py` -- fixed package list; `tests/conftest.py` -- network guard allows socket pairs and subprocesses.
- `mcp` 2.3.0: `mcp.server.mcpserver.MCPServer`, `ToolError` (`mcp.server.mcpserver.exceptions`), `mcp_types.ToolAnnotations`; `mcp.Client(server)` connects in-process, `mcp.Client(StdioServerParameters(...))` over stdio.

## Tasks & Acceptance

**Execution:**
- `pyproject.toml`, `uv.lock` -- add `mcp==2.3.0`.
- `src/delivery_contracts/source.py` -- `SourceOperation` StrEnum (`list_programs`, `get_program`, `get_work_items`, `get_staffing`, `get_finance`, `get_context`, `get_transcripts`), `OPERATION_DATASETS` (week operations → dataset names, partitioning every snapshot file), `DATASET_MODELS` (dataset → contract model).
- `src/mcp_delivery_data/server.py` -- `DEVELOPMENT_SEED = 42`, `SourceDataError`, `create_server(data_root, seed)`, `main(argv)` (`--data-root`, `--seed`, runs stdio).
- `.gitignore` -- ignore `src/mcp_delivery_data/data/*` and `evals/answer_keys/*` except seed `42`.
- `src/mcp_delivery_data/data/42/`, `evals/answer_keys/42/answer_key.json` -- generated with `python -m mcp_delivery_data.generator --seed 42`.
- `tests/delivery_contracts/test_source.py` -- the operation map covers `SNAPSHOT_FILES` exactly once; every dataset has a model.
- `tests/test_source_contract.py` -- implementation-agnostic contract with a registry of source factories (MCP server in-process and over stdio).
- `tests/mcp_delivery_data/test_server.py` -- tool listing, fidelity to `snapshot()`, matrix errors, evals unreachability, read-only tree, data-root guards, `main()`.
- `tests/mcp_delivery_data/test_committed_data.py` -- committed seed 42 equals a fresh run; git-ignore rules.
- `README.md` -- how to start the server and where data lives.

**Acceptance Criteria:**
- Given a client over stdio, when it lists tools and resources, then it sees the seven read operations, all read-only, and no resource, template, prompt or write operation.
- Given week N, when any week operation is read, then the reply equals the generator's snapshot for week N, and every record with a `week` field has week ≤ N.
- Given every tool and a set of traversal and answer-key-shaped inputs, when called, then each call errors and no reply contains answer-key content.
- Given the contract suite, when it runs against each registered source, then it passes; adding a source is one registry entry.

## Spec Change Log

## Review Triage Log

### 2026-11-27 — Review pass
- verdicts: 29 findings (2 verification-gap, 6 edge-case, 16 blind, 5 intent-audit observations) — high 0, medium 2, low 18, false 9, maybe-false 0
- findings:
  - `[low]` `[patch]` (verification-gap) Seed-folder `is_relative_to(root)` guard untested — added a test linking `<root>/42` outside the root.
  - `[low]` `[patch]` (verification-gap) Missing / non-JSON week-01 `program.json` at startup untested — added `program_missing` and `program_not_json` layouts.
  - `[false]` `[reject]` (edge-case) Symlinked dir under the root holding evals is not seen by `rglob` — reads are only of fixed file names resolved inside the seed folder (`_load` check), and a symlinked seed folder is refused; nothing outside is reachable.
  - `[low]` `[patch]` (edge-case) Case-sensitive `evals` / `answer_key.json` guards on case-insensitive macOS — compared with `casefold()`.
  - `[low]` `[reject]` (edge-case) Week 2..N `program.json` could differ from week 1 — the generator writes the same Program in every week and the committed data is byte-checked; adding a cross-week guard is extra complexity for a state nobody produces.
  - `[false]` `[reject]` (edge-case) Non-seed file under data/ or answer_keys/ breaks `test_no_other_seed_is_in_the_repository` — such a file is git-ignored by the new rules, so `ls-files --exclude-standard` never lists it.
  - `[false]` `[reject]` (edge-case, claim) Spec claim that a root holding evals is refused is weakened by rglob skipping symlinks — same refutation as the symlink row above.
  - `[low]` `[reject]` (edge-case, claim) Contract skips `planned_value` for the week ≤ N check — planned value is the baseline plan, known in full from week 1; serving it faithfully is the intended meaning of "known by week N". Fixing would mean editing the spec AC wording. Its week-11 entries are deferred (pre-existing generator behaviour).
  - `[low]` `[patch]` (blind) Stdio listing does not check resources/templates/prompts or annotations — added a stdio test.
  - `[medium]` `[patch]` (blind; same root cause as intent-audit R4) Contract encodes this server's error wording and key order — contract now requires only an error and compares keys as sets; wording checks stay in test_server.py.
  - `[false]` `[reject]` (blind) Server serves JSON without validating against contract models — boundary validation with quarantine counting belongs to the SourcePort adapter (Story 2.1 AC); validating in the server would hide quarantines.
  - `[low]` `[reject]` (blind) Tools silently ignore extra arguments — SDK behaviour; no argument is ever used as a path, and a test confirms an ignored `path` leaks nothing.
  - `[low]` `[reject]` (blind) No typed output schemas — adds per-operation models for no current consumer; Story 2.1 validates with `DATASET_MODELS`.
  - `[low]` `[patch]` (blind) Startup scans the whole data root — scan narrowed to the served seed folder plus the root's direct children.
  - `[low]` `[patch]` (blind) Case-sensitive guards — same fix as the edge-case row.
  - `[low]` `[reject]` (blind) Startup relies on catching `ToolError` and logs a per-call warning — cosmetic; behaviour (SourceDataError, exit 2) is correct and now tested.
  - `[medium]` `[patch]` (blind) Stdio contract run has no timeout and can hang CI — wrapped in `anyio.fail_after`.
  - `[low]` `[patch]` (blind) Week-3 matrix test duplicates a parametrized case — deleted.
  - `[low]` `[reject]` (blind) Leak check uses five marker words — replies are proven equal to generator snapshots for every tool and week, which is stronger; a value-based check would false-positive on shared Work Item IDs.
  - `[low]` `[reject]` (blind) Test paths and seed constant duplicated — cosmetic.
  - `[low]` `[reject]` (blind) Week range not defined in `delivery_contracts.source` — `Program.weeks` is the contract; a new constant adds surface with no consumer yet.
  - `[low]` `[reject]` (blind) `get_program` may disagree with `list_programs` — same as the cross-week row.
  - `[low]` `[patch]` (blind) README does not say what `--data-root` must hold — one sentence added.
  - `[false]` `[reject]` (blind) Review diff omits uv.lock and committed data — uv.lock adds only the `mcp` line (read by triage); committed data is generated and byte-checked against a fresh run by a test.
  - `[false]` `[reject]` (intent audit R1) Resources not exposed — the AC asks for read operations and none for writing; tools-only is the spec's stated design to leave no path-shaped input.
  - `[false]` `[reject]` (intent audit R3) Traversal tests probe a field never used as a path — that is the guarantee by construction; real path escapes are covered by the symlink tests.
  - `[low]` `[reject]` (intent audit R6) `mcp_types` imported but not declared — it is pinned exactly (`mcp-types==2.3.0`) by `mcp==2.3.0`; declaring it would widen a shared file.
  - `[false]` `[reject]` (intent audit R5) Overlap with Story 1.8's no-held-out check — the tests are independent and both pass; no conflict.
  - `[false]` `[reject]` (intent audit R5) Ignore rules do not cover custom `--out` paths — out of the generator's default roots by definition; Story 1.8 writes throwaway seeds to tmp.

## Design Notes

Tools, not resources: a resource URI is a path-shaped string the client controls; typed `(program_id, week)` arguments leave nothing to traverse. The source interface lives in `delivery_contracts.source` so Story 2.1's SourcePort adapter uses the same operation and dataset names. The dev answer key is committed because Epic 4 evals and the prompt-leak check read it; only held-out data is barred (D4).

## Verification

**Commands:**
- `uv run ruff format --check . && uv run ruff check . && uv run mypy && uv run lint-imports && uv run pytest` -- expected: all pass.
- `uv run python -m mcp_delivery_data.server` -- expected: waits on stdio.

## Auto Run Result

Status: done

**Summary.** `python -m mcp_delivery_data.server` serves one seed's committed weekly snapshots over MCP stdio through seven read-only tools (`list_programs`, `get_program`, `get_work_items`, `get_staffing`, `get_finance`, `get_context`, `get_transcripts`), keyed by Program ID and week. It has no resources, templates, prompts or write operations. The source interface (operations, datasets, models) lives in `delivery_contracts.source`. The development seed 42 output and its answer key are committed; every other generator output is git-ignored.

**Files changed.**
- `pyproject.toml`, `uv.lock` -- `mcp==2.3.0` pinned exactly.
- `src/delivery_contracts/source.py` -- source interface vocabulary.
- `src/mcp_delivery_data/server.py` -- the read-only server, data-root guards, CLI.
- `.gitignore` -- ignore generator output except seed 42.
- `src/mcp_delivery_data/data/42/`, `evals/answer_keys/42/answer_key.json` -- committed development seed.
- `README.md` -- where the data lives, how to start the server.
- `tests/delivery_contracts/test_source.py`, `tests/test_source_contract.py`, `tests/mcp_delivery_data/test_server.py`, `tests/mcp_delivery_data/test_committed_data.py` -- tests.

**Review.** 29 findings: 10 patched (2 medium, 8 low, counting the duplicate case-sensitivity rows separately), 1 deferred (planned_value week 11, pre-existing), 18 rejected with reasons in the triage log.

**Deviation noted.** The task AC "every record with a `week` field has week ≤ N" excludes `planned_value`, the baseline plan, which is known in full from week 1 (`PLAN_DATASETS`). The server stays byte-faithful to the generator.

**Follow-up review:** false. Two medium entries were patched (contract wording/order, stdio timeout), but both are test-side changes confirmed by the green suite; no unverified risk remains to name.

**Verification.** ruff format --check, ruff check, mypy (131 files), lint-imports (11 kept), pytest 1379 passed, coverage 99.17%.

**Residual risks.** The server's tool outputs are untyped (`dict[str, Any]`); Story 2.1's adapter must validate with `DATASET_MODELS`. Committed seed 42 must be regenerated whenever the generator changes (a test fails with the drift).

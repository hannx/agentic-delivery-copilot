# ADR 0002: MCP as the source interface

- **Status:** Accepted, built
- **Date:** Decided 2026-11-25 (architecture spine); recorded 2026-12-02
- **Grounded in:** AD-2, AD-3, AD-15 of the [architecture spine](../../_bmad-output/planning-artifacts/architecture/architecture-agentic-delivery-copilot-2026-11-25/ARCHITECTURE-SPINE.md); NFR-1, NFR-2, FR-7, FR-8

## Context

The copilot reads Work Items, finance, staffing, context and Transcripts. In the MVP this is synthetic data; later it is Jira, GitHub or Teams. Agents, Skills and guardrails must not change when the source changes (NFR-1), and adding a source should mean adding one connector (NFR-2). The data must be read-only, and the hidden answer key must be out of reach.

## Decision

Program data is served by a separate, read-only MCP server, [`src/mcp_delivery_data/server.py`](../../src/mcp_delivery_data/server.py) (`mcp==2.3.0`). It offers seven tools and nothing else (no resources, prompts or writes), and refuses a data root near the answer key.

The operations and datasets are defined once in [`delivery_contracts/source.py`](../../src/delivery_contracts/source.py). The copilot sees them only through SourcePort ([`ports/source.py`](../../src/delivery_copilot/ports/source.py)), implemented by an MCP client adapter ([`adapters/source_mcp.py`](../../src/delivery_copilot/adapters/source_mcp.py)). That adapter validates every record into Pydantic models, quarantines and counts invalid ones, turns a failing operation into a data gap, and marks all free text as untrusted.

Agents never connect to the MCP server (AD-15). They get in-process tools that read the already validated week ([`agents/toolbox.py`](../../src/delivery_copilot/agents/toolbox.py)). Import-linter contracts in [`pyproject.toml`](../../pyproject.toml) keep the copilot from importing the server package, and the server from importing the copilot (AD-2).

## Alternatives

- **Read files directly from Python.** Simplest. It lost because the boundary would be a folder layout, not an interface: a real connector would need a different code path, and agents could be handed file access.
- **Give agents the MCP server as a tool.** The common MCP pattern. It lost because source text would reach the model before validation, quarantine and untrusted-text marking, and every agent would need its own guard on raw tool output.
- **A Python interface only (no MCP).** Clean, but leaves no demonstration of the protocol real connectors are likely to offer, and nothing a second client could reuse.

## Consequences

- One contract test, [`tests/test_source_contract.py`](../../tests/test_source_contract.py), checks every source against the same interface.
- A Run can turn a source operation off per Program or per run; the Run Report shows the gap instead of failing (NFR-4).
- The copilot starts the server as a child process for each run; this costs start-up time but keeps the two packages independent.
- Real connectors (Jira, GitHub, Teams) are post-MVP. Each is one more SourcePort adapter or MCP server mapping to `delivery_contracts`.

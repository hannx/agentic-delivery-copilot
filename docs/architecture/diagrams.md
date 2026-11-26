# Architecture diagrams

Diagrams for the README and ADRs. Source of truth: the architecture spine (`_bmad-output/planning-artifacts/architecture/.../ARCHITECTURE-SPINE.md`); `AD-n` refers to its decisions. All diagrams are Mermaid and render on GitHub.

## 1. System context

Who and what the copilot talks to. Everything runs on the author's machine; data is synthetic.

```mermaid
flowchart LR
  DM([Delivery Manager]) -->|CLI: run, review, finalise| CP[Agentic Delivery Copilot]
  TL([Tech Lead]) -. Slack, Phase 2 .-> CP
  CP -->|read-only MCP| SRC[(Synthetic Program data:<br/>Work Items, finance, Transcripts)]
  CP -->|model calls| ANT[Anthropic API<br/>Sonnet, Opus, Haiku]
  CP -->|traces| LF[Langfuse Cloud]
  CP -->|Run Report HTML<br/>SteerCo Pack .pptx| OUT[(runs/)]
  EV[Eval runner] -->|judge calls| MIS[Mistral API]
  EV --> CP
```

## 2. Ports and adapters (AD-2)

The domain core has no I/O. Arrows show allowed imports; import-linter enforces them in CI.

```mermaid
flowchart TB
  subgraph Core[Core: pure Python]
    CON[delivery_contracts<br/>shared schemas]
    DOM[domain<br/>Fact Registry, EVM, margin,<br/>Signal linking, checks]
  end
  subgraph App[Use cases]
    APP[application<br/>Weekly Run, Follow-up Run,<br/>review, verification gate]
    AG[agents<br/>prompts, Skills, tools]
  end
  PORTS{{ports<br/>Source, State, RunStore, Artifact,<br/>Messaging, LLM, Trace, Clock}}
  subgraph Out[Adapters]
    A1[MCP source client]
    A2[SQLite state]
    A3[HTML and pptx renderers]
    A4[Slack]
    A5[Claude / judge clients]
    A6[Langfuse]
  end
  APP --> DOM
  APP --> PORTS
  AG --> PORTS
  AG --> DOM
  DOM --> CON
  A1 & A2 & A3 & A4 & A5 & A6 --> PORTS
  BOOT[bootstrap: composition root] --> APP
  BOOT --> Out
```

## 3. Weekly Run: code-controlled pipeline (AD-1)

Code fixes the order of steps. Agents fill in judgment, never arithmetic.

```mermaid
flowchart LR
  S[(Source)] -->|MCP, read-only| L[Load and mark<br/>untrusted text]
  L --> C[Compute<br/>Fact Registry]
  C --> A1[Risk Analyst]
  C --> A2[Finance Analyst]
  C --> A3[Scope Analyst]
  A1 & A2 & A3 --> M[Merge and link<br/>Signals]
  M --> G1{Gate}
  G1 -->|fail, max 2 retries| A1
  G1 --> W[Pack writer]
  W --> G2{Gate}
  G2 -->|fail, max 2 retries| W
  G2 --> R[Render from<br/>effective state]
  R --> RV[(review/)]
  RV --> D[DM review]
  D --> F[(final/)]
  D --> ST[(State, append-only)]
```

## 4. Follow-up Run: orchestrator agent (AD-1)

Used where the path is not known in advance. Its answer goes through the same gate.

```mermaid
sequenceDiagram
  actor DM
  participant O as Orchestrator (Opus)
  participant SA as Subagent (Sonnet)
  participant T as Deterministic tools
  participant FR as Fact Registry
  participant G as Verification gate
  DM->>O: Why did Bank Gateway burn grow?
  O->>T: query burn by Work Item
  T->>FR: register result as facts
  T-->>O: fact IDs
  O->>SA: read related Transcripts
  SA-->>O: Signals with citations
  O->>G: draft answer with [[fact:id]] tokens
  G-->>DM: checked answer, values filled in by code
```

## 5. Numbers: Fact Registry (AD-5)

The LLM never writes a computed number.

```mermaid
flowchart LR
  D[(Source data)] --> CALC[Domain calculations]
  CALC --> FR[Fact Registry<br/>id, value, unit,<br/>audience, sources]
  FR -->|fact IDs only| AG["Agent writes: margin fell to [[fact:margin.program]]"]
  AG --> CHK{Number check<br/>and client-safe check}
  CHK --> REN[Renderer substitutes<br/>formatted values]
  FR --> REN
  REN --> OUT[Run Report / SteerCo Pack]
```

## 6. Signal identity across weeks (AD-6)

One link function serves the Run Report, Overrides and the eval matcher.

```mermaid
flowchart TB
  N[New Signal this week<br/>category + anchors] --> Q{Open Signal with same category<br/>and a shared specific anchor?<br/>Workstream counts only if<br/>neither has a specific one}
  Q -->|yes| ON[Ongoing: keep signal_id,<br/>add anchors, keep Overrides]
  Q -->|no| NEW[New: code assigns signal_id]
  OLD[Open Signal not linked this week] --> CL[Closed]
```

## 7. Where checks fire (AD-7)

Each check is written once and enforced where it can see the thing it checks.

```mermaid
flowchart LR
  subgraph Checks[One implementation per check: domain]
    K[CheckResult functions]
  end
  K --> H[SDK hooks:<br/>tool allow-list, write guard, budget]
  K --> AD[Adapters:<br/>source marking, injection flag,<br/>trace redaction, send routing]
  K --> GT[Verification gate:<br/>citations, speakers, numbers,<br/>client-safe, placeholders, style]
  H & AD & GT --> EL[(Error Log, one entry shape)]
```

## 8. Run lifecycle (AD-14)

```mermaid
flowchart LR
  RUN[Weekly Run] --> REV[(review/<br/>draft v1)]
  REV -->|DM edit| V[(review/<br/>new version)]
  V -->|DM edit| V
  REV -->|DM finalises| FIN[(final/<br/>immutable)]
  V -->|DM finalises| FIN
  FIN -.-> DEL[review/ deleted]
```

Each DM edit creates a new numbered version; finalisation requires all checks to pass or a written justification.

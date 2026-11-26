# Build log

How this project is built with AI: which agent did what, where a human decided, and what it cost in time.

| Date | Phase | Tool / agent | What happened | Human decision | Time |
|---|---|---|---|---|---|
| 2026-11-24 | Setup | Claude | Checked Node/Python, installed BMAD v6.12.4 (Claude Code + Cursor), created repo layout, added tech research to `docs/research/` | Stack, BMAD, synthetic data, tech list from job ads | |
| 2026-11-24 | Analysis | Claude, BMAD product-brief workflow (fast path) | Drafted brief from research with tagged assumptions; two revision rounds; decisions logged in `.memlog.md` | Budget flexible; primary message = embedding AI into team workflow; steerco pack to Must; operating-model note, Slack approval, build log accepted | |
| 2026-11-26 | Build (Story 3.1) | Claude Code, worktree session | Added LLMPort with Claude Agent SDK (0.2.189, exact pin), fake, recording and replay adapters, per-role model settings and the `copilot-agents` runtime plugin. Skill spike, offline and $0: the bundled CLI (2.1.332) started with the adapter's argv, a temp HOME with a user Skill, a dead local API URL and a dummy key loaded neither the user Skill nor the repo's `bmad-*` Skills, and did load the product plugin; a control run with `user,project` settings loaded both. Chosen way: `setting_sources=[]` + `--plugin-dir` for the runtime folder + an explicit `skills` list; kept as a pytest test | Product Skills only via the local plugin; effort defaults per role to be confirmed by evals | |

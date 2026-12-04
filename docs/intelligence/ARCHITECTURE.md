# Architecture: who does what

The principle is that each part does the cheapest thing it can do reliably, and nothing is decided twice.

```
 Owner ── request (ticket) ──► Controller (autopilot/app)
                                 │  quality.build_checklist   deterministic checklist (no model)
                                 │  workflow.classify          class + visual/large modifiers + skills (no model)
                                 │  prompt = brief + workflow section (~1.2 KB) + checklist section
                                 ▼
                               Runner (agent/runner.py, isolated container)
                                 │  per-task skills folder: links to ONLY the chosen skills
                                 │  opencode.json: skills.paths = [that folder]
                                 ▼
                               OpenCode (one session)  ◄──►  Model (through NOVA's proxy, budgeted)
                                 │  lists skill name + description; loads a body only on use
                                 │  runs CLI tools itself: playwright-cli, search.py, impeccable detect, tests
                                 ▼
                               Workspace files (+ DESIGN.md / PRODUCT.md / AGENTS.md, published with the change)
                                 │
                               Runner /verify  ── syntax · tests · nova-browser-check · axe · impeccable detect
                                 ▼
                               quality.judge   verified | unverified | failed  (+ advisory design check)
                                 ▼
                               Owner accepts (human acceptance stays separate)
```

| Layer | Responsibility | Never does |
|---|---|---|
| **Controller** | Checklist, classification and skill choice; budget; verdict; corrections; what the owner sees | Call a model to classify; trust the agent's report as evidence |
| **Runner** | Workspace, OpenCode config, per-task skill folder, collecting trusted facts (`/verify`) | Decide the verdict; expose anything outside the container |
| **OpenCode** | The single agent session, native skill discovery and loading, tool execution | Run subagents (NOVA's run rules forbid them) |
| **Skills** (`agent/skills`) | Methodology the agent loads when it reaches that step | Load on every turn (no bootstrap skill) |
| **CLI tools** | Deterministic work: browser (`playwright-cli`), design database (`search.py`), design detector (`impeccable`) | Call models; send telemetry (disabled) |
| **Local knowledge** | `workflow.json` and `skills-registry.json` (controller); DESIGN.md, PRODUCT.md and AGENTS.md (project, in git) | Vector databases, embeddings, hidden memory |
| **Quality Engine** | Independent verification after the run; bounded corrections in the same session | Treat the design detector as pass/fail of taste |
| **Model** | Understanding, judgement, implementation | Classification, verification, skill selection |

## Why these boundaries

- **Classification lives in the controller.** It already has the request, the ticket type and the checklist, and a
  regex classifier costs about 0.1 ms. A model classifier would cost one call per task and could not be audited.
- **Skills are chosen per task, not all listed.** OpenCode puts every discovered skill's name and description into
  the system prompt of every request. Listing all 8 costs 2 851 characters per request; a backend task needs 985
  (measured).
- **Links, not copies.** The runner creates `t<id>/skills/<name>` → `/usr/local/share/nova/skills/<name>`. OpenCode
  1.19.5 follows them (observed in `dev/workflow_e2e.py`), so there is no copying of the 3.6 MB design database per task.
- **CLI over MCP.** Every capability needed here is a command. An MCP server would add a tool schema to every request
  (the existing `tools_bytes` stayed at 21 178).
- **Project memory is in git.** DESIGN.md, PRODUCT.md and AGENTS.md are files OpenCode already reads (AGENTS.md
  natively). Because they are published with the change, the owner reviews every "learned" fact in the PR.
- **The design detector is a fact, not a verdict.** It is run by the runner (trusted code, after the agent's process
  ended), judged by the controller, and is advisory by design.

## Compatibility

- **Older runner + new controller:** the extra `skills` key is ignored and every installed skill is listed, which is
  the previous behaviour. The `design` spec is ignored, so the judge shows the design check as "skipped".
- **New runner + older controller:** no `skills` key, so the previous behaviour applies (`task_skills_dir`).
- **Settings:** `agent_workflow_intelligence=false` sends exactly the previous prompt and payload (a test checks
  this). `agent_design_intelligence=false` removes only the visual modifier.

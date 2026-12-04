# Implementation roadmap

## Immediate (in this PR)

1. Deterministic classifier with 9 classes, the visual and large modifiers, and the stages and skills per task
   (`app/workflow.py` plus `intelligence/*.json`).
2. Native OpenCode skills, vendored with their licences:
   - from Superpowers: systematic-debugging, test-driven-development, verification-before-completion, writing-plans;
   - from Anthropic: frontend-design;
   - UI/UX Pro Max;
   - the new NOVA skill `nova-design`.
3. Per-task skills folder in the runner: only the chosen skills are listed (measured savings in BENCHMARKS.md).
4. Run rules in the prompt: no human questions, BLOCKED after three failed fixes, inline plans, no subagents.
5. Impeccable detector in the image (telemetry off). The quality gate runs it on changed interface files as an
   advisory check, and the findings are passed to the agent in corrections.
6. DESIGN.md, PRODUCT.md and AGENTS.md as reviewable project memory, published with the change.
7. UI: the "How NOVA set up this task" card; Settings → Agent tools switches.
8. Tests, a real-process e2e, and these documents.

## Done after (universal operability, OPERABILITY.md)

1. Every browser check activates each visible control (desktop click, phone tap) and observes its effect; exports
   must produce a valid file.
2. Primary workspace, collapsible panels, rotation, touch gestures, hover-only and phone reach checks, chosen by
   scope (`workflow.operability`).
3. `.nova/controls.json`: control outcomes declared by the agent, executed by NOVA.
4. Mandatory operability criteria for significant new visual apps; `nova-operability` skill; reuse-first run rule.
5. Nine regression fixtures run with the real browser in CI.

## Lightweight, next

| Item | Why | Cost |
|---|---|---|
| **Stuck detector** over OpenCode's event log: same tool and input with the same output 4×, the same error 3×, an A/B/A/B alternation 6× (OpenHands thresholds) → stop the run early with a clear reason | Saves the credits of runs that loop | Runner-side, deterministic |
| **Measure W1–W8** (BENCHMARKS.md §3) on the owner's budget | Know whether B beats A before tuning more | Model credits, owner-approved |
| **Owner design preferences** as their own setting (palette or fonts to prefer or avoid), inserted only on visual tasks | Today they go through the general Notes | Small |
| **Classifier tuning from data:** log class, outcome and owner acceptance per task, and review misclassifications monthly | Improve without a model | Small |
| **WebKit in the agent image** (`playwright install webkit`, about 90 MB) so the full matrix also runs Safari's engine | Catches Safari-only layout bugs; emulation only | Image size |
| **Operability card in the task Overview**: per-device findings with NOVA's screenshots | Easier review of device failures | Small (UI) |
| **"Design" card in the task Overview**, with detector findings grouped by file | Easier review | Small (UI) |

## Optional, advanced

- OpenSpec-style change specs for very large requests (`.nova/spec.md` with proposal, requirements and tasks), only
  when a ticket exceeds a size threshold.
- A vision-model look at NOVA's screenshots as a *subjective* advisory check, behind an explicit per-request option,
  because it costs a model call.
- Project-level DESIGN.md validation (tokens parse, contrast of declared colour pairs), deterministic.
- An Impeccable `live`/`critique`-style review only on demand from the owner, never automatic.

## Rejected

| Item | Reason |
|---|---|
| `using-superpowers` bootstrap / Superpowers OpenCode plugin | Forces skill loads on every message |
| `brainstorming` skill | Human-in-the-loop Q&A; NOVA runs unattended |
| Subagent and parallel-agent skills | Multiply model calls; NOVA keeps one session |
| Full Impeccable skill | Interview, decision page and subagents by design |
| OpenSpec CLI | Duplicates Service Desk tickets |
| Replacing OpenCode with the OpenHands runtime | Discards recovery, quality gate and REA integration for no measured gain |
| MCP servers for design or browser | CLI and skills suffice; MCP adds tool schemas to every request |
| Vector database / embeddings for project memory | Text files in git are reviewable and enough at this scale |
| Model-based request classification | Costs a call per task and cannot be audited |

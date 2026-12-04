# Adaptive workflow

Source of truth: [`workflow.json`](workflow.json), which is identical to `autopilot/app/intelligence/workflow.json`
(a test checks this). Code: `autopilot/app/workflow.py`.

## Stages

UNDERSTAND → CLASSIFY → RESEARCH → DESIGN → PLAN → PREPARE → IMPLEMENT → VERIFY → REFINE → DELIVER → LEARN

- Stages are **guidance inside one OpenCode session**, not separate agents or model calls.
- CLASSIFY is done by NOVA before the run, so the agent never spends a call on it.
- A stage that is not listed for a class is skipped. A *conditional* stage is named with its condition, for example
  "plan (the root cause spans several modules)".
- VERIFY is done twice. The agent verifies its own work (verification-before-completion, playwright-cli, the
  detector), then NOVA verifies independently (the quality gate).
- LEARN means one line in AGENTS.md or DESIGN.md, published with the change.

## Classes (matching order)

1. **A specific ticket type decides:** analysis, research, infrastructure, bug, 3d, creative.
2. **Otherwise the first class with a keyword** in the description or criteria wins, in this order: infrastructure,
   bugfix, redesign, new_app, visual_3d, simple. *Simple* also requires a description of at most 400 characters.
3. **Otherwise:** feature.

| Class | Stages | Skills (before modifiers) | Guidance |
|---|---|---|---|
| analysis | understand, research, verify, deliver (+ plan/implement if requested) | verification-before-completion | REA as the request says; cite evidence |
| research | understand, research, deliver | — | sources first, recommendation, no code changes |
| infrastructure | understand, research, plan, implement, verify, deliver | systematic-debugging, verification-before-completion | inspect first, rollback path, owner's steps |
| bugfix | understand, research, implement, verify, deliver (+ plan if multi-module) | systematic-debugging, test-driven-development, verification-before-completion | reproduce, root cause, failing test, smallest fix |
| redesign | understand, research, design, plan, implement, verify, refine, deliver, learn | verification-before-completion | keep every function, replace the look deliberately |
| new_app | understand, research, design (if UI), plan, prepare, implement, verify, refine, deliver, learn | writing-plans, verification-before-completion | mature libraries, core flow end to end first |
| visual_3d | understand, research, design, plan, implement, verify, refine, deliver | verification-before-completion | mature renderer, the scene really renders and reacts |
| simple | understand, implement, verify, deliver | verification-before-completion | only what is asked, match the existing code |
| feature (default) | understand, research, implement, verify, deliver (+ plan if large, learn if a fact was verified) | test-driven-development, verification-before-completion | follow the architecture, add tests where they exist |

## Modifiers

- **Visual.** Applies when the ticket type is design/creative/3d, the class is marked visual, or the request mentions
  an interface (the same interface regex as the quality gate). It never applies to analysis or research.
  - *small:* `nova-design`, `playwright-cli`
  - *full* (new_app, redesign, visual_3d, or large): `nova-design`, `frontend-design`, `ui-ux-pro-max`,
    `playwright-cli`, plus the stages design and refine
- **Large.** Applies above 1 500 characters or above 6 checklist criteria. It adds `writing-plans` and the plan stage.
- **No TDD for visual_3d and redesign.** The browser gate verifies those.

## Run rules (always in the prompt section)

- Nobody answers questions during a run. Where a reused skill says "ask your human partner", "the user" or "the
  client", the agent writes the assumption in its report and continues.
- If three fixes for the same problem fail, the agent stops with `STATUS: BLOCKED` and the open question. This comes
  from systematic-debugging's own rule.
- Plans go to `.nova/plan.md` and are carried out in the same session: no subagents, no separate review step. This
  overrides writing-plans' default of `docs/superpowers/plans/` plus a subagent hand-off.

## Specialized flows (examples, from the tests)

| Request | Class | Visual | Skills |
|---|---|---|---|
| "Make the button on the settings page green instead of blue." | simple | small | nova-design, playwright-cli, verification-before-completion |
| "Build an audio-reactive Three.js city…" (Creative) | visual_3d | full | nova-design, frontend-design, ui-ux-pro-max, playwright-cli, verification-before-completion |
| "The /api/export endpoint crashes with a traceback…" | bugfix | — | systematic-debugging, test-driven-development, verification-before-completion |
| "Create a website for a bakery…" | new_app | full | the design set + writing-plans + verification-before-completion |
| "Analyse the login page of example.com…" (Analysis) | analysis | — | verification-before-completion |
| "Compare charting libraries for our dashboard UI." (Research) | research | — | — |

## Example prompt section (new website, 1 279 characters)

```
## NOVA workflow for this task (New application, visual interface)
Stages, all in this one session: understand → research → design → plan → prepare → implement → verify → refine → deliver → learn.
Choose mature libraries for the hard parts, build the core flow end to end first, then the rest.
Skills chosen for this task (load each with the skill tool when you reach its step): `nova-design`, `frontend-design`, `ui-ux-pro-max`, `playwright-cli`, `writing-plans`, `verification-before-completion`.
Design: follow the project's DESIGN.md if it exists; for new work or a redesign write PRODUCT.md and DESIGN.md first (see `nova-design`). NOVA runs a design detector on the changed files after your run.
Run rules: nobody answers questions during the run — …
Learn: when you verified a reusable project fact …
```

## Follow-ups and revisions

The classification is stored per task (`task_workflow_<id>`). Follow-up messages and automatic corrections send the
same `skills`, so the session keeps the same skill set. The prompt section is sent only in the first prompt; the
session already holds it afterwards.

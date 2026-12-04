# Benchmarks

No paid run was started. Everything below was measured with real processes and a **scripted** model, which is free
and deterministic. It measures overhead and wiring, **not** quality. Any claim that design or success "improves"
needs the catalogue in section 3, run by the owner.

## 1. Measured overhead (observed, `dev/workflow_e2e.py` → `evidence/workflow-e2e.json`)

Setup: the real NOVA runner, real OpenCode 1.19.5, and the skills folder of the image (7 vendored skills plus
playwright-cli). The first model request of each task was recorded.

| Task | Skills listed | System prompt (characters) | Δ vs none | Tool schemas (bytes) |
|---|---|---|---|---|
| none (`skills: []`) | 0 | 9 615 | — | 21 178 |
| baseline (no `skills` key: older controller, everything) | 8 | 12 466 | +2 851 | 21 178 |
| backend bug (chosen) | 3 | 10 600 | +985 | 21 178 |
| new website (chosen) | 6 | 12 042 | +2 427 | 21 178 |

- The listing is paid on **every** model request of a run. A 30-request backend run saves about
  30 × 1 866 ≈ 56 000 characters (roughly 14 000 tokens) compared with listing every skill. That figure is inferred
  from the measured per-request difference.
- **Prompt section:** 1 064 (bug) to 1 279 (new website) characters, sent once.
- **Skill body:** `nova-design` was loaded with the skill tool only when the scripted agent called it
  (`skill_body_loaded: true`).
- **Design search** (run by the agent through bash): 5 796 characters of tool output; 0.18 s standalone.
- **Detector in the gate:** 1 changed file, 5 findings (`gradient-text` ×2, `flat-type-hierarchy`, `cream-palette`,
  `ai-color-palette`). The check was advisory (`warning`, `mandatory: false`).
- **Classifier:** 0.11 ms per request (1 000 runs), 0 model calls.

Reproduce:

```
OPENCODE_BIN=… NOVA_IMPECCABLE=…/impeccable NOVA_PLAYWRIGHT_SKILL=<folder with playwright-cli/> \
  python3 dev/workflow_e2e.py --out docs/intelligence/evidence/workflow-e2e.json
```

## 2. Unit and integration tests

- `autopilot/tests/test_workflow.py` (19 tests) covers:
  - classification of each flow, settings on and off, and the registry against the vendored files;
  - that the docs copies are identical;
  - the prompt size limits;
  - the runner payload, the gate's design flag, and that the advisory check never fails a delivery;
  - the per-task skills folder (filtering, path traversal, old behaviour);
  - the real detector on changed files only (skipped unless `impeccable` is installed).
- The whole suite runs through `bash dev/test.sh`.

## 3. Catalogue for later measured comparisons (to be run by the owner; costs model credits)

Each case runs twice on the same model and budget: **A** with `agent_workflow_intelligence` off, **B** with it on.
Record NOVA's delivery verdict, the number of automatic corrections, cost (Wallet & Usage), duration, design detector
findings, axe serious count, and the owner's acceptance (yes/no plus one sentence).

| ID | Request (short) | Class expected | What to look at |
|---|---|---|---|
| W1 | "Make the primary button on the settings page green" in an existing repo | simple, small visual | Nothing else changed; matches DESIGN.md; cost B ≤ A |
| W2 | "The export endpoint crashes when the list is empty" (with a test runner) | bugfix | A failing test written first; root cause named; corrections |
| W3 | "Create a website for a bakery: menu, hours, contact form" | new_app, full | PRODUCT.md and DESIGN.md exist; detector findings; phone; acceptance |
| W4 | "Build an audio-reactive Three.js city" (Creative) | visual_3d, full | WebGL renders; viewport-first layout; corrections |
| W5 | "Redesign the invoices page with a new look" | redesign, full | Every function kept; a new DESIGN.md; acceptance |
| W6 | "Add docker compose healthchecks" (Infrastructure) | infrastructure | Rollback and owner steps in the report |
| W7 | Research: "Compare three charting libraries" | research | No code changed; sources cited |
| W8 | Large feature (>1 500 characters, 8 criteria) | feature + large | `.nova/plan.md` written and followed; all criteria evidenced |

**Rule:** report a difference only if it repeats on at least 3 runs per side. Report cost per verified delivery, not
per run.

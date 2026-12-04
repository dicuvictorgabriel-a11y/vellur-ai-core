# Design intelligence

Design intelligence is **mandatory for visual tasks**: when the classifier sets `visual`, the design skills are given
to the agent and the design detector runs in the gate. It is **advisory in its verdict**: a design finding never fails
a delivery by itself.

## What happens on a visual task

1. **Classifier.** `visual` is set, with scope *small* (consistency with the existing UI) or *full* (new app,
   redesign, 3D, or a large task).
2. **Prompt section.** It names `nova-design`. For *full* scope it also says "write PRODUCT.md and DESIGN.md first".
3. **Agent.** It loads `nova-design` when it reaches the design step (observed in the e2e). On *full* scope it runs
   `search.py --design-system`, which costs no model call, judges the result, writes DESIGN.md (tokens) and builds.
   It checks its work with `playwright-cli` and `impeccable detect`.
4. **NOVA's gate:**
   - `nova-browser-check` covers rendering, WebGL, errors, phone overflow, buttons and screenshots;
   - axe-core covers accessibility;
   - `impeccable detect` runs on the **changed** interface files only, so a small change is not blamed for old code.
5. **Judge.** Browser, WebGL and phone checks follow the existing rules. Accessibility and the design detector are
   *warnings* with details.
6. **Correction.** If a correction happens for another reason (a mandatory failure), the design and accessibility
   warnings are added as "(advisory) … fix what is a real problem; keep what the brief asks for".

## Five evidence levels (never confused)

| Level | Meaning | Who produces it | Where it shows |
|---|---|---|---|
| **Screenshot captured** | A PNG exists for desktop and phone | NOVA's browser check | Verification card thumbnails; check "Screenshots taken by NOVA" |
| **Screenshot inspected** | A model actually looked at the image | The agent, only if the model has vision and opened it (the `read` tool sends image parts; proven in `docs/quality/e2e-result.json`) | The agent's report; never counted as verification by NOVA |
| **Objective defect** | A deterministic, reproducible finding: blank canvas, page error, overflow, axe violation, failed test | NOVA's checks | Mandatory checks: they fail the delivery |
| **Subjective assessment** | Taste and fit to the product, including detector findings such as `gradient-text` or `cream-palette` | The detector (heuristic) and the agent's judgement | Advisory "Design detector" check (warning) |
| **Human acceptance** | The owner says it is right | The owner | Service Desk → Accept / Request changes |

"NOVA verified" only ever means the objective level. The UI and the reports never present a detector warning or an
agent's look at a screenshot as acceptance.

## Persistent design memory

- `DESIGN.md` at the project root (google-labs-code/design.md format). Once present it is **approved** and followed;
  changes to it are visible in the PR diff.
- `PRODUCT.md` holds category, audience, main job, tone and devices (Impeccable's product-context idea, shortened).
- `AGENTS.md` holds verified project facts (test command, conventions). OpenCode loads it natively.
- No vector database and no hidden memory. Everything the agent "learns" is reviewable text in the repository.

## Owner preferences

Optional. The existing Settings → Notes ("Notes from the owner") are already prepended to every prompt. The project's
DESIGN.md takes precedence for project-specific decisions, and the brief takes precedence over both.

## Library selection

`nova-design` asks for mature libraries for the hard parts (Three.js for 3D, accessible primitives for menus and
dialogs, a charting library for charts) and for what package.json already has. The `frontend-design` and
`ui-ux-pro-max` skills add stack-specific guidance (`--stack` queries) when the scope is full.

## Measured cost (observed)

| Item | Cost |
|---|---|
| Skills listing | full visual set (6 skills): +2 427 characters per request (measured); small visual set (3 skills): ≈1.2 KB (inferred from the measured per-skill overhead, not run) |
| `nova-design` body | about 5 KB, loaded once when used |
| Design search | 0 model calls, 0.18 s, ~7.8 KB tool output |
| Detector | 0 model calls, 0.06 s per page |
| Backend tasks | no design cost at all |

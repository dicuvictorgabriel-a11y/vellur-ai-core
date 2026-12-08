# NOVA quality gate (2026-12-03)

**Problem.** In the REA benchmark ("Ring City visual engine") the agent reported `STATUS: success` although a
mandatory feature was missing and it had never looked at its own page. NOVA had no browser on the agent's PATH, and the
guide told the agent that "basic static website checks do not require Chromium". The task finished with 0 screenshots
and the outcome came only from what the agent said about itself.

**Fix.** The agent's own claim is no longer enough. After every run that ends normally, NOVA's own code checks the
workspace: syntax, the project's tests, and a real headless Chromium on the preview (WebGL2, empty canvases, page
errors, phone width, buttons, axe-core). It also checks the agent's todo list and the files the agent cites. The
controller then decides the delivery state.
- If the check fails, NOVA continues **the same OpenCode session** with specific feedback, at most 2 times by default.
- If it cannot check (for example, no browser), the result is `unverified`, never `completed`.

## Investigation of the benchmark failure

| Question | Finding | Status |
|---|---|---|
| Model | `vellur-coder` (owner's screenshot: $0.60, 344 events, 10 files) | verified (screenshot) |
| Original prompt delivered | yes: tickets send description + acceptance criteria | verified (code) |
| Expected Output delivered | only for `analysis` tickets (`tickets._prompt`); this one included it in the description | verified (code) |
| Context truncation | `_prompt` cut the **tail** at 20 000 characters, which dropped acceptance criteria first on long requests | verified defect (code); whether it hit this benchmark depends on its length, not confirmed |
| Termination reason | normal exit, final report `STATUS: success`; that word was not parsed (fixed in #51) | verified |
| Browser available | `chromium` not on PATH; the guide never said where the headless shell is; the Dockerfile browser step could fail silently (`\|\| echo WARNING`) | verified (code); whether the server image has the browser is **not** verified: use Settings → Agent tools → Run browser check |
| Visual inspection | guide said static sites need no browser and "Do not take screenshots"; 0 screenshots | verified |
| Completion classification | outcome used only the agent's claim and its last command; no NOVA-run check | verified |

REA itself was not changed: nothing showed a defect in it.

## Selected tools

| Tool | Version | License | Role | Why |
|---|---|---|---|---|
| **@playwright/cli** | 0.1.25 (pins playwright-core `1.66.0-alpha-2026-11-18`) | Apache-2.0 | the agent's browser: `open`, `snapshot`, `click`, `console`, `resize`, `screenshot` | the CLI covered every needed capability; the skill is listed by name only (+306 characters per request, measured) instead of an MCP tool schema on every request |
| **playwright-cli skill** | from the CLI (`install --skills`) | Apache-2.0 | how-to for the agent | OpenCode 1.19.5 discovers skills natively (`skills.paths`), so no plugin was needed |
| **playwright-core** | the CLI's exact version | Apache-2.0 | `nova-browser-check` (NOVA's own verification) and `vellur-screenshot` | one browser revision for every client |
| **Chromium headless shell** | installed by that playwright-core | BSD | WebGL2 via SwiftShader (no GPU) | verified rendering here (desktop and 390 px) |
| **axe-core** | 4.14.1 | MPL-2.0 | light accessibility check (WCAG 2 A/AA; serious issues give a warning) | no dependencies, 3.4 MB |
| **Playwright Test** | 1.55.0 (frontend) | Apache-2.0 | NOVA's own UI tests (unchanged) | already in use |

The blank-canvas measurement needs no npm package. The PNG is decoded inside the browser, and canvases are measured
on a second capture where everything except `<canvas>` is hidden, so a HUD or a title over an empty canvas cannot pass.

## Rejected alternatives (with evidence)

- **opencode-todo-enforcer 0.1.0 (MIT).** Tested under `opencode run` with a scripted model. The plugin loaded (its
  debug tool was advertised) but never injected a continuation: `opencode run` exits at idle before its 2 s countdown.
  It also made the run 75–77 s instead of 2.4 s, needs ~86 MB of dependencies, and has no total limit or budget.
  **Adapted instead:** NOVA reads the agent's last `todowrite` from the recorded events, treats open items as a failed
  check, and uses its existing same-session continuation, with limits.
- **opencode-yaml-hooks 2026.3.29 (MIT).** Its hooks run inside the agent loop, which the agent controls, so they are
  not trusted evidence. `session.idle` has the same lifecycle problem. Native OpenCode has no post-run hook that
  `opencode run` waits for. **Instead:** the checks run in NOVA's runner after OpenCode has exited, and the controller
  judges the result.
- **@playwright/mcp 0.0.86.** Not needed: the CLI covers navigation, interaction, console, viewports and screenshots.
  Enabling both would add ~20 KB of tool schemas to every request.
- **promptfoo 0.127.0.** 35 MB unpacked plus a large dependency tree. It is useful as an *offline* benchmark, but not
  in the runtime path; the deterministic checks come first. NOVA does not run it automatically.
- **pixelmatch 8.0.0.** The check is "is anything drawn", not "does it match a baseline". In-browser pixel statistics
  are enough.
- **A paid reviewer or planner model per task.** Rejected for cost. The checklist is extracted deterministically from
  the request, and vision is used only on a correction (the agent opens NOVA's screenshot itself, and only if the
  model accepts images).

## How it works

1. **Checklist** (`autopilot/app/quality.py: build_checklist`). Built from the prompt NOVA already sends:
   - sources: acceptance-criteria bullets, then expected-output bullets, then request bullets and "must" lines (at most
     25);
   - levels: `mandatory`, `optional` ("optional", "if possible", …) and `conditional` ("if …", "when …");
   - needs, detected from the text: browser, WebGL, responsive, interaction;
   - revision feedback adds `R1`, `R2`, … (always mandatory);
   - the checklist is stored with the task (`kv task_quality_{id}`), so it survives continuations and revisions;
   - no model call is made to build it.
2. **Prompt.** About 0.9–1.1 KB once (measured: 929 characters for 3 criteria). Follow-ups get a one-line reminder.
   The agent must end with `## Acceptance`, one line per criterion, citing a file and an exact quote.
3. **Facts** (`agent/runner.py: verify_task`, `POST /tasks/{id}/verify`). NOVA's code, run after the agent's process
   has ended:
   - the files the agent cited exist inside the workspace and contain the quoted text;
   - the agent's last todo list;
   - changed files;
   - `node --check` and `py_compile` on changed files;
   - the project's declared tests (`npm test` if deps are installed, `pytest` if available);
   - for web work, `nova-browser-check` on the task preview (static or command mode) at 1440×900 and 390×844 (the
     full 6-viewport matrix for significant visual work, docs/intelligence/OPERABILITY.md):
     - page errors, console errors and failed same-origin requests;
     - which canvas contexts the page created, and whether each canvas has visible pixels;
     - horizontal overflow;
     - every visible control activated (click on desktop, tap on the phone) and its effect observed; exports must
       produce a valid file (2026-12-04, replaces "a click on up to 5 buttons");
     - for viewport apps: primary workspace, collapsible panels, rotation, touch gestures; hover-only controls;
       controls declared by the agent in `.nova/controls.json`, executed by NOVA;
     - axe-core;
   - REA calls and evidence for analysis tasks.

   Screenshots go to the task's shots (shown in the request) and to `.nova/verify/` (never published), so the agent can
   open them on a correction.

   Checks whose inputs are unchanged since they passed are reused (fingerprint), not run again.
4. **Judge** (`quality.judge`). Trusted facts decide the result; the agent's report can only *point* at evidence.
   - Each criterion ends as `verified` (a NOVA check covering it passed and the citation was found), `evidenced` (the
     citation was found but no check covers it), `missing` (no claim, or the citation was not found), `failed` (a
     linked check failed, or the agent said not done or n/a on a mandatory criterion) or `unverified` (a linked check
     could not run, e.g. no browser: a blocker, never a correction; changed 2026-12-04, it used to be `failed`).
   - Delivery:
     - `failed` if any mandatory check or criterion fails;
     - `unverified` if a needed check could not run (no browser, or the preview did not start);
     - `verified` only when everything passed.
5. **Outcome.**
   - The agent claimed completion and delivery is `failed`: the outcome becomes `needs_attention`, with the reason "The
     agent reported the task as complete, but NOVA's verification failed: …".
   - The agent claimed completion and delivery is `unverified`: the outcome becomes `unverified`.
   - `completed` therefore needs the agent's claim **and** NOVA's verification.
   - Human acceptance stays a separate step: the owner accepts or revises the request.
6. **Correction loop** (`AgentManager._corrections`). Starts only when delivery is `failed`, the agent claimed
   completion, and the run ended normally. Exception (2026-12-08, task 56): a Unity game whose code does not compile
   (NOVA's static check failed, or GitHub Actions classified the failure as `compile`) is corrected even when the agent
   wrote `STATUS: PARTIAL`; other PARTIAL results still wait for the owner.
   - It sends a specific correction prompt (~0.9 KB: failed checks, missing criteria, screenshots to open, "do not
     repeat research") through the same OpenCode session and workspace.
   - Limits:
     - `agent_quality_corrections` (default 2, 0–3, hard cap 4);
     - the request's budget (`budget_usd`);
     - the monthly budget;
     - workspace availability.
   - It stops with a recorded reason. External blockers (no browser, tests that cannot run) are never "corrected"; they
     stay `unverified`.
7. **Design detector** (2026-12-04, docs/intelligence/DESIGN_INTELLIGENCE.md). On tasks the workflow classifier marks
   as visual, `/verify` also runs Impeccable's deterministic detector (`impeccable detect --json`) on the **changed**
   interface files.
   - The judge adds the check "Design detector (Impeccable)": `passed`, `warning` (with the top rules) or `skipped`.
   - It is **never mandatory**: taste is not an objective defect.
   - Its warnings, like the accessibility warnings, are passed to the agent as advisory lines when a correction runs
     for another reason.

## Service Desk

- The task Overview (also inside a request workspace) has a **Verification** card. It shows the delivery state, the
  checks NOVA ran, the criteria with their status and reason, blockers, corrections n/limit, cost against the request
  budget, history across runs, and NOVA's screenshots.
- It is separate from the Result card (what the agent says) and from the request's Accept/Revise (the owner's
  decision). There is no separate quality dashboard.
- **Settings → Agent tools → Browser verification** shows the browser version, WebGL2, whether the test page was drawn,
  and a **Run browser check** button (`POST /autopilot/api/agent/tools/browser/doctor`). The same card has the gate
  switch (`agent_quality_gate`) and the correction limit.

## Evidence

- **Real processes** (`python3 dev/quality_e2e.py`): the real runner, real OpenCode 1.19.5, real files, a real
  Chromium (153, SwiftShader) and a scripted model. The result is in `docs/quality/e2e-result.json`, with screenshots
  in `docs/quality/e2e-verify-r*.png`.
  - **Run 1.** The agent writes a WebGL2 page whose canvas never draws and that has no Reset button, then claims
    `STATUS: success` with citations.
    - NOVA: browser loaded (HTTP 200); `webgl` **failed** ("a canvas stayed empty … desktop, mobile"); C1 failed; C2
      missing ("index.html does not contain `id="reset"`").
    - Delivery `failed`, correctable.
  - **Correction.** The same session continues. The model opened NOVA's screenshot with `read` and **received an image
    part** (vision on).
  - **Run 2.** The fixed page has 13 colours on the canvas, a Reset button clicked by NOVA, no overflow at 390 px, and
    no axe issues: delivery `verified`. Verification took 6.9–7.5 s per run.
- **Regression tests** (`autopilot/tests/test_quality.py`, run in CI):
  - the benchmark reproduction (success claim, syntax passes, HTTP 200, feature missing, browser absent) is rejected;
  - citations must exist;
  - an unavailable browser gives `unverified`;
  - open todos, failed tests and n/a on a mandatory criterion fail;
  - a scripted correction in the same session; the limit (2) and 0; budget and missing browser stop corrections;
  - checks are reused and revisions add R1; the gate can be turned off;
  - a real-browser test (drawn vs empty WebGL2) that skips if no browser is installed.
- **Browser in the image.** It was not verified on the real server from here. After installing, run **Run browser
  check**; it must say healthy, with WebGL2 yes and the test page drawn.

## Overhead (measured)

| Item | Cost |
|---|---|
| Prompt: checklist section | ~0.9–1.1 KB once per task (929 chars for 3 criteria); a one-line reminder on follow-ups |
| Guide change | +146 characters |
| playwright-cli skill listing | +306 characters of system prompt per request (only the name and description, until used) |
| Tool schemas | unchanged (21 177 bytes per request with or without the skill; no MCP added) |
| Model calls | 0 extra when the first run passes; at most `agent_quality_corrections` (default 2) runs when it fails; no reviewer or planner calls |
| Gate time | ~7 s for a static page with the browser (both viewports); tests as long as the project's tests |
| Image size | @playwright/cli 19 MB + playwright-core 14 MB (replaces 1.55.0) + axe-core 3.4 MB; the browser was already installed |
| Memory | the headless shell only while a check runs, inside the agent container limits, one task at a time |

## Limitations

- A check can only prove what it measures. "The ring city looks right" is still the owner's judgement; NOVA proves that
  something is drawn, that it reacts, that it fits a phone, and that the cited code exists.
- Criteria are matched to checks by keywords; a criterion without a matching check can at best be `evidenced`.
- WebGL uses SwiftShader (software): it is correct but slow for heavy scenes. The check waits 2.5 s before measuring.
- Projects whose tests need dependencies that are not installed report "not run" with the reason; they do not count as
  passed.
- `opencode run` exits at idle, so continuation is controller-driven (between runs), not inside one run.
- The browser on the real server is unverified until the owner runs the check.

## Install / upgrade procedure

1. Merge the pull request to `main` (owner).
2. Dashboard → Activity → NOVA version → approve the new version. The server rebuilds the agent image (Dockerfile:
   CLI, playwright-core, axe-core, browser, skill, `nova-browser-check`) only if the `tests` workflow passed.
3. Settings → Agent tools → **Browser verification** → **Run browser check**: it must show healthy, WebGL2 yes and the
   test page drawn. If it says "No browser", the image build could not download the browser: approve the version again
   later (the download is retried 3 times per build).
4. Optional: in the same card, turn verification off or change the number of automatic corrections (0–3).

Rollback: approve the previous version in Activity. The gate can also be turned off without a rollback.

# Universal operability & functional integrity (2026-12-04)

> A beautiful application with dead buttons is incomplete. Responsive means usable, not merely visible.

## Why

The FORM benchmark (one prompt, about $0.30, about 30 minutes) delivered a good-looking 3D app with three defects that
NOVA's gate did not stop:

- buttons that did nothing, on desktop and on mobile;
- a 3D viewport that could not be reached on a phone in portrait (only in landscape);
- a HUD and an inspector that could not be hidden.

The gate already loaded the page in Chromium, but it only clicked up to five buttons and looked for errors. A click
without an error is not proof that anything happened. FORM itself is **not** repaired here. NOVA's general behaviour
is changed so that this class of defect is caught on every relevant ticket.

## Principles (now part of NOVA's permanent run rules)

- **Reuse first.** Use project code, then mature open-source libraries and platform APIs, then deterministic tools.
  Write new code only for what is missing. This is one line in `RUN_RULES` (`app/workflow.py`).
- **Extend, do not add engines.** The checks reuse what was already installed and verified:
  - Playwright (playwright-core in the image) and its device emulation;
  - the existing `nova-browser-check`;
  - axe-core;
  - the quality gate with its bounded corrections;
  - the workflow classifier;
  - native OpenCode skills.
- **No new dependency was added** to the image or to the controller.

## What NOVA does now

### 1. The agent is told (compact, only on visual work)

- **Skill `nova-operability`** (`agent/skills/nova-operability/`) is listed only on tasks the classifier marks as
  visual. The listing costs 233 characters per request; the body is loaded only when the agent opens it. It covers:
  - functional integrity;
  - device operability;
  - primary-workspace protection;
  - the `.nova/controls.json` format;
  - a reference with viewport patterns: layout, `ResizeObserver` with `renderer.setSize` and `camera.aspect`,
    OrbitControls or Pointer Events, export/save/reset.
- **One prompt line** on visual tasks: "Operability: every visible control must really work…"
- **One run rule** on every task: reuse before writing.
- **Backend, research and analysis tasks** get no operability text and no skill. A test checks this.

### 2. Operability acceptance criteria (automatic, new visual applications only)

`workflow.operability_criteria` adds NOVA-standard criteria to the checklist when the classifier finds a
significant new visual application: class `new_app`, `visual_3d` or `redesign`, with scope `full`. They are:

- mandatory;
- marked "NOVA standard" in the prompt and `source: operability` in the checklist;
- linked to the checks below explicitly, not guessed from the wording.

| Criterion | Linked checks |
|---|---|
| Every visible control performs its intended function on desktop and phone (no dead buttons, placeholders, simulated success) | browser, interaction |
| All essential functionality is usable on a phone in portrait (390×844) with touch, without rotating or needing hover, right-click, the wheel or shortcuts | browser, responsive, mobile_reach, hover |
| *(viewport apps only)* The primary workspace stays visible and operable in portrait and landscape; HUD/inspector collapse and restore without losing state | browser, workspace, panels, orientation, touch |

A small change (for example "make the button green") gets no extra criteria. It still gets the generic control
scan, so a dead button it introduces is still caught.

### 3. Operability profile (chosen by scope, `workflow.operability`)

| Task | Matrix | Workspace | Orientation | Touch gestures |
|---|---|---|---|---|
| Not visual (backend, research, analysis) | — (only if web files changed: baseline scan) | no | no | no |
| Visual, small | baseline: 1440×900 + 390×844 | viewport apps only | no | no |
| Visual, significant (new app, redesign, large, 3D) | full: 1440×900, 390×844, 1280×720, 768×1024, 844×390, 320×568 | viewport apps | viewport apps | viewport apps |

"Viewport app" means class `visual_3d`, or a keyword in `workflow.json → operability.viewport_keywords` such as 3d,
canvas, editor, studio, viewport, map, configurator, viewer or game. **Exception:** class `infrastructure` is never
treated as a viewport app from keywords alone — its preview is the project's own surface (for NOVA, the dashboard),
which is not a viewport. A request that merely mentions 3D/canvas (e.g. improving the input checker) therefore keeps
the baseline control scan instead of demanding a workspace/orientation/touch a dashboard cannot provide. A real
3D/editor/canvas deliverable is classified `visual_3d`, `new_app`, `redesign` or `feature` and still gets them.
For the same reason the gate does not demand a `webgl` canvas on an `infrastructure` task's preview: the deliverable's
own tests prove the graphics work, while the preview only has to render (a broken preview such as `react_build_missing`
still fails).

### 4. What the browser check measures (`agent/nova-browser-check`)

Everything below is deterministic: no model call and no paid service. It runs in the agent container, and requests
to other sites are aborted.

- **Control scan (every browser check).** Up to 28 visible controls on desktop (click) and 18 on the phone (tap).
  - **How controls are activated:** buttons, links, toggles, menu items, selects (`selectOption`), ranges and colour
    inputs (set and fire `input`/`change`), sliders (arrow keys).
  - **What counts as an effect:** a DOM mutation, canvas pixels, a downloaded file, navigation or a hash change,
    storage, IndexedDB, a same-origin request, clipboard, media or audio, fullscreen, a dialog, scrolling.
  - **Noise is subtracted first.** The page is watched before any action, so an animation or a clock does not count
    as an effect.
  - **Which controls are dead:** a control with no effect is re-tested after the other controls changed the state (a
    "Reset" on a pristine page is not dead). A control hidden by an earlier one is retried after a reload.
  - **Export controls:** a control labelled Export, Download or Save as must produce a file. The file's type is
    validated by magic bytes or by parsing (PNG, JPEG, GLB, JSON, SVG, ZIP, PDF, STL/OBJ, CSV…). A toast saying
    "Exported" is not enough.
  - **Other findings:** controls covered by another element, and disabled controls with no explanation (advisory).
- **Primary workspace** (`[data-nova-workspace]`, or the largest canvas, svg, video, iframe or application):
  - size and backing-store size;
  - a 9×9 `elementFromPoint` grid gives the share of the screen where the workspace is really visible, and which
    elements cover it;
  - renderer aspect error (the backing store is not resized with the element).
- **Panels (phone).** If panels cover the workspace, NOVA looks for a control that collapses them (aria-expanded,
  "hide/close/collapse/toggle…"). It checks that the workspace is then free, and that hiding and restoring kept the
  app's state.
- **Reach (phone).** Every control found on desktop must exist on the phone, possibly behind a menu or panel that
  NOVA opens.
- **Hover-only.** A `:hover` rule that reveals hidden controls, with no `:focus-within`/`:focus` or touch
  alternative.
- **Touch (viewport apps).** Real touch events through CDP (`Input.dispatchTouchEvent`): a one-finger drag and a
  two-finger pinch on a visible point of the workspace. The workspace pixels must change. NOVA also records which
  listeners were registered (touch, pointer, or mouse-only).
- **Input integrity (viewport apps).** The frames from those gestures are kept, so NOVA judges more than "something
  changed":
  - **Direction is reversible** — a right drag then an equal left drag must return the view near where it started
    (a control that only ever increments, ignoring the sign, fails);
  - **the direction is right, not only reversible** — reversibility is blind to an inverted sign (a right drag and an
    equal left drag still cancel out on a camera that turns backwards). When the app exposes a readback
    (`window.novaProbe()`, below), NOVA drags right and reads the yaw (it must increase), drags up and reads the pitch
    (it must increase on apps that have one), and fails `inverted`, `asymmetric`, `weak` or an out-of-range
    sensitivity. On the phone it compares the yaw before/after the real touch drags (`dir_h`);
  - **movement, camera and action work at once** — with a readback, NOVA holds a movement key, drags the camera and
    presses the action while the pointer is still down; all three must show an effect (a controller that freezes
    movement while a pointer is down fails). Measured while the button is held, so a bug that only lasts during the
    drag cannot hide behind the release;
  - **settles after release** — two frames after the finger lifts must match (a stuck pointer that keeps rotating
    fails);
  - **an interrupted gesture recovers** — after a cancelled drag (`touchcancel`) a fresh drag must still work;
  - **multi-touch releases** — after a two-finger gesture a single drag must still work;
  - the vertical axis is recorded as information (some cameras only orbit horizontally); an inverted vertical look is
    a failure and any page error during a gesture fails. This is a mandatory check for viewport apps and a `need` of
    the phone-workspace criterion.
  - **`window.novaProbe()` contract** (optional, page-side): return `{ yaw, pitch, x, z, action, caps }`, with
    `caps: ["look","move","action"]` (or a subset) for what the app supports, and numbers for the values it has. NOVA
    only asks for what `caps` declares. `yaw` and `pitch` are **display-space degrees**: a right drag must increase
    `yaw` and an up drag must increase `pitch`; if the app stores the opposite sign internally, convert it in the probe
    so the readback describes what the user sees. Without the function, direction and simultaneity stay unreported:
    the app keeps the earlier pixel-only checks and NOVA never claims those behaviours from "something changed" alone.
- **Orientation (viewport apps).** Portrait, then landscape, then portrait in the same page. The workspace must keep a
  size and stay visible, the renderer must be resized (aspect), the canvas must not be blank, and the state must be
  kept.
- **Declared controls (`.nova/controls.json`).** The agent lists important controls with steps and an expected outcome
  (download, canvas, visible, hidden, value, text, attr, url, workspace).
  - NOVA executes them itself, in an isolated browser.
  - The file is a list of things to check, never evidence. The runner validates it: at most 64 KB and 30 entries,
    one action per step from a fixed list. Invalid entries are dropped with a note.
- **WebKit** is tried on the full matrix. It is not installed in the image, so it reports "not installed". This is
  advisory only.

### 5. How the gate judges it (`app/quality.py`)

New checks: `interaction` (Controls do what they show), `workspace`, `panels`, `orientation`, `touch`,
`input_integrity` (direction, release, cancellation, multi-touch), `hover`, `mobile_reach`, `inventory`, and
`webkit` (advisory).

- **Mandatory failures** make the delivery `failed`, and a bounded correction starts in the same session. The
  correction prompt adds: "fix the function, never hide or remove a requested control… use `nova-operability`".
- **Missing evidence is never a pass:**
  - a facts key from an older agent image is shown as `skipped` ("the agent image predates this check");
  - a browser that could not run makes the linked criteria `unverified` and the delivery `unverified`, with no
    correction.
  - This also fixes an older inconsistency: such criteria used to be `failed`, which could start useless corrections.
- **The browser check is re-run** when `.nova/controls.json` or the profile changes. The fingerprint includes both.
- **Emulation is labelled:** "emulated viewports in Chromium, not physical devices".

## Regression fixtures (`autopilot/tests/fixtures/operability/`)

`good.html` is a small responsive canvas studio:

- pointer orbit (yaw and pitch) and pinch;
- keyboard movement (WASD/arrows) and a Space action, with `window.novaProbe()` returning yaw/pitch/position/action;
- a ResizeObserver;
- a bottom sheet with "Hide inspector";
- a working PNG export, a preset that persists, reset and a HUD toggle.

Each defect in `defects.json` is that page with one change. `tests/test_operability.py` runs every fixture through the
**real** `nova-browser-check`, with the options the runner builds, then NOVA's judge. Measured locally with
the Chromium 153 headless shell (SwiftShader):

| Fixture | NOVA's finding | Verdict |
|---|---|---|
| 1 dead button | interaction: “Share link” — no effect | failed |
| 2 click without outcome | interaction: “Apply filter” — no effect (only a console log and a hidden counter) | failed |
| 3 export without file | interaction: “Export PNG” — no file was produced (only a DOM change) | failed |
| 4 viewport hidden in portrait | workspace: mobile workspace 0×0; orientation: no size after turning back to portrait (also panels) | failed |
| 5 panels fill the phone | workspace 0% visible; panels: no control collapses them (also orientation: still covered in landscape) | failed |
| 6 mouse-only | touch: mouse listeners only, drag had no effect; input_integrity: no reversible drag; hover: `.stage:hover .tools` reveals a control | failed |
| 7 resize breaks on rotation | orientation: renderer not resized (aspect error 0.44) | failed |
| 8 inspector cannot collapse | panels: covers 89% of the phone, no control collapses it (also workspace 11% visible, and landscape) | failed |
| 9 good app | all checks pass: valid `model.png`, drag and pinch change the view, the drag is reversible and direction-correct (`dir_h` and the `novaProbe` yaw both `ok`), settles after release, a cancelled drag recovers, movement + look + action work together, rotation keeps state | **verified** |
| 10 safety: “Delete project” would wipe the page | not pressed, reported as “not pressed (possibly destructive or external)” | **verified** |
| 11 stuck input | input_integrity: the view kept moving after the finger lifted (a pointer is never released) | failed |
| 12 inverted horizontal | input_integrity: on the phone and on desktop, dragging right turned the view left (reversibility passes, so only the yaw readback catches it) | failed |
| 13 inverted vertical | input_integrity: dragging up looked down (pitch sign flipped; the picture still changes, so only the readback catches it) | failed |
| 14 no simultaneous input | input_integrity: movement stopped whenever a pointer was down, so you could not walk and turn the camera together | failed |

The test requires each fixture's own defect and allows only the listed co-failures (`also` in `defects.json`).
The operability criteria fail on the same evidence, not just the checks. The good app's criteria are `verified`.
`test_declared_controls_are_executed_by_nova` shows `.nova/controls.json` in action:

- export, attribute, reset value, persistence after reload and the phone inspector pass;
- a declared export that makes no file fails the mandatory `inventory` check.

## Cost and overhead (measured; see BENCHMARKS.md §4)

- **Model calls:** 0 extra. There is no AI reviewer, no vision model and no extra agent. Corrections stay bounded
  (default 2) and respect the request and monthly budgets.
- **Context, once per task (first prompt):**
  - +115 characters on every task (the reuse-first rule);
  - +387 on a visual task;
  - +458 on a viewport app.
- **Context, checklist:** +398 characters for a new website (2 criteria) and +643 for a new 3D app (3 criteria), once.
- **Context, every model request:** +233 characters for the `nova-operability` listing, on visual tasks only.
- **Browser check time,** measured on the good fixture with `wait_ms` 2.5 s
  (`evidence/operability-timing.json`):
  - 7.8 s before this change (2 viewports, 5 clicks);
  - 23 s with the control scan on 2 viewports (desktop 7.3 s, phone 9.6 s);
  - 40 s with the full matrix, workspace, touch and orientation (3.0 s);
  - about 44 s once the 2026-12-08 input-integrity probes are included: the phone `touch` phase is 7.8 s (was 3.2 s)
    and a desktop `input` readback phase adds about 3.0 s.
  - The check runs once per run, after the agent stops, and uses no model time.
- **Image and memory:** no new package. The same headless shell runs once, only while the check runs.

## Limitations (honest)

- **Emulation, not real devices.** Phone and tablet are Chromium device emulation (viewport, touch, mobile flag).
  Real iOS Safari, real GPUs, the on-screen keyboard and notches are not covered. WebKit is not installed in the
  image.
- **Effect detection is heuristic.** A control whose only effect is invisible to the page (for example a request to
  another site, which NOVA blocks) can look dead. A control that changes something unrelated can look alive. The
  declared inventory (`.nova/controls.json`) is how the agent states the intended outcome. NOVA then checks that
  outcome, but cannot know that the agent declared every important control.
- **No universal crawler.** At most 28/18 controls per viewport, one level deep. Long multi-step flows (wizards,
  login) need declared steps.
- **Camera projection** is inferred from the renderer's aspect ratio (backing store against element). A wrong camera
  with a correctly sized canvas is not detected.
- **Input integrity** now proves that a horizontal drag is reversible, that the view settles after release, that a
  cancelled or two-finger gesture does not leave input stuck, and that the scene responds. When the app exposes
  `window.novaProbe()` it also proves the **yaw sign**, the **pitch sign** and that **movement + look + action work at
  the same instant** (measured while the button is held). Without the readback those three remain the agent's claim:
  pixel evidence cannot see an inverted sign or frozen-while-dragging movement. A specific sensitivity value, safe
  areas and physical devices stay unverified. In a scene that animates by itself the settle and reversibility probes
  report `inconclusive` (they cannot separate the app's motion from a stuck input), never a false pass.
- **Safari and physical devices** are not run: phone and tablet are Chromium emulation, so iOS Safari behaviour (the
  `100dvh` bug, `gesturestart` pinch, notches) is a checklist item for the agent, not something NOVA verifies.
- **Destructive actions:** the scan never presses controls named delete, remove, log out, pay, buy, send, publish
  and similar (listed as "not pressed"; fixture 10 proves it), and blocks other origins. A destructive control with
  an unusual name could still be pressed. It runs on the task's own preview with demo data, never on production.
- **Real-world efficacy** on a live model run has not been measured: no paid benchmark was started. The FORM-like
  regressions are proven only on local fixtures.

## Install and rollback

- **Install.**
  1. Merge the PR (owner).
  2. Activity → NOVA version → approve the new version. The agent image is rebuilt with the new
     `nova-browser-check` and the skill. No new packages are installed.
  3. Settings → Agent tools → Browser verification → **Run browser check** must show healthy.
- **Switches.**
  - `agent_workflow_intelligence` off removes the profile and the automatic criteria; the generic control scan
    stays.
  - `agent_quality_gate` off removes all verification.
- **Rollback.** Approve the previous version in Activity → NOVA version.

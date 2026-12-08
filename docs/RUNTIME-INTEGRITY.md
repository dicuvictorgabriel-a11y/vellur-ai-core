# Runtime Integrity Standard (PROJECT GAMECRAFT, 2026-12-06)

A game that starts is not a healthy game. "Running" says only that the process or the frame is up; health comes from
what the game itself reports while it is played. This standard covers the browser build that Live Game shows.

## Reference failure: CHAOS (build #72)

The owner saw +16–17 errors per second on the CHAOS main menu on an iPhone, while Live Game said "Running".

- **Cause (reproduced, not suppressed).** Safari denied the Gamepad API to the sandboxed frame. The frame's
  `allow="gamepad"` named the source origin, which never matches the frame's opaque origin. The old `nova-live.js`
  sampled `navigator.getGamepads()` every 50 ms, and each call threw "Uncaught SecurityError". That makes 20 errors
  per second, which matches the owner's recording.
- **Fix (PR #74).** The frame now uses `allow="gamepad *"`, the bridge catches the denial, and NOVA's page forwards
  the controller into the frame. `frontend/e2e/live-input.spec.ts` reproduces the denial and shows 0 errors.
- **CHAOS's own errors.** In Chromium, over about 100 s, CHAOS printed only boot warnings about the deprecated
  `Generic6DOFJoint.set_param`, plus WebGL/ANGLE notices. No recurring game errors appeared. Software rendering
  makes its FPS meaningless.

## Sustained check: `agent/nova-webcheck`

After every successful web export, the runner (`web_runtime` in `agent/runner.py`) runs `nova-webcheck` on the real
build. The check:

- serves the build with Live Game's headers (`LIVE_HEADERS`);
- loads it in the same sandboxed frame (`FRAME_SANDBOX`, `FRAME_ALLOW`; a test keeps them equal to `LiveView.tsx`);
- runs headless Chromium with SwiftShader WebGL;
- records video;
- plays a script through the bridge's virtual controller.

The default script runs these phases: `menu_idle`, `enter_gameplay`, `gameplay_idle`, `locomotion`, `camera`,
`interaction`, `pause_resume`, `background` (page frozen and resumed), `controller_reconnect` and `final_idle`.

A game can set the timings and its own script in `nova-xbox.json`:

```json
"webcheck": {"idle_s": 20, "play_s": 30, "script": [{"phase": "menu_idle", "wait": "idle"},
  {"phase": "gameplay", "press": "A", "hold": 0.2, "after": 2}, {"phase": "drive", "axes": [0, -1, 0, 0], "hold": 4}]}
```

Presses last at least 3 of the game's own frames, using the frame time the game last reported, and at most 3 s. The
game also gets 2 released frames before the next press. Without this, a game polling the pad once per frame can miss a
short press entirely. CHAOS ran at 1–2 fps with software rendering, and a 0.2 s press of A never left its menu. Every
press is recorded in `steps` with the asked and the actual hold.

The runner clamps the settings: `idle_s` to 5–120, `play_s` to 10–240, and the script to at most 200 steps. The
whole check times out after 420 s.

### What it measures

| Measure | Details |
| --- | --- |
| Errors and warnings | Console errors and warnings, plus uncaught exceptions. |
| Signatures | Numbers and node ids are normalised. Godot's `at:` location line is joined to its error. |
| Per signature | Count, rate, first and last time, and the phases it appeared in. |
| Source | game, engine, bridge or browser. |
| Per phase | Error rate, FPS, p95 frame time and p95 physics time, from the game's `Performance` monitors via `nova_live.gd`. |
| Growth | Object, node and orphan node counts, compared from start to end while idle. |
| Invalid numbers | `nan`/`inf` in the game's state snapshot (`invalid_numbers`). |

### Verdict

The check gives `healthy`, `warnings`, `degraded`, `error_storm`, `unresponsive` or `crashed`. Only `healthy` and
`warnings` are `ok`. Each of these blocks acceptance:

- **Storm:** 10 or more errors with one signature, at 0.5 or more per second.
- **Recurring error:** 3 or more occurrences, or the same error in 2 or more phases.
- **Growth while idle:** more than 300 objects, more than 150 nodes, or more than 50 orphan nodes (and more than 10 %).
- **Invalid numbers** in the game's state.
- **The game stops reporting** its state.

The result is stored in `webcheck.json` and goes into `facts.xbox.web.runtime`.

### Quality gate

`quality._web_runtime_checks` adds the mandatory check `web_runtime_health`:

- `failed` makes the delivery correctable;
- a check that could not run is `unavailable`, never a pass.

It is browser evidence only. It never proves anything about the native package or the console.

## Live Game health (`frontend/src/views/live/health.ts`)

The status chip shows one of these states: Starting, Running · healthy, Running · with errors, Running · degraded,
Runtime error storm, Unresponsive, Crashed or Stopped.

- **Storm:** 1 or more errors per second over 10 s.
- **Unresponsive:** no state from the game for more than 8 s while the page is visible, or not started after 90 s.
- **Degraded:** below 20 FPS.

`nova-live.js` sends errors and warnings once a second at most, as one entry per distinct message with its count.
Nothing is dropped from the counts. Clicking the chip opens the diagnostics:

- totals, unique count, rate, last error and counts by source;
- each signature with its full text;
- NOVA's own sustained verdict for this build, or "not verified".

**Send these errors in a revision** puts the aggregated report into the feedback text. The diagnostics are also
saved in the feedback's `evidence.json`. Tests: `frontend/e2e/live-health.spec.ts`.

## Mobile

On phones, the Live Game route is immersive: the NOVA top bar and tab bar are hidden, safe-area insets are used, and
the open control bar floats over the picture instead of pushing the game off the screen. This was tested at 390×844
in emulation only.

## Separate verification states

Each state is reported on its own. One never implies another:

1. Linux engine (headless tests)
2. Browser export
3. Browser runtime health (this check)
4. Browser gameplay
5. Mobile operability (emulated)
6. Native package
7. Physical Xbox (owner only)
8. Owner acceptance (owner only)

## Time budget (2026-12-08, task 56)

A software-rendered Unity WebGL build can run at about 1 fps. nova-webcheck now stops its script at its own budget
(`budget_s`, default 330 s) and reports what it played, with a limitation. If the runner still has to stop the tool
(420 s), nothing was measured: `web_runtime_health` is `unavailable` (unverified, a blocker that is never sent to the
agent as a correction), not a game defect. A game that never starts is still reported by the tool's own boot limit.

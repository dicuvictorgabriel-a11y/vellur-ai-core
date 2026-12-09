---
name: nova-operability
description: Use whenever you build or change an interface people operate (apps, editors, 3D/canvas views, dashboards, forms, games): every visible control must really work, on desktop and phone, portrait and landscape, mouse, touch and keyboard.
---

# NOVA operability: every control works, on every device

A beautiful application with dead buttons is incomplete. Responsive means usable, not merely visible.
After your run NOVA opens the preview in a real headless browser, activates every visible control on desktop (click)
and on a phone (tap), and checks what happened. Build so that this check passes for real.

## 1. Functional integrity (all interfaces)

- **No dead controls.** Every visible button, toggle, menu item, slider or link does what its label says. If a
  feature cannot be built in this task, do not show its control; say so in your report. Never remove or hide a
  control the request asked for to escape the check: implement it.
- **No fake success.** Never show "Exported", "Saved", "Uploaded" unless the operation happened. Export produces a
  real, valid file (correct type and content); save persists (survives a reload where users expect it); reset
  restores the documented initial state.
- **No placeholders** ("coming soon", `alert('TODO')`, empty `onClick`, `href="#"` that does nothing).
- **No silent failures.** A failed action shows a clear message; nothing fails only in the console.
- **Disabled controls say why** (`title`, helper text or `aria-describedby`), and become enabled when they can work.
- **A click is not proof.** Check the outcome yourself with the `playwright-cli` skill on `$VELLUR_PREVIEW_URL`:
  the file downloaded, the canvas changed, the value persisted, the panel opened.

## 2. Device operability (all interfaces)

- Test at 1440×900 and 390×844 at least; for viewport apps also 844×390 (landscape) and 768×1024.
- **Never require rotating the phone.** Everything essential works in portrait.
- **Nothing essential only on hover, right-click, mouse wheel, keyboard shortcuts or precise mouse aim.** Give each a
  visible, tappable equivalent (button, menu, slider, two-finger gesture). Show tools revealed on hover also on
  `:focus-within` and always on touch (`@media (hover: none)`).
- Touch targets ≥ 44×44 px; no horizontal page scroll; respect `env(safe-area-inset-*)`; use `100dvh`, not only `100vh`.
- Everything reachable by keyboard (Tab order, visible focus, Enter/Space activate, Escape closes).

## 3. Primary workspace protection (viewports, editors, maps, canvases)

- The workspace (3D view, canvas, map, editor) stays visible and operable on every screen: at least about half
  of a phone screen in portrait, never 0×0, never fully covered.
- Secondary panels (inspector, HUD, layers, settings) must be collapsible and restorable without losing state:
  bottom sheet or drawer on phones, side panel on desktop, a clear "Hide/Show …" button with `aria-expanded`.
  Pick the pattern that fits the product; do not invent a new one for each panel.
- Mark the workspace element with `data-nova-workspace` so NOVA measures the right element.
- Renderer: resize from the element's real size with a `ResizeObserver` (not only `window.resize`), update the camera
  projection (`camera.aspect`, `updateProjectionMatrix()`), cap `devicePixelRatio` at 2. State (model, camera,
  selection) survives rotation and panel toggles.
- Touch: `touch-action: none` on the workspace; one-finger orbit/draw, two-finger pinch zoom and pan via Pointer
  Events (or the library's controls, e.g. three.js `OrbitControls`, which already handle touch).
- Patterns and code: `references/viewport-patterns.md`.

### Camera, movement and simultaneous inputs (3D, canvas, maps, games)

NOVA's browser check now judges *input integrity*, not only "the scene changed": direction, release, cancellation
and multi-touch. Build so these pass for real, and read `references/viewport-patterns.md` for a ready pointer-id input
loop.

- **Correct direction, not just movement.** Dragging right must turn the view the expected way and dragging left must
  undo it (the same for up/down). Compute from pointer deltas with one explicit scale; offer an "invert Y/X" setting
  that defaults to the standard convention. A control that only ever increments (ignores the sign) is a bug.
- **Sensitivity.** Normalise per device and clamp the per-frame delta; expose a sensitivity slider. Too high (a small
  drag slams into the clamp) and too low (a short drag does nothing) are both defects. Pitch is usually clamped, yaw is
  not.
- **Independent look and movement.** Keep look (drag / right stick) and movement (keys / left stick) in separate
  accumulators; looking left while moving forward changes both. Never gate one input on the other being idle.
- **Camera rotates while stationary.** Looking around works with zero movement input; a pointer drag on the workspace
  alone rotates the camera (no need to hold a move key).
- **Simultaneous inputs.** Pointer Events with `setPointerCapture` and a `Map` of active pointers keyed by `pointerId`
  (never a single global `isDragging`). One finger = look, a second finger = pinch/pan/action, while keys or a virtual
  stick move — all at once. Verify with two pointers plus a key.
- **Never stuck.** On `pointerup`, `pointercancel`, `lostpointercapture`, `blur` and `visibilitychange`, release the
  pointer, clear velocity and the pointer Map, and reset the per-frame delta. A cancelled gesture (touchcancel, an OS
  gesture, a tab switch) must leave input usable; a fresh drag must still work afterwards.
- **Multi-touch correctness.** Track every `pointerId`; pinch from the distance between two active pointers, pan from
  their midpoint; ignore stale ids and handle a pointer leaving the element mid-gesture.
- **Let NOVA read the result.** Expose `window.novaProbe()` returning `{ yaw, pitch, x, z, action, caps }` with
  `caps: ["look","move","action"]` (subset is fine). `yaw`/`pitch` are **display-space degrees**: a right drag must
  increase `yaw`, an up drag must increase `pitch` (convert an opposite internal sign in the probe). For 3D mobile
  gameplay also expose `forwardX, forwardZ, rightX, rightZ` from the actual rendered view in world space. These are
  horizontal travel directions as seen by the player. Use the projected view-up vector for an overhead camera.
  NOVA measures isolated joystick movement in four directions before playing the simultaneous touch scenario. It uses the probe to
  prove the sign and that movement + look + action work at once (measured while the pointer is held); without it those
  behaviours stay unverified. Keep it a cheap pure read — no side effects.
- **Frame pacing and adaptive quality.** Drive rendering from `requestAnimationFrame`, decouple it from input, clamp
  `dt`, and drop pixel ratio / shadows / post-processing when frame time is high (measure with `performance.now()`).
  Never block the main thread with synchronous work in the input or render path.
- **Safe areas and small screens.** `viewport-fit=cover` plus `env(safe-area-inset-*)` padding so HUD and controls are
  never under the notch or home indicator; HUD reflows in portrait and landscape; primary controls in thumb reach.
- **Safari / iPhone.** Use Pointer Events (iOS 13+), `100dvh` (not only `100vh`), `touch-action` to stop double-tap
  zoom/drag, and handle Safari's `gesturestart`/`gesturechange`. Emulation is not a physical iPhone: say "not tested on
  a real iPhone" if you did not test one.

### Mobile gameplay (default for games with movement or vehicles)

- **On foot:** left floating movement stick with a radial deadzone and smooth response. Move using the camera's
  actual ground-plane forward/right vectors (preserve diagonal speed). Swipe directly on the right to look, even
  while stationary. Right looks right and up looks up by default. Keep action, look and movement independent.
- **Vehicles:** left horizontal steering plus separate hold-to-accelerate and brake/reverse buttons. Brake first
  while travelling forward, then reverse when stopped. Steering alone never changes throttle. Forward + right must
  turn the nose toward the vehicle's right. Test the reverse turn against the chosen steering model: for a car,
  right lock in reverse sends the rear right and turns the nose left. Use the actual vehicle transform and signed
  longitudinal speed, never the character's camera-relative motion. Keep swipe look independent.
- **Change layouts** on enter/exit. Clear held gameplay input when changing modes, losing pointer capture or focus.
  Keep pointer ownership by ID from press to release, so cancelling a look finger does not release the throttle.
  Tune sensitivity, acceleration and deadzones on a small touch screen. Deviate from the defaults only for a
  product requirement and test the resulting control scheme.
- **Prove signed motion.** Use real touch gestures with Playwright, or the engine's existing input tests. Project actual
  displacement onto independently observed camera forward/right vectors at two headings. Check forward/right/left/back
  and diagonals, look from rest on both axes, then movement + look + action with pointers held together. From an
  initial vehicle pose measure signed nose rotation and travel for both steering directions in forward and reverse.
  Check layout switching and cancellation with another finger still held. Returning to the starting pose cannot
  prove a sign. Cite project tests and use the existing probe for browser camera and action evidence.
- **Reuse:** use the project's input system, Unity Input System or Godot input actions where available. For browsers,
  adapt the existing pointer pattern and use [mobile-controls.mjs](references/mobile-controls.mjs) where needed.
  Set `data-nova-look` on the right swipe zone so the existing browser check starts its gesture there.

## 4. Declare what matters: `.nova/controls.json`

For games, mark the active screen with `data-nova-state` (`title`, `loading`, `gameplay`, `pause`, `victory`, or
`defeat`) and mark the visible Play action with `data-nova-start`. Play must enter the game through normal input.
Check the screenshot **after** Play on desktop and phone. In a dark scene, keep the player, obstacles, routes and
important actions legible against their surroundings. Use the existing browser pacing measurements to locate stalls,
and report them as measurements of the test browser. For menus and transitions, a control inventory entry can add
`"initial_state": "entry"` or `"initial_state": "gameplay"` and use `"expect": {"state": "pause"}` or another state.

NOVA scans controls generically, but it cannot know every intended result. For each important control, declare
steps and the expected outcome; **NOVA executes these itself** in an isolated browser (your file is a list of things
to check, not evidence). Format (≤ 30 entries; one action per step; one expectation per entry):

```json
{"controls": [
  {"name": "Export PNG", "steps": [{"click": "#export"}], "expect": {"download": ".png"}},
  {"name": "Copper material", "steps": [{"click": "text=Copper"}], "expect": {"canvas": true}},
  {"name": "Reset view", "steps": [{"fill": ["#exposure", "1.6"]}, {"click": "#reset"}], "expect": {"value": ["#exposure", "1"]}},
  {"name": "Preset persists", "steps": [{"click": "#save"}, {"reload": true}], "expect": {"text": ["#preset", "Preset"]}},
  {"name": "Settings page", "steps": [{"click": "a[href='#/settings']"}], "expect": {"url": "#/settings"}},
  {"name": "Phone inspector hides", "viewport": "mobile", "steps": [{"tap": "#sheet-toggle"}], "expect": {"workspace": true}}
]}
```

Steps: `click`, `tap`, `fill` [selector, value], `select` [selector, value], `press` [selector, key], `wait` ms,
`reload`. Expectations: `download` (extension; the file is validated), `canvas`, `visible`, `hidden`,
`value` [sel, v], `text` [sel, contains], `attr` [sel, name, v], `url` (contains), `workspace` (visible and mostly
unobstructed). Selectors are Playwright selectors. Never declare destructive or external actions (delete account,
pay, send email): NOVA blocks requests to other sites during the check anyway.

## 5. Report honestly

In your final report list what works on which devices, and anything incomplete or untested ("pinch zoom not
implemented", "export tested only as PNG"). An honest partial is accepted; a hidden gap fails the delivery.

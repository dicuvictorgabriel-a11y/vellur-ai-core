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

## 4. Declare what matters: `.nova/controls.json`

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

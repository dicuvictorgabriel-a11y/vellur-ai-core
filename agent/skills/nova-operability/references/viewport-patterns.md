# Viewport app patterns (3D, canvas, maps, editors)

Use the library's own tools first (three.js `OrbitControls`, Babylon's `ArcRotateCamera`, MapLibre's gestures,
`@use-gesture/react`); write custom input code only where nothing fits. Sources: WAI-ARIA APG (disclosure pattern),
WCAG 2.2 (2.5.1 pointer gestures, 2.5.8 target size, 1.3.4 orientation), web.dev Learn Responsive Design, MDN Pointer
Events, three.js manual "Responsive Design".

## Layout: workspace first, collapsible panels

```css
.app { display: grid; grid-template-columns: 1fr 320px; height: 100vh; height: 100dvh; }
.stage { position: relative; min-width: 0; min-height: 0; }        /* lets the canvas shrink */
#view { width: 100%; height: 100%; display: block; touch-action: none; }
#inspector { overflow: auto; padding-bottom: calc(12px + env(safe-area-inset-bottom)); }
@media (max-width: 700px) {                                           /* phone portrait: bottom sheet */
  .app { grid-template-columns: 1fr; grid-template-rows: minmax(0, 1fr) auto; }
  #inspector { max-height: 45dvh; }
  #inspector.collapsed .body { display: none; }
}
@media (max-height: 500px) and (orientation: landscape) {            /* phone landscape: side panel */
  .app { grid-template-columns: 1fr 280px; grid-template-rows: 1fr; }
}
@media (hover: none) { .hover-tools { display: flex; } }              /* no hover on touch screens */
```

```html
<canvas id="view" data-nova-workspace aria-label="3D view"></canvas>
<aside id="inspector">
  <button id="sheet-toggle" aria-expanded="true" aria-controls="inspector-body">Hide inspector</button>
  <div class="body" id="inspector-body">…</div>
</aside>
```

The toggle updates `aria-expanded` and its own label; collapsing never resets the scene, selection or values.
A HUD gets the same treatment (a "Hide HUD" button), or `pointer-events: none` if it is purely informative.

## Renderer and camera follow the element

```js
const ro = new ResizeObserver(() => {
  const { width, height } = canvas.getBoundingClientRect();
  if (!width || !height) return;
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  renderer.setSize(width, height, false);              // false: CSS keeps controlling the displayed size
  camera.aspect = width / height;
  camera.updateProjectionMatrix();
  render();
});
ro.observe(canvas);
```

`window.resize` alone misses panel toggles and some rotations; a `ResizeObserver` on the canvas sees both.

## Touch and mouse with one code path

- three.js: `new OrbitControls(camera, renderer.domElement)` already supports one-finger rotate, two-finger
  dolly/pan; keep `touch-action: none` on the canvas.
- Custom: Pointer Events, `setPointerCapture`, a `Map` of active pointers; one pointer rotates/draws, two pointers
  pinch (distance ratio) and pan (midpoint delta). Handle `pointercancel`.
- Every wheel, right-drag or shortcut action also has a visible control (zoom buttons or slider, a pan mode toggle,
  a tool menu).

## Camera direction, independent inputs, and never-stuck pointers

A skeleton that NOVA's `input_integrity` check rewards: look and movement are separate, every pointer is tracked by
id, and nothing stays stuck after release/cancel. The example uses a particular engine sign; validate the real view
against an independent world landmark. Opposite drags cancelling does not prove direction.

```js
const view = { yaw: 0, pitch: 0, sensitivity: 0.0035 };
const move = { x: 0, z: 0 };                 // keys or a left virtual stick, independent of look
const pointers = new Map();                   // pointerId -> {x, y}; never a single isDragging flag
const canvas = document.getElementById('view');
canvas.style.touchAction = 'none';

canvas.addEventListener('pointerdown', (e) => {
  canvas.setPointerCapture(e.pointerId);
  pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
});
canvas.addEventListener('pointermove', (e) => {
  const p = pointers.get(e.pointerId); if (!p) return;
  if (pointers.size === 1) {                   // one finger: look, works even while standing still
    view.yaw   -= (e.clientX - p.x) * view.sensitivity;
    view.pitch = clamp(view.pitch - (e.clientY - p.y) * view.sensitivity, -1.5, 1.5); // sign: drag right turns right
  }
  p.x = e.clientX; p.y = e.clientY;            // two fingers: pinch/pan handled from the Map here
});
for (const type of ['pointerup', 'pointercancel', 'lostpointercapture']) {
  canvas.addEventListener(type, (e) => pointers.delete(e.pointerId));   // no stuck input
}
addEventListener('blur', () => pointers.clear());
document.addEventListener('visibilitychange', () => { if (document.hidden) pointers.clear(); });

// keys move, pointer looks: both at once
addEventListener('keydown', (e) => { if (e.key === 'w') move.z = 1; if (e.key === 's') move.z = -1;
  if (e.key === 'a') move.x = -1; if (e.key === 'd') move.x = 1; });
addEventListener('keyup', () => { move.x = move.z = 0; });

// Readback for NOVA's direction + simultaneous-input probes. Display-space sign: right drag => yaw up, up drag =>
// pitch up. This app stores yaw the other way, so the probe negates it; otherwise NOVA would see "inverted".
window.novaProbe = () => ({ yaw: -view.yaw, pitch: view.pitch, x: player.position.x, z: player.position.z,
                            action: actions, caps: ['look', 'move', 'action'] });
```

Adaptive quality: measure the last frames and lower `renderer.setPixelRatio` (≤ 2 → 1.5 → 1) or disable shadows when
the frame time is consistently above ~28 ms; raise it again when it recovers. Keep the loop on `requestAnimationFrame`
and clamp `dt` (e.g. `Math.min(dt, 0.05)`) so a stalled tab cannot teleport the camera.

For gameplay, keep the right swipe zone separate from the movement stick, actions and vehicle pedals.
Use the [mobile control adapter](mobile-controls.mjs) with the actual engine motion; expose world position, never
raw stick readings, in `novaProbe()`.

## Export, save, reset

- Export: `canvas.toBlob` / `GLTFExporter` → `URL.createObjectURL` → `<a download="name.ext">` click; revoke the URL
  afterwards. Show success only in the callback that produced the blob; show an error otherwise.
- Save: write the state (localStorage, IndexedDB or the backend) and read it back on load.
- Reset: one function that restores the same initial state the app started with (camera, values, UI controls).

## Check it yourself before reporting

With the `playwright-cli` skill: open `$VELLUR_PREVIEW_URL` at 390×844, screenshot; tap the inspector toggle and
screenshot; resize to 844×390 and screenshot; drag on the canvas and screenshot. Then write `.nova/controls.json`
for the controls that matter.

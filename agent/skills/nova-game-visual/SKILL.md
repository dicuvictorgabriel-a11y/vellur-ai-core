---
name: nova-game-visual
description: Art direction, lighting, environment composition, camera feel and measured optimization for games in any engine. Load references only for the current defect.
---

Work in the project's chosen engine and aesthetic. Start with the existing scene, controls, assets and DESIGN.md.
Discover additional installed skills and deterministic tools with `nova-capabilities search lighting` (or camera,
performance, assets). `nova-capabilities show ID` returns instructions and availability. Read only the matching resource.

For a Three.js game, read `references/threejs.md` only for the component under development.

For a new presentation, a recurring lighting defect or an unfinished visual pass, load
`references/rendering-review.md` for concrete criticism, shader/geometry reuse and the existing QA scenario contract.

## Visual direction and environment

For a new look or inconsistent asset families read `references/art-direction.md`. Keep a short visual target in the
existing DESIGN.md: silhouette, palette roles, material response, light, camera and motion. Preserve the owner's style.
Build one representative gameplay view before multiplying content. Establish foreground/midground/background,
landmarks and traversable paths; vary scale and silhouette while keeping navigation and interactions legible.
For crushed shadows, flat form or costly shadows read `references/lighting.md`. Its rigs and numeric ratios are
examples. Adapt to the scene and engine; unlit art can be intentional. The referenced ForgeSkills tools are not installed.

## Camera and game feel

Reuse the engine's camera/input system (Cinemachine, spring arm, project controls). Check wall collision, near plane,
framing in portrait, occlusion of the player, and smoothing at different frame rates. Clear smoothing after teleport.
Keep look independent while stationary. Follow nova-operability's mobile movement, swipe, pedals, directional world
movement and pointer cancellation conventions. Engine signs require observation, even when reversing works.
Tune one measured feel issue at a time: input response, acceleration/deceleration, stopping distance, camera damping,
impact feedback. Add bounded audio/animation/haptics when they help communicate the action. Offer reduced motion for
shake. Verify the resulting action and camera together during actual gameplay.

## Visual iteration and runtime budget

Use NOVA's existing gameplay screenshots, darkness/contrast checks and frame-pacing report. Compare the same camera,
state, viewport and scene before/after. Name the worst visible defect, change its cause, compare again; stop when the
requested result and acceptance checks pass. Automated brightness cannot judge composition or artistic quality.
Inspect actual gameplay and darkest navigable areas. If image reasoning is unavailable, state that limitation.
Use existing vision capability only for an unresolved visual question; never add a paid model or claim image metrics
prove artistic success. Record observations in the existing task report instead of starting another QA loop.

Measure before optimizing. Frame pacing is not GPU time. Use engine profilers, browser Performance traces, and
optional one-frame Spector capture for WebGL draw/state/shader analysis. GPU timer queries need extension support
and valid non-disjoint samples. Disable diagnostic instrumentation before timed comparisons. Software rendering and
phone emulation cannot establish physical-device performance. Choose a budget for the actual target device.
Reduce the measured bottleneck: overdraw, shadow casters, postprocessing, DPR, draw submission, per-frame allocations
or repeated loading. Reuse shared geometry/materials and LODs where measurements justify them.
For glTF inspect first, then write optimization to a separate file with glTF Transform. Test loader support for any
compression extension and compare animation, skinning, materials and silhouettes. Keep originals and update the
existing nova-assets ledger after approving the change. Never blindly compress every asset.

## Durable learning

NOVA retrieves relevant owner decisions and verified history from Knowledge. Keep project details scoped to their
repository. Record proven cause, successful change, command and observed result in the final report with source paths.
Failed runs and owner feedback are observations until independently verified. Cross-project rules belong in reviewed
workspace Knowledge or shipped skills; never generalize a project's style, private content or engine signs globally.

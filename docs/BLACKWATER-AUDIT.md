# Post-BLACKWATER audit — 2026-12-09

Scope: improve NOVA, with both benchmark submissions preserved. No model/provider/default changed, paid inference,
new dependency, service, game framework or model escalation introduced. The requested delivery is an open PR.

## Evidence and limits

- NOVA source reviewed at `dicuvictorgabriel-a11y/BLACKWATER` commit `66fbbf462050c728dddc3e24ea37ed8eb839c6fd`.
  The only implementation commit identifies task 66 and model alias vellur-coder. The owner confirmed installed
  NOVA version `97fface`, so #112's skill/catalog capability was available. This does not prove which skill bodies
  the model loaded, which tools it called, or the actual runner image/version.
- Codex source archive SHA-256 `58ce9addb77b637c78884ed8e9c60df3ce86036eda934f9499c253930c2d1375`;
  browser archive `273970ced7f110da4b11eb218d8678f168b1464c7e21b9e45fce5c7ba1bb829c`.
  Both archives were inspected and served locally without changing source. Codex package metadata is UNLICENSED;
  its supplied original code is a private reference for this owner-authorized audit. No game code was vendored.
- Both published games were opened in Chromium at 390×844 and rotated to 844×390. Both current builds show their
  joystick and actions in both layouts, with zero observed page errors. The owner-reported original NOVA landscape
  omission preceded intervention; the public history has no pre-revision implementation to reproduce it from.
- NOVA's exposed existing __game clock was set in browser memory to noon/midnight for observation, without editing
  any file. At night the character, dock and nearby terrain lose readability. This is a controlled state probe,
  not a full playthrough. Codex screenshots show denser near/mid/far composition, warmer lit focal areas, related
  material/value families and view-dependent water detail. The owner scores 83/65 and cost $0.19 are reported
  observations, not measured quality or independently reconciled billing.
- The production dashboard connection returns HTTP CONNECT 403, and /work/t66 is absent in this Cloud environment.
  The repo contains no execution ledger, original acceptance checklist, screenshot-read events or skill calls.
  Consequently exact activation, context consumption, tool use and why the original delivery was called complete
  cannot be reconstructed. Source absence of a developer tool in the shipped game does not prove it was unused.

## Root causes supported by source and reproduction

1. Verification sampled initial gameplay. It did not execute later lighting/weather states. Whole-frame luminance
   let bright HUD elements and sky dilute a dark play area. A pair of nearly black frames needs usable-world
   evidence, not just a successful canvas draw or an image file in the report.
2. Rotation checked canvas dimensions, rendering and form-state signatures. It never compared the actual touch
   targets after rotation. Joysticks are often divs rather than buttons, so a generic button scan also misses them.
   Simultaneous input was primarily desktop-keyboard plus camera; that does not prove independent mobile fingers.
3. Native skill availability was already present at 97fface. Skills advise design and are loaded at the model's
   discretion/stage; they are not independent acceptance evidence. The NOVA published tree contains no DESIGN.md
   or PRODUCT.md. An internal plan might still have existed; there is no log evidence to settle that.
4. Art execution differs, not the availability of ray tracing or paid assets. Both games use procedural Three.js.
   NOVA r160 uses dark Standard materials and separate shadow-casting props; its ocean fragment writes gl_FragColor
   without the tone/output shader chunks. Codex r187 coordinates sky/water/fog, uses Fresnel/normal layers/wake cues,
   batches compatible static geometry and composes foreground detail around navigation and landmarks. These are
   transferable techniques; changing a shader alone is not proven to explain the entire aesthetic gap.
5. The Codex reference is not an unquestioned control standard: main.js subtracts horizontal pointer delta from
   yaw, and tests/playthrough.mjs explicitly asserts that sign. Together with its camera transform this agrees
   with the owner's reported inversion. A test can preserve a mistaken convention. Compare actual camera world
   forward/right, not only a reversible gesture or a normalized display counter.
6. Browser cache keys covered project files/contracts/profile, not the verifier implementation. Updating NOVA could
   therefore reuse older passed browser evidence. Verifier-source hashing now invalidates that cache on updates.

## Implemented in existing infrastructure

- Gameplay rotation compares visible, in-bounds, hit-testable buttons and movement/input surfaces before/after.
  Conventional editor checks remain in their existing path.
- For 3D/camera/vehicle gameplay requests, the existing Chromium session holds move/look while tapping the action
  with a third touch. Outcomes are read while fingers are held, before intentional actions can pause gameplay.
  It measures portrait and landscape independently, cancels and repeats, and preserves rotation evidence before
  performing state-changing input tests. Missing project hooks are missing coverage; missing CDP is unavailable.
- A supplied actual camera forward/right basis overrides a misleading positive yaw counter. Existing numeric-angle
  and recovery checks remain compatible; a missing world basis limits independent direction evidence.
- Safe Start/Play/Begin labels can carry narrative text. Destructive/external actions retain their deny filter.
- Existing .nova/controls.json now supports expect.gameplay_visible, captured screenshots and mobile-landscape.
  New changing-weather/time games and relevant visibility fixes need two transition checks per requested desktop/
  phone viewport. Camera-only fixes do not acquire a weather matrix. This is bounded representative coverage,
  not proof of every possible weather/time/camera combination. The current task override remains available.
- Darkness reuses the same PNG decoder and screenshot. It also examines the central play area when the overall
  frame is already very dark, preventing a bright HUD from masking lost world detail. A defect needs two frames.
  It is a heuristic requiring contextual review for unusual intentional darkness, not a numerical art score.
- Scenario screenshots are copied into existing evidence and correction paths. Missing/unavailable captures cannot
  become successful evidence. Verifier changes invalidate cached evidence; unchanged evidence still reuses normally.
- Two source-linked Knowledge lessons are seeded idempotently; presentation observations remain proposed and owner
  edits are preserved. A selectively loaded rendering-review reference supplies concrete criticism and reusable
  colour-management/batching/camera practices. It adds no blanket aesthetic, new mandatory art document or model call.

## Validation and overhead

Actual NOVA night probe with unchanged game files, 844×390 Chromium software rendering:

| State | Full-frame median / P90 | Central median / P90 | Updated check |
| --- | --- | --- | --- |
| Noon | 93 / 163 | 107 / 199 | passed |
| Midnight, first sample | 12 / 32 | 14 / 36 | failed, confirmed by a second frame |
| Midnight, confirmation | 12 / 33 | 14 / 39 | failed |

The preceding rule required full-frame P90 ≤30, so these observed midnight frames passed it. The updated rule
rejects this actual case. NOVA reported 299 draw calls and 31,789 triangles at DPR 0.62 on the software renderer;
these are local diagnostics, not physical-device performance. Neither submission was optimized or modified.

Regression fixtures cover healthy dark-themed gameplay, crushed night behind a bright HUD, controls hidden only in
landscape, third-finger action with move/look, repeat after cancellation/rotation, and positive reported yaw with
inverted actual world direction. Existing conventional editors, explicit state/menu handling and backend workflows
are included. Targeted results and full CI status are recorded in the PR.

A sequential local probe comparison on the same NOVA build measured daylight at 892 ms before / 798 ms after,
and midnight at 721 ms before / 1,380 ms after. The additional 659 ms confirms the detected defect with a second
frame. These are individual software-browser samples, not a general speedup or a full-task benchmark.

No dependency/download/model-call overhead was added. The extra central-region statistic uses the existing PNG.
The 3D touch experiment runs only for matching gameplay requests, with two bounded 250 ms input samples and fresh
local loads to isolate state-changing actions. Transition captures run only where declared/required; costly unrelated
rendering/physics/model benchmarks are not added. The fixed retrieval and task budgets continue to apply.

## Next priorities

Run a controlled new DeepSeek V4.1 Flash benchmark using these coverage checks, keeping prompt, budget and device
fixed. Review gameplay at representative weather/time states and measure per-phase verification time and actual model
usage. Collect the task's native skill/tool ledger and trusted QA report. Only then assess whether a small selective
visual-review escalation has value. Artistic judgement, animation feel, hardware thermals and physical iPhone/Safari
behaviour remain unproven by these fixtures; an automatic image pass is never equivalent to that evidence.

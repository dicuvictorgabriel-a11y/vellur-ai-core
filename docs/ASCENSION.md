# Project Ascension

Baseline is `50488c2` (includes persistent Chat learning). Changes use the existing task, Knowledge, OpenCode, model
router, browser verifier and release paths. This PR focuses on verified delivery and avoidable context and verification
work. It adds no runtime dependencies or services and makes no live model calls.

| Area | Finding and change |
| --- | --- |
| NOVA-0074, inverted joystick | The owner reports horizontal inversion on the NOVA Coder route with DeepSeek primary. The previous browser verifier exercised forward motion and accepted any displacement. A real Chromium fixture passed with inverted left/right and with horizontal input disabled. The new verifier tests left, right, forward and back independently against the rendered view's camera basis, then tests simultaneous movement, look and action. Both orientations use real CDP touch. A missing basis cannot produce a pass. The phone-only path now runs before the browser context closes. |
| Knowledge and context | The initial prompt fetched Context Bridge collections, including recent operational events that were unrelated to implementation. It now uses live, scoped FTS Knowledge from the owner brief and acceptance criteria. The selector prioritizes control terms in long game briefs and filters retired records and skill supplements before ranking. Records carry ID, version and provenance. Locked decisions, project history and additive skill notes stay in their existing stores. The ledger and compaction prompt keep original constraints, feedback, checked commands and open work. Router compaction applies only to tool output; long owner messages are preserved. |
| Execution discipline | Small tasks can make a direct change. Complex work retains scoped skills and tracked work. Interactive work asks for the first functional preview early. Report-only corrections reconcile citations and todos once; they do not request new research or rerun passed checks. Missing evidence still prevents verified delivery. Unchanged product failures retain the existing stop rule, and unrelated non-web corrections no longer request Playwright. The runner computes changed files once for reporting and syntax instead of staging and scanning twice. Browser fingerprints include runtime assets such as GLBs, textures and fonts, with complete file hashes. |
| Routing | An explicitly chosen task route uses its saved target order and configured fallback rules. Task and request screens show the latest upstream target that accepted the request. Implicit tickets retain the owner's automatic routing settings. DeepSeek Flash remains the configured economical primary where set by the owner. |
| Visual and game specialization | The existing design skill starts from a real user task and its feedback, accessibility and recovery states. The game review path uses actual gameplay screenshots, lighting scenarios and frame pacing. Three.js is suggested for new 3D browser games with no engine specified. The existing game skill loads a component reference on demand, while Godot, Unity and established project stacks remain available. |
| Self-knowledge | NOVA Core tasks get the recorded installed revision, the existing architecture index in AGENTS.md and the worker's `nova-capabilities` discovery command. The worker's installed inventory and the controller's skill registry answer different questions. Neither is copied into every prompt. |

## Upstream review

The prior design and capability audits already cover IBM Carbon, Material 3, Apple HIG, WCAG, Impeccable, glTF
Transform and Spector.js. Preserve those integrations. For keyboard interaction, focus and state announcements use
the W3C patterns with the project's existing component library. React Spectrum (Apache-2.0) is an actively maintained
reference but another component suite would duplicate Carbon in NOVA. [Design audit](intelligence/REPORT.md) ·
[Capability audit](CAPABILITY-AUGMENTATION.md) · [WAI-ARIA APG](https://www.w3.org/WAI/ARIA/apg/patterns/) ·
[React Spectrum](https://github.com/adobe/react-spectrum)

Three.js (MIT, active December 2026) ships Octree/Capsule collision, animation mixer/crossfade and instancing examples.
Rapier (Apache-2.0, active November 2026) provides character controllers and joints with JS/WASM bindings. It adds
download cost and simulation work, so use it when the workload calls for physics. Ecctrl (MIT, activity September
2026) shares R3F, React and Rapier and is appropriate only with compatible peers. Recast (Zlib, activity February
2026) is a native navmesh option with binding and build costs. The older cannon-es repository showed January 2024
as its last push, so no new default was introduced. Sample asset licences and matching engine versions must be
checked before reuse. No upstream installers or packages from these candidates were run. The new reference points
to source and preserves local mobile controls and asset tooling. [Three.js](https://github.com/mrdoob/three.js) ·
[Rapier](https://github.com/dimforge/rapier) · [Ecctrl](https://github.com/pmndrs/ecctrl) ·
[Recast](https://github.com/recastnavigation/recastnavigation) · [cannon-es](https://github.com/pmndrs/cannon-es)

## Comparable measurements

| Workload | Baseline | Updated |
| --- | ---: | ---: |
| Preview 503 fix, initial prompt including seeded operational history | 10,191 chars | 8,317 chars (−18%) |
| Three.js browser game, same scoped joystick lesson and history | 10,978 chars | 9,321 chars (−15%) |
| Account UI redesign, same operational history | 8,860 chars | 6,974 chars (−21%) |
| Context Bridge calls to build each initial prompt | 8 | 0 |
| Reporting-only failure with no workspace fingerprint | Up to 2 correction continuations | 1 continuation, then stays unverified |
| File inventory step with 10 changed JS files, 12 runs per version | 2 scans, 10 syntax checks; median 366.7 ms | 1 scan, 10 syntax checks; median 374.2 ms |
| Inverted / missing joystick horizontal axis | 2/2 false passes | 0/2 false passes |
| Positive control and independent camera reversal, Chromium emulation | Previous controls verified only concurrent forward motion and look | Correct game passes, reversed camera rejected |

Prompt sizes are measured in Unicode characters, with eight representative local history records and 250 repetitions
per workload. They are not token estimates or a production saving claim.
Verification scan count improved; this sample showed no wall-time speedup. Additional directional coverage adds
about two seconds of input sampling per mobile visit across both orientations. Browser suite wall time varies
with Chromium and CPU availability.

OpenCode 1.19.5 ran a scripted backend task and a visual task through the real runner. Backend used one request and
listed three relevant skills. Visual used four requests and loaded `nova-design` on demand. A separately reopened
Knowledge database provided an owner lesson to the selected native skill. The scripted model read that skill and
added the requested note to the actual generated preview file. The unrelated scope did not receive it. Impeccable
ran against the generated file. The separate Chat integration test exercises the authenticated native tool path,
persisted readback and retrieval from an independent conversation. These are repeatable protocol and behavior tests.

## Production validation and release

Cloud cannot reach the live panel (connect proxy 403), and the real execution ledger, exact record #54, deployed
build at task start and raw skill calls for NOVA-0074 were unavailable here. The verified QA gap explains how
inversion could escape a passing run. It does not establish whether record #54 was retrieved or applied in that task.
There are no comparable live numbers for tokens, spend, reasoning or elapsed time, and fixture results do not
establish physical phone performance or higher subjective design quality. Browser checks depend on accurate
app-provided camera/position readback and a playable area with room to move. A dedicated vehicle heading check and
a representative physical-device performance run remain separate from this on-foot verifier. Advanced ragdoll,
combat and navigation references are available for scoped reuse evaluation; this PR does not ship a new engine or
claim that those subsystems were implemented and validated.

Merge after the PR tests pass. In Settings → System & versions, install the tested merge commit through the usual
release control, or let the configured automatic updater install it after active tasks end. Confirm the installed
commit before launching a comparable NOVA Coder game and web-app task. Compare the effective target, timing, usage,
correction history and verification from their execution pages against NOVA-0074 and a comparable prior web task.
Use the previous tested release in System & versions for rollback. This PR adds no data migration or memory rewrite.

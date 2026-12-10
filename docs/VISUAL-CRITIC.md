# Experimental visual critic

The feature is off by default. It reuses NOVA's controller, router/provider credentials, usage ledger, task snapshots, Knowledge ownership boundaries and independent quality checks. It adds a finite asynchronous request per assessment and a small Pillow dependency for bounded screenshot similarity. No daemon, new database or execution model is required.

## Configuration and checkpoints

In Service Desk, open New request and enable Visual judge below the execution model. Choose a configured vision model and the review allowance, initially $0.03. Submit request starts the task with that permission and automatic screenshots. An empty model list links to Models for provider/catalog/pricing setup. Review is off on each new form until explicitly enabled. The choice is retained in ticket options for recovery executions.


Authenticated task creation accepts an optional `visual_critic` object. The owner can also PUT the same object to `/autopilot/api/agent/tasks/{id}/visual-critic` using the existing authenticated CSRF-protected API.

```json
{"enabled":true,"target":"provider:vision-model","allowed_targets":["provider:vision-model"],"budget_usd":0.03}
```

The target must be an existing usable API provider with vision capability and known token prices. Listing it in allowed_targets explicitly permits that separate reviewer for this task. Leave the feature disabled for tasks whose model restrictions prohibit a critic. No model is selected automatically and no GPU is provisioned. The execution route remains the task's selected route.

OpenCode 1.19.5 native `tool.execute.after` hooks forward tool-reported PNGs (including Playwright Markdown paths and read-tool images) from the task source or temporary workspace. No screenshot-folder convention or `nova-critic` readback is required. Existing capture bytes are copied into the existing import channel; the controller's existing task-follow cadence submits the newest source-bound capture. No second capture, new polling loop or persistent reviewer agent is added. Repeated reads of the same file are suppressed before forwarding; controller image similarity, cost reservations and attempt limits remain in force.

Ready findings are pushed to the runner. Its native `experimental.chat.system.transform` hook consumes them once at the next normal model-request boundary, revalidating the source revision. The marker contains only an ID; the runner supplies current authoritative advisory findings. Findings are capped at 1,600 characters and cannot waive owner requirements or QA. No extra model call or continuation is started. A result finishing after the last model request remains queued; it cannot retroactively alter an already delivered result. Continuation injection remains a fallback, with native delivery recorded to avoid duplicate inclusion.

The local capture-forwarding batch has a 1.5-second total request deadline; errors fail open. No hook waits for remote inference. Local deterministic contract findings use the same feedback channel. The authenticated configuration endpoint synchronizes permission changes to an active new runner. Existing running processes created by older releases require a normal continuation to load the hooks. Source and temporary PNGs outside the workspace or inside private attachment/configuration directories are rejected. Explicit checkpoint submissions can still batch up to three viewpoints.

`nova-critic submit FILE.json` accepts a compact scene contract from the project's Godot, Three.js, Blender or UI inspection code.

```json
{"purpose":"A wheelchair-accessible station, gameplay camera, preserve original shell",
 "shots":["station-front.png","station-side.png","station-reference.png"],
 "relations":[{"name":"exit clear width","kind":"clearance","measured":0.35,"minimum":0.8,"maximum":2}]}
```

Supported relation measurements include distance, clearance, proportion, orientation and contact. Export them in consistent project units from actual engine queries or ASCENSION placement/contact probes. Numeric range violations are returned before a provider call. Existing failed placement, gameplay-visibility and text-contrast checks take precedence too. Submitted measurements are advisory and explicitly labeled as requiring engine verification. Arbitrary meshes, navigation and functional semantics are not inferred from these numbers.

For UI screenshots use the existing browser capture. For Godot/Three.js use actual gameplay viewpoints. Blender can submit its rendered PNGs through the existing task screenshot folder. These integrations share the image interface. Automated engine-specific semantic exporters are not bundled. At most three PNGs, each under 2 MiB and two million pixels, enter one assessment. The purpose field and owner objective provide context. Reference and state roles should be named explicitly in the purpose.

## Bounds and safety

- At most three frontier attempts per task, including failures, persisted across controller restarts. At least 60 seconds between submitted assessments.
- A 15-second deadline covers provider queueing and response, with two assessments in flight across the controller.
- Exact batch hashes and conservative 16-by-16 RGB thumbnail comparison suppress unchanged or very similar screenshots. Purpose and relation changes invalidate similarity. Small but important changes can be missed by perceptual comparison, so meaningful contract changes should update the purpose/relations.
- Full workspace content fingerprint at submit, completion and consumption rejects stale source revisions. Godot export file identity is included because a rebuilt preview can change without a source edit. It conservatively invalidates on unrelated file edits too. Screenshot capture and source snapshot are not atomic, and animated state changes without file changes are not represented by that fingerprint.
- The task reserves a conservative input/image allowance and 768 output tokens before each call. Reservations remain consumed after errors/timeouts/restarts. Monthly budget and provider usability checks reuse the router.
- The $0.03 allowance is configurable up to $1. Provider-reported charges and token estimates are separate. The allowance bounds local reservations, while a provider can bill differently from estimated rates. An absolute external billing cap requires provider support.
- Unavailable providers, malformed images, invalid JSON, low-confidence findings, exhausted allowance and timeouts fall back without blocking mandatory QA. Response size and findings are capped.
- Results are untrusted advisory evidence. The primary agent must confirm a correction and preserve requirements. Nothing promotes a critic claim to verified Knowledge, weakens mandatory QA or grants shell access.
- Per-task GET configuration and task details expose attempt count, reserved cost, latest target, duration and recorded critic cost. A bounded history records submission dispositions, assessments, checkpoint readback and prompt inclusion. Readback or inclusion alone cannot prove that the agent acted on a recommendation. The usage ledger tags calls as `critic:{id}`. These costs are separate from existing execution-only task totals.

## Reuse review

Reviewed source on 2026-12-10, without running upstream installers.

| Candidate | Source and license | Assessment |
| --- | --- | --- |
| agent-vision-toolkit | Anionex/agent-vision-toolkit, MIT, `328c0ae015a109d0b5539f0dd38cd65974b8147e`, last push October 2026 | Real OpenAI/Responses/Anthropic clients and OpenCode image adapters. Intent-conditioned image review is applicable. Its proxy, credentials and retries overlap NOVA's router. Reuse NOVA's provider path and use a compact purpose-conditioned request. No copied upstream client code. |
| SceneCritic | lab-spell/SceneCritic, `99f287acbfbf3970e90718895eeb10c87462dbf8`, last push April 2026 | Symbolic indoor evaluation, ontology/testbed/render pipeline. README requires DSPy, PyTorch and optionally SGLang. No root license identified in the reviewed tree. No code vendored. Semantic relations inform the explicit contract approach. |
| SceneEval | 3dlg-hcvc/SceneEval, MIT, `116881e7945dcf7dbc58f7c64590a4c0b99c5cf5`, last push June 2026 | Actual collision, navigability, bounds and opening-clearance metrics. Conda/trimesh/FCL/embree/OpenCV stack and specific scene conversion. VLM required for several semantic metrics. Too broad for the controller. Existing engine collision and ASCENSION probes remain the execution route. No claim that NOVA implements SceneEval's metrics. |
| agent-visual-diff | lbframe/agent-visual-diff, MIT, `73f94782f90b4c608de64ff7953efa6f8bdb71c4`, 0.1.0, September 2026 | Real pixelmatch/pngjs comparison and ranked connected regions, Node 22. Good optional pixel-regression tool. It does not evaluate intended use. No new Node service or package added to the Python controller. Pillow thumbnails suffice for conservative deduplication. |
| UI Critic marketplace listing | Requested URL returned HTTP 404 through the available GitHub access | Publisher, actual action source and license could not be established. Similar repository names are insufficient evidence of provenance. No installation. |
| Spatial-IQ | NVIDIA/Spatial-IQ, BSD-3-Clause, `ed1c3a1de8f4b481ac6d8b57f31d32b3121fd611`, October 2026 | Hierarchical spatial benchmark, multi-view blocks, API clients and evaluation. Generation uses Isaac Sim 4.5, with OCR/training pipelines. Useful evaluation categories, no lightweight drop-in scene critic. No dataset or framework installed. |
| Pillow | 13.0.0, HPND, Python Imaging Library/Pillow | Mature local PNG decoder and thumbnail implementation, pinned for deterministic bounded processing. Adds one dependency, no paid requests or background service. |
| Existing ASCENSION | NOVA placement, contact, gameplay visibility, contrast, frame-pacing and screenshot infrastructure | Direct integration and source-version checks. Existing router records provider usage and enforces monthly policy. |

Repository activity and licenses do not establish security certification. Research systems and the 0.1 visual-diff package have different deployment maturity. No external framework or upstream executable was installed into NOVA for this feature.

## Validation and release limitations

The tests use the real background scheduler and controller/API code with deterministic or simulated providers. They cover disabled/default permissions, local semantic defect cases and a valid control, nonblocking delivery, deduplication, stale results during and after a call, timeout, persisted reservations and the actual router's usage accounting with a mock HTTP provider. A measured mock dispatch was 0.758 ms and the mock assessment 1 ms. These timings exclude remote inference and live-runner fingerprint cost.

Local relation fixtures include blocked clearance, bad proportion, unsupported contact and reversed orientation. They verify the contract check, not automatic extraction of those errors from rendered geometry. A mock frontier response tests actionable delivery, not visual judgment. The native lifecycle regression now executes actual OpenCode 1.19.5 tools, the runner/controller/router and Chromium: it captures black-on-black text in the task temporary directory, forwards that capture, injects a controlled critic finding at a normal model boundary, executes an edit and independently renders the corrected white background. One assessment and one forwarded screenshot are asserted, as is native-boundary delivery history. Both model responses are scripted, not live inference. No live frontier/DeepSeek A/B task, subjective artistic scoring, physical-device run or unconstrained model correction was performed. No claim of semantic-quality uplift, low false-positive rate on real scenes, less than 5% overhead or near-zero production blocking latency is supported yet.

Before enabling a benchmark task, configure an available permitted vision provider and compare the identical task/scene/model/Knowledge snapshot with the critic off and on. Record task completion, owner-rated quality, false positives, corrections, all usage tagged critic, total elapsed time and dispatch/fingerprint latency. Keep the 1–3 assessment and 5% overhead targets as acceptance targets. The feature remains experimental and off until those measurements justify activation.

Baseline source is the parent release `991dd29a747c0ae36b2183bdbc575ff36fc9a390`. Source tags preserve the code, while exact provider/model revision, Knowledge state and runtime image must be recorded with each live benchmark. No live configuration was changed.

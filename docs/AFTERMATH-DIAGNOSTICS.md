# NOVA-0079 investigation

The owner supplied a truncated execution transcript for task 79. The project repository was still README-only during inspection, /work/t79 was unavailable in Cloud, and access to the live panel returned CONNECT 403. The original workspace, production cgroup counters, exact shader/scene cost and critic usage ledger were unavailable. No claim is made that the production cause or a critic-driven correction has been proven.

## Observations

The supplied trace reports title 1440x900 rAF 0.4 FPS, gameplay 1440x900 0.41 FPS, and gameplay 800x450 0.89 FPS. Engine telemetry was near 1 FPS. The page was visible and focused with DPR 1 and matching backing dimensions. A plain HTML button clicked successfully. The game start button was present, topmost and geometrically stable, and fonts were ready. Locator clicks, including force, timed out. Low-level mouse input eventually changed game state.

These observations establish severe responsiveness loss while the Godot page runs. They weaken explanations based solely on a broken selector, missing font or hidden page. They do not distinguish software rendering, CPU throttling, Godot runtime and scene implementation. Reducing pixel area by 3.6 times improved reported throughput about 2.2 times. That supports a resolution-sensitive component alongside other costs. It cannot identify a shader, physics or engine defect.

The title and gameplay rates were almost equal. Inspect whether the world continues rendering/simulating behind the menu before attributing cost to gameplay interaction. The partial material source warms noise textures at startup. It does not show procedural noise regeneration each frame. Triplanar textured surfaces, shadows, voxel meshes and rigid bodies are candidates for measurement, not established causes.

The committed Compose profile limits the agent to 1.5 CPUs, 3584 MiB memory, 1024 PIDs, 256 MiB shared memory and a 512 MiB /tmp tmpfs. The browser uses --disable-dev-shm-usage and permits SwiftShader. These are configuration facts, not verified resource usage or the actual renderer for task 79. Increasing memory or changing renderers without measurements would be speculative.

## Execution process

NOVA correctly checked hit testing, font readiness, visibility, focus and a plain-page control. It ran 38 project headless checks and exported the Web build. Those prove specific logic and export outcomes, while actual gameplay remained impaired. Repeated equivalent click/reload/force/font variants from roughly 13:50 through 13:56 consumed minutes after the same symptoms were established. Scene/material polish continued before resolving the performance risk.

The small-viewport desktop probe reporting coarse=false and touch=false is consistent with desktop browser mode. It is not a mobile-input test. A rendered screenshot being read does not prove a separate Visual Judge ran.

## Implemented diagnostics

Reuse Playwright, WebGL and kernel cgroup files in the existing worker. No new service, model or dependency.

- Existing nova-browser-check supports preflight_only. Its blank-page rAF control and WebGL renderer report run in the existing browser before loading the product. Two GL clear/finish sizes are diagnostic controls, not GPU benchmarks or representative game workloads.
- Canvas pages receive frame-pacing sampling before expensive locator interactions. Sparse samples are retained instead of discarded. Sampling errors are explicit.
- A sustained median frame interval at least 500 ms over two samples, or delayed sparse sampling beyond two seconds, ends this interactive verification as unavailable. It never grants acceptance. It does not assign fault to infrastructure or product.
- The worker records actual cpu.max/cpu.stat, memory, PID and shared-memory/tmpfs counters before/after. Changes in throttled time are evidence to inspect alongside rendering measurements.
- A performance-limited diagnostic can be reused for 120 seconds only with the same source/profile/verifier fingerprint, browser path and resource ceilings. Source changes invalidate it and force_browser=true bypasses it. Resource contention can recover within this window, so reuse is explicitly labeled.
- .nova/browser-diagnostics.json preserves task evidence. Existing Knowledge receives a proposed, sourced lesson about the diagnostic sequence. It retains uncertainty about the root cause. The Godot reference describes the preflight and a two-equivalent-failure stop rule.
- The script remains a finite diagnostic. It cannot prevent every custom Playwright command the primary agent might repeat.

## Visual Judge audit

The screenshots in the supplied excerpt are written to /work/t79/tmp and read by the primary agent. The controller's importer reads only the task shots directory, exposed as VELLUR_SHOTS. Runner auto_screenshots runs after the OpenCode process exits, so it cannot by itself produce early gameplay feedback during that run. Existing checkpoint guidance asked the primary to read nova-critic without explicitly explaining this directory boundary. The enabled-workflow prompt now asks for gameplay checkpoint PNGs through vellur-screenshot into VELLUR_SHOTS before reading feedback. It does not silently upload arbitrary temporary images.

The supplied excerpt lists nova-critic as an installed command but contains no demonstrated invocation, critic:{id} usage row, returned findings or prompt injection. Changes to materials and world geometry are visible, but their causal connection to a critic is unverified. The transcript is truncated and cannot establish that no earlier assessment occurred.

Code inspection found that the automatic three-image batch could exceed the conservative $0.03 admission allowance for the recommended GPT-4.1 mini token rates. Budget refusals were not persisted as assessment history. The automatic scheduler now submits one latest image. Explicit multi-view submission still supports three images and retains the budget guard.

The controller now records a bounded history for submission disposition, generated findings, checkpoint-tool readback and inclusion in an existing continuation prompt. Stale source revisions still invalidate findings. These records distinguish availability and delivery. Observable corrections require comparing subsequent source/render evidence, so neither history nor prompt inclusion is reported as proof of model compliance. Historical missing records cannot be reconstructed by this patch.

## Validation scope

Local tests cover a deliberately blocked rAF page, healthy browser preflight, severe-performance early termination, unchanged-diagnostic reuse, source invalidation, explicit retry, budget-refusal persistence and recommendation readback history. Provider tests use mocks. No paid inference or benchmark-game source change was made.

A local official Godot Kinematic Character export was compared at 1440x900 and 800x450 under Chromium 156/SwiftShader. Blank-page rAF intervals were about 16.7 ms. The official workload also showed much longer intervals, including a sparse 783.3 ms interval at 1440 and median 250 ms at 800 in one exploratory run. These local runs included startup and concurrent diagnostic load. They demonstrate that a reference Godot workload can be slow in software rendering. They do not reproduce the VPS allocation or establish AFTERMATH performance or a universal Godot limitation.

To isolate production cause, preserve the project revision and measure plain browser control, an empty Godot scene and AFTERMATH at identical backing resolution. Record renderer, cgroup deltas, engine render/physics monitors and a browser Performance trace. Then vary a single workload feature, such as shadows, material complexity or active bodies. Reuse the existing browser Performance/CDP and Godot profiler rather than adding a profiling service.

Production judge audit still needs task 79's stored visual_critic state/history, critic:79 usage and the primary agent's nova-critic results or continuation prompts. The original trace establishes repeated diagnostics, not the contents of those missing records.

Final focused Chromium regressions completed with 12 passed in 7.35 seconds. The broader focused run passed 36 tests. The standard local suite completed with 702 passed and 51 skipped. A final same-fixture comparison of a deliberately 650 ms/frame CPU-blocked page took 22.697 s before and 6.133 s after, returning explicit unavailable verification with two retained frame samples. This is one synthetic comparison, not a measured seven-minute saving on NOVA-0079. Unchanged-diagnostic reuse and source invalidation are covered separately.

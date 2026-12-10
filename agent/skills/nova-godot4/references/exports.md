# Platform and playable preview

| Deliverable | Start here | Evidence |
| --- | --- | --- |
| Web, including iPhone Safari | Compatibility, single-thread Web preset, GDScript. Per-project exports vary with Godot minor version. Confirm third-party assets and GDExtensions support the target. | Play the real routed export early. Observe movement, UI and sound after an input gesture. Test portrait, landscape and rotation while a gesture is held. Inspect the console and network failures. Verify actual iPhone Safari when it is a named acceptance requirement. |
| Native desktop | Preserve existing renderer. Forward+ for supported desktops and advanced features. Compatibility for broad hardware or low specifications. | Import, start the actual scene, play a rendered build and export for the requested OS. Record target architecture, exact editor version and successful launch separately. |
| Native mobile | Profile Mobile first for 3D on modern GPUs. Compare Compatibility on low-end hardware. Measure real devices and thermal behavior. | Use the actual OS build with rotation, safe areas, input and frame-time checks. |

`nova-godot4 --version` reports the pinned standard editor. Use the original release when working with a different required minor version. NOVA provides the editor plus official single-thread Web and Linux x86_64 release templates. Other desktop architectures and operating systems require their matching official templates. For existing Web presets, pass the preset name. Keep separate presets for export options that require cross-origin isolation. Serve the HTML, WASM and PCK together. Use staging output under `.nova/godot-web/` for NOVA's preview.

For a fresh workspace run `nova-godot4 --headless --path PROJECT --import` then `nova-godot4 --headless --path PROJECT --fixed-fps 60 --quit-after 12`. Reuse the import cache for the next verification. For scene assertions, use the project's actual script or test runner. For a rendered check use `--write-movie` with a bounded frame count and a render/display backend, or capture play through the Web preview and the existing screenshot tool. Compare representative gameplay, pause and failure states. The native startup check proves the main scene starts. Record scripted gameplay outcomes separately.

Check render and physics time, draw calls, memory, initial download and spawn delay. Use Godot's profiler/monitors and browser DevTools. Try resolution scaling, visibility ranges, MultiMesh, occlusion and baked lighting with a comparable frame capture. Treat Chromium software rendering and desktop WebKit as test environments. Physical-device performance needs a device run.

- [Godot command line](https://docs.godotengine.org/en/stable/tutorials/editor/command_line_tutorial.html)
- [Web export and browser caveats](https://docs.godotengine.org/en/stable/tutorials/export/exporting_for_web.html)
- [Renderers and feature matrix](https://docs.godotengine.org/en/stable/tutorials/rendering/renderers.html)
- [Linux export](https://docs.godotengine.org/en/stable/tutorials/export/exporting_for_linux.html) · [Windows export](https://docs.godotengine.org/en/stable/tutorials/export/exporting_for_windows.html) · [macOS export](https://docs.godotengine.org/en/stable/tutorials/export/exporting_for_macos.html)

For browser timeouts, run the existing checker once in preflight mode:
`nova-browser-check '{"preflight_only":true}'` (use the installed Chromium path through its existing `exe` option if needed).
It reports blank-page rAF responsiveness, renderer and GL clear timings. Compare with gameplay at identical backing
resolution. Read `.nova/browser-diagnostics.json` before repeating diagnostics. A successful plain-page click and a
slow Godot page narrow the problem to the loaded workload and its rendering environment. Measure an empty Godot
scene, shadows/materials, draw calls, physics cost and CPU throttling before attribution. Stable DOM geometry or a
forced click does not repair a blocked main thread. After two equivalent timeouts, switch to this comparison and
preserve the result. A lower resolution alone cannot establish physical-device performance.

AFTERMATH lesson: use `nova-godot4 verify [project-dir] [Web-preset]` from the task repository root for one combined
export, project-test, startup and existing browser-verifier report at `.nova/godot-check/evidence.json`. The browser
profile reuses desktop, phone, landscape, orientation, simultaneous inputs, visibility and frame pacing checks;
`.nova/controls.json` supplies project-specific outcomes. `tests/run.gd` or `tests/run.tscn` must exercise actual physics
and gameplay. A startup smoke test does not prove physics. Missing probes and unavailable rendering remain unverified.

`preview` reuses a complete export only when source contents, preset, engine/templates and output hashes match.
`preview --force` bypasses reuse for a specific diagnosed cache problem. Group changes before exporting. Reuse the
report until relevant inputs change. The runner records export/diagnostic repetition and notifies the normal model
boundary; this is a recovery signal, never a time cap or permission to skip mandatory requirements. For identical
pass/fail changes preserve the failing output, seed, resource state and timing; investigate instead of rerunning until
green or relaxing assertions. Keep production rendering settings intact when the sandbox uses SwiftShader.

The development `verify` command uses desktop/phone plus requested rotation and touch coverage; the independent final
gate retains the task's complete matrix. Exit 2 means unavailable coverage, not a product test failure. Read its
`verification_strategy` for actual project/native evidence and unverified scopes. Engine cleanup warnings are reported
separately; genuine script errors still fail. Browser-engine names such as WebKit/Safari do not establish software
rendering. The infrastructure routes unavailable-verifier investigations separately; do not lower production art to
make a sandbox probe pass.

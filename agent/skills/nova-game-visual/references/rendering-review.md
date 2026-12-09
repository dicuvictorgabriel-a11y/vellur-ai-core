# Rendering review and reusable implementation choices

Use for a new game presentation or a concrete visual defect. Keep the product's chosen aesthetic and engine.
Use existing DESIGN.md and the current task report. No additional review document is required.

## Make criticism actionable

Inspect a real gameplay capture at the target size. State which silhouette, path, material or interaction fails to
read, where it is in the image, the suspected layer, and one reversible change. Re-capture the same camera/state
and compare. "Looks cinematic" or "screenshot checked" does not establish quality. Correct the largest discrepancy
before adding more content. Keep creative weather, storytelling and motion when they work.

For a representative scene, inspect foreground contact/detail, mid-distance navigation and a distant landmark.
Reserve value/shape/colour roles for the player, hazards and interactions. Test actor silhouette against both sky
and terrain, inside/outside, and the darkest supported weather/time state. Decorative detail needs a composition
role; object count alone is not a quality metric. Tune motion at gameplay distance, including foot contact, turning,
acceleration/stopping distance, camera-wall collision, and feedback from actual physical interactions.

## Reuse the renderer before adding effects

For Three.js, inspect the installed revision first. The official colour-management guide explains working linear
space versus displayed sRGB. For a custom ShaderMaterial producing linear scene colour, use the revision's
`tonemapping_fragment` then `colorspace_fragment` after writing gl_FragColor. Check the existing renderer's tone
mapping/output settings. A final compositing pass or already encoded colour needs different treatment to avoid
converting twice. Do not copy shader chunks from an incompatible revision or assume setting outputColorSpace alone
converts an arbitrary fragment shader. Verify with a neutral swatch alongside a standard material in the same scene.

For water, inspect normal variation at multiple spatial scales, view-angle Fresnel response, reflected sky colour,
contact/wake cues and shared fog/exposure. These can be procedural or use assets. Choose the simplest technique that
meets the visual target and measured frame budget. Ray tracing is optional and needs its own device measurements.

Batch compatible static props with the project's existing instancing or Three.js BufferGeometryUtils mergeGeometries
(from the same installed Three.js release, MIT). Keep material groups, transforms and attributes compatible. Retain
separate colliders and interaction identities; moving/skinned objects need their own treatment. Compare draw
submission, load time and actual rendered fidelity. More triangles or more materials do not prove richer art.

Sources already used by the projects: https://threejs.org/manual/en/color-management.html and
https://threejs.org/docs/#BufferGeometryUtils. These techniques do not require a new package or service when Three.js
is already installed. Equivalent engine-native facilities remain valid choices.

## Coverage through existing NOVA tooling

Keep scenario actions in .nova/controls.json, using existing development/test controls. Each control may use
`initial_state: "gameplay"`, a readable name, normal steps, `viewport: "desktop"` or `"mobile"` (also
`"mobile-landscape"` in the full matrix), and `expect: {"gameplay_visible": true}`. NOVA takes the pictures and
measures them itself. For new games with changing weather/time, declare at least two representative transitions
on desktop and phone, including the darkest navigable condition. A targeted camera-only bug fix does not require
a new weather matrix. The existing per-task verification profile still applies.

For 3D movement games mark `[data-nova-input="move"]`, `[data-nova-look]` and `[data-nova-input="action"]` on the real
interactive surfaces. Expose the existing novaProbe numeric x, z, display-space yaw and action-event counter.
For a vehicle use the dedicated accelerator as the move surface; steering still needs its own directional gameplay
assertions. A native movement button is held, while a movement stick is dragged. Choose an available action at the
scenario state rather than a disabled interaction. NOVA holds move and look and taps the action with a third pointer in portrait and landscape, then cancels/repeats.
If the action opens a dialogue, it is measured after movement/look so an intentional pause is valid.
For a world-direction cross-check, return forwardX/forwardY/forwardZ and rightX/rightZ read directly from the actual
camera transform (e.g. getWorldDirection and its right basis). Never manufacture these from a sign-normalized counter.
A reference test that asserts only yaw -= delta can preserve an inversion. The world-frame right turn must agree.

Missing project hooks are missing test coverage, corrected within the existing task budget. Missing browser/CDP or
capture capability is unavailable infrastructure. Neither proves product functionality. A severe darkness result
is a targeted defect, while conservative brightness checks leave composition and subjective quality to inspection.

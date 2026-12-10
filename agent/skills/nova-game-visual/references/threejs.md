# Three.js game components

Reuse the project's installed Three.js release and existing camera, physics, input and assets. Start a new browser 3D game
with Three.js when the brief leaves the engine open. Inspect the matching upstream source before adding a package.
Keep one functional gameplay slice stable on mobile before expanding the map, animation library or effects.

| Need | First reuse choice |
| --- | --- |
| Walking, slopes, collisions | [Three.js FPS example](https://github.com/mrdoob/three.js/blob/dev/examples/games_fps.html) uses Octree and Capsule for static world collisions. If the project already uses [Rapier](https://rapier.rs/docs/user_guides/javascript/character_controller/), its collider-based character controller covers slopes, steps and ground snap. |
| Animation and physical reactions | Use glTF clips with [AnimationMixer and crossfades](https://github.com/mrdoob/three.js/blob/dev/examples/webgl_animation_skinning_blending.html). Test responsiveness across idle, travel, stops and actions. Use [Rapier joints](https://rapier.rs/docs/user_guides/javascript/joints/) only when articulated bodies affect gameplay. Start with joints and limits before motor-driven poses or active ragdolls. Verify collision groups, impact response and recovery. |
| Camera and HUD | Keep movement, aim, action and vehicle throttle independent. Drive an FPS/TPS/shoulder camera from observed world orientation. Use collision casts for a follow camera. A top-down camera needs a stable map basis. Build a minimal DOM HUD with accessible touch targets, safe areas and feedback for available actions. Verify landscape thumb reach and cancellation. |
| React Three Fiber controllers | [Ecctrl](https://github.com/pmndrs/ecctrl) uses R3F, React and Rapier. Evaluate only when this stack is in use, including supported versions and mobile cost. |
| Navigation | Use simple waypoint/graph steering for small spaces. Evaluate [Recast](https://github.com/recastnavigation/recastnavigation) for obstacle-rich navigation only if the existing pathing fails the workload. Its native implementation needs a compatible browser build or binding. |
| Render cost | Measure on the target device when available. Start with Three.js renderer counters and a browser Performance trace. Try existing instancing, visibility, pixel-ratio and shadow controls against the same camera and scene. [Three.js instancing example](https://github.com/mrdoob/three.js/blob/dev/examples/webgl_instancing_performance.html). |

For input QA expose position and the actual rendered view basis in the existing `novaProbe`. In Three.js, derive
forward with `camera.getWorldDirection` and right from the first column of `camera.matrixWorld` after updating it.
For a straight overhead view use projected view-up for the direction toward the top of the screen. The verifier compares world displacement against this view on all four
directions. Separately test vehicle heading in forward and reverse, stationary camera, multitouch and pointer recovery.

Capture comparable gameplay screenshots at normal and worst visibility, with the player and controls present.
Judge silhouette, task affordances, focus, travel cues and feedback together. A wider contrast histogram or higher frame
rate alone cannot establish readability or feel. Use the existing lighting, art direction and performance references
only where the active scene needs them.

## Import, reconstruction and animation

Start with the original project entry, scene hierarchy, units, forward/up axes, pivots, rest pose, materials and
audio banks. Keep an untouched source and a separate playable copy. For legacy formats, identify the exact source
dialect and importer before choosing a runtime. Prove one room, one animated actor and one original sound from
the source data before scaling out. The source engine or a compatible runtime may already solve the port.

Use the installed Three.js revision's GLTFLoader or FBXLoader. Match any Draco, meshopt or KTX2 decoder to the
asset and device. Inspect skin joints, clip names, texture URIs and material slots with the existing glTF Transform
tool. Clone independent skinned actors with SkeletonUtils.clone. Update each AnimationMixer with elapsed seconds.
Compare rest pose and a named clip at fixed times. Retarget only after mapping the rest bones, axes, proportions
and root motion. Check feet, hands, loop seams and contact from front, side and gameplay camera. For paired actions
align both actors to authored contact markers on a common timeline, test interruption and release, and blend back to
locomotion. Use CCDIKSolver or the project's existing IK for bounded residual alignment.

For a reconstruction, compare corresponding named landmarks with `tools/placement.mjs` in this skill. Pass the
project's Three.js module and matching reference/product roots to `comparePlacement`. Test with a rotated parent and
non-uniform scale. Inspect any signed deviation in the source coordinate frame before moving an object.
For feet or wheels in a known grounded pose, call `supportContact(THREE, anchor, floor, gravity, {reach, tolerance})`
in source units. Choose the specific floor or platform. Verify clear door widths against the controller capsule,
stair rise against step height and camera clearance along actual traversal. Use the existing physics narrow-phase
for intersections. A bounding-box overlap is only a candidate, and hanging props have different support semantics.

## Rendering and diagnosis

Use WebGLRenderer and GLSL for an existing WebGL project, or WebGPURenderer and TSL when the brief and installed
revision support them. Test the chosen backend, fallback, shader precision and texture limits on the target.
Use Linear-sRGB for lighting, sRGB for colour textures, linear for normal/roughness data, and perform output
conversion once. Validate HDRI reflections with a known roughness range and inspect cast/receive shadows from gameplay.
NOVA's desktop Three.js diagnostic uses the engine's devtools hook inside the existing browser run. It reports
material, lighting, animation and draw-call findings. Compare HUD silhouette, contrast under thumb occlusion and
motion in a playable state. Cross-check a finding against pixels and inspect the same camera after one change.

For a specific implementation use the matching official addon or example from the project's release.
[Three.js examples](https://github.com/mrdoob/three.js/tree/dev/examples) ·
[Animation and loader recipes](https://github.com/emiliodominguez/threejs-skills/tree/ac4464c88ea395fc7df938de8db912b81d18c768/skills) ·
[glTF coordinate and skin conventions](https://registry.khronos.org/glTF/specs/2.0/glTF-2.0.html)

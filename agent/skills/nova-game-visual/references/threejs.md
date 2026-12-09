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

---
name: nova-unity-sandbox
description: Use for Unity physics-sandbox systems: grab/carry/throw, breakable and fracturing objects, NPC brains and navigation, a spawn menu with pooling, slow motion, and budgets that keep many bodies at a stable frame time, each proven by playtests.
---

# Sandbox systems in Unity 6

Build each system as a small, testable C# component with tunables; prove it in a PlayMode playtest before the next.
Keep a budget: active rigidbodies, fragments and NPCs have hard caps (tunable) and the oldest are recycled.

## Grab, carry, throw
- Find a target with `Physics.SphereCast` from the hand/camera on a grabbable layer; attach with a
  `ConfigurableJoint` (drives on X/Y/Z + slerp) from the hand to the object — never parent a dynamic body.
- Heavy objects: limit `maximumForce` so they drag; light ones follow tightly. Release: joint destroyed, velocity =
  hand velocity × throw factor (+ the object's own), `ForceMode.VelocityChange` when you add it.
- Measure: `grab.ok` / `grab.miss` counts, thrown object speed, no `physics.fast` spikes after release.

## Breakables and fracture
- Reuse first: pre-fractured pieces generated in the Editor, or runtime fracture with sinanata/unity-mesh-fracture
  (MIT) or OpenFracture (MIT) — copy the licence file next to vendored code; write the integration yourself.
- On break (impulse/`collision.impulse.magnitude` above strength): hide the intact object, enable pooled fragments at
  the same pose, inherit velocity + a radial impulse, fragments on a layer that ignores each other after 1 s, sleep
  and fade out after N seconds; cap total fragments (e.g. 300).
- Measure: `fracture.ms` (time spent in the break call), `physics.bodies.max`, `frame_ms.p95` during a 10-object
  chain break.

## NPCs
- Navigation: `com.unity.ai.navigation` (catalog 2.0.17). Code-built worlds: add `NavMeshSurface` and call
  `BuildNavMesh()` after the level exists; agents `NavMeshAgent` for walkers, or steer physical characters toward
  `agent.nextPosition` with `updatePosition = false`.
- Brains: a plain C# state machine (Idle/Wander/Chase/Attack/Flee/Down) is enough and testable. Unity Behavior
  (`com.unity.behavior`) is not in NOVA's pinned catalog: do not add it unless the owner asks; `nova-unity packages`
  shows what is allowed.
- Perception: overlap sphere + line of sight raycast every 0.2 s, not every frame. Few attackers at once (tokens).
- Measure: `npc.stuck` (no progress 3 s while moving), `npc.path_fail`, decisions per second.

## Spawn menu
- A catalog (C# list or `Assets/Resources/...` prefabs loaded by name), a radial or grid menu navigable with the
  controller (D-pad/stick + A), spawn in front of the player on the ground (raycast), pooled objects, cap per type.
- Give each spawned object a `NovaId` so Game Studio can see it.

## Slow motion
```csharp
Time.timeScale = s;                       // e.g. 0.25
Time.fixedDeltaTime = baseFixed * s;      // keep physics smooth; baseFixed read once at start
audioMixer / AudioSource.pitch ≈ s..1     // optional
```
Always restore both values (pause, scene change, test teardown). Use unscaled time for UI and hit-stop.

## Budgets that hold on Xbox
- `Physics.defaultSolverIterations` 6–8 globally, more only on ragdolls; `sleepThreshold` default or slightly higher.
- Pool everything spawned more than once; no `Instantiate`/`Destroy` per hit.
- Stress playtest: spawn the cap of each system at once, 30 s: no NaN, `frame_ms.p95` within target, captures before
  and after.

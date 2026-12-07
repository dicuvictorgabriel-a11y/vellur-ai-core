---
name: nova-unity-ragdoll
description: Use for Unity characters driven by physics: active ragdolls (ConfigurableJoint PD muscles following an animated pose), balance, knockdown by impulse, get-up, hit reactions and stable joint setups, each measured by playtests (getup time, NaN, explosions).
---

# Physical characters in Unity 6 (active ragdoll)

Reuse first. Reference implementations (read for the technique, write original code): ashleve/ActiveRagdoll (MIT),
sergioabreu-g/active-ragdolls (Apache-2.0). PuppetMaster (Asset Store) is paid: only the owner can decide to buy it;
never assume it is present. Character models and clips: Quaternius Universal Animation Library (CC0) or the owner's
assets, imported as `.fbx`/`.glb` under `Assets/Resources`.

## Architecture (two rigs)
1. **Animated rig** — the model with its Animator (or motion matching), not rendered, colliders off; it gives the
   target pose every frame.
2. **Physical rig** — the visible copy: one `Rigidbody` + collider per major bone (pelvis, spine, chest, head, upper/
   lower arms, hands, thighs, shins, feet ≈ 15 bodies), connected by `ConfigurableJoint`s to their parent bone.
3. Each `FixedUpdate`, every joint's `targetRotation` follows the animated bone; the pelvis is held up and turned by a
   balance controller. Strength (muscle) per bone = the joint drive; weakness = lower drive.

```csharp
// once: remember the joint's start rotation in its parent's space
startLocal = joint.transform.localRotation;
joint.rotationDriveMode = RotationDriveMode.Slerp;
joint.slerpDrive = new JointDrive { positionSpring = spring, positionDamper = damper, maximumForce = maxForce };
// every FixedUpdate: follow the animated bone (local rotation in the parent's space)
joint.targetRotation = Quaternion.Inverse(animatedBone.localRotation) * startLocal;
```
- Configure the joint axes once (`axis`, `secondaryAxis`) and keep `x/y/zMotion = Locked`, angular motions `Limited`
  with realistic limits (knee: one axis, 0–140°; neck small). Enable `enablePreprocessing = false` for stability with
  strong drives; `projectionMode = PositionAndRotation` with small distances keeps bones from separating.
- Start values (tune with `[Nova.NovaTunable]`): spring 800–3000 per kg-scaled bone, damper ≈ spring/20, maximumForce
  finite (no `float.MaxValue`). Legs/spine stronger than arms.

## Stability rules (most ragdoll bugs)
- Mass ratio between connected bodies ≤ 1:4 (pelvis ~15 kg, hand ~1 kg is fine via the forearm chain; never 50:1).
- `Rigidbody.solverIterations` 12–20 and `solverVelocityIterations` 4–8 on ragdoll bodies; `maxAngularVelocity` 20–50.
- `interpolation = Interpolate`; `collisionDetectionMode = ContinuousDynamic` only on fast limbs (hands/feet/weapons).
- `Physics.IgnoreCollision` between each bone and its parent/children; colliders slightly smaller than the mesh.
- Fixed timestep 1/60 (or 1/90 for fights); never change it per frame except for slow motion (see nova-unity-sandbox).
- Never set `transform.position` on a simulated body each frame; move with forces, `MovePosition` only for kinematic.
- Watch `physics.nan` and `physics.fast` (NovaMetrics defaults): any non-zero is a bug to fix, never a target to relax.

## Balance and locomotion
- Upright torque on pelvis/chest: `rb.AddTorque(Vector3.Cross(rb.transform.up, Vector3.up) * k - rb.angularVelocity * d,
  ForceMode.Acceleration)`; turn toward the move direction the same way around up.
- Locomotion from the animated rig (root motion off; move the pelvis with `AddForce` toward the animated root), feet
  planted by the pose; increase balance strength when grounded (SphereCast under each foot).
- Balance lost (pelvis tilt > 60°, or no foot contact > 0.4 s, or an impulse above the knock threshold) → **Down**:
  drop drives to 5–15 %, balance off.

## States
`Standing → Hit (brief weakness on hit bones, 0.2–0.4 s) → Standing` or `→ Down → Resting (speed < 0.3 m/s for 0.5 s)
→ GettingUp (face-up/face-down clip chosen by pelvis forward·up; drives ramp back over 0.6–1.2 s) → Standing`.
Record `ragdoll.knockdown_ms`, `ragdoll.getup_ms` (NovaPlaytest.WaitUntil) and count failed get-ups
(`ragdoll.getup_ms.timeout`). A character that never stands up again is a failed test.

## Hits
`rb.AddForceAtPosition(dir * impulse, hitPoint, ForceMode.Impulse)` on the struck bone, scaled by the attacker's
relative velocity; knock down when the accumulated impulse in 0.5 s exceeds the character's poise. Expose poise,
impulse scale and drive strengths as tunables so the owner can tune feel in Game Studio.

## Playtests that prove it
- Idle 10 s: no NaN, no fast bodies, pelvis height stays within 5 % (`ragdoll.idle_drift`).
- Walk to a point with NovaBot.MoveTo: arrives (`bot.moveto.timeout` = 0).
- Knockdown + get-up 10× in a row: `ragdoll.getup_ms.p95` ≤ target, no timeouts.
- Capture standing, down, back up. 20 characters at once: `frame_ms.p95` within budget.

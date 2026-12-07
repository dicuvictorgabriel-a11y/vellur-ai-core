---
name: nova-unity-combat
description: Use for Unity melee, weapons and impacts that must feel heavy on a controller: attack windows and hitboxes, hit-stop, impulses, camera shake (Cinemachine Impulse), controller rumble, hit sounds and readable feedback, each measured (input-to-hit time, hit-stop length) in playtests.
---

# Combat feel in Unity 6

Feel = **anticipation → impact → reaction → recovery**, all readable at TV distance and measured, not guessed.
Put every number in a `[Nova.NovaTunable("combat", min, max)]` field so the owner tunes it in Game Studio.

## Attacks
- Data per attack (ScriptableObject made from code or a C# table): startup, active, recovery (frames at 60 Hz),
  damage, impulse, poise damage, hit-stop, rumble, sound. Typical light 6/3/10, heavy 14/4/20.
- Input buffer 0.15–0.2 s (press during recovery → next attack); cancel windows explicit.
- Hit detection during *active* frames only: `Physics.OverlapCapsuleNonAlloc` / `SphereCastNonAlloc` along the weapon
  between last and current position (no tunnelling), on a hurtbox layer, each target hit once per swing (HashSet).
- Physical weapons (held with a `ConfigurableJoint`/`FixedJoint` to the hand): damage from relative velocity at the
  contact (`collision.relativeVelocity`, `collision.GetContact(0)`), with a minimum speed so resting contact never
  damages.

## Impact (the first 100 ms)
- **Hit-stop**: freeze attacker and victim, not the world: `animator.speed = 0` and store/zero the hit bodies'
  velocities for 40–120 ms (heavier = longer) on unscaled time, then restore. Global `Time.timeScale` only for a
  finishing blow, always restored (also on pause/scene change).
- **Impulse**: `rb.AddForceAtPosition(dir * impulse, contact, ForceMode.Impulse)` on the struck bone/body; launch
  direction = attack direction + a little up.
- **Camera**: Cinemachine 3 (`using Unity.Cinemachine;`, package + `Unity.Cinemachine` asmdef reference):
  `CinemachineImpulseSource.GenerateImpulseWithForce(f)`; listener on the camera. Small (0.1–0.4), short, and an
  option to turn it down.
- **Rumble**: `Gamepad.current?.SetMotorSpeeds(low, high)` for 60–200 ms, then `SetMotorSpeeds(0, 0)`; call
  `InputSystem.ResetHaptics()` on pause, death, scene change and `OnApplicationFocus(false)`. Never leave it running.
- **Flash**: victim material emission/white tint 1–2 frames (MaterialPropertyBlock, no new materials per hit); spark
  particles at the contact pointing along the normal.
- **Sound**: layered (whoosh on startup, impact on hit, body/armour layer), 3–5 variations, pitch ±5–8 %, one
  `AudioSource` pool; impacts louder than footsteps, never clipping (`audio` lessons in nova-game-feel apply).

## Reaction and readability
- Enemies telegraph (wind-up pose + sound + 0.3–0.6 s) and only a few attack at once (token system).
- Victim reaction scales with damage: flinch → stagger → knockdown (see nova-unity-ragdoll).
- Damage numbers/health bars optional; a hit must be readable without them.

## Measure in playtests
- `combat.input_to_hit_ms` (NovaBot.Press → first hit event): ≤ startup + 2 frames.
- `combat.hitstop_ms` sampled from the real freeze; `combat.hits`, `combat.whiffs` counts.
- Rumble off after the test (`Gamepad.current` motors 0), no exceptions, captures of the moment of impact.
- Example targets: `combat.hitstop_ms.p50` 40–120, `combat.input_to_hit_ms.p95` ≤ 250, `frame_ms.p95` ≤ 20.

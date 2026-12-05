---
name: nova-game-feel
description: Use for Godot 3.6 games with movement, cameras, combat, vehicles or sound: runtime integrity first (floor contact, collisions, camera, spawn/respawn, pause), then controller feel, damage feedback and an event-driven audio mix, each proven by runtime tests and a long scripted session.
---

# NOVA game feel & runtime integrity (Godot 3.6)

Use with `nova-gamecraft` (assets, library, playtests). This skill is about the two things a person notices first
on a console: the game behaves physically (you stand on the floor, walls are solid, the camera is where your head
is) and it feels and sounds deliberate. Your prompt lists NOVA's verified lessons; each has a regression test. Follow
them before inventing anything.

## Order: integrity before polish

1. **Measure before changing.** Write a probe or test that plays the real scene (scripted input through
   `Input.parse_input_event` + `Input.flush_buffered_events()`) and records per physics frame: player position,
   `is_on_floor()`, camera height, camera inside solids, overlay alpha, sounds started. Fix only what it shows; write
   each verified cause down (see "Lessons" below). A guess is a hypothesis until a measurement confirms it.
2. **Movement** — copy `lib/fps_motor.gd` from `/usr/local/share/nova/skills/nova-game-feel/lib/` (plain GDScript):
   gravity every step + `move_and_slide_with_snap` (snap off while jumping), ground acceleration/friction, limited air
   control, coyote time, jump buffer, `infinite_inertia = false`, an upright capsule (`add_capsule`: Godot 3
   capsules lie along Z). Never `velocity.y = -0.1` on the floor, never gravity only when off the floor.
3. **Camera and viewmodel** — eye height from the capsule; look read every frame (`_process`), movement in
   `_physics_process` (physics and render are both 60 Hz here, so no physics interpolation is needed; if they ever
   differ, use Godot 3.6's `physics_interpolation`). The viewmodel never moves toward the camera (near a wall it drops
   and tilts away); in ADS the screen centre stays clear (sight below the line of sight unless the model has a real
   sight); a red dot at the centre replaces the crosshair.
4. **Spawn, death, respawn** — spawn far from enemies and out of their sight; spawn protection (enemies hold fire,
   damage ignored, shown on the HUD); death fires once; respawn resets health, ammo, weapon, velocity, collision,
   input, vehicle state and every HUD effect. A safety net may rescue an out-of-bounds player, but it must count
   rescues and the tests must require zero.
5. **Pause** — gameplay under one node with `PAUSE_MODE_STOP`, menus/HUD `PAUSE_MODE_PROCESS`; a parent in
   PROCESS mode makes every child keep running. Muffle world audio (low-pass) and keep UI sounds.
6. **Vehicles** — a rider is not a second physics body inside the chassis: disable the rider's collision while
   seated, follow the vehicle, exit to a spot tested with the rider's own shape, and leave the vehicle on death.
7. **Damage feedback** — short directional indicators toward the attacker (refresh, do not stack), a brief
   edge-only vignette (centre alpha 0, capped), a soft low-health edge pulse, a dark fade with a countdown on death.
   Every effect has a timer and a reset. Never a full-screen colour.
8. **Enemy pressure** — an attack-token budget (e.g. 2 shots per 1.1 s across all enemies), reaction time, spread;
   the first seconds after a spawn must be survivable.
9. **Controller feel** — radial deadzone, response curve, separate X/Y sensitivity, LT = aim (zoom, lower
   sensitivity, snap only to a visible target, never through walls), RT = fire on the analog axis. Investigate the
   engine's actual input backend before changing mappings (Godot 3.6 UWP: `JOY_ANALOG_L2/R2` are the triggers, Y axes
   are already in SDL convention): never "fix" directions by guessing.
10. **Polish last** — build labels and disclaimers go to an About/Diagnostics screen, not the title or the HUD.
    Keep the previous version recoverable (git branch) before visual changes.

## Audio: events, buses, measured levels

- Copy `lib/audio.gd`. Buses: Master (limiter) ← Music, Ambience, Weapons, Impacts, Movement, UI. Define every sound
  as an event: streams (variations), bus, target level, pitch range, voice limit, minimum interval, spatial
  `unit_size`/`max_distance` (the 1 m default makes a source 20 m away about -26 dB). Fire events on gameplay changes
  (a stride boundary, a landing, a hit), never a loop toggled by per-frame state.
- Measure the files: `nova-assets audio game/assets --write game/assets/audio_levels.json` (ffmpeg loudness, peak,
  silence). The mixer compensates each file to its event's target level. Flags (silent, very quiet, mostly silence,
  very short) are measurements, not taste: listen, and say that a person must judge the mix.
- Godot 3 exports only resources by default: list `"include": ["*.json"]` under `godot` in nova-xbox.json (NOVA's
  default) so level tables and maps ship.
- Sounds: `nova-assets search footstep` etc. (CC0 packs with recorded licences). Never take sounds from another game.

## Proof NOVA expects

- Headless tests (`nova-xbox test`) for: floor contact ratio standing (>= 0.999), every grounded jump press jumps,
  jump height = v²/2g, sustained running into walls never leaves the arena or goes below the floor, camera never in
  the weapon or a wall, damage feedback ends, death once, respawn restores state at a safe spawn, attack tokens,
  pause freezes the world, buses + limiter + level table loaded, one sound per event per physics frame, voice limits.
- A long scripted session (thousands of physics frames, enemies on) checked every frame; `lib/integrity_monitor.gd`
  does the sampling in your own tests. Starting point: `templates/playtest-soak.json` for `nova-xbox playtest`, which
  also samples integrity itself (player below the floor, camera inside solids, sounds stacked in one frame).
- Rendered frames at several points of a match, not only the menu. Look at them.
- Voice counts measured with `--fixed-fps` are not real: game time runs slower than audio time on a software
  renderer. Count events per frame instead.
- Dev-runtime verification is not console verification. Say "verified in the Linux runtime"; only the owner
  confirms the Xbox.

## Lessons (how NOVA remembers)

When a defect is verified, record it with: symptom, verified root cause, the incorrect assumption, the correct
pattern, the reusable source file, the regression test, engine version, and the runtime evidence (numbers). Do not
record hypotheses as lessons; write "hypothesis" in your report instead.

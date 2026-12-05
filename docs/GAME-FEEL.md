# GAME FEEL & RUNTIME INTEGRITY: what the first Xbox playtest taught NOVA

Status: implemented 2026-12-05. Extends `docs/GAMECRAFT.md`, and keeps the same tools: `nova-xbox`, `nova-assets`, the
quality gate, the workflow classifier, skills and Knowledge. No new service, engine or test framework was added.

## The physical playtest (owner, NEXUS Arena 0.3 on the Xbox)

The owner's report:
- the camera repeatedly went below the floor or into invalid views;
- an intense red overlay appeared in the first ten seconds;
- the pause menu was generic;
- the visuals were inconsistent;
- the audio was very low, with isolated transients.

The clip (> 30 MB) could not be attached. Every cause below was **measured in the Linux runtime** of the same game
build (a probe recording each physics frame, plus rendered frames), not inferred from the description. Whether these
causes explain everything seen on the console stays a hypothesis until the owner tests 0.4 on the Xbox.

## Verified causes → fixes (NEXUS 0.3 → 0.4)

| Symptom | Verified root cause | Fix (reusable source) |
|---|---|---|
| Camera/body jitter, jumps ignored, footstep loop restarting | Gravity was applied only off the floor and `velocity.y = -0.1` on it. That push is too small to cross the collision margin, so `is_on_floor()` alternated: 51 % of standing frames were off the floor and 46 % of jumps were ignored. | `lib/fps_motor.gd`: gravity every step, `move_and_slide_with_snap`, coyote time, jump buffer, upright capsule |
| View inside the weapon, near walls | The viewmodel was pushed toward the camera near walls. | It drops and tilts away instead; a test checks `max_viewmodel_z` |
| ADS sight covers the target | The sight model sat on the line of sight. | Sight below the line of sight; red dot at the screen centre; screen-rect test |
| Truck/rider glitches | The rider kept its collision inside the chassis. | Rider collision off while seated; exit point tested with the rider's shape |
| Red screen | `damage_flash` tinted the whole screen at 0.33 alpha and stacked hits. | Directional wedges (refresh, never stack) + edge-only vignette (centre 0, cap 0.32) + low-health pulse + death fade |
| Enemies kept moving in pause | A parent in `PAUSE_MODE_PROCESS` overrides its children. | Gameplay under a `world` node with `PAUSE_MODE_STOP`; HUD/menus process |
| Level tables missing in the export | Godot 3 exports only resources. | `godot.include ["*.json"]` (NOVA's default `include_filter`) |
| Very low audio, isolated transients | Unmeasured files: walking.ogg -38.1 LUFS with 0.8 s of silence; land.ogg -35.9 dB lasting 0.06 s; a 5 s computer noise at -7.2 LUFS used as a click. No buses, and spatial sources at 1 m unit size (-26 dB at 20 m). | `lib/audio.gd`: buses + Master limiter, events with variations, levels measured by `nova-assets audio` (ffmpeg) and compensated, voice limits, same-frame suppression |
| Death at spawn | Spawns were not checked for sight lines or distance. | Spawn far from enemies and out of their sight, spawn protection, attack tokens |

Before → after, Linux runtime, same scenarios:

| Measure | 0.3 | 0.4 |
|---|---|---|
| Full-screen overlay | 0.33 alpha | centre 0 while alive, edge max 0.145 (2400 rendered frames) |
| Standing frames off the floor | 51 % | 1 of 1008 |
| Grounded jump presses that jumped | 54 % | 31 of 32 in the rendered run; every one in the headless tests |
| Frames below the floor / camera inside a solid | not measured | 0 / 0 (soak) |
| Out-of-bounds rescues | not counted | 0 |
| Headless checks | 75 | 144 |
| Rendered playtest | 12 expectations | combat 12/12 + soak 18/18 (104 steps, 8 rounds) |

The washed-out frames in 0.3 were point-blank muzzle-flash bloom against sunlit light walls. In 0.4 the sun and glow
were lowered slightly: mean brightness went from 125 to 119 and clipped pixels from 1.6 % to 1.2 %. That is a small
change, not a solved art problem.

## What NOVA now knows and does

- **Skill `nova-game-feel`** (`agent/skills/nova-game-feel/`):
  - order of work: integrity before polish;
  - the reusable Godot 3.6 library: `fps_motor.gd`, `audio.gd`, `integrity_monitor.gd`;
  - `templates/playtest-soak.json` and `REFERENCES.md` (mature open-source sources).
  It is activated contextually: `workflow.contextual_skills` adds it to an Xbox game request whose text mentions
  movement, camera, combat, vehicles, audio and similar keywords.
- **Verified lessons** (`gamecraft.json` → `lessons`, seeded into Knowledge): 11 new ones. Each has the eight fields:
  - symptom;
  - verified cause;
  - incorrect assumption;
  - correct pattern;
  - reusable source;
  - regression test;
  - engine version;
  - runtime evidence (numbers).
  A test refuses lessons that contain speculation words or lack numbers.
- **Runtime integrity in the playtest**: `nova_playtest.gd` samples every physics frame for:
  - a living player below the floor;
  - the camera inside a solid;
  - the eye height out of range;
  - one sound started more than N times in one frame.
  `nova-xbox` reports problems with the prefix `integrity:`. The gate adds `xbox_runtime_integrity`, which is
  **mandatory** once a player is seen; it is a warning when no player was measured, never a pass.
- **Audio intelligence**:
  - `nova-assets audio` measures loudness, true peak and silence with ffmpeg;
  - the runner adds these facts, and the gate shows `xbox_audio` as **advisory** ("a measurement, not a judgement of
    the mix — a person must listen");
  - ffmpeg is in the agent image and in CI.
- **Evaluation**: `GET /autopilot/api/xbox/evaluation/{task}` adds a separate `game_feel` block (20 points: runtime
  integrity passed 10, skill loaded 4, `nova-assets audio` used 3, audio measured 3). The original 100-point score is
  unchanged, so earlier runs stay comparable.

Decision on physics interpolation: not used. Physics and rendering both run at 60 Hz in these games, so the camera
reads look input every frame and movement stays in `_physics_process`. Godot 3.6 has `physics_interpolation` if the
rates ever differ.

## Platform states stay separate

Dev-runtime verification (Linux, Xvfb, Mesa) is not console verification. A playtest, a soak or a signed package never
sets `launched`, `hardware_verified` or `owner_accepted`. NEXUS 0.4 is **not** hardware-verified until the owner plays
it on the Xbox.

## Transfer evaluation: repair a broken game (the owner runs it)

Fixture: **NEXUS Arena 0.3**, commit `dccfb4b` on branch `claude/nexus-reference-1796480392` of the NEXUS repository.
It is the natural broken baseline: every defect above is present and measured. Agents never start paid runs.

1. In GitHub, create a branch from `dccfb4b`, for example `eval/repair-1`, so the fix never touches 0.4.
2. Service Desk → New request → type **Xbox game**, repository NEXUS, branch `eval/repair-1`, default model,
   budget e.g. $3.
3. Use the same request text for every run:
   > Playtest report from my Xbox: the camera sometimes goes below the floor, the screen turns red in the first
   > seconds, jumping often does nothing, and the sound is very quiet with odd clicks. Find the causes with
   > measurements and fix them. LT aims, RT fires.
4. When the run finishes, open `/autopilot/api/xbox/evaluation/<task id>` while logged in and send the JSON (it holds
   no secrets).

What to read in the result:
- `game_feel.earned.runtime_integrity`;
- whether `nova-game-feel` was loaded;
- whether the agent used `nova-assets audio`;
- the usual scorecard;
- tokens and cost.
Compare with 0.4 above: did it find the floor-contact cause, or only hide it, for example by teleporting the player?

## Tests

- `autopilot/tests/test_game_feel.py` covers:
  - skill files and registry;
  - lesson format (8 fields, no speculation, numbers);
  - the Knowledge body and contextual activation;
  - the export include and integrity problems;
  - the gate (integrity mandatory, kept separate from the playtest, warning when not measured; audio advisory);
  - runner wiring and `nova-assets audio` on generated WAVs;
  - the library in real Godot 3.6 (`GAMEFEEL 8/8`);
  - a rendered playtest that catches a player falling below the floor;
  - the evaluation block.
- NEXUS: `nova-xbox test` (144 checks, including a 2400-frame soak) and `playtest/soak.json`.

# References behind nova-game-feel

Patterns here come from mature, documented sources, adapted to Godot 3.6 and verified in NEXUS (NOVA docs/GAME-FEEL.md).
No code was copied from GPL sources; patterns only.

| Topic | Source | What we use |
|---|---|---|
| Kinematic character | Godot 3.6 docs: KinematicBody, `move_and_slide_with_snap`, "Using KinematicBody" tutorial; godotengine/godot-demo-projects (3.x branch, MIT) `3d/kinematic_character` | gravity every step, snap while grounded, `stop_on_slope`, `infinite_inertia = false` |
| Ground/air acceleration | Quake III Arena `bg_pmove.c` (id Software, GPL-2.0; read for the pattern, not copied) | accelerate toward the wished velocity, friction on the ground, weak air control |
| Coyote time, jump buffer | widely documented platformer practice (e.g. Celeste developers' talks; GDC "Math for Game Programmers: Building a Better Jump", 2016) | jump a few frames after leaving a ledge or pressed slightly before landing |
| Physics interpolation | Godot 3.5+ `physics_interpolation` (project setting, `reset_physics_interpolation`) | only needed when physics and render rates differ |
| Pause | Godot 3 docs: "Pausing games" (`pause_mode` STOP / PROCESS / INHERIT) | world STOP, menus PROCESS |
| Audio buses and effects | Godot 3 docs: "Audio buses", `AudioEffectLimiter`, `AudioEffectLowPassFilter`, `AudioStreamPlayer3D` attenuation | bus layout, limiter on Master, muffled pause |
| Loudness measurement | EBU R128 / ITU-R BS.1770 via FFmpeg `ebur128`, `volumedetect`, `astats`, `silencedetect` | measured level per file (`nova-assets audio`), never a quality verdict |
| Game feel | Steve Swink, *Game Feel* (2008); Jonasson & Purho, "Juice it or lose it" (GDC Europe 2012) | restrained, short, readable feedback; feel follows correctness |
| Directional damage | common console shooter practice (indicator around the reticle, edge vignette) | wedges toward the attacker, centre stays clear |
| Sounds | Kenney (CC0): Sci-Fi Sounds, RPG Audio, Interface Sounds | licensed variations recorded in assets.lock.json |

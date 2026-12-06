---
name: nova-gamecraft
description: Use with nova-xbox-game for Godot 3.6 games that need real art and game feel: CC0 assets via nova-assets, a proven gameplay library (glTF helpers, grid navigation, effects), playtest scenarios, and the order of work that gets a playable, verified game.
---

# NOVA gamecraft: from request to a playable Godot 3.6 game

`nova-xbox-game` covers the platform (UWP, controller, TV, engine choice). This skill covers making the game good and
proving it plays. Your prompt also lists matching **gameplay catalog** entries and **lessons** NOVA learned; follow them.

## Order of work

1. **Plan the slice** in `.nova/plan.md`: the core loop (what the player does every 10 seconds), the systems it needs,
   the assets each system needs, and the playtest expectations that prove it. Keep scope to what you can verify.
2. **Assets first, CC0 first.** `nova-assets search robot enemy animated`, `nova-assets show ID`,
   `nova-assets fetch ID`, `nova-assets list ID --glob '*mech*'`, then
   `nova-assets import ID FILE… --to game/assets/<folder> [--as new-name.glb]`. Import only the files you use; the
   tool copies glTF buffers/textures, writes `assets.lock.json` and the CREDITS.md block, and prints Godot hints
   (animation clips, metallic materials). After resizing or editing an imported file:
   `nova-assets note PATH --modified "resized to 1024 px"`. Finish with `nova-assets check` (NOVA runs it too and a
   failure blocks delivery). Online, CC0: `nova-assets search crate --online` (Poly Haven models, ambientCG materials).
   Never download assets from other sites or copy them from another game.
3. **Copy the library** you need from `/usr/local/share/nova/skills/nova-gamecraft/lib/` into `game/scripts/lib/`
   (it is plain Godot 3 GDScript, no NOVA dependency):
   - `assets.gd` — `instance(path)`, `tame_materials(node)` (Godot 3 draws metallic glTF black without probes),
     `find_animation_player`, `clip(ap, "Run")` (suffix match for `Armature|Run`), `loop_clips`, `shadows`,
     `multimesh(parent, path, transforms)` (one draw call per kit piece).
   - `grid_nav.gd` — `build(half_extent: Vector2, boxes, radius)` with boxes as `{"pos": Vector3 centre, "size": Vector3}`, `path(from, to)`, `is_open(p)`: AStar2D navigation for maps
     built at runtime (navmesh baking does not work in exported Godot 3 games).
   - `fx.gd` — `sparks`, `explosion`, `scorch`, `tracer`, `make_flash`, `one_shot(stream)` (turns Ogg loop off),
     `sound3d`. All self-freeing.
4. **Write Godot 3.6 code, not Godot 4.** Before using an engine class or method you are not certain about, look it up:
   `nova-xbox api show KinematicBody.move_and_slide`, `nova-xbox api find ragdoll`. `nova-xbox api check` lists Godot 4
   names (Node3D, CharacterBody3D, @export, await, instantiate, randf_range …) with the Godot 3.6 replacement;
   `nova-xbox test` runs it before anything else.
5. **Build the systems** from the catalog entries in your prompt (controller, weapons, enemies, feedback, menus).
   Gameplay colliders stay simple boxes/capsules; art is drawn separately.
6. **Make it observable**: player in group `player`, enemies in `enemies`, each with `nova_state()` returning a
   Dictionary (position, yaw, health, ammo, fov, ads, shots, state, clip …); a node in group `nova_probe` with
   `nova_probe_name` (e.g. "match") for menu/running/paused.
7. **Write playtest scenarios** in `playtest/*.json` and list them in `nova-xbox.json` (`"godot": {"playtest":
   ["playtest/*.json"]}`). Start from `templates/playtest-shooter.json` (menu → A → move → look → LT → RT while LT
   is held → weapon switch → pause/resume). Steps: `wait`, `button` (a, b, x, y, lb, rb, menu, view, up/down/left/right for the D-pad), `stick`
   (left/right, x, y, frames), `trigger` (lt/rt, frames, block), `shot` (screenshot), `snap` (remember state),
   `expect` (path such as `player.ads`, op: true/false/eq/gt/ge/lt/moved/changed/increased/decreased, value/from/min), `scene` (scene facts).
8. **Verify in this order, fixing as you go**: `nova-xbox test` (headless logic) → `nova-xbox playtest` (the real game
   under a virtual display; look at the frames it writes) → `nova-xbox build`. All three must pass.

## Quality bar NOVA checks

- Functional playability (mandatory): every playtest expectation holds, no blank frame, no script error.
- Visual completeness (advisory): imported meshes, textured materials, rigs, animations and lights in the scene;
  a scene of only engine primitives is reported as a greybox.
- Asset licences (mandatory once you import): `nova-assets check` passes.
- Platform states are separate: a playtest is Linux software rendering and a package is structure only. Never claim
  the game works on the Xbox; the owner confirms that on the console.

## Characters, vehicles and environments (asset integration)

- Physics bodies are not the character. A humanoid is a rigged, skinned mesh (CC0 first: `nova-assets search humanoid
  rigged`; Quaternius and Kenney packs) whose skeleton follows the gameplay: AnimationPlayer clips while controlled,
  PhysicalBone nodes on the imported Skeleton (`physical_bones_start_simulation()`) or bone poses copied from the ragdoll
  bodies every physics frame when it goes limp. Never ship capsule/box limbs as the final character.
  Verified on CHAOS: `nova-assets import quaternius-animated-human "Animated Human.dae" --to game/assets/characters
  --as human.dae` (CC0, Mixamo bone names); at bind, store each bone's rotation in its body's frame and the pelvis
  offset, then every frame set `Skeleton.set_bone_global_pose_override(i, pose, 1.0, true)` with the rotation from
  the body and the position from the parent bone (the mesh never stretches). Test it: bone joints within ~0.2 m of
  the body joints standing and through a hard hit, and every physics joint holding (anchor gap < 0.2 m).
- Godot 3 joints: set the Joint's global transform *before* `set_node_a`/`set_node_b`; the anchors are computed then
  (lesson `joint-placed-before-bodies`).
- Vehicles: a VehicleBody with VehicleWheel nodes for physics; the imported car mesh (and wheel meshes parented to the
  wheels) for looks. Environments: one coherent kit (same pack, scale and palette), textured ground (ambientCG/Poly Haven
  CC0 materials), a WorldEnvironment with sky, fog and one shadowed DirectionalLight.
- Check every licence before importing (`nova-assets import` records it). Godot demo projects (MIT) and the TPS demo
  are references for technique; copy their code only with the MIT notice and never their trademarks.

## Visual quality tiers (report the one you reached, honestly)

1. **Greybox**: engine primitives, flat colours. Fine for a mechanics test, never called finished.
2. **Technical prototype**: some imported meshes, primitives for important actors (for example a box-limb ragdoll).
3. **Vertical slice**: imported, textured, animated main character and actors; coherent environment kit; lighting,
   shadows, effects and audio; HUD readable on a TV.
4. **Product quality**: the vertical slice everywhere, with consistent art direction, no placeholder left, stable
   frame time and no recurring runtime errors.

## Game feel checklist (shooters and action games)

Hit marker and hit sound on every hit; damage direction indicator; recoil that recovers; viewmodel sway and bob;
muzzle flash with a light; impact sparks and decals; enemies flinch, die with an animation and respawn; enemies have
reaction time and spread so the first seconds are survivable; spawn protection; footsteps; a pause menu that works with
the controller; settings that can be lowered as well as raised.

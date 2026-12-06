# Godot 3.6 API knowledge for agents (PROJECT GAMECRAFT, 2026-12-06)

Agents trained mostly on newer code write Godot 4 into Godot 3.6 games: `Node3D`, `@export`, `await`, `instantiate()`,
`randf_range()` and similar. This knowledge stops that before any code runs. It is deterministic, has no model call,
and comes from the pinned engine itself.

## Pieces

- **The index** is `agent/xbox/engines/godot3/api/godot-3.6-api.json.gz` (about 120 KB). It is the ClassDB of the
  pinned Godot 3.6-stable: 712 classes with their methods and signatures, property accessors, properties, signals and
  constants. `nova-xbox api index` regenerates it from `godot --doctool`, and the bytes are the same for the same
  engine. In CI, `nova-xbox api index --verify` checks that the committed file still matches the engine.
- **The checker** is `godot_api.check`, run with `nova-xbox api check [DIR]`. It reads GDScript without running it and
  reports problems as `file:line: found → use <Godot 3.6 way>`:
  - Godot 4 classes, with a table of about 100 names. A test checks that none of these names exists in 3.6 and that
    each replacement does.
  - Godot 4 annotations and keywords: `@export`, `@onready`, `@tool`, `await`, `super`, `connect(callable)`.
  - `Variant` used as a type.
  - `move_and_slide()` called with no arguments.
  - Godot 4 global functions and renamed methods.
  - Unknown classes. These are warnings, and project classes and preloaded constants are left alone.
  - Methods called on engine singletons that do not exist, for example `Input` or `AudioServer`.
  - Bare calls in a script that extends an engine class, when the function is in neither the script nor the engine.
    These are warnings.
- **`nova-xbox test`** runs the check before it imports anything. Errors stop the test at stage `api`, with the
  replacements in the log. Because NOVA's trusted verification runs the tests, Godot 4 code cannot pass delivery.
- **Lookups:**
  - `nova-xbox api show KinematicBody.move_and_slide` prints the exact signature;
  - `nova-xbox api show Node3D` prints `not a Godot 3.6 class (use Spatial)`;
  - `nova-xbox api find ragdoll` searches class and member names.
- **Prompt:** every Xbox request gets one line about these commands (`gamecraft.prompt_section`). The
  `nova-gamecraft` skill tells agents to look classes up before writing code.

## Engine parser stage and shadowed engine classes

Some mistakes are valid-looking Godot 3 but still fail Godot 3.6's own parser, for example a `-> Skeleton` function
returning a `Node` variable. A headless test run then hangs on the parse error until its 600 s timeout: CHAOS did
exactly that. Two guards now stop this early:

- **Parse stage.** After the import and before the headless tests, `nova-xbox test` loads every script through the
  engine's parser in one process (`engines/godot3/api/nova_parse.gd`, about a second). Bad scripts stop the run at stage
  `parse` and are named in `bad`, with the engine's `SCRIPT ERROR` lines in the log.
- **Shadow rule.** The static check reports `const`, `var`, `class` and `class_name` names that equal a Godot 3.6
  engine class, as kind `shadows-engine-class`, with "rename it, e.g. SkinScript". The real case was
  `const Skin = preload("res://scripts/skin.gd")`: Godot 3.6 has a native class `Skin`.

## Verified against the engine

Each Godot 4 snippet in `autopilot/tests/test_godot_api.py` fails to parse with Godot 3.6's own parser
(`godot --check-only`), and the valid Godot 3 snippet parses. CI repeats this check with the real engine.

The engine also corrected one rule. Godot 3.6 added `position`, `global_position` and `rotation` to `Spatial`, so
those names are valid 3.6 code and are not reported.

There were no false alarms on 46 real scripts: CHAOS, NEXUS, the templates and the skill libraries. The test keeps
the shipped templates and skills at zero problems.

## Reproduction: the Bullet "parameter 2 is deprecated" warning

```gdscript
extends SceneTree   # godot --no-window -s this.gd   (Godot 3.6-stable, Bullet)
func _init():
	var a = RigidBody.new(); var b = RigidBody.new()
	root.add_child(a); root.add_child(b)
	var j = Generic6DOFJoint.new(); root.add_child(j)
	j.set_node_a(a.get_path()); j.set_node_b(b.get_path())   # → WARNING: The parameter 2 is deprecated.
	quit()                                                   #   at: set_param (generic_6dof_joint_bullet.cpp:176)
```

No `set_param` call is needed. The node itself sends its default linear limit softness to Bullet, which warns once
per process. A second joint does not print the warning again. Do not rewrite ragdolls to silence it. This is the
lesson `bullet-6dof-deprecation-warning`.

## Lessons (Knowledge)

Lessons live in `autopilot/app/intelligence/gamecraft.json`, with an identical copy in `docs/intelligence/`. They are
seeded into Knowledge and injected into every Xbox prompt, whichever model runs it. Each lesson now has a `scope`:

- `universal`: true for any game or engine;
- `godot3`: specific to Godot 3.6.

The CHAOS-specific facts are kept as the evidence of a lesson, not as separate rules.

New lessons from CHAOS:

| Lesson | Scope | What it says |
| --- | --- | --- |
| `running-is-not-healthy` | universal | Critical lesson. |
| `denied-browser-api-storm` | universal | The cause of the iPhone error storm. |
| `bullet-6dof-deprecation-warning` | godot3 | Verified above. |
| `collision-is-not-the-character` | universal | CHAOS draws its ragdoll limbs as primitive meshes. |
| `export-import-noise` | godot3 | |
| `joint-placed-before-bodies` | godot3 | Placing a joint after assigning its bodies left every anchor at the ragdoll's origin. CHAOS limbs stretched 1.1 m on a hard hit; with the joint placed first the gap was 0.14 m. |

Lessons are inserted into Knowledge once and are not overwritten, so the owner's edits survive. That also means an
updated body reaches an existing server only through the owner's Knowledge page.

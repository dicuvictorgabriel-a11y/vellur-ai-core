---
name: nova-godot4
description: Professional Godot 4 gameplay and rendering, GDScript scenes, asset and animation imports, native exports and playable Web previews. Load only the relevant reference.
---

Keep the requested engine, version and original project resources. Read `project.godot`, the main scene, Input Map and the relevant imported asset or script before editing. Test the riskiest original scene or feature first.

For Web verification reuse `nova-godot4 verify` and `.nova/godot-check/evidence.json`; see exports. It uses the installed
checks, not a new project-specific diagnostic suite. Export reuse is content-bound; a passing startup is not gameplay proof.

- Web and iPhone Safari. Start with Compatibility, WebGL 2 and a single-thread GDScript export. Give the player a first gesture for audio and immersive mode. Run `nova-godot4 preview [project-dir] [Web-preset]` and open `$VELLUR_PREVIEW_URL` immediately. See [exports](references/exports.md).
- Native desktop. Start the scene headless using `nova-godot4`, then play the rendered build. Keep the project's selected renderer and test the requested export. See [exports](references/exports.md).
- For rendering, shaders, environments, GLB/FBX or authored transforms, read [scenes and rendering](references/scenes.md).
- For controllers, rigs, physics, vehicles, UI or navigation, read [gameplay](references/gameplay.md).
- For composition, gameplay lighting and camera feel, use `nova-game-visual`. For signed directions, multitouch, cancellation and device evidence, use `nova-operability`. Exercise Godot input through its canvas and scene, including Control nodes that may consume touch before gameplay.

Use the current repository and native engine APIs first. Pull a focused official demo or approved add-on for the next risk. Measure one comparable before-and-after scene with the same renderer and input sequence.

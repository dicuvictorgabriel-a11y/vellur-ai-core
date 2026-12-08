---
name: nova-unity-game
description: Use when an Xbox game request names Unity (or the repository is a Unity project): write or extend a Unity 6.3 LTS game in C# with `nova-unity` (new worlds from code; existing scenes kept), Input System controller, Game Studio-editable settings, tests NOVA's GitHub Actions run. Unity never runs in your workspace.
---

# Unity games for Xbox with NOVA

Unity 6.3 LTS (6000.3.10f1). **Unity is not installed in your workspace and you cannot run it.** After your run NOVA
pushes your changes to a `nova-ci/...` branch; the project's GitHub Actions workflow compiles the game, runs its Unity
tests, builds the browser version (Live Game) and, on the owner's "Build for Xbox", the UWP package. Compiler errors and
failing tests come back to you in the correction run. So: write code that compiles the first time, and check it.

## Start
- New game: `nova-unity init . --name GameName --template third-person` (in the repository root or a game folder).
  It writes the Unity project, NOVA's kit (`Assets/Nova`, never edit), the WebGL template,
  `.github/workflows/nova-unity.yml` and a **working third-person game to build on** (reuse first): an animated CC0
  Humanoid (Mannequin + 46 clips: idle, walk, jog, sprint, jump, punches, roll, hits, death, sword, pistol),
  `ThirdPersonPlayer`, `HumanoidAnimator` (clips by name, cross-fades), `PlayerCamera` (Cinemachine 3 orbit), CC0
  scenery and `ThirdPersonTests`. Keep player, camera and controls; replace the scenery; add the game's systems and
  tests. Other Humanoid characters play the same clips if imported into a folder named `Humanoid`. Plain
  `nova-unity init` (a rolling ball) is only for tiny prototypes.
- Existing Unity project: `nova-unity adopt PATH`. It adds the kit and workflow only. If the project uses another Unity
  version, `nova-unity check` shows the exact `ProjectVersion.txt` text; upgrading means fixing what check reports.
- Before you finish, and after every larger change: `nova-unity check .` must print `ok: True`. Read every warning.

## Rules that keep the build green
1. **C# only.** No GDScript, no Godot API (`extends`, `func`, `get_node`, `queue_free`).
2. **New worlds from code; existing scenes stay.** In a new game build the world from code
   (`[RuntimeInitializeOnLoadMethod(RuntimeInitializeLoadType.AfterSceneLoad)]`, see `Assets/Game/GameBoot.cs`). In an
   adopted or imported project keep its scenes, prefabs and materials and change them from C# at runtime or through
   Game Studio's saved state. Never hand-write `.unity`, `.prefab`, `.mat`, `.asset` or `.meta` files: they need ids
   you cannot generate reliably. Models: `.fbx` (Unity's own importer) or `.glb` with `com.unity.cloud.gltfast` under
   `Assets/Resources/...`, loaded with `Resources.Load<GameObject>("Models/Name")` (no extension).
3. **Assemblies.** Game code lives in `Assets/Game` (`Game.asmdef`). Every `using` of a package namespace needs the
   package (`nova-unity packages add . NAME`) **and** its assembly in the asmdef `references`
   (`UnityEngine.InputSystem` → `Unity.InputSystem`, `Unity.Cinemachine` → `Unity.Cinemachine`, `Nova` → `Nova.Runtime`).
   `check` reports each missing one.
4. **Unity 6 API:** `Rigidbody.linearVelocity`, `linearDamping`, `angularDamping`;
   `Object.FindFirstObjectByType/FindAnyObjectByType/FindObjectsByType(FindObjectsSortMode.None)`. `nova-unity rules`
   lists all rules.
5. **Editor code** (`using UnityEditor`) only in an `Editor` folder or an editor-only asmdef; otherwise the player build
   fails.
6. **Controller:** `UnityEngine.InputSystem.Gamepad.current` (sticks, triggers `leftTrigger.ReadValue()`, buttons
   `buttonSouth` = A, `startButton` = Menu); keyboard as a fallback. The same code reads the Xbox pad on the console and
   Live Game's virtual pad in the browser.
7. **Shaders from code:** `Shader.Find("Standard")`, `"Unlit/Color"`, `"Unlit/Texture"`, `"Sprites/Default"`,
   `"Particles/Standard Unlit"` are kept in builds by NovaBuild; any other name goes in nova-xbox.json
   `"unity": {"always_include_shaders": [...]}`.
8. **Browser build limits:** no threads, no `System.IO.File`; `StreamingAssets` (e.g. Addressables) is served, read it
   with `UnityWebRequest`; save with `PlayerPrefs` or `Application.persistentDataPath`.
9. **State for NOVA:** add `NovaProbe` to the player and key objects; implement `INovaState.NovaState(NovaJson j)` to add
   fields (`j.Int("health", hp)`). Live Game and NOVA's runtime check read them; NaN is flagged.

10. **Never edit `.github/workflows/nova-unity.yml`** (nor NOVA's kit). It is generated from NOVA's pins and `check`
   rejects any change; `nova-unity adopt .` rewrites it. If the CI fails for an infrastructure reason (Docker, image,
   licence, runner, disk), do not work around it in the workflow: quote the error line NOVA gave you and finish with
   `STATUS: BLOCKED`. Only compiler errors and failing tests in your code are yours to fix. Unity never runs in your workspace: that alone is no reason for `STATUS: PARTIAL`.

11. **Game Studio (docs/GAME-STUDIO.md).** The owner edits scenes without AI; your job is to make that possible:
   mark tuning fields with `[Nova.NovaTunable("gameplay", 0, 100)]` (category, min, max) or list them in
   `Assets/Resources/nova-studio-defs.json` `members`; give objects created from code a stable `NovaId` (`go.AddComponent<NovaId>().id = "boat-1"`).
   Never edit `Assets/Resources/nova-studio.json` (the owner's saved edits; NOVA refuses the change set) nor files in a
   category the request says is protected. Placeable assets are added by the owner from the Asset Library.

## Tests (game-ci runs them before any build)
- EditMode tests (`Assets/Tests/EditMode`, editor-only asmdef with `UNITY_INCLUDE_TESTS`) for pure logic.
- PlayMode tests (`Assets/Tests/PlayMode`) that build the world, drive the player from code (e.g. `Drive(Vector2)`)
  for some `WaitForFixedUpdate` frames and assert real effects (moved, no NaN, did not fall through the ground).
- Test assemblies reference `Game`, `UnityEngine.TestRunner` (+ `UnityEditor.TestRunner` for EditMode) and
  `nunit.framework.dll` in `precompiledReferences` with `overrideReferences: true`.

## Presentation standard: never a greybox (mandatory for new games)
NOVA rejects a new Unity game built from `GameObject.CreatePrimitive` shapes (check `unity_presentation`: at least 3
imported models, one of them a character, all imported with `nova-assets` so `assets.lock.json` records licences).
Reuse first, from the first commit (the third-person template already passes it: start there):
- `nova-assets search WORDS --kind model` → `nova-assets fetch ID` → `nova-assets import ID MEMBER… --to
  Assets/Resources/Models/<Group> --project .`. Characters: `quaternius-animated-human` (FBX with animations),
  `quaternius-animated-robot`, `quaternius-animated-mechs`; props: `kenney-pirate-kit` (crates, barrels),
  `kenney-nature-kit`, `quaternius-stylized-nature-megakit`; sci-fi: `quaternius-scifi-megakit`,
  `quaternius-modular-scifi-2021`; textures and skies: `--online` (Poly Haven, ambientCG, CC0). `.glb` needs
  `com.unity.cloud.gltfast`; `.fbx` imports natively.
- Load with `Resources.Load<GameObject>("Models/<Group>/<Name>")` and `Instantiate`; put colliders on the model
  (capsule/box colliders sized to its bounds). Primitives only for invisible colliders, triggers and blockout.
- Put model files under a folder named for what they are (`Models/Characters/...`) so NOVA recognises characters.
- If no pack fits, say so in the report and use the closest CC0 model; never ship the player as a capsule.

## Play-test in the owner's Editor (when Autonomous mode is on)
- Load `nova-unity-playtest`: PlayMode tests driven by `NovaBot` (virtual Xbox controller), `NovaPlaytest.Capture`
  and `NovaMetrics`, targets in `nova-game.json`, run with `nova-director playtest` (compile errors, failures,
  Console errors, targets and captures come back in minutes instead of a CI round trip). Iterate until targets hold.
- Feel values (speeds, forces, hit-stop, drive strengths) are `[Nova.NovaTunable]` fields so the owner tunes them.
- Topic skills, loaded when the request is about them: `nova-unity-ragdoll` (physics characters),
  `nova-unity-combat` (melee/weapons/impacts), `nova-unity-sandbox` (grab, fracture, NPCs, spawn, slow motion),
  `nova-unity-look` (light, materials, camera, audio). Big games: one system at a time, each with its playtest.

## Report honestly
You cannot compile here: say "nova-unity check ok; compile and tests run in GitHub Actions" (or quote the playtest job) — never "builds" or "runs on
Xbox". NOVA's verification decides; the console is confirmed only by the owner.

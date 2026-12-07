---
name: nova-unity-look
description: Use when a Unity game must look and sound premium on a TV: lighting, shadows, materials, post-processing (URP Volumes from code), camera framing, readable silhouettes, particles and an audio mix, checked with NOVA's captures and image metrics instead of opinions.
---

# A premium look in Unity 6

Premium = **consistent art direction + good light + a camera that frames the action + clean audio**, not more effects.
Write the direction in DESIGN.md first (palette, mood, references, what must stay readable) and follow it.

## Render pipeline
- The NOVA starter uses the built-in pipeline. URP (catalog 17.3.0) needs a pipeline asset the project already has:
  never hand-write `.asset` files. A game that needs URP starts from a project the owner created with Unity's
  "Universal 3D" template and NOVA adopted (`nova-unity adopt`), or stays built-in. Say which one you used.
- **URP, from code:** a global Volume with a runtime profile:
  ```csharp
  var v = new GameObject("PostFX").AddComponent<UnityEngine.Rendering.Volume>(); v.isGlobal = true;
  var p = ScriptableObject.CreateInstance<UnityEngine.Rendering.VolumeProfile>(); v.profile = p;
  p.Add<UnityEngine.Rendering.Universal.Tonemapping>(true).mode.Override(TonemappingMode.ACES);
  p.Add<Bloom>(true).intensity.Override(0.6f);  // + ColorAdjustments, Vignette (≤ 0.25), DepthOfField only in menus
  ```
  (asmdef references `Unity.RenderPipelines.Universal.Runtime`, `Unity.RenderPipelines.Core.Runtime`), and the camera
  needs `GetUniversalAdditionalCameraData().renderPostProcessing = true`.
- **Built-in:** no post stack in the catalog; get the look from light, materials and fog.

## Light
- One key directional light with soft shadows (`LightShadows.Soft`, sensible `shadowDistance` 40–80 m), warm key /
  cool ambient (`RenderSettings.ambientMode = Trilight` or a skybox ambient), subtle fog matching the horizon.
- Reflection probe for the play area (`ReflectionProbe` from code, `RenderProbe()` after the level exists).
- Avoid flat grey: every surface has a value contrast with its neighbour; the player and enemies are the most
  contrasted things on screen (rim light or a colour accent).

## Materials and assets
- First the models: NOVA's presentation standard (see `nova-unity-game`) rejects a greybox of primitives.
- PBR values from real materials (metallic 0 or 1, roughness varied), texture sets from the same source/style;
  CC0 sources (Kenney, Quaternius, Poly Haven) with licences recorded by `nova-assets`.
- One `MaterialPropertyBlock` for per-object tints/flashes; never create materials per frame.
- Missing shader = magenta: `shot.*.magenta` must stay ≈ 0; list shaders you `Shader.Find` in nova-xbox.json
  `unity.always_include_shaders` or builds strip them.

## Camera
- Third-person: Cinemachine 3 orbital follow with collision (deoccluder), damping 0.2–0.5, a slight look-ahead,
  FOV 55–65; shoulder offset for aiming. Fights: frame both fighters; never clip into walls.
- Captures from playtests should show the subject in the middle third, not cut off, horizon level.

## Effects and feedback
- Particles short and bright on impacts, dust on landings, no permanent screen clutter; a hit pause and a small shake
  beat a large explosion (see nova-unity-combat).

## Audio
- Mixer groups (Music, SFX, UI, Ambience) with headroom (master peaks below -1 dBFS), ducking music under big hits,
  3D sounds with sensible min/max distance, variations for repeated sounds.

## Check with evidence
- Playtest captures of the key views (menu, gameplay wide, close action, low light) with targets such as
  `shot.*.contrast` ≥ 0.12, `shot.*.black` ≤ 0.6, `shot.*.mean` 0.15–0.75, `shot.*.magenta` ≤ 0.001.
- If your model can see images, compare the captures with DESIGN.md and write what differs (advisory). The owner
  judges the final look on the TV.
- `frame_ms.p95` must still meet the target with all effects on; turn effects down before lowering the target.

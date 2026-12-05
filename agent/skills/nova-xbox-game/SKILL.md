---
name: nova-xbox-game
description: Use for native Xbox game requests: build a real UWP game with `nova-xbox`, choosing Godot 3.6 (models, textures, audio, physics) or the lightweight NOVA kit (primitives), keep gameplay testable headless, design for a TV and a controller. Never a browser game.
---

# NOVA Xbox game development

The game runs **natively** on the owner's Xbox Series X in Developer Mode, as a UWP package NOVA compiles on Linux,
signs and installs over the console's Device Portal. A browser game, a WebView, streaming or a PC-only build is not an
acceptable result, whatever is easier.

## Choose the engine first (NOVA's Game Engine Registry is in your prompt)

| Need | Engine | Template |
|---|---|---|
| imported 3D models, textures, materials, audio, physics, vehicles, terrain, animation, mesh deformation | `godot3` (Godot 3.6, MIT) | `proving-ground` |
| simple geometry (boxes, spheres), lights, HUD, quick prototypes | `kit` (default) | `first-contact` |

Do not write your own engine, renderer or audio mixer, and do not fake a capability the chosen engine lacks.

## Godot 3.6 games (`"engine": "godot3"`)

```
nova-xbox.json      name, identity, version, display_name, colours, "engine": "godot3",
                    "godot": {"project": "game", "native": {"library": "nova_native", "sources": ["native/*.c"],
                              "dir": "native"}, "tests": "res://tests/run_tests.gd"}
game/project.godot  a Godot **3** project (GDScript 3 syntax: Spatial, KinematicBody, yield, export var, PoolVector3Array)
game/assets/...     models (.glb/.gltf preferred), textures (.png), sounds (.ogg/.wav) — Godot imports them
game/tests/run_tests.gd   headless tests: extends SceneTree, prints "N/M checks passed", quit(0 or 1)
native/*.c          optional GDNative C library (headers: /usr/local/share/nova/xbox/engines/godot3/native/include)
```

Start with `nova-xbox init <dir> --template proving-ground --name "My Game"` and read the template first: it shows
an imported textured truck on VehicleBody physics, terrain, lights and shadows, 3D audio, controller input built in
code (scripts/controls.gd), vibration, crash deformation (native C + GDScript fallback), save data, a pause menu and
the diagnostics overlay. Godot runs headless in tests: no rendering, so test logic, assets, physics and state, not
pixels. Rules that come from the console:
- Controller via the `__UWP_GAMEPAD__` mapping: triggers are JOY_ANALOG_L2/R2 (0..1), A/B/X/Y = JOY_XBOX_*,
  Menu = JOY_START, View = JOY_SELECT. Never rely on an autoload singleton from code the tests load with
  `--script` (autoloads are not created there); preload scripts instead.
- Native code: only for hot loops (a solver, mesh processing). Probe the library with `GDNative.initialize()` before
  `NativeScript.new()` and keep a GDScript fallback; show which one runs in the diagnostics overlay.
- **Menus need focus, or the controller does nothing.** Godot's buttons follow the D-pad/A/B (`ui_*` actions) only
  when one of them has keyboard focus, and nothing has focus by default. Every menu or screen calls `grab_focus()` on
  its first button when it opens (and again when it is shown after another screen); set `focus_neighbour_*` where the
  layout is not a single column; give the focused button a clearly visible style (a `focus` StyleBox) because the
  default focus outline is hard to see on a TV. Never build a menu that only works with a mouse or touch. Seen on the
  owner's Xbox (2026-12-05): a main menu without focus rendered fine and ignored every button.
- Test menus with the controller, as the console delivers it: send `InputEventJoypadButton` (pressed, then released)
  with `Input.parse_input_event(e)` followed by `Input.flush_buffered_events()` (headless Godot buffers input
  otherwise), wait two frames after a menu opens before the first press (its container lays the buttons out first),
  then assert `has_focus()` moved and that A on "Play" starts the game. PROVING GROUND's tests show the pattern.
- Save data goes to `user://` (the package's LocalState). Keep resolution-independent UI (stretch mode 2d).
- The package depends on Microsoft.VCLibs.140.00 and starts with application id `App`; NOVA handles both.

## Kit games (`"engine": "kit"`, the default)

```
nova-xbox.json      name, identity, version (x.y.z; NOVA adds the build number), display_name, colours, sources, tests
src/*.cpp           the game: one class implementing nova::Game, plus `nova::Game* nova::create_game()`
tests/*.cpp         headless gameplay tests using nova/sim.h (compiled with the host compiler)
Assets/*.png        optional tiles (StoreLogo 50, Square44x44, Square150x150, Wide310x150, SplashScreen 620×300)
```

Start a new game with `nova-xbox init <dir> --name "My Game"` (copies the FIRST CONTACT template), then change it.
Read the kit API before writing code: `/usr/local/share/nova/xbox/kit/include/nova/kit.h` and `sim.h`; the template
`/usr/local/share/nova/xbox/games/first-contact/` is a complete, tested example (movement, look, collision, an
interactive object, pause menu, HUD, vibration).

The kit is a thin layer over the OS (CoreApplication window, Direct3D 11, Windows.Gaming.Input). Each frame the game
fills a `nova::Frame`: camera, lit primitives (boxes, spheres; metallic, emissive, grid materials), up to 4 point
lights, sky/sun/fog, 2D rects and text in a 1920×1080 virtual space, rumble, quit. If the request needs meshes,
textures or audio, use `godot3` instead.

## Commands (all print JSON with `--json`)

- `nova-xbox test <dir>` — run the headless tests (kit: host clang; godot3: Godot headless). After every change.
- `nova-xbox build <dir>` — kit: compile, link; godot3: native library + Godot UWP export. Then PE audit
  (AppContainer, allowed imports) and package (unsigned). Leave `--out` at its default (`.nova/`): built packages
  (`.msix`, `.appx`, `.pck`) never go into the project's files, because NOVA builds and keeps the verified package itself.
- `nova-xbox doctor --project <dir>` — toolchain status for this project's engine; `nova-xbox engines` — versions.

Both must pass before you report done. Fix errors yourself; the kit, the engine and the templates' tooling are not
yours to change.

## Game design rules for a TV and a controller

- **Controller only.** Every action is reachable with the gamepad; no mouse, keyboard or touch assumptions.
  Standard mapping: left stick move, right stick look/aim, A confirm/interact, B back/cancel, Menu pause,
  View secondary/diagnostics, D-pad menu navigation. Menus open with an item already selected, wrap and always
  show a visible selection.
- **Pause menu** on Menu with at least Resume and Quit (Quit sets `frame.quit`); the world freezes while paused.
- **Readable from a sofa.** Keep text and HUD inside the title-safe area (5% inset: x 96..1824, y 54..1026);
  text scale ≥ 2 (16 px glyphs) for secondary info, ≥ 3 for prompts; high contrast on a darker panel.
- **Controller disconnected** must be shown on screen; never crash or act on stale input.
- **Feedback.** Interactions give visual change plus short rumble (respect a Vibration on/off option).
- **Performance.** Target 60 fps: keep per-frame primitives in the low hundreds, no allocation-heavy work in
  `update`, show FPS / frame time (the kit's Stats) in a diagnostics view.
- **Deterministic logic.** Gameplay depends only on Input and dt, so tests can drive it with nova::Sim.

## Tests that mean something

Drive the real game with scripted input and assert on the produced Frame: movement changes position, walls block,
interactions change state and show text, pause freezes the world, menu items work, quit sets `frame.quit`, the
disconnected-controller message appears. Do not test that "a frame exists".

## What you may claim

A passing build proves the code compiles and the package is well-formed. It does **not** prove the game runs on the
console. Never write "works on Xbox", "tested on hardware" or similar. NOVA signs the package, the owner's relay
installs and launches it, and only the owner confirms that it plays correctly on the TV.

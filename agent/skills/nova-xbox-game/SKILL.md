---
name: nova-xbox-game
description: Use for native Xbox game requests: build a real UWP game (Direct3D 11, controller, vibration) with the NOVA Xbox kit and `nova-xbox`, keep gameplay testable headless, design for a TV and a controller. Never a browser game.
---

# NOVA Xbox game development

The game runs **natively** on the owner's Xbox Series X in Developer Mode, as a UWP package NOVA compiles on Linux,
signs and installs over the console's Device Portal. A browser game, a WebView, streaming or a PC-only build is not an
acceptable result, whatever is easier.

## The project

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
lights, sky/sun/fog, 2D rects and text in a 1920×1080 virtual space, rumble, quit. Do not write your own engine, window
code, swap chain or shader pipeline; extend the game within this API. If the request needs something the kit cannot
express (textures, meshes from files, audio), say so in the report as a limitation instead of faking it.

## Commands (all print JSON with `--json`)

- `nova-xbox test <dir>` — compile and run the headless tests. Run after every gameplay change.
- `nova-xbox build <dir>` — native x64 UWP compile, link, PE audit (AppContainer, allowed imports), package (unsigned).
- `nova-xbox doctor` — toolchain status.

Both must pass before you report done. Fix compiler errors yourself; the kit code is not yours to change.

## Game design rules for a TV and a controller

- **Controller only.** Every action is reachable with the gamepad; no mouse, keyboard or touch assumptions.
  Standard mapping: left stick move, right stick look/aim, A confirm/interact, B back/cancel, Menu pause,
  View secondary/diagnostics, D-pad menu navigation. Menus wrap and always show a visible selection.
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

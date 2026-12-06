# NOVA Project Console, Phase II: native 3D engine for Xbox

PROJECT IMPACT 001 showed that NOVA's lightweight kit (`agent/xbox/kit`) can compile and package native UWP games but
cannot load meshes, textures or audio. Phase II fixes that at the platform level: NOVA now builds full 3D Xbox games
with **Godot Engine 3.6 (MIT)**, from Linux, with the same signing, relay deployment and delivery states as before. The
lightweight kit stays as a separate engine for small games.

> **2026-12-06:** a third engine, **Unity 6.3 LTS** (`unity6`), builds through the game repository's GitHub Actions
> (proprietary licence, accepted by the owner only). See [UNITY.md](UNITY.md). No Unity build has run yet.

Status words in this document follow the registry: *build-verified* = proven by NOVA's automated build or headless
tests on Linux; *hardware-verified* = a launched build confirmed by the owner on the Xbox. **Nothing in Phase II is
hardware-verified yet.** A package, a signature or a Linux render never proves that the game runs on the console.

## 1. Decision (by evidence)

| Candidate | Licence | Checked | Verdict |
| --- | --- | --- | --- |
| **Godot 3.6-stable** | MIT | The official `Godot_v3.6-stable_export_templates.tpz` (SHA-512 matches Godot's `SHA512-SUMS.txt`) contains `templates/uwp_x64_release.zip` and `uwp_x64_debug.zip`, MSVC-built UWP executables with ANGLE. The Linux headless editor exports a UWP package with them; NOVA's openappx signs it. | **Used** (engine `godot3`) |
| Godot 3.6.1 and later 3.x | MIT | Their export template archives no longer include UWP. | not usable |
| Godot 4.x | MIT | No UWP export platform (removed in 4.0). Microsoft's XBOX-Godot-Sample targets the GDK on PC. | not usable |
| rbfx (rebelfork) | MIT | UWP is not among its supported platforms. | not usable without a port |
| Axmol | MIT | Has UWP support, but only through Visual Studio 2022 UWP tools on Windows; mostly 2D, basic 3D. | not adopted |
| DirectXTK / DirectXMesh / DirectXTex | MIT | Libraries (sprites, models, textures, audio helpers), not an engine: no scenes, physics or editor pipeline. | not adopted now; candidates if the kit ever loads meshes/textures itself |
| OGRE 1.x | MIT | Its CMake keeps a `WINDOWS_STORE` Direct3D 11 render system, but it builds with MSVC only. | only with a Windows build worker (see §8) |
| NOVA kit | own | Primitives, 4 point lights, D3D11, controller, rumble; no meshes, textures, audio. | **kept** (engine `kit`) |

Why Godot 3.6: it is the only mature, open-source engine found that produces Xbox Developer Mode UWP packages from
Linux with official binaries, covers every required capability, and needs no Microsoft SDK licence acceptance (the
templates are Godot's MIT binaries; the VC++ runtime they use is the `Microsoft.VCLibs.140.00` framework already
published for UWP apps). No engine was written.

## 2. Pipeline

```
nova-xbox.json ("engine": "godot3")       game/ (Godot 3 project)      native/*.c (optional GDNative)
        │                                        │                               │
        ▼                                        ▼                               ▼
 load_project ── validates godot.project / native / tests ── clean copy (never the agent's .import, .so, .dll)
        │
        ├─ test:  host .so → `godot --export-pack UWP` (imports every asset, exits) → `godot --script res://tests/…`
        │         prints "N/M checks passed"                                                     (≈ 18 s)
        └─ build: UWP .dll (llvm-mingw x86_64-w64-mingw32uwp, AppContainer, static) → PE audit
                  → generated export_presets.cfg (identity, publisher, version, tests excluded)
                  → `godot --export UWP` with the pinned template → unpack into NOVA's layout, NOVA logos
                  → manifest check (identity, publisher, version, Application Id "App", godot.uwp.exe)
                  → PE audit of every .exe/.dll (package-local DLLs + VCLibs only when declared)
                  → openappx validate / pack / inspect → build.json                               (≈ 8 s)
```

NOVA's controller then signs the package exactly like kit packages; the relay installs it and launches application
id `App` (taken from `build.json`). Files:

- `agent/xbox/engines/godot3/engine.json` — pinned versions: editor zip SHA-512, UWP template SHA-256 values.
- `agent/xbox/engines/godot3/fetch.py` — installer used by `agent/Dockerfile` (`AGENT_GODOT=1`) and CI: downloads the
  58 MB headless editor and reads only the two 15 MB UWP templates out of the 607 MB template archive with HTTP range
  requests; any hash mismatch installs nothing. Installed in `/opt/godot` (~90 MB disk, no memory until a build).
- `agent/xbox/engines/godot3/native/include/` — godot-headers `godot-3.5-stable` (MIT), vendored unchanged.
- `agent/nova-xbox` — `engine` dispatch, `doctor --project`, `engines`, the Godot test/build path. The kit path is
  unchanged.
- `agent/runner.py` — `doctor --project` so a Godot project without Godot installed is *unavailable*, not *failed*.

## 3. Native code (GDNative)

Performance-critical C/C++ (a soft-body solver, mesh processing) runs as a GDNative library: the same source builds as
a Linux `.so` for the headless tests and as an Xbox UWP `.dll` with llvm-mingw; Godot's UWP export packages it under
`game/` and loads it with `LoadPackagedLibrary`. PROVING GROUND's `nova_native.c` implements `deform`, `relax`,
`normals` and `damage`; its tests compare every function with the GDScript reference implementation. The game probes
the library with `GDNative.initialize()` before `NativeScript.new()` and falls back to GDScript with a visible reason
(a failed `NativeScript.new()` raises a script error that would otherwise abort the caller silently — found and fixed
during this work).

## 4. Game Engine Registry

- Data: `autopilot/app/intelligence/engines.json` (identical copy `docs/intelligence/engines.json`): engines, versions,
  licences, packaging facts, risks, per-capability evidence level, and the evaluated-but-rejected engines.
- Live evidence: `autopilot/app/engines.py` reads NOVA's Xbox builds: builds, packaged, launched and owner-confirmed
  per engine, plus the toolchain versions they used. Provided capabilities become *hardware_verified* only after the
  owner confirms a launched build of that engine; engine features never exercised stay as they are.
- Xbox requests: the workflow guidance names both engines and the agent's first prompt gets the registry summary with
  the live evidence (`AgentManager._workflow_prompt`). The `nova-xbox-game` skill explains both project layouts.
- API `GET /autopilot/api/xbox/engines` (signed-in owner) and a **Game engines** section on Settings → Xbox console.

## 5. PROVING GROUND (the engine demonstration, `agent/xbox/games/proving-ground`)

| Requirement | How | Evidence |
| --- | --- | --- |
| Imported textured vehicle | Kenney's `vehicle-truck-red.glb` + colour map (CC0), Godot glTF importer | tests: body + 4 wheels, ≥ 500 vertices, albedo texture |
| Textured 3D environment | procedural terrain (vertex colours + tiled noise texture), Kenney track, forest, tents | tests: terrain built, flat proving ground, hills |
| Real-time lighting | sun with 4-split shadows, light poles, headlights, sky, fog, glow | Linux desktop render (below) |
| Audio, spatial audio | engine (pitch by speed), skid, impact, ambient source; AudioStreamPlayer3D | test: looping 3D engine sound |
| Controller movement and camera | triggers drive/brake, stick steers, right stick orbits, RB camera views | tests: throttle accelerates, steering turns right |
| Physics, collision | Bullet VehicleBody, trimesh colliders, loose barrels | tests: rests on the ground, upright, wall impact |
| Runtime mesh deformation, dynamic vertex buffers | crash dents at the impact point, repair relaxes frame by frame, normals recomputed | tests: dent, repair, native = GDScript |
| Vibration | impact strength → rumble | engine API (not testable headless) |
| Save data | `user://` JSON (sessions, best speed, impacts, distance) | tests: write + read back |
| Runtime diagnostics, FPS | overlay: FPS (+5 s minimum), frame/physics ms, draw calls, renderer, adapter, native status, controller, audio, save; `user://diagnostics.json` every 5 s | tests: keys present, file written |
| Pause menu | Menu: resume, reset, repair, diagnostics, save | test: pauses and resumes |

Results in the development container: `nova-xbox test` **42/42 checks passed** (Godot 3.6 headless, native library
loaded); `nova-xbox build` **packaged** `ProvingGround_1.0.0.2_x64.msix` (16.1 MB, 8.5 s): native DLL audit passed
(x64, AppContainer, NX, ASLR, only `api-ms-win-*` imports); `godot.uwp.exe`, `libEGL.dll`, `libGLESv2.dll` and
`nova_native.dll` audits passed; openappx validate/pack/inspect passed; signed with an openappx test certificate and
the signature digests verified. CI repeats the tests and the export (`autopilot/tests/test_xbox_engines.py`).

Linux desktop renders of the same exported project (Godot X11, Mesa llvmpipe software rendering: the FPS shown is the
software renderer's, meaningless for the console):

![Chase camera on the track](xbox-engine/proving-ground-linux-chase.jpg)
![After an impact: damage 23 %, native deformation](xbox-engine/proving-ground-linux-impact.jpg)

## 6. Hardware verification (owner, in this order)

1. Deploy the existing IMPACT diagnostic build first: its request → Xbox card → Deploy, then Launch; report what the
   screen shows.
2. Approve this release (Activity → NOVA version) so the server's agent image installs Godot.
3. Create an Xbox request "Build PROVING GROUND from the template" (or any Godot game); when it is verified: Deploy →
   Launch. In Dev Home you may switch the app's type to **Game** for full GPU and memory.
4. Read the overlay (View button) and report: the `renderer` line (GLES3 or GLES2 + adapter), the `deformation:` line
   (native or the fallback reason), the controller name, FPS. Drive, crash, hold X to repair, press Menu.
5. Only then confirm "Hardware verified" on the build. That single confirmation upgrades the registry.

**First result on the owner's Xbox Series X (2026-12-05, owner's photo of the TV):** a Godot 3.6 game built by NOVA
(TinyBox, request #46, built from the request's workspace) installed through the relay and launched: its 3D main menu
rendered correctly. The controller did nothing in the menu. Cause: no button had focus, and Godot's buttons follow
the D-pad/A only when one has focus. Since then Xbox requests carry a mandatory NOVA criterion (menus work with the
controller alone, proven by a headless test that presses controller buttons), the `nova-xbox-game` skill explains
focus and how to test it, and PROVING GROUND tests its pause menu that way. The first deploy also failed once with
"device certificate does not match": the console was still changing its Device Portal certificate after the switch to
Developer Mode; approving the new certificate in Settings → Xbox console and deploying again worked. Nothing is
marked hardware-verified until the owner confirms a build.

What can fail and what it would mean: an install error naming `Microsoft.VCLibs.140.00` → the framework is missing on
the console (send its .appx with the package, a relay change); a black screen or immediate exit → ANGLE/Godot UWP issue
on Series X (the relay's process check and screenshot show it); `deformation: native library failed to load` → the
mingw DLL is refused by the MSVC host (the game still runs with GDScript).

## 7. PROJECT IMPACT and Rigs of Rods

- The IMPACT repository on GitHub holds only its initial commit (README "# IMPACT"); `docs/PORTING.md` and the
  diagnostic application are not there, so the seven porting blockers could not be read. They live in NOVA's IMPACT
  request until it is published (Delivery → Publish).
- Rigs of Rods (GPL-3.0; master `38453d1`, 2026-12-03) dependencies from its `conanfile.py`: OGRE 1.11.6 (fork),
  OIS 1.4.1 (custom), MyGUI 3.4.0, Caelum 0.6.3, OpenAL Soft 1.24.3, AngelScript 2.38, SocketW, libcurl, OpenSSL,
  discord-rpc, fmt, RapidJSON. Porting them as they are means MSVC on Windows (OGRE's UWP render system, OpenAL Soft's
  UWP backend) and replacing OIS, MyGUI and Caelum, which have no UWP support.
- Recommended path (to do once the IMPACT branch is available): keep the **genuine RoR soft-body simulation** — the
  node/beam solver in `source/main/physics/` (`ActorForcesEuler.cpp`, `SimData`, collisions, `FlexBody` for the
  deforming visual mesh) — compiled unchanged as a GDNative library with llvm-mingw, behind a thin adapter: a small
  shim for the Ogre math types it uses (Vector3, Quaternion, Matrix3; MIT), and Godot for rendering, audio and input.
  FlexBody output feeds Godot ArrayMesh surfaces through the same dynamic-vertex-buffer path PROVING GROUND proves. No
  simplified imitation replaces the solver.
- Licensing: a game containing RoR code must be distributed under GPL-3.0 with its source; Godot (MIT), the
  GDNative headers (MIT) and Kenney assets (CC0) are compatible. The upstream baseline stays untouched: vendor it as a
  pristine copy at a pinned commit and keep NOVA's adapter and patches in separate files.

## 8. Windows build worker

Not needed for Phase II: everything builds on Linux. It becomes useful only for MSVC-only code (an OGRE port, C++/CX)
or if Godot's UWP template itself must be rebuilt. It would be a Windows machine running a small agent like the relay;
no paid machine is provisioned without the owner's approval.

## 9. Upgrades

Change `engine.json` only together with a new Godot 3.x release that still ships UWP templates (none after 3.6), run
`fetch.py`, `nova-xbox test`/`build` on PROVING GROUND and `pytest tests/test_xbox_engines.py`.

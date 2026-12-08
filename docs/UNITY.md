# Unity route for Xbox games (`unity6`)

Status (2026-12-06): **configuration only. No Unity build has run yet.** NOVA can now create and check Unity projects,
and it can drive their GitHub Actions builds. The first real run waits for the owner's Unity licence (one-time step
below). The registry entry `unity6` therefore has no `build_verified` or `hardware_verified` capability. A passing CI
run will prove one thing only: Unity compiled, tested and exported the game on GitHub's machines. It says nothing
about the console.

## Why this route

- The Unity editor is 8–9 GB installed. It needs a licence that only the owner may accept, and it builds Universal
  Windows Platform (UWP) players **only on Windows**. The production VPS (4 GB RAM) and the agent container can run
  none of that, and must not.
- GitHub Actions already runs NOVA's CI, and game-ci (MIT) is the standard open-source way to run Unity there. So
  NOVA reuses both. It invents no CI platform, rents no machine and needs no Unity install.
- Godot 3.6 (`godot3`) and the D3D11 kit (`kit`) stay unchanged. Unity is a third engine, chosen when a request names
  Unity (`engines.choose`).

## Pins (`agent/unity/unity.json`)

| What | Pin |
|---|---|
| Editor | Unity 6.3 LTS **6000.3.10f1** (revision e35f0c77bd8e) |
| CI images (`customImage`) | tests `unityci/editor:ubuntu-6000.3.10f1-linux-il2cpp-3.2.2`, WebGL `unityci/editor:ubuntu-6000.3.10f1-webgl-3.2.2`, UWP `unityci/editor:windows-6000.3.10f1-universal-windows-platform-3.2.2` |
| Actions (by commit SHA) | game-ci/unity-test-runner v4.3.2, game-ci/unity-builder v5.0.1, actions/checkout v7.0.1, actions/cache v6.1.0, actions/upload-artifact v7.0.2, microsoft/setup-msbuild v3.0.0 |
| Runners | `ubuntu-24.04` (tests + WebGL), `windows-2022` (UWP + msbuild) |
| Core packages | test-framework 1.6.0, ugui 2.0.0 (includes TextMeshPro), inputsystem 1.20.2 |
| Catalog | cinemachine 3.1.8, animation.rigging 1.4.1, timeline 1.8.13, cloud.gltfast 6.21.0, ai.navigation 2.0.17, probuilder 6.1.4, mathematics 1.3.3, splines 2.9.2, URP 17.3.0, IDE packages |
| Agent image | tree-sitter 0.27.0 + tree-sitter-c-sharp 0.24.0 in `/opt/nova-unity` (C# syntax check) |

The images are passed whole as `customImage`. Both actions convert `containerRegistryImageVersion` with `Number()`, so
"3.2.2" became `NaN` and the first real run (owner report 2026-12-06) asked Docker for `…-linux-il2cpp-NaN` (exit 125).

The two game-ci versions are the last Docker-based releases. Newer ones download a game-ci CLI at run time
("latest" by default), so nothing would be pinned. Change a pin only together with this page and
`autopilot/tests/test_unity.py`.

## Pieces

- `agent/nova-unity`: the project tool the agent uses.
  - `init`: new project with NOVA's kit, a starter game and its tests.
    `--template third-person` (the default for new games in the skill) writes a working third-person game instead:
    an animated Humanoid (Quaternius' CC0 Universal Animation Library: Mannequin + 46 clips), a CharacterController
    player, a Cinemachine 3 orbit camera, Xbox controls, CC0 scenery (Kenney Nature Kit) and PlayMode tests. The models
    are imported with nova-assets (ledger + CREDITS.md). `nova-unity templates` lists the templates.
  - `adopt`: adds the kit to an existing project. It reports the editor version and never changes it.
  - `check`: the deterministic checks:
    - pins, packages, retired packages, kit and workflow (byte for byte);
    - assembly references (asmdef ↔ `using` ↔ manifest), `UnityEditor` in player code, duplicate types;
    - Unity 6 API rules (`agent/unity/rules.json`), C# syntax, committed `Library/`, files over 95 MB.
  - `packages [add]`, `rules`, `workflow`, `pack-web`, `doctor`.
- `agent/unity/kit/` is copied verbatim into every project:
  - `NovaBuild` (Editor) runs the command-line builds `BuildWeb` / `BuildUWP` and writes `nova-build.json`. It sets the
    package version from the CI run number and the UWP manifest Publisher (`CN=NOVA-Xbox-Developer`, so NOVA's
    certificate can re-sign the package).
  - `NovaProbe`, `NovaLive` and `NovaJson` (Runtime) send game state to Live Game, like the Godot route.
  - The `Nova` WebGL template loads `nova-live.js` with `data-engine="unity"`.
- `agent/unity/starter/`: a rolling-ball game whose world is built from code, with EditMode and PlayMode tests.
- `agent/unity/templates/third-person/`: `template.json` (files to remove, packages, nova-assets imports) and the
  files written over the starter. The kit's `NovaHumanoidImport` imports every model in a folder named `Humanoid` as a
  Mecanim Humanoid (axis conversion baked, `*_Loop` clips looping, root motion baked except `*_RM`), so no `.meta`
  file is hand-written. Why not Unity's Starter Assets: its Asset Store licence is non-standard, it can only be
  downloaded with the owner's account and CI would need it committed; the template uses only CC0 models and Unity's
  own packages.
- `.github/workflows/nova-unity.yml` (generated at the repository root):
  - jobs `licence` → `test` (EditMode + PlayMode) → `web` (WebGL, flattened to `nova-web`) → `uwp`;
  - `uwp` (Windows) runs only on `nova-ci/xbox/*` branches or a manual dispatch: Unity's UWP build, a Publisher check,
    then `msbuild` (Master, x64, SideloadOnly, unsigned) → `nova-uwp` (package + `dependencies/` + `nova-build.json`).
- `agent/nova-xbox` knows the engine `unity6`. `doctor` needs only nova-unity; `test` and `build` answer "built by
  GitHub Actions" (`ok: null`), never a pass.
- The agent runner: `xbox_facts` runs `nova-unity check` for unity6. `PUT /tasks/{id}/xbox-web` and `/xbox-package`
  accept CI builds once the run has ended. A browser build is unpacked with the same rules as NOVA's own builds and
  played by nova-webcheck.
- `autopilot/app/unity.py` (`UnityCI`): the controller side, using the GitHub token NOVA already has. See the flow below.
- UI: the **Unity licence** card on the Xbox console page (`XboxView.tsx`), write-only.
- Quality gate (`quality._unity_checks`):
  - `unity_check`, then `unity_ci` (`unavailable` when no run happened: never a pass);
  - `xbox_tests` (NUnit results), `unity_web_build`, browser runtime health;
  - after "Build for Xbox", also `xbox_build`.
- Skill `agent/skills/nova-unity-game` is offered only for Unity work. The registry entry `unity6` lives in
  `app/intelligence/engines.json`.

## Flow

1. The agent writes C# in the workspace and runs `nova-unity check` until it is ok. Unity never runs there.
2. After the run, NOVA's verification runs `nova-unity check` again (a trusted fact). If the check fails, nothing is
   pushed and no Actions minutes are used.
3. `UnityCI.run(…, "web")`:
   - makes sure the repository secrets exist (sets them when the owner saved the licence in NOVA);
   - pushes the task's files to `nova-ci/web/task-<id>` and waits for the `nova-unity` run (setting
     `agent_unity_ci_minutes`, default 60);
   - reads the jobs, the compiler errors from failed job logs, the NUnit XML and the `nova-web` zip.
4. The zip goes to the workspace, where nova-webcheck plays it. It becomes the task's browser build, so Live Game
   serves it on the phone.
5. Failing checks and compiler errors go back to the agent in the correction run (same session, same limits as every
   task).
6. "Build for Xbox" runs the same flow on `nova-ci/xbox/task-<id>` (2.5× the time limit). The unsigned package goes to
   the workspace. `app/xbox.py` re-signs it with NOVA's certificate (openappx), and the relay deploys it like any other
   build.

Large projects (models, textures, thousands of `.meta` files): the workspace lists the change set lazily (`GET /tasks/{id}/files?lazy=1`). Files up to 1 MB come inline; larger ones are fetched one at a time (`/blob`) and sent to GitHub as streamed blobs. Limits: 50 MB per file (bigger needs Git LFS), 1.5 GB and 20,000 files in total. Publish uses the same path (owner report 2026-12-06: `Mannequin_UAL1.fbx` exceeded the old 5 MB limit). A Unity game needs no preview page: its browser evidence is the CI WebGL build played by nova-webcheck.

Nothing is merged or published by this flow. `nova-ci/*` branches are scratch branches; the owner's normal Publish is
unchanged.

## One-time step for the owner: the Unity licence

NOVA never accepts Unity's terms. The owner does this once, on their own PC:

1. Install **Unity Hub** (unity.com/download) and sign in with a Unity account.
2. Hub → **Preferences → Licenses → Add → Get a free personal license**. Accepting it is the owner's decision. Unity
   Personal is free under the revenue/funding limit in Unity's terms.
3. The licence file is at `C:\ProgramData\Unity\Unity_lic.ulf` on Windows
   (`~/Library/Application Support/Unity/Unity_lic.ulf` on macOS, `~/.local/share/unity3d/Unity/Unity_lic.ulf` on
   Linux).
4. Give it to NOVA in one of two ways:
   - **In NOVA** (simplest): Settings → Xbox console → **Unity licence**. Choose the file and enter the Unity e-mail
     and password (API: `POST /autopilot/api/xbox/unity`). These are stored write-only: the status shows only "saved" and a masked e-mail. NOVA then sets the repository
     secrets itself, sealed with GitHub's public key. The GitHub token needs **Secrets: Read and write** and
     **Actions: Read**.
   - **On GitHub**: repository → Settings → Secrets and variables → Actions. Add `UNITY_LICENSE` (the whole file
     content), `UNITY_EMAIL` and `UNITY_PASSWORD`.
5. Pushing `.github/workflows/nova-unity.yml` needs the token permission **Workflows: Read and write** (NOVA already
   explains this when GitHub refuses it).

Without the secrets, the workflow's `licence` job reports what is missing and the other jobs are skipped. NOVA shows
`unity_ci: unavailable`, not a failure of the game.

## Minutes and cost

- Public repositories: GitHub Actions is free.
- Private repositories: the account's monthly free quota applies (Free plan: 2,000 minutes). Windows minutes count
  double.
- Typical cost per run (to be measured on the first real run): a verification run (tests + WebGL) is roughly
  15–30 minutes; a Build for Xbox adds a Windows job of roughly 30–60 minutes (image pull, IL2CPP, msbuild).
- NOVA never changes billing or spending limits. Verification builds can be switched off with the setting
  `agent_unity_ci`.

## States (kept separate, as for every engine)

Each state needs its own proof, and none implies the next:

| State | Proof |
|---|---|
| Engine installed | not applicable: no Unity on NOVA's machines |
| Engine automation verified | the first green `nova-unity` run in a real repository |
| Game runtime verified (tests) | NUnit results |
| Web build exported | the `nova-web` artifact |
| Browser runtime verified | nova-webcheck |
| UWP package generated | `nova-uwp` |
| Package deployed | relay |
| Application launched | relay process check |
| Physical Xbox execution verified | the owner |
| Owner acceptance | the owner |

The browser build is never evidence about the console.

## Risks (open until the first real run)

- **Not yet run:**
  - The C# kit, NovaBuild and the starter have passed a syntax check only. They have not been compiled by Unity.
  - The third-person template (2026-12-07) compiled and ran in Unity 6000.3.10f1 in GitHub Actions (Benchmark,
    branch nova-ci/web/template-check, runs 47887071863 → 47899273578): Humanoid import, 46 clips, 1.8 m character,
    walk/sprint/jump/land, camera and the Game Studio tests pass (8/9). The virtual controller (NovaBot) never
    delivered input in batch mode (stick read 0, also with a per-frame re-send and an explicit update), so that test
    is ignored in CI and runs only in the owner's Editor. Root cause open. The browser build of the template has not
    run yet (the CI run that would build it hit a GitHub startup failure).
  - The three game-ci images for 6000.3.10f1 with tag 3.2.2 exist on Docker Hub (checked 2026-12-06).
- **Licence:** Personal licence activation in CI depends on Unity's licensing servers. game-ci documents the
  `.ulf` + e-mail/password route.
- **GitHub machines:** the Linux images do not always fit on a standard ubuntu-24.04 runner (2026-12-07: "No space
  left on device" while pulling linux-il2cpp; the run before had fitted). Both Linux jobs start with a shell step that
  removes Android, .NET, GHC and CodeQL from the runner and prunes Docker images. The Windows UWP image is large too. Pull time and runner disk space can push a run past the time
  limit; raise `agent_unity_ci_minutes` (max 180).
- **Packaging:**
  - Re-signing an msbuild `.appx` with openappx has not been tried yet (Godot packages work).
  - The VCLibs framework dependency must be present on the console or deployed with the package.
- **Size:** IL2CPP packages are large. Signing on the VPS streams the file, but memory has not been measured.
- **Browser:** the Unity WebGL player inside Live Game's sandboxed frame has not been tried. Compression is off
  on purpose (flat files, no server headers needed).

## Future: native iPhone build (owner request 2026-12-08, not built)

Unity exports an Xcode project from any OS; compiling and signing need macOS (GitHub's macOS runners are free for public
repositories). Installing on the owner's iPhone: free Apple ID with Sideloadly on Windows (expires after 7 days) or
TestFlight with an Apple Developer account (99 $/year: the owner's decision, never bought by an agent). Expected gain over
Live Game in Safari: full frame rate and quality, Bluetooth controller, real full screen. Do it after the laptop
(Unity development host) works.

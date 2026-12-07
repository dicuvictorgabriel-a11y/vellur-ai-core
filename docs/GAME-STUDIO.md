# NOVA Game Studio

Edit a Unity 6 game's scene in its real browser (WebGL) build without AI and without a build per edit. Select, move,
rotate and scale objects, tune explicitly defined properties, duplicate, delete, show/hide and place approved assets.
Edits are saved to the game's own GitHub repository and every build (browser and Xbox) applies them.

Reached from **Settings → Game Studio** (and the command palette). Route `#/gamestudio`, `#/gamestudio/<id>`.

## How it fits together

```
React page (views/gamestudio/)  ──postMessage──▶  game frame (sandboxed, Live Game link)
   │  edit applied live first                       nova-live.js → unityInstance.SendMessage("NovaStudioBridge")
   │                                                Assets/Nova/Studio/NovaStudioBridge.cs (+ NovaStudioTools: picking, handles)
   ▼
controller app/gamestudio.py  ── ops, undo/redo, protection, checkpoints (SQLite gs_*)
   │  Save → one commit of Assets/Resources/nova-studio.json (canonical JSON, fast-forward only)
   ▼
GitHub repository  ── nova-unity.yml (GitHub Actions) ── WebGL / UWP builds ── app/xbox.py (Live Game, signing, relay)
```

* **No AI and no CI per edit.** The page sends a bridge command (`set`, `transform`, `active`, `duplicate`, `spawn`,
  `delete`), the game answers with the previous and new value, and the controller records the operation. A refused
  operation (protected category, invalid value) is reverted in the game.
* **Undo/redo** are server-side (`gs_ops` keeps before/after parts); each answer carries the live command the open
  preview replays (`["reload"]` for a whole-state replace such as a pull or checkpoint restore).
* **Saved state** `Assets/Resources/nova-studio.json` (schema 1: `revision`, `objects`, `spawned`, `deleted`) is applied
  at startup by `NovaStudioState` in every build, including the Xbox package. The preview pushes the current (also
  unsaved) state with `load` when it starts.
* **Stable ids**: a `NovaId` component's value, otherwise the scene path `"<scene>:/A/B~1"` (no change to existing
  scenes, prefabs or GUIDs); objects created in Game Studio get `studio:<n>`; `@render` is RenderSettings.
* **Editable properties** are explicit: `[Nova.NovaTunable(category, min, max, step)]` on fields, or `members` in
  `Assets/Resources/nova-studio-defs.json` (type, member, category, min, max, step, label). Transform, active,
  lights, cameras, rigidbodies and RenderSettings have built-in definitions. Values are clamped by the definition.
* **Dev tools are excluded from Xbox builds**: the edit tools (bridge, handles, picking, inspector overlay) live in the
  `Nova.Studio` assembly, whose asmdef excludes the WSA (UWP/Xbox) platform; the Xbox build has only `Nova.Runtime`,
  which applies the saved state.

## Persistence and safety

| Need | How |
|---|---|
| Deterministic save | canonical JSON (sorted keys), one commit, fast-forward PATCH of the branch |
| Conflicts | the remote file's blob sha is compared with the last checkpoint; a mismatch answers 409 with the remote revision: *Load GitHub's version* (an undoable replace) or *Keep mine* (force) |
| Compatibility | `schema` newer than this NOVA → refused; unknown ids are reported by the game (`report.missing`) and kept |
| Checkpoints | every save; *Restore* is an undoable replace |
| Protection | categories (world, visual, materials, character, physics, camera, gameplay, ui → path globs) + custom paths; `nova-studio.json` is always protected. Live edits answer 423; agent change sets that touch protected paths are refused at publish and before the Unity CI push (`agent.studio_guard`) |
| AI changes | *Ask NOVA* opens a Service Desk request (type xbox) with the project, selection and protection context; it runs through OpenCode and NOVA's verification like any request |

## Import an existing project

* **Link**: a Unity repository NOVA can push to, with `ProjectSettings/ProjectVersion.txt` and `nova-unity.yml`.
* **Import a public project** (e.g. Boat Attack): the licence is checked (SPDX allowlist or the Unity Companion
  License), a **private** repository is created in the token owner's account, the adoption overlay is computed by
  `nova-unity adopt --upgrade-editor` in the agent workspace (`/tools/unity/adopt`), and a one-time GitHub Actions job
  (`nova-import.yml`) copies the upstream at a pinned commit (LFS files stored as plain files, upstream workflows
  dropped) to `nova-import/result`. *Finish import* adds `nova-unity.yml` on `nova-studio` and makes it the default
  branch. The upstream is only read; nothing is force-pushed.

## Builds and CI efficiency

* Builds run in the game repository's GitHub Actions (`UnityCI.run_ref`): the branch head is pointed at
  `nova-ci/<mode>/studio-<pid>-<target>`; a commit already built reuses its run.
* **Saved edits only → no WebGL build**: when the only change since the last successful browser build is
  `nova-studio.json`, that build is reused (the preview applies the state). Xbox builds always run.
* **Failure classification** (`unity.classify`): `compile`, `tests`, `infrastructure` (Docker, disk, network, licence
  server, runner) or unknown. Infrastructure failures are re-run once automatically (`rerun-failed-jobs`) and, if they
  fail again, become a blocker (`unavailable`) instead of a correction for the agent.
* Preflight is `nova-unity check` (static, no minutes) and the licence-secret check before any push; the workflow's
  test job fails before any build when the code does not compile.

## Asset Library

`app/intelligence/studio-assets.json`: a curated, Boat Attack-compatible CC0 collection (tropical and coastal
vegetation, piers and forts, harbour props, ships, an animated human) built from existing libraries, not a new
database:

* **Poly Haven** (official API: metadata, files, MD5), Smuggler's Cove and related models, FBX at 1k
  (`polyhaven:<id>@1k-fbx`). Dense scans over ~45 MB are listed as not importable.
* **Quaternius Stylized Nature MegaKit** (free edition), **Kenney Pirate Kit** and **Nature Kit**, **Quaternius Animated
  Human**: OpenGameArt archives with SHA-256 pinned in `agent/xbox/assets/index.json` and the licence read from the file
  in each archive. Quaternius' *Ultimate Stylized Nature* and *Universal Base Characters* download only through itch.io's
  browser flow (no stable, hashable URL): listed under `not_importable`.
* Catalogs `cc0-asset-index`, `asset-commons` and `shooter-asset-library` were checked; they index the same providers
  without archive checksums, so NOVA keeps its own pins (see `catalogs` in the JSON).

*Add to game* imports **only that asset's files** with `nova-assets` in the agent workspace (`/tools/assets/import`):
hash/MD5 verified, `assets.lock.json` and `CREDITS.md` updated, files under `Assets/Resources/NovaLibrary/<key>`, Unity's
own FBX importer, and the asset registered in `nova-studio-defs.json`. It is placeable (no AI) after the next browser
build. Thumbnails are 128 px JPEGs made once from each pack's own previews (`static/studio-thumbs`, ~40 KB); the page
loads no third-party images. Style rule: realistic and textured stylized items in the playable area, low-poly Kenney
items for background or blocking.

## Streaming (optional)

For full-quality play: Sunshine on the owner's own PC and Moonlight on the device, on the home network. NOVA stores only
the PC's LAN address and app name (Settings tab) and shows how to connect; nothing is exposed to the internet and
nothing is installed by NOVA.

## Boat Attack

First real project: `Unity-Technologies/BoatAttack` at `release/6000.3` (91886a3), Unity Companion License, adopted to
6000.3.10f1 with NOVA's kit; editable definitions include `BoatAttack.Engine.horsePower` (0–100) and
`steeringTorque` (0–20). Its Addressables are served from `StreamingAssets/` by Live Game.

## Tests

* `autopilot/tests/test_gamestudio.py` — state validation, ops/undo/redo/live commands, protection, save/conflict/pull/
  checkpoints, link/import/finish, guard on agent change sets, AI request ticket, Asset Library, build reuse.
* `autopilot/tests/test_unity.py` — CI failure classification and the single infrastructure retry; StreamingAssets.
* `frontend/e2e/gamestudio.spec.ts` — the page against `dev/studio-demo` (a stub answering the bridge commands).
* Unity: the starter's `StudioTests` (PlayMode) and `StudioDataTests` (EditMode) run in GitHub Actions.

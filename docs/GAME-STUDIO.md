# NOVA Game Studio

Edit a Unity 6 game's scene in its real browser (WebGL) build without AI and without a build per edit. Select, move,
rotate and scale objects, tune explicitly defined properties, duplicate, delete, show/hide and place approved assets.
Edits are saved to the game's own GitHub repository and every build (browser and Xbox) applies them.

Reached from **Settings → Game Studio** (and the command palette). Route `#/gamestudio`, `#/gamestudio/<id>`.

## Native development host (primary route, 2026-12-07)

The real Unity Editor on the owner's own Windows PC is the editing environment; the browser build is an optional export.

```
Game Studio page ──▶ controller app/devhost.py ──(xbox_jobs queue, relay token, outbound poll)──▶ home relay on the PC
                                                                                                  nova_unity_host.py
                                                                     uloop (Unity CLI Loop, named pipe) ──▶ Unity Editor
owner ◀── Moonlight (phone/tablet/PC) ◀── Sunshine on the PC (home network only) ◀── the Editor's own windows
```

* **Actions** (fixed, `devhost.SIMPLE`): Get/Update project (`git clone`/fast-forward with the owner's own Git login),
  Open native editor (`uloop launch`), Play/Stop (`control-play-mode`), Compile, View errors (`get-logs`), Run tests,
  Screenshot (Game view), Save checkpoint (commit + push from the PC; protected globs refuse it), Back to branch.
  Manual editing happens in Unity itself (scenes, materials, lighting, values): zero model calls, no build.
* **AI loop**: *Try this agent change on my PC* (owner approval) → NOVA checks the task's change set against the
  protection (`studio_guard`), pushes it to `nova-dev/task-<id>` (the workflow only builds `nova-ci/**`, so no Actions
  run) → the relay fetches, verifies the sha, checks it out detached, compiles → diagnostics in the page → *Send these
  errors to the agent* posts one concise message to the same session (`AgentManager.message`). GitHub Actions stays the
  independent verification and release authority (tests, browser export, Xbox package).
* **Persistence**: one checkout per repository in the owner's chosen folder; Unity's `Library` stays, so later opens are
  warm. Nothing is recreated; Boat Attack opens from the already imported `boat-attack-studio` repository.
* **Trust policy (fail closed)**: off until the owner authorises it in Game Studio *and* runs `unity-setup --root
  <folder>` on the PC; refused when the relay runs as administrator; paths confined to that folder; repository, branch
  and sha validated; no shell, no free command, `execute-dynamic-code` never called, uloop self-update off; NOVA never
  sends credentials; agent code reaches the PC only as an approved commit and only on a clean checkout (the owner's
  unsaved edits are never overwritten). Imported/agent Unity code still runs Editor scripts on import: the setup guide
  asks for a separate standard Windows user for the host.
* **Streaming**: Sunshine + Moonlight (GPL-3.0, installed by the owner, LAN only). NOVA stores only the PC address and
  app name. Moonlight-Web is not integrated (its Internet option relays through a third party).
* **Measurements**: every result carries seconds measured on the PC (open cold/warm, compile, sync+compile of an agent
  change); the page shows them with the number of GitHub runs avoided. None exist until the owner's PC runs them.
* **Builds**: deduplicated per project and target, *Cancel build* cancels GitHub's run (`/actions/runs/{id}/cancel`),
  running builds show their age and a link to GitHub's progress page.
* Tests: `autopilot/tests/test_devhost.py` (controller, relay protocol, fail-closed states, agent loop, cancel) and
  `autopilot/tests/test_unity_host.py` (relay module with real git processes and a fake `uloop`). Nothing here has run on
  the owner's PC yet.

## Live Director (2026-12-07)

The owner supervises an agent's game from a phone like a director, without operating Unity: real captures of the Unity
**Game** and **Scene** views from the Editor on their own PC, short Play Mode recordings, a visual timeline with
before/after comparison, and notes pinned on a capture that go to the agent working on that game. Panel *Live Director*
at the top of a Game Studio project (`views/gamestudio/Director.tsx`), controller `app/director.py`, relay module
`nova_unity_host.py` (relay 1.4.0).

* **Reuse first.** Everything goes through the native development host above and Unity CLI Loop, which already has the
  tools: `uloop screenshot --window-name Game --capture-mode rendering` (Play Mode, no Editor chrome) and
  `--window-name Scene`, `uloop record-video --action start|stop` (MP4 on Windows), `uloop control-play-mode`,
  `uloop launch [-r]`. CoplayDev/unity-mcp was evaluated and not added: it overlaps uloop and needs a local MCP bridge
  with listening ports in the Editor; uloop uses a named pipe and is already installed. No remote desktop, no continuous
  capture, no model looking at images unless the agent opens them itself.
* **Correct project and scene.** The relay keeps the checkout per repository (unchanged). The playable scene is the one
  chosen in Director settings, else the first *enabled* scene of `ProjectSettings/EditorBuildSettings.asset`. Before Unity
  starts, the relay writes it to `Library/LastSceneManagerSetup.txt` (Unity's own untracked "reopen the last scenes"
  file); *Reopen Unity on this scene* restarts the Editor (`launch -r`, Unity asks to save unsaved scene changes).
* **Capture** (`unity_capture`): Play, wait 3 s, capture the chosen views, Stop. **Record** (`unity_record`): Play,
  record 5–20 s, Stop; up to 10 MB. **Play / Stop** are the host's existing actions. Results: PNGs (≤ 4 MiB, checked by
  signature) in `data/xbox/shots/<job>-<view>.png`, videos (MP4/WebM signature) in `data/xbox/videos/`; the newest 600
  captures and 30 videos are kept. Served only to the owner (`/autopilot/api/xbox/jobs/{id}/capture/{view}`, `/video`).
* **Automatic updates** (owner switch, off by default): when an agent run of a task linked to the project ends `done`,
  NOVA pushes the task's checked change set to `nova-dev/task-<id>` (no Actions run) and the relay compiles it and, only
  if it compiles, captures it in Play Mode (`unity_try` with `capture`). Once per run; runs that ended before the switch
  are ignored. Checked on each relay poll (only while the PC is on) and when the panel is open.
* **Notes to the agent**: tap the capture to pin a point, write what to change. If the task's run has ended the note is
  sent at once as a follow-up in the same session with the capture attached; while it runs, the note waits: the agent
  reads it with `nova-director notes`, and whatever is still waiting when the run ends is sent as one follow-up.
* **The agent looks at the real result** (owner switch "Let the agent capture", off by default): the prompt of a linked
  task explains `nova-director capture` (agent image): NOVA pushes the current change set, the relay compiles, plays and
  captures, and the command prints compile errors and saves the PNGs in `.nova/director/` for the agent to open
  (runner secret; at most 6 per task and hour). A capture is a look at the game, never acceptance evidence.
* Security: unchanged trust boundary. Only fixed actions; scene names validated (`Assets/...unity`, no `..`); media are
  checked and size-capped; the PC is reached only through the outbound relay; nothing is exposed publicly; protected
  paths are refused before any push. Agent code reaches the PC only with one of the owner's switches or button presses.
* Tests: `autopilot/tests/test_director.py`, `test_unity_host.py` (capture/record/scene with real git and a fake
  `uloop`), `frontend/e2e/gamestudio.spec.ts` (phone viewport, simulated captures drawn by `dev/preview_server.py`).
  **Not verified on a real PC yet**: uloop's capture and recording output paths, Unity honouring
  `LastSceneManagerSetup.txt` on 6000.3, recording sizes and timings — the owner's first run decides.

### Playing and live values (relay 1.5.0)

* **One button per intent** (top of the Live Director panel): **▶ Start game** (`unity_start`: open Unity on the
  playable scene when it is closed, `uloop launch` also brings the Editor to the front so a controller plugged into the
  PC drives the game, then Play; retried while Unity finishes compiling), **■ Stop game**, **⏻ Close Unity**
  (`unity_close`: Stop, then `taskkill /PID <pid>` *without* /F — the same as Unity's window close button, so Unity
  still asks to save — only for the pid in `Library/EditorInstance.json` and only when `tasklist` says it is
  `Unity.exe`). **Fill the screen (for the TV)** (setting `fill`, default on) makes the kit's link maximize and focus
  the Game view for that Play session and restore it on Stop (needs the NOVA kit). The status line says in words whether
  Unity is closed, open, or the game is running. The older host buttons are under *More Unity tools*.

* **Never interrupt the owner's game.** The relay knows the Editor is in Play Mode when the kit's `NovaEditorLink`
  heartbeat `Library/NovaLive/state.json` is fresh (< 4 s) or Unity's `Temp/__Backupscenes` exists. While playing,
  checkout / compile / tests / try / back / scene refuse with "the game is being played…" and change nothing; Capture
  and Record use the running game without Play/Stop. Automatic captures and `nova-director capture` wait (409
  "playing") until the owner stops.
* **Live values while playing.** The owner types what to change ("make the boat faster, the sun warmer") and presses
  **⚡ Change it now**. NOVA reads the running game's tunables (`tunables` bridge command: render settings plus every
  object's `NovaProps` float/int/bool/color/enum, max 300), makes ONE `vellur-chat` call that may only pick from that
  list (no code, no new objects), validates and clamps each value, and the relay delivers `set` commands to the Editor
  through file IPC `Library/NovaLive/inbox → outbox` (no ports, no network; only hello/hierarchy/inspect/tunables/set/
  transform/active/report). Values change in the running game in seconds, without recompiling.
* Play Mode changes vanish on Stop. **Keep** stores them as Game Studio edits (protected paths and Save unchanged);
  **Undo** sets the previous values in the running game. The log (`studio_live_log_<pid>`, 30 entries) is in the panel.
* While the Director panel is open (or a live call runs) the relay polls every 2 s instead of 10 s for 120 s; uloop's
  version and Editor state are cached so fast polling stays cheap.
* Needs the NOVA kit in the Unity project (the link is in `NovaStudioBridge`'s object, Editor only, never in builds).
  Logic changes (method bodies) still go through the agent; uloop `hot-reload` is a possible later step.
* Tests: `test_unity_host.py` (link simulator, never-interrupt), `test_director.py` (fake model, keep/undo, deferred
  captures). **Not verified on a real PC yet.**

**Unity-only pairing (relay 1.6.2, 2026-12-08).** The Unity host does not need an Xbox. `pair` saves the pairing as
soon as NOVA accepts the one-time code, before it contacts any console; an empty console address, `pair --unity-only`
or a console that does not answer leaves the relay paired without a console (it reports "no console" and serves Unity
jobs). Found on the owner's laptop: the code was used up, then the switched-off console timed out and nothing was saved.
`xbox-relay.ps1` no longer copies the kit onto itself when it is unzipped straight into the install folder.

### Agent playtests (relay 1.6.0)

The agent tests its own change in the owner's real Unity Editor, autonomously, when the owner switched on
**Autonomous mode** in Live Director (setting `agent`; off by default). Nothing reaches the PC otherwise.

* **Loop.** `nova-director playtest [--class C | --regex R] [--modes EditMode,PlayMode]` → runner-secret route
  `POST /autopilot/api/agent/director/playtest` → `devhost.try_task(by="playtest")` pushes the change set to
  `nova-dev/task-<id>` and queues `unity_playtest`. The relay checks out exactly that approved commit, compiles
  (errors come back first), clears `Library/NovaPlaytest`, runs `uloop run-tests` per mode (filter validated, timeout
  ≤ 1500 s) and returns per-mode counts and failed tests (file:line), Console errors, `metrics.json` and up to six
  captures (≤ 2 MiB each). At most 12 playtests per hour per task; refused while the owner plays.
* **Kit** (`Assets/Nova`, installed by `nova-unity`): `NovaMetrics` (samples → count/mean/min/max/p50/p95/p99,
  counters, values; when enabled also frame time, rigid-body NaN/explosions, Console errors/exceptions), `NovaPlaytest`
  (`Begin/Finish`, `WaitUntil` with timing metric, `Capture(name)` → PNG + `shot.<name>.black/white/magenta/mean/
  contrast/frozen`), `NovaBot` (assembly `Nova.Bots`, only with the Input System: a virtual Gamepad driven by
  Press/Hold/Combo/Move/Look/MoveTo; the owner's controllers are disabled while it plays and re-enabled after).
* **Targets.** `nova-game.json` next to `Assets/`: `{"targets": {"metric": {"min", "max"}}, "playtest": {...}}`,
  `*` wildcards; NOVA's defaults always apply (no exceptions, no NaN/explosions, no black/white/magenta/frozen
  captures). `app/gametargets.py` evaluates; `agent/nova-director` carries an identical copy (tested).
* **NOVA's verification** (`unity.pc_verify`, alongside CI) runs its own playtest on the PC (waits up to 10 min while
  the owner plays; `agent_unity_pc_minutes`, default 30) and the gate judges `pc_playtest` and `game_targets` from the
  relay result only. With targets declared but no PC available the result is `unverified`, never passed.
* **Skills:** `nova-unity-playtest` for every Unity request, plus `nova-unity-ragdoll`, `nova-unity-combat`,
  `nova-unity-sandbox`, `nova-unity-look` by topic (workflow.json `contextual_skills` with `requires`). The prompt
  says whether the model accepts images; a vision model may open the captures (advisory, never acceptance).
* Tests: `test_unity_host.py` (fake uloop), `test_director.py` (route, verification, target agreement),
  `test_unity.py` (kit files), `test_workflow.py` (skills). **Not verified on a real PC or with real Unity yet.**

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

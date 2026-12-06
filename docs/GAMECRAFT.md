# GAMECRAFT: NOVA builds playable, verified Godot 3.6 games for the Xbox

Status: implemented 2026-12-05. Builds on `docs/XBOX.md` (platform, relay, states) and `docs/XBOX-ENGINES.md` (Godot 3.6
UWP export). Everything here extends what already existed: the agent image, `nova-xbox`, the quality gate, the
workflow classifier, skills, Knowledge and REA. No new service, database or browser engine was added.

Follow-up after the first console playtest: `docs/GAME-FEEL.md` (runtime integrity, controller feel, audio mix).

Reference game: **NEXUS Arena 0.3** (github.com/dicuvictorgabriel-a11y/nexus, PR #2): a Godot 3.6 FPS with CC0 art
(105-file asset ledger written with `nova-assets`),
rigged enemies, ADS with wall-aware aim assist, effects, HUD feedback, 75 headless checks and a 12-expectation rendered
playtest. The techniques and pitfalls found while building it are what this document turns into NOVA knowledge.

## What NOVA does for an Xbox game request

| Part | Where | What it gives the agent / the owner |
|---|---|---|
| Rendered playtest | `agent/nova-xbox playtest`, `agent/xbox/engines/godot3/playtest/` | The real game played under Xvfb (Godot's X11 runtime, Mesa llvmpipe) with a virtual controller; frames, probe states, scene facts. Default smoke scenario when the game declares none. |
| Game Quality Engine | `autopilot/app/quality.py` (`_playtest_checks`, `_asset_checks`) | `xbox_playtest` (mandatory), `xbox_visual` (advisory, flags a greybox), `xbox_assets` (mandatory once a ledger exists). Platform states stay separate (`docs/XBOX.md`). |
| Asset intelligence | `agent/nova-assets`, `agent/xbox/assets/index.json` | Curated CC0 packs pinned by SHA-256 with licence evidence and Godot notes; Poly Haven / ambientCG search and fetch (CC0, MD5/size verified); import with a licence ledger and credits. |
| Gameplay catalog | `autopilot/app/intelligence/gamecraft.json` → `patterns` | 13 proven techniques (FPS controller, ADS + aim assist, viewmodel feel, projectiles, grid navigation, rigged enemies, hit feedback, effects, audio, modular dressing, menus, playtest probes, pickups) with how to verify each. |
| Lessons memory | same file → `lessons`, seeded into Knowledge | 12 verified Godot 3 / Xbox pitfalls as `Known Issues` records tagged `gamecraft`; the owner can edit them and add new ones with the same tag. |
| Workflow skill | `agent/skills/nova-gamecraft/` | Order of work, `nova-assets` usage, playtest scenario template, and the project-independent Godot 3.6 library (`lib/assets.gd`, `lib/grid_nav.gd`, `lib/fx.gd`). |
| REA composition | `app/tickets.py` `REA_COMPOSABLE` | An Xbox request may first study an authorized existing game with REA (port or inspired-by); the result is original code. |
| Transfer evaluation | `GET /autopilot/api/xbox/evaluation/{task}` | Scorecard from NOVA's own records: verified checks, tool and skill use, tokens, cost. |

`app/gamecraft.py` adds one bounded section (≤ 6.5k characters) to Xbox requests: how to get assets and verify, the
catalog entries whose keywords occur in the request (menus and playtest probes always), and the lessons (critical ones
always, then full-text matches among `gamecraft` records). Deterministic, no model call. Other requests get nothing.

## Assets (`nova-assets`)

```
nova-assets search robot enemy animated [--kind enemies] [--online]
nova-assets show quaternius-space-kit
nova-assets fetch quaternius-space-kit                 # cache: $NOVA_ASSETS_CACHE or ~/.cache/nova-assets
nova-assets list quaternius-space-kit --glob '*mech*'
nova-assets import quaternius-space-kit Mech.glb --as enemies/mech.glb --to game/assets --project .
nova-assets note game/assets/arena/T_Trim_02_ORM.png --modified "resized to 1024 px"
nova-assets note game/assets/ui/glow.png --original --modified "generated glow sprite"   # the project's own file
nova-assets credits | check
```

- Index policy: a pack enters the index only after its exact archive was downloaded, hashed, and its licence read
  from the licence file inside it (or, when it has none, from the download page, recorded as `licence_evidence`).
  Packs that could not be confirmed go to `rejected` and are refused (e.g. an "FPS Pack" with no licence file).
- Git packs (e.g. Kenney Starter Kit FPS on GitHub, assets CC0, code MIT) are pinned to a full commit, fetched
  shallowly and verified with `git rev-parse`; only their `include` folders (assets, never code) can be imported.
- `godot3: ready` packs (glTF/GLB) rank first; FBX/OBJ-only packs are marked `needs conversion`.
- Import copies only the named files plus what a glTF references (buffers, textures); paths that escape the project
  or the destination are refused; nothing from a download is executed or extracted wholesale.
- `assets.lock.json` (game root) records path, SHA-256, source, archive member, licence, author, URL, archive hash.
  `check` fails on a missing or changed file (unless recorded with `note`), a licence other than CC0, a rejected
  source or a stale CREDITS.md block; files next to imported ones that are not in the ledger are warnings.
- The runner runs `nova-assets check` on the game; the gate turns it into `xbox_assets`.

## Rendered playtest

`nova-xbox playtest [DIR] [--scenario F] [--out D]` copies the project with NOVA's adapter autoload
(`nova_playtest.gd`), runs `godot-render` (Godot 3.6 X11, pinned SHA-512 next to the editor, never packaged) under
`xvfb-run` with `LIBGL_ALWAYS_SOFTWARE=1`, plays the scenario and writes `report.json`, frames and `summary.json`.

Scenario steps: `wait`, `button` (a b x y lb rb menu view up down left right), `stick` (left/right x y frames),
`trigger` (lt/rt frames block), `shot`, `snap`, `expect` (path; op true/false/eq/gt/ge/lt/moved/changed/increased/
decreased; value/from/min), `scene`, `call`, `quit`. Paths read `nova_state()` of nodes in groups `player`,
`enemies` and `nova_probe` (`nova_probe_name`). A failed expectation, a blank frame or a script error fails the
playtest; a playtest that cannot run is a blocker (`unverified`), never a pass.

What it proves: the game boots, reacts to controller input through its own handlers and draws its scene in a software
renderer on Linux. **It does not prove anything about the console** (GPU, performance, UWP input stack).

## Platform verification states

Unchanged from `docs/XBOX.md`: build → package validated → signed → deployed → launched (relay process check) →
hardware_verified and owner_accepted (owner only). A playtest or a package never sets a console state.

## Transfer evaluation (part C of the brief)

Goal: measure how NOVA's cheap model does with a short game request, in a separate repository, using everything above.

Protocol (the owner runs it; agents never start paid models):
1. Service Desk → New request → type **Xbox game**, repository **New repository…** (e.g. `gamecraft-eval-1`,
   private), the default model (vellur-coder), budget e.g. $3.
2. Request text (keep it short and identical between runs):
   > Make a small first-person arena shooter for my Xbox: one arena with sci-fi art, three robot enemies that chase
   > and shoot, aim down sights on LT with aim assist, RT fires, a health HUD and a pause menu.
3. When it finishes, open `https://ai.vellurdigital.com/autopilot/api/xbox/evaluation/<task id>` while logged in
   and send the JSON to the agent working on NOVA (it contains no secrets).

Scorecard (100 points, only verified facts score): playtest 30, headless tests 15, build 5, PE audit 5, package 5,
visual completeness 15, asset ledger 10, the agent imported assets itself 5, the agent ran the playtest itself 5,
delivery verified 5. Also reported: tool calls, `nova-xbox` / `nova-assets` subcommands used, skills loaded, requests,
input/output tokens, models, cost, correction rounds. Hardware is never scored: only the owner confirms it.

### Deterministic transfer check (2026-12-06, no model, $0)

The CHAOS fixes became tools. They were then run unchanged on NEXUS Arena 0.4 (`ae0481d`), a game they were not
written for:

| Tool | CHAOS (`claude/gamecraft-integrity`) | NEXUS 0.4 |
| --- | --- | --- |
| `nova-xbox api check` | 0 problems, 19 scripts | 0 problems, 17 scripts (no false alarms) |
| `nova-xbox test`, with the new parse stage | 56/56 | 144/144 |
| `nova-webcheck` | Game's own script: reached gameplay, 0 errors in 11 phases, verdict `warnings` | Generic default script: reached the deathmatch, 0 errors in 11 phases, verdict `warnings` |

The only warnings came from the browser: SwiftShader WebGL "unbound uniform buffer" during boot.

Both games ran at 1–2 fps with software rendering, so presses were stretched to the games' frames. That number is not
a performance measurement.

The model-driven transfer run, with the protocol above, still needs the owner to start it.

## Tests

- `autopilot/tests/test_xbox_playtest.py` — pins, scenario format, gate behaviour, real proving-ground playtest.
- `autopilot/tests/test_assets.py` — index integrity, fetch with hash/MD5, rejected sources, import ledger and credits,
  path safety, check/note, Poly Haven and ambientCG through a local server, gate and runner wiring.
- `autopilot/tests/test_gamecraft.py` — catalog, Knowledge seeding (owner edits survive), retrieval, prompt bound,
  skill registration, the skill library run in real Godot 3.6, prompts for Xbox vs other requests, REA with Xbox,
  evaluation scorecard.

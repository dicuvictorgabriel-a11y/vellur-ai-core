# VELLUR AI CORE — instructions for agents (Codex, Claude, others)

Talk to the owner in **Romanian, simply**: they are the product owner, not a developer.

## What it is

A private AI coding stack. The existing production VPS (`ro-prod-01`, Ubuntu, 2 vCPU, 4 GB RAM, also hosts other
VELLUR sites behind a system Caddy) is the control plane; inference runs on a rented GPU workspace (HyperAI) that is
switched on only when needed; OpenCode/VS Code are the clients.

```
OpenCode ─HTTPS─► ai.vellurdigital.com/v1 (Caddy: client key → master key) ─► LiteLLM (127.0.0.1:3311)
          ─► gpu-tunnel container ═SSH (opened by the VPS)═► HyperAI workspace: vLLM on 127.0.0.1:8000
```

Several development agents (Claude Code, OpenAI Codex) share this file; branches, worktrees and where each runs: `docs/DEV-AGENTS.md`.

Read `README.md` (Romanian, owner-facing) and `docs/GPU-AND-MODELS.md` (HyperAI facts, model choice, costs) first.

## Files

- `install.sh` — idempotent installer run on the VPS (discovery, optional swap/Docker with consent, files to
  `/opt/vellur-ai-core`, secrets in `.env` mode 600, start, first client key, publish, verify).
- `bin/vac` — the only admin tool on the VPS (`sudo vac status|verify|keys|expose|unexpose|gpu|ui|backup|restore`).
  It generates `/etc/caddy/vellur-ai-core.caddy` and adds ONE import line to `/etc/caddy/Caddyfile`, always with
  backup → validate → reload → automatic restore on failure.
- `compose.yaml` — `gateway` (LiteLLM, always), `gpu-tunnel` (profile `gpu`), `webui` (Open WebUI, profile `ui`).
- `litellm/` — `config.yaml`, `models.yaml` (active), `models.gpu.yaml` (activated by `vac gpu connect`), templates.
- `tunnel/` — alpine + openssh-client, retries every 30 s instead of crash-looping.
- `gpu/hyperai-serve.sh` — runs ON the GPU workspace: vLLM on 127.0.0.1 only, API key, idle watchdog,
  GPU-aware defaults, settings from `/hyperai/home/vellur.env`. `gpu/autostart.sh` — experimental.
- `www/index.html` — static status page (no admin functions). `opencode/` — client config and a PowerShell test.
- `deploy-from-pc.ps1` — the owner's way to ship this folder to the VPS and run the installer.
- `tests/openai_stub.py` — OpenAI protocol stub that answers "[protocol stub: no model]" (wiring tests only).

## Hard rules

- Never spend money, subscribe, top up, or start paid GPUs. Propose; the owner decides and clicks.
- Never commit secrets (`.env`, `secrets/`, keys, tokens). Never ask the owner to paste secrets in chat.
- Never break or restart other production services on the VPS. Every Caddy change keeps the backup/validate/restore
  pattern; `vac unexpose` must restore the Caddyfile byte for byte.
- No AI agent gets shell access to the production VPS, its Docker socket, or its SSH keys. The GPU workspace gets
  no credential for the VPS, GitHub or production.
- Agents usually have NO access to the VPS or HyperAI: give the owner exact commands, then read their output.
- Do not claim something works on the real server or with a real model unless the owner's output shows it.
- Keep the VPS footprint small: no databases, no local inference, Open WebUI only when RAM allows.

## How to test here (no VPS needed)

Recreate the sandbox used so far: `dockerd` running; a `caddy:2-alpine` container on the host network with a mock
Caddyfile that already serves another site with `basic_auth` (to prove it stays untouched); run `install.sh` with
`VAC_HOME`, `CADDYFILE`, `CADDY_SNIPPET`, `CADDY_GROUP=root`, `CADDY_VALIDATE="docker exec <c> caddy validate …"`,
`CADDY_RELOAD="docker exec <c> caddy reload …"`; simulate the GPU with an sshd container plus `tests/openai_stub.py`
in its network namespace; `vac verify` must pass. Validate Caddy output on 2.6–2.10.

## Known facts (verified)

- Live: `https://ai.vellurdigital.com` (Cloudflare A record, DNS only, 185.4.113.26). The VPS's public IP is NOT on
  its interface (NAT); `vac` therefore also trusts the IPs of sites already in the Caddyfile.
- First real inference worked on 2026-11-13: HyperAI H100, image `vllm-0.27.1-2404`, model
  `RedHatAI/Qwen3.8-27B-INT4` (18 GiB weights), 128k context, FP8 KV cache, tool parser `qwen3_coder`, reasoning
  parser `qwen3`. Model stored in `/hyperai/home/models/` (persists). HyperAI SSH gateway: `ssh.hyper.ai:<port>`,
  the port changes per execution; key auth works.
- HyperAI: `proxy-on` points to a dead host — use `proxy-off` and unset proxy variables. Hugging Face downloads can
  slow down; `HF_ENDPOINT=https://hf-mirror.com` is the fallback. RTX 5090 shows "HyperAI Pro"; GPUs are often
  "FULL LOAD". Idle auto-shutdown: 30 min, only with CPU < 2 % and the JupyterLab tab closed.
- Gateway (LiteLLM v1.108.7-lts, no DB): ~550 MB idle, ~610 MB after requests (limit 1 GB), ~25 s start on 1 CPU.
  Without a DB, only the master key exists; per-client keys are enforced by Caddy (`header_regexp`, one regex).
- Pitfalls already fixed: Caddy `header` matcher takes one value per line (multi-key broke); Caddy < 2.8 needs
  `wrap json` in the log filter; Ubuntu's default awk is mawk (no `{n,m}` intervals); the reasoning model needs
  max_tokens ≥ ~300 or the answer is empty.

## API-first architecture (2026-11-14, docs/ARCHITECTURE.md)

Inference goes through `autopilot/app/router.py`: public names (vellur-coder/chat/max) → ordered targets
(`provider:model` OpenAI-compatible APIs, or `gpu`). Keys are write-only on the server. Usage and cost are recorded per
request; paid targets obey the monthly budget; paid fallback is opt-in. HyperAI is optional, not the foundation.
Workspace (chat with history, models, costs, agent) lives in `workspace.py` + the React app (`frontend/`, built by CI into `static/react/`), all behind the
existing login. Coding agent: `agent.py` (controller, keeps the GitHub token) + `agent/` (isolated OpenCode runner).
Agent design, event log, outcomes and the failed-test investigation: `docs/AGENT.md`. Context summaries: the runner's check ledger `.nova/checks.md` + NOVA's compaction prompt (task 61; `repeated_checks`/`masked_checks` in reports). A task's `state` is the process
state; `outcome` is the judged result. Never report `completed` from an exit code alone.
**`app/auth.py` and the login/change-password forms are frozen by the owner** (tests/test_auth_frozen.py): do not
change them without explicit approval. No automatic request-type routing (no measured benefit yet).

## GPU Autopilot (autopilot/, docs/AUTOPILOT.md)

FastAPI + SQLite controller in its own container (profile `autopilot`, 512 MB). LiteLLM's `vellur-coder` points to its
inference proxy `gpu-backend:8000`; it ensures a GPU (start/attach, hold the request), streams, counts activity, and a
watchdog handles idle / session limit / budget / unverified stops / orphans / billing sync. Providers: HyperAI
**assisted** (no documented start/stop API — do not invent one), Vast.ai automated (endpoints copied from the official
`vastai` SDK 1.11.0; untested with a real account), mock for tests. DRY RUN unless `AUTOPILOT_LIVE=1`
(`sudo vac autopilot live on`). Dashboard: public read-only view (page + /autopilot/api/public/*, redacted); controls behind an in-page login
(app/auth.py: PBKDF2 hash, cookie sessions, forced change of the temporary password, throttling) + CSRF header.
The X-Vellur-Admin secret header is for local `vac` only; Caddy strips it from internet requests. No basic auth.
Tests: `cd autopilot && pytest -q` (no network: guarded). Never let tests reach a real provider.

## Open work (priority order)

1. Owner runs `deploy-from-pc.ps1` (installs Autopilot in dry run; prints the dashboard password once), rotates the
   vLLM key, creates `vellur.env` on HyperAI. First real Autopilot test: attach a HyperAI workspace from the dashboard.
2. Test OpenCode end to end with the real model (tool calling: create/edit a file).
3. Check whether the `bayes` CLI or an official HyperAI API can start/stop workspaces; if yes, make
   `providers/hyperai.py` automated. Vast.ai: first live rental test once the owner adds a key and approves.
4. Verify `gpu/autostart.sh` (`/hyperai/home/dependencies.sh`) on a workspace.
5. Decide Open WebUI on the 4 GB VPS (`sudo vac ui enable` checks RAM) vs. a lighter chat UI.
6. Add CI for this folder (shellcheck, `bash -n`, compose config, Caddy validate on 2.6/2.8/latest, stub e2e).

## Working on VELLUR from inside VELLUR (self-development)

- You work on a copy of this repository in an isolated workspace. The live server changes only when the owner
  publishes to `main` and then approves that exact version in the dashboard (Activity → VELLUR version), or has
  switched on "Install new versions automatically" there (owner decision 2026-12-05); the server installs it only if
  the `tests` workflow passed for that commit, never while an agent task runs, and restores the previous release on failure.
  You cannot install anything and must not try to.
- Live preview: `.vellur/preview.json` starts `dev/preview.sh`, which runs the real dashboard from your checkout with
  an empty demo database (`dev/preview_server.py`, never installed on the server). The frontend is the React app in
  `frontend/` (Vite + Carbon, `npm run build` writes `autopilot/app/static/react/`); the preview proxy serves it.
  After editing frontend sources run `cd frontend && npm run build`, then reload. Python changes need the preview
  process restarted (the owner's Reload button does not restart it; say so in your report).
- Tests: `bash dev/test.sh` (the whole suite, the same as CI). Run it before reporting. Frontend: `cd frontend &&
  npm run typecheck`, `npx playwright test` (e2e against the preview, needs `dockerd`-free ports 4173/4180/5173).
- Frozen: `autopilot/app/auth.py` and its `/autopilot/api/auth` routes (`tests/test_auth_frozen.py` fails if they
  change). Keep `localStorage` out of the dashboard (a test checks it).
- The dashboard is React-only (commit 39ec9fe): `/autopilot/` serves `static/react/`; the legacy one-file
  `dashboard.html` was retired (preserved on the GitHub branch `archive/legacy-dashboard`, commit 0c7fbd3; never served or built).
  Writes from the UI go through `x-vellur-request: 1` (CSRF) + session cookie; no new cross-origin routes.

## NOVA (2026-11-16, docs/NOVA.md)

The product's visible name is the temporary codename **NOVA** (React app title); technical
identifiers stay `vellur` (domain, paths, cookies, model ids, headers, repository). The conversation view is the
workspace: modes Discover / Build / Review / Ship over one linked task (`#modeBar`, `#stage`). Release status comes
from `Release.delivery()` (`GET /autopilot/api/agent/tasks/{id}/delivery`): task record, GitHub and the installer's
report; unconfirmed stages are `unknown`, never done. `docs/NOVA.md` lists implemented vs proposed (event ledger,
cost ledger, router modes, Knowledge are NOT built). Browser journey: `node dev/workspace-smoke.cjs`.

## Task recovery (2026-11-16, docs/RECOVERY.md)

A controller restart no longer kills agent tasks: `AgentManager.recover()` re-attaches to a run that is still going,
collects one that ended, or resumes the same OpenCode session automatically (max 2, budget/workspace checked);
publications in progress are paused for the owner. Model tokens persist as hashes; the runner saves the session id at
once. Restart diagnostics: `app/health.py` (boot records clean/unclean + memory), `/autopilot/api/diagnostics/restarts`.
Failure injection with the real runner process: `tests/test_recovery_integration.py`. Root cause of the 2026-11-16
incident is NOT confirmed yet (server logs needed).

## Design system (owner decision 2026-11-16, docs/CARBON.md)

Use **IBM Carbon** (github.com/carbon-design-system/carbon) as the interaction/layout reference from now on, implemented in the React app with `@carbon/react` (`frontend/src/components/AppShell.tsx`). React is the only
supported frontend; there is no classic-dashboard fallback. Rollback: approve an older release in Activity → NOVA
version, or restore files from the branch `archive/legacy-dashboard`. Earlier pattern notes: docs/ASTRYX.md.

## Themes (2026-11-16, docs/THEMES.md)

Ten themes (six NOVA + Carbon White/G10/G90/G100), each a full Carbon token set generated by `dev/build_themes.cjs`
into `static/carbon/nova-themes.css`. Theme Studio dialog (`#themeDlg`), first-paint boot script in `<head>`
(`<script data-theme-boot>`), cookie `nova_theme` + server setting `ui_theme`. Never hard-code colours: use `--cds-*`
tokens or `--nova-accent`.

## 3D Studio (handover: docs/agent-handover/3d-studio-ui.md)

Any task that touches 3D Studio (`autopilot/app/static/3d/`, `studio3d.py`, `glb_builder.py`) starts by reading
`docs/agent-handover/3d-studio-ui.md`: verified architecture, API/scene contracts, element ids and messages to keep,
what works and what is broken, and the acceptance checklist. Precision Studio was removed (2026-11-16).

## Experience 3.0: shell, materials, workspace (2026-11-29, docs/EXPERIENCE-3.md)

- Shell: own floating rail + top bar (desktop/tablet) and tab bar + sheets (phones) in `components/AppShell.tsx`;
  Carbon Header/SideNav are no longer used. Add destinations to `NAV` there (rail, More sheet and palette use it).
- Design system: `styles/nova.css` (tokens `--n-*`, surface roles `.n-rail/.n-panel/.n-tile/.n-control/.n-quiet`,
  primitives `n-btn/n-chip/n-seg/n-row/n-tabs`). New UI uses these; never per-card effects or hard-coded colours.
- Materials/accent: `material.tsx` (cookie `nova_material`, setting `ui_material`); themes stay in `theme.tsx`.
- Shared live data: `live.tsx` (status + agent tasks, 30 s while visible). Hand-offs between screens: `handoff.ts`
  (memory only). Attention model: `attention.ts` (+ setting `ui_attention_ack`).
- Agent task page = unified workspace (tabs Overview/Activity/Changes/Preview/Delivery). Keep `data-testid="agent-feed"`,
  `#task-prompt`, `#task-repo`, `#task-follow`, `#nova-chat-input`, `.nova-conv`, `.nova-message.is-*` (tests use them).
- Long histories (2026-12-06, after iPhone Safari crashed on a long task): task pages load only the newest events
  (`GET …/events?tail=200`, older pages with `before=`), keep at most 800 in memory and render 120 rows (anchored while
  the owner reads). Never render or poll the whole history; polling pauses while the page is hidden. The `NowStatus`
  banner (`data-testid="now-status"`, views/agent/NowStatus.tsx) says what runs now, for how long, and whether it finished.

## Reformation programme (2026-11-30, docs/NOVA-REFORMATION.md — read it first)

- Tickets (`app/tickets.py`, `/autopilot/api/tickets`) are the unit of work; agent tasks are executions linked through
  `ticket_runs`. Move ticket status only through `Tickets._move` (validated transitions + history); never write
  `tickets.status` directly. Revisions continue the same session via `AgentManager.message` when possible.
- UI: Service Desk `#/desk` (list, `desk/new`, `desk/<id>` workspace) in `views/ServiceDeskView.tsx`, reusing the
  execution components exported from `views/AgentView.tsx` (`useTaskData`, `Overview`, `ActivityFeed`, …).
- Wallet & Usage `#/wallet` (`app/billing.py`, OpenRouter official endpoints only, never purchases).
- Navigation (owner decision 2026-12-03): only **Service Desk (requests), Chat, 3D Studio** + one **Settings** entry.
  Administration (AI Models, Wallet & Usage, System & versions, Agent tools, Agent memory, Theme Studio) is reached
  from Settings (`ADMIN` in `AppShell.tsx`) and the command palette. Home, Projects, Music Studio, Mission Control and
  the executions list were removed (UI, and the Music/Mission backends); their routes alias to the Service Desk.
  Execution pages (`#/agent/<id>`) stay, opened from a request. Do not add new top-level destinations without the owner.
- New request offers **New repository…**: `POST /autopilot/api/agent/repos` creates it (private by default, with a
  README) in the token owner's GitHub account before the request is created.

## REA application analysis (2026-12-03, docs/REA.md — read it first)

- REA (`rea-agents` 6.9.0, MIT) is installed only in the agent image and runs as a **local stdio MCP server per task**
  (`agent/nova-rea-mcp`), registered in the task's `opencode.json` only when the task meta has `tools: ["rea"]`.
  Never add an HTTP endpoint for it, never install it on the VPS host, never run install scripts (`--ignore-scripts`).
- Offered tools = static allowlist ∩ REA's installed catalog (`REA_STATIC_ALLOW`); dynamic/process/build tools are
  denied (`REA_DYNAMIC_TOOLS`, `REA_NEVER`). Web analysis needs setting `agent_tools_rea_web` + the per-request checkbox.
- Analysis requests (ticket type `analysis`) need a target and the owner's authorization; the controller refuses
  otherwise. Evidence goes to `.nova/evidence/` (never published) and is shown in the Evidence tab; observed/recovered
  findings must cite REA output. Implementations must be original.
- Proof of the MCP path: `python3 dev/rea_e2e.py` (real runner + OpenCode + REA, scripted model). Tests:
  `autopilot/tests/test_rea.py`, `frontend/e2e/rea.spec.ts`.

## Quality gate (2026-12-03, docs/QUALITY.md — read it first)

- A task's `completed` needs the agent's claim **and** NOVA's verification. After a normal run the runner collects
  trusted facts (`POST /tasks/{id}/verify`: cited files, todo list, syntax, the project's tests, `agent/nova-browser-check`
  in headless Chromium on the preview); `app/quality.py: judge` decides `verified | unverified | failed`. Never let
  the agent's own report or a developer-generated test report count as verified evidence.
- Checklist: extracted deterministically from the request (no model call), stored per task, revisions add `R{n}`
  (mandatory). Never weaken mandatory criteria.
- Corrections: same OpenCode session, `agent_quality_corrections` (default 2, hard cap 4), request + monthly budget.
  Missing browser or tests that cannot run are blockers (`unverified`), never corrected or passed.
- Browser tooling is pinned in `agent/Dockerfile`: `@playwright/cli` 0.1.25 (agent skill `playwright-cli`), the
  same playwright-core for NOVA's scripts, axe-core 4.14.1. No Playwright MCP, no extra OpenCode plugins
  (todo-enforcer/yaml-hooks were tested and rejected). Nothing is exposed outside the agent container.
- Proof with real processes: `python3 dev/quality_e2e.py` (scripted model). Tests: `autopilot/tests/test_quality.py`.
  UI: Verification card in the task Overview; Settings → Agent tools → Browser verification (Run browser check).

## Workflow & design intelligence (2026-12-04, docs/intelligence/ — read REPORT.md first)

- `app/workflow.py` classifies each request deterministically (no model call) using `app/intelligence/workflow.json`.
  - It picks a class (analysis/research/infrastructure/bugfix/redesign/new_app/visual_3d/simple/feature), adds the
    visual (small/full) and large modifiers, and chooses stages and skills.
  - It adds one short "NOVA workflow for this task" section to the first prompt.
  - The `docs/intelligence/*.json` copies must stay identical (a test checks this).
- Skills are native OpenCode skills in `agent/skills/`:
  - vendored unchanged with their licences: Superpowers ×4, Anthropic frontend-design, UI/UX Pro Max (sources in
    `agent/skills/THIRD_PARTY.md`);
  - plus NOVA's own `nova-design`.
  - The runner exposes only the chosen ones, through a per-task folder of links (`task_skills_dir`).
  - Never add a bootstrap skill that loads on every message, subagent skills, or MCP servers where a CLI suffices.
- Run rules: nobody answers questions during a run (write assumptions down); after three failed fixes stop with
  `STATUS: BLOCKED`; plans go to `.nova/plan.md`, executed inline.
- Design: DESIGN.md (google-labs-code/design.md format) and PRODUCT.md live in the project and are published with the
  change. Impeccable's detector (`impeccable@4.13.2`, telemetry off) runs in the quality gate on changed interface
  files as an **advisory** check. Never make it mandatory, and never present a detector result or an agent's look at a
  screenshot as acceptance.
- Settings: `agent_workflow_intelligence` and `agent_design_intelligence` (default on). Off sends the previous prompt
  and payload. Tests: `autopilot/tests/test_workflow.py`. Real-process proof: `python3 dev/workflow_e2e.py`.

## Universal operability (2026-12-04, docs/intelligence/OPERABILITY.md — read it first)

- Engineering philosophy (permanent): reuse first — project code, then mature open-source libraries and platform APIs,
  then deterministic tools; new code only for what is missing. Extend NOVA's existing gate, skills and classifier;
  never add another browser engine, scanner or test framework.
- Every browser check activates each visible control (click on desktop, tap on the phone) and observes a real effect;
  exports must produce a valid file. A click is not proof. `agent/nova-browser-check` (Playwright, already installed).
- `workflow.operability(...)` picks the profile by scope: baseline (1440×900 + 390×844) or the full 6-viewport matrix;
  viewport apps (3D, canvas, editor, map…) add workspace, panels, orientation and touch checks. Backend tasks get none.
- Significant new visual apps get mandatory "NOVA standard" operability criteria (`qa.add_standard_criteria`).
- The agent may declare control outcomes in `.nova/controls.json`; NOVA executes them itself (never evidence).
- Missing evidence is never a pass: a check that could not run makes criteria `unverified` (no correction).
- Input integrity (2026-12-08): for viewport apps `nova-browser-check` keeps the gesture frames and judges direction
  (a right drag then an equal left drag must return), settling after release (no stuck pointer), recovery after a
  cancelled gesture, and that a single drag works after a two-finger gesture. It is the `input_integrity` check and a
  `need` of the phone-workspace criterion; the camera/multi-input rules live in `agent/skills/nova-operability`.
- Emulated devices only (Chromium); never claim real-device or WebKit verification. Tests:
  `autopilot/tests/test_operability.py` (regression pages in `tests/fixtures/operability/`, real browser).

## NOVA Project Console: native Xbox games (2026-12-04, docs/XBOX.md — read it first)

- Request type **Xbox game** (ticket type `xbox`, workflow class `xbox_game`, skill `agent/skills/nova-xbox-game`).
  Games are native UWP/D3D11 executables for an Xbox in Developer Mode: never a browser, WebView, streaming or PC build.
- Build: `agent/nova-xbox` (init/test/build/audit/doctor) with llvm-mingw (pinned + SHA-256 in `agent/Dockerfile` and CI),
  the shared kit `agent/xbox/kit/` and templates in `agent/xbox/games/` (FIRST CONTACT). Packaging/validation/signing:
  openappx 0.7.0. Do not introduce a custom engine beyond the kit, and never accept the Microsoft SDK licence for the owner.
- Controller `app/xbox.py`: builds, signing certificate (private key only in `data/xbox/signing`, mode 600), home relay
  pairing (one-time code, hashed bearer token), deploy/launch/stop/screenshot/diagnose jobs. The console is reached only
  through the relay on a PC in the owner's home (`static/xbox-relay/`); Device Portal credentials stay on that PC (DPAPI)
  and never reach NOVA, prompts, logs or the browser. Never expose the Device Portal publicly or switch console modes.
- Eight separate states; never infer one from another. `launched` needs the relay's process check. `hardware_verified`
  and `owner_accepted` are set only by the owner. A build or package validation never proves it runs on the console.
- Never uninstall apps or delete saved data on the console. Tests: `autopilot/tests/test_xbox.py`,
  `test_xbox_relay.py` (mock Device Portal); the real native build runs in CI (`NOVA_XBOX_REQUIRED=1`).

## Native 3D engine for Xbox (2026-12-04, docs/XBOX-ENGINES.md — read it first)

- Two engines (`"engine"` in nova-xbox.json): `godot3` = Godot 3.6-stable (MIT; the last release with official UWP
  templates), exported by the Linux headless editor, for models/textures/audio/physics; `kit` (default) = the
  lightweight D3D11 kit, kept unchanged. Template `agent/xbox/games/proving-ground` (Kenney CC0 assets) shows every
  capability with headless tests (`nova-xbox test`).
- Godot and its UWP templates are pinned in `agent/xbox/engines/godot3/engine.json` and installed by its `fetch.py`
  (agent image `AGENT_GODOT=1`, CI). Never fetch another version without updating the pins.
- Godot packages use application id `App` and depend on `Microsoft.VCLibs.140.00`; the PE audit allows the VC++ UWP
  runtime only when the manifest declares it. Native code goes in GDNative C (llvm-mingw); games keep a GDScript
  fallback and show which one runs.
- Game Engine Registry: `autopilot/app/intelligence/engines.json` (identical docs copy) + `app/engines.py` (live
  evidence from xbox_builds), injected into Xbox prompts, `GET /autopilot/api/xbox/engines`, Settings → Xbox console.
  Never write `hardware_verified` into the JSON: it only comes from the owner confirming a launched build.
- Tests: `autopilot/tests/test_xbox_engines.py` (real Godot export in CI with `NOVA_GODOT_REQUIRED=1`).


## GAMECRAFT: playable, verified Godot games (2026-12-05, docs/GAMECRAFT.md — read it first)

- Rendered playtest: `nova-xbox playtest` plays Godot 3.6 games under Xvfb (X11 runtime pinned in engine.json, never
  packaged) with a virtual controller; gate checks `xbox_playtest` (mandatory), `xbox_visual` (advisory greybox flag).
  A software-rendered Linux run never proves anything about the console.
- Assets: `agent/nova-assets` + curated CC0 index `agent/xbox/assets/index.json` (SHA-256 pins, licence evidence,
  `rejected` list). Import writes `assets.lock.json` + a CREDITS.md block; `nova-assets check` becomes `xbox_assets`.
  Add a pack only after hashing the exact archive and reading its licence; never add non-CC0 licences silently.
- Gameplay catalog + lessons: `app/intelligence/gamecraft.json` (identical docs copy). Lessons are seeded into
  Knowledge (`Known Issues`, tag `gamecraft`, status implemented — never decided); `app/gamecraft.py` injects the
  matching ones into Xbox prompts only. Skill `agent/skills/nova-gamecraft` (Godot 3 library from NEXUS, keep it
  project-independent and Godot 3 only).
- Xbox requests may compose REA (`tickets.py REA_COMPOSABLE`), with the same target + authorization rules.
- Transfer evaluation: `GET /autopilot/api/xbox/evaluation/{task}` (scores verified facts only). Tests:
  `test_xbox_playtest.py`, `test_assets.py`, `test_gamecraft.py`.

## Game feel & runtime integrity (2026-12-05, docs/GAME-FEEL.md — read it first)

- Skill `agent/skills/nova-game-feel` (Godot 3.6 `fps_motor.gd`, `audio.gd`, `integrity_monitor.gd`, soak template),
  added to Xbox game requests by keyword (`workflow.contextual_skills`). Integrity before polish; measure, then fix.
- Lessons in `gamecraft.json` need all eight verified fields (symptom, cause, wrong assumption, pattern, source,
  regression test, engine, numeric evidence). Never store a hypothesis as a lesson.
- The playtest samples integrity every physics frame (below floor, camera in solids, eye height, stacked sounds);
  `xbox_runtime_integrity` is mandatory once a player is measured, a warning otherwise. No artificial reset may hide a
  defect: out-of-bounds rescues are counted and tests require zero.
- `nova-assets audio` (ffmpeg) measures files; `xbox_audio` is advisory, never a judgement of the mix.
- Godot exports include `*.json` by default (`DEFAULT_GODOT_INCLUDE`). Evaluation adds a separate `game_feel` block.
  Tests: `autopilot/tests/test_game_feel.py`.

## Live Game Studio (2026-12-06, docs/LIVE-GAME-STUDIO.md — read it first)

- Godot 3.6 Xbox requests also get a **browser build of the same project** (`nova-xbox web`, the official
  `webassembly_release.zip` pinned in `engines/godot3/engine.json`). The runner ships it as `web.zip`
  (`GET /tasks/{id}/xbox-web`), the controller unpacks flat known files only into `data/xbox/builds/<id>/web`.
  Never a JavaScript re-creation of a game.
- The game is agent-written code: it is served only under `/autopilot/live/<12-hour token>/` with
  `CSP: sandbox allow-scripts allow-pointer-lock` (opaque origin: no cookies, API or storage). Never add
  `allow-same-origin`, never serve game files from an authenticated route, and talk to the frame only with `postMessage`
  (`nova-live.js` command list; check `event.source` on both sides).
- Bridge files live in `agent/xbox/engines/godot3/live/` and are added to the browser build only. They include the
  Godot 3.6 web trigger fix: LT/RT are mapped as a6/a7 and rescaled. Keep the buffers bounded (30 s clip, 40 MB) and
  in memory.
- UI: `#/live/<build>` (`views/LiveView.tsx`, `views/live/`), opened from the Xbox card; not a top-level destination.
  Touch-controller settings go in the cookie `nova_pad`. Feedback goes to `POST /tickets/{id}/revise` with attachments
  and deterministic text (no AI call during capture).
- States stay separate: a browser build or the owner playing it never touches the Xbox stages. Capability levels for it
  are `live_runtime` / `live_levels` in `app/intelligence/engines.json`.
- Xbox-first: relay 1.2.0 has a read-only `probe` action (GET only, whitelisted facts). Remote Play, open-source
  clients, Dev Mode Companion and Direct Connect in Developer Mode are **unverified** until the owner runs the console
  tests in the doc. Never buy hardware or rent GPUs for streaming without the owner.
- Flax: evaluated, not integrated (docs/FLAX.md: Xbox only through the GDK).
- Tests: `autopilot/tests/test_live.py` (real engine in CI), `frontend/e2e/live.spec.ts` (preview stub
  `dev/live-demo`). Agent idle time: `GET /autopilot/api/agent/tasks/{id}/timing` (`app/timing.py`).

## Runtime Integrity (PROJECT GAMECRAFT, 2026-12-06, docs/RUNTIME-INTEGRITY.md — read it first)

- Running ≠ healthy. `agent/nova-webcheck` plays every real browser build in Live Game's own sandboxed frame (menu
  idle, gameplay, pause, background, controller reconnect), aggregates errors by signature/rate/phase plus the game's
  telemetry, and the gate's mandatory `web_runtime_health` fails storms, recurring errors, growth, NaN and hangs.
  A check that could not run is `unavailable`, never a pass. Browser evidence only.
- Live Game health (`views/live/health.ts`): status chip with health states, diagnostics panel, "send these errors
  in a revision". Never suppress or filter errors to make a game look healthy; fix their cause.
- `FRAME_SANDBOX`/`FRAME_ALLOW` in nova-webcheck must equal LiveView's frame (a test checks it).
- Godot 3.6 API knowledge (docs/GODOT-API.md): `nova-xbox api check|show|find|index` over the pinned engine's own
  ClassDB (`engines/godot3/api/godot-3.6-api.json.gz`, regenerated by `api index`, CI `--verify`). `nova-xbox test`
  runs the check first. Every Godot 4 rule must fail Godot 3.6's own `--check-only` (test_godot_api.py); keep the
  shipped templates and skills at zero problems. Lessons carry a `scope` (universal | godot3).
  After the import, `nova-xbox test` runs every script through the engine's parser (`nova_parse.gd`, stage `parse`)
  so a parse error stops the run instead of hanging the tests; names shadowing engine classes are reported statically.

## Unity route for Xbox games (2026-12-06, docs/UNITY.md — read it first)

- Third engine `unity6` (Unity 6.3 LTS 6000.3.10f1), chosen when a request names Unity. Godot 3.6 and the kit stay unchanged.
- Unity never runs on the VPS or in the agent container. The game repository's own workflow
  (`.github/workflows/nova-unity.yml`, written by `agent/nova-unity`) builds on GitHub Actions:
  - Linux runner: EditMode/PlayMode tests and WebGL;
  - Windows runner: UWP and msbuild (game-ci actions and images pinned in `agent/unity/unity.json`).
- `app/unity.py` (`UnityCI`) pushes a task to `nova-ci/web|xbox/task-<id>` and reads jobs, errors, NUnit XML and
  artifacts. It hands the browser build and the unsigned package to the runner (`PUT /tasks/{id}/xbox-web|xbox-package`);
  `app/xbox.py` re-signs the package.
- The Unity licence is the owner's (Unity Personal); never accept it for them.
  - It is stored write-only (Settings → Xbox console → Unity licence, `/autopilot/api/xbox/unity`).
  - NOVA writes the repository secrets sealed with PyNaCl. Without a licence, `unity_ci` is `unavailable`, never passed.
- Agents use skill `nova-unity-game`: C# only, world built from code, Input System, `nova-unity check` until ok.
  - Do not hand-write scenes, prefabs or .meta files.
  - Kit files (`Assets/Nova`, WebGL template) are byte-checked; refresh them with `nova-unity adopt`.
- No Unity build has run yet: never mark a `unity6` capability `build_verified` before a real green run, and never
  `hardware_verified` (owner only).
- Tests: `autopilot/tests/test_unity.py` (mocked GitHub; CI sets `NOVA_UNITY_REQUIRED=1` for tree-sitter + actionlint).

## NOVA Game Studio (2026-12-07, docs/GAME-STUDIO.md — read it first)

- Settings → Game Studio (`#/gamestudio`, `views/gamestudio/`), controller `app/gamestudio.py` (tables `gs_*`), Unity side
  `agent/unity/kit/Assets/Nova/{Runtime/NovaId,NovaProps,NovaStudioState, Studio/*}`. Edits are applied live in the
  game's WebGL build through the bridge, then recorded as operations; no AI and no CI per edit.
- Saved state `Assets/Resources/nova-studio.json` (always protected; agents never edit it) is applied by every build. Save
  is one fast-forward commit; conflicts answer 409. Protection categories are enforced on live edits (423) and on agent
  change sets (`agent.studio_guard` at publish and before the Unity CI push).
- `Nova.Studio` (edit tools) excludes WSA: dev tools never reach the Xbox package. Editable values are explicit
  (`[NovaTunable]` or `nova-studio-defs.json` members).
- Asset Library: `app/intelligence/studio-assets.json` (CC0 only, licence and hash pinned via nova-assets'
  `agent/xbox/assets/index.json`), imported on demand per asset by the runner (`/tools/assets/import`). Never add an
  asset without a verified licence file or a stable, hashable download.
- CI efficiency: browser builds are reused when only `nova-studio.json` changed; `unity.classify` sorts failures into
  compile/tests/infrastructure; infrastructure is re-run once, then a blocker (never a correction).
- Tests: `autopilot/tests/test_gamestudio.py`, `frontend/e2e/gamestudio.spec.ts` (against `dev/studio-demo`, a stub, not
  Unity), the Unity starter's `StudioTests` in GitHub Actions.
- Live Director (`app/director.py`, `Director.tsx`, relay 1.4.0): Game/Scene captures, short recordings, timeline,
  notes pinned on captures to the agent, `agent/nova-director` (capture | notes). Built on the native host and uloop
  only (screenshot, record-video, control-play-mode); never add remote desktop, continuous capture, unity-mcp or model
  image analysis. Automatic and agent captures are owner switches (off by default); notes never bypass `agent.message`.
- Playing (relay 1.5.0): never interrupt the owner's Play Mode (relay refuses checkout/compile/try while playing;
  director defers captures). Live values: `NovaEditorLink` file IPC `Library/NovaLive/` (no ports), one router call
  restricted to indexed tunables, values validated/clamped; Keep → `studio.apply`, Undo → previous values.
  Owner controls: Start game (`unity_start`), Stop, Close Unity (`unity_close`: graceful taskkill of the verified
  Unity.exe pid only, never /F). Keep these three as the primary buttons; technical host actions stay folded.
- Agent playtests (relay 1.6.0, docs/GAME-STUDIO.md "Agent playtests"): `nova-director playtest` → `unity_playtest`
  on the approved `nova-dev/task-<id>` commit only (owner switch "Autonomous mode", 12/hour, never while playing).
  Kit NovaMetrics/NovaPlaytest/NovaBot; targets `nova-game.json` (`app/gametargets.py`, identical copy in
  nova-director). NOVA's gate judges only its own PC playtest (`pc_playtest`, `game_targets`); missing PC with declared
  targets is `unverified`. Skills `nova-unity-playtest/-ragdoll/-combat/-sandbox/-look`; captures seen by a vision
  model are advisory.
- Presentation standard (owner decision 2026-12-07, "no more sketches"): new Unity games (or requests about the
  look) get a mandatory criterion + check `unity_presentation` (runner `look_facts`: ≥ 3 imported models, one
  character, nova-assets ledger; primitives counted). Exempt only when the request asks for a prototype/greybox.
- Third-person template (owner decision 2026-12-07, instead of Unity Starter Assets): `nova-unity init . --name N
  --template third-person` starts new Unity games from an animated CC0 Humanoid, Cinemachine camera, Xbox controls and
  CC0 props (`agent/unity/templates/third-person/`, kit `NovaHumanoidImport`). Only CC0 models and Unity packages.
- Native-first (2026-12-07): the primary editing route is the real Unity Editor on the owner's PC (`app/devhost.py` +
  relay module `static/xbox-relay/nova_unity_host.py`, Unity CLI Loop, Sunshine/Moonlight); WebGL is an optional export.
  Fixed actions only, fail closed (owner authorisation + `unity-setup` + non-admin), agent changes only as approved
  `nova-dev/task-<id>` commits (no Actions run). Never add a free-form command or `execute-dynamic-code` to the relay.

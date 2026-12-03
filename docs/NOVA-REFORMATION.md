# NOVA Reformation — programme ledger

Durable record of the Reformation programme (owner brief of 2026-11-30). Any agent continuing the work reads this first,
then `AGENTS.md`. Keep it short and factual; update it in the same commit as the work it describes.

## Status by phase

| Phase | State | Delivered |
| --- | --- | --- |
| 0 Discovery & decisions | **done (this run)** | Inventory, resource limits, integration decisions below |
| 1 Platform recovery | **partial** | Earlier: OOM (agent 3.5 GB), stale "still finishing" jobs, merged-PR reuse, React build delivery, browser in agent image. Open: Live Preview reconstruction (see backlog) |
| 2 Service Management | **foundation done (this run)** | Tickets, validated lifecycle, revisions on the same session, retry, accept/close/reopen/cancel, comments, budget guard, migration of old tasks, Service Desk, New Request, ticket workspace |
| 3 Unified AI management | **partial (this run)** | Wallet & Usage with OpenRouter balance + key usage (official API), spend by request, budget ledger. Open: model profiles UI, provider health page consolidation |
| 4 Creative platform | not started | 3D Studio repair, scene persistence, Blender — backlog |
| 5 Product experience | **largely done** | Experience 3.0 (shell, materials, Mission Control, chat, Theme Studio) + this run's intent-based navigation |
| 6 Integration & validation | per unit | Tests below; no real-device or production validation |

## Feature inventory (verified in the staging preview unless noted)

| Feature | State | Notes |
| --- | --- | --- |
| Login / password change | operational | frozen (`auth.py`) |
| Home (Mission Control) | **removed (2026-12-03)** | owner decision: NOVA keeps Requests, Chat, 3D Studio; `#/home` opens the Service Desk |
| Service Desk (requests) | **new, operational** | `tickets.py`, `ServiceDeskView.tsx` |
| Agent executions | operational | `#/agent` kept as "Executions"; tickets wrap them |
| Live Preview | **partial** | runner static/dev preview + iframe; no readiness states, console or custom viewport yet |
| Agent screenshots | operational in image | needs `AGENT_BROWSER=1` image (default since #29) |
| Delivery (PR / push / install) | operational | inside ticket and execution "Delivery" tabs |
| Chat | operational | "Create request from conversation" |
| Projects | **removed (2026-12-03)** | repositories are chosen (or created: "New repository…") in New request |
| Wallet & Usage | **new** | OpenRouter balance only where the key allows; other providers: own usage records |
| REA application analysis | **new (2026-12-03)** | `docs/REA.md`: App analysis requests, Evidence tab, Tools → Agent tools; MCP path verified with real processes and a scripted model, not with a real LLM or on the server |
| AI Models / routing | operational | unchanged screen, new styling |
| Infrastructure (GPU, versions, activity, objectives) | operational | grouped under `#/infra`; old routes alias |
| 3D Studio | **unreliable / basic** | iframe of the older studio; see backlog |
| Music Studio | **removed (2026-12-03)** | UI and backend deleted; its tables stay on disk untouched |
| Library (project memory) | operational, moved | now "Agent memory" under Settings |
| Mission Control / Objectives | **removed (2026-12-03)** | UI and backend deleted; tables stay on disk untouched |
| Theme Studio / materials | operational | Experience 3.0 |

## Architecture decisions (this run)

- **Tickets are a thin durable layer over the existing runtime**, not a new runtime. `AgentManager` tasks remain the
  execution unit; `ticket_runs` links them (`mode`: new / continued / transferred / retry / migrated). Revisions use
  `AgentManager.message` (same OpenCode session and workspace) when the last execution has a session; otherwise a new
  execution receives the objective, previous outcome and feedback ("transferred" — never claimed as continuity).
- **Status = stored + reconciled.** Owner transitions are validated against `TRANSITIONS` with compare-and-set updates
  and a persistent `ticket_events` history. Execution state is reconciled on read (run ended → ready_for_review or
  waiting_input); owner decisions (resolved/closed/cancelled) are never overwritten. A failed run never fails a ticket.
- **Migration is additive**: old tasks get one ticket each (`legacy=1`); the `tasks` table is untouched. Rollback =
  ignore/drop the three new tables; no data is lost.
- **Agent profiles** (development, research, creative, 3d, infrastructure, review) differ by default model and by
  explicit instructions in the prompt. They are not separate runtimes; the UI says "agent" only as a profile label.
- **Billing**: OpenRouter `GET /api/v1/credits` and `GET /api/v1/key` with the stored key, server side, cached 120 s.
  No purchase/top-up automation (not offered safely; payment stays on openrouter.ai). Low-credit warning below $5.
- **Navigation (revised 2026-12-03 by the owner)**: Service Desk · Chat · 3D Studio, plus Settings, which links the
  administration pages (AI Models, Wallet & Usage, System & versions, Agent tools, Agent memory, Theme Studio).
  Removed screens' routes (`#/home`, `#/project`, `#/music`, `#/mission`, `#/agent`) open the Service Desk.

## Open-source research (decisions)

Licences and footprints are from maintainers' published information as known at the time of writing; re-verify the
current licence and release before adding any dependency.

| Candidate | Decision | Why |
| --- | --- | --- |
| OpenHands / Agent SDK (MIT core) | **not adopted now**; evaluate as optional backend later | NOVA's OpenCode runner works and recovers; OpenHands' sandbox runtime adds a multi-GB Docker runtime on a 4–8 GB VPS. Reuse ideas: event model, condensed history |
| OpenCode (MIT) | **keep** | sessions + continuation already used by revisions; prefer its server API over wrappers when extending |
| Plane / Zammad / FreeScout (AGPL-3.0) | **reference only** | ticket lifecycle/UX patterns; AGPL + heavy stacks (Postgres/Redis/Elasticsearch) unsuitable to embed |
| LiteLLM (MIT, enterprise dir separate) | **keep as gateway**; no second router | NOVA's router owns policy/budget; LiteLLM stays the OpenAI-compatible edge |
| Langfuse (MIT core) | **deferred** | needs Postgres + ClickHouse; NOVA's usage table already attributes cost per execution/ticket |
| REA / `rea-agents` (MIT) | **adopted, optional** | pinned 6.9.0 in the agent image, local stdio MCP per analysis task, static families by default (docs/REA.md) |
| Playwright / Playwright MCP (Apache-2.0) | **keep / extend** | already in the agent image and e2e; MCP is the path for agent browser control (backlog) |
| noVNC (MPL-2.0) / Guacamole (Apache-2.0) | **deferred, on-demand only** | only for Blender GUI sessions; never for web previews |
| Coder (AGPL) / DevPod (MPL-2.0) | **not adopted** | enterprise-scale; NOVA needs per-ticket workspaces, which the runner already provides |
| three.js / R3F / drei (MIT), three.js Editor | **planned for Phase 4** | replace the custom studio interactions with mature editor components |
| Blender MCP (MIT, verify repo) | **planned, optional** | headless Blender started on demand, never always-on |
| Temporal (MIT) / XState (MIT) | **not adopted** | an explicit server-side transition table + reconciliation gives the needed guarantees without new infrastructure |
| Radix / React Aria / shadcn / cmdk | **not adopted yet** | Carbon React + own primitives cover current needs; revisit for menus/dialogs if accessibility gaps appear |
| TanStack Query / Table, Monaco, xterm.js | **candidates** | Query for cache/dedup when screens multiply; Monaco for diff review; xterm for live logs (backlog) |

## Resource constraints (measured by the owner, 2026-11-17)

VPS 7.7 GB RAM (4.6 GB free), no swap; agent container 3.5 GB limit (raised from 2 GB after `npm ci` OOM kills);
controller 512 MB; gateway 1 GB. Builds and previews in the agent must run sequentially; Node is capped at 1 GB heap.

## Backlog (next units, in order)

1. **Live Preview reconstruction**: readiness states from the runner (not started / starting / ready / failed),
   restart, console + network errors via Playwright, custom viewport, fullscreen, screenshot from the ticket.
2. **Contextual revision feedback**: attach a screenshot/preview region or file path to a revision.
3. **Notifications center**: ready for review, needs input, low credit, install failed (read/unread, acknowledged).
4. **3D Studio Phase 4**: three.js editor components, scene save/reload/export, agent edits of scene JSON, optional
   headless Blender render.
5. **Model profiles** (Fast/Balanced/Coding/Research/Vision) mapped to configured routes; provider health in Models.
6. **Asset Library**: unify screenshots, renders, attachments, generated images per project/ticket.
7. Project context injection (persistent instructions, references) into new requests.

## Test evidence (this run)

- Backend: `bash dev/test.sh` → 383 passed (new `tests/test_tickets.py`: lifecycle, same-session revision, failure →
  waiting_input → retry, unavailable agent, cancel, budget guard, migration, validation, OpenRouter billing + key
  redaction, provider errors).
- Browser (Chromium, staging preview): `npx playwright test` → 27 passed, 1 skipped (pre-existing). New
  `e2e/service-desk.spec.ts` runs the acceptance journey create → review → revision → review → accept → close → reopen.
- Not verified: real OpenRouter account (fixtures only), real iPhone, WebKit, production server.

## Install / rollback

Merge the PR, approve the version in Infrastructure → Versions. The tickets tables are created on start and old tasks
are linked automatically (additive). Rollback: approve the previous version; the extra tables are ignored by it.

Screenshots of this run: `docs/reformation/` (Service Desk list, request workspace, new request, Wallet, Infrastructure, phone).

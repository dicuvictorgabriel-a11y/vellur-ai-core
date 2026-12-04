# Integration details per project

All revisions were inspected on 2026-12-04 with `git clone` and direct source reading. REA was not available in this
environment, so source inspection replaced it, as the owner's override allows. Classifications: **direct reuse** /
**minimal adapter** / **methodology only** / **reference only** / **not recommended**.

## Superpowers — obra/superpowers @ `22f0b463e7a5e579904dd6211a520321035526f7` (MIT)

- **Files reused unchanged** (licence added as `LICENSE` in each folder):
  - `skills/systematic-debugging/` (SKILL.md and its references; listing 91 characters);
  - `skills/test-driven-development/` (79);
  - `skills/verification-before-completion/` (225);
  - `skills/writing-plans/` (84).
- **Rejected, with evidence (observed):**
  - `skills/using-superpowers/SKILL.md`: "If you think there is even a 1% chance a skill might apply… you ABSOLUTELY
    MUST invoke the skill". The OpenCode plugin `.opencode/plugins/superpowers.js` injects it on every message.
    Result: skill loads on every turn, the opposite of low credit use.
  - `skills/brainstorming/`: asks the human one question at a time. NOVA has no human during a run.
  - `skills/subagent-driven-development/` and `skills/dispatching-parallel-agents/`: multiply model calls.
- **Conflicts:**
  - "your human partner" phrasing → handled by NOVA's run rule (assumption + `STATUS: BLOCKED`).
  - writing-plans saves to `docs/superpowers/plans/` and offers a subagent hand-off → overridden: `.nova/plan.md`,
    inline execution.
- **Dependencies:** none. **Security:** text only. **AI calls:** none by themselves; a body is loaded only on use.
- **Classification:** direct reuse (four skills); not recommended (bootstrap, brainstorming, subagents).

## UI/UX Pro Max — nextlevelbuilder/ui-ux-pro-max-skill @ `b37ebc7a00bbc9052216b908d6e6c12e869bc9c2` (MIT)

- **Files:** `.claude/skills/ui-ux-pro-max/` (SKILL.md, `data/*.csv`, `scripts/search.py`, `scripts/core.py`,
  `scripts/design_system.py`, references), vendored as `agent/skills/ui-ux-pro-max/` without `scripts/tests` (3.6 MB).
- **Dependencies:** Python 3 standard library only (observed: BM25 in `core.py`).
- **Overhead:** 0.18 s per query; `--design-system` prints about 7.8 KB. Listing: 497 characters.
- **Security:** reads its own CSVs. `--persist` writes `design-system/<slug>/MASTER.md` into the workspace; NOVA's
  skill does not ask for it, because DESIGN.md is the persistent file.
- **Limits (observed):** product-awareness is shallow (see `evidence/ui-ux-pro-max-*.txt`). It is used as a vocabulary
  and starting point.
- **Classification:** direct reuse.

## Impeccable — pbakaus/impeccable @ `63469aab280ac4e0829ef97f85f7a224c85569ca` (Apache-2.0); npm `impeccable@4.13.2`

- **Package:** a 53 KB launcher plus the optional dependency `@impeccable/cli-linux-x64@0.1.36` (27 MB native engine,
  Apache-2.0). Installed in the agent image only (`agent/Dockerfile`, `ARG IMPECCABLE_VERSION=4.13.2`).
- **Used:**
  - `impeccable detect --json <files>`: 62 deterministic rules; exit code 2 when there are findings; works offline;
    0.06 s per page.
  - `reference/craft-floor.md`, as methodology folded into `nova-design` and DESIGN_RULES.md.
- **Telemetry:** exists; disabled with `IMPECCABLE_NO_TELEMETRY=1` and `DO_NOT_TRACK=1` in the image, the task
  environment and the detector call.
- **Not used:** the full skill (`.opencode/skills/impeccable`, 2.4 MB). Its flow requires a PRODUCT.md interview, a
  decision page and subagents, and its `AUTONOMY_DIRECTIVE_CHECK` insists on asking the user. That conflicts with
  unattended runs.
- **Classification:** direct reuse (detector); methodology only (skill).

## Anthropic skills — anthropics/skills @ `6e83444ffacecd38b93d1be8381967de84a427f6`

- **Files:** `skills/frontend-design/SKILL.md` and `LICENSE.txt` (Apache-2.0); 9.4 KB, listing 204 characters.
- **Conflict:** "confirm with the client" → NOVA's run rule turns it into a written assumption.
- **Classification:** direct reuse (full visual scope only).

## OpenHands software-agent-sdk @ `083399c021bb5f50f06d3383b149ed676a71a025` (MIT)

- **Read:**
  - `openhands-sdk/openhands/sdk/skills/trigger.py`: KeywordTrigger, TaskTrigger and PathTrigger. NOVA's classifier
    uses the same idea in the controller.
  - `conversation/stuck_detector.py` with `conversation/types.py` StuckDetectionThresholds: action_observation 4,
    action_error 3, monologue 3, alternating_pattern 6.
  - `context/condenser/llm_summarizing_condenser.py`: max_size 240, keep_first 2.
  - `critic/impl/empty_patch.py` and `agent_finished.py`.
- **Why not adopted wholesale:** it is a different agent runtime. NOVA's runner is built on OpenCode, and replacing it
  would discard the recovery, quality gate and REA work.
- **Classification:** methodology / reference. Stuck detection over OpenCode's event log is a roadmap item.

## OpenSpec — Fission-AI/OpenSpec @ `7413e4142d8e1639f03dd718f654b771cc2b874d` (v2.3.0, MIT)

- **Idea:** `openspec/changes/<id>/{proposal.md, specs/, tasks.md}`, archived when done.
- **Why methodology only:** a second change-tracking system next to Service Desk tickets. NOVA keeps persistent
  project specs as PRODUCT.md, DESIGN.md and AGENTS.md, and plans as `.nova/plan.md`.

## Roo Code — RooCodeInc/Roo-Code @ `b867ec9145750d0ae1ff7f02d35406e9bf2a0b16` (Apache-2.0; last commit 2026-05-15)

- **Read:** `packages/types/src/mode.ts`, i.e. modes with tool groups. NOVA's classes are the same concept, but as
  prompt guidance inside one session.
- **Classification:** reference only.

## Cline — cline/cline @ `fa6a3452b84b64cf6b04c59aebdb42f1386c540a` (Apache-2.0)

- **Read:** `apps/vscode/src/core/controller/checkpoints/*` (checkpoints) and plan/act mode.
- **Classification:** reference only. NOVA has per-task workspaces, git diffs and task recovery.

## Design systems (methodology)

Apple HIG, IBM Carbon, Adobe Spectrum, Material 3, Shopify Polaris, Radix, React Aria, USWDS, Laws of UX, WCAG 2.2
and shadcn/ui are distilled into [DESIGN_RULES.md](DESIGN_RULES.md). No package was added for them. A project picks
its own component library, preferring what it already has.

## Files changed in NOVA

| File | Change |
|---|---|
| `autopilot/app/workflow.py`, `autopilot/app/intelligence/*.json` | new: classifier, data |
| `autopilot/app/agent.py` | stores the classification, adds the prompt section, sends `skills`, asks the gate for `design` |
| `autopilot/app/quality.py` | `verify_spec(design=)`, `judge(design=)`, advisory design check, correction hints |
| `autopilot/app/config.py` | settings `agent_workflow_intelligence`, `agent_design_intelligence` (default on) |
| `agent/runner.py` | per-task skills folder, `design_facts` (Impeccable on changed files), env, capabilities |
| `agent/Dockerfile` | `impeccable@4.13.2`, telemetry off, `COPY skills` |
| `agent/skills/**` | vendored skills + `nova-design` + THIRD_PARTY.md |
| `install.sh` | copies `agent/skills` and the intelligence data |
| `frontend/src/views/AgentView.tsx`, `ToolsView.tsx`, `api/types.ts` | "How NOVA set up this task" card; two switches |
| `dev/workflow_e2e.py`, `dev/demo_runner.py` | real-process proof; preview fact |
| `autopilot/tests/test_workflow.py`, `tests/test_agent.py` | tests; legacy fixtures keep the old prompt |

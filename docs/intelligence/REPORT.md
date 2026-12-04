# NOVA research: agent workflow & design intelligence (report)

Date: 2026-12-04. Scope: the brief "NOVA RESEARCH — AGENT WORKFLOW & DESIGN INTELLIGENCE", followed by the owner's
override, which authorises building the recommended integrations on an isolated branch and opening a PR. Nothing is
merged or deployed without the owner's approval.

**Method.** I inspected the source of each project directly at a pinned revision, ran its tools locally, and measured
the result with real processes (the real NOVA runner, real OpenCode 1.19.5, a scripted model). REA was not used
because it is not available in this environment; the override says to use source inspection in that case. No paid
model and no paid service was called.

Labels used throughout: **observed** = I ran it or read it in the source at the pinned revision; **documented** = the
project's own docs say so (not verified); **inferred** = my conclusion from the evidence; **recommended** = what NOVA
should do.

## 1. Answer in one paragraph

NOVA already has the hard part: one OpenCode session per task, a deterministic checklist, and an independent quality
gate (PR #52). What was missing is *how the agent works* for different kinds of requests and *how it decides what an
interface should look like*. The cheapest reliable way to add both is the following:

- **A deterministic classifier in the controller** (no model call, about 0.1 ms). It picks one of 9 workflows and a
  visual modifier.
- **A per-task set of native OpenCode skills.** Only the 3 to 6 relevant skills are listed to the model, and a skill
  body is loaded only when the agent uses it.
- **Reused open-source skills:** four from Superpowers, frontend-design from Anthropic, and UI/UX Pro Max's local
  design database.
- **A short NOVA design skill** that combines these sources and keeps the project's approved DESIGN.md authoritative.
- **Impeccable's deterministic detector** added to the existing quality gate as an advisory check.
- No new agents, no MCP servers, no vector database, and no extra model calls.

## 2. Verdicts per project (details and evidence: [INTEGRATION.md](INTEGRATION.md))

| Project | Revision | Licence | Verdict | Why |
|---|---|---|---|---|
| Superpowers (obra/superpowers) | `22f0b46` | MIT | **direct reuse of 4 skills**; the rest is rejected | systematic-debugging, test-driven-development, verification-before-completion and writing-plans are strong and generic. The bootstrap `using-superpowers` ("even a 1% chance → you MUST invoke") forces skill loads on every turn. `brainstorming` asks a human one question at a time, and the subagent skills multiply model calls. |
| UI/UX Pro Max (nextlevelbuilder) | `b37ebc7` | MIT | **direct reuse** | Local CSV database plus a BM25 search script that needs only the Python standard library: 0.18 s per query, zero model calls. Its suggestions are generic, though (a bakery got a "3-step funnel" pattern and an emerald palette; a 3D editor got "Claymorphism" with a landing-page pattern), so NOVA treats them as a starting point, never as rules. |
| Impeccable (pbakaus) | `63469aa`, npm `impeccable@4.13.2` | Apache-2.0 | **direct reuse of the detector; methodology from the skill** | `impeccable detect --json` has 62 deterministic rules, runs offline and took 0.06 s on the fixture, where it found 7 kinds of "AI default" tells. The full skill requires an interview, a decision page and subagents, which conflicts with unattended runs. |
| Anthropic skills: frontend-design | `6e83444` | Apache-2.0 | **direct reuse** | A short, high-quality aesthetic direction (204-character listing). It is used for new products and redesigns only. |
| OpenHands software-agent-sdk | `083399c` | MIT | **methodology / reference** | Skill triggers (keyword/task/path), StuckDetector (thresholds 4/3/3/6), condenser, critics. NOVA keeps OpenCode; stuck detection is a roadmap item. |
| OpenSpec | `7413e41` (v2.3.0) | MIT | **methodology only** | proposal / specs / tasks per change. The CLI would duplicate Service Desk tickets; NOVA reuses the idea of persistent project specs (PRODUCT.md, DESIGN.md, AGENTS.md). |
| Roo Code | `b867ec9` (last commit 2026-05-15) | Apache-2.0 | **reference only** | Modes (architect/code/ask/debug/orchestrator) with tool groups. NOVA's classes play the same role inside one session. |
| Cline | `fa6a345` | Apache-2.0 | **reference only** | Plan/act and checkpoints. NOVA already has per-task workspaces, git diffs and its own recovery. |
| Design systems (Apple HIG, Carbon, Spectrum, Material 3, Polaris, Radix, React Aria, USWDS, Laws of UX, WCAG 2.2, shadcn) | — | various | **methodology** | Distilled into the floor rules and category playbooks in `nova-design` and [DESIGN_RULES.md](DESIGN_RULES.md). NOVA's own UI keeps IBM Carbon. |

## 3. What was built (observed in this branch)

- `autopilot/app/workflow.py` together with `autopilot/app/intelligence/workflow.json` and `skills-registry.json`:
  - classifies every request into a class (analysis, research, infrastructure, bugfix, redesign, new_app, visual_3d,
    simple, feature);
  - adds the modifiers *visual* (small or full) and *large*;
  - chooses the stages and skills;
  - adds a section of about 1.1–1.3 KB to the first prompt.
- `agent/skills/` holds the vendored skills (licences kept) and the new `nova-design` skill.
- `agent/runner.py` exposes to OpenCode only the skills the controller chose, through a per-task folder of links, and
  runs the design detector when the gate asks for it.
- `agent/Dockerfile` installs `impeccable@4.13.2` with telemetry disabled and copies the skills into the image.
- `autopilot/app/quality.py` adds an advisory check, **Design detector (Impeccable)**, that never fails a delivery.
  Its findings are also passed to the agent during a correction that happens for other reasons.
- UI:
  - the execution page shows **How NOVA set up this task** (class, steps, skills);
  - Settings → Agent tools has two switches (workflow intelligence, design intelligence), both on by default.
- Tests: `autopilot/tests/test_workflow.py` (19 tests). Real-process proof: `dev/workflow_e2e.py`, with its result in
  `evidence/workflow-e2e.json`.

## 4. Measured (observed, [BENCHMARKS.md](BENCHMARKS.md))

| Quantity | Value |
|---|---|
| Classifier | 0.11 ms per request, 0 model calls |
| System prompt with no skill listed | 9 615 characters |
| All 8 skills listed (what an older runner would list) | +2 851 characters on every model request |
| Backend bug (3 skills) | +985 characters, i.e. 1 866 fewer than listing everything |
| New website (6 skills) | +2 427 characters |
| Tool schemas | 21 178 bytes, unchanged (no MCP added) |
| Workflow prompt section | 1 064 characters (bug) to 1 279 (visual), sent once in the first prompt |
| Skill body (`nova-design`) | loaded only when the agent calls the skill tool (observed in the e2e) |
| UI/UX Pro Max search | 0.18 s, 7.8 KB output, 0 model calls |
| Impeccable detector | 0.06 s on one page, 0 model calls |

Not measured, so not claimed: whether design quality or task success improves with a real model. The benchmark
catalogue ([BENCHMARKS.md](BENCHMARKS.md)) defines how to measure that later without paid runs being started by an
agent.

## 5. Decisions the owner may want to revisit

1. Design intelligence is on by default. It adds at most about 2.4 KB of listing per request on visual tasks and none
   on backend ones.
2. Design findings are advisory, never a failure. Taste is not something a detector can judge (see
   [DESIGN_INTELLIGENCE.md](DESIGN_INTELLIGENCE.md) on the five evidence levels).
3. DESIGN.md and PRODUCT.md written by the agent are published with the change, so the owner reviews them in the PR.
   There is no separate store.

## 6. Follow-up: universal operability & functional integrity (2026-12-04)

The FORM benchmark showed dead buttons, a 3D viewport unreachable on a phone in portrait, and panels that could not be
hidden. NOVA now:

- activates every visible control on desktop and phone and checks its effect (a valid file for exports);
- protects the primary workspace (size, visibility, collapsible panels, rotation, touch gestures) on viewport apps;
- flags hover-only controls and desktop controls missing on the phone;
- executes the agent's declared control outcomes (`.nova/controls.json`);
- adds mandatory operability criteria to significant new visual apps;
- gives the agent the `nova-operability` skill and a reuse-first run rule.

There is no new dependency and no extra model call. Nine local regression fixtures prove rejection and acceptance with
the real browser. Details, measurements and limitations: [OPERABILITY.md](OPERABILITY.md).

## 7. Documents

[ARCHITECTURE.md](ARCHITECTURE.md) · [WORKFLOW.md](WORKFLOW.md) · [DESIGN_RULES.md](DESIGN_RULES.md) ·
[DESIGN_INTELLIGENCE.md](DESIGN_INTELLIGENCE.md) · [OPERABILITY.md](OPERABILITY.md) · [INTEGRATION.md](INTEGRATION.md) · [workflow.json](workflow.json) ·
[skills-registry.json](skills-registry.json) · [BENCHMARKS.md](BENCHMARKS.md) ·
[IMPLEMENTATION_ROADMAP.md](IMPLEMENTATION_ROADMAP.md) · [evidence/](evidence/)

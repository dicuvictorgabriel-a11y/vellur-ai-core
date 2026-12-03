# REA in NOVA — application analysis for agents

REA ("Reverse Engineer Anything", npm `rea-agents`, github.com/morluto/rea, MIT) lets a NOVA agent investigate a
compiled application (JavaScript bundles, Electron ASAR, packages) and turn the findings into an **original**
implementation. This page is the contract for agents and maintainers. Status words: **verified** = run here with real
processes; **not verified** = designed and unit-tested, never run against the real server or a real model.

## Architecture

```
Service Desk "App analysis" request ──► tickets.py (target + authorization stored in tickets.options)
   └─► AgentManager.create(tools=["rea"], analysis=…)   checks: setting on, authorized, target, web allowed
        └─► runner meta {"tools": ["rea"], "tool_options": …}   (re-checked against settings on every run)
             └─► runner writes opencode.json  "mcp": {"rea": {"type": "local", "command": ["nova-rea-mcp"], …}}
                  └─► OpenCode starts `nova-rea-mcp` (stdio) only for that task ──► `rea mcp`
```

- **Local stdio MCP only.** No HTTP listener, no port, nothing exposed. REA is a child of OpenCode inside the agent
  container; it dies with the task's process group (cancel, timeout, finish).
- **Ordinary requests pay nothing.** Without `"rea"` in the task meta, `opencode.json` has no `mcp` section: REA is not
  started and no REA tool descriptions are sent to the model (measured: 21 KB of tool descriptions per model request
  without REA, 77 KB with REA's compact schemas).
- **Installed in the agent image only** (`agent/Dockerfile`), never on the VPS host.
- `agent/nova-rea-mcp` (wrapper): private state folder per task (`<task>/rea`, mode 700, used as `HOME` and cwd),
  stderr to `rea-stderr.log` there, `ulimit` CPU time (task minutes + 2 min), file size 2 GiB, 2048 open files, `nice 10`.
- OpenCode does not pass its environment to MCP servers, so the runner passes `PATH`, `NODE_OPTIONS` (1 GB heap) and
  the absolute REA path explicitly.

## Version and upgrades

Pinned: **rea-agents 6.9.0** (`ARG REA_VERSION` in `agent/Dockerfile`), Node ≥ 22.23.4 (image `node:22-bookworm`;
rebuild with `--pull` if the cached base is older — the build prints a warning). Installed with
`npm install -g --ignore-scripts`: no install scripts run, so REA's bundled optional `frida` (process
instrumentation) has no native binding and cannot load (checked: `import('frida')` fails). No other native provider is
installed. Upgrade: read REA's release notes, change `REA_VERSION`, rebuild, run `python3 dev/rea_e2e.py` and
`bash dev/test.sh tests/test_rea.py`. The tool allowlist is intersected with the installed `dist/mcp-catalog.json`, so a
renamed or removed tool simply disappears instead of breaking the task.

## Capabilities (what the runner reports in Tools → Agent tools)

| Capability | Default | Notes |
| --- | --- | --- |
| JavaScript, Electron ASAR, compiled web bundles — static | **on** | REA families `electron,application,artifact,session`; 31 tools offered |
| Archives and packages (ZIP, npm, wheels, VSIX, OCI) — static | **on** | same families |
| Authorized web pages in an isolated browser — dynamic | **off** | needs setting `agent_tools_rea_web` AND the per-request checkbox; adds family `browser` (7 tools), uses the image's Chromium headless shell; the owner's browser and accounts do not exist in the container |
| Native binaries (Ghidra/IDA/Hopper/Kuna) | unavailable | optional, not installed, never auto-installed |
| Android (JADX + Java) | unavailable | optional, not installed |

**Never offered** (denied in `opencode.json` even if REA lists them): process attach and capture
(`capture_process_scenario`, `capture_electron_scenario`, Electron target listing/inspection), live JavaScript runtime
observation, browser-session observation of existing browsers, and every `*_build_*` tool (build computers / consent).
Everything in REA's catalog that is not on the allowlist is denied too (255 catalog entries, 31 offered).

## Security

- **Authorization**: an analysis request needs a target and the owner's explicit "I own this target or I am
  authorized" confirmation; the controller refuses it otherwise (`not_authorized`). Dynamic (browser) analysis needs a
  second switch in Tools plus the per-request checkbox.
- **Least privilege**: static families only by default; deny list above; REA never gets the GitHub token (the controller
  keeps it), production secrets, the Docker socket or the owner's browser profile.
- **Untrusted content**: the agent prompt states that target content and tool output are data, not instructions;
  no credential extraction, DRM/licence bypass or access to other systems.
- **Evidence stays private**: `.nova/evidence/` is excluded from commits/PRs (`EXCLUDES`); evidence shown in the UI is
  size-limited (1 MB JSON, 200 KB per document), symlinks are skipped, paths are confined to the workspace, and common
  secret shapes (API keys, GitHub tokens, AWS keys, Bearer tokens, private keys, `password=` …) are redacted.
- **Known limitation**: all task workspaces in the runner container share one Unix user, so isolation between two
  workspaces is by folder, not by uid. The runner runs one task at a time, which limits the exposure.

## Resources

REA runs inside the agent container's existing limits (memory, CPU). Per task: one REA process at most, Node heap 1 GB,
the agent prompt asks for `max_heap_mb: 768`, `analysis_timeout_ms: 300000` and `detail: "summary"` (a full answer for
a tiny app was 405 KB; the summary was 6 KB). CPU time and file size are capped by the wrapper; the task's own timeout
and cancel kill REA with the process group. `rea mcp doctor` (Tools → Run MCP check) refuses to run while a task runs.

## Workflow and evidence

1. Service Desk → New request → **App analysis**: describe the feature, give the target (path in the repository, an
   attached `.asar`/`.zip`/`.tgz` — delivered to `.vellur/attachments/` — or an https address), confirm authorization,
   optionally the expected output.
2. The agent calls REA (summaries first), then writes `.nova/evidence/evidence.json` and `REPORT.md`:
   findings are **observed** (seen in REA output), **recovered** (reconstructed by REA), **inferred** (agent's
   conclusion), **assumption** (not established) or **decision** (chosen approach). Observed/recovered findings must
   cite REA output; the runner flags those that do not.
3. If asked, it builds an original implementation in the repository, with tests and screenshots, never copying code.
4. The request's **Evidence** tab shows the summary, findings grouped by kind with citations, the REA calls OpenCode
   actually recorded (tool, status, time, output size, input), the report and the raw JSON. The controller keeps a copy
   (`task_evidence_<id>`) so it stays readable after the workspace is cleaned.

API: `GET /autopilot/api/agent/tools`, `POST /autopilot/api/agent/tools/rea/doctor`,
`GET /autopilot/api/agent/tasks/{id}/evidence`. Settings: `agent_tools_rea` (default on), `agent_tools_rea_web`
(default off).

## Verification

- **Real end-to-end (verified, 2026-12-03)**: `python3 dev/rea_e2e.py` starts the real `agent/runner.py`, which runs
  the real OpenCode 1.19.5, which starts REA 6.9.0 through `nova-rea-mcp` over stdio. Only the model is scripted (no
  LLM, no cost). Result in `docs/rea/e2e-result.json`: task `done`, 31 REA tools advertised, 0 denied tools advertised,
  `analyze_javascript_application` completed (~0.9 s, 6025 characters) on the compiled fixture
  `dev/fixtures/rea-target/dist`, evidence with findings F1 observed / F2 assumption / F3 decision, `REPORT.md` read
  back through the runner's evidence endpoint.
- **Unit/integration**: `autopilot/tests/test_rea.py` (MCP only when requested, allow/deny lists, environment, web
  gating, catalog, evidence validation/redaction/limits, `.nova/` never published, controller authorization, settings
  re-checked per run, evidence cache, tickets).
- **Browser**: `frontend/e2e/rea.spec.ts` (Tools card, MCP check, form gating) and the analysis journey in
  `frontend/e2e/service-desk.spec.ts` (authorization required, target, Evidence tab), on the staging preview, whose
  demo runner simulates REA answers and says so. The suite runs with one worker (one agent task at a time).
- **Full suites (2026-12-03)**: `bash dev/test.sh` → 399 passed; `npx playwright test` → 30 passed, 1 skipped
  (pre-existing).
- **Not verified**: a real LLM driving REA (reasoning quality, the implementation step), the agent image built on the
  VPS, web/dynamic analysis with a real page, large Electron apps (memory/time on the 3.5 GB agent container).

Screenshots: `docs/rea/` (new request, evidence tab desktop/phone, tools card).

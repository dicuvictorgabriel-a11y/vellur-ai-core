# PROJECT VISION — scoped runtime handoff

Implemented experimentally on 11 December 2026. Production NOVA and the existing CONVERGENCE native authorization path remain unchanged.

## Use from n8n Assistant / native agents

Agent: [NOVA Experimental](https://n8n.vellurdigital.com/projects/uDPX2DrySgOiqUqa/agents/GXHGwomKEuYbdZNG).

Tool: **`vision_runtime`**, already attached with `requireApproval: false` for its bounded preauthorized operations. The existing **`nova_runtime` keeps `requireApproval: true`**. Do not remove its approvals or fabricate native parent/session fields.

Workflow: [PROJECT VISION · Scoped routine runtime](https://n8n.vellurdigital.com/workflow/tWJo26x7UBt3brya), approved version `12dc1c87-15b0-4388-bf51-4e105608ec30`.

Identity: `project-vision`, policy `1`, fixed NOVA workspace **project 7**. The project is visible in NOVA Lab, backed by the existing isolated executor volume and per-project UID. Caller payloads cannot select a different project, run or command.

Pass a **JSON string** in the workflow input `payload`. Examples:

```json
{"action":"status"}
{"action":"list"}
{"action":"read","path":"main.gd"}
{"action":"write","path":"main.gd","content":"...","expected_sha256":"<hash returned by read>"}
{"action":"godot_info"}
{"action":"godot_import"}
{"action":"godot_run"}
{"action":"godot_export"}
{"action":"verify"}
```

New files omit `expected_sha256` and are create-only. Existing files require a read and matching hash before editing. Files are UTF-8, max 1 MiB per write/read. Paths must be relative; traversal, hidden/control files and project overrides are refused. Binary assets can be produced by project code and served through verified previews; a general binary-upload or arbitrary-shell tool is not granted by this contract.

For a version-specific read after writing, pass `expected_sha256` from the write receipt to `read` as well. This requests that exact version and avoids treating an earlier native cached read as new evidence. A hash mismatch returns 409. Do not retry an identical failed native tool-call ID after the file state changes.

Typical sequence: write the Godot source/preset, `godot_import`, `godot_run`, `godot_export`, `verify`. Inspect **`ok`**, **`exit_code`**, timeout/quota fields and actual browser facts. A returned HTTP response is not a completion verdict. Nonzero Godot exits, engine errors and unsuccessful verification produce `ok: false`.

Godot **4.7.2 stable** and matching Web templates were already installed and are reused. Web preset name is `Web`, platform is `Web`, and `variant/thread_support=false` must be explicit. Use Compatibility rendering. The fixed export produces `index.html` in the project root. Native Android/iOS builds and network/package installation are outside this grant. This follows Godot's [headless CLI](https://docs.godotengine.org/en/latest/tutorials/editor/command_line_tutorial.html) and [single-thread Web export guidance](https://docs.godotengine.org/en/latest/tutorials/export/exporting_for_web.html).

## Actual backend contract and identity

Internal endpoint: `POST http://nova-convergence:8080/convergence/internal/scoped-tool`.

The wrapper supplies the dedicated header through the existing n8n credential mechanism and constructs:

```json
{"execution_id":"<trusted $execution.id>","payload":"<operation JSON string>"}
```

Credential: **PROJECT VISION · scoped runtime identity** (`6Gle3uxg6mX1PVly`, `httpHeaderAuth`). Do not copy its value to prompts, Code nodes, exports or logs. It is not the NOVA native-tool credential. NOVA stores only its SHA-256 digest.

The backend verifies the live n8n execution, exact wrapper ID and exact executed version. When native agent provenance is present, the agent must also be approved (`GXHGwomKEuYbdZNG`). Workflow/instance-ai calls without native parent metadata use the explicit **workflow service principal**, not a fabricated native-agent identity. Permission to execute this credentialed wrapper inside n8n is a delegated grant to the fixed VISION scope; retain the owner's n8n project/workflow access controls.

Responses retain operation-specific fields and add `ok`, `scope`, `project_id` and `operation_id`. These operation IDs are canonical `cv_runs` records; progress/audit events use the existing journal. No second agent loop, task engine, memory store or model call was introduced.

VISION operations also support an active NOVA Lab request for this same project. They reuse its task ID, lifecycle, receipts and events instead of attempting a second admission. In Lab, copy `runtime_context` from the authenticated request envelope into `lab_context` inside the operation JSON string. It is an authenticated task-correlation proof; server keys never enter the prompt. The backend verifies the existing native provenance, scope, project, agent version and active lease before binding the first native session. It does not accept a model-chosen task/project ID. Subsequent calls can use the bound native thread. Cancelled, closed, foreign-project or foreign-session leases are refused. Standalone calls omit `lab_context` and retain their previous admission behavior. The existing single-request capacity still applies to unrelated work.

Correct native tool arguments: `{"payload":"{\"action\":\"status\",\"lab_context\":\"<runtime_context from NOVA envelope>\"}"}`. Inside that string the operation is directly at the root; an additional `payload` wrapper or an `args` object is invalid. No setup step in n8n Assistant is needed before using the already configured tool. See [the confirmed Lab-path incident and validation](PROJECT-VISION-LAB-FIX.md).

## Bounds, errors and cancellation

- 120 operations/hour per identity; one scoped operation at a time. 429 means busy/rate-limited: wait and retry later, never parallelize project mutation.
- Godot import/export max 120 s; scene/info max 30 s. Commands run under the existing project UID with clean environment, no egress, no host files, no Docker socket or provider credentials. Container limits remain 768 MiB / 0.6 CPU / 192 processes; command UID limits are lower.
- Workspace usage prechecks and command monitoring stop work over 256 MiB or 2,000 files. This is a monitored limit, **not a kernel disk quota**; brief overshoot is possible. Individual generated files are bounded by the existing 64 MiB OS limit.
- Explicit shell, deletion, credentials, deployment and infrastructure actions are refused. Godot executes project code inside its own filesystem boundary; that code can change its own workspace. The typed tool policy does not claim to make arbitrary project code harmless. Preserve source/exports before large experiments.
- Replays of the same executing workflow ID and payload reuse the stored receipt. Conflicting payloads or uncertain interrupted outcomes return 409; inspect the saved operation before retrying side effects.
- Unknown/expired/revoked credential: 401/403. Wrong wrapper/version/agent or inactive execution: 403. Malformed/extra fields: 400. Oversize file/workspace: 413.
- Revocation disables the identity, kills active project processes, marks their shared jobs cancelled and expires its preview grants. Native workflow stop alone is not a substitute for revoking the runtime lease; bounded commands can otherwise continue until their timeout.

## Preview and artifact safety

`verify` uses the existing immutable NOVA browser checker and source-fingerprint cache. It returns `verification`, `preview_url`, `screenshot_url`, `artifacts` and cache information. Previews are real exported files, never a stub or a model-invented URL.

Dedicated static origin: **`https://vision-preview.vellurdigital.com`**. Only capability asset paths are routed; NOVA APIs, cookies, authentication headers and Set-Cookie are not forwarded. No wildcard CORS was enabled. Same-origin asset execution is allowed only on this separate static origin, not on the authenticated NOVA UI origin. Godot WASM/PCK are streamed in bounded 512 KiB chunks, with manifest hashes and file-change detection.

Links are opaque bearer capabilities, expire after 24 hours, and become invalid after revocation or source changes. Treat the complete URLs as private; do not commit them. No physical iPhone test is claimed. Single-thread Web export was tested in Chromium and WebKit mobile emulation.

## Owner maintenance and rollback

The identity expires after **30 days**. Explicit owner reapproval extends it; it does not silently renew or rotate a leaked key. The wrapper is version-pinned: editing/publishing it requires review and updating the approved version. Routine agent prompt/model/skill edits do not change this wrapper permission.

On the VPS, with local root access:

```sh
sudo python3 /opt/nova-convergence/source/dev/convergence_vision_admin.py revoke
sudo python3 /opt/nova-convergence/source/dev/convergence_vision_admin.py approve
```

`approve` uses the exact reviewed version in root-only `/opt/nova-convergence/vision-identity.json`. After a deliberate wrapper update, review the new version and update that receipt before approval. For suspected key disclosure, revoke first; replace the n8n credential and stored digest through an owner-admin maintenance operation before reapproval. Do not send key values in chat.

Private before-state: `/opt/nova-convergence/backups/vision-runtime-20261211T110318Z` (source + private settings + container inventory), with agent before-state in `/opt/nova-convergence/backups/vision-agent-before.json`. Caddy has its own before-state backup. Revoke VISION first, restore only the experimental source/settings if required, and rebuild only `nova-convergence`. Preserve its data/work volumes and the production services. The original native workflow `tKTxFhbIrI9h29Yg` remains on version `d20e3bc3-56a5-4a58-b5a6-39806aae87b1`.

## Evidence

- Full backend regression: **830 passed, 59 skipped**, 213.58 s at 1 CPU before the final maintenance endpoint addition. Final focused authorization, file-stream, native compatibility and SYNAPSE checks after that addition: **110 passed**.
- Real workflow-to-workflow calls performed file creation/readback, installed-engine version check, headless import, scene startup and Web export. All completed successfully.
- A real native-agent API-channel session with no NOVA task lease used `vision_runtime`, returned the installed version and required zero operation approvals. Busy calls during concurrent testing returned 429, then succeeded when capacity was free. Direct Agent Builder UI interaction was not used for this proof; its provenance shape is covered by the same scope contract.
- Real refusal checks: shell, deletion, traversal and project override denied. In-flight headless scene was revoked and killed; canonical job became cancelled; subsequent calls were refused. Fixture and authorization were restored and read back.
- Independent checker rendered a real WebGL2 canvas, with no JS/console errors in the final check. An earlier low-resource frame-pacing attempt was unavailable, not counted as passed.
- Public HTTPS in **Chromium and WebKit**: WASM/PCK 200, game ready, two actual taps changed score 0→2, no page errors/overflow/cookies; private and runtime API paths returned 404.
- Existing non-CONVERGENCE containers retained image/start metadata; original native runtime workflow and `nova_runtime` approval policy are unchanged.

The authenticated deterministic harness **PROJECT VISION · Runtime integration checks** (`Awi42EM6S9Wyt3OM`) is test infrastructure, not an orchestration engine. It is disabled after acceptance; reactivate explicitly for maintenance tests. Sanitized evidence is retained in the owner deployment workspace; bearer links and credentials remain outside Git.

## Isolated agent workspaces (13 December 2026)

Root cause of the NOVA Legacy Native "permission" error (PROJECT ORBIT, n8n execution 1538): not the filesystem. `nova_workspace_op` is this wrapper; the scope allowed only NOVA Experimental, so the real native caller `ZBiIe4mkf28cGAAC` got 403 `native agent is outside this scope`. Earlier passing checks (executions 1533/1535) ran without native provenance and never exercised that path.

Change (controller only; executor, n8n, wrapper and credential unchanged):

- Each approved native agent works in its **own executor projects**, keyed by the agent id n8n reports in `parentAgentRun`, never by model arguments. `main` is provisioned on first use; named workspaces via `{"action":"project_create","project":"orbit"}` or the first `write` to a new name. Max 8 per agent. The executor's existing per-project directory and uid (100000+id), no egress and limits provide the isolation; no directory or permission is changed by hand.
- Every operation takes optional `"project":"<name>"`. Names resolve only inside the caller's own namespace; numeric ids, traversal and other agents' names are refused or unknown. Workflow service-principal calls keep project 7 and cannot address agent workspaces. Agents approved before this change keep the scope project as `main` (NOVA Experimental → project 7).
- New `run`: `node`, `python3`, `npm test`, `npm run <script>`; arguments stay inside the workspace; 1-120 s; no shell, installs, npx or network. New `projects`. `status` returns the full contract.
- Rate limit and one-at-a-time lock are per caller (agent), so agents do not block each other. Revoke expires previews and cancels work in every workspace of the scope.
- Owner grant: `sudo python3 /opt/nova-convergence/source/dev/convergence_vision_admin.py grant-agent <n8n agent id>` (published agents only). Granted 13 Dec: `ZBiIe4mkf28cGAAC` (NOVA Legacy Native).

Live acceptance: `dev/convergence_workspaces_e2e.py` (phase1, restart, phase2) inside the controller: 26/26, real DB, executor, commands, browser gate and preview; only the credential + n8n execution lookup is substituted (the key stays in n8n). Backup and rollback: `/opt/nova-convergence/backups/workspaces-20261213T105101Z/`, `staging-workspaces-20261213T105101Z/rollback.sh`; previous image tag `nova-convergence/controller:before-workspaces-20261213T105101Z`.

Real native turn (13 Dec, owner-approved, $0.0069): NOVA Legacy Native version `6455ac5d-fde2-4362-a19e-681cb43eeab9` (instructions and tool description updated for workspaces; backup `backups/workspaces-20261213T105101Z/legacy-native-agent-before.json`) ran project_create, two writes, `node --test` (exit 0) and verify (passed, preview issued) in workspace `live-check` (project 16) through wrapper executions 1539-1543, each with verified native provenance. Files on disk match the reported hashes.

Verify diagnosis (13 Dec, 20261213T123844Z): scoped verify now adds diagnosis, plain sentences derived from the browser gate report (page errors, blocked requests, one-colour screenshot with scripts running, missing mobile viewport tag). Verdict unchanged. Prompted by NOVA Legacy Native concluding the runtime blocks JavaScript when its page drew white text on the default white page. Backup backups/diagnosis-20261213T123844Z/, rollback staging-diagnosis-20261213T123844Z/rollback.sh, previous image nova-convergence/controller:before-diagnosis-20261213T123844Z.

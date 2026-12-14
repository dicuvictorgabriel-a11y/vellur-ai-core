# Reusable Lab services and GODOT Creative Pipeline

11 December 2026. Experimental deployment only; no main merge or production rollout.

## Result and ownership

NOVA Experimental can invoke the approved `godot.creative` service through the native `nova_service` workflow tool. NOVA's authenticated Services screen uses the same service catalog, delegation manager, task ledger, executor and independent verifier. The creative pipeline owns every creative/model/correction/quality decision. NOVA supplies an authenticated project/task lease and bounded execution, not another agent loop.

New projects need no fixed VISION grant or per-project credential. The current Lab project selects the workspace; a model's `project_slug`, project ID, task ID or file path cannot select another workspace. AFTERLIGHT can use this capability from its own project. This implementation did not launch AFTERLIGHT.

The legacy `vision_runtime` tool remains restricted to its original workspace, for compatibility. It must not be used for other projects. Its authorization and approval policies were not widened.

## Published artifacts

| Artifact | ID / version |
|---|---|
| Creative pipeline | `dAa0ZmXLaJKEe9CS` / `cc75f569-cf47-4727-907b-19f5692b45cf` (owner-published release explicitly reapproved) |
| Read-only native discovery | `hmGOVnOQBeaQkcVX` / `e36906d6-0a43-4120-bf98-c128fe9db25c` |
| Reusable native service tool | `JPJ6oaPe8kBiJj7j` / `8d4a5e42-ae38-4960-be56-8331f8a74a39` |
| Delegated project runtime | `6DbG7VVmZ42CEd8X` / `2a4ca749-8830-4a1e-a048-73ff278e8cf7` |
| Existing Lab apply | `oJAjzmKJuqiF3aYN` / `765c0780-fa79-497a-87b1-356a495afc0a` |
| Native agent | `GXHGwomKEuYbdZNG` (current published version is authoritative) |
| Existing approved service table | `GoSTs7JID6EVTzhx` |

[Creative workflow](https://n8n.vellurdigital.com/workflow/dAa0ZmXLaJKEe9CS), [service tool](https://n8n.vellurdigital.com/workflow/JPJ6oaPe8kBiJj7j), [runtime adapter](https://n8n.vellurdigital.com/workflow/6DbG7VVmZ42CEd8X), [NOVA Lab](https://nova-lab.vellurdigital.com/autopilot/).

The initial integration release `34395a0f-f4c6-482c-8344-7aca1d50f9e5` preserved all 36 non-integration nodes compared with baseline `81209cfd-b65d-4321-b726-b1b2a995764f`, including creative/model/escalation/quality settings. Only authentication, the delegation guard, runtime/context forwarding and project-root metadata changed. Lab apply also fixed an existing parsing error: its initial empty array prevented parsing `files_json`. The owner subsequently published a new creative release; the catalog repair below preserved that published graph exactly.

At initial delivery, owner draft `7336c3dc-d3f5-44b9-a9f5-41f44d2fe2a1` was preserved and not published by this implementation. The owner later published `cc75f569-cf47-4727-907b-19f5692b45cf`; its exact version is now approved in the existing catalog. Publishing another release still requires explicit reapproval. See [catalog repair and approval evidence](CONVERGENCE-CATALOG-REAPPROVAL.md). Authoritative project identity always comes from verified backend binding and `lab_project_id`, never a descriptive runtime label in workflow output.

## Native tool contract for n8n Assistant

Do not call the paid webhook directly and do not give it a fixed VISION identity.

`nova_service` accepts one `payload` JSON string:

```json
{
  "action": "invoke",
  "service_id": "godot.creative",
  "inputs": {
    "request": "The owner's game request, at least 12 characters",
    "max_usd": 0.5
  },
  "lab_context": "copy runtime_context from the original authenticated Lab envelope"
}
```

Optional inputs: `reference_image_url`, `project_slug`, `max_usd` (0.01–0.5). The slug is descriptive metadata, never a permission. Reserved project, parent-task, delegation and execution fields are forbidden as service inputs.

Use the native **`nova_services`** tool with `lab_context` copied from the original envelope to discover approved runtime-backed services. Its dedicated pinned identity is read-only and cannot invoke services; no execution approval is requested. Do not use `action:list` on the paid `nova_service` approval tool. The backend retains the old list contract for compatibility, but NOVA's approval preflight blocks that unnecessary approval and directs the caller to read-only discovery. No frontend or backend implementation is needed for another service following this contract.

Native approval remains required for this paid service invocation. Routine runtime operations inside its approved delegation need no additional individual approval. The existing `nova_runtime` approval policy is unchanged.

Accepted response:

```json
{
  "capability_id": "opaque invocation ID",
  "parent_task_id": "actual existing Lab task",
  "project_id": 10,
  "status": "issued",
  "asynchronous": true
}
```

This means pending work. Do not report completion, start a parallel implementation or repeatedly invoke a pending service. Lab Activity uses the same parent task/events. Native agent response completion cannot prematurely finalize an active capability. Independent verification determines the final task outcome and preview links.

Owner entry: existing `POST /autopilot/api/convergence/services/{service_id}/run`, owner session + CSRF + `Idempotency-Key`, body `{"project":actual_project,"inputs":{...}}`, returns 202 and the canonical task. Native entry: the approved service-tool wrapper calls `/convergence/internal/capabilities/invoke` with its actual `$execution.id`; backend verifies the live pinned workflow, full native agent provenance, current agent release and HMAC Lab context before binding the existing parent. No nested task admission.

Read-only owner eligibility: `POST /autopilot/api/convergence/services/{service_id}/preflight`, same owner session/CSRF, body `{"project":actual_project,"inputs":{...}}`. Returns the exact approved version, project eligibility and `invoked:false`; no task, delegation, runtime operation or paid call is created. Native invocation additionally verifies the server-recorded approval's exact release, input digest and native tool-call ID. Unavailable or changed releases are blocked before presenting/resuming an approval.

## Registering another runtime-backed service

1. Use a header-authenticated webhook with the existing internal service credential. Before any paid or executable step, call `/convergence/internal/capabilities/claim` with the actual root `$execution.id` and the server-injected `nova_delegation`.
2. Forward `nova_delegation` to the reusable runtime adapter along with `payload` (one JSON operation string). Preserve it through any apply/correction subworkflow. Never send it to model providers or expose it in the final response.
3. Add an approved/enabled row to the existing catalog with exact `workflow_id`, published `live_version` and bounded `input_schema`. Extend the schema with:

```json
{
  "x-nova-runtime": {
    "wrapper": "6DbG7VVmZ42CEd8X",
    "version": "2a4ca749-8830-4a1e-a048-73ff278e8cf7",
    "operations": ["status", "list", "read", "write", "godot_info", "godot_import", "godot_run", "godot_export", "verify"],
    "completion": {"field": "status", "value": "COMPLETE"}
  }
}
```

Use the smallest operation subset the service needs. Workflow release changes require catalog reapproval; runtime wrapper changes require updating its approved pin. No agent/frontend rebuild or restart is needed for a new approved catalog row.

The optional `completion` contract preserves the workflow's own quality verdict in addition to independent execution verification. For `godot.creative`, both `status: COMPLETE` and a passing independent browser gate are required for NOVA's `succeeded` state. `PARTIAL`, `BLOCKED` or a missing status cannot be promoted merely because a playable export exists. Other services can declare their own top-level success field/value.

## Security and lifecycle

- The webhook now requires the existing secret header. Both public HTTPS and loopback unauthenticated calls return 403 without starting an execution. Even a valid header without a live task delegation fails at the initial guard, before any model node.
- The backend creates a random delegation for one parent/project/service/published version, stores only its hash, and sends it directly to the approved webhook. Native tool results never contain the delegation or service key. One root execution claims it atomically; another root receives 403.
- Each runtime call must prove its live pinned wrapper execution, the claimed live root execution and an active same-project parent lease. Expiry is 30 minutes; completed, failed or cancelled invocations cannot use the grant.
- One existing active-task slot; operations serialize per parent; at most 120 runtime operations per parent. Files are relative, non-hidden, at most 1 MiB per write; existing writes use CAS hashes. Fixed Godot commands only. No shell, deletion, package installation, production mounts, host credentials, network or Docker socket access.
- Existing worker UID isolation, cgroups, monitored workspace limits, no-network mode, verifier, hashed preview manifest and 24-hour capability preview URLs are reused. The workspace limit remains monitored rather than a kernel filesystem quota.
- Cancellation immediately marks the parent cancelled, revokes the delegation and kills its project processes. Stopping the n8n root is best effort through the installed API; revocation does not depend on that endpoint. An already running external model request may finish; cancellation is not a provider-side billing refund. Do not claim stronger cancellation of external paid calls.
- Controller restart fails active tasks closed as interrupted; it does not automatically replay uncertain work. Idempotency receipts prevent duplicate admissions and repeated operations, but exactly-once external paid inference after network failure is not promised.

## Real deterministic validation

The test used the real owner-authenticated mobile Lab UI and its existing Services entry, a real published n8n fixture, the same Lab apply/runtime adapters, and the actual isolated executor. No model or creative output was mocked as a successful AI execution.

- Fresh acceptance project **10**, not VISION or AFTERLIGHT.
- Parent task `cfa5ef4f2bb94781b207f6b1b28d8fe8`; n8n root **489**, Lab apply **492**.
- Four real project files; import/run/export exit codes **0/0/0**. Runtime child executions **493–504** (including file reads and writes); independent browser verification passed with **cache miss**.
- Chromium and WebKit, 390×844: HTTPS 200, real WASM/PCK 200, two taps changed score 0→2, no page errors, no cookies.
- Foreign `project_id:7` in a valid runtime invocation rejected **400** (execution **491**); no file operation occurred. A second root replay rejected **403** (execution **490**) and the original parent binding remained unchanged.
- Real cancellation task `42939c3dbd3f4eee8d25f3c42428a1bb`: same-key replay reused its task; changed payload returned **409**; parent cancelled and delegation revoked.
- Actual creative workflow execution **505**, with authentication but no delegation, failed **403** at `Verify Lab delegation`; no model node started.
- Actual published creative workflow execution **508**, submitted through the real Lab service endpoint with an authenticated delegation and deliberately empty input, **successfully claimed project 10 / parent `ca4f33db77804853bae80dab22dd68c2`**. It then failed as expected at `Normalise request`, before every model node. This verifies the actual creative entry point without paying for a generation or altering its graph.
- Initial focused deterministic suite: **72 passed**. Full backend regression: **864 passed, 59 skipped**, 210.53 seconds at one CPU, with network disabled. After the final creative-verdict guard, focused contracts/regressions: **77 passed**, 2.73 seconds. Existing deprecation warnings remain.

Private bearer URLs, owner cookies and delegation values are excluded from source and public evidence. Test fixtures are disabled after validation. The paid creative/model stages and the native agent's selection/approval interaction were deliberately not exercised with paid inference; their existing creative configuration was preserved, and caller/approval contracts have deterministic coverage. This is a real runtime/integration proof, not a new game quality or provider/model-availability claim.

Root workflow and runtime wrapper versions are pinned. The installed n8n Execute Workflow nodes resolve the published Lab apply helper by ID; this is not an immutable snapshot of every transitive workflow. Do not edit that published helper while tasks are active. A future release-management change should be handled separately from this bounded integration.

## Reversible rollout

Only the experimental controller and named experimental workflows/agent were changed. Backups: `/opt/nova-convergence/backups/reusable-capabilities/`, `/opt/nova-convergence/backups/capability-controller-20261211T124454Z/`; the original pipeline snapshot is in `/opt/nova-convergence/backups/creative-integration-20261211T123420Z/`.

To roll back: stop new service admission by disabling its catalog row, cancel/drain active experimental tasks, remove only the additive `nova_service` tool/instruction block using the agent's current config hash, restore the previous Lab apply integration and controller source, and republish reviewed workflow versions. Preserve concurrent owner edits. **Keep webhook authentication enabled**; never restore the unauthenticated baseline. Existing VISION grants, project files, credentials, production NOVA and main remain untouched.


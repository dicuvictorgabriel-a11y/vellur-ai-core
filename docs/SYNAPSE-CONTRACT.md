# SYNAPSE backend contract v1 — n8n Assistant handoff

Scope: experimental SYNAPSE only. Production NOVA and production n8n workflows have not been switched over.
Installed n8n: 3.5.6; existing HTTP Request nodes: 4.2 (supported). This change does not require publishing a workflow.

## Connection and authentication

- Internal base URL: `http://synapse-nova:8080/synapse/internal` on the existing Docker control network.
- Reuse **SYNAPSE internal service**, Header Auth credential ID `SynapseInternalAuth01` (`X-Synapse-Token`).
- Do not put keys in JSON, node parameters, expressions, chat, logs or exported workflow files. No provider/API/admin key is needed.
- These endpoints remain blocked by the public reverse proxy. The pilot owner interface is
  <https://nova-synapse.185-4-113-26.sslip.io/autopilot/>.
- Discovery: authenticated `GET /contract`. Configuration preflight: authenticated `POST /validate` with
  `{"contract_version":1,"config":<complete configuration object>}`. This validates without admitting work or calling a model.

Workflow links:

- [Agent configuration](https://n8n.vellurdigital.com/workflow/SynapseConfiguration01)
- [Asynchronous orchestration](https://n8n.vellurdigital.com/workflow/SynapseOrchestration01)

## Required n8n changes for the stronger contract

The existing published experimental workflow remains compatible. Apply the following to its **draft**, review and test;
do not activate, replace or modify production workflows. [orchestration-v1.example.json](synapse/orchestration-v1.example.json) is a reviewable, inactive export
of the audited experimental workflow with these changes. Import as an isolated draft if desired; it contains credential references only.
It is not a replacement for the configuration workflow and must not overwrite owner prompts/model routes.

1. In **Keep task reference and execution identity**, retain `task_id`, `config_digest`, `execution_id=$execution.id`;
   also retain `contract_version=1`, `run=$json.body.run`, `initial_run=$json.body.initial_run || $json.body.run`.
   Only the initial Webhook node puts the NOVA payload under `body`. Discard incoming headers after this node.
2. HTTP Request: POST, JSON body, JSON response; **Include Response Headers and Status OFF**, **Never Error OFF**,
   **On Error: Stop Workflow**. Otherwise later nodes may receive `{body:...}` or `{error:...}` rather than orchestration status.
   All successful backend actions below return the same flat status object. Subsequent expressions read `$json.task_id`, `$json.run`, etc.
   Do not use `$json.body.run` after `/prepare`. Do not pin fabricated success data over an HTTP response.
3. Send `contract_version:1`, `task_id`, `execution_id`, `initial_run`, `run`, `config_digest` in each orchestration action.
   `/prepare` takes the admitted initial run; `/execute` and `/finalize` take the latest response's run.
4. For `/execute`, set `mode` and use the backend-provided key: `$json.idempotency_keys.initial`, `.continue` or `.correct`.
   Never invent `initial:undefined`. Reuse the exact same request/key after an ambiguous timeout; never generate a fresh key for that retry.
5. IF **Continue truncated output?**: `={{ $json.can_continue }}`.
   IF **Correct a verified actionable failure?**: `={{ $json.can_correct }}`.
   These already include snapshot quotas, lifecycle checks and, for corrections, native QA/budget/fingerprint guards.
   Do not add independent continuation/correction limits in n8n.
6. Preserve initial cancellation check → finalize; asynchronous Wait (5 seconds) → status → `phase_done` loop;
   continuation → same Wait; correction → same Wait; finalization returns delivery to NOVA.
   `state:"done"` alone does not mean orchestration is terminal. `terminal:true` does not mean the deliverable passed QA.
7. Leave authentication, native NOVA QA, budgets, owner tool permissions, source checks, ASCENSION and delivery controls intact.
   Do not add model nodes or duplicate AI calls to validate this contract.

Official references: [HTTP Request options](https://docs.n8n.io/integrations/builtin/core-nodes/n8n-nodes-base.httprequest/),
[save and publish](https://docs.n8n.io/workflows/publish/). Saving a draft does not publish it.

## Requests

All actions are POST JSON objects. `contract_version` omitted means v1 for backward compatibility; unsupported versions return 409.
Positive decimal strings for `task_id` and positive integer execution IDs remain accepted and normalized for legacy clients.
New clients must use an integer `task_id`, integer `run`/`initial_run`, and a non-empty string `execution_id`.
Booleans, floats, nulls and `undefined` are not valid IDs/counters.

| Endpoint | Required fields | Optional compatibility fields / preconditions |
|---|---|---|
| `/prepare` | `task_id`, `config_digest` (64 lowercase hex), `execution_id` | `run` must equal the admitted initial run; `initial_run` fences an old generation |
| `/execute` | `task_id`, `execution_id`, `mode` (`initial`, `continue`, `correct`), `idempotency_key` | Send `run`, `initial_run`, `config_digest`; they reject stale or mismatched commands |
| `/status` | `task_id` | If supplied, `execution_id`, `initial_run`, `config_digest` are checked. Polling `run` is validated but is not a freshness precondition |
| `/finalize` | `task_id`, `execution_id` | Send current `run`, `initial_run`, `config_digest`; active phases return 409 busy |
| `/validate` | `config` (whole configuration object) | Pure preflight; returns valid, digest and effective limits, without storing configuration |

Example `/execute` (illustrative IDs; never use fabricated task IDs against the running executor):

```json
{
  "contract_version": 1,
  "task_id": 1000000003,
  "execution_id": "456",
  "initial_run": 1,
  "run": 1,
  "config_digest": "<64 lowercase hex from prepare>",
  "mode": "initial",
  "idempotency_key": "1:initial:1"
}
```

## Successful orchestration response

`/prepare`, `/execute`, `/status` and `/finalize` return HTTP 200 with all these fields. None are nullable.
Strings use `""` for an unavailable outcome/execution ID; no phase is `phase:"none", phase_state:"idle"`.

```json
{
  "contract_version": 1,
  "task_id": 1000000003,
  "run": 1,
  "initial_run": 1,
  "config_digest": "<64 lowercase hex>",
  "execution_id": "456",
  "phase": "initial",
  "phase_state": "running",
  "phase_done": false,
  "terminal": false,
  "state": "preparing",
  "outcome": "",
  "cancelled": false,
  "needs_continuation": false,
  "can_continue": false,
  "continuations": 0,
  "max_continuations": 1,
  "can_correct": false,
  "corrections": 0,
  "max_corrections": 1,
  "correction_blocker": "",
  "quality": "unverified",
  "classification": "feature",
  "visual": false,
  "idempotency_keys": {
    "initial": "1:initial:1",
    "continue": "1:continue:1",
    "correct": "1:correct:1"
  },
  "idempotent_replay": false,
  "last_error": {"code":"", "message":""}
}
```

`run` is the current native NOVA phase number. Initial execution does not increment it; continuation/correction increment it once.
An owner follow-up reuses the task/session but starts a new `initial_run`, snapshot and idempotency namespace.
Repeated identical commands return the **latest** status with `idempotent_replay:true`; they never launch another phase.
Reusing a key for another mode or input run returns 409. Legacy stored journals remain readable.
Phase admission writes the native run, counters, QA projection and idempotency journal in one existing SQLite transaction.
Recovery reattaches to the native executor rather than redispatching an initial phase. If the executor has no resumable run
after a crash at dispatch, NOVA reports failure; it does not silently launch duplicate work.

`phase_state` is `idle`, `running`, `done` or `failed`; failure/timeout/budget stop is a finished failed phase, not successful delivery.
`phase_done` also becomes true for a terminal/cancelled request with no started phase, allowing finalization.
`needs_continuation` describes truncated output; `can_continue` additionally applies the pinned quota and cancellation/terminal state.
`can_correct` requires current-run, enabled, correctable native QA and available native budget/runner/fingerprint guards.
Finalization is serialized and idempotent. It cannot skip an unstarted phase, nor interrupt a running phase.

## Ownership and validation

| Setting/state | Authority |
|---|---|
| Continuation quota | Immutable admission snapshot: `config.max_continuations`, integer 0..2 |
| Correction quota | Immutable admission snapshot: `config.settings.agent_quality_corrections`, integer 0..3 |
| Attempt counters | Persistent SYNAPSE orchestration state; native QA limit/attempts are derived projections |
| Budgets, authorization, security ceilings, source/evidence checks | Existing NOVA controls; the workflow cannot increase them |
| Prompts, role routes, model mode, classification, installed optional tool selection, retrieval bounds | Published configuration, validated before admission; active requests keep their captured snapshot |

The bounds 2/3 are backend security ceilings, not additional configurable policy values.
Validation rejects fractional/string/bool counts, malformed profiles/modifiers, unknown stages/skills, bad model targets,
missing classifier defaults and ownership expansion. Prompt values and raw invalid input are never returned in diagnostics.
An invalid newly published configuration rejects new admission with 503; it does not change existing task snapshots.

## Errors and safe validation

```json
{
  "contract_version": 1,
  "error": "invalid_request",
  "message": "task_id must be a positive integer.",
  "details": [{"field":"task_id", "code":"invalid_request", "message":"task_id must be a positive integer."}],
  "retryable": false
}
```

- 400: malformed JSON/field, invalid key/mode, or preflight configuration failure (field-specific `details`).
- 401: missing/wrong Header Auth (FastAPI `detail` authentication response); validate nothing until this succeeds.
- 403: task outside SYNAPSE scope or wrong execution lease.
- 404: unknown action.
- 409: unsupported version, snapshot/generation/run mismatch, conflicting idempotency reuse, disallowed transition or phase still running.
  `not_ready` and finalization `busy` have `retryable:true`; preserve the same command/key when retrying.
- 503: invalid/unavailable published configuration; new work is not admitted.
- 500: unexpected backend error, distinct from bad requests; no exception values, credentials or prompts are exposed.

For validation without AI calls: GET `/contract`, POST `/validate`, then POST `/status` with a real existing SYNAPSE task ID.
Legacy task-ID-only status is supported; an unrelated/fabricated task must be rejected, never synthesized.
Use `{"task_id":null}` only as a **negative** test; expect 400 and `details[0].field:"task_id"`.
Do not treat an error item or a pinned item as a successful response and forward it to `/execute`.

## Operations and rollback

Only `/opt/nova-synapse` source and its controller image are updated. The production controller/runner and all published
n8n workflows are unchanged. No schema migration or new dependency is required.

Before a pilot update, wait for **all** pilot orchestration states to be terminal, take a SQLite backup of its own
`nova-synapse_pilot-data` database, and retain the current controller image ID. Build/recreate **only** `synapse-nova`.
The deployment helper records the backup and previous image and restores the previous image if health verification fails.
Production NOVA's database and n8n's database must not be restored to roll back this backend-only change.

For manual rollback after pilot requests are terminal: tag the recorded previous image ID as `nova-synapse/controller:pilot`,
then run `docker compose -f /opt/nova-synapse/compose.yaml --env-file /opt/nova-synapse/.env up -d --no-deps --wait synapse-nova`.
Retain the DB backup for incident recovery; do not restore it over running tasks. Quiesce before rolling back because the old backend
does not understand newly namespaced idempotency entries.

The evidence directory contains before/after workflow versions, production container start times and source hashes,
contract smoke results and deterministic regression output. Backend tests run with `--network none`, no live data volumes,
and mock native executor/model transports; they do not call AI providers.

# PROJECT VISION — actual NOVA Lab path repair

11 December 2026. This fixes the experimental NOVA Lab path; production NOVA is unchanged. The owner's original handoff was intended for n8n Assistant and was submitted to NOVA Experimental instead. No n8n configuration step was missing: the saved wrapper version and service credential were already correct. The supplied report's credential/authorization hypothesis was not supported by the actual errors.

## Confirmed original failures

Original Lab task: `1877aaaca53f4b4dbdedfbd253d4395a`, project `7`, agent `GXHGwomKEuYbdZNG`, native conversation `0affc4bf-226d-47fc-9bec-ec05865f7006`.

| Actual workflow execution | Input / confirmed error | Interpretation |
|---|---|---|
| 421, 422 | Correct root `action: status/list`; HTTP **409**, `experimental capacity: one active request` | Credential and native identity checks passed. The tool attempted a new admission while the parent Lab task already held the single active slot. The n8n node's generic message was reported as an invalid/bad request. |
| 423, 424, 426 | A second `payload` wrapper inside the payload string; HTTP **403**, `operation is not preauthorized` | The decoded object had no root action. This was operation validation, not a rejected service identity. |
| 425 | `action: status` plus an unsupported `args` object; HTTP **400**, `unsupported operation fields` | Input contract violation. |

Workflow `tWJo26x7UBt3brya` remained on approved version `12dc1c87-15b0-4388-bf51-4e105608ec30`, using the same credential `6Gle3uxg6mX1PVly`. The identity was enabled, unexpired and bound to project 7. These were inspected before changes. Earlier standalone/harness tests had not exercised the occupied parent admission in Lab; they were insufficient to establish this path.

## Minimal integration fix

The scoped tool now resolves the **existing native Lab parent** and reuses its run ID. Per-operation idempotency receipts stay in `cv_tool_receipts`, events stay in the shared journal, and the outer agent retains ownership of finalization. A scoped file/build operation does not complete or fail the outer task on its own. Changes invalidate its previous verification fields. Scoped revocation also cancels a bound parent task that used that scope.

On a new native API-channel conversation, n8n does not reveal the generated conversation ID until the first response returns. Approval-free tools can run before that response. The backend therefore adds a task-bound authenticated correlation proof as `runtime_context` to the input envelope. The agent passes it as `lab_context` in the operation. It is checked against the admitted run's immutable ID/project/agent/version/request digest using a server-only HMAC key. Native workflow provenance and the dedicated scope credential remain required. First binding is atomic; the proof cannot open a closed/cancelled request or bind another agent, project or already-bound conversation. It is correlation under the existing scope, not an unrestricted runtime credential. Actual proof values are excluded from public evidence and Git.

No ports, networks, execution containers, n8n installation or service credentials were changed. Only the experimental controller application and the selected agent's explanatory tool/input instructions were updated. The original `nova_runtime` approval policy and wrapper remain unchanged. No native replay protection, spend cap or iteration limit was relaxed.

Malformed/nested operation objects now receive a descriptive 400. Explicitly forbidden actions remain forbidden. Standalone operations keep their previous authorization/admission path. A read may now specify `expected_sha256`; the server checks that exact file version. This is backward compatible and uses the existing hash mechanism.

## Real validation, including a failed intermediate retest

1. **New conversation, through the real NOVA Lab UI:** task `3fcfee8932b24f84bc9271d81b8b6ba9`, conversation `534ed162-03c5-4fee-9065-de0dd0c69cce`, workflow execution **428**. The first approval-free `status` call used the correlation proof and succeeded on the existing parent admission. A status-only task remains `unverified` because it did not produce a web deliverable.
2. **Original failed conversation, through the Lab Continue action:** intermediate task `8404076a67f34be88c35d6f2a92e2ab0` proved authorized reads/writes. It did not complete. A read of a not-yet-created file failed, then the native trace repeatedly reused the same tool-call ID without new workflow executions, reaching the unchanged iteration limit. This result is retained as a failure, not counted as passed. Version-specific reads and precise instructions address the observed stale-read/replay loop without patching n8n or increasing limits.
3. **Successful full retest, same original conversation and service identity:** task **`b8dca395021440ea9acee7d08578a703`**, submitted from the authenticated NOVA Lab UI using Continue on the owner's failed task. Agent published version `27db5e6e-0c56-4e12-8a48-03eccc841c09`. Actual `vision_runtime` executions:

| Execution | Actual operation |
|---|---|
| 441 | Read existing `main.gd` |
| 442 | Read the proof file and its hash |
| 443 | Write `lab-path-proof.txt` with compare-and-swap |
| 444 | Read the exact version returned by the write |
| 445 | Installed Godot 4.7.2 version check |
| 446 | Real headless Godot import |
| 447 | Real headless scene execution |
| 448 | Real Web export |
| 449 | Independent verification service, invoked by the agent |

All nine workflow executions succeeded, with zero new human approvals. The canonical Lab task is **`succeeded`**, has nine operation receipts and **zero nested scoped admissions**. It retains the original native conversation. All operations used the unchanged VISION wrapper and credential. The proof file contents are `NOVA_LAB_VISION_CONTEXT_OK`; the existing game source was preserved.

The native `verify` call reused the successful source-fingerprint cache (`verification_cache_hit: true`). This is reported explicitly, not presented as a fresh browser run. Separately, fresh Chromium and WebKit processes opened **the preview capability from this exact successful Lab task**, loaded the real WASM/PCK with HTTPS 200 and performed two taps that changed the actual Godot score 0→2. Both had zero page errors, no overflow/cookies, and returned 404 for private/runtime API paths on the static origin. This was not the earlier standalone preview receipt.

Controlled validation used the existing configured model/spend limit. No repeated inference soak, additional model backend or paid infrastructure was introduced.

## Regression evidence and limits

- Full backend regression after the parent-lease fix: **842 passed, 59 skipped**, 216.80 s at 1 CPU.
- After the version-specific read addition and additional wrong-origin provenance checks: **122 focused contract, security and SYNAPSE tests passed**, 18.64 s.
- Coverage includes occupied-parent reuse, authenticated first-session binding, forged contexts, project/version/session mismatch, cancellation/revocation, exact replay and payload conflicts, verification invalidation and standalone compatibility.
- The native model can still fail, repeat a call ID or exhaust its unchanged iteration budget. A changed file should be read with its expected version hash. The adapter does not replace the native agent loop or disable its replay behavior.
- Verification normally reuses successful fingerprint-bound evidence. The fresh browser acceptance in this incident was performed independently against the Lab task's exact result. No physical iPhone test is claimed.
- Existing release drift behavior remains fail-closed; immutable configuration snapshots across republish are still broader CONVERGENCE work. Finish active tasks before publishing agent changes.

Reproducible UI driver: `dev/convergence_vision_lab_e2e.cjs` (`VISION_LAB_MODE=fresh|full`). Independent browser driver: `dev/convergence_vision_browser.cjs` with `VISION_LAB_RUN_ID` set to the successful task; its helper reads only that experimental Lab result. Bearer URLs, correlation proofs, cookies and private traces remain outside Git. Sanitized browser/job evidence is retained in the owner deployment workspace.

Before-state backup: `/opt/nova-convergence/backups/vision-lab-fix-20261211T113906Z`. The old failed records and intermediate failure were preserved. Do not restore or restart production to roll back an experimental controller change.

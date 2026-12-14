# AFTERLIGHT catalog repair and approval preflight

11 December 2026. Experimental Lab only; no AFTERLIGHT execution or paid generation.

## Confirmed cause

The catalog row existed, was enabled and approved, but pinned creative release `34395a0f-f4c6-482c-8344-7aca1d50f9e5`. The owner had published `cc75f569-cf47-4727-907b-19f5692b45cf`. The existing version-specific authorization correctly hid the mismatch from discovery and rejected invocation. Publication alone does not approve a new release. No credential, project-isolation or runtime-access change was needed to repair discovery.

The actual failed Lab task was `e0cb6a2f8e4c4d6cbc75829804a4fa7b`, project **11**, **PROJECT AFTERLIGHT NOVA**. This differs from the older project 9 also named AFTERLIGHT; verification used the actual benchmark project.

| Execution | Confirmed result |
|---|---|
| 527 | Classification succeeded; native provenance was present. |
| 528 | Paid service wrapper reached catalog validation; 403 `service not approved or release changed`. |
| 529 | Discovery through the same approval-gated tool returned an empty eligible catalog. |
| 530 | Legacy runtime lookup succeeded; runtime reachability was not the catalog failure. |

Native timeline and Lab events show three distinct owner approvals: `nova_service` invocation, `nova_service` list, and a fallback `nova_runtime` list. Approving these operations did not update catalog authorization. The paid tool's boolean native approval happened before backend availability validation, so even read-only discovery and doomed invocation requested approval.

## Applied repair

- Reapproved only the existing `godot.creative` registration for exact published version **`cc75f569-cf47-4727-907b-19f5692b45cf`** through n8n's public Data Table API. Preserved schema, budgets, runtime policy, wrapper pin and completion contract.
- The published creative nodes/connections/settings were not edited or published. Their observed SHA-256 remained **`57f27a2da5bf83d461076d2ab158f338181948efa79365bd3b8f595f15741d39`**. Models and creative logic were untouched.
- Added `nova_services`, a two-node read-only workflow over the existing authenticated capability endpoint: workflow **`hmGOVnOQBeaQkcVX`**, pinned version **`e36906d6-0a43-4120-bf98-c128fe9db25c`**. Its identity is server-enforced `read_only`; it cannot invoke a service, mint a delegation or execute code.
- NOVA Experimental remains **`GXHGwomKEuYbdZNG`**, published agent version **`98e100b2-b8bc-482a-b1ce-314806126b37`** after the additive discovery tool/instructions. Its model, skills, memory and other settings were preserved. `nova_service.requireApproval` and existing runtime approvals remain **true**.
- Before displaying a paid service approval, NOVA checks availability and bounded inputs, and records the exact approved release/input digest. It checks them again before native approval resume and at invocation. An unavailable service, release drift or unverified lookup produces a blocked result with no actionable approval, no native model resume and no service call.
- UI approval controls render only in `waiting_approval`, preventing stale buttons while running or after a failure.

A blocked native approval is deliberately not auto-approved or automatically resumed/denied through the model. The canonical task closes as unverified, releases the Lab slot and records the reason. Its abandoned native checkpoint has no active runtime lease. A revision opens a fresh native conversation while retaining project files, task history and revision linkage, avoiding an orphaned approval loop. Ordinary successful sessions retain their existing continuity.

## Live zero-paid-call evidence

Authenticated mobile Lab browser, project **11** selected:

- **GODOT Creative Pipeline is visible** in Services.
- `POST /autopilot/api/convergence/services/godot.creative/preflight` returns **200**, `eligible:true`, `invoked:false`, project **11**, exact approved version **cc75f569…**, native approval and active-parent requirements retained.
- Anonymous preflight returns **401**.
- Project task IDs before/after are identical. No AFTERLIGHT task was admitted or launched.

Local sanitized evidence: `synapse/evidence/catalog-afterlight-preflight.json` in the operator workspace; screenshot `catalog-afterlight-mobile.png`. Browser driver: `dev/convergence_catalog_preflight.cjs`. It never clicks the launch button and blocks the service-run URL.

Deterministic tests cover unavailable service before approval, list misrouted to the paid tool, release/unavailability changes during approval, catalog transport failure, retained explicit approval for valid paid execution, fresh session after a blocked checkpoint, project eligibility without admission and a read-only identity attempting paid invocation. Offline full regression: **873 passed, 59 skipped**; final focused regression after transport-failure handling: **86 passed**. Frontend typecheck and Lab build passed.

The native model's tool selection and paid generation were not rerun. This verifies availability, authorization contracts and UI eligibility without claiming a completed creative benchmark.

## Handoff and next publication

For n8n Assistant: use `nova_services(lab_context)` for read-only discovery, then `nova_service` for an available service with owner-approved execution. Human execution approvals never reapprove a catalog release. If a service is unavailable, report the version/catalog blocker and stop; do not loop approvals or replace the pipeline with runtime calls.

After the owner reviews and authorizes a newly published version, use the existing root API helper via:

```sh
sudo python3 /opt/nova-convergence/source/dev/convergence_catalog_approve.py godot.creative EXACT_REVIEWED_PUBLISHED_VERSION
```

This verifies the actual published version, entry authentication/delegation guard and approved runtime wrapper. It performs a conditional **update**, not upsert; it does not alter/publish a workflow. Never approve arbitrary future versions automatically or disable native paid approval to resolve a catalog mismatch.

The previous benchmark is finished/unverified and was not resumed by this repair. A new owner request is required to launch work. Future workflow publication still requires exact catalog reapproval; full paid benchmark quality remains unverified until the owner runs it.

Backups: `/opt/nova-convergence/backups/catalog-reapproval-20261211T150022Z/`, `/opt/nova-convergence/backups/catalog-preflight-20261211T151323Z/`, and discovery/agent snapshots in the same private backup directory. Rollback only after draining Lab work; retain webhook authentication, explicit version checks and paid native approval. Production, executor configuration, creative workflow and main were not changed.


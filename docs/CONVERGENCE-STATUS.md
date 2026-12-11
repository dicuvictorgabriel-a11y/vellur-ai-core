# CONVERGENCE implementation checkpoint — 11 December 2026

Experimental work in progress. This checkpoint is not a production release or a claim of complete migration. The existing proposal and implementation specification remain the acceptance criteria.

## Working and measured

- Dedicated Compose controller/data/work volumes and an execution worker using existing NOVA images. No production database, Docker socket or provider credentials are attached to the worker.
- Native n8n agent API channel, native approval checkpoints, project-scoped runtime tool with verified native execution provenance. One logical agent loop in n8n; the facade never calls a model directly.
- Real native-agent file creation and subsequent read, after explicit approvals, followed by independent browser verification of the actual result. This proof is an interactive counter, not yet the requested Telegram image-driven playable-project proof.
- Separate mobile workspace: Chat, Projects, Services, Activity; persistent project/request receipts, revisions, attachment storage, approval UI, execution events and preview panel. Production UI remains behind the unchanged default build path.
- Approved/version-checked service registry in native n8n Data Tables, two real native service workflows and generic schema-driven forms. Full discovery/revocation acceptance remains pending.
- Shared asynchronous job/event projection and a Telegram v2 compatibility endpoint. **The existing Telegram adapter remains in stub mode.** The new endpoint has not passed live bot integration.
- Expiring opaque bearer preview/screenshot links, exact file manifests, source-hash validation, isolated preview CSP, no-referrer and no public directory listing. Capability URLs must be treated as secrets; do not commit them.
- Worker now has no network interface. Controller transport is a protected Unix socket; project processes cannot access it. Root-only supervisor secret, per-project UID, bounded commands, process cleanup and container resource limits remain enforced.

## Evidence at this checkpoint

| Check | Result | Scope / limit |
|---|---|---|
| New deterministic contracts | 15 passed | Admission, conflicts, capacity, native approvals, cancellation, release drift refusal, tool replay, revisions, binary receipts and Telegram refusal paths |
| Full backend suite | 803 passed, 59 skipped, 1 failed | 0.6 CPU test container, 324.69 s; one existing model-catalog wall-clock assertion measured 1.71 s against 1.5 s |
| Isolated performance rerun | Failed at 0.6 CPU; passed at 1 CPU | Same source/test/threshold; no performance fix or relaxed assertion was introduced |
| TypeScript and experimental frontend build | Passed | Existing dependency set; no new frontend dependencies |
| Mobile smoke | Chromium and WebKit passed | 320/390/430 px, four tabs, persistent project creation, actual service submission, no page errors or horizontal overflow; not physical iPhone validation |
| Real execution isolation | Passed | Project UID, root secret denial, protected socket denial, peer-project denial, no Docker socket, blocked outbound connection |
| Independent worker browser | Passed after resource adjustment | Actual page load, functional click, screenshot, no page errors/overflow, source unchanged; browser received bounded descriptor/thread limits separately from commands |
| Shared preview facade | Passed | Verification cache reuse, preview/screenshot without owner login, unlisted file refusal, private API requires login, CSP and no-referrer |
| Existing deployment audit | Unchanged | Existing container image/start metadata, audited NOVA source hashes and original SYNAPSE workflow versions match pre-implementation inventory |

Raw private audits, owner images, credential values and bearer URLs stay outside Git. Sanitized evidence is retained in the local deployment workspace. The complete backend run is not described as green: its CPU-sensitive failure and the 59 skipped cases remain explicit.

## Outstanding acceptance work

1. Common authoritative classification, model routing, skills and scoped knowledge policy; import actual NOVA behavior without adding a second orchestration/memory loop.
2. Immutable published agent/tool releases so in-flight tasks retain configuration A after publishing B. Current guard refuses version drift; it does **not** yet preserve a running snapshot across republish.
3. Secure standalone Agent Builder session bootstrap. Current runtime tool requires an admitted NOVA lease; Builder parity is not yet demonstrated.
4. Actual reference-image understanding and document extraction owned by n8n. Binary storage alone is not evidence that the agent saw an image; the installed native API channel accepts text input.
5. Telegram async poll/events/approval/cancel adapter, actual file transfer, bounded callback handles, truthful terminal delivery and revision continuity. Coordinate the v2 contract before changing stub to live. Delivery approval must not authorize execution.
6. Genuine live image-driven playable preview and subsequent revision from Telegram; full cancellation, expiry, failure and recovery acceptance.
7. Final source synchronization/CI, service change without restart proof, remaining mobile/browser regression and owner review. Preserve existing source and data until every replacement is validated.

## Native limits and compatibility layer

The installed public agent `/run` API does not provide the required human approval behavior. The native **API channel** does preserve approval checkpoints and is used here, without bypassing approvals or modifying n8n. Segments are synchronous and not streamed; the existing FastAPI/SQLite facade stores asynchronous receipts and progress projections. A lost transport is marked interrupted rather than blindly replaying side effects.

Cancellation invalidates the execution lease and kills project processes. A pending native checkpoint may remain inert: native cancellation/cleanup parity is still being investigated. Stale approvals cannot acquire an execution lease. Do not equate this with complete native session cleanup.

Knowledge import, ASCENSION/OpenCode behavioral parity, version snapshots and Builder parity remain acceptance gaps. The five requested reuse projects were inspected; see [reuse research](CONVERGENCE-REUSE-RESEARCH.md). No additional agent stack, database or dependency was installed from them.

## Reversible experimental deployment

The owner preview is `https://nova-lab.vellurdigital.com/autopilot/`, using the existing owner login verifier in a new isolated session database. Production credentials and sessions are not copied to the execution worker.

Deployment root: `/opt/nova-convergence`. Compose file: `/opt/nova-convergence/source/dev/convergence.compose.yaml`. Private configuration and keys remain outside the repository. Controller limits: 256 MiB / 0.3 CPU; worker: 768 MiB / 0.6 CPU / 192 processes. Normal command limits are lower than browser-verification limits. No hard per-project disk quota is claimed.

To stop the experiment without removing its data:

```sh
sudo docker compose --project-directory /opt/nova-convergence \
  -f /opt/nova-convergence/source/dev/convergence.compose.yaml stop
```

Retain the data/work volumes and private files. Do not use `down -v`. The experiment has its own Caddy hostname snippet and new n8n artifacts; removing it must target only those artifacts and validate Caddy before reload. Existing NOVA, SYNAPSE, Telegram credentials and production workflows remain untouched. No merge or production switch is authorized by this checkpoint.

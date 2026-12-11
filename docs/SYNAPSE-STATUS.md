# SYNAPSE / CONVERGENCE — implementation status

2026-12-11. Experimental work only. This branch is **not a production deployment or a completed native-agent migration**.

## Implemented and preserved

- An experimental NOVA controller integrating two real n8n workflows for configuration and asynchronous phases.
- Contract v1 hardening: typed validation, safe errors, immutable limits, consistent status responses, idempotency, atomic admission, generation/lease fences, cancellation and recovery.
- Default NOVA production behavior preserved by optional hooks; SYNAPSE frontend changes are gated by `VITE_SYNAPSE=1`.
- Tests for contract, lifecycle, continuations, corrections, cancellation, failure, finalization and replay. Existing agent and Service Desk tests remain intact.
- Inactive, credential-reference-only workflow example. Importing/publishing it is a separate action; it must not overwrite owner drafts or model/prompt choices.

The current pilot still invokes OpenCode through NOVA's existing agent infrastructure. It is not a native n8n NOVA agent. The existing generator `dev/synapse_workflows.py` records the original pilot scaffolding; use the v1 contract handoff and inactive example when preparing a reviewed workflow update, rather than regenerating over live workflows.

## Verification actually available

- Previous final hardening run: **65 focused SYNAPSE tests passed**.
- Previous broader run before two final fault-injection tests: **129 agent / Service Desk / SYNAPSE tests passed**.
- Previous full installed-source suite: **788 passed, 59 skipped, 1 pre-existing failure** (202.19 s). The failure concerns an obsolete `static/studio.html` file in the installed snapshot; its blob was unchanged. This branch does not upload that installed artifact or delete user work to mask the failure.
- Fresh local frontend TypeScript check passed during synchronization.
- Dedicated experimental GitHub CI runs the contract/agent/Service Desk regressions plus frontend typecheck/build. Its result must be read from the exact published commit; the historical results above are not represented as a fresh GitHub run.
- Read-only comparison at 07:28:30 UTC on 2026-12-11 confirmed unchanged NOVA installed revision, audited source hashes, production controller/runner/gateway and n8n container image/start metadata, and the two SYNAPSE workflow versions. No production service was restarted or workflow edited by this investigation.

No live native-agent parity, approval transport, code-execution or migration benchmark was performed during this architecture audit. Native agent execution tables were empty at the initial inventory. Prior incomplete real pilot proofs do not establish end-to-end migration success.

## Audited architecture and next step

- [Unified architecture and ownership matrix](PROJECT-CONVERGENCE.md)
- [Single subsequent implementation task, with mandatory gates](CONVERGENCE-IMPLEMENTATION.md)
- [Existing v1 request/response contract and n8n handoff](SYNAPSE-CONTRACT.md)
- [Confirmed backend root causes and historical regression results](SYNAPSE-HARDENING-RESULTS.md)
- [Sanitized installed-capability summary](synapse/capabilities.json)

Not yet implemented: native NOVA agent, full granular execution adapter, complete n8n configuration ownership, dynamic approved-service catalog, four-tab mobile NOVA UI, native-agent parity and production promotion.

The next implementation starts with an isolated vertical proof of native agent + secure runtime + asynchronous lifecycle + approvals + budget + immutable release. It proceeds to catalog and UI only after that proof passes. Production promotion requires later explicit authorization of a tested result.

## Publication boundary

The experimental branch descends from the actual upstream NOVA revision, not the synthetic local installed-snapshot commit. Only reviewed SYNAPSE deltas, tests, development helpers, this documentation and non-secret workflow references are published. Existing upstream files and history are retained. The public repository receives no databases, `.env`, keys, raw execution logs, runtime backups, installed n8n source dump or generated frontend bundle.

Experimental CI has read-only repository permissions and no deployment, release, merge or production credentials. Main and the existing production CI/release workflow remain unchanged.

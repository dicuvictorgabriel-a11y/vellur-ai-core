# Persistent Chat learning — 2026-12-09

Chat previously had Knowledge retrieval but no native action loop: remembering in a reply did not write anything.
Knowledge already supplied SQLite/FTS, project scope, versions and owner locks; workflow selection and native
OpenCode skills already supported selective loading. This change joins those paths rather than creating another
memory system or conversational execution agent. The existing skill registry supplies discovery/provenance for the
Self-Knowledge Manifest direction; catalog presence is explicitly not proof of installation in the running worker.

## Behavior and permissions

Authenticated Chat has one native function, `nova_knowledge`: skills, scoped search/read, prior task failures,
save/revise, history, rollback and retire. Scope is selected by the owner in Chat, defaults to its linked task's repo
or the workspace, and cannot be supplied by the model. Global records are readable in project scopes, but writable
only in workspace scope. Failure inspection is restricted to that project and reports evidence, not inferred causes.

Writes are restricted to Chat-created, unlocked `Known Issues` with `proposed` status. Owner decisions, promoted
records, mandatory verification/operability skills, Core files, settings, credentials and security policies are
outside these permissions. No shell, filesystem, generic HTTP or arbitrary Python tool is exposed. Recognizable
policy-weakening requests are refused, but that text filter is supplemental: structural permissions and the independent
quality gate enforce the boundary. Free text is advisory and cannot be guaranteed to contain no malicious wording.

Selected `nova-design`, `nova-game-visual`, `nova-game-feel` and `frontend-design` may receive advisory addenda.
The immutable packaged skill remains unchanged; only the selected per-task copy gets bounded, attributed notes.
Addenda are not injected into unrelated tasks or ordinary Chat retrieval. Existing generic lessons use bounded FTS
retrieval. Observation status is explicitly distinguished from verified work. Relevant lessons remain discoverable;
there is no claim that every stored lesson is loaded into every request or that an already loaded skill hot-reloads.

The existing database volume stores both lessons and atomic version snapshots. Provenance identifies conversation
and owner message; edits use optimistic concurrency. Rollback creates a new revision, retirement removes a lesson
from future retrieval, and owner deletion removes historical text too. Existing records are snapshotted lazily on
first edit. A server-generated receipt follows commit plus readback; incomplete tool responses cannot execute writes.
Models/routes without tool-call support retain ordinary Chat and cannot perform these actions. All calls still use
the configured model, routing and budget controls. There is no model replacement or mandatory escalation.

## Reuse review

[Letta](https://github.com/letta-ai/letta) redirects current development to
[letta-code](https://github.com/letta-ai/letta-code) (Apache-2.0; latest push Dec 9 at review): adopting its stateful
agent harness/server would duplicate NOVA's agent and storage lifecycle.
[Mem0](https://github.com/mem0ai/mem0) (Apache-2.0; latest push Dec 9) offers broader memory extraction and retrieval;
its README describes additional LLM extraction and embeddings/entity linking. Its managed benchmark claims do not
establish a benefit for NOVA's small owner-lesson workload. Neither package nor its installers were executed.
Reuse of Python sqlite3 transactions, existing FTS5, OpenAI-compatible native functions, Knowledge and the skill
registry adds zero runtime dependencies, services, embeddings or background inference calls.

## Evidence and limits

`tests/test_learning.py` uses the real Chat endpoint, Router native-call protocol and persistent SQLite file with a
deterministic upstream (no paid/real-model call). After learning, a fresh controller and a different conversation
retrieve and use the lesson without the original conversation; a new task receives its selected native skill addendum.
Tests also cover scope forgery, protected policies/records, stale/concurrent edits, transaction failure, rollback,
retirement, deletion, fragmented/incomplete tool streams, read-then-save usage accounting and unsupported routes.
The browser workflow test verifies scope save/reload and existing streaming/attachment behavior using Chromium.

A successful write needs one model request and a deterministic receipt, without a confirmation continuation.
Read/discovery may use up to three requests and six total actions. The tool schema plus guide is 1,404 characters on
compatible routes; normal routes without tools get no learning schema. Addenda are capped at two observations per
selected skill and 4,800 characters total per task. On this Cloud host, 100 synthetic saves plus readbacks had a
0.132 ms median; bounded retrieval had a 0.323 ms median. These are local storage microbenchmarks, not real-model or
production latency measurements. History consumes storage proportional to edits; no silent history pruning is added.

One normal Core release is necessary to install this capability. Subsequent lesson changes require no commit,
build, deployment or restart. Production/DeepSeek behavior remains unverified from this workspace; installation
continues through NOVA's owner-controlled, CI-gated release path with its existing release rollback.

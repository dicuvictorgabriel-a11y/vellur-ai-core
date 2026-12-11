# CONVERGENCE — reuse research

Inspected on 2026-12-11 alongside implementation, not as a restart. Read repository metadata, full READMEs/licenses, deployment descriptions and representative source for adapters, authorization, approvals, memory and UI. Repository popularity is context, not security evidence. None of these five stacks was installed or benchmarked on the production VPS; no upstream performance claim is represented as our measurement.

## Decisions

| Project | Licensing observed | Compatibility and maturity evidence | Decision for CONVERGENCE |
|---|---|---|---|
| [n8n-claw](https://github.com/freddy-schuetz/n8n-claw) | README declares MIT; no standalone LICENSE/notice was found in the inspected tree | Maintained workflow collection with channel adapters, memory consolidation and tool registry. Compose deploys another n8n/PostgreSQL/PostgREST stack; templates use a different agent architecture | Reuse the idea of normalized channel envelopes and explicit registry entries. Do not copy code without resolving the missing license notice; do not install its agent/memory backend |
| [AutoMaestro](https://github.com/TeoMastro/AutoMaestro) | LICENSE/LICENCE text GPLv3; package says GPL-3.0-or-later | Version 0.2.0, Next.js/Supabase/RAG and multi-company workflow assignments; Playwright tests and token-hardening migrations are present | Reuse architectural ideas: assigned active services, server-side secrets and typed result presentation. Keep NOVA React/Carbon and SQLite; no Next.js/Supabase migration or source copying |
| [Nod](https://github.com/n8n-io/nod) | Apache-2.0, with NOTICE and third-party terms | Active n8n-maintained application with security documentation, CI and evaluation scenarios. Uses Pi, Fastify/PostgreSQL/pg-boss and its own memory/trust services | Reuse exact-action approval binding, source provenance and fail-closed/replay scenarios. Do not introduce Pi or Nod's independent intelligence/memory backend beside native n8n |
| [n8n-sandbox-service](https://github.com/n8n-io/n8n-sandbox-service) | Sustainable Use License on main; `.ee` components, including Firecracker paths, have Enterprise terms. Other branches are not licensed by the inspected license | Maintained service with CI, fuzz/e2e suites and a documented isolation model. Linux quickstart requires a supported Sysbox distribution; Ubuntu 26.04 is outside its stated Ubuntu 18–24 range | Keep the existing n8n Daytona connection and NOVA runtime. Do not install Sysbox, privileged runners or a second sandbox control plane on this shared host |
| [agentchatui](https://github.com/andersoncampolina/agentchatui) | MIT license file | Version 0.1.0; latest source activity observed in July 2025. Next.js 15/React 19; no auth middleware or test/CI paths found in the inspected tree | Reuse only the broad chat/attachment/status presentation pattern. Retain NOVA's authenticated API, React 18/Carbon and cookie model |

## Security findings that affect implementation

The [n8n-claw Compose](https://github.com/freddy-schuetz/n8n-claw/blob/main/docker-compose.yml) uses an unpinned n8n image, publishes its HTTP port and sets secure cookies off in its default example. Its README also describes an optional workflow-building integration using SSH to the host. Those defaults do not meet this deployment's boundaries; its installer and credentials setup are not reused.

AutoMaestro's [trigger handler](https://github.com/TeoMastro/AutoMaestro/blob/main/src/app/api/workflows/trigger/route.ts) checks authenticated workflow assignment and uses a server-side token. However, the reviewed payload construction spreads request parameters after server identity fields. CONVERGENCE instead writes trusted task/project/actor identifiers after untrusted inputs and derives execution scope from n8n's native parent-agent metadata. We do not copy this handler. Its [token validation](https://github.com/TeoMastro/AutoMaestro/blob/main/src/lib/api/validate-workflow-token.ts) demonstrates hashing inbound per-workflow secrets, a useful pattern if separate callback capabilities are needed.

Nod's [security model](https://github.com/n8n-io/nod/blob/main/docs/src/content/docs/trust/security-model.md) separates server-held authority from model/workspace data. Its [approval rules](https://github.com/n8n-io/nod/blob/main/docs/src/content/docs/trust/approvals.mdx) bind consent to the saved action and handle changed or uncertain outcomes. We adopt these constraints in deterministic contracts and tests, not its extra trust/wording models. Its separate memory-selection and learning calls would add inference overhead and a second memory authority here.

The sandbox service's [security model](https://github.com/n8n-io/n8n-sandbox-service/blob/main/docs/security-model.md) usefully distinguishes API authentication, runner identity and execution boundaries. Its [Linux quickstart](https://github.com/n8n-io/n8n-sandbox-service/blob/main/docs/quickstart-linux.md) does not establish support for this VPS's Ubuntu release. No installer is run and no production container is stopped. Firecracker would also require suitable KVM access and the relevant license; neither is assumed.

agentchatui's [webhook handler](https://github.com/andersoncampolina/agentchatui/blob/main/src/app/api/n8nWebhook/route.ts) forwards a browser-selected webhook ID using a shared backend credential. The reviewed route does not implement NOVA's approved-service allowlist or per-project authorization. CONVERGENCE's browser therefore sends a stable approved service ID, never an arbitrary destination or credential. Its direct OpenAI path is not reused.

## Concrete reuse in the current implementation

- Channel requests use a common server-validated contract. Telegram becomes another authenticated adapter, not another agent or decision loop.
- Approved service metadata stays in n8n; NOVA renders a filtered projection. A workflow being published is not sufficient business approval.
- Approvals show the saved operation, bind to the native pending call and reject stale/duplicate decisions. No AI call is needed to interpret an Approve button.
- Projects/artifacts remain persistent workspace facts. Native n8n owns conversational/semantic memory; we do not install another RAG or memory service.
- Execution reuses the NOVA image and developer tools. File operations run as a separate project UID, with no production files, Docker socket or provider keys; no persistent DAC_OVERRIDE/FOWNER capabilities are granted.
- The installed native n8n API channel already supports authenticated conversations and approval/resume responses. It is a better fit than importing any external backend. This finding updates the earlier proposal's uncertainty about external approvals; the Public Agent `/run` limitation still exists.

## Performance and verification boundary

Adding none of these stacks avoids their additional database, queue, browser and AI processes. That is a dependency decision, not a measured percentage improvement. Local measurements must compare the experimental implementation against NOVA on the same workload/model and count auxiliary AI calls.

The first real acceptance proof used native n8n agent execution, native approvals, actual file operations in the isolated NOVA image and independent Chromium verification over HTTPS. On the VPS the page passed a working counter and 320/390/430 px overflow checks. Local access to the temporary sslip.io domain was intercepted by a network restriction page; no simulated browser success was substituted. A dedicated owned DNS name is pending for owner/mobile access and local WebKit checks.

No upstream source was copied and no new package from these projects was added. Any future direct code reuse requires an exact revision, applicable license/notice, targeted tests and measured benefit.

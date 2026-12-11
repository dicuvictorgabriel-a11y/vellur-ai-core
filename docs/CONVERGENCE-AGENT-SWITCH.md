# Owner-selected native agent — NOVA Lab

On 11 December 2026 the owner requested connecting the existing **NOVA Experimental** agent (`GXHGwomKEuYbdZNG`) to the experimental lab. It replaces `NOVA Convergence` (`wjYnZgVmqgQh2U7p`) as the lab's configured agent; the previous agent is retained for rollback. Production NOVA is unchanged.

Agent editor: https://n8n.vellurdigital.com/projects/uDPX2DrySgOiqUqa/agents/GXHGwomKEuYbdZNG

Lab: https://nova-lab.vellurdigital.com/autopilot/

## Connection changes

- Preserved the selected agent's model, credential reference, personalisation, six native skills, native memory and original classification/research tool definitions.
- Added the existing authenticated native API channel and `nova_runtime`, backed by the existing scoped execution workflow. No new executor, database or AI loop.
- Runtime calls require explicit native approval. Arbitrary web lookup calls also require approval; no research workflow content was changed.
- Appended a narrowly scoped connection note to the existing instructions: unwrap the NOVA request envelope, delegate actual work to the runtime, retain verification/honesty rules, and use relative project paths. The original decision doctrine remains intact.
- Carried forward the existing experimental native execution/budget limits where the selected draft had no explicit configuration.
- Published the two previously unpublished internal research sub-workflows in their inspected versions; the classifier and runtime were already published. No external triggers were added.
- Published selected agent version `b017ba8f-1f35-4cb0-91b8-e7adb9ce3343` and recreated only the experimental controller to load its new agent ID.

## Actual connection test

A new isolated project received a real request through NOVA Lab, bound to the selected agent and the published version above. Native approval was requested before each `write` and `read` of `connection-proof.txt`. Both operations completed with no runtime error. A separate owner-authenticated file read confirmed the exact 24-byte expected fixture, independent of the model's completion text.

This verifies the agent/channel/provenance/approval/runtime connection. It is not a full behavioral-parity, research, image or playable-project regression. The generic facade retains `unverified` for this text-only test because its independent automated gate currently covers web previews; the file connection check itself passed.

## Subsequent owner edits

Edit this same agent in n8n and **publish** the new version. Subsequent NOVA Lab requests use the published definition without a NOVA rebuild/restart. Saved drafts do not affect the lab. Finish active lab tasks before republishing: immutable in-flight release snapshots remain an outstanding migration item.

Keep the authenticated API channel and `nova_runtime` connection. A workflow calling the secure executor must remain explicitly approved in the private backend allowlist; model-supplied project IDs cannot grant access. A completely different agent ID still requires a backend switch and controller reload. There is no self-service agent selector yet.

## Rollback

Private before-state and agent configurations are stored only on the VPS under `/opt/nova-convergence/backups/agent-switch-20261211T091649Z`, root-only. Do not copy them to Git or chat. To restore the previous lab pointer, after finishing active tasks:

```sh
sudo install -o 10001 -g 10001 -m 0400 \
  /opt/nova-convergence/backups/agent-switch-20261211T091649Z/private-before.json \
  /opt/nova-convergence/private.json
sudo docker compose --project-directory /opt/nova-convergence \
  -f /opt/nova-convergence/source/dev/convergence.compose.yaml \
  up -d --force-recreate --no-deps controller
```

Projects, files and previous conversations remain on their existing experimental volumes. The selected agent remains available in n8n. Revisions under a different agent start a new native conversation rather than carrying another agent's native session across the boundary.

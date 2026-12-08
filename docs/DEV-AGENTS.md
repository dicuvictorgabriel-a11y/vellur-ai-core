# Development agents on NOVA (Claude Code + OpenAI Codex), 2026-12-08

One source of truth: `AGENTS.md` (Codex reads it automatically; `CLAUDE.md` points Claude Code to it). Update
`AGENTS.md` when a fact changes, never a per-agent copy.

## Where each agent runs

| Agent | Where | Access |
|---|---|---|
| Claude Code | claude.ai/code cloud session (phone or browser) | this repository via GitHub; no VPS |
| Codex | chatgpt.com/codex cloud tasks (ChatGPT app on iPhone, or browser), signed in with the owner's ChatGPT plan; optional `codex` CLI on the laptop | this repository via the ChatGPT GitHub connector; no VPS |

Neither agent gets SSH, the Docker socket, or production secrets (AGENTS.md "Hard rules"). Server facts come from the owner's
dashboard (Settings → System & versions → Activity) or commands the owner runs and pastes.

## Isolation

- One branch per agent and task: `claude/<topic>` and `codex/<topic>`, always from the latest `main`. Never push to
  another agent's branch, never force-push, merge only through a pull request whose `tests` workflow passed.
- Cloud tasks of both agents run in separate containers, so they never share a working tree.
- On one machine (laptop), use a worktree per agent: `git worktree add ../nova-codex -b codex/<topic> origin/main`.
- Before opening a PR, merge the latest `main` into the branch and run `bash dev/test.sh`.
- Two agents should not edit the same files at the same time. When that is unavoidable, the second PR rebases on the first
  after it merges.

## Codex cloud environment (set once at chatgpt.com/codex → Environments)

Repository `dicuvictorgabriel-a11y/vellur-ai-core`. Setup script:

```bash
python3 -m venv .venv && .venv/bin/pip install -q -r autopilot/requirements-dev.txt
(cd frontend && npm ci --no-audit --no-fund)
```

Test commands: `bash dev/test.sh`, `cd frontend && npm run typecheck`. Internet: package registries only. No secrets
are needed for the tests (they never reach real providers).

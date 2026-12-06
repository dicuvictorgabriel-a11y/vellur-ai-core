# Task recovery after restarts (2026-11-16)

## The failure
"Error. The server restarted while this task was running. Send a follow-up to continue." This text came from
`AgentManager.recover()`, which runs when the **controller** (container `vellur-ai-autopilot`) starts. It marked every
in-flight task failed and **cancelled the agent in the runner** (container `agent`), although the runner is a separate
container whose OpenCode process may still have been working.

## Findings (code and failure-injection tests; production logs still needed)
1. **Controller restart = task killed.** Any controller restart (release install, `vac restart`, out-of-memory kill,
   crash) ended the running task, even when the runner was healthy.
2. **The agent's model token lived only in the controller's memory**, so a surviving agent could not call models after
   a controller restart.
3. **The runner saved the OpenCode session id only when a run ended.** If the runner container itself died mid-run,
   the session was lost and the task could not be continued at all. (Found by the real-process test below.)
4. **Memory pressure on the controller (256 MB limit):** the conversation card fetched up to 5000 events (each up to
   ~6 KB of tool output) every 3 s while a task ran. For a long task that is tens of MB built per poll — a plausible
   contributor to an out-of-memory kill, **not proven**.

Because a manual "continue" worked in the incident, the runner still had the session in memory: the evidence points to
a **controller-only restart**. What restarted it (release install, OOM, crash) must be confirmed from the server.

### Commands for the owner (read-only, on the VPS)
```bash
sudo docker inspect vellur-ai-autopilot --format 'started={{.State.StartedAt}} restarts={{.RestartCount}} oom={{.State.OOMKilled}} exit={{.State.ExitCode}}'
sudo journalctl -k --since "2 days ago" | grep -iE "oom|killed process" | tail -20
sudo docker events --since 48h --filter container=vellur-ai-autopilot --filter event=die --filter event=start --filter event=oom --until 0s
sudo journalctl -u vac-autoupdate --since "2 days ago" | tail -40   # release installs (if the unit exists)
free -m; sudo docker stats --no-stream
```
After this release: Activity shows a boot event per controller start ("clean shutdown" vs "UNCLEAN stop", memory at
the last heartbeat, release change), and `GET /autopilot/api/diagnostics/restarts` lists the last 30 boots and the
interrupted tasks.

## Recovery architecture
- The runner (own container) executes the agent; the controller only watches it. A run's context is persisted:
  `task_run_<id>` (run number, start time, cost at start), the event cursor (`tasks.cursor`), the model token hash
  (`kv proxy_token_<sha256>`), recovery attempts (`task_recoveries_<id>`). The runner persists its task state and now
  the session id as soon as it is known.
- On controller start, each in-flight task is recovered **in the background** (startup is not blocked):
  - runner says the run is still going → **re-attach**: keep importing events from the cursor; limits use the
    persisted start time and cost. No prompt is sent again.
  - runner says the run ended meanwhile → collect the result normally.
  - the agent process itself was interrupted (runner restarted) and a session exists → **automatic resume** of the same
    OpenCode session with a recovery prompt: inspect the workspace first, do not repeat finished writes or side effects,
    then finish the task. At most **2** automatic resumes per task; only when the agent workspace is available and the
    monthly budget is not used up (model calls still go through routing, allowance and limits).
  - the run never started (no session, never sent to a model) → start it again (nothing to duplicate).
  - task was being stopped → stays stopped. Publication in progress → paused for the owner ("verify GitHub before
    retrying"), never repeated blindly.
  - otherwise → a clear message: why, files are kept, and **Resume** (send a follow-up).
- The owner sees real states: "Execution was interrupted… checking the agent workspace", then "Reconnected: the agent
  kept working…" or "Workspace restored. Continuing from the last verified step (automatic recovery n of 2)".
- A normal shutdown no longer revokes the agent's model token (it may still be working); the token is revoked when the
  run really ends.

## Validation
- `tests/test_recovery_integration.py` uses the **real runner process** (`agent/runner.py`) and a fake OpenCode that
  writes files and runs a long tool:
  1. controller killed mid-tool, runner alive → re-attached, finished, OpenCode started once, every event imported once,
     token revoked at the end;
  2. controller and runner killed (SIGKILL) mid-tool → resumed automatically (2 runs, no owner message), step 1 not
     repeated, cost recorded once;
  3. resume limit reached → stops with a clear Resume message.
- `tests/test_health.py`: clean vs unclean boot records, release change, diagnostics endpoint.
- Not validated on the VPS or with real models.

## Known limitations
- If the controller restarts while the runner is also unavailable for ~2 minutes, the task ends with a Resume message.
- A file write that OpenCode was in the middle of when killed may be partial; the recovery prompt makes the agent check
  the workspace, but this is the agent's judgement, not a transaction.
- Reservations for automatic routing are in memory; in-flight reservations are dropped on restart (their usage is
  still recorded by the provider call that completes or fails).

## Lost agent workspace during a run (owner report 2026-12-03)

Seen: during a run the controller got "unknown task" from the runner. Every **Retry** then repeated "the workspace of
this task no longer exists … (only the latest tasks are kept)". That message was wrong (the 12-task limit was not the
cause) and Retry could never succeed.

- **Root cause.** Not confirmed yet. It needs the agent's logs from that time (`sudo vac logs agent`) and the install
  history (Activity → NOVA version). What *is* verified: an update rebuilds the agent image (minutes) after checking
  only once that no task runs, so a task started during the build was killed when `vac agent enable` recreated the
  container.
- **Fixed:**
  - `vac agent enable` waits (up to 45 min, `VAC_AGENT_WAIT`) while the agent reports a running task before it
    recreates the container.
  - The runner logs which tasks it reloaded at start and every workspace `cleanup` removes. A 404 now carries the
    runner's start time and whether the task folder exists; the controller's message names a restart instead of the
    12-task limit.
  - A follow-up (Revise/Retry/question) first asks the runner whether it still has the execution and its session. If
    it does not, the request continues in a **new execution** (event `workspace_lost`), with the objective and the
    previous outcome, and says plainly that unpublished files from the lost workspace are gone.

## Incident 2026-12-05: restart loop while verifying a Godot Xbox build

- **Seen:** an Xbox request alternated every ~30 s between "NOVA is verifying the result" and "Execution was
  interrupted: the NOVA controller restarted", without end.
- **Cause (measured here, not on the server):** after verification the controller fetches the Xbox package and signs
  and inspects it with openappx, which holds the whole package in memory several times. For the 16 MB PROVING GROUND
  package that is ≈ +130 MB in the controller process, over the 256 MB container limit → OOM kill → restart →
  recovery collected the finished run and verified (and signed) again. Kit packages are a few KB, so it never showed
  before Godot. The server's boot records (Activity: "UNCLEAN stop" with memory) are the confirmation to look for.
- **Fixed:**
  - Signing runs in a child process (`app/xbox_sign.py`, peak 134 MB for that package) that raises its own
    `oom_score_adj` to 1000, so if memory runs out the signer is killed, the build is recorded as failed ("signing ran
    out of memory") and the controller keeps running. It also no longer blocks the event loop.
  - The controller container limit is 512 MB (the VPS has 7.7 GB).
  - Verification of one run is attempted at most twice across controller restarts (`task_verifying_<id>`); after that
    the result is `unverified` with a blocker that explains it, and a follow-up message verifies again.
- **Follow-up (same day): Cancel did not reach the task, and the fix could not install.** During recovery a task is
  in state `recovering`, which the request's Cancel and the task page's Stop button did not count as running, so the
  request showed *cancelled* while the task kept looping. The release installer waits while any task is unfinished,
  so the release with the fix waited too. Now `recovering` counts as running (Cancel and Stop reach it), a task
  stopped while its result is collected or verified ends `cancelled` (no verification, no correction), and the
  installer's note names the unfinished task ids. Way out for a server that has the old code: on the VPS,
  `sudo vac autoupdate install <commit> --force` (manual approval; skips the wait).

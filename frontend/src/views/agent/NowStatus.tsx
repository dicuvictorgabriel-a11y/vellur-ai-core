import { useEffect, useState } from "react";
import type { AgentEvent, AgentTask, TaskQuality } from "../../api/types";
import { humanError } from "../../attention";
import { RUNNING_STATES as RUNNING } from "../../live";
import { duration } from "../../utils";

/** What runs inside the task right now (the runner reads it from /proc: OpenCode reports a command only when it ends). */
export type LiveProcess = { cmd: string; cpu_s: number; elapsed_s: number };

const FAILED = new Set(["failed", "timeout", "over_budget"]);
/** After this long without a new event the banner says so plainly (the model may be slow or stuck). */
const QUIET_S = 180;

function useNow(active: boolean, ms = 5000): number {
  const [now, setNow] = useState(() => Date.now() / 1000);
  useEffect(() => {
    setNow(Date.now() / 1000);
    if (!active) return;
    const t = window.setInterval(() => { if (!document.hidden) setNow(Date.now() / 1000); }, ms);
    return () => window.clearInterval(t);
  }, [active, ms]);
  return now;
}

const oneLine = (text: string, max = 140) => {
  const line = text.replace(/[#*`>_]+/g, " ").replace(/\s+/g, " ").trim();
  return line.length > max ? `${line.slice(0, max - 1)}…` : line;
};

/** A plain sentence for the latest step of the agent. */
export function stepText(e: AgentEvent | undefined): string {
  if (!e) return "";
  const d = (e.data || {}) as Record<string, unknown>;
  const kind = String(e.kind || "");
  if (kind === "tool") {
    const tool = String(d.tool || "tool");
    const input = (d.input || {}) as Record<string, unknown>;
    const what = String(d.title || input.description || input.command || input.filePath || input.pattern || "");
    const verb: Record<string, string> = { bash: "Ran", read: "Read", edit: "Edited", write: "Wrote", grep: "Searched", glob: "Listed",
      todowrite: "Updated the plan", webfetch: "Fetched", list: "Listed", task: "Delegated" };
    return oneLine(`${verb[tool] || `Used ${tool}`}${what && tool !== "todowrite" ? `: ${what}` : ""}`);
  }
  if (kind === "thinking") return "Thinking";
  if (kind === "text") return oneLine(String(d.text || ""));
  if (kind === "step") return "Finished a step, waiting for the model";
  return oneLine(String(d.text || d.message || d.title || kind));
}

/** The one place that says what the agent is doing now, how long it has worked, and whether it has finished. */
export function NowStatus({ task, events, live, next, starting }: {
  task: AgentTask | null;
  events: AgentEvent[];
  live: LiveProcess[];
  /** The request is queued for a new execution that has not started yet (shown instead of the previous run). */
  starting?: boolean;
  /** What the owner should do next (from the request), shown under a finished run. */
  next?: string;
}) {
  const state = String(task?.state || "");
  const running = RUNNING.has(state);
  const now = useNow(running);
  if (starting && !running) {
    return (
      <div className="ws-now is-live" role="status" data-testid="now-status">
        <div className="ws-now-head"><span className="n-dot is-ok is-live" /><b>Starting</b></div>
        <p className="ws-now-line">NOVA is starting the agent for this request.</p>
      </div>
    );
  }
  if (!task) return <div className="ws-now is-muted" role="status" data-testid="now-status"><div className="ws-now-head"><b>Not started yet</b></div>{next ? <p className="ws-now-sub ws-now-next">Next: {next}</p> : null}</div>;

  const started = Number(task.started || task.created || 0);
  const ended = Number(task.ended || task.finished || 0);
  const meaningful = [...events].reverse().find((e) => ["tool", "text", "thinking", "error", "notice"].includes(String(e.kind)));
  const last = events[events.length - 1];
  const quiet = last ? now - Number(last.ts) : started ? now - started : 0;

  if (running) {
    const proc = live[0];
    const stalled = !proc && quiet > QUIET_S;
    return (
      <div className={`ws-now ${stalled ? "is-warn" : "is-live"}`} role="status" data-testid="now-status">
        <div className="ws-now-head">
          <span className={`n-dot ${stalled ? "is-warn" : "is-ok is-live"}`} />
          <b>{state === "publishing" ? "Publishing" : state === "cancelling" ? "Stopping" : state === "queued" ? "Queued" : "Working"}</b>
          {started ? <span className="ws-now-time">for {duration(now - started)}</span> : null}
        </div>
        <p className="ws-now-line">
          {proc ? <>Running now: <code>{oneLine(proc.cmd, 90)}</code> · {duration(proc.elapsed_s)}</> : meaningful ? <>Last step: {stepText(meaningful)}</> : "Starting…"}
        </p>
        <p className="ws-now-sub">
          {stalled
            ? `No new step for ${duration(quiet)}. The model may be slow; you can wait or stop the agent.`
            : `Last update ${last ? duration(quiet) : "—"} ago. You can leave this page: the work continues on the server.`}
        </p>
      </div>
    );
  }

  const took = started && ended && ended - started >= 1 ? ` · took ${duration(ended - started)}` : "";
  const q = task.quality && "delivery" in task.quality ? (task.quality as TaskQuality).delivery : "";
  let tone = "ok";
  let title = "Finished";
  let line = "";
  if (FAILED.has(state)) {
    tone = "bad";
    title = "Stopped";
    line = `${humanError(task)}.`;
  } else if (state === "cancelled") {
    tone = "muted";
    title = "Stopped";
    line = "The agent was stopped before it finished.";
  } else if (task.outcome && task.outcome !== "completed") {
    tone = "warn";
    title = "Finished, not complete";
    line = String(task.why || `Outcome: ${task.outcome}.`);
  } else if (q === "verified") {
    line = "Done, and NOVA verified the result.";
  } else if (q === "unverified") {
    tone = "warn";
    line = "Done, but NOVA could not verify everything. See Verification in Overview.";
  } else if (q === "failed") {
    tone = "bad";
    title = "Finished, checks failed";
    line = "NOVA's checks failed. See Verification in Overview.";
  } else {
    line = String(task.why || "The agent finished its run.");
  }
  return (
    <div className={`ws-now is-${tone}`} role="status" data-testid="now-status">
      <div className="ws-now-head">
        <span className={`n-dot is-${tone}`} />
        <b>{title}</b>
        <span className="ws-now-time">{took.replace(/^ · /, "")}</span>
      </div>
      <p className="ws-now-line">{oneLine(line, 260)}</p>
      {next ? <p className="ws-now-sub ws-now-next">Next: {next}</p> : null}
    </div>
  );
}

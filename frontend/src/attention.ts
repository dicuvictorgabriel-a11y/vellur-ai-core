import type { AgentTask } from "./api/types";
import { RUNNING_STATES } from "./live";

/**
 * Attention model for Mission Control, derived only from stored task fields.
 *   active   — the agent is running (never hidden, never dismissable)
 *   review   — finished with changes that are not on GitHub yet
 *   failure  — failed in the last 72 hours and not acknowledged
 *   history  — older or acknowledged failures and reviews (kept one click away)
 */
export type AttentionGroup = "active" | "review" | "failure" | "history";

export interface AttentionItem {
  task: AgentTask;
  group: AttentionGroup;
  label: string;
  summary: string;
  raw: string;
  tone: "ok" | "warn" | "bad" | "accent";
}

const FAILED = new Set(["failed", "timeout", "over_budget"]);
const RECENT_S = 72 * 3600;

/** A short, human sentence for a failure; the raw text stays available in details. */
export function humanError(task: AgentTask): string {
  const raw = String(task.error || task.why || "");
  const state = String(task.state || "");
  if (state === "timeout") return "Hit the time limit before finishing";
  if (state === "over_budget") return "Stopped at the cost limit";
  if (/code -9\b|exit(ed)? (with )?(code )?137|out of memory|OOM/i.test(raw)) return "Stopped: the workspace ran out of memory";
  if (/unreachable|ReadError|ConnectError|connection (refused|reset)/i.test(raw)) return "The agent workspace could not be reached";
  if (/too many changed files/i.test(raw)) return "Too many changed files (a dependency folder?)";
  if (/rate limit|429/i.test(raw)) return "The model provider rate-limited the run";
  if (/budget/i.test(raw)) return "Stopped by a budget limit";
  if (!raw) return "The run stopped before finishing";
  const first = raw.split(/[.;(\n]/)[0].trim();
  return first.length > 90 ? `${first.slice(0, 88)}…` : first || "The run stopped before finishing";
}

export function taskTitle(task: AgentTask): string {
  const text = String(task.title || task.prompt || `Task ${task.id}`).replace(/\s+/g, " ").trim();
  return text.replace(/^#+\s*/, "");
}

export function classifyTasks(tasks: AgentTask[], acked: Set<number>, now = Date.now() / 1000): AttentionItem[] {
  const out: AttentionItem[] = [];
  for (const task of tasks) {
    const state = String(task.state || "");
    const age = now - Number(task.updated || task.created || 0);
    const raw = String(task.error || "");
    if (RUNNING_STATES.has(state)) {
      out.push({ task, group: "active", label: "In progress", summary: "The agent is working on it", raw, tone: "ok" });
    } else if (state === "done" && Number(task.files_changed || 0) > 0 && !task.pr_url) {
      out.push({
        task,
        group: acked.has(task.id) ? "history" : "review",
        label: "Ready to review",
        summary: `${task.files_changed} changed file${task.files_changed === 1 ? "" : "s"} · not on GitHub yet`,
        raw,
        tone: "warn",
      });
    } else if (FAILED.has(state)) {
      const recent = age < RECENT_S && !acked.has(task.id);
      out.push({ task, group: recent ? "failure" : "history", label: "Failed", summary: humanError(task), raw, tone: "bad" });
    }
  }
  const order: AttentionGroup[] = ["active", "review", "failure", "history"];
  return out.sort(
    (a, b) => order.indexOf(a.group) - order.indexOf(b.group) || Number(b.task.updated || 0) - Number(a.task.updated || 0),
  );
}

export function parseAcked(raw: unknown): Set<number> {
  return new Set(
    String(raw || "")
      .split(",")
      .map((x) => Number(x))
      .filter((n) => Number.isInteger(n) && n > 0),
  );
}

export function formatAcked(ids: Set<number>): string {
  return [...ids].sort((a, b) => b - a).slice(0, 300).join(",");
}

/** The same attention model over Service Desk requests (what Home shows). */
export interface TicketAttention {
  ticket: import("./api/types").Ticket;
  group: AttentionGroup;
  label: string;
  summary: string;
  raw: string;
  tone: "ok" | "warn" | "bad" | "accent";
}

export function classifyTickets(tickets: import("./api/types").Ticket[], acked: Set<number>, now = Date.now() / 1000): TicketAttention[] {
  const out: TicketAttention[] = [];
  for (const t of tickets) {
    const age = now - Number(t.updated || t.created || 0);
    const raw = String(t.execution?.error || "");
    if (["queued", "in_progress", "revision_requested"].includes(t.status)) {
      out.push({ ticket: t, group: "active", label: "In progress", summary: t.revision > 1 ? `Revision ${t.revision}` : "NOVA is working on it", raw, tone: "ok" });
    } else if (t.status === "ready_for_review") {
      const files = Number(t.execution?.files_changed || 0);
      out.push({ ticket: t, group: acked.has(t.id) ? "history" : "review", label: "Ready for review",
        summary: files ? `${files} changed file${files === 1 ? "" : "s"}` : "Result ready", raw, tone: "warn" });
    } else if (t.status === "waiting_input") {
      const recent = age < RECENT_S && !acked.has(t.id);
      const summary = t.execution && FAILED.has(String(t.execution.state)) ? humanError(t.execution as unknown as AgentTask) : "Waiting for your instructions";
      out.push({ ticket: t, group: recent ? "failure" : "history", label: "Needs input", summary, raw, tone: "bad" });
    }
  }
  const order: AttentionGroup[] = ["active", "review", "failure", "history"];
  return out.sort((a, b) => order.indexOf(a.group) - order.indexOf(b.group) || Number(b.ticket.updated || 0) - Number(a.ticket.updated || 0));
}

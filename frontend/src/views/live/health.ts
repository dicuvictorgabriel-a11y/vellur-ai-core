/** Live Game runtime health (docs/RUNTIME-INTEGRITY.md). "Running" only says the frame is up; health comes from what
 *  the game reports: its snapshots (nova_live.gd, twice a second), uncaught exceptions and console errors (nova-live.js).
 *  Same signature and source rules as agent/nova-webcheck, so the page and NOVA's sustained check agree. */

export type Source = "game" | "engine" | "bridge" | "browser";
export type Level = "error" | "warning";

export interface Signature {
  sig: string;
  text: string;
  level: Level;
  source: Source;
  count: number;
  first: number; // ms (Date.now)
  last: number;
}

export interface Diagnostics {
  sigs: Record<string, Signature>;
  recent: number[]; // timestamps of the last errors (bounded)
  errors: number;
  warnings: number;
  crashed: boolean;
}

export type Health = "stopped" | "starting" | "healthy" | "warnings" | "degraded" | "error_storm" | "unresponsive" | "crashed";

export const HEALTH_LABEL: Record<Health, string> = {
  stopped: "Stopped",
  starting: "Starting",
  healthy: "Running · healthy",
  warnings: "Running · with errors",
  degraded: "Running · degraded",
  error_storm: "Runtime error storm",
  unresponsive: "Unresponsive",
  crashed: "Crashed",
};

const MAX_SIGS = 200;
const MAX_RECENT = 400;
const STORM_WINDOW_MS = 10_000;
const STORM_RATE = 1; // errors per second over the window
const UNRESPONSIVE_MS = 8_000;
const BOOT_LIMIT_MS = 90_000;
const CRASH = /RuntimeError: (unreachable|memory access out of bounds|index out of bounds)|Aborted\(|\babort\(|out of memory/i;

export function signature(text: string): string {
  return String(text || "").split("\n")[0].trim()
    .replace(/0x[0-9a-f]+/gi, "#")
    .replace(/\b\d+(\.\d+)?\b/g, "#")
    .replace(/\[[A-Za-z]+:#\]/g, "[obj]")
    .replace(/@[A-Za-z_]*@#/g, "@node")
    .slice(0, 220);
}

export function sourceOf(text: string): Source {
  const t = String(text || "");
  if (/nova-live\.js|__novaLive/.test(t)) return "bridge";
  if (/^(SCRIPT ERROR|USER ERROR|USER WARNING)/m.test(t) || /res:\/\/[^\s]+\.gd/.test(t)) return "game";
  if (/^(ERROR|WARNING):/m.test(t) || /\bat: [\w:]+ \(/.test(t)) return "engine";
  return "browser";
}

export function levelOf(text: string, given: Level): Level {
  if (/^(WARNING|USER WARNING):/.test(text)) return "warning";
  if (/^(ERROR|SCRIPT ERROR|USER ERROR):/.test(text)) return "error";
  return given;
}

export const emptyDiagnostics = (): Diagnostics => ({ sigs: {}, recent: [], errors: 0, warnings: 0, crashed: false });

/** Adds `count` occurrences of one message (aggregated: the count is kept, the text once). Returns a new object. */
export function record(d: Diagnostics, text: string, given: Level, count = 1, at = Date.now()): Diagnostics {
  const t = String(text || "").slice(0, 800);
  if (!t.trim() || count < 1) return d;
  const level = levelOf(t, given);
  const sig = signature(t);
  const key = `${level}|${sig}`;
  const sigs = { ...d.sigs };
  const prev = sigs[key];
  if (prev) sigs[key] = { ...prev, count: prev.count + count, last: at };
  else if (Object.keys(sigs).length < MAX_SIGS) sigs[key] = { sig, text: t, level, source: sourceOf(t), count, first: at, last: at };
  const recent = level === "error" ? [...d.recent, ...Array(Math.min(count, 50)).fill(at)].slice(-MAX_RECENT) : d.recent;
  return {
    sigs,
    recent,
    errors: d.errors + (level === "error" ? count : 0),
    warnings: d.warnings + (level === "warning" ? count : 0),
    crashed: d.crashed || (level === "error" && CRASH.test(t)),
  };
}

export function rate(d: Diagnostics, now = Date.now()): number {
  const n = d.recent.filter((t) => now - t <= STORM_WINDOW_MS).length;
  return Math.round((n / (STORM_WINDOW_MS / 1000)) * 10) / 10;
}

export function summary(d: Diagnostics, now = Date.now()) {
  const list = Object.values(d.sigs).sort((a, b) => b.count - a.count);
  const errs = list.filter((s) => s.level === "error");
  const bySource = errs.reduce<Record<string, number>>((o, s) => ({ ...o, [s.source]: (o[s.source] || 0) + s.count }), {});
  return {
    list,
    errors: d.errors,
    warnings: d.warnings,
    unique: errs.length,
    rate: rate(d, now),
    last: errs.length ? Math.max(...errs.map((s) => s.last)) : null,
    top: errs[0] || null,
    bySource,
  };
}

export function health(o: {
  running: boolean;
  ready: boolean;
  startedAt: number;
  lastStateAt: number;
  fps: number | null;
  diag: Diagnostics;
  visible: boolean;
  now?: number;
}): Health {
  const now = o.now ?? Date.now();
  if (!o.running) return "stopped";
  if (o.diag.crashed) return "crashed";
  if (!o.ready) return now - o.startedAt > BOOT_LIMIT_MS ? "unresponsive" : "starting";
  if (o.visible && o.lastStateAt && now - o.lastStateAt > UNRESPONSIVE_MS) return "unresponsive";
  if (rate(o.diag, now) >= STORM_RATE) return "error_storm";
  if (o.diag.recent.some((t) => now - t <= 60_000)) return "warnings";
  if (o.fps !== null && o.fps < 20) return "degraded";
  return "healthy";
}

/** Plain text for a revision request: the actual messages, aggregated, most frequent first. */
export function report(d: Diagnostics, max = 15): string {
  const s = summary(d);
  if (!s.list.length) return "No errors or warnings were reported by the game in this session.";
  const lines = [
    `Errors: ${s.errors} (${s.unique} unique), warnings: ${s.warnings}; recent rate ${s.rate}/s; by source: ${
      Object.entries(s.bySource).map(([k, v]) => `${k} ${v}`).join(", ") || "none"}.`,
  ];
  for (const g of s.list.slice(0, max)) {
    lines.push(`- ${g.level} ×${g.count} [${g.source}] first ${new Date(g.first).toISOString().slice(11, 19)}, last ${
      new Date(g.last).toISOString().slice(11, 19)} UTC:`);
    lines.push(...g.text.split("\n").slice(0, 6).map((l) => `    ${l.slice(0, 300)}`));
  }
  if (s.list.length > max) lines.push(`… and ${s.list.length - max} more signatures.`);
  return lines.join("\n");
}

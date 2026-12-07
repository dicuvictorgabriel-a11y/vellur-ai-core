import { useCallback, useEffect, useRef, useState } from "react";
import { emptyDiagnostics, record, type Diagnostics } from "./health";

/** The game runs in a sandboxed frame (opaque origin): the only link is postMessage (docs/LIVE-GAME-STUDIO.md).
 *  Everything the frame sends is untrusted data from agent-written code: it is shown or attached, never executed. */

export interface PadState {
  axes: number[]; // lx, ly, rx, ry in -1..1
  buttons: number[]; // 17 values 0..1 in the W3C standard order
}

export interface GameState {
  t?: number;
  fps?: number;
  frame_ms?: number;
  physics_ms?: number;
  draw_calls?: number;
  scene?: string;
  paused?: boolean;
  enemies?: number;
  probes?: Record<string, Record<string, unknown>>;
  [key: string]: unknown;
}

export interface LiveEvidence {
  build: unknown;
  runtime: Record<string, unknown>;
  last: GameState | null;
  states: GameState[];
  errors: { t: number; level: string; text: string }[];
  log_tail: { t: number; level: string; text: string }[];
  inputs: unknown[];
}

const TIMEOUT_MS = 20000;

export function useGameBridge(frame: React.RefObject<HTMLIFrameElement | null>, key: string) {
  const [ready, setReady] = useState(false);
  const [last, setLast] = useState<GameState | null>(null);
  const [diag, setDiag] = useState<Diagnostics>(emptyDiagnostics);
  const [lastStateAt, setLastStateAt] = useState(0);
  const pending = useRef(new Map<number, [(v: unknown) => void, (e: Error) => void, number]>());
  const seq = useRef(0);
  // Game Studio (docs/GAME-STUDIO.md): edits the owner makes in the scene (a tap that selects, a handle drag).
  const studioListeners = useRef(new Set<(data: Record<string, unknown>) => void>());

  useEffect(() => {
    setReady(false);
    setLast(null);
    setDiag(emptyDiagnostics());
    setLastStateAt(0);
    const waiting = pending.current;
    const onMessage = (event: MessageEvent) => {
      const win = frame.current?.contentWindow;
      if (!win || event.source !== win) return;
      const m = event.data as { nova?: string; id?: number; ok?: boolean; result?: unknown; error?: string; event?: string; state?: GameState;
        text?: string; items?: { text?: string; level?: string; count?: number }[]; data?: unknown };
      if (!m || typeof m !== "object" || m.nova !== "live") return;
      if (m.event === "ready") setReady(true);
      else if (m.event === "studio") {
        if (m.data && typeof m.data === "object") studioListeners.current.forEach((fn) => fn(m.data as Record<string, unknown>));
      }
      else if (m.event === "state" && m.state && typeof m.state === "object") {
        setReady(true);
        setLast(m.state);
        setLastStateAt(Date.now());
      } else if (m.event === "error") {
        // An uncaught exception in the frame (every build's nova-live.js sends these).
        setDiag((d) => record(d, String(m.text || "Uncaught error"), "error"));
      } else if (m.event === "console" && Array.isArray(m.items)) {
        // Console errors/warnings of the game and the engine, aggregated by the frame once a second (newer builds).
        const items = m.items.slice(0, 50);
        setDiag((d) => items.reduce((next, it) => record(next, String(it.text || ""), it.level === "warning" ? "warning" : "error",
          Math.max(1, Math.min(100000, Number(it.count) || 1))), d));
      }
      else if (typeof m.id === "number") {
        const w = waiting.get(m.id);
        if (!w) return;
        waiting.delete(m.id);
        window.clearTimeout(w[2]);
        if (m.ok) w[0](m.result);
        else w[1](new Error(String(m.error || "the game did not answer")));
      }
    };
    window.addEventListener("message", onMessage);
    return () => {
      window.removeEventListener("message", onMessage);
      waiting.forEach(([, reject, timer]) => {
        window.clearTimeout(timer);
        reject(new Error("the game was closed"));
      });
      waiting.clear();
    };
  }, [frame, key]);

  const call = useCallback(<T,>(cmd: string, ...args: unknown[]): Promise<T> => {
    const win = frame.current?.contentWindow;
    if (!win) return Promise.reject(new Error("the game is not running"));
    const id = ++seq.current;
    return new Promise<T>((resolve, reject) => {
      const timer = window.setTimeout(() => {
        pending.current.delete(id);
        reject(new Error(`the game did not answer (${cmd})`));
      }, TIMEOUT_MS);
      pending.current.set(id, [resolve as (v: unknown) => void, reject, timer]);
      win.postMessage({ nova: "live", id, cmd, args }, "*");
    });
  }, [frame]);

  /** Fire-and-forget for controller frames (many per second): no reply bookkeeping. */
  const send = useCallback((cmd: string, ...args: unknown[]) => {
    frame.current?.contentWindow?.postMessage({ nova: "live", id: 0, cmd, args }, "*");
  }, [frame]);

  /** Game Studio: one command to the game's NovaStudioBridge (Unity builds with NOVA's kit). */
  const studio = useCallback(<T,>(cmd: string, ...args: unknown[]): Promise<T> => call<T>("studio", cmd, args), [call]);

  const onStudio = useCallback((fn: (data: Record<string, unknown>) => void) => {
    studioListeners.current.add(fn);
    return () => { studioListeners.current.delete(fn); };
  }, []);

  return { ready, last, errors: diag.errors, diag, lastStateAt, call, send, studio, onStudio };
}

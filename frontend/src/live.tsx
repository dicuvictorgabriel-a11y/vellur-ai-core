import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { api } from "./api/client";
import type { AgentState, Status, TicketList } from "./api/types";

/**
 * One shared, light refresh of the controller status, agent executions and Service Desk requests for the whole shell
 * (navigation badges, system pill, Mission Control, command palette). Refreshes every 30 s only while the
 * page is visible, and on demand; screens with live streams keep their own fast polling.
 */
interface LiveValue {
  status: Status | null;
  agent: AgentState | null;
  tickets: TicketList | null;
  error: string;
  loading: boolean;
  refresh: () => void;
}

const LiveContext = createContext<LiveValue>({ status: null, agent: null, tickets: null, error: "", loading: true, refresh: () => {} });

export const RUNNING_STATES = new Set(["running", "working", "started", "publishing", "cancelling", "queued", "recovering"]);

export function LiveProvider({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<Status | null>(null);
  const [agent, setAgent] = useState<AgentState | null>(null);
  const [tickets, setTickets] = useState<TicketList | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const busy = useRef(false);

  const refresh = useCallback(() => {
    if (busy.current) return;
    busy.current = true;
    void Promise.allSettled([api.status(), api.agent(), api.tickets()])
      .then(([s, a, t]) => {
        if (s.status === "fulfilled") setStatus(s.value);
        if (a.status === "fulfilled") setAgent(a.value);
        if (t.status === "fulfilled") setTickets(t.value);
        setError(s.status === "rejected" ? String((s.reason as Error)?.message || s.reason) : "");
      })
      .finally(() => {
        busy.current = false;
        setLoading(false);
      });
  }, []);

  useEffect(() => {
    refresh();
    const timer = window.setInterval(() => {
      if (document.visibilityState === "visible") refresh();
    }, 30_000);
    const onVisible = () => document.visibilityState === "visible" && refresh();
    document.addEventListener("visibilitychange", onVisible);
    window.addEventListener("hashchange", refresh);
    return () => {
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", onVisible);
      window.removeEventListener("hashchange", refresh);
    };
  }, [refresh]);

  const value = useMemo(() => ({ status, agent, tickets, error, loading, refresh }), [status, agent, tickets, error, loading, refresh]);
  return <LiveContext.Provider value={value}>{children}</LiveContext.Provider>;
}

export function useLive(): LiveValue {
  return useContext(LiveContext);
}

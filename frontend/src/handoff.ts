/**
 * In-memory hand-off between screens (Mission Control composer → Chat / Agent, Chat → Agent task).
 * Lives only for this page session: nothing is written to browser storage or the URL.
 */
export interface Handoff {
  text: string;
  repo?: string;
  source?: string;
}

const box: Record<string, Handoff | undefined> = {};

export function setHandoff(target: "chat" | "task", value: Handoff): void {
  box[target] = value;
}

/** Read once per navigation. Cleared on the next tick so React StrictMode's double initialisers both see it. */
export function takeHandoff(target: "chat" | "task"): Handoff | undefined {
  const value = box[target];
  if (value) window.setTimeout(() => {
    if (box[target] === value) box[target] = undefined;
  }, 0);
  return value;
}

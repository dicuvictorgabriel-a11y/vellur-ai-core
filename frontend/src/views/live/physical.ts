import { useEffect, useRef, useState } from "react";
import type { PadState } from "./bridge";

/** Physical controllers seen by THIS page (the top-level NOVA page), forwarded into the game frame.
 *
 *  Owner report 2026-12-06 (iPhone, Safari): in the Live Game page neither the touch controller nor a physical Xbox
 *  controller moved the game, while the same build in a new tab worked with the controller. A sandboxed frame does not
 *  always get gamepad input itself (the browser may give it only to the page or the frame that has focus), so the
 *  page reads the controller and sends it like the touch controller does. If the frame also sees the controller, the
 *  game gets the same input twice on two devices, which games that read actions treat as one. */

export type Physical = { id: string; state: PadState };

const idle = (s: PadState) => s.axes.every((a) => Math.abs(a) < 0.12) && s.buttons.every((b) => b < 0.05);

function read(): Physical | null {
  let pads: (Gamepad | null)[] = [];
  try {
    pads = Array.from(navigator.getGamepads?.() || []);
  } catch {
    return null;
  }
  const pad = pads.find((p) => p && p.connected && !String(p.id).startsWith("NOVA virtual"));
  if (!pad) return null;
  const axes = [0, 1, 2, 3].map((i) => Math.max(-1, Math.min(1, Number(pad.axes[i]) || 0)));
  const buttons = Array.from({ length: 17 }, (_, i) => Math.max(0, Math.min(1, Number(pad.buttons[i]?.value) || (pad.buttons[i]?.pressed ? 1 : 0))));
  return { id: String(pad.id), state: { axes, buttons } };
}

/** Polls the page's controllers on each animation frame while `active` and the tab is visible; calls `onChange` when
 *  the state changes (null when the controller is idle or gone). Returns the controller's name for the toolbar. */
export function usePhysicalPad(active: boolean, onChange: (s: PadState | null) => void): string {
  const [name, setName] = useState("");
  const last = useRef("");
  const cb = useRef(onChange);
  cb.current = onChange;
  useEffect(() => {
    if (!active) return;
    let raf = 0;
    const tick = () => {
      raf = requestAnimationFrame(tick);
      if (document.hidden) return;
      const p = read();
      setName((n) => (n === (p?.id || "") ? n : p?.id || ""));
      const state = p && !idle(p.state) ? p.state : null;
      const key = state ? state.axes.map((a) => a.toFixed(2)).join(",") + "|" + state.buttons.map((b) => b.toFixed(2)).join(",") : "";
      if (key === last.current) return;
      last.current = key;
      cb.current(state);
    };
    raf = requestAnimationFrame(tick);
    return () => {
      cancelAnimationFrame(raf);
      if (last.current) cb.current(null);
      last.current = "";
    };
  }, [active]);
  return name;
}

/** One controller state from the touch controller and the physical one: buttons and triggers take the stronger
 *  value, each stick the input that is moved further. */
export function mergePads(a: PadState | null, b: PadState | null): PadState | null {
  if (!a) return b;
  if (!b) return a;
  const stick = (i: number) => (Math.hypot(a.axes[i], a.axes[i + 1]) >= Math.hypot(b.axes[i], b.axes[i + 1])
    ? [a.axes[i], a.axes[i + 1]] : [b.axes[i], b.axes[i + 1]]);
  return { axes: [...stick(0), ...stick(2)], buttons: Array.from({ length: 17 }, (_, i) => Math.max(a.buttons[i] || 0, b.buttons[i] || 0)) };
}

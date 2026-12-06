import { useCallback, useEffect, useRef, useState } from "react";
import { B, compose, emptyInput, type PadInput, type PadSettings } from "./pad";

/** On-screen Xbox controller. Every control tracks its own pointer (multitouch: move a stick, hold LT and press A at
 *  once); state is sent as a standard gamepad on each animation frame while something changes. Everything is released
 *  when a pointer is cancelled, the window loses focus, the tab is hidden, or the pad is closed: no stuck buttons. */

type Owner = { kind: "stick"; side: "left" | "right"; cx: number; cy: number; r: number }
  | { kind: "trigger"; which: "lt" | "rt"; top: number; height: number }
  | { kind: "button"; index: number };

export function VirtualPad({ settings, onState, onRelease }: {
  settings: PadSettings;
  onState: (s: { axes: number[]; buttons: number[] }) => void;
  onRelease: () => void;
}) {
  const input = useRef<PadInput>(emptyInput());
  const owners = useRef(new Map<number, Owner>());
  const frame = useRef(0);
  const [view, setView] = useState<PadInput>(emptyInput());
  const settingsRef = useRef(settings);
  settingsRef.current = settings;

  const flush = useCallback(() => {
    if (frame.current) return;
    frame.current = requestAnimationFrame(() => {
      frame.current = 0;
      const i = input.current;
      onState(compose(i, settingsRef.current));
      setView({ left: [...i.left] as [number, number], right: [...i.right] as [number, number], lt: i.lt, rt: i.rt, pressed: new Set(i.pressed) });
    });
  }, [onState]);

  const releaseAll = useCallback(() => {
    owners.current.clear();
    input.current = emptyInput();
    setView(emptyInput());
    onRelease();
  }, [onRelease]);

  useEffect(() => {
    const hidden = () => { if (document.hidden) releaseAll(); };
    window.addEventListener("blur", releaseAll);
    document.addEventListener("visibilitychange", hidden);
    return () => {
      window.removeEventListener("blur", releaseAll);
      document.removeEventListener("visibilitychange", hidden);
      if (frame.current) cancelAnimationFrame(frame.current);
      releaseAll();
    };
  }, [releaseAll]);

  const apply = (o: Owner, e: React.PointerEvent | PointerEvent) => {
    const i = input.current;
    if (o.kind === "stick") {
      const dx = (e.clientX - o.cx) / o.r;
      const dy = (e.clientY - o.cy) / o.r;
      const m = Math.hypot(dx, dy);
      const v: [number, number] = m > 1 ? [dx / m, dy / m] : [dx, dy];
      if (o.side === "left") i.left = v; else i.right = v;
    } else if (o.kind === "trigger") {
      // Analog: pressing near the top is a light pull, sliding down pulls further (the bottom is fully pressed).
      const v = Math.min(1, Math.max(0.05, (e.clientY - o.top) / o.height));
      i[o.which] = Math.round(v * 100) / 100;
    }
  };

  const down = (o: Owner) => (e: React.PointerEvent) => {
    e.preventDefault();
    (e.currentTarget as Element).setPointerCapture?.(e.pointerId);
    const r = (e.currentTarget as Element).getBoundingClientRect();
    const owner: Owner = o.kind === "stick" ? { ...o, cx: r.left + r.width / 2, cy: r.top + r.height / 2, r: r.width / 2 }
      : o.kind === "trigger" ? { ...o, top: r.top, height: r.height } : o;
    owners.current.set(e.pointerId, owner);
    if (owner.kind === "button") input.current.pressed.add(owner.index);
    else apply(owner, e);
    flush();
  };
  const move = (e: React.PointerEvent) => {
    const o = owners.current.get(e.pointerId);
    if (!o || o.kind === "button") return;
    apply(o, e);
    flush();
  };
  const up = (e: React.PointerEvent) => {
    const o = owners.current.get(e.pointerId);
    if (!o) return;
    owners.current.delete(e.pointerId);
    const i = input.current;
    if (o.kind === "button") {
      // Another finger may still hold the same button.
      if (![...owners.current.values()].some((x) => x.kind === "button" && x.index === o.index)) i.pressed.delete(o.index);
    } else if (o.kind === "stick") {
      if (o.side === "left") i.left = [0, 0]; else i.right = [0, 0];
    } else i[o.which] = 0;
    flush();
  };
  const handlers = { onPointerMove: move, onPointerUp: up, onPointerCancel: up, onLostPointerCapture: up };

  const btn = (index: number, label: string, cls = "") => (
    <button type="button" key={label} className={`lv-btn ${cls}${view.pressed.has(index) ? " is-on" : ""}`} aria-label={label}
      aria-pressed={view.pressed.has(index)} onPointerDown={down({ kind: "button", index })} {...handlers}
      onContextMenu={(e) => e.preventDefault()}>{label}</button>
  );
  const stick = (side: "left" | "right") => {
    const v = side === "left" ? view.left : view.right;
    return (
      <div className="lv-stick" role="slider" aria-label={`${side === "left" ? "Left" : "Right"} stick`} aria-valuetext={`${v[0].toFixed(2)}, ${v[1].toFixed(2)}`}
        data-stick={side} onPointerDown={down({ kind: "stick", side, cx: 0, cy: 0, r: 1 })} {...handlers}>
        <span className="lv-knob" style={{ transform: `translate(${v[0] * 38}%, ${v[1] * 38}%)` }} />
      </div>
    );
  };
  const trigger = (which: "lt" | "rt") => {
    const v = view[which];
    return (
      <div className={`lv-trigger${v > 0 ? " is-on" : ""}`} role="slider" aria-label={which === "lt" ? "Left trigger" : "Right trigger"}
        aria-valuemin={0} aria-valuemax={1} aria-valuenow={v} data-trigger={which}
        onPointerDown={down({ kind: "trigger", which, top: 0, height: 1 })} {...handlers}>
        <span className="lv-fill" style={{ height: `${v * 100}%` }} />
        <b>{which.toUpperCase()}</b>
      </div>
    );
  };

  const leftCluster = (
    <div className="lv-cluster is-move">
      {stick("left")}
      <div className="lv-dpad" aria-label="D-pad">
        {btn(B.Up, "Up", "is-up")}{btn(B.Left, "Left", "is-left")}{btn(B.Right, "Right", "is-right")}{btn(B.Down, "Down", "is-down")}
      </div>
      {btn(B.LS, "LS", "is-small is-ls")}
    </div>
  );
  const rightCluster = (
    <div className="lv-cluster is-act">
      <div className="lv-face" aria-label="Face buttons">
        {btn(B.Y, "Y", "is-y")}{btn(B.X, "X", "is-x")}{btn(B.B, "B", "is-b")}{btn(B.A, "A", "is-a")}
      </div>
      {stick("right")}
      {btn(B.RS, "RS", "is-small is-rs")}
    </div>
  );
  const swapped = settings.layout === "swapped";
  return (
    <div className={`lv-pad${swapped ? " is-swapped" : ""}`} data-testid="virtual-pad"
      style={{ opacity: settings.opacity, ["--lv-scale" as string]: String(settings.size) }}>
      <div className="lv-shoulders is-left">{trigger("lt")}{btn(B.LB, "LB", "is-bumper")}</div>
      <div className="lv-shoulders is-right">{btn(B.RB, "RB", "is-bumper")}{trigger("rt")}</div>
      <div className="lv-center">{btn(B.View, "View", "is-small")}{btn(B.Menu, "Menu", "is-small")}</div>
      {swapped ? rightCluster : leftCluster}
      {swapped ? leftCluster : rightCluster}
    </div>
  );
}

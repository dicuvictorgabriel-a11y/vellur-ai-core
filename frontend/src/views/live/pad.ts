/** Touch Xbox controller model: W3C "standard" gamepad indices, so the engine reads it like a physical pad. */

export const B = {
  A: 0, B: 1, X: 2, Y: 3, LB: 4, RB: 5, LT: 6, RT: 7, View: 8, Menu: 9, LS: 10, RS: 11,
  Up: 12, Down: 13, Left: 14, Right: 15,
} as const;

export interface PadSettings {
  opacity: number; // 0.2..1
  size: number; // 0.7..1.4
  deadzone: number; // 0..0.4 (radial)
  sensitivity: number; // 0.5..2 (right stick: camera)
  layout: "standard" | "swapped"; // swapped: sticks change sides (left-handed)
}

export const DEFAULT_PAD: PadSettings = { opacity: 0.7, size: 1, deadzone: 0.12, sensitivity: 1, layout: "standard" };

const COOKIE = "nova_pad";

const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v));

/** Settings live in a cookie (the dashboard never uses localStorage). */
export function loadPad(): PadSettings {
  try {
    const m = document.cookie.match(new RegExp("(?:^|; )" + COOKIE + "=([^;]*)"));
    if (!m) return DEFAULT_PAD;
    const [o, s, d, v, l] = decodeURIComponent(m[1]).split(":");
    return {
      opacity: clamp(Number(o) || DEFAULT_PAD.opacity, 0.2, 1),
      size: clamp(Number(s) || DEFAULT_PAD.size, 0.7, 1.4),
      deadzone: clamp(Number.isFinite(Number(d)) ? Number(d) : DEFAULT_PAD.deadzone, 0, 0.4),
      sensitivity: clamp(Number(v) || DEFAULT_PAD.sensitivity, 0.5, 2),
      layout: l === "swapped" ? "swapped" : "standard",
    };
  } catch {
    return DEFAULT_PAD;
  }
}

export function savePad(p: PadSettings): void {
  const value = [p.opacity, p.size, p.deadzone, p.sensitivity, p.layout].map(String).join(":");
  document.cookie = `${COOKIE}=${encodeURIComponent(value)}; path=/; max-age=31536000; samesite=lax`;
}

/** Radial deadzone with rescaling (no jump at the edge), then sensitivity, clamped to the unit circle. */
export function shapeStick(x: number, y: number, deadzone: number, sensitivity = 1): [number, number] {
  const mag = Math.hypot(x, y);
  if (mag <= deadzone || mag === 0) return [0, 0];
  const scaled = Math.min(1, ((Math.min(mag, 1) - deadzone) / (1 - deadzone)) * sensitivity);
  const r = (n: number) => Math.round(n * 1000) / 1000;
  return [r((x / mag) * scaled), r((y / mag) * scaled)];
}

export interface PadInput {
  left: [number, number];
  right: [number, number];
  lt: number;
  rt: number;
  pressed: Set<number>;
}

export function emptyInput(): PadInput {
  return { left: [0, 0], right: [0, 0], lt: 0, rt: 0, pressed: new Set() };
}

/** Raw touch input → the gamepad state sent to the game. */
export function compose(input: PadInput, s: PadSettings): { axes: number[]; buttons: number[] } {
  const [lx, ly] = shapeStick(input.left[0], input.left[1], s.deadzone);
  const [rx, ry] = shapeStick(input.right[0], input.right[1], s.deadzone, s.sensitivity);
  const buttons = Array(17).fill(0) as number[];
  input.pressed.forEach((i) => {
    if (i >= 0 && i < 17) buttons[i] = 1;
  });
  buttons[B.LT] = Math.round(clamp(input.lt, 0, 1) * 100) / 100;
  buttons[B.RT] = Math.round(clamp(input.rt, 0, 1) * 100) / 100;
  return { axes: [lx, ly, rx, ry], buttons };
}

import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { api } from "./api/client";

/*
 * NOVA Material Depth: the physical "feel" of surfaces, independent of the colour theme.
 * A material defines light, depth, edges, texture and geometry for each surface ROLE (structure rail, panels,
 * raised tiles, controls). Every colour comes from the active theme's Carbon tokens (--cds-*) and accent
 * (--nova-accent), optionally replaced by a custom accent, so any palette works with any material.
 * Stored as "<id>:<depth>:<transparency>:<edge>:<texture>[:<accent hex>]" in the nova_material cookie (first paint)
 * and the ui_material server setting (every device). No localStorage.
 */

export interface MaterialDef {
  id: string;
  name: string;
  note: string;
}

export const MATERIALS: MaterialDef[] = [
  { id: "aluminium", name: "Aluminium", note: "Satin machined metal, broad soft reflections." },
  { id: "glass", name: "Glass", note: "Smoked optical glass over soft ambient light." },
  { id: "polymer", name: "Frosted", note: "Diffused translucent polymer, tactile and calm." },
  { id: "graphite", name: "Graphite", note: "Deep liquid graphite with slow tonal sheen." },
  { id: "ceramic", name: "Ceramic", note: "Matte mineral composite, quiet for reading." },
  { id: "resin", name: "Resin", note: "Lightly tinted optical resin with lit edges." },
  { id: "flat", name: "Flat", note: "Plain Carbon surfaces, no depth effects." },
];

/** Accent presets offered next to the theme's own accent (any hex can be chosen too). */
export const ACCENTS: Array<{ id: string; name: string; hex: string }> = [
  { id: "lavender", name: "Lavender Pearl", hex: "b9a6ff" },
  { id: "lime", name: "Acid Lime", hex: "c6f432" },
  { id: "coral", name: "Electric Coral", hex: "ff6b5e" },
  { id: "cyan", name: "Ice Cyan", hex: "4fd8eb" },
  { id: "amber", name: "Amber", hex: "f5a54a" },
];

export interface MaterialPrefs {
  id: string;
  intensity: number;
  transparency: number;
  edge: number;
  texture: number;
  accent: string; // "" = the theme's own accent, else 6 lowercase hex digits
}

export const DEFAULT_MATERIAL: MaterialPrefs = { id: "glass", intensity: 70, transparency: 45, edge: 60, texture: 30, accent: "" };
const COOKIE = "nova_material";
const IDS = new Set(MATERIALS.map((m) => m.id));

const clamp = (n: number) => (Number.isFinite(n) ? Math.min(100, Math.max(0, Math.round(n))) : 0);
const cleanHex = (v: string) => {
  const h = (v || "").replace(/^#/, "").toLowerCase();
  return /^[0-9a-f]{6}$/.test(h) ? h : "";
};

export function parseMaterial(raw: string): MaterialPrefs {
  const parts = (raw || "").split(":");
  const id = parts[0];
  if (!IDS.has(id)) return { ...DEFAULT_MATERIAL };
  const nums = parts.slice(1, 5);
  const d = DEFAULT_MATERIAL;
  const at = (i: number, fallback: number) => (nums[i] !== undefined && nums[i] !== "" ? clamp(Number(nums[i])) : fallback);
  return {
    id,
    intensity: at(0, d.intensity),
    transparency: at(1, d.transparency),
    edge: at(2, d.edge),
    texture: at(3, d.texture),
    accent: cleanHex(parts[5] || ""),
  };
}

export function formatMaterial(p: MaterialPrefs): string {
  const base = `${p.id}:${clamp(p.intensity)}:${clamp(p.transparency)}:${clamp(p.edge)}:${clamp(p.texture)}`;
  const hex = cleanHex(p.accent);
  return hex ? `${base}:${hex}` : base;
}

/** Text colour that stays readable on an accent fill (WCAG relative luminance). */
export function inkFor(hex: string): string {
  const n = parseInt(hex, 16);
  const lin = (c: number) => {
    const s = c / 255;
    return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
  };
  const L = 0.2126 * lin((n >> 16) & 255) + 0.7152 * lin((n >> 8) & 255) + 0.0722 * lin(n & 255);
  return L > 0.36 ? "#111111" : "#ffffff";
}

const ACCENT_VARS = [
  "--nova-accent",
  "--nova-accent-ink",
  "--nova-accent-soft",
  "--cds-button-primary",
  "--cds-button-primary-hover",
  "--cds-button-primary-active",
  "--cds-interactive",
  "--cds-focus",
  "--cds-link-primary",
  "--cds-link-primary-hover",
  "--cds-border-interactive",
  "--cds-icon-interactive",
  "--cds-text-on-color",
];

export function applyMaterial(p: MaterialPrefs): void {
  const root = document.documentElement;
  root.dataset.material = p.id;
  root.style.setProperty("--mat-intensity", String(p.intensity / 100));
  root.style.setProperty("--mat-transparency", String(p.transparency / 100));
  root.style.setProperty("--mat-edge", String(p.edge / 100));
  root.style.setProperty("--mat-texture", String(p.texture / 100));
  const hex = cleanHex(p.accent);
  if (!hex) {
    ACCENT_VARS.forEach((k) => root.style.removeProperty(k));
    delete root.dataset.accent;
    return;
  }
  const c = `#${hex}`;
  const ink = inkFor(hex);
  root.dataset.accent = "custom";
  root.style.setProperty("--nova-accent", c);
  root.style.setProperty("--nova-accent-ink", ink);
  root.style.setProperty("--nova-accent-soft", `color-mix(in srgb, ${c} 22%, var(--cds-background))`);
  root.style.setProperty("--cds-button-primary", c);
  root.style.setProperty("--cds-button-primary-hover", `color-mix(in srgb, ${c}, white 12%)`);
  root.style.setProperty("--cds-button-primary-active", `color-mix(in srgb, ${c}, black 12%)`);
  root.style.setProperty("--cds-interactive", c);
  root.style.setProperty("--cds-focus", c);
  root.style.setProperty("--cds-link-primary", `color-mix(in srgb, ${c}, var(--cds-text-primary) 25%)`);
  root.style.setProperty("--cds-link-primary-hover", c);
  root.style.setProperty("--cds-border-interactive", c);
  root.style.setProperty("--cds-icon-interactive", c);
  root.style.setProperty("--cds-text-on-color", ink);
}

function readCookie(): string {
  try {
    const match = document.cookie.match(/(?:^|; )nova_material=([^;]*)/);
    return match ? decodeURIComponent(match[1]) : "";
  } catch {
    return "";
  }
}

interface MaterialContextValue {
  material: MaterialPrefs;
  setMaterial: (next: Partial<MaterialPrefs>, persist?: boolean) => void;
  reset: () => void;
  adopt: (raw: string) => void;
}

const MaterialContext = createContext<MaterialContextValue | null>(null);

export function MaterialProvider({ children }: { children: ReactNode }) {
  const [material, setState] = useState<MaterialPrefs>(() => parseMaterial(readCookie()));

  useEffect(() => applyMaterial(material), [material]);

  const persist = useCallback((p: MaterialPrefs) => {
    const value = formatMaterial(p);
    try {
      document.cookie = `${COOKIE}=${encodeURIComponent(value)}; path=/; max-age=31536000; samesite=lax`;
    } catch {
      /* sandboxed previews have no cookie access */
    }
    void api.updateSettings({ ui_material: value }).catch(() => undefined);
  }, []);

  const setMaterial = useCallback(
    (next: Partial<MaterialPrefs>, save = true) => {
      setState((current) => {
        const merged = { ...current, ...next };
        if (save) persist(merged);
        return merged;
      });
    },
    [persist],
  );

  const reset = useCallback(() => setMaterial({ ...DEFAULT_MATERIAL }), [setMaterial]);

  // First visit on this device: adopt the material another device saved on the server (called after login).
  const adopt = useCallback((raw: string) => {
    if (!readCookie() && raw) setState(parseMaterial(raw));
  }, []);

  const value = useMemo(() => ({ material, setMaterial, reset, adopt }), [material, setMaterial, reset, adopt]);
  return <MaterialContext.Provider value={value}>{children}</MaterialContext.Provider>;
}

export function useMaterial(): MaterialContextValue {
  const value = useContext(MaterialContext);
  if (!value) throw new Error("useMaterial must be used inside MaterialProvider");
  return value;
}

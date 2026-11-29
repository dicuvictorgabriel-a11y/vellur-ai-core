import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { api } from "./api/client";

/*
 * NOVA Material Depth: the physical "feel" of surfaces, independent of the colour theme.
 * A material only defines light, depth, edges and texture; every colour it uses comes from the active theme's
 * Carbon tokens (--cds-*) and accent (--nova-accent), so any palette works with any material.
 * Stored as "<id>:<intensity>:<transparency>:<edge>:<texture>" (0–100) in the nova_material cookie (first paint)
 * and the ui_material server setting (every device). No localStorage.
 */

export interface MaterialDef {
  id: string;
  name: string;
  note: string;
}

export const MATERIALS: MaterialDef[] = [
  { id: "flat", name: "Carbon Flat", note: "Original Carbon surfaces, no depth effects." },
  { id: "aluminium", name: "Machined Aluminium", note: "Satin metal, fine directional grain, crisp top edge." },
  { id: "glass", name: "Smoked Optical Glass", note: "Translucent layers with restrained edge light." },
  { id: "polymer", name: "Frosted Polymer", note: "Soft, diffused, tactile and quiet." },
  { id: "graphite", name: "Liquid Graphite", note: "Deep metallic gradients with a slow sheen." },
  { id: "ceramic", name: "Ceramic Composite", note: "Matte mineral surfaces, soft rounded geometry." },
  { id: "resin", name: "Optical Resin", note: "Accent-tinted clear material with thick lit edges." },
];

export interface MaterialPrefs {
  id: string;
  intensity: number;
  transparency: number;
  edge: number;
  texture: number;
}

export const DEFAULT_MATERIAL: MaterialPrefs = { id: "aluminium", intensity: 60, transparency: 35, edge: 55, texture: 40 };
const COOKIE = "nova_material";
const IDS = new Set(MATERIALS.map((m) => m.id));

const clamp = (n: number) => (Number.isFinite(n) ? Math.min(100, Math.max(0, Math.round(n))) : 0);

export function parseMaterial(raw: string): MaterialPrefs {
  const [id, ...nums] = (raw || "").split(":");
  if (!IDS.has(id)) return { ...DEFAULT_MATERIAL };
  const [intensity, transparency, edge, texture] = nums.map(Number);
  const d = DEFAULT_MATERIAL;
  return {
    id,
    intensity: nums.length > 0 ? clamp(intensity) : d.intensity,
    transparency: nums.length > 1 ? clamp(transparency) : d.transparency,
    edge: nums.length > 2 ? clamp(edge) : d.edge,
    texture: nums.length > 3 ? clamp(texture) : d.texture,
  };
}

export function formatMaterial(p: MaterialPrefs): string {
  return `${p.id}:${clamp(p.intensity)}:${clamp(p.transparency)}:${clamp(p.edge)}:${clamp(p.texture)}`;
}

export function applyMaterial(p: MaterialPrefs): void {
  const root = document.documentElement;
  root.dataset.material = p.id;
  root.style.setProperty("--mat-intensity", String(p.intensity / 100));
  root.style.setProperty("--mat-transparency", String(p.transparency / 100));
  root.style.setProperty("--mat-edge", String(p.edge / 100));
  root.style.setProperty("--mat-texture", String(p.texture / 100));
}

function readCookie(): string {
  const match = document.cookie.match(/(?:^|; )nova_material=([^;]*)/);
  return match ? decodeURIComponent(match[1]) : "";
}

interface MaterialContextValue {
  material: MaterialPrefs;
  setMaterial: (next: Partial<MaterialPrefs>, persist?: boolean) => void;
  reset: () => void;
}

const MaterialContext = createContext<MaterialContextValue | null>(null);

export function MaterialProvider({ children }: { children: ReactNode }) {
  const [material, setState] = useState<MaterialPrefs>(() => parseMaterial(readCookie()));

  useEffect(() => applyMaterial(material), [material]);

  const persist = useCallback((p: MaterialPrefs) => {
    const value = formatMaterial(p);
    document.cookie = `${COOKIE}=${encodeURIComponent(value)}; path=/; max-age=31536000; samesite=lax`;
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

  // Another device chose a material: adopt it when this browser has no explicit choice yet.
  useEffect(() => {
    const onSettings = (event: Event) => {
      const detail = (event as CustomEvent<{ ui_material?: string }>).detail || {};
      if (detail.ui_material && !readCookie()) setState(parseMaterial(detail.ui_material));
    };
    window.addEventListener("nova-settings", onSettings);
    return () => window.removeEventListener("nova-settings", onSettings);
  }, []);

  const value = useMemo(() => ({ material, setMaterial, reset }), [material, setMaterial, reset]);
  return <MaterialContext.Provider value={value}>{children}</MaterialContext.Provider>;
}

export function useMaterial(): MaterialContextValue {
  const value = useContext(MaterialContext);
  if (!value) throw new Error("useMaterial must be used inside MaterialProvider");
  return value;
}

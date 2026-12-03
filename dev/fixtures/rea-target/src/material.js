// Interactive material editor: maps two controls to a CSS "satin metal" look.
export function materialStyle(roughness, metalness) {
  const r = Math.min(1, Math.max(0, roughness));
  const m = Math.min(1, Math.max(0, metalness));
  const highlight = Math.round(255 - r * 120);
  const spread = 20 + r * 60;
  const base = Math.round(90 + m * 80);
  return {
    background: `linear-gradient(135deg, rgb(${highlight},${highlight},${highlight}) 0%, rgb(${base},${base},${base + 8}) ${spread}%, rgb(40,40,48) 100%)`,
    boxShadow: `inset 0 1px 0 rgba(255,255,255,${(0.6 - r * 0.4).toFixed(2)})`,
  };
}
export const PRESETS = { satin: [0.35, 0.9], brushed: [0.55, 0.8], mirror: [0.05, 1], ceramic: [0.8, 0.05] };

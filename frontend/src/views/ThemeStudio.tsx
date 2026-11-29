import { useState } from "react";
import { Slider } from "@carbon/react";
import { Bot, Chat, Checkmark, Dashboard, Folder, Meter, Money, Renew } from "@carbon/icons-react";
import { ACCENTS, DEFAULT_MATERIAL, MATERIALS, formatMaterial, parseMaterial, useMaterial, type MaterialPrefs } from "../material";
import { THEMES, useTheme } from "../theme";

const KNOBS: Array<{ key: keyof Pick<MaterialPrefs, "intensity" | "transparency" | "edge" | "texture">; label: string; help: string }> = [
  { key: "intensity", label: "Material intensity", help: "Light, reflections and depth" },
  { key: "transparency", label: "Transparency", help: "How much ambient light shows through" },
  { key: "edge", label: "Edge light", help: "Top highlights and lit rims" },
  { key: "texture", label: "Texture", help: "Satin brushing and grain" },
];

type Tab = "material" | "palette" | "adjust";

export function ThemeStudio() {
  const { theme, preference, system, setTheme, setSystem, setFollowSystem } = useTheme();
  const { material, setMaterial, reset } = useMaterial();
  const [tab, setTab] = useState<Tab>("material");
  const recipe = formatMaterial(material);
  const darkId = preference.startsWith("system:") ? preference.slice(7).split("/")[0] : theme.mode === "dark" ? theme.id : "obsidian";
  const lightId = preference.startsWith("system:") ? preference.slice(7).split("/")[1] : theme.mode === "light" ? theme.id : "porcelain";

  return (
    <div className="nova-view ts">
      <header className="ag-head">
        <div>
          <span className="n-eyebrow"><span className="mc-rule" />Appearance</span>
          <h1 className="n-title">Theme Studio</h1>
          <p className="n-sub">Colour and material are independent. Any palette works with any material; changes apply live and are saved for every device.</p>
        </div>
      </header>

      <div className="ts-grid">
        <section className="n-panel ts-editor" aria-label="Appearance editor">
          <div className="n-seg ts-tabs" role="tablist" aria-label="Editor sections">
            {([["material", "Material"], ["palette", "Palette"], ["adjust", "Customize"]] as const).map(([id, label]) => (
              <button key={id} type="button" role="tab" aria-selected={tab === id} onClick={() => setTab(id)}>{label}</button>
            ))}
          </div>

          {tab === "material" ? (
            <>
              <h2 className="ts-h">Material</h2>
              <div className="ts-materials nova-material-grid" role="radiogroup" aria-label="Materials">
                {MATERIALS.map((m) => (
                  <button
                    key={m.id}
                    type="button"
                    role="radio"
                    aria-checked={material.id === m.id}
                    aria-label={`${m.name}: ${m.note}`}
                    className={`ts-material nova-material-card${material.id === m.id ? " is-active" : ""}`}
                    onClick={() => setMaterial({ id: m.id })}
                  >
                    <span className="ts-swatch" data-swatch={m.id} aria-hidden="true" />
                    <span className="ts-material-name">{m.name}</span>
                  </button>
                ))}
              </div>
              <p className="ts-note">{MATERIALS.find((m) => m.id === material.id)?.note}</p>
              <h2 className="ts-h">Accent</h2>
              <div className="ts-accents" role="radiogroup" aria-label="Accent colour">
                <button type="button" role="radio" aria-checked={!material.accent} className={`ts-accent${!material.accent ? " is-active" : ""}`} onClick={() => setMaterial({ accent: "" })}>
                  <span className="ts-accent-dot is-theme" />
                  <span>Theme</span>
                </button>
                {ACCENTS.map((a) => (
                  <button key={a.id} type="button" role="radio" aria-checked={material.accent === a.hex} className={`ts-accent${material.accent === a.hex ? " is-active" : ""}`} onClick={() => setMaterial({ accent: a.hex })}>
                    <span className="ts-accent-dot" style={{ background: `#${a.hex}` }} />
                    <span>{a.name}</span>
                  </button>
                ))}
                <label className={`ts-accent${material.accent && !ACCENTS.some((a) => a.hex === material.accent) ? " is-active" : ""}`}>
                  <input
                    type="color"
                    aria-label="Custom accent colour"
                    value={`#${material.accent || "b9a6ff"}`}
                    onChange={(e) => setMaterial({ accent: e.target.value.replace("#", "") }, false)}
                    onBlur={(e) => setMaterial({ accent: e.target.value.replace("#", "") })}
                  />
                  <span>Custom</span>
                </label>
              </div>
            </>
          ) : null}

          {tab === "palette" ? (
            <>
              {(["nova", "carbon"] as const).map((group) => (
                <div key={group}>
                  <h2 className="ts-h">{group === "nova" ? "NOVA palettes" : "IBM Carbon"}</h2>
                  <div className="ts-themes nova-theme-grid" role="radiogroup" aria-label={group === "nova" ? "NOVA themes" : "Carbon themes"}>
                    {THEMES.filter((t) => t.group === group).map((t) => (
                      <button
                        key={t.id}
                        type="button"
                        role="radio"
                        aria-checked={theme.id === t.id}
                        className={`ts-theme nova-theme-card${theme.id === t.id ? " is-active" : ""}`}
                        onClick={() => setTheme(t.id)}
                        data-nova-preview={t.id}
                      >
                        <span className="ts-theme-art" data-nova-preview={t.id} aria-hidden="true">
                          <i className="a" /><i className="b" /><i className="c" /><i className="d" />
                        </span>
                        <span className="ts-theme-meta">
                          <strong>{t.name}</strong>
                          <small>{t.mode} · {t.note}</small>
                        </span>
                        {theme.id === t.id ? <Checkmark className="ts-check" size={16} /> : null}
                      </button>
                    ))}
                  </div>
                </div>
              ))}
            </>
          ) : null}

          {tab === "adjust" ? (
            <>
              <h2 className="ts-h">Material controls</h2>
              {material.id === "flat" ? <p className="ts-note">Flat surfaces have no depth controls. Choose another material to adjust light and texture.</p> : null}
              <div className="ts-knobs nova-material-knobs">
                {KNOBS.map((k) => (
                  <div key={k.key} className="ts-knob">
                    <div className="ts-knob-head"><span>{k.label}</span><b>{material[k.key]}%</b></div>
                    <Slider
                      id={`mat-${k.key}`}
                      labelText={`${k.label} — ${k.help}`}
                      hideLabel
                      min={0}
                      max={100}
                      step={5}
                      value={material[k.key]}
                      hideTextInput
                      disabled={material.id === "flat"}
                      onChange={({ value }: { value: number | string }) => setMaterial({ [k.key]: Number(value) }, false)}
                      onRelease={({ value }: { value: number | string }) => setMaterial({ [k.key]: Number(value) })}
                    />
                  </div>
                ))}
              </div>
              <h2 className="ts-h">Light and dark</h2>
              <label className="ts-toggle">
                <input type="checkbox" checked={system} onChange={(e) => setFollowSystem(e.target.checked)} />
                <span>Follow the device light/dark setting</span>
              </label>
              {system ? (
                <div className="ts-daynight">
                  <label>
                    <span className="ag-label">Day palette</span>
                    <select className="n-field" value={lightId} onChange={(e) => setSystem(darkId, e.target.value)}>
                      {THEMES.filter((t) => t.mode === "light").map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
                    </select>
                  </label>
                  <label>
                    <span className="ag-label">Night palette</span>
                    <select className="n-field" value={darkId} onChange={(e) => setSystem(e.target.value, lightId)}>
                      {THEMES.filter((t) => t.mode === "dark").map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
                    </select>
                  </label>
                </div>
              ) : null}
              <h2 className="ts-h">Recipe</h2>
              <p className="ts-note">A recipe captures material, controls and accent. Copy it to reuse later or on another device.</p>
              <div className="ts-recipe">
                <code className="nova-material-recipe">{recipe}</code>
                <button type="button" className="n-btn is-sm" onClick={() => void navigator.clipboard?.writeText(recipe).catch(() => undefined)}>Copy</button>
                <button
                  type="button"
                  className="n-btn is-sm"
                  onClick={() => {
                    const text = window.prompt("Paste a material recipe, e.g. glass:70:45:60:30:b9a6ff");
                    if (text) setMaterial(parseMaterial(text.trim()));
                  }}
                >
                  Paste
                </button>
                <button type="button" className="n-btn is-sm is-ghost" disabled={recipe === formatMaterial(DEFAULT_MATERIAL)} onClick={reset}>
                  <Renew size={16} /> Reset to default
                </button>
              </div>
            </>
          ) : null}
        </section>

        <section className="ts-preview" aria-label="Live preview">
          <span className="n-eyebrow">Live preview · {theme.name} × {MATERIALS.find((m) => m.id === material.id)?.name}</span>
          <div className="ts-stage">
            <div className="ts-mini-rail n-rail">
              <span className="ts-mini-brand">NOVA</span>
              <span className="n-nav-item is-active"><Dashboard size={14} /> Mission Control</span>
              <span className="n-nav-item"><Chat size={14} /> Chat</span>
              <span className="n-nav-item"><Bot size={14} /> Agent</span>
              <span className="n-nav-item"><Folder size={14} /> Projects</span>
            </div>
            <div className="ts-mini-main">
              <div className="ts-mini-tiles">
                <div className="n-tile is-feature ts-mini-tile"><small><Dashboard size={12} /> Controller</small><b><span className="n-dot is-ok" /> Online</b></div>
                <div className="n-tile ts-mini-tile"><small><Money size={12} /> Spend</small><b>$22.67</b><span className="n-progress"><span style={{ width: "62%" }} /></span></div>
                <div className="n-tile ts-mini-tile"><small><Meter size={12} /> GPU</small><b>Idle</b></div>
              </div>
              <div className="n-panel ts-mini-panel">
                <strong>Needs you</strong>
                <span className="n-row"><span className="n-dot is-warn" /><span className="n-row-main"><strong>Landing page restyle</strong><small>Ready to review · 6 files</small></span></span>
                <span className="n-row"><span className="n-dot is-ok is-live" /><span className="n-row-main"><strong>Fix checkout test</strong><small>In progress</small></span></span>
                <div className="ts-mini-actions">
                  <span className="n-btn is-primary is-sm">Primary</span>
                  <span className="n-btn is-sm">Secondary</span>
                  <span className="n-chip"><span className="n-dot is-bad" /> Failed</span>
                </div>
                <span className="n-field ts-mini-input">Ask anything…</span>
              </div>
            </div>
          </div>
        </section>
      </div>
    </div>
  );
}

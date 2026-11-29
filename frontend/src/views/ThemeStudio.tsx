import { Button, Checkbox, Select, SelectItem, Slider } from "@carbon/react";
import { Checkmark } from "@carbon/icons-react";
import { PageHeader, SectionTitle } from "../components/Ui";
import { THEMES, useTheme } from "../theme";
import { DEFAULT_MATERIAL, MATERIALS, formatMaterial, parseMaterial, useMaterial, type MaterialPrefs } from "../material";

export function ThemeStudio() {
  const { theme, preference, system, setTheme, setSystem, setFollowSystem } = useTheme();
  const darkId = preference.startsWith("system:") ? preference.slice(7).split("/")[0] : theme.mode === "dark" ? theme.id : "obsidian";
  const lightId = preference.startsWith("system:") ? preference.slice(7).split("/")[1] : theme.mode === "light" ? theme.id : "porcelain";
  const darkThemes = THEMES.filter((item) => item.mode === "dark");
  const lightThemes = THEMES.filter((item) => item.mode === "light");

  return (
    <div className="nova-view">
      <PageHeader
        kicker="NOVA · System"
        title="Theme Studio"
        description="Colour and material are independent: pick any of the ten palettes, then any material. Changes apply live everywhere and are saved for every device."
      />
      <MaterialStudio />
      <div className="nova-card nova-theme-controls">
        <Checkbox
          id="follow-system"
          labelText="Follow the device light/dark preference"
          checked={system}
          onChange={(_: unknown, { checked }: { checked: boolean }) => setFollowSystem(Boolean(checked))}
        />
        {system ? (
          <div className="nova-theme-system">
            <Select
              id="day-theme"
              labelText="Day theme"
              value={lightId}
              onChange={(event) => setSystem(darkId, event.target.value)}
            >
              {lightThemes.map((item) => (
                <SelectItem key={item.id} value={item.id} text={item.name} />
              ))}
            </Select>
            <Select
              id="night-theme"
              labelText="Night theme"
              value={darkId}
              onChange={(event) => setSystem(event.target.value, lightId)}
            >
              {darkThemes.map((item) => (
                <SelectItem key={item.id} value={item.id} text={item.name} />
              ))}
            </Select>
          </div>
        ) : null}
      </div>
      <h2 className="nova-studio-heading">Colour palette</h2>
      {(["nova", "carbon"] as const).map((group) => (
        <section key={group}>
          <SectionTitle hint={group === "nova" ? "Original NOVA token sets" : "Official IBM Carbon themes"}>
            {group === "nova" ? "NOVA" : "IBM Carbon"}
          </SectionTitle>
          <div className="nova-theme-grid" role="radiogroup" aria-label={group === "nova" ? "NOVA themes" : "Carbon themes"}>
            {THEMES.filter((item) => item.group === group).map((item) => (
              <button
                key={item.id}
                type="button"
                role="radio"
                aria-checked={theme.id === item.id}
                className={`nova-theme-card${theme.id === item.id ? " is-active" : ""}`}
                onClick={() => setTheme(item.id)}
                data-nova-preview={item.id}
              >
                <span className="nova-theme-preview" data-nova-preview={item.id}>
                  <span className="tp-bar" />
                  <span className="tp-side" />
                  <span className="tp-body">
                    <span className="tp-line" />
                    <span className="tp-line short" />
                    <span className="tp-accent" />
                  </span>
                </span>
                <span className="nova-theme-meta">
                  <strong>{item.name}</strong>
                  <small>{item.note}</small>
                  <em>{item.mode}</em>
                </span>
                {theme.id === item.id ? <Checkmark className="nova-theme-check" size={16} /> : null}
              </button>
            ))}
          </div>
        </section>
      ))}
      <p className="nova-note">
        Current preference: <code>{preference}</code>. It is stored in the <code>nova_theme</code> cookie and the
        <code>ui_theme</code> server setting, so every NOVA screen stays visually aligned.
      </p>
    </div>
  );
}


const KNOBS: Array<{ key: keyof Omit<MaterialPrefs, "id">; label: string; help: string }> = [
  { key: "intensity", label: "Depth", help: "Strength of light, gradients and shadows" },
  { key: "transparency", label: "Transparency", help: "How much ambient light shows through glass, polymer and resin" },
  { key: "edge", label: "Edge light", help: "Top highlights and accent rims" },
  { key: "texture", label: "Texture", help: "Brushing and grain" },
];

function MaterialStudio() {
  const { material, setMaterial, reset } = useMaterial();
  const saved = formatMaterial(material);
  const isDefault = saved === formatMaterial(DEFAULT_MATERIAL);
  return (
    <section className="nova-material-studio" aria-label="Material">
      <h2 className="nova-studio-heading">Material</h2>
      <div className="nova-material-grid" role="radiogroup" aria-label="Materials">
        {MATERIALS.map((item) => (
          <button
            key={item.id}
            type="button"
            role="radio"
            aria-checked={material.id === item.id}
            className={`nova-material-card${material.id === item.id ? " is-active" : ""}`}
            data-material-swatch={item.id}
            onClick={() => setMaterial({ id: item.id })}
          >
            <span className="nova-material-swatch" data-material-swatch={item.id} aria-hidden="true" />
            <strong>{item.name}</strong>
            <small>{item.note}</small>
            {material.id === item.id ? <Checkmark className="nova-theme-check" size={16} /> : null}
          </button>
        ))}
      </div>
      {material.id !== "flat" ? (
        <div className="nova-card nova-material-knobs">
          {KNOBS.map((knob) => (
            <Slider
              key={knob.key}
              id={`mat-${knob.key}`}
              labelText={`${knob.label} — ${knob.help}`}
              min={0}
              max={100}
              step={5}
              value={material[knob.key]}
              hideTextInput
              onChange={({ value }: { value: number }) => setMaterial({ [knob.key]: value }, false)}
              onRelease={({ value }: { value: number }) => setMaterial({ [knob.key]: value })}
            />
          ))}
          <div className="nova-actions">
            <Button kind="ghost" size="sm" disabled={isDefault} onClick={reset}>
              Reset material to default
            </Button>
            <Button
              kind="ghost"
              size="sm"
              onClick={() => void navigator.clipboard?.writeText(saved).catch(() => undefined)}
              title="Copy this material recipe to reuse or share it"
            >
              Copy recipe
            </Button>
            <Button
              kind="ghost"
              size="sm"
              onClick={() => {
                const text = window.prompt("Paste a material recipe, e.g. glass:70:50:60:20");
                if (text) setMaterial(parseMaterial(text.trim()));
              }}
            >
              Paste recipe
            </Button>
            <code className="nova-material-recipe">{saved}</code>
          </div>
        </div>
      ) : null}
    </section>
  );
}

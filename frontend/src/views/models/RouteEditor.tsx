import { useMemo, useState } from "react";
import { Button, ComboBox, InlineNotification, Tag } from "@carbon/react";
import { ArrowUp, ArrowDown, Close, Add } from "@carbon/icons-react";
import type { LlmTarget, ModelsCatalogRow } from "../../api/types";

type Choice = { target: string; label: string };
const money = (v?: number) => (typeof v === "number" ? `$${Number(v.toFixed(3))}` : "?");

/** Targets a role can use: everything already routed, plus the loaded catalogs (image models only for vellur-image). */
function choicesFor(role: string, pool: string[], catalog: ModelsCatalogRow[], taken: string[]): Choice[] {
  const rows = new Map(catalog.map((r) => [r.target, r]));
  const all = new Set(pool);
  for (const r of catalog) {
    const image = Boolean(r.image_generation);
    if (role === "vellur-image" ? image : !image || Boolean(r.tool_call)) all.add(r.target);
  }
  return [...all]
    .filter((t) => !taken.includes(t))
    .sort()
    .map((target) => {
      const r = rows.get(target);
      const priced = r && (typeof r.in === "number" || typeof r.out === "number");
      const bits = [priced ? `${money(r?.in)} / ${money(r?.out)} per 1M` : "", r?.tool_call ? "tools" : "", r?.vision ? "vision" : ""]
        .filter(Boolean);
      return { target, label: bits.length ? `${target} · ${bits.join(" · ")}` : target };
    });
}

const ROLE_HINTS: Record<string, string> = {
  "vellur-coder": "Coding model used for Build/Ship work and the agent.",
  "vellur-chat": "Everyday conversation model.",
  "vellur-max": "Long-context and heavy reasoning model.",
  "vellur-image": "Image generation model for chat and agent tasks.",
};

function Chip({
  target,
  index,
  total,
  usable,
  why,
  onMove,
  onRemove,
}: {
  target: string;
  index: number;
  total: number;
  usable?: boolean;
  why?: string;
  onMove: (delta: number) => void;
  onRemove: () => void;
}) {
  return (
    <li className="nova-route-chip">
      <span className="nova-route-chip-name">
        {target}
        {usable === undefined ? null : (
          <Tag size="sm" type={usable ? "green" : "gray"}>
            {usable ? "usable" : "idle"}
          </Tag>
        )}
      </span>
      {why ? <small className="nova-route-chip-why">{why}</small> : null}
      <span className="nova-route-chip-actions">
        <Button
          kind="ghost"
          size="sm"
          hasIconOnly
          iconDescription="Move up"
          renderIcon={ArrowUp}
          disabled={index === 0}
          onClick={() => onMove(-1)}
        />
        <Button
          kind="ghost"
          size="sm"
          hasIconOnly
          iconDescription="Move down"
          renderIcon={ArrowDown}
          disabled={index === total - 1}
          onClick={() => onMove(1)}
        />
        <Button
          kind="ghost"
          size="sm"
          hasIconOnly
          iconDescription={`Remove ${target}`}
          renderIcon={Close}
          disabled={total <= 1}
          onClick={onRemove}
        />
      </span>
    </li>
  );
}

export function RouteEditor({
  routes,
  effective,
  pool,
  catalog = [],
  saving,
  onSave,
}: {
  routes: Record<string, string[]>;
  effective: Record<string, LlmTarget[]>;
  pool: string[];
  /** Models from the loaded provider catalogs (Providers, Load catalog), offered in "Add target". */
  catalog?: ModelsCatalogRow[];
  saving: boolean;
  onSave: (routes: Record<string, string[]>) => Promise<void>;
}) {
  const [draft, setDraft] = useState<Record<string, string[]>>(() =>
    Object.fromEntries(Object.entries(routes).map(([role, targets]) => [role, [...(targets || [])]])),
  );
  const [notice, setNotice] = useState<{ kind: "error" | "success"; text: string } | null>(null);
  const [adding, setAdding] = useState<Record<string, string>>({});

  const effectiveMap = useMemo(() => {
    const map: Record<string, Record<string, LlmTarget>> = {};
    for (const [role, targets] of Object.entries(effective || {})) {
      map[role] = Object.fromEntries((targets || []).map((entry) => [entry.target, entry]));
    }
    return map;
  }, [effective]);

  const dirty = useMemo(() => {
    const keys = new Set([...Object.keys(draft), ...Object.keys(routes)]);
    for (const key of keys) {
      const left = draft[key] || [];
      const right = routes[key] || [];
      if (left.length !== right.length || left.some((target, index) => target !== right[index])) return true;
    }
    return false;
  }, [draft, routes]);

  const mutate = (role: string, next: string[]) => setDraft((prev) => ({ ...prev, [role]: next }));

  const move = (role: string, index: number, delta: number) => {
    const list = [...(draft[role] || [])];
    const swap = index + delta;
    if (swap < 0 || swap >= list.length) return;
    [list[index], list[swap]] = [list[swap], list[index]];
    mutate(role, list);
  };

  const add = (role: string) => {
    const target = (adding[role] || "").trim();
    if (!target) return;
    const list = draft[role] || [];
    if (list.includes(target)) return;
    mutate(role, [...list, target]);
    setAdding((prev) => ({ ...prev, [role]: "" }));
  };

  return (
    <section className="nova-card" aria-label="Route chains">
      <header className="nova-card-head">
        <h2>Route chains</h2>
        <p className="nova-note">
          Public names map to ordered targets. The first usable target answers; the rest are fallback. Drag-free
          editing: order with the arrows, remove, add from the pool.
        </p>
      </header>
      {notice ? <InlineNotification kind={notice.kind} title={notice.text} onCloseButtonClick={() => setNotice(null)} lowContrast /> : null}
      <form
        className="nova-route-editor"
        onSubmit={(event) => {
          event.preventDefault();
          setNotice(null);
          onSave(draft)
            .then(() => setNotice({ kind: "success", text: "Routes saved. New messages use the updated order." }))
            .catch((reason) => setNotice({ kind: "error", text: String(reason) }));
        }}
      >
        {Object.entries(draft).map(([role, targets]) => {
          const choices = choicesFor(role, pool, catalog, targets || []);
          return (
          <fieldset key={role} className="nova-route-role">
            <legend>{role}</legend>
            {ROLE_HINTS[role] ? <p className="nova-note">{ROLE_HINTS[role]}</p> : null}
            <ul className="nova-route-list">
              {(targets || []).map((target, index) => {
                const info = effectiveMap[role]?.[target];
                return (
                  <Chip
                    key={`${role}-${target}-${index}`}
                    target={target}
                    index={index}
                    total={(targets || []).length}
                    usable={info ? info.usable : undefined}
                    why={info ? info.why : undefined}
                    onMove={(delta) => move(role, index, delta)}
                    onRemove={() => mutate(role, (targets || []).filter((_, at) => at !== index))}
                  />
                );
              })}
            </ul>
            <div className="nova-route-add">
              <ComboBox<Choice>
                id={`nova-route-add-${role}`}
                size="sm"
                titleText=""
                aria-label={`Add target to ${role}`}
                placeholder="Add target… (type to search, e.g. sonnet)"
                items={choices}
                itemToString={(item) => (item ? item.label : "")}
                selectedItem={choices.find((c) => c.target === adding[role]) ?? null}
                shouldFilterItem={({ item, inputValue }: { item: Choice; inputValue: string | null }) =>
                  !inputValue || item.label.toLowerCase().includes(inputValue.toLowerCase())
                }
                onChange={({ selectedItem }: { selectedItem?: Choice | null }) =>
                  setAdding((prev) => ({ ...prev, [role]: selectedItem?.target || "" }))
                }
              />
              <Button
                kind="ghost"
                size="sm"
                hasIconOnly
                iconDescription={`Add to ${role}`}
                renderIcon={Add}
                onClick={() => add(role)}
              />
            </div>
          </fieldset>
          );
        })}
        <div className="nova-card-actions">
          <Button type="submit" kind="primary" disabled={saving || !dirty}>
            {saving ? "Saving…" : "Save routing"}
          </Button>
          <Button kind="secondary" disabled={saving || !dirty} onClick={() => setDraft(Object.fromEntries(Object.entries(routes).map(([role, targets]) => [role, [...(targets || [])]])))}>
            Discard
          </Button>
        </div>
      </form>
    </section>
  );
}

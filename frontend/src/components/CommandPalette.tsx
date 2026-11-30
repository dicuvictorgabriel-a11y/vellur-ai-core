import { useEffect, useMemo, useRef, useState, type ReactElement } from "react";
import { Add, ArrowRight, Bot, Chat, ColorPalette, Folder, Search } from "@carbon/icons-react";
import { api } from "../api/client";
import { navigate } from "../router";

interface Command {
  id: string;
  label: string;
  hint: string;
  group: string;
  icon: ReactElement;
  run: () => void;
}

interface NavLike {
  id: string;
  label: string;
  icon: ReactElement;
}

/** Ctrl/⌘ K: go anywhere or start something without knowing where a feature lives. Only real routes and actions. */
export function CommandPalette({ open, onClose, nav }: { open: boolean; onClose: () => void; nav: NavLike[] }) {
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const [dynamic, setDynamic] = useState<Command[]>([]);
  const input = useRef<HTMLInputElement>(null);
  const restore = useRef<HTMLElement | null>(null);

  useEffect(() => {
    if (!open) return;
    restore.current = document.activeElement as HTMLElement | null;
    setQuery("");
    setActive(0);
    window.setTimeout(() => input.current?.focus(), 0);
    let alive = true;
    // Recent tasks and projects are fetched only when the palette opens (no background polling).
    void Promise.allSettled([api.tickets(), api.projects(), api.conversations()]).then(([tickets, projects, convs]) => {
      if (!alive) return;
      const out: Command[] = [];
      if (tickets.status === "fulfilled") {
        (tickets.value.tickets ?? []).slice(0, 10).forEach((t) =>
          out.push({
            id: `ticket-${t.id}`,
            label: t.title,
            hint: `${t.number} · ${t.status.replace(/_/g, " ")}`,
            group: "Requests",
            icon: <Bot />,
            run: () => navigate(`desk/${t.id}`),
          }),
        );
      }
      if (convs.status === "fulfilled") {
        (convs.value.conversations ?? []).slice(0, 6).forEach((c) =>
          out.push({ id: `conv-${c.id}`, label: c.title || `Conversation ${c.id}`, hint: "Conversation", group: "Conversations", icon: <Chat />, run: () => navigate(`chat/${c.id}`) }),
        );
      }
      if (projects.status === "fulfilled") {
        (projects.value.projects ?? []).slice(0, 8).forEach((p) =>
          out.push({
            id: `project-${p.repo}`,
            label: p.name,
            hint: `${p.tasks} tasks`,
            group: "Projects",
            icon: <Folder />,
            run: () => navigate(`project/${encodeURIComponent(p.repo)}`),
          }),
        );
      }
      setDynamic(out);
    });
    return () => {
      alive = false;
      restore.current?.focus?.();
    };
  }, [open]);

  const commands = useMemo<Command[]>(() => {
    const base: Command[] = [
      { id: "new-chat", label: "New conversation", hint: "Chat", group: "Start", icon: <Chat />, run: () => navigate("chat") },
      { id: "new-task", label: "New request", hint: "Service Desk", group: "Start", icon: <Add />, run: () => navigate("desk/new") },
      ...nav.map((item) => ({
        id: `nav-${item.id}`,
        label: item.label,
        hint: "Go to",
        group: "Go to",
        icon: item.icon,
        run: () => navigate(item.id),
      })),
      { id: "nav-themes", label: "Theme Studio — colours and materials", hint: "Go to", group: "Go to", icon: <ColorPalette />, run: () => navigate("themes") },
    ];
    const all = [...base, ...dynamic];
    const q = query.trim().toLowerCase();
    if (!q) return all;
    return all.filter((c) => `${c.label} ${c.hint} ${c.group}`.toLowerCase().includes(q));
  }, [nav, dynamic, query]);

  useEffect(() => setActive(0), [query]);

  if (!open) return null;

  const run = (c: Command | undefined) => {
    if (!c) return;
    onClose();
    c.run();
  };

  const onKey = (e: React.KeyboardEvent) => {
    if (e.key === "ArrowDown") {
      e.preventDefault();
      setActive((i) => Math.min(commands.length - 1, i + 1));
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setActive((i) => Math.max(0, i - 1));
    } else if (e.key === "Enter") {
      e.preventDefault();
      run(commands[active]);
    } else if (e.key === "Escape") {
      e.preventDefault();
      onClose();
    }
  };

  let lastGroup = "";
  return (
    <div className="nova-palette" role="presentation" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="nova-palette-panel" role="dialog" aria-modal="true" aria-label="Command palette" onKeyDown={onKey}>
        <div className="nova-palette-search">
          <Search size={20} aria-hidden="true" />
          <input
            ref={input}
            autoFocus
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Go to, start, or find a task or project…"
            aria-label="Search commands"
            aria-controls="nova-palette-list"
            aria-activedescendant={commands[active] ? `cmd-${commands[active].id}` : undefined}
            role="combobox"
            aria-expanded="true"
          />
          <kbd>Esc</kbd>
        </div>
        <ul id="nova-palette-list" role="listbox" className="nova-palette-list">
          {commands.length === 0 ? <li className="nova-palette-empty">Nothing matches “{query}”.</li> : null}
          {commands.map((c, i) => {
            const header = c.group !== lastGroup ? c.group : "";
            lastGroup = c.group;
            return (
              <li key={c.id} role="none">
                {header ? <span className="nova-palette-group">{header}</span> : null}
                <button
                  id={`cmd-${c.id}`}
                  type="button"
                  role="option"
                  aria-selected={i === active}
                  className={`nova-palette-item${i === active ? " is-active" : ""}`}
                  onMouseEnter={() => setActive(i)}
                  onClick={() => run(c)}
                >
                  <span className="nova-palette-icon">{c.icon}</span>
                  <span className="nova-palette-label">{c.label}</span>
                  <small>{c.hint}</small>
                  <ArrowRight size={16} aria-hidden="true" />
                </button>
              </li>
            );
          })}
        </ul>
      </div>
    </div>
  );
}

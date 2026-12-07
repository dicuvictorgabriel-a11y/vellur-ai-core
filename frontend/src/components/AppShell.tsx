import {
  Add,
  Book,
  Chat,
  ChevronLeft,
  ChevronRight,
  ColorPalette,
  Cube,
  Logout,
  Menu,
  Meter,
  ModelAlt,
  Task,
  Wallet,
  Search,
  SettingsAdjust,
  Tools,
  GameConsole,
} from "@carbon/icons-react";
import { useEffect, useId, useState, type ReactElement, type ReactNode } from "react";
import { AccountDialog } from "./AccountDialog";
import { CommandPalette } from "./CommandPalette";
import { Pearl, useIdentity } from "./Pearl";
import { useAuth } from "../auth";
import { RUNNING_STATES, useLive } from "../live";
import { useMaterial } from "../material";
import { navigate, type Route } from "../router";

interface NavItem {
  id: string;
  label: string;
  icon: ReactElement;
  hint?: string;
}

// NOVA's three working areas (owner decision 2026-12-03). Everything else is administration, reached from Settings
// (and the command palette). Old routes of removed screens are aliases.
const NAV: NavItem[] = [
  { id: "desk", label: "Service Desk", icon: <Task /> },
  { id: "chat", label: "Chat", icon: <Chat /> },
  { id: "studio", label: "3D Studio", icon: <Cube /> },
];
export const ADMIN: NavItem[] = [
  { id: "settings", label: "Settings", icon: <SettingsAdjust />, hint: "Budgets, GPU policy and the GitHub token" },
  { id: "models", label: "AI Models", icon: <ModelAlt />, hint: "Providers and which model each role uses" },
  { id: "wallet", label: "Wallet & Usage", icon: <Wallet />, hint: "Spend, budget and provider balance" },
  { id: "infra", label: "System & versions", icon: <Meter />, hint: "Install updates, GPU and controller, activity log" },
  { id: "tools", label: "Agent tools", icon: <Tools />, hint: "REA application analysis" },
  { id: "xbox", label: "Xbox console", icon: <GameConsole />, hint: "Native Xbox games: console, home relay, signing" },
  { id: "gamestudio", label: "Game Studio", icon: <Cube />, hint: "Edit Unity game scenes in the browser, assets, builds" },
  { id: "library", label: "Agent memory", icon: <Book />, hint: "What the agent remembers about your projects" },
  { id: "themes", label: "Theme Studio", icon: <ColorPalette />, hint: "Colours and materials" },
];
const ALL = [...NAV, ...ADMIN];
const ADMIN_IDS = new Set(ADMIN.map((item) => item.id));
// Removed screens (Home, Projects, Music, Mission Control, the executions list) land on the Service Desk.
export const ALIASES: Record<string, string> = {
  home: "desk", project: "desk", music: "desk", mission: "desk", costs: "wallet", gpu: "infra", release: "infra",
  activity: "infra",
};

export function navItems() {
  return ALL;
}

export function routeLabel(name: string): string {
  if (name === "agent") return "Service Desk";
  return ALL.find((item) => item.id === (ALIASES[name] || name))?.label ?? "Service Desk";
}

function readRailCookie(): boolean {
  try {
    return /(?:^|; )nova_rail=collapsed/.test(document.cookie);
  } catch {
    return false;
  }
}

export function BrandMark({ size = 28 }: { size?: number }) {
  const uid = useId().replace(/:/g, "");
  return (
    <svg className="n-brandmark" width={size} height={size} viewBox="0 0 32 32" aria-hidden="true">
      <defs>
        <linearGradient id={`${uid}a`} x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#fff" stopOpacity=".95" />
          <stop offset="1" stopColor="var(--n-accent)" stopOpacity=".85" />
        </linearGradient>
        <linearGradient id={`${uid}b`} x1="0" y1="0" x2="1" y2="0">
          <stop offset="0" stopColor="#fff" stopOpacity=".55" />
          <stop offset="1" stopColor="#fff" stopOpacity=".15" />
        </linearGradient>
      </defs>
      <path d="M9 6h18l-6 10H3z" fill={`url(#${uid}a)`} />
      <path d="M11 16h18l-6 10H5z" fill={`url(#${uid}b)`} />
    </svg>
  );
}

export function AppShell({ route, children }: { route: Route; children: ReactNode }) {
  const { logout, me } = useAuth();
  const identity = useIdentity();
  const live = useLive();
  const { adopt } = useMaterial();
  const [acctOpen, setAcctOpen] = useState(false);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [collapsed, setCollapsed] = useState(readRailCookie);
  const [sheet, setSheet] = useState<"" | "new">("");
  const [railOpen, setRailOpen] = useState(false);

  const savedMaterial = live.status?.settings?.ui_material;
  useEffect(() => {
    // Adopt appearance saved on the server by another device when this browser has none yet.
    if (typeof savedMaterial === "string") adopt(savedMaterial);
  }, [adopt, savedMaterial]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setPaletteOpen((open) => !open);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  useEffect(() => setSheet(""), [route.path]);
  useEffect(() => setRailOpen(false), [route.path]);

  const toggleRail = () => {
    const next = !collapsed;
    setCollapsed(next);
    try {
      document.cookie = `nova_rail=${next ? "collapsed" : "open"}; path=/; max-age=31536000; samesite=lax`;
    } catch {
      /* sandboxed previews have no cookie access */
    }
  };

  const tasks = live.agent?.tasks ?? [];
  const running = tasks.filter((t) => RUNNING_STATES.has(String(t.state))).length;
  const s = live.status;
  const systemTone = !s ? "" : s.phase === "offline" ? "is-bad" : s.live_mode ? "is-ok" : "is-accent";
  const systemText = !s ? "Connecting…" : s.live_mode ? "Live actions on" : "Dry run active";
  const current = route.name === "agent" || !route.name ? "desk" : ALIASES[route.name] || route.name;
  const inAdmin = ADMIN_IDS.has(current);
  const needsMe = (live.tickets?.tickets ?? []).filter((t) => t.status === "ready_for_review" || t.status === "waiting_input").length;

  const navLink = (item: NavItem) => (
    <a
      key={item.id}
      href={`#/${item.id}`}
      className={`n-nav-item${current === item.id ? " is-active" : ""}`}
      aria-current={current === item.id ? "page" : undefined}
      title={collapsed ? item.label : undefined}
    >
      <span className="n-nav-icon">{item.icon}</span>
      <span className="n-nav-label">{item.label}</span>
      {item.id === "desk" && (needsMe || running) ? (
        <span className="n-nav-badge" aria-label={needsMe ? `${needsMe} need you` : `${running} running`}>
          {needsMe || running}
        </span>
      ) : null}
    </a>
  );

  return (
    // Live Game is immersive on phones: NOVA's top bar and tab bar step aside so they never cover the game or the touch
    // controller (owner's iPhone recording, 2026-12-06); the Live toolbar keeps "Back to the request".
    <div className={`n-shell${collapsed ? " is-collapsed" : ""}${railOpen ? " is-rail-open" : ""}${route.name === "live" ? " is-immersive" : ""}`}>
      <a className="n-skip" href="#main-content" onClick={(e) => { e.preventDefault(); const main = document.getElementById("main-content"); if (main) requestAnimationFrame(() => main.focus()); }}>
        Skip to content
      </a>
      <aside className="n-rail n-shell-rail" aria-label="NOVA navigation">
        <a className="n-brand" href="#/desk" aria-label="NOVA Service Desk">
          <BrandMark />
          <span className="n-brand-word">NOVA</span>
        </a>
        <nav className="n-nav">
          <div className="n-nav-group">{NAV.map(navLink)}</div>
        </nav>
        {(live.tickets?.tickets ?? []).length > 0 ? (
          <div className="n-rail-recent">
            <span className="n-eyebrow">Recent</span>
            <nav aria-label="Recent requests">
              {(live.tickets?.tickets ?? []).slice(0, 3).map((t) => (
                <a key={t.id} href={`#/desk/${t.id}`} className="n-rail-recent-item">
                  <span className="n-rail-recent-num">{t.number}</span>
                  <span className="n-rail-recent-title">{t.title || t.description || "Untitled request"}</span>
                  <span className={`n-rail-recent-dot is-${t.status}`} aria-hidden="true" />
                </a>
              ))}
            </nav>
          </div>
        ) : null}
        {running > 0 ? (
          <a className="n-rail-now" href="#/desk" title="Open the running executions">
            <span className="n-eyebrow">In flight</span>
            <strong>{tasks.find((t) => RUNNING_STATES.has(String(t.state)))?.title || `${running} execution${running === 1 ? "" : "s"}`}</strong>
            <small>{running} running now</small>
          </a>
        ) : null}
        <div className="n-rail-foot">
          <a href="#/themes" className="n-nav-item" aria-label="Open Theme Studio" title="Theme Studio">
            <span className="n-nav-icon"><ColorPalette /></span>
            <span className="n-nav-label">Theme Studio</span>
          </a>
          <a
            href="#/settings"
            className={`n-nav-item${inAdmin ? " is-active" : ""}`}
            aria-current={inAdmin ? "page" : undefined}
            title={collapsed ? "Settings" : undefined}
          >
            <span className="n-nav-icon"><SettingsAdjust /></span>
            <span className="n-nav-label">Settings</span>
          </a>
          <a href="#/infra" className="n-system" title={systemText} aria-label={`System ${systemText.toUpperCase()}`}>
            <span className={`n-dot ${systemTone}`} />
            <span className="n-system-text">
              <strong>System</strong>
              <small>{systemText}</small>
            </span>
          </a>
          <button type="button" className="n-rail-toggle" onClick={() => { if (railOpen) setRailOpen(false); else toggleRail(); }} aria-label={railOpen || !collapsed ? "Collapse navigation" : "Expand navigation"}>
            {collapsed ? <ChevronRight size={16} /> : <ChevronLeft size={16} />}
            <span className="n-nav-label">Collapse</span>
          </button>
        </div>
      </aside>
      {railOpen ? <button type="button" className="n-rail-backdrop" aria-label="Close navigation" onClick={() => setRailOpen(false)} /> : null}

      <div className="n-stage">
        <header className="n-topbar">
          <a className="n-topbar-brand" href="#/desk" aria-label="NOVA Service Desk">
            <BrandMark size={24} />
          </a>
          <span className="n-topbar-title">{routeLabel(route.name)}</span>
          <div className="n-topbar-context">
            <span className="n-context-mark">NOVA</span>
            <span className="n-context-sep" />
            <strong>{routeLabel(route.name)}</strong>
          </div>
          <button type="button" className="n-search" onClick={() => setPaletteOpen(true)} aria-label="Search and commands (Ctrl K)">
            <Search size={16} />
            <span>Search requests, conversations, settings…</span>
            <kbd>⌘K</kbd>
          </button>
          <button
            type="button"
            className="n-btn is-ghost is-icon n-show-phone"
            onClick={() => setRailOpen(true)}
            aria-label="Open navigation"
            aria-expanded={railOpen}
          >
            <Menu size={18} />
          </button>
          <div className="n-topbar-actions">
            <button type="button" className="n-btn is-ghost is-icon n-hide-phone" onClick={() => navigate("themes")} aria-label="Open Theme Studio">
              <ColorPalette size={18} />
            </button>
            <button type="button" className="n-avatar" onClick={() => setAcctOpen(true)} aria-label="Account">
              {identity.seed ? <Pearl seed={identity.seed} className="nova-pearl-sm" /> : <span className="n-avatar-blank" />}
            </button>
            {me?.logged_in ? (
              <button type="button" className="n-btn is-ghost is-icon n-hide-phone" onClick={() => void logout()} aria-label="Sign out">
                <Logout size={18} />
              </button>
            ) : null}
          </div>
        </header>
        <main id="main-content" className="n-main" tabIndex={-1}>
          {children}
        </main>
      </div>

      {/* Phones: a purpose-built tab bar under the thumb. One navigation system per form factor. */}
      <nav className="n-tabbar n-rail" aria-label="Main">
        <a href="#/desk" className={current === "desk" ? "is-active" : undefined} aria-current={current === "desk" ? "page" : undefined}>
          <Task size={20} />
          <span>Requests{needsMe ? ` · ${needsMe}` : ""}</span>
        </a>
        <a href="#/chat" className={current === "chat" ? "is-active" : undefined} aria-current={current === "chat" ? "page" : undefined}>
          <Chat size={20} />
          <span>Chat</span>
        </a>
        <button type="button" className="n-tabbar-new" onClick={() => setSheet("new")} aria-label="Start something new">
          <Add size={24} />
        </button>
        <a href="#/studio" className={current === "studio" ? "is-active" : undefined} aria-current={current === "studio" ? "page" : undefined}>
          <Cube size={20} />
          <span>3D Studio</span>
        </a>
        <a href="#/settings" className={inAdmin ? "is-active" : undefined} aria-current={inAdmin ? "page" : undefined}>
          <SettingsAdjust size={20} />
          <span>Settings</span>
        </a>
      </nav>

      {sheet ? (
        <>
          <div className="n-sheet-backdrop" onClick={() => setSheet("")} />
          <div className="n-sheet" role="dialog" aria-modal="true" aria-label="Start something new">
            <span className="n-sheet-grip" />
            <div className="n-sheet-actions">
              <button type="button" className="n-row" onClick={() => navigate("desk/new")}>
                <span className="n-icon-badge"><Task size={18} /></span>
                <span className="n-row-main"><strong>New request</strong><small>Delegate work; you review the result</small></span>
              </button>
              <button type="button" className="n-row" onClick={() => navigate("chat/new")}>
                <span className="n-icon-badge"><Chat size={18} /></span>
                <span className="n-row-main"><strong>New conversation</strong><small>Think, ask, explore an idea</small></span>
              </button>
              <button type="button" className="n-row" onClick={() => navigate("studio")}>
                <span className="n-icon-badge"><Cube size={18} /></span>
                <span className="n-row-main"><strong>3D Studio</strong><small>Open and inspect 3D scenes</small></span>
              </button>
            </div>
            <div className="n-sheet-foot">
              <button type="button" className="n-btn is-sm" onClick={() => { setSheet(""); setAcctOpen(true); }}>Account</button>
              {me?.logged_in ? (
                <button type="button" className="n-btn is-sm is-ghost" onClick={() => void logout()}>
                  <Logout size={16} /> Sign out
                </button>
              ) : null}
            </div>
          </div>
        </>
      ) : null}

      <CommandPalette open={paletteOpen} onClose={() => setPaletteOpen(false)} nav={ALL} />
      <AccountDialog open={acctOpen} onClose={() => setAcctOpen(false)} />
    </div>
  );
}

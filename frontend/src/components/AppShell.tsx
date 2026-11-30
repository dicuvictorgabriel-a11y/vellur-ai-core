import {
  Add,
  Book,
  Bot,
  Chat,
  ChevronLeft,
  ChevronRight,
  ColorPalette,
  Cube,
  Dashboard,
  Folder,
  Logout,
  Meter,
  ModelAlt,
  Music,
  OverflowMenuHorizontal,
  Task,
  Wallet,
  Search,
  SettingsAdjust,
  Tools,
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
  group: "Workspace" | "Creative" | "Management";
}

// Grouped by intent. Executions, previews, releases and activity live inside requests and Infrastructure;
// their old routes still work. Everything here also appears in the command palette and the phone "More" sheet.
const NAV: NavItem[] = [
  { id: "home", label: "Home", icon: <Dashboard />, group: "Workspace" },
  { id: "desk", label: "Service Desk", icon: <Task />, group: "Workspace" },
  { id: "chat", label: "Conversations", icon: <Chat />, group: "Workspace" },
  { id: "project", label: "Projects", icon: <Folder />, group: "Workspace" },
  { id: "studio", label: "3D Studio", icon: <Cube />, group: "Creative" },
  { id: "music", label: "Music Studio", icon: <Music />, group: "Creative" },
  { id: "library", label: "Library", icon: <Book />, group: "Creative" },
  { id: "tools", label: "Tools", icon: <Tools />, group: "Creative" },
  { id: "wallet", label: "Wallet & Usage", icon: <Wallet />, group: "Management" },
  { id: "models", label: "AI Models", icon: <ModelAlt />, group: "Management" },
  { id: "infra", label: "Infrastructure", icon: <Meter />, group: "Management" },
  { id: "settings", label: "Settings", icon: <SettingsAdjust />, group: "Management" },
];
const EXTRA: NavItem[] = [
  { id: "themes", label: "Theme Studio", icon: <ColorPalette />, group: "Management" },
  { id: "agent", label: "Executions", icon: <Bot />, group: "Management" },
];
const ALL = [...NAV, ...EXTRA];
const ALIASES: Record<string, string> = { costs: "wallet", gpu: "infra", release: "infra", activity: "infra", mission: "infra" };

export function navItems() {
  return ALL;
}

export function routeLabel(name: string): string {
  return ALL.find((item) => item.id === (ALIASES[name] || name))?.label ?? "Home";
}

function readRailCookie(): boolean {
  return /(?:^|; )nova_rail=collapsed/.test(document.cookie);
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
  const [sheet, setSheet] = useState<"" | "new" | "more">("");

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

  const toggleRail = () => {
    const next = !collapsed;
    setCollapsed(next);
    document.cookie = `nova_rail=${next ? "collapsed" : "open"}; path=/; max-age=31536000; samesite=lax`;
  };

  const tasks = live.agent?.tasks ?? [];
  const running = tasks.filter((t) => RUNNING_STATES.has(String(t.state))).length;
  const s = live.status;
  const systemTone = !s ? "" : s.phase === "offline" ? "is-bad" : s.live_mode ? "is-ok" : "is-accent";
  const systemText = !s ? "Connecting…" : s.live_mode ? "Live actions on" : "Dry run active";
  const current = ALIASES[route.name] || route.name;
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
    <div className={`n-shell${collapsed ? " is-collapsed" : ""}`}>
      <a className="n-skip" href="#main-content" onClick={(e) => { e.preventDefault(); document.getElementById("main-content")?.focus(); }}>
        Skip to content
      </a>
      <aside className="n-rail n-shell-rail" aria-label="NOVA navigation">
        <a className="n-brand" href="#/home" aria-label="NOVA home">
          <BrandMark />
          <span className="n-brand-word">NOVA</span>
        </a>
        <nav className="n-nav">
          {(["Workspace", "Creative", "Management"] as const).map((group) => (
            <div key={group} className="n-nav-group">
              <span className="n-nav-group-label">{group}</span>
              {NAV.filter((item) => item.group === group).map(navLink)}
            </div>
          ))}
        </nav>
        <div className="n-rail-foot">
          {navLink(EXTRA[0])}
          <a href="#/gpu" className="n-system" title={systemText}>
            <span className={`n-dot ${systemTone}`} />
            <span className="n-system-text">
              <strong>System</strong>
              <small>{systemText}</small>
            </span>
          </a>
          <button type="button" className="n-rail-toggle" onClick={toggleRail} aria-label={collapsed ? "Expand navigation" : "Collapse navigation"}>
            {collapsed ? <ChevronRight size={16} /> : <ChevronLeft size={16} />}
            <span className="n-nav-label">Collapse</span>
          </button>
        </div>
      </aside>

      <div className="n-stage">
        <header className="n-topbar">
          <a className="n-topbar-brand" href="#/home" aria-label="NOVA home">
            <BrandMark size={24} />
          </a>
          <span className="n-topbar-title">{routeLabel(route.name)}</span>
          <button type="button" className="n-search" onClick={() => setPaletteOpen(true)} aria-label="Search and commands (Ctrl K)">
            <Search size={16} />
            <span>Search projects, tasks, screens…</span>
            <kbd>⌘K</kbd>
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
        <a href="#/home" className={current === "home" ? "is-active" : undefined} aria-current={current === "home" ? "page" : undefined}>
          <Dashboard size={20} />
          <span>Home</span>
        </a>
        <a href="#/chat" className={current === "chat" ? "is-active" : undefined} aria-current={current === "chat" ? "page" : undefined}>
          <Chat size={20} />
          <span>Chat</span>
        </a>
        <button type="button" className="n-tabbar-new" onClick={() => setSheet("new")} aria-label="Start something new">
          <Add size={24} />
        </button>
        <a href="#/desk" className={current === "desk" ? "is-active" : undefined} aria-current={current === "desk" ? "page" : undefined}>
          <Task size={20} />
          <span>Requests{needsMe ? ` · ${needsMe}` : ""}</span>
        </a>
        <button type="button" onClick={() => setSheet("more")} aria-label="Everything in NOVA" aria-expanded={sheet === "more"}>
          <OverflowMenuHorizontal size={20} />
          <span>More</span>
        </button>
      </nav>

      {sheet ? (
        <>
          <div className="n-sheet-backdrop" onClick={() => setSheet("")} />
          <div className="n-sheet" role="dialog" aria-modal="true" aria-label={sheet === "new" ? "Start something new" : "Everything in NOVA"}>
            <span className="n-sheet-grip" />
            {sheet === "new" ? (
              <div className="n-sheet-actions">
                <button type="button" className="n-row" onClick={() => navigate("chat/new")}>
                  <span className="n-icon-badge"><Chat size={18} /></span>
                  <span className="n-row-main"><strong>New conversation</strong><small>Think, ask, explore an idea</small></span>
                </button>
                <button type="button" className="n-row" onClick={() => navigate("desk/new")}>
                  <span className="n-icon-badge"><Task size={18} /></span>
                  <span className="n-row-main"><strong>New request</strong><small>Delegate work; you review the result</small></span>
                </button>
                <button type="button" className="n-row" onClick={() => { setSheet(""); setPaletteOpen(true); }}>
                  <span className="n-icon-badge"><Search size={18} /></span>
                  <span className="n-row-main"><strong>Find anything</strong><small>Screens, tasks, projects</small></span>
                </button>
              </div>
            ) : (
              <>
                <button type="button" className="n-search is-sheet" onClick={() => { setSheet(""); setPaletteOpen(true); }} aria-label="Search and commands">
                  <Search size={16} />
                  <span>Search projects, tasks, screens…</span>
                </button>
                <div className="n-hub">
                  {ALL.filter((i) => !["home", "chat", "desk"].includes(i.id)).map((item) => (
                    <a key={item.id} href={`#/${item.id}`} className={`n-hub-item${current === item.id ? " is-active" : ""}`}>
                      <span className="n-icon-badge">{item.icon}</span>
                      <span>{item.label}</span>
                    </a>
                  ))}
                </div>
                <div className="n-sheet-foot">
                  <a href="#/gpu" className="n-system">
                    <span className={`n-dot ${systemTone}`} />
                    <span className="n-system-text"><strong>System</strong><small>{systemText}</small></span>
                  </a>
                  <button type="button" className="n-btn is-sm" onClick={() => { setSheet(""); setAcctOpen(true); }}>Account</button>
                  {me?.logged_in ? (
                    <button type="button" className="n-btn is-sm is-ghost" onClick={() => void logout()}>
                      <Logout size={16} /> Sign out
                    </button>
                  ) : null}
                </div>
              </>
            )}
          </div>
        </>
      ) : null}

      <CommandPalette open={paletteOpen} onClose={() => setPaletteOpen(false)} nav={ALL} />
      <AccountDialog open={acctOpen} onClose={() => setAcctOpen(false)} />
    </div>
  );
}

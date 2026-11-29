import {
  Header,
  HeaderContainer,
  HeaderGlobalAction,
  HeaderGlobalBar,
  HeaderMenuButton,
  HeaderName,
  SideNav,
  SideNavItems,
  SideNavLink,
  SkipToContent,
} from "@carbon/react";
import {
  Activity,
  Asleep,
  Book,
  Bot,
  Chat,
  ColorPalette,
  Cube,
  Dashboard,
  Folder,
  Menu,
  Search,
  Light,
  Logout,
  Meter,
  ModelAlt,
  Money,
  Music,
  Roadmap,
  SettingsAdjust,
  Tools,
  Version,
} from "@carbon/icons-react";
import { useEffect, useState, type ReactElement } from "react";
import { CommandPalette } from "./CommandPalette";
import { AccountDialog } from "./AccountDialog";
import { Pearl, useIdentity } from "./Pearl";
import { useAuth } from "../auth";
import { useTheme } from "../theme";
import { navigate, type Route } from "../router";

interface NavItem {
  id: string;
  label: string;
  icon: ReactElement;
  group: string;
}

const NAV: NavItem[] = [
  { id: "home", label: "Home", icon: <Dashboard />, group: "Work" },
  { id: "chat", label: "Chat", icon: <Chat />, group: "Work" },
  { id: "agent", label: "Agent", icon: <Bot />, group: "Work" },
  { id: "library", label: "Library", icon: <Book />, group: "Work" },
  { id: "music", label: "Music", icon: <Music />, group: "Work" },
  { id: "tools", label: "Tools", icon: <Tools />, group: "Work" },
  { id: "studio", label: "3D Studio", icon: <Cube />, group: "Work" },
  { id: "mission", label: "Mission", icon: <Roadmap />, group: "Operate" },
  { id: "project", label: "Projects", icon: <Folder />, group: "Work" },
  { id: "models", label: "Models", icon: <ModelAlt />, group: "Operate" },
  { id: "costs", label: "Costs", icon: <Money />, group: "Operate" },
  { id: "activity", label: "Activity", icon: <Activity />, group: "Operate" },
  { id: "gpu", label: "GPU", icon: <Meter />, group: "Operate" },
  { id: "release", label: "Release", icon: <Version />, group: "Operate" },
  { id: "settings", label: "Settings", icon: <SettingsAdjust />, group: "Operate" },
];

// Phones: the everyday destinations sit under the thumb; everything else is in Menu and Search.
const BOTTOM = NAV.filter((item) => ["home", "chat", "agent"].includes(item.id));

export function navItems() {
  return NAV;
}

export function AppShell({ route, children }: { route: Route; children: React.ReactNode }) {
  const { logout, me } = useAuth();
  const { theme, setTheme, setFollowSystem, system } = useTheme();
  const identity = useIdentity();
  const [acctOpen, setAcctOpen] = useState(false);
  const [paletteOpen, setPaletteOpen] = useState(false);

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

  const toggleMode = () => setTheme(theme.mode === "dark" ? "porcelain" : "obsidian");

  return (
    <HeaderContainer
      render={({
        isSideNavExpanded,
        onClickSideNavExpand,
      }: {
        isSideNavExpanded: boolean;
        onClickSideNavExpand: () => void;
      }) => (
        <>
          <Header aria-label="NOVA — VELLUR AI Core">
            <SkipToContent />
            <HeaderMenuButton
              aria-label={isSideNavExpanded ? "Close menu" : "Open menu"}
              onClick={onClickSideNavExpand}
              isActive={isSideNavExpanded}
              aria-expanded={isSideNavExpanded}
            />
            <HeaderName href="#/home" prefix="">
              NOVA
            </HeaderName>
            <span className="nova-header-product">VELLUR AI Core</span>
            <HeaderGlobalBar>
              <HeaderGlobalAction
                aria-label="Search and commands (Ctrl K)"
                onClick={() => setPaletteOpen(true)}
                tooltipAlignment="end"
              >
                <Search />
              </HeaderGlobalAction>
              <HeaderGlobalAction
                aria-label="Account"
                onClick={() => setAcctOpen(true)}
                tooltipAlignment="end"
              >
                {identity.seed ? <Pearl seed={identity.seed} className="nova-pearl-sm" /> : null}
              </HeaderGlobalAction>
              <HeaderGlobalAction
                aria-label={theme.mode === "dark" ? "Switch to a light theme" : "Switch to a dark theme"}
                onClick={toggleMode}
                tooltipAlignment="end"
              >
                {theme.mode === "dark" ? <Light /> : <Asleep />}
              </HeaderGlobalAction>
              <HeaderGlobalAction
                aria-label="Open Theme Studio"
                onClick={() => navigate("themes")}
                tooltipAlignment="end"
              >
                <ColorPalette />
              </HeaderGlobalAction>
              {me?.logged_in ? (
                <HeaderGlobalAction aria-label="Sign out" onClick={() => void logout()} tooltipAlignment="end">
                  <Logout />
                </HeaderGlobalAction>
              ) : null}
            </HeaderGlobalBar>
          </Header>
          <SideNav
            aria-label="NOVA navigation"
            expanded={isSideNavExpanded}
            onOverlayClick={onClickSideNavExpand}
            isChildOfHeader
          >
            <SideNavItems>
              {["Work", "Operate"].map((group) => (
                <div key={group} className="nova-nav-group">
                  <span className="nova-nav-group-label">{group}</span>
                  {NAV.filter((item) => item.group === group).map((item) => (
                    <SideNavLink
                      key={item.id}
                      href={`#/${item.id}`}
                      renderIcon={() => item.icon}
                      isActive={route.name === item.id}
                      large
                    >
                      {item.label}
                    </SideNavLink>
                  ))}
                </div>
              ))}
              <div className="nova-nav-group">
                <span className="nova-nav-group-label">System</span>
                <SideNavLink href="#/themes" renderIcon={() => <ColorPalette />} isActive={route.name === "themes"} large>
                  Theme Studio
                </SideNavLink>
                <button
                  type="button"
                  className="nova-nav-button"
                  onClick={() => setFollowSystem(!system)}
                >
                  {system ? "Stop following device" : "Follow device light/dark"}
                </button>
              </div>
            </SideNavItems>
          </SideNav>
          <main id="main-content" className="nova-main" tabIndex={-1}>
            {children}
          </main>
          <nav className="nova-bottomnav" aria-label="Main">
            {BOTTOM.map((item) => (
              <a
                key={item.id}
                href={`#/${item.id}`}
                className={route.name === item.id ? "is-active" : undefined}
                aria-current={route.name === item.id ? "page" : undefined}
              >
                {item.icon}
                <span>{item.label}</span>
              </a>
            ))}
            <button type="button" onClick={() => setPaletteOpen(true)} aria-label="Search and commands">
              <Search />
              <span>Search</span>
            </button>
            <button type="button" onClick={onClickSideNavExpand} aria-expanded={isSideNavExpanded} aria-label="Everything in NOVA">
              <Menu />
              <span>Menu</span>
            </button>
          </nav>
          <CommandPalette open={paletteOpen} onClose={() => setPaletteOpen(false)} nav={NAV} />
          <AccountDialog open={acctOpen} onClose={() => setAcctOpen(false)} />
        </>
      )}
    />
  );
}

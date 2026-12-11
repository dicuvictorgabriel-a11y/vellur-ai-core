import { Suspense, lazy } from "react";
import { AppShell } from "./components/AppShell";
import { ChangePasswordScreen, LoginScreen } from "./components/AuthScreens";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { IdentityProvider } from "./components/Pearl";
import { Loading } from "./components/Ui";
import { useAuth } from "./auth";
import { useHashRoute } from "./router";
import { LiveProvider } from "./live";
import { SynapseBanner } from "./synapse";

const ChatView = lazy(() => import("./views/ChatView").then((m) => ({ default: m.ChatView })));
const AgentView = lazy(() => import("./views/AgentView").then((m) => ({ default: m.AgentView })));
const ModelsView = lazy(() => import("./views/ModelsView").then((m) => ({ default: m.ModelsView })));
const LibraryView = lazy(() => import("./views/LibraryView").then((m) => ({ default: m.LibraryView })));
const XboxView = lazy(() => import("./views/XboxView").then((m) => ({ default: m.XboxView })));
const ToolsView = lazy(() => import("./views/ToolsView").then((m) => ({ default: m.ToolsView })));
const ThemeStudio = lazy(() => import("./views/ThemeStudio").then((m) => ({ default: m.ThemeStudio })));
const SettingsView = lazy(() => import("./views/SettingsView").then((m) => ({ default: m.SettingsView })));
const ServiceDeskView = lazy(() => import("./views/ServiceDeskView").then((m) => ({ default: m.ServiceDeskView })));
const WalletView = lazy(() => import("./views/WalletView").then((m) => ({ default: m.WalletView })));
const InfraView = lazy(() => import("./views/InfraView").then((m) => ({ default: m.InfraView })));
const StudioView = lazy(() => import("./views/StudioView").then((m) => ({ default: m.StudioView })));
const LiveView = lazy(() => import("./views/LiveView").then((m) => ({ default: m.LiveView })));
const GameStudioView = lazy(() => import("./views/gamestudio/GameStudioView").then((m) => ({ default: m.GameStudioView })));
const ConvergenceStudio = lazy(() => import("./views/ConvergenceStudio").then((m) => ({ default: m.ConvergenceStudio })));

export function App() {
  const { me, loading } = useAuth();
  const route = useHashRoute();

  if (loading) {
    return (
      <main className="nova-boot" id="main-content">
        <span className="nova-kicker">VELLUR AI Core</span>
        <h1>NOVA</h1>
        <Loading label="Opening the controller" />
      </main>
    );
  }
  if (!me?.logged_in) return <LoginScreen />;
  if (me.must_change) return <ChangePasswordScreen />;

  if (import.meta.env.VITE_CONVERGENCE === "1") return <Suspense fallback={<Loading label="Deschid workspace-ul" />}><ConvergenceStudio /></Suspense>;

  const view = (() => {
    switch (route.name) {
      case "chat":
        return <ChatView route={route} />;
      case "agent":
        // Executions open from their request; the old list and "new" land on the Service Desk.
        return route.param && route.param !== "new" ? <AgentView route={route} /> : <ServiceDeskView route={{ ...route, name: "desk", param: route.param === "new" ? "new" : "" }} />;
      case "studio":
        return <StudioView />;
      case "settings":
        return <SettingsView />;
      case "models":
        return <ModelsView />;
      case "wallet":
      case "costs":
        return <WalletView />;
      case "infra":
      case "activity":
      case "gpu":
      case "release":
        return <InfraView route={route} />;
      case "tools":
        return <ToolsView />;
      case "xbox":
        return <XboxView />;
      case "live":
        // Live Game Studio: opened from a request's Xbox card (not a top-level destination).
        return <LiveView route={route} />;
      case "gamestudio":
        // NOVA Game Studio (docs/GAME-STUDIO.md): reached from Settings and the command palette.
        return <GameStudioView route={route} />;
      case "library":
        return <LibraryView route={route} />;
      case "themes":
        return <ThemeStudio />;
      default:
        // desk, and the routes of removed screens (home, projects, music, mission): the Service Desk.
        return <ServiceDeskView route={route.name === "desk" ? route : { ...route, name: "desk", param: "" }} />;
    }
  })();

  return (
    <IdentityProvider>
      <LiveProvider>
        <AppShell route={route}>
          <SynapseBanner />
          <ErrorBoundary key={route.name}>
            <Suspense fallback={<Loading label="Loading view" />}>{view}</Suspense>
          </ErrorBoundary>
        </AppShell>
      </LiveProvider>
    </IdentityProvider>
  );
}

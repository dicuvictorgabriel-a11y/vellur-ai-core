import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "@carbon/styles/css/styles.css";
import "../../autopilot/app/static/carbon/carbon-tokens.css";
import "../../autopilot/app/static/carbon/nova-themes.css";
import "./styles/app.css";
import "./styles/nova.css";
import "./styles/shell.css";
import "./styles/screens.css";
import "./styles/renaissance.css";
import { App } from "./App";
import { AuthProvider } from "./auth";
import { ThemeProvider } from "./theme";
import { MaterialProvider } from "./material";
import { ErrorBoundary } from "./components/ErrorBoundary";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <ThemeProvider>
      <MaterialProvider>
      <AuthProvider>
        <ErrorBoundary>
          <App />
        </ErrorBoundary>
      </AuthProvider>
      </MaterialProvider>
    </ThemeProvider>
  </StrictMode>,
);

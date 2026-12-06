import { defineConfig } from "@playwright/test";

const repo = new URL("..", import.meta.url).pathname;
const authPassword = "preview-temporary-password";

export default defineConfig({
  testDir: "./e2e",
  timeout: 60_000,
  fullyParallel: false,
  // One worker: several specs start agent runs and the controller allows one running task at a time, so parallel
  // files would race for it (a request that loses the race waits for the owner instead of running).
  workers: 1,
  reporter: "list",
  use: {
    baseURL: process.env.NOVA_URL || "http://127.0.0.1:5173",
    trace: "off",
    // Optional: point at a preinstalled Chromium (sandboxes without `playwright install`).
    ...(process.env.PW_CHROMIUM ? { launchOptions: { executablePath: process.env.PW_CHROMIUM } } : {}),
    screenshot: "only-on-failure",
  },
  webServer: [
    {
      command: `cd ${repo} && PREVIEW_LONG_TASK=1500 PORT=4173 bash dev/preview.sh`,
      url: "http://127.0.0.1:4173/healthz",
      reuseExistingServer: true,
      timeout: 120_000,
    },
    {
      command: `cd ${repo} && PREVIEW_REAL_AUTH=1 PREVIEW_AUTH_PASSWORD=${authPassword} PORT=4180 bash dev/preview.sh`,
      url: "http://127.0.0.1:4180/healthz",
      reuseExistingServer: false,
      timeout: 120_000,
    },
    {
      command: "npm run dev -- --port 5173 --strictPort",
      url: "http://127.0.0.1:5173",
      reuseExistingServer: true,
      timeout: 120_000,
    },
  ],
});

import { expect, test } from "@playwright/test";

// REA management and request-form gating on the staging preview. The analysis journey itself (it starts a simulated
// agent run) lives in service-desk.spec.ts so it never runs at the same time as another run: the runner takes one task
// at a time. The preview's demo runner simulates REA; the real MCP path is proven by dev/rea_e2e.py.
test("tools page shows REA status, capabilities and switches", async ({ page }) => {
  await page.goto("/#/tools");
  const card = page.getByTestId("tool-rea");
  await expect(card).toBeVisible();
  await expect(card).toContainText("6.9.0");
  await expect(card).toContainText("Native binaries");
  await expect(card).toContainText("not installed (optional)");
  await card.getByRole("button", { name: /Run MCP check/ }).click();
  await expect(card).toContainText("healthy", { timeout: 10_000 });
  await expect(card.getByRole("checkbox", { name: /use REA/ })).toBeChecked();
  await expect(card.getByRole("checkbox", { name: /isolated browser/ })).not.toBeChecked();
});

test("tools page shows the browser NOVA verifies with, its check and the gate settings", async ({ page }) => {
  await page.goto("/#/tools");
  const card = page.getByTestId("tool-browser");
  await expect(card).toBeVisible();
  await expect(card).toContainText("playwright-cli");
  await expect(card).toContainText("axe-core");
  await expect(card.getByRole("checkbox", { name: /Verify every result/ })).toBeChecked();
  await expect(card.getByRole("combobox", { name: "Automatic corrections" })).toHaveValue("2");
  await card.getByRole("button", { name: /Run browser check/ }).click();
  // The preview simulates the runner: its check honestly reports that no browser was started.
  await expect(card).toContainText("Check failed", { timeout: 10_000 });
  await expect(card).toContainText("preview simulation");
});

test("ordinary requests do not show analysis fields or an evidence tab", async ({ page }) => {
  await page.goto("/#/desk/new");
  await expect(page.locator("#req-analysis-target")).toHaveCount(0);
  await page.getByRole("radio", { name: "App analysis" }).click();
  await expect(page.locator("#req-analysis-target")).toBeVisible();
  await page.getByRole("radio", { name: "Bug fix" }).click();
  await expect(page.locator("#req-analysis-target")).toHaveCount(0);
});

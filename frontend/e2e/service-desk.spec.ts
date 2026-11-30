import { expect, test } from "@playwright/test";

// The central acceptance journey on the staging preview (demo runner, empty workspace, no paid calls):
// create → agent works → review → revision on the same session → review → accept → close → reopen.
test("request lifecycle: create, revise, accept, close, reopen", async ({ page }) => {
  test.setTimeout(90_000);
  const title = `Desk journey ${Date.now()}`;
  await page.goto("/#/desk/new");
  await page.locator("#task-prompt").fill(`${title}\nMake the hero calmer.`);
  await page.locator("#task-repo").fill("Empty");
  await page.getByRole("option", { name: /Empty workspace/ }).click();
  await page.getByRole("button", { name: "Submit request" }).click();
  await expect(page).toHaveURL(/#\/desk\/\d+$/);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(title);
  await expect(page.locator(".tk-status").first()).toContainText(/In progress|Queued/);
  await expect(page.getByText(/Demo simulation finished/).first()).toBeVisible({ timeout: 25_000 });
  await expect(page.locator(".tk-status").first()).toContainText("Ready for review", { timeout: 15_000 });

  await page.getByRole("button", { name: "Request revision" }).click();
  await page.locator("#ticket-feedback").fill("Use a darker background");
  await page.getByRole("button", { name: "Send revision" }).click();
  await expect(page.locator(".tk-status").first()).toContainText(/In progress|Queued/, { timeout: 10_000 });
  await expect(page.locator(".tk-eyebrow")).toContainText("revision 2");
  await expect(page.locator(".tk-status").first()).toContainText("Ready for review", { timeout: 30_000 });

  page.once("dialog", (d) => void d.accept());
  await page.getByRole("button", { name: "Accept resolution" }).click();
  await expect(page.locator(".tk-status").first()).toContainText("Resolved");
  await page.getByRole("button", { name: "Close request" }).click();
  await expect(page.locator(".tk-status").first()).toContainText("Closed");
  await page.getByRole("tab", { name: /Timeline/ }).click();
  await expect(page.getByText("Revision 2 requested")).toBeVisible();
  await expect(page.getByText(/continued in the same session/)).toBeVisible();
  await page.getByRole("button", { name: "Reopen" }).click();
  await expect(page.locator(".tk-status").first()).toContainText("Waiting for you");

  await page.goto("/#/desk");
  await page.getByRole("tab", { name: /^All/ }).click();
  await expect(page.locator(".tk-row", { hasText: title })).toBeVisible();
});

test("wallet shows balances section and the budget ledger", async ({ page }) => {
  await page.goto("/#/wallet");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Wallet & Usage");
  await expect(page.getByText("Monthly budget")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Fixed costs" })).toBeVisible();
});

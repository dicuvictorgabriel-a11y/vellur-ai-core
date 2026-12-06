import { expect, test } from "@playwright/test";

// Providers → Load catalog must reach the server (it called a missing route until 2026-12-06), and the catalog's
// models must be offered, searchable, in a route's "Add target" box.
test("load a provider catalog and add one of its models to vellur-coder", async ({ page }) => {
  await page.goto("/#/models");
  const row = page.locator("tr", { hasText: "openrouter" }).first();
  const loaded = page.waitForResponse((r) => r.request().method() === "POST" && r.url().includes("/llm/providers/openrouter/catalog"));
  await row.getByRole("button", { name: "Load catalog" }).click();
  expect((await loaded).status()).toBe(200);
  await expect(page.getByText(/Catalog openrouter failed/)).toHaveCount(0);

  const box = page.locator("#nova-route-add-vellur-coder");
  await box.click();
  await box.fill("demo-chat");
  const option = page.getByRole("option", { name: /openrouter:demo-chat/ });
  await expect(option).toBeVisible();
  await option.click();
  await page.getByRole("button", { name: "Add to vellur-coder" }).click();
  await expect(page.locator("fieldset", { hasText: "vellur-coder" }).first().locator("li", { hasText: "openrouter:demo-chat" })).toBeVisible();
});

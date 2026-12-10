import { expect, test } from "@playwright/test";

test("owner can explicitly select and permit a visual judge on a new request", async ({ page }) => {
  await page.route("**/autopilot/api/agent/visual-critic/models", route => route.fulfill({
    json: { models: [{ target: "test:vision", price: [0.01, 0.1] }] },
  }));
  let submitted: Record<string, unknown> | undefined;
  await page.route("**/autopilot/api/tickets", async route => {
    if (route.request().method() !== "POST") return route.continue();
    submitted = route.request().postDataJSON();
    await route.fulfill({ json: { id: 98765 } });
  });
  await page.goto("/#/desk/new");
  await page.locator("#task-prompt").fill("Build an accessible room");
  const checkbox = page.getByRole("checkbox", { name: /Enable experimental visual review/ });
  await expect(checkbox).not.toBeChecked();
  await checkbox.check();
  await expect(page.getByRole("button", { name: "Submit request" })).toBeDisabled();
  await page.locator("#critic-model").selectOption("test:vision");
  await expect(page.locator("#critic-budget")).toHaveValue("0.03");
  await page.getByRole("button", { name: "Submit request" }).click();
  await expect.poll(() => submitted).toBeTruthy();
  expect(submitted?.visual_critic).toEqual({
    enabled: true, target: "test:vision", allowed_targets: ["test:vision"], budget_usd: 0.03,
  });
});

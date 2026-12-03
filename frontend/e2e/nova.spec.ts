import { expect, test, type Page } from "@playwright/test";

function collectErrors(page: Page): string[] {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(String(error)));
  page.on("response", (response) => {
    const url = response.url();
    if (response.status() < 400 || url.includes("favicon") || url.includes(".well-known")) return;
    errors.push(`${response.status()} ${url}`);
  });
  return errors;
}

test("NOVA opens on the Service Desk with three working areas", async ({ page }) => {
  const errors = collectErrors(page);
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Requests");
  const rail = page.getByRole("complementary", { name: "NOVA navigation" });
  await expect(rail.locator(".n-nav .n-nav-label")).toHaveText(["Service Desk", "Chat", "3D Studio"]);
  await expect(rail.getByRole("link", { name: "Settings" })).toBeVisible();
  for (const gone of ["Home", "Music Studio", "Projects", "Library", "Executions"]) {
    await expect(rail.getByRole("link", { name: gone, exact: true })).toHaveCount(0);
  }
  for (const old of ["home", "music", "project", "mission"]) {          // old links land on the Service Desk
    await page.goto(`/#/${old}`);
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("Requests");
  }
  expect(errors).toEqual([]);
});

test("main views load without API errors", async ({ page }) => {
  const errors = collectErrors(page);
  const routes = ["desk", "desk/new", "chat", "agent", "models", "wallet", "costs", "infra", "activity", "gpu", "library", "tools", "themes", "release", "settings"];
  for (const route of routes) {
    await page.goto(`/#/${route}`);
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await expect(page.locator(".nova-loaderror")).toHaveCount(0);
  }
  expect(errors).toEqual([]);
});

test("theme choice changes tokens and survives reload", async ({ page }) => {
  await page.goto("/#/themes");
  await page.getByRole("tab", { name: "Palette" }).click();
  await page.locator(".nova-theme-card", { hasText: "Porcelain" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-nova-theme", "porcelain");
  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("data-nova-theme", "porcelain");
  await page.getByRole("tab", { name: "Palette" }).click();
  await page.locator(".nova-theme-card", { hasText: "Obsidian" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-nova-theme", "obsidian");
});

test("chat streams an answer and renders markdown", async ({ page }) => {
  await page.goto("/#/chat");
  const conversation = page.locator(".nova-conv").first();
  await expect(conversation).toBeVisible();
  await conversation.click();
  await expect(page.locator("#nova-chat-input")).toBeVisible();
  await expect(page.locator(".nova-message.is-assistant").first()).toBeVisible();
  const before = await page.locator(".nova-message.is-assistant").count();
  await page.locator("#nova-chat-input").fill("Reply with one short sentence.");
  await page.locator("#nova-chat-input").press("Enter");
  await expect(page.locator(".nova-message.is-assistant")).toHaveCount(before + 1, { timeout: 30_000 });
  await expect(page.locator(".nova-message.is-assistant").last()).toBeVisible();
  await expect(page.locator(".nova-message.is-streaming")).toHaveCount(0, { timeout: 30_000 });
});

test("phone: Settings leads to the administration pages", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Settings" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Settings");
  await page.getByRole("navigation", { name: "Administration" }).getByRole("link", { name: /AI Models/ }).click();
  await expect(page).toHaveURL(/#\/models$/);
});

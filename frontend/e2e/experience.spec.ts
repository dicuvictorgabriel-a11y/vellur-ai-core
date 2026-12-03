import { expect, test } from "@playwright/test";

test.describe("NOVA Experience 3.0", () => {
  test("material and accent are independent of the palette, apply live and survive a reload", async ({ page }) => {
    await page.goto("/#/themes");
    await expect(page.getByRole("radiogroup", { name: "Materials" })).toBeVisible();
    await page.getByRole("radio", { name: /^Graphite/ }).click();
    await expect(page.locator("html")).toHaveAttribute("data-material", "graphite");
    await page.getByRole("radio", { name: "Lavender Pearl" }).click();
    await expect(page.locator("html")).toHaveAttribute("data-accent", "custom");
    await page.getByRole("tab", { name: "Palette" }).click();
    await page.getByRole("radio", { name: /Midnight Cobalt/ }).click();
    await expect(page.locator("html")).toHaveAttribute("data-nova-theme", "cobalt");
    await expect(page.locator("html")).toHaveAttribute("data-material", "graphite"); // palette change keeps material
    const accent = await page.evaluate(() => getComputedStyle(document.documentElement).getPropertyValue("--nova-accent").trim());
    expect(accent).toBe("#b9a6ff");                                                  // custom accent beats the palette
    await page.reload();
    await expect(page.locator("html")).toHaveAttribute("data-material", "graphite"); // first paint from the cookie
    await page.getByRole("radio", { name: /^Aluminium/ }).click();
    await page.getByRole("radio", { name: "Theme" }).click();
    await expect(page.locator("html")).not.toHaveAttribute("data-accent", "custom");
    await page.getByRole("tab", { name: "Palette" }).click();
    await page.getByRole("radio", { name: /Obsidian/ }).click();
  });

  test("command palette navigates", async ({ page }) => {
    await page.goto("/#/desk");
    await expect(page.getByRole("button", { name: /Search and commands/ }).first()).toBeVisible();
    await page.keyboard.press("Control+k");
    const dialog = page.getByRole("dialog", { name: "Command palette" });
    await expect(dialog).toBeVisible();
    const search = page.getByRole("combobox", { name: "Search commands" });
    await expect(search).toBeFocused();
    await search.fill("models");
    await expect(dialog.getByRole("option", { selected: true })).toContainText("Models");
    await page.keyboard.press("Enter");
    await expect(page).toHaveURL(/#\/models$/);
    await expect(dialog).toHaveCount(0);
  });

  test("a conversation becomes a request with chosen context", async ({ page }) => {
    await page.goto("/#/chat");
    await page.locator(".nova-conv").first().click();
    await page.getByRole("button", { name: /Create request/ }).click();
    const dialog = page.getByRole("dialog", { name: "Create request from conversation" });
    await dialog.locator("#to-task-goal").fill("Build what we discussed");
    await dialog.getByRole("button", { name: /Continue to request/ }).click();
    await expect(page).toHaveURL(/#\/desk\/new$/);
    await expect(page.locator("#task-prompt")).toHaveValue(/^Build what we discussed[\s\S]*Context from the conversation/);
  });

  test("task workspace tabs and phone layout without horizontal scroll", async ({ page }) => {
    await page.goto("/#/agent/1");
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    for (const name of ["Activity", "Changes", "Preview", "Delivery", "Overview"]) {
      await page.getByRole("tab", { name: new RegExp(`^${name}`) }).click();
      await expect(page.getByRole("tab", { name: new RegExp(`^${name}`) })).toHaveAttribute("aria-selected", "true");
    }
    await page.setViewportSize({ width: 390, height: 844 });
    for (const route of ["agent/1", "chat", "studio", "settings", "themes", "desk", "desk/new", "desk/1", "wallet", "infra", "tools"]) {
      await page.goto(`/#/${route}`);
      await page.waitForTimeout(400);
      expect(await page.evaluate(() => document.documentElement.scrollWidth), route).toBeLessThanOrEqual(390);
    }
  });

  test("the Preview tab shows the task's web page at once", async ({ page }) => {
    await page.goto("/#/agent/1");
    await page.getByRole("tab", { name: /^Preview/ }).click();
    const pane = page.getByTestId("preview-pane");
    // the runner reports a static project ("static"): it must be shown, not left as an empty card
    await expect(pane.getByText("Serving the project folder")).toBeVisible();
    await expect(page.frameLocator("iframe[title='Task preview']").locator("#demo-preview")).toHaveText("Demo project preview");
    await expect(pane.getByRole("link", { name: /Open in new tab/ })).toHaveAttribute("href", /^\/autopilot\/preview\/[^/]+\/$/);
    await pane.getByRole("button", { name: "Reload preview" }).click();
    await expect(page.frameLocator("iframe[title='Task preview']").locator("#demo-preview")).toBeVisible();
  });

  test("phone: tab bar with Requests, Chat, new work, 3D Studio and Settings", async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto("/#/desk");
    const bar = page.getByRole("navigation", { name: "Main" });
    await expect(bar).toBeVisible();
    await bar.getByRole("link", { name: /Chat/ }).click();
    await expect(page).toHaveURL(/#\/chat$/);
    await bar.getByRole("link", { name: /Requests/ }).click();
    await expect(page).toHaveURL(/#\/desk$/);
    await bar.getByRole("button", { name: "Start something new" }).click();
    await page.getByRole("dialog", { name: "Start something new" }).getByRole("button", { name: /New request/ }).click();
    await expect(page).toHaveURL(/#\/desk\/new$/);
    await bar.getByRole("link", { name: /3D Studio/ }).click();
    await expect(page).toHaveURL(/#\/studio$/);
    await bar.getByRole("link", { name: /Settings/ }).click();
    await expect(page).toHaveURL(/#\/settings$/);
    await expect(bar.getByRole("button", { name: "Everything in NOVA" })).toHaveCount(0);
  });
});

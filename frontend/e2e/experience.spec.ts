import { expect, test } from "@playwright/test";

test.describe("NOVA Experience 2.0", () => {
  test("material is independent of the palette, applies live and survives a reload", async ({ page }) => {
    await page.goto("/#/themes");
    await expect(page.getByRole("radiogroup", { name: "Materials" })).toBeVisible();
    await page.getByRole("radio", { name: /Smoked Optical Glass/ }).click();
    await expect(page.locator("html")).toHaveAttribute("data-material", "glass");
    const theme = await page.locator("html").getAttribute("data-nova-theme");
    await page.getByRole("radio", { name: /Midnight Cobalt/ }).click();
    await expect(page.locator("html")).toHaveAttribute("data-nova-theme", "cobalt");
    await expect(page.locator("html")).toHaveAttribute("data-material", "glass");     // palette change keeps material
    const radius = await page.locator(".nova-material-knobs").evaluate((el) => getComputedStyle(el).borderTopLeftRadius);
    expect(radius).toBe("14px");
    await page.reload();
    await expect(page.locator("html")).toHaveAttribute("data-material", "glass");     // first paint from the cookie
    await page.getByRole("radio", { name: /Carbon Flat/ }).click();
    await expect(page.locator(".nova-material-knobs")).toHaveCount(0);
    expect(theme).toBeTruthy();
    await page.getByRole("radio", { name: /Machined Aluminium/ }).click();
  });

  test("command palette navigates and finds tasks", async ({ page }) => {
    await page.goto("/#/home");
    await expect(page.getByRole("button", { name: /Search and commands/ }).first()).toBeVisible();  // shell mounted
    await page.keyboard.press("Control+k");
    const dialog = page.getByRole("dialog", { name: "Command palette" });
    await expect(dialog).toBeVisible();
    const search = page.getByRole("combobox", { name: "Search commands" });
    await expect(search).toBeFocused();
    await search.fill("models");
    await expect(page.getByRole("option", { selected: true })).toContainText("Models");
    await page.keyboard.press("Enter");
    await expect(page).toHaveURL(/#\/models$/);
    await expect(dialog).toHaveCount(0);
  });

  test("phone: bottom bar reaches everyday places and no horizontal scroll", async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto("/#/home");
    const bar = page.getByRole("navigation", { name: "Main" });
    await expect(bar).toBeVisible();
    await bar.getByRole("link", { name: "Agent" }).click();
    await expect(page).toHaveURL(/#\/agent$/);
    await bar.getByRole("button", { name: "Search and commands" }).click();
    await expect(page.getByRole("dialog", { name: "Command palette" })).toBeVisible();
    await page.keyboard.press("Escape");
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  });
});

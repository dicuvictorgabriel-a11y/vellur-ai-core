import { expect, test, type Frame, type Page } from "@playwright/test";

// NOVA Game Studio on the preview (dev/studio-demo stands in for a Unity WebGL build with NOVA's kit; the real bridge is
// tested by the Unity starter's PlayMode tests in CI and the controller by autopilot/tests/test_gamestudio.py).
// Checks the page wiring: open a project, start the preview, hierarchy, inspector edits applied in the game and
// recorded, undo/redo replayed in the game, duplicate, protection, tap-to-select in the scene, phone layout.

const game = (page: Page): Frame => {
  const f = page.frames().find((x) => x.url().includes("/autopilot/live/"));
  if (!f) throw new Error("game frame not found");
  return f;
};
type Demo = { objs: Record<string, { name: string; active: boolean; t: { p: number[] }; props: Record<string, { value: number }> }>; editing: boolean; tool: string };
const demo = (page: Page) => game(page).evaluate(() => {
  const d = (window as unknown as { __studioDemo: Demo }).__studioDemo;
  return { objs: JSON.parse(JSON.stringify(d.objs)) as Demo["objs"], editing: d.editing, tool: d.tool };
});

async function open(page: Page) {
  await page.goto("/#/gamestudio");
  await page.getByTestId("gs-projects").getByRole("button", { name: /Boat Attack \(demo\)/ }).click();
  await expect(page.getByTestId("gs-workspace")).toBeVisible();
  await page.getByTestId("gs-start").click();
  await expect(page.getByTestId("gs-frame")).toHaveAttribute("sandbox", "allow-scripts allow-pointer-lock");
  await expect(page.getByTestId("gs-hierarchy")).toContainText("Player", { timeout: 20_000 });
}

test("game studio: inspect, edit, undo/redo, duplicate, protection, tap to select", async ({ page }) => {
  test.setTimeout(90_000);
  await page.setViewportSize({ width: 1440, height: 900 });
  await open(page);
  expect((await demo(page)).editing).toBe(true);

  // Select from the hierarchy; the inspector shows the transform and the defined properties.
  await page.getByTestId("gs-hierarchy").getByRole("button", { name: /^Player/ }).click();
  const inspector = page.getByTestId("gs-inspector");
  await expect(inspector).toContainText("Player");
  await expect(inspector).toContainText("Acceleration");

  // A transform edit is applied in the running game, then recorded (unsaved).
  const px = inspector.getByRole("textbox", { name: "px" });
  await px.fill("3");
  await px.press("Enter");
  await expect.poll(async () => (await demo(page)).objs["Main:/Player"].t.p[0]).toBe(3);
  await expect(page.getByText(/unsaved edits/)).toBeVisible();

  // Undo/redo come from the controller and are replayed in the game.
  await page.getByTestId("gs-undo").click();
  await expect.poll(async () => (await demo(page)).objs["Main:/Player"].t.p[0]).toBe(0);
  await page.getByTestId("gs-redo").click();
  await expect.poll(async () => (await demo(page)).objs["Main:/Player"].t.p[0]).toBe(3);

  // A property edit is clamped by the game's definition and recorded with its category.
  const acc = inspector.getByRole("textbox", { name: "Acceleration" });
  await acc.fill("99");
  await acc.press("Enter");
  await expect.poll(async () => (await demo(page)).objs["Main:/Player"].props["PlayerBall.acceleration"].value).toBe(60);
  await expect(acc).toHaveValue("60");

  // Duplicate creates a studio: object; undo destroys it in the game.
  await inspector.getByRole("button", { name: "Duplicate" }).click();
  await expect(page.getByTestId("gs-hierarchy")).toContainText("Player (copy)");
  await page.getByTestId("gs-undo").click();
  await expect(page.getByTestId("gs-hierarchy")).not.toContainText("Player (copy)");
  expect(Object.keys((await demo(page)).objs).some((k) => k.startsWith("studio:"))).toBe(false);

  // History lists the edits.
  await page.getByTestId("gs-tab-history").click();
  await expect(page.getByTestId("gs-history")).toContainText("Moved Main:/Player");
  await expect(page.getByTestId("gs-history")).toContainText("PlayerBall.acceleration");

  // Protecting "character" refuses the edit and puts the game back.
  await page.getByTestId("gs-tab-settings").click();
  await page.getByRole("checkbox", { name: /Character/ }).check();
  await page.getByRole("button", { name: "Save protection" }).click();
  await expect(page.getByText("Protection saved.")).toBeVisible();
  await page.getByTestId("gs-tab-scene").click();
  await page.getByTestId("gs-hierarchy").getByRole("button", { name: /^Player/ }).click();
  const acc2 = page.getByTestId("gs-inspector").getByRole("textbox", { name: "Acceleration" });
  await acc2.fill("10");
  await acc2.press("Enter");
  await expect(page.getByRole("alert").filter({ hasText: /Protected/ })).toBeVisible();
  await expect.poll(async () => (await demo(page)).objs["Main:/Player"].props["PlayerBall.acceleration"].value).toBe(60);

  // Tool and mode buttons reach the game.
  await page.getByRole("button", { name: "Rotate" }).click();
  await expect.poll(async () => (await demo(page)).tool).toBe("rotate");
  await page.getByRole("button", { name: "Play", exact: true }).click();
  await expect.poll(async () => (await demo(page)).editing).toBe(false);
  await page.getByRole("button", { name: "Edit", exact: true }).click();
  await expect.poll(async () => (await demo(page)).editing).toBe(true);

  // A tap in the scene selects through the game's own picking (event from the frame).
  const box = (await page.getByTestId("gs-frame").boundingBox())!;
  await page.mouse.click(box.x + box.width * ((480 + 4 * 40) / 960), box.y + box.height * ((400 - 2 * 30) / 540));
  await expect(page.getByTestId("gs-inspector")).toContainText("Dock");

  // Saving needs GitHub, which the preview does not have: a clear error, nothing lost.
  await page.getByTestId("gs-save").click();
  await expect(page.getByRole("alert").filter({ hasText: /GitHub token/ })).toBeVisible();
  await expect(page.getByText(/unsaved edits/)).toBeVisible();
});

test("game studio: phone layout puts the game first and the panels below", async ({ page }) => {
  test.setTimeout(60_000);
  await page.setViewportSize({ width: 390, height: 844 });
  await open(page);
  const frame = (await page.getByTestId("gs-frame").boundingBox())!;
  const panels = (await page.getByTestId("gs-tab-scene").boundingBox())!;
  expect(frame.width).toBeGreaterThan(300);
  expect(panels.y).toBeGreaterThan(frame.y + frame.height - 1);
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(overflow).toBeLessThanOrEqual(1);
  await page.getByTestId("gs-hierarchy").getByRole("button", { name: /^Sun/ }).click();
  await expect(page.getByTestId("gs-inspector")).toContainText("Intensity");
});

test("game studio: an import in progress offers Finish import", async ({ page }) => {
  await page.goto("/#/gamestudio");
  const item = page.getByTestId("gs-projects").getByRole("button", { name: /Imported \(demo\)/ });
  await expect(item).toContainText("Imported from demo/upstream");
  await item.click();
  const notice = page.getByTestId("gs-import");
  await expect(notice).toContainText("Importing demo/upstream");
  await expect(notice.getByRole("button", { name: "Finish import" })).toBeVisible();
});

test("game studio: native editing explains clearly when no PC is connected", async ({ page }) => {
  await page.goto("/#/gamestudio");
  await page.getByTestId("gs-projects").getByRole("button", { name: /Boat Attack \(demo\)/ }).click();
  const host = page.getByTestId("gs-host");
  await expect(host.getByTestId("gs-host-state")).toHaveText("unavailable");
  await expect(host.getByTestId("gs-host-reason")).toContainText("not switched on");
  await host.getByTestId("gs-host-authorize").click();
  await expect(host.getByTestId("gs-host-reason")).toContainText("relay is too old");
});

test("game studio: Live Director on a phone shows real-capture timeline, before/after and a pinned note", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/#/gamestudio");
  await page.getByTestId("gs-projects").getByRole("button", { name: /Boat Attack \(demo\)/ }).click();
  const dir = page.getByTestId("gs-director");
  await expect(dir.getByTestId("gs-dir-state")).toHaveText("PC not ready");
  await expect(dir.getByTestId("gs-dir-capture")).toBeDisabled();                 // fails closed without a ready PC
  await expect(dir.getByTestId("gs-play-state")).toHaveText("Laptop not ready");
  await expect(dir.getByTestId("gs-play-start")).toBeDisabled();                  // one big Start game button, closed too
  const big = await dir.getByTestId("gs-play-start").boundingBox();
  expect(big && big.height).toBeGreaterThanOrEqual(48);                           // easy to tap
  await expect(dir.getByTestId("gs-dir-timeline").getByRole("button")).toHaveCount(2);
  const img = dir.getByTestId("gs-dir-frame").locator("img").first();
  await expect(img).toHaveJSProperty("complete", true);
  expect(await img.evaluate((i: HTMLImageElement) => i.naturalWidth)).toBe(320);   // a real PNG served by NOVA
  await dir.getByTestId("gs-dir-view-scene").click();
  await expect(img).toHaveAttribute("src", /capture\/scene$/);
  await dir.getByTestId("gs-dir-view-game").click();
  await dir.getByTestId("gs-dir-compare").click();
  await expect(dir.getByTestId("gs-dir-before")).toBeVisible();
  await dir.getByRole("slider", { name: "Before / after divider" }).fill("20");
  await expect(dir.getByTestId("gs-dir-before")).toHaveAttribute("style", /inset\(0px 80% 0px 0px\)|inset\(0 80% 0 0\)/);
  await dir.getByTestId("gs-dir-compare").click();
  await dir.getByTestId("gs-dir-frame").click({ position: { x: 100, y: 60 } });
  await expect(dir.getByTestId("gs-dir-pin")).toBeVisible();
  await dir.getByTestId("gs-dir-text").fill("make the water brighter");
  await expect(dir.getByTestId("gs-dir-send")).toHaveText("No agent task yet");     // no request for this game yet
  await expect(dir.getByTestId("gs-dir-send")).toBeDisabled();
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(overflow).toBeLessThanOrEqual(0);
});

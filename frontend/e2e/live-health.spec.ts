import { expect, test, type Frame, type Page } from "@playwright/test";

// Live Game runtime health (docs/RUNTIME-INTEGRITY.md): "running" is not "healthy". The preview stub (dev/live-demo)
// loads the real nova-live.js bridge; errors are produced inside the game frame like the engine would print them.

async function liveBuild(page: Page): Promise<number> {
  for (let id = 1; id < 20; id++) {
    const r = await page.request.get(`/autopilot/api/xbox/builds/${id}/live`);
    if (r.ok() && (await r.json()).build?.web?.available) return id;
  }
  throw new Error("the preview has no build with a browser version");
}
const game = (page: Page): Frame => {
  const f = page.frames().find((x) => x.url().includes("/autopilot/live/"));
  if (!f) throw new Error("game frame not found");
  return f;
};

test("live game: health goes from healthy to error storm, the diagnostics aggregate it and send it to a revision", async ({ page }) => {
  test.setTimeout(60_000);
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.goto(`/#/live/${await liveBuild(page)}`);
  const chip = page.getByTestId("live-status");
  await expect(chip).toHaveAttribute("data-health", "healthy", { timeout: 20_000 });
  await expect(chip).toContainText("Running · healthy");

  // A recurring engine error, 40 times in two seconds (the shape of the CHAOS storm), plus one warning.
  await game(page).evaluate(async () => {
    console.warn("WARNING: deprecated set_param");
    for (let i = 0; i < 40; i++) {
      console.error(`ERROR: Condition "!is_inside_tree()" is true. Node @Spatial@${i}`);
      console.error("   at: get_global_transform (scene/3d/spatial.cpp:231)");
      await new Promise((r) => setTimeout(r, 50));
    }
  });
  await expect(chip).toHaveAttribute("data-health", "error_storm", { timeout: 6000 });
  await expect(chip).toContainText("Runtime error storm");

  await chip.click();
  const diag = page.getByTestId("live-diagnostics");
  await expect(diag).toBeVisible();
  await expect(page.getByTestId("live-diag-errors")).toHaveText("40");
  // one signature for the 40 lines (node ids normalised), its location joined, and the warning kept apart
  await expect(diag.locator(".lv-diag-list li.is-error")).toHaveCount(1);
  await expect(diag.locator(".lv-diag-list li.is-error")).toContainText("×40");
  await expect(diag.locator(".lv-diag-list li.is-warning")).toHaveCount(1);
  await expect(page.getByTestId("live-diag-verified")).toContainText(/not run for this build|Chromium/);

  await page.getByTestId("live-diag-send").click();
  const text = page.getByTestId("live-feedback-text");
  await expect(text).toHaveValue(/Errors: 40 \(1 unique\)/);
  await expect(text).toHaveValue(/spatial\.cpp:231/);
});

test("live game on a phone: no NOVA bars over the game", async ({ page }) => {
  test.setTimeout(60_000);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(`/#/live/${await liveBuild(page)}`);
  await expect(page.getByTestId("live-status")).toContainText("Running", { timeout: 20_000 });
  await expect(page.locator(".n-shell.is-immersive")).toHaveCount(1);
  await expect(page.locator(".n-tabbar")).toBeHidden();
  await expect(page.locator(".n-topbar")).toBeHidden();
  const box = (await page.getByTestId("live-frame").boundingBox())!;
  expect(box.y + box.height).toBeLessThanOrEqual(844);
  // leaving Live Game brings the navigation back
  await page.goto("/#/desk");
  await expect(page.locator(".n-shell.is-immersive")).toHaveCount(0);
  await expect(page.locator(".n-tabbar")).toBeVisible();
});

import { expect, test, type Frame, type Page } from "@playwright/test";

// Owner report 2026-12-06 (iPhone, Safari): in Live Game neither the touch controller nor a physical Xbox controller
// moved the game. Two causes are covered here with the preview stub (dev/live-demo reads navigator.getGamepads() like
// the engine): a frame whose Gamepad API throws (denied) must still get the virtual controller, and a controller that
// only the NOVA page sees is forwarded into the game. Real Safari and a real controller are NOT tested here.
test.use({ hasTouch: true, viewport: { width: 1280, height: 720 } });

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
const demo = (page: Page) => game(page).evaluate(() => (window as unknown as { __demo: { down: string[]; axes: Record<string, number> } }).__demo);

test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => {
    if (location.pathname.includes("/autopilot/live/")) {
      // The game frame: the browser denies it the Gamepad API.
      navigator.getGamepads = () => { throw new DOMException("gamepad is not allowed in this frame", "SecurityError"); };
      return;
    }
    // The NOVA page: one physical controller, driven by the test through window.__pad.
    const w = window as unknown as { __pad: { a: number; lx: number } };
    w.__pad = { a: 0, lx: 0 };
    navigator.getGamepads = () => [{
      id: "Xbox Wireless Controller (STANDARD GAMEPAD)", index: 0, connected: true, mapping: "standard", timestamp: performance.now(),
      axes: [w.__pad.lx, 0, 0, 0],
      buttons: Array.from({ length: 17 }, (_, i) => ({ pressed: i === 0 && w.__pad.a > 0.5, touched: false, value: i === 0 ? w.__pad.a : 0 })),
      vibrationActuator: null, hapticActuators: [],
    } as unknown as Gamepad];
  });
});

test("live game: a physical controller seen by the page reaches a frame that is denied the Gamepad API", async ({ page }) => {
  test.setTimeout(60_000);
  await page.goto(`/#/live/${await liveBuild(page)}`);
  await expect(page.getByTestId("live-status")).toContainText("Running", { timeout: 20_000 });
  await expect(page.getByTestId("live-frame")).toHaveAttribute("allow", /gamepad \*/);
  await expect(page.getByTestId("live-input")).toContainText("Controller connected");

  await page.evaluate(() => { (window as unknown as { __pad: { a: number; lx: number } }).__pad = { a: 1, lx: 0.9 }; });
  await expect.poll(async () => (await demo(page)).down.join(","), { timeout: 5000 }).toBe("A");
  expect((await demo(page)).axes.lx).toBeGreaterThan(0.8);
  await expect(page.getByTestId("live-input")).toContainText("Game gets input", { timeout: 5000 });

  await page.evaluate(() => { (window as unknown as { __pad: { a: number; lx: number } }).__pad = { a: 0, lx: 0 }; });
  await expect.poll(async () => (await demo(page)).down.length, { timeout: 5000 }).toBe(0);
  expect((await demo(page)).axes.lx).toBe(0);

  // The error storm (owner's recording: +16-17 errors/s on the menu): the bridge sampled the denied API every 50 ms
  // and each call threw "Uncaught SecurityError". Reproduced with the previous nova-live.js (+20/s here); now none.
  const errors = () => game(page).evaluate(() => (window as unknown as { __novaLive: { errors: number } }).__novaLive.errors);
  const before = await errors();
  await page.waitForTimeout(2000);
  expect(await errors()).toBe(before);
  expect(before).toBe(0);
});

test("live game: the touch controller works in a frame that is denied the Gamepad API", async ({ page }) => {
  test.setTimeout(60_000);
  await page.goto(`/#/live/${await liveBuild(page)}`);
  await expect(page.getByTestId("live-status")).toContainText("Running", { timeout: 20_000 });
  const show = page.getByRole("button", { name: "Show controls" });
  const collapsed = await show.isVisible();
  if (collapsed) await show.click();
  const toggle = page.getByRole("button", { name: "Touch controller" });
  if ((await toggle.getAttribute("aria-pressed")) !== "true") await toggle.click();
  if (collapsed) await page.getByRole("button", { name: "Hide controls" }).click();
  const box = (await page.locator(".lv-face .is-b").boundingBox())!;
  const cdp = await page.context().newCDPSession(page);
  const p = { x: box.x + box.width / 2, y: box.y + box.height / 2, id: 1 };
  await cdp.send("Input.dispatchTouchEvent", { type: "touchStart", touchPoints: [p] });
  await expect.poll(async () => (await demo(page)).down.join(","), { timeout: 5000 }).toBe("B");
  await cdp.send("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] });
  await expect.poll(async () => (await demo(page)).down.length, { timeout: 5000 }).toBe(0);
});

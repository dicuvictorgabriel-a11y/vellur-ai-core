import { expect, test, type Frame, type Page } from "@playwright/test";

// Live Game Studio on the preview (dev/live-demo stands in for the Godot web export; the real engine is tested in
// autopilot/tests/test_live.py). Checks the page wiring: entry from the Xbox card, the sandboxed frame, the touch
// controller with several fingers at once, analog triggers, release on focus loss, capture and feedback.
test.use({ hasTouch: true, viewport: { width: 1280, height: 720 } });

async function liveBuild(page: Page): Promise<{ id: number; task: number }> {
  for (let id = 1; id < 20; id++) {
    const r = await page.request.get(`/autopilot/api/xbox/builds/${id}/live`);
    if (!r.ok()) continue;
    const body = await r.json();
    if (body.build?.web?.available) return { id, task: body.build.task_id };
  }
  throw new Error("the preview has no build with a browser version");
}

const game = (page: Page): Frame => {
  const f = page.frames().find((x) => x.url().includes("/autopilot/live/"));
  if (!f) throw new Error("game frame not found");
  return f;
};
const demo = (page: Page) => game(page).evaluate(() => (window as unknown as { __demo: { axes: Record<string, number>; down: string[]; pads: number } }).__demo);

async function center(page: Page, selector: string, dx = 0, dy = 0) {
  const box = (await page.locator(selector).first().boundingBox())!;
  return { x: box.x + box.width / 2 + dx * box.width / 2, y: box.y + box.height / 2 + dy * box.height / 2 };
}

test("live game: touch controller, triggers, release, feedback", async ({ page }) => {
  test.setTimeout(90_000);
  await page.goto("/#/desk");
  const b = await liveBuild(page);
  await page.goto(`/#/agent/${b.task}`);
  await page.getByTestId("xbox-play-browser").click();
  await expect(page).toHaveURL(new RegExp(`#/live/${b.id}$`));
  const frame = page.getByTestId("live-frame");
  await expect(frame).toHaveAttribute("sandbox", "allow-scripts allow-pointer-lock");
  await expect(page.getByTestId("live-status")).toContainText("Running", { timeout: 20_000 });
  await expect(page.getByText(/not the Xbox build/)).toBeVisible();

  // On a touch device the toolbar starts collapsed and the controller is on from the start.
  const show = page.getByRole("button", { name: "Show controls" });
  const collapsed = await show.isVisible();
  if (collapsed) await show.click();
  const toggle = page.getByRole("button", { name: "Touch controller" });
  await expect(toggle).toBeVisible();
  if ((await toggle.getAttribute("aria-pressed")) !== "true") await toggle.click();
  if (collapsed) await page.getByRole("button", { name: "Hide controls" }).click(); // give the game the whole screen again
  await expect(page.getByTestId("virtual-pad")).toBeVisible();

  // Three fingers at once: left stick pushed right, A held, RT pulled fully.
  const cdp = await page.context().newCDPSession(page);
  const stick = await center(page, '[data-stick="left"]');
  const a = await center(page, '.lv-face .is-a');
  const rt = await center(page, '[data-trigger="rt"]', 0, 0.95);
  const touch = (type: string, points: { x: number; y: number; id: number }[]) =>
    cdp.send("Input.dispatchTouchEvent", { type, touchPoints: points.map((p) => ({ x: p.x, y: p.y, id: p.id })) });
  await touch("touchStart", [{ ...stick, id: 1 }]);
  await touch("touchMove", [{ x: stick.x + 120, y: stick.y, id: 1 }]);
  await touch("touchStart", [{ x: stick.x + 120, y: stick.y, id: 1 }, { ...a, id: 2 }]);
  await touch("touchStart", [{ x: stick.x + 120, y: stick.y, id: 1 }, { ...a, id: 2 }, { ...rt, id: 3 }]);
  await expect.poll(async () => (await demo(page)).down.sort().join(","), { timeout: 5000 }).toBe("A,RT");
  let s = await demo(page);
  expect(s.pads).toBe(1);
  expect(s.axes.lx).toBeGreaterThan(0.8);
  expect(Math.abs(s.axes.ly)).toBeLessThan(0.1);
  expect(s.axes.rt).toBeGreaterThan(0.9);
  await touch("touchEnd", []);
  await expect.poll(async () => (await demo(page)).down.length, { timeout: 5000 }).toBe(0);
  s = await demo(page);
  expect(s.axes.lx).toBe(0);
  expect(s.axes.rt).toBe(0);

  // Analog trigger: a touch near the top is a light pull.
  const ltTop = await center(page, '[data-trigger="lt"]', 0, -0.6);
  await touch("touchStart", [{ ...ltTop, id: 4 }]);
  await expect.poll(async () => (await demo(page)).axes.lt, { timeout: 5000 }).toBeGreaterThan(0.05);
  s = await demo(page);
  expect(s.axes.lt).toBeLessThan(0.5);
  await touch("touchEnd", []);
  await expect.poll(async () => (await demo(page)).axes.lt, { timeout: 5000 }).toBe(0);

  // Held buttons are released when the page loses focus (no stuck input).
  await touch("touchStart", [{ ...a, id: 5 }]);
  await expect.poll(async () => (await demo(page)).down.join(","), { timeout: 5000 }).toBe("A");
  await page.evaluate(() => window.dispatchEvent(new Event("blur")));
  await expect.poll(async () => (await demo(page)).down.length, { timeout: 5000 }).toBe(0);
  await touch("touchEnd", []);

  // Feedback: last 30 seconds + screenshot + text, sent to the same request/task with attachments.
  if (await show.isVisible()) await show.click();
  await page.getByTestId("live-feedback-toggle").click();
  await expect(page.getByTestId("live-feedback")).toBeVisible();
  await page.getByTestId("live-save-clip").click();
  await expect(page.locator(".lv-captures li", { hasText: "Last 30 seconds" })).toBeVisible({ timeout: 10_000 });
  await page.getByRole("button", { name: "Screenshot" }).click();
  await expect(page.locator(".lv-captures li", { hasText: "Screenshot" })).toBeVisible();
  await page.getByRole("button", { name: "Mark this moment" }).click();
  await page.getByTestId("live-feedback-text").fill("The square jitters when I hold RT.");
  const sent = page.waitForRequest((r) => r.method() === "POST" && /\/(revise|messages)$/.test(r.url()));
  await page.getByTestId("live-send").click();
  const body = (await sent).postDataJSON() as { text: string; attachments: string[] };
  expect(body.attachments.length).toBe(3); // clip, screenshot, evidence.json
  expect(body.text).toContain("The square jitters when I hold RT.");
  expect(body.text).toContain(`browser build #${b.id}`);
  expect(body.text).toContain("not evidence about the Xbox");
  await expect(page.getByText(/^Sent/).first()).toBeVisible({ timeout: 10_000 });
});

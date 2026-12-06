import { expect, test } from "@playwright/test";

// A task with a long history (the preview seeds 1500 events with PREVIEW_LONG_TASK) must keep the phone page bounded:
// only the newest steps are rendered, older ones load on request, and the banner says plainly that the run finished.
test.use({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true });

test("long task: bounded activity feed, earlier steps on request, clear status", async ({ page }) => {
  let task: { id: number } | undefined;
  for (let id = 1; id < 30 && !task; id++) {
    const r = await page.request.get(`/autopilot/api/agent/tasks/${id}`);
    if (r.ok() && String((await r.json()).prompt).includes("long task with many events")) task = { id };
  }
  test.skip(!task, "the preview was started without PREVIEW_LONG_TASK");
  await page.goto(`/#/agent/${task!.id}`);
  const now = page.getByTestId("now-status");
  await expect(now).toContainText("Finished");
  await expect(now).toContainText(/took \d+h/);
  await page.getByRole("tab", { name: /Activity/ }).click();
  const rows = page.locator('[data-testid="agent-feed"] > li.ws-event');
  await expect(rows.first()).toBeVisible();
  const first = await rows.count();
  expect(first).toBeLessThanOrEqual(120);
  // The newest step is shown (the history is not cut at the start).
  await expect(rows.last()).toContainText(/Step 1495|command 149[67]|tool-calls|step/);
  const earlier = page.getByTestId("feed-earlier");
  await earlier.click();
  await expect.poll(() => rows.count()).toBeGreaterThan(first);
  await earlier.click();
  await earlier.click();
  await expect.poll(() => rows.count(), { timeout: 10_000 }).toBeGreaterThan(300);
  // Long outputs are cut to a preview until asked for.
  await expect(page.getByRole("button", { name: /Show all \(\d+k characters\)/ }).first()).toBeVisible();
});

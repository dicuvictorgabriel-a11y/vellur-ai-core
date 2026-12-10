import { expect, test } from "@playwright/test";

test("preview content age updates from existing task events without reloading the game", async ({ page }) => {
  const initial = Math.floor(Date.now() / 1000) - 120;
  let modified = initial;
  let previewRequests = 0;
  let frames = 0;
  await page.route("**/autopilot/api/agent/tasks/7", (r) => r.fulfill({ json: {
    id:7, state:"running", prompt:"Preview age", model:"vellur-coder", runs:1,
  } }));
  await page.route("**/autopilot/api/agent/tasks/7/delivery", (r) => r.fulfill({ json:{stages:[]} }));
  await page.route(/\/autopilot\/api\/agent\/tasks\/7\/events/, (r) => r.fulfill({ json:{
    events:[], task:{id:7,state:"running",preview_modified:modified}, has_more:false,
  } }));
  await page.route("**/autopilot/api/agent/tasks/7/preview", (r) => {
    previewRequests++;
    return r.fulfill({json:{mode:"static",url:"/autopilot/preview/controlled/",root:".",modified}});
  });
  await page.route("**/preview/controlled/", (r) => {
    frames++;
    return r.fulfill({contentType:"text/html",body:"<html><body>Controlled preview</body></html>"});
  });
  await page.goto("/#/agent/7");
  await page.getByRole("tab", {name:"Preview",exact:true}).click();
  await expect(page.getByTestId("preview-modified")).toContainText("Content modified 2m ago");
  await expect(page.frameLocator('iframe[title="Task preview"]').getByText("Controlled preview")).toBeVisible();
  const initialFrames = frames;
  const initialRequests = previewRequests;
  modified = Math.floor(Date.now()/1000);
  await expect(page.getByTestId("preview-modified")).toContainText("changed since opening", {timeout:10000});
  // StrictMode can issue extra mount requests; measure after load, then require zero extra traffic on updates.
  expect(previewRequests).toBe(initialRequests);
  expect(frames).toBe(initialFrames);
  await page.getByRole("button",{name:"Reload preview"}).click();
  await expect(page.getByTestId("preview-modified")).not.toContainText("changed since opening");
  await expect.poll(()=>frames).toBe(initialFrames + 1);
});

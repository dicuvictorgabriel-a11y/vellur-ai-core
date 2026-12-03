import { expect, test } from "@playwright/test";

// The central acceptance journey on the staging preview (demo runner, empty workspace, no paid calls):
// create → agent works → review → revision on the same session → review → accept → close → reopen.
test("request lifecycle: create, revise, accept, close, reopen", async ({ page }) => {
  test.setTimeout(90_000);
  const title = `Desk journey ${Date.now()}`;
  await page.goto("/#/desk/new");
  await page.locator("#task-prompt").fill(`${title}\nMake the hero calmer.`);
  await page.locator("#task-repo").fill("Empty");
  await page.getByRole("option", { name: /Empty workspace/ }).click();
  await page.getByRole("button", { name: "Submit request" }).click();
  await expect(page).toHaveURL(/#\/desk\/\d+$/);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(title);
  await expect(page.locator(".tk-status").first()).toContainText(/In progress|Queued/);
  await expect(page.getByText(/Demo simulation finished/).first()).toBeVisible({ timeout: 25_000 });
  await expect(page.locator(".tk-status").first()).toContainText("Ready for review", { timeout: 15_000 });

  await page.getByRole("button", { name: "Request revision" }).click();
  await page.locator("#ticket-feedback").fill("Use a darker background");
  await page.getByRole("button", { name: "Send revision" }).click();
  await expect(page.locator(".tk-status").first()).toContainText(/In progress|Queued/, { timeout: 10_000 });
  await expect(page.locator(".tk-eyebrow")).toContainText("revision 2");
  await expect(page.locator(".tk-status").first()).toContainText("Ready for review", { timeout: 30_000 });

  page.once("dialog", (d) => void d.accept());
  await page.getByRole("button", { name: "Accept resolution" }).click();
  await expect(page.locator(".tk-status").first()).toContainText("Resolved");
  await page.getByRole("button", { name: "Close request" }).click();
  await expect(page.locator(".tk-status").first()).toContainText("Closed");
  await page.getByRole("tab", { name: /Timeline/ }).click();
  await expect(page.getByText("Revision 2 requested")).toBeVisible();
  await expect(page.getByText(/continued in the same session/)).toBeVisible();
  await page.getByRole("button", { name: "Reopen" }).click();
  await expect(page.locator(".tk-status").first()).toContainText("Waiting for you");

  await page.goto("/#/desk");
  await page.getByRole("tab", { name: /^All/ }).click();
  await expect(page.locator(".tk-row", { hasText: title })).toBeVisible();
});

// Application analysis (REA) inside the request workflow. The demo runner simulates REA's answers and says so.
test("analysis request: authorization, target, evidence tab", async ({ page }) => {
  test.setTimeout(60_000);
  const title = `Analysis journey ${Date.now()}`;
  await page.goto("/#/desk/new");
  await page.getByRole("radio", { name: "App analysis" }).click();
  await page.locator("#task-prompt").fill(`${title}\nHow does the material editor work? Then build an original one.`);
  await page.locator("#task-repo").fill("Empty");
  await page.getByRole("option", { name: /Empty workspace/ }).click();
  const submit = page.getByRole("button", { name: "Submit request" });
  await expect(submit).toBeDisabled();
  await page.locator("#req-analysis-target").fill(".vellur/attachments/app.asar");
  await expect(submit).toBeDisabled();                        // authorization is required
  await page.locator("#req-analysis-auth").check();
  await expect(page.locator("#req-analysis-web")).toBeDisabled(); // browser analysis is off until enabled in Tools
  await page.locator("#req-expected").fill("A report, then an original editor.");
  await expect(submit).toBeEnabled();
  await submit.click();

  await expect(page).toHaveURL(/#\/desk\/\d+$/);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(title);
  await expect(page.locator(".tk-eyebrow")).toContainText("Application analysis");
  await page.getByRole("tab", { name: "Overview" }).click();
  await expect(page.getByText("Analysis target")).toBeVisible();
  await expect(page.getByText("A report, then an original editor.", { exact: true })).toBeVisible();
  // The expected output is also an acceptance criterion NOVA verifies (docs/QUALITY.md).
  await expect(page.getByTestId("task-verification")).toContainText("A report, then an original editor.");
  await page.getByRole("tab", { name: "Evidence" }).click();
  const pane = page.getByTestId("evidence-pane");
  await expect(pane).toBeVisible();
  await expect(pane.getByTestId("evidence-calls")).toContainText("analyze_javascript_application", { timeout: 15_000 });
  await expect(pane.getByTestId("evidence-finding")).toHaveCount(5);
  await expect(pane.getByRole("heading", { name: /Assumption/ })).toBeVisible();
  await pane.getByText("Raw evidence (JSON)").click();
  await expect(pane.locator(".ev-raw pre")).toContainText('"kind": "observed"');
  // Let the simulated run finish: the runner takes one task at a time and the next spec starts its own.
  await expect(page.locator(".tk-status").first()).toContainText("Ready for review", { timeout: 25_000 });
});

test("new repository: always offered, name required, created before the request", async ({ page }) => {
  await page.goto("/#/desk/new");
  await page.locator("#task-prompt").fill("Start a new site with a landing page");
  await page.locator("#task-repo").fill("zz-no-such-repo");
  await page.getByRole("option", { name: /New repository/ }).click();     // offered even while filtering
  const submit = page.getByRole("button", { name: "Submit request" });
  await expect(page.locator("#req-new-repo")).toBeVisible();
  await expect(submit).toBeDisabled();                                       // a name is required
  await page.locator("#req-new-repo").fill("my new site");
  await expect(page.locator("#req-new-repo")).toHaveValue("my-new-site");
  await expect(page.locator("#req-new-repo-private")).toBeChecked();         // private by default
  await expect(page.getByText(/Creates a new private repository/)).toBeVisible();
  await submit.click();
  // The preview has no GitHub access: creating the repository is refused and no request is created.
  await expect(page.getByText(/GitHub token|not allowed to create repositories/).first()).toBeVisible();
  await expect(page).toHaveURL(/#\/desk\/new$/);
});

test("wallet shows balances section and the budget ledger", async ({ page }) => {
  await page.goto("/#/wallet");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Wallet & Usage");
  await expect(page.getByText("Monthly budget", { exact: true })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Fixed costs" })).toBeVisible();
});

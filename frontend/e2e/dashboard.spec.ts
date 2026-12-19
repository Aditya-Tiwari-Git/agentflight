import { expect, test } from "@playwright/test";

test("recruiter demo: landing → recorded fixture → checkpoint branch → compare → regression", async ({ page }) => {
  await page.route("**/api/v1/**", (route) => route.abort("failed"));
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Time travel for AI agents." })).toBeVisible();
  await expect(page.getByText("No AI key · no live provider calls · synthetic C-104 data")).toBeVisible();
  await page.getByRole("link", { name: "Browse recorded fixture" }).click();
  await expect(page).toHaveURL(/\/studio\//);
  await expect(page.getByText("Fixture browsing", { exact: true }).first()).toBeVisible();

  await page.getByRole("button", { name: "Replay Studio" }).click();
  await expect(page.getByRole("heading", { name: "Replay Studio" })).toBeVisible();
  await expect(page.getByRole("button", { name: "API required to run replay" })).toBeDisabled();
  await expect(page.getByText(/serializer v1/)).toBeVisible();
  await expect(page.getByText("run_9c4e7074b8ed:branch_demo_fix")).toBeVisible();

  await page.getByRole("button", { name: "Compare" }).click();
  await expect(page.getByRole("heading", { name: "Compare executions" })).toBeVisible();
  await expect(page.getByText("First observable divergence · get_invoices")).toBeVisible();
  await expect(page.getByText("INV-001", { exact: true }).first()).toBeVisible();
  await expect(page.getByText("INV-009", { exact: true }).first()).toBeVisible();
  await page.screenshot({ path: "../docs/screenshots/agentflight-branch-comparison.png", fullPage: true });

  await page.getByRole("button", { name: "Regression Lab" }).click();
  await expect(page.getByRole("heading", { name: "Regression Lab" })).toBeVisible();
  await expect(page.getByText("Regression gate passed")).toBeVisible();
  await expect(page.getByRole("button", { name: "API required to execute" })).toBeDisabled();
  await expect(page.getByText("INV-001", { exact: true }).first()).toBeVisible();
  await expect(page.getByText("INV-009", { exact: true }).first()).toBeVisible();

  await page.getByRole("button", { name: "SDK & API" }).click();
  await expect(page.getByText("capture_and_upload", { exact: false })).toBeVisible();
});

test("fixture timeline and inspector work at mobile width", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.route("**/api/v1/**", (route) => route.abort("failed"));
  await page.goto("/studio/?mode=fixture");
  await expect(page.getByText("Fixture browsing", { exact: true }).first()).toBeVisible();
  await page.getByRole("button", { name: "Open navigation" }).click();
  await page.getByRole("button", { name: "Runs" }).first().click();
  await expect(page.getByRole("heading", { name: "Agent runs" })).toBeVisible();
  await page.locator("button.event-row").filter({ hasText: "select_invoice" }).first().click();
  await expect(page.getByRole("heading", { name: "select_invoice" })).toBeVisible();
  const width = await page.locator("body").evaluate((element) => element.scrollWidth);
  expect(width).toBeLessThanOrEqual(390);
});

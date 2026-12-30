// Exercises provisioning recovery before payment capture through the preview UI.

import { test, expect } from "@playwright/test";

test("Pre-capture failure and retry", async ({ page }) => {
  await page.goto("/");
  const button = (name: string) => page.getByRole("button", { name, exact: true });
  await button("Find wireless account").click();
  await page.locator(".account").filter({ hasText: "AC-1004" }).click();
  await page.getByLabel("Scenario", { exact: true }).selectOption("provision");
  await button("Review quote").click();
  await page.getByRole("checkbox", { name: /Customer approves/ }).check();
  await button("Submit simulated order").click();
  await expect(button("Retry eSIM provisioning")).toBeVisible();
  await expect(page.locator(".receipt")).toHaveCount(0);
  await button("Retry eSIM provisioning").click();
  await expect(page.locator(".receipt")).toContainText("Simulated receipt");
  await expect(page.locator(".timeline b").filter({ hasText: /^payment$/i })).toHaveCount(1);
});

// Runs the authenticated browser flow against the pilot started by pilot_browser.py.

const { chromium, expect } = require("@playwright/test");
const { readFileSync } = require("node:fs");

async function run() {
  const staff = JSON.parse(readFileSync(process.env.RELAY_TEST_DIRECTORY + "/pilot/staff.json"));
  const browser = await chromium.launch({ channel: process.env.RELAY_BROWSER_CHANNEL });
  try {
    const page = await browser.newPage({
      httpCredentials: { username: "manager", password: staff.manager.password },
    });
    const button = (name) => page.getByRole("button", { name, exact: true });
    page.setDefaultTimeout(15000);
    await page.goto(process.env.RELAY_TEST_URL);
    await expect(button("Sales copilot")).toBeDisabled();
    await page.getByText("How to get a demo code").click();
    await expect(page.locator(".verification code")).toHaveText(
      "python -m relay.demo code AC-1001",
    );
    let attempts = 0;
    await page.route("**/api/verify", (route) => {
      attempts++;
      return attempts === 1 ? route.abort("failed") : route.continue();
    });
    await page.getByLabel("Demo code").fill(process.env.RELAY_TEST_CODE);
    await button("Verify account").click();
    await expect(page.getByRole("status")).toContainText("Cannot reach Relay");
    await expect(button("Verify account")).toBeEnabled();
    await expect(button("Sales copilot")).toBeDisabled();
    await page.route("**/api/store", (route) => route.abort("failed"), { times: 1 });
    await button("Verify account").click();
    await button("Retry loading account").click();
    await expect(button("Sales copilot")).toBeEnabled();
    expect(attempts).toBe(2);
    await button("Sales copilot").click();
    const gemma = page.getByLabel("Use Gemma 4");
    const live = process.env.RELAY_TEST_GEMMA === "1";
    if (live) {
      await expect(gemma).toBeChecked();
      page.setDefaultTimeout(130000);
    } else {
      await gemma.uncheck();
    }
    const question = page.getByLabel("Copilot question");
    await question.fill("what model are you using");
    await button("Ask").click();
    const latest = page.locator(".answer").first();
    await expect(latest).toContainText(live ? "gemma4:e4b-it-qat" : "Gemma 4 is off");
    await question.fill("explain");
    await button("Ask").click();
    await expect(latest).toContainText("Rules match");
    await expect(latest).not.toContainText("BILL-301");
    await question.fill("What is the policy to recover an order after a timeout?");
    await button("Ask").click();
    await expect(latest.locator(".trace")).toContainText(/ORD-202 · Keyword #\d+ · BGE #1/, {
      timeout: live ? 125000 : 10000,
    });
    if (live) {
      await expect(latest.locator(".trace")).toContainText("Gemma summary with checked source IDs");
      console.log("Gemma summary of hybrid retrieval passed");
    }
    await question.fill("what is a good deal");
    await button("Ask").click();
    await expect(latest).toContainText("save $40/mo", { timeout: live ? 125000 : 10000 });
    await expect(latest).toContainText("Unlimited Value (10 GB hotspot)");
    await expect(latest).toContainText("Google Pixel 9");
    if (live) await expect(latest.locator(".trace summary")).toContainText("LangGraph · Gemma 4");
    await button("Upgrade equipment, trade in and add a line under $150").click();
    await expect(latest.locator("strong")).toContainText("Upgrade equipment, trade in", { timeout: live ? 125000 : 10000 });
    if (live) {
      await expect(latest.locator(".trace summary")).toContainText("LangGraph · Gemma 4", {
        timeout: 125000,
      });
      console.log("Live Gemma 4 routing passed");
    }
    await latest.getByRole("button", { name: "Load proposed order" }).click();
    await expect(page.locator(".total")).toContainText("$90");
    await page.getByLabel("Scenario", { exact: true }).selectOption("provision");
    await button("Review quote").click();
    await page.getByRole("checkbox", { name: /Customer approves/ }).check();
    await button("Submit simulated order").click();
    await button("Retry eSIM provisioning").click();
    await expect(page.locator(".receipt")).toContainText("Simulated receipt", { timeout: 15000 });
    await page.getByText("Execution evidence").click();
    await expect(page.locator(".execution")).toContainText("Copilot · RUN-");
    await expect(page.locator(".execution")).toContainText("temporal · manager");
    await expect(page.locator(".timeline b").filter({ hasText: /^payment$/i })).toHaveCount(1);
    console.log("Authenticated enterprise checkout passed");
  } finally {
    await browser.close();
  }
}
run().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});

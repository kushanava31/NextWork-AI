import { expect, test, type Page } from "@playwright/test";

async function signIn(page: Page, token: string) {
  await page.goto("/login");
  await page.getByText("Operator access token", { exact: true }).click();
  await page.getByLabel("Access token").fill(token);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page).toHaveURL(/\/app\/dashboard$/);
}

test("operator can create and expire a private invitation without revealing the address", async ({ page }) => {
  const token = process.env.NEXTMOVE_TEST_BETA_OPERATOR_TOKEN;
  test.skip(!token, "Use a disposable beta operator and an isolated staging project.");
  const address = `ui-${Date.now()}@example.invalid`;
  await signIn(page, token!);
  await page.getByRole("link", { name: "Beta operations" }).click();
  await expect(page.getByRole("heading", { name: "Beta operations" })).toBeVisible();
  await page.getByLabel("Participant email").fill(address);
  const cohort = `test-${Date.now()}`;
  await page.getByLabel("Cohort slug").fill(cohort);
  await page.getByLabel("Adult eligibility confirmed").check();
  await page.getByRole("button", { name: "Create invitation" }).click();
  await expect(page.getByRole("status").filter({ hasText: "Invitation recorded" })).toBeVisible();
  await expect(page.getByText(address, { exact: true })).toHaveCount(0);
  const invitation = page.locator(".record-row").filter({ hasText: `${cohort} · invited` });
  await invitation.getByRole("button", { name: "Expire invite" }).click();
  await expect(page.getByText(`${cohort} · expired`, { exact: true })).toBeVisible();
});

test("participant can opt out and submit a private issue without gaining operator access", async ({ page }) => {
  const token = process.env.NEXTMOVE_TEST_BETA_PARTICIPANT_TOKEN;
  test.skip(!token, "Use a disposable participant and an isolated staging project.");
  await signIn(page, token!);
  await page.goto("/app/settings/privacy");
  const analytics = page.getByLabel("Share activity for beta research");
  await expect(analytics).not.toBeChecked();
  await analytics.click();
  await expect(analytics).toBeChecked();
  await analytics.click();
  await expect(analytics).not.toBeChecked();
  await page.getByRole("combobox", { name: "Category", exact: true }).selectOption("bug");
  await page.getByLabel("Details (optional)").fill("Synthetic browser report.");
  await page.getByRole("button", { name: "Submit report" }).click();
  await expect(page.getByRole("status").filter({ hasText: "Report received" })).toBeVisible();
  await page.goto("/app/beta-admin");
  await expect(page.getByRole("alert").filter({ hasText: "Beta administration requires an operator account." })).toBeVisible();
});

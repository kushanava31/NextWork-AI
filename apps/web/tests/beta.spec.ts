import { expect, test } from "@playwright/test";
import { readFile } from "node:fs/promises";

test("beta account can save feedback, export and confirm deletion", async ({ page }) => {
  const token = process.env.NEXTMOVE_TEST_BETA_TOKEN;
  test.skip(!token, "Supply a dedicated disposable account. This test deletes the account.");
  await page.goto("/login");
  await page.getByText("Operator access token", { exact: true }).click();
  await page.getByLabel("Access token").fill(token!);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page).toHaveURL(/\/app\/dashboard$/);

  await page.goto("/app/settings/privacy");
  await page.getByLabel("Minutes saved").fill("20");
  await page.getByLabel("Opportunity relevance").selectOption("4");
  await page.getByRole("button", { name: "Save feedback" }).click();
  await expect(page.getByRole("status").filter({ hasText: "Feedback saved." })).toBeVisible();
  const pending = page.waitForEvent("download");
  await page.getByRole("link", { name: "Export account data" }).click();
  const download = await pending;
  const content = await readFile((await download.path())!, "utf8");
  expect(content).toContain('"record": "beta_feedback"');
  expect(content.trim().split("\n").at(-1)).toBe('{"complete":true}');
  expect(content).not.toContain(token);

  const deletion = page.getByRole("button", { name: "Delete my account", exact: true });
  await expect(deletion).toBeDisabled();
  await page.getByLabel("Type DELETE MY ACCOUNT to confirm").fill("DELETE MY ACCOUNT");
  await deletion.click();
  await expect(page).toHaveURL(/\/login$/);
  await page.getByText("Operator access token", { exact: true }).click();
  await page.getByLabel("Access token").fill(token!);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page.getByRole("alert")).toBeVisible();
});

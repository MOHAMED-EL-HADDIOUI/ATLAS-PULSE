import { test, expect } from "@playwright/test";

test.describe("ATLAS PULSE mobile", () => {
  test.beforeEach(async ({ page }) => {
    await page.goto("/");
    await expect(page.getByTestId("app-shell")).toBeVisible();
    await page.waitForFunction(
      () =>
        document.querySelectorAll('.mobile-sheet [data-testid="story-card"]').length >= 1 &&
        !document.querySelector('[data-testid="search-popover"]'),
      null,
      { timeout: 60_000 },
    );
    await expect(page.getByTestId("boot-screen")).toHaveCount(0);
  });

  test("shows a full-screen map, top search and bottom-sheet news feed", async ({ page }) => {
    await expect(page.getByTestId("search-input")).toBeVisible();
    await expect(page.getByTestId("mobile-sheet")).toBeVisible();
    await expect(page.getByTestId("mobile-sheet")).toHaveAttribute("data-sheet", "half");
    await expect(page.locator(".panel-left")).toHaveClass(/closed/);
    const cards = page.locator('.mobile-sheet [data-testid="story-card"]');
    expect(await cards.count()).toBeGreaterThanOrEqual(5);
    await expect(page.getByTestId("demo-ribbon")).toBeVisible();
  });

  test("opens an article detail in the expanded sheet and returns to the feed", async ({ page }) => {
    await page.locator('.mobile-sheet [data-testid="story-card"]').first().click();
    const sheet = page.getByTestId("mobile-sheet");
    await expect(sheet.locator('[data-testid="story-detail"]')).toBeVisible();
    await expect(sheet).toHaveAttribute("data-sheet", "full");
    await expect(sheet.locator('[data-testid="detail-title"]')).not.toBeEmpty();
    await expect(sheet.locator('[data-testid="read-original"]')).toHaveAttribute("href", /^https?:\/\//);

    // Back button returns to the feed in the half sheet.
    await sheet.locator('.detail-head button[aria-label="Back"]').click();
    await expect(sheet.locator('[data-testid="story-detail"]')).toHaveCount(0);
    await expect(page.getByTestId("mobile-sheet")).toHaveAttribute("data-sheet", "half");
  });

  test("filters drawer opens from the top bar and closes after choosing a country", async ({ page }) => {
    await page.locator('.topbar button[aria-label="Signal filters"]').click();
    await expect(page.locator(".panel-left")).not.toHaveClass(/closed/);
    await expect(page.getByTestId("drawer-scrim")).toBeVisible();

    // Choose Morocco from the quick-access chips.
    await page.locator('.panel-left .quick-country-chip[aria-label="Morocco"]').click();
    await expect(page.locator(".panel-left")).toHaveClass(/closed/);
    await expect(page.locator('.mobile-sheet [data-testid="story-card"]').first()).toBeVisible({ timeout: 30_000 });
    await expect(page.locator(".mobile-sheet")).toContainText("Morocco");
  });
});

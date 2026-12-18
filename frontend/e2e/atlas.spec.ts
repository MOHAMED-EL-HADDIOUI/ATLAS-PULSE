import { test, expect } from "@playwright/test";

declare global {
  interface Window {
    __atlasMap?: {
      getCenter(): { lng: number; lat: number };
      getZoom(): number;
    };
  }
}

async function waitForResults(page: import("@playwright/test").Page, minCards = 1) {
  await page.waitForFunction(
    (min) =>
      document.querySelectorAll('.panel-right [data-testid="story-card"]').length >= min &&
      !document.querySelector('[data-testid="search-popover"]'),
    minCards,
    { timeout: 60_000 },
  );
}

async function mapState(page: import("@playwright/test").Page) {
  return page.evaluate(() => {
    const m = window.__atlasMap;
    if (!m) return null;
    const c = m.getCenter();
    return { lng: c.lng, lat: c.lat, zoom: m.getZoom() };
  });
}

async function search(page: import("@playwright/test").Page, query: string) {
  const input = page.getByTestId("search-input");
  await input.fill(query);
  await input.press("Enter");
}

test.describe("ATLAS PULSE desktop", () => {
  let pageErrors: string[] = [];

  test.beforeEach(async ({ page }) => {
    pageErrors = [];
    page.on("pageerror", (err) => pageErrors.push(String(err)));
    await page.goto("/");
    await expect(page.getByTestId("app-shell")).toBeVisible();
    await waitForResults(page, 1);
    await expect(page.getByTestId("boot-screen")).toHaveCount(0);
  });

  test.afterEach(async () => {
    expect(pageErrors, `uncaught page errors: ${pageErrors.join(" | ")}`).toEqual([]);
  });

  test("boots to an interactive 3D Earth with clearly marked demo coverage", async ({ page }) => {
    // Globe canvas (or graceful WebGL fallback) is present and the demo ribbon is shown.
    await expect(page.getByTestId("globe-canvas").or(page.getByTestId("globe-fallback"))).toBeVisible();
    await expect(page.getByTestId("demo-ribbon")).toBeVisible();
    await expect(page.getByTestId("demo-ribbon")).toContainText(/DEMO/i);

    // Feed, brief and timeline are populated from demo records only.
    const cards = page.locator('.panel-right [data-testid="story-card"]');
    expect(await cards.count()).toBeGreaterThanOrEqual(10);
    await expect(page.locator(".panel-right .panel-eyebrow").first()).toHaveText("Global signal brief");
    await expect(page.getByTestId("timeline")).toBeVisible();
    await expect(page.getByText("DEMO Sample Newswire").first()).toBeVisible();

    // The Earth is rendered through MapLibre's globe projection with a fitted camera.
    await expect
      .poll(async () => {
        const s = await mapState(page);
        return s ? s.zoom : 0;
      })
      .toBeGreaterThan(1.2);
    const state = await mapState(page);
    expect(state).not.toBeNull();
    expect(Math.abs(state!.lng)).toBeLessThan(90);

    // Every rendered story links back to its original publisher URL.
    await page.locator('.panel-right [data-testid="story-card"]').first().click();
    await expect(page.locator('.panel-right [data-testid="read-original"]')).toHaveAttribute("href", /^https?:\/\//);
  });

  test("answers a natural-language Morocco query with fly-to, dashboard and story detail", async ({ page }) => {
    // Pause rotation so the camera assertions are deterministic.
    await search(page, "Give me the top news today in Morocco.");

    // The country dashboard appears once results are ranked.
    await expect(page.locator(".country-title")).toHaveText("Morocco", { timeout: 30_000 });
    await waitForResults(page, 2);
    await expect(page.locator(".panel-right .panel-eyebrow").first()).toHaveText("Country brief");
    await expect(page.locator(".country-title")).toBeVisible();

    // Camera flew to Morocco.
    await expect
      .poll(async () => {
        const s = await mapState(page);
        return Boolean(s && s.zoom > 3.4 && s.lng > -22 && s.lng < 5 && s.lat > 24 && s.lat < 39);
      }, { timeout: 15_000 })
      .toBe(true);

    // Stories are spread across several Moroccan locations (never all pinned to the capital).
    const locations = await page.locator('.panel-right [data-testid="story-card"] .story-loc').allTextContents();
    const uniqueLocations = new Set(locations.map((s) => s.trim()));
    expect(uniqueLocations.size).toBeGreaterThanOrEqual(2);
    expect(uniqueLocations.has("Casablanca")).toBeTruthy();

    // Open a story and inspect the three detail tabs.
    await page.locator('.panel-right [data-testid="story-card"]').first().click();
    const detail = page.getByTestId("story-detail");
    await expect(detail).toBeVisible();
    await expect(page.locator('.panel-right [data-testid="detail-title"]')).not.toBeEmpty();
    await expect(page.locator('.panel-right [data-testid="read-original"]')).toHaveAttribute("href", /^https?:\/\//);
    await expect(page.locator('.panel-right [data-testid="detail-summary"]')).toBeVisible();
    await expect(page.locator('.panel-right [data-testid="location-card"]')).toBeVisible();
    await expect(page.locator('.panel-right [data-testid="location-card"]')).toContainText(/confidence/i);

    await page.locator('.panel-right [data-testid="detail-tab-ranking"]').click();
    await expect(page.locator(".rank-number")).toBeVisible();
    await expect(page.locator(".rank-formula")).toContainText("importance = 100");
    await expect(page.locator(".rank-row")).toHaveCount(5);

    await page.locator('.panel-right [data-testid="detail-tab-evidence"]').click();
    await expect(page.locator(".source-item").first()).toBeVisible();
    await expect(page.locator(".panel-right")).toContainText("Attribution & method");

    // Escape closes the detail and returns to the country view.
    await page.keyboard.press("Escape");
    await expect(page.locator('.panel-right [data-testid="story-detail"]')).toHaveCount(0);
    await expect(page.locator(".country-title")).toHaveText("Morocco");

    // Filter by a city through the location chip.
    await page.locator(".loc-chip", { hasText: "Casablanca" }).first().click();
    await expect(page.locator(".location-banner").first()).toContainText("Casablanca");
    await expect
      .poll(async () => {
        const s = await mapState(page);
        return Boolean(s && s.zoom > 5.5 && s.lng < -5 && s.lng > -10);
      }, { timeout: 15_000 })
      .toBe(true);
    const casLocations = await page.locator('.panel-right [data-testid="story-card"] .story-loc').allTextContents();
    expect(casLocations.length).toBeGreaterThanOrEqual(1);
    expect(casLocations.every((l) => l.trim() === "Casablanca")).toBeTruthy();

    // Return to the country view.
    await page.locator(".location-banner button").first().click();
    await expect(page.locator(".country-title")).toHaveText("Morocco");
  });

  test("works for another country and topic (France, politics) — generic architecture", async ({ page }) => {
    await search(page, "Show me the latest political news in France.");
    await expect(page.locator(".country-title")).toHaveText("France", { timeout: 30_000 });
    await waitForResults(page, 1);
    await expect
      .poll(async () => {
        const s = await mapState(page);
        return Boolean(s && s.zoom > 3.4 && s.lng > -8 && s.lng < 12 && s.lat > 40 && s.lat < 53);
      }, { timeout: 15_000 })
      .toBe(true);

    const cards = page.locator('.panel-right [data-testid="story-card"]');
    expect(await cards.count()).toBeGreaterThanOrEqual(1);
    const cardText = await page.locator('.panel-right [data-testid="feed-list"]').innerText();
    expect(cardText).not.toContain("Casablanca");
  });

  test("switches the interface to Arabic with RTL layout and Arabic map labels", async ({ page }) => {
    await page.locator('.topbar button[aria-label="Interface language"]').click();
    await expect(page.getByTestId("modal-language")).toBeVisible();
    await page.getByTestId("lang-ar").click();
    await expect(page.locator("html")).toHaveAttribute("dir", "rtl");
    await expect(page.locator("html")).toHaveAttribute("lang", "ar");
    await expect(page.getByTestId("modal-language")).toHaveCount(0);

    // Arabic UI copy is rendered in the panels and the document switches direction.
    await expect(page.locator(".panel-left")).toContainText("المسارح");
    await expect(page.getByTestId("search-input")).toHaveAttribute("placeholder", /المغرب|أخبار/);
    const dir = await page.evaluate(() => document.documentElement.dir);
    expect(dir).toBe("rtl");
    // Map country labels switch to Arabic names once the style update is applied.
    await expect
      .poll(
        async () =>
          page.evaluate(() =>
            JSON.stringify((window.__atlasMap as unknown as { getLayoutProperty?: (l: string, p: string) => unknown } | undefined)?.getLayoutProperty?.("country-labels", "text-field") ?? ""),
          ),
        { timeout: 10_000 },
      )
      .toContain("name_ar");

    // Persisted for the next visit.
    await page.reload();
    await waitForResults(page, 1);
    await expect(page.locator("html")).toHaveAttribute("dir", "rtl");
  });

  test("opens provider status and methodology dialogs", async ({ page }) => {
    await page.locator('.topbar button[aria-label="Providers"]').click();
    const providers = page.getByTestId("modal-providers");
    await expect(providers).toBeVisible();
    await expect(providers).toContainText("GDELT DOC 2.0");
    await expect(providers).toContainText("Publisher RSS / Atom feeds");
    await expect(providers).toContainText("AI synthesis");
    await expect(providers).toContainText("Geocoder");
    await expect(providers).toContainText(/demo mode/i);
    await page.keyboard.press("Escape");
    await expect(providers).toHaveCount(0);

    await page.locator('.topbar button[aria-label="Methodology"]').click();
    const methodology = page.getByTestId("modal-methodology");
    await expect(methodology).toBeVisible();
    await expect(methodology).toContainText("How ATLAS PULSE works");
    await expect(methodology).toContainText("32%");
    await page.keyboard.press("Escape");
    await expect(methodology).toHaveCount(0);
  });

  test("panels collapse to focus the map and restore", async ({ page }) => {
    await page.getByTestId("focus-map").click();
    await expect(page.locator(".panel-left")).toHaveClass(/closed/);
    await expect(page.locator(".panel-right")).toHaveClass(/closed/);
    await expect(page.locator(".restore-panels")).toBeVisible();
    await page.locator(".restore-panels").click();
    await expect(page.locator(".panel-left")).not.toHaveClass(/closed/);
    await expect(page.locator(".panel-right")).not.toHaveClass(/closed/);
  });
});

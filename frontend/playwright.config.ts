import { defineConfig, devices } from "@playwright/test";

/**
 * ATLAS PULSE end-to-end tests.
 *
 * Expected services (run in DEMO_MODE for deterministic data):
 *   backend:  DEMO_MODE=true uvicorn app.main:app --port 8000
 *   frontend: npm run dev   (or npm run build && npm run start) on port 3000
 *
 * Set E2E_CHANNEL=msedge/chrome to force a branded browser; on Windows "chrome" is
 * used by default for hardware WebGL, elsewhere Playwright's bundled Chromium is used.
 */
const channel = process.env.E2E_CHANNEL ?? (process.platform === "win32" ? "chrome" : undefined);

export default defineConfig({
  testDir: "./e2e",
  timeout: 90_000,
  expect: { timeout: 25_000 },
  fullyParallel: false,
  workers: 1,
  retries: process.env.CI ? 1 : 0,
  reporter: [["list"]],
  use: {
    baseURL: process.env.E2E_BASE_URL || "http://localhost:3000",
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
    video: "off",
    channel,
    launchOptions: {
      args: ["--enable-gpu", "--ignore-gpu-blocklist", "--enable-webgl", "--use-angle=d3d11"],
    },
  },
  projects: [
    {
      name: "desktop",
      testIgnore: /mobile\.spec\.ts/,
      use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 }, channel },
    },
    {
      name: "mobile",
      testMatch: /mobile\.spec\.ts/,
      use: { ...devices["Pixel 7"], viewport: { width: 390, height: 844 }, channel },
    },
  ],
});

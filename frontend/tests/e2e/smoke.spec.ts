import { expect, test } from "@playwright/test";

test("status page shows live backend readiness through Nginx", async ({ page }) => {
  await page.goto("/status");
  await expect(page.getByRole("heading", { name: "System status" })).toBeVisible();
  // Live data from /api/v1/health/ready (either state is real data; the API-level suite asserts "ok").
  await expect(page.getByRole("heading", { name: /All systems operational|Some systems are degraded/ })).toBeVisible({
    timeout: 15_000,
  });
  for (const check of ["Database (PostgreSQL)", "Cache & queue (Redis)", "File storage (S3)", "Background worker"]) {
    await expect(page.getByText(check)).toBeVisible();
  }
});

test("API readiness is healthy through Nginx", async ({ request }) => {
  const response = await request.get("/api/v1/health/ready");
  expect(response.status()).toBe(200);
  expect((await response.json()).status).toBe("ok");
});

test("console shell navigates between sections", async ({ page, isMobile }) => {
  test.skip(isMobile, "sidebar navigation is desktop; mobile uses the off-canvas menu");
  await page.goto("/gym");
  await expect(page.getByRole("heading", { name: "Dashboard" })).toBeVisible();
  await page.getByRole("link", { name: "Members" }).click();
  await expect(page).toHaveURL(/\/gym\/members$/);
  await expect(page.getByText("Phase 6", { exact: true })).toBeVisible();
});

test("member app has bottom navigation", async ({ page }) => {
  await page.goto("/m");
  const nav = page.getByRole("navigation", { name: "Member navigation" });
  for (const label of ["Home", "Train", "Progress", "Community", "Profile"]) {
    await expect(nav.getByRole("link", { name: label })).toBeVisible();
  }
});

test("unknown routes return the not-found page", async ({ page }) => {
  const response = await page.goto("/gym/does-not-exist");
  expect(response?.status()).toBe(404);
  await expect(page.getByText("Page not found")).toBeVisible();
});

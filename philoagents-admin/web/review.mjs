// Local synthetic preview only. Never point the screenshot suite at a live instance.
import { chromium } from "playwright-core";
import assert from "node:assert/strict";
import { mkdir } from "node:fs/promises";
const dir = "../screenshots/";
await mkdir(dir, { recursive: true });
const browser = await chromium.launch({
  channel: process.env.CHROME_CHANNEL || "chrome",
  headless: true,
});
try {
  const page = await browser.newPage({ locale: "zh-CN" });
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("console", (m) => {
    if (m.type() === "error") errors.push(m.text().slice(0, 160));
  });
  page.on("response", (r) => {
    if (r.status() >= 400)
      errors.push(r.status() + " " + r.url().split("?")[0]);
  });
  await page.goto("http://127.0.0.1:8765/admin/");
  await page.getByText("本地模拟数据").waitFor({ timeout: 6000 });
  await page.waitForSelector("article", { timeout: 5000 }).catch(() => {
    throw Error(errors.join(" "));
  });
  for (const width of [1366, 1920, 844, 1440, 390]) {
    await page.setViewportSize({
      width,
      height: { 1366: 768, 1920: 1080, 1440: 900, 390: 844, 844: 390 }[width],
    });
    for (const key of [
      "overview",
      "behavior",
      "cast",
      "retention",
      "performance",
      "budget",
    ]) {
      if (width <= 1100) await page.click("#menu");
      await page.click('nav a[href="#' + key + '"]');
      await page.waitForFunction(
        () =>
          document.querySelector("h1").textContent ===
          document.querySelector("nav .selected").textContent,
      );
      await page.waitForTimeout(180);
      const overflow = await page.evaluate(
        () => document.documentElement.scrollWidth - innerWidth,
      );
      assert.ok(overflow <= 1, key + " overflow " + overflow);
      assert.equal((await page.locator("canvas").count()) > 0, true, key);
      assert.doesNotMatch(
        await page.innerText("#content"),
        /undefined|NaN|\bnull\b/,
      );
      if ([1440, 390].includes(width) || key === "overview")
        await page.screenshot({
          path: dir + width + "-" + key + ".png",
          fullPage: true,
        });
    }
    console.log(width, "all views passed");
  }
  await page.click("#menu");
  await page.click('nav a[href="#cast"]');
  await page.click('[data-sort="ten_turn_pct"]');
  await page.locator(".role").nth(4).click();
  await page.waitForSelector("a.chosen");
  for (const n of ["1", "0", "14", "30", "7"]) {
    await page.selectOption("#days", n);
    await page.waitForSelector("#content article");
  }
  await page.selectOption("#days", "-1");
  await page.click("#dates button");
  await page.waitForSelector("article");
  await page.click("#person");
  await page.check("#auto");
  await page.click("#logout");
  await page.getByText("重新登录").waitFor();
  assert.equal(errors.length, 0, JSON.stringify(errors));
  console.log("sort / selection / filters / logout passed");
} finally {
  await browser.close();
}

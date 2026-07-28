import { chromium } from "playwright";
import fs from "node:fs/promises";
import path from "node:path";

const outDir = "/Users/beibeibei/Documents/商策ai/screenshots";
await fs.mkdir(outDir, { recursive: true });

const browser = await chromium.launch({ headless: true });
const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
const consoleMessages = [];
page.on("console", (msg) => {
  if (["error", "warning"].includes(msg.type())) {
    consoleMessages.push(`${msg.type()}: ${msg.text()}`);
  }
});
page.on("pageerror", (err) => consoleMessages.push(`pageerror: ${err.message}`));

await page.goto("http://localhost:3000", { waitUntil: "networkidle" });
const title = await page.title();
await page.screenshot({ path: path.join(outDir, "01-home.png"), fullPage: false });

await page.getByRole("button", { name: "进入演示店铺" }).click();
await page.getByText("净销售收入").first().waitFor({ timeout: 30000 });
await page.waitForLoadState("networkidle");
await page.screenshot({ path: path.join(outDir, "02-dashboard.png"), fullPage: false });

await page.getByRole("button", { name: "策略机会池" }).click();
await page.getByText("策略对比").waitFor({ timeout: 15000 });
await page.screenshot({ path: path.join(outDir, "03-strategies.png"), fullPage: false });

await page.getByRole("button", { name: "实验中心" }).click();
await page.getByText("实验中心").last().waitFor({ timeout: 15000 });
await page.screenshot({ path: path.join(outDir, "04-experiments.png"), fullPage: false });

await page.getByRole("button", { name: "报告导出" }).click();
await page.getByText("打开HTML报告").waitFor({ timeout: 15000 });
await page.screenshot({ path: path.join(outDir, "05-report.png"), fullPage: false });

const mobile = await browser.newPage({ viewport: { width: 390, height: 844 }, isMobile: true });
const mobileMessages = [];
mobile.on("console", (msg) => {
  if (["error", "warning"].includes(msg.type())) {
    mobileMessages.push(`${msg.type()}: ${msg.text()}`);
  }
});
await mobile.goto("http://localhost:3000", { waitUntil: "networkidle" });
await mobile.screenshot({ path: path.join(outDir, "06-mobile-home.png"), fullPage: false });

await browser.close();

console.log(JSON.stringify({
  title,
  consoleMessages,
  mobileMessages,
  screenshots: [
    "screenshots/01-home.png",
    "screenshots/02-dashboard.png",
    "screenshots/03-strategies.png",
    "screenshots/04-experiments.png",
    "screenshots/05-report.png",
    "screenshots/06-mobile-home.png"
  ]
}, null, 2));

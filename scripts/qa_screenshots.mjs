import { chromium } from "playwright";
import fs from "node:fs/promises";
import path from "node:path";

const outDir = path.resolve(process.cwd(), "screenshots");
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

await page.getByRole("button", { name: "一键体验演示店铺" }).first().click();
await page.getByText("净销售收入").first().waitFor({ timeout: 30000 });
await page.waitForLoadState("networkidle");
await page.screenshot({ path: path.join(outDir, "02-dashboard.png"), fullPage: false });

await page.getByRole("button", { name: "查看风险SKU" }).click();
await page.getByText("点击SKU查看详情").waitFor({ timeout: 15000 });
await page.locator("tbody tr").first().click();
await page.getByRole("heading", { name: /详情/ }).waitFor({ timeout: 15000 });
await page.getByRole("button", { name: "查看诊断" }).click();
await page.getByRole("heading", { name: "AI诊断中心" }).waitFor({ timeout: 15000 });
await page.getByRole("button", { name: "查看策略" }).first().click();

await page.getByText("策略对比").waitFor({ timeout: 15000 });
await page.getByRole("button", { name: "对比" }).first().click();
await page.getByRole("button", { name: "对比" }).nth(1).click();
await page.getByText("限价适配").waitFor({ timeout: 15000 });
await page.screenshot({ path: path.join(outDir, "03-strategies.png"), fullPage: false });

const sessionId = await page.evaluate(() => window.localStorage.getItem("merchlab_demo_session_id"));
const headers = { "X-Demo-Session-ID": sessionId, "X-Tenant-ID": sessionId };
const shops = await (await fetch("http://127.0.0.1:8000/api/shops", { headers })).json();
const shopId = shops[0].id;
const skus = await (await fetch(`http://127.0.0.1:8000/api/shops/${shopId}/skus`, { headers })).json();

await page.locator("article", { hasText: "可执行" }).getByRole("link", { name: "创建实验" }).first().click();
const targetInput = page.locator('input[name="target_sku"]');
await targetInput.waitFor({ timeout: 15000 });
const targetSku = await targetInput.inputValue();
if (!targetSku) throw new Error("Strategy experiment form did not auto-fill target SKU");
await page.locator('input[name="start_date"]').fill("2026-07-01");
await page.locator('input[name="end_date"]').fill("2026-07-14");
await page.getByRole("button", { name: "创建实验" }).click();
await page.getByText("手工录入实验结果与复盘").waitFor({ timeout: 15000 });

await page.getByRole("button", { name: "策略机会池" }).click();
await page.locator("article", { hasText: "可执行" }).getByRole("link", { name: "创建实验" }).first().click();
await page.locator('select[name="method"]').selectOption("control_sku");
const controlSku = skus.find((sku) => sku.sku_code !== targetSku)?.sku_code;
if (!controlSku) throw new Error("No control SKU available for QA");
await page.locator('input[name="control_sku"]').fill(controlSku);
await page.locator('input[name="start_date"]').fill("2026-07-15");
await page.locator('input[name="end_date"]').fill("2026-07-28");
await page.getByRole("button", { name: "创建实验" }).click();
await page.getByRole("columnheader", { name: "对照SKU" }).waitFor({ timeout: 15000 });

await page.getByRole("button", { name: "实验中心" }).click();
await page.getByText("实验中心").last().waitFor({ timeout: 15000 });
await page.getByRole("button", { name: "查看实验复盘" }).click();
await page.getByText("下一轮建议").waitFor({ timeout: 15000 });
await page.screenshot({ path: path.join(outDir, "09-public-demo-tasks.png"), fullPage: false });
const experimentCsv = path.resolve(process.cwd(), "sample_data/sku_operations.csv");
await page.locator('select[name="phase"]').selectOption("baseline");
await page.locator('select[name="group"]').selectOption("target");
await page.locator('input[name="file"]').setInputFiles(experimentCsv);
await page.getByRole("button", { name: "上传实验数据" }).click();
await page.getByText("已上传").waitFor({ timeout: 15000 });
await page.locator('select[name="phase"]').selectOption("treatment");
await page.locator('select[name="group"]').selectOption("target");
await page.locator('input[name="file"]').setInputFiles(experimentCsv);
await page.getByRole("button", { name: "上传实验数据" }).click();
await page.getByText("已上传").waitFor({ timeout: 15000 });
await page.getByRole("button", { name: "启动实验分析" }).click();
await page.waitForTimeout(1000);
await page.getByPlaceholder("实验前核心指标").fill("1000");
await page.getByPlaceholder("实验后核心指标").fill("1200");
await page.getByPlaceholder("实验前护栏指标").fill("0.05");
await page.getByPlaceholder("实验后护栏指标").fill("0.05");
await page.getByPlaceholder("实验前订单量").fill("50");
await page.getByPlaceholder("实验后订单量").fill("70");
await page.getByPlaceholder("实验前贡献利润").fill("1000");
await page.getByPlaceholder("实验后贡献利润").fill("1300");
await page.getByRole("button", { name: "保存并生成复盘" }).click();
await page.getByText("建议：expand").waitFor({ timeout: 15000 });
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
    "screenshots/09-public-demo-tasks.png",
    "screenshots/04-experiments.png",
    "screenshots/05-report.png",
    "screenshots/06-mobile-home.png"
  ]
}, null, 2));

import { expect, test } from "@playwright/test";

test("dashboard_round_trip", async ({ page }) => {
  const inquiries: string[] = [];
  page.on("request", request => {
    if (request.url().endsWith("/api/chat/stream") && request.method() === "POST") {
      const body = request.postDataJSON();
      if (body.mode === "agent") inquiries.push(body.question);
    }
  });
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "哪些热销商品有缺货风险？" })).toBeVisible();
  await page.screenshot({ path: test.info().outputPath("home.png") });
  await page.getByRole("button", { name: "经营概览" }).click();
  const channel = page.getByRole("button", { name: /抖音小店/ });
  await channel.click();
  await page.getByRole("checkbox", { name: /仅看低库存/ }).check();
  await page.getByRole("button", { name: "调查热销库存" }).click();
  await expect(page.getByLabel("工具执行记录")).toContainText("✓ 补货");
  await expect(page.getByLabel("调查结论")).toContainText("抖音小店热销榜");
  expect(inquiries).toHaveLength(1);
  expect(inquiries[0]).toContain("抖音小店");
  await page.getByRole("button", { name: "返回经营概览" }).click();
  await expect(channel).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByRole("checkbox", { name: /仅看低库存/ })).toBeChecked();
  await page.getByRole("button", { name: "智能工作台" }).click();
  await page.getByLabel("切换模拟店铺").selectOption("store_002");
  await expect(page.getByLabel("工具执行记录")).toHaveCount(0);
  await expect(page.getByRole("button", { name: /送审|提交审批|保存草稿/ })).toHaveCount(0);
  expect(inquiries).toHaveLength(1);
});

test("mobile_investigation", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await page.getByLabel("调查渠道").selectOption("天猫旗舰");
  await page.getByRole("button", { name: "开始调查" }).click();
  const result = page.getByLabel("调查结论");
  await expect(result).toContainText("天猫旗舰热销榜");
  await expect(result).toContainText("未创建单据");
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await page.screenshot({ path: test.info().outputPath("mobile.png") });
  await result.getByText("逐款查看销售额和库存").click();
  await expect(result.getByRole("table")).toBeVisible();
  await page.getByLabel("切换模拟店铺").selectOption("store_003");
  await expect(result).toHaveCount(0);
});

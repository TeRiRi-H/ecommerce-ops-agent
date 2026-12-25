import { expect, test } from "@playwright/test";

test("CRM、营销 A/B、React Flow 画布与开发者中心渲染及切店隔离", async ({ page }) => {
  test.skip(!!process.env.XINGFAN_DELIVERY);
  await page.goto("/?view=crm");
  await expect(page.getByRole("heading", { name: /CRM 客户与模拟交易/ })).toBeVisible();
  await expect(page.getByText("林知遥")).toBeVisible();
  await page.getByLabel("切换模拟店铺").selectOption("store_002");
  await expect(page.getByText("林知遥")).toHaveCount(0);
  await expect(page.getByText("陈念初")).toBeVisible();

  await page.getByRole("button", { name: "营销收件箱" }).click();
  await expect(page.getByRole("heading", { name: /主动任务收件箱与营销闭环/ })).toBeVisible();

  await page.getByRole("button", { name: "工作流画布" }).click();
  await expect(page.getByRole("heading", { name: /可视化工作流画布/ })).toBeVisible();
  await expect(page.locator(".react-flow")).toBeVisible();

  await page.getByRole("button", { name: "开发者中心" }).click();
  await expect(page.getByRole("heading", { name: /开发者中心与隔离故障实验室/ })).toBeVisible();
  await page.getByRole("button", { name: "测试任意地址拦截" }).click();
  await expect(page.getByText(/已拦截/)).toBeVisible();
});

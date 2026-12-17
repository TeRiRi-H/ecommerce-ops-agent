import {test,expect} from "@playwright/test";

test("访客只能回放本店制度复查，切店重置",async({page})=>{
  test.skip(!!process.env.XINGFAN_DELIVERY);
  await page.goto("/?view=knowledge");
  await expect(page.getByRole("heading",{name:"制度与记忆"})).toBeVisible();
  await expect(page.locator(".kb")).toContainText("每箱 24 件");
  await page.getByRole("button",{name:"查看主管确认结果"}).click();
  await expect(page.locator(".kb strong")).toContainText("冲突");
  await page.getByRole("button",{name:"推进到过期日"}).click();
  await expect(page.locator(".kb")).toContainText("引用已失效");
  await page.getByRole("button",{name:"重置演示"}).click();
  await page.getByLabel("切换模拟店铺").selectOption("store_002");
  await expect(page.locator(".kb")).toContainText("每箱 18 件");
  await expect(page.locator(".kb")).not.toContainText("P103");
  await expect(page.locator('input[type=file]')).toHaveCount(0);
  await page.setViewportSize({width:390,height:844});
  expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
});

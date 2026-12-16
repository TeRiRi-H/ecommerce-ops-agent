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


test("公开任务对照与切店", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button",{name:"任务中心"}).click();
  const runs = page.getByLabel("父子运行记录");
  await expect(runs.getByRole("listitem")).toHaveCount(4);
  await expect(runs).toContainText("库存管理");
  await expect(page.getByLabel("任务详情").getByText("已完成", {exact:true})).toHaveCount(5);
  await expect(page.getByText(/查看 .* 款商品的库存依据/)).toBeVisible();
  await expect(page.getByRole("button",{name:/Agent 管理|发起调查|取消任务/})).toHaveCount(0);
  await page.screenshot({path:test.info().outputPath("team.png"),fullPage:true});
  await page.getByRole("button",{name:/抖音成交概览/}).click();
  await expect(runs.getByRole("listitem")).toHaveCount(1);
  await page.setViewportSize({width:390,height:844});
  await page.getByLabel("切换模拟店铺").selectOption("store_002");
  await expect(runs.getByRole("listitem")).toHaveCount(4);
  await expect(page.getByLabel("任务详情")).toContainText("抖音小店");
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
});


test("Full 详情直链按角色裁剪，刷新和切店不重复创建", async ({ page }) => {
  let role = "operator";
  const writes: string[] = [];
  const stores = ["store_001","store_002"].map(store_id => ({store_id,store_name:store_id}));
  await page.route("**/api/**", async route => {
    const req = route.request();
    const path = new URL(req.url()).pathname;
    if (req.method() === "POST") writes.push(path);
    const respond = (json: object) => route.fulfill({json});
    if (path.endsWith("/stores")) return respond({stores,default_store_id:"store_001",user:{name:"tester",mode:"full",role}});
    if (path.endsWith("/health")) return respond({});
    if (path.includes("/agent-settings/")) return respond({version:1,config:{default:"deepseek",roles:{}},options:[],skills:[]});
    if (path.endsWith("/tasks")) return respond({tasks:[],cursor:null});
    if (path.endsWith("/tasks/known")) return respond({task_id:"known",goal:"一店调查",store_id:"store_001",
      state:"waiting_input",context:{pending:"period",channel:"全店"},engine:"rules",result:{},runs:[],
      usage:{},limits:{children:3,models:20,tools:30},actions:["operator","admin"].includes(role)?["cancel","inputs"]:[]});
    return route.continue();
  });
  for (role of ["operator","reviewer","maintainer","admin"]) {
    await page.goto("/?view=tasks&store=store_001&task=known");
    await page.reload();
    await expect(page.getByText("一店调查")).toBeVisible();
    await expect(page.getByRole("button",{name:"取消任务"})).toHaveCount(["operator","admin"].includes(role)?1:0);
    await expect(page.getByRole("button",{name:"Agent 管理"})).toHaveCount(["admin","maintainer"].includes(role)?1:0);
    await page.getByLabel("切换模拟店铺").selectOption("store_002");
    await expect(page.getByText("一店调查")).toHaveCount(0);
    await page.goto("/?view=agents");
    await page.reload();
    await expect(page.getByRole("button",{name:"任务中心"})).toBeVisible();
    await expect(page.getByRole("heading",{name:"Agent 管理"})).toHaveCount(["admin","maintainer"].includes(role)?1:0);
  }
  expect(writes).toEqual([]);
});

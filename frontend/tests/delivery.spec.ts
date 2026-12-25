import { expect, test } from "@playwright/test";

test("公开补货只读核验",async({page})=>{
  test.skip(!!process.env.XINGFAN_DELIVERY);
  await page.goto("/");
  await page.getByRole("button",{name:"补货计划"}).click();
  await expect(page.getByText(/ERP 模拟沙箱/)).toBeVisible();
  const line=page.locator(".supply-grid article").filter({hasText:"P103"});
  await expect(line).toContainText("有效在途 8");
  await expect(line).toContainText("12 件 / 箱");
  await page.getByRole("button",{name:"采用整箱建议"}).click();
  await expect(page.getByRole("button",{name:/保存草稿|人工送审|主管批准/})).toHaveCount(0);
  await page.setViewportSize({width:390,height:844});
  await expect(line).toBeVisible();
  expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
});

test("公开四场景只读隔离、重置与拦截伪造付费头",async({browser})=>{
  test.skip(!!process.env.XINGFAN_DELIVERY);
  const ctxA = await browser.newContext();
  const ctxB = await browser.newContext();
  const pageA = await ctxA.newPage();
  const pageB = await ctxB.newPage();
  try {
    await pageA.goto("/?view=demo");
    await pageB.goto("/?view=demo");
    await expect(pageA.getByRole("heading",{name:"星帆四场景交互演示"})).toBeVisible();
    await expect(pageA.locator(".demo-card")).toContainText("本地规则实时计算");
    await pageA.getByRole("button",{name:/智能补货/}).click();
    await pageB.getByRole("button",{name:/智能补货/}).click();
    await expect(pageA.locator(".demo-card")).toContainText("2026-12-13");
    await expect(pageA.locator(".demo-card")).toContainText("53 件");
    await expect(pageA.locator(".demo-card")).toContainText("60 件（5 箱）");

    await pageA.getByLabel("试算在途件数").fill("20");
    await expect(pageA.locator(".demo-card")).toContainText("41 件");
    // Visitor B stays isolated from Visitor A's local simulation.
    await expect(pageB.locator(".demo-card")).toContainText("53 件");

    await pageA.getByRole("button",{name:"异常恢复"}).click();
    await expect(pageA.locator(".demo-card")).toContainText("合成流程回放");
    await pageA.getByRole("button",{name:"RSI 改进"}).click();
    await expect(pageA.locator(".demo-card")).toContainText("合成流程回放");
    await pageA.getByRole("button",{name:"重置场景"}).click();
    await expect(pageA.getByRole("heading",{name:"经营异常调查"})).toBeVisible();

    // Production preview mode blocks spoofed API keys and Pi engine calls.
    const apiBase = "http://127.0.0.1:18343";
    const piRes = await pageA.request.post(apiBase + "/api/chat/stream", {
      headers: { "X-LLM-API-Key": "sk-spoofed-1234567890" },
      data: { question: "昨天店里一共收到了多少实付金额？", store_id: "store_001", mode: "agent", engine: "pi" },
    });
    expect(piRes.status()).toBe(403);

    const ruleRes = await pageA.request.post(apiBase + "/api/chat/stream", {
      headers: { "X-LLM-API-Key": "sk-spoofed-1234567890" },
      data: { question: "昨天店里一共收到了多少实付金额？", store_id: "store_001", mode: "agent" },
    });
    expect(ruleRes.status()).toBe(200);
    const body = await ruleRes.text();
    expect(body).not.toContain("model_usage");
    expect(body).toContain("complete");
  } finally {
    await ctxA.close();
    await ctxB.close();
  }
});

test("手机补充在途，桌面退回，运营改量重提并复盘",async({browser})=>{
  test.skip(!process.env.XINGFAN_DELIVERY);
  test.setTimeout(180000);
  const op=await browser.newPage({viewport:{width:390,height:844}});
  const reviewer=await browser.newPage();
  for (const [page,name] of [[op,"operator"],[reviewer,"reviewer"]] as const) {
    await page.goto("/");
    await page.locator("input[name=name]").fill(name);
    await page.locator("input[name=password]").fill(process.env.XINGFAN_DELIVERY!);
    await page.getByRole("button",{name:"登录"}).click();
    await expect(page.getByText(/退出/)).toBeVisible();
  }
  await op.getByRole("button",{name:"任务中心"}).click();
  await op.getByLabel("调查目标").fill("近7天抖音热销商品库存");
  await op.getByLabel("限定商品").fill("P103");
  await op.getByLabel("执行模式").selectOption("collaborative");
  await op.getByRole("button",{name:"发起调查"}).click();
  await op.getByText("补充或重核在途").click({timeout:60000});
  await op.locator("input[name=P103]").fill("0");
  await op.getByLabel("确认依据").fill("合成回执 SIM-09");
  await op.getByRole("button",{name:"重新核验"}).click();
  await expect(op.getByText(/人工确认依据/)).toBeVisible();
  const url=op.url();
  await op.getByRole("button",{name:"人工送审"}).click();
  await expect(op.getByText("等待主管审批",{exact:true}).first()).toBeVisible();
  await reviewer.goto(url);
  await reviewer.getByLabel("复核意见").fill("请调整为 48 件");
  await reviewer.getByRole("button",{name:"退回修改"}).click();
  await expect(reviewer.getByText(/请调整为 48 件/)).toBeVisible();
  await op.reload();
  await op.getByLabel("P103 复核数量").fill("48");
  await op.getByRole("button",{name:"保存改量"}).click();
  await expect(op.getByText(/→ 48 件/)).toBeVisible();
  await op.getByRole("button",{name:"人工送审"}).click();
  await expect(op.getByText("等待主管审批",{exact:true}).first()).toBeVisible();
  await reviewer.reload();
  await reviewer.getByRole("button",{name:"主管批准"}).click();
  await expect(reviewer.getByText(/已由主管 reviewer 批准/)).toBeVisible({timeout:60000});
  await op.reload();
  await expect(op.getByText(/未下采购单/)).toBeVisible();
  await op.close();
  await reviewer.close();
});

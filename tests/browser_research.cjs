// Run against a disposable create_research_demo.py workspace. Adds one review snapshot.
// NODE_PATH=<directory containing playwright> node tests/browser_research.cjs http://127.0.0.1:18765
const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const { chromium } = require("playwright");
const base = new URL(process.argv[2] || "http://127.0.0.1:18765");
assert(["localhost", "127.0.0.1", "[::1]"].includes(base.hostname), "Use a local demo only");

async function download(page, button) {
  const [file] = await Promise.all([page.waitForEvent("download"), button.click()]);
  assert.equal(await file.failure(), null);
  return fs.readFile(await file.path(), "utf8");
}

async function run() {
  const browser = await chromium.launch({ channel: "chrome", headless: true, chromiumSandbox: true });
  try {
    const page = await browser.newPage({ baseURL: base.origin, acceptDownloads: true });
    page.setDefaultTimeout(12000);
    const errors = [];
    page.on("pageerror", error => errors.push(error.message));
    page.on("response", response => {
      if (response.status() >= 400 && response.url().includes("/api/")) {
        errors.push(response.status() + " " + response.url());
      }
    });
    const button = name => page.getByRole("button", { name, exact: true });
    const link = name => page.getByRole("link", { name, exact: true });
    await page.goto("/");
    const projects = page.getByLabel("添加项目");
    await projects.selectOption("DEMO-A");
    await projects.selectOption("DEMO-B");
    await page.getByLabel("搜索样品").fill("BATCH-01");
    const rows = page.locator(".handoff-table tbody tr");
    await rows.filter({ hasText: "DEMO-B" }).getByText("终测暂无记录").waitFor();
    assert.equal(await rows.count(), 2);
    assert.match(await rows.filter({ hasText: "DEMO-A" }).innerText(), /终测 4 轮/);
    console.log("PASS handoff selects two projects and distinguishes missing final tests");

    await page.getByText("比较当前范围", { exact: true }).click();
    const choice = page.getByLabel("查看历史报告");
    const table = page.locator(".report-panel table tbody tr");
    await choice.selectOption("1");
    await page.getByRole("heading", { name: /快照 #1 · 终测前的线宽分布/ }).waitFor();
    assert.equal(await page.locator('.report-choices input[type="checkbox"]:checked').count(), 2);
    const stage = JSON.parse(await download(page, button("导出完整快照")));
    assert.equal(stage.result.counts.included, 18);
    assert.equal(stage.request.metric_name, "CD");
    assert.equal(stage.request.unit, "nm");
    assert.equal(await table.count(), 18);
    const bars = page.locator(".report-bars");
    assert.equal(await bars.count(), 2);
    const shared = await bars.evaluateAll(charts => {
      const bins = charts.map(chart => [...chart.querySelectorAll("button")]);
      return bins[0].findIndex((bar, i) => !bar.disabled && !bins[1][i].disabled);
    });
    assert(shared >= 0);
    const counts = await Promise.all([0, 1].map(async i =>
      Number(await bars.nth(i).locator("button").nth(shared).innerText())));
    await bars.first().locator("button").nth(shared).click();
    await button("导出完整快照").waitFor();
    assert.equal(await bars.locator('[aria-pressed="true"]').count(), 2);
    assert.equal(await table.count(), counts[0] + counts[1]);
    await table.first().locator("summary").click();
    assert.match(await table.first().innerText(), /测点 #/);
    await page.getByRole("button", { name: /^显示全部记录/ }).click();
    assert.equal(await table.count(), 18);
    console.log("PASS stage JSON, linked selection across histograms and source drilldown");

    await choice.selectOption("2");
    await page.getByRole("heading", { name: /快照 #2 · 选测对象/ }).waitFor();
    const joint = JSON.parse(await download(page, button("导出完整快照")));
    assert.equal(joint.request.previous_id, 1);
    assert.deepEqual(joint.request.sample_ids, stage.request.sample_ids);
    assert.deepEqual(["candidates", "selected", "attempted", "valid", "included"]
      .map(k => joint.result.counts[k]), [18, 6, 3, 3, 3]);
    const first = table.filter({ hasText: /DEMO-A-C1 ·/ });
    await first.locator("summary").click();
    assert.match(await first.innerText(), /模拟仪器中断/);
    const csv = await download(page, first.getByRole("button", { name: "下载测试原件" }).first());
    assert.match(csv, /DEMO-A-C1,R1,Q0,K1/);
    assert.match(csv, /DEMO-A-C1,R2,Q0,K1/);
    console.log("PASS chip denominators, invalid retest and exact source download");

    // Only write after both synthetic reports, scope and original have been identified.
    await page.locator(".research-scope").getByLabel("操作人").fill("浏览器模拟验收");
    await button("复用条件并对照").click();
    await page.getByLabel("复核或变更依据").fill("复核已确认的原片位置");
    await page.getByLabel("只纳入已确认原片及 Die 的对象").check();
    const [post] = await Promise.all([
      page.waitForResponse(r => r.request().method() === "POST" && r.url().endsWith("/api/research-reports")),
      button("生成独立快照").click(),
    ]);
    assert.equal(post.status(), 201, await post.text());
    const newReport = await post.json();
    assert(newReport.id > 2);
    assert.equal(newReport.request.require_position, true);
    assert.equal(newReport.request.previous_id, 2);
    assert.equal(newReport.result.counts.included, 3);
    assert.deepEqual(newReport.result.sample_changes.retained, stage.request.sample_ids);
    await page.getByRole("heading", { name: new RegExp("快照 #" + newReport.id + " ·") }).waitFor();
    await choice.selectOption("2");
    await page.getByRole("heading", { name: /快照 #2 ·/ }).waitFor();
    assert.deepEqual(JSON.parse(await download(page, button("导出完整快照"))), joint);
    console.log("PASS new report #" + newReport.id + " retains scope and old snapshot is unchanged");

    await link("Chip 与轮次").click();
    const chip = page.getByLabel("当前实物");
    const uid = await chip.locator("option").filter({ hasText: "DEMO-A-C1 ·" }).getAttribute("value");
    await chip.selectOption(uid);
    const results = page.locator(".chip-panel table tbody tr");
    const retest = results.filter({ hasText: "模拟仪器中断" });
    await retest.waitFor();
    assert.equal(await results.count(), 2);
    await results.filter({ hasText: "R1" }).getByRole("link", {name: "查看当时履历"}).click();
    await page.getByText(/仅列出.*前已发生的工步/).waitFor();
    const timeline = page.locator(".rh-history section").filter({ hasText: "实际履历与测试回查" });
    await timeline.getByText(/DEMO-A-C1 · R1 · valid/).waitFor();
    await timeline.locator(".rh-line").filter({ hasText: "光刻" }).first().waitFor();
    const visibleRuns = await timeline.locator("p").filter({ hasText: / · R\d+ · / }).allTextContents();
    assert.equal(visibleRuns.length, 1);
    assert.match(visibleRuns[0], /DEMO-A-C1 · R1 · valid/);
    assert.deepEqual(errors, []);
    console.log("PASS selected Chip and first-test history exclude sibling and later retest");
  } finally {
    await browser.close();
  }
}

run().catch(error => { console.error(error); process.exitCode = 1; });

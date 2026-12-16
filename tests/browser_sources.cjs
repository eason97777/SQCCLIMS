// Use a disposable local server only. Each invocation creates its own sample and retains evidence.
// Run with Playwright installed outside the runtime: node tests/browser_sources.cjs http://127.0.0.1:18764
const assert = require("node:assert/strict");
const fs = require("node:fs");
const { randomUUID } = require("node:crypto");
const { chromium, request } = require("playwright");

async function test() {
  const origin = new URL(process.argv[2]).origin;
  assert.match(origin, /^http:\/\/127\.0\.0\.1:\d+$/);
  const token = process.env.SQCC_TEST_TOKEN;
  const client = await request.newContext({
    baseURL: origin,
    extraHTTPHeaders: token ? {Authorization: "Bearer " + token} : {},
  });
  const browser = await chromium.launch({channel:"chrome", headless:true, chromiumSandbox:true});
  const page = await browser.newPage({viewport:{width:1480, height:1000}});
  page.setDefaultTimeout(15000);
  const errors = [];
  page.on("pageerror", error => errors.push(error.message));
  if (token) await page.addInitScript(t => localStorage.setItem("sqcclims_auth_token", t), token);
  async function api(route, options = {}) {
    const res = await client.fetch("/api/" + route, options);
    assert(res.ok(), `${route} returned ${res.status()}: ${(await res.text()).slice(0, 250)}`);
    return res.json();
  }
  const post = (path, data) => api(path, {method:"POST", data});
  const button = name => page.getByRole("button", {name, exact:true});
  const getDownload = async (locator, expectedName, expected) => {
    const [download] = await Promise.all([page.waitForEvent("download"), locator.click()]);
    assert.equal(download.suggestedFilename(), expectedName);
    assert.deepEqual(fs.readFileSync(await download.path()), expected);
  };
  try {
    const sample_code = "UI-" + randomUUID().slice(0, 12);
    const sample = await post("samples", {sample_code, name:"UI演示", batch:"01", category:"lab"});
    const sid = sample.id;
    const identity = {sample_id:sid, operator:"Browser test"};
    assert.equal((await api("samples?query=" + sample.sample_uid))[0].id, sid);
    console.log("PASS 001 sample", sample_code, sid);

    const template = await client.get("/api/templates/cd_sem_template.csv");
    assert(template.ok());
    const text = (await template.text()).trim();
    assert.match(text,/row_group,side,direction,die_no,dose,cd_value,unit,location/);
    const csv = Buffer.from(text + "\nrow_1,Left,Vertical,3,dose 6,380,nm,center\nrow_2,Right,Horizontal,7,dose 6.5,288,nm,edge");
    const cd = await post("raw-data", {...identity, data_type:"cd_sem"});
    const name = "线宽.csv";
    await api(`raw-data/${cd.id}/files`, {method:"POST", multipart:{
      files:{name, mimeType:"text/csv", buffer:csv},
    }});
    await page.goto(origin + "/raw-data?sample_id=" + sid);
    await button("详情").click();
    await button("更多").click();
    await getDownload(button("下载"), name, csv);
    const [parsed] = await Promise.all([
      page.waitForResponse(r => r.url().endsWith(`/raw-data/${cd.id}/parse`)),
      button("解析").click(),
    ]);
    assert(parsed.ok());
    const [batch] = await api("parsed-data?raw_data_id=" + cd.id);
    const records = await api(`parsed-data/${batch.id}/records?side=l&direction=v`);
    assert.equal(records.total, 3);
    assert(records.items.some(r => r.numeric_value === 380));
    await page.locator(".raw-parsed-info-clickable-cell").first().click();
    await button("可视化结果").click();
    const [visualized] = await Promise.all([
      page.waitForResponse(r => r.url().endsWith(`/parsed-data/${batch.id}/visualize`), {timeout:90000}),
      button("生成图表").click(),
    ]);
    const job = await visualized.json();
    assert.equal(job.status, "success", JSON.stringify(job).slice(-500));
    const output = JSON.parse(job.output_json);
    const chart = await client.get(output.chart_url);
    assert(chart.ok() && (await chart.body()).subarray(1,4).toString() === "PNG");
    await page.locator(".visualization-main img").first().scrollIntoViewIfNeeded();
    await page.waitForFunction(() => document.querySelector(".visualization-main img")?.naturalWidth > 0);
    const [picture] = await Promise.all([
      page.waitForEvent("popup"),
      page.getByText("打开图片", {exact:true}).first().click(),
    ]);
    await picture.waitForFunction(() => document.images[0]?.naturalWidth > 0);
    await picture.close();
    const archive = await client.get(`/api/processing-jobs/${job.id}/charts/download?chart_key=${encodeURIComponent(output.charts[0].key)}`);
    assert(archive.ok() && (await archive.body()).subarray(0,2).toString() === "PK");
    console.log("PASS 002 CD template, original filename and bytes, parse, aliases, real violin chart and ZIP");

    const rows = [["A1", ...Array.from({length:12}, (_,i) => i+1)]];
    for (let i = 1; i <= 12; i++) rows.push(["R" + i, ...Array(12).fill(20)]);
    rows[1][1] = "NA";
    rows[1][2] = 0;
    rows[1][3] = 111;
    const raw = await post("raw-data", {...identity,data_type:"resistance"});
    await api(`raw-data/${raw.id}/files`, {method:"POST", multipart:{
      files:{name:"points.csv",mimeType:"text/csv",buffer:Buffer.from(rows.map(r=>r.join(",")).join("\n"))},
    }});
    await post(`raw-data/${raw.id}/parse`, {});
    const [die] = await api("parsed-data?raw_data_id=" + raw.id);
    const summary = await post(`parsed-data/${die.id}/resistance-summary`, {
      cleaning_config:{lower:0,upper:100},metric:"numeric_value",
    });
    const s = summary.overall_summary;
    assert.deepEqual([s.count_total,s.count_na,s.count_normal,s.count_outlier,s.min], [144,1,142,1,0]);
    const heatmap = await post(`parsed-data/${die.id}/visualize`, {
      chart_type:"resistance_wafer_heatmap",summary,layout_values:summary.layout_values,
      cleaning_config:summary.cleaning_config,metric:"numeric_value",
    });
    assert.equal(heatmap.status,"success",JSON.stringify(heatmap).slice(-500));
    const image = await client.get(JSON.parse(heatmap.output_json).chart_url);
    assert(image.ok() && (await image.body()).subarray(1,4).toString() === "PNG");
    console.log("PASS 002 cleaning, missing vs zero, resistance heatmap");

    const layout = await post("spatial", {...identity,action:"map",version:"layout",origin:"0,0",orientation:"XY",unit:"um"});
    const {sites} = await post("spatial", {...identity,action:"sites",map_id:layout.id,sites:[0,1,2].map(i=>({
      layer:"L",name:"P"+i,x:i,y:1,cell:i===1?"other":"same",
    }))});
    const png = Buffer.from(await page.evaluate(() => {
      const canvas = document.createElement("canvas");
      canvas.width = 350; canvas.height = 180;
      const ctx = canvas.getContext("2d");
      ctx.fillStyle = "#cde3de"; ctx.fillRect(0,0,350,180);
      ctx.fillStyle = "#143330"; ctx.fillRect(75,45,12,90);
      return canvas.toDataURL().split(",")[1];
    }),"base64");
    const fileName = "表征原图.png";
    const files = await api("characterization-files", {method:"POST",multipart:{
      sample_id:String(sid),category:"SEM",files:{name:fileName,mimeType:"image/png",buffer:png},
    }});
    await page.goto(origin + "/characterization");
    await page.locator(".sample-list-item").filter({hasText:sample_code}).click();
    await page.waitForFunction(() => document.querySelector(".file-thumb img")?.naturalWidth === 350);
    await page.locator(".file-card .file-open").first().click();
    await page.waitForFunction(() => document.querySelector(".preview-image")?.naturalWidth === 350);
    await getDownload(page.getByText("下载原始文件", {exact:true}),fileName,png);
    await button("关闭").click();
    console.log("PASS characterization thumbnail, modal and original bytes");
    await page.goto(origin + `/research?sample_id=${sid}&tab=spatial`);
    await page.locator(".research-scope input").fill(identity.operator);
    await page.locator(".sp-work select").filter({has:page.locator(`option[value="${layout.id}"]`, {hasText:"layout"})}).first().selectOption(String(layout.id));
    const plot = page.locator(".sp-plot");
    await plot.scrollIntoViewIfNeeded();
    const rect = await plot.boundingBox();
    await page.mouse.move(rect.x + rect.width * .01, rect.y + rect.height * .32);
    await page.mouse.down();
    await page.mouse.move(rect.x + rect.width * .66, rect.y + rect.height * .66, {steps:8});
    await page.mouse.up();
    await page.waitForFunction(() => document.querySelectorAll('.sp-plot [aria-pressed="true"]').length === 2);
    await plot.getByRole("button",{name:`测点 ${sites[0].id} P0`}).click();
    await button("新增关联").click();
    const form = page.locator(".sp-work fieldset form").filter({has:page.locator("select[name=state]")});
    await form.locator("select").filter({has:page.locator("option",{hasText:fileName})}).selectOption("图件 #" + files.ids[0]);
    const marker = form.locator(".sp-image");
    await page.waitForFunction(() => document.querySelector(".sp-image img")?.naturalWidth === 350);
    await marker.click({position:{x:80,y:90}});
    assert.equal(await form.locator("[name=kind]").inputValue(),"unknown");
    assert.equal(await form.locator("[name=defect_state]").inputValue(),"unknown");
    await form.locator("[name=metric]").fill("CD");
    await form.locator("[name=value]").fill("0");
    await form.locator("[name=unit]").fill("nm");
    await form.locator("[name=scope]").selectOption("region");
    await form.locator("[name=state]").selectOption("confirmed");
    await form.locator("[name=mapping_ref]").fill("UI marker");
    const [stored] = await Promise.all([
      page.waitForResponse(r=>r.url().endsWith("/api/spatial") && r.request().method()==="POST"),
      button("保存关联").click(),
    ]);
    assert(stored.ok(), await stored.text());
    const record = await stored.json();
    assert.equal(record.site_id, sites[0].id);
    assert.equal(record.value,0);
    const point = JSON.parse(record.locator_json);
    assert(Math.abs(point.x-80/350)<.02 && Math.abs(point.y-.5)<.02);
    await getDownload(button("下载原件"),fileName,png);
    assert.deepEqual(errors,[]);
    console.log("PASS spatial box selection, marker, zero value, evidence and image download");
  } catch (failure) {
    console.error((await page.locator("body").innerText()).slice(-850));
    throw failure;
  } finally {
    await browser.close();
    await client.dispose();
  }
}
test().catch(error=>{console.error(error);process.exitCode=1;});

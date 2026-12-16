import { useEffect, useState, type FormEvent, type PointerEvent } from "react";
import { apiClient } from "../api/apiClient";
import { getCharacterizationFile, getCharacterizationFiles, getCharacterizationPreviewBlob, saveCharacterizationFile } from "../api/characterizationApi";
import type { CharacterizationFile } from "../types/characterization";
import "./SpatialPanel.css";

type Layout = { id: number; version: string; origin: string; orientation: string; unit: string };
type Site = {
  id: number; map_id: number; layer: string; name: string; x: number; y: number; cell: string;
  die_code: string; instance: string; purpose: string; metric: string
};
type Observation = {
  id: number; link_uid: string; revision: number; source_sample_id: number;
  site_id: number | null; step_id: number | null; sample_step_id: number | null; chip_id: number | null;
  characterization_file_id: number | null; test_data_id: number | null; parsed_record_id: number | null;
  kind: string; scope: string; state: string; defect_state: string; technique: string; instrument: string;
  metric: string; unit: string; value: number | null; purpose: string; locator_json: string;
  operator: string; mapping_ref: string; observed_at: string; reason: string; created_at: string;
};
type Spatial = { maps: Layout[]; sites: Site[]; observations: Observation[]; history: Observation[] };
type Measure = { source: "manual" | "parsed"; source_row_id: number; metric_name: string; numeric_value: number; unit: string };
type Step = { id: number; name: string; performed_at: string };
type History = {
  steps: Step[]; undated_steps: Step[]; chips: { id: number; chip_uid: string }[];
  mes_steps: { id: number; status: string; step_name: string; layer_name: string }[]
};
type Point = { x: number; y: number };
type Source = { files: CharacterizationFile[]; items: Measure[] };
type Props = { sampleId: number; operator: string };
const states = { pending: "待核验", confirmed: "已确认", withdrawn: "已撤销" };
const scopes = { chip: "单颗 Chip", die: "Die", wafer: "晶圆", region: "区域共享", witness: "见证片" };
const defects = { unknown: "未知", clear: "已测无缺陷", defect: "发现缺陷", uncovered: "未覆盖", failed: "测量失败" };
const kinds = { unknown: "待确认", inline: "Inline", offline: "Offline" };
const labels: Record<string, string> = { ...states, ...scopes, ...defects, ...kinds, unknown: "未知" };
const options = (list: Record<string, string>) => Object.entries(list).map(([value, title]) =>
  <option key={value} value={value}>{title}</option>);
const message = (error: unknown) => error instanceof Error ? error.message : "请求失败";
const stepKey = (r: Observation) => r.step_id ? "R" + r.step_id : r.sample_step_id ? "M" + r.sample_step_id : "";
function sourceKey(r: Observation) {
  if (r.characterization_file_id) return "图件 #" + r.characterization_file_id;
  return r.test_data_id ? "手录或导入 #" + r.test_data_id : "解析 #" + r.parsed_record_id;
}
function position(e: PointerEvent<HTMLElement>) {
  const box = e.currentTarget.getBoundingClientRect();
  return { x: (e.clientX - box.left) / box.width, y: (e.clientY - box.top) / box.height };
}

function LayoutPlot({ sites, rows, selected, select }: {
  sites: Site[]; rows: Observation[]; selected: number[]; select: (ids: number[]) => void;
}) {
  const [drag, setDrag] = useState<{ start: Point; end: Point }>();
  if (!sites.length) return <p>当前图层暂无测点，可先登记位置或直接查看已有表征。</p>;
  const xs = sites.map(p => p.x), ys = sites.map(p => p.y);
  const left = Math.min(...xs), top = Math.max(...ys);
  const width = Math.max(...xs) - left, height = top - Math.min(...ys);
  const span = Math.max(width, height) || 1;
  const points = sites.map(site => ({
    site,
    x: 0.5 + 0.86 * (site.x - left - width / 2) / span,
    y: 0.5 + 0.86 * (top - site.y - height / 2) / span,
  }));
  const confirmed = rows.filter(r => r.state === "confirmed");
  const marked = new Set(confirmed.map(r => r.site_id));
  const defective = new Set(confirmed.filter(r => r.defect_state === "defect").map(r => r.site_id));
  return <div className="sp-plot" onPointerDown={e => {
    if (e.target !== e.currentTarget || e.button !== 0) return;
    e.currentTarget.setPointerCapture(e.pointerId);
    setDrag({ start: position(e), end: position(e) });
  }} onPointerMove={e => { if (drag) setDrag({ ...drag, end: position(e) }); }}
    onPointerCancel={() => setDrag(undefined)} onPointerUp={e => {
      if (!drag) return;
      const { start } = drag, end = position(e);
      select(points.filter(({ x, y }) => (x - start.x) * (x - end.x) <= 0 && (y - start.y) * (y - end.y) <= 0).map(p => p.site.id));
      setDrag(undefined);
    }}>
    {points.map(({ site, x, y }) => <button type="button" key={site.id}
      className={defective.has(site.id) ? "sp-defect" : marked.has(site.id) ? "sp-mark" : ""}
      title={`#${site.id} · ${site.name} (${site.x}, ${site.y}) ${site.instance}`}
      aria-label={`测点 ${site.id} ${site.name}`} aria-pressed={selected.includes(site.id)}
      style={{ left: x * 100 + "%", top: y * 100 + "%" }} onClick={() => select([site.id])} />)}
    {drag && <i style={{
      left: Math.min(drag.start.x, drag.end.x) * 100 + "%", top: Math.min(drag.start.y, drag.end.y) * 100 + "%",
      width: Math.abs(drag.start.x - drag.end.x) * 100 + "%", height: Math.abs(drag.start.y - drag.end.y) * 100 + "%"
    }} />}
  </div>;
}

function Marker({ fileId, point, onPick }: { fileId: number; point?: Point; onPick: (p: Point) => void }) {
  const [url, setUrl] = useState("");
  const [error, setError] = useState("");
  useEffect(() => {
    let active = true, objectUrl = "";
    getCharacterizationPreviewBlob(fileId).then(blob => {
      if (!active) return;
      objectUrl = URL.createObjectURL(blob);
      setUrl(objectUrl);
    }).catch(err => { if (active) setError(message(err)); });
    return () => { active = false; if (objectUrl) URL.revokeObjectURL(objectUrl); };
  }, [fileId]);
  return <div className="sp-wide">{error || (!url ? "载入图像…" : <>
    <p>点击原图定位。每次保存一个标记，可再次选择相同原图。</p>
    <div className="sp-image" onPointerDown={e => onPick(position(e))}>
      <img src={url} alt="原图定位" draggable={false} />
      {point && <i style={{ left: point.x * 100 + "%", top: point.y * 100 + "%" }} />}
    </div>
  </>)}</div>;
}

function Attribution({ sampleId, spatial, steps, chips, initial, edit, submit }: {
  sampleId: number; spatial: Spatial; steps: Record<string, string>; chips: History["chips"];
  initial: { site: number | string; step: string }; edit?: Observation; submit: (payload: object) => void;
}) {
  const [from, setFrom] = useState(String(edit?.source_sample_id ?? sampleId));
  const [sources, setSources] = useState<Source>();
  const [error, setError] = useState("");
  const [source, setSource] = useState(edit ? sourceKey(edit) : "");
  const locator = JSON.parse(edit?.locator_json || "{}");
  const [point, setPoint] = useState<Point | undefined>(typeof locator.x === "number" && typeof locator.y === "number" ? locator : undefined);
  const fileId = source.startsWith("图件") ? Number(source.split("#")[1]) : 0;
  const file = sources?.files.find(f => f.id === fileId);
  useEffect(() => {
    if (!/^[1-9]\d*$/.test(from)) return;
    let active = true;
    const params = { sample_id: from };
    Promise.all([getCharacterizationFiles(params), apiClient.get<{ items: Measure[] }>("/api/measurements", params)])
      .then(([files, data]) => { if (active) setSources({ files, items: data.items }); })
      .catch(err => { if (active) setError(message(err)); });
    return () => { active = false; };
  }, [from]);
  function save(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const values = Object.fromEntries(new FormData(e.currentTarget)) as Record<string, string>;
    const step = values.step;
    const id = source.split("#")[1];
    const ref = fileId ? "characterization_file_id" : source.startsWith("解析") ? "parsed_record_id" : "test_data_id";
    submit({
      ...values, action: edit ? "revise" : "observation", link_uid: edit?.link_uid, expected_revision: edit?.revision,
      [ref]: id, source_sample_id: from, step_id: step.startsWith("R") ? step.slice(1) : null,
      sample_step_id: step.startsWith("M") ? step.slice(1) : null,
      locator: { ...locator, ...point, ...(values.unit_ref ? { unit_ref: values.unit_ref } : {}) },
      observed_at: edit && values.observed_at === localTime ? edit.observed_at :
        values.observed_at ? new Date(values.observed_at).toISOString() : "",
    });
  }
  const time = edit?.observed_at ? new Date(edit.observed_at) : null;
  const localTime = time && Number.isFinite(time.getTime()) ? new Date(time.getTime() - time.getTimezoneOffset() * 60000).toISOString().slice(0, 19) : "";
  return <form className="sp-fields" onSubmit={save}>
    <label>来源样品 ID（见证片可改）<input required type="number" min={1} disabled={!!edit} value={from}
      onChange={e => { setFrom(e.target.value); setSource(""); setPoint(undefined); setSources(undefined); setError(""); }} /></label>
    <label>来源记录<select required value={source} disabled={!!edit} onChange={e => { setSource(e.target.value); setPoint(undefined); }}>
      <option value="">选择原件或测量</option>
      {edit ? <option>{source}</option> : <>
        {sources?.files.map(f => <option key={f.id} value={`图件 #${f.id}`}>#{f.id} · {f.original_filename}</option>)}
        {sources?.items.map(m => {
          const key = (m.source === "manual" ? "手录或导入" : "解析") + " #" + m.source_row_id;
          return <option key={key} value={key}>{key} {m.metric_name} {m.numeric_value} {m.unit}</option>;
        })}
      </>}
    </select></label>
    {error && <p role="alert">{error}</p>}
    {sources && sources.files.length >= 1000 && <p>仅列最近 1000 份表征文件。</p>}
    {file && (file.mime_type.startsWith("image/") || /\.(png|jpe?g|gif|webp|bmp)$/i.test(file.original_filename)) &&
      <Marker key={file.id} fileId={file.id} point={point} onPick={setPoint} />}
    <label>关联测点<select name="site_id" defaultValue={edit ? edit.site_id ?? "" : initial.site}>
      <option value="">不关联位置</option>
      {spatial.sites.map(s => <option key={s.id} value={s.id}>版图 #{s.map_id} · {s.layer} · #{s.id} {s.name} {s.instance}</option>)}
    </select></label>
    <label>实际工步<select name="step" defaultValue={edit ? stepKey(edit) : initial.step}>
      <option value="">不关联工步</option>{options(steps)}</select></label>
    <label>目标 Chip<select name="chip_id" defaultValue={edit?.chip_id ?? ""}><option value="">不指定</option>
      {chips.map(c => <option key={c.id} value={c.id}>{c.chip_uid}</option>)}</select></label>
    <label>范围<select required name="scope" defaultValue={edit?.scope ?? ""}><option value="">选择范围</option>{options(scopes)}</select></label>
    <label>场景<select name="kind" defaultValue={edit?.kind ?? "unknown"}>{options(kinds)}</select></label>
    <label>缺陷检测<select name="defect_state" defaultValue={edit?.defect_state ?? "unknown"}>{options(defects)}</select></label>
    <label>方法<input name="technique" defaultValue={edit?.technique} /></label>
    <label>设备<input name="instrument" defaultValue={edit?.instrument} /></label>
    <label>用途<input name="purpose" placeholder="如 WAT" defaultValue={edit?.purpose} /></label>
    <label>实测时间（本地）<input name="observed_at" type="datetime-local" step="1" defaultValue={localTime} /></label>
    {fileId > 0 ? <>
      <label>派生指标<input key={source} name="metric" defaultValue={edit?.metric} /></label>
      <label>标记数值<input key={source} name="value" type="number" step="any" defaultValue={edit?.value ?? ""} /></label>
      <label>单位<input key={source} name="unit" defaultValue={edit?.unit} /></label>
    </> : <>
      <label>补充未知单位<input key={source} name="unit" defaultValue={edit?.unit} /></label>
      <label>单位依据<input name="unit_ref" defaultValue={locator.unit_ref} /></label>
    </>}
    <label>归属依据<input name="mapping_ref" defaultValue={edit?.mapping_ref} placeholder="确认时必填" /></label>
    <label>核验<select name="state" defaultValue={edit?.state}>
      {options(edit ? states : { pending: states.pending, confirmed: states.confirmed })}</select></label>
    {edit && <label>更正理由<input name="reason" required /></label>}
    <button type="submit">{edit ? "保存新修订" : "保存关联"}</button>
  </form>;
}

export function SpatialPanel({ sampleId, operator }: Props) {
  return <Workspace key={sampleId} sampleId={sampleId} operator={operator} />;
}

function Workspace({ sampleId, operator }: Props) {
  const [data, setData] = useState<{ spatial: Spatial; history: History }>();
  const [error, setError] = useState("");
  const [version, setVersion] = useState(0);
  const [busy, setBusy] = useState(false);
  const [layout, setLayout] = useState(0);
  const [layer, setLayer] = useState("");
  const [selection, setSelection] = useState<number[]>([]);
  const [step, setStep] = useState("");
  const [source, setSource] = useState("");
  const [edit, setEdit] = useState<Observation | "new">();
  useEffect(() => {
    let active = true;
    const params = { sample_id: sampleId };
    Promise.all([apiClient.get<Spatial>("/api/spatial", params), apiClient.get<History>("/api/research-history", params)])
      .then(([spatial, history]) => { if (active) setData({ spatial, history }); })
      .catch(err => { if (active) setError(message(err)); });
    return () => { active = false; };
  }, [sampleId, version]);

  function reload() {
    setData(undefined);
    setEdit(undefined);
    setError("");
    setVersion(v => v + 1);
  }
  function chooseMap(id: number) {
    setLayout(id);
    setLayer("");
    setSelection([]);
  }
  async function save(payload: object) {
    if (busy) return;
    if (!operator.trim()) { setError("请先填写操作人"); return; }
    setBusy(true);
    setError("");
    try {
      const request = { ...payload, sample_id: sampleId, operator };
      const result = await apiClient.postJson<{ id?: number; version?: string }, typeof request>("/api/spatial", request);
      if (result.version && result.id) chooseMap(result.id);
      reload();
    } catch (err) {
      setError(message(err));
    } finally { setBusy(false); }
  }
  function configure(e: FormEvent<HTMLFormElement>, action: "map" | "sites") {
    e.preventDefault();
    const values = Object.fromEntries(new FormData(e.currentTarget)) as Record<string, string>;
    if (action === "map") { void save({ action, ...values }); return; }
    const sites = values.points.trim().split(/\r?\n/).map(line => {
      const [name, x, y, instance = "", die_code = "", ...extra] = line.split(/[,，]/).map(v => v.trim());
      if (!name || !x || !y || extra.length) return null;
      return { name, x, y, instance, die_code, layer: values.layer, cell: values.cell, metric: values.metric, purpose: values.purpose };
    });
    if (sites.includes(null)) { setError("每行填写名称、X、Y，可再填实例和 Die，用逗号分隔。"); return; }
    void save({ action, map_id: layout, sites });
  }

  const spatial = data?.spatial;
  const history = data?.history;
  if (!spatial || !history) return error
    ? <p role="alert">{error} <button type="button" onClick={reload}>重试</button></p> : <p>加载地图与证据…</p>;
  const steps: Record<string, string> = {};
  for (const s of [...history.steps, ...history.undated_steps]) steps["R" + s.id] = `R${s.id} · ${s.name} · ${s.performed_at || "时间待补"}`;
  for (const s of history.mes_steps) if (s.status === "completed") steps["M" + s.id] = `M${s.id} · ${s.layer_name} · ${s.step_name}`;
  const map = spatial.maps.find(m => m.id === layout);
  const allSites = spatial.sites.filter(s => s.map_id === layout);
  const sites = allSites.filter(s => !layer || s.layer === layer);
  const siteIds = new Set((selection.length ? selection : sites.map(s => s.id)));
  const single = selection.length === 1 ? sites.find(s => s.id === selection[0]) : undefined;
  const records = spatial.observations.filter(r => (!step || stepKey(r) === step) && (!source || sourceKey(r) === source));
  const matched = records.filter(r => !layout || (r.site_id && siteIds.has(r.site_id)));
  const independent = new Set(matched.map(r => JSON.stringify([sourceKey(r), r.metric, r.characterization_file_id ? r.locator_json : ""])));
  const blocked = busy || !operator.trim();
  const editor = edit === "new" ? undefined : edit;
  const pointName = (id: number | null) => id ? "#" + id + " " + (spatial.sites.find(s => s.id === id)?.name ?? "") : "位置待补";

  return <div className="sp-work">
    <div className="sp-bar">
      <strong>空间参照与表征</strong>
      <button type="button" className="ghost-button" disabled={busy} onClick={reload}>刷新</button>
      <button type="button" disabled={busy} onClick={() => setEdit("new")}>新增关联</button>
    </div>
    {!operator.trim() && <p>可浏览数据，写入前请填写操作人。</p>}
    {error && <p role="alert">{error}</p>}
    <details>
      <summary>登记版图或复用测点</summary>
      <form className="sp-fields" onSubmit={e => configure(e, "map")}>
        <label>GDS 版本<input required name="version" /></label>
        <label>原点<input required name="origin" placeholder="例如 0,0" /></label>
        <label>方向<input required name="orientation" placeholder="例如 X 右 Y 上" /></label>
        <label>坐标单位<input required name="unit" /></label>
        <label>复用版图 ID（选填）<input name="template_id" min={1} type="number" placeholder="仅复制测点定义" /></label>
        <button disabled={blocked}>登记版图</button>
      </form>
    </details>
    <div className="sp-fields">
      <label>版图<select value={layout} onChange={e => chooseMap(Number(e.target.value))}>
        <option value="0">全部版本及未定位记录</option>
        {spatial.maps.map(m => <option key={m.id} value={m.id}>#{m.id} {m.version}</option>)}
      </select></label>
      <label>实际工步<select value={step} onChange={e => setStep(e.target.value)}>
        <option value="">全部工步及待关联</option>{options(steps)}</select></label>
      <label>来源筛选<select value={source} onChange={e => setSource(e.target.value)}>
        <option value="">全部来源</option>
        {[...new Set(spatial.observations.map(sourceKey))].map(key => <option key={key}>{key}</option>)}
      </select></label>
    </div>
    {map && <>
      <details>
        <summary>添加测点 · 版图 #{layout}</summary>
        <form className="sp-fields" onSubmit={e => configure(e, "sites")} key={layout}>
          <label>图层<input name="layer" required /></label><label>Cell<input name="cell" /></label>
          <label>测试用途<input name="purpose" placeholder="如 WAT" /></label><label>指标<input name="metric" /></label>
          <label className="sp-wide">每行一个测点，用逗号分隔名称、X、Y、实例（可空）、Die（可空）
            <textarea required name="points" placeholder="P1, 0, 15, cell/1, D01" /></label>
          <button disabled={blocked}>批量保存</button>
        </form>
      </details>
      {single && <details key={single.id}>
        <summary>更正测点 #{single.id} · 另存版图版本</summary>
        <p>保留原版及其测量。新版只更正所选实例，其余点沿用原定义。复核后再建立测量关联。</p>
        <form className="sp-fields" onSubmit={event => {
          event.preventDefault();
          const { version, ...values } = Object.fromEntries(new FormData(event.currentTarget));
          void save({ action: "map", template_id: map.id, version, origin: map.origin,
            orientation: map.orientation, unit: map.unit, correction: { ...values, site_id: single.id } });
        }}>
          <label>新版本<input required name="version" /></label>
          <label>更正依据<input required name="reason" /></label>
          <label>名称<input required name="name" defaultValue={single.name} /></label>
          <label>图层<input required name="layer" defaultValue={single.layer} /></label>
          <label>X<input required name="x" type="number" step="any" defaultValue={single.x} /></label>
          <label>Y<input required name="y" type="number" step="any" defaultValue={single.y} /></label>
          <label>Cell<input name="cell" defaultValue={single.cell} /></label>
          <label>实例<input name="instance" defaultValue={single.instance} /></label>
          <label>Die<input name="die_code" defaultValue={single.die_code} /></label>
          <label>用途<input name="purpose" defaultValue={single.purpose} /></label>
          <label>指标<input name="metric" defaultValue={single.metric} /></label>
          <button disabled={blocked}>保存新版</button>
        </form>
      </details>}
      <div className="sp-layout">
        <LayoutPlot sites={sites} rows={records} selected={selection} select={setSelection} />
        <div>
          <strong>{map.version} · {map.unit}</strong>
          <p>原点 {map.origin} · 登记方向 {map.orientation}</p>
          <p>按数值坐标显示，X 向右、Y 向上。拖动框选，单击定位。灰色为空或待核验，绿色为已确认，橙色为已确认缺陷。</p>
          <label>图层<select value={layer} onChange={e => { setLayer(e.target.value); setSelection([]); }}>
            <option value="">全部图层</option>
            {[...new Set(allSites.map(s => s.layer))].map(key => <option key={key}>{key}</option>)}
          </select></label>
          <label>按 Cell 批选<select value="" onChange={e => setSelection(sites.filter(s => s.cell === e.target.value).map(s => s.id))}>
            <option value="" disabled>选择命名 Cell</option>
            {[...new Set(sites.map(s => s.cell).filter(Boolean))].map(key => <option key={key}>{key}</option>)}
          </select></label>
          <label>测点 · 已选 {selection.length} / {sites.length}
            <select multiple value={selection.map(String)} onChange={e => setSelection(Array.from(e.target.selectedOptions, o => Number(o.value)))}>
              {sites.map(s => <option value={s.id} key={s.id}>#{s.id} {s.name} · {s.layer} {s.die_code} {s.cell} {s.instance} ({s.x}, {s.y}) {s.purpose} {s.metric}</option>)}
            </select>
          </label>
          <button type="button" className="ghost-button" onClick={() => setSelection([])}>取消选点</button>
        </div>
      </div>
    </>}
    {edit && <fieldset disabled={busy}>
      <legend>{editor ? `修订 #${editor.id} · v${editor.revision}` : "新增关联"}</legend>
      <Attribution key={editor?.id ?? "new"} sampleId={sampleId} spatial={spatial} steps={steps} chips={history.chips}
        initial={{ site: selection.length === 1 ? selection[0] : "", step }} edit={editor} submit={save} />
      <button type="button" className="ghost-button" onClick={() => setEdit(undefined)}>取消</button>
    </fieldset>}
    <div className="sp-bar">
      <strong>{matched.length} 条当前关联 · {independent.size} 项独立来源（含待核验）</strong>
      <button type="button" className="ghost-button" onClick={() => { chooseMap(0); setStep(""); setSource(""); }}>清除筛选</button>
    </div>
    {!matched.length && <p>当前范围无匹配记录。可切换到其他工步，或清除筛选查看未定位记录。</p>}
    {matched.map(r => <article key={r.id} className="sp-result">
      <div>
        <strong>{r.metric || "无数值指标"} · {r.value === null ? "暂无数值" : r.value + " " + (r.unit || "单位未知")}</strong>
        <p>{pointName(r.site_id)} · {steps[stepKey(r)] || "工步待补"} · {labels[r.scope]} {r.chip_id && "Chip #" + r.chip_id}</p>
        <p>{labels[r.kind]} · {r.purpose || "用途待补"} · 缺陷检测 {labels[r.defect_state]} · {r.observed_at || "时间待补"}</p>
        <p>{sourceKey(r)} · 来源样品 #{r.source_sample_id} · {labels[r.state]} · {r.mapping_ref || "依据待补"}</p>
      </div>
      <div className="sp-bar">
        {r.characterization_file_id && <button type="button" className="ghost-button" onClick={() =>
          getCharacterizationFile(r.characterization_file_id!).then(f => saveCharacterizationFile(f.id, f.original_filename)).catch(err => setError(message(err)))}>下载原件</button>}
        <button type="button" className="ghost-button" disabled={busy} onClick={() => setEdit(r)}>标记与修订</button>
      </div>
    </article>)}
    <details><summary>全部关联历史 · {spatial.history.length} 条</summary>
      {spatial.history.map(r => <p key={r.id}>#{r.id} · v{r.revision} · {labels[r.state]} · {sourceKey(r)} · {pointName(r.site_id)}
        {" · "}{stepKey(r) || "工步待补"} · {r.metric} {r.value ?? "—"} {r.unit} · {r.mapping_ref} · {r.operator} {r.created_at} {r.reason}</p>)}
    </details>
  </div>;
}

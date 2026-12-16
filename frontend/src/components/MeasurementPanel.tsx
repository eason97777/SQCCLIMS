import { useSearchParams } from "react-router-dom";
import { useEffect, useState, type FormEvent } from "react";
import { apiClient } from "../api/apiClient";
import { downloadRawDataFile, getRawDataDetail } from "../api/rawDataApi";
import "./MeasurementPanel.css";

type Measurement = {
  source: "manual" | "parsed"; source_row_id: number; sample_id: number; sample_uid: string;
  metric_name: string; unit: string; numeric_value: number; measured_at: string; created_at: string;
  parsed_data_id: number | null; parser_version: string | null; raw_data_id: number | null;
  entry_source: "manual" | "bulk" | "unknown" | "parsed";
  input_file_id: number | null; record_index: number | null;
};
type Measurements = {
  items: Measurement[];
  counts: { total: number; manual: number; parsed: number; unit_unknown: number };
};
type Layouts = {
  maps: { id: number; version: string; unit: string }[];
  sites: { id: number; map_id: number; name: string; x: number; y: number; instance: string; layer: string }[];
};
type Props = { sampleId: number; operator: string };
type Pair = { parsed_record_id: number; record_index: number; site_id: number };

const sourceName = { manual: "手录", bulk: "批量导入", unknown: "历史录入方式待核对", parsed: "解析" };
const identity = (m: Measurement) => m.source + "-" + m.source_row_id;
const metricKey = (m: Measurement) => JSON.stringify([m.metric_name, m.unit]);
const errorText = (err: unknown) => err instanceof Error ? err.message : "操作失败";

function exportRows(sampleId: number, filters: object, rows: Measurement[]) {
  const data = JSON.stringify({ sample_id: sampleId, exported_at: new Date().toISOString(), filters, count: rows.length, rows }, null, 2);
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob([data], { type: "application/json" }));
  link.download = "measurements-" + sampleId + ".json";
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}

function binsFor(rows: Measurement[]) {
  if (!rows.length) return [];
  let low = rows[0].numeric_value, high = low;
  for (const row of rows) {
    low = Math.min(low, row.numeric_value);
    high = Math.max(high, row.numeric_value);
  }
  const count = low === high ? 1 : Math.min(12, Math.ceil(Math.sqrt(rows.length)));
  const bins = Array.from({ length: count }, (_, index) => {
    const min = low + (high - low) * index / count;
    const max = index === count - 1 ? high : low + (high - low) * (index + 1) / count;
    return { min, max, closed: index === count - 1, items: [] as Measurement[] };
  });
  for (const row of rows) {
    const i = bins.findIndex(bin => row.numeric_value < bin.max || bin.closed);
    bins[i].items.push(row);
  }
  return bins;
}

function Sequence({ sampleId, operator, rows }: { rows: Measurement[] } & Props) {
  const [layouts, setLayouts] = useState<Layouts>();
  const [mapId, setMapId] = useState(0);
  const [batch, setBatch] = useState(0);
  const [pairs, setPairs] = useState<Pair[]>([]);
  const [reading, setReading] = useState(0);
  const [site, setSite] = useState(0);
  const [preview, setPreview] = useState<Record<string, string>>();
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    let active = true;
    apiClient.get<Layouts>("/api/spatial", { sample_id: sampleId })
      .then(data => { if (active) setLayouts(data); })
      .catch(err => { if (active) setError(errorText(err)); });
    return () => { active = false; };
  }, [sampleId]);
  const eligible = rows.filter(r => r.source === "parsed" && r.input_file_id && r.parsed_data_id &&
    r.record_index !== null && Number.isSafeInteger(r.record_index) && r.record_index >= 0);
  const batches = new Map(eligible.map(r => [r.parsed_data_id, r]));
  const records = eligible.filter(r => r.parsed_data_id === batch).sort((a, b) => a.record_index! - b.record_index!);
  const sites = layouts?.sites.filter(s => s.map_id === mapId) ?? [];
  function reset() {
    setReading(0); setSite(0); setPairs([]); setPreview(undefined); setError(""); setNotice("");
  }
  function pair() {
    const row = records.find(r => r.source_row_id === reading);
    if (!row || row.record_index === null || !site) return;
    setPairs([...pairs, { parsed_record_id: reading, record_index: row.record_index, site_id: site }]);
    setReading(0); setSite(0);
  }
  function inspect(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(""); setNotice("");
    const fields = Object.fromEntries(new FormData(event.currentTarget)) as Record<string, string>;
    if (!fields.program.trim() || !fields.program_version.trim() || !fields.mapping_ref.trim()
      || (fields.unit?.trim() && !fields.unit_ref?.trim())) {
      setError("请填写程序、版本、对照依据，并为补充单位提供依据。"); return;
    }
    setPreview(fields);
  }
  async function submit() {
    if (!preview || !operator.trim() || busy || !pairs.length) return;
    setBusy(true);
    const payload = { ...preview, action: "sequence", sample_id: sampleId, operator, map_id: mapId, pairs };
    try {
      const result = await apiClient.postJson<{ observations: unknown[] }, typeof payload>("/api/spatial", payload);
      reset();
      setNotice(`已核对 ${result.observations.length} 条关联，可到地图查看。`);
    } catch (err) { setError(errorText(err)); }
    finally { setBusy(false); }
  }

  return <details className="mp-sequence">
    <summary>按测试程序逐行关联测点</summary>
    <p>仅列当前指标中有原件与序号的解析批次。点位须逐行指定，未选行不作变更。</p>
    {notice && <p role="status">{notice}</p>}
    {error && <p role="alert">{error}</p>}
    {!eligible.length ? <p>当前筛选范围没有可用的解析批次。</p>
      : !layouts ? <p>等待版图数据…</p> : !layouts.maps.length ? <p>请先登记版图及测点。</p> : <>
        <form onSubmit={inspect}>
          <fieldset disabled={!!preview || busy} className="mp-fields">
            <label>解析批次<select required value={batch || ""} onChange={e => { reset(); setBatch(Number(e.target.value)); }}>
              <option value="">选择批次</option>
              {[...batches].map(([id, r]) => <option key={id} value={id!}>批次 #{id} · 文件 #{r.input_file_id} · {r.parser_version || "版本待核对"}</option>)}
            </select></label>
            <label>版图<select required value={mapId || ""} onChange={e => { reset(); setMapId(Number(e.target.value)); }}>
              <option value="">选择版本</option>
              {layouts.maps.map(m => <option key={m.id} value={m.id}>#{m.id} · {m.version} · {m.unit}</option>)}
            </select></label>
            <label>程序名称<input required name="program" /></label>
            <label>程序版本<input required name="program_version" /></label>
            <label>场景<select name="kind" required defaultValue=""><option value="">请选择</option>
              <option value="inline">Inline</option><option value="offline">Offline</option>
              <option value="unknown">待确认</option></select></label>
            <label>对照依据<input required name="mapping_ref" placeholder="例如顺序表版本与编号" /></label>
            {!rows[0]?.unit && <>
              <label>补充单位（可空）<input name="unit" /></label>
              <label>单位依据<input name="unit_ref" /></label>
            </>}
            <label>原始序号<select value={reading} onChange={e => setReading(Number(e.target.value))}>
              <option value={0}>选择记录</option>
              {records.map(r => <option key={r.source_row_id} value={r.source_row_id} disabled={pairs.some(p => p.parsed_record_id === r.source_row_id)}>
                序号 {r.record_index} · #{r.source_row_id} · {r.numeric_value}
              </option>)}
            </select></label>
            <label>目标测点<select value={site} onChange={e => setSite(Number(e.target.value))}>
              <option value={0}>选择测点</option>
              {sites.map(s => <option key={s.id} value={s.id}>#{s.id} {s.layer} · {s.name} {s.instance} ({s.x}, {s.y})</option>)}
            </select></label>
            <button type="button" className="ghost-button" disabled={!reading || !site} onClick={pair}>加入对照</button>
            <button disabled={!pairs.length || !!reading || !!site}>预览 {pairs.length} 项</button>
          </fieldset>
        </form>
        {pairs.map(p => {
          const target = sites.find(s => s.id === p.site_id)!;
          const row = records.find(r => r.source_row_id === p.parsed_record_id)!;
          return <div className="mp-row" key={p.parsed_record_id}>
            <span>序号 {p.record_index} · 记录 #{p.parsed_record_id} · {row.metric_name} {row.numeric_value} {row.unit || preview?.unit || "单位未知"}</span>
            <strong>→ #{target.id} {target.layer} {target.name} {target.instance} ({target.x}, {target.y})</strong>
            {!preview && <button className="ghost-button" type="button" onClick={() => setPairs(pairs.filter(v => v !== p))}>移除</button>}
          </div>;
        })}
        {preview && <div className="mp-row">
          <strong>仅提交以上 {pairs.length} 项 · {operator.trim() || "请先填写操作人"}</strong>
          <button type="button" className="ghost-button" disabled={busy} onClick={() => setPreview(undefined)}>返回核对</button>
          <button type="button" disabled={busy || !operator.trim()} onClick={() => void submit()}>确认并提交</button>
        </div>}
      </>}
  </details>;
}

function MeasurementList({ data, sampleId, operator }: Props & { data: Measurements }) {
  const [params, setParams] = useSearchParams();
  const source = params.get("origin") || "";
  const name = params.get("metric");
  const batch = params.get("parsed_data_id");
  const focus = params.get("parsed_record_id");
  const start = params.get("since"), end = params.get("until");
  function apply(values: Record<string,string>) {
    const next = new URLSearchParams(params);
    for (const [key, value] of Object.entries(values)) {
      if (value) next.set(key, value);
      else next.delete(key);
    }
    setParams(next, {replace:true});
  }
  const [bin, setBin] = useState<number>();
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);
  const { counts, items } = data;
  const groups = new Map(items.map(m => [metricKey(m), m]));
  const metric = name ? JSON.stringify([name, params.get("unit") || ""]) : "";
  const group = groups.get(metric);
  const rows = items.filter(m => {
    const measured = Date.parse(m.measured_at);
    return (!source || source === m.source) && (!batch || String(m.parsed_data_id) === batch)
      && (!name || (m.metric_name === name && (!params.has("unit") || m.unit === params.get("unit"))))
      && (!start || measured >= Date.parse(start)) && (!end || measured < Date.parse(end));
  });
  const bins = group ? binsFor(rows) : [];
  const largest = Math.max(1, ...bins.map(b => b.items.length));
  const selected = bin === undefined ? undefined : bins[bin];
  const displayed = selected?.items ?? rows;
  const filters = { since:start, until:end, parsed_data_id:batch, parsed_record_id:focus,
    source: source || null, metric_name: group?.metric_name ?? null, unit: group?.unit ?? null,
    interval: selected && { min: selected.min, max: selected.max, include_max: selected.closed }
  };
  async function download(row: Measurement) {
    if (!row.input_file_id || !row.raw_data_id || pending) return;
    setError(""); setPending(true);
    try {
      const detail = await getRawDataDetail(row.raw_data_id);
      const file = detail.files?.find(f => f.id === row.input_file_id);
      if (!file || detail.sample_id !== sampleId) throw new Error("原件或样品归属已变化，请刷新核对。");
      await downloadRawDataFile(file.id, file.original_filename);
    } catch (err) { setError(errorText(err)); }
    finally { setPending(false); }
  }
  if (!items.length) return <p>当前样品暂无数值记录。</p>;
  return <>
    <p>全样品 {counts.total} 条 · 手录或导入 {counts.manual} · 解析 {counts.parsed} · 未知单位 {counts.unit_unknown}</p>
    <div className="mp-fields">
      <label>记录来源<select value={source} onChange={e => { apply({origin:e.target.value}); setBin(undefined); }}>
        <option value="">全部来源</option><option value="manual">手录或导入</option><option value="parsed">解析</option>
      </select></label>
      <label>指标与单位<select value={metric} onChange={e => { const next = groups.get(e.target.value);
        apply({metric: next?.metric_name ?? "",unit: next?.unit ?? "",parsed_record_id:"",parsed_data_id:""}); setBin(undefined); }}>
        <option value="">全部 · 选定一项查看分布</option>
        {[...groups].map(([key, row]) => <option key={key} value={key}>{row.metric_name} · {row.unit || "单位未知"}</option>)}
      </select></label>
      <button type="button" disabled={!displayed.length} onClick={() => exportRows(sampleId, filters, displayed)}>导出筛选结果 · {displayed.length} 条</button>
    </div>
    {!!bins.length && <section>
      <strong>{group?.metric_name} · {group?.unit || "单位未知"} · {rows.length} 条记录</strong>
      <p>横轴按数值等宽分组，左闭右开，末组含上界。高度为条数，点击查看组内明细。未知单位仅供核对。</p>
      <div className="mp-bars">
        {bins.map((b, i) => <button type="button" key={i} title={`[${b.min}, ${b.max}${b.closed ? "]" : ")"} · ${b.items.length} 条`}
          aria-pressed={bin === i} onClick={() => setBin(bin === i ? undefined : i)}>
          {b.items.length}<span style={{ height: (100 * b.items.length / largest) + "px" }} />
          <small>{Number(b.min.toPrecision(5))}</small>
        </button>)}
      </div>
      <div className="mp-row">
        <span>上界 {bins[bins.length - 1].max} {group?.unit}</span>
        {selected && <button type="button" className="ghost-button" onClick={() => setBin(undefined)}>取消区间 [{selected.min}, {selected.max}{selected.closed ? "]" : ")"}</button>}
      </div>
    </section>}
    {batch && <section className="panel">
      <h4>批次 #{batch} · 原始序号曲线</h4>
      <ReadingCurve data={rows} focus={focus} select={id=>apply({parsed_record_id:String(id)})} />
    </section>}
    {error && <p role="alert">{error}</p>}
    {!displayed.length ? <p>当前筛选无记录。</p> : <div className="table-wrap mp-table">
      <table><thead><tr><th>来源</th><th>指标</th><th>原值</th><th>实测时间</th><th>批次 / 解析版本</th><th>原始序号</th><th>原件</th></tr></thead>
        <tbody>{displayed.map(row => <tr key={identity(row)} className={row.source==="parsed" && String(row.source_row_id)===focus ? "selected-row" : ""}>
          <td>{sourceName[row.entry_source]} #{row.source_row_id}</td><td>{row.metric_name}</td>
          <td>{row.numeric_value} {row.unit || "单位未知"}</td><td>{row.measured_at || "待补"}</td>
          <td>{row.parsed_data_id ? `#${row.parsed_data_id} · ${row.parser_version || "版本待核对"}` : "—"}</td>
          <td>{row.parsed_data_id ? <button className="ghost-button" onClick={()=>apply({
            parsed_data_id:String(row.parsed_data_id), parsed_record_id:String(row.source_row_id),
            metric:row.metric_name,unit:row.unit,origin:"parsed"})}>{row.record_index ?? "曲线"}</button> : "—"}</td>
          <td>{row.source === "manual" ? "无文件引用" : row.input_file_id
            ? <button type="button" className="ghost-button" disabled={pending} onClick={() => void download(row)}>下载 #{row.input_file_id}</button>
            : "来源待核验"}</td>
        </tr>)}</tbody>
      </table>
    </div>}
    {group && source !== "manual" && <Sequence key={metric + source} sampleId={sampleId} operator={operator} rows={rows} />}
  </>;
}

function SampleMeasurements({ sampleId, operator }: Props) {
  const [data, setData] = useState<Measurements>();
  const [error, setError] = useState("");
  const [reload, setReload] = useState(0);
  useEffect(() => {
    let active = true;
    apiClient.get<Measurements>("/api/measurements", { sample_id: sampleId }).then(result => {
      if (!active) return;
      if (result.items.some(m => m.sample_id !== sampleId) || result.counts.total !== result.items.length) {
        setError("记录范围或总数不符，请刷新核对。");
      } else setData(result);
    }).catch(err => { if (active) setError(errorText(err)); });
    return () => { active = false; };
  }, [sampleId, reload]);
  return <section className="mp-panel">
    <div className="mp-row">
      <strong>测量记录 · 样品 #{sampleId}</strong>
      <button type="button" className="ghost-button" disabled={!data && !error} onClick={() => {
        setData(undefined); setError(""); setReload(v => v + 1);
      }}>刷新</button>
    </div>
    {error ? <p role="alert">{error}</p> : data ? <MeasurementList data={data} sampleId={sampleId} operator={operator} /> : <p>加载测量记录…</p>}
  </section>;
}

export function MeasurementPanel(props: Props) {
  return <SampleMeasurements key={props.sampleId} {...props} />;
}

function ReadingCurve({data,focus,select}:{data:Measurement[]; focus:string|null; select:(id:number)=>void}) {
  const rows = data.filter(r=>r.record_index != null).sort((a,b)=>Number(a.record_index)-Number(b.record_index));
  if (!rows.length || new Set(rows.map(metricKey)).size!==1) return <p>请选择单一指标与单位，且需有原始序号。</p>;
  const low = rows.reduce((v,r)=>Math.min(v,r.numeric_value),Infinity);
  const high = rows.reduce((v,r)=>Math.max(v,r.numeric_value),-Infinity);
  const x = (r:Measurement)=>20+760*(Number(r.record_index)-Number(rows[0].record_index)) /
    (Number(rows[rows.length-1].record_index)-Number(rows[0].record_index) || 1);
  const y = (r:Measurement)=>150-130*(r.numeric_value-low)/(high-low || 1);
  const point = rows.find(r=>String(r.source_row_id)===focus);
  return <>
    <p>{rows[0].metric_name} · {low} 到 {high} {rows[0].unit || "单位未知"} · 仅连接相邻序号，缺值留空</p>
    <svg viewBox="0 0 800 172" width="100%" aria-label="按原始序号绘制的测量值">
      {rows.map((r,i)=> <g key={r.source_row_id}>
        {i>0 && Number(r.record_index)===Number(rows[i-1].record_index)+1 && <line x1={x(rows[i-1])} y1={y(rows[i-1])} x2={x(r)} y2={y(r)} stroke="#70b6ac"/>}
        <circle cx={x(r)} cy={y(r)} r={r===point?6:3} fill={r===point?"#ae4a0b":"#0f766e"}
          style={{cursor:"pointer"}} onClick={()=>select(r.source_row_id)}><title>{r.record_index} · {r.numeric_value}</title></circle>
      </g>)}
    </svg>
    {point && <strong>序号 {point.record_index} · 数值 {point.numeric_value} · 原件 #{point.input_file_id || "待核实"}</strong>}
  </>;
}

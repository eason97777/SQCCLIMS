import { useEffect, useState, type FormEvent } from "react";
import { useSearchParams } from "react-router-dom";
import { apiClient } from "../api/apiClient";
import type { Sample } from "../types/sample";
import { getSampleDisplayLabel } from "../utils/sampleFields";
import "./ReportPanel.css";

const sources = {
  manual: "手录与导入数值", observation: "已确认表征", parsed: "已核验解析测量", chip: "Chip 联合分析",
};
const counts: Record<string, string> = {
  candidates: "候选", selected: "选测", unknown: "选测未知", attempted: "尝试",
  valid: "有有效结果", included: "入选", wafers: "已知晶圆", sources: "独立来源",
};
const scopeLabels: Record<string, string> = {
  chip: "单颗", site: "测点", die: "Die", wafer: "整片", region: "区域", witness: "见证片",
};
const filters: Record<string, string> = {
  scope: "范围未选", incomplete: "数值或单位待核验", conditions: "指标或单位不符",
  self: "同一测试不能作为独立证据", time: "时序不符或待核对", step: "工步不适用",
};
const reasons: Record<string, string> = {
  unselected: "未选测", unable: "无法测量", missing: "无匹配结果", no_valid_result: "无有效结果",
  stale: "来源已重解析，须重新确认", not_chosen: "本次已指定其他轮次", invalid: "本轮无有效值",
  position_missing: "原片位置待确认", fab_unverified: "工艺方法或单位不可比", channel_ref: "通道依据待核对",
  choose_result: "需指定复测结果", fab_missing: "缺少工艺参数", fab_ambiguous: "工艺参数有多个候选",
  inline_missing: "缺少 Inline", inline_ambiguous: "Inline 有多个候选",
  offline_missing: "缺少 Offline", offline_ambiguous: "Offline 有多个候选",
};
function reasonText(code: string) {
  const [kind, issue] = code.split("_");
  return reasons[code] ?? (filters[issue] ? kind + " · " + filters[issue] : code);
}
const statuses: Record<string, string> = {
  valid: "有效", failed: "失败", invalid: "无效", unknown: "未知",
};

type Criteria = {
  metric_definition_id?: number; metric_definition?: {definition:string;revision:number};
  sample_ids: number[]; question: string; source: keyof typeof sources; metric_name: string; unit: string;
  since: string; until: string; design: string; condition_key: string; channel: string; device_id: string;
  fab_parameter: string; fab_method_id: string; fab_unit: string; required_kinds: string[]; evidence_metric: string; evidence_unit: string;
  inline_metric: string; inline_unit: string; offline_metric: string; offline_unit: string;
  scopes: string[]; require_position: boolean; revision_reason: string;
  selected_results: Record<string, number>; previous_id: number | null;
};
type Evidence = {
  kind?: string; scope?: string; source_key?: string; source_sample_id?: number; observed_at?: string;
  metric?: string; unit?: string; value: number | null; mapping_ref?: string; revision?: number;
  characterization_file_id?: number; input_file_id?: number; parsed_data_id?: number;
  record_index?: number; parser_version?: string; locator_json?: string; site_id?: number;
  map_version?: string; layer?: string; step_id?: number; sample_step_id?: number;
};
type RecordRow = Evidence & {
  sample_id: number; key: string; included: boolean; reasons?: string[]; measured_at?: string;
  chip?: { id: number; chip_uid: string; wafer_uid: string; die_code: string };
  result_id?: number; candidates?: {
    id: number; run_uid: string; status: string; invalid_reason: string; value: number | null;
    exclusion?: string; channel_ref?: string; operator?: string;
    test_data_id?: number; parsed_record_id?: number; input_file_id?: number; parsed_data_id?: number;
    unit: string; performance_file_id?: number; source_row: number; tested_at: string;
    parser_version: string; sha256: string; conditions_json: string; quality_status: string;
  }[];
  evidence?: Evidence[];
  uncertain_steps?: { name: string; id?: number; sample_step_id?: number }[];
  steps?: { name: string; method_id?: number; fab_match?: boolean; id?: number; sample_step_id?: number; performed_at: string; parameters_json: string }[];
};
type Entry = { id: number; operator: string; question: string; created_at: string; input_digest: string };
type Snapshot = Entry & {
  request: Criteria; result: {
    version: string; counts: Record<string, number>; rows: RecordRow[];
    samples: { id: number; sample_display_code: string; sample_uid: string;
      stats: { count: number; min: number; max: number; mean: number; median: number } | null }[];
    sample_changes?: { added: number[]; removed: number[]; retained: number[] }; rule_changes?: string[];
    added: string[]; removed: string[]; changed: string[];
  };
};
type Props = { sampleId: number; operator: string; samples: Sample[] };
const blank: Criteria = {
  sample_ids: [], question: "", source: "manual", metric_name: "", unit: "", since: "", until: "",
  design: "", condition_key: "", channel: "", device_id: "", fab_parameter: "", fab_method_id: "", fab_unit: "", required_kinds: [],
  require_position: false, scopes: ["chip"], revision_reason: "",
  inline_metric: "", inline_unit: "", offline_metric: "", offline_unit: "",
  evidence_metric: "", evidence_unit: "", selected_results: {}, previous_id: null,
};

function exportSnapshot(report: Snapshot) {
  const a = document.createElement("a");
  const url = URL.createObjectURL(new Blob([JSON.stringify(report, null, 2)], { type: "application/json" }));
  a.href = url;
  a.download = `research-${report.id}.json`;
  a.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 0);
}

type Download = (path: string, name: string) => Promise<void>;

function Provenance({ item, download }: { item: Evidence; download: Download }) {
  return <div>
    {item.kind && <span>{item.kind} · {scopeLabels[item.scope ?? ""] ?? item.scope} · {item.metric} {item.value ?? "无数值"} {item.unit} · </span>}
    {item.source_key && <span>来源样品 #{item.source_sample_id} · {item.source_key} · 版本 {item.revision}</span>}
    {item.parsed_data_id && <span>解析批次 #{item.parsed_data_id} · 行 {item.record_index} · {item.parser_version}</span>}
    {item.site_id && <span> · 测点 #{item.site_id} · {item.map_version} / {item.layer}</span>}
    {item.step_id && <span> · 工步 #{item.step_id}</span>}
    {item.sample_step_id && <span> · MES #{item.sample_step_id}</span>}
    {item.observed_at && <span> · {item.observed_at}</span>}
    {item.locator_json && item.locator_json !== "{}" && <small>定位 {item.locator_json}</small>}
    {item.characterization_file_id && <button type="button" className="ghost-button"
      onClick={() => void download(`/api/characterization-files/${item.characterization_file_id}/download`, `image-${item.characterization_file_id}`)}>下载表征原件</button>}
    {item.input_file_id && <button type="button" className="ghost-button"
      onClick={() => void download(`/api/raw-data-files/${item.input_file_id}/download`, `raw-${item.input_file_id}`)}>下载解析原件</button>}
    {item.mapping_ref && <small>依据 {item.mapping_ref}</small>}
  </div>;
}

function Distribution({ report, active, onSelect }: {
  report: Snapshot; active?: number; onSelect: (index?: number) => void;
}) {
  const { samples, rows } = report.result;
  const groups = new Map<number, number[]>();
  let lo = Infinity;
  let hi = -Infinity;
  for (const row of rows) {
    if (!row.included || row.value === null) continue;
    if (!groups.has(row.sample_id)) groups.set(row.sample_id, []);
    groups.get(row.sample_id)?.push(row.value);
    lo = Math.min(lo, row.value);
    hi = Math.max(hi, row.value);
  }
  const size = hi > lo ? 10 : 1;
  const width = (hi - lo) / size;
  const fmt = (v: number) => Number(v.toPrecision(6));
  return <>
    <h4>样品分布 · {report.request.metric_name}（{report.request.unit}）</h4>
    {groups.size > 0 && <p>横轴 {fmt(lo)} 至 {fmt(hi)}，共 {size} 个等宽区间。柱高为该样品入选值的占比，末区间含上限。</p>}
    {active !== undefined && <button type="button" className="ghost-button" onClick={() => onSelect()}>
      显示全部记录 · 当前区间 {fmt(lo + width * active)} 至 {fmt(lo + width * (active + 1))}
    </button>}
    <div className="report-distributions">
      {samples.map((s) => {
        const bins = Array<number>(size).fill(0);
        const values = groups.get(s.id) ?? [];
        for (const v of values) bins[width ? Math.min(size - 1, Math.floor((v - lo) / width)) : 0]++;
        return <article key={s.id}>
          <strong>{s.sample_display_code}</strong><small>#{s.id} · {s.sample_uid}</small>
          {s.stats ? <>
            <div className="report-bars" aria-label="入选值分布">
              {bins.map((n, i) => <button type="button" key={i} aria-pressed={i === active} disabled={!n}
                onClick={() => onSelect(i === active ? undefined : i)}
                title={`${fmt(lo + width * i)} 至 ${fmt(lo + width * (i + 1))} · ${n} 项`}>
                <span style={{ height: `${100 * n / values.length}%` }} />{n}
              </button>)}
            </div>
            <div>入选 {s.stats.count} · 均值 {fmt(s.stats.mean)} · 中位数 {fmt(s.stats.median)}</div>
            <small>范围 {fmt(s.stats.min)} 至 {fmt(s.stats.max)}</small>
          </> : <p>暂无符合条件的数值</p>}
        </article>;
      })}
    </div>
  </>;
}

function SnapshotView({ report, reuse }: { report: Snapshot; reuse: () => void }) {
  const { request: q, result } = report;
  const [active, setActive] = useState<number>();
  const selectedRows = result.rows.filter(r => r.included && r.value !== null);
  const lo = selectedRows.reduce((v, row) => Math.min(v, row.value!), Infinity);
  const hi = selectedRows.reduce((v, row) => Math.max(v, row.value!), -Infinity);
  const displayed = active === undefined ? result.rows : selectedRows.filter(row =>
    (hi === lo ? 0 : Math.min(9, Math.floor((row.value! - lo) / ((hi - lo) / 10)))) === active);
  const [fileError, setFileError] = useState("");
  async function download(path: string, name: string) {
    setFileError("");
    try {
      await apiClient.downloadFile(path, name);
    } catch (err) {
      setFileError(err instanceof Error ? err.message : "无法取回原件");
    }
  }

  return <section className="panel">
    <div className="report-actions">
      <h3>快照 #{report.id} · {report.question}</h3>
      <button type="button" onClick={reuse}>复用条件并对照</button>
      <button type="button" className="ghost-button" onClick={() => exportSnapshot(report)}>导出完整快照</button>
    </div>
    <small>{report.operator} · {report.created_at} · {result.version} · 摘要 {report.input_digest}</small>
    <div>{sources[q.source]} · {q.metric_name}（{q.unit}） · {q.since || "不限起点"} 至 {q.until || "不限截止"}</div>
    {q.metric_definition && <p>定义 v{q.metric_definition.revision} · {q.metric_definition.definition}</p>}
    {q.source === "chip" && <div>
      设计 {q.design} · 通道 {q.channel} · 器件 {q.device_id || "未指定器件的记录"} · 条件 {q.condition_key}
      <small>工艺参数 {q.fab_parameter || "不限"} {q.fab_unit} · 方法版本 {q.fab_method_id || "不限"} · 必需表征 {q.required_kinds.join("、") || "无"} {q.evidence_metric} {q.evidence_unit}</small>
    </div>}
    {q.source === "chip" && <small>位置 {q.require_position ? "须核对晶圆和 Die" : "不限"} · 证据范围 {q.scopes?.map(k => scopeLabels[k]).join("、") ?? "按旧版条件"}
      {q.required_kinds.includes("inline") && ` · Inline ${q.inline_metric || "不限指标"} ${q.inline_unit || ""}`}
      {q.required_kinds.includes("offline") && ` · Offline ${q.offline_metric || "不限指标"} ${q.offline_unit || ""}`}
    </small>}
    {q.previous_id && <details open>
      <summary>相对快照 #{q.previous_id} · 新增 {result.added.length} · 移除 {result.removed.length} · 变化 {result.changed.length}</summary>
      {result.sample_changes && <p>样品范围 · 新增 {result.sample_changes.added.join("、") || "无"} · 移除 {result.sample_changes.removed.join("、") || "无"} · 保留 {result.sample_changes.retained.join("、") || "无"}</p>}
      {result.rule_changes && <p>条件差异 {result.rule_changes.join("、") || "无"} · 依据 {q.revision_reason || "复用已有范围"}</p>}
      <small>样品 ID / 来源键</small>
      {result.added.length > 0 && <p>新增 {result.added.join("、")}</p>}
      {result.removed.length > 0 && <p>移除 {result.removed.join("、")}</p>}
      {result.changed.length > 0 && <p>变化 {result.changed.join("、")}</p>}
    </details>}
    <div className="report-counts">{Object.entries(result.counts).map(([key, n]) => (
      <div key={key}>{counts[key] ?? key}<strong>{n}</strong></div>
    ))}</div>
    <p>{q.source === "chip" ? "按 Chip 计数，选测含无法测量，独立来源按入选表征去重。"
      : "按匹配记录计数，独立来源按来源键去重。"}结果仅描述本次范围，不外推整片或推断因果。</p>
    <Distribution report={report} active={active} onSelect={setActive} />
    <h4>参与记录与排除依据 · {displayed.length} 条</h4>
    {fileError && <p role="alert">{fileError}</p>}
    {!displayed.length ? <p>暂无匹配记录</p> : <div className="table-wrap">
      <table><thead><tr><th>样品 / 来源</th><th>数值</th><th>入选依据</th><th>明细</th></tr></thead>
        <tbody>{displayed.map((row) => <tr key={`${row.sample_id}/${row.key}`}>
          <td>#{row.sample_id} / {row.key}
            {row.chip && <small>{row.chip.chip_uid} · {row.chip.wafer_uid || "晶圆待补"} / {row.chip.die_code || "位置待补"}</small>}
          </td>
          <td>{row.value ?? "—"} {q.unit}</td>
          <td>{row.included ? "符合条件" : row.reasons?.map(reasonText).join("、")}
            {row.chip && row.result_id && <small>{q.selected_results[row.chip.id] ? "指定" : "唯一有效"}结果 #{row.result_id}</small>}
          </td>
          <td><details>
            <summary>{row.chip ? `${row.candidates?.length} 条结果 · 工步及表征` : "查看来源"}</summary>
            {row.measured_at && <small>{row.measured_at}</small>}
            <Provenance item={row} download={download} />
            {row.candidates?.map((c) => <div key={c.id} className="report-detail">
              <strong>结果 #{c.id} · {c.run_uid} · {c.value ?? "—"} {c.unit}</strong> · {statuses[c.status] ?? c.status} {c.invalid_reason} {c.quality_status}
              <small>{c.tested_at} · {c.conditions_json}</small>
              <small>{c.exclusion && reasonText(c.exclusion)} · {c.operator || "录入人待补"} · 通道依据 {c.channel_ref || "待补"}</small>
              {c.test_data_id && <small>手录或批量记录 #{c.test_data_id}</small>}
              {c.parsed_record_id && <small>解析批次 #{c.parsed_data_id || "待复核"} · 记录 #{c.parsed_record_id}</small>}
              {(c.performance_file_id || c.input_file_id) && <>
                <small>原件 #{c.performance_file_id || c.input_file_id} · 第 {c.source_row} 行 · {c.parser_version} · {c.sha256}</small>
                <button type="button" className="ghost-button" onClick={() => void download(
                  c.performance_file_id ? `/api/performance-files/${c.performance_file_id}/download` : `/api/raw-data-files/${c.input_file_id}/download`,
                  `test-${c.performance_file_id || c.input_file_id}`)}>下载测试原件</button>
              </>}
            </div>)}
            {row.steps?.map((s) => <div className="report-detail" key={s.id ?? `mes-${s.sample_step_id}`}>
              {s.id ? `工步 #${s.id}` : `MES #${s.sample_step_id}`} · {s.name} · {s.performed_at}
              <small>{s.fab_match && "本次采用 · "}{s.method_id && `定义 #${s.method_id} · `}{s.parameters_json}</small>
            </div>)}
            {row.uncertain_steps?.map(s => <small key={s.id ?? `mes-${s.sample_step_id}`}>未计入 · 实际时序待核对 · {s.name}</small>)}
            {row.evidence?.map((e, i) => <Provenance key={i} item={e} download={download} />)}
          </details></td>
        </tr>)}</tbody>
      </table>
    </div>}
  </section>;
}

export function ReportPanel(props: Props) {
  const [params] = useSearchParams();
  return <ReportWorkspace {...props} params={params} key={props.sampleId + "/" + params.toString()} />;
}

function ReportWorkspace({ sampleId, operator, samples, params }: Props & { params: URLSearchParams }) {
  const requested = params.has("sample_ids") ? params.get("sample_ids")!.split(",") : [String(sampleId)];
  const invalidScope = requested.some(id => !samples.some(s => String(s.id) === id));
  const requestedReport = params.get("report_id");
  const [draft, setDraft] = useState<Criteria>({ ...blank,
    sample_ids: invalidScope ? [] : [...new Set(requested.map(Number))],
    metric_name: params.get("metric") || "", unit: params.get("unit") || "",
    since: params.get("since") || "", until: params.get("until") || "",
  });
  const [search, setSearch] = useState("");
  const [picks, setPicks] = useState("");
  const [entries, setEntries] = useState<Entry[]>([]);
  const [report, setReport] = useState<Snapshot>();
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");
  const [metrics, setMetrics] = useState<{id:number;name:string;unit:string;definition:string;revision:number}[]>([]);
  useEffect(()=>{
    let active=true;
    apiClient.get<{metrics:typeof metrics}>("/api/research-history",{sample_id:sampleId})
      .then(data=>{if(active)setMetrics(data.metrics);}).catch(err=>{if(active)setError(err.message);});
    return ()=>{active=false;};
  },[sampleId]);
  const chips = draft.source === "chip";

  useEffect(() => {
    let active = true;
    apiClient.get<Entry[]>("/api/research-reports").then(async (items) => {
      if (!active) return;
      setEntries(items);
      if (requestedReport !== null) {
        const entry = items.find(item => String(item.id) === requestedReport);
        if (!entry) throw new Error("找不到此报告，请重新选择。");
        const saved = await apiClient.get<Snapshot>(`/api/research-reports/${entry.id}`);
        if (active) setReport(saved);
      }
    }).catch((err) => {
      if (active) setError(err instanceof Error ? err.message : "获取历史失败");
    }).finally(() => { if (active) setBusy(false); });
    return () => { active = false; };
  }, [requestedReport]);

  function reuse() {
    if (!report) return;
    const q = report.request;
    setDraft({ ...blank, ...q, previous_id: report.id, revision_reason: "",
      inline_metric: q.inline_metric ?? q.evidence_metric, inline_unit: q.inline_unit ?? q.evidence_unit,
      offline_metric: q.offline_metric ?? q.evidence_metric, offline_unit: q.offline_unit ?? q.evidence_unit,
      evidence_metric: "", evidence_unit: "",
    });
    setPicks(Object.entries(report.request.selected_results).map(([chip, id]) => `${chip}/${id}`).join(", "));
    setSearch("");
    setError("");
  }

  async function load(id: number) {
    if (!id || busy) return;
    setReport(undefined);
    setBusy(true);
    setError("");
    try {
      setReport(await apiClient.get<Snapshot>(`/api/research-reports/${id}`));
    } catch (err) {
      setError(err instanceof Error ? err.message : "读取快照失败");
    } finally {
      setBusy(false);
    }
  }

  async function create(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (busy) return;
    setError("");
    setBusy(true);
    try {
      const selected: Record<string, number> = {};
      if (chips && picks.trim()) {
        for (const pair of picks.trim().split(/[，,\s]+/)) {
          if (!/^[1-9]\d*\/[1-9]\d*$/.test(pair)) throw new Error("每组请填写 Chip ID / 结果 ID，如 1/8, 2/9");
          const [chip, result] = pair.split("/");
          if (selected[chip] || !Number.isSafeInteger(Number(result))) throw new Error("请核对重复 Chip 或结果编号");
          selected[chip] = Number(result);
        }
      }
      const payload = { ...draft, operator, selected_results: selected,
        scopes: draft.required_kinds.length ? draft.scopes : ["chip"],
      };
      const saved = await apiClient.postJson<Snapshot, typeof payload>("/api/research-reports", payload);
      setReport(saved);
      setEntries((prev) => [saved, ...prev]);
    } catch (err) {
      setError(err instanceof Error ? err.message : "生成报告失败");
    } finally {
      setBusy(false);
    }
  }

  function field(key: keyof Criteria, label: string, required = false, placeholder = "") {
    return <label>{label}{required && " *"}
      <input value={String(draft[key])} required={required} placeholder={placeholder}
        onChange={(e) => setDraft({ ...draft, [key]: e.target.value })} />
    </label>;
  }
  const filtered = samples.filter((s) => getSampleDisplayLabel(s).toLowerCase().includes(search.trim().toLowerCase()));

  return <div className="report-panel">
    <section className="panel">
      <div className="report-actions">
        <h3>阶段比较与联合分析</h3>
        <select aria-label="查看历史报告" value={report?.id ?? ""} disabled={busy} onChange={(e) => void load(Number(e.target.value))}>
          <option value="" disabled>查看历史报告（{entries.length}）</option>
          {entries.map((entry) => <option key={entry.id} value={entry.id}>
            #{entry.id} · {entry.question} · {entry.operator} · {entry.created_at}
          </option>)}
        </select>
      </div>
      <form onSubmit={create}>
        <div className="report-fields">
          {field("question", "研究问题", true)}
          <label>分析来源<select value={draft.source} onChange={(e) => {
            setDraft({ ...draft, source: e.target.value as Criteria["source"], required_kinds: [], fab_parameter: "", fab_method_id: "", fab_unit: "",
              design: "", condition_key: "", channel: "", device_id: "", evidence_metric: "", evidence_unit: "",
              require_position: false, scopes: ["chip"], inline_metric: "", inline_unit: "", offline_metric: "", offline_unit: "" });
            setPicks("");
          }}>
            {Object.entries(sources).map(([key, name]) => <option value={key} key={key}>{name}</option>)}
          </select></label>
        </div>
        <div className="report-actions">
          <strong>已选 {draft.sample_ids.length} 个样品</strong>
          <input type="search" placeholder="筛选项目、样品或 UID" value={search} onChange={(e) => setSearch(e.target.value)} />
          <button type="button" className="ghost-button" onClick={() => {
            setDraft({ ...draft, sample_ids: [] }); setPicks("");
          }}>清空选择</button>
        </div>
        {invalidScope && !draft.sample_ids.length && <p role="alert">传入范围有失效样品，请重新明确选择。</p>}
        <div className="report-choices">{filtered.map((s) => <label key={s.id}>
          <input type="checkbox" checked={draft.sample_ids.includes(s.id)} onChange={(e) => {
            setDraft({ ...draft, sample_ids: e.target.checked ? [...draft.sample_ids, s.id] : draft.sample_ids.filter((id) => id !== s.id) });
          }} />#{s.id} · {getSampleDisplayLabel(s)}
        </label>)}
          {!filtered.length && <span>没有匹配项，筛选不改变已选范围。</span>}
        </div>
        <div className="report-fields">
          <label>指标定义<select value={draft.metric_definition_id ?? ""} onChange={e=>{
            const metric=metrics.find(m=>String(m.id)===e.target.value);
            setDraft({...draft,metric_definition_id:metric?.id,metric_definition:undefined,
              metric_name:metric?.name??draft.metric_name,unit:metric?.unit??draft.unit});
          }}>
            <option value="">手动指定指标与单位</option>
            {metrics.map(m=><option key={m.id} value={m.id}>{m.name} · {m.unit} · v{m.revision} · {m.definition}</option>)}
          </select></label>
          {field("metric_name", "指标", true)}
          {field("unit", "单位", true, "无量纲填 1")}
          {field("since", "开始时间（含）", false, "2026-01-01T00:00:00Z")}
          {field("until", "截止时间（不含）", false, "2026-02-01T00:00:00Z")}
        </div>
        <p>限定时间时排除时间待补或不含时区的记录。解析值须在测量定位或表征中确认单位及依据。</p>
        {chips && <>
          <div className="report-fields">
            {field("design", "设计版本", true)}{field("condition_key", "测试条件键", true)}
            {field("channel", "通道", true)}{field("device_id", "器件编号", false, "空值仅匹配未指定器件")}
            {field("fab_parameter", "必需工艺参数", false, "留空不限定工艺")}
            {field("fab_method_id", "方法版本 ID", false, "指定同一模板版本")}
            {field("fab_unit", "工艺参数单位", false, "限定相同单位")}
          </div>
          <p>单样品只填参数名时仅检查是否存在。多样品比较工艺参数须限定同一方法版本和单位。</p>
          <div className="report-choices"><label>
            <input type="checkbox" checked={draft.require_position}
              onChange={e => setDraft({ ...draft, require_position: e.target.checked })} />
            只纳入已确认原片及 Die 的对象
          </label></div>
          <div className="report-choices">必需表征
            {["inline", "offline"].map((kind) => <label key={kind}>
              <input type="checkbox" checked={draft.required_kinds.includes(kind)}
                onChange={(e) => setDraft({ ...draft, required_kinds: e.target.checked
                  ? [...draft.required_kinds, kind] : draft.required_kinds.filter((k) => k !== kind) })} />
              {kind === "inline" ? "Inline" : "Offline"}
            </label>)}
          </div>
          {draft.required_kinds.includes("inline") && <div className="report-fields">
            {field("inline_metric", "Inline 指标")}{field("inline_unit", "Inline 单位")}
          </div>}
          {draft.required_kinds.includes("offline") && <div className="report-fields">
            {field("offline_metric", "Offline 指标")}{field("offline_unit", "Offline 单位")}
          </div>}
          {!!draft.required_kinds.length && <div className="report-choices">允许的证据范围
            {Object.entries(scopeLabels).map(([key, label]) => <label key={key}>
              <input type="checkbox" checked={draft.scopes.includes(key)}
                onChange={e => setDraft({ ...draft, scopes: e.target.checked
                  ? [...draft.scopes, key] : draft.scopes.filter(scope => scope !== key) })} />
              {label}
            </label>)}
          </div>}
          <label>指定复测结果（Chip ID/结果 ID）
            <input value={picks} placeholder="例如 1/8, 2/9" onChange={(e) => setPicks(e.target.value)} />
          </label>
          <p>有多个有效结果时须明确选择。可先生成快照查看候选，再复用条件指定结果。</p>
        </>}
        {draft.previous_id && field("revision_reason", "复核或变更依据", false, "记录本次复核的原因")}
        <div className="report-actions">
          <button type="submit" disabled={busy || !operator.trim() || !draft.sample_ids.length}>
            {busy ? "处理中…" : "生成独立快照"}</button>
          {!operator.trim() && <span>生成报告需填写操作人</span>}
          {draft.previous_id && <button type="button" className="ghost-button" onClick={() => setDraft({ ...draft, previous_id: null })}>
            取消与 #{draft.previous_id} 对照</button>}
        </div>
      </form>
      {error && <p role="alert">{error}</p>}
    </section>
    {report && <SnapshotView key={report.id} report={report} reuse={reuse} />}
  </div>;
}

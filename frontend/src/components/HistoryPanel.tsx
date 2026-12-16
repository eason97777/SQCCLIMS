import type { Sample } from "../types/sample";
import { Link, useSearchParams } from "react-router-dom";
import { useEffect, useState } from "react";
import { apiClient } from "../api/apiClient";
import "./HistoryPanel.css";

const endpoint = "/api/research-history";
const profileLabels = {
  purpose: "研究目的", owner: "项目负责人", physical_uid: "实物编号", origin: "来源及对照依据",
  aliases: "历史别名", design: "设计版本", group_name: "实验组", batch_ref: "实验批次",
};
const kinds = { unknown: "待确认", wafer: "整片", piece: "切片", chip: "单颗 Chip" };
type Profile = Record<keyof typeof profileLabels, string> & {
  kind: keyof typeof kinds; revision: number; reason: string; operator: string; created_at: string;
};
type Parameter = { value: number | string; unit: string };
type DraftParameter = Parameter & { name: string; numeric: boolean };
type Operation = {
  name: string; instruction: string; parameters: Record<string, Parameter | string | number>;
  method_id?: number | null; chip_id?: number | null;
};
type Method = Operation & { id: number; revision: number };
type Step = Operation & { id: number; performed_at: string; operator: string; reason: string };
type Plan = { revision: number; operator: string; reason: string; created_at: string; steps: Operation[] };
type Chip = { id: number; chip_uid: string };
type MesStep = { id: number; step_name: string; layer_name: string; performed_at: string;
  status: string; record_id?: number; chip_ids: number[]; details_json?: string };
type Revision = { id:number; revision:number; operator:string; created_at:string; reason:string };
type Relation = Revision & { sample_id:number; related_id:number; relation:string; state:string };
type Metric = Revision & {name:string;unit:string;definition:string};
type History = {
  metrics: Metric[]; relations: Relation[];
  project: { sample_code: string; purpose?: string; owner?: string; samples: {
    id: number; sample_display_code: string; status: string; physical_uid?: string; design?: string; group_name?: string;
  }[] };
  profiles: Profile[]; methods: Method[]; plans: Plan[]; chips: Chip[];
  steps: Step[]; undated_steps: Step[];
  runs: { id: number; chip_id: number; chip_uid: string; run_uid: string; tested_at: string; status: string }[];
  mes_steps: MesStep[]; undated_mes: MesStep[];
};
type Props = { sampleId: number; operator: string };
type Save = (action: string, fields: object) => Promise<boolean>;

function time(value: string) {
  return value ? new Date(value).toLocaleString("zh-CN", { hour12: false }) : "时间待补";
}

function parameters(op: Operation) {
  return Object.entries(op.parameters).map(([name, entry]) => ({
    name, ...(typeof entry === "object" && entry !== null ? entry : { value: entry, unit: "" }),
  }));
}

function describe(op: Operation, chips: Chip[]) {
  const target = op.chip_id ? chips.find(c => c.id === op.chip_id)?.chip_uid ?? `Chip #${op.chip_id}` : "样品共同";
  return [op.name, target, op.instruction, ...parameters(op).map(p => `${p.name} ${p.value} ${p.unit || ""}`)]
    .filter(Boolean).join(" · ");
}

function ProfileForm({ data, save }: { data: History; save: Save }) {
  const { project, profiles } = data;
  const profile = profiles[0];
  return <details className="panel">
    <summary>项目 {project.sample_code} · {project.owner || "负责人待补"} · {project.samples.length} 个样品</summary>
    <p>{project.purpose || "研究目的待补"}</p>
    {project.samples.map(s => <div key={s.id} className="rh-line">
      <strong>{s.sample_display_code}</strong>{[s.physical_uid, s.design, s.group_name, s.status].filter(Boolean).join(" · ")}
    </div>)}
    <form key={profile?.revision ?? 0} onSubmit={event => {
      event.preventDefault();
      void save("profile", { ...Object.fromEntries(new FormData(event.currentTarget)), expected_revision: profile?.revision ?? 0 });
    }}>
      <h4>当前样品档案</h4>
      <div className="rh-grid">
        <label>实物类型<select name="kind" defaultValue={profile?.kind || "unknown"}>
          {Object.entries(kinds).map(([kind, label]) => <option value={kind} key={kind}>{label}</option>)}
        </select></label>
        {(Object.keys(profileLabels) as (keyof typeof profileLabels)[]).map(key => (
          <label key={key}>{profileLabels[key]}<input name={key}
            defaultValue={key === "owner" || key === "purpose" ? project[key] || "" : profile?.[key] || ""} /></label>
        ))}
        <label>变更原因<input name="reason" required={!!profile} /></label>
      </div>
      <button type="submit">保存档案版本</button>
    </form>
    {profiles.map(p => <p key={p.revision}>v{p.revision} · {time(p.created_at)} · {p.operator} · {kinds[p.kind]} · {
      [p.physical_uid, p.aliases, p.design, p.group_name, p.origin, p.purpose, p.owner, p.reason].filter(Boolean).join(" · ")
    }</p>)}
  </details>;
}

function OperationEditor({ data, save }: { data: History; save: Save }) {
  const [methodId, setMethodId] = useState("");
  const [target, setTarget] = useState("");
  const [name, setName] = useState("");
  const [instruction, setInstruction] = useState("");
  const [fields, setFields] = useState<DraftParameter[]>([]);
  const [at, setAt] = useState("");
  const [reason, setReason] = useState("");
  const [uid, setUid] = useState(() => crypto.getRandomValues(new Uint32Array(4)).join("-"));
  const keys = fields.map(field => field.name.trim());
  const invalid = keys.includes("") || new Set(keys).size !== keys.length;
  const invalidNumber = fields.some(f => f.numeric && (String(f.value).trim() === "" || !Number.isFinite(Number(f.value))));
  const op = {
    name, instruction, method_id: Number(methodId) || null, chip_id: Number(target) || null,
    parameters: Object.fromEntries(fields.map(f => [f.name.trim(), { value: f.numeric ? Number(f.value) : f.value, unit: f.unit.trim() }])),
  };
  const ready = !!name.trim() && !!instruction.trim() && !invalid && !invalidNumber;

  function load(item?: Operation) {
    setName(item?.name || "");
    setInstruction(item?.instruction || "");
    setMethodId(String(item?.method_id ?? ""));
    setTarget(item ? String(item.chip_id ?? "shared") : "");
    setFields(item ? parameters(item).map(p => ({ ...p, numeric: typeof p.value === "number" })) : []);
    setReason("");
    setAt("");
  }

  async function record() {
    if (await save("step", { ...op, reason, performed_at: at ? new Date(at).toISOString() : "", request_uid: uid })) {
      setUid(crypto.getRandomValues(new Uint32Array(4)).join("-"));
      load();
    }
  }

  return <section className="panel">
    <h3>补录已完成工步</h3>
    <p>用于补录计划外的实际操作。编排、执行和返工请使用上方样品 Flow。</p>
    <div className="rh-grid">
      <label>复用方法<select value={methodId} onChange={e => {
        const method = data.methods.find(m => m.id === Number(e.target.value));
        load(method && { ...method, method_id: method.id });
        setTarget("");
      }}>
        <option value="">自定义</option>
        {data.methods.map(m => <option key={m.id} value={m.id}>#{m.id} · {m.name} · v{m.revision}</option>)}
      </select></label>
      <label>工步名称<input value={name} onChange={e => { setName(e.target.value); setMethodId(""); }} /></label>
      <label>操作说明<input value={instruction} onChange={e => { setMethodId(""); setInstruction(e.target.value); }} /></label>
    </div>
    {fields.map((field, index) => <div className="rh-line" key={index}>
      {(["name", "value", "unit"] as const).map((key, i) => {
        const label = ["参数名", "值或文本", "单位"][i];
        return <input key={key} aria-label={`${label} ${index + 1}`} placeholder={label} value={field[key]}
          type={key === "value" && field.numeric ? "number" : "text"} step="any"
          onChange={e => { if (key !== "value") setMethodId(""); setFields(fields.map((f, j) => j === index ? { ...f, [key]: e.target.value } : f)); }} />;
      })}
      <select aria-label={`参数类型 ${index + 1}`} value={field.numeric ? "number" : "text"}
        onChange={e => { setMethodId(""); setFields(fields.map((f, j) => j === index ? { ...f, numeric: e.target.value === "number" } : f)); }}>
        <option value="number">数值</option><option value="text">文本</option>
      </select>
      <button className="ghost-button" onClick={() => { setMethodId(""); setFields(fields.filter((_, j) => j !== index)); }}>移除</button>
    </div>)}
    {invalidNumber && <p role="alert">请补充数值或切换为文本。</p>}
    {invalid && <p role="alert">参数名不能为空或重复。</p>}
    <div className="rh-line">
      <button className="ghost-button" onClick={() => { setMethodId(""); setFields([...fields, { name: "", value: "", unit: "", numeric: true }]); }}>＋ 参数</button>
    </div>
    <div className="rh-grid">
      <label>作用对象<select value={target} onChange={e => setTarget(e.target.value)}>
        <option value="">请选择</option><option value="shared">样品共同</option>
        {data.chips.map(c => <option key={c.id} value={c.id}>仅 {c.chip_uid}</option>)}
      </select></label>
      <label>实际发生时间（本地，可留空）<input type="datetime-local" step="1" value={at} onChange={e => setAt(e.target.value)} /></label>
      <label>实做说明或依据<input value={reason} onChange={e => setReason(e.target.value)} /></label>
    </div>
    <div className="rh-line">
      <button disabled={!ready || !target} onClick={() => void record()}>确认实际参数并登记</button>
      <button className="ghost-button" onClick={() => load()}>清空输入</button>
    </div>
    <details><summary>计划变更记录（{data.plans.length}）</summary>
      {data.plans.map(p => <p key={p.revision}>v{p.revision} · {p.operator} · {time(p.created_at)} · {p.reason}<br />
        {p.steps.map(step => describe(step, data.chips)).join(" → ") || "无后续工步"}</p>)}
    </details>
  </section>;
}

function Timeline({ sampleId, data }: { sampleId: number; data: History }) {
  const [params] = useSearchParams();
  const requested = params.get("run_id") || "";
  const chip = params.get("chip_id") || "";
  const invalid = requested && !data.runs.some(r => String(r.id) === requested && (!chip || String(r.chip_id) === chip));
  const [filter, setFilter] = useState({ chip, at: "", step: "", run: requested });
  const run = data.runs.find(item => String(item.id) === filter.run);
  const at = run?.tested_at || (filter.at ? new Date(filter.at).toISOString() : "");
  const [response, setResponse] = useState<{ filter: typeof filter; history?: History; error?: string }>();
  const scoped = filter.chip || at || filter.step;
  const view = !scoped ? data : filter === response?.filter ? response.history : undefined;

  useEffect(() => {
    if (!scoped) return;
    let active = true;
    apiClient.get<History>(endpoint, {
      sample_id: sampleId, chip_id: filter.chip, at, step_id: filter.step.startsWith("M") ? "" : filter.step,
      sample_step_id: filter.step.startsWith("M") ? filter.step.slice(1) : "",
    }).then(history => {
      if (active) setResponse({ filter, history });
    }).catch(err => {
      if (active) setResponse({ filter, error: err.message });
    });
    return () => { active = false; };
  }, [sampleId, filter, at, scoped]);

  if (invalid) return <p role="alert">该轮次与所选实物不符，请清除筛选。</p>;
  return <section className="panel">
    <h3>实际履历与测试回查</h3>
    <div className="rh-grid">
      <label>作用范围<select value={filter.chip} onChange={e => setFilter({ chip: e.target.value, step: "", at: "", run: "" })}>
        <option value="">全部对象</option>
        {data.chips.map(c => <option key={c.id} value={c.id}>{c.chip_uid} 与共同履历</option>)}
      </select></label>
      <label>测试轮次<select value={filter.run} onChange={e => {
        const item = data.runs.find(r => String(r.id) === e.target.value);
        setFilter({ run: e.target.value, chip: item ? String(item.chip_id) : "", at: "", step: "" });
      }}>
        <option value="">按轮次回查</option>
        {data.runs.map(r => <option key={r.id} value={r.id}>{r.chip_uid} · {r.run_uid} · {time(r.tested_at)}</option>)}
      </select></label>
      <label>早于本地时点<input type="datetime-local" step="1" value={filter.at}
        onChange={e => setFilter({ ...filter, run: "", step: "", at: e.target.value })} /></label>
      <label>工步反查后续轮次<select value={filter.step}
        onChange={e => setFilter({ chip: "", at: "", run: "", step: e.target.value })}>
        <option value="">全部工步</option>
        {data.mes_steps.filter(s => s.record_id).map(s => <option key={"M"+s.id} value={"M"+s.id}>M{s.id} · {s.step_name} · {time(s.performed_at)}</option>)}
        {data.steps.map(s => <option key={s.id} value={s.id}>#{s.id} · {s.name} · {time(s.performed_at)}</option>)}
      </select></label>
    </div>
    {at && <p>仅列出 {time(at)} 前已发生的工步。时间相同或未知的工步单列待核。</p>}
    {!view ? <p>{response?.filter === filter ? response.error : "查询中…"}</p> : <>
      {filter.step && <p>涉及的 Chip · {view.chips.map(c => c.chip_uid).join("、") || "暂无记录"}</p>}
      {!filter.step.startsWith("M") && [...view.steps, ...view.undated_steps].map(s => <div key={s.id} className="rh-line">
        <strong>R{s.id} · {view.undated_steps.includes(s) && "先后待核 · "}{time(s.performed_at)}</strong>
        <span>{describe(s, data.chips)} · {s.operator} {s.reason}</span>
        <Link to={`/research?sample_id=${sampleId}&tab=spatial&step=R${s.id}`}>查看表征</Link>
      </div>)}
      {(!filter.step || filter.step.startsWith("M")) && [...view.mes_steps, ...view.undated_mes].map(m =>
        <div className="rh-line" key={m.id}>
          <strong>M{m.id} · {m.layer_name} · {m.step_name}</strong>
          <span>{m.chip_ids.length ? data.chips.filter(c=>m.chip_ids.includes(c.id)).map(c=>c.chip_uid).join("、") : "样品共同"}
            · {m.status} {m.record_id && (view.undated_mes.includes(m) ? "先后待核" : time(m.performed_at))}</span>
          {m.record_id && <Link to={`/research?sample_id=${sampleId}&tab=spatial&step=M${m.id}`}>表征与原件</Link>}
        </div>)}
      <h4>{filter.step ? "工步后的测试" : "范围内测试"}（{view.runs.length}）</h4>
      {view.runs.map(r => <p key={r.id}>{time(r.tested_at)} · {r.chip_uid} · {r.run_uid} · {r.status}</p>)}
    </>}
  </section>;
}

export function HistoryPanel({ sampleId, operator, samples }: Props & {samples: Sample[]}) {
  const [scopeParams] = useSearchParams();
  const [data, setData] = useState<History>();
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [refresh, setRefresh] = useState(0);
  useEffect(() => {
    let active = true;
    apiClient.get<History>(endpoint, { sample_id: sampleId }).then(history => {
      if (active) setData(history);
    }).catch(err => {
      if (active) setError(err.message);
    });
    return () => { active = false; };
  }, [sampleId, refresh]);

  async function save(action: string, fields: object) {
    if (busy || !data) return false;
    setMessage("");
    setError("");
    if (!operator.trim()) {
      setError("请先填写操作人。");
      return false;
    }
    setBusy(true);
    try {
      if (action === "relation" || action === "metric") {
        await apiClient.postJson(endpoint, { ...fields, action, sample_id:sampleId, operator });
        setRefresh(v=>v+1);
        setMessage("新版本已保存");
        return true;
      }
      const row = await apiClient.postJson<Step | Profile | Method | Plan, object>(endpoint,
        { ...fields, action, sample_id: sampleId, operator });
      // Apply only the acknowledged write. Other drafts retain their own revision base.
      if ("kind" in row) {
        const samples = data.project.samples.map(s => s.id === sampleId ? { ...s, physical_uid: row.physical_uid, design: row.design, group_name: row.group_name } : s);
        setData({ ...data, profiles: [row, ...data.profiles], project: {
          ...data.project, purpose: row.purpose || data.project.purpose, owner: row.owner || data.project.owner, samples,
        } });
      } else if ("steps" in row) {
        setData({ ...data, plans: [row, ...data.plans] });
      } else if ("revision" in row) {
        setData({ ...data, methods: [row, ...data.methods] });
      } else if (row.performed_at) {
        const steps = [...data.steps, row].sort((a, b) => a.performed_at.localeCompare(b.performed_at));
        setData({ ...data, steps });
      } else {
        setData({ ...data, undated_steps: [...data.undated_steps, row] });
      }
      setMessage("已保存，操作人已记录。");
      return true;
    } catch (err) {
      setError(err instanceof Error ? err.message : "保存失败");
      return false;
    } finally {
      setBusy(false);
    }
  }

  return <div className="rh-history">
    <div className="rh-line">
      {error ? <span role="alert">{error}</span> : <span role="status">{busy ? "保存中…" : data ? message : "正在加载履历…"}</span>}
      <button className="ghost-button" disabled={busy} onClick={() => {
        if (data && !window.confirm("刷新会清空未保存的草稿，是否继续？")) return;
        setData(undefined);
        setMessage("");
        setError("");
        setRefresh(v => v + 1);
      }}>刷新履历</button>
    </div>
    {data && <fieldset disabled={busy}>
      <section className="panel rh-line">
        <Link to={`/process-records?sample_id=${sampleId}`}>工艺库与样品 Flow</Link>
        <Link to={`/process-records?sample_id=${sampleId}&tab=run`}>执行当前工步</Link>
      </section>
      <ProfileForm data={data} save={save} />
      <details className="panel"><summary>关联实物与历史对照</summary>
        <form className="rh-grid" onSubmit={async e=>{
          e.preventDefault();
          const form=e.currentTarget;
          const input=Object.fromEntries(new FormData(form));
          const id=Number(input.related_id);
          const old=data.relations.find(r=>r.sample_id===id || r.related_id===id);
          if (await save("relation",{...input,expected_revision:old?.revision ?? 0})) form.reset();
        }}>
          <label>另一实物<select name="related_id" required><option value="">请选择</option>
            {samples.filter(s=>s.id!==sampleId).map(s=><option key={s.id} value={s.id}>{s.sample_display_code} · {s.sample_uid}</option>)}</select></label>
          <label>关系说明<input name="relation" required placeholder="如本样品切自另一实物" /></label>
          <label>状态<select name="state"><option value="confirmed">确认</option><option value="withdrawn">撤回</option></select></label>
          <label>核对依据<input name="reason" required /></label><button>保存关系版本</button>
        </form>
        {data.relations.map(r=><p key={r.id}>
          <Link to={`/research?sample_id=${r.sample_id===sampleId?r.related_id:r.sample_id}`}>#{r.sample_id} → #{r.related_id}</Link>
          {" "}v{r.revision} · {r.state==="withdrawn"?"已撤回":"确认"} · {r.relation} · {r.reason} · {r.operator} · {time(r.created_at)}
        </p>)}
      </details>
      <details className="panel"><summary>指标定义与版本</summary>
        <form className="rh-grid" onSubmit={async e=>{
          e.preventDefault();
          const form=e.currentTarget;
          const input=Object.fromEntries(new FormData(form));
          const old=data.metrics.find(r=>r.name===String(input.name).trim() && r.unit===String(input.unit).trim());
          if (await save("metric",{...input,expected_revision:old?.revision ?? 0})) form.reset();
        }}>
          <label>指标名<input name="name" required /></label><label>单位<input name="unit" required /></label>
          <label>定义<input name="definition" required /></label><label>版本依据<input name="reason" required /></label>
          <button>保存指标版本</button>
        </form>
        {data.metrics.map(m=><p key={m.id}>#{m.id} · {m.name} ({m.unit}) v{m.revision} · {m.definition} · {m.reason} · {m.operator} · {time(m.created_at)}</p>)}
      </details>
      <OperationEditor data={data} save={save} />
      <Timeline key={scopeParams.toString() + "/" + (data.steps.length + data.undated_steps.length)} data={data} sampleId={sampleId} />
    </fieldset>}
  </div>;
}

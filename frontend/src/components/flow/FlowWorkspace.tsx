import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { apiClient } from "../../api/apiClient";
import { getSamples } from "../../api/samplesApi";
import type { Sample } from "../../types/sample";
import type { MesRouteTemplate } from "../../types/mes";
import { getSampleDisplayLabel } from "../../utils/sampleFields";
import { FlowEditor } from "./FlowEditor";
import { message, planned, target } from "./model";
import type { Chip, Context, Flow, FlowStep, Parameters, Renderer, StandardProps } from "./model";
import "./FlowWorkspace.css";

export type { FlowStep, StandardProps } from "./model";

const tabs = [["edit", "编排 Flow"], ["run", "执行工步"], ["history", "履历与变更"]];
const endpoint = "/api/sample-flow";
const dateText = (time: string) => time ? new Date(time).toLocaleString("zh-CN", { hour12: false }) : "时间待补";
function localValue(iso: string) {
  if (!iso) return "";
  const date = new Date(iso);
  return Number.isFinite(date.getTime()) ? new Date(date.getTime() - date.getTimezoneOffset() * 60000).toISOString().slice(0,19) : "";
}

function CustomExecution({step, sample, operator, revision, performedAt, onSaved}: StandardProps) {
  const details = step.record?.details;
  const previous = details?.parameters as Parameters | undefined;
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function save(form: HTMLFormElement, status: "draft" | "submitted") {
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      const fields = new FormData(form);
      const parameters: Parameters = Object.create(null);
      Object.entries(step.parameters).forEach(([name, p], i) => {
        const value = String(fields.get("value-" + i) ?? "").trim();
        if (status === "draft" && !value) return;
        if (!value || (typeof p.value === "number" && !Number.isFinite(Number(value)))) {
          throw new Error("请填写有效的实际值 · " + name);
        }
        parameters[name] = {value: typeof p.value === "number" ? Number(value) : value, unit: p.unit};
      });
      const body = {
        id: step.record?.id, status, sample_id: sample.id, sample_step_id: step.id, stage: step.step_name,
        layer_name: step.layer_name, flow_revision: revision, operator, performed_at: performedAt,
        details: { parameters, notes: fields.get("notes") },
      };
      if (body.id) await apiClient.putJson("/api/process-records", body);
      else await apiClient.postJson("/api/process-records", body);
      onSaved();
    } catch (err) {
      setError(message(err));
    } finally {
      setBusy(false);
    }
  }
  return <form className="panel fw-execution" onSubmit={e => {
    e.preventDefault();
    void save(e.currentTarget, "submitted");
  }}>
    <h3>实际记录</h3>
    <fieldset disabled={busy} className="fw-fieldset">
      {Object.entries(step.parameters).map(([name, p], index) =>
        <label className="fw-result" key={name}>
          <span>{name} <small>计划 {p.value} {p.unit}</small></span>
          <input name={"value-" + index} required type={typeof p.value === "number" ? "number" : "text"}
            step="any" defaultValue={previous?.[name]?.value ?? ""} placeholder="请填写实际值" />
          <span>{p.unit}</span>
        </label>)}
      <label>执行说明与证据编号<textarea name="notes" rows={3} defaultValue={String(details?.notes ?? "")} /></label>
      <div className="fw-row">
        <button type="button" className="ghost-button" disabled={!operator.trim()} onClick={e => {
          if (e.currentTarget.form) void save(e.currentTarget.form, "draft");
        }}>保存草稿</button>
        <button type="submit" disabled={!operator.trim()}>提交并推进</button>
      </div>
      {error && <p role="alert">{error}</p>}
    </fieldset>
  </form>;
}

function Execute({step, data, chips, sample, operator, renderStandard, refresh}: {
  step: FlowStep; data: Flow; renderStandard: Renderer; refresh: () => void;
} & Pick<Context, "chips" | "sample" | "operator">) {
  const [time, setTime] = useState(localValue(step.performed_at));
  const [error, setError] = useState("");
  const [skipping, setSkipping] = useState(false);
  const [note, setNote] = useState("");
  const route = data.route;
  if (!route) return null;
  const index = route.steps.findIndex(s => s.id === step.id);
  const props = { step, sample, performedAt: time ? new Date(time).toISOString() : "", operator,
    revision: data.revision, onSaved: refresh };
  async function skip() {
    if (!route || skipping) return;
    setSkipping(true);
    try {
      await apiClient.postJson(`/api/mes-sample-routes/${route.id}/advance`, {
        action: "skip", operator, note: note.trim(), expected_sample_step_id: step.id, flow_revision: data.revision,
      });
      refresh();
    } catch (err) {
      setError(message(err));
    } finally {
      setSkipping(false);
    }
  }
  return <>
    <section className="panel fw-current">
      <div>
        <small>第 {index + 1} / {route.steps.length} 步 · #{step.id} {step.record && "· 已存草稿"}</small>
        <h3>{step.step_name} · {step.layer_name}</h3>
        <span>{target(step, chips)}{step.method_id && " · 方法 #" + step.method_id}</span>
        {step.instruction && <p>{step.instruction}</p>}
      </div>
      <label>实际操作时间（本地，未知可留空）<input type="datetime-local" step="1" value={time} onChange={e => setTime(e.target.value)} /></label>
      {!step.record && <details><summary>跳过当前步</summary>
        <label>跳过原因<input value={note} onChange={e => setNote(e.target.value)} /></label>
        <button className="ghost-button" disabled={!operator.trim() || !note.trim() || skipping} onClick={() => void skip()}>确认跳过</button>
        {error && <p role="alert">{error}</p>}
      </details>}
    </section>
    {!operator.trim() && <p className="fw-warn">写入前请填写操作人。</p>}
    {step.form_kind === "standard" ? renderStandard(props) : <CustomExecution {...props} />}
  </>;
}

function Details({ value }: { value: unknown }) {
  if (value === null || value === undefined || value === "") return <>—</>;
  if (typeof value !== "object") return <>{String(value)}</>;
  return <dl>{Object.entries(value).map(([k,v]) =>
    <div key={k}><dt>{k === "parameters" ? "实际参数" : k === "notes" ? "说明" : k}</dt><dd><Details value={v} /></dd></div>)}</dl>;
}

function RecordList({data, chips, operator, onSaved, dirty}: {
  data: Flow; chips: Chip[]; operator: string; onSaved: (data: Flow) => void; dirty: boolean;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function backfill(step: FlowStep, form: HTMLFormElement) {
    if (busy || dirty || !operator) return;
    const fields = new FormData(form);
    setBusy(true);
    setError("");
    try {
      onSaved(await apiClient.postJson<Flow, object>(endpoint, {
        sample_id: step.sample_id, sample_step_id: step.id, action: "backfill_time", operator,
        expected_revision: data.revision, reason: fields.get("reason"),
        performed_at: new Date(String(fields.get("actual"))).toISOString(),
      }));
    } catch (e) {
      setError(message(e));
    } finally {
      setBusy(false);
    }
  }
  const past = data.route?.steps.filter(s => ["completed", "skipped"].includes(s.status)) ?? [];
  return <div className="fw-grid">
    <section className="panel fw-history">
      <h3>执行记录 · {past.length}</h3>
      {error && <p role="alert">{error}</p>}
      {!past.length && <p>暂无完成或跳过的工步。</p>}
      {past.map(s => <details key={s.id}>
        <summary>#{s.id} · {s.step_name} / {s.layer_name} · {s.status === "completed" ? "已完成" : "已跳过"}</summary>
        <p>{target(s, chips)} · {s.operator || "操作人待补"} · {s.status === "completed" ? dateText(s.performed_at) : dateText(s.completed_at ?? "")}</p>
        <p>{s.status === "skipped" ? s.note : s.instruction}</p>
        {s.method_id && <p>方法 #{s.method_id}</p>}
        {planned(s.parameters) && <p>计划 · {planned(s.parameters)}</p>}
        {s.status === "completed" && !s.performed_at && <form className="fw-fields" onSubmit={event => {
          event.preventDefault(); void backfill(s, event.currentTarget);
        }}>
          <label>实际时间（本地）<input type="datetime-local" name="actual" step="1" required /></label>
          <label>补录依据<input name="reason" required /></label>
          <button className="ghost-button" disabled={busy || !operator || dirty}>补录时间</button>
          {(!operator || dirty) && <p>补录前请填写操作人并保存编排。</p>}
        </form>}
        {s.status === "completed" && <Link to={`/research?sample_id=${s.sample_id}&tab=spatial&step=M${s.id}`}>查看地图与表征证据 ↗</Link>}
        {s.record && <>
          <strong>记录 #{s.record.id} · {s.record.record_label}</strong>
          <p>{[s.record.substrate_type, s.record.resistance_type, s.record.wafer_thickness].filter(Boolean).join(" · ")}</p>
          <Details value={s.record.details} />
        </>}
      </details>)}
    </section>
    <section className="panel fw-history">
      <h3>路线变更 · {data.revisions.length}</h3>
      {!data.revisions.length && <p>暂无编排变更记录。</p>}
      {data.revisions.map(r => <details key={r.id}>
        <summary>{dateText(r.created_at)} · {r.operator} · {r.reason}</summary>
        {(["before","after"] as const).map(side => <div key={side}>
          <strong>{side === "before" ? "变更前" : "变更后"}</strong>
          <ol>{r.snapshot[side].map(s => <li key={s.id}>#{s.id} · {s.step_name} / {s.layer_name} · {target(s,chips)}
            <small>{s.instruction} {planned(s.parameters)}</small></li>)}</ol>
        </div>)}
      </details>)}
    </section>
  </div>;
}

function SampleFlow({ sample, operator, renderStandard, dirty, onDirty }: {
  sample: Sample; operator: string; renderStandard: Renderer; dirty: boolean; onDirty: (v:boolean) => void;
}) {
  const [params, setParams] = useSearchParams();
  const tab = tabs.find(([key]) => params.get("tab") === key)?.[0] || "edit";
  const [data, setData] = useState<{flow:Flow; context: Pick<Context, "chips"|"plans"|"templates">}>();
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [refresh, setRefresh] = useState(0);
  useEffect(() => {
    let active = true;
    const scope = { sample_id: sample.id };
    Promise.all([
      apiClient.get<Flow>(endpoint, scope),
      apiClient.get<Pick<Context,"chips"|"plans">>("/api/research-history", scope),
      apiClient.get<MesRouteTemplate[]>("/api/mes-route-templates", { status: "active" }),
    ]).then(([flow, history, templates]) => {
      if (active) setData({ flow, context: { chips: history.chips, plans: history.plans, templates } });
    }).catch(err => { if (active) setError(message(err)); });
    return () => { active = false; };
  }, [sample.id, refresh]);

  function switchTab(value: string) {
    const next = new URLSearchParams(params);
    next.set("tab", value);
    setParams(next, {replace: true});
  }
  function reload(saved: boolean) {
    if (dirty && !window.confirm("重新载入会丢弃未保存的编排，继续吗？")) return;
    onDirty(false);
    setData(undefined);
    setError("");
    setNotice(saved ? "已更新工步，正在读取最新路线。" : "");
    setRefresh(n => n + 1);
  }
  const current = data?.flow.route?.steps.find(s => s.status === "active");
  return <>
    <div className="fw-nav">
      {tabs.map(([key,label]) => <button type="button" key={key} aria-pressed={tab === key}
        disabled={key === "run" && dirty} onClick={() => switchTab(key)}>{label}{key === "edit" && dirty ? " *" : ""}</button>)}
      <button type="button" className="ghost-button" onClick={() => reload(false)}>重新载入</button>
    </div>
    {error && <p role="alert">{error}</p>}
    {!error && !data && <p role="status">{notice || "正在读取样品路线…"}</p>}
    {data && <>
      <div hidden={tab !== "edit"}>
        <FlowEditor key={data.flow.revision} sample={sample} operator={operator} {...data.context} flow={data.flow} onDirty={onDirty}
          register={method => setData({...data, flow: {...data.flow, methods: [method,...data.flow.methods]}})}
          onSaved={flow => {
            setData({...data, flow});
            onDirty(false);
            switchTab("run");
          }} />
      </div>
      {tab === "run" && (!dirty && current ? <Execute key={current.id} step={current} data={data.flow}
        operator={operator} chips={data.context.chips} sample={sample} renderStandard={renderStandard} refresh={() => reload(true)} />
        : <div className="panel fw-empty">
          {dirty ? "请先保存编排。" : data.flow.route ? "当前 Flow 已结束，可追加工步或查看执行记录。" : "请先编排样品 Flow。"}
          <button className="ghost-button" onClick={() => switchTab("edit")}>编排 Flow</button>
        </div>)}
      {tab === "history" && <RecordList data={data.flow} chips={data.context.chips} operator={operator}
        dirty={dirty} onSaved={flow => setData({...data, flow})} />}
    </>}
  </>;
}

export function FlowWorkspace({renderStandard}:{renderStandard: Renderer}) {
  const [params, setParams] = useSearchParams();
  const [samples, setSamples] = useState<Sample[]>();
  const [operator, setOperator] = useState("");
  const [dirty, setDirty] = useState(false);
  const [error, setError] = useState("");
  const [filter, setFilter] = useState("");
  const ids = params.getAll("sample_id");
  const sample = ids.length === 1 ? samples?.find(s => String(s.id) === ids[0]) : undefined;
  const options = samples?.filter(s => s.id === sample?.id || getSampleDisplayLabel(s).toLowerCase().includes(filter.trim().toLowerCase()));
  useEffect(() => {
    let active = true;
    getSamples().then(all => { if (active) setSamples(all); })
      .catch(err => { if (active) setError(message(err)); });
    return () => { active = false; };
  }, []);
  useEffect(() => {
    if (!dirty) return;
    function warn(event: BeforeUnloadEvent) { event.preventDefault(); event.returnValue = true; }
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  return <section className="fw">
    <header className="panel fw-scope">
      <label>查找样品<input type="search" value={filter} placeholder="项目、序号或 UID" onChange={e => setFilter(e.target.value)} /></label>
      <label>当前样品<select value={sample?.id ?? ""} onChange={e => {
        if (dirty && !window.confirm("切换样品会丢弃未保存的编排，继续吗？")) return;
        setDirty(false);
        setParams({sample_id:e.target.value});
      }}>
        <option value="" disabled>{!samples ? "读取中…" : options?.length ? "请选择项目与样品" : "暂无匹配样品"}</option>
        {options?.map(s => <option value={s.id} key={s.id}>#{s.id} · {getSampleDisplayLabel(s)}</option>)}
      </select></label>
      <label>操作人<input value={operator} onChange={e => setOperator(e.target.value)} placeholder="写入前填写" /></label>
      {sample && <Link to={`/research?sample_id=${sample.id}`}>研发履历 ↗</Link>}
    </header>
    {error && <p role="alert">{error}</p>}
    {samples && (sample
      ? <SampleFlow key={sample.id} renderStandard={renderStandard} sample={sample} operator={operator.trim()} dirty={dirty} onDirty={setDirty} />
      : <div className="panel fw-empty">{ids.length ? "找不到指定样品，请核对编号。" : "选择样品，查看或编排它的工艺路线。"} <Link to="/samples">样品信息库</Link></div>)}
  </section>;
}

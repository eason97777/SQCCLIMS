import { useState } from "react";
import { apiClient } from "../../api/apiClient";
import type { MesRouteTemplate } from "../../types/mes";
import { PROCESS_STAGES } from "../../utils/processStages";
import { copyStep, message, planned, target } from "./model";
import type { Context, Draft, Flow, Method, Operation, Parameters } from "./model";

type Field = {name: string; value: string; numeric: boolean; unit: string};
type Definition = Omit<Operation, "parameters"> & {fields: Field[]};
type Props = Context & {
  flow: Flow; onSaved: (flow: Flow) => void; register: (method: Method) => void;
  onDirty: (dirty: boolean) => void;
};
const defaults: Definition = {
  step_name: "", instruction: "", form_kind: "custom", fields: [], layer_name: "默认图层", chip_ids: [],
};
const standard = (name: string) => (PROCESS_STAGES as string[]).includes(name);

function values(params: Parameters): Field[] {
  return Object.entries(params).map(([name, item]) => {
    const param = typeof item === "object" && item !== null ? item : { value: item, unit: "" };
    return { name, unit: param.unit ?? "", numeric: typeof param.value === "number", value: String(param.value) };
  });
}

function parameters(fields: Field[]): Parameters {
  if (fields.some(f => !f.name.trim() || !f.value.trim() || (f.numeric && !Number.isFinite(Number(f.value))))) {
    throw new Error("请填写参数名称和有效的计划值。");
  }
  if (new Set(fields.map(f => f.name.trim())).size !== fields.length) throw new Error("参数名不能重复。");
  return Object.fromEntries(fields.map(f => [f.name.trim(), {value: f.numeric ? Number(f.value) : f.value, unit: f.unit.trim()}]));
}

function libraryVersion(methods: Method[], name: string) {
  return methods.reduce((n, m) => m.name === name.trim() ? Math.max(n, m.revision) : n, 0);
}

export function FlowEditor({ sample, operator, chips, templates, plans, flow, onSaved, register, onDirty }: Props) {
  const steps = flow.route?.steps ?? [];
  const closed = steps.filter(s => ["completed", "skipped"].includes(s.status));
  const pending = steps.filter(s => ["active", "pending"].includes(s.status));
  const locked = pending[0]?.record?.status === "draft" ? 1 : 0;
  const [queue, setQueue] = useState<Draft[]>(pending);
  const [form, setForm] = useState<Definition>(defaults);
  const [position, setPosition] = useState<number>();
  const [editing, setEditing] = useState<number>();
  const [scope, setScope] = useState("");
  const [preset, setPreset] = useState("");
  const [methodReason, setMethodReason] = useState("");
  const [reason, setReason] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [keyword, setKeyword] = useState("");
  const custom = form.form_kind === "custom";
  const version = libraryVersion(flow.methods, form.step_name);
  const method = flow.methods.find(m => m.id === form.method_id);
  const dirty = queue.length !== pending.length || queue.some((item, i) => item.id !== pending[i]?.id || !item.id);

  function patch(changes: Partial<Definition>, alterDefinition = false) {
    setForm({ ...form, ...changes, ...(alterDefinition ? { method_id: null } : {}) });
    setError("");
    setNotice("");
  }

  function select(definition: Definition, index?: number) {
    setForm(definition);
    setEditing(index);
    setMethodReason("");
    setScope(definition.chip_ids.length ? "chips" : index !== undefined ? "sample" : "");
    setError("");
    setNotice("");
  }

  function change(items: Draft[]) {
    setQueue(items);
    onDirty(items.length !== pending.length || items.some((item, i) => !item.id || item.id !== pending[i]?.id));
    setEditing(undefined);
    setPosition(undefined);
    setError("");
    setNotice("");
  }

  function insert(items: Operation[]) {
    const index = editing ?? position ?? queue.length;
    const next = [...queue];
    next.splice(index, editing === undefined ? 0 : 1, ...items);
    change(next);
    setNotice(`已${editing === undefined ? "加入" : "替换"} ${items.length} 步。请保存 Flow 后执行。`);
  }

  function move(index: number, delta: number) {
    const next = [...queue];
    next.splice(index + delta, 0, ...next.splice(index, 1));
    change(next);
  }

  async function perform(fn: () => Promise<void>) {
    if (busy) return;
    setBusy(true);
    setNotice("");
    setError("");
    try {
      await fn();
    } catch (e) {
      setError(message(e));
    } finally {
      setBusy(false);
    }
  }

  function applyDefinition(saveMethod: boolean) {
    void perform(async () => {
      const { fields, ...data } = form;
      const step = { ...data, step_name: data.step_name.trim(), layer_name: data.layer_name.trim(),
        instruction: data.instruction.trim(), parameters: parameters(fields) };
      if (!step.step_name || (custom && !step.instruction)) throw new Error("请填写工步名称与操作说明。");
      if (saveMethod) {
        if (!operator.trim()) throw new Error("保存到工艺库前请填写操作人。");
        if (version && !methodReason.trim()) throw new Error("已有同名工艺，请填写版本变更原因。");
        const saved = await apiClient.postJson<Method, object>("/api/research-history", {
          action: "method", operator, sample_id: sample.id, expected_revision: version, reason: methodReason.trim(),
          name: step.step_name, instruction: step.instruction, parameters: step.parameters,
        });
        register(saved);
        setMethodReason("");
        setForm({...form, method_id: saved.id});
        setKeyword("");
        setNotice(`已保存到工艺库 · ${saved.name} v${saved.revision}。点击下方按钮加入当前样品。`);
        return;
      }
      if (!step.layer_name) throw new Error("请填写工艺层或沿用默认图层。");
      if (!scope || (scope === "chips" && !step.chip_ids.length)) throw new Error("请明确工步作用对象。");
      insert([step]);
    });
  }

  function importPlan() {
    void perform(async () => {
      if (preset.startsWith("plan:")) {
        const plan = plans.find(p => String(p.revision) === preset.slice(5));
        if (!plan?.steps.length) throw new Error("该计划没有工步。");
        insert(plan.steps.map(p => ({
          step_name: p.name, form_kind: "custom", instruction: p.instruction || p.name, layer_name: "默认图层",
          chip_ids: p.chip_id ? [p.chip_id] : [], method_id: p.method_id, parameters: parameters(values(p.parameters)),
        })));
      } else {
        const template = await apiClient.get<MesRouteTemplate>("/api/mes-route-templates/" + preset);
        const items = template.layers.flatMap(layer => layer.steps.map(s => ({
          step_name: s.step_name, layer_name: layer.layer_name, instruction: s.default_instruction || s.step_name,
          form_kind: standard(s.step_name) ? "standard" as const : "custom" as const, chip_ids: [], parameters: {},
        })));
        if (!items.length) throw new Error("该模板没有工步。");
        insert(items);
      }
    });
  }

  function commit() {
    void perform(async () => {
      if (!operator.trim() || !reason.trim()) throw new Error("请填写操作人与编排原因。");
      if (!queue.length && !window.confirm("将移除该样品的全部未执行工步，已完成履历保留。确认保存？")) return;
      const saved = await apiClient.postJson<Flow, object>("/api/sample-flow", {
        sample_id: sample.id, operator, reason, expected_revision: flow.revision,
        steps: queue.map(s => s.id ? { id: s.id } : copyStep(s)),
      });
      onSaved(saved);
    });
  }

  function editField(i: number, field: Partial<Field>) {
    const fields = form.fields.map((old, at) => i === at ? {...old, ...field} : old);
    patch({fields}, !("value" in field));
  }

  const matches = (name: string) => name.toLowerCase().includes(keyword.trim().toLowerCase());
  const standards = PROCESS_STAGES.filter(matches);
  const methods = flow.methods.filter(m => matches(m.name));
  return <fieldset className="fw-fieldset" disabled={busy}>
    <div className="fw-grid">
      <section className="panel fw-library">
        <div className="fw-row"><h3>工艺库 <small>Instance</small></h3>
          <button type="button" onClick={() => select(defaults)}>＋ 新建工艺</button></div>
        {!!flow.invalid_method_ids?.length && <p role="alert">方法 #{flow.invalid_method_ids.join("、#")} 的历史参数待核对，请另建有效版本。</p>}
        <input type="search" aria-label="搜索工艺库" placeholder="按工艺名查找标准表单和自定义方法" value={keyword} onChange={e => setKeyword(e.target.value)} />
        <div className="fw-options">
          {standards.map(name => <button key={name} type="button" aria-pressed={!custom && form.step_name === name}
            onClick={() => select({...defaults, form_kind: "standard", step_name: name})}>{name}</button>)}
          {methods.map(m => <button key={m.id} type="button" aria-pressed={form.method_id === m.id}
            onClick={() => select({...defaults, step_name: m.name, fields: values(m.parameters),
              instruction: m.instruction, method_id: m.id})}>{m.name} · v{m.revision}</button>)}
          {!methods.length && !standards.length && <span>未找到同名工艺，可新建。</span>}
        </div>

        <div className="fw-row"><strong>{editing !== undefined ? `修改第 ${closed.length + editing + 1} 步`
          : method ? `方法 #${method.id} · v${method.revision}` : custom ? "自定义工艺" : "标准专用表单"}</strong>
          {editing !== undefined && <button className="ghost-button" onClick={() => select(defaults)}>取消修改</button>}</div>
        <div className="fw-fields">
          <label>工步名称<input value={form.step_name} readOnly={!custom} placeholder="输入新工艺名称" onChange={e => patch({step_name: e.target.value}, true)} /></label>
          <label>工艺层<input value={form.layer_name} onChange={e => patch({layer_name: e.target.value})} /></label>
          <label className="fw-wide">操作说明{!custom && "（选填）"}<input value={form.instruction} onChange={e => patch({instruction: e.target.value}, true)} /></label>
          <label className="fw-wide">作用对象<select value={scope} onChange={e => {
            setScope(e.target.value); patch({chip_ids: []});
          }}>
            <option value="">请选择样品共同或单独 Chip</option>
            <option value="sample">样品共同</option>
            <option value="chips" disabled={!chips.length}>指定 Chip（{chips.length}）</option>
          </select></label>
        </div>
        {scope === "chips" && <div className="fw-options">{chips.map(c =>
          <label key={c.id}><input type="checkbox" checked={form.chip_ids.includes(c.id)} onChange={e =>
            patch({chip_ids: e.target.checked ? [...form.chip_ids, c.id] : form.chip_ids.filter(id => id !== c.id)})} />{c.chip_uid}</label>)}</div>}
        {custom ? <>
          {form.fields.map((field, i) => <div key={i} className="fw-param">
            <input aria-label={`参数名 ${i+1}`} placeholder="参数名" value={field.name} onChange={e => editField(i, {name: e.target.value})} />
            <select aria-label={`类型 ${i+1}`} value={field.numeric ? "number" : "text"} onChange={e => editField(i, {numeric: e.target.value === "number", value: ""})}>
              <option value="number">数值</option><option value="text">文本</option>
            </select>
            <input aria-label={`计划值 ${i+1}`} placeholder="计划值" type={field.numeric ? "number" : "text"} step="any" value={field.value} onChange={e => editField(i, {value: e.target.value})} />
            <input aria-label={`单位 ${i+1}`} placeholder="单位" value={field.unit} onChange={e => editField(i, {unit: e.target.value})} />
            <button className="ghost-button" aria-label={`移除参数 ${i+1}`} onClick={() => patch({fields: form.fields.filter((_, at) => at !== i)}, true)}>×</button>
          </div>)}
          {version > 0 && <label>版本变更原因（另存时必填）<input value={methodReason}
            onChange={e => setMethodReason(e.target.value)} /></label>}
          <div className="fw-row">
            <button className="ghost-button" onClick={() => patch({fields: [...form.fields, {name: "", numeric: true, value: "", unit: ""}]}, true)}>＋ 添加参数</button>
            <button className="ghost-button" onClick={() => applyDefinition(true)}>{version ? `另存为 v${version + 1}` : "保存到工艺库"}</button>
          </div>
        </> : <p>执行时填写{form.step_name}专用表单。这里的工艺层用于区分重复工步。</p>}
        <div className="fw-row">
          {editing === undefined && <select aria-label="插入位置" value={position ?? ""} onChange={e => setPosition(e.target.value ? Number(e.target.value) : undefined)}>
            <option value="">追加至末尾</option>
            {queue.map((item,i) => i >= locked && <option key={i} value={i}>插入第 {closed.length + i + 1} 步之前 · {item.step_name}</option>)}
          </select>}
          <button onClick={() => applyDefinition(false)}>{editing === undefined ? "加入 Flow →" : "替换此步"}</button>
        </div>
      </section>

      <section className="panel fw-sequence">
        <div className="fw-row"><h3>样品 Flow <small>· {closed.length + queue.length} 步</small></h3>
          {dirty && <span className="fw-warn">尚未保存</span>}</div>
        {(templates.length > 0 || plans.length > 0) && <div className="fw-row">
          <select aria-label="路线模板或历史计划" value={preset} onChange={e => setPreset(e.target.value)}>
            <option value="">从路线模板或历史计划开始</option>
            {templates.map(t => <option value={t.id} key={t.id}>{t.project_code} · {t.route_name} {t.version}</option>)}
            {plans.map(p => <option key={p.revision} value={"plan:" + p.revision}>旧研发计划 v{p.revision} · {p.steps.length} 步</option>)}
          </select>
          <button className="ghost-button" disabled={!preset || editing !== undefined} onClick={importPlan}>追加到 Flow</button>
        </div>}
        {locked > 0 && <p>当前工步已有草稿，排序和移除只适用于后续工步。</p>}
        <ol className="fw-list">
          {closed.map(item => <li key={"s"+item.id} className="fw-closed">
            <div><strong>{item.step_name}</strong> · {item.layer_name} · {item.status === "completed" ? "已完成" : "已跳过"}
              <small>{target(item, chips)}</small></div>
            <button className="ghost-button" onClick={() => change([...queue, copyStep(item)])}>返工</button>
          </li>)}
          {queue.map((item, i) => <li key={i} className={i === 0 ? "fw-next" : ""}>
            <div>
              <strong>{item.step_name}</strong> · {item.layer_name}
              <small>{target(item, chips)}{item.method_id ? " · 方法 #" + item.method_id : ""}{!i && " · 下一步"}</small>
              {item.instruction && <p>{item.instruction}</p>}
              {planned(item.parameters) && <small>计划 · {planned(item.parameters)}</small>}
            </div>
            <div className="fw-tools">
              <button className="ghost-button" disabled={i <= locked} onClick={() => move(i,-1)}>上移</button>
              <button className="ghost-button" disabled={i < locked || i === queue.length - 1} onClick={() => move(i,1)}>下移</button>
              <button className="ghost-button" disabled={i < locked} onClick={() => select({...copyStep(item), fields: values(item.parameters)},i)}>修改</button>
              <button className="ghost-button" onClick={() => change([...queue.slice(0,i+1), copyStep(item), ...queue.slice(i+1)])}>重复</button>
              <button className="ghost-button" disabled={i < locked} onClick={() => change(queue.filter((_, j) => i !== j))}>移除</button>
            </div>
          </li>)}
        </ol>
        {!queue.length && <p className="fw-empty">暂无待执行工步。可从工艺库加入工步，或追加整条路线模板。</p>}
        <label>编排原因<input placeholder="记录新增、重排或返工依据" value={reason} onChange={e => setReason(e.target.value)} /></label>
        <div className="fw-row">
          <button className="ghost-button" disabled={!dirty} onClick={() => { change(pending); setReason(""); }}>撤销编排</button>
          <button disabled={!dirty} onClick={commit}>{busy ? "处理中…" : "保存 Flow"}</button>
        </div>
        {notice && <p role="status">{notice}</p>}
        {error && <p role="alert">{error}</p>}
      </section>
    </div>
  </fieldset>;
}

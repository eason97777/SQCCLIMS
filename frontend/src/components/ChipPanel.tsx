import { useEffect, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { apiClient } from "../api/apiClient";
import { getPerformanceDatasetFiles, getPerformanceDatasets } from "../api/performanceApi";
import type { PerformanceDataset, PerformanceDatasetFile } from "../types/performance";
import "./ChipPanel.css";

const selection = { unknown: "状态未知", unselected: "未选测", selected: "已选测", unable: "无法测量" };
const status = { unknown: "状态未知", valid: "有效", invalid: "无效", failed: "测试失败" };
type Scope = { sampleId: number; operator: string };
type Chip = {
  id: number; sample_id: number; chip_uid: string; design: string;
  wafer_uid: string; die_code: string; mapping_ref: string; package_uid: string;
  selection: keyof typeof selection; reason: string; operator: string; revision: number;
  revisions: { revision: number; previous: Chip; operator: string; reason: string; created_at: string }[];
};
type Measurement = {
  operator?: string; run_uid: string; condition_key: string; channel: string; device_id: string;
  tested_at: string; metric: string; value: number | null; unit: string;
  status: keyof typeof status; invalid_reason: string; quality_status: string; source_row: number;
};
type Result = Measurement & {
  id: number; chip_id: number; conditions: object; performance_file_id: number;
  relative_path: string; original_filename: string; sha256: string; parser_version: string;
};
type Preview = {
  sha256: string; rows_total: number; ready: number; duplicate: number;
  errors: { row: number; message: string }[];
  items: (Measurement & { chip_uid: string; duplicate: boolean })[];
};

function message(error: unknown) {
  return error instanceof Error ? error.message : "操作失败，请重试";
}

function Download({ id, name }: { id: number; name: string }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function download() {
    setBusy(true);
    setError("");
    try {
      await apiClient.downloadFile(`/api/performance-files/${id}/download`, name);
    } catch (err) {
      setError(message(err));
    } finally {
      setBusy(false);
    }
  }
  return <>
    <button type="button" className="ghost-button" disabled={busy} onClick={download}>
      {busy ? "下载中…" : "下载原件"}
    </button>
    {error && <span role="alert">{error}</span>}
  </>;
}

function Results({ chip }: { chip: Chip }) {
  const [rows, setRows] = useState<Result[]>();
  const [error, setError] = useState("");
  useEffect(() => {
    let active = true;
    apiClient.get<Result[]>(`/api/chips/${chip.id}/results`).then((data) => {
      if (!active) return;
      if (data.some((r) => r.chip_id !== chip.id)) setError("返回结果与所选 Chip 不一致，请核对。");
      else setRows(data);
    }).catch((err) => { if (active) setError(message(err)); });
    return () => { active = false; };
  }, [chip.id]);
  if (error) return <p role="alert">{error}</p>;
  if (!rows) return <p>正在读取轮次…</p>;
  if (!rows.length) return <p>暂无测试结果</p>;
  return <div className="table-wrap">
    <table>
      <thead><tr><th>结果 ID</th><th>轮次 / 采集时间</th><th>器件 / 通道</th><th>指标</th>
        <th>状态 / 质量</th><th>测试条件</th><th>来源</th></tr></thead>
      <tbody>{rows.map((row) => <tr key={row.id}>
        <td>#{row.id}</td>
        <td>{row.run_uid}<small>{row.tested_at}</small></td>
        <td>{row.device_id || "未指定器件"} / {row.channel}</td>
        <td>{row.metric}<small>{row.value ?? "无数值"} {row.unit}</small></td>
        <td>{status[row.status]}<small>{row.invalid_reason || row.quality_status}</small></td>
        <td><details><summary>{row.condition_key}</summary><code>{JSON.stringify(row.conditions)}</code></details></td>
        <td><details>
          <summary>文件 #{row.performance_file_id} · 第 {row.source_row} 行</summary>
          <small>{row.relative_path} · {row.parser_version} · 导入人 {row.operator || "待核对"}</small><code>SHA-256 {row.sha256}</code>
          <Download id={row.performance_file_id} name={row.original_filename} />
        </details></td>
      </tr>)}</tbody>
    </table>
  </div>;
}

function FileImport({ datasetId, sampleId, operator, onImported }: Scope & {
  datasetId: number; onImported: () => void;
}) {
  const [files, setFiles] = useState<PerformanceDatasetFile[]>();
  const [fileId, setFileId] = useState("");
  const [conditions, setConditions] = useState("");
  const [preview, setPreview] = useState<Preview>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const file = files?.find((f) => String(f.id) === fileId);

  useEffect(() => {
    let active = true;
    getPerformanceDatasetFiles(datasetId).then((data) => {
      if (active) setFiles(data.filter((f) => f.dataset_id === datasetId));
    }).catch((err) => { if (active) setError(message(err)); });
    return () => { active = false; };
  }, [datasetId]);

  async function submit(commit: boolean) {
    if (!file || busy || (commit && !preview)) return;
    setError("");
    setSuccess("");
    setBusy(true);
    try {
      const payload = {
        sample_id: sampleId, operator, performance_file_id: file.id,
        format: "chip_csv_v1", conditions: JSON.parse(conditions),
      };
      if (commit) {
        const result = await apiClient.postJson<{ inserted: number; duplicate: number }, object>(
          "/api/chip-test-imports", { ...payload, expected_sha256: preview?.sha256 },
        );
        setSuccess(`已写入 ${result.inserted} 条，跳过重复 ${result.duplicate} 条。`);
        onImported();
      } else {
        setPreview(await apiClient.postJson<Preview, object>("/api/chip-test-imports/preview", payload));
      }
    } catch (err) {
      setError(err instanceof SyntaxError ? "条件格式有误，请按示例填写 JSON。" : message(err));
    } finally {
      setBusy(false);
      if (commit) setPreview(undefined);
    }
  }

  return <>
    <div className="chip-actions">
      <label>原件<select value={fileId} disabled={busy || !files?.length} onChange={(e) => {
        setFileId(e.target.value); setPreview(undefined); setSuccess(""); setError("");
      }}>
        <option value="">{files ? files.length ? "选择 CSV" : "暂无原件" : "正在读取…"}</option>
        {files?.map((f) => <option key={f.id} value={f.id}>#{f.id} · {f.relative_path}</option>)}
      </select></label>
      {file && <Download id={file.id} name={file.original_filename} />}
    </div>
    {file && <>
      <label>条件键与实测条件（JSON）<textarea value={conditions} disabled={busy}
        placeholder={'示例 {"K1":{"profile":"demo-1"}}'} rows={2}
        onChange={(e) => { setConditions(e.target.value); setPreview(undefined); setSuccess(""); setError(""); }} />
      </label>
      <div className="chip-actions">
        <button type="button" disabled={!conditions.trim() || busy || !operator.trim()}
          onClick={() => void submit(false)}>预览导入</button>
        {preview && <button type="button" disabled={busy || !operator.trim() || !preview.ready || !!preview.errors.length}
          onClick={() => void submit(true)}>确认写入 {preview.ready} 条</button>}
        {busy && <span role="status">处理中…</span>}
      </div>
    </>}
    {error && <p role="alert">{error}</p>}
    {success && <p role="status">{success}</p>}
    {preview && <>
      <p>共 {preview.rows_total} 行 · 可写入 {preview.ready} · 重复 {preview.duplicate} · 错误 {preview.errors.length}</p>
      <code>SHA-256 {preview.sha256}</code>
      {preview.errors.length > 0 && <div role="alert">本批尚未写入。请核对以下问题后重新预览。
        {preview.errors.map((err) => <div key={err.row}>第 {err.row} 行 · {err.message}</div>)}</div>}
      {!!preview.items.length && <div className="table-wrap"><table>
        <thead><tr><th>行</th><th>Chip / 轮次</th><th>器件 / 通道</th><th>条件 / 时间</th>
          <th>指标</th><th>状态</th></tr></thead>
        <tbody>{preview.items.map((item) => <tr key={item.source_row}>
          <td>{item.source_row}{item.duplicate && " · 重复"}</td><td>{item.chip_uid} / {item.run_uid}</td>
          <td>{item.device_id || "—"} / {item.channel}</td>
          <td>{item.condition_key}<small>{item.tested_at}</small></td>
          <td>{item.metric} · {item.value ?? "无数值"} {item.unit}</td>
          <td>{status[item.status]}<small>{item.invalid_reason || item.quality_status}</small></td>
        </tr>)}</tbody></table></div>}
    </>}
  </>;
}

export function ChipPanel({ sampleId, operator }: Scope) {
  const [chips, setChips] = useState<Chip[]>();
  const [datasets, setDatasets] = useState<PerformanceDataset[]>([]);
  const [datasetId, setDatasetId] = useState("");
  const [chipId, setChipId] = useState("");
  const [revision, setRevision] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const chip = chips?.find((c) => String(c.id) === chipId);

  useEffect(() => {
    let active = true;
    Promise.all([
      apiClient.get<Chip[]>("/api/chips", { sample_id: sampleId }),
      getPerformanceDatasets({ sample_id: sampleId }),
    ]).then(([items, folders]) => {
      if (!active) return;
      setChips(items.filter((c) => c.sample_id === sampleId));
      setDatasets(folders.filter((d) => d.sample_id === sampleId));
    }).catch((err) => { if (active) setError(message(err)); });
    return () => { active = false; };
  }, [sampleId]);

  async function save(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (busy) return;
    setBusy(true);
    setError("");
    setSuccess("");
    try {
      const updated = await apiClient.postJson<Chip, object>("/api/chips", {
        ...Object.fromEntries(new FormData(e.currentTarget)), sample_id: sampleId, operator,
        expected_revision: chip?.revision,
      });
      setChips((prev) => [...(prev ?? []).filter((c) => c.id !== updated.id), updated]);
      setChipId(String(updated.id));
      setSuccess(`已保存 ${updated.chip_uid}，版本 ${updated.revision}。`);
      setRevision((v) => v + 1);
    } catch (err) {
      setError(message(err));
    } finally {
      setBusy(false);
    }
  }

  return <section className="chip-panel">
    <section className="panel">
      <div className="chip-actions">
        <h3>Chip 实物与轮次</h3>
        <label>当前实物<select value={chipId} disabled={busy || !chips} onChange={(e) => {
          setChipId(e.target.value); setSuccess(""); setError("");
        }}>
          <option value="">{chips ? "登记新 Chip" : "正在读取…"}</option>
          {chips?.map((c) => <option key={c.id} value={c.id}>#{c.id} · {c.chip_uid} · {c.design} · {selection[c.selection]}</option>)}
        </select></label>
      </div>
      {!operator.trim() && <p>查看无需填写操作人。登记、更正及导入前请先填写操作人。</p>}
      <form key={chip ? `${chip.id}-${chip.revision}` : "new"} onSubmit={save}>
        <div className="chip-inputs">
          <label>Chip 编号<input name="chip_uid" required readOnly={!!chip} defaultValue={chip?.chip_uid} placeholder="跨项目重号请加限定" /></label>
          <label>设计版本<input name="design" required readOnly={!!chip} defaultValue={chip?.design} /></label>
          <label>选测状态<select name="selection" defaultValue={chip?.selection ?? "unknown"}>
            {Object.entries(selection).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
          </select></label>
          <label>晶圆编号<input name="wafer_uid" defaultValue={chip?.wafer_uid} /></label>
          <label>Die 编号<input name="die_code" defaultValue={chip?.die_code} /></label>
          <label>映射依据<input name="mapping_ref" defaultValue={chip?.mapping_ref} /></label>
          <label>封装编号<input name="package_uid" defaultValue={chip?.package_uid} /></label>
          <label>{chip ? "更正依据（必填）" : "选测说明"}<input name="reason" required={!!chip} /></label>
        </div>
        <div className="chip-actions">
          <button type="submit" disabled={busy || !operator.trim() || !chips}>{chip ? "保存更正" : "登记 Chip"}</button>
          {chip && <span>Chip ID #{chip.id} · 版本 {chip.revision} · {chip.operator} · {chip.reason || "未填写说明"}</span>}
          {success && <span role="status">{success}</span>}
        </div>
      </form>
      {error && <p role="alert">{error}</p>}
      {chip && <>
        {!!chip.revisions.length && <details><summary>更正记录（{chip.revisions.length}）</summary>
          {chip.revisions.map(({ revision: v, previous, operator: by, reason, created_at }) => (
            <p key={v}>{created_at} · {by} · {reason}<small>原版本 {v - 1} · {selection[previous.selection]} · 晶圆 {previous.wafer_uid || "待补"} · Die {previous.die_code || "待补"} · 封装 {previous.package_uid || "待补"} · {previous.mapping_ref}</small></p>
          ))}
        </details>}
        <Results key={`${chip.id}-${revision}`} chip={chip} />
      </>}
    </section>
    <section className="panel">
      <h3>从性能目录导入</h3>
      <details><summary>查看合成 CSV 示例与填表规则</summary>
        <pre>{`chip_uid,run_uid,channel,condition_key,tested_at,metric,value,unit,valid,invalid_reason
C1,R1,Q0,K1,2026-01-03T08:00:00Z,score_demo,8,a.u.,1,
C1,R2,Q0,K1,2026-01-04T08:00:00Z,score_demo,9,a.u.,0,instrument_error`}</pre>
        <p>使用 UTF-8 文件。实物须先登记在本样品下，时间需含时区，复测另填轮次编号。条件键须对应已核实的条件。可增加 device_id、quality_status 列。也可将 valid 替换为 status，填写 valid、invalid、failed 或 unknown。无效和失败须填写 invalid_reason。</p>
      </details>
      <label>性能目录<select value={datasetId} onChange={(e) => setDatasetId(e.target.value)}>
        <option value="">请选择本样品的性能目录</option>
        {datasets.map((d) => <option key={d.id} value={d.id}>#{d.id} · {d.dataset_name} · {d.test_type || "类型待补"}</option>)}
      </select></label>
      <Link to={`/raw-data?sample_id=${sampleId}`}>打开原始数据页上传性能目录</Link>
      {datasetId && <FileImport key={datasetId}
        sampleId={sampleId} operator={operator} datasetId={Number(datasetId)}
        onImported={() => setRevision((v) => v + 1)} />}
    </section>
  </section>;
}

import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { apiClient } from "../api/apiClient";
import { getSamples } from "../api/samplesApi";
import { ChipPanel } from "../components/ChipPanel";
import { HistoryPanel } from "../components/HistoryPanel";
import { MeasurementPanel } from "../components/MeasurementPanel";
import { ReportPanel } from "../components/ReportPanel";
import { LayoutLibrary, SpatialPanel } from "../components/SpatialPanel";
import type { Sample } from "../types/sample";
import { getSampleDisplayLabel } from "../utils/sampleFields";
import "./ResearchPage.css";

const sections = [
  ["history", "实物与工艺"],
  ["spatial", "地图与表征"],
  ["measurements", "测量与定位"],
  ["chips", "Chip 与轮次"],
  ["reports", "阶段与联合报告"],
];

function ArchiveCheck({ id }: { id: number }) {
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState("");
  async function check() {
    setBusy(true);
    setStatus("");
    try {
      const result = await apiClient.get<{
        verified: number; live_files: number; empty_archives: number;
        failures: { source: string; id: number; name: string }[];
      }>(`/api/samples/${id}/archive-status`);
      const missing = result.failures.map(f => `${f.source} #${f.id} ${f.name}`);
      setStatus(`归档核验通过 ${result.verified} / ${result.live_files} 份，空档案 ${result.empty_archives} 项。`
        + (missing.length ? "需核对 " + missing.join("、") : ""));
    } catch (err) {
      setStatus(err instanceof Error ? err.message : "核验失败");
    } finally {
      setBusy(false);
    }
  }
  return <>
    <button className="ghost-button" onClick={check} disabled={busy}>{busy ? "核验中…" : "核验归档"}</button>
    {status && <span role="status">{status}</span>}
  </>;
}

export function ResearchPage() {
  const [params, setParams] = useSearchParams();
  const [samples, setSamples] = useState<Sample[]>();
  const [operator, setOperator] = useState("");
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);
  const ids = params.getAll("sample_id");
  const sample = ids.length === 1 && samples?.find(s => String(s.id) === ids[0]);
  const tab = params.get("tab") || "history";

  useEffect(() => {
    let active = true;
    getSamples().then(rows => { if (active) setSamples(rows); })
      .catch(e => { if (active) setError(e instanceof Error ? e.message : "加载样品失败"); });
    return () => { active = false; };
  }, [retry]);

  if (error) return <div role="alert">{error} <button onClick={() => {
    setError(""); setRetry(r => r + 1);
  }}>重试</button></div>;
  if (!samples) return <p role="status">正在加载样品…</p>;
  if (!samples.length) return <div className="panel empty-row">暂无样品，<Link to="/samples">先建立样品档案</Link></div>;

  const scope = sample && { sampleId: sample.id, operator: operator.trim() };
  return <section className="research">
    <header className="panel research-scope">
      <Link to="/layouts">独立版图库</Link>
      <label>当前样品
        <select value={sample ? sample.id : ""} onChange={e => setParams({sample_id: e.target.value, tab})}>
          <option value="" disabled>选择项目与样品</option>
          {samples.map(s => <option key={s.id} value={s.id}>#{s.id} · {getSampleDisplayLabel(s)}</option>)}
        </select>
      </label>
      <label>操作人
        <input autoComplete="off" value={operator} onChange={e => setOperator(e.target.value)}
          placeholder="写入前填写，浏览可留空" />
      </label>
      {sample && <Link to={`/raw-data?sample_id=${sample.id}`}>原件与性能目录 ↗</Link>}
      {sample && <ArchiveCheck key={sample.id} id={sample.id} />}
    </header>
    {sample && scope ? <>
      <nav aria-label="研发记录" className="research-tabs">
        {sections.map(([value, label]) => <Link aria-current={value === tab ? "page" : undefined}
          key={value} to={`/research?${new URLSearchParams({...Object.fromEntries(params), tab:value})}` }>{label}</Link>)}
      </nav>
      {params.size > 2 && <p className="rh-line">
        <span>保留筛选 · {Array.from(params).filter(([key]) => !["tab", "sample_id"].includes(key)).map(([key,v]) => key === "sample_ids" ? `已选 ${v.split(",").length} 件` : key + " " + v).join(" · ")}</span>
        <button className="ghost-button" onClick={() => setParams({sample_id:String(sample.id),tab})}>清除筛选</button>
      </p>}
      <div key={sample.id}>
        {tab === "history" && <HistoryPanel {...scope} samples={samples} />}
        {tab === "spatial" && <SpatialPanel {...scope} />}
        {tab === "measurements" && <MeasurementPanel {...scope} />}
        {tab === "chips" && <ChipPanel {...scope} />}
        {tab === "reports" && <ReportPanel {...scope} samples={samples} />}
        {!sections.some(([key]) => key === tab) && <p role="alert">未找到该视图，请重新选择。</p>}
      </div>
    </> : <p className="empty-row">{ids.length ? "样品范围无效，请重新选择。" : "选择样品后，可分别建立工艺履历、地图或测试记录。"}</p>}
  </section>;
}

export function LayoutPage() {
  const [operator, setOperator] = useState("");
  return <section className="research">
    <header className="panel research-scope panel-section-spacing">
      <label>操作人<input value={operator} placeholder="登记独立版图前填写" onChange={e=>setOperator(e.target.value)} /></label>
    </header>
    <LayoutLibrary operator={operator.trim()} />
  </section>;
}

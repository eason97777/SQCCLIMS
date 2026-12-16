import { Fragment, useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { getCharacterizationFiles, saveCharacterizationFile } from "../api/characterizationApi";
import { getProjectHandoff } from "../api/dashboardApi";
import { getTestData } from "../api/testDataApi";
import type { CharacterizationFile } from "../types/characterization";
import type { TestDataRecord } from "../types/testData";
import type { HandoffSample } from "../types/dashboard";
import { formatDateTime } from "../utils/formatDate";
import { buildSearchText, normalizeFilterValue } from "../utils/searchUtils";
import "./ProjectHandoff.css";

type Source = "files" | "values";

function SampleDetails({ sample, source }: { sample: HandoffSample; source: Source }) {
  const [records, setRecords] = useState<CharacterizationFile[] | TestDataRecord[]>();
  const [error, setError] = useState("");
  const [downloading, setDownloading] = useState<number>();
  const [downloadError, setDownloadError] = useState("");
  const total = source === "files" ? sample.characterization_count : sample.manual_count;

  useEffect(() => {
    const params = { sample_id: sample.sample_id };
    const load = source === "files" ? getCharacterizationFiles : getTestData;
    let active = true;
    load(params).then((rows) => {
      if (!active) return;
      if (rows.some((row) => row.sample_id !== sample.sample_id)) {
        setError("明细与当前样品不符，请刷新核对。");
      } else {
        setRecords(rows);
      }
    }).catch((err) => {
      if (active) setError(err instanceof Error ? err.message : "加载明细失败");
    });
    return () => { active = false; };
  }, [sample.sample_id, source]);

  async function download(id: number, name: string) {
    setDownloading(id);
    setDownloadError("");
    try {
      await saveCharacterizationFile(id, name);
    } catch (err) {
      setDownloadError(err instanceof Error ? err.message : "原件下载失败");
    } finally {
      setDownloading(undefined);
    }
  }

  if (error) return <div role="alert">{error}</div>;
  if (!records) return <div role="status">正在加载明细…</div>;
  return (
    <div className="handoff-details">
      <strong>{sample.sample_uid || sample.sample_display_code} · {source === "files" ? "表征文件" : "手录及导入数值"}</strong>
      <span> 已显示 {records.length} 条。数值明细最多显示最近 1000 条。</span>
      {total !== records.length && <span>汇总为 {total} 条，可刷新核对。</span>}
      {downloadError && <div role="alert">{downloadError}</div>}
      {records.map((row) => (
        <div className="handoff-line" key={row.id}>
          {"original_filename" in row ? (
            <>
              <span>#{row.id} · {row.original_filename}</span>
              <span>{row.technique || row.category} {formatDateTime(row.captured_at)}</span>
              <button type="button" className="ghost-button" disabled={downloading !== undefined}
                onClick={() => void download(row.id, row.original_filename)}>
                {downloading === row.id ? "下载中…" : "下载原件"}
              </button>
            </>
          ) : (
            <>
              <span>#{row.id} · {row.test_name} / {row.metric_name}</span>
              <strong>{row.numeric_value} {row.unit || "单位未知"}</strong>
              <span>{formatDateTime(row.measured_at)}</span>
            </>
          )}
        </div>
      ))}
    </div>
  );
}

export function ProjectHandoff() {
  const [params, setParams] = useSearchParams();
  const [rows, setRows] = useState<HandoffSample[]>();
  const [error, setError] = useState("");
  const [revision, setRevision] = useState(0);
  const [detail, setDetail] = useState<{ id: number; source: Source }>();
  const projects = [...new Set(params.getAll("project"))];
  const query = params.get("sample") || "";
  const pending = params.get("unlinked") === "1";
  const keyword = normalizeFilterValue(query);
  const codes = [...new Set(rows?.map((row) => row.sample_code))];
  const visible = rows?.filter((row) =>
    (!projects.length || projects.includes(row.sample_code)) &&
    (!pending || row.unlinked_count > 0) &&
    (!keyword || buildSearchText([row.sample_display_code, row.sample_uid, row.name, row.batch, row.batch_ref]).includes(keyword)),
  );

  useEffect(() => {
    let active = true;
    getProjectHandoff().then((data) => {
      if (active) setRows(data);
    }).catch((err) => {
      if (active) setError(err instanceof Error ? err.message : "请求失败");
    });
    return () => { active = false; };
  }, [revision]);

  function filter(selected: string[], text: string, unlinked: boolean) {
    const next = new URLSearchParams(params);
    next.delete("project");
    next.delete("sample");
    next.delete("unlinked");
    for (const project of selected) next.append("project", project);
    if (text) next.set("sample", text);
    if (unlinked) next.set("unlinked", "1");
    setDetail(undefined);
    setParams(next, { replace: true });
  }

  function refresh() {
    setRows(undefined);
    setDetail(undefined);
    setError("");
    setRevision((value) => value + 1);
  }

  function detailButton(row: HandoffSample, source: Source) {
    const count = source === "files" ? row.characterization_count : row.manual_count;
    const open = detail?.id === row.sample_id && detail.source === source;
    return count ? (
      <button type="button" className="handoff-action" aria-expanded={open}
        onClick={() => setDetail(open ? undefined : { id: row.sample_id, source })}>
        {count} {source === "files" ? "份" : "条"} {open ? "▴" : "▾"}
      </button>
    ) : <span>暂无数据</span>;
  }

  return (
    <section className="panel panel-section-spacing handoff">
      <div className="panel-header">
        <h3>项目交接 {visible && <small>· {visible.length} 个样品</small>}</h3>
        <button type="button" className="ghost-button" disabled={!rows && !error} onClick={refresh}>
          {error ? "重试" : "刷新"}
        </button>
      </div>
      {error ? <div className="empty-row" role="alert">交接数据加载失败 · {error}</div>
        : !rows ? <div className="empty-row">正在加载交接数据…</div>
        : !rows.length ? <div className="empty-row">暂无样品</div>
        : (
          <>
            <div className="handoff-filters">
              <select aria-label="添加项目" value="" onChange={(e) => filter([...projects, e.target.value], query, pending)}>
                <option value="" disabled>{projects.length ? "继续添加项目" : "全部项目（可多选）"}</option>
                {codes.map((code) => <option value={code} key={code} disabled={projects.includes(code)}>{code}</option>)}
              </select>
              <input type="search" value={query} aria-label="搜索样品" placeholder="搜索样品、序号、实验批次或 UID"
                onChange={(e) => filter(projects, e.target.value, pending)} />
              <label>
                <input type="checkbox" checked={pending}
                  onChange={(e) => filter(projects, query, e.target.checked)} />
                仅看工步待核对
              </label>
              <button type="button" className="ghost-button" onClick={() => filter([], "", false)}>重置</button>
              {visible && visible.length > 0 && <Link to={`/research?tab=reports&sample_id=${visible[0].sample_id}&sample_ids=${visible.map(r => r.sample_id).join(",")}`}>比较当前范围</Link>}
              {projects.map((project) => (
                <button type="button" key={project} aria-label={`移除项目 ${project}`}
                  onClick={() => filter(projects.filter((code) => code !== project), query, pending)}>
                  {project} ×
                </button>
              ))}
            </div>
            {!visible?.length ? <div className="empty-row">没有匹配的样品</div> : (
              <div className="table-wrap handoff-table">
                <table>
                  <thead>
                    <tr>
                      <th>项目 / 序号</th><th>样品</th><th>工艺记录</th><th>原始档案</th>
                      <th>表征文件</th><th>手录及导入</th><th>性能与终测</th><th>来源</th>
                    </tr>
                  </thead>
                  <tbody>
                    {visible.map((row) => (
                      <Fragment key={row.sample_id}>
                        <tr>
                          <td><strong>{row.sample_code}</strong> / {row.batch}
                            <small>批次 {row.batch_ref || "待补"}</small></td>
                          <td>{row.name} · {row.category}<small>{row.sample_uid || row.sample_display_code}</small></td>
                          <td>
                            {row.linked_count + row.unlinked_count + row.draft_count + row.research_step_count ? (
                              <>
                                研发 {row.research_step_count} · MES {row.linked_count} · 草稿 {row.draft_count}
                                <small className={row.unlinked_count ? "handoff-pending" : ""}>待核对 {row.unlinked_count}</small>
                              </>
                            ) : "暂无数据"}
                          </td>
                          <td>{row.raw_count ? `${row.raw_count} 档 · ${row.raw_file_count} 文件` : "暂无数据"}</td>
                          <td>{detailButton(row, "files")}
                            <small>版图 {row.map_count} · 表征待核 {row.pending_count}</small></td>
                          <td>{detailButton(row, "values")}</td>
                          <td>目录 {row.performance_count} · Chip {row.chip_count}
                            <small>{row.run_count ? `终测 ${row.run_count} 轮` : "终测暂无记录"}</small></td>
                          <td><Link to={`/process-records?sample_id=${row.sample_id}`}>样品 Flow</Link>
                            <small><Link to={`/research?sample_id=${row.sample_id}`}>研发记录</Link></small>
                            <small><Link to={`/raw-data?sample_id=${row.sample_id}`}>查看档案</Link></small></td>
                        </tr>
                        {detail?.id === row.sample_id && (
                          <tr><td colSpan={8}>
                            <SampleDetails key={`${row.sample_id}-${detail.source}`} sample={row} source={detail.source} />
                          </td></tr>
                        )}
                      </Fragment>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            <p>工步待核对指已提交但未绑定 MES 的记录。性能目录数不代表终测轮次。按样品打开档案可查看全部来源。</p>
          </>
        )}
    </section>
  );
}

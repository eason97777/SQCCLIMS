import { useEffect, useMemo, useState } from "react";
import { getSamples } from "../api/samplesApi";
import { apiClient } from "../api/apiClient";
import { Link } from "react-router-dom";
import { ProcessingHistoryTable } from "../components/processing/ProcessingHistoryTable";
import { ProcessingParamForm } from "../components/processing/ProcessingParamForm";
import { ProcessingResultViewer } from "../components/processing/ProcessingResultViewer";
import { useProcessingStore } from "../stores/processingStore";
import type { Sample } from "../types/sample";

export function ProcessingPage() {
  const {
    processingResults,
    currentResult,
    formState,
    loading,
    running,
    error,
    runProcessingTask,
    setCurrentResult,
    setFormState,
  } = useProcessingStore();
  const [samples, setSamples] = useState<Sample[]>([]);
  const [metricOptions, setMetricOptions] = useState<string[]>([]);
  const [samplesError, setSamplesError] = useState("");
  const [metricsError, setMetricsError] = useState("");
  const [localError, setLocalError] = useState("");

  const pageError = useMemo(
    () => localError || error || samplesError || metricsError,
    [error, localError, samplesError, metricsError],
  );

  useEffect(() => {
    let active = true;

    async function loadSupportingData() {
      setSamplesError("");
      setMetricsError("");

      try {
        const nextSamples = await getSamples();
        if (active) {
          setSamples(nextSamples);
        }
      } catch (err) {
        if (active) {
          setSamplesError(err instanceof Error ? err.message : "加载样品选项失败");
        }
      }

      try {
        const {items: rows} = await apiClient.get<{items: {metric_name:string}[]}>("/api/measurements");
        if (active) {
          const metrics = Array.from(
            new Set(rows.map((row) => row.metric_name).filter(Boolean)),
          ).sort((a, b) => a.localeCompare(b, "zh-CN"));
          setMetricOptions(metrics);
        }
      } catch (err) {
        if (active) {
          setMetricsError(err instanceof Error ? err.message : "加载指标选项失败");
        }
      }
    }

    void loadSupportingData();

    return () => {
      active = false;
    };
  }, []);

  async function handleRun() {
    setLocalError("");
    try {
      await runProcessingTask();
    } catch (err) {
      setLocalError(err instanceof Error ? err.message : "运行分析任务失败");
    }
  }

  return (
    <section>
      <div className="section-head">
        <div>
          <p className="eyebrow">Analysis</p>
          <h2>数据分析</h2>
          <p>当前处理使用同一批次的有效测量，单位分开计算。</p>
          <Link to="/raw-data">原始数据与专业图表</Link> · <Link to="/research?tab=measurements">测量分布与定位</Link> · <Link to="/research?tab=reports">阶段与联合报告</Link>
        </div>
      </div>

      {pageError ? (
        <section className="panel panel-section-spacing">
          <div className="empty-row">
            <div className="page-message">
              <strong>数据分析操作失败</strong>
              <span>{pageError}</span>
            </div>
          </div>
        </section>
      ) : null}

      <div className="split-layout processing-layout">
        <section className="panel form-panel">
          <ProcessingParamForm
            samples={samples}
            metricOptions={metricOptions}
            formState={formState}
            running={running}
            onChange={setFormState}
            onSubmit={handleRun}
          />
        </section>

        <section className="panel">
          <div className="panel-header">
            <h3>分析结果</h3>
          </div>
          {loading ? (
            <div className="empty-row">加载中...</div>
          ) : (
            <ProcessingResultViewer result={currentResult} />
          )}
        </section>
      </div>

      <section className="panel history-panel">
        <div className="panel-header">
          <h3>分析历史</h3>
        </div>
        {loading ? (
          <div className="empty-row">加载中...</div>
        ) : (
          <ProcessingHistoryTable
            results={processingResults}
            onSelect={setCurrentResult}
          />
        )}
      </section>
    </section>
  );
}

import { useEffect, useMemo, useState } from "react";
import { getResistanceSummary } from "../../api/rawDataApi";
import type { ResistanceSummaryResponse } from "../../types/rawData";

export function useResistanceSummary(id: number, lower: number | null, upper: number | null, area?: string | null) {
  const request = useMemo(() => ({ id, lower, upper, area }), [id, lower, upper, area]);
  const [result, setResult] = useState<{
    request: typeof request;
    summary?: ResistanceSummaryResponse;
    error?: string;
  }>();
  const hasLimitError = lower !== null && upper !== null && lower > upper;

  useEffect(() => {
    if (hasLimitError) return;
    let active = true;
    getResistanceSummary(request.id, {
      cleaning_config: { lower: request.lower, upper: request.upper },
      metric: "cleaned_value",
      area: request.area,
      die_id: request.area === undefined ? undefined : null,
    })
      .then(summary => {
        if (active) setResult({ request, summary });
      })
      .catch((error: unknown) => {
        if (active) setResult({ request, error: error instanceof Error ? error.message : "加载 Resistance 汇总失败" });
      });
    return () => { active = false; };
  }, [hasLimitError, request]);

  // A different batch, threshold or area cannot reuse the previous result while loading.
  const current = result?.request === request ? result : undefined;
  return {
    summary: current?.summary,
    summaryLoading: !hasLimitError && !current,
    summaryError: hasLimitError ? "异常值下限不能大于上限" : current?.error,
    hasLimitError,
  };
}

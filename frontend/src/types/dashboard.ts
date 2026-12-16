export type SummaryStatusCount = {
  status: string;
  count: number;
};

export type SummaryRecentData = {
  id: number;
  test_name: string;
  metric_name: string;
  numeric_value: number;
  unit: string;
  measured_at: string;
  sample_uid?: string;
  sample_display_code?: string;
  sample_code: string;
  sample_name: string;
};

export type SummaryLatestResult = {
  id: number;
  job_name: string;
  method: string;
  created_at: string;
} | null;

export type DashboardSummary = {
  sample_count: number;
  chip_count: number;
  chip_run_count: number;
  chip_result_count: number;
  research_report_count: number;
  last_report: {id:number;question:string;candidates:number;included:number;sample_id:number} | null;
  original_count: number;
  measurement_counts: { total: number; manual: number; parsed: number; unit_unknown: number };
  data_count: number;
  result_count: number;
  metric_count: number;
  status_counts: SummaryStatusCount[];
  recent_data: SummaryRecentData[];
  latest_result: SummaryLatestResult;
};

export type HandoffSample = {
  sample_id: number;
  sample_code: string;
  sample_uid: string;
  sample_display_code: string;
  name: string;
  category: string;
  batch: string;
  batch_ref: string;
  research_step_count: number;
  map_count: number;
  chip_count: number;
  run_count: number;
  pending_count: number;
  linked_count: number;
  unlinked_count: number;
  draft_count: number;
  raw_count: number;
  raw_file_count: number;
  characterization_count: number;
  manual_count: number;
  performance_count: number;
};

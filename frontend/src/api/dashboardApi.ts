import { apiClient } from "./apiClient";
import type { DashboardSummary, HandoffSample } from "../types/dashboard";

export function getDashboardSummary() {
  return apiClient.get<DashboardSummary>("/api/summary");
}

export function getProjectHandoff() {
  return apiClient.get<HandoffSample[]>("/api/project-handoff");
}

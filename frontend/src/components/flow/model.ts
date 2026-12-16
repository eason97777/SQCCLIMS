import type { ReactNode } from "react";
import type { MesSampleRoute, MesSampleStep, MesRouteTemplate } from "../../types/mes";
import type { Sample } from "../../types/sample";
import type { ProcessRecord } from "../../types/processRecord";

export type Parameters = Record<string, { value: number | string; unit: string }>;
export type Chip = { id: number; chip_uid: string };
export type Method = { id: number; name: string; instruction: string; revision: number; parameters: Parameters };
export type Operation = {
  step_name: string;
  layer_name: string;
  instruction: string;
  form_kind: "custom" | "standard";
  parameters: Parameters;
  method_id?: number | null;
  chip_ids: number[];
};
export type FlowStep = MesSampleStep & Operation & {
  chip_id: number | null;
  performed_at: string;
  record: ProcessRecord | null;
};
export type Flow = {
  route: (Omit<MesSampleRoute, "steps"> & {steps: FlowStep[]}) | null;
  revision: string;
  methods: Method[];
  invalid_method_ids?: number[];
  revisions: {id: number; operator: string; reason: string; created_at: string; snapshot: {before: FlowStep[]; after: FlowStep[]}}[];
};
export type StandardProps = {
  sample: Sample; step: FlowStep; operator: string; performedAt: string; revision: string; onSaved: () => void;
};
export type Renderer = (props: StandardProps) => ReactNode;
export type Plan = {
  revision: number;
  steps: {name: string; method_id?: number; instruction: string; parameters: Parameters; chip_id?: number}[];
};
export type Context = {
  sample: Sample; operator: string; chips: Chip[]; plans: Plan[]; templates: MesRouteTemplate[];
};
export type Draft = Operation & {id?: number};

export function target(op: Operation, chips: Chip[]) {
  return op.chip_ids.map(id => chips.find(c => c.id === id)?.chip_uid ?? ("#" + id)).join("、") || "样品共同";
}

export function planned(params: Parameters) {
  return Object.entries(params).map(([name, p]) => name + " " + p.value + " " + p.unit).join(" · ");
}

export function copyStep(step: Operation): Operation {
  const {step_name, instruction, form_kind, layer_name, chip_ids, method_id, parameters} = step;
  return {step_name, instruction, form_kind, layer_name, chip_ids, method_id, parameters};
}

export function message(err: unknown) {
  return err instanceof Error ? err.message : "操作失败，请重试";
}

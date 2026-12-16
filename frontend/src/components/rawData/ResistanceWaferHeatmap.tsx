import { useState } from "react";
import { RESISTANCE_FULL_DIE_LAYOUT } from "./resistanceLayout";

export type ResistanceMetric = "average" | "max" | "min" | "range" | "uniformity" | "yield_rate";

export type ResistanceHeatmapCell = {
  dieId: string;
  value: number | null;
  label: string;
  hasData: boolean;
};

export type ResistanceDiePoint = {
  die_id: string | null;
  area: string | null;
  row_index: number | null;
  col_index: number | null;
  row_header: string | null;
  col_header: string | null;
  value: number | null;
  numeric_value: number | null;
  cleaned_value: string | null;
  raw_value: string | null;
  is_na: boolean;
  is_outlier: boolean;
};

type ResistanceWaferHeatmapProps = {
  valuesByDie: Map<string, ResistanceHeatmapCell>;
  selectedDieId?: string;
  showDieLabel: boolean;
  showValue: boolean;
  zoom: number;
  onSelectDie: (dieId: string) => void;
};

function isFiniteNumber(value: unknown): value is number {
  return typeof value === "number" && Number.isFinite(value);
}

const EXCEL_BLUE = [91, 155, 213];
const EXCEL_WHITE = [255, 255, 255];
const EXCEL_RED = [248, 105, 107];

function interpolateColor(start: number[], end: number[], ratio: number) {
  const [r, g, b] = start.map((channel, index) => (
    Math.round(channel + (end[index] - channel) * ratio)
  ));
  return `rgb(${r}, ${g}, ${b})`;
}

function heatColor(value: number, min: number, max: number) {
  const ratio = max === min ? 0.5 : Math.min(1, Math.max(0, (value - min) / (max - min)));
  if (ratio <= 0.5) {
    return interpolateColor(EXCEL_BLUE, EXCEL_WHITE, ratio * 2);
  }
  return interpolateColor(EXCEL_WHITE, EXCEL_RED, (ratio - 0.5) * 2);
}

function formatPointLabel(point: ResistanceDiePoint | undefined, decimalPlaces: number) {
  if (!point) {
    return "-";
  }
  if (isFiniteNumber(point.value)) {
    return Number.isInteger(point.value) ? String(point.value) : point.value.toFixed(decimalPlaces);
  }
  return point.cleaned_value || point.raw_value || "-";
}

export function ResistanceWaferHeatmap({
  valuesByDie,
  selectedDieId = "",
  showDieLabel,
  showValue,
  zoom,
  onSelectDie,
}: ResistanceWaferHeatmapProps) {
  const numericValues = [...valuesByDie.values()]
    .map((cell) => cell.value)
    .filter(isFiniteNumber);
  const min = numericValues.length ? Math.min(...numericValues) : 0;
  const max = numericValues.length ? Math.max(...numericValues) : 0;
  const zoomStyle = {
    "--wafer-cell-size": `${58 * zoom}px`,
    "--wafer-die-font-size": `${11 * zoom}px`,
    "--wafer-value-font-size": `${11 * zoom}px`,
    "--wafer-grid-gap": `${Math.max(3, 4 * zoom)}px`,
  } as Record<string, string>;

  return (
    <div className="resistance-wafer-map" role="grid" aria-label="Resistance wafer heatmap" style={zoomStyle}>
      {RESISTANCE_FULL_DIE_LAYOUT.map((row, rowIndex) => (
        <div className="resistance-wafer-row" role="row" key={`row-${rowIndex}`}>
          {row.map((dieId, colIndex) => {
            if (!dieId) {
              return (
                <div
                  className="resistance-wafer-slot empty"
                  role="presentation"
                  key={`empty-${rowIndex}-${colIndex}`}
                />
              );
            }

            const cell = valuesByDie.get(dieId);
            const cellValue = cell?.value;
            const hasData = Boolean(cell?.hasData && isFiniteNumber(cellValue));
            const isSelected = selectedDieId === dieId;
            const style = hasData
              ? { backgroundColor: heatColor(cellValue as number, min, max) }
              : undefined;

            return (
              <button
                className={`resistance-wafer-cell ${hasData ? "has-data" : "no-data"} ${isSelected ? "selected" : ""}`}
                key={dieId}
                type="button"
                role="gridcell"
                style={style}
                title={`${dieId}: ${cell?.label || "-"}`}
                disabled={!hasData}
                onClick={() => onSelectDie(dieId)}
              >
                {showDieLabel ? <span className="resistance-wafer-die">{dieId}</span> : null}
                {showValue ? <strong>{cell?.label || "-"}</strong> : null}
              </button>
            );
          })}
        </div>
      ))}
    </div>
  );
}

type ResistanceSingleDieHeatmapProps = {
  dieId: string;
  points: ResistanceDiePoint[];
  decimalPlaces: number;
};

const DIE_AREA_OPTIONS = ["A", "B", "C", "D"] as const;
type DieArea = typeof DIE_AREA_OPTIONS[number];

export function ResistanceSingleDieHeatmap({
  dieId,
  points,
  decimalPlaces,
}: ResistanceSingleDieHeatmapProps) {
  const [selectedArea, setSelectedArea] = useState<DieArea | null>(null);
  const pointsByPosition = new Map(
    points
      .filter((point) => point.die_id === dieId && point.row_index && point.col_index)
      .map((point) => [`${point.row_index}:${point.col_index}`, point]),
  );
  const numericValues = points
    .filter((point) => point.die_id === dieId && isFiniteNumber(point.value) && !point.is_outlier)
    .map((point) => point.value as number);
  const min = numericValues.length ? Math.min(...numericValues) : 0;
  const max = numericValues.length ? Math.max(...numericValues) : 0;

  return (
    <div className="resistance-single-die" aria-label={`${dieId} 12 by 12 die heatmap`}>
      <div className="resistance-single-die-grid" role="grid">
        {Array.from({ length: 12 }, (_, rowOffset) => (
          Array.from({ length: 12 }, (__, colOffset) => {
            const rowIndex = rowOffset + 1;
            const colIndex = colOffset + 1;
            const point = pointsByPosition.get(`${rowIndex}:${colIndex}`);
            const hasValue = isFiniteNumber(point?.value);
            const label = formatPointLabel(point, decimalPlaces);
            const isDimmed = Boolean(selectedArea && point?.area !== selectedArea);
            const style = hasValue && !point?.is_outlier
              ? { backgroundColor: heatColor(point.value as number, min, max) }
              : undefined;

            return (
              <div
                className={`resistance-single-die-cell area-${point?.area || "none"} ${hasValue ? "has-data" : "no-data"} ${point?.is_outlier ? "outlier" : ""} ${isDimmed ? "dimmed" : ""}`}
                key={`${rowIndex}-${colIndex}`}
                role="gridcell"
                style={style}
                title={`${dieId} R${rowIndex} C${colIndex} 区域 ${point?.area || "-"}: ${label}`}
              >
                <span>{label}</span>
              </div>
            );
          })
        ))}
      </div>
      <div className="resistance-single-die-legend" aria-label="单 Die 区域筛选">
        {DIE_AREA_OPTIONS.map((areaName) => (
          <button
            className={selectedArea === areaName ? "active" : ""}
            key={areaName}
            type="button"
            aria-pressed={selectedArea === areaName}
            onClick={() => setSelectedArea((currentArea) => (currentArea === areaName ? null : areaName))}
          >
            {areaName} 区
          </button>
        ))}
      </div>
    </div>
  );
}

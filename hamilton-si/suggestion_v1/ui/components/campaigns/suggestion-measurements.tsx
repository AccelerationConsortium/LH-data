"use client";

import { formatRelativeNumber } from "@/lib/format";
import type { AnalysisProfileResponse, SuggestionDetail, SuggestionResultItem } from "@/lib/types";

export type MeasurementPipelineRow = {
  key: string;
  replicate_index: number;
  raw_metric: string;
  raw_value: number | null;
  raw_unit: string | null;
  conversion_profile: string;
  converted_metric: string;
  converted_value: number | null;
  converted_unit: string | null;
  actual_measurements: Array<{ metric: string; value: number | null; unit: string | null }>;
};

function formatMeasurementValue(value: number | null | undefined, unit?: string | null) {
  if (value == null) {
    return "N/A";
  }
  const formatted = formatRelativeNumber(value, 4);
  return unit ? `${formatted} ${unit}` : formatted;
}

function findProfileLabel(
  profiles: AnalysisProfileResponse[],
  rawMetric: string,
  methodName?: string | null,
) {
  if (!methodName) {
    return "—";
  }
  const exact = profiles.find((profile) => profile.input_metric === rawMetric && profile.method_name === methodName);
  if (exact) {
    return exact.name;
  }
  const byInput = profiles.find((profile) => profile.input_metric === rawMetric);
  if (byInput) {
    return `${byInput.name} (${methodName})`;
  }
  return methodName;
}

function pickPrimaryAnalyzed(analyzed: SuggestionResultItem[]) {
  return analyzed.find((item) => item.metric === "volume_ul") ?? analyzed.find((item) => item.metric !== "elapsed_s") ?? analyzed[0] ?? null;
}

export function buildMeasurementPipelineRows(
  suggestion: SuggestionDetail,
  profiles: AnalysisProfileResponse[],
): MeasurementPipelineRow[] {
  const analyzedByRawId = new Map<number, SuggestionResultItem[]>();
  for (const analyzed of suggestion.analyzed_results) {
    if (analyzed.raw_result_id == null) {
      continue;
    }
    const bucket = analyzedByRawId.get(analyzed.raw_result_id) ?? [];
    bucket.push(analyzed);
    analyzedByRawId.set(analyzed.raw_result_id, bucket);
  }

  if (suggestion.raw_results.length > 0) {
    return suggestion.raw_results.map((raw) => {
      const analyzed = analyzedByRawId.get(raw.raw_result_id ?? -1) ?? [];
      const primary = pickPrimaryAnalyzed(analyzed);
      const actuals = analyzed
        .filter((item) => item.accepted !== false)
        .map((item) => ({
          metric: item.metric,
          value: item.value ?? null,
          unit: item.unit ?? null,
        }));

      return {
        key: `${raw.raw_result_id ?? raw.metric}-${raw.replicate_index ?? 0}`,
        replicate_index: raw.replicate_index ?? 1,
        raw_metric: raw.metric,
        raw_value: raw.value ?? null,
        raw_unit: raw.unit ?? null,
        conversion_profile: findProfileLabel(profiles, raw.metric, primary?.analysis_method),
        converted_metric: primary?.metric ?? "—",
        converted_value: primary?.value ?? null,
        converted_unit: primary?.unit ?? null,
        actual_measurements: actuals,
      };
    });
  }

  const grouped = new Map<number, SuggestionResultItem[]>();
  for (const analyzed of suggestion.analyzed_results) {
    const replicate = analyzed.replicate_index ?? 1;
    const bucket = grouped.get(replicate) ?? [];
    bucket.push(analyzed);
    grouped.set(replicate, bucket);
  }

  return Array.from(grouped.entries()).map(([replicateIndex, analyzed]) => {
    const primary = pickPrimaryAnalyzed(analyzed);
    return {
      key: `analyzed-only-${replicateIndex}`,
      replicate_index: replicateIndex,
      raw_metric: "—",
      raw_value: null,
      raw_unit: null,
      conversion_profile: findProfileLabel(profiles, primary?.metric ?? "", primary?.analysis_method),
      converted_metric: primary?.metric ?? "—",
      converted_value: primary?.value ?? null,
      converted_unit: primary?.unit ?? null,
      actual_measurements: analyzed.map((item) => ({
        metric: item.metric,
        value: item.value ?? null,
        unit: item.unit ?? null,
      })),
    };
  });
}

export function formatActualMeasurements(
  measurements: MeasurementPipelineRow["actual_measurements"],
) {
  if (!measurements.length) {
    return "N/A";
  }
  return measurements.map((item) => `${item.metric}: ${formatMeasurementValue(item.value, item.unit)}`).join(" · ");
}

export function SuggestionMeasurementTable({
  suggestion,
  profiles,
}: {
  suggestion: SuggestionDetail;
  profiles: AnalysisProfileResponse[];
}) {
  const rows = buildMeasurementPipelineRows(suggestion, profiles);

  if (!rows.length) {
    return <div className="callout">No measurement results recorded for this suggestion yet.</div>;
  }

  return (
    <div className="table-shell">
      <table className="data-table data-table--measurements">
        <thead>
          <tr>
            <th>Rep</th>
            <th>Raw measurement</th>
            <th>Conversion profile</th>
            <th>Converted value</th>
            <th>Actual measurement</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.key}>
              <td>{row.replicate_index}</td>
              <td>
                {row.raw_metric === "—"
                  ? "—"
                  : `${row.raw_metric}: ${formatMeasurementValue(row.raw_value, row.raw_unit)}`}
              </td>
              <td>{row.conversion_profile}</td>
              <td>
                {row.converted_metric === "—"
                  ? "—"
                  : `${row.converted_metric}: ${formatMeasurementValue(row.converted_value, row.converted_unit)}`}
              </td>
              <td>{formatActualMeasurements(row.actual_measurements)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
